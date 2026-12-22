"""v2 리포트(9쪽) 템플릿.

report_v2.html 의 디자인을 그대로 옮기고, 수집값·AI 진단 JSON 으로 채운다.
AI가 일부 항목을 빠뜨려도 수집값으로 기본값을 채워 9쪽이 항상 만들어진다.
"""
from __future__ import annotations

import html as _html
import re
from pathlib import Path

from . import geo
from .util import clamp, date_ko, date_short, fmt_int, is_lodging, pct, to_int

STAGES = [
    ("① 노출", "검색·지도 등록"),
    ("② 클릭", "사진·키워드"),
    ("③ 첫 3초 이해", "인원·특징"),
    ("④ 신뢰", "리뷰·시설 반영"),
    ("⑤ 문의·결제", "전화·예약 동선"),
]

GRADE_NOTE = {"A": "상위권", "B": "양호", "C": "보통", "D": "미흡", "E": "심각"}


def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""), quote=False)


def rich(s) -> str:
    """**굵게**, __빨강__, 줄바꿈만 허용한다. 나머지 HTML은 글자로 보인다."""
    t = esc(s)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t, flags=re.S)
    t = re.sub(r"__(.+?)__", r'<span class="red">\1</span>', t, flags=re.S)
    t = re.sub(r"~~(.+?)~~", r'<span class="muted">\1</span>', t, flags=re.S)
    t = t.replace("\r\n", "\n").replace("\n", "<br>")
    return t


def _grade(total: int) -> str:
    if total >= 85:
        return "A"
    if total >= 70:
        return "B"
    if total >= 55:
        return "C"
    if total >= 40:
        return "D"
    return "E"


def _first(v, default=""):
    if isinstance(v, (list, tuple)) and v:
        return v[0]
    return v if v not in (None, "") else default


def _list(v, n=0):
    out = [x for x in (v or []) if x not in (None, "")]
    return out[:n] if n else out


def _name_of(x):
    if isinstance(x, dict):
        return x.get("name") or x.get("title") or ""
    return str(x)


# ---------------------------------------------------------------- 사실 → 문장
def _review_text(place: dict) -> str:
    rv = to_int(place.get("review_visitor"))
    sc = place.get("review_score")
    if rv == 0:
        return "방문자 리뷰 없음"
    score = ""
    try:
        f = float(sc)
        score = f" (평균 {f:.1f})" if 0 < f <= 5 else ""
    except Exception:
        pass
    return f"{rv}건{score}"


def _phone_state(place: dict) -> str:
    if place.get("virtual_phone"):
        return f"0507 {place['virtual_phone']}"
    if place.get("phone"):
        return place["phone"]
    if place.get("is_private_phone"):
        return "전화번호 비공개"
    return "전화번호 없음"


def _rank_text(rank, depth: int, keyword: str) -> str:
    if rank:
        return f"'{keyword}' {rank}위"
    return f"'{keyword}' 상위 {depth}곳 밖"


