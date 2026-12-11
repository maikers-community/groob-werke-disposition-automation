"""Local durable workflows with optimistic concurrency and append-only revision history.

SQLite is suitable for a single-server supervised pilot. This is not a SAP connector.
"""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from agent import AgentRun


class ConflictError(ValueError):
    pass


class WorkflowStore:
    def __init__(self, path: str):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                    status TEXT NOT NULL, updated_at TEXT NOT NULL, snapshot TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS revisions (
                    run_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL, snapshot TEXT NOT NULL,
                    PRIMARY KEY (run_id, revision), FOREIGN KEY (run_id) REFERENCES runs(run_id)
                );
                CREATE TRIGGER IF NOT EXISTS revisions_no_update BEFORE UPDATE ON revisions
                    BEGIN SELECT RAISE(ABORT, 'Revision history is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS revisions_no_delete BEFORE DELETE ON revisions
                    BEGIN SELECT RAISE(ABORT, 'Revision history is append-only'); END;
            """)
        self.path.chmod(0o600)

    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def save(self, run: AgentRun) -> int:
        snapshot = json.dumps(run.snapshot(), sort_keys=True, allow_nan=False)
        now = datetime.now(timezone.utc).isoformat()
        status = run.proposal["status"] if run.proposal else run.outcome
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT * FROM runs WHERE run_id = ?", (run.run_id,)).fetchone()
            if current:
                if current["snapshot"] == snapshot:
                    run.revision = current["revision"]
                    return run.revision  # retries of the same save do not create extra revisions
                if current["revision"] != run.revision:
                    raise ConflictError("This proposal changed in another session. Reload it before deciding.")
                if current["status"] == "RELEASED":
                    raise ConflictError("A released snapshot cannot be overwritten. Create a new run.")
            elif run.revision:
                raise ConflictError("The saved proposal is missing. Do not recreate it with a stale revision.")
            revision = run.revision + 1
            db.execute("""INSERT INTO runs VALUES (?, ?, ?, ?, ?)
                          ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,
                          status=excluded.status, updated_at=excluded.updated_at, snapshot=excluded.snapshot""",
                       (run.run_id, revision, status, now, snapshot))
            db.execute("INSERT INTO revisions VALUES (?, ?, ?, ?)", (run.run_id, revision, now, snapshot))
        run.revision = revision
        return revision

    def load(self, run_id: str) -> AgentRun:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise ValueError("No saved run has that proposal ID.")
        run = AgentRun.restore(json.loads(row["snapshot"]))
        run.revision = row["revision"]
        return run

    def list_runs(self) -> List[Dict[str, Any]]:
        """Every saved run, newest first, with the part it is about."""
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT run_id, revision, status, updated_at, json_extract(snapshot, '$.part') AS part
                                 FROM runs ORDER BY updated_at DESC""").fetchall()
        return [{**dict(row), "part": json.loads(row["part"])} for row in rows]

    def history(self, run_id: str) -> List[Dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT revision, recorded_at, snapshot FROM revisions WHERE run_id = ? ORDER BY revision",
                              (run_id,)).fetchall()
        return [{"revision": row["revision"], "recorded_at": row["recorded_at"],
                 "snapshot": json.loads(row["snapshot"])} for row in rows]

    def backup(self, destination: str) -> None:
        target = Path(destination).expanduser().resolve()
        if target == self.path or target.exists():
            raise ValueError("Choose a new backup filename outside the active database.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as source, closing(sqlite3.connect(str(target))) as backup:
            source.backup(backup)
        target.chmod(0o600)
