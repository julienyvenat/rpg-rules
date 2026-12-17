"""Moteur de règles, lots 2 et 6 : états du SRD en briques (effets, fin, cumul, états inclus) et temps de jeu."""
import asyncio
import copy
import json
import shutil

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine import Engine
from rpg_rules.engine.package import content_hash, load_packages
from .test_core_api import EDITION, client, repo, service_db
from .test_resolution import URL, creature, request, resolve

GOBLIN = {"id": "goblin-1", "kind": "monster", "armor_class": 15}


def act(client, action, *creatures, lang="en", status=200, rolls=None, **context):
    body = request(action, *creatures, rolls=rolls, **context)
    answer = resolve(client, body, lang=lang, status=status)
    return answer["data"] if status == 200 else answer


def bricks(data, name):
    return [e for e in data["effects"] if e["brick"] == name]


def conditions_of(data, cid):
    return data["conditions"][cid]


# --- RM-10 : états inclus ---------------------------------------------------------------------------------------

def test_unconscious_includes_incapacitated_and_prone_and_prone_persists(client):
    knocked = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "unconscious", "source": "goblin-1"},
                  creature("pc-1"), GOBLIN, clock_seconds=100)
    assert knocked["outcome"] == "effects"
    applied = [(e["condition"], e["parent"]) for e in bricks(knocked, "effect.apply_condition")]
    assert applied == [("condition/unconscious", None),
                       ("condition/incapacitated", "condition/unconscious@goblin-1"),
                       ("condition/prone", "condition/unconscious@goblin-1")]
    assert bricks(knocked, "effect.drop_held")[0]["creature"] == "pc-1"
    assert bricks(knocked, "effect.breaks_concentration")[0]["from"] == "condition/incapacitated"
    stored = conditions_of(knocked, "pc-1")
    assert [c["id"] for c in stored] == ["condition/unconscious", "condition/incapacitated", "condition/prone"]

    # Réveil : neutralisé prend fin avec l'état principal, à terre persiste (SRD : « you remain Prone »).
    woken = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "unconscious"},
                creature("pc-1", conditions=stored), GOBLIN)
    removed = [(e["condition"], e["reason"]) for e in bricks(woken, "effect.remove_condition")]
    assert removed == [("condition/unconscious", "removed"), ("condition/incapacitated", "parent_ended"), ("condition/prone", "parent_ended")]
    [persisted] = bricks(woken, "effect.apply_condition")
    assert persisted["condition"] == "condition/prone" and persisted["persisted_from"] == "condition/unconscious@goblin-1"
    assert [(c["id"], c["instance"], c["parent"]) for c in conditions_of(woken, "pc-1")] == [
        ("condition/prone", "condition/prone@goblin-1", None)]

    # Même résultat si la table n'a conservé que l'état principal : les états inclus sont déduits de la recette.
    minimal = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "unconscious"},
                  creature("pc-1", conditions=[{"id": "unconscious", "source": "goblin-1"}]), GOBLIN)
    assert [c["id"] for c in conditions_of(minimal, "pc-1")] == ["condition/prone"]


def test_included_condition_also_set_by_another_source_persists(client):
    pc = creature("pc-1", conditions=[{"id": "unconscious", "source": "goblin-1"}, {"id": "incapacitated", "source": "wizard-1"}])
    woken = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "condition/unconscious"}, pc)
    assert [(c["id"], c["source"]) for c in conditions_of(woken, "pc-1")] == [
        ("condition/incapacitated", "wizard-1"), ("condition/prone", "goblin-1")]
    absent = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "incapacitated"}, creature("pc-1"))
    assert absent["effects"] == [] and absent["notes"][0]["code"] == "not_present"
    included = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "incapacitated"},
                   creature("pc-1", conditions=[{"id": "stunned", "source": "monk"}]))
    assert included["notes"][0]["code"] == "included_by_other_condition"


# --- effets sur les tests d20 -------------------------------------------------------------------------------------

