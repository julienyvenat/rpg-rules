"""Construction du paquet de résolution D&D 5.2.1 1.10.0 (CDC Tables aléatoires, lot 0) à partir de 1.9.0.

Une donnée s'ajoute, `random_tables`, sans toucher aux recettes existantes. Ce que le SRD 5.2.1 fournit réellement :
- la table « Trinkets » / « Babioles » (1d100, création du personnage) : reprise telle quelle, en EN et FR ;
- la rareté de chaque objet magique (« Magic Item Rarity ») : une table par rareté, chaque objet au même poids ;
- l'XP de chaque monstre et le budget d'XP par personnage selon le niveau du groupe et la difficulté (« Combat
  Encounter Difficulty ») : c'est le filtre par niveau des rencontres.
Le SRD 5.2.1 n'a ni table de trésor, ni table de rencontres, ni habitat des monstres. Les tables de rencontres par
environnement (monstres du SRD seulement) et la table de trésor par niveau sont donc des propositions rpg-rules
(`status: proposed`), que le MJ corrige par ses propres tables.

Le paquet produit n'est pas scellé : `scripts/build_random_tables_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy
import re

VERSION = "1.10.0"
BASE = "1.9.0"
PROPOSED = "Proposition rpg-rules, absente du SRD 5.2.1 ; non validée par le gardien des règles."
TRINKETS = "character-creation/trinkets"
ENCOUNTERS = "gameplay-toolbox/combat-encounters"
RARITY = "magic-items/magic-item-rarity"
RARITIES = {"common": ("Common Magic Items", "Objets magiques courants"),
            "uncommon": ("Uncommon Magic Items", "Objets magiques peu courants"),
            "rare": ("Rare Magic Items", "Objets magiques rares"),
            "very_rare": ("Very Rare Magic Items", "Objets magiques très rares"),
            "legendary": ("Legendary Magic Items", "Objets magiques légendaires")}
# Répartition proposée par rpg-rules (le SRD 5.2.1 ne donne aucun habitat) : monstres du SRD seulement.
ENVIRONMENTS = {
    "arctic": (("Arctic Encounters", "Rencontres en terres glacées"),
               "owl giant-owl ice-mephit scout berserker polar-bear winter-wolf white-dragon-wyrmling werebear mammoth "
               "young-white-dragon frost-giant remorhaz adult-white-dragon ancient-white-dragon"),
    "coastal": (("Coastal Encounters", "Rencontres sur la côte"),
                "crab giant-crab stirge merfolk-skirmisher bandit pteranodon sahuagin-warrior steam-mephit pirate harpy "
                "giant-eagle merrow sea-hag bandit-captain bronze-dragon-wyrmling pirate-captain water-elemental "
                "young-bronze-dragon roc storm-giant adult-bronze-dragon dragon-turtle ancient-bronze-dragon"),
    "desert": (("Desert Encounters", "Rencontres dans le désert"),
               "jackal vulture scorpion flying-snake giant-lizard dust-mephit giant-hyena giant-vulture gnoll-warrior "
               "bandit brass-dragon-wyrmling sphinx-of-wonder giant-scorpion blue-dragon-wyrmling mummy lamia "
               "air-elemental fire-elemental young-brass-dragon young-blue-dragon djinni efreeti sphinx-of-lore "
               "adult-brass-dragon mummy-lord purple-worm adult-blue-dragon sphinx-of-valor ancient-brass-dragon "
               "ancient-blue-dragon"),
    "forest": (("Forest Encounters", "Rencontres en forêt"),
               "badger giant-rat bandit boar giant-wolf-spider goblin-warrior sprite wolf panther blink-dog black-bear "
               "ape satyr scout swarm-of-insects worg brown-bear dire-wolf dryad giant-spider bugbear-warrior "
               "goblin-boss tiger awakened-tree ettercap giant-boar giant-elk druid will-o-wisp "
               "green-dragon-wyrmling owlbear werewolf green-hag phase-spider wereboar weretiger unicorn troll "
               "young-green-dragon treant adult-green-dragon ancient-green-dragon"),
    "grassland": (("Grassland Encounters", "Rencontres dans les plaines"),
                  "jackal hyena blood-hawk elk axe-beak boar goblin-warrior gnoll-warrior hobgoblin-warrior cockatrice "
                  "giant-hyena hippogriff lion centaur-trooper ankheg allosaurus giant-boar griffon pegasus rhinoceros "
                  "hobgoblin-captain ankylosaurus elephant gorgon bulette triceratops chimera tyrannosaurus-rex "
                  "young-gold-dragon adult-gold-dragon ancient-gold-dragon"),
    "hill": (("Hill Encounters", "Rencontres dans les collines"),
             "hyena wolf goblin-warrior boar giant-goat gnoll-warrior hobgoblin-warrior worg bugbear-warrior dire-wolf "
             "harpy hippogriff giant-eagle berserker ogre griffon copper-dragon-wyrmling green-hag manticore werewolf "
             "ettin hill-giant chimera wyvern young-copper-dragon stone-giant adult-copper-dragon "
             "ancient-copper-dragon"),
    "mountain": (("Mountain Encounters", "Rencontres en montagne"),
                 "eagle blood-hawk giant-goat kobold-warrior pteranodon giant-eagle harpy hippogriff gargoyle griffon "
                 "ogre silver-dragon-wyrmling basilisk manticore ettin air-elemental earth-elemental chimera wyvern "
                 "stone-giant frost-giant young-silver-dragon cloud-giant fire-giant young-red-dragon roc "
                 "adult-silver-dragon adult-red-dragon ancient-silver-dragon ancient-red-dragon"),
    "swamp": (("Swamp Encounters", "Rencontres dans les marais"),
              "rat frog giant-rat stirge venomous-snake giant-frog giant-lizard crocodile swarm-of-insects ghoul "
              "giant-toad black-dragon-wyrmling giant-constrictor-snake swarm-of-venomous-snakes will-o-wisp "
              "ochre-jelly green-hag wight chuul otyugh shambling-mound giant-crocodile troll young-black-dragon "
              "hydra adult-black-dragon ancient-black-dragon"),
    "underdark": (("Underdark Encounters", "Rencontres dans l’Outreterre"),
                  "giant-fire-beetle shrieker-fungus giant-centipede grimlock swarm-of-bats violet-fungus darkmantle "
                  "giant-bat gray-ooze rust-monster giant-spider gelatinous-cube gibbering-mouther grick ochre-jelly "
                  "phase-spider black-pudding chuul otyugh roper xorn earth-elemental drider cloaker spirit-naga "
                  "aboleth behir purple-worm"),
    "urban": (("Urban Encounters", "Rencontres en ville"),
              "rat giant-rat mastiff bandit cultist guard warrior-infantry swarm-of-rats imp quasit shadow tough spy "
              "cultist-fanatic priest wererat bandit-captain doppelganger knight guard-captain tough-boss incubus "
              "succubus gladiator vampire-spawn mage assassin rakshasa vampire archmage"),
}
# Trésor par niveau du groupe (proposé) : une babiole à tout niveau, puis les raretés par palier de niveau.
TREASURE = [("trinket", "trinkets", 30, None), ("common", "magic-items-common", 30, (1, 4)),
            ("uncommon-low", "magic-items-uncommon", 10, (1, 4)), ("uncommon", "magic-items-uncommon", 30, (5, 10)),
            ("rare-low", "magic-items-rare", 10, (5, 10)), ("rare", "magic-items-rare", 30, (11, 16)),
            ("very-rare-low", "magic-items-very-rare", 10, (11, 16)), ("very-rare", "magic-items-very-rare", 30, (17, 20)),
            ("legendary", "magic-items-legendary", 10, (17, 20))]


def trinket_rows(section):
    """Lignes de la table « Trinkets » : chaque langue a les mêmes 100 lignes (01 à 00)."""
    parsed = {}
    for lang in ("en", "fr"):
        parsed[lang] = re.findall(r"^\| (\d\d) \| (.+?) \|$", section["body_md"][lang], re.M)
        if [n for n, _ in parsed[lang]] != [f"{i % 100:02d}" for i in range(1, 101)]:
            raise ValueError(f"Trinkets table changed ({lang})")
    return [{"id": str(i), "range": [i, i], "label": {"en": en, "fr": fr}}
            for i, ((_, en), (_, fr)) in enumerate(zip(parsed["en"], parsed["fr"]), start=1)]


def build_xp_budget(section):
    """Budget d'XP par personnage (bas, modéré, élevé) selon le niveau du groupe : table du SRD."""
    rows = re.findall(r"^\| (\d+) \| ([\d,]+) \| ([\d,]+) \| ([\d,]+) \|$", section["body_md"]["en"], re.M)
    budget = {level: [int(v.replace(",", "")) for v in values] for level, *values in rows}
    if sorted(map(int, budget)) != list(range(1, 21)):
        raise ValueError("XP Budget per Character table changed")
    return budget


