"""Outils de montée de niveau du moteur (CDC XP et montée de niveau, lot 2 : XP-9, XP-10)."""
from copy import deepcopy
from pathlib import Path

import pytest

from rpg_rules.core.level_up import check_level_up, level_up_options
from rpg_rules.core.progression_transition import validate_level_transition
from rpg_rules.ingest.mechanics import generate
from .test_core_api import BASE, EDITION, client, repo, service_db
from .test_progression_mechanics import _selection, _spell_groups, abilities, fighter_state, transition_rules


def catalog(repo, lang='fr'):
    return repo.character_mechanics(EDITION, lang)['data']


def at_level(rules, entities, state, levels, choose=None):
    """Monte ``state`` de ``levels`` niveaux avec les choix par défaut publiés par le moteur."""
    for _ in range(levels):
        options = level_up_options(rules, entities, {}, state, state['class_levels'][-1])
        selections = {field['name']: field['selected'] for field in options['fields']}
        selections.update((choose or {}).get(options['class_level'], {}))
        result = check_level_up(rules, entities, state, state['class_levels'][-1], selections, complete=True)
        assert result['valid'], (options['class_level'], result['errors'])
        state = validate_level_transition(rules, entities, state, result['change'])
    return state


def level_one(rules, entities, ref):
    domains = rules['progression_choices']
    initial = rules['creation']['classes'][ref]
    skills = list(dict.fromkeys(initial['skills']['options'][:initial['skills']['count']] + ['arcana', 'history']))
    choices = {key: _selection(choice, {'skill_proficiencies': skills, 'granted': ['common']})
               for key, choice in initial['choices'].items() if 'requires' not in choice}
    if ref == 'class/cleric': choices['divine_order'] = ['protector']
    if ref == 'class/druid': choices['primal_order'] = ['warden']
    classrule = domains['classes'][ref]
    spells = _spell_groups(domains, entities, ref, 1, None, choices,
                           classrule['spells_by_class_level']['1']['always_prepared']) if classrule['spells_by_class_level'] else {}
    cls = {'choices': choices, 'spells': spells, 'additional': {}, 'subclass_choices': {}}
    if 'weapon_mastery' in choices: cls['weapon_mastery'] = choices['weapon_mastery']
    if ref == 'class/warlock': cls.update(invocations=[{'ref': 'armor_of_shadows', 'choices': {}}], invocation_feats=[])
    return {'class_levels': [ref], 'abilities': abilities(), 'subclasses': {}, 'classes': {ref: cls}, 'feats': [],
            'skill_proficiencies': skills, 'expertise': choices.get('expertise', [])[:],
            'languages': ['common'], 'species_ref': 'species/human', 'origin_spells': []}


def test_options_show_what_the_level_brings_in_the_player_language(repo):
    data = catalog(repo)
    rules, entities = data['mechanics']['rules'], data['mechanics']['entities']
    state = at_level(rules, entities, fighter_state(), 2, {3: {'subclass_ref': 'subclass/champion'}})
    options = level_up_options(rules, entities, data['labels'], state, 'class/fighter', lang='fr', repo=repo)
    assert (options['level'], options['class_level']) == (4, 4)
    assert options['gains']['features'][0]['id'] == 'ability-score-improvement'
    assert options['gains']['features'][0]['name'] == 'Amélioration de caractéristique'
    assert options['gains']['features'][0]['text']
    assert options['gains']['proficiency_bonus'] == 2
    # Guerrier d10, Constitution 13 : moyenne 6 + 1, lancer de 1 + 1 à 10 + 1.
    assert options['gains']['hit_points'] == {'die': 10, 'fixed': 6, 'constitution_modifier': 1,
                                              'minimum_per_level': 1, 'average': 7, 'roll': {'minimum': 2, 'maximum': 11}}
    steps = {field['name']: field['step'] for field in options['fields']}
    assert steps['feat.ref'] == 'feat' and steps['weapon_mastery'] == 'features'
    feat = next(field for field in options['fields'] if field['name'] == 'feat.ref')
    assert 'feat/ability-score-improvement' in feat['options'] and 'feat/boon-of-fate' not in feat['options']


