"""Offline backup restore. Stop the web service before running this command."""

import argparse
import hashlib
import os
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path


def restore(archive_path: Path, data_dir: Path, stopped: bool = False) -> Path | None:
    if not stopped:
        raise ValueError("서비스를 먼저 중지하고 --confirm-stopped를 지정하세요.")
    archive_path = archive_path.resolve()
    data_dir = data_dir.resolve()
    if not archive_path.is_file():
        raise ValueError("백업 파일을 찾지 못했습니다.")
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir) as tmp:
        stage = Path(tmp) / "archive"
        (stage / "blobs").mkdir(parents=True)
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if "archive.sqlite3" not in names:
                raise ValueError("백업에 데이터베이스가 없습니다.")
            for name in names:
                if name != "archive.sqlite3" and not (name.startswith("blobs/") and len(name) == 70 and all(char in '0123456789abcdef' for char in name[6:])):
                    raise ValueError(f"허용되지 않은 백업 경로: {name}")
                content = archive.read(name)
                if name.startswith("blobs/") and hashlib.sha256(content).hexdigest() != name[6:]:
                    raise ValueError(f"원본 무결성 검사 실패: {name}")
                (stage / name).write_bytes(content)
        con = sqlite3.connect(stage / "archive.sqlite3")
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("데이터베이스 무결성 검사에 실패했습니다.")
            con.execute("SELECT id FROM documents LIMIT 1")
        finally:
            con.close()
        previous = data_dir / "before-restore"
        if previous.exists():
            raise ValueError(f"이전 백업 폴더가 이미 있습니다: {previous}")
        previous.mkdir()
        old_names = ["archive.sqlite3", "archive.sqlite3-wal", "archive.sqlite3-shm", "blobs"]
        for name in old_names:
            if (data_dir / name).exists():
                os.replace(data_dir / name, previous / name)
        try:
            shutil.copy2(stage / "archive.sqlite3", data_dir / "archive.sqlite3")
            shutil.copytree(stage / "blobs", data_dir / "blobs")
        except Exception:
            (data_dir / "archive.sqlite3").unlink(missing_ok=True)
            shutil.rmtree(data_dir / "blobs", ignore_errors=True)
            for name in old_names:
                if (previous / name).exists():
                    os.replace(previous / name, data_dir / name)
            previous.rmdir()
            raise
        return previous if any(previous.iterdir()) else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Coral 백업 복원")
    parser.add_argument("backup", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path(os.getenv("ARCHIVE_DATA", "data")))
    parser.add_argument("--confirm-stopped", action="store_true")
    args = parser.parse_args()
    old = restore(args.backup, args.data_dir, args.confirm_stopped)
    print(f"복원 완료: {args.data_dir.resolve()}")
    if old:
        print(f"이전 데이터 보관: {old}")
