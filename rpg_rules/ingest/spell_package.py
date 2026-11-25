"""Construction du paquet de résolution D&D 5.2.1 1.3.0 (lot 4 : sorts) à partir du paquet 1.2.0 (lots 3 et 5).

Ajoute les recettes des 339 sorts (`spell_rules`) et les paramètres de lancement tirés des données du SRD :
DD et attaque des sorts, caractéristique et focaliseur par classe, emplacements de pacte de l'occultiste,
sorts lancés sans emplacement grâce aux manifestations occultes. Le paquet produit n'est pas scellé :
`scripts/build_spell_package.py` l'écrit puis `scripts/seal_resolution.py` calcule son empreinte.
"""
from __future__ import annotations

import copy
import re

from .spell_rules import spell_recipes

VERSION = "1.3.0"
BASE = "1.2.0"
AUTHOR = "rpg-rules spell grammar (lot 4)"
DATE = "2026-11-25"
ABBREVIATIONS = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int", "wisdom": "wis", "charisma": "cha"}
FOCUS_ITEMS = {"Arcane Focus": "equipment/arcane-focus", "Druidic Focus": "equipment/druidic-focus",
               "Holy Symbol": "equipment/holy-symbol", "Musical Instrument": "equipment/musical-instrument"}
INVOCATION = re.compile(r"(?:(?P<pre>While [^,]+), )?[Yy]ou can (?:also )?cast \*(?P<spell>[^*]+)\*(?P<self> on yourself)?"
                        r"(?P<once> once)? without expending a spell slot\.(?P<rest> You regain the ability to cast it in this way again"
                        r" when you finish a Long Rest\.)?")
SPELL_BRICKS = ["spell.preview", "spell.cast", "spell.refusal", "spell.confirmation", "resource.spend", "item.consume",
                "effect.apply_condition", "effect.breaks_concentration"]


def class_focus(classes):
    """Focaliseurs d'incantation par classe : « You can use a Holy Symbol as a Spellcasting Focus… »."""
    focus = {}
    for entity in classes:
        match = re.search(r"You can use (?:a|an) ([A-Z][\w ]+?)(?: or your (spellbook))? as a Spellcasting Focus", entity["text_md"]["en"])
        if match:
            focus[entity["id"].partition("/")[2]] = [FOCUS_ITEMS[match[1]]] + (["spellbook"] if match[2] else [])
    return focus


def pact_slot_levels(classes):
    warlock = next(e for e in classes if e["id"] == "class/warlock")
    return {str(row["level"]): row["columns"]["slot_level"] for row in warlock["data"]["progression"]}


def invocation_casts(classes, mechanics, spells):
    """Sorts lancés sans emplacement (RM-14) : manifestations occultes du SRD, avec leurs restrictions."""
    text = next(e for e in classes if e["id"] == "class/warlock")["text_md"]["en"]
    options = mechanics["rules"]["progression_choices"]["classes"]["class/warlock"]["invocations"]["options"]
    names = {e["id"]: e["name"]["en"] for e in spells}
    casts = {}
    for key, option in sorted(options.items()):
        for spell in option.get("granted_spells", []):
            match = next((m for m in INVOCATION.finditer(text) if m["spell"] == names[spell]), None)
            if match is None:
                # Pacte de la chaîne : « You learn the Find Familiar spell and can cast it … without expending a spell slot. »
                if not re.search(rf"cast (?:it|\*{re.escape(names[spell])}\*)[^.]*without expending a spell slot", text):
                    continue
                entry = {"spell": spell, "uses": "at_will"}
            else:
                entry = {"spell": spell, "uses": "long_rest" if match["once"] else "at_will"}
                if match["self"]:
                    entry["self_only"] = True
                if match["pre"]:
                    entry["precondition"] = match["pre"]
            casts["invocation/" + key] = {**entry, "minimum_class_level": option["minimum_class_level"], "class": "warlock"}
    return casts


def build_spell_package(base, spells, classes, mechanics):
    package = copy.deepcopy(base)
    package.pop("sha256", None)
    package.update(version=VERSION, vocabulary_version="4")
    package["actions"] += ["cast_spell"]
    package["bricks"]["executable"] += [b for b in SPELL_BRICKS if b not in package["bricks"]["executable"]]
    rules = mechanics["rules"]["spellcasting"]
    package["spellcasting"] = {
        "save_dc_base": rules["save_dc_base"], "attack_base": rules["attack_base"],
        "class_ability": {cls: ABBREVIATIONS[ability] for cls, ability in sorted(rules["class_ability"].items())},
        "focus": class_focus(classes), "component_pouch": "equipment/component-pouch",
        "pact_magic": {"class": "warlock", "slot_level_by_class_level": pact_slot_levels(classes)},
        "free_casts": invocation_casts(classes, mechanics, spells),
        "max_slot_level": 9, "cantrip_upgrade_by": "character_level"}
    package["rules"].update({
        "casting_spells": {"section": "spells/casting-spells"}, "spellcasting_focus": {"entity": "glossary_term/spellcasting-focus"},
        "component_pouch": {"section": "equipment/spellcasting"}, "concentration": {"entity": "glossary_term/concentration"},
        "cantrip": {"entity": "glossary_term/cantrip"}, "spell_attack": {"entity": "glossary_term/spell-attack"},
        "ritual": {"entity": "glossary_term/ritual"}})
    package["labels"].update({
        "cast_spell": {"en": "Cast a spell", "fr": "Lancer un sort"},
        "cost/spell_slot": {"en": "Spell slot", "fr": "Emplacement de sort"},
        "cost/pact_slot": {"en": "Pact Magic slot", "fr": "Emplacement de magie de pacte"},
        "cost/free": {"en": "No spell slot", "fr": "Sans emplacement"},
        "cost/cantrip": {"en": "Cantrip (no cost)", "fr": "Sort mineur (sans coût)"},
        "cost/ritual": {"en": "Ritual (no slot, +10 minutes)", "fr": "Rituel (sans emplacement, +10 minutes)"}})
    recipes = spell_recipes(spells, AUTHOR, DATE, VERSION)
    clash = set(recipes) & set(package["recipes"])
    if clash:
        raise ValueError(f"Spell recipe ids clash with existing recipes: {sorted(clash)[:3]}")
    package["recipes"].update(recipes)
    return package
