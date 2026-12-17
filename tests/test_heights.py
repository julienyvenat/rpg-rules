"""Hauteur et altitude (CDC Hauteur et altitude, lot 0) : paquet 1.9.0, distances, portées et zones avec l'altitude,
escalade et vol, sauts, chutes."""
import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.heights_package import build_heights_package, monster_speeds
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_distances import METRIC, load, parameter_rule
from .test_resolution import PACKAGE_1_9_0, creature, request, resolve
from .test_spells import GUARDS, WARLOCK, cast


def at(cid, x, y, altitude_m=0, **extra):
    return creature(cid, position={"x": x, "y": y, "altitude_m": altitude_m}, **extra)


def path(*points):
    return [{"x": x, "y": y, "altitude_m": a} for x, y, a in points]


def act(client, action, *creatures, status=200, version=None, rolls=None, rules=()):
    body = request(action, *creatures, grid=METRIC, house_rules=list(rules), rolls=rolls)
    if version:
        body["catalog_version"] = version
    data = resolve(client, body, status=status)
    return data["data"] if status == 200 else data


def only(data, brick):
    [effect] = [e for e in data["effects"] if e["brick"] == brick]
    return effect


def measure(client, points, *creatures, **action):
    data = act(client, {"kind": "measure_path", "path": path(*points), **action}, *(creatures or [creature("pc-1")]))
    return only(data, "outcome.distance")


def touched(client, area, *creatures, version=None, **action):
    data = act(client, {"kind": "area_of_effect", "area": area, **action}, *creatures, version=version)
    return {hit["creature"] for hit in only(data, "outcome.zone")["touched"]}


# Paquet --------------------------------------------------------------------------------------------------------------

def test_package_1_9_0_is_reproducible_and_sealed():
    published = load("resolution_versions/1.9.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.9.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_9_0
    base = load("resolution_versions/1.8.0.json")
    speeds = monster_speeds(load("entities/monster.json"))
    assert {k: v for k, v in published.items() if k != "sha256"} == build_heights_package(base, speeds)
    assert published["recipes"] == base["recipes"] and published["distances"] == base["distances"]
    assert {"jump", "fall"} <= set(package["actions"])
    assert package["heights"]["fall"] == {"feet_per_die": 10, "die": 6, "max_dice": 20, "damage_type": "bludgeoning",
                                          "condition": "condition/prone"}
    assert package["zones"]["shapes"]["cylinder"] == {"geometry": "cylinder"}
    assert package["monsters"]["monster/adult-red-dragon"]["speed"] == {
        "walk": 40, "fly": 80, "climb": 40, "swim": None, "burrow": None, "hover": False}
    assert package["monsters"]["monster/ghost"]["speed"]["hover"] is True


# Distances et déplacements (HA-8, HA-11) ------------------------------------------------------------------------------

def test_flat_map_gives_the_same_results_as_before(client):
    """Sans altitude, mêmes résultats que le paquet 1.8.0 (carte sans zone d'altitude : rien ne change)."""
    for action in ({"kind": "measure_path", "path": path((0, 0, 0), (3, 3, 0), (3, 6, 0)), "difficult_cells": [{"x": 3, "y": 4}],
                    "movement_left_feet": 30},
                   {"kind": "check_range", "user": "pc-1", "targets": ["orc-1"], "item": "equipment/longbow"},
                   {"kind": "area_of_effect", "user": "pc-1", "range_feet": 150, "include_cells": True,
                    "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": 12, "y": 7.5}}}):
        crowd = (at("pc-1", 0, 0), at("orc-1", 40, 0), at("orc-2", 12, 8))
        now, before = act(client, action, *crowd), act(client, action, *crowd, version="1.8.0")
        assert now["catalog"]["version"] == "1.10.0" and now["effects"] == before["effects"]


