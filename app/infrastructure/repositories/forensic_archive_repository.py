from contextlib import closing
import json
from pathlib import Path
import sqlite3

from app.config.settings import settings
from app.infrastructure.repositories.forensic_review_repository import snapshot_digest


class ForensicArchiveError(ValueError):
    pass


class ForensicArchiveRepository:
    """Stores versioned JSON evidence without deserializing application objects."""

    def __init__(self, path: Path | None = None):
        self.path = path or settings.DATABASE_DIR / "forensic_archive.sqlite3"

    def save(self, kind, identifier, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "kind": kind, "id": str(identifier), "data": data}
        digest = snapshot_digest(payload)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS forensic_archive (
                    kind TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL,
                    digest TEXT NOT NULL, PRIMARY KEY (kind, id)
                )
            """)
            db.execute(
                "INSERT OR IGNORE INTO forensic_archive (kind, id, payload, digest) VALUES (?, ?, ?, ?)",
                (kind, str(identifier), json.dumps(payload, ensure_ascii=False), digest),
            )
            stored = db.execute(
                "SELECT payload, digest FROM forensic_archive WHERE kind = ? AND id = ?",
                (kind, str(identifier)),
            ).fetchone()
            self._verified_payload(stored, kind, identifier)
            if stored[1] != digest:
                raise ForensicArchiveError("O identificador já possui um snapshot diferente.")

    def load(self, kind, identifier):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path)) as db:
            schema = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'forensic_archive'"
            ).fetchone()
            if schema is None:
                return None
            row = db.execute(
                "SELECT payload, digest FROM forensic_archive WHERE kind = ? AND id = ?",
                (kind, str(identifier)),
            ).fetchone()
        if row is None:
            return None
        return self._verified_payload(row, kind, identifier)["data"]

    @staticmethod
    def _verified_payload(row, kind, identifier):
        try:
            payload = json.loads(row[0])
        except ValueError as error:
            raise ForensicArchiveError("Snapshot forense ilegível.") from error
        if (
            not isinstance(payload, dict) or snapshot_digest(payload) != row[1]
            or payload.get("version") != 1 or payload.get("kind") != kind
            or payload.get("id") != str(identifier) or "data" not in payload
        ):
            raise ForensicArchiveError("Snapshot forense inválido ou incompatível.")
        return payload
