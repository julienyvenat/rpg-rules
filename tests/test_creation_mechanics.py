"""Allowed and forbidden creation choices against the real SRD snapshot."""
import asyncio
from copy import deepcopy

import pytest

from rpg_rules.core.choices import (
    validate_selection, validate_abilities, validate_spell_choices,
    validate_feat_instances, validate_class_choices, validate_origin_choices,
    resolve_starting_equipment, purchase_equipment,
)
from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.mechanics import load_snapshot, canonical
from rpg_rules.ingest.mechanics import generate, write_snapshot
from .test_core_api import BASE, EDITION, client, service_db


@pytest.fixture(scope='module')
def rules():
    return generate(DEFAULT_DATA/'dnd5e/srd-5.2.1')['mechanics']['rules']


@pytest.fixture
def creation(rules):
    return rules['creation']


def test_catalogue_coverage_and_choices_are_bounded(creation):
    assert len(creation['classes'])==12 and len(creation['backgrounds'])==4 and len(creation['species'])==9
    assert len(creation['classes']['class/bard']['skills']['options'])==18
    assert set(creation['classes']['class/fighter']['choices']['fighting_style']['options'])=={
        'feat/archery','feat/defense','feat/great-weapon-fighting','feat/two-weapon-fighting'}
    for entry in creation['classes'].values():
        for option in entry['equipment'].values():
            assert type(option['currency_cp']) is int and option['currency_cp']>=0
        assert entry['skills']['options'] and entry['skills']['count']>0


@pytest.mark.parametrize('chosen',[['draconic','elvish'],['common_sign_language','orc']])
def test_standard_languages_allowed(creation,chosen):
    assert validate_selection(creation['languages']['choose'],chosen)==chosen


@pytest.mark.parametrize('chosen',[['common','elvish'],['infernal','elvish'],['druidic','orc'],['orc','orc'],['orc'],['orc','elvish','giant'],[True,'orc']])
def test_standard_languages_forbidden(creation,chosen):
    with pytest.raises(ValueError): validate_selection(creation['languages']['choose'],chosen)


def test_rogue_can_choose_rare_but_not_granted_language(creation):
    rule=creation['classes']['class/rogue']['choices']['language']
    validate_selection(rule,['infernal'],context={'granted':['common','thieves_cant','orc','elvish']})
    for value in ['common','thieves_cant','orc']:
        with pytest.raises(ValueError): validate_selection(rule,[value],context={'granted':['common','thieves_cant','orc','elvish']})
    with pytest.raises(ValueError): validate_selection(rule,['infernal'])


def test_ability_methods_and_origin_increases(rules):
    bg=rules['creation']['backgrounds']['background/sage']
    scores=dict(zip(rules['abilities'],[8,12,13,15,14,10]))
    assert validate_abilities(rules,'standard_array',scores,{'intelligence':2,'wisdom':1},bg)['intelligence']==17
    assert validate_abilities(rules,'point_buy',dict.fromkeys(rules['abilities'],8),{'intelligence':1,'wisdom':1,'constitution':1},bg)['wisdom']==9
    dice=[[6,6,6,1],[5,5,5,2],[4,4,4,1],[3,3,3,1],[2,2,2,1],[1,1,1,1]]
    scores=dict(zip(rules['abilities'],[18,15,12,9,6,3]))
    assert validate_abilities(rules,'rolled',scores,{'constitution':2,'intelligence':1},bg,server_rolls=dice)['constitution']==14
    with pytest.raises(ValueError):validate_abilities(rules,'rolled',scores,{'constitution':2,'intelligence':1},bg)
    bad=deepcopy(dice);bad[0][0]=True
    with pytest.raises(ValueError):validate_abilities(rules,'rolled',scores,{'constitution':2,'intelligence':1},bg,server_rolls=bad)


