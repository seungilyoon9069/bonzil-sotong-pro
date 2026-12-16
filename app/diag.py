"""진단 리포트 생성기(기존 build/diagnosis-pc)를 소통달력 PRO 안으로 옮긴 API.

수집 → AI 진단 → 9쪽 PDF·PNG 흐름과 검증 규칙은 기존 프로그램 그대로다.
바뀐 것은 서버를 따로 띄우지 않고 이 앱의 한 포트(3458)에서 같이 돈다는 점뿐이다.
"""
from __future__ import annotations

import datetime as _dt
import json
import threading
import traceback
import uuid
from pathlib import Path

from . import ai, browser, care, collector, config, geo, promptkit, rank_tracker, report as report_mod
from .util import now, parse_json_loose

JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.RLock()


def new_job(kind: str, **extra) -> dict:
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "kind": kind, "status": "running", "log": [], "result": None,
           "error": "", "created": now().isoformat()}
    job.update(extra)
    with JOBS_LOCK:
        JOBS[jid] = job
    return job


def job_log(job: dict, msg: str) -> None:
    with JOBS_LOCK:
        job["log"].append(f"{now():%H:%M:%S}  {msg}")
        if len(job["log"]) > 400:
            del job["log"][:100]


def job_done(job: dict, result=None) -> None:
    with JOBS_LOCK:
        job["status"] = "done"
        job["result"] = result


def job_fail(job: dict, err: str) -> None:
    with JOBS_LOCK:
        job["status"] = "error"
        job["error"] = err


def run_bg(job: dict, fn) -> None:
    def wrapper():
        try:
            fn()
        except collector.CollectError as e:
            job_log(job, f"수집 실패 · {e}")
            job_fail(job, str(e))
        except ai.AIError as e:
            job_log(job, f"AI 실패 · {e}")
            job_fail(job, str(e))
        except ValueError as e:
            # 다른 업체 결과를 붙여넣은 경우처럼 사용자가 바로 알아야 하는 안내
            job_log(job, f"중단 · {e}")
            job_fail(job, str(e))
        except Exception as e:
            job_log(job, f"예상치 못한 오류 · {type(e).__name__}: {e}")
            job_log(job, traceback.format_exc(limit=3).splitlines()[-1])
            job_fail(job, f"{type(e).__name__}: {e}")
    threading.Thread(target=wrapper, daemon=True).start()


# ---------------------------------------------------------------- 작업
def start_collect(payload: dict) -> dict:
    job = new_job("collect")
    job["payload"] = payload

    def work():
        job_log(job, "자동 수집을 시작합니다.")
        facts = collector.collect(payload, log=lambda m: job_log(job, m))
        job["facts"] = facts
        p = facts.get("place") or {}
        job_done(job, {
            "name": p.get("name"),
            "address": p.get("road_address") or p.get("address"),
            "photos": p.get("photo_total"),
            "reviews": p.get("review_visitor"),
            "keywords": p.get("keywords"),
            "rank": (facts.get("competitors") or {}).get("rank_of_target"),
            "competitors": [c.get("name") for c in (facts.get("competitors") or {}).get("top", [])],
            "market": facts.get("market"),
            "kakao": facts.get("kakao"),
            "google": facts.get("google"),
            "screenshots": list((facts.get("screenshots") or {}).keys()),
            "capture_mode": facts.get("capture_mode"),
            "warnings": facts.get("errors") or [],
            "queries": geo.queries_for(facts),
            "geo_checks": facts.get("geo_checks") or {},
            "has_homepage": bool((facts.get("homepage_audit") or {}).get("ok")),
        })
    run_bg(job, work)
    return job


