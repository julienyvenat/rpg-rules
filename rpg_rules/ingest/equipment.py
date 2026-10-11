"""Équipement : tableaux et descriptions du chapitre « Equipment »."""
from __future__ import annotations

import re

from ..core.slug import slugify
from .common import (
    TypeResult, headings, make_entity, md_tables, node_by_title, parse_cost, parse_weight, strip_md, subtree_range,
)
from .extract import Line, join_pair, normalize_space
from .markdown import _escape, line_kind, lines_to_markdown
from .sections import SectionNode
from .units import MILE_KM, UnitError, decimal, kg_to_lb, m_to_ft

CATEGORIES = ["weapon", "armor", "tool", "adventuring_gear", "ammunition", "mount", "tack_and_vehicle", "ship"]
DAMAGE_TYPES = ["bludgeoning", "piercing", "slashing"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "chapter": "Equipment",
        "sections": {
            "weapon": "Weapons",
            "armor": "Armor",
            "tool": "Tools",
            "adventuring_gear": "Adventuring Gear",
            "mount_and_vehicle": "Mounts and Vehicles",
        },
        "tables": {
            "weapon": "Weapons",
            "armor": "Armor",
            "adventuring_gear": "Adventuring Gear",
            "ammunition": "Ammunition",
            "mount": "Mounts and Other Animals",
            "tack_and_vehicle": "Tack, Harness, and Drawn Vehicles",
            "ship": "Airborne and Waterborne Vehicles",
        },
        "weapon_groups": re.compile(r"^(?P<cat>Simple|Martial) (?P<kind>Melee|Ranged) Weapons$"),
        "armor_groups": re.compile(r"^(?P<cat>Light|Medium|Heavy) Armor \((?P<don>.*)\)$|^(?P<shield>Shield) \((?P<sdon>.*)\)$"),
        "damage": re.compile(r"^(?P<dice>\d+(?:d\d+)?) (?P<type>[A-Za-z]+)$"),
        "property": re.compile(r"^(?P<name>[A-Za-z-]+(?: [A-Za-z]+)?)(?: \((?P<detail>.*)\))?$"),
        "range": re.compile(r"Range (?P<normal>\d+)/(?P<long>\d+)"),
        "ammo": re.compile(r"; (?P<ammo>[A-Za-z]+)$"),
        "versatile": re.compile(r"^(?P<dice>\d+d\d+)$"),
        "ac": re.compile(r"^(?P<base>\d+)(?: \+ Dex modifier(?: \(max (?P<max>\d+)\))?)?$"),
        "shield_ac": re.compile(r"^\+(?P<bonus>\d+)$"),
        "strength": re.compile(r"^Str (?P<n>\d+)$"),
        "disadvantage": "Disadvantage",
        "tool_groups": {"Artisan’s Tools": "artisan", "Other Tools": "other"},
        "priced": re.compile(r"^(?P<name>.+?) \((?P<cost>[^()]*(?:GP|SP|CP|PP)[^()]*|Varies)\)$"),
        "varies": "Varies",
        "tool_fields": {"Ability": "ability", "Weight": "weight", "Utilize": "utilize", "Craft": "craft", "Variants": "variants"},
        "abilities": {"Strength": "strength", "Dexterity": "dexterity", "Constitution": "constitution",
                      "Intelligence": "intelligence", "Wisdom": "wisdom", "Charisma": "charisma"},
        "mph": re.compile(r"^(?P<n>\d+)?(?P<half>½)? mph$"),
        "conditions": {"unless mounted": "unless_mounted"},
    },
    "fr": {
        "chapter": "Équipement",
        "sections": {
            "weapon": "Armes",
            "armor": "Armures",
            "tool": "Outils",
            "adventuring_gear": "Matériel d’aventurier",
            "mount_and_vehicle": "Montures et véhicules",
        },
        # Le tableau des véhicules flotte en bas de la page 107, après le titre « Train de vie » dans l'ordre du PDF.
        "spill": {"mount_and_vehicle": "Train de vie"},
        "tables": {
            "weapon": "Armes",
            "armor": "Armures",
            "adventuring_gear": "Matériel d’aventurier",
            "ammunition": "Munitions",
            "mount": "Montures et autres animaux",
            "tack_and_vehicle": "Harnachement et véhicules tractés",
            "ship": "Véhicules aériens et bateaux",
        },
        "columns": {
            "ammunition": ["type", "amount", "storage", "weight", "cost"],
            "mount": ["item", "carrying_capacity", "cost"],
            "tack_and_vehicle": ["item", "weight", "cost"],
            "adventuring_gear": ["item", "weight", "cost"],
            "ship": ["ship", "speed", "crew", "passengers", "cargo_tons", "ac", "hp", "damage_threshold", "cost"],
        },
        "weapon_groups": re.compile(
            r"^Armes (?P<cat>courantes|de guerre) (?P<kind>de corps à corps|à distance)$"
        ),
        "weapon_cats": {"courantes": "simple", "de guerre": "martial"},
        "weapon_kinds": {"de corps à corps": "melee", "à distance": "ranged"},
        "armor_groups": re.compile(
            r"^Armures (?P<cat>légères|intermédiaires|lourdes) \((?P<don>.*)\)$|^(?P<shield>Bouclier) \((?P<sdon>.*)\)$"
        ),
        "armor_cats": {"légères": "light", "intermédiaires": "medium", "lourdes": "heavy"},
        "damage": re.compile(r"^(?P<dice>\d+(?:d\d+)?) (?P<type>[A-Za-zéèêû]+)$"),
        "damage_types": {"contondants": "bludgeoning", "perforants": "piercing", "perforant": "piercing",
                         "tranchants": "slashing", "tranchant": "slashing"},
        "property": re.compile(r"^(?P<name>[A-Za-zÀ-ÿ-]+(?: [A-Za-zÀ-ÿ]+)?)(?: \((?P<detail>.*)\))?$"),
        "property_keys": {"finesse": "finesse", "lancer": "thrown", "légère": "light", "polyvalente": "versatile",
                          "allonge": "reach", "deux mains": "two_handed", "lourde": "heavy",
                          "chargement": "loading", "munitions": "ammunition"},
        "masteries": {"renversement": "topple", "ralentissement": "slow", "coup double": "nick",
                      "ouverture": "vex", "sape": "sap", "écorchure": "graze", "enchaînement": "cleave",
                      "poussée": "push"},
        "range": re.compile(r"portée (?P<normal>[\d,]+)/(?P<long>[\d,]+)"),
        "ammo": re.compile(r"; (?P<ammo>[A-Za-zéèêû]+)$"),
        "ammo_types": {"carreaux": "bolt", "flèches": "arrow", "billes": "bullet", "balles": "bullet", "dards": "needle"},
        "versatile": re.compile(r"^(?P<dice>\d+d\d+)$"),
        "ac": re.compile(r"^(?P<base>\d+)(?: \+ modificateur de Dex(?: \(max (?P<max>\d+)\))?)?$"),
        "shield_ac": re.compile(r"^\+(?P<bonus>\d+)$"),
        "strength": re.compile(r"^For (?P<n>\d+)$"),
        "disadvantage": "Désavantage",
        "tool_groups": {"Outils d’artisan": "artisan", "Autres outils": "other"},
        "priced": re.compile(r"^(?P<name>.+?) \((?P<cost>[^()]*(?:po|pa|pc|pe|pp)\b[^()]*|variable)\)$"),
        "varies": "variable",
        "tool_fields": {"Caractéristique": "ability", "Poids": "weight", "Utilisation": "utilize",
                        "Artisanat": "craft", "Variantes": "variants"},
        "abilities": {"Force": "strength", "Dextérité": "dexterity", "Constitution": "constitution",
                      "Intelligence": "intelligence", "Sagesse": "wisdom", "Charisme": "charisma"},
        "mph": re.compile(r"^(?P<kmh>\d+(?:,\d+)?) km/h$"),
        "conditions": {"sauf à cheval": "unless_mounted"},
        "storage": {"sacoche": "pouch", "étui": "case", "carquois": "quiver"},
        "coins": {"po": "GP", "pa": "SP", "pc": "CP", "pe": "EP", "pp": "PP"},
        "weight_re": re.compile(r"^(?P<n>\d[\d  ]*(?:,\d+)?) (?P<u>kg|g)(?:\s*\((?P<note>[^)]*)\))?$"),
    },
}


