"""Turn originals into searchable text while retaining source locations."""

from __future__ import annotations

import csv
import io
import mimetypes
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree


@dataclass
class Extracted:
    units: list[dict] = field(default_factory=list)
    warning: str = ""
    status: str = "ready"

    @property
    def text(self) -> str:
        return "\n".join(unit["text"] for unit in self.units)

    def add(self, text: str, locator: str = "") -> None:
        clean = re.sub(r"[ \t]+", " ", text or "").strip()
        if clean:
            for index in range(0, len(clean), 20000):
                self.units.append({"text": clean[index:index + 20000],
                                   "locator": f"{locator} · 부분 {index // 20000 + 1}" if index else locator})


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp949", "euc-kr"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, ValueError):
            pass
    return data.decode("utf-8", errors="replace")


class VisibleHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden = 0
        self.parts: list[str] = []
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "svg", "noscript"}:
            self.hidden += 1
        if tag == "title":
            self.in_title = True
        if tag in {"p", "div", "article", "section", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg", "noscript"}:
            self.hidden = max(0, self.hidden - 1)
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data
        if not self.hidden:
            self.parts.append(data)

    def text(self) -> str:
        lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line)


def extract_html(data: bytes) -> tuple[str, Extracted]:
    parser = VisibleHTML()
    parser.feed(decode_text(data))
    result = Extracted()
    for index, paragraph in enumerate(parser.text().splitlines(), 1):
        result.add(paragraph, f"문단 {index}")
    return parser.title.strip(), result


