"""Jets en un clic (CDC Jets en un clic, lot 0) : paquet 1.11.0, avantage proposé puis choisi, critiques et variantes,
nombre de dés à lancer, valeur de dé impossible refusée avec son chemin."""
import asyncio

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.critical_package import build_critical_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_distances import load, parameter_rule
from .test_effects import DRAGON, REND, by_brick, ctx, placed
from .test_resolution import PACKAGE_1_11_0, creature, request, resolve

GOBLIN = {"id": "goblin-1", "kind": "monster", "armor_class": 15, "position": {"x": 1, "y": 0}}
PRONE_GOBLIN = {**GOBLIN, "conditions": [{"id": "prone"}]}
FIGHTER = creature("pc-1", position={"x": 0, "y": 0})
ATTACK = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 5}], "target": "goblin-1"}


def attack(client, *creatures, action=ATTACK, rolls=None, rules=(), version=None, status=200):
    body = request(action, *(creatures or (FIGHTER, PRONE_GOBLIN)), rolls=rolls, house_rules=list(rules))
    if version:
        body["catalog_version"] = version
    data = resolve(client, body, status=status)
    return data["data"] if status == 200 else data


def rend(client, rolls=None, rules=(), status=200):
    body = {"context": ctx(DRAGON, placed("pc-1", 4, 0, armor_class=18), house_rules=list(rules)),
            "action": {"kind": "recipe", "recipe": REND, "user": "dragon", "targets": ["pc-1"]}, "rolls": rolls or []}
    data = resolve(client, body, status=status)
    return data["data"] if status == 200 else data


# Paquet --------------------------------------------------------------------------------------------------------------

