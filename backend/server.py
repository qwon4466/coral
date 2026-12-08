"""Local HTTP API and static frontend server."""

from __future__ import annotations

import json
import hmac
import html
import mimetypes
import os
import re
import shutil
import socket
import tempfile
import threading
import urllib.parse
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import access, ai, mail
from .store import ArchiveStore, MAX_FILE_BYTES


DATA_DIR = Path(os.getenv("ARCHIVE_DATA", "data"))
STATIC_DIR = Path(os.getenv("ARCHIVE_STATIC", "dist"))
store = ArchiveStore(DATA_DIR)


class Handler(BaseHTTPRequestHandler):
    server_version = "Coral/0.1"

    def parse_request(self):
        if not super().parse_request():
            return False
        proxy_secret = os.getenv("ARCHIVE_PROXY_SECRET")
        if proxy_secret and not hmac.compare_digest(self.headers.get("X-Archive-Proxy-Secret", ""), proxy_secret):
            self.close_connection = True
            self._error("비공개 연결 인증이 필요합니다.", 403)
            return False
        if access.required() and not access.verify(self.headers.get("Cf-Access-Jwt-Assertion")):
            self.close_connection = True
            self._error("Cloudflare Access 인증이 필요합니다.", 403)
            return False
        if access.required() and self.command in {"POST", "PATCH", "DELETE"}:
            origin = self.headers.get("Origin")
            if origin and origin != access.public_origin():
                self.close_connection = True
                self._error("요청 출처가 일치하지 않습니다.", 403)
                return False
        return True

    def log_message(self, format, *args):
        if "/api/mail/gmail/callback" in self.path:
            return  # OAuth authorization codes and state must never enter request logs.
        print(f"{self.address_string()} - {format % args}", flush=True)

    def _mail_owner(self):
        owner = mail.owner_email()
        if access.identity(self.headers.get("Cf-Access-Jwt-Assertion")) != owner:
            raise PermissionError("메일 기능은 Cloudflare Access로 확인된 소유자만 사용할 수 있습니다.")
        return owner

    def _headers(self, status=200, kind="application/json; charset=utf-8", length=None, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store" if self.path.startswith("/api/") else "public, max-age=3600")
        if length is not None:
            self.send_header("Content-Length", str(length))
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()

    def _json(self, value, status=200):
        payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._headers(status, length=len(payload))
        self.wfile.write(payload)

    def _error(self, message, status=400):
        self._json({"error": str(message)}, status)

    def _body(self, limit=MAX_FILE_BYTES):
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            raise ValueError("올바른 Content-Length가 필요합니다.")
        if length < 0 or length > limit:
            raise ValueError(f"요청 크기 제한을 넘었습니다 ({limit // 1024 // 1024}MB).")
        return self.rfile.read(length)

    def _request_json(self):
        try:
            return json.loads(self._body(1_000_000).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("JSON 형식을 확인해 주세요.") from exc

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if route == "/api/health":
                return self._json({"ok": True, "name": "Coral"})
            if route == "/api/stats":
                return self._json(store.stats())
            if route == "/api/documents":
                return self._json({"documents": store.list_documents(int(query.get("limit", [60])[0]), int(query.get("offset", [0])[0]), query.get("tag", [""])[0])})
            if route == "/api/search":
                return self._json({"results": store.search(query.get("q", [""])[0])})
            if route == "/api/graph":
                return self._json(store.graph(query.get("topic", [""])[0]))
            if route == "/api/jobs":
                return self._json({"jobs": store.jobs()})
            if route == "/api/settings":
                return self._json({"provider": os.getenv("AI_PROVIDER", "none"), "model": os.getenv("AI_MODEL") or os.getenv("OPENAI_MODEL", ""), "data_path": str(store.root), "max_file_mb": MAX_FILE_BYTES // 1024 // 1024,
                    "mail_available": os.getenv("CORAL_MAIL_ENABLED") == "1" and access.required() and bool(os.getenv("CORAL_MAIL_OWNER_EMAIL")) and bool(os.getenv("CORAL_MAIL_KEY"))})
            if route == "/api/mail/status":
                return self._json(store.mail_status(self._mail_owner()))
            if route == "/api/mail/history":
                return self._json({"history": store.mail_history(self._mail_owner())})
            if route == "/api/mail/gmail/start":
                return self._json({"url": store.mail_gmail_start(self._mail_owner())})
            if route == "/api/mail/gmail/callback":
                owner = self._mail_owner()
                result = store.mail_gmail_callback(owner, query.get("state", [""])[0], query.get("code", [""])[0])
                payload = f"<!doctype html><meta charset='utf-8'><title>CORAL 메일 연동</title><p>{html.escape(result['address'])} Gmail 연결 완료</p><a href='/'>CORAL로 돌아가기</a>".encode("utf-8")
                self._headers(200, "text/html; charset=utf-8", len(payload), {"Content-Security-Policy": "default-src 'none'; style-src 'self'"})
                self.wfile.write(payload)
                return
            if route == "/api/categories":
                return self._json({"categories": store.list_categories()})
            if route == "/api/reefs/evolution":
                return self._json(store.get_evolution(query.get("category", [""])[0], query.get("secondary", [""])[0]))
            match = re.fullmatch(r"/api/reclassifications/(\d+)", route)
            if match:
                result = store.get_classification_preview(int(match.group(1)))
                return self._json(result) if result else self._error("재분류 작업을 찾지 못했습니다.", 404)
            if route == "/api/backup":
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "coral-backup.zip"
                    store.backup_to(path)
                    self._headers(200, "application/zip", path.stat().st_size,
                                  {"Content-Disposition": 'attachment; filename="coral-backup.zip"'})
                    with path.open("rb") as file:
                        shutil.copyfileobj(file, self.wfile)
                return
            match = re.fullmatch(r"/api/documents/(\d+)/analysis", route)
            if match:
                result = store.get_analysis(int(match.group(1)))
                return self._json(result) if result else self._error("자료를 찾지 못했습니다.", 404)
            match = re.fullmatch(r"/api/documents/(\d+)/dna", route)
            if match:
                result = store.get_dna(int(match.group(1)))
                return self._json(result) if result else self._error("자료를 찾지 못했습니다.", 404)
            match = re.fullmatch(r"/api/merges/(\d+)(?:/(download))?", route)
            if match:
                item = store.get_merge(int(match.group(1)))
                if not item:
                    return self._error("병합 작업을 찾지 못했습니다.", 404)
                if match.group(2):
                    if item["status"] != "ready":
                        return self._error("병합 결과가 아직 준비되지 않았습니다.", 409)
                    payload = item["result_text"].encode("utf-8")
                    filename = urllib.parse.quote(item["title"] + ".md")
                    self._headers(200, "text/markdown; charset=utf-8", len(payload),
                                  {"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"})
                    self.wfile.write(payload)
                    return
                return self._json(item)
            match = re.fullmatch(r"/api/documents/(\d+)(?:/(file))?", route)
            if match:
                doc_id = int(match.group(1))
                if match.group(2) == "file":
                    info = store.file_info(doc_id)
                    if not info:
                        return self._error("자료를 찾지 못했습니다.", 404)
                    path, name, mime = info
                    if not path.is_file():
                        return self._error("원본 파일이 없습니다.", 404)
                    disposition = "inline" if mime in {"application/pdf", "text/plain", "text/html", "image/png", "image/jpeg", "image/webp"} else "attachment"
                    self._headers(200, mime, path.stat().st_size, {
                        "Content-Disposition": f"{disposition}; filename*=UTF-8''{urllib.parse.quote(name)}",
                        "Content-Security-Policy": "sandbox" if mime == "text/html" else "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'",
                    })
                    with path.open("rb") as file:
                        shutil.copyfileobj(file, self.wfile)
                    return
                doc = store.get_document(doc_id)
                return self._json(doc) if doc else self._error("자료를 찾지 못했습니다.", 404)
            if route.startswith("/api/"):
                return self._error("API 경로를 찾지 못했습니다.", 404)
            return self._static(route)
        except (ValueError, TypeError) as exc:
            return self._error(exc, 400)
        except PermissionError as exc:
            return self._error(exc, 403)
        except Exception as exc:
            return self._error(f"서버 오류: {str(exc)[:200]}", 500)

    def _static(self, route):
        root = STATIC_DIR.resolve()
        relative = urllib.parse.unquote(route).lstrip("/")
        candidate = (root / relative).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            candidate = root / "index.html"
        if not candidate.is_file():
            return self._error("웹 화면을 찾지 못했습니다. 먼저 pnpm build를 실행하세요.", 404)
        mime = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self._headers(200, mime, candidate.stat().st_size)
        with candidate.open("rb") as file:
            shutil.copyfileobj(file, self.wfile)

    def do_POST(self):
        route = urllib.parse.urlparse(self.path).path
        try:
            if route == "/api/documents/download-zip":
                body = self._request_json()
                try:
                    ids = list(dict.fromkeys(int(value) for value in body.get("document_ids", [])))
                except (TypeError, ValueError) as exc:
                    raise ValueError("자료 목록을 확인해 주세요.") from exc
                if not ids or len(ids) > 100:
                    raise ValueError("자료를 1~100개 선택해 주세요.")
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "coral-selected.zip"
                    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                        for doc_id in ids:
                            info = store.file_info(doc_id)
                            if not info:
                                raise ValueError("선택한 자료를 찾을 수 없습니다.")
                            path, name, _ = info
                            if not path.is_file():
                                raise ValueError("선택한 원본 파일을 찾을 수 없습니다.")
                            archive.write(path, f"{doc_id}_{Path(name).name}")
                    self._headers(200, "application/zip", target.stat().st_size,
                                  {"Content-Disposition": 'attachment; filename="coral-selected.zip"'})
                    with target.open("rb") as file:
                        shutil.copyfileobj(file, self.wfile)
                return
            if route == "/api/files":
                name = urllib.parse.unquote(self.headers.get("X-Filename", "업로드 파일"))
                return self._json(store.add_file(name, self._body()), 201)
            if route == "/api/mail/naver/connect":
                owner = self._mail_owner(); body = self._request_json()
                return self._json(store.mail_connect_naver(owner, str(body.get("address") or ""), str(body.get("app_password") or "")))
            if route == "/api/mail/disconnect":
                owner = self._mail_owner(); body = self._request_json()
                return self._json(store.mail_disconnect(owner, str(body.get("provider") or "")))
            if route == "/api/mail/test":
                owner = self._mail_owner(); body = self._request_json()
                return self._json(store.mail_test_connection(owner, str(body.get("provider") or "")))
            if route == "/api/mail/send":
                owner = self._mail_owner()
                return self._json(store.mail_queue(owner, self._request_json()), 202)
            match = re.fullmatch(r"/api/documents/(\d+)/replace", route)
            if match:
                name = urllib.parse.unquote(self.headers.get("X-Filename", "교체 파일"))
                result = store.replace_file(int(match.group(1)), name, self._body())
                return self._json(result) if result else self._error("자료를 찾지 못했습니다.", 404)
            if route == "/api/text":
                body = self._request_json()
                return self._json(store.add_text(str(body.get("title") or "새 메모"), str(body.get("content") or "")), 201)
            if route == "/api/url":
                return self._json(store.add_url(str(self._request_json().get("url") or "")), 201)
            if route == "/api/ask":
                question = str(self._request_json().get("question") or "").strip()
                if not question:
                    raise ValueError("질문을 입력하세요.")
                contexts = store.search(question, 5)
                response = ai.answer(question, contexts)
                return self._json({**response, "sources": contexts})
            if route == "/api/reclassifications/preview":
                body = self._request_json()
                return self._json(store.create_classification_preview(body.get("source_ids")), 202)
            match = re.fullmatch(r"/api/reclassifications/(\d+)/apply", route)
            if match:
                body = self._request_json()
                result = store.apply_classification_preview(int(match.group(1)), body.get("source_ids"))
                return self._json(result) if result else self._error("재분류 작업을 찾지 못했습니다.", 404)
            if route == "/api/categories/alias":
                body = self._request_json()
                return self._json(store.add_category_alias(str(body.get("primary_category") or ""),
                                                           str(body.get("name") or ""), str(body.get("alias") or "")), 201)
            if route == "/api/categories/display-name":
                body = self._request_json()
                return self._json(store.rename_primary_display(str(body.get("primary_category") or ""),
                                                              str(body.get("display_name") or "")))
            if route == "/api/reefs/display-name":
                body = self._request_json()
                return self._json(store.rename_reef_display(str(body.get("primary_category") or ""),
                    str(body.get("secondary_category") or ""), str(body.get("display_name") or "")))
            if route == "/api/reefs/evolution/order":
                body = self._request_json()
                return self._json(store.reorder_evolution(str(body.get("category") or ""),
                    str(body.get("secondary") or ""), body.get("document_ids")))
            if route == "/api/reefs/evolution/compare":
                body = self._request_json()
                return self._json(store.compare_evolution(str(body.get("category") or ""),
                    str(body.get("secondary") or ""), int(body.get("first_id")), int(body.get("second_id"))))
            if route == "/api/merges":
                body = self._request_json()
                return self._json(store.create_merge(str(body.get("category") or ""), body.get("source_ids"),
                                                     str(body.get("mode") or ""), str(body.get("title") or ""),
                                                     str(body.get("secondary_category") or "")), 202)
            match = re.fullmatch(r"/api/merges/(\d+)/save", route)
            if match:
                result = store.save_merge(int(match.group(1)))
                return self._json(result, 201) if result else self._error("병합 작업을 찾지 못했습니다.", 404)
            match = re.fullmatch(r"/api/documents/(\d+)/(reanalyze|restore)", route)
            if match:
                doc_id = int(match.group(1))
                if match.group(2) == "reanalyze":
                    return self._json({"queued": True}) if store.reanalyze(doc_id) else self._error("자료를 찾지 못했습니다.", 404)
                revision_id = int(self._request_json().get("revision_id", 0))
                doc = store.restore_revision(doc_id, revision_id)
                return self._json(doc) if doc else self._error("수정 이력을 찾지 못했습니다.", 404)
            return self._error("API 경로를 찾지 못했습니다.", 404)
        except (ValueError, TypeError) as exc:
            return self._error(exc, 400)
        except PermissionError as exc:
            return self._error(exc, 403)
        except Exception as exc:
            return self._error(f"서버 오류: {str(exc)[:200]}", 500)

    def do_PATCH(self):
        match = re.fullmatch(r"/api/documents/(\d+)", urllib.parse.urlparse(self.path).path)
        if not match:
            return self._error("API 경로를 찾지 못했습니다.", 404)
        try:
            doc = store.update_document(int(match.group(1)), self._request_json())
            return self._json(doc) if doc else self._error("자료를 찾지 못했습니다.", 404)
        except (ValueError, TypeError) as exc:
            return self._error(exc, 400)

    def do_DELETE(self):
        match = re.fullmatch(r"/api/documents/(\d+)", urllib.parse.urlparse(self.path).path)
        if not match:
            return self._error("API 경로를 찾지 못했습니다.", 404)
        return self._json({"deleted": True}) if store.delete_document(int(match.group(1))) else self._error("자료를 찾지 못했습니다.", 404)


class IPv6LoopbackHTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        super().server_bind()


def run():
    if access.required():
        access.configuration()
        access.public_origin()
    bind = os.getenv("ARCHIVE_BIND", "0.0.0.0" if os.getenv("ARCHIVE_DATA") == "/data" else "127.0.0.1")
    port = int(os.getenv("ARCHIVE_PORT", "8765"))
    stop = threading.Event()

    def worker():
        while not stop.is_set():
            if not store.process_next():
                stop.wait(0.8)

    threading.Thread(target=worker, daemon=True, name="archive-worker").start()
    httpd = ThreadingHTTPServer((bind, port), Handler)
    ipv6_httpd = None
    if bind == "127.0.0.1" and os.getenv("ARCHIVE_DUAL_LOOPBACK") == "1":
        try:
            ipv6_httpd = IPv6LoopbackHTTPServer(("::1", port), Handler)
        except OSError:
            httpd.server_close()
            raise
        threading.Thread(target=ipv6_httpd.serve_forever, daemon=True, name="archive-ipv6-loopback").start()
    addresses = f"http://{bind}:{port}"
    if ipv6_httpd:
        addresses += f" and http://[::1]:{port}"
    print(f"Coral: {addresses}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        if ipv6_httpd:
            ipv6_httpd.shutdown()
            ipv6_httpd.server_close()
        httpd.server_close()


if __name__ == "__main__":
    run()
