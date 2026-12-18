"""네이버 플레이스·예약 공개 정보 수집.

플레이스 모바일 페이지의 __APOLLO_STATE__ 를 읽는다. 로그인 없이 볼 수 있는
공개 화면의 값만 쓰고, 개인 휴대폰 번호는 저장하지 않는다(플레이스에 공개된
대표 번호·안심번호만 사용).
"""
from __future__ import annotations

import json
import re
import statistics
import urllib.parse

from . import net
from .util import extract_json_object, redact_phones, to_int


class PlaceError(Exception):
    pass


# ---------------------------------------------------------------- URL 해석
def _type_from_path(path: str) -> str:
    m = re.match(r"^/([a-z]+)/\d{4,}", path or "")
    if m:
        t = m.group(1)
        if t in ("accommodation", "restaurant", "cafe", "hairshop", "place", "shop",
                 "hospital", "beauty", "attraction", "school", "government", "bank"):
            return t
    return ""


def resolve_place(target: str) -> dict:
    """'naver.me/...' · 'place.naver.com/...' · 숫자 ID 를 받아 플레이스 기본 정보로."""
    s = (target or "").strip()
    if not s:
        raise PlaceError("네이버 플레이스 주소를 넣어 주세요.")
    if re.fullmatch(r"\d{5,}", s):
        return _probe_place(s, "")
    if not s.startswith("http"):
        s = "https://" + s

    final_url = s
    html = ""
    if "naver.me" in urllib.parse.urlparse(s).netloc:
        try:
            final_url, html = net.fetch_text(s, timeout=20)
        except net.FetchError as e:
            raise PlaceError(f"단축 주소를 열지 못했습니다. ({e})") from e

    pid = _place_id_from(final_url)
    ptype = _type_from_path(urllib.parse.urlparse(final_url).path)
    if pid:
        return _probe_place(pid, ptype, final_url)

    # 페이지 안에 플레이스 링크가 들어 있는 경우(공유 페이지 등)
    m = re.search(r"place\.naver\.com/([a-z]+)/(\d{5,})", html)
    if m:
        return _probe_place(m.group(2), m.group(1), final_url)
    m = re.search(r'"placeId"\s*:\s*"?(\d{5,})', html)
    if m:
        return _probe_place(m.group(1), "", final_url)
    raise PlaceError("주소에서 플레이스 번호를 찾지 못했습니다. 플레이스 화면의 주소를 그대로 복사해 주세요.")


def _place_id_from(url: str) -> str:
    pats = [
        r"place\.naver\.com/[a-z]+/(\d{5,})",
        r"/place/(\d{5,})",
        r"[?&]id=(\d{5,})",
        r"entry/place/(\d{5,})",
        r"/p/(\d{5,})",
    ]
    for p in pats:
        m = re.search(p, url or "")
        if m:
            return m.group(1)
    return ""


def _probe_place(pid: str, ptype: str, url: str = "") -> dict:
    candidates = [ptype] if ptype else []
    candidates += [t for t in ("accommodation", "restaurant", "place") if t not in candidates]
    last_err = None
    for t in candidates:
        u = f"https://m.place.naver.com/{t}/{pid}/home"
        try:
            final, html = net.fetch_text(u, timeout=20)
        except net.FetchError as e:
            last_err = e
            continue
        if _is_place_page(html):
            real_type = _type_from_path(urllib.parse.urlparse(final).path) or t
            return {"place_id": pid, "business_type": real_type,
                    "url": f"https://m.place.naver.com/{real_type}/{pid}/home",
                    "final_url": final, "html": html}
    raise PlaceError(f"플레이스 {pid} 페이지를 열지 못했습니다. ({last_err})")


def _is_place_page(html: str) -> bool:
    return "__APOLLO_STATE__" in html and '"PlaceDetailBase' in html


def apollo_of(html: str) -> dict:
    i = html.find("window.__APOLLO_STATE__")
    if i < 0:
        i = html.find("__APOLLO_STATE__")
    if i < 0:
        return {}
    start = html.find("{", i)
    chunk = extract_json_object(html, start)
    if not chunk:
        return {}
    try:
        return json.loads(chunk)
    except Exception:
        return {}


