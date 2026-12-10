"""홈페이지 SEO · AI 검색(GEO) · 전환율 진단 묶음."""
from __future__ import annotations

import re

from .util import clamp, fmt_int, search_category, to_int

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
    search_cat = search_category(p)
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


_SNS_DOMAINS = (
    "instagram.com", "blog.naver.com", "m.blog.naver.com",
    "pf.kakao.com", "youtube.com", "youtu.be", "tiktok.com",
    "modoo.at", "linktr.ee", "litt.ly", "facebook.com",
)


def is_sns_url(url: str) -> bool:
    u = (url or "").lower()
    return any(d in u for d in _SNS_DOMAINS)


def homepage_rows(facts: dict) -> list[dict]:
    site = facts.get("homepage_audit") or {}
    if not site:
        return []
    if is_sns_url(site.get("final_url") or site.get("url") or ""):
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
        {"label": "검색에 뜨는 제목", "value": f"{clamp(title, 34)} ({len(title)}자)", "judge": j(20 <= len(title) <= 45, bool(title))},
        {"label": "첫 화면 큰 제목", "value": (clamp(h1, 30) if h1 else "없음") + f" · 소제목 {site.get('h2_count', 0)}개", "judge": j(bool(h1) and site.get("h1_count") == 1)},
        {"label": "검색 아래 소개글", "value": (clamp(desc, 32) if desc else "없음") + f" ({len(desc)}자)", "judge": j(60 <= len(desc) <= 120, bool(desc))},
        {"label": "카톡·SNS 공유 미리보기", "value": ("대표 주소 지정됨" if site.get("canonical") else "대표 주소 미지정")
         + " · " + ("미리보기 있음" if site.get("og_title") else "미리보기 없음"), "judge": j(bool(site.get("canonical")) and bool(site.get("og_title")), bool(site.get("canonical")))},
        {"label": "챗GPT·AI 검색 허용", "value": ("차단됨 (카페·블로그 설정 때문에 AI가 못 읽음)") if blocked else "AI 검색 열려 있음", "judge": j(not blocked, not blocked)},
        {"label": "검색엔진 안내 파일", "value": (f"전체 목록 {site.get('sitemap_urls', 0)}개" if site.get("sitemap") else "전체 페이지 목록 없음")
         + (" · 안내 파일 있음" if site.get("robots_txt") else " · 안내 파일 없음"), "judge": j(bool(site.get("sitemap")))},
        {"label": "업체 정보 자동 표기", "value": ("적용됨 (" + ", ".join(schemas[:3]) + ")" if schemas else "미설정 (업종·주소 자동 인식 안 됨)"), "judge": j(bool(schemas))},
        {"label": "사진 설명 글", "value": f"{imgs}장 중 {noalt}장 비어 있음", "judge": j(imgs > 0 and noalt == 0, imgs > 0 and noalt / max(imgs, 1) < 0.3)},
        {"label": "바로 전화·예약 버튼", "value": f"바로 누르는 버튼 {site.get('cta_count', 0)}개 · 전화 {site.get('tel_links', 0)} · 예약 {site.get('booking_links', 0)}", "judge": j(site.get("cta_count", 0) > 0 and site.get("tel_links", 0) > 0, site.get("cta_count", 0) > 0)},
        {"label": "방문자 수 확인", "value": ("방문자 통계 연결됨" if (site.get("has_ga4") or site.get("has_naver_analytics")) else "방문자 통계 없음"), "judge": j(site.get("has_ga4") or site.get("has_gtm"))},
    ]
    return out


