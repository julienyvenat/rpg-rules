"""Mesure des distances (CDC Mesure des distances, lot 0) : paquet 1.8.0, actions `measure_path` et `check_range`."""
import json

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.distances_package import build_distances_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_8_0, PACKAGE_1_10_0, creature, request, resolve
from .test_spells import SRD

METRIC = {"distance_per_cell": 1.5, "unit": "m"}


def load(name):
    return json.loads((SRD / name).read_text(encoding="utf-8"))


def at(cid, x, y, **extra):
    return creature(cid, position={"x": x, "y": y}, **extra)


def points(*xy):
    return [{"x": x, "y": y} for x, y in xy]


def measure(client, path, *, rules=(), creatures=None, status=200, **action):
    body = request({"kind": "measure_path", "path": points(*path), **action}, *(creatures or [creature("pc-1")]),
                   grid=METRIC, house_rules=list(rules))
    return resolve(client, body, status=status)


def distance(data):
    [effect] = data["effects"]
    assert effect["brick"] == "outcome.distance"
    return effect


def ranges(client, user, targets, status=200, **action):
    body = request({"kind": "check_range", "user": user["id"], "targets": [t["id"] for t in targets], **action}, user, *targets)
    data = resolve(client, body, status=status)
    return data if status != 200 else {e["target"]: e for e in data["data"]["effects"]}


def parameter_rule(slug, value, status="validated"):
    return {"id": "house-rule/" + slug, "universe": "universe/grim", "target": "parameter/" + slug, "mode": "replace",
            "recipe": {"value": value}, "status": status, "validator": "user/gm-grim",
            "validated_at": "2026-12-15T08:00:00Z", "revision": 1, "title": {"en": "House rule", "fr": "Règle maison"}}


