"""Origines : espèces (« Character Species ») et historiques (« Character Backgrounds »)."""
from __future__ import annotations

import re

from ..core.slug import slugify
from .common import TypeResult, children, make_entity, node_by_title, own_range
from .extract import Line, join_pair, normalize_space
from .markdown import _escape, lines_to_markdown
from .sections import SectionNode

ABILITIES = ["strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"]
SIZES = ["tiny", "small", "medium", "large", "huge", "gargantuan"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "species_section": "Character Species",
        "backgrounds_section": "Character Backgrounds",
        "fields": {
            "Creature Type": "creature_type",
            "Size": "size",
            "Speed": "speed",
            "Ability Scores": "ability_scores",
            "Feat": "feat",
            "Skill Proficiencies": "skill_proficiencies",
            "Tool Proficiency": "tool_proficiency",
            "Equipment": "equipment",
        },
        "abilities": {a.capitalize(): a for a in ABILITIES},
        "sizes": {s.capitalize(): s for s in SIZES},
        "feet": re.compile(r"^(?P<n>\d+) feet$"),
        "feat": re.compile(r"^(?P<name>.+?)(?: \((?P<variant>[A-Z][^)]*)\))?(?: \(see .*\))?$"),
        "and": re.compile(r",\s*(?:and\s+)?|\s+and\s+"),
        "choose": re.compile(r"^Choose "),
        "options": re.compile(r"\((?P<letter>[A-Z])\)\s*(?P<items>.*?)(?=;\s*or\s*\([A-Z]\)|$)"),
        "trait": re.compile(r"^\*\*\*(?P<name>.+?)\.\*\*\*\s*"),
    }
}


def _fields(lines: list[Line], lo: int, hi: int, kw: dict) -> tuple[dict[str, str], int]:
    """Lignes « Label: valeur » en GillSans-SemiBold 10, suivies de leurs continuations."""
    out: dict[str, str] = {}
    last = None
    k = lo
    while k < hi:
        l = lines[k]
        if not l.font.startswith("GillSans") or abs(l.size - 10.0) > 0.1:
            break
        label = normalize_space("".join(s.text for s in l.spans if s.font.startswith("GillSans-SemiBold")))
        value = normalize_space("".join(s.text for s in l.spans if not s.font.startswith("GillSans-SemiBold")))
        if label.endswith(":") and label[:-1] in kw["fields"]:
            last = kw["fields"][label[:-1]]
            out[last] = value
        elif last is not None:
            out[last] = join_pair(out[last], l.text)
        else:
            break
        k += 1
    return out, k


def split_traits(md: str, kw: dict) -> tuple[str, list[dict]]:
    intro: list[str] = []
    traits: list[dict] = []
    for para in md.split("\n\n"):
        m = kw["trait"].match(para)
        if m:
            traits.append({"name": m.group("name"), "text_md": para[m.end():]})
        elif traits:
            traits[-1]["text_md"] += "\n\n" + para
        else:
            intro.append(para)
    return "\n\n".join(intro), traits


def _equipment_options(text: str, kw: dict) -> list[dict]:
    return [
        {"option": m.group("letter"), "items": [i.strip() for i in m.group("items").split(", ") if i.strip()]}
        for m in kw["options"].finditer(text)
    ]


def _with_fields(f: dict[str, str], text_md: str, kw: dict) -> str:
    body = "\n\n".join(f"**{_escape(label)}:** {_escape(f[key])}" for label, key in kw["fields"].items() if key in f)
    return body + ("\n\n" + text_md if text_md else "")


def parse_species(lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict) -> TypeResult:
    kw = KEYWORDS[lang]
    root = node_by_title(nodes, kw["species_section"])
    entities = []
    errors: list[str] = []
    subs = children(nodes, root)
    for node in subs:
        lo, hi = own_range(nodes, node, len(lines))
        f, k = _fields(lines, lo, hi, kw)
        missing = [x for x in ("creature_type", "size", "speed") if x not in f]
        if missing:
            errors.append(f"{node.title}: champs manquants {missing}")
            continue
        text_md = lines_to_markdown(lines[k:hi])
        intro, traits = split_traits(text_md, kw)
        sizes = sorted({kw["sizes"][w] for w in re.findall(r"[A-Z][a-z]+", f["size"]) if w in kw["sizes"]}, key=SIZES.index)
        speed = kw["feet"].match(f["speed"])
        ctype = f["creature_type"].lower()
        if not sizes or not speed:
            errors.append(f"{node.title}: taille ou vitesse illisible {f!r}")
            continue
        data = {
            "creature_type": ctype,
            "size": sizes,
            "speed": int(speed.group("n")),
            "trait_count": len(traits),
        }
        loc = {
            "creature_type": f["creature_type"],
            "size": f["size"],
            "speed": f["speed"],
            "intro": intro or None,
            "traits": traits,
        }
        full = _with_fields(f, text_md, kw)
        entities.append(make_entity("species", node.title, edition_id, node.id, lang, data, loc, full, lines[node.start].page))
    return TypeResult(
        key="species",
        entities=entities,
        expected=len(subs),
        expected_source="sous-sections du sommaire sous « Character Species »",
        errors=errors,
    )


def parse_backgrounds(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> TypeResult:
    kw = KEYWORDS[lang]
    root = node_by_title(nodes, kw["backgrounds_section"])
    entities = []
    errors: list[str] = []
    subs = children(nodes, root)
    for node in subs:
        lo, hi = own_range(nodes, node, len(lines))
        f, k = _fields(lines, lo, hi, kw)
        missing = [x for x in ("ability_scores", "feat", "skill_proficiencies", "tool_proficiency", "equipment") if x not in f]
        if missing:
            errors.append(f"{node.title}: champs manquants {missing}")
            continue
        abilities = [kw["abilities"].get(a) for a in kw["and"].split(f["ability_scores"]) if a]
        if None in abilities or len(abilities) != 3:
            errors.append(f"{node.title}: caractéristiques illisibles {f['ability_scores']!r}")
            continue
        fm = kw["feat"].match(f["feat"])
        skills = [slugify(s).replace("-", "_") for s in kw["and"].split(f["skill_proficiencies"]) if s]
        tool = f["tool_proficiency"]
        text_md = lines_to_markdown(lines[k:hi])
        data = {
            "ability_scores": abilities,
            "feat": "feat/" + slugify(fm.group("name")),
            "skill_proficiencies": skills,
            "tool_proficiency_choice": bool(kw["choose"].match(tool)),
        }
        loc = {
            "ability_scores": f["ability_scores"],
            "feat": f["feat"],
            "feat_variant": fm.group("variant"),
            "skill_proficiencies": f["skill_proficiencies"],
            "tool_proficiency": tool,
            "equipment": f["equipment"],
            "equipment_options": _equipment_options(f["equipment"], kw),
        }
        full = _with_fields(f, text_md, kw)
        entities.append(make_entity("background", node.title, edition_id, node.id, lang, data, loc, full, lines[node.start].page))
    return TypeResult(
        key="background",
        entities=entities,
        expected=len(subs),
        expected_source="sous-sections du sommaire sous « Character Backgrounds »",
        errors=errors,
    )
