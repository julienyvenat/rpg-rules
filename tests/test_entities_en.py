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
            assert set(e["localized"]) == {"en", "fr"} and set(e["name"]) == {"en", "fr"}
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
    assert d["alignment"] == "chaotic_evil"
    assert d["ac"] == 19 and d["initiative"] == {"mod": 12, "score": 22}
    assert d["hp"] == {"average": 195, "formula": "17d12 + 85"}
    assert d["speed"] == {"walk": 40, "burrow": None, "climb": None, "fly": 80, "swim": 40, "hover": False, "choice": None}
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
        "properties": [{"key": "versatile", "range": None, "ammunition": None, "dice": "1d10", "condition": None}],
        "mastery": "sap", "weight_lb": 3.0, "cost": {"amount": 15, "unit": "gp", "cp": 1500},
    }
    assert ls["section_id"] == "equipment/weapons"
    hc = entities["equipment"]["equipment/heavy-crossbow"]["data"]
    assert hc["properties"][0] == {"key": "ammunition", "range": {"normal": 100, "long": 400}, "ammunition": "bolt",
                                   "dice": None, "condition": None}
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
    assert p[1] == {"level": 1, "proficiency_bonus": 2, "features": ["spellcasting", "ritual-adept", "arcane-recovery"],
                    "columns": {"cantrips": 3, "prepared_spells": 4}, "spell_slots": [2, 0, 0, 0, 0, 0, 0, 0, 0]}
    assert p[5] == {"level": 5, "proficiency_bonus": 3, "features": ["memorize-spell"],
                    "columns": {"cantrips": 4, "prepared_spells": 9}, "spell_slots": [4, 3, 2, 0, 0, 0, 0, 0, 0]}
    assert p[20] == {"level": 20, "proficiency_bonus": 6, "features": ["signature-spells"],
                     "columns": {"cantrips": 5, "prepared_spells": 25}, "spell_slots": [4, 3, 3, 3, 3, 2, 2, 1, 1]}
    feats = [(f["level"], f["feature_id"]) for f in d["features"]]
    assert feats[:3] == [(1, "spellcasting"), (1, "ritual-adept"), (1, "arcane-recovery")]
    assert (5, "memorize-spell") in feats and feats[-1] == (20, "signature-spells")
    loc = w["localized"]["en"]
    assert loc["starting_equipment"].startswith("Choose A or B: (A) 2 Daggers, Arcane Focus (Quarterstaff)")
    ritual = next(f for f in loc["features"] if f["feature_id"] == "ritual-adept")
    assert ritual["name"] == "Ritual Adept"
    assert ritual["text_md"].startswith("You can cast any spell as a Ritual if that spell has the Ritual tag")
    assert d["subclasses"] == ["subclass/evoker"]
    warlock = entities["class"]["class/warlock"]
    assert [g["title"] for g in warlock["localized"]["en"]["option_groups"]] == ["Eldritch Invocation Options"]


def test_subclass_evoker(entities):
    s = entities["subclass"]["subclass/evoker"]
    assert s["data"] == {"class_id": "class/wizard", "features": [
        {"level": 3, "feature_id": "evocation-savant"}, {"level": 3, "feature_id": "potent-cantrip"},
        {"level": 6, "feature_id": "sculpt-spells"}, {"level": 10, "feature_id": "empowered-evocation"},
        {"level": 14, "feature_id": "overchannel"}]}
    assert s["localized"]["en"]["intro"].startswith("*Create Explosive Elemental Effects*")
    assert s["section_id"] == "classes/wizard/wizard-subclass-evoker" and s["page"]["en"] == 82


def test_species_dragonborn(entities):
    s = entities["species"]["species/dragonborn"]
    assert s["data"] == {"creature_type": "humanoid", "size": ["medium"], "speed": 30, "trait_count": 5, "darkvision_ft": 60}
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
        assert e.slug == "wolf" and e.data["cr"] == "1/4" and e.name == {"en": "Wolf", "fr": "Loup"}
        t = s.exec(select(EntityType).where(EntityType.key == "spell")).one()
        assert t.data_schema["title"] == "spell"


# --- Échec d'import : rapport écrit avant l'erreur, comparaison complète des errata ------------------