def extract_file(path: Path, name: str) -> Extracted:
    suffix = Path(name).suffix.lower()
    result = Extracted()
    if suffix in {".txt", ".md", ".json", ".log", ".xml", ".py", ".js", ".ts"}:
        for i, line in enumerate(decode_text(path.read_bytes()).splitlines(), 1):
            result.add(line, f"줄 {i}")
    elif suffix in {".csv", ".tsv"}:
        text = decode_text(path.read_bytes())
        reader = csv.reader(io.StringIO(text), delimiter="\t" if suffix == ".tsv" else ",")
        for i, row in enumerate(reader, 1):
            result.add(" | ".join(row), f"행 {i}")
    elif suffix in {".html", ".htm"}:
        _, result = extract_html(path.read_bytes())
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
            for i, page in enumerate(PdfReader(str(path)).pages, 1):
                result.add(page.extract_text() or "", f"{i}쪽")
            if not result.units:
                raster, ocr = shutil.which("pdftoppm"), shutil.which("tesseract")
                if raster and ocr:
                    page_count = len(PdfReader(str(path)).pages)
                    with tempfile.TemporaryDirectory() as temp:
                        for first in range(1, min(page_count, 50) + 1, 5):
                            last = min(first + 4, page_count, 50)
                            prefix = str(Path(temp) / f"page-{first}")
                            subprocess.run([raster, "-f", str(first), "-l", str(last), "-r", "160", "-png", str(path), prefix], capture_output=True, timeout=120)
                            for image in sorted(Path(temp).glob(f"page-{first}-*.png")):
                                page_match = re.search(r"-(\d+)\.png$", image.name)
                                page_number = int(page_match.group(1)) if page_match else first
                                proc = subprocess.run([ocr, str(image), "stdout", "-l", "kor+eng"], capture_output=True, timeout=90)
                                result.add(decode_text(proc.stdout), f"스캔 {page_number}쪽")
                                image.unlink(missing_ok=True)
                        if page_count > 50:
                            result.status, result.warning = "partial", "스캔 PDF는 첫 50쪽까지 OCR로 읽었습니다."
                if not result.units:
                    result.warning = "스캔 PDF에서 텍스트를 찾지 못했습니다."
                    result.status = "partial"
        except ImportError:
            result.status, result.warning = "unsupported", "PDF 추출 모듈이 설치되지 않았습니다."
    elif suffix == ".docx":
        try:
            from docx import Document
            doc = Document(str(path))
            for i, paragraph in enumerate(doc.paragraphs, 1):
                result.add(paragraph.text, f"문단 {i}")
            for t, table in enumerate(doc.tables, 1):
                for r, row in enumerate(table.rows, 1):
                    result.add(" | ".join(cell.text for cell in row.cells), f"표 {t} · 행 {r}")
        except ImportError:
            result.status, result.warning = "unsupported", "Word 추출 모듈이 설치되지 않았습니다."
    elif suffix in {".xlsx", ".xlsm"}:
        try:
            from openpyxl import load_workbook
            book = load_workbook(str(path), read_only=True, data_only=True)
            for sheet in book:
                for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    result.add(" | ".join(str(value) if value is not None else "" for value in row), f"{sheet.title} · {i}행")
            book.close()
        except ImportError:
            result.status, result.warning = "unsupported", "Excel 추출 모듈이 설치되지 않았습니다."
    elif suffix == ".xls":
        try:
            import xlrd
            book = xlrd.open_workbook(str(path), on_demand=True)
            for sheet in book.sheets():
                for i in range(sheet.nrows):
                    result.add(" | ".join(str(value) for value in sheet.row_values(i)), f"{sheet.name} · {i + 1}행")
            book.release_resources()
        except ImportError:
            result.status, result.warning = "unsupported", "구형 XLS 추출 모듈이 설치되지 않았습니다."
    elif suffix == ".pptx":
        try:
            from pptx import Presentation
            for i, slide in enumerate(Presentation(str(path)).slides, 1):
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        result.add(shape.text, f"슬라이드 {i}")
        except ImportError:
            result.status, result.warning = "unsupported", "PowerPoint 추출 모듈이 설치되지 않았습니다."
    elif suffix in {".doc", ".ppt"}:
        if suffix == ".doc" and shutil.which("antiword"):
            try:
                proc = subprocess.run(["antiword", str(path)], capture_output=True, timeout=90)
                if proc.returncode == 0:
                    for i, line in enumerate(decode_text(proc.stdout).splitlines(), 1):
                        result.add(line, f"줄 {i}")
            except subprocess.TimeoutExpired:
                result.warning = "DOC 추출 시간이 초과되었습니다."
        if not result.units:
            converter = shutil.which("soffice") or shutil.which("libreoffice")
            if converter:
                try:
                    with tempfile.TemporaryDirectory() as temp:
                        source = Path(temp) / ("source" + suffix)
                        shutil.copyfile(path, source)
                        target_format = "docx" if suffix == ".doc" else "pptx"
                        proc = subprocess.run([converter, "-env:UserInstallation=file:///" + temp.replace("\\", "/") + "/profile",
                                               "--headless", "--convert-to", target_format, "--outdir", temp, str(source)],
                                              capture_output=True, timeout=120)
                        converted = Path(temp) / ("source." + target_format)
                        if proc.returncode == 0 and converted.is_file():
                            result = extract_file(converted, converted.name)
                except subprocess.TimeoutExpired:
                    result.warning = "변환 시간이 초과되었습니다."
        if not result.units:
            result.status = "unsupported"
            result.warning = result.warning or f"구형 {suffix.upper()} 본문 추출에 실패했습니다. LibreOffice로 DOCX/PPTX로 변환해 다시 올릴 수 있습니다."
    elif suffix == ".hwpx":
        try:
            with zipfile.ZipFile(path) as archive:
                sections = sorted(n for n in archive.namelist() if re.search(r"Contents/section\d+\.xml$", n, re.I))
                for i, section in enumerate(sections, 1):
                    root = ElementTree.fromstring(archive.read(section))
                    for j, paragraph in enumerate(root.iter(), 1):
                        if paragraph.tag.rsplit("}", 1)[-1] == "p":
                            value = "".join(node.text or "" for node in paragraph.iter() if node.tag.rsplit("}", 1)[-1] == "t")
                            result.add(value, f"섹션 {i} · 문단 {j}")
        except (zipfile.BadZipFile, ElementTree.ParseError) as exc:
            result.status, result.warning = "partial", f"HWPX 내용 추출 실패: {exc}"
    elif suffix == ".hwp":
        try:
            import syhwp
            document = syhwp.open(str(path))
            for i, paragraph in enumerate(document.paragraphs, 1):
                result.add(paragraph.text, f"문단 {i}")
            for i, table in enumerate(document.tables, 1):
                result.add(table.to_markdown(), f"표 {i}")
        except ImportError:
            result.warning = "HWP 추출 모듈이 설치되지 않았습니다."
        except Exception as exc:
            result.warning = f"HWP 내용 추출 실패: {str(exc)[:160]}"
        if not result.units:
            tool = shutil.which("hwp5txt")
            if tool:
                try:
                    proc = subprocess.run([tool, str(path)], capture_output=True, timeout=60)
                    for i, line in enumerate(decode_text(proc.stdout).splitlines(), 1):
                        result.add(line, f"줄 {i}")
                except subprocess.TimeoutExpired:
                    result.warning = "HWP 추출 시간이 초과되었습니다."
        if not result.units:
            result.status = "partial"
            result.warning = result.warning or "이 HWP 파일의 내용을 추출하지 못했습니다. 원본은 보관됩니다."
    elif suffix in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}:
        tool = shutil.which("tesseract")
        if tool:
            try:
                proc = subprocess.run([tool, str(path), "stdout", "-l", "kor+eng"], capture_output=True, timeout=90)
                for i, line in enumerate(decode_text(proc.stdout).splitlines(), 1):
                    result.add(line, f"OCR 줄 {i}")
            except subprocess.TimeoutExpired:
                result.warning = "이미지 OCR 시간이 초과되었습니다."
        if not result.units:
            result.status = "partial"
            result.warning = result.warning or "이미지에서 읽을 텍스트가 없거나 OCR을 사용할 수 없습니다."
    else:
        result.status, result.warning = "unsupported", f"{suffix or '알 수 없는'} 형식은 원본만 보관합니다."
    return result


def supported_suffix(name: str) -> bool:
    return Path(name).suffix.lower() in {
        ".txt", ".md", ".json", ".log", ".xml", ".py", ".js", ".ts", ".csv", ".tsv",
        ".html", ".htm", ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".xlsm", ".ppt", ".pptx", ".hwpx", ".hwp",
        ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff",
    }
