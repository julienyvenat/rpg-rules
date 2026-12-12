"""Charge transportée et identification d'objets (CDC Butin, lots 0 et 3), depuis les données du paquet.

Le moteur ne stocke rien (RM-2) : la fiche envoie le poids porté et la créature, rpg-rules renvoie le palier et ses
effets. Aucun nombre de règle n'est écrit ici : tout vient de `carrying` et `identification` du paquet.
"""
from __future__ import annotations

from types import SimpleNamespace

from .contract import Action, Roller
from .kernels import KERNELS


def _round(value):
    return round(value, 2)


class Inventory:
    def __init__(self, package, referral):
        self.package = package
        self.referral = referral

    def capacity(self, creature, missing):
        carrying = self.package["carrying"]
        rules = list(carrying["rules"])
        if creature.carrying_capacity_lb is not None:
            # Monture ou stat block : capacité fixe donnée par la table d'équipement ou le MJ.
            capacity = creature.carrying_capacity_lb
        else:
            strength = (creature.abilities or {}).get("str")
            if strength is None:
                missing.append(f"creature.{creature.id}.abilities.str")
                return None, rules
            sizes = carrying["sizes"]
            size = creature.size or "medium"
            steps = carrying["species_size_steps"].get(creature.species or "", 0)
            if steps:
                rules += carrying["species_rules"].get(creature.species, [])
            size = sizes[min(len(sizes) - 1, sizes.index(size) + steps)]
            capacity = strength * carrying["pounds_per_strength"][size]
        return capacity, rules

    def status(self, load, capacity):
        if load <= capacity:
            return "within"
        if load <= capacity * self.package["carrying"]["drag_lift_push_multiplier"]:
            return "over_capacity"
        return "over_limit"

    def encumbrance(self, request, creatures):
        """Palier de charge d'une créature, et celui qu'elle atteindrait avec `adding_lb` (avertissement avant dépassement)."""
        action = request.action
        creature = creatures.get(action.target)
        if creature is None:
            raise ValueError("Unknown creature")
        missing = [] if action.load_lb is not None else ["action.load_lb"]
        capacity, rules = self.capacity(creature, missing)
        if missing:
            return self.referral("insufficient_context", rules, missing=missing)
        status = self.status(action.load_lb, capacity)
        outcome = {"brick": "outcome.encumbrance", "creature": creature.id, "load_lb": _round(action.load_lb),
                   "capacity_lb": _round(capacity),
                   "drag_lift_push_lb": _round(capacity * self.package["carrying"]["drag_lift_push_multiplier"]),
                   "status": status, "warning": False, "rules": rules}
        final = status
        if action.adding_lb is not None:
            after = action.load_lb + action.adding_lb
            final = self.status(after, capacity)
            levels = ("within", "over_capacity", "over_limit")
            outcome.update(adding_lb=_round(action.adding_lb), after_lb=_round(after), after_status=final,
                           warning=levels.index(final) > levels.index(status))
        effects = [outcome]
        if final == "over_capacity":
            # « Speed no more than 5 feet » : un plafond, pas une valeur fixée (une Vitesse de 0 reste 0).
            effects.append({"brick": "effect.speed", "creature": creature.id,
                            "max": self.package["carrying"]["over_capacity_speed_feet"], "rules": rules})
        elif final == "over_limit":
            # Au-delà de ce qu'elle peut tirer, soulever ou pousser, la créature ne déplace plus sa charge.
            effects.append({"brick": "effect.speed", "creature": creature.id, "set": 0, "rules": rules})
        return {"outcome": "effects", "effects": effects}

    def identify(self, request, creatures, gate):
        """Identification d'un objet inconnu : sort ou étude (SRD), test d'Arcanes ou marchand (proposés, le MJ tranche)."""
        action = request.action
        methods = self.package["identification"]["methods"]
        spec = methods.get(action.method or "")
        if spec is None:
            raise ValueError("Unknown identification method")
        if action.user is not None and action.user not in creatures:
            raise ValueError("Unknown creature")
        outcome = {"brick": "outcome.identification", "method": action.method, "user": action.user,
                   "identified": True, "curse_revealed": spec["curse_revealed"], "rules": spec["rules"]}
        if action.method == "study":
            missing = [f"action.facts.{fact}" for fact in spec["requires"] if action.facts.get(fact) is None]
            if missing:
                return self.referral("insufficient_context", spec["rules"], missing=missing)
            outcome["identified"] = all(action.facts[fact] for fact in spec["requires"])
            return {"outcome": "effects", "effects": [outcome]}
        if action.method == "arcana_check":
            if action.user is None:
                return self.referral("insufficient_context", spec["rules"], missing=["action.user"])
            if action.dc is None:
                # Règle proposée : sans DD fixé par le MJ, rpg-rules suggère seulement un DD selon la rareté.
                return self.referral("rule_not_validated", spec["rules"], status=spec["status"], method=action.method,
                                     suggested_dc=spec["suggested_dc"].get(action.rarity or ""))
            check = Action(kind=spec["test"], ability=spec["ability"], skill=spec["skill"], dc=action.dc,
                           rollers=[Roller(creature=action.user)], facts=action.facts, label=action.label)
            result = KERNELS[self.package["kernel"]["id"]](self.package).resolve(
                SimpleNamespace(action=check, rolls=request.rolls, context=request.context), creatures, gate)
            if result["outcome"] != "effects":
                return result
            [test] = [effect for effect in result["effects"] if effect["brick"] == "outcome.d20_test"]
            outcome["identified"] = test["success"]
            return {"outcome": "effects", "effects": [*result["effects"], outcome],
                    "notes": [{"code": "rule_not_validated", "status": spec["status"], "rules": spec["rules"]}]}
        if spec["status"] != "validated":
            return self.referral("rule_not_validated", spec["rules"], status=spec["status"], method=action.method)
        return {"outcome": "effects", "effects": [outcome]}
