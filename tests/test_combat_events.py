"""Effets visuels de combat, lot 1 : événements du moteur enrichis (EV-5), émis seulement après la résolution (EV-6)."""
from .test_core_api import EDITION, client, repo, service_db
from .test_conditions_time import act
from .test_effects import DRAGON, REND, ctx, placed
from .test_resolution import creature, resolve
from .test_spells import CLERIC, FIREBALL_AREA, GOBLINS, GUARDS, WARLOCK, WIZARD, cast


def events(data, kind):
    return [e for e in data["events"] if e["type"] == kind]


def test_fireball_events_after_resolution(client):
    """Sort de zone : rien tant que des dés manquent ; ensuite sort lancé, zone posée et dégâts par cible."""
    body = cast("fireball", "wiz", WIZARD, *GOBLINS, area=FIREBALL_AREA)
    pending = resolve(client, body)["data"]
    assert pending["outcome"] == "roll_required" and "events" not in pending
    preview = resolve(client, cast("fireball", "wiz", WIZARD))["data"]
    assert preview["outcome"] == "effects" and preview["events"] == []

    rolls = [{"id": "saving_throw:gob-0", "dice": [3]}, {"id": "saving_throw:gob-1", "dice": [18]},
             {"id": "saving_throw:gob-2", "dice": [13]}, {"id": "damage:0", "dice": [6] * 8}]
    done = resolve(client, {**body, "rolls": rolls})["data"]
    element = {"kind": "spell", "ref": "spell/fireball", "label": None, "school": "evocation", "damage_types": ["fire"],
               "shape": "sphere", "delivery": "save", "range": "feet", "healing": False}
    assert [e["type"] for e in done["events"]] == ["spell_cast", "zone_placed", "damage", "damage", "damage"]
    [cast_event] = events(done, "spell_cast")
    assert cast_event == {"type": "spell_cast", "source": "wiz", "targets": ["gob-0", "gob-1", "gob-2"], "element": element}
    [zone] = events(done, "zone_placed")
    assert zone == {"type": "zone_placed", "source": "wiz", "shape": "sphere", "size_feet": 20, "width_feet": None,
                    "origin": {"x": 11, "y": 0}, "direction": None, "feet_per_cell": 5,
                    "targets": ["gob-0", "gob-1", "gob-2"], "lingering": False, "element": element}
    damage = {e["target"]: e for e in events(done, "damage")}
    assert damage["gob-0"] == {"type": "damage", "source": "wiz", "target": "gob-0", "damage_types": ["fire"], "total": 48,
                               "result": "full", "critical": False, "dropped_to_zero": True, "element": element}
    assert damage["gob-1"]["result"] == "half" and damage["gob-1"]["total"] == 24


def test_attack_miss_hit_and_critical(client):
    """Attaque d'un monstre : attaque résolue (ratée, touchée, critique), puis dégâts avec leurs types."""
    target = placed("pc-1", 4, 0, armor_class=18)
    body = {"context": ctx(DRAGON, target), "action": {"kind": "recipe", "recipe": REND, "user": "dragon", "targets": ["pc-1"]}}
    element = {"kind": "monster_action", "ref": REND, "label": None, "school": None, "damage_types": ["slashing", "fire"],
               "shape": None, "delivery": "melee", "range": "reach", "healing": False}
    miss = resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [3]}]})["data"]
    assert miss["events"] == [{"type": "attack_resolved", "source": "dragon", "target": "pc-1", "hit": False, "critical": False,
                               "natural": None, "element": element}]
    assert "events" not in resolve(client, {**body, "rolls": [{"id": "attack_roll:pc-1", "dice": [20]}]})["data"]
    rolls = [{"id": "attack_roll:pc-1", "dice": [20]}, {"id": "damage:pc-1:0", "dice": [7, 3]}, {"id": "damage:pc-1:1", "dice": [1, 2, 3, 4]}]
    crit = resolve(client, {**body, "rolls": rolls})["data"]
    [attack] = events(crit, "attack_resolved")
    assert attack["hit"] is True and attack["critical"] is True and attack["natural"] == "critical_hit"
    [damage] = events(crit, "damage")
    assert damage["damage_types"] == ["slashing", "fire"] and damage["critical"] is True and damage["dropped_to_zero"] is None


