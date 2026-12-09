"""샘플 데이터로 9쪽 HTML → PDF + PNG 를 만들고 결과를 검사한다.

실행: python devtest/test_render.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, report, template  # noqa: E402


def main() -> int:
    config.ensure_dirs()
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    rep = json.loads((config.SAMPLES / "gyeongju_report.json").read_text(encoding="utf-8"))

    data = template.normalize(rep, facts, config.public_settings())
    pages = template.build_pages(data)
    want = len(report.PAGE_NAMES)
    assert len(pages) == want, f"쪽 수가 {want}이 아닙니다: {len(pages)}"
    doc = template.build_document(pages, "테스트")
    assert doc.count('class="page') >= want
    print(f"HTML {want}쪽 렌더 OK")

    meta = report.generate(facts, rep, config.public_settings(), log=print)
    assert meta["pdf"], "PDF가 만들어지지 않았습니다."
    assert Path(meta["pdf"]).stat().st_size > 20_000, "PDF 용량이 너무 작습니다."
    assert len(meta["images"]) == want, f"이미지가 {want}장이 아닙니다: {len(meta['images'])}"

    from PIL import Image
    for p in meta["images"]:
        im = Image.open(p)
        assert abs(im.width / im.height - 210 / 297) < 0.02, f"A4 비율이 아닙니다: {p} {im.size}"
        assert im.width >= 1200, f"해상도가 낮습니다: {p} {im.size}"
    print("PDF", meta["pdf"], Path(meta["pdf"]).stat().st_size, "bytes")
    print(f"PNG {want}장 OK ·", Path(meta["images"][0]).parent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
