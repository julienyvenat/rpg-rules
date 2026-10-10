from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .errata import SPELL_LIST_DISCREPANCIES
from .extract import Line, extract_lines, join_lines, read_toc, sha256_file
from .markdown import PARAGRAPH_GAP, line_kind
from .sections import assign_lines, build_tree, locate, section_records
from .sources import EDITION_DIR, EDITION_ID, SOURCES, SYSTEM_ID
from .spells import KEYWORDS as SPELL_KEYWORDS
from .spells import SPELL_SCHEMA, parse_class_spell_list, parse_spells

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


def ingest_en(sources_dir: Path, out_dir: Path, cache_dir: Path | None = None) -> dict:
    lang = "en"
    src = SOURCES[lang]
    pdf = Path(sources_dir) / src["filename"]
    if not pdf.exists():
        raise IngestError(f"{pdf} absent : lancer scripts/fetch_sources.py")
    digest = sha256_file(pdf)
    if digest != src["sha256"]:
        raise IngestError(f"sha256 inattendu pour {pdf} : {digest}")

    lines = extract_lines(pdf, cache_dir)
    toc = read_toc(pdf)
    nodes = build_tree(toc)
    locate(nodes, lines)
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

    entities = sorted((p.entity for p in parsed), key=lambda e: e["id"])
    ids = [e["id"] for e in entities]
    if len(set(ids)) != len(ids):
        errors.append("identifiants de sorts en double")
    known = SPELL_LIST_DISCREPANCIES[lang]
    warnings: list[str] = []
    validator = Draft202012Validator(SPELL_SCHEMA)
    for e in entities:
        for err in validator.iter_errors(e["data"]):
            errors.append(f"{e['id']}: {err.message}")
        exp = expected.get(e["name"][lang].casefold())
        d = e["data"]
        if exp is None:
            problem = "missing"
        elif d["level"] != exp["level"]:
            problem = "level"
        elif d["school"] != exp["school"]:
            problem = "school"
        elif set(d["classes"]) != exp["classes"]:
            problem = "classes"
        else:
            problem = None
        if problem != known.get(e["id"]):
            errors.append(f"{e['id']}: écart avec les listes de classe ({problem}) non répertorié dans errata.py")
        elif problem:
            warnings.append(f"{e['id']}: écart connu de la source avec les listes de classe ({problem})")
    names = {e["name"][lang].casefold() for e in entities}
    for k, v in sorted(expected.items()):
        if k not in names:
            errors.append(f"sort des listes de classe non trouvé dans les descriptions : {v['name']}")
    expected_count = len(expected) + sum(1 for p in known.values() if p == "missing")

    toc_children = sum(1 for n in nodes if n.parent_id == spell_node.id)
    report = {
        lang: {
            "toc_entries": len(toc),
            "sections": len(nodes),
            "spell": {
                "count": len(entities),
                "expected": expected_count,
                "in_class_lists": len(expected),
                "expected_source": "union des tableaux des sections du sommaire « <Classe> Spell List »",
                "spell_list_sections": list_sections,
                "toc_entries_under_spell_descriptions": toc_children,
            },
        },
        "errors": errors,
        "warnings": warnings,
    }
    if len(entities) != expected_count:
        errors.append(f"nombre de sorts {len(entities)} différent du nombre attendu {expected_count}")
    if errors:
        raise IngestError("import EN en échec :\n" + "\n".join(errors))

    assign_lines(nodes, lines, claimed)
    sections = section_records(nodes, lines, EDITION_ID, lang)
    legal, attribution = legal_text(lines, lang)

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

    root = Path(out_dir)
    edir = root / EDITION_DIR
    dump_json(root / SYSTEM_ID / "system.json", SYSTEM)
    dump_json(edir / "edition.json", edition)
    dump_json(edir / "sections.json", sections)
    dump_json(edir / "entity_types" / "spell.schema.json", SPELL_SCHEMA)
    dump_json(edir / "entities" / "spell.json", entities)
    dump_json(edir / "ingest_report.json", report)
    return report