def test_path_distance_counts_height_with_the_diagonal_method(client):
    """HA-8, HA-11 : distance réelle, hauteur comprise ; diagonales du système (SRD) ou règle maison."""
    flyer = creature("pc-1", speeds={"walk": 30, "fly": 60})
    # SRD : chaque case, diagonale comprise (y compris en hauteur), coûte une case : 4 cases de côté, 3 m (2 cases) de haut.
    up = measure(client, [(0, 0, 0), (4, 0, 3)], flyer, movement_mode="fly")
    assert up["cells"] == 4 and up["meters"] == 6 and up["movement_mode"] == "fly"
    assert up["segments"][0]["from"] == {"x": 0, "y": 0, "altitude_m": 0} and up["segments"][0]["to"]["altitude_m"] == 3
    straight_up = measure(client, [(0, 0, 0), (0, 0, 9)], flyer, movement_mode="fly")
    assert straight_up["cells"] == 6 and straight_up["meters"] == 9 and straight_up["movement_meters"] == 9
    # Règle maison : distance en ligne droite, 3 cases de côté et 4 de haut = 5 cases.
    body = request({"kind": "measure_path", "path": path((0, 0, 0), (3, 0, 6)), "user": "pc-1", "movement_mode": "fly"},
                   flyer, grid=METRIC, house_rules=[parameter_rule("distances-diagonal-method", "euclidean")])
    euclid = only(resolve(client, body)["data"], "outcome.distance")
    assert euclid["cells"] == 5 and euclid["meters"] == 7.5
    # Diagonales alternées : la hauteur se compte comme une diagonale de plus (4 cases, puis 4 de haut : 4 + 2).
    body["context"]["house_rules"] = [parameter_rule("distances-diagonal-method", "alternate")]
    body["action"]["path"] = path((0, 0, 0), (4, 0, 6))
    assert only(resolve(client, body)["data"], "outcome.distance")["cells"] == 6
    # Sans terrain difficile ni escalade, le déplacement est la longueur, même quand les trois axes changent.
    body["action"]["path"] = path((0, 0, 0), (1, 1, 0), (4, 3, 1.5))
    alternate = only(resolve(client, body)["data"], "outcome.distance")
    assert alternate["movement_feet"] == alternate["feet"] == 25


def test_climbing_costs_extra_movement_unless_climb_speed(client):
    """HA-10, SRD « Climbing » : chaque pied d'escalade coûte un pied de plus (deux en terrain difficile), sauf avec une
    vitesse d'escalade."""
    walker = creature("pc-1")
    climb = measure(client, [(0, 0, 0), (0, 0, 6)], walker, user="pc-1", movement_left_feet=30)
    assert climb["cells"] == 4 and climb["movement_cells"] == 8 and climb["movement_meters"] == 12
    assert climb["climbing"] is True and climb["within_movement"] is False and climb["remaining_feet"] == 0
    assert "rule:climbing" in climb["rules"] and climb["movement_mode"] == "walk"
    hard = measure(client, [(0, 0, 0), (0, 0, 3)], walker, user="pc-1", difficult_cells=[{"x": 0, "y": 0}])
    assert hard["cells"] == 2 and hard["movement_cells"] == 6
    spider = creature("pc-1", speeds={"walk": 30, "climb": 30})
    easy = measure(client, [(0, 0, 0), (0, 0, 6)], spider, user="pc-1")
    assert easy["movement_cells"] == 4 and "rule:climb_speed" in easy["rules"] and "rule:climbing" not in easy["rules"]
    # Le stat block donne la vitesse d'escalade du dragon rouge adulte (12 m).
    dragon = creature("dragon", stat_block="monster/adult-red-dragon")
    assert measure(client, [(0, 0, 0), (0, 0, 6)], dragon, user="dragon")["movement_cells"] == 4
    # Un trajet plat avant l'escalade ne paie pas de surcoût.
    mixed = measure(client, [(0, 0, 0), (2, 0, 0), (2, 0, 3)], walker, user="pc-1")
    assert [s["movement_cells"] for s in mixed["segments"]] == [2, 4] and mixed["movement_cells"] == 6


