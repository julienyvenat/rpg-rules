"""Persistent SRD subclass choices/grants; printed EN source pages attached."""
from .creation import SKILLS, selection, spells

SPELL_GRANTS = {
    'life-domain': (40,{3:['aid','bless','cure-wounds','lesser-restoration'],
        5:['mass-healing-word','revivify'],7:['aura-of-life','death-ward'],9:['greater-restoration','mass-cure-wounds']}),
    'oath-of-devotion': (56,{3:['protection-from-evil-and-good','shield-of-faith'],5:['aid','zone-of-truth'],
        9:['beacon-of-hope','dispel-magic'],13:['freedom-of-movement','guardian-of-faith'],17:['commune','flame-strike']}),
    'draconic-sorcery': (70,{3:['alter-self','chromatic-orb','command','dragons-breath'],5:['fear','fly'],
        7:['arcane-eye','charm-monster'],9:['legend-lore','summon-dragon']}),
    'fiend-patron': (76,{3:['burning-hands','command','scorching-ray','suggestion'],5:['fireball','stinking-cloud'],
        7:['fire-shield','wall-of-fire'],9:['geas','insect-plague']}),
}
LAND_GRANTS = {
    'arid': {3:['blur','burning-hands','fire-bolt'],5:['fireball'],7:['blight'],9:['wall-of-stone']},
    'polar': {3:['fog-cloud','hold-person','ray-of-frost'],5:['sleet-storm'],7:['ice-storm'],9:['cone-of-cold']},
    'temperate': {3:['misty-step','shocking-grasp','sleep'],5:['lightning-bolt'],7:['freedom-of-movement'],9:['tree-stride']},
    'tropical': {3:['acid-splash','ray-of-sickness','web'],5:['stinking-cloud'],7:['polymorph'],9:['insect-plague']},
}
DAMAGE_TYPES = ['acid','bludgeoning','cold','fire','force','lightning','necrotic','piercing','poison',
                'psychic','radiant','slashing','thunder']


def generate_subclass_choices(entities, progression):
    result = {ref:{'choices_by_class_level':{},'always_prepared_by_class_level':{}}
              for ref in progression['subclasses']}
    for name,(page,grants) in SPELL_GRANTS.items():
        result['subclass/'+name].update({'source':{'lang':'en','pages':[page]},
            'always_prepared_by_class_level':{str(level):['spell/'+slug for slug in slugs]
                                            for level,slugs in grants.items()}})
    result['subclass/college-of-lore'].update({
        'choices_by_class_level':{
            '3':{'skills':selection(SKILLS,3,35,exclude_granted=True)},
            '6':{'magical_discoveries':selection(sorted(set(spells(entities,['cleric','druid','wizard'],0)+
                [ref for ref,e in entities.items() if e['type']=='spell'
                 and bool({'cleric','druid','wizard'} & set(e['data']['classes'])) and 1<=e['data']['level']<=9])),
                 2,35,maximum_spell_level='individual_bard_level_slots',allow_cantrips=True)}},
        'magical_discoveries_replacement':{'count':1,'when':'bard_class_level','same_domain':True}})
    result['subclass/champion']['choices_by_class_level']['7']={
        'fighting_style':selection([ref for ref,e in entities.items() if e['type']=='feat'
                                   and e['data']['category']=='fighting_style'],1,49,exclude_existing_feats=True)}
    result['subclass/hunter'].update({
        'choices_by_class_level':{
            '3':{'hunters_prey':selection(['colossus_slayer','horde_breaker'],1,61)},
            '7':{'defensive_tactics':selection(['escape_the_horde','multiattack_defense'],1,61)}},
        'choice_replacement':{'when':'short_or_long_rest','count':1,'same_group':True}})
    result['subclass/draconic-sorcery'].update({
        'choices_by_class_level':{'6':{'elemental_affinity':selection(['acid','cold','fire','lightning','poison'],1,70)}},
        'hit_points':{'minimum_class_level':3,'bonus_per_sorcerer_level':1,
                      'source':{'lang':'en','pages':[69]}},
        'armor_formula':{'base':10,'abilities':['dexterity','charisma'],'requires_unarmored':True,
                         'combination':'choose_one_formula'}})
    result['subclass/fiend-patron']['choices_by_class_level']['10']={
        'fiendish_resilience':selection([t for t in DAMAGE_TYPES if t!='force'],1,76,
                                        replacement_when='short_or_long_rest')}
    result['subclass/circle-of-the-land'].update({
        'choices_by_class_level':{'3':{'land':selection(list(LAND_GRANTS),1,46,replacement_when='long_rest')}},
        'always_prepared_by_land':{name:{str(n):['spell/'+slug for slug in slugs]
                                      for n,slugs in grants.items()} for name,grants in LAND_GRANTS.items()}})
    result['subclass/evoker']['spellbook_grants_by_class_level'] = {
        str(level): selection([ref for ref, entity in entities.items()
            if entity['type']=='spell' and 'wizard' in entity['data']['classes']
            and entity['data']['school']=='evocation'
            and 1<=entity['data']['level']<=(2 if level==3 else (level+1)//2)],
            2 if level==3 else 1,82,exclude_granted=True)
        for level in (3,5,7,9,11,13,15,17)}
    # Check every grant resolves in the SRD entity catalogue before publication.
    def check(value):
        if isinstance(value,dict):
            for key,item in value.items():check(key);check(item)
        elif isinstance(value,list):
            for item in value:check(item)
        elif isinstance(value,str) and value.startswith(('subclass/','spell/','feat/')):
            if value not in entities:raise ValueError('Unresolved subclass choice reference')
    check(result)
    return result
