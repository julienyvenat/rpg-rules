"""SRD counter domains and trusted evidence boundaries, independent of combat."""

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.game_state import (
    active_resources, exhaustion_effects, heal_hit_die, resource_recovery, validate_rest,
)
from rpg_rules.core.mechanics import EDITION, canonical, load_snapshot
from rpg_rules.ingest.mechanics import generate, write_snapshot
from .test_core_api import client, repo, service_db

ROOT = DEFAULT_DATA/'dnd5e/srd-5.2.1'


@pytest.fixture(scope='module')
def catalog():
    return generate(ROOT, '1.3.1')


def evidence(kind='long', **updates):
    value = {'started_at': 57600, 'ended_at': 86400, 'initial_hp': 1,
             'sleep_seconds': 21600, 'light_activity_seconds': 7200,
             'interruptions': [], 'resumed': False,
             'previous_long_rest_end': 0, 'already_completed': False}
    if kind == 'short':
        value.update(ended_at=61200, sleep_seconds=0, light_activity_seconds=3600)
    return value | updates


def test_publication_preserves_all_archives(catalog, tmp_path):
    import shutil
    target = tmp_path/'srd'
    shutil.copytree(ROOT,target)
    before = {version:(target/'character_mechanics_versions'/f'{version}.json').read_bytes()
              for version in ('1.0.0','1.1.0','1.2.0','1.3.0')}
    write_snapshot(target,'1.3.1')
    for version, raw in before.items():
        assert (target/'character_mechanics_versions'/f'{version}.json').read_bytes() == raw
        assert canonical(generate(ROOT,version)) == canonical(load_snapshot(
            target/'character_mechanics_versions'/f'{version}.json',EDITION).payload)
    assert load_snapshot(target/'character_mechanics.json',EDITION).sha256 == catalog['sha256']


def test_srd_domains_and_explicit_scope(catalog):
    game = catalog['mechanics']['rules']['game_state']
    assert game['rests']['long']['source']['pages'] == [18,185]
    assert game['rests']['long']['recovery']['hit_dice'] == 'all'
    assert game['rests']['short']['recovery']['spell_slots'] == 'none'
    assert game['rests']['short']['recovery']['pact_slots'] == 'all'
    assert not catalog['capabilities']['complete_resource_coverage']
    assert not game['scope']['combat_effect_execution']
    assert game['scope']['unknown_resources'] == 'reject'
    assert 'sorcerous_restoration' in game['scope']['unsupported_operations']
    assert 'subclass_resource_effects' in game['scope']['unsupported_sources']
    for resource in game['resources'].values():
        assert resource['source']['lang'] == 'en'
        assert resource['source']['pages']
        assert resource['class_ref'] in catalog['mechanics']['entities']
        assert resource['effect_execution'] is False


def test_active_resources_multiclass_are_separate_and_passive_columns_absent(catalog):
    result = active_resources(catalog,{'class/cleric':2,'class/paladin':3}, {})
    assert result == {'class/cleric/channel_divinity':2,
                      'class/paladin/channel_divinity':2,'class/paladin/lay_on_hands':15}
    bard = active_resources(catalog,{'class/bard':5},{'charisma':8})
    assert bard == {'class/bard/bardic_inspiration':1}
    fighter = active_resources(catalog,{'class/fighter':17},{})
    assert fighter == {'class/fighter/second_wind':4,'class/fighter/action_surge':2}
    assert active_resources(catalog,{'class/rogue':1},{}) == {}
    assert active_resources(catalog,{'class/warlock':13},{}) == {
        'class/warlock/mystic_arcanum_6':1,'class/warlock/mystic_arcanum_7':1}
    for classes,abilities in [({'class/bard':1},{}), ({'class/fighter':True},{}),
                               ({'class/fighter':21},{}),({'class/unknown':1},{}),
                               ({'class/fighter':20,'class/rogue':1},{})]:
        with pytest.raises(ValueError): active_resources(catalog,classes,abilities)


def test_recharge_rounding_and_unavailable_resources(catalog):
    assert resource_recovery(catalog,'class/barbarian/rage',5,'short',1,3) == 2
    assert resource_recovery(catalog,'class/barbarian/rage',5,'short',3,3) == 3
    assert resource_recovery(catalog,'class/barbarian/rage',5,'long',0,3) == 3
    assert resource_recovery(catalog,'class/bard/bardic_inspiration',4,'short',0,3) == 0
    assert resource_recovery(catalog,'class/bard/bardic_inspiration',5,'short',0,3) == 3
    assert resource_recovery(catalog,'class/sorcerer/sorcery_points',5,'short',0,5) == 0
    with pytest.raises(ValueError): resource_recovery(catalog,'class/fighter/weapon_mastery',5,'long',0,3)
    with pytest.raises(ValueError): resource_recovery(catalog,'class/druid/wild_shape',1,'long',0,2)
    with pytest.raises(ValueError): resource_recovery(catalog,'class/fighter/second_wind',5,'long',4,3)


