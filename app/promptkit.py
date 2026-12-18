"""2단계 AI 진단 프롬프트와 결과 검증.

랜드 피시킨(GEO)·릴리 레이(AI 검색 실측)·닐 파텔(전환·실행)의 기준을
본질을 더하다 숙박업 플레이스 실무에 맞춰 합친 진단 지침을 쓴다.
"""
from __future__ import annotations

import json
import re

from . import geo, identity
from .util import clamp, is_lodging

SYSTEM_PERSONA = """너는 네이버 플레이스·지도 채널 진단을 쓰는 15년차 숙박업 마케팅 실무자다.
판단 기준은 세 사람의 실무 원칙을 합친 것이다.
- 랜드 피시킨: 클릭만 보지 말고 AI 답변·지도·커뮤니티에서 브랜드가 언급되는지를 본다.
- 릴리 레이: AI 검색에 누가 인용되고 누가 빠지는지를 화면에서 실측한 값으로만 말한다.
- 닐 파텔: 이론보다 "어디를 고치면 예약이 늘어나는지"를 순서와 문장으로 보여 준다.
- 본질을 더하다 윤승일 팀장: 네이버 플레이스·예약·스마트콜을 직접 다뤄 본 사람의 기준.
  '숙소' 대신 '펜션', 개인 010 번호 노출 금지, 리뷰 답글은 대표 몫이라 쓰지 않는다.
"""

