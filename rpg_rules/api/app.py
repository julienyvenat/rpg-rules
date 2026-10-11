from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import os

from fastapi import FastAPI, Query, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Route

from rpg_rules.core.database import DEFAULT_DATA, DEFAULT_DB, build_database
from rpg_rules.core.repository import NotFound, Repository


def create_app(data_dir: Path = DEFAULT_DATA, db_path: Path = DEFAULT_DB, rebuild: bool = True) -> FastAPI:
    if rebuild or not Path(db_path).exists():
        build_database(data_dir, db_path)
    repo = Repository(db_path)
    from rpg_rules.mcp.server import create_mcp
    from mcp.server.transport_security import TransportSecuritySettings
    mcp = create_mcp(repo)
    allowed_hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "[::1]", "[::1]:*"]
    allowed_hosts.extend(h.strip() for h in os.environ.get("RULES_ALLOWED_HOSTS", "").split(",") if h.strip())
    mcp_app = mcp.streamable_http_app(json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts,
            allowed_origins=["http://localhost:*", "http://127.0.0.1:*"]))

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

    @app.get("/api/docs", include_in_schema=False)
    def documentation():
        return get_swagger_ui_html(openapi_url=app.openapi_url, title="rpg-rules API",
                                  swagger_js_url="/static/swagger-ui-bundle.js",
                                  swagger_css_url="/static/swagger-ui.css",
                                  swagger_favicon_url="/static/favicon.svg")

    def error(request, detail, status):
        lang = request.query_params.get("lang")
        lang = lang if lang in ("en", "fr") else None
        edition = request.path_params.get("edition")
        try:
            metadata = repo.metadata(edition, lang)
        except NotFound:
            metadata = repo.metadata(lang=lang)
        return JSONResponse({"detail": str(detail), **metadata}, status_code=status)

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound):
        return error(request, exc, 404)

    @app.exception_handler(ValueError)
    async def invalid(request: Request, exc: ValueError):
        return error(request, exc, 422)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        return error(request, "Paramètres invalides", 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return error(request, exc.detail, exc.status_code)

    @app.get("/api/v1/systems")
    def systems(lang: str | None = None):
        return repo.systems(lang)

    @app.get("/api/v1/editions")
    def editions(lang: str | None = None):
        return repo.editions(lang)

    @app.get("/api/v1/editions/{edition}")
    def get_edition(edition: str, lang: str | None = None):
        return repo.get_edition(edition, lang)

    @app.get("/api/v1/editions/{edition}/sections")
    def sections(edition: str, lang: str | None = None):
        return repo.sections(edition, lang)

    @app.get("/api/v1/editions/{edition}/sections/{section_id:path}")
    def section(edition: str, section_id: str, lang: str | None = None):
        return repo.get_section(edition, section_id, lang)

    @app.get("/api/v1/editions/{edition}/entity-types")
    def entity_types(edition: str, lang: str | None = None):
        return repo.entity_types(edition, lang)

    @app.get("/api/v1/editions/{edition}/entities", description="Filtres disponibles déclarés dans entity-types[].filters ; filtres non déclarés refusés.")
    def entities(request: Request, edition: str, type: str | None = None, q: str | None = None,
                 lang: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        filters = {k: v for k, v in request.query_params.items() if k not in {"type", "q", "lang", "limit", "offset"}}
        return repo.query_entities(edition, type, q, lang, limit, offset, filters)

    @app.get("/api/v1/editions/{edition}/entities/{type}/{slug}")
    def entity(edition: str, type: str, slug: str, lang: str | None = None):
        return repo.get_entity(edition, type, slug, lang)

    @app.get("/api/v1/search")
    def search(q: str, lang: str | None = None, edition: str | None = None, types: str | None = None,
               limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0)):
        return repo.search(q, lang, edition, types.split(",") if types else None, limit, offset)

    app.router.routes.append(Route("/mcp", endpoint=mcp_app, methods=["GET", "POST", "DELETE"]))
    from rpg_rules.web.routes import register_web
    register_web(app, repo)
    return app
