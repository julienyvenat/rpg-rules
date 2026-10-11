from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .extract import Line, join_pair, normalize_space
from .units import km_to_miles, m_to_ft
from .markdown import line_kind, lines_to_markdown
from ..core.slug import slugify

SCHOOLS = ["abjuration", "conjuration", "divination", "enchantment", "evocation", "illusion", "necromancy", "transmutation"]
CLASSES = ["bard", "cleric", "druid", "paladin", "ranger", "sorcerer", "warlock", "wizard"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "level_line": re.compile(r"^Level (?P<level>\d) (?P<school>[A-Za-z]+) \((?P<classes>[^)]*)\)$"),
        "cantrip_line": re.compile(r"^(?P<school>[A-Za-z]+) Cantrip \((?P<classes>[^)]*)\)$"),
        "labels": {
            "Casting Time": "casting_time",
            "Range": "range",
            "Components": "components",
            "Component": "components",
            "Duration": "duration",
        },
        "schools": {s.capitalize(): s for s in SCHOOLS},
        "classes": {c.capitalize(): c for c in CLASSES},
        "ritual": re.compile(r"\s+or Ritual$"),
        "or": " or ",
        "triggered": ("Reaction", "Bonus Action"),
        "higher_level": re.compile(r"\*\*\*(?:Using a Higher-Level Spell Slot|Cantrip Upgrade)\.\*\*\*"),
        "casting": [
            (re.compile(r"^Action$"), "action", None),
            (re.compile(r"^Bonus Action\b.*$"), "bonus_action", None),
            (re.compile(r"^Reaction\b.*$"), "reaction", None),
            (re.compile(r"^(?P<n>\d+) (?:minute|minutes)$"), "minute", "n"),
            (re.compile(r"^(?P<n>\d+) (?:hour|hours)$"), "hour", "n"),
        ],
        "range": [
            (re.compile(r"^Self$"), "self"),
            (re.compile(r"^Self \((?P<size>\d+)-foot(?:-radius)? (?P<shape>[A-Za-z]+)\)$"), "self"),
            (re.compile(r"^Touch$"), "touch"),
            (re.compile(r"^(?P<feet>[\d,]+) (?:foot|feet)$"), "distance"),
            (re.compile(r"^(?P<miles>[\d,]+) (?:mile|miles)$"), "distance"),
            (re.compile(r"^Sight$"), "sight"),
            (re.compile(r"^Unlimited$"), "unlimited"),
            (re.compile(r"^Special$"), "special"),
        ],
        "shapes": {"Cone": "cone", "Cube": "cube", "Cylinder": "cylinder", "Emanation": "emanation", "Line": "line", "Sphere": "sphere"},
        "concentration": re.compile(r"^Concentration,? up to (?P<rest>.+)$"),
        "duration": [
            (re.compile(r"^Instantaneous$"), "instantaneous"),
            (re.compile(r"^Until dispelled or triggered$"), "until_dispelled_or_triggered"),
            (re.compile(r"^Until dispelled$"), "until_dispelled"),
            (re.compile(r"^Special$"), "special"),
            (re.compile(r"^(?P<upto>Up to )?(?P<n>\d+) (?P<unit>round|rounds|minute|minutes|hour|hours|day|days)$"), "timed"),
        ],
        "units": {"round": "round", "minute": "minute", "hour": "hour", "day": "day"},
        "material": re.compile(r"^(?P<letters>[VSM, ]+?)\s*(?:\((?P<material>.*)\))?$"),
        "cost": re.compile(r"(?:worth (?:at least )?|\b)(?P<gp>[\d,]+)\+? GP"),
        "consumed": re.compile(r"\bconsume[sd]?\b"),
        "spell_list": re.compile(r"^(?P<cls>[A-Za-z]+) Spell List$"),
        "list_caption": re.compile(r"^(?:Cantrips \(Level 0 [A-Za-z]+ Spells\)|Level (?P<level>\d) [A-Za-z]+ Spells)$"),
    },
    "fr": {
        "wrapped_names": True,
        "level_line": re.compile(r"^(?P<school>[A-Za-zÀ-ÿ]+) du (?P<level>\d)(?:er|e) niveau \((?P<classes>[^)]*)\)$"),
        "cantrip_line": re.compile(r"^(?P<school>[A-Za-zÀ-ÿ]+) mineure? \((?P<classes>[^)]*)\)$"),
        "labels": {
            "Temps d’incantation": "casting_time",
            "Portée": "range",
            "Composantes": "components",
            "Composante": "components",
            "Durée": "duration",
        },
        "schools": {
            "Abjuration": "abjuration",
            "Invocation": "conjuration",
            "Divination": "divination",
            "Enchantement": "enchantment",
            "Évocation": "evocation",
            "Illusion": "illusion",
            "Nécromancie": "necromancy",
            "Transmutation": "transmutation",
        },
        "classes": {
            "Barde": "bard",
            "Clerc": "cleric",
            "Druide": "druid",
            "Paladin": "paladin",
            "Rôdeur": "ranger",
            "Ensorceleur": "sorcerer",
            "Occultiste": "warlock",
            "Magicien": "wizard",
        },
        "ritual": re.compile(r"\s+ou rituel$"),
        "or": " ou ",
        "triggered": ("Réaction", "action Bonus"),
        "higher_level": re.compile(r"\*\*\*(?:Emplacement de niveau supérieur|Amélioration de sort mineur)\.\*\*\*"),
        "casting": [
            (re.compile(r"^action$"), "action", None),
            (re.compile(r"^action Bonus\b.*$"), "bonus_action", None),
            (re.compile(r"^Réaction\b.*$"), "reaction", None),
            (re.compile(r"^(?P<n>\d+) minutes?$"), "minute", "n"),
            (re.compile(r"^(?P<n>\d+) heures?$"), "hour", "n"),
        ],
        "range": [
            (re.compile(r"^personnelle$"), "self"),
            (re.compile(r"^personnelle \((?P<shape>[A-Za-zÀ-ÿ]+) de (?P<size_m>\d+(?:,\d+)?) m(?: de rayon)?\)$"), "self"),
            (re.compile(r"^contact$"), "touch"),
            (re.compile(r"^(?P<m>\d+(?:,\d+)?) m$"), "distance"),
            (re.compile(r"^(?P<km>\d+(?:,\d+)?) km$"), "distance"),
            (re.compile(r"^champ de vision$"), "sight"),
            (re.compile(r"^illimitée$"), "unlimited"),
            (re.compile(r"^spéciale$"), "special"),
        ],
        "shapes": {
            "Cône": "cone", "Cube": "cube", "Cylindre": "cylinder", "Émanation": "emanation",
            "Ligne": "line", "Sphère": "sphere",
        },
        "concentration": re.compile(r"^Concentration,? jusqu’à (?P<rest>.+)$"),
        "duration": [
            (re.compile(r"^instantanée$"), "instantaneous"),
            (re.compile(r"^jusqu’à dissipation ou activation$"), "until_dispelled_or_triggered"),
            (re.compile(r"^jusqu’à dissipation$"), "until_dispelled"),
            (re.compile(r"^spéciale$"), "special"),
            (re.compile(r"^(?P<upto>jusqu’à )?(?P<n>\d+) (?P<unit>rounds?|minutes?|heures?|jours?)$"), "timed"),
        ],
        "units": {"round": "round", "minute": "minute", "heure": "hour", "jour": "day"},
        "material": re.compile(r"^(?P<letters>[VSM, ]+?)\s*(?:\((?P<material>.*)\))?$"),
        "cost": re.compile(r"(?:valeur (?:minimale )?de |au moins )(?P<gp>\d+(?:[   ]\d{3})*)\+? po"),
        "consumed": re.compile(r"\b(?:détruit|détruisent|consomm\w*)\b"),
        "spell_list": re.compile(r"^Liste des sorts (?:de |d’)(?P<cls>[A-Za-zÀ-ÿ]+)$"),
        "list_caption": re.compile(
            r"^(?:Sorts mineurs \(sorts (?:de |d’)[A-Za-zÀ-ÿ]+ du niveau 0\)|"
            r"Sorts (?:de |d’)[A-Za-zÀ-ÿ]+ du (?P<level>\d)(?:er|e) niveau)$"
        ),
    },
}


