"""Lumière et vision dans le noir (CDC Murs, portes, vision et éclairage, lot 4, MV-15 et MV-18) : paquet 1.5.0.

La table envoie l'éclairage de la case de chaque créature (`light` : bright, dim, darkness) et sa vision dans le noir
(`darkvision_ft`, lue sur la fiche) ; le moteur en tire les effets du SRD 5.2.1 (« Vision and Light »)."""
import json
from pathlib import Path

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import content_hash, load_packages

from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_5_0, creature, request, resolve as respond


def resolve(client, body, lang="en", status=200):
    answer = respond(client, body, lang, status)
    return answer["data"] if status == 200 else answer


def perception(*creatures, target=None, facts=None, catalog=None):
    action = {"kind": "ability_check", "ability": "wis", "skill": "perception", "dc": 15, "rollers": ["pc-1"]}
    if target:
        action["target"] = target
    if facts:
        action["facts"] = facts
    body = request(action, *creatures, grid={"distance_per_cell": 5})
    if catalog:
        body["catalog_version"] = catalog
    return body


def at(cid, x, y, **extra):
    return creature(cid, position={"x": x, "y": y}, **extra)


def test_package_is_sealed_and_cites_vision_and_light():
    published = json.loads((Path(DEFAULT_DATA) / "dnd5e" / "srd-5.2.1" / "resolution_versions" / "1.5.0.json").read_text())
    package = load_packages(DEFAULT_DATA)[EDITION]["1.5.0"]
    assert package["sha256"] == published["sha256"] == content_hash(published) == PACKAGE_1_5_0
    assert package["rules"]["light"] == {"section": "playing-the-game/exploration/vision-and-light"}
    assert package["light"]["levels"] == ["darkness", "dim", "bright"]


def test_dim_light_gives_disadvantage_on_perception(client):
    data = resolve(client, perception(at("pc-1", 0, 0, light="dim")))
    roll = data["rolls"][0]
    assert data["catalog"]["version"] == "1.11.0"
    assert roll["mode"] == "disadvantage" and roll["disadvantage_sources"] == ["light:dim"]
    assert "rule:light" in roll["rules"]


def test_bright_light_and_other_checks_are_unchanged(client):
    assert resolve(client, perception(at("pc-1", 0, 0, light="bright")))["rolls"][0]["mode"] == "normal"
    stealth = request({"kind": "ability_check", "ability": "dex", "skill": "stealth", "dc": 15, "rollers": ["pc-1"]},
                      at("pc-1", 0, 0, light="dim"))
    assert resolve(client, stealth)["rolls"][0]["mode"] == "normal"


def test_perception_that_does_not_rely_on_sight_ignores_light(client):
    data = resolve(client, perception(at("pc-1", 0, 0, light="darkness"), facts={"requires_sight": False}))
    assert data["rolls"][0]["mode"] == "normal"


def test_darkness_fails_a_check_that_relies_on_sight(client):
    data = resolve(client, perception(at("pc-1", 0, 0, light="darkness")))
    effect = data["effects"][0]
    assert data["outcome"] == "effects" and effect["automatic"] == "fail"
    assert effect["automatic_sources"] == ["light:darkness"]


def test_darkvision_sees_dim_as_bright_and_darkness_as_dim(client):
    dim = resolve(client, perception(at("pc-1", 0, 0, light="dim", darkvision_ft=60)))
    assert dim["rolls"][0]["mode"] == "normal"
    dark = resolve(client, perception(at("pc-1", 0, 0, light="darkness", darkvision_ft=60)))
    assert dark["rolls"][0]["mode"] == "disadvantage" and dark["rolls"][0]["disadvantage_sources"] == ["light:dim"]


def test_the_light_of_the_target_counts_within_darkvision_range(client):
    near = perception(at("pc-1", 0, 0, light="bright", darkvision_ft=60), at("orc", 5, 0, light="darkness"), target="orc")
    assert resolve(client, near)["rolls"][0]["disadvantage_sources"] == ["light:dim"]
    # 13 cases d'écart : 70 pieds, au-delà des 60 pieds de vision dans le noir.
    far = perception(at("pc-1", 0, 0, light="bright", darkvision_ft=60), at("orc", 13, 0, light="darkness"), target="orc")
    assert resolve(client, far)["effects"][0]["automatic_sources"] == ["light:darkness"]


def test_without_light_nothing_changes_and_older_packages_ignore_it(client):
    assert resolve(client, perception(at("pc-1", 0, 0)))["rolls"][0]["mode"] == "normal"
    pinned = resolve(client, perception(at("pc-1", 0, 0, light="dim"), catalog="1.4.0"))
    assert pinned["catalog"]["version"] == "1.4.0" and pinned["rolls"][0]["mode"] == "normal"


def test_invalid_light_is_refused(client):
    resolve(client, perception(at("pc-1", 0, 0, light="twilight")), status=422)
    resolve(client, perception(at("pc-1", 0, 0, darkvision_ft=-5)), status=422)


def test_french_labels_of_light_levels(client):
    data = resolve(client, perception(at("pc-1", 0, 0, light="dim")), lang="fr")
    assert data["rolls"][0]["disadvantage_sources"] == ["light:dim"]
    package = load_packages(DEFAULT_DATA)[EDITION]["1.5.0"]
    assert package["labels"]["light:dim"] == {"en": "Dim Light", "fr": "Lumière faible"}
    assert package["labels"]["light:darkness"] == {"en": "Darkness", "fr": "Ténèbres"}


def test_catalog_gives_darkvision_of_species_and_monsters(client):
    """La fiche (rpg-characters) et la table lisent la portée de vision dans le noir dans le catalogue de résolution."""
    light = client.get(f"/api/v1/editions/{EDITION}/resolution").json()["data"]["light"]
    assert light["species_darkvision_ft"]["species/dwarf"] == 120
    assert light["species_darkvision_ft"]["species/elf"] == 60
    assert "species/human" not in light["species_darkvision_ft"]
    assert light["monster_darkvision_ft"]["monster/aboleth"] == 120