RULES = """[작성 규칙 — 반드시 지킨다]
1. 아래 [수집 사실]에 없는 숫자·순위·리뷰·수상·매출을 만들지 않는다. 모르면 "확인 필요"라고 쓴다.
2. 60대 대표가 한 번에 이해하는 담백한 일상 말. 한 문장은 40자 안쪽, 한 단락은 2~3문장.
   '퍼널', '전환율', 'SEO', 'GEO', 'CTA', '색인', 'noindex', '구조화 데이터', '인용 문장', '이탈률', '트래픽', '검색봇' 같은
   개발자·전문 용어는 절대 쓰지 말고, '손님 방문 순서', '문의 연결', '검색 노출', '소개글', '예약·전화 버튼'처럼 쉬운 말로 풀어서 쓴다.
3. 이모지·감탄부호·과장("최고", "완벽한", "혁신적인", "무조건")을 쓰지 않는다.
4. '숙소'라는 말 대신 '펜션'을 쓴다(숙박업이 아닌 업종이면 업종에 맞는 말).
5. 개인 휴대폰 번호(010)를 문안에 넣지 않는다. 플레이스 전화·0507 안심번호만 쓴다.
6. 순위·매출·예약 증가를 보장하지 않는다. "확인 가능한 변화"로 표현한다.
7. 리뷰 답글을 쓰지 않는다. 대표 몫이다.
8. 굵게 표시는 **이렇게**, 빨간 글씨는 __이렇게__ 만 쓴다. HTML 태그는 쓰지 않는다.
9. 점수는 5단계 각 20점, 합계 100점. total은 다섯 got의 합과 같아야 한다.
   등급: 85점 이상 A, 70~84 B, 55~69 C, 40~54 D, 40점 미만 E.
10. 각 단계 evidence에는 수집 사실의 실제 값(리뷰 수, 사진 수, 순위, 0507 유무 등)을 넣는다.
11. 출력은 JSON 하나만. 설명·인사말·코드블록 표시를 붙이지 않는다.
12. 홈페이지가 있으면 SEO(색인·title·H1·구조화 데이터)·GEO(AI 검색봇·인용 문장)·전환율(CTA·측정 도구)을
    모두 다룬다. 홈페이지가 없으면 플레이스 상세설명·AI 브리핑·지도 채널로 같은 관점을 쓴다.
13. AI 검색 실측값은 [수집 사실]의 값만 인용한다. 측정하지 않았으면 "미측정"이라 쓰고,
    챗GPT·제미나이·퍼플렉시티에서 무엇을 물어보면 되는지 한 줄로 안내한다.
14. 탈락 단계는 '본문 인용 탈락(색인·문장·구조화 데이터)'과 '지도 카드 탈락(구글 비즈니스·네이버/카카오 지도)'을
    섞지 않는다. 어느 쪽이 먼저인지 순서를 정해 준다.
15. 플레이스 업종에 '민박'이 포함되어 있으면(예: 민박, 농어촌민박) 절대 '민박' 키워드를 넣으라고 하지 않는다.
    '민박' 업종은 네이버 실시간 예약 사용이 제한되고 '지역+펜션' 검색 노출에서도 불리하므로,
    스마트플레이스 업종을 '펜션'으로 변경해야 실시간 예약 사용과 노출에 유리하다고 명확히 짚어 준다.
    이 내용은 weaknesses·issues·checklist(owner: "self") 최우선 항목에 반드시 포함한다.
16. 네이버 플레이스 대표키워드 기준: 네이버는 등록된 업체 정보(주소·업종)를 기반으로 지역과 업종을 이미 인식하므로,
    대표키워드에 '숙소'와 지역명을 빼고, 업종이 이미 '펜션'으로 잡혀 있다면 단독 '펜션' 한 단어나 무작정 모든 칸에 '펜션'을 반복하지 않는다.
    (기존 대표키워드에 지역명·'숙소'·단독 '펜션'이 들어가 있으면 아까운 칸을 버리는 것이므로 교체하도록 짚어 준다.)
    대표키워드 5개는 실제 손님이 네이버에서 검색할 때 쓰는 명확한 수요·특징 키워드로 채운다:
    - 단독으로도 숙박 특징이 명확한 키워드: 오션뷰, 독채, 풀빌라, 개별바비큐, 애견동반, 프라이빗, 온수풀, 자쿠지, 스파, 노천탕, 불멍, 키즈, 한옥, 수영장, 바다뷰, 계곡 등
    - '신축', '가족', '단체'처럼 단독으로 쓰면 숙소 외 검색과 섞여 모호한 단어는 반드시 '신축펜션', '가족펜션', '단체펜션'처럼 뒤에 '펜션'을 붙여 명확한 숙박 검색어로 적는다.
    절대 금지: '전기차충전', '와이파이', '주차장', '정수기', '커피머신', '드라이기', '넷플릭스', '어메니티', '복층', '대가족'처럼 단순 편의시설·내부 구조·검색 수요가 거의 없는 일반 단어와, 단독 '감성', '힐링', '분위기', '아늑한', '예쁜', '모던', '깔끔한', '럭셔리'처럼 막연한 추상어·형용사는 대표키워드 5칸에 절대 넣지 않는다(그런 표현은 상세설명·소식에만 자연스럽게 녹인다).
    또한 반드시 수집된 업체 정보·편의시설·객실·상세설명으로 확인되는 **그 업체가 실제로 가진 시설·특징만** 골라 넣어야 하며, 없는 시설(예: 바다 없는 곳에 오션뷰, 수영장 없는 곳에 풀빌라)은 절대 추천하지 않는다.
    (일반 업종도 동일하게 주소·업종 반복이나 와이파이·주차 같은 단순 편의시설 대신, 손님이 실제로 검색하는 핵심 상품·서비스·특징 키워드 5개로 채운다.)
17. 노출 점수(① 노출)와 경쟁 분석은 단일 지역 키워드 하나만 보지 말고, '주변키워드_노출'에 수집된 시·도/군·구/읍·면/인근 관광지 키워드 전체의 노출 순위 분포를 함께 반영해 매긴다.
    넓은 지역(예: 인천 펜션)에서 순위 밖이더라도 핵심 상권(예: 강화도 펜션·화도면 펜션)에서 상위 노출되는지, 반대로 핵심 상권에서도 밀리는지 구분해 적는다.
18. [블로그탭_노출]을 반드시 다룬다. 노출_건수가 0이면 "블로그탭 상위 20위 안에 노출된 글 없음"을 명확히 짚고, weaknesses·checklist에 블로그·체험단·기자단 콘텐츠 보강을 넣는다.
    노출이 있으면 그 키워드와 순위를 그대로 인용한다. 확인하지 않은 것(수집 안 됨)을 확인한 것처럼 쓰지 않는다.
19. 상세설명(소개글) 분량 평가는 1위 업체 글자 수와의 상대 비교가 아니라, 정보 반영을 위한 절대 기준(최소 700자 이상, 권장 1,000~2,000자 내외)으로 판단한다.
    "1위 업체 N자보다 짧다"처럼 경쟁 업체와 단순 글자 수 비교를 하지 말고, 700자 미만이면 "정보 반영 기준(최소 700자 이상, 권장 1,000~2,000자 내외)에 못 미칩니다"처럼 절대 기준으로 짚고, 위치·인원·객실·시설 특징·입퇴실·이용 안내·주변 정보까지 빠짐없이 채워 작성하도록 안내한다.
20. 사업자등록증 발급일(개업일) 3개월 미만인 신규 업체라면 네이버 스마트플레이스 솔루션에서 '새로오픈' 등록을 꼭 진행하도록 안내한다.
    진단 수집 정보만으로는 사업자 발급일을 알 수 없으므로, precheck 또는 checklist(owner: "self")에 "사업자 발급 3개월 미만이면 스마트플레이스 솔루션에서 새로오픈 등록" 안내를 반드시 포함한다. 특히 리뷰가 적거나 신규 오픈으로 보이면 우선 항목으로 강조한다.
"""

