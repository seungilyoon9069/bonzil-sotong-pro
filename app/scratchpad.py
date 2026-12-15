"""낙서장(자유 메모) → 업체별 결정업체·재통·상태·메모 자동 분류 파서.

1. Gemini(무료 키 포함) 또는 Claude API 키가 있으면 AI로 문맥을 정리한다.
2. 키가 없거나 호출이 실패하면 한국어 규칙 파서로 즉시(0원) 정리한다.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from . import ai, config
from .util import parse_json_loose

_WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


def _match_client(query: str, clients: list[dict]) -> dict | None:
    q = _norm_key(query)
    if not q:
        return None
    for c in clients:
        if _norm_key(c.get("name")) == q:
            return c
    best = None
    best_score = 0
    for c in clients:
        cn = _norm_key(c.get("name"))
        if not cn:
            continue
        if q in cn or cn in q:
            score = min(len(q), len(cn)) * 10 - abs(len(q) - len(cn))
            if score > best_score:
                best_score = score
                best = c
    return best


def _find_client_in_line(line: str, clients: list[dict]) -> tuple[dict | None, str]:
    """줄 안에서 가장 길게 일치하는 업체명을 찾고, 나머지 텍스트를 돌려준다."""
    nl = _norm_key(line)
    if not nl:
        return None, line
    sorted_clients = sorted(clients, key=lambda c: len(_norm_key(c.get("name"))), reverse=True)
    for c in sorted_clients:
        name = str(c.get("name") or "").strip()
        cn = _norm_key(name)
        if len(cn) < 2:
            continue
        if cn in nl:
            # 공백 포함 원문에서 대략적인 제거
            pat = r"\s*".join(re.escape(ch) for ch in name if not ch.isspace())
            rest = re.sub(pat, " ", line, count=1, flags=re.IGNORECASE).strip()
            return c, rest
    return None, line


def _parse_date(text: str, base: date) -> tuple[date | None, str]:
    s = text
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", s)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return d, (s[:m.start()] + " " + s[m.end():]).strip()
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", s)
    if m:
        try:
            d = date(base.year, int(m.group(1)), int(m.group(2)))
            if d < base - timedelta(days=30):
                d = date(base.year + 1, int(m.group(1)), int(m.group(2)))
            return d, (s[:m.start()] + " " + s[m.end():]).strip()
        except ValueError:
            pass
    m = re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", s)
    if m:
        try:
            d = date(base.year, int(m.group(1)), int(m.group(2)))
            if d < base - timedelta(days=30):
                d = date(base.year + 1, int(m.group(1)), int(m.group(2)))
            return d, (s[:m.start()] + " " + s[m.end():]).strip()
        except ValueError:
            pass
    for kw, delta in (("오늘", 0), ("내일", 1), ("모레", 2), ("글피", 3)):
        if kw in s:
            return base + timedelta(days=delta), s.replace(kw, " ", 1).strip()
    m = re.search(r"(다음\s*주\s*)?([월화수목금토일])요일", s)
    if m:
        target = _WEEKDAYS[m.group(2)]
        diff = (target - base.weekday()) % 7
        if m.group(1):
            diff += 7
        elif diff == 0:
            diff = 7
        return base + timedelta(days=diff), (s[:m.start()] + " " + s[m.end():]).strip()
    return None, s


def _parse_time(text: str) -> tuple[str | None, str]:
    s = text
    m = re.search(r"(오전|오후|저녁|밤|낮)?\s*(\d{1,2})\s*시\s*(?:(\d{1,2})\s*분|반)?", s)
    if m:
        ampm = m.group(1) or ""
        h = int(m.group(2))
        mm = 30 if "반" in m.group(0) else int(m.group(3) or 0)
        if ampm in ("오후", "저녁", "밤") and 1 <= h < 12:
            h += 12
        elif ampm == "오전" and h == 12:
            h = 0
        elif not ampm and 1 <= h <= 7:
            h += 12
        if 0 <= h <= 23 and 0 <= mm <= 59:
            return f"{h:02d}:{mm:02d}", (s[:m.start()] + " " + s[m.end():]).strip()
    m = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", s)
    if m:
        h, mm = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mm <= 59:
            return f"{h:02d}:{mm:02d}", (s[:m.start()] + " " + s[m.end():]).strip()
    return None, s


def _format_recall_status(day: date | None, hhmm: str | None, base: date) -> tuple[str, str]:
    if not day and not hhmm:
        return "다시통화", ""
    d = day or base
    t = hhmm or "10:00"
    if d == base:
        prefix = "오늘"
    elif d == base + timedelta(days=1):
        prefix = "내일"
    else:
        prefix = d.isoformat()
    return f"{prefix} {t} 재통 예정", d.isoformat()


def _parse_line_rule(line: str, clients: list[dict], base: date) -> dict | None:
    raw = line.strip()
    if not raw:
        return None
    client, rest = _find_client_in_line(raw, clients)
    guess_name = client["name"] if client else ""
    if not client:
        # 첫 토큰을 업체명 후보로 추측
        parts = re.split(r"[\s,:/·\-]+", raw, maxsplit=1)
        if parts and parts[0]:
            guess_name = parts[0]
            client = _match_client(guess_name, clients)
            if client:
                guess_name = client["name"]
            rest = parts[1] if len(parts) > 1 else ""

    status = ""
    calendar_day = ""
    work = rest

    if re.search(r"결정\s*업체\s*해제|결정\s*해제|결제\s*(?:완료|받음|됨)|부러짐|부러졌|결정\s*취소", work):
        status = "결정업체 해제"
        work = re.sub(r"결정\s*업체\s*해제|결정\s*해제|결정\s*취소", " ", work).strip()
    elif re.search(r"결정\s*업체|결정확정|계약\s*확정", work):
        status = "결정업체 등록"
        work = re.sub(r"결정\s*업체(?:\s*등록)?|결정확정|계약\s*확정", " ", work).strip()
    elif re.search(r"재통|다시\s*통화|콜백", work):
        d, work2 = _parse_date(work, base)
        t, work3 = _parse_time(work2)
        status, calendar_day = _format_recall_status(d, t, base)
        work = re.sub(r"재통(?:\s*예정|\s*잡기|\s*요청)?|다시\s*통화|콜백", " ", work3).strip()
    elif re.search(r"전화\s*돌림|돌림", work):
        status = "전화돌림"
        work = re.sub(r"전화\s*돌림|돌림", " ", work).strip()
    elif re.search(r"소통\s*완료|통화\s*완료", work):
        status = "소통완료"
        work = re.sub(r"소통\s*완료|통화\s*완료", " ", work).strip()
    elif re.search(r"부재|안\s*받", work):
        status = "부재"
        work = re.sub(r"부재중?|안\s*받음?", " ", work).strip()
    elif re.search(r"넘기기|패스", work):
        status = "넘기기"
        work = re.sub(r"넘기기|패스", " ", work).strip()

    memo_text = re.sub(r"\s+", " ", work).strip(" ,·/-")
    if not status and not memo_text:
        return None
    return {
        "raw": raw,
        "clientName": guess_name,
        "matched": bool(client),
        "client": client or None,
        "status": status,
        "calendarDay": calendar_day,
        "memo": memo_text,
    }


def _parse_with_ai(text: str, clients: list[dict], base: date) -> list[dict] | None:
    has_gem = bool(ai._gemini_key())
    has_cla = bool(config.get("ANTHROPIC_API_KEY").strip())
    if not has_gem and not has_cla:
        return None
    names = [str(c.get("name") or "").strip() for c in clients if c.get("name")][:350]
    prompt = f"""너는 숙박업 마케팅 회사의 영업 비서다.
