"""Modules de système (CDC Systèmes de règles multiples, SR-1) : ce qu'un système de jeu fournit, facette par facette.

Un module par édition, décrit par `data/<système>/<édition>/module.json`. Chaque facette de SR-1 y est déclarée : soit
absente (`null`, ex. texte seul), soit fournie par des chemins du paquet de résolution (`package`), des données propres
au module (`data`) et des routes du service (`routes`). Ce fichier ne connaît aucun système : il ne fait que lire le
manifeste, le valider au démarrage et servir chaque facette depuis un cache.
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rpg_rules.core.repository import NotFound, language
from rpg_rules.engine.package import content_hash

# Facettes de SR-1, dans l'ordre du CDC.
FACETS = {
    "resolution": {"en": "Dice and resolution", "fr": "Dés et résolution"},
    "action_economy": {"en": "Action economy", "fr": "Économie d’action"},
    "abilities_skills": {"en": "Abilities and skills", "fr": "Caractéristiques et compétences"},
    "conditions": {"en": "Conditions", "fr": "États"},
    "zones": {"en": "Area shapes", "fr": "Formes de zones"},
    "grid": {"en": "Distances and grid", "fr": "Distances et grille"},
    "progression": {"en": "Progression", "fr": "Progression"},
    "currency": {"en": "Currency and prices", "fr": "Monnaie et prix"},
    "character_creation": {"en": "Character creation", "fr": "Création de personnage"},
    "reference": {"en": "Reference data", "fr": "Données de référence"},
}

# Routes qu'un module peut citer : chemin sous /api/v1/editions/{edition}/, méthode et outil MCP équivalent.
ROUTES = {
    "resolution": ("GET", "resolution", "get_resolution_catalog"),
    "resolve": ("POST", "resolve", "resolve_action"),
    "conditions": ("GET", "resolution/conditions", "list_conditions"),
    "monsters": ("GET", "resolution/monsters/{monster}", "get_monster_rules"),
    "random_tables": ("GET", "resolution/random-tables", "list_random_tables"),
    "check_rules": ("GET", "check-rules", "get_check_rules"),
    "progression_rules": ("GET", "progression-rules", "get_progression_rules"),
    "progression_level": ("GET", "progression/level", None),
    "encounter_xp": ("POST", "encounter-xp", "compute_encounter_xp"),
    "level_up_options": ("POST", "level-up/options", "get_level_up_options"),
    "level_up_check": ("POST", "level-up/check", "check_level_up"),
    "character_mechanics": ("GET", "character-mechanics", "get_character_mechanics"),
    "entity_types": ("GET", "entity-types", "list_entity_types"),
    "entities": ("GET", "entities", "query_entities"),
    "sections": ("GET", "sections", "get_section"),
}

MAX_CACHE = 256


class Facet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    package: list[str] = Field(default_factory=list)
    data: dict = Field(default_factory=dict)
    routes: list[str] = Field(default_factory=list)


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1"]
    edition_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    name: dict[Literal["en", "fr"], str]
    facets: dict[str, Facet | None]


def localized(value, lang):
    """Remplace chaque libellé bilingue `{en, fr}` par le texte de la langue demandée."""
    if isinstance(value, dict):
        if value and set(value) == {"en", "fr"} and all(isinstance(v, str) for v in value.values()):
            return value[lang]
        return {key: localized(item, lang) for key, item in value.items()}
    if isinstance(value, list):
        return [localized(item, lang) for item in value]
    return value


def pick(package, path):
    """Valeur d'un chemin pointé (`zones.default_cell_feet`) ; KeyError s'il manque."""
    value = package
    for part in path.split("."):
        if not isinstance(value, dict):
            raise KeyError(path)
        value = value[part]
    return value


def place(target, path, value):
    *parents, leaf = path.split(".")
    for part in parents:
        target = target.setdefault(part, {})
    target[leaf] = value


def validate_manifest(value, edition, packages):
    """Manifeste complet et cohérent : toutes les facettes de SR-1, chemins présents dans le dernier paquet, routes connues."""
    from rpg_rules.engine.kernels import KERNELS
    manifest = Manifest.model_validate(value).model_dump()
    if manifest["edition_id"] != edition["id"] or set(manifest["name"]) != {"en", "fr"}:
        raise ValueError(f"Invalid module manifest for {edition['id']}")
    if list(manifest["facets"]) != list(FACETS):
        raise ValueError(f"Module {edition['id']} must declare exactly the facets {', '.join(FACETS)}, in this order")
    if bool(edition.get("text_only")) != all(facet is None for facet in manifest["facets"].values()):
        raise ValueError(f"Module {edition['id']}: a text-only edition provides no facet, any other edition provides some")
    latest = packages[max(packages, key=lambda v: tuple(map(int, v.split("."))))] if packages else None
    for key, facet in manifest["facets"].items():
        if facet is None:
            continue
        if not (facet["package"] or facet["data"] or facet["routes"]):
            raise ValueError(f"Empty facet {key} in module {edition['id']}: declare null for an absent facet")
        if facet["package"] and latest is None:
            raise ValueError(f"Facet {key} of module {edition['id']} reads a resolution package, but none is published")
        for path in facet["package"]:
            try:
                pick(latest, path)
            except KeyError:
                raise ValueError(f"Unknown package path {path} in facet {key} of module {edition['id']}") from None
        unknown = set(facet["routes"]) - set(ROUTES)
        if unknown:
            raise ValueError(f"Unknown route {sorted(unknown)[0]} in facet {key} of module {edition['id']}")
    if latest is not None and not callable(getattr(KERNELS.get(latest["kernel"]["id"]), "describe", None)):
        raise ValueError(f"Unknown kernel for module {edition['id']}, or kernel without describe()")
    manifest["sha256"] = content_hash(value)
    return manifest


def load_modules(data_dir: Path, packages: dict[str, dict[str, dict]]) -> dict[str, dict]:
    """{edition_id: manifeste validé} ; une édition sans module.json n'a pas de module."""
    modules = {}
    for edition_file in sorted(Path(data_dir).glob("*/*/edition.json")):
        path = edition_file.with_name("module.json")
        if not path.exists():
            continue
        edition = json.loads(edition_file.read_text(encoding="utf-8"))
        modules[edition["id"]] = validate_manifest(json.loads(path.read_text(encoding="utf-8")), edition,
                                                   packages.get(edition["id"], {}))
    return modules


