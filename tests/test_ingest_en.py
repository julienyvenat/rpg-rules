import json
import re

from jsonschema import Draft202012Validator

from rpg_rules.ingest.errata import SPELL_LIST_DISCREPANCIES
from rpg_rules.ingest.sections import build_tree, locate
from rpg_rules.ingest.spells import SPELL_SCHEMA, parse_class_spell_list


def _expected_spell_names(en_lines, en_toc):
    nodes = build_tree(en_toc)
    locate(nodes, en_lines)
    names = set()
    list_nodes = [n for n in nodes if re.fullmatch(r"\w+ Spell List", n.title)]
    assert len(list_nodes) == 8
    for n in list_nodes:
        nxt = nodes[nodes.index(n) + 1]
        for e in parse_class_spell_list(en_lines, n.heading_end, nxt.start, n.title.split()[0]):
            names.add(e.name.casefold())
    spell_node = next(n for n in nodes if n.id == "spells/spell-descriptions")
    toc_children = [n for n in nodes if n.parent_id == spell_node.id]
    return names, toc_children


def test_spell_count_matches_toc(spells, en_lines, en_toc):
    names, toc_children = _expected_spell_names(en_lines, en_toc)
    missing_from_lists = [k for k, v in SPELL_LIST_DISCREPANCIES["en"].items() if v["fields"] == ["missing"]]
    if toc_children:
        assert len(spells) == len(toc_children)
    expected = len(names) + len(missing_from_lists)
    assert len(spells) == expected
    assert {s["name"]["en"].casefold() for s in spells.values()} >= names


def test_all_spells_validate_schema(spells, edition_dir):
    schema = json.loads((edition_dir / "entity_types" / "spell.schema.json").read_text(encoding="utf-8"))
    assert schema == SPELL_SCHEMA
    validator = Draft202012Validator(schema)
    for sid, spell in spells.items():
        errors = [e.message for e in validator.iter_errors(spell["data"])]
        assert not errors, (sid, errors)
        assert spell["text_md"]["en"].strip(), sid
        assert spell["type"] == "spell" and sid == f"spell/{sid.split('/')[1]}"
        assert spell["section_id"] == "spells/spell-descriptions"


def test_fireball(spells):
    s = spells["spell/fireball"]
    d = s["data"]
    assert s["name"]["en"] == "Fireball"
    assert d["level"] == 3 and d["school"] == "evocation"
    assert d["classes"] == ["sorcerer", "wizard"]
    assert d["casting_time"] == [{"amount": 1, "unit": "action"}]
    assert d["range"] == {"kind": "distance", "feet": 150, "miles": None, "area": None}
    assert d["components"] == {"v": True, "s": True, "m": True}
    assert d["duration"]["kind"] == "instantaneous"
    assert not d["ritual"] and not d["concentration"]
    assert d["damage_dice"] == ["8d6"]
    loc = s["localized"]["en"]
    assert loc["range"] == "150 feet"
    assert loc["material"] == "a ball of bat guano and sulfur"
    assert "taking 8d6 Fire damage" in s["text_md"]["en"]
    assert "***Using a Higher-Level Spell Slot.*** The damage increases by 1d6 for each spell slot level above 3." in (
        s["text_md"]["en"]
    )
    assert s["page"]["en"] == 131


def test_arcane_eye(spells):
    d = spells["spell/arcane-eye"]["data"]
    assert d["level"] == 4 and d["school"] == "divination"
    assert d["classes"] == ["wizard"]
    assert d["concentration"] is True
    assert d["duration"] == {"kind": "timed", "amount": 1, "unit": "hour", "up_to": True}
    assert spells["spell/arcane-eye"]["localized"]["en"]["duration"] == "Concentration, up to 1 hour"


def test_cantrip_with_upgrade(spells):
    s = spells["spell/acid-splash"]
    assert s["name"]["en"] == "Acid Splash"
    assert s["data"]["level"] == 0 and s["data"]["school"] == "evocation"
    assert s["data"]["components"] == {"v": True, "s": True, "m": False}
    assert s["localized"]["en"]["material"] is None
    assert "***Cantrip Upgrade.*** The damage increases by 1d6 when you reach levels 5 (2d6), 11 (3d6), and 17 (4d6)." in (
        s["text_md"]["en"]
    )