def _cost(text: str, kw: dict) -> dict | None:
    coins = kw.get("coins")
    if coins:
        m = re.match(r"^(?P<a>\d[\d  ]*(?:/\d+)?)\s*(?P<u>po|pa|pc|pe|pp)$", text.strip())
        if not m:
            return None
        return parse_cost(f"{re.sub(r'[   ]', '', m.group('a'))} {coins[m.group('u')]}")
    return parse_cost(text)


def _weight(text: str, kw: dict) -> float | None:
    rx = kw.get("weight_re")
    if rx is None:
        return parse_weight(text)
    m = rx.match(text.strip())
    if not m:
        return None
    kg = decimal(m.group("n")) / (1000 if m.group("u") == "g" else 1)
    lb = kg_to_lb(str(kg))
    if lb * 4 != (lb * 4).to_integral_value():
        raise UnitError(f"poids {text!r} ne correspond pas à un nombre exact de quarts de livre")
    return float(lb)


def _ft(text: str, kw: dict) -> int:
    """Portée en pieds (neutre) : les mètres de la traduction FR sont convertis exactement."""
    return m_to_ft(text) if kw.get("weight_re") else int(text)


def _mapped(kw: dict, key: str, value: str) -> str:
    return kw.get(key, {}).get(value.casefold(), value.lower())