def test_flying_needs_a_fly_speed_and_is_limited_by_it(client):
    """HA-3, HA-10 : vol limité par la vitesse de vol ; le moteur refuse ce qui est impossible."""
    walker = creature("pc-1", speeds={"walk": 30})
    refused = measure(client, [(0, 0, 0), (0, 0, 3)], walker, user="pc-1", movement_mode="fly")
    assert refused["allowed"] is False and refused["refusal"] == "no_fly_speed"
    assert measure(client, [(0, 0, 0), (2, 0, 0)], creature("pc-1"), user="pc-1", movement_mode="fly")["allowed"] is False
    eagle = creature("eagle", stat_block="monster/giant-eagle")  # vol 24 m (80 pieds)
    fine = measure(client, [(0, 0, 0), (10, 0, 15)], eagle, user="eagle", movement_mode="fly")
    assert "allowed" not in fine and fine["within_movement"] is True and fine["remaining_feet"] == 30
    assert fine["movement_left_feet"] == 80 and "rule:fly_speed" in fine["rules"]
    too_far = measure(client, [(0, 0, 0), (17, 0, 0)], eagle, user="eagle", movement_mode="fly")
    assert too_far["within_movement"] is False
    # La table peut donner le déplacement qui reste (vitesses changées en cours de tour) : il prime.
    left = measure(client, [(0, 0, 0), (4, 0, 0)], eagle, user="eagle", movement_mode="fly", movement_left_feet=10)
    assert left["within_movement"] is False
    flying = measure(client, [(0, 0, 0), (2, 0, 0)], creature("pc-1"), movement_mode="fly")
    assert flying["allowed"] is False  # sans créature, pas de vitesse de vol connue


def test_range_counts_height(client):
    """HA-8 : portée d'une attaque ou d'un sort, hauteur comprise (SRD « Ranges », en 3 dimensions)."""
    archer = at("pc-1", 0, 0)
    # Dague au contact d'une créature qui vole 1,5 m au-dessus d'une case voisine, pas à 3 m.
    dagger = act(client, {"kind": "check_range", "user": "pc-1", "targets": ["low", "high"], "item": "equipment/dagger"},
                 archer, at("low", 1, 0, 1.5), at("high", 1, 0, 3))
    bands = {e["target"]: e for e in dagger["effects"]}
    assert bands["low"]["band"] == "normal" and bands["low"]["distance_feet"] == 5
    assert bands["high"]["distance_feet"] == 10 and bands["high"]["band"] == "normal"  # hors d'allonge : lancer (6 m)
    # Trait de feu, 36 m (24 cases) : une cible à 24 cases au sol est à portée, à la verticale à 37,5 m, non.
    bolt = act(client, {"kind": "check_range", "user": "pc-1", "targets": ["far", "up"], "spell": "spell/fire-bolt"},
               archer, at("far", 24, 0), at("up", 0, 0, 37.5))
    bands = {e["target"]: e for e in bolt["effects"]}
    assert bands["far"]["band"] == "normal" and bands["up"]["band"] == "out_of_range" and bands["up"]["distance_feet"] == 125
    # En distance euclidienne (règle maison), la hauteur allonge la diagonale : 24 cases de côté, 10 de haut = 26 cases.
    body = request({"kind": "check_range", "user": "pc-1", "targets": ["far"], "spell": "spell/fire-bolt"},
                   archer, at("far", 24, 0, 15), house_rules=[parameter_rule("distances-diagonal-method", "euclidean")])
    [effect] = resolve(client, body)["data"]["effects"]
    assert effect["distance_cells"] == 26 and effect["band"] == "out_of_range"
    # Un archer sur un toit (6 m) tire sur une cible au sol à 30 cases : 30 cases.
    roof = act(client, {"kind": "check_range", "user": "pc-1", "targets": ["orc"], "item": "equipment/longbow"},
               at("pc-1", 0, 0, 6), at("orc", 30, 0))
    assert roof["effects"][0]["distance_cells"] == 30