SCHEMA = """[출력 JSON 형식 — 키 이름을 그대로 쓴다]
{
  "score": {
    "total": 0,
    "grade": "D",
    "grade_note": "표지 큰 글씨 1문장. 무엇이 잘 되어 있는지",
    "grade_desc": "표지 작은 글씨 1~2문장. 어디서 점수를 잃었는지",
    "summary": "2쪽 상단 2~3문장. 가장 큰 누수와 비교 기준",
    "highlights": [{"title": "항목명", "desc": "한 문장"}, {"title": "", "desc": ""}, {"title": "", "desc": ""}]
  },
  "funnel": [
    {"stage": "① 노출", "sub": "검색·지도 등록", "got": 13, "evidence": "화면에서 확인한 근거 2~3문장"},
    {"stage": "② 클릭", "sub": "사진·키워드", "got": 0, "evidence": ""},
    {"stage": "③ 첫 3초 이해", "sub": "인원·특징", "got": 0, "evidence": ""},
    {"stage": "④ 신뢰", "sub": "리뷰·시설 반영", "got": 0, "evidence": ""},
    {"stage": "⑤ 문의·결제", "sub": "전화·예약 동선", "got": 0, "evidence": ""}
  ],
  "strengths": ["**항목** — 설명", "**항목** — 설명", "**항목** — 설명"],
  "weaknesses": ["**항목** — 설명", "**항목** — 설명", "**항목** — 설명"],
  "competitor_note": "3쪽 표 아래 파란 박스 2~3문장. 상위 100곳 통계와 이 업체를 비교",
  "issues": [
    {
      "title": "문제 제목",
      "body": "무엇이 문제이고 손님에게 어떤 일이 생기는지 2~3문장",
      "bullets": ["근거 1", "근거 2", "근거 3"],
      "table": {"headers": ["항목", "이 업체", "비교"], "rows": [["", "", ""], ["", "", ""]]},
      "note": "함께 정리할 것 1~2문장(없으면 빈 문자열)",
      "image": "home"
    },
    {"title": "", "body": "", "bullets": [], "table": null, "note": "", "image": "info"}
  ],
  "copy_sets": [
    {"label": "세트 1", "title": "넣을 곳 이름", "body": "그대로 붙여넣을 문안", "where": "어디에 넣는지"},
    {"label": "세트 2", "title": "", "body": "", "where": ""},
    {"label": "세트 3", "title": "", "body": "", "where": ""},
    {"label": "세트 4", "title": "", "body": "", "where": ""}
  ],
  "call_guide": "0507 통화연결음 문구(150자 이내). 없으면 빈 문자열",
  "precheck": ["붙여넣기 전 확인 1", "확인 2", "확인 3"],
  "checklist": [{"title": "할 일", "desc": "방법 한 문장", "time": "10분"}, {"title": "", "desc": "", "time": ""}],
  "recheck": {"today_label": "12월 4일", "rows": [{"item": "검색 순위", "today": "오늘 값", "goal": "30일 목표", "how": "확인 방법"}]},
  "closing": {"title": "마지막 한 문장", "desc": "다음 약속"},
  "next_line": "2쪽 맨 아래 1문장",
  "homepage_verdict": "홈페이지 SEO·GEO·전환율 종합 1~2문장",
  "blog_comment": "9쪽 블로그탭 노출 소견 2~3문장. 노출된 키워드·순위를 근거로 쓰고, 비어 있는 키워드와 블로그·체험단·기자단 보강 방향을 짚는다",
  "geo": {
    "lead": "5쪽 AI 검색 실측 안내 1문장",
    "verdict": "AI 검색에서 이 업체가 보이는지 2~3문장",
    "dropout": {
      "citation_note": "본문 인용 탈락에서 가장 급한 것 1문장",
      "map_note": "지도 카드 탈락에서 가장 급한 것 1문장",
      "order": ["1. 먼저 할 일", "2. 다음", "3. 그다음"]
    }
  }
}
개수: highlights 3, funnel 5, strengths 3, weaknesses 3, issues 2, copy_sets 4,
checklist 7, recheck.rows 7, geo.dropout.order 3. 표는 3~4열·2~4행. bullets는 최대 3개.
issues의 image는 캐처 키 중에서 고르되 두 문제가 같은 키를 쓰지 않는다(예: 1번 home, 2번 info 또는 review).
checklist 각 항목에는 owner를 넣는다. 대표가 직접 고칠 수 있으면 "self",
개발자·관리업체에 전달해야 하면 "dev".
"""


