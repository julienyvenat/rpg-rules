"""Construction du paquet de résolution D&D 5.2.1 1.9.0 (CDC Hauteur et altitude, lot 0) à partir de 1.8.0.

Une donnée s'ajoute, `heights`, et deux données existantes s'enrichissent, sans toucher aux recettes :
- `heights.climb_extra_cost` : glossaire « Climbing », chaque pied d'escalade coûte un pied de plus (deux en terrain
  difficile, soit le surcoût du terrain difficile en plus), sauf avec une vitesse d'escalade (« Climb Speed ») ;
- `heights.jump` : glossaire « Long Jump » (valeur de Force en pieds) et « High Jump » (3 + modificateur de Force,
  0 au moins), après 10 pieds d'élan, moitié sans élan ; chaque pied sauté coûte un pied de déplacement ;
- `heights.fall` : glossaire « Falling », 1d6 contondants par tranche de 10 pieds, 20d6 au plus, à terre si la chute
  inflige des dégâts ;
- `heights.flying_falls_when` : glossaire « Flying », une créature en vol tombe si elle est neutralisée, à terre ou si
  sa vitesse de vol tombe à 0, sauf vol stationnaire (« Hover ») ;
- `zones.shapes.cylinder` devient la géométrie `cylinder` (glossaire « Cylinder [Area of Effect] » : un disque de base
  et une hauteur) ; les autres formes gardent leur géométrie et prennent l'altitude en compte ;
- `monsters[*].speed` : vitesses du stat block (marche, vol, escalade, nage, creusement, vol stationnaire).

Le paquet produit n'est pas scellé : `scripts/build_heights_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.9.0"
BASE = "1.8.0"
SPEEDS = ("walk", "fly", "climb", "swim", "burrow")


def monster_speeds(monsters):
    """Vitesses de chaque monstre, lues dans ses données (`data.speed`), sans le texte des vitesses au choix."""
    return {m["id"]: {**{key: m["data"]["speed"][key] for key in SPEEDS}, "hover": m["data"]["speed"]["hover"]}
            for m in monsters}


def build_heights_package(base, speeds):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="9")
    package["actions"] += ["jump", "fall"]
    package["bricks"]["executable"] += ["outcome.jump", "outcome.fall", "effect.falls"]
    package["heights"] = {
        "climb_extra_cost": 1,
        "jump": {"running_start_feet": 10, "standing_factor": 0.5, "ability": "str", "high_base_feet": 3,
                 "high_minimum_feet": 0},
        "fall": {"feet_per_die": 10, "die": 6, "max_dice": 20, "damage_type": "bludgeoning",
                 "condition": "condition/prone"},
        "flying_falls_when": ["condition/incapacitated", "condition/prone", "speed_zero"],
    }
    package["zones"]["shapes"]["cylinder"] = {"geometry": "cylinder"}
    for ref, profile in package["monsters"].items():
        profile["speed"] = speeds[ref]
    package["rules"].update({
        "climbing": {"entity": "glossary_term/climbing"},
        "climb_speed": {"entity": "glossary_term/climb-speed"},
        "flying": {"entity": "glossary_term/flying"},
        "fly_speed": {"entity": "glossary_term/fly-speed"},
        "hover": {"entity": "glossary_term/hover"},
        "long_jump": {"entity": "glossary_term/long-jump"},
        "high_jump": {"entity": "glossary_term/high-jump"},
        "falling": {"entity": "glossary_term/falling"},
    })
    package["labels"].update({
        "jump": {"en": "Jump", "fr": "Sauter"},
        "fall": {"en": "Fall", "fr": "Tomber"},
        "jump:long": {"en": "Long Jump", "fr": "Saut en longueur"},
        "jump:high": {"en": "High Jump", "fr": "Saut en hauteur"},
        "movement:walk": {"en": "On foot (climbing when the altitude changes)", "fr": "À pied (escalade si l’altitude change)"},
        "movement:fly": {"en": "Flying", "fr": "En vol"},
        "refusal:no_fly_speed": {"en": "This creature cannot fly", "fr": "Cette créature ne sait pas voler"},
        "altitude": {"en": "Altitude", "fr": "Altitude"},
    })
    return package
