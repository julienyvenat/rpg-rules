from __future__ import annotations

import json
from pathlib import Path

import pytest

from rpg_rules.ingest.build import ingest_en, ingest_fr
from rpg_rules.ingest.extract import extract_lines, read_toc
from rpg_rules.ingest.sources import EDITION_DIR, SOURCES

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
CACHE_DIR = ROOT / ".cache"
EN_PDF = SOURCES_DIR / SOURCES["en"]["filename"]
FR_PDF = SOURCES_DIR / SOURCES["fr"]["filename"]


@pytest.fixture(scope="session")
def en_pdf() -> Path:
    if not EN_PDF.exists():
        pytest.skip("PDF EN absent : lancer scripts/fetch_sources.py")
    return EN_PDF


@pytest.fixture(scope="session")
def fr_pdf() -> Path:
    if not FR_PDF.exists():
        pytest.skip("PDF FR absent : lancer scripts/fetch_sources.py")
    return FR_PDF


@pytest.fixture(scope="session")
def en_lines(en_pdf):
    return extract_lines(en_pdf, CACHE_DIR)


@pytest.fixture(scope="session")
def en_toc(en_pdf):
    return read_toc(en_pdf)


@pytest.fixture(scope="session")
def built(en_pdf, tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("data")
    ingest_en(SOURCES_DIR, out, CACHE_DIR)
    ingest_fr(SOURCES_DIR, out, CACHE_DIR)  # même séquence que la CLI : l'EN, puis le FR qui écrit les enregistrements bilingues
    return out


@pytest.fixture(scope="session")
def edition_dir(built) -> Path:
    return built / EDITION_DIR


@pytest.fixture(scope="session")
def spells(edition_dir) -> dict[str, dict]:
    data = json.loads((edition_dir / "entities" / "spell.json").read_text(encoding="utf-8"))
    return {e["id"]: e for e in data}


@pytest.fixture(scope="session")
def sections(edition_dir) -> dict[str, dict]:
    data = json.loads((edition_dir / "sections.json").read_text(encoding="utf-8"))
    return {s["id"]: s for s in data}


ENTITY_TYPES = [
    "spell", "monster", "magic_item", "condition", "glossary_term", "class", "subclass",
    "species", "background", "feat", "equipment",
]


@pytest.fixture(scope="session")
def entities(edition_dir) -> dict[str, dict[str, dict]]:
    out = {}
    for t in ENTITY_TYPES:
        data = json.loads((edition_dir / "entities" / f"{t}.json").read_text(encoding="utf-8"))
        out[t] = {e["id"]: e for e in data}
    return out


@pytest.fixture(scope="session")
def report(edition_dir) -> dict:
    return json.loads((edition_dir / "ingest_report.json").read_text(encoding="utf-8"))
