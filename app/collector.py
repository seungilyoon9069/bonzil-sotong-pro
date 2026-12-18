"""1단계 자동 수집 실행기.

플레이스·예약·경쟁사·시장 통계·카카오맵·구글 지도·화면 캡처를 한 번에 모은다.
브라우저가 없거나 캡처가 막혀도 나머지는 계속 진행하고, 못 한 것은 그대로 기록한다.

안전 모드(2026-12-18~):
- 키워드 순위·주변 키워드 노출·검색량·플레이스 업체 수는 애드로그(adlog.kr) OpenAPI로만 확인한다.
  쿠키 없는 urllib 로 search.naver.com / place/list 를 직접 부르지 않는다(키가 없으면 미수집·안내).
- 네이버 플레이스·예약·블로그탭 화면은 실제 Chrome(Playwright)으로 한 건씩 순차로 열고,
  연달아 열 때마다 2.0~4.5초 무작위로 쉰다(병렬 요청 없음).
"""
from __future__ import annotations

import contextlib
import json
import random
import re
import time
import urllib.parse
from pathlib import Path

from . import adlog, browser, config, maps, naver, net, searchad
from .util import date_label, is_lodging, now, search_category, slug, to_int

RECENT_REUSE_MIN = 15   # 같은 업체를 이 시간(분) 안에 수집했다면 그 결과를 그대로 쓴다
SAFE_DELAY_RANGE = (2.0, 4.5)   # 사람 속도: 연속 요청 사이 무작위 대기(초)
BROWSER_APOLLO_JS = "() => !!window.__APOLLO_STATE__"


class CollectError(Exception):
    pass


def _norm_kw(k) -> str:
    return re.sub(r"\s+", " ", str(k or "").strip())


def _human_pause(log=print) -> None:
    """브라우저 없이 HTTP로 바로 읽는 드문 경우에도 사람처럼 2.0~4.5초 쉰다."""
    wait = random.uniform(*SAFE_DELAY_RANGE)
    log(f"   ⋅ 사람 속도 대기 {wait:.1f}초")
    try:
        time.sleep(wait)
    except Exception:
        pass


def _parse_target(target: str) -> tuple[str, str]:
    """플레이스 주소에서 (플레이스 번호, 업종 경로)만 뽑는다 — 네트워크 요청 없음."""
    s = (target or "").strip()
    if re.fullmatch(r"\d{5,}", s):
        return s, ""
    u = s if s.startswith("http") else "https://" + s
    try:
        path = urllib.parse.urlparse(u).path
    except Exception:
        path = ""
    return naver._place_id_from(u), naver._type_from_path(path)


def _pick_competitors(items: list[dict], pid: str, count: int = 3) -> list[dict]:
    """(예전 검색 결과 호환용) 상위 목록에서 비교 대상을 고른다. 안전 모드 수집은 애드로그를 쓴다."""
    out = []
    target = None
    for it in items:
        if str(it.get("id")) == str(pid):
            target = it
            break
    target_addr = (target or {}).get("roadAddress") or ""

    def score(it):
        s = 0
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


def _recent_collect(pid: str, keyword: str, homepage: str, log=print) -> dict | None:
    """같은 업체를 방금(15분 안) 수집한 결과가 있고 캡처 파일도 남아 있으면 그대로 돌려준다.

    진단 리포트를 뽑은 직후 관리 리포트를 뽑는 경우처럼 같은 업체를 연달아 돌릴 때
    다시 수집하지 않아 바로 끝난다. 오래됐거나 파일이 빠졌으면 새로 수집한다.
    """
    root = Path(config.DATA)
    if not root.exists():
        return None
    cutoff = time.time() - RECENT_REUSE_MIN * 60
    cands = []
    for d in root.iterdir():
        f = d / "collected.json"
        try:
            if d.is_dir() and f.exists() and f.stat().st_mtime >= cutoff:
                cands.append((f.stat().st_mtime, f))
        except OSError:
            continue
    for _, f in sorted(cands, reverse=True):
        try:
            facts = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        p = facts.get("place") or {}
        inp = facts.get("input") or {}
        if str(p.get("place_id")) != str(pid):
            continue
        if keyword and (inp.get("keyword") or "").strip() != keyword:
            continue
        if (inp.get("homepage_url") or "").strip() != (homepage or "").strip():
            continue
        shots = facts.get("screenshots") or {}
        if not shots or any(not Path(v).exists() for v in shots.values()):
            continue
        if not facts.get("blog_exposure"):
            continue
        log(f"   {RECENT_REUSE_MIN}분 안에 같은 업체를 수집한 기록이 있어 그대로 씁니다 · {f.parent}")
        log("   (화면을 새로 찍으려면 '새로 수집'을 체크하고 다시 실행해 주세요.)")
        return facts
    return None


