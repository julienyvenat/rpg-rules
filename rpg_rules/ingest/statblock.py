"""Stat blocks (créatures) : détection, découpage en champs et rendu Markdown.

Un stat block commence par un titre GillSans-SemiBold 14,77 suivi d'une ligne Optima-Italic 9
(« Large Aberration, Lawful Evil ») et continue tant que les lignes sont dans les polices propres
aux stat blocks (Optima, GillSans 6 « MOD SAVE », GillSans 12 pour les rubriques, petites
capitales des caractéristiques). Le même code sert aux monstres et aux stat blocks présents
dans les sorts et les objets magiques.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .extract import Line, join_pair, normalize_space
from .markdown import Runs, _escape

STATBLOCK_TITLE_SIZE = 14.77
ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]
# Libellés de caractéristiques de toutes les langues (la langue exacte est vérifiée par kw["abilities"]).
_ABILITY_ROW = re.compile(r"(Str|Dex|Con|Int|Wis|Cha|For|Sag)\s+(\d+)\s*([+−-]?\s*\d+)\s+([+−-]?\s*\d+)")

KEYWORDS: dict[str, dict] = {
    "en": {
        "properties": {
            "AC": "ac",
            "HP": "hp",
            "Speed": "speed",
            "Skills": "skills",
            "Resistances": "resistances",
            "Vulnerabilities": "vulnerabilities",
            "Immunities": "immunities",
            "Gear": "gear",
            "Senses": "senses",
            "Languages": "languages",
            "CR": "cr",
        },
        "inline": {"Initiative": "initiative"},
        "blocks": {
            "Traits": "traits",
            "Actions": "actions",
            "Bonus Actions": "bonus_actions",
            "Reactions": "reactions",
            "Legendary Actions": "legendary_actions",
        },
        "abilities": {"Str": "str", "Dex": "dex", "Con": "con", "Int": "int", "Wis": "wis", "Cha": "cha"},
        "ability_header": "Ability",
        "score_header": "Score",
        "mod_header": "Mod",
        "save_header": "Save",
    },
    "fr": {
        "properties": {
            "CA": "ac",
            "Pv": "hp",
            "Vitesse": "speed",
            "Compétences": "skills",
            "Résistances": "resistances",
            "Vulnérabilités": "vulnerabilities",
            "Immunités": "immunities",
            "Équipement": "gear",
            "Sens": "senses",
            "Langues": "languages",
            "FP": "cr",
        },
        "inline": {"Initiative": "initiative"},
        "blocks": {
            "Traits": "traits",
            "Actions": "actions",
            "Actions Bonus": "bonus_actions",
            "Réactions": "reactions",
            "Actions Légendaires": "legendary_actions",
        },
        "abilities": {"For": "str", "Dex": "dex", "Con": "con", "Int": "int", "Sag": "wis", "Cha": "cha"},
        "ability_header": "Caractéristique",
        "score_header": "Valeur",
        "mod_header": "Mod",
        "save_header": "JS",
    },
}
BLOCK_ORDER = ["traits", "actions", "bonus_actions", "reactions", "legendary_actions"]


def is_statblock_title(lines: list[Line], i: int) -> bool:
    l = lines[i]
    if not (l.font.startswith("GillSans-SemiBold") and abs(l.size - STATBLOCK_TITLE_SIZE) < 0.05):
        return False
    j = i + 1
    while j < len(lines) and lines[j].font == l.font and lines[j].size == l.size:
        j += 1
    return j < len(lines) and lines[j].font.startswith("Optima-Italic") and lines[j].size < 9.3


def _is_block_line(l: Line) -> bool:
    if l.font.startswith("Optima"):
        return True
    if l.font == "GillSans" and l.size in (6.0, 12.0):
        return True
    return l.font.startswith("GillSans-SemiBold-SC700") and l.size < 10.5 and bool(_ABILITY_ROW.search(l.text))


def statblock_end(lines: list[Line], i: int, hi: int) -> int:
    j = i + 1
    while j < hi and lines[j].font == lines[i].font and lines[j].size == lines[i].size:
        j += 1
    while j < hi and _is_block_line(lines[j]):
        j += 1
    return j


@dataclass
class Entry:
    name: str
    lines: list[Line] = field(default_factory=list)
    name_done: bool = True

    def text_md(self) -> str:
        paras: list[Runs] = []
        for l in self.lines:
            # Les listes de sorts (« At Will: », « 1/Day Each: ») sont en Optima-Bold : nouvelle puce.
            if not paras or (l.main.font.startswith("Optima-Bold") and not l.main.italic):
                paras.append(Runs())
            paras[-1].add_line(l)
        out = [p.markdown() for p in paras if p.items]
        return "\n\n".join(out[:1] + ["- " + p for p in out[1:]])


@dataclass
class StatBlock:
    name: str
    meta: str
    page: int
    properties: dict[str, str]
    abilities: dict[str, dict]
    blocks: dict[str, list[dict]]
    legendary_intro: str | None
    start: int
    end: int
    property_order: list[str]


def _split_entry_name(l: Line) -> tuple[str, Line]:
    """Sépare le nom en gras italique (« Bite. ») du reste de la ligne."""
    name = ""
    rest = []
    taking = True
    for sp in l.spans:
        if taking and sp.font.startswith("Optima-BoldItalic"):
            name += sp.text
            continue
        if taking and not sp.text.strip() and not name.strip():
            continue
        taking = False
        rest.append(sp)
    name = normalize_space(name)
    rest_line = Line(page=l.page, column=l.column, y=l.y, spans=rest) if rest else None
    return name, rest_line


def _signed(text: str) -> int:
    return int(text.replace("−", "-").replace(" ", ""))


def parse_statblock(lines: list[Line], i: int, hi: int, lang: str = "en") -> StatBlock:
    kw = KEYWORDS[lang]
    end = statblock_end(lines, i, hi)
    title_font, title_size = lines[i].font, lines[i].size
    name = lines[i].text
    j = i + 1
    while j < end and lines[j].font == title_font and lines[j].size == title_size:
        name = join_pair(name, lines[j].text)
        j += 1
    meta = ""
    while j < end and lines[j].font.startswith("Optima-Italic") and lines[j].size < 9.3:
        meta = join_pair(meta, lines[j].text)
        j += 1
    properties: dict[str, str] = {}
    order: list[str] = []
    abilities: dict[str, dict] = {}
    blocks: dict[str, list[dict]] = {}
    legendary_intro = ""
    current_prop: str | None = None
    current_block: str | None = None
    entry: Entry | None = None
    entries: list[Entry] = []

    def flush_entry():
        nonlocal entry
        if entry is not None and current_block is not None:
            blocks.setdefault(current_block, []).append({"name": entry.name, "text_md": entry.text_md()})
        entry = None

    for l in lines[j:end]:
        text = l.text
        if l.font == "GillSans" and l.size == 6.0:
            continue
        if l.font.startswith("GillSans-SemiBold-SC700"):
            for m in _ABILITY_ROW.finditer(text):
                abilities[kw["abilities"][m.group(1)]] = {
                    "score": int(m.group(2)),
                    "mod": _signed(m.group(3)),
                    "save": _signed(m.group(4)),
                }
            current_prop = None
            continue
        if l.font == "GillSans" and l.size == 12.0:
            flush_entry()
            key = kw["blocks"].get(text)
            if key is None:
                raise ValueError(f"{name}: rubrique de stat block inconnue {text!r}")
            current_block = key
            current_prop = None
            continue
        if current_block is None:
            first = l.spans[0].text.strip()
            if l.main.font.startswith("Optima-Bold") and first in kw["properties"]:
                # Une ligne peut porter plusieurs propriétés (« AC 17 Initiative +7 (17) »).
                parts: list[list[str]] = []
                for sp in l.spans:
                    label = sp.text.strip()
                    if sp.font.startswith("Optima-Bold") and (label in kw["properties"] or label in kw["inline"]):
                        key = kw["properties"].get(label) or kw["inline"][label]
                        parts.append([key, ""])
                    elif parts:
                        parts[-1][1] += sp.text
                for key, value in parts:
                    properties[key] = normalize_space(value)
                    order.append(key)
                    current_prop = key
                continue
            if current_prop is not None:
                properties[current_prop] = join_pair(properties[current_prop], text)
                continue
            raise ValueError(f"{name}: ligne inattendue avant les rubriques : {text!r}")
        if current_block == "legendary_actions" and l.font.startswith("Optima-Italic") and l.size < 9.3 and entry is None:
            legendary_intro = join_pair(legendary_intro, text)
            continue
        if l.main.font.startswith("Optima-BoldItalic"):
            ename, rest = _split_entry_name(l)
            if entry is not None and not entry.lines and not entry.name_done:
                # Nom replié sur deux lignes (fréquent en FR) : la première ligne ne finit pas par « . ».
                entry.name = join_pair(entry.name, ename.rstrip(".").strip())
                entry.name_done = ename.endswith(".")
                if rest is not None:
                    entry.lines.append(rest)
                continue
            flush_entry()
            entry = Entry(name=ename.rstrip(".").strip(), name_done=ename.endswith("."))
            if rest is not None:
                entry.lines.append(rest)
            entries.append(entry)
            continue
        if entry is None:
            raise ValueError(f"{name}: texte hors entrée dans {current_block} : {text!r}")
        entry.lines.append(l)
    flush_entry()
    return StatBlock(
        name=name,
        meta=meta,
        page=lines[i].page,
        properties=properties,
        abilities=abilities,
        blocks=blocks,
        legendary_intro=legendary_intro or None,
        start=i,
        end=end,
        property_order=order,
    )


def _fmt_signed(v: int) -> str:
    return f"+{v}" if v >= 0 else f"−{-v}"


def render_markdown(sb: StatBlock, lang: str = "en", heading: str | None = None) -> str:
    kw = KEYWORDS[lang]
    labels = {v: k for k, v in kw["properties"].items()} | {v: k for k, v in kw["inline"].items()}
    out: list[str] = []
    if heading:
        out.append(f"{heading} {_escape(sb.name)}")
    if sb.meta:
        out.append(f"*{_escape(sb.meta)}*")

    def prop(key: str) -> str:
        return f"**{labels[key]}** {_escape(sb.properties[key])}"

    head = [k for k in sb.property_order if k in ("ac", "initiative", "hp", "speed")]
    rest = [k for k in sb.property_order if k not in head]
    lines = []
    for k in head:
        if k == "initiative" and lines:
            lines[-1] += " · " + prop(k)
        else:
            lines.append(prop(k))
    out.extend(lines)
    if sb.abilities:
        ab_label = {v: k for k, v in kw["abilities"].items()}
        table = [
            f"| {kw['ability_header']} | {kw['score_header']} | {kw['mod_header']} | {kw['save_header']} |",
            "| --- | --- | --- | --- |",
        ]
        for a in ABILITIES:
            if a in sb.abilities:
                v = sb.abilities[a]
                table.append(f"| {ab_label[a]} | {v['score']} | {_fmt_signed(v['mod'])} | {_fmt_signed(v['save'])} |")
        out.append("\n".join(table))
    out.extend(prop(k) for k in rest)
    for block in BLOCK_ORDER:
        if block not in sb.blocks and not (block == "legendary_actions" and sb.legendary_intro):
            continue
        label = {v: k for k, v in kw["blocks"].items()}[block]
        out.append(f"#### {label}")
        if block == "legendary_actions" and sb.legendary_intro:
            out.append(f"*{_escape(sb.legendary_intro)}*")
        for e in sb.blocks.get(block, []):
            text = e["text_md"]
            out.append(f"***{_escape(e['name'])}.*** {text}".rstrip())
    return "\n\n".join(out)
