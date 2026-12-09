"""기존 계약 업체용 정기 관리 점검 리포트 (긍정적 점검 · 4쪽 PDF/PNG).

신규 영업용 진단 리포트(점수·등급·문제점 지적)와 분리해,
이미 계약 후 세팅·관리를 받고 있는 업체 대표님께
"잘 유지되고 있는 부분 + 노출 성과 + 다음 달 운영 제안"을 전달한다.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import browser, config, identity, template
from .util import date_ko, date_short, fmt_int, now, safe_filename, to_int

CARE_PAGE_NAMES = ["1쪽_표지", "2쪽_세팅점검", "3쪽_키워드노출", "4쪽_운영제안"]


def build_prompt(facts: dict, settings: dict) -> str:
    p = facts.get("place") or {}
    comp = facts.get("competitors") or {}
    exp = comp.get("area_exposure") or []
    exp_lines = []
    for e in exp[:12]:
        kw = e.get("keyword") or ""
        vol = e.get("monthly_volume") or 0
        rk = f"{e['rank']}위" if e.get("rank") else "100위 밖"
        brk = f"{e['booking_rank']}위" if e.get("booking_rank") else "-"
        exp_lines.append(f"- {kw}: 월간검색 {vol}건 / 플레이스 {rk} / 실시간예약 {brk}")

    rb = to_int(p.get("review_blog_cafe") or p.get("review_blog"))
    has_bk = bool((p.get("booking") or {}).get("exists") or (p.get("booking") or {}).get("url"))
    has_tk = bool(p.get("talktalk") or p.get("chatbot"))

    summary = {
        "업체명": p.get("name") or (facts.get("input") or {}).get("business_name") or "",
        "업종": p.get("category") or "",
        "주소": p.get("road_address") or p.get("address") or "",
        "방문자_리뷰": p.get("review_visitor") or 0,
        "블로그_리뷰": rb,
        "사진_수": p.get("photo_total") or 0,
        "대표키워드": p.get("keywords") or [],
        "편의시설": p.get("facilities") or [],
        "예약_연결": has_bk,
        "톡톡_연결": has_tk,
        "전화번호": p.get("virtual_phone") or p.get("phone") or "",
        "소개글_일부": (p.get("description") or "")[:300],
        "키워드_노출": exp_lines,
    }

    return f"""당신은 숙박업 마케팅 전문 회사 '(주)본질을 더하다'의 담당 팀장입니다.
아래 플레이스 정보는 **이미 정식 계약을 맺고 세팅·관리를 받고 있는 기존 고객 업체**의 현재 상태입니다.
이 업체 대표님께 보내드릴 **월간/정기 관리 점검 리포트** 내용을 JSON으로만 출력하세요.

[작성 원칙 — 매우 중요]
1. 점수(예: 50점), 등급(D/E등급), "미흡", "부족", "문제점", "시급" 같은 부정적 표현이나 감점 평가를 절대 쓰지 마세요.
2. 현재 세팅·유지되고 있는 긍정적 요소를 우선 짚어, 대표님이 "관리가 잘 되고 있구나"라고 안심할 수 있게 작성하세요.
3. 보완이 필요한 부분이 있더라도 "문제"가 아니라 **"다음 달·다가오는 시즌을 위해 추가로 챙기면 좋은 운영 포인트"**로 부드럽게 제안하세요.
4. 없는 수치나 순위를 지어내지 말고, 아래 [수집 데이터]에 있는 사실만 근거로 삼으세요.
5. 과장·느낌표·이모티콘 없이 정중하고 담백한 실무 존댓말로 작성하세요.

[수집 데이터]
{json.dumps(summary, ensure_ascii=False, indent=2)}

