"""Contrat de résolution v1 (docs/resolution-contract.md). Aucun état de partie n'est conservé (RM-2)."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION = "1"
# Mode d'un jet d20 choisi par le joueur ou le MJ ; il remplace le mode proposé par le moteur (CDC Jets en un clic, JU-11).
RollMode = Literal["normal", "advantage", "disadvantage"]


class InvalidRoll(ValueError):
    """Dé impossible (JU-8) : `details` de l'enveloppe d'erreur commune, avec le chemin du dé dans `rolls`.

    Levée avec l'id du jet ; `Engine.resolve` remplace l'id par sa place dans la requête (`rolls[0].dice[1]`)."""

    def __init__(self, roll_id, suffix, code):
        super().__init__("Roll does not match the required dice")
        self.roll_id, self.suffix, self.code = roll_id, suffix, code
        self.details = [{"field": f"rolls[{roll_id}]{suffix}", "code": code}]

    def locate(self, rolls):
        index = next((i for i, roll in enumerate(rolls) if roll.id == self.roll_id), None)
        if index is not None:
            self.details = [{"field": f"rolls[{index}]{self.suffix}", "code": self.code}]
        return self


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Position(Strict):
    """Point de la carte en cases (coin haut gauche), et altitude en mètres (CDC Hauteur et altitude, HA-1 : 0 = au sol)."""
    x: float
    y: float
    altitude_m: float = Field(0, ge=-10000, le=10000)


class EndTrigger(BaseModel):
    """Déclencheur de fin en brique (`end.*`) ; ses paramètres sont validés par le moteur d'états."""
    model_config = ConfigDict(extra="allow", strict=True)
    brick: str = Field(min_length=1, max_length=60)


class ActiveCondition(Strict):
    """État actif tel que la table le conserve : renvoyé tel quel par `apply_condition` (RM-2, la table reste la source de vérité)."""
    id: str = Field(min_length=1, max_length=120)
    level: int | None = Field(None, ge=1, le=100)
    source: str | None = Field(None, max_length=120)
    instance: str | None = Field(None, max_length=400)
    parent: str | None = Field(None, max_length=400)
    applied_at: int | None = Field(None, ge=0)
    applied_round: int | None = Field(None, ge=0)
    applied_turn: str | None = Field(None, max_length=120)
    expires_at: int | None = Field(None, ge=0)
    end_triggers: list[EndTrigger] = Field(default_factory=list, max_length=20)


class HitPoints(Strict):
    current: int = Field(ge=0, le=100000)
    max: int = Field(ge=1, le=100000)
    temp: int = Field(0, ge=0, le=100000)


class ClassLevel(Strict):
    # `class` est réservé en Python : l'alias est aussi utilisé à la sérialisation, que le moteur revalide.
    model_config = ConfigDict(extra="forbid", strict=True, serialize_by_alias=True)
    class_: str = Field(alias="class", min_length=1, max_length=60)
    level: int = Field(ge=1, le=30)


class PactSlots(Strict):
    """Emplacements de magie de pacte restants ; le niveau se déduit du niveau d'occultiste s'il est absent."""
    remaining: int = Field(ge=0, le=20)
    level: int | None = Field(None, ge=1, le=9)


class FreeCast(Strict):
    """Lancement sans emplacement accordé par une capacité (don, espèce, manifestation…) ; `remaining` absent = à volonté."""
    spell: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=200)
    remaining: int | None = Field(None, ge=0, le=100)


class Item(Strict):
    """Objet de l'inventaire, tel que la fiche le décrit (RM-16)."""
    id: str = Field(min_length=1, max_length=120)
    ref: str | None = Field(None, max_length=200)
    name: str | None = Field(None, max_length=200)
    quantity: int = Field(1, ge=0, le=100000)
    value_gp: float | None = Field(None, ge=0, le=1e9)
    component_for: list[str] = Field(default_factory=list, max_length=50)
    focus: bool = False
    held: bool | None = None


