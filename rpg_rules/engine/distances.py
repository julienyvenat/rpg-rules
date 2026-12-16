"""Mesure des distances (CDC Mesure des distances, lot 0, paquet 1.8.0) : trajet sur la grille et portées.

Le paquet fixe la méthode des diagonales, le coût du terrain difficile et les allonges ; la table envoie le trajet en
cases (coin haut gauche, comme les positions des jetons) et les cases de terrain difficile. Rien n'est conservé
(RM-2).

Hauteur et altitude (paquet 1.9.0, CDC Hauteur et altitude, lot 0) : l'altitude en mètres devient une troisième
coordonnée, en cases de la grille (1,5 m), et les diagonales en hauteur se comptent comme au sol. À pied, un pas qui
change d'altitude est de l'escalade (surcoût du paquet, sauf vitesse d'escalade) ; en vol, il faut une vitesse de vol,
qui limite le déplacement. Sans altitude ni mode de déplacement, les résultats sont ceux du paquet 1.8.0.
"""
from __future__ import annotations

import math

from .kernels import KERNELS


def cell(position):
    return math.floor(position.x), math.floor(position.y)


def line(start, end):
    """Cases entrées d'une case à l'autre, une case adjacente à chaque pas (Bresenham à 8 voisins). En hauteur, l'axe
    le plus court ne bouge qu'avec l'axe moyen : le trajet garde le plus petit nombre de pas en diagonale."""
    deltas = [abs(b - a) for a, b in zip(start, end)]
    signs = [(b > a) - (b < a) for a, b in zip(start, end)]
    major, middle, minor = sorted(range(len(deltas)), key=lambda axis: -deltas[axis])
    error, minor_error = deltas[major] // 2, deltas[middle] // 2
    steps, current = [], list(start)
    for _ in range(deltas[major]):
        current[major] += signs[major]
        error -= deltas[middle]
        if error < 0:
            current[middle] += signs[middle]
            error += deltas[major]
            minor_error -= deltas[minor]
            if minor_error < 0:
                current[minor] += signs[minor]
                minor_error += deltas[middle]
        steps.append(tuple(current))
    return steps


def rounded(value):
    value = round(value, 2)
    return int(value) if value == int(value) else value


