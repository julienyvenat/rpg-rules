"""Monstres : stat blocks de « Monsters A–Z » et « Animals »."""
from __future__ import annotations

import re
from fractions import Fraction

from ..core.slug import slugify
from .common import TypeResult, children, make_entity, node_by_title, subtree_range
from .extract import Line
from .units import m_to_ft
from .sections import SectionNode, _norm
from .statblock import ABILITIES, BLOCK_ORDER, StatBlock, is_statblock_title, parse_statblock, render_markdown

SIZES = ["tiny", "small", "medium", "large", "huge", "gargantuan"]
CREATURE_TYPES = [
    "aberration", "beast", "celestial", "construct", "dragon", "elemental", "fey", "fiend",
    "giant", "humanoid", "monstrosity", "ooze", "plant", "undead",
]
DAMAGE_TYPES = [
    "acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing",
    "poison", "psychic", "radiant", "slashing", "thunder",
]
CONDITIONS = [
    "blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled", "incapacitated",
    "invisible", "paralyzed", "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious",
]
ALIGNMENTS = [
    "lawful_good", "neutral_good", "chaotic_good", "lawful_neutral", "neutral", "chaotic_neutral",
    "lawful_evil", "neutral_evil", "chaotic_evil", "unaligned",
]
SPEED_MODES = ["walk", "burrow", "climb", "fly", "swim"]
SENSES = ["blindsight", "darkvision", "tremorsense", "truesight"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "roots": ["Monsters A–Z", "Animals"],
        "sizes": {s.capitalize(): s for s in SIZES},
        "types": {t.capitalize(): t for t in CREATURE_TYPES} | {t.capitalize() + "s": t for t in CREATURE_TYPES},
        "swarm": re.compile(r"^Swarm of (?P<size>\w+) (?P<type>\w+)$"),
        "or": re.compile(r",? or |, "),
        "speed_modes": {"Burrow": "burrow", "Climb": "climb", "Fly": "fly", "Swim": "swim"},
        "alignments": {a.replace("_", " "): a for a in ALIGNMENTS},
        "feet": re.compile(r"^(?P<n>\d+) ft\.(?: \((?P<note>[^)]*)\))?$"),
        "speed_choice": re.compile(r"^(?P<modes>(?:Burrow|Climb|Fly|Swim)(?: or (?:Burrow|Climb|Fly|Swim))+) (?P<n>\d+) ft\.(?: \((?P<note>[^)]*)\))?$"),
        "hover": "hover",
        "senses": {"Blindsight": "blindsight", "Darkvision": "darkvision", "Tremorsense": "tremorsense", "Truesight": "truesight"},
        "passive": re.compile(r"Passive Perception (?P<n>\d+)"),
        "hp": re.compile(r"^(?P<avg>\d+) \((?P<formula>\d+d\d+(?: [+−-] \d+)?)\)$"),
        "ac": re.compile(r"^(?P<ac>\d+)(?: \((?P<note>[^)]*)\))?$"),
        "initiative": re.compile(r"^(?P<mod>[+−-]\d+) \((?P<score>\d+)\)$"),
        "cr": re.compile(
            r"^(?P<cr>\d+(?:/\d+)?) \((?:XP (?P<xp>[\d,]+)|(?P<xp_b>[\d,]+) XP)"
            r"(?:, or (?P<lair>[\d,]+) in lair)?; PB \+(?P<pb>\d+)\)$"
        ),
        "skill": re.compile(r"^(?P<name>[A-Za-z ]+?) (?P<bonus>[+−-]\d+)$"),
        "legendary_uses": re.compile(r"Legendary Action Uses: (?P<n>\d+)(?: \((?P<lair>\d+) in Lair\))?"),
        "skill_names": None,
        "damage_types": {d: d for d in DAMAGE_TYPES},
        "conditions": {c: c for c in CONDITIONS},
        "list_split": re.compile(r",\s*(?:and\s+|or\s+)?|\s+and\s+"),
        "sense_re": r" (\d+) ft\.",
        "choice_or": " or ",
        "tags": None,
        "meta_re": None,
    },
    "fr": {
        "roots": ["Monstres de A à Z", "Animaux"],
        "sizes": {"TP": "tiny", "P": "small", "M": "medium", "G": "large", "TG": "huge", "Gig": "gargantuan"},
        "types": {
            "Aberration": "aberration", "Aberrations": "aberration", "Bête": "beast", "Bêtes": "beast",
            "Céleste": "celestial", "Célestes": "celestial", "Artificiel": "construct", "Artificiels": "construct",
            "Dragon": "dragon", "Dragons": "dragon", "Élémentaire": "elemental", "Élémentaires": "elemental",
            "Fée": "fey", "Fées": "fey", "Fiélon": "fiend", "Fiélons": "fiend", "Géant": "giant", "Géants": "giant",
            "Humanoïde": "humanoid", "Humanoïdes": "humanoid", "Monstruosité": "monstrosity",
            "Monstruosités": "monstrosity", "Vase": "ooze", "Vases": "ooze", "Plante": "plant", "Plantes": "plant",
            "Mort-vivant": "undead", "Morts-vivants": "undead",
        },
        "tags": {
            "chromatique": "chromatic", "métallique": "metallic", "diable": "devil", "démon": "demon",
            "dinosaure": "dinosaur", "gobelinoïde": "goblinoid", "lycanthrope": "lycanthrope", "magicien": "wizard",
            "ange": "angel", "clerc": "cleric", "génie": "genie", "titan": "titan", "druide": "druid",
        },
        "meta_re": re.compile(
            r"^(?P<type>[^,]+?) de taille (?P<size>TP|P|M|G|TG|Gig)(?: ou (?P<size2>TP|P|M|G|TG|Gig|inférieure))?, (?P<align>.+)$"
        ),
        "swarm_re": re.compile(
            r"^Nuée de taille (?P<size>TP|P|M|G|TG|Gig) de (?P<type>[^,]+?) de taille (?P<swarm>TP|P|M|G|TG|Gig), (?P<align>.+)$"
        ),
        "or": re.compile(r",? ou |, "),
        "speed_modes": {"escalade": "climb", "fouissement": "burrow", "nage": "swim", "vol": "fly"},
        "alignments": {
            "loyal bon": "lawful_good", "loyale bonne": "lawful_good",
            "neutre bon": "neutral_good", "neutre bonne": "neutral_good",
            "chaotique bon": "chaotic_good", "chaotique bonne": "chaotic_good",
            "loyal neutre": "lawful_neutral", "loyale neutre": "lawful_neutral",
            "neutre": "neutral",
            "chaotique neutre": "chaotic_neutral",
            "loyal mauvais": "lawful_evil", "loyale mauvaise": "lawful_evil",
            "neutre mauvais": "neutral_evil", "neutre mauvaise": "neutral_evil",
            "chaotique mauvais": "chaotic_evil", "chaotique mauvaise": "chaotic_evil",
            "non aligné": "unaligned", "non alignée": "unaligned",
        },
        "feet": re.compile(r"^(?P<m>\d+(?:,\d+)?) m(?: \((?P<note>[^)]*)\))?$"),
        "speed_choice": re.compile(
            r"^(?P<modes>(?:escalade|fouissement|nage|vol)(?: ou (?:escalade|fouissement|nage|vol))+) "
            r"(?P<m>\d+(?:,\d+)?) m(?: \((?P<note>[^)]*)\))?$"
        ),
        "choice_or": " ou ",
        "hover": "vol stationnaire",
        "senses": {
            "Vision aveugle": "blindsight", "Vision dans le noir": "darkvision",
            "Perception des vibrations": "tremorsense", "Vision lucide": "truesight",
        },
        "sense_re": r" (\d+(?:,\d+)?) m",
        "passive": re.compile(r"Perception passive (?P<n>\d+)"),
        "hp": re.compile(r"^(?P<avg>\d+) \((?P<formula>\d+d\d+(?: [+−–-] \d+)?)\)$"),
        "ac": re.compile(r"^(?P<ac>\d+)(?: \((?P<note>[^)]*)\))?$"),
        "initiative": re.compile(r"^(?P<mod>[+−–-]\d+) \((?P<score>\d+)\)$"),
        "cr": re.compile(
            r"^(?P<cr>\d+(?:/\d+)?) \((?:PX (?P<xp>[\d\s\u202f]+)|(?P<xp_b>[\d\s\u202f]+) PX)"
            r"(?:, ou (?P<lair>[\d\s\u202f]+) dans son antre)? ?; BM \+(?P<pb>\d+)\)$"
        ),
        "skill": re.compile(r"^(?P<name>[A-Za-zÀ-ÿ ]+?) (?P<bonus>[+−–-]\d+)$"),
        "skill_names": {
            "Acrobaties": "acrobatics", "Arcanes": "arcana", "Athlétisme": "athletics", "Discrétion": "stealth",
            "Dressage": "animal_handling", "Escamotage": "sleight_of_hand", "Histoire": "history",
            "Intimidation": "intimidation", "Intuition": "insight", "Investigation": "investigation",
            "Médecine": "medicine", "Nature": "nature", "Perception": "perception", "Persuasion": "persuasion",
            "Religion": "religion", "Représentation": "performance", "Survie": "survival", "Tromperie": "deception",
        },
        "damage_types": {
            "acide": "acid", "contondants": "bludgeoning", "froid": "cold", "feu": "fire", "force": "force",
            "foudre": "lightning", "nécrotiques": "necrotic", "perforants": "piercing", "poison": "poison",
            "psychiques": "psychic", "radiants": "radiant", "tranchants": "slashing", "tonnerre": "thunder",
        },
        "conditions": {
            "aveuglé": "blinded", "charmé": "charmed", "assourdi": "deafened", "épuisement": "exhaustion",
            "effrayé": "frightened", "agrippé": "grappled", "neutralisé": "incapacitated", "invisible": "invisible",
            "paralysé": "paralyzed", "pétrifié": "petrified", "empoisonné": "poisoned", "à terre": "prone",
            "entravé": "restrained", "étourdi": "stunned", "inconscient": "unconscious",
        },
        "list_split": re.compile(r",\s*(?:et\s+|ou\s+)?|\s+et\s+"),
        "legendary_uses": re.compile(r"Utilisations d’action Légendaire : (?P<n>\d+)(?: \((?P<lair>\d+) dans son antre\))?"),
    },
}


