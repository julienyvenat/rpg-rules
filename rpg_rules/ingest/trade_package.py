"""Construction du paquet de résolution D&D 5.2.1 1.7.0 (CDC Butin, inventaire de groupe et commerce, lot 4) à partir de 1.6.0.

Une donnée s'ajoute, `trade`, sans toucher aux recettes existantes :
- `coins` : valeur de chaque pièce en pièces de cuivre (SRD « Coin Values ») ;
- `resale` : un équipement se revend la moitié de son prix, une marchandise ou un objet de valeur son prix entier
  (SRD « Selling Equipment ») ;
- `magic_items` : valeur d'un objet magique selon sa rareté, divisée par deux pour un consommable autre qu'un parchemin
  (SRD « Magic Item Rarities and Values ») ; et les raretés qu'on trouve à acheter selon le lieu (bourgade, ville) ;
- `haggle` : marchandage par un test de Charisme (Persuasion, Tromperie ou Intimidation) ; absent du SRD, il reste
  `proposed`, le MJ fixe la difficulté ;
- `merchants` : ce que vend chaque sorte de marchand, pour générer un étal à partir des règles et du lieu ; absent du
  SRD, `proposed`.

Le paquet produit n'est pas scellé : `scripts/build_trade_package.py` l'écrit puis `scripts/seal_resolution.py`
calcule son empreinte.
"""
from __future__ import annotations

import copy

VERSION = "1.7.0"
BASE = "1.6.0"
PROPOSED = "Proposition rpg-rules, absente du SRD 5.2.1 ; non validée par le gardien des règles."


def build_trade_package(base):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="7")
    package["actions"] += ["trade_offer", "haggle", "trade_payment", "merchant_stock"]
    package["bricks"]["executable"] += ["outcome.trade_offer", "outcome.haggle", "outcome.trade_payment",
                                        "outcome.merchant_stock"]
    package["trade"] = {
        # Coin Values : 100 pc = 1 po ; la monnaie se rend dans ces pièces, de la plus grosse à la plus petite.
        "coins": {"cp": 1, "sp": 10, "ep": 50, "gp": 100, "pp": 1000},
        "change": ["gp", "sp", "cp"],
        "resale": {"equipment": [1, 2], "valuables": [1, 1], "rules": ["rule:selling_equipment"]},
        "magic_items": {
            "values_gp": {"common": 100, "uncommon": 400, "rare": 4000, "very_rare": 40000, "legendary": 200000},
            "consumable_types": ["potion"], "consumable_factor": [1, 2],
            # Common : bourgade ou ville ; Uncommon et Rare : surtout dans une ville.
            "settlements": {"village": [], "town": ["common"], "city": ["common", "uncommon", "rare"]},
            "rules": ["rule:magic_item_values"],
        },
        "haggle": {
            "status": "proposed",
            "skills": {"persuasion": "cha", "deception": "cha", "intimidation": "cha"},
            "percent": 10, "suggested_dc": 15, "rules": ["rule:haggle"],
        },
        "merchants": {
            "status": "proposed",
            "kinds": {
                # Une arme ou une armure magique vaut sa rareté plus le prix de l'objet de base, que le catalogue ne
                # donne pas : elle n'est pas générée, le MJ la prépare.
                "blacksmith": {"equipment": ["weapon", "armor", "ammunition"], "magic_item_types": []},
                "general_store": {"equipment": ["adventuring_gear", "tool"], "magic_item_types": []},
                "stable": {"equipment": ["mount", "tack_and_vehicle"], "magic_item_types": []},
                "alchemist": {"equipment": [], "magic_item_types": ["potion"]},
                "magic_shop": {"equipment": [], "magic_item_types": ["wondrous_item", "ring", "wand", "staff", "rod",
                                                                     "potion"]},
            },
            "stock_size": {"village": 6, "town": 10, "city": 16},
            "max_quantity": 5,
            "rules": ["rule:merchant_stock"],
        },
    }
    package["rules"].update({
        "coin_values": {"section": "equipment/coins"},
        "selling_equipment": {"section": "equipment/weapons"},
        "magic_item_values": {"section": "magic-items/magic-item-rarity"},
        "haggle": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "Proposed rule: the GM, who plays the merchant, sets the DC and keeps it hidden.",
                     "fr": "Règle proposée : le MJ, qui joue le marchand, fixe le DD et le garde caché."},
            "text": {"en": "A character can haggle once over an item's price with a Charisma (Persuasion, Deception or "
                           "Intimidation) check against the merchant. On a success, the merchant lowers the purchase "
                           "price, or raises the price offered for a sale, by 10 percent. Suggested DC: 15.",
                     "fr": "Un personnage peut marchander une fois le prix d’un objet par un test de Charisme "
                           "(Persuasion, Tromperie ou Intimidation) contre le marchand. S’il réussit, le marchand "
                           "baisse le prix d’achat, ou monte le prix offert pour une vente, de 10 %. DD suggéré : 15."}},
        "merchant_stock": {
            "source": "rpg-rules (proposal, not from the SRD)", "attribution": PROPOSED,
            "note": {"en": "Proposed rule: the GM can change the generated stock before opening the stall.",
                     "fr": "Règle proposée : le MJ peut modifier le stock généré avant d’ouvrir l’étal."},
            "text": {"en": "A merchant sells equipment of their trade at its SRD cost. A blacksmith sells weapons, armor "
                           "and ammunition; a general store, adventuring gear and tools; a stable, mounts, tack and "
                           "vehicles; an alchemist, potions; a magic shop, wondrous items, rings, wands, staffs, rods "
                           "and potions. Magic items follow their rarity: none in a village, Common in a town, up to "
                           "Rare in a city. A village stall holds 6 kinds of goods, a town 10, a city 16.",
                     "fr": "Un marchand vend l’équipement de son métier au prix du SRD. Un forgeron vend armes, armures "
                           "et munitions ; un bazar, matériel d’aventurier et outils ; une écurie, montures, sellerie "
                           "et véhicules ; un alchimiste, des potions ; une boutique de magie, objets merveilleux, "
                           "anneaux, baguettes, bâtons, sceptres et potions. Les objets magiques suivent leur rareté : "
                           "aucun dans un village, courants dans une bourgade, jusqu’à rares dans une ville. Un étal "
                           "de village propose 6 sortes de marchandises, de bourgade 10, de ville 16."}},
    })
    package["labels"].update({
        "trade_offer": {"en": "Price of an item", "fr": "Prix d’un objet"},
        "haggle": {"en": "Haggle", "fr": "Marchander"},
        "trade_payment": {"en": "Pay with coins", "fr": "Payer en pièces"},
        "merchant_stock": {"en": "Merchant's stock", "fr": "Stock d’un marchand"},
        "trade:buy": {"en": "Buy", "fr": "Acheter"},
        "trade:sell": {"en": "Sell", "fr": "Vendre"},
        "merchant:blacksmith": {"en": "Blacksmith", "fr": "Forgeron"},
        "merchant:general_store": {"en": "General store", "fr": "Bazar"},
        "merchant:stable": {"en": "Stable", "fr": "Écurie"},
        "merchant:alchemist": {"en": "Alchemist", "fr": "Alchimiste"},
        "merchant:magic_shop": {"en": "Magic shop", "fr": "Boutique de magie"},
        "settlement:village": {"en": "Village", "fr": "Village"},
        "settlement:town": {"en": "Town", "fr": "Bourgade"},
        "settlement:city": {"en": "City", "fr": "Ville"},
    })
    return package
