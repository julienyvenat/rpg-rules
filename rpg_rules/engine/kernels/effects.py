"""Briques dégâts, soins et zones (lot 3) et recettes de monstres (lot 5) pour le noyau d20.

Tout ce qui est propre au système (types de dégâts, ordre résistance → vulnérabilité, arrondis, coups critiques,
formes de zone, seuil de recouvrement, jet de recharge) vient du paquet. Aucun dé n'est lancé : les jets attendus
sont décrits, la table les renvoie, puis les effets sont calculés.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

from .. import zones
from ..contract import InvalidRoll

PROFILE_FIELDS = ("abilities", "saving_throws", "proficiency_bonus", "armor_class", "size_cells", "damage_resistances",
                  "damage_immunities", "damage_vulnerabilities", "condition_immunities")
DEFENSES = ("damage_immunities", "damage_resistances", "damage_vulnerabilities", "condition_immunities")


def parse_dice(text):
    if text is None:
        return None
    count, faces = text.split("d")
    return {"count": int(count), "faces": int(faces)}


def normalize(recipe):
    """Forme interne d'une recette : un seul champ `damage`, la règle de réussite portée par `check`."""
    damage = recipe.get("on_hit") or recipe.get("on_failure") or recipe.get("damage") or []
    return {**recipe, "damage": damage, "healing": recipe.get("healing", [])}


