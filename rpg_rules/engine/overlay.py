"""Surcouches d'un paquet scellé : traductions validées par le gardien (lot 7, RM-27 à RM-29) et règles maison
d'un univers (lot 8, RM-26), y compris le réglage d'un paramètre du système (CDC Zones d'effet, ZE-7).

Le paquet publié n'est jamais modifié. Une surcouche remplace ou ajoute des recettes dans une copie, avec le même
format et les mêmes contrôles que les recettes du paquet : seules les briques que le paquet sait exécuter sont
acceptées. Le moteur de résolution ne voit qu'un paquet effectif ; il ne sait pas d'où vient chaque recette.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .conditions import ConditionBook
from .package import Included, Stacking, Text, canonical, check_bricks

TARGET = re.compile(r"^(condition|activity|spell|monster|parameter)/[a-z0-9]+(?:[_-][a-z0-9]+)*(?:/[a-z0-9]+(?:[_-][a-z0-9]+)*)?$")
MAX_RECIPE_BYTES = 64*1024
# Paramètres de briques qui désignent d'autres règles et doivent exister dans le paquet effectif.
CONDITION_LISTS = ("conditions",)
# Paramètres d'un système qu'une règle maison peut régler (`parameter/<slug>`, mode `replace`, recette `{"value": …}`).
# Un paramètre n'est réglable que si le paquet effectif porte une valeur à ce chemin : un paquet sans zones (1.0.0,
# 1.1.0) refuse donc `parameter/zones-coverage-threshold`. Le paquet scellé n'est jamais modifié (RM-4).
PARAMETERS = {
    "zones-coverage-threshold": {"path": ("zones", "coverage_threshold"), "type": "number", "min_exclusive": 0, "max": 1},
    "distances-diagonal-method": {"path": ("distances", "diagonal_method"), "type": "enum",
                                  "values": ("equal", "alternate", "euclidean")},
    "distances-difficult-terrain-multiplier": {"path": ("distances", "difficult_terrain_multiplier"), "type": "number",
                                               "min_exclusive": 0, "max": 10},
    # Variantes de critiques (CDC Jets en un clic, JU-13), paquet 1.11.0.
    "critical-damage": {"path": ("critical", "damage"), "type": "enum", "values": ("double_dice", "max_plus_roll")},
    "critical-fumble-effect": {"path": ("critical", "fumble_effect"), "type": "enum",
                               "values": ("none", "gm_choice", "drop_weapon")},
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Brick(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    brick: str


class ConditionBody(Strict):
    """Partie mécanique d'une recette d'état (RM-7), sans statut ni historique : c'est ce que l'agent propose."""
    stacking: Stacking
    includes: list[Included] = Field(default_factory=list, max_length=10)
    effects: list[Brick] = Field(default_factory=list, max_length=40)
    end_triggers: list[Brick] = Field(default_factory=list, max_length=20)
    gm_notes: Text | None = None


class Pace(Strict):
    feet_per_minute: int = Field(ge=1, le=100000)
    miles_per_hour: int | float = Field(gt=0, le=1000)
    miles_per_day: int | float = Field(gt=0, le=10000)


class ActivityBody(Strict):
    """Durée d'une activité hors combat (RM-22) : durée fixe, durée par variante, ou rythmes de voyage."""
    seconds: int | None = Field(None, ge=0, le=10**7)
    variants: dict[str, int] | None = Field(None, max_length=20)
    paces: dict[str, Pace] | None = Field(None, max_length=10)
    rules: list[str] = Field(default_factory=list, max_length=10)


class Dice(Strict):
    count: int = Field(ge=1, le=100)
    faces: Literal[4, 6, 8, 10, 12, 20, 100]


class Roll(Strict):
    brick: Literal["damage.roll", "healing.roll"]
    dice: Dice | None = None
    bonus: int = Field(0, ge=-100, le=1000)
    damage_type: str | None = Field(None, max_length=40)


class Check(Strict):
    test: Literal["attack_roll", "saving_throw"]
    bonus: int | None = Field(None, ge=-20, le=50)
    ability: Literal["str", "dex", "con", "int", "wis", "cha"] | None = None
    dc: int | None = Field(None, ge=1, le=40)
    on_success: Literal["half", "none"] | None = None