def test_ritual_spell(spells):
    s = spells["spell/alarm"]
    assert s["data"]["ritual"] is True
    assert s["data"]["casting_time"] == [{"amount": 1, "unit": "minute"}]
    assert s["localized"]["en"]["casting_time"] == "1 minute or Ritual"
    assert s["data"]["level"] == 1 and s["data"]["classes"] == ["ranger", "wizard"]
    assert "**Audible Alarm.**" in s["text_md"]["en"]
    rituals = [k for k, v in spells.items() if v["data"]["ritual"]]
    assert len(rituals) == sum(1 for v in spells.values() if v["localized"]["en"]["casting_time"].endswith("or Ritual"))


def test_layout_variants(spells):
    assert spells["spell/chill-touch"]["localized"]["en"]["range"] == "Touch"
    assert spells["spell/barkskin"]["localized"]["en"]["components"] == "V, S, M (a handful of bark)"
    assert spells["spell/plant-growth"]["data"]["casting_time"] == [
        {"amount": 1, "unit": "action"},
        {"amount": 8, "unit": "hour"},
    ]
    counter = spells["spell/counterspell"]
    assert counter["data"]["casting_time"] == [{"amount": 1, "unit": "reaction"}]
    assert counter["localized"]["en"]["casting_time"].startswith("Reaction, which you take when")
    assert spells["spell/instant-summons"]["data"]["material_cost_gp"] == 1000


def test_material_cost_and_refs(spells, entities):
    known = {i for items in entities.values() for i in items}
    assert all(r in known for s in spells.values() for r in s["refs"])
    assert any(s["refs"] for s in spells.values())


def test_sections_tree(sections, en_toc):
    assert len(sections) == len(en_toc) - 1
    ordered = list(sections.values())
    for s in ordered:
        assert s["parent_id"] is None or s["parent_id"] in sections
        parent_depth = sections[s["parent_id"]]["depth"] if s["parent_id"] else 0
        assert s["depth"] == parent_depth + 1
    assert sections["spells/casting-spells"]["title"]["en"] == "Casting Spells"
    assert sections["spells/casting-spells"]["parent_id"] == "spells"
    assert sections["spells/spell-descriptions"]["body_md"]["en"] == ""
    body = sections["playing-the-game/rhythm-of-play"]["body_md"]["en"]
    assert body.startswith("The three main pillars of D&D play are social interaction, exploration, and combat.")
    weapons = sections["equipment/weapons/mastery-properties"]["body_md"]["en"]
    assert "| Name | Damage | Properties | Mastery | Weight | Cost |" in weapons
    assert "| Club | 1d4 Bludgeoning | Light | Slow | 2 lb. | 1 SP |" in weapons


def test_edition_attribution(edition_dir):
    edition = json.loads((edition_dir / "edition.json").read_text(encoding="utf-8"))
    en = edition["sources"]["en"]
    assert en["attribution"] == (
        "This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the "
        "Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative "
        "Commons Attribution 4.0 International License, available at "
        "https://creativecommons.org/licenses/by/4.0/legalcode."
    )
    assert en["legal_text"].startswith("The System Reference Document 5.2.1 (“SRD 5.2.1”) is provided to you free")
    assert en["legal_text"].endswith("limits our liability to you.")
    assert edition["license"] == "CC-BY-4.0"
    assert set(edition["sources"]) == {"en", "fr"}
    assert edition["sources"]["fr"]["attribution"].startswith(
        "Cette œuvre inclut du matériel issu du System Reference Document 5.2.1"
    )
    assert edition["modification_notice"]["en"] and edition["modification_notice"]["fr"]


def test_no_report_errors(edition_dir):
    report = json.loads((edition_dir / "ingest_report.json").read_text(encoding="utf-8"))
    assert report["errors"] == []
    for key, t in report["en"]["types"].items():
        assert t["count"] == t["expected"], key
        assert t["errors"] == [], key
