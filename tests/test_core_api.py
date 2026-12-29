from pathlib import Path
import json

import pytest
from fastapi.testclient import TestClient

from rpg_rules.api.app import create_app
from rpg_rules.core.database import DEFAULT_DATA, build_database
from rpg_rules.core.repository import Repository

EDITION = "dnd5e-srd-5.2.1"
BASE = "/api/v1/editions/" + EDITION


@pytest.fixture(scope="session")
def service_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("service") / "rules.sqlite"
    counts = build_database(DEFAULT_DATA, path)
    # + Starfinder 2e, en anglais seulement : 428 entrées de règles et de création, 38 créatures, 11 sections.
    assert counts["entities"] == 1324 + 428 + 38 and counts["documents"] == (1324 + 519) * 2 + 428 + 38 + 11
    return path


@pytest.fixture
def repo(service_db):
    repository = Repository(service_db)
    yield repository
    repository.close()


@pytest.fixture
def client(service_db):
    with TestClient(create_app(db_path=service_db, rebuild=False)) as client:
        yield client


def test_bilingual_lookup_and_projection(repo):
    for name in ("fireball", "Fireball", "BOULE DE FEU", "Boule de feu"):
        result = repo.get_entity(EDITION, "spell", name, "fr")
        assert result["data"]["id"] == "spell/fireball"
        assert result["data"]["name"] == "Boule de feu"
        assert result["license"] == "CC-BY-4.0" and result["attribution"].startswith("Cette œuvre")
    assert repo.get_entity(EDITION, "spell", "fleche acide", "en")["data"]["id"] == "spell/acid-arrow"
    bilingual = repo.get_entity(EDITION, "spell", "fireball")["data"]
    assert set(bilingual["name"]) == {"en", "fr"}


def test_fts_cross_language_and_accents(repo):
    for query, lang in (("fireball", "fr"), ("boule de feu", "en"), ("fleche acide", "fr")):
        result = repo.search(query, lang, EDITION, ["spell"], limit=200)
        expected = "spell/acid-arrow" if "fleche" in query else "spell/fireball"
        assert expected in {i["id"] for i in result["items"]}
        assert len({i["id"] for i in result["items"]}) == len(result["items"])
    assert repo.search('zzzzinvalid"; DROP TABLE entity; --', "en")["items"] == []


def test_filters_and_pagination(client):
    response = client.get(BASE + "/entities", params={"type": "spell", "level": 3, "class": "wizard", "concentration": "false", "limit": 2})
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["items"]) == 2 and result["total"] > 2
    assert all(e["data"]["level"] == 3 and "wizard" in e["data"]["classes"] and not e["data"]["concentration"] for e in result["items"])
    page = client.get(BASE + "/entities", params={"type": "spell", "level": 3, "class": "wizard", "concentration": "false", "limit": 2, "offset": 2}).json()
    assert not {e["id"] for e in page["items"]} & {e["id"] for e in result["items"]}
    monsters = client.get(BASE + "/entities", params={"type": "monster", "cr_min": 1, "cr_max": 2, "size": "medium"}).json()
    assert monsters["items"]
    assert all(1 <= e["data"]["cr_value"] <= 2 and "medium" in e["data"]["size"] for e in monsters["items"])
    items = client.get(BASE + "/entities", params={"type": "magic_item", "rarity": "rare"}).json()
    assert all("rare" in e["data"]["rarities"] for e in items["items"])


@pytest.mark.parametrize("params", [{"lang": "de"}, {"limit": 0}, {"offset": -1}, {"type": "spell", "level": "3.1"}, {"type": "spell", "level": "nan"}, {"type": "spell", "ritual": "maybe"}, {"type": "spell", "unknown": "1"}, {"level": 1}])
def test_invalid_parameters_have_attribution(client, params):
    response = client.get(BASE + "/entities", params=params)
    assert response.status_code == 422
    assert response.json()["license"] and response.json()["attribution"]


def test_routes_and_schema(client):
    for path in ("/api/v1/systems", "/api/v1/editions", BASE, BASE + "/sections", BASE + "/sections/spells/casting-spells", BASE + "/entity-types", BASE + "/entities/spell/fireball", "/api/v1/search?q=fireball"):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert response.json()["license"] and response.json()["attribution"]
    types = client.get(BASE + "/entity-types").json()["data"]
    assert len(types) == 11
    assert any(f["name"] == "class" for t in types if t["key"] == "spell" for f in t["filters"])
    documentation = client.get("/api/docs")
    assert documentation.status_code == 200
    assert '/static/swagger-ui-bundle.js' in documentation.text
    assert 'cdn.' not in documentation.text
    assert BASE.replace(EDITION, "{edition}") + "/entities/{type}/{slug}" in client.get("/api/openapi.json").json()["paths"]
    missing = client.get(BASE + "/entities/spell/not-a-spell")
    assert missing.status_code == 404 and missing.json()["license"]
    missing_fr = client.get(BASE + "/entities/spell/not-a-spell?lang=fr")
    assert missing_fr.json()["attribution"].startswith("Cette œuvre")


def test_atomic_rebuild_failure_preserves_database(service_db, tmp_path):
    with pytest.raises(ValueError):
        build_database(tmp_path / "missing", service_db)
    repo = Repository(service_db)
    assert repo.get_entity(EDITION, "monster", "wolf")["data"]["name"]["fr"] == "Loup"
    repo.close()


def test_new_system_and_type_need_only_data_and_schema(tmp_path):
    system = tmp_path / "data" / "space"
    system.mkdir(parents=True)
    (system / "system.json").write_text(json.dumps({"id": "space", "name": {"en": "Space", "fr": "Espace"}}))
    for version, power in (("1", 7), ("2", 11)):
        edition = "space-" + version
        folder = system / version
        (folder / "entity_types").mkdir(parents=True)
        (folder / "entities").mkdir()
        (folder / "edition.json").write_text(json.dumps({
            "id": edition, "system_id": "space", "version": version,
            "title": {"en": "Space " + version, "fr": "Espace " + version},
            "license": "CC-BY-4.0", "languages": ["en", "fr"],
            "sources": {lang: {"attribution": "Synthetic " + lang} for lang in ("en", "fr")},
            "modification_notice": {"en": "Fixture", "fr": "Fixture"},
        }))
        (folder / "sections.json").write_text("[]")
        (folder / "entity_types" / "ship.schema.json").write_text(json.dumps({
            "type": "object", "x-label": {"en": "Ship", "fr": "Vaisseau"},
            "x-filters": [{"name": "power_min", "field": "drive.power", "type": "integer", "op": "gte"}],
        }))
        (folder / "entities" / "ship.json").write_text(json.dumps([{
            "edition_id": edition, "id": "ship/star", "type": "ship", "section_id": None,
            "name": {"en": "Star", "fr": "Étoile"}, "data": {"drive": {"power": power}},
            "localized": {"en": {}, "fr": {}}, "text_md": {"en": "Travel", "fr": "Voyage"},
            "page": {"en": 1, "fr": 1}, "refs": [],
        }]))
    db = tmp_path / "rules.sqlite"
    counts = build_database(tmp_path / "data", db)
    assert counts["editions"] == 2 and counts["entities"] == 2
    repository = Repository(db)
    try:
        assert repository.get_entity("space-1", "ship", "etoile", "fr")["data"]["data"]["drive"]["power"] == 7
        assert repository.query_entities("space-1", "ship", filters={"power_min": 10})["total"] == 0
        assert repository.query_entities("space-2", "ship", filters={"power_min": 10})["total"] == 1
        assert repository.search("etoile", "en")["total"] == 2
    finally:
        repository.close()
