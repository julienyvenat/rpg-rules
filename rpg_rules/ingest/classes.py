"""Classes et sous-classes (chapitre « Classes » du sommaire)."""
from __future__ import annotations

import re

from ..core.slug import slugify
from .common import TypeResult, children, headings, make_entity, md_tables, node_by_title, own_range, strip_md
from .extract import Line
from .markdown import lines_to_markdown
from .sections import SectionNode

ABILITIES = ["strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"]

KEYWORDS: dict[str, dict] = {
    "en": {
        "chapter": "Classes",
        "subclass": re.compile(r"^(?P<cls>[A-Za-z]+) Subclass: (?P<name>.+)$"),
        "spell_list": re.compile(r"^[A-Za-z]+ Spell List$"),
        "feature": re.compile(r"^Level (?P<level>\d+): (?P<name>.+)$"),
        "traits_caption": re.compile(r"^Core (?P<cls>[A-Za-z]+) Traits$"),
        "features_caption": re.compile(r"^(?P<cls>[A-Za-z]+) Features$"),
        "kv": re.compile(r"^- \*\*(?P<key>[^*]+?):\*\* (?P<value>.*)$", re.M),
        "traits": {
            "Primary Ability": "primary_ability",
            "Hit Point Die": "hit_point_die",
            "Saving Throw Proficiencies": "saving_throws",
            "Skill Proficiencies": "skill_proficiencies",
            "Weapon Proficiencies": "weapon_proficiencies",
            "Tool Proficiencies": "tool_proficiencies",
            "Armor Training": "armor_training",
            "Starting Equipment": "starting_equipment",
        },
        "abilities": {a.capitalize(): a for a in ABILITIES},
        "hit_die": re.compile(r"^D(?P<n>\d+) per "),
        "choose": re.compile(r"^Choose (?P<n>\d+)(?: skills)?: (?P<options>.*)$"),
        "any_skill": re.compile(r"^Choose any (?P<n>\d+) skills?\b"),
        "list_split": re.compile(r",\s*(?:or\s+|and\s+)?|\s+(?:or|and)\s+"),
        "weapons": {"Simple": "simple", "Martial": "martial"},
        "armor": {"Light": "light", "Medium": "medium", "Heavy": "heavy", "Shields": "shield"},
        "none": "None",
        "level_col": "Level",
        "pb_col": "Proficiency Bonus",
        "features_col": "Class Features",
        "no_feature": {"—", "Subclass feature"},
        "slot_banner": re.compile(r"—+[^—]*—+\s*"),
        "dash": "—",
        "feet": re.compile(r"^(?P<n>[+−-]?\d+) ft\.$"),
        "die": re.compile(r"^D(?P<n>\d+)$"),
        "qualifier": re.compile(r"\s*\(.*\)$"),
        "options": re.compile(r"^.+ Options$"),
    }
}


def _cell_value(text: str, kw: dict):
    t = text.strip()
    if t in ("", kw["dash"]):
        return None
    # Valeurs neutres en langue : entiers (pieds pour les distances, faces pour un dé « D6 »).
    m = kw["feet"].match(t) or kw["die"].match(t)
    if m:
        t = m.group("n")
    if re.fullmatch(r"[+−-]?\d+", t):
        return int(t.replace("−", "-"))
    return t


def feature_id(name: str, kw: dict) -> str:
    """Identifiant neutre d'une aptitude : slug du nom sans qualificatif entre parenthèses."""
    return slugify(kw["qualifier"].sub("", name))


def _abilities(text: str, kw: dict) -> list[str]:
    out = []
    for w in re.findall(r"[A-Z][a-z]+", text):
        if w in kw["abilities"]:
            out.append(kw["abilities"][w])
    return out


def _progression(table: dict, kw: dict) -> tuple[list[dict], list[str]]:
    header = [kw["slot_banner"].sub("", h).strip() for h in table["header"]]
    cols = []
    for h in header:
        if re.fullmatch(r"\d", h):
            cols.append(("slot", int(h)))
        elif h == kw["level_col"]:
            cols.append(("level", None))
        elif h == kw["pb_col"]:
            cols.append(("pb", None))
        elif h == kw["features_col"]:
            cols.append(("features", None))
        else:
            cols.append(("col", slugify(h).replace("-", "_")))
    rows = []
    for r in table["rows"]:
        entry: dict = {"level": None, "proficiency_bonus": None, "features": [], "columns": {}, "spell_slots": None}
        slots: dict[int, int] = {}
        for (kind, key), cell in zip(cols, r):
            v = _cell_value(cell, kw)
            if kind == "level":
                entry["level"] = v
            elif kind == "pb":
                entry["proficiency_bonus"] = v
            elif kind == "features":
                labels = [] if v is None else [f.strip() for f in str(v).split(", ")]
                entry["features"] = [feature_id(f, kw) for f in labels]
                entry["_labels"] = labels
            elif kind == "slot":
                slots[key] = v or 0
            else:
                entry["columns"][key] = v
        if slots:
            entry["spell_slots"] = [slots.get(i, 0) for i in range(1, max(slots) + 1)]
        rows.append(entry)
    return rows, header


def _features(lines: list[Line], lo: int, hi: int, kw: dict) -> list[dict]:
    hs = [h for h in headings(lines, lo, hi, 12.0) if kw["feature"].match(h[2])]
    out = []
    for n, (start, after, title) in enumerate(hs):
        end = hs[n + 1][0] if n + 1 < len(hs) else hi
        m = kw["feature"].match(title)
        out.append({"level": int(m.group("level")), "feature_id": feature_id(m.group("name"), kw), "name": m.group("name"),
                    "text_md": lines_to_markdown(lines[after:end])})
    return out