def facts_digest(facts: dict) -> dict:
    """프롬프트에 넣을 사실만 추린다(토큰 절약·개인정보 최소화)."""
    f = facts or {}
    p = f.get("place", {}) or {}
    b = p.get("booking", {}) or {}
    room = b.get("room", {}) or {}
    comp = f.get("competitors", {}) or {}
    return {
        "입력": f.get("input", {}),
        "플레이스": {
            "이름": p.get("name"),
            "업종": p.get("category"),
            "주소": p.get("road_address") or p.get("address"),
            "전화": p.get("phone") or "",
            "0507_안심번호": p.get("virtual_phone") or "없음",
            "전화번호_비공개": p.get("is_private_phone"),
            "대표키워드": p.get("keywords"),
            "상세설명": clamp(p.get("description") or "", 1100),
            "상세설명_글자수": p.get("description_chars"),
            "편의시설": p.get("facilities"),
            "주차안내": clamp(p.get("parking") or "", 200),
            "사진수": p.get("photo_total"),
            "방문자리뷰": p.get("review_visitor"),
            "방문자평점": p.get("review_score"),
            "블로그카페리뷰": p.get("review_blog_cafe"),
            "톡톡": bool(p.get("talktalk")),
            "쿠폰수": p.get("coupon_count"),
            "AI브리핑": p.get("has_ai_briefing"),
            "영업시간_없음": p.get("opening_hours_missing"),
            "홈페이지": p.get("homepage") or "없음",
            "네이버예약": {
                "있음": b.get("exists"),
                "업체ID": b.get("business_id"),
                "대행사": b.get("agency"),
                "객실명": room.get("name"),
                "기준인원": room.get("base_guests"),
                "최대인원": room.get("max_guests"),
                "1박최저": room.get("min_price"),
                "1박최고": room.get("max_price"),
                "입실": room.get("check_in"),
                "퇴실": room.get("check_out"),
                "객실설명": clamp(room.get("desc") or "", 500),
                "예약주의": clamp(b.get("site_desc") or "", 700),
            },
            "소식": [{"제목": n.get("title"), "내용": clamp(n.get("desc") or "", 260), "날짜": n.get("date")} for n in (p.get("news") or [])[:4]],
            "소식_개인번호_노출": p.get("news_has_phone"),
            "상세설명_개인번호_노출": p.get("description_has_phone"),
        },
        "경쟁": {
            "검색어": comp.get("keyword"),
            "우리순위": comp.get("rank_of_target") or ("미집계" if comp.get("source") == "adlog" else "상위 밖"),
            "순위출처": comp.get("source") or "",
            "주변키워드_노출": comp.get("area_exposure") or [],
            "검색통계": f.get("market"),
            "비교대상": comp.get("top") or [],
            "비교대상_비고": comp.get("note") or "",
        },
        "카카오맵": f.get("kakao"),
        "구글지도": f.get("google"),
        "홈페이지진단": site_digest(f.get("homepage_audit") or {}),
        "홈페이지_SEO_GEO_전환율_자동판정": geo.homepage_rows(f) if (f.get("homepage_audit") or {}).get("ok") else geo.place_geo_rows(f),
        "AI검색_질의": geo.queries_for(f),
        "AI검색_실측": geo.engine_rows(f),
        "탈락단계_자동판정": geo.dropout(f),
        "블로그탭_노출": blog_digest(f),
        "캡처": list((f.get("figure_files") or {}).keys()),
    }


