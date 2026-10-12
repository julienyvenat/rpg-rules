"""Reviewed SRD 5.2.1 game counters; declarative data, never combat execution."""
from copy import deepcopy


def source(*pages):
    return {'lang': 'en', 'pages': list(pages)}


def generate_game_state(entities, version='1.3.1'):
    result = {
        'schema_version': '1',
        'scope': {
            'counter_tracking': True, 'combat_effect_execution': False,
            'complete_resource_coverage': False,
            'supported_operations': ['rest', 'spend_hit_die', 'exhaustion', 'spend_resource'],
            'unsupported_operations': [
                'spell_effects', 'item_effects', 'resource_conversion', 'initiative_recovery',
                'arcane_recovery', 'magical_cunning', 'sorcerous_restoration',
                'created_spell_slots', 'reduced_hp_or_abilities', 'rest_duration_overrides',
                'hazard_exhaustion_without_cause_tracking', 'automatic_condition_removal',
            ],
            'unsupported_sources': ['species_resource_effects', 'feat_resource_effects',
                                    'subclass_resource_effects', 'invocation_resource_effects'],
            'unknown_resources': 'reject', 'unknown_effects': 'reject',
            'trusted_context': ['rest_timestamps', 'rest_activity', 'interruptions',
                                'initial_hp', 'hit_die_rolls', 'exhaustion_causes'],
            'persistence_responsibility': ['idempotency', 'event_history', 'server_randomness',
                                         'rest_completion_once', 'progression_reconciliation'],
        },
        'rests': {
            'short': {'source': source(187), 'duration_seconds': 3600, 'minimum_initial_hp': 1,
                      'activity': 'light_only',
                      'interruptions': ['initiative', 'noncantrip_spell', 'damage'],
                      'interrupted_benefits': False,
                      'recovery': {'hp': 'hit_dice_only', 'hit_dice': 'none', 'hp_temp': 'preserve',
                                   'spell_slots': 'none', 'pact_slots': 'all', 'exhaustion': 0}},
            'long': {'source': source(18,185), 'duration_seconds': 28800,
                     'minimum_initial_hp': 1, 'minimum_sleep_seconds': 21600,
                     'maximum_light_activity_seconds': 7200,
                     'minimum_since_previous_end_seconds': 57600,
                     'interruptions': ['initiative', 'noncantrip_spell', 'damage', 'physical_exertion_hour'],
                     'resume_extra_seconds_per_interruption': 3600,
                     'interrupted_short_rest_minimum_seconds': 3600,
                     'recovery': {'hp': 'maximum', 'hit_dice': 'all', 'hp_temp': 'expire',
                                  'spell_slots': 'all', 'pact_slots': 'all', 'exhaustion': 1,
                                  'reduced_hp_maximum': 'normal', 'reduced_abilities': 'normal'}},
        },
        'hit_dice': {'source': source(23,185,187), 'pools': 'by_die_faces',
                     'roll_source': 'server_only', 'modifier': 'constitution',
                     'minimum_healing_per_die': 1, 'hp_cap': 'maximum',
                     'choice': 'one_die_then_optional_next', 'spend_requires': 'completed_short_rest',
                     'long_recovery': 'all'},
        'exhaustion': {'source': source(181,185,187), 'minimum': 0, 'maximum': 6,
                       'condition_ref': 'condition/exhaustion', 'death_level': 6,
                       'd20_penalty_per_level': 2, 'speed_penalty_feet_per_level': 5,
                       'condition_ends_at': 0, 'long_rest_reduction': 1,
                       'blocked_causes': ['dehydration', 'malnutrition'],
                       'short_rest_overrides': [{'class_ref': 'class/ranger',
                                                'minimum_class_level': 10, 'reduction': 1,
                                                'source': source(59)}]},
        'resources': {},
    }
    resources = result['resources']

    def add(cls, key, level, maximum, pages, short=None, short_level=None, cost=1, preconditions=()):
        ref = 'class/'+cls
        resource_id = ref+'/'+key
        resources[resource_id] = {
            'class_ref': ref, 'feature_id': key, 'minimum_class_level': level,
            'maximum': maximum, 'source': source(*pages),
            'cost': {'kind': 'fixed' if cost == 1 else 'declared_amount', 'minimum': 1},
            'preconditions': list(preconditions),
            'recharge': {'long': {'amount': 'all'}},
            'effect_execution': False,
        }
        if short is not None:
            resources[resource_id]['recharge']['short'] = {
                'amount': short, 'minimum_class_level': short_level or level}

    def table(cls, col):
        return {'kind': 'table', 'by_class_level': {
            str(row['level']): row['columns'][col]
            for row in entities['class/'+cls]['data']['progression']
            if row['columns'][col] is not None}}

    def fixed(n): return {'kind': 'constant', 'value': n}
    def ability(name): return {'kind': 'ability_modifier', 'ability': name, 'minimum': 1}
    add('barbarian', 'rage', 1, table('barbarian','rages'), [28], 1,
        preconditions=['not_heavy_armor'])
    add('bard', 'bardic_inspiration', 1, ability('charisma'), [31,32], 'all', 5)
    add('cleric', 'channel_divinity', 2, table('cleric','channel_divinity'), [36,37], 1)
    add('druid', 'wild_shape', 2, table('druid','wild_shape'), [41,42], 1)
    add('fighter', 'second_wind', 1, table('fighter','second_wind'), [47,48], 1)
    add('fighter', 'action_surge', 2, {'kind':'table', 'by_class_level':{
        str(level): 1 if level < 17 else 2 for level in range(2,21)}}, [48], 'all',
        preconditions=['once_per_turn', 'not_magic_action'])
    add('monk', 'focus_points', 2, table('monk','focus_points'), [50], 'all', cost=0)
    add('paladin', 'lay_on_hands', 1, {'kind':'class_level_multiple','multiplier':5}, [53,54], cost=0)
    add('paladin', 'channel_divinity', 3, table('paladin','channel_divinity'), [53,54], 1)
    add('ranger', 'favored_enemy', 1, table('ranger','favored_enemy'), [57] if version == '1.3.0' else [58],
        preconditions=['hunters_mark_only'])
    add('ranger', 'tireless', 10, ability('wisdom'), [59])
    add('ranger', 'natures_veil', 14, ability('wisdom'), [59])
    add('sorcerer', 'innate_sorcery', 1, fixed(2), [65,66])
    add('sorcerer', 'sorcery_points', 2, table('sorcerer','sorcery_points'), [65,66], cost=0)
    for spell_level, class_level in ((6,11),(7,13),(8,15),(9,17)):
        add('warlock', 'mystic_arcanum_'+str(spell_level), class_level, fixed(1), [72],
            preconditions=['selected_arcanum_only'])
    # Keep data independent of the mutable source entity objects.
    return deepcopy(result)
