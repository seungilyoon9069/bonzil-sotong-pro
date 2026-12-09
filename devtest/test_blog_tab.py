"""블로그탭 상위 노출 확인·강조 캡처 테스트.

실행:  python devtest/test_blog_tab.py [키워드] [업체명]
예:    python devtest/test_blog_tab.py "대구 독채펜션" "여백"
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import browser  # noqa: E402

OUT = Path(__file__).resolve().parent / "shots"


def main() -> int:
    keyword = sys.argv[1] if len(sys.argv) > 1 else "대구 독채펜션"
    name = sys.argv[2] if len(sys.argv) > 2 else "여백"
    OUT.mkdir(parents=True, exist_ok=True)
    shot = OUT / "blog_tab_test.jpg"
    with browser.BrowserSession(log=print) as bs:
        if not bs.ok:
            print("브라우저를 띄우지 못했습니다:", bs.note)
            return 1
        res = bs.blog_search_and_mark(
            keyword, name,
            official_blog_ids=["bwowd"],
            address_hints=["대구", "동구", "둔산동", "펜션", "독채"],
            shot_path=shot,
        )
    print(json.dumps({k: v for k, v in res.items() if k != "matched"}, ensure_ascii=False, indent=1))
    print("matched:", len(res["matched"]))
    for m in res["matched"][:5]:
        print(f"  {m['rank']}위 · {m['author']} · {m['title'][:60]} · {m['match_type']}")
    print("screenshot:", res["screenshot"])
    return 0 if res.get("checked") else 2


if __name__ == "__main__":
    raise SystemExit(main())
