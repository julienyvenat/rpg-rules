"""Paquet de résolution de Starfinder seconde édition (CDC Systèmes de règles multiples, lot 4, SR-14 ; 1.1.0 : YVE-506).

Noyau `d20_degrees` : trois tests, quatre degrés de réussite, critique à ±10, 20 et 1 naturels qui déplacent d'un degré,
bonus et malus typés, aucun avantage. 1.0.0 (lot 4) : états importés (scripts/build_sf2e.py) en `text_only`.
1.1.0 : actions d'états, recettes validées des états qui changent un test (CONDITIONS, malus typés côté lanceur ou côté
défense), profils de règles des créatures (scripts/build_sf2e_bestiary.py) et formes de zones. Les autres états restent
`text_only`. Écrit le paquet non scellé ; le sceller ensuite avec scripts/seal_resolution.py. Un paquet publié n'est
jamais réécrit : ce script écrit la dernière version.
"""
import json
from pathlib import Path

EDITION_DIR = Path(__file__).resolve().parent.parent / "data" / "sf2e" / "player-core"
SOURCE = "Starfinder Player Core (ORC License), adapted by rpg-rules"
ATTRIBUTION = "Starfinder Player Core © 2025 Paizo Inc., Authors: Jessica Catalan, Thurston Hillman, Jenny Jarzabski, " \
              "Mike Kimmel, and Dustin Knight. Licensed under the ORC License."
NOTE = {"en": "Summary of the Licensed Material written by rpg-rules.",
        "fr": "Résumé du Licensed Material rédigé et traduit par rpg-rules."}
TESTS = ("ability_check", "saving_throw", "attack_roll")
VERSION = "1.1.0"
CONDITION_ACTIONS = ("apply_condition", "remove_condition", "condition_event", "describe_conditions", "expire_conditions")
AUTHOR = "Ingénieur JDR (encodage manuel, YVE-506)"
VALIDATOR = "Relecture indépendante (YVE-506) ; à confirmer par le gardien des règles"
ALL = list(TESTS)


def penalty(applies_to, value, kind, scope="self", abilities=None, per_level=False):
    """Malus typé à des tests de la créature (`self`) ou à sa CA contre une attaque (`against`)."""
    brick = {"brick": "effect.d20_modifier", "applies_to": applies_to, "value": value, "type": kind, "scope": scope}
    return {**brick, **({"abilities": abilities} if abilities else {}), **({"per_level": True} if per_level else {})}


def valued(abilities=None, defense=True, tests=ALL):
    """État à valeur (frightened 2…) : malus de statut égal à la valeur à ces tests, et à la CA si `defense`."""
    out = [penalty(tests, -1, "status", abilities=abilities, per_level=True)]
    return out + ([penalty(["attack_roll"], -1, "status", scope="against", per_level=True)] if defense else [])


def note(en, fr):
    return {"en": en, "fr": fr}