사용자가 낙서장에 자유롭게 적어 둔 통화·업무 메모를 업체별 기록 항목으로 정리한다.
오늘 날짜는 {base.isoformat()} ({["월","화","수","목","금","토","일"][base.weekday()]}요일)이다.

[등록된 업체 목록 일부]
{", ".join(names)}

[규칙]
1. 낙서장 내용을 건별로 쪼개 JSON 배열로만 답하라. 설명·마크다운 코드블록 외 다른 말 금지.
2. 각 항목 필드:
   - "raw": 원문 해당 구절
   - "clientName": 가장 알맞은 업체명 (목록에 있으면 목록 이름 그대로, 없으면 적은 이름)
   - "action": 아래 중 하나
     * "decision": 결정업체 등록
     * "decision_off": 결정업체 해제
     * "recall": 재통 예약 (날짜·시간이 있으면 recallDate="YYYY-MM-DD", recallTime="HH:MM")
     * "absent": 부재
     * "divert": 전화돌림
     * "done": 소통완료
     * "need": 다시통화 (시간 미정)
     * "skip": 넘기기
     * "memo": 상태 변경 없이 메모만 남김
   - "recallDate": "YYYY-MM-DD" 또는 ""
   - "recallTime": "HH:MM" (24시간) 또는 ""
   - "memo": 추가로 남길 메모(없으면 "")

[낙서장 원문]
{text}
"""
    try:
        raw_out = ai.gemini(prompt, temperature=0.1, max_tokens=4000) if has_gem else ai.claude(prompt, temperature=0.1, max_tokens=4000)
        parsed = parse_json_loose(raw_out)
        if not isinstance(parsed, list):
            return None
        out = []
        for row in parsed:
            if not isinstance(row, dict):
                continue
            cname = str(row.get("clientName") or "").strip()
            client = _match_client(cname, clients)
            act = str(row.get("action") or "memo").strip()
            status = ""
            cal_day = ""
            if act == "decision":
                status = "결정업체 등록"
            elif act == "decision_off":
                status = "결정업체 해제"
            elif act == "recall":
                rdate_s = str(row.get("recallDate") or "").strip()
                rtime_s = str(row.get("recallTime") or "").strip()
                rdate = None
                if rdate_s:
                    try:
                        rdate = date.fromisoformat(rdate_s[:10])
                    except ValueError:
                        rdate = None
                status, cal_day = _format_recall_status(rdate, rtime_s or None, base)
            elif act == "absent":
                status = "부재"
            elif act == "divert":
                status = "전화돌림"
            elif act == "done":
                status = "소통완료"
            elif act == "need":
                status = "다시통화"
            elif act == "skip":
                status = "넘기기"
            memo_txt = str(row.get("memo") or "").strip()
            if not status and not memo_txt:
                continue
            out.append({
                "raw": str(row.get("raw") or "").strip(),
                "clientName": client["name"] if client else cname,
                "matched": bool(client),
                "client": client or None,
                "status": status,
                "calendarDay": cal_day,
                "memo": memo_txt,
            })
        return out if out else None
    except Exception:
        return None


def parse_scratchpad(text: str, clients: list[dict], today: str = "") -> dict:
    src = str(text or "").strip()
    if not src:
        return {"items": [], "mode": "empty"}
    try:
        base = date.fromisoformat(today[:10]) if today else date.today()
    except ValueError:
        base = date.today()

    ai_items = _parse_with_ai(src, clients, base)
    if ai_items is not None:
        return {"items": ai_items, "mode": "ai"}

    items = []
    for line in src.splitlines():
        item = _parse_line_rule(line, clients, base)
        if item:
            items.append(item)
    return {"items": items, "mode": "rule"}
