"""Offline progression registry. Sources are printed EN SRD 5.2.1 pages.

Tables and grants are compiled from reviewed structured entities, never prose
at runtime. Persistent choices are validated by progression_transition; combat
effect execution is outside that validator's scope.
"""
from copy import deepcopy
from .creation import CLASS_PAGES, INSTRUMENTS, SKILLS, selection

PREREQUISITES = {
    'barbarian': ('all', ['strength']), 'bard': ('all', ['charisma']),
    'cleric': ('all', ['wisdom']), 'druid': ('all', ['wisdom']),
    'fighter': ('any', ['strength', 'dexterity']),
    'monk': ('all', ['dexterity', 'wisdom']),
    'paladin': ('all', ['strength', 'charisma']),
    'ranger': ('all', ['dexterity', 'wisdom']), 'rogue': ('all', ['dexterity']),
    'sorcerer': ('all', ['charisma']), 'warlock': ('all', ['charisma']),
    'wizard': ('all', ['intelligence']),
}
ARMOR = {
    'barbarian': ['shield'], 'bard': ['light'],
    'cleric': ['light', 'medium', 'shield'], 'druid': ['light', 'shield'],
    'fighter': ['light', 'medium', 'shield'], 'monk': [],
    'paladin': ['light', 'medium', 'shield'], 'ranger': ['light', 'medium', 'shield'],
    'rogue': ['light'], 'sorcerer': [], 'warlock': ['light'], 'wizard': [],
}
FULL_CASTERS = ['bard', 'cleric', 'druid', 'sorcerer', 'wizard']
HALF_CASTERS = ['paladin', 'ranger']
# Printed EN p26. Slots 1..9, zero denotes unavailable.
MULTICLASS_SLOTS = [
    [2,0,0,0,0,0,0,0,0], [3,0,0,0,0,0,0,0,0],
    [4,2,0,0,0,0,0,0,0], [4,3,0,0,0,0,0,0,0],
    [4,3,2,0,0,0,0,0,0], [4,3,3,0,0,0,0,0,0],
    [4,3,3,1,0,0,0,0,0], [4,3,3,2,0,0,0,0,0],
    [4,3,3,3,1,0,0,0,0], [4,3,3,3,2,0,0,0,0],
    [4,3,3,3,2,1,0,0,0], [4,3,3,3,2,1,0,0,0],
    [4,3,3,3,2,1,1,0,0], [4,3,3,3,2,1,1,0,0],
    [4,3,3,3,2,1,1,1,0], [4,3,3,3,2,1,1,1,0],
    [4,3,3,3,2,1,1,1,1], [4,3,3,3,3,1,1,1,1],
    [4,3,3,3,3,2,1,1,1], [4,3,3,3,3,2,2,1,1],
]


def generate_progression(entities):
    result = {
        'scope': {'minimum_level': 1, 'maximum_level': 20, 'srd_only': True,
                  'class_tables': True, 'choice_validation': True},
        'source': {'lang': 'en', 'pages': [23,24,25,26]},
        'hp': {'initial_character_level': 'maximum_die', 'subsequent_levels': 'half_die_plus_one',
               'constitution_retroactive': True, 'minimum_per_level': 1,
               'hit_dice': 'pool_by_die_faces'},
        'proficiency': 'total_character_level',
        'multiclass': {
            'prerequisites_apply_to': 'new_and_existing_classes',
            'equipment_granted': False, 'saving_throws_granted': False,
            'extra_attack_combination': 'maximum_not_sum',
            'armor_class_combination': 'choose_one_formula',
            'spellcasting': {
                'combine_when_at_least_spellcasting_classes': 2,
                'full_classes': ['class/'+name for name in FULL_CASTERS],
                'half_classes_round_up': ['class/'+name for name in HALF_CASTERS],
                'slots_by_caster_level': {str(i+1): row for i,row in enumerate(MULTICLASS_SLOTS)},
                'pact_magic': 'separate', 'pact_and_spellcasting_slots_cross_usable': True,
                'spells_prepared': 'individual_class_level',
                'spellcasting_ability': 'individual_class', 'cantrip_scaling': 'total_character_level',
            },
        },
        'classes': {}, 'subclasses': {},
    }
    for name, page in CLASS_PAGES.items():
        ref = 'class/'+name
        cls = entities[ref]['data']
        skills = cls['skill_proficiencies']
        choices = {}
        if name in ('bard', 'ranger', 'rogue'):
            choices['skill'] = selection(SKILLS if name=='bard' else skills['options'], 1, page)
        if name=='bard': choices['tool'] = selection(INSTRUMENTS, 1, page)
        operator, abilities = PREREQUISITES[name]
        result['classes'][ref] = {
            'source': {'lang': 'en', 'pages': [page]},
            'multiclass_prerequisite': {'operator': operator, 'abilities': abilities, 'minimum': 13},
            'multiclass_grants': {
                'armor_training': ARMOR[name],
                'weapon_proficiencies': ['martial'] if name in ('barbarian','fighter','paladin','ranger') else [],
                'tool_proficiencies': ['equipment/thieves-tools'] if name=='rogue' else [],
                'choices': choices,
            },
            'hit_die': cls['hit_die'],
            'levels': {str(row['level']): deepcopy(row) for row in cls['progression']},
            'subclasses': list(cls['subclasses']),
        }
    for ref,entity in entities.items():
        if entity['type']=='subclass':
            data = entity['data']
            result['subclasses'][ref] = {
                'class_ref': data['class_id'], 'minimum_class_level': 3,
                'features_by_level': {str(level): [feature['feature_id'] for feature in data['features']
                                                  if feature['level']==level]
                                      for level in range(1,21)},
            }
    return deepcopy(result)
