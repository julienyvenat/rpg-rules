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
    damage: dict | None = None
    zones: dict | None = None
    languages: dict[str, dict[Literal["en", "fr"], str]] | None = None
    monsters: dict[str, dict] | None = None
    recipes: dict[str, dict] | None = None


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
        bricks = [*recipe.get("on_hit", []), *recipe.get("on_failure", []), *recipe.get("healing", [])]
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


def validate_package(value, edition_id):
    from .kernels import KERNELS
    package = {k: v for k, v in Package.model_validate(value).model_dump().items() if v is not None or k in value}
    if package["edition_id"] != edition_id or content_hash(package) != package["sha256"]:
        raise ValueError("Invalid resolution package")
    # Le vocabulaire ne fait que s'enrichir : un paquet reste valide avec un vocabulaire plus récent.
    if int(package["vocabulary_version"]) > int(VOCABULARY["vocabulary_version"]) or package["kernel"].get("id") not in KERNELS:
        raise ValueError("Unsupported resolution package")
    if not set(package["bricks"]["executable"]) <= set(VOCABULARY["bricks"]):
        raise ValueError("Unknown brick in resolution package")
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
