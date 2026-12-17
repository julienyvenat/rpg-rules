"""Moteur de règles, lot 4 : sorts en recettes, coût réel, niveau supérieur, composantes (RM-12 à RM-16)."""
import asyncio
import copy
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine import Engine
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.spell_package import build_spell_package
from rpg_rules.ingest.spell_rules import parse_spell
from .test_core_api import EDITION, client, repo, service_db
from .test_resolution import PACKAGE_1_3_0, PACKAGE_1_10_0, creature, resolve

SRD = Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1"


def ctx(*creatures):
    return {"phase": "combat", "round": 1, "grid": {"distance_per_cell": 5, "unit": "ft"}, "creatures": list(creatures)}


def cast(spell, user, *creatures, rolls=None, **action):
    body = {"context": ctx(*creatures), "action": {"kind": "cast_spell", "spell": spell, "user": user, **action}}
    if rolls is not None:
        body["rolls"] = rolls
    return body


def bricks(data, name):
    return [e for e in data["effects"] if e["brick"] == name]


WIZARD = {**creature("wiz"), "abilities": {"str": 8, "dex": 14, "con": 12, "int": 18, "wis": 10, "cha": 10}, "proficiency_bonus": 3,
          "classes": [{"class": "class/wizard", "level": 9}], "spell_slots": {"1": 4, "2": 3, "3": 3, "4": 3, "5": 1},
          "position": {"x": 0, "y": 0}, "free_hands": 1, "inventory": [{"id": "pouch", "ref": "equipment/component-pouch", "held": True}]}
WARLOCK = {**creature("wlk"), "abilities": {"str": 8, "dex": 14, "con": 12, "int": 10, "wis": 10, "cha": 18}, "proficiency_bonus": 3,
           "classes": [{"class": "class/warlock", "level": 5}], "pact_slots": {"remaining": 2}, "spell_slots": {},
           "invocations": ["invocation/armor_of_shadows", "invocation/gift_of_the_depths"], "position": {"x": 0, "y": 0},
           "free_hands": 0, "inventory": [{"id": "orb", "ref": "equipment/arcane-focus", "held": True}]}
CLERIC = {**creature("clr"), "abilities": {"str": 10, "dex": 10, "con": 14, "int": 10, "wis": 16, "cha": 10}, "proficiency_bonus": 3,
          "classes": [{"class": "class/cleric", "level": 5}], "spell_slots": {"3": 1}, "free_hands": 1,
          "inventory": [{"id": "symbol", "ref": "equipment/holy-symbol", "held": True},
                        {"id": "diamond", "name": "Diamond", "value_gp": 300, "quantity": 1}]}
GOBLINS = [{**creature(f"gob-{i}"), "armor_class": 13, "position": {"x": 10 + i, "y": 0}, "hit_points": {"current": 7, "max": 7, "temp": 0}}
           for i in range(3)]
GUARDS = [{"id": f"guard-{i}", "stat_block": "monster/guard", "position": {"x": 3 + i, "y": 0}} for i in range(2)]
FIREBALL_AREA = {"origin": {"x": 11, "y": 0}}


