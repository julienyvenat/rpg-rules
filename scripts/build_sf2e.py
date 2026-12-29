"""Importe les règles de Starfinder seconde édition (CDC Systèmes de règles multiples, lot 4, SR-10) : états et actions
de Starfinder Player Core, depuis la transcription Foundry VTT sous licence ORC (docs/starfinder-2e.md) ; puis la
référence de création de personnage et la facette `character_creation` du module (YVE-505, scripts/sf2e_creation.py).

    curl -sL https://codeload.github.com/foundryvtt/pf2e/tar.gz/cdd522a98af56a92a2218c8e04c24a0fe18d11a3 | tar xz
    python scripts/build_sf2e.py pf2e-cdd522a98af56a92a2218c8e04c24a0fe18d11a3

Écrit sections.json, entity_types/, entities/, ingest_report.json et la facette `character_creation` de module.json
dans data/sf2e/player-core/. Les autres fichiers de l'édition (edition.json, le reste de module.json, paquet de
résolution) sont écrits à la main ou par scripts/build_sf2e_package.py.
"""
import hashlib
import json
import sys
from pathlib import Path

from rpg_rules.core.slug import slugify
from rpg_rules.ingest.foundry import drop_reserved, reserved_terms, to_markdown
from sf2e_creation import build as build_creation

COMMIT = "cdd522a98af56a92a2218c8e04c24a0fe18d11a3"
EDITION = "sf2e-player-core"
OUT = Path(__file__).resolve().parent.parent / "data" / "sf2e" / "player-core"
BOOK = "Starfinder Player Core"
# Réimpressions dans Starfinder Player Core d'entrées transcrites depuis ce livre (attribution de docs/starfinder-2e.md).
REPRINTED_FROM = "Pathfinder Player Core"
# Dossiers d'actions de Starfinder Player Core sans nom d'ascendance ni de classe (laissés à l'import de la référence).
ACTION_FOLDERS = ("basic", "skill", "exploration", "downtime")
COSTS = {"reaction": "reaction", "free": "free", "passive": None}

SECTIONS = [
    ("conditions", "Conditions",
     "Conditions from Starfinder Player Core. A condition with a value (such as frightened 2) applies that value; "
     "the GM rules on their effects at the table."),
    ("actions", "Actions",
     "Basic, skill, exploration and downtime actions from Starfinder Player Core. Each turn you have three actions "
     "and one reaction."),
]
# Après les sections de la référence de création (YVE-505), pour garder leur ordre.
CREATURES = [("creatures", "Creatures",
              "Creatures from Starfinder Alien Core, usable as the stat block of a non-player character (imported by "
              "scripts/build_sf2e_bestiary.py).")]

