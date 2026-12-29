"""Résolution sans mémoire ni hasard (RM-2 à RM-5) : jet requis, effets à appliquer ou renvoi au MJ."""
from __future__ import annotations

import hashlib
from pathlib import Path

from rpg_rules.core.repository import NotFound, Repository, language

from types import SimpleNamespace

from .conditions import ConditionEngine, condition_ref
from .inventory import Inventory
from .events import combat_events
from .contract import CONTRACT_VERSION, Action, InvalidRoll, ResolveRequest, Roll, Roller
from .distances import Distances
from .heights import Heights
from .kernels import KERNELS
from .random_tables import RandomTables
from .overlay import parameters, with_house_rules, with_translations
from .package import VOCABULARY, canonical, load_packages
from .timekeeping import Clock
from .trade import Trade

CONDITION_ACTIONS = {"apply_condition": "apply", "remove_condition": "remove", "condition_event": "event",
                     "describe_conditions": "describe", "expire_conditions": "expire"}
TIME_ACTIONS = {"convert_duration": "convert", "estimate_duration": "estimate"}
TRADE_ACTIONS = {"trade_offer": "offer", "haggle": "haggle", "trade_payment": "payment", "merchant_stock": "stock"}


class Engine:
    def __init__(self, repo: Repository, data_dir: Path, translations=None):
        self.repo = repo
        self.packages = load_packages(data_dir)
        self.translations = translations  # file de traduction (lot 7) ; None : paquets scellés seuls
        self.effective = {}
        self.trade_items = {}
        self.monster_xps: dict[tuple[str, str], int | None] = {}
        from rpg_rules.modules import Modules  # import différé : le registre des modules lit les paquets du moteur
        self.modules = Modules(self, data_dir)  # modules de système (CDC Systèmes de règles multiples, SR-1)

    def package(self, edition, version=None):
        """Paquet scellé, ou paquet effectif avec les traductions validées par le gardien (lot 7).

        Sans version : dernier paquet + dernière révision de traductions (`1.1.0+tr.3`). `1.1.0` épingle le paquet
        scellé seul ; `1.1.0+tr.3` rejoue la surcouche telle qu'elle était à la révision 3 (RM-4)."""
        self.repo.edition(edition)
        versions = self.packages.get(edition, {})
        base, plus, tag = (version or "").partition("+tr.")
        if version is not None:
            package = versions.get(base)
        else:
            package = versions[max(versions, key=lambda v: tuple(map(int, v.split("."))))] if versions else None
        if package is None:
            raise NotFound("No resolution package for this edition")
        if version is not None and not plus:
            return package
        latest = self.translations.revision(edition) if self.translations is not None else 0
        revision = int(tag) if plus else latest
        if plus and not 1 <= revision <= latest:
            raise NotFound("Unknown translation revision")
        if not revision:
            return package
        key = (edition, package["version"], package["sha256"], revision)
        if key not in self.effective:
            if len(self.effective) >= 32:
                self.effective.clear()
            self.effective[key] = with_translations(package, self.translations.layer(edition, revision), revision)
        return self.effective[key]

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
        data["house_rule_parameters"] = parameters(package)
        if "languages" in data:
            data["languages"] = {key: texts[lang] for key, texts in package["languages"].items()}
        if "monsters" in data:
            # Profils et recettes par monstre : GET …/resolution/monsters/{slug} (outil MCP get_monster_rules).
            data["monsters"] = {"count": len(package["monsters"]), "ids": sorted(package["monsters"])}
            statuses = {}
            for recipe in package["recipes"].values():
                statuses[recipe["status"]] = statuses.get(recipe["status"], 0) + 1
            data["recipes"] = {"count": len(package["recipes"]), "by_status": dict(sorted(statuses.items()))}
        if "random_tables" in data:
            # Lignes des tables : route d'une table aléatoire de base (outil MCP get_random_table).
            data["random_tables"] = {**{key: value for key, value in package["random_tables"].items() if key != "tables"},
                                     "ids": sorted(package["random_tables"]["tables"])}
        return self.repo.bundle(data, edition, lang)

    def conditions(self, edition, lang="en", version=None):
        """États du système, prêts pour une table ou une routine (ET-0) : nom et texte dans la langue demandée, statut,
        briques d'effet et de fin avec leur description, cumul et états inclus. Rien n'est propre à un système."""
        lang = language(lang) or "en"
        package = self.package(edition, version)
        bricks = VOCABULARY["bricks"]

        def described(items):
            return [{**item, "description": bricks[item["brick"]][lang]} for item in items]

        items = []
        for cid, recipe in sorted(package.get("conditions", {}).items()):
            text = self.rule(edition, package, cid, lang)
            item = {"id": cid, "name": text["title"] or cid.partition("/")[2], "page": text.get("page"), "text_md": text["text_md"],
                    "status": recipe["status"], "executable": cid in package["encoded_conditions"],
                    "stacking": {**recipe["stacking"], "description": VOCABULARY["stacking_modes"][recipe["stacking"]["mode"]][lang]},
                    "includes": recipe["includes"], "effects": described(recipe["effects"]),
                    "end_triggers": described(recipe["end_triggers"])}
            if "at_max" in recipe["stacking"]:
                item["stacking"]["at_max"] = described(recipe["stacking"]["at_max"])
            if "gm_notes" in recipe:
                item["gm_notes"] = recipe["gm_notes"][lang]
            items.append(item)
        # Caractéristiques des sauvegardes, pour qu'une table propose « sauvegarde de … » sans les connaître.
        abilities = [{"id": key, "name": package["labels"].get(key, {}).get(lang, key)} for key in package["abilities"]]
        data = {"catalog": {"version": package["version"], "sha256": package["sha256"]}, "system": package["system_id"],
                "abilities": abilities, "conditions": items}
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
            if "section" not in where:
                return {**self.rule(edition, package, where["entity"], lang), "ref": ref}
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

    def item(self, edition, ref):
        """Objet du catalogue (équipement ou objet magique) pour le commerce ; None s'il n'existe pas."""
        typ, _, slug = ref.partition("/")
        try:
            return self.repo.get_entity(edition, typ, slug, "en")["data"]
        except NotFound:
            return None

    def items(self, edition, typ):
        """Tous les objets d'un type, pour générer le stock d'un marchand (gardés en mémoire : données en lecture seule)."""
        key = (edition, typ)
        if key not in self.trade_items:
            found, total = [], None
            while total is None or len(found) < total:
                page = self.repo.query_entities(edition, typ, lang="en", limit=200, offset=len(found))
                found, total = found + page["items"], page["total"]
                if not page["items"]:
                    break
            self.trade_items[key] = found
        return self.trade_items[key]

    def monster_xp(self, edition, ref):
        """XP du bloc de stats d'un monstre de l'édition (filtre des rencontres par niveau) ; None s'il n'existe pas.
        Gardée en mémoire pour les monstres connus : données en lecture seule."""
        if (edition, ref) not in self.monster_xps:
            found = self.item(edition, ref)
            if found is None:
                return None
            self.monster_xps[edition, ref] = found["data"].get("xp")
        return self.monster_xps[edition, ref]

    def random_tables(self, edition, lang="en", version=None, category=None):
        """Tables aléatoires de base du paquet (TA-1), en lecture seule : sans leurs lignes."""
        lang = language(lang) or "en"
        package = self.package(edition, version)
        spec = package.get("random_tables")
        if spec is None:
            raise NotFound("No tables in this resolution package")
        reader = RandomTables(package, self.referral, None)
        items = [{key: value for key, value in reader.describe(table, lang).items() if key != "rows"}
                 | {"rows": len(table["rows"])}
                 for table in spec["tables"].values() if category in (None, table["category"])]
        data = {"catalog": {"version": package["version"], "sha256": package["sha256"]}, "categories": spec["categories"],
                "difficulties": spec["difficulties"], "tables": sorted(items, key=lambda t: t["id"])}
        return self.repo.bundle(data, edition, lang)

    def random_table(self, edition, table, lang="en", version=None):
        """Une table aléatoire de base avec ses lignes et la règle d'où elle vient."""
        lang = language(lang) or "en"
        package = self.package(edition, version)
        spec = package.get("random_tables") or {"tables": {}}
        ref = table if table.startswith("random_table/") else "random_table/" + table
        if ref not in spec["tables"]:
            raise NotFound("Unknown table")
        found = spec["tables"][ref]
        data = {"catalog": {"version": package["version"], "sha256": package["sha256"]},
                **RandomTables(package, self.referral, None).describe(found, lang),
                "rule": self.rule(edition, package, f"rule:{found['rule']}", lang)}
        return self.repo.bundle(data, edition, lang)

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
            # Le choix du MJ sur l'action (JU-11) vaut aussi pour ces sauvegardes.
            action = Action(kind="saving_throw", ability=ability, dc=dc, rollers=[Roller(creature=owner)], facts=request.action.facts,
                            roll_mode=request.action.roll_mode)
            rolls = [Roll(id=f"saving_throw:{owner}", dice=supplied[roll_id])] if roll_id in supplied else []
            try:
                result = kernel.resolve(SimpleNamespace(action=action, rolls=rolls), creatures)
            except InvalidRoll as exc:
                raise InvalidRoll(roll_id, exc.suffix, exc.code) from None
            if result["outcome"] == "gm_referral":
                return result
            for item in result.get("rolls", []) + result.get("effects", []):
                item["roll_id" if "roll_id" in item else "id"] = roll_id
            pending.extend(result.get("rolls", []))
            effects.extend(result.get("effects", []))
        return {"outcome": "roll_required", "rolls": pending} if pending else {"outcome": "effects", "effects": effects}

    def resolve(self, edition, payload, lang="en"):
        request = ResolveRequest.model_validate(payload)
        try:
            return self.run(edition, request, language(lang) or "en")
        except InvalidRoll as exc:
            raise exc.locate(request.rolls) from None

    def run(self, edition, request, lang):
        normalized = request.model_dump(mode="json")
        record = self.repo.edition(edition)
        if record.text_only:
            # Univers sur un système absent de la plateforme : aucune règle à appliquer, le MJ tranche toujours.
            envelope = {"contract_version": CONTRACT_VERSION, "edition": edition, "system": record.system_id, "catalog": None,
                        "request_digest": hashlib.sha256(canonical({"edition": edition, "lang": lang, "request": normalized})).hexdigest(),
                        "action": {"kind": request.action.kind, "label": request.action.label},
                        **self.referral("rules_absent", kind=request.action.kind)}
            return self.repo.bundle(envelope, edition, lang)
        package = self.package(edition, request.catalog_version)
        catalog = {"version": package["version"], "sha256": package["sha256"]}
        package, house_rules, house_notes = with_house_rules(package, request.context.house_rules)
        if house_rules:
            catalog["house_rules"] = house_rules
        creatures = {creature.id: creature for creature in request.context.creatures}
        action = request.action

        def gate(involved):
            """Renvoi au MJ si une créature concernée porte un état non traduit (contrôlé par le noyau, une fois les cibles connues)."""
            unencoded = sorted({condition_ref(c.id) for cid in involved if cid in creatures for c in creatures[cid].conditions}
                               - set(package["encoded_conditions"]))
            if not unencoded:
                return None
            statuses = {c: package.get("conditions", {}).get(c, {}).get("status", "text_only") for c in unencoded}
            return self.referral("condition_not_encoded", unencoded, conditions=unencoded, statuses=statuses)

        if action.kind not in package["actions"]:
            result = self.referral("unsupported_action", kind=action.kind)
        elif action.kind in CONDITION_ACTIONS:
            engine = ConditionEngine(package, lambda req, crs, saves: self.repeat_saves(package, req, crs, saves))
            if action.kind == "apply_condition":
                # Immunités aux états du stat block comprises (RM-18), comme pour un sort.
                kernel = KERNELS[package["kernel"]["id"]](package)
                creatures = {cid: c.model_copy(update={"condition_immunities": kernel.view(c).condition_immunities})
                             for cid, c in creatures.items()}
            result = getattr(engine, CONDITION_ACTIONS[action.kind])(request, creatures)
        elif action.kind in TIME_ACTIONS:
            result = getattr(Clock(package, lambda ref: self.spell(edition, ref)), TIME_ACTIONS[action.kind])(request)
        elif action.kind == "encumbrance":
            result = Inventory(package, self.referral).encumbrance(request, creatures)
        elif action.kind == "identify_item":
            result = Inventory(package, self.referral).identify(request, creatures, gate)
        elif action.kind == "measure_path":
            result = Distances(package).measure(request, creatures)
        elif action.kind == "check_range":
            weapon = None
            if action.item is not None:
                weapon = (self.item(edition, action.item) or {}).get("data")
                if weapon is None:
                    raise ValueError("Unknown item")
            spell = self.spell(edition, action.spell)["range"] if action.spell is not None else None
            result = Distances(package).check_range(request, creatures, weapon, spell)
        elif action.kind == "jump":
            result = Heights(package).jump(request, creatures)
        elif action.kind == "fall":
            result = Heights(package).fall(request, creatures, gate)
        elif action.kind == "roll_table":
            result = RandomTables(package, self.referral, lambda ref: self.monster_xp(edition, ref)).roll(request, lang)
        elif action.kind in TRADE_ACTIONS:
            trade = Trade(package, self.referral, lambda ref: self.item(edition, ref), lambda typ: self.items(edition, typ))
            result = (trade.haggle(request, creatures, gate) if action.kind == "haggle"
                      else getattr(trade, TRADE_ACTIONS[action.kind])(request))
        else:
            result = KERNELS[package["kernel"]["id"]](package).resolve(request, creatures, gate)
        if package.get("heights") and action.kind != "fall" and result["outcome"] == "effects":
            # Une créature en vol qui devient neutralisée, à terre ou immobile tombe (HA-10), quel que soit l'état posé
            # (action d'état, sort, état inclus) ; la chute elle-même se résout par l'action `fall`.
            for target in sorted(result.get("conditions", {})):
                Heights(package).falls(result, creatures, target)
        if result["outcome"] == "effects":
            # Événements de combat (EV-5) : seulement une fois la résolution terminée, jamais avant les dés (EV-6).
            events = combat_events(package, action, result["effects"])
            if events is not None:
                result["events"] = events
        if house_notes:
            result["notes"] = result.get("notes", []) + house_notes
        if result["outcome"] == "gm_referral":
            result["referral"]["rules"] = [self.rule(edition, package, ref, lang) for ref in result["referral"]["rules"]]
        for note in result.get("notes", []):
            if "rules" in note:
                note["rules"] = [self.rule(edition, package, ref, lang) for ref in note["rules"]]
            if isinstance(note.get("text"), dict):
                note["text"] = note["text"][lang]
        envelope = {"contract_version": CONTRACT_VERSION, "edition": edition, "system": package["system_id"],
                    "catalog": catalog,
                    "request_digest": hashlib.sha256(canonical({"edition": edition, "lang": lang, "request": normalized})).hexdigest(),
                    "action": {"kind": action.kind, "label": action.label}, **result}
        return self.repo.bundle(envelope, edition, lang)
