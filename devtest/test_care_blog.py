"""관리 리포트 구성 테스트 — 블로그탭 20위권 노출이 있을 때 5쪽 / 없을 때 4쪽.

실행:  python devtest/test_care_blog.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import care, config  # noqa: E402

SHOT_SRC = ROOT / "devtest" / "shots" / "blog_tab_test.jpg"


def fake_facts(hits: bool, shot: Path | None) -> dict:
    shots = {}
    if hits and shot and shot.exists():
        shots["blog_1"] = str(shot)
    return {
        "input": {"business_name": "여백", "keyword": "대구 독채펜션", "homepage_url": ""},
        "place": {
            "name": "여백",
            "category": "펜션",
            "road_address": "대구광역시 동구 둔산동",
            "review_visitor": 128,
            "review_blog_cafe": 214,
            "photo_total": 96,
            "keywords": ["독채펜션", "단체펜션", "한옥펜션", "노래방", "바베큐"],
            "booking": {"exists": True, "url": "https://m.booking.naver.com/booking/3/bizes/1"},
            "talktalk": True,
            "naver_blog": "https://blog.naver.com/bwowd",
        },
        "competitors": {
            "keyword": "대구 독채펜션",
            "rank_of_target": 2,
            "top": [],
            "area_exposure": [
                {"keyword": "대구 독채펜션", "rank": 2, "booking_rank": 1, "monthly_volume": 1900},
                {"keyword": "대구 한옥펜션", "rank": 6, "booking_rank": 3, "monthly_volume": 880},
            ],
        },
        "blog_exposure": [
            {"keyword": "대구 독채펜션", "rank": 3 if hits else None,
             "title": "대구 독채 펜션 여백, 옻골마을 200평 프라이빗 단체" if hits else "",
             "author": "소소한행복:D" if hits else "", "url": "https://blog.naver.com/bwowd/224509962051" if hits else "",
             "match_type": "공식 블로그" if hits else "", "shot_key": "blog_1" if hits else "",
             "checked": 20, "matched_count": 1 if hits else 0},
            {"keyword": "대구 한옥펜션", "rank": None, "title": "", "author": "", "url": "",
             "match_type": "", "shot_key": "", "checked": 20, "matched_count": 0},
        ],
        "market": {}, "kakao": {}, "google": {}, "homepage_audit": {},
        "screenshots": shots, "errors": [],
    }


def main() -> int:
    shot = SHOT_SRC if SHOT_SRC.exists() else None
    ok = True

    # ── 1) 20위권 노출 있음 → 5쪽
    facts = fake_facts(True, shot)
    report, warns = care.validate({}, facts)
    pages = care.build_pages(facts, report, config.public_settings())
    names = care.page_names(facts)
    print("[노출 있음] pages:", len(pages), names, "| warns:", warns)
    ok &= len(pages) == 5 and names == care.CARE_PAGE_NAMES
    ok &= "블로그탭" in care.build_prompt(facts, {})
    ok &= "블로그탭" in report["kakao_message"] and bool(report["blog_comment"])
    ok &= "3위" in pages[3] and "네이버 블로그탭 상위 노출 현황" in pages[3]
    ok &= "5 / 5" in pages[4] and "4 / 5" in pages[3]

    # ── 2) 20위권 노출 없음 → 4쪽 + 블로그 언급 금지
    facts2 = fake_facts(False, None)
    report2, warns2 = care.validate({}, facts2)
    pages2 = care.build_pages(facts2, report2, config.public_settings())
    names2 = care.page_names(facts2)
    prompt2 = care.build_prompt(facts2, {})
    print("[노출 없음] pages:", len(pages2), names2, "| warns:", warns2)
    ok &= len(pages2) == 4 and names2 == care.CARE_PAGE_NAMES_NO_BLOG
    ok &= "블로그탭" not in prompt2
    ok &= report2["blog_comment"] == ""
    ok &= "블로그탭" not in report2["kakao_message"]
    ok &= all("블로그탭" not in p for p in pages2)
    ok &= "4 / 4" in pages2[3] and "3 / 4" in pages2[2]

    # ── 3) 실제 PDF·PNG 생성 (두 경우)
    for label, f, r in (("hits", facts, report), ("nohit", facts2, report2)):
        meta = care.generate(f, r, config.public_settings())
        print(f"[{label}] pdf:", bool(meta["pdf"]), "images:", [Path(p).name for p in meta["images"]],
              "labels:", meta.get("page_labels"))
        ok &= bool(meta["pdf"]) and len(meta["images"]) == (5 if label == "hits" else 4)
        out = ROOT / "devtest" / "shots" / f"care_{label}_p_last.png"
        if meta["images"]:
            shutil.copy2(meta["images"][-1], out)
        (ROOT / "devtest" / "shots" / f"care_{label}_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
