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
