"""Moteur de résolution (CDC Moteur de règles, lots 0–1) : contrat, noyau d20, REST et MCP."""
import asyncio
import copy
import json
import re
from pathlib import Path
from statistics import median
from time import perf_counter

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine import Engine
from rpg_rules.engine.package import VOCABULARY, content_hash, load_packages
from .test_core_api import EDITION, client, repo, service_db

URL = f"/api/v1/editions/{EDITION}/resolve"
PACKAGE_1_0_0 = "a6dade3937670483d42b017b13e38981f354010cddb89b599233c46bccd0fdd7"
PACKAGE_1_1_0 = "99859fc8a158f7509a484d05398a78b2c7de944b31f76c81f61b48f3b15f1910"
PACKAGE_1_2_0 = "e42afcf917cf081919a471455c6ec092744fa4be937ba109cc461c8a6578afbd"
PACKAGE_1_3_0 = "e493eaae49c09543e7d5286274be7814847217abc6d59924f72663226d58efb5"
PACKAGE_1_4_0 = "947f585617443906332d8f3c5224fb24940218f2b8221274dd9e48be90f9c2ed"
PACKAGE_1_5_0 = "4482b9ad888128cf5ee4555bcd892827cc1456ffd0cc113392f6e9d2f3d048d6"
PACKAGE_1_6_0 = "3061ac440605b1f0cdcb9ee9e99a9945a974a65bdac53874eb9547353628f193"
PACKAGE_1_7_0 = "e732b8572b5aba9731d2b2ccff2cf63ddf7423fa38ab5a38b17c72e12d693425"
PACKAGE_1_8_0 = "d23a9b316b140107f7695bcf7025a1b8a52eb6ffbbedcd2e5c3b46bdad7323b7"
PACKAGE_1_9_0 = "d84b8559e968f16a437bbf034496f9a40d89868acdfeb365775351ed6b0324f1"
PACKAGE_1_10_0 = "a21d9a54591abe861b048d8713cbeae419d4c646be1e6362d25586985b40cf70"
PACKAGE_1_11_0 = "089e6a37dffeadae04e48fd92f46f78b01a9501d75c86994359bbbb9f0747118"
PACKAGE_1_12_0 = "8cd8688f7acee0877b284dc384c24b2f5c75d6664c67ea638375d48c44ce7fdc"


def creature(cid, **extra):
    return {"id": cid, "abilities": {"str": 10, "dex": 14, "con": 12, "int": 8, "wis": 13, "cha": 16}, "proficiency_bonus": 2, **extra}


def request(action, *creatures, rolls=None, **context):
    body = {"context": {"phase": "combat", "round": 2, "creatures": list(creatures) or [creature("pc-1")], **context}, "action": action}
    if rolls is not None:
        body["rolls"] = rolls
    return body


DEX_SAVE = request({"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"], "disadvantage": ["ambush"]})


def resolve(client, body, lang="en", status=200):
    response = client.post(URL, params={"lang": lang}, json=body)
    assert response.status_code == status, response.text
    return response.json()


def test_dex_save_with_disadvantage_requires_then_concludes(client):
    first = resolve(client, DEX_SAVE)["data"]
    assert first["outcome"] == "roll_required" and first["catalog"] == {"version": "1.12.0", "sha256": PACKAGE_1_12_0}
    pinned = resolve(client, {**DEX_SAVE, "catalog_version": "1.0.0"})["data"]
    # Seul ajout depuis 1.0.0 : ce que font les 20 et 1 naturels (paquet 1.11.0), rien pour une sauvegarde.
    [roll] = first["rolls"]
    assert pinned["catalog"] == {"version": "1.0.0", "sha256": PACKAGE_1_0_0}
    assert pinned["rolls"] == [{k: v for k, v in roll.items() if k != "naturals"}] and roll["naturals"] == {}
    assert roll["id"] == "saving_throw:pc-1" and roll["test"] == "saving_throw" and roll["ability"] == "dex"
    assert roll["target"] == {"kind": "dc", "value": 12} and roll["mode"] == "disadvantage"
    assert roll["dice"] == {"count": 2, "faces": 20, "keep": "lowest"} and roll["modifier"] == 2
    assert "rule:saving_throw" in roll["rules"] and "rule:advantage" in roll["rules"]

    failed = resolve(client, {**DEX_SAVE, "rolls": [{"id": roll["id"], "dice": [15, 8]}]})["data"]
    assert failed["outcome"] == "effects"
    [effect] = failed["effects"]
    assert effect["brick"] == "outcome.d20_test" and effect["kept"] == 8 and effect["total"] == 10 and effect["success"] is False
    succeeded = resolve(client, {**DEX_SAVE, "rolls": [{"id": roll["id"], "dice": [18, 10]}]})["data"]
    assert succeeded["effects"][0]["total"] == 12 and succeeded["effects"][0]["success"] is True


