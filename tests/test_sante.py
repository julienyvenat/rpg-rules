"""Page santé, lot 1 : /healthz enrichi, métriques sous jeton, journaux relevables (SA-5, SA-8 à SA-11, SA-16)."""
import json
import logging
import re
import time
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from rpg_rules.api.app import create_app
from rpg_rules.core.observability import LOGGER
from .test_core_api import BASE, service_db

TOKEN = "jeton-sante-de-test"
SENTINEL = "SENTINEL-SANTE-0123456789"


@pytest.fixture
def make_client(service_db, monkeypatch):
    clients = []

    def make(token=TOKEN, version="3f2c9ab"):
        for name, value in (("RPG_SANTE_TOKEN", token), ("RPG_VERSION", version)):
            if value is None:
                monkeypatch.delenv(name, raising=False)
            else:
                monkeypatch.setenv(name, value)
        client = TestClient(create_app(db_path=service_db, rebuild=False))
        # Les lignes « HTTP Request » du client de test lui-même brouilleraient les pages relevées.
        for name in ("httpx", "httpx2"):
            logging.getLogger(name).setLevel(logging.WARNING)
        clients.append(client.__enter__())
        return client
    yield make
    for client in clients:
        client.__exit__(None, None, None)


class BrokenEngine:
    def connect(self):
        raise RuntimeError("database is locked: " + SENTINEL)

    def dispose(self):
        pass


def journal(client, after=0, **params):
    response = client.get("/healthz/journaux", params={"after": after, **params}, headers={"X-Sante-Token": TOKEN})
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    # Corps assemblé par raccord de chaînes : il doit rester un JSON valide, `seq` dans chaque ligne.
    body = json.loads(response.text)
    assert set(body) == {"instance", "next", "lost", "lines"}
    assert all(isinstance(line["seq"], int) for line in body["lines"])
    return body


def latest(client):
    """Relève tout l'anneau, comme le collecteur, pour partir de la dernière ligne."""
    page = journal(client, limit=5000)
    while page["lines"]:
        page = journal(client, after=page["next"], limit=5000)
    return page


def test_health_body_shape_and_version(make_client):
    body = make_client().get("/healthz").json()
    assert set(body) == {"status", "service", "version", "started_at", "dependencies"}
    assert body["status"] == "ok" and body["service"] == "rpg-rules" and body["version"] == "3f2c9ab"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", body["started_at"])
    database = body["dependencies"]["database"]
    assert set(body["dependencies"]) == {"database"} and database["status"] == "ok"
    assert isinstance(database["latency_ms"], int) and database["latency_ms"] >= 0


@pytest.mark.parametrize("version", [None, ""])
def test_health_version_is_null_without_env(make_client, version):
    assert make_client(version=version).get("/healthz").json()["version"] is None


def test_database_down_is_degraded_without_error_text_and_cached(make_client, monkeypatch):
    client = make_client()
    repo = client.app.state.repository
    assert client.get("/healthz").json()["status"] == "ok"
    real, offset = time.monotonic, [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: real() + offset[0])
    engine = repo.engine
    repo.engine = BrokenEngine()
    try:
        assert client.get("/healthz").json()["status"] == "ok"  # gardé 10 s : la base n'est pas retouchée
        offset[0] = 11
        response = client.get("/healthz")
    finally:
        repo.engine = engine
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded" and body["dependencies"]["database"]["status"] == "down"
    assert set(body["dependencies"]["database"]) == {"status", "latency_ms"}
    assert SENTINEL not in response.text and "locked" not in response.text


@pytest.mark.parametrize("server, sent", [(TOKEN, None), (TOKEN, "mauvais"), ("", ""), (None, "x")])
def test_no_metrics_without_the_right_token(make_client, server, sent):
    headers = {} if sent is None else {"X-Sante-Token": sent}
    client = make_client(token=server)
    assert "metrics" not in client.get("/healthz", headers=headers).json()
    response = client.get("/healthz/journaux", headers=headers)
    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"
    assert "journaux" not in response.text


def test_metrics_with_token_hold_no_key_amount_name_or_text(make_client):
    body = make_client().get("/healthz", headers={"X-Sante-Token": TOKEN}).json()
    assert body["metrics"] == {}
    assert not re.search(r"cost|eur|price|key|name|text", json.dumps(body["metrics"]))


def test_journal_lines_request_after_and_healthz_exclusion(make_client):
    client = make_client()
    start = latest(client)
    UUID(start["instance"])
    request_id = "6b1f2a0e-3c4d-4e5f-8a9b-0c1d2e3f4a5b"
    client.get("/healthz")
    client.get(BASE, headers={"X-Request-ID": request_id})
    page = journal(client, after=start["next"])
    assert page["instance"] == start["instance"] and page["lost"] == 0
    lines = page["lines"]
    assert [line["seq"] for line in lines] == sorted(line["seq"] for line in lines) and lines[0]["seq"] > start["next"]
    assert page["next"] == lines[-1]["seq"]
    http = [line for line in lines if line["event"] == "http_request"]
    assert [line["route"] for line in http] == ["/api/v1/editions/{edition}"]
    assert http[0]["request_id"] == request_id and http[0]["status"] == 200
    assert not [line for line in lines if str(line.get("route", "")).startswith("/healthz")]
    empty = journal(client, after=page["next"])
    assert empty["lines"] == [] and empty["next"] == page["next"]
    limited = journal(client, after=start["next"], limit=1)
    assert len(limited["lines"]) == 1 and limited["next"] == lines[0]["seq"]


def test_journal_lost_and_invalid_parameters(make_client):
    client = make_client()
    for limit in ("0", "5001", "abc"):
        response = client.get("/healthz/journaux", params={"limit": limit}, headers={"X-Sante-Token": TOKEN})
        assert response.status_code == 422 and response.json()["error"]["code"] == "validation_error"
    for _ in range(5001):
        LOGGER.info("HTTP request completed", extra={"event": "http_request", "route": "/x", "status": 200})
    page = journal(client, after=0, limit=1)
    assert page["lost"] == page["lines"][0]["seq"] - 1 > 0


def test_journal_lines_are_filtered_and_stdout_unchanged(make_client, capsys):
    client = make_client()
    start = latest(client)
    client.get(BASE, headers={"Authorization": "Bearer " + SENTINEL, "X-Request-ID": SENTINEL})
    LOGGER.info("HTTP request completed", extra={"event": "http_request", "route": "Bearer " + SENTINEL})
    logging.getLogger("uvicorn.error").warning("raw " + SENTINEL)
    page = journal(client, after=start["next"])
    assert len([line for line in page["lines"] if line["event"] == "http_request"]) == 2
    assert [line for line in page["lines"] if line["event"] == "library_event" and line["level"] == "WARNING"]
    assert SENTINEL not in json.dumps(page)
    written = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    assert written and all("seq" not in line for line in written)
    assert SENTINEL not in json.dumps(written)