class Reach(Strict):
    kind: Literal["reach", "feet", "self"]
    feet: int | None = Field(None, ge=0, le=100000)
    long_feet: int | None = Field(None, ge=0, le=100000)
    reach_feet: int | None = Field(None, ge=0, le=1000)


class Area(Strict):
    shape: str = Field(max_length=40)
    size_feet: int = Field(ge=1, le=10000)
    width_feet: int | None = Field(None, ge=1, le=1000)


class Usage(Strict):
    brick: Literal["usage.limit"]
    kind: Literal["recharge", "per_day"]
    die: Dice | None = None
    min: int | None = Field(None, ge=1, le=100)
    uses: int | None = Field(None, ge=1, le=100)


class Count(Strict):
    count: int = Field(ge=1, le=100)


class MonsterActionBody(Strict):
    """Partie mécanique d'une action de monstre (lot 5) ; nom, source et texte restent ceux du paquet."""
    check: Check | None = None
    targets: Count | None = None
    range: Reach | None = None
    area: Area | None = None
    usage: Usage | None = None
    restriction: str | None = Field(None, max_length=400)
    on_hit: list[Roll] = Field(default_factory=list, max_length=10)
    on_failure: list[Roll] = Field(default_factory=list, max_length=10)
    healing: list[Roll] = Field(default_factory=list, max_length=10)
    gm_notes: Text | None = None


class SpellCheck(Strict):
    """DD et bonus d'attaque viennent de la fiche du lanceur (lot 4) : la recette ne porte que leur marqueur."""
    test: Literal["attack_roll", "saving_throw"]
    bonus: Literal["spell_attack"] | None = None
    kind: Literal["melee", "ranged"] | None = None
    ability: Literal["str", "dex", "con", "int", "wis", "cha"] | None = None
    dc: Literal["spell_save_dc"] | None = None
    on_success: Literal["half", "none"] | None = None


class SpellRoll(Strict):
    brick: Literal["damage.roll", "healing.roll"]
    dice: Dice
    bonus: int | Literal["spellcasting_modifier"] = 0
    damage_type: str | None = Field(None, max_length=40)


class SpellTargets(Strict):
    count: int = Field(ge=1, le=100)
    creature_type: str | None = Field(None, max_length=40)


class SpellRange(Strict):
    kind: Literal["feet", "self", "touch"]
    feet: int | None = Field(None, ge=0, le=100000)


class SpellArea(Area):
    height_feet: int | None = Field(None, ge=1, le=10000)


class ExtraDice(Strict):
    count: int = Field(ge=1, le=100)
    faces: Literal[4, 6, 8, 10, 12, 20, 100]
    part: int = Field(ge=0, le=9)


class HigherLevels(Strict):
    base_level: int = Field(ge=1, le=9)
    applies_to: Literal["on_hit", "on_failure", "healing"] | None = None
    dice_per_level: list[ExtraDice] | None = Field(None, min_length=1, max_length=5)
    targets_per_level: int | None = Field(None, ge=1, le=10)


class CantripUpgrade(Strict):
    applies_to: Literal["on_hit", "on_failure"]
    part: int = Field(ge=0, le=9)
    dice_by_level: dict[Literal["1", "5", "11", "17"], int]


class SpellCondition(Strict):
    brick: Literal["effect.apply_condition"]
    condition: str = Field(max_length=100)
    end_triggers: list[Brick] = Field(default_factory=list, max_length=5)


class SpellBody(Strict):
    """Partie mécanique d'un sort (lot 4) ; fiche du sort (`spell`), nom et texte restent ceux du paquet."""
    check: SpellCheck | None = None
    targets: SpellTargets | None = None
    range: SpellRange | None = None
    area: SpellArea | None = None
    ignores_cover: bool | None = None
    on_hit: list[SpellRoll] = Field(default_factory=list, max_length=10)
    on_failure: list[SpellRoll] = Field(default_factory=list, max_length=10)
    healing: list[SpellRoll] = Field(default_factory=list, max_length=10)
    on_failure_conditions: list[SpellCondition] = Field(default_factory=list, max_length=5)
    higher_levels: HigherLevels | None = None
    cantrip_upgrade: CantripUpgrade | None = None
    gm_notes: list[str] | None = Field(None, max_length=10)


# Champs descriptifs d'une recette du paquet : jamais proposés, toujours repris de la base.
DESCRIPTIVE = ("activation", "name", "source", "text_ref", "spell")
PROVENANCE = ("status", "author", "validator", "history", "house_rule", "unparsed")