def test_unconscious_d20_effects(client):
    sleeper = creature("pc-1", conditions=[{"id": "unconscious", "source": "spell"}], position={"x": 0, "y": 0}, armor_class=12)
    save = act(client, {"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]}, sleeper)
    assert save["outcome"] == "effects"
    [effect] = save["effects"]
    assert effect["automatic"] == "fail" and effect["success"] is False and effect["dice"] == []
    assert effect["automatic_sources"] == ["condition/unconscious"]
    wis = act(client, {"kind": "saving_throw", "ability": "wis", "dc": 12, "rollers": ["pc-1"]}, sleeper)
    assert wis["outcome"] == "roll_required"

    attack = {"kind": "attack_roll", "rollers": [{"creature": "orc", "modifier": 5}], "target": "pc-1"}
    near = {"id": "orc", "position": {"x": 1, "y": 1}}  # positions en cases de 5 pieds, comme les jetons
    pending = act(client, attack, sleeper, near)["rolls"][0]
    assert pending["mode"] == "advantage" and set(pending["advantage_sources"]) == {"condition/unconscious", "condition/prone"}
    assert pending["critical_sources"] == ["condition/unconscious"]
    hit = act(client, attack, sleeper, near, rolls=[{"id": "attack_roll:orc", "dice": [3, 12]}])["effects"][0]
    assert hit["success"] is True and hit["critical"] is True and hit["natural"] is None
    miss = act(client, attack, sleeper, near, rolls=[{"id": "attack_roll:orc", "dice": [2, 3]}])["effects"][0]
    assert miss["success"] is False and miss["critical"] is False

    far = act(client, attack, sleeper, {"id": "orc", "position": {"x": 6, "y": 0}})["rolls"][0]
    assert far["mode"] == "normal" and far["disadvantage_sources"] == ["condition/prone"] and far["critical_sources"] == []
    unknown = act(client, attack, creature("pc-1", conditions=[{"id": "unconscious"}], armor_class=12), {"id": "orc"})
    assert unknown["outcome"] == "gm_referral" and unknown["referral"]["missing"] == ["action.facts.attacker_within_5ft"]
    told = act(client, {**attack, "facts": {"attacker_within_5ft": False}}, creature("pc-1", conditions=[{"id": "unconscious"}], armor_class=12), {"id": "orc"})
    assert told["rolls"][0]["mode"] == "normal"


def test_conditions_on_d20_tests(client):
    def roll(action, *creatures):
        data = act(client, action, *creatures)
        return data["rolls"][0] if data["outcome"] == "roll_required" else data["referral"] if data["outcome"] == "gm_referral" else data

    check = {"kind": "ability_check", "ability": "wis", "skill": "perception", "dc": 15, "rollers": ["pc-1"]}
    blind = creature("pc-1", conditions=[{"id": "blinded"}])
    assert roll(check, blind)["missing"] == ["action.facts.requires_sight"]
    assert roll({**check, "facts": {"requires_sight": False}}, blind)["mode"] == "normal"
    assert roll({**check, "facts": {"requires_sight": True}}, blind)["effects"][0]["automatic"] == "fail"
    deaf = creature("pc-1", conditions=[{"id": "deafened"}])
    assert roll({**check, "facts": {"requires_hearing": True}}, deaf)["effects"][0]["automatic"] == "fail"
    assert roll({**check, "facts": {"requires_hearing": False}}, deaf)["mode"] == "normal"

    attack = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 4}], "target": "goblin-1"}
    assert roll(attack, creature("pc-1", conditions=[{"id": "poisoned"}]), GOBLIN)["disadvantage_sources"] == ["condition/poisoned"]
    scared = creature("pc-1", conditions=[{"id": "frightened", "source": "dragon"}])
    assert roll(attack, scared, GOBLIN)["missing"] == ["action.facts.fear_source_in_sight"]
    assert roll({**attack, "facts": {"fear_source_in_sight": True}}, scared, GOBLIN)["mode"] == "disadvantage"
    assert roll({**attack, "facts": {"fear_source_in_sight": False}}, scared, GOBLIN)["mode"] == "normal"

    grappled = creature("pc-1", conditions=[{"id": "grappled", "source": "goblin-1"}])
    assert roll(attack, grappled, GOBLIN)["mode"] == "normal"
    assert roll(attack, creature("pc-1", conditions=[{"id": "grappled"}]), GOBLIN)["missing"] == [
        "context.creatures[pc-1].conditions[condition/grappled].source"]
    # Pétrifié immunise contre empoisonné : un empoisonnement déjà posé n'a plus d'effet.
    statue = creature("pc-1", conditions=[{"id": "poisoned"}, {"id": "petrified"}])
    assert roll({"kind": "ability_check", "ability": "str", "dc": 10, "rollers": ["pc-1"]}, statue)["mode"] == "normal"
    assert roll({**attack, "target": "orc"}, grappled, GOBLIN, {"id": "orc", "armor_class": 13})["mode"] == "disadvantage"

    social = {"kind": "ability_check", "ability": "cha", "skill": "persuasion", "dc": 15, "rollers": ["vampire"], "target": "pc-1",
              "facts": {"social_interaction": True}}
    charmed = creature("pc-1", conditions=[{"id": "charmed", "source": "vampire"}])
    assert roll(social, charmed, creature("vampire"))["advantage_sources"] == ["condition/charmed"]
    assert roll({**social, "rollers": ["bard"]}, charmed, creature("vampire"), creature("bard"))["mode"] == "normal"

    hidden = creature("pc-1", conditions=[{"id": "invisible"}])
    assert roll({**attack, "facts": {"target_sees_attacker": False}}, hidden, GOBLIN)["mode"] == "advantage"
    assert roll({**attack, "facts": {"target_sees_attacker": True}}, hidden, GOBLIN)["mode"] == "normal"
    initiative = {"kind": "ability_check", "ability": "dex", "dc": 10, "rollers": ["pc-1"], "facts": {"initiative": True}}
    assert roll(initiative, hidden)["mode"] == "advantage"
    assert roll(initiative, creature("pc-1", conditions=[{"id": "incapacitated"}]))["mode"] == "disadvantage"

    tied = creature("pc-1", conditions=[{"id": "restrained", "source": "net"}])
    assert roll({"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]}, tied)["mode"] == "disadvantage"
    assert roll({"kind": "saving_throw", "ability": "con", "dc": 12, "rollers": ["pc-1"]}, tied)["mode"] == "normal"
    for name in ("paralyzed", "petrified", "stunned"):
        frozen = creature("pc-1", conditions=[{"id": name}])
        assert roll({"kind": "saving_throw", "ability": "str", "dc": 12, "rollers": ["pc-1"]}, frozen)["effects"][0]["automatic"] == "fail"
        assert roll({"kind": "attack_roll", "rollers": [{"creature": "orc", "modifier": 2}], "target": "pc-1", "ac": 12,
                     "facts": {"attacker_within_5ft": False}}, frozen, {"id": "orc"})["mode"] == "advantage"


REFERENCE = {
    "blinded": {"effect.sense_lost", "effect.auto_fail", "effect.roll_mode"},
    "charmed": {"effect.cannot_target", "effect.roll_mode"},
    "deafened": {"effect.sense_lost", "effect.auto_fail"},
    "exhaustion": {"effect.d20_modifier", "effect.speed"},
    "frightened": {"effect.roll_mode", "effect.movement_restriction"},
    "grappled": {"effect.speed", "effect.roll_mode", "effect.movement_restriction"},
    "incapacitated": {"effect.cannot_act", "effect.breaks_concentration", "effect.cannot_speak", "effect.roll_mode"},
    "invisible": {"effect.roll_mode"},
    "paralyzed": {"effect.speed", "effect.auto_fail", "effect.roll_mode", "effect.critical_on_hit"},
    "petrified": {"effect.speed", "effect.roll_mode", "effect.auto_fail", "effect.damage_resistance", "effect.condition_immunity"},
    "poisoned": {"effect.roll_mode"},
    "prone": {"effect.movement_restriction", "effect.roll_mode"},
    "restrained": {"effect.speed", "effect.roll_mode"},
    "stunned": {"effect.auto_fail", "effect.roll_mode"},
    "unconscious": {"effect.drop_held", "effect.speed", "effect.roll_mode", "effect.auto_fail", "effect.critical_on_hit", "effect.unaware"},
}
INCLUDED = {"paralyzed": ["incapacitated"], "petrified": ["incapacitated"], "stunned": ["incapacitated"],
            "unconscious": ["incapacitated", "prone"]}


@pytest.mark.parametrize("name", sorted(REFERENCE))
def test_reference_recipe_per_srd_condition(client, name):
    catalog = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    recipe = catalog["conditions"][f"condition/{name}"]
    assert recipe["status"] == "validated" and recipe["history"][-1]["status"] == "validated"
    assert {b["brick"] for b in recipe["effects"]} == REFERENCE[name]
    assert [i["condition"] for i in recipe["includes"]] == [f"condition/{c}" for c in INCLUDED.get(name, [])]
    described = act(client, {"kind": "describe_conditions", "target": "pc-1"}, creature("pc-1", conditions=[{"id": name}]), lang="fr")
    own = {e["brick"] for e in described["effects"] if e["condition"] == f"condition/{name}"}
    assert own == REFERENCE[name]
    assert {e["condition"] for e in described["effects"]} == {f"condition/{c}" for c in [name, *INCLUDED.get(name, [])]}
    if name in ("grappled", "invisible", "petrified", "prone"):
        assert described["notes"][0]["code"] == "partially_encoded" and described["notes"][0]["text"]


# --- RM-9 : cumul -------------------------------------------------------------------------------------------------

def test_exhaustion_levels(client):
    tired = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "exhaustion"}, creature("pc-1"))
    stored = conditions_of(tired, "pc-1")
    assert stored[0]["level"] == 1 and stored[0]["instance"] == "condition/exhaustion"
    worse = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "exhaustion", "source": "forced march"},
                creature("pc-1", conditions=stored))
    [record] = conditions_of(worse, "pc-1")
    assert record["level"] == 2 and bricks(worse, "effect.apply_condition")[0]["replaces"] == "condition/exhaustion"

    save = act(client, {"kind": "saving_throw", "ability": "con", "dc": 10, "rollers": ["pc-1"]}, creature("pc-1", conditions=[record]))
    assert {"source": "condition/exhaustion", "value": -4} in save["rolls"][0]["modifier_breakdown"]
    assert save["rolls"][0]["modifier"] == 1 - 4
    speed = [e for e in act(client, {"kind": "describe_conditions"}, creature("pc-1", conditions=[record]))["effects"]
             if e["brick"] == "effect.speed"]
    assert speed == [{"brick": "effect.speed", "delta": -5, "per_level": True, "creature": "pc-1",
                      "condition": "condition/exhaustion", "instance": "condition/exhaustion", "level": 2}]

    rested = act(client, {"kind": "condition_event", "event": {"type": "rest", "rest": "long"}}, creature("pc-1", conditions=[record]))
    assert conditions_of(rested, "pc-1")[0]["level"] == 1
    short = act(client, {"kind": "condition_event", "event": {"type": "rest", "rest": "short"}}, creature("pc-1", conditions=[record]))
    assert short["effects"] == []
    gone = act(client, {"kind": "condition_event", "event": {"type": "rest", "rest": "long", "creature": "pc-1"}},
               creature("pc-1", conditions=[{"id": "exhaustion", "level": 1}]))
    assert conditions_of(gone, "pc-1") == [] and bricks(gone, "effect.remove_condition")[0]["reason"] == "rest"

    dying = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "exhaustion", "level": 3},
                creature("pc-1", conditions=[{"id": "exhaustion", "level": 5}]))
    assert conditions_of(dying, "pc-1")[0]["level"] == 6
    assert bricks(dying, "effect.death") == [{"brick": "effect.death", "creature": "pc-1", "cause": "condition/exhaustion"}]
    again = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "exhaustion"},
                creature("pc-1", conditions=[{"id": "exhaustion", "level": 6}]))
    assert again["effects"] == [] and again["notes"][0]["code"] == "kept_existing"
    act(client, {"kind": "describe_conditions"}, creature("pc-1", conditions=[{"id": "exhaustion", "level": 9}]), status=422)
    echoed = act(client, {"kind": "condition_event", "event": {"type": "rest", "rest": "long"}}, creature("pc-1", conditions=[
        {"id": "exhaustion", "level": 3, "end_triggers": [{"brick": "end.rest", "rest": "long", "levels": 1}]}]))
    assert conditions_of(echoed, "pc-1")[0]["level"] == 2
    cured = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "exhaustion", "level": 2},
                creature("pc-1", conditions=[{"id": "exhaustion", "level": 3}]))
    assert conditions_of(cured, "pc-1")[0]["level"] == 1