def test_subclass_at_the_right_level_and_its_features(repo):
    data = catalog(repo, 'en')
    rules, entities = data['mechanics']['rules'], data['mechanics']['entities']
    state = at_level(rules, entities, fighter_state(), 1)
    options = level_up_options(rules, entities, data['labels'], state, 'class/fighter', lang='en', repo=repo,
                               selections={'subclass_ref': 'subclass/champion'})
    subclass = next(field for field in options['fields'] if field['name'] == 'subclass_ref')
    assert subclass['step'] == 'subclass' and subclass['options'] == ['subclass/champion']
    assert [f['name'] for f in options['gains']['subclass_features']] == ['Improved Critical', 'Remarkable Athlete']
    later = level_up_options(rules, entities, {}, at_level(rules, entities, state, 1, {3: {'subclass_ref': 'subclass/champion'}}),
                             'class/fighter')
    assert 'subclass_ref' not in {field['name'] for field in later['fields']}


def test_check_refuses_choices_forbidden_by_the_rules(transition_rules):
    rules, entities = transition_rules
    state = at_level(rules, entities, fighter_state(), 2, {3: {'subclass_ref': 'subclass/champion'}})
    refused = [({'feat.ref': 'feat/boon-of-fate'}, 'feat.ref', 'not_allowed'),
               ({'feat.ref': 'feat/ability-score-improvement', 'feat.increases.strength': 3}, 'feat.increases.strength', 'out_of_range'),
               ({'weapon_mastery': ['equipment/longsword']}, 'weapon_mastery', 'count'),
               ({'weapon_mastery': ['equipment/longsword', 'equipment/shortsword', 'equipment/spear', 'equipment/not-real']},
                'weapon_mastery', 'not_allowed'),
               ({'spells.cantrips': ['spell/fire-bolt']}, 'spells.cantrips', 'unknown_field')]
    for selections, name, code in refused:
        result = check_level_up(rules, entities, state, 'class/fighter', selections)
        assert not result['valid'] and {'field': name, 'code': code} in [
            {k: e[k] for k in ('field', 'code')} for e in result['errors']], (selections, result)
    assert check_level_up(rules, entities, state, 'class/fighter', {'feat.ref': 'feat/grappler'})['valid']
    # Le don lutteur demande Force ou Dextérité 13 : la vérification complète passe par le validateur du moteur.
    weak = deepcopy(state) | {'abilities': abilities(strength=8, dexterity=8)}
    options = level_up_options(rules, entities, {}, weak, 'class/fighter', selections={'feat.ref': 'feat/grappler'})
    selections = {field['name']: field['selected'] for field in options['fields']}
    result = check_level_up(rules, entities, weak, 'class/fighter', selections, complete=True)
    assert not result['valid'] and result['errors'][0]['code'] == 'rules'
    assert check_level_up(rules, entities, state, 'class/fighter', {}, complete=True)['errors'][0]['code'] == 'missing'
    with pytest.raises(ValueError):
        check_level_up(rules, entities, state, 'class/not-real', {})


def test_ability_score_improvement_raises_the_score(transition_rules):
    rules, entities = transition_rules
    state = at_level(rules, entities, fighter_state(), 2, {3: {'subclass_ref': 'subclass/champion'}})
    options = level_up_options(rules, entities, {}, state, 'class/fighter',
                               selections={'feat.ref': 'feat/ability-score-improvement'})
    selections = {field['name']: field['selected'] for field in options['fields']}
    selections.update({'feat.increases.strength': 1, 'feat.increases.constitution': 1}
                      | {name: 0 for name in selections if name.startswith('feat.increases.')
                         and name not in ('feat.increases.strength', 'feat.increases.constitution')})
    result = check_level_up(rules, entities, state, 'class/fighter', selections, complete=True)
    assert result['valid'], result['errors']
    assert result['change']['feat'] == {'ref': 'feat/ability-score-improvement', 'choices': {}, 'spells': {},
                                        'increases': {'strength': 1, 'constitution': 1}}
    # Constitution 14 rétroactive : 10 + 3 × 6 + 4 × 2.
    assert result['summary']['hit_points'] == 36
    after = validate_level_transition(rules, entities, state, result['change'])
    assert after['abilities']['strength'] == 14 and after['abilities']['constitution'] == 14


