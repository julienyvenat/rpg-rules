"""Écrit le paquet de résolution non scellé (lots 3 et 5), à sceller ensuite avec scripts/seal_resolution.py."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.resolution_package import BASE, VERSION, build_package

edition = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"
target = edition / "resolution_versions" / f"{VERSION}.json"
if target.exists():
    raise SystemExit("Paquet déjà publié : publier une nouvelle version au lieu de le modifier")
base = json.loads((edition / "resolution_versions" / f"{BASE}.json").read_text(encoding="utf-8"))
monsters = json.loads((edition / "entities" / "monster.json").read_text(encoding="utf-8"))
target.write_text(json.dumps(build_package(base, monsters), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(target)