class SpellParseError(ValueError):
    pass


@dataclass
class ParsedSpell:
    entity: dict
    start: int
    end: int


def _header(lines: list[Line], i: int, kw: dict):
    name_lines = [lines[i]]
    j = i + 1
    while j < len(lines) and line_kind(lines[j]) == "heading" and lines[j].size == lines[i].size and len(name_lines) < 3:
        name_lines.append(lines[j])
        j += 1
    if j >= len(lines) or not lines[j].font.startswith("Cambria-Italic"):
        return None
    text = ""
    k = j
    while k < len(lines) and lines[k].font.startswith("Cambria-Italic") and k - j < 3:
        text = join_pair(text, lines[k].text)
        k += 1
        if text.count("(") and text.count("(") == text.count(")"):
            break
    m = kw["level_line"].match(text)
    level = None
    if m:
        level = int(m.group("level"))
    else:
        m = kw["cantrip_line"].match(text)
        if m:
            level = 0
    if m is None:
        return None
    name = ""
    for nl in name_lines:
        name = join_pair(name, nl.text)
    return name, level, m.group("school"), m.group("classes"), k


def find_spell_starts(lines: list[Line], lo: int, hi: int, lang: str = "en") -> list[int]:
    kw = KEYWORDS[lang]
    return [i for i in range(lo, hi) if line_kind(lines[i]) == "heading" and _header(lines, i, kw)]