def _int(text: str) -> int:
    return int(re.sub(r"[,\s\u202f\u00a0]", "", text).replace("−", "-").replace("–", "-"))


def _split_list(text: str, kw: dict) -> list[str]:
    parts = kw["list_split"].split(text)
    return [p.strip() for p in parts if p and p.strip()]


def _parse_meta_re(meta: str, kw: dict) -> dict:
    """Ligne de type par expressions régulières du dictionnaire (FR : « Bête de taille G, non alignée »)."""
    sizes_kw = kw["sizes"]
    sm = kw["swarm_re"].match(meta)
    if sm:
        swarm = sizes_kw[sm.group("swarm")]
        types = [kw["types"].get(sm.group("type"))]
        sizes = [sizes_kw[sm.group("size")]]
        align_txt = sm.group("align")
        tags: list[str] = []
    else:
        m = kw["meta_re"].match(meta)
        if m is None:
            raise ValueError(f"ligne de type inconnue : {meta!r}")
        swarm = None
        align_txt = m.group("align")
        sizes = [sizes_kw[m.group("size")]]
        if m.group("size2") == "inférieure":
            sizes = SIZES[: SIZES.index(sizes[0]) + 1]
        elif m.group("size2"):
            sizes.append(sizes_kw[m.group("size2")])
        rest = m.group("type")
        tags = []
        tm = re.search(r"\s*\((?P<tags>[^)]*)\)$", rest)
        if tm:
            tags = [t.strip().lower() for t in tm.group("tags").split(",")]
            rest = rest[: tm.start()]
        types = [kw["types"].get(t) for t in kw["or"].split(rest) if t]
    unknown_tags = [t for t in tags if t not in kw["tags"]]
    if None in types or not types or unknown_tags:
        raise ValueError(f"ligne de type inconnue : {meta!r}")
    align = kw["alignments"].get(align_txt.lower())
    if align is None:
        raise ValueError(f"alignement inconnu : {meta!r}")
    return {
        "size": sorted(set(sizes), key=SIZES.index),
        "creature_type": types[0],
        "creature_types": types,
        "type_tags": [kw["tags"][t] for t in tags],
        "swarm_of_size": swarm,
        "alignment": align,
    }