class Distances:
    def __init__(self, package):
        self.package = package
        self.params = package["distances"]
        self.heights = package.get("heights")
        self.kernel = KERNELS[package["kernel"]["id"]](package)

    def feet_per_cell(self, grid):
        return self.kernel.feet_per_cell(grid)

    def units(self, cells, grid, prefix=""):
        feet = cells * self.feet_per_cell(grid)
        return {prefix + "cells": rounded(cells), prefix + "feet": rounded(feet),
                prefix + "meters": rounded(feet * self.package["zones"]["meters_per_foot"])}

    def level(self, position, grid):
        """Altitude en cases entières (comme x et y) ; toujours 0 avec un paquet sans hauteur."""
        if not self.heights:
            return 0
        return self.kernel.altitude_cells(position, grid, whole=True)

    def length(self, dx, dy, diagonals_before=0, dz=0):
        """Longueur en cases d'un déplacement de (dx, dy, dz) cases selon la méthode du paquet (règle maison comprise) :
        la hauteur se compte comme une troisième direction de la grille."""
        major, middle, minor = sorted((dx, dy, dz), reverse=True)
        method = self.params["diagonal_method"]
        if method == "euclidean":
            return math.sqrt(major**2 + middle**2 + minor**2)
        if method == "alternate":
            # La 2e, la 4e… diagonale du trajet coûte 2 cases.
            return major + (diagonals_before + middle) // 2 - diagonals_before // 2
        return major

    def footprint(self, x, y, size):
        return {(x + i, y + j) for i in range(size) for j in range(size)}

    def speeds(self, creature):
        """Vitesses en pieds : celles de la table, sinon celles du stat block du paquet."""
        if creature.speeds is not None:
            return creature.speeds.model_dump()
        if creature.stat_block:
            return (self.package.get("monsters", {}).get(creature.stat_block) or {}).get("speed") or {}
        return {}

    def measure(self, request, creatures):
        """Distance d'un trajet à plusieurs segments (MD-1, MD-2), coût du déplacement en terrain difficile (MD-16)
        et déplacement restant (MD-4, MD-6) ; avec la hauteur, escalade et vol (HA-3, HA-8, HA-10)."""
        action, grid = request.action, request.context.grid
        if action.path is None or len(action.path) < 2:
            raise ValueError("A path needs at least two points")
        size, user = 1, None
        if action.user is not None:
            if action.user not in creatures:
                raise ValueError("Unknown user")
            user = creatures[action.user]
            size = self.kernel.view(user).size_cells
        vertical = bool(self.heights) and (action.movement_mode is not None or any(p.altitude_m for p in action.path))
        mode = action.movement_mode or "walk"
        speeds = self.speeds(user) if user is not None else {}
        climb_speed, fly_speed = speeds.get("climb") or 0, speeds.get("fly") or 0
        difficult = {(c.x, c.y) for c in action.difficult_cells}
        multiplier = self.params["difficult_terrain_multiplier"]
        climb_extra = 0 if climb_speed else (self.heights or {}).get("climb_extra_cost", 0)
        cells = [(*cell(p), self.level(p, grid)) for p in action.path]
        if sum(max(abs(b[i] - a[i]) for i in range(3)) for a, b in zip(cells, cells[1:])) > self.params["max_path_cells"]:
            raise ValueError("Path too long")
        segments, total, movement, entered, diagonals, climbed = [], 0.0, 0.0, 0, 0, False
        for (start, end), (p0, p1) in zip(zip(cells, cells[1:]), zip(action.path, action.path[1:])):
            dx, dy, dz = (abs(end[i] - start[i]) for i in range(3))
            steps = line(start, end)
            # Le terrain difficile est au sol : une créature qui vole au-dessus ne le paie pas.
            hard = [bool(self.footprint(*step[:2], size) & difficult) and (mode == "walk" or step[2] <= 0) for step in steps]
            climbing = [mode == "walk" and step[2] != previous[2] for previous, step in zip([start, *steps], steps)]
            length = self.length(dx, dy, diagonals, dz)
            if self.params["diagonal_method"] == "euclidean":
                # Part du segment en terrain difficile ou en escalade, au prorata des cases entrées.
                cost = (length * (1 + ((multiplier - 1) * sum(hard) + climb_extra * sum(climbing)) / len(steps))
                        if steps else 0.0)
            else:
                cost, previous = 0.0, start
                for step, is_hard, is_climbing in zip(steps, hard, climbing):
                    diagonal = sum(a != b for a, b in zip(step, previous)) > 1
                    base = 1 + (self.params["diagonal_method"] == "alternate" and diagonal and diagonals % 2 == 1)
                    diagonals += diagonal
                    cost += base * (multiplier if is_hard else 1) + (base * climb_extra if is_climbing else 0)
                    previous = step
            ends = {"from": {"x": start[0], "y": start[1]}, "to": {"x": end[0], "y": end[1]}}
            if vertical:
                ends["from"]["altitude_m"], ends["to"]["altitude_m"] = p0.altitude_m, p1.altitude_m
            segments.append({**ends, **self.units(length, grid), **self.units(cost, grid, "movement_")})
            total, movement, entered = total + length, movement + cost, entered + sum(hard)
            climbed = climbed or any(climbing)
        rules = ["rule:grid_movement"]
        if self.params["diagonal_method"] != "equal":
            rules.append("rule:diagonal_methods")
        if entered:
            rules.append("rule:difficult_terrain")
        if climbed:
            rules.append("rule:climb_speed" if climb_speed else "rule:climbing")
        if vertical and mode == "fly":
            rules.append("rule:fly_speed")
        effect = {"brick": "outcome.distance", "user": action.user, "diagonal_method": self.params["diagonal_method"],
                  "segments": segments, **self.units(total, grid), **self.units(movement, grid, "movement_"),
                  "difficult_cells": entered, "rules": rules}
        movement_left = action.movement_left_feet
        if vertical:
            effect.update(movement_mode=mode, climbing=climbed)
            if mode == "fly" and not fly_speed:
                effect.update(allowed=False, refusal="no_fly_speed")
            if movement_left is None and action.movement_mode is not None:
                movement_left = speeds.get(mode) or None
        if movement_left is not None:
            left = movement_left - effect["movement_feet"]
            effect.update(movement_left_feet=movement_left, remaining_feet=rounded(max(0.0, left)),
                          within_movement=left >= -1e-9)
        return {"outcome": "effects", "effects": [effect]}

    def between(self, one, other, grid=None):
        """Cases entre deux créatures (SRD « Ranges ») : d'une case adjacente à l'une jusque dans l'espace de l'autre,
        par le plus court chemin ; en hauteur aussi, une créature occupant autant de cases de haut que de large."""
        a, b = self.kernel.view(one), self.kernel.view(other)
        (ax, ay), (bx, by) = cell(a.position), cell(b.position)
        az, bz = self.level(a.position, grid), self.level(b.position, grid)

        def offset(pa, sa, pb, sb):
            gap = max(pb - (pa + sa), pa - (pb + sb))
            return gap + 1 if gap >= 0 else 0
        return self.length(offset(ax, a.size_cells, bx, b.size_cells), offset(ay, a.size_cells, by, b.size_cells),
                           dz=offset(az, a.size_cells, bz, b.size_cells))

    def reach(self, action, weapon, spell):
        """(normale, longue, règle) en pieds ; normale None : pas de limite (sort à vue ou illimité)."""
        params = self.params
        if weapon is not None:
            props = {p["key"]: p for p in weapon.get("properties") or []}
            melee = params["reach_property_feet"] if "reach" in props else params["melee_reach_feet"]
            ranged = weapon.get("weapon_type") == "ranged"
            for key in ("ammunition", "thrown"):
                if key in props:
                    distance = props[key]["range"]
                    # Une arme de corps à corps lancée attaque aussi à son allonge ; une arme à distance, jamais.
                    normal = distance["normal"] if ranged else max(melee, distance["normal"])
                    return normal, distance["long"], "rule:weapon_range"
            if ranged:
                raise ValueError("Ranged weapon without a range")
            return melee, None, "rule:reach" if "reach" in props else "rule:weapon_range"
        if spell is not None:
            kind = spell["kind"]
            if kind == "touch":
                return params["touch_feet"], None, None
            if kind == "self":
                return 0, None, None
            if kind == "distance":
                return spell["feet"] if spell["feet"] is not None else spell["miles"] * 5280, None, None
            return None, None, None
        return action.range_feet, action.long_range_feet, None

    def check_range(self, request, creatures, weapon=None, spell=None):
        """Portée d'une attaque ou d'un sort pour chaque cible (MD-7) : normale, longue (désavantage) ou hors de portée."""
        action, grid = request.action, request.context.grid
        targets = action.targets if action.targets is not None else [action.target] if action.target else []
        if action.user not in creatures or not targets or any(t not in creatures for t in targets):
            raise ValueError("Unknown user or targets")
        if sum(x is not None for x in (weapon, spell, action.range_feet)) != 1:
            raise ValueError("Give one of item, spell or range_feet")
        if action.long_range_feet is not None and (action.range_feet is None or action.long_range_feet < action.range_feet):
            raise ValueError("long_range_feet needs range_feet and cannot be shorter")
        if weapon is not None and weapon.get("category") != "weapon":
            raise ValueError("Not a weapon")
        if spell is not None and spell["kind"] == "special":
            return {"outcome": "gm_referral", "referral": {"reason": "range_special", "spell": action.spell, "rules": []}}
        if spell is not None and spell["kind"] == "self" and any(t != action.user for t in targets):
            # Portée personnelle : une autre créature n'est touchée que par la zone qui part du lanceur (area_of_effect).
            return {"outcome": "gm_referral", "referral": {"reason": "range_self", "spell": action.spell, "rules": []}}
        normal, long, rule = self.reach(action, weapon, spell)
        user = creatures[action.user]
        if user.position is None or any(creatures[t].position is None for t in targets):
            raise ValueError("Range needs placed creatures")
        effects = []
        for tid in targets:
            if spell is not None and spell["kind"] == "self":
                cells, band = 0, "normal"
            else:
                cells = self.between(user, creatures[tid], grid)
                feet = cells * self.feet_per_cell(grid)
                band = ("normal" if normal is None or feet <= normal + 1e-9
                        else "long" if long is not None and feet <= long + 1e-9 else "out_of_range")
            feet = cells * self.feet_per_cell(grid)
            rules = [rule] if rule else []
            if self.params["diagonal_method"] != "equal":
                rules.append("rule:diagonal_methods")
            effects.append({"brick": "outcome.range", "user": action.user, "target": tid, "distance_cells": rounded(cells),
                            "distance_feet": rounded(feet), "normal_feet": normal, "long_feet": long, "band": band,
                            "disadvantage": band == "long", "rules": rules})
        return {"outcome": "effects", "effects": effects}