class Speeds(Strict):
    """Vitesses en pieds lues sur la fiche ou le stat block ; `hover` : vol stationnaire."""
    walk: int | None = Field(None, ge=0, le=10000)
    fly: int | None = Field(None, ge=0, le=10000)
    climb: int | None = Field(None, ge=0, le=10000)
    swim: int | None = Field(None, ge=0, le=10000)
    burrow: int | None = Field(None, ge=0, le=10000)
    hover: bool = False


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
    # Contexte de lanceur de sorts (lot 4, RM-14 à RM-16), envoyé par la fiche.
    level: int | None = Field(None, ge=1, le=30)
    classes: list[ClassLevel] = Field(default_factory=list, max_length=12)
    spellcasting_ability: str | None = Field(None, max_length=20)
    spell_save_dc: int | None = Field(None, ge=0, le=50)
    spell_attack_bonus: int | None = Field(None, ge=-20, le=40)
    spell_slots: dict[str, int] | None = None
    pact_slots: PactSlots | None = None
    invocations: list[str] = Field(default_factory=list, max_length=30)
    free_casts: list[FreeCast] = Field(default_factory=list, max_length=50)
    prepared_spells: list[str] | None = Field(None, max_length=500)
    inventory: list[Item] | None = Field(None, max_length=1000)
    free_hands: int | None = Field(None, ge=0, le=10)
    concentrating_on: str | None = Field(None, max_length=200)
    # Éclairage de la case de la créature, calculé par la table, et sa vision dans le noir lue sur la fiche
    # (CDC Murs, portes, vision et éclairage, MV-15, MV-18) ; appliqués à partir du paquet 1.5.0.
    light: Literal["bright", "dim", "darkness"] | None = None
    darkvision_ft: int | None = Field(None, ge=0, le=1000)
    # Charge transportée (CDC Butin, lot 0) : taille, espèce, ou capacité fixe d'une monture ou d'un stat block.
    size: Literal["tiny", "small", "medium", "large", "huge", "gargantuan"] | None = None
    species: str | None = Field(None, max_length=120)
    carrying_capacity_lb: float | None = Field(None, ge=0, le=1e6)
    # Hauteur et altitude (CDC Hauteur et altitude, lot 0) : vitesses (sinon celles du stat block) et vol en cours.
    speeds: Speeds | None = None
    flying: bool = False


class Cell(Strict):
    """Case de la grille (coin haut gauche à (0, 0))."""
    x: int = Field(ge=-100000, le=100000)
    y: int = Field(ge=-100000, le=100000)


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
    # Type du bonus ou du malus, pour un système où seul le plus fort de chaque type compte (Starfinder 2e) ; sans type,
    # il s'additionne. Le noyau d20 de la 5e l'ignore.
    type: Literal["circumstance", "item", "status"] | None = None


class Roller(Strict):
    creature: str = Field(min_length=1, max_length=120)
    modifier: int | None = Field(None, ge=-100, le=100)
    advantage: list[str] = Field(default_factory=list, max_length=20)
    disadvantage: list[str] = Field(default_factory=list, max_length=20)
    bonuses: list[Bonus] = Field(default_factory=list, max_length=20)
    facts: dict[str, bool] = Field(default_factory=dict, max_length=20)
    roll_mode: RollMode | None = None


DICE = r"^[1-9]\d{0,2}d([2-9]|[1-9]\d|100)$"


class Area(Strict):
    """Zone d'effet : forme et taille (sauf si la recette les fixe) et placement (origine, direction ou créature d'origine)."""
    shape: str | None = Field(None, max_length=40)
    size_feet: float | None = Field(None, gt=0, le=10000)
    width_feet: float | None = Field(None, gt=0, le=1000)
    origin: Position | None = None
    direction: Position | None = None
    origin_creature: str | None = Field(None, max_length=120)
    height_feet: float | None = Field(None, gt=0, le=10000)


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


