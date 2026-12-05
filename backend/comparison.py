"""Evidence-backed, deterministic comparisons of extracted document passages.

Scores are similarities within an explicitly selected corpus, not a claim that a
fact is globally new or that a contradiction is an error. No model-generated
percentages are used here.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from difflib import SequenceMatcher

VERSION = "passages-v1"
MIN_CHARS = 24
MAX_PASSAGES = 320
TOKEN = re.compile(r"[가-힣A-Za-z0-9]+")
NUMBER = re.compile(r"(?<![\w])\d+(?:[.,]\d+)*(?:%|원|명|개|GB|MB|ms)?", re.I)


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").casefold()
    return re.sub(r"\s+", " ", value).strip()


def fingerprint(value: str) -> str:
    return hashlib.sha256(normalize(value).encode("utf-8")).hexdigest()


def passages(units: list[dict], *, limit: int = MAX_PASSAGES) -> list[dict]:
    result = []
    for unit in units:
        source = re.split(r"\n\s*\n", unit.get("text") or "")
        for paragraph in source:
            paragraph = paragraph.strip()
            if len(normalize(paragraph)) < MIN_CHARS:
                continue
            # Keep the original words and locator together for review.
            for offset in range(0, len(paragraph), 900):
                text = paragraph[offset:offset + 900].strip()
                if len(normalize(text)) >= MIN_CHARS:
                    result.append({"text": text, "locator": unit.get("locator") or "원문"})
                if len(result) >= limit:
                    return result
    return result


def similarity(left: str, right: str) -> float:
    a, b = normalize(left), normalize(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    words_a, words_b = set(TOKEN.findall(a)), set(TOKEN.findall(b))
    lexical = len(words_a & words_b) / len(words_a | words_b) if words_a | words_b else 0.0
    if lexical < 0.18:
        return lexical
    return max(lexical, .65 * SequenceMatcher(None, a[:900], b[:900]).ratio() + .35 * lexical)


def compare_passages(current: list[dict], sources: list[dict]) -> dict:
    """Give every source passage exactly one evidence-backed classification."""
    source_passages = [(source["id"], item) for source in sources
                       for item in passages(source.get("units") or [])]
    items = []
    for passage in current:
        if not source_passages:
            items.append({"kind": "baseline", "text": passage["text"], "locator": passage["locator"],
                          "reason": "비교할 기존 본문이 없어 기준 자료로 저장했습니다."})
            continue
        source_id, best = max(source_passages, key=lambda pair: similarity(passage["text"], pair[1]["text"]))
        score = similarity(passage["text"], best["text"])
        left_numbers, right_numbers = set(NUMBER.findall(normalize(passage["text"]))), set(NUMBER.findall(normalize(best["text"])))
        if score >= .86:
            kind, reason = "duplicate", "비교 원문의 표현과 내용이 매우 유사합니다."
        elif score >= .5 and left_numbers and right_numbers and left_numbers != right_numbers:
            kind, reason = "potential_conflict", "유사한 문맥의 수치가 달라 작성 시기와 적용 조건을 검토해야 합니다."
        elif score >= .42:
            kind, reason = "supplement", "기존 주제와 연결되며 추가 설명이나 세부 내용이 있습니다."
        elif score < .2:
            kind, reason = "new", "선택된 비교 자료에서 유사한 내용이 확인되지 않았습니다."
        else:
            kind, reason = "unknown", "유사성은 있지만 근거가 부족해 분류를 보류했습니다."
        items.append({"kind": kind, "text": passage["text"], "locator": passage["locator"],
                      "source_id": source_id, "source_locator": best["locator"],
                      "source_text": best["text"][:400], "similarity": round(score, 3), "reason": reason})
    total = len(items)
    counts = {key: sum(item["kind"] == key for item in items)
              for key in ("new", "duplicate", "supplement", "potential_conflict", "unknown", "baseline")}
    return {"algorithm": VERSION, "status": "ready" if total and source_passages else "baseline" if total else "unavailable",
            "total_units": total, "compared_documents": len(sources), "counts": counts,
            "rates": {key: round(counts[key] / total, 4) if total and source_passages else None
                      for key in ("new", "duplicate", "supplement", "potential_conflict", "unknown")},
            "items": items}
