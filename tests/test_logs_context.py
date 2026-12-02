"""Page santé, lot 0 : contexte d'action dans chaque ligne, filtre de secrets, X-Request-ID propagé (SA-7)."""
import asyncio
import io
import json
import logging

import httpx
import httpx2
import pytest

from rpg_rules.core.observability import CONTEXT, NO_REQUEST_ID, JsonFormatter, begin, bind, propagate_request_id, redact
from .test_core_api import service_db
from .test_translations import BASE, LIGHTER_POISON, app_client, auth, hub, keys

RID = "5f0c3a52-6a43-4c4e-9a43-3c1e1f6b2d10"
SENTINELS = {
    "jwt": "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJTRU5USU5FTCJ9.c2lnbmF0dXJlU0VOVElORUw",
    "anthropic": "sk-ant-api03-SENTINELKEY0123456789",
    "openrouter": "sk-or-v1-SENTINELKEY0123456789",
    "google": "AIzaSENTINELKEY0123456789abcdef",
    "password": "SENTINEL-PASSWORD-42",
    "signature": "SENTINELSIGNATURE42",
    "pem": "MIIEvSENTINELPEMBODY",
}


def line(**fields):
    record = logging.LogRecord("rpg.rules", logging.INFO, "x", 1, "x", (), None)
    record.__dict__.update(event="http_request", **fields)
    return JsonFormatter().format(record)


def test_redact_masks_known_secret_shapes_and_keeps_ordinary_fields():
    text = (f"Bearer {SENTINELS['jwt']} key={SENTINELS['anthropic']} {SENTINELS['openrouter']} {SENTINELS['google']} "
            f"password={SENTINELS['password']} https://bob:{SENTINELS['password']}@hub/x?a=1&sig={SENTINELS['signature']} "
            f"-----BEGIN PRIVATE KEY-----\n{SENTINELS['pem']}\n-----END PRIVATE KEY----- "
            f'{{"token": "{SENTINELS["password"]}"}}')
    masked = redact(text)
    assert not [name for name, value in SENTINELS.items() if value in masked], masked
    assert "password=[redacted]" in masked and "&sig=[redacted]" in masked and "://[redacted]@hub" in masked
    ordinary = '{"route": "/api/v1/editions/{edition}/translations", "tokens_in": 12, "secret_rotated": true}'
    assert redact(ordinary) == ordinary


def test_every_line_carries_action_context_and_is_filtered():
    token = begin(RID)
    try:
        bind(user_id="user/julien", session_id="session/abc", ignored="x")
        own = json.loads(line(route="/x", status=200))
        library = logging.LogRecord("httpx", logging.WARNING, "x", 1, "raw", (), None)
        lib = json.loads(JsonFormatter().format(library))
        leaked = json.loads(line(route="Bearer " + SENTINELS["jwt"]))
    finally:
        CONTEXT.reset(token)
    assert own["request_id"] == lib["request_id"] == RID
    assert own["user_id"] == "user/julien" and own["session_id"] == "session/abc" and "ignored" not in own
    assert lib["event"] == "library_event" and "raw" not in json.dumps(lib)
    assert SENTINELS["jwt"] not in json.dumps(leaked)
    assert "request_id" not in json.loads(line(status=200))


@pytest.mark.parametrize("httpx", [httpx, httpx2], ids=["httpx", "httpx2"])
def test_outgoing_httpx_calls_carry_the_action_request_id(httpx):
    propagate_request_id()
    propagate_request_id()  # idempotent
    seen = []
    transport = httpx.MockTransport(lambda request: seen.append(request.headers.get("x-request-id")) or httpx.Response(204))

    async def async_call():
        async with httpx.AsyncClient(transport=transport) as client:
            await client.get("http://codex.invalid/x")

    token = begin(RID)
    try:
        httpx.Client(transport=transport).get("http://hub.invalid/x")
        asyncio.run(async_call())
        httpx.Client(transport=transport).get("http://hub.invalid/x", headers={"X-Request-ID": "explicit"})
        httpx.Client(transport=transport).get("https://provider.invalid/x", extensions={NO_REQUEST_ID: True})
    finally:
        CONTEXT.reset(token)
    httpx.Client(transport=transport).get("http://hub.invalid/x")
    assert seen == [RID, RID, "explicit", None, None]


def test_authenticated_request_logs_user_and_no_sentinel(app_client, keys):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logging.getLogger().addHandler(handler)
    try:
        response = app_client.post(BASE + "/translations?token=" + SENTINELS["password"],
            headers={**auth(keys("service/gm-agents")), "X-Request-ID": RID},
            json={"target": "condition/poisoned", "recipe": LIGHTER_POISON, "agent": "translator", "model": "fake",
                  "rationale": "password=" + SENTINELS["password"] + " " + SENTINELS["anthropic"]})
        assert response.status_code == 201, response.text
    finally:
        logging.getLogger().removeHandler(handler)
    logs = stream.getvalue()
    assert not [name for name, value in SENTINELS.items() if value in logs]
    events = [json.loads(row) for row in logs.splitlines() if row.startswith("{")]
    request = next(e for e in events if e["event"] == "http_request" and e["request_id"] == RID)
    assert request["user_id"] == "service/gm-agents"