def test_not_cumulative_keeps_longest_duration(client):
    minute = [{"brick": "end.duration", "amount": 1, "unit": "minute"}]
    first = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "source": "dragon", "end_triggers": minute},
                creature("pc-1"), clock_seconds=0)
    stored = conditions_of(first, "pc-1")
    assert stored[0]["end_triggers"] == [{"brick": "end.duration", "amount": 1, "unit": "minute", "seconds": 60}]
    assert stored[0]["expires_at"] == 60
    shorter = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "source": "dragon",
                           "end_triggers": [{"brick": "end.rounds", "count": 5}]}, creature("pc-1", conditions=stored), clock_seconds=30)
    assert shorter["effects"] == [] and shorter["notes"][0]["code"] == "kept_existing"
    longer = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "source": "dragon",
                          "end_triggers": [{"brick": "end.duration", "seconds": 600}]}, creature("pc-1", conditions=stored), clock_seconds=30)
    [record] = conditions_of(longer, "pc-1")
    assert record["expires_at"] == 630 and bricks(longer, "effect.apply_condition")[0]["replaces"] == "condition/frightened@dragon"
    other = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "source": "banshee"},
                creature("pc-1", conditions=stored), clock_seconds=30)
    assert [c["instance"] for c in conditions_of(other, "pc-1")] == ["condition/frightened@dragon", "condition/frightened@banshee"]


