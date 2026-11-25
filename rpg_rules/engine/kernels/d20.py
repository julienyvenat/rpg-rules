"""Noyau « d20 » : d20 + modificateurs contre un DD ou une CA. Paramétré par le paquet, ne tire aucun dé."""
from __future__ import annotations

from ..conditions import ConditionBook


def unique(*groups):
    seen = []
    for group in groups:
        seen.extend(item for item in group if item not in seen)
    return seen


class D20Kernel:
    def __init__(self, package):
        self.package = package
        self.params = package["kernel"]["params"]
        self.rules = {key: [f"rule:{key}"] for key in package["rules"]}
        self.book = ConditionBook(package)

    def mode(self, advantage, disadvantage):
        if advantage and disadvantage and self.params["modes_cancel"]:
            return "normal"
        return "advantage" if advantage else "disadvantage" if disadvantage else "normal"

    def dice(self, mode):
        spec = self.params["modes"][mode]
        return {"count": spec["count"], "faces": self.params["faces"], "keep": spec["keep"]}

    def ability_modifier(self, score):
        rule = self.params["ability_modifier"]
        return (score - rule["base"]) // rule["divisor"]

    def target(self, action, test, creatures):
        """Valeur cible (DD ou CA) ; None si le contexte ne permet pas de la connaître."""
        kind = self.package["tests"][test]["target"]
        if kind == "dc":
            if action.dc is None:
                raise ValueError("Missing DC")
            if isinstance(action.dc, str):
                scale = {step["key"]: step["dc"] for step in self.package["dc_scale"]}
                if action.dc not in scale:
                    raise ValueError("Unknown DC label")
                return {"kind": "dc", "value": scale[action.dc], "label": action.dc}
            return {"kind": "dc", "value": action.dc}
        if action.target is not None and action.target not in creatures:
            raise ValueError("Unknown target creature")
        value = action.ac if action.ac is not None else getattr(creatures.get(action.target), "armor_class", None)
        return None if value is None else {"kind": "ac", "value": value, "creature": action.target}

    def modifier(self, roller, creature, test, action, missing, conditions=()):
        breakdown = []
        if roller.modifier is not None:
            breakdown.append({"source": "declared", "value": roller.modifier})
        elif test == "attack_roll":
            missing.append(f"action.rollers[{roller.creature}].modifier")
        else:
            score = (creature.abilities or {}).get(action.ability)
            if score is None:
                missing.append(f"context.creatures[{creature.id}].abilities.{action.ability}")
            else:
                breakdown.append({"source": f"ability:{action.ability}", "value": self.ability_modifier(score)})
            multiplier = 0
            if test == "saving_throw" and action.ability in creature.save_proficiencies:
                multiplier = 1
            elif test == "ability_check" and action.skill:
                multiplier = self.params["expertise_multiplier"] if action.skill in creature.skill_expertise \
                    else 1 if action.skill in creature.skill_proficiencies else 0
            if multiplier:
                if creature.proficiency_bonus is None:
                    missing.append(f"context.creatures[{creature.id}].proficiency_bonus")
                else:
                    breakdown.append({"source": "proficiency", "value": creature.proficiency_bonus*multiplier})
        breakdown.extend({"source": b.source, "value": b.value} for b in [*action.bonuses, *roller.bonuses])
        breakdown.extend(conditions)
        return sum(item["value"] for item in breakdown), breakdown

    def evaluate(self, spec, dice):
        if spec["automatic"]:
            return {"brick": "outcome.d20_test", "roll_id": spec["id"], "creature": spec["creature"], "test": spec["test"],
                    "ability": spec["ability"], "skill": spec["skill"], "target": spec["target"], "mode": spec["mode"],
                    "dice": [], "kept": None, "modifier": spec["modifier"], "total": None, "success": False, "natural": None,
                    "critical": False, "automatic": "fail", "automatic_sources": spec["automatic_sources"], "rules": spec["rules"]}
        keep = spec["dice"]["keep"]
        kept = max(dice) if keep == "highest" else min(dice) if keep == "lowest" else dice[0]
        total = kept + spec["modifier"]
        natural = self.params["natural_results"].get(spec["test"], {}).get(str(kept))
        success = total >= spec["target"]["value"]
        if natural == "critical_hit":
            success = True
        elif natural == "automatic_miss":
            success = False
        critical = natural == "critical_hit" or success and bool(spec["critical_sources"])
        return {"brick": "outcome.d20_test", "roll_id": spec["id"], "creature": spec["creature"], "test": spec["test"],
                "ability": spec["ability"], "skill": spec["skill"], "target": spec["target"], "mode": spec["mode"],
                "dice": dice, "kept": kept, "modifier": spec["modifier"], "total": total, "success": success,
                "natural": natural, "critical": critical, "automatic": None,
                "critical_sources": spec["critical_sources"] if critical else [], "rules": spec["rules"]}

    def resolve(self, request, creatures):
        action = request.action
        group = action.kind == "group_check"
        test = self.package["group_check"]["test"] if group else action.kind
        if test != "attack_roll" and action.ability not in self.package["abilities"]:
            raise ValueError("Unknown ability")
        if test == "attack_roll" and action.ability is not None and action.ability not in self.package["abilities"]:
            raise ValueError("Unknown ability")
        if not action.rollers or (group and len(action.rollers) < 2):
            raise ValueError("Not enough rollers")
        if len({r.creature for r in action.rollers}) != len(action.rollers) or any(r.creature not in creatures for r in action.rollers):
            raise ValueError("Unknown or duplicate roller")
        rules = unique(self.rules["d20_test"], self.rules[test], self.rules["group_check"] if group else [])
        target = self.target(action, test, creatures)
        missing = [] if target else ["action.ac"]
        specs = []
        for roller in action.rollers:
            # Effets des états du lanceur et de la cible (lot 2) : avantage, désavantage, échec automatique, malus, critique.
            adjust = self.book.d20_adjustments(test, action.ability, creatures[roller.creature], creatures.get(action.target),
                                               {**action.facts, **roller.facts})
            missing.extend(adjust["missing"])
            modifier, breakdown = self.modifier(roller, creatures[roller.creature], test, action, missing, adjust["modifiers"])
            advantage = unique(action.advantage, roller.advantage, adjust["advantage"])
            disadvantage = unique(action.disadvantage, roller.disadvantage, adjust["disadvantage"])
            mode = self.mode(advantage, disadvantage)
            from_conditions = unique(adjust["advantage"], adjust["disadvantage"], adjust["auto_fail"], adjust["critical"],
                                     [m["source"] for m in adjust["modifiers"]])
            specs.append({"id": f"{action.kind}:{roller.creature}", "creature": roller.creature, "test": test,
                          "ability": action.ability, "skill": action.skill, "target": target, "mode": mode,
                          "advantage_sources": advantage, "disadvantage_sources": disadvantage,
                          "dice": self.dice(mode), "modifier": modifier, "modifier_breakdown": breakdown,
                          "automatic": "fail" if adjust["auto_fail"] else None, "automatic_sources": adjust["auto_fail"],
                          "critical_sources": adjust["critical"],
                          "rules": unique(rules, self.rules["advantage"] if mode != "normal" else [], from_conditions)})
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": unique(missing), "rules": rules}}
        supplied = {roll.id: roll.dice for roll in request.rolls}
        if set(supplied) - {spec["id"] for spec in specs if not spec["automatic"]}:
            raise ValueError("Unexpected roll id")
        for spec in specs:
            dice = supplied.get(spec["id"])
            if dice is not None and (len(dice) != spec["dice"]["count"] or any(not 1 <= d <= spec["dice"]["faces"] for d in dice)):
                raise ValueError("Roll does not match the required dice")
        pending = [spec for spec in specs if spec["id"] not in supplied and not spec["automatic"]]
        if pending:
            return {"outcome": "roll_required", "rolls": pending}
        effects = [self.evaluate(spec, supplied.get(spec["id"])) for spec in specs]
        if group:
            rule = self.package["group_check"]
            required = -(-len(effects)*rule["numerator"] // rule["denominator"])
            successes = sum(effect["success"] for effect in effects)
            effects.append({"brick": "outcome.group_check", "ability": action.ability, "skill": action.skill, "target": target,
                            "members": [effect["creature"] for effect in effects], "successes": successes,
                            "required": required, "success": successes >= required, "rules": self.rules["group_check"]})
        return {"outcome": "effects", "effects": effects}
