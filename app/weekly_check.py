"""1개월 계약 업체 1·2·3주차 전화 점검 및 개선 전·후 추적 모듈."""
from __future__ import annotations

import datetime as _dt
import json
import threading
import uuid
from pathlib import Path

from . import collector, config, diag, report as report_mod
from .util import safe_filename

_LOCK = threading.RLock()
_FILE = lambda: config.DATA / "weekly_checks.json"


def _load_all() -> dict:
    with _LOCK:
        fp = _FILE()
        if not fp.exists():
            return {"items": []}
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                return data
        except Exception:
            pass
        return {"items": []}


def _save_all(data: dict) -> None:
    with _LOCK:
        config.ensure_dirs()
        fp = _FILE()
        tmp = fp.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(fp)


_SESSION_DAYS = (
    ("1", 3, "1주 1차"),
    ("2", 7, "1주 2차"),
    ("3", 10, "2주 1차"),
    ("4", 14, "2주 2차"),
    ("5", 17, "3주 1차"),
    ("6", 21, "3주 2차"),
    ("7", 24, "4주 1차"),
    ("8", 28, "4주 2차(마감)"),
)


def _week_dates(start_date: str) -> dict:
    try:
        base = _dt.date.fromisoformat(start_date[:10])
    except Exception:
        base = _dt.date.today()
    today = _dt.date.today()
    out = {}
    for w, days, label in _SESSION_DAYS:
        d = base + _dt.timedelta(days=days)
        diff = (d - today).days
        if diff == 0:
            dday = "오늘"
        elif diff > 0:
            dday = f"D-{diff}"
        else:
            dday = f"D+{-diff}"
        out[w] = {"date": d.isoformat(), "dday": dday, "diff": diff, "label": label, "days": days}
    # 구버전 키 호환
    out["end"] = out["8"]
    return out


def _default_weeks() -> dict:
    return {
        str(i): {"done": False, "called_at": "", "blocked": "", "next_todo": "", "memo": "", "checks": {}}
        for i in range(1, 9)
    }


def _extract_state(raw: dict | None) -> dict:
    """진단 리포트(report_data.json) 또는 수집(facts)에서 비교 가능한 핵심 지표를 추출한다."""
    if not isinstance(raw, dict):
        return {}
    # report_data 형태 vs collector facts 형태 모두 지원
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    if "score" in data or "competitor_rows" in data:
        sc = data.get("score") or {}
        rows = data.get("competitor_rows") or []
        by_label = {r.get("label"): str((r.get("values") or [""])[0]).replace("__", "").strip() for r in rows if isinstance(r, dict)}
        funnel = [(f.get("stage") or "", int(f.get("got") or 0)) for f in (data.get("funnel") or [])[:5]]
        kw_list = data.get("keywords") or []
        return {
            "kind": "report",
            "name": raw.get("name") or data.get("business_name") or "",
            "date": raw.get("date") or data.get("date") or "",
            "total": int(sc.get("total") or 0),
            "grade": str(sc.get("grade") or "-"),
            "funnel": funnel,
            "visitor_reviews": _to_int(by_label.get("방문자 리뷰")),
            "blog_reviews": _to_int(by_label.get("블로그·카페 리뷰")),
            "photos": _to_int(by_label.get("사진 수")),
            "smart_call": _is_on(by_label.get("0507 안심번호")),
            "talk": _is_on(by_label.get("톡톡 상담")),
            "booking": _is_on(by_label.get("네이버 예약")),
            "coupon": _is_on(by_label.get("쿠폰")),
            "news": _is_on(by_label.get("소식")),
            "keywords": kw_list if isinstance(kw_list, list) else [],
            "desc_len": int(data.get("desc_len") or 0),
            "blog_tab_count": int((data.get("blog_tab") or {}).get("total_hits") or 0) if isinstance(data.get("blog_tab"), dict) else None,
        }
    # collector.collect 결과(facts) 직접 입력 시
    p = data.get("place") or data
    kws = p.get("keywords") or p.get("rep_keywords") or []
    desc = str(p.get("description") or p.get("intro") or "")
    bt = data.get("blog_tab") or {}
    return {
        "kind": "facts",
        "name": p.get("name") or data.get("name") or "",
        "date": (data.get("collected_at") or _dt.date.today().isoformat())[:10],
        "total": None,
        "grade": "-",
        "funnel": [],
        "visitor_reviews": _to_int(p.get("visitor_reviews") or p.get("visitor_review_count")),
        "blog_reviews": _to_int(p.get("blog_reviews") or p.get("blog_review_count")),
        "photos": _to_int(p.get("photo_count") or p.get("photos_count") or len(p.get("photos") or [])),
        "smart_call": bool(p.get("smart_call") or p.get("phone_0507")),
        "talk": bool(p.get("talk") or p.get("talktalk")),
        "booking": bool(p.get("booking") or p.get("naver_booking")),
        "coupon": bool(p.get("coupon") or p.get("coupons")),
        "news": bool(p.get("news") or p.get("announcements")),
        "keywords": kws if isinstance(kws, list) else [],
        "desc_len": len(desc.strip()),
        "blog_tab_count": int(bt.get("matched_count") or bt.get("count") or 0) if isinstance(bt, dict) and bt else None,
    }


