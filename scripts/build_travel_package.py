"""Écrit le paquet de résolution non scellé 1.12.0 (voyages : terrain, route et monture), à sceller ensuite avec scripts/seal_resolution.py."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.travel_package import BASE, VERSION, build_travel_package

edition = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"
target = edition / "resolution_versions" / f"{VERSION}.json"
if target.exists():
    raise SystemExit("Paquet déjà publié : publier une nouvelle version au lieu de le modifier")
base = json.loads((edition / f"resolution_versions/{BASE}.json").read_text(encoding="utf-8"))
target.write_text(json.dumps(build_travel_package(base), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(target)
