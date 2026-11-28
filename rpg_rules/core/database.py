"""Reconstruction atomique de la base dérivée des JSON versionnés."""
from __future__ import annotations

import os
import tempfile
import unicodedata
from pathlib import Path

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

from .models import load_edition
from .mechanics import load_snapshot

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "data"
DEFAULT_DB = ROOT / ".cache" / "rules.sqlite"


def normalize_name(value: str | None) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value or "") if not unicodedata.combining(c)).casefold().replace("’", "'").strip()


def database_engine(path: Path):
    engine = create_engine("sqlite:///" + str(path.resolve()), connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def configure(connection, record):
        connection.create_function("normalize_name", 1, normalize_name, deterministic=True)

    return engine


def build_database(data_dir: Path = DEFAULT_DATA, db_path: Path = DEFAULT_DB) -> dict:
    data_dir, db_path = Path(data_dir), Path(db_path)
    editions = sorted(data_dir.glob("*/*/edition.json"))
    if not editions:
        raise ValueError("Aucune édition dans le dossier de données")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(prefix="rules-", suffix=".sqlite", dir=db_path.parent)
    os.close(fd)
    engine = database_engine(Path(staging))
    counts = {"editions": 0, "entities": 0, "sections": 0, "documents": 0}
    try:
        SQLModel.metadata.create_all(engine)
        with engine.begin() as conn:
            conn.execute(text("CREATE VIRTUAL TABLE search_document USING fts5(edition UNINDEXED, kind UNINDEXED, ident UNINDEXED, lang UNINDEXED, name, body, tokenize='unicode61 remove_diacritics 2')"))
        with Session(engine) as session:
            for path in editions:
                loaded = load_edition(path.parent)
                session.merge(loaded.system)
                session.add(loaded.edition)
                mechanics=load_snapshot(path.parent/"character_mechanics.json",loaded.edition.id)
                versions={mechanics.version:mechanics} if mechanics is not None else {}
                for snapshot_path in sorted((path.parent/'character_mechanics_versions').glob('*.json')):
                    archived=load_snapshot(snapshot_path,loaded.edition.id)
                    if archived.version in versions and archived.sha256!=versions[archived.version].sha256:
                        raise ValueError('Conflicting mechanics snapshots')
                    versions[archived.version]=archived
                session.add_all(versions.values())
                session.add_all(loaded.entity_types + loaded.sections + loaded.entities)
                session.flush()
                counts["editions"] += 1
                counts["entities"] += len(loaded.entities)
                counts["sections"] += len(loaded.sections)
                documents = []
                for items, kind in ((loaded.entities, "entity"), (loaded.sections, "section")):
                    for item in items:
                        for lang in loaded.edition.languages:
                            names = item.name if kind == "entity" else item.title
                            bodies = item.text_md if kind == "entity" else item.body_md
                            documents.append({"edition": loaded.edition.id, "kind": kind, "ident": item.id,
                                              "lang": lang, "name": names.get(lang) or "", "body": bodies.get(lang) or ""})
                if documents:  # une édition « texte seul » n'a rien à indexer
                    session.execute(text("INSERT INTO search_document (edition,kind,ident,lang,name,body) VALUES (:edition,:kind,:ident,:lang,:name,:body)"), documents)
                counts["documents"] += len(documents)
            session.commit()
        engine.dispose()
        os.replace(staging, db_path)
    finally:
        engine.dispose()
        Path(staging).unlink(missing_ok=True)
    return counts
