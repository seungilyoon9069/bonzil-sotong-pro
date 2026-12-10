"""블로그탭 캡처 선정 순서 테스트 — 네트워크 없이 가짜 세션으로 확인한다.

실행:  python devtest/test_blog_shot_order.py

확인하는 것
  · 1단계에서 모든 키워드를 캡처 없이 먼저 읽는다(shot_path=None).
  · 2단계는 노출 순위가 높은 글부터 찍는다(입력 키워드 순서가 아님).
  · 상위 글이 캡처에 실패하면 다음 순위로 넘어가 최대 2장을 채운다.
  · 캡처는 최대 2장(BLOG_SHOT_LIMIT)까지만 시도한다.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import collector  # noqa: E402

RANKS = {"아산한옥펜션": 1, "아산독채펜션": 6, "송악 펜션": 9, "아산 펜션": 17, "확인불가": None}


class FakeSession:
    """blog_search_and_mark / blog_capture_hit 만 흉내 내는 세션."""

    def __init__(self, fail_captures: tuple[str, ...] = ()):
        self.fail = set(fail_captures)
        self.searches: list[tuple[str, object]] = []
        self.captures: list[tuple[str, int]] = []

    def blog_search_and_mark(self, kw, target, *, official_blog_ids=None,
                             address_hints=None, shot_path=None, limit=20):
        self.searches.append((kw, shot_path))
        rank = RANKS.get(kw)
        if not rank:
            return {"query": kw, "checked": 20, "matched": [], "best": None,
                    "screenshot": "", "note": ""}
        best = {"rank": rank, "title": f"{kw} 후기", "author": "테스터",
                "url": f"https://blog.naver.com/test/{rank}", "match_type": "체험단·리뷰",
                "blog_id": "test", "post_id": str(rank)}
        return {"query": kw, "checked": 20, "matched": [best], "best": best,
                "screenshot": "", "note": ""}

    def blog_capture_hit(self, kw, target, best, shot_path):
        self.captures.append((kw, int(best.get("rank") or 0)))
        if kw in self.fail:
            return {"screenshot": "", "note": "화면 목록이 늦게 떠서 읽지 못함",
                    "rank": best.get("rank")}
        p = Path(shot_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"\xff\xd8\xff" + b"0" * 5000)
        return {"screenshot": str(p), "note": "", "rank": best.get("rank")}


AREA = [{"keyword": k, "rank": 1, "monthly_volume": v} for k, v in
        [("아산한옥펜션", 1900), ("아산독채펜션", 880), ("송악 펜션", 300), ("아산 펜션", 200)]]
PLACE = {"name": "서담스테이", "road_address": "충남 아산시 송악면", "category": "펜션"}
WORK = ROOT / "devtest" / "shots" / "_order"


def run(fail_captures: tuple[str, ...] = ()) -> tuple[FakeSession, list[dict], dict]:
    bs = FakeSession(fail_captures)
    shots: dict[str, str] = {}
    out = collector._blog_exposure(bs, PLACE, AREA, "아산 펜션", "서담스테이",
                                   WORK, shots, log=lambda *_: None)
    return bs, out, shots


def main() -> int:
    ok = True

    bs, out, shots = run()
    caps = [k for k, _ in bs.captures]
    print(f"[정상] 1단계 캡처없음={all(p is None for _, p in bs.searches)} "
          f"캡처순서={bs.captures} shots={sorted(shots)}")
    ok &= all(p is None for _, p in bs.searches)          # 1단계는 캡처를 넘기지 않는다
    ok &= caps == ["아산한옥펜션", "아산독채펜션"]          # 순위 높은 순(입력 순서 아님)
    ok &= len(shots) == collector.BLOG_SHOT_LIMIT == 2

    bs, out, shots = run(("아산한옥펜션",))
    caps = [k for k, _ in bs.captures]
    print(f"[1위 실패] 캡처시도={bs.captures} shots={sorted(shots)}")
    ok &= caps[:2] == ["아산한옥펜션", "아산독채펜션"]      # 1위가 실패하면 다음 순위로
    ok &= len(shots) == 2                                   # 그래도 2장을 채운다
    ok &= [b["shot_key"] for b in out if b["keyword"] == "송악 펜션"] == ["blog_2"]

    bs, out, shots = run(("아산한옥펜션", "아산독채펜션", "송악 펜션", "아산 펜션"))
    print(f"[전부 실패] 캡처시도={len(bs.captures)}장 shots={len(shots)}장")
    ok &= len(bs.captures) <= collector.BLOG_SHOT_TRIES     # 실패가 이어져도 시도 횟수 제한
    ok &= not shots

    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