# ---------------------------------------------------------------- 정규화
def normalize(report: dict | None, facts: dict, settings: dict) -> dict:
    r = report or {}
    settings = dict(settings or {})
    if "author_name" not in settings:  # config.load() 원문을 그대로 받은 경우
        settings.update({
            "company": settings.get("COMPANY", "(주)본질을 더하다"),
            "author_name": settings.get("AUTHOR_NAME", ""),
            "author_title": settings.get("AUTHOR_TITLE", ""),
            "author_phone": settings.get("AUTHOR_PHONE", ""),
            "report_subtitle": settings.get("REPORT_SUBTITLE", "네이버 플레이스 · 지도 채널 종합 진단"),
            "report_kicker": settings.get("REPORT_KICKER", "NAVER PLACE · MAP CHANNEL DIAGNOSIS"),
        })
    place = (facts or {}).get("place", {}) or {}
    comp = (facts or {}).get("competitors", {}) or {}
    market = (facts or {}).get("market", {}) or {}
    kakao = (facts or {}).get("kakao", {}) or {}
    google = (facts or {}).get("google", {}) or {}
    inp = (facts or {}).get("input", {}) or {}
    shots = (facts or {}).get("screenshots", {}) or {}

    name = r.get("business_name") or (r.get("business") or {}).get("name") or place.get("name") or inp.get("business_name") or "진단 대상"
    keyword = inp.get("keyword") or comp.get("keyword") or r.get("keyword") or "지역 대표키워드"
    depth = to_int(market.get("searched")) or to_int(settings.get("market_depth")) or 100

    # 점수·퍼널
    rows_in = r.get("funnel") or r.get("score_rows") or []
    rows = []
    total = 0
    for i, (stage, sub) in enumerate(STAGES):
        src = rows_in[i] if i < len(rows_in) and isinstance(rows_in[i], dict) else {}
        got = to_int(src.get("got", src.get("score", 0)))
        got = max(0, min(20, got))
        total += got
        rows.append({
            "stage": src.get("stage") or stage,
            "sub": src.get("sub") or sub,
            "max": 20,
            "got": got,
            "evidence": clamp(src.get("evidence") or src.get("why") or "수집값으로 판정하지 못했습니다. 확인이 필요합니다.", 330),
            "pct": got * 5,
            "low": got < 10,
        })
    score_obj = r.get("score") or {}
    total_ai = to_int(score_obj.get("total"), -1)
    if total_ai < 0:
        total_ai = to_int(r.get("total_score"), -1)
    if 0 <= total_ai <= 100 and rows_in:
        total = total_ai
    grade = str(score_obj.get("grade") or "").strip().upper()[:1] or _grade(total)
    if grade not in "ABCDE":
        grade = _grade(total)

    # 표지 강조 3개
    highlights = []
    for h in _list(r.get("highlights") or score_obj.get("highlights"), 3):
        if isinstance(h, dict):
            highlights.append({"t": h.get("title") or h.get("t") or "", "d": h.get("desc") or h.get("d") or ""})
    if len(highlights) < 3:
        weaknesses = _list((r.get("weaknesses") or score_obj.get("weaknesses")), 3)
        for w in weaknesses:
            if len(highlights) >= 3:
                break
            if isinstance(w, dict):
                highlights.append({"t": w.get("title") or "", "d": w.get("desc") or ""})
            else:
                t, _, d = str(w).partition(" — ")
                highlights.append({"t": t, "d": d or str(w)})
    while len(highlights) < 3:
        highlights.append({"t": "", "d": ""})

    # 채널 3곳
    channels = []
    for c in _list(r.get("channels"), 3):
        if isinstance(c, dict):
            channels.append({"name": c.get("name") or "", "status": c.get("status") or c.get("desc") or ""})
    if len(channels) < 3:
        auto = [
            {"name": "네이버 플레이스", "status": f"등록 · {_review_text(place)} · {_phone_state(place)}"},
            {"name": "카카오맵",
             "status": ("등록 · " + (f"리뷰 {kakao.get('reviews')}건" if kakao.get("found") else "검색 결과 없음")
                        + (" · 전화번호 없음" if kakao.get("found") and not kakao.get("phone") else ""))},
            {"name": "구글 지도",
             "status": (f"등록 · {google.get('name')} / {google.get('category')}" if google.get("found")
                        else "확인하지 못함")},
        ]
        while len(channels) < 3:
            channels.append(auto[len(channels)])
        for i, c in enumerate(channels):
            if not c["status"]:
                c["status"] = auto[i]["status"]

    # 경쟁사 표 (수집값으로 자동 구성)
    comps = comp.get("top") or []
    headers = [name] + [_name_of(c) for c in comps[:3]]
    while len(headers) < 4:
        headers.append("")
    crows = []

    def row(label, vals):
        crows.append({"label": label, "values": vals})

    lodging = is_lodging(place)
    cat_t = place.get("category") or ("펜션" if lodging else "업체")
    cat_t_disp = f"__{cat_t} (펜션 변경 권장)__" if (lodging and "민박" in cat_t) else cat_t
    row("대표 업종", [cat_t_disp] + [c.get("category") or "-" for c in comps[:3]])

    loc_t = place.get("road_address") or place.get("address") or ""
    loc_c = []
    for c in comps[:3]:
        d = c.get("distance") or ""
        addr = c.get("address") or ""
        loc_c.append(f"{addr}" + (f"\n~~{d}~~" if d else ""))
    row("위치", [loc_t] + loc_c)

    target_rank = comp.get("rank_of_target")
    rank_t = _rank_text(target_rank, depth, keyword)
    rank_c = []
    for c in comps[:3]:
        rk = c.get("rank")
        rank_c.append(f"{rk}위" if rk else f"~~상위 {depth}곳 밖~~")
    row("검색 순위", [rank_t] + rank_c)

    area_exp = comp.get("area_exposure") or []
    if len(area_exp) > 1:
        def _fmt_exp(e):
            r_txt = f"{e.get('rank')}위" if e.get("rank") else "밖"
            b_txt = f"(예약 {e.get('booking_rank')}위)" if e.get("booking_rank") else ""
            return f"{e.get('keyword')}: {r_txt}{b_txt}"
        exp_lines = " · ".join(_fmt_exp(e) for e in area_exp)
        row("주변 키워드 노출", [exp_lines, "-", "-", "-"])

    def val_c(c, key, suffix=""):
        v = c.get(key)
        if v in (None, "", 0):
            return "__없음__"
        return f"{fmt_int(v)}{suffix}" if isinstance(v, int) else str(v)

    row("방문자 리뷰", [_review_text(place)] + [val_c(c, "visitor_reviews", "건") for c in comps[:3]])
    row("블로그·카페 리뷰", [f"{fmt_int(place.get('review_blog_cafe'))}건"] + [val_c(c, "blog_reviews", "건") for c in comps[:3]])
    row("사진 수", [f"{fmt_int(place.get('photo_total'))}장"] + [val_c(c, "photos", "장") for c in comps[:3]])
    row("0507 안심번호", [place.get("virtual_phone") or "__없음__"] + [c.get("virtual_phone") or "__없음__" for c in comps[:3]])
    row("톡톡 상담", ["있음" if place.get("talktalk") else "__없음__"] + ["있음" if c.get("has_talktalk") else "__없음__" for c in comps[:3]])
    row("네이버 예약", ["있음" if (place.get("booking") or {}).get("exists") else "__없음__"] + ["있음" if c.get("has_booking") else "__없음__" for c in comps[:3]])
    row("쿠폰", [f"{place.get('coupon_count')}개" if place.get("coupon_count") else "__0개__"] + [("있음" if c.get("coupon") else "__없음__") for c in comps[:3]])

    comp_block = r.get("competitors") or {}
    note = comp_block.get("note") or r.get("competitor_note") or (
        f"같은 검색어로 상위 {depth}곳을 세어 보면, 0507 안심번호를 쓰는 곳 {market.get('with_0507', 0)}곳, "
        f"톡톡을 연결한 곳 {market.get('with_talktalk', 0)}곳, 쿠폰을 발행한 곳 {market.get('with_coupon', 0)}곳, "
        f"네이버 예약을 받는 곳 {market.get('with_booking', 0)}곳입니다. 방문자 리뷰 중간값은 {market.get('median_reviews', 0)}건입니다."
    )

    # 지도 채널 표
    map_rows = []
    for m in _list(r.get("map_channels"), 3):
        if isinstance(m, dict) and (m.get("channel") or m.get("name")):
            map_rows.append({"channel": m.get("channel") or m.get("name"), "status": m.get("status") or "", "missing": m.get("missing") or ""})
    if not map_rows:
        k_status = "등록됨 · 업체명·주소 일치" if kakao.get("found") else "검색 결과 없음"
        k_missing = ""
        if kakao.get("found"):
            parts = []
            if not kakao.get("phone"):
                parts.append("전화번호 없음")
            parts.append(f"리뷰 {kakao.get('reviews', 0)}건")
            if kakao.get("homepage"):
                parts.append("홈페이지 연결됨")
            k_missing = " · ".join(parts)
        else:
            k_missing = kakao.get("error") or kakao.get("note") or "카카오맵에서 같은 이름의 장소를 찾지 못했습니다."
        map_rows.append({"channel": "카카오맵", "status": k_status, "missing": k_missing})

        if google.get("found"):
            g_status = f"등록됨 · 이름이 **\"{google.get('name')}\"**, 분류가 **\"{google.get('category') or '분류 없음'}\"**"
            g_missing = google.get("snippet") or ""
            if google.get("reviews") in ("0", 0, "0.0"):
                g_missing = "리뷰가 없습니다. " + g_missing
        else:
            g_status = "확인하지 못함"
            g_missing = "구글 지도는 브라우저로만 확인할 수 있습니다. 브라우저가 없으면 직접 확인해 주세요."
        map_rows.append({"channel": "구글 지도", "status": g_status, "missing": g_missing})

    # 캡처 이미지
    figures = {}
    fig_meta = (facts or {}).get("figure_files", {}) or {}
    caps = {
        "home": "네이버 플레이스 첫 화면 — 손님이 처음 보는 화면입니다.",
        "info": "네이버 플레이스 정보 탭 — 상세설명과 편의시설이 접혀 있습니다.",
        "review": "네이버 플레이스 리뷰 탭 — 방문자 리뷰와 키워드 통계입니다.",
        "kakao": "카카오맵 — 검색 결과와 전화번호 표시 상태입니다.",
        "google": "구글 지도 — 이름·분류·전화·사진 칸의 상태입니다.",
        "booking": "네이버 예약 — 객실과 요금 안내 화면입니다." if lodging else "네이버 예약 — 예약 가능 항목과 안내 화면입니다.",
    }
    for key, path in fig_meta.items():
        if path:
            figures[key] = {"file": path, "caption": caps.get(key, "")}
    for f in _list(r.get("figures"), 8):
        if isinstance(f, dict) and f.get("key") and figures.get(f["key"]):
            figures[f["key"]]["caption"] = f.get("caption") or figures[f["key"]]["caption"]

    # 화면으로 보는 문제점
    issues = []
    for it in _list(r.get("issues"), 2):
        if not isinstance(it, dict):
            continue
        table = it.get("table") or {}
        img_key = it.get("image") if it.get("image") in figures else ""
        issues.append({
            "title": it.get("title") or "",
            "body": clamp(it.get("body") or it.get("desc") or "", 360),
            "bullets": [clamp(b, 130) for b in _list(it.get("bullets"), 3)],
            "image": figures[img_key]["file"] if img_key else "",
            "key": img_key,
            "caption": it.get("caption") or (figures[img_key]["caption"] if img_key else ""),
            "table": {
                "headers": [str(h) for h in _list(table.get("headers"), 4)],
                "rows": [[str(v) for v in row[:4]] for row in _list(table.get("rows"), 4) if isinstance(row, (list, tuple))],
            } if table else None,
            "note": clamp(it.get("note") or "", 220),
        })
    while len(issues) < 2:
        issues.append({"title": "", "body": "", "bullets": [], "image": "", "key": "", "caption": "", "table": None, "note": ""})
    if not issues[0]["image"] and figures:
        # 손님이 실제로 보는 화면(플레이스 탭)을 먼저 쓰고, 없으면 다른 캡처를 쓴다.
        k = next((x for x in ("home", "info", "review", "booking", "google", "kakao") if x in figures),
                 next(iter(figures)))
        issues[0]["image"] = figures[k]["file"]
        issues[0]["key"] = k
        issues[0]["caption"] = issues[0]["caption"] or figures[k]["caption"]
    if not issues[1]["image"]:
        # 1번 문제와 같은 화면을 쓰지 않는다(같은 캐처가 두 번 실리면 문제가 하나로 보인다).
        for k in ("home", "info", "review", "booking", "google", "kakao"):
            if k in figures and k != issues[0].get("key"):
                issues[1]["image"] = figures[k]["file"]
                issues[1]["key"] = k
                issues[1]["caption"] = issues[1]["caption"] or figures[k]["caption"]
                break
    if issues[0]["key"] and issues[0]["key"] == issues[1]["key"]:
        # 둘 다 같은 캐처(예: info)를 가리키면, 남은 캐처 중 하나로 바꾼다.
        old_cap = figures[issues[0]["key"]]["caption"]
        swap = next((k for k in ("home", "info", "review", "booking", "google", "kakao")
                     if k in figures and k != issues[0]["key"]), "")
        if not swap:
            swap = next((k for k in figures if k != issues[0]["key"]), "")
        if swap:
            if not issues[1]["caption"] or issues[1]["caption"] == old_cap:
                issues[1]["caption"] = figures[swap]["caption"]
            issues[1]["image"] = figures[swap]["file"]
            issues[1]["key"] = swap
        else:
            issues[1]["image"] = ""
            issues[1]["key"] = ""
            issues[1]["caption"] = ""

    # 복붙 문안
    copy_sets = []
    for i, c in enumerate(_list(r.get("copy_sets"), 4)):
        if isinstance(c, dict):
            copy_sets.append({
                "label": c.get("label") or f"세트 {i + 1}",
                "title": c.get("title") or "",
                "body": c.get("body") or c.get("copy") or "",
                "where": c.get("where") or "",
            })
    while len(copy_sets) < 4:
        copy_sets.append({"label": f"세트 {len(copy_sets) + 1}", "title": "문안 준비 필요", "body": "AI 진단을 마치면 이 자리에 복붙용 문안이 들어갑니다.", "where": ""})

    # 체크리스트 (담당 구분: self=직접 수정, dev=개발자·관리업체)
    DEV_HINTS = ("스키마", "구조화", "robots", "sitemap", "속도", "코드", "서버", "설치", "태그", "GA4", "GTM", "canonical", "리다이렉트")
    checklist = []
    for c in _list(r.get("checklist"), 7):
        if isinstance(c, dict):
            title = c.get("title") or c.get("t") or ""
            owner = c.get("owner") or ("dev" if any(h in title for h in DEV_HINTS) else "self")
            checklist.append({"title": title, "desc": clamp(c.get("desc") or c.get("d") or "", 130), "time": c.get("time") or "", "owner": owner})
    while len(checklist) < 7:
        checklist.append({"title": "확인 필요", "desc": "AI 진단 결과로 채워집니다.", "time": "", "owner": "self"})

    # 30일 재점검표
    recheck = []
    for row in _list((r.get("recheck") or {}).get("rows") or r.get("recheck_rows"), 7):
        if isinstance(row, dict):
            recheck.append({"item": row.get("item") or row.get("label") or "", "today": row.get("today") or "", "goal": row.get("goal") or "", "how": row.get("how") or ""})
    if not recheck:
        recheck = [
            {"item": "검색 순위", "today": rank_t, "goal": f"'{keyword}' 30위 안", "how": "네이버 플레이스 검색"},
            {"item": "방문자 리뷰", "today": f"{to_int(place.get('review_visitor'))}건", "goal": "10건 이상", "how": "리뷰 탭"},
            {"item": "0507 안심번호", "today": place.get("virtual_phone") or "없음", "goal": "등록, 통화 기록 쌓임", "how": "스마트플레이스 통화분석"},
            {"item": "톡톡 상담", "today": "있음" if place.get("talktalk") else "없음", "goal": "연결", "how": "첫 화면"},
            {"item": "한 줄 소개", "today": "확인 필요", "goal": "입력 완료", "how": "첫 화면"},
            {"item": "지도 채널", "today": ("카카오 " + ("등록" if kakao.get("found") else "미확인") + " / 구글 " + ("등록" if google.get("found") else "미확인")),
             "goal": "두 곳 모두 정보 채움", "how": "카카오맵·구글 지도"},
            {"item": "사진·시설 반영", "today": f"{fmt_int(place.get('photo_total'))}장", "goal": "최근 시설 사진 반영", "how": "정보 탭"},
        ]

    # 홈페이지 SEO·GEO·전환율
    home_rows = geo.homepage_rows(facts)
    place_rows = geo.place_geo_rows(facts)
    drop = geo.dropout(facts)
    gsrc = r.get("geo") or {}
    drop_ai = gsrc.get("dropout") or {}
    if drop_ai.get("citation_note"):
        drop["citation"]["desc"] = drop_ai["citation_note"]
    if drop_ai.get("map_note"):
        drop["map"]["desc"] = drop_ai["map_note"]
    order = [re.sub(r"^\s*\d+[.)]\s*", "", str(x)) for x in _list(drop_ai.get("order"), 3)] or drop["order"]
    engine_rows = geo.engine_rows(facts)
    verdict = gsrc.get("verdict") or geo.default_verdict(facts)
    if not gsrc.get("verdict") and all(r["local"] == "미측정" and r["brand"] == "미측정" for r in engine_rows):
        verdict += " 챗GPT·제미나이·퍼플렉시티에 위 두 질문을 그대로 넣어 보시면 5분 안에 확인할 수 있습니다."
    site_url = (facts.get("homepage_audit") or {}).get("final_url", "")
    is_sns = geo.is_sns_url(site_url)
    has_measured = any(e["local"] != "미측정" or e["brand"] != "미측정" for e in engine_rows)
    geo_block = {
        "exists_homepage": bool((facts.get("homepage_audit") or {}).get("ok")) and not is_sns,
        "is_sns_only": is_sns,
        "homepage_url": site_url,
        "home_title": "홈페이지 · AI 검색(챗GPT) · 문의 연결 진단" if home_rows else "AI 검색 · 지도 노출 진단",
        "home_rows": home_rows or place_rows,
        "home_verdict": r.get("homepage_verdict") or (geo.default_verdict(facts) if not home_rows else
            "홈페이지에서 확인한 값입니다. 검색 노출·AI 검색 허용·예약 버튼을 같은 기준으로 봤습니다."),
        "queries": geo.queries_for(facts),
        "engine_rows": engine_rows,
        "has_measured": has_measured,
        "verdict": verdict,
        "lead": gsrc.get("lead") or "챗GPT·제미나이·퍼플렉시티에 같은 질문을 넣었을 때 이 업체가 나오는지 확인한 표입니다. 직접 확인한 값은 그대로 반영됩니다.",
        "drop": drop,
        "order": order,
    }

    # 8쪽 키워드 표 — 주변 키워드 노출(area_exposure)을 그대로 옮긴다.
    kw_rows = []
    for e in (comp.get("area_exposure") or []):
        if not isinstance(e, dict) or not str(e.get("keyword") or "").strip():
            continue
        kw_rows.append({
            "keyword": str(e.get("keyword")).strip(),
            "monthly_volume": e.get("monthly_volume") or 0,
            "rank": e.get("rank"),
            "booking_rank": e.get("booking_rank"),
        })

    # 9쪽 블로그탭 노출 — 예전 진단 JSON에는 blog_exposure가 없을 수 있으므로 0건으로 처리한다.
    blog_raw = [b for b in (facts.get("blog_exposure") or []) if isinstance(b, dict)]
    blog_rows = []
    for b in blog_raw:
        key = b.get("shot_key") or ""
        blog_rows.append({
            "keyword": str(b.get("keyword") or "").strip(),
            "rank": b.get("rank") or 0,
            "title": clamp(b.get("title") or "", 80),
            "author": str(b.get("author") or "").strip(),
            "match_type": str(b.get("match_type") or "").strip(),
            "image": ((figures.get(key) or {}).get("file") or (shots or {}).get(key, "")) if key else "",
        })
    blog_hits = sorted([r for r in blog_rows if r["rank"]], key=lambda r: r["rank"])
    blog_miss = [r for r in blog_rows if not r["rank"]]
    blog_figs = [r for r in blog_hits if r["image"]]
    blog_kw_list = [r["keyword"] for r in blog_rows if r["keyword"]][:8]
    if not blog_kw_list:  # 블로그탭을 확인하지 못한 수집 — 확인 대상 키워드만 보여 준다.
        for e in (comp.get("area_exposure") or []):
            k = str((e or {}).get("keyword") or "").strip() if isinstance(e, dict) else ""
            if k and k not in blog_kw_list:
                blog_kw_list.append(k)
        if not blog_kw_list:
            for k in _list(place.get("keywords"), 8):
                k = str(k).strip()
                if k and k not in blog_kw_list:
                    blog_kw_list.append(k)
        blog_kw_list = blog_kw_list[:8]
    blog_block = {
        "has_data": bool(blog_raw),
        "checked": any((b.get("checked") or 0) for b in blog_raw),
        "checked_keywords": len([r for r in blog_rows if r["keyword"]]),
        "hit_count": len(blog_hits),
        "hits": blog_hits[:8],
        "misses": [r["keyword"] for r in blog_miss if r["keyword"]][:8],
        "figures": [{"file": r["image"], "keyword": r["keyword"], "rank": r["rank"]} for r in blog_figs[:4]],
        "fig_more": max(0, len(blog_figs) - 4),
        "keywords": blog_kw_list,
        "comment": clamp(str(r.get("blog_comment") or ""), 260),
    }

    author = f"{settings.get('company', '(주)본질을 더하다')} {settings.get('author_name', '')} {settings.get('author_title', '')}".strip()
    report_date = inp.get("collected_at_text") or date_ko()

    return {
        "meta": {
            "name": name,
            "subtitle": settings.get("report_subtitle", "네이버 플레이스 · 지도 채널 종합 진단"),
            "kicker": settings.get("report_kicker", "NAVER PLACE · MAP CHANNEL DIAGNOSIS"),
            "address": place.get("road_address") or place.get("address") or "",
            "representative": (r.get("business") or {}).get("representative") or "",
            "author": author,
            "company": settings.get("company", ""),
            "author_phone": settings.get("author_phone", ""),
            "date_ko": report_date,
            "date_short": date_short(),
            "checked_screens": ("네이버 플레이스, 네이버 예약, 카카오맵, 구글 지도"
                                 + (", 홈페이지" if (facts.get("homepage_audit") or {}).get("ok") else "")
                                 + ", AI 검색 3곳"),
            "compare_names": " · ".join([c for c in headers[1:] if c]) or "경쟁사 확인 필요",
            "keyword": keyword,
            "is_lodging": lodging,
        },
        "cover": {
            "lead1": r.get("cover_lead1") or "손님이 찾아 예약하기까지를 다섯 단계로 나눠 점수로 매겼습니다.",
            "lead2": r.get("cover_lead2") or "같은 권역에서 위에 뜨는 곳과 나란히 놓고, 오늘 고칠 수 있는 것만 담았습니다.",
            "total": total,
            "grade": grade,
            "grade_note": score_obj.get("grade_note") or r.get("grade_note") or (highlights[0]["d"] if highlights and highlights[0]["d"] else ""),
            "grade_desc": score_obj.get("grade_desc") or r.get("grade_desc") or (highlights[1]["d"] if len(highlights) > 1 else ""),
            "highlights": highlights,
            "channels": channels,
        },
        "score": {
            "total": total,
            "grade": grade,
            "summary": score_obj.get("summary") or r.get("summary") or (
                f"{name}의 5단계 점수는 {total}점입니다. "
                + ("점수를 잃은 단계는 " + ", ".join(x["stage"] for x in rows if x["low"]) + "입니다." if any(x["low"] for x in rows) else "모든 단계가 고르게 받쳐 주고 있습니다.")),
            "rows": rows,
            "strengths": [str(x) for x in _list(r.get("strengths") or score_obj.get("strengths"), 3)],
            "weaknesses": [str(x) for x in _list(r.get("weaknesses") or score_obj.get("weaknesses"), 3)],
            "next_line": r.get("next_line") or "다음 장에서 같은 권역의 경쟁 업체와 지도 채널 상태를 같은 기준으로 확인합니다.",
        },
        "compare": {
            "lead": r.get("compare_lead") or f"같은 권역에서 '{keyword}' 검색 상위에 오른 곳과 같은 날 같은 기준으로 확인했습니다.",
            "headers": headers,
            "rows": crows,
            "note": note,
            "map_rows": map_rows,
            "maps": [{"file": figures[k]["file"], "caption": figures[k]["caption"]} for k in ("kakao", "google") if k in figures],
        },
        "issues": {
            "lead": r.get("issues_lead") or "실제 화면을 열어 확인했습니다. 붉은 박스가 손님이 멈추거나 헷갈리는 자리입니다.",
            "items": issues,
        },
        "copy": {
            "lead": r.get("copy_lead") or "아래 문안은 그대로 붙여넣을 수 있게 썼습니다. 숫자만 예약 화면과 맞춰 주세요.",
            "sets": copy_sets,
            "call_guide": r.get("call_guide") or "",
            "precheck": [clamp(x, 120) for x in _list(r.get("precheck"), 4)],
            "footnote": r.get("copy_footnote") or "문안은 대표님 말투에 맞춰 다듬어 쓰셔도 됩니다.",
        },
        "geo": geo_block,
        "keywords": {"rows": kw_rows[:14]},
        "blog": blog_block,
        "check": {
            "lead": r.get("check_lead") or "아래 항목은 대표님이 직접 하실 수 있는 것과 개발자·관리업체에 넘길 것을 나눴습니다.",
            "items": checklist,
            "recheck_title": r.get("recheck_title") or "30일 뒤에 다시 확인할 것",
            "today_label": (r.get("recheck") or {}).get("today_label") or date_ko(),
            "recheck": recheck,
            "closing_title": (r.get("closing") or {}).get("title") or "혼자 하시다가 막히면, 화면을 찍어 보내주세요.",
            "closing_desc": (r.get("closing") or {}).get("desc") or "어디를 눌러야 하는지 표시해서 다시 보내드리겠습니다. 30일 뒤 재점검도 함께 하겠습니다.",
        },
    }


