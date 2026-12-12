"""Construction du paquet de résolution D&D 5.2.1 1.5.0 (CDC Murs, portes, vision et éclairage, lot 4) à partir de 1.4.0.

Le paquet ajoute `light`, la règle « Vision and Light » du SRD 5.2.1 : niveaux d'éclairage, ce que la vision dans le
noir en fait (Darkvision : lumière faible vue comme vive, ténèbres vues comme lumière faible) et leurs effets sur les
tests qui reposent sur la vue. Lumière faible (zone à visibilité réduite) : désavantage aux tests de Sagesse
(Perception) basés sur la vue. Ténèbres (visibilité nulle) : la créature est aveuglée quand elle tente d'y voir, donc
échoue tout test de caractéristique qui demande la vue. Le paquet produit n'est pas scellé :
`scripts/build_light_package.py` l'écrit puis `scripts/seal_resolution.py` calcule son empreinte.
"""
from __future__ import annotations

import copy
import re

VERSION = "1.5.0"
BASE = "1.4.0"
LIGHT = {
    "levels": ["darkness", "dim", "bright"],
    # Vision dans le noir, à portée : chaque niveau est vu comme le suivant (glossaire « Darkvision »).
    "darkvision": {"darkness": "dim", "dim": "bright"},
    # Effets par niveau vu, sur les tests de caractéristique qui reposent sur la vue (fait `requires_sight`).
    # Un test de Perception repose sur la vue sauf `requires_sight: false` (bruit, odeur).
    "sight_skills": ["perception"],
    "effects": {"dim": {"disadvantage": ["perception"]}, "darkness": {"auto_fail": "requires_sight"}},
}


DARKVISION = re.compile(r"Darkvision with a range of (\d+) feet")


def species_darkvision(entity):
    """Portée du trait « Darkvision » d'une espèce (texte EN du SRD), None sans ce trait. Lue ici et non dans les
    entités : les catalogues mécaniques publiés, construits depuis les entités, ne doivent pas changer."""
    for trait in entity["localized"]["en"].get("traits") or []:
        found = DARKVISION.search(trait.get("text_md") or "") if trait.get("name") == "Darkvision" else None
        if found:
            return int(found.group(1))
    return None


def build_light_package(base, species, monsters):
    """`species`, `monsters` : entités de l'édition ; leur vision dans le noir est recopiée pour la fiche (rpg-characters)
    et pour les créatures de la table."""
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    light = copy.deepcopy(LIGHT)
    light["species_darkvision_ft"] = {entity["id"]: feet for entity in species
                                      if (feet := species_darkvision(entity)) is not None}
    light["monster_darkvision_ft"] = {entity["id"]: entity["data"]["senses"]["darkvision"] for entity in monsters
                                      if (entity["data"].get("senses") or {}).get("darkvision")}
    package.update(version=VERSION, light=light)
    package["rules"]["light"] = {"section": "playing-the-game/exploration/vision-and-light"}
    package["labels"].update({
        "light:bright": {"en": "Bright Light", "fr": "Lumière vive"},
        "light:dim": {"en": "Dim Light", "fr": "Lumière faible"},
        "light:darkness": {"en": "Darkness", "fr": "Ténèbres"}})
    return package