# ---------------------------------------------------------------- 안전 모드 도우미 (애드로그·실제 Chrome)
def _adlog_keyword_ranks(pid: str, keywords: list[str], memo: str = "", log=print) -> tuple[dict, str]:
    """키워드별 플레이스 순위를 애드로그 OpenAPI만으로 조회한다.

    등록돼 있지 않은 키워드는 애드로그에 등록(createKeyword)한 뒤 재검색을 요청하고,
    getKeywordListDetail 의 가장 최근 기록(rank_num·리뷰수·월간 검색량·업체수·N1~N3)을 읽는다.
    반환: ({정규화 키워드: 최신 상세}, 안내문). 실패해도 예외 없이 빈 값과 이유를 돌려준다.
    """
    out: dict[str, dict] = {}
    kws = []
    for k in keywords or []:
        nk = _norm_kw(k)
        if nk and nk not in kws:
            kws.append(nk)
    if not kws:
        return out, ""
    if not adlog.is_configured():
        return out, ("애드로그 API Key가 설정되지 않아 키워드 순위·주변 키워드 노출을 확인하지 않았습니다. "
                     "설정 → 애드로그 API Key를 입력하면 다음 수집부터 순위가 자동으로 채워집니다.")
    try:
        rows = adlog.list_keyword_rows(keyword2=pid)
    except adlog.AdlogError as e:
        return out, f"애드로그 키워드 목록 조회 실패로 순위를 확인하지 못했습니다 · {e}"

    by_kw: dict[str, dict] = {}
    for r in rows:
        k = _norm_kw(r.get("keyword"))
        if k:
            by_kw[k] = r

    api_by_kw: dict[str, object] = {}
    notes: list[str] = []
    for kw in kws:
        row = by_kw.get(kw)
        api_no = (row or {}).get("api_no")
        if not api_no:
            try:
                created = adlog.create_keyword(kw, pid, memo=(memo or "")[:60])
                api_no = created.get("api_no")
                log(f"   애드로그 키워드 등록 · '{kw}'")
            except adlog.AdlogError as e:
                msg = str(e)
                if "9002" in msg or "9005" in msg:
                    msg = "애드로그 등록 슬롯이 가득 차 키워드를 더 등록하지 못했습니다. (기존 등록 키워드 정리 필요)"
                log(f"   애드로그 키워드 등록 실패 '{kw}' · {msg}")
                notes.append(f"'{kw}' 애드로그 등록 실패: {msg}")
                continue
        if api_no:
            api_by_kw[kw] = api_no

    if api_by_kw:
        try:
            adlog.research_keywords(list(api_by_kw.values()))
        except adlog.AdlogError as e:
            log(f"   애드로그 재검색 요청 건너뜀 · {e}")

    for kw, api_no in api_by_kw.items():
        try:
            det = adlog.latest_detail(api_no)
        except adlog.AdlogError as e:
            log(f"   애드로그 순위 조회 실패 '{kw}' · {e}")
            notes.append(f"'{kw}' 순위 조회 실패: {e}")
            continue
        if det:
            d = dict(det)
            d["keyword"] = kw
            d["api_no"] = api_no
            out[kw] = d
        else:
            log(f"   '{kw}' 애드로그 순위 집계 전(신규 등록 직후에는 잠시 뒤 반영)")
    return out, " ".join(notes)


