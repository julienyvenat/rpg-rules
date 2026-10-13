"""Reverse-proxy MCP origins are explicit; unrelated origins remain rejected."""
from fastapi.testclient import TestClient

from rpg_rules.api.app import create_app
from .test_core_api import service_db


def test_configured_https_origin_and_host_are_allowed(service_db, monkeypatch):
    monkeypatch.setenv('RULES_ALLOWED_HOSTS', 'rules.jdr.yvenat.eu')
    monkeypatch.setenv('RULES_ALLOWED_ORIGINS', 'https://rules.jdr.yvenat.eu')
    body = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {
        'protocolVersion': '2025-11-25', 'capabilities': {},
        'clientInfo': {'name': 'proxy-test', 'version': '1'},
    }}
    headers = {'Accept': 'application/json, text/event-stream',
               'Origin': 'https://rules.jdr.yvenat.eu'}
    with TestClient(create_app(db_path=service_db, rebuild=False),
                    base_url='https://rules.jdr.yvenat.eu') as client:
        response = client.post('/mcp', json=body, headers=headers)
        assert response.status_code == 200
        assert 'tools' in response.json()['result']['capabilities']
        response = client.post('/mcp', json=body, headers=headers | {'Origin': 'https://unrelated.example'})
        assert response.status_code == 403
        response = client.post('/mcp', json=body, headers=headers | {'Host': 'unrelated.example'})
        assert response.status_code == 421


def test_unconfigured_public_origin_is_rejected(service_db, monkeypatch):
    monkeypatch.setenv('RULES_ALLOWED_HOSTS', 'rules.jdr.yvenat.eu')
    monkeypatch.delenv('RULES_ALLOWED_ORIGINS', raising=False)
    with TestClient(create_app(db_path=service_db, rebuild=False),
                    base_url='https://rules.jdr.yvenat.eu') as client:
        response = client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'},
                               headers={'Accept': 'application/json, text/event-stream',
                                        'Origin': 'https://rules.jdr.yvenat.eu'})
        assert response.status_code == 403
