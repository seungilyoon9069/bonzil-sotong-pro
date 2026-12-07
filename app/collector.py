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

from . import browser, config, maps, naver, net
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
    if not keyword:
        region = _region_of(place.get("road_address") or place.get("address") or "")
        cat = place.get("category") or "펜션"
        search_cat = "펜션" if "민박" in cat else cat
        keyword = f"{region} {search_cat}".strip()
        if "민박" in cat:
            log(f"   현재 업종이 '{cat}'이라 실제 손님 검색 기준인 '{keyword}'로 비교 검색합니다.")
        else:
            log(f"   키워드를 넣지 않아 '{keyword}'로 검색합니다.")
    try:
        search = naver.search_places(keyword, place.get("x"), place.get("y"), depth=100)
    except naver.PlaceError as e:
        log(f"   검색 실패: {e}")
        search = {"keyword": keyword, "items": [], "total_returned": 0}
    items = search["items"]
    rank = naver.rank_of(items, pid)
    stats = naver.market_stats(items)
    log(f"   상위 {len(items)}곳 확인 · 우리 순위 {rank or '없음'} · 리뷰 중간값 {stats.get('median_reviews', 0)}건")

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
        log("   카카오맵에서 같은 이름의 장소를 찾지 못했습니다.")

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
        "competitors": {"keyword": keyword, "rank_of_target": rank, "top": comps},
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
