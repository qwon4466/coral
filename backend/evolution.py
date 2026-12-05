"""Project reef chronology and evidence-backed changes between documents."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone

from . import comparison

STAGES = ("기획", "계획", "요구사항", "설계", "개발", "테스트", "결과", "발표")
STAGE_TERMS = {
    "기획": ("기획서", "기획안", "제안서"), "계획": ("계획서", "일정표"),
    "요구사항": ("요구사항", "기능명세", "명세서"), "설계": ("설계서", "아키텍처", "시스템 구조"),
    "개발": ("개발 기록", "구현 기록", "개발 일지"), "테스트": ("테스트", "QA", "시험 결과"),
    "결과": ("결과보고서", "완료 보고", "최종 보고"), "발표": ("발표자료", "발표 슬라이드"),
}
DATE = re.compile(r"(?<!\d)(20\d{2})[.\-/년 ]\s*(0?[1-9]|1[0-2])[.\-/월 ]\s*([0-2]?\d|3[01])(?:일)?(?!\d)")
VERSION = re.compile(r"(?:버전|version|ver\.?|v)\s*[:.]?\s*(\d+(?:\.\d+){0,2})", re.I)
REMOVAL = re.compile(r"(?:기능|요구사항|항목).{0,35}(?:삭제|제거|폐지)|(?:삭제|제거|폐지).{0,35}(?:기능|요구사항|항목)")


def enabled() -> bool:
    return os.getenv("CORAL_EVOLUTION_ENABLED", "1") == "1"


def init_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS project_evolution_order (
            document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
            position INTEGER NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS project_evolution_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL, secondary_category TEXT NOT NULL,
            source_signature TEXT NOT NULL, result_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(category, secondary_category, source_signature)
        );
    """)


def _date(text: str) -> str | None:
    for match in DATE.finditer(text[:8000]):
        try:
            return datetime(int(match[1]), int(match[2]), int(match[3])).date().isoformat()
        except ValueError:
            continue
    return None


def _stage(text: str) -> tuple[str, bool]:
    for stage in STAGES:
        if any(term.casefold() in text.casefold() for term in STAGE_TERMS[stage]):
            return stage, True
    return "단계 검토 필요", False


def _units(con, doc_id: int, fallback: str) -> list[dict]:
    rows = [dict(row) for row in con.execute(
        "SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position LIMIT 60", (doc_id,))]
    return rows or ([{"text": fallback[:15000], "locator": "추출 본문"}] if fallback.strip() else [])