def _mph(m) -> float | None:
    """Vitesse neutre en miles par heure (les km/h FR sont convertis exactement, au demi-mile près)."""
    if not m:
        return None
    if "kmh" in m.groupdict() and m.group("kmh"):
        v = decimal(m.group("kmh")) / MILE_KM
        if v * 2 != (v * 2).to_integral_value():
            raise UnitError(f"vitesse {m.group('kmh')} km/h ne correspond pas à un nombre exact de demi-miles/h")
        return float(v) if v != v.to_integral_value() else int(v)
    return int(m.group("n") or 0) + (0.5 if m.group("half") else 0)


def _num(text: str):
    t = re.sub(r"[   ]", "", text.strip())
    if t in ("", "—"):
        return None
    if re.fullmatch(r"[\d,]+", t):
        return int(t.replace(",", ""))
    if re.fullmatch(r"\d+/\d+", t):
        a, b = t.split("/")
        return int(a) / int(b)
    return None


def _row_md(header: list[str], row: list[str], skip_first: bool = True) -> str:
    cells = list(zip(header, row))[1 if skip_first else 0:]
    return "\n\n".join(f"**{_escape(h)}:** {_escape(c)}" for h, c in cells if c)


def _starts_row(line: Line, want: str) -> bool:
    """La ligne PDF commence la ligne de tableau de première cellule `want` (le nom peut être coupé à la
    fin de la ligne : « Paquetage d’exploration 27,5 kg 12 po » puis « souterraine »)."""
    if not line_kind(line).startswith("table"):
        return False
    text = normalize_space(line.text).casefold()
    if text.startswith(want):
        return True
    m = re.match(r"^(?P<name>.+?) (?=[\d—]|variable\b|\+)", text)
    return bool(m) and len(m.group("name").split()) >= 2 and want.startswith(m.group("name"))


