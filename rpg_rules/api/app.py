from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import os
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, Query, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Route

from rpg_rules.core.database import DEFAULT_DATA, DEFAULT_DB, build_database
from rpg_rules.core.repository import NotFound, Repository
from rpg_rules.core.models import EntityType
from rpg_rules.core.mechanics import MechanicsResponse
from rpg_rules.core.observability import LOGGER, REQUEST_ID, configure_logging
from rpg_rules.engine import Engine
from rpg_rules.engine.contract import ResolveRequest


def create_app(data_dir: Path = DEFAULT_DATA, db_path: Path = DEFAULT_DB, rebuild: bool = True) -> FastAPI:
    configure_logging()
    if rebuild or not Path(db_path).exists():
        build_database(data_dir, db_path)
    repo = Repository(db_path)
    engine = Engine(repo, data_dir)
    from rpg_rules.mcp.server import create_mcp
    from mcp.server.transport_security import TransportSecuritySettings
    mcp = create_mcp(repo, engine=engine)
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

    @app.middleware("http")
    async def correlated_request(request, call_next):
        try:
            request_id = str(UUID(request.headers.get("X-Request-ID", "")))
        except (ValueError, AttributeError):
            request_id = str(uuid4())
        request.state.request_id = request_id
        context_token = REQUEST_ID.set(request_id)
        start = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            response = error(request, 500)
        finally:
            REQUEST_ID.reset(context_token)
        response.headers["X-Request-ID"] = request_id
        route = request.scope.get("route")
        LOGGER.info("HTTP request completed", extra={"event": "http_request", "request_id": request_id,
                    "method": request.method, "route": getattr(route, "path", "unmatched"),
                    "status": response.status_code, "duration_ms": round((perf_counter()-start)*1000, 3)})
        return response

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok", "service": "rpg-rules"}

    @app.get("/api/docs", include_in_schema=False)
    def documentation():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title="rpg-rules API",
                                  swagger_js_url="/static/swagger-ui-bundle.js",
                                  swagger_css_url="/static/swagger-ui.css",
                                  swagger_favicon_url="/static/favicon.svg")

    def error(request, status, headers=None):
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
        return JSONResponse({"error": {"code": code, "message": messages[lang].get(status, "Request failed"), "details": []},
                             "request_id": request.state.request_id, "lang": lang, **metadata}, status_code=status, headers=headers)

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound):
        return error(request, 404)

    @app.exception_handler(ValueError)
    async def invalid(request: Request, exc: ValueError):
        return error(request, 422)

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

    @app.get("/api/v1/editions/{edition}/resolution",
             description="Paquet de résolution versionné (noyau, actions, échelle des DD, jet de groupe, vocabulaire de briques).")
    def resolution_catalog(edition: str, lang: Literal["en", "fr"] = "en",
                           version: str | None = Query(None, pattern=r"^\d+\.\d+\.\d+$")):
        return engine.catalog(edition, lang, version)

    @app.get("/api/v1/editions/{edition}/resolution/monsters/{monster:path}",
             description="Profil de règles d'un monstre : immunités, résistances, vulnérabilités, langues, usages limités et recettes d'actions.")
    def resolution_monster(edition: str, monster: str, lang: Literal["en", "fr"] = "en",
                           version: str | None = Query(None, pattern=r"^\d+\.\d+\.\d+$")):
        return engine.monster(edition, monster, lang, version)

    @app.post("/api/v1/editions/{edition}/resolve",
              description="Résolution sans mémoire et sans tirage : roll_required, effects ou gm_referral. Voir docs/resolution-contract.md.")
    def resolve(edition: str, request: ResolveRequest, lang: Literal["en", "fr"] = "en"):
        return engine.resolve(edition, request.model_dump(mode="json"), lang)

    @app.get('/api/v1/editions/{edition}/check-rules',
             description='Table revue compétence → caractéristique des tests de caractéristique, avec empreinte sha256 épinglée par rpg-characters.')
    def check_rules(edition: str, lang: Literal['en', 'fr'] = 'en'):
        from rpg_rules.core.checks import check_rules
        return check_rules(repo, edition, lang)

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
    from rpg_rules.web.routes import register_web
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
