"""Import EN de tous les types d'entités : décomptes, schémas et échantillons vérifiés contre le PDF."""
import json
import re

import pytest
from jsonschema import Draft202012Validator

from rpg_rules.core.models import Entity, EntityType, SQLModel, load_edition
from rpg_rules.ingest import build
from rpg_rules.ingest.build import IngestError, ingest_en
from rpg_rules.ingest.errata import MONSTER_ERRATA
from rpg_rules.ingest.schemas import SCHEMAS

from .conftest import CACHE_DIR, ENTITY_TYPES, SOURCES_DIR


def _toc_index(en_toc, title, level):
    return next(i for i, e in enumerate(en_toc) if e.title == title and e.level == level)


def _toc_children(en_toc, title, level):
    i = _toc_index(en_toc, title, level)
    out = []
    for e in en_toc[i + 1:]:
        if e.level <= level:
            break
        if e.level == level + 1:
            out.append(e.title)
    return out


def _headings_12(en_lines, start_text, start_size, stop_size):
    """Titres GillSans-SemiBold 12 pt (fusion des titres sur deux lignes) après un titre donné."""
    i = next(k for k, l in enumerate(en_lines) if l.text == start_text and l.size == start_size)
    out = []
    prev = None
    for l in en_lines[i + 1:]:
        if l.font.startswith("GillSans-SemiBold") and l.size >= stop_size:
            break
        if l.font.startswith("GillSans-SemiBold") and l.size == 12.0:
            if prev is not None and prev.page == l.page and prev.column == l.column and 0 < l.y - prev.y <= 16.8:
                out[-1] += " " + l.text
            else:
                out.append(l.text)
            prev = l
        else:
            prev = None
    return out


# --- Décomptes : la référence est recalculée ici directement depuis le PDF -------------------------

def test_monster_count_matches_toc_leaves(entities, en_toc):
    errata = MONSTER_ERRATA["en"]
    leaves = []
    for root in ("Monsters A–Z", "Animals"):
        i = _toc_index(en_toc, root, 2)
        block = []
        for e in en_toc[i + 1:]:
            if e.level <= 2:
                break
            block.append(e)
        for n, e in enumerate(block):
            nxt = block[n + 1] if n + 1 < len(block) else None
            if nxt is None or nxt.level <= e.level:
                leaves.append(e.title)
    assert len(leaves) == 331
    expected = [errata["toc_aliases"].get(t, t) for t in leaves if t not in errata["toc_groups_without_children"]]
    names = sorted(m["name"]["en"] for m in entities["monster"].values())
    assert names == sorted(expected)


def test_magic_item_count_matches_pdf_headings(entities, en_lines):
    hs = _headings_12(en_lines, "Magic Items A–Z", 18.0, 18.0)
    assert len(entities["magic_item"]) == len(hs) == 258
    assert sorted(i["name"]["en"] for i in entities["magic_item"].values()) == sorted(hs)


def test_glossary_counts_match_pdf(entities, en_lines):
    hs = _headings_12(en_lines, "Rules Definitions", 18.0, 18.0)
    conditions = [h for h in hs if h.endswith("[Condition]")]
    assert len(entities["condition"]) == len(conditions) == 15
    assert len(entities["glossary_term"]) == len(hs) - len(conditions) == 140
    names = {e["name"]["en"] for e in entities["condition"].values()}
    assert not names & {e["name"]["en"] for e in entities["glossary_term"].values()}
    listed = entities["glossary_term"]["glossary_term/condition"]["text_md"]["en"]
    assert all(n in listed for n in names)


def test_class_subclass_species_background_counts_match_toc(entities, en_toc):
    classes = _toc_children(en_toc, "Classes", 2)
    assert sorted(c["name"]["en"] for c in entities["class"].values()) == sorted(classes)
    subs = [e.title for e in en_toc if re.match(r"^\w+ Subclass: ", e.title)]
    assert len(entities["subclass"]) == len(subs) == 12
    species = _toc_children(en_toc, "Character Species", 3)
    assert sorted(s["name"]["en"] for s in entities["species"].values()) == sorted(species)
    backgrounds = _toc_children(en_toc, "Character Backgrounds", 3)
    assert sorted(b["name"]["en"] for b in entities["background"].values()) == sorted(backgrounds)


def test_feat_count_matches_pdf_headings(entities, en_lines):
    hs = _headings_12(en_lines, "Origin Feats", 14.0, 18.0)
    assert len(entities["feat"]) == len(hs) == 17


