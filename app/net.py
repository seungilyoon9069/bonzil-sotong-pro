"""HTTP 수집 도구. 표준 라이브러리만 쓴다(설치 실패 지점을 줄이기 위해)."""
from __future__ import annotations

import gzip
import html as html_mod
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zlib

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class FetchError(Exception):
    pass


def fetch(url: str, *, ua: str = MOBILE_UA, timeout: float = 20.0,
          referer: str = "", max_bytes: int = 4_000_000, retries: int = 2) -> tuple[str, bytes]:
    """(최종 URL, 본문 바이트). 리다이렉트는 자동으로 따라간다. 429/503 시 잠시 쉬고 재시도한다."""
    import time as _time
    headers = {
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
        "Accept-Encoding": "gzip, deflate",
        "Cache-Control": "no-cache",
    }
    if referer:
        headers["Referer"] = referer

    last_err: FetchError | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read(max_bytes + 1)
                enc = (r.headers.get("Content-Encoding") or "").lower()
                final = r.geturl()
                status = r.status
                last_err = None
                break
        except urllib.error.HTTPError as e:
            last_err = FetchError(f"HTTP {e.code} · {url}")
            if e.code in (429, 503) and attempt < retries:
                _time.sleep(2.5 * (attempt + 1))
                continue
            raise last_err from e
        except urllib.error.URLError as e:
            raise FetchError(f"접속 실패 · {getattr(e, 'reason', e)}") from e
        except Exception as e:
            raise FetchError(f"{type(e).__name__} · {e} · {url}") from e
    if last_err is not None:
        raise last_err
    if enc == "gzip":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    elif enc == "deflate":
        try:
            raw = zlib.decompress(raw)
        except Exception:
            pass
    if status >= 400:
        raise FetchError(f"HTTP {status} · {url}")
    return final, raw


def fetch_text(url: str, **kw) -> tuple[str, str]:
    final, raw = fetch(url, **kw)
    charset = "utf-8"
    m = re.search(rb'charset=["\']?([\w\-]+)', raw[:4000], re.I)
    if m:
        charset = m.group(1).decode("ascii", "ignore")
    try:
        return final, raw.decode(charset, "replace")
    except LookupError:
        return final, raw.decode("utf-8", "replace")


def meta(html: str, name: str) -> str:
    pats = [
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']*)',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']{re.escape(name)}["\']',
    ]
    for p in pats:
        m = re.search(p, html or "", re.I | re.S)
        if m:
            return html_mod.unescape(m.group(1)).strip()
    return ""


def title_of(html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.I | re.S)
    return html_mod.unescape(re.sub(r"\s+", " ", m.group(1))).strip() if m else ""


def strip_html(html: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html or "")
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def absolute(base: str, href: str) -> str:
    try:
        return urllib.parse.urljoin(base, href)
    except Exception:
        return href


def _jsonld_types(html: str) -> list[str]:
    types: list[str] = []
    for m in re.finditer(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html or ""):
        body = m.group(1).strip()
        try:
            data = json.loads(body)
        except Exception:
            types += [t for t in re.findall(r'"@type"\s*:\s*"([^"]+)"', body)]
            continue
        stack = [data]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                t = cur.get("@type")
                if isinstance(t, str):
                    types.append(t)
                elif isinstance(t, list):
                    types += [x for x in t if isinstance(x, str)]
                stack += [v for v in cur.values() if isinstance(v, (dict, list))]
            elif isinstance(cur, list):
                stack += [v for v in cur if isinstance(v, (dict, list))]
    out = []
    for t in types:
        if t not in out:
            out.append(t)
    return out


def _robots_rules(text: str) -> dict:
    """robots.txt 를 봇별 allowed / blocked / not_mentioned 로 요약."""
    groups = []
    cur = {"agents": [], "disallow": [], "allow": []}
    for line in (text or "").splitlines():
        s = line.split("#", 1)[0].strip()
        if not s or ":" not in s:
            continue
        k, v = s.split(":", 1)
        k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            if cur["agents"] and (cur["disallow"] or cur["allow"]):
                groups.append(cur)
                cur = {"agents": [], "disallow": [], "allow": []}
            cur["agents"].append(v)
        elif k in ("allow", "disallow"):
            if v:
                cur[k].append(v)
    if cur["agents"]:
        groups.append(cur)

    def allowed(bot: str) -> str:
        rel = [g for g in groups if any(a.lower() == bot.lower() for a in g["agents"])]
        if not rel:
            rel = [g for g in groups if "*" in g["agents"]]
            if not rel:
                return "not_mentioned"
        return "blocked" if any(d.strip() == "/" for d in rel[0]["disallow"]) else "allowed"

    bots = ["OAI-SearchBot", "Claude-SearchBot", "PerplexityBot", "GPTBot", "ClaudeBot",
            "Google-Extended", "CCBot"]
    return {b: allowed(b) for b in bots}


