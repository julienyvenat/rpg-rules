"""Voyages (CDC Carte du monde, lot 2, MO-8) : paquet 1.12.0, durée selon le rythme, le terrain, la route et la monture."""
from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.travel_package import build_travel_package
from .test_conditions_time import act
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_distances import load
from .test_resolution import PACKAGE_1_12_0, creature, request, resolve

HOUR, DAY = 3600, 86400


def estimate(client, version=None, status=200, **activity):
    body = request({"kind": "estimate_duration", "activity": {"type": "travel", **activity}}, creature("pc-1"))
    if version:
        body["catalog_version"] = version
    data = resolve(client, body, status=status)
    return data["data"]["effects"][0] if status == 200 else data


def test_package_1_12_0_is_reproducible_and_sealed(client):
    published = load("resolution_versions/1.12.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.12.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_12_0
    base = load("resolution_versions/1.11.0.json")
    assert {k: v for k, v in published.items() if k != "sha256"} == build_travel_package(base)
    assert published["recipes"] == base["recipes"] and published["kernel"] == base["kernel"]
    travel = package["time"]["activities"]["travel"]
    assert travel["terrains"]["mountain"] == {"max_pace": "slow"} and travel["terrains"]["grassland"] == {"max_pace": "fast"}
    assert travel["mount"] == {"gallop_hours_per_day": 1, "gallop_factor": 2}
    catalog = client.get(f"/api/v1/editions/{EDITION}/resolution", params={"lang": "fr"}).json()["data"]
    assert catalog["labels"]["terrain:swamp"] == "Marais" and catalog["labels"]["pace:slow"] == "Lente"


def test_three_days_on_foot_at_normal_pace(client):
    """72 miles à pied au rythme normal : trois journées de 8 h, l'arrivée le soir du troisième jour."""
    trip = estimate(client, pace="normal", distance_miles=72)
    assert (trip["days"], trip["seconds"], trip["elapsed_seconds"]) == (3, 24*HOUR, 2*DAY + 8*HOUR)
    assert (trip["pace"], trip["miles_per_day"], trip["day_seconds"]) == ("normal", 24, 8*HOUR)
    assert (trip["last_day_miles"], trip["last_day_seconds"]) == (24, 8*HOUR)
    assert "terrain" not in trip and "mounted" not in trip


def test_pace_changes_the_duration(client):
    assert estimate(client, pace="fast", distance_miles=60)["days"] == 2
    assert estimate(client, pace="slow", distance_miles=60)["days"] == 4
    assert estimate(client, pace="fast", distance_miles=60)["day_seconds"] == 7*HOUR + 30*60


def test_terrain_caps_the_pace(client):
    """Montagne : allure lente au plus (« Travel Terrain ») ; le rythme demandé reste dans la réponse."""
    trip = estimate(client, pace="fast", distance_miles=36, terrain="mountain")
    assert (trip["pace"], trip["requested_pace"], trip["max_pace"], trip["terrain"]) == ("slow", "fast", "slow", "mountain")
    assert trip["days"] == 2 and trip["elapsed_seconds"] == DAY + 9*HOUR
    plain = estimate(client, pace="fast", distance_miles=36, terrain="grassland")
    assert plain["pace"] == "fast" and "requested_pace" not in plain
    assert "rule:travel_terrain" in trip["rules"]


def test_good_road_raises_the_maximum_pace_one_step(client):
    forest = estimate(client, pace="fast", distance_miles=30, terrain="forest")
    road = estimate(client, pace="fast", distance_miles=30, terrain="forest", road=True)
    assert (forest["pace"], road["pace"], road["max_pace"], road["road"]) == ("normal", "fast", "fast", True)
    assert road["days"] == 1 and forest["days"] == 2


def test_mounts_gallop_one_hour_a_day(client):
    """À cheval : deux fois la distance pendant 1 h par jour (puis repos des montures) ; 24 + 3 miles par jour au normal."""
    trip = estimate(client, pace="normal", distance_miles=54, mounted=True)
    assert (trip["mounted"], trip["miles_per_day"], trip["days"]) == (True, 27, 2)
    assert trip["seconds"] == 16*HOUR and trip["elapsed_seconds"] == DAY + 8*HOUR
    short = estimate(client, pace="normal", distance_miles=6, mounted=True)
    assert short["seconds"] == HOUR and short["days"] == 1
    sprint = estimate(client, pace="normal", distance_feet=3000, mounted=True)
    assert sprint["seconds"] == 300 and sprint["days"] == 0


def test_waterborne_and_unknown_terrain(client):
    boat = act(client, {"kind": "estimate_duration", "activity": {"type": "travel", "pace": "normal", "distance_miles": 40,
                                                                    "terrain": "waterborne"}}, creature("pc-1"))
    assert boat["outcome"] == "gm_referral" and boat["referral"]["reason"] == "vessel_speed"
    estimate(client, pace="normal", distance_miles=10, terrain="lava", status=422)


def test_older_package_refuses_terrain_and_mounts(client):
    assert estimate(client, version="1.11.0", pace="normal", distance_miles=72)["days"] == 3
    estimate(client, version="1.11.0", pace="normal", distance_miles=10, terrain="forest", status=422)
    estimate(client, version="1.11.0", pace="normal", distance_miles=10, mounted=True, status=422)
