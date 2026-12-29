"""Moteur d'états générique (lot 2, RM-6 à RM-11) : recettes en briques, déclencheurs de fin, cumul et états inclus.

Aucun état n'est codé en dur : tout vient des recettes du paquet de système. Sans mémoire (RM-2) : la table envoie
les instances d'états actives et reçoit les instances à poser ou à retirer, puis la liste complète qui en résulte.
Seules les recettes `validated` s'exécutent (RM-27) ; le reste est renvoyé au MJ.
"""
from __future__ import annotations

import math

from .package import VOCABULARY

FACTS = VOCABULARY["facts"]
INDEFINITE = math.inf
D20_BRICKS = {"effect.roll_mode", "effect.auto_fail", "effect.d20_modifier", "effect.critical_on_hit"}
TRIGGER_DEFAULTS = {"end.turn_start": {"creature": "self", "next": False}, "end.turn_end": {"creature": "self", "next": False},
                    "end.concentration": {"creature": "source"}, "end.event": {"requires_movement": False}}
RECORD_FIELDS = ("id", "instance", "level", "source", "parent", "applied_at", "applied_round", "applied_turn", "expires_at", "end_triggers")


def condition_ref(identifier):
    return identifier if identifier.startswith("condition/") else "condition/" + identifier


def whole(value, minimum=0):
    """Entier JSON (booléens exclus) supérieur ou égal au minimum."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def unique(items):
    seen = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen


class ConditionBook:
    """Lecture des recettes d'états d'un paquet et calculs génériques sur les instances."""

    def __init__(self, package):
        self.recipes = package.get("conditions", {})
        self.units = {key: unit["seconds"] for key, unit in ((package.get("time") or {}).get("units") or {}).items()}

    def recipe(self, cid):
        return self.recipes.get(cid)

    def validated(self, cid):
        recipe = self.recipes.get(cid)
        return recipe if recipe and recipe["status"] == "validated" else None

    def status(self, cid):
        recipe = self.recipes.get(cid)
        return recipe["status"] if recipe else "text_only"

    def mode(self, cid):
        recipe = self.validated(cid)
        return recipe["stacking"]["mode"] if recipe else "longest_duration"

    def key(self, cid, source=None, parent=None):
        if parent:
            return f"{parent}>{cid}"
        if self.mode(cid) != "longest_duration" or not source:
            return cid
        return f"{cid}@{source}"

    # --- déclencheurs de fin (RM-8) ---
    def trigger(self, raw):
        """Valide un déclencheur `end.*` et le complète de ses valeurs par défaut (forme canonique, déterministe)."""
        trigger = dict(raw)
        spec = VOCABULARY["bricks"].get(trigger.get("brick"))
        if spec is None or spec["type"] != "end_trigger" or not set(trigger) - {"brick"} <= set(spec["params"]):
            raise ValueError("Invalid end trigger")
        name = trigger["brick"]
        trigger = {**TRIGGER_DEFAULTS.get(name, {}), **trigger}
        if name == "end.duration":
            if "seconds" not in trigger:
                unit = trigger.get("unit")
                if not isinstance(unit, str) or unit not in self.units or not whole(trigger.get("amount")):
                    raise ValueError("Invalid duration")
                trigger["seconds"] = trigger["amount"]*self.units[unit]
            if not whole(trigger["seconds"]):
                raise ValueError("Invalid duration")
        elif name == "end.rounds":
            if not whole(trigger.get("count"), 1) or "round" not in self.units:
                raise ValueError("Invalid round count")
        elif name == "end.repeat_save":
            if not isinstance(trigger.get("ability"), str) or not whole(trigger.get("dc")) \
                    or trigger.get("when") not in ("turn_start", "turn_end"):
                raise ValueError("Invalid repeated save")
        elif name == "end.rest":
            if trigger.get("rest") not in ("short", "long") or not whole(trigger.get("levels", 1), 1):
                raise ValueError("Invalid rest trigger")
        elif name == "end.event":
            if not isinstance(trigger.get("event"), str) or not isinstance(trigger["requires_movement"], bool):
                raise ValueError("Invalid event trigger")
        elif name in ("end.turn_start", "end.turn_end", "end.concentration"):
            if not isinstance(trigger["creature"], str) or not isinstance(trigger.get("next", False), bool):
                raise ValueError("Invalid turn trigger")
        return trigger

    def max_seconds(self, triggers):
        """Durée maximale en secondes de jeu d'après les déclencheurs de temps (RM-21) ; None si aucun."""
        spans = [t["seconds"] for t in triggers if t["brick"] == "end.duration"]
        spans += [t["count"]*self.units["round"] for t in triggers if t["brick"] == "end.rounds"]
        return min(spans) if spans else None

    def expiry(self, record):
        """Horloge d'expiration : (secondes, connue). Sans déclencheur de temps, l'échéance fournie par la table est gardée."""
        span = self.max_seconds(record["end_triggers"])
        if span is None:
            return record.get("expires_at"), True
        if record["applied_at"] is not None:
            return record["applied_at"] + span, True
        return record.get("expires_at"), record.get("expires_at") is not None

    # --- instances ---
    def record(self, condition):
        cid = condition_ref(condition.id)
        triggers = [self.trigger(t.model_dump()) for t in condition.end_triggers]
        key = self.key(cid, condition.source, condition.parent)
        if condition.instance not in (None, key):
            raise ValueError("Condition instance does not match its condition, source and parent")
        recipe = self.validated(cid)
        if recipe and recipe["stacking"]["mode"] == "levels" and (condition.level or 1) > recipe["stacking"]["max"]:
            raise ValueError("Condition level above its maximum")
        record = {"id": cid, "instance": key,
                  "level": condition.level, "source": condition.source, "parent": condition.parent,
                  "applied_at": condition.applied_at, "applied_round": condition.applied_round,
                  "applied_turn": condition.applied_turn, "expires_at": condition.expires_at, "end_triggers": triggers}
        if self.mode(cid) == "levels" and record["level"] is None:
            record["level"] = 1
        record["expires_at"] = self.expiry(record)[0]
        return record

    def effective(self, records):
        """Instances + états inclus (RM-10) que la table n'aurait pas encore enregistrés, ajoutés de façon déterministe."""
        records = [dict(r) for r in records]
        keys = {r["instance"] for r in records}
        if len(keys) != len(records):
            raise ValueError("Duplicate condition instance")
        index = 0
        while index < len(records):
            parent = records[index]
            recipe = self.validated(parent["id"])
            for included in recipe["includes"] if recipe else []:
                key = self.key(included["condition"], parent=parent["instance"])
                if key not in keys:
                    keys.add(key)
                    records.append(self.blank(included["condition"], parent["source"], parent=parent["instance"]))
            index += 1
        return records

    def blank(self, cid, source, parent=None, level=None, triggers=(), context=None):
        record = {"id": cid, "instance": self.key(cid, source, parent), "level": level, "source": source, "parent": parent,
                  "applied_at": getattr(context, "clock_seconds", None), "applied_round": getattr(context, "round", None),
                  "applied_turn": getattr(context, "turn", None), "expires_at": None, "end_triggers": list(triggers)}
        if self.mode(cid) == "levels" and level is None:
            record["level"] = 1
        record["expires_at"] = self.expiry(record)[0]
        return record

    def bricks(self, records, names=None):
        """Briques actives (état validé seulement), avec l'instance qui les porte. Un état auquel la créature est
        immunisée par un autre état (pétrifié → empoisonné) n'a pas d'effet, même s'il était déjà posé."""
        active = [(record, brick) for record in records if (recipe := self.validated(record["id"])) for brick in recipe["effects"]]
        immune = {c for _, brick in active if brick["brick"] == "effect.condition_immunity" for c in brick["conditions"]}
        return [(record, brick) for record, brick in active
                if record["id"] not in immune and (names is None or brick["brick"] in names)]

    def immune(self, creature, records, cid):
        if cid in {condition_ref(c) for c in creature.condition_immunities}:
            return "creature"
        for record, brick in self.bricks(records, {"effect.condition_immunity"}):
            if cid in brick["conditions"]:
                return record["id"]
        return None

    # --- tests d20 (appelé par le noyau) ---
    def d20_adjustments(self, test, ability, roller, target, facts):
        """Effets des états du lanceur (scope=self) et de la cible (scope=against) sur un test d20."""
        out = {"advantage": [], "disadvantage": [], "auto_fail": [], "modifiers": [], "critical": [], "missing": []}
        facts = dict(facts)

        def holds(conditions):
            known = {name: facts.get(name, FACTS[name]["default"]) for name in conditions}
            if any(value is not None and value != conditions[name] for name, value in known.items()):
                return False
            unknown = [f"action.facts.{name}" for name, value in known.items() if value is None]
            out["missing"].extend(unknown)
            return not unknown

        for scope, owner, other in (("self", roller, target), ("against", target, roller)):
            if owner is None:
                continue
            for record, brick in self.bricks(self.effective([self.record(c) for c in owner.conditions]), D20_BRICKS):
                name = brick["brick"]
                brick_scope = brick.get("scope", "against" if name == "effect.critical_on_hit" else "self")
                applies = brick.get("applies_to", ["attack_roll"] if name == "effect.critical_on_hit" else [])
                if brick_scope != scope or test not in applies or ("abilities" in brick and ability not in brick["abilities"]):
                    continue
                relation = brick.get("relation")
                if relation and other is None:
                    out["missing"].append("action.target")
                    continue
                if relation and record["source"] is None:
                    out["missing"].append(f"context.creatures[{owner.id}].conditions[{record['instance']}].source")
                    continue
                if relation == "source" and other.id != record["source"] or relation == "not_source" and other.id == record["source"]:
                    continue
                if name == "effect.critical_on_hit":
                    if holds({"attacker_within_5ft": True}):
                        out["critical"].append(record["id"])
                    continue
                if "range" in brick and not holds({"attacker_within_5ft": brick["range"] == "within_5ft"}):
                    continue
                if not holds(brick.get("when", {})):
                    continue
                if name == "effect.roll_mode":
                    out[brick["mode"]].append(record["id"])
                elif name == "effect.auto_fail":
                    out["auto_fail"].append(record["id"])
                else:
                    level = (record["level"] or 1) if brick.get("per_level") else 1
                    # `type` (bonus typé) et `scope: against` (défense de la cible) : noyau d20_degrees seulement.
                    out["modifiers"].append({"source": record["id"], "value": brick["value"]*level,
                                             **({"type": brick["type"]} if "type" in brick else {}),
                                             **({"scope": "against"} if scope == "against" else {})})
        return {key: unique(value) if key != "modifiers" else value for key, value in out.items()}


