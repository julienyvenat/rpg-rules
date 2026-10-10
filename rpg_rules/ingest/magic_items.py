"""Objets magiques : entrées de « Magic Items A–Z »."""
from __future__ import annotations

import re

from .common import TypeResult, headings, make_entity, md_tables, node_by_title, subtree_range
from .extract import Line, join_pair
from .markdown import lines_to_markdown
from .sections import SectionNode

RARITIES = ["common", "uncommon", "rare", "very_rare", "legendary", "artifact"]
ITEM_TYPES = ["armor", "potion", "ring", "rod", "scroll", "staff", "wand", "weapon", "wondrous_item"]
CLASSES = ["barbarian", "bard", "cleric", "druid", "fighter", "monk", "paladin", "ranger", "rogue", "sorcerer", "warlock", "wizard"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "section": "Magic Items A–Z",
        "types": {
            "Armor": "armor", "Potion": "potion", "Ring": "ring", "Rod": "rod", "Scroll": "scroll",
            "Staff": "staff", "Wand": "wand", "Weapon": "weapon", "Wondrous Item": "wondrous_item",
        },
        "rarities": {
            "Common": "common", "Uncommon": "uncommon", "Rare": "rare", "Very Rare": "very_rare",
            "Legendary": "legendary", "Artifact": "artifact",
        },
        "varies": "Rarity Varies",
        "rarity": re.compile(r"(Very Rare|Uncommon|Common|Rare|Legendary|Artifact)(?: \((?!Requires)(?P<variant>[^)]*)\))?"),
        "attunement": re.compile(r"\(Requires Attunement(?: by (?P<by>[^)]*))?\)"),
        "classes": {c.capitalize(): c for c in CLASSES},
        "class_list": re.compile(r"^an? |,? or |, "),
        "continues": re.compile(r"(?:,| or| Very| Rarity| \(Requires)$"),
    }
}


def _type_line(lines: list[Line], k: int, hi: int, kw: dict) -> tuple[str, int]:
    text = ""
    while k < hi:
        l = lines[k]
        spans = [s for s in l.spans if s.text.strip()]
        if not spans or not all(s.italic for s in spans):
            break
        text = join_pair(text, l.text)
        k += 1
        if text.count("(") == text.count(")") and not kw["continues"].search(text):
            break
    return text, k


def parse_type_line(text: str, kw: dict) -> dict:
    head, sep, rest = text.partition("), ") if text.split(",")[0].count("(") else text.partition(", ")
    if sep == "), ":
        head += ")"
    m = re.match(r"^(?P<type>[A-Za-z ]+?)(?: \((?P<detail>.*)\))?$", head)
    if not m or m.group("type") not in kw["types"]:
        raise ValueError(f"type d'objet inconnu : {text!r}")
    att = kw["attunement"].search(rest)
    rarity_text = kw["attunement"].sub("", rest).strip()
    variants = []
    if rarity_text.startswith(kw["varies"]):
        rarities: list[str] = []
        rarity = "varies"
    else:
        for r in kw["rarity"].finditer(rarity_text):
            variants.append({"rarity": kw["rarities"][r.group(1)], "variant": r.group("variant")})
        rarities = sorted({v["rarity"] for v in variants}, key=RARITIES.index)
        if not rarities:
            raise ValueError(f"rareté inconnue : {text!r}")
        rarity = rarities[0] if len(rarities) == 1 else "varies"
    by = att.group("by") if att and att.group("by") else None
    classes = None
    if by:
        parts = [p for p in kw["class_list"].split(by) if p]
        keys = [kw["classes"].get(p) for p in parts]
        if all(keys):
            classes = sorted(set(keys), key=CLASSES.index)
    return {
        "data": {
            "item_type": kw["types"][m.group("type")],
            "rarity": rarity,
            "rarities": rarities,
            "attunement": att is not None,
            "attunement_classes": classes,
        },
        "localized": {
            "type_line": text,
            "item_type_detail": m.group("detail"),
            "rarity_variants": [v for v in variants if v["variant"]],
            "attunement_condition": by,
        },
    }


def parse_magic_items(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> TypeResult:
    kw = KEYWORDS[lang]
    node = node_by_title(nodes, kw["section"])
    lo, hi = subtree_range(nodes, node, len(lines))
    hs = headings(lines, lo, hi, 12.0)
    entities = []
    errors: list[str] = []
    claimed: set[int] = set()
    for n, (start, after, name) in enumerate(hs):
        end = hs[n + 1][0] if n + 1 < len(hs) else hi
        claimed.update(range(start, end))
        type_text, k = _type_line(lines, after, end, kw)
        try:
            parsed = parse_type_line(type_text, kw)
        except ValueError as e:
            errors.append(f"{name}: {e}")
            continue
        text_md = lines_to_markdown(lines[k:end])
        loc = parsed["localized"] | {"tables": md_tables(text_md)}
        entities.append(
            make_entity("magic_item", name, edition_id, node.id, lang, parsed["data"], loc, text_md, lines[start].page)
        )
    return TypeResult(
        key="magic_item",
        entities=entities,
        expected=len(hs),
        expected_source="titres 12 pt de la section du sommaire « Magic Items A–Z » (le sommaire ne liste pas les objets)",
        errors=errors,
        claimed=claimed,
    )
