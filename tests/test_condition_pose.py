"""États sur les jetons, lot 1 : pose avec sauvegarde, immunités du stat block et catalogue des états (ET-0 à ET-3)."""
import asyncio

from .test_conditions_time import act, bricks
from .test_core_api import EDITION, client, repo, service_db
from .test_resolution import creature

POISON = {"kind": "apply_condition", "target": "pc-1", "condition": "poisoned", "source": "wiz",
          "check": {"test": "saving_throw", "ability": "con", "dc": 13}}
WIZ = {"id": "wiz", "kind": "character"}


def test_failed_save_applies_the_condition(client):
    asked = act(client, POISON, creature("pc-1"), WIZ)
    assert asked["outcome"] == "roll_required"
    [roll] = asked["rolls"]
    assert roll["id"] == "saving_throw:pc-1" and roll["ability"] == "con" and roll["target"] == {"kind": "dc", "value": 13}
    failed = act(client, POISON, creature("pc-1"), WIZ, rolls=[{"id": "saving_throw:pc-1", "dice": [5]}])
    test, applied = failed["effects"][0], bricks(failed, "effect.apply_condition")
    assert test["brick"] == "outcome.d20_test" and test["total"] == 6 and test["success"] is False
    assert [a["condition"] for a in applied] == ["condition/poisoned"]
    assert [c["instance"] for c in failed["conditions"]["pc-1"]] == ["condition/poisoned@wiz"]


def test_successful_save_applies_nothing(client):
    saved = act(client, POISON, creature("pc-1"), WIZ, rolls=[{"id": "saving_throw:pc-1", "dice": [18]}])
    assert saved["outcome"] == "effects" and saved["effects"][0]["success"] is True
    assert bricks(saved, "effect.apply_condition") == [] and saved["conditions"] == {}
    assert saved["notes"] == [{"code": "saved", "creature": "pc-1", "condition": "condition/poisoned"}]


def test_save_uses_the_target_conditions(client):
    """Une cible paralysée rate d'office sa sauvegarde de Dextérité : l'état est posé sans dé."""
    stuck = creature("pc-1", conditions=[{"id": "paralyzed", "source": "ghoul"}])
    action = {**POISON, "condition": "restrained", "check": {"test": "saving_throw", "ability": "dex", "dc": 10}}
    result = act(client, action, stuck, WIZ)
    assert result["outcome"] == "effects" and result["effects"][0]["automatic"] == "fail"
    assert "condition/restrained" in [c["id"] for c in result["conditions"]["pc-1"]]


def test_immune_target_rolls_nothing(client):
    zombie = {"id": "zombie-1", "kind": "monster", "stat_block": "monster/zombie", "abilities": {"con": 16}}
    action = {**POISON, "target": "zombie-1"}
    immune = act(client, action, zombie, WIZ)
    assert immune["outcome"] == "effects" and immune["effects"] == [
        {"brick": "effect.condition_immunity", "creature": "zombie-1", "conditions": ["condition/poisoned"], "from": "creature"}]
    # Sans sauvegarde aussi : l'immunité vient du stat block du paquet (RM-18).
    plain = act(client, {k: v for k, v in action.items() if k != "check"}, zombie, WIZ)
    assert plain["effects"][0]["brick"] == "effect.condition_immunity" and plain["conditions"] == {}


def test_malformed_save_requests_are_refused(client):
    attack = {**POISON, "check": {"test": "attack_roll", "bonus": 5}}
    assert act(client, attack, creature("pc-1"), WIZ, status=422)["error"]["code"] == "validation_error"
    no_check = {k: v for k, v in POISON.items() if k != "check"}
    act(client, no_check, creature("pc-1"), WIZ, rolls=[{"id": "saving_throw:pc-1", "dice": [5]}], status=422)
    act(client, POISON, creature("pc-1"), WIZ, rolls=[{"id": "saving_throw:wiz", "dice": [5]}], status=422)


def test_condition_catalog_is_readable_by_a_routine(client):
    url = f"/api/v1/editions/{EDITION}/resolution/conditions"
    fr = client.get(url, params={"lang": "fr"}).json()["data"]
    by_id = {c["id"]: c for c in fr["conditions"]}
    assert len(by_id) == 15 and fr["catalog"]["version"] == "1.11.0" and fr["system"] == "dnd5e"
    assert fr["abilities"][1] == {"id": "dex", "name": "Dextérité"} and len(fr["abilities"]) == 6
    poisoned = by_id["condition/poisoned"]
    assert poisoned["name"] == "Empoisonné" and poisoned["executable"] is True and poisoned["status"] == "validated"
    assert poisoned["text_md"] and poisoned["effects"][0]["brick"] == "effect.roll_mode"
    assert poisoned["effects"][0]["description"].startswith("Avantage ou désavantage")
    assert poisoned["stacking"]["mode"] == "longest_duration" and poisoned["stacking"]["description"]
    assert by_id["condition/exhaustion"]["stacking"]["at_max"][0]["brick"] == "effect.death"
    assert by_id["condition/grappled"]["gm_notes"].startswith("Déplaçable")
    assert [i["condition"] for i in by_id["condition/unconscious"]["includes"]] == ["condition/incapacitated", "condition/prone"]
    en = client.get(url, params={"lang": "en", "version": "1.1.0"}).json()["data"]
    assert {c["id"]: c["name"] for c in en["conditions"]}["condition/poisoned"] == "Poisoned" and en["catalog"]["version"] == "1.1.0"
    assert client.get(url, params={"version": "1.0.0"}).json()["data"]["conditions"] == []

    async def check():
        server = client.app.state.mcp
        result = await server.call_tool("list_conditions", {"lang": "fr"})
        assert not result.is_error and result.structured_content == client.get(url, params={"lang": "fr"}).json()
    asyncio.run(check())
