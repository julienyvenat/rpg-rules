"""Commerce (CDC Butin, lot 4) : prix d'achat et de rachat, marchandage, paiement en pièces et stock d'un marchand.

Le moteur ne stocke rien (RM-2) : la table envoie l'objet, le prix ou la bourse, rpg-rules renvoie le prix, l'issue du
marchandage ou les pièces à donner. Aucun nombre de règle n'est écrit ici : tout vient de `trade` du paquet et des prix
du catalogue (équipement du SRD, rareté des objets magiques).
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from .contract import Action, Roller
from .kernels import KERNELS


def _ratio(value, fraction):
    numerator, denominator = fraction
    return value * numerator // denominator


class Trade:
    def __init__(self, package, referral, entity, entities):
        """`entity(ref)` lit un objet du catalogue (None s'il n'existe pas) ; `entities(type)` les liste tous."""
        self.package = package
        self.spec = package["trade"]
        self.referral = referral
        self.entity = entity
        self.entities = entities

    # ---- prix ----
    def unit_price(self, ref):
        """Prix unitaire en pc d'un objet du catalogue, et la règle qui le donne ; (None, règles) s'il n'a pas de prix."""
        typ = ref.partition("/")[0]
        entity = self.entity(ref) if typ in ("equipment", "magic_item") else None
        if entity is None:
            raise ValueError("Unknown item")
        data = entity.get("data") or {}
        if typ == "equipment":
            cost = data.get("cost") or {}
            return (cost["cp"] if isinstance(cost.get("cp"), int) else None), ["rule:coin_values"]
        magic = self.spec["magic_items"]
        value = magic["values_gp"].get(data.get("rarity") or "")
        if value is None:
            return None, magic["rules"]
        value *= self.spec["coins"]["gp"]
        if data.get("item_type") in magic["consumable_types"]:
            value = _ratio(value, magic["consumable_factor"])
        return value, magic["rules"]

    def offer(self, request):
        """Prix d'achat (prix du catalogue ou du MJ) ou de rachat (moitié, prix entier pour un objet de valeur)."""
        action = request.action
        if action.side is None:
            raise ValueError("Missing side")
        if action.item is not None:
            unit, rules = self.unit_price(action.item)
            if unit is None:
                return self.referral("price_not_set", rules, item=action.item)
        elif action.price_cp is not None:
            unit, rules = action.price_cp, ["rule:coin_values"]
        elif action.price is not None:
            # Prix du MJ en pièces ({"gp": 400}), converti en pc.
            coins = self.spec["coins"]
            if any(cur not in coins or amount < 0 for cur, amount in action.price.items()):
                raise ValueError("Unknown coin")
            unit, rules = sum(amount * coins[cur] for cur, amount in action.price.items()), ["rule:coin_values"]
        else:
            raise ValueError("An offer needs an item or a price")
        price = unit
        if action.side == "sell":
            resale = self.spec["resale"]
            price = _ratio(unit, resale["valuables" if action.facts.get("valuable") else "equipment"])
            rules = resale["rules"]
        outcome = {"brick": "outcome.trade_offer", "side": action.side, "unit_cp": unit, "price_cp": price,
                   "rules": rules}
        if action.item is not None:
            outcome = {"brick": outcome.pop("brick"), "item": action.item, **outcome}
        return {"outcome": "effects", "effects": [outcome]}

    # ---- marchandage (BU-17) ----
    def haggle(self, request, creatures, gate):
        action = request.action
        spec = self.spec["haggle"]
        ability = spec["skills"].get(action.skill or "")
        if ability is None or action.side is None or action.price_cp is None:
            raise ValueError("Haggling needs a social skill, a side and a price")
        if len(action.rollers) != 1 or action.rollers[0].creature not in creatures:
            raise ValueError("Unknown creature")
        if action.dc is None:
            # Règle proposée : la difficulté vient du marchand (MJ) ; rpg-rules ne fait que la suggérer.
            return self.referral("rule_not_validated", spec["rules"], status=spec["status"],
                                 suggested_dc=spec["suggested_dc"])
        check = Action(kind="ability_check", ability=ability, skill=action.skill, dc=action.dc,
                       rollers=[Roller(creature=action.rollers[0].creature)], facts=action.facts,
                       advantage=action.advantage, disadvantage=action.disadvantage, label=action.label)
        result = KERNELS[self.package["kernel"]["id"]](self.package).resolve(
            SimpleNamespace(action=check, rolls=request.rolls, context=request.context), creatures, gate)
        if result["outcome"] != "effects":
            return result
        [test] = [effect for effect in result["effects"] if effect["brick"] == "outcome.d20_test"]
        price = action.price_cp
        delta = (price * spec["percent"] + 50) // 100 if test["success"] else 0
        outcome = {"brick": "outcome.haggle", "user": action.rollers[0].creature, "skill": action.skill,
                   "side": action.side, "success": test["success"], "percent": spec["percent"], "price_cp": price,
                   "new_price_cp": price - delta if action.side == "buy" else price + delta, "rules": spec["rules"]}
        return {"outcome": "effects", "effects": [*result["effects"], outcome],
                "notes": [{"code": "rule_not_validated", "status": spec["status"], "rules": spec["rules"]}]}

    # ---- paiement ----
    def payment(self, request):
        """Pièces données pour un prix : les plus petites d'abord ; la monnaie rendue dans les plus grosses.
        Vente (`side: sell`) : le marchand paie le prix, rendu de la même façon dans `change`."""
        action = request.action
        coins = self.spec["coins"]
        if action.side == "sell" and action.price_cp is not None:
            action = action.model_copy(update={"purse": {}, "price_cp": -action.price_cp})
        elif action.price_cp is None or action.purse is None:
            raise ValueError("A payment needs a price and a purse")
        purse = {cur: amount for cur, amount in action.purse.items() if cur in coins and amount > 0}
        outcome = {"brick": "outcome.trade_payment", "price_cp": abs(action.price_cp), "affordable": False, "pay": {},
                   "change": {}, "rules": ["rule:coin_values"]}
        if sum(amount * coins[cur] for cur, amount in purse.items()) < action.price_cp:
            return {"outcome": "effects", "effects": [outcome]}
        remaining, pay = action.price_cp, {}
        for cur in sorted(purse, key=lambda c: coins[c]):
            if remaining <= 0:
                break
            count = min(purse[cur], -(-remaining // coins[cur]))
            pay[cur] = count
            remaining -= count * coins[cur]
        change, rest = {}, -remaining
        for cur in self.spec["change"]:
            if rest >= coins[cur]:
                change[cur], rest = rest // coins[cur], rest % coins[cur]
        outcome.update(affordable=True, pay=pay, change=change)
        return {"outcome": "effects", "effects": [outcome]}

    # ---- stock d'un marchand (BU-15) ----
    def stock(self, request):
        action = request.action
        merchants = self.spec["merchants"]
        kind = merchants["kinds"].get(action.merchant or "")
        size = merchants["stock_size"].get(action.settlement or "")
        if kind is None or size is None or action.seed is None:
            raise ValueError("A stock needs a merchant kind, a settlement and a seed")
        rarities = self.spec["magic_items"]["settlements"][action.settlement]
        candidates = []
        for entity in self.entities("equipment"):
            if (entity.get("data") or {}).get("category") in kind["equipment"]:
                candidates.append(entity["id"])
        for entity in self.entities("magic_item"):
            data = entity.get("data") or {}
            if data.get("item_type") in kind["magic_item_types"] and data.get("rarity") in rarities:
                candidates.append(entity["id"])
        priced = []
        for ref in sorted(candidates):
            unit, _ = self.unit_price(ref)
            if unit:
                priced.append((ref, unit))
        # Tirage reproductible sans hasard : chaque objet est classé par l'empreinte de la graine et de son id.
        draw = {ref: int(hashlib.sha256(f"{action.merchant}:{action.settlement}:{action.seed}:{ref}".encode())
                         .hexdigest(), 16) for ref, _ in priced}
        chosen = sorted(sorted(priced, key=lambda p: draw[p[0]])[:size])
        items = [{"item": ref, "unit_cp": unit,
                  "quantity": 1 if ref.startswith("magic_item/") else 1 + draw[ref] % merchants["max_quantity"]}
                 for ref, unit in chosen]
        outcome = {"brick": "outcome.merchant_stock", "merchant": action.merchant, "settlement": action.settlement,
                   "seed": action.seed, "items": items, "rules": merchants["rules"]}
        return {"outcome": "effects", "effects": [outcome],
                "notes": [{"code": "rule_not_validated", "status": merchants["status"], "rules": merchants["rules"]}]}