def test_same_inputs_same_answer(client, repo):
    bodies = [DEX_SAVE, {**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [15, 8]}]}]
    for body in bodies:
        answers = [json.dumps(resolve(client, copy.deepcopy(body)), sort_keys=True) for _ in range(3)]
        assert len(set(answers)) == 1
        fresh = Engine(repo, DEFAULT_DATA).resolve(EDITION, copy.deepcopy(body))
        assert json.dumps(fresh, sort_keys=True) == answers[0]
    assert resolve(client, bodies[0])["data"]["request_digest"] != resolve(client, bodies[1])["data"]["request_digest"]
    sources = "\n".join(p.read_text() for p in (Path(__file__).resolve().parents[1] / "rpg_rules" / "engine").rglob("*.py"))
    assert not re.search(r"\brandom\b|secrets\.|uuid|time\(|datetime", sources)


def test_advantage_rules(client):
    def mode(action):
        return resolve(client, request({"kind": "ability_check", "ability": "str", "dc": 10, "rollers": ["pc-1"], **action}))["data"]["rolls"][0]
    assert mode({})["dice"]["count"] == 1 and mode({})["mode"] == "normal"
    stacked = mode({"advantage": ["help", "hidden", "help"]})
    assert stacked["dice"] == {"count": 2, "faces": 20, "keep": "highest"} and stacked["advantage_sources"] == ["help", "hidden"]
    cancelled = mode({"advantage": ["help"], "disadvantage": ["poison", "darkness"]})
    assert cancelled["mode"] == "normal" and cancelled["dice"]["count"] == 1
    per_roller = mode({"rollers": [{"creature": "pc-1", "disadvantage": ["frightened source in sight"]}]})
    assert per_roller["mode"] == "disadvantage"


def test_modifier_derivation_and_dc_scale(client):
    sheet = creature("pc-1", save_proficiencies=["dex"], skill_proficiencies=["perception"], skill_expertise=["stealth"])
    save = resolve(client, request({"kind": "saving_throw", "ability": "dex", "dc": "hard", "rollers": ["pc-1"],
                                    "bonuses": [{"source": "bless", "value": 2}]}, sheet))["data"]["rolls"][0]
    assert save["modifier"] == 2 + 2 + 2 and save["target"] == {"kind": "dc", "value": 20, "label": "hard"}
    stealth = resolve(client, request({"kind": "ability_check", "ability": "dex", "skill": "stealth", "dc": 15, "rollers": ["pc-1"]}, sheet))
    assert stealth["data"]["rolls"][0]["modifier"] == 2 + 4
    perception = resolve(client, request({"kind": "ability_check", "ability": "wis", "skill": "perception", "dc": "very_easy",
                                          "rollers": [{"creature": "pc-1", "modifier": 7}]}, sheet))["data"]["rolls"][0]
    assert perception["modifier"] == 7 and perception["target"]["value"] == 5
    scale = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    assert [(s["key"], s["dc"]) for s in scale["dc_scale"]] == [("very_easy", 5), ("easy", 10), ("medium", 15), ("hard", 20),
                                                                 ("very_hard", 25), ("nearly_impossible", 30)]
    assert scale["labels"]["nearly_impossible"] == "Presque impossible"
    resolve(client, request({"kind": "saving_throw", "ability": "dex", "dc": "impossible", "rollers": ["pc-1"]}), status=422)