def _place_detail(apollo: dict) -> dict:
    for key, val in apollo.items():
        if key.startswith("ROOT_QUERY") and isinstance(val, dict):
            for v in val.values():
                if isinstance(v, dict) and v.get("__typename") == "PlaceDetail":
                    return v
    return {}


def _ref(apollo: dict, obj) -> dict:
    if isinstance(obj, dict) and "__ref" in obj:
        return apollo.get(obj["__ref"], {}) or {}
    return obj if isinstance(obj, dict) else {}


def _first(d: dict, *names, default=None):
    for n in names:
        if isinstance(d, dict) and d.get(n) not in (None, "", [], {}):
            return d[n]
    return default


# ---------------------------------------------------------------- 플레이스 상세
def fetch_place_facts(pid: str, ptype: str) -> dict:
    """플레이스 정보를 HTTP로 읽어 해석한다(브라우저를 못 쓸 때만 쓰는 보조 경로)."""
    url = f"https://m.place.naver.com/{ptype}/{pid}/home"
    try:
        _, html = net.fetch_text(url, timeout=25)
    except net.FetchError as e:
        raise PlaceError(f"플레이스 정보를 불러오지 못했습니다. ({e})") from e
    return parse_place_facts(html, pid, ptype)


def parse_place_facts(html: str, pid: str, ptype: str, news: list[dict] | None = None) -> dict:
    """이미 받은 플레이스 홈 HTML(브라우저 화면 포함)을 공개 정보 dict로 바꾼다.

    news 를 넘기면 소식(feed) 페이지를 따로 열지 않는다. None 이면 기존처럼 HTTP로 읽는다.
    """
    url = f"https://m.place.naver.com/{ptype}/{pid}/home"
    apollo = apollo_of(html)
    pd = _place_detail(apollo)
    if not pd:
        raise PlaceError("플레이스 응답을 해석하지 못했습니다. 잠시 뒤 다시 시도해 주세요.")
    base = _ref(apollo, _first(pd, "base", default={}))
    info = _first(pd, "informationTab", default={}) or {}
    booking = _first(pd, 'accommodationBookingDetails({"size":1})', "accommodationBookingDetails", default={}) or {}
    phone_info = _first(pd, "phoneInfo", default={}) or {}
    images = _first(pd, "images", default={}) or {}
    top = _first(pd, "topPhotos", default={}) or {}
    naver_booking = _first(pd, "naverBooking", default={}) or {}
    homepages = _first(pd, "homepages", default={}) or {}
    sites = _first(pd, "sites", default={}) or {}
    pension = _first(pd, "pension", default={}) or {}
    missing = _first(base, "missingInfo", default={}) or {}

    facilities = []
    for ref in info.get("facilities") or []:
        f = _ref(apollo, ref)
        if f.get("name"):
            facilities.append(f["name"])
    if not facilities:
        facilities = list(base.get("conveniences") or pension.get("conveniences") or [])

    room = {}
    rooms = booking.get("rooms") or []
    if rooms:
        r = rooms[0]
        extra = r.get("accommodationAdditionalProperty") or {}
        rooms_desc = []
        for comp in extra.get("roomCompositions") or []:
            beds = []
            for b in comp.get("bedroomCompositions") or []:
                parts = []
                for label, key in (("싱글", "singleBed"), ("더블", "doubleBed"), ("퀸", "queenBed"),
                                   ("킹", "kingBed"), ("이층", "bunkBed"), ("패밀리", "familyBed"),
                                   ("소파", "sofaBed"), ("침구", "beddingSet")):
                    if to_int(b.get(key)):
                        parts.append(f"{label}{to_int(b.get(key))}")
                beds.append(f"{b.get('name','')}({', '.join(parts)})" if parts else b.get("name", ""))
            if comp.get("name") or beds:
                rooms_desc.append({"name": comp.get("name", ""), "bedrooms": beds})
        room = {
            "name": r.get("resocName", ""),
            "desc": r.get("resocDesc", ""),
            "min_price": r.get("minPrice", ""),
            "max_price": r.get("maxPrice", ""),
            "base_guests": r.get("cond2Val", ""),
            "max_guests": r.get("cond3Val", ""),
            "check_in": extra.get("checkInTime", ""),
            "check_out": extra.get("checkOutTime", ""),
            "compositions": rooms_desc,
            "bookable": bool(r.get("isBookable")),
            "room_total": booking.get("roomTotal", len(rooms)),
        }

    if news is None:
        news = fetch_news(pid, ptype)
    desc, desc_phone = redact_phones(_first(pd, "description", default="") or "")
    news_phone = False
    for n in news:
        n["desc"], hit = redact_phones(n.get("desc") or "")
        news_phone = news_phone or hit
    site_desc, _ = redact_phones(booking.get("siteDesc") or "")
    if room:
        room["desc"], _ = redact_phones(room.get("desc") or "")
    road = base.get("roadAddress", "") or ""
    if road and base.get("name") and road.endswith(base["name"]):
        road = road[: -len(base["name"])].strip()
    talktalk = (
        _first(pd, "talktalkUrl", "chatBotUrl", default="")
        or _first(base, "talktalkUrl", "chatBotUrl", default="")
        or _first(naver_booking, "talktalkUrl", default="")
        or ""
    )
    if not talktalk:
        for obj in apollo.values():
            if isinstance(obj, dict):
                tt = obj.get("talktalkUrl") or obj.get("chatBotUrl") or ""
                if isinstance(tt, str) and tt.strip():
                    talktalk = tt.strip()
                    break
    if not talktalk:
        m_tt = re.search(r"https?://talk\.naver\.com/(?:ct/|W[A-Za-z0-9]+)[A-Za-z0-9_/?=&%-]*", html)
        if m_tt:
            talktalk = m_tt.group(0)
    return {
        "place_id": pid,
        "business_type": ptype,
        "url": url,
        "name": base.get("name", ""),
        "category": base.get("category", ""),
        "category_code": base.get("categoryCode", ""),
        "address": base.get("address", ""),
        "road_address": road,
        "x": (base.get("coordinate") or {}).get("x"),
        "y": (base.get("coordinate") or {}).get("y"),
        "phone": phone_info.get("phone") or base.get("phone") or "",
        "virtual_phone": phone_info.get("virtualPhone") or base.get("virtualPhone") or "",
        "is_private_phone": bool(phone_info.get("isPrivatePhone")),
        "has_mobile_phone": bool(phone_info.get("hasMobilePhoneNumber") or base.get("hasMobilePhoneNumber")),
        "keywords": list(info.get("keywordList") or []),
        "description": desc,
        "description_has_phone": desc_phone,
        "news_has_phone": news_phone,
        "facilities": facilities,
        "parking": (info.get("parkingInfo") or {}).get("description", ""),
        "free_parking": ((info.get("parkingInfo") or {}).get("basicParking") or {}).get("isFree"),
        "photo_total": to_int(top.get("total") or images.get("totalImages")),
        "photo_repr": to_int(images.get("totalImages")),
        "review_visitor": to_int(base.get("visitorReviewsTotal")),
        "review_text": to_int(base.get("visitorReviewsTextReviewTotal")),
        "review_score": base.get("visitorReviewsScore"),
        "review_blog_cafe": to_int(base.get("cafeBlogReviewsTotal")),
        "opening_hours_missing": bool(missing.get("isBizHourMissing")),
        "talktalk": talktalk,
        "chatbot": _first(pd, "chatBotUrl", default="") or _first(base, "chatBotUrl", default="") or "",
        "coupon_count": to_int((_first(pd, "hasCoupon", default={}) or {}).get("count")),
        "has_ai_briefing": bool(pd.get("hasAiBriefing")),
        "new_opening": bool(pd.get("newOpening")),
        "homepage": (lambda v: v.get("url") or v.get("repr") or "" if isinstance(v, dict) else (str(v[0]) if isinstance(v, list) and v else (str(v) if v else "")))(homepages.get("repr") or sites.get("url") or ""),
        "naver_blog": base.get("naverBlog") or "",
        "booking": {
            "exists": bool(naver_booking),
            "url": naver_booking.get("naverBookingUrl", ""),
            "business_id": naver_booking.get("bookingBusinessId", ""),
            "display_name": naver_booking.get("bookingDisplayName", ""),
            "agency": booking.get("agencyName", ""),
            "site_desc": site_desc,
            "room": room,
        },
        "news": news,
        "description_chars": len(re.sub(r"\s", "", desc)),
    }