def check_monster_action(package, body):
    check = body.get("check")
    if check is None:
        raise ValueError("A monster action needs a check")
    if check["test"] == "attack_roll" and (check.get("bonus") is None or {"ability", "dc", "on_success"} & set(check)):
        raise ValueError("An attack needs a bonus only")
    if check["test"] == "saving_throw" and (check.get("bonus") is not None or not {"ability", "dc", "on_success"} <= set(check)):
        raise ValueError("A saving throw needs ability, dc and on_success")
    if check["test"] == "attack_roll" and body["on_failure"] or check["test"] == "saving_throw" and body["on_hit"]:
        raise ValueError("Damage does not match the check")
    rolls = body["on_hit"] + body["on_failure"]
    if any(r["brick"] != "damage.roll" or r.get("damage_type") not in package["damage"]["types"] for r in rolls) \
            or any(r["brick"] != "healing.roll" or "damage_type" in r for r in body["healing"]):
        raise ValueError("Invalid damage or healing roll")
    if "area" in body and body["area"]["shape"] not in package["zones"]["shapes"]:
        raise ValueError("Unknown area shape")
    usage = body.get("usage")
    if usage and (usage["kind"] == "recharge") != ("die" in usage and "min" in usage) or usage and (usage["kind"] == "per_day") != ("uses" in usage):
        raise ValueError("Invalid usage")
    executable(package, list(nested_bricks(body)))


def check_spell(package, target, body):
    """Une recette de sort doit être exécutable telle quelle par le noyau `cast_spell` du paquet (RM-12, RM-15)."""
    spell = (current(package, target) or {}).get("spell")
    if spell is None:
        raise ValueError("Unknown spell")
    check = body.get("check")
    if check and check["test"] == "attack_roll" and (check.get("bonus") is None or {"ability", "dc", "on_success"} & set(check)):
        raise ValueError("A spell attack needs the spell_attack bonus only")
    if check and check["test"] == "saving_throw" and ({"bonus", "kind"} & set(check) or not {"ability", "dc", "on_success"} <= set(check)):
        raise ValueError("A saving throw needs ability, dc and on_success")
    test = check and check["test"]
    if body["on_hit"] and test != "attack_roll" or (body["on_failure"] or body["on_failure_conditions"]) and test != "saving_throw":
        raise ValueError("Effects do not match the check")
    if not (body["on_hit"] or body["on_failure"] or body["healing"] or body["on_failure_conditions"]):
        raise ValueError("A spell recipe needs at least one effect")
    rolls = body["on_hit"] + body["on_failure"]
    if any(r["brick"] != "damage.roll" or r.get("damage_type") not in package["damage"]["types"] or r["bonus"] == "spellcasting_modifier"
           for r in rolls) or any(r["brick"] != "healing.roll" or "damage_type" in r for r in body["healing"]):
        raise ValueError("Invalid damage or healing roll")
    if "area" in body and body["area"]["shape"] not in package["zones"]["shapes"]:
        raise ValueError("Unknown area shape")
    if "range" in body and (body["range"]["kind"] == "feet") != ("feet" in body["range"]):
        raise ValueError("Invalid range")
    if any(b["condition"] not in package.get("conditions", {}) for b in body["on_failure_conditions"]):
        raise ValueError("Recipe cites an unknown condition")
    book = ConditionBook(package)
    for brick in body["on_failure_conditions"]:
        check_bricks(brick["end_triggers"], "end_trigger")
        for trigger in brick["end_triggers"]:
            # Le DD vient de la fiche au lancement : une valeur quelconque suffit pour contrôler le déclencheur.
            book.trigger({**trigger, **({"dc": 10} if trigger.get("dc") == "spell_save_dc" else {})})
    higher = body.get("higher_levels")
    if higher:
        dice, extra = "dice_per_level" in higher, "targets_per_level" in higher
        if dice == extra or dice != ("applies_to" in higher) or higher["base_level"] != max(spell["level"], 1):
            raise ValueError("Invalid higher_levels")
        if dice and any(e["part"] >= len(body[higher["applies_to"]]) for e in higher["dice_per_level"]):
            raise ValueError("higher_levels points to a missing roll")
        if extra and "targets" not in body:
            raise ValueError("higher_levels adds targets to a spell without targets")
    upgrade = body.get("cantrip_upgrade")
    if upgrade and (spell["level"] != 0 or "1" not in upgrade["dice_by_level"] or upgrade["part"] >= len(body[upgrade["applies_to"]])
                    or any(not 1 <= n <= 10 for n in upgrade["dice_by_level"].values())):
        raise ValueError("Invalid cantrip_upgrade")
    if higher and spell["level"] == 0:
        raise ValueError("A cantrip scales with cantrip_upgrade")
    executable(package, list(nested_bricks(body)))