def test_attack_roll_naturals_and_missing_context(client):
    goblin = {"id": "goblin-1", "kind": "monster", "armor_class": 15}
    attack = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 5}], "target": "goblin-1"}
    pending = resolve(client, request(attack, creature("pc-1"), goblin))["data"]
    assert pending["rolls"][0]["target"] == {"kind": "ac", "value": 15, "creature": "goblin-1"}

    def hit(die):
        return resolve(client, request(attack, creature("pc-1"), goblin, rolls=[{"id": "attack_roll:pc-1", "dice": [die]}]))["data"]["effects"][0]
    assert hit(10)["success"] is True and hit(9)["success"] is False
    assert hit(20)["critical"] is True and hit(20)["natural"] == "critical_hit"
    assert hit(1)["success"] is False and hit(1)["natural"] == "automatic_miss"
    tough = {**goblin, "armor_class": 30}
    natural = resolve(client, request(attack, creature("pc-1"), tough, rolls=[{"id": "attack_roll:pc-1", "dice": [20]}]))["data"]
    assert natural["effects"][0]["success"] is True
    save_nat = resolve(client, {**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [1, 1]}]})["data"]["effects"][0]
    assert save_nat["natural"] is None and save_nat["success"] is False

    unknown = resolve(client, request({**attack, "rollers": ["pc-1"]}, creature("pc-1"), goblin))["data"]
    assert unknown["outcome"] == "gm_referral" and unknown["referral"]["reason"] == "insufficient_context"
    assert unknown["referral"]["missing"] == ["action.rollers[pc-1].modifier"]
    no_ac = resolve(client, request({**attack, "target": None}, creature("pc-1")))["data"]
    assert no_ac["referral"]["missing"] == ["action.ac"] and no_ac["referral"]["rules"][0]["text_md"]


def test_group_check(client):
    party = [creature(f"pc-{n}") for n in range(1, 5)]
    action = {"kind": "group_check", "ability": "wis", "skill": "survival", "dc": 13, "rollers": [p["id"] for p in party]}
    pending = resolve(client, request(action, *party))["data"]
    assert pending["outcome"] == "roll_required" and len(pending["rolls"]) == 4
    assert {r["test"] for r in pending["rolls"]} == {"ability_check"} and "rule:group_check" in pending["rolls"][0]["rules"]

    def group(*dice):
        rolls = [{"id": f"group_check:pc-{n}", "dice": [d]} for n, d in enumerate(dice, 1)]
        return resolve(client, request(action, *party, rolls=rolls))["data"]
    partial = group(19, 2)
    assert partial["outcome"] == "roll_required" and [r["id"] for r in partial["rolls"]] == ["group_check:pc-3", "group_check:pc-4"]
    half = group(12, 12, 2, 3)["effects"]
    assert [e["success"] for e in half[:4]] == [True, True, False, False]
    assert half[-1] | {"rules": None} == {"brick": "outcome.group_check", "ability": "wis", "skill": "survival",
                                           "target": {"kind": "dc", "value": 13}, "members": ["pc-1", "pc-2", "pc-3", "pc-4"],
                                           "successes": 2, "required": 2, "success": True, "rules": None}
    assert group(12, 2, 2, 3)["effects"][-1]["success"] is False
    trio = {**action, "rollers": ["pc-1", "pc-2", "pc-3"]}
    odd = resolve(client, request(trio, *party[:3], rolls=[{"id": f"group_check:pc-{n}", "dice": [d]} for n, d in ((1, 20), (2, 2), (3, 2))]))
    assert odd["data"]["effects"][-1]["required"] == 2 and odd["data"]["effects"][-1]["success"] is False
    resolve(client, request({**action, "rollers": ["pc-1"]}, *party), status=422)
    rule = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]["rules"]["group_check"]
    assert "moitié" in rule["text_md"] and "SRD 5.1" in rule["attribution"]


def test_gm_referrals_never_block(client):
    spell = resolve(client, {**request({"kind": "cast_spell", "label": "Fireball", "rollers": ["pc-1"]}), "catalog_version": "1.2.0"}, lang="fr")["data"]
    assert spell["outcome"] == "gm_referral" and spell["referral"]["reason"] == "unsupported_action" and spell["referral"]["kind"] == "cast_spell"
    poisoned = creature("pc-1", conditions=[{"id": "poisoned", "source": "giant spider"}])
    condition = resolve(client, {**request(DEX_SAVE["action"], poisoned), "catalog_version": "1.0.0"}, lang="fr")["data"]
    assert condition["referral"]["reason"] == "condition_not_encoded" and condition["referral"]["conditions"] == ["condition/poisoned"]
    [text] = condition["referral"]["rules"]
    assert text["title"] == "Empoisonné" and "Désavantage" in text["text_md"] and text["page"] == 192
    # Lot 8 : une règle maison non validée ne s'exécute pas ; la recette de base reste et le MJ en est averti.
    pending = {"id": "hr-1", "universe": "universe/demo", "target": "condition/poisoned", "mode": "replace", "status": "proposed",
               "recipe": {"stacking": {"mode": "longest_duration"}}}
    house = resolve(client, request(DEX_SAVE["action"], house_rules=[pending]))["data"]
    assert house["outcome"] == "roll_required" and house["notes"] == [
        {"code": "house_rule_not_validated", "house_rule": "hr-1", "target": "condition/poisoned", "status": "proposed"}]
    resolve(client, request(DEX_SAVE["action"], house_rules=[{"replaces": "rule:advantage"}]), status=422)