[출력 JSON 스키마 — 코드블록 없이 순수 JSON만 출력]
{{
  "headline": "현재 관리 상태를 요약하는 긍정적인 한 줄 (40자 이내)",
  "status_badge": "정기 관리 정상",
  "highlights": [
    {{"title": "강점 1 제목", "desc": "구체적 근거 기반 설명 1~2문장"}},
    {{"title": "강점 2 제목", "desc": "구체적 근거 기반 설명 1~2문장"}},
    {{"title": "강점 3 제목", "desc": "구체적 근거 기반 설명 1~2문장"}}
  ],
  "checklist": [
    {{"item": "대표키워드 · 검색 반영", "status": "정상 유지", "note": "등록된 키워드 기준 긍정 점검 내용"}},
    {{"item": "업체 소개 · 특장점 구성", "status": "정상 유지", "note": "소개글/특징 반영 상태"}},
    {{"item": "사진 · 시각 자료", "status": "우수", "note": "사진 수 및 구성 안내"}},
    {{"item": "네이버 예약 · 전화 동선", "status": "정상 유지", "note": "예약/안심번호 연결 상태"}},
    {{"item": "톡톡 · 고객 소통 채널", "status": "정상 유지", "note": "톡톡/문의 연결 상태"}},
    {{"item": "주변 키워드 노출 관리", "status": "확장 제안", "note": "현재 노출 및 추가 확장 방향"}}
  ],
  "keyword_comment": "키워드별 월간 검색량과 플레이스·예약 순위표를 보고 대표님께 드리는 긍정적 요약 코멘트 (2~3문장)",
  "next_actions": [
    {{"title": "다음 달 운영 포인트 1", "desc": "시즌·리뷰·키워드 등 부드러운 제안 1~2문장", "timing": "이번 달"}},
    {{"title": "다음 달 운영 포인트 2", "desc": "부드러운 제안 1~2문장", "timing": "다음 달"}},
    {{"title": "다음 달 운영 포인트 3", "desc": "부드러운 제안 1~2문장", "timing": "상시 관리"}}
  ],
  "kakao_message": "대표님께 리포트 이미지와 함께 카톡으로 바로 복사·전달할 수 있는 완성본 문안. 모바일 카톡에서 읽기 쉽게 문단을 나누고(빈 줄 1줄), [1. 인사 및 이번 달 핵심 요약] → [2. 현재 잘 유지되고 있는 점(수치·키워드 근거)] → [3. 보완 포인트 및 앞으로의 운영 방향(구체적 실행 계획 2~3가지)] → [4. 마무리 인사·서명] 순서로 작성할 것. 과장·이모티콘·느낌표 남발 금지, '숙소'라는 단어 대신 업체명/펜션/풀빌라/캠핑장 등 업종 표현 사용. 450~700자."
}}"""


def validate(obj: dict, facts: dict) -> tuple[dict, list[str]]:
    warns: list[str] = []
    if not isinstance(obj, dict):
        obj = {}
        warns.append("AI 응답 형식이 비어 있어 기본 점검 문안으로 채웠습니다.")

    p = facts.get("place") or {}
    name = p.get("name") or (facts.get("input") or {}).get("business_name") or "업체"
    # 다른 업체 결과가 섞였는지 먼저 본다(업체명이 명백히 다르면 ValueError).
    extra = [str(obj.get(k) or "") for k in ("headline", "keyword_comment", "kakao_message")]
    for h in (obj.get("highlights") or []):
        if isinstance(h, dict):
            extra += [str(h.get("title") or ""), str(h.get("desc") or "")]
    warns.extend(identity.check(obj, facts, extra_texts=extra))
    kws = p.get("keywords") or []
    kw_txt = ", ".join(kws[:5]) if kws else "핵심 특징 키워드"
    rv = to_int(p.get("review_visitor"))
    rb = to_int(p.get("review_blog_cafe") or p.get("review_blog"))
    ph = to_int(p.get("photo_total"))
    has_bk = bool((p.get("booking") or {}).get("exists") or (p.get("booking") or {}).get("url"))
    has_tk = bool(p.get("talktalk") or p.get("chatbot"))

    next_actions = obj.get("next_actions") if isinstance(obj.get("next_actions"), list) and obj["next_actions"] else [
        {"title": "시즌 맞춤 대표 사진 · 소식 갱신", "desc": "다가오는 계절 분위기에 맞춰 대표 사진 순서와 새소식을 가볍게 업데이트하면 클릭률 유지에 도움이 됩니다.", "timing": "이번 달"},
        {"title": "체험단 · 방문자 리뷰 흐름 유지", "desc": "최근 방문 후기가 꾸준히 쌓이도록 리뷰 안내를 이어가면 상위 노출 유지에 유리합니다.", "timing": "다음 달"},
        {"title": "세부 특징 키워드 노출 확대", "desc": "월간 검색량이 받쳐주는 세부 특징 키워드를 중심으로 순위 추적을 이어가겠습니다.", "timing": "상시 관리"},
    ]
    default_kakao = (
        f"안녕하세요, 대표님. 본질을 더하다 윤승일 팀장입니다.\n\n"
        f"{name} 플레이스 정기 관리 점검 결과와 함께 앞으로의 운영 방향 정리해 전달드립니다.\n\n"
        f"[현재 잘 유지되고 있는 부분]\n"
        f"- {kw_txt} 중심으로 기본 정보와 플레이스 세팅이 안정적으로 유지되고 있습니다.\n"
        f"- 방문자 리뷰 {rv}건, 블로그 리뷰 {rb}건, 등록 사진 {ph}장이 확보되어 있어 고객 신뢰 기반이 탄탄합니다.\n\n"
        f"[보완 포인트 및 앞으로의 방향]\n"
        f"- {next_actions[0]['title']}: {next_actions[0]['desc']}\n"
        f"- {next_actions[1]['title']}: {next_actions[1]['desc']}\n\n"
        f"함께 보내드리는 리포트 이미지에서 키워드별 검색량과 순위도 한눈에 확인하실 수 있습니다. "
        f"다음 달 운영에도 위 방향대로 꼼꼼히 반영해 두겠습니다. 보시고 의견 있으시면 편하게 말씀 주세요."
    )
    out = {
        "headline": str(obj.get("headline") or f"{name} 플레이스 기본 세팅과 노출이 안정적으로 유지되고 있습니다.")[:80],
        "status_badge": str(obj.get("status_badge") or "정기 관리 정상")[:24],
        "highlights": obj.get("highlights") if isinstance(obj.get("highlights"), list) and obj["highlights"] else [
            {"title": "기본 정보 및 키워드 세팅 유지", "desc": f"{kw_txt} 중심으로 플레이스 정보가 안정적으로 유지되고 있습니다."},
            {"title": "방문자·블로그 신뢰 지표", "desc": f"방문자 리뷰 {rv}건, 블로그 리뷰 {rb}건이 누적되어 고객 신뢰 기반이 갖춰져 있습니다."},
            {"title": "사진 및 예약 동선 확보", "desc": f"등록 사진 {ph}장과 {'네이버 예약' if has_bk else '전화 문의'} 동선이 연결되어 바로 문의·예약이 가능합니다."},
        ],
        "checklist": obj.get("checklist") if isinstance(obj.get("checklist"), list) and obj["checklist"] else [
            {"item": "대표키워드 · 검색 반영", "status": "정상 유지", "note": f"{kw_txt} 기준으로 검색 노출이 관리되고 있습니다."},
            {"item": "업체 소개 · 특장점 구성", "status": "정상 유지", "note": "방문 고객이 공간 특징을 빠르게 파악할 수 있도록 정리되어 있습니다."},
            {"item": "사진 · 시각 자료", "status": "우수" if ph >= 30 else "정상 유지", "note": f"총 {ph}장의 사진이 등록되어 시각적 신뢰도를 뒷받침합니다."},
            {"item": "네이버 예약 · 전화 동선", "status": "우수" if has_bk else "정상 유지", "note": "네이버 예약 및 전화 연결 동선이 정상 작동 중입니다." if has_bk else "안심번호 및 전화 문의 동선이 유지되고 있습니다."},
            {"item": "톡톡 · 고객 소통 채널", "status": "정상 유지" if has_tk else "확장 제안", "note": "네이버 톡톡 문의 창구가 연결되어 있습니다." if has_tk else "필요 시 톡톡 간편 문의를 추가로 열 수 있습니다."},
            {"item": "주변 키워드 노출 관리", "status": "정상 유지", "note": "지역·특징 조합 키워드 순위를 주기적으로 모니터링하고 있습니다."},
        ],
        "keyword_comment": str(obj.get("keyword_comment") or "주요 지역 및 특징 키워드별로 월간 검색량과 현재 노출 순위를 함께 점검했습니다. 유입이 꾸준한 키워드는 유지하고, 검색량 대비 추가 상승 여력이 있는 키워드는 다음 달 운영에 반영하겠습니다."),
        "next_actions": next_actions,
        "kakao_message": str(obj.get("kakao_message") or default_kakao),
    }
    return out, warns


def _copy_assets(facts: dict, outdir: Path) -> dict:
    shots = facts.get("screenshots") or {}
    if not shots:
        return {}
    adir = outdir / "assets"
    adir.mkdir(parents=True, exist_ok=True)
    mapping = {}
    for key, path in shots.items():
        p = Path(path)
        if not p.exists():
            continue
        dst = adir / f"{key}{p.suffix or '.jpg'}"
        try:
            shutil.copy2(p, dst)
            mapping[key] = f"assets/{dst.name}"
        except Exception:
            continue
    return mapping


def _status_badge(status: str) -> str:
    s = (status or "").strip()
    if "우수" in s:
        return '<span class="badge ok" style="background:#e6f7f2;color:#0f766e;border:1px solid #99f6e4;">🌟 우수</span>'
    if "제안" in s or "추가" in s:
        return '<span class="badge mid" style="background:#fef9c3;color:#854d0e;border:1px solid #fde047;">💡 확장 제안</span>'
    return '<span class="badge ok" style="background:#ecfdf5;color:#15803d;border:1px solid #bbf7d0;">✅ 정상 유지</span>'


def build_pages(facts: dict, report: dict, settings: dict) -> list[str]:
    p = facts.get("place") or {}
    name = p.get("name") or (facts.get("input") or {}).get("business_name") or "관리 업체"
    cat = p.get("category") or "숙박업"
    addr = p.get("road_address") or p.get("address") or ""
    rv = to_int(p.get("review_visitor"))
    rb = to_int(p.get("review_blog_cafe") or p.get("review_blog"))
    ph = to_int(p.get("photo_total"))
    kws = p.get("keywords") or []
    kw_txt = " · ".join(kws[:5]) if kws else "등록 키워드 확인 중"
    has_bk = bool((p.get("booking") or {}).get("exists") or (p.get("booking") or {}).get("url"))
    has_tk = bool(p.get("talktalk") or p.get("chatbot"))
    author = settings.get("REPORT_AUTHOR") or "(주)본질을 더하다 · 윤승일 팀장"
    phone = settings.get("REPORT_PHONE") or "010-3982-0609"
    d_ko = date_ko()
    fig = (facts.get("figure_files") or {}).get("home") or (facts.get("figure_files") or {}).get("place_main") or ""

    def footer(n: int) -> str:
        return (f'<div style="position:absolute;left:14mm;right:14mm;bottom:9mm;display:flex;justify-content:space-between;'
                f'font-size:7.6pt;color:#64748b;border-top:1px solid #e2e8f0;padding-top:2.2mm;">'
                f'<span>{template.esc(name)} · 정기 관리 점검 리포트</span>'
                f'<span>{n} / 4 · {template.esc(author)}</span></div>')

    # 1쪽 표지
    shot_html = (f'<div style="margin-top:4.5mm;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;max-height:76mm;text-align:center;background:#f8fafc;padding:2mm;">'
                 f'<img src="{template.esc(fig)}" style="max-width:100%;max-height:72mm;object-fit:contain;border-radius:6px;"></div>') if fig else ""
    p1 = f"""<div class="page">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <span style="display:inline-block;padding:1.4mm 3.4mm;border-radius:999px;font-size:8.5pt;font-weight:700;background:#ecfdf5;color:#15803d;border:1px solid #bbf7d0;">✅ {template.esc(report['status_badge'])}</span>
    <span style="font-size:8.5pt;color:#64748b;">{template.esc(d_ko)} 점검</span>
  </div>
  <h1 style="margin:5mm 0 0;font-size:21pt;line-height:1.25;color:#0f172a;">{template.esc(name)}<br><span style="color:#0f766e;">정기 관리 점검 리포트</span></h1>
  <p class="lead" style="margin-top:2.5mm;color:#475569;">{template.esc(cat)} · {template.esc(addr)}</p>
  <div style="margin-top:4.5mm;padding:4mm 4.5mm;border-radius:10px;background:#f0fdf4;border:1px solid #bbf7d0;">
    <div style="font-size:8.3pt;font-weight:700;color:#15803d;margin-bottom:1mm;">이번 달 관리 총평</div>
    <div style="font-size:11pt;font-weight:700;color:#0f172a;line-height:1.45;">{template.rich(report['headline'])}</div>
  </div>
  <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:3mm;margin-top:4.5mm;">
    <div style="padding:3.2mm 3.5mm;border-radius:9px;background:#ffffff;border:1px solid #e2e8f0;"><div style="font-size:7.8pt;color:#64748b;font-weight:600;">방문자 리뷰</div><div style="font-size:14pt;font-weight:800;color:#0f172a;margin:1mm 0;">{fmt_int(rv)}건</div><div style="font-size:7.3pt;color:#64748b;">고객 실방문 후기</div></div>
    <div style="padding:3.2mm 3.5mm;border-radius:9px;background:#ffffff;border:1px solid #e2e8f0;"><div style="font-size:7.8pt;color:#64748b;font-weight:600;">블로그 리뷰</div><div style="font-size:14pt;font-weight:800;color:#0f172a;margin:1mm 0;">{fmt_int(rb)}건</div><div style="font-size:7.3pt;color:#64748b;">검색 콘텐츠 축적</div></div>
    <div style="padding:3.2mm 3.5mm;border-radius:9px;background:#ffffff;border:1px solid #e2e8f0;"><div style="font-size:7.8pt;color:#64748b;font-weight:600;">등록 사진</div><div style="font-size:14pt;font-weight:800;color:#0f172a;margin:1mm 0;">{fmt_int(ph)}장</div><div style="font-size:7.3pt;color:#64748b;">플레이스 시각 자료</div></div>
    <div style="padding:3.2mm 3.5mm;border-radius:9px;background:#ffffff;border:1px solid #e2e8f0;"><div style="font-size:7.8pt;color:#64748b;font-weight:600;">예약 · 톡톡</div><div style="font-size:12.5pt;font-weight:800;color:#0f766e;margin:1.2mm 0;">{'예약 연결' if has_bk else '전화 문의'} / {'톡톡 ON' if has_tk else '선택'}</div><div style="font-size:7.3pt;color:#64748b;">고객 문의 동선</div></div>
  </div>
  <div style="margin-top:3.8mm;padding:3mm 4mm;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;font-size:8.6pt;color:#1e293b;">
    <b>현재 대표키워드</b> · {template.esc(kw_txt)}
  </div>
  {shot_html}
  {footer(1)}
