"""Moteur de règles, lots 3 et 5 : dégâts, soins, défenses, zones d'effet, recettes de monstres, usages limités, langues."""
import asyncio
import copy
import json
from statistics import median
from time import perf_counter

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine import Engine
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.monster_rules import parse_action, parse_languages, parse_usage
from rpg_rules.ingest.resolution_package import build_package
from .test_core_api import EDITION, client, repo, service_db
from .test_resolution import PACKAGE_1_2_0, PACKAGE_1_3_0, PACKAGE_1_10_0, creature, resolve

BREATH = "monster/adult-red-dragon/fire-breath"
REND = "monster/adult-red-dragon/rend"


def ctx(*creatures, **extra):
    return {"phase": "combat", "round": 3, "grid": {"distance_per_cell": 5, "unit": "ft"}, "creatures": list(creatures), **extra}


def placed(cid, x, y, **extra):
    return {**creature(cid), "position": {"x": x, "y": y}, **extra}


DRAGON = {"id": "dragon", "stat_block": "monster/adult-red-dragon", "position": {"x": 0, "y": 0}}
PARTY = [placed("pc-1", 5, 1, save_proficiencies=["dex"], damage_resistances=["fire"], hit_points={"current": 30, "max": 40, "temp": 5}),
         placed("pc-2", 7, 0, abilities={"str": 10, "dex": 10, "con": 12, "int": 8, "wis": 13, "cha": 16}),
         {"id": "imp", "stat_block": "monster/imp", "position": {"x": 6, "y": 2}},
         placed("pc-far", 20, 20),
         {"id": "troll", "stat_block": "monster/troll", "position": {"x": 9, "y": 2}, "damage_vulnerabilities": ["fire"]}]
BREATH_ACTION = {"kind": "recipe", "recipe": BREATH, "user": "dragon", "area": {"origin": {"x": 3, "y": 1.5}, "direction": {"x": 1, "y": 0}}}
BREATH_BODY = {"context": ctx(DRAGON, *PARTY), "action": BREATH_ACTION}
BREATH_ROLLS = [{"id": "saving_throw:pc-1", "dice": [15]}, {"id": "saving_throw:pc-2", "dice": [3]}, {"id": "saving_throw:imp", "dice": [19]},
                {"id": "saving_throw:troll", "dice": [20]}, {"id": "damage:0", "total": 59}]


def by_brick(effects, brick):
    return {e["creature"]: e for e in effects if e["brick"] == brick}


def test_dragon_breath_cone_save_half_and_defenses(client):
    """Acceptation : cône + sauvegarde de Dex + dégâts, moitié si réussite, résistances et immunités appliquées."""
    first = resolve(client, BREATH_BODY)["data"]
    assert first["outcome"] == "roll_required" and first["catalog"] == {"version": "1.10.0", "sha256": PACKAGE_1_10_0}
    rolls = {r["id"]: r for r in first["rolls"]}
    assert set(rolls) == {"saving_throw:pc-1", "saving_throw:pc-2", "saving_throw:imp", "saving_throw:troll", "damage:0"}
    assert rolls["saving_throw:pc-1"]["target"] == {"kind": "dc", "value": 21} and rolls["saving_throw:pc-1"]["modifier"] == 2 + 2
    assert rolls["saving_throw:imp"]["modifier"] == 3 and rolls["saving_throw:imp"]["modifier_breakdown"][0]["source"] == "saving_throw:dex"
    assert rolls["damage:0"]["dice"] == {"count": 17, "faces": 6, "keep": "sum"} and rolls["damage:0"]["damage_type"] == "fire"
    assert "rule:saving_throw_damage" in rolls["saving_throw:pc-1"]["rules"]

    done = resolve(client, {**BREATH_BODY, "rolls": BREATH_ROLLS})["data"]
    assert done["outcome"] == "effects"
    zone = done["effects"][0]
    assert zone["brick"] == "outcome.zone" and zone["shape"] == "cone" and zone["size_feet"] == 60
    assert [t["creature"] for t in zone["touched"]] == ["pc-1", "pc-2", "imp", "troll"]
    saves = by_brick(done["effects"], "outcome.d20_test")
    assert [saves[c]["success"] for c in ("pc-1", "pc-2", "imp", "troll")] == [False, False, True, True]
    damage = by_brick(done["effects"], "outcome.damage")
    assert set(damage) == {"pc-1", "pc-2", "imp", "troll"}
    assert damage["pc-1"]["result"] == "full" and damage["pc-1"]["components"][0]["adjustments"] == ["resistance"]
    assert damage["pc-1"]["total"] == 29
    assert damage["pc-1"]["hit_points"] == {"before": {"current": 30, "max": 40, "temp": 5},
                                            "after": {"current": 6, "max": 40, "temp": 0}, "dropped_to_zero": False}
    assert damage["pc-2"]["total"] == 59 and damage["pc-2"]["components"][0]["adjustments"] == []
    assert damage["imp"]["result"] == "half" and damage["imp"]["components"][0]["after_check"] == 29
    assert damage["imp"]["total"] == 0 and damage["imp"]["components"][0]["adjustments"] == ["immunity"]
    assert damage["troll"]["result"] == "half" and damage["troll"]["total"] == 58
    assert damage["troll"]["components"][0]["adjustments"] == ["vulnerability"]
    [usage] = [e for e in done["effects"] if e["brick"] == "usage.consume"]
    assert usage["creature"] == "dragon" and usage["usage"]["kind"] == "recharge" and usage["usage"]["min"] == 5

    dice = [6]*17
    exact = resolve(client, {**BREATH_BODY, "rolls": BREATH_ROLLS[:-1] + [{"id": "damage:0", "dice": dice}]})["data"]
    assert by_brick(exact["effects"], "outcome.damage")["pc-2"]["total"] == 102
    answers = {json.dumps(resolve(client, copy.deepcopy({**BREATH_BODY, "rolls": BREATH_ROLLS})), sort_keys=True) for _ in range(3)}
    assert len(answers) == 1


