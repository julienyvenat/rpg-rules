"""Modèles SQLModel du modèle de données (docs/spec-v1.md) et chargeur JSON -> objets.

Les JSON versionnés de `data/` sont la source de vérité ; ces modèles servent à reconstruire la
base (phase 4). Les champs multilingues ({en, fr}) et structurés sont stockés en JSON.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def _json(**kw) -> Any:
    return Field(default=None, sa_column=Column(JSON, **kw))


class GameSystem(SQLModel, table=True):
    __tablename__ = "game_system"

    id: str = Field(primary_key=True)
    name: dict = _json(nullable=False)
    publisher: Optional[str] = None


class Edition(SQLModel, table=True):
    __tablename__ = "edition"

    id: str = Field(primary_key=True)
    system_id: str = Field(foreign_key="game_system.id", index=True)
    version: str
    title: dict = _json(nullable=False)
    license: str
    license_url: Optional[str] = None
    languages: list = _json(nullable=False)
    sources: dict = _json(nullable=False)
    modification_notice: dict = _json(nullable=False)
    # Édition « texte seul » : aucune règle exploitable ; toute résolution est renvoyée au MJ (univers sur un système absent).
    text_only: bool = False


class Section(SQLModel, table=True):
    __tablename__ = "section"

    edition_id: str = Field(foreign_key="edition.id", primary_key=True)
    id: str = Field(primary_key=True)
    parent_id: Optional[str] = Field(default=None, index=True)
    order: int
    depth: int
    title: dict = _json(nullable=False)
    body_md: dict = _json(nullable=False)
    page: dict = _json(nullable=False)


class EntityType(SQLModel, table=True):
    __tablename__ = "entity_type"

    edition_id: str = Field(foreign_key="edition.id", primary_key=True)
    key: str = Field(primary_key=True)
    label: dict = _json(nullable=False)
    # « schema » est réservé par pydantic : l'attribut s'appelle data_schema, la colonne « schema ».
    data_schema: dict = Field(default=None, sa_column=Column("schema", JSON, nullable=False))
    filters: list = _json(nullable=False)


class Entity(SQLModel, table=True):
    __tablename__ = "entity"

    edition_id: str = Field(foreign_key="edition.id", primary_key=True)
    id: str = Field(primary_key=True)
    type: str = Field(index=True)
    section_id: Optional[str] = Field(default=None, index=True)
    name: dict = _json(nullable=False)
    data: dict = _json(nullable=False)
    localized: dict = _json(nullable=False)
    text_md: dict = _json(nullable=False)
    page: dict = _json(nullable=False)
    refs: list = _json(nullable=False)

    @property
    def slug(self) -> str:
        return self.id.split("/", 1)[1]


@dataclass
class LoadedEdition:
    system: GameSystem
    edition: Edition
    sections: list[Section] = field(default_factory=list)
    entity_types: list[EntityType] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_edition(edition_dir: Path | str) -> LoadedEdition:
    """Charge `data/<système>/<édition>/` (edition.json, sections.json, entity_types/, entities/)."""
    edir = Path(edition_dir)
    ed = _read(edir / "edition.json")
    sys_file = edir.parent / "system.json"
    sysd = _read(sys_file) if sys_file.exists() else {"id": ed["system_id"], "name": {}, "publisher": None}
    system = GameSystem(id=sysd["id"], name=sysd["name"], publisher=sysd.get("publisher"))
    edition = Edition(
        id=ed["id"],
        system_id=ed["system_id"],
        version=ed["version"],
        title=ed["title"],
        license=ed["license"],
        license_url=ed.get("license_url"),
        languages=ed["languages"],
        sources=ed["sources"],
        modification_notice=ed["modification_notice"],
        text_only=ed.get("text_only", False) is True,
    )
    out = LoadedEdition(system=system, edition=edition)
    for s in _read(edir / "sections.json"):
        out.sections.append(
            Section(
                edition_id=s["edition_id"], id=s["id"], parent_id=s["parent_id"], order=s["order"],
                depth=s["depth"], title=s["title"], body_md=s["body_md"], page=s["page"],
            )
        )
    for path in sorted((edir / "entity_types").glob("*.schema.json")):
        schema = _read(path)
        key = path.name[: -len(".schema.json")]
        out.entity_types.append(
            EntityType(
                edition_id=edition.id, key=key, label=schema["x-label"], data_schema=schema,
                filters=schema.get("x-filters", []),
            )
        )
    for path in sorted((edir / "entities").glob("*.json")):
        for e in _read(path):
            out.entities.append(
                Entity(
                    edition_id=e["edition_id"], id=e["id"], type=e["type"], section_id=e["section_id"],
                    name=e["name"], data=e["data"], localized=e["localized"], text_md=e["text_md"],
                    page=e["page"], refs=e["refs"],
                )
            )
    return out