def _fields(lines: list[Line], k: int, hi: int, kw: dict) -> tuple[dict[str, str], int]:
    fields: dict[str, str] = {}
    last = None
    while k < hi:
        l = lines[k]
        label, sep, value = l.text.partition(":")
        if sep and l.main.bold and label.strip() in kw["labels"]:
            key = kw["labels"][label.strip()]
            fields[key] = normalize_space(value)
            last = key
        elif (
            last is not None
            and not l.main.bold
            and (last != "duration" or (l.font.startswith("GillSans") and l.size < 10))
            and l.font.split("-")[0] == lines[k - 1].spans[-1].font.split("-")[0]
        ):
            fields[last] = join_pair(fields[last], l.text)
        else:
            break
        k += 1
    return fields, k


def _casting(text: str, kw: dict) -> tuple[list[dict], bool]:
    ritual = bool(kw["ritual"].search(text))
    base = kw["ritual"].sub("", text)
    if base.startswith(kw["triggered"]):
        options = [base.split(",")[0]]
    else:
        options = [re.sub(r"\s*\([^)]*\)", "", o).strip() for o in base.split(kw["or"])]
    out = []
    for opt in options:
        for rx, unit, group in kw["casting"]:
            m = rx.match(opt)
            if m:
                out.append({"amount": int(m.group(group)) if group else 1, "unit": unit})
                break
        else:
            raise SpellParseError(f"temps d'incantation inconnu : {text!r}")
    return out, ritual


def _range(text: str, kw: dict) -> dict:
    for rx, kind in kw["range"]:
        m = rx.match(text)
        if not m:
            continue
        gd = m.groupdict()
        out: dict = {"kind": kind, "feet": None, "miles": None, "area": None}
        if gd.get("feet"):
            out["feet"] = int(gd["feet"].replace(",", ""))
        if gd.get("miles"):
            out["miles"] = int(gd["miles"].replace(",", ""))
        if gd.get("m"):
            out["feet"] = m_to_ft(gd["m"])
        if gd.get("km"):
            out["miles"] = km_to_miles(gd["km"])
        if gd.get("shape"):
            shape = kw["shapes"].get(gd["shape"])
            if shape is None:
                raise SpellParseError(f"forme inconnue : {text!r}")
            size = m_to_ft(gd["size_m"]) if gd.get("size_m") else int(gd["size"])
            out["area"] = {"shape": shape, "feet": size}
        return out
    raise SpellParseError(f"portée inconnue : {text!r}")


def _duration(text: str, kw: dict) -> tuple[dict, bool]:
    concentration = False
    m = kw["concentration"].match(text)
    if m:
        concentration = True
        text = m.group("rest")
    for rx, kind in kw["duration"]:
        m = rx.match(text)
        if m:
            out: dict = {"kind": kind, "amount": None, "unit": None, "up_to": concentration}
            if kind == "timed":
                out["up_to"] = concentration or bool(m.group("upto"))
                out["amount"] = int(m.group("n"))
                out["unit"] = kw["units"][m.group("unit").rstrip("s")]
            return out, concentration
    raise SpellParseError(f"durée inconnue : {text!r}")


