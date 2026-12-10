"""숙박업 외 일반 업종(스튜디오·음식점·방역 등) 진단/관리 리포트 지원 테스트."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import care, geo, promptkit, rank_tracker, template
from app.util import is_lodging, search_category


def test_is_lodging_and_search_category():
    assert is_lodging({"category": "펜션"}) is True
    assert is_lodging({"category": "민박", "business_type": "accommodation"}) is True
    assert is_lodging({"category": "캠핑,야영장"}) is True
    assert is_lodging({"category": "베이비스튜디오", "business_type": "place"}) is False
    assert is_lodging({"category": "한식,육류", "business_type": "restaurant"}) is False
    assert is_lodging({"category": "소독,방역", "business_type": "place"}) is False

    assert search_category({"category": "민박", "business_type": "accommodation"}) == "펜션"
    assert search_category({"category": "베이비스튜디오", "business_type": "place"}) == "베이비스튜디오"
    assert search_category({"category": "한식,육류", "business_type": "restaurant"}) == "한식"


def test_non_lodging_rank_keywords_and_geo():
    studio = {
        "name": "베이비스튜디오 봄",
        "category": "베이비스튜디오",
        "business_type": "place",
        "road_address": "서울 강남구 논현로 100",
        "keywords": ["만삭사진", "아기사진", "가족사진"],
    }
    kws = rank_tracker.extract_keywords(studio)
    assert any("베이비스튜디오" in k for k in kws), kws
    assert not any("펜션" in k or "숙소" in k for k in kws), kws

    q = geo.queries_for({"place": studio, "input": {}})
    assert "베이비스튜디오" in q["local"]
    assert "펜션" not in q["local"]


def test_non_lodging_prompt_and_template_pages():
    studio = {
        "name": "베이비스튜디오 봄",
        "category": "베이비스튜디오",
        "business_type": "place",
        "road_address": "서울 강남구 논현로 100",
        "keywords": ["만삭사진", "아기사진"],
        "review_visitor": 120,
        "photo_total": 40,
    }
    facts = {
        "place": studio,
        "input": {"keyword": "강남 베이비스튜디오"},
        "competitors": {"items": [], "stats": {}},
        "blog_exposure": [],
    }
    p = promptkit.build_prompt(facts, {"company": "(주)본질을 더하다"})
    assert "[업종 안내 — 일반 업종]" in p
    assert "베이비스튜디오" in p

    report = {
        "score": {"total": 60, "grade": "C", "stages": [], "strengths": [], "weaknesses": []},
        "blog_comment": "블로그 보강이 필요합니다.",
    }
    data = template.normalize(report, facts, {"company": "(주)본질을 더하다"})
    assert data["meta"]["is_lodging"] is False
    pages = template.build_pages(data)
    joined = "\n".join(pages)
    assert "손님이 업체를 고르는 순서" in joined
    assert "경쟁 업체와 비교할 재료가" in joined
    assert "다른 업체로 빠지지 않습니다" in joined
    assert "손님이 펜션을 고르는" not in joined


def test_non_lodging_care_prompt():
    cafe = {
        "name": "카페 솔바람",
        "category": "카페,디저트",
        "business_type": "restaurant",
        "road_address": "경기 남양주시 별내동 10",
        "keywords": ["디저트카페", "브런치"],
    }
    facts = {"place": cafe, "area_exposure": [], "blog_exposure": []}
    cp = care.build_prompt(facts, {})
    assert "플레이스 마케팅 전문 회사" in cp
    assert "숙박업 표현을 절대 쓰지 말고" in cp


if __name__ == "__main__":
    test_is_lodging_and_search_category()
    test_non_lodging_rank_keywords_and_geo()
    test_non_lodging_prompt_and_template_pages()
    test_non_lodging_care_prompt()
    print("OK: all multi-industry tests passed")