# ---------------------------------------------------------------- CSS
CSS = """
  @font-face { font-family: "Pretendard"; src: url("fonts/Pretendard-Regular.woff2") format("woff2"); font-weight: 400; }
  @font-face { font-family: "Pretendard"; src: url("fonts/Pretendard-Medium.woff2") format("woff2"); font-weight: 500; }
  @font-face { font-family: "Pretendard"; src: url("fonts/Pretendard-SemiBold.woff2") format("woff2"); font-weight: 600; }
  @font-face { font-family: "Pretendard"; src: url("fonts/Pretendard-Bold.woff2") format("woff2"); font-weight: 700; }

  @page { size: A4; margin: 0; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { margin: 0; padding: 0; background:#fff; }
  body {
    font-family: "Pretendard", "Malgun Gothic", "Noto Sans KR", sans-serif;
    color: #1E2430; font-size: 9.9pt; line-height: 1.66; word-break: keep-all; overflow-wrap: break-word;
    -webkit-font-smoothing: antialiased;
  }
  .page {
    width: 210mm; height: 297mm; padding: 16mm 16mm 13mm 16mm;
    page-break-after: always; position: relative; overflow: hidden; background: #fff;
  }
  .page:last-child { page-break-after: auto; }

  .runhead { position: absolute; left: 16mm; right: 16mm; top: 8mm; display: flex; justify-content: space-between;
    font-size: 7.4pt; color: #8A94A3; border-bottom: 0.4pt solid #E6EAF0; padding-bottom: 2mm; }
  .footer { position: absolute; left: 16mm; right: 16mm; bottom: 7mm; display: flex; justify-content: space-between;
    font-size: 7.4pt; color: #98A1AE; border-top: 0.4pt solid #E6EAF0; padding-top: 1.8mm; }

  .cover { padding: 0; }
  .cover-band { height: 8mm; background: #19395E; }
  .cover-inner { padding: 26mm 19mm 0 19mm; }
  .kicker { font-size: 8pt; letter-spacing: 0.22em; color: #19395E; font-weight: 600; }
  .cover h1 { font-size: 34pt; line-height: 1.16; margin-top: 7mm; font-weight: 700; letter-spacing: -0.03em; }
  .cover h1 .sub { display: block; font-size: 14pt; font-weight: 600; color: #3D4756; margin-top: 3.4mm; letter-spacing: -0.01em; }
  .cover-lead { margin-top: 11mm; font-size: 10.6pt; line-height: 1.8; color: #3D4756; border-left: 2.4pt solid #19395E; padding-left: 5.4mm; }
  .score-preview { margin-top: 9mm; display: flex; align-items: center; gap: 7mm; border: 0.6pt solid #DCE3EC; border-radius: 3mm; padding: 6mm 7mm; background: #FBFCFD; }
  .score-preview .num { font-size: 40pt; font-weight: 700; color: #C0392B; line-height: 1; letter-spacing: -0.04em; }
  .score-preview .num small { font-size: 13pt; color: #9AA6B6; font-weight: 600; }
  .score-preview .grade { background: #C0392B; color: #fff; border-radius: 2mm; font-size: 15pt; font-weight: 700; padding: 2.4mm 4.4mm; letter-spacing: 0.04em; white-space: nowrap; }
  .score-preview .txt { font-size: 8.8pt; color: #4A5462; line-height: 1.62; }
  .score-preview .txt b { color: #232B38; }
  .cover-list { display: flex; gap: 6mm; margin-top: 9mm; }
  .cover-list > div { flex: 1; border-top: 0.8pt solid #C9D2DE; padding-top: 3.4mm; }
  .cover-list .n { font-size: 8pt; font-weight: 700; color: #C0392B; }
  .cover-list .t { font-size: 10.4pt; font-weight: 700; margin-top: 1.2mm; }
  .cover-list .d { font-size: 8.4pt; color: #6B7686; margin-top: 1.1mm; line-height: 1.56; }
  .cover-meta { position: absolute; left: 19mm; right: 19mm; bottom: 24mm; }
  .cover-meta table { border-collapse: collapse; width: 100%; font-size: 9pt; }
  .cover-meta th { text-align: left; width: 24mm; color: #8A94A3; font-weight: 500; padding: 2.2mm 0; vertical-align: top; }
  .cover-meta td { padding: 2.2mm 0; color: #232B38; border-bottom: 0.4pt solid #E6EAF0; }
  .cover-meta tr:last-child td { border-bottom: none; }
  .cover-foot { position: absolute; left: 19mm; right: 19mm; bottom: 11mm; display: flex; justify-content: space-between; font-size: 7.8pt; color: #98A1AE; }
  .channel-box { margin-top: 9mm; border: 0.5pt solid #E1E6ED; border-radius: 2.4mm; padding: 4mm 5mm; background: #F7F9FC; }
  .channel-box .cap { font-size: 7.8pt; letter-spacing: 0.1em; color: #8A94A3; font-weight: 600; margin-bottom: 2.4mm; }

  .sechead { display: flex; align-items: center; gap: 3.4mm; margin-bottom: 4mm; }
  .secnum { font-size: 8.8pt; font-weight: 700; color: #fff; background: #19395E; width: 7.6mm; height: 7.6mm; border-radius: 2mm; display: inline-flex; align-items: center; justify-content: center; flex: 0 0 7.6mm; }
  .sechead h2 { font-size: 16pt; font-weight: 700; letter-spacing: -0.02em; }

  p { margin-bottom: 2.6mm; }
  .lead { font-size: 9.9pt; color: #2B3442; line-height: 1.72; }
  .muted { color: #6B7686; }
  .red { color: #C0392B; }
  .navy { color: #19395E; }

  .card { border: 0.5pt solid #E1E6ED; border-radius: 2.6mm; padding: 4.4mm 5.2mm; }
  .gcard { background: #F2F7F4; border: 0.5pt solid #D3E5DA; border-radius: 2.6mm; padding: 4mm 5.2mm; }
  .gcard h3 { font-size: 10pt; color: #1F6B4A; font-weight: 700; margin-bottom: 2.2mm; }

  ul.plain { list-style: none; }
  ul.plain li { position: relative; padding-left: 4.6mm; margin-bottom: 1.3mm; }
  ul.plain li:before { content: ""; position: absolute; left: 0; top: 2.2mm; width: 1.4mm; height: 1.4mm; border-radius: 50%; background: #19395E; }
  ul.green li:before { background: #2E8A63; }

  table.grid { width: 100%; border-collapse: collapse; font-size: 8.6pt; line-height: 1.55; }
  table.grid th { background: #F4F6F9; color: #3D4756; font-weight: 600; text-align: left; padding: 2.1mm 2.4mm; border-bottom: 0.6pt solid #D8DFE8; border-top: 0.6pt solid #D8DFE8; }
  table.grid td { padding: 2.4mm 2.4mm; border-bottom: 0.4pt solid #E6EAF0; vertical-align: top; }
  table.grid tr.total td { background: #F7F9FC; font-weight: 700; border-top: 0.6pt solid #C9D2DE; }
  table.grid td.c { text-align: center; }
  table.grid td.b { font-weight: 700; }

  .bar { height: 2.6mm; background: #EDF0F5; border-radius: 1.3mm; overflow: hidden; margin-top: 1.4mm; }
  .bar > span { display: block; height: 100%; background: #19395E; }
  .bar > span.low { background: #C0392B; }

  figure { margin: 0; }
  figure img { display: block; border: 0.5pt solid #E1E6ED; border-radius: 1.8mm; margin: 0 auto; object-fit: contain; }
  figcaption { font-size: 7.6pt; color: #8A94A3; margin-top: 1.3mm; line-height: 1.45; text-align: center; }

  .issue { margin-bottom: 2.6mm; }
  .issue-head { display: flex; align-items: center; gap: 2.2mm; margin-bottom: 1.8mm; }
  .issue-head .badge { width: 5.4mm; height: 5.4mm; border-radius: 50%; background: #C0392B; color: #fff; font-size: 8pt; font-weight: 700; display: inline-flex; align-items: center; justify-content: center; flex: 0 0 5.4mm; }
  .issue-head h3 { font-size: 11pt; font-weight: 700; letter-spacing: -0.01em; }
  .issue figure img.shot-phone { width: 56mm; height: 34mm; object-fit: cover; object-position: center 52%; }
  .issue figure img.shot-wide { max-width: 150mm; max-height: 42mm; }

  .notebox { background: #FBFBF9; border: 0.5pt solid #E7E4DC; border-left: 2.2pt solid #B08948; border-radius: 1.4mm; padding: 2.3mm 3.6mm; font-size: 8.3pt; color: #4A4335; line-height: 1.55; }
  .notebox.blue { background: #F7F9FC; border-color: #DCE3EC; border-left-color: #19395E; color: #3D4756; }

  .copyset { margin-bottom: 3.4mm; }
  .copyset .cs-head { display: flex; align-items: center; gap: 2.2mm; margin-bottom: 1.4mm; }
  .copyset .cs-head .lbl { font-size: 7.8pt; font-weight: 700; color: #19395E; background: #E9EFF7; border-radius: 1.2mm; padding: 0.7mm 2.2mm; white-space: nowrap; }
  .copyset .cs-head h4 { font-size: 10pt; font-weight: 700; color: #111827; }
  .copy { border: 0.8pt solid #D3DCE6; border-left: 2.6pt solid #19395E; border-radius: 1.8mm; background: #FFFFFF; padding: 3mm 4mm; font-size: 9.2pt; line-height: 1.62; color: #111827; }
  .where { font-size: 8pt; color: #5A6577; margin-top: 1.1mm; }
  .compact-copy .copyset { margin-bottom: 2.6mm; }
  .compact-copy .copy { padding: 2.5mm 3.6mm; font-size: 8.8pt; line-height: 1.56; }
  .compact-copy .notebox, .compact-copy .card { padding: 2.4mm 3.6mm !important; margin-bottom: 2.4mm !important; font-size: 8.4pt !important; }

  .check { display: flex; gap: 2.8mm; padding: 2.6mm 0; border-bottom: 0.4pt solid #E6EAF0; }
  .check .box { flex: 0 0 4.6mm; width: 4.6mm; height: 4.6mm; border: 0.8pt solid #9AA6B6; border-radius: 1mm; margin-top: 0.5mm; }
  .check .body { flex: 1; }
  .check .t { font-weight: 600; font-size: 9.8pt; }
  .check .d { font-size: 8.5pt; color: #6B7686; margin-top: 0.4mm; }
  .check .time { flex: 0 0 15mm; text-align: right; font-size: 8.6pt; color: #2E8A63; font-weight: 600; padding-top: 0.7mm; }

  .closing { margin-top: 4mm; background: #19395E; color: #fff; border-radius: 2.6mm; padding: 4.2mm 5.4mm; }
  .closing .t { font-size: 10.2pt; font-weight: 700; margin-bottom: 1.2mm; }
  .closing .d { font-size: 8.6pt; color: #D5DEEA; line-height: 1.65; }

  .maps { display: flex; gap: 12mm; align-items: flex-start; justify-content: center; margin-top: 2.4mm; }
  .maps figure { flex: 0 0 auto; max-width: 62mm; text-align: center; }
  .maps img { height: 40mm; width: auto; max-width: 100%; margin: 0 auto; }
  .maps figcaption { margin-top: 1.2mm; }
  table.cmp th, table.cmp td { padding: 1.7mm 2mm; }
  table.tight th, table.tight td { padding: 1.7mm 2.2mm; }

  table.geo { font-size: 7.7pt; }
  table.geo th, table.geo td { padding: 1.5mm 2mm; }
  .judge { display: inline-block; border-radius: 1.2mm; padding: 0.3mm 1.6mm; font-size: 7pt; font-weight: 700; white-space: nowrap; }
  .judge.ok { background: #EAF4EE; color: #1F6B4A; }
  .judge.part { background: #FBF4E6; color: #8A5A12; }
  .judge.bad { background: #FBEdea; color: #A5352A; }
  .judge.na { background: #F1F3F6; color: #6B7686; }
  .dropgrid { display: flex; gap: 4mm; margin-top: 2.2mm; }
  .dropcol { flex: 1; border: 0.5pt solid #E1E6ED; border-radius: 2.2mm; padding: 2.8mm 3.4mm; background: #FBFCFD; }
  .dropcol h4 { font-size: 9.4pt; margin-bottom: 0.4mm; }
  .dropcol .sub { font-size: 7.4pt; color: #8A94A3; margin-bottom: 1.4mm; }
  .dropitem { display: flex; gap: 2mm; padding: 1.1mm 0; border-top: 0.4pt solid #E6EAF0; }
  .dropitem .lbl { flex: 0 0 22mm; font-weight: 700; font-size: 8pt; }
  .dropitem .txt { flex: 1; font-size: 7.6pt; color: #4A5462; line-height: 1.5; }
  .orderbox { margin-top: 2.4mm; background: #F7F9FC; border: 0.5pt solid #DCE3EC; border-radius: 2.2mm; padding: 2.4mm 4mm; }
  .orderbox .t { font-size: 8.8pt; font-weight: 700; color: #19395E; margin-bottom: 0.8mm; }
  .orderbox ol { margin: 0; padding-left: 4.6mm; font-size: 8pt; color: #3D4756; line-height: 1.5; }
  .owner { display: inline-block; border-radius: 1.2mm; padding: 0.2mm 1.5mm; font-size: 6.8pt; font-weight: 700; margin-left: 1.6mm; vertical-align: 0.4mm; white-space: nowrap; }
  .owner.self { background: #EAF4EE; color: #1F6B4A; }
  .owner.dev { background: #F1F1F7; color: #4B4B78; }

  .blogstat { display: inline-block; border-radius: 1.6mm; padding: 1.6mm 3.2mm; font-size: 9pt; font-weight: 700; white-space: nowrap; }
  .blogstat.ok { background: #FDF4F2; color: #A5352A; border: 0.6pt solid #E7C6C1; }
  .blogstat.bad { background: #FBEdea; color: #A5352A; border: 0.6pt solid #E3B6AE; }
  .blogstat b { font-size: 10.5pt; }
  .rkb { display: inline-block; border-radius: 1.2mm; padding: 0.3mm 1.9mm; font-size: 7.6pt; font-weight: 700; white-space: nowrap; }
  .rkb.hot { background: #C0392B; color: #fff; }
  .rkb.mid { background: #FDF0ED; color: #A5352A; border: 0.5pt solid #E3B6AE; }
  .rkb.low { background: #F1F3F6; color: #4A5462; }
  table.blogtbl th, table.blogtbl td { padding: 1.7mm 2.2mm; }
  .blogcap { font-size: 7.6pt; font-weight: 700; color: #A5352A; background: #FDF4F2;
    border: 0.5pt solid #E7C6C1; border-radius: 1.8mm 1.8mm 0 0; padding: 1.4mm 2.2mm;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
"""


