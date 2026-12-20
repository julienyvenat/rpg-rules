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
            if activity.terrain is not None and spec.get("terrains", {}).get(activity.terrain, {}).get("max_pace", "") is None:
                return {"outcome": "gm_referral", "referral": {"reason": "vessel_speed", "activity": activity.type,
                                                               "terrain": activity.terrain, "rules": spec["rules"]}}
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
        """Voyage au rythme choisi : durée de marche, et temps écoulé avec les nuits au-delà d'une journée de voyage.

        Paquet 1.12.0 : le terrain dominant plafonne l'allure (relevée d'un cran par une bonne route), et un groupe monté
        couvre deux fois la distance pendant la première heure de chaque journée (galop, puis repos des montures)."""
        if (activity.distance_feet is None) == (activity.distance_miles is None):
            raise ValueError("Give a distance in feet or in miles")
        if activity.pace not in spec["paces"]:
            raise ValueError("Unknown travel pace")
        extra = {}
        pace_id = activity.pace
        if activity.terrain is not None or activity.road:
            if "terrains" not in spec:
                raise ValueError("Travel terrain is not encoded in this package")
            if activity.terrain not in spec["terrains"]:
                raise ValueError("Unknown travel terrain")
            order = spec["pace_order"]
            top = order.index(spec["terrains"][activity.terrain]["max_pace"]) + (spec["road_steps"] if activity.road else 0)
            max_pace = order[min(top, len(order) - 1)]
            if order.index(pace_id) > order.index(max_pace):
                extra["requested_pace"], pace_id = pace_id, max_pace
            extra.update(terrain=activity.terrain, max_pace=max_pace, road=activity.road)
        gallop_hours, factor = 0, 1
        if activity.mounted:
            if "mount" not in spec:
                raise ValueError("Mounted travel is not encoded in this package")
            gallop_hours, factor = spec["mount"]["gallop_hours_per_day"], spec["mount"]["gallop_factor"]
            extra["mounted"] = True
        pace = spec["paces"][pace_id]
        feet = activity.distance_feet if activity.distance_feet is not None else activity.distance_miles*FEET_PER_MILE
        miles = feet/FEET_PER_MILE
        extra.update(pace=pace_id, distance_miles=miles)
        if feet < FEET_PER_MILE:
            seconds = math.ceil(feet*60/(pace["feet_per_minute"]*(factor if gallop_hours else 1)))
            return seconds, seconds, {**extra, "days": 0}
        mph = pace["miles_per_hour"]
        galloped = gallop_hours*mph*factor  # distance couverte pendant les heures de galop d'une journée
        per_day = pace["miles_per_day"] + gallop_hours*mph*(factor - 1)
        day = math.ceil(pace["miles_per_day"]/mph*3600)  # journée de voyage du tableau (lent 9 h, rapide 7 h 30)

        def hours(rest):
            fast = min(rest, galloped)
            return fast/(mph*factor) + (rest - fast)/mph if galloped else rest/mph

        days = math.floor(miles/per_day)
        rest = miles - days*per_day
        if days and rest == 0:
            days, rest = days - 1, per_day
        last = math.ceil(hours(rest)*3600)
        seconds = days*day + last
        extra["days"] = days + 1
        if "terrains" in spec:  # 1.12.0 : de quoi avancer l'horloge jour par jour ; rien de plus pour un paquet épinglé
            extra.update(miles_per_day=per_day, day_seconds=day, last_day_miles=rest, last_day_seconds=last)
        return seconds, days*DAY + last, extra