def build_random_tables_package(base, sections, monsters, magic_items):
    """`sections` : sections du SRD par id ; `monsters`, `magic_items` : entités du SRD."""
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="10")
    package["actions"] += ["roll_table"]
    package["bricks"]["executable"] += ["outcome.table_roll"]
    by_monster = {m["id"]: m for m in monsters}
    tables = {}

    def table(slug, name, category, rows, status, rule, **extra):
        tables["random_table/" + slug] = {"id": "random_table/" + slug, "name": {"en": name[0], "fr": name[1]},
                                         "category": category, "origin": "rules", "status": status, "rule": rule,
                                         **extra, "rows": rows}

    table("trinkets", (sections[TRINKETS]["title"]["en"], sections[TRINKETS]["title"]["fr"]), "loot",
          trinket_rows(sections[TRINKETS]), "validated", "random_trinkets", dice={"count": 1, "faces": 100})
    for rarity, name in RARITIES.items():
        items = sorted((i for i in magic_items if i["data"].get("rarity") == rarity), key=lambda i: i["id"])
        table("magic-items-" + rarity.replace("_", "-"), name, "loot",
              [{"id": i["id"].partition("/")[2], "ref": i["id"], "label": dict(i["name"]), "weight": 1} for i in items],
              "validated", "random_magic_items", rarity=rarity)
    for environment, (name, slugs) in ENVIRONMENTS.items():
        found = [by_monster["monster/" + slug] for slug in slugs.split()]
        rows = [{"id": m["id"].partition("/")[2], "ref": m["id"], "label": dict(m["name"]), "weight": 1}
                for m in sorted(found, key=lambda m: (m["data"]["cr_value"], m["id"]))]
        table("encounters-" + environment, name, "encounter", rows, "proposed", "random_encounters",
              environment=environment)
    table("treasure", ("Treasure by Party Level", "Trésor selon le niveau du groupe"), "loot",
          [{"id": rid, "table": "random_table/" + target, "label": dict(tables["random_table/" + target]["name"]),
            "weight": weight,
            **({"levels": {"min": levels[0], "max": levels[1]}} if levels else {})}
           for rid, target, weight, levels in TREASURE],
          "proposed", "random_treasure")
    package["random_tables"] = {
        "categories": ["encounter", "loot", "name", "rumor", "event", "other"],
        "difficulties": ["low", "moderate", "high"],
        "default_difficulty": "moderate",
        "default_party_size": 4,
        "xp_budget": build_xp_budget(sections[ENCOUNTERS]),
        # SRD « Many Creatures » : au-delà de deux créatures par personnage, la rencontre devient risquée.
        "max_creatures_per_character": 2,
        # Proposé : une rencontre doit dépenser au moins la moitié du budget, sinon elle est trop facile pour le groupe.
        "min_budget_share": 0.5,
        "max_depth": 5,
        "max_tables": 50,
        "max_rows": 1000,
        "max_faces": 1000,
        "tables": tables,
    }
    package["rules"].update({
        "random_trinkets": {"section": TRINKETS},
        "random_magic_items": {"section": RARITY},
        "random_encounter_budget": {"section": ENCOUNTERS},
        "random_encounters": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "The SRD 5.2.1 gives no habitat for its monsters: these lists are a proposal.",
                     "fr": "Le SRD 5.2.1 ne donne pas l’habitat de ses monstres : ces listes sont une proposition."},
            "text": {"en": "Encounter tables by environment list SRD monsters only, each with the same weight. A drawn "
                           "monster is kept only if one of them fits the XP budget of the party (SRD « Combat Encounter "
                           "Difficulty »); the number of creatures spends as much of the budget as possible, at most two "
                           "creatures per character, and at least half of the budget.",
                     "fr": "Les tables de rencontres par environnement ne contiennent que des monstres du SRD, tous au "
                           "même poids. Un monstre n’est retenu que si l’un d’eux tient dans le budget d’XP du groupe "
                           "(SRD « Difficulté des rencontres de combat ») ; le nombre de créatures dépense le plus "
                           "possible du budget, deux créatures par personnage au plus, et au moins la moitié du budget."}},
        "random_treasure": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "The SRD 5.2.1 has no treasure table: this table is a proposal.",
                     "fr": "Le SRD 5.2.1 n’a pas de table de trésor : cette table est une proposition."},
            "text": {"en": "A trinket at any level; Common or Uncommon magic items at levels 1 to 4, Uncommon or Rare at "
                           "5 to 10, Rare or Very Rare at 11 to 16, Very Rare or Legendary at 17 to 20.",
                     "fr": "Une babiole à tout niveau ; objets magiques courants ou peu courants aux niveaux 1 à 4, peu "
                           "courants ou rares de 5 à 10, rares ou très rares de 11 à 16, très rares ou légendaires de "
                           "17 à 20."}},
    })
    package["labels"].update({
        "roll_table": {"en": "Roll on a table", "fr": "Tirer dans une table"},
        "category:encounter": {"en": "Encounter", "fr": "Rencontre"},
        "category:loot": {"en": "Loot", "fr": "Butin"},
        "category:name": {"en": "Name", "fr": "Nom"},
        "category:rumor": {"en": "Rumor", "fr": "Rumeur"},
        "category:event": {"en": "Event", "fr": "Événement"},
        "category:other": {"en": "Other", "fr": "Autre"},
        "difficulty:low": {"en": "Low difficulty", "fr": "Difficulté faible"},
        "difficulty:moderate": {"en": "Moderate difficulty", "fr": "Difficulté modérée"},
        "difficulty:high": {"en": "High difficulty", "fr": "Difficulté élevée"},
    })
    return package