def test_failed_ingest_writes_report_first(en_pdf, tmp_path, monkeypatch):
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


# --- Revue de la phase 2 : corrections ---------------------------------------------------------------

_TYPE_LINE_FRAGMENT = re.compile(
    r"^\*?\(?(Requires Attunement|\+\d\)|Common|Uncommon|Rare|Very Rare|Legendary|Artifact|Rarity Varies|or (Very |Rare|Legendary|Uncommon))"
)


def test_magic_item_type_lines_wrapped_over_several_lines(entities):
    """Ligne de type coupée par le retour à la ligne : toute la ligne italique est lue."""
    mi = entities["magic_item"]
    expected = {
        "berserker-axe": (True, None, ["rare"]),
        "demon-armor": (True, None, ["very_rare"]),
        "plate-armor-of-etherealness": (True, None, ["legendary"]),
        "wand-of-the-war-mage-1-2-or-3": (True, "a Spellcaster", ["uncommon", "rare", "very_rare"]),
        "horn-of-valhalla": (False, None, ["rare", "very_rare", "legendary"]),
        "weapon-1-2-or-3": (False, None, ["uncommon", "rare", "very_rare"]),
    }
    for slug, (attunement, condition, rarities) in expected.items():
        e = mi[f"magic_item/{slug}"]
        assert e["data"]["attunement"] is attunement, slug
        assert e["localized"]["en"]["attunement_condition"] == condition, slug
        assert e["data"]["rarities"] == rarities, slug
        assert not e["text_md"]["en"].startswith(("*(", "(")), slug
    horn = mi["magic_item/horn-of-valhalla"]["localized"]["en"]
    assert horn["type_line"] == "Wondrous Item, Rare (Silver or Brass), Very Rare (Bronze), or Legendary (Iron)"
    assert [v["variant"] for v in horn["rarity_variants"]] == ["Silver or Brass", "Bronze", "Iron"]
    assert mi["magic_item/wand-of-the-war-mage-1-2-or-3"]["localized"]["en"]["type_line"].endswith(
        "(Requires Attunement by a Spellcaster)"
    )


def test_no_magic_item_text_starts_with_a_type_line_fragment(entities):
    bad = [i for i, e in entities["magic_item"].items() if _TYPE_LINE_FRAGMENT.match(e["text_md"]["en"])]
    assert bad == []
    for i, e in entities["magic_item"].items():
        loc = e["localized"]["en"]
        # La ligne de type contient tout ce que les champs normalisés disent d'elle.
        assert ("Requires Attunement" in loc["type_line"]) == e["data"]["attunement"], i
        assert e["data"]["rarities"], f"{i}: aucune rareté"


def test_varies_items_get_their_rarities_from_table_or_run_in_headings(entities):
    mi = entities["magic_item"]
    assert mi["magic_item/belt-of-giant-strength"]["data"]["rarities"] == ["rare", "very_rare", "legendary"]
    assert mi["magic_item/spell-scroll"]["data"]["rarities"] == ["common", "uncommon", "rare", "very_rare", "legendary"]
    assert mi["magic_item/potion-of-giant-strength"]["data"]["rarities"] == ["uncommon", "rare", "very_rare", "legendary"]
    # Pas de tableau : raretés données par les intertitres « ***Nom (Rare).*** » du texte.
    assert mi["magic_item/ioun-stone"]["data"]["rarities"] == ["rare", "very_rare", "legendary"]
    assert all(e["data"]["rarities"] for e in mi.values() if e["data"]["rarity"] == "varies")


def test_rarity_filter_finds_items_whose_rarity_varies(entities):
    flt = {f["name"]: f for f in SCHEMAS["magic_item"]["x-filters"]}["rarity"]
    assert flt["field"] == "rarities" and flt["op"] == "contains"

    def find(value):
        return {i for i, e in entities["magic_item"].items() if value in e["data"][flt["field"]]}

    assert {"magic_item/belt-of-giant-strength", "magic_item/spell-scroll"} <= find("legendary")
    assert {"magic_item/belt-of-giant-strength", "magic_item/horn-of-valhalla", "magic_item/spell-scroll"} <= find("rare")
    assert "magic_item/vorpal-sword" in find("legendary")