def _runhead(d, page_no, total=7):
    return (f'<div class="runhead"><span>{esc(d["meta"]["name"])} · 네이버 플레이스 종합 진단</span>'
            f'<span>{esc(d["meta"]["company"])}</span></div>')


def _footer(d, page_no, total=None):
    if not total:
        total = (d.get("meta") or {}).get("total_pages") or 9
    return (f'<div class="footer"><span>{esc(d["meta"]["name"])} 진단 리포트</span>'
            f'<span>{page_no} / {total}</span></div>')


# ---------------------------------------------------------------- 1쪽 표지
def page_cover(d):
    c = d["cover"]
    h = ""
    for i, x in enumerate(c["highlights"], 1):
        h += (f'<div><div class="n">{i}</div><div class="t">{rich(x["t"])}</div>'
              f'<div class="d">{rich(x["d"])}</div></div>')
    ch = ""
    for chn in c["channels"]:
        ch += f'<div style="flex:1;"><b>{esc(chn["name"])}</b><br><span class="muted">{rich(chn["status"])}</span></div>'
    meta = d["meta"]
    return f"""
<div class="page cover">
  <div class="cover-band"></div>
  <div class="cover-inner">
    <div class="kicker">{esc(meta["kicker"])}</div>
    <h1>{esc(meta["name"])}<span class="sub">{esc(meta["subtitle"])}</span></h1>
    <div class="cover-lead">{rich(c["lead1"])}<br>{rich(c["lead2"])}</div>
    <div class="score-preview">
      <div class="num">{c["total"]}<small> / 100</small></div>
      <div class="grade">{esc(c["grade"])} 등급</div>
      <div class="txt">{rich(c["grade_note"])}<br>{rich(c["grade_desc"])}</div>
    </div>
    <div class="cover-list">{h}</div>
    <div class="channel-box">
      <div class="cap">지도·검색 채널 3곳 등록 상태</div>
      <div style="display:flex;gap:5mm;font-size:8.6pt;line-height:1.5;">{ch}</div>
    </div>
  </div>
  <div class="cover-meta">
    <table>
      <tr><th>진단 대상</th><td>{esc(meta["name"])}{(" · " + esc(meta["address"])) if meta["address"] else ""}{(" (대표 " + esc(meta["representative"]) + ")") if meta["representative"] else ""}</td></tr>
      <tr><th>확인한 화면</th><td>{esc(meta["checked_screens"])}</td></tr>
      <tr><th>비교 대상</th><td>{esc(meta["compare_names"])}</td></tr>
      <tr><th>진단일</th><td>{esc(meta["date_ko"])}</td></tr>
      <tr><th>작성</th><td><strong>{esc(meta["author"])}</strong></td></tr>
    </table>
  </div>
  <div class="cover-foot"><span>{esc(meta["company"])}</span><span>{esc(meta["date_short"])}</span></div>
</div>"""


