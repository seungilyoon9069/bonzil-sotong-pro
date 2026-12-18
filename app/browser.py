"""브라우저 실행: 화면 캡처·PDF·쪽별 PNG.

1순위 Playwright(설치된 Edge/Chrome 채널 사용, 크로미움 내려받기 불필요)
2순위 Edge/Chrome 실행 파일의 headless 명령
둘 다 없으면 PDF를 만들 수 없으므로 안내 문구를 돌려준다.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import config

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_lock = threading.RLock()
_pw_checked: dict | None = None

# ---------------------------------------------------------------- 자동화 티 안 나게
# 네이버는 headless·자동화 신호(navigator.webdriver, --enable-automation)를 알아채면
# 결과 대신 제한 안내를 주는 경우가 있어, 실행 인자와 초기 스크립트로 그 신호를 지운다.
# (블로그탭 '차단'의 실제 원인은 아래 _JS_BLOG_ITEMS 의 오판이었고 함께 고쳤다)
LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-first-run",
    "--disable-infobars",
    "--disable-dev-shm-usage",
]
INIT_SCRIPT = r"""
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['ko-KR', 'ko', 'en-US', 'en']});
if (!window.chrome) window.chrome = {};
if (!window.chrome.runtime) window.chrome.runtime = {};
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'mimeTypes', {get: () => [1, 2]});
try {
  const q = navigator.permissions && navigator.permissions.query;
  if (q) navigator.permissions.query = (p) => (p && p.name === 'notifications')
    ? Promise.resolve({state: Notification.permission}) : q.call(navigator.permissions, p);
} catch (e) {}
"""
ACCEPT_LANG = "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7"

# 네이버가 요청이 몰리면 잠깐 보여 주는 안내 문구(이게 보이면 잠시 쉬었다 다시 연다)
LIMIT_HINTS = ("서비스에 접속할 수 없습니다", "과다한 요청", "자동 검색을 방지", "보안 절차를")


def looks_limited(text: str) -> bool:
    return any(h in (text or "") for h in LIMIT_HINTS)


def _sanitize_ua(ua: str) -> str:
    """실제 브라우저 UA에서 headless 표시만 지운다(버전은 실제 값 유지)."""
    v = str(ua or "")
    v = v.replace("HeadlessChrome", "Chrome").replace("Headless", "")
    return re.sub(r"\s{2,}", " ", v).strip()


def _launch(pw):
    """설치된 Edge → Chrome → 내려받은 크로미움 순으로 띄운다(자동화 신호 제거)."""
    last = None
    for kwargs in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
        try:
            br = pw.chromium.launch(headless=True, ignore_default_args=["--enable-automation"],
                                    args=list(LAUNCH_ARGS), **kwargs)
            return br, kwargs
        except Exception as e:
            last = e
    raise last if last else RuntimeError("브라우저 실행 실패")


def _real_ua(br, fallback: str = DESKTOP_UA) -> str:
    """브라우저가 실제로 쓰는 UA(헤드리스 표시 제거). 못 읽으면 기본값."""
    try:
        p = br.new_page()
        ua = p.evaluate("navigator.userAgent")
        p.close()
        ua = _sanitize_ua(ua)
        return ua or fallback
    except Exception:
        return fallback

# ---------------------------------------------------------------- 블로그탭 검색
BLOG_TAB_URL_MOBILE = "https://m.search.naver.com/search.naver?ssc=tab.m_blog.all&sm=mtb_jum&query={q}"
BLOG_TAB_URL_PC = "https://search.naver.com/search.naver?ssc=tab.blog.all&sm=tab_jum&query={q}"
BLOG_LIST_SEL = ".fds-ugc-single-intention-item-list-tab"
_BLOG_HREF_RE = re.compile(r"blog\.naver\.com/([A-Za-z0-9_.\-]+)/(\d+)")
# 업체명이 2글자 이하일 때 함께 등장해야 하는 업종 단서
BLOG_CATEGORY_WORDS = ("펜션", "풀빌라", "독채", "한옥", "스테이", "캠핑", "민박", "리조트",
                       "글램핑", "호텔", "콘도", "숙소", "풀스테이", "풀하우스")

# 목록 컨테이너의 직계 자식 중 blog.naver.com/{ID}/{글번호} 링크가 있는 카드를
# 문서 순서대로 1위, 2위 … 로 읽는다. (모바일·PC 목록 클래스는 같다)
_JS_BLOG_ITEMS = r"""() => {
  const bodyTxt = (document.body ? document.body.innerText : '') || '';
  const cont = document.querySelector('.fds-ugc-single-intention-item-list-tab');
  if (!cont) {
    // 목록 컨테이너가 없을 때만 '진짜 차단'으로 본다.
    // (예전에는 블로그 글 본문에 '이용이 제한'이 들어 있기만 해도 차단으로 잘못 판정했다)
    const blocked = /자동 검색을 방지|보안 절차를|서비스 이용이 제한|접근이 제한되었/.test(bodyTxt)
      && bodyTxt.length < 4000;
    return {found: false, blocked: blocked, items: []};
  }
  const re = /blog\.naver\.com\/([A-Za-z0-9_.\-]+)\/(\d+)/;
  const pick = (root, sels) => {
    for (const s of sels) {
      const el = root.querySelector(s);
      const t = el ? (el.innerText || '').trim() : '';
      if (t) return t;
    }
    return '';
  };
  const items = [];
  let rank = 0;
  for (const kid of cont.children) {
    let a = null;
    for (const cand of kid.querySelectorAll('a')) {
      if (re.test(cand.getAttribute('href') || '')) { a = cand; break; }
    }
    if (!a) continue;
    const href = (a.getAttribute('href') || '').split('?')[0];
    const m = href.match(re);
    rank += 1;
    kid.setAttribute('data-bon-blog-rank', String(rank));
    let title = pick(kid, ['.sds-comps-text-type-headline1', '.fds-ugc-ellipsis2', 'a[href*="blog.naver.com"] span'])
      || (a.innerText || '').trim();
    title = title.replace(/새 창 열림/g, '').trim();
    const clean = (t) => (t || '').replace(/새 창 열림/g, '').replace(/\s+/g, ' ').trim();
    const author = clean(pick(kid, ['.sds-comps-profile-info-title-text', '.sds-comps-profile-info-title span', '.sds-comps-text-type-body2']));
    let snippet = '';
    for (const el of kid.querySelectorAll('.fds-ugc-ellipsis3, .sds-comps-text-type-body1, .fds-ugc-ellipsis2')) {
      const t = clean(el.innerText);
      if (t.length > snippet.length) snippet = t;
    }
    if (!snippet) snippet = clean(kid.innerText);
    items.push({rank: rank, title: title, snippet: snippet, author: author,
                blog_id: m ? m[1] : '', post_id: m ? m[2] : '', url: href});
  }
  return {found: true, blocked: false, items: items};
}"""

_JS_BLOG_MARK = r"""(arg) => {
  const el = document.querySelector('[data-bon-blog-rank="' + arg.rank + '"]');
  if (!el) return false;
  const first = el.getBoundingClientRect();
  const docTop = first.top + window.scrollY;
  const vh = window.innerHeight;
  if (first.bottom <= vh - 16) {
    window.scrollTo(0, 0);           // 카드가 첫 화면에 다 들어오면 검색창부터 보여 준다
  } else {
    el.scrollIntoView({block: 'center', inline: 'nearest'});
  }
  const r = el.getBoundingClientRect();
  // 목록이 다시 그려져도 표시가 지워지지 않도록 body 에 고정 위치로 직접 그린다.
  document.querySelectorAll('[data-bon-blog-overlay]').forEach((n) => n.remove());
  const box = document.createElement('div');
  box.setAttribute('data-bon-blog-overlay', '1');
  box.style.cssText = 'position:fixed;pointer-events:none;z-index:2147483646;box-sizing:border-box;'
    + 'left:' + (r.left - 2) + 'px;top:' + (r.top - 2) + 'px;width:' + (r.width + 4) + 'px;'
    + 'height:' + (r.height + 4) + 'px;border:4px solid #ef4444;border-radius:12px;'
    + 'box-shadow:0 4px 14px rgba(239,68,68,0.22);background:rgba(239,68,68,0.04);';
  const badge = document.createElement('div');
  badge.setAttribute('data-bon-blog-badge', '1');
  badge.textContent = arg.label;
  badge.style.cssText = 'position:absolute;left:10px;top:-14px;background:#ef4444;color:#fff;'
    + 'font:700 12px/1.35 -apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;'
    + 'padding:4px 10px;border-radius:999px;box-shadow:0 3px 10px rgba(0,0,0,.25);white-space:nowrap;';
  box.appendChild(badge);
  document.body.appendChild(box);
  return {ok: true, x: r.x, y: r.y, w: r.width, h: r.height,
          vw: window.innerWidth, vh: vh};
}"""


def _norm_kr(s: str) -> str:
    """비교용 정규화 — 공백·가운뎃점 제거, 소문자."""
    return re.sub(r"[\s\u00b7\u318d·]", "", str(s or "")).lower()


# ------------------------------------------------- 네이버 플레이스 화면이 그려졌는지
PLACE_URL_RE = re.compile(r"^https?://m\.place\.naver\.com/", re.I)
# 본문에 이 글자가 2개 이상 실제로 보이면 '플레이스 화면이 그려진 것'으로 본다.
PLACE_MARKERS = ("홈", "정보", "리뷰", "사진", "지도", "주변", "길찾기", "저장", "전화", "예약", "소개")
PLACE_LOADING_HINTS = ("불러오는 중", "불러오고 있습니다", "로딩 중", "잠시만 기다려")
PLACE_TEXT_MIN = 120      # 회색 스켈레톤(빈 로딩 박스) 상태는 본문 글자가 이보다도 짧다


def is_place_url(url: str) -> bool:
    return bool(PLACE_URL_RE.match(str(url or "").strip()))


def place_page_ready(text: str, name: str = "", min_len: int = PLACE_TEXT_MIN) -> bool:
    """모바일 플레이스 화면이 실제로 그려졌는지 글자로 판단한다.

    회색 스켈레톤은 본문 글자가 거의 없고 탭 이름도 보이지 않는다.
    업체명이 보이거나 탭 이름(홈·정보·리뷰·사진·지도·길찾기·저장·전화 …)이 2개 이상 보이면
    손님이 보는 화면이 그려진 것으로 본다.
    """
    t = str(text or "").strip()
    if len(t) < int(min_len):
        return False
    if any(h in t for h in PLACE_LOADING_HINTS) and len(t) < 400:
        return False
    if len(t) >= 1000:          # 글자가 이만큼 있으면 빈 화면은 아니다
        return True
    marks = sum(1 for m in PLACE_MARKERS if m in t)
    nn = _norm_kr(name)
    if nn and nn in _norm_kr(t):
        marks += 2
    return marks >= 2


def looks_blank_image(path, *, edge_min: float = 5.5, std_min: float = 10.0,
                      bytes_min: int = 12000) -> bool:
    """저장된 캡처가 사실상 빈 화면(회색 스켈레톤·흰 화면)인지 본다.

    흰 화면은 가장자리 신호도 거의 없고 밝기도 평평하다(윤곽 평균 ~4, 표준편차 ~0).
    회색 스켈레톤도 비슷하게 평평하지만, 글자가 있는 진짜 화면은 확실히 다르다.
    두 값(가장자리·표준편차)이 모두 낮을 때만 빈 화면으로 본다 — 진짜 캡처를 버리지 않도록.
    Pillow 가 없으면 파일 크기로 대신 본다.
    """
    p = Path(path)
    try:
        size = p.stat().st_size
    except OSError:
        return True
    if size < 3000:
        return True
    try:
        from PIL import Image, ImageFilter, ImageStat
        with Image.open(p) as im:
            g = im.convert("L")
            w, h = g.size
            scale = 400.0 / max(w, h, 1)
            small = g.resize((max(1, int(w * scale)), max(1, int(h * scale))))
            edge = float(ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES)).mean[0])
            std = float(ImageStat.Stat(small.resize((40, 80))).stddev[0])
        return edge < edge_min and std < std_min
    except Exception:
        return size < bytes_min


def _clean_blog_id(raw: str) -> str:
    v = str(raw or "").strip().strip("'\"")
    m = _BLOG_HREF_RE.search(v)
    if m:
        return m.group(1)
    v = re.sub(r"^https?://", "", v).strip("/")
    if v.startswith("blog.naver.com/"):
        v = v.split("blog.naver.com/", 1)[1]
    return v.split("/")[0].split("?")[0].strip()


def match_blog_item(item: dict, target_name: str, official_ids=None, address_hints=None) -> str:
    """이 카드가 해당 업체 글인지 판정한다. 맞으면 구분 문자열, 아니면 빈 문자열.

    1순위 공식 블로그(blog_id 일치) · 2순위 업체명이 제목·요약에 등장하는 체험단·리뷰 글.
    업체명이 2글자 이하이면 일반 명사 오매칭을 막기 위해 단독 등장 또는 지역·업종 단서 동반을 요구한다.
    """
    bid = (item.get("blog_id") or "").lower()
    if bid and official_ids and bid in official_ids:
        return "공식 블로그"
    name = str(target_name or "").strip()
    if not name:
        return ""
    title = item.get("title") or ""
    snippet = item.get("snippet") or ""
    hay = _norm_kr(title + " " + snippet)
    nname = _norm_kr(name)
    if not nname:
        return ""
    if len(nname) >= 3:
        return "체험단·리뷰" if nname in hay else ""
    # 2글자 이하: 제목에서 앞뒤가 한글이 아닌 경계로 단독 등장하면 인정
    if re.search(r"(?<![가-힣])" + re.escape(name) + r"(?![가-힣])", title):
        return "체험단·리뷰"
    if name in (title + " " + snippet):
        hints = [h for h in list(address_hints or []) + list(BLOG_CATEGORY_WORDS) if h]
        if any(str(h) in (title + " " + snippet) for h in hints):
            return "체험단·리뷰"
    return ""


def _playwright_ok() -> tuple[bool, str]:
    global _pw_checked
    if _pw_checked is not None:
        return _pw_checked["ok"], _pw_checked["why"]
    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
        ok, why = True, "playwright"
    except Exception as e:
        ok, why = False, f"{type(e).__name__}: {e}"
    _pw_checked = {"ok": ok, "why": why}
    return ok, why


def browser_candidates() -> list[str]:
    """설치된 크롬·엣지 실행 파일 후보."""
    env = os.environ.get("BROWSER_PATH", "").strip() or config.get("BROWSER_PATH", "").strip()
    out = [env] if env else []
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    out += [
        rf"{pf86}\Microsoft\Edge\Application\msedge.exe",
        rf"{pf}\Microsoft\Edge\Application\msedge.exe",
        rf"{pf}\Google\Chrome\Application\chrome.exe",
        rf"{pf86}\Google\Chrome\Application\chrome.exe",
        (rf"{local}\Google\Chrome\Application\chrome.exe" if local else ""),
    ]
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            out.append(p)
    seen, res = set(), []
    for p in out:
        if p and p not in seen and Path(p).exists():
            seen.add(p)
            res.append(p)
    return res


def capabilities() -> dict:
    ok, why = _playwright_ok()
    cands = browser_candidates()
    return {
        "playwright": ok,
        "playwright_note": why,
        "browsers": cands,
        "browser_name": Path(cands[0]).name if cands else "",
        "can_pdf": ok or bool(cands),
        "mode": "playwright" if ok else ("edge-cli" if cands else "none"),
    }


class BrowserSession:
    """한 번 띄워 여러 페이지를 캡처하고, 끝나면 닫는다."""

    def __init__(self, log=print, human_delay: bool = False,
                 delay_range: tuple[float, float] = (2.0, 4.5)):
        self.log = log
        # 사람 속도 모드: 화면을 연달아 열기 전에 2.0~4.5초 무작위로 쉰다.
        # (수집기 collector 는 이 모드를 켜고 한 건씩 여닫는다)
        self.human_delay = bool(human_delay)
        self.delay_range = delay_range
        self._nav_count = 0
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None
        self.desktop = None
        self.desktop_ctx = None
        self.ok = False
        self.note = ""
        self.mobile_ua = MOBILE_UA
        self._desktop_ua = DESKTOP_UA

    def __enter__(self):
        _lock.acquire()
        try:
            self._start()
        except Exception as e:
            self.note = f"{type(e).__name__}: {e}"
            self.log(f"브라우저를 띄우지 못했습니다: {self.note}")
        return self

    def __exit__(self, *exc):
        try:
            for ctx in (self.context, self.desktop_ctx):
                if ctx:
                    ctx.close()
            if self.browser:
                self.browser.close()
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        finally:
            _lock.release()

    def _start(self):
        ok, why = _playwright_ok()
        if not ok:
            self.note = why
            return
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        try:
            self.browser, kwargs = _launch(self.pw)
        except Exception as e:
            self.note = f"브라우저 실행 실패 · {e}"
            return
        self.note = f"launch {kwargs or 'chromium'}"
        desk_ua = _real_ua(self.browser)
        self._new_contexts(desk_ua)
        self.ok = True
        self.log(f"브라우저 준비됨 ({self.note})")

    def _new_contexts(self, desk_ua: str) -> None:
        """모바일·데스크톱 화면을 만든다. (차단 시 새로 만들어 쿠키를 비울 때도 쓴다)"""
        for old in (self.context, self.desktop_ctx):
            try:
                if old:
                    old.close()
            except Exception:
                pass
        self.context = self.browser.new_context(
            viewport={"width": 390, "height": 844}, device_scale_factor=2,
            user_agent=self.mobile_ua, locale="ko-KR", timezone_id="Asia/Seoul",
            extra_http_headers={"Accept-Language": ACCEPT_LANG},
        )
        self.context.add_init_script(INIT_SCRIPT)
        self.page = self.context.new_page()
        self.desktop_ctx = self.browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1,
            user_agent=desk_ua, locale="ko-KR", timezone_id="Asia/Seoul",
            extra_http_headers={"Accept-Language": ACCEPT_LANG},
        )
        self.desktop_ctx.add_init_script(INIT_SCRIPT)
        self.desktop = self.desktop_ctx.new_page()
        self._desktop_ua = desk_ua

    # ------------------------------------------------------------ 공통 대기
    def _pace(self) -> None:
        """다음 페이지를 열기 전에 사람처럼 2.0~4.5초 무작위로 쉰다(첫 화면은 바로 연다)."""
        if self.human_delay and self._nav_count > 0:
            lo, hi = self.delay_range
            wait = random.uniform(float(lo), float(hi))
            self.log(f"   ⋅ 사람 속도 대기 {wait:.1f}초")
            try:
                time.sleep(wait)
            except Exception:
                pass
        self._nav_count += 1

    @staticmethod
    def _js_text_len(n: int) -> str:
        """본문 글자가 n자 이상이면 준비된 것으로 본다."""
        return ("() => ((document.body ? document.body.innerText : '') || '').length >= " + str(int(n)))

    @staticmethod
    def _js_place_ready(name: str = "", min_len: int = PLACE_TEXT_MIN) -> str:
        """플레이스 화면이 실제로 그려졌는지(스켈레톤이 아닌지) 브라우저 안에서 확인하는 조건식."""
        return (
            "() => { const t = ((document.body ? document.body.innerText : '') || '').trim();"
            f" if (t.length < {int(min_len)}) return false;"
            f" if ({json.dumps(list(PLACE_LOADING_HINTS), ensure_ascii=False)}.some((h) => t.includes(h))"
            " && t.length < 400) return false;"
            " if (t.length >= 1000) return true;"
            f" let n = 0; for (const m of {json.dumps(list(PLACE_MARKERS), ensure_ascii=False)})"
            " if (t.includes(m)) n += 1;"
            f" const nm = {json.dumps(_norm_kr(name), ensure_ascii=False)};"
            " if (nm && t.replace(/\\s+/g, '').includes(nm)) n += 2;"
            " return n >= 2; }"
        )

    @staticmethod
    def _js_google_ready() -> str:
        """구글 지도: 검색 결과 블록(별점·리뷰 수)이 하나라도 그려지면 준비된 것으로 본다."""
        return ("() => { const t = (document.body ? document.body.innerText : '') || ''; "
                "return /[0-5][.,]\\d\\s*\\(\\d/.test(t) || t.length >= 1200; }")

    def _wait_core(self, page, *, selector: str = "", js: str = "", timeout_ms: int = 4500,
                   settle_ms: int = 300) -> bool:
        """핵심 요소가 실제로 뜰 때까지만 기다린다(다 뜨면 바로 넘어간다).

        정해진 시간을 통째로 자지 않고, 셀렉터/조건이 만족되는 순간 즉시 진행한다.
        그래도 안 뜨면 타임아웃 뒤에 그냥 진행하고 부른 쪽이 결과를 보고 판단한다.
        """
        ok = False
        try:
            if selector:
                page.wait_for_selector(selector, timeout=timeout_ms, state="attached")
                ok = True
            elif js:
                page.wait_for_function(js, timeout=timeout_ms)
                ok = True
            else:
                ok = True
        except Exception:
            ok = False
        if settle_ms:
            try:
                page.wait_for_timeout(settle_ms)
            except Exception:
                pass
        return ok

    def _wait_place_ready(self, page, *, place_name: str = "", timeout_ms: int = 2500,
                          step_ms: int = 250) -> bool:
        """플레이스 본문이 실제로 그려질 때까지 짧게 나눠 기다린다(다 그려지면 바로 넘어간다)."""
        js = self._js_place_ready(place_name)
        waited = 0
        while True:
            try:
                if page.evaluate(js):
                    return True
            except Exception:
                return False
            if waited >= timeout_ms:
                return False
            try:
                page.wait_for_timeout(step_ms)
            except Exception:
                return False
            waited += step_ms

    def _open(self, page, url: str, *, wait_selector: str = "", wait_js: str = "",
              timeout_ms: int = 4500, settle_ms: int = 300, images_ms: int = 1500) -> bool:
        """페이지를 열고 핵심 요소가 뜰 때까지만 기다린다. 이미지 로딩은 짧게만 양보한다."""
        self._pace()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        ready = self._wait_core(page, selector=wait_selector, js=wait_js,
                                timeout_ms=timeout_ms, settle_ms=0)
        if images_ms:
            try:
                page.wait_for_load_state("load", timeout=images_ms)
            except Exception:
                pass
        if settle_ms:
            try:
                page.wait_for_timeout(settle_ms)
            except Exception:
                pass
        return ready
    # ------------------------------------------------------------ 캡처
    def shot(self, url: str, path: Path, *, mobile: bool = True, wait_ms: int = 3500,
             full_page: bool = False, scroll_y: int = 0, click_text: str = "",
             wait_selector: str = "", wait_js: str = "", settle_ms: int = 350,
             wait_timeout_ms: int = 4500, images_ms: int = 1500, retry_on_block: int = 1,
             place_name: str = "", place_check: bool | None = None,
             blank_retry: int = 1) -> bool:
        """한 화면을 캡처한다. 빈 화면(회색 스켈레톤·흰 화면)은 재촬영하고, 그래도 비면 False.

        플레이스 주소(m.place.naver.com)는 본문이 실제로 그려졌는지(탭 이름·업체명이 보이는지)를
        확인한 뒤에 찍고, 저장된 이미지가 사실상 단색이면 다시 기다렸다 재촬영한다.
        이렇게 해야 빈 회색 캡처가 리포트 4쪽에 실리지 않는다.
        """
        if not self.ok:
            return False
        page = self.page if mobile else self.desktop
        is_place = is_place_url(url) if place_check is None else bool(place_check)

        def _grab() -> tuple[bool, str]:
            """지금 열린 화면에서 캡처한다(페이지를 다시 열지 않는다)."""
            ready_page = True
            if is_place:
                ready_page = self._wait_place_ready(page, place_name=place_name, timeout_ms=2500)
            if settle_ms:
                page.wait_for_timeout(settle_ms)
            try:
                head = page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 3000)")
            except Exception:
                head = ""
            page.screenshot(path=str(path), type="jpeg", quality=82, full_page=full_page)
            ok = bool(path.exists() and path.stat().st_size > 3000)
            if ok and is_place and not ready_page:
                ok = False          # 스켈레톤인 채로는 유효한 캡처로 보지 않는다
            return ok, head

        def _one() -> tuple[bool, str]:
            ready = self._open(page, url, wait_selector=wait_selector, wait_js=wait_js,
                               timeout_ms=wait_timeout_ms, images_ms=images_ms)
            if not ready and wait_ms:
                # 핵심 요소를 못 찾았을 때만 예전처럼 조금 더 기다려 본다.
                page.wait_for_timeout(min(int(wait_ms), 1500))
            if click_text:
                try:
                    loc = page.get_by_text(click_text, exact=True)
                    if loc.count():
                        loc.first.click(timeout=4000)
                        page.wait_for_timeout(900)
                except Exception:
                    pass
            if scroll_y:
                try:
                    page.evaluate(f"window.scrollTo(0, {int(scroll_y)})")
                    page.wait_for_timeout(400)
                except Exception:
                    pass
            return _grab()

        try:
            ok, head = _one()
            tries = 0
            while looks_limited(head) and tries < retry_on_block:
                tries += 1
                self.log(f"   네이버 요청 제한 안내가 떠서 {1.5 * tries:.1f}초 뒤 다시 엽니다.")
                page.wait_for_timeout(int(1500 * tries))
                ok, head = _one()
            def _bad_capture(o: bool, h: str) -> bool:
                """지금 저장된 캡처를 리포트에 쓰면 안 되는 상태인가."""
                if not o:
                    return False
                if looks_blank_image(path):
                    return True
                return bool(is_place and not place_page_ready(h, place_name))

            # 빈 화면·회색 스켈레톤이면 화면이 더 그려지도록 기다렸다 한 번 더 찍는다.
            retries = 0
            while _bad_capture(ok, head) and retries < max(0, int(blank_retry)):
                retries += 1
                self.log(f"   캡처가 아직 빈 화면(회색 스켈레톤)이라 기다렸다 다시 찍습니다 · {url}")
                page.wait_for_timeout(1200 * retries)
                ok, head = _grab()
            if _bad_capture(ok, head):
                self.log(f"   화면이 끝까지 그려지지 않아 빈 캡처를 쓰지 않습니다 · {url}")
                return False
            return bool(ok)
        except Exception as e:
            self.log(f"화면 캡처 실패 · {url} · {type(e).__name__}")
            return False

    def text_and_shot(self, url: str, path: Path, *, mobile: bool = False, wait_ms: int = 3500,
                      click_text: str = "", wait_selector: str = "", wait_js: str = "",
                      settle_ms: int = 350, min_shot_bytes: int = 3000,
                      wait_timeout_ms: int = 4500, images_ms: int = 1500,
                      retry_on_block: int = 1) -> tuple[str, bool]:
        """한 번 연 페이지에서 글자와 화면을 함께 얻는다(같은 주소를 두 번 열지 않는다)."""
        if not self.ok:
            return "", False
        page = self.page if mobile else self.desktop

        def _one() -> tuple[str, bool]:
            ready = self._open(page, url, wait_selector=wait_selector, wait_js=wait_js,
                               timeout_ms=wait_timeout_ms, images_ms=images_ms)
            if not ready and wait_ms:
                page.wait_for_timeout(min(int(wait_ms), 1500))
            if click_text:
                try:
                    loc = page.get_by_text(click_text, exact=True)
                    if loc.count():
                        loc.first.click(timeout=4000)
                        page.wait_for_timeout(900)
                except Exception:
                    pass
            if settle_ms:
                page.wait_for_timeout(settle_ms)
            txt = page.inner_text("body", timeout=8000)
            page.screenshot(path=str(path), type="jpeg", quality=82)
            shot_ok = path.exists() and path.stat().st_size > min_shot_bytes
            if shot_ok and looks_blank_image(path):
                # 빈 화면이면 화면이 더 그려질 때까지 한 번만 더 기다렸다 다시 찍는다.
                page.wait_for_timeout(1200)
                page.screenshot(path=str(path), type="jpeg", quality=82)
                shot_ok = path.exists() and not looks_blank_image(path)
            return txt, shot_ok

        try:
            txt, shot_ok = _one()
            tries = 0
            while looks_limited(txt) and tries < retry_on_block:
                tries += 1
                self.log(f"   네이버 요청 제한 안내가 떠서 {1.5 * tries:.1f}초 뒤 다시 엽니다.")
                page.wait_for_timeout(int(1500 * tries))
                txt, shot_ok = _one()
            return txt, shot_ok
        except Exception as e:
            self.log(f"화면 읽기/캡처 실패 · {url} · {type(e).__name__}")
            return "", False

    # ------------------------------------------------ 네이버 블로그탭 상위 노출
    def blog_items_http(self, query: str, limit: int = 20) -> tuple[list[dict], str]:
        """브라우저 없이 네이버 검색 HTML만으로 블로그탭 목록을 읽는다.

        검색 결과는 서버가 그려 준 HTML에 그대로 들어 있어서, 브라우저를 띄우지 않아도
        같은 순서·같은 개수로 읽힌다(1초 남짓). 자동 검색 차단도 훨씬 덜 걸린다.
        """
        from . import blogtab, net
        import urllib.parse

        q = urllib.parse.quote(query)
        for label, url, ua in (("PC", BLOG_TAB_URL_PC.format(q=q), DESKTOP_UA),
                               ("모바일", BLOG_TAB_URL_MOBILE.format(q=q), MOBILE_UA)):
            try:
                _, html_text = net.fetch_text(url, ua=ua, timeout=20,
                                              referer="https://search.naver.com/")
            except Exception:
                continue
            if blogtab.page_blocked(html_text):
                continue
            items = blogtab.parse_blog_tab_html(html_text, limit=limit)
            if items:
                return items[:limit], label
        return [], ""

    def _blog_tab_page(self, query: str, limit: int = 20, mobile: bool = False,
                       wait_ms: int = 6000) -> tuple[list[dict], str]:
        """브라우저로 한 화면을 열어 블로그탭 목록을 읽는다(핵심 요소가 뜨면 바로 읽는다)."""
        import urllib.parse

        q = urllib.parse.quote(query)
        url = BLOG_TAB_URL_MOBILE.format(q=q) if mobile else BLOG_TAB_URL_PC.format(q=q)
        label = "모바일" if mobile else "PC"
        page = self.page if mobile else self.desktop
        if page is None:
            return [], f"{label} 화면 없음"
        try:
            self._pace()
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            return [], f"{label} 화면 열기 실패({type(e).__name__})"
        ready = self._wait_core(page, selector=BLOG_LIST_SEL, timeout_ms=wait_ms, settle_ms=200)
        data = page.evaluate(_JS_BLOG_ITEMS) or {}
        if data.get("blocked"):
            return [], f"{label} 화면 접근 제한(네이버 자동 검색 차단)"
        items = data.get("items") or []
        if not items:
            # 목록이 조금 늦게 그려지는 경우가 있어 한 번만 더 짧게 기다렸다 읽는다.
            # (예전에는 4초 안에 안 뜨면 바로 포기해 상위 글 캡처가 통째로 빠졌다)
            try:
                page.wait_for_timeout(900)
                data = page.evaluate(_JS_BLOG_ITEMS) or {}
                items = data.get("items") or []
                if items:
                    ready = True
            except Exception:
                pass
        if items and len(items) < limit:
            # 목록이 더 있는데 지연 로딩된 경우 — 한 번만 짧게 훑어 더 읽는다.
            try:
                page.evaluate("() => window.scrollBy(0, window.innerHeight * 0.9)")
                page.wait_for_timeout(250)
                data = page.evaluate(_JS_BLOG_ITEMS) or {}
                items = data.get("items") or items
            except Exception:
                pass
        if not items:
            return [], (f"{label} 화면에서 블로그 목록을 찾지 못함" if ready else f"{label} 화면 목록이 늦게 떠서 읽지 못함")
        return items[:limit], label

    def _blog_tab_items(self, query: str, limit: int = 20) -> tuple[list[dict], object, str]:
        """블로그탭 목록을 읽는다. PC 화면이 안 되면 모바일 화면으로 한 번 더 시도한다."""
        items, label = self._blog_tab_page(query, limit=limit, mobile=False)
        if items:
            return items, self.desktop, label
        items2, label2 = self._blog_tab_page(query, limit=limit, mobile=True)
        if items2:
            return items2, self.page, label2
        return [], None, (label2 or label)

    def _blog_shot_page(self, query: str) -> tuple[object, list[dict], str]:
        """강조 캡처용으로 블로그탭 화면을 연다.

        리포트 순위와 같은 목록인 PC 화면을 먼저 쓴다. 목록이 늦게 뜨거나 막히면
        쿠키를 비우고 PC로 한 번 더, 그래도 안 되면 모바일 화면까지 시도한다.
        """
        if self.desktop is None:
            return None, [], "화면 없음"
        items, label = self._blog_tab_page(query, limit=20, mobile=False)
        if items:
            return self.desktop, items, label
        try:
            self._new_contexts(self._desktop_ua)   # 쿠키를 비우고 한 번 더
        except Exception:
            pass
        if self.desktop is not None:
            items, label2 = self._blog_tab_page(query, limit=20, mobile=False)
            if items:
                return self.desktop, items, label2
            label = label2 or label
        if self.page is not None:
            items, label3 = self._blog_tab_page(query, limit=20, mobile=True)
            if items:
                return self.page, items, label3
            label = label3 or label
        return None, [], (label or "화면 준비 실패")

    def blog_search_and_mark(self, query: str, target_name: str, *, official_blog_ids=None,
                             address_hints=None, shot_path: Path | None = None,
                             limit: int = 20) -> dict:
        """네이버 블로그탭 상위 노출을 확인하고, 매칭된 카드에 빨간 강조를 넣어 캡처한다.

        목록은 HTTP로 빨리 읽고, 강조 캡처가 필요할 때만 브라우저 화면을 연다.
        반환: {query, checked, matched, best, screenshot, page, note}
        """
        result = {"query": query, "checked": 0, "matched": [], "best": None,
                  "screenshot": "", "page": "", "note": ""}
        if not self.ok or not str(query or "").strip():
            result["note"] = "브라우저 미준비" if not self.ok else "키워드 없음"
            return result
        official = {b for b in (_clean_blog_id(x).lower() for x in (official_blog_ids or [])) if b}
        hints = [str(h) for h in (address_hints or []) if str(h or "").strip()]

        # 쿠키 없는 HTTP로 search.naver.com 을 직접 부르지 않는다.
        # 실제 Chrome 화면으로 검색 결과를 열고, 연달아 열 때는 _pace 가 랜덤 대기를 넣는다.
        items, page, label = self._blog_tab_items(query, limit=limit)
        if not items and "제한" in (label or ""):
            items, page, label = self._blog_tab_items(query, limit=limit)  # 막힌 경우 한 번만 더(_pace가 쉼)
        result["page"] = label
        result["note"] = "" if items else (label or "블로그탭 목록을 읽지 못했습니다")
        if not items:
            return result
        result["checked"] = len(items)
        matched = []
        for it in items:
            kind = match_blog_item(it, target_name, official, hints)
            if kind:
                row = dict(it)
                row["match_type"] = kind
                matched.append(row)
        matched.sort(key=lambda x: x.get("rank") or 9999)
        result["matched"] = matched
        if not matched:
            return result
        best = matched[0]
        result["best"] = best
        if shot_path is None:
            return result

        shot_path = Path(shot_path)
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        if page is None:
            page, page_items, shot_label = self._blog_shot_page(query)
            if page is None:
                result["note"] = f"강조 캡처용 화면을 열지 못했습니다 · {shot_label}"
                return result
            best, note = self._locate_blog_card(best, page_items)
            if note:
                result["note"] = note
                return result
        shot, note = self._mark_blog_card(page, best, target_name, query, shot_path)
        if shot:
            result["screenshot"] = shot
        else:
            result["note"] = note
        return result

    # ------------------------------------------------ 블로그탭 캡처(이미 읽은 순위 재사용)
    @staticmethod
    def _locate_blog_card(best: dict, page_items: list[dict]) -> tuple[dict, str]:
        """이미 찾아 둔 글(best)을 화면 목록에서 다시 찾아 순위를 화면 기준으로 맞춘다.

        HTTP 목록과 화면 목록은 순서가 같지만, 화면이 모바일로 떨어지면 순위가 조금
        달라질 수 있어 화면에서 확인한 순위로 표시한다. 반환: (best, 안내문)
        """
        want = (best.get("blog_id") or "", best.get("post_id") or "")
        if want[0] and want[1]:
            hit = next((x for x in page_items if (x.get("blog_id"), x.get("post_id")) == want), None)
            if hit:
                if hit.get("rank"):
                    best = dict(best, rank=hit["rank"])
                return best, ""
        # 같은 글이 화면에 없으면 같은 순위 자리의 카드로 대신한다(제목이 같은 경우만).
        rank = int(best.get("rank") or 0)
        if 0 < rank <= len(page_items):
            cand = page_items[rank - 1]
            a = _norm_kr(cand.get("title") or "")[:20]
            b = _norm_kr(best.get("title") or "")[:20]
            if a and a == b:
                return dict(best, rank=cand.get("rank") or rank), ""
        return best, "화면 목록에서 해당 글을 찾지 못해 강조 없이 캡처합니다"

    def _mark_blog_card(self, page, best: dict, target_name: str, query: str,
                        shot_path: Path) -> tuple[str, str]:
        """화면에서 해당 순위 카드에 빨간 강조를 넣고 카드 주변만 캡처한다. (사진경로, 안내문)"""
        label_text = f"🔴 블로그탭 {best['rank']}위 노출 · {target_name or query}"
        try:
            marked = page.evaluate(_JS_BLOG_MARK, {"rank": best["rank"], "label": label_text})
            page.wait_for_timeout(350)
            if not (marked and marked.get("ok")):
                return "", f"{best['rank']}위 카드를 화면에서 찾지 못했습니다"
            # 카드 주변만 잘라 캡처한다 — 옆 광고 지면을 빼고 카드가 잘 보이게.
            vw = float(marked.get("vw") or 1280)
            vh = float(marked.get("vh") or 900)
            cx = float(marked.get("x") or 0)
            cy = float(marked.get("y") or 0)
            ch = float(marked.get("h") or 0)
            cw = float(marked.get("w") or vw)
            clip_w = min(vw, max(cw + 80, 830 if vw >= 900 else vw))
            clip_h = min(vh, 700 if vh >= 700 else vh)
            clip_x = max(0.0, min(cx + cw / 2 - clip_w / 2, vw - clip_w))
            if cy + ch <= clip_h:
                clip_y = 0.0          # 카드가 첫 화면 안에 있으면 검색창·탭까지 함께
            elif cy - 40 >= 0 and cy + ch - (cy - 40) <= clip_h:
                clip_y = cy - 40
            else:
                clip_y = max(0.0, min(cy + ch / 2 - clip_h / 2, vh - clip_h))
            clip = {"x": clip_x, "y": clip_y, "width": clip_w, "height": clip_h}
            shot_type = "png" if shot_path.suffix.lower() == ".png" else "jpeg"
            if shot_type == "jpeg":
                page.screenshot(path=str(shot_path), type="jpeg", quality=88, clip=clip)
            else:
                page.screenshot(path=str(shot_path), type="png", clip=clip)
            if shot_path.exists() and shot_path.stat().st_size > 3000:
                return str(shot_path), ""
            return "", "카드 강조는 했지만 캡처 파일이 비었습니다"
        except Exception as e:
            self.log(f"   블로그탭 강조 캡처 실패 · {type(e).__name__}: {e}")
            return "", f"강조 캡처 실패({type(e).__name__})"

    def blog_capture_hit(self, query: str, target_name: str, best: dict,
                         shot_path: Path) -> dict:
        """1단계에서 이미 찾아 둔 상위 글(best)만 화면에서 강조해 캡처한다.

        목록을 다시 조회하지 않는다(HTTP 재조회·브라우저 목록 재읽기 모두 생략).
        반환: {screenshot, note, rank, page}
        """
        result = {"screenshot": "", "note": "", "rank": best.get("rank") or 0, "page": ""}
        if not self.ok:
            result["note"] = "브라우저 미준비"
            return result
        if not (best or {}).get("rank"):
            result["note"] = "순위 정보 없음"
            return result
        shot_path = Path(shot_path)
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        page, page_items, shot_label = self._blog_shot_page(query)
        result["page"] = shot_label
        if page is None:
            result["note"] = f"강조 캡처용 화면을 열지 못했습니다 · {shot_label}"
            return result
        best, note = self._locate_blog_card(best, page_items)
        if note:
            result["note"] = note
            return result
        shot, note = self._mark_blog_card(page, best, target_name, query, shot_path)
        result["screenshot"] = shot
        result["note"] = note
        result["rank"] = best.get("rank") or result["rank"]
        return result

    def html(self, url: str, *, mobile: bool = True, wait_ms: int = 3000,
             wait_selector: str = "", wait_js: str = "", settle_ms: int = 250,
             wait_timeout_ms: int = 8000, images_ms: int = 1200) -> str:
        """한 페이지를 실제 Chrome으로 열고 지금 화면의 HTML을 돌려준다(플레이스 상세 파싱용)."""
        final, html = self.url_and_html(url, mobile=mobile, wait_ms=wait_ms, wait_selector=wait_selector,
                                        wait_js=wait_js, settle_ms=settle_ms,
                                        wait_timeout_ms=wait_timeout_ms, images_ms=images_ms)
        return html

    def url_and_html(self, url: str, *, mobile: bool = True, wait_ms: int = 3000,
                     wait_selector: str = "", wait_js: str = "", settle_ms: int = 250,
                     wait_timeout_ms: int = 8000, images_ms: int = 1200) -> tuple[str, str]:
        """페이지를 열어 (최종 주소, HTML)을 돌려준다."""
        if not self.ok:
            return "", ""
        page = self.page if mobile else self.desktop
        try:
            ready = self._open(page, url, wait_selector=wait_selector, wait_js=wait_js,
                               timeout_ms=wait_timeout_ms, images_ms=images_ms, settle_ms=settle_ms)
            if not ready and wait_ms:
                page.wait_for_timeout(min(int(wait_ms), 1500))
            return page.url, page.content()
        except Exception as e:
            self.log(f"화면 HTML 읽기 실패 · {url} · {type(e).__name__}")
            return "", ""

    def text(self, url: str, *, mobile: bool = False, wait_ms: int = 3500, click_text: str = "",
             wait_selector: str = "", wait_js: str = "", settle_ms: int = 300,
             wait_timeout_ms: int = 4500, images_ms: int = 1500) -> str:
        if not self.ok:
            return ""
        page = self.page if mobile else self.desktop
        try:
            ready = self._open(page, url, wait_selector=wait_selector, wait_js=wait_js,
                               timeout_ms=wait_timeout_ms, images_ms=images_ms)
            if not ready and wait_ms:
                page.wait_for_timeout(min(int(wait_ms), 1500))
            if click_text:
                try:
                    loc = page.get_by_text(click_text, exact=True)
                    if loc.count():
                        loc.first.click(timeout=4000)
                        page.wait_for_timeout(900)
                except Exception:
                    pass
            if settle_ms:
                page.wait_for_timeout(settle_ms)
            return page.inner_text("body", timeout=8000)
        except Exception as e:
            self.log(f"화면 글자 읽기 실패 · {url} · {type(e).__name__}")
            return ""


# ---------------------------------------------------------------- 렌더 (PDF·PNG)
def render(html_path: Path, pdf_path: Path, png_paths: list[Path], log=print,
           page_html_paths: list[Path] | None = None) -> dict:
    """report.html → PDF 1개 + 쪽별 PNG. 가능한 경로를 모두 시도한다."""
    html_path = Path(html_path)
    pdf_path = Path(pdf_path)
    result = {"pdf": False, "pngs": [], "mode": "", "errors": []}

    ok, why = _playwright_ok()
    if ok:
        try:
            from playwright.sync_api import sync_playwright
            with _render_lock():
                with sync_playwright() as p:
                    browser = None
                    for kwargs in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
                        try:
                            browser = p.chromium.launch(headless=True, **kwargs)
                            break
                        except Exception:
                            continue
                    if not browser:
                        raise RuntimeError("브라우저 실행 실패")
                    page = browser.new_page(viewport={"width": 900, "height": 1200}, device_scale_factor=2)
                    page.goto(html_path.resolve().as_uri(), wait_until="load", timeout=45000)
                    page.wait_for_timeout(700)
                    pdf_path.parent.mkdir(parents=True, exist_ok=True)
                    page.pdf(path=str(pdf_path), format="A4", print_background=True,
                             margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
                    result["pdf"] = pdf_path.exists() and pdf_path.stat().st_size > 5000
                    pages = page.query_selector_all(".page")
                    made = []
                    for i, el in enumerate(pages):
                        if i >= len(png_paths):
                            break
                        el.screenshot(path=str(png_paths[i]), type="png")
                        if png_paths[i].exists():
                            made.append(str(png_paths[i]))
                    result["pngs"] = made
                    result["mode"] = "playwright"
                    browser.close()
            if result["pdf"] and len(result["pngs"]) == len(png_paths):
                return result
            log("Playwright 렌더 일부 실패 — Edge/Chrome 명령으로 다시 시도합니다.")
        except Exception as e:
            result["errors"].append(f"playwright: {type(e).__name__}: {e}")
            log(f"Playwright 렌더 실패: {type(e).__name__}: {e}")

    exe = browser_candidates()[0] if browser_candidates() else ""
    if not exe:
        result["errors"].append("Edge/Chrome을 찾지 못했습니다.")
        return result

    if not result["pdf"]:
        try:
            _cli_pdf(exe, html_path, pdf_path)
            result["pdf"] = pdf_path.exists() and pdf_path.stat().st_size > 5000
            result["mode"] = "edge-cli"
        except Exception as e:
            result["errors"].append(f"edge-pdf: {type(e).__name__}: {e}")

    if len(result["pngs"]) < len(png_paths):
        try:
            pages_for_cli = page_html_paths or []
            result["pngs"] = _cli_page_pngs(exe, pages_for_cli, png_paths, log)
            result["mode"] = result["mode"] or "edge-cli"
        except Exception as e:
            result["errors"].append(f"edge-png: {type(e).__name__}: {e}")
    return result


class _render_lock:
    """Playwright 렌더는 한 번에 하나만."""

    def __enter__(self):
        _lock.acquire()

    def __exit__(self, *a):
        _lock.release()


def _profile_dir() -> str:
    return tempfile.mkdtemp(prefix="bonzil-edge-")


def _run(cmd: list[str], timeout: int = 90) -> subprocess.CompletedProcess:
    flags = 0
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)


def _cli_pdf(exe: str, html_path: Path, pdf_path: Path) -> None:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    for headless in ("--headless=new", "--headless"):
        cmd = [
            exe, headless, "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--no-pdf-header-footer", "--no-sandbox", f"--user-data-dir={_profile_dir()}",
            f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri(),
        ]
        _run(cmd, timeout=120)
        if pdf_path.exists() and pdf_path.stat().st_size > 5000:
            return
        try:
            pdf_path.unlink()
        except Exception:
            pass


def _cli_page_pngs(exe: str, page_html_paths: list[Path], png_paths: list[Path], log=print) -> list[str]:
    """쪽마다 만든 단일 페이지 HTML을 각각 캡처한다."""
    made = []
    for i, out in enumerate(png_paths):
        if i >= len(page_html_paths) or not page_html_paths[i].exists():
            log(f"{i + 1}쪽 HTML이 없어 이미지를 건너뜁니다.")
            continue
        single = page_html_paths[i]
        for headless in ("--headless=new", "--headless"):
            cmd = [
                exe, headless, "--disable-gpu", "--hide-scrollbars", "--no-sandbox",
                "--force-device-scale-factor=2", "--window-size=794,1123",
                f"--user-data-dir={_profile_dir()}", f"--screenshot={out}",
                "--virtual-time-budget=3000", single.resolve().as_uri(),
            ]
            _run(cmd, timeout=90)
            if out.exists() and out.stat().st_size > 3000:
                break
        if out.exists() and out.stat().st_size > 3000:
            made.append(str(out))
        else:
            log(f"{i + 1}쪽 이미지 생성 실패")
    return made


def open_path(path: Path) -> None:
    """윈도우 탐색기/기본 앱으로 연다."""
    p = Path(path)
    if sys.platform == "win32":
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])


def scroll_place_list(keyword: str, x=None, y=None, depth: int = 300, target_pid: str | None = None, ext_page=None, start_url: str | None = None) -> list[dict]:
    """실제 브라우저로 네이버 모바일 플레이스 검색 결과를 스크롤해 최대 300위까지 수집한다."""
    import urllib.parse

    if ext_page is None:
        ok, _ = _playwright_ok()
        if not ok:
            return []
    q = urllib.parse.quote(keyword)
    url = start_url or f"https://m.place.naver.com/place/list?query={q}"
    if not start_url and x and y:
        url += f"&x={x}&y={y}"

    collected: list[dict] = []
    seen: set[str] = set()

    def _absorb(obj):
        if isinstance(obj, dict):
            if obj.get("id") and obj.get("name") and ("visitorReviewsTotal" in obj or "visitorReviewCount" in obj or "category" in obj):
                pid = str(obj["id"])
                if pid not in seen:
                    seen.add(pid)
                    collected.append(obj)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    _absorb(v)
        elif isinstance(obj, list):
            for v in obj:
                if isinstance(v, (dict, list)):
                    _absorb(v)

    def _run_on_page(page):
        def on_resp(resp):
            if "graphql" in resp.url:
                try:
                    _absorb(resp.json())
                except Exception:
                    pass

        page.on("response", on_resp)
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            for _ in range(25):
                if collected:
                    break
                page.wait_for_timeout(160)
            try:
                for fr in page.frames:
                    ap = fr.evaluate("() => window.__APOLLO_STATE__ || null")
                    if ap:
                        _absorb(ap)
            except Exception:
                pass
            if not collected:
                try:
                    for fr in page.frames:
                        dom_its = fr.evaluate("""() => {
                            const out = [];
                            for (const li of document.querySelectorAll('li')) {
                                const btns = Array.from(li.querySelectorAll('button'));
                                if (!btns.some(b => (b.textContent || '').trim() === '저장')) continue;
                                if (btns.some(b => (b.textContent || '').trim() === '광고')) continue;
                                const m = li.innerHTML.match(/\\/(?:accommodation|place|restaurant)\\/(\\d+)/);
                                const img = li.querySelector('img[alt]');
                                const nm = img ? (img.getAttribute('alt') || '').trim() : '';
                                if (m && m[1]) out.push({ id: m[1], name: nm || m[1] });
                            }
                            return out;
                        }""")
                        for it in (dom_its or []):
                            pid_s = str(it.get("id") or "")
                            if pid_s and pid_s not in seen:
                                seen.add(pid_s)
                                collected.append(it)
                except Exception:
                    pass

            last_cnt = len(collected)
            stale = 0
            for _ in range(10):
                if len(collected) >= depth:
                    break
                if target_pid and str(target_pid) in seen:
                    break
                page.evaluate("""() => {
                    const sc = document.querySelector('#_list_scroll_container, .Ryr1F, main') || document.scrollingElement;
                    if (sc) sc.scrollTop = sc.scrollHeight;
                    window.scrollTo(0, document.body.scrollHeight);
                }""")
                page.wait_for_timeout(450)
                if len(collected) == last_cnt:
                    stale += 1
                    if stale >= 2:
                        break
                else:
                    stale = 0
                    last_cnt = len(collected)
        finally:
            try:
                page.remove_listener("response", on_resp)
            except Exception:
                pass

    try:
        if ext_page is not None:
            _run_on_page(ext_page)
        else:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                br = None
                for ch in ("msedge", "chrome", None):
                    try:
                        kw = {"headless": True, "args": LAUNCH_ARGS}
                        if ch:
                            kw["channel"] = ch
                        br = p.chromium.launch(**kw)
                        break
                    except Exception:
                        continue
                if not br:
                    return []
                try:
                    ctx = br.new_context(user_agent=MOBILE_UA, viewport={"width": 412, "height": 915}, locale="ko-KR")
                    ctx.add_init_script(INIT_SCRIPT)
                    page = ctx.new_page()
                    _run_on_page(page)
                finally:
                    br.close()
    except Exception:
        return collected
    return collected[:depth]


def find_search_section_urls(keyword: str, ext_page) -> dict[str, str]:
    """m.search.naver.com 검색 결과에서 플레이스 더보기 URL과 실시간예약 더보기 URL을 함께 찾는다."""
    import urllib.parse
    out = {"place_url": "", "booking_url": ""}
    if ext_page is None:
        return out
    q = urllib.parse.quote(keyword)
    search_url = f"https://m.search.naver.com/search.naver?query={q}"
    try:
        ext_page.goto(search_url, wait_until="domcontentloaded", timeout=15000)
        for _ in range(10):
            ext_page.wait_for_timeout(400)
            res = ext_page.evaluate("""() => {
                const links = Array.from(document.querySelectorAll('a[href]')).map(a => ({
                    href: a.getAttribute('href') || '',
                    txt: (a.textContent || '').trim()
                }));
                const b = links.find(x => x.href.includes('place.naver.com/accommodation/list') && (x.href.includes('npay=true') || x.href.includes('booking') || x.txt.includes('더보기')));
                const p = links.find(x => (x.href.includes('place.naver.com/place/list') || x.href.includes('place.naver.com/restaurant/list') || x.href.includes('place.naver.com/accommodation/list')) && !x.href.includes('npay=true') && x.txt.includes('더보기'));
                return { place_url: p ? p.href : '', booking_url: b ? b.href : '' };
            }""")
            if res and (res.get("place_url") or res.get("booking_url")):
                out["place_url"] = res.get("place_url") or ""
                out["booking_url"] = res.get("booking_url") or ""
                break
    except Exception:
        pass
    return out


def _norm_place_name(s: str) -> str:
    import re
    return re.sub(r"[\s·\-_()\[\]]+", "", (s or "").strip()).lower()


def scroll_booking_rank(keyword: str, target_pid: str, depth: int = 150, target_name: str = "", ext_page=None, preloaded_url: str = "") -> tuple[int | None, list[dict]]:
    """네이버 모바일 검색의 '펜션 실시간 예약' 섹션 기준 실제 실시간예약 순위와 상위 15곳을 구한다(광고 제외)."""
    import urllib.parse

    if not target_pid and not target_name:
        return None, []
    if ext_page is None:
        ok, _ = _playwright_ok()
        if not ok:
            return None, []
    q = urllib.parse.quote(keyword)
    search_url = f"https://m.search.naver.com/search.naver?query={q}"

    _JS_DOM_ITEMS = """() => {
        const out = [];
        const lis = Array.from(document.querySelectorAll('li'));
        for (const li of lis) {
            const btns = Array.from(li.querySelectorAll('button'));
            const hasSave = btns.some(b => (b.textContent || '').trim() === '저장');
            if (!hasSave) continue;
            const hasAd = btns.some(b => (b.textContent || '').trim() === '광고');
            if (hasAd) continue;
            const m = li.innerHTML.match(/\\/(?:accommodation|place)\\/(\\d+)/);
            const img = li.querySelector('img[alt]');
            let name = img ? (img.getAttribute('alt') || '').trim() : '';
            if (!name && btns[0]) {
                name = (btns[0].textContent || '').replace(/네이버페이|예약|톡톡|쿠폰/g, '').trim();
            }
            if (!name && !(m && m[1])) continue;
            out.push({ id: (m && m[1]) ? m[1] : '', name: name || (m ? m[1] : ''), hasBooking: true });
        }
        return out;
    }"""

    collected: list[dict] = []
    seen: set[str] = set()
    t_norm = _norm_place_name(target_name)

    def _merge(items: list[dict]):
        for it in (items or []):
            ps = str(it.get("id") or "")
            nm = _norm_place_name(it.get("name") or "")
            key = ps or nm
            if key and key not in seen:
                seen.add(key)
                collected.append(it)

    def _found_target() -> bool:
        if target_pid and str(target_pid) in seen:
            return True
        if t_norm and t_norm in seen:
            return True
        if t_norm:
            for it in collected:
                if _norm_place_name(it.get("name") or "") == t_norm:
                    return True
        return False

    def _run_on_page(page):
        if preloaded_url:
            page.goto(preloaded_url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(1500)
        else:
            page.goto(search_url, wait_until="domcontentloaded", timeout=15000)
            res_nav = None
            for _ in range(10):
                page.wait_for_timeout(450)
                res_nav = page.evaluate("""() => {
                    const direct = Array.from(document.querySelectorAll('a[href]')).find(a => {
                        const hf = a.getAttribute('href') || '';
                        return hf.includes('place.naver.com/accommodation/list') && (hf.includes('npay=true') || hf.includes('booking') || (a.textContent || '').includes('더보기'));
                    });
                    if (direct) return { step: 'url', url: direct.getAttribute('href') };

                    const hs = Array.from(document.querySelectorAll('h2, h3, strong'));
                    const h = hs.find(x => (x.textContent || '').includes('실시간 예약'));
                    if (!h) return { step: 'none' };
                    const sec = h.closest('.place_section, section') || h.parentElement;
                    if (sec) {
                        const aList = Array.from(sec.querySelectorAll('a[href]')).find(a => {
                            const hf = a.getAttribute('href') || '';
                            return hf.includes('place.naver.com/accommodation/list') || hf.includes('place.naver.com/place/list');
                        });
                        if (aList) return { step: 'url', url: aList.getAttribute('href') };
                    }
                    let root = h.parentElement;
                    for (let i = 0; i < 12 && root; i++) {
                        const els = Array.from(root.querySelectorAll('button, a'));
                        const exp = els.find(b => (b.textContent || '').trim() === '펼쳐서 더보기');
                        if (exp) { exp.click(); return { step: 'expanded' }; }
                        const more = els.find(b => {
                            const t = (b.textContent || '').trim();
                            return t.endsWith('더보기') && t !== '펼쳐서 더보기';
                        });
                        if (more) { more.click(); return { step: 'more' }; }
                        root = root.parentElement;
                    }
                    return { step: 'sec_only' };
                }""")
                if res_nav and res_nav.get("step") != "none":
                    break

            step = (res_nav or {}).get("step") or "none"
            if step == "none":
                return

            if step == "url" and res_nav.get("url"):
                page.goto(res_nav["url"], wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(1500)
            else:
                if step == "expanded":
                    page.wait_for_timeout(900)
                    step = page.evaluate("""() => {
                        const hs = Array.from(document.querySelectorAll('h2, h3'));
                        const h = hs.find(x => (x.textContent || '').includes('실시간 예약'));
                        if (!h) return 'sec_only';
                        let root = h.parentElement;
                        for (let i = 0; i < 12 && root; i++) {
                            const els = Array.from(root.querySelectorAll('button, a'));
                            const more = els.find(b => {
                                const t = (b.textContent || '').trim();
                                return t.endsWith('더보기') && t !== '펼쳐서 더보기';
                            });
                            if (more) { more.click(); return 'more'; }
                            root = root.parentElement;
                        }
                        return 'sec_only';
                    }""")

                if step == "more":
                    for _ in range(30):
                        if "place.naver.com" in page.url:
                            break
                        page.wait_for_timeout(200)
                    page.wait_for_timeout(1400)

        def _collect_all_frames():
            for fr in page.frames:
                try:
                    _merge(fr.evaluate(_JS_DOM_ITEMS))
                except Exception:
                    pass

        _collect_all_frames()

        last_cnt = len(collected)
        stale = 0
        for _ in range(16):
            if _found_target() or len(collected) >= depth:
                break
            for fr in page.frames:
                try:
                    fr.evaluate("""() => {
                        const sc = document.querySelector('#_list_scroll_container, .Ryr1F, main') || document.scrollingElement;
                        if (sc) sc.scrollTop = sc.scrollHeight;
                        window.scrollTo(0, document.body.scrollHeight);
                    }""")
                except Exception:
                    pass
            page.wait_for_timeout(550)
            _collect_all_frames()
            if len(collected) == last_cnt:
                stale += 1
                if stale >= 3:
                    break
            else:
                stale = 0
                last_cnt = len(collected)

    try:
        if ext_page is not None:
            _run_on_page(ext_page)
        else:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                br = None
                for ch in ("msedge", "chrome", None):
                    try:
                        kw = {"headless": True, "args": LAUNCH_ARGS}
                        if ch:
                            kw["channel"] = ch
                        br = p.chromium.launch(**kw)
                        break
                    except Exception:
                        continue
                if not br:
                    return None, []
                try:
                    ctx = br.new_context(user_agent=MOBILE_UA, viewport={"width": 412, "height": 915}, locale="ko-KR")
                    ctx.add_init_script(INIT_SCRIPT)
                    page = ctx.new_page()
                    _run_on_page(page)
                finally:
                    br.close()
    except Exception:
        pass

    rk = None
    for idx, it in enumerate(collected, 1):
        if (target_pid and str(it.get("id")) == str(target_pid)) or (t_norm and _norm_place_name(it.get("name") or "") == t_norm):
            rk = idx
            break
    top15 = [
        {"rank": i, "id": str(it.get("id") or ""), "name": it.get("name") or "", "hasBooking": True}
        for i, it in enumerate(collected[:15], 1)
    ]
    return rk, top15

