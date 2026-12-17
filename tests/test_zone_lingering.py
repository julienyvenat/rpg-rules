"""Zones durables (CDC Zones d'effet, lot 4, ZE-12 à ZE-15) : paquet 1.4.0, recettes `lingering` et action `zone_trigger`."""
import json

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.spell_rules import parse_spell
from rpg_rules.ingest.zone_package import build_zone_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_4_0, PACKAGE_1_11_0, resolve
from .test_spells import GOBLINS, SRD, WIZARD, bricks, cast, ctx

CLOUD = {"origin": {"x": 12, "y": 0}}


def spell(ident):
    return next(e for e in json.loads((SRD / "entities/spell.json").read_text(encoding="utf-8")) if e["id"] == "spell/" + ident)


def trigger(spell_id, kind, creature, *creatures, rolls=None, **action):
    body = {"context": ctx(WIZARD, *creatures), "action": {"kind": "zone_trigger", "spell": spell_id, "user": "wiz",
                                                           "event": {"type": kind, "creature": creature}, **action}}
    if rolls is not None:
        body["rolls"] = rolls
    return body


def test_grammar_reads_lingering_areas_only_from_1_4_0():
    """Nuage nauséabond : effet propre au début du tour ; Brume mortelle : l'effet du lancement se répète, une fois par tour."""
    assert parse_spell(spell("stinking-cloud")) == ({}, "text_only")  # 1.3.0 inchangé
    stinking, status = parse_spell(spell("stinking-cloud"), lingering=True)
    assert status == "validated" and stinking["area"] == {"shape": "sphere", "size_feet": 20} and "check" not in stinking
    assert stinking["lingering"] == {"triggers": ["turn_start"], "effect": "own",
        "check": {"test": "saving_throw", "ability": "con", "dc": "spell_save_dc", "on_success": "none"},
        "on_failure_conditions": [{"brick": "effect.apply_condition", "condition": "condition/poisoned",
                                   "end_triggers": [{"brick": "end.turn_end", "creature": "self"}]}]}
    assert "While Poisoned in this way, the creature can’t take an action or a Bonus Action." in stinking["gm_notes"]
    cloudkill, status = parse_spell(spell("cloudkill"), lingering=True)
    assert status == "validated" and cloudkill["check"]["ability"] == "con" and cloudkill["lingering"] == {
        "triggers": ["enter", "turn_end", "moved_into"], "effect": "cast", "once_per_turn": True,
        "moves": {"feet": 10, "when": "user_turn_start", "direction": "away_from_user"}}
    # Une phrase non reconnue garde la recette proposée (Rayon de lune : forme changée).
    assert parse_spell(spell("moonbeam"), lingering=True)[1] == "proposed"


def test_package_1_4_0_is_reproducible_and_sealed():
    load = lambda name: json.loads((SRD / name).read_text(encoding="utf-8"))
    published = load("resolution_versions/1.4.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.4.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_4_0
    assert {k: v for k, v in published.items() if k != "sha256"} == build_zone_package(load("resolution_versions/1.3.0.json"),
                                                                                       load("entities/spell.json"))
    base = load("resolution_versions/1.3.0.json")["recipes"]
    changed = sorted(k for k, r in package["recipes"].items() if r != base[k])
    assert changed == ["spell/cloudkill", "spell/incendiary-cloud", "spell/insect-plague", "spell/moonbeam", "spell/stinking-cloud"]
    assert [h["version"] for h in package["recipes"]["spell/stinking-cloud"]["history"]] == ["1.3.0", "1.4.0"]
    assert "zone_trigger" in package["actions"] and package["zones"]["lingering_triggers"] == ["enter", "turn_start", "turn_end", "moved_into"]


def test_cast_stinking_cloud_announces_a_lingering_area_without_saving_now(client):
    """ZE-12 : le lancement place la zone (concentration, durée) ; personne ne sauvegarde avant le début de son tour."""
    preview = resolve(client, cast("stinking-cloud", "wiz", WIZARD))["data"]
    assert preview["catalog"] == {"version": "1.11.0", "sha256": PACKAGE_1_11_0}
    [plan] = preview["effects"]
    assert plan["area"] == {"shape": "sphere", "size_feet": 20} and plan["range"] == {"kind": "feet", "feet": 90}
    assert plan["lingering"] == {"triggers": ["turn_start"], "once_per_turn": False} and plan["concentration"] is True
    data = resolve(client, cast("stinking-cloud", "wiz", WIZARD, *GOBLINS, area=CLOUD))["data"]
    assert data["outcome"] == "effects" and not bricks(data, "outcome.d20_test") and not bricks(data, "effect.apply_condition")
    [spent] = bricks(data, "spell.cast")
    assert spent["lingering"] == plan["lingering"] and spent["duration"]["seconds"] == 60 and spent["concentration"] is True
    assert {t["creature"] for t in bricks(data, "outcome.zone")[0]["touched"]} == {"gob-0", "gob-1", "gob-2"}


def test_turn_start_in_stinking_cloud_poisons_until_the_end_of_that_turn(client):
    """ZE-13 : une créature qui commence son tour dans le nuage sauvegarde (Constitution, DD du lanceur) ; ratée,
    elle est Empoisonnée jusqu'à la fin de ce tour, et l'état tombe aussi avec la concentration ou la durée du sort."""
    first = resolve(client, trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS))["data"]
    assert first["outcome"] == "roll_required"
    [save] = first["rolls"]
    assert save["id"] == "saving_throw:gob-0" and save["target"]["value"] == 15 and save["ability"] == "con"
    failed = resolve(client, trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS, rolls=[{"id": "saving_throw:gob-0", "dice": [3]}]))["data"]
    [header] = bricks(failed, "outcome.zone_trigger")
    assert header["triggered"] is True and header["creatures"] == ["gob-0"] and header["trigger"] == "turn_start"
    assert not bricks(failed, "spell.cast") and not bricks(failed, "resource.spend")  # le sort n'est pas relancé
    [poisoned] = bricks(failed, "effect.apply_condition")
    assert poisoned["creature"] == "gob-0" and poisoned["condition"] == "condition/poisoned"
    ends = {t["brick"]: t for t in poisoned["end_triggers"]}
    assert ends["end.turn_end"]["creature"] == "self" and ends["end.concentration"]["creature"] == "source"
    assert ends["end.duration"]["seconds"] == 60 and poisoned["source"] == "wiz"
    saved = resolve(client, trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS, rolls=[{"id": "saving_throw:gob-0", "dice": [18]}]))["data"]
    assert not bricks(saved, "effect.apply_condition")
    # La table signale aussi l'entrée : selon la recette du SRD 5.2.1, le nuage n'agit qu'au début du tour.
    entered = resolve(client, trigger("stinking-cloud", "enter", "gob-1", *GOBLINS))["data"]
    assert entered["outcome"] == "effects" and [e["triggered"] for e in entered["effects"]] == [False]


