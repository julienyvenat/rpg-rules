"""Construction du paquet de résolution D&D 5.2.1 1.6.0 (CDC Butin, inventaire de groupe et commerce, lots 0 et 3) à partir de 1.5.0.

Deux données s'ajoutent, sans toucher aux recettes existantes :
- `carrying` : capacité de charge du SRD (glossaire « Carrying Capacity ») — livres par point de Force selon la taille,
  multiplicateur pour tirer, soulever ou pousser, vitesse maximale au-delà de la capacité, et les espèces qui comptent
  une taille de plus (Goliath, Powerful Build) ;
- `identification` : méthodes d'identification d'un objet magique. Le sort *Identification* et l'étude pendant un repos
  court viennent du SRD (« Identifying a Magic Item ») ; le jet d'Arcanes et le marchand sont demandés par le CDC mais
  absents du SRD : ils restent `proposed` et renvoyés au MJ tant que le gardien des règles ne les a pas validés.

Le paquet produit n'est pas scellé : `scripts/build_inventory_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.6.0"
BASE = "1.5.0"
PROPOSED = "Proposition rpg-rules, absente du SRD 5.2.1 ; non validée par le gardien des règles."


def build_inventory_package(base):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="6")
    package["actions"] += ["encumbrance", "identify_item"]
    package["bricks"]["executable"] += ["outcome.encumbrance", "outcome.identification"]
    package["carrying"] = {
        # Glossaire « Carrying Capacity » : livres par point de Force (porter), double pour tirer/soulever/pousser.
        "pounds_per_strength": {"tiny": 7.5, "small": 15, "medium": 15, "large": 30, "huge": 60, "gargantuan": 120},
        "sizes": ["tiny", "small", "medium", "large", "huge", "gargantuan"],
        "drag_lift_push_multiplier": 2,
        "over_capacity_speed_feet": 5,
        "species_size_steps": {"species/goliath": 1},
        "rules": ["rule:carrying_capacity"],
        "species_rules": {"species/goliath": ["rule:powerful_build"]},
    }
    package["identification"] = {
        "methods": {
            "spell": {"status": "validated", "spell": "spell/identify", "curse_revealed": False,
                      "rules": ["rule:identify_magic_item", "spell/identify"]},
            "study": {"status": "validated", "requires": ["short_rest_completed", "physical_contact"],
                      "curse_revealed": False, "rules": ["rule:identify_magic_item"]},
            "arcana_check": {"status": "proposed", "test": "ability_check", "ability": "int", "skill": "arcana",
                             "suggested_dc": {"common": 10, "uncommon": 15, "rare": 20, "very_rare": 25,
                                              "legendary": 30, "artifact": 30},
                             "curse_revealed": False, "rules": ["rule:identify_arcana"]},
            "merchant": {"status": "proposed", "curse_revealed": False, "rules": ["rule:identify_merchant"]},
        },
    }
    package["rules"].update({
        "carrying_capacity": {"entity": "glossary_term/carrying-capacity"},
        "powerful_build": {"entity": "species/goliath"},
        "identify_magic_item": {"section": "equipment/magic-items"},
        "identify_arcana": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "Proposed rule: the GM sets the DC until the rules keeper validates it.",
                     "fr": "Règle proposée : le MJ fixe le DD tant que le gardien des règles ne l’a pas validée."},
            "text": {"en": "A creature can study an unknown item for about 10 minutes and make an Intelligence (Arcana) "
                           "check to learn its properties. Suggested DC by rarity: common 10, uncommon 15, rare 20, "
                           "very rare 25, legendary or artifact 30. A curse is not revealed.",
                     "fr": "Une créature peut étudier un objet inconnu pendant une dizaine de minutes et faire un test "
                           "d’Intelligence (Arcanes) pour en apprendre les propriétés. DD suggéré selon la rareté : "
                           "courant 10, peu courant 15, rare 20, très rare 25, légendaire ou artefact 30. Une "
                           "malédiction n’est pas révélée."}},
        "identify_merchant": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "Proposed rule: the GM, who plays the merchant, decides.",
                     "fr": "Règle proposée : le MJ, qui joue le marchand, tranche."},
            "text": {"en": "A merchant who knows magic items can identify one for the party; the GM sets whether "
                           "they can and at what price. A curse is not revealed.",
                     "fr": "Un marchand qui connaît les objets magiques peut en identifier un pour le groupe ; le MJ "
                           "décide s’il le peut et à quel prix. Une malédiction n’est pas révélée."}},
    })
    package["labels"].update({
        "encumbrance": {"en": "Carried load", "fr": "Charge transportée"},
        "identify_item": {"en": "Identify an item", "fr": "Identifier un objet"},
        "load:within": {"en": "Within carrying capacity", "fr": "Dans la capacité de charge"},
        "load:over_capacity": {"en": "Over carrying capacity", "fr": "Au-delà de la capacité de charge"},
        "load:over_limit": {"en": "Over the drag, lift or push limit", "fr": "Au-delà du poids qu’on peut tirer, soulever ou pousser"},
        "identify:spell": {"en": "Identify spell", "fr": "Sort Identification"},
        "identify:study": {"en": "Study during a Short Rest", "fr": "Étude pendant un repos court"},
        "identify:arcana_check": {"en": "Intelligence (Arcana) check", "fr": "Test d’Intelligence (Arcanes)"},
        "identify:merchant": {"en": "Merchant", "fr": "Marchand"},
    })
    return package