@pytest.mark.parametrize("body,status", [
    ({**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [15]}]}, 422),
    ({**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [21, 3]}]}, 422),
    ({**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-2", "dice": [2, 3]}]}, 422),
    ({**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [True, 3]}]}, 422),
    (request({"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["ghost"]}), 422),
    (request({"kind": "saving_throw", "ability": "luck", "dc": 12, "rollers": ["pc-1"]}), 422),
    # Un jet de groupe exige son DD ; un test ou une sauvegarde sans DD est un jet libre (test_critical).
    (request({"kind": "group_check", "ability": "dex", "rollers": ["pc-1", "pc-2"]}, creature("pc-1"), creature("pc-2")), 422),
    ({**DEX_SAVE, "context": {**DEX_SAVE["context"], "phase": "lunch"}}, 422),
    ({**DEX_SAVE, "catalog_version": "9.9.9"}, 404),
])
def test_contract_errors(client, body, status):
    resolve(client, body, status=status)


def test_package_integrity(client):
    packages = load_packages(DEFAULT_DATA)
    package = packages[EDITION]["1.0.0"]
    assert package["sha256"] == PACKAGE_1_0_0 == content_hash(package)
    assert set(package["bricks"]["executable"]) <= set(VOCABULARY["bricks"])
    types = {brick["type"] for brick in VOCABULARY["bricks"].values()}
    assert types == {"outcome", "effect", "end_trigger", "damage", "healing", "zone", "usage", "time", "spell", "resource"}
    assert set(VOCABULARY["stacking_modes"]) == {"longest_duration", "levels", "strongest"}
    catalog = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"version": "1.0.0"}).json()
    assert catalog["license"] == "CC-BY-4.0" and catalog["data"]["kernel"]["id"] == "d20"
    assert catalog["data"]["vocabulary"]["bricks"]["outcome.group_check"]["executable"] is True
    assert catalog["data"]["vocabulary"]["bricks"]["effect.speed"]["executable"] is False
    assert catalog["data"]["rules"]["saving_throw"]["section"] == "playing-the-game/d20-tests/saving-throws"
    assert client.get("/api/v1/editions/missing/resolution").status_code == 404
    assert client.post("/api/v1/editions/missing/resolve", json=DEX_SAVE).status_code == 404


def test_rest_and_mcp_answer_identically(client):
    party = [creature("pc-1"), creature("pc-2")]
    cases = [DEX_SAVE, {**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [15, 8]}]},
             request({"kind": "group_check", "ability": "dex", "dc": 10, "rollers": ["pc-1", "pc-2"]}, *party,
                     rolls=[{"id": "group_check:pc-1", "dice": [3]}, {"id": "group_check:pc-2", "dice": [12]}]),
             {**request({"kind": "cast_spell", "rollers": ["pc-1"]}), "catalog_version": "1.2.0"}]

    async def check():
        server = client.app.state.mcp
        names = {tool.name for tool in await server.list_tools()}
        assert {"resolve_action", "get_resolution_catalog"} <= names
        for body in cases:
            for lang in ("en", "fr"):
                result = await server.call_tool("resolve_action", {"request": body, "edition": EDITION, "lang": lang})
                assert not result.is_error
                assert result.structured_content == resolve(client, body, lang)
        catalog = await server.call_tool("get_resolution_catalog", {"lang": "fr"})
        assert catalog.structured_content == client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()
        bad = await server.call_tool("resolve_action", {"request": {**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [40, 1]}]}})
        assert bad.is_error and bad.structured_content["error"]["code"] == "validation_error"
    asyncio.run(check())


def test_mcp_http_resolve(client):
    headers = {"Accept": "application/json, text/event-stream", "Host": "localhost"}
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}})
    response = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "resolve_action", "arguments": {"request": DEX_SAVE, "lang": "fr"}}})
    assert response.status_code == 200, response.text
    assert response.json()["result"]["structuredContent"]["data"]["outcome"] == "roll_required"


def test_simple_resolution_latency(repo):
    engine = Engine(repo, DEFAULT_DATA)
    body = {**DEX_SAVE, "rolls": [{"id": "saving_throw:pc-1", "dice": [15, 8]}]}
    timings = []
    for _ in range(20):
        started = perf_counter()
        engine.resolve(EDITION, body)
        timings.append(perf_counter() - started)
    assert median(timings) < 0.2
