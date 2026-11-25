"""File de traduction persistante (lot 7) : demandes, propositions, décisions du gardien et historique (RM-27 à RM-30).

C'est la seule donnée écrite par rpg-rules. Elle ne contient aucun état de partie (RM-2) : seulement des recettes de
règles et leur historique. Chaque validation ou retrait incrémente la révision de l'édition ; la surcouche d'une
révision est rejouée depuis le journal, ce qui permet d'épingler `<version>+tr.<révision>` (RM-4).
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS translation (
    id INTEGER PRIMARY KEY,
    edition TEXT NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'validated', 'rejected', 'superseded', 'revoked')),
    proposed_recipe TEXT NOT NULL,
    recipe TEXT NOT NULL,
    rationale TEXT NOT NULL,
    author TEXT NOT NULL,
    agent TEXT,
    model TEXT,
    base_version TEXT NOT NULL,
    proposed_at TEXT NOT NULL,
    reviewer TEXT,
    reviewed_at TEXT,
    review_note TEXT,
    corrected INTEGER NOT NULL DEFAULT 0,
    revision INTEGER
);
CREATE INDEX IF NOT EXISTS translation_target ON translation (edition, target);
CREATE INDEX IF NOT EXISTS translation_status ON translation (edition, status);
CREATE TABLE IF NOT EXISTS translation_event (
    id INTEGER PRIMARY KEY,
    edition TEXT NOT NULL,
    target TEXT NOT NULL,
    translation_id INTEGER REFERENCES translation (id),
    action TEXT NOT NULL CHECK (action IN ('requested', 'proposed', 'validated', 'corrected', 'rejected', 'superseded', 'revoked')),
    actor TEXT NOT NULL,
    at TEXT NOT NULL,
    note TEXT,
    revision INTEGER
);
CREATE INDEX IF NOT EXISTS event_target ON translation_event (edition, target);
CREATE TABLE IF NOT EXISTS translation_request (
    edition TEXT NOT NULL,
    target TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    requested_at TEXT NOT NULL,
    origin TEXT,
    PRIMARY KEY (edition, target)
);
"""
PENDING_LIMIT = 5000


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class TranslationStore:
    def __init__(self, path: Path, clock=utc_now):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Invalid translation database")
        finally:
            os.close(fd)
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self, write=True):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                db.commit()
        except Exception:
            if write:
                db.rollback()
            raise
        finally:
            db.close()

    # --- lecture ---
    @staticmethod
    def row(row):
        if row is None:
            return None
        item = dict(row)
        item["proposed_recipe"] = json.loads(item["proposed_recipe"])
        item["recipe"] = json.loads(item["recipe"])
        item["corrected"] = bool(item["corrected"])
        return item

    def revision(self, edition):
        with self.db(write=False) as db:
            return db.execute("SELECT COALESCE(MAX(revision), 0) FROM translation_event WHERE edition = ?", (edition,)).fetchone()[0]

    def layer(self, edition, revision):
        """{cible: traduction validée} à la révision donnée, rejouée depuis le journal (validations et retraits)."""
        with self.db(write=False) as db:
            events = db.execute("SELECT e.action, e.revision AS event_revision, t.id, t.target, t.recipe, t.author, t.reviewer, t.reviewed_at "
                                "FROM translation_event e JOIN translation t ON t.id = e.translation_id "
                                "WHERE e.edition = ? AND e.revision IS NOT NULL AND e.revision <= ? ORDER BY e.revision",
                                (edition, revision)).fetchall()
        layer = {}
        for event in events:
            if event["action"] == "validated":
                layer[event["target"]] = {"id": event["id"], "recipe": json.loads(event["recipe"]), "author": event["author"],
                                          "validator": event["reviewer"], "date": (event["reviewed_at"] or "")[:10],
                                          "revision": event["event_revision"]}
            elif event["action"] == "revoked" and layer.get(event["target"], {}).get("id") == event["id"]:
                del layer[event["target"]]
        return layer

    def get(self, translation_id):
        with self.db(write=False) as db:
            return self.row(db.execute("SELECT * FROM translation WHERE id = ?", (translation_id,)).fetchone())

    def list(self, edition, *, status=None, target=None, limit=50, offset=0):
        clauses, params = ["edition = ?"], [edition]
        if status:
            clauses.append("status = ?")
            params.append(status)
        if target:
            clauses.append("target = ?")
            params.append(target)
        where = " AND ".join(clauses)
        with self.db(write=False) as db:
            total = db.execute(f"SELECT COUNT(*) FROM translation WHERE {where}", params).fetchone()[0]
            rows = db.execute(f"SELECT * FROM translation WHERE {where} ORDER BY id LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
        return [self.row(r) for r in rows], total

    def requests(self, edition, *, limit=50, offset=0):
        with self.db(write=False) as db:
            total = db.execute("SELECT COUNT(*) FROM translation_request WHERE edition = ?", (edition,)).fetchone()[0]
            rows = db.execute("SELECT * FROM translation_request WHERE edition = ? ORDER BY requested_at, target LIMIT ? OFFSET ?",
                              (edition, limit, offset)).fetchall()
        return [dict(r) for r in rows], total

    def history(self, edition, target):
        with self.db(write=False) as db:
            rows = db.execute("SELECT translation_id, action, actor, at, note, revision FROM translation_event "
                              "WHERE edition = ? AND target = ? ORDER BY id", (edition, target)).fetchall()
        return [dict(r) for r in rows]

    def pending_targets(self, edition):
        with self.db(write=False) as db:
            rows = db.execute("SELECT target, COUNT(*) FROM translation WHERE edition = ? AND status = 'proposed' GROUP BY target",
                              (edition,)).fetchall()
        return {r[0]: r[1] for r in rows}

    # --- écriture ---
    def event(self, db, edition, target, translation_id, action, actor, note=None, revision=None):
        db.execute("INSERT INTO translation_event (edition, target, translation_id, action, actor, at, note, revision) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (edition, target, translation_id, action, actor, self.clock(), note, revision))

    def request(self, edition, targets, actor, origin=None):
        """Met des règles dans la file de traduction (RM-30). Une demande déjà ouverte n'est pas dupliquée."""
        added = []
        with self.db() as db:
            if db.execute("SELECT COUNT(*) FROM translation_request").fetchone()[0] + len(targets) > PENDING_LIMIT:
                raise ValueError("Translation queue is full")
            for target in targets:
                cursor = db.execute("INSERT OR IGNORE INTO translation_request VALUES (?, ?, ?, ?, ?)",
                                    (edition, target, actor, self.clock(), origin))
                if cursor.rowcount:
                    self.event(db, edition, target, None, "requested", actor, origin)
                    added.append(target)
        return added

    def propose(self, edition, target, recipe, *, rationale, author, agent, model, base_version):
        with self.db() as db:
            if db.execute("SELECT COUNT(*) FROM translation WHERE status = 'proposed'").fetchone()[0] >= PENDING_LIMIT:
                raise ValueError("Translation queue is full")
            cursor = db.execute(
                "INSERT INTO translation (edition, target, status, proposed_recipe, recipe, rationale, author, agent, model, "
                "base_version, proposed_at) VALUES (?, ?, 'proposed', ?, ?, ?, ?, ?, ?, ?, ?)",
                (edition, target, dumps(recipe), dumps(recipe), rationale, author, agent, model, base_version, self.clock()))
            translation_id = cursor.lastrowid
            self.event(db, edition, target, translation_id, "proposed", author, agent)
            db.execute("DELETE FROM translation_request WHERE edition = ? AND target = ?", (edition, target))
        return self.get(translation_id)

    def decide(self, translation_id, decision, reviewer, *, note=None, recipe=None, expected_status="proposed"):
        """Décision du gardien : `validate` (éventuellement avec une recette corrigée), `reject` ou `revoke`."""
        with self.db() as db:
            row = self.row(db.execute("SELECT * FROM translation WHERE id = ?", (translation_id,)).fetchone())
            if row is None:
                return None
            if row["status"] != expected_status:
                raise ValueError("Translation is not in the expected status")
            edition, target, now = row["edition"], row["target"], self.clock()
            revision = None
            if decision in ("validate", "revoke"):
                revision = db.execute("SELECT COALESCE(MAX(revision), 0) FROM translation_event WHERE edition = ?", (edition,)).fetchone()[0] + 1
            if decision == "validate":
                corrected = recipe is not None and recipe != row["recipe"]
                previous = db.execute("SELECT id FROM translation WHERE edition = ? AND target = ? AND status = 'validated'",
                                      (edition, target)).fetchall()
                for (old,) in previous:
                    db.execute("UPDATE translation SET status = 'superseded' WHERE id = ?", (old,))
                    self.event(db, edition, target, old, "superseded", reviewer, f"remplacée par #{translation_id}")
                db.execute("UPDATE translation SET status = 'validated', recipe = ?, reviewer = ?, reviewed_at = ?, review_note = ?, "
                           "corrected = ?, revision = ? WHERE id = ?",
                           (dumps(recipe if recipe is not None else row["recipe"]), reviewer, now, note, int(corrected), revision, translation_id))
                if corrected:
                    self.event(db, edition, target, translation_id, "corrected", reviewer, note)
                self.event(db, edition, target, translation_id, "validated", reviewer, note, revision)
            elif decision == "reject":
                db.execute("UPDATE translation SET status = 'rejected', reviewer = ?, reviewed_at = ?, review_note = ? WHERE id = ?",
                           (reviewer, now, note, translation_id))
                self.event(db, edition, target, translation_id, "rejected", reviewer, note)
            elif decision == "revoke":
                db.execute("UPDATE translation SET status = 'revoked', review_note = ? WHERE id = ?", (note, translation_id))
                self.event(db, edition, target, translation_id, "revoked", reviewer, note, revision)
            else:
                raise ValueError("Unknown decision")
        return self.get(translation_id)