def _walk_strings(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _walk_strings(v, f"{path}.{k}")
    elif isinstance(value, list):
        for v in value:
            yield from _walk_strings(v, f"{path}[]")
    elif isinstance(value, str):
        yield path, value


_NEUTRAL = re.compile(
    r"^(?:[a-z0-9]+(?:[-_][a-z0-9]+)*"  # slug, identifiant, énumération
    r"(?:/[a-z0-9]+(?:[-_][a-z0-9]+)*)?"  # identifiant d'entité « type/slug »
    r"|\d+d\d+(?: [+-] \d+)?"  # formule de dés
    r"|\d+(?:/\d+)?)$"  # nombre, fraction (indice de dangerosité)
)


def test_data_is_language_neutral(entities):
    """Aucun `data` ne contient de texte libre ni d'unité écrite : seulement slugs, énumérations, dés, nombres."""
    bad = []
    for t, items in entities.items():
        for i, e in items.items():
            for path, s in _walk_strings(e["data"]):
                if not _NEUTRAL.match(s) or "ft." in s or "feet" in s:
                    bad.append((i, path, s))
    assert bad == [], bad[:10]


def test_class_data_uses_feature_ids_and_numbers(entities):
    monk = entities["class"]["class/monk"]
    rows = {r["level"]: r for r in monk["data"]["progression"]}
    assert rows[2]["columns"]["unarmored_movement"] == 10 and rows[18]["columns"]["unarmored_movement"] == 30
    assert rows[1]["columns"]["unarmored_movement"] is None
    assert rows[1]["features"] == ["martial-arts", "unarmored-defense"]
    assert {f["feature_id"] for f in monk["data"]["features"]} >= {"martial-arts", "unarmored-defense", "evasion"}
    bard = entities["class"]["class/bard"]["data"]["progression"]
    assert bard[0]["columns"]["bardic_die"] == 6 and bard[9]["columns"]["bardic_die"] == 10
    # Les libellés restent dans la langue : localized.en.
    loc = monk["localized"]["en"]
    assert next(f for f in loc["features"] if f["feature_id"] == "unarmored-defense")["name"] == "Unarmored Defense"
    assert loc["progression_features"][0] == ["Martial Arts", "Unarmored Defense"]
    # Une aptitude répétée avec qualificatif garde le même identifiant (libellé complet dans localized).
    fighter = entities["class"]["class/fighter"]
    surge = [(r["level"], r["features"]) for r in fighter["data"]["progression"] if "action-surge" in r["features"]]
    assert [lvl for lvl, _ in surge] == [2, 17]
    assert "Action Surge (two uses)" in fighter["localized"]["en"]["progression_features"][16]
    for kind in ("class", "subclass"):
        for e in entities[kind].values():
            assert all(set(f) == {"level", "feature_id"} for f in e["data"]["features"])


def test_equipment_pages_are_the_pages_of_the_table_rows(entities, en_lines):
    """Page d'une ligne de tableau = page de la ligne du PDF qui commence par son nom."""
    eq = entities["equipment"]
    checked = 0
    for i, e in eq.items():
        if e["data"]["category"] not in ("weapon", "armor", "mount", "tack_and_vehicle", "ship") and i not in (
            "equipment/arrows", "equipment/bolts", "equipment/needles", "equipment/bullets-sling", "equipment/bullets-firearm"
        ):
            continue
        names = {e["name"]["en"], e["name"]["en"].split(", ")[-1]}
        pages = {l.page for l in en_lines if any(l.text.startswith(n + " ") or l.text == n for n in names)}
        assert e["page"]["en"] in pages, (i, e["page"]["en"], pages)
        checked += 1
    assert checked >= 80
    assert eq["equipment/club"]["page"]["en"] == 91 and eq["equipment/longsword"]["page"]["en"] == 91
    assert eq["equipment/galley"]["page"]["en"] == 101 and eq["equipment/airship"]["page"]["en"] == 101
    assert eq["equipment/arrows"]["page"]["en"] == 96 and eq["equipment/needles"]["page"]["en"] == 96
    assert eq["equipment/saddle-exotic"]["page"]["en"] == 100 and eq["equipment/chain-mail"]["page"]["en"] == 92


def test_conditions_in_stat_block_lists_are_linked(entities):
    """« **Immunities** Charmed, … » cite l'état Charmed, y compris en tête de liste."""
    for slug in ("deva", "planetar", "rakshasa", "swarm-of-bats", "swarm-of-rats", "doppelganger", "vampire-familiar"):
        e = entities["monster"][f"monster/{slug}"]
        assert re.search(r"\*\*Immunities\*\* [^\n]*\bCharmed\b", e["text_md"]["en"]), slug
        assert "condition/charmed" in e["refs"], slug
    assert "condition/charmed" in entities["class"]["class/monk"]["refs"]  # « Charmed, Frightened, or Poisoned »
    # Un mot courant en début de phrase ou de ligne reste non lié.
    assert "glossary_term/damage" not in entities["monster"]["monster/half-dragon"]["refs"]


def test_every_capitalized_condition_mention_in_statblock_lines_is_linked(entities):
    conds = {e["name"]["en"]: i for i, e in entities["condition"].items()}
    missing = []
    for t in ("monster", "spell"):
        for i, e in entities[t].items():
            for m in re.finditer(r"\*\*(?:Immunities|Resistances|Vulnerabilities)\*\* ([^\n]*)", e["text_md"]["en"]):
                for name, cid in conds.items():
                    if re.search(rf"(?<!\w){name}(?!\w)", m.group(1)) and cid not in e["refs"]:
                        missing.append((i, name))
    assert missing == []


def test_wand_of_wonder_table_cells_keep_spaces_and_italic_spells(entities):
    w = entities["magic_item"]["magic_item/wand-of-wonder"]
    md = w["text_md"]["en"]
    assert "on a 1–2, *Darkness*; on a 3–4, *Faerie Fire*; on a 5–6, *Fireball*" in md
    assert "on a 9–10, *Stinking Cloud*" in md and "1–2,Darkness" not in md
    assert "spell/darkness" in w["refs"] and "glossary_term/darkness" not in w["refs"]
    assert "spell/stinking-cloud" in w["refs"] and "spell/gust-of-wind" in w["refs"]


def test_italic_in_table_cells_only_when_mixed_with_plain_text(entities):
    # Libellés de groupe en italique (« Simple Melee Weapons ») : pas de balises dans les cellules d'un tableau toute en italique.
    loc = entities["equipment"]["equipment/club"]["localized"]["en"]
    assert loc["group"] == "Simple Melee Weapons"
    assert entities["equipment"]["equipment/spell-scroll-cantrip"]["name"]["en"] == "Spell Scroll (Cantrip)"


def test_swarm_of_insects_speed_choice_and_alignment_slug(entities):
    s = entities["monster"]["monster/swarm-of-insects"]
    assert s["data"]["speed"] == {
        "walk": 20, "burrow": None, "climb": None, "fly": None, "swim": None, "hover": False,
        "choice": {"modes": ["climb", "fly"], "speed": 20},
    }
    assert "GM’s choice" in s["localized"]["en"]["speed"]
    assert s["data"]["alignment"] == "unaligned" and s["localized"]["en"]["alignment"] == "Unaligned"
    lich = entities["monster"]["monster/lich"]
    assert lich["data"]["alignment"] == "neutral_evil" and lich["localized"]["en"]["alignment"] == "Neutral Evil"
    assert all(e["data"]["speed"]["choice"] is None for i, e in entities["monster"].items() if i != "monster/swarm-of-insects")
    assert all(re.fullmatch(r"[a-z_]+", e["data"]["alignment"]) for e in entities["monster"].values())


def test_apparatus_of_the_crab_table_is_one_table_with_three_columns(entities):
    e = entities["magic_item"]["magic_item/apparatus-of-the-crab"]
    (table,) = e["localized"]["en"]["tables"]
    assert table["header"] == ["Lever", "Up", "Down"] and len(table["rows"]) == 10
    assert table["rows"][0][2].startswith("Legs retract, reducing the apparatus’s Speed and Swim Speed to 0")
    assert table["rows"][9] == ["10", "The rear hatch unseals and opens.", "The rear hatch closes and seals."]
    # La moitié « Down » n'est plus rattachée à l'objet voisin.
    resist = entities["magic_item"]["magic_item/armor-of-resistance"]["text_md"]["en"]
    assert "Down" not in resist and "Legs retract" not in resist
