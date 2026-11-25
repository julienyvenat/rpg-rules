"""Construction du paquet de résolution D&D 5.2.1 1.2.0 (lots 3 et 5) à partir du paquet 1.1.0 (lots 2 et 6) et des blocs de stats.

Le paquet produit n'est pas scellé : `scripts/build_resolution_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte. Un test vérifie que le paquet publié est bien celui que ce module reconstruit.
"""
from __future__ import annotations

import copy

from .monster_rules import LANGUAGES, build

VERSION = "1.2.0"
BASE = "1.1.0"
AUTHOR = "rpg-rules statblock grammar (lot 5)"
DATE = "2026-11-25"
SECTION = "playing-the-game/damage-and-healing/"
DAMAGE_TYPES = {"acid": "Acide", "bludgeoning": "Contondants", "cold": "Froid", "fire": "Feu", "force": "Force",
                "lightning": "Foudre", "necrotic": "Nécrotiques", "piercing": "Perforants", "poison": "Poison",
                "psychic": "Psychiques", "radiant": "Radiants", "slashing": "Tranchants", "thunder": "Tonnerre"}
SHAPES = {"cone": ({"geometry": "cone", "width_ratio": 1}, "Cône"), "cube": ({"geometry": "square_from_face"}, "Cube"),
          "cylinder": ({"geometry": "radius"}, "Cylindre"), "emanation": ({"geometry": "emanation"}, "Émanation"),
          "line": ({"geometry": "line", "default_width_feet": 5}, "Ligne"), "sphere": ({"geometry": "radius"}, "Sphère")}


def build_package(base, monster_entities):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="3")
    package["actions"] += ["area_of_effect", "damage", "healing", "recipe", "recharge"]
    package["bricks"]["executable"] += ["outcome.zone", "outcome.damage", "outcome.healing", "damage.roll", "healing.roll",
                                        "zone.shape", "usage.limit", "usage.consume", "usage.recharge"]
    package["damage"] = {
        "types": sorted(DAMAGE_TYPES), "all_types_keyword": "all", "minimum": 0,
        "half": {"divisor": 2, "rounding": "down"}, "resistance": {"divisor": 2, "rounding": "down", "stacking": "single"},
        "vulnerability": {"multiplier": 2, "stacking": "single"}, "immunity": "zero",
        "order": ["adjustments", "immunity", "resistance", "vulnerability"], "critical": {"dice_multiplier": 2},
        "multiple_targets": "roll_once_for_saving_throws", "temporary_hit_points": "lost_first", "healing_cap": "hit_point_maximum"}
    package["zones"] = {
        "shapes": {key: spec for key, (spec, _) in SHAPES.items()}, "coverage_threshold": 0.4, "samples_per_axis": 10,
        "default_cell_feet": 5, "meters_per_foot": 0.3, "max_template_cells": 10000, "position": "top_left_cell",
        "range_measure": "euclidean_from_user_space"}
    package["rules"].update({
        "damage": {"section": SECTION + "damage-rolls"}, "critical_hits": {"section": SECTION + "critical-hits"},
        "saving_throw_damage": {"section": SECTION + "saving-throws-and-damage"},
        "defenses": {"section": SECTION + "resistance-and-vulnerability"}, "immunity": {"section": SECTION + "immunity"},
        "healing": {"section": SECTION + "healing"}, "temporary_hit_points": {"section": SECTION + "temporary-hit-points"},
        "dropping_to_0": {"section": SECTION + "dropping-to-0-hit-points"},
        "area_of_effect": {"entity": "glossary_term/area-of-effect"},
        "limited_usage": {"section": "monsters/parts-of-a-stat-block"},
        **{"shape:" + shape: {"entity": "glossary_term/" + shape} for shape in SHAPES}})
    package["labels"].update({
        "area_of_effect": {"en": "Area of effect", "fr": "Zone d’effet"}, "damage": {"en": "Damage", "fr": "Dégâts"},
        "healing": {"en": "Healing", "fr": "Soins"}, "recipe": {"en": "Rule recipe", "fr": "Recette de règle"},
        "recharge": {"en": "Recharge roll", "fr": "Jet de recharge"},
        **{"damage_type/" + key: {"en": key.capitalize(), "fr": fr} for key, fr in DAMAGE_TYPES.items()},
        **{"shape/" + key: {"en": key.capitalize(), "fr": fr} for key, (_, fr) in SHAPES.items()}})
    monsters, recipes = build(monster_entities)
    for recipe in recipes.values():
        validated = recipe["status"] == "validated"
        recipe.update({"author": AUTHOR,
                       "validator": AUTHOR + " — grammaire stricte, moyennes des dés vérifiées" if validated else None,
                       "history": [{"status": recipe["status"], "by": AUTHOR, "date": DATE, "version": VERSION}]})
    package["languages"] = {key: {"en": en, "fr": fr} for key, (en, fr) in sorted(LANGUAGES.items())}
    package["monsters"], package["recipes"] = monsters, recipes
    return package
