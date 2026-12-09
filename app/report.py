"""3단계 리포트 생성: HTML → PDF + 쪽별 PNG."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import browser, config, template
from .util import date_short, now, safe_filename

PAGE_NAMES = ["1쪽_표지", "2쪽_점수표", "3쪽_경쟁비교", "4쪽_문제점",
              "5쪽_AI검색", "6쪽_문안", "7쪽_체크리스트", "8쪽_키워드순위", "9쪽_블로그노출"]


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
    png_paths = [outdir / f"{(PAGE_NAMES[i] if i < len(PAGE_NAMES) else str(i + 1) + '쪽')}.png"
                 for i in range(len(pages))]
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
        "page_labels": [n.replace("_", " ") for n in PAGE_NAMES[:len(pages)]],
        "html": str(html_path),
        "render_mode": result["mode"],
        "errors": result["errors"],
        "generated_at": now().isoformat(),
        "date": date_short(),
    }
    (outdir / "result.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (outdir / "report_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    # 전·후 비교용 스냅샷 누적 저장
    hdir = outdir / "history"
    hdir.mkdir(exist_ok=True)
    snap_payload = {
        "saved_at": now().isoformat(),
        "date": date_short(),
        "name": name,
        "data": data,
    }
    stamp = now().strftime("%Y%m%d-%H%M%S")
    (hdir / f"{stamp}.json").write_text(json.dumps(snap_payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def _esc(s) -> str:
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _delta_badge(before: int, after: int, unit: str = "점") -> str:
    d = after - before
    if d > 0:
        return f'<span style="color:#15803d;font-weight:700">▲ +{d}{unit}</span>'
    if d < 0:
        return f'<span style="color:#b91c1c;font-weight:700">▼ {d}{unit}</span>'
    return '<span style="color:#64748b">변동 없음</span>'


def _extract_metrics(snap: dict) -> dict:
    d = snap.get("data") or {}
    sc = d.get("score") or {}
    funnel = d.get("funnel") or []
    rows = d.get("competitor_rows") or []
    by_label = {r.get("label"): (r.get("values") or [""])[0] for r in rows if isinstance(r, dict)}
    return {
        "name": snap.get("name") or d.get("business_name") or "진단 대상",
        "date": snap.get("date") or d.get("date") or "",
        "total": int(sc.get("total") or 0),
        "grade": str(sc.get("grade") or "-"),
        "funnel": [(f.get("stage") or "", int(f.get("got") or 0)) for f in funnel[:5]],
        "metrics": by_label,
    }


def generate_compare(before_snap: dict, after_snap: dict, settings: dict, log=print) -> dict:
    b = _extract_metrics(before_snap)
    a = _extract_metrics(after_snap)
    name = a["name"] or b["name"]
    fname = safe_filename(name)
    outdir = config.OUTPUT / fname
    outdir.mkdir(parents=True, exist_ok=True)
    fonts_dst = outdir / "fonts"
    fonts_dst.mkdir(exist_ok=True)
    for f in config.FONTS.glob("*.woff2"):
        if not (fonts_dst / f.name).exists():
            shutil.copy2(f, fonts_dst / f.name)

    author = f"{settings.get('company', '')} {settings.get('author_name', '')} {settings.get('author_title', '')}".strip()
    diff = a["total"] - b["total"]
    diff_txt = f"+{diff}점 상승" if diff > 0 else (f"{diff}점 변동" if diff < 0 else "동일")
    diff_color = "#15803d" if diff > 0 else ("#b91c1c" if diff < 0 else "#475569")

    funnel_rows = ""
    for i in range(max(len(b["funnel"]), len(a["funnel"]))):
        st = (a["funnel"][i][0] if i < len(a["funnel"]) else b["funnel"][i][0])
        bv = b["funnel"][i][1] if i < len(b["funnel"]) else 0
        av = a["funnel"][i][1] if i < len(a["funnel"]) else 0
        funnel_rows += f"<tr><td><b>{_esc(st)}</b></td><td style='text-align:center'>{bv} / 20</td><td style='text-align:center'><b>{av} / 20</b></td><td style='text-align:center'>{_delta_badge(bv, av)}</td></tr>"

    p1 = f"""