def test_prone_creature_attacked_from_the_air_is_not_within_5_feet(client):
    """La hauteur compte aussi pour « à 1,5 m » (créature à terre : avantage au contact, désavantage au-delà)."""
    prone = at("pc-1", 0, 0, conditions=[{"id": "prone"}], armor_class=12)
    attack = {"kind": "attack_roll", "rollers": [{"creature": "harpy", "modifier": 5}], "target": "pc-1"}
    near = act(client, attack, prone, at("harpy", 1, 0, 1.5))["rolls"][0]
    above = act(client, attack, prone, at("harpy", 1, 0, 4.5))["rolls"][0]
    assert near["mode"] == "advantage" and above["mode"] == "disadvantage"
    # Une altitude non entière compte pour la case qui la contient, comme pour check_range : à 2,9 m, au contact.
    assert act(client, attack, prone, at("harpy", 1, 0, 2.9))["rolls"][0]["mode"] == "advantage"


# Zones d'effet (HA-9) -------------------------------------------------------------------------------------------------

def test_sphere_touches_a_flying_creature_within_its_radius_only(client):
    """HA-9 : une sphère touche une créature en l'air dans son rayon, pas au-delà. Une créature de taille moyenne occupe
    1,5 m de haut à partir de son altitude : la sphère la touche si elle atteint une partie de son espace."""
    fireball = {"shape": "sphere", "size_feet": 20, "origin": {"x": 10, "y": 10}}
    crowd = (at("ground", 10, 10), at("low", 10, 10, 4.5), at("high", 10, 10, 7.5), at("side", 12, 10, 1.5))
    assert touched(client, fireball, *crowd) == {"ground", "low", "side"}
    # Une boule de feu qui éclate à 9 m de haut ne touche pas le sol, mais touche la créature qui vole à côté.
    burst = {**fireball, "origin": {"x": 10, "y": 10, "altitude_m": 9}}
    assert touched(client, burst, *crowd) == {"low", "high"}


def test_cone_on_the_ground_does_not_touch_a_high_creature(client):
    """HA-9 : un cône au sol ne touche pas une créature à 15 m (Mains brûlantes, cône de 4,5 m)."""
    cone = {"shape": "cone", "size_feet": 15, "origin": {"x": 0, "y": 0.5}, "direction": {"x": 1, "y": 0}}
    crowd = (at("orc", 1, 0), at("bat", 1, 0, 15), at("hawk", 2, 0, 1.5))
    assert touched(client, cone, *crowd) == {"orc", "hawk"}
    # Paquet antérieur à 1.9.0 : la carte est à plat, l'altitude n'est pas lue.
    assert touched(client, cone, *crowd, version="1.8.0") == {"orc", "bat", "hawk"}
    # Une zone est horizontale : une direction qui monte est refusée.
    tilted = {**cone, "direction": {"x": 1, "y": 0, "altitude_m": 3}}
    act(client, {"kind": "area_of_effect", "area": tilted}, *crowd, status=422)