def test_damage_only_requested_when_needed(client):
    """Tous les jets d'un coup ; plus de jet de dégâts si toutes les sauvegardes réussies n'infligent rien."""
    body = {"context": ctx(placed("pc-1", 0, 0), placed("pc-2", 1, 0)),
            "action": {"kind": "damage", "targets": ["pc-1", "pc-2"], "check": {"test": "saving_throw", "ability": "con", "dc": 13},
                       "damage": [{"dice": "2d8", "bonus": 1, "damage_type": "poison"}]}}
    assert {r["id"] for r in resolve(client, body)["data"]["rolls"]} == {"saving_throw:pc-1", "saving_throw:pc-2", "damage:0"}
    saved = resolve(client, {**body, "rolls": [{"id": "saving_throw:pc-1", "dice": [18]}, {"id": "saving_throw:pc-2", "dice": [15]}]})["data"]
    assert saved["outcome"] == "effects" and not by_brick(saved["effects"], "outcome.damage")
    one = resolve(client, {**body, "rolls": [{"id": "saving_throw:pc-1", "dice": [18]}, {"id": "saving_throw:pc-2", "dice": [2]}]})["data"]
    assert [r["id"] for r in one["rolls"]] == ["damage:0"]
    hit = resolve(client, {**body, "rolls": [{"id": "saving_throw:pc-1", "dice": [18]}, {"id": "saving_throw:pc-2", "dice": [2]},
                                             {"id": "damage:0", "dice": [3, 4]}]})["data"]
    assert list(by_brick(hit["effects"], "outcome.damage")) == ["pc-2"] and hit["effects"][-1]["total"] == 8


def test_monster_attack_round_trips_and_critical(client):
    """Jet d'attaque, puis dégâts : deux allers-retours (RM-5) ; un 20 naturel double les dés, pas le bonus."""
    target = placed("pc-1", 4, 0, armor_class=18)
    body = {"context": ctx(DRAGON, target), "action": {"kind": "recipe", "recipe": REND, "user": "dragon", "targets": ["pc-1"]}}
    [attack] = resolve(client, body)["data"]["rolls"]
    assert attack["id"] == "attack_roll:pc-1" and attack["modifier"] == 14 and attack["target"] == {"kind": "ac", "value": 18, "creature": "pc-1"}
    miss = resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [3]}]})["data"]
    assert miss["outcome"] == "effects" and not by_brick(miss["effects"], "outcome.damage")
    hit = resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [10]}]})["data"]
    assert [(r["id"], r["dice"]["count"], r["dice"]["faces"]) for r in hit["rolls"]] == [("damage:pc-1:0", 1, 10), ("damage:pc-1:1", 2, 4)]
    crit = resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [20]}]})["data"]
    assert [r["dice"]["count"] for r in crit["rolls"]] == [2, 4]
    rolls = [{"id": "attack_roll:pc-1", "dice": [20]}, {"id": "damage:pc-1:0", "dice": [7, 3]}, {"id": "damage:pc-1:1", "dice": [1, 2, 3, 4]}]
    done = resolve(client, {**body, "rolls": rolls})["data"]
    damage = by_brick(done["effects"], "outcome.damage")["pc-1"]
    assert damage["critical"] is True and damage["total"] == (7 + 3 + 8) + (1 + 2 + 3 + 4)
    assert "rule:critical_hits" in damage["rules"]
    resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [10]}, {"id": "damage:pc-1:0", "dice": [7, 3]}]}, status=422)
    resolve(client, {**body, "action": {**body["action"], "targets": ["pc-1", "dragon"]}}, status=422)


