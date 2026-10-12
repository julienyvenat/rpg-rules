"""Published mechanics versions keep their exact identity across extensions."""
from copy import deepcopy
from pathlib import Path
import shutil

import pytest

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.mechanics import EDITION, canonical, load_snapshot
from rpg_rules.ingest.mechanics import generate, write_snapshot

ROOT = DEFAULT_DATA / 'dnd5e/srd-5.2.1'
LEGACY_HASHES = {
    '1.0.0': '9675b3eeb41f657c199a0bd12895b9371a57658d1d44d4cab669a0e455892335',
    '1.1.0': '308d1457986fc538180353f1976e9d91396ea136fa73dce5d36d6e9d65e0e45f',
}


def test_old_versions_generated_without_new_domains():
    for version, digest in LEGACY_HASHES.items():
        catalog = generate(ROOT, version)
        archived = load_snapshot(ROOT/'character_mechanics_versions'/f'{version}.json', EDITION)
        assert catalog['sha256'] == digest
        assert canonical(catalog) == canonical(archived.payload)
        assert 'progression' not in catalog['mechanics']['rules']


def test_new_registry_has_srd_provenance_and_bounded_wild_shape_domains():
    catalog = generate(ROOT, '1.2.0')
    rules = catalog['mechanics']['rules']
    assert catalog['source_hashes'] == generate(ROOT, '1.1.0')['source_hashes']
    assert catalog['capabilities']['multiclass_progression_tables']
    assert catalog['capabilities']['progression_choice_domains']
    assert catalog['capabilities']['progression_transitions'] == rules['progression_choices']['scope']['complete_progression_choice_validation']
    assert catalog['capabilities']['spell_effect_execution'] is False
    assert catalog['capabilities']['complete_character_creation_validation'] is False
    forms = rules['progression_choices']['classes']['class/druid']['wild_shapes']
    assert len(forms['beasts']) == 69
    for level in range(2, 21):
        options = forms['options_by_class_level'][str(level)]
        for ref in options:
            beast = forms['beasts'][ref]
            assert beast['challenge_rating'] <= (.25 if level < 4 else .5 if level < 8 else 1)
            assert level >= 8 or beast['fly_speed'] == 0
    assert len(canonical(catalog)) < 2 * 1024 * 1024


def test_archive_bytes_are_preserved_and_drift_is_refused_before_writes(tmp_path):
    target = tmp_path/'srd'
    shutil.copytree(ROOT, target)
    before = {version: (target/'character_mechanics_versions'/f'{version}.json').read_bytes()
              for version in LEGACY_HASHES}
    write_snapshot(target, '1.2.0')
    for version, raw in before.items():
        assert (target/'character_mechanics_versions'/f'{version}.json').read_bytes() == raw
    newest = target/'character_mechanics_versions/1.2.0.json'
    original = newest.read_bytes()
    bad = deepcopy(load_snapshot(newest, EDITION).payload)
    bad['mechanics']['rules']['hp']['minimum_per_level'] = 0
    newest.write_bytes(canonical(bad))
    current_before = (target/'character_mechanics.json').read_bytes()
    with pytest.raises(ValueError, match='Published mechanics version changed'):
        write_snapshot(target, '1.2.0')
    assert (target/'character_mechanics.json').read_bytes() == current_before
    assert newest.read_bytes() != original


def test_preparation_does_not_freeze_incomplete_language_projections(tmp_path):
    target = tmp_path/'srd'
    shutil.copytree(ROOT, target)
    archive = target/'character_mechanics_versions'
    shutil.rmtree(archive)
    write_snapshot(target, '1.2.0', publish_archive=False)
    assert not list(archive.glob('*.json'))
    write_snapshot(target, '1.2.0')
    assert {path.stem for path in archive.glob('*.json')} == {'1.0.0', '1.1.0', '1.2.0'}
    for version in ('1.0.0', '1.1.0', '1.2.0'):
        snapshot = load_snapshot(archive/f'{version}.json', EDITION)
        assert snapshot.payload['labels']['spell/fireball']['fr'] == 'Boule de feu'
