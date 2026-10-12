"""SRD EN70–74 invocation prerequisites and persistent choice domains."""
from .creation import selection, spells

# (minimum Warlock level, required invocation). Names are neutral IDs.
REQUIREMENTS = {
    'agonizing_blast':(2,None),'armor_of_shadows':(1,None),'ascendant_step':(5,None),
    'devils_sight':(2,None),'devouring_blade':(12,'thirsting_blade'),'eldritch_mind':(1,None),
    'eldritch_smite':(5,'pact_of_the_blade'),'eldritch_spear':(2,None),'fiendish_vigor':(2,None),
    'gaze_of_two_minds':(5,None),'gift_of_the_depths':(5,None),'gift_of_the_protectors':(9,'pact_of_the_tome'),
    'investment_of_the_chain_master':(5,'pact_of_the_chain'),'lessons_of_the_first_ones':(2,None),
    'lifedrinker':(9,'pact_of_the_blade'),'mask_of_many_faces':(2,None),'master_of_myriad_forms':(5,None),
    'misty_visions':(2,None),'one_with_shadows':(5,None),'otherworldly_leap':(2,None),
    'pact_of_the_blade':(1,None),'pact_of_the_chain':(1,None),'pact_of_the_tome':(1,None),
    'repelling_blast':(2,None),'thirsting_blade':(5,'pact_of_the_blade'),
    'visions_of_distant_realms':(9,None),'whispers_of_the_grave':(7,None),'witch_sight':(15,None),
}
GRANTED_SPELLS = {
    'armor_of_shadows':'mage-armor','ascendant_step':'levitate','fiendish_vigor':'false-life',
    'gift_of_the_depths':'water-breathing','mask_of_many_faces':'disguise-self',
    'master_of_myriad_forms':'alter-self','misty_visions':'silent-image','one_with_shadows':'invisibility',
    'otherworldly_leap':'jump','pact_of_the_chain':'find-familiar','visions_of_distant_realms':'arcane-eye',
    'whispers_of_the_grave':'speak-with-dead',
}
# Explicit review required: extracted damage_dice includes Guidance/Resistance
# and misses True Strike; it cannot establish whether a cantrip deals damage.
DAMAGING_CANTRIPS = ['acid-splash','chill-touch','eldritch-blast','fire-bolt','poison-spray','produce-flame',
                    'ray-of-frost','sacred-flame','shocking-grasp','sorcerous-burst','starry-wisp',
                    'true-strike','vicious-mockery']
ATTACK_CANTRIPS = ['chill-touch','eldritch-blast','fire-bolt','poison-spray','produce-flame','ray-of-frost',
                   'shocking-grasp','sorcerous-burst','starry-wisp','true-strike']


def generate_invocations(entities, progression):
    options = {}
    damage_refs=['spell/'+slug for slug in DAMAGING_CANTRIPS]
    for name,(level,dependency) in REQUIREMENTS.items():
        rule={'minimum_class_level':level,'requires_invocations':[dependency] if dependency else [],
              'repeatable':False,'choices':{},'source':{'lang':'en','pages':[72,73,74]}}
        if name in GRANTED_SPELLS:rule['granted_spells']=['spell/'+GRANTED_SPELLS[name]]
        if name in ('agonizing_blast','eldritch_spear','repelling_blast'):
            choices=damage_refs
            if name=='eldritch_spear':
                choices=[ref for ref in choices if (entities[ref]['data']['range']['feet'] or 0)>=10]
            if name=='repelling_blast':choices=['spell/'+slug for slug in ATTACK_CANTRIPS]
            rule['choices']['cantrip']=selection(choices,1,72 if name=='agonizing_blast' else 73 if name=='eldritch_spear' else 74,
                                                 subset_of='known_warlock_cantrips')
            rule['repeatable']=True
            rule['repeat_distinct_by']='cantrip'
        if name=='lessons_of_the_first_ones':
            rule['repeatable']=True;rule['repeat_distinct_by']='origin_feat'
            rule['choices']['origin_feat']=selection([ref for ref,e in entities.items()
                if e['type']=='feat' and e['data']['category']=='origin'],1,73)
        if name=='pact_of_the_tome':
            rule['choices']={'cantrips':selection(spells(entities,None,0),3,74,exclude_prepared=True),
                             'rituals':selection(spells(entities,None,1,True),2,74,exclude_prepared=True)}
            rule['choice_replacement']={'when':'short_or_long_rest','count':'all'}
        if name=='thirsting_blade':rule['pact_weapon_attack_count']=2
        if name=='devouring_blade':rule['pact_weapon_attack_count']=3
        options[name]=rule
    for rule in options.values():
        for ref in rule.get('granted_spells',[]):
            if ref not in entities:raise ValueError('Unresolved invocation spell')
    warlock = progression['classes']['class/warlock']
    return {'options':options,
            'counts_by_class_level':{n:row['columns']['eldritch_invocations'] for n,row in warlock['levels'].items()},
            'replacement':{'count':1,'when':'warlock_class_level','cannot_remove_prerequisite_of_remaining_invocation':True},
            'arcanum':{'grants_by_class_level':{str(n):selection(spells(entities,['warlock'],level),1,72)
                                               for n,level in ((11,6),(13,7),(15,8),(17,9))},
                       'replacement':{'count':1,'when':'warlock_class_level','same_spell_level':True}},
            'source':{'lang':'en','pages':[70,71,72,73,74]}}