def test_equipment_counts_match_pdf_tables(entities, en_lines):
    by_cat: dict[str, int] = {}
    for e in entities["equipment"].values():
        by_cat[e["data"]["category"]] = by_cat.get(e["data"]["category"], 0) + 1
    cost = re.compile(r"(\d[\d,]* (GP|SP|CP)|Varies)$")
    # Lignes de tableau se terminant par un coût, page par page (tableaux Weapons p. 91, Armor p. 92).
    weapons = [l for l in en_lines if l.page == 91 and l.font == "GillSans" and l.size == 9.5 and cost.search(l.text)]
    armor = [l for l in en_lines if l.page == 92 and l.column == -1 and l.font == "GillSans" and cost.search(l.text)]
    lo = next(i for i, l in enumerate(en_lines) if l.text == "Tools" and l.size == 18.0)
    hi = next(i for i, l in enumerate(en_lines) if l.text == "Adventuring Gear" and l.size == 18.0)
    tools = [l for l in en_lines[lo:hi] if l.size == 12.0 and re.search(r"\((\d+ GP|Varies)\)$", l.text)]
    assert by_cat["weapon"] == len(weapons) == 38
    assert by_cat["armor"] == len(armor) == 13
    assert by_cat["tool"] == len(tools) == 25


def test_report_counts(report):
    types = report["en"]["types"]
    assert set(types) == set(ENTITY_TYPES)
    for key, t in types.items():
        assert t["count"] == t["expected"], key
        assert t["expected_source"], key
    assert report["errors"] == []
    assert any("young-white-dragon" in w for w in report["warnings"])


# --- Schémas et cohérence -------------------------------------------------------------------------

def test_all_entities_validate_and_are_complete(entities, edition_dir):
    for t in ENTITY_TYPES:
        schema = json.loads((edition_dir / "entity_types" / f"{t}.schema.json").read_text(encoding="utf-8"))
        assert schema == SCHEMAS[t]
        assert schema["x-label"]["en"] and schema["x-label"]["fr"]
        validator = Draft202012Validator(schema)
        for eid, e in entities[t].items():
            assert e["type"] == t and eid.startswith(t + "/")
            assert not list(validator.iter_errors(e["data"])), eid
            assert e["text_md"]["en"].strip(), eid
            assert set(e["localized"]) == {"en"} and set(e["name"]) == {"en"}
            assert isinstance(e["page"]["en"], int) and e["section_id"], eid
        assert list(entities[t]) == sorted(entities[t])


def test_refs_point_to_known_entities(entities):
    known = {i for items in entities.values() for i in items}
    total = 0
    for items in entities.values():
        for eid, e in items.items():
            assert eid not in e["refs"]
            assert e["refs"] == sorted(set(e["refs"]))
            assert all(r in known and r.split("/")[0] in build_ref_types() for r in e["refs"]), eid
            total += len(e["refs"])
    assert total > 3000


def build_ref_types():
    from rpg_rules.ingest.refs import TARGET_TYPES

    return set(TARGET_TYPES)


def test_refs_rules(entities):
    wolf = entities["monster"]["monster/wolf"]["refs"]
    assert "condition/prone" in wolf and "condition/incapacitated" in wolf
    dragon = entities["monster"]["monster/adult-black-dragon"]["refs"]
    assert {"spell/acid-arrow", "spell/fear", "spell/detect-magic"} <= set(dragon)
    # « Legendary Resistance » n'est pas le terme Resistance ; « Spell Slot » n'est pas le terme Spell.
    assert "glossary_term/resistance" not in dragon
    assert "glossary_term/spell" not in entities["spell"]["spell/fireball"]["refs"]
    wizard = entities["class"]["class/wizard"]["refs"]
    assert {"spell/light", "spell/mage-hand", "spell/ray-of-frost"} <= set(wizard)
    assert "magic_item/portable-hole" in entities["magic_item"]["magic_item/bag-of-holding"]["refs"]


# --- Échantillons vérifiés à la main contre le PDF -------------------------------------------------

