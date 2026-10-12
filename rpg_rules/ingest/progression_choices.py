"""Reviewed progression choice domains (not a complete choice validator yet).

Printed English SRD pages are attached to declarations. Reference lists are
shared by class, avoiding a full spell list duplicated for each of 20 levels.
"""
from copy import deepcopy
from .creation import CLASS_PAGES, SKILLS, generate_creation, selection, spells

ABILITIES = ['strength','dexterity','constitution','intelligence','wisdom','charisma']
SPELL_PAGES = dict(zip(['bard','cleric','druid','paladin','ranger','sorcerer','warlock','wizard'],
                      [32,36,42,54,58,65,71,78]))


def generate_wild_shapes(entities):
    """Distill monster stat blocks offline; no monster prose enters runtime."""
    beasts={ref: {'challenge_rating':entity['data']['cr_value'],
                  'fly_speed':entity['data']['speed']['fly'] or 0}
            for ref,entity in entities.items()
            if entity['type']=='monster' and entity['data']['creature_type']=='beast'
            and entity['data']['cr_value']<=1}
    return {'source':{'lang':'en','pages':[42]},
            'options_by_class_level':{str(n):sorted(ref for ref,data in beasts.items()
                if data['challenge_rating']<=(.25 if n<4 else .5 if n<8 else 1)
                and (n>=8 or not data['fly_speed'])) for n in range(2,21)},
            'counts_by_class_level':{str(n):4 if n<4 else 6 if n<8 else 8 for n in range(2,21)},
            'replacement':{'count':1,'when':'long_rest'},'beasts':beasts}