</div>"""

    # 2쪽 세팅·운영 점검
    chk_rows = ""
    for c in (report.get("checklist") or [])[:7]:
        chk_rows += (
            f"<tr><td style=\"width:38mm;font-weight:700;\">{template.esc(c.get('item',''))}</td>"
            f"<td style=\"width:24mm;text-align:center;\">{_status_badge(c.get('status',''))}</td>"
            f"<td>{template.rich(c.get('note',''))}</td></tr>"
        )
    p2 = f"""<div class="page">
  <div class="sechead"><span class="secnum" style="background:#0f766e;">2</span><h2>플레이스 세팅 · 운영 점검 현황</h2></div>
  <p class="lead">현재 계약 기준으로 관리 중인 핵심 항목들이 정상적으로 유지되고 있는지 점검했습니다.</p>
  <table class="grid" style="margin-top:3.5mm;font-size:8.7pt;">
    <thead><tr><th>점검 항목</th><th style="text-align:center;">상태</th><th>세부 점검 내용</th></tr></thead>
    <tbody>{chk_rows}</tbody>
  </table>
  {footer(2)}
</div>"""

    # 3쪽 키워드 노출 · 월간 검색량
    exp = ((facts.get("competitors") or {}).get("area_exposure") or [])
    kw_rows = ""
    for e in exp[:14]:
        kw = template.esc(e.get("keyword") or "")
        vol = e.get("monthly_volume") or 0
        vol_t = f"{fmt_int(vol)}건" if vol else "-"
        rk = e.get("rank")
        rk_t = f"<b style='color:#0f766e'>{rk}위</b>" if rk and rk <= 20 else (f"<b>{rk}위</b>" if rk else "<span class='muted'>-</span>")
        brk = e.get("booking_rank")
        if not has_bk:
            brk_t = "<span class='muted'>미사용</span>"
        elif brk:
            brk_t = f"<b style='color:#0f766e'>{brk}위</b>" if brk <= 20 else f"<b>{brk}위</b>"
        else:
            brk_t = "<span class='muted'>순위권 밖</span>"
        kw_rows += f"<tr><td class='b'>{kw}</td><td>{vol_t}</td><td>{rk_t}</td><td>{brk_t}</td></tr>"
    if not kw_rows:
        kw_rows = "<tr><td colspan='4' class='muted'>수집된 키워드 순위 데이터가 아직 없습니다. 순위 추적 탭에서 키워드를 추가하면 함께 반영됩니다.</td></tr>"
    # 실시간 예약(네이버 예약) 사용 여부에 따라 3쪽 안내를 바꿔 쓴다.
    bk_box = ""
    bk_note = ""
    if has_bk:
        ranked = [e for e in exp if e.get("booking_rank")]
        if ranked:
            best = min(ranked, key=lambda e: e.get("booking_rank") or 9999)
            bk_note = (f"실시간 예약 탭에서는 '{best.get('keyword') or ''}' 기준 "
                       f"{best.get('booking_rank')}위에 노출되고 있습니다.")
        else:
            bk_note = "실시간 예약 탭 노출은 아직 순위권 밖입니다. 객실·요금 정보를 채우면 함께 올라갈 수 있습니다."
    else:
        bk_box = ('<div style="margin-top:3mm;padding:3mm 4mm;border-radius:9px;background:#fffbeb;'
                  'border:1px solid #fde68a;font-size:8.6pt;line-height:1.5;color:#92400e;font-weight:600;">'
                  '💡 네이버 예약(실시간 예약) 미사용 — 연결 시 실시간 예약 탭 노출로 유입·전환 확대를 권장합니다.</div>')
    comment = report.get("keyword_comment", "")
    if bk_note:
        comment = (comment + " " + bk_note).strip() if comment else bk_note
    p3 = f"""<div class="page">
  <div class="sechead"><span class="secnum" style="background:#0f766e;">3</span><h2>키워드별 월간 검색량 · 노출 순위</h2></div>
  <p class="lead">지역과 업체 특징을 조합한 주요 검색어에서 현재 노출 위치와 검색 수요를 확인했습니다.</p>
  {bk_box}
  <table class="grid" style="margin-top:3mm;">
    <thead><tr><th>검색 키워드</th><th>월간 검색량</th><th>플레이스 순위</th><th>실시간예약 순위</th></tr></thead>
    <tbody>{kw_rows}</tbody>
  </table>
  <div style="margin-top:4mm;padding:3.8mm 4.2mm;border-radius:10px;background:#f0fdf4;border:1px solid #bbf7d0;">
    <div style="font-size:8.8pt;font-weight:700;color:#15803d;margin-bottom:1.2mm;">노출 흐름 코멘트</div>
    <div style="font-size:8.8pt;line-height:1.55;color:#1e293b;">{template.rich(comment)}</div>
  </div>
  {footer(3)}