def _components(text: str, kw: dict) -> tuple[dict, str | None, int | None, bool]:
    m = kw["material"].match(text)
    if not m:
        raise SpellParseError(f"composantes inconnues : {text!r}")
    letters = {p.strip() for p in m.group("letters").split(",") if p.strip()}
    if not letters or not letters <= {"V", "S", "M"}:
        raise SpellParseError(f"composantes inconnues : {text!r}")
    material = m.group("material")
    comps = {"v": "V" in letters, "s": "S" in letters, "m": "M" in letters}
    if comps["m"] != (material is not None):
        raise SpellParseError(f"composante matérielle incohérente : {text!r}")
    cost = None
    consumed = False
    if material:
        c = kw["cost"].search(material)
        if c:
            cost = int(re.sub(r"[,\s\u202f\u00a0]", "", c.group("gp")))
        consumed = bool(kw["consumed"].search(material))
    return comps, material, cost, consumed


_DICE = re.compile(r"\b(\d+)d(\d+)\b")


def _dice(md: str, kw: dict) -> list[str]:
    """Dés du texte hors « aux niveaux supérieurs », triés (faces puis nombre) : l'ordre d'apparition dépend
    de la langue, pas la donnée."""
    main = kw["higher_level"].split(md)[0]
    seen = {(int(b), int(a)) for a, b in _DICE.findall(main)}
    return [f"{a}d{b}" for b, a in sorted(seen)]


def parse_spells(
    lines: list[Line], lo: int, hi: int, edition_id: str, section_id: str, lang: str = "en"
) -> list[ParsedSpell]:
    kw = KEYWORDS[lang]
    starts = find_spell_starts(lines, lo, hi, lang)
    out: list[ParsedSpell] = []
    for n, i in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else hi
        name, level, school_txt, classes_txt, k = _header(lines, i, kw)
        school = kw["schools"].get(school_txt)
        if school is None:
            raise SpellParseError(f"{name}: école inconnue {school_txt!r}")
        classes = []
        for c in classes_txt.split(","):
            key = kw["classes"].get(c.strip())
            if key is None:
                raise SpellParseError(f"{name}: classe inconnue {c!r}")
            classes.append(key)
        fields, k = _fields(lines, k, end, kw)
        missing = sorted({f for f in kw["labels"].values() if f not in fields})
        if missing:
            raise SpellParseError(f"{name}: champs manquants {missing}")
        casting, ritual = _casting(fields["casting_time"], kw)
        duration, concentration = _duration(fields["duration"], kw)
        comps, material, cost, consumed = _components(fields["components"], kw)
        text_md = lines_to_markdown(lines[k:end], lang)
        slug = slugify(name)
        entity = {
            "id": f"spell/{slug}",
            "type": "spell",
            "edition_id": edition_id,
            "section_id": section_id,
            "name": {lang: name},
            "data": {
                "level": level,
                "school": school,
                "classes": sorted(set(classes), key=CLASSES.index),
                "ritual": ritual,
                "concentration": concentration,
                "casting_time": casting,
                "range": _range(fields["range"], kw),
                "duration": duration,
                "components": comps,
                "material_cost_gp": cost,
                "material_consumed": consumed,
                "damage_dice": _dice(text_md, kw),
            },
            "localized": {
                lang: {
                    "casting_time": fields["casting_time"],
                    "range": fields["range"],
                    "components": fields["components"],
                    "material": material,
                    "duration": fields["duration"],
                }
            },
            "text_md": {lang: text_md},
            "page": {lang: lines[i].page},
            "refs": [],
        }
        out.append(ParsedSpell(entity=entity, start=i, end=end))
    return out


@dataclass(frozen=True)
class SpellListEntry:
    cls: str
    level: int
    name: str
    school: str