def test_cylinder_has_a_height_and_other_shapes_follow_altitude(client):
    """Cylindre (SRD « Cylinder ») : disque de base à l'origine, sur la hauteur donnée ; sans hauteur, sans limite."""
    column = {"shape": "cylinder", "size_feet": 10, "height_feet": 40, "origin": {"x": 5, "y": 5}}
    crowd = (at("ground", 5, 5), at("mid", 5, 5, 9), at("top", 5, 5, 15), at("under", 5, 5, -3))
    assert touched(client, column, *crowd) == {"ground", "mid"}
    endless = {k: v for k, v in column.items() if k != "height_feet"}
    assert touched(client, endless, *crowd) == {"ground", "mid", "top", "under"}
    # Colonne de flamme : la recette du sort donne la hauteur (12 m) ; seules les créatures dans le cylindre sauvegardent.
    caster = at("pc-1", 0, 0, level=9, spell_slots={"5": 1}, spellcasting_ability="wis", spell_save_dc=15,
                classes=[{"class": "cleric", "level": 9}])
    data = act(client, {"kind": "cast_spell", "user": "pc-1", "spell": "spell/flame-strike", "slot_level": 5,
                        "resource": "spell_slot", "area": {"origin": {"x": 5, "y": 5}}}, caster, *crowd)
    assert {r["creature"] for r in data["rolls"] if r["test"] == "saving_throw"} == {"ground", "mid"}
    # Ligne (5 pieds de large) et cube suivent l'altitude de leur origine.
    line = {"shape": "line", "size_feet": 30, "origin": {"x": 0, "y": 0.5, "altitude_m": 6}, "direction": {"x": 1, "y": 0}}
    assert touched(client, line, at("a", 3, 0, 6), at("b", 3, 0)) == {"a"}
    # Émanation : autour de la créature d'origine, en hauteur aussi.
    aura = {"shape": "emanation", "size_feet": 10, "origin_creature": "pc-1"}
    assert touched(client, aura, at("pc-1", 0, 0), at("above", 0, 0, 3), at("far", 0, 0, 6)) == {"above"}


def test_zone_range_counts_height(client):
    """Le point d'origine doit être à portée du lanceur, hauteur comprise (ZE-9)."""
    action = {"kind": "area_of_effect", "user": "pc-1", "range_feet": 150,
              "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": 0, "y": 0, "altitude_m": 40}}}
    assert only(act(client, action, at("pc-1", 0, 0)), "outcome.zone")["in_range"] is True
    action["area"]["origin"]["altitude_m"] = 50
    assert only(act(client, action, at("pc-1", 0, 0)), "outcome.zone")["in_range"] is False


# Sauts (HA-10) --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("jump, running, strength, feet", [
    ("long", True, 16, 16), ("long", False, 16, 8), ("high", True, 16, 6), ("high", False, 16, 3),
    ("high", True, 1, 0), ("long", False, 15, 7.5)])
def test_jump_follows_strength(client, jump, running, strength, feet):
    """SRD « Long Jump » et « High Jump » : Force en pieds, ou 3 + modificateur de Force ; moitié sans élan."""
    jumper = creature("pc-1", abilities={"str": strength, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10})
    effect = only(act(client, {"kind": "jump", "user": "pc-1", "jump": jump, "running_start": running}, jumper), "outcome.jump")
    assert effect["max_feet"] == feet and effect["max_meters"] == round(feet * 0.3, 2)
    assert effect["rules"] == ["rule:" + jump + "_jump"] and effect["movement_feet"] == feet


def test_jump_is_checked_against_movement_and_distance(client):
    jumper = creature("pc-1")  # Force 10
    effect = only(act(client, {"kind": "jump", "user": "pc-1", "jump": "long", "running_start": True, "jump_feet": 8,
                                "movement_left_feet": 5}, jumper), "outcome.jump")
    assert effect["allowed"] is True and effect["movement_feet"] == 8 and effect["within_movement"] is False
    too_long = only(act(client, {"kind": "jump", "user": "pc-1", "jump": "long", "jump_feet": 8}, jumper), "outcome.jump")
    assert too_long["allowed"] is False and too_long["max_feet"] == 5
    # Le stat block donne la Force d'un monstre ; sans Force connue, le MJ tranche.
    ogre = only(act(client, {"kind": "jump", "user": "ogre", "jump": "long", "running_start": True},
                    {"id": "ogre", "stat_block": "monster/ogre"}), "outcome.jump")
    assert ogre["max_feet"] == 19
    data = act(client, {"kind": "jump", "user": "x", "jump": "high"}, {"id": "x"})
    assert data["outcome"] == "gm_referral" and data["referral"]["missing"] == ["context.creatures[x].abilities.str"]
    act(client, {"kind": "jump", "user": "pc-1"}, jumper, status=422)  # type de saut manquant
    act(client, {"kind": "jump", "user": "nobody", "jump": "long"}, jumper, status=422)