def parse_meta(meta: str, kw: dict) -> dict:
    if kw["meta_re"] is not None:
        return _parse_meta_re(meta, kw)
    head, _, alignment = meta.rpartition(", ")
    words = head.split(" ")
    sizes = []
    i = 0
    while i < len(words) and (words[i] in kw["sizes"] or words[i] in ("or", "Smaller")):
        if words[i] in kw["sizes"]:
            sizes.append(kw["sizes"][words[i]])
        i += 1
    or_smaller = "Smaller" in words[:i]
    rest = " ".join(words[i:])
    tags: list[str] = []
    m = re.search(r"\s*\((?P<tags>[^)]*)\)$", rest)
    if m:
        tags = [t.strip().lower() for t in m.group("tags").split(",")]
        rest = rest[: m.start()]
    swarm = None
    sm = kw["swarm"].match(rest)
    if sm:
        swarm = kw["sizes"].get(sm.group("size"))
        ctype = kw["types"].get(sm.group("type"))
        types = [ctype] if ctype else []
    else:
        types = [kw["types"].get(t) for t in kw["or"].split(rest) if t]
    if not sizes or not types or None in types or swarm is None and sm:
        raise ValueError(f"ligne de type inconnue : {meta!r}")
    align = kw["alignments"].get(alignment.lower())
    if align is None:
        raise ValueError(f"alignement inconnu : {meta!r}")
    if or_smaller:
        sizes = SIZES[: SIZES.index(sizes[0]) + 1]
    return {
        "size": sorted(set(sizes), key=SIZES.index),
        "creature_type": types[0],
        "creature_types": types,
        "type_tags": tags,
        "swarm_of_size": swarm,
        "alignment": align,
    }