def _adlog_competitor_candidates(keyword: str, pid: str, log=print) -> list[dict]:
    """애드로그에 같은 키워드로 함께 등록된 다른 업체를 경쟁사 후보로 모은다(네이버 검색 크롤링 없음)."""
    nk = _norm_kw(keyword)
    if not nk or not adlog.is_configured():
        return []
    try:
        rows = adlog.list_keyword_rows(keyword=nk)
    except adlog.AdlogError as e:
        log(f"   애드로그 경쟁사 후보 조회 실패 · {e}")
        return []
    out: list[dict] = []
    seen = {str(pid)}
    for r in rows:
        if _norm_kw(r.get("keyword")) != nk:
            continue
        rpid = str(r.get("place_id") or "").strip()
        if not rpid or rpid in seen:
            continue
        seen.add(rpid)
        out.append({"id": rpid, "name": r.get("place_name") or f"업체 {rpid}",
                    "api_no": r.get("api_no"), "month_count": to_int(r.get("month_count"))})
    return out


def _competitor_from_adlog(cand: dict, log=print) -> dict:
    """애드로그 후보 1곳을 비교표 기본 형식으로. 순위·리뷰 수는 애드로그 상세에서 채운다."""
    d = {
        "id": str(cand.get("id") or ""), "name": cand.get("name") or "", "category": "",
        "distance": "", "address": "", "full_address": "", "phone": "", "virtual_phone": "",
        "visitor_reviews": 0, "score": None, "blog_reviews": 0, "photos": 0,
        "has_booking": False, "has_talktalk": False, "coupon": False, "has_npay": False,
        "booking_url": "", "new_opening": False, "detail_ok": False, "source": "adlog", "rank": None,
    }
    api_no = cand.get("api_no")
    if api_no:
        try:
            det = adlog.latest_detail(api_no)
        except adlog.AdlogError as e:
            det = {}
            log(f"   애드로그 경쟁사 상세 실패 · {cand.get('name')} · {e}")
        if det:
            rnum = to_int(det.get("rank_num"))
            d["rank"] = rnum if rnum > 0 else None
            d["visitor_reviews"] = to_int(det.get("visit_review_count"))
            d["blog_reviews"] = to_int(det.get("blog_review_count"))
            d["new_opening"] = bool(to_int(det.get("newopen")))
            d["rank_date"] = str(det.get("rank_date") or "")
    return d


def _resolve_target(target: str, bs, log=print) -> tuple[dict, str]:
    """(플레이스 기본 {'place_id','business_type'}, 미리 받은 홈 HTML).

    주소에 번호·업종이 있으면 네트워크 요청 없이 바로 읽는다. 짧은 주소(naver.me 등)나
    숫자 ID 만 있으면 실제 Chrome 화면으로 확인한다. 브라우저가 없을 때만 HTTP를 쓴다.
    """
    s = (target or "").strip()
    if not s:
        raise CollectError("네이버 플레이스 주소를 넣어 주세요.")
    pid, ptype = _parse_target(s)
    if pid and ptype:
        return {"place_id": pid, "business_type": ptype}, ""

    if bs is not None and bs.ok:
        if not pid:
            url = s if s.startswith("http") else "https://" + s
            final, html_text = bs.url_and_html(url, mobile=True, wait_js=BROWSER_APOLLO_JS,
                                               wait_timeout_ms=9000)
            pid = naver._place_id_from(final or "")
            ptype = ptype or naver._type_from_path(urllib.parse.urlparse(final or "").path)
            if not pid and html_text:
                m = re.search(r"place\.naver\.com/([a-z]+)/(\d{5,})", html_text)
                if m:
                    ptype, pid = m.group(1), m.group(2)
                else:
                    m = re.search(r'"placeId"\s*:\s*"?(\d{5,})', html_text)
                    if m:
                        pid = m.group(1)
            if pid and ptype:
                home = html_text if naver._is_place_page(html_text) else ""
                return {"place_id": pid, "business_type": ptype}, home
        if pid:
            order = [ptype] if ptype else []
            order += [t for t in ("accommodation", "restaurant", "place") if t not in order]
            for t in order:
                h = bs.html(f"https://m.place.naver.com/{t}/{pid}/home", mobile=True,
                            wait_js=BROWSER_APOLLO_JS, wait_timeout_ms=9000)
                if h and naver._is_place_page(h):
                    return {"place_id": pid, "business_type": t}, h
            raise CollectError(f"플레이스 {pid} 페이지를 열지 못했습니다. 잠시 뒤 다시 시도해 주세요.")

    # 브라우저를 못 쓸 때만 쓰는 보조 경로: 플레이스 주소 확인용 최소 HTTP 요청 1회
    _human_pause(log)
    try:
        resolved = naver.resolve_place(target)
    except naver.PlaceError as e:
        raise CollectError(str(e)) from e
    return {"place_id": resolved["place_id"], "business_type": resolved["business_type"]}, ""


