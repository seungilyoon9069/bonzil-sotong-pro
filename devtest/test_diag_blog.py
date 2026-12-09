"""진단 리포트 9쪽(블로그탭 노출) 구성 테스트.

실행:  python devtest/test_diag_blog.py
  · blog_exposure 없음(예전 JSON)  → 9쪽에 '0건 (확인 안 됨)' + 확인 대상 키워드
  · 노출 0건(확인은 함)            → 9쪽에 '20위 내 없음'
  · 노출 6건(캡처 4장)             → 9쪽에 순위 표 + 캡처 2열 그리드 + 나머지 안내
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, promptkit, report, template  # noqa: E402

SHOT_DIR = ROOT / "devtest" / "shots"
SAMPLE_SHOTS = [SHOT_DIR / "two_1.jpg", SHOT_DIR / "two_2.jpg",
                SHOT_DIR / "two_3.jpg", SHOT_DIR / "blog_tab_test.jpg"]


def base_facts() -> dict:
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    facts["competitors"]["area_exposure"] = [
        {"keyword": "경주독채펜션", "rank": 12, "booking_rank": 4, "monthly_volume": 2900},
        {"keyword": "경주펜션", "rank": 38, "booking_rank": None, "monthly_volume": 8100},
        {"keyword": "불국사펜션", "rank": None, "booking_rank": None, "monthly_volume": 1200},
        {"keyword": "경주대가족펜션", "rank": 21, "booking_rank": 9, "monthly_volume": 900},
        {"keyword": "경주대인원펜션", "rank": None, "booking_rank": None, "monthly_volume": 700},
    ]
    return facts


def facts_with_hits(n_hits: int, n_shots: int) -> dict:
    facts = base_facts()
    hits, shots = [], {}
    for i in range(1, n_hits + 1):
        key = f"blog_{i}" if i <= n_shots else ""
        if key:
            shots[key] = str(SAMPLE_SHOTS[(i - 1) % len(SAMPLE_SHOTS)])
        hits.append({
            "keyword": f"경주 독채펜션{i}" if i > 1 else "경주독채펜션",
            "rank": i * 2 - 1,
            "title": f"경주 독채 펜션 후기, 불국사 근처 조용한 마당 있는 집 {i}",
            "author": "여행하는가족",
            "url": f"https://blog.naver.com/tripfam/22310{i:04d}",
            "match_type": "공식 블로그" if i == 1 else "체험단",
            "shot_key": key, "checked": 20, "matched_count": 1,
        })
    for kw in ("경주펜션", "불국사펜션"):
        hits.append({"keyword": kw, "rank": None, "title": "", "author": "", "url": "",
                     "match_type": "", "shot_key": "", "checked": 20, "matched_count": 0})
    facts["blog_exposure"] = hits
    facts["screenshots"] = dict(facts.get("screenshots") or {}, **shots)
    return facts


def facts_zero_checked() -> dict:
    facts = base_facts()
    facts["blog_exposure"] = [
        {"keyword": k, "rank": None, "title": "", "author": "", "url": "",
         "match_type": "", "shot_key": "", "checked": 20, "matched_count": 0}
        for k in ("경주독채펜션", "경주펜션", "불국사펜션")
    ]
    return facts


def old_report() -> dict:
    return json.loads((config.SAMPLES / "gyeongju_report.json").read_text(encoding="utf-8"))


def main() -> int:
    ok = True
    settings = config.public_settings()
    cases = [
        ("no_data", base_facts(), 9, ["0건", "확인 안 됨", "왜 블로그탭을 보나"]),
        ("zero", facts_zero_checked(), 9, ["20위 내 없음", "보강 방향"]),
        ("hits", facts_with_hits(6, 6), 9, ["6건", "블로그탭 1위", "나머지 2건"]),
    ]
    for tag, facts, want_pages, needles in cases:
        rep = old_report()  # blog_comment 없는 예전 진단 JSON
        if tag == "hits":   # AI가 소견을 쓴 경우도 함께 확인
            rep["blog_comment"] = ("대표 키워드 '경주독채펜션'에서 1위, '경주 독채펜션2'에서 3위로 20위 안에 노출되고 있습니다. "
                                   "'경주펜션', '불국사펜션'은 아직 블로그탭에서 비어 있어 이 두 키워드를 중심으로 체험단·기자단 후기를 붙이면 "
                                   "플레이스 밖 검색 유입이 함께 늘어납니다.")
        rep, warns = promptkit.validate(rep, facts)
        data = template.normalize(rep, facts, settings)
        pages = template.build_pages(data)
        print(f"[{tag}] pages={len(pages)} warns={len(warns)}")
        ok &= len(pages) == want_pages
        ok &= "9 / 9" in pages[-1]
        ok &= "네이버 블로그탭 상위 20위 노출 현황" in pages[-1]
        for n in needles:
            if n not in pages[-1]:
                print("   MISSING:", n)
                ok &= False
        ok &= "숙소" not in pages[-1]
        if tag == "hits":
            ok &= pages[-1].count("<img") == 4
            ok &= "대표 키워드 '경주독채펜션'에서 1위" in pages[-1]
            ok &= "'경주독채펜션' 1위" in pages[-1] or "경주독채펜션" in pages[-1]
        # 8쪽 키워드 표도 데이터로 채워지는지
        ok &= "불국사펜션" in pages[-2]
        meta = report.generate(facts, rep, settings, log=lambda m: None)
        print(f"   pdf={bool(meta['pdf'])} images={len(meta['images'])} labels={meta['page_labels'][-1]}")
        ok &= bool(meta["pdf"]) and len(meta["images"]) == 9
        ok &= meta["page_labels"][-1] == "9쪽 블로그노출"
        src = Path(meta["folder"]) / "9쪽_블로그노출.png"
        if src.exists():
            shutil.copy2(src, SHOT_DIR / f"diag_blog_{tag}.png")

    # 프롬프트에 블로그탭 요약이 들어가는지(수집 유무 구분)
    p_hits = promptkit.build_prompt(facts_with_hits(3, 3), settings)
    p_none = promptkit.build_prompt(json.loads(
        (config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8")), settings)
    ok &= '"블로그탭_노출"' in p_hits and '"노출_건수": 3' in p_hits and "9쪽" in p_hits
    ok &= "이번 수집에서 블로그탭(상위 20위) 확인을 실행하지 않았음" in p_none
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