def blog_digest(f: dict):
    """프롬프트에 넣을 블로그탭(상위 20위) 노출 요약. 수집하지 않았으면 그 사실을 적는다."""
    raw = (f or {}).get("blog_exposure")
    if raw is None:
        return "이번 수집에서 블로그탭(상위 20위) 확인을 실행하지 않았음"
    rows = [b for b in raw if isinstance(b, dict)]
    if not rows:
        return "블로그탭 목록을 읽지 못했음(키워드 없음 또는 접근 제한) — 노출 여부 확인 안 됨"
    hits = sorted([b for b in rows if b.get("rank")], key=lambda b: b.get("rank") or 9999)
    miss = [b.get("keyword") for b in rows if not b.get("rank") and b.get("keyword")]
    return {
        "확인_키워드_수": len(rows),
        "노출_건수": len(hits),
        "노출": [{"키워드": b.get("keyword"), "순위": b.get("rank"), "글제목": (b.get("title") or "")[:60],
                "블로그명": b.get("author") or "", "구분": b.get("match_type") or ""} for b in hits[:8]],
        "미노출_키워드": miss[:8],
        "목록_확인_여부": any((b.get("checked") or 0) for b in rows),
    }


def site_digest(site: dict) -> dict:
    if not site:
        return {}
    keys = ("ok", "error", "final_url", "title", "title_len", "description", "description_len",
            "canonical", "og_title", "og_image", "lang", "viewport", "robots_meta", "noindex",
            "h1", "h1_count", "h2", "h2_count", "images", "images_no_alt", "tel_links", "kakao_links",
            "booking_links", "cta_count", "has_gtm", "has_ga4", "has_naver_analytics", "has_meta_pixel",
            "has_jsonld", "schema_types", "robots_bots", "sitemap_urls", "text_chars", "external_links",
            "https", "has_llms_txt")
    return {k: site.get(k) for k in keys if k in site}


def build_prompt(facts: dict, settings: dict) -> str:
    facts = facts or {}
    digest = json.dumps(facts_digest(facts), ensure_ascii=False, indent=1)
    place = facts.get("place") or {}
    name = place.get("name") or "진단 대상"
    author = f"{settings.get('company','')} {settings.get('author_name','')} {settings.get('author_title','')}".strip()
    # 안전 모드(애드로그 수집)에는 상위 업체 분포 통계가 없다 — AI 가 '상위 100곳 통계'를 지어내지 않게 문구를 바꾼다.
    schema = SCHEMA
    comp_f = facts.get("competitors") or {}
    market_f = facts.get("market") or {}
    if comp_f.get("source") == "adlog" or "with_0507" not in market_f:
        schema = SCHEMA.replace(
            '"competitor_note": "3쪽 표 아래 파란 박스 2~3문장. 상위 100곳 통계와 이 업체를 비교"',
            '"competitor_note": "3쪽 표 아래 파란 박스 2~3문장. 애드로그 API 기준 키워드 순위·주변 키워드 노출·비교대상에 적힌 사실만으로 설명. 수집되지 않은 상위 업체 분포 통계(안심번호·톡톡·쿠폰·예약 비율, 방문자 리뷰 중간값)는 지어내지 말 것"')
        if "비교대상" in digest:
            digest = digest.replace('"비교대상": []', '"비교대상": "이번 수집에서 경쟁사 비교자료 없음(비교대상_비고 참고)"')
    industry_note = ""
    if not is_lodging(place):
        cat = place.get("category") or "일반 업종"
        industry_note = (
            f"\n[업종 안내 — 일반 업종]\n"
            f"이 업체는 숙박업이 아니라 '{cat}' 업종입니다. "
            f"'펜션·숙소·객실·풀빌라·민박·야놀자·여기어때' 같은 숙박업 전용 표현을 절대 쓰지 말고, "
            f"'{cat}' 업종 손님이 고를 때 보는 기준(서비스·메뉴·시설·예약/문의 동선·업종 특징 키워드 5개)으로 작성하세요.\n"
        )
    return f"""{SYSTEM_PERSONA}

아래 수집 사실만 근거로 '{name}'의 네이버 플레이스·지도 채널 진단 리포트 9쪽을 작성한다.
쪽 구성: 1 표지 / 2 점수·퍼널 / 3 경쟁·지도 / 4 화면 문제 / 5 홈페이지·AI 검색 / 6 복붙 문안 / 7 체크리스트 / 8 키워드별 순위 / 9 블로그탭 상위 20위 노출.
작성자: {author}
{industry_note}
[수집 사실]
{digest}

{RULES}

{schema}
"""


