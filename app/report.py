"""3단계 리포트 생성: HTML → PDF + 쪽별 PNG."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import browser, config, template
from .util import date_short, now, safe_filename

PAGE_NAMES = ["1쪽_표지", "2쪽_점수표", "3쪽_경쟁비교", "4쪽_문제점",
              "5쪽_AI검색", "6쪽_문안", "7쪽_체크리스트"]


def _copy_assets(facts: dict, outdir: Path) -> dict:
    """캡처를 리포트 폴더 assets/ 로 복사하고 상대 경로를 돌려준다."""
    shots = facts.get("screenshots") or {}
    if not shots:
        return {}
    adir = outdir / "assets"
    adir.mkdir(parents=True, exist_ok=True)
    mapping = {}
    for key, path in shots.items():
        p = Path(path)
        if not p.exists():
            continue
        dst = adir / f"{key}{p.suffix or '.jpg'}"
        try:
            shutil.copy2(p, dst)
            mapping[key] = f"assets/{dst.name}"
        except Exception:
            continue
    return mapping


def generate(facts: dict, report: dict, settings: dict, log=print) -> dict:
    name = (facts.get("place") or {}).get("name") or (facts.get("input") or {}).get("business_name") or "진단대상"
    fname = safe_filename(name)
    outdir = config.OUTPUT / fname
    outdir.mkdir(parents=True, exist_ok=True)

    log("리포트 자산 준비")
    facts = dict(facts)
    facts["figure_files"] = _copy_assets(facts, outdir)
    fonts_src = config.FONTS
    fonts_dst = outdir / "fonts"
    fonts_dst.mkdir(exist_ok=True)
    for f in fonts_src.glob("*.woff2"):
        if not (fonts_dst / f.name).exists():
            shutil.copy2(f, fonts_dst / f.name)

    data = template.normalize(report, facts, settings)
    pages = template.build_pages(data)
    doc = template.build_document(pages, f"{name} 네이버 플레이스 종합 진단")
    html_path = outdir / "report.html"
    html_path.write_text(doc, encoding="utf-8")

    single_paths = []
    for i, page in enumerate(pages, 1):
        p = outdir / f"_page_{i}.html"
        p.write_text(template.build_single(page, f"{name} {i}쪽"), encoding="utf-8")
        single_paths.append(p)

    pdf_path = config.OUTPUT / f"{fname}_진단리포트.pdf"
    png_paths = [outdir / f"{PAGE_NAMES[i]}.png" for i in range(len(pages))]
    log("PDF·이미지 생성 중 (Edge/Chrome 사용)")
    result = browser.render(html_path, pdf_path, png_paths, log=log, page_html_paths=single_paths)
    for p in single_paths:
        try:
            p.unlink()
        except Exception:
            pass

    if not result["pdf"]:
        log("PDF를 만들지 못했습니다. Edge/Chrome 설치와 실행 상태를 확인해 주세요.")
    log(f"PDF {'완료' if result['pdf'] else '실패'} · 이미지 {len(result['pngs'])}장")

    meta = {
        "name": name,
        "folder": str(outdir),
        "pdf": str(pdf_path) if result["pdf"] else "",
        "pdf_name": pdf_path.name,
        "images": [str(p) for p in png_paths if p.exists()],
        "image_folder": str(outdir),
        "html": str(html_path),
        "render_mode": result["mode"],
        "errors": result["errors"],
        "generated_at": now().isoformat(),
        "date": date_short(),
    }
    (outdir / "result.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (outdir / "report_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta
