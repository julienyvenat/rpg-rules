"""Modules de système (CDC Systèmes de règles multiples, lot 1, SR-1) : manifeste, facettes, routes, cache, validation."""
import asyncio
import json
import shutil
from pathlib import Path
from time import perf_counter

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.checks import LABELS as CHECK_LABELS, SKILL_ABILITIES
from rpg_rules.modules import FACETS, load_modules
from rpg_rules.engine.package import load_packages

from .test_core_api import client, service_db  # noqa: F401

EDITION = "dnd5e-srd-5.2.1"
BASE = "/api/v1/editions/" + EDITION


def test_module_describes_identity_license_and_all_facets(client):
    data = client.get(BASE + "/module", params={"lang": "fr"}).json()
    module = data["data"]
    assert module["id"] == EDITION and module["system_id"] == "dnd5e" and module["version"] == "1.1.0"
    assert module["name"] == "Cinquième édition (SRD 5.2.1)" and module["languages"] == ["en", "fr"]
    assert module["kernel"] == "d20" and module["text_only"] is False and len(module["sha256"]) == 64
    assert [f["id"] for f in module["facets"]] == list(FACETS) and all(f["provided"] for f in module["facets"])
    assert module["facets"][1]["name"] == "Économie d’action"
    # Licence et attribution du module : celles de son édition, dans l'enveloppe habituelle.
    assert data["license"] == "CC-BY-4.0" and data["attribution"].startswith("Cette œuvre")


def test_text_only_module_provides_no_facet(client):
    module = client.get("/api/v1/editions/text-only/module").json()["data"]
    assert module["text_only"] is True and module["kernel"] is None
    assert not any(f["provided"] or f["routes"] for f in module["facets"])
    response = client.get("/api/v1/editions/text-only/module/resolution")
    assert response.status_code == 404


def test_resolution_facet_comes_from_the_kernel_and_package(client):
    data = client.get(BASE + "/module/resolution").json()["data"]
    package = client.get(BASE + "/resolution").json()["data"]
    assert data["catalog"] == {"version": package["version"], "sha256": package["sha256"]}
    resolution = data["data"]
    assert resolution["kernel"]["id"] == "d20" and resolution["kernel"]["dice"] == {"count": 1, "faces": 20}
    assert resolution["kernel"]["degrees"] == ["failure", "success"]
    assert resolution["kernel"]["natural_results"] == package["kernel"]["params"]["natural_results"]
    assert set(resolution["kernel"]["modes"]) == {"normal", "advantage", "disadvantage"}
    assert resolution["dc_scale"] == package["dc_scale"] and resolution["critical"] == package["critical"]
    assert resolution["labels"]["very_easy"] == package["labels"]["very_easy"]
    assert {r["id"] for r in data["routes"]} == {"resolution", "resolve"}


def test_action_economy_currency_zones_and_grid_in_french(client):
    def facet(name):
        return client.get(BASE + "/module/" + name, params={"lang": "fr"}).json()["data"]["data"]

    economy = facet("action_economy")
    assert [(slot["id"], slot["label"]) for slot in economy["per_turn"]] == [
        ("action", "Action"), ("bonus", "Action bonus"), ("reaction", "Réaction")]
    assert economy["time"]["units"]["round"]["seconds"] == 6 and economy["movement"]["budget"] == "speed"
    currency = facet("currency")
    assert currency["trade"]["coins"]["gp"] == 100 and currency["coin_labels"]["gp"] == {"name": "Pièce d’or", "abbreviation": "po"}
    zones = facet("zones")
    assert {f"shape/{key}" for key in zones["zones"]["shapes"]} <= set(zones["labels"]) and zones["labels"]["shape/cone"] == "Cône"
    grid = facet("grid")
    assert grid["zones"] == {"default_cell_feet": 5, "meters_per_foot": 0.3} and "diagonal_method" in grid["distances"]
    abilities = facet("abilities_skills")
    assert abilities["abilities"] == ["str", "dex", "con", "int", "wis", "cha"] and abilities["labels"]["str"]
    assert facet("conditions")["encoded_conditions"]


def test_module_gives_services_what_they_used_to_copy(client):
    """Lot 2 (SR-3) : compétences, abréviations, libellés des modes, degrés et résultats naturels, types de repos."""
    def facet(name, lang="fr"):
        return client.get(BASE + "/module/" + name, params={"lang": lang}).json()["data"]["data"]

    abilities = facet("abilities_skills")
    assert abilities["abbreviations"] == {"str": "FOR", "dex": "DEX", "con": "CON", "int": "INT", "wis": "SAG", "cha": "CHA"}
    assert facet("abilities_skills", "en")["abbreviations"]["wis"] == "WIS"
    long = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int", "wisdom": "wis",
            "charisma": "cha"}
    assert {skill["id"]: skill["ability"] for skill in abilities["skills"]} == {
        key: long[value] for key, value in SKILL_ABILITIES.items()}
    assert {skill["id"]: skill["label"] for skill in abilities["skills"]} == CHECK_LABELS["fr"]
    assert {skill["id"]: skill["label"] for skill in facet("abilities_skills", "en")["skills"]} == CHECK_LABELS["en"]
    resolution = facet("resolution")
    kernel = resolution["kernel"]
    wanted = set(kernel["modes"]) | set(kernel["degrees"]) | {
        result for faces in kernel["natural_results"].values() for result in faces.values()}
    assert wanted <= set(resolution["labels"]), wanted - set(resolution["labels"])
    assert resolution["labels"]["advantage"] == "Avantage" and resolution["labels"]["critical_hit"] == "Coup critique"
    # Les libellés du paquet complètent ceux du module sans jamais s'écrire dans le manifeste gardé en mémoire.
    manifest = client.app.state.engine.modules.manifests[EDITION]["facets"]["resolution"]["data"]["labels"]
    assert "attack_roll" not in manifest and "normal" not in manifest
    economy = facet("action_economy")
    assert [(slot["id"], slot["timing"]) for slot in economy["per_turn"]] == [
        ("action", "own_turn"), ("bonus", "own_turn"), ("reaction", "any_time")]
    # `id` : le repos tel que le moteur le reçoit (`condition_event` rest) ; `unit` : sa durée dans time.units.
    assert [(rest["id"], rest["unit"], rest["label"]) for rest in economy["rests"]] == [
        ("short", "short_rest", "Repos court"), ("long", "long_rest", "Repos long")]
    assert {rest["unit"] for rest in economy["rests"]} <= set(economy["time"]["units"])


