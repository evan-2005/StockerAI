"""Local SQLite storage for dated, versioned stock review Records."""

import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from urllib.parse import quote


def scoped_id(*parts: str) -> str:
    return "/".join(quote(part, safe="") for part in parts)


class RecordStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS review_records (
                run TEXT, supplier TEXT, sku TEXT, kind TEXT, version INTEGER,
                written_on TEXT, valid_from TEXT, valid_until TEXT, body TEXT NOT NULL,
                PRIMARY KEY (run, supplier, sku, kind, version))""")

    def applicable(self, run_id: str, supplier_id: str, sku: str, day: date) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT body, valid_until FROM (
                    SELECT body, valid_until, ROW_NUMBER() OVER
                        (PARTITION BY kind ORDER BY
                         CASE WHEN kind IN ('supplier_cap', 'supplier_cap_exception', 'supplier_moq')
                              THEN valid_from END DESC, version DESC) AS rank
                    FROM review_records WHERE run=? AND supplier=? AND sku=?
                    AND written_on<=? AND valid_from<=?
                ) WHERE rank=1 AND (valid_until IS NULL OR valid_until>=?)
                ORDER BY body
            """, (run_id, supplier_id, sku, *(day.isoformat(),) * 3))
            return [json.loads(body) for body, _ in rows]

    def save(self, *, run_id: str, supplier_id: str, sku: str, day: date, record: dict) -> dict:
        """Append a verified version. Keep older versions available for as-of retrieval."""
        key = (run_id, supplier_id, sku, record["kind"])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("""
                SELECT version, body FROM review_records
                WHERE run=? AND supplier=? AND sku=? AND kind=? ORDER BY version DESC LIMIT 1
            """, key).fetchone()
            if latest:
                previous = json.loads(latest[1])
                if all(previous.get(k) == v for k, v in record.items()):
                    return previous
            version = latest[0] + 1 if latest else 1
            result = {**record, "run_id": run_id, "supplier_id": supplier_id, "sku": sku,
                      "version": version, "ref": scoped_id(*key) + f"@{version}",
                      "written_on": day.isoformat()}
            db.execute("INSERT INTO review_records VALUES (?,?,?,?,?,?,?,?,?)",
                       (*key, version, day.isoformat(), record["valid_from"], record["valid_until"],
                        json.dumps(result)))
            return result