def test_package_1_8_0_is_reproducible_and_sealed():
    published = load("resolution_versions/1.8.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.8.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_8_0
    base = load("resolution_versions/1.7.0.json")
    assert {k: v for k, v in published.items() if k != "sha256"} == build_distances_package(base)
    assert published["recipes"] == base["recipes"] and published["trade"] == base["trade"]
    assert {"measure_path", "check_range"} <= set(package["actions"])
    assert package["distances"]["diagonal_method"] == "equal" and package["distances"]["difficult_terrain_multiplier"] == 2


def test_ruler_in_meters_and_cells_with_srd_diagonals(client):
    """MD-1 : « 9 m (6 cases) » ; SRD 5.2.1 « Playing on a Grid » : une case diagonale coûte une case."""
    data = measure(client, [(0, 0), (6, 0)])["data"]
    assert data["outcome"] == "effects" and data["catalog"] == {"version": "1.10.0", "sha256": PACKAGE_1_10_0}
    straight = distance(data)
    assert straight["cells"] == 6 and straight["feet"] == 30 and straight["meters"] == 9
    assert straight["diagonal_method"] == "equal" and straight["rules"] == ["rule:grid_movement"]
    # MD-2 : trajet qui tourne, un segment par point de passage ; la diagonale compte comme une case droite.
    turning = distance(measure(client, [(0, 0), (3, 3), (3, 6)])["data"])
    assert [s["cells"] for s in turning["segments"]] == [3, 3] and turning["cells"] == 6 and turning["meters"] == 9
    # Positions dans une case : la case qui les contient.
    assert distance(measure(client, [(0.4, 0.9), (6.2, 0.1)])["data"])["cells"] == 6


def test_diagonal_method_set_by_house_rule(client):
    """MD-1 : méthode des diagonales ajustable en règle maison (alternance 1-2 cases, ou distance euclidienne)."""
    alternate = [parameter_rule("distances-diagonal-method", "alternate")]
    data = measure(client, [(0, 0), (3, 3)], rules=alternate)["data"]
    assert distance(data)["cells"] == 4 and distance(data)["feet"] == 20 and distance(data)["diagonal_method"] == "alternate"
    assert [r["target"] for r in data["catalog"]["house_rules"]] == ["parameter/distances-diagonal-method"]
    # L'alternance se poursuit d'un segment à l'autre : 1 + 2.
    assert distance(measure(client, [(0, 0), (1, 1), (2, 2)], rules=alternate)["data"])["cells"] == 3
    euclidean = distance(measure(client, [(0, 0), (3, 4)], rules=[parameter_rule("distances-diagonal-method", "euclidean")])["data"])
    assert euclidean["cells"] == 5 and euclidean["meters"] == 7.5
    # Règle proposée, pas encore validée : la méthode du système reste en vigueur.
    proposed = measure(client, [(0, 0), (3, 3)], rules=[parameter_rule("distances-diagonal-method", "alternate", "proposed")])["data"]
    assert distance(proposed)["cells"] == 3 and proposed["notes"][0]["code"] == "house_rule_not_validated"


@pytest.mark.parametrize("value", ["hex", 2, None, True])
def test_diagonal_method_house_rule_is_checked(client, value):
    measure(client, [(0, 0), (1, 1)], rules=[parameter_rule("distances-diagonal-method", value)], status=422)


def test_difficult_terrain_doubles_movement_and_remaining_movement(client):
    """MD-16 : chaque case de terrain difficile coûte le double (glossaire « Difficult Terrain ») ; MD-4, MD-6 : reste."""
    mud = [{"x": 2, "y": 0}, {"x": 3, "y": 0}]
    effect = distance(measure(client, [(0, 0), (4, 0)], difficult_cells=mud, movement_left_feet=25)["data"])
    assert effect["cells"] == 4 and effect["movement_cells"] == 6 and effect["movement_feet"] == 30
    assert effect["movement_meters"] == 9 and effect["difficult_cells"] == 2
    assert effect["remaining_feet"] == 0 and effect["within_movement"] is False
    assert effect["rules"] == ["rule:grid_movement", "rule:difficult_terrain"]
    enough = distance(measure(client, [(0, 0), (4, 0)], difficult_cells=mud, movement_left_feet=40)["data"])
    assert enough["remaining_feet"] == 10 and enough["within_movement"] is True
    # La case de départ ne compte pas : seule l'entrée dans une case coûte.
    assert distance(measure(client, [(2, 0), (4, 0)], difficult_cells=mud)["data"])["movement_cells"] == 3
    triple = [parameter_rule("distances-difficult-terrain-multiplier", 3)]
    assert distance(measure(client, [(0, 0), (4, 0)], difficult_cells=mud, rules=triple)["data"])["movement_cells"] == 8


def test_difficult_terrain_with_alternate_diagonals_and_large_creature(client):
    alternate = [parameter_rule("distances-diagonal-method", "alternate")]
    # Deuxième diagonale (2 cases) dans la boue : 1 + 2×2.
    effect = distance(measure(client, [(0, 0), (2, 2)], difficult_cells=[{"x": 2, "y": 2}], rules=alternate)["data"])
    assert effect["cells"] == 3 and effect["movement_cells"] == 5
    # Une créature de 2×2 cases paie le terrain difficile dès qu'une case de son espace en contient.
    ogre = creature("ogre", size_cells=2)
    big = distance(measure(client, [(0, 0), (2, 0)], user="ogre", creatures=[ogre], difficult_cells=[{"x": 3, "y": 1}])["data"])
    assert big["movement_cells"] == 3


def test_measure_path_is_checked(client):
    measure(client, [(0, 0)], status=422)
    measure(client, [(0, 0), (5000, 0)], status=422)  # trajet trop long
    measure(client, [(0, 0), (1, 0)], user="nobody", status=422)


def test_weapon_ranges_normal_long_and_out_of_range(client):
    """MD-7 : arc long 150/600 pieds, désavantage au-delà de la portée normale, hors de portée au-delà de la longue."""
    archer = at("pc-1", 0, 0)
    near, far, beyond = at("orc-1", 10, 0), at("orc-2", 40, 0), at("orc-3", 130, 0)
    out = ranges(client, archer, [near, far, beyond], item="equipment/longbow")
    assert out["orc-1"]["band"] == "normal" and out["orc-1"]["distance_feet"] == 50 and out["orc-1"]["disadvantage"] is False
    assert out["orc-2"] | {} == {**out["orc-2"], "band": "long", "distance_feet": 200, "normal_feet": 150, "long_feet": 600,
                                  "disadvantage": True}
    assert out["orc-3"]["band"] == "out_of_range" and out["orc-3"]["rules"] == ["rule:weapon_range"]
    # Dague : corps à corps au contact, lancer 20/60 pieds.
    dagger = ranges(client, archer, [at("orc-1", 1, 1), at("orc-2", 5, 0)], item="equipment/dagger")
    assert dagger["orc-1"]["band"] == "normal" and dagger["orc-2"]["band"] == "long"
    # Allonge : 10 pieds au corps à corps.
    glaive = ranges(client, archer, [at("orc-1", 2, 0), at("orc-2", 3, 0)], item="equipment/glaive")
    assert glaive["orc-1"]["band"] == "normal" and glaive["orc-2"]["band"] == "out_of_range"
    assert glaive["orc-1"]["rules"] == ["rule:reach"]
    # Fléchette : arme à distance sans munitions, lancer 20/60 pieds ; pas d'attaque de corps à corps.
    dart = ranges(client, archer, [at("orc-1", 4, 0), at("orc-2", 5, 0), at("orc-3", 13, 0)], item="equipment/dart")
    assert [dart[t]["band"] for t in ("orc-1", "orc-2", "orc-3")] == ["normal", "long", "out_of_range"]
    # Positions dans une case : la case qui les contient, comme pour un trajet.
    snapped = ranges(client, at("pc-1", 0.5, 0), [at("orc-1", 1.7, 0.2)], item="equipment/dagger")["orc-1"]
    assert snapped["distance_cells"] == 1 and snapped["band"] == "normal"


def test_spell_ranges_and_explicit_range(client):
    caster = at("pc-1", 0, 0)
    bolt = ranges(client, caster, [at("orc-1", 24, 0), at("orc-2", 25, 0)], spell="spell/fire-bolt")
    assert bolt["orc-1"]["band"] == "normal" and bolt["orc-1"]["long_feet"] is None
    assert bolt["orc-2"]["band"] == "out_of_range" and bolt["orc-2"]["distance_feet"] == 125
    touch = ranges(client, caster, [at("ally", 1, 1), at("far", 2, 0)], spell="spell/cure-wounds")
    assert touch["ally"]["band"] == "normal" and touch["far"]["band"] == "out_of_range"
    custom = ranges(client, caster, [at("orc-1", 10, 0)], range_feet=30, long_range_feet=120)
    assert custom["orc-1"]["band"] == "long" and custom["orc-1"]["disadvantage"] is True
    # Sort personnel : le lanceur seul ; une autre cible (cône, émanation) relève de la zone d'effet, renvoi au MJ.
    body = request({"kind": "check_range", "user": "pc-1", "targets": ["pc-1"], "spell": "spell/shield"}, caster)
    [effect] = resolve(client, body)["data"]["effects"]
    assert effect["band"] == "normal" and effect["distance_feet"] == 0
    body = request({"kind": "check_range", "user": "pc-1", "targets": ["orc-1"], "spell": "spell/burning-hands"},
                   caster, at("orc-1", 1, 0))
    data = resolve(client, body)["data"]
    assert data["outcome"] == "gm_referral" and data["referral"]["reason"] == "range_self"


def test_range_follows_house_diagonals_and_large_creatures(client):
    """La portée se compte par le plus court chemin, avec la méthode des diagonales de la table (SRD « Ranges »)."""
    caster, target = at("pc-1", 0, 0), at("orc-1", 6, 6)
    assert ranges(client, caster, [target], range_feet=30)["orc-1"]["band"] == "normal"
    body = request({"kind": "check_range", "user": "pc-1", "targets": ["orc-1"], "range_feet": 30}, caster, target,
                   house_rules=[parameter_rule("distances-diagonal-method", "alternate")])
    [effect] = resolve(client, body)["data"]["effects"]
    assert effect["distance_feet"] == 45 and effect["band"] == "out_of_range"
    # Un dragon de 4×4 cases : la distance part du bord de son espace.
    dragon = at("dragon", 10, 0, size_cells=4)
    assert ranges(client, caster, [dragon], range_feet=50)["dragon"]["distance_feet"] == 50


def test_check_range_is_checked(client):
    caster = at("pc-1", 0, 0)
    ranges(client, caster, [at("orc-1", 1, 0)], status=422)  # ni arme, ni sort, ni portée
    ranges(client, caster, [at("orc-1", 1, 0)], item="equipment/no-such-thing", status=422)
    ranges(client, caster, [creature("orc-1")], range_feet=30, status=422)  # cible non placée
    ranges(client, creature("pc-1"), [at("orc-1", 1, 0)], range_feet=30, status=422)  # tireur non placé
    ranges(client, caster, [at("orc-1", 1, 0)], range_feet=30, long_range_feet=10, status=422)  # longue < normale
    ranges(client, caster, [at("orc-1", 1, 0)], long_range_feet=60, status=422)  # longue sans normale
    ranges(client, caster, [at("orc-1", 1, 0)], item="equipment/longbow", long_range_feet=900, status=422)


def test_older_package_does_not_measure(client):
    body = request({"kind": "measure_path", "path": points((0, 0), (1, 0))}, creature("pc-1"))
    data = resolve(client, {**body, "catalog_version": "1.7.0"})["data"]
    assert data["outcome"] == "gm_referral" and data["referral"]["reason"] == "unsupported_action"


def test_distance_parameters_are_published(client):
    package = client.get("/api/v1/editions/" + EDITION + "/resolution").json()["data"]
    assert package["house_rule_parameters"]["distances-diagonal-method"] == {
        "target": "parameter/distances-diagonal-method", "path": "distances.diagonal_method", "type": "enum",
        "values": ["equal", "alternate", "euclidean"], "value": "equal"}
    assert package["house_rule_parameters"]["distances-difficult-terrain-multiplier"]["value"] == 2
    fr = client.get("/api/v1/editions/" + EDITION + "/resolution", params={"lang": "fr"}).json()["data"]
    assert fr["labels"]["diagonal:alternate"] == "Diagonales alternées (1 case, puis 2)"


def test_mcp_resolves_like_rest(client):
    """La même mesure par l'outil MCP `resolve_action` et par l'API REST (outils du moteur REST + MCP)."""
    import asyncio

    body = request({"kind": "measure_path", "path": points((0, 0), (3, 3))}, creature("pc-1"), grid=METRIC)

    async def check():
        result = await client.app.state.mcp.call_tool("resolve_action", {"request": body, "edition": EDITION})
        assert not result.is_error
        return result.structured_content
    assert asyncio.run(check()) == resolve(client, body)
