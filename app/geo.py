"""홈페이지 SEO · AI 검색(GEO) · 전환율 진단 묶음."""
from __future__ import annotations

import re

from .util import clamp, fmt_int, to_int

ENGINES = [("chatgpt", "ChatGPT"), ("gemini", "Gemini"), ("perplexity", "Perplexity")]


def region_of(facts: dict) -> str:
    p = facts.get("place") or {}
    addr = p.get("road_address") or p.get("address") or ""
    toks = [t for t in re.split(r"\s+", addr) if t]
    for i, t in enumerate(toks):
        if t.endswith(("시", "군", "구")) and i + 1 < len(toks):
            return t[:-1] if t.endswith("시") else t
    return toks[1] if len(toks) > 1 else ""


def queries_for(facts: dict) -> dict:
    p = facts.get("place") or {}
    q = facts.get("geo_queries") or {}
    keyword = (facts.get("input") or {}).get("keyword") or ""
    region = region_of(facts)
    category = p.get("category") or "펜션"
    search_cat = "펜션" if "민박" in category else category
    local = q.get("local") or (keyword if keyword else f"{region} {search_cat} 추천".strip())
    brand = q.get("brand") or f"{p.get('name') or '이 업체'} 어떤 곳이야?"
    return {"local": local, "brand": brand}


def engine_rows(facts: dict) -> list[dict]:
    checks = facts.get("geo_checks") or {}
    gem = facts.get("geo_gemini") or {}
    rows = []
    for key, label in ENGINES:
        c = checks.get(key) or {}
        local = c.get("local") or "미측정"
        brand = c.get("brand") or "미측정"
        note = c.get("note") or ""
        if key == "gemini" and gem:
            for slot in ("local", "brand"):
                g = gem.get(slot) or {}
                if g.get("measured"):
                    local = "언급" if g.get("mentioned") else "미언급"
                    if slot == "local":
                        note = note or (g.get("excerpt") or "")
                    break
            brand = "언급" if (gem.get("brand") or {}).get("mentioned") else brand
            if not (gem.get("brand") or {}).get("measured"):
                brand = c.get("brand") or "미측정"
        rows.append({"engine": label, "local": local, "brand": brand, "note": clamp(note, 80)})
    return rows