def test_recharge_roll_described_never_rolled(client):
    body = {"context": ctx(DRAGON), "action": {"kind": "recharge", "user": "dragon", "recipes": [BREATH]}}
    [roll] = resolve(client, body)["data"]["rolls"]
    assert roll["id"] == f"recharge:dragon:{BREATH}" and roll["dice"] == {"count": 1, "faces": 6, "keep": "sum"}
    assert roll["usage"]["min"] == 5 and roll["rules"] == ["rule:limited_usage"]
    for die, recharged in ((4, False), (5, True), (6, True)):
        [effect] = resolve(client, {**body, "rolls": [{"id": roll["id"], "dice": [die]}]})["data"]["effects"]
        assert effect["brick"] == "usage.recharge" and effect["recharged"] is recharged
    resolve(client, {**body, "action": {**body["action"], "recipes": [REND]}}, status=422)
    resolve(client, {**body, "action": {**body["action"], "recipes": ["monster/young-red-dragon/fire-breath"]}}, status=422)
    resolve(client, {**body, "rolls": [{"id": roll["id"], "dice": [7]}]}, status=422)


SHAPES = {
    "sphere": ({"shape": "sphere", "size_feet": 10, "origin": {"x": 10, "y": 10}}, {"in-1", "in-2", "edge-big"}),
    "cylinder": ({"shape": "cylinder", "size_feet": 10, "origin": {"x": 10, "y": 10}}, {"in-1", "in-2", "edge-big"}),
    "cone": ({"shape": "cone", "size_feet": 15, "origin": {"x": 10, "y": 10.5}, "direction": {"x": 1, "y": 0}}, {"in-1", "cone-tip"}),
    "line": ({"shape": "line", "size_feet": 30, "width_feet": 5, "origin": {"x": 10, "y": 10.5}, "direction": {"x": 1, "y": 0}}, {"in-1", "cone-tip", "line-end"}),
    "cube": ({"shape": "cube", "size_feet": 10, "origin": {"x": 10, "y": 10}, "direction": {"x": 0, "y": -1}}, {"in-2"}),
}
POSITIONS = [placed("in-1", 10, 10), placed("in-2", 9, 8), placed("cone-tip", 12, 10), placed("line-end", 15, 10),
             placed("out", 13, 13), {**placed("edge-big", 7, 10), "size_cells": 2}, {"id": "unplaced"}]


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_area_shapes_touch_the_right_creatures(client, shape):
    area, expected = SHAPES[shape]
    [zone] = resolve(client, {"context": ctx(*POSITIONS), "action": {"kind": "area_of_effect", "area": area}})["data"]["effects"]
    assert {t["creature"] for t in zone["touched"]} == expected and zone["unplaced"] == ["unplaced"]


def test_emanation_excludes_its_origin_and_counts_large_creatures(client):
    ogre = {**placed("ogre", 10, 10), "size_cells": 2}
    near = [placed("near", 12, 11), placed("diag", 12, 12), placed("far", 14, 10), placed("far-diag", 13, 13)]
    action = {"kind": "area_of_effect", "area": {"shape": "emanation", "size_feet": 5, "origin_creature": "ogre"}}
    [zone] = resolve(client, {"context": ctx(ogre, *near), "action": action})["data"]["effects"]
    assert {t["creature"] for t in zone["touched"]} == {"near", "diag"}
    statblock = {"id": "ogre", "stat_block": "monster/ogre", "position": {"x": 10, "y": 10}}
    [zone] = resolve(client, {"context": ctx(statblock, *near), "action": action})["data"]["effects"]
    assert {t["creature"] for t in zone["touched"]} == {"near", "diag"}


