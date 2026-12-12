"""JSON Schemas du champ `data` de chaque type d'entité (avec libellé et filtres déclarés)."""
from __future__ import annotations

from .classes import ABILITIES as CLASS_ABILITIES
from .equipment import CATEGORIES as EQUIPMENT_CATEGORIES
from .feats import CATEGORIES as FEAT_CATEGORIES
from .glossary import TAGS
from .magic_items import CLASSES, ITEM_TYPES, RARITIES
from .monsters import ALIGNMENTS, CONDITIONS, CREATURE_TYPES, DAMAGE_TYPES, SENSES, SIZES, SPEED_MODES
from .spells import SPELL_SCHEMA
from .statblock import ABILITIES, BLOCK_ORDER

S = "https://json-schema.org/draft/2020-12/schema"
INT = {"type": "integer"}
NINT = {"type": ["integer", "null"]}
NNUM = {"type": ["number", "null"]}
STR = {"type": "string", "minLength": 1}
NSTR = {"type": ["string", "null"]}
BOOL = {"type": "boolean"}


def obj(props: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props) if required is None else required,
        "properties": props,
    }


def arr(items: dict, **kw) -> dict:
    return {"type": "array", "items": items, **kw}


def schema(key: str, en: str, fr: str, filters: list[dict], data: dict) -> dict:
    return {"$schema": S, "$id": f"rpg-rules:dnd5e-srd-5.2.1:{key}", "title": key,
            "x-label": {"en": en, "fr": fr}, "x-filters": filters} | data


def f(name: str, field: str, kind: str, op: str = "eq") -> dict:
    """Filtre déclaré : paramètre d'API, chemin dans `data`, type de valeur, opérateur."""
    return {"name": name, "field": field, "type": kind, "op": op}


COST = {"type": ["object", "null"], "additionalProperties": False, "required": ["amount", "unit", "cp"],
        "properties": {"amount": {"type": "number"}, "unit": {"enum": ["cp", "sp", "ep", "gp", "pp"]}, "cp": {"type": "number"}}}
ABILITY_SCORE = obj({"score": INT, "mod": INT, "save": INT})
SLUG = {"type": "string", "pattern": r"^[a-z0-9]+(-[a-z0-9]+)*$"}
FEATURE_REF = obj({"level": {"type": "integer", "minimum": 1, "maximum": 20}, "feature_id": SLUG})

MONSTER = schema(
    "monster", "Monster", "Monstre",
    [f("cr_min", "cr_value", "number", "gte"), f("cr_max", "cr_value", "number", "lte"),
     f("size", "size", "string", "contains"), f("creature_type", "creature_type", "string")],
    obj({
        "size": arr({"enum": SIZES}, minItems=1),
        "creature_type": {"enum": CREATURE_TYPES},
        "creature_types": arr({"enum": CREATURE_TYPES}, minItems=1),
        "type_tags": arr(STR),
        "swarm_of_size": {"enum": SIZES + [None]},
        "alignment": {"enum": ALIGNMENTS},
        "ac": {"type": "integer", "minimum": 1},
        "initiative": obj({"mod": INT, "score": INT}),
        "hp": obj({"average": {"type": "integer", "minimum": 1}, "formula": {"type": "string", "pattern": r"^\d+d\d+( [+-] \d+)?$"}}),
        "speed": obj({m: NINT for m in SPEED_MODES} | {"hover": BOOL, "choice": {
            "type": ["object", "null"], "additionalProperties": False, "required": ["modes", "speed"],
            "description": "Vitesse au choix du MJ entre plusieurs modes (Swarm of Insects : Climb or Fly 20 ft.).",
            "properties": {"modes": arr({"enum": SPEED_MODES}, minItems=2), "speed": INT}}}),
        "abilities": obj({a: ABILITY_SCORE for a in ABILITIES}),
        "skills": {"type": "object", "additionalProperties": INT},
        "damage_resistances": arr({"enum": DAMAGE_TYPES}),
        "damage_vulnerabilities": arr({"enum": DAMAGE_TYPES}),
        "damage_immunities": arr({"enum": DAMAGE_TYPES}),
        "condition_immunities": arr({"enum": CONDITIONS}),
        "senses": obj({s: NINT for s in SENSES} | {"passive_perception": INT}),
        "cr": {"type": "string", "pattern": r"^\d+(/\d+)?$"},
        "cr_value": {"type": "number", "minimum": 0},
        "xp": {"type": "integer", "minimum": 0},
        "xp_in_lair": NINT,
        "proficiency_bonus": {"type": "integer", "minimum": 2},
        "legendary_actions": {"type": ["object", "null"], "additionalProperties": False,
                              "required": ["uses", "uses_in_lair"], "properties": {"uses": INT, "uses_in_lair": NINT}},
        "action_counts": obj({b: INT for b in BLOCK_ORDER}),
    }),
)

