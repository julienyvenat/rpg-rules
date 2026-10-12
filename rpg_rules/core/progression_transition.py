"""One-level transitions over server-owned, previously validated choice state.

The initial state must come from validated creation. Never accept a state supplied
by a player; clients supply only the conditional request for their new level.
"""
from collections import Counter
from copy import deepcopy
import json

from .progression import progression_summary
from .progression_choices import (validate_domain, validate_feat_grant,
    validate_invocations, validate_spell_transition, validate_counted_transition)


def progression_initial_state(rules, creation):
    if creation.get('validation',{}).get('creation_choices_validated') is not True or creation.get('level')!=1:
        raise ValueError('Validated creation required')
    ref=creation['class_ref']
    choices=deepcopy(creation['class_choices'])
    cls={'choices':choices,'spells':{key:value for key,value in creation['spells'].items()
                                   if key!='always_prepared'},'additional':{},'subclass_choices':{}}
    if 'weapon_mastery' in choices:cls['weapon_mastery']=choices['weapon_mastery']
    if ref=='class/warlock':
        name=choices['invocation'][0]
        invocation={'ref':name,'choices':{}}
        if name=='pact_of_the_tome':
            invocation['choices']={'cantrips':choices['tome_cantrips'],'rituals':choices['tome_rituals']}
        cls['invocations']=[invocation];cls['invocation_feats']=[]
    return deepcopy({'class_levels':[ref],'abilities':creation['abilities'],'subclasses':{},'classes':{ref:cls},
                     'feats':[dict(instance,increases={}) for instance in creation['feats']],
                     'skill_proficiencies':creation['skill_proficiencies'],
                     'expertise':choices.get('expertise',[]),'languages':creation['languages'],
                     'tool_proficiencies':creation['tool_proficiencies'],
                     'species_ref':creation['species_ref'],'origin_spells':creation['origin_spells']+
                     [spell for instance in creation['feats'] for group in instance['spells'].values() for spell in group]})


