"""Construction du paquet de résolution D&D 5.2.1 1.4.0 (CDC Zones d'effet, lot 4 : zones durables) à partir de 1.3.0.

Les sorts dont la zone reste sur la carte gagnent une partie `lingering` : déclencheurs (`enter`, `turn_start`,
`turn_end`, `moved_into`), effet répété (`cast` : celui du lancement ; `own` : propre à la zone), « une fois par tour »
et déplacement de la zone. La grammaire des sorts (`spell_rules`, option `lingering`) relit chaque sort : seuls ceux
dont la recette change sont remplacés, avec une entrée d'historique 1.4.0. L'action `zone_trigger` résout l'effet
de la zone sur une créature sans relancer le sort. Le paquet produit n'est pas scellé : `scripts/build_zone_package.py`
l'écrit puis `scripts/seal_resolution.py` calcule son empreinte.
"""
from __future__ import annotations

import copy

from .spell_rules import spell_recipes

VERSION = "1.4.0"
BASE = "1.3.0"
AUTHOR = "rpg-rules spell grammar (zones durables)"
DATE = "2026-11-29"
TRIGGERS = ["enter", "turn_start", "turn_end", "moved_into"]


def build_zone_package(base, spells):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="5")
    package["actions"] += ["zone_trigger"]
    package["bricks"]["executable"] += ["outcome.zone_trigger"]
    package["zones"] = {**package["zones"], "lingering_triggers": TRIGGERS}
    package["labels"].update({
        "zone_trigger": {"en": "Lingering area", "fr": "Zone durable"},
        "trigger:enter": {"en": "Enters the area", "fr": "Entre dans la zone"},
        "trigger:turn_start": {"en": "Starts its turn in the area", "fr": "Commence son tour dans la zone"},
        "trigger:turn_end": {"en": "Ends its turn in the area", "fr": "Finit son tour dans la zone"},
        "trigger:moved_into": {"en": "The area moves into its space", "fr": "La zone se déplace sur elle"}})
    recipes = spell_recipes(spells, AUTHOR, DATE, VERSION, lingering=True)
    for ident, recipe in recipes.items():
        previous = package["recipes"][ident]
        if {k: v for k, v in recipe.items() if k not in ("author", "validator", "history")} \
                == {k: v for k, v in previous.items() if k not in ("author", "validator", "history")}:
            continue
        package["recipes"][ident] = {**recipe, "history": [*previous["history"], *recipe["history"]]}
    return package