def _to_int(val) -> int:
    if isinstance(val, (int, float)):
        return int(val)
    s = "".join(ch for ch in str(val or "") if ch.isdigit())
    return int(s) if s else 0


def _is_on(val) -> bool:
    s = str(val or "").strip()
    if not s or s in ("-", "없음", "미사용", "X", "OFF", "미등록"):
        return False
    return True


def build_diff(before_raw: dict | None, after_raw: dict | None) -> dict:
    """기준 스냅샷(before)과 현재 스냅샷(after)을 비교해 개선 완료 / 미개선 항목을 뽑는다."""
    b = _extract_state(before_raw)
    a = _extract_state(after_raw)
    improved = []
    pending = []
    rows = []

    if not a:
        return {"improved": [], "pending": ["아직 현재 상태 재점검을 실행하지 않았습니다. '지금 상태 재점검'을 눌러 주세요."], "rows": [], "before": b, "after": a}

    def add_row(label: str, bv: str, av: str, status: str):
        rows.append({"label": label, "before": bv, "after": av, "status": status})

    # 1. 총점
    if b.get("total") is not None and a.get("total") is not None:
        bt, at = b["total"], a["total"]
        diff = at - bt
        add_row("진단 총점", f"{bt}점 ({b.get('grade','-')})", f"{at}점 ({a.get('grade','-')})", "up" if diff > 0 else ("down" if diff < 0 else "same"))
        if diff > 0:
            improved.append(f"진단 총점이 {bt}점 → {at}점 (+{diff}점)으로 올라갔습니다.")
        elif at < 70:
            pending.append(f"진단 총점이 아직 {at}점입니다. (목표 70점 이상)")

    # 2. 사진 수
    bp, ap = b.get("photos", 0), a.get("photos", 0)
    add_row("플레이스 사진 수", f"{bp}장" if b else "-", f"{ap}장", "up" if (b and ap > bp) else ("ok" if ap >= 30 else "warn"))
    if b and ap > bp:
        improved.append(f"사진이 {bp}장 → {ap}장 (+{ap - bp}장)으로 늘었습니다.")
    if ap < 30:
        pending.append(f"사진 수가 현재 {ap}장입니다. 최소 30장 이상 채우면 좋습니다.")

    # 3. 방문자 리뷰 / 블로그 리뷰
    bvr, avr = b.get("visitor_reviews", 0), a.get("visitor_reviews", 0)
    add_row("방문자 리뷰", f"{bvr}건" if b else "-", f"{avr}건", "up" if (b and avr > bvr) else "same")
    if b and avr > bvr:
        improved.append(f"방문자 리뷰가 {bvr}건 → {avr}건 (+{avr - bvr}건) 늘었습니다.")
    elif avr < 10:
        pending.append(f"방문자 리뷰가 {avr}건으로 부족합니다. 영수증/예약 리뷰 안내가 필요합니다.")

    bbr, abr = b.get("blog_reviews", 0), a.get("blog_reviews", 0)
    add_row("블로그·카페 리뷰", f"{bbr}건" if b else "-", f"{abr}건", "up" if (b and abr > bbr) else "same")
    if b and abr > bbr:
        improved.append(f"블로그·카페 리뷰가 {bbr}건 → {abr}건 (+{abr - bbr}건) 늘었습니다.")
    elif abr < 5:
        pending.append(f"블로그 리뷰가 {abr}건으로 적습니다.")

    # 4. ON/OFF 세팅 항목들
    toggles = [
        ("naver_booking", "booking", "네이버 예약", "예약 전환율이 떨어지니 네이버 예약 연동이 필요합니다."),
        ("talk", "talk", "네이버 톡톡", "톡톡 문의 버튼이 꺼져 있습니다. 바로 켜 두는 게 좋습니다."),
        ("smart_call", "smart_call", "0507 안심번호", "0507 안심번호가 미적용 상태입니다."),
        ("coupon", "coupon", "쿠폰·혜택", "쿠폰이 등록되어 있지 않습니다. 간단한 혜택 쿠폰을 추가해 보세요."),
        ("news", "news", "새소식 공지", "최근 새소식 공지가 없습니다. 주 1회 이상 소식을 올리면 좋습니다."),
    ]
    for _, key, label, todo_msg in toggles:
        bv = bool(b.get(key)) if b else None
        av = bool(a.get(key))
        b_txt = ("사용" if bv else "미사용") if bv is not None else "-"
        a_txt = "사용" if av else "미사용"
        if bv is False and av is True:
            improved.append(f"'{label}' 기능이 새로 켜졌습니다.")
            add_row(label, b_txt, a_txt, "up")
        elif not av:
            pending.append(todo_msg)
            add_row(label, b_txt, a_txt, "warn")
        else:
            add_row(label, b_txt, a_txt, "ok")

    # 5. 대표키워드
    akw = a.get("keywords") or []
    bkw = b.get("keywords") or []
    if akw or bkw:
        add_row("대표키워드", f"{len(bkw)}개" if b else "-", f"{len(akw)}개 ({', '.join(akw[:5])})", "up" if (b and len(akw) > len(bkw)) else ("ok" if len(akw) >= 5 else "warn"))
        if b and len(akw) > len(bkw):
            improved.append(f"대표키워드가 {len(bkw)}개 → {len(akw)}개로 보완되었습니다.")
        if len(akw) < 5:
            pending.append(f"대표키워드가 {len(akw)}개뿐입니다. 5개 꽉 채워 특징 중심으로 설정해야 합니다.")

    # 6. 업체 소개글
    bdl, adl = b.get("desc_len", 0), a.get("desc_len", 0)
    if adl or bdl:
        add_row("소개글 길이", f"{bdl}자" if b else "-", f"{adl}자", "up" if (b and adl > bdl + 50) else ("ok" if adl >= 300 else "warn"))
        if b and adl > bdl + 50:
            improved.append(f"업체 소개글이 {bdl}자 → {adl}자로 보강되었습니다.")
        if adl < 300:
            pending.append(f"소개글이 {adl}자로 짧습니다. 특징·위치·이용 안내를 300자 이상 적어 주세요.")

    return {"improved": improved, "pending": pending, "rows": rows, "before": b, "after": a}


