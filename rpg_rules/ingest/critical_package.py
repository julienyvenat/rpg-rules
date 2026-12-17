"""Construction du paquet de résolution D&D 5.2.1 1.11.0 (CDC Jets en un clic, lot 0) à partir de 1.10.0.

Une donnée s'ajoute, `critical`, sans toucher aux recettes ni au noyau :
- `critical.damage` : ce que fait un coup critique aux dégâts. Base SRD 5.2.1 (glossaire « Critical Hit ») :
  `double_dice`, les dés de dégâts sont lancés deux fois (`damage.critical.dice_multiplier`) ; variante de règle maison
  `max_plus_roll`, maximum des dés normaux plus un jet de ces dés ;
- `critical.fumble_effect` : effet d'un 1 naturel en plus de l'échec automatique. Le SRD n'en prévoit pas (`none`) ;
  variantes de règle maison `gm_choice` (le MJ décrit une complication) et `drop_weapon` (l'arme tombe).

Les 20 et 1 naturels restent ceux de `kernel.params.natural_results` (attaque seulement dans le SRD). Le paquet produit
n'est pas scellé : `scripts/build_critical_package.py` l'écrit puis `scripts/seal_resolution.py` calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.11.0"
BASE = "1.10.0"
DAMAGE_MODES = ("double_dice", "max_plus_roll")
FUMBLE_EFFECTS = ("none", "gm_choice", "drop_weapon")


def build_critical_package(base):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package["version"] = VERSION
    package["critical"] = {"damage": "double_dice", "fumble_effect": "none"}
    package["labels"].update({
        "critical_damage:double_dice": {"en": "Damage dice rolled twice", "fr": "Dés de dégâts lancés deux fois"},
        "critical_damage:max_plus_roll": {"en": "Maximum of the dice plus a roll", "fr": "Maximum des dés plus un jet"},
        "fumble:none": {"en": "No extra effect", "fr": "Aucun effet de plus"},
        "fumble:gm_choice": {"en": "The GM describes a complication", "fr": "Le MJ décrit une complication"},
        "fumble:drop_weapon": {"en": "The weapon falls to the ground", "fr": "L’arme tombe au sol"},
        "roll_mode:proposed": {"en": "Proposed", "fr": "Proposé"},
        "roll_mode:chosen": {"en": "Chosen", "fr": "Choisi"},
    })
    return package