def _row_pages(lines: list[Line], lo: int, hi: int, caption: str, rows: list[list[str]]) -> tuple[list[int], list[str]]:
    """Page réelle de chaque ligne d'un tableau : première ligne PDF commençant par la cellule de nom,
    en avançant dans l'ordre à partir de la légende (un tableau peut passer d'une page à l'autre)."""
    cur = next((i for i in range(lo, hi) if lines[i].text.strip() == caption), None)
    if cur is None:
        return [lines[lo].page] * len(rows), [f"légende « {caption} » introuvable pour les pages"]
    pages, problems = [], []
    for row in rows:
        want = normalize_space(row[0]).casefold()
        i = next((j for j in range(cur + 1, hi) if _starts_row(lines[j], want)), None)
        if i is None:
            problems.append(f"{caption} : ligne « {row[0]} » introuvable dans le PDF")
            pages.append(lines[cur].page)
            continue
        pages.append(lines[i].page)
        cur = i
    return pages, problems


def _table(tables: list[dict], caption: str) -> dict | None:
    """Tableau de légende donnée, cellules en texte brut (l'italique des cellules, ex. « *Spell Scroll* », est retiré)."""
    t = next((t for t in tables if t["caption"] == caption), None)
    if t is None:
        return None
    return t | {"rows": [[strip_md(c) for c in r] for r in t["rows"]]}


def _weapon(name: str, row: list[str], group: dict, kw: dict) -> dict:
    _, damage, props, mastery, weight, cost = row
    dm = kw["damage"].match(damage)
    dtype = _mapped(kw, "damage_types", dm.group("type")) if dm else None
    if not dm or dtype not in DAMAGE_TYPES:
        raise ValueError(f"{name}: dégâts illisibles {damage!r}")
    properties = []
    if props not in ("", "—"):
        for p in re.split(r",\s*(?![^()]*\))", props):
            m = kw["property"].match(p.strip())
            if not m:
                raise ValueError(f"{name}: propriété illisible {p!r}")
            detail = m.group("detail")
            pname = m.group("name")
            key = kw["property_keys"][pname.casefold()] if "property_keys" in kw else slugify(pname).replace("-", "_")
            prop = {"key": key, "range": None, "ammunition": None, "dice": None, "condition": None}
            if detail:
                r = kw["range"].search(detail)
                if r:
                    prop["range"] = {"normal": _ft(r.group("normal"), kw), "long": _ft(r.group("long"), kw)}
                a = kw["ammo"].search(detail)
                if a:
                    prop["ammunition"] = _mapped(kw, "ammo_types", a.group("ammo"))
                v = kw["versatile"].match(detail)
                if v:
                    prop["dice"] = v.group("dice")
                if detail.casefold() in kw["conditions"]:
                    prop["condition"] = kw["conditions"][detail.casefold()]
                elif not (r or a or v):
                    raise ValueError(f"{name}: précision de propriété inconnue {detail!r}")
            properties.append(prop)
    if mastery in ("", "—"):
        mast = None
    elif "masteries" in kw:
        mast = kw["masteries"][mastery.casefold()]
    else:
        mast = slugify(mastery)
    return {
        "category": "weapon",
        "weapon_category": group["cat"],
        "weapon_type": group["kind"],
        "damage": {"dice": dm.group("dice"), "type": dtype},
        "properties": sorted(properties, key=lambda p: p["key"]),
        "mastery": mast,
        "weight_lb": _weight(weight, kw),
        "cost": _cost(cost, kw),
    }


