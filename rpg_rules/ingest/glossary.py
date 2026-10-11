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
        "tags": {
            "Action": "action", "Area of Effect": "area_of_effect", "Attitude": "attitude",
            "Condition": "condition", "Hazard": "hazard",
        },
    },
    "fr": {
        "section": "Glossaire de règles",
        "definitions": "Définitions des règles",
        "tag": re.compile(r"^(?P<name>.+?)\s*\[(?P<tags>[^\]]+)\]$"),
        "condition_tag": "État",
        "condition_entry": "État",
        "condition_list": re.compile(r"définit les états suivants\s*:\s*\n\n(?P<list>[^\n]+)"),
        "tags": {
            "Action": "action", "Zone d’effet": "area_of_effect", "Attitude": "attitude",
            "État": "condition", "Danger": "hazard",
        },
    },
}
TAGS = KEYWORDS["en"]["tags"]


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
    condition_list = ""
    for n, (start, after, title) in enumerate(hs):
        end = hs[n + 1][0] if n + 1 < len(hs) else hi
        claimed.update(range(start, end))
        m = kw["tag"].match(title)
        name, tags = (m.group("name"), [t.strip() for t in m.group("tags").split(",")]) if m else (title, [])
        unknown = [t for t in tags if t not in kw["tags"]]
        if unknown:
            errors.append(f"{title}: étiquette inconnue {unknown}")
            continue
        text_md = lines_to_markdown(lines[after:end], lang)
        is_condition = kw["condition_tag"] in tags
        etype = "condition" if is_condition else "glossary_term"
        data = {"tags": [kw["tags"][t] for t in tags]}
        loc = {"title": title, "tags": tags}
        if name == kw["condition_entry"] and not tags:
            cm = kw["condition_list"].search(text_md)
            if cm:
                condition_list = strip_md(cm.group("list"))
        ent = make_entity(etype, name, edition_id, node.id, lang, data, loc, text_md, lines[start].page)
        (conditions if is_condition else terms).append(ent)
    if not condition_list:
        errors.append(f"liste des états introuvable dans l'entrée « {kw['condition_entry']} »")
    # la liste est une suite de noms séparés par des espaces (certains noms ont plusieurs mots) : on retire
    # les noms des entrées d'état ; ce qui reste est listé sans entrée, ce qui n'a pas été retiré est absent.
    names = {c["name"][lang] for c in conditions}
    rest, listed = f" {condition_list} ", []
    for n in sorted(names, key=lambda x: (-len(x), x)):
        pattern = re.compile(r"(?<=\s)" + re.escape(n) + r"(?=\s)")
        if pattern.search(rest):
            rest = pattern.sub(" ", rest, count=1)
            listed.append(n)
    for c in rest.split():
        errors.append(f"état listé dans « {kw['condition_entry']} » sans entrée [{kw['condition_tag']}] : {c}")
    for c in sorted(names - set(listed)):
        errors.append(f"entrée [{kw['condition_tag']}] absente de la liste de « {kw['condition_entry']} » : {c}")
    cond = TypeResult(
        key="condition",
        entities=conditions,
        expected=len(listed),
        expected_source="liste des états de l'entrée « Condition » du Rules Glossary",
        errors=errors,
        claimed=claimed,
    )
    term = TypeResult(
        key="glossary_term",
        entities=terms,
        expected=len(hs) - len(listed),
        expected_source="titres 12 pt sous « Rules Definitions » (section « Rules Glossary » du sommaire), moins les états",
        details={"glossary_headings": len(hs)},
    )
    return cond, term
