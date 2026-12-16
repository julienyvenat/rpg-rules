"""Écrit le paquet de résolution non scellé 1.9.0 (hauteur et altitude), à sceller ensuite avec scripts/seal_resolution.py."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.heights_package import BASE, VERSION, build_heights_package, monster_speeds

edition = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"
target = edition / "resolution_versions" / f"{VERSION}.json"
if target.exists():
    raise SystemExit("Paquet déjà publié : publier une nouvelle version au lieu de le modifier")
base = json.loads((edition / f"resolution_versions/{BASE}.json").read_text(encoding="utf-8"))
monsters = json.loads((edition / "entities" / "monster.json").read_text(encoding="utf-8"))
package = build_heights_package(base, monster_speeds(monsters))
target.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(target)
