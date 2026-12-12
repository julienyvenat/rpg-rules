"""Origines : espèces (« Character Species ») et historiques (« Character Backgrounds »)."""
from __future__ import annotations

import re

from ..core.slug import slugify
from .common import TypeResult, children, make_entity, node_by_title, own_range
from .extract import Line, join_pair, normalize_space
from .markdown import _escape, lines_to_markdown
from .monsters import KEYWORDS as MONSTER_KEYWORDS
from .sections import SectionNode
from .units import m_to_ft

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
        "darkvision": ("Darkvision", re.compile(r"Darkvision with a range of (?P<n>\d+) feet")),
        "colon": ":",
        "creature_types": None,
        "size_re": re.compile(r"[A-Z][a-z]+"),
        "skill_names": None,
        "feat": re.compile(r"^(?P<name>.+?)(?: \((?P<variant>[A-Z][^)]*)\))?(?: \(see .*\))?$"),
        "and": re.compile(r",\s*(?:and\s+)?|\s+and\s+"),
        "choose": re.compile(r"^Choose "),
        "options": re.compile(r"\((?P<letter>[A-Z])\)\s*(?P<items>.*?)(?=;\s*or\s*\([A-Z]\)|$)"),
        "trait": re.compile(r"^\*\*\*(?P<name>.+?)\.\*\*\*\s*"),
    },
    "fr": {
        "species_section": "Espèces des personnages",
        "backgrounds_section": "Historiques de personnage",
        "fields": {
            "Type de créature": "creature_type",
            "Catégorie de taille": "size",
            "Vitesse": "speed",
            "Valeurs de caractéristique": "ability_scores",
            "Don": "feat",
            "Maîtrises de compétence": "skill_proficiencies",
            "Maîtrise d’outils": "tool_proficiency",
            "Équipement": "equipment",
        },
        "abilities": {
            "Force": "strength", "Dextérité": "dexterity", "Constitution": "constitution",
            "Intelligence": "intelligence", "Sagesse": "wisdom", "Charisme": "charisma",
        },
        "sizes": MONSTER_KEYWORDS["fr"]["sizes"],
        "feet": re.compile(r"^(?P<m>\d+(?:,\d+)?) m$"),
        "darkvision": ("Vision dans le noir", re.compile(r"Vision dans le noir sur (?P<m>\d+(?:,\d+)?) m")),
        "colon": " :",
        "creature_types": {"Humanoïde": "humanoid"},
        "size_re": re.compile(r"\b(?:TP|P|M|G|TG|Gig)\b(?= \()"),
        "skill_names": MONSTER_KEYWORDS["fr"]["skill_names"],
        "feat": re.compile(r"^(?P<name>.+?)(?: \((?P<variant>[A-Z][^)]*)\))?(?: \(cf\. .*\))?$"),
        "and": re.compile(r",\s*(?:et\s+)?|\s+et\s+"),
        "choose": re.compile(r"^Choisissez "),
        "options": re.compile(r"\((?P<letter>[A-Z])\)\s*(?P<items>.*?)(?=\s*;\s*ou\s*\([A-Z]\)|$)"),
        "trait": re.compile(r"^\*\*\*(?P<name>.+?)\.\*\*\*\s*"),
    },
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
        if label.endswith(":") and label[:-1].strip() in kw["fields"]:
            last = kw["fields"][label[:-1].strip()]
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
    body = "\n\n".join(f"**{_escape(label)}{kw['colon']}** {_escape(f[key])}" for label, key in kw["fields"].items() if key in f)
    return body + ("\n\n" + text_md if text_md else "")


def _darkvision(traits: list[dict], kw: dict) -> int | None:
    name, pattern = kw["darkvision"]
    for trait in traits:
        found = pattern.search(trait["text_md"]) if trait["name"] == name else None
        if found:
            return m_to_ft(found.group("m")) if "m" in found.groupdict() else int(found.group("n"))
    return None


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
        text_md = lines_to_markdown(lines[k:hi], lang)
        intro, traits = split_traits(text_md, kw)
        sizes = sorted({kw["sizes"][w] for w in kw["size_re"].findall(f["size"]) if w in kw["sizes"]}, key=SIZES.index)
        speed = kw["feet"].match(f["speed"])
        ctype = f["creature_type"].lower() if kw["creature_types"] is None else kw["creature_types"].get(f["creature_type"])
        if not sizes or not speed or not ctype:
            errors.append(f"{node.title}: taille ou vitesse illisible {f!r}")
            continue
        data = {
            "creature_type": ctype,
            "size": sizes,
            "speed": m_to_ft(speed.group("m")) if "m" in speed.groupdict() else int(speed.group("n")),
            "trait_count": len(traits),
            # Vision dans le noir (CDC Murs, portes, vision et éclairage, MV-15) : portée en pieds, None sans ce trait.
            "darkvision_ft": _darkvision(traits, kw),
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
        names = [x for x in kw["and"].split(f["skill_proficiencies"]) if x]
        if kw["skill_names"] is None:
            skills = sorted(slugify(x).replace("-", "_") for x in names)
        elif all(x in kw["skill_names"] for x in names):
            skills = sorted(kw["skill_names"][x] for x in names)
        else:
            errors.append(f"{node.title}: compétences illisibles {f['skill_proficiencies']!r}")
            continue
        tool = f["tool_proficiency"]
        text_md = lines_to_markdown(lines[k:hi], lang)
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
