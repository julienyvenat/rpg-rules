"""Paquet de résolution 1.0.0 de Starfinder seconde édition (CDC Systèmes de règles multiples, lot 4, SR-14).

Noyau `d20_degrees` : trois tests, quatre degrés de réussite, critique à ±10, 20 et 1 naturels qui déplacent d'un degré,
bonus et malus typés, aucun avantage. Les états importés (scripts/build_sf2e.py) y sont en `text_only` : la table les
affiche, le MJ les arbitre. Écrit le paquet non scellé ; le sceller ensuite avec scripts/seal_resolution.py.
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
}


def main():
    conditions = json.loads((EDITION_DIR / "entities" / "condition.json").read_text(encoding="utf-8"))
    history = [{"status": "text_only", "by": "rpg-rules", "date": "2026-12-29", "version": "1.0.0"}]
    package = {
        "schema_version": "1", "edition_id": "sf2e-player-core", "system_id": "sf2e", "version": "1.0.0",
        "vocabulary_version": "11",
        "kernel": {"id": "d20_degrees", "params": {
            "faces": 20, "success": "total_at_least_target",
            "degrees": ["critical_failure", "failure", "success", "critical_success"], "critical_margin": 10,
            "natural_results": {test: {"20": "degree_up", "1": "degree_down"} for test in TESTS},
            "ability_modifier": {"kind": "modifier"}, "bonus_types": ["circumstance", "item", "status"]}},
        "abilities": ["str", "dex", "con", "int", "wis", "cha"],
        "saves": ["fortitude", "reflex", "will"],
        "tests": {"ability_check": {"target": "dc"}, "saving_throw": {"target": "dc"}, "attack_roll": {"target": "ac"}},
        "actions": list(TESTS),
        # DD simples selon le rang de maîtrise (Starfinder GM Core) ; l'échelle par niveau reste au MJ.
        "dc_scale": [{"key": "untrained", "dc": 10}, {"key": "trained", "dc": 15}, {"key": "expert", "dc": 20},
                     {"key": "master", "dc": 30}, {"key": "legendary", "dc": 40}],
        "group_check": {"rule": "none"},
        "bricks": {"executable": ["outcome.d20_test"]},
        "encoded_conditions": [],
        "conditions": {c["id"]: {"status": "text_only", "author": "rpg-rules", "history": history,
                                 "stacking": {"mode": "strongest" if c["data"]["valued"] else "longest_duration"}}
                       for c in conditions},
        "time": {"units": {"round": {"seconds": 6, "rules": ["rule:round"]}, "minute": {"seconds": 60, "rules": []},
                           "hour": {"seconds": 3600, "rules": []}, "day": {"seconds": 86400, "rules": []},
                           "rest": {"seconds": 28800, "rules": ["rule:rest"]}},
                 "indefinite_kinds": [], "instant_kinds": []},
        "rules": RULES,
        "labels": {key: {"en": en, "fr": fr} for key, (en, fr) in LABELS.items()},
    }
    path = EDITION_DIR / "resolution_versions" / "1.0.0.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