def custom_package(tmp_path, change):
    """Paquet de test 9.0.0 dérivé de 1.1.0, dans un répertoire de données temporaire."""
    edition_dir = tmp_path/"dnd5e"/"srd-5.2.1"
    (edition_dir/"resolution_versions").mkdir(parents=True)
    shutil.copy(DEFAULT_DATA/"dnd5e"/"srd-5.2.1"/"edition.json", edition_dir/"edition.json")
    package = json.loads((DEFAULT_DATA/"dnd5e"/"srd-5.2.1"/"resolution_versions"/"1.1.0.json").read_text())
    package["version"] = "9.0.0"
    change(package)
    package["sha256"] = content_hash(package)
    (edition_dir/"resolution_versions"/"9.0.0.json").write_text(json.dumps(package, ensure_ascii=False))
    return tmp_path


def test_strongest_version_and_unvalidated_recipes(repo, tmp_path):
    def change(package):
        package["conditions"]["condition/frightened"]["stacking"] = {"mode": "strongest"}
        poisoned = package["conditions"]["condition/poisoned"]
        poisoned["status"] = "proposed"
        poisoned["history"].append({"status": "proposed", "by": "agent de traduction", "date": "2026-11-26", "version": "9.0.0"})
        package["encoded_conditions"].remove("condition/poisoned")
    engine = Engine(repo, custom_package(tmp_path, change))

    def run(action, *creatures):
        return engine.resolve(EDITION, request(action, *creatures))["data"]
    weak = [{"id": "condition/frightened", "instance": "condition/frightened", "level": 2, "source": "imp"}]
    kept = run({"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "level": 1, "source": "dragon"},
               creature("pc-1", conditions=weak))
    assert kept["effects"] == [] and kept["notes"][0]["code"] == "kept_existing"
    stronger = run({"kind": "apply_condition", "target": "pc-1", "condition": "frightened", "level": 3, "source": "dragon"},
                   creature("pc-1", conditions=weak))
    assert [(c["level"], c["source"]) for c in stronger["conditions"]["pc-1"]] == [(3, "dragon")]

    # RM-27 : une traduction seulement proposée ne s'exécute pas, elle est renvoyée au MJ avec son texte.
    proposed = run({"kind": "apply_condition", "target": "pc-1", "condition": "poisoned"}, creature("pc-1"))
    assert proposed["outcome"] == "gm_referral" and proposed["referral"]["statuses"] == {"condition/poisoned": "proposed"}
    assert proposed["referral"]["rules"][0]["text_md"]
    check = run({"kind": "ability_check", "ability": "str", "dc": 10, "rollers": ["pc-1"]}, creature("pc-1", conditions=[{"id": "poisoned"}]))
    assert check["referral"]["reason"] == "condition_not_encoded" and check["referral"]["statuses"] == {"condition/poisoned": "proposed"}
    with pytest.raises(ValueError):
        load_packages(custom_package(tmp_path/"bad", lambda p: p["encoded_conditions"].append("condition/poisoned") or
                                     p["conditions"]["condition/poisoned"].update(status="proposed")))


# --- RM-8 : déclencheurs de fin -----------------------------------------------------------------------------------

def test_turn_triggers_and_next_turn(client):
    held = [{"id": "restrained", "source": "wizard-1", "applied_round": 3, "applied_turn": "pc-1",
             "end_triggers": [{"brick": "end.turn_end", "creature": "self", "next": True}]},
            {"id": "blinded", "source": "wizard-1", "end_triggers": [{"brick": "end.turn_start", "creature": "source"}]}]
    same_turn = act(client, {"kind": "condition_event", "event": {"type": "turn_end", "creature": "pc-1"}},
                    creature("pc-1", conditions=held), creature("wizard-1"), round=3)
    assert same_turn["effects"] == []
    next_turn = act(client, {"kind": "condition_event", "event": {"type": "turn_end", "creature": "pc-1"}},
                    creature("pc-1", conditions=held), creature("wizard-1"), round=4)
    assert [(e["condition"], e["reason"]) for e in bricks(next_turn, "effect.remove_condition")] == [("condition/restrained", "turn_end")]
    caster = act(client, {"kind": "condition_event", "event": {"type": "turn_start", "creature": "wizard-1"}},
                 creature("pc-1", conditions=held), creature("wizard-1"), round=4)
    assert [e["condition"] for e in bricks(caster, "effect.remove_condition")] == ["condition/blinded"]


def test_repeated_save_round_trip(client):
    held = [{"id": "paralyzed", "source": "ghoul", "end_triggers": [{"brick": "end.repeat_save", "ability": "con", "dc": 10, "when": "turn_end"}]}]
    event = {"kind": "condition_event", "event": {"type": "turn_end", "creature": "pc-1"}}
    pending = act(client, event, creature("pc-1", conditions=held))
    assert pending["outcome"] == "roll_required"
    [roll] = pending["rolls"]
    assert roll["id"] == "repeat_save:pc-1:condition/paralyzed@ghoul" and roll["ability"] == "con" and roll["target"]["value"] == 10
    success = act(client, event, creature("pc-1", conditions=held), rolls=[{"id": roll["id"], "dice": [9]}])
    assert bricks(success, "outcome.d20_test")[0]["success"] is True
    assert [e["condition"] for e in bricks(success, "effect.remove_condition")] == ["condition/paralyzed", "condition/incapacitated"]
    assert success["conditions"]["pc-1"] == []
    failure = act(client, event, creature("pc-1", conditions=held), rolls=[{"id": roll["id"], "dice": [3]}])
    assert bricks(failure, "outcome.d20_test")[0]["success"] is False and bricks(failure, "effect.remove_condition") == []
    # La sauvegarde répétée subit les états de la créature : paralysé n'échoue pas d'office en Con, mais en Dex oui.
    dex = [{**held[0], "end_triggers": [{"brick": "end.repeat_save", "ability": "dex", "dc": 10, "when": "turn_end"}]}]
    auto = act(client, event, creature("pc-1", conditions=dex))
    assert auto["outcome"] == "effects" and bricks(auto, "outcome.d20_test")[0]["automatic"] == "fail"
    act(client, event, creature("pc-1", conditions=held), rolls=[{"id": "saving_throw:pc-1", "dice": [3]}], status=422)
    act(client, event, creature("pc-1"), rolls=[{"id": roll["id"], "dice": [3]}], status=422)
    # La sauvegarde répétée d'une créature qui porte un état non traduit est renvoyée au MJ, comme tout test d20.
    odd = act(client, event, creature("pc-1", conditions=[*held, {"id": "blessed"}]))
    assert odd["outcome"] == "gm_referral" and odd["referral"]["conditions"] == ["condition/blessed"]


def test_concentration_rest_damage_and_standing_up(client):
    bound = [{"id": "restrained", "source": "wizard-1", "end_triggers": [{"brick": "end.concentration"}]}]
    broken = act(client, {"kind": "condition_event", "event": {"type": "concentration_ended", "creature": "wizard-1"}},
                 creature("goblin", conditions=bound), creature("wizard-1"))
    assert broken["conditions"]["goblin"] == []
    # Poser un état qui neutralise le lanceur rompt sa concentration et libère sa cible dans la même réponse.
    stunned = act(client, {"kind": "apply_condition", "target": "wizard-1", "condition": "stunned", "source": "monk"},
                  creature("goblin", conditions=bound), creature("wizard-1"))
    assert [(e["creature"], e["condition"], e["reason"]) for e in bricks(stunned, "effect.remove_condition")] == [
        ("goblin", "condition/restrained", "concentration_ended")]
    assert stunned["conditions"]["goblin"] == []

    asleep = [{"id": "unconscious", "source": "sleep", "end_triggers": [{"brick": "end.event", "event": "damage_taken"}]}]
    hurt = act(client, {"kind": "condition_event", "event": {"type": "damage_taken", "creature": "pc-1"}}, creature("pc-1", conditions=asleep))
    assert [c["id"] for c in hurt["conditions"]["pc-1"]] == ["condition/prone"]
    charm = [{"id": "charmed", "source": "fey", "end_triggers": [{"brick": "end.rest", "rest": "short"}]}]
    rest = act(client, {"kind": "condition_event", "event": {"type": "rest", "rest": "long", "creature": "pc-1"}}, creature("pc-1", conditions=charm))
    assert rest["conditions"]["pc-1"] == []

    up = act(client, {"kind": "condition_event", "event": {"type": "stand_up", "creature": "pc-1"}}, creature("pc-1", conditions=[{"id": "prone"}]))
    assert up["conditions"]["pc-1"] == []
    stuck = act(client, {"kind": "condition_event", "event": {"type": "stand_up", "creature": "pc-1"}},
                creature("pc-1", conditions=[{"id": "prone"}, {"id": "grappled", "source": "goblin-1"}]))
    assert stuck["effects"] == [] and stuck["notes"][0]["code"] == "blocked_speed_zero"


def test_condition_immunities(client):
    golem = creature("golem", condition_immunities=["poisoned", "condition/charmed"])
    immune = act(client, {"kind": "apply_condition", "target": "golem", "condition": "poisoned"}, golem)
    assert immune["effects"] == [{"brick": "effect.condition_immunity", "creature": "golem", "conditions": ["condition/poisoned"], "from": "creature"}]
    statue = creature("pc-1", conditions=[{"id": "petrified"}])
    stone = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "poisoned"}, statue)
    assert stone["effects"][0]["from"] == "condition/petrified" and stone["conditions"] == {}