def list_items() -> list[dict]:
    data = _load_all()
    out = []
    for item in data["items"]:
        enr = dict(item)
        enr["schedule"] = _week_dates(item.get("start_date") or "")
        before_raw = _read_json_safe(item.get("before_path"))
        after_raw = _read_json_safe(item.get("latest_path"))
        enr["diff"] = build_diff(before_raw, after_raw)
        out.append(enr)
    return out


def _read_json_safe(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def upsert_item(payload: dict) -> dict:
    data = _load_all()
    items = data["items"]
    cid = (payload.get("id") or "").strip() or uuid.uuid4().hex[:8]
    existing = next((x for x in items if x.get("id") == cid), None)
    if existing is None:
        item = {
            "id": cid,
            "name": (payload.get("name") or "").strip() or "신규 업체",
            "place_url": (payload.get("place_url") or "").strip(),
            "keyword": (payload.get("keyword") or "").strip(),
            "phone": (payload.get("phone") or "").strip(),
            "start_date": (payload.get("start_date") or _dt.date.today().isoformat())[:10],
            "before_path": (payload.get("before_path") or "").strip(),
            "latest_path": (payload.get("latest_path") or "").strip(),
            "weeks": _default_weeks(),
            "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        }
        items.insert(0, item)
    else:
        for k in ("name", "place_url", "keyword", "phone", "start_date", "before_path", "latest_path"):
            if k in payload and payload[k] is not None:
                existing[k] = str(payload[k]).strip()
        if isinstance(payload.get("weeks"), dict):
            wks = existing.setdefault("weeks", _default_weeks())
            for w in [str(i) for i in range(1, 9)]:
                wks.setdefault(w, {"done": False, "called_at": "", "blocked": "", "next_todo": "", "memo": "", "checks": {}})
                if isinstance(payload["weeks"].get(w), dict):
                    wks[w] = {**wks.get(w, {}), **payload["weeks"][w]}
        item = existing
    _save_all(data)
    return next(x for x in list_items() if x["id"] == cid)


def delete_item(cid: str) -> bool:
    data = _load_all()
    before = len(data["items"])
    data["items"] = [x for x in data["items"] if x.get("id") != cid]
    if len(data["items"]) != before:
        _save_all(data)
        return True
    return False


def start_recheck(cid: str) -> dict:
    """선택된 1개월 관리 업체의 현재 플레이스를 다시 수집해 latest_path에 저장하고 전·후를 갱신한다."""
    data = _load_all()
    item = next((x for x in data["items"] if x.get("id") == cid), None)
    if not item:
        raise ValueError("등록된 1개월 관리 업체를 찾을 수 없습니다.")
    url = (item.get("place_url") or "").strip()
    if not url:
        raise ValueError("네이버 플레이스 주소가 비어 있습니다. 주소를 먼저 입력해 주세요.")

    job = diag.new_job("weekly_recheck", item_id=cid)

    def work():
        diag.job_log(job, f"{item['name']} 현재 플레이스 상태를 다시 수집합니다.")
        facts = collector.collect(
            place_url=url,
            name=item.get("name") or "",
            keyword=item.get("keyword") or "",
            log=lambda m: diag.job_log(job, m),
            mode="care",
        )
        fname = safe_filename(item.get("name") or facts.get("name") or cid)
        outdir = config.OUTPUT / fname
        outdir.mkdir(parents=True, exist_ok=True)
        snap_path = outdir / f"weekly_{_dt.datetime.now():%Y%m%d_%H%M%S}.json"
        snap_path.write_text(json.dumps({"name": item.get("name"), "date": _dt.date.today().isoformat(), "data": facts}, ensure_ascii=False, indent=2), encoding="utf-8")

        # latest_path 업데이트 (before_path가 비어 있으면 첫 수집을 기준으로 저장)
        d_all = _load_all()
        target = next((x for x in d_all["items"] if x.get("id") == cid), None)
        if target:
            if not target.get("before_path"):
                target["before_path"] = str(snap_path)
            target["latest_path"] = str(snap_path)
            _save_all(d_all)

        diag.job_done(job, {"item_id": cid, "latest_path": str(snap_path)})

    diag.run_bg(job, work)
    return job