def generate_progression_choices(entities, progression):
    creation = generate_creation(entities)
    feats = {}
    for ref, entity in entities.items():
        if entity['type']!='feat': continue
        data = entity['data']
        rule = {'minimum_total_level': data['prerequisite_level'] or 1,
                'repeatable': data['repeatable'], 'category': data['category'],
                'requires_features': [], 'ability_increases': None,
                'source': {'lang':'en', 'pages':[88 if data['category'] in ('epic_boon','fighting_style') else 87]}}
        if data['category']=='origin':
            rule['choices'] = deepcopy(creation['feats'][ref])
            if ref=='feat/magic-initiate':
                rule['spell_replacement']={'count':1,'when':'any_character_level',
                                           'same_spell_level':True,'same_spell_list':True}
        elif data['category']=='fighting_style': rule['requires_features']=['fighting-style']
        elif ref=='feat/ability-score-improvement':
            rule['ability_increases']={'patterns':[[2],[1,1]],'abilities':ABILITIES,'maximum':20}
        elif ref=='feat/grappler':
            rule['prerequisite_abilities']={'operator':'any','abilities':['strength','dexterity'],'minimum':13}
            rule['ability_increases']={'patterns':[[1]],'abilities':['strength','dexterity'],'maximum':20}
        elif data['category']=='epic_boon':
            ability_options = ABILITIES
            if ref=='feat/boon-of-irresistible-offense':ability_options=['strength','dexterity']
            if ref=='feat/boon-of-spell-recall':
                ability_options=['intelligence','wisdom','charisma']
                rule['requires_features']=['spellcasting']
            rule['ability_increases']={'patterns':[[1]],'abilities':ability_options,'maximum':30}
        feats[ref] = rule
    result = {'feats':feats,'spell_lists':{},'classes':{},
              'subclasses':{}, 'scope':{'complete_progression_choice_validation':False}}
    for ref, cls in progression['classes'].items():
        name=ref.split('/')[1]
        feat_levels = [int(n) for n,row in cls['levels'].items()
                       if {'ability-score-improvement','epic-boon'} & set(row['features'])]
        class_rule = {'feat_grants_by_class_level':{str(n):{'count':1,'options':sorted(feats),
                       'prerequisites':'total_character_context','source':{'lang':'en','pages':[CLASS_PAGES[name]]}}
                       for n in feat_levels},
                      'subclass':{'class_level':3,'count':1,'options':list(cls['subclasses'])},
                      'level_one_choices':deepcopy(creation['classes'][ref]['choices']),
                      'additional_choices_by_class_level':{}, 'spells_by_class_level':{}}
        if name in SPELL_PAGES:
            result['spell_lists'][ref] = sorted(spell for spell,e in entities.items()
                                        if e['type']=='spell' and name in e['data']['classes'])
            page=SPELL_PAGES[name]
            for n, row in cls['levels'].items():
                slot_levels = row['spell_slots']
                maximum = row['columns']['slot_level'] if name=='warlock' else max(
                    (i+1 for i,slots in enumerate(slot_levels or []) if slots), default=0)
                always = []
                if name=='druid':always=['spell/speak-with-animals']
                if name=='ranger':always=['spell/hunters-mark']
                if name=='bard' and int(n)>=20:always=['spell/power-word-heal','spell/power-word-kill']
                if name=='warlock' and int(n)>=9:always=['spell/contact-other-plane']
                if name=='paladin':
                    if int(n)>=2:always.append('spell/divine-smite')
                    if int(n)>=5:always.append('spell/find-steed')
                spell_rule = {'list_ref':ref,'maximum_spell_level':maximum,
                              'cantrips':row['columns'].get('cantrips',0),
                              'prepared':row['columns'].get('prepared_spells',0),
                              'always_prepared':always,
                              'cantrip_replacement':{'count':1 if row['columns'].get('cantrips',0) else 0,
                                                     'when':'long_rest' if name=='wizard' else 'class_level'},
                              'prepared_replacement':{'count':'any' if name in ('cleric','druid','wizard') else 1,
                                  'when':'long_rest' if name in ('cleric','druid','paladin','ranger','wizard') else 'class_level'},
                              'source':{'lang':'en','pages':[page]}}
                if name=='cleric':spell_rule['cantrip_bonus_by_choice']={'divine_order':{'thaumaturge':1,'protector':0}}
                if name=='druid':spell_rule['cantrip_bonus_by_choice']={'primal_order':{'magician':1,'warden':0}}
                if name=='bard' and int(n)>=10:
                    spell_rule['prepared_lists']=['class/bard','class/cleric','class/druid','class/wizard']
                    spell_rule['expanded_lists_apply_to']='new_grants_and_replacements'
                if name=='wizard':
                    spell_rule['spellbook_grants']=6 if n=='1' else 2
                    spell_rule['prepared_subset_of']='spellbook'
                    spell_rule['spellbook_additions_from_external_sources']='separate_verified_operation'
                    if int(n)>=5:
                        spell_rule['prepared_replacement_by_trigger']={'short_rest':1}
                class_rule['spells_by_class_level'][n]=spell_rule
        # Additional choices explicitly mentioned in class prose, including
        # grants not represented as a second feature in the extracted tables.
        expertise = {'bard':{2:2,9:2},'rogue':{6:2},'ranger':{2:1,9:2},'wizard':{2:1}}.get(name,{})
        for level,count in expertise.items():
            options = ['arcana','history','investigation','medicine','nature','religion'] if name=='wizard' else SKILLS
            class_rule['additional_choices_by_class_level'][str(level)]={
                'expertise':selection(options,count,78 if name=='wizard' else 32 if name=='bard' else 61 if name=='rogue' else 58,
                                      subset_of='skill_proficiencies',exclude_already_expertise=True)}
        if name=='ranger':
            class_rule['additional_choices_by_class_level']['2']['languages']=selection(
                creation['languages']['standard']+creation['languages']['rare'],2,58,exclude_granted=True)
        additional = class_rule['additional_choices_by_class_level']
        if name=='barbarian':
            additional['3']={'skill':selection(creation['classes'][ref]['skills']['options'],1,29,exclude_granted=True)}
        if name=='cleric':
            additional['7']={'blessed_strikes':selection(['divine_strike','potent_spellcasting'],1,38)}
        if name=='druid':
            additional['7']={'elemental_fury':selection(['potent_spellcasting','primal_strike'],1,43)}
        if name in ('paladin','ranger'):
            alternative='blessed_warrior' if name=='paladin' else 'druidic_warrior'
            spell_class='cleric' if name=='paladin' else 'druid'
            additional.setdefault('2',{})['fighting_style']=selection(
                [r for r,d in feats.items() if d['category']=='fighting_style']+[alternative],1,
                54 if name=='paladin' else 59,exclude_existing_feats=True)
            class_rule['style_cantrips']={'requires_style':alternative,'count':2,
                                        'options':spells(entities,[spell_class],0),
                                        'replacement':{'count':1,'when':'class_level'}}
        if name=='sorcerer':
            options=['careful_spell','distant_spell','empowered_spell','extended_spell','heightened_spell',
                     'quickened_spell','seeking_spell','subtle_spell','transmuted_spell','twinned_spell']
            class_rule['metamagic']={'options':options,'counts_by_class_level':{
                str(n):0 if n<2 else 2 if n<10 else 4 if n<17 else 6 for n in range(1,21)},
                'replacement':{'count':1,'when':'class_level'},'source':{'lang':'en','pages':[66,67]}}
        if name=='wizard':
            additional['18']={
                'spell_mastery_1':selection([r for r,e in entities.items() if e['type']=='spell'
                    and e['data']['level']==1 and 'wizard' in e['data']['classes']
                    and e['data']['casting_time']==[{'amount':1,'unit':'action'}]],1,79,subset_of='spellbook'),
                'spell_mastery_2':selection([r for r,e in entities.items() if e['type']=='spell'
                    and e['data']['level']==2 and 'wizard' in e['data']['classes']
                    and e['data']['casting_time']==[{'amount':1,'unit':'action'}]],1,79,subset_of='spellbook')}
            additional['20']={'signature_spells':selection(spells(entities,['wizard'],3),2,79,subset_of='spellbook')}
            class_rule['spell_mastery_replacement']={'count':1,'when':'long_rest','same_level':True}
        if 'weapon_mastery' in class_rule['level_one_choices']:
            class_rule['weapon_mastery']={'options':class_rule['level_one_choices']['weapon_mastery']['options'],
                'counts_by_class_level':{n:row['columns'].get('weapon_mastery',
                    class_rule['level_one_choices']['weapon_mastery']['count']) for n,row in cls['levels'].items()},
                'requires_weapon_proficiency':True,'replacement':{'count':'any','when':'long_rest'}}
        if name=='fighter':class_rule['fighting_style_replacement']={'count':1,'when':'class_level'}
        result['classes'][ref]=class_rule
    from .progression_subclasses import generate_subclass_choices
    result['subclasses']=generate_subclass_choices(entities,progression)
    from .progression_invocations import generate_invocations
    result['classes']['class/warlock']['invocations']=generate_invocations(entities,progression)
    return deepcopy(result)
