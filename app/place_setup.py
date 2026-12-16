"""플레이스 스마트플레이스 자동 세팅 생성·수집·저장 모듈.

진단리포트·업체명·플레이스 링크를 받아 네이버·카카오·구글·타 숙박 플랫폼 공개 정보를 모으고,
스마트플레이스 9개 영역(기본·부가·객실·휴무일·AI·예약옵션·예약자정보·스마트콜·쿠폰) 세팅안을 만든다.
"""
from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.parse
from pathlib import Path

from . import config, diag, llm, maps, naver, net
from .util import now, slug

SETUP_DIR = config.DATA / "place-setup"

DEFAULT_OPTIONS = {
    "basic": True,
    "additional": True,
    "room": True,
    "holiday": True,
    "ai": True,
    "booking_option": True,
    "booking_request": True,
    "smartcall": False,
    "coupon": False,
}

SMARTPLACE_FACILITIES = [
    "개별바비큐", "바비큐장", "2인실", "침대방", "가족실", "독채", "복층",
    "수영장", "온수수영장", "풀빌라", "스파", "자쿠지", "키즈테마", "놀이터",
    "반려동물", "데크", "공용시설", "공용냉장고", "개별화장실", "와이파이",
    "바닷가", "해수욕장", "갯벌", "계곡", "산", "체험활동", "자연학습",
    "파티", "단체", "노래방", "불멍", "캠프파이어", "조식제공", "픽업가능",
    "주차", "사우나", "카페", "루프탑", "세미나실", "전기차충전",
]


def _ensure_dir() -> Path:
    SETUP_DIR.mkdir(parents=True, exist_ok=True)
    return SETUP_DIR


def resolve_target(target: str) -> dict:
    """스마트플레이스/플레이스 URL, place_id, 또는 업체명에서 place_id·업종을 찾는다."""
    s = (target or "").strip()
    if not s:
        raise ValueError("업체명 또는 네이버 플레이스 링크를 입력해 주세요.")

    # new.smartplace.naver.com/bizes/place/11463084/... 형태 지원
    m_sp = re.search(r"/bizes/place/(\d+)", s)
    if m_sp:
        pid = m_sp.group(1)
        return naver.resolve_place(pid)

    # URL 또는 순수 숫자
    if s.isdigit() or "http" in s or "naver" in s:
        return naver.resolve_place(s)

    # 업체명 검색
    res = naver.search_places(s, depth=20)
    items = res.get("items") or []
    if not items:
        raise ValueError(f"네이버 플레이스에서 '{s}' 업체를 찾지 못했습니다. 플레이스 링크를 넣어 주세요.")
    top = items[0]
    pid = str(top.get("id") or "")
    cat = (top.get("category") or "").strip()
    ptype = "accommodation" if any(k in cat for k in ("펜션", "숙박", "풀빌라", "캠핑", "글램핑", "모텔", "호텔", "게스트하우스", "민박")) else "place"
    return {
        "place_id": pid,
        "business_type": ptype,
        "name": top.get("name") or s,
        "category": cat,
    }


def _web_snippets(query: str, max_chars: int = 1600) -> str:
    """네이버 웹 검색 공개 스니펫을 수집한다."""
    q = urllib.parse.quote(query)
    url = f"https://search.naver.com/search.naver?where=web&query={q}"
    try:
        html, _ = net.fetch_text(url, ua=net.DESKTOP_UA, timeout=12.0)
        text = net.strip_html(html)
        # 잡음 헤더 제거 후 핵심 구간만 전달
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > max_chars:
            text = text[:max_chars] + "…"
        return text
    except Exception:
        return ""


def _google_snippets(query: str, max_chars: int = 1200) -> str:
    q = urllib.parse.quote(query)
    url = f"https://www.google.com/search?q={q}&hl=ko"
    try:
        html, _ = net.fetch_text(url, ua=net.DESKTOP_UA, timeout=12.0)
        text = net.strip_html(html)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > max_chars:
            text = text[:max_chars] + "…"
        return text
    except Exception:
        return ""