def test_package_1_11_0_is_reproducible_and_sealed(client):
    published = load("resolution_versions/1.11.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.11.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_11_0
    base = load("resolution_versions/1.10.0.json")
    assert {k: v for k, v in published.items() if k != "sha256"} == build_critical_package(base)
    assert published["recipes"] == base["recipes"] and published["kernel"] == base["kernel"]
    assert package["critical"] == {"damage": "double_dice", "fumble_effect": "none"}
    catalog = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    params = catalog["house_rule_parameters"]
    assert params["critical-damage"]["values"] == ["double_dice", "max_plus_roll"] and params["critical-damage"]["value"] == "double_dice"
    assert params["critical-fumble-effect"]["values"] == ["none", "gm_choice", "drop_weapon"]
    assert catalog["labels"]["critical_damage:max_plus_roll"] == "Maximum des dés plus un jet"


# Avantage proposé, puis corrigé (JU-11) ------------------------------------------------------------------------------

def test_advantage_proposed_with_reason_then_player_choice_respected(client):
    """Cible à terre au corps à corps : avantage proposé avec sa raison ; le joueur choisit « normal », un seul d20."""
    [proposed] = attack(client)["rolls"]
    assert proposed["mode"] == "advantage" and proposed["advantage_sources"] == ["condition/prone"]
    assert proposed["dice"] == {"count": 2, "faces": 20, "keep": "highest"}
    assert "proposed_mode" not in proposed and "chosen_mode" not in proposed

    chosen = {**ATTACK, "rollers": [{"creature": "pc-1", "modifier": 5, "roll_mode": "normal"}]}
    [roll] = attack(client, action=chosen)["rolls"]
    assert roll["mode"] == "normal" and roll["dice"] == {"count": 1, "faces": 20, "keep": "single"}
    assert roll["proposed_mode"] == "advantage" and roll["chosen_mode"] == "normal"
    assert roll["advantage_sources"] == ["condition/prone"] and "rule:advantage" not in roll["rules"]
    [hit] = attack(client, action=chosen, rolls=[{"id": "attack_roll:pc-1", "dice": [12]}])["effects"]
    assert hit["mode"] == "normal" and hit["kept"] == 12 and hit["success"] is True
    assert hit["proposed_mode"] == "advantage" and hit["chosen_mode"] == "normal"
    attack(client, action=chosen, rolls=[{"id": "attack_roll:pc-1", "dice": [12, 3]}], status=422)

    # Le MJ impose le désavantage à toute l'action ; le choix d'un lanceur passe avant celui de l'action.
    gm = {**ATTACK, "roll_mode": "disadvantage"}
    [imposed] = attack(client, action=gm)["rolls"]
    assert imposed["mode"] == "disadvantage" and imposed["proposed_mode"] == "advantage" and "rule:advantage" in imposed["rules"]
    [own] = attack(client, action={**gm, "rollers": chosen["rollers"]})["rolls"]
    assert own["mode"] == "normal"
    attack(client, action={**ATTACK, "roll_mode": "double"}, status=422)


def test_choice_applies_to_saves_and_attacks_of_effects(client):
    save = {"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": [{"creature": "pc-1", "roll_mode": "advantage"}]}
    [roll] = attack(client, FIGHTER, action=save)["rolls"]
    assert roll["mode"] == "advantage" and roll["proposed_mode"] == "normal" and roll["dice"]["count"] == 2
    body = {"context": ctx(DRAGON, placed("pc-1", 4, 0, armor_class=18)),
            "action": {"kind": "recipe", "recipe": REND, "user": "dragon", "targets": ["pc-1"], "roll_mode": "disadvantage"}}
    [claw] = resolve(client, body)["data"]["rolls"]
    assert claw["mode"] == "disadvantage" and claw["proposed_mode"] == "normal" and claw["dice"]["keep"] == "lowest"


def test_real_dice_with_advantage_keep_the_highest(client):
    [hit] = attack(client, rolls=[{"id": "attack_roll:pc-1", "dice": [14, 7]}])["effects"]
    assert hit["dice"] == [14, 7] and hit["kept"] == 14 and hit["total"] == 14 + 5 and hit["success"] is True
    assert hit["advantage_sources"] == ["condition/prone"]


# Critiques (JU-12 à JU-14) -------------------------------------------------------------------------------------------

def test_engine_says_what_natural_20_and_1_do(client):
    [roll] = attack(client)["rolls"]
    assert roll["naturals"] == {"20": {"result": "critical_hit", "damage": "double_dice"}, "1": {"result": "automatic_miss"}}
    save = {"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]}
    assert attack(client, FIGHTER, action=save)["rolls"][0]["naturals"] == {}
    assert "naturals" not in attack(client, version="1.10.0")["rolls"][0]


def test_natural_20_doubles_damage_dice_with_base_rules(client):
    crit = rend(client, rolls=[{"id": "attack_roll:pc-1", "dice": [20]}])
    assert [(r["dice"]["count"], r["dice"]["faces"], r.get("critical_bonus")) for r in crit["rolls"]] == [(2, 10, None), (4, 4, None)]
    done = rend(client, rolls=[{"id": "attack_roll:pc-1", "dice": [20]}, {"id": "damage:pc-1:0", "dice": [7, 3]},
                               {"id": "damage:pc-1:1", "total": 10}])
    damage = by_brick(done["effects"], "outcome.damage")["pc-1"]
    assert damage["critical"] is True and damage["total"] == (7 + 3 + 8) + 10
    assert all("critical_bonus" not in c for c in damage["components"])


def test_max_plus_roll_variant_says_how_many_dice_to_roll(client):
    """Variante « maximum + jet » : on lance les dés normaux, le moteur ajoute leur maximum (JU-13, JU-14)."""
    rule = parameter_rule("critical-damage", "max_plus_roll")
    normal = rend(client, rolls=[{"id": "attack_roll:pc-1", "dice": [10]}], rules=[rule])
    crit = rend(client, rolls=[{"id": "attack_roll:pc-1", "dice": [20]}], rules=[rule])
    assert [r["dice"]["count"] for r in normal["rolls"]] == [1, 2] and all("critical_bonus" not in r for r in normal["rolls"])
    assert [(r["dice"]["count"], r["critical_bonus"]) for r in crit["rolls"]] == [(1, 10), (2, 8)]
    assert attack(client, rules=[rule])["rolls"][0]["naturals"]["20"] == {"result": "critical_hit", "damage": "max_plus_roll"}
    done = rend(client, rules=[rule], rolls=[{"id": "attack_roll:pc-1", "dice": [20]}, {"id": "damage:pc-1:0", "dice": [7]},
                                             {"id": "damage:pc-1:1", "total": 3}])
    damage = by_brick(done["effects"], "outcome.damage")["pc-1"]
    assert [c["critical_bonus"] for c in damage["components"]] == [10, 8]
    assert damage["total"] == (7 + 8 + 10) + (3 + 8)
    rend(client, rules=[rule], rolls=[{"id": "attack_roll:pc-1", "dice": [20]}, {"id": "damage:pc-1:0", "dice": [7, 3]},
                                      {"id": "damage:pc-1:1", "total": 3}], status=422)
    # Dégâts déclarés critiques hors attaque : même variante.
    hurt = {"kind": "damage", "user": "dragon", "targets": ["pc-1"], "critical": True,
            "damage": [{"dice": "3d6", "bonus": 2, "damage_type": "fire"}]}
    body = {"context": ctx(DRAGON, placed("pc-1", 4, 0), house_rules=[rule]), "action": hurt}
    [roll] = resolve(client, body)["data"]["rolls"]
    assert roll["dice"]["count"] == 3 and roll["critical_bonus"] == 18


def test_fumble_variant_changes_what_a_natural_1_does(client):
    [plain] = attack(client, rolls=[{"id": "attack_roll:pc-1", "dice": [1, 1]}])["effects"]
    assert plain["natural"] == "automatic_miss" and "fumble" not in plain
    rule = parameter_rule("critical-fumble-effect", "drop_weapon")
    assert attack(client, rules=[rule])["rolls"][0]["naturals"]["1"] == {"result": "automatic_miss", "fumble": "drop_weapon"}
    [fumble] = attack(client, rules=[rule], rolls=[{"id": "attack_roll:pc-1", "dice": [1, 1]}])["effects"]
    assert fumble["natural"] == "automatic_miss" and fumble["success"] is False and fumble["fumble"] == "drop_weapon"
    [kept] = attack(client, rules=[rule], rolls=[{"id": "attack_roll:pc-1", "dice": [1, 9]}])["effects"]
    assert "fumble" not in kept
    save = {"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]}
    [save_one] = attack(client, FIGHTER, action=save, rules=[rule], rolls=[{"id": "saving_throw:pc-1", "dice": [1]}])["effects"]
    assert "fumble" not in save_one and save_one["natural"] is None
    # Paquet sans critiques réglables : la règle maison est refusée.
    attack(client, rules=[rule], version="1.10.0", status=422)
    attack(client, rules=[parameter_rule("critical-fumble-effect", "explode")], status=422)


def test_without_choice_or_variant_effects_match_package_1_10_0(client):
    for rolls in ([{"id": "attack_roll:pc-1", "dice": [14, 7]}], [{"id": "attack_roll:pc-1", "dice": [20, 1]}]):
        now, before = attack(client, rolls=rolls), attack(client, rolls=rolls, version="1.10.0")
        assert now["catalog"]["version"] == "1.11.0" and now["effects"] == before["effects"]


# Valeur de dé impossible (JU-8) --------------------------------------------------------------------------------------

@pytest.mark.parametrize("rolls,field,code", [
    ([{"id": "attack_roll:pc-1", "dice": [23, 4]}], "rolls[0].dice[0]", "out_of_range"),
    ([{"id": "attack_roll:pc-1", "dice": [4, 0]}], "rolls[0].dice[1]", "out_of_range"),
    ([{"id": "attack_roll:pc-1", "dice": [4]}], "rolls[0].dice", "wrong_count"),
    ([{"id": "attack_roll:pc-1", "total": 14}], "rolls[0].dice", "dice_required"),
])
def test_impossible_d20_value_refused_with_its_path(client, rolls, field, code):
    error = attack(client, rolls=rolls, status=422)["error"]
    assert error["code"] == "validation_error" and error["details"] == [{"field": field, "code": code}]


def test_impossible_damage_values_refused_with_their_path(client):
    error = rend(client, status=422, rolls=[{"id": "attack_roll:pc-1", "dice": [12]}, {"id": "damage:pc-1:0", "dice": [11]}])["error"]
    assert error["details"] == [{"field": "rolls[1].dice[0]", "code": "out_of_range"}]
    error = rend(client, status=422, rolls=[{"id": "attack_roll:pc-1", "dice": [12]}, {"id": "damage:pc-1:1", "total": 9}])["error"]
    assert error["details"] == [{"field": "rolls[1].total", "code": "out_of_range"}]


def test_mcp_resolve_action_gives_the_same_path(client):
    body = request(ATTACK, FIGHTER, PRONE_GOBLIN, rolls=[{"id": "attack_roll:pc-1", "dice": [23, 4]}])
    result = asyncio.run(client.app.state.mcp.call_tool("resolve_action", {"request": body, "edition": EDITION}))
    assert result.is_error and result.structured_content["error"]["code"] == "validation_error"
    assert result.structured_content["error"]["details"] == [{"field": "rolls[0].dice[0]", "code": "out_of_range"}]


# Sauvegardes d'état (pose avec sauvegarde, sauvegarde répétée) -------------------------------------------------------

POISON = {"kind": "apply_condition", "target": "pc-1", "condition": "poisoned", "source": "goblin-1",
          "check": {"test": "saving_throw", "ability": "con", "dc": 13}}
HELD = creature("pc-1", conditions=[{"id": "paralyzed", "source": "ghoul", "end_triggers": [
    {"brick": "end.repeat_save", "ability": "con", "dc": 10, "when": "turn_end"}]}])
TURN_END = {"kind": "condition_event", "event": {"type": "turn_end", "creature": "pc-1"}}
REPEAT = "repeat_save:pc-1:condition/paralyzed@ghoul"


def test_choice_applies_to_condition_saves(client):
    [roll] = attack(client, FIGHTER, GOBLIN, action={**POISON, "roll_mode": "advantage"})["rolls"]
    assert roll["mode"] == "advantage" and roll["proposed_mode"] == "normal" and roll["dice"]["count"] == 2
    [repeat] = attack(client, HELD, action={**TURN_END, "roll_mode": "disadvantage"})["rolls"]
    assert repeat["id"] == REPEAT and repeat["mode"] == "disadvantage" and repeat["chosen_mode"] == "disadvantage"


def test_impossible_repeated_save_refused_with_its_path(client):
    error = attack(client, HELD, action=TURN_END, rolls=[{"id": REPEAT, "dice": [23]}], status=422)["error"]
    assert error["details"] == [{"field": "rolls[0].dice[0]", "code": "out_of_range"}]


# Jet libre depuis la fiche (CDC Jets en un clic, lot 1, JU-1) ---------------------------------------------------------

def test_check_or_save_without_dc_gives_the_total_and_lets_the_gm_decide(client):
    """Perception lancée depuis la fiche, sans DD annoncé : le moteur ajoute les bonus et rend le total, sans réussite."""
    sheet = creature("pc-1", skill_proficiencies=["perception"])
    perception = {"kind": "ability_check", "ability": "wis", "skill": "perception", "rollers": [{"creature": "pc-1", "roll_mode": "advantage"}]}
    [roll] = resolve(client, request(perception, sheet))["data"]["rolls"]
    assert roll["target"] is None and roll["modifier"] == 1 + 2 and roll["dice"]["count"] == 2
    [test] = resolve(client, request(perception, sheet, rolls=[{"id": roll["id"], "dice": [14, 7]}]))["data"]["effects"]
    assert test["kept"] == 14 and test["total"] == 17 and test["success"] is None and test["target"] is None
    save = {"kind": "saving_throw", "ability": "dex", "rollers": ["pc-1"]}
    [test] = resolve(client, request(save, rolls=[{"id": "saving_throw:pc-1", "dice": [20]}]))["data"]["effects"]
    assert test["total"] == 22 and test["success"] is None and test["critical"] is False
    # Une attaque sans CA reste renvoyée au MJ, comme avant.
    referral = resolve(client, request({"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 5}]}))["data"]
    assert referral["outcome"] == "gm_referral" and referral["referral"]["missing"] == ["action.ac"]