# --- RM-11 / RM-27 : renvoi au MJ ---------------------------------------------------------------------------------

def test_everything_not_in_bricks_goes_to_the_gm(client):
    blessed = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "blessed"}, creature("pc-1"), lang="fr")
    assert blessed["outcome"] == "gm_referral" and blessed["referral"]["reason"] == "condition_not_encoded"
    assert blessed["referral"]["statuses"] == {"condition/blessed": "text_only"}
    custom = creature("pc-1", conditions=[{"id": "blessed", "source": "cleric"}])
    save = act(client, {"kind": "saving_throw", "ability": "wis", "dc": 12, "rollers": ["pc-1"]}, custom)
    assert save["outcome"] == "gm_referral" and save["referral"]["conditions"] == ["condition/blessed"]
    described = act(client, {"kind": "describe_conditions"}, custom)
    assert described["notes"][0]["code"] == "condition_not_encoded" and described["notes"][0]["status"] == "text_only"
    # Un état non traduit prend quand même fin par ses déclencheurs génériques (durée, événement) : rien ne bloque.
    timed = creature("pc-1", conditions=[{"id": "blessed", "applied_at": 0, "end_triggers": [{"brick": "end.duration", "seconds": 60}]}])
    assert act(client, {"kind": "expire_conditions"}, timed, clock_seconds=60)["conditions"]["pc-1"] == []
    search = act(client, {"kind": "estimate_duration", "activity": {"type": "search"}}, creature("pc-1"), lang="fr")
    assert search["outcome"] == "gm_referral" and search["referral"]["reason"] == "rule_not_validated"
    assert search["referral"]["suggested_seconds"] == 600 and "SRD" in search["referral"]["rules"][0]["attribution"]
    other = act(client, {"kind": "estimate_duration", "activity": {"type": "crafting"}}, creature("pc-1"))
    assert other["referral"]["reason"] == "activity_not_encoded"
    special = act(client, {"kind": "convert_duration", "duration": {"spell": "creation"}}, creature("pc-1"))
    assert special["referral"]["reason"] == "duration_not_encoded" and special["referral"]["rules"][0]["title"] == "Creation"


