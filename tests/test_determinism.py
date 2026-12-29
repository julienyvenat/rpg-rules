import re
from pathlib import Path

from rpg_rules.ingest.build import ingest_en, ingest_fr

from .conftest import CACHE_DIR, ROOT, SOURCES_DIR


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*.json"))}


def test_en_then_fr_twice_is_byte_identical(built, tmp_path):
    ingest_en(SOURCES_DIR, tmp_path, CACHE_DIR)
    ingest_fr(SOURCES_DIR, tmp_path, CACHE_DIR)
    first, second = _files(built), _files(tmp_path)
    assert first.keys() == second.keys()
    for name in first:
        assert first[name] == second[name], name


def _not_ingested(name: str) -> bool:
    # Écrits hors de l'ingest : paquets de résolution (scripts/build_*_package.py), système text-only et manifestes de
    # module (CDC Systèmes de règles multiples, lot 1), à la main ; Starfinder 2e importé par scripts/build_sf2e.py (lot 4).
    return ("/resolution_versions/" in name or name.startswith(("text-only/", "sf2e/"))
            or name.endswith("/module.json"))


def test_committed_data_is_up_to_date(built):
    committed = {k: v for k, v in _files(ROOT / "data").items() if not _not_ingested(k)}
    assert committed, "data/ vide : lancer rpg-rules ingest --lang en puis --lang fr"
    assert committed == _files(built)


def test_json_format(built):
    for name, content in _files(built).items():
        text = content.decode("utf-8")
        assert text.endswith("}\n") or text.endswith("]\n"), name
        assert not re.search(r"\\u00[01][0-9a-f]", text), name
        assert "\\u00e9" not in text and "\\u2019" not in text, name