# ---------------------------------------------------------------- 2쪽 점수·퍼널
def page_score(d):
    s = d["score"]
    rows = ""
    for r in s["rows"]:
        rows += f"""    <tr>
      <td class="b">{esc(r["stage"])}<div class="muted" style="font-weight:400;">{esc(r["sub"])}</div></td>
      <td class="c">{r["max"]}</td><td class="c b">{r["got"]}</td>
      <td>{rich(r["evidence"])}<div class="bar"><span class="{('low' if r["low"] else '')}" style="width:{r["pct"]}%"></span></div></td>
    </tr>"""
    strengths = "".join(f"<li>{rich(x)}</li>" for x in s["strengths"]) or "<li>수집값에서 확인된 강점을 정리하지 못했습니다.</li>"
    weaks = "".join(f"<li>{rich(x)}</li>" for x in s["weaknesses"]) or "<li>AI 진단을 마치면 이 자리에 정리됩니다.</li>"
    return f"""
<div class="page">
  {_runhead(d, 2)}
  <div class="sechead"><span class="secnum">1</span><h2>종합 점수와 손님 방문 순서별 진단</h2></div>
  <p class="lead" style="margin-bottom:3.4mm;">손님이 {"펜션을" if d.get("meta", {}).get("is_lodging", True) else "업체를"} 고르는 순서를 다섯 단계로 나눠 각 20점씩, 100점 만점으로 매겼습니다. 각 항목은 화면에서 확인한 값으로만 계산했습니다.</p>
  <div style="display:flex;align-items:center;gap:6mm;border:0.6pt solid #E1E6ED;border-radius:2.6mm;padding:4.4mm 5.4mm;background:#FBFCFD;margin-bottom:4.2mm;">
    <div style="flex:0 0 auto;white-space:nowrap;font-size:33pt;font-weight:700;color:#C0392B;line-height:1;letter-spacing:-0.04em;">{s["total"]}<span style="font-size:11pt;color:#9AA6B6;font-weight:600;"> / 100</span></div>
    <div style="flex:0 0 auto;white-space:nowrap;background:#C0392B;color:#fff;border-radius:1.8mm;font-size:12pt;font-weight:700;padding:1.8mm 3.6mm;">{esc(s["grade"])} 등급</div>
    <div style="font-size:8.5pt;color:#4A5462;line-height:1.6;">{rich(s["summary"])}</div>
  </div>
  <table class="grid">
    <tr><th style="width:26mm;">단계</th><th style="width:11mm;" class="c">배점</th><th style="width:11mm;" class="c">획득</th><th>화면에서 확인한 근거</th></tr>
{rows}
    <tr class="total"><td>합계</td><td class="c">100</td><td class="c red">{s["total"]}</td><td>위 5단계를 같은 비중으로 계산했습니다. 등급 기준 — 85점 이상 A, 70점대 B, 55점대 C, 40점대 D, 40점 미만 E.</td></tr>
  </table>
  <div style="display:flex;gap:5mm;margin-top:4mm;">
    <div class="gcard" style="flex:1;"><h3>이미 잘 되어 있는 점</h3><ul class="plain green" style="font-size:8.5pt;">{strengths}</ul></div>
    <div class="card" style="flex:1;border-left:2.2pt solid #C0392B;">
      <div style="font-size:10pt;font-weight:700;margin-bottom:2.2mm;color:#C0392B;">점수를 깎은 세 곳</div>
      <ul class="plain" style="font-size:8.5pt;">{weaks}</ul>
    </div>
  </div>
  <p style="margin-top:3.4mm;font-size:8.8pt;color:#6B7686;">{rich(s["next_line"])}</p>
  {_footer(d, 2)}
</div>"""


# ---------------------------------------------------------------- 3쪽 경쟁·지도
def page_compare(d):
    c = d["compare"]
    head = "".join(
        f'<th style="{"background:#FDF4F2;" if i == 0 else ""}">{esc(h)}</th>' for i, h in enumerate(c["headers"])
    )
    body = ""
    for row in c["rows"]:
        cells = ""
        for i, v in enumerate(row["values"][:4]):
            style = ' style="background:#FDFAF9;"' if i == 0 else ""
            cells += f"<td{style}>{rich(v)}</td>"
        body += f"<tr><td class='b'>{esc(row['label'])}</td>{cells}</tr>"
    maps = ""
    if c["maps"]:
        figs = ""
        for m in c["maps"][:2]:
            figs += (f'<figure><img src="{esc(m["file"])}" alt="지도 화면">'
                     f'<figcaption>{rich(m["caption"])}</figcaption></figure>')
        maps = f'<div class="maps">{figs}</div>'
    map_rows = ""
    for m in c["map_rows"]:
        map_rows += (f'<tr><td class="b">{esc(m["channel"])}</td><td>{rich(m["status"])}</td>'
                     f'<td>{rich(m["missing"])}</td></tr>')
    return f"""
<div class="page">
  {_runhead(d, 3)}
  <div class="sechead"><span class="secnum">2</span><h2>경쟁 업체 비교와 지도 채널 현황</h2></div>
  <p class="lead" style="margin-bottom:3mm;">{rich(c["lead"])}</p>
  <table class="grid cmp" style="font-size:7.9pt;">
    <tr><th style="width:26mm;">항목</th>{head}</tr>
    {body}
  </table>
  <div class="notebox blue" style="margin-top:3mm;">{rich(c["note"])}</div>
  <div style="font-size:10.4pt;font-weight:700;margin:3.8mm 0 1.8mm;">지도 채널 두 곳의 상태</div>
  <table class="grid" style="font-size:8.1pt;">
    <tr><th style="width:22mm;">채널</th><th style="width:46mm;">등록 상태</th><th>비어 있는 것</th></tr>
    {map_rows}
  </table>
  {maps}
  <div class="notebox" style="margin-top:3.2mm;"><b>AI 검색(챗GPT·제미나이) 진단</b> — {rich(clamp(d["geo"]["verdict"], 190))} 자세한 표는 5쪽에 있습니다.</div>
  {_footer(d, 3)}
</div>"""


# ---------------------------------------------------------------- 4쪽 화면 문제점
def _judge(v: str) -> str:
    v = (v or "").strip()
    cls = {"통과": "ok", "언급": "ok", "부분": "part", "미흡": "bad", "미언급": "bad",
           "확인 필요": "na", "미측정": "na"}.get(v, "na")
    return f'<span class="judge {cls}">{esc(v)}</span>'


