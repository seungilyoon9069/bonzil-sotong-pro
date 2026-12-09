"""원본 메모(.txt) → 업체 목록(서버 쪽 가벼운 해석).

화면(analyze.js)의 정식 파서를 대신하지 않는다. 브리핑·알림처럼 서버가
'업체명·주소·최근 기록'만 있으면 되는 일에 쓴다. 문법이 애매한 줄은 버린다.

주소 줄은 화면 파서(analyze.js)와 같은 범위를 받는다.
  *업체 주소 : 강원 홍천군 …
  ▶ 업체주소 · 경기 가평군 …
  • 주소: 제주 제주시 …
  **매장 주소 - 부산 해운대구 …
  주소 강원 춘천시 …            (콜론 없이 띄어쓰기만)
"""
from __future__ import annotations

import re

# 줄 머리에 붙는 장식(별표 여러 개·화살표·점·붙임표 등)
MARK = r"[\s*＊★☆▶▷►▸•·●○■□◆◇※\-–—]"
CLIENT_LINE = re.compile(rf"^{MARK}*업체명(?:\s*\(상호\))?\s*[:：]\s*(.+)$")
ADDRESS_LINE = re.compile(
    rf"^{MARK}*(?:(?:업체|매장|숙소|펜션)\s*)?주소\s*(?:[:：·|]|[-–—]\s|\s)\s*(.+)$")
STAMP = re.compile(r"^\s*(?:오전|오후)\s*\d{1,2}:\d{2}\s+(20\d{2})[./-](\d{1,2})[./-](\d{1,2})\s*(.*)$")

# 주소로 보기 어려운 값(안내 문구 등)은 버린다
_NOT_ADDRESS = re.compile(r"^(?:확인|입력|없음|미기재|모름|비움|추후|추가|변경)\b")
_REGION_HINT = re.compile(
    r"(특별시|광역시|특별자치시|특별자치도|도|시|군|구|읍|면|동|로|길|리)(?:\s|$|\d)")


def _val(match: str) -> str:
    return (match or "").strip()


def _address(value: str) -> str:
    """주소 줄의 값을 다듬는다. 주소 같지 않으면 빈 문자열."""
    text = re.sub(r"\s+", " ", (value or "").strip()).strip(" -–—·|")
    if not text or _NOT_ADDRESS.match(text):
        return ""
    if len(text) < 4:
        return ""
    # 지역 이름(시·군·구·로·길…)이나 번지 숫자가 보여야 주소로 본다.
    if not (_REGION_HINT.search(text) or re.search(r"\d", text)):
        return ""
    return text


def parse(text: str) -> list[dict]:
    clients: list[dict] = []
    cur: dict | None = None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = CLIENT_LINE.match(line)
        if m:
            if cur:
                clients.append(cur)
            name = (re.match(r"^\(([^)]+)\)", m.group(1)) or m).group(1).strip()
            cur = {"name": name, "manager": "", "address": "", "phone": "", "place": "",
                   "registeredOn": "", "decision": False, "excluded": False,
                   "history": [], "kSent": {}}
            continue
        if cur is None:
            continue
        if re.match(r"^[★☆*\s]*\d{1,4}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{1,2}\s*\.?\s*발표", line) \
                or re.search(r"발표\s*\*+$", line):
            continue
        person = re.match(rf"^{MARK}*담당자\s*(?:\(\s*대표\s*\))?\s*(?:정보)?\s*[:：]\s*(.*)$", line)
        if person:
            cur["manager"] = _val(person.group(1))
            continue
        phone = re.match(rf"^{MARK}*매장\s*연락처\s*[:：]\s*(.*)$", line)
        if phone:
            cur["phone"] = _val(phone.group(1))
            continue
        place = re.match(rf"^{MARK}*플레이스\s*URL\s*[:：]\s*(.*)$", line, re.I)
        if place:
            url = re.search(r"https?://\S+", place.group(1))
            cur["place"] = url.group(0) if url else ""
            continue
        addr = ADDRESS_LINE.match(line)
        if addr:
            value = _address(addr.group(1))
            if value:
                cur["address"] = value
                continue
        reg = re.match(rf"^{MARK}*신규\s*등록일\s*[:：]\s*(\d{{4}})[./-](\d{{1,2}})[./-](\d{{1,2}})", line)
        if reg:
            cur["registeredOn"] = f"{reg.group(1)}-{int(reg.group(2)):02d}-{int(reg.group(3)):02d}"
            continue
        sent = re.match(r"^카톡 발송 (완료|취소) (\d{4}-\d{2}-\d{2})$", line)
        if sent:
            cur["kSent"][sent.group(2)] = sent.group(1) == "완료"
            continue
        clean = STAMP.sub(r"\4", line) if STAMP.match(line) else line
        clean = re.sub(r"\s*\[통화 대상일 [^\]]+\]\s*$", "", clean).strip()
        if clean.endswith("추천에서 제외"):
            cur["excluded"] = True
            continue
        if clean.endswith("추천 복원"):
            cur["excluded"] = False
            continue
        flag = re.match(rf"^{MARK}*결정\s*업체(?:\s*[:：]?\s*(등록|해제))?$", clean)
        if flag:
            cur["decision"] = flag.group(1) != "해제"
            continue
        st = STAMP.match(line)
        if st:
            day = f"{st.group(1)}-{int(st.group(2)):02d}-{int(st.group(3)):02d}"
            cur["history"].append({"day": day, "text": st.group(4).strip()})
    if cur:
        clients.append(cur)
    for c in clients:
        c["history"].sort(key=lambda h: h["day"], reverse=True)
        c["lastDay"] = (c["history"][0]["day"] if c["history"] else c["registeredOn"])
    return clients


def from_memo(path: str) -> list[dict]:
    from pathlib import Path
    from . import memo
    try:
        info = memo.read_memo(Path(path))
        return parse(info.get("text") or "")
    except Exception:
        return []
