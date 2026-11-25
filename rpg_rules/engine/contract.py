"""Contrat de résolution v1 (docs/resolution-contract.md). Aucun état de partie n'est conservé (RM-2)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION = "1"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Position(Strict):
    x: float
    y: float
    z: float = 0


class ActiveCondition(Strict):
    id: str = Field(min_length=1, max_length=120)
    level: int | None = Field(None, ge=1, le=100)
    source: str | None = Field(None, max_length=120)


class HitPoints(Strict):
    current: int = Field(ge=0, le=100000)
    max: int = Field(ge=1, le=100000)
    temp: int = Field(0, ge=0, le=100000)


class Creature(BaseModel):
    """Extrait de fiche ou de stat block. Les champs non listés sont acceptés mais pas interprétés."""
    model_config = ConfigDict(extra="allow", strict=True)
    id: str = Field(min_length=1, max_length=120)
    name: str | None = Field(None, max_length=200)
    kind: Literal["character", "npc", "monster", "object"] | None = None
    position: Position | None = None
    conditions: list[ActiveCondition] = Field(default_factory=list, max_length=50)
    abilities: dict[str, int] | None = None
    proficiency_bonus: int | None = Field(None, ge=0, le=20)
    save_proficiencies: list[str] = Field(default_factory=list, max_length=20)
    skill_proficiencies: list[str] = Field(default_factory=list, max_length=60)
    skill_expertise: list[str] = Field(default_factory=list, max_length=60)
    armor_class: int | None = Field(None, ge=0, le=100)
    stat_block: str | None = Field(None, max_length=200)
    size_cells: int | None = Field(None, ge=1, le=20)
    saving_throws: dict[str, int] | None = None
    hit_points: HitPoints | None = None
    damage_resistances: list[str] = Field(default_factory=list, max_length=20)
    damage_immunities: list[str] = Field(default_factory=list, max_length=20)
    damage_vulnerabilities: list[str] = Field(default_factory=list, max_length=20)
    condition_immunities: list[str] = Field(default_factory=list, max_length=30)


class Grid(Strict):
    """Grille de la carte, comme la table la décrit : longueur d'une case et unité."""
    distance_per_cell: float = Field(gt=0, le=1000)
    unit: Literal["ft", "m"] = "ft"


class Context(Strict):
    phase: Literal["combat", "out_of_combat"]
    round: int | None = Field(None, ge=0)
    turn: str | None = None
    clock_seconds: int | None = Field(None, ge=0)
    creatures: list[Creature] = Field(min_length=1, max_length=500)
    house_rules: list[dict] = Field(default_factory=list, max_length=200)
    grid: Grid | None = None

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [c.id for c in self.creatures]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate creature id")
        return self


class Bonus(Strict):
    source: str = Field(min_length=1, max_length=200)
    value: int = Field(ge=-100, le=100)


class Roller(Strict):
    creature: str = Field(min_length=1, max_length=120)
    modifier: int | None = Field(None, ge=-100, le=100)
    advantage: list[str] = Field(default_factory=list, max_length=20)
    disadvantage: list[str] = Field(default_factory=list, max_length=20)
    bonuses: list[Bonus] = Field(default_factory=list, max_length=20)


DICE = r"^[1-9]\d{0,2}d([2-9]|[1-9]\d|100)$"


class Area(Strict):
    """Zone d'effet : forme et taille (sauf si la recette les fixe) et placement (origine, direction ou créature d'origine)."""
    shape: str | None = Field(None, max_length=40)
    size_feet: float | None = Field(None, gt=0, le=10000)
    width_feet: float | None = Field(None, gt=0, le=1000)
    origin: Position | None = None
    direction: Position | None = None
    origin_creature: str | None = Field(None, max_length=120)


class Check(Strict):
    """Jet demandé par l'effet : sauvegarde des cibles contre un DD, ou attaque du lanceur contre la CA de chaque cible."""
    test: Literal["saving_throw", "attack_roll"]
    ability: str | None = Field(None, max_length=20)
    dc: int | str | None = None
    bonus: int | None = Field(None, ge=-100, le=100)
    on_success: Literal["none", "half"] = "none"


class DamagePart(Strict):
    dice: str | None = Field(None, pattern=DICE)
    bonus: int = Field(0, ge=-1000, le=1000)
    damage_type: str = Field(min_length=1, max_length=40)


class HealingPart(Strict):
    dice: str | None = Field(None, pattern=DICE)
    bonus: int = Field(0, ge=-1000, le=1000)


class Action(Strict):
    kind: str = Field(min_length=1, max_length=60)
    label: str | None = Field(None, max_length=200)
    ability: str | None = Field(None, max_length=20)
    skill: str | None = Field(None, max_length=60)
    dc: int | str | None = None
    target: str | None = Field(None, max_length=120)
    ac: int | None = Field(None, ge=0, le=100)
    rollers: list[Roller] = Field(default_factory=list, max_length=50)
    advantage: list[str] = Field(default_factory=list, max_length=20)
    disadvantage: list[str] = Field(default_factory=list, max_length=20)
    bonuses: list[Bonus] = Field(default_factory=list, max_length=20)
    user: str | None = Field(None, max_length=120)
    targets: list[str] | None = Field(None, max_length=500)
    area: Area | None = None
    range_feet: float | None = Field(None, ge=0, le=100000)
    check: Check | None = None
    damage: list[DamagePart] = Field(default_factory=list, max_length=10)
    healing: list[HealingPart] = Field(default_factory=list, max_length=10)
    critical: bool = False
    recipe: str | None = Field(None, max_length=300)
    recipes: list[str] = Field(default_factory=list, max_length=20)
    include_cells: bool = False

    @field_validator("rollers", mode="before")
    @classmethod
    def shorthand(cls, value):
        return [{"creature": item} if isinstance(item, str) else item for item in value] if isinstance(value, list) else value

    @field_validator("dc")
    @classmethod
    def dc_range(cls, value):
        if isinstance(value, int) and not 0 <= value <= 100:
            raise ValueError("Invalid DC")
        return value


class Roll(Strict):
    """Dés obtenus : chaque dé (`dice`), ou seulement leur somme (`total`) pour les dégâts et soins lancés en vrais dés."""
    id: str = Field(min_length=1, max_length=400)
    dice: list[int] | None = Field(None, min_length=1, max_length=200)
    total: int | None = Field(None, ge=0, le=100000)

    @model_validator(mode="after")
    def dice_or_total(self):
        if (self.dice is None) == (self.total is None):
            raise ValueError("Give either dice or total")
        return self


class ResolveRequest(Strict):
    contract_version: Literal["1"] = CONTRACT_VERSION
    catalog_version: str | None = Field(None, pattern=r"^\d+\.\d+\.\d+$")
    context: Context
    action: Action
    rolls: list[Roll] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_rolls(self):
        ids = [r.id for r in self.rolls]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate roll id")
        return self
