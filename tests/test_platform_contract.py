import asyncio
import json
import logging
import io
from uuid import UUID

from fastapi import HTTPException

from rpg_rules.core.observability import JsonFormatter
from .test_core_api import BASE, EDITION, client, service_db


def test_language_pagination_health_and_dynamic_openapi(client):
    health = client.get("/healthz").json()
    assert health["status"] == "ok" and health["service"] == "rpg-rules" and health["dependencies"]["database"]["status"] == "ok"
    result = client.get(BASE+"/entities/spell/fireball").json()
    assert result["lang"] == "en" and result["data"]["name"] == "Fireball"
    page = client.get(BASE+"/entities?type=spell&limit=1").json()
    assert page["lang"] == "en" and len(page["items"]) == 1 and "data" not in page
    assert client.get(BASE+"/entities?type=spell&offset=99999").json()["items"] == []
    parameters = client.get("/api/openapi.json").json()["paths"]["/api/v1/editions/{edition}/entities"]["get"]["parameters"]
    filters = {p["name"]:p for p in parameters}
    assert filters["level"]["schema"]["type"] == "integer"
    assert filters["level"]["x-rpg-variants"]
    assert len(parameters) == len(filters)
    assert client.get(BASE+"/entities?lang=de").status_code == 422


def test_error_envelopes_correlation_and_no_secret(client):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    sentinel = "SUPER_SECRET_SENTINEL"
    request_id = "45fe9b69-7497-436c-90ea-a735c9609cb1"
    @client.app.get("/api/v1/test/crash")
    def crash():
        raise RuntimeError(sentinel)
    @client.app.get("/api/v1/test/limited")
    def limited():
        raise HTTPException(429, detail=sentinel, headers={"Retry-After":"10"})
    for path, status, code in (
        (BASE+"/entities/spell/missing", 404, "not_found"),
        (BASE+"/entities?limit="+sentinel, 422, "validation_error"),
        ("/api/v1/test/crash", 500, "internal_error"),
        ("/api/v1/test/limited", 429, "rate_limited"),
    ):
        response = client.get(path, headers={"X-Request-ID":request_id, "Authorization":"Bearer "+sentinel})
        assert response.status_code == status
        body = response.json()
        assert body["error"]["code"] == code and body["error"]["details"] == []
        assert body["request_id"] == request_id == response.headers["X-Request-ID"]
        assert body["license"] and sentinel not in response.text
        if status == 429:
            assert response.headers["Retry-After"] == "10"
    UUID(client.get("/healthz", headers={"X-Request-ID":sentinel}).headers["X-Request-ID"])
    logging.getLogger().removeHandler(handler)
    logs = stream.getvalue()
    assert sentinel not in logs
    events = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
    requests = [event for event in events if event["event"] == "http_request"]
    assert requests and all(event["timestamp"].endswith("Z") for event in requests)
    assert any(event["status"] == 500 and event["request_id"] == request_id for event in requests)


def test_library_logs_redact_raw_messages_and_tracebacks():
    record = logging.LogRecord("httpx", logging.ERROR, "secret-path", 1, "TOKEN_SECRET", (), None)
    record.event = "library_event"
    output = JsonFormatter().format(record)
    assert "TOKEN_SECRET" not in output and "secret-path" not in output
    assert json.loads(output)["service"] == "rpg-rules"


def test_mcp_default_language_pagination_and_errors(client):
    async def check():
        server = client.app.state.mcp
        result = await server.call_tool("get_entity", {"type":"spell", "slug_or_name":"fireball", "edition":EDITION})
        assert not result.is_error and result.structured_content["lang"] == "en"
        page = await server.call_tool("search_rules", {"query":"fireball", "limit":1, "offset":0})
        assert len(page.structured_content["items"]) == 1
        error = await server.call_tool("get_entity", {"type":"spell", "slug_or_name":"missing"})
        assert error.is_error and error.structured_content["error"]["code"] == "not_found"
        assert error.structured_content["license"]
        bad_lang = await server.call_tool("list_editions", {"lang":"de"})
        assert bad_lang.is_error and bad_lang.structured_content["error"]["code"] == "validation_error"
    asyncio.run(check())


def test_http_mcp_log_uses_http_correlation(client):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    request_id = "cc985746-4cf9-409e-92b1-daf6c10420b4"
    try:
        response = client.post("/mcp", headers={"Accept":"application/json, text/event-stream", "Host":"localhost", "X-Request-ID":request_id},
            json={"jsonrpc":"2.0","id":1,"method":"tools/call", "params":{"name":"get_entity", "arguments":{"type":"spell","slug_or_name":"fireball"}}})
        assert response.status_code == 200
    finally:
        logging.getLogger().removeHandler(handler)
    events = [json.loads(line) for line in stream.getvalue().splitlines() if line.startswith("{")]
    assert any(event["event"] == "mcp_tool" and event["request_id"] == request_id for event in events)