class Modules:
    """Lecture des modules, en cache : un module est publié avec le service et ne change pas pendant qu'il tourne."""

    def __init__(self, engine, data_dir: Path):
        self.engine = engine
        self.manifests = load_modules(data_dir, engine.packages)
        self.cache: dict[tuple, dict] = {}

    def manifest(self, edition):
        self.engine.repo.edition(edition)
        manifest = self.manifests.get(edition)
        if manifest is None:
            raise NotFound("No rules module for this edition")
        return manifest

    def cached(self, key, build):
        if key not in self.cache:
            if len(self.cache) >= MAX_CACHE:
                self.cache.clear()
            value = build()
            self.cache[key] = value  # routes synchrones dans un pool de threads : rendre la valeur construite, pas une relecture
            return value
        return self.cache[key]

    def describe(self, edition, lang="en"):
        """Identité du module (identifiant, nom, version, système, langues, licence, attribution) et ses facettes."""
        lang = language(lang) or "en"
        manifest = self.manifest(edition)

        def build():
            record = self.engine.repo.edition(edition)
            facets = [{"id": key, "name": FACETS[key][lang], "provided": facet is not None,
                       "routes": self.routes(edition, facet["routes"]) if facet else []}
                      for key, facet in manifest["facets"].items()]
            package = self.engine.packages.get(edition)
            return {"id": edition, "system_id": record.system_id, "name": manifest["name"][lang],
                    "version": manifest["version"], "sha256": manifest["sha256"],
                    "languages": list(record.languages), "text_only": record.text_only,
                    "kernel": self.engine.package(edition)["kernel"]["id"] if package else None, "facets": facets}
        return self.engine.repo.bundle(self.cached(("describe", edition, lang), build), edition, lang)

    def facet(self, edition, facet, lang="en"):
        """Contenu d'une facette : données du paquet effectif et du module dans la langue, routes pour aller plus loin."""
        lang = language(lang) or "en"
        manifest = self.manifest(edition)
        if facet not in FACETS:
            raise NotFound("Unknown module facet")
        spec = manifest["facets"][facet]
        if spec is None:
            raise NotFound("This rules module does not provide this facet")
        package = self.engine.package(edition) if spec["package"] else None
        catalog = {"version": package["version"], "sha256": package["sha256"]} if package else None

        def build():
            data = {}
            for path in spec["package"]:
                try:
                    place(data, path, pick(package, path))
                except KeyError:
                    continue  # chemin absent d'une version antérieure du paquet : la facette s'en passe
            data.update(deepcopy(spec["data"]))  # le manifeste en cache ne reçoit jamais les libellés du paquet
            if facet == "resolution" and package is not None:
                from rpg_rules.engine.kernels import KERNELS
                data["kernel"] = {"id": package["kernel"]["id"],
                                  **KERNELS[package["kernel"]["id"]].describe(package["kernel"]["params"])}
            if package is not None:
                used = labels_used(data, package["labels"])
                data.setdefault("labels", {}).update({key: package["labels"][key] for key in sorted(used)})
            return {"module": {"id": edition, "version": manifest["version"], "sha256": manifest["sha256"]},
                    "facet": facet, "name": FACETS[facet][lang], "catalog": catalog,
                    "data": localized(data, lang), "routes": self.routes(edition, spec["routes"])}
        key = ("facet", edition, facet, lang, catalog and catalog["version"], catalog and catalog["sha256"])
        return self.engine.repo.bundle(self.cached(key, build), edition, lang)

    @staticmethod
    def routes(edition, keys):
        return [{"id": key, "method": ROUTES[key][0], "path": f"/api/v1/editions/{edition}/{ROUTES[key][1]}",
                 "mcp_tool": ROUTES[key][2]} for key in keys]


def labels_used(data, labels):
    """Clés de libellés du paquet citées dans la facette (clés de dictionnaire ou valeurs), pour l'afficher sans tout lire."""
    found = set()
    if isinstance(data, dict):
        for key, value in data.items():
            if key in labels:
                found.add(key)
            found |= labels_used(value, labels)
    elif isinstance(data, list):
        for item in data:
            found |= labels_used(item, labels)
    elif isinstance(data, str) and data in labels:
        found.add(data)
    return found
