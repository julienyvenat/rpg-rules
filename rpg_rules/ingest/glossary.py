"""Glossaire des règles : états (« [Condition] ») et autres termes."""
from __future__ import annotations

import re

from .common import TypeResult, headings, make_entity, node_by_title, strip_md, subtree_range
from .extract import Line
from .markdown import lines_to_markdown
from .sections import SectionNode

KEYWORDS: dict[str, dict] = {
    "en": {
        "section": "Rules Glossary",
        "definitions": "Rules Definitions",
        "tag": re.compile(r"^(?P<name>.+?)\s*\[(?P<tags>[^\]]+)\]$"),
        "condition_tag": "Condition",
        "condition_entry": "Condition",
        "condition_list": re.compile(r"defines these conditions:\s*\n\n(?P<list>[^\n]+)"),
    }
}
TAGS = {"Action": "action", "Area of Effect": "area_of_effect", "Attitude": "attitude", "Condition": "condition", "Hazard": "hazard"}


def parse_glossary(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> tuple[TypeResult, TypeResult]:
    kw = KEYWORDS[lang]
    node = node_by_title(nodes, kw["section"])
    lo, hi = subtree_range(nodes, node, len(lines))
    defs = next((i for i, _, t in headings(lines, lo, hi, 18.0) if t == kw["definitions"]), None)
    if defs is None:
        raise ValueError(f"titre « {kw['definitions']} » introuvable")
    hs = headings(lines, defs, hi, 12.0)
    conditions, terms = [], []
    errors: list[str] = []
    claimed: set[int] = set()
    condition_list: list[str] = []
    for n, (start, after, title) in enumerate(hs):
        end = hs[n + 1][0] if n + 1 < len(hs) else hi
        claimed.update(range(start, end))
        m = kw["tag"].match(title)
        name, tags = (m.group("name"), [t.strip() for t in m.group("tags").split(",")]) if m else (title, [])
        unknown = [t for t in tags if t not in TAGS]
        if unknown:
            errors.append(f"{title}: étiquette inconnue {unknown}")
            continue
        text_md = lines_to_markdown(lines[after:end])
        is_condition = kw["condition_tag"] in tags
        etype = "condition" if is_condition else "glossary_term"
        data = {"tags": [TAGS[t] for t in tags]}
        loc = {"title": title, "tags": tags}
        if name == kw["condition_entry"] and not tags:
            cm = kw["condition_list"].search(text_md)
            if cm:
                condition_list = strip_md(cm.group("list")).split()
        ent = make_entity(etype, name, edition_id, node.id, lang, data, loc, text_md, lines[start].page)
        (conditions if is_condition else terms).append(ent)
    if not condition_list:
        errors.append("liste des états introuvable dans l'entrée « Condition »")
    names = {c["name"][lang] for c in conditions}
    for c in condition_list:
        if c not in names:
            errors.append(f"état listé dans « Condition » sans entrée [Condition] : {c}")
    for c in sorted(names - set(condition_list)):
        errors.append(f"entrée [Condition] absente de la liste de « Condition » : {c}")
    cond = TypeResult(
        key="condition",
        entities=conditions,
        expected=len(condition_list),
        expected_source="liste des états de l'entrée « Condition » du Rules Glossary",
        errors=errors,
        claimed=claimed,
    )
    term = TypeResult(
        key="glossary_term",
        entities=terms,
        expected=len(hs) - len(condition_list),
        expected_source="titres 12 pt sous « Rules Definitions » (section « Rules Glossary » du sommaire), moins les états",
        details={"glossary_headings": len(hs)},
    )
    return cond, term
