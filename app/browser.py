"""브라우저 실행: 화면 캡처·PDF·쪽별 PNG.

1순위 Playwright(설치된 Edge/Chrome 채널 사용, 크로미움 내려받기 불필요)
2순위 Edge/Chrome 실행 파일의 headless 명령
둘 다 없으면 PDF를 만들 수 없으므로 안내 문구를 돌려준다.
"""
from __future__ import annotations

import os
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