class Event(Strict):
    """Événement signalé par la table (RM-8) : début/fin de tour, concentration rompue, repos, dégâts subis, relevé…"""
    type: str = Field(min_length=1, max_length=60)
    creature: str | None = Field(None, max_length=120)
    rest: Literal["short", "long"] | None = None


class Duration(Strict):
    """Durée à convertir en secondes de jeu (RM-21) : quantité et unité, ou durée d'un sort du catalogue."""
    amount: int | None = Field(None, ge=0, le=100000)
    unit: str | None = Field(None, max_length=30)
    spell: str | None = Field(None, max_length=120)


class Activity(Strict):
    """Activité hors combat dont on estime la durée (RM-22)."""
    type: str = Field(min_length=1, max_length=60)
    variant: str | None = Field(None, max_length=60)
    pace: str | None = Field(None, max_length=20)
    distance_feet: float | None = Field(None, ge=0, le=1e7)
    distance_miles: float | None = Field(None, ge=0, le=1e5)
    count: int = Field(1, ge=1, le=1000)
    # Voyage (paquet 1.12.0, CDC Carte du monde, MO-8) : terrain dominant de l'étape, bonne route, groupe monté.
    terrain: str | None = Field(None, max_length=30)
    road: bool = False
    mounted: bool = False


Lang = Literal["en", "fr"]


class TableDice(Strict):
    """Dé d'une table à plages (`1d100`) : un seul dé, que la table (ou la graine) lance."""
    count: Literal[1] = 1
    faces: int = Field(ge=2, le=1000)


class Levels(Strict):
    """Niveaux du groupe pour lesquels une ligne peut sortir (CDC Tables aléatoires, TA-9)."""
    min: int = Field(1, ge=1, le=20)
    max: int = Field(20, ge=1, le=20)


# Thème sensible d'une ligne de table ou d'une ligne d'un joueur (CDC Garde-fous de table) : `spiders-insects`, `gore`…
Theme = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]


class TableRow(Strict):
    """Ligne d'une table aléatoire (TA-4) : texte ou référence, poids ou plage de dés, renvoi vers une autre table,
    thèmes sensibles (TA-9 : jamais tirée si l'un d'eux est sur la ligne d'un joueur)."""
    id: str = Field(min_length=1, max_length=60)
    label: dict[Lang, str] = Field(default_factory=dict, max_length=2)
    ref: str | None = Field(None, min_length=1, max_length=200)
    weight: int | None = Field(None, ge=1, le=1000)
    range: list[int] | None = Field(None, min_length=2, max_length=2)
    table: str | None = Field(None, min_length=1, max_length=160)
    levels: Levels | None = None
    themes: list[Theme] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def content(self):
        if not (self.label or self.ref or self.table) or any(len(text) > 2000 for text in self.label.values()):
            raise ValueError("A row needs a label, a reference or a linked table")
        if self.weight is not None and self.range is not None:
            raise ValueError("A row has a weight or a range, not both")
        if self.levels is not None and self.levels.min > self.levels.max:
            raise ValueError("Invalid levels")
        return self


class RandomTable(Strict):
    """Table aléatoire envoyée par l'appelant (table d'un univers ou du MJ, rangée par rpg-codex), avec son origine et son
    statut dans le codex, recopiés au journal."""
    id: str = Field(min_length=1, max_length=160)
    name: dict[Lang, Annotated[str, Field(max_length=200)]] = Field(default_factory=dict, max_length=2)
    category: str = Field("other", min_length=1, max_length=40)
    origin: Literal["ai", "gm"] | None = None
    status: Literal["proposed", "corrected"] | None = None
    dice: TableDice | None = None
    rows: list[TableRow] = Field(default_factory=list, max_length=1000)


