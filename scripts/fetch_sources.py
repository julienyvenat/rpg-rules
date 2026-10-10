#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from rpg_rules.ingest.sources import SOURCES  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(lang: str, dest_dir: Path, timeout: float) -> bool:
    src = SOURCES[lang]
    dest = dest_dir / src["filename"]
    if dest.exists():
        digest = sha256_file(dest)
        if digest == src["sha256"]:
            print(f"[{lang}] {dest.name} présent, sha256 conforme")
            return True
        print(f"[{lang}] {dest.name} présent mais sha256 inattendu ({digest}) : fichier laissé en place", file=sys.stderr)
        return False
    dest_dir.mkdir(parents=True, exist_ok=True)
    print(f"[{lang}] téléchargement de {src['url']}")
    with tempfile.NamedTemporaryFile(dir=dest_dir, prefix=".fetch-", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        req = urllib.request.Request(src["url"], headers={"User-Agent": "rpg-rules/fetch_sources"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp_path, "wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(chunk)
        digest = sha256_file(tmp_path)
        if digest != src["sha256"]:
            print(f"[{lang}] sha256 inattendu : {digest} (attendu {src['sha256']})", file=sys.stderr)
            return False
        tmp_path.chmod(0o644)
        tmp_path.replace(dest)
        print(f"[{lang}] {dest.name} enregistré, sha256 conforme")
        return True
    except OSError as e:
        print(f"[{lang}] échec du téléchargement : {e}", file=sys.stderr)
        return False
    finally:
        tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Télécharge les PDF sources du SRD 5.2.1 s'ils manquent")
    parser.add_argument("--dest", default=str(ROOT / "sources"))
    parser.add_argument("--lang", choices=sorted(SOURCES), action="append")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    ok = all([fetch(lang, Path(args.dest), args.timeout) for lang in (args.lang or sorted(SOURCES))])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