</div>"""

    # 4쪽 강점 · 다음 달 운영 제안
    hi_html = ""
    for i, h in enumerate((report.get("highlights") or [])[:3], 1):
        hi_html += f"""
  <div style="padding:3.2mm 3.8mm;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;margin-bottom:2.4mm;">
    <div style="font-size:9.3pt;font-weight:700;color:#0f766e;">✓ {i}. {template.esc(h.get('title',''))}</div>
    <div style="font-size:8.5pt;color:#334155;margin-top:1mm;line-height:1.5;">{template.rich(h.get('desc',''))}</div>
  </div>"""
    na_html = ""
    for a in (report.get("next_actions") or [])[:3]:
        na_html += f"""
  <div class="check" style="margin-bottom:2.2mm;">
    <span class="box" style="border-color:#0f766e;"></span>
    <div class="body"><div class="t">{template.rich(a.get('title',''))}</div><div class="d">{template.rich(a.get('desc',''))}</div></div>
    <div class="time" style="color:#0f766e;">{template.esc(a.get('timing','다음 달'))}</div>
  </div>"""
    p4 = f"""<div class="page">
  <div class="sechead"><span class="secnum" style="background:#0f766e;">4</span><h2>이번 달 강점 · 다음 달 운영 제안</h2></div>
  <div style="font-size:9.8pt;font-weight:700;margin:2.5mm 0 2mm;color:#0f172a;">현재 잘 잡혀 있는 강점</div>
  {hi_html}
  <div style="font-size:9.8pt;font-weight:700;margin:4mm 0 2mm;color:#0f172a;">다음 달 추가 운영 포인트</div>
  {na_html}
  <div class="closing" style="margin-top:5mm;">
    <div class="t">지속적인 관리로 유입과 예약 전환을 함께 챙기겠습니다</div>
    <div class="d">점검일 기준 수치이며, 계절·트렌드 변화에 맞춰 다음 달 관리에도 계속 반영하겠습니다.<br>{template.esc(author)} · {template.esc(phone)}</div>
  </div>
  {footer(4)}