def _identity(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'))


def _removed(previous, selected):
    return sum((Counter(map(_identity,previous))-Counter(map(_identity,selected))).values())


def _feat_refs(state):
    refs=[instance['ref'] for instance in state['feats']]
    for cls in state['classes'].values():
        for source in (cls['choices'],cls['additional'],cls['subclass_choices']):
            refs.extend(source.get('fighting_style',[]))
        refs.extend(instance['ref'] for instance in cls.get('invocation_feats',[]))
    return refs


def validate_level_transition(rules, entities, state, request):
    """Append exactly one class level. Previous state is trusted server storage."""
    if not isinstance(request,dict) or not isinstance(request.get('class_ref'),str):
        raise ValueError('Invalid level request')
    registry=rules['progression'];domains=rules['progression_choices']
    ref=request['class_ref']
    if ref not in registry['classes'] or len(state['class_levels'])>=20:
        raise ValueError('Invalid progression class or maximum level')
    result=deepcopy(state)
    levels=Counter(state['class_levels']);level=levels[ref]+1
    cls_rule=domains['classes'][ref]
    old=state['classes'].get(ref)
    cls=result['classes'].setdefault(ref,{'choices':{},'spells':{},'additional':{},'subclass_choices':{}})
    expected={'class_ref','choices'}
    # Check prerequisites with the pre-grant abilities, preventing an ASI from
    # qualifying the very transition that awards it.
    if len(levels)>1 or ref not in levels:
        for class_ref in set(levels)|{ref}:
            prereq=registry['classes'][class_ref]['multiclass_prerequisite']
            meets=[state['abilities'][a]>=prereq['minimum'] for a in prereq['abilities']]
            if not (all(meets) if prereq['operator']=='all' else any(meets)):
                raise ValueError('Multiclass prerequisite')
    result['class_levels'].append(ref)
    if level==3:
        expected.add('subclass_ref')
        subref=request.get('subclass_ref')
        if subref not in cls_rule['subclass']['options']:raise ValueError('Invalid subclass')
        result['subclasses'][ref]=subref
    subref=result['subclasses'].get(ref)
    subclass=domains['subclasses'].get(subref,{})
    choices=request.get('choices')
    if not isinstance(choices,dict):raise ValueError('Invalid level choices')
    choice_rules=deepcopy(cls_rule['additional_choices_by_class_level'].get(str(level),{}))
    subclass_rules=deepcopy(subclass.get('choices_by_class_level',{}).get(str(level),{}))
    if set(choice_rules)&set(subclass_rules):raise ValueError('Ambiguous choice registry')
    choice_rules.update(subclass_rules)
    if level==1:
        # Core trait proficiencies are reduced by Becoming a Class. Persistent
        # class features (order/expertise/style) still apply at class level one.
        choice_rules.update({key:rule for key,rule in cls_rule['level_one_choices'].items()
                             if key not in ('weapon_mastery','invocation','tome_cantrips','tome_rituals','tools')})
        choice_rules.update({'multiclass_'+key:rule for key,rule in
                            registry['classes'][ref]['multiclass_grants']['choices'].items()})
    if set(choices)!=set(choice_rules):raise ValueError('Missing or unknown level choice')
    context={'skill_proficiencies':result['skill_proficiencies'],'expertise':result['expertise'],
             'feats':_feat_refs(result),'granted':result['languages'],
             'entities':entities,'spellbook':request.get('spells',{}).get('spellbook',[])}
    if ref=='class/bard':
        context['individual_bard_level_slots']=cls_rule['spells_by_class_level'][str(level)]['maximum_spell_level']
    # Proficiency grants must precede expertise in the same level.
    for key in sorted(choice_rules,key=lambda key:key=='expertise'):
        rule=choice_rules[key]
        if key in ('skill','skills','multiclass_skill'):context['granted']=result['skill_proficiencies']
        else:context['granted']=result['languages']
        checked=validate_domain(rule,choices[key],context=context)
        target=cls['choices'] if level==1 else cls['subclass_choices'] if key in subclass_rules else cls['additional']
        if key=='expertise':
            result['expertise'].extend(checked)
        elif key in ('skill','skills','multiclass_skill'):
            result['skill_proficiencies']=sorted(set(result['skill_proficiencies'])|set(checked))
        elif key in ('language','languages'):
            result['languages']=sorted(set(result['languages'])|set(checked))
        elif key=='multiclass_tool':
            result.setdefault('tool_proficiencies',[]).extend(checked)
        target[key]=checked
        context.update(skill_proficiencies=result['skill_proficiencies'],expertise=result['expertise'],feats=_feat_refs(result))
    if cls_rule['spells_by_class_level']:
        expected.add('spells')
        always=[]
        for n,spells in subclass.get('always_prepared_by_class_level',{}).items():
            if int(n)<=level:always.extend(spells)
        if 'always_prepared_by_land' in subclass:
            land=cls['subclass_choices']['land'][0]
            for n,spells in subclass['always_prepared_by_land'][land].items():
                if int(n)<=level:always.extend(spells)
        for key in ('magical_discoveries','spell_mastery_1','spell_mastery_2','signature_spells'):
            always.extend(cls['additional'].get(key,[]));always.extend(cls['subclass_choices'].get(key,[]))
        savant=[]
        if str(level) in subclass.get('spellbook_grants_by_class_level',{}):
            expected.add('savant_spells');savant=request.get('savant_spells')
            if not isinstance(savant,list):raise ValueError('Invalid Savant grant')
            if level==3 or savant:
                validate_domain(subclass['spellbook_grants_by_class_level'][str(level)],savant,
                                context={'granted':old['spells']['spellbook']})
        cls['spells']=validate_spell_transition(domains,entities,ref,level,request.get('spells'),
            previous=old['spells'] if old else None,
            class_choices={key:value[0] for key,value in cls['choices'].items() if len(value)==1},
            extra_always_prepared=always,subclass_ref=subref,subclass_book_additions=savant)
        cls['always_prepared']=sorted(set(always)|set(cls_rule['spells_by_class_level'][str(level)]['always_prepared']))
    if 'weapon_mastery' in cls_rule:
        expected.add('weapon_mastery')
        cls['weapon_mastery']=validate_counted_transition(cls_rule['weapon_mastery'],request.get('weapon_mastery'),
                               class_level=level,previous=old.get('weapon_mastery',[]) if old else [])
    if 'metamagic' in cls_rule and level>=2:
        expected.add('metamagic')
        cls['metamagic']=validate_counted_transition(cls_rule['metamagic'],request.get('metamagic'),
                         class_level=level,previous=old.get('metamagic',[]) if old else [])
    if ref=='class/druid' and level>=2:
        expected.add('wild_shapes')
        cls['wild_shapes']=validate_counted_transition(cls_rule['wild_shapes'],request.get('wild_shapes'),
                            class_level=level,previous=old.get('wild_shapes',[]) if old else [])
    if 'style_cantrips' in cls_rule:
        style=cls['additional'].get('fighting_style',[None])[0]
        if style==cls_rule['style_cantrips']['requires_style']:
            expected.add('style_cantrips')
            rule=cls_rule['style_cantrips']
            checked=validate_domain(rule,request.get('style_cantrips'))
            if old and len(set(old.get('style_cantrips',[]))-set(checked))>1:raise ValueError('Style cantrip replacement budget')
            cls['style_cantrips']=checked
    if 'invocations' in cls_rule:
        expected.update(('invocations','invocation_feats'))
        invocation_rule=cls_rule['invocations']
        prepared=cls['spells']['prepared']+cls['spells']['cantrips']+cls.get('always_prepared',[])+result['origin_spells']
        checked=validate_invocations(invocation_rule,request.get('invocations'),class_level=level,
                                     known_warlock_cantrips=cls['spells']['cantrips'],prepared=prepared)
        if old and _removed(old['invocations'],checked)>1:raise ValueError('Invocation replacement budget')
        cls['invocations']=checked
        instances=request.get('invocation_feats')
        granted=[i['choices']['origin_feat'][0] for i in checked if i['ref']=='lessons_of_the_first_ones']
        if not isinstance(instances,list) or Counter(i.get('ref') for i in instances if isinstance(i,dict))!=Counter(granted):
            raise ValueError('Invocation feat entitlement')
        previous=list(result['feats'])
        cls['invocation_feats']=[]
        for instance in instances:
            retained=next((i for i in (old or {}).get('invocation_feats',[]) if i['ref']==instance.get('ref')),None)
            if retained is not None and retained!=instance:
                raise ValueError('Retained invocation feat choices cannot change')
            if domains['feats'][instance['ref']]['category']!='origin':raise ValueError('Invocation feat domain')
            checked_feat=validate_feat_grant(domains,instance,total_level=len(result['class_levels']),
                         abilities=result['abilities'],features=[],previous=previous)
            cls['invocation_feats'].append(checked_feat);previous.append(checked_feat)
        grants=invocation_rule['arcanum']['grants_by_class_level']
        unlocked={key:rule for key,rule in grants.items() if int(key)<=level}
        if unlocked:
            expected.add('arcanum');arcanum=request.get('arcanum')
            if not isinstance(arcanum,dict) or set(arcanum)!=set(unlocked):raise ValueError('Arcanum entitlement')
            cls['arcanum']={key:validate_domain(rule,arcanum[key]) for key,rule in unlocked.items()}
            if old and sum(old.get('arcanum',{}).get(key,value)!=value for key,value in cls['arcanum'].items())>1:
                raise ValueError('Arcanum replacement budget')
    grant=cls_rule['feat_grants_by_class_level'].get(str(level))
    if grant:
        expected.add('feat')
        features=[feature for class_ref,class_level in Counter(result['class_levels']).items()
                  for n in range(1,class_level+1) for feature in registry['classes'][class_ref]['levels'][str(n)]['features']]
        previous=list(result['feats'])
        previous.extend({'ref':feat_ref,'choices':{},'spells':{},'increases':{}}
            for feat_ref in _feat_refs(result) if domains['feats'].get(feat_ref,{}).get('category')=='fighting_style')
        previous.extend(i for class_data in result['classes'].values() for i in class_data.get('invocation_feats',[]))
        instance=validate_feat_grant(domains,request.get('feat'),total_level=len(result['class_levels']),
                    abilities=result['abilities'],features=features,previous=previous)
        result['feats'].append(instance)
        for ability,increase in instance['increases'].items():result['abilities'][ability]+=increase
        if instance['ref']=='feat/skilled':
            result['skill_proficiencies']=sorted(set(result['skill_proficiencies'])|
                (set(instance['choices']['proficiencies'])&set(rules['creation']['skills'])))
    if set(request)!=expected:raise ValueError('Missing or inactive transition field')
    # Automatic class capstones are not elective ability grants.
    capstone=rules['class_effects'].get(ref,{})
    if capstone.get('capstone_level')==level:
        for ability in capstone['abilities']:
            result['abilities'][ability]=min(capstone['maximum'],result['abilities'][ability]+capstone['increase'])
    result['summary']=progression_summary(registry,result['class_levels'],result['abilities'],
        subclasses=result['subclasses'],species_hp_per_level=rules['species_effects'].get(result['species_ref'],{}).get('hp_per_level',0))
    for class_ref,class_level in Counter(result['class_levels']).items():
        sub=domains['subclasses'].get(result['subclasses'].get(class_ref),{})
        hp=sub.get('hit_points',{})
        if class_level>=hp.get('minimum_class_level',21):
            result['summary']['hit_points']+=class_level*hp['bonus_per_sorcerer_level']
    result['summary']['validation']={'scope':'one_class_level_transition','progression_choices_validated':True,
                                     'combat_effects_validated':False,'armor_class_requires_choose_one_formula':True}
    return result