def test_adult_black_dragon(entities):
    m = entities["monster"]["monster/adult-black-dragon"]
    d = m["data"]
    assert m["page"]["en"] == 264 and m["section_id"] == "monsters-a-z/black-dragons/adult-black-dragon"
    assert d["size"] == ["huge"] and d["creature_type"] == "dragon" and d["type_tags"] == ["chromatic"]
    assert d["alignment"] == "chaotic evil"
    assert d["ac"] == 19 and d["initiative"] == {"mod": 12, "score": 22}
    assert d["hp"] == {"average": 195, "formula": "17d12 + 85"}
    assert d["speed"] == {"walk": 40, "burrow": None, "climb": None, "fly": 80, "swim": 40, "hover": False}
    assert d["abilities"]["str"] == {"score": 23, "mod": 6, "save": 6}
    assert d["abilities"]["dex"] == {"score": 14, "mod": 2, "save": 7}
    assert d["abilities"]["wis"] == {"score": 13, "mod": 1, "save": 6}
    assert d["skills"] == {"perception": 11, "stealth": 7}
    assert d["damage_immunities"] == ["acid"] and d["condition_immunities"] == []
    assert d["senses"] == {"blindsight": 60, "darkvision": 120, "tremorsense": None, "truesight": None,
                           "passive_perception": 21}
    assert (d["cr"], d["cr_value"], d["xp"], d["xp_in_lair"], d["proficiency_bonus"]) == ("14", 14.0, 11500, 13000, 5)
    assert d["legendary_actions"] == {"uses": 3, "uses_in_lair": 4}
    loc = m["localized"]["en"]
    assert loc["languages"] == "Common, Draconic"
    assert [t["name"] for t in loc["traits"]] == ["Amphibious", "Legendary Resistance (3/Day, or 4/Day in Lair)"]
    assert [a["name"] for a in loc["actions"]] == ["Multiattack", "Rend", "Acid Breath (Recharge 5–6)", "Spellcasting"]
    assert [a["name"] for a in loc["legendary_actions"]] == ["Cloud of Insects", "Frightful Presence", "Pounce"]
    assert loc["actions"][1]["text_md"] == (
        "*Melee Attack Roll:* +11, reach 10 ft. *Hit:* 13 (2d6 + 6) Slashing damage plus 4 (1d8) Acid damage."
    )
    assert "- **At Will:** *Acid Arrow* (level 3 version), *Detect Magic*, *Fear*" in loc["actions"][3]["text_md"]
    assert loc["legendary_actions_intro"].startswith("Legendary Action Uses: 3 (4 in Lair).")
    md = m["text_md"]["en"]
    assert "| Dex | 14 | +2 | +7 |" in md and "#### Legendary Actions" in md and "MOD SAVE" not in md


def test_animal_wolf(entities):
    m = entities["monster"]["monster/wolf"]
    d = m["data"]
    assert m["section_id"] == "animals/wolf" and m["page"]["en"] == 364
    assert d["size"] == ["medium"] and d["creature_type"] == "beast" and d["alignment"] == "unaligned"
    assert d["ac"] == 12 and d["hp"] == {"average": 11, "formula": "2d8 + 2"} and d["speed"]["walk"] == 40
    assert d["abilities"]["int"] == {"score": 3, "mod": -4, "save": -4}
    assert d["skills"] == {"perception": 5, "stealth": 4}
    assert d["senses"]["darkvision"] == 60 and d["senses"]["passive_perception"] == 15
    assert (d["cr"], d["cr_value"], d["xp"], d["proficiency_bonus"]) == ("1/4", 0.25, 50, 2)
    assert d["legendary_actions"] is None
    loc = m["localized"]["en"]
    assert loc["languages"] == "None"
    assert loc["traits"] == [{"name": "Pack Tactics", "text_md": (
        "The wolf has Advantage on attack rolls against a creature if at least one of the wolf’s allies is "
        "within 5 feet of the creature and the ally doesn’t have the Incapacitated condition.")}]
    assert loc["actions"][0]["name"] == "Bite"


def test_errata_young_white_dragon(entities):
    d = entities["monster"]["monster/young-white-dragon"]["data"]
    assert d["abilities"]["int"] == {"score": 6, "mod": -2, "save": -2}