def test_fireball_level_3_then_5_with_upcast_preview(client):
    """Acceptation : Boule de feu au niveau 3, puis 5 avec l'aperçu des dégâts augmentés, avant de placer la zone."""
    at3 = resolve(client, cast("fireball", "wiz", WIZARD))["data"]
    assert at3["outcome"] == "effects" and at3["catalog"] == {"version": "1.10.0", "sha256": PACKAGE_1_10_0}
    [preview] = at3["effects"]
    assert preview["brick"] == "spell.preview" and preview["status"] == "validated"
    assert preview["cost"] == {"kind": "spell_slot", "slot_level": 3, "remaining": 3}
    assert [o["slot_level"] for o in preview["options"]] == [3, 4, 5]
    assert preview["dc"] == 8 + 3 + 4 and preview["check"] == {"test": "saving_throw", "ability": "dex", "dc": 15, "on_success": "half"}
    assert preview["area"] == {"shape": "sphere", "size_feet": 20} and preview["range"] == {"kind": "feet", "feet": 150}
    assert preview["on_failure"][0]["text"] == "8d6" and "upgrade" not in preview
    assert preview["components"]["checked"] == {"v": True, "s": True, "m": {"item": "pouch", "by": "focus"}}
    assert preview["concentration"] is False and preview["gm_notes"][0].startswith("Flammable objects")

    at5 = resolve(client, cast("fireball", "wiz", WIZARD, slot_level=5))["data"]
    [preview] = at5["effects"]
    assert preview["slot_level"] == 5 and preview["cost"]["kind"] == "spell_slot" and preview["cost"]["slot_level"] == 5
    assert preview["on_failure"][0]["dice"] == {"count": 10, "faces": 6} and preview["upgrade"] == {"from": ["8d6"], "to": ["10d6"]}

    placed = cast("fireball", "wiz", WIZARD, *GOBLINS, slot_level=5, area=FIREBALL_AREA)
    first = resolve(client, placed)["data"]
    assert first["outcome"] == "roll_required"
    rolls = {r["id"]: r for r in first["rolls"]}
    assert set(rolls) == {"saving_throw:gob-0", "saving_throw:gob-1", "saving_throw:gob-2", "damage:0"}
    assert rolls["saving_throw:gob-1"]["target"] == {"kind": "dc", "value": 15} and rolls["saving_throw:gob-1"]["ability"] == "dex"
    assert rolls["damage:0"]["dice"] == {"count": 10, "faces": 6, "keep": "sum"} and rolls["damage:0"]["damage_type"] == "fire"

    saves = [{"id": "saving_throw:gob-0", "dice": [3]}, {"id": "saving_throw:gob-1", "dice": [18]}, {"id": "saving_throw:gob-2", "dice": [13]}]
    done = resolve(client, {**placed, "rolls": [*saves, {"id": "damage:0", "dice": [4]*10}]})["data"]
    assert done["outcome"] == "effects"
    [spent] = bricks(done, "resource.spend")
    assert spent == {"brick": "resource.spend", "creature": "wiz", "resource": "spell_slot", "slot_level": 5}
    assert bricks(done, "spell.cast")[0]["slot_level"] == 5
    damage = {e["creature"]: e for e in bricks(done, "outcome.damage")}
    assert [damage[g]["result"] for g in ("gob-0", "gob-1", "gob-2")] == ["full", "half", "half"]
    assert [damage[g]["total"] for g in ("gob-0", "gob-1", "gob-2")] == [40, 20, 20]
    assert damage["gob-0"]["hit_points"]["after"]["current"] == 0 and damage["gob-0"]["recipe"] == "spell/fireball"


def test_fireball_needs_a_slot_of_its_level(client):
    """Acceptation : lancement refusé sans emplacement disponible, avec la raison."""
    empty = {**WIZARD, "spell_slots": {"1": 4, "2": 3, "3": 0}}
    [refusal] = resolve(client, cast("fireball", "wiz", empty))["data"]["effects"]
    assert refusal["brick"] == "spell.refusal" and refusal["reason"] == "no_spell_slot" and refusal["options"] == []
    assert refusal["rules"] == ["rule:casting_spells"]
    [below] = resolve(client, cast("fireball", "wiz", WIZARD, slot_level=2))["data"]["effects"]
    assert below["reason"] == "slot_below_spell_level"
    [none_at_4] = resolve(client, cast("fireball", "wiz", {**WIZARD, "spell_slots": {"3": 1}}, slot_level=4))["data"]["effects"]
    assert none_at_4["reason"] == "no_spell_slot"
    [pact] = resolve(client, cast("hold-person", "wlk", {**WARLOCK, "pact_slots": {"remaining": 0}}))["data"]["effects"]
    assert pact["brick"] == "spell.refusal" and pact["reason"] == "no_spell_slot"
    unprepared = resolve(client, cast("fireball", "wiz", {**WIZARD, "prepared_spells": ["spell/magic-missile"]}))["data"]
    assert unprepared["effects"][0]["reason"] == "not_prepared"


