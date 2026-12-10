"""수집 속도·수집 항목 검증용 벤치 스크립트.

사용법:
  python3 devtest/bench_collect.py <출력폴더명> [--force]
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import collector  # noqa: E402

PAYLOAD = {
    "place_url": "https://naver.me/Ge7Q4su2",
    "keyword": "",
    "business_name": "",
    "homepage_url": "",
}


def main() -> None:
    tag = sys.argv[1] if len(sys.argv) > 1 else "bench"
    force = "--force" in sys.argv
    out = Path("/workspace/tmp") / tag
    out.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []

    def log(msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {msg}"
        print(line, flush=True)
        lines.append(line)

    t0 = time.time()
    payload = dict(PAYLOAD)
    if force:
        payload["force_refresh"] = True
    facts = collector.collect(payload, log=log, work_dir=out)
    total = time.time() - t0
    (out / "bench_facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "bench_log.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n=== TOTAL {total:.1f}s ===", flush=True)
    print(f"collected elapsed_sec={facts['input'].get('elapsed_sec')}", flush=True)


if __name__ == "__main__":
    main()