@pytest.mark.parametrize('method,values,increases',[
 ('standard_array',[15,15,13,12,10,8],{'intelligence':2,'wisdom':1}),
 ('point_buy',[15]*6,{'intelligence':2,'wisdom':1}),
 ('point_buy',[16,8,8,8,8,8],{'intelligence':2,'wisdom':1}),
 ('standard_array',[15,14,13,12,10,8],{'strength':2,'wisdom':1}),
 ('standard_array',[15,14,13,12,10,8],{'intelligence':3}),
 ('standard_array',[15,14,13,12,10,8],{'intelligence':True,'wisdom':2}),
])
def test_invalid_abilities_rejected(rules,method,values,increases):
    with pytest.raises(ValueError):
        validate_abilities(rules,method,dict(zip(rules['abilities'],values)),increases,rules['creation']['backgrounds']['background/sage'])


def spell_selection(creation,cls):
    groups=creation['classes'][cls]['spells']
    result={key:rule['options'][:rule['count']] for key,rule in groups.items() if key!='always_prepared'}
    if 'spellbook' in result:result['prepared']=result['spellbook'][:groups['prepared']['count']]
    return result


def test_all_class_spell_selections_and_always_prepared(creation):
    for cls in creation['classes']:
        choices={'divine_order':'protector'} if cls=='class/cleric' else {'primal_order':'warden'} if cls=='class/druid' else {}
        validate_spell_choices(creation,cls,spell_selection(creation,cls),class_choices=choices)
    ranger=validate_spell_choices(creation,'class/ranger',spell_selection(creation,'class/ranger'))
    assert ranger['always_prepared']==['spell/hunters-mark'] and len(ranger['prepared'])==2
    druid=creation['classes']['class/druid']['spells']
    assert druid['always_prepared']==['spell/speak-with-animals']
    assert creation['classes']['class/wizard']['spells']['spellbook']['count']==6


def test_wrong_class_level_duplicates_and_spellbook_rejected(creation):
    wizard=spell_selection(creation,'class/wizard')
    for spell in ['spell/cure-wounds','spell/fireball',wizard['prepared'][1]]:
        invalid=deepcopy(wizard);invalid['prepared'][0]=spell
        with pytest.raises(ValueError):validate_spell_choices(creation,'class/wizard',invalid)
    not_in_book=next(ref for ref in creation['classes']['class/wizard']['spells']['prepared']['options'] if ref not in wizard['spellbook'])
    invalid=deepcopy(wizard);invalid['prepared'][0]=not_in_book
    with pytest.raises(ValueError):validate_spell_choices(creation,'class/wizard',invalid)
    with pytest.raises(ValueError):validate_spell_choices(creation,'class/wizard',{'prepared':wizard['prepared']})


def test_order_additional_cantrip_is_separate_from_origin(creation):
    selected=spell_selection(creation,'class/cleric')
    with pytest.raises(ValueError):validate_spell_choices(creation,'class/cleric',selected,class_choices={'divine_order':'thaumaturge'})
    selected['cantrips']=creation['classes']['class/cleric']['spells']['cantrips']['options'][:4]
    validate_spell_choices(creation,'class/cleric',selected,class_choices={'divine_order':'thaumaturge'})


def initiate(creation,spell_list):
    groups=creation['feats']['feat/magic-initiate']['spells_by_list'][spell_list]
    return {'ref':'feat/magic-initiate','choices':{'spell_list':[spell_list],'spellcasting_ability':['wisdom']},
            'spells':{key:rule['options'][:rule['count']] for key,rule in groups.items()}}


def test_origin_feats_repeatability_and_fixed_background_list(creation):
    wizard=initiate(creation,'wizard');cleric=initiate(creation,'cleric')
    validate_feat_instances(creation,[wizard,cleric])
    with pytest.raises(ValueError):validate_feat_instances(creation,[wizard,wizard])
    alert={'ref':'feat/alert','choices':{},'spells':{}}
    with pytest.raises(ValueError):validate_feat_instances(creation,[alert,alert])
    with pytest.raises(ValueError):validate_feat_instances(creation,[{'ref':'feat/ability-score-improvement','choices':{},'spells':{}}])
    human={'skill':['perception'],'origin_feat':['feat/magic-initiate']}
    validate_origin_choices(creation,'species/human','background/sage',human,{},[wizard,cleric])
    with pytest.raises(ValueError):validate_origin_choices(creation,'species/human','background/acolyte',human,{},[wizard,initiate(creation,'druid')])
    bad=initiate(creation,'wizard');bad['spells']['prepared']=['spell/cure-wounds']
    with pytest.raises(ValueError):validate_feat_instances(creation,[bad])