def fetch_news(pid: str, ptype: str, limit: int = 6) -> list[dict]:
    url = f"https://m.place.naver.com/{ptype}/{pid}/feed"
    try:
        _, html = net.fetch_text(url, timeout=20)
    except net.FetchError:
        return []
    return parse_news(html, limit)


def parse_news(html: str, limit: int = 6) -> list[dict]:
    apollo = apollo_of(html)
    out = []
    for k, v in apollo.items():
        if k.startswith("Feed:") and isinstance(v, dict):
            out.append({
                "title": v.get("title", ""),
                "desc": v.get("desc", ""),
                "date": v.get("createdString", ""),
                "relative": v.get("relativeCreated", ""),
                "pinned": bool(v.get("isPinned")),
            })
    out.sort(key=lambda x: (not x["pinned"], x["date"]), reverse=False)
    return out[:limit]


# ---------------------------------------------------------------- 검색·경쟁사
def search_places(keyword: str, x=None, y=None, depth: int = 100, target_pid: str | None = None) -> dict:
    q = urllib.parse.quote(keyword)
    url = f"https://m.place.naver.com/place/list?query={q}"
    if x and y:
        url += f"&x={x}&y={y}"
    try:
        _, html = net.fetch_text(url, timeout=25, referer="https://m.place.naver.com/")
    except net.FetchError as e:
        raise PlaceError(f"'{keyword}' 검색 결과를 불러오지 못했습니다. ({e})") from e
    apollo = apollo_of(html)
    items = []
    for k, v in apollo.items():
        if k.startswith("PlaceListBusinessesItem:") and isinstance(v, dict):
            items.append(v)
    # 응답 순서를 유지하기 위해 ROOT_QUERY 안의 참조 순서를 쓴다.
    ordered = []
    for key, val in apollo.items():
        if key.startswith("ROOT_QUERY") and isinstance(val, dict):
            for v in val.values():
                if isinstance(v, dict) and isinstance(v.get("businesses"), list):
                    for ref in v["businesses"]:
                        if isinstance(ref, dict) and "__ref" in ref:
                            it = apollo.get(ref["__ref"])
                            if it:
                                ordered.append(it)
    if ordered:
        items = ordered
    seen = set()
    uniq = []
    for it in items:
        pid = str(it.get("id") or "")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        uniq.append(it)

    # 100위 밖(최대 300위)까지 필요할 때만 실제 브라우저 스크롤로 추가 수집
    # (이미 target_pid를 찾았거나 1페이지 결과 자체가 40개 미만이면 스크롤 불필요.
    #  단, HTTP가 0건으로 막혔을 때는 브라우저로 1페이지를 대체 수집)
    already_found = bool(target_pid and any(str(it.get("id")) == str(target_pid) for it in uniq))
    if not already_found and (len(uniq) == 0 or (len(uniq) >= 40 and len(uniq) < depth and depth > 80)):
        try:
            from . import browser as _br
            more = _br.scroll_place_list(keyword, x=x, y=y, depth=depth, target_pid=target_pid)
            for it in more:
                pid = str(it.get("id") or "")
                if not pid or pid in seen:
                    continue
                seen.add(pid)
                uniq.append(it)
        except Exception:
            pass

    return {"keyword": keyword, "total_returned": len(uniq), "items": uniq[:depth]}