</div>"""

    return [p1, p2, p3, p4]


def generate(facts: dict, report: dict, settings: dict, log=print) -> dict:
    name = (facts.get("place") or {}).get("name") or (facts.get("input") or {}).get("business_name") or "관리업체"
    fname = safe_filename(name)
    outdir = config.OUTPUT / f"{fname}_관리"
    outdir.mkdir(parents=True, exist_ok=True)

    log("관리 리포트 자산 준비")
    facts = dict(facts)
    facts["figure_files"] = _copy_assets(facts, outdir)
    fonts_dst = outdir / "fonts"
    fonts_dst.mkdir(exist_ok=True)
    for f in config.FONTS.glob("*.woff2"):
        if not (fonts_dst / f.name).exists():
            shutil.copy2(f, fonts_dst / f.name)

    pages = build_pages(facts, report, settings)
    doc = template.build_document(pages, f"{name} 정기 관리 점검 리포트")
    html_path = outdir / "report.html"
    html_path.write_text(doc, encoding="utf-8")

    single_paths = []
    for i, page in enumerate(pages, 1):
        p = outdir / f"_page_{i}.html"
        p.write_text(template.build_single(page, f"{name} {i}쪽"), encoding="utf-8")
        single_paths.append(p)

    pdf_path = config.OUTPUT / f"{fname}_관리리포트.pdf"
    png_paths = [outdir / f"{CARE_PAGE_NAMES[i]}.png" for i in range(len(pages))]
    log("PDF·이미지 생성 중 (Edge/Chrome 사용)")
    result = browser.render(html_path, pdf_path, png_paths, log=log, page_html_paths=single_paths)
    for p in single_paths:
        try:
            p.unlink()
        except Exception:
            pass

    if not result["pdf"]:
        log("PDF를 만들지 못했습니다. Edge/Chrome 설치 상태를 확인해 주세요.")
    log(f"PDF {'완료' if result['pdf'] else '실패'} · 이미지 {len(result['pngs'])}장")

    meta = {
        "kind": "care",
        "name": name,
        "folder": str(outdir),
        "pdf": str(pdf_path) if result["pdf"] else "",
        "pdf_name": pdf_path.name,
        "images": [str(p) for p in png_paths if p.exists()],
        "image_folder": str(outdir),
        "html": str(html_path),
        "kakao_message": report.get("kakao_message") or "",
        "render_mode": result["mode"],
        "errors": result["errors"],
        "generated_at": now().isoformat(),
        "date": date_short(),
    }
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def recent_reports(limit: int = 12) -> list[dict]:
    items = []
    if not config.OUTPUT.exists():
        return items
    for d in config.OUTPUT.iterdir():
        if not d.is_dir() or not d.name.endswith("_관리"):
            continue
        mp = d / "meta.json"
        if mp.exists():
            try:
                m = json.loads(mp.read_text(encoding="utf-8"))
                m.setdefault("folder", str(d))
                items.append(m)
                continue
            except Exception:
                pass
        pngs = sorted(str(x) for x in d.glob("*.png"))
        if pngs:
            items.append({
                "kind": "care",
                "name": d.name[:-3],
                "folder": str(d),
                "images": pngs,
                "generated_at": "",
            })
    items.sort(key=lambda x: x.get("generated_at") or "", reverse=True)
    return items[:limit]