MAGIC_ITEM = schema(
    "magic_item", "Magic Item", "Objet magique",
    [f("rarity", "rarities", "string", "contains"), f("attunement", "attunement", "boolean"), f("item_type", "item_type", "string")],
    obj({
        "item_type": {"enum": ITEM_TYPES},
        "rarity": {"enum": RARITIES + ["varies"]},
        "rarities": arr({"enum": RARITIES}),
        "attunement": BOOL,
        "attunement_classes": {"type": ["array", "null"], "items": {"enum": CLASSES}},
    }),
)

TAGGED = obj({"tags": arr({"enum": list(TAGS.values())})})
CONDITION = schema("condition", "Condition", "État", [], TAGGED)
GLOSSARY_TERM = schema("glossary_term", "Glossary Term", "Terme du glossaire", [f("tag", "tags", "string", "contains")], TAGGED)

PROGRESSION_ROW = obj({
    "level": {"type": "integer", "minimum": 1, "maximum": 20},
    "proficiency_bonus": {"type": "integer", "minimum": 2, "maximum": 6},
    "features": arr(SLUG),
    "columns": {
        "type": "object",
        "description": "Colonnes propres à la classe, valeurs neutres : entiers (distances en pieds, dé de barde en "
                       "nombre de faces), formules de dés « 1d8 », null si la case est vide.",
        "additionalProperties": {"type": ["integer", "string", "null"], "pattern": r"^\d+d\d+$"},
    },
    "spell_slots": {"type": ["array", "null"], "items": {"type": "integer", "minimum": 0}},
})
CLASS = schema(
    "class", "Class", "Classe", [f("primary_ability", "primary_abilities", "string", "contains")],
    obj({
        "hit_die": {"enum": [6, 8, 10, 12]},
        "primary_abilities": arr({"enum": CLASS_ABILITIES}, minItems=1),
        "saving_throws": arr({"enum": CLASS_ABILITIES}, minItems=2, maxItems=2),
        "skill_proficiencies": obj({"choose": {"type": "integer", "minimum": 1},
                                    "options": {"type": ["array", "null"], "items": STR}}),
        "weapon_proficiencies": arr({"enum": ["simple", "martial"]}),
        "armor_training": arr({"enum": ["light", "medium", "heavy", "shield"]}),
        "progression": arr(PROGRESSION_ROW, minItems=20, maxItems=20),
        "features": arr(FEATURE_REF, minItems=1),
        "subclasses": arr({"type": "string", "pattern": "^subclass/"}),
    }),
)
SUBCLASS = schema(
    "subclass", "Subclass", "Sous-classe", [f("class", "class_id", "string")],
    obj({"class_id": {"type": "string", "pattern": "^class/"}, "features": arr(FEATURE_REF, minItems=1)}),
)
SPECIES = schema(
    "species", "Species", "Espèce", [f("size", "size", "string", "contains")],
    obj({
        "creature_type": {"enum": CREATURE_TYPES},
        "size": arr({"enum": SIZES}, minItems=1),
        "speed": {"type": "integer", "minimum": 5},
        "trait_count": {"type": "integer", "minimum": 1},
        "darkvision_ft": {"type": ["integer", "null"], "minimum": 5},
    }),
)
BACKGROUND = schema(
    "background", "Background", "Historique", [],
    obj({
        "ability_scores": arr({"enum": CLASS_ABILITIES}, minItems=3, maxItems=3),
        "feat": {"type": "string", "pattern": "^feat/"},
        "skill_proficiencies": arr(STR, minItems=2, maxItems=2),
        "tool_proficiency_choice": BOOL,
    }),
)
FEAT = schema(
    "feat", "Feat", "Don", [f("category", "category", "string"), f("repeatable", "repeatable", "boolean")],
    obj({
        "category": {"enum": FEAT_CATEGORIES},
        "prerequisite_level": NINT,
        "has_prerequisite": BOOL,
        "repeatable": BOOL,
    }),
)

