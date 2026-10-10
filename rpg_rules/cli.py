from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _ingest(args: argparse.Namespace) -> int:
    from .ingest.build import IngestError, ingest_en

    if args.lang != "en":
        print("L'import FR n'est pas encore disponible (phase 3).", file=sys.stderr)
        return 2
    cache = None if args.no_cache else Path(args.cache)
    try:
        report = ingest_en(Path(args.sources), Path(args.out), cache)
    except IngestError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"sections : {report['en']['sections']} (sommaire : {report['en']['toc_entries']} entrées)")
    for key, t in report["en"]["types"].items():
        print(f"{key} : {t['count']} (référence : {t['expected']})")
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
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