def test_hit_points_average_or_roll(transition_rules):
    rules, entities = transition_rules
    state = fighter_state()
    request = {'class_ref': 'class/fighter', 'choices': {}, 'weapon_mastery': state['classes']['class/fighter']['weapon_mastery']}
    average = validate_level_transition(rules, entities, state, request)
    assert average['summary']['hit_points'] == 11 + 7 and 'hit_point_rolls' not in average
    assert validate_level_transition(rules, entities, state, request | {'hit_points': {'method': 'average'}}) == average
    rolled = validate_level_transition(rules, entities, state, request | {'hit_points': {'method': 'roll', 'roll': 3}})
    assert rolled['summary']['hit_points'] == 11 + 4 and rolled['hit_point_rolls'] == {'1': 3}
    # Le lancer reste acquis aux niveaux suivants ; la Constitution reste rétroactive.
    third = validate_level_transition(rules, entities, rolled, request | {'subclass_ref': 'subclass/champion'})
    assert third['summary']['hit_points'] == 11 + 4 + 7 and third['hit_point_rolls'] == {'1': 3}
    low = validate_level_transition(rules, entities, state | {'abilities': abilities(constitution=3)},
                                    request | {'hit_points': {'method': 'roll', 'roll': 1}})
    assert low['summary']['hit_points'] == 10 - 4 + 1  # au moins 1 PV par niveau
    for bad in ({'method': 'roll', 'roll': 11}, {'method': 'roll', 'roll': 0}, {'method': 'roll', 'roll': True},
                {'method': 'roll'}, {'method': 'average', 'roll': 3}, {'method': 'max'}, 'roll'):
        with pytest.raises(ValueError):
            validate_level_transition(rules, entities, state, request | {'hit_points': bad})
    result = check_level_up(rules, entities, state, 'class/fighter',
                            {'weapon_mastery': request['weapon_mastery']}, complete=True,
                            hit_points={'method': 'roll', 'roll': 12})
    assert not result['valid'] and result['errors'][0]['field'] == 'hit_points'


def test_every_class_levels_up_with_the_published_choices(transition_rules):
    rules, entities = transition_rules
    for ref in rules['progression_choices']['classes']:
        state = level_one(rules, entities, ref)
        subclass = rules['progression']['classes'][ref]['subclasses'][0]
        state = at_level(rules, entities, state, 7, {3: {'subclass_ref': subclass}})
        assert state['summary']['total_level'] == 8 and state['subclasses'][ref] == subclass, ref


def test_rest_and_mcp(client):
    state = fighter_state()
    body = {'state': state, 'class_ref': 'class/fighter'}
    response = client.post(BASE + '/level-up/options', json=body, params={'lang': 'fr'})
    assert response.status_code == 200, response.text
    options = response.json()['data']
    assert options['class_level'] == 2 and options['gains']['hit_points']['die'] == 10
    assert response.json()['data']['provenance']['version'] == client.get(BASE + '/character-mechanics').json()['data']['version']
    selections = {field['name']: field['selected'] for field in options['fields']}
    checked = client.post(BASE + '/level-up/check', json=body | {'selections': selections, 'complete': True,
                                                               'hit_points': {'method': 'roll', 'roll': 5}})
    assert checked.status_code == 200 and checked.json()['data']['valid'], checked.text
    assert checked.json()['data']['change']['hit_points'] == {'method': 'roll', 'roll': 5}
    assert checked.json()['data']['summary']['hit_points'] == 11 + 6
    refused = client.post(BASE + '/level-up/check', json=body | {'selections': {'weapon_mastery': ['x']}})
    assert refused.status_code == 200 and refused.json()['data']['valid'] is False
    assert client.post(BASE + '/level-up/options', json={'state': {}, 'class_ref': 'class/fighter'}).status_code == 422
    assert client.post(BASE + '/level-up/options', json=body, params={'version': '1.1.0'}).status_code == 422


def test_mcp_tools_share_the_rest_checks(client):
    import asyncio
    server = client.app.state.mcp

    async def call():
        options = await server.call_tool('get_level_up_options', {'state': fighter_state(), 'class_ref': 'class/fighter',
                                                                  'lang': 'fr'})
        assert not options.is_error
        data = options.structured_content['data']
        selections = {field['name']: field['selected'] for field in data['fields']}
        checked = await server.call_tool('check_level_up', {'state': fighter_state(), 'class_ref': 'class/fighter',
                                                            'selections': selections, 'complete': True,
                                                            'hit_points': {'method': 'average'}})
        assert checked.structured_content['data']['valid']
        bad = await server.call_tool('get_level_up_options', {'state': {}, 'class_ref': 'class/fighter'})
        assert bad.is_error
    asyncio.run(call())
