"""Écrit le paquet de résolution non scellé 1.6.0 (charge transportée, identification), à sceller ensuite avec scripts/seal_resolution.py."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.inventory_package import BASE, VERSION, build_inventory_package

edition = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"
target = edition / "resolution_versions" / f"{VERSION}.json"
if target.exists():
    raise SystemExit("Paquet déjà publié : publier une nouvelle version au lieu de le modifier")
base = json.loads((edition / f"resolution_versions/{BASE}.json").read_text(encoding="utf-8"))
package = build_inventory_package(base)
target.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(target)