def _distance(m: re.Match) -> int:
    """Distance en pieds : « 30 ft. » (EN) ou « 9 m » (FR, converti)."""
    gd = m.groupdict()
    return m_to_ft(gd["m"]) if gd.get("m") else int(gd["n"])


def parse_speed(text: str, kw: dict) -> dict:
    out: dict = {m: None for m in SPEED_MODES} | {"hover": False, "choice": None}
    for part in text.split(", "):
        ch = kw["speed_choice"].match(part)
        if ch:  # « Climb or Fly 20 ft. (GM's choice) » : un seul mode parmi plusieurs, au choix
            modes = [kw["speed_modes"][w] for w in ch.group("modes").split(kw["choice_or"])]
            out["choice"] = {"modes": modes, "speed": _distance(ch)}
            continue
        mode = "walk"
        for label, key in kw["speed_modes"].items():
            if part.startswith(label + " "):
                mode, part = key, part[len(label) + 1:]
                break
        m = kw["feet"].match(part)
        if not m:
            continue
        if m.group("note") == kw["hover"]:
            out["hover"] = True
        elif m.group("note") and out[mode] is not None:
            continue  # vitesse conditionnelle (« 40 ft. (bear form only) ») : texte dans localized
        if out[mode] is None:
            out[mode] = _distance(m)
    return out


def parse_senses(text: str, kw: dict) -> dict:
    out: dict = {s: None for s in SENSES}
    for label, key in kw["senses"].items():
        m = re.search(re.escape(label) + kw["sense_re"], text)
        if m:
            out[key] = m_to_ft(m.group(1)) if kw["sense_re"].endswith(" m") else int(m.group(1))
    m = kw["passive"].search(text)
    out["passive_perception"] = int(m.group("n")) if m else None
    return out


def parse_skills(text: str | None, kw: dict) -> dict:
    out = {}
    for part in (text or "").split(", "):
        m = kw["skill"].match(part.strip())
        if m:
            name = m.group("name")
            key = kw["skill_names"][name] if kw["skill_names"] else slugify(name).replace("-", "_")
            out[key] = _int(m.group("bonus"))
    return out


