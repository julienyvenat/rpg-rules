"""Importe des créatures de Starfinder seconde édition (CDC Systèmes de règles multiples, SR-1 et SR-3, YVE-506) :
blocs de statistiques de Starfinder Alien Core, depuis la même transcription Foundry VTT sous licence ORC que
scripts/build_sf2e.py (docs/starfinder-2e.md, §2 bis).

    python scripts/build_sf2e_bestiary.py pf2e-cdd522a98af56a92a2218c8e04c24a0fe18d11a3

Seules les créatures de CREATURES sont importées : des noms génériques, relus un à un. Le reste d'Alien Core nomme des
organisations, des peuples ou des lieux de l'univers (Reserved Material), ou attend sa relecture. Le texte d'ambiance
(« publicNotes ») n'est jamais repris ; le texte des capacités passe par le filtre des termes réservés.

Écrit entity_types/monster.schema.json, entities/monster.json et bestiary_report.json dans data/sf2e/player-core/ ;
les profils de règles des créatures vont dans le paquet de résolution (scripts/build_sf2e_package.py).
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from rpg_rules.core.slug import slugify
from rpg_rules.ingest.foundry import drop_reserved, reserved_terms, to_markdown

EDITION = "sf2e-player-core"
OUT = Path(__file__).resolve().parent.parent / "data" / "sf2e" / "player-core"
BOOK = "Starfinder Alien Core"
PACK = Path("packs") / "sf2e" / "alien-core-bestiary"
# Relues une à une le 29/12/2026 : nom descriptif, sans organisation, peuple, lieu ni personnage de l'univers.
CREATURES = (
    "animated-firearm", "animated-tech-armor", "assembly-ooze", "biotech-giant", "blight-drake", "cloud-ray",
    "cloud-skate", "cybernetic-zombie", "demolition-class-assassin-robot", "dust-manta", "dust-worm",
    "electrovore", "elimination-class-assassin-robot", "ferrofluid-ooze", "flayer-leech", "glass-serpent",
    "hardlight-havoc", "hardlight-mascot", "hardlight-scamp", "irradiated-undead-charger", "line-class-soldier-robot",
    "malevolent-ai", "moon-giant", "mutant-troll", "observer-class-security-robot", "plasma-ooze",
    "protection-class-security-robot", "ravenous-drake", "repair-class-security-robot", "scavenger-slime", "scrap-rat",
    "shipbreaker", "snoop-class-infiltrator-robot", "tool-rat", "vanguard-class-soldier-robot", "void-ooze",
    "void-zombie", "warp-troll",
)
SIZES = {"tiny": 1, "sm": 1, "med": 1, "lg": 2, "huge": 3, "grg": 4}
SAVES = ("fortitude", "reflex", "will")
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
SPEEDS = ("fly", "climb", "swim", "burrow")
COSTS = {"reaction": "reaction", "free": "free", "passive": None}

SCHEMA = {
    "properties": {
        "level": {"type": "integer"},
        "size": {"type": "string"},
        "size_cells": {"type": "integer", "minimum": 1},
        "traits": {"items": {"type": "string"}, "type": "array"},
        "ac": {"type": "integer"},
        "hp": {"properties": {"average": {"type": "integer", "minimum": 1}}, "required": ["average"], "type": "object"},
        "perception": {"type": "integer"},
        "initiative": {"properties": {"mod": {"type": "integer"}, "statistic": {"type": "string"}},
                       "required": ["mod", "statistic"], "type": "object"},
        "speed": {"properties": {key: {"type": ["integer", "null"], "minimum": 0} for key in ("walk", *SPEEDS)},
                  "required": ["walk"], "type": "object"},
        "saves": {"properties": {key: {"type": "integer"} for key in SAVES}, "required": list(SAVES), "type": "object"},
        "abilities": {"properties": {key: {"type": "integer"} for key in ABILITIES}, "required": list(ABILITIES), "type": "object"},
        "skills": {"additionalProperties": {"type": "integer"}, "type": "object"},
        "languages": {"items": {"type": "string"}, "type": "array"},
        "strikes": {"items": {"properties": {"name": {"type": "string"}, "bonus": {"type": "integer"},
                                             "damage": {"type": "string"}, "traits": {"items": {"type": "string"}, "type": "array"}},
                              "required": ["name", "bonus", "damage", "traits"], "type": "object"}, "type": "array"},
        "condition_immunities": {"items": {"type": "string"}, "type": "array"},
        "damage_immunities": {"items": {"type": "string"}, "type": "array"},
        "damage_resistances": {"items": {"type": "string"}, "type": "array"},
        "damage_weaknesses": {"items": {"type": "string"}, "type": "array"},
        "action_counts": {"properties": {"actions": {"type": "integer", "minimum": 0}}, "required": ["actions"], "type": "object"},
    },
    "required": ["level", "size", "size_cells", "traits", "ac", "hp", "perception", "initiative", "speed", "saves",
                 "abilities", "skills", "languages", "strikes", "condition_immunities", "damage_immunities",
                 "damage_resistances", "damage_weaknesses", "action_counts"],
    "x-filters": [{"field": "level", "name": "level", "op": "eq", "type": "integer"},
                  {"field": "size", "name": "size", "op": "eq", "type": "string"}],
    "x-label": {"en": "Creature", "fr": "Créature"},
}


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def signed(value):
    return f"+{value}" if value >= 0 else str(value)


def strike(item):
    system = item["system"]
    rolls = system.get("damageRolls") or {}
    damage = " plus ".join(f"{roll['damage']} {roll.get('damageType') or ''}".strip() for roll in rolls.values())
    traits = sorted((system.get("traits") or {}).get("value") or [])
    return {"name": item["name"], "bonus": int((system.get("bonus") or {}).get("value") or 0), "damage": damage, "traits": traits}


def text_of(system, conditions):
    """Description des capacités et immunités en types de l'édition : un état connu va dans les immunités d'états."""
    immunities = [entry["type"] for entry in (system["attributes"].get("immunities") or [])]
    return ([f"condition/{slugify(kind)}" for kind in immunities if f"condition/{slugify(kind)}" in conditions],
            [kind for kind in immunities if f"condition/{slugify(kind)}" not in conditions])


def creature(doc, conditions, report, relative):
    system = doc["system"]
    attributes = system["attributes"]
    speeds = {entry["type"]: entry["value"] for entry in (attributes["speed"].get("otherSpeeds") or [])}
    statistic = (system.get("initiative") or {}).get("statistic") or "perception"
    initiative = system["perception"]["mod"] if statistic == "perception" else system["skills"][statistic]["base"]
    actions = []
    for item in doc["items"]:
        if item["type"] in ("melee", "ranged", "action") and reserved_terms(item["name"]):
            report["removed_abilities"].append({"path": relative, "name": item["name"]})
            continue
        if item["type"] in ("melee", "ranged"):
            found = strike(item)
            traits = f" ({', '.join(found['traits'])})" if found["traits"] else ""
            actions.append({"name": item["name"], "text_md": f"Strike {signed(found['bonus'])}{traits}, **Damage** {found['damage']}"})
        elif item["type"] == "action":
            body, removed = drop_reserved(to_markdown((item["system"].get("description") or {}).get("value") or ""))
            report["removed_sentences"] += [{"path": relative, "sentence": sentence} for sentence in removed]
            kind = (item["system"].get("actionType") or {}).get("value")
            count = (item["system"].get("actions") or {}).get("value")
            cost = str(count) if kind == "action" and count else COSTS.get(kind)
            actions.append({"name": item["name"] + (f" [{cost}]" if cost else ""), "text_md": body or item["name"]})
    strikes = [strike(item) for item in doc["items"] if item["type"] in ("melee", "ranged") and not reserved_terms(item["name"])]
    condition_immunities, damage_immunities = text_of(system, conditions)
    data = {
        "level": system["details"]["level"]["value"], "size": system["traits"]["size"]["value"],
        "size_cells": SIZES[system["traits"]["size"]["value"]], "traits": sorted(system["traits"]["value"]),
        "ac": attributes["ac"]["value"], "hp": {"average": attributes["hp"]["max"]},
        "perception": system["perception"]["mod"], "initiative": {"mod": initiative, "statistic": statistic},
        "speed": {"walk": attributes["speed"]["value"], **{key: speeds.get(key) for key in SPEEDS}},
        "saves": {key: system["saves"][key]["value"] for key in SAVES},
        "abilities": {key: system["abilities"][key]["mod"] for key in ABILITIES},
        "skills": {key: value["base"] for key, value in sorted((system.get("skills") or {}).items())},
        "languages": sorted(system["details"]["languages"].get("value") or []),
        "strikes": strikes, "condition_immunities": condition_immunities, "damage_immunities": damage_immunities,
        "damage_resistances": [f"{e['type']} {e['value']}" for e in (attributes.get("resistances") or [])],
        "damage_weaknesses": [f"{e['type']} {e['value']}" for e in (attributes.get("weaknesses") or [])],
        "action_counts": {"actions": len(actions)},
    }
    lines = [f"Creature {data['level']} ({data['size']}; {', '.join(data['traits'])})",
             f"**Perception** {signed(data['perception'])}; **AC** {data['ac']}; "
             f"**Fort** {signed(data['saves']['fortitude'])}, **Ref** {signed(data['saves']['reflex'])}, "
             f"**Will** {signed(data['saves']['will'])}; **HP** {data['hp']['average']}",
             "**Speed** " + ", ".join(f"{key} {value} feet" for key, value in data["speed"].items() if value)]
    text = "\n\n".join(lines + [f"**{action['name']}** {action['text_md']}" for action in actions])
    return data, {"actions": actions}, text


def main(root):
    root = Path(root)
    conditions = {c["id"] for c in json.loads((OUT / "entities" / "condition.json").read_text(encoding="utf-8"))}
    report = {"source": {"repository": "https://github.com/foundryvtt/pf2e", "pack": str(PACK), "book": BOOK,
                         "commit": "cdd522a98af56a92a2218c8e04c24a0fe18d11a3"},
              "files": [], "removed_abilities": [], "removed_sentences": []}
    entities = []
    for slug in CREATURES:
        path = root / PACK / f"{slug}.json"
        raw = path.read_bytes()
        doc = json.loads(raw)
        relative = str(path.relative_to(root))
        publication = doc["system"]["details"].get("publication") or {}
        if doc["type"] != "npc" or publication.get("license") != "ORC" or publication.get("title") != BOOK:
            raise SystemExit(f"{relative}: not an ORC creature of {BOOK}")
        if reserved_terms(doc["name"]):
            raise SystemExit(f"{relative}: reserved name {doc['name']}")
        report["files"].append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest()})
        data, localized, text = creature(doc, conditions, report, relative)
        ref = f"monster/{slugify(doc['name'])}"
        entities.append({"edition_id": EDITION, "id": ref, "type": "monster", "section_id": "creatures",
                         "name": {"en": doc["name"]}, "data": data, "localized": {"en": localized},
                         "text_md": {"en": text}, "page": {"en": None}, "refs": []})
    if len({e["id"] for e in entities}) != len(entities) or any(re.search(r"@UUID|\[\[/", e["text_md"]["en"]) for e in entities):
        raise SystemExit("duplicate creature or Foundry markup left")
    write(OUT / "entity_types" / "monster.schema.json",
          {"$id": f"rpg-rules:{EDITION}:monster", "$schema": "https://json-schema.org/draft/2020-12/schema",
           "additionalProperties": False, "title": "monster", "type": "object", **SCHEMA})
    write(OUT / "entities" / "monster.json", sorted(entities, key=lambda e: e["id"]))
    report["counts"] = {"monster": len(entities)}
    write(OUT / "bestiary_report.json", report)
    print(report["counts"], len(report["removed_abilities"]), "abilities and", len(report["removed_sentences"]), "sentences removed")


if __name__ == "__main__":
    main(sys.argv[1])