def site_audit(url: str) -> dict:
    """공식 홈페이지의 SEO·GEO·전환율 기본 상태(57항목 중 즉시 확인 가능한 것)."""
    out: dict = {"url": url, "ok": False}
    try:
        final, html = fetch_text(url, ua=DESKTOP_UA)
    except FetchError as e:
        out["error"] = str(e)
        return out

    text = strip_html(html)
    h1s = [html_mod.unescape(re.sub(r"<[^>]+>", "", m)).strip()
           for m in re.findall(r"(?is)<h1[^>]*>(.*?)</h1>", html)][:3]
    h2s = [html_mod.unescape(re.sub(r"<[^>]+>", "", m)).strip()
           for m in re.findall(r"(?is)<h2[^>]*>(.*?)</h2>", html)][:8]
    anchors = re.findall(r"(?is)<a\b([^>]*)>(.*?)</a>", html)
    cta_words = ("예약", "문의", "상담", "전화", "카톡", "카카오", "신청", "booking", "contact", "reserve")
    cta = 0
    booking_links = 0
    tel_links = 0
    kakao_links = 0
    for attrs, inner in anchors:
        label = html_mod.unescape(re.sub(r"<[^>]+>", " ", inner))
        a = attrs.lower()
        if "tel:" in a:
            tel_links += 1
        if "kakao" in a or "kakao" in label.lower():
            kakao_links += 1
        if "예약" in label or "booking" in a or "reserve" in a:
            booking_links += 1
        if any(w in label.lower() for w in cta_words) or "tel:" in a:
            cta += 1
    buttons = len(re.findall(r"(?i)<button\b", html))
    imgs = re.findall(r"(?is)<img\b([^>]*)>", html)
    no_alt = 0
    for attrs in imgs:
        m = re.search(r'alt\s*=\s*["\']([^"\']*)["\']', attrs, re.I)
        if not m or not m.group(1).strip():
            no_alt += 1
    title = title_of(html)
    desc = meta(html, "description")
    robots_meta = meta(html, "robots")

    out.update({
        "ok": True,
        "final_url": final,
        "https": final.startswith("https://"),
        "title": title,
        "title_len": len(title),
        "description": desc,
        "description_len": len(desc),
        "og_title": meta(html, "og:title"),
        "og_image": meta(html, "og:image"),
        "lang": (re.search(r'<html[^>]+lang=["\']([^"\']+)', html, re.I) or [None, ""])[1],
        "viewport": meta(html, "viewport"),
        "canonical": (re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', html, re.I) or [None, ""])[1],
        "robots_meta": robots_meta,
        "noindex": "noindex" in (robots_meta or "").lower(),
        "h1": h1s,
        "h1_count": len(re.findall(r"(?is)<h1[^>]*>", html)),
        "h2": h2s,
        "h2_count": len(h2s),
        "images": len(imgs),
        "images_no_alt": no_alt,
        "has_tel": tel_links > 0,
        "tel_links": tel_links,
        "kakao_links": kakao_links,
        "booking_links": booking_links,
        "cta_count": cta,
        "button_count": buttons,
        "has_booking_link": booking_links > 0,
        "has_gtm": "googletagmanager" in html or "gtag(" in html,
        "has_ga4": bool(re.search(r"G-[A-Z0-9]{6,}", html)),
        "has_naver_analytics": "wcs.naver.net" in html or "wcs_do" in html,
        "has_meta_pixel": "connect.facebook.net" in html or "fbq(" in html,
        "has_jsonld": bool(re.search(r"application/ld\+json", html, re.I)),
        "schema_types": _jsonld_types(html),
        "has_llms_txt": False,
        "robots_txt": "",
        "robots_bots": {},
        "sitemap": "",
        "sitemap_urls": 0,
        "text_chars": len(text),
        "external_links": len(re.findall(r'href=["\']https?://', html, re.I)),
        "has_mobile_phone_text": bool(re.search(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}", html)),
        "page_bytes": len(html.encode("utf-8", "ignore")),
    })

    base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(final))
    for path, key in (("/robots.txt", "robots_txt"), ("/sitemap.xml", "sitemap"), ("/llms.txt", "llms_txt")):
        try:
            _, body = fetch_text(base + path, ua=DESKTOP_UA, timeout=10)
            out[key] = body[:6000]
            if key == "llms_txt":
                out["has_llms_txt"] = True
            if key == "sitemap":
                out["sitemap_urls"] = len(re.findall(r"<loc>", body))
        except FetchError:
            pass
    out["robots_bots"] = _robots_rules(out.get("robots_txt") or "")
    return out


def post_json(url: str, payload: dict | list, *, ua: str = MOBILE_UA, timeout: float = 20.0,
              referer: str = "https://m.place.naver.com/") -> dict | list:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "User-Agent": ua,
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.6",
        "Origin": "https://m.place.naver.com",
        "Referer": referer,
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(4_000_000)
        enc = (r.headers.get("Content-Encoding") or "").lower()
        if enc == "gzip":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            raw = zlib.decompress(raw)
    return json.loads(raw.decode("utf-8", "replace"))
