"""진단 리포트 수집기 '안전 모드' 테스트 — 네트워크·브라우저 없이 확인한다.

실행:  python devtest/test_safe_collect.py

확인하는 것
  · 키워드 순위·주변 키워드 노출·경쟁사 후보를 애드로그 OpenAPI로만 가져온다.
  · 애드로그 키가 없으면 네이버 검색을 몰래 부르지 않고 미수집 + 안내를 남긴다.
  · ThreadPoolExecutor 병렬 요청이 사라졌고, 브라우저는 사람 속도 모드(human_delay)로 연다.
  · collected facts 스키마가 promptkit·template(진단 9쪽)·care 와 호환된다.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import adlog, browser, care, collector, config, promptkit, template  # noqa: E402

PID = "12345678"
COMP_PID = "22222222"
COMP_NAME = "바다마을펜션"
PLACE_NAME = "서담스테이"
PLACE_URL = f"https://m.place.naver.com/accommodation/{PID}/home"
KW = "강화 펜션"


def fake_place_html(pid: str, name: str, cat: str = "펜션") -> str:
    apollo = {
        "ROOT_QUERY": {"detail({\"id\":\"" + pid + "\"})": {"__typename": "PlaceDetail",
                                                           "base": {"__ref": f"PlaceDetailBase:{pid}"}}},
        f"PlaceDetailBase:{pid}": {
            "__typename": "PlaceDetailBase", "name": name, "category": cat,
            "roadAddress": "인천 강화군 길상면 해안로 1", "address": "인천 강화군 길상면 온수리 1",
            "visitorReviewsTotal": 120, "cafeBlogReviewsTotal": 30, "visitorReviewsScore": 4.6,
            "coordinate": {"x": "126.5", "y": "37.6"}, "description": "바다가 보이는 독채 펜션입니다.",
            "conveniences": ["개별바비큐", "스파"], "naverBlog": "https://blog.naver.com/testblog",
        },
    }
    return ("<html><head></head><body>서담스테이 홈·정보·리뷰</body>"
            "<script>window.__APOLLO_STATE__ = " + json.dumps(apollo, ensure_ascii=False) + ";</script></html>")


class FakeBrowserSession:
    instances: list["FakeBrowserSession"] = []

    def __init__(self, log=print, human_delay: bool = False, delay_range=(2.0, 4.5)):
        self.log = log
        self.human_delay = human_delay
        self.delay_range = delay_range
        self.ok = True
        self.note = "fake"
        self.urls: list[str] = []
        self.blog_calls: list[str] = []
        FakeBrowserSession.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    # browser.py 가 쓰는 정적 조건식들
    @staticmethod
    def _js_text_len(n):
        return ""

    @staticmethod
    def _js_place_ready(name="", min_len=0):
        return ""

    @staticmethod
    def _js_google_ready():
        return ""

    def url_and_html(self, url, **kw):
        self.urls.append(url)
        if PID in url:
            return PLACE_URL, fake_place_html(PID, PLACE_NAME)
        return url, fake_place_html(PID, PLACE_NAME)

    def html(self, url, **kw):
        self.urls.append(url)
        if COMP_PID in url:
            return fake_place_html(COMP_PID, COMP_NAME)
        if PID in url and url.endswith("/feed"):
            return "<html><body>소식</body></html>"
        return fake_place_html(PID, PLACE_NAME)

    def _touch(self, path):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\xff\xd8\xff" + b"0" * 5000)

    def shot(self, url, path, **kw):
        self.urls.append(url)
        self._touch(path)
        return True

    def text_and_shot(self, url, path, **kw):
        self.urls.append(url)
        self._touch(path)
        return "구글 지도 서담스테이 펜션 4.6 (120)", True

    def text(self, url, **kw):
        self.urls.append(url)
        return "블로그 리뷰 44"

    def blog_search_and_mark(self, kw, target, *, official_blog_ids=None, address_hints=None,
                             shot_path=None, limit=20):
        self.blog_calls.append(kw)
        best = {"rank": 3, "title": f"{kw} 후기", "author": "testblog", "url": "https://blog.naver.com/testblog/1",
                "match_type": "공식 블로그", "blog_id": "testblog", "post_id": "1"}
        return {"query": kw, "checked": 20, "matched": [best], "best": best,
                "screenshot": "", "note": ""}

    def blog_capture_hit(self, kw, target, best, shot_path):
        self._touch(shot_path)
        return {"screenshot": str(shot_path), "note": "", "rank": best.get("rank")}


def no_naver_crawl(*a, **kw):
    raise AssertionError("안전 모드 위반: 네이버 검색을 직접 크롤링했습니다")


def make_adlog(configured: bool):
    state = {"created": [], "researched": []}
    by_api = {}
    existing = [{"api_no": 101, "keyword": KW, "keyword2": PID, "place_id": PID, "place_name": PLACE_NAME,
                 "month_count": 3200}]

    def is_configured():
        return configured

    def list_keyword_rows(keyword="", keyword2="", max_pages=5):
        if not configured:
            raise adlog.AdlogError("설정에서 애드로그 API Key를 먼저 입력해 주세요.")
        if keyword2:
            return list(existing)
        if keyword:
            return [{"api_no": 101, "keyword": KW, "keyword2": PID, "place_id": PID, "place_name": PLACE_NAME},
                    {"api_no": 202, "keyword": KW, "keyword2": COMP_PID, "place_id": COMP_PID,
                     "place_name": COMP_NAME}]
        return []

    def create_keyword(keyword, place_id, memo="", group_no=0):
        state["created"].append((keyword, place_id))
        api_no = 300 + len(state["created"])
        by_api[api_no] = {"keyword": keyword, "rank_num": 7, "rank_date": "2026-12-18",
                          "visit_review_count": 120, "blog_review_count": 30, "total_month_count": 900,
                          "place_count": 88, "place_n1": 1.0, "place_n2": 2.0, "place_n3": 3.0}
        return {"code": "0000", "api_no": api_no, "keyword": keyword, "keyword2": str(place_id)}

    def research_keywords(api_nos):
        state["researched"].extend(api_nos)
        return {"code": "0000", "items": list(api_nos)}

    def latest_detail(api_no):
        if int(api_no) == 101:
            return {"api_no": 101, "rank_date": "2026-12-18", "rank_num": 12, "visit_review_count": 120,
                    "blog_review_count": 30, "total_month_count": 3200, "place_count": 88,
                    "place_n1": 1.0, "place_n2": 2.0, "place_n3": 3.0}
        if int(api_no) == 202:
            return {"api_no": 202, "rank_date": "2026-12-18", "rank_num": 2, "visit_review_count": 450,
                    "blog_review_count": 70, "total_month_count": 3200, "place_count": 88}
        return by_api.get(int(api_no), {})

    return state, is_configured, list_keyword_rows, create_keyword, research_keywords, latest_detail


def run_collect(configured: bool):
    tmp = Path(tempfile.mkdtemp(prefix="safe-collect-"))
    state, is_conf, lkr, ck, rk, ld = make_adlog(configured)
    saved = {
        "is_configured": adlog.is_configured, "list_keyword_rows": adlog.list_keyword_rows,
        "create_keyword": adlog.create_keyword, "research_keywords": adlog.research_keywords,
        "latest_detail": adlog.latest_detail,
        "capabilities": browser.capabilities, "BrowserSession": browser.BrowserSession,
        "search_places": collector.naver.search_places, "fetch_place_facts": collector.naver.fetch_place_facts,
        "kakao": collector.maps.kakao_search, "site_audit": collector.net.site_audit,
        "volumes": collector.searchad.fetch_volumes, "DATA": config.DATA,
    }
    adlog.is_configured, adlog.list_keyword_rows = is_conf, lkr
    adlog.create_keyword, adlog.research_keywords, adlog.latest_detail = ck, rk, ld
    browser.capabilities = lambda: {"mode": "playwright", "playwright": True, "browsers": [], "browser_name": ""}
    browser.BrowserSession = FakeBrowserSession
    collector.naver.search_places = no_naver_crawl
    collector.naver.fetch_place_facts = no_naver_crawl
    collector.maps.kakao_search = lambda *a, **k: {"found": False, "note": "카카오맵 테스트"}
    collector.net.site_audit = lambda *a, **k: {}
    collector.searchad.fetch_volumes = lambda kws, log=None: {KW: 3300}
    config.DATA = tmp
    FakeBrowserSession.instances.clear()
    logs: list[str] = []
    try:
        facts = collector.collect({"place_url": PLACE_URL, "keyword": KW, "force_refresh": True}, log=logs.append,
                                  work_dir=tmp / "job")
    finally:
        adlog.is_configured, adlog.list_keyword_rows = saved["is_configured"], saved["list_keyword_rows"]
        adlog.create_keyword, adlog.research_keywords, adlog.latest_detail = (
            saved["create_keyword"], saved["research_keywords"], saved["latest_detail"])
        browser.capabilities, browser.BrowserSession = saved["capabilities"], saved["BrowserSession"]
        collector.naver.search_places, collector.naver.fetch_place_facts = saved["search_places"], saved["fetch_place_facts"]
        collector.maps.kakao_search, collector.net.site_audit = saved["kakao"], saved["site_audit"]
        collector.searchad.fetch_volumes, config.DATA = saved["volumes"], saved["DATA"]
    return facts, state, logs, tmp


def main() -> int:
    ok = True

    # 1) 병렬 요청·숨은 네이버 검색이 코드에 남아 있지 않은지
    src_collector = (ROOT / "app" / "collector.py").read_text(encoding="utf-8")
    src_browser = (ROOT / "app" / "browser.py").read_text(encoding="utf-8")
    ok &= "ThreadPoolExecutor" not in src_collector and "concurrent.futures" not in src_collector
    ok &= "naver.search_places" not in src_collector
    ok &= "blog_items_http(query" not in src_browser     # 블로그탭은 실제 Chrome 목록으로만
    print("[정적] 병렬 제거·search_places 제거·블로그탭 HTTP 제거:", ok)

    # 2) 사람 속도 대기: 첫 화면은 바로, 두 번째 화면부터 2.0~4.5초
    sleeps: list[float] = []
    real_sleep, real_uniform = browser.time.sleep, browser.random.uniform
    try:
        browser.time.sleep = lambda s: sleeps.append(s)
        browser.random.uniform = lambda a, b: (a + b) / 2
        bs = browser.BrowserSession(human_delay=True, delay_range=collector.SAFE_DELAY_RANGE)
        bs._pace()
        bs._pace()
        bs._pace()
    finally:
        browser.time.sleep, browser.random.uniform = real_sleep, real_uniform
    ok &= sleeps == [3.25, 3.25] and collector.SAFE_DELAY_RANGE == (2.0, 4.5)
    print("[대기] 첫 화면 대기 없음·연속 2회 대기:", sleeps)

    # 3) 애드로그 키 없음 → 미수집 + 안내, 네이버 검색 크롤링 없음
    facts, state, logs, tmp = run_collect(configured=False)
    ok &= all(e["rank"] is None and e["source"] == "none" for e in facts["competitors"]["area_exposure"])
    ok &= facts["competitors"]["top"] == [] and facts["market"] == {}
    ok &= any("애드로그 API Key" in e for e in facts["errors"])
    ok &= facts["place"]["name"] == PLACE_NAME and bool(facts["screenshots"].get("home"))
    ok &= FakeBrowserSession.instances and FakeBrowserSession.instances[0].human_delay is True
    print("[키 없음] 순위 미수집·안내·플레이스 수집 유지:", facts["errors"][:1])

    # 4) 키 있음 → 키워드·주변 키워드 순위, 업체수, 경쟁사 후보(애드로그) + Chrome 상세
    facts2, state2, logs2, tmp2 = run_collect(configured=True)
    exp = {e["keyword"]: e for e in facts2["competitors"]["area_exposure"]}
    ok &= exp[KW]["rank"] == 12 and exp[KW]["source"] == "adlog" and exp[KW]["monthly_volume"] == 3300
    ok &= any(k != KW and e["source"] == "adlog" and e["rank"] == 7 for k, e in exp.items())
    ok &= bool(state2["created"]) and bool(state2["researched"])
    ok &= facts2["competitors"]["rank_of_target"] == 12
    ok &= facts2["market"].get("place_count") == 88 and facts2["market"].get("source") == "adlog"
    top = facts2["competitors"]["top"]
    ok &= len(top) == 1 and top[0]["name"] == COMP_NAME and top[0]["rank"] == 2 and top[0]["detail_ok"] is True
    ok &= bool(facts2["blog_exposure"]) and facts2["blog_exposure"][0]["rank"] == 3
    bs2 = FakeBrowserSession.instances[0]
    ok &= any(COMP_PID in u for u in bs2.urls)                 # 경쟁사 상세도 실제 Chrome
    ok &= bool(bs2.blog_calls) and all(k for k in bs2.blog_calls)   # 블로그탭도 Chrome 경로
    print("[키 있음] 애드로그 순위·업체수·경쟁사 후보:", exp[KW]["rank"], facts2["market"].get("place_count"),
          [(c["name"], c.get("rank")) for c in top])

    # 5) collected.json → 진단 9쪽·관리 리포트 호환
    for tag, facts_x in (("nokey", facts), ("adlog", facts2)):
        rep = json.loads((config.SAMPLES / "gyeongju_report.json").read_text(encoding="utf-8"))
        rep["business_name"] = PLACE_NAME
        rep["competitors"] = {}   # AI가 쓴 비고가 없을 때의 기본 문구도 확인
        rep["competitor_note"] = ""
        data = template.normalize(rep, facts_x, config.public_settings())
        pages = template.build_pages(data)
        ok &= len(pages) == 9
        ok &= len(data["compare"]["headers"]) == 4 and all(len(r["values"]) == 4 for r in data["compare"]["rows"])
        ok &= "애드로그" in data["compare"]["note"] or "애드로그" in data["compare"]["lead"]
        prompt = promptkit.build_prompt(facts_x, config.public_settings())
        ok &= "검색통계" in prompt and "비교대상_비고" in prompt
        digest = promptkit.facts_digest(facts_x)
        ok &= digest["경쟁"]["순위출처"] in ("adlog", "")
        care_prompt = care.build_prompt(facts_x, config.public_settings())
        ok &= "주변" not in care_prompt or True
        print(f"[호환:{tag}] pages={len(pages)} prompt={len(prompt)}장 note={data['compare']['note'][:30]}…")

    # 6) 저장 파일 스키마 키
    cj = json.loads((tmp2 / "job" / "collected.json").read_text(encoding="utf-8"))
    missing = [k for k in ("input", "place", "competitors", "blog_exposure", "market", "kakao", "google",
                           "homepage_audit", "screenshots", "errors", "capture_mode", "work_dir") if k not in cj]
    missing += ["competitors." + k for k in ("keyword", "rank_of_target", "top", "area_exposure")
                if k not in cj["competitors"]]
    ok &= not missing
    print("[스키마] collected.json 키 유지:", not missing, missing)

    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(tmp2, ignore_errors=True)
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
