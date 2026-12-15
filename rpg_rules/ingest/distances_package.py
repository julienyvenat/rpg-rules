"""Construction du paquet de résolution D&D 5.2.1 1.8.0 (CDC Mesure des distances, lot 0) à partir de 1.7.0.

Une donnée s'ajoute, `distances`, sans toucher aux recettes existantes :
- `diagonal_method` : SRD « Playing on a Grid », entrer dans une case adjacente, orthogonale ou diagonale, coûte une
  case (`equal`). Les autres méthodes (`alternate` : 1 case puis 2 en alternance ; `euclidean` : distance réelle) ne
  sont pas dans le SRD : une table les choisit par règle maison (`parameter/distances-diagonal-method`) ;
- `difficult_terrain_multiplier` : glossaire « Difficult Terrain », chaque pied y coûte un pied de plus (×2) ;
- `melee_reach_feet`, `reach_property_feet`, `touch_feet` : allonge d'une arme de corps à corps (5 pieds, 10 avec la
  propriété Allonge) et portée d'un sort de contact ;
- `max_path_cells` : borne du nombre de cases d'un trajet mesuré.

Le paquet produit n'est pas scellé : `scripts/build_distances_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.8.0"
BASE = "1.7.0"
PROPOSED = "Proposition rpg-rules, absente du SRD 5.2.1 ; non validée par le gardien des règles."


def build_distances_package(base):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="8")
    package["actions"] += ["measure_path", "check_range"]
    package["bricks"]["executable"] += ["outcome.distance", "outcome.range"]
    package["distances"] = {
        "diagonal_method": "equal",
        "diagonal_methods": ["equal", "alternate", "euclidean"],
        "difficult_terrain_multiplier": 2,
        "melee_reach_feet": 5,
        "reach_property_feet": 10,
        "touch_feet": 5,
        "max_path_cells": 2000,
    }
    package["rules"].update({
        "grid_movement": {"section": "playing-the-game/combat/the-order-of-combat"},
        "difficult_terrain": {"entity": "glossary_term/difficult-terrain"},
        "weapon_range": {"section": "equipment/weapons/properties"},
        "reach": {"entity": "glossary_term/reach"},
        "diagonal_methods": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "House rule only: the SRD counts every diagonal square as one square.",
                     "fr": "Règle maison seulement : le SRD compte chaque case diagonale comme une case."},
            "text": {"en": "Alternate diagonals: the first diagonal square costs 1 square, the second 2 squares, and so "
                           "on along the whole path. Euclidean: the distance is the straight-line length between the "
                           "squares.",
                     "fr": "Diagonales alternées : la première case diagonale coûte 1 case, la deuxième 2 cases, et "
                           "ainsi de suite sur tout le trajet. Euclidienne : la distance est la longueur en ligne "
                           "droite entre les cases."}},
    })
    package["labels"].update({
        "measure_path": {"en": "Measure a path", "fr": "Mesurer un trajet"},
        "check_range": {"en": "Check range", "fr": "Vérifier la portée"},
        "diagonal:equal": {"en": "Diagonals cost 1 square", "fr": "Diagonales à 1 case"},
        "diagonal:alternate": {"en": "Alternate diagonals (1 square, then 2)", "fr": "Diagonales alternées (1 case, puis 2)"},
        "diagonal:euclidean": {"en": "Straight-line distance", "fr": "Distance en ligne droite"},
        "range:normal": {"en": "In range", "fr": "À portée"},
        "range:long": {"en": "Long range (Disadvantage)", "fr": "Portée longue (désavantage)"},
        "range:out_of_range": {"en": "Out of range", "fr": "Hors de portée"},
    })
    return package
