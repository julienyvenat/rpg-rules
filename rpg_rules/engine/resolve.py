"""Résolution sans mémoire ni hasard (RM-2 à RM-5) : jet requis, effets à appliquer ou renvoi au MJ."""
from __future__ import annotations

import hashlib
from pathlib import Path

from rpg_rules.core.repository import NotFound, Repository, language

from .contract import CONTRACT_VERSION, ResolveRequest
from .kernels import KERNELS
from .package import VOCABULARY, canonical, load_packages


def condition_ref(identifier):
    return identifier if identifier.startswith("condition/") else "condition/" + identifier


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
                               "stacking_modes": {key: texts[lang] for key, texts in VOCABULARY["stacking_modes"].items()}}}
        data["rules"] = {key: self.rule(edition, package, f"rule:{key}", lang) for key in package["rules"]}
        if "languages" in data:
            data["languages"] = {key: texts[lang] for key, texts in package["languages"].items()}
        if "monsters" in data:
            # Profils et recettes par monstre : GET …/resolution/monsters/{slug} (outil MCP get_monster_rules).
            data["monsters"] = {"count": len(package["monsters"]), "ids": sorted(package["monsters"])}
            statuses = {}
            for recipe in package["recipes"].values():
                statuses[recipe["status"]] = statuses.get(recipe["status"], 0) + 1
            data["recipes"] = {"count": len(package["recipes"]), "by_status": dict(sorted(statuses.items()))}
        return self.repo.bundle(data, edition, lang)

    def monster(self, edition, monster, lang="en", version=None):
        """Profil de règles d'un monstre (RM-17 à RM-20) : défenses, langues, usages limités et recettes."""
        lang = language(lang) or "en"
        package = self.package(edition, version)
        monster_id = monster if monster.startswith("monster/") else "monster/" + monster
        profile = package.get("monsters", {}).get(monster_id)
        if profile is None:
            raise NotFound("No rules profile for this monster")
        languages = package["languages"]
        spoken = profile["languages"]
        data = {"id": monster_id, "catalog": {"version": package["version"], "sha256": package["sha256"]},
                **profile, "name": profile["name"][lang],
                "languages": {**spoken, "text": spoken["text"][lang],
                              "labels": {key: languages[key][lang] for key in [*spoken["speaks"], *spoken["understands"]]}},
                "recipes": [{"id": rid, **{k: v for k, v in package["recipes"][rid].items() if k != "text_ref"},
                             "name": package["recipes"][rid]["name"][lang]} for rid in profile["recipes"]],
                "rules": [self.rule(edition, package, f"rule:{key}", lang) for key in ("limited_usage",) if key in package["rules"]]}
        return self.repo.bundle(data, edition, lang)

    def rule(self, edition, package, ref, lang):
        """Texte d'une règle citée, dans la langue demandée, avec sa provenance."""
        if ref.startswith("recipe:"):
            recipe = package["recipes"][ref[7:]]
            where = recipe["text_ref"]
            text_lang = lang if where["index"][lang] is not None else "en"
            entity = self.repo.get_entity(edition, *where["entity"].split("/", 1), text_lang)["data"]
            entry = entity["localized"][where["section"]][where["index"][text_lang]]
            return {"ref": ref, "title": f"{entity['name']} — {entry['name']}", "page": entity["page"], "text_md": entry["text_md"]}
        if ref.startswith("rule:"):
            rule = package["rules"][ref[5:]]
            if "entity" in rule:
                return {**self.rule(edition, package, rule["entity"], lang), "ref": ref}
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

    def resolve(self, edition, payload, lang="en"):
        lang = language(lang) or "en"
        request = ResolveRequest.model_validate(payload)
        normalized = request.model_dump(mode="json")
        package = self.package(edition, request.catalog_version)
        creatures = {creature.id: creature for creature in request.context.creatures}
        action = request.action

        def gate(involved):
            unencoded = sorted({condition_ref(c.id) for cid in involved if cid in creatures for c in creatures[cid].conditions}
                               - set(package["encoded_conditions"]))
            return self.referral("condition_not_encoded", unencoded, conditions=unencoded) if unencoded else None

        if action.kind not in package["actions"]:
            result = self.referral("unsupported_action", kind=action.kind)
        elif request.context.house_rules:
            result = self.referral("house_rules_not_supported")
        else:
            result = KERNELS[package["kernel"]["id"]](package).resolve(request, creatures, gate)
        if result["outcome"] == "gm_referral":
            result["referral"]["rules"] = [self.rule(edition, package, ref, lang) for ref in result["referral"]["rules"]]
        envelope = {"contract_version": CONTRACT_VERSION, "edition": edition, "system": package["system_id"],
                    "catalog": {"version": package["version"], "sha256": package["sha256"]},
                    "request_digest": hashlib.sha256(canonical({"edition": edition, "lang": lang, "request": normalized})).hexdigest(),
                    "action": {"kind": action.kind, "label": action.label}, **result}
        return self.repo.bundle(envelope, edition, lang)
