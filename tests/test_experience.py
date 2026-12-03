"""Barème d'XP et seuils de niveau publiés par le moteur (CDC XP et montée de niveau, lot 0 : XP-2, XP-8)."""
import asyncio
import json
import re

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.experience import ADVANCEMENT, XP_BY_CR, digest, encounter_xp, level_for_xp
from .test_core_api import BASE, EDITION, client, repo, service_db


def section_table(section_id, title):
    sections = json.loads((DEFAULT_DATA / 'dnd5e' / 'srd-5.2.1' / 'sections.json').read_text())
    text = next(s for s in sections if s['id'] == section_id)['body_md']['en']
    table = text.split(f'**{title}**', 1)[1].split('\n\n')[1]
    return [[cell.strip() for cell in line.strip('|').split('|')] for line in table.splitlines()[2:]]


def number(text):
    return int(text.replace(',', ''))


def test_tables_match_the_srd_text():
    rows = section_table('character-creation/level-advancement', 'Character Advancement')
    assert [(int(level), number(xp), int(bonus)) for level, xp, bonus in rows] == ADVANCEMENT
    cells = section_table('monsters/parts-of-a-stat-block', 'Experience Points by Challenge Rating')
    pairs = dict(pair for row in cells for pair in ((row[0], row[1]), (row[2], row[3])))
    assert pairs.pop('0') == '0 or 10' and XP_BY_CR['0'] == 10
    assert {cr: number(xp) for cr, xp in pairs.items()} == {cr: xp for cr, xp in XP_BY_CR.items() if cr != '0'}


def test_level_for_xp_uses_thresholds():
    assert level_for_xp(0) == {'xp': 0, 'level': 1, 'next_level': 2, 'next_level_xp': 300}
    assert level_for_xp(899)['level'] == 2 and level_for_xp(900)['level'] == 3
    assert level_for_xp(400_000) == {'xp': 400_000, 'level': 20, 'next_level': None, 'next_level_xp': None}
    for bad in (-1, True, 1.5, '300'):
        with pytest.raises(ValueError):
            level_for_xp(bad)


def test_encounter_xp_reads_stat_blocks_and_shares_rounding_down(repo):
    result = encounter_xp(repo, EDITION, {'creatures': [{'monster': 'monster/goblin-warrior', 'count': 3}, {'cr': '1'}],
                                          'recipients': 4}, 'fr')['data']
    assert result['lines'][0] == {'monster': 'monster/goblin-warrior', 'name': 'Combattant gobelin', 'cr': '1/4',
                                  'count': 3, 'xp_each': 50, 'xp': 150}
    assert result['lines'][1] == {'monster': None, 'name': None, 'cr': '1', 'count': 1, 'xp_each': 200, 'xp': 200}
    assert (result['total'], result['recipients'], result['share']) == (350, 4, 87)
    # Le profil fait foi : l'archimage vaut 8 000 PX malgré la table (8 400 au FP 12).
    archmage = encounter_xp(repo, EDITION, {'creatures': [{'monster': 'archmage'}]})['data']
    assert archmage['total'] == 8000 and archmage['share'] == 8000 and archmage['recipients'] == 1
    lair = encounter_xp(repo, EDITION, {'creatures': [{'monster': 'aboleth', 'in_lair': True}, {'monster': 'aboleth'}]})['data']
    assert [line['xp'] for line in lair['lines']] == [7200, 5900]
    quest = encounter_xp(repo, EDITION, {'bonus_xp': 500, 'recipients': 3})['data']
    assert (quest['lines'], quest['bonus_xp'], quest['total'], quest['share']) == ([], 500, 500, 166)
    mixed = encounter_xp(repo, EDITION, {'creatures': [{'cr': '1/2'}], 'bonus_xp': 50})['data']
    assert mixed['total'] == 150
    for bad in ({'creatures': []}, {'bonus_xp': 0}, {'bonus_xp': -5}, {'bonus_xp': 1.5}, {'creatures': [{'cr': '31'}]}, {'creatures': [{'cr': '1', 'monster': 'wolf'}]},
                {'creatures': [{'cr': '1', 'count': 0}]}, {'creatures': [{'cr': '1'}], 'recipients': 0},
                {'creatures': [{'cr': '1'}], 'extra': 1}):
        with pytest.raises(ValueError):
            encounter_xp(repo, EDITION, bad)


def test_rest_and_mcp_publish_the_same_progression(client):
    rules = client.get(BASE + '/progression-rules', params={'lang': 'fr'})
    assert rules.status_code == 200, rules.text
    body = rules.json()
    assert body['data']['levels'][4] == {'level': 5, 'xp': 6500, 'proficiency_bonus': 3}
    assert body['data']['xp_by_cr']['1/4'] == 50 and body['data']['sha256'] == digest()
    assert body['data']['source']['advancement'] == 'character-creation/level-advancement'
    assert body['license'] and body['attribution'] and body['lang'] == 'fr'
    assert client.get('/api/v1/editions/unknown/progression-rules').status_code == 404
    level = client.get(BASE + '/progression/level', params={'xp': 2700}).json()
    assert level['data'] == {'xp': 2700, 'level': 4, 'next_level': 5, 'next_level_xp': 6500}
    assert client.get(BASE + '/progression/level', params={'xp': -5}).status_code == 422
    payload = {'creatures': [{'monster': 'goblin-warrior', 'count': 3}], 'recipients': 2}
    encounter = client.post(BASE + '/encounter-xp', json=payload)
    assert encounter.status_code == 200 and encounter.json()['data']['share'] == 75
    assert client.post(BASE + '/encounter-xp', json={'creatures': [{'monster': 'nope'}]}).status_code == 404

    async def mcp():
        server = client.app.state.mcp
        result = await server.call_tool('get_progression_rules', {'edition': EDITION, 'lang': 'fr'})
        assert not result.is_error and result.structured_content == body
        result = await server.call_tool('compute_encounter_xp', {'edition': EDITION, **payload})
        assert not result.is_error and result.structured_content == encounter.json()
    asyncio.run(mcp())
