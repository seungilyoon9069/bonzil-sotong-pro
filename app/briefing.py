"""짱구비서 · 펜션 영업 브리핑 엔진.

외부 포털(401로 죽은 사이트) 대신 앱 안에서 브리핑을 만든다.
- 기본 엔진: 검증된 사실·원칙만으로 0원 생성(카톡에 그대로 붙여넣는 문안).
- Gemini: 같은 사실·규칙을 시스템 지시로 주고 문장만 다듬게 한다.
- 복붙 모드: 같은 프롬프트를 Claude·ChatGPT에 넣고 결과를 붙여넣는다.

사실 원칙
1. 숫자는 아래 FACTS 에 있는 값만 쓴다. 새 숫자를 만들지 않는다.
2. 계산 예시는 입력된 객단가로만 만든다(예: 월 1,000만원 가정).
3. '숙소' 대신 '펜션'을 쓴다. 개인 휴대폰 번호를 넣지 않는다.
4. 순위·매출 상승을 보장하지 않는다. '확인 가능한 변화'로 쓴다.
5. 리뷰 답글은 대표 몫이므로 대신 쓰지 않는다.
"""
from __future__ import annotations

import json
import re
from datetime import datetime

from . import config, llm

FACTS = [
    {
        "id": "app_fee",
        "text": "숙박앱 중개 수수료는 8~17% 수준입니다.",
        "source": "중소기업중앙회, 2024 온라인 플랫폼 입점 중소기업 거래 실태조사",
    },
    {
        "id": "app_fee_example",
        "text": "계산 예시로 숙박앱 수수료율 12%를 씁니다. 실제 요율은 정산서에서 확인해야 합니다.",
        "source": "본질을 더하다 계산 예시(기본값)",
    },
    {
        "id": "naver_fee",
        "text": "네이버 예약 수수료는 결제 방식과 계약 조건에 따라 다르며, 일반적으로 3% 선입니다.",
        "source": "본질을 더하다 실무 기준(계약 조건 확인 필요)",
    },
    {
        "id": "place_order",
        "text": "숙박을 검색하는 손님은 검색 → 플레이스 → 예약 순서로 확인합니다.",
        "source": "네이버 플레이스 운영 실무 기준",
    },
    {
        "id": "three_seconds",
        "text": "방문자는 첫 화면에서 3초 안에 머물지 여부를 정합니다.",
        "source": "닐 파텔(Neil Patel) 전환 기준",
    },
    {
        "id": "ai_surface",
        "text": "AI 답변·지도·커뮤니티처럼 클릭 없이 끝나는 화면에서 브랜드가 언급되는지가 중요해졌습니다.",
        "source": "랜드 피시킨(Rand Fishkin) GEO 기준",
    },
    {
        "id": "measure",
        "text": "AI 검색은 추측하지 않고, 같은 질문을 실제로 던져 언급 여부를 기록해 측정합니다.",
        "source": "릴리 레이(Lily Ray) AI 검색 실측 기준",
    },
    {
        "id": "intent",
        "text": "검색은 키워드가 아니라 손님의 검색 의도(누가·언제·무엇을)에 맞춰 설계합니다.",
        "source": "박세용(어센트코리아) 검색 의도 설계",
    },
]

EXPERTS = [
    ("랜드 피시킨", "클릭 이전에 끝나는 AI 답변·지도 화면에서 브랜드가 언급되는지를 봅니다."),
    ("릴리 레이", "감으로 말하지 않고, 실제 AI 답변에 무엇이 나오는지 화면으로 확인한 값만 씁니다."),
    ("닐 파텔", "어디를 고쳐야 예약으로 이어지는지 순서와 문장으로 보여 줍니다."),
    ("박세용", "검색 의도와 GEO를 국내 실무에 맞춰 설계합니다."),
    ("본질을 더하다 기준", "'숙소' 대신 '펜션', 개인 번호 비노출, 리뷰 답글은 대표 몫."),
]