def test_warlock_pact_slot_upcasts_and_concentration(client):
    """Acceptation : l'occultiste lance avec un emplacement de pacte (niveau déduit du niveau d'occultiste)."""
    [preview] = resolve(client, cast("hold-person", "wlk", WARLOCK))["data"]["effects"]
    assert preview["cost"] == {"kind": "pact_slot", "slot_level": 3, "remaining": 2}
    assert preview["dc"] == 15 and preview["targets"] == {"count": 2, "creature_type": "humanoid"}
    assert preview["upgrade"] == {"targets_from": 1, "targets_to": 2} and preview["conditions"] == ["condition/paralyzed"]
    assert preview["concentration"] is True and preview["duration"]["seconds"] == 60
    assert "rule:concentration" in preview["rules"]
    # Le focaliseur tenu suffit pour la composante somatique, sans main libre.
    assert preview["components"]["checked"]["s"] is True

    concentrating = {**WARLOCK, "concentrating_on": "spell/hex"}
    body = cast("hold-person", "wlk", concentrating, *GUARDS, targets=["guard-0", "guard-1"])
    first = resolve(client, body)["data"]
    assert first["outcome"] == "roll_required" and {r["id"] for r in first["rolls"]} == {"saving_throw:guard-0", "saving_throw:guard-1"}
    done = resolve(client, {**body, "rolls": [{"id": "saving_throw:guard-0", "dice": [2]}, {"id": "saving_throw:guard-1", "dice": [19]}]})["data"]
    assert bricks(done, "resource.spend") == [{"brick": "resource.spend", "creature": "wlk", "resource": "pact_slot", "slot_level": 3}]
    [ended] = [e for e in bricks(done, "effect.breaks_concentration") if e["creature"] == "wlk"]
    assert ended["ended"] == "spell/hex"
    paralyzed = [e for e in bricks(done, "effect.apply_condition") if e["condition"] == "condition/paralyzed"]
    assert [e["creature"] for e in paralyzed] == ["guard-0"]
    triggers = paralyzed[0]["end_triggers"]
    assert {"brick": "end.repeat_save", "ability": "wis", "dc": 15, "when": "turn_end"} in triggers
    assert {"brick": "end.concentration", "creature": "source"} in triggers and {"brick": "end.duration", "seconds": 60} in triggers


