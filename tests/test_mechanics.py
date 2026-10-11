import asyncio
from copy import deepcopy
import hashlib

import pytest
from rpg_rules.core.mechanics import canonical,content_hash,load_snapshot,require_capability,validate_catalog
from rpg_rules.ingest.mechanics import generate,write_snapshot
from rpg_rules.core.database import DEFAULT_DATA
from .test_core_api import EDITION,BASE,repo,client,service_db


@pytest.fixture(scope='module')
def catalog():
    return generate(DEFAULT_DATA/'dnd5e/srd-5.2.1')


def test_snapshot_determinism_and_pinned_source(catalog):
    stored=load_snapshot(DEFAULT_DATA/'dnd5e/srd-5.2.1/character_mechanics.json',EDITION)
    assert canonical(stored.payload)==canonical(catalog)
    assert catalog['version']=='1.1.0'
    legacy=load_snapshot(DEFAULT_DATA/'dnd5e/srd-5.2.1/character_mechanics_versions/1.0.0.json',EDITION)
    assert legacy.sha256=='9675b3eeb41f657c199a0bd12895b9371a57658d1d44d4cab669a0e455892335'
    assert catalog['source_hashes']['en']=='8974902d109d6e63672d7c490bde9ccf052410503d9cfa768237154fbc5e3d87'
    altered=deepcopy(catalog)
    altered['mechanics']['rules']['hp']['minimum_per_level']=0
    with pytest.raises(ValueError):validate_catalog(altered,EDITION)
    with pytest.raises(ValueError):validate_catalog(catalog,'another-edition')
    with pytest.raises(ValueError):require_capability(catalog,'multiclass')
    with pytest.raises(ValueError):require_capability(catalog,'undefined')
    require_capability(catalog,'armor_class')


def test_progressions_and_representative_srd_values(catalog):
    entities=catalog['mechanics']['entities']
    classes=[e['data'] for e in entities.values() if e['type']=='class']
    assert len(classes)==12
    for cls in classes:
        assert [row['level'] for row in cls['progression']]==list(range(1,21))
        assert [row['proficiency_bonus'] for row in cls['progression']]==[2]*4+[3]*4+[4]*4+[5]*4+[6]*4
    assert entities['class/wizard']['data']['progression'][4]['spell_slots'][:3]==[4,3,2]
    assert entities['class/monk']['data']['progression'][4]['columns']['focus_points']==5
    assert entities['class/warlock']['data']['progression'][4]['columns']['slot_level']==3
    assert entities['equipment/chain-mail']['data']['ac']=={'base':16,'bonus':None,'add_dex':False,'dex_max':None}
    assert entities['equipment/scale-mail']['data']['ac']['dex_max']==2
    rules=catalog['mechanics']['rules']
    assert rules['ability_modifiers']['9']==-1
    assert rules['spellcasting']['class_ability']['ranger']=='wisdom'
    assert rules['spellcasting']['class_ability']['paladin']=='charisma'
    assert rules['class_effects']['class/barbarian']['maximum']==25
    assert rules['species_effects']['species/dwarf']['hp_per_level']==1
    assert rules['species_effects']['species/goliath']['carry_multiplier']==2
    assert rules['armor']['monk']['shield'] is False and rules['armor']['barbarian']['shield'] is True
    assert rules['class_effects']['class/bard']['initiative_half_proficiency'] is False


def test_rest_mcp_bilingual_parity_and_no_implicit_edition(client):
    async def check():
        for lang in ('en','fr'):
            response=client.get(BASE+'/character-mechanics',params={'lang':lang})
            assert response.status_code==200
            payload=response.json()
            result=await client.app.state.mcp.call_tool('get_character_mechanics',{'edition':EDITION,'lang':lang})
            assert result.structured_content==payload
            assert payload['lang']==lang and payload['license']=='CC-BY-4.0' and payload['attribution']
        en=client.get(BASE+'/character-mechanics').json()['data']
        fr=client.get(BASE+'/character-mechanics?lang=fr').json()['data']
        assert en['mechanics']==fr['mechanics'] and en['sha256']==fr['sha256']
        assert en['labels']['spell/fireball']=='Fireball' and fr['labels']['spell/fireball']=='Boule de feu'
        assert client.get(BASE+'/character-mechanics?lang=de').status_code==422
        assert client.get('/api/v1/editions/unknown/character-mechanics').status_code==404
        error=await client.app.state.mcp.call_tool('get_character_mechanics',{'edition':'unknown'})
        assert error.is_error and error.structured_content['error']['code']=='not_found'
    asyncio.run(check())
