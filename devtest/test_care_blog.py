"""관리 리포트 구성 테스트 — 블로그탭 20위권 노출 캡처 수에 따라 4~7쪽.

실행:  python devtest/test_care_blog.py
  · 노출 0건            → 4쪽
  · 노출 캡처 1~2장      → 5쪽
  · 노출 캡처 3~6장      → 6쪽 (4쪽 표+2장 / 5쪽 2열 그리드+코멘트)
  · 노출 캡처 7~8장      → 7쪽 (블로그 쪽 2장 추가)

※ 실제 수집은 상위 1~2장만 찍는다(`collector.BLOG_SHOT_LIMIT = 2`) → 보통 5쪽.
   캡처가 더 많은 예전 collected.json 도 깨지지 않는지 3~8장 구성을 함께 확인한다.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import care, collector, config  # noqa: E402

SHOT_DIR = ROOT / "devtest" / "shots"
SAMPLE_SHOTS = [SHOT_DIR / "two_1.jpg", SHOT_DIR / "two_2.jpg", SHOT_DIR / "two_3.jpg"]
WORK = SHOT_DIR / "_multi"


def sample_shot(n: int) -> Path | None:
    """샘플 캡처를 돌려 쓰며 n장을 만든다(없으면 None)."""
    have = [p for p in SAMPLE_SHOTS if p.exists()]
    if not have:
        return None
    WORK.mkdir(parents=True, exist_ok=True)
    dst = WORK / f"blog_{n}.jpg"
    shutil.copy2(have[(n - 1) % len(have)], dst)
    return dst


def fake_facts(n_shots: int) -> dict:
    """n_shots 만큼 20위권 노출 캡처가 있는 수집 데이터."""
    hits, shots = [], {}
    for i in range(1, n_shots + 1):
        src = sample_shot(i)
        key = f"blog_{i}" if src else ""
        if src:
            shots[key] = str(src)
        hits.append({
            "keyword": f"대구 독채펜션{i}" if i > 1 else "대구 독채펜션",
            "rank": i, "title": f"대구 독채 펜션 여백, 옻골마을 200평 프라이빗 단체 {i}",
            "author": "소소한행복:D", "url": f"https://blog.naver.com/bwowd/2245099{i:03d}",
            "match_type": "공식 블로그", "shot_key": key, "checked": 20, "matched_count": 1,
        })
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
        "blog_exposure": hits if n_shots else [
            {"keyword": "대구 독채펜션", "rank": None, "title": "", "author": "", "url": "",
             "match_type": "", "shot_key": "", "checked": 20, "matched_count": 0},
            {"keyword": "대구 한옥펜션", "rank": None, "title": "", "author": "", "url": "",
             "match_type": "", "shot_key": "", "checked": 20, "matched_count": 0},
        ],
        "market": {}, "kakao": {}, "google": {}, "homepage_audit": {},
        "screenshots": shots, "errors": [],
    }


def main() -> int:
    ok = True
    # 수집 단계는 상위 1~2장만 캡처한다(사용자 지시: "사진은 한 두장이면 되고 상위에 있는걸 보여주게")
    print(f"[수집 기준] BLOG_SHOT_LIMIT={collector.BLOG_SHOT_LIMIT}")
    ok &= collector.BLOG_SHOT_LIMIT == 2
    cases = [(0, 4), (2, 5), (4, 6), (8, 7)]
    reports = {}
    for n_shots, want_pages in cases:
        facts = fake_facts(n_shots)
        report, warns = care.validate({}, facts)
        pages = care.build_pages(facts, report, config.public_settings())
        names = care.page_names(facts)
        print(f"[캡처 {n_shots}장] pages={len(pages)} names={names} warns={warns}")
        ok &= len(pages) == want_pages == len(names)
        if n_shots:
            ok &= "블로그탭" in care.build_prompt(facts, {})
            ok &= bool(report["blog_comment"]) and "블로그탭" in report["kakao_message"]
            ok &= f"{want_pages} / {want_pages}" in pages[-1]
            # 캡처는 한 장도 빠지지 않는다
            covered = sum(p.count("블로그탭 ") for p in pages if "블로그탭 " in p)
            ok &= covered >= n_shots
            if n_shots >= 4:
                ok &= "블로그노출2" in " ".join(names)
                ok &= "블로그탭 노출 코멘트" in pages[-2]      # 마지막 블로그 쪽에 코멘트
        else:
            ok &= "블로그탭" not in care.build_prompt(facts, {})
            ok &= report["blog_comment"] == ""
            ok &= all("블로그탭" not in p for p in pages)
            ok &= "4 / 4" in pages[-1]
        reports[n_shots] = (facts, report)

    # 실제 PDF·PNG 생성
    for n_shots, want_pages in cases:
        facts, report = reports[n_shots]
        meta = care.generate(facts, report, config.public_settings())
        labels = meta.get("page_labels") or []
        print(f"[캡처 {n_shots}장] pdf={bool(meta['pdf'])} images={len(meta['images'])} labels={labels}")
        ok &= bool(meta["pdf"]) and len(meta["images"]) == want_pages == len(labels)
        for i, img in enumerate(meta["images"], 1):
            dst = SHOT_DIR / f"care_multi{n_shots}_{i}.png"
            shutil.copy2(img, dst)
        (SHOT_DIR / f"care_multi{n_shots}_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
