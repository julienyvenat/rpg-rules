"""Écrit le paquet de résolution non scellé 1.10.0 (tables aléatoires), à sceller ensuite avec scripts/seal_resolution.py."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.ingest.random_tables_package import BASE, VERSION, build_random_tables_package

edition = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"
target = edition / "resolution_versions" / f"{VERSION}.json"
if target.exists():
    raise SystemExit("Paquet déjà publié : publier une nouvelle version au lieu de le modifier")


def load(name):
    return json.loads((edition / name).read_text(encoding="utf-8"))


sections = {section["id"]: section for section in load("sections.json")}
package = build_random_tables_package(load(f"resolution_versions/{BASE}.json"), sections,
                                      load("entities/monster.json"), load("entities/magic_item.json"))
target.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(target)