def collect_sources(target: str, diag_work_dir: str = "", log=print) -> dict:
    """네이버 플레이스 + 카카오 + 구글 + 타 숙박 플랫폼 공개 정보를 수집한다."""
    t0 = time.time()
    facts: dict = {}
    diag_report: dict = {}

    if diag_work_dir:
        wd = Path(diag_work_dir)
        cf = wd / "collected.json"
        rf = wd / "report.json"
        if cf.exists():
            try:
                facts = json.loads(cf.read_text(encoding="utf-8"))
                log(f"1/4 · 최근 진단 수집 데이터 불러옴 ({wd.name})")
            except Exception:
                facts = {}
        if rf.exists():
            try:
                diag_report = json.loads(rf.read_text(encoding="utf-8"))
            except Exception:
                diag_report = {}

    place = facts.get("place") or {}
    pid = str(place.get("place_id") or "").strip()
    ptype = (place.get("business_type") or "").strip()

    if not pid:
        log("1/4 · 업체 플레이스 확인 중…")
        resolved = resolve_target(target)
        pid = resolved["place_id"]
        ptype = resolved["business_type"]
        log(f"   확인 완료 · ID {pid} ({ptype})")
        try:
            place = naver.fetch_place_facts(pid, ptype)
        except Exception as e:
            place = {
                "place_id": pid,
                "business_type": ptype,
                "name": resolved.get("name") or target,
                "category": resolved.get("category") or "",
                "warning": f"플레이스 상세 조회 일시 제한({e})",
            }
    else:
        log(f"1/4 · 플레이스 확인 · {place.get('name')} ({pid})")

    name = (place.get("name") or target or "").strip()
    addr = (place.get("road_address") or place.get("address") or "").strip()
    region_hint = " ".join(addr.split()[:2]) if addr else ""
    q_base = f"{name} {region_hint}".strip()

    log("2/4 · 네이버 리뷰·새소식·카카오맵 정보 수집 중…")
    news = facts.get("news") or []
    ugc = facts.get("ugc_titles") or []
    kakao = facts.get("kakao") or {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        f_news = ex.submit(naver.fetch_news, pid, ptype, 8) if not news else None
        f_ugc = ex.submit(naver.fetch_ugc_titles, pid, ptype, 15) if not ugc else None
        f_kakao = ex.submit(maps.kakao_search, name, addr) if not kakao else None
        f_ota = ex.submit(_web_snippets, f'"{name}" 야놀자 OR 여기어때 OR 펜션 입실 퇴실 바베큐 추가요금')
        f_google = ex.submit(_google_snippets, f'{q_base} 펜션 주차 객실 시설')

        if f_news:
            try:
                news = f_news.result() or []
            except Exception:
                news = []
        if f_ugc:
            try:
                ugc = f_ugc.result() or []
            except Exception:
                ugc = []
        if f_kakao:
            try:
                kakao = f_kakao.result() or {}
            except Exception:
                kakao = {}
        ota_text = f_ota.result() or ""
        google_text = f_google.result() or ""

    log("3/4 · 공식 홈페이지·플랫폼 상세 텍스트 정리 중…")
    homepage_url = (place.get("homepage") or kakao.get("homepage") or "").strip()
    homepage_text = ""
    if homepage_url and homepage_url.startswith("http"):
        try:
            hp_html, _ = net.fetch_text(homepage_url, timeout=10.0)
            homepage_text = re.sub(r"\s+", " ", net.strip_html(hp_html)).strip()[:1600]
        except Exception:
            homepage_text = ""

    log(f"4/4 · 정보 수집 완료 ({round(time.time() - t0, 1)}초)")
    return {
        "place": place,
        "news": news,
        "ugc_titles": ugc,
        "kakao": kakao,
        "ota_snippets": ota_text,
        "google_snippets": google_text,
        "homepage_text": homepage_text,
        "diag_report_summary": _summarize_diag(diag_report),
        "sources": {
            "naver_place": bool(place.get("name")),
            "naver_news_count": len(news),
            "naver_ugc_count": len(ugc),
            "kakao": bool(kakao.get("found") or kakao.get("name")),
            "ota_web": bool(ota_text),
            "google": bool(google_text),
            "homepage": bool(homepage_text),
            "diag_report": bool(diag_report),
        },
    }


def _summarize_diag(rep: dict) -> str:
    if not rep:
        return ""
    lines = []
    if rep.get("score") is not None:
        lines.append(f"진단점수: {rep.get('score')}점 ({rep.get('grade', '')})")
    for sec in (rep.get("issues") or rep.get("improvements") or [])[:6]:
        if isinstance(sec, dict):
            lines.append(f"- {sec.get('title') or sec.get('item') or ''}: {sec.get('summary') or sec.get('action') or ''}")
        elif isinstance(sec, str):
            lines.append(f"- {sec}")
    return "\n".join(lines)


def _build_prompt(collected: dict, options: dict, extra_info: str) -> tuple[str, str]:
    system = (
        "당신은 한국 숙박업(펜션·풀빌라·캠핑장) 네이버 스마트플레이스 SEO·GEO 10년차 세팅 전문가입니다. "
        "사실에 근거해 스마트플레이스 모든 입력칸에 바로 붙여넣고 자동 입력할 수 있는 완성형 세팅안을 JSON으로 만듭니다.\n"
        "절대 규칙:\n"
        "1. 문안에 '숙소'라는 단어를 쓰지 마세요(펜션·풀빌라·캠핑장 등 업종명으로 쓰세요).\n"
        "2. 확인되지 않은 할인·무료·시설·거리 수치를 지어내지 마세요. 불확실한 수치는 비워두거나 '(확인 필요)'로 표시하세요.\n"
        "3. 과장·이모티콘 남발·소설체를 피하고 모바일 화면에서 읽기 좋게 짧은 문단으로 줄바꿈하세요.\n"
        "4. 대표키워드는 최대 5개, 한 단어(띄어쓰기 없이 15자 이내)로 넣고, 업체의 핵심 특징(예: 독채펜션, 오션뷰펜션, 애견동반, 자쿠지펜션, 가족펜션)을 우선하세요. '전기차충전', '주차가능', '와이파이' 같은 비검색어는 절대 넣지 마세요.\n"
        "5. 부가서비스는 제공된 후보 태그 목록 안에서 실제로 해당하거나 강하게 추정되는 항목만 골라 정확히 같은 한글 표기로 넣으세요.\n"
        "6. 글자수 제한을 반드시 지키세요: 상세설명 2000자 이내(권장 900~1500자), 찾아오는 길 400자 이내, 주차 상세 안내 400자 이내, 성수기 요금 200자 이내, 추가요금 200자 이내.\n"
        "7. 사용자가 선택하지 않은(false) 항목도 키 구조는 유지하되 enabled=false로 두세요."
    )

    place = collected.get("place") or {}
    payload_for_ai = {
        "선택된_세팅_항목": options,
        "담당자_추가_정보_및_요청사항": (extra_info or "").strip(),
        "네이버_플레이스_현재정보": {
            "업체명": place.get("name"),
            "영문명": place.get("english_name"),
            "업종": place.get("category"),
            "주소": place.get("road_address") or place.get("address"),
            "전화번호": place.get("phone"),
            "상세설명": (place.get("description") or "")[:1200],
            "대표키워드": place.get("keywords"),
            "찾아오는길": place.get("directions"),
            "부가서비스": place.get("facilities") or place.get("conveniences"),
            "객실목록": (place.get("rooms") or [])[:12],
            "체크인아웃": place.get("checkin_checkout"),
            "홈페이지_SNS": place.get("homepage"),
        },
        "네이버_새소식": (collected.get("news") or [])[:5],
        "블로그_리뷰_핵심제목": (collected.get("ugc_titles") or [])[:12],
        "카카오맵_정보": collected.get("kakao"),
        "타숙박플랫폼_야놀자_여기어때_검색": collected.get("ota_snippets"),
        "구글_검색결과": collected.get("google_snippets"),
        "공식홈페이지_요약": collected.get("homepage_text"),
        "진단리포트_요약": collected.get("diag_report_summary"),
        "스마트플레이스_부가서비스_표준태그": SMARTPLACE_FACILITIES,
    }

    schema_guide = """아래 JSON 구조 그대로만 출력하세요.
{
  "place_name": "업체명",
  "place_id": "플레이스ID",
  "basic": {
    "enabled": true,
    "name": "업체명",
    "english_name": "영문명(없으면 빈 문자열)",
    "category": "업종(예: 펜션)",
    "description": "상세설명(모바일 가독성 줄바꿈, 900~1500자, 2000자 이내)",
    "keywords": ["키워드1", "키워드2", "키워드3", "키워드4", "키워드5"],
    "directions": "찾아오는 길 설명(400자 이내)",
    "photo_guide": "대표사진 및 배치 순서 팁 1~2줄"
  },
  "additional": {
    "enabled": true,
    "facilities": ["개별바비큐", "독채"],
    "parking_available": "가능",
    "parking_fee": "무료",
    "valet": "불가",
    "nearby_parking": "불가",
    "parking_detail": "주차 위치 등 상세 안내(400자 이내, : 항목 형식 권장)",
    "accessible": [],
    "urls": ["https://..."]
  },
  "room": {
    "enabled": true,
    "checkin": "15:00",
    "checkout": "11:00",
    "peak_season_note": "준성수기/성수기 요금 안내(200자 이내)",
    "extra_fee_note": "인원추가/바비큐 등 추가요금 안내(200자 이내)",
    "room_tips": "객실명·구성 정리 추천 1~2줄"
  },
  "holiday": {
    "enabled": true,
    "has_holiday": false,
    "note": "연중무휴 권장 안내"
  },
  "ai": {
    "enabled": true,
    "micro_review_on": true,
    "micro_review_pick": "사장님 pick 한 줄 문구(25~35자)",
    "ai_briefing_on": true
  },
  "booking_option": {
    "enabled": true,
    "items": [
      {"name": "옵션명(예: 숯불 바비큐 2인)", "price": "20,000원", "desc": "현장/사전 결제 안내"}
    ]
  },
  "booking_request": {
    "enabled": true,
    "questions": [
      "입실 예정 시간을 알려주세요.",
      "방문 인원 구성(성인/아동/유아)을 알려주세요."
    ],
    "etc_request_on": true,
    "visitor_info_on": true
  },
  "smartcall": {
    "enabled": false,
    "ars_tip": "스마트콜 안내/부재중 멘트 추천"
  },
  "coupon": {
    "enabled": false,
    "coupons": [
      {"title": "쿠폰명", "type": "금액할인 또는 무료증정", "benefit": "혜택 내용", "target": "알림받기 고객", "condition": "사용 조건"}
    ]
  }
}"""

    prompt = (
        "다음 수집 자료와 담당자 추가 정보를 바탕으로 스마트플레이스 자동 세팅안을 작성해 주세요.\n\n"
        + schema_guide
        + "\n\n[수집 자료]\n"
        + json.dumps(payload_for_ai, ensure_ascii=False)
    )
    return system, prompt


def generate_setup_plan(collected: dict, options: dict | None = None, extra_info: str = "") -> dict:
    """수집 자료로 AI 세팅안을 생성하고 저장한다."""
    opts = dict(DEFAULT_OPTIONS)
    if isinstance(options, dict):
        for k in opts:
            if k in options:
                opts[k] = bool(options[k])

    system, prompt = _build_prompt(collected, opts, extra_info)
    raw = llm.generate(prompt, system=system, temperature=0.35, max_tokens=4000, json_mode=True, timeout=180)
    plan = llm.extract_json(raw)

    place = collected.get("place") or {}
    pid = str(plan.get("place_id") or place.get("place_id") or "").strip()
    pname = (plan.get("place_name") or place.get("name") or "업체").strip()

    # 선택된 체크박스 반영 및 글자수 안전 절단
    for key, val in opts.items():
        if isinstance(plan.get(key), dict):
            plan[key]["enabled"] = bool(val)

    basic = plan.get("basic") or {}
    if isinstance(basic, dict):
        if basic.get("description"):
            basic["description"] = str(basic["description"])[:2000]
        if basic.get("directions"):
            basic["directions"] = str(basic["directions"])[:400]
        if isinstance(basic.get("keywords"), list):
            basic["keywords"] = [re.sub(r"\s+", "", str(k))[:15] for k in basic["keywords"] if str(k).strip()][:5]

    add = plan.get("additional") or {}
    if isinstance(add, dict) and add.get("parking_detail"):
        add["parking_detail"] = str(add["parking_detail"])[:400]

    room = plan.get("room") or {}
    if isinstance(room, dict):
        if room.get("peak_season_note"):
            room["peak_season_note"] = str(room["peak_season_note"])[:200]
        if room.get("extra_fee_note"):
            room["extra_fee_note"] = str(room["extra_fee_note"])[:200]

    record = {
        "place_id": pid,
        "place_name": pname,
        "updated_at": now().strftime("%Y-%m-%d %H:%M:%S"),
        "options": opts,
        "extra_info": (extra_info or "").strip(),
        "sources": collected.get("sources") or {},
        "plan": plan,
    }
    save_setup(record)
    return record


def save_setup(record: dict) -> dict:
    d = _ensure_dir()
    pid = str(record.get("place_id") or "unknown").strip()
    pname = (record.get("place_name") or "place").strip()
    record["updated_at"] = now().strftime("%Y-%m-%d %H:%M:%S")
    fname = f"{pid}_{slug(pname)}.json"
    (d / fname).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (d / "latest.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    record["file"] = fname
    return record


def get_latest() -> dict | None:
    f = _ensure_dir() / "latest.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_setups(limit: int = 30) -> list[dict]:
    d = _ensure_dir()
    out = []
    files = sorted(
        [p for p in d.glob("*.json") if p.name != "latest.json"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for p in files[:limit]:
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            out.append({
                "file": p.name,
                "place_id": obj.get("place_id"),
                "place_name": obj.get("place_name"),
                "updated_at": obj.get("updated_at"),
                "record": obj,
            })
        except Exception:
            continue
    return out


def start_setup_job(payload: dict) -> dict:
    """수집 + AI 세팅안 생성을 백그라운드 작업으로 실행한다."""
    target = (payload.get("place_url") or payload.get("target") or "").strip()
    diag_work_dir = (payload.get("diag_work_dir") or "").strip()
    extra_info = (payload.get("extra_info") or "").strip()
    options = payload.get("options") or DEFAULT_OPTIONS

    job = diag.new_job("place_setup", target=target)

    def _run():
        try:
            def _log(msg):
                diag.job_log(job, str(msg))
            collected = collect_sources(target, diag_work_dir=diag_work_dir, log=_log)
            _log("AI가 스마트플레이스 9개 영역 세팅안을 작성 중입니다…")
            record = generate_setup_plan(collected, options=options, extra_info=extra_info)
            _log(f"세팅안 생성 완료 · {record.get('place_name')} (확장프로그램 전송 준비됨)")
            diag.job_done(job, record)
        except Exception as e:
            diag.job_fail(job, str(e))

    diag.run_bg(job, _run)
    return job