def test_adhoc_attack_and_damage_carry_their_label(client):
    """Attaque ou dégâts décrits par la table (arme, piège) : le libellé et les types de dégâts servent d'élément."""
    action = {"kind": "damage", "label": "Épée longue", "user": "pc-1", "targets": ["gob-0"],
              "check": {"test": "attack_roll", "bonus": 5}, "damage": [{"dice": "1d8", "bonus": 3, "damage_type": "slashing"}]}
    body = {"context": ctx(placed("pc-1", 9, 0), GOBLINS[0]), "action": action,
            "rolls": [{"id": "attack_roll:gob-0", "dice": [15]}, {"id": "damage:gob-0:0", "dice": [6]}]}
    done = resolve(client, body)["data"]
    element = {"kind": "action", "ref": None, "label": "Épée longue", "school": None, "damage_types": ["slashing"],
               "shape": None, "delivery": "attack", "range": None, "healing": False}
    assert [(e["type"], e["element"]) for e in done["events"]] == [("attack_resolved", element), ("damage", element)]
    plain = resolve(client, {"context": ctx(placed("pc-1", 9, 0), GOBLINS[0]),
                             "action": {"kind": "attack_roll", "label": "Arc court", "rollers": [{"creature": "pc-1", "modifier": 5}], "target": "gob-0"},
                             "rolls": [{"id": "attack_roll:pc-1", "dice": [1]}]})["data"]
    [attack] = plain["events"]
    assert attack["target"] == "gob-0" and attack["hit"] is False and attack["natural"] == "automatic_miss"
    assert attack["element"]["label"] == "Arc court" and attack["element"]["kind"] == "action"


def test_healing_and_conditions(client):
    """Soins, état posé par un sort (avec son école), état retiré, état posé à la main."""
    wounded = {**creature("pc-1"), "hit_points": {"current": 3, "max": 20, "temp": 0}}
    healed = resolve(client, cast("cure-wounds", "clr", CLERIC, wounded, targets=["pc-1"],
                                  rolls=[{"id": "healing:0", "total": 9}]))["data"]
    [spell, heal] = healed["events"]
    assert spell["type"] == "spell_cast" and spell["element"]["healing"] is True and spell["element"]["school"] == "abjuration"
    assert heal == {"type": "healing", "source": "clr", "target": "pc-1", "total": 12, "element": spell["element"]}

    body = cast("hold-person", "wlk", WARLOCK, *GUARDS, targets=["guard-0", "guard-1"],
                rolls=[{"id": "saving_throw:guard-0", "dice": [2]}, {"id": "saving_throw:guard-1", "dice": [19]}])
    held = resolve(client, body)["data"]
    applied = events(held, "condition_applied")[0]
    assert applied["target"] == "guard-0" and applied["condition"] == "condition/paralyzed" and applied["source"] == "wlk"
    assert applied["element"]["ref"] == "spell/hold-person" and applied["element"]["school"] == "enchantment"
    assert [e["type"] for e in held["events"]] == ["spell_cast", "condition_applied", "condition_applied"]
    assert [e["condition"] for e in events(held, "condition_applied")] == ["condition/paralyzed", "condition/incapacitated"]

    prone = act(client, {"kind": "apply_condition", "target": "pc-1", "condition": "prone", "source": "goblin-1"}, creature("pc-1"))
    assert prone["events"] == [{"type": "condition_applied", "source": "goblin-1", "target": "pc-1", "condition": "condition/prone",
                                "element": {"kind": "condition", "ref": "condition/prone", "label": None, "school": None,
                                            "damage_types": [], "shape": None, "delivery": None, "range": None, "healing": False}}]
    up = act(client, {"kind": "remove_condition", "target": "pc-1", "condition": "prone"},
             {**creature("pc-1"), "conditions": [{"id": "prone"}]})
    assert [(e["type"], e["target"], e["condition"], e["reason"]) for e in up["events"]] == \
        [("condition_removed", "pc-1", "condition/prone", "removed")]


def test_no_events_for_previews_and_referrals(client):
    """Surbrillance d'une zone avant validation et renvois au MJ : aucun événement, rien n'est résolu."""
    highlight = resolve(client, {"context": ctx(*GOBLINS), "action": {
        "kind": "area_of_effect", "user": "gob-0", "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": 11, "y": 0}}}})["data"]
    assert highlight["outcome"] == "effects" and "events" not in highlight
    referral = resolve(client, {"context": ctx(creature("pc-1")), "action": {"kind": "dance"}})["data"]
    assert referral["outcome"] == "gm_referral" and "events" not in referral