OFF_GUARD = [penalty(["attack_roll"], -2, "circumstance", scope="against")]
# Recettes relues contre le texte importé (entities/condition.json). Ce qui n'entre dans aucune brique va au MJ.
CONDITIONS = {
    "condition/off-guard": {"effects": OFF_GUARD},
    "condition/frightened": {"stacking": "strongest", "effects": valued(), "gm_notes": note(
        "Unless specified otherwise, at the end of each of your turns, the value decreases by 1. The penalty also "
        "applies to your other DCs (spells, class DC).",
        "Sauf mention contraire, la valeur baisse de 1 à la fin de chacun de vos tours. Le malus s'applique aussi à vos "
        "autres DD (sorts, DD de classe).")},
    "condition/sickened": {"stacking": "strongest", "effects": valued(), "gm_notes": note(
        "You can't willingly ingest anything. You can spend an action retching to attempt a Fortitude save against the "
        "DC of the effect: on a success, the value decreases by 1 (by 2 on a critical success). The penalty also applies "
        "to your other DCs.",
        "Vous ne pouvez rien ingérer volontairement. Vous pouvez dépenser une action à vomir pour tenter un jet de "
        "Vigueur contre le DD de l'effet : en cas de succès, la valeur baisse de 1 (de 2 sur un succès critique). Le "
        "malus s'applique aussi à vos autres DD.")},
    "condition/clumsy": {"stacking": "strongest", "effects": valued(abilities=["dex", "reflex"]), "gm_notes": note(
        "Dexterity-based rolls and DCs only: AC, Reflex saves, ranged attack rolls, Acrobatics, Stealth, Thievery.",
        "Jets et DD fondés sur la Dextérité seulement : CA, Réflexes, attaques à distance, Acrobaties, Discrétion, "
        "Vol.")},
    "condition/enfeebled": {"stacking": "strongest", "effects": valued(abilities=["str"], defense=False,
                                                                       tests=["ability_check", "attack_roll"]),
                            "gm_notes": note(
        "Strength-based rolls and DCs: Strength-based melee attack rolls and damage rolls, Athletics.",
        "Jets et DD fondés sur la Force : attaques au corps à corps et dégâts fondés sur la Force, Athlétisme.")},
    "condition/drained": {"stacking": "strongest", "effects": valued(abilities=["con", "fortitude"], defense=False,
                                                                     tests=["ability_check", "saving_throw"]),
                          "gm_notes": note(
        "You lose Hit Points equal to your level times the drained value, and your maximum Hit Points are reduced by "
        "the same amount. A full night's rest decreases the value by 1.",
        "Vous perdez des Points de vie égaux à votre niveau multiplié par la valeur, et vos PV maximum baissent "
        "d'autant. Une nuit de repos complète baisse la valeur de 1.")},
    "condition/stupefied": {"stacking": "strongest", "effects": valued(abilities=["int", "wis", "cha", "will"], defense=False),
                            "gm_notes": note(
        "Intelligence, Wisdom and Charisma-based rolls and DCs, including Will saves, spell attack rolls and spell DCs. "
        "Casting a spell requires a DC 5 + value flat check, or the spell is lost.",
        "Jets et DD fondés sur l'Intelligence, la Sagesse ou le Charisme, Volonté, attaques et DD de sort compris. "
        "Lancer un sort demande un test nu DD 5 + valeur, sinon le sort est perdu.")},
    "condition/prone": {"includes": ["condition/off-guard"],
                        "effects": [penalty(["attack_roll"], -2, "circumstance")],
                        "end_triggers": [{"brick": "end.event", "event": "stand_up", "requires_movement": False}],
                        "gm_notes": note(
        "Your only move actions are Crawl and Stand. Standing up ends the condition.",
        "Vos seules actions de déplacement sont Ramper et Se relever. Se relever met fin à l'état.")},
    "condition/immobilized": {"effects": [{"brick": "effect.speed", "set": 0}], "gm_notes": note(
        "You can't use any action with the move trait. Being moved by another creature requires it to succeed against "
        "the effect holding you in place.",
        "Vous ne pouvez utiliser aucune action de déplacement. Une créature qui veut vous déplacer doit l'emporter sur "
        "l'effet qui vous retient.")},
    "condition/grabbed": {"includes": ["condition/off-guard", "condition/immobilized"], "gm_notes": note(
        "Manipulate actions require a DC 5 flat check, or they are lost.",
        "Une action de manipulation demande un test nu DD 5, sinon elle est perdue.")},
    "condition/restrained": {"includes": ["condition/off-guard", "condition/immobilized"], "gm_notes": note(
        "You can't use any attack or manipulate actions except to attempt to Escape or Force Open your bonds.",
        "Vous ne pouvez utiliser aucune action d'attaque ou de manipulation, sauf pour vous Échapper ou forcer vos "
        "liens.")},
}


def text(en, fr):
    return {"source": SOURCE, "attribution": ATTRIBUTION, "note": NOTE, "text": {"en": en, "fr": fr}}