def place_geo_rows(facts: dict) -> list[dict]:
    """홈페이지가 없는 업체: 플레이스·지도에서 AI 검색에 잡히는 재료만 본다."""
    p = facts.get("place") or {}
    k = facts.get("kakao") or {}
    g = facts.get("google") or {}
    a = facts.get("homepage_audit") or {}
    sns_only = is_sns_url(a.get("final_url") or a.get("url") or "")
    asset_val = "자사 홈페이지 없음 (SNS·블로그만 연결)" if sns_only else ("홈페이지 없음" if not a else "홈페이지 있음")
    asset_judge = "미흡" if (sns_only or not a) else "통과"
    rows = [
        {"label": "네이버 AI 브리핑", "value": "노출 대상" if p.get("has_ai_briefing") else "없음",
         "judge": "통과" if p.get("has_ai_briefing") else "미흡"},
        {"label": "제3자 후기", "value": f"블로그·카페 {fmt_int(p.get('review_blog_cafe'))}건",
         "judge": "통과" if to_int(p.get("review_blog_cafe")) >= 20 else ("부분" if to_int(p.get("review_blog_cafe")) > 0 else "미흡")},
        {"label": "카카오맵", "value": ("등록 · 리뷰 " + str(k.get("reviews", 0)) + "건") if k.get("found") else "검색 결과 없음",
         "judge": "통과" if k.get("found") and k.get("phone") else ("부분" if k.get("found") else "미흡")},
        {"label": "구글 지도", "value": (f"{g.get('name')} / {g.get('category') or '분류 없음'}") if g.get("found") else "확인하지 못함",
         "judge": "통과" if g.get("found") and g.get("phone") else ("부분" if g.get("found") else "확인 필요")},
        {"label": "업체가 쓴 설명", "value": f"상세설명 {fmt_int(p.get('description_chars'))}자 · 자주 묻는 질문 "
         + ("있음" if "Q." in (p.get("description") or "") else "없음"),
         "judge": "통과" if to_int(p.get("description_chars")) >= 600 else "부분"},
        {"label": "AI가 인용할 숫자", "value": (f"1박 {p.get('booking', {}).get('room', {}).get('min_price') or '—'}원 · 기준 "
         f"{p.get('booking', {}).get('room', {}).get('base_guests') or '—'}인"), "judge": "부분"},
        {"label": "자사 홈페이지", "value": asset_val, "judge": asset_judge},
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
    sns_only = is_sns_url(site.get("final_url") or site.get("url") or "")
    has_real_site = bool(site.get("ok")) and not sns_only
    citation_items = [
        {"label": "검색 열림 여부", "state": ("막힘" if blocked or site.get("noindex") else "통과" if has_real_site else "확인 필요"),
         "desc": ("네이버 카페 등 검색 차단 상태라 챗GPT·AI가 글을 못 읽습니다." if (blocked or site.get("noindex")) else
                  "자사 홈페이지가 없어 플레이스·지도 정보만 수집됩니다." if not has_real_site else
                  "검색 수집에 막힌 곳이 없습니다.")},
        {"label": "AI가 읽을 소개글", "state": ("통과" if len(desc) >= 600 and "Q." in desc else "부분" if desc else "미흡"),
         "desc": (f"상세설명 {fmt_int(p.get('description_chars'))}자, 자주 묻는 질문 " + ("있음" if "Q." in desc else "없음") + ".") if desc else "AI가 읽고 추천할 소개 문장이 없습니다."},
        {"label": "업체 정보 자동 표기", "state": ("통과" if (has_real_site and site.get("schema_types")) else "미흡" if has_real_site else "확인 필요"),
         "desc": ("업체 정보 표기 적용됨." if site.get("schema_types") else "홈페이지에 상호·주소·전화 자동 표기가 없습니다.") if has_real_site else "자사 홈페이지가 없어 확인할 수 없습니다."},
        {"label": "최근 소식", "state": ("통과" if p.get("news") and (p["news"][0].get("date") or "") >= "20260101" else "부분"),
         "desc": (f"최근 소식 {p['news'][0].get('date', '')}." if p.get("news") else "최근 올라온 소식이 없습니다.")},
    ]
    map_items = [
        {"label": "구글 지도", "state": ("통과" if g.get("found") and g.get("phone") else "부분" if g.get("found") else "확인 필요"),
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
        "citation": {"title": "AI 답변에서 빠지는 이유", "desc": "챗GPT·제미나이가 업체 설명을 못 읽거나 부족한 경우", "items": citation_items},
        "map": {"title": "지도에서 빠지는 이유", "desc": "네이버·카카오·구글 지도에 업체 정보가 빠진 경우", "items": map_items},
        "order": [
            "먼저 구글 지도에 업체를 등록하고, 네이버·카카오 지도의 이름·전화번호를 똑같이 맞춥니다.",
            "플레이스 상세설명 첫 줄에 지역·특징·이용 안내를 쉽게 적고, 자주 묻는 질문(Q&A)을 넣습니다.",
            "네이버 카페·SNS 대신 검색이 열리는 홈페이지나 소개 페이지로 연결을 바꾸고 최근 소식을 올립니다.",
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
