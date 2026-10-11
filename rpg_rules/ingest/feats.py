"""Dons : sections « Origin / General / Fighting Style / Epic Boon Feats » du sommaire."""
from __future__ import annotations

import re

from .common import TypeResult, children, headings, make_entity, node_by_title, own_range
from .extract import Line, join_pair
from .markdown import lines_to_markdown
from .sections import SectionNode

CATEGORIES = ["origin", "general", "fighting_style", "epic_boon"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "section": "Feat Descriptions",
        "category_sections": {
            "Origin Feats": "origin",
            "General Feats": "general",
            "Fighting Style Feats": "fighting_style",
            "Epic Boon Feats": "epic_boon",
        },
        "category_line": re.compile(r"^(?P<cat>Origin|General|Fighting Style|Epic Boon) Feat(?: \(Prerequisite: (?P<pre>.*)\))?$"),
        "categories": {"Origin": "origin", "General": "general", "Fighting Style": "fighting_style", "Epic Boon": "epic_boon"},
        "repeatable": re.compile(r"\*\*\*Repeatable\.\*\*\*"),
        "level": re.compile(r"\bLevel (?P<n>\d+)\+"),
    },
    "fr": {
        "section": "Description des dons",
        "category_sections": {
            "Dons d’origines": "origin",
            "Dons généraux": "general",
            "Dons de Style de combat": "fighting_style",
            "Dons de faveur épique": "epic_boon",
        },
        "category_line": re.compile(
            r"^Don (?P<cat>d’origines|général|de Style de combat|de faveur épique)(?: \(prérequis : (?P<pre>.*)\))?$"
        ),
        "categories": {
            "d’origines": "origin", "général": "general", "de Style de combat": "fighting_style",
            "de faveur épique": "epic_boon",
        },
        "repeatable": re.compile(r"\*\*\*Répétable\.\*\*\*"),
        "level": re.compile(r"\bniveau (?P<n>\d+)\b"),
    },
}


def parse_feats(lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict) -> TypeResult:
    kw = KEYWORDS[lang]
    root = node_by_title(nodes, kw["section"])
    entities = []
    errors: list[str] = []
    claimed: set[int] = set()
    expected = 0
    per_category = {}
    for sec in children(nodes, root):
        cat = kw["category_sections"].get(sec.title)
        if cat is None:
            continue
        lo, hi = own_range(nodes, sec, len(lines))
        hs = headings(lines, lo, hi, 12.0)
        expected += len(hs)
        per_category[cat] = len(hs)
        for n, (start, after, name) in enumerate(hs):
            end = hs[n + 1][0] if n + 1 < len(hs) else hi
            claimed.update(range(start, end))
            text = ""
            k = after
            while k < end and lines[k].font.startswith("Cambria-Italic"):
                text = join_pair(text, lines[k].text)
                k += 1
                if text.count("(") == text.count(")"):
                    break
            m = kw["category_line"].match(text)
            if not m:
                errors.append(f"{name}: ligne de catégorie illisible {text!r}")
                continue
            if kw["categories"][m.group("cat")] != cat:
                errors.append(f"{name}: catégorie {m.group('cat')!r} dans la section {sec.title!r}")
            text_md = lines_to_markdown(lines[k:end], lang)
            pre = m.group("pre")
            lvl = kw["level"].search(pre or "")
            data = {
                "category": cat,
                "prerequisite_level": int(lvl.group("n")) if lvl else None,
                "has_prerequisite": pre is not None,
                "repeatable": bool(kw["repeatable"].search(text_md)),
            }
            loc = {"category_line": text, "prerequisite": pre}
            entities.append(make_entity("feat", name, edition_id, sec.id, lang, data, loc, text_md, lines[start].page))
    return TypeResult(
        key="feat",
        entities=entities,
        expected=expected,
        expected_source="titres 12 pt des quatre sections de catégorie de dons du sommaire",
        errors=errors,
        claimed=claimed,
        details={"per_category": per_category},
    )