RULES = {
    "check": text(
        "To attempt a check, roll a d20 and add the relevant modifier. Compare the total to the DC (or to the AC for an "
        "attack roll) to find the degree of success.",
        "Pour tenter un test, lancez un d20 et ajoutez le modificateur adéquat. Comparez le total au DD (ou à la CA pour "
        "un jet d'attaque) pour connaître le degré de réussite."),
    "degrees_of_success": text(
        "There are four degrees of success. A total that meets or exceeds the DC is a success; exceeding it by 10 or more "
        "is a critical success. A total below the DC is a failure; falling short by 10 or more is a critical failure. "
        "A natural 20 improves the degree of success by one step, a natural 1 worsens it by one step.",
        "Il y a quatre degrés de réussite. Un total supérieur ou égal au DD est un succès ; le dépasser de 10 ou plus est "
        "un succès critique. Un total inférieur au DD est un échec ; lui être inférieur de 10 ou plus est un échec "
        "critique. Un 20 naturel améliore le degré de réussite d'un cran, un 1 naturel l'aggrave d'un cran."),
    "modifiers": text(
        "Bonuses and penalties are circumstance, item or status. Only the highest bonus and the worst penalty of each type "
        "apply; untyped penalties add up. There is no advantage or disadvantage.",
        "Les bonus et malus sont de circonstance, d'objet ou de statut. Seuls le meilleur bonus et le pire malus de chaque "
        "type s'appliquent ; les malus sans type s'additionnent. Il n'y a ni avantage ni désavantage."),
    "ability_check": {"entity": "action/recall-knowledge"},
    "saving_throw": text(
        "A saving throw is a Fortitude, Reflex or Will check against the DC of the effect.",
        "Un jet de sauvegarde est un test de Vigueur, de Réflexes ou de Volonté contre le DD de l'effet."),
    "attack_roll": {"entity": "action/strike"},
    "round": text(
        "A round lasts about 6 seconds. On your turn you have three actions and one reaction.",
        "Un round dure environ 6 secondes. À votre tour, vous disposez de trois actions et d'une réaction."),
    "rest": text(
        "Resting for 8 hours restores Hit Points equal to your Constitution modifier (minimum 1) times your level, then "
        "you make your daily preparations.",
        "Se reposer 8 heures rend des Points de vie égaux à votre modificateur de Constitution (minimum 1) multiplié "
        "par votre niveau, puis vous faites vos préparatifs quotidiens."),
}

LABELS = {
    "str": ("Strength", "Force"), "dex": ("Dexterity", "Dextérité"), "con": ("Constitution", "Constitution"),
    "int": ("Intelligence", "Intelligence"), "wis": ("Wisdom", "Sagesse"), "cha": ("Charisma", "Charisme"),
    "fortitude": ("Fortitude", "Vigueur"), "reflex": ("Reflex", "Réflexes"), "will": ("Will", "Volonté"),
    "ability_check": ("Check", "Test"), "saving_throw": ("Saving throw", "Jet de sauvegarde"),
    "attack_roll": ("Attack roll", "Jet d'attaque"),
    "critical_failure": ("Critical failure", "Échec critique"), "failure": ("Failure", "Échec"),
    "success": ("Success", "Succès"), "critical_success": ("Critical success", "Succès critique"),
    "degree_up": ("Natural 20: one degree better", "20 naturel : un degré de mieux"),
    "degree_down": ("Natural 1: one degree worse", "1 naturel : un degré de moins"),
    "circumstance": ("Circumstance", "Circonstance"), "item": ("Item", "Objet"), "status": ("Status", "Statut"),
    "untrained": ("Untrained", "Inexpérimenté"), "trained": ("Trained", "Qualifié"), "expert": ("Expert", "Expert"),
    "master": ("Master", "Maître"), "legendary": ("Legendary", "Légendaire"),
    "check": ("Check", "Test"), "degrees_of_success": ("Degrees of success", "Degrés de réussite"),
    "modifiers": ("Bonuses and penalties", "Bonus et malus"), "round": ("Round", "Round"),
    "rest": ("Rest", "Repos"),
    "shape/burst": ("Burst", "Explosion"), "shape/cone": ("Cone", "Cône"), "shape/emanation": ("Emanation", "Émanation"),
    "shape/line": ("Line", "Ligne"),
}


def recipe(cid, spec, history):
    """Recette validée d'un état (RM-7, RM-27) : briques, états inclus, cumul ; texte restant au MJ."""
    out = {"status": "validated", "author": AUTHOR, "validator": VALIDATOR,
           "history": history + [{"status": "validated", "by": AUTHOR, "date": "2026-12-29", "version": VERSION}],
           "stacking": {"mode": spec.get("stacking", "longest_duration")},
           "includes": [{"condition": c, "ends_with_parent": True} for c in spec.get("includes", [])],
           "effects": spec.get("effects", []), "end_triggers": spec.get("end_triggers", [])}
    return {**out, **({"gm_notes": spec["gm_notes"]} if "gm_notes" in spec else {})}


