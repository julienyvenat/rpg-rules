from __future__ import annotations

from contextlib import asynccontextmanager
import hmac
from pathlib import Path
import os
import threading
import time
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Body, FastAPI, Query, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import text
from starlette.routing import Route

from rpg_rules.core.database import DEFAULT_DATA, DEFAULT_DB, build_database
from rpg_rules.core.repository import NotFound, Repository
from rpg_rules.core.models import EntityType
from rpg_rules.core.mechanics import MechanicsResponse
from rpg_rules.core.identity import Forbidden, Identity, SecuritySettings, Unauthorized
from rpg_rules.core.observability import JOURNAL, LOGGER, CONTEXT, STARTED_AT, begin, configure_logging
from rpg_rules.engine import Engine
from rpg_rules.engine.contract import ResolveRequest
from rpg_rules.translations import TranslationService, TranslationStore

VERSION = r"^\d+\.\d+\.\d+(?:\+tr\.[1-9]\d{0,8})?$"
TARGET = r"^(condition|activity|spell|monster)/[a-z0-9_/-]{1,190}$"


def create_app(data_dir: Path = DEFAULT_DATA, db_path: Path = DEFAULT_DB, rebuild: bool = True,
               security: SecuritySettings | None = None, identity_transport=None, sso_transport=None) -> FastAPI:
    configure_logging()
    if rebuild or not Path(db_path).exists():
        build_database(data_dir, db_path)
    security = security or SecuritySettings.from_env(Path(db_path).parent / "state")
    repo = Repository(db_path)
    store = TranslationStore(security.state_dir / "translations.sqlite")
    engine = Engine(repo, data_dir, translations=store)
    identity = Identity(security, transport=identity_transport)
    translations = TranslationService(engine, store)
    from rpg_rules.mcp.server import create_mcp
    from mcp.server.transport_security import TransportSecuritySettings
    mcp = create_mcp(repo, engine=engine, translations=translations, identity=identity)
    allowed_hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "[::1]", "[::1]:*"]
    allowed_hosts.extend(h.strip() for h in os.environ.get("RULES_ALLOWED_HOSTS", "").split(",") if h.strip())
    allowed_origins = ["http://localhost:*", "http://127.0.0.1:*"]
    allowed_origins.extend(origin.strip() for origin in os.environ.get("RULES_ALLOWED_ORIGINS", "").split(",") if origin.strip())
    mcp_app = mcp.streamable_http_app(json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts,
            allowed_origins=allowed_origins))

    @asynccontextmanager
    async def lifespan(app):
        try:
            async with mcp_app.router.lifespan_context(mcp_app):
                yield
        finally:
            repo.close()

    app = FastAPI(title="rpg-rules", version="0.1.0", docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json", lifespan=lifespan,
                  license_info={"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"})
    app.state.repository = repo
    app.state.mcp = mcp
    app.state.engine = engine
    app.state.identity = identity
    app.state.translations = translations

    @app.middleware("http")
    async def correlated_request(request, call_next):
        try:
            request_id = str(UUID(request.headers.get("X-Request-ID", "")))
        except (ValueError, AttributeError):
            request_id = str(uuid4())
        request.state.request_id = request_id
        context_token = begin(request_id)
        start = perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                response = error(request, 500)
            response.headers["X-Request-ID"] = request_id
            route = request.scope.get("route")
            LOGGER.info("HTTP request completed", extra={"event": "http_request", "request_id": request_id,
                        "method": request.method, "route": getattr(route, "path", "unmatched"),
                        "status": response.status_code, "duration_ms": round((perf_counter()-start)*1000, 3)})
        finally:
            CONTEXT.reset(context_token)
        return response

    sante_token = os.environ.get("RPG_SANTE_TOKEN", "")
    version = os.environ.get("RPG_VERSION") or None
    checked = {"at": None, "dependencies": {}}
    check_lock = threading.Lock()

    def sante_allowed(request):
        sent = request.headers.get("X-Sante-Token", "")
        return bool(sante_token) and hmac.compare_digest(sent.encode(), sante_token.encode())

    def dependencies():
        # Contrôle gardé 10 s : les sondes rapprochées (Docker, collecteur) ne touchent pas la base.
        with check_lock:
            if checked["at"] is None or time.monotonic() - checked["at"] >= 10:
                start = perf_counter()
                try:
                    with repo.engine.connect() as connection:
                        connection.execute(text("SELECT 1"))
                    status = "ok"
                except Exception:
                    status = "down"
                checked["dependencies"] = {"database": {"status": status, "latency_ms": round((perf_counter()-start)*1000)}}
                checked["at"] = time.monotonic()
            return checked["dependencies"]

    @app.get("/healthz", include_in_schema=False)
    def healthz(request: Request):
        deps = dependencies()
        body = {"status": "ok" if all(d["status"] == "ok" for d in deps.values()) else "degraded",
                "service": "rpg-rules", "version": version, "started_at": STARTED_AT, "dependencies": deps}
        if sante_allowed(request):
            body["metrics"] = {}
        return body

    @app.get("/healthz/journaux", include_in_schema=False)
    def healthz_journal(request: Request):
        if not sante_allowed(request):
            raise StarletteHTTPException(404)
        params = request.query_params
        after, limit = int(params.get("after", "0")), int(params.get("limit", "1000"))
        if after < 0 or not 1 <= limit <= 5000:
            raise ValueError("after or limit out of range")
        return Response(content=JOURNAL.read(after, limit), media_type="application/json")

    @app.get("/api/docs", include_in_schema=False)
    def documentation():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title="rpg-rules API",
                                  swagger_js_url="/static/swagger-ui-bundle.js",
                                  swagger_css_url="/static/swagger-ui.css",
                                  swagger_favicon_url="/static/favicon.svg")

    def error(request, status, headers=None, details=()):
        lang = request.query_params.get("lang")
        lang = lang if lang in ("en", "fr") else "en"
        edition = request.path_params.get("edition")
        try:
            metadata = repo.metadata(edition, lang)
        except Exception:
            try:
                metadata = repo.metadata(lang=lang)
            except Exception:
                metadata = {}
        codes = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                 409: "conflict", 422: "validation_error", 429: "rate_limited", 500: "internal_error", 503: "service_unavailable"}
        code = codes.get(status, "http_error")
        messages = {"en": {404: "Not found", 422: "Invalid parameters", 500: "Internal error"},
                    "fr": {404: "Introuvable", 422: "Paramètres invalides", 500: "Erreur interne"}}
        return JSONResponse({"error": {"code": code, "message": messages[lang].get(status, "Request failed"), "details": list(details)},
                             "request_id": request.state.request_id, "lang": lang, **metadata}, status_code=status, headers=headers)

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound):
        return error(request, 404)

    @app.exception_handler(Unauthorized)
    async def unauthorized(request: Request, exc: Unauthorized):
        return error(request, 401, {"WWW-Authenticate": "Bearer"})

    @app.exception_handler(Forbidden)
    async def forbidden(request: Request, exc: Forbidden):
        return error(request, 403)

    @app.exception_handler(ValueError)
    async def invalid(request: Request, exc: ValueError):
        # Dé impossible (JU-8) : le chemin du dé fautif, jamais sa valeur.
        return error(request, 422, details=getattr(exc, "details", ()))

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        return error(request, 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return error(request, exc.status_code, exc.headers)

    @app.get("/api/v1/systems")
    def systems(lang: Literal["en", "fr"] = "en"):
        return repo.systems(lang)

    @app.get("/api/v1/editions")
    def editions(lang: Literal["en", "fr"] = "en"):
        return repo.editions(lang)

    @app.get("/api/v1/editions/{edition}")
    def get_edition(edition: str, lang: Literal["en", "fr"] = "en"):
        return repo.get_edition(edition, lang)

    @app.get('/api/v1/editions/{edition}/character-mechanics',response_model=MechanicsResponse,
             description='Catalogue mécanique public versionné ; capacités absentes explicitement refusées par les consommateurs.')
    def character_mechanics(edition:str,lang:Literal['en','fr']='en',
                            version:str|None=Query(None,pattern=r'^\d+\.\d+\.\d+$')):
        return repo.character_mechanics(edition,lang,version)

    @app.get("/api/v1/editions/{edition}/module",
             description="Module de règles de l'édition (SR-1) : identité, version, licence et facettes fournies, chacune avec ses routes.")
    def rules_module(edition: str, lang: Literal["en", "fr"] = "en"):
        return engine.modules.describe(edition, lang)

    @app.get("/api/v1/editions/{edition}/module/{facet}",
             description="Une facette du module (resolution, action_economy, abilities_skills, conditions, zones, grid, progression, "
                         "currency, character_creation, reference) : données dans la langue et routes à suivre. 404 si le module ne la fournit pas.")
    def rules_module_facet(edition: str, facet: str, lang: Literal["en", "fr"] = "en"):
        return engine.modules.facet(edition, facet, lang)

    @app.get("/api/v1/editions/{edition}/resolution",
             description="Paquet de résolution versionné (noyau, actions, échelle des DD, jet de groupe, vocabulaire de briques).")
    def resolution_catalog(edition: str, lang: Literal["en", "fr"] = "en",
                           version: str | None = Query(None, pattern=VERSION)):
        return engine.catalog(edition, lang, version)

    @app.get("/api/v1/editions/{edition}/resolution/conditions",
             description="États du système (ET-0) : nom et texte dans la langue, statut, briques d'effet et de fin décrites, cumul et états inclus.")
    def resolution_conditions(edition: str, lang: Literal["en", "fr"] = "en",
                              version: str | None = Query(None, pattern=VERSION)):
        return engine.conditions(edition, lang, version)

    @app.get("/api/v1/editions/{edition}/resolution/monsters/{monster:path}",
             description="Profil de règles d'un monstre : immunités, résistances, vulnérabilités, langues, usages limités et recettes d'actions.")
    def resolution_monster(edition: str, monster: str, lang: Literal["en", "fr"] = "en",
                           version: str | None = Query(None, pattern=r"^\d+\.\d+\.\d+$")):
        return engine.monster(edition, monster, lang, version)

    @app.get("/api/v1/editions/{edition}/resolution/random-tables",
             description="Tables aléatoires de base du système (TA-1), en lecture seule : nom, catégorie, origine, statut et nombre de lignes. Tirage : action `roll_table` de /resolve.")
    def resolution_random_tables(edition: str, lang: Literal["en", "fr"] = "en",
                                 version: str | None = Query(None, pattern=r"^\d+\.\d+\.\d+$"),
                                 category: str | None = Query(None, max_length=40)):
        return engine.random_tables(edition, lang, version, category)

    @app.get("/api/v1/editions/{edition}/resolution/random-tables/{table:path}",
             description="Une table aléatoire de base avec ses lignes (texte ou référence, poids ou plage, renvoi, niveaux) et la règle d'où elle vient.")
    def resolution_random_table(edition: str, table: str, lang: Literal["en", "fr"] = "en",
                                version: str | None = Query(None, pattern=r"^\d+\.\d+\.\d+$")):
        return engine.random_table(edition, table, lang, version)

    @app.post("/api/v1/editions/{edition}/resolve",
              description="Résolution sans mémoire et sans tirage : roll_required, effects ou gm_referral. Voir docs/resolution-contract.md.")
    def resolve(edition: str, request: ResolveRequest, lang: Literal["en", "fr"] = "en"):
        return engine.resolve(edition, request.model_dump(mode="json"), lang)

    def principal(request: Request):
        return identity.bearer(request.headers.get("Authorization"))

    @app.get("/api/v1/editions/{edition}/translations",
             description="File de traduction (lot 7), lecture publique : propositions par statut (proposed, validated, rejected, superseded, revoked) ou demandes en attente (requested).")
    def translation_queue(edition: str, status: str = "proposed", target: str | None = Query(None, pattern=TARGET),
                          lang: Literal["en", "fr"] = "en", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        return translations.queue(edition, status, target, lang, limit, offset)

    @app.get("/api/v1/editions/{edition}/translations/status",
             description="Statut de règles (texte seul, proposée, validée, refusée), propositions en attente et demandes (RM-27).")
    def translation_status(edition: str, targets: str = Query(..., min_length=1, max_length=20000), lang: Literal["en", "fr"] = "en"):
        return translations.statuses(edition, [t for t in targets.split(",") if t], lang)

    @app.get("/api/v1/editions/{edition}/translations/rules/{target:path}",
             description="Texte FR/EN, recette actuelle, briques exécutables et exemples validés : ce que lit l'agent traducteur.")
    def translation_rule(edition: str, target: str, lang: Literal["en", "fr"] = "en"):
        return translations.rule(edition, target, lang)

    @app.post("/api/v1/editions/{edition}/translations/check",
              description="Contrôle à blanc d'une recette en briques (agent, règles maison de rpg-codex). Rien n'est enregistré.")
    def translation_check(edition: str, payload: dict = Body(...), lang: Literal["en", "fr"] = "en"):
        if set(payload) != {"target", "recipe"} or not isinstance(payload["target"], str):
            raise ValueError("Give target and recipe")
        return translations.check(edition, payload["target"], payload["recipe"], lang)

    @app.post("/api/v1/editions/{edition}/translations/requests",
              description="Préparation d'un univers ou d'un scénario (RM-30) : met dans la file les règles non validées. Scope rules:write.")
    def translation_requests(request: Request, edition: str, payload: dict = Body(...), lang: Literal["en", "fr"] = "en"):
        return translations.request(edition, payload, principal(request), lang)

    @app.post("/api/v1/editions/{edition}/translations", status_code=201,
              description="Proposition de traduction en briques par l'agent traducteur (statut proposed, non exécutée). Scope rules:write.")
    def translation_propose(request: Request, edition: str, payload: dict = Body(...), lang: Literal["en", "fr"] = "en"):
        return translations.propose(edition, payload, principal(request), lang)

    @app.get("/api/v1/editions/{edition}/translations/{translation_id}")
    def translation_get(edition: str, translation_id: int, lang: Literal["en", "fr"] = "en"):
        return translations.get(edition, translation_id, lang)

    @app.post("/api/v1/editions/{edition}/translations/{translation_id}/decision",
              description="Décision du gardien des règles : validate (recette corrigée possible), reject ou revoke. Scope rules:write.")
    def translation_decide(request: Request, edition: str, translation_id: int, payload: dict = Body(...),
                           lang: Literal["en", "fr"] = "en"):
        return translations.decide(edition, translation_id, payload, principal(request), lang)

    @app.get('/api/v1/editions/{edition}/check-rules',
             description='Table revue compétence → caractéristique des tests de caractéristique, avec empreinte sha256 épinglée par rpg-characters.')
    def check_rules(edition: str, lang: Literal['en', 'fr'] = 'en'):
        from rpg_rules.core.checks import check_rules
        return check_rules(repo, edition, lang)

    @app.get('/api/v1/editions/{edition}/progression-rules',
             description="Barème d'XP par facteur de puissance et seuils de niveau (Character Advancement), avec empreinte sha256.")
    def progression_rules(edition: str, lang: Literal['en', 'fr'] = 'en'):
        from rpg_rules.core.experience import progression_rules
        return progression_rules(repo, edition, lang)

    @app.get('/api/v1/editions/{edition}/progression/level',
             description="Niveau atteint pour un total d'XP, et seuil du niveau suivant.")
    def progression_level(edition: str, xp: int, lang: Literal['en', 'fr'] = 'en'):
        from rpg_rules.core.experience import progression_level
        return progression_level(repo, edition, xp, lang)

    @app.post('/api/v1/editions/{edition}/encounter-xp',
              description="XP d'une rencontre (profils ou FP des créatures vaincues) et part de chaque bénéficiaire, arrondie à l'inférieur.")
    def encounter_xp(edition: str, payload: dict = Body(...), lang: Literal['en', 'fr'] = 'en'):
        from rpg_rules.core.experience import encounter_xp
        return encounter_xp(repo, edition, payload, lang)

    @app.post('/api/v1/editions/{edition}/level-up/options',
              description="Montée de niveau guidée : ce qu'apporte le niveau suivant d'une classe (aptitudes, PV fixe ou plage du lancer, bonus de maîtrise) et les choix disponibles, à partir de l'état de progression validé.")
    def level_up_options(edition: str, payload: dict = Body(...), lang: Literal['en', 'fr'] = 'en',
                         version: str | None = Query(None, pattern=r'^\d+\.\d+\.\d+$')):
        from rpg_rules.core.level_up import options_endpoint
        return options_endpoint(repo, edition, payload, lang, version)

    @app.post('/api/v1/editions/{edition}/level-up/check',
              description="Vérifie des choix de montée de niveau (une étape) ou, avec complete=true, la montée entière ; renvoie valid, errors et la demande de transition validée.")
    def level_up_check(edition: str, payload: dict = Body(...), lang: Literal['en', 'fr'] = 'en',
                       version: str | None = Query(None, pattern=r'^\d+\.\d+\.\d+$')):
        from rpg_rules.core.level_up import check_endpoint
        return check_endpoint(repo, edition, payload, lang, version)

    @app.get("/api/v1/editions/{edition}/sections")
    def sections(edition: str, lang: Literal["en", "fr"] = "en"):
        return repo.sections(edition, lang)

    @app.get("/api/v1/editions/{edition}/sections/{section_id:path}")
    def section(edition: str, section_id: str, lang: Literal["en", "fr"] = "en"):
        return repo.get_section(edition, section_id, lang)

    @app.get("/api/v1/editions/{edition}/entity-types")
    def entity_types(edition: str, lang: Literal["en", "fr"] = "en"):
        return repo.entity_types(edition, lang)

    @app.get("/api/v1/editions/{edition}/entities", description="Filtres disponibles déclarés dans entity-types[].filters ; filtres non déclarés refusés.")
    def entities(request: Request, edition: str, type: str | None = None, q: str | None = None,
                 lang: Literal["en", "fr"] = "en", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        filters = {k: v for k, v in request.query_params.items() if k not in {"type", "q", "lang", "limit", "offset"}}
        return repo.query_entities(edition, type, q, lang, limit, offset, filters)

    @app.get("/api/v1/editions/{edition}/entities/{type}/{slug}")
    def entity(edition: str, type: str, slug: str, lang: Literal["en", "fr"] = "en"):
        return repo.get_entity(edition, type, slug, lang)

    @app.get("/api/v1/search")
    def search(q: str, lang: Literal["en", "fr"] = "en", edition: str | None = None, types: str | None = None,
               limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
        return repo.search(q, lang, edition, types.split(",") if types else None, limit, offset)

    app.router.routes.append(Route("/mcp", endpoint=mcp_app, methods=["GET", "POST", "DELETE"]))
    from rpg_rules.web.admin import register_admin
    from rpg_rules.web.routes import register_web
    register_admin(app, repo, translations, identity, security, transport=sso_transport)
    register_web(app, repo)
    original_openapi = app.openapi

    def documented_openapi():
        schema = original_openapi()
        operation = schema["paths"]["/api/v1/editions/{edition}/entities"]["get"]
        parameters = operation["parameters"]
        known = {p["name"] for p in parameters}
        definitions = {}
        for entity_type in repo._records(EntityType):
            for definition in entity_type.filters:
                definitions.setdefault(definition["name"], []).append((entity_type.edition_id, entity_type.key, definition))
        for name, variants in sorted(definitions.items()):
            if name in known:
                continue
            kinds = sorted({definition["type"] for _, _, definition in variants})
            filter_schema = {"type": kinds[0]} if len(kinds) == 1 else {"anyOf": [{"type": k} for k in kinds]}
            parameters.append({"name": name, "in": "query", "required": False, "schema": filter_schema,
                               "description": "Declared per edition/type; unavailable combinations return 422.",
                               "x-rpg-variants": [{"edition": ed, "type": typ, **definition} for ed, typ, definition in variants]})
            known.add(name)
        return schema

    app.openapi = documented_openapi
    return app
