"""Temps de jeu (lot 6, RM-21 et RM-22) : conversion des durées en secondes de jeu et durées estimées par activité.

Les unités et les activités viennent du paquet de système ; une estimation non validée est renvoyée au MJ (RM-27).
"""
from __future__ import annotations

import math

FEET_PER_MILE = 5280
DAY = 86400


class Clock:
    def __init__(self, package, spell):
        self.time = package["time"]
        self.units = self.time["units"]
        self.spell = spell  # lecture d'un sort du catalogue (données SRD)

    def seconds(self, amount, unit):
        if unit not in self.units:
            raise ValueError("Unknown time unit")
        return amount*self.units[unit]["seconds"]

    def brick(self, **values):
        seconds = values["seconds"]
        rounds = seconds // self.units["round"]["seconds"] if seconds is not None and seconds % self.units["round"]["seconds"] == 0 else None
        return {"brick": "time.duration", **values, "rounds": rounds}

    def convert(self, request):
        duration = request.action.duration
        if duration is None or (duration.spell is None) == (duration.unit is None):
            raise ValueError("Give either a spell or an amount and a unit")
        if duration.unit is not None:
            if duration.amount is None:
                raise ValueError("Missing amount")
            unit = self.units.get(duration.unit) or {}
            return {"outcome": "effects", "effects": [self.brick(
                amount=duration.amount, unit=duration.unit, seconds=self.seconds(duration.amount, duration.unit),
                kind="timed", concentration=False, up_to=False, rules=unit.get("rules", []))]}
        ref = duration.spell if duration.spell.startswith("spell/") else "spell/" + duration.spell
        data = self.spell(ref)
        spec, rules = data["duration"], [ref]
        if spec["kind"] == "timed" and spec["unit"] in self.units:
            seconds = self.seconds(spec["amount"], spec["unit"])
        elif spec["kind"] in self.time["instant_kinds"]:
            seconds = 0
        elif spec["kind"] in self.time["indefinite_kinds"]:
            seconds = None
        else:
            return {"outcome": "gm_referral", "referral": {"reason": "duration_not_encoded", "kind": spec["kind"], "rules": rules}}
        return {"outcome": "effects", "effects": [self.brick(
            spell=ref, amount=spec["amount"], unit=spec["unit"], seconds=seconds, kind=spec["kind"],
            concentration=data["concentration"], up_to=spec["up_to"], rules=rules)]}

    def estimate(self, request):
        activity = request.action.activity
        if activity is None:
            raise ValueError("Missing activity")
        spec = self.time["activities"].get(activity.type)
        if spec is None:
            return {"outcome": "gm_referral", "referral": {"reason": "activity_not_encoded", "activity": activity.type, "rules": []}}
        if "paces" in spec:
            seconds, elapsed, extra = self.travel(spec, activity)
        elif "variants" in spec:
            if activity.variant not in spec["variants"]:
                raise ValueError("Unknown activity variant")
            seconds, extra = spec["variants"][activity.variant], {"variant": activity.variant}
        else:
            seconds, extra = spec["seconds"], {}
        if "paces" not in spec:
            seconds *= activity.count
            elapsed = seconds
            extra["count"] = activity.count
        if spec["status"] != "validated":
            return {"outcome": "gm_referral", "referral": {"reason": "rule_not_validated", "status": spec["status"], "activity": activity.type,
                                                           "suggested_seconds": seconds, "rules": spec["rules"]}}
        return {"outcome": "effects", "effects": [{"brick": "time.estimate", "activity": activity.type, **extra,
                                                   "seconds": seconds, "elapsed_seconds": elapsed, "rules": spec["rules"]}]}

    def travel(self, spec, activity):
        """Voyage au rythme choisi : durée de marche, et temps écoulé avec les nuits au-delà d'une journée de voyage."""
        if (activity.distance_feet is None) == (activity.distance_miles is None):
            raise ValueError("Give a distance in feet or in miles")
        if activity.pace not in spec["paces"]:
            raise ValueError("Unknown travel pace")
        pace = spec["paces"][activity.pace]
        feet = activity.distance_feet if activity.distance_feet is not None else activity.distance_miles*FEET_PER_MILE
        miles = feet/FEET_PER_MILE
        if feet < FEET_PER_MILE:
            seconds = math.ceil(feet*60/pace["feet_per_minute"])
            return seconds, seconds, {"pace": activity.pace, "distance_miles": miles, "days": 0}
        days = math.floor(miles/pace["miles_per_day"])
        rest = miles - days*pace["miles_per_day"]
        if days and rest == 0:
            days, rest = days - 1, pace["miles_per_day"]
        last = math.ceil(rest/pace["miles_per_hour"]*3600)
        day = math.ceil(pace["miles_per_day"]/pace["miles_per_hour"]*3600)  # journée de voyage du tableau (lent 9 h, rapide 7 h 30)
        seconds = days*day + last
        return seconds, days*DAY + last, {"pace": activity.pace, "distance_miles": miles, "days": days + 1}