def test_magic_item_with_attunement(entities):
    i = entities["magic_item"]["magic_item/amulet-of-health"]
    assert i["data"] == {"item_type": "wondrous_item", "rarity": "rare", "rarities": ["rare"], "attunement": True,
                         "attunement_classes": None}
    assert i["localized"]["en"]["type_line"] == "Wondrous Item, Rare (Requires Attunement)"
    assert i["text_md"]["en"] == ("Your Constitution is 19 while you wear this amulet. It has no effect on you if your "
                                  "Constitution is 19 or higher without it.")
    assert i["page"]["en"] == 209
    staff = entities["magic_item"]["magic_item/staff-of-power"]["data"]
    assert staff["attunement_classes"] == ["sorcerer", "warlock", "wizard"] and staff["rarity"] == "very_rare"
    ammo = entities["magic_item"]["magic_item/ammunition-1-2-or-3"]
    assert ammo["data"]["rarity"] == "varies" and ammo["data"]["rarities"] == ["uncommon", "rare", "very_rare"]
    assert ammo["localized"]["en"]["rarity_variants"][0] == {"rarity": "uncommon", "variant": "+1"}
    assert entities["magic_item"]["magic_item/spell-scroll"]["data"]["rarity"] == "varies"
    tables = entities["magic_item"]["magic_item/armor-of-resistance"]["localized"]["en"]["tables"]
    assert tables[0]["header"] == ["1d10", "Damage Type", "1d10", "Damage Type"]
    assert tables[0]["rows"][0] == ["1", "Acid", "6", "Necrotic"]


def test_longsword_and_plate_armor(entities):
    ls = entities["equipment"]["equipment/longsword"]
    assert ls["data"] == {
        "category": "weapon", "weapon_category": "martial", "weapon_type": "melee",
        "damage": {"dice": "1d8", "type": "slashing"},
        "properties": [{"key": "versatile", "range": None, "ammunition": None, "dice": "1d10"}],
        "mastery": "sap", "weight_lb": 3.0, "cost": {"amount": 15, "unit": "gp", "cp": 1500},
    }
    assert ls["section_id"] == "equipment/weapons"
    hc = entities["equipment"]["equipment/heavy-crossbow"]["data"]
    assert hc["properties"][0] == {"key": "ammunition", "range": {"normal": 100, "long": 400}, "ammunition": "bolt",
                                   "dice": None}
    assert [p["key"] for p in hc["properties"]] == ["ammunition", "heavy", "loading", "two_handed"]
    pa = entities["equipment"]["equipment/plate-armor"]["data"]
    assert pa == {
        "category": "armor", "armor_category": "heavy",
        "ac": {"base": 18, "bonus": None, "add_dex": False, "dex_max": None},
        "strength_requirement": 15, "stealth_disadvantage": True, "weight_lb": 65.0,
        "cost": {"amount": 1500, "unit": "gp", "cp": 150000},
    }
    hide = entities["equipment"]["equipment/hide-armor"]["data"]["ac"]
    assert hide == {"base": 12, "bonus": None, "add_dex": True, "dex_max": 2}
    assert entities["equipment"]["equipment/shield"]["data"]["ac"]["bonus"] == 2
    tool = entities["equipment"]["equipment/alchemists-supplies"]
    assert tool["data"]["ability"] == ["intelligence"] and tool["data"]["cost"]["amount"] == 50
    assert tool["localized"]["en"]["craft"] == "Acid, Alchemist’s Fire, Component Pouch, Oil, Paper, Perfume"
    assert "equipment/saddle-exotic" in entities["equipment"] and "equipment/sled" in entities["equipment"]
    acid = entities["equipment"]["equipment/acid"]
    assert acid["data"]["weight_lb"] == 1.0 and "throwing a vial of Acid" in acid["text_md"]["en"]


def test_prone(entities):
    p = entities["condition"]["condition/prone"]
    assert p["name"]["en"] == "Prone" and p["data"] == {"tags": ["condition"]} and p["page"]["en"] == 186
    assert p["text_md"]["en"].startswith("While you have the Prone condition, you experience the following effects.")
    assert "***Attacks Affected.*** You have Disadvantage on attack rolls." in p["text_md"]["en"]
    attack = entities["glossary_term"]["glossary_term/attack"]
    assert attack["data"]["tags"] == ["action"] and attack["localized"]["en"]["title"] == "Attack [Action]"
    assert entities["glossary_term"]["glossary_term/cone"]["data"]["tags"] == ["area_of_effect"]