# --- lot 6 : temps --------------------------------------------------------------------------------------------------

def test_duration_conversion(client):
    def convert(**duration):
        return act(client, {"kind": "convert_duration", "duration": duration}, creature("pc-1"))["effects"][0]
    assert convert(amount=1, unit="round")["seconds"] == 6
    minute = convert(amount=1, unit="minute")
    assert minute["seconds"] == 60 and minute["rounds"] == 10
    assert convert(amount=2, unit="hour")["seconds"] == 7200 and convert(amount=1, unit="day")["seconds"] == 86400
    assert convert(amount=1, unit="short_rest")["seconds"] == 3600 and convert(amount=1, unit="long_rest")["seconds"] == 28800
    bless = convert(spell="bless")
    assert bless | {"rules": None} == {"brick": "time.duration", "spell": "spell/bless", "amount": 1, "unit": "minute", "seconds": 60,
                                       "rounds": 10, "kind": "timed", "concentration": True, "up_to": True, "rules": None}
    assert convert(spell="spell/fireball")["seconds"] == 0
    lock = convert(spell="arcane-lock")
    assert lock["seconds"] is None and lock["kind"] == "until_dispelled"
    act(client, {"kind": "convert_duration", "duration": {"amount": 1, "unit": "fortnight"}}, creature("pc-1"), status=422)
    act(client, {"kind": "convert_duration", "duration": {"spell": "no-such-spell"}}, creature("pc-1"), status=422)


