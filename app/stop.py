"""소통달력 PRO 종료 도우미 — 종료.bat 이 부른다.

1) data/server.json 에 적힌 포트로 /api/shutdown 을 보내 정상 종료를 요청한다.
2) 5초 안에 포트가 닫히지 않으면 프로세스를 종료한다(윈도우 taskkill).
3) 포트가 닫혔는지 확인해 결과를 돌려준다.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "server.json"
PORTS = [3458, 3459, 3460, 3461, 3462, 3463, 3464, 3465, 3466, 3467]


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def shutdown(port: int) -> bool:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/shutdown", data=b"{}",
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def kill(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10)
        else:
            os.kill(pid, 15)
    except Exception:
        pass


def main() -> int:
    state = {}
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        pass
    pid = int(state.get("pid") or 0)
    port = int(state.get("port") or 0)
    candidates = ([port] if port else []) + [p for p in PORTS if p != port]
    alive = [p for p in candidates if port_open(p)]

    if not alive and not pid:
        print("  소통달력 PRO 가 실행 중이 아닙니다. (포트 3458~3467 닫힘)")
        return 0

    for p in alive:
        shutdown(p)
    deadline = time.time() + 5
    while time.time() < deadline and any(port_open(p) for p in alive):
        time.sleep(0.3)

    if pid and any(port_open(p) for p in alive):
        kill(pid)
        time.sleep(1.0)

    # PID가 바뀌었거나 server.json이 어긋난 경우에도 포트 점유 프로세스를 직접 종료한다.
    if os.name == "nt" and any(port_open(p) for p in alive):
        try:
            ps = (
                "$ports = 3458..3467; "
                "Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | "
                "Where-Object { $ports -contains $_.LocalPort } | "
                "Select-Object -ExpandProperty OwningProcess -Unique | "
                "ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"
            )
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, timeout=10)
            time.sleep(1.0)
        except Exception:
            pass

    left = [p for p in alive if port_open(p)]
    if left:
        print(f"  종료하지 못했습니다. 포트 {left} 를 쓰는 프로그램을 직접 닫아 주세요.")
        return 1
    print("  소통달력 PRO 를 종료했습니다.")
    try:
        if pid and int(json.loads(STATE.read_text(encoding='utf-8')).get('pid') or 0) == pid:
            STATE.unlink()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