class EffectsMixin:
    EFFECT_KINDS = ("area_of_effect", "damage", "healing", "recipe", "recharge", "cast_spell", "zone_trigger")

    # Créatures et stat blocks ------------------------------------------------------------------------------

    def view(self, creature):
        """Créature vue par le moteur : le contexte de la table l'emporte, le stat block du paquet complète (RM-18)."""
        values = {field: getattr(creature, field, None) for field in ("id", "position", "conditions", "hit_points",
                                                                       "save_proficiencies", "skill_proficiencies",
                                                                       "skill_expertise", "stat_block", *PROFILE_FIELDS)}
        profile = None
        if creature.stat_block and "monsters" in self.package:
            profile = self.package["monsters"].get(creature.stat_block)
            if profile is None:
                raise ValueError("Unknown stat block")
        for field in PROFILE_FIELDS:
            stated = values[field]
            if profile is None:
                continue
            if field in DEFENSES:
                values[field] = sorted(set(stated or []) | set(profile[field]))
            elif stated is None:
                values[field] = profile[field]
        values["size_cells"] = values["size_cells"] or 1
        return SimpleNamespace(**values)

    def creature_ids(self, ids, creatures, what):
        if len(set(ids)) != len(ids) or any(cid not in creatures for cid in ids):
            raise ValueError(f"Unknown or duplicate {what}")
        return list(ids)

    # Zones -------------------------------------------------------------------------------------------------

    def feet_per_cell(self, grid):
        params = self.package.get("zones") or {"default_cell_feet": 5, "meters_per_foot": 0.3}
        if grid is None:
            return params["default_cell_feet"]
        return grid.distance_per_cell if grid.unit == "ft" else grid.distance_per_cell / params["meters_per_foot"]

    def altitude_cells(self, position, grid, whole=False):
        """Altitude d'une position en cases (paquet 1.9.0, CDC Hauteur et altitude) ; 0 avec un paquet sans hauteur.

        `whole` : case entière, comme les coordonnées x et y d'un jeton."""
        if not self.package.get("heights") or position is None:
            return 0
        cells = position.altitude_m / (self.feet_per_cell(grid) * self.package["zones"]["meters_per_foot"])
        return math.floor(cells + zones.EPSILON) if whole else cells

    def zone(self, spec, placement, creatures, user, grid):
        """Zone posée : forme et taille de la recette ou de l'action, origine et direction de la table."""
        params = self.package["zones"]
        shape = spec.get("shape") or placement.shape
        if shape not in params["shapes"]:
            raise ValueError("Unknown zone shape")
        if placement.shape is not None and placement.shape != shape:
            raise ValueError("Zone shape differs from the recipe")
        size = spec.get("size_feet") or placement.size_feet
        if size is None:
            raise ValueError("Zone size required")
        if placement.direction is not None and placement.direction.altitude_m:
            raise ValueError("Zone direction is horizontal")
        geometry = params["shapes"][shape]
        cell = self.feet_per_cell(grid)
        rect = origin = None
        if geometry["geometry"] == "emanation":
            source = placement.origin_creature or user
            if source not in creatures or creatures[source].position is None:
                raise ValueError("Emanation needs a placed origin creature")
            view = self.view(creatures[source])
            rect = (view.position.x, view.position.y, view.position.x + view.size_cells, view.position.y + view.size_cells)
            z = self.altitude_cells(view.position, grid)
            vertical = (z, z + view.size_cells)
            excluded = (source,)
        else:
            if placement.origin is None:
                raise ValueError("Zone origin required")
            origin = (placement.origin.x, placement.origin.y)
            z = self.altitude_cells(placement.origin, grid)
            vertical = (z, z)
            excluded = ()
        altitude = vertical[0]
        height = spec.get("height_feet") or placement.height_feet
        if geometry["geometry"] == "cylinder":
            # Cylindre (SRD « Cylinder ») : disque de base à l'origine, sur sa hauteur ; sans hauteur, sans limite.
            vertical = (vertical[0], vertical[0] + height / cell) if height else (-math.inf, math.inf)
        width = spec.get("width_feet") or placement.width_feet or geometry.get("default_width_feet")
        direction = (placement.direction.x, placement.direction.y) if placement.direction else None
        zone = zones.Zone(geometry["geometry"], size / cell, origin, direction, width / cell if width else None,
                          geometry.get("width_ratio", 1.0), rect, vertical, altitude)
        return {"shape": shape, "size_feet": size, "width_feet": width if geometry["geometry"] == "line" else None,
                "feet_per_cell": cell, "zone": zone, "excluded": excluded}

    def distance_feet(self, one, other, grid):
        """Distance entre deux emprises, en pieds : cases d'écart (Chebyshev) + 1, comme les cases adjacentes à 5 pieds.
        En hauteur, une créature occupe autant de cases de haut que de large, à partir de la case de son altitude
        (comme `check_range`)."""
        a, b = self.view(one), self.view(other)
        az, bz = self.altitude_cells(a.position, grid, whole=True), self.altitude_cells(b.position, grid, whole=True)
        gaps = [max(0, b.position.x - (a.position.x + a.size_cells), a.position.x - (b.position.x + b.size_cells)),
                max(0, b.position.y - (a.position.y + a.size_cells), a.position.y - (b.position.y + b.size_cells)),
                max(0, bz - (az + a.size_cells), az - (bz + b.size_cells))]
        return (max(gaps) + 1) * self.feet_per_cell(grid)

    def in_range(self, placed, range_feet, user, creatures, grid=None):
        """Point visé à portée du lanceur (ZE-9) : distance de l'origine à l'emprise du lanceur, hauteur comprise ;
        None si inconnu."""
        if range_feet is None or placed["zone"].origin is None or user is None or creatures[user].position is None:
            return None
        view = self.view(creatures[user])
        rect = (view.position.x, view.position.y, view.position.x + view.size_cells, view.position.y + view.size_cells)
        z = self.altitude_cells(view.position, grid)
        height = zones.interval_distance(placed["zone"].altitude, (z, z + view.size_cells))
        distance = math.hypot(zones.rect_distance(*placed["zone"].origin, rect), height) * placed["feet_per_cell"]
        return distance <= range_feet + zones.EPSILON

    def zone_outcome(self, placed, creatures, include_cells, range_feet, user, grid=None):
        params = self.package["zones"]
        placed_creatures = []
        for cid, creature in creatures.items():
            if creature.position is not None:
                size = self.view(creature).size_cells
                z = self.altitude_cells(creature.position, grid)
                placed_creatures.append((cid, (creature.position.x, creature.position.y), size, (z, z + size)))
        hits = zones.touched(placed["zone"], placed_creatures, params["samples_per_axis"], params["coverage_threshold"],
                             placed["excluded"])
        outcome = {"brick": "outcome.zone", "shape": placed["shape"], "size_feet": placed["size_feet"],
                   "width_feet": placed["width_feet"], "feet_per_cell": placed["feet_per_cell"],
                   "coverage_threshold": params["coverage_threshold"],
                   "in_range": self.in_range(placed, range_feet, user, creatures, grid),
                   "range_feet": range_feet, "touched": hits,
                   "unplaced": sorted(cid for cid, c in creatures.items() if c.position is None),
                   "rules": self.rules_for("area_of_effect", "shape:" + placed["shape"])}
        if include_cells:
            outcome["cells"] = zones.template_cells(placed["zone"], params["samples_per_axis"], params["coverage_threshold"],
                                                    params["max_template_cells"])
        return outcome

    def rules_for(self, *keys):
        return [f"rule:{key}" for key in keys if key in self.package["rules"]]

    # Jets --------------------------------------------------------------------------------------------------

    def roll_value(self, roll, spec):
        """Somme des dés renvoyés pour un jet de dégâts, de soins ou de recharge ; erreur s'ils ne correspondent pas."""
        count, faces = spec["dice"]["count"], spec["dice"]["faces"]
        if roll.dice is not None:
            self.check_dice(roll, spec)
            return sum(roll.dice), roll.dice
        if not count <= roll.total <= count*faces:
            raise InvalidRoll(roll.id, ".total", "out_of_range")
        return roll.total, None

    def d20_spec(self, rid, creature, test, ability, target, modifier, breakdown, advantage, disadvantage, rules, adjust, choices=()):
        advantage, disadvantage = unique(advantage, adjust["advantage"]), unique(disadvantage, adjust["disadvantage"])
        mode, choice = self.settle(advantage, disadvantage, *choices)
        naturals = self.naturals(test)
        return {**choice, **({"naturals": naturals} if naturals is not None else {}), "id": rid, "creature": creature, "test": test, "ability": ability, "skill": None, "target": target,
                "mode": mode, "advantage_sources": advantage, "disadvantage_sources": disadvantage, "dice": self.dice(mode),
                "modifier": modifier, "modifier_breakdown": breakdown,
                "automatic": "fail" if adjust["auto_fail"] else None, "automatic_sources": adjust["auto_fail"],
                "critical_sources": adjust["critical"],
                "rules": unique(rules, self.rules["advantage"] if mode != "normal" else [], adjust["from_conditions"])}

    def check_d20(self, roll, spec):
        if spec["automatic"]:
            return self.evaluate(spec, None)
        self.check_dice(roll, spec)
        return self.evaluate(spec, roll.dice)

    # Dégâts et soins ---------------------------------------------------------------------------------------

    def damage_specs(self, parts, prefix, creature, critical):
        """Dés de dégâts ou de soins à lancer. Sur un critique (JU-14), le nombre de dés suit le paquet : doublés (base),
        ou dés normaux plus leur maximum (`critical_bonus`) avec la variante `max_plus_roll` (paquet 1.11.0)."""
        mode = self.package.get("critical", {}).get("damage", "double_dice") if critical else None
        multiplier = self.package["damage"]["critical"]["dice_multiplier"] if mode == "double_dice" else 1
        specs = []
        for index, part in enumerate(parts):
            if part["dice"] is None:
                continue
            dice = {"count": part["dice"]["count"]*multiplier, "faces": part["dice"]["faces"], "keep": "sum"}
            maximum = {"critical_bonus": dice["count"]*dice["faces"]} if mode == "max_plus_roll" else {}
            specs.append({**maximum, "id": f"{prefix}:{index}", "creature": creature, "test": prefix.split(":")[0], "part": index,
                          "damage_type": part.get("damage_type"), "dice": dice, "bonus": part["bonus"],
                          "critical": critical, "rules": self.rules_for(prefix.split(":")[0])})
        return specs

    def amounts(self, parts, specs, supplied):
        """Montant de chaque composante : dés + bonus, jamais négatif (SRD : 0 dégât possible, pas de dégâts négatifs)."""
        by_part = {spec["part"]: spec for spec in specs}
        out = []
        for index, part in enumerate(parts):
            spec = by_part.get(index)
            rolled, dice = self.roll_value(supplied[spec["id"]], spec) if spec else (0, None)
            maximum = spec.get("critical_bonus", 0) if spec else 0
            out.append({"part": index, "roll_id": spec["id"] if spec else None, "dice": dice, "rolled": rolled,
                        "bonus": part["bonus"], **({"critical_bonus": maximum} if maximum else {}),
                        "base": max(self.package["damage"]["minimum"], rolled + part["bonus"] + maximum),
                        "damage_type": part.get("damage_type")})
        return out

    def apply_damage(self, view, amounts, result):
        """Ordre du SRD : ajustements (moitié sur réussite) puis immunité, résistance, vulnérabilité ; arrondis à l'inférieur."""
        rules = self.package["damage"]
        components = []
        for amount in amounts:
            value = {"full": amount["base"], "none": 0, "half": amount["base"] // rules["half"]["divisor"]}[result]
            after_check, dtype, adjustments = value, amount["damage_type"], []
            if self.has_defense(view.damage_immunities, dtype):
                value, adjustments = 0, ["immunity"]
            else:
                if self.has_defense(view.damage_resistances, dtype):
                    value //= rules["resistance"]["divisor"]
                    adjustments.append("resistance")
                if self.has_defense(view.damage_vulnerabilities, dtype):
                    value *= rules["vulnerability"]["multiplier"]
                    adjustments.append("vulnerability")
            components.append({**amount, "after_check": after_check, "adjustments": adjustments, "amount": value})
        return components, sum(c["amount"] for c in components)

    def has_defense(self, values, damage_type):
        return damage_type in (values or []) or self.package["damage"]["all_types_keyword"] in (values or [])

    def hit_points(self, view, damage=0, healing=0):
        if view.hit_points is None:
            return None
        hp = view.hit_points
        temp = max(0, hp.temp - damage)
        current = max(0, hp.current - max(0, damage - hp.temp))
        current = min(hp.max, current + healing)
        return {"before": {"current": hp.current, "max": hp.max, "temp": hp.temp},
                "after": {"current": current, "max": hp.max, "temp": temp}, "dropped_to_zero": hp.current > 0 and current == 0}

    # Résolution --------------------------------------------------------------------------------------------

    def resolve_effect(self, request, creatures, gate):
        action = request.action
        if action.kind == "area_of_effect":
            return self.resolve_area(request, creatures)
        if action.kind == "recharge":
            return self.resolve_recharge(request, creatures, gate)
        if action.kind == "cast_spell":
            return self.resolve_cast(request, creatures, gate)
        if action.kind == "zone_trigger":
            return self.resolve_zone_trigger(request, creatures, gate)
        if action.kind == "recipe":
            recipe_id = action.recipe
            if recipe_id not in self.package.get("recipes", {}):
                raise ValueError("Unknown recipe")
            recipe = self.package["recipes"][recipe_id]
            if recipe.get("activation") == "spell":
                raise ValueError("Spells are cast with cast_spell")
            if action.user not in creatures:
                raise ValueError("Recipe needs a known user")
            self.owned(recipe_id, recipe, action.user, creatures)
            if recipe["status"] != "validated":
                extra = {"proposal": {k: v for k, v in recipe.items() if k not in ("name", "text_ref")}} if recipe["status"] == "proposed" else {}
                return {"outcome": "gm_referral", "referral": {"reason": "recipe_not_validated", "recipe": recipe_id,
                                                               "status": recipe["status"], **extra, "rules": [f"recipe:{recipe_id}"]}}
            return self.execute(normalize(recipe), recipe_id, request, creatures, gate)
        if action.check and action.check.test == "attack_roll" and action.check.bonus is None:
            raise ValueError("Attack bonus required")
        inline = {"check": action.check.model_dump() if action.check else None,
                  "damage": [{"dice": parse_dice(p.dice), "bonus": p.bonus, "damage_type": p.damage_type} for p in action.damage],
                  "healing": [{"dice": parse_dice(p.dice), "bonus": p.bonus} for p in action.healing],
                  "range": {"kind": "feet", "feet": action.range_feet} if action.range_feet is not None else {"kind": "self"}}
        if action.kind == "damage" and (not inline["damage"] or inline["healing"]):
            raise ValueError("Damage action needs damage parts only")
        if action.kind == "healing" and (not inline["healing"] or inline["damage"] or action.check):
            raise ValueError("Healing action needs healing parts only")
        for part in inline["damage"]:
            if part["damage_type"] not in self.package["damage"]["types"]:
                raise ValueError("Unknown damage type")
        return self.execute(inline, None, request, creatures, gate)

    def resolve_area(self, request, creatures):
        action = request.action
        if action.area is None:
            raise ValueError("Area required")
        if action.user is not None and action.user not in creatures:
            raise ValueError("Unknown user")
        placed = self.zone({}, action.area, creatures, action.user, request.context.grid)
        return {"outcome": "effects", "effects": [self.zone_outcome(placed, creatures, action.include_cells, action.range_feet,
                                                                    action.user, request.context.grid)]}

    def owned(self, recipe_id, recipe, user, creatures):
        stat_block = creatures[user].stat_block
        if stat_block and recipe["source"].startswith("monster/") and recipe["source"] != stat_block:
            raise ValueError("Recipe does not belong to this creature")

    def resolve_recharge(self, request, creatures, gate):
        """Jet de recharge (RM-19) : décrit, jamais lancé ; la table tient les compteurs d'usage."""
        action = request.action
        if action.user not in creatures or not action.recipes:
            raise ValueError("Recharge needs a user and recipes")
        rules = self.rules_for("limited_usage")
        specs = []
        for recipe_id in action.recipes:
            recipe = self.package.get("recipes", {}).get(recipe_id)
            if recipe is None or recipe.get("usage", {}).get("kind") != "recharge":
                raise ValueError("Recipe has no recharge")
            self.owned(recipe_id, recipe, action.user, creatures)
            usage = recipe["usage"]
            specs.append({"id": f"recharge:{action.user}:{recipe_id}", "creature": action.user, "test": "recharge",
                          "recipe": recipe_id, "usage": usage, "dice": {**usage["die"], "keep": "sum"}, "rules": rules})
        if len({s["id"] for s in specs}) != len(specs):
            raise ValueError("Duplicate recipe")
        supplied = {roll.id: roll for roll in request.rolls}
        if set(supplied) - {s["id"] for s in specs}:
            raise ValueError("Unexpected roll id")
        pending = [s for s in specs if s["id"] not in supplied]
        if pending:
            return {"outcome": "roll_required", "rolls": pending}
        effects = []
        for spec in specs:
            value, dice = self.roll_value(supplied[spec["id"]], spec)
            effects.append({"brick": "usage.recharge", "roll_id": spec["id"], "creature": spec["creature"], "recipe": spec["recipe"],
                            "dice": dice, "roll": value, "min": spec["usage"]["min"], "recharged": value >= spec["usage"]["min"],
                            "rules": rules})
        return {"outcome": "effects", "effects": effects}

    def execute(self, recipe, recipe_id, request, creatures, gate):
        action, context = request.action, request.context
        user = action.user
        if recipe_id is not None and user is None:
            raise ValueError("Recipe needs a user")
        if user is not None and user not in creatures:
            raise ValueError("Unknown user")
        if recipe_id is not None:
            self.owned(recipe_id, recipe, user, creatures)
        rule_keys = ["damage" if recipe["damage"] else "healing"] if recipe["damage"] or recipe["healing"] else []
        source_rules = ([f"recipe:{recipe_id}"] if recipe_id else []) + self.rules_for(*rule_keys)
        range_feet = recipe.get("range", {}).get("feet") if recipe.get("range", {}).get("kind") == "feet" else None
        effects, placed = [], None
        if action.targets is not None:
            targets = self.creature_ids(action.targets, creatures, "target")
            if recipe.get("targets", {}).get("count") is not None and len(targets) > recipe["targets"]["count"]:
                raise ValueError("Too many targets")
        elif action.area is not None:
            placed = self.zone(recipe.get("area", {}), action.area, creatures, user, context.grid)
            zone = self.zone_outcome(placed, creatures, action.include_cells, range_feet, user, context.grid)
            if zone["in_range"] is False:
                return {"outcome": "gm_referral", "referral": {"reason": "out_of_range", "zone": zone, "rules": source_rules}}
            effects.append(zone)
            targets = [hit["creature"] for hit in zone["touched"]]
        else:
            missing = ["action.area" if recipe.get("area") else "action.targets"]
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": missing, "rules": source_rules}}
        referral = gate([user, *targets] if user else targets)
        if referral:
            return referral
        check = recipe.get("check")
        rollers = {r.creature: r for r in action.rollers}
        supplied = {roll.id: roll for roll in request.rolls}
        views = {cid: self.view(creatures[cid]) for cid in targets}
        missing, checks = [], []
        grid = context.grid
        if check and check["test"] == "saving_throw":
            if check["ability"] not in self.package["abilities"]:
                raise ValueError("Unknown ability")
            target = self.target(SimpleNamespace(dc=check["dc"], target=None, ac=None), "saving_throw", creatures)
            for cid in targets:
                roller = rollers.get(cid) or SimpleNamespace(creature=cid, modifier=None, advantage=[], disadvantage=[], bonuses=[], facts={})
                adjust = self.adjustments("saving_throw", check["ability"], creatures[cid], None, {**action.facts, **roller.facts}, grid)
                missing.extend(adjust["missing"])
                modifier, breakdown = self.modifier(roller, views[cid], "saving_throw",
                                                    SimpleNamespace(ability=check["ability"], skill=None, bonuses=[]), missing,
                                                    adjust["modifiers"])
                checks.append(self.d20_spec(f"saving_throw:{cid}", cid, "saving_throw", check["ability"], target, modifier, breakdown,
                                            unique(action.advantage, roller.advantage), unique(action.disadvantage, roller.disadvantage),
                                            unique(self.rules["d20_test"], self.rules["saving_throw"], self.rules_for("saving_throw_damage")), adjust,
                                            (getattr(roller, "roll_mode", None), action.roll_mode)))
        elif check and check["test"] == "attack_roll":
            for cid in targets:
                roller = rollers.get(cid) or SimpleNamespace(advantage=[], disadvantage=[], bonuses=[], facts={})
                adjust = self.adjustments("attack_roll", check.get("ability"), creatures.get(user), creatures[cid],
                                          {**action.facts, **roller.facts}, grid)
                missing.extend(adjust["missing"])
                ac = views[cid].armor_class
                if ac is None:
                    missing.append(f"context.creatures[{cid}].armor_class")
                breakdown = [{"source": "recipe" if recipe_id else "declared", "value": check["bonus"]}]
                breakdown += [{"source": b.source, "value": b.value} for b in [*action.bonuses, *roller.bonuses]] + adjust["modifiers"]
                checks.append(self.d20_spec(f"attack_roll:{cid}", user, "attack_roll", check.get("ability"),
                                            {"kind": "ac", "value": ac, "creature": cid}, sum(b["value"] for b in breakdown),
                                            breakdown, unique(action.advantage, roller.advantage),
                                            unique(action.disadvantage, roller.disadvantage),
                                            unique(self.rules["d20_test"], self.rules["attack_roll"]), adjust,
                                            (getattr(roller, "roll_mode", None), action.roll_mode)))
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": unique(missing), "rules": source_rules}}
        attack = check and check["test"] == "attack_roll"
        damage_specs = {}
        if recipe["damage"] and not attack:
            damage_specs[None] = self.damage_specs(recipe["damage"], "damage", user, action.critical)
        possible = {s["id"] for s in checks if not s["automatic"]} | {s["id"] for specs in damage_specs.values() for s in specs}
        if attack:
            for cid in targets:
                possible |= {s["id"] for crit in (False, True) for s in self.damage_specs(recipe["damage"], f"damage:{cid}", user, crit)}
        healing_specs = self.damage_specs(recipe["healing"], "healing", user, False) if recipe["healing"] else []
        possible |= {s["id"] for s in healing_specs}
        if set(supplied) - possible:
            raise ValueError("Unexpected roll id")
        results = {spec["id"]: self.check_d20(supplied.get(spec["id"]), spec) for spec in checks
                   if spec["id"] in supplied or spec["automatic"]}
        pending = [spec for spec in checks if spec["id"] not in results]
        outcome_of = {}
        if check and check["test"] == "saving_throw":
            for cid in targets:
                result = results.get(f"saving_throw:{cid}")
                outcome_of[cid] = None if result is None else (check["on_success"] if result["success"] else "full")
            if targets and all(outcome_of[cid] == "none" for cid in targets):
                damage_specs = {}
        elif attack:
            if pending:
                return {"outcome": "roll_required", "rolls": pending}
            for cid in targets:
                result = results[f"attack_roll:{cid}"]
                outcome_of[cid] = "full" if result["success"] else "none"
                if result["success"]:
                    damage_specs[cid] = self.damage_specs(recipe["damage"], f"damage:{cid}", user, result["critical"])
        else:
            outcome_of = {cid: "full" for cid in targets}
        if not targets:
            damage_specs, healing_specs = {}, []
        for spec in [*(s for specs in damage_specs.values() for s in specs), *healing_specs]:
            if spec["id"] in supplied:
                self.roll_value(supplied[spec["id"]], spec)
            else:
                pending.append(spec)
        if pending:
            return {"outcome": "roll_required", "rolls": pending}
        effects += [results[spec["id"]] for spec in checks]
        shared = self.amounts(recipe["damage"], damage_specs[None], supplied) if None in damage_specs else None
        heal = self.amounts(recipe["healing"], healing_specs, supplied) if recipe["healing"] and targets else None
        for cid in targets:
            if recipe["damage"] and outcome_of[cid] != "none":
                amounts = shared if shared is not None else self.amounts(recipe["damage"], damage_specs[cid], supplied)
                components, total = self.apply_damage(views[cid], amounts, outcome_of[cid])
                effects.append({"brick": "outcome.damage", "creature": cid, "source": user, "recipe": recipe_id,
                                "result": outcome_of[cid], "critical": effects_critical(action, attack, results, cid),
                                "components": components, "total": total, "hit_points": self.hit_points(views[cid], damage=total),
                                "rules": source_rules + self.rules_for(*(["critical_hits"] if effects_critical(action, attack, results, cid) else []),
                                                                       "defenses", "immunity", "temporary_hit_points")})
            if heal is not None:
                total = sum(a["base"] for a in heal)
                effects.append({"brick": "outcome.healing", "creature": cid, "source": user, "recipe": recipe_id,
                                "components": heal, "total": total, "hit_points": self.hit_points(views[cid], healing=total),
                                "rules": source_rules})
        if recipe_id and recipe.get("usage"):
            effects.append({"brick": "usage.consume", "creature": user, "recipe": recipe_id, "usage": recipe["usage"],
                            "rules": self.rules_for("limited_usage")})
        return {"outcome": "effects", "effects": effects}


def effects_critical(action, attack, results, cid):
    return results[f"attack_roll:{cid}"]["critical"] if attack else action.critical


def unique(*groups):
    seen = []
    for group in groups:
        seen.extend(item for item in group if item not in seen)
    return seen