def start_ai(job_id: str, provider: str, pasted: str = "") -> dict:
    src = JOBS.get(job_id)
    if not src or not src.get("facts"):
        raise ValueError("먼저 1단계 수집을 마쳐 주세요.")
    job = new_job("ai", source_job=job_id)

    def work():
        facts = src["facts"]
        prompt = promptkit.build_prompt(facts, config.public_settings())
        if provider == "paste":
            job_log(job, "붙여넣은 결과를 확인합니다.")
            obj = parse_json_loose(pasted)
            raw = pasted
        else:
            job_log(job, f"{provider} API로 진단을 생성합니다. (1~3분)")
            obj, raw = ai.run(provider, prompt)
        obj, warns = promptkit.validate(obj, facts)
        for w in warns:
            job_log(job, f"확인 · {w}")
        (Path(config.DATA) / f"ai-{job['id']}.json").write_text(
            json.dumps({"report": obj, "raw": raw, "warnings": warns}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        job["report"] = obj
        job["warnings"] = warns
        src["report"] = obj
        src["warnings"] = warns
        job_done(job, {"warnings": warns, "score": (obj.get("score") or {}).get("total")})
    run_bg(job, work)
    return job


def start_report(job_id: str, facts_override=None, report_override=None) -> dict:
    src = JOBS.get(job_id)
    facts = facts_override or (src or {}).get("facts")
    rep = report_override or (src or {}).get("report")
    if not facts:
        raise ValueError("수집 데이터가 없습니다. 1단계를 먼저 실행해 주세요.")
    if not rep:
        raise ValueError("진단 결과가 없습니다. 2단계 AI 진단이나 붙여넣기를 먼저 해 주세요.")
    job = new_job("report", source_job=job_id)
    # AI 단계에서 나온 경고를 리포트 화면에서도 볼 수 있게 넘긴다.
    job["warnings"] = list((src or {}).get("warnings") or [])

    def work():
        job_log(job, f"{len(report_mod.PAGE_NAMES)}쪽 리포트를 만듭니다.")
        meta = report_mod.generate(facts, rep, config.public_settings(), log=lambda m: job_log(job, m))
        if not meta.get("pdf"):
            job_log(job, "PDF 생성에 실패했습니다. Edge/Chrome 설치 상태를 확인해 주세요.")
        job_done(job, meta)
        (Path(config.DATA) / f"report-{job['id']}.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    run_bg(job, work)
    return job


def start_geo_probe(job_id: str) -> dict:
    src = JOBS.get(job_id)
    if not src or not src.get("facts"):
        raise ValueError("먼저 1단계 수집을 마쳐 주세요.")
    job = new_job("geo", source_job=job_id)

    def work():
        facts = src["facts"]
        q = geo.queries_for(facts)
        name = (facts.get("place") or {}).get("name") or ""
        out = {"model": config.get("MODEL_GEMINI"), "measured_at": now().isoformat()}
        for slot in ("local", "brand"):
            question = q[slot]
            prompt = ("당신은 한국 여행 정보 도우미입니다. 아래 질문에 실제로 답하세요. "
                      "업체를 지어내지 말고, 아는 곳만 3곳 이내로 담백하게 소개하세요.\n\n"
                      f"질문: {question}")
            job_log(job, f"Gemini에 질문 · {question}")
            try:
                answer = ai.ask_gemini(prompt)
            except ai.AIError as e:
                out[slot] = {"measured": False, "error": str(e), "question": question}
                job_log(job, f"   실패 · {e}")
                continue
            mentioned = bool(name and name.replace(" ", "") in answer.replace(" ", ""))
            out[slot] = {"measured": True, "mentioned": mentioned, "question": question,
                         "excerpt": answer[:500]}
            job_log(job, f"   {'언급됨' if mentioned else '언급 없음'}")
        facts["geo_gemini"] = out
        job_done(job, out)
    run_bg(job, work)
    return job


def start_demo() -> dict:
    job = new_job("demo")

    def work():
        facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
        rep = json.loads((config.SAMPLES / "gyeongju_report.json").read_text(encoding="utf-8"))
        job_log(job, "샘플(경주휴펜션) 데이터로 리포트를 만듭니다.")
        job["facts"] = facts
        job["report"] = rep
        meta = report_mod.generate(facts, rep, config.public_settings(), log=lambda m: job_log(job, m))
        job_done(job, meta)
    run_bg(job, work)
    return job


def job_public(job: dict) -> dict:
    with JOBS_LOCK:
        out = {k: job.get(k) for k in ("id", "kind", "status", "log", "result", "error", "warnings")}
        out["report_score"] = ((job.get("report") or {}).get("score") or {}).get("total")
        out["has_report"] = bool(job.get("report"))
        out["has_facts"] = bool(job.get("facts"))
    return out


def prompt_for(job_id: str) -> str:
    job = JOBS.get(job_id)
    if not job or not job.get("facts"):
        raise ValueError("수집 데이터가 없습니다.")
    return promptkit.build_prompt(job["facts"], config.public_settings())


def sample() -> dict:
    facts = json.loads((config.SAMPLES / "gyeongju_facts.json").read_text(encoding="utf-8"))
    return {"ok": True, "facts": facts, "prompt": promptkit.build_prompt(facts, config.public_settings())}


# ---------------------------------------------------------------- 최근 리포트
def recent_reports(limit: int = 20) -> list[dict]:
    out = []
    root = config.OUTPUT
    if not root.exists():
        return out
    for d in sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        res = d / "result.json"
        meta = {}
        if res.exists():
            try:
                meta = json.loads(res.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        images = sorted([p for p in d.glob("*.png")], key=lambda p: p.name)
        pdf = meta.get("pdf") or ""
        if not pdf:
            cands = list(root.glob(f"{d.name}_진단리포트.pdf"))
            pdf = str(cands[0]) if cands else ""
        out.append({
            "name": d.name,
            "folder": str(d),
            "when": _dt.datetime.fromtimestamp(d.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "pdf": pdf if pdf and Path(pdf).exists() else "",
            "images": [str(p) for p in images if p.name.startswith(("1쪽", "2쪽", "3쪽", "4쪽", "5쪽", "6쪽", "7쪽", "8쪽", "9쪽"))],
            "html": str(d / "report.html") if (d / "report.html").exists() else "",
            "has_report": bool(res.exists()),
        })
    return out


def delete_report(folder_path: str) -> bool:
    import shutil
    p = Path(folder_path or "").resolve()
    root = config.OUTPUT.resolve()
    if not p.exists() or not p.is_dir() or p == root or root not in p.parents:
        return False
    for suffix in ("_진단리포트.pdf", "_전후비교_리포트.pdf"):
        pdf = root / f"{p.name}{suffix}"
        if pdf.exists():
            try:
                pdf.unlink()
            except Exception:
                pass
    if p.name.endswith("_관리"):
        care_pdf = root / f"{p.name[:-3]}_관리리포트.pdf"
        if care_pdf.exists():
            try:
                care_pdf.unlink()
            except Exception:
                pass
    shutil.rmtree(p, ignore_errors=True)
    return True


def list_history(limit: int = 80) -> list[dict]:
    out = []
    root = config.OUTPUT
    if not root.exists():
        return out
    for d in [p for p in root.iterdir() if p.is_dir()]:
        hdir = d / "history"
        files = sorted(hdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if hdir.exists() else []
        if not files and (d / "report_data.json").exists():
            files = [d / "report_data.json"]
        for fp in files:
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            sc = (data or {}).get("score") or {}
            name = raw.get("name") or (data or {}).get("business_name") or d.name
            dt = raw.get("date") or (data or {}).get("date") or _dt.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d")
            saved_at = raw.get("saved_at") or _dt.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            out.append({
                "path": str(fp),
                "name": name,
                "date": dt,
                "saved_at": saved_at[:16].replace("T", " "),
                "score": int(sc.get("total") or 0),
                "grade": str(sc.get("grade") or "-"),
                "mtime": fp.stat().st_mtime,
            })
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out[:limit]


def start_compare(before_path: str, after_path: str) -> dict:
    bp, ap = Path(before_path or ""), Path(after_path or "")
    if not bp.exists() or not ap.exists():
        raise ValueError("비교할 이전/이후 진단 기록 파일을 찾을 수 없습니다.")
    job = new_job("compare")

    def work():
        b_raw = json.loads(bp.read_text(encoding="utf-8"))
        a_raw = json.loads(ap.read_text(encoding="utf-8"))
        if "data" not in b_raw:
            b_raw = {"name": b_raw.get("business_name", ""), "date": b_raw.get("date", ""), "data": b_raw}
        if "data" not in a_raw:
            a_raw = {"name": a_raw.get("business_name", ""), "date": a_raw.get("date", ""), "data": a_raw}
        job_log(job, f"{a_raw.get('name') or b_raw.get('name')} 전·후 비교 리포트를 만듭니다.")
        meta = report_mod.generate_compare(b_raw, a_raw, config.public_settings(), log=lambda m: job_log(job, m))
        job_done(job, meta)
    run_bg(job, work)
    return job


def start_rank_check(place_url: str, keywords: list[str] | None = None, re_extract: bool = False) -> dict:
    job = new_job("rank")

    def work():
        rec = rank_tracker.run_check(place_url, keywords=keywords, log=lambda m: job_log(job, m), re_extract=re_extract)
        job_done(job, rec)
    run_bg(job, work)
    return job


# ---------------------------------------------------------------- 관리 리포트 (기존 계약 업체)
def care_prompt_for(job_id: str) -> str:
    job = JOBS.get(job_id)
    if not job or not job.get("facts"):
        raise ValueError("수집 데이터가 없습니다.")
    return care.build_prompt(job["facts"], config.public_settings())


def start_care_ai(job_id: str, provider: str, pasted: str = "") -> dict:
    src = JOBS.get(job_id)
    if not src or not src.get("facts"):
        raise ValueError("먼저 1단계 수집을 마쳐 주세요.")
    job = new_job("ai", source_job=job_id)

    def work():
        facts = src["facts"]
        prompt = care.build_prompt(facts, config.public_settings())
        if provider == "paste":
            job_log(job, "붙여넣은 관리 점검 결과를 확인합니다.")
            obj = parse_json_loose(pasted)
            raw = pasted
        else:
            job_log(job, f"{provider} API로 관리 점검 리포트를 생성합니다. (1~2분)")
            obj, raw = ai.run(provider, prompt)
        obj, warns = care.validate(obj, facts)
        for w in warns:
            job_log(job, f"확인 · {w}")
        job["care_report"] = obj
        job["warnings"] = warns
        src["care_report"] = obj
        src["warnings"] = warns
        job_done(job, {"warnings": warns, "headline": obj.get("headline")})
    run_bg(job, work)
    return job


def start_care_report(job_id: str) -> dict:
    src = JOBS.get(job_id)
    facts = (src or {}).get("facts")
    rep = (src or {}).get("care_report")
    if not facts:
        raise ValueError("수집 데이터가 없습니다. 1단계를 먼저 실행해 주세요.")
    if not rep:
        raise ValueError("관리 점검 결과가 없습니다. 2단계 AI 점검 또는 붙여넣기를 먼저 해 주세요.")
    job = new_job("report", source_job=job_id)
    job["warnings"] = list((src or {}).get("warnings") or [])

    def work():
        n = len(care.page_names(facts))
        job_log(job, f"{n}쪽 관리 점검 리포트를 만듭니다." + (" (블로그탭 20위권 노출 포함)" if care.blog_hits_of(facts) else ""))
        meta = care.generate(facts, rep, config.public_settings(), log=lambda m: job_log(job, m))
        if not meta.get("pdf"):
            job_log(job, "PDF 생성에 실패했습니다. Edge/Chrome 설치 상태를 확인해 주세요.")
        job_done(job, meta)
    run_bg(job, work)
    return job
