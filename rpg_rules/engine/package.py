"""Paquets de système (RM-24) : données de résolution versionnées et immuables + identifiant du noyau."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_BYTES = 8*1024*1024
VOCABULARY = json.loads((Path(__file__).with_name("vocabulary.json")).read_text(encoding="utf-8"))


class Package(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1"]
    edition_id: str
    system_id: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    vocabulary_version: str
    kernel: dict
    abilities: list[str]
    tests: dict[str, dict]
    actions: list[str]
    dc_scale: list[dict]
    group_check: dict
    bricks: dict[Literal["executable"], list[str]]
    encoded_conditions: list[str]
    rules: dict[str, dict]
    labels: dict[str, dict[Literal["en", "fr"], str]]
    conditions: dict[str, dict] = Field(default_factory=dict)
    time: dict | None = None
    damage: dict | None = None
    zones: dict | None = None
    languages: dict[str, dict[Literal["en", "fr"], str]] | None = None
    monsters: dict[str, dict] | None = None
    recipes: dict[str, dict] | None = None
    spellcasting: dict | None = None
    # Lumière et vision dans le noir (paquet 1.5.0, CDC Murs, portes, vision et éclairage, MV-18).
    light: dict | None = None
    # Charge transportée et identification d'objets (paquet 1.6.0, CDC Butin, lots 0 et 3).
    carrying: dict | None = None
    identification: dict | None = None
    # Commerce : pièces, rachat, valeur des objets magiques, marchandage, marchands (paquet 1.7.0, CDC Butin, lot 4).
    trade: dict | None = None
    # Mesure des distances : diagonales, terrain difficile, allonges (paquet 1.8.0, CDC Mesure des distances, lot 0).
    distances: dict | None = None
    # Hauteur et altitude : escalade, sauts, chutes, vol (paquet 1.9.0, CDC Hauteur et altitude, lot 0).
    heights: dict | None = None
    # Tables aléatoires de base, tirage et filtre par niveau (paquet 1.10.0, CDC Tables aléatoires, lot 0).
    random_tables: dict | None = None
    # Critiques : dégâts d'un coup critique et effet d'un 1 naturel (paquet 1.11.0, CDC Jets en un clic, lot 0).
    critical: dict | None = None
    # Jets de sauvegarde distincts des caractéristiques (Vigueur, Réflexes, Volonté : Starfinder 2e, noyau d20_degrees).
    saves: list[str] | None = None


class Text(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    en: str
    fr: str


class Brick(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    brick: str


class Included(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    condition: str
    ends_with_parent: bool


class Stacking(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["longest_duration", "levels", "strongest"]
    max: int | None = Field(None, ge=1)
    at_max: list[Brick] = Field(default_factory=list)


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["text_only", "proposed", "validated", "rejected"]
    by: str
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")


class ConditionRecipe(BaseModel):
    """Recette d'un état (RM-7) : briques + déclencheurs de fin + mode de cumul + états inclus, avec statut (RM-27) et historique (RM-29)."""
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["text_only", "proposed", "validated", "rejected"]
    author: str
    validator: str | None = None
    history: list[Provenance] = Field(min_length=1)
    stacking: Stacking
    includes: list[Included] = Field(default_factory=list)
    effects: list[Brick] = Field(default_factory=list)
    end_triggers: list[Brick] = Field(default_factory=list)
    gm_notes: Text | None = None


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def content_hash(package):
    return hashlib.sha256(canonical({k: v for k, v in package.items() if k != "sha256"})).hexdigest()


