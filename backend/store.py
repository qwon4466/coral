"""SQLite persistence, ingestion jobs, retrieval and graph projection."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import ai, classification, dna, evolution, insights, mail
from .extract import Extracted, decode_text, extract_file, extract_html


MAX_FILE_BYTES = int(os.getenv("ARCHIVE_MAX_FILE_MB", "200")) * 1024 * 1024
MAX_URL_BYTES = 5 * 1024 * 1024


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe_name(name: str) -> str:
    return Path(name.replace("\\", "/")).name.strip()[:180] or "이름 없는 자료"


def short_text(value: str, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", value or "").strip()[:limit]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


def safe_public_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("http 또는 https 공개 URL만 저장할 수 있습니다.")
    if parsed.port and parsed.port not in {80, 443}:
        raise ValueError("표준 웹 포트만 허용합니다.")
    addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise ValueError("로컬 또는 내부망 URL은 가져올 수 없습니다.")
    return url.strip()


def fetch_public_url(url: str) -> tuple[bytes, str, str]:
    opener = urllib.request.build_opener(NoRedirect)
    current = url
    for _ in range(4):
        current = safe_public_url(current)
        request = urllib.request.Request(current, headers={"User-Agent": "Coral/0.1 (+personal archive)", "Accept": "text/html,text/plain,application/pdf"})
        try:
            with opener.open(request, timeout=15) as response:
                kind = response.headers.get_content_type()
                if kind not in {"text/html", "text/plain", "application/pdf"}:
                    raise ValueError(f"{kind} 형식은 링크로만 저장했습니다.")
                data = response.read(MAX_URL_BYTES + 1)
                if len(data) > MAX_URL_BYTES:
                    raise ValueError("URL 본문이 5MB를 넘습니다.")
                return data, kind, current
        except urllib.error.HTTPError as exc:
            if exc.code in {301, 302, 303, 307, 308} and exc.headers.get("Location"):
                current = urllib.parse.urljoin(current, exc.headers["Location"])
                continue
            raise
    raise ValueError("리디렉션이 너무 많습니다.")


class ArchiveStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.blobs = self.root / "blobs"
        self.root.mkdir(parents=True, exist_ok=True)
        self.blobs.mkdir(exist_ok=True)
        self.db_path = self.root / "archive.sqlite3"
        self.lock = threading.RLock()
        self._init_db()

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=30000")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _init_db(self):
        with self.db() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_type TEXT NOT NULL, original_name TEXT NOT NULL, original_path TEXT NOT NULL,
                    mime TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
                    source_url TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
                    raw_text TEXT NOT NULL DEFAULT '', tags_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'queued', warning TEXT NOT NULL DEFAULT '',
                    ai_source TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_documents_sha ON documents(sha256);
                CREATE INDEX IF NOT EXISTS ix_documents_created ON documents(created_at DESC);
                CREATE TABLE IF NOT EXISTS content_units (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL, text TEXT NOT NULL, locator TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS ix_units_document ON content_units(document_id, position);
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    state TEXT NOT NULL, step TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_jobs_state ON jobs(state, created_at);
                CREATE TABLE IF NOT EXISTS revisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    version INTEGER NOT NULL, snapshot_json TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS document_fts USING fts5(
                    document_id UNINDEXED, title, summary, tags, content, tokenize='unicode61'
                );
                CREATE TABLE IF NOT EXISTS document_insights (
                    document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
                    content_hash TEXT NOT NULL, status TEXT NOT NULL, details_json TEXT NOT NULL DEFAULT '{}',
                    words_json TEXT NOT NULL DEFAULT '{}', embedding_json TEXT NOT NULL DEFAULT '[]',
                    embedding_model TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS document_relations (
                    left_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    right_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    score REAL NOT NULL, common_json TEXT NOT NULL, reason TEXT NOT NULL,
                    method TEXT NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY(left_id,right_id)
                );
                CREATE INDEX IF NOT EXISTS ix_relations_right ON document_relations(right_id, score DESC);
                CREATE TABLE IF NOT EXISTS merge_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL, mode TEXT NOT NULL,
                    title TEXT NOT NULL, source_ids_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
                    result_text TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', saved_document_id INTEGER,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS category_catalog (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, primary_category TEXT NOT NULL,
                    name TEXT NOT NULL, normalized TEXT NOT NULL, aliases_json TEXT NOT NULL DEFAULT '[]',
                    user_confirmed INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
                    UNIQUE(primary_category, normalized)
                );
                CREATE TABLE IF NOT EXISTS category_display_names (
                    primary_category TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reef_display_names (
                    primary_category TEXT NOT NULL,
                    secondary_category TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    PRIMARY KEY(primary_category, secondary_category)
                );
                CREATE TABLE IF NOT EXISTS classification_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, scope_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued', progress INTEGER NOT NULL DEFAULT 0,
                    preview_json TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
            """)
            dna.init_schema(con)
            evolution.init_schema(con)
            mail.init_schema(con)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(documents)")}
            migrating_category = "category" not in columns
            if migrating_category:
                con.execute("ALTER TABLE documents ADD COLUMN category TEXT NOT NULL DEFAULT '기타'")
            if "topics_json" not in columns:
                con.execute("ALTER TABLE documents ADD COLUMN topics_json TEXT NOT NULL DEFAULT '[]'")
            if "source_ids_json" not in columns:
                con.execute("ALTER TABLE documents ADD COLUMN source_ids_json TEXT NOT NULL DEFAULT '[]'")
            if "category_locked" not in columns:
                con.execute("ALTER TABLE documents ADD COLUMN category_locked INTEGER NOT NULL DEFAULT 0")
            for column, definition in {
                "secondary_category": "TEXT NOT NULL DEFAULT ''",
                "tertiary_category": "TEXT NOT NULL DEFAULT ''",
                "classification_status": "TEXT NOT NULL DEFAULT 'legacy'",
                "classification_confidence": "REAL NOT NULL DEFAULT 0",
                "classification_reason": "TEXT NOT NULL DEFAULT ''",
                "classification_evidence_json": "TEXT NOT NULL DEFAULT '[]'",
            }.items():
                if column not in columns:
                    con.execute(f"ALTER TABLE documents ADD COLUMN {column} {definition}")
            merge_columns = {row["name"] for row in con.execute("PRAGMA table_info(merge_jobs)")}
            if "secondary_category" not in merge_columns:
                con.execute("ALTER TABLE merge_jobs ADD COLUMN secondary_category TEXT NOT NULL DEFAULT ''")
            if migrating_category:
                for row in con.execute("SELECT id,tags_json FROM documents WHERE tags_json!='[]'"):
                    tags = json.loads(row["tags_json"])
                    category = next((tag for tag in tags if tag in ai.CATEGORY_WORDS), "기타")
                    topics = [tag for tag in tags if tag != category][:4]
                    con.execute("UPDATE documents SET category=?,topics_json=? WHERE id=?",
                                (category, json.dumps(topics, ensure_ascii=False), row["id"]))
            con.execute("UPDATE jobs SET state='queued', step='재시작 후 다시 처리' WHERE state='processing'")
            con.execute("UPDATE merge_jobs SET status='queued', updated_at=? WHERE status='processing'", (now(),))
            con.execute("UPDATE document_insights SET status='queued', updated_at=? WHERE status='processing'", (now(),))
            con.execute("UPDATE classification_batches SET status='queued', updated_at=? WHERE status='processing'", (now(),))
            con.execute("UPDATE mail_send_history SET status='needs_review', error='서버 재시작 전 메일 서버 접수 여부를 확인해야 합니다.', updated_at=? WHERE status='processing'", (now(),))

    def _write_blob(self, data: bytes) -> tuple[str, Path]:
        digest = hashlib.sha256(data).hexdigest()
        path = self.blobs / digest
        if not path.exists():
            fd, temp_path = tempfile.mkstemp(dir=self.blobs)
            try:
                with os.fdopen(fd, "wb") as file:
                    file.write(data)
                os.replace(temp_path, path)
            finally:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
        return digest, path

    def _create(self, name: str, data: bytes, source_type: str, source_url: str = "", category: str = "기타", source_ids: list[int] | None = None, secondary: str = "") -> dict:
        if not data:
            raise ValueError("비어 있는 자료는 저장할 수 없습니다.")
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("파일당 최대 크기는 200MB입니다.")
        name = safe_name(name)
        digest, path = self._write_blob(data)
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        timestamp = now()
        with self.lock, self.db() as con:
            existing = con.execute("SELECT id FROM documents WHERE sha256=? AND deleted_at IS NULL LIMIT 1", (digest,)).fetchone()
            if existing and source_type == "file":
                return {"id": existing["id"], "duplicate": True}
            cursor = con.execute("""INSERT INTO documents
                (source_type,original_name,original_path,mime,sha256,size,source_url,title,category,secondary_category,source_ids_json,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (source_type, name, str(path), mime, digest, len(data), source_url,
                                                      Path(name).stem or name, category, secondary, json.dumps(source_ids or []), timestamp, timestamp))
            doc_id = cursor.lastrowid
            con.execute("INSERT INTO jobs(document_id,state,step,created_at,updated_at) VALUES (?,?,?,?,?)", (doc_id, "queued", "대기 중", timestamp, timestamp))
        return {"id": doc_id, "duplicate": False}

    def add_file(self, name: str, data: bytes) -> dict:
        return self._create(name, data, "file")

    def replace_file(self, doc_id: int, name: str, data: bytes) -> dict | None:
        if not data or len(data) > MAX_FILE_BYTES:
            raise ValueError("교체 파일이 비었거나 허용 크기를 넘었습니다.")
        name = safe_name(name)
        digest, path = self._write_blob(data)
        with self.lock, self.db() as con:
            row = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
            if not row:
                return None
            active = con.execute("SELECT 1 FROM jobs WHERE document_id=? AND state='processing'", (doc_id,)).fetchone()
            if active:
                raise ValueError("기존 분석이 끝난 뒤 원본을 교체해 주세요.")
            before = {"title": row["title"], "summary": row["summary"],
                      "tags": json.loads(row["tags_json"]), "category": row["category"],
                      "topics": json.loads(row["topics_json"]), "original_name": row["original_name"],
                      "sha256": row["sha256"]}
            con.execute("INSERT INTO revisions(document_id,version,snapshot_json,reason,created_at) VALUES (?,?,?,?,?)",
                        (doc_id, row["version"], json.dumps(before, ensure_ascii=False), "원본 교체", now()))
            con.execute("UPDATE jobs SET state='failed',step='원본 교체로 취소',error='원본이 교체되었습니다.' WHERE document_id=? AND state='queued'", (doc_id,))
            con.execute("""UPDATE documents SET source_type='file',source_url='',source_ids_json='[]',original_name=?,original_path=?,mime=?,sha256=?,size=?,
                title=?,summary='',raw_text='',tags_json='[]',status='queued',warning='',version=version+1,updated_at=? WHERE id=?""",
                (name, str(path), mimetypes.guess_type(name)[0] or "application/octet-stream", digest, len(data),
                 Path(name).stem or name, now(), doc_id))
            con.execute("DELETE FROM document_insights WHERE document_id=?", (doc_id,))
            con.execute("DELETE FROM document_relations WHERE left_id=? OR right_id=?", (doc_id, doc_id))
            con.execute("DELETE FROM content_units WHERE document_id=?", (doc_id,))
            con.execute("DELETE FROM document_fts WHERE document_id=?", (doc_id,))
            con.execute("INSERT INTO jobs(document_id,state,step,created_at,updated_at) VALUES (?,?,?,?,?)",
                        (doc_id, "queued", "교체 원본 분석", now(), now()))
        return self.get_document(doc_id)

    def add_text(self, title: str, content: str) -> dict:
        return self._create(safe_name(title or "새 메모") + ".txt", content.encode("utf-8"), "text")

    def add_url(self, url: str) -> dict:
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("올바른 http/https URL을 입력하세요.")
        label = (parsed.hostname or "링크") + (parsed.path.rstrip("/").split("/")[-1] or "")
        return self._create(label + ".html", url.strip().encode("utf-8"), "url", url.strip())

    def claim_job(self) -> dict | None:
        with self.lock, self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT id,document_id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                return None
            con.execute("UPDATE jobs SET state='processing',step='내용 추출',updated_at=? WHERE id=?", (now(), row["id"]))
            con.execute("UPDATE documents SET status='processing',updated_at=? WHERE id=?", (now(), row["document_id"]))
            return dict(row)

    def process_next(self) -> bool:
        job = self.claim_job()
        if job:
            self.process_document(job["document_id"], job["id"])
            return True
        if self.process_merge_next():
            return True
        if self.process_classification_next():
            return True
        if self.process_enrichment_next():
            return True
        if mail.process_next(self):
            return True
        return dna.process_next(self)

    def mail_status(self, owner: str) -> dict:
        return mail.status(self, owner)

    def mail_connect_naver(self, owner: str, address: str, app_password: str) -> dict:
        return mail.connect_naver(self, owner, address, app_password)

    def mail_gmail_start(self, owner: str) -> str:
        return mail.gmail_start(self, owner)

    def mail_gmail_callback(self, owner: str, state: str, code: str) -> dict:
        return mail.gmail_callback(self, owner, state, code)

    def mail_disconnect(self, owner: str, provider: str) -> dict:
        return mail.disconnect(self, owner, provider)

    def mail_test_connection(self, owner: str, provider: str) -> dict:
        return mail.test_connection(self, owner, provider)

    def mail_queue(self, owner: str, body: dict) -> dict:
        return mail.queue_send(self, owner, body)

    def mail_history(self, owner: str) -> list[dict]:
        return mail.history(self, owner)

    def get_dna(self, doc_id: int) -> dict | None:
        return dna.get_result(self, doc_id)

    def get_evolution(self, category: str, secondary: str) -> dict:
        return evolution.timeline(self, category, secondary)

    def reorder_evolution(self, category: str, secondary: str, ids: list[int]) -> dict:
        return evolution.reorder(self, category, secondary, ids)

    def compare_evolution(self, category: str, secondary: str, first_id: int, second_id: int) -> dict:
        return evolution.compare_documents(self, category, secondary, first_id, second_id)

    def list_categories(self) -> list[dict]:
        with self.db() as con:
            rows = con.execute("SELECT * FROM category_catalog ORDER BY primary_category,name").fetchall()
        return [{"id": row["id"], "primary_category": row["primary_category"],
                 "name": row["name"], "aliases": json.loads(row["aliases_json"]),
                 "user_confirmed": bool(row["user_confirmed"])} for row in rows]

    def rename_primary_display(self, primary: str, display_name: str) -> dict:
        primary, display_name = primary.strip(), display_name.strip()
        if primary not in classification.PRIMARY:
            raise ValueError("대분류를 확인해 주세요.")
        if not display_name or len(display_name) > 40 or any(ord(c) < 32 for c in display_name):
            raise ValueError("이름은 1~40자로 입력해 주세요.")
        with self.lock, self.db() as con:
            existing = {row['primary_category']: row['display_name'] for row in con.execute('SELECT * FROM category_display_names')}
            if any(existing.get(key, key).casefold() == display_name.casefold() for key in classification.PRIMARY if key != primary):
                raise ValueError("다른 대분류와 같은 이름은 사용할 수 없습니다.")
            con.execute("INSERT INTO category_display_names(primary_category,display_name) VALUES (?,?) ON CONFLICT(primary_category) DO UPDATE SET display_name=excluded.display_name", (primary, display_name))
        return {"primary_category": primary, "display_name": display_name}

    def rename_reef_display(self, primary: str, secondary: str, display_name: str) -> dict:
        primary, secondary, display_name = primary.strip(), secondary.strip(), display_name.strip()
        if primary not in classification.PRIMARY or not secondary:
            raise ValueError("산호초 분류를 확인해 주세요.")
        if not display_name or len(display_name) > 40 or any(ord(c) < 32 for c in display_name):
            raise ValueError("이름은 1~40자로 입력해 주세요.")
        with self.lock, self.db() as con:
            rows = con.execute("SELECT DISTINCT COALESCE(NULLIF(secondary_category,''),category) AS secondary FROM documents WHERE deleted_at IS NULL AND category=?", (primary,)).fetchall()
            names = {row['secondary'] for row in rows}
            if secondary not in names:
                raise ValueError("산호초를 찾지 못했습니다.")
            aliases = {row['secondary_category']: row['display_name'] for row in con.execute('SELECT secondary_category,display_name FROM reef_display_names WHERE primary_category=?', (primary,))}
            if any(aliases.get(name, name).casefold() == display_name.casefold() for name in names if name != secondary):
                raise ValueError("같은 큰 범주에 동일한 산호초 이름이 있습니다.")
            con.execute("INSERT INTO reef_display_names(primary_category,secondary_category,display_name) VALUES (?,?,?) ON CONFLICT(primary_category,secondary_category) DO UPDATE SET display_name=excluded.display_name", (primary, secondary, display_name))
        return {"primary_category": primary, "secondary_category": secondary, "display_name": display_name}

    @staticmethod
    def _register_category(con, primary: str, secondary: str, confirmed: bool = False) -> None:
        if primary not in classification.PRIMARY or not secondary or secondary in classification.UNKNOWN.values():
            return
        normalized = classification.normalize_name(secondary)
        if not normalized:
            return
        con.execute("""INSERT INTO category_catalog(primary_category,name,normalized,user_confirmed,created_at)
            VALUES (?,?,?,?,?) ON CONFLICT(primary_category,normalized) DO UPDATE SET
            user_confirmed=MAX(category_catalog.user_confirmed,excluded.user_confirmed)""",
            (primary, secondary, normalized, int(confirmed), now()))

    @staticmethod
    def _prune_auto_categories(con) -> None:
        con.execute("""DELETE FROM category_catalog WHERE user_confirmed=0 AND NOT EXISTS (
            SELECT 1 FROM documents WHERE deleted_at IS NULL
            AND documents.category=category_catalog.primary_category
            AND documents.secondary_category=category_catalog.name)""")

    def process_document(self, doc_id: int, job_id: int | None = None) -> None:
        try:
            with self.db() as con:
                doc = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
                if doc is None:
                    return
                item = dict(doc)
            path = Path(item["original_path"])
            name = item["original_name"]
            title = item["title"]
            warning = ""
            if item["source_type"] == "url":
                try:
                    data, mime, final_url = fetch_public_url(item["source_url"])
                    _, path = self._write_blob(data)
                    name = "snapshot.pdf" if mime == "application/pdf" else "snapshot.html" if mime == "text/html" else "snapshot.txt"
                    with self.db() as con:
                        con.execute("UPDATE documents SET original_path=?,mime=?,size=? WHERE id=?", (str(path), mime, len(data), doc_id))
                    if mime == "text/html":
                        page_title, extracted = extract_html(data)
                        title = page_title or title
                    else:
                        extracted = extract_file(path, name)
                except (ValueError, OSError, urllib.error.URLError, TimeoutError) as exc:
                    extracted = Extracted(status="partial", warning=f"링크 본문을 가져오지 못했습니다: {str(exc)[:180]}")
                    extracted.add(item["source_url"], "원본 링크")
            else:
                extracted = extract_file(path, name)
            full_text = extracted.text
            content = full_text[:2_000_000]
            if len(full_text) > len(content):
                extracted.status = "partial"
                extracted.warning = (extracted.warning + " · " if extracted.warning else "") + "검색 본문은 앞 200만 글자를 저장했습니다. 단어 빈도는 추출된 전체 본문에서 계산했습니다."
            metadata = ai.analyze(title, content)
            classified = classification.classify(full_text, extracted.units, self.list_categories(),
                                                 metadata.get("classification_proposal"), title=title)
            if item["category_locked"]:
                classified.update(primary_category=item["category"], secondary_category=item["secondary_category"],
                                  tertiary_category=item["tertiary_category"], review_required=False,
                                  classification_reason="사용자가 직접 확정한 분류를 유지했습니다.")
            elif item["source_type"] == "merge" and item["category"] != "기타":
                classified.update(primary_category=item["category"], secondary_category=item["secondary_category"] or classified["secondary_category"],
                                  tertiary_category="통합 문서")
            category = classified["primary_category"]
            secondary = classified["secondary_category"]
            tertiary = classified["tertiary_category"]
            topics = [value for value in (secondary, tertiary) if value]
            words = insights.word_counts(full_text)
            details = self._make_details(metadata, extracted.units, name, category, topics, classified)
            vector, vector_model = self._embedding(title, metadata["summary"], content)
            warning = " · ".join(part for part in (extracted.warning, metadata["warning"]) if part)
            with self.lock, self.db() as con:
                con.execute("DELETE FROM content_units WHERE document_id=?", (doc_id,))
                con.executemany("INSERT INTO content_units(document_id,position,text,locator) VALUES (?,?,?,?)",
                                [(doc_id, i, unit["text"], unit["locator"]) for i, unit in enumerate(extracted.units[:2000])])
                con.execute("""UPDATE documents SET title=?,summary=?,raw_text=?,tags_json=?,category=?,secondary_category=?,tertiary_category=?,
                    classification_status=?,classification_confidence=?,classification_reason=?,classification_evidence_json=?,
                    topics_json=?,status=?,warning=?,ai_source=?,updated_at=? WHERE id=?""",
                            (title[:240], metadata["summary"], content, json.dumps(metadata["tags"], ensure_ascii=False),
                              category, secondary, tertiary, "confirmed" if item["category_locked"] else "review" if classified["review_required"] else "ready",
                              classified["classification_confidence"], classified["classification_reason"],
                              json.dumps(classified["evidence"], ensure_ascii=False), json.dumps(topics, ensure_ascii=False),
                              extracted.status, warning, metadata["source"], now(), doc_id))
                self._register_category(con, category, secondary)
                self._prune_auto_categories(con)
                self._save_insight(con, doc_id, title, content, metadata["summary"], metadata["tags"], details, words, vector, vector_model)
                self._index(con, doc_id)
                if job_id:
                    con.execute("UPDATE jobs SET state='done',step='완료',error=?,updated_at=? WHERE id=?", (warning, now(), job_id))
            self._refresh_relations(doc_id)
        except Exception as exc:
            with self.db() as con:
                con.execute("UPDATE documents SET status='failed',warning=?,updated_at=? WHERE id=?", (str(exc)[:400], now(), doc_id))
                if job_id:
                    con.execute("UPDATE jobs SET state='failed',step='실패',error=?,updated_at=? WHERE id=?", (str(exc)[:400], now(), job_id))

    @staticmethod
    def _make_details(metadata: dict, units: list, name: str, category: str, topics: list[str], classified: dict | None = None) -> dict:
        extension = Path(name).suffix.lower().lstrip(".") or "자료"
        highlights = []
        if metadata.get("source") not in {"local-rules", ""}:
            for point in metadata.get("highlights", []):
                terms = set(re.findall(r"[가-힣A-Za-z0-9]{2,}", str(point).casefold()))
                candidates = []
                for unit in units:
                    source_terms = set(re.findall(r"[가-힣A-Za-z0-9]{2,}", unit["text"].casefold()))
                    overlap = len(terms & source_terms) / len(terms) if terms else 0
                    if overlap >= .55 and len(terms & source_terms) >= 2:
                        candidates.append((overlap, unit))
                if candidates:
                    matched = max(candidates, key=lambda pair: pair[0])[1]
                    value = short_text(matched["text"], 260)
                    if value not in {item["text"] for item in highlights}:
                        highlights.append({"text": value, "locator": matched["locator"]})
                if len(highlights) == 5:
                    break
        for unit in units:
            if len(highlights) >= 5:
                break
            value = short_text(unit["text"], 260)
            if ai.substantive_line(value) and value not in {point["text"] for point in highlights}:
                highlights.append({"text": value, "locator": unit["locator"]})
        classified = classified or {}
        return {"document_type": classified.get("document_type") or (metadata.get("document_type") if metadata.get("source") != "local-rules" else extension.upper()),
                "main_topic": classified.get("main_topic") or metadata.get("main_topic") or category,
                "one_line": metadata.get("one_line") or short_text(metadata.get("summary", ""), 180),
                "summary": metadata.get("summary", ""), "highlights": highlights,
                "tags": metadata.get("tags", []), "categories": [category], "topics": topics,
                "source": metadata.get("source", "local-rules"),
                "classification_proposal": metadata.get("classification_proposal"), **classified}

    @staticmethod
    def _content_hash(title: str, content: str, summary: str, tags: list[str]) -> str:
        return hashlib.sha256(json.dumps([title, content, summary, tags], ensure_ascii=False).encode()).hexdigest()

    @staticmethod
    def _embedding(title: str, summary: str, content: str) -> tuple[list[float], str]:
        try:
            result = ai.embedding(f"{title}\n{summary}\n{content[:9000]}")
            return result if result else ([], "")
        except (ValueError, KeyError, urllib.error.URLError, TimeoutError, OSError):
            return [], ""

    def _save_insight(self, con, doc_id: int, title: str, content: str, summary: str, tags: list[str],
                      details: dict, words: dict, embedding: list[float], model: str) -> None:
        status = "ready" if content.strip() else "failed"
        error = "" if content.strip() else "추출된 본문이 없습니다. 원본을 확인한 뒤 다시 분석을 실행하세요."
        con.execute("""INSERT INTO document_insights
            (document_id,content_hash,status,details_json,words_json,embedding_json,embedding_model,error,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET
            content_hash=excluded.content_hash,status=excluded.status,details_json=excluded.details_json,
            words_json=excluded.words_json,embedding_json=excluded.embedding_json,
            embedding_model=excluded.embedding_model,error=excluded.error,updated_at=excluded.updated_at""",
            (doc_id, self._content_hash(title, content, summary, tags), status,
             json.dumps(details, ensure_ascii=False), json.dumps(words, ensure_ascii=False),
             json.dumps(embedding), model, error, now()))

    def process_enrichment_next(self) -> bool:
        """Backfill older documents without changing their saved source, title or summary."""
        with self.lock, self.db() as con:
            row = con.execute("""SELECT d.* FROM documents d LEFT JOIN document_insights i ON i.document_id=d.id
                WHERE d.deleted_at IS NULL AND d.status NOT IN ('queued','processing') AND i.document_id IS NULL
                ORDER BY d.id LIMIT 1""").fetchone()
            if not row:
                return False
            doc = dict(row)
            con.execute("INSERT INTO document_insights(document_id,content_hash,status,updated_at) VALUES (?,?,?,?)",
                        (doc["id"], "", "processing", now()))
        try:
            with self.db() as con:
                units = [dict(unit) for unit in con.execute("SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position", (doc["id"],))]
            tags = json.loads(doc["tags_json"])
            topics = json.loads(doc["topics_json"])
            metadata = {"summary": doc["summary"], "tags": tags, "source": doc["ai_source"] or "local-rules",
                        "main_topic": topics[0] if topics else doc["category"], "one_line": short_text(doc["summary"], 180)}
            details = self._make_details(metadata, units, doc["original_name"], doc["category"], topics)
            words = insights.word_counts(doc["raw_text"])
            vector, model = self._embedding(doc["title"], doc["summary"], doc["raw_text"])
            with self.lock, self.db() as con:
                self._save_insight(con, doc["id"], doc["title"], doc["raw_text"], doc["summary"], tags, details, words, vector, model)
                self._index(con, doc["id"])
            self._refresh_relations(doc["id"])
        except Exception as exc:
            with self.db() as con:
                con.execute("UPDATE document_insights SET status='failed',error=?,updated_at=? WHERE document_id=?",
                            (str(exc)[:300], now(), doc["id"]))
        return True

    def _refresh_relations(self, doc_id: int) -> None:
        with self.lock, self.db() as con:
            rows = con.execute("""SELECT d.id,d.title,d.category,d.tags_json,d.sha256,i.details_json,i.words_json,
                i.embedding_json,i.embedding_model FROM documents d JOIN document_insights i ON i.document_id=d.id
                WHERE d.deleted_at IS NULL AND i.status='ready'""").fetchall()
            con.execute("DELETE FROM document_relations WHERE left_id=? OR right_id=?", (doc_id, doc_id))
            prepared = []
            for row in rows:
                detail = json.loads(row["details_json"])
                words = json.loads(row["words_json"])
                prepared.append({"id": row["id"], "title": row["title"], "category": row["category"],
                                 "sha256": row["sha256"], "tags": json.loads(row["tags_json"]),
                                 "main_topic": detail.get("main_topic", ""), "words": words.get("all", {}),
                                 "embedding": json.loads(row["embedding_json"]), "embedding_model": row["embedding_model"]})
            current = next((item for item in prepared if item["id"] == doc_id), None)
            if not current:
                return
            for other in prepared:
                if other["id"] == doc_id or other["sha256"] == current["sha256"]:
                    continue
                match = insights.relation(current, other)
                if match:
                    left, right = sorted((doc_id, other["id"]))
                    con.execute("INSERT OR REPLACE INTO document_relations VALUES (?,?,?,?,?,?,?)",
                                (left, right, match["score"], json.dumps(match["common"], ensure_ascii=False),
                                 match["reason"], match["method"], now()))

    def get_analysis(self, doc_id: int) -> dict | None:
        with self.db() as con:
            doc = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
            if not doc:
                return None
            row = con.execute("SELECT * FROM document_insights WHERE document_id=?", (doc_id,)).fetchone()
            details = json.loads(row["details_json"]) if row else {}
            overview = (ai.extractive_overview(doc["raw_text"]) if details.get("source") == "local-rules" and doc["raw_text"].strip()
                        else details.get("summary", ""))
            related = con.execute("""SELECT r.*,d.id AS document_id,d.title,d.original_name,d.category,
                i.details_json FROM document_relations r JOIN documents d ON d.id=CASE WHEN r.left_id=? THEN r.right_id ELSE r.left_id END
                LEFT JOIN document_insights i ON i.document_id=d.id
                WHERE (r.left_id=? OR r.right_id=?) AND d.deleted_at IS NULL ORDER BY r.score DESC LIMIT 10""",
                (doc_id, doc_id, doc_id)).fetchall()
            return {"document": self._public(doc), "status": row["status"] if row else "queued",
                    "error": row["error"] if row else "", "details": details, "overview": overview,
                    "words": json.loads(row["words_json"]) if row else {},
                    "related": [{"id": item["document_id"], "title": item["title"], "original_name": item["original_name"],
                                 "category": item["category"], "topic": json.loads(item["details_json"] or "{}").get("main_topic", ""),
                                 "score": item["score"], "common": json.loads(item["common_json"]),
                                 "reason": item["reason"], "method": item["method"]} for item in related]}

    def create_classification_preview(self, source_ids: list | None = None) -> dict:
        with self.lock, self.db() as con:
            if source_ids is None:
                ids = [row[0] for row in con.execute("SELECT id FROM documents WHERE deleted_at IS NULL ORDER BY id")]
            elif isinstance(source_ids, list):
                try:
                    ids = list(dict.fromkeys(int(value) for value in source_ids))
                except (ValueError, TypeError) as exc:
                    raise ValueError("문서 번호가 올바르지 않습니다.") from exc
                if any(value <= 0 for value in ids):
                    raise ValueError("문서 번호가 올바르지 않습니다.")
                count = con.execute(f"SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND id IN ({','.join('?' for _ in ids)})", ids).fetchone()[0] if ids else 0
                if count != len(ids):
                    raise ValueError("존재하지 않는 문서가 포함되어 있습니다.")
            else:
                raise ValueError("문서 목록을 확인해 주세요.")
            if not ids or len(ids) > 2000:
                raise ValueError("한 번에 1~2000개 문서를 미리볼 수 있습니다.")
            cursor = con.execute("""INSERT INTO classification_batches(scope_json,status,created_at,updated_at)
                VALUES (?,'queued',?,?)""", (json.dumps(ids), now(), now()))
            return {"id": cursor.lastrowid, "status": "queued", "total": len(ids)}

    def get_classification_preview(self, batch_id: int) -> dict | None:
        with self.db() as con:
            row = con.execute("SELECT * FROM classification_batches WHERE id=?", (batch_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["total"] = len(json.loads(item.pop("scope_json")))
        item["preview"] = json.loads(item.pop("preview_json"))
        return item

    def process_classification_next(self) -> bool:
        with self.lock, self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM classification_batches WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                return False
            batch = dict(row)
            con.execute("UPDATE classification_batches SET status='processing',updated_at=? WHERE id=?", (now(), batch["id"]))
        previews = []
        ids = json.loads(batch["scope_json"])
        try:
            for position, doc_id in enumerate(ids, 1):
                with self.db() as con:
                    doc = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
                    units = [dict(unit) for unit in con.execute("SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position", (doc_id,))]
                    insight = con.execute("SELECT details_json FROM document_insights WHERE document_id=?", (doc_id,)).fetchone()
                if doc:
                    current = dict(doc)
                    saved_details = json.loads(insight["details_json"]) if insight else {}
                    metadata = {"classification_proposal": saved_details.get("classification_proposal")}
                    if not metadata["classification_proposal"] and os.getenv("AI_PROVIDER", "none").lower() != "none" and current["raw_text"].strip():
                        metadata = ai.analyze(current["title"], current["raw_text"])
                    proposed = classification.classify(current["raw_text"], units, self.list_categories(),
                                                       metadata.get("classification_proposal"), title=current["title"])
                    previews.append({"id": doc_id, "title": current["title"], "version": current["version"],
                                     "content_hash": hashlib.sha256(current["raw_text"].encode()).hexdigest(),
                                     "current": {"primary_category": current["category"],
                                                 "secondary_category": current["secondary_category"],
                                                 "tertiary_category": current["tertiary_category"]},
                                     "proposed": proposed, "manual": bool(current["category_locked"]),
                                     "changed": (current["category"], current["secondary_category"], current["tertiary_category"]) !=
                                                (proposed["primary_category"], proposed["secondary_category"], proposed["tertiary_category"])})
                with self.db() as con:
                    con.execute("UPDATE classification_batches SET progress=?,updated_at=? WHERE id=?", (position, now(), batch["id"]))
            with self.db() as con:
                con.execute("UPDATE classification_batches SET status='ready',preview_json=?,updated_at=? WHERE id=?",
                            (json.dumps(previews, ensure_ascii=False), now(), batch["id"]))
        except Exception as exc:
            with self.db() as con:
                con.execute("UPDATE classification_batches SET status='failed',error=?,updated_at=? WHERE id=?",
                            (str(exc)[:400], now(), batch["id"]))
        return True

    def apply_classification_preview(self, batch_id: int, source_ids: list | None = None) -> dict | None:
        batch = self.get_classification_preview(batch_id)
        if not batch:
            return None
        if batch["status"] not in {"ready", "applied"}:
            raise ValueError("미리보기가 완료된 뒤 적용할 수 있습니다.")
        if source_ids is not None and not isinstance(source_ids, list):
            raise ValueError("적용할 문서 목록을 확인해 주세요.")
        selected = set(int(value) for value in source_ids) if source_ids is not None else {item["id"] for item in batch["preview"]}
        allowed = {item["id"] for item in batch["preview"]}
        if not selected <= allowed:
            raise ValueError("미리보기에 없는 문서를 적용할 수 없습니다.")
        applied, skipped = [], []
        with self.lock, self.db() as con:
            for item in batch["preview"]:
                if item["id"] not in selected:
                    continue
                row = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (item["id"],)).fetchone()
                if (not row or row["category_locked"] or row["version"] != item["version"] or
                        hashlib.sha256(row["raw_text"].encode()).hexdigest() != item["content_hash"]):
                    skipped.append({"id": item["id"], "reason": "수동 분류 또는 미리보기 이후 변경된 문서"})
                    continue
                proposed = item["proposed"]
                primary, secondary, tertiary = (proposed[key] for key in ("primary_category", "secondary_category", "tertiary_category"))
                topics = [value for value in (secondary, tertiary) if value]
                before = {"title": row["title"], "summary": row["summary"], "tags": json.loads(row["tags_json"]),
                          "category": row["category"], "secondary_category": row["secondary_category"],
                          "tertiary_category": row["tertiary_category"], "topics": json.loads(row["topics_json"])}
                con.execute("INSERT INTO revisions(document_id,version,snapshot_json,reason,created_at) VALUES (?,?,?,?,?)",
                            (item["id"], row["version"], json.dumps(before, ensure_ascii=False), "재분류 적용", now()))
                con.execute("""UPDATE documents SET category=?,secondary_category=?,tertiary_category=?,topics_json=?,
                    classification_status=?,classification_confidence=?,classification_reason=?,classification_evidence_json=?,
                    version=version+1,updated_at=? WHERE id=?""",
                    (primary, secondary, tertiary, json.dumps(topics, ensure_ascii=False),
                     "review" if proposed["review_required"] else "ready", proposed["classification_confidence"],
                     proposed["classification_reason"], json.dumps(proposed["evidence"], ensure_ascii=False), now(), item["id"]))
                self._register_category(con, primary, secondary)
                insight = con.execute("SELECT details_json FROM document_insights WHERE document_id=?", (item["id"],)).fetchone()
                if insight:
                    details = json.loads(insight["details_json"])
                    details.update(proposed)
                    details["categories"] = [primary]
                    details["topics"] = topics
                    con.execute("UPDATE document_insights SET details_json=?,updated_at=? WHERE document_id=?",
                                (json.dumps(details, ensure_ascii=False), now(), item["id"]))
                self._index(con, item["id"])
                applied.append(item["id"])
            self._prune_auto_categories(con)
            con.execute("UPDATE classification_batches SET status='applied',updated_at=? WHERE id=?", (now(), batch_id))
        for doc_id in applied:
            self._refresh_relations(doc_id)
        return {"applied": applied, "skipped": skipped}

    def add_category_alias(self, primary: str, canonical: str, alias: str) -> dict:
        if primary not in classification.PRIMARY or primary == "기타":
            raise ValueError("대분류를 선택해 주세요.")
        canonical = classification._clean_name(canonical)
        alias = classification._clean_name(alias)
        if not canonical or not alias:
            raise ValueError("카테고리 이름과 별칭을 입력해 주세요.")
        with self.lock, self.db() as con:
            self._register_category(con, primary, canonical, True)
            normalized = classification.normalize_name(canonical)
            alias_key = classification.normalize_name(alias)
            for other in con.execute("SELECT name,aliases_json FROM category_catalog WHERE primary_category=? AND normalized!=?", (primary, normalized)):
                other_names = [other["name"], *json.loads(other["aliases_json"])]
                if alias_key in {classification.normalize_name(value) for value in other_names}:
                    raise ValueError("이 별칭은 다른 산호초에 이미 사용 중입니다.")
            row = con.execute("SELECT id,aliases_json FROM category_catalog WHERE primary_category=? AND normalized=?",
                              (primary, normalized)).fetchone()
            aliases = json.loads(row["aliases_json"])
            if alias not in aliases and classification.normalize_name(alias) != normalized:
                aliases.append(alias)
            con.execute("UPDATE category_catalog SET aliases_json=?,user_confirmed=1 WHERE id=?",
                        (json.dumps(aliases, ensure_ascii=False), row["id"]))
        return {"primary_category": primary, "name": canonical, "aliases": aliases}

    def create_merge(self, category: str, source_ids: list, mode: str, title: str = "", secondary: str = "") -> dict:
        if mode not in {"simple", "integrated", "summary"}:
            raise ValueError("병합 방식을 선택해 주세요.")
        if not isinstance(source_ids, list) or len(source_ids) < 2 or len(source_ids) > 20:
            raise ValueError("같은 산호초의 문서 2~20개를 선택해 주세요.")
        try:
            ids = [int(value) for value in source_ids]
        except (TypeError, ValueError) as exc:
            raise ValueError("문서 번호가 올바르지 않습니다.") from exc
        if len(set(ids)) != len(ids):
            raise ValueError("같은 원본 문서를 중복 선택할 수 없습니다.")
        with self.lock, self.db() as con:
            rows = con.execute(f"SELECT id,category,secondary_category,sha256,raw_text FROM documents WHERE deleted_at IS NULL AND id IN ({','.join('?' for _ in ids)})", ids).fetchall()
            if len(rows) != len(ids) or any(row["category"] != category or (secondary and row["secondary_category"] != secondary) for row in rows):
                raise ValueError("선택한 산호초에 없는 문서가 포함되어 있습니다.")
            if len({row["sha256"] for row in rows}) != len(rows):
                raise ValueError("내용이 같은 원본은 한 번만 선택해 주세요.")
            if any(not row["raw_text"].strip() for row in rows):
                raise ValueError("본문이 추출되지 않은 문서는 병합할 수 없습니다.")
            name = short_text(title or f"{category} 통합 문서", 180)
            cursor = con.execute("""INSERT INTO merge_jobs(category,secondary_category,mode,title,source_ids_json,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?)""", (category, secondary, mode, name, json.dumps(ids), "queued", now(), now()))
            return {"id": cursor.lastrowid, "status": "queued"}

    def get_merge(self, merge_id: int) -> dict | None:
        with self.db() as con:
            row = con.execute("SELECT * FROM merge_jobs WHERE id=?", (merge_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item["source_ids"] = json.loads(item.pop("source_ids_json"))
            return item

    def process_merge_next(self) -> bool:
        with self.lock, self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT * FROM merge_jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                return False
            job = dict(row)
            con.execute("UPDATE merge_jobs SET status='processing',updated_at=? WHERE id=?", (now(), job["id"]))
        try:
            ids = json.loads(job["source_ids_json"])
            with self.db() as con:
                rows = {row["id"]: dict(row) for row in con.execute(
                    f"SELECT id,title,category,secondary_category,raw_text,source_url FROM documents WHERE deleted_at IS NULL AND id IN ({','.join('?' for _ in ids)})", ids)}
            if len(rows) != len(ids) or any(rows[key]["category"] != job["category"] or
                                           (job["secondary_category"] and rows[key]["secondary_category"] != job["secondary_category"]) for key in ids):
                raise ValueError("병합 중 원본 문서가 삭제되었거나 카테고리가 변경되었습니다.")
            documents = [{"id": key, "title": rows[key]["title"], "content": rows[key]["raw_text"],
                          "source_url": rows[key]["source_url"]} for key in ids]
            if job["mode"] == "simple":
                if sum(len(item["content"]) for item in documents) > 500000:
                    raise ValueError("단순 병합 본문이 500,000자를 넘습니다. 나누어 병합해 주세요.")
                result = "\n\n".join(f"## {index}. {item['title']} [원본 {item['id']}]\n\n{item['content']}"
                                     for index, item in enumerate(documents, 1))
            else:
                result = ai.merge_documents(job["mode"], documents)
            sources = "\n".join(f"- [원본 {item['id']}] {item['title']}" +
                                 (f" · {item['source_url']}" if item["source_url"] else "") for item in documents)
            result = f"# {job['title']}\n\n{result}\n\n---\n## 사용한 원본\n{sources}\n"
            with self.db() as con:
                con.execute("UPDATE merge_jobs SET status='ready',result_text=?,error='',updated_at=? WHERE id=?",
                            (result, now(), job["id"]))
        except Exception as exc:
            with self.db() as con:
                con.execute("UPDATE merge_jobs SET status='failed',error=?,updated_at=? WHERE id=?",
                            (str(exc)[:400], now(), job["id"]))
        return True

    def save_merge(self, merge_id: int) -> dict | None:
        with self.lock:
            item = self.get_merge(merge_id)
            if not item:
                return None
            if item["status"] != "ready":
                raise ValueError("병합이 완료된 뒤 저장할 수 있습니다.")
            if item["saved_document_id"]:
                return {"id": item["saved_document_id"], "duplicate": True}
            name = safe_name(item["title"]) + ".md"
            created = self._create(name, item["result_text"].encode("utf-8"), "merge",
                                   category=item["category"], source_ids=item["source_ids"], secondary=item["secondary_category"])
            with self.db() as con:
                con.execute("UPDATE merge_jobs SET saved_document_id=?,updated_at=? WHERE id=?", (created["id"], now(), merge_id))
            return created

    def _index(self, con: sqlite3.Connection, doc_id: int) -> None:
        con.execute("DELETE FROM document_fts WHERE document_id=?", (doc_id,))
        row = con.execute("SELECT title,summary,tags_json,raw_text,deleted_at,category,secondary_category,tertiary_category,topics_json FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row and not row["deleted_at"]:
            insight = con.execute("SELECT words_json FROM document_insights WHERE document_id=? AND status='ready'", (doc_id,)).fetchone()
            keywords = list(json.loads(insight["words_json"]).get("all", {}))[:30] if insight else []
            con.execute("INSERT INTO document_fts(document_id,title,summary,tags,content) VALUES (?,?,?,?,?)",
                        (doc_id, row["title"], row["summary"], " ".join(json.loads(row["tags_json"]) +
                            json.loads(row["topics_json"]) + [row["category"], row["secondary_category"], row["tertiary_category"]] + keywords), row["raw_text"]))

    @staticmethod
    def _public(row: sqlite3.Row | dict) -> dict:
        item = dict(row)
        item["tags"] = json.loads(item.pop("tags_json", "[]"))
        item["topics"] = json.loads(item.pop("topics_json", "[]"))
        item["source_ids"] = json.loads(item.pop("source_ids_json", "[]"))
        item["classification_evidence"] = json.loads(item.pop("classification_evidence_json", "[]"))
        item.pop("original_path", None)
        item.pop("raw_text", None)
        item.pop("sha256", None)
        return item

    def list_documents(self, limit: int = 60, offset: int = 0, tag: str = "") -> list[dict]:
        with self.db() as con:
            if tag:
                rows = con.execute("SELECT * FROM documents WHERE deleted_at IS NULL AND category=? ORDER BY id DESC LIMIT ? OFFSET ?",
                                   (tag, min(limit, 200), max(offset, 0))).fetchall()
            else:
                rows = con.execute("SELECT * FROM documents WHERE deleted_at IS NULL ORDER BY id DESC LIMIT ? OFFSET ?",
                                   (min(limit, 200), max(offset, 0))).fetchall()
        return [self._public(row) for row in rows]

    def get_document(self, doc_id: int) -> dict | None:
        with self.db() as con:
            row = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
            if not row:
                return None
            result = self._public(row)
            result["content"] = row["raw_text"][:100000]
            result["units"] = [dict(unit) for unit in con.execute("SELECT position,text,locator FROM content_units WHERE document_id=? ORDER BY position LIMIT 300", (doc_id,))]
            result["revisions"] = [dict(rev) for rev in con.execute("SELECT id,version,reason,created_at FROM revisions WHERE document_id=? ORDER BY id DESC LIMIT 20", (doc_id,))]
            return result

    def file_info(self, doc_id: int) -> tuple[Path, str, str] | None:
        with self.db() as con:
            row = con.execute("SELECT original_path,original_name,mime FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
        return (Path(row["original_path"]), row["original_name"], row["mime"]) if row else None

    def search(self, query: str, limit: int = 30) -> list[dict]:
        terms = re.findall(r"[가-힣A-Za-z0-9]{2,}", query.lower())[:10]
        if not terms:
            return []
        matched: dict[int, float] = {}
        with self.db() as con:
            fts_query = " OR ".join('"' + term.replace('"', '') + '"' for term in terms)
            try:
                for row in con.execute("SELECT document_id,bm25(document_fts,0,7,3,5,1) AS rank FROM document_fts WHERE document_fts MATCH ? LIMIT 150", (fts_query,)):
                    matched[int(row["document_id"])] = -float(row["rank"])
            except sqlite3.OperationalError:
                pass
            conditions = " OR ".join("(lower(title) LIKE ? OR lower(summary) LIKE ? OR lower(raw_text) LIKE ? OR lower(tags_json) LIKE ?)" for _ in terms)
            args = [f"%{term}%" for term in terms for _ in range(4)]
            for row in con.execute(f"SELECT id FROM documents WHERE deleted_at IS NULL AND ({conditions}) LIMIT 150", args):
                matched[row["id"]] = matched.get(row["id"], 0) + 1
            if not matched:
                return []
            ids = list(matched)
            placeholders = ",".join("?" for _ in ids)
            rows = con.execute(f"SELECT * FROM documents WHERE id IN ({placeholders}) AND deleted_at IS NULL", ids).fetchall()
            result = []
            for row in rows:
                item = self._public(row)
                hay = f"{row['title']} {row['summary']} {' '.join(item['tags'])}".lower()
                boost = sum(3 if term in row["title"].lower() else 2 if term in hay else 0 for term in terms)
                item["score"] = matched.get(row["id"], 0) + boost
                unit = con.execute("SELECT text,locator FROM content_units WHERE document_id=? ORDER BY position LIMIT 500", (row["id"],)).fetchall()
                selected = next((part for part in unit if any(term in part["text"].lower() for term in terms)), unit[0] if unit else None)
                item["snippet"] = short_text(selected["text"] if selected else row["summary"] or row["title"], 340)
                item["locator"] = selected["locator"] if selected else ""
                result.append(item)
        return sorted(result, key=lambda item: (-item["score"], -item["id"]))[:min(limit, 100)]

    def update_document(self, doc_id: int, changes: dict, *, allow_legacy_category: bool = False) -> dict | None:
        allowed = {"title", "summary", "tags", "category", "secondary_category", "tertiary_category", "topics"}
        if not any(key in changes for key in allowed):
            raise ValueError("제목, 요약, 태그 또는 카테고리를 수정할 수 있습니다.")
        with self.lock, self.db() as con:
            row = con.execute("SELECT * FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
            if not row:
                return None
            before = {"title": row["title"], "summary": row["summary"], "tags": json.loads(row["tags_json"]),
                      "category": row["category"], "secondary_category": row["secondary_category"],
                      "tertiary_category": row["tertiary_category"], "topics": json.loads(row["topics_json"])}
            title = short_text(str(changes.get("title", row["title"])), 240) or row["title"]
            summary = str(changes.get("summary", row["summary"]))[:2000]
            tags = changes.get("tags", before["tags"])
            if not isinstance(tags, list):
                raise ValueError("태그는 배열이어야 합니다.")
            tags = list(dict.fromkeys(str(tag).strip()[:30] for tag in tags if str(tag).strip()))[:12]
            category = short_text(str(changes.get("category", row["category"])), 30) or "기타"
            if "category" in changes and category not in classification.PRIMARY and not allow_legacy_category:
                raise ValueError("대분류는 학업·작업·개인·기타 중 하나여야 합니다.")
            category_changed = category != row["category"]
            secondary = classification._clean_name(str(changes.get("secondary_category", "" if category_changed else row["secondary_category"])))
            tertiary = classification._clean_name(str(changes.get("tertiary_category", "" if category_changed else row["tertiary_category"])))
            manual_path = any(key in changes for key in ("category", "secondary_category", "tertiary_category"))
            topics = changes.get("topics", [value for value in (secondary, tertiary) if value] if manual_path else before["topics"])
            if not isinstance(topics, list):
                raise ValueError("세부 주제는 배열이어야 합니다.")
            topics = list(dict.fromkeys(str(topic).strip()[:30] for topic in topics if str(topic).strip()))[:8]
            con.execute("INSERT INTO revisions(document_id,version,snapshot_json,reason,created_at) VALUES (?,?,?,?,?)",
                        (doc_id, row["version"], json.dumps(before, ensure_ascii=False), "사용자 수정", now()))
            con.execute("""UPDATE documents SET title=?,summary=?,tags_json=?,category=?,secondary_category=?,tertiary_category=?,
                topics_json=?,category_locked=?,classification_status=?,classification_confidence=?,classification_reason=?,
                classification_evidence_json=?,version=version+1,updated_at=? WHERE id=?""",
                (title, summary, json.dumps(tags, ensure_ascii=False), category, secondary, tertiary,
                 json.dumps(topics, ensure_ascii=False), 1 if manual_path else row["category_locked"],
                 "confirmed" if manual_path else row["classification_status"],
                 0 if manual_path else row["classification_confidence"],
                 "사용자가 직접 확정한 분류입니다." if manual_path else row["classification_reason"],
                 "[]" if manual_path else row["classification_evidence_json"], now(), doc_id))
            if manual_path:
                self._register_category(con, category, secondary, True)
                self._prune_auto_categories(con)
            insight = con.execute("SELECT details_json FROM document_insights WHERE document_id=?", (doc_id,)).fetchone()
            if insight:
                details = json.loads(insight["details_json"])
                details.update({"summary": summary, "tags": tags, "categories": [category], "topics": topics,
                                "primary_category": category, "secondary_category": secondary,
                                "tertiary_category": tertiary})
                if manual_path:
                    details.update({"classification_reason": "사용자가 직접 확정한 분류입니다.", "review_required": False,
                                    "classification_confidence": 0, "evidence": [],
                                    "main_topic": secondary or tertiary or category,
                                    "document_type": tertiary or details.get("document_type", "자료")})
                con.execute("UPDATE document_insights SET details_json=?,content_hash=?,updated_at=? WHERE document_id=?",
                            (json.dumps(details, ensure_ascii=False), self._content_hash(title, row["raw_text"], summary, tags), now(), doc_id))
            self._index(con, doc_id)
        self._refresh_relations(doc_id)
        return self.get_document(doc_id)

    def restore_revision(self, doc_id: int, revision_id: int) -> dict | None:
        with self.db() as con:
            row = con.execute("SELECT snapshot_json FROM revisions WHERE id=? AND document_id=?", (revision_id, doc_id)).fetchone()
        return self.update_document(doc_id, json.loads(row["snapshot_json"]), allow_legacy_category=True) if row else None

    def reanalyze(self, doc_id: int) -> bool:
        with self.db() as con:
            row = con.execute("SELECT id FROM documents WHERE id=? AND deleted_at IS NULL", (doc_id,)).fetchone()
            if not row:
                return False
            con.execute("INSERT INTO jobs(document_id,state,step,created_at,updated_at) VALUES (?,?,?,?,?)", (doc_id, "queued", "다시 분석", now(), now()))
            con.execute("UPDATE documents SET status='queued',updated_at=? WHERE id=?", (now(), doc_id))
            con.execute("DELETE FROM document_insights WHERE document_id=?", (doc_id,))
            con.execute("DELETE FROM document_relations WHERE left_id=? OR right_id=?", (doc_id, doc_id))
        return True

    def delete_document(self, doc_id: int) -> bool:
        with self.lock, self.db() as con:
            cursor = con.execute("UPDATE documents SET deleted_at=?,updated_at=? WHERE id=? AND deleted_at IS NULL", (now(), now(), doc_id))
            if cursor.rowcount:
                con.execute("DELETE FROM document_fts WHERE document_id=?", (doc_id,))
                con.execute("DELETE FROM document_relations WHERE left_id=? OR right_id=?", (doc_id, doc_id))
                self._prune_auto_categories(con)
            return cursor.rowcount > 0

    def jobs(self) -> list[dict]:
        with self.db() as con:
            rows = con.execute("SELECT j.*,d.title FROM jobs j JOIN documents d ON d.id=j.document_id WHERE d.deleted_at IS NULL ORDER BY j.id DESC LIMIT 50").fetchall()
            return [dict(row) for row in rows]

    def stats(self) -> dict:
        with self.db() as con:
            total = con.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL").fetchone()[0]
            ready = con.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND status='ready'").fetchone()[0]
            active = con.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','processing')").fetchone()[0]
            rows = con.execute("SELECT category FROM documents WHERE deleted_at IS NULL").fetchall()
        tags: dict[str, int] = {}
        for row in rows:
            tag = row["category"] or "기타"
            tags[tag] = tags.get(tag, 0) + 1
        return {"total": total, "ready": ready, "active_jobs": active, "topics": len(tags), "top_tags": sorted(({"name": tag, "count": count} for tag, count in tags.items()), key=lambda x: -x["count"])[:8]}

    def graph(self, topic: str = "") -> dict:
        with self.db() as con:
            primary_labels = {row['primary_category']: row['display_name'] for row in con.execute('SELECT * FROM category_display_names')}
            reef_labels = {(row['primary_category'], row['secondary_category']): row['display_name'] for row in con.execute('SELECT * FROM reef_display_names')}
            all_rows = con.execute("""SELECT d.id,d.title,d.original_name,d.category,d.secondary_category,d.tertiary_category,
                d.classification_status,d.topics_json,d.status,d.created_at,d.updated_at,i.status AS analysis_status,
                dna.result_json AS dna_json
                FROM documents d LEFT JOIN document_insights i ON i.document_id=d.id
                LEFT JOIN coral_dna_results dna ON dna.document_id=d.id AND dna.insight_hash=i.content_hash AND dna.algorithm='passages-v1'
                WHERE d.deleted_at IS NULL ORDER BY d.id DESC""").fetchall()
            relations = con.execute("""SELECT r.* FROM document_relations r
                JOIN documents a ON a.id=r.left_id JOIN documents b ON b.id=r.right_id
                WHERE a.deleted_at IS NULL AND b.deleted_at IS NULL AND r.score>=0.36
                ORDER BY r.score DESC LIMIT 200""").fetchall()
        all_docs = [dict(row) for row in all_rows]
        topic_counts: dict[tuple[str, str], int] = {}
        for doc in all_docs:
            primary = doc["category"] or "기타"
            secondary = doc["secondary_category"] or primary
            topic_counts[(primary, secondary)] = topic_counts.get((primary, secondary), 0) + 1
        order = {name: index for index, name in enumerate(classification.PRIMARY)}
        topics = sorted(topic_counts, key=lambda key: (order.get(key[0], 9), -topic_counts[key], key[1]))
        visible = [doc for doc in all_docs if not topic or doc["category"] == topic]
        nodes = []
        edges = []
        for primary, secondary in topics:
            reef_id = f"topic:{primary}" if primary == secondary else f"topic:{primary}:{secondary}"
            nodes.append({"id": reef_id, "label": secondary, "display_label": reef_labels.get((primary, secondary), secondary), "primary_category": primary,
                          "category": primary, "type": "topic", "count": topic_counts[(primary, secondary)]})
        clusters: dict[tuple[str, str], set[int]] = {}
        for doc in visible:
            category = doc["category"] or "기타"
            secondary = doc["secondary_category"] or category
            tertiary = doc["tertiary_category"] or "기존 분류"
            reef_id = f"topic:{category}" if secondary == category else f"topic:{category}:{secondary}"
            nodes.append({"id": f"doc:{doc['id']}", "document_id": doc["id"], "label": doc["title"], "type": "document",
                          "category": category, "secondary_category": secondary, "tertiary_category": tertiary,
                          "topics": [tertiary], "status": doc["status"],
                          "classification_status": doc["classification_status"],
                          "analysis_status": doc["analysis_status"] or "queued", "original_name": doc["original_name"],
                          "dna_kind": self._dna_visual_kind(doc["dna_json"]),
                          "created_at": doc["created_at"], "updated_at": doc["updated_at"]})
            edges.append({"from": f"doc:{doc['id']}", "to": reef_id, "type": "membership"})
            clusters.setdefault((reef_id, tertiary), set()).add(doc["id"])
            edges.append({"from": f"doc:{doc['id']}", "to": f"cluster:{reef_id}:{tertiary}", "type": "subtopic"})
        for (reef_id, member), members in clusters.items():
            nodes.append({"id": f"cluster:{reef_id}:{member}", "label": member, "type": "cluster",
                          "reef_id": reef_id, "count": len(members)})
            edges.append({"from": f"cluster:{reef_id}:{member}", "to": reef_id, "type": "cluster"})
        visible_ids = {doc["id"] for doc in visible}
        for row in relations:
            if row["left_id"] in visible_ids and row["right_id"] in visible_ids:
                edges.append({"from": f"doc:{row['left_id']}", "to": f"doc:{row['right_id']}",
                              "type": "relation", "score": row["score"],
                              "common": json.loads(row["common_json"]), "reason": row["reason"]})
        return {"nodes": nodes, "edges": edges, "primary_labels": primary_labels, "total_documents": len(all_docs),
                "shown_documents": len(visible), "truncated": False}

    @staticmethod
    def _dna_visual_kind(value: str | None) -> str:
        if not value:
            return ""
        result = json.loads(value)
        counts = result.get("counts", {})
        if counts.get("potential_conflict"):
            return "potential_conflict"
        if counts.get("new"):
            return "new"
        if counts.get("supplement"):
            return "supplement"
        return "duplicate" if counts.get("duplicate") else ""

    def backup_to(self, output: Path) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_copy = Path(tmp) / "archive.sqlite3"
            source = sqlite3.connect(self.db_path)
            target = sqlite3.connect(db_copy)
            try:
                source.backup(target)
            finally:
                source.close()
                target.close()
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
                archive.write(db_copy, "archive.sqlite3")
                for blob in self.blobs.iterdir():
                    if blob.is_file():
                        archive.write(blob, f"blobs/{blob.name}")
