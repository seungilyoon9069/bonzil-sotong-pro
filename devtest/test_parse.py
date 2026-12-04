"""오프라인 단위 테스트: JSON 파싱, 지도 파싱, 템플릿 기본값.

실행: python devtest/test_parse.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, geo, maps, promptkit, template  # noqa: E402
from app.util import parse_json_loose, extract_json_object  # noqa: E402


def test_json():
    assert parse_json_loose('{"a": 1}')["a"] == 1
    assert parse_json_loose('```json\n{"a": 2}\n```')["a"] == 2
    assert parse_json_loose('설명입니다.\n{"a": 3, "b": {"c": "}"}}\n끝')["a"] == 3
    raw = 'window.__APOLLO_STATE__ = {"x": {"y": 1}};window.foo()'
    i = raw.find("window.__APOLLO_STATE__")
    assert json.loads(extract_json_object(raw, raw.find("{", i)))["x"]["y"] == 1
    print("JSON 파싱 OK")


def test_google():
    text = "\n".join([
        "검색 결과", "휴펜션", "휴펜션", "리뷰 없음", "홈스테이 · 광산길 153-27",
        "경로", "다른 업체", "4.9(20)", "3성급 호텔", "+82 2-000-0000",
    ])
    r = maps.parse_google_text(text, "경주휴펜션", "경북 경주시 광산길 153-27")
    assert r["found"] and r["name"] == "휴펜션" and r["category"] == "홈스테이"
    assert r["reviews"] == "0"
    print("구글 지도 파싱 OK")


def test_template_defaults():
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    # AI 결과가 거의 비어 있어도 7쪽이 만들어져야 한다.
    data = template.normalize({"score": {"total": 40}}, facts, config.public_settings())
    pages = template.build_pages(data)
    assert len(pages) == 7
    assert "경주휴펜션" in pages[0]
    print("템플릿 기본값 OK")


def test_geo():
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    rows = geo.homepage_rows(facts) or geo.place_geo_rows(facts)
    assert rows and all("label" in r and "judge" in r for r in rows)
    d = geo.dropout(facts)
    assert d["citation"]["items"] and d["map"]["items"]
    q = geo.queries_for(facts)
    assert q["local"] and q["brand"]
    print("GEO 판정 OK", len(rows), "항목")


def test_prompt():
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    p = promptkit.build_prompt(facts, config.public_settings())
    assert "JSON" in p and "수집 사실" in p and len(p) > 2000
    obj, warns = promptkit.validate({"score": {"total": 99, "grade": "A"},
                                     "funnel": [{"got": 5}] * 5}, facts)
    assert obj["score"]["total"] == 25 and obj["score"]["grade"] == "E"
    assert warns
    print("프롬프트·검증 OK", len(p), "자")


if __name__ == "__main__":
    test_json()
    test_google()
    test_template_defaults()
    test_geo()
    test_prompt()
    print("전체 통과")