def test_species_lineages_and_origin_grants(creation):
    for ref,choices in [('species/elf',{'lineage':['drow'],'spellcasting_ability':['intelligence'],'keen_senses':['perception']}),
                        ('species/tiefling',{'legacy':['infernal'],'spellcasting_ability':['charisma']}),
                        ('species/gnome',{'lineage':['forest'],'spellcasting_ability':['wisdom']})]:
        origin=validate_origin_choices(creation,ref,'background/sage',choices,{},[initiate(creation,'wizard')])
        assert origin['granted_spells']
        bad=deepcopy(choices);bad['unknown']=['extra']
        with pytest.raises(ValueError):validate_origin_choices(creation,ref,'background/sage',bad,{},[initiate(creation,'wizard')])
    for key in ['lineage','spellcasting_ability','keen_senses']:
        chosen={'lineage':['drow'],'spellcasting_ability':['intelligence'],'keen_senses':['perception']}
        chosen[key]=['invalid']
        with pytest.raises(ValueError):validate_origin_choices(creation,'species/elf','background/sage',chosen,{},[initiate(creation,'wizard')])


def test_weapon_mastery_expertise_and_invocation_prerequisites(creation):
    barb=creation['classes']['class/barbarian']['choices']['weapon_mastery']
    validate_selection(barb,['equipment/greataxe','equipment/handaxe'])
    with pytest.raises(ValueError):validate_selection(barb,['equipment/greataxe','equipment/longbow'])
    rogue=creation['classes']['class/rogue']['choices']['expertise']
    validate_selection(rogue,['stealth','perception'],context={'skill_proficiencies':['stealth','perception']})
    with pytest.raises(ValueError):validate_selection(rogue,['stealth','arcana'],context={'skill_proficiencies':['stealth','perception']})
    validate_class_choices(creation,'class/warlock',{'invocation':['eldritch_mind']})
    with pytest.raises(ValueError):validate_class_choices(creation,'class/warlock',{'invocation':['agonizing_blast']})
    rule=creation['classes']['class/warlock']['choices']['tome_rituals']
    with pytest.raises(ValueError):validate_selection(rule,rule['options'][:2],context={'invocation':'eldritch_mind','prepared':[]})
    with pytest.raises(ValueError):validate_selection(rule,[rule['options'][0],'spell/magic-missile'],context={'invocation':'pact_of_the_tome','prepared':[]})
    with pytest.raises(ValueError):validate_selection(rule,rule['options'][:2],context={'invocation':'pact_of_the_tome','prepared':rule['options'][:1]})


def test_equipment_alternatives_quantities_currency_and_bindings(creation):
    equipment=resolve_starting_equipment(creation,'class/fighter','background/criminal',{'class':'A','background':'A'})
    assert equipment['currency_cp']==2000
    assert {'ref':'equipment/javelin','quantity':8} in equipment['items']
    money=resolve_starting_equipment(creation,'class/fighter','background/criminal',{'class':'C','background':'B'})
    assert money['currency_cp']==20500 and money['items']==[]
    monk=resolve_starting_equipment(creation,'class/monk','background/soldier',{'class':'A','background':'A'},
                                     class_choices={'tools':['lute']},background_choices={'tool':['dice']})
    assert {'ref':'equipment/musical-instrument#lute','quantity':1} in monk['items']
    assert {'ref':'equipment/gaming-set#dice','quantity':1} in monk['items']
    assert {'ref':'equipment/spear','quantity':2} in monk['items']
    assert monk['currency_cp']==2500
    for alternatives in [{'class':'C','background':'A'},{'class':'A+B','background':'A'},{'class':'A'}]:
        with pytest.raises(ValueError):resolve_starting_equipment(creation,'class/monk','background/criminal',alternatives)
    with pytest.raises(ValueError):resolve_starting_equipment(creation,'class/monk','background/soldier',{'class':'A','background':'A'},class_choices={'tools':['equipment/thieves-tools']},background_choices={'tool':['dice']})