def _armor(name: str, row: list[str], group: dict, kw: dict) -> dict:
    _, ac, strength, stealth, weight, cost = row
    data = {
        "category": "armor",
        "armor_category": group["cat"],
        "ac": None,
        "strength_requirement": None,
        "stealth_disadvantage": stealth == kw["disadvantage"],
        "weight_lb": _weight(weight, kw),
        "cost": _cost(cost, kw),
    }
    if group["cat"] == "shield":
        m = kw["shield_ac"].match(ac)
        if not m:
            raise ValueError(f"{name}: CA illisible {ac!r}")
        data["ac"] = {"base": None, "bonus": int(m.group("bonus")), "add_dex": False, "dex_max": None}
    else:
        m = kw["ac"].match(ac)
        if not m:
            raise ValueError(f"{name}: CA illisible {ac!r}")
        add_dex = "Dex" in ac
        data["ac"] = {
            "base": int(m.group("base")),
            "bonus": None,
            "add_dex": add_dex,
            "dex_max": int(m.group("max")) if m.group("max") else None,
        }
    s = kw["strength"].match(strength)
    if s:
        data["strength_requirement"] = int(s.group("n"))
    return data


def _descriptions(lines: list[Line], lo: int, hi: int, kw: dict, lang: str = "en") -> dict[str, tuple[str, str, int]]:
    """Titres 12 pt « Nom (coût) » -> (nom de base, texte, page)."""
    hs = headings(lines, lo, hi, 12.0)
    out = {}
    for n, (start, after, title) in enumerate(hs):
        end = hs[n + 1][0] if n + 1 < len(hs) else hi
        # La description s'arrête au titre suivant, quel qu'il soit.
        stop = next((i for i in range(after, end) if lines[i].font.startswith("GillSans-SemiBold") and lines[i].size >= 11.5), end)
        m = kw["priced"].match(title)
        base = m.group("name") if m else title
        out[base.casefold()] = (base, lines_to_markdown(lines[after:stop], lang), lines[start].page)
    return out


def _indented_rows(lines: list[Line], lo: int, hi: int) -> set[str]:
    """Premières cellules des lignes en retrait sous une ligne de groupe en italique (« Saddle » > « Exotic »)."""
    out: set[str] = set()
    group_x: float | None = None
    for l in lines[lo:hi]:
        if l.font.startswith("GillSans") and 9.4 <= l.size <= 9.85:
            spans = [sp for sp in l.spans if sp.text.strip()]
            if spans and all(sp.italic for sp in spans):
                group_x = l.x0
            elif group_x is not None and l.x0 > group_x + 4:
                out.add(normalize_space(spans[0].text))
            else:
                group_x = None
        elif group_x is not None and not l.font.startswith("GillSans"):
            group_x = None
    return out


def _tool_fields(lines: list[Line], lo: int, hi: int, kw: dict) -> tuple[dict[str, str], int]:
    out: dict[str, str] = {}
    last = None
    k = lo
    while k < hi:
        l = lines[k]
        if not (l.font.startswith("GillSans") and 9.0 <= l.size <= 10.0):
            break
        for sp in l.spans:
            label = normalize_space(sp.text)
            if sp.font.startswith("GillSans-SemiBold") and label.endswith(":") and label[:-1].strip() in kw["tool_fields"]:
                last = kw["tool_fields"][label[:-1].strip()]
                out[last] = ""
            elif last is not None:
                out[last] = join_pair(out[last], sp.text) if out[last] and not out[last].endswith(" ") else out[last] + sp.text
        if last is not None:
            out[last] = normalize_space(out[last])
        k += 1
    return {key: normalize_space(v) for key, v in out.items()}, k


