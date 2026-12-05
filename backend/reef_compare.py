"""Consent-based reef manifest export and one-to-one comparison.

A manifest contains fingerprints and optionally titles/keywords. It never
contains original files or extracted paragraphs. The other person must choose
to export and send their own manifest; no remote library is queried.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone

from . import access, comparison

VERSION = "coral-reef-manifest-v1"
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def owner_email() -> str:
    value = os.getenv("CORAL_COMPARE_OWNER_EMAIL", "").strip().casefold()
    if os.getenv("CORAL_COMPARE_ENABLED", "0") != "1" or not access.required() or not EMAIL.fullmatch(value):
        raise PermissionError("산호초 비교에는 소유자 전용 Cloudflare Access가 필요합니다.")
    return value


def init_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS reef_compare_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
            category TEXT NOT NULL, secondary_category TEXT NOT NULL,
            peer_digest TEXT NOT NULL, result_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_reef_compare_owner ON reef_compare_results(owner,id DESC);
    """)


def manifest(store, category: str, secondary: str, *, show_titles: bool = True,
             show_keywords: bool = True) -> dict:
    if not category or not secondary:
        raise ValueError("비교할 산호초의 큰 범주와 과목·프로젝트를 지정해 주세요.")
    with store.db() as con:
        rows = [dict(row) for row in con.execute("""SELECT d.id,d.title,d.original_name,d.sha256,d.raw_text,
            d.tertiary_category,i.words_json FROM documents d
            LEFT JOIN document_insights i ON i.document_id=d.id
            WHERE d.deleted_at IS NULL AND d.category=? AND COALESCE(NULLIF(d.secondary_category,''),d.category)=? ORDER BY d.id""",
            (category, secondary))]
        if not rows:
            raise ValueError("선택한 산호초에 문서가 없습니다.")
        if len(rows) > 200:
            raise ValueError("비교 목록은 산호초당 최대 200개 문서를 지원합니다.")
        docs = []
        for row in rows:
            units = [dict(unit) for unit in con.execute(
                "SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position LIMIT 80", (row["id"],))]
            if not units and row["raw_text"]:
                units = [{"text": row["raw_text"][:10000], "locator": "본문"}]
            parts = comparison.passages(units, limit=40)
            words = json.loads(row["words_json"] or "{}").get("top", [])
            docs.append({"ref": str(row["id"]), "file_hash": row["sha256"],
                         "text_hash": comparison.fingerprint(row["raw_text"]) if row["raw_text"].strip() else "",
                         "passage_hashes": [comparison.fingerprint(item["text"]) for item in parts],
                         "title": row["title"][:180] if show_titles else "자료 " + str(row["id"]),
                         "type": row["tertiary_category"][:80] if show_titles else "",
                         "keywords": [item["word"][:40] for item in words[:10]] if show_keywords else []})
    return {"format": VERSION, "reef": {"category": category, "secondary": secondary},
            "disclosure": {"titles": show_titles, "keywords": show_keywords, "originals": False},
            "documents": docs, "created_at": _now()}


def _validate_peer(value: dict) -> list[dict]:
    if not isinstance(value, dict) or value.get("format") != VERSION or not isinstance(value.get("documents"), list):
        raise ValueError("CORAL 산호초 비교 목록 형식이 아닙니다.")
    docs = value["documents"]
    if not isinstance(value.get("reef"), dict):
        raise ValueError("비교 산호초 정보를 확인해 주세요.")
    if not docs or len(docs) > 200 or len(json.dumps(value, ensure_ascii=False)) > 900000:
        raise ValueError("비교 목록은 1~200개 문서, 900KB 이하이어야 합니다.")
    result = []
    for doc in docs:
        if not isinstance(doc, dict):
            raise ValueError("비교 목록의 문서 형식을 확인해 주세요.")
        hashes = doc.get("passage_hashes") or []
        if not isinstance(hashes, list) or len(hashes) > 100 or any(not re.fullmatch(r"[0-9a-f]{64}", str(item)) for item in hashes):
            raise ValueError("비교 목록의 본문 지문을 확인해 주세요.")
        title = str(doc.get("title") or "자료")[:180]
        keywords = doc.get("keywords") or []
        if not isinstance(keywords, list) or len(keywords) > 10:
            raise ValueError("비교 목록의 키워드를 확인해 주세요.")
        for field in ("file_hash", "text_hash"):
            if doc.get(field) and not re.fullmatch(r"[0-9a-f]{64}", str(doc[field])):
                raise ValueError("비교 목록의 해시를 확인해 주세요.")
        result.append({"ref": str(doc.get("ref") or "")[:80], "title": title,
                       "file_hash": doc.get("file_hash") or "", "text_hash": doc.get("text_hash") or "",
                       "passage_hashes": hashes, "keywords": [str(item)[:40] for item in keywords]})
    return result


