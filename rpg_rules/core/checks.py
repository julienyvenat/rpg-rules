"""Revue explicite des tests de caractéristique : table compétence → caractéristique et total d'un d20.

La table vient du SRD 5.2.1 (Playing the Game › Ability Checks › Skills). Elle est
publiée avec une empreinte sha256 que rpg-characters épingle : toute modification
ici exige une nouvelle revue des deux côtés.
"""
import hashlib
import json

from .repository import NotFound

EDITION = 'dnd5e-srd-5.2.1'
SKILL_ABILITIES = {
    'acrobatics': 'dexterity', 'animal_handling': 'wisdom', 'arcana': 'intelligence',
    'athletics': 'strength', 'deception': 'charisma', 'history': 'intelligence',
    'insight': 'wisdom', 'intimidation': 'charisma', 'investigation': 'intelligence',
    'medicine': 'wisdom', 'nature': 'intelligence', 'perception': 'wisdom',
    'performance': 'charisma', 'persuasion': 'charisma', 'religion': 'intelligence',
    'sleight_of_hand': 'dexterity', 'stealth': 'dexterity', 'survival': 'wisdom',
}
LABELS = {
    'en': {'acrobatics': 'Acrobatics', 'animal_handling': 'Animal Handling', 'arcana': 'Arcana', 'athletics': 'Athletics',
           'deception': 'Deception', 'history': 'History', 'insight': 'Insight', 'intimidation': 'Intimidation',
           'investigation': 'Investigation', 'medicine': 'Medicine', 'nature': 'Nature', 'perception': 'Perception',
           'performance': 'Performance', 'persuasion': 'Persuasion', 'religion': 'Religion',
           'sleight_of_hand': 'Sleight of Hand', 'stealth': 'Stealth', 'survival': 'Survival'},
    'fr': {'acrobatics': 'Acrobaties', 'animal_handling': 'Dressage', 'arcana': 'Arcanes', 'athletics': 'Athlétisme',
           'deception': 'Tromperie', 'history': 'Histoire', 'insight': 'Intuition', 'intimidation': 'Intimidation',
           'investigation': 'Investigation', 'medicine': 'Médecine', 'nature': 'Nature', 'perception': 'Perception',
           'performance': 'Représentation', 'persuasion': 'Persuasion', 'religion': 'Religion',
           'sleight_of_hand': 'Escamotage', 'stealth': 'Discrétion', 'survival': 'Survie'},
}


def digest(skills=SKILL_ABILITIES, edition=EDITION):
    raw = json.dumps({'edition_id': edition, 'skills': skills}, sort_keys=True,
                     separators=(',', ':'), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def d20_test(natural, modifier):
    """Total d'un d20 : la face (tirée par le serveur ou saisie depuis un vrai dé) plus le modificateur."""
    if type(natural) is not int or not 1 <= natural <= 20 or type(modifier) is not int or abs(modifier) > 100:
        raise ValueError('Invalid d20 test')
    return {'natural': natural, 'modifier': modifier, 'total': natural + modifier,
            'crit': {20: 'crit', 1: 'fumble'}.get(natural)}


def check_rules(repo, edition, lang='en'):
    if lang not in ('en', 'fr'):
        raise ValueError('Unsupported language')
    repo.edition(edition)
    if edition != EDITION:
        raise NotFound('No reviewed check rules for this edition')
    data = {'edition_id': edition, 'skills': dict(SKILL_ABILITIES), 'labels': dict(LABELS[lang]),
            'sha256': digest(), 'source': {'section': 'Playing the Game › Ability Checks › Skills'}}
    return repo.bundle(data, edition, lang)