def test_activity_estimates(client):
    def estimate(**activity):
        return act(client, {"kind": "estimate_duration", "activity": activity}, creature("pc-1"))["effects"][0]
    assert estimate(type="travel", pace="normal", distance_feet=1500)["seconds"] == 300
    assert estimate(type="travel", pace="fast", distance_miles=4)["seconds"] == 3600
    long_trip = estimate(type="travel", pace="normal", distance_miles=48)
    assert (long_trip["seconds"], long_trip["elapsed_seconds"], long_trip["days"]) == (16*3600, 86400 + 8*3600, 2)
    exact = estimate(type="travel", pace="slow", distance_miles=36)
    assert exact["days"] == 2 and exact["elapsed_seconds"] == 86400 + 9*3600
    assert estimate(type="don_armor", variant="heavy")["seconds"] == 600
    assert estimate(type="doff_armor", variant="medium")["seconds"] == 60
    assert estimate(type="long_rest")["seconds"] == 28800
    assert estimate(type="dig_5ft_hole", count=3)["seconds"] == 3*3600
    act(client, {"kind": "estimate_duration", "activity": {"type": "travel", "pace": "gallop", "distance_miles": 3}}, creature("pc-1"), status=422)
    act(client, {"kind": "estimate_duration", "activity": {"type": "don_armor"}}, creature("pc-1"), status=422)


def test_expiry_after_an_ellipsis(client):
    party = [
        creature("pc-1", conditions=[
            {"id": "poisoned", "source": "spider", "applied_at": 1000, "end_triggers": [{"brick": "end.duration", "amount": 1, "unit": "hour"}]},
            {"id": "frightened", "source": "dragon", "applied_at": 1000, "end_triggers": [{"brick": "end.rounds", "count": 10}]},
            {"id": "prone"}]),
        creature("pc-2", conditions=[
            {"id": "unconscious", "source": "sleep", "applied_at": 900, "end_triggers": [{"brick": "end.duration", "seconds": 60}]},
            {"id": "exhaustion", "level": 2}]),
    ]
    later = act(client, {"kind": "expire_conditions"}, *party, clock_seconds=1100)
    assert later["clock_seconds"] == 1100
    expired = [(e["creature"], e["condition"]) for e in bricks(later, "effect.remove_condition") if e["reason"] == "expired"]
    assert expired == [("pc-1", "condition/frightened"), ("pc-2", "condition/unconscious")]
    assert [c["id"] for c in later["conditions"]["pc-1"]] == ["condition/poisoned", "condition/prone"]
    assert [c["id"] for c in later["conditions"]["pc-2"]] == ["condition/exhaustion", "condition/prone"]
    much_later = act(client, {"kind": "expire_conditions", "target": "pc-1"}, *party, clock_seconds=1000 + 3600)
    assert [c["id"] for c in much_later["conditions"]["pc-1"]] == ["condition/prone"] and "pc-2" not in much_later["conditions"]
    nothing = act(client, {"kind": "expire_conditions"}, *party, clock_seconds=959)
    assert nothing["effects"] == [] and nothing["conditions"] == {}

    no_clock = act(client, {"kind": "expire_conditions"}, *party)
    assert no_clock["referral"]["missing"] == ["context.clock_seconds"]
    undated = creature("pc-1", conditions=[{"id": "poisoned", "end_triggers": [{"brick": "end.duration", "seconds": 60}]}])
    assert act(client, {"kind": "expire_conditions"}, undated, clock_seconds=5)["referral"]["missing"] == [
        "context.creatures[pc-1].conditions[condition/poisoned].applied_at"]
    dated = creature("pc-1", conditions=[{"id": "poisoned", "expires_at": 60, "end_triggers": [{"brick": "end.duration", "seconds": 60}]}])
    assert act(client, {"kind": "expire_conditions"}, dated, clock_seconds=60)["conditions"]["pc-1"] == []
    deadline = creature("pc-1", conditions=[{"id": "poisoned", "expires_at": 60}])
    assert act(client, {"kind": "expire_conditions"}, deadline, clock_seconds=61)["conditions"]["pc-1"] == []


# --- contrat, déterminisme, REST = MCP ------------------------------------------------------------------------------

@pytest.mark.parametrize("action", [
    {"kind": "apply_condition", "condition": "prone"},
    {"kind": "apply_condition", "target": "pc-1"},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "effect.speed"}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.duration", "amount": 1, "unit": "aeon"}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.repeat_save", "ability": "wis"}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.rounds", "count": 2, "colour": "red"}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.duration", "amount": 1, "unit": ["minute"]}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.rest", "rest": "long", "levels": -3}]},
    {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "end_triggers": [{"brick": "end.rounds", "count": True}]},
    {"kind": "condition_event", "event": {"type": "rest"}},
    {"kind": "condition_event", "event": {"type": "turn_end"}},
    {"kind": "condition_event", "event": {"type": "turn_end", "creature": "ghost"}},
    {"kind": "remove_condition", "target": "ghost", "condition": "prone"},
    {"kind": "estimate_duration"},
    {"kind": "convert_duration", "duration": {"amount": 1, "unit": "minute", "spell": "bless"}},
])
def test_contract_errors_lots_2_6(client, action):
    act(client, action, creature("pc-1"), status=422)


