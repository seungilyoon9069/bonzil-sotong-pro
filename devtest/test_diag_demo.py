"""진단 리포트 통합 테스트: 샘플 데이터로 9쪽 PDF·PNG 를 만든다.

실행: python3 devtest/test_diag_demo.py
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if os.environ.get("PW_LIBS"):
    os.environ["LD_LIBRARY_PATH"] = os.environ["PW_LIBS"] + ":" + os.environ.get("LD_LIBRARY_PATH", "")

from app import config, server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

PORT = 3510


def api(path, data=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def main():
    config.ensure_dirs()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    time.sleep(0.5)
    health = api("/api/diag/health")
    print("browser:", health["browser"]["mode"], health["browser"]["browser_name"])
    job = api("/api/diag/demo", {})["job"]
    deadline = time.time() + 180
    last = 0
    while time.time() < deadline:
        j = api("/api/diag/job/" + job)
        if len(j["log"]) != last:
            for line in j["log"][last:]:
                print("  ", line)
            last = len(j["log"])
        if j["status"] != "running":
            break
        time.sleep(1.2)
    print("status:", j["status"], j.get("error"))
    meta = j.get("result") or {}
    pdf = Path(meta.get("pdf") or "")
    imgs = [Path(p) for p in meta.get("images") or []]
    print("pdf:", pdf, pdf.stat().st_size if pdf.exists() else "MISSING")
    print("images:", len(imgs))
    for p in imgs:
        print("  ", p.name, p.stat().st_size if p.exists() else "MISSING")
    assert pdf.exists() and pdf.stat().st_size > 20000, "PDF 생성 실패"
    assert len(imgs) == 9 and all(p.exists() and p.stat().st_size > 20000 for p in imgs), "PNG 9장 실패"
    print("9쪽 PDF·PNG 통과 ·", meta.get("folder"))
    httpd.shutdown()


if __name__ == "__main__":
    main()
