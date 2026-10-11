"""SRD 5.2.1 level-one choice registry, compiled offline into the catalogue.

Only neutral entities and explicit declarations below are consumed. No runtime
Markdown extraction. Page numbers refer to the verified English PDF.
"""
from copy import deepcopy

SKILLS = ['acrobatics', 'animal_handling', 'arcana', 'athletics', 'deception',
          'history', 'insight', 'intimidation', 'investigation', 'medicine',
          'nature', 'perception', 'performance', 'persuasion', 'religion',
          'sleight_of_hand', 'stealth', 'survival']
CASTING_ABILITIES = ['intelligence', 'wisdom', 'charisma']
STANDARD_LANGUAGES = ['common_sign_language', 'draconic', 'dwarvish', 'elvish',
                      'giant', 'gnomish', 'goblin', 'halfling', 'orc']
RARE_LANGUAGES = ['abyssal', 'celestial', 'deep_speech', 'druidic', 'infernal',
                  'primordial', 'sylvan', 'thieves_cant', 'undercommon']
CLASS_PAGES = dict(zip(['barbarian','bard','cleric','druid','fighter','monk',
                       'paladin','ranger','rogue','sorcerer','warlock','wizard'],
                      [28,31,36,41,47,49,53,57,61,64,70,77]))
# Item quantities are individual pieces (e.g. 20 arrows), not retail bundles.
CLASS_PACKAGES = {
 'barbarian': (75, [(15, {'greataxe':1,'handaxe':4,'explorers-pack':1})]),
 'bard': (90, [(19, {'leather-armor':1,'dagger':2,'entertainers-pack':1})]),
 'cleric': (110, [(7, {'chain-shirt':1,'shield':1,'mace':1,'holy-symbol':1,'priests-pack':1})]),
 'druid': (50, [(9, {'leather-armor':1,'shield':1,'sickle':1,'druidic-focus':1,'explorers-pack':1,'herbalism-kit':1})]),
 'fighter': (155, [(4, {'chain-mail':1,'greatsword':1,'flail':1,'javelin':8,'dungeoneers-pack':1}),
                   (11, {'studded-leather-armor':1,'scimitar':1,'shortsword':1,'longbow':1,'arrows':20,'quiver':1,'dungeoneers-pack':1})]),
 'monk': (50, [(11, {'spear':1,'dagger':5,'explorers-pack':1})]),
 'paladin': (150, [(9, {'chain-mail':1,'shield':1,'longsword':1,'javelin':6,'holy-symbol':1,'priests-pack':1})]),
 'ranger': (150, [(7, {'studded-leather-armor':1,'scimitar':1,'shortsword':1,'longbow':1,'arrows':20,'quiver':1,'druidic-focus':1,'explorers-pack':1})]),
 'rogue': (100, [(8, {'leather-armor':1,'dagger':2,'shortsword':1,'shortbow':1,'arrows':20,'quiver':1,'thieves-tools':1,'burglars-pack':1})]),
 'sorcerer': (50, [(28, {'spear':1,'dagger':2,'arcane-focus':1,'dungeoneers-pack':1})]),
 'warlock': (100, [(15, {'leather-armor':1,'sickle':1,'dagger':2,'arcane-focus':1,'book':1,'scholars-pack':1})]),
 'wizard': (55, [(5, {'dagger':2,'arcane-focus':1,'robe':1,'scholars-pack':1})]),
}
BACKGROUND_PACKAGES = {
 'acolyte': (8, {'calligraphers-supplies':1,'book':1,'holy-symbol':1,'parchment':10,'robe':1}),
 'criminal': (16, {'dagger':2,'thieves-tools':1,'crowbar':1,'pouch':2,'clothes-travelers':1}),
 'sage': (8, {'quarterstaff':1,'calligraphers-supplies':1,'book':1,'parchment':8,'robe':1}),
 'soldier': (14, {'spear':1,'shortbow':1,'arrows':20,'healers-kit':1,'quiver':1,'clothes-travelers':1}),
}
INSTRUMENTS = ['bagpipes','drum','dulcimer','flute','horn','lute','lyre','pan_flute','shawm','viol']
GAMING_SETS = ['dice','dragonchess','playing_cards','three_dragon_ante']


def selection(options, count, page, **constraints):
    return {'options': sorted(options), 'count': count, 'distinct': True,
            'source': {'lang': 'en', 'pages': [page]}, **constraints}


def spells(entities, classes, level, ritual=False):
    return sorted(ref for ref, entity in entities.items()
                  if entity['type']=='spell' and entity['data']['level']==level
                  and (bool(entity['data']['classes']) if classes is None else bool(set(classes) & set(entity['data']['classes'])))
                  and (not ritual or entity['data']['ritual']))