def test_wizard_levels_1_5_20(entities):
    w = entities["class"]["class/wizard"]
    d = w["data"]
    assert d["hit_die"] == 6 and d["primary_abilities"] == ["intelligence"]
    assert d["saving_throws"] == ["intelligence", "wisdom"]
    assert d["skill_proficiencies"] == {"choose": 2, "options": [
        "arcana", "history", "insight", "investigation", "medicine", "nature", "religion"]}
    assert d["weapon_proficiencies"] == ["simple"] and d["armor_training"] == []
    p = {r["level"]: r for r in d["progression"]}
    assert p[1] == {"level": 1, "proficiency_bonus": 2, "features": ["Spellcasting", "Ritual Adept", "Arcane Recovery"],
                    "columns": {"cantrips": 3, "prepared_spells": 4}, "spell_slots": [2, 0, 0, 0, 0, 0, 0, 0, 0]}
    assert p[5] == {"level": 5, "proficiency_bonus": 3, "features": ["Memorize Spell"],
                    "columns": {"cantrips": 4, "prepared_spells": 9}, "spell_slots": [4, 3, 2, 0, 0, 0, 0, 0, 0]}
    assert p[20] == {"level": 20, "proficiency_bonus": 6, "features": ["Signature Spells"],
                     "columns": {"cantrips": 5, "prepared_spells": 25}, "spell_slots": [4, 3, 3, 3, 3, 2, 2, 1, 1]}
    feats = [(f["level"], f["name"]) for f in d["features"]]
    assert feats[:3] == [(1, "Spellcasting"), (1, "Ritual Adept"), (1, "Arcane Recovery")]
    assert (5, "Memorize Spell") in feats and feats[-1] == (20, "Signature Spells")
    loc = w["localized"]["en"]
    assert loc["starting_equipment"].startswith("Choose A or B: (A) 2 Daggers, Arcane Focus (Quarterstaff)")
    ritual = next(f for f in loc["features"] if f["name"] == "Ritual Adept")
    assert ritual["text_md"].startswith("You can cast any spell as a Ritual if that spell has the Ritual tag")
    assert d["subclasses"] == ["subclass/evoker"]
    warlock = entities["class"]["class/warlock"]
    assert [g["title"] for g in warlock["localized"]["en"]["option_groups"]] == ["Eldritch Invocation Options"]


def test_subclass_evoker(entities):
    s = entities["subclass"]["subclass/evoker"]
    assert s["data"] == {"class_id": "class/wizard", "features": [
        {"level": 3, "name": "Evocation Savant"}, {"level": 3, "name": "Potent Cantrip"},
        {"level": 6, "name": "Sculpt Spells"}, {"level": 10, "name": "Empowered Evocation"},
        {"level": 14, "name": "Overchannel"}]}
    assert s["localized"]["en"]["intro"].startswith("*Create Explosive Elemental Effects*")
    assert s["section_id"] == "classes/wizard/wizard-subclass-evoker" and s["page"]["en"] == 82


def test_species_dragonborn(entities):
    s = entities["species"]["species/dragonborn"]
    assert s["data"] == {"creature_type": "humanoid", "size": ["medium"], "speed": 30, "trait_count": 5}
    loc = s["localized"]["en"]
    assert loc["size"] == "Medium (about 5–7 feet tall)" and loc["speed"] == "30 feet"
    assert [t["name"] for t in loc["traits"]] == [
        "Draconic Ancestry", "Breath Weapon", "Damage Resistance", "Darkvision", "Draconic Flight"]
    assert "| Black | Acid | Gold | Fire |" in loc["traits"][0]["text_md"]
    human = entities["species"]["species/human"]["data"]
    assert human["size"] == ["small", "medium"]


def test_background_acolyte(entities):
    b = entities["background"]["background/acolyte"]
    assert b["data"] == {"ability_scores": ["intelligence", "wisdom", "charisma"], "feat": "feat/magic-initiate",
                         "skill_proficiencies": ["insight", "religion"], "tool_proficiency_choice": False}
    loc = b["localized"]["en"]
    assert loc["feat_variant"] == "Cleric" and loc["tool_proficiency"] == "Calligrapher’s Supplies"
    assert loc["equipment_options"] == [
        {"option": "A", "items": ["Calligrapher’s Supplies", "Book (prayers)", "Holy Symbol", "Parchment (10 sheets)",
                                  "Robe", "8 GP"]},
        {"option": "B", "items": ["50 GP"]},
    ]
    assert entities["background"]["background/soldier"]["data"]["tool_proficiency_choice"] is True


