from __future__ import annotations

import json
from pathlib import Path

import copy
from collections import Counter
from dataclasses import dataclass

from jsonschema import Draft202012Validator

from .align import align_sections
from .classes import parse_classes
from .common import TypeResult
from .equipment import parse_equipment
from .errata import CLASS_ERRATA, MONSTER_ERRATA, PAIRING_ERRATA, SPELL_LIST_DISCREPANCIES
from .extract import Line, extract_lines, join_lines, normalize_space, read_cover_title, read_toc, sha256_file
from .feats import parse_feats
from .glossary import parse_glossary
from .magic_items import parse_magic_items
from .markdown import PARAGRAPH_GAP, line_kind
from .monsters import parse_monsters
from .origins import parse_backgrounds, parse_species
from .pair import Pairer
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
SPELL_SECTION_TITLE = {"en": "Spell Descriptions", "fr": "Description des sorts"}
SPELLS_CHAPTER_TITLE = {"en": "Spells", "fr": "Sorts"}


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
    paras: list[str] = []
    for p in _paragraphs(body):
        if paras and paras[-1].endswith("/"):  # URL coupée à la fin d'une ligne : la suite en est le prolongement
            paras[-1] += p
        else:
            paras.append(p)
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
            normalize_space(e.name).casefold(), {"name": e.name, "level": e.level, "school": e.school, "classes": set()}
        )
        if (rec["level"], rec["school"]) != (e.level, e.school):
            errors.append(f"listes de sorts incohérentes pour {e.name}")
        rec["classes"].add(e.cls)

    entities = [p.entity for p in parsed]
    known = SPELL_LIST_DISCREPANCIES[lang]
    for e in entities:
        exp = expected.get(normalize_space(e["name"][lang]).casefold())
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
    names = {normalize_space(e["name"][lang]).casefold() for e in entities}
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


