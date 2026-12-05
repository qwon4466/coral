"""Immutable, per-analysis Coral DNA snapshots derived from extracted passages."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from . import comparison


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def enabled() -> bool:
    return os.getenv("CORAL_DNA_ENABLED", "1") == "1"


def init_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS coral_dna_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            document_version INTEGER NOT NULL,
            insight_hash TEXT NOT NULL,
            algorithm TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(document_id, insight_hash, algorithm)
        );
        CREATE INDEX IF NOT EXISTS ix_dna_document ON coral_dna_results(document_id, id DESC);
    """)


def _units(con, doc_id: int, fallback: str, limit: int = 120) -> list[dict]:
    rows = [dict(row) for row in con.execute(
        "SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position LIMIT ?", (doc_id, limit))]
    return rows or ([{"text": fallback[:20000], "locator": "추출 본문"}] if fallback.strip() else [])


def process_next(store) -> bool:
    if not enabled():
        return False
    with store.lock, store.db() as con:
        row = con.execute("""SELECT d.id,d.version,d.category,d.secondary_category,d.raw_text,
            i.content_hash FROM documents d JOIN document_insights i ON i.document_id=d.id
            LEFT JOIN coral_dna_results dna ON dna.document_id=d.id AND dna.insight_hash=i.content_hash
                AND dna.algorithm=?
            WHERE d.deleted_at IS NULL AND i.status='ready' AND dna.id IS NULL
            ORDER BY d.id LIMIT 1""", (comparison.VERSION,)).fetchone()
        if not row:
            return False
        current = dict(row)
        related = con.execute("""SELECT d.id,d.raw_text FROM documents d
            LEFT JOIN document_relations r ON (r.left_id=MIN(d.id, ?) AND r.right_id=MAX(d.id, ?))
            WHERE d.id<? AND d.deleted_at IS NULL AND d.status IN ('ready','partial')
            AND ((d.category=? AND d.secondary_category=?) OR r.score>=0.42)
            ORDER BY CASE WHEN d.category=? AND d.secondary_category=? THEN 0 ELSE 1 END,
                COALESCE(r.score,0) DESC, d.id DESC LIMIT 8""",
            (current["id"], current["id"], current["id"], current["category"], current["secondary_category"],
             current["category"], current["secondary_category"])).fetchall()
        sources = [{"id": item["id"], "units": _units(con, item["id"], item["raw_text"], 40)}
                   for item in related if item["raw_text"].strip()]
        current_units = _units(con, current["id"], current["raw_text"])
    result = comparison.compare_passages(comparison.passages(current_units), sources)
    result["scope"] = "같은 산호초 및 연관성이 확인된 최대 8개 문서"
    result["compared_document_ids"] = [source["id"] for source in sources]
    with store.lock, store.db() as con:
        still_current = con.execute("SELECT content_hash FROM document_insights WHERE document_id=?", (current["id"],)).fetchone()
        if still_current and still_current["content_hash"] == current["content_hash"]:
            con.execute("""INSERT OR IGNORE INTO coral_dna_results
                (document_id,document_version,insight_hash,algorithm,result_json,created_at)
                VALUES (?,?,?,?,?,?)""", (current["id"], current["version"], current["content_hash"],
                                      comparison.VERSION, json.dumps(result, ensure_ascii=False), _now()))
    return True


def get_result(store, doc_id: int) -> dict | None:
    with store.db() as con:
        row = con.execute("""SELECT d.id,i.content_hash,d.status FROM documents d
            LEFT JOIN document_insights i ON i.document_id=d.id
            WHERE d.id=? AND d.deleted_at IS NULL""", (doc_id,)).fetchone()
        if not row:
            return None
        current = con.execute("""SELECT * FROM coral_dna_results
            WHERE document_id=? AND insight_hash=? AND algorithm=? ORDER BY id DESC LIMIT 1""",
            (doc_id, row["content_hash"], comparison.VERSION)).fetchone() if row["content_hash"] else None
        history = con.execute("""SELECT id,document_version,created_at FROM coral_dna_results
            WHERE document_id=? ORDER BY id DESC LIMIT 10""", (doc_id,)).fetchall()
    return {"status": "ready" if current else "queued" if row["status"] in ("ready", "partial", "processing", "queued") else "unavailable",
            "result": json.loads(current["result_json"]) if current else None,
            "created_at": current["created_at"] if current else None,
            "history": [dict(item) for item in history]}