def test_origin_feat_alert(entities):
    f = entities["feat"]["feat/alert"]
    assert f["data"] == {"category": "origin", "prerequisite_level": None, "has_prerequisite": False,
                         "repeatable": False}
    assert f["section_id"] == "feats/feat-descriptions/origin-feats" and f["page"]["en"] == 87
    assert "***Initiative Swap.***" in f["text_md"]["en"]
    assert entities["feat"]["feat/magic-initiate"]["data"]["repeatable"] is True
    grappler = entities["feat"]["feat/grappler"]
    assert grappler["data"]["prerequisite_level"] == 4
    assert grappler["localized"]["en"]["prerequisite"] == "Level 4+, Strength or Dexterity 13+"
    assert entities["feat"]["feat/boon-of-fate"]["data"]["category"] == "epic_boon"


def test_spell_stat_blocks_rendered(spells):
    for sid in ("spell/animate-objects", "spell/find-steed", "spell/giant-insect", "spell/summon-dragon"):
        md = spells[sid]["text_md"]["en"]
        assert "MOD SAVE" not in md, sid
        assert "- **Immunities**" not in md and "| Ability | Score | Mod | Save |" in md, sid
    md = spells["spell/animate-objects"]["text_md"]["en"]
    assert "### Animated Object\n\n*Huge or Smaller Construct, Unaligned*\n\n**AC** 15" in md
    assert "**Immunities** Poison, Psychic; Charmed, Exhaustion, Frightened, Paralyzed, Poisoned" in md
    assert "| Int | 3 | −4 | −4 |" in md and "#### Actions\n\n***Slam.***" in md


def test_control_weather_tables_split(spells):
    md = spells["spell/control-weather"]["text_md"]["en"]
    assert "**Temperature Wind**" not in md
    temp = md[md.index("**Temperature**"):md.index("**Wind**")]
    wind = md[md.index("**Wind**"):]
    assert "| 6 | Freezing |" in temp and "Calm" not in temp
    assert "| 1 | Calm |" in wind and "| 5 | Storm |" in wind and "Freezing" not in wind


# --- Modèles SQLModel ------------------------------------------------------------------------------

def test_models_loader(edition_dir, entities):
    from sqlmodel import Session, create_engine, select

    loaded = load_edition(edition_dir)
    assert loaded.edition.id == "dnd5e-srd-5.2.1" and loaded.system.id == "dnd5e"
    assert len(loaded.entities) == sum(len(v) for v in entities.values())
    types = {t.key: t for t in loaded.entity_types}
    assert set(types) == set(ENTITY_TYPES)
    assert types["monster"].label == {"en": "Monster", "fr": "Monstre"}
    assert [f["name"] for f in types["monster"].filters] == ["cr_min", "cr_max", "size", "creature_type"]
    assert [f["name"] for f in types["spell"].filters] == ["level", "school", "class", "ritual", "concentration"]
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(loaded.system)
        s.add(loaded.edition)
        s.add_all(loaded.sections + loaded.entity_types + loaded.entities)
        s.commit()
        e = s.exec(select(Entity).where(Entity.id == "monster/wolf")).one()
        assert e.slug == "wolf" and e.data["cr"] == "1/4" and e.name == {"en": "Wolf"}
        t = s.exec(select(EntityType).where(EntityType.key == "spell")).one()
        assert t.data_schema["title"] == "spell"


# --- Échec d'import : rapport écrit avant l'erreur, comparaison complète des errata ------------------

def test_failed_ingest_writes_report_first(tmp_path, monkeypatch):
    spell_errata = {k: dict(v) for k, v in build.SPELL_LIST_DISCREPANCIES["en"].items()}
    spell_errata["spell/mind-spike"]["fields"] = ["classes", "school"]
    monster_errata = dict(build.MONSTER_ERRATA["en"])
    monster_errata["value_fixes"] = {}
    monkeypatch.setitem(build.SPELL_LIST_DISCREPANCIES, "en", spell_errata)
    monkeypatch.setitem(build.MONSTER_ERRATA, "en", monster_errata)
    with pytest.raises(IngestError):
        ingest_en(SOURCES_DIR, tmp_path, CACHE_DIR)
    edir = tmp_path / "dnd5e" / "srd-5.2.1"
    report = json.loads((edir / "ingest_report.json").read_text(encoding="utf-8"))
    errors = "\n".join(report["errors"])
    assert "spell/mind-spike" in errors and "['classes']" in errors and "['classes', 'school']" in errors
    assert "young-white-dragon" in errors
    assert report["en"]["types"]["spell"]["errors"] and report["en"]["types"]["monster"]["errors"]
    assert not (edir / "entities").exists()