def test_coverage_threshold_forty_percent(client):
    """Une case compte à partir d'environ 40 % de surface couverte (CDC Zones d'effet, ZE-7)."""
    def touched(y):
        area = {"shape": "line", "size_feet": 30, "width_feet": 5, "origin": {"x": 0, "y": y}, "direction": {"x": 1, "y": 0}}
        [zone] = resolve(client, {"context": ctx(placed("pc-1", 2, 0)), "action": {"kind": "area_of_effect", "area": area}})["data"]["effects"]
        return zone["touched"]
    assert touched(1.1) == [{"creature": "pc-1", "cells_covered": 1, "max_coverage": 0.4}]
    assert touched(1.2) == []
    assert touched(0.5)[0]["max_coverage"] == 1.0


def threshold_rule(value, status="validated", mode="replace"):
    return {"id": "house-rule/generous-zones", "universe": "universe/grim", "target": "parameter/zones-coverage-threshold",
            "mode": mode, "recipe": {"value": value}, "status": status, "validator": "user/gm-grim",
            "validated_at": "2026-11-28T08:00:00Z", "revision": 2, "title": {"en": "Generous zones", "fr": "Zones généreuses"}}


def test_coverage_threshold_set_by_house_rule(client):
    """Le seuil de couverture se change par règle maison de l'univers (ZE-7, critère 2) ; le paquet scellé ne bouge pas."""
    def zone(y, rules=()):
        area = {"shape": "line", "size_feet": 30, "width_feet": 5, "origin": {"x": 0, "y": y}, "direction": {"x": 1, "y": 0}}
        body = {"context": ctx(placed("pc-1", 2, 0), house_rules=list(rules)), "action": {"kind": "area_of_effect", "area": area}}
        return resolve(client, body)["data"]
    assert zone(1.2)["effects"][0]["touched"] == []
    generous = zone(1.2, [threshold_rule(0.25)])
    [effect] = generous["effects"]
    assert effect["coverage_threshold"] == 0.25 and [t["creature"] for t in effect["touched"]] == ["pc-1"]
    assert [r["target"] for r in generous["catalog"]["house_rules"]] == ["parameter/zones-coverage-threshold"]
    strict = zone(1.1, [threshold_rule(0.5)])["effects"][0]
    assert strict["coverage_threshold"] == 0.5 and strict["touched"] == []
    assert zone(1.1)["effects"][0]["coverage_threshold"] == 0.4  # sans règle maison : seuil du système
    proposed = zone(1.2, [threshold_rule(0.25, status="proposed")])
    assert proposed["effects"][0]["touched"] == [] and proposed["notes"][0]["code"] == "house_rule_not_validated"


@pytest.mark.parametrize("value,mode", [(0, "replace"), (1.5, "replace"), (True, "replace"), ("0.3", "replace"), (0.3, "extend")])
def test_coverage_threshold_house_rule_is_checked(client, value, mode):
    area = {"shape": "sphere", "size_feet": 10, "origin": {"x": 2, "y": 2}}
    body = {"context": ctx(placed("pc-1", 2, 0), house_rules=[threshold_rule(value, mode=mode)]), "action": {"kind": "area_of_effect", "area": area}}
    response = client.post("/api/v1/editions/" + EDITION + "/resolve", json=body)
    assert response.status_code == 422, response.text


def test_house_rule_parameters_are_published(client):
    package = client.get("/api/v1/editions/" + EDITION + "/resolution").json()["data"]
    assert package["house_rule_parameters"]["zones-coverage-threshold"] == {
        "target": "parameter/zones-coverage-threshold", "path": "zones.coverage_threshold", "type": "number",
        "min_exclusive": 0, "max": 1, "value": 0.4}


