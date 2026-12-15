"""Mesure des distances (CDC Mesure des distances, lot 0, paquet 1.8.0) : trajet sur la grille et portées.

Le paquet fixe la méthode des diagonales, le coût du terrain difficile et les allonges ; la table envoie le trajet en
cases (coin haut gauche, comme les positions des jetons) et les cases de terrain difficile. Rien n'est conservé
(RM-2). La hauteur n'entre pas encore dans les distances (lot 5).
"""
from __future__ import annotations

import math

from .kernels import KERNELS


def cell(position):
    return math.floor(position.x), math.floor(position.y)


def line(start, end):
    """Cases entrées d'une case à l'autre, une case adjacente à chaque pas (Bresenham à 8 voisins)."""
    (x0, y0), (x1, y1) = start, end
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx, sy = (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0)
    steps, x, y = [], x0, y0
    if dx >= dy:
        error = dx // 2
        for _ in range(dx):
            x, error = x + sx, error - dy
            if error < 0:
                y, error = y + sy, error + dx
            steps.append((x, y))
    else:
        error = dy // 2
        for _ in range(dy):
            y, error = y + sy, error - dx
            if error < 0:
                x, error = x + sx, error + dy
            steps.append((x, y))
    return steps


def rounded(value):
    value = round(value, 2)
    return int(value) if value == int(value) else value


class Distances:
    def __init__(self, package):
        self.package = package
        self.params = package["distances"]
        self.kernel = KERNELS[package["kernel"]["id"]](package)

    def feet_per_cell(self, grid):
        return self.kernel.feet_per_cell(grid)

    def units(self, cells, grid, prefix=""):
        feet = cells * self.feet_per_cell(grid)
        return {prefix + "cells": rounded(cells), prefix + "feet": rounded(feet),
                prefix + "meters": rounded(feet * self.package["zones"]["meters_per_foot"])}

    def length(self, dx, dy, diagonals_before=0):
        """Longueur en cases d'un déplacement de (dx, dy) cases selon la méthode du paquet (règle maison comprise)."""
        diagonal, straight = min(dx, dy), abs(dx - dy)
        method = self.params["diagonal_method"]
        if method == "euclidean":
            return math.hypot(dx, dy)
        if method == "alternate":
            # La 2e, la 4e… diagonale du trajet coûte 2 cases.
            return straight + diagonal + (diagonals_before + diagonal) // 2 - diagonals_before // 2
        return straight + diagonal

    def footprint(self, x, y, size):
        return {(x + i, y + j) for i in range(size) for j in range(size)}

    def measure(self, request, creatures):
        """Distance d'un trajet à plusieurs segments (MD-1, MD-2), coût du déplacement en terrain difficile (MD-16)
        et déplacement restant (MD-4, MD-6)."""
        action, grid = request.action, request.context.grid
        if action.path is None or len(action.path) < 2:
            raise ValueError("A path needs at least two points")
        size = 1
        if action.user is not None:
            if action.user not in creatures:
                raise ValueError("Unknown user")
            size = self.kernel.view(creatures[action.user]).size_cells
        difficult = {(c.x, c.y) for c in action.difficult_cells}
        multiplier = self.params["difficult_terrain_multiplier"]
        cells = [cell(p) for p in action.path]
        if sum(max(abs(b[0] - a[0]), abs(b[1] - a[1])) for a, b in zip(cells, cells[1:])) > self.params["max_path_cells"]:
            raise ValueError("Path too long")
        segments, total, movement, entered, diagonals = [], 0.0, 0.0, 0, 0
        for start, end in zip(cells, cells[1:]):
            dx, dy = abs(end[0] - start[0]), abs(end[1] - start[1])
            steps = line(start, end)
            hard = [bool(self.footprint(*step, size) & difficult) for step in steps]
            length = self.length(dx, dy, diagonals)
            if self.params["diagonal_method"] == "euclidean":
                # Part du segment en terrain difficile, au prorata des cases entrées.
                cost = length * (1 + (multiplier - 1) * sum(hard) / len(steps)) if steps else 0.0
            else:
                cost, previous = 0.0, start
                for step, is_hard in zip(steps, hard):
                    diagonal = step[0] != previous[0] and step[1] != previous[1]
                    base = 1 + (self.params["diagonal_method"] == "alternate" and diagonal and diagonals % 2 == 1)
                    diagonals += diagonal
                    cost += base * (multiplier if is_hard else 1)
                    previous = step
            segments.append({"from": {"x": start[0], "y": start[1]}, "to": {"x": end[0], "y": end[1]},
                             **self.units(length, grid), **self.units(cost, grid, "movement_")})
            total, movement, entered = total + length, movement + cost, entered + sum(hard)
        rules = ["rule:grid_movement"]
        if self.params["diagonal_method"] != "equal":
            rules.append("rule:diagonal_methods")
        if entered:
            rules.append("rule:difficult_terrain")
        effect = {"brick": "outcome.distance", "user": action.user, "diagonal_method": self.params["diagonal_method"],
                  "segments": segments, **self.units(total, grid), **self.units(movement, grid, "movement_"),
                  "difficult_cells": entered, "rules": rules}
        if action.movement_left_feet is not None:
            left = action.movement_left_feet - effect["movement_feet"]
            effect.update(movement_left_feet=action.movement_left_feet, remaining_feet=rounded(max(0.0, left)),
                          within_movement=left >= -1e-9)
        return {"outcome": "effects", "effects": [effect]}

    def between(self, one, other):
        """Cases entre deux créatures (SRD « Ranges ») : d'une case adjacente à l'une jusque dans l'espace de l'autre,
        par le plus court chemin."""
        a, b = self.kernel.view(one), self.kernel.view(other)
        (ax, ay), (bx, by) = cell(a.position), cell(b.position)

        def offset(pa, sa, pb, sb):
            gap = max(pb - (pa + sa), pa - (pb + sb))
            return gap + 1 if gap >= 0 else 0
        return self.length(offset(ax, a.size_cells, bx, b.size_cells), offset(ay, a.size_cells, by, b.size_cells))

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
                cells = self.between(user, creatures[tid])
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