class Ledger:
    """États de toutes les créatures du contexte pendant une résolution, et briques produites."""

    def __init__(self, book, creatures, context):
        self.book, self.creatures, self.context = book, creatures, context
        self.records = {cid: book.effective([book.record(c) for c in creature.conditions]) for cid, creature in creatures.items()}
        self.effects, self.notes, self.changed = [], [], []

    def find(self, cid, instance):
        return next((r for r in self.records[cid] if r["instance"] == instance), None)

    def touch(self, cid):
        if cid not in self.changed:
            self.changed.append(cid)

    def put(self, cid, record, replaces=None, persisted_from=None):
        records = self.records[cid]
        old = self.find(cid, replaces or record["instance"])
        if old == record:
            return
        if old is not None:
            records[records.index(old)] = record
        else:
            records.append(record)
        brick = {"brick": "effect.apply_condition", "creature": cid, "condition": record["id"],
                 **{k: record[k] for k in RECORD_FIELDS if k != "id"}}
        if old is not None:
            brick["replaces"] = old["instance"]
        if persisted_from:
            brick["persisted_from"] = persisted_from
        self.effects.append(brick)
        self.touch(cid)

    def end(self, cid, instance, reason):
        """Retire une instance ; ses états inclus prennent fin avec elle ou persistent seuls (RM-10)."""
        record = self.find(cid, instance)
        if record is None:
            return
        self.records[cid].remove(record)
        self.effects.append({"brick": "effect.remove_condition", "creature": cid, "condition": record["id"],
                             "instance": instance, "reason": reason})
        self.touch(cid)
        recipe = self.book.validated(record["id"])
        rules = {item["condition"]: item["ends_with_parent"] for item in recipe["includes"]} if recipe else {}
        for child in [r for r in self.records[cid] if r["parent"] == instance]:
            if rules.get(child["id"], True):
                self.end(cid, child["instance"], "parent_ended")
                continue
            self.records[cid].remove(child)
            self.effects.append({"brick": "effect.remove_condition", "creature": cid, "condition": child["id"],
                                 "instance": child["instance"], "reason": "parent_ended"})
            alone = {**child, "parent": None, "instance": self.book.key(child["id"], child["source"])}
            if self.find(cid, alone["instance"]) is None:
                self.put(cid, alone, persisted_from=instance)
            else:
                self.notes.append({"code": "already_present", "creature": cid, "condition": child["id"], "instance": alone["instance"]})

    def lower(self, cid, record, levels, reason):
        remaining = (record["level"] or 1) - levels
        if remaining <= 0:
            self.end(cid, record["instance"], reason)
        else:
            self.put(cid, {**record, "level": remaining})

    def speed_zero(self, cid):
        return any(brick.get("set") == 0 for _, brick in self.book.bricks(self.records[cid], {"effect.speed"}))

    def end_concentration(self, concentrator, reason="concentration_ended"):
        for cid in self.creatures:
            for record in list(self.records[cid]):
                if any(t["brick"] == "end.concentration" and self.resolve(t["creature"], cid, record) == concentrator
                       for t in record["end_triggers"]) and self.find(cid, record["instance"]):
                    self.end(cid, record["instance"], reason)

    @staticmethod
    def resolve(who, owner, record):
        return owner if who == "self" else record["source"] if who == "source" else who

    def result(self):
        data = {"outcome": "effects", "effects": self.effects,
                "conditions": {cid: [{k: r[k] for k in RECORD_FIELDS} for r in self.records[cid]] for cid in self.changed}}
        if self.notes:
            data["notes"] = self.notes
        return data