def profile(entity):
    """Profil de règles d'une créature (RM-18) : ce que le noyau lit quand la table envoie `stat_block`."""
    data = entity["data"]
    name = entity["name"]["en"]
    return {"name": {"en": name, "fr": name}, "level": data["level"], "armor_class": data["ac"],
            "abilities": data["abilities"], "saving_throws": data["saves"], "skills": data["skills"],
            "perception": data["perception"], "proficiency_bonus": None, "size_cells": data["size_cells"],
            "hit_points": {"average": data["hp"]["average"], "formula": None}, "speed": data["speed"],
            "condition_immunities": data["condition_immunities"], "damage_immunities": data["damage_immunities"],
            "damage_resistances": data["damage_resistances"], "damage_vulnerabilities": data["damage_weaknesses"],
            "languages": {"speaks": [], "understands": [], "additional": 0, "all": False, "notes": [],
                          "telepathy_feet": None, "text": {"en": ", ".join(data["languages"]), "fr": ", ".join(data["languages"])}},
            "recipes": [], "usages": []}


def main():
    conditions = json.loads((EDITION_DIR / "entities" / "condition.json").read_text(encoding="utf-8"))
    creatures = json.loads((EDITION_DIR / "entities" / "monster.json").read_text(encoding="utf-8"))
    history = [{"status": "text_only", "by": "rpg-rules", "date": "2026-12-29", "version": "1.0.0"}]
    recipes = {c["id"]: {"status": "text_only", "author": "rpg-rules", "history": history,
                         "stacking": {"mode": "strongest" if c["data"]["valued"] else "longest_duration"}}
               for c in conditions}
    recipes.update({cid: recipe(cid, spec, history) for cid, spec in CONDITIONS.items()})
    package = {
        "schema_version": "1", "edition_id": "sf2e-player-core", "system_id": "sf2e", "version": VERSION,
        "vocabulary_version": "12",
        "kernel": {"id": "d20_degrees", "params": {
            "faces": 20, "success": "total_at_least_target",
            "degrees": ["critical_failure", "failure", "success", "critical_success"], "critical_margin": 10,
            "natural_results": {test: {"20": "degree_up", "1": "degree_down"} for test in TESTS},
            "ability_modifier": {"kind": "modifier"}, "bonus_types": ["circumstance", "item", "status"]}},
        "abilities": ["str", "dex", "con", "int", "wis", "cha"],
        "saves": ["fortitude", "reflex", "will"],
        "tests": {"ability_check": {"target": "dc"}, "saving_throw": {"target": "dc"}, "attack_roll": {"target": "ac"}},
        "actions": list(TESTS) + list(CONDITION_ACTIONS),
        # DD simples selon le rang de maîtrise (Starfinder GM Core) ; l'échelle par niveau reste au MJ.
        "dc_scale": [{"key": "untrained", "dc": 10}, {"key": "trained", "dc": 15}, {"key": "expert", "dc": 20},
                     {"key": "master", "dc": 30}, {"key": "legendary", "dc": 40}],
        "group_check": {"rule": "none"},
        "bricks": {"executable": ["outcome.d20_test", "effect.apply_condition", "effect.remove_condition",
                                  "effect.d20_modifier", "effect.speed", "effect.condition_immunity",
                                  "end.duration", "end.rounds", "end.turn_start", "end.turn_end", "end.event"]},
        "encoded_conditions": sorted(CONDITIONS),
        "conditions": recipes,
        "time": {"units": {"round": {"seconds": 6, "rules": ["rule:round"]}, "minute": {"seconds": 60, "rules": []},
                           "hour": {"seconds": 3600, "rules": []}, "day": {"seconds": 86400, "rules": []},
                           "rest": {"seconds": 28800, "rules": ["rule:rest"]}},
                 "indefinite_kinds": [], "instant_kinds": []},
        # Cases de 5 pieds, 1,5 m (0,3 m par pied) ; formes de zone de Starfinder, sans action de zone pour l'instant.
        "zones": {"default_cell_feet": 5, "meters_per_foot": 0.3, "position": "top_left_cell",
                  "range_measure": "euclidean_from_user_space", "coverage_threshold": 0.4, "samples_per_axis": 10,
                  "max_template_cells": 10000, "lingering_triggers": [],
                  "shapes": {"burst": {"geometry": "radius"}, "cone": {"geometry": "cone", "width_ratio": 1},
                             "emanation": {"geometry": "emanation"}, "line": {"geometry": "line", "default_width_feet": 5}}},
        "languages": {},
        "monsters": {entity["id"]: profile(entity) for entity in creatures},
        "recipes": {},
        "rules": RULES,
        "labels": {key: {"en": en, "fr": fr} for key, (en, fr) in LABELS.items()},
    }
    path = EDITION_DIR / "resolution_versions" / f"{VERSION}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