# Chutes (HA-10) -------------------------------------------------------------------------------------------------------

def test_fall_damage_is_rolled_then_applied_with_prone(client):
    """SRD « Falling » : 1d6 contondants par tranche de 3 m, à terre à l'arrivée si la chute inflige des dégâts."""
    victim = at("pc-1", 0, 0, 9, hit_points={"current": 20, "max": 20})
    first = act(client, {"kind": "fall", "user": "pc-1"}, victim)
    assert first["outcome"] == "roll_required"
    [roll] = first["rolls"]
    assert roll["dice"] == {"count": 3, "faces": 6, "keep": "sum"} and roll["damage_type"] == "bludgeoning"
    done = act(client, {"kind": "fall", "user": "pc-1"}, victim, rolls=[{"id": roll["id"], "dice": [3, 4, 5]}])
    fall = only(done, "outcome.fall")
    assert fall == {**fall, "creature": "pc-1", "fall_meters": 9, "fall_feet": 30, "dice": 3, "prone": True,
                    "rules": ["rule:falling"]}
    damage = only(done, "outcome.damage")
    assert damage["total"] == 12 and damage["hit_points"]["after"]["current"] == 8
    prone = only(done, "effect.apply_condition")
    assert prone["creature"] == "pc-1" and prone["condition"] == "condition/prone"
    assert [c["id"] for c in done["conditions"]["pc-1"]] == ["condition/prone"]
    assert [e["type"] for e in done["events"]] == ["damage", "condition_applied"]


def test_fall_height_limits_and_no_damage(client):
    # Au plus 20d6 ; une hauteur explicite et le sol d'arrivée (une estrade à 3 m) sont possibles.
    deep = act(client, {"kind": "fall", "user": "pc-1", "fall_m": 120}, creature("pc-1"))
    assert deep["rolls"][0]["dice"]["count"] == 20
    ledge = act(client, {"kind": "fall", "user": "pc-1", "landing_altitude_m": 3}, at("pc-1", 0, 0, 9.5))
    assert ledge["rolls"][0]["dice"]["count"] == 2
    # Moins de 3 m : aucun dé, aucun dégât, pas à terre.
    short = act(client, {"kind": "fall", "user": "pc-1"}, at("pc-1", 0, 0, 2.5))
    assert short["outcome"] == "effects" and only(short, "outcome.fall")["prone"] is False
    assert [e["brick"] for e in short["effects"]] == ["outcome.fall"]
    # Immunité aux dégâts contondants : aucun dégât, donc pas à terre.
    golem = at("golem", 0, 0, 9, damage_immunities=["bludgeoning"])
    roll_id = act(client, {"kind": "fall", "user": "golem"}, golem)["rolls"][0]["id"]
    safe = act(client, {"kind": "fall", "user": "golem"}, golem, rolls=[{"id": roll_id, "dice": [6, 6, 6]}])
    assert only(safe, "outcome.damage")["total"] == 0 and only(safe, "outcome.fall")["prone"] is False
    assert not [e for e in safe["effects"] if e["brick"] == "effect.apply_condition"]


def test_fall_is_checked(client):
    act(client, {"kind": "fall", "user": "nobody", "fall_m": 6}, creature("pc-1"), status=422)
    act(client, {"kind": "fall", "user": "pc-1", "landing_altitude_m": 12}, at("pc-1", 0, 0, 9), status=422)
    act(client, {"kind": "fall", "user": "pc-1"}, creature("pc-1"), status=422)  # ni hauteur, ni position
    bad = act(client, {"kind": "fall", "user": "pc-1", "fall_m": -1}, creature("pc-1"), status=422)
    assert bad["error"]["code"] == "validation_error"
    old = act(client, {"kind": "fall", "user": "pc-1", "fall_m": 6}, creature("pc-1"), version="1.8.0")
    assert old["outcome"] == "gm_referral" and old["referral"]["reason"] == "unsupported_action"