SCHEMAS = {
    "condition": {
        "properties": {"valued": {"type": "boolean"}},
        "required": ["valued"],
        "x-filters": [{"field": "valued", "name": "valued", "op": "eq", "type": "boolean"}],
        "x-label": {"en": "Condition", "fr": "État"},
    },
    "action": {
        "properties": {"category": {"enum": list(ACTION_FOLDERS)},
                       "cost": {"enum": ["1", "2", "3", "reaction", "free", None]},
                       "traits": {"items": {"type": "string"}, "type": "array"}},
        "required": ["category", "cost", "traits"],
        "x-filters": [{"field": "category", "name": "category", "op": "eq", "type": "string"},
                      {"field": "cost", "name": "cost", "op": "eq", "type": "string"}],
        "x-label": {"en": "Action", "fr": "Action"},
    },
}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(root):
    root = Path(root)
    duplicates = json.loads((root / "build" / "duplicates.json").read_text(encoding="utf-8"))
    reprinted = next(group["entries"] for group in duplicates if group["publication"] == BOOK)
    sources = []
    for name in reprinted["conditions"]:
        sources.append(("condition", None, root / "packs" / "pf2e" / "conditions" / f"{slugify(name)}.json"))
    sources += [("condition", None, path) for path in sorted((root / "packs" / "sf2e" / "conditions").glob("*.json"))]
    pf2e_actions = {path.stem: path for path in (root / "packs" / "pf2e" / "actions").rglob("*.json")}
    for name in reprinted["actions"]:
        path = pf2e_actions[slugify(name)]
        sources.append(("action", path.relative_to(root / "packs" / "pf2e" / "actions").parts[0], path))
    for folder in ACTION_FOLDERS:
        sources += [("action", folder, path) for path in sorted((root / "packs" / "sf2e" / "actions" / folder).rglob("*.json"))]

    entities = {"condition": {}, "action": {}}
    report = {"source": {"repository": "https://github.com/foundryvtt/pf2e", "commit": COMMIT}, "files": [],
              "skipped": [], "removed_sentences": []}
    for typ, folder, path in sources:
        raw = path.read_bytes()
        doc = json.loads(raw)
        system = doc["system"]
        publication = system.get("publication") or {}
        relative = str(path.relative_to(root))
        report["files"].append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest()})
        expected = BOOK if "/sf2e/" in relative else REPRINTED_FROM
        if publication.get("license") != "ORC" or publication.get("title") != expected:
            report["skipped"].append({"path": relative, "reason": f"not ORC {expected}"})
            continue
        if reserved_terms(doc["name"]):
            report["skipped"].append({"path": relative, "reason": "reserved name"})
            continue
        text, removed = drop_reserved(to_markdown(system["description"]["value"]))
        report["removed_sentences"] += [{"path": relative, "sentence": sentence} for sentence in removed]
        if typ == "condition":
            data = {"valued": bool((system.get("value") or {}).get("isValued"))}
        else:
            kind = (system.get("actionType") or {}).get("value")
            count = (system.get("actions") or {}).get("value")
            category = folder if folder in ACTION_FOLDERS else "basic"
            data = {"category": category, "cost": str(count) if kind == "action" and count else COSTS.get(kind),
                    "traits": sorted((system.get("traits") or {}).get("value") or [])}
        ref = f"{typ}/{slugify(doc['name'])}"
        if ref in entities[typ]:
            report["skipped"].append({"path": relative, "reason": f"duplicate {ref}"})
            continue
        entities[typ][ref] = {"edition_id": EDITION, "id": ref, "type": typ, "section_id": f"{typ}s",
                              "name": {"en": doc["name"]}, "data": data, "localized": {"en": {}},
                              "text_md": {"en": text}, "page": {"en": None}, "refs": []}

    more, schemas, sections, creation = build_creation(root, EDITION, report)
    entities.update(more)
    for typ, schema in (SCHEMAS | schemas).items():
        write(OUT / "entity_types" / f"{typ}.schema.json",
              {"$id": f"rpg-rules:{EDITION}:{typ}", "$schema": "https://json-schema.org/draft/2020-12/schema",
               "additionalProperties": False, "title": typ, "type": "object", **schema})
        write(OUT / "entities" / f"{typ}.json", [entities[typ][ref] for ref in sorted(entities[typ])])
    write(OUT / "sections.json", [{"edition_id": EDITION, "id": sid, "parent_id": None, "order": order, "depth": 1,
                                   "title": {"en": title}, "body_md": {"en": body}, "page": {"en": None}}
                                  for order, (sid, title, body) in enumerate(SECTIONS + sections + CREATURES, start=1)])
    module = json.loads((OUT / "module.json").read_text(encoding="utf-8"))
    module["facets"]["character_creation"] = {"package": [], "data": creation, "routes": ["entities"]}
    # Ordre des facettes imposé (SR-1) : pas de tri des clés ici.
    (OUT / "module.json").write_text(json.dumps(module, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["files"].sort(key=lambda item: item["path"])
    report["counts"] = {typ: len(items) for typ, items in entities.items()}
    write(OUT / "ingest_report.json", report)
    print(report["counts"], len(report["skipped"]), "skipped,", len(report["removed_sentences"]), "sentences removed")


if __name__ == "__main__":
    main(sys.argv[1])
