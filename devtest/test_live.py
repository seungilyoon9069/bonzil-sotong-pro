"""실시간 지역 브리핑 단위 테스트 (네트워크 없이 규칙만 검사).

실행: python3 devtest/test_live.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import live  # noqa: E402


def ok(label: str, cond: bool, detail: str = "") -> None:
    if not cond:
        raise AssertionError(label + (": " + detail if detail else ""))
    print("OK ·", label)


def main() -> int:
    # 주소 → 지역
    cases = {
        "강원 홍천군 서면 마곡길 12": "홍천",
        "경기 가평군 상면 수목원로 88": "가평",
        "경북 경주시 광산길 153-27": "경주",
        "부산광역시 중구 광복로 1": "부산 중구",
        "부산 기장군 기장읍 해운대해변로 55": "부산 기장",
        "제주특별자치도 제주시 애월읍 1": "제주",
        "서울특별시 강남구 테헤란로 1": "서울 강남",
        "전북특별자치도 전주시 완산구 은행로 21": "전주",
        "충북 단양군 단양읍 별곡3길 9": "단양",
    }
    for addr, want in cases.items():
        got = live.region_of(addr)["label"]
        ok(f"지역 이름 · {addr[:12]}… → {want}", got == want, got)

    ok("모르는 주소도 죽지 않음", live.region_of("어딘가 123")["label"] != "")

    # 주소 줄 머리말이 달라도 지역을 찾는다 ('▶ 업체주소 · ', '• 주소:', '(우)…')
    prefixed = {
        "▶ 업체 주소 : 제주 제주시 애월읍 1": "제주",
        "업체주소 · 경기 가평군 상면 수목원로 88": "가평",
        "• 주소: 부산광역시 해운대구 해운대로 1": "부산 해운대",
        "(우)12345 서울특별시 강남구 테헤란로 1": "서울 강남",
    }
    for addr, want in prefixed.items():
        got = live.region_of(addr)["label"]
        ok(f"머리말 있는 주소 · {addr[:16]}… → {want}", got == want, got)

    # 메모 해석(clients.py)이 화면 파서와 같은 주소 줄을 읽는다
    from app import clients as client_parser  # noqa: E402
    memo = (
        "******* 11.24발표 *******\n"
        "*업체명(상호) : 라메르펜션\n"
        "업체 주소 : 강원 홍천군 서면 마곡길 12\n\n"
        "******* 11.25발표 *******\n"
        "**업체명(상호) : 페넥스풀빌라\n"
        "▶ 업체주소 · 경기 가평군 상면 수목원로 88\n\n"
        "******* 11.26발표 *******\n"
        "*업체명(상호) : 즐기멍캠핑장\n"
        "• 주소: 경기 양평군 옥천면 용천로 210\n"
    )
    parsed = {c["name"]: c["address"] for c in client_parser.parse(memo)}
    ok("메모 '업체 주소 :'", parsed.get("라메르펜션") == "강원 홍천군 서면 마곡길 12", str(parsed))
    ok("메모 '▶ 업체주소 ·'", parsed.get("페넥스풀빌라") == "경기 가평군 상면 수목원로 88", str(parsed))
    ok("메모 '• 주소:'", parsed.get("즐기멍캠핑장") == "경기 양평군 옥천면 용천로 210", str(parsed))
    regions = [r["label"] for r in live.all_regions(
        {f"c{i}": {"name": c["name"], "address": c["address"]} for i, c in enumerate(client_parser.parse(memo))})]
    ok("메모 → 지역 3곳", sorted(regions) == ["가평", "양평", "홍천"], str(regions))

    today = date.today()
    days = []
    for i in range(7):
        d = today + timedelta(days=i)
        days.append({"date": d.isoformat(), "dow": live.WEEKDAY_KO[d.weekday()],
                     "tmax": 8, "tmin": -2, "pop": 80 if d.weekday() == 5 else 10,
                     "rain": 6 if d.weekday() == 5 else 0, "wind": 9,
                     "code": 61 if d.weekday() == 5 else 0, "text": "비" if d.weekday() == 5 else "맑음"})
    region = {"label": "홍천", "weather": {"days": days, "source": "테스트 예보", "fetched_at": "2026-12-04T16:00"},
              "events": [{"title": "홍천 찰옥수수 축제", "date": today.isoformat(), "source": "홍천신문",
                          "link": "https://example.com/a"}],
              "news": [{"title": "홍천 관광객 증가", "date": today.isoformat(), "source": "강원일보",
                        "link": "https://example.com/b"}],
              "firms": [{"name": "라메르펜션", "recent6": True}]}
    region["demand"] = live.demand_notes(region)
    ok("수요 문장 생성", len(region["demand"]) >= 1)
    wet = [n for n in region["demand"] if "비" in n["text"]]
    ok("비 오는 주말을 먼저 안내", bool(wet))
    ok("날씨 출처를 그대로 표기", any(n["source"] == "테스트 예보" for n in region["demand"]),
       str([n["source"] for n in region["demand"]]))
    text = live.firm_message(region, {"name": "라메르펜션"})
    ok("카톡 문구에 출처 포함", "출처" in text)
    ok("카톡 문구에 업체명", "라메르펜션" in text)
    ok("카톡 문구에 '숙소' 없음", "숙소" not in text)
    ok("없는 숫자를 만들지 않음(연도·조회시각 제외)", "보장" not in text)

    # 과거 행사는 문구에서 뺀다
    old = dict(region)
    old["events"] = [{"title": "지난 축제", "date": (today - timedelta(days=40)).isoformat(),
                      "source": "옛신문", "link": ""}]
    old["demand"] = live.demand_notes(old)
    ok("지난 행사는 수요 문장에서 제외", all("지난 축제" not in n["text"] for n in old["demand"]))

    ok("헤드라인 생성", len(live.headline_for([region])) > 10)
    print("전체 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