def check_recipes(package):
    """Recettes (RM-17, RM-27) : statut connu, briques du vocabulaire, types de dégâts et formes déclarés par le paquet."""
    from .zones import GEOMETRIES
    shapes = (package.get("zones") or {}).get("shapes", {})
    if any(spec.get("geometry") not in GEOMETRIES for spec in shapes.values()):
        raise ValueError("Unknown zone geometry in resolution package")
    types = set((package.get("damage") or {}).get("types", []))
    for recipe in (package.get("recipes") or {}).values():
        if recipe["status"] not in ("text_only", "proposed", "validated", "rejected"):
            raise ValueError("Unknown recipe status")
        lingering = recipe.get("lingering") or {}
        if lingering and not set(lingering.get("triggers") or ["?"]) <= set((package.get("zones") or {}).get("lingering_triggers", [])):
            raise ValueError("Unknown lingering trigger in recipe")
        bricks = [*recipe.get("on_hit", []), *recipe.get("on_failure", []), *recipe.get("healing", []),
                  *recipe.get("on_failure_conditions", []), *lingering.get("on_failure_conditions", [])]
        bricks += [recipe["usage"]] if "usage" in recipe else []
        if any(b["brick"] not in VOCABULARY["bricks"] for b in bricks):
            raise ValueError("Unknown brick in recipe")
        if any(b["brick"] == "damage.roll" and b["damage_type"] not in types for b in bricks):
            raise ValueError("Unknown damage type in recipe")
        if "area" in recipe and recipe["area"]["shape"] not in shapes:
            raise ValueError("Unknown zone shape in recipe")
    for profile in (package.get("monsters") or {}).values():
        if any(rid not in package["recipes"] for rid in profile["recipes"]):
            raise ValueError("Unknown recipe in monster profile")
        if any(key not in package["languages"] for key in profile["languages"]["speaks"] + profile["languages"]["understands"]):
            raise ValueError("Unknown language in monster profile")


def check_bricks(bricks, kind):
    for brick in bricks:
        spec = VOCABULARY["bricks"].get(brick["brick"])
        if spec is None or spec["type"] != kind or not set(brick) - {"brick"} <= set(spec["params"]):
            raise ValueError(f"Invalid {kind} brick in resolution package")


def validate_conditions(package):
    recipes = {key: ConditionRecipe.model_validate(recipe).model_dump(exclude_none=True) for key, recipe in package.get("conditions", {}).items()}
    for key, recipe in recipes.items():
        check_bricks(recipe["effects"] + recipe["stacking"]["at_max"], "effect")
        check_bricks(recipe["end_triggers"], "end_trigger")
        if any(item["condition"] not in recipes for item in recipe["includes"]) or recipe["history"][-1]["status"] != recipe["status"]:
            raise ValueError(f"Inconsistent condition recipe {key}")
        if (recipe["stacking"]["mode"] == "levels") != ("max" in recipe["stacking"]):
            raise ValueError(f"Inconsistent stacking for {key}")
    if recipes and sorted(k for k, r in recipes.items() if r["status"] == "validated") != sorted(package["encoded_conditions"]):
        raise ValueError("encoded_conditions must list exactly the validated condition recipes")
    return recipes


def validate_package(value, edition_id):
    from .kernels import KERNELS
    model = Package.model_validate(value)
    # Le sceau couvre le contenu publié tel quel : les champs facultatifs absents d'un ancien paquet ne changent pas son sha256.
    if model.edition_id != edition_id or content_hash(value) != model.sha256:
        raise ValueError("Invalid resolution package")
    package = model.model_dump(exclude_unset=True)
    if package["vocabulary_version"] not in VOCABULARY["compatible_versions"] or package["kernel"].get("id") not in KERNELS:
        raise ValueError("Unsupported resolution package")
    if not set(package["bricks"]["executable"]) <= set(VOCABULARY["bricks"]):
        raise ValueError("Unknown brick in resolution package")
    if "conditions" in package:
        package["conditions"] = validate_conditions(package)
    check_recipes(package)
    return package


def load_packages(data_dir: Path) -> dict[str, dict[str, dict]]:
    """{edition_id: {version: package}} pour chaque édition ayant des paquets publiés."""
    packages = {}
    for edition_file in sorted(Path(data_dir).glob("*/*/edition.json")):
        edition_id = json.loads(edition_file.read_text(encoding="utf-8"))["id"]
        for path in sorted((edition_file.parent/"resolution_versions").glob("*.json")):
            raw = path.read_bytes()
            if len(raw) > MAX_BYTES:
                raise ValueError("Oversized resolution package")
            package = validate_package(json.loads(raw), edition_id)
            if path.stem != package["version"]:
                raise ValueError("Resolution package file name differs from its version")
            packages.setdefault(edition_id, {})[package["version"]] = package
    return packages