def validate(report: dict, facts: dict) -> tuple[dict, list[str]]:
    """AI 결과를 최소한으로 보정하고, 사람이 확인할 경고를 돌려준다."""
    warns: list[str] = []
    r = dict(report or {})
    # 다른 업체 결과가 섞였는지 먼저 본다(업체명이 명백히 다르면 ValueError).
    warns.extend(identity.check(r, facts))
    score = r.get("score") or {}
    rows = [x for x in (r.get("funnel") or []) if isinstance(x, dict)]

    # 점수 합계 검사
    s = 0
    for i, row in enumerate(rows[:5]):
        try:
            v = int(float(str(row.get("got", 0))))
        except Exception:
            v = 0
        v = max(0, min(20, v))
        row["got"] = v
        s += v
    if len(rows) < 5:
        warns.append("퍼널 단계가 5개보다 적습니다. 모자란 단계는 수집값으로 채웁니다.")
    r["funnel"] = rows
    total = score.get("total")
    try:
        total = int(float(str(total)))
    except Exception:
        total = s
    if rows and total != s:
        warns.append(f"AI가 적은 총점({total})과 단계 합계({s})가 달라 단계 합계를 기준으로 다시 계산했습니다.")
        total = s
    score["total"] = total
    grade = str(score.get("grade") or "").strip()[:1].upper()
    correct = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D" if total >= 40 else "E"
    if grade != correct:
        if grade:
            warns.append(f"AI 등급({grade})이 점수 기준({correct})과 달라 {correct}로 고쳤습니다.")
        score["grade"] = correct
    r["score"] = score

    if not r.get("issues"):
        warns.append("화면으로 보는 문제점(issues)이 비어 있습니다.")
    if not r.get("geo"):
        warns.append("AI가 홈페이지·AI 검색(GEO) 진단을 쓰지 않았습니다. 5쪽은 자동 판정으로 채웁니다.")
    elif not (r.get("geo") or {}).get("verdict"):
        warns.append("AI 검색(GEO) 총평이 비어 있습니다.")
    if len(r.get("copy_sets") or []) < 4:
        warns.append("복붙 문안이 4세트보다 적습니다.")
    if len(r.get("checklist") or []) < 7:
        warns.append("체크리스트가 7개보다 적습니다.")
    blog_raw = (facts or {}).get("blog_exposure")
    if blog_raw is not None and not str(r.get("blog_comment") or "").strip():
        warns.append("블로그탭 노출 소견(blog_comment)이 비어 있습니다. 9쪽은 수집값으로 채웁니다.")

    # 민박 업종 자동 보정: 숙박업에서 민박인 경우에만 펜션 변경 권고 보강
    place = (facts or {}).get("place") or {}
    cat = place.get("category") or ""
    if is_lodging(place) and "민박" in cat:
        weaknesses = list(r.get("weaknesses") or [])
        if not any("민박" in str(w) or "업종" in str(w) for w in weaknesses):
            weaknesses.insert(0, "**업종 '민박' 등록** — '민박' 업종은 네이버 실시간 예약 사용이 제한되고 펜션 검색 노출에서도 불리해 '펜션'으로 변경해야 합니다.")
            r["weaknesses"] = weaknesses[:3]
        checklist = list(r.get("checklist") or [])
        if not any("민박" in str(c) or "업종" in str(c) for c in checklist):
            checklist.insert(0, {
                "title": "플레이스 업종을 '민박'에서 '펜션'으로 변경",
                "desc": "현재 '민박' 업종은 네이버 실시간 예약 사용과 '지역+펜션' 노출에 불리합니다. 스마트플레이스 정보 수정에서 대표 업종을 '펜션'으로 바꿔 주세요.",
                "time": "5분",
                "owner": "self",
            })
            r["checklist"] = checklist[:7]

    # 개인 휴대폰 번호가 문안에 남아 있는지
    text = json.dumps(r, ensure_ascii=False)
    if re.search(r"01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}", text):
        warns.append("결과에 개인 휴대폰 번호로 보이는 숫자가 있습니다. 문안에서 확인해 주세요.")
    if len(text) < 400:
        warns.append("AI 결과가 너무 짧습니다. 다시 생성하는 편이 좋습니다.")
    return r, warns