class HouseRule(Strict):
    """Règle maison transmise par la table dans `context.house_rules` (stockée et validée dans rpg-codex)."""
    id: str = Field(min_length=1, max_length=200)
    universe: str = Field(min_length=1, max_length=200)
    target: str = Field(min_length=1, max_length=200)
    mode: Literal["replace", "add", "extend"]
    recipe: dict
    status: Literal["text_only", "proposed", "validated", "rejected"]
    validator: str | None = Field(None, max_length=200)
    validated_at: str | None = Field(None, max_length=40)
    revision: int | None = Field(None, ge=0)
    title: Text | None = None
    text: Text | None = None


def kind_of(target):
    if not isinstance(target, str) or not TARGET.fullmatch(target):
        raise ValueError("Invalid rule target")
    return target.split("/", 1)[0]


def parameter_spec(target):
    return PARAMETERS.get(target.split("/", 1)[1]) if kind_of(target) == "parameter" else None


def parameters(package):
    """Paramètres réglables par règle maison dans ce paquet, avec leur valeur de base (publiés par le catalogue)."""
    out = {}
    for slug, spec in sorted(PARAMETERS.items()):
        found = section(package, "parameter/" + slug)
        if found is not None:
            bounds = ({"values": list(spec["values"])} if spec["type"] == "enum"
                      else {"min_exclusive": spec["min_exclusive"], "max": spec["max"]})
            out[slug] = {"target": "parameter/" + slug, "path": ".".join(spec["path"]), "type": spec["type"],
                         **bounds, "value": found[0][found[1]]}
    return out


def section(package, target):
    """(conteneur, clé) d'une cible dans le paquet, ou None si ce paquet ne sait pas exécuter ce type de règle."""
    kind = kind_of(target)
    if kind == "parameter":
        spec = parameter_spec(target)
        container = package
        for key in spec["path"][:-1] if spec else ():
            container = container.get(key)
            if not isinstance(container, dict):
                return None
        return (container, spec["path"][-1]) if spec and spec["path"][-1] in container else None
    if kind == "condition":
        return (package["conditions"], target) if "conditions" in package else None
    if kind == "activity":
        activities = (package.get("time") or {}).get("activities")
        return (activities, target.split("/", 1)[1]) if activities is not None else None
    # Sorts (lot 4) et actions de monstres (lot 5) : recettes du paquet, quand il en a pour ce type de règle.
    recipes = package.get("recipes") or {}
    return (recipes, target) if any(key.startswith(kind + "/") for key in recipes) else None


def current(package, target):
    place = section(package, target)
    return None if place is None else place[0].get(place[1])


def status(package, target):
    entry = current(package, target)
    return entry.get("status", "text_only") if isinstance(entry, dict) else "text_only"


def nested_bricks(value):
    if isinstance(value, dict):
        if "brick" in value:
            yield value
        for item in value.values():
            yield from nested_bricks(item)
    elif isinstance(value, list):
        for item in value:
            yield from nested_bricks(item)


def executable(package, bricks):
    allowed = set(package["bricks"]["executable"])
    unknown = sorted({b["brick"] for b in bricks if not isinstance(b.get("brick"), str) or b["brick"] not in allowed})
    if unknown:
        raise ValueError("Brick not executable by this package: " + ", ".join(map(str, unknown)))


def check_parameter(target, recipe):
    """Valeur d'un paramètre réglé par règle maison : un nombre fini dans les bornes déclarées, ou une des valeurs
    permises d'un choix, rien d'autre."""
    spec = parameter_spec(target)
    value = recipe.get("value")
    if spec["type"] == "enum":
        if set(recipe) != {"value"} or not isinstance(value, str) or value not in spec["values"]:
            raise ValueError("Invalid parameter value")
        return {"value": value}
    if set(recipe) != {"value"} or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
            or not spec["min_exclusive"] < value <= spec["max"]:
        raise ValueError("Invalid parameter value")
    return {"value": float(value)}