TOPICS = {
    "fee": {
        "label": "예약 수수료 구조",
        "kicker": "예약이 어디서 들어오는지가 남는 돈을 가릅니다",
        "headline": "같은 {nights}박을 팔아도 채널에 따라 월 {diff}만원이 갈립니다",
        "points": [
            ("지금 구조",
             "숙박앱 중개 수수료는 8~17% 수준입니다(중소기업중앙회 2024 조사). "
             "네이버 예약은 결제 방식과 계약 조건에 따라 다르지만 보통 3% 선입니다."),
            ("계산해 보면",
             "객단가 {rate}만원 기준 월 매출 {rev}만원이면 약 {nights}박입니다. "
             "숙박앱 12%(예시)면 수수료가 {fee_app}만원, 네이버 예약 3%면 {fee_naver}만원입니다. "
             "실제 요율은 정산서에서 확인해야 합니다."),
            ("왜 중요한가",
             "수수료는 매출이 아니라 남는 돈에서 빠집니다. 객실을 더 팔지 않아도 "
             "채널 비중만 바꾸면 월 {diff}만원가량이 더 남습니다."),
            ("흔한 실수",
             "플레이스와 홈페이지에서 바로 예약이 되지 않으면, 결국 손님을 앱으로 보내게 됩니다. "
             "앱 수수료를 내면서 손님은 앱의 것으로 남습니다."),
        ],
        "action": [
            "정산서에서 채널별 실제 수수료율을 확인합니다.",
            "플레이스의 예약·전화 버튼이 정상으로 연결되는지 직접 눌러 봅니다.",
            "다음 달 네이버 예약 비중 목표를 숫자로 하나 정합니다.",
        ],
        "note": "성수기 정산서를 열어 채널별 수수료를 나눠 보면, 같은 객실을 팔아도 남는 금액 차이가 바로 보입니다.",
        "source_ids": ["app_fee", "app_fee_example", "naver_fee", "place_order"],
    },
    "place": {
        "label": "네이버 플레이스 세팅",
        "kicker": "플레이스는 등록이 아니라 검색 의도에 맞추는 일입니다",
        "headline": "사진이 많아도 첫 화면에서 3초를 못 버티면 클릭은 오지 않습니다",
        "points": [
            ("손님의 순서",
             "펜션을 찾는 손님은 검색 결과에서 플레이스를 확인하고, 사진과 설명을 본 뒤 예약을 결정합니다. "
             "플레이스는 '등록'이 아니라 손님이 궁금해하는 순서로 세팅하는 일입니다."),
            ("첫 화면 3가지",
             "첫 화면에서는 대표 사진, 한 줄 소개(인원·특징), 예약·전화 버튼이 결정합니다. "
             "이 셋이 없으면 손님은 더 아래로 내려가지 않습니다."),
            ("상세설명",
             "상세설명은 검색어를 나열하는 곳이 아닙니다. 위치 → 입실·퇴실 → 공간 → 주변 순서로, "
             "손님이 전화로 물을 질문을 먼저 답해 두는 곳입니다."),
            ("흔한 실수",
             "사진은 수십 장인데 설명이 비어 있거나, 소식·상세설명에 개인 휴대폰 번호가 노출되는 경우가 많습니다. "
             "신뢰를 깎는 가장 흔한 원인입니다."),
        ],
        "action": [
            "대표 사진 3장을 계절에 맞게 교체합니다.",
            "한 줄 소개에 인원·특징·입실시간을 넣습니다.",
            "상세설명에 주변 5km 정보(맛집·관광)를 3줄 추가합니다.",
        ],
        "note": "플레이스는 손님이 전화하기 전에 마지막으로 보는 화면입니다. 첫 화면만 고쳐도 문의 내용이 달라집니다.",
        "source_ids": ["place_order", "three_seconds", "intent"],
    },
    "geo": {
        "label": "AI 검색(GEO) 노출",
        "kicker": "클릭 이전에 AI가 답을 끝내는 시대",
        "headline": "지역 펜션을 묻는 AI 답변에 없으면, 검색 결과에 있어도 손님은 오지 않습니다",
        "points": [
            ("달라진 입구",
             "손님이 챗GPT·제미나이에 '지역 펜션 추천'을 묻는 흐름이 늘었습니다. "
             "이 답변에 언급되지 않으면 클릭 이전에 사라집니다."),
            ("측정부터",
             "감으로 판단하지 않습니다. 로그아웃 상태에서 같은 질문을 세 엔진에 던지고 "
             "업체명이 나오는지 표로 기록합니다. 이 기록이 개선의 출발점입니다."),
            ("무엇을 인용하나",
             "AI는 확인 가능한 출처를 인용합니다. 플레이스 정보, 블로그 후기, 지역 매체, 지도 정보가 "
             "서로 어긋나면 인용되지 않습니다."),
            ("흔한 실수",
             "플레이스 안만 고치고 외부 언급(후기·기사·커뮤니티)을 만들지 않는 것입니다. "
             "AI는 업체가 스스로 쓴 소개보다 남이 쓴 기록을 더 자주 인용합니다."),
        ],
        "action": [
            "챗GPT·제미나이·퍼플렉시티에 지역 추천 질문과 업체명 질문을 각각 던져 기록합니다.",
            "최근 3개월 안에 올라온 블로그 후기를 3건 확보합니다.",
            "플레이스·지도·홈페이지의 영업시간과 편의시설을 같은 내용으로 맞춥니다.",
        ],
        "note": "요즘은 검색 결과보다 AI 답변을 먼저 보는 손님이 늘었습니다. 답변에 없으면 목록에도 오르기 어렵습니다.",
        "source_ids": ["ai_surface", "measure", "intent"],
    },
    "visual": {
        "label": "사진과 첫인상",
        "kicker": "예약은 사진에서 먼저 결정됩니다",
        "headline": "같은 객실도 사진 순서를 바꾸면 클릭과 문의가 달라집니다",
        "points": [
            ("3초 판단",
             "손님은 사진을 보고 '여기 머물고 싶은가'를 3초 안에 정합니다. "
             "그다음에 가격과 위치를 봅니다."),
            ("순서가 결과를 바꿉니다",
             "외관 → 대표 공간(뷰·수영장·자쿠지) → 객실 → 디테일 순서가 자연스럽습니다. "
             "좋은 사진을 뒤에 두면 아무도 보지 않습니다."),
            ("수보다 선명도",
             "사진이 많아도 어둡고 흐린 사진은 신뢰를 깎습니다. "
             "낮 사진과 밤 사진을 한 장씩 짝지어 두면 공간이 기억에 남습니다."),
            ("흔한 실수",
             "같은 사진을 채널마다 순서만 바꿔 올리는 것입니다. 채널마다 손님이 보는 위치가 다릅니다."),
        ],
        "action": [
            "대표 사진 1장을 가장 자신 있는 공간으로 교체합니다.",
            "객실 사진 설명에 인원과 침구 구성을 적습니다.",
            "낮·밤 사진을 각각 1장씩 추가합니다.",
        ],
        "note": "사진은 예약 전에 손님이 가장 오래 보는 화면입니다. 순서만 바꿔도 문의가 달라집니다.",
        "source_ids": ["three_seconds", "place_order"],
    },
    "trust": {
        "label": "리뷰와 신뢰",
        "kicker": "별점보다 최근성과 구체성",
        "headline": "리뷰가 많아도 최근 3개월이 비면 손님은 망설입니다",
        "points": [
            ("무엇을 보나",
             "손님은 별점 숫자보다 최근 리뷰와 사진 후기를 봅니다. "
             "최근성이 끊기면 오래된 좋은 평가는 힘을 잃습니다."),
            ("답글의 역할",
             "답글은 대표님이 직접 쓰는 것이 맞습니다. 다만 답글이 없는 상태는 "
             "손님에게 '관리하지 않는 곳'으로 보입니다."),
            ("사진·영상 후기",
             "텍스트 후기보다 사진·영상 후기가 공간을 먼저 보여 줍니다. "
             "체험단을 하더라도 실제 이용 후기와 섞여야 신뢰가 생깁니다."),
            ("흔한 실수",
             "이벤트성 리뷰만 쌓고 실제 투숙 후기가 없는 것입니다. "
             "손님은 그 차이를 금방 알아봅니다."),
        ],
        "action": [
            "최근 3개월 리뷰에 답글을 남깁니다(대표님 직접).",
            "사진 후기를 남긴 손님에게 감사 메시지를 보냅니다.",
            "다음 달 사진 후기 3건을 목표로 잡습니다.",
        ],
        "note": "리뷰는 숫자보다 최근 대화입니다. 최근 리뷰에 답글이 있으면 손님은 운영이 살아 있다고 느낍니다.",
        "source_ids": ["three_seconds"],
    },
    "booking": {
        "label": "문의에서 예약까지",
        "kicker": "문의가 오는데 예약이 안 되는 이유",
        "headline": "손님이 세 번 안에 예약하지 못하면, 그 문의는 다른 곳으로 갑니다",
        "points": [
            ("다음 행동",
             "문의가 오는데 예약이 안 되는 이유는 대부분 '다음 행동'이 없어서입니다. "
             "가격을 안내한 뒤 예약 링크나 가능 날짜를 바로 주지 않으면 대화가 끊깁니다."),
            ("세 번의 클릭",
             "플레이스·홈페이지·인스타 어디서 들어와도 세 번 안에 예약 또는 전화가 되어야 합니다. "
             "DM으로만 받으면 시간이 지나면서 문의가 사라집니다."),
            ("전화 연결",
             "스마트콜(0507)이 없으면 손님이 개인 번호로 걸다가 포기하는 경우가 생깁니다. "
             "전화 한 통이 예약 한 건입니다."),
            ("흔한 실수",
             "채널마다 가격과 가능 날짜가 다른 것입니다. 손님은 가장 불리한 쪽을 기억합니다."),
        ],
        "action": [
            "플레이스 예약 버튼과 전화 버튼을 직접 눌러 확인합니다.",
            "문의 답장에 가능 날짜와 예약 링크를 함께 보냅니다.",
            "채널별 가격·잔여 객실을 같은 내용으로 맞춥니다.",
        ],
        "note": "사진은 예약 전에 손님이 가장 오래 보는 화면입니다. 순서만 바꿔도 문의가 달라집니다.",
        "note": "문의 답장이 늦으면 손님은 이미 다른 곳을 예약합니다. 답장 속도도 상품입니다.",
        "source_ids": ["three_seconds", "place_order"],
    },
}