def test_condition_instance_must_match_its_key(client):
    forged = creature("pc-1", conditions=[{"id": "poisoned", "instance": "condition/unconscious@x>condition/prone"}])
    act(client, {"kind": "describe_conditions"}, forged, status=422)
    unknown = creature("pc-1", conditions=[{"id": "unconscious", "end_triggers": [{"brick": "end.duration", "amount": 1, "unit": ["minute"]}]}])
    act(client, {"kind": "saving_throw", "ability": "dex", "dc": 10, "rollers": ["pc-1"]}, unknown, status=422)


CASES = [
    request({"kind": "apply_condition", "target": "pc-1", "condition": "unconscious", "source": "goblin-1"}, creature("pc-1"), clock_seconds=10),
    request({"kind": "remove_condition", "target": "pc-1", "condition": "unconscious"}, creature("pc-1", conditions=[{"id": "unconscious"}])),
    request({"kind": "condition_event", "event": {"type": "turn_end", "creature": "pc-1"}},
            creature("pc-1", conditions=[{"id": "stunned", "end_triggers": [{"brick": "end.repeat_save", "ability": "con", "dc": 12, "when": "turn_end"}]}]),
            rolls=[{"id": "repeat_save:pc-1:condition/stunned", "dice": [15]}]),
    request({"kind": "describe_conditions"}, creature("pc-1", conditions=[{"id": "grappled", "source": "x"}])),
    request({"kind": "expire_conditions"}, creature("pc-1", conditions=[{"id": "poisoned", "applied_at": 0, "end_triggers": [{"brick": "end.rounds", "count": 1}]}]),
            clock_seconds=6),
    request({"kind": "convert_duration", "duration": {"spell": "hold-person"}}),
    request({"kind": "estimate_duration", "activity": {"type": "travel", "pace": "slow", "distance_miles": 10}}),
    request({"kind": "estimate_duration", "activity": {"type": "conversation"}}),
]


def test_same_inputs_same_answer_lots_2_6(client, repo):
    for body in CASES:
        answers = {json.dumps(resolve(client, copy.deepcopy(body)), sort_keys=True) for _ in range(3)}
        answers.add(json.dumps(Engine(repo, DEFAULT_DATA).resolve(EDITION, copy.deepcopy(body)), sort_keys=True))
        assert len(answers) == 1


def test_rest_and_mcp_answer_identically_lots_2_6(client):
    async def check():
        server = client.app.state.mcp
        for body in CASES:
            for lang in ("en", "fr"):
                result = await server.call_tool("resolve_action", {"request": body, "edition": EDITION, "lang": lang})
                assert not result.is_error
                assert result.structured_content == resolve(client, body, lang)
        catalog = await server.call_tool("get_resolution_catalog", {"lang": "fr", "version": "1.1.0"})
        assert catalog.structured_content == client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr", "version": "1.1.0"}).json()
    asyncio.run(check())


def test_catalog_exposes_recipes_time_and_statuses(client):
    data = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    assert data["version"] == "1.10.0" and len(data["encoded_conditions"]) == 15
    assert data["conditions"]["condition/petrified"]["gm_notes"].startswith("Changé en matière")
    assert data["vocabulary"]["rule_statuses"]["validated"] == "Validée"
    assert data["vocabulary"]["facts"]["attacker_within_5ft"]["computed"] is True
    assert data["time"]["units"]["round"]["seconds"] == 6 and data["rules"]["round"]["text_md"]
    assert all(data["vocabulary"]["bricks"][b]["executable"] for b in ("effect.roll_mode", "end.repeat_save", "time.estimate"))
    assert data["vocabulary"]["bricks"]["damage.roll"]["executable"] is True
    assert client.get(f"/api/v1/editions/{EDITION}/resolution", params={"version": "1.1.0"}).json()["data"]["vocabulary"]["bricks"]["damage.roll"]["executable"] is False
    old = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"version": "1.0.0"}).json()["data"]
    assert "conditions" not in old and old["encoded_conditions"] == []
    assert resolve(client, {**request({"kind": "apply_condition", "target": "pc-1", "condition": "prone"}), "catalog_version": "1.0.0"})[
        "data"]["referral"]["reason"] == "unsupported_action"


def test_a_d20_outcome_names_what_shaped_the_roll(client):
    """CDC États ET-4 : avec de vrais dés envoyés d'un coup, le résultat cite les causes du mode et le dé gardé."""
    attack = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 4}], "target": "goblin-1"}
    poisoned = creature("pc-1", conditions=[{"id": "poisoned"}, {"id": "exhaustion", "level": 2}])
    data = act(client, attack, poisoned, GOBLIN, rolls=[{"id": "attack_roll:pc-1", "dice": [15, 4]}])
    [outcome] = bricks(data, "outcome.d20_test")
    assert outcome["kept"] == 4 and outcome["keep"] == "lowest"
    assert outcome["disadvantage_sources"] == ["condition/poisoned"] and outcome["advantage_sources"] == []
    assert {"source": "condition/exhaustion", "value": -4} in [
        {k: part[k] for k in ("source", "value")} for part in outcome["modifier_breakdown"]]
    paralyzed = creature("pc-1", conditions=[{"id": "paralyzed"}])
    save = act(client, {"kind": "saving_throw", "ability": "dex", "dc": 10, "rollers": ["pc-1"]}, paralyzed)
    [failed] = bricks(save, "outcome.d20_test")
    assert failed["automatic"] == "fail" and failed["automatic_sources"] == ["condition/paralyzed"] and failed["keep"] == "single"
