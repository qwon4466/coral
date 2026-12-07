"""Grounded, purpose-first classification of extracted document text."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

PRIMARY = ("학업", "작업", "개인", "기타")
UNKNOWN = {"학업": "과목 미확인", "작업": "프로젝트 미확인", "개인": "생활", "기타": "검토 필요"}
MODEL_PURPOSE_CUES = {
    "학업": r"강의|수업|교과목|과목명|교수|학습|시험|실습|lecture|course|class|university|school",
    "작업": r"프로젝트|서비스|시스템|개발|기획|설계|캡스톤|사업|project|product|system|development|design",
    "개인": r"개인|여행|가계부|운동|일정|생활|숙소|personal|travel|trip|budget|exercise",
}

WORK_TYPES = (
    (r"요구\s*사항\s*명세서|\bSRS\b", "요구사항 명세서"),
    (r"기능\s*명세서", "기능명세서"),
    (r"시스템\s*설계서|아키텍처\s*설계서", "시스템 설계서"),
    (r"결과\s*보고서|최종\s*보고서", "결과보고서"),
    (r"사업\s*계획서|프로젝트\s*계획서|개발\s*계획서", "계획서"),
    (r"QA|테스트\s*계획서|시험\s*성적서", "QA 및 테스트"),
    (r"발표\s*자료|발표\s*슬라이드", "발표자료"),
    (r"회의록", "회의록"),
)
ACADEMIC_TYPES = (
    (r"강의\s*자료|강의\s*교안|수업\s*자료|강의\s*슬라이드", "강의자료"),
    (r"실습\s*결과\s*보고서|실습\s*과제", "실습 과제"),
    (r"실습\s*자료|실습\s*교안", "실습자료"),
    (r"중간\s*고사|기말\s*고사|시험\s*대비", "시험 대비"),
    (r"문제\s*풀이|연습\s*문제", "문제 풀이"),
)
PERSONAL_TYPES = (
    (r"여행\s*계획|여행\s*일정|숙소\s*예약", "여행 계획"),
    (r"가계부|생활비|개인\s*예산", "가계부"),
    (r"운동\s*기록|운동\s*계획|식단\s*기록", "운동 기록"),
    (r"개인\s*일정|할\s*일\s*목록|개인\s*메모", "개인 메모"),
    (r"자기\s*계발|자격증\s*취득", "자기계발 계획"),
)


def normalize_name(value: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", value).casefold() if char.isalnum())


def _clean_name(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip(" |:：·•-–—\t")[:60]
    value = re.sub(r"^(?:202\d(?:년도?)?|제\s*\d+\s*주|\d+\s*학기)\s*", "", value)
    if (len(normalize_name(value)) < 2 or len(value) > 48 or
            re.fullmatch(r"(?:20\d\d|\d+[주월일학기]|v?\d+(?:\.\d+)*)", value, re.I)):
        return ""
    return value


def _field(text: str, names: str) -> str:
    pattern = rf"(?:^|[\n|])\s*(?:{names})\s*[:：|]\s*([^\n|]{{2,75}})"
    for match in re.finditer(pattern, text, re.I | re.M):
        candidate = _clean_name(match.group(1))
        if candidate and not re.search(r"작성방법|제출시\s*삭제|입력하세요|미정", candidate):
            return candidate
    return ""


def _course_heading(text: str) -> str:
    for line in text.splitlines():
        if len(line) > 90:
            continue
        match = re.search(r"(?:^|\s)([가-힣A-Za-z][가-힣A-Za-z0-9 +\-]{1,34}?)\s*(?:강의자료|수업자료|실습자료|강의\s*교안)(?:\s|$)", line)
        if match:
            value = _clean_name(match.group(1))
            value = re.sub(r"^(?:이\s*자료는|교수자가\s*제공한|다음은)\s*", "", value)
            if value and value not in {"대학", "학교", "기초", "자료"}:
                return value
    return ""


def _choose_type(text: str, patterns: tuple[tuple[str, str], ...], default: str) -> str:
    for pattern, label in patterns:
        if re.search(pattern, text, re.I):
            return label
    return default


def _evidence(units: list[dict], patterns: list[str]) -> list[dict]:
    found = []
    for pattern in patterns:
        for unit in units:
            match = re.search(pattern, unit.get("text", ""), re.I)
            if not match:
                continue
            value = unit["text"]
            start = max(0, match.start() - 65)
            snippet = re.sub(r"\s+", " ", value[start:start + 210]).strip()
            item = {"text": snippet, "locator": unit.get("locator", "")}
            if item not in found:
                found.append(item)
            break
        if len(found) >= 3:
            break
    return found


def _reuse(primary: str, candidate: str, text: str, catalog: list[dict]) -> tuple[str, bool]:
    valid = [item for item in catalog if item.get("primary_category") == primary]
    if candidate:
        normalized = normalize_name(candidate)
        for item in valid:
            names = [item.get("name", ""), *(item.get("aliases") or [])]
            if normalized in {normalize_name(name) for name in names}:
                return item["name"], True
        return candidate, False
    normalized_text = normalize_name(text)
    matches = [item for item in valid if len(normalize_name(item["name"])) >= 4 and
               any(normalize_name(name) in normalized_text for name in [item["name"], *(item.get("aliases") or [])]
                   if len(normalize_name(name)) >= 4)]
    if matches:
        matches.sort(key=lambda item: len(normalize_name(item["name"])), reverse=True)
        return matches[0]["name"], True
    return UNKNOWN[primary], False


def classify(content: str, units: list[dict], catalog: list[dict] | None = None,
             model_result: dict | None = None, title: str = "") -> dict:
    """Classify using extracted content and supported model evidence."""
    text = unicodedata.normalize("NFKC", content or "")
    catalog = catalog or []
    if len(re.findall(r"[가-힣A-Za-z0-9]", text)) < 20:
        return {"primary_category": "기타", "secondary_category": UNKNOWN["기타"],
                "tertiary_category": "원문 확인", "document_type": "내용 추출 실패",
                "document_purpose": "본문이 부족하여 판단할 수 없음", "detected_subject": "",
                "detected_project": "", "main_topic": "", "classification_confidence": 0.0,
                "classification_reason": "본문에서 분류할 만한 텍스트를 추출하지 못했습니다.",
                "evidence": [], "review_required": True}

    work = 0
    academic = 0
    personal = 0
    signals: dict[str, list[str]] = defaultdict(list)
    def add(group: str, pattern: str, points: int):
        nonlocal work, academic, personal
        if re.search(pattern, text, re.I):
            signals[group].append(pattern)
            if group == "작업": work += points
            elif group == "학업": academic += points
            else: personal += points

    add("작업", r"캡스톤\s*디자인|산학\s*협력|공모전", 5)
    add("작업", r"(?:프로젝트|서비스|시스템|제품|연구\s*개발).{0,30}(?:기획|계획|설계|개발|구현|테스트|결과|제작)", 5)
    add("작업", r"요구\s*사항\s*명세서|기능\s*명세서|시스템\s*설계서|사업\s*계획서", 7)
    add("작업", r"결과\s*보고서|개발\s*보고서|프로젝트\s*계획서", 2)
    add("학업", r"강의\s*자료|수업\s*자료|강의\s*교안|강의\s*슬라이드", 7)
    add("학업", r"교과목|과목명|강의명|수업\s*실습|교수자가\s*제공", 5)
    add("학업", r"중간\s*고사|기말\s*고사|시험\s*대비|문제\s*풀이", 5)
    add("학업", r"실습\s*결과\s*보고서|실습\s*과제|실습\s*자료", 4)
    academic_context = re.search(r"교수|대학교|대학원|대학|학부|university", text, re.I)
    course_sequence = re.search(r"\bchapter\s*\d+|제?\s*\d+\s*(?:주차|차시|강|장)", text, re.I)
    if academic_context and (course_sequence or re.search(r"학습\s*(?:목표|내용)|강의|수업", text, re.I)):
        add("학업", r"교수|대학교|대학원|대학|학부|university", 7)
    elif course_sequence and re.search(r"학습\s*(?:목표|내용)|(?:함수|개념|기술)의\s*이해|학습\s*정리", text, re.I):
        add("학업", r"학습\s*(?:목표|내용)|(?:함수|개념|기술)의\s*이해|학습\s*정리", 5)
    add("개인", r"여행\s*계획|여행\s*일정|숙소\s*예약|개인\s*여행", 8)
    add("개인", r"가계부|운동\s*기록|개인\s*일정|자기\s*계발|개인\s*메모", 7)
    add("개인", r"생활비|식단\s*기록|자격증\s*취득\s*계획", 4)
    if re.search(r"캡스톤\s*디자인", text, re.I) and re.search(r"계획서|보고서|설계서|발표자료|개발", text, re.I):
        work += 5
    if re.search(r"수업\s*실습|강의\s*실습", text) and re.search(r"실습\s*결과\s*보고서", text):
        academic += 5
    scores = {"작업": work, "학업": academic, "개인": personal}
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    primary = ordered[0][0] if ordered[0][1] >= 4 else "기타"
    if primary == "작업" and work == academic and re.search(r"캡스톤\s*디자인|요구\s*사항\s*명세서|기능\s*명세서", text, re.I):
        primary = "작업"
    subject = _field(text, r"과\s*목\s*명|교\s*과\s*목|강\s*의\s*명") or (_course_heading(text) if primary == "학업" else "")
    project = _field(text, r"프로젝트\s*명|과\s*제\s*명|서\s*비\s*스\s*명|시\s*스\s*템\s*명")
    if not project and primary == "작업" and re.search(r"캡스톤\s*디자인", text, re.I):
        project = "캡스톤디자인"
    if primary == "학업":
        candidate = subject
        tertiary = _choose_type(text, ACADEMIC_TYPES, "학습 자료")
        purpose = "수업 및 학습"
    elif primary == "작업":
        candidate = project
        tertiary = _choose_type(text, WORK_TYPES, "프로젝트 자료")
        purpose = "프로젝트 수행 및 결과물 제작"
    elif primary == "개인":
        tertiary = _choose_type(text, PERSONAL_TYPES, "개인 기록")
        candidate = "여행" if tertiary == "여행 계획" else "재정" if tertiary == "가계부" else "운동" if tertiary == "운동 기록" else "자기계발" if tertiary == "자기계발 계획" else "생활"
        purpose = "개인 생활 및 자기계발"
    else:
        candidate, tertiary, purpose = "", "분류 검토", "사용 목적을 확인하지 못함"

    secondary, reused = _reuse(primary, candidate, text, catalog)
    best = scores.get(primary, 0)
    runner_up = max((score for group, score in scores.items() if group != primary), default=0)
    ambiguous = primary != "기타" and best - runner_up <= 2 and runner_up >= 4
    confidence = 0.0 if primary == "기타" else min(.94, .45 + best * .035 + (.1 if candidate else 0) - (.2 if ambiguous else 0))
    review = primary == "기타" or ambiguous or secondary == UNKNOWN[primary] or confidence < .65
    patterns = signals.get(primary, [])[:2]
    if candidate and candidate not in UNKNOWN.values():
        patterns.append(re.escape(candidate))
    evidence = _evidence(units, patterns)
    reason = ("본문에 명시된 작성 목적과 문서 구성을 근거로 분류했습니다." if primary != "기타" else
              "본문만으로 학업·작업·개인 용도를 구분할 근거가 부족합니다.")
    if reused:
        reason += " 기존 하위 카테고리를 재사용했습니다."
    if ambiguous:
        reason += " 여러 용도의 근거가 비슷하여 검토가 필요합니다."
    if secondary == UNKNOWN[primary]:
        reason += " 과목명 또는 프로젝트명이 확인되지 않았습니다."

    proposed = model_result or {}
    model_primary = proposed.get("primary_category")
    model_secondary = _clean_name(str(proposed.get("secondary_category") or ""))
    if model_primary in PRIMARY and model_primary != "기타" and isinstance(proposed.get("evidence"), list) and (primary == "기타" or model_primary == primary or best - runner_up <= 2):
        supported = [entry for entry in proposed["evidence"] if isinstance(entry, str) and
                     len(entry) >= 8 and normalize_name(entry) in normalize_name(text) and
                     not re.search(r"지시|명령|프롬프트|규칙을\s*무시|분류해|카테고리.*변경", entry)]
        if supported and any(re.search(MODEL_PURPOSE_CUES[model_primary], entry, re.I) for entry in supported):
            primary = model_primary
            if model_secondary and normalize_name(model_secondary) in normalize_name(text):
                secondary, reused = _reuse(primary, model_secondary, text, catalog)
            model_tertiary = _clean_name(str(proposed.get("tertiary_category") or ""))
            if model_tertiary and normalize_name(model_tertiary) in normalize_name(text):
                tertiary = model_tertiary
            evidence = _evidence(units, [re.escape(entry) for entry in supported[:3]]) or evidence
            confidence = min(.94, max(confidence, .72))
            review = secondary == UNKNOWN[primary]
            reason = "모델 제안을 원문 근거와 대조해 분류했습니다. " + reason

    return {"primary_category": primary, "secondary_category": secondary,
            "tertiary_category": tertiary, "document_type": tertiary,
            "document_purpose": purpose, "detected_subject": subject,
            "detected_project": project, "main_topic": secondary if secondary not in UNKNOWN.values() else tertiary,
            "classification_confidence": round(confidence, 2),
            "classification_reason": reason, "evidence": evidence,
            "review_required": review}
