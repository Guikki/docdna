from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


def snapshot_digest(target):
    content = json.dumps(target, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(content.encode("utf-8")).hexdigest()


def review_record_integrity(record):
    digest = record.get("record_sha256")
    if digest is None:
        return None
    return snapshot_digest({key: value for key, value in record.items() if key != "record_sha256"}) == digest


class ForensicReviewRepository:
    """Append-only through the application, with a snapshot of the reviewed record."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS reviews (
                    sequence INTEGER PRIMARY KEY, analysis_id TEXT NOT NULL, payload TEXT NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS reviews_analysis ON reviews (analysis_id, sequence)")
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
                BEGIN SELECT RAISE(ABORT, 'review records are append-only'); END
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS reviews_no_delete BEFORE DELETE ON reviews
                BEGIN SELECT RAISE(ABORT, 'review records are append-only'); END
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS reviews_no_replace BEFORE INSERT ON reviews
                WHEN EXISTS (SELECT 1 FROM reviews WHERE sequence = NEW.sequence)
                BEGIN SELECT RAISE(ABORT, 'review records are append-only'); END
            """)
            yield db

    def append(self, analysis_id, decision, target):
        record = {
            **decision, "id": str(uuid4()), "analysis_id": str(analysis_id),
            "recorded_at": datetime.now(timezone.utc).isoformat(), "target_snapshot": target,
            "target_sha256": snapshot_digest(target),
        }
        record["record_sha256"] = snapshot_digest(record)
        with self._connect() as db:
            db.execute("INSERT INTO reviews (analysis_id, payload) VALUES (?, ?)",
                       (str(analysis_id), json.dumps(record, ensure_ascii=False)))
        return record

    def list(self, analysis_id):
        if not self.path.is_file():
            return []
        with self._connect() as db:
            rows = db.execute(
                "SELECT payload FROM reviews WHERE analysis_id = ? ORDER BY sequence",
                (str(analysis_id),),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