def test_equipment_purchases_integer_prices_and_retail_units(creation):
    equipment=resolve_starting_equipment(creation,'class/fighter','background/criminal',{'class':'C','background':'B'})
    bought=purchase_equipment(creation,equipment,[{'ref':'equipment/chain-mail','units':1},{'ref':'equipment/arrows','units':2},{'ref':'equipment/musical-instrument#lute','units':1}])
    assert bought['currency_cp']==9300 and {'ref':'equipment/arrows','quantity':40} in bought['items']
    assert equipment['currency_cp']==20500
    for ref,units in [('equipment/plate-armor',1),('equipment/arcane-focus',1),('magic_item/bag-of-holding',1),('equipment/dagger',True),('equipment/dagger',-1)]:
        with pytest.raises(ValueError):purchase_equipment(creation,equipment,[{'ref':ref,'units':units}])


def test_legacy_version_remains_available_and_rest_mcp_agree(client):
    async def check():
        for version in ('1.0.0','1.1.0','1.2.0'):
            for lang in ('en','fr'):
                rest=client.get(BASE+'/character-mechanics',params={'version':version,'lang':lang})
                assert rest.status_code==200
                mcp=await client.app.state.mcp.call_tool('get_character_mechanics',{'edition':EDITION,'version':version,'lang':lang})
                assert mcp.structured_content==rest.json()
                data=rest.json()['data']
                assert data['version']==version
                assert ('creation' in data['mechanics']['rules'])==(version!='1.0.0')
        latest=client.get(BASE+'/character-mechanics').json()['data']
        assert latest['version']=='1.3.1'
        assert client.get(BASE+'/character-mechanics?version=9.0.0').status_code==404
        assert client.get(BASE+'/character-mechanics?version=../1.0.0').status_code==422
    asyncio.run(check())


def test_choice_specific_grants_and_language_roll_table(creation):
    assert creation['classes']['class/cleric']['choice_grants']['divine_order']['protector']['armor_training']==['heavy']
    assert creation['classes']['class/druid']['choice_grants']['primal_order']['warden']['armor_training']==['medium']
    assert creation['species']['species/dragonborn']['damage_by_ancestry']['silver']=='cold'
    assert creation['species']['species/tiefling']['resistance_by_legacy']['chthonic']=='necrotic'
    assert creation['languages']['roll']['results']['4']=='dwarvish'
    assert creation['languages']['roll']['results']['11']=='halfling'


def test_published_snapshot_cannot_change_at_same_version(tmp_path):
    import json
    import shutil
    source=DEFAULT_DATA/'dnd5e/srd-5.2.1'
    target=tmp_path/'srd'
    shutil.copytree(source,target)
    path=target/'character_mechanics_versions/1.1.0.json'
    snapshot=json.loads(path.read_bytes())
    snapshot['mechanics']['rules']['creation']['languages']['choose']['count']=3
    path.write_bytes(canonical(snapshot))
    with pytest.raises(ValueError,match='Published mechanics version changed'):
        write_snapshot(target)
    old=load_snapshot(source/'character_mechanics_versions/1.0.0.json',EDITION)
    assert old.sha256=='9675b3eeb41f657c199a0bd12895b9371a57658d1d44d4cab669a0e455892335'


def test_always_prepared_spells_do_not_consume_class_choices(creation):
    for cls,spell in [('class/ranger','spell/hunters-mark'),('class/druid','spell/speak-with-animals')]:
        selected=spell_selection(creation,cls)
        selected['prepared'][0]=spell
        with pytest.raises(ValueError):
            validate_spell_choices(creation,cls,selected,class_choices={'primal_order':'warden'})
