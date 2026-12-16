"""Hauteur et altitude (CDC Hauteur et altitude, lot 0, paquet 1.9.0) : sauts, chutes et créatures en vol qui tombent.

Le paquet fixe les règles (`heights`) : saut en longueur et en hauteur selon la Force, dés de dégâts de chute par
tranche de hauteur et état à l'arrivée, causes de chute d'une créature en vol. Aucun dé n'est lancé : les dégâts de
chute sont décrits, la table renvoie les dés, puis les dégâts et l'état à terre sont calculés. Distances, escalade et
vol sont dans `distances.py`, les zones d'effet avec l'altitude dans `zones.py`.
"""
from __future__ import annotations

import math

from .conditions import ConditionEngine, Ledger
from .distances import Distances, rounded
from .kernels import KERNELS


class Heights:
    def __init__(self, package):
        self.package = package
        self.params = package["heights"]
        self.kernel = KERNELS[package["kernel"]["id"]](package)
        self.meters_per_foot = package["zones"]["meters_per_foot"]

    def user(self, action, creatures):
        if action.user is None or action.user not in creatures:
            raise ValueError("Unknown user")
        return creatures[action.user]

    def jump(self, request, creatures):
        """Saut en longueur ou en hauteur (SRD « Long Jump », « High Jump ») : distance la plus longue selon la Force,
        moitié sans élan, et déplacement qu'il coûte (un pied par pied sauté)."""
        action, grid = request.action, request.context.grid
        creature = self.user(action, creatures)
        if action.jump is None:
            raise ValueError("Jump type required")
        params, rule = self.params["jump"], f"rule:{action.jump}_jump"
        score = (self.kernel.view(creature).abilities or {}).get(params["ability"])
        if score is None:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "rules": [rule],
                                                           "missing": [f"context.creatures[{creature.id}].abilities.{params['ability']}"]}}
        if action.jump == "long":
            feet = score
        else:
            feet = max(params["high_minimum_feet"], params["high_base_feet"] + self.kernel.ability_modifier(score))
        if not action.running_start:
            feet *= params["standing_factor"]
        effect = {"brick": "outcome.jump", "user": creature.id, "jump": action.jump, "running_start": action.running_start,
                  "max_feet": rounded(feet), "max_meters": rounded(feet * self.meters_per_foot),
                  "max_cells": rounded(feet / self.kernel.feet_per_cell(grid)), "rules": [rule]}
        movement = feet
        if action.jump_feet is not None:
            movement = action.jump_feet
            effect.update(jump_feet=action.jump_feet, allowed=action.jump_feet <= feet + 1e-9)
        effect["movement_feet"] = rounded(movement)
        if action.movement_left_feet is not None:
            left = action.movement_left_feet - movement
            effect.update(movement_left_feet=action.movement_left_feet, remaining_feet=rounded(max(0.0, left)),
                          within_movement=left >= -1e-9)
        return {"outcome": "effects", "effects": [effect]}

    def fall(self, request, creatures, gate):
        """Chute (SRD « Falling ») : dés de dégâts selon la hauteur, au plus le maximum du paquet, puis l'état à terre si
        la chute inflige des dégâts. Hauteur donnée (`fall_m`), sinon altitude de la créature moins celle du sol d'arrivée."""
        action = request.action
        creature = self.user(action, creatures)
        if action.fall_m is not None:
            meters = action.fall_m
        else:
            if creature.position is None:
                raise ValueError("Fall needs fall_m or a placed creature")
            meters = creature.position.altitude_m - (action.landing_altitude_m or 0)
            if meters < 0:
                raise ValueError("Landing above the creature")
        params = self.params["fall"]
        feet = round(meters / self.meters_per_foot, 6)
        dice = min(params["max_dice"], math.floor(feet / params["feet_per_die"]))
        fall = {"brick": "outcome.fall", "creature": creature.id, "fall_meters": rounded(meters), "fall_feet": rounded(feet),
                "dice": dice, "damage_type": params["damage_type"], "prone": False, "rules": ["rule:falling"]}
        if not dice:
            return {"outcome": "effects", "effects": [fall]}
        recipe = {"check": None, "healing": [],
                  "damage": [{"dice": {"count": dice, "faces": params["die"]}, "bonus": 0, "damage_type": params["damage_type"]}]}
        inline = action.model_copy(update={"user": None, "targets": [creature.id], "area": None, "critical": False})
        result = self.kernel.execute(recipe, None, request.model_copy(update={"action": inline}), creatures, gate)
        if result["outcome"] != "effects":
            return result
        damage = sum(e["total"] for e in result["effects"] if e["brick"] == "outcome.damage")
        effects = [fall, *result["effects"]]
        if not damage:
            return {"outcome": "effects", "effects": effects}
        engine = ConditionEngine(self.package, saves=None)
        ledger = Ledger(engine.book, creatures, request.context)
        engine.place(ledger, creature.id, params["condition"], None, None, [], None, request.context)
        fall["prone"] = not any(e["brick"] == "effect.condition_immunity" for e in ledger.effects)
        landed = ledger.result()
        return {**landed, "effects": effects + landed["effects"]}

    def falls(self, result, creatures, target):
        """Une créature en vol tombe si elle devient neutralisée ou à terre, ou si sa vitesse tombe à 0, sauf vol
        stationnaire (SRD « Flying ») : brique `effect.falls` ajoutée à la pose d'un état ; la chute se résout ensuite."""
        creature = creatures[target]
        if result["outcome"] != "effects" or target not in result.get("conditions", {}) or not creature.flying:
            return
        if Distances(self.package).speeds(creature).get("hover"):
            return
        altitude = creature.position.altitude_m if creature.position is not None else None
        if altitude is not None and altitude <= 0:
            return
        book = ConditionEngine(self.package, saves=None).book
        before = self.reason(book, book.effective([book.record(c) for c in creature.conditions]))
        after = self.reason(book, result["conditions"][target])
        if after and not before:
            result["effects"].append({"brick": "effect.falls", "creature": target, "altitude_m": altitude, "reason": after,
                                      "rules": ["rule:flying"]})

    def reason(self, book, records):
        present = {record["id"] for record in records}
        for cause in self.params["flying_falls_when"]:
            if cause == "speed_zero":
                if any(brick.get("set") == 0 for _, brick in book.bricks(records, {"effect.speed"})):
                    return cause
            elif cause in present:
                return cause
        return None