def check_recipe(package, target, recipe):
    """Contrôle la partie mécanique proposée pour une cible et la renvoie sous forme canonique.

    Mêmes exigences que pour le paquet scellé (RM-26 : « la même traduction en briques »). Une recette invalide lève
    ValueError (422 côté REST, `validation_error` côté MCP) ; elle n'est jamais enregistrée ni exécutée."""
    if not isinstance(recipe, dict) or len(canonical(recipe)) > MAX_RECIPE_BYTES:
        raise ValueError("Invalid recipe")
    if section(package, target) is None:
        raise ValueError("This package cannot execute this kind of rule")
    kind = kind_of(target)
    try:
        if kind == "condition":
            body = ConditionBody.model_validate(recipe).model_dump(exclude_none=True)
            check_bricks(body["effects"] + body["stacking"]["at_max"], "effect")
            check_bricks(body["end_triggers"], "end_trigger")
            if (body["stacking"]["mode"] == "levels") != ("max" in body["stacking"]):
                raise ValueError("Inconsistent stacking")
            book = ConditionBook(package)
            for trigger in body["end_triggers"]:
                book.trigger(trigger)
            executable(package, body["effects"] + body["stacking"]["at_max"] + body["end_triggers"])
        elif kind == "activity":
            body = ActivityBody.model_validate(recipe).model_dump(exclude_none=True)
            if sum(k in body for k in ("seconds", "variants", "paces")) != 1:
                raise ValueError("Give exactly one of seconds, variants or paces")
            if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in body.get("variants", {}).values()):
                raise ValueError("Invalid variant duration")
            if any(not ref.startswith("rule:") or ref[5:] not in package["rules"] for ref in body["rules"]):
                raise ValueError("Unknown rule reference")
        elif kind == "parameter":
            body = check_parameter(target, recipe)
        elif kind == "monster":
            body = MonsterActionBody.model_validate({k: v for k, v in recipe.items() if k not in DESCRIPTIVE}).model_dump(exclude_none=True)
            check_monster_action(package, body)
        else:
            body = SpellBody.model_validate({k: v for k, v in recipe.items() if k not in DESCRIPTIVE}).model_dump(exclude_none=True)
            check_spell(package, target, body)
    except ValidationError as exc:
        raise ValueError("Invalid recipe") from exc
    return body


def provenance(entry, status, author, validator, date, version):
    history = list((entry if isinstance(entry, dict) else {}).get("history", []))
    history.append({"status": status, "by": validator or author, "date": date, "version": version})
    return {"status": status, "author": author, "validator": validator, "history": history}


def place(package, target, body, meta):
    """Écrit une recette dans une copie du paquet, en ne copiant que les conteneurs touchés."""
    kind = kind_of(target)
    if kind == "parameter":
        # Valeur seule : la provenance d'un paramètre réglé est portée par `catalog.house_rules`.
        *parents, key = parameter_spec(target)["path"]
        container = package
        for name in parents:
            container[name] = dict(container[name])
            container = container[name]
        container[key] = body["value"]
    elif kind == "condition":
        package["conditions"] = dict(package["conditions"])
        package["conditions"][target] = {**body, **meta}
        package["encoded_conditions"] = sorted(k for k, r in package["conditions"].items() if r["status"] == "validated")
    elif kind == "activity":
        time = dict(package["time"])
        time["activities"] = dict(time["activities"])
        time["activities"][target.split("/", 1)[1]] = {**body, **meta}
        package["time"] = time
    else:
        package["recipes"] = dict(package["recipes"])
        base = package["recipes"].get(target) or {}
        package["recipes"][target] = {**{k: base[k] for k in DESCRIPTIVE if k in base}, **body, **meta}


def check_references(package, targets):
    """Les états inclus et les états cités par les briques doivent exister dans le paquet effectif."""
    known = set(package.get("conditions", {}))
    for target in targets:
        entry = current(package, target)
        if kind_of(target) != "condition" or entry is None:
            continue
        cited = {i["condition"] for i in entry.get("includes", [])}
        cited |= {c for b in nested_bricks(entry.get("effects", [])) for key in CONDITION_LISTS for c in b.get(key, [])}
        if not cited <= known:
            raise ValueError("Recipe cites an unknown condition")


