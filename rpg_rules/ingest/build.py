from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .classes import parse_classes
from .common import TypeResult
from .equipment import parse_equipment
from .errata import MONSTER_ERRATA, SPELL_LIST_DISCREPANCIES
from .extract import Line, extract_lines, join_lines, read_toc, sha256_file
from .feats import parse_feats
from .glossary import parse_glossary
from .magic_items import parse_magic_items
from .markdown import PARAGRAPH_GAP, line_kind
from .monsters import parse_monsters
from .origins import parse_backgrounds, parse_species
from .refs import link_all
from .schemas import SCHEMAS
from .sections import SectionNode, assign_lines, build_tree, locate, section_records
from .sources import EDITION_DIR, EDITION_ID, SOURCES, SYSTEM_ID
from .spells import KEYWORDS as SPELL_KEYWORDS
from .spells import parse_class_spell_list, parse_spells

LEGAL = {
    "en": {"title": "Legal Information", "attribution_start": "This work includes material"},
    "fr": {"title": "Informations légales", "attribution_start": "Cette œuvre inclut du matériel"},
}
MODIFICATION_NOTICE = {
    "en": "Restructured into data (JSON) by rpg-rules: text reorganized into sections and structured entities.",
    "fr": "Restructuré en données (JSON) par rpg-rules : texte réorganisé en sections et en entités structurées.",
}
SYSTEM = {"id": SYSTEM_ID, "name": {"en": "Fifth Edition (SRD)", "fr": "Cinquième édition (SRD)"}, "publisher": None}
SPELL_SECTION_TITLE = {"en": "Spell Descriptions"}
SPELLS_CHAPTER_TITLE = {"en": "Spells"}


class IngestError(RuntimeError):
    pass


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")


def _paragraphs(lines: list[Line]) -> list[str]:
    paras: list[list[str]] = []
    prev: Line | None = None
    for l in lines:
        if prev is None or l.indented or l.y - prev.y > l.size * PARAGRAPH_GAP or l.page != prev.page:
            paras.append([])
        paras[-1].append(l.text)
        prev = l
    return [join_lines(p) for p in paras]


def legal_text(lines: list[Line], lang: str) -> tuple[str, str]:
    cfg = LEGAL[lang]
    idx = next(
        (i for i, l in enumerate(lines) if line_kind(l) == "heading" and l.text == cfg["title"]),
        None,
    )
    if idx is None:
        raise IngestError(f"page « {cfg['title']} » introuvable")
    page = lines[idx].page
    body = [l for l in lines[idx + 1:] if l.page == page]
    paras = _paragraphs(body)
    attribution = next((p for p in paras if p.startswith(cfg["attribution_start"])), None)
    if attribution is None:
        raise IngestError("déclaration d'attribution introuvable")
    return "\n\n".join(paras), attribution


def _range(nodes: list, node, total: int) -> tuple[int, int]:
    idx = nodes.index(node)
    return node.heading_end, nodes[idx + 1].start if idx + 1 < len(nodes) else total


