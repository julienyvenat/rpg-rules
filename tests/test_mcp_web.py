import asyncio
import json
import sys

from rpg_rules.api.app import create_app
from rpg_rules.mcp.server import create_mcp
from rpg_rules.web.render import render_markdown
from .test_core_api import BASE, EDITION, client, repo, service_db


def test_api_mcp_same_data(client):
    async def check():
        server = client.app.state.mcp
        tools = await server.list_tools()
        assert {t.name for t in tools} == {"list_editions", "search_rules", "get_section", "get_entity", "query_entities", "list_entity_types", "get_character_mechanics",
                                            "get_resolution_catalog", "resolve_action", "get_monster_rules", "get_check_rules", "list_conditions",
                                            "get_progression_rules", "compute_encounter_xp", "get_level_up_options", "check_level_up",
                                            # Tables aléatoires de base (CDC Tables aléatoires, lot 0).
                                            "list_random_tables", "get_random_table",
                                            # Modules de système (CDC Systèmes de règles multiples, lot 1).
                                            "get_rules_module",
                                            # Chaîne de traduction (lot 7) : lecture publique, écritures réservées.
                                            "get_rule_translation_status", "get_rule_for_translation", "list_rule_translations",
                                            "check_rule_recipe", "request_rule_translations", "propose_rule_translation",
                                            "review_rule_translation"}
        for typ, slug in (("spell", "fireball"), ("monster", "wolf"), ("magic_item", "amulet-of-health"), ("class", "monk")):
            for lang in ("en", "fr"):
                result = await server.call_tool("get_entity", {"type": typ, "slug_or_name": slug, "edition": EDITION, "lang": lang})
                assert not result.is_error
                assert result.structured_content == client.get(BASE + f"/entities/{typ}/{slug}", params={"lang": lang}).json()
        result = await server.call_tool("query_entities", {"type": "spell", "filters": {"level": 3, "class": "wizard"}, "edition": EDITION})
        assert result.structured_content == client.get(BASE + "/entities", params={"type": "spell", "level": 3, "class": "wizard"}).json()
        for name, arguments, url in (
            ("list_editions", {}, "/api/v1/editions"),
            ("list_entity_types", {"edition": EDITION}, BASE + "/entity-types"),
            ("get_section", {"edition": EDITION, "section_id": "spells/casting-spells"}, BASE + "/sections/spells/casting-spells"),
            ("search_rules", {"query": "fireball", "edition": EDITION}, "/api/v1/search?q=fireball&edition=" + EDITION),
        ):
            result = await server.call_tool(name, arguments)
            assert result.structured_content == client.get(url).json()
        for uri in (f"rules://{EDITION}/sections/spells/casting-spells", f"rules://{EDITION}/spell/fireball"):
            resources = await server.read_resource(uri)
            assert resources
        bad = await server.call_tool("get_entity", {"type": "spell", "slug_or_name": "missing"})
        assert bad.is_error and bad.structured_content["error"]["code"] == "not_found"
        assert bad.structured_content["license"]
    asyncio.run(check())


def test_mcp_http_handshake_and_tool(client):
    headers = {"Accept": "application/json, text/event-stream", "Host": "localhost"}
    response = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}})
    assert response.status_code == 200, response.text
    assert response.json()["result"]["capabilities"]["tools"] is not None
    response = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_entity", "arguments": {"type": "spell", "slug_or_name": "boule de feu", "lang": "fr"}}})
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["structuredContent"]["data"]["id"] == "spell/fireball"


def test_web_pages_and_cross_links(client):
    for path in ("/", "/search?q=fireball", "/" + EDITION, f"/{EDITION}/s/spells/casting-spells", f"/{EDITION}/spell", f"/{EDITION}/spell/fireball", f"/{EDITION}/monster/wolf", f"/{EDITION}/magic_item/amulet-of-health"):
        response = client.get(path, params={"lang": "fr"})
        assert response.status_code == 200, (path, response.text)
        assert 'lang="fr"' in response.text and "Cette œuvre" in response.text and "CC-BY-4.0" in response.text
        assert '/static/htmx.min.js' in response.text
    spell = client.get(f"/{EDITION}/spell/fireball?lang=fr").text
    assert "Boule de feu" in spell and 'data-field="level">3' in spell
    assert f"/{EDITION}/spell/fireball?lang=en" in spell
    wizard = client.get(f"/{EDITION}/class/wizard?lang=fr").text
    assert f"/{EDITION}/spell/" in wizard


def test_web_htmx_and_cookie_language(client):
    response = client.get(f"/{EDITION}/spell?lang=fr&level=3", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "<!doctype" not in response.text and 'data-entity-id="spell/fireball"' in response.text
    response = client.get(f"/{EDITION}/spell/fireball")
    assert 'lang="fr"' in response.text
    assert client.get("/static/htmx.min.js").status_code == 200
    assert client.get("/static/rules.css").status_code == 200


def test_markdown_is_escaped_and_links_are_safe():
    rendered = str(render_markdown('<script>alert(1)</script>\n\n[bad](javascript:alert(1)) **Fireball**',
                                  [{"id": "spell/fireball", "name": "Fireball"}], EDITION, "en"))
    assert "<script>" not in rendered and 'href="javascript:' not in rendered
    assert f'/{EDITION}/spell/fireball?lang=en' in rendered


def test_stdio_protocol(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def check():
        params = StdioServerParameters(command=sys.executable, args=["-m", "rpg_rules.cli", "mcp", "--db", str(tmp_path / "stdio.sqlite")])
        with (tmp_path / "stdio-events.log").open("w") as errlog:
            async with stdio_client(params, errlog=errlog) as (reader, writer):
                await check_session(reader, writer)

    async def check_session(reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert len(tools.tools) == 19
                result = await session.call_tool("get_entity", {"type": "monster", "slug_or_name": "LOUP", "lang": "fr"})
                assert result.structured_content["data"]["id"] == "monster/wolf"
                assert result.structured_content["license"] == "CC-BY-4.0"
                assert not (await session.call_tool("get_entity", {"type":"spell", "slug_or_name":"fireball"})).is_error
                assert (await session.call_tool("get_entity", {"type":"spell", "slug_or_name":"SECRET_SENTINEL"})).is_error
                resource = await session.read_resource(f"rules://{EDITION}/sections/spells/casting-spells")
                assert json.loads(resource.contents[0].text)["data"]["id"] == "spells/casting-spells"
    async def bounded():
        await asyncio.wait_for(check(), timeout=30)
    asyncio.run(bounded())
    from uuid import UUID
    logs = (tmp_path / "stdio-events.log").read_text()
    assert "SECRET_SENTINEL" not in logs
    events = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
    invocations = [event for event in events if event["event"] == "mcp_tool"]
    ids = [str(UUID(event["request_id"])) for event in invocations]
    assert len(ids) >= 3 and len(ids) == len(set(ids))