def test_flying_creature_that_loses_flight_falls(client):
    """HA-10, SRD « Flying » : neutralisée, à terre ou vitesse de vol à 0 → elle tombe, sauf en vol stationnaire."""
    def falls(condition, who):
        data = act(client, {"kind": "apply_condition", "target": who["id"], "condition": condition}, who)
        return [e for e in data["effects"] if e["brick"] == "effect.falls"]

    harpy = at("harpy", 0, 0, 9, flying=True, speeds={"walk": 20, "fly": 40})
    [effect] = falls("condition/prone", harpy)
    assert effect == {**effect, "creature": "harpy", "altitude_m": 9, "reason": "condition/prone", "rules": ["rule:flying"]}
    assert falls("condition/unconscious", harpy)[0]["reason"] in ("condition/incapacitated", "condition/prone")
    assert falls("condition/grappled", harpy)[0]["reason"] == "speed_zero"
    assert falls("condition/poisoned", harpy) == []
    ghost = at("ghost", 0, 0, 9, flying=True, stat_block="monster/ghost")  # vol stationnaire
    assert falls("condition/prone", ghost) == []
    perched = at("harpy", 0, 0, 9, speeds={"walk": 20, "fly": 40})  # posée sur un toit
    assert falls("condition/prone", perched) == []
    # Un état posé par un sort fait aussi tomber : Immobilisation de personne sur un garde qui vole.
    flyer = {**GUARDS[0], "position": {"x": 3, "y": 0, "altitude_m": 6}, "flying": True, "speeds": {"walk": 30, "fly": 30}}
    body = cast("hold-person", "wlk", WARLOCK, flyer, targets=["guard-0"])
    body["context"]["grid"] = METRIC
    held = resolve(client, {**body, "rolls": [{"id": "saving_throw:guard-0", "dice": [2]}]})["data"]
    assert [e["creature"] for e in held["effects"] if e["brick"] == "effect.falls"] == ["guard-0"]
    old = act(client, {"kind": "apply_condition", "target": "harpy", "condition": "condition/prone"}, harpy, version="1.8.0")
    assert not [e for e in old["effects"] if e["brick"] == "effect.falls"]


# Contrat --------------------------------------------------------------------------------------------------------------

def test_invalid_heights_inputs_use_the_common_error_envelope(client):
    for action in ({"kind": "measure_path", "path": path((0, 0, 0), (1, 0, 0)), "movement_mode": "swim"},
                   {"kind": "measure_path", "path": [{"x": 0, "y": 0, "altitude_m": 20000}, {"x": 1, "y": 0}]},
                   {"kind": "jump", "user": "pc-1", "jump": "sideways"},
                   {"kind": "measure_path", "path": [{"x": 0, "y": 0, "z": 1}, {"x": 1, "y": 0}]}):
        error = act(client, action, creature("pc-1"), status=422)["error"]
        assert error["code"] == "validation_error"


def test_heights_labels_in_french(client):
    fr = client.get("/api/v1/editions/" + EDITION + "/resolution", params={"lang": "fr"}).json()["data"]
    assert fr["labels"]["jump:high"] == "Saut en hauteur" and fr["labels"]["movement:fly"] == "En vol"


def test_mcp_resolves_heights_like_rest(client):
    import asyncio

    body = request({"kind": "fall", "user": "pc-1", "fall_m": 6}, creature("pc-1"), grid=METRIC)

    async def check():
        result = await client.app.state.mcp.call_tool("resolve_action", {"request": body, "edition": EDITION})
        assert not result.is_error
        return result.structured_content
    assert asyncio.run(check()) == resolve(client, body)
    tools = asyncio.run(client.app.state.mcp.list_tools())
    description = next(t.description for t in tools if t.name == "resolve_action")
    assert "jump" in description and "fall" in description
