"""Barème d'XP et seuils de niveau (CDC XP et montée de niveau, lot 0).

Les deux tables viennent du SRD 5.2.1 : Character Creation › Level Advancement (Character
Advancement) et Monsters › Parts of a Stat Block › Experience Points (Experience Points by
Challenge Rating). tests/test_experience.py les compare au texte du SRD. Les autres services
appliquent ce barème sans le recopier : aucun seuil n'est codé en dur ailleurs.
"""
import hashlib
import json

from .repository import NotFound

EDITION = 'dnd5e-srd-5.2.1'
ADVANCEMENT = [
    (1, 0, 2), (2, 300, 2), (3, 900, 2), (4, 2700, 2), (5, 6500, 3), (6, 14000, 3), (7, 23000, 3),
    (8, 34000, 3), (9, 48000, 4), (10, 64000, 4), (11, 85000, 4), (12, 100000, 4), (13, 120000, 5),
    (14, 140000, 5), (15, 165000, 5), (16, 195000, 5), (17, 225000, 6), (18, 265000, 6),
    (19, 305000, 6), (20, 355000, 6),
]
# FP 0 vaut « 0 ou 10 » : sans profil, on retient 10 (créature capable de combattre).
# Un profil de monstre fait foi : son champ xp prime sur la table.
XP_BY_CR = {
    '0': 10, '1/8': 25, '1/4': 50, '1/2': 100, '1': 200, '2': 450, '3': 700, '4': 1100, '5': 1800,
    '6': 2300, '7': 2900, '8': 3900, '9': 5000, '10': 5900, '11': 7200, '12': 8400, '13': 10000,
    '14': 11500, '15': 13000, '16': 15000, '17': 18000, '18': 20000, '19': 22000, '20': 25000,
    '21': 33000, '22': 41000, '23': 50000, '24': 62000, '25': 75000, '26': 90000, '27': 105000,
    '28': 120000, '29': 135000, '30': 155000,
}
SOURCE = {'advancement': 'character-creation/level-advancement', 'xp_by_cr': 'monsters/parts-of-a-stat-block',
          'rounding': 'playing-the-game/the-six-abilities'}
MAX_CREATURES = 100
MAX_BONUS_XP = 1_000_000


def digest():
    raw = json.dumps({'edition_id': EDITION, 'advancement': ADVANCEMENT, 'xp_by_cr': XP_BY_CR},
                     sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(raw).hexdigest()


def _reviewed(repo, edition, lang):
    if lang not in ('en', 'fr'):
        raise ValueError('Unsupported language')
    repo.edition(edition)
    if edition != EDITION:
        raise NotFound('No reviewed progression rules for this edition')


def _count(value, name, minimum=1, maximum=MAX_CREATURES):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'Invalid {name}')
    return value


def progression_rules(repo, edition, lang='en'):
    _reviewed(repo, edition, lang)
    data = {'edition_id': edition,
            'levels': [{'level': level, 'xp': xp, 'proficiency_bonus': bonus} for level, xp, bonus in ADVANCEMENT],
            'xp_by_cr': dict(XP_BY_CR), 'sha256': digest(), 'source': dict(SOURCE)}
    return repo.bundle(data, edition, lang)


def level_for_xp(xp):
    """Niveau atteint pour un total d'XP : le plus haut seuil égal ou inférieur au total."""
    if type(xp) is not int or xp < 0:
        raise ValueError('Invalid XP total')
    level = max(level for level, threshold, _ in ADVANCEMENT if xp >= threshold)
    following = next(((lvl, threshold) for lvl, threshold, _ in ADVANCEMENT if lvl == level + 1), (None, None))
    return {'xp': xp, 'level': level, 'next_level': following[0], 'next_level_xp': following[1]}


def progression_level(repo, edition, xp, lang='en'):
    _reviewed(repo, edition, lang)
    return repo.bundle(level_for_xp(xp), edition, lang)


def encounter_xp(repo, edition, payload, lang='en'):
    """XP d'une rencontre : somme des XP des créatures vaincues, puis part de chaque bénéficiaire.

    Chaque créature est un profil (`monster`, son XP fait foi, `in_lair` pour l'XP dans l'antre)
    ou un facteur de puissance brut (`cr`). `bonus_xp` ajoute l'XP accordée à la main par le MJ
    (quête, découverte) ; sans créature, il suffit seul. La part est arrondie à l'inférieur (règle
    générale d'arrondi du SRD) ; `recipients` vaut 1 par défaut.
    """
    _reviewed(repo, edition, lang)
    if not isinstance(payload, dict) or set(payload) - {'creatures', 'recipients', 'bonus_xp'}:
        raise ValueError('Invalid encounter')
    creatures = payload.get('creatures', [])
    bonus = _count(payload.get('bonus_xp', 0), 'bonus XP', 0, MAX_BONUS_XP)
    if not isinstance(creatures, list) or len(creatures) > MAX_CREATURES or not creatures and not bonus:
        raise ValueError('Invalid encounter creatures')
    recipients = _count(payload.get('recipients', 1), 'recipients')
    lines = []
    for creature in creatures:
        if not isinstance(creature, dict) or set(creature) - {'monster', 'cr', 'count', 'in_lair'} \
                or ('monster' in creature) == ('cr' in creature):
            raise ValueError('Invalid encounter creature')
        count = _count(creature.get('count', 1), 'creature count')
        in_lair = creature.get('in_lair', False)
        if type(in_lair) is not bool:
            raise ValueError('Invalid in_lair flag')
        if 'monster' in creature:
            if not isinstance(creature['monster'], str) or not creature['monster']:
                raise ValueError('Invalid monster')
            data = repo.get_entity(edition, 'monster', creature['monster'], lang)['data']
            stats = data['data']
            each = stats['xp_in_lair'] if in_lair and stats.get('xp_in_lair') else stats['xp']
            line = {'monster': data['id'], 'name': data['name'], 'cr': stats['cr']}
        else:
            if in_lair or creature['cr'] not in XP_BY_CR:
                raise ValueError('Invalid challenge rating')
            each = XP_BY_CR[creature['cr']]
            line = {'monster': None, 'name': None, 'cr': creature['cr']}
        lines.append({**line, 'count': count, 'xp_each': each, 'xp': each * count})
    total = sum(line['xp'] for line in lines) + bonus
    data = {'edition_id': edition, 'lines': lines, 'bonus_xp': bonus, 'total': total, 'recipients': recipients,
            'share': total // recipients, 'sha256': digest()}
    return repo.bundle(data, edition, lang)