def fetch_ugc_titles(pid: str, ptype: str, limit: int = 20) -> list[str]:
    """플레이스 블로그·카페 리뷰 제목 목록을 가져온다(히든 키워드 추출용)."""
    url = f"https://m.place.naver.com/{ptype}/{pid}/review/ugc"
    try:
        _, html = net.fetch_text(url, timeout=18)
    except Exception:
        return []
    apollo = apollo_of(html)
    titles: list[str] = []
    for k, v in apollo.items():
        if isinstance(v, dict) and ("Review" in k or "Ugc" in k or v.get("title")):
            t = v.get("title")
            if isinstance(t, str) and len(t.strip()) >= 4 and t.strip() not in titles:
                titles.append(t.strip())
                if len(titles) >= limit:
                    break
    return titles


def _num(v) -> int:
    return to_int(v)


def summarize_item(it: dict) -> dict:
    return {
        "id": str(it.get("id") or ""),
        "name": it.get("name", ""),
        "category": it.get("category", ""),
        "distance": it.get("distance", ""),
        "address": it.get("roadAddress") or it.get("fullAddress") or "",
        "full_address": it.get("fullAddress", ""),
        "phone": it.get("phone") or "",
        "virtual_phone": it.get("virtualPhone") or "",
        "visitor_reviews": _num(it.get("visitorReviewCount")),
        "score": it.get("visitorReviewScore"),
        "blog_reviews": _num(it.get("blogCafeReviewCount")),
        "photos": _num(it.get("imageCount")),
        "has_booking": bool(it.get("hasBooking")),
        "has_talktalk": bool(it.get("talktalkUrl") or it.get("chatBotUrl") or it.get("hasTalktalk")),
        "coupon": bool(it.get("coupon")),
        "has_npay": bool(it.get("hasNPay")),
        "booking_url": it.get("bookingUrl") or "",
        "new_opening": bool(it.get("newOpening")),
    }