def package(items, gp, **extra):
    return {'items': [{'ref':'equipment/'+slug, 'quantity':qty} for slug, qty in items.items()],
            'currency_cp': gp*100, **extra}


def generate_creation(entities):
    tools = sorted(ref for ref,e in entities.items() if e['type']=='equipment' and e['data']['category']=='tool'
                   and ref not in ('equipment/musical-instrument','equipment/gaming-set'))
    artisan = sorted(ref for ref in tools if entities[ref]['data'].get('tool_category')=='artisan')
    origin_feats = sorted(ref for ref,e in entities.items() if e['type']=='feat' and e['data']['category']=='origin')
    styles = sorted(ref for ref,e in entities.items() if e['type']=='feat' and e['data']['category']=='fighting_style')
    result = {
      'scope': {'level':1, 'single_class':True, 'srd_only':True},
      'skills': SKILLS, 'tools': tools,
      'languages': {'granted':['common'], 'choose':selection(STANDARD_LANGUAGES,2,20),
                    'standard': ['common',*STANDARD_LANGUAGES], 'rare':RARE_LANGUAGES,
                    'roll':{'die_sides':12,'results':dict(zip(map(str,range(1,13)),
                       ['common_sign_language','draconic','dwarvish','dwarvish','elvish','elvish',
                        'giant','gnomish','goblin','halfling','halfling','orc']))},
                    'dialects': {'primordial':['aquan','auran','ignan','terran']}},
      'abilities': {'methods':['standard_array','point_buy','rolled'],
                    'rolled': {'sets':6,'dice_per_set':4,'die_sides':6,'keep_highest':3,
                               'assignment':'permutation', 'authority':'server', 'source':{'lang':'en','pages':[21]}},
                    'background_increases': {'patterns':[[2,1],[1,1,1]],'distinct_abilities':True,'maximum':20,
                                             'source':{'lang':'en','pages':[21,83]}}},
      'classes':{}, 'backgrounds':{}, 'species':{}, 'feats':{},
      'equipment_variants': {
          'equipment/musical-instrument':selection(INSTRUMENTS,1,94),
          'equipment/gaming-set':selection(GAMING_SETS,1,94),
          'equipment/holy-symbol':selection(['amulet','emblem','reliquary'],1,97),
          'equipment/arcane-focus':selection(['crystal','orb','rod','quarterstaff','wand'],1,96),
          'equipment/druidic-focus':selection(['sprig_of_mistletoe','quarterstaff','yew_wand'],1,97),
      },
    }
    for name,page in CLASS_PAGES.items():
        cls=entities['class/'+name]['data']; row=cls['progression'][0]
        equipment={chr(65+i):package(items,gp) for i,(gp,items) in enumerate(CLASS_PACKAGES[name][1])}
        equipment[chr(65+len(equipment))]=package({},CLASS_PACKAGES[name][0])
        choices={}
        if name=='bard': choices['tools']=selection(INSTRUMENTS,3,page,kind='musical_instrument')
        if name=='monk': choices['tools']=selection(artisan+INSTRUMENTS,1,page)
        cls_spells={'cantrips':selection(spells(entities,[name],0),row['columns'].get('cantrips',0),page),
                    'prepared':selection(spells(entities,[name],1),row['columns'].get('prepared_spells',0),page),
                    'always_prepared':[]}
        if name=='wizard':
            cls_spells['spellbook']=selection(spells(entities,[name],1),6,78)
            cls_spells['prepared']['subset_of']='spellbook'
        if name=='ranger': cls_spells['always_prepared']=['spell/hunters-mark']
        if name=='druid': cls_spells['always_prepared']=['spell/speak-with-animals']
        cls_spells['prepared']['options']=[ref for ref in cls_spells['prepared']['options']
                                         if ref not in cls_spells['always_prepared']]
        if name=='cleric':
            choices['divine_order']=selection(['protector','thaumaturge'],1,37)
            cls_spells['cantrips']['count_by_choice']={'divine_order':{'protector':3,'thaumaturge':4}}
        if name=='druid':
            choices['primal_order']=selection(['magician','warden'],1,42)
            cls_spells['cantrips']['count_by_choice']={'primal_order':{'magician':3,'warden':2}}
        if name=='fighter': choices['fighting_style']=selection(styles,1,47)
        if name=='rogue':
            choices['expertise']=selection(SKILLS,2,61,subset_of='skill_proficiencies')
            choices['language']=selection(['common',*STANDARD_LANGUAGES,*RARE_LANGUAGES],1,62,exclude_granted=True)
        if name=='warlock':
            choices['invocation']=selection(['armor_of_shadows','eldritch_mind','pact_of_the_blade','pact_of_the_chain','pact_of_the_tome'],1,72)
            choices['tome_cantrips']=selection(spells(entities,None,0),3,74,requires={'invocation':'pact_of_the_tome'},exclude_prepared=True)
            choices['tome_rituals']=selection(spells(entities,None,1,True),2,74,requires={'invocation':'pact_of_the_tome'},exclude_prepared=True)
        mastery={'barbarian':2,'fighter':3,'paladin':2,'ranger':2,'rogue':2}.get(name)
        if mastery:
            weapons=[]
            for ref,e in entities.items():
                d=e['data']
                if e['type']!='equipment' or d['category']!='weapon': continue
                if name=='barbarian' and d.get('weapon_type')!='melee': continue
                if name=='rogue' and d['weapon_category']!='simple' and not {p['key'] for p in d.get('properties',[])} & {'finesse','light'}: continue
                weapons.append(ref)
            choices['weapon_mastery']=selection(weapons,mastery,page)
        skills=cls['skill_proficiencies']
        result['classes']['class/'+name]={
            'skills':selection(skills['options'] if skills['options'] is not None else SKILLS,skills['choose'],page),
            'choices':choices,'spells':cls_spells,'equipment':equipment,
            'source':{'lang':'en','pages':[page]},
            'granted_languages': ['druidic'] if name=='druid' else ['thieves_cant'] if name=='rogue' else [],
            'granted_tools': ['equipment/herbalism-kit'] if name=='druid' else ['equipment/thieves-tools'] if name=='rogue' else [],
        }
    result['classes']['class/cleric']['choice_grants']={'divine_order':{
        'protector':{'armor_training':['heavy'],'weapon_proficiencies':['martial']},
        'thaumaturge':{'extra_cantrips':1,'skill_check_bonus':{'skills':['arcana','religion'],'ability_modifier':'wisdom','minimum':1}}}}
    result['classes']['class/druid']['choice_grants']={'primal_order':{
        'warden':{'armor_training':['medium'],'weapon_proficiencies':['martial']},
        'magician':{'extra_cantrips':1,'skill_check_bonus':{'skills':['arcana','nature'],'ability_modifier':'wisdom','minimum':1}}}}
    result['classes']['class/warlock']['choice_grants']={'invocation':{
        'armor_of_shadows':{'granted_spells':['spell/mage-armor'],'spell_slots_required':False},
        'pact_of_the_chain':{'granted_spells':['spell/find-familiar'],'spell_slots_required':False}}}
    # Package-dependent choices are separate from proficiency choices.
    for pack in result['classes']['class/wizard']['equipment'].values():
        pack['feature_items']=[{'id':'spellbook','quantity':1,'granted_by':'class/wizard','source':{'lang':'en','pages':[78]}}]
    result['classes']['class/bard']['equipment']['A']['choices']={'instrument':selection(INSTRUMENTS,1,31)}
    result['classes']['class/monk']['equipment']['A']['bindings']={'tool':'choices.tools'}
    for name,variant in [('druid','quarterstaff'),('ranger','sprig_of_mistletoe'),('sorcerer','crystal'),('warlock','orb'),('wizard','quarterstaff')]:
        result['classes']['class/'+name]['equipment']['A']['variants']={
            ('equipment/druidic-focus' if name in ('druid','ranger') else 'equipment/arcane-focus'):variant}
    for name,(gp,items) in BACKGROUND_PACKAGES.items():
        bg=entities['background/'+name]['data']
        choices={}
        if name=='soldier': choices['tool']=selection(GAMING_SETS,1,83)
        result['backgrounds']['background/'+name]={
            'ability_options':bg['ability_scores'],'skills':bg['skill_proficiencies'],
            'feat': {'ref':bg['feat'], **({'spell_list':'cleric' if name=='acolyte' else 'wizard'} if name in ('acolyte','sage') else {})},
            'tools':[] if name=='soldier' else ['equipment/thieves-tools' if name=='criminal' else 'equipment/calligraphers-supplies'],
            'choices':choices,'equipment':{'A':package(items,gp),'B':package({},50)},'source':{'lang':'en','pages':[83]},
        }
    result['backgrounds']['background/soldier']['equipment']['A']['bindings']={'gaming_set':'choices.tool'}
    for ref,e in entities.items():
        if e['type']=='species': result['species'][ref]={'sizes':e['data']['size'],'choices':{},'granted_spells':[]}
    result['species']['species/dragonborn']['choices']['ancestry']=selection(['black','blue','brass','bronze','copper','gold','green','red','silver','white'],1,84)
    result['species']['species/elf']['choices']={
        'lineage':selection(['drow','high_elf','wood_elf'],1,85),
        'spellcasting_ability':selection(CASTING_ABILITIES,1,85),
        'keen_senses':selection(['insight','perception','survival'],1,85)}
    result['species']['species/elf']['spells_by_choice']={'lineage':{'drow':['spell/dancing-lights'],'high_elf':['spell/prestidigitation'],'wood_elf':['spell/druidcraft']}}
    result['species']['species/elf']['choice_grants']={'lineage':{'drow':{'darkvision_ft':120},'wood_elf':{'speed_ft':35},'high_elf':{}}}
    result['species']['species/gnome']['choices']={'lineage':selection(['forest','rock'],1,85),'spellcasting_ability':selection(CASTING_ABILITIES,1,85)}
    result['species']['species/gnome']['spells_by_choice']={'lineage':{'forest':['spell/minor-illusion','spell/speak-with-animals'],'rock':['spell/mending','spell/prestidigitation']}}
    result['species']['species/goliath']['choices']['ancestry']=selection(['cloud','fire','frost','hill','stone','storm'],1,85)
    result['species']['species/human']['choices']={'skill':selection(SKILLS,1,86),'origin_feat':selection(origin_feats,1,86)}
    result['species']['species/tiefling']['choices']={'legacy':selection(['abyssal','chthonic','infernal'],1,86),'spellcasting_ability':selection(CASTING_ABILITIES,1,86)}
    result['species']['species/dragonborn']['damage_by_ancestry']=dict(zip(
        ['black','blue','brass','bronze','copper','gold','green','red','silver','white'],
        ['acid','lightning','fire','lightning','acid','fire','poison','fire','cold','cold']))
    result['species']['species/tiefling']['resistance_by_legacy']={'abyssal':'poison','chthonic':'necrotic','infernal':'fire'}
    result['species']['species/tiefling']['granted_spells']=['spell/thaumaturgy']
    result['species']['species/tiefling']['spells_by_choice']={'legacy':{'abyssal':['spell/poison-spray'],'chthonic':['spell/chill-touch'],'infernal':['spell/fire-bolt']}}
    for ref in origin_feats:
        result['feats'][ref]={'repeatable':entities[ref]['data']['repeatable'],'choices':{},'source':{'lang':'en','pages':[87]}}
    result['feats']['feat/magic-initiate'].update({
        'repeat_distinct_by':'spell_list', 'choices':{
        'spell_list':selection(['cleric','druid','wizard'],1,87),
        'spellcasting_ability':selection(CASTING_ABILITIES,1,87)},
        'spells_by_list':{name:{'cantrips':selection(spells(entities,[name],0),2,87),
                               'prepared':selection(spells(entities,[name],1),1,87)} for name in ['cleric','druid','wizard']}})
    result['feats']['feat/skilled']['choices']['proficiencies']=selection(SKILLS+tools+INSTRUMENTS+GAMING_SETS,3,87)
    for ref in ('class/cleric','class/paladin'):
        result['classes'][ref]['equipment']['A']['choices']={'holy_symbol':result['equipment_variants']['equipment/holy-symbol']}
    result['backgrounds']['background/acolyte']['equipment']['A']['choices']={'holy_symbol':result['equipment_variants']['equipment/holy-symbol']}
    result['purchase_options']={}
    for ref,e in entities.items():
        data=e['data']
        if e['type']=='equipment' and data.get('cost') is not None:
            result['purchase_options'][ref]={'cost_cp':data['cost']['cp'],
                'quantity_per_unit':data.get('amount',1) if data['category']=='ammunition' else 1}
    for ref,prices in {
        'equipment/musical-instrument':dict(zip(INSTRUMENTS,[3000,600,2500,200,300,3500,3000,1200,200,3000])),
        'equipment/gaming-set':dict(zip(GAMING_SETS,[10,100,50,100])),
        'equipment/holy-symbol':dict.fromkeys(['amulet','emblem','reliquary'],500),
        'equipment/arcane-focus':dict(zip(['crystal','orb','rod','quarterstaff','wand'],[1000,2000,1000,500,1000])),
        'equipment/druidic-focus':dict(zip(['sprig_of_mistletoe','quarterstaff','yew_wand'],[100,500,1000])),
    }.items():
        for variant,price in prices.items():
            result['purchase_options'][ref+'#'+variant]={'cost_cp':price,'quantity_per_unit':1}
    # Every entity reference is checked before publication, including nested grants.
    def check(value):
        if isinstance(value,dict):
            for key,item in value.items():
                check(key); check(item)
        elif isinstance(value,list):
            for item in value: check(item)
        elif isinstance(value,str) and value.startswith(('class/','species/','background/','feat/','equipment/','spell/')):
            if value.split('#',1)[0] not in entities: raise ValueError('Unresolved creation reference: '+value)
    check(result)
    return deepcopy(result)