def parse_all_spells(lines: list[Line], nodes: list[SectionNode], lang: str) -> TypeResult:
    titles = {n.id: n.title for n in nodes}
    spell_node = next(
        (
            n
            for n in nodes
            if n.title == SPELL_SECTION_TITLE[lang] and titles.get(n.parent_id) == SPELLS_CHAPTER_TITLE[lang]
        ),
        None,
    )
    if spell_node is None:
        raise IngestError("section des descriptions de sorts introuvable dans le sommaire")
    lo, hi = _range(nodes, spell_node, len(lines))
    parsed = parse_spells(lines, lo, hi, EDITION_ID, spell_node.id, lang)
    claimed = {i for p in parsed for i in range(p.start, p.end)}

    errors: list[str] = []
    warnings: list[str] = []
    list_rx = SPELL_KEYWORDS[lang]["spell_list"]
    lists = []
    list_sections = []
    for n in nodes:
        m = list_rx.match(n.title)
        if m:
            a, b = _range(nodes, n, len(lines))
            list_sections.append(n.id)
            lists.extend(parse_class_spell_list(lines, a, b, m.group("cls"), lang))
    expected: dict[str, dict] = {}
    for e in lists:
        rec = expected.setdefault(
            e.name.casefold(), {"name": e.name, "level": e.level, "school": e.school, "classes": set()}
        )
        if (rec["level"], rec["school"]) != (e.level, e.school):
            errors.append(f"listes de sorts incohérentes pour {e.name}")
        rec["classes"].add(e.cls)

    entities = [p.entity for p in parsed]
    known = SPELL_LIST_DISCREPANCIES[lang]
    for e in entities:
        exp = expected.get(e["name"][lang].casefold())
        d = e["data"]
        if exp is None:
            problems = ["missing"]
        else:
            problems = [f for f in ("level", "school") if d[f] != exp[f]]
            if set(d["classes"]) != exp["classes"]:
                problems.append("classes")
        listed = sorted(known[e["id"]]["fields"]) if e["id"] in known else []
        if sorted(problems) != listed:
            errors.append(
                f"{e['id']}: écart avec les listes de classe {sorted(problems)} différent de errata.py {listed}"
            )
        elif problems:
            warnings.append(f"{e['id']}: écart connu de la source avec les listes de classe {problems}")
    names = {e["name"][lang].casefold() for e in entities}
    for k, v in sorted(expected.items()):
        if k not in names:
            errors.append(f"sort des listes de classe non trouvé dans les descriptions : {v['name']}")
    ids = {e["id"] for e in entities}
    for sid in sorted(known):
        if sid not in ids:
            errors.append(f"errata obsolète : {sid} introuvable")
    expected_count = len(expected) + sum(1 for p in known.values() if p["fields"] == ["missing"])
    return TypeResult(
        key="spell",
        entities=entities,
        expected=expected_count,
        expected_source="union des tableaux des sections du sommaire « <Classe> Spell List » + sorts absents des listes (errata.py)",
        errors=errors,
        warnings=warnings,
        claimed=claimed,
        details={
            "in_class_lists": len(expected),
            "spell_list_sections": list_sections,
            "toc_entries_under_spell_descriptions": sum(1 for n in nodes if n.parent_id == spell_node.id),
        },
    )


TYPE_ORDER = [
    "spell", "monster", "magic_item", "condition", "glossary_term", "class", "subclass",
    "species", "background", "feat", "equipment",
]


def _run(name: str, fn, *args):
    try:
        out = fn(*args)
    except Exception as e:  # une exception d'analyseur devient une erreur du rapport
        return None, f"{name}: {type(e).__name__}: {e}"
    return out, None


def _cross_checks(results: dict[str, TypeResult]) -> list[str]:
    errors = []
    ids = {e["id"] for r in results.values() for e in r.entities}
    for e in results["background"].entities if "background" in results else []:
        if e["data"]["feat"] not in ids:
            errors.append(f"{e['id']}: don d'origine inconnu {e['data']['feat']}")
    for e in results["subclass"].entities if "subclass" in results else []:
        if e["data"]["class_id"] not in ids:
            errors.append(f"{e['id']}: classe inconnue {e['data']['class_id']}")
    for e in results["class"].entities if "class" in results else []:
        for sid in e["data"]["subclasses"]:
            if sid not in ids:
                errors.append(f"{e['id']}: sous-classe inconnue {sid}")
    all_ids = [e["id"] for r in results.values() for e in r.entities]
    for d in sorted({i for i in all_ids if all_ids.count(i) > 1}):
        errors.append(f"identifiant en double : {d}")
    return errors


