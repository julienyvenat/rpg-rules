"""Chaîne de traduction « l'IA propose, un gardien valide » (lot 7, RM-27 à RM-30).

- Lecture publique : statut des règles, texte et briques utiles à l'agent, file et historique.
- `request` : la préparation d'un univers ou d'un scénario met dans la file les règles utilisées et non validées
  (RM-30). La résolution n'appelle jamais ce service : aucune traduction n'est demandée en pleine partie.
- `propose` : un traducteur (l'agent de rpg-gm-agents) ou un gardien propose une recette ; elle est contrôlée,
  enregistrée `proposed` et **ne s'exécute pas**.
- `decide` : seul un gardien valide (éventuellement en corrigeant), refuse ou retire. Une validation crée une
  nouvelle révision de la surcouche ; la recette s'exécute dès la résolution suivante.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rpg_rules.core.identity import Forbidden, Principal
from rpg_rules.core.repository import NotFound, language
from rpg_rules.engine import overlay
from rpg_rules.engine.overlay import DESCRIPTIVE, PROVENANCE, check_recipe, check_references, current, place, section, status
from rpg_rules.engine.package import VOCABULARY

STATUSES = ("proposed", "validated", "rejected", "superseded", "revoked")
# Types de briques qu'une recette peut contenir, par type de règle (les autres types ne sont pas proposés à l'agent).
BRICK_TYPES = {"condition": {"effect", "end_trigger"}, "activity": set(), "monster": {"damage", "healing", "usage"},
               "spell": {"effect", "end_trigger", "damage", "healing", "usage", "zone", "time", "spell", "resource", "item"}}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class TranslationRequest(Strict):
    targets: list[str] = Field(min_length=1, max_length=500)
    origin: str | None = Field(None, max_length=200)


class Proposal(Strict):
    target: str = Field(min_length=1, max_length=200)
    recipe: dict
    rationale: str = Field(min_length=1, max_length=4000)
    agent: str | None = Field(None, max_length=120)
    model: str | None = Field(None, max_length=120)
    base_version: str | None = Field(None, max_length=40)


class Decision(Strict):
    decision: Literal["validate", "reject", "revoke"]
    note: str | None = Field(None, max_length=4000)
    recipe: dict | None = None


def kind_of(target):
    """Type d'une règle traduisible. Un paramètre (`parameter/…`) n'a pas de texte à traduire : il se règle par règle
    maison seulement, jamais par la file du gardien."""
    kind = overlay.kind_of(target)
    if kind not in BRICK_TYPES:
        raise ValueError("This kind of rule is not translated")
    return kind


def parse(model, payload):
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise ValueError("Invalid request") from exc


class TranslationService:
    def __init__(self, engine, store):
        self.engine, self.store, self.repo = engine, store, engine.repo

    def bundle(self, data, edition, lang, **extra):
        return self.repo.bundle(data, edition, language(lang) or "en", **extra)

    # --- lecture ---
    def exists(self, edition, package, target):
        if current(package, target) is not None:
            return True
        kind = kind_of(target)
        if kind in ("condition", "spell"):
            try:
                self.repo.get_entity(edition, kind, target.split("/", 1)[1], "en")
                return True
            except NotFound:
                return False
        return False

    def refs(self, package, target):
        entry = current(package, target) or {}
        if entry.get("rules"):
            return list(entry["rules"])
        parts = target.split("/")
        if parts[0] == "monster" and len(parts) == 3 and entry:
            return ["recipe:" + target]
        return ["/".join(parts[:2])] if parts[0] != "activity" else []

    def describe(self, edition, package, target, pending, requested):
        known = self.exists(edition, package, target)
        return {"target": target, "kind": kind_of(target), "exists": known, "status": status(package, target) if known else None,
                "translatable": known and section(package, target) is not None,
                "pending_proposals": pending.get(target, 0), "requested": target in requested}

    def statuses(self, edition, targets, lang="en"):
        package = self.engine.package(edition)
        for target in targets:
            kind_of(target)
        pending = self.store.pending_targets(edition)
        requested = {r["target"] for r in self.store.requests(edition, limit=10**6)[0]}
        data = [self.describe(edition, package, t, pending, requested) for t in targets]
        return self.bundle({"catalog": {"version": package["version"], "sha256": package["sha256"]}, "rules": data}, edition, lang)

    def rule(self, edition, target, lang="en"):
        """Tout ce que l'agent doit lire pour traduire une règle : textes FR/EN, recette actuelle, briques exécutables,
        exemples de recettes validées du même type. Ces données sont publiques (règles CC-BY)."""
        lang = language(lang) or "en"
        package = self.engine.package(edition)
        kind = kind_of(target)
        if not self.exists(edition, package, target):
            raise NotFound("Unknown rule")
        place_ = section(package, target)
        entry = current(package, target)
        texts = {code: [self.engine.rule(edition, package, ref, code) for ref in self.refs(package, target)] for code in ("en", "fr")}
        examples = []
        if place_ is not None:
            container = place_[0]
            prefix = "condition/" if kind == "condition" else "" if kind == "activity" else kind + "/"
            for key in sorted(container):
                item = container[key]
                if item.get("status") == "validated" and key.startswith(prefix) and len(examples) < 3 and key != place_[1]:
                    examples.append({"target": key if kind != "activity" else "activity/" + key, "recipe": self.body(item)})
        bricks = {key: {"type": spec["type"], "params": spec["params"], "description": spec[lang]}
                  for key, spec in VOCABULARY["bricks"].items()
                  if key in package["bricks"]["executable"] and spec["type"] in BRICK_TYPES.get(kind, set())}
        data = {"target": target, "kind": kind, "status": status(package, target), "translatable": place_ is not None,
                "catalog": {"version": package["version"], "sha256": package["sha256"]},
                "current_recipe": self.body(entry) if entry else None, "unparsed": (entry or {}).get("unparsed"),
                "texts": texts, "bricks": bricks,
                "facts": {key: f[lang] for key, f in VOCABULARY["facts"].items()},
                "stacking_modes": {key: texts_[lang] for key, texts_ in VOCABULARY["stacking_modes"].items()},
                "examples": examples, "history": self.store.history(edition, target)}
        return self.bundle(data, edition, lang)

    @staticmethod
    def body(entry):
        return {k: v for k, v in entry.items() if k not in PROVENANCE + DESCRIPTIVE}

    def queue(self, edition, status_="proposed", target=None, lang="en", limit=50, offset=0):
        self.repo.edition(edition)
        if status_ not in STATUSES + ("requested",):
            raise ValueError("Unknown status")
        if status_ == "requested":
            items, total = self.store.requests(edition, limit=limit, offset=offset)
        else:
            items, total = self.store.list(edition, status=status_, target=target, limit=limit, offset=offset)
        return self.bundle(items, edition, lang, total=total, limit=limit, offset=offset)

    def get(self, edition, translation_id, lang="en"):
        item = self.store.get(translation_id)
        if item is None or item["edition"] != edition:
            raise NotFound("Unknown translation")
        package = self.engine.package(edition)
        entry = current(package, item["target"])
        data = {**item, "history": self.store.history(edition, item["target"]),
                "current": {"status": status(package, item["target"]), "recipe": self.body(entry) if entry else None,
                            "catalog_version": package["version"]}}
        return self.bundle(data, edition, lang)

    # --- écriture ---
    def checked(self, edition, package, target, recipe):
        if not self.exists(edition, package, target):
            raise NotFound("Unknown rule")
        body = check_recipe(package, target, recipe)
        candidate = dict(package)
        place(candidate, target, body, {"status": "validated", "author": "check", "validator": None, "history": []})
        check_references(candidate, [target])
        return body

    def check(self, edition, target, recipe, lang="en"):
        """Contrôle à blanc d'une recette (agent, rpg-codex pour les règles maison) : rien n'est enregistré."""
        package = self.engine.package(edition)
        overlay.kind_of(target)  # règles maison comprises : un paramètre réglable se contrôle aussi à blanc
        if section(package, target) is None:
            raise ValueError("This package cannot execute this kind of rule")
        body = check_recipe(package, target, recipe)
        candidate = dict(package)
        place(candidate, target, body, {"status": "validated", "author": "check", "validator": None, "history": []})
        check_references(candidate, [target])
        return self.bundle({"target": target, "valid": True, "recipe": body, "base_exists": current(package, target) is not None,
                            "catalog": {"version": package["version"], "sha256": package["sha256"]}}, edition, lang)

    def request(self, edition, payload, principal: Principal, lang="en"):
        principal.require_write()
        if not (principal.guardian or principal.token_use == "service"):
            raise Forbidden("Not allowed to fill the translation queue")
        body = parse(TranslationRequest, payload)
        package = self.engine.package(edition)
        targets = sorted(set(body.targets))
        for target in targets:
            kind_of(target)
        pending = self.store.pending_targets(edition)
        groups = {"validated": [], "pending": [], "unknown": [], "untranslatable": []}
        wanted = []
        for target in targets:
            if not self.exists(edition, package, target):
                groups["unknown"].append(target)
            elif status(package, target) == "validated":
                groups["validated"].append(target)
            elif pending.get(target):
                groups["pending"].append(target)
            elif section(package, target) is None:
                groups["untranslatable"].append(target)
            else:
                wanted.append(target)
        added = self.store.request(edition, wanted, principal.sub, body.origin)
        return self.bundle({"queued": added, "already_requested": sorted(set(wanted) - set(added)), **groups}, edition, lang)

    def propose(self, edition, payload, principal: Principal, lang="en"):
        principal.require_write()
        if not (principal.translator or principal.guardian):
            raise Forbidden("Not a translator")
        body = parse(Proposal, payload)
        package = self.engine.package(edition)
        recipe = self.checked(edition, package, body.target, body.recipe)
        item = self.store.propose(edition, body.target, recipe, rationale=body.rationale, author=principal.sub,
                                  agent=body.agent, model=body.model, base_version=body.base_version or package["version"])
        return self.bundle(item, edition, lang)

    def decide(self, edition, translation_id, payload, principal: Principal, lang="en"):
        principal.require_write()
        if not principal.guardian:
            raise Forbidden("Not a rules guardian")
        body = parse(Decision, payload)
        item = self.store.get(translation_id)
        if item is None or item["edition"] != edition:
            raise NotFound("Unknown translation")
        recipe = None
        if body.decision == "validate":
            package = self.engine.package(edition)
            recipe = self.checked(edition, package, item["target"], body.recipe if body.recipe is not None else item["recipe"])
        elif body.recipe is not None:
            raise ValueError("A recipe is only accepted with a validation")
        expected = "validated" if body.decision == "revoke" else "proposed"
        decided = self.store.decide(translation_id, body.decision, principal.sub, note=body.note, recipe=recipe, expected_status=expected)
        package = self.engine.package(edition)
        return self.bundle({**decided, "catalog": {"version": package["version"], "sha256": package["sha256"]}}, edition, lang)