def with_translations(package, layer, revision):
    """Paquet effectif = paquet scellé + traductions validées (révision `revision` de la file).

    La version devient `<version>+tr.<révision>` et le sha256 couvre le contenu effectif : même version, même
    contenu, même réponse (RM-4). Sans traduction validée, le paquet est renvoyé tel quel."""
    if not revision:
        return package
    effective = dict(package)
    applied = []
    for target, item in sorted(layer.items()):
        found = section(effective, target)
        if kind_of(target) == "parameter" or found is None or found[1] not in found[0]:
            continue  # paramètre (réglé par règle maison seulement) ou cible absente de cette version du paquet : la traduction ne s'y applique pas
        try:
            body = check_recipe(effective, target, item["recipe"])
            candidate = dict(effective)
            place(candidate, target, body, provenance(found[0][found[1]], "validated", item["author"], item["validator"],
                                                      item["date"], f"{package['version']}+tr.{item['revision']}"))
            check_references(candidate, [target])
        except ValueError:
            continue  # recette validée pour une autre version du paquet, inexécutable par celle-ci : la base reste
        effective = candidate
        applied.append(target)
    effective["version"] = f"{package['version']}+tr.{revision}"
    effective["translations"] = {"base_version": package["version"], "base_sha256": package["sha256"],
                                 "revision": revision, "targets": applied}
    effective["sha256"] = hashlib.sha256(canonical({k: v for k, v in effective.items() if k != "sha256"})).hexdigest()
    return effective


def merge(base, extra):
    """Mode `extend` : les listes s'ajoutent à celles de la recette de base, les autres champs la complètent."""
    out = dict(base)
    for key, value in extra.items():
        out[key] = out.get(key, []) + value if isinstance(value, list) and isinstance(out.get(key), list) else value
    return out


def with_house_rules(package, raw_rules):
    """Applique les règles maison validées d'un univers pour cette requête seulement (RM-2, RM-26).

    Renvoie (paquet, règles appliquées, notes). Une règle maison non validée n'est pas exécutée : la recette de base
    reste en vigueur et une note `house_rule_not_validated` le signale au MJ (RM-27)."""
    if not raw_rules:
        return package, [], []
    try:
        rules = [HouseRule.model_validate(rule) for rule in raw_rules]
    except ValidationError as exc:
        raise ValueError("Invalid house rule") from exc
    if len({r.id for r in rules}) != len(rules) or len({r.universe for r in rules}) > 1:
        raise ValueError("House rules must have distinct ids and belong to one universe")
    validated = [r for r in rules if r.status == "validated"]
    if len({r.target for r in validated}) != len(validated):
        raise ValueError("Two validated house rules target the same rule")
    effective, applied = dict(package), []
    notes = [{"code": "house_rule_not_validated", "house_rule": r.id, "target": r.target, "status": r.status}
             for r in rules if r.status != "validated"]
    for rule in sorted(validated, key=lambda r: r.target):
        found = section(effective, rule.target)
        if found is None:
            raise ValueError("This package cannot execute this kind of rule")
        base = found[0].get(found[1])
        if kind_of(rule.target) == "parameter" and rule.mode != "replace":
            raise ValueError("A parameter house rule replaces the base value")
        if rule.mode == "add" and base is not None or rule.mode != "add" and base is None:
            raise ValueError("House rule mode does not match the base rule")
        if rule.mode == "add" and kind_of(rule.target) not in ("condition", "activity"):
            raise ValueError("Only conditions and activities can be added by a house rule")
        recipe = rule.recipe
        if rule.mode == "extend":
            recipe = merge({k: v for k, v in base.items() if k not in PROVENANCE + DESCRIPTIVE}, recipe)
        body = check_recipe(effective, rule.target, recipe)
        meta = provenance(base, "validated", f"house_rule:{rule.id}", rule.validator or "gm", (rule.validated_at or "")[:10],
                          package["version"])
        meta["house_rule"] = {"id": rule.id, "universe": rule.universe, "mode": rule.mode}
        place(effective, rule.target, body, meta)
        applied.append({"id": rule.id, "universe": rule.universe, "target": rule.target, "mode": rule.mode,
                        "revision": rule.revision, "sha256": hashlib.sha256(canonical(rule.model_dump(mode="json"))).hexdigest()})
    check_references(effective, [a["target"] for a in applied])
    return effective, applied, notes