def test_rest_preconditions_completion_cooldown_interruptions(catalog):
    assert validate_rest(catalog,'long',evidence())
    assert validate_rest(catalog,'short',evidence('short'))
    assert validate_rest(catalog,'long',evidence(ended_at=90000,
        interruptions=['damage'],resumed=True))
    for update in [dict(initial_hp=0),dict(already_completed=True),dict(sleep_seconds=21599),
                   dict(light_activity_seconds=7201),dict(previous_long_rest_end=1),
                   dict(ended_at=86399),dict(interruptions=['initiative']),
                   dict(interruptions=['damage'],resumed=True),
                   dict(interruptions=['invented']),dict(started_at=float('nan')),
                   dict(resumed=1)]:
        with pytest.raises(ValueError): validate_rest(catalog,'long',evidence(**update))
    for update in [dict(interruptions=['damage']),dict(light_activity_seconds=3599,ended_at=61199),
                   dict(initial_hp=0),dict(already_completed=True)]:
        with pytest.raises(ValueError): validate_rest(catalog,'short',evidence('short',**update))
    incomplete = evidence(); del incomplete['already_completed']
    with pytest.raises(ValueError): validate_rest(catalog,'long',incomplete)


def test_hit_die_minimum_cap_and_exhaustion_death(catalog):
    assert heal_hit_die(catalog,6,1,1,1,20) == 2
    assert heal_hit_die(catalog,12,12,20,19,20) == 20
    assert heal_hit_die(catalog,10,7,9,4,20) == 10
    for roll in (0,13,True):
        with pytest.raises(ValueError): heal_hit_die(catalog,12,roll,10,1,20)
    with pytest.raises(ValueError): heal_hit_die(catalog,20,1,10,1,20)
    assert exhaustion_effects(catalog,0) == {'condition_ref':None,'dead':False,
                                         'd20_penalty':0,'speed_penalty_feet':0}
    assert exhaustion_effects(catalog,5)['d20_penalty'] == 10
    assert exhaustion_effects(catalog,5)['speed_penalty_feet'] == 25
    assert exhaustion_effects(catalog,6)['dead'] is True
    for level in (-1,7,True):
        with pytest.raises(ValueError): exhaustion_effects(catalog,level)
    legacy = generate(ROOT,'1.2.0')
    with pytest.raises(ValueError): exhaustion_effects(legacy,1)


def test_reviewed_rest_and_exhaustion_parameters_match_pinned_pdf():
    import hashlib
    from pathlib import Path
    import pymupdf
    from rpg_rules.ingest.sources import SOURCES
    path = Path(__file__).resolve().parents[1]/'sources'/SOURCES['en']['filename']
    if not path.exists():
        pytest.skip('Pinned SRD PDF unavailable')
    assert hashlib.sha256(path.read_bytes()).hexdigest() == SOURCES['en']['sha256']
    with pymupdf.open(path) as document:
        long = ' '.join(document[184].get_text().replace('-\n','').split())
        short = ' '.join(document[186].get_text().replace('-\n','').split())
        exhausted = ' '.join(document[180].get_text().replace('-\n','').split())
    assert 'all spent Hit Point Dice' in long
    assert '16 hours before starting another one' in long
    assert '1 additional hour per interruption' in long.replace('\n',' ')
    assert 'minimum of 1' in short
    assert 'Exhaustion level is 6' in exhausted
    assert '2 times your Exhaustion level' in exhausted


def test_versioned_rest_and_mcp_transport(client):
    import asyncio
    from tests.test_core_api import BASE

    async def check():
        for version in ('1.2.0','1.3.0','1.3.1'):
            for lang in ('en','fr'):
                payload = client.get(BASE+'/character-mechanics', params={'version':version,'lang':lang}).json()
                assert payload['data']['version'] == version
                assert ('game_state' in payload['data']['mechanics']['rules']) == (version in ('1.3.0','1.3.1'))
                result = await client.app.state.mcp.call_tool('get_character_mechanics',{
                    'edition':EDITION,'version':version,'lang':lang})
                assert result.structured_content == payload
    asyncio.run(check())


def test_favored_enemy_provenance_patch_preserves_published_130(catalog):
    from copy import deepcopy
    import pymupdf
    from pathlib import Path
    old = generate(ROOT, '1.3.0')
    assert old['sha256'] == '547d03933cd0611915b3084dbab1609a856fe6bc756fb55af4d35ad37b560e58'
    patched = deepcopy(old['mechanics'])
    resource = patched['rules']['game_state']['resources']['class/ranger/favored_enemy']
    assert resource['source']['pages'] == [57]
    resource['source']['pages'] = [58]
    assert patched == catalog['mechanics']
    path = Path(__file__).resolve().parents[1]/'sources/SRD_CC_v5.2.1.pdf'
    if not path.exists():
        pytest.skip('Pinned SRD PDF unavailable')
    with pymupdf.open(path) as document:
        text = ' '.join(document[57].get_text().replace('-\n','').split())
    assert 'Level 1: Favored Enemy' in text
    assert 'You can cast it twice without expending a spell slot' in text
    assert 'you regain all expended uses of this ability when you finish a Long Rest' in text
