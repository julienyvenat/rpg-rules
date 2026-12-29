"""Noyau « d20_degrees » : un d20 + modificateur contre un DD ou une CA, quatre degrés de réussite.

Paramétré par le paquet (CDC Systèmes de règles multiples, SR-14) : marge du critique (±10 de la difficulté), effet des
résultats naturels (un degré de mieux ou de moins), bonus et malus typés dont seul le plus fort de chaque type compte.
Aucun mode de jet autre que `normal` : un système qui ne déclare pas l'avantage refuse un jet qui en demande. Ne tire
aucun dé.
"""
from __future__ import annotations

from ..conditions import ConditionBook
from ..contract import InvalidRoll
from .d20 import unique
from .effects import EffectsMixin


class DegreesKernel:
    view = EffectsMixin.view  # créature vue par le moteur : le contexte de la table, complété par le stat block du paquet

    def __init__(self, package):
        self.package = package
        self.params = package["kernel"]["params"]
        self.rules = {key: [f"rule:{key}"] for key in package["rules"]}
        self.book = ConditionBook(package)

    @staticmethod
    def describe(params):
        """Résolution de ce noyau pour la facette « résolution » d'un module (SR-1)."""
        return {"dice": {"count": 1, "faces": params["faces"]}, "modes": {"normal": {"count": 1, "keep": "single"}},
                "modes_cancel": False, "success": params["success"], "degrees": params["degrees"],
                "critical_margin": params["critical_margin"], "natural_results": params["natural_results"],
                "ability_modifier": params["ability_modifier"], "bonus_types": params["bonus_types"]}

    def degree(self, total, target, die, test):
        """Degré de réussite : ±marge autour de la difficulté, puis un cran de plus ou de moins selon le dé naturel."""
        degrees, margin = self.params["degrees"], self.params["critical_margin"]
        value = target["value"]
        index = 3 if total >= value + margin else 2 if total >= value else 0 if total <= value - margin else 1
        shift = {"degree_up": 1, "degree_down": -1}.get(self.params["natural_results"].get(test, {}).get(str(die)), 0)
        return degrees[min(max(index + shift, 0), len(degrees) - 1)]

    def stack(self, bonuses):
        """Bonus et malus : par type, seul le plus fort compte (bonus le plus haut, malus le plus bas) ; sans type, tous."""
        typed = self.params["bonus_types"]
        best: dict[tuple[str, bool], dict] = {}
        for item in bonuses:
            if item["type"] in typed and item["value"]:
                key = (item["type"], item["value"] > 0)
                if key not in best or abs(item["value"]) > abs(best[key]["value"]):
                    best[key] = item
        out = []
        for item in bonuses:
            applied = item["type"] not in typed or best.get((item["type"], item["value"] > 0)) is item
            out.append({**item, "applied": applied})
        return out

    def target(self, action, test, creatures):
        kind = self.package["tests"][test]["target"]
        if kind == "dc":
            if action.dc is None:
                if action.kind not in ("ability_check", "saving_throw"):
                    raise ValueError("Missing DC")
                return None
            if isinstance(action.dc, str):
                scale = {step["key"]: step["dc"] for step in self.package["dc_scale"]}
                if action.dc not in scale:
                    raise ValueError("Unknown DC label")
                return {"kind": "dc", "value": scale[action.dc], "label": action.dc}
            return {"kind": "dc", "value": action.dc}
        if action.target is not None and action.target not in creatures:
            raise ValueError("Unknown target creature")
        value = action.ac if action.ac is not None else self.view(creatures[action.target]).armor_class if action.target else None
        return None if value is None else {"kind": "ac", "value": value, "creature": action.target}

    def modifier(self, roller, creature, test, action, missing):
        """Modificateur déclaré par la fiche ; à défaut, sauvegarde, compétence du stat block ou caractéristique seule."""
        if roller.modifier is not None:
            return {"source": "declared", "value": roller.modifier}
        skills = ((self.package.get("monsters") or {}).get(creature.stat_block) or {}).get("skills", {})
        if test == "ability_check" and action.skill in skills:
            return {"source": f"skill:{action.skill}", "value": skills[action.skill]}
        if test == "saving_throw" and action.ability in (creature.saving_throws or {}):
            return {"source": f"saving_throw:{action.ability}", "value": creature.saving_throws[action.ability]}
        if test == "ability_check" and not action.skill and action.ability in (creature.abilities or {}):
            return {"source": f"ability:{action.ability}", "value": creature.abilities[action.ability]}
        missing.append(f"action.rollers[{roller.creature}].modifier")
        return None

    def resolve(self, request, creatures, gate=None):
        action = request.action
        test = action.kind
        if action.advantage or action.disadvantage or action.roll_mode not in (None, "normal") or any(
                r.advantage or r.disadvantage or r.roll_mode not in (None, "normal") for r in action.rollers):
            raise ValueError("This rules system has no advantage or disadvantage: use numeric bonuses and penalties")
        referral = (gate or (lambda ids: None))([r.creature for r in action.rollers] + ([action.target] if action.target else []))
        if referral:
            return referral
        allowed = self.package["saves"] if test == "saving_throw" else self.package["abilities"]
        if (action.ability is not None and action.ability not in allowed) or (action.ability is None and test != "attack_roll"):
            raise ValueError("Unknown ability")
        if not action.rollers:
            raise ValueError("Not enough rollers")
        if len({r.creature for r in action.rollers}) != len(action.rollers) or any(r.creature not in creatures for r in action.rollers):
            raise ValueError("Unknown or duplicate roller")
        rules = unique(self.rules["check"], self.rules["degrees_of_success"], self.rules[test])
        target = self.target(action, test, creatures)
        missing = [] if target or self.package["tests"][test]["target"] == "dc" else ["action.ac"]
        specs = []
        for roller in action.rollers:
            adjust = self.book.d20_adjustments(test, action.ability, creatures[roller.creature], creatures.get(action.target),
                                               {**action.facts, **roller.facts})
            missing.extend(adjust["missing"])
            own = [m for m in adjust["modifiers"] if m.get("scope") != "against"]
            base = self.modifier(roller, self.view(creatures[roller.creature]), test, action, missing)
            bonuses = self.stack([{"source": b.source, "value": b.value, "type": b.type}
                                  for b in [*action.bonuses, *roller.bonuses]]
                                 + [{"source": m["source"], "value": m["value"], "type": m.get("type")} for m in own])
            breakdown = ([base] if base else []) + bonuses
            modifier = sum(item["value"] for item in breakdown if item.get("applied", True))
            specs.append({"id": f"{action.kind}:{roller.creature}", "creature": roller.creature, "test": test,
                          "ability": action.ability, "skill": action.skill, "target": self.defense(target, adjust),
                          "mode": "normal", "dice": {"count": 1, "faces": self.params["faces"], "keep": "single"},
                          "modifier": modifier, "modifier_breakdown": breakdown, "automatic": None,
                          "rules": unique(rules, self.rules["modifiers"] if bonuses else [],
                                          [m["source"] for m in adjust["modifiers"]])})
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": unique(missing), "rules": rules}}
        supplied = {roll.id: roll.dice for roll in request.rolls}
        if set(supplied) - {spec["id"] for spec in specs}:
            raise ValueError("Unexpected roll id")
        for roll in request.rolls:
            if roll.dice is None:
                raise InvalidRoll(roll.id, ".dice", "dice_required")
            if len(roll.dice) != 1:
                raise InvalidRoll(roll.id, ".dice", "wrong_count")
            if not 1 <= roll.dice[0] <= self.params["faces"]:
                raise InvalidRoll(roll.id, ".dice[0]", "out_of_range")
        pending = [spec for spec in specs if spec["id"] not in supplied]
        if pending:
            return {"outcome": "roll_required", "rolls": pending}
        return {"outcome": "effects", "effects": [self.outcome(spec, supplied[spec["id"]]) for spec in specs]}

    def defense(self, target, adjust):
        """Défense de la cible abaissée ou relevée par ses états (`scope: against`, ex. off-guard : -2 de circonstance
        à la CA). Mêmes règles de cumul que les bonus du lanceur, à part : `value` est la CA effective, `base` celle
        d'origine."""
        against = [{"source": m["source"], "value": m["value"], "type": m.get("type")}
                   for m in adjust["modifiers"] if m.get("scope") == "against"]
        if target is None or target["kind"] != "ac" or not against:
            return target
        stacked = self.stack(against)
        return {**target, "base": target["value"], "modifiers": stacked,
                "value": target["value"] + sum(item["value"] for item in stacked if item["applied"])}

    def outcome(self, spec, dice):
        kept = dice[0]
        total = kept + spec["modifier"]
        degree = None if spec["target"] is None else self.degree(total, spec["target"], kept, spec["test"])
        natural = self.params["natural_results"].get(spec["test"], {}).get(str(kept))
        success = None if degree is None else self.params["degrees"].index(degree) >= self.params["degrees"].index("success")
        return {"brick": "outcome.d20_test", "roll_id": spec["id"], "creature": spec["creature"], "test": spec["test"],
                "ability": spec["ability"], "skill": spec["skill"], "target": spec["target"], "mode": "normal",
                "dice": dice, "kept": kept, "modifier": spec["modifier"], "total": total, "success": success,
                "degree": degree, "natural": natural, "critical": degree == "critical_success", "automatic": None,
                "critical_sources": [], "advantage_sources": [], "disadvantage_sources": [], "keep": "single",
                "modifier_breakdown": spec["modifier_breakdown"], "rules": spec["rules"]}