def test_poisoned_by_the_cloud_ends_at_turn_end_and_with_concentration(client):
    """ZE-14 côté règles : l'état posé par la zone prend fin à la fin du tour, ou quand la concentration est rompue."""
    failed = resolve(client, trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS, rolls=[{"id": "saving_throw:gob-0", "dice": [3]}]))["data"]
    poisoned = {**GOBLINS[0], "conditions": failed["conditions"]["gob-0"]}
    for event in ({"type": "turn_end", "creature": "gob-0"}, {"type": "concentration_ended", "creature": "wiz"}):
        body = {"context": ctx(WIZARD, poisoned), "action": {"kind": "condition_event", "event": event}}
        ended = resolve(client, body)["data"]
        assert [(e["creature"], e["condition"]) for e in bricks(ended, "effect.remove_condition")] == [("gob-0", "condition/poisoned")]


def test_cloudkill_repeats_its_cast_effect_on_entry_once_per_turn(client):
    first = resolve(client, trigger("cloudkill", "enter", "gob-1", *GOBLINS, slot_level=5))["data"]
    assert [r["id"] for r in first["rolls"]] == ["saving_throw:gob-1", "damage:0"]
    rolls = [{"id": "saving_throw:gob-1", "dice": [2]}, {"id": "damage:0", "total": 22}]
    hit = resolve(client, trigger("cloudkill", "enter", "gob-1", *GOBLINS, slot_level=5, rolls=rolls))["data"]
    assert bricks(hit, "outcome.zone_trigger")[0]["once_per_turn"] is True
    [damage] = bricks(hit, "outcome.damage")
    assert damage["creature"] == "gob-1" and damage["total"] == 22
    # Emplacement de niveau 6 : un dé de plus, comme au lancement.
    upcast = resolve(client, trigger("cloudkill", "turn_end", "gob-1", *GOBLINS, slot_level=6))["data"]
    assert next(r for r in upcast["rolls"] if r["id"] == "damage:0")["dice"]["count"] == 6


def test_zone_trigger_refusals_and_referrals(client):
    proposed = resolve(client, trigger("moonbeam", "enter", "gob-0", *GOBLINS))["data"]
    assert proposed["outcome"] == "gm_referral" and proposed["referral"]["reason"] == "recipe_not_validated"
    instant = resolve(client, trigger("fireball", "enter", "gob-0", *GOBLINS))["data"]
    assert [e["triggered"] for e in instant["effects"]] == [False]  # une zone instantanée ne dure pas
    resolve(client, trigger("stinking-cloud", "falls_asleep", "gob-0", *GOBLINS), status=422)
    resolve(client, trigger("stinking-cloud", "enter", "nobody", *GOBLINS), status=422)
    pinned = resolve(client, {**trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS), "catalog_version": "1.3.0"})["data"]
    assert pinned["referral"]["reason"] == "unsupported_action"


def test_a_condition_the_rules_do_not_encode_on_the_caster_does_not_stop_the_zone(client):
    """Revue : la zone agit sur ses cibles ; un état non traduit porté par le lanceur ne la renvoie pas au MJ."""
    caster = {**WIZARD, "conditions": [{"id": "condition/dazed", "applied_at": 0}]}
    body = trigger("stinking-cloud", "turn_start", "gob-0", *GOBLINS)
    body["context"] = ctx(caster, *GOBLINS)
    first = resolve(client, body)["data"]
    assert first["outcome"] == "roll_required", first.get("referral")