def homepage_rows(facts: dict) -> list[dict]:
    site = facts.get("homepage_audit") or {}
    if not site:
        return []
    if not site.get("ok"):
        return [{"label": "홈페이지 접속", "value": site.get("error") or "접속 실패", "judge": "미흡"}]

    def j(ok, partial=False):
        return "통과" if ok else ("부분" if partial else "미흡")

    bots = site.get("robots_bots") or {}
    blocked = [b for b in ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot") if bots.get(b) == "blocked"]
    title = site.get("title") or ""
    h1 = (site.get("h1") or [""])[0]
    desc = site.get("description") or ""
    schemas = site.get("schema_types") or []
    imgs = to_int(site.get("images"))
    noalt = to_int(site.get("images_no_alt"))
    out = [
        {"label": "title", "value": f"{clamp(title, 34)} ({len(title)}자)", "judge": j(20 <= len(title) <= 45, bool(title))},
        {"label": "H1", "value": (clamp(h1, 30) if h1 else "없음") + f" · {site.get('h2_count', 0)}개 소제목", "judge": j(bool(h1) and site.get("h1_count") == 1)},
        {"label": "meta description", "value": (clamp(desc, 32) if desc else "없음") + f" ({len(desc)}자)", "judge": j(60 <= len(desc) <= 120, bool(desc))},
        {"label": "canonical · OG", "value": ("canonical 있음" if site.get("canonical") else "canonical 없음")
         + " · " + ("OG 있음" if site.get("og_title") else "OG 없음"), "judge": j(bool(site.get("canonical")) and bool(site.get("og_title")), bool(site.get("canonical")))},
        {"label": "AI 검색봇", "value": ("차단 " + ", ".join(blocked)) if blocked else "검색봇 허용", "judge": j(not blocked, not blocked)},
        {"label": "sitemap · robots", "value": (f"sitemap {site.get('sitemap_urls', 0)}개 URL" if site.get("sitemap") else "sitemap 없음")
         + (" · robots 있음" if site.get("robots_txt") else " · robots 없음"), "judge": j(bool(site.get("sitemap")))},
        {"label": "구조화 데이터", "value": (", ".join(schemas[:4]) if schemas else "없음"), "judge": j(bool(schemas))},
        {"label": "이미지 alt", "value": f"{imgs}장 중 {noalt}장 비어 있음", "judge": j(imgs > 0 and noalt == 0, imgs > 0 and noalt / max(imgs, 1) < 0.3)},
        {"label": "전환 버튼", "value": f"CTA {site.get('cta_count', 0)}개 · 전화 {site.get('tel_links', 0)} · 예약 {site.get('booking_links', 0)}", "judge": j(site.get("cta_count", 0) > 0 and site.get("tel_links", 0) > 0, site.get("cta_count", 0) > 0)},
        {"label": "측정 도구", "value": ("GA4 있음" if site.get("has_ga4") else "GA4 없음")
         + (" · GTM 있음" if site.get("has_gtm") else " · GTM 없음")
         + (" · 네이버 분석 있음" if site.get("has_naver_analytics") else ""), "judge": j(site.get("has_ga4") or site.get("has_gtm"))},
    ]
    return out


def place_geo_rows(facts: dict) -> list[dict]:
    """홈페이지가 없는 업체: 플레이스·지도에서 AI 검색에 잡히는 재료만 본다."""
    p = facts.get("place") or {}
    k = facts.get("kakao") or {}
    g = facts.get("google") or {}
    a = facts.get("homepage_audit") or {}
    rows = [
        {"label": "네이버 AI 브리핑", "value": "노출 대상" if p.get("has_ai_briefing") else "없음",
         "judge": "통과" if p.get("has_ai_briefing") else "미흡"},
        {"label": "제3자 후기", "value": f"블로그·카페 {fmt_int(p.get('review_blog_cafe'))}건",
         "judge": "통과" if to_int(p.get("review_blog_cafe")) >= 20 else ("부분" if to_int(p.get("review_blog_cafe")) > 0 else "미흡")},
        {"label": "카카오맵", "value": ("등록 · 리뷰 " + str(k.get("reviews", 0)) + "건") if k.get("found") else "검색 결과 없음",
         "judge": "통과" if k.get("found") and k.get("phone") else ("부분" if k.get("found") else "미흡")},
        {"label": "구글 지도", "value": (f"{g.get('name')} / {g.get('category') or '분류 없음'}") if g.get("found") else "확인하지 못함",
         "judge": "통과" if g.get("found") and g.get("phone") else ("부분" if g.get("found") else "확인 필요")},
        {"label": "업체가 쓴 설명", "value": f"상세설명 {fmt_int(p.get('description_chars'))}자 · FAQ "
         + ("있음" if "Q." in (p.get("description") or "") else "없음"),
         "judge": "통과" if to_int(p.get("description_chars")) >= 600 else "부분"},
        {"label": "AI가 인용할 숫자", "value": (f"1박 {p.get('booking', {}).get('room', {}).get('min_price') or '—'}원 · 기준 "
         f"{p.get('booking', {}).get('room', {}).get('base_guests') or '—'}인"), "judge": "부분"},
        {"label": "플레이스 밖 자산", "value": ("홈페이지 없음" if not a else "홈페이지 있음"), "judge": "미흡" if not a else "통과"},
    ]
    return rows


def dropout(facts: dict) -> dict:
    p = facts.get("place") or {}
    site = facts.get("homepage_audit") or {}
    k = facts.get("kakao") or {}
    g = facts.get("google") or {}
    bots = site.get("robots_bots") or {}
    blocked = [b for b in ("OAI-SearchBot", "Claude-SearchBot", "PerplexityBot") if bots.get(b) == "blocked"]
    desc = p.get("description") or ""
    citation_items = [
        {"label": "색인", "state": ("막힘" if blocked or site.get("noindex") else "통과" if site.get("ok") else "확인 필요"),
         "desc": ("AI 검색봇이 robots.txt에서 막혀 있습니다." if blocked else
                  "noindex가 걸려 있습니다." if site.get("noindex") else
                  "홈페이지가 없어 색인할 본문이 없습니다." if not site.get("ok") else
                  "robots·sitemap에서 막힌 곳이 없습니다.")},
        {"label": "인용 문장", "state": ("통과" if len(desc) >= 600 and "Q." in desc else "부분" if desc else "미흡"),
         "desc": (f"상세설명 {fmt_int(p.get('description_chars'))}자, FAQ " + ("있음" if "Q." in desc else "없음") + ".") if desc else "AI가 그대로 인용할 문장이 없습니다."},
        {"label": "구조화 데이터", "state": ("통과" if site.get("schema_types") else "미흡" if site.get("ok") else "확인 필요"),
         "desc": (", ".join(site.get("schema_types") or []) or "JSON-LD가 없습니다.") if site.get("ok") else "홈페이지가 없어 확인할 수 없습니다."},
        {"label": "최신성", "state": ("통과" if p.get("news") and (p["news"][0].get("date") or "") >= "20260101" else "부분"),
         "desc": (f"최근 소식 {p['news'][0].get('date', '')}." if p.get("news") else "최근 소식이 없습니다.")},
    ]
    map_items = [
        {"label": "Google 비즈니스", "state": ("통과" if g.get("found") and g.get("phone") else "부분" if g.get("found") else "확인 필요"),
         "desc": (f"이름 {g.get('name')} / 분류 {g.get('category') or '없음'}." if g.get("found") else "구글 지도에서 업체를 확인하지 못했습니다.")},
        {"label": "네이버 플레이스", "state": ("통과" if p.get("virtual_phone") and to_int(p.get("review_visitor")) >= 10 else "부분"),
         "desc": (f"리뷰 {p.get('review_visitor', 0)}건 · 0507 " + ("있음" if p.get("virtual_phone") else "없음") + ".")},
        {"label": "카카오맵", "state": ("통과" if k.get("found") and k.get("phone") else "부분" if k.get("found") else "미흡"),
         "desc": (f"리뷰 {k.get('reviews', 0)}건 · 전화 " + ("있음" if k.get("phone") else "없음") + ".") if k.get("found") else "카카오맵에서 찾지 못했습니다."},
        {"label": "이름·주소 일치",
         "state": ("부분" if g.get("found") and _norm_name(g.get("name")) != _norm_name(p.get("name"))
                   else "통과" if g.get("found") else "확인 필요"),
         "desc": (f"구글은 '{g.get('name')}'으로 표기합니다. 플레이스 상호와 다릅니다."
                  if g.get("found") and _norm_name(g.get("name")) != _norm_name(p.get("name"))
                  else "이름과 주소가 플레이스와 같습니다." if g.get("found")
                  else "구글 지도에서 확인하지 못했습니다.")},
    ]
    return {
        "citation": {"title": "본문 인용 탈락", "desc": "색인·문장·구조화 데이터에서 빠지는 경우", "items": citation_items},
        "map": {"title": "지도 카드 탈락", "desc": "지도·비즈니스 정보에서 빠지는 경우", "items": map_items},
        "order": [
            "색인과 지도 등록을 먼저 맞춥니다. 여기가 막히면 나머지는 효과가 없습니다.",
            "첫 화면에 인원·가격·지역을 담은 인용 문장을 넣습니다.",
            "구조화 데이터와 최신 소식으로 사실을 확인해 줍니다.",
        ],
    }


def _norm_name(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def default_verdict(facts: dict) -> str:
    p = facts.get("place") or {}
    if facts.get("homepage_audit"):
        return "홈페이지와 지도 정보를 같은 사실로 맞추는 것이 먼저입니다. AI 검색은 확인된 문장을 인용합니다."
    return (f"홈페이지가 없어 AI가 인용할 업체 문장이 플레이스 상세설명 {fmt_int(p.get('description_chars'))}자뿐입니다. "
            "지도 채널의 이름·분류·전화를 먼저 맞추면 AI 답변에 잡힐 재료가 생깁니다.")