def test_at_will_spells_cost_nothing(client):
    """Acceptation : sort à volonté sans coût (sort mineur, manifestation occulte)."""
    bolt = cast("fire-bolt", "wiz", WIZARD, GOBLINS[0], targets=["gob-0"])
    [attack] = resolve(client, bolt)["data"]["rolls"]
    assert attack["test"] == "attack_roll" and attack["modifier"] == 7 and attack["target"] == {"kind": "ac", "value": 13, "creature": "gob-0"}
    hit = [{"id": attack["id"], "dice": [15]}]
    [damage] = resolve(client, {**bolt, "rolls": hit})["data"]["rolls"]
    assert damage["dice"] == {"count": 2, "faces": 10, "keep": "sum"}  # sort mineur au niveau 9 : 2d10
    done = resolve(client, {**bolt, "rolls": [*hit, {"id": damage["id"], "dice": [6, 4]}]})["data"]
    assert bricks(done, "resource.spend") == [] and bricks(done, "spell.cast")[0]["slot_level"] == 0
    assert bricks(done, "outcome.damage")[0]["total"] == 10

    armor = resolve(client, cast("mage-armor", "wlk", WARLOCK))["data"]
    assert armor["outcome"] == "gm_referral" and armor["referral"]["reason"] == "recipe_not_validated"
    cost = armor["referral"]["cast"]["preview"]["cost"]
    assert cost["kind"] == "free" and cost["source"] == "invocation/armor_of_shadows" and cost["uses"] == "at_will"
    # Sort de la manifestation : le focaliseur de l'occultiste convient.
    assert armor["referral"]["cast"]["preview"]["components"]["checked"]["m"] == {"item": "orb", "by": "focus"}
    assert [e["brick"] for e in armor["referral"]["cast"]["effects"]] == ["spell.cast"]
    assert armor["referral"]["rules"][0]["title"] == "Mage Armor" and armor["referral"]["rules"][0]["text_md"]
    [self_only] = resolve(client, cast("mage-armor", "wlk", WARLOCK, *GUARDS[:1], targets=["guard-0"]))["data"]["effects"]
    assert self_only["reason"] == "self_only"

    # Usage limité par repos long : dépensé, puis indisponible quand la fiche indique 0 restant.
    once = resolve(client, cast("water-breathing", "wlk", WARLOCK, resource="free"))["data"]["referral"]["cast"]["effects"]
    assert {"brick": "resource.spend", "creature": "wlk", "resource": "free", "slot_level": 3,
            "source": "invocation/gift_of_the_depths"} in once
    used = {**WARLOCK, "free_casts": [{"spell": "spell/water-breathing", "source": "invocation/gift_of_the_depths", "remaining": 0}]}
    [refusal] = resolve(client, cast("water-breathing", "wlk", used, resource="free"))["data"]["effects"]
    assert refusal["reason"] == "no_free_cast"
    # Lancement gratuit accordé par une autre capacité, décrit par la fiche.
    feat = {**WIZARD, "spell_slots": {}, "free_casts": [{"spell": "spell/misty-step", "source": "feat/fey-touched", "remaining": 1}]}
    cost = resolve(client, cast("misty-step", "wiz", feat))["data"]["referral"]["cast"]["preview"]["cost"]
    assert cost["kind"] == "free" and cost["source"] == "feat/fey-touched" and cost["uses"] == "limited"


def test_consumed_material_asks_for_confirmation(client):
    """Acceptation : une composante matérielle consommée est signalée pour confirmation avant d'être retirée."""
    first = resolve(client, cast("revivify", "clr", CLERIC))["data"]
    preview, confirmation = first["effects"]
    assert preview["brick"] == "spell.preview" and preview["components"]["checked"]["m"] == {"item": "diamond", "by": "name"}
    assert confirmation["brick"] == "spell.confirmation" and confirmation["confirm_with"] == "action.confirm_consumption"
    assert confirmation["consume"] == [{"brick": "item.consume", "creature": "clr", "item": "diamond", "quantity": 1, "spell": "spell/revivify"}]
    confirmed = resolve(client, cast("revivify", "clr", CLERIC, confirm_consumption=True))["data"]
    # Recette non validée : renvoi au MJ avec le texte, et les ressources à dépenser une fois le sort tranché.
    assert confirmed["outcome"] == "gm_referral" and confirmed["referral"]["reason"] == "recipe_not_validated"
    assert [e["brick"] for e in confirmed["referral"]["cast"]["effects"]] == ["spell.cast", "resource.spend", "item.consume"]

    cheap = {**CLERIC, "inventory": [CLERIC["inventory"][0], {"id": "small", "name": "Diamond", "value_gp": 50}]}
    [refusal] = resolve(client, cast("revivify", "clr", cheap))["data"]["effects"]
    assert refusal["reason"] == "material_component" and refusal["components"]["cost_gp"] == 300
    tagged = {**CLERIC, "inventory": [CLERIC["inventory"][0], {"id": "gem", "name": "Gemme", "component_for": ["spell/revivify"]}]}
    assert resolve(client, cast("revivify", "clr", tagged))["data"]["effects"][1]["consume"][0]["item"] == "gem"