def parse_defenses(text: str | None, kw: dict) -> tuple[list[str], list[str], str | None]:
    """« Poison, Psychic; Charmed (…), Exhaustion » -> (dégâts, états, reste non structuré)."""
    damage: list[str] = []
    conditions: list[str] = []
    other: list[str] = []
    if not text:
        return damage, conditions, None
    for group in text.split(";"):
        for item in _split_list(group, kw):
            base = re.sub(r"\s*\(.*\)$", "", item).lower()
            if base in kw["damage_types"]:
                damage.append(kw["damage_types"][base])
            elif base in kw["conditions"]:
                conditions.append(kw["conditions"][base])
            else:
                other.append(item)
    # Ordre canonique (l'ordre alphabétique de la source varie d'une langue à l'autre).
    damage.sort(key=DAMAGE_TYPES.index)
    conditions.sort(key=CONDITIONS.index)
    return damage, conditions, "; ".join(other) or None


def cr_value(cr: str) -> float:
    return float(Fraction(cr))


def monster_data(sb: StatBlock, lang: str) -> dict:
    kw = KEYWORDS[lang]
    p = sb.properties
    meta = parse_meta(sb.meta, kw)
    ac = kw["ac"].match(p["ac"])
    hp = kw["hp"].match(p["hp"])
    ini = kw["initiative"].match(p.get("initiative", ""))
    cr = kw["cr"].match(p["cr"])
    if not (ac and hp and ini and cr):
        raise ValueError(f"{sb.name}: CA/PV/initiative/FP illisibles {p!r}")
    if set(sb.abilities) != set(ABILITIES):
        raise ValueError(f"{sb.name}: caractéristiques incomplètes {sorted(sb.abilities)}")
    res, _, _ = parse_defenses(p.get("resistances"), kw)
    vul, _, _ = parse_defenses(p.get("vulnerabilities"), kw)
    imm, cimm, _ = parse_defenses(p.get("immunities"), kw)
    uses = None
    if sb.legendary_intro:
        m = kw["legendary_uses"].search(sb.legendary_intro)
        if m:
            uses = {"uses": int(m.group("n")), "uses_in_lair": int(m.group("lair")) if m.group("lair") else None}
    data = meta | {
        "ac": int(ac.group("ac")),
        "initiative": {"mod": _int(ini.group("mod")), "score": int(ini.group("score"))},
        "hp": {"average": int(hp.group("avg")), "formula": hp.group("formula").replace("−", "-")},
        "speed": parse_speed(p["speed"], kw),
        "abilities": {a: sb.abilities[a] for a in ABILITIES},
        "skills": parse_skills(p.get("skills"), kw),
        "damage_resistances": res,
        "damage_vulnerabilities": vul,
        "damage_immunities": imm,
        "condition_immunities": cimm,
        "senses": parse_senses(p["senses"], kw),
        "cr": cr.group("cr"),
        "cr_value": cr_value(cr.group("cr")),
        "xp": _int(cr.group("xp") or cr.group("xp_b")),
        "xp_in_lair": _int(cr.group("lair")) if cr.group("lair") else None,
        "proficiency_bonus": int(cr.group("pb")),
        "legendary_actions": uses,
        "action_counts": {b: len(sb.blocks.get(b, [])) for b in BLOCK_ORDER},
    }
    return data


def check_monster(data: dict) -> list[tuple[str, object]]:
    """Contrôles de cohérence internes : mod = (valeur - 10) // 2 ; JS = mod ou mod + BM."""
    issues = []
    pb = data["proficiency_bonus"]
    for a in ABILITIES:
        v = data["abilities"][a]
        if v["mod"] != (v["score"] - 10) // 2:
            issues.append((f"abilities.{a}.mod", v["mod"]))
        if v["save"] not in (v["mod"], v["mod"] + pb):
            issues.append((f"abilities.{a}.save", v["save"]))
    return issues


def _set_path(data: dict, path: str, value) -> None:
    keys = path.split(".")
    for k in keys[:-1]:
        data = data[k]
    data[keys[-1]] = value


