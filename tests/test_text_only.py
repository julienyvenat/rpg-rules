"""Édition « texte seul » : univers sur un système absent de la plateforme (CDC « Créer un univers par chat », lot 8)."""
from .test_core_api import client, service_db  # noqa: F401

TEXT_ONLY = "text-only"


def test_text_only_edition_is_listed_and_flagged(client):
    editions = {row["id"]: row for row in client.get("/api/v1/editions", params={"lang": "fr"}).json()["data"]}
    assert editions[TEXT_ONLY]["text_only"] is True and editions[TEXT_ONLY]["system_id"] == TEXT_ONLY
    assert editions["dnd5e-srd-5.2.1"]["text_only"] is False
    assert editions[TEXT_ONLY]["title"].startswith("Texte seul")
    systems = {row["id"] for row in client.get("/api/v1/systems").json()["data"]}
    assert {"dnd5e", TEXT_ONLY} <= systems
    # Plusieurs licences (CC-BY de la 5e, ORC de Starfinder 2e) : la liste des éditions les donne toutes ; chaque édition
    # garde la sienne.
    assert client.get("/api/v1/editions").json()["license"] == ["CC-BY-4.0", "ORC"]
    assert client.get("/api/v1/editions/" + TEXT_ONLY).json()["license"] == "CC-BY-4.0"
    assert client.get("/api/v1/editions/" + TEXT_ONLY).json()["data"]["text_only"] is True


def test_every_resolution_on_text_only_is_a_gm_referral(client):
    for action in ({"kind": "saving_throw", "ability": "dex", "dc": 12, "rollers": ["pc-1"]},
                   {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 5}], "target": "pc-2", "label": "Tir de blaster"}):
        body = {"context": {"phase": "combat", "round": 1, "creatures": [{"id": "pc-1"}, {"id": "pc-2"}]}, "action": action}
        response = client.post(f"/api/v1/editions/{TEXT_ONLY}/resolve", params={"lang": "fr"}, json=body)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["outcome"] == "gm_referral" and data["catalog"] is None
        assert data["referral"] == {"reason": "rules_absent", "kind": action["kind"], "rules": []}
        assert data["edition"] == TEXT_ONLY and data["system"] == TEXT_ONLY and data["request_digest"]
    # Requête invalide : toujours refusée, comme pour une édition avec règles.
    assert client.post(f"/api/v1/editions/{TEXT_ONLY}/resolve", json={"action": {}}).status_code == 422


def test_text_only_has_no_mechanics(client):
    assert client.get(f"/api/v1/editions/{TEXT_ONLY}/character-mechanics").status_code == 404
    assert client.get(f"/api/v1/editions/{TEXT_ONLY}/resolution").status_code == 404