def _score(left: dict, right: dict) -> tuple[float, str, bool]:
    if left["file_hash"] and left["file_hash"] == right["file_hash"]:
        return 1.0, "원본 파일 SHA-256 일치", True
    if left["text_hash"] and left["text_hash"] == right["text_hash"]:
        return 1.0, "정규화한 본문 SHA-256 일치", True
    a, b = set(left["passage_hashes"]), set(right["passage_hashes"])
    passage = len(a & b) / len(a | b) if a | b else 0.0
    x, y = set(left["keywords"]), set(right["keywords"])
    keyword = len(x & y) / len(x | y) if x | y else 0.0
    return max(passage, keyword * .7), "공통 본문 단위 · 전체 내용 확인 필요" if passage >= keyword * .7 else "공통 키워드 · 내용 확인 필요", False


def compare(store, owner: str, category: str, secondary: str, peer: dict) -> dict:
    local = manifest(store, category, secondary)
    remote_docs = _validate_peer(peer)
    candidates = sorted(((score, i, j, reason, exact) for i, left in enumerate(local["documents"])
                         for j, right in enumerate(remote_docs)
                         for score, reason, exact in [_score(left, right)] if score >= .32), reverse=True)
    used_local, used_remote, common, similar = set(), set(), [], []
    for score, i, j, reason, exact in candidates:
        if i in used_local or j in used_remote:
            continue
        used_local.add(i); used_remote.add(j)
        pair = {"mine": local["documents"][i]["ref"], "mine_title": local["documents"][i]["title"],
                "peer_title": remote_docs[j]["title"], "score": round(score, 3), "reason": reason}
        (common if exact else similar).append(pair)
    mine_only = [{"id": item["ref"], "title": item["title"]} for i, item in enumerate(local["documents"]) if i not in used_local]
    peer_only = [{"title": item["title"], "ref": item["ref"]} for i, item in enumerate(remote_docs) if i not in used_remote]
    result = {"mine": {"category": category, "secondary": secondary, "count": len(local["documents"])},
              "peer": {"category": str((peer.get("reef") or {}).get("category") or "")[:80],
                       "secondary": str((peer.get("reef") or {}).get("secondary") or "")[:120],
                       "count": len(remote_docs)},
              "common": common, "similar": similar, "mine_only": mine_only, "peer_only": peer_only,
              "peer_unverified": True,
              "note": "상대 목록은 전달받은 자료입니다. 해시 일치는 확인 가능하지만, 키워드 유사성은 원문을 확인해야 합니다. 원본 다운로드 권한은 부여되지 않습니다."}
    digest = hashlib.sha256(json.dumps(peer, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    with store.lock, store.db() as con:
        cursor = con.execute("""INSERT INTO reef_compare_results(owner,category,secondary_category,peer_digest,result_json,created_at)
            VALUES (?,?,?,?,?,?)""", (owner, category, secondary, digest, json.dumps(result, ensure_ascii=False), _now()))
        result["id"] = cursor.lastrowid
    return result


def history(store, owner: str) -> list[dict]:
    with store.db() as con:
        rows = con.execute("SELECT id,result_json,created_at FROM reef_compare_results WHERE owner=? ORDER BY id DESC LIMIT 30", (owner,)).fetchall()
    return [{"id": row["id"], "created_at": row["created_at"], "result": json.loads(row["result_json"])} for row in rows]