def test_range_and_metric_grid(client):
    """Portée vérifiée depuis l'emprise du lanceur (ZE-9) ; grille en mètres (1,5 m = 5 pieds)."""
    caster = placed("caster", 0, 0)
    def zone(x, grid=None):
        action = {"kind": "area_of_effect", "user": "caster", "range_feet": 150, "include_cells": True,
                  "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": x, "y": 0.5}}}
        context = ctx(caster, placed("pc-1", x, 0), **({"grid": grid} if grid else {}))
        return resolve(client, {"context": context, "action": action})["data"]["effects"][0]
    assert zone(31)["in_range"] is True and zone(32)["in_range"] is False
    near = zone(10)
    assert len(near["cells"]) > 40 and [10, 0] in near["cells"] and near["feet_per_cell"] == 5
    metric = zone(31, {"distance_per_cell": 1.5, "unit": "m"})
    assert metric["feet_per_cell"] == 5 and metric["in_range"] is True
    big = {x: zone(x, {"distance_per_cell": 3, "unit": "m"}) for x in (16, 17)}
    assert big[16]["feet_per_cell"] == 10 and big[16]["in_range"] is True and big[17]["in_range"] is False


def test_out_of_range_recipe_is_referred(client):
    """Un sort de zone visé hors de portée ne s'applique pas : renvoi motivé, la table garde la main."""
    body = {"context": ctx({**DRAGON, "position": {"x": 0, "y": 0}}, placed("pc-1", 40, 40)),
            "action": {"kind": "damage", "user": "dragon", "range_feet": 120,
                       "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": 40, "y": 40}},
                       "check": {"test": "saving_throw", "ability": "dex", "dc": 15, "on_success": "half"},
                       "damage": [{"dice": "8d6", "damage_type": "fire"}]}}
    referral = resolve(client, body)["data"]
    assert referral["outcome"] == "gm_referral" and referral["referral"]["reason"] == "out_of_range"
    assert referral["referral"]["zone"]["in_range"] is False and referral["referral"]["rules"][0]["text_md"]
    body["action"]["area"]["origin"] = {"x": 20, "y": 0}
    assert resolve(client, body)["data"]["outcome"] == "effects"


