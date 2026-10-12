"""Printed SRD23–26 and class Becoming paragraphs, no invented choice approval."""
from pathlib import Path

import pytest

from rpg_rules.ingest.mechanics import generate
from rpg_rules.ingest.progression import generate_progression, MULTICLASS_SLOTS
from rpg_rules.core.progression import progression_summary


@pytest.fixture(scope='module')
def registry():
    catalog = generate(Path('data/dnd5e/srd-5.2.1'))
    return generate_progression(catalog['mechanics']['entities'])


def abilities(**changes):
    return dict.fromkeys(('strength','dexterity','constitution','intelligence','wisdom','charisma'),13) | changes


def test_all_class_levels_and_subclass_features(registry):
    assert len(registry['classes'])==len(registry['subclasses'])==12
    for ref,cls in registry['classes'].items():
        assert set(cls['levels'])==set(map(str,range(1,21)))
        for level in range(1,21):
            result=progression_summary(registry,[ref]*level,abilities(),
                    subclasses={ref:cls['subclasses'][0]} if level>=3 else {})
            assert result['total_level']==level
            assert result['proficiency_bonus']==2+(level-1)//4
            die=cls['hit_die']
            assert result['hit_points']==die+1+(level-1)*(die//2+2)
            assert result['validation']['progression_choices_validated'] is False


def test_multiclass_printed_examples_and_odd_half_casters(registry):
    result=progression_summary(registry,['class/ranger']*4+['class/sorcerer']*3,
            abilities(),subclasses={'class/ranger':'subclass/hunter','class/sorcerer':'subclass/draconic-sorcery'})
    assert result['spell_slots']==[4,3,2,0,0,0,0,0,0]
    assert result['classes']['class/ranger']['spell_slots']==[3,0,0,0,0]
    odd=progression_summary(registry,['class/paladin','class/ranger','class/wizard'],abilities())
    assert odd['spell_slots']==[4,2,0,0,0,0,0,0,0]
    pact=progression_summary(registry,['class/paladin','class/warlock'],abilities())
    assert pact['spell_slots']==[2,0,0,0,0,0,0,0,0] # Only one Spellcasting class
    assert pact['pact_magic']=={'count':1,'level':1}
    no_caster=progression_summary(registry,['class/fighter','class/warlock'],abilities())
    assert no_caster['spell_slots']==[0]*9 and no_caster['pact_magic']=={'count':1,'level':1}
    assert MULTICLASS_SLOTS[-1]==[4,3,3,3,3,2,2,1,1]


def test_prerequisites_and_reduced_grants(registry):
    progression_summary(registry,['class/wizard','class/fighter'],abilities(strength=8))
    for classes,changes in ((['class/wizard','class/fighter'],{'strength':12,'dexterity':12}),
                            (['class/fighter','class/wizard'],{'intelligence':12}),
                            (['class/fighter','class/paladin'],{'charisma':12}),
                            (['class/fighter','class/monk'],{'wisdom':12})):
        with pytest.raises(ValueError): progression_summary(registry,classes,abilities(**changes))
    result=progression_summary(registry,['class/wizard','class/fighter'],abilities())
    grants=result['multiclass_grants']['class/fighter']
    assert grants['armor_training']==['light','medium','shield']
    assert grants['weapon_proficiencies']==['martial']
    assert 'heavy' not in grants['armor_training']
    assert registry['multiclass']['equipment_granted'] is False
    assert registry['multiclass']['saving_throws_granted'] is False


def test_hp_pb_dice_extra_attack_and_asi_occurrences(registry):
    result=progression_summary(registry,['class/wizard','class/fighter'],abilities(constitution=8))
    assert result['hit_points']==5+5
    assert result['hit_dice']=={'6':1,'10':1}
    result=progression_summary(registry,['class/fighter']*11+['class/barbarian']*5,abilities(),
            subclasses={'class/fighter':'subclass/champion','class/barbarian':'subclass/path-of-the-berserker'})
    assert result['extra_attack_count']==3
    assert result['classes']['class/fighter']['features'].count('ability-score-improvement')==3
    assert result['proficiency_bonus']==5
    for invalid in ([],['class/fighter']*21,['class/not-real']):
        with pytest.raises(ValueError):progression_summary(registry,invalid,abilities())
    with pytest.raises(ValueError):progression_summary(registry,['class/fighter'],abilities(strength=True))
    with pytest.raises(ValueError):progression_summary(registry,['class/fighter']*3,abilities())


def test_choice_domains_keep_class_level_spell_access_and_real_feat_prerequisites(registry):
    from rpg_rules.ingest.progression_choices import generate_progression_choices
    catalog=generate(Path('data/dnd5e/srd-5.2.1'))
    domains=generate_progression_choices(catalog['mechanics']['entities'],registry)
    assert domains['scope']['complete_progression_choice_validation'] is False
    assert domains['classes']['class/fighter']['feat_grants_by_class_level'].keys()=={'4','6','8','12','14','16','19'}
    assert domains['classes']['class/rogue']['feat_grants_by_class_level'].keys()=={'4','8','10','12','16','19'}
    assert domains['classes']['class/ranger']['spells_by_class_level']['4']['maximum_spell_level']==1
    assert domains['classes']['class/sorcerer']['spells_by_class_level']['3']['maximum_spell_level']==2
    assert domains['classes']['class/bard']['additional_choices_by_class_level'].keys()=={'2','9'}
    assert domains['classes']['class/ranger']['additional_choices_by_class_level']['2']['expertise']['count']==1
    assert domains['feats']['feat/grappler']['prerequisite_abilities']['operator']=='any'
    assert domains['feats']['feat/boon-of-spell-recall']['requires_features']==['spellcasting']
    assert domains['feats']['feat/boon-of-spell-recall']['ability_increases']['abilities']==['intelligence','wisdom','charisma']
    assert domains['feats']['feat/magic-initiate']['spell_replacement']['count']==1
    assert domains['classes']['class/wizard']['spells_by_class_level']['2']['spellbook_grants']==2


def test_advanced_choice_domains_source_edges(registry):
    from rpg_rules.ingest.progression_choices import generate_progression_choices
    catalog=generate(Path('data/dnd5e/srd-5.2.1'))
    domains=generate_progression_choices(catalog['mechanics']['entities'],registry)
    wizard=domains['classes']['class/wizard']['additional_choices_by_class_level']
    assert 'spell/magic-missile' in wizard['18']['spell_mastery_1']['options']
    assert 'spell/shield' not in wizard['18']['spell_mastery_1']['options'] # Reaction
    assert wizard['20']['signature_spells']['count']==2
    assert domains['classes']['class/paladin']['additional_choices_by_class_level']['2']['fighting_style']['options'][-1]
    assert domains['classes']['class/sorcerer']['metamagic']['counts_by_class_level']['17']==6
    assert domains['subclasses']['subclass/hunter']['choices_by_class_level'].keys()=={'3','7'}
    assert domains['subclasses']['subclass/draconic-sorcery']['always_prepared_by_class_level']['9']==[
        'spell/legend-lore','spell/summon-dragon']
    assert domains['subclasses']['subclass/circle-of-the-land']['always_prepared_by_land']['arid']['3']==[
        'spell/blur','spell/burning-hands','spell/fire-bolt']
    inv=domains['classes']['class/warlock']['invocations']
    assert len(inv['options'])==28
    assert inv['options']['devouring_blade']['requires_invocations']==['thirsting_blade']
    assert inv['options']['lessons_of_the_first_ones']['repeat_distinct_by']=='origin_feat'
    assert 'spell/guidance' not in inv['options']['agonizing_blast']['choices']['cantrip']['options']
    assert 'spell/true-strike' in inv['options']['agonizing_blast']['choices']['cantrip']['options']
    assert 'spell/poison-spray' in inv['options']['repelling_blast']['choices']['cantrip']['options']
    assert 'spell/true-strike' not in inv['options']['eldritch_spear']['choices']['cantrip']['options']
    assert inv['arcanum']['grants_by_class_level'].keys()=={'11','13','15','17'}


@pytest.fixture
def domains(registry):
    from rpg_rules.ingest.progression_choices import generate_progression_choices
    catalog=generate(Path('data/dnd5e/srd-5.2.1'))
    return generate_progression_choices(catalog['mechanics']['entities'],registry)


def feat(ref, increases=None):
    return {'ref':ref,'increases':increases or {},'choices':{},'spells':{}}


def test_adversarial_feat_budget_prerequisites_and_repetition(domains):
    from rpg_rules.core.progression_choices import validate_feat_grant
    def check(instance, **changes):
        ctx={'total_level':4,'abilities':abilities(),'features':[],'previous':[]}|changes
        return validate_feat_grant(domains,instance,**ctx)
    check(feat('feat/ability-score-improvement',{'strength':2}))
    check(feat('feat/grappler',{'dexterity':1}),abilities=abilities(strength=8))
    for instance,changes in ((feat('feat/grappler',{'strength':1}),{'abilities':abilities(strength=12,dexterity=12)}),
            (feat('feat/ability-score-improvement',{'strength':3}),{}),
            (feat('feat/ability-score-improvement',{'strength':2}),{'abilities':abilities(strength=19)}),
            (feat('feat/ability-score-improvement',{'strength':True}),{}),
            (feat('feat/boon-of-spell-recall',{'intelligence':1}),{'total_level':19,'features':['pact-magic']}),
            (feat('feat/grappler',{'strength':1}),{'previous':[feat('feat/grappler',{'strength':1})]})):
        with pytest.raises(ValueError):check(instance,**changes)
    check(feat('feat/boon-of-spell-recall',{'intelligence':1}),total_level=19,features=['spellcasting'])


def test_adversarial_invocation_count_dependencies_and_known_cantrips(domains):
    from rpg_rules.core.progression_choices import validate_invocations
    registry=domains['classes']['class/warlock']['invocations']
    def check(instances,level=2):
        return validate_invocations(registry,instances,class_level=level,
                 known_warlock_cantrips=['spell/eldritch-blast'],prepared=['spell/hex'])
    armor={'ref':'armor_of_shadows','choices':{}}
    mind={'ref':'eldritch_mind','choices':{}}
    agonizing={'ref':'agonizing_blast','choices':{'cantrip':['spell/eldritch-blast']}}
    check([armor,mind,agonizing])
    for instances in ([armor,mind], [armor,armor,mind],
            [armor,mind,{'ref':'thirsting_blade','choices':{}}],
            [armor,mind,{'ref':'agonizing_blast','choices':{'cantrip':['spell/fire-bolt']}}],
            [armor,agonizing,agonizing]):
        with pytest.raises(ValueError):check(instances)
    with pytest.raises(ValueError):check([armor,mind,agonizing],level=True)


def test_dynamic_domain_context_is_required(domains):
    from rpg_rules.core.progression_choices import validate_domain
    rule=domains['classes']['class/bard']['additional_choices_by_class_level']['2']['expertise']
    with pytest.raises(ValueError):validate_domain(rule,['arcana','history'],context={'skill_proficiencies':['arcana','history']})
    with pytest.raises(ValueError):validate_domain(rule,['arcana','history'],context={
        'skill_proficiencies':['arcana','history'],'expertise':['arcana']})
    assert validate_domain(rule,['arcana','history'],context={
        'skill_proficiencies':['arcana','history'],'expertise':[]})==['arcana','history']


def test_spell_transition_limits_are_per_class_not_global_slots(domains):
    from rpg_rules.core.progression_choices import validate_spell_transition
    entities=generate(Path('data/dnd5e/srd-5.2.1'))['mechanics']['entities']
    ref='class/ranger'
    options=[r for r in domains['spell_lists'][ref] if entities[r]['data']['level']==1 and r!='spell/hunters-mark']
    previous={'cantrips':[],'prepared':options[:4]}
    selected={'cantrips':[],'prepared':options[:5]}
    assert validate_spell_transition(domains,entities,ref,4,selected,previous=previous)==selected
    leveltwo=next(r for r in domains['spell_lists'][ref] if entities[r]['data']['level']==2)
    with pytest.raises(ValueError):validate_spell_transition(domains,entities,ref,4,
            {'cantrips':[],'prepared':options[:4]+[leveltwo]},previous=previous)
    with pytest.raises(ValueError):validate_spell_transition(domains,entities,ref,4,
            {'cantrips':[],'prepared':options[1:6]},previous=previous) # Ranger replacement needs rest
    validate_spell_transition(domains,entities,ref,4,{'cantrips':[],'prepared':options[1:6]},
                             previous=previous,when='long_rest')
    with pytest.raises(ValueError):validate_spell_transition(domains,entities,ref,4,
            {'cantrips':[],'prepared':options[2:7]},previous=previous,when='long_rest')


def test_wizard_spellbook_additions_are_two_and_prepared_subset(domains):
    from rpg_rules.core.progression_choices import validate_spell_transition
    entities=generate(Path('data/dnd5e/srd-5.2.1'))['mechanics']['entities']
    cantrips=[r for r in domains['spell_lists']['class/wizard'] if entities[r]['data']['level']==0]
    spells1=[r for r in domains['spell_lists']['class/wizard'] if entities[r]['data']['level']==1]
    previous={'cantrips':cantrips[:3],'prepared':spells1[:4],'spellbook':spells1[:6]}
    chosen={'cantrips':cantrips[:3],'prepared':spells1[:5],'spellbook':spells1[:8]}
    validate_spell_transition(domains,entities,'class/wizard',2,chosen,previous=previous)
    for bad in (chosen|{'spellbook':spells1[:9]},chosen|{'prepared':spells1[:4]+[spells1[10]]},
                chosen|{'cantrips':cantrips[1:4]}):
        with pytest.raises(ValueError):validate_spell_transition(domains,entities,'class/wizard',2,bad,previous=previous)


def test_wizard_short_rest_memorize_and_savant_entitlement(domains):
    from rpg_rules.core.progression_choices import validate_spell_transition
    entities=generate(Path('data/dnd5e/srd-5.2.1'))['mechanics']['entities']
    spells=[r for r in domains['spell_lists']['class/wizard'] if entities[r]['data']['level']==1]
    cantrips=[r for r in domains['spell_lists']['class/wizard'] if entities[r]['data']['level']==0]
    old={'cantrips':cantrips[:4],'prepared':spells[:9],'spellbook':spells[:16]}
    changed=old|{'prepared':spells[1:10]}
    validate_spell_transition(domains,entities,'class/wizard',5,changed,previous=old,when='short_rest')
    with pytest.raises(ValueError):
        validate_spell_transition(domains,entities,'class/wizard',5,old|{'prepared':spells[2:11]},
                                  previous=old,when='short_rest')
    previous={'cantrips':cantrips[:3],'prepared':spells[:5],'spellbook':spells[:8]}
    evocations=[r for r in domains['subclasses']['subclass/evoker']['spellbook_grants_by_class_level']['3']['options']
                if r not in previous['spellbook']]
    base=[r for r in spells if r not in previous['spellbook'] and r not in evocations[:2]][:2]
    chosen={'cantrips':cantrips[:3],'prepared':spells[:6],
            'spellbook':previous['spellbook']+base+evocations[:2]}
    validate_spell_transition(domains,entities,'class/wizard',3,chosen,previous=previous,
                              subclass_ref='subclass/evoker',subclass_book_additions=evocations[:2])
    for ref,additions in (('subclass/champion',evocations[:2]),('subclass/evoker',base),
                          ('subclass/evoker',evocations[:1])):
        with pytest.raises(ValueError):
            validate_spell_transition(domains,entities,'class/wizard',3,chosen,previous=previous,
                                      subclass_ref=ref,subclass_book_additions=additions)


def test_wild_shapes_offline_beast_domain_and_rest_budget():
    from rpg_rules.core.models import load_edition
    from rpg_rules.ingest.progression_choices import generate_wild_shapes
    from rpg_rules.core.progression_choices import validate_counted_transition
    source=load_edition(Path('data/dnd5e/srd-5.2.1'))
    rule=generate_wild_shapes({e.id:{'type':e.type,'data':e.data} for e in source.entities})
    assert 'monster/wolf' in rule['options_by_class_level']['2']
    assert 'monster/eagle' not in rule['options_by_class_level']['2']
    assert 'monster/eagle' in rule['options_by_class_level']['8']
    assert 'monster/dire-wolf' not in rule['options_by_class_level']['4']
    assert 'monster/dire-wolf' in rule['options_by_class_level']['8']
    options=rule['options_by_class_level']['2']
    old=options[:4]
    validate_counted_transition(rule,old,class_level=2)
    validate_counted_transition(rule,options[1:5],class_level=2,previous=old,when='long_rest')
    for selected,when in ((options[1:5],'class_level'),(options[2:6],'long_rest'),
                           (old[:3],'long_rest'),(old[:3]+['monster/eagle'],'long_rest')):
        with pytest.raises(ValueError):
            validate_counted_transition(rule,selected,class_level=2,previous=old,when=when)


@pytest.fixture(scope='module')
def transition_rules():
    from rpg_rules.ingest.progression_choices import generate_progression_choices,generate_wild_shapes
    from rpg_rules.core.models import load_edition
    catalog=generate(Path('data/dnd5e/srd-5.2.1'))
    entities=catalog['mechanics']['entities'];rules=catalog['mechanics']['rules']
    rules['progression']=generate_progression(entities)
    rules['progression_choices']=generate_progression_choices(entities,rules['progression'])
    rules['progression_choices']['classes']['class/druid']['wild_shapes']=generate_wild_shapes(
        {e.id:{'type':e.type,'data':e.data} for e in load_edition(Path('data/dnd5e/srd-5.2.1')).entities})
    return rules,entities


def fighter_state():
    return {'class_levels':['class/fighter'],'abilities':abilities(), 'subclasses':{},
            'classes':{'class/fighter':{'choices':{'fighting_style':['feat/defense']},
                'spells':{},'additional':{},'subclass_choices':{},
                'weapon_mastery':['equipment/longsword','equipment/shortsword','equipment/spear']}},
            'feats':[],'skill_proficiencies':['athletics','acrobatics'], 'expertise':[],
            'languages':['common'],'species_ref':'species/human','origin_spells':[]}


def test_transition_only_one_new_level_and_authoritative_feat_budget(transition_rules):
    from rpg_rules.core.progression_transition import validate_level_transition
    rules,entities=transition_rules
    state=fighter_state()
    def request(level):
        count=rules['progression_choices']['classes']['class/fighter']['weapon_mastery']['counts_by_class_level'][str(level)]
        options=rules['progression_choices']['classes']['class/fighter']['weapon_mastery']['options']
        return {'class_ref':'class/fighter','choices':{},'weapon_mastery':options[:count]}
    # Changing existing mastery while gaining a level is a rest operation.
    second=request(2)|{'weapon_mastery':state['classes']['class/fighter']['weapon_mastery']}
    state=validate_level_transition(rules,entities,state,second)
    third=request(3)|{'subclass_ref':'subclass/champion','weapon_mastery':second['weapon_mastery']}
    state=validate_level_transition(rules,entities,state,third)
    fourth=request(4)|{'weapon_mastery':second['weapon_mastery']+['equipment/club'],
                       'feat':feat('feat/ability-score-improvement',{'strength':2})}
    result=validate_level_transition(rules,entities,state,fourth)
    assert result['abilities']['strength']==15
    assert result['summary']['proficiency_bonus']==2
    assert result['summary']['validation']['progression_choices_validated'] is True
    assert state['abilities']['strength']==13
    for bad in (fourth|{'abilities':abilities(strength=30)},fourth|{'feat':feat('feat/ability-score-improvement',{'strength':3})},
                fourth|{'class_ref':'class/not-real'},third|{'feat':fourth['feat']}):
        with pytest.raises(ValueError):validate_level_transition(rules,entities,state,bad)


def test_multiclass_transition_reduced_grants_and_existing_state_retained(transition_rules):
    from rpg_rules.core.progression_transition import validate_level_transition
    rules,entities=transition_rules
    state=fighter_state()
    request={'class_ref':'class/rogue','choices':{'multiclass_skill':['stealth'],
             'expertise':['athletics','stealth'],'language':['elvish']},
             'weapon_mastery':['equipment/dagger','equipment/shortbow']}
    result=validate_level_transition(rules,entities,state,request)
    assert result['classes']['class/fighter']==state['classes']['class/fighter']
    assert result['summary']['hit_dice']=={'10':1,'8':1}
    assert result['expertise']==['athletics','stealth']
    assert result['skill_proficiencies']==['acrobatics','athletics','stealth']
    assert result['summary']['multiclass_grants']['class/rogue']['armor_training']==['light']
    for bad in (request|{'choices':request['choices']|{'skills':['history']}},
                request|{'choices':request['choices']|{'expertise':['history','stealth']}}):
        with pytest.raises(ValueError):validate_level_transition(rules,entities,state,bad)
    with pytest.raises(ValueError):
        validate_level_transition(rules,entities,state|{'abilities':abilities(dexterity=12)},request)