def timeline(store, category: str, secondary: str) -> dict:
    if not enabled():
        raise ValueError("Coral Evolution 기능이 비활성화되어 있습니다.")
    if category != "작업" or not secondary or secondary == "검토 필요":
        raise ValueError("작업 범주의 확인된 프로젝트 산호초만 Evolution에서 볼 수 있습니다.")
    with store.db() as con:
        rows = [dict(row) for row in con.execute("""SELECT d.id,d.title,d.original_name,d.tertiary_category,d.raw_text,
            d.created_at,d.version,d.sha256,o.position AS manual_position
            FROM documents d LEFT JOIN project_evolution_order o ON o.document_id=d.id
            WHERE d.deleted_at IS NULL AND d.category=? AND d.secondary_category=? ORDER BY d.id""",
            (category, secondary))]
        if not rows:
            raise ValueError("프로젝트에 표시할 문서가 없습니다.")
        signature = hashlib.sha256(json.dumps([(row["id"], comparison.fingerprint(row["raw_text"]), row["version"], row["manual_position"])
                                             for row in rows]).encode()).hexdigest()
        cached = con.execute("""SELECT result_json FROM project_evolution_records
            WHERE category=? AND secondary_category=? AND source_signature=?""", (category, secondary, signature)).fetchone()
        if cached:
            return json.loads(cached["result_json"])
        for row in rows:
            row["internal_date"] = _date(row["raw_text"])
            stage, evidence = _stage(row["tertiary_category"] or "")
            row["stage"], row["stage_evidenced"] = (stage, evidence) if evidence else _stage(row["raw_text"][:3000])
            version = VERSION.search(row["raw_text"][:3000])
            row["document_version"] = version[1] if version else None
            row["units"] = _units(con, row["id"], row["raw_text"])
    rows.sort(key=lambda row: (0, row["manual_position"]) if row["manual_position"] is not None else
              (1, row["internal_date"] or "9999-12-31", STAGES.index(row["stage"]) if row["stage"] in STAGES else 99, row["created_at"], row["id"]))
    cards = []
    for index, row in enumerate(rows):
        previous = rows[index - 1] if index else None
        comparison_result = comparison.compare_passages(comparison.passages(row["units"], limit=80),
            [{"id": previous["id"], "units": previous["units"]}] if previous else [])
        removals = [{"text": item["text"][:400], "locator": item["locator"]}
                    for item in comparison_result["items"] if REMOVAL.search(item["text"])][:10]
        cards.append({"id": row["id"], "title": row["title"], "original_name": row["original_name"],
                      "internal_date": row["internal_date"], "upload_date": row["created_at"],
                      "version": row["document_version"], "stage": row["stage"],
                      "order_review_needed": row["manual_position"] is None and not row["internal_date"],
                      "manual_order": row["manual_position"] is not None,
                      "compared_with": previous["id"] if previous else None,
                      "changes": {key: [item for item in comparison_result["items"] if item["kind"] == key][:8]
                                  for key in ("new", "supplement", "potential_conflict", "unknown")},
                      "explicit_removals": removals})
    result = {"category": category, "secondary_category": secondary, "algorithm": comparison.VERSION,
              "documents": cards, "total": len(cards),
              "note": "작성일이 없으면 단계와 업로드일을 참고하며 순서 검토가 필요합니다. 후속 문서에 없는 기능을 제거로 확정하지 않습니다."}
    with store.lock, store.db() as con:
        con.execute("""INSERT OR IGNORE INTO project_evolution_records
            (category,secondary_category,source_signature,result_json,created_at) VALUES (?,?,?,?,?)""",
            (category, secondary, signature, json.dumps(result, ensure_ascii=False), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    return result


def reorder(store, category: str, secondary: str, ids: list[int]) -> dict:
    if not enabled():
        raise ValueError("Coral Evolution 기능이 비활성화되어 있습니다.")
    if category != "작업" or not secondary or not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
        raise ValueError("프로젝트 문서 순서를 확인해 주세요.")
    with store.lock, store.db() as con:
        actual = [row[0] for row in con.execute("""SELECT id FROM documents WHERE deleted_at IS NULL
            AND category=? AND secondary_category=?""", (category, secondary))]
        if set(ids) != set(actual):
            raise ValueError("현재 프로젝트의 모든 문서를 한 번씩 지정해야 합니다.")
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        con.executemany("""INSERT INTO project_evolution_order(document_id,position,updated_at) VALUES (?,?,?)
            ON CONFLICT(document_id) DO UPDATE SET position=excluded.position,updated_at=excluded.updated_at""",
            [(doc_id, index, timestamp) for index, doc_id in enumerate(ids)])
    return timeline(store, category, secondary)


def compare_documents(store, category: str, secondary: str, first_id: int, second_id: int) -> dict:
    if not enabled():
        raise ValueError("Coral Evolution 기능이 비활성화되어 있습니다.")
    if category != "작업" or not secondary or first_id == second_id:
        raise ValueError("비교할 서로 다른 프로젝트 문서 2개를 선택해 주세요.")
    with store.db() as con:
        rows = {row["id"]: dict(row) for row in con.execute("""SELECT id,title,raw_text FROM documents
            WHERE id IN (?,?) AND deleted_at IS NULL AND category=? AND secondary_category=?""",
            (first_id, second_id, category, secondary))}
        if set(rows) != {first_id, second_id}:
            raise ValueError("같은 프로젝트 산호초의 문서만 비교할 수 있습니다.")
        first = _units(con, first_id, rows[first_id]["raw_text"])
        second = _units(con, second_id, rows[second_id]["raw_text"])
    result = comparison.compare_passages(comparison.passages(second, limit=100), [{"id": first_id, "units": first}])
    return {"first": {"id": first_id, "title": rows[first_id]["title"]},
            "second": {"id": second_id, "title": rows[second_id]["title"]}, "comparison": result}