TOPIC_ORDER = ["fee", "place", "geo", "visual", "trust", "booking"]


# ---------------------------------------------------------------- 도우미
def week_label(dt: datetime | None = None) -> str:
    d = dt or datetime.now()
    return f"{d.month}월 {(d.day - 1) // 7 + 1}주"


def _won_man(value: float) -> str:
    return f"{int(round(value / 10000)):,}" if value >= 10000 else "0"


def facts_for(payload: dict) -> dict:
    """입력값으로 계산 예시를 만든다. 숫자를 새로 만들지 않는다."""
    try:
        rate = float(payload.get("rate") or 0)
    except Exception:
        rate = 0
    rev = 10_000_000
    nights = int(round(rev / (rate * 10000))) if rate > 0 else 0
    fee_app = rev * 0.12
    fee_naver = rev * 0.03
    return {
        "region": (payload.get("region") or "").strip() or "지역",
        "name": (payload.get("name") or "").strip(),
        "category": (payload.get("category") or "펜션").strip(),
        "rate": int(rate) if rate else 0,
        "rev": f"{rev // 10000:,}",
        "nights": nights or 0,
        "fee_app": _won_man(fee_app),
        "fee_naver": _won_man(fee_naver),
        "diff": _won_man(fee_app - fee_naver),
    }