def page_geo(d):
    g = d["geo"]
    rows = ""
    for r in g["home_rows"]:
        rows += f'<tr><td class="b">{esc(r["label"])}</td><td>{rich(r["value"])}</td><td style="width:16mm;" class="c">{_judge(r["judge"])}</td></tr>'
    engines = ""
    for e in g["engine_rows"]:
        engines += (f'<tr><td class="b">{esc(e["engine"])}</td><td class="c">{_judge(e["local"])}</td>'
                    f'<td class="c">{_judge(e["brand"])}</td><td>{rich(e["note"])}</td></tr>')
    drop = g["drop"]
    cols = ""
    for side in ("citation", "map"):
        x = drop[side]
        items = ""
        for it in x["items"]:
            items += (f'<div class="dropitem"><div class="lbl">{esc(it["label"])}</div>'
                      f'<div class="txt">{_judge(it["state"])} {rich(it["desc"])}</div></div>')
        cols += (f'<div class="dropcol"><h4>{esc(x["title"])}</h4>'
                 f'<div class="sub">{rich(x["desc"])}</div>{items}</div>')
    order = "".join(f"<li>{rich(x)}</li>" for x in g["order"])
    if g.get("is_sns_only"):
        home_note = f'<div class="where" style="margin-top:1.4mm;">연결된 주소({esc(g["homepage_url"])})는 자사 홈페이지가 아닌 SNS·블로그이므로, 플레이스·지도 노출 기준으로 진단했습니다.</div>'
    elif g["exists_homepage"]:
        home_note = f'<div class="where" style="margin-top:1.4mm;">홈페이지 — {esc(g["homepage_url"])}</div>'
    else:
        home_note = '<div class="where" style="margin-top:1.4mm;">홈페이지가 없어 플레이스·지도 정보만으로 판정했습니다.</div>'
    engine_block = ""
    if g.get("has_measured"):
        engine_block = f"""
  <div style="font-size:10.4pt;font-weight:700;margin:3.6mm 0 1.8mm;">AI 검색 실측 — 챗GPT · 제미나이 · 퍼플렉시티</div>
  <table class="grid geo">
    <tr><th style="width:22mm;">엔진</th><th class="c" style="width:26mm;">지역+업종<br><span style="font-weight:400;font-size:6.8pt;">{esc(g["queries"]["local"])}</span></th>
      <th class="c" style="width:26mm;">업체명<br><span style="font-weight:400;font-size:6.8pt;">{esc(g["queries"]["brand"])}</span></th><th>비고</th></tr>
    {engines}
  </table>"""
    return f"""
<div class="page">
  {_runhead(d, 5)}
  <div class="sechead"><span class="secnum">4</span><h2>{esc(g["home_title"])}</h2></div>
  <p class="lead" style="margin-bottom:2.6mm;">{rich(g["lead"])}</p>
  <table class="grid geo">
    <tr><th style="width:30mm;">항목</th><th>확인한 값</th><th style="width:16mm;" class="c">판정</th></tr>
    {rows}
  </table>
  {home_note}
  <p style="margin-top:2.2mm;font-size:8.8pt;color:#3D4756;">{rich(g["home_verdict"])}</p>
  {engine_block}
  <p style="margin-top:2.2mm;font-size:8.8pt;color:#3D4756;">{rich(g["verdict"])}</p>

  <div class="dropgrid">{cols}</div>
  <div class="orderbox"><div class="t">어디부터 고쳐야 하나</div><ol>{order}</ol></div>
  {_footer(d, 5)}
</div>"""


def page_issues(d):
    it = d["issues"]
    blocks = ""
    for i, x in enumerate(it["items"], 1):
        fig = ""
        if x["image"]:
            cap = x["caption"] or ""
            cap_html = f"<figcaption>{rich(cap)}</figcaption>" if cap else ""
            cls = "shot-phone" if x.get("key") in ("home", "info", "review", "booking") else "shot-wide"
            fig = f'<figure style="margin-bottom:2mm;"><img class="{cls}" src="{esc(x["image"])}" alt="화면 캡처">{cap_html}</figure>'
        bullets = ""
        if x["bullets"]:
            bullets = '<ul class="plain" style="font-size:8.6pt;margin-bottom:1.8mm;">' + \
                      "".join(f"<li>{rich(b)}</li>" for b in x["bullets"]) + "</ul>"
        table = ""
        if x["table"] and x["table"]["rows"]:
            th = "".join(f'<th style="width:{("30mm" if j == 0 else "auto")};">{esc(h)}</th>' for j, h in enumerate(x["table"]["headers"]))
            tr = ""
            for row in x["table"]["rows"]:
                tr += "<tr>" + "".join(f"<td>{rich(v)}</td>" for v in row) + "</tr>"
            table = f'<table class="grid tight" style="font-size:8pt;margin-bottom:2mm;"><tr>{th}</tr>{tr}</table>'
        note = f'<div class="notebox">{rich(x["note"])}</div>' if x["note"] else ""
        blocks += f"""
  <div class="issue">
    <div class="issue-head"><span class="badge">{i}</span><h3>{rich(x["title"])}</h3></div>
    {fig}
    <p style="font-size:9pt;margin-bottom:1.8mm;">{rich(x["body"])}</p>
    {bullets}
    {table}
    {note}
  </div>"""
    return f"""
<div class="page">
  {_runhead(d, 4)}
  <div class="sechead"><span class="secnum">3</span><h2>화면으로 보는 문제점</h2></div>
  <p class="lead" style="margin-bottom:3.4mm;">{rich(it["lead"])}</p>
  {blocks}
  {_footer(d, 4)}
</div>"""


# ---------------------------------------------------------------- 5쪽 문안 (길면 2페이지 자동 분할)
def _render_copyset(s: dict) -> str:
    where = f'<div class="where">{rich(s["where"])}</div>' if s.get("where") else ""
    return f"""
  <div class="copyset">
    <div class="cs-head"><span class="lbl">{esc(s["label"])}</span><h4>{rich(s["title"])}</h4></div>
    <div class="copy">{rich(s["body"])}</div>
    {where}
  </div>"""