class ConditionEngine:
    """Actions `apply_condition`, `remove_condition`, `condition_event`, `describe_conditions`, `expire_conditions`."""

    def __init__(self, package, saves):
        self.book = ConditionBook(package)
        self.saves = saves  # callback du noyau pour les sauvegardes répétées (aucun dé n'est lancé ici)

    def referral(self, reason, conditions, **extra):
        return {"outcome": "gm_referral", "referral": {"reason": reason, "conditions": conditions,
                                                       "statuses": {c: self.book.status(c) for c in conditions}, **extra,
                                                       "rules": list(conditions)}}

    def target(self, action, creatures, required=True):
        if action.target is None:
            if required:
                raise ValueError("Missing target creature")
            return None
        if action.target not in creatures:
            raise ValueError("Unknown target creature")
        return action.target

    def apply(self, request, creatures):
        action, context = request.action, request.context
        target = self.target(action, creatures)
        if not action.condition:
            raise ValueError("Missing condition")
        cid = condition_ref(action.condition)
        if not self.book.validated(cid):
            return self.referral("condition_not_encoded", [cid])
        triggers = [self.book.trigger(t.model_dump()) for t in action.end_triggers]
        ledger = Ledger(self.book, creatures, context)
        saved = self.save_against(request, creatures, ledger, target, cid)
        if saved is not None and saved["outcome"] != "effects":
            return saved
        if saved is not None:
            ledger.effects.extend(saved["effects"])
            if saved["effects"][-1]["success"]:
                ledger.notes.append({"code": "saved", "creature": target, "condition": cid})
                return ledger.result()
        before = {b["brick"] for _, b in self.book.bricks(ledger.records[target])}
        self.place(ledger, target, cid, action.source, None, triggers, action.level, context)
        after = self.book.bricks(ledger.records[target], {"effect.breaks_concentration", "effect.drop_held"})
        for name in unique(b["brick"] for _, b in after):
            if name not in before:
                ledger.effects.append({"brick": name, "creature": target, "from": next(r["id"] for r, b in after if b["brick"] == name)})
                if name == "effect.breaks_concentration":
                    ledger.end_concentration(target)
        return ledger.result()

    def save_against(self, request, creatures, ledger, target, cid):
        """Sauvegarde de la cible avant la pose (`action.check`, ET-2) : résolue par le noyau, sans dé lancé ici.

        Une cible immunisée ne fait pas de jet : `place` signale l'immunité. Sans `check`, aucun jet n'est attendu."""
        check = request.action.check
        if check is None:
            if request.rolls:
                raise ValueError("Unexpected roll id")
            return None
        if check.test != "saving_throw" or check.dc is None or check.ability is None:
            raise ValueError("apply_condition only accepts a saving throw check with ability and dc")
        if self.book.immune(ledger.creatures[target], ledger.records[target], cid):
            if request.rolls:
                raise ValueError("Unexpected roll id")
            return None
        return self.saves(request, creatures, [(f"saving_throw:{target}", target, check.ability, check.dc)])

    def place(self, ledger, target, cid, source, parent, triggers, level, context):
        recipe = self.book.validated(cid)
        immune = self.book.immune(ledger.creatures[target], ledger.records[target], cid)
        if immune:
            ledger.effects.append({"brick": "effect.condition_immunity", "creature": target, "conditions": [cid], "from": immune})
            return
        mode = recipe["stacking"]["mode"]
        record = self.book.blank(cid, source, parent, level, triggers, context)
        existing = ledger.find(target, record["instance"])
        if mode == "levels":
            current = existing["level"] if existing else 0
            crossed = current < recipe["stacking"]["max"]
            record["level"] = min(recipe["stacking"]["max"], current + (level or 1))
            if existing and record["level"] == current and not triggers:
                ledger.notes.append({"code": "kept_existing", "creature": target, "condition": cid, "instance": existing["instance"]})
                return
            if existing and not triggers:
                record["end_triggers"], record["expires_at"] = existing["end_triggers"], existing["expires_at"]
        elif existing and parent is None:
            if mode == "strongest":
                record["level"] = level or 1
                stronger = (record["level"], self.remaining(record, context)) > ((existing["level"] or 1), self.remaining(existing, context))
            else:
                stronger = self.remaining(record, context) > self.remaining(existing, context)
            if not stronger:
                ledger.notes.append({"code": "kept_existing", "creature": target, "condition": cid, "instance": existing["instance"]})
                return
        elif existing:
            return
        ledger.put(target, record)
        if mode == "levels" and crossed and record["level"] >= recipe["stacking"]["max"]:
            ledger.effects.extend({**brick, "creature": target, "cause": cid} for brick in recipe["stacking"]["at_max"])
        for included in recipe["includes"]:
            self.place(ledger, target, included["condition"], source, record["instance"], [], None, context)

    def remaining(self, record, context):
        span = self.book.max_seconds(record["end_triggers"])
        if span is None:
            return INDEFINITE
        if record["applied_at"] is None and record["expires_at"] is None or context.clock_seconds is None:
            return span
        return self.book.expiry(record)[0] - context.clock_seconds

    def remove(self, request, creatures):
        action = request.action
        target = self.target(action, creatures)
        if not action.condition:
            raise ValueError("Missing condition")
        cid = condition_ref(action.condition)
        ledger = Ledger(self.book, creatures, request.context)
        matching = [r for r in ledger.records[target] if r["id"] == cid and r["parent"] is None
                    and (action.source is None or r["source"] == action.source)]
        if not matching:
            code = "included_by_other_condition" if any(r["id"] == cid for r in ledger.records[target]) else "not_present"
            ledger.notes.append({"code": code, "creature": target, "condition": cid})
        for record in matching:
            # Un état à valeur (frightened 2, mode `strongest`) baisse aussi de `level` : la valeur restante est gardée.
            if action.level is not None and self.book.mode(cid) in ("levels", "strongest"):
                ledger.lower(target, record, action.level, "removed")
            else:
                ledger.end(target, record["instance"], "removed")
        return ledger.result()

    def event(self, request, creatures):
        """Un événement signalé par la table met-il fin à des états ? (RM-8)"""
        action, context = request.action, request.context
        event = action.event
        if event is None:
            raise ValueError("Missing event")
        if event.creature is not None and event.creature not in creatures:
            raise ValueError("Unknown event creature")
        if event.type == "rest" and event.rest is None or event.type != "rest" and event.creature is None:
            raise ValueError("Incomplete event")
        ledger = Ledger(self.book, creatures, context)
        endings, saves = [], []
        for owner in creatures:
            for record in ledger.records[owner]:
                recipe = self.book.validated(record["id"]) if record["parent"] is None else None
                for trigger in unique(record["end_triggers"] + [self.book.trigger(t) for t in (recipe["end_triggers"] if recipe else [])]):
                    match = self.matches(trigger, event, owner, record, context, ledger)
                    if match == "save":
                        saves.append((owner, record, trigger))
                    elif match:
                        endings.append((owner, record, trigger, match))
        ended = {(owner, record["instance"]) for owner, record, _, match in endings if match != "blocked"}
        saves = [s for s in saves if (s[0], s[1]["instance"]) not in ended]
        outcomes = []
        if request.rolls and not saves:
            raise ValueError("Unexpected roll id")
        if saves:
            checked = self.saves(request, creatures, [(f"repeat_save:{owner}:{record['instance']}", owner, trigger["ability"], trigger["dc"])
                                                      for owner, record, trigger in saves])
            if checked["outcome"] != "effects":
                return checked
            outcomes = checked["effects"]
        for owner, record, trigger, match in endings:
            current = ledger.find(owner, record["instance"])
            if current is None:
                continue
            if match == "blocked":
                ledger.notes.append({"code": "blocked_speed_zero", "creature": owner, "condition": record["id"], "instance": record["instance"]})
            elif trigger["brick"] == "end.rest" and "levels" in trigger and current["level"] is not None:
                ledger.lower(owner, current, trigger["levels"], "rest")
            else:
                ledger.end(owner, record["instance"], match)
        for (owner, record, _), outcome in zip(saves, outcomes):
            ledger.effects.append(outcome)
            if outcome["success"] and ledger.find(owner, record["instance"]):
                ledger.end(owner, record["instance"], "repeat_save")
        return ledger.result()

    def matches(self, trigger, event, owner, record, context, ledger):
        name = trigger["brick"]
        if name in ("end.turn_start", "end.turn_end"):
            if event.type != name[4:] or event.creature != ledger.resolve(trigger["creature"], owner, record):
                return None
            same_turn = record["applied_round"] is not None and record["applied_round"] == context.round \
                and record["applied_turn"] == event.creature
            return None if trigger["next"] and same_turn else event.type
        if name == "end.repeat_save":
            return "save" if event.type == trigger["when"] and event.creature == owner else None
        if name == "end.concentration":
            return "concentration_ended" if event.type == "concentration_ended" \
                and event.creature == ledger.resolve(trigger["creature"], owner, record) else None
        if name == "end.rest":
            if event.type != "rest" or event.creature not in (None, owner):
                return None
            return "rest" if trigger["rest"] == "short" or event.rest == "long" else None
        if name == "end.event" and event.type == trigger["event"] and event.creature == owner:
            return "blocked" if trigger["requires_movement"] and ledger.speed_zero(owner) else event.type
        return None

    def describe(self, request, creatures):
        """Briques actives de chaque créature (états inclus compris) ; le non-encodé est signalé avec son texte."""
        target = self.target(request.action, creatures, required=False)
        effects, notes = [], []
        for cid in [target] if target else list(creatures):
            records = self.book.effective([self.book.record(c) for c in creatures[cid].conditions])
            for record in records:
                recipe = self.book.validated(record["id"])
                if recipe is None:
                    notes.append({"code": "condition_not_encoded", "creature": cid, "condition": record["id"],
                                  "status": self.book.status(record["id"]), "rules": [record["id"]]})
                    continue
                for brick in recipe["effects"]:
                    item = {**brick, "creature": cid, "condition": record["id"], "instance": record["instance"]}
                    if brick.get("per_level"):
                        item["level"] = record["level"] or 1
                    effects.append(item)
                if "gm_notes" in recipe:
                    notes.append({"code": "partially_encoded", "creature": cid, "condition": record["id"], "text": recipe["gm_notes"]})
        data = {"outcome": "effects", "effects": effects}
        if notes:
            data["notes"] = notes
        return data

    def expire(self, request, creatures):
        """États qui devraient avoir expiré à l'horloge du contexte (RM-23), retirés avec leurs états inclus."""
        context = request.context
        if context.clock_seconds is None:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": ["context.clock_seconds"], "rules": []}}
        target = self.target(request.action, creatures, required=False)
        ledger = Ledger(self.book, creatures, context)
        due, missing = [], []
        for cid in [target] if target else list(creatures):
            for record in ledger.records[cid]:
                at, known = self.book.expiry(record)
                if not known:
                    missing.append(f"context.creatures[{cid}].conditions[{record['instance']}].applied_at")
                elif at is not None and at <= context.clock_seconds:
                    due.append((cid, record["instance"]))
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": missing, "rules": []}}
        for cid, instance in due:
            ledger.end(cid, instance, "expired")
        data = ledger.result()
        data["clock_seconds"] = context.clock_seconds
        return data