def pick_topic(payload: dict) -> str:
    topic = (payload.get("topic") or "auto").strip()
    if topic in TOPICS:
        return topic
    # 자동: 지난주와 다른 주제로 돌아가며, 월요일은 수수료부터.
    week = datetime.now().isocalendar()[1]
    return TOPIC_ORDER[week % len(TOPIC_ORDER)]


def _fill(template: str, f: dict) -> str:
    try:
        return template.format(**f)
    except Exception:
        return template


# ---------------------------------------------------------------- 기본 엔진
def build(payload: dict) -> dict:
    topic_id = pick_topic(payload)
    topic = TOPICS[topic_id]
    f = facts_for(payload)
    where = f"{f['region']} {f['category']}".strip()
    label = week_label()
    headline = _fill(topic["headline"], f) if f["rate"] else topic["kicker"]
    points = [{"title": title, "body": _fill(body, f)} for title, body in topic["points"]]
    # 객단가가 없으면 계산 문단은 빼고 3문단으로 정리
    if topic_id == "fee" and not f["rate"]:
        points = [p for p in points if p["title"] != "계산해 보면"]

    lines = [f"[본질 인사이트 · {label}] {where}", headline, ""]
    for i, p in enumerate(points, 1):
        lines += [f"{i}. {p['title']}", p["body"], ""]
    if topic.get("note"):
        lines += ["현장 메모", topic["note"], ""]
    lines += ["이번 주에 해볼 것"]
    marks = "①②③④⑤"
    for i, step in enumerate(topic["action"]):
        lines.append(f"{marks[i] if i < len(marks) else '-'} {step}")
    lines += ["", f"{config.get('COMPANY', '(주)본질을 더하다')} · "
                  f"{config.get('AUTHOR_NAME', '')} {config.get('AUTHOR_TITLE', '')}".strip()]
    kakao = clean("\n".join(lines))
    return {
        "ok": True,
        "engine": "builtin",
        "topic": topic_id,
        "topic_label": topic["label"],
        "week": label,
        "headline": headline,
        "kakao": kakao,
        "points": points,
        "action": topic["action"],
        "sources": [fact for fact in FACTS if fact["id"] in topic["source_ids"]],
        "experts": [{"name": n, "lens": lens} for n, lens in EXPERTS],
        "warnings": validate(kakao, payload),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def clean(text: str) -> str:
    """카톡에 붙여넣을 수 있게 정리한다(마크다운·중복 빈 줄·서명)."""
    s = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"^\s*```[a-zA-Z]*\s*$", "", s, flags=re.M)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"__(.+?)__", r"\1", s)
    s = re.sub(r"^#{1,6}\s*", "", s, flags=re.M)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    sign = f"{config.get('COMPANY', '(주)본질을 더하다')}"
    if sign and sign not in s.split("\n")[-1]:
        s = s + f"\n\n{sign}"
    return s.strip()