def test_every_route_of_every_facet_answers(client):
    module = client.get(BASE + "/module").json()["data"]
    paths = {route["path"]: route for facet in module["facets"] for route in facet["routes"]}
    assert paths, "le module 5e cite des routes"
    for path, route in paths.items():
        if route["method"] != "GET" or "{" in path:
            continue
        params = {"xp": 0} if path.endswith("/progression/level") else {}
        response = client.get(path, params=params)
        assert response.status_code == 200, (path, response.text[:200])


def test_unknown_facet_and_unknown_edition_are_404(client):
    assert client.get(BASE + "/module/spaceships").status_code == 404
    assert client.get("/api/v1/editions/nope/module").status_code == 404


def test_facets_are_cached(client):
    modules = client.app.state.engine.modules
    first = client.get(BASE + "/module/resolution").json()
    cached = dict(modules.cache)
    started = perf_counter()
    for _ in range(50):
        again = client.get(BASE + "/module/resolution").json()
    assert again == first and modules.cache.keys() == cached.keys()
    assert all(modules.cache[key] is value for key, value in cached.items())
    # Lecture en cache : 50 lectures HTTP restent loin d'un surcoût perceptible, même sur le NAS partagé.
    assert perf_counter() - started < 5


def test_mcp_tool_reads_the_module(client):
    async def call(arguments):
        result = await client.app.state.mcp.call_tool("get_rules_module", arguments)
        assert not result.is_error
        return result.structured_content
    economy = asyncio.run(call({"edition": EDITION, "facet": "action_economy", "lang": "fr"}))
    assert economy["data"]["data"]["per_turn"][2]["label"] == "Réaction"
    assert asyncio.run(call({}))["data"]["id"] == EDITION


@pytest.fixture
def data_copy(tmp_path):
    target = tmp_path / "data"
    shutil.copytree(DEFAULT_DATA, target, ignore=shutil.ignore_patterns("entities", "sections.json", "ingest_report.json"))
    return target


def rewrite(path, change):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    change(manifest)
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


@pytest.mark.parametrize("change, message", [
    (lambda m: m["facets"].pop("currency"), "must declare exactly the facets"),
    (lambda m: m["facets"].__setitem__("spaceships", None), "must declare exactly the facets"),
    (lambda m: m["facets"]["grid"]["package"].append("zones.hexes"), "Unknown package path zones.hexes"),
    (lambda m: m["facets"]["reference"]["routes"].append("bestiary"), "Unknown route bestiary"),
    (lambda m: m["facets"].__setitem__("progression", {}), "Empty facet progression"),
    (lambda m: m.__setitem__("edition_id", "other"), "Invalid module manifest"),
])
def test_invalid_manifests_are_refused_at_startup(data_copy, change, message):
    rewrite(data_copy / "dnd5e" / "srd-5.2.1" / "module.json", change)
    with pytest.raises(ValueError, match=message):
        load_modules(data_copy, load_packages(data_copy))


def test_text_only_edition_must_not_provide_facets(data_copy):
    rewrite(data_copy / "text-only" / "v1" / "module.json", lambda m: m["facets"].__setitem__("grid", {"routes": ["sections"]}))
    with pytest.raises(ValueError, match="text-only edition provides no facet"):
        load_modules(data_copy, load_packages(data_copy))


def test_rules_cited_by_module_data_exist(client):
    manifest = json.loads((Path(DEFAULT_DATA) / "dnd5e" / EDITION.removeprefix("dnd5e-") / "module.json").read_text(encoding="utf-8"))

    def rules(value):
        if isinstance(value, dict):
            return [*value.get("rules", []), *(r for k, v in value.items() if k != "rules" for r in rules(v))]
        return [r for item in value for r in rules(item)] if isinstance(value, list) else []
    cited = {rule for facet in manifest["facets"].values() if facet for rule in rules(facet.get("data", {}))}
    assert len(cited) >= 5
    for section in cited:
        assert client.get(f"{BASE}/sections/{section}").status_code == 200, section


def test_published_modules_are_valid():
    modules = load_modules(DEFAULT_DATA, load_packages(DEFAULT_DATA))
    assert set(modules) == {EDITION, "sf2e-player-core", "text-only"}
