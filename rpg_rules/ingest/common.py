"""Outils partagés par les analyseurs de types d'entités."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..core.slug import slugify
from .extract import Line, join_pair
from .markdown import line_kind
from .sections import SectionNode


class ParseError(ValueError):
    pass


@dataclass
class TypeResult:
    """Résultat d'un analyseur : entités, référence de décompte et lignes consommées."""

    key: str
    entities: list[dict]
    expected: int
    expected_source: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    claimed: set[int] = field(default_factory=set)
    details: dict = field(default_factory=dict)


def node_by_title(nodes: list[SectionNode], title: str, parent_title: str | None = None) -> SectionNode:
    titles = {n.id: n.title for n in nodes}
    for n in nodes:
        if n.title == title and (parent_title is None or titles.get(n.parent_id) == parent_title):
            return n
    raise ParseError(f"section du sommaire introuvable : {title!r}")


def children(nodes: list[SectionNode], node: SectionNode) -> list[SectionNode]:
    return [n for n in nodes if n.parent_id == node.id]


def own_range(nodes: list[SectionNode], node: SectionNode, total: int) -> tuple[int, int]:
    """Lignes propres à la section (jusqu'à la section suivante du sommaire, quelle qu'elle soit)."""
    idx = nodes.index(node)
    return node.heading_end, nodes[idx + 1].start if idx + 1 < len(nodes) else total


def subtree_range(nodes: list[SectionNode], node: SectionNode, total: int) -> tuple[int, int]:
    """Lignes de la section et de toutes ses sous-sections."""
    idx = nodes.index(node)
    for n in nodes[idx + 1:]:
        if n.depth <= node.depth:
            return node.heading_end, n.start
    return node.heading_end, total


def is_heading(l: Line, size: float | None = None) -> bool:
    return line_kind(l) == "heading" and (size is None or abs(l.size - size) < 0.05)


def heading_text(lines: list[Line], i: int) -> tuple[str, int]:
    """Texte d'un titre éventuellement sur plusieurs lignes ; renvoie (texte, index suivant)."""
    text = lines[i].text
    j = i + 1
    while (
        j < len(lines)
        and is_heading(lines[j], lines[i].size)
        and lines[j].page == lines[i].page
        and lines[j].column == lines[i].column
        and 0 < lines[j].y - lines[j - 1].y <= lines[i].size * 1.4
    ):
        text = join_pair(text, lines[j].text)
        j += 1
    return text, j


def headings(lines: list[Line], lo: int, hi: int, size: float) -> list[tuple[int, int, str]]:
    """Titres d'une taille donnée dans [lo, hi) : (début, fin du titre, texte)."""
    out = []
    i = lo
    while i < hi:
        if is_heading(lines[i], size):
            text, j = heading_text(lines, i)
            out.append((i, j, text))
            i = j
        else:
            i += 1
    return out


def make_entity(
    etype: str,
    name: str,
    edition_id: str,
    section_id: str,
    lang: str,
    data: dict,
    localized: dict,
    text_md: str,
    page: int,
    slug: str | None = None,
) -> dict:
    return {
        "id": f"{etype}/{slug or slugify(name)}",
        "type": etype,
        "edition_id": edition_id,
        "section_id": section_id,
        "name": {lang: name},
        "data": data,
        "localized": {lang: localized},
        "text_md": {lang: text_md},
        "page": {lang: page},
        "refs": [],
    }


_CELL_SPLIT = re.compile(r"(?<!\\)\|")


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def md_tables(md: str) -> list[dict]:
    """Relit les tableaux Markdown produits par lines_to_markdown : [{caption, header, rows}]."""
    out = []
    blocks = md.split("\n\n")
    for n, block in enumerate(blocks):
        rows = block.split("\n")
        if len(rows) < 2 or not rows[0].startswith("| ") or not re.fullmatch(r"\|( --- \|)+", rows[1]):
            continue

        def cells(r: str) -> list[str]:
            return [_unescape(c.strip()) for c in _CELL_SPLIT.split(r.strip())[1:-1]]

        caption = None
        if n > 0 and re.fullmatch(r"\*\*.+\*\*", blocks[n - 1]):
            caption = _unescape(blocks[n - 1][2:-2])
        out.append({"caption": caption, "header": cells(rows[0]), "rows": [cells(r) for r in rows[2:]]})
    return out


def strip_md(text: str) -> str:
    text = re.sub(r"(?<!\\)\*+", "", text)
    return _unescape(text)


_COST = re.compile(r"^(?P<amount>[\d,]+(?:/\d+)?)\s*(?P<unit>CP|SP|EP|GP|PP)$")
_COIN_IN_CP = {"CP": 1, "SP": 10, "EP": 50, "GP": 100, "PP": 1000}


def parse_cost(text: str) -> dict | None:
    """« 1,500 GP » -> {"amount": 1500, "unit": "gp", "cp": 150000} ; None si pas un coût simple."""
    m = _COST.match(text.strip())
    if not m:
        return None
    amount = m.group("amount").replace(",", "")
    unit = m.group("unit")
    if "/" in amount:
        a, b = amount.split("/")
        value_cp = int(a) * _COIN_IN_CP[unit] / int(b)
        amount_v: float | int = int(a) / int(b)
    else:
        amount_v = int(amount)
        value_cp = amount_v * _COIN_IN_CP[unit]
    return {"amount": amount_v, "unit": unit.lower(), "cp": value_cp}


_WEIGHT = re.compile(r"^(?P<n>\d+(?:,\d{3})*)?(?P<frac>½|1/2|1/4)?\s*lb\.(?:\s*\((?P<note>[^)]*)\))?$")


def parse_weight(text: str) -> float | None:
    """« 1½ lb. » -> 1.5 ; « 1/4 lb. » -> 0.25 ; « — » -> None."""
    m = _WEIGHT.match(text.strip())
    if not m or not (m.group("n") or m.group("frac")):
        return None
    v = float(m.group("n").replace(",", "")) if m.group("n") else 0.0
    frac = m.group("frac")
    if frac in ("½", "1/2"):
        v += 0.5
    elif frac == "1/4":
        v += 0.25
    return v
