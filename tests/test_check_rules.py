"""Table compétence → caractéristique publiée et calcul du total d'un d20 (FP-8)."""
import asyncio

import pytest

from rpg_rules.core.checks import SKILL_ABILITIES, d20_test, digest
from .test_core_api import BASE, EDITION, client, repo, service_db

# Empreinte épinglée par rpg-characters (core/checks.py, CHECK_RULES_SHA256).
CHARACTERS_PIN = '2bca84a216f2bbab9963699987da6bd9ed2d15c17e00c59d7a548952c72acb31'


def test_check_rules_rest_mcp_and_pin(client):
    response = client.get(BASE + '/check-rules', params={'lang': 'fr'})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['data']['sha256'] == digest() == CHARACTERS_PIN
    assert body['data']['skills']['stealth'] == 'dexterity' and body['data']['labels']['stealth'] == 'Discrétion'
    assert len(body['data']['skills']) == 18 and set(body['data']['skills'].values()) <= {
        'strength', 'dexterity', 'intelligence', 'wisdom', 'charisma'}
    assert body['license'] and body['attribution']
    assert client.get('/api/v1/editions/unknown/check-rules').status_code == 404
    assert client.get(BASE + '/check-rules', params={'lang': 'de'}).status_code == 422

    async def mcp():
        result = await client.app.state.mcp.call_tool('get_check_rules', {'edition': EDITION, 'lang': 'fr'})
        assert not result.is_error and result.structured_content == body
    asyncio.run(mcp())


def test_d20_total_adds_modifier_for_both_dice_modes():
    assert d20_test(12, 5) == {'natural': 12, 'modifier': 5, 'total': 17, 'crit': None}
    assert d20_test(20, -1)['crit'] == 'crit' and d20_test(1, 3) == {'natural': 1, 'modifier': 3, 'total': 4, 'crit': 'fumble'}
    for natural, modifier in ((0, 1), (21, 0), (True, 0), (10, 101), (10, '2')):
        with pytest.raises(ValueError):
            d20_test(natural, modifier)
    assert digest({**SKILL_ABILITIES, 'stealth': 'wisdom'}) != CHARACTERS_PIN