def parse_class_spell_list(lines: list[Line], lo: int, hi: int, cls_label: str, lang: str = "en") -> list[SpellListEntry]:
    kw = KEYWORDS[lang]
    cls = kw["classes"].get(cls_label)
    if cls is None:
        raise SpellParseError(f"classe inconnue : {cls_label!r}")
    level = None
    out: list[SpellListEntry] = []
    caption = ""
    prev_caption: Line | None = None
    for idx in range(lo, hi + 1):
        l = lines[idx] if idx < hi else None
        kind = line_kind(l) if l is not None else None
        if kind == "table_caption":
            # Légende sur deux lignes (FR) : on joint les lignes contiguës.
            caption = join_pair(caption, l.text) if prev_caption is not None else l.text
            prev_caption = l
            continue
        if prev_caption is not None:
            m = kw["list_caption"].match(caption)
            level = (int(m.group("level")) if m.group("level") else 0) if m else None
            prev_caption = None
        if l is None:
            break
        if kind == "heading":
            level = None
            continue
        if kind != "table_cell" or level is None:
            continue
        name = normalize_space("".join(s.text for s in l.spans if s.italic))
        rest = [normalize_space(s.text) for s in l.spans if not s.italic and s.text.strip()]
        if name and not rest and out and kw.get("wrapped_names"):
            # Nom sur deux lignes (FR) : la ligne de continuation n'a ni école ni colonne Spécial.
            out[-1] = replace(out[-1], name=join_pair(out[-1].name, name))
            continue
        if not name or not rest:
            continue
        school = kw["schools"].get(rest[0])
        if school is None:
            raise SpellParseError(f"école inconnue dans la liste {cls_label} : {rest[0]!r}")
        out.append(SpellListEntry(cls=cls, level=level, name=name, school=school))
    return out


_UNITS_CAST = ["action", "bonus_action", "reaction", "minute", "hour"]
_NULLABLE_INT = {"type": ["integer", "null"], "minimum": 0}

SPELL_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "rpg-rules:dnd5e-srd-5.2.1:spell",
    "title": "spell",
    "x-label": {"en": "Spell", "fr": "Sort"},
    "x-filters": [
        {"name": "level", "field": "level", "type": "integer", "op": "eq"},
        {"name": "school", "field": "school", "type": "string", "op": "eq"},
        {"name": "class", "field": "classes", "type": "string", "op": "contains"},
        {"name": "ritual", "field": "ritual", "type": "boolean", "op": "eq"},
        {"name": "concentration", "field": "concentration", "type": "boolean", "op": "eq"},
    ],
    "type": "object",
    "additionalProperties": False,
    "required": [
        "level", "school", "classes", "ritual", "concentration", "casting_time", "range",
        "duration", "components", "material_cost_gp", "material_consumed", "damage_dice",
    ],
    "properties": {
        "level": {"type": "integer", "minimum": 0, "maximum": 9},
        "school": {"enum": SCHOOLS},
        "classes": {"type": "array", "minItems": 1, "uniqueItems": True, "items": {"enum": CLASSES}},
        "ritual": {"type": "boolean"},
        "concentration": {"type": "boolean"},
        "casting_time": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["amount", "unit"],
                "properties": {"amount": {"type": "integer", "minimum": 1}, "unit": {"enum": _UNITS_CAST}},
            },
        },
        "range": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind", "feet", "miles", "area"],
            "properties": {
                "kind": {"enum": ["self", "touch", "distance", "sight", "unlimited", "special"]},
                "feet": _NULLABLE_INT,
                "miles": _NULLABLE_INT,
                "area": {
                    "type": ["object", "null"],
                    "additionalProperties": False,
                    "required": ["shape", "feet"],
                    "properties": {
                        "shape": {"enum": ["cone", "cube", "cylinder", "emanation", "line", "sphere"]},
                        "feet": {"type": "integer", "minimum": 1},
                    },
                },
            },
        },
        "duration": {
            "type": "object",
            "additionalProperties": False,
            "required": ["kind", "amount", "unit", "up_to"],
            "properties": {
                "kind": {"enum": ["instantaneous", "timed", "until_dispelled", "until_dispelled_or_triggered", "special"]},
                "amount": _NULLABLE_INT,
                "unit": {"enum": ["round", "minute", "hour", "day", None]},
                "up_to": {"type": "boolean"},
            },
        },
        "components": {
            "type": "object",
            "additionalProperties": False,
            "required": ["v", "s", "m"],
            "properties": {"v": {"type": "boolean"}, "s": {"type": "boolean"}, "m": {"type": "boolean"}},
        },
        "material_cost_gp": _NULLABLE_INT,
        "material_consumed": {"type": "boolean"},
        "damage_dice": {"type": "array", "items": {"type": "string", "pattern": "^[0-9]+d[0-9]+$"}},
    },
}
