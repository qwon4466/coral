"""Deterministic text counts and evidence-backed document relationships."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter


STOP = {
    "그리고", "그러나", "하지만", "또는", "또한", "대한", "관련", "위한", "에서", "으로", "에게",
    "있다", "있는", "한다", "하는", "했다", "합니다", "것은", "것이", "것을", "그것", "이것",
    "및", "등", "수", "때", "더", "것", "자료", "내용", "문서", "the", "and", "for", "with",
    "that", "this", "from", "are", "was", "were", "has", "have", "into", "your", "you",
}
PARTICLES = ("으로부터", "에게서", "에서는", "에서도", "으로", "에서", "에게", "까지", "부터", "처럼", "보다", "하고", "과", "와", "의", "은", "는", "이", "가", "을", "를", "에", "도", "만", "로")
_KIWI = None
_KIWI_FAILED = False


def _kiwi():
    global _KIWI, _KIWI_FAILED
    if _KIWI is None and not _KIWI_FAILED:
        try:
            from kiwipiepy import Kiwi
            _KIWI = Kiwi()
        except (ImportError, OSError):
            _KIWI_FAILED = True
    return _KIWI


def _valid(value: str) -> bool:
    return len(value) >= 2 and value not in STOP and not value.isdigit()


def _text_chunks(text: str, limit: int = 50000):
    """Avoid splitting ordinary words at the morphological analyzer's input boundary."""
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            boundary = max(text.rfind(' ', start, end), text.rfind('\n', start, end), text.rfind('\t', start, end))
            if boundary > start:
                end = boundary + 1
        yield text[start:end]
        start = end


def word_counts(content: str) -> dict:
    """Count actual occurrences in the entire extracted text, never model output."""
    normalized = unicodedata.normalize("NFKC", content or "")
    counts: Counter[str] = Counter()
    total_words = 0
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)*", normalized):
        word = word.casefold().replace("_", "-")
        if word.endswith("'s"):
            word = word[:-2]
        if _valid(word):
            counts[word] += 1
            total_words += 1
    kiwi = _kiwi()
    if kiwi:
        for chunk in _text_chunks(normalized):
            previous = None
            for token in kiwi.tokenize(chunk):
                word = unicodedata.normalize("NFKC", token.form).strip()
                if not token.tag.startswith("NN") or not re.fullmatch(r"[가-힣]{2,}", word) or not _valid(word):
                    previous = None
                    continue
                counts[word] += 1
                total_words += 1
                if previous and token.start == previous[1]:
                    compound = previous[0] + word
                    if len(compound) <= 24 and _valid(compound):
                        counts[compound] += 1
                previous = (word, token.start + token.len)
        engine = "kiwipiepy"
    else:
        for raw in re.findall(r"[가-힣]{2,}", normalized):
            word = raw
            for suffix in PARTICLES:
                if word.endswith(suffix) and len(word) - len(suffix) >= 2:
                    word = word[:-len(suffix)]
                    break
            if _valid(word):
                counts[word] += 1
                total_words += 1
        engine = "regex-fallback"
    return {"top": [{"word": word, "count": count} for word, count in counts.most_common(10)],
            "all": dict(counts.most_common(250)), "engine": engine, "total_words": total_words,
            "count_version": 2}


def _weights(document: dict) -> dict[str, float]:
    weights: dict[str, float] = {}
    for word, count in document.get("words", {}).items():
        if _valid(word):
            weights[word] = min(math.log1p(count), 4.0)
    for field, boost in (("tags", 3.0), ("main_topic", 2.0)):
        values = document.get(field, []) if field == "tags" else [document.get(field, "")]
        for value in values:
            for part in re.findall(r"[가-힣A-Za-z0-9]{2,}", value.casefold()):
                if _valid(part):
                    weights[part] = max(weights.get(part, 0), boost)
    return weights


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    shared = a.keys() & b.keys()
    numerator = sum(a[word] * b[word] for word in shared)
    denominator = math.sqrt(sum(x*x for x in a.values()) * sum(x*x for x in b.values()))
    return numerator / denominator if denominator else 0.0


def relation(a: dict, b: dict) -> dict | None:
    """Combine evidence from content words, tags, summary topic and optional embeddings."""
    if a["id"] == b["id"]:
        return None
    left, right = _weights(a), _weights(b)
    common = sorted(left.keys() & right.keys(), key=lambda key: -(left[key] + right[key]))[:5]
    lexical = _cosine(left, right)
    vector_score = 0.0
    if a.get("embedding_model") and a.get("embedding_model") == b.get("embedding_model"):
        va, vb = a.get("embedding") or [], b.get("embedding") or []
        if len(va) == len(vb) and va:
            vector_score = max(0.0, _cosine(dict(enumerate(va)), dict(enumerate(vb))))
    score = max(lexical, 0.65 * lexical + 0.35 * vector_score) if vector_score else lexical
    if not common and vector_score < 0.72:
        return None
    if score < (0.28 if vector_score else 0.32):
        return None
    reason = ("공통 키워드: " + ", ".join(common[:3])) if common else "본문 의미가 유사합니다"
    if vector_score >= 0.72:
        reason += " · 의미 유사도 확인"
    return {"score": round(min(score, 1.0), 3), "common": common,
            "reason": reason, "method": "embedding+terms" if vector_score else "terms"}