def monster_localized(sb: StatBlock) -> dict:
    p = sb.properties
    loc = {
        "type_line": sb.meta,
        "alignment": sb.meta.rpartition(", ")[2],
        "ac": p["ac"],
        "initiative": p.get("initiative"),
        "hp": p["hp"],
        "speed": p["speed"],
        "skills": p.get("skills"),
        "resistances": p.get("resistances"),
        "vulnerabilities": p.get("vulnerabilities"),
        "immunities": p.get("immunities"),
        "gear": p.get("gear"),
        "senses": p["senses"],
        "languages": p["languages"],
        "cr": p["cr"],
        "legendary_actions_intro": sb.legendary_intro,
    }
    for b in BLOCK_ORDER:
        loc[b] = sb.blocks.get(b, [])
    return loc


def _leaves(nodes: list[SectionNode], roots: list[SectionNode]) -> list[SectionNode]:
    ids = {r.id for r in roots}
    by_id = {n.id: n for n in nodes}
    out = []
    for n in nodes:
        p = n.parent_id
        inside = False
        while p:
            if p in ids:
                inside = True
                break
            p = by_id[p].parent_id
        if inside and not children(nodes, n):
            out.append(n)
    return out


def parse_monsters(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> TypeResult:
    kw = KEYWORDS[lang]
    roots = [node_by_title(nodes, t) for t in kw["roots"]]
    leaves = _leaves(nodes, roots)
    aliases = errata.get("toc_aliases", {})
    groups_without_children = errata.get("toc_groups_without_children", {})
    fixes = errata.get("value_fixes", {})
    used: set[tuple[str, str]] = set()
    by_title = {_norm(aliases.get(n.title, n.title)): n for n in leaves}
    errors: list[str] = []
    warnings: list[str] = []
    entities = []
    claimed: set[int] = set()
    matched: set[str] = set()
    for root in roots:
        lo, hi = subtree_range(nodes, root, len(lines))
        i = lo
        while i < hi:
            if not is_statblock_title(lines, i):
                i += 1
                continue
            sb = parse_statblock(lines, i, hi, lang)
            claimed.update(range(sb.start, sb.end))
            i = sb.end
            node = by_title.get(_norm(sb.name))
            if node is None:
                errors.append(f"monstre sans entrée de sommaire : {sb.name}")
                continue
            matched.add(node.id)
            try:
                data = monster_data(sb, lang)
            except ValueError as e:
                errors.append(str(e))
                continue
            mid = "monster/" + slugify(sb.name)
            for path, value in check_monster(data):
                fix = fixes.get(mid, {}).get(path)
                if fix is not None and fix["pdf"] == value:
                    _set_path(data, path, fix["value"])
                    used.add((mid, path))
                    warnings.append(f"{mid}: {path} = {value} dans le PDF, corrigé en {fix['value']} (errata)")
                else:
                    errors.append(f"{mid}: valeur incohérente {path} = {value} non répertoriée dans errata.py")
            entities.append(
                make_entity(
                    "monster", sb.name, edition_id, node.id, lang, data, monster_localized(sb),
                    render_markdown(sb, lang), sb.page,
                )
            )
    for n in leaves:
        if n.id in matched:
            continue
        if n.title in groups_without_children:
            warnings.append(f"entrée de sommaire « {n.title} » : groupe sans stat block propre (errata)")
        else:
            errors.append(f"entrée de sommaire sans stat block : {n.title}")
    for title in groups_without_children:
        if not any(n.title == title for n in leaves):
            errors.append(f"errata obsolète : « {title} » n'est plus une feuille du sommaire")
    for mid, paths in sorted(fixes.items()):
        for path in sorted(paths):
            if (mid, path) not in used:
                errors.append(f"errata obsolète : {mid} {path}")
    expected = len(leaves) - sum(1 for n in leaves if n.title in groups_without_children)
    return TypeResult(
        key="monster",
        entities=entities,
        expected=expected,
        expected_source="feuilles du sommaire sous « Monsters A–Z » et « Animals », moins les groupes listés dans errata.py",
        errors=errors,
        warnings=warnings,
        claimed=claimed,
        details={"toc_leaves": len(leaves)},
    )