<section class="page" style="padding:36px 40px;font-family:'Pretendard',sans-serif">
  <div style="display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid #0f172a;padding-bottom:14px;margin-bottom:24px">
    <div>
      <div style="font-size:11px;letter-spacing:.12em;color:#64748b;font-weight:700">BEFORE &amp; AFTER COMPARISON REPORT</div>
      <h1 style="margin:6px 0 0;font-size:24px;color:#0f172a">{_esc(name)} · 자가 개선 전·후 비교</h1>
    </div>
    <div style="text-align:right;font-size:12px;color:#475569">
      <div>비교 기간: {_esc(b['date'])} → {_esc(a['date'])}</div>
      <div>{_esc(author)}</div>
    </div>
  </div>

  <div style="display:grid;grid-template-columns:1fr 80px 1fr;gap:14px;align-items:center;margin-bottom:26px">
    <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:14px;padding:20px;text-align:center">
      <div style="font-size:12px;color:#64748b;font-weight:600">개선 전 ({_esc(b['date'])})</div>
      <div style="font-size:38px;font-weight:800;color:#334155;margin:6px 0">{b['total']}<span style="font-size:16px;font-weight:600">점</span></div>
      <div style="display:inline-block;padding:3px 12px;border-radius:999px;background:#e2e8f0;color:#1e293b;font-size:13px;font-weight:700">{_esc(b['grade'])}등급</div>
    </div>
    <div style="text-align:center">
      <div style="font-size:24px;color:#94a3b8">→</div>
      <div style="font-size:13px;font-weight:800;color:{diff_color};margin-top:4px">{_esc(diff_txt)}</div>
    </div>
    <div style="background:#eff6ff;border:2px solid #2563eb;border-radius:14px;padding:20px;text-align:center">
      <div style="font-size:12px;color:#1d4ed8;font-weight:700">개선 후 ({_esc(a['date'])})</div>
      <div style="font-size:38px;font-weight:800;color:#1e3a8a;margin:6px 0">{a['total']}<span style="font-size:16px;font-weight:600">점</span></div>
      <div style="display:inline-block;padding:3px 12px;border-radius:999px;background:#2563eb;color:#fff;font-size:13px;font-weight:700">{_esc(a['grade'])}등급</div>
    </div>
  </div>

  <h3 style="font-size:15px;margin:0 0 10px;color:#0f172a">5단계 진단 점수 변화</h3>
  <table style="width:100%;border-collapse:collapse;font-size:13px">
    <thead>
      <tr style="background:#f1f5f9;border-top:2px solid #0f172a;border-bottom:1px solid #cbd5e1">
        <th style="padding:10px;text-align:left">단계</th>
        <th style="padding:10px;text-align:center">개선 전</th>
        <th style="padding:10px;text-align:center">개선 후</th>
        <th style="padding:10px;text-align:center">변화</th>
      </tr>
    </thead>
    <tbody>{funnel_rows}</tbody>
  </table>
</section>
"""

    watch_labels = ["대표 업종", "검색 순위", "방문자 리뷰", "블로그·카페 리뷰", "사진 수",
                    "0507 안심번호", "톡톡 상담", "네이버 예약", "쿠폰"]
    m_rows = ""
    for lb in watch_labels:
        bv = str(b["metrics"].get(lb, "-")).replace("__", "")
        av = str(a["metrics"].get(lb, "-")).replace("__", "")
        changed = (bv != av)
        badge = '<span style="color:#15803d;font-weight:700">변경·개선</span>' if changed else '<span style="color:#64748b">동일</span>'
        m_rows += f"<tr style='border-bottom:1px solid #e2e8f0'><td style='padding:9px 10px;font-weight:600'>{_esc(lb)}</td><td style='padding:9px 10px;color:#475569'>{_esc(bv)}</td><td style='padding:9px 10px;font-weight:700;color:#0f172a'>{_esc(av)}</td><td style='padding:9px 10px;text-align:center'>{badge}</td></tr>"

    p2 = f"""
<section class="page" style="padding:36px 40px;font-family:'Pretendard',sans-serif">
  <div style="border-bottom:2px solid #0f172a;padding-bottom:10px;margin-bottom:18px;display:flex;justify-content:space-between;align-items:center">
    <h2 style="margin:0;font-size:18px;color:#0f172a">{_esc(name)} · 주요 지표 전·후 세부 비교</h2>
    <span style="font-size:12px;color:#64748b">{_esc(b['date'])} → {_esc(a['date'])}</span>
  </div>
  <table style="width:100%;border-collapse:collapse;font-size:12.5px;margin-bottom:22px">
    <thead>
      <tr style="background:#f1f5f9;border-top:2px solid #0f172a;border-bottom:1px solid #cbd5e1">
        <th style="padding:10px;text-align:left;width:22%">진단 항목</th>
        <th style="padding:10px;text-align:left;width:33%">개선 전</th>
        <th style="padding:10px;text-align:left;width:33%">개선 후</th>
        <th style="padding:10px;text-align:center;width:12%">상태</th>
      </tr>
    </thead>
    <tbody>{m_rows}</tbody>
  </table>
  <div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;padding:16px;font-size:12.5px;line-height:1.6;color:#334155">
    <b style="color:#0f172a">다음 단계 안내</b><br>
    직접 개선하신 항목은 이미 플레이스 점수와 노출 기반에 반영되었습니다. 아직 '없음' 또는 '동일'로 남아 있는 항목(리뷰 축적, 주변 키워드 상위 노출, 예약 전환 동선)을 이어서 보완하시면 예약 유입이 한 단계 더 올라갑니다.
  </div>
</section>
"""

    pages = [p1, p2]
    doc = template.build_document(pages, f"{name} 전·후 비교 리포트")
    html_path = outdir / "compare.html"
    html_path.write_text(doc, encoding="utf-8")

    single_paths = []
    for i, page in enumerate(pages, 1):
        p = outdir / f"_cmp_page_{i}.html"
        p.write_text(template.build_single(page, f"{name} 비교 {i}쪽"), encoding="utf-8")
        single_paths.append(p)

    pdf_path = config.OUTPUT / f"{fname}_전후비교_리포트.pdf"
    png_paths = [outdir / "비교_1쪽_점수변화.png", outdir / "비교_2쪽_세부비교.png"]
    log("전·후 비교 PDF·이미지 생성 중")
    result = browser.render(html_path, pdf_path, png_paths, log=log, page_html_paths=single_paths)
    for p in single_paths:
        try:
            p.unlink()
        except Exception:
            pass
    return {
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