def parse_classes(
    lines: list[Line], nodes: list[SectionNode], edition_id: str, lang: str, errata: dict
) -> tuple[TypeResult, TypeResult]:
    kw = KEYWORDS[lang]
    chapter = node_by_title(nodes, kw["chapter"])
    class_nodes = children(nodes, chapter)
    classes, subclasses = [], []
    errors: list[str] = []
    sub_nodes = []
    for cn in class_nodes:
        cid = "class/" + slugify(cn.title)
        kids = children(nodes, cn)
        lo, hi = own_range(nodes, cn, len(lines))
        own_md = lines_to_markdown(lines[lo:hi])
        option_groups = []
        for k in kids:
            if kw["options"].match(k.title):
                a, b = own_range(nodes, k, len(lines))
                option_groups.append({"title": k.title, "text_md": lines_to_markdown(lines[a:b])})
        traits = {}
        for m in kw["kv"].finditer(own_md):
            key = kw["traits"].get(strip_md(m.group("key")))
            if key:
                traits[key] = strip_md(m.group("value"))
        missing = [k for k in ("primary_ability", "hit_point_die", "saving_throws", "skill_proficiencies") if k not in traits]
        tables = md_tables(own_md)
        prog_table = next((t for t in tables if t["caption"] and kw["features_caption"].match(t["caption"])
                           and kw["features_caption"].match(t["caption"]).group("cls") == cn.title), None)
        if missing or prog_table is None:
            errors.append(f"{cn.title}: traits ou tableau de progression introuvables ({missing})")
            continue
        progression, header = _progression(prog_table, kw)
        features = _features(lines, lo, hi, kw)
        hd = kw["hit_die"].match(traits["hit_point_die"])
        skills = traits["skill_proficiencies"]
        sm = kw["choose"].match(skills)
        am = kw["any_skill"].match(skills)
        skill_data = (
            {"choose": int(sm.group("n")), "options": [slugify(s).replace("-", "_") for s in kw["list_split"].split(sm.group("options")) if s]}
            if sm else {"choose": int(am.group("n")), "options": None} if am else None
        )
        weapons = traits.get("weapon_proficiencies", "")
        armor = traits.get("armor_training", "")
        data = {
            "hit_die": int(hd.group("n")) if hd else None,
            "primary_abilities": _abilities(traits["primary_ability"], kw),
            "saving_throws": _abilities(traits["saving_throws"], kw),
            "skill_proficiencies": skill_data,
            "weapon_proficiencies": [v for k, v in kw["weapons"].items() if k.lower() in weapons.lower()],
            "armor_training": [v for k, v in kw["armor"].items() if k.lower() in armor.lower()],
            "progression": progression,
            "features": [{"level": f["level"], "feature_id": f["feature_id"]} for f in features],
            "subclasses": [],
        }
        loc = {k: traits.get(k) for k in kw["traits"].values()} | {
            "progression_header": header,
            "progression_features": [r.pop("_labels", []) for r in progression],
            "features": features,
            "option_groups": option_groups,
        }
        # Contrôle : chaque aptitude du tableau de progression a son titre « Level N: Nom ».
        # Une aptitude répétée (« Ability Score Improvement », « Action Surge (two uses) ») est décrite
        # une seule fois, au premier niveau où elle apparaît.
        for row, labels in zip(progression, loc["progression_features"]):
            for label, fid in zip(labels, row["features"]):
                if label in kw["no_feature"]:
                    continue
                if not any(f["level"] <= row["level"] and f["feature_id"] == fid for f in features):
                    errors.append(f"{cid}: aptitude du tableau sans description : niveau {row['level']} {label!r}")
        text_md = "\n\n".join([own_md] + [f"## {g['title']}\n\n{g['text_md']}" for g in option_groups])
        ent = make_entity("class", cn.title, edition_id, cn.id, lang, data, loc, text_md, lines[cn.start].page)
        classes.append(ent)
        for k in kids:
            m = kw["subclass"].match(k.title)
            if not m:
                continue
            sub_nodes.append(k)
            if m.group("cls") != cn.title:
                errors.append(f"{k.title}: sous-classe rangée sous {cn.title}")
            a, b = own_range(nodes, k, len(lines))
            feats = _features(lines, a, b, kw)
            first = next((i for i in range(a, b) if any(i == h[0] for h in headings(lines, a, b, 12.0) if kw["feature"].match(h[2]))), b)
            intro = lines_to_markdown(lines[a:first])
            sub_md = lines_to_markdown(lines[a:b])
            sid = "subclass/" + slugify(m.group("name"))
            data["subclasses"].append(sid)
            subclasses.append(
                make_entity(
                    "subclass", m.group("name"), edition_id, k.id, lang,
                    {"class_id": cid, "features": [{"level": f["level"], "feature_id": f["feature_id"]} for f in feats]},
                    {"title": k.title, "intro": intro or None, "features": feats},
                    sub_md, lines[k.start].page,
                )
            )
    all_subs = [n for n in nodes if kw["subclass"].match(n.title)]
    cls_result = TypeResult(
        key="class",
        entities=classes,
        expected=len(class_nodes),
        expected_source="sous-sections du sommaire sous « Classes »",
        errors=errors,
    )
    sub_result = TypeResult(
        key="subclass",
        entities=subclasses,
        expected=len(all_subs),
        expected_source="entrées du sommaire « <Classe> Subclass: <Nom> »",
        details={"under_class": len(sub_nodes)},
    )
    return cls_result, sub_result