def validate(text: str, payload: dict) -> list[str]:
    warns: list[str] = []
    if len(text) > 950:
        warns.append(f"카톡 문안이 {len(text)}자입니다. 950자를 넘으면 대표님이 읽기 전에 접을 수 있어 잘라내는 편이 좋습니다.")
    if "숙소" in text:
        warns.append("'숙소'라는 단어가 들어갔습니다. '펜션'으로 바꿔 주세요.")
    if re.search(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}", text):
        warns.append("개인 휴대폰 번호(010)로 보이는 숫자가 있습니다. 빼 주세요.")
    # 근거 자료와 입력값에서 계산된 숫자만 허용한다(새 숫자를 만들지 않았는지 검사).
    f = facts_for(payload)
    ref = " ".join([fact["text"] + " " + fact["source"] for fact in FACTS] + [str(v) for v in f.values()] + ["0507 안심번호"])
    allowed = {n.replace(",", "") for n in re.findall(r"\d[\d,]{0,6}", ref)}
    numbers = set(re.findall(r"\d[\d,]{0,6}", text))
    unknown = [n for n in numbers if n.replace(",", "") not in allowed and len(n.replace(",", "")) >= 2]
    if unknown:
        warns.append("근거 없는 숫자로 보이는 값이 있습니다: " + ", ".join(unknown[:6]) + " — 출처를 확인해 주세요.")
    if len(text) < 300:
        warns.append("문안이 짧습니다. 문단을 한두 개 보강해 주세요.")
    if "보장" in text or "무조건" in text or "최고" in text:
        warns.append("보장·과장 표현이 있습니다. '확인 가능한 변화'로 바꿔 주세요.")
    return warns