def test_healing_cap_and_temporary_hit_points(client):
    hurt = placed("pc-1", 0, 0, hit_points={"current": 14, "max": 20, "temp": 3})
    body = {"context": ctx(hurt, placed("pc-2", 1, 0)), "action": {"kind": "healing", "targets": ["pc-1", "pc-2"],
                                                                      "healing": [{"dice": "2d4", "bonus": 3}]}}
    [roll] = resolve(client, body)["data"]["rolls"]
    assert roll["id"] == "healing:0" and roll["dice"]["count"] == 2
    effects = by_brick(resolve(client, {**body, "rolls": [{"id": "healing:0", "dice": [4, 4]}]})["data"]["effects"], "outcome.healing")
    assert effects["pc-1"]["total"] == 11 and effects["pc-1"]["hit_points"]["after"] == {"current": 20, "max": 20, "temp": 3}
    assert effects["pc-2"]["total"] == 11 and effects["pc-2"]["hit_points"] is None
    knocked = {"context": ctx(hurt), "action": {"kind": "damage", "targets": ["pc-1"], "damage": [{"bonus": 20, "damage_type": "force"}]}}
    [damage] = resolve(client, knocked)["data"]["effects"]
    assert damage["total"] == 20 and damage["hit_points"]["after"] == {"current": 0, "max": 20, "temp": 0}
    assert damage["hit_points"]["dropped_to_zero"] is True
    penalty = {"context": ctx(hurt), "action": {"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "1d4", "bonus": -5, "damage_type": "cold"}]}}
    assert resolve(client, {**penalty, "rolls": [{"id": "damage:0", "dice": [2]}]})["data"]["effects"][0]["total"] == 0


def test_resistance_to_all_damage_counts_once(client):
    stone = placed("statue", 0, 0, damage_resistances=["all", "fire"], damage_vulnerabilities=["fire"])
    body = {"context": ctx(stone), "action": {"kind": "damage", "targets": ["statue"], "damage": [{"bonus": 28, "damage_type": "fire"},
                                                                                                    {"bonus": 9, "damage_type": "cold"}]}}
    [damage] = resolve(client, body)["data"]["effects"]
    assert [c["amount"] for c in damage["components"]] == [28, 4]
    assert damage["components"][0]["adjustments"] == ["resistance", "vulnerability"]


def test_unvalidated_recipes_and_conditions_are_referred(client):
    """Recette proposée ou texte seul : renvoi au MJ avec le texte du bloc de stats, jamais d'erreur (RM-27)."""
    goblin = {"id": "boss", "stat_block": "monster/adult-red-dragon", "position": {"x": 0, "y": 0}}
    text_only = resolve(client, {"context": ctx(goblin, placed("pc-1", 3, 0)),
                                 "action": {"kind": "recipe", "recipe": "monster/adult-red-dragon/multiattack", "user": "boss"}}, lang="fr")["data"]
    assert text_only["outcome"] == "gm_referral" and text_only["referral"]["reason"] == "recipe_not_validated"
    assert text_only["referral"]["status"] == "text_only" and "Saignée" in text_only["referral"]["rules"][0]["text_md"]
    white = {"id": "white", "stat_block": "monster/adult-white-dragon", "position": {"x": 0, "y": 0}}
    proposed = resolve(client, {"context": ctx(white, placed("pc-1", 3, 0)),
                                "action": {"kind": "recipe", "recipe": "monster/adult-white-dragon/freezing-burst", "user": "white",
                                           "area": {"origin": {"x": 3, "y": 0}}}})["data"]
    assert proposed["referral"]["status"] == "proposed" and proposed["referral"]["proposal"]["check"]["dc"] == 14
    assert "Speed is 0" in proposed["referral"]["proposal"]["unparsed"]
    hexed = placed("pc-1", 5, 1, conditions=[{"id": "hexed"}])
    blocked = resolve(client, {"context": ctx(DRAGON, hexed), "action": BREATH_ACTION})["data"]
    assert blocked["referral"]["reason"] == "condition_not_encoded" and blocked["referral"]["conditions"] == ["condition/hexed"]
    assert blocked["referral"]["statuses"] == {"condition/hexed": "text_only"}
    missing = resolve(client, {"context": ctx(DRAGON, hexed), "action": {**BREATH_ACTION, "area": None}})["data"]
    assert missing["referral"]["reason"] == "insufficient_context" and missing["referral"]["missing"] == ["action.area"]


@pytest.mark.parametrize("action,rolls", [
    ({"kind": "recipe", "recipe": "monster/unknown/bite", "user": "dragon", "targets": ["pc-1"]}, []),
    ({"kind": "recipe", "recipe": "monster/goblin-warrior/scimitar", "user": "dragon", "targets": ["pc-1"]}, []),
    ({"kind": "recipe", "recipe": REND, "targets": ["pc-1"]}, []),
    ({"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "2d6", "damage_type": "laser"}]}, []),
    ({"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "2d6", "damage_type": "fire"}]}, [{"id": "damage:0", "dice": [1, 7]}]),
    ({"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "2d6", "damage_type": "fire"}]}, [{"id": "damage:0", "total": 13}]),
    ({"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "2d6", "damage_type": "fire"}]}, [{"id": "damage:1", "total": 3}]),
    ({"kind": "damage", "targets": ["pc-1"], "damage": [{"dice": "2d6", "damage_type": "fire"}]}, [{"id": "damage:0", "dice": [1, 1], "total": 2}]),
    ({"kind": "damage", "targets": ["ghost"], "damage": [{"dice": "2d6", "damage_type": "fire"}]}, []),
    ({"kind": "healing", "targets": ["pc-1"], "healing": []}, []),
    ({"kind": "damage", "targets": ["pc-1"], "check": {"test": "saving_throw", "ability": "luck", "dc": 10},
      "damage": [{"dice": "2d6", "damage_type": "fire"}]}, []),
    ({"kind": "damage", "targets": ["pc-1"], "check": {"test": "attack_roll"}, "damage": [{"dice": "2d6", "damage_type": "fire"}]}, []),
    ({"kind": "area_of_effect", "area": {"shape": "hexagon", "size_feet": 10, "origin": {"x": 0, "y": 0}}}, []),
    ({"kind": "area_of_effect", "area": {"shape": "cone", "size_feet": 10, "origin": {"x": 0, "y": 0}}}, []),
    ({"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]}, [{"id": "saving_throw:pc-1", "total": 12}]),
])
def test_effect_contract_errors(client, action, rolls):
    resolve(client, {"context": ctx(DRAGON, placed("pc-1", 4, 0, armor_class=15)), "action": action, "rolls": rolls}, status=422)


def test_monster_profile_languages_and_parity(client):
    """Langues exposées en REST et MCP (RM-20), avec défenses, usages limités et recettes."""
    url = f"/api/v1/editions/{EDITION}/resolution/monsters/adult-red-dragon"
    fr = client.get(url, params={"lang": "fr"}).json()["data"]
    assert fr["name"] == "Dragon rouge adulte" and fr["catalog"]["version"] == "1.10.0"
    assert fr["languages"]["speaks"] == ["common", "draconic"] and fr["languages"]["labels"] == {"common": "Commun", "draconic": "Draconique"}
    assert fr["languages"]["text"] == "commun, draconique" and fr["damage_immunities"] == ["fire"]
    assert {u["kind"] for u in fr["usages"]} == {"recharge", "per_day"}
    recipes = {r["id"]: r for r in fr["recipes"]}
    assert recipes[BREATH]["name"] == "Souffle de feu" and recipes[BREATH]["status"] == "validated"
    assert recipes["monster/adult-red-dragon/legendary-resistance"]["usage"] == {"brick": "usage.limit", "kind": "per_day", "uses": 3, "uses_in_lair": 4}
    assert client.get(f"/api/v1/editions/{EDITION}/resolution/monsters/monster/imp").status_code == 200
    assert client.get(f"/api/v1/editions/{EDITION}/resolution/monsters/tarrasque-rose").status_code == 404
    assert client.get(f"/api/v1/editions/{EDITION}/resolution/monsters/imp", params={"version": "1.0.0"}).status_code == 404
    catalog = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    assert catalog["languages"]["deep_speech"] == "Profond" and catalog["monsters"]["count"] == 330
    # Sans profils ni lignes de tables (routes dédiées) ; les règles citées, dont les tables aléatoires (1.10.0), y restent.
    assert catalog["recipes"]["by_status"]["validated"] > 300 and len(json.dumps(catalog)) < 250_000
    assert len(json.dumps(catalog["random_tables"])) < 5_000

    bodies = [{**BREATH_BODY}, {**BREATH_BODY, "rolls": BREATH_ROLLS},
              {"context": ctx(DRAGON), "action": {"kind": "recharge", "user": "dragon", "recipes": [BREATH]}},
              {"context": ctx(*POSITIONS), "action": {"kind": "area_of_effect", "area": SHAPES["cone"][0]}}]

    async def check():
        server = client.app.state.mcp
        for lang in ("en", "fr"):
            result = await server.call_tool("get_monster_rules", {"monster": "adult-red-dragon", "lang": lang})
            assert not result.is_error and result.structured_content == client.get(url, params={"lang": lang}).json()
            for body in bodies:
                answer = await server.call_tool("resolve_action", {"request": body, "lang": lang})
                assert answer.structured_content == resolve(client, body, lang)
        missing = await server.call_tool("get_monster_rules", {"monster": "nope"})
        assert missing.is_error and missing.structured_content["error"]["code"] == "not_found"
    asyncio.run(check())


@pytest.mark.parametrize("text,expected", [
    ("None", {"speaks": [], "understands": [], "all": False, "additional": 0, "telepathy_feet": None, "notes": []}),
    ("Common, Primordial (Aquan, Ignan)", {"speaks": ["common", "primordial", "aquan", "ignan"]}),
    ("Understands Common plus two other languages but can’t speak", {"speaks": [], "understands": ["common"], "additional": 2}),
    ("Celestial; understands Common, Elvish, and Sylvan but can’t speak them", {"speaks": ["celestial"], "understands": ["common", "elvish", "sylvan"]}),
    ("All; telepathy 120 ft.", {"all": True, "telepathy_feet": 120}),
    ("Common (can’t speak in wolf form)", {"speaks": ["common"], "notes": ["can’t speak in wolf form"]}),
    ("Common, Thieves’ Cant", {"speaks": ["common", "thieves_cant"]}),
])
def test_language_parsing(text, expected):
    parsed = parse_languages(text)
    assert {k: parsed[k] for k in expected} == expected


def test_statblock_grammar():
    assert parse_usage("Fire Breath (Recharge 5–6)")[1] == {"brick": "usage.limit", "kind": "recharge", "die": {"count": 1, "faces": 6}, "min": 5}
    assert parse_usage("Bite (Wolf or Hybrid Form Only)") == ("Bite", None, "Wolf or Hybrid Form Only")
    assert parse_usage("Scare (1/Day)")[1]["uses"] == 1
    line = parse_action("**.** *Dexterity Saving Throw:* DC 23, each creature in a 120-foot-long, 10-foot-wide Line. "
                        "*Failure:* 88 (16d10) Lightning damage. *Success:* Half damage.")
    assert line["area"] == {"shape": "line", "size_feet": 120, "width_feet": 10} and line["check"]["on_success"] == "half"
    bite = parse_action("*Melee Attack Roll:* +1, reach 5 ft. *Hit:* 1 (1d4 – 1) Piercing damage.")
    assert bite["on_hit"][0]["bonus"] == -1 and "unparsed" not in bite
    wrong_average = parse_action("*Melee Attack Roll:* +4, reach 5 ft. *Hit:* 9 (1d6 + 2) Piercing damage.")
    assert wrong_average["unparsed"].startswith("9 (1d6")
    rider = parse_action("*Ranged Attack Roll:* +8, range 60 ft. *Hit:* 8 (1d6 + 5) Bludgeoning damage. If the target is a Large "
                         "or smaller creature, it has the Prone condition.")
    assert rider["unparsed"].startswith("If the target") and rider["range"] == {"kind": "feet", "feet": 60}


def test_package_1_2_0_is_reproducible_and_sealed():
    base = json.loads((DEFAULT_DATA / "dnd5e/srd-5.2.1/resolution_versions/1.1.0.json").read_text(encoding="utf-8"))
    monsters = json.loads((DEFAULT_DATA / "dnd5e/srd-5.2.1/entities/monster.json").read_text(encoding="utf-8"))
    published = json.loads((DEFAULT_DATA / "dnd5e/srd-5.2.1/resolution_versions/1.2.0.json").read_text(encoding="utf-8"))
    package = load_packages(DEFAULT_DATA)[EDITION]["1.2.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_2_0
    assert {k: v for k, v in published.items() if k != "sha256"} == build_package(base, monsters)
    assert package["zones"]["coverage_threshold"] == 0.4 and set(package["zones"]["shapes"]) == {"cone", "cube", "cylinder", "emanation", "line", "sphere"}
    breath = package["recipes"][BREATH]
    assert breath["status"] == "validated" and breath["history"][0]["version"] == "1.2.0"
    assert {r["status"] for r in package["recipes"].values()} == {"validated", "proposed", "text_only"}


def test_breath_latency(repo):
    engine = Engine(repo, DEFAULT_DATA)
    body = {**BREATH_BODY, "rolls": BREATH_ROLLS}
    timings = []
    for _ in range(10):
        started = perf_counter()
        engine.resolve(EDITION, copy.deepcopy(body))
        timings.append(perf_counter() - started)
    assert median(timings) < 0.2


def test_conditions_apply_to_effect_checks(client):
    """Lots 2 et 3 ensemble : un état traduit agit sur les sauvegardes et attaques d'une recette (pas de renvoi au MJ)."""
    paralyzed = placed("pc-1", 5, 1, save_proficiencies=["dex"], conditions=[{"id": "paralyzed", "source": "ghoul"}])
    body = {"context": ctx(DRAGON, paralyzed), "action": BREATH_ACTION}
    first = resolve(client, body)["data"]
    assert first["outcome"] == "roll_required" and [r["id"] for r in first["rolls"]] == ["damage:0"]
    done = resolve(client, {**body, "rolls": [{"id": "damage:0", "total": 60}]})["data"]
    save = by_brick(done["effects"], "outcome.d20_test")["pc-1"]
    assert save["automatic"] == "fail" and save["automatic_sources"] == ["condition/paralyzed"] and save["dice"] == []
    assert by_brick(done["effects"], "outcome.damage")["pc-1"]["total"] == 60
    resolve(client, {**body, "rolls": [{"id": "saving_throw:pc-1", "dice": [20]}, {"id": "damage:0", "total": 60}]}, status=422)

    prone = placed("pc-1", 3, 0, armor_class=15, conditions=[{"id": "prone"}])
    rend = {"kind": "recipe", "recipe": REND, "user": "dragon", "targets": ["pc-1"]}
    near = resolve(client, {"context": ctx(DRAGON, prone), "action": rend})["data"]["rolls"][0]
    assert near["mode"] == "advantage" and near["advantage_sources"] == ["condition/prone"] and "condition/prone" in near["rules"]
    far = resolve(client, {"context": ctx(DRAGON, {**prone, "position": {"x": 6, "y": 0}}), "action": rend})["data"]["rolls"][0]
    assert far["mode"] == "disadvantage" and far["disadvantage_sources"] == ["condition/prone"]
