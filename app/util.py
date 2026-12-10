"""공통 도구: 슬러그, 시간, JSON 추출, HTML 안전 처리."""
from __future__ import annotations

import datetime as _dt
import json
import re
import unicodedata

KST = _dt.timezone(_dt.timedelta(hours=9))


def now() -> _dt.datetime:
    return _dt.datetime.now(KST)


def stamp() -> str:
    return now().strftime("%Y-%m-%d %H:%M:%S")


def date_ko(d: _dt.datetime | None = None) -> str:
    d = d or now()
    return f"{d.year}년 {d.month}월 {d.day}일"


def date_short(d: _dt.datetime | None = None) -> str:
    d = d or now()
    return f"{d.year}.{d.month:02d}.{d.day:02d}"


def date_label(d: _dt.datetime | None = None) -> str:
    d = d or now()
    ampm = "오전" if d.hour < 12 else "오후"
    h = d.hour % 12 or 12
    return f"{date_ko(d)} {ampm} {h}시 {d.minute:02d}분"


def slug(name: str, fallback: str = "진단대상") -> str:
    """윈도우에서도 안전한 폴더 이름. 한글은 그대로 둔다."""
    s = unicodedata.normalize("NFC", (name or "").strip())
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return (s or fallback)[:60]


def safe_filename(name: str, fallback: str = "file") -> str:
    s = slug(name, fallback)
    return s.replace(" ", "_")


def extract_json_object(text: str, start: int = 0) -> str | None:
    """문자열 안의 첫 JSON 오브젝트를 중괄호 짝으로 잘라 낸다."""
    depth = 0
    in_str = False
    esc = False
    begun = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            depth += 1
            begun = True
        elif c == "}":
            if begun:
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
    return None


def parse_json_loose(text: str) -> dict:
    """AI 응답에서 JSON을 최대한 건져 낸다. 실패하면 ValueError."""
    if not text or not text.strip():
        raise ValueError("빈 응답입니다.")
    raw = text.strip()
    # ```json ... ``` 울타리 제거
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # 첫 { 부터 짝 맞춰 자르기
    i = raw.find("{")
    while i >= 0:
        chunk = extract_json_object(raw, i)
        if chunk:
            try:
                obj = json.loads(chunk)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                pass
        i = raw.find("{", i + 1)
    raise ValueError("응답에서 JSON을 찾지 못했습니다. AI가 JSON만 출력했는지 확인해 주세요.")


def strip_tags(html: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", html or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"[ \t]+", " ", s).strip()


PHONE_RE = re.compile(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}")


def redact_phones(text: str) -> tuple[str, bool]:
    """개인 휴대폰 번호를 저장하지 않는다. (가린 글, 발견 여부)"""
    s = text or ""
    found = bool(PHONE_RE.search(s))
    return PHONE_RE.sub("010-****-****", s), found


def clamp(text: str, limit: int) -> str:
    """문장 경계에서 자른다. 리포트 한 쪽을 넘치지 않게 하는 안전장치."""
    s = (text or "").strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in ("다. ", "요. ", ". ", "! ", "? "):
        p = cut.rfind(sep)
        if p > limit * 0.55:
            return cut[: p + len(sep)].strip()
    return cut.rstrip() + "…"


def fmt_int(v, default: str = "—") -> str:
    try:
        return f"{int(float(str(v).replace(',', ''))):,}"
    except Exception:
        return default


def to_int(v, default: int = 0) -> int:
    try:
        return int(float(str(v).replace(",", "")))
    except Exception:
        return default


def pct(part: int, whole: int) -> int:
    try:
        return max(0, min(100, round(part / whole * 100)))
    except Exception:
        return 0


_LODGING_WORDS = (
    "펜션", "풀빌라", "캠핑", "글램핑", "민박", "게스트하우스",
    "모텔", "호텔", "리조트", "스테이", "한옥", "숙박", "콘도", "호스텔",
)


def is_lodging(place: dict | None) -> bool:
    """숙박업 계열인지 판별한다(펜션·풀빌라·캠핑·민박·호텔 등)."""
    p = place or {}
    bt = str(p.get("business_type") or "").lower()
    if bt in ("accommodation", "pension"):
        return True
    cat = str(p.get("category") or "")
    return any(w in cat for w in _LODGING_WORDS)


def search_category(place: dict | None) -> str:
    """키워드 검색에 쓸 대표 업종명. 민박은 펜션, 일반 업종은 첫 카테고리를 돌려준다."""
    p = place or {}
    cat = str(p.get("category") or "").strip()
    if is_lodging(p):
        if not cat:
            return "펜션"
        return "펜션" if "민박" in cat else cat.split(",")[0].strip()
    return cat.split(",")[0].strip() if cat else "업체"