def parse_equipment(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> TypeResult:
    kw = KEYWORDS[lang]
    node_by_title(nodes, kw["chapter"])  # le chapitre doit exister
    entities: list[dict] = []
    errors: list[str] = []
    expected = 0
    per_category: dict[str, int] = {}
    sec_nodes = {k: node_by_title(nodes, t, kw["chapter"]) for k, t in kw["sections"].items()}
    md: dict[str, str] = {}
    rng: dict[str, tuple[int, int]] = {}
    for k, n in sec_nodes.items():
        rng[k] = subtree_range(nodes, n, len(lines))
        if k in kw.get("spill", {}):
            # tableau flottant : il suit, dans l'ordre du PDF, le titre de la section suivante
            rng[k] = (rng[k][0], subtree_range(nodes, node_by_title(nodes, kw["spill"][k], kw["chapter"]), len(lines))[1])
        md[k] = lines_to_markdown(lines[rng[k][0]:rng[k][1]], lang)

    def add(etype_cat: str, name: str, sec: str, data: dict, loc: dict, text: str, page: int):
        entities.append(make_entity("equipment", name, edition_id, sec_nodes[sec].id, lang, data, loc, text, page))
        per_category[etype_cat] = per_category.get(etype_cat, 0) + 1

    # Armes et armures : un enregistrement par ligne du tableau, les lignes en italique sont des groupes.
    for cat, sec, group_rx, builder in (
        ("weapon", "weapon", kw["weapon_groups"], _weapon),
        ("armor", "armor", kw["armor_groups"], _armor),
    ):
        table = _table(md_tables(md[sec]), kw["tables"][cat])
        if table is None:
            errors.append(f"tableau « {kw['tables'][cat]} » introuvable")
            continue
        group = None
        pages, problems = _row_pages(lines, *rng[sec], kw["tables"][cat], table["rows"])
        errors.extend(problems)
        for row, row_page in zip(table["rows"], pages):
            if not any(row[1:]):
                g = group_rx.match(row[0])
                if not g:
                    errors.append(f"groupe de tableau inconnu : {row[0]!r}")
                    continue
                gd = g.groupdict()
                if cat == "weapon":
                    group = {"cat": _mapped(kw, "weapon_cats", gd["cat"]),
                             "kind": _mapped(kw, "weapon_kinds", gd["kind"]), "label": row[0]}
                else:
                    group = {"cat": "shield" if gd.get("shield") else _mapped(kw, "armor_cats", gd["cat"]),
                             "label": row[0],
                             "don": gd.get("don") or gd.get("sdon")}
                continue
            expected += 1
            if group is None:
                errors.append(f"{row[0]}: ligne hors groupe")
                continue
            try:
                data = builder(row[0], row, group, kw)
            except ValueError as e:
                errors.append(str(e))
                continue
            loc = dict(zip([slugify(h).replace("-", "_") for h in table["header"][1:]], row[1:])) | {"group": group["label"]}
            add(cat, row[0], sec, data, loc, _row_md(table["header"], row), row_page)

    # Outils : un titre 12 pt « Nom (coût) » par outil, dans « Artisan’s Tools » et « Other Tools ».
    lo, hi = rng["tool"]
    sub = headings(lines, lo, hi, 14.0)
    for n, (s14, a14, t14) in enumerate(sub):
        group = kw["tool_groups"].get(t14)
        if group is None:
            continue
        e14 = sub[n + 1][0] if n + 1 < len(sub) else hi
        hs = [h for h in headings(lines, a14, e14, 12.0)]
        for m_i, (start, after, title) in enumerate(hs):
            end = hs[m_i + 1][0] if m_i + 1 < len(hs) else e14
            expected += 1
            pm = kw["priced"].match(title)
            if not pm:
                errors.append(f"outil sans coût : {title!r}")
                continue
            f, k = _tool_fields(lines, after, end, kw)
            ability = [kw["abilities"][w] for w in re.findall(r"[A-ZÉ][a-zéèêû]+", f.get("ability", "")) if w in kw["abilities"]]
            data = {
                "category": "tool",
                "tool_category": group,
                "ability": ability,
                "weight_lb": _weight(f.get("weight", ""), kw),
                "cost": _cost(pm.group("cost"), kw),
            }
            loc = {"cost": pm.group("cost"), **{key: f.get(key) for key in kw["tool_fields"].values()}}
            labels = {v: k for k, v in kw["tool_fields"].items()}
            parts = [f"**{_escape(labels[key])}:** {_escape(f[key])}" for key in kw["tool_fields"].values() if f.get(key)]
            rest = lines_to_markdown(lines[k:end], lang)
            text = "\n\n".join(parts + ([rest] if rest else []))
            add("tool", pm.group("name"), "tool", data, loc, text, lines[start].page)

    # Équipement d'aventurier, munitions, montures, harnachement et véhicules : lignes des tableaux.
    gear_desc = _descriptions(lines, *rng["adventuring_gear"], kw, lang)
    used_desc: set[str] = set()
    for cat, sec in (
        ("adventuring_gear", "adventuring_gear"),
        ("ammunition", "adventuring_gear"),
        ("mount", "mount_and_vehicle"),
        ("tack_and_vehicle", "mount_and_vehicle"),
        ("ship", "mount_and_vehicle"),
    ):
        table = _table(md_tables(md[sec]), kw["tables"][cat])
        if table is None:
            errors.append(f"tableau « {kw['tables'][cat]} » introuvable")
            continue
        keys = kw["columns"][cat] if "columns" in kw else [slugify(h).replace("-", "_") for h in table["header"]]
        group = None
        indented = _indented_rows(lines, *rng[sec])
        pages, problems = _row_pages(lines, *rng[sec], kw["tables"][cat], table["rows"])
        errors.extend(problems)
        for row, row_page in zip(table["rows"], pages):
            if not any(row[1:]):
                group = row[0]
                continue
            if row[0] not in indented:
                group = None
            expected += 1
            name = f"{group}, {row[0]}" if group else row[0]
            vals = dict(zip(keys, row))
            data: dict = {"category": cat, "cost": _cost(vals.get("cost", ""), kw)}
            if "weight" in vals:
                data["weight_lb"] = _weight(vals["weight"], kw)
            if cat == "ammunition":
                data |= {"amount": _num(vals["amount"]), "storage": _mapped(kw, "storage", vals["storage"])}
            if cat == "mount":
                data["carrying_capacity_lb"] = _weight(vals["carrying_capacity"], kw)
            if cat == "ship":
                sp = kw["mph"].match(vals["speed"])
                data |= {
                    "speed_mph": _mph(sp),
                    "crew": _num(vals["crew"]),
                    "passengers": _num(vals["passengers"]),
                    "cargo_tons": _num(vals["cargo_tons"]),
                    "ac": _num(vals["ac"]),
                    "hp": _num(vals["hp"]),
                    "damage_threshold": _num(vals["damage_threshold"]),
                }
            text = _row_md(table["header"], row)
            page = row_page
            if cat in ("adventuring_gear", "ammunition"):
                desc = gear_desc.get(name.casefold()) or gear_desc.get(re.sub(r"\s*\(.*\)$", "", name).casefold())
                if desc:
                    used_desc.add(desc[0].casefold())
                    text = text + ("\n\n" + desc[1] if desc[1] else "")
                    page = desc[2]
            loc = {k: v for k, v in vals.items() if k != keys[0]} | {"group": group}
            add(cat, name, sec, data, loc, text, page)
    unmatched = sorted(v[0] for k, v in gear_desc.items() if k not in used_desc)
    warnings = [f"description d'équipement sans ligne de tableau : {u}" for u in unmatched]
    ids = [e["id"] for e in entities]
    for d in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"identifiant d'équipement en double : {d}")
    return TypeResult(
        key="equipment",
        entities=entities,
        expected=expected,
        expected_source=(
            "lignes des tableaux Weapons, Armor, Adventuring Gear, Ammunition, Mounts and Other Animals, "
            "Tack, Harness, and Drawn Vehicles, Airborne and Waterborne Vehicles (hors lignes de groupe) "
            "+ titres 12 pt « Nom (coût) » des sections Artisan’s Tools et Other Tools"
        ),
        errors=errors,
        warnings=warnings,
        details={"per_category": dict(sorted(per_category.items()))},
    )