def ingest_en(sources_dir: Path, out_dir: Path, cache_dir: Path | None = None) -> dict:
    lang = "en"
    src = SOURCES[lang]
    pdf = Path(sources_dir) / src["filename"]
    if not pdf.exists():
        raise IngestError(f"{pdf} absent : lancer scripts/fetch_sources.py")
    digest = sha256_file(pdf)
    if digest != src["sha256"]:
        raise IngestError(f"sha256 inattendu pour {pdf} : {digest}")

    root = Path(out_dir)
    edir = root / EDITION_DIR
    lines = extract_lines(pdf, cache_dir)
    toc = read_toc(pdf)
    nodes = build_tree(toc)
    locate(nodes, lines)

    errors: list[str] = []
    results: dict[str, TypeResult] = {}
    calls = [
        ("spell", parse_all_spells, (lines, nodes, lang)),
        ("monster", parse_monsters, (lines, nodes, EDITION_ID, lang, MONSTER_ERRATA[lang])),
        ("magic_item", parse_magic_items, (lines, nodes, EDITION_ID, lang, {})),
        ("condition+glossary_term", parse_glossary, (lines, nodes, EDITION_ID, lang, {})),
        ("class+subclass", parse_classes, (lines, nodes, EDITION_ID, lang, {})),
        ("species", parse_species, (lines, nodes, EDITION_ID, lang, {})),
        ("background", parse_backgrounds, (lines, nodes, EDITION_ID, lang, {})),
        ("feat", parse_feats, (lines, nodes, EDITION_ID, lang, {})),
        ("equipment", parse_equipment, (lines, nodes, EDITION_ID, lang, {})),
    ]
    for name, fn, args in calls:
        out, err = _run(name, fn, *args)
        if err:
            errors.append(err)
            continue
        for r in out if isinstance(out, tuple) else (out,):
            results[r.key] = r

    for key, r in results.items():
        validator = Draft202012Validator(SCHEMAS[key])
        for e in r.entities:
            for err in validator.iter_errors(e["data"]):
                r.errors.append(f"{e['id']}: {err.message}")
            if not (e["text_md"][lang] or "").strip():
                r.errors.append(f"{e['id']}: text_md vide")
        if len(r.entities) != r.expected:
            r.errors.append(f"nombre de {key} {len(r.entities)} différent de la référence {r.expected}")
        r.entities.sort(key=lambda e: e["id"])
    errors.extend(_cross_checks(results))

    report = {
        lang: {
            "toc_entries": len(toc),
            "sections": len(nodes),
            "types": {
                k: {
                    "count": len(r.entities),
                    "expected": r.expected,
                    "expected_source": r.expected_source,
                    "errors": r.errors,
                    "warnings": r.warnings,
                }
                | r.details
                for k, r in sorted(results.items(), key=lambda kv: TYPE_ORDER.index(kv[0]))
            },
        },
        "errors": errors + [f"{k}: {e}" for k, r in results.items() for e in r.errors],
        "warnings": [f"{k}: {w}" for k, r in results.items() for w in r.warnings],
    }
    missing = [k for k in TYPE_ORDER if k not in results]
    if missing:
        report["errors"].append(f"types non importés : {missing}")
    if report["errors"]:
        dump_json(edir / "ingest_report.json", report)
        raise IngestError("import EN en échec :\n" + "\n".join(report["errors"]))

    claimed = set().union(*(r.claimed for r in results.values()))
    assign_lines(nodes, lines, claimed)
    sections = section_records(nodes, lines, EDITION_ID, lang)
    legal, attribution = legal_text(lines, lang)
    entities = {k: results[k].entities for k in TYPE_ORDER}
    corpus = [e["text_md"][lang] for items in entities.values() for e in items] + [s["body_md"][lang] for s in sections]
    link_all(entities, corpus, lang)

    edition = {
        "id": EDITION_ID,
        "system_id": SYSTEM_ID,
        "version": "5.2.1",
        "title": {"en": "System Reference Document 5.2.1", "fr": None},
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/legalcode",
        "languages": ["en", "fr"],
        "sources": {
            code: {
                "filename": s["filename"],
                "url": s["url"],
                "sha256": s["sha256"],
                "legal_text": legal if code == lang else None,
                "attribution": attribution if code == lang else None,
            }
            for code, s in SOURCES.items()
        },
        "modification_notice": MODIFICATION_NOTICE,
    }

    dump_json(root / SYSTEM_ID / "system.json", SYSTEM)
    dump_json(edir / "edition.json", edition)
    dump_json(edir / "sections.json", sections)
    for key in TYPE_ORDER:
        dump_json(edir / "entity_types" / f"{key}.schema.json", SCHEMAS[key])
        dump_json(edir / "entities" / f"{key}.json", entities[key])
    dump_json(edir / "ingest_report.json", report)
    return report
