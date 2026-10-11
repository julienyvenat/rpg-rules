from __future__ import annotations

import copy
import json

import pytest

from rpg_rules.ingest import build
from rpg_rules.ingest.build import IngestError, ingest_fr
from rpg_rules.ingest.pair import Pairer, fingerprint
from rpg_rules.ingest.extract import extract_lines

from .conftest import CACHE_DIR, ENTITY_TYPES, ROOT, SOURCES_DIR
from rpg_rules.ingest.sources import EDITION_DIR


def test_fr_counts_and_pairing(report, entities, sections):
    assert report["errors"] == []
    assert report["pairing"]["errors"] == []
    assert report["pairing"]["pairs"] == sum(len(items) for items in entities.values())
    assert report["fr"]["alignment"]["matched"] == len(sections)
    for typ in ENTITY_TYPES:
        assert report["fr"]["types"][typ]["count"] == report["en"]["types"][typ]["count"]
        assert report["fr"]["types"][typ]["errors"] == []
        for entity in entities[typ].values():
            assert entity["name"]["fr"]
            assert entity["text_md"]["fr"].strip(), entity["id"]
            assert entity["page"]["fr"] > 0
    for section in sections.values():
        assert section["title"]["fr"]
        assert section["page"]["fr"] > 0


def test_fr_known_entities_and_units(entities):
    fireball = entities["spell"]["spell/fireball"]
    assert fireball["name"]["fr"] == "Boule de feu"
    assert fireball["data"]["range"]["feet"] == 150
    assert "45" in fireball["localized"]["fr"]["range"]
    assert entities["monster"]["monster/wolf"]["name"]["fr"] == "Loup"
    lance = entities["equipment"]["equipment/lance"]
    assert any(p["key"] == "two_handed" and p["condition"] == "unless_mounted"
               for p in lance["data"]["properties"])
    wand = entities["magic_item"]["magic_item/wand-of-wonder"]
    assert "*Enlarge/Reduce*" in wand["text_md"]["en"]
    assert "spell/enlarge-reduce" in wand["refs"]


def test_duplicate_ids_block_pairing():
    entity = {"id": "spell/test", "data": {}}
    result = Pairer({"spell": [entity]}, {"spell": [entity, copy.deepcopy(entity)]}).run()
    assert result.pairs == {}
    assert any("fr: identifiant en double" in error for error in result.errors)


def _candidate(entity_id, lang, text):
    return {"id": entity_id, "type": "magic_item", "data": {"rarity": "rare"},
            "refs": [], "text_md": {lang: text}}


def test_prose_length_and_formatting_do_not_resolve_ambiguity():
    en = [_candidate("magic_item/a", "en", "a" * 10), _candidate("magic_item/b", "en", "b" * 10000)]
    fr = [_candidate("magic_item/x", "fr", "x" * 10), _candidate("magic_item/y", "fr", "y" * 10000)]
    pairer = Pairer({"magic_item": en}, {"magic_item": fr})
    assert pairer._solve(en, fr, pairer._refs_context()) == 0
    assert pairer.res.pairs == {}
    assert fingerprint("prose", "en") == fingerprint("**autre**\n\n- prose " * 100, "fr")


def test_numeric_pairing_is_independent_of_prose():
    def solve(texts):
        en = [_candidate("magic_item/a", "en", "1d6 " + texts[0]),
              _candidate("magic_item/b", "en", "2d8 " + texts[1])]
        fr = [_candidate("magic_item/x", "fr", "2d8 " + texts[2]),
              _candidate("magic_item/y", "fr", "1d6 " + texts[3])]
        pairer = Pairer({"magic_item": en}, {"magic_item": fr})
        pairer._solve(en, fr, pairer._refs_context())
        return pairer.res.pairs
    expected = {"magic_item/x": "magic_item/b", "magic_item/y": "magic_item/a"}
    assert solve(["a", "b", "c", "d"]) == expected
    assert solve(["**mot** " * 10000, "b", "*autre*", "\n\n- prose " * 1000]) == expected


def test_class_localized_ids_are_language_neutral(entities):
    for typ in ("class", "subclass"):
        for entity in entities[typ].values():
            expected = [(f["level"], f["feature_id"]) for f in entity["data"]["features"]]
            for lang in ("en", "fr"):
                loc = entity["localized"][lang]
                assert [(f["level"], f["feature_id"]) for f in loc["features"]] == expected, (entity["id"], lang)
                if typ == "class":
                    for row in entity["data"]["progression"]:
                        assert set(loc["progression_columns"]) == set(row["columns"]), (entity["id"], lang)
    monk = entities["class"]["class/monk"]["localized"]["fr"]
    assert next(f for f in monk["features"] if f["feature_id"] == "unarmored-defense")["name"] == "Défense sans armure"


def test_fr_legal_text_matches_source(fr_pdf):
    legal, attribution = build.legal_text(extract_lines(fr_pdf, CACHE_DIR), "fr")
    edition_dir = ROOT / "data" / EDITION_DIR
    edition = json.loads((edition_dir / "edition.json").read_text(encoding="utf-8"))
    assert edition["sources"]["fr"]["legal_text"] == legal
    assert edition["sources"]["fr"]["attribution"] == attribution
    assert edition["modification_notice"]["fr"] == build.MODIFICATION_NOTICE["fr"]


@pytest.mark.parametrize("fault", ["missing", "duplicate"])
def test_fr_pairing_failure_writes_report(en_pdf, fr_pdf, tmp_path, monkeypatch, fault):
    original = Pairer.run

    def faulty_run(self):
        victim = self.fr["spell"][0]
        if fault == "missing":
            self.fr["spell"].remove(victim)
        result = original(self)
        if fault == "duplicate" and victim["id"] in result.pairs:
            self.link(victim["id"], result.pairs[victim["id"]], "test")
        return result

    monkeypatch.setattr(Pairer, "run", faulty_run)
    written = {}
    monkeypatch.setattr(build, "dump_json", lambda path, data: written.update({path.name: data}))
    with pytest.raises(IngestError, match="import FR en échec"):
        ingest_fr(SOURCES_DIR, tmp_path, CACHE_DIR)
    assert list(written) == ["ingest_report.json"]
    errors = written["ingest_report.json"]["errors"]
    assert any("sans équivalent" in e if fault == "missing" else "appariée deux fois" in e for e in errors)
