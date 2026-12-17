"""Butin et inventaire de groupe (CDC Butin, lots 0 et 3) : paquet 1.6.0, actions `encumbrance` et `identify_item`."""
import asyncio
import json

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.inventory_package import build_inventory_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_6_0, PACKAGE_1_10_0, creature, request, resolve
from .test_spells import SRD


def load(name):
    return json.loads((SRD / name).read_text(encoding="utf-8"))


def carry(load_lb, *creatures, **action):
    return request({"kind": "encumbrance", "target": "pc-1", "load_lb": load_lb, **action},
                   *(creatures or [creature("pc-1")]), phase="out_of_combat")


def identify(method, *creatures, rolls=None, **action):
    return request({"kind": "identify_item", "method": method, **action},
                   *(creatures or [creature("pc-1", skill_proficiencies=["arcana"])]), rolls=rolls, phase="out_of_combat")


def bricks(data, brick):
    return [effect for effect in data.get("effects", []) if effect["brick"] == brick]


def test_package_1_6_0_is_reproducible_and_sealed():
    published = load("resolution_versions/1.6.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.6.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_6_0
    assert {k: v for k, v in published.items() if k != "sha256"} == build_inventory_package(load("resolution_versions/1.5.0.json"))
    base = load("resolution_versions/1.5.0.json")
    assert published["recipes"] == base["recipes"] and published["conditions"] == base["conditions"]
    assert {"encumbrance", "identify_item"} <= set(package["actions"])
    assert package["carrying"]["pounds_per_strength"]["medium"] == 15 and package["carrying"]["over_capacity_speed_feet"] == 5


def test_load_within_capacity_and_warning_before_exceeding(client):
    """BU-10, BU-11 : Force 10, taille moyenne → 150 lb ; ajouter 10 lb à 145 lb prévient d'un dépassement."""
    data = resolve(client, carry(120))["data"]
    assert data["outcome"] == "effects" and data["catalog"] == {"version": "1.10.0", "sha256": PACKAGE_1_10_0}
    [outcome] = bricks(data, "outcome.encumbrance")
    assert outcome == {"brick": "outcome.encumbrance", "creature": "pc-1", "load_lb": 120, "capacity_lb": 150,
                       "drag_lift_push_lb": 300, "status": "within", "warning": False, "rules": ["rule:carrying_capacity"]}
    assert not bricks(data, "effect.speed")
    data = resolve(client, carry(145, adding_lb=10))["data"]
    [outcome] = bricks(data, "outcome.encumbrance")
    assert outcome["status"] == "within" and outcome["after_lb"] == 155 and outcome["after_status"] == "over_capacity"
    assert outcome["warning"] is True
    assert bricks(data, "effect.speed") == [{"brick": "effect.speed", "creature": "pc-1", "max": 5, "rules": ["rule:carrying_capacity"]}]


def test_over_capacity_reduces_speed_and_over_limit_stops_movement(client):
    """BU-10 : au-delà de la capacité, Vitesse 5 pieds au plus ; au-delà du double, la charge ne bouge plus."""
    data = resolve(client, carry(200))["data"]
    assert bricks(data, "outcome.encumbrance")[0]["status"] == "over_capacity"
    assert bricks(data, "effect.speed")[0]["max"] == 5
    data = resolve(client, carry(301))["data"]
    assert bricks(data, "outcome.encumbrance")[0]["status"] == "over_limit"
    assert bricks(data, "effect.speed")[0]["set"] == 0


def test_size_species_and_mount_capacity(client):
    """Petite taille = moyenne ; un Goliath compte une taille de plus ; une monture porte sa capacité fixe (BU-3)."""
    small = resolve(client, carry(10, creature("pc-1", size="small")))["data"]
    assert bricks(small, "outcome.encumbrance")[0]["capacity_lb"] == 150
    goliath = resolve(client, carry(10, creature("pc-1", species="species/goliath")))["data"]
    outcome = bricks(goliath, "outcome.encumbrance")[0]
    assert outcome["capacity_lb"] == 300 and outcome["rules"] == ["rule:carrying_capacity", "rule:powerful_build"]
    mule = resolve(client, carry(400, {"id": "pc-1", "kind": "object", "carrying_capacity_lb": 420}))["data"]
    assert bricks(mule, "outcome.encumbrance")[0]["status"] == "within"


def test_missing_strength_is_referred_and_text_is_cited_in_french(client):
    data = resolve(client, carry(10, {"id": "pc-1"}), lang="fr")["data"]
    assert data["outcome"] == "gm_referral" and data["referral"]["reason"] == "insufficient_context"
    assert data["referral"]["missing"] == ["creature.pc-1.abilities.str"]
    [rule] = data["referral"]["rules"]
    assert rule["ref"] == "rule:carrying_capacity" and "Force" in rule["text_md"]
    resolve(client, carry(10, adding_lb=-1), status=422)


def test_identify_by_spell_or_study(client):
    """BU-13 : sort Identification ou étude pendant un repos court (SRD), malédiction non révélée."""
    data = resolve(client, identify("spell", user="pc-1"))["data"]
    assert bricks(data, "outcome.identification") == [{"brick": "outcome.identification", "method": "spell", "user": "pc-1",
        "identified": True, "curse_revealed": False, "rules": ["rule:identify_magic_item", "spell/identify"]}]
    missing = resolve(client, identify("study", user="pc-1"))["data"]
    assert missing["referral"]["missing"] == ["action.facts.short_rest_completed", "action.facts.physical_contact"]
    interrupted = resolve(client, identify("study", user="pc-1", facts={"short_rest_completed": False, "physical_contact": True}))
    assert bricks(interrupted["data"], "outcome.identification")[0]["identified"] is False
    done = resolve(client, identify("study", user="pc-1", facts={"short_rest_completed": True, "physical_contact": True}))
    assert bricks(done["data"], "outcome.identification")[0]["identified"] is True
    resolve(client, identify("guess"), status=422)


def test_arcana_check_is_proposed_until_the_gm_sets_the_dc(client):
    """BU-13 : test d'Arcanes absent du SRD → renvoi au MJ avec un DD suggéré ; DD fixé par le MJ → jet puis issue."""
    referred = resolve(client, identify("arcana_check", user="pc-1", rarity="rare"))["data"]
    assert referred["outcome"] == "gm_referral" and referred["referral"]["reason"] == "rule_not_validated"
    assert referred["referral"]["suggested_dc"] == 20 and referred["referral"]["status"] == "proposed"
    first = resolve(client, identify("arcana_check", user="pc-1", dc=15))["data"]
    [roll] = first["rolls"]
    assert first["outcome"] == "roll_required" and roll["id"] == "ability_check:pc-1" and roll["skill"] == "arcana"
    assert roll["modifier"] == -1 + 2  # Int 8, maîtrise d'Arcanes
    failed = resolve(client, identify("arcana_check", user="pc-1", dc=15, rolls=[{"id": "ability_check:pc-1", "dice": [10]}]))["data"]
    assert bricks(failed, "outcome.identification")[0]["identified"] is False
    success = resolve(client, identify("arcana_check", user="pc-1", dc=15, rolls=[{"id": "ability_check:pc-1", "dice": [14]}]))["data"]
    assert bricks(success, "outcome.d20_test")[0]["success"] is True
    assert bricks(success, "outcome.identification")[0]["identified"] is True
    assert success["notes"][0]["code"] == "rule_not_validated" and success["notes"][0]["rules"][0]["ref"] == "rule:identify_arcana"


def test_merchant_is_referred_and_older_packages_do_not_know_the_actions(client):
    merchant = resolve(client, identify("merchant"), lang="fr")["data"]
    assert merchant["referral"]["reason"] == "rule_not_validated" and "marchand" in merchant["referral"]["rules"][0]["text_md"]
    pinned = resolve(client, {**carry(10), "catalog_version": "1.5.0"})["data"]
    assert pinned["outcome"] == "gm_referral" and pinned["referral"]["reason"] == "unsupported_action"


def test_rest_and_mcp_answer_identically_for_encumbrance(client):
    body = carry(145, adding_lb=10)
    rest = resolve(client, body)

    async def run():
        result = await client.app.state.mcp.call_tool("resolve_action", {"request": body, "edition": EDITION, "lang": "en"})
        assert not result.is_error
        return result.structured_content
    assert asyncio.run(run()) == rest
