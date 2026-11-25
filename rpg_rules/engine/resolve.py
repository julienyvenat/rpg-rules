"""Résolution sans mémoire ni hasard (RM-2 à RM-5) : jet requis, effets à appliquer ou renvoi au MJ."""
from __future__ import annotations

import hashlib
from pathlib import Path

from rpg_rules.core.repository import NotFound, Repository, language

from types import SimpleNamespace

from .conditions import ConditionEngine, condition_ref
from .contract import CONTRACT_VERSION, Action, ResolveRequest, Roll, Roller
from .kernels import KERNELS
from .package import VOCABULARY, canonical, load_packages
from .timekeeping import Clock

CONDITION_ACTIONS = {"apply_condition": "apply", "remove_condition": "remove", "condition_event": "event",
                     "describe_conditions": "describe", "expire_conditions": "expire"}
TIME_ACTIONS = {"convert_duration": "convert", "estimate_duration": "estimate"}


class Engine:
    def __init__(self, repo: Repository, data_dir: Path):
        self.repo = repo
        self.packages = load_packages(data_dir)

    def package(self, edition, version=None):
        self.repo.edition(edition)
        versions = self.packages.get(edition, {})
        if version is not None:
            package = versions.get(version)
        else:
            package = versions[max(versions, key=lambda v: tuple(map(int, v.split("."))))] if versions else None
        if package is None:
            raise NotFound("No resolution package for this edition")
        return package

    def catalog(self, edition, lang="en", version=None):
        lang = language(lang) or "en"
        package = self.package(edition, version)
        data = {**package, "contract_version": CONTRACT_VERSION,
                "labels": {key: texts[lang] for key, texts in package["labels"].items()},
                "vocabulary": {"version": VOCABULARY["vocabulary_version"],
                               "bricks": {key: {"type": b["type"], "params": b["params"], "description": b[lang],
                                                "executable": key in package["bricks"]["executable"]}
                                          for key, b in VOCABULARY["bricks"].items()},
                               "stacking_modes": {key: texts[lang] for key, texts in VOCABULARY["stacking_modes"].items()},
                               "rule_statuses": {key: texts[lang] for key, texts in VOCABULARY["rule_statuses"].items()},
                               "facts": {key: {"default": f["default"], "computed": f.get("computed", False), "description": f[lang]}
                                         for key, f in VOCABULARY["facts"].items()}}}
        if "conditions" in data:
            data["conditions"] = {key: {**recipe, **({"gm_notes": recipe["gm_notes"][lang]} if "gm_notes" in recipe else {})}
                                  for key, recipe in data["conditions"].items()}
        data["rules"] = {key: self.rule(edition, package, f"rule:{key}", lang) for key in package["rules"]}
        return self.repo.bundle(data, edition, lang)

    def rule(self, edition, package, ref, lang):
        """Texte d'une règle citée, dans la langue demandée, avec sa provenance."""
        if ref.startswith("rule:"):
            rule = package["rules"][ref[5:]]
            if "section" in rule:
                section = self.repo.get_section(edition, rule["section"], lang)["data"]
                return {"ref": ref, "section": rule["section"], "title": section["title"], "page": section["page"], "text_md": section["body_md"]}
            return {"ref": ref, "title": package["labels"].get(ref[5:], {}).get(lang), "source": rule["source"],
                    "attribution": rule["attribution"], "note": rule["note"][lang], "text_md": rule["text"][lang]}
        typ, _, slug = ref.partition("/")
        try:
            entity = self.repo.get_entity(edition, typ, slug, lang)["data"]
        except NotFound:
            return {"ref": ref, "title": None, "text_md": None}
        return {"ref": ref, "title": entity["name"], "page": entity["page"], "text_md": entity["text_md"]}

    def referral(self, reason, rules=(), **extra):
        return {"outcome": "gm_referral", "referral": {"reason": reason, **extra, "rules": list(rules)}}

    def spell(self, edition, ref):
        try:
            return self.repo.get_entity(edition, "spell", ref.partition("/")[2], "en")["data"]["data"]
        except NotFound:
            raise ValueError("Unknown spell") from None

    def repeat_saves(self, package, request, creatures, saves):
        """Sauvegardes répétées (RM-8) résolues par le noyau du système, sous l'identifiant `repeat_save:<créature>:<instance>`."""
        kernel = KERNELS[package["kernel"]["id"]](package)
        supplied = {roll.id: roll.dice for roll in request.rolls}
        if set(supplied) - {roll_id for roll_id, *_ in saves}:
            raise ValueError("Unexpected roll id")
        unencoded = sorted({condition_ref(c.id) for _, owner, *_ in saves for c in creatures[owner].conditions}
                           - set(package["encoded_conditions"]))
        if unencoded:
            statuses = {c: package.get("conditions", {}).get(c, {}).get("status", "text_only") for c in unencoded}
            return self.referral("condition_not_encoded", unencoded, conditions=unencoded, statuses=statuses)
        pending, effects = [], []
        for roll_id, owner, ability, dc in saves:
            action = Action(kind="saving_throw", ability=ability, dc=dc, rollers=[Roller(creature=owner)], facts=request.action.facts)
            rolls = [Roll(id=f"saving_throw:{owner}", dice=supplied[roll_id])] if roll_id in supplied else []
            result = kernel.resolve(SimpleNamespace(action=action, rolls=rolls), creatures)
            if result["outcome"] == "gm_referral":
                return result
            for item in result.get("rolls", []) + result.get("effects", []):
                item["roll_id" if "roll_id" in item else "id"] = roll_id
            pending.extend(result.get("rolls", []))
            effects.extend(result.get("effects", []))
        return {"outcome": "roll_required", "rolls": pending} if pending else {"outcome": "effects", "effects": effects}

    def resolve(self, edition, payload, lang="en"):
        lang = language(lang) or "en"
        request = ResolveRequest.model_validate(payload)
        normalized = request.model_dump(mode="json")
        package = self.package(edition, request.catalog_version)
        creatures = {creature.id: creature for creature in request.context.creatures}
        action = request.action
        involved = [r.creature for r in action.rollers] + ([action.target] if action.target else [])
        unencoded = sorted({condition_ref(c.id) for cid in involved if cid in creatures for c in creatures[cid].conditions}
                           - set(package["encoded_conditions"]))
        if action.kind not in package["actions"]:
            result = self.referral("unsupported_action", kind=action.kind)
        elif request.context.house_rules:
            result = self.referral("house_rules_not_supported")
        elif action.kind in CONDITION_ACTIONS:
            engine = ConditionEngine(package, lambda req, crs, saves: self.repeat_saves(package, req, crs, saves))
            result = getattr(engine, CONDITION_ACTIONS[action.kind])(request, creatures)
        elif action.kind in TIME_ACTIONS:
            result = getattr(Clock(package, lambda ref: self.spell(edition, ref)), TIME_ACTIONS[action.kind])(request)
        elif unencoded:
            statuses = {c: package.get("conditions", {}).get(c, {}).get("status", "text_only") for c in unencoded}
            result = self.referral("condition_not_encoded", unencoded, conditions=unencoded, statuses=statuses)
        else:
            result = KERNELS[package["kernel"]["id"]](package).resolve(request, creatures)
        if result["outcome"] == "gm_referral":
            result["referral"]["rules"] = [self.rule(edition, package, ref, lang) for ref in result["referral"]["rules"]]
        for note in result.get("notes", []):
            if "rules" in note:
                note["rules"] = [self.rule(edition, package, ref, lang) for ref in note["rules"]]
            if isinstance(note.get("text"), dict):
                note["text"] = note["text"][lang]
        envelope = {"contract_version": CONTRACT_VERSION, "edition": edition, "system": package["system_id"],
                    "catalog": {"version": package["version"], "sha256": package["sha256"]},
                    "request_digest": hashlib.sha256(canonical({"edition": edition, "lang": lang, "request": normalized})).hexdigest(),
                    "action": {"kind": action.kind, "label": action.label}, **result}
        return self.repo.bundle(envelope, edition, lang)
