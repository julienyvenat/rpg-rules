"""Construction du paquet de résolution D&D 5.2.1 1.12.0 (CDC Carte du monde et voyages, lot 2) à partir de 1.11.0.

Le voyage (`time.activities.travel`) s'enrichit, sans toucher aux recettes ni au noyau :
- `terrains` : boîte à outils « Travel Pace », tableau « Travel Terrain », colonne « Maximum Pace » : le terrain
  dominant d'une étape plafonne l'allure ; voie d'eau : allure du navire, pas de rythme (renvoi au MJ) ;
- `road_steps` : « Good Roads », une bonne route relève l'allure maximale d'un cran ;
- `pace_order` : de la plus lente à la plus rapide, pour plafonner et relever l'allure ;
- `mount` : « Travel Pace » de « Playing the Game », à cheval ou sur une autre monture, le groupe couvre deux fois la
  distance pendant 1 heure, puis les montures ont besoin d'un repos court ou long : une heure de galop par journée de
  voyage (le repos long de la nuit les remet en état ; un repos court en route coûterait une heure de voyage).

Le paquet produit n'est pas scellé : `scripts/build_travel_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.12.0"
BASE = "1.11.0"
TERRAINS = {
    "arctic": {"en": "Arctic", "fr": "Arctique", "max_pace": "fast"},
    "coastal": {"en": "Coastal", "fr": "Littoral", "max_pace": "normal"},
    "desert": {"en": "Desert", "fr": "Désert", "max_pace": "normal"},
    "forest": {"en": "Forest", "fr": "Forêt", "max_pace": "normal"},
    "grassland": {"en": "Grassland", "fr": "Plaine", "max_pace": "fast"},
    "hill": {"en": "Hill", "fr": "Collines", "max_pace": "normal"},
    "mountain": {"en": "Mountain", "fr": "Montagnes", "max_pace": "slow"},
    "swamp": {"en": "Swamp", "fr": "Marais", "max_pace": "slow"},
    "underdark": {"en": "Underdark", "fr": "Outreterre", "max_pace": "normal"},
    "urban": {"en": "Urban", "fr": "Urbain", "max_pace": "normal"},
    "waterborne": {"en": "Waterborne", "fr": "Voie d’eau", "max_pace": None},
}


def build_travel_package(base):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package["version"] = VERSION
    travel = package["time"]["activities"]["travel"]
    travel.update(
        terrains={key: {"max_pace": t["max_pace"]} for key, t in TERRAINS.items()},
        pace_order=["slow", "normal", "fast"], road_steps=1,
        mount={"gallop_hours_per_day": 1, "gallop_factor": 2},
        rules=[*travel["rules"], "rule:travel_terrain"])
    package["rules"]["travel_terrain"] = {"section": "gameplay-toolbox/travel-pace"}
    package["labels"].update({f"terrain:{key}": {"en": t["en"], "fr": t["fr"]} for key, t in TERRAINS.items()})
    package["labels"].update({
        "pace:fast": {"en": "Fast", "fr": "Rapide"},
        "pace:normal": {"en": "Normal", "fr": "Normale"},
        "pace:slow": {"en": "Slow", "fr": "Lente"},
        "travel:road": {"en": "Good road", "fr": "Bonne route"},
        "travel:mounted": {"en": "Mounted", "fr": "À cheval ou sur une monture"},
        "travel_terrain": {"en": "Travel terrain", "fr": "Environnement de voyage"},
    })
    return package