PROPERTY = obj({"key": STR, "range": {"type": ["object", "null"], "additionalProperties": False,
                                       "required": ["normal", "long"], "properties": {"normal": INT, "long": INT}},
                "ammunition": NSTR, "dice": NSTR, "condition": NSTR})
_EQ_COMMON = {"category": {"enum": EQUIPMENT_CATEGORIES}, "cost": COST}
EQUIPMENT = schema(
    "equipment", "Equipment", "Équipement",
    [f("category", "category", "string"), f("weapon_category", "weapon_category", "string"),
     f("armor_category", "armor_category", "string")],
    {
        "type": "object",
        "required": ["category", "cost"],
        "properties": _EQ_COMMON,
        "oneOf": [
            obj(_EQ_COMMON | {
                "category": {"const": "weapon"},
                "weapon_category": {"enum": ["simple", "martial"]},
                "weapon_type": {"enum": ["melee", "ranged"]},
                "damage": obj({"dice": {"type": "string", "pattern": r"^\d+(d\d+)?$"},
                               "type": {"enum": ["bludgeoning", "piercing", "slashing"]}}),
                "properties": arr(PROPERTY),
                "mastery": NSTR,
                "weight_lb": NNUM,
            }),
            obj(_EQ_COMMON | {
                "category": {"const": "armor"},
                "armor_category": {"enum": ["light", "medium", "heavy", "shield"]},
                "ac": obj({"base": NINT, "bonus": NINT, "add_dex": BOOL, "dex_max": NINT}),
                "strength_requirement": NINT,
                "stealth_disadvantage": BOOL,
                "weight_lb": NNUM,
            }),
            obj(_EQ_COMMON | {
                "category": {"const": "tool"},
                "tool_category": {"enum": ["artisan", "other"]},
                "ability": arr({"enum": CLASS_ABILITIES}, minItems=1),
                "weight_lb": NNUM,
            }),
            obj(_EQ_COMMON | {"category": {"const": "adventuring_gear"}, "weight_lb": NNUM}),
            obj(_EQ_COMMON | {"category": {"const": "ammunition"}, "weight_lb": NNUM, "amount": INT, "storage": STR}),
            obj(_EQ_COMMON | {"category": {"const": "mount"}, "carrying_capacity_lb": {"type": "number"}}),
            obj(_EQ_COMMON | {"category": {"const": "tack_and_vehicle"}, "weight_lb": NNUM}),
            obj(_EQ_COMMON | {
                "category": {"const": "ship"}, "speed_mph": {"type": "number"}, "crew": INT, "passengers": NINT,
                "cargo_tons": NNUM, "ac": INT, "hp": INT, "damage_threshold": NINT,
            }),
        ],
    },
)

SCHEMAS: dict[str, dict] = {
    "spell": SPELL_SCHEMA,
    "monster": MONSTER,
    "magic_item": MAGIC_ITEM,
    "condition": CONDITION,
    "glossary_term": GLOSSARY_TERM,
    "class": CLASS,
    "subclass": SUBCLASS,
    "species": SPECIES,
    "background": BACKGROUND,
    "feat": FEAT,
    "equipment": EQUIPMENT,
}
