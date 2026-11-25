from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _ingest(args: argparse.Namespace) -> int:
    from .ingest.build import IngestError, ingest_en, ingest_fr

    cache = None if args.no_cache else Path(args.cache)
    run = ingest_en if args.lang == "en" else ingest_fr
    try:
        report = run(Path(args.sources), Path(args.out), cache)
    except IngestError as e:
        print(str(e), file=sys.stderr)
        return 1
    for lang in ("en", "fr"):
        if lang not in report:
            continue
        print(f"[{lang}] sections : {report[lang]['sections']}")
        for key, t in report[lang]["types"].items():
            print(f"[{lang}] {key} : {t['count']} (référence : {t['expected']})")
    if "pairing" in report:
        print(f"appariement FR-EN : {report['pairing']['pairs']} entités")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rpg-rules", description="Plateforme de règles de JDR")
    sub = parser.add_subparsers(dest="command", required=True)
    ing = sub.add_parser("ingest", help="importer les PDF sources vers data/")
    ing.add_argument("--lang", choices=["en", "fr"], required=True)
    ing.add_argument("--sources", default=str(ROOT / "sources"))
    ing.add_argument("--out", default=str(ROOT / "data"))
    ing.add_argument("--cache", default=str(ROOT / ".cache"))
    ing.add_argument("--no-cache", action="store_true")
    ing.set_defaults(func=_ingest)
    from .core.database import DEFAULT_DATA, DEFAULT_DB
    db = sub.add_parser("build-db", help="reconstruire SQLite et l'index FTS5 depuis data/")
    db.add_argument("--data", type=Path, default=DEFAULT_DATA)
    db.add_argument("--db", type=Path, default=DEFAULT_DB)
    db.set_defaults(func=_build_db)
    serve = sub.add_parser("serve", help="servir le web, l'API et le MCP HTTP")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--data", type=Path, default=DEFAULT_DATA)
    serve.add_argument("--db", type=Path, default=DEFAULT_DB)
    serve.set_defaults(func=_serve)
    mcp = sub.add_parser("mcp", help="servir les outils MCP en stdio")
    mcp.add_argument("--data", type=Path, default=DEFAULT_DATA)
    mcp.add_argument("--db", type=Path, default=DEFAULT_DB)
    mcp.set_defaults(func=_mcp)
    args = parser.parse_args(argv)
    return args.func(args)


def _build_db(args):
    from .core.database import build_database
    try:
        counts = build_database(args.data, args.db)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Base reconstruite : {counts}")
    return 0


def _serve(args):
    import uvicorn
    from .api.app import create_app
    from .core.observability import LOG_CONFIG
    uvicorn.run(create_app(args.data, args.db), host=args.host, port=args.port,
                log_config=LOG_CONFIG, access_log=False)
    return 0


def _mcp(args):
    from .core.observability import configure_logging
    configure_logging()
    from .core.database import build_database
    from .core.repository import Repository
    from .mcp.server import create_mcp
    build_database(args.data, args.db)
    repo = Repository(args.db)
    try:
        create_mcp(repo, args.data).run(transport="stdio")
    finally:
        repo.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