class Party(Strict):
    """Groupe des joueurs, pour adapter une rencontre ou un butin à son niveau (TA-9)."""
    level: int = Field(ge=1, le=20)
    size: int | None = Field(None, ge=1, le=12)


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
    facts: dict[str, bool] = Field(default_factory=dict, max_length=20)
    roll_mode: RollMode | None = None
    condition: str | None = Field(None, max_length=120)
    level: int | None = Field(None, ge=1, le=100)
    source: str | None = Field(None, max_length=120)
    end_triggers: list[EndTrigger] = Field(default_factory=list, max_length=20)
    event: Event | None = None
    duration: Duration | None = None
    activity: Activity | None = None
    spell: str | None = Field(None, max_length=120)
    slot_level: int | None = Field(None, ge=0, le=20)
    resource: Literal["spell_slot", "pact_slot", "free"] | None = None
    casting_class: str | None = Field(None, max_length=60)
    ritual: bool = False
    preview: bool = False
    confirm_consumption: bool = False
    # Charge transportée et identification d'objet (CDC Butin, lots 0 et 3).
    load_lb: float | None = Field(None, ge=0, le=1e7)
    adding_lb: float | None = Field(None, ge=0, le=1e7)
    method: str | None = Field(None, max_length=40)
    rarity: str | None = Field(None, max_length=40)
    # Commerce (CDC Butin, lot 4) : objet du catalogue ou prix en pc, achat ou vente, bourse, marchand et graine.
    item: str | None = Field(None, max_length=160)
    side: Literal["buy", "sell"] | None = None
    price_cp: int | None = Field(None, ge=0, le=10**12)
    price: dict[str, int] | None = Field(None, max_length=10)
    purse: dict[str, int] | None = Field(None, max_length=10)
    merchant: str | None = Field(None, max_length=40)
    settlement: str | None = Field(None, max_length=40)
    seed: int | None = Field(None, ge=0, le=2**53)
    # Mesure des distances (CDC Mesure des distances, lot 0) : trajet en cases, terrain difficile, déplacement restant,
    # portée longue donnée par la table (attaque hors catalogue).
    path: list[Position] | None = Field(None, max_length=200)
    difficult_cells: list[Cell] = Field(default_factory=list, max_length=20000)
    movement_left_feet: float | None = Field(None, ge=0, le=100000)
    long_range_feet: float | None = Field(None, ge=0, le=100000)
    # Hauteur et altitude (CDC Hauteur et altitude, lot 0) : mode de déplacement, saut, chute.
    movement_mode: Literal["walk", "fly"] | None = None
    jump: Literal["long", "high"] | None = None
    running_start: bool = False
    jump_feet: float | None = Field(None, ge=0, le=10000)
    fall_m: float | None = Field(None, ge=0, le=100000)
    landing_altitude_m: float | None = Field(None, ge=-10000, le=10000)
    # Tables aléatoires (CDC Tables aléatoires, lot 0) : table de base (`random_table/<slug>`) ou envoyée, tables liées par
    # renvoi, groupe et difficulté, ligne choisie par le MJ, tirage relancé.
    table: str | RandomTable | None = None
    tables: list[RandomTable] = Field(default_factory=list, max_length=50)
    party: Party | None = None
    difficulty: Literal["low", "moderate", "high"] | None = None
    choose: str | None = Field(None, min_length=1, max_length=60)
    reroll_of: str | None = Field(None, min_length=1, max_length=200)
    # Lignes des joueurs (CDC Tables aléatoires, lot 4) : thèmes jamais tirés, regroupés pour la table et sans nom.
    lines: list[Theme] = Field(default_factory=list, max_length=30)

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
    catalog_version: str | None = Field(None, pattern=r"^\d+\.\d+\.\d+(?:\+tr\.[1-9]\d{0,8})?$")
    context: Context
    action: Action
    rolls: list[Roll] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_rolls(self):
        ids = [r.id for r in self.rolls]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate roll id")
        return self
