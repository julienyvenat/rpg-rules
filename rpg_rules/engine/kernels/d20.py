"""Noyau « d20 » : d20 + modificateurs contre un DD ou une CA. Paramétré par le paquet, ne tire aucun dé."""
from __future__ import annotations

from ..conditions import ConditionBook
from ..contract import InvalidRoll
from .effects import EffectsMixin
from .spells import SpellsMixin


def unique(*groups):
    seen = []
    for group in groups:
        seen.extend(item for item in group if item not in seen)
    return seen


class D20Kernel(SpellsMixin, EffectsMixin):
    def __init__(self, package):
        self.package = package
        self.params = package["kernel"]["params"]
        self.rules = {key: [f"rule:{key}"] for key in package["rules"]}
        self.book = ConditionBook(package)

    @staticmethod
    def describe(params):
        """Résolution de ce noyau pour la facette « résolution » d'un module (SR-1) : dé, modes, degrés de réussite
        et résultats naturels, lus dans les paramètres du paquet."""
        return {"dice": {"count": params["modes"]["normal"]["count"], "faces": params["faces"]},
                "modes": {key: {"count": spec["count"], "keep": spec["keep"]} for key, spec in params["modes"].items()},
                "modes_cancel": params["modes_cancel"], "success": params["success"],
                "degrees": ["failure", "success"], "natural_results": params["natural_results"],
                "ability_modifier": params["ability_modifier"]}

    def mode(self, advantage, disadvantage):
        if advantage and disadvantage and self.params["modes_cancel"]:
            return "normal"
        return "advantage" if advantage else "disadvantage" if disadvantage else "normal"

    def settle(self, advantage, disadvantage, *choices):
        """Mode retenu et, si le joueur ou le MJ a choisi (JU-11), le mode proposé gardé à côté du choix.

        Le premier choix donné l'emporte (lanceur, puis action) ; les sources d'avantage restent la raison proposée."""
        proposed = self.mode(advantage, disadvantage)
        choice = next((c for c in choices if c is not None), None)
        return (choice or proposed), ({"proposed_mode": proposed, "chosen_mode": choice} if choice else {})

    def naturals(self, test):
        """Ce que provoquent les résultats naturels de ce test (JU-12), à partir du paquet 1.11.0 : effet aux dégâts
        d'un critique et effet d'un 1 en plus de l'échec, selon les règles maison. None pour un paquet antérieur."""
        critical = self.package.get("critical")
        if critical is None:
            return None
        out = {}
        for face, result in self.params["natural_results"].get(test, {}).items():
            out[face] = {"result": result}
            if result == "critical_hit":
                out[face]["damage"] = critical["damage"]
            if face == "1" and critical["fumble_effect"] != "none":
                out[face]["fumble"] = critical["fumble_effect"]
        return out

    def check_dice(self, roll, spec):
        """Dés d'un jet d20 (JU-8) : chaque dé, un par dé demandé, entre 1 et le nombre de faces ; sinon le chemin fautif."""
        if roll.dice is None:
            raise InvalidRoll(roll.id, ".dice", "dice_required")
        if len(roll.dice) != spec["dice"]["count"]:
            raise InvalidRoll(roll.id, ".dice", "wrong_count")
        for index, die in enumerate(roll.dice):
            if not 1 <= die <= spec["dice"]["faces"]:
                raise InvalidRoll(roll.id, f".dice[{index}]", "out_of_range")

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
                # Jet libre depuis la fiche (CDC Jets en un clic, JU-1) : le moteur rend le total, le MJ tranche.
                # Ailleurs (jet de groupe, sauvegarde d'un sort ou d'un état), le DD reste obligatoire.
                if getattr(action, "kind", None) not in ("ability_check", "saving_throw"):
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

    def modifier(self, roller, creature, test, action, missing, conditions=()):
        breakdown = []
        if roller.modifier is not None:
            breakdown.append({"source": "declared", "value": roller.modifier})
        elif test == "attack_roll":
            missing.append(f"action.rollers[{roller.creature}].modifier")
        elif test == "saving_throw" and action.ability in (getattr(creature, "saving_throws", None) or {}):
            breakdown.append({"source": f"saving_throw:{action.ability}", "value": creature.saving_throws[action.ability]})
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

    @staticmethod
    def causes(spec):
        """Ce qui a fait le jet (CDC États ET-4) : la table le signale même quand les vrais dés arrivent d'un coup."""
        return {"advantage_sources": spec.get("advantage_sources", []), "disadvantage_sources": spec.get("disadvantage_sources", []),
                "keep": spec["dice"]["keep"], "modifier_breakdown": spec.get("modifier_breakdown", [])}

    def evaluate(self, spec, dice):
        return {**self.outcome(spec, dice), **self.causes(spec)}

    def outcome(self, spec, dice):
        return {**self.raw_outcome(spec, dice), **{k: spec[k] for k in ("proposed_mode", "chosen_mode") if k in spec}}

    def raw_outcome(self, spec, dice):
        if spec["automatic"]:
            return {"brick": "outcome.d20_test", "roll_id": spec["id"], "creature": spec["creature"], "test": spec["test"],
                    "ability": spec["ability"], "skill": spec["skill"], "target": spec["target"], "mode": spec["mode"],
                    "dice": [], "kept": None, "modifier": spec["modifier"], "total": None, "success": False, "natural": None,
                    "critical": False, "automatic": "fail", "automatic_sources": spec["automatic_sources"], "rules": spec["rules"]}
        keep = spec["dice"]["keep"]
        kept = max(dice) if keep == "highest" else min(dice) if keep == "lowest" else dice[0]
        total = kept + spec["modifier"]
        natural = self.params["natural_results"].get(spec["test"], {}).get(str(kept))
        success = None if spec["target"] is None else total >= spec["target"]["value"]
        if natural == "critical_hit":
            success = True
        elif natural == "automatic_miss":
            success = False
        critical = natural == "critical_hit" or bool(success and spec["critical_sources"])
        fumble = (spec.get("naturals") or {}).get(str(kept), {}).get("fumble")
        return {**({"fumble": fumble} if fumble else {}), "brick": "outcome.d20_test", "roll_id": spec["id"], "creature": spec["creature"], "test": spec["test"],
                "ability": spec["ability"], "skill": spec["skill"], "target": spec["target"], "mode": spec["mode"],
                "dice": dice, "kept": kept, "modifier": spec["modifier"], "total": total, "success": success,
                "natural": natural, "critical": critical, "automatic": None,
                "critical_sources": spec["critical_sources"] if critical else [], "rules": spec["rules"]}

    def adjustments(self, test, ability, roller, target, facts, grid):
        """Effets des états du lanceur et de la cible (lot 2) : avantage, désavantage, échec automatique, malus, critique.

        `attacker_within_5ft` se déduit des positions (en cases, comme les jetons) et de la grille, s'il n'est pas fourni."""
        facts = dict(facts)
        if "attacker_within_5ft" not in facts and None not in (roller, target) and roller.position and target.position:
            facts["attacker_within_5ft"] = self.distance_feet(roller, target, grid) <= self.params.get("reach_feet", 5)
        adjust = self.book.d20_adjustments(test, ability, roller, target, facts)
        adjust["from_conditions"] = unique(adjust["advantage"], adjust["disadvantage"], adjust["auto_fail"], adjust["critical"],
                                           [m["source"] for m in adjust["modifiers"]])
        return adjust

    def light(self, test, action, roller, target, facts, grid):
        """Lumière (paquet 1.5.0, MV-15, MV-18) : (désavantage, échec automatique) d'un test de caractéristique.

        La zone regardée est la case de la cible, sinon celle du lanceur ; la vision dans le noir du lanceur, à portée,
        relève son niveau d'un cran. Seuls les tests qui reposent sur la vue sont touchés."""
        light = self.package.get("light")
        if not light or test != "ability_check":
            return [], []
        sight = facts.get("requires_sight")
        if (sight is False) if action.skill in light["sight_skills"] else (sight is not True):
            return [], []
        seen = target if target is not None else roller
        level = seen.light
        if level is None:
            return [], []
        if roller.darkvision_ft and (seen is roller or None not in (roller.position, seen.position)
                                     and self.distance_feet(roller, seen, grid) <= roller.darkvision_ft):
            level = light["darkvision"].get(level, level)
        effects = light["effects"].get(level, {})
        source = [f"light:{level}"]
        return (source if action.skill in effects.get("disadvantage", []) else [],
                source if effects.get("auto_fail") == "requires_sight" else [])

    def resolve(self, request, creatures, gate=None):
        """Résout l'action ; `gate(ids)` renvoie un renvoi au MJ si une créature concernée porte un état non traduit."""
        action = request.action
        gate = gate or (lambda ids: None)
        if action.kind in self.EFFECT_KINDS:
            return self.resolve_effect(request, creatures, gate)
        referral = gate([r.creature for r in action.rollers] + ([action.target] if action.target else []))
        if referral:
            return referral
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
        missing = [] if target or self.package["tests"][test]["target"] == "dc" else ["action.ac"]
        specs = []
        for roller in action.rollers:
            adjust = self.adjustments(test, action.ability, creatures[roller.creature], creatures.get(action.target),
                                      {**action.facts, **roller.facts}, getattr(getattr(request, "context", None), "grid", None))
            missing.extend(adjust["missing"])
            modifier, breakdown = self.modifier(roller, self.view(creatures[roller.creature]), test, action, missing, adjust["modifiers"])
            dark, blind = self.light(test, action, creatures[roller.creature], creatures.get(action.target),
                                     {**action.facts, **roller.facts}, getattr(getattr(request, "context", None), "grid", None))
            advantage = unique(action.advantage, roller.advantage, adjust["advantage"])
            disadvantage = unique(action.disadvantage, roller.disadvantage, adjust["disadvantage"], dark)
            auto_fail = unique(adjust["auto_fail"], blind)
            mode, choice = self.settle(advantage, disadvantage, roller.roll_mode, action.roll_mode)
            naturals = self.naturals(test)
            specs.append({**choice, **({"naturals": naturals} if naturals is not None else {}), "id": f"{action.kind}:{roller.creature}", "creature": roller.creature, "test": test,
                          "ability": action.ability, "skill": action.skill, "target": target, "mode": mode,
                          "advantage_sources": advantage, "disadvantage_sources": disadvantage,
                          "dice": self.dice(mode), "modifier": modifier, "modifier_breakdown": breakdown,
                          "automatic": "fail" if auto_fail else None, "automatic_sources": auto_fail,
                          "critical_sources": adjust["critical"],
                          "rules": unique(rules, self.rules["advantage"] if mode != "normal" else [], adjust["from_conditions"],
                                          self.rules["light"] if dark or blind else [])})
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": unique(missing), "rules": rules}}
        for roll in request.rolls:
            if roll.dice is None:
                raise InvalidRoll(roll.id, ".dice", "dice_required")
        supplied = {roll.id: roll.dice for roll in request.rolls}
        if set(supplied) - {spec["id"] for spec in specs if not spec["automatic"]}:
            raise ValueError("Unexpected roll id")
        for spec in specs:
            for roll in request.rolls:
                if roll.id == spec["id"]:
                    self.check_dice(roll, spec)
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
