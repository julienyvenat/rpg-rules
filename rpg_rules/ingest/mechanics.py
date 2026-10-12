"""Offline generator from the validated SRD entities plus reviewed explicit rules."""
import json
from pathlib import Path
from copy import deepcopy

CURRENT_VERSION='1.3.1'

from jsonschema import Draft202012Validator
from rpg_rules.core.mechanics import KINDS, canonical, content_hash, validate_catalog, EDITION
from rpg_rules.core.models import load_edition
from .schemas import SCHEMAS
from .sources import SOURCES

SPELLCASTING={
 'bard':'charisma','cleric':'wisdom','druid':'wisdom','paladin':'charisma','ranger':'wisdom',
 'sorcerer':'charisma','warlock':'charisma','wizard':'intelligence',
}

# Declarative parameters, manually checked against the cited SRD pages.
RULES={
 'abilities': ['strength','dexterity','constitution','intelligence','wisdom','charisma'],
 'ability_modifiers': {str(i):(i-10)//2 for i in range(1,31)},
 'standard_array': [15,14,13,12,10,8],
 'point_buy': {'budget':27,'costs':{'8':0,'9':1,'10':2,'11':3,'12':4,'13':5,'14':7,'15':9}},
 'proficiency_by_level': {str(i):2+(i-1)//4 for i in range(1,21)},
 'hp': {'level_one':'maximum_die_plus_constitution','later_fixed':'half_die_plus_one',
        'minimum_per_level':1,'constitution_retroactive':True},
 'armor': {'unarmored':{'base':10,'abilities':['dexterity'],'shield':True},
           'barbarian':{'base':10,'abilities':['dexterity','constitution'],'shield':True},
           'monk':{'base':10,'abilities':['dexterity','wisdom'],'shield':False},
           'draconic_sorcery':{'base':10,'abilities':['dexterity','charisma'],'shield':True}},
 'spellcasting':{'save_dc_base':8,'attack_base':0,'class_ability':SPELLCASTING},
 'carry': {'pounds_per_strength':15,'push_drag_lift_multiplier':2,'small_medium_size_multiplier':1},
 'species_effects': {'species/dwarf':{'hp_per_level':1},'species/goliath':{'carry_multiplier':2},
                     'species/human':{'extra_origin_feats':1,'extra_skills':1}},
 'class_effects': {'class/barbarian':{'capstone_level':20,'increase':4,'abilities':['strength','constitution'],'maximum':25},
                   'class/monk':{'capstone_level':20,'increase':4,'abilities':['dexterity','wisdom'],'maximum':25},
                   'class/bard':{'half_untrained_skill_proficiency_level':2,'initiative_half_proficiency':False}},
 'subclass_effects': {'subclass/draconic-sorcery':{'class_id':'class/sorcerer','minimum_level':3,
                                                 'hp_per_level':1,'armor_mode':'draconic_sorcery'}},
 'feat_effects': {'feat/alert':{'initiative_proficiency':True},'feat/defense':{'armor_bonus':1,'requires_armor':True},
                  'feat/ability-score-improvement':{'ability_points':2,'maximum':20},
                  'feat/grappler':{'ability_points':1,'abilities':['strength','dexterity'],'maximum':20},
                  'feat/archery':{'ranged_weapon_attack_bonus':2},'feat/skilled':{'proficiency_choices':3}},
 'provenance': [{'pages':[19,22,23],'purpose':'abilities, hit points, proficiency'},
                {'pages':[29,31,50,52,69],'purpose':'class and subclass effects'},
                {'pages':[84,85,86,87,92,176],'purpose':'species, feats, armor and carrying'}],
}

CAPABILITIES={
 'single_class_progression_1_20':True,'ability_modifiers':True,'armor_class':True,'initiative':True,
 'spell_attack_dc':True,'hit_points_fixed':True,'carrying_capacity':True,
 'class_resource_tables':True,'spell_reference_selection':True,'background_ability_choices':True,
 'multiclass':False,'arbitrary_feat_effects':False,'arbitrary_subclass_effects':False,
 'spell_effect_execution':False,'homebrew_mechanics':False,'complete_character_creation_validation':False,
}


def generate(edition_dir:Path,version=CURRENT_VERSION):
    loaded=load_edition(edition_dir)
    if loaded.edition.id!=EDITION:
        raise ValueError('No reviewed adapter for this edition')
    entities={}
    labels={}
    pages={}
    for entity in sorted(loaded.entities,key=lambda e:e.id):
        if entity.type not in KINDS:
            continue
        Draft202012Validator(SCHEMAS[entity.type]).validate(entity.data)
        entities[entity.id]={'type':entity.type,'data':entity.data}
        labels[entity.id]={lang:entity.name.get(lang) for lang in ('en','fr')}
        pages[entity.id]={lang:entity.page.get(lang) for lang in ('en','fr')}
        if entity.type=='class':
            rows=entity.data['progression']
            if [r['level'] for r in rows]!=list(range(1,21)) or any(r['proficiency_bonus']!=RULES['proficiency_by_level'][str(r['level'])] for r in rows):
                raise ValueError('Invalid progression')
    if len([e for e in entities.values() if e['type']=='class'])!=12:
        raise ValueError('Incomplete class catalogue')
    for section in ('species_effects','class_effects','subclass_effects','feat_effects'):
        if any(ref not in entities for ref in RULES[section]):
            raise ValueError('Unresolved mechanics reference')
    rules=deepcopy(RULES)
    capabilities=deepcopy(CAPABILITIES)
    if version!='1.0.0':
        from .creation import generate_creation
        rules['creation']=generate_creation(entities)
        capabilities.update({key:True for key in ('creation_languages','ability_score_generation',
            'starting_equipment_choices','spell_selection_level_one','origin_choices_level_one',
            'class_choices_level_one')})
    if tuple(map(int, version.split('.'))) >= (1, 2, 0):
        from .progression import generate_progression
        from .progression_choices import generate_progression_choices, generate_wild_shapes
        rules['progression'] = generate_progression(entities)
        rules['progression_choices'] = generate_progression_choices(entities, rules['progression'])
        all_entities = {entity.id: {'type': entity.type, 'data': entity.data} for entity in loaded.entities}
        rules['progression_choices']['classes']['class/druid']['wild_shapes'] = generate_wild_shapes(all_entities)
        capabilities.update({
            'multiclass': True, 'multiclass_progression_tables': True,
            'progression_choice_domains': True,
            'progression_transitions': rules['progression_choices']['scope']['complete_progression_choice_validation'],
        })
    if tuple(map(int, version.split('.'))) >= (1, 3, 0):
        from .game_state import generate_game_state
        rules['game_state'] = generate_game_state(entities, version)
        capabilities.update({'game_state_counters': True, 'rest_recovery': True,
                             'hit_dice_spending': True, 'exhaustion_levels': True,
                             'active_class_resources': True, 'complete_resource_coverage': False})
    catalog={'schema_version':'1','edition_id':EDITION,'version':version,'sha256':'0'*64,
             'source_hashes':{lang:SOURCES[lang]['sha256'] for lang in ('en','fr')},
             'capabilities':capabilities,'mechanics':{'rules':rules,'entities':entities},'labels':labels,'pages':pages}
    catalog['sha256']=content_hash(catalog)
    return validate_catalog(catalog,EDITION)


def write_snapshot(edition_dir:Path,version=CURRENT_VERSION, *, publish_archive=True):
    catalog=generate(edition_dir,version)
    archive=edition_dir/'character_mechanics_versions'
    archive.mkdir(exist_ok=True)
    # Verify all previously published supported versions before any write.
    # A new current version never silently regenerates an older archive.
    catalogs = {}
    for published in dict.fromkeys(('1.0.0', '1.1.0', *(['1.2.0'] if tuple(map(int, version.split('.'))) >= (1, 2, 0) else []), *(['1.3.0'] if tuple(map(int, version.split('.'))) >= (1, 3, 0) else []), version)):
        candidate = catalog if published == version else generate(edition_dir, published)
        version_path = archive / (published + '.json')
        if version_path.exists() and content_hash(json.loads(version_path.read_bytes())) != candidate['sha256']:
            raise ValueError('Published mechanics version changed')
        catalogs[published] = candidate
    path=edition_dir/'character_mechanics.json'
    if path.exists():
        from rpg_rules.core.mechanics import load_snapshot
        old=load_snapshot(path,EDITION)
        if old.version==version and old.sha256!=catalog['sha256']:
            raise ValueError('Bump the mechanics version before changing a published snapshot')
    for published, candidate in catalogs.items():
        version_path = archive / (published + '.json')
        if publish_archive and not version_path.exists():
            version_path.write_bytes(canonical(candidate) + b'\n')
    path.write_bytes(canonical(catalog)+b'\n')
    return {'version':version,'sha256':catalog['sha256'],'bytes':path.stat().st_size}