def _wrap_lines(text: str, chars_per_line: float = 44.0) -> int:
    """Pretendard 8.8pt 기준 줄 수 추정(한글 1.0, 영문·숫자·공백 0.55 폭으로 보수 계산)."""
    total = 0
    for raw in str(text or "").replace("\r\n", "\n").split("\n"):
        if not raw:
            total += 1
            continue
        width = 0.0
        for ch in raw:
            width += 0.55 if ord(ch) < 128 else 1.0
        total += max(1, int((width + chars_per_line - 0.01) // chars_per_line))
    return max(1, total)


def _est_copyset_mm(s: dict) -> float:
    """compact-copy 기준 세트 1개의 높이(mm)를 보수적으로 추정한다."""
    lines = _wrap_lines(s.get("body") or "", chars_per_line=44.0)
    where_mm = 6.5 if s.get("where") else 0.0
    # 머리(8) + 카드 안쪽/테두리(6.5) + 줄당 5.15mm + 하단 여백(3.2)
    return 8.0 + 6.5 + lines * 5.15 + where_mm + 3.2


def _split_long_set(s: dict, max_mm: float) -> list[dict]:
    """세트 하나가 한 쪽(max_mm)을 넘으면 빈 줄(문단)·줄 단위로 자연스럽게 나눈다."""
    if _est_copyset_mm(s) <= max_mm:
        return [s]
    body = str(s.get("body") or "").replace("\r\n", "\n").strip()
    blocks = [b for b in body.split("\n\n") if b.strip()]
    if len(blocks) <= 1:
        blocks = body.split("\n")
        sep = "\n"
    else:
        sep = "\n\n"
    chunks: list[str] = []
    cur: list[str] = []
    for blk in blocks:
        cand = sep.join(cur + [blk]) if cur else blk
        probe = {"body": cand, "where": ""}
        if cur and _est_copyset_mm(probe) > max_mm:
            chunks.append(sep.join(cur))
            cur = [blk]
        else:
            cur.append(blk)
    if cur:
        chunks.append(sep.join(cur))
    if len(chunks) <= 1:
        return [s]
    out: list[dict] = []
    n = len(chunks)
    for i, ch in enumerate(chunks, 1):
        out.append({
            "label": s["label"],
            "title": f'{s["title"]} ({i}/{n})',
            "body": ch,
            "where": s.get("where") if i == n else "",
        })
    return out


def page_copy(d):
    c = d["copy"]
    call = f'<div class="notebox" style="margin-bottom:3.4mm;">{rich(c["call_guide"])}</div>' if c["call_guide"] else ""
    pre = ""
    if c["precheck"]:
        pre = ('<div class="card" style="padding:4mm 5mm;"><div style="font-size:9.4pt;font-weight:700;margin-bottom:1.8mm;color:#3D4756;">붙여넣기 전에 한 번만 확인해 주세요</div>'
               '<ul class="plain" style="font-size:8.8pt;color:#4A5462;">' +
               "".join(f"<li>{rich(x)}</li>" for x in c["precheck"]) + "</ul></div>")
    foot_note = f'<p style="margin-top:2.2mm;font-size:8.2pt;color:#8A94A3;">{rich(c["footnote"])}</p>' if c.get("footnote") else ""

    extras_mm = 0.0
    if c.get("call_guide"):
        extras_mm += 7.0 + _wrap_lines(c["call_guide"], 50.0) * 4.7
    if c.get("precheck"):
        extras_mm += 12.0 + sum(_wrap_lines(x, 48.0) * 4.7 for x in c["precheck"])
    if c.get("footnote"):
        extras_mm += 6.0 + _wrap_lines(c["footnote"], 54.0) * 4.2

    # A4 297mm - 패딩(16+13) - 푸터 안전 여백(14) = 254mm. 여유 24mm를 남겨 230mm 예산으로 분할.
    BUDGET_MM = 230.0
    HEAD_FIRST_MM = 22.0
    HEAD_CONT_MM = 18.0

    total_len = sum(len(s.get("body") or "") for s in c["sets"])
    short_sets = [s for s in c["sets"] if len(s.get("body") or "") <= 260]
    long_sets = [s for s in c["sets"] if len(s.get("body") or "") > 260]

    # 기존 1쪽 구성이 여유 있게 들어가면 단일 페이지 유지
    single_total = HEAD_FIRST_MM + sum(_est_copyset_mm(s) for s in c["sets"]) + extras_mm
    if total_len <= 450 and single_total <= BUDGET_MM:
        sets_html = "".join(_render_copyset(s) for s in c["sets"])
        cls = "page compact-copy" if single_total > 205.0 else "page"
        return f"""
<div class="{cls}">
  {_runhead(d, 6)}
  <div class="sechead"><span class="secnum">5</span><h2>복붙 수정 문안</h2></div>
  <p class="lead" style="margin-bottom:2.6mm;">{rich(c["lead"])}</p>
  {sets_html}
  {call}
  {pre}
  {foot_note}
  {_footer(d, 6)}
</div>"""

    # 짧은 세트 → 긴 세트 순으로 번호를 세트 1~N으로 정렬하고, 한 쪽 예산을 넘지 않게 자동 분할
    ordered = short_sets + long_sets
    renumbered = [dict(s, label=f"세트 {i + 1}") for i, s in enumerate(ordered)]
    expanded: list[dict] = []
    for s in renumbered:
        expanded.extend(_split_long_set(s, BUDGET_MM - HEAD_CONT_MM))

    # 페이지 묶음 생성: 첫 쪽은 HEAD_FIRST_MM, 이후 쪽은 HEAD_CONT_MM
    buckets: list[list[dict]] = []
    cur: list[dict] = []
    cur_used = HEAD_FIRST_MM
    for s in expanded:
        h = _est_copyset_mm(s)
        if cur and cur_used + h > BUDGET_MM:
            buckets.append(cur)
            cur = [s]
            cur_used = HEAD_CONT_MM + h
        else:
            cur.append(s)
            cur_used += h
    if cur:
        buckets.append(cur)

    # 안내 박스(call_guide·precheck·footnote)는 마지막 쪽에 여유가 있으면 붙이고, 없으면 별도 쪽으로 분리
    extras_page_idx: int | None = None
    extras_html = f"{call}{pre}{foot_note}".strip()
    if extras_html:
        if buckets:
            first_used = HEAD_FIRST_MM + sum(_est_copyset_mm(s) for s in buckets[0])
            last_used = (HEAD_FIRST_MM if len(buckets) == 1 else HEAD_CONT_MM) + sum(_est_copyset_mm(s) for s in buckets[-1])
            if len(buckets) >= 2 and first_used + extras_mm <= BUDGET_MM and len(short_sets) > 0:
                extras_page_idx = 0
            elif last_used + extras_mm <= BUDGET_MM:
                extras_page_idx = len(buckets) - 1
            else:
                buckets.append([])
                extras_page_idx = len(buckets) - 1

    total_p = len(buckets)
    pages_out: list[str] = []
    for idx, b in enumerate(buckets):
        seq = idx + 1
        extra_here = f"{call}{pre}{foot_note}" if extras_page_idx == idx else ""
        if idx == 0:
            title = f"복붙 수정 문안 (1/{total_p})"
            lead = rich(c["lead"])
        else:
            titles = []
            for item in b:
                t = re.sub(r"\s*\(\d+/\d+\)\s*$", "", str(item.get("title") or "")).strip()
                if t and t not in titles:
                    titles.append(t)
            if titles and len(titles) <= 2:
                title = f"복붙 수정 문안 ({seq}/{total_p}) · " + " · ".join(titles)
            else:
                title = f"복붙 수정 문안 ({seq}/{total_p})"
            if not b:
                lead = "붙여넣기 전 확인 사항과 안내입니다."
            elif any("상세" in (x.get("title") or "") for x in b) and len(b) == 1:
                lead = "아래 상세설명 전문을 스마트플레이스 업체소개(상세설명) 칸에 그대로 붙여넣으세요."
            else:
                lead = "앞 쪽에 이어지는 수정 문안입니다. 각 칸에 그대로 복사해 붙여넣으세요."
        sets_html = "".join(_render_copyset(s) for s in b)
        pages_out.append(f"""
<div class="page compact-copy">
  {_runhead(d, 5 + seq)}
  <div class="sechead"><span class="secnum">5</span><h2>{esc(title)}</h2></div>
  <p class="lead" style="margin-bottom:2.6mm;">{lead}</p>
  {sets_html}
  {extra_here}
  {_footer(d, 5 + seq)}
</div>""")
    return pages_out


# ---------------------------------------------------------------- 7쪽 체크리스트
def page_check(d):
    c = d["check"]
    checks = ""
    for i, x in enumerate(c["items"][:7]):
        owner = x.get("owner") or "self"
        badge = ('<span class="owner self">직접 수정 가능</span>' if owner == "self"
                 else '<span class="owner dev">개발자·관리업체 전달</span>')
        checks += f"""
  <div class="check">
    <span class="box"></span>
    <div class="body"><div class="t">{i + 1}. {rich(x["title"])}{badge}</div><div class="d">{rich(x["desc"])}</div></div>
    <div class="time">{esc(x["time"])}</div>
  </div>"""
    rows = ""
    for r in c["recheck"][:7]:
        rows += f"<tr><td>{rich(r['item'])}</td><td>{rich(r['today'])}</td><td>{rich(r['goal'])}</td><td>{rich(r['how'])}</td></tr>"
    return f"""
<div class="page">
  {_runhead(d, 6)}
  <div class="sechead"><span class="secnum">6</span><h2>이번 주 실행 체크리스트</h2></div>
  <p class="lead" style="margin-bottom:2.6mm;">{rich(c["lead"])}</p>
  {checks}
  <div style="font-size:10.6pt;font-weight:700;margin:4.2mm 0 2.2mm;">{esc(c["recheck_title"])}</div>
  <table class="grid tight" style="font-size:8pt;">
    <tr><th style="width:26mm;">항목</th><th>오늘 ({esc(c["today_label"])})</th><th>30일 뒤 목표</th><th style="width:32mm;">확인 방법</th></tr>
    {rows}
  </table>
  <div class="closing">
    <div class="t">{rich(c["closing_title"])}</div>
    <div class="d">{rich(c["closing_desc"])}<br>{esc(d["meta"]["author"])} · {esc(d["meta"]["author_phone"])}</div>
  </div>
  {_footer(d, 7)}
</div>"""


# ---------------------------------------------------------------- 8쪽 키워드별 검색량 · 노출 순위
def page_keywords(d):
    rows = ""
    kws = (d.get("keywords") or {}).get("rows") or []
    in100 = len([e for e in kws if e.get("rank") and e.get("rank") <= 100])
    book20 = len([e for e in kws if e.get("booking_rank") and e.get("booking_rank") <= 20])
    for e in kws:
        kw = esc(e.get("keyword") or "")
        vol = e.get("monthly_volume") or 0
        vol_t = f"{fmt_int(vol)}건" if vol else "-"
        rk = e.get("rank")
        rk_t = (f"<b>{rk}위</b>" if rk and rk <= 100 else '<span class="muted">100위 밖</span>')
        brk = e.get("booking_rank")
        brk_t = (f'<b style="color:#0F766E">{brk}위</b>' if brk else '<span class="muted">-</span>')
        rows += (f"<tr><td class='b'>{kw}</td><td>{vol_t}</td>"
                 f"<td>{rk_t}</td><td>{brk_t}</td></tr>")
    if not rows:
        rows = ("<tr><td colspan='4' class='muted'>수집된 주변 키워드 순위가 없습니다. "
                "순위 추적에서 키워드를 추가하면 다음 진단부터 함께 반영됩니다.</td></tr>")
    stats = ""
    if kws:
        cards = [("확인한 키워드", f"{len(kws)}개", "지역+특징 조합"),
                 ("플레이스 100위 안", f"{in100}개", f"100위 밖 {len(kws) - in100}개"),
                 ("실시간예약 20위 안", f"{book20}개", "네이버 예약 노출")]
        cells = "".join(
            f'<div style="flex:1;border:0.5pt solid #E1E6ED;border-radius:2mm;padding:3mm 3.6mm;background:#FBFCFD;">'
            f'<div style="font-size:7.8pt;color:#6B7686;font-weight:600;">{esc(t)}</div>'
            f'<div style="font-size:15pt;font-weight:700;color:#19395E;line-height:1.2;margin:0.8mm 0;">{esc(v)}</div>'
            f'<div style="font-size:7.6pt;color:#8A94A3;">{esc(sub)}</div></div>'
            for t, v, sub in cards)
        stats = f'<div style="display:flex;gap:3mm;margin-top:3.6mm;">{cells}</div>'
    return f"""
<div class="page">
  {_runhead(d, 8)}
  <div class="sechead"><span class="secnum">7</span><h2>키워드별 월간 검색량 · 노출 순위</h2></div>
  <p class="lead" style="margin-bottom:3mm;">지역과 업체 특징을 조합한 주요 검색어에서 플레이스 순위와 실시간예약 순위를 확인했습니다. 월간 검색량이 큰 키워드부터 보시면 됩니다.</p>
  <table class="grid" style="font-size:8.6pt;">
    <tr><th style="width:52mm;">검색 키워드</th><th class="c" style="width:28mm;">월간 검색량</th>
      <th class="c" style="width:28mm;">플레이스 순위</th><th class="c" style="width:32mm;">실시간예약 순위</th></tr>
    {rows}
  </table>
  {stats}
  <div class="notebox blue" style="margin-top:3.4mm;"><b>보는 법</b> — 플레이스 순위는 검색 결과에서 이 업체가 몇 번째에 뜨는지, 실시간예약 순위는 네이버 예약 탭에서의 순서입니다. 9쪽에서는 같은 키워드로 <b>블로그탭</b> 상위 20위 안에 업체 글이 있는지 확인했습니다.</div>
  {_footer(d, 8)}
</div>"""


# ---------------------------------------------------------------- 9쪽 블로그탭 노출
def _blog_rank(rk) -> str:
    cls = "hot" if rk <= 3 else ("mid" if rk <= 10 else "low")
    return f'<span class="rkb {cls}">{rk}위</span>'


def page_blog(d):
    b = d.get("blog") or {}
    n = int(b.get("hit_count") or 0)
    checked_n = int(b.get("checked_keywords") or 0)
    miss = b.get("misses") or []
    figs = b.get("figures") or []
    comment = b.get("comment") or ""

    if n:
        badge = '<span class="blogstat ok">주요 키워드 블로그탭(상위 20위) 노출 <b>%d건</b></span>' % n
        sub = f"확인한 {max(checked_n, n, len(b.get('keywords') or []))}개 키워드 중 {n}개에서 상위 20위 안에 노출되었습니다."
        hits = b.get("hits") or []
        shown = hits if (not figs and len(hits) <= 8) else hits[:6]   # 캡처가 있으면 표는 6줄까지만
        rows = ""
        for h in shown:
            title = esc(h.get("title") or "") or '<span class="muted">제목 확인 안 됨</span>'
            who = esc(h.get("author") or "")
            kind = esc(h.get("match_type") or "-")
            rows += (f"<tr><td class='b'>{esc(h.get('keyword'))}</td><td class='c'>{_blog_rank(h.get('rank'))}</td>"
                     f"<td>{kind}</td><td>{title}" + (f"<div class='muted'>{who}</div>" if who else "") + "</td></tr>")
        table = ("<table class=\"grid blogtbl\" style=\"font-size:8.1pt;\">"
                 "<tr><th style=\"width:40mm;\">검색 키워드</th><th class=\"c\" style=\"width:22mm;\">블로그탭 순위</th>"
                 "<th style=\"width:24mm;\">구분</th><th>노출 글 제목 · 블로그명</th></tr>" + rows + "</table>")
        if len(hits) > len(shown):
            table += (f'<div style="font-size:7.8pt;color:#8A94A3;margin-top:1.4mm;">이 외 {len(hits) - len(shown)}개 키워드에서도 '
                      f'20위 안 노출을 확인했습니다.</div>')
        fig_html = ""
        if figs:
            img_h = (36 if comment else 40) if len(figs) >= 3 else 46   # 캡처·소견이 많으면 줄여 한 쪽에 담는다
            cells = ""
            for f in figs:
                cells += (f'<figure style="width:86mm;margin:0;">'
                          f'<div class="blogcap">🔴 {esc(f["keyword"])} · 블로그탭 {f["rank"]}위</div>'
                          f'<img src="{esc(f["file"])}" alt="블로그탭 강조 캡처" style="display:block;width:100%;height:{img_h}mm;'
                          f'object-fit:cover;object-position:top center;border:0.5pt solid #E1E6ED;border-top:none;"></figure>')
            fig_html = (f'<div style="display:flex;flex-wrap:wrap;gap:3.2mm;margin-top:3.2mm;justify-content:center;">{cells}</div>')
            if b.get("fig_more"):
                fig_html += (f'<div style="font-size:7.6pt;color:#8A94A3;margin-top:1.4mm;text-align:center;">'
                             f'나머지 {b["fig_more"]}건의 노출 화면은 함께 전달한 캡처 이미지에 담았습니다.</div>')
        else:
            fig_html = ('<div class="notebox" style="margin-top:3.4mm;">이번 수집에서는 블로그탭 강조 화면을 저장하지 못했습니다. '
                        '키워드·순위는 검색 결과로 확인한 값입니다.</div>')
        lines = []
        hit_txt = " · ".join(f"'{esc(h.get('keyword'))}' {h.get('rank')}위" for h in hits[:4])
        lines.append(f"<li><b>잘 잡힌 키워드</b> — {hit_txt}에서 업체 관련 글이 20위 안에 노출됩니다.</li>")
        if miss:
            miss_txt = ", ".join(f"'{esc(k)}'" for k in miss[:6])
            lines.append(f"<li><b>비어 있는 키워드</b> — {miss_txt}. 플레이스에는 잡혀도 블로그탭에 읽을 글이 없는 자리입니다.</li>")
        if not comment:   # AI 소견이 있으면 방향은 그쪽에서 말하므로 겹치지 않게 뺀다
            lines.append("<li><b>다음 단계</b> — 이 키워드에 맞춘 블로그 글과 체험단·기자단 후기를 붙이면 검색 유입이 플레이스 밖으로 넓어집니다.</li>")
        comment_html = ('<div class="notebox" style="margin-top:2.8mm;"><b>진단 소견</b><ul class="plain" style="margin-top:1.2mm;font-size:8.2pt;">'
                        + "".join(lines) + "</ul>"
                        + (f'<div style="margin-top:1.6mm;">{rich(comment)}</div>' if comment else "")
                        + "</div>")
    else:
        badge = '<span class="blogstat bad">주요 키워드 블로그탭(상위 20위) 노출 <b>0건</b> (확인 안 됨)</span>'
        if b.get("has_data"):
            sub = "이번에 확인한 키워드 전부에서 업체 관련 글이 상위 20위 안에 없었습니다. 블로그·체험단·기자단으로 채울 자리가 그만큼 남아 있습니다."
        else:
            sub = "이번 수집에는 블로그탭 20위 확인 결과가 없습니다. 아래 키워드로 확인해 보면 이 자리에 실제 순위가 들어갑니다."
        rows = ""
        for k in (b.get("keywords") or [])[:8]:
            verdict = ('<span class="muted">20위 내 없음</span>' if b.get("has_data")
                       else '<span class="muted">확인 안 됨</span>')
            rows += f"<tr><td class='b'>{esc(k)}</td><td class='c'>{verdict}</td></tr>"
        if not rows:
            rows = "<tr><td colspan='2' class='muted'>확인할 키워드가 없습니다. 대표 키워드를 먼저 정해 주세요.</td></tr>"
        head_kw = "확인한 검색 키워드" if b.get("has_data") else "확인 대상 검색 키워드"
        table = ("<table class=\"grid\" style=\"font-size:8.4pt;\">"
                 f"<tr><th style=\"width:78mm;\">{head_kw}</th><th class=\"c\">블로그탭 상위 20위</th></tr>"
                 + rows + "</table>")
        fig_html = ""
        comment_html = f"""
  <div style="display:flex;gap:4mm;margin-top:4mm;">
    <div class="notebox" style="flex:1;"><b>왜 블로그탭을 보나</b>
      <ul class="plain" style="margin-top:1.4mm;font-size:8.1pt;">
        <li>손님은 플레이스만 보고 정하지 않습니다. 지역 검색 후 블로그탭에서 실제 후기·시설 사진을 읽고 비교합니다.</li>
        <li>블로그탭 20위 안에 글이 없으면 검색 유입이 플레이스 한 곳에만 묶여, 플레이스 순위가 흔들리면 예약도 같이 줄어듭니다.</li>
        <li>체험단·기자단 글이 없으면 경쟁 {"펜션과" if d.get("meta", {}).get("is_lodging", True) else "업체와"} 비교할 재료가 적어 보여, 같은 조건이면 먼저 고르게 됩니다.</li>
      </ul>
    </div>
    <div class="notebox blue" style="flex:1;"><b>보강 방향</b>
      <ul class="plain" style="margin-top:1.4mm;font-size:8.1pt;">
        <li>대표 키워드에 맞춘 블로그 글을 월 2~4건씩 꾸준히 발행합니다. 제목에 지역과 특징({"독채·풀빌라·온수풀" if d.get("meta", {}).get("is_lodging", True) else "핵심 특징·서비스"})을 함께 넣습니다.</li>
        <li>체험단·기자단을 붙여 상위 20위 안에 실제 후기를 올립니다. 후기 글은 사진과 시설 설명을 플레이스와 같게 맞춥니다.</li>
        <li>글마다 예약 링크와 전화 문의를 넣어, 블로그에서 들어온 손님이 바로 문의로 이어지게 합니다.</li>
      </ul>
    </div>
  </div>
  {f'<div class="notebox" style="margin-top:3.4mm;"><b>진단 소견</b> — {rich(comment)}</div>' if comment else ''}
  <div style="margin-top:4.2mm;border-top:0.8pt solid #C9D2DE;padding-top:3.2mm;">
    <div style="font-size:9.4pt;font-weight:700;margin-bottom:2mm;"> 블로그탭을 채우는 순서</div>
    <div style="display:flex;gap:3mm;">
      <div style="flex:1;border:0.5pt solid #E1E6ED;border-radius:2mm;padding:2.8mm 3.2mm;background:#FBFCFD;">
        <div style="font-size:7.6pt;font-weight:700;color:#C0392B;">STEP 1 · 3일</div>
        <div style="font-size:8.4pt;font-weight:700;margin:0.6mm 0;">대표 키워드 정리</div>
        <div style="font-size:7.8pt;color:#4A5462;line-height:1.5;">지역과 특징을 섞은 검색어 5개를 정해 표로 함께 확인합니다.</div>
      </div>
      <div style="flex:1;border:0.5pt solid #E1E6ED;border-radius:2mm;padding:2.8mm 3.2mm;background:#FBFCFD;">
        <div style="font-size:7.6pt;font-weight:700;color:#C0392B;">STEP 2 · 2주</div>
        <div style="font-size:8.4pt;font-weight:700;margin:0.6mm 0;">체험단·기자단 방문 촬영</div>
        <div style="font-size:7.8pt;color:#4A5462;line-height:1.5;">실제 방문 후기를 사진과 함께 발행합니다. 시설 실사진만 씁니다.</div>
      </div>
      <div style="flex:1;border:0.5pt solid #E1E6ED;border-radius:2mm;padding:2.8mm 3.2mm;background:#FBFCFD;">
        <div style="font-size:7.6pt;font-weight:700;color:#C0392B;">STEP 3 · 발행 후</div>
        <div style="font-size:8.4pt;font-weight:700;margin:0.6mm 0;">블로그탭 20위 확인</div>
        <div style="font-size:7.8pt;color:#4A5462;line-height:1.5;">같은 키워드로 다시 확인해 순위를 숫자로 보여 드립니다.</div>
      </div>
    </div>
  </div>
  <div class="closing" style="margin-top:5mm;">
    <div class="t">블로그탭은 손님이 예약 전에 마지막으로 비교하는 자리입니다</div>
    <div class="d">20위 안에 읽을 글이 생기면 플레이스에서 들어온 손님도 다른 {"펜션으로" if d.get("meta", {}).get("is_lodging", True) else "업체로"} 빠지지 않습니다.<br>다음 진단에 이 자리에 순위가 들어오도록 함께 채우겠습니다. {esc(d["meta"]["author"])} · {esc(d["meta"]["author_phone"])}</div>
  </div>"""
    if b.get("has_data"):
        lead = ("플레이스 검색과 별도로, 손님이 같은 키워드로 네이버 <b>블로그탭</b>을 열었을 때 "
                "대표님 업체 글이 상위 20위 안에 있는지 확인했습니다.")
    else:
        lead = ("플레이스 검색과 별도로, 손님이 같은 키워드로 네이버 <b>블로그탭</b>을 열었을 때 "
                "대표님 업체 글이 20위 안에 보이는지 함께 챙겨야 하는 항목입니다.")
    return f"""
<div class="page">
  {_runhead(d, 9)}
  <div class="sechead"><span class="secnum">8</span><h2>네이버 블로그탭 상위 20위 노출 현황</h2></div>
  <p class="lead" style="margin-bottom:2.6mm;">{lead}</p>
  <div style="display:flex;align-items:center;gap:4mm;margin-bottom:3mm;">{badge}<span style="font-size:8.4pt;color:#4A5462;">{sub}</span></div>
  {table}
  {fig_html}
  {comment_html}
  {_footer(d, 9)}
</div>"""


_PAGE_BUILDERS = [page_cover, page_score, page_compare, page_issues, page_geo,
                  page_copy, page_check, page_keywords, page_blog]


def build_pages(d: dict) -> list[str]:
    # 푸터의 총 쪽수는 실제 생성된 쪽 수에 맞춰 갱신한다(문안이 2쪽이 돼도 어긋나지 않게).
    raw_pages: list[str] = []
    for build in _PAGE_BUILDERS:
        res = build(d)
        if isinstance(res, list):
            raw_pages.extend(res)
        else:
            raw_pages.append(res)
    total = len(raw_pages)
    d.setdefault("meta", {})["total_pages"] = total
    pages: list[str] = []
    for idx, html in enumerate(raw_pages, start=1):
        # 표지(1쪽)는 _footer 없음; 나머지 쪽은 '<span>... / N</span>' 번호를 실제 idx/total로 맞춘다.
        if idx > 1:
            html = re.sub(
                r'(<div class="footer">.*?<span>)\d+\s*/\s*\d+(</span></div>)',
                lambda m: f"{m.group(1)}{idx} / {total}{m.group(2)}",
                html,
                count=1,
                flags=re.DOTALL,
            )
        pages.append(html)
    return pages


def build_document(pages: list[str], title: str) -> str:
    head = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
"""
    return head + "\n".join(pages) + "\n</body>\n</html>\n"


def build_single(page_html: str, title: str) -> str:
    head = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>{esc(title)}</title>
<style>{CSS}</style>
</head>
<body>
"""
    return head + page_html + "\n</body>\n</html>\n"
