"""네이버 플레이스 히든 키워드 · 플레이스/실시간예약 순위 추적기.

애드로그처럼 플레이스 URL을 넣으면:
1. 지역(시·도/군·구/읍면/관광지) + 업종 + 대표키워드/특징 조합으로 노출 키워드를 자동 추출하고
2. 각 키워드별 플레이스 순위와 실시간예약(예약 가능 숙소 중) 순위, 상위 경쟁사 15곳을 조회하며
3. 날짜별 순위·방문자 리뷰·블로그 리뷰 추이를 로컬 JSON에 누적 저장한다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import adlog, collector, config, naver, searchad
from .util import is_lodging, now, search_category, to_int

TRACKER_DIR = config.DATA / "rank-tracker"

_FEATURE_HINTS = (
    "한옥", "독채", "풀빌라", "온수풀", "스파", "자쿠지", "애견", "반려견",
    "바베큐", "키즈", "가족", "커플", "오션뷰", "계곡", "글램핑", "감성"
)

_NEIGHBOR_REGIONS = {
    "강화도": ["강화", "김포", "인천"],
    "강화": ["강화도", "김포", "인천"],
    "김포": ["강화도", "강화"],
    "아산": ["천안", "충남", "예산"],
    "천안": ["아산", "충남"],
    "가평": ["청평", "춘천", "남양주"],
    "양평": ["홍천", "가평"],
    "양양": ["속초", "강릉"],
    "속초": ["양양", "고성"],
    "강릉": ["양양", "평창"],
    "태안": ["안면도", "서산"],
    "거제도": ["거제", "통영"],
    "경주": ["포항", "울산"],
    "여수": ["순천", "남해"],
}


def _dir() -> Path:
    TRACKER_DIR.mkdir(parents=True, exist_ok=True)
    return TRACKER_DIR


def _safe_pid(pid: str) -> str:
    return re.sub(r"[^0-9A-Za-z_-]", "", str(pid or ""))


def extract_keywords(place: dict, ugc_titles: list[str] | None = None) -> list[str]:
    addr = place.get("road_address") or place.get("address") or ""
    lodging = is_lodging(place)
    search_cat = search_category(place)
    area_kws = collector._area_keywords(addr, search_cat)

    # 읍·면 단위 유령 키워드는 제외하고 시·군·도 및 인접 도시만 사용
    regions: list[str] = []
    for ak in area_kws:
        r = ak.replace(f" {search_cat}", "").strip()
        if not r or r.endswith(("면", "읍", "동", "리")):
            continue
        if r not in regions:
            regions.append(r)
    if regions:
        for nb in _NEIGHBOR_REGIONS.get(regions[0], []):
            if nb not in regions:
                regions.append(nb)

    raw_tags = " ".join(place.get("keywords") or []) + " " + (place.get("description") or "") + " " + " ".join(ugc_titles or [])
    feats = [f for f in _FEATURE_HINTS if f in raw_tags] if lodging else [
        str(k).strip() for k in (place.get("keywords") or []) if str(k).strip() and str(k).strip() != search_cat
    ]

    kws: list[str] = []
    name = (place.get("name") or "").strip()
    if name:
        kws.append(name)

    # 1) 핵심 지역 + 업종 / 숙소 (가장 기본이므로 컷에 잘리지 않게 최우선 배치)
    suffixes = (search_cat, "숙소", f"{search_cat}추천") if lodging else (search_cat, f"{search_cat}추천")
    for reg in regions[:2]:
        for suffix in suffixes:
            for cand in (f"{reg}{suffix}", f"{reg} {suffix}"):
                if cand not in kws:
                    kws.append(cand)

    # 2) 핵심 지역 + 특징 조합 (업종 포함 + 업종 생략 형태 모두 추출: 예 강화도독채펜션, 강화도독채)
    for reg in regions[:2]:
        for feat in feats[:3]:
            tight = f"{reg}{feat}{search_cat}" if lodging else f"{reg}{feat}"
            spaced = f"{reg} {feat}{search_cat}" if lodging else f"{reg} {feat}"
            for cand in (tight, spaced):
                if cand not in kws:
                    kws.append(cand)
            if lodging:
                for cand in (f"{reg}{feat}", f"{reg} {feat}"):
                    if cand not in kws:
                        kws.append(cand)

    # 3) 확장 지역 + 핵심 특징
    for reg in regions[2:3]:
        for feat in feats[:2]:
            for cand in (f"{reg}{feat}{search_cat}", f"{reg} {feat}{search_cat}"):
                if cand not in kws:
                    kws.append(cand)

    return kws[:30]


def _booking_rank(items: list[dict], pid: str) -> int | None:
    bookable = [it for it in items if it.get("hasBooking")]
    for idx, it in enumerate(bookable, 1):
        if str(it.get("id")) == str(pid):
            return idx
    return None


def _load_record(pid: str) -> dict:
    fp = _dir() / f"{_safe_pid(pid)}.json"
    if fp.exists():
        try:
            return json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"pid": str(pid), "name": "", "url": "", "category": "", "address": "",
            "keywords": [], "dates": [], "history": {}, "latest_top": {}}


def _save_record(rec: dict) -> None:
    fp = _dir() / f"{_safe_pid(rec['pid'])}.json"
    fp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")


def _extract_pid_safe(place_url: str) -> str:
    s = (place_url or "").strip()
    if s.isdigit():
        return s
    m = re.search(r"/(?:place|accommodation|restaurant|cafe|hospital|beauty|hairshop|nailshop|bizes/place)/(\d+)", s)
    if m:
        return m.group(1)
    m2 = re.search(r"(\d{6,})", s)
    if m2:
        return m2.group(1)
    resolved = naver.resolve_place(s)
    return str(resolved["place_id"])


def sync_from_adlog(place_url: str, keywords: list[str] | None = None, log=print, re_extract: bool = False) -> dict:
    """네이버 직접 크롤링 없이 애드로그 공식 OpenAPI(1064)로 순위·리뷰·검색량·N1~N3을 동기화한다."""
    if not adlog.is_configured():
        raise adlog.AdlogError("설정에서 애드로그 API Key를 먼저 입력해 주세요. (회사 IP 보호를 위해 애드로그 API만 사용)")

    pid = _extract_pid_safe(place_url)
    rec = _load_record(pid)
    rec["pid"] = str(pid)
    rec["url"] = rec.get("url") or place_url
    rec["name"] = rec.get("name") or f"업체 {pid}"

    log(f"애드로그 OpenAPI 조회 중 · 업체 ID {pid}")
    existing_items: list[dict] = []
    for pg in (1, 2, 3):
        rows = adlog.get_keyword_list(page=pg, keyword2=pid)
        if not rows:
            break
        existing_items.extend(rows)
        if len(rows) < 30:
            break

    by_kw: dict[str, dict] = {}
    for row in existing_items:
        kw = re.sub(r"\s+", " ", str(row.get("keyword") or "").strip())
        if kw:
            by_kw[kw] = row

    req_kws = [re.sub(r"\s+", " ", k.strip()) for k in (keywords or []) if k and k.strip()]
    if req_kws:
        for kw in req_kws:
            if kw not in by_kw:
                log(f"애드로그 키워드 등록 · '{kw}'")
                created = adlog.create_keyword(kw, pid, memo=rec.get("name") or "")
                by_kw[kw] = {
                    "api_no": created.get("api_no"),
                    "keyword": kw,
                    "keyword2": pid,
                }
    elif not by_kw:
        raise adlog.AdlogError("애드로그에 등록된 키워드가 없습니다. 추적할 키워드를 입력하고 실행해 주세요.")

    api_nos = [it.get("api_no") for it in by_kw.values() if it.get("api_no")]
    if api_nos:
        try:
            log(f"애드로그 재검색 요청 중 ({len(api_nos)}개 키워드)…")
            adlog.research_keywords(api_nos)
        except Exception as e:
            log(f"재검색 요청 건너뜀 ({e})")

    kw_list = list(by_kw.keys())
    rec["keywords"] = kw_list[:30]
    volumes = rec.get("volumes") or {}
    history = rec.get("history") or {}

    for idx, (kw, meta) in enumerate(by_kw.items(), 1):
        api_no = meta.get("api_no")
        if not api_no:
            continue
        log(f"[{idx}/{len(by_kw)}] '{kw}' 순위 이력 동기화 중…")
        details = adlog.get_keyword_detail(api_no, page=1)
        for d in details:
            rdate = str(d.get("rank_date") or "").strip()
            if not rdate:
                continue
            rank_num = to_int(d.get("rank_num"))
            day_obj = history.setdefault(rdate, {
                "date": rdate,
                "checked_at": now().strftime("%Y-%m-%d %H:%M"),
                "visitor_reviews": to_int(d.get("visit_review_count")),
                "blog_reviews": to_int(d.get("blog_review_count")),
                "photos": 0,
                "ranks": {},
            })
            if to_int(d.get("visit_review_count")):
                day_obj["visitor_reviews"] = to_int(d.get("visit_review_count"))
            if to_int(d.get("blog_review_count")):
                day_obj["blog_reviews"] = to_int(d.get("blog_review_count"))
            day_obj["ranks"][kw] = {
                "place_rank": rank_num if rank_num > 0 else None,
                "booking_rank": None,
                "place_n1": d.get("place_n1"),
                "place_n2": d.get("place_n2"),
                "place_n3": d.get("place_n3"),
                "source": "adlog",
            }
            tot_vol = to_int(d.get("total_month_count"))
            if tot_vol:
                volumes[kw] = {
                    "pc": to_int(d.get("pc_month_count")),
                    "mobile": to_int(d.get("mo_month_count")),
                    "total": tot_vol,
                }

    rec["volumes"] = volumes
    rec["history"] = history
    rec["dates"] = sorted(history.keys(), reverse=True)[:180]
    _save_record(rec)
    log(f"애드로그 동기화 완료 · {rec['name']} · 키워드 {len(rec['keywords'])}개 · 날짜 {len(rec['dates'])}일")
    return rec


def run_check(place_url: str, keywords: list[str] | None = None, log=print, re_extract: bool = False) -> dict:
    return sync_from_adlog(place_url, keywords=keywords, log=log, re_extract=re_extract)
    resolved = naver.resolve_place(place_url)
    pid, ptype = resolved["place_id"], resolved["business_type"]
    rec = _load_record(pid)
    log(f"플레이스 정보 확인 중 ({pid})")
    place: dict = {}
    try:
        place = naver.fetch_place_facts(pid, ptype)
    except Exception as e:
        if rec.get("name"):
            log(f"플레이스 기본 정보 일시 제한 — 저장된 업체 정보로 순위 조회 계속 ({e})")
            place = {
                "name": rec.get("name") or "",
                "url": rec.get("url") or place_url,
                "category": rec.get("category") or "",
                "address": rec.get("address") or "",
                "business_type": rec.get("business_type") or ptype,
            }
        else:
            raise

    rec["pid"] = str(pid)
    rec["business_type"] = ptype
    rec["name"] = place.get("name") or rec.get("name") or f"업체 {pid}"
    rec["url"] = place.get("url") or rec.get("url") or place_url
    rec["category"] = place.get("category") or rec.get("category") or ""
    rec["address"] = place.get("road_address") or place.get("address") or rec.get("address") or ""

    kw_list = [re.sub(r"\s+", " ", k.strip()) for k in (keywords or []) if k and k.strip()]
    if not kw_list:
        if rec.get("keywords") and not re_extract:
            kw_list = [re.sub(r"\s+", " ", k.strip()) for k in rec["keywords"] if k and k.strip()]
        else:
            log("블로그 후기 제목에서 노출 키워드 단서 수집 중")
            ugc_titles = naver.fetch_ugc_titles(pid, ptype)
            kw_list = extract_keywords(place, ugc_titles=ugc_titles)
    # 중복 제거 (띄어쓰기가 다르면 별도 키워드로 유지)
    seen = set()
    uniq_kws = []
    for k in kw_list:
        if k not in seen:
            seen.add(k)
            uniq_kws.append(k)
    rec["keywords"] = uniq_kws[:30]

    today = now().strftime("%Y-%m-%d")
    day_ranks: dict[str, dict] = {}
    latest_top: dict[str, list] = rec.get("latest_top") or {}

    vols = searchad.fetch_volumes(rec["keywords"], log=log)
    if vols:
        rec["volumes"] = {**(rec.get("volumes") or {}), **vols}

    import time
    from . import browser as _br
    lodging = is_lodging({"category": rec.get("category") or "", "business_type": rec.get("business_type") or ptype})

    _pw_cm = None
    _pw_br = None
    _pw_page = None
    try:
        ok_pw, why_pw = _br._playwright_ok()
        if ok_pw:
            from playwright.sync_api import sync_playwright
            _pw_cm = sync_playwright().start()
            for ch in ("msedge", "chrome", None):
                try:
                    kw_l = {"headless": True, "args": _br.LAUNCH_ARGS}
                    if ch:
                        kw_l["channel"] = ch
                    _pw_br = _pw_cm.chromium.launch(**kw_l)
                    break
                except Exception:
                    continue
            if _pw_br:
                _pw_ctx = _pw_br.new_context(user_agent=_br.MOBILE_UA, viewport={"width": 412, "height": 915}, locale="ko-KR")
                _pw_ctx.add_init_script(_br.INIT_SCRIPT)
                _pw_page = _pw_ctx.new_page()
                try:
                    _pw_page.goto("https://m.search.naver.com/", wait_until="domcontentloaded", timeout=10000)
                    _pw_page.wait_for_timeout(400)
                except Exception:
                    pass
            elif lodging:
                log("안내: 브라우저 실행 실패(Edge/Chrome 확인 필요)")
        elif lodging:
            log(f"안내: 브라우저 비활성 ({why_pw})")
    except Exception as e:
        if lodging:
            log(f"안내: 브라우저 준비 실패 ({e})")
        _pw_page = None

    prev_hist = (rec.get("history") or {}).get(today) or {}
    prev_ranks = prev_hist.get("ranks") or {}
    urllib_blocked = False

    try:
        for idx_kw, kw in enumerate(rec["keywords"]):
            log(f"순위 조회 ({idx_kw + 1}/{len(rec['keywords'])}): {kw}")
            try:
                sec_urls = {"place_url": "", "booking_url": ""}
                items = []
                if not urllib_blocked:
                    try:
                        res = naver.search_places(kw, depth=300, target_pid=pid)
                        items = res.get("items") or []
                        if len(items) == 0:
                            urllib_blocked = True
                    except Exception:
                        urllib_blocked = True

                if not items and _pw_page is not None:
                    if urllib_blocked and idx_kw == 0:
                        log("  -> HTTP 요청 제한 감지, 브라우저 세션으로 우회 전환")
                    sec_urls = _br.find_search_section_urls(kw, _pw_page)
                    items = _br.scroll_place_list(
                        kw, depth=300, target_pid=pid,
                        ext_page=_pw_page, start_url=sec_urls.get("place_url") or None
                    )

                if len(items) == 0:
                    raise RuntimeError("네이버 검색 결과 0건(일시 접속 제한)")

                rk = naver.rank_of(items, pid)
                if lodging:
                    b_url = sec_urls.get("booking_url") or ""
                    brk, b_top15 = _br.scroll_booking_rank(
                        kw, target_pid=pid, depth=150,
                        target_name=rec.get("name") or "",
                        ext_page=_pw_page, preloaded_url=b_url
                    )
                    if b_top15:
                        rec.setdefault("latest_booking_top", {})[kw] = b_top15
                else:
                    brk = _booking_rank(items, pid)
                top15 = []
                for idx, it in enumerate(items[:15], 1):
                    s = naver.summarize_item(it)
                    s["rank"] = idx
                    top15.append(s)
                if top15:
                    latest_top[kw] = top15
                day_ranks[kw] = {"rank": rk, "booking_rank": brk, "total": len(items)}
            except Exception as e:
                log(f"  -> '{kw}' 일시 오류({e})")
                if kw in prev_ranks and (prev_ranks[kw].get("rank") is not None or prev_ranks[kw].get("booking_rank") is not None):
                    day_ranks[kw] = prev_ranks[kw]
                else:
                    day_ranks[kw] = {"rank": None, "booking_rank": None, "total": 0, "error": str(e)}
            if idx_kw < len(rec["keywords"]) - 1:
                time.sleep(1.0)
    finally:
        try:
            if _pw_br:
                _pw_br.close()
        except Exception:
            pass
        try:
            if _pw_cm:
                _pw_cm.stop()
        except Exception:
            pass

    rec["latest_top"] = latest_top
    rec["history"][today] = {
        "date": today,
        "checked_at": now().strftime("%Y-%m-%d %H:%M"),
        "visitor_reviews": to_int(place.get("review_visitor")) or prev_hist.get("visitor_reviews"),
        "blog_reviews": to_int(place.get("review_blog_cafe")) or prev_hist.get("blog_reviews"),
        "photos": to_int(place.get("photo_total")) or prev_hist.get("photos"),
        "ranks": day_ranks,
    }
    rec["dates"] = sorted(rec["history"].keys(), reverse=True)[:180]
    _save_record(rec)
    log(f"저장 완료 · {rec['name']} · 키워드 {len(rec['keywords'])}개")
    return rec


def list_tracked() -> list[dict]:
    out = []
    for fp in sorted(_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            rec = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        dates = rec.get("dates") or []
        latest = (rec.get("history") or {}).get(dates[0], {}) if dates else {}
        out.append({
            "pid": rec.get("pid"),
            "name": rec.get("name"),
            "category": rec.get("category"),
            "address": rec.get("address"),
            "url": rec.get("url"),
            "keyword_count": len(rec.get("keywords") or []),
            "last_checked": latest.get("checked_at") or "",
            "visitor_reviews": latest.get("visitor_reviews", 0),
            "blog_reviews": latest.get("blog_reviews", 0),
        })
    return out


def get_tracked(pid: str) -> dict:
    return _load_record(pid)


def delete_tracked(pid: str) -> bool:
    fp = _dir() / f"{_safe_pid(pid)}.json"
    if fp.exists():
        fp.unlink()
        return True
    return False