def market_stats(items: list[dict]) -> dict:
    if not items:
        return {}
    rows = [summarize_item(i) for i in items]
    reviews = [r["visitor_reviews"] for r in rows]
    return {
        "searched": len(rows),
        "with_0507": sum(1 for r in rows if r["virtual_phone"]),
        "with_talktalk": sum(1 for r in rows if r["has_talktalk"]),
        "with_coupon": sum(1 for r in rows if r["coupon"]),
        "with_booking": sum(1 for r in rows if r["has_booking"]),
        "median_reviews": int(statistics.median(reviews)) if reviews else 0,
        "max_reviews": max(reviews) if reviews else 0,
    }


def rank_of(items: list[dict], pid: str) -> int | None:
    for i, it in enumerate(items, 1):
        if str(it.get("id")) == str(pid):
            return i
    return None


def competitor_detail(item: dict) -> dict:
    """경쟁사 1곳의 상세(사진 수·리뷰·안심번호·톡톡·쿠폰·한 줄 소개 등)."""
    base = summarize_item(item)
    pid = base["id"]
    cat = base["category"] or ""
    if any(k in cat for k in ("펜션", "숙박", "호텔", "모텔", "게스트", "민박", "리조트", "캠핑")):
        ptype = "accommodation"
    elif any(k in cat for k in ("음식점", "식당", "카페", "디저트", "술집")):
        ptype = "restaurant"
    else:
        ptype = "place"
    try:
        facts = fetch_place_facts(pid, ptype)
    except PlaceError:
        base["detail_ok"] = False
        return base
    return competitor_from_facts(base, facts)


def competitor_from_facts(base: dict, facts: dict) -> dict:
    """경쟁사 기본 dict에 플레이스 상세(fetch_place_facts 결과)를 합친다."""
    base = dict(base or {})
    desc = (facts.get("description") or "").strip()
    first_line = ""
    for line in desc.splitlines():
        line = line.strip().strip("[]")
        if len(line) >= 6 and "소개" not in line:
            first_line = line
            break
    base.update({
        "detail_ok": True,
        "photos": facts.get("photo_total") or base["photos"],
        "visitor_reviews": facts.get("review_visitor") or base["visitor_reviews"],
        "blog_reviews": facts.get("review_blog_cafe") or base["blog_reviews"],
        "score": facts.get("review_score") or base["score"],
        "virtual_phone": facts.get("virtual_phone") or base["virtual_phone"],
        "phone": facts.get("phone") or base["phone"],
        "has_talktalk": bool(facts.get("talktalk")) or base["has_talktalk"],
        "coupon": bool(facts.get("coupon_count")) or base["coupon"],
        "homepage": facts.get("homepage", ""),
        "keywords": facts.get("keywords", []),
        "description_len": facts.get("description_chars", 0),
        "one_line": first_line,
        "category": facts.get("category") or base["category"],
    })
    return base
