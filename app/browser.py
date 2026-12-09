"""브라우저 실행: 화면 캡처·PDF·쪽별 PNG.

1순위 Playwright(설치된 Edge/Chrome 채널 사용, 크로미움 내려받기 불필요)
2순위 Edge/Chrome 실행 파일의 headless 명령
둘 다 없으면 PDF를 만들 수 없으므로 안내 문구를 돌려준다.
"""
from __future__ import annotations

import os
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
  if (/이용이 제한|자동 검색을 방지|보안 절차/.test(bodyTxt)) return {found: false, blocked: true, items: []};
  const cont = document.querySelector('.fds-ugc-single-intention-item-list-tab');
  if (!cont) return {found: false, blocked: false, items: []};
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
  if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
  el.style.border = '4px solid #ef4444';
  el.style.borderRadius = '12px';
  el.style.background = 'rgba(239, 68, 68, 0.04)';
  el.style.boxShadow = '0 4px 14px rgba(239,68,68,0.22)';
  const badge = document.createElement('div');
  badge.textContent = arg.label;
  badge.setAttribute('data-bon-blog-badge', '1');
  badge.style.cssText = 'position:absolute;left:10px;top:6px;z-index:9999;background:#ef4444;color:#fff;'
    + 'font:700 12px/1.35 -apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;'
    + 'padding:4px 10px;border-radius:999px;box-shadow:0 3px 10px rgba(0,0,0,.25);white-space:nowrap;';
  el.style.paddingTop = '30px';
  el.appendChild(badge);
  const first = el.getBoundingClientRect();
  const docTop = first.top + window.scrollY;
  const docBottom = docTop + first.height;
  const vh = window.innerHeight;
  if (docBottom <= vh - 16) {
    window.scrollTo(0, 0);           // 카드가 첫 화면에 다 들어오면 검색창부터 보여 준다
  } else {
    el.scrollIntoView({block: 'center', inline: 'nearest'});
  }
  const r = el.getBoundingClientRect();
  return {ok: true, x: r.x, y: r.y, w: r.width, h: r.height,
          vw: window.innerWidth, vh: vh};
}"""


def _norm_kr(s: str) -> str:
    """비교용 정규화 — 공백·가운뎃점 제거, 소문자."""
    return re.sub(r"[\s\u00b7\u318d·]", "", str(s or "")).lower()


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

    def __init__(self, log=print):
        self.log = log
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None
        self.desktop = None
        self.ok = False
        self.note = ""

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
            if self.context:
                self.context.close()
            if self.desktop:
                self.desktop.close()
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
        last = None
        for kwargs in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                self.browser = self.pw.chromium.launch(headless=True, **kwargs)
                self.note = f"launch {kwargs or 'chromium'}"
                break
            except Exception as e:
                last = e
        if not self.browser:
            self.note = f"브라우저 실행 실패 · {last}"
            return
        self.context = self.browser.new_context(
            viewport={"width": 390, "height": 844}, device_scale_factor=2,
            user_agent=MOBILE_UA, locale="ko-KR", timezone_id="Asia/Seoul",
        )
        self.page = self.context.new_page()
        self.desktop = self.browser.new_context(
            viewport={"width": 1280, "height": 900}, device_scale_factor=1,
            user_agent=DESKTOP_UA, locale="ko-KR", timezone_id="Asia/Seoul",
        ).new_page()
        self.ok = True
        self.log(f"브라우저 준비됨 ({self.note})")

    # ------------------------------------------------------------ 캡처
    def shot(self, url: str, path: Path, *, mobile: bool = True, wait_ms: int = 3500,
             full_page: bool = False, scroll_y: int = 0, click_text: str = "") -> bool:
        if not self.ok:
            return False
        page = self.page if mobile else self.desktop
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            page.wait_for_timeout(wait_ms)
            if click_text:
                try:
                    loc = page.get_by_text(click_text, exact=True)
                    if loc.count():
                        loc.first.click(timeout=4000)
                        page.wait_for_timeout(1200)
                except Exception:
                    pass
            if scroll_y:
                try:
                    page.evaluate(f"window.scrollTo(0, {int(scroll_y)})")
                    page.wait_for_timeout(600)
                except Exception:
                    pass
            page.screenshot(path=str(path), type="jpeg", quality=82, full_page=full_page)
            return path.exists() and path.stat().st_size > 3000
        except Exception as e:
            self.log(f"화면 캡처 실패 · {url} · {type(e).__name__}")
            return False

    # ------------------------------------------------ 네이버 블로그탭 상위 노출
    def _blog_tab_items(self, query: str, limit: int = 20) -> tuple[list[dict], object, str]:
        """블로그탭 목록을 읽는다. 모바일이 막히면 PC 화면으로 한 번 더 시도한다."""
        import urllib.parse

        q = urllib.parse.quote(query)
        # PC 화면이 가장 안정적이다(모바일 검색 화면은 네이버가 자주 막는다). 막히면 모바일로 재시도.
        attempts = (("PC", BLOG_TAB_URL_PC.format(q=q), False),
                    ("모바일", BLOG_TAB_URL_MOBILE.format(q=q), True))
        note = ""
        for label, url, mobile in attempts:
            page = self.page if mobile else self.desktop
            if page is None:
                continue
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                try:
                    page.wait_for_load_state("networkidle", timeout=7000)
                except Exception:
                    pass
                page.wait_for_timeout(2200)
                # 목록이 지연 로딩되는 경우가 있어 한 번 훑어 내린 뒤 맨 위로 돌아온다.
                try:
                    for _ in range(3):
                        page.evaluate("() => window.scrollBy(0, window.innerHeight * 0.9)")
                        page.wait_for_timeout(500)
                    page.evaluate("() => window.scrollTo(0, 0)")
                    page.wait_for_timeout(400)
                except Exception:
                    pass
                data = page.evaluate(_JS_BLOG_ITEMS) or {}
            except Exception as e:
                note = f"{label} 화면 열기 실패({type(e).__name__})"
                continue
            if data.get("blocked"):
                note = f"{label} 화면 접근 제한(네이버 자동 검색 차단)"
                continue
            items = data.get("items") or []
            if not items:
                note = f"{label} 화면에서 블로그 목록을 찾지 못함"
                continue
            return items[:limit], page, label
        return [], None, note

    def blog_search_and_mark(self, query: str, target_name: str, *, official_blog_ids=None,
                             address_hints=None, shot_path: Path | None = None,
                             limit: int = 20) -> dict:
        """네이버 블로그탭 상위 노출을 확인하고, 매칭된 카드에 빨간 강조를 넣어 캡처한다.

        반환: {query, checked, matched, best, screenshot, page, note}
        """
        result = {"query": query, "checked": 0, "matched": [], "best": None,
                  "screenshot": "", "page": "", "note": ""}
        if not self.ok or not str(query or "").strip():
            result["note"] = "브라우저 미준비" if not self.ok else "키워드 없음"
            return result
        official = {b for b in (_clean_blog_id(x).lower() for x in (official_blog_ids or [])) if b}
        hints = [str(h) for h in (address_hints or []) if str(h or "").strip()]
        items, page, label = self._blog_tab_items(query, limit=limit)
        if not items and "제한" in (label or ""):
            # 네이버가 잠깐 막는 경우가 있어 한 번만 쉬었다 다시 시도한다.
            time.sleep(6)
            items, page, label = self._blog_tab_items(query, limit=limit)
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
        if shot_path is None or page is None:
            return result
        shot_path = Path(shot_path)
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        label_text = f"🔴 블로그탭 {best['rank']}위 노출 · {target_name or query}"
        try:
            marked = page.evaluate(_JS_BLOG_MARK, {"rank": best["rank"], "label": label_text})
            page.wait_for_timeout(700)
            if marked and marked.get("ok"):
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
                    result["screenshot"] = str(shot_path)
                else:
                    result["note"] = "카드 강조는 했지만 캡처 파일이 비었습니다"
            else:
                result["note"] = f"{best['rank']}위 카드를 화면에서 찾지 못했습니다"
        except Exception as e:
            result["note"] = f"강조 캡처 실패({type(e).__name__})"
            self.log(f"   블로그탭 강조 캡처 실패 · {type(e).__name__}: {e}")
        return result

    def text(self, url: str, *, mobile: bool = False, wait_ms: int = 3500, click_text: str = "") -> str:
        if not self.ok:
            return ""
        page = self.page if mobile else self.desktop
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass
            page.wait_for_timeout(wait_ms)
            if click_text:
                try:
                    loc = page.get_by_text(click_text, exact=True)
                    if loc.count():
                        loc.first.click(timeout=4000)
                        page.wait_for_timeout(1200)
                except Exception:
                    pass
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


def scroll_place_list(keyword: str, x=None, y=None, depth: int = 300, target_pid: str | None = None) -> list[dict]:
    """실제 브라우저로 네이버 모바일 플레이스 검색 결과를 스크롤해 최대 300위까지 수집한다."""
    import urllib.parse

    ok, _ = _playwright_ok()
    if not ok:
        return []
    q = urllib.parse.quote(keyword)
    url = f"https://m.place.naver.com/place/list?query={q}"
    if x and y:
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

    with _lock:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                br = None
                for ch in ("msedge", "chrome", None):
                    try:
                        kw = {"headless": True}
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
                    page = ctx.new_page()

                    def on_resp(resp):
                        if "graphql" in resp.url:
                            try:
                                _absorb(resp.json())
                            except Exception:
                                pass

                    page.on("response", on_resp)
                    page.goto(url, wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(700)
                    try:
                        ap = page.evaluate("() => window.__APOLLO_STATE__ || null")
                        if ap:
                            _absorb(ap)
                    except Exception:
                        pass

                    last_cnt = len(collected)
                    stale = 0
                    for _ in range(8):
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
                    br.close()
        except Exception:
            return collected
    return collected[:depth]