def _fetch_place_facts_safe(pid: str, ptype: str, bs, home_html: str, log=print) -> dict:
    """플레이스 공개 정보. 실제 Chrome으로 홈·소식 화면을 열어 HTML을 해석한다.

    브라우저가 없거나 화면 해석이 안 될 때만 HTTP로 최소 확인한다(플레이스 주소 자체의 기본 정보).
    """
    if bs is not None and bs.ok:
        if not home_html:
            home_html = bs.html(f"https://m.place.naver.com/{ptype}/{pid}/home", mobile=True,
                                wait_js=BROWSER_APOLLO_JS, wait_timeout_ms=9000)
        if home_html and naver._is_place_page(home_html):
            feed_html = bs.html(f"https://m.place.naver.com/{ptype}/{pid}/feed", mobile=True,
                                wait_js=BROWSER_APOLLO_JS, wait_timeout_ms=7000)
            news = naver.parse_news(feed_html) if feed_html else []
            try:
                return naver.parse_place_facts(home_html, pid, ptype, news=news)
            except naver.PlaceError as e:
                log(f"   브라우저 화면 해석 실패 · {e}")
    log("   브라우저로 플레이스 화면을 열지 못해 HTTP로 최소 확인합니다.")
    _human_pause(log)
    return naver.fetch_place_facts(pid, ptype)


def _browser_competitor_detail(bs, base: dict, *, lodging: bool = True, log=print) -> dict:
    """경쟁사 1곳의 플레이스 화면을 실제 Chrome으로 열어 상세를 합친다(한 번에 한 곳)."""
    if bs is None or not bs.ok:
        return base
    cid = str(base.get("id") or "")
    if not cid:
        return base
    order = ["accommodation", "restaurant", "place"] if lodging else ["restaurant", "accommodation", "place"]
    for t in order:
        h = bs.html(f"https://m.place.naver.com/{t}/{cid}/home", mobile=True,
                    wait_js=BROWSER_APOLLO_JS, wait_timeout_ms=7000)
        if h and naver._is_place_page(h):
            try:
                facts = naver.parse_place_facts(h, cid, t, news=[])
                out = naver.competitor_from_facts(base, facts)
                out["source"] = "adlog+chrome"
                return out
            except naver.PlaceError:
                continue
    return base


