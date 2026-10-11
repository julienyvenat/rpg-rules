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
        "rarity_header": "Rarity",
        # Intertitres « ***Nom (Rare).*** » des objets à rareté variable (Ioun Stone, Figurine…).
        "run_in_rarity": re.compile(r"^\*\*\*[^*\n]*\((Very Rare|Uncommon|Common|Rare|Legendary|Artifact)\)\.\*\*\*", re.M),
        "rarity": re.compile(r"(Very Rare|Uncommon|Common|Rare|Legendary|Artifact)(?: \((?!Requires)(?P<variant>[^)]*)\))?"),
        "attunement": re.compile(r"\(Requires Attunement(?: by (?P<by>[^)]*))?\)"),
        "classes": {c.capitalize(): c for c in CLASSES},
        "class_list": re.compile(r"^an? |,? or |, "),
        "continues": re.compile(r"(?:,| or| Very| Rarity| \(Requires)$"),
        "type_re": None,
    },
    "fr": {
        "section": "Objets magiques de A à Z",
        "types": {
            "Armure": "armor", "Potion": "potion", "Anneau": "ring", "Sceptre": "rod", "Parchemin": "scroll",
            "Bâton": "staff", "Baguette": "wand", "Arme": "weapon", "Objet merveilleux": "wondrous_item",
        },
        "rarities": {
            "courant": "common", "courante": "common", "peu courant": "uncommon", "peu courante": "uncommon",
            "rare": "rare", "très rare": "very_rare", "légendaire": "legendary", "Artefact": "artifact",
        },
        "varies": "rareté variable",
        "rarity_header": "Rareté",
        "run_in_rarity": re.compile(
            r"^\*\*\*[^*\n]*\((très rare|peu courante?|courante?|rare|légendaire|Artefact)\)\.\*\*\*", re.M
        ),
        "rarity": re.compile(
            r"\b(très rare|peu courante?|courante?|rare|légendaire|Artefact)\b(?: \((?!Harmonisation)(?P<variant>[^)]*)\))?"
        ),
        "attunement": re.compile(r"\(Harmonisation requise(?: avec (?P<by>[^)]*))?\)"),
        "classes": {
            "Barbare": "barbarian", "Barde": "bard", "Clerc": "cleric", "Druide": "druid", "Guerrier": "fighter",
            "Moine": "monk", "Paladin": "paladin", "Rôdeur": "ranger", "Roublard": "rogue",
            "Ensorceleur": "sorcerer", "Occultiste": "warlock", "Magicien": "wizard",
        },
        "class_list": re.compile(r"^(?:un|une) |,? ou |, "),
        "continues": None,
        "type_re": re.compile(
            r"^(?P<type>[^,(]+?)(?: \((?P<detail>.*?)\))?,? "
            r"(?P<rest>(?:rareté variable|Artefact|courante?|peu courante?|très rare|rare|légendaire)\b.*)$"
        ),
    },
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
    return text, k


def varies_rarities(tables: list[dict], text_md: str, kw: dict) -> list[str]:
    """Raretés d'un objet « Rarity Varies » : colonne « Rarity » des tableaux et intertitres du texte."""
    found: set[str] = set()
    by_case = {k.casefold(): v for k, v in kw["rarities"].items()}  # cellules « Peu courante », « Très rare »
    for t in tables:
        if kw["rarity_header"] in t["header"]:
            col = t["header"].index(kw["rarity_header"])
            found.update(by_case[r[col].casefold()] for r in t["rows"] if r[col].casefold() in by_case)
    found.update(kw["rarities"][m] for m in kw["run_in_rarity"].findall(text_md))
    return sorted(found, key=RARITIES.index)


def parse_type_line(text: str, kw: dict) -> dict:
    if kw["type_re"] is not None:
        m = kw["type_re"].match(text)
        rest = m.group("rest") if m else ""
    else:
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
        text_md = lines_to_markdown(lines[k:end], lang)
        loc = parsed["localized"] | {"tables": md_tables(text_md)}
        if parsed["data"]["rarity"] == "varies" and not parsed["data"]["rarities"]:
            parsed["data"]["rarities"] = varies_rarities(loc["tables"], text_md, kw)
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
