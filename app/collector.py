"""1단계 자동 수집 실행기.

플레이스·예약·경쟁사·시장 통계·카카오맵·구글 지도·화면 캡처를 한 번에 모은다.
브라우저가 없거나 캡처가 막혀도 나머지는 계속 진행하고, 못 한 것은 그대로 기록한다.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from pathlib import Path

from . import browser, config, maps, naver, net, searchad
from .util import date_label, now, slug, to_int


class CollectError(Exception):
    pass


def _pick_competitors(items: list[dict], pid: str, count: int = 3) -> list[dict]:
    out = []
    target = None
    for it in items:
        if str(it.get("id")) == str(pid):
            target = it
            break
    target_addr = (target or {}).get("roadAddress") or ""

    def score(it):
        s = 0
        name = it.get("name", "")
        if it.get("virtualPhone"):
            s += 2
        if to_int(it.get("visitorReviewCount")) > 50:
            s += 2
        if it.get("hasBooking"):
            s += 1
        if target_addr and (it.get("roadAddress") or "")[:6] == target_addr[:6]:
            s += 2
        return -s

    cands = [it for it in items if str(it.get("id")) != str(pid) and it.get("name")]
    # 상위 노출 순서를 기본으로, 동점이면 리뷰·안심번호가 있는 곳을 앞세운다.
    cands.sort(key=lambda it: (items.index(it), score(it)))
    for it in cands:
        if len(out) >= count:
            break
        out.append(it)
    return out


def collect(payload: dict, log=print, work_dir: Path | None = None) -> dict:
    t0 = time.time()
    target = (payload.get("place_url") or "").strip()
    keyword = (payload.get("keyword") or "").strip()
    business_name = (payload.get("business_name") or "").strip()
    homepage = (payload.get("homepage_url") or "").strip()

    log("1/7 · 네이버 플레이스 주소 확인")
    resolved = naver.resolve_place(target)
    pid = resolved["place_id"]
    ptype = resolved["business_type"]
    log(f"   플레이스 번호 {pid} · 업종 {ptype}")

    log("2/7 · 플레이스 공개 정보 수집")
    place = naver.fetch_place_facts(pid, ptype)
    name = business_name or place.get("name") or "진단대상"
    if business_name and place.get("name") and business_name != place.get("name"):
        log(f"   입력한 업체명({business_name})과 플레이스 상호({place['name']})가 다릅니다. 플레이스 상호를 기준으로 합니다.")
    log(f"   {place.get('name')} · 사진 {place.get('photo_total')}장 · 방문자 리뷰 {place.get('review_visitor')}건")

    log("3/7 · 같은 키워드 경쟁사와 시장 통계")
    addr_for_kw = place.get("road_address") or place.get("address") or ""
    cat = place.get("category") or "펜션"
    search_cat = "펜션" if "민박" in cat else cat
    area_kws = [
        k for k in _area_keywords(addr_for_kw, search_cat)
        if not k.replace(f" {search_cat}", "").strip().endswith(("면", "읍", "동", "리"))
    ]
    # 업체 특징(한옥·독채·풀빌라·온수풀·애견 등) 조합 키워드도 함께 수집
    raw_tags = " ".join(place.get("keywords") or []) + " " + (place.get("description") or "") + " " + (place.get("name") or "")
    base_reg = area_kws[0].replace(f" {search_cat}", "").strip() if area_kws else ""
    if base_reg:
        for feat in ("한옥", "독채", "풀빌라", "온수풀", "스파", "자쿠지", "애견", "키즈", "감성"):
            if feat in raw_tags:
                fk = f"{base_reg}{feat}{search_cat}"
                if fk not in area_kws:
                    area_kws.append(fk)
    if not keyword:
        keyword = area_kws[0] if area_kws else f"{_region_of(addr_for_kw)} {search_cat}".strip()
        if "민박" in cat:
            log(f"   현재 업종이 '{cat}'이라 실제 손님 검색 기준인 '{keyword}'로 비교 검색합니다.")
        else:
            log(f"   키워드를 넣지 않아 '{keyword}'로 검색합니다.")
    if keyword and keyword not in area_kws:
        area_kws = [keyword] + area_kws
    area_kws = area_kws[:8]
    try:
        search = naver.search_places(keyword, depth=100)
    except naver.PlaceError as e:
        log(f"   검색 실패: {e}")
        search = {"keyword": keyword, "items": [], "total_returned": 0}
    items = search["items"]
    rank = naver.rank_of(items, pid)
    stats = naver.market_stats(items)
    log(f"   상위 {len(items)}곳 확인 · 우리 순위 {rank or '없음'} · 리뷰 중간값 {stats.get('median_reviews', 0)}건")

    def _bk_rank(its):
        b = [x for x in its if x.get("hasBooking")]
        for idx, x in enumerate(b, 1):
            if str(x.get("id")) == str(pid):
                return idx
        return None

    area_exposure = [{"keyword": keyword, "rank": rank, "booking_rank": _bk_rank(items), "total": len(items)}]
    for extra_kw in area_kws:
        if extra_kw == keyword:
            continue
        try:
            ex_res = naver.search_places(extra_kw, depth=100)
            ex_items = ex_res.get("items") or []
            ex_rank = naver.rank_of(ex_items, pid)
            area_exposure.append({"keyword": extra_kw, "rank": ex_rank, "booking_rank": _bk_rank(ex_items), "total": len(ex_items)})
        except Exception:
            area_exposure.append({"keyword": extra_kw, "rank": None, "booking_rank": None, "total": 0})
    vols = searchad.fetch_volumes([e["keyword"] for e in area_exposure])
    for e in area_exposure:
        e["monthly_volume"] = vols.get(e["keyword"], 0)
    area_exposure.sort(key=lambda e: min(e.get("rank") or 9999, e.get("booking_rank") or 9999))
    if len(area_exposure) > 1:
        summary_exp = " · ".join(
            f"{e['keyword']} {e['rank']}위" if e["rank"] else f"{e['keyword']} 밖"
            for e in area_exposure
        )
        log(f"   주변 지역 키워드 노출: {summary_exp}")

    comps = []
    for it in _pick_competitors(items, pid, config.as_int("COMPETITOR_COUNT", 3)):
        d = naver.competitor_detail(it)
        d["rank"] = naver.rank_of(items, str(it.get("id")))
        comps.append(d)
        log(f"   비교: {d['name']} ({d.get('rank') or '-'}위, 리뷰 {d.get('visitor_reviews')}건)")

    log("4/7 · 카카오맵 상태")
    kakao = maps.kakao_search(place.get("name") or name, place.get("road_address") or "")
    if kakao.get("found"):
        log(f"   카카오맵 등록됨 · 리뷰 {kakao.get('reviews')}건 · 전화 {'있음' if kakao.get('phone') else '없음'}")
    else:
        log("   " + (kakao.get("note") or "카카오맵에서 같은 이름의 장소를 찾지 못했습니다."))

    log("5/7 · 공식 홈페이지 확인" if (homepage or place.get("homepage")) else "5/7 · 공식 홈페이지 없음(건너뜀)")
    site = {}
    site_url = homepage or place.get("homepage") or ""
    if isinstance(site_url, dict):
        site_url = site_url.get("url") or site_url.get("repr") or ""
    elif isinstance(site_url, list):
        site_url = site_url[0] if site_url else ""
    if site_url and isinstance(site_url, str):
        if not site_url.startswith("http"):
            site_url = "https://" + site_url
        site = net.site_audit(site_url)
        log(f"   홈페이지: {'확인됨' if site.get('ok') else '접속 실패'}")

    log("6/7 · 화면 캡처와 구글 지도 확인")
    work_dir = work_dir or _job_dir(name)
    caps = work_dir / "captures"
    caps.mkdir(parents=True, exist_ok=True)
    shots: dict[str, str] = {}
    google = {}
    booking_text = ""
    blog_exposure: list[dict] = []
    cap = browser.capabilities()
    if cap["mode"] == "none":
        log("   브라우저가 없어 화면 캡처와 구글 지도 확인을 건너뜁니다. (PDF 생성도 불가)")
    else:
        with browser.BrowserSession(log=log) as bs:
            if bs.ok:
                # 구글 지도: 화면 글자에서 업체 블록을 찾는다.
                try:
                    q = urllib.parse.quote(place.get("name") or name)
                    gtext = bs.text(f"https://www.google.com/maps/search/{q}?hl=ko", mobile=False, wait_ms=5000)
                    google = maps.parse_google_text(gtext, place.get("name") or name, place.get("road_address") or "")
                    if google.get("found"):
                        log(f"   구글 지도: {google.get('name')} / {google.get('category')} / 리뷰 {google.get('reviews') or '표기 없음'}")
                    else:
                        log("   구글 지도에서 같은 업체 블록을 찾지 못했습니다.")
                    p = caps / "google.jpg"
                    if bs.shot(f"https://www.google.com/maps/search/{q}?hl=ko", p, mobile=False, wait_ms=4000):
                        shots["google"] = str(p)
                except Exception as e:
                    log(f"   구글 지도 확인 실패 · {type(e).__name__}")
                # 카카오맵 캡처
                try:
                    q = urllib.parse.quote(place.get("name") or name)
                    p = caps / "kakao.jpg"
                    if bs.shot(f"https://map.kakao.com/?q={q}", p, mobile=False, wait_ms=4500):
                        shots["kakao"] = str(p)
                except Exception as e:
                    log(f"   카카오맵 캡처 실패 · {type(e).__name__}")
                # 플레이스 탭
                for tab, key, scroll, click in (("home", "home", 0, ""), ("information", "info", 0, "소개"), ("review", "review", 0, "")):
                    try:
                        p = caps / f"place_{key}.jpg"
                        if bs.shot(f"https://m.place.naver.com/{ptype}/{pid}/{tab}", p, mobile=True,
                                   wait_ms=3500, scroll_y=scroll, click_text=click):
                            shots[key] = str(p)
                            log(f"   플레이스 {tab} 화면 저장")
                        else:
                            log(f"   플레이스 {tab} 화면을 저장하지 못했습니다(접근 제한일 수 있음).")
                    except Exception as e:
                        log(f"   플레이스 {tab} 캡처 실패 · {type(e).__name__}")
                # 블로그 리뷰 실시간 건수 확인 (/review/ugc)
                try:
                    ugc_txt = bs.text(f"https://m.place.naver.com/{ptype}/{pid}/review/ugc",
                                      mobile=True, wait_ms=2500, click_text="블로그 리뷰")
                    m_ugc = re.search(r"리뷰\s*([0-9,]+)", ugc_txt or "")
                    if m_ugc:
                        live_blog = to_int(m_ugc.group(1))
                        if live_blog > to_int(place.get("review_blog_cafe")):
                            place["review_blog_cafe"] = live_blog
                            log(f"   블로그 리뷰 실시간 확인: {live_blog}건")
                except Exception:
                    pass
                # 네이버 블로그탭 상위 노출 (업체 블로그 글이 몇 번째에 뜨는지 + 강조 캡처)
                try:
                    blog_exposure = _blog_exposure(bs, place, area_exposure, keyword, name, caps, shots, log)
                except Exception as e:
                    blog_exposure = []
                    log(f"   블로그탭 노출 확인 실패 · {type(e).__name__}: {e}")
                # 네이버 예약 화면
                bid = (place.get("booking") or {}).get("business_id")
                if bid:
                    try:
                        url = f"https://m.booking.naver.com/booking/3/bizes/{bid}"
                        booking_text = bs.text(url, mobile=True, wait_ms=4000)
                        p = caps / "booking.jpg"
                        if bs.shot(url, p, mobile=True, wait_ms=3500):
                            shots["booking"] = str(p)
                    except Exception as e:
                        log(f"   예약 화면 확인 실패 · {type(e).__name__}")
            else:
                log(f"   브라우저를 띄우지 못했습니다 · {bs.note}")

    facts = {
        "input": {
            "business_name": name,
            "place_url": target,
            "homepage_url": homepage,
            "keyword": keyword,
            "collected_at": now().isoformat(),
            "collected_at_text": date_label(),
            "elapsed_sec": 0,
        },
        "place": place,
        "competitors": {"keyword": keyword, "rank_of_target": rank, "top": comps, "area_exposure": area_exposure},
        "blog_exposure": blog_exposure,
        "market": stats,
        "kakao": kakao,
        "google": google,
        "homepage_audit": site,
        "screenshots": shots,
        "booking_text": (booking_text or "")[:3000],
        "errors": [],
        "capture_mode": cap["mode"],
        "work_dir": str(work_dir),
    }
    if not shots:
        facts["errors"].append("화면 캡처를 저장하지 못했습니다. PDF는 캡처 없이 만들 수 있습니다.")
    if not google:
        facts["errors"].append("구글 지도 상태를 확인하지 못했습니다. '확인 필요'로 표시됩니다.")

    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "collected.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    facts["input"]["elapsed_sec"] = round(time.time() - t0, 1)
    log(f"7/7 · 수집 완료 ({facts['input']['elapsed_sec']}초) · 저장 {work_dir}")
    return facts


BLOG_KEYWORD_LIMIT = 8          # 블로그탭을 확인할 키워드 수(노출이 많을수록 리포트도 풍성하게)
BLOG_RANK_LIMIT = 20            # 관리 리포트에는 20위권까지만 본다(없으면 아예 언급하지 않음)
BLOG_SHOT_LIMIT = 8             # 20위권 안에 노출된 키워드는 전부 캡처(최대 8장)


def _blog_keywords(area_exposure: list[dict], keyword: str, limit: int = BLOG_KEYWORD_LIMIT) -> list[str]:
    """입력 키워드 우선, 그 다음 월간 검색량이 큰(동률이면 노출 순위가 높은) 키워드."""
    cands: list[str] = []
    if keyword:
        cands.append(keyword)
    rest = [e for e in (area_exposure or []) if (e.get("keyword") or "").strip() and e.get("keyword") != keyword]
    rest.sort(key=lambda e: (-(e.get("monthly_volume") or 0), e.get("rank") or 9999))
    for e in rest:
        cands.append(e["keyword"])
    out: list[str] = []
    for k in cands:
        if k and k not in out:
            out.append(k)
    return out[:limit]


def _blog_official_ids(place: dict, homepage: str = "") -> list[str]:
    """플레이스 정보·홈페이지에 적힌 네이버 블로그 ID를 모은다."""
    ids: list[str] = []
    raw: list[str] = [homepage or ""]
    for key in ("naver_blog", "homepage", "blog", "blog_url"):
        v = place.get(key)
        if isinstance(v, str):
            raw.append(v)
        elif isinstance(v, (list, tuple)):
            raw.extend(str(x) for x in v if x)
        elif isinstance(v, dict):
            raw.extend(str(x) for x in v.values() if isinstance(x, str))
    for text in raw:
        for m in re.finditer(r"blog\.naver\.com/([A-Za-z0-9_.\-]+)", text or ""):
            bid = m.group(1)
            if bid and bid.lower() not in ("postlist", "myblog", "blog", "postview") and bid not in ids:
                ids.append(bid)
    return ids[:3]


def _blog_address_hints(place: dict) -> list[str]:
    """업체명이 짧을 때 함께 등장해야 하는 지역·업종 단서."""
    addr = place.get("road_address") or place.get("address") or ""
    hints: list[str] = []
    for tok in re.split(r"\s+", addr):
        tok = tok.strip()
        if len(tok) >= 2 and tok.endswith(("시", "군", "구", "동", "읍", "면", "리")):
            if tok not in hints:
                hints.append(tok)
            short = re.sub(r"(시|군|구|동|읍|면|리)$", "", tok)
            if len(short) >= 2 and short not in hints:
                hints.append(short)
    cat = (place.get("category") or "").strip()
    if cat and cat not in hints:
        hints.append(cat)
    for k in (place.get("keywords") or [])[:6]:
        k = str(k).strip()
        if k and k not in hints:
            hints.append(k)
    return hints


def _blog_exposure(bs, place: dict, area_exposure: list[dict], keyword: str, name: str,
                   caps: Path, shots: dict, log=print) -> list[dict]:
    """키워드별 네이버 블로그탭 상위 노출을 확인하고, 매칭된 상위 글은 강조 캡처를 남긴다."""
    kws = _blog_keywords(area_exposure, keyword)
    if not kws:
        return []
    target = place.get("name") or name or ""
    official = _blog_official_ids(place)
    hints = _blog_address_hints(place)
    out: list[dict] = []
    made = 0
    for idx, kw in enumerate(kws, 1):
        if idx > 1:
            time.sleep(2.5)   # 키워드를 연달아 조회하면 네이버가 막는 경우가 있어 간격을 둔다
        shot = (caps / f"blog_{idx}.jpg") if made < BLOG_SHOT_LIMIT else None
        try:
            res = bs.blog_search_and_mark(kw, target, official_blog_ids=official,
                                          address_hints=hints, shot_path=shot, limit=BLOG_RANK_LIMIT)
        except Exception as e:
            res = {"query": kw, "checked": 0, "matched": [], "best": None,
                   "screenshot": "", "note": f"{type(e).__name__}"}
        best = res.get("best")
        shot_key = ""
        if best and res.get("screenshot"):
            made += 1
            shot_key = f"blog_{idx}"
            shots[shot_key] = res["screenshot"]
        if best:
            out.append({"keyword": kw, "rank": best.get("rank"), "title": best.get("title") or "",
                        "author": best.get("author") or "", "url": best.get("url") or "",
                        "match_type": best.get("match_type") or "", "shot_key": shot_key,
                        "checked": res.get("checked") or 0,
                        "matched_count": len(res.get("matched") or [])})
            log(f"   블로그탭 노출: '{kw}' {best.get('rank')}위 ({best.get('author')})")
        else:
            out.append({"keyword": kw, "rank": None, "title": "", "author": "", "url": "",
                        "match_type": "", "shot_key": "", "checked": res.get("checked") or 0,
                        "matched_count": 0})
            if res.get("note"):
                log(f"   블로그탭 노출: '{kw}' 확인 못 함 · {res['note']}")
            else:
                log(f"   블로그탭 노출: '{kw}' 상위 {BLOG_RANK_LIMIT}위 내 확인 안 됨")
    return out


_AREA_ALIASES = {
    "강화": ["강화도", "강화"],
    "거제": ["거제도", "거제"],
    "울릉": ["울릉도", "울릉"],
    "제주": ["제주도", "제주"],
    "태안": ["태안", "안면도"],
    "부안": ["부안", "변산반도"],
    "옹진": ["옹진", "영흥도", "선재도"],
    "남해": ["남해"],
    "여수": ["여수"],
    "가평": ["가평", "청평"],
    "양평": ["양평"],
    "포천": ["포천"],
    "홍천": ["홍천"],
    "춘천": ["춘천"],
    "강릉": ["강릉", "경포대"],
    "속초": ["속초"],
    "양양": ["양양"],
    "평창": ["평창"],
    "경주": ["경주"],
}

_SIDO_SHORT = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북",
    "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주", "제주도": "제주",
}


def _short_admin(tok: str) -> str:
    if not tok:
        return ""
    if tok in _SIDO_SHORT:
        return _SIDO_SHORT[tok]
    if len(tok) <= 2:
        return tok
    return re.sub(r"(특별자치시|특별자치도|광역시|특별시|시|군|구|도)$", "", tok) or tok


def _area_keywords(addr: str, cat: str) -> list[str]:
    toks = [t for t in re.split(r"\s+", addr or "") if t]
    if not toks:
        return []
    sido = _SIDO_SHORT.get(toks[0], _short_admin(toks[0]))
    sigungu = toks[1] if len(toks) >= 2 else ""
    sigungu_short = _short_admin(sigungu) if sigungu else ""
    if sigungu_short in ("동구", "서구", "남구", "북구", "중구") and sido:
        sigungu_short = f"{sido} {sigungu_short}"
    eupmyeon = toks[2] if len(toks) >= 3 and toks[2].endswith(("읍", "면", "동")) else ""
    eupmyeon_short = re.sub(r"(읍|면|동)$", "", eupmyeon) if eupmyeon else ""

    regions: list[str] = []
    if sigungu_short in _AREA_ALIASES:
        regions.extend(_AREA_ALIASES[sigungu_short])
    if sido and sido in ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "제주") and sido not in regions:
        regions.append(sido)
    if sigungu_short and sigungu_short not in regions:
        regions.append(sigungu_short)
    if eupmyeon and eupmyeon not in regions:
        regions.append(eupmyeon)
    if eupmyeon_short and len(eupmyeon_short) >= 2 and eupmyeon_short not in regions:
        regions.append(eupmyeon_short)
    if sido and sido not in regions:
        regions.append(sido)

    out: list[str] = []
    for r in regions:
        kw = f"{r} {cat}".strip()
        if kw and kw not in out:
            out.append(kw)
    return out[:5]


def _region_of(addr: str) -> str:
    toks = [t for t in re.split(r"\s+", addr or "") if t]
    if len(toks) >= 2:
        return toks[1] if toks[0].endswith(("도", "시")) else toks[0]
    return ""


def _job_dir(name: str) -> Path:
    base = slug(name)
    stamp = now().strftime("%Y%m%d-%H%M%S")
    d = config.DATA / f"{base}-{stamp}"
    n = 2
    while d.exists():
        d = config.DATA / f"{base}-{stamp}-{n}"
        n += 1
    d.mkdir(parents=True, exist_ok=True)
    return d