def analyze(lines: list[Line], nodes: list[SectionNode], lang: str) -> tuple[dict[str, TypeResult], list[str]]:
    """Exécute tous les analyseurs d'une langue (mêmes analyseurs, seuls les dictionnaires changent) et valide
    les données ; renvoie les résultats par type et les erreurs hors type."""
    errors: list[str] = []
    results: dict[str, TypeResult] = {}
    calls = [
        ("spell", parse_all_spells, (lines, nodes, lang)),
        ("monster", parse_monsters, (lines, nodes, EDITION_ID, lang, MONSTER_ERRATA[lang])),
        ("magic_item", parse_magic_items, (lines, nodes, EDITION_ID, lang, {})),
        ("condition+glossary_term", parse_glossary, (lines, nodes, EDITION_ID, lang, {})),
        ("class+subclass", parse_classes, (lines, nodes, EDITION_ID, lang, CLASS_ERRATA[lang])),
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
    return results, errors


@dataclass
class Prepared:
    """Résultat de l'analyse d'une langue, avant écriture."""

    lang: str
    lines: list[Line]
    nodes: list[SectionNode]
    results: dict[str, TypeResult]
    errors: list[str]
    sections: list[dict]
    entities: dict[str, list[dict]]
    legal: str
    attribution: str
    title: str
    report: dict


def _check_pdf(sources_dir: Path, lang: str) -> Path:
    src = SOURCES[lang]
    pdf = Path(sources_dir) / src["filename"]
    if not pdf.exists():
        raise IngestError(f"{pdf} absent : lancer scripts/fetch_sources.py")
    digest = sha256_file(pdf)
    if digest != src["sha256"]:
        raise IngestError(f"sha256 inattendu pour {pdf} : {digest}")
    return pdf


def _lang_report(nodes: list, results: dict[str, TypeResult], toc_entries: int | None, expected_from=None) -> dict:
    return {
        "toc_entries": toc_entries,
        "sections": len(nodes),
        "types": {
            k: {
                "count": len(r.entities),
                "expected": r.expected if expected_from is None else expected_from[k],
                "expected_source": r.expected_source if expected_from is None else "nombre d'entités EN du même type",
                "errors": r.errors,
                "warnings": r.warnings,
            }
            | r.details
            for k, r in sorted(results.items(), key=lambda kv: TYPE_ORDER.index(kv[0]))
        },
    }


def _finish(lang: str, lines, nodes, results, errors, toc_entries, expected_from=None) -> Prepared:
    claimed = set().union(*(r.claimed for r in results.values())) if results else set()
    assign_lines(nodes, lines, claimed)
    sections = section_records(nodes, lines, EDITION_ID, lang)
    entities = {k: results[k].entities for k in TYPE_ORDER if k in results}
    return Prepared(
        lang=lang, lines=lines, nodes=nodes, results=results, errors=errors, sections=sections,
        entities=entities, legal="", attribution="", title="",
        report=_lang_report(nodes, results, toc_entries, expected_from),
    )


def _link(prep: Prepared) -> None:
    corpus = [e["text_md"][prep.lang] for items in prep.entities.values() for e in items]
    corpus += [s["body_md"][prep.lang] for s in prep.sections]
    link_all(prep.entities, corpus, prep.lang)


def prepare_en(sources_dir: Path, cache_dir: Path | None = None) -> Prepared:
    lang = "en"
    pdf = _check_pdf(sources_dir, lang)
    lines = extract_lines(pdf, cache_dir)
    toc = read_toc(pdf)
    nodes = build_tree(toc)
    locate(nodes, lines)
    results, errors = analyze(lines, nodes, lang)
    prep = _finish(lang, lines, nodes, results, errors, len(toc))
    prep.legal, prep.attribution = legal_text(lines, lang)
    prep.title = read_cover_title(pdf)
    _link(prep)
    return prep


def _errors_of(report_lang: dict, errors: list[str], results: dict[str, TypeResult], lang: str) -> list[str]:
    out = list(errors) + [f"{lang}/{k}: {e}" for k, r in results.items() for e in r.errors]
    missing = [k for k in TYPE_ORDER if k not in results]
    if missing:
        out.append(f"{lang}: types non importés : {missing}")
    return out


def _sources_block(prep_en: Prepared, prep_fr: Prepared | None) -> dict:
    out = {}
    for code, s in SOURCES.items():
        prep = {"en": prep_en, "fr": prep_fr}[code]
        out[code] = {
            "filename": s["filename"],
            "url": s["url"],
            "sha256": s["sha256"],
            "legal_text": prep.legal if prep else None,
            "attribution": prep.attribution if prep else None,
        }
    return out


def _write_common(root: Path, edition: dict, sections: list[dict], entities: dict, report: dict) -> None:
    edir = root / EDITION_DIR
    dump_json(root / SYSTEM_ID / "system.json", SYSTEM)
    dump_json(edir / "edition.json", edition)
    dump_json(edir / "sections.json", sections)
    for key in TYPE_ORDER:
        dump_json(edir / "entity_types" / f"{key}.schema.json", SCHEMAS[key])
        dump_json(edir / "entities" / f"{key}.json", entities[key])
    dump_json(edir / "ingest_report.json", report)
    from .mechanics import write_snapshot
    # EN is a preparation stage; archive immutable snapshots after FR pairing.
    write_snapshot(edir, publish_archive='fr' in report)


def ingest_en(sources_dir: Path, out_dir: Path, cache_dir: Path | None = None) -> dict:
    root = Path(out_dir)
    prep = prepare_en(sources_dir, cache_dir)
    report = {
        "en": prep.report,
        "errors": _errors_of(prep.report, prep.errors, prep.results, "en"),
        "warnings": [f"{k}: {w}" for k, r in prep.results.items() for w in r.warnings],
    }
    report["errors"] = [e.removeprefix("en/") for e in report["errors"]]
    if report["errors"]:
        dump_json(root / EDITION_DIR / "ingest_report.json", report)
        raise IngestError("import EN en échec :\n" + "\n".join(report["errors"]))
    edition = {
        "id": EDITION_ID,
        "system_id": SYSTEM_ID,
        "version": "5.2.1",
        "title": {"en": prep.title, "fr": None},
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/legalcode",
        "languages": ["en", "fr"],
        "sources": _sources_block(prep, None),
        "modification_notice": MODIFICATION_NOTICE,
    }
    _write_common(root, edition, prep.sections, prep.entities, report)
    return report


def _merge_sections(en: list[dict], fr: list[dict]) -> tuple[list[dict], list[str]]:
    errors = []
    fr_by_id = {s["id"]: s for s in fr}
    out = []
    for s in en:
        f = fr_by_id.get(s["id"])
        if f is None:
            errors.append(f"section {s['id']} sans équivalent FR")
            continue
        rec = copy.deepcopy(s)
        for key in ("title", "body_md", "page"):
            rec[key]["fr"] = f[key]["fr"]
        for key in ("parent_id", "order", "depth"):
            if f[key] != s[key]:
                errors.append(f"section {s['id']} : {key} différent entre EN et FR")
        out.append(rec)
    errors += [f"section FR {i} sans équivalent EN" for i in sorted(set(fr_by_id) - {s["id"] for s in en})]
    return out, errors


def _merge_entities(
    en: dict[str, list[dict]], fr_by_id: dict[str, dict], pairs: dict[str, str],
    fr_localized: dict[str, dict],
) -> tuple[dict[str, list[dict]], list[str], dict]:
    """Un enregistrement par entité : id, données et structure de l'EN, textes des deux langues."""
    errors: list[str] = []
    by_en = {e: f for f, e in pairs.items()}
    out: dict[str, list[dict]] = {}
    stats = {"entities": 0, "refs_identical": 0, "refs_en_only": 0, "refs_fr_only": 0, "refs_both_differ": 0}
    for typ, items in en.items():
        out[typ] = []
        for e in items:
            f = fr_by_id[by_en[e["id"]]]
            rec = copy.deepcopy(e)
            for key in ("name", "text_md", "page"):
                rec[key]["fr"] = f[key]["fr"]
            if typ in ("class", "subclass") and f["id"] not in fr_localized:
                errors.append(f"{e['id']}: descriptions FR sans conversion des identifiants neutres")
                continue
            rec["localized"]["fr"] = copy.deepcopy(fr_localized.get(f["id"], f["localized"]["fr"]))
            if f["section_id"] != e["section_id"]:
                errors.append(f"{e['id']}: section {e['section_id']} en EN et {f['section_id']} en FR")
            fr_refs = {pairs[r] for r in f["refs"]}
            en_refs = set(e["refs"])
            rec["refs"] = sorted(en_refs | fr_refs)
            stats["entities"] += 1
            if en_refs == fr_refs:
                stats["refs_identical"] += 1
            else:
                stats["refs_en_only"] += bool(en_refs - fr_refs)
                stats["refs_fr_only"] += bool(fr_refs - en_refs)
                stats["refs_both_differ"] += bool(en_refs - fr_refs) and bool(fr_refs - en_refs)
            out[typ].append(rec)
        out[typ].sort(key=lambda r: r["id"])
    return out, errors, stats


def ingest_fr(sources_dir: Path, out_dir: Path, cache_dir: Path | None = None) -> dict:
    """Importe le PDF FR, l'apparie à l'EN et écrit les enregistrements bilingues (l'EN est recalculé en mémoire
    depuis son PDF, de façon déterministe : le résultat ne dépend pas de l'état de data/)."""
    root = Path(out_dir)
    edir = root / EDITION_DIR
    en = prepare_en(sources_dir, cache_dir)
    en_errors = _errors_of(en.report, en.errors, en.results, "en")
    pdf = _check_pdf(sources_dir, "fr")
    lines = extract_lines(pdf, cache_dir)
    al = align_sections(en.lines, en.nodes, lines)
    results, errors = analyze(lines, al.nodes, "fr")
    expected = {k: len(en.entities[k]) for k in TYPE_ORDER}
    fr = _finish("fr", lines, al.nodes, results, errors, None, expected)
    fr.legal, fr.attribution = legal_text(lines, "fr")
    fr.title = read_cover_title(pdf)
    _link(fr)

    report = {
        "en": en.report,
        "fr": fr.report | {"alignment": al.stats},
        "errors": en_errors + _errors_of(fr.report, fr.errors + al.errors, fr.results, "fr"),
        "warnings": [f"{k}: {w}" for k, r in en.results.items() for w in r.warnings]
        + [f"fr/{k}: {w}" for k, r in fr.results.items() for w in r.warnings],
    }
    for k in TYPE_ORDER:
        if k in fr.results and k in en.results and len(fr.entities[k]) != len(en.entities[k]):
            report["errors"].append(f"fr/{k}: {len(fr.entities[k])} entités contre {len(en.entities[k])} en EN")
    if len(fr.sections) != len(en.sections):
        report["errors"].append(f"{len(fr.sections)} sections FR contre {len(en.sections)} en EN")

    entities, sections = en.entities, en.sections
    if not report["errors"]:
        pairer = Pairer(copy.deepcopy(en.entities), copy.deepcopy(fr.entities))
        res = pairer.run()
        by_method: dict[str, Counter] = {}
        for fid, method in res.methods.items():
            by_method.setdefault(pairer.fr_by_id[fid]["type"], Counter())[method] += 1
        report["pairing"] = {
            "pairs": len(res.pairs),
            "by_type_and_method": {t: dict(sorted(c.items())) for t, c in sorted(by_method.items())},
            "manual_pairs": {
                fid: {"en": d["en"], "proof": d["proof"]} for fid, d in sorted(PAIRING_ERRATA.items())
            },
            "weak_pairs": {
                fid: {"en": res.pairs[fid], "method": m}
                for fid, m in sorted(res.methods.items())
                if m in ("empreinte", "élimination")
            },
            "data_divergences": sorted(res.warnings),
            "errors": res.errors,
        }
        report["errors"] += [f"appariement : {e}" for e in res.errors]
        if not res.errors:
            fr_by_id = {e["id"]: e for items in fr.entities.values() for e in items}
            entities, merge_errors, ref_stats = _merge_entities(en.entities, fr_by_id, res.pairs, res.fr_localized)
            sections, section_errors = _merge_sections(en.sections, fr.sections)
            report["errors"] += merge_errors + section_errors
            report["refs"] = ref_stats
    if report["errors"]:
        dump_json(edir / "ingest_report.json", report)
        raise IngestError("import FR en échec :\n" + "\n".join(report["errors"]))

    edition = {
        "id": EDITION_ID,
        "system_id": SYSTEM_ID,
        "version": "5.2.1",
        "title": {"en": en.title, "fr": fr.title},
        "license": "CC-BY-4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/legalcode",
        "languages": ["en", "fr"],
        "sources": _sources_block(en, fr),
        "modification_notice": MODIFICATION_NOTICE,
    }
    _write_common(root, edition, sections, entities, report)
    return report