def collect(payload: dict | None = None, log=print, work_dir: Path | None = None, **kwargs) -> dict:
    """1단계 수집. payload dict 또는 collect(place_url=..., name=..., keyword=...) 모두 받는다."""
    t0 = time.time()
    payload = dict(payload or {})
    for k, v in kwargs.items():
        if k == "name":
            payload.setdefault("business_name", v)
        else:
            payload.setdefault(k, v)
    target = (payload.get("place_url") or "").strip()
    keyword = (payload.get("keyword") or "").strip()
    business_name = (payload.get("business_name") or "").strip()
    homepage = (payload.get("homepage_url") or "").strip()
    warnings: list[str] = []

    cap = browser.capabilities()
    with contextlib.ExitStack() as stack:
        bs = None
        if cap["mode"] != "none":
            bs = stack.enter_context(browser.BrowserSession(
                log=log, human_delay=True, delay_range=SAFE_DELAY_RANGE))
            if not bs.ok:
                log(f"   브라우저를 띄우지 못했습니다 · {bs.note}")
                bs = None
        log("   안전 모드 · 네이버 화면은 실제 Chrome으로 한 건씩, 연달아 열 때마다 2.0~4.5초 무작위 대기")

        log("1/7 · 네이버 플레이스 주소 확인")
        resolved, home_html = _resolve_target(target, bs, log)
        pid = resolved["place_id"]
        ptype = resolved["business_type"]
        log(f"   플레이스 번호 {pid} · 업종 {ptype}")

        if not payload.get("force_refresh"):
            cached = _recent_collect(pid, keyword, homepage, log)
            if cached:
                facts = json.loads(json.dumps(cached))
                facts["input"]["elapsed_sec"] = round(time.time() - t0, 1)
                facts["input"]["reused"] = True
                facts["input"]["reused_from"] = cached.get("work_dir")
                log(f"7/7 · 최근 수집 데이터 재사용 ({facts['input']['elapsed_sec']}초) · 저장 {facts.get('work_dir')}")
                return facts

        log("2/7 · 플레이스 공개 정보 수집 (실제 Chrome 화면)")
        try:
            place = _fetch_place_facts_safe(pid, ptype, bs, home_html, log)
        except naver.PlaceError as e:
            raise CollectError(str(e)) from e
        name = business_name or place.get("name") or "진단대상"
        if business_name and place.get("name") and business_name != place.get("name"):
            log(f"   입력한 업체명({business_name})과 플레이스 상호({place['name']})가 다릅니다. 플레이스 상호를 기준으로 합니다.")
        log(f"   {place.get('name')} · 사진 {place.get('photo_total')}장 · 방문자 리뷰 {place.get('review_visitor')}건")

        log("3/7 · 애드로그 API로 키워드 순위·주변 키워드 노출 확인")
        addr_for_kw = place.get("road_address") or place.get("address") or ""
        lodging = is_lodging(place)
        cat = place.get("category") or ("펜션" if lodging else "업체")
        search_cat = search_category(place)
        area_kws = [
            k for k in _area_keywords(addr_for_kw, search_cat)
            if not k.replace(f" {search_cat}", "").strip().endswith(("면", "읍", "동", "리"))
        ]
        # 업체 특징 조합 키워드도 함께 수집(숙박업은 한옥·독채·풀빌라 등, 일반 업종은 대표키워드)
        raw_tags = " ".join(place.get("keywords") or []) + " " + (place.get("description") or "") + " " + (place.get("name") or "")
        base_reg = area_kws[0].replace(f" {search_cat}", "").strip() if area_kws else ""
        if base_reg:
            if lodging:
                for feat in ("한옥", "독채", "풀빌라", "온수풀", "스파", "자쿠지", "애견", "키즈", "감성"):
                    if feat in raw_tags:
                        fk = f"{base_reg}{feat}{search_cat}"
                        if fk not in area_kws:
                            area_kws.append(fk)
            else:
                for kw in (place.get("keywords") or [])[:4]:
                    kw_s = str(kw).strip()
                    if kw_s and kw_s != search_cat:
                        fk = f"{base_reg} {kw_s}"
                        if fk not in area_kws:
                            area_kws.append(fk)
        if not keyword:
            keyword = area_kws[0] if area_kws else f"{_region_of(addr_for_kw)} {search_cat}".strip()
            if lodging and "민박" in cat:
                log(f"   현재 업종이 '{cat}'이라 실제 손님 검색 기준인 '{keyword}'로 비교 검색합니다.")
            else:
                log(f"   키워드를 넣지 않아 '{keyword}'로 검색합니다.")
        if keyword and keyword not in area_kws:
            area_kws = [keyword] + area_kws
        area_kws = area_kws[:8]

        ranks, adlog_note = _adlog_keyword_ranks(pid, area_kws, memo=name, log=log)
        if adlog_note:
            log(f"   {adlog_note}")
            warnings.append(adlog_note)

        area_exposure: list[dict] = []
        for kw in area_kws:
            d = ranks.get(_norm_kw(kw)) or {}
            rnum = to_int(d.get("rank_num"))
            area_exposure.append({
                "keyword": kw,
                "rank": rnum if rnum > 0 else None,
                # 애드로그 OpenAPI는 실시간예약 탭 별도 순위를 제공하지 않는다.
                "booking_rank": None,
                "total": to_int(d.get("place_count")),
                "monthly_volume": to_int(d.get("total_month_count")),
                "rank_date": str(d.get("rank_date") or ""),
                "place_n1": d.get("place_n1"), "place_n2": d.get("place_n2"), "place_n3": d.get("place_n3"),
                "source": "adlog" if d else "none",
            })
        vols = searchad.fetch_volumes([e["keyword"] for e in area_exposure])
        for e in area_exposure:
            if vols.get(e["keyword"]):
                e["monthly_volume"] = vols[e["keyword"]]
        area_exposure.sort(key=lambda e: min(e.get("rank") or 9999, e.get("booking_rank") or 9999))
        rank = next((e["rank"] for e in area_exposure if e["keyword"] == keyword), None)
        if ranks:
            log(f"   애드로그 확인 · '{keyword}' 순위 {('' + str(rank) + '위') if rank else '미집계'} · "
                f"플레이스 업체 수 {to_int((ranks.get(_norm_kw(keyword)) or {}).get('place_count'))}곳")
        if len(area_exposure) > 1:
            summary_exp = " · ".join(
                f"{e['keyword']} {e['rank']}위" if e["rank"] else f"{e['keyword']} 미집계"
                for e in area_exposure
            )
            log(f"   주변 지역 키워드 노출: {summary_exp}")

        stats: dict = {}
        main_info = ranks.get(_norm_kw(keyword)) or {}
        if main_info:
            stats = {
                "place_count": to_int(main_info.get("place_count")),
                "source": "adlog",
                "note": ("애드로그 API에서 제공하는 키워드 업체 수·월간 검색량만 반영했습니다. "
                         "상위 업체 분포 통계(안심번호·톡톡·쿠폰·예약 비율, 방문자 리뷰 중간값)는 "
                         "애드로그 API가 제공하지 않아 이번 수집에서 확인하지 않았습니다."),
            }

        comps: list[dict] = []
        cand_count = max(0, config.as_int("COMPETITOR_COUNT", 3))
        cands = _adlog_competitor_candidates(keyword, pid, log)[:cand_count]
        for cand in cands:
            d = _competitor_from_adlog(cand, log)
            if d:
                comps.append(d)
                log(f"   경쟁사 후보(애드로그 등록 기준): {d['name']} ({d.get('rank') or '-'}위, 방문자 리뷰 {d.get('visitor_reviews')}건)")
        if comps:
            comp_note = (f"경쟁사 비교는 애드로그에 '{keyword}' 키워드로 함께 등록된 업체 {len(comps)}곳을 기준으로 했습니다. "
                         "순위·리뷰 수는 애드로그 API, 나머지 항목은 실제 플레이스 화면에서 확인했습니다.")
        else:
            comp_note = ("이번 수집은 애드로그 API로 키워드 순위·검색량을 확인했습니다. "
                         "애드로그에 같은 키워드로 함께 등록된 다른 업체가 없어 경쟁 업체 비교표는 비워 두었습니다.")
            log("   애드로그에 같은 키워드로 함께 등록된 다른 업체가 없어 경쟁사 비교는 비워 둡니다.")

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
        if bs is None:
            log("   브라우저가 없어 화면 캡처와 구글 지도 확인을 건너뜁니다. (PDF 생성도 불가)")
        else:
            # 구글 지도: 화면 글자에서 업체 블록을 찾고, 같은 화면을 그대로 캡처한다.
            try:
                q = urllib.parse.quote(place.get("name") or name)
                p = caps / "google.jpg"
                gtext, gshot = bs.text_and_shot(
                    f"https://www.google.com/maps/search/{q}?hl=ko", p, mobile=False,
                    wait_js=bs._js_google_ready(), wait_timeout_ms=6000, settle_ms=500)
                google = maps.parse_google_text(gtext, place.get("name") or name, place.get("road_address") or "")
                if google.get("found"):
                    log(f"   구글 지도: {google.get('name')} / {google.get('category')} / 리뷰 {google.get('reviews') or '표기 없음'}")
                else:
                    log("   구글 지도에서 같은 업체 블록을 찾지 못했습니다.")
                if gshot:
                    shots["google"] = str(p)
            except Exception as e:
                log(f"   구글 지도 확인 실패 · {type(e).__name__}")
            # 카카오맵 캡처
            try:
                q = urllib.parse.quote(place.get("name") or name)
                p = caps / "kakao.jpg"
                if bs.shot(f"https://map.kakao.com/?q={q}", p, mobile=False,
                           wait_js=bs._js_text_len(800), wait_timeout_ms=5000, settle_ms=400):
                    shots["kakao"] = str(p)
            except Exception as e:
                log(f"   카카오맵 캡처 실패 · {type(e).__name__}")
            # 플레이스 탭(핵심 내용이 실제로 그려지는 순간 바로 캡처)
            place_name = place.get("name") or name
            for tab, key, scroll, click, need_len in (("home", "home", 0, "", 520),
                                                      ("information", "info", 0, "소개", 800),
                                                      ("review", "review", 0, "", 900)):
                try:
                    p = caps / f"place_{key}.jpg"
                    if bs.shot(f"https://m.place.naver.com/{ptype}/{pid}/{tab}", p, mobile=True,
                               wait_js=bs._js_place_ready(place_name, min_len=need_len),
                               wait_timeout_ms=9000,
                               scroll_y=scroll, click_text=click, settle_ms=450,
                               place_name=place_name):
                        shots[key] = str(p)
                        log(f"   플레이스 {tab} 화면 저장")
                    else:
                        log(f"   플레이스 {tab} 화면을 저장하지 못했습니다(화면이 끝까지 그려지지 않음 · 접근 제한일 수 있음).")
                except Exception as e:
                    log(f"   플레이스 {tab} 캡처 실패 · {type(e).__name__}")
            # 블로그 리뷰 실시간 건수 확인 (/review/ugc)
            try:
                ugc_txt = bs.text(f"https://m.place.naver.com/{ptype}/{pid}/review/ugc",
                                  mobile=True,
                                  wait_js="() => /리뷰\\s*[0-9]/.test(document.body ? document.body.innerText : '')",
                                  wait_timeout_ms=5000, click_text="블로그 리뷰")
                m_ugc = re.search(r"리뷰\s*([0-9,]+)", ugc_txt or "")
                if m_ugc:
                    live_blog = to_int(m_ugc.group(1))
                    if live_blog > to_int(place.get("review_blog_cafe")):
                        place["review_blog_cafe"] = live_blog
                        log(f"   블로그 리뷰 실시간 확인: {live_blog}건")
                else:
                    log("   블로그 리뷰 실시간 건수는 화면에서 확인하지 못했습니다(플레이스 값 사용).")
            except Exception:
                pass
            # 네이버 블로그탭 상위 노출 (업체 블로그 글이 몇 번째에 뜨는지 + 강조 캡처)
            try:
                blog_exposure = _blog_exposure(bs, place, area_exposure, keyword, name, caps, shots, log)
            except Exception as e:
                blog_exposure = []
                log(f"   블로그탭 노출 확인 실패 · {type(e).__name__}: {e}")
            # 네이버 예약 화면(한 번 연 화면에서 글자와 캡처를 함께)
            bid = (place.get("booking") or {}).get("business_id")
            if bid:
                try:
                    url = f"https://m.booking.naver.com/booking/3/bizes/{bid}"
                    p = caps / "booking.jpg"
                    booking_text, bok = bs.text_and_shot(url, p, mobile=True,
                                                         wait_js=bs._js_text_len(60),
                                                         wait_timeout_ms=4000, settle_ms=350)
                    if bok:
                        shots["booking"] = str(p)
                except Exception as e:
                    log(f"   예약 화면 확인 실패 · {type(e).__name__}")
            # 경쟁사 상세(애드로그 후보가 있을 때만) — 실제 Chrome으로 한 곳씩 연다
            if comps:
                log("   경쟁사 플레이스 화면 확인 (한 곳씩)")
            for i, d in enumerate(comps):
                try:
                    comps[i] = _browser_competitor_detail(bs, d, lodging=lodging, log=log)
                    cd = comps[i]
                    log(f"   비교: {cd.get('name')} ({cd.get('rank') or '-'}위, 리뷰 {cd.get('visitor_reviews')}건)")
                except Exception as e:
                    log(f"   경쟁사 화면 확인 실패 · {d.get('name')} · {type(e).__name__}")

        facts = {
            "input": {
                "business_name": name,
                "place_url": target,
                "homepage_url": homepage,
                "keyword": keyword,
                "collected_at": now().isoformat(),
                "collected_at_text": date_label(),
                "elapsed_sec": 0,
                "safe_mode": True,
                "rank_source": "adlog",
            },
            "place": place,
            "competitors": {"keyword": keyword, "rank_of_target": rank, "top": comps,
                            "area_exposure": area_exposure, "source": "adlog",
                            "booking_rank_available": False, "note": comp_note},
            "blog_exposure": blog_exposure,
            "market": stats,
            "kakao": kakao,
            "google": google,
            "homepage_audit": site,
            "screenshots": shots,
            "booking_text": (booking_text or "")[:3000],
            "errors": list(warnings),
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
BLOG_SHOT_LIMIT = 2             # 리포트에 넣는 강조 캡처 — 상위 1~2장만
BLOG_SHOT_TRIES = 4             # 위쪽 키워드 캡처가 실패하면 다음 순위까지 넘어가며 시도(최대 4개 후보)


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
    """키워드별 네이버 블로그탭 상위 노출을 확인하고, 상위 1~2개 글만 강조 캡처를 남긴다.

    1단계 — 모든 키워드를 캡처 없이(주로 HTTP) 읽어 노출 순위를 먼저 확정한다.
    2단계 — 노출된 것 중 순위가 높은 글부터 최대 BLOG_SHOT_LIMIT장만 화면에서 강조 캡처한다.
    (예전에는 키워드 순서대로 8장을 찍다가 위쪽 키워드 캡처가 실패하면
     하위 순위 사진 한 장만 리포트에 남았다. 사용자 지시: "사진은 한 두장이면 되고 상위에 있는걸 보여주게")
    """
    kws = _blog_keywords(area_exposure, keyword)
    if not kws:
        return []
    target = place.get("name") or name or ""
    official = _blog_official_ids(place)
    hints = _blog_address_hints(place)
    out: list[dict] = []
    bests: dict[str, dict] = {}

    # 1단계: 순위 확인 (shot_path=None → 강조 캡처는 하지 않지만 실제 Chrome으로 목록을 연다)
    # 키워드를 연달아 열 때의 랜덤 대기(2.0~4.5초)는 BrowserSession._pace 가 넣는다(병렬 요청 없음).
    for idx, kw in enumerate(kws, 1):
        try:
            res = bs.blog_search_and_mark(kw, target, official_blog_ids=official,
                                          address_hints=hints, shot_path=None,
                                          limit=BLOG_RANK_LIMIT)
        except Exception as e:
            res = {"query": kw, "checked": 0, "matched": [], "best": None,
                   "screenshot": "", "note": f"{type(e).__name__}"}
        best = res.get("best")
        if best:
            bests[kw] = best
            out.append({"keyword": kw, "rank": best.get("rank"), "title": best.get("title") or "",
                        "author": best.get("author") or "", "url": best.get("url") or "",
                        "match_type": best.get("match_type") or "", "shot_key": "",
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

    # 2단계: 순위가 높은 글부터 강조 캡처 (1위가 실패하면 다음 순위로 넘어가 2장을 채운다)
    hits = sorted([b for b in out if b.get("rank")], key=lambda b: b.get("rank") or 9999)
    made = 0
    tries = 0
    for b in hits:
        if made >= BLOG_SHOT_LIMIT or tries >= BLOG_SHOT_TRIES:
            break
        tries += 1
        kw = b.get("keyword") or ""
        shot = caps / f"blog_{made + 1}.jpg"
        try:
            cap = bs.blog_capture_hit(kw, target, bests.get(kw) or {}, shot)
        except Exception as e:
            cap = {"screenshot": "", "note": f"{type(e).__name__}", "rank": b.get("rank")}
        if cap.get("screenshot"):
            made += 1
            key = f"blog_{made}"
            shots[key] = cap["screenshot"]
            b["shot_key"] = key
            if cap.get("rank"):
                b["rank"] = cap["rank"]
            log(f"   블로그탭 캡처: '{kw}' {b.get('rank')}위 저장")
        else:
            log(f"   블로그탭 캡처 실패: '{kw}' {b.get('rank')}위 · {cap.get('note') or '이유 미상'}")
    if made < BLOG_SHOT_LIMIT and hits:
        log(f"   블로그탭 캡처 {made}장만 저장했습니다(상위 노출 글의 화면을 열지 못함).")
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