def test_component_checks_and_doubts(client):
    """Composantes V, S, M vérifiées avec les états et l'inventaire ; en cas de doute, renvoi au MJ."""
    unknown = {**CLERIC, "inventory": [CLERIC["inventory"][0], {"id": "d1", "name": "Diamond"}, {"id": "d2", "name": "Big diamond"}]}
    doubt = resolve(client, cast("revivify", "clr", unknown))["data"]
    assert doubt["outcome"] == "gm_referral" and doubt["referral"]["reason"] == "material_unidentified"
    assert doubt["referral"]["items"] == ["d1", "d2"] and doubt["referral"]["rules"][0]["title"] == "Revivify"

    staff = {**WIZARD, "inventory": [{"id": "staff", "name": "Bâton gravé", "focus": True, "held": True}]}
    focus = resolve(client, cast("fireball", "wiz", staff))["data"]
    assert focus["outcome"] == "gm_referral" and focus["referral"]["reason"] == "focus_unidentified"
    assert focus["referral"]["items"] == ["staff"]

    [no_focus] = resolve(client, cast("fireball", "wiz", {**WIZARD, "inventory": []}))["data"]["effects"]
    assert no_focus["reason"] == "material_component"
    [no_hand] = resolve(client, cast("fire-bolt", "wiz", {**WIZARD, "free_hands": 0}, GOBLINS[0], targets=["gob-0"]))["data"]["effects"]
    assert no_hand["reason"] == "somatic_component"
    silenced = {**WIZARD, "conditions": [{"id": "incapacitated", "source": "trap"}]}
    [mute] = resolve(client, cast("fire-bolt", "wiz", silenced, GOBLINS[0], targets=["gob-0"]))["data"]["effects"]
    assert mute["reason"] == "verbal_component" and mute["components"]["conditions"] == ["condition/incapacitated"]

    # Inventaire ou mains non transmis : la composante n'est pas vérifiée, c'est signalé sans bloquer.
    bare = {k: v for k, v in WIZARD.items() if k not in ("inventory", "free_hands")}
    [preview] = resolve(client, cast("fireball", "wiz", bare))["data"]["effects"]
    assert preview["components"]["unverified"] == ["m", "s"]


def test_spell_context_and_contract(client):
    missing = {k: v for k, v in WIZARD.items() if k not in ("abilities", "proficiency_bonus")}
    referral = resolve(client, cast("fireball", "wiz", missing))["data"]
    assert referral["referral"]["reason"] == "insufficient_context"
    assert set(referral["referral"]["missing"]) == {"context.creatures[wiz].abilities.int", "context.creatures[wiz].proficiency_bonus"}
    # La fiche peut fournir le DD et le bonus d'attaque calculés (objets magiques compris).
    [preview] = resolve(client, cast("fireball", "wiz", {**missing, "spell_save_dc": 17, "spell_attack_bonus": 9}))["data"]["effects"]
    assert preview["dc"] == 17 and preview["check"]["dc"] == 17
    [ritual] = resolve(client, cast("fireball", "wiz", WIZARD, ritual=True))["data"]["effects"]
    assert ritual["reason"] == "not_a_ritual"
    detect = resolve(client, cast("detect-magic", "wiz", {**WIZARD, "spell_slots": {}}, ritual=True))["data"]["referral"]["cast"]
    assert detect["preview"]["cost"] == {"kind": "ritual", "slot_level": 1, "extra_casting_seconds": 600}
    assert "resource.spend" not in [e["brick"] for e in detect["effects"]]
    for action, code in [({"spell": "not-a-spell"}, 422), ({"spell": "fire-bolt", "slot_level": 1}, 422),
                         ({"spell": "fireball", "user": "ghost"}, 422), ({"spell": "fireball", "casting_class": "druid"}, 422)]:
        body = cast(action.pop("spell"), action.pop("user", "wiz"), WIZARD, **action)
        resolve(client, body, status=code)
    assert resolve(client, {**cast("fireball", "wiz", WIZARD), "catalog_version": "1.2.0"})["data"]["referral"]["reason"] == "unsupported_action"
    assert resolve(client, {"context": ctx(GUARDS[0]), "action": {"kind": "recipe", "recipe": "spell/fireball", "user": "guard-0"}},
                   status=422)