# ---------------------------------------------------------------- AI 프롬프트
def build_prompt(payload: dict) -> str:
    topic_id = pick_topic(payload)
    topic = TOPICS[topic_id]
    f = facts_for(payload)
    where = f"{f['region']} {f['category']}".strip()
    fact_lines = "\n".join(f"- ({fact['source']}) {fact['text']}" for fact in FACTS)
    return f"""너는 숙박업(펜션·풀빌라·캠핑장) 전문 마케팅 회사 '본질을 더하다'의 윤승일 팀장이다.
펜션 대표님께 카카오톡으로 보낼 '영업 브리핑'을 쓴다. 광고가 아니라 정보이고, 대표님이 읽고 바로 하나를 해볼 수 있어야 한다.

[이번 브리핑]
- 받는 곳: {where}
- 주제: {topic['label']}
- 이번 주: {week_label()}
- 객단가: {f['rate'] or '미입력'}만원

[사실 — 아래 숫자와 원칙만 쓴다. 여기에 없는 수치·순위·사례를 만들지 않는다]
{fact_lines}
- 계산 예시: 월 매출 1,000만원 기준 객단가 {f['rate'] or '—'}만원이면 약 {f['nights'] or '—'}박.

[네 사람의 기준을 문장에 반영한다]
- 랜드 피시킨: 클릭 이전 AI 답변·지도 화면에서 언급되는지를 본다.
- 릴리 레이: 추측하지 않고 실제로 측정한 값만 말한다.
- 닐 파텔: 어디를 고쳐야 예약으로 이어지는지 순서로 보여 준다.
- 박세용: 검색 의도(누가·언제·무엇을) 기준으로 설계한다.
- 본질 기준: '숙소' 대신 '펜션', 개인 010 번호 금지, 리뷰 답글은 대표 몫이라 쓰지 않는다.

[작성 규칙]
1. 인사말·이모지·감탄부호·과장(최고, 완벽, 무조건, 보장)을 쓰지 않는다.
2. 한 문장은 40자 안쪽, 한 단락은 2~3문장. 60대 대표가 한 번에 이해하는 말.
3. 제목 1줄 + 도입 1줄 + 4개 소제목(각 2~3문장) + '이번 주에 해볼 것' 3개 + 서명.
4. 마지막 서명은 '(주)본질을 더하다 · 윤승일 팀장'.
5. 전체 600~900자. 카톡에서 스크롤 두 번 안에 끝나야 한다.
6. 순위·매출 상승을 보장하지 않는다. '확인 가능한 변화'로 쓴다.

[출력 형식 — JSON 하나만]
{{"headline": "한 줄 제목(60자 이내)", "kakao": "카톡에 그대로 붙여넣을 전체 문안(서명 포함)", "sources": ["근거 문장"]}}
"""


def from_ai(obj: dict, payload: dict) -> dict:
    kakao = clean(str(obj.get("kakao") or obj.get("text") or ""))
    headline = clean(str(obj.get("headline") or "")).split("\n")[0][:120]
    topic_id = pick_topic(payload)
    topic = TOPICS[topic_id]
    return {
        "ok": True,
        "engine": "gemini",
        "topic": topic_id,
        "topic_label": topic["label"],
        "week": week_label(),
        "headline": headline,
        "kakao": kakao,
        "points": [],
        "action": topic["action"],
        "sources": [fact for fact in FACTS if fact["id"] in topic["source_ids"]],
        "experts": [{"name": n, "lens": lens} for n, lens in EXPERTS],
        "warnings": validate(kakao, payload),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


# ---------------------------------------------------------------- 저장
def save(result: dict, payload: dict) -> dict:
    folder = config.DATA / "briefings"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"brief-{stamp}.json"
    path.write_text(json.dumps({"payload": payload, "result": result}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"name": path.name, "path": str(path), "when": datetime.now().strftime("%Y-%m-%d %H:%M")}


def recent(limit: int = 12) -> list[dict]:
    folder = config.DATA / "briefings"
    if not folder.exists():
        return []
    out = []
    for p in sorted(folder.glob("brief-*.json"), reverse=True)[:limit]:
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        res = obj.get("result") or {}
        out.append({
            "name": p.name,
            "path": str(p),
            "when": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "headline": res.get("headline") or "",
            "topic_label": res.get("topic_label") or "",
            "engine": res.get("engine") or "",
            "kakao": res.get("kakao") or "",
        })
    return out
