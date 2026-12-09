"""카카오맵·구글 지도에서 공개된 장소 상태를 확인한다.

카카오맵은 검색 JSON을, 구글 지도는 브라우저 화면(글자)을 읽는다.
구글 지도는 브라우저가 없으면 '확인하지 못함'으로 남기고 추측하지 않는다.
"""
from __future__ import annotations

import json
import re
import urllib.parse

from . import net
from .util import to_int


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


# 시·도 이름 표기 통일
_SIDO = {
    "서울특별시": "서울", "서울": "서울", "부산광역시": "부산", "부산": "부산",
    "대구광역시": "대구", "대구": "대구", "인천광역시": "인천", "인천": "인천",
    "광주광역시": "광주", "광주": "광주", "대전광역시": "대전", "대전": "대전",
    "울산광역시": "울산", "울산": "울산", "세종특별자치시": "세종", "세종": "세종",
    "경기도": "경기", "경기": "경기", "강원특별자치도": "강원", "강원도": "강원", "강원": "강원",
    "충청북도": "충북", "충북": "충북", "충청남도": "충남", "충남": "충남",
    "전라북도": "전북", "전북특별자치도": "전북", "전북": "전북",
    "전라남도": "전남", "전남": "전남", "경상북도": "경북", "경북": "경북",
    "경상남도": "경남", "경남": "경남", "제주특별자치도": "제주", "제주도": "제주", "제주": "제주",
}


def _addr_key(addr: str) -> tuple[str, str]:
    """주소 → (시·도, 시·군·구). 둘 다 모르면 빈 값."""
    parts = [p for p in re.sub(r"\s+", " ", str(addr or "")).strip().split(" ") if p]
    if not parts:
        return "", ""
    prov = _SIDO.get(parts[0], "")
    city = parts[1] if len(parts) > 1 else ""
    if prov == "세종":
        city = ""
    return prov, city


def _far_namesake(addr: str, target_addr: str) -> bool:
    """같은 이름이지만 멀리 떨어진 다른 지역 업체인지(시·도 또는 시·군·구가 다름)."""
    prov, city = _addr_key(addr)
    tprov, tcity = _addr_key(target_addr)
    if prov and tprov and prov != tprov:
        return True
    if city and tcity and city != tcity:
        return True
    return False


def _distance_m(v) -> float | None:
    """카카오맵 distance('320m', '1.2km') → m."""
    s = str(v or "").strip().lower().replace(",", "")
    m = re.match(r"([\d.]+)\s*(km|m)?", s)
    if not m:
        return None
    try:
        n = float(m.group(1))
    except Exception:
        return None
    return n * 1000 if (m.group(2) or "m") == "km" else n


def kakao_search(name: str, road_address: str = "") -> dict:
    q = urllib.parse.quote(name)
    url = f"https://search.map.kakao.com/mapsearch/map.daum?q={q}&msFlag=A&sort=0"
    try:
        _, raw = net.fetch(url, ua=net.MOBILE_UA, timeout=20, referer="https://map.kakao.com/")
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "error": f"카카오맵 검색 실패 · {type(e).__name__}", "found": False}

    places = data.get("place") or []
    same = [p for p in places if _norm(p.get("name")) == _norm(name)]
    picked = None
    far = None
    # 이름이 같아도 멀리 떨어진(다른 시·도·시군구) 동명 업체는 고르지 않는다.
    for p in same:
        addr = p.get("new_address") or p.get("address") or ""
        if road_address and _far_namesake(addr, road_address):
            far = far or p
            continue
        picked = p
        break
    if picked is None and road_address:
        for p in places:
            if _norm(p.get("new_address")) == _norm(road_address) or _norm(p.get("address")) == _norm(road_address):
                picked = p
                break
    if picked is None and far is not None:
        # 같은 이름의 다른 지역 업체만 있으면 '등록됨'으로 쓰면 안 된다.
        return {
            "ok": True,
            "found": False,
            "count": len(places),
            "namesake": {
                "name": far.get("name", ""),
                "address": far.get("new_address") or far.get("address", ""),
                "distance": far.get("distance", ""),
            },
            "note": "같은 이름의 다른 지역 업체만 검색되어 이 업체의 카카오맵 등록 여부는 확인하지 못했습니다.",
        }
    if picked is None and places:
        # 이름이 정확히 같은 곳이 없으면 첫 결과를 '비슷한 이름'으로만 기록한다.
        first = places[0]
        return {
            "ok": True,
            "found": False,
            "similar": {
                "name": first.get("name", ""),
                "address": first.get("new_address") or first.get("address", ""),
                "phone": first.get("tel", ""),
                "category": first.get("last_cate_name", ""),
                "reviews": to_int(first.get("reviewCount")),
            },
            "count": len(places),
        }
    if not picked:
        return {"ok": True, "found": False, "count": 0}

    addinfo = {
        "주차": picked.get("addinfo_parking"),
        "와이파이": picked.get("addinfo_wifi"),
        "반려동물": picked.get("addinfo_pet"),
        "예약": picked.get("addinfo_appointment"),
    }
    return {
        "ok": True,
        "found": True,
        "name": picked.get("name", ""),
        "category": picked.get("last_cate_name", "") or picked.get("cate_name_depth3", ""),
        "address": picked.get("new_address") or picked.get("address", ""),
        "jibun": picked.get("address", ""),
        "phone": picked.get("tel", ""),
        "homepage": picked.get("homepage", ""),
        "reviews": to_int(picked.get("reviewCount")),
        "rating": picked.get("rating_average") or 0,
        "rating_count": to_int(picked.get("rating_count")),
        "keywords": [k for k in (picked.get("meta_keywords_disp") or "").split("|") if k],
        "open_status": picked.get("openoff_status", ""),
        "distance": picked.get("distance", ""),
        "addinfo": {k: v for k, v in addinfo.items() if v},
        "count": len(places),
    }


