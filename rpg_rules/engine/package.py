"""Paquets de système (RM-24) : données de résolution versionnées et immuables + identifiant du noyau."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_BYTES = 1024*1024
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


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def content_hash(package):
    return hashlib.sha256(canonical({k: v for k, v in package.items() if k != "sha256"})).hexdigest()


def validate_package(value, edition_id):
    from .kernels import KERNELS
    package = Package.model_validate(value).model_dump()
    if package["edition_id"] != edition_id or content_hash(package) != package["sha256"]:
        raise ValueError("Invalid resolution package")
    if package["vocabulary_version"] != VOCABULARY["vocabulary_version"] or package["kernel"].get("id") not in KERNELS:
        raise ValueError("Unsupported resolution package")
    if not set(package["bricks"]["executable"]) <= set(VOCABULARY["bricks"]):
        raise ValueError("Unknown brick in resolution package")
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