@pytest.mark.parametrize("spell,shape", [
    ("fireball", {"area": {"shape": "sphere", "size_feet": 20}, "check": {"test": "saving_throw", "ability": "dex", "dc": "spell_save_dc", "on_success": "half"},
                  "higher_levels": {"base_level": 3, "applies_to": "on_failure", "dice_per_level": [{"part": 0, "count": 1, "faces": 6}]}}),
    ("cure-wounds", {"healing": [{"brick": "healing.roll", "dice": {"count": 2, "faces": 8}, "bonus": "spellcasting_modifier"}], "targets": {"count": 1}}),
    ("fire-bolt", {"check": {"test": "attack_roll", "kind": "ranged", "bonus": "spell_attack"},
                   "cantrip_upgrade": {"applies_to": "on_hit", "part": 0, "dice_by_level": {"1": 1, "5": 2, "11": 3, "17": 4}}}),
])
def test_spell_grammar(spell, shape):
    entity = next(e for e in json.loads((SRD / "entities/spell.json").read_text(encoding="utf-8")) if e["id"] == "spell/" + spell)
    recipe, status = parse_spell(entity)
    assert status == "validated" and shape.items() <= recipe.items()


def test_package_1_3_0_is_reproducible_and_sealed():
    load = lambda name: json.loads((SRD / name).read_text(encoding="utf-8"))
    published = load("resolution_versions/1.3.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.3.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_3_0
    built = build_spell_package(load("resolution_versions/1.2.0.json"), load("entities/spell.json"), load("entities/class.json"),
                                load("character_mechanics.json")["mechanics"])
    assert {k: v for k, v in published.items() if k != "sha256"} == built
    spells = {k: r for k, r in package["recipes"].items() if r.get("activation") == "spell"}
    assert len(spells) == 339 and {r["status"] for r in spells.values()} == {"validated", "proposed", "text_only"}
    assert spells["spell/fireball"]["history"][0]["version"] == "1.3.0"
    casting = package["spellcasting"]
    assert casting["save_dc_base"] == 8 and casting["class_ability"]["warlock"] == "cha"
    assert casting["pact_magic"]["slot_level_by_class_level"]["5"] == 3 and casting["focus"]["wizard"] == ["equipment/arcane-focus", "spellbook"]
    assert casting["free_casts"]["invocation/armor_of_shadows"] == {"spell": "spell/mage-armor", "uses": "at_will", "self_only": True,
                                                                     "minimum_class_level": 1, "class": "warlock"}


CASES = [cast("fireball", "wiz", WIZARD, slot_level=5),
         cast("fireball", "wiz", WIZARD, *GOBLINS, area=FIREBALL_AREA,
              rolls=[{"id": f"saving_throw:gob-{i}", "dice": [10 + i]} for i in range(3)] + [{"id": "damage:0", "total": 28}]),
         cast("hold-person", "wlk", WARLOCK),
         cast("revivify", "clr", CLERIC),
         cast("fireball", "wiz", {**WIZARD, "spell_slots": {}})]


def test_same_inputs_same_answer_lot_4(client, repo):
    for body in CASES:
        answers = {json.dumps(resolve(client, copy.deepcopy(body)), sort_keys=True) for _ in range(3)}
        answers.add(json.dumps(Engine(repo, DEFAULT_DATA).resolve(EDITION, copy.deepcopy(body)), sort_keys=True))
        assert len(answers) == 1


def test_rest_and_mcp_answer_identically_lot_4(client):
    async def check():
        server = client.app.state.mcp
        for body in CASES:
            for lang in ("en", "fr"):
                result = await server.call_tool("resolve_action", {"request": body, "edition": EDITION, "lang": lang})
                assert not result.is_error
                assert result.structured_content == resolve(client, body, lang)
    asyncio.run(check())


def test_fireball_latency(repo):
    engine = Engine(repo, DEFAULT_DATA)
    timings = []
    for _ in range(10):
        started = perf_counter()
        engine.resolve(EDITION, copy.deepcopy(CASES[1]))
        timings.append(perf_counter() - started)
    assert median(timings) < 0.2