PHONE_RE = re.compile(r"\+?\d[\d\-\s]{7,}")


def parse_google_text(text: str, name: str, road_address: str) -> dict:
    """구글 지도 검색 화면의 글자에서 우리 업체 블록을 찾는다.

    구글은 상호를 줄여 표기하는 경우가 많아(경주휴펜션 → 휴펜션) 이름보다
    도로명 주소를 먼저 찾고, 그 위 줄에서 이름과 분류를 읽는다.
    """
    lines = [ln.strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln]
    target = _norm(name)
    road_full = (road_address or "").split(",")[0].strip()
    road_key = _norm(road_full)
    # '광산길 153-27' 처럼 도로명+번지를 따로 만들기
    m_road = re.search(r"(\S+(?:로|길))\s*(\d+(?:-\d+)?)", road_full)
    road_pair = _norm(m_road.group(1) + m_road.group(2)) if m_road else ""

    def block_at(i):
        return lines[max(0, i - 4):i + 5]

    hit = -1
    if road_pair:
        for i, ln in enumerate(lines):
            if road_pair in _norm(ln):
                hit = i
                break
    if hit < 0:
        for i, ln in enumerate(lines):
            if road_key and road_key in _norm(ln):
                hit = i
                break
    if hit < 0:
        for i, ln in enumerate(lines):
            if _norm(ln) == target:
                hit = i
                break
    if hit < 0:
        return {"found": False, "snippet": (text or "")[:400]}

    block = block_at(hit)
    joined = " | ".join(block)
    addr = ""
    category = ""
    shown_name = ""
    for b in block:
        if "·" in b:
            parts = [p.strip() for p in b.split("·")]
            if len(parts) >= 2:
                category = parts[0]
                addr = parts[-1]
                break
    if not addr:
        for b in block:
            if re.search(r"(로|길|동|리|읍|면)\s*\d", b):
                addr = b
                break
    _ui_skip = {
        "경로", "저장", "공유", "주변", "휴대전화로 보내기", "개요", "리뷰", "정보",
        "사진", "리뷰 없음", "리뷰 작성", "웹사이트", "수정 제안하기", "누락된 정보 추가",
        "장소의 전화번호 추가", "웹사이트 추가", "사진 추가", "비즈니스 소유권 주장",
        "이 비즈니스의 소유주이신가요?", "닫기", "뒤로", "검색", "로그인",
    }
    for b in reversed(block[:block.index(lines[hit]) + 1]):
        if b in _ui_skip or re.search(r"^[0-5]\.[0-9]", b):
            continue
        if 1 < len(b) <= 24 and "·" not in b and not re.search(r"\d{3,}", b):
            shown_name = b
            break
    ln = lines[hit]
    if not shown_name:
        shown_name = name
    rating = ""
    reviews = ""
    m = re.search(r"([0-5]\.\d)\s*\(([\d,]+)\)", joined)
    if m:
        rating, reviews = m.group(1), m.group(2)
    if "리뷰 없음" in joined:
        reviews = "0"
    phone = ""
    pm = PHONE_RE.search(joined)
    if pm:
        phone = pm.group(0).strip()
    # 이름 바로 다음 두 줄이 같은 이름인 경우가 많아 카테고리 줄을 다시 찾는다.
    if not category:
        for b in block:
            if b in _ui_skip or b == ln or b == shown_name:
                continue
            if len(b) <= 24 and not re.search(r"\d", b):
                category = b
                break
    return {
        "found": True,
        "name": shown_name,
        "address": addr,
        "category": category,
        "rating": rating,
        "reviews": reviews,
        "phone": phone,
        "snippet": joined[:300],
    }
