"""자동 업데이트 검사 (GitHub 없이 로컬 모의 서버로).

확인하는 것
- 버전 비교 (3.2.1 > 3.2.0, build 시간 비교)
- 새 zip 을 받아도 data/ · output/ · backups/ · .env 는 그대로인지
- app/, web/, version.json 만 바뀌고 devtest/data 같은 것은 안 들어오는지
- 바꾼 파일이 backups/update-* 에 백업되는지
- 오프라인·깨진 zip 이어도 예외 없이 '이전 버전으로 실행'으로 끝나는지

실행: python devtest/test_updater.py
"""
from __future__ import annotations

import json
import shutil
import socket
import sys
import tempfile
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import updater  # noqa: E402

OK = 0


def check(cond: bool, label: str = "", detail: str = "") -> None:
    global OK
    if not cond:
        raise AssertionError(f"{label} {detail}")
    OK += 1
    print(f"  OK · {label}" + (f" ({detail})" if detail else ""))


# ------------------------------------------------------------------ 버전 비교
def test_versions() -> None:
    print("[1] 버전 비교")
    check(updater.version_key("3.2.1") == (3, 2, 1, 0), "3.2.1 파싱")
    check(updater.version_key("3.10") > updater.version_key("3.9"), "3.10 > 3.9 (숫자 비교)")
    check(updater.is_newer({"version": "3.2.1"}, {"version": "3.2.0"}), "패치 올라감")
    check(not updater.is_newer({"version": "3.2.0"}, {"version": "3.2.1"}), "로컬이 더 새로움")
    check(not updater.is_newer({"version": "3.2.1"}, {"version": "3.2.1"}), "같은 버전·같은 build")
    check(updater.is_newer({"version": "3.2.1", "build": "20261204-1900"},
                           {"version": "3.2.1", "build": "20261204-1805"}), "build 가 더 새로움")
    check(not updater.is_newer({"version": "3.2.1", "build": "20261204-1805"},
                               {"version": "3.2.1", "build": "20261204-1900"}), "build 가 더 오래됨")
    check(not updater.is_newer({}, {"version": "3.2.1"}), "원격 version 없음")
    check(updater.version_key("v3.2") == (3, 2, 0, 0), "v3.2 파싱")


# ------------------------------------------------------------------ zip 만들기
def make_zip(dest: Path, version: str = "9.9.9", build: str = "29991231-0000") -> Path:
    """GitHub archive 와 같은 모양(bonzil-sotong-pro-main/…)으로 만든다."""
    src = dest / "src" / "bonzil-sotong-pro-main"
    files = {
        "version.json": json.dumps({"version": version, "build": build}, ensure_ascii=False),
        "app/main.py": "# NEW main\nprint('new')\n",
        "app/newfile.py": "# 새로 생긴 파일\n",
        "app/__pycache__/old.cpython-311.pyc": "pyc",
        "web/index.html": "<html>NEW</html>",
        "assets/zz/sample.webp": "webp",
        "samples/demo.json": "{}",
        "README.md": "# 새 README\n",
        "실행.bat": "@echo off\r\necho new\r\n",
        # 아래는 절대 설치되면 안 되는 것들
        "data/should_not.txt": "개인 메모",
        "output/should_not.pdf": "PDF",
        "devtest/test_x.py": "# test",
        ".env": "GEMINI_API_KEY=SHOULD-NOT-LEAK",
    }
    for name, text in files.items():
        p = src / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    zp = dest / "main.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(src.parent).as_posix())
    return zp


def make_local_app(dest: Path, version: str = "1.0.0", build: str = "20260101-0000") -> Path:
    root = dest / "app-root"
    files = {
        "version.json": json.dumps({"version": version, "build": build}, ensure_ascii=False),
        "app/main.py": "# OLD main\n",
        "app/config.py": "# config\n",
        "web/index.html": "<html>OLD</html>",
        # 사용자 데이터 — 한 글자도 바뀌면 안 된다
        "data/settings.json": json.dumps({"port": 3458}, ensure_ascii=False),
        "data/state.json": "{\"x\":1}",
        "data/server.json": "",
        "output/계약서.pdf": "PDF-BYTES",
        "output/경주휴펜션/리포트.png": "PNG",
        "backups/memo-1.txt": "원본 메모",
        ".env": "MEMO_PATH=C:\\내문서\\광고진행중.txt\nGEMINI_API_KEY=ABC",
        "devtest/_ui_memo.txt": "테스트",
    }
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


UPDATER_OWN = {"data/update_status.json", "data/update.log", "data/.update.lock"}


def snapshot(root: Path, sub: str) -> dict:
    """사용자 파일만. 업데이트가 스스로 쓰는 상태·로그는 빼고 본다."""
    base = root / sub
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(root))
            if rel in UPDATER_OWN:
                continue
            out[rel] = p.read_bytes()
    return out


# ------------------------------------------------------------------ 안전 설치
def test_apply_update(tmp: Path) -> Path:
    print("[2] zip 안전 설치 (로컬 zip)")
    root = make_local_app(tmp)
    zp = make_zip(tmp)
    data_before = snapshot(root, "data")
    output_before = snapshot(root, "output")
    backups_before = snapshot(root, "backups")
    env_before = (root / ".env").read_bytes()

    result = updater.apply_update(zp, root)
    check(result["version"] == "9.9.9", "버전 파일 갱신", result["version"])
    check((root / "app/main.py").read_text(encoding="utf-8").startswith("# NEW main"), "app 코드 교체")
    check((root / "app/newfile.py").exists(), "새 파일 추가")
    check((root / "web/index.html").read_text(encoding="utf-8") == "<html>NEW</html>", "web 교체")
    check((root / "assets/zz/sample.webp").exists(), "assets 추가")
    check((root / "README.md").exists(), "README 교체")
    bat = (root / "실행.bat").read_bytes()
    check(bat.count(b"\r\n") >= 2 and bat.replace(b"\r\n", b"").count(b"\n") == 0, "bat CRLF 유지")

    check(snapshot(root, "data") == data_before, "data/ 그대로", f"{len(data_before)}개 파일")
    check(snapshot(root, "output") == output_before, "output/ 그대로", f"{len(output_before)}개 파일")
    check((root / ".env").read_bytes() == env_before, ".env 그대로 (메모 연결·키 보존)")
    check(all((root / k).exists() for k in backups_before), "기존 backups/ 그대로")
    check(not (root / "data/should_not.txt").exists(), "zip 안 data/ 는 설치 안 함")
    check(not (root / "output/should_not.pdf").exists(), "zip 안 output/ 은 설치 안 함")
    check(not (root / ".env").read_text(encoding="utf-8").startswith("GEMINI_API_KEY=SHOULD"), "zip 안 .env 무시")
    check(not (root / "devtest/test_x.py").exists(), "devtest 는 설치 안 함")
    check(not (root / "app/__pycache__").exists(), "pycache 정리")

    backup = Path(result["backup"])
    check(backup.is_dir(), "덮어쓴 파일 백업", str(backup.relative_to(root)))
    check((backup / "app/main.py").read_text(encoding="utf-8") == "# OLD main\n", "백업에 이전 코드")
    return root


# ------------------------------------------------------------------ 모의 서버
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass


def serve(directory: Path) -> tuple[ThreadingHTTPServer, str]:
    def factory(*a, **kw):
        return Quiet(*a, directory=str(directory), **kw)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), factory)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def test_check_and_update(tmp: Path) -> None:
    print("[3] 실행 전 확인 → 다운로드 → 설치 (모의 GitHub)")
    web = tmp / "web"
    web.mkdir()
    make_zip(web, version="9.9.9", build="29991231-0000")
    shutil.copy2(web / "main.zip", web / "main-download.zip")
    (web / "version.json").write_text(json.dumps({"version": "9.9.9", "build": "29991231-0000"}),
                                      encoding="utf-8")
    httpd, base = serve(web)
    try:
        root = make_local_app(tmp / "case3")
        data_before = snapshot(root, "data")
        result = updater.check_and_update(root, base_url=base, zip_url=base + "/main-download.zip",
                                          version_timeout=3, zip_timeout=5)
        check(result["state"] == "updated", "상태 updated", result.get("message", ""))
        check(updater.local_version(root)["version"] == "9.9.9", "설치된 버전")
        check(snapshot(root, "data") == data_before, "data/ 보존")
        check((root / "output/계약서.pdf").read_bytes() == b"PDF-BYTES", "output/ 보존")
        check((root / ".env").read_text(encoding="utf-8").startswith("MEMO_PATH"), ".env 보존")
        log = (root / "data/update.log").read_text(encoding="utf-8")
        check("업데이트 완료" in log, "update.log 기록")

        again = updater.check_and_update(root, base_url=base, zip_url=base + "/main-download.zip",
                                         version_timeout=3, zip_timeout=5)
        check(again["state"] == "latest", "두 번째 실행은 최신", again.get("state", ""))
        check(updater.status(root)["current_version"] == "9.9.9", "status() 버전")
    finally:
        httpd.shutdown()


def test_resilience(tmp: Path) -> None:
    print("[4] 실패해도 실행을 막지 않는다")
    root = make_local_app(tmp / "case4")
    before = (root / "app/main.py").read_bytes()

    # 4-1 연결 불가(오프라인) — 닫힌 포트
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    offline = updater.check_and_update(root, base_url=f"http://127.0.0.1:{port}", version_timeout=0.6)
    check(offline["state"] == "offline", "오프라인 상태", offline["state"])
    check((root / "app/main.py").read_bytes() == before, "파일 그대로")

    # 4-2 깨진 zip
    web = tmp / "web2"
    web.mkdir()
    (web / "version.json").write_text(json.dumps({"version": "9.9.9", "build": "29991231-0000"}),
                                      encoding="utf-8")
    (web / "bad.zip").write_text("not a zip", encoding="utf-8")
    httpd, base = serve(web)
    try:
        bad = updater.check_and_update(root, base_url=base, zip_url=base + "/bad.zip",
                                       version_timeout=3, zip_timeout=5)
        check(bad["state"] == "error", "깨진 zip → error", bad["state"])
        check((root / "app/main.py").read_bytes() == before, "깨진 zip 이어도 파일 그대로")
        check(updater.local_version(root)["version"] == "1.0.0", "버전 표시 그대로")
    finally:
        httpd.shutdown()

    # 4-3 version.json 이 이상해도
    web3 = tmp / "web3"
    web3.mkdir()
    (web3 / "version.json").write_text("{broken", encoding="utf-8")
    httpd, base = serve(web3)
    try:
        res = updater.check_and_update(root, base_url=base, version_timeout=3, zip_timeout=5)
        check(res["state"] == "error", "깨진 version.json → error", res["state"])
    finally:
        httpd.shutdown()


def test_running_skip(tmp: Path) -> None:
    print("[5] 앱이 켜져 있으면 업데이트하지 않는다")
    root = make_local_app(tmp / "case5")
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    (root / "data/server.json").write_text(json.dumps({"port": port}), encoding="utf-8")
    try:
        res = updater.check_and_update(root, base_url="http://127.0.0.1:1", version_timeout=0.3)
        check(res["state"] == "running", "실행 중 → 건너뜀", res["state"])
        check(updater.local_version(root)["version"] == "1.0.0", "버전 그대로")
    finally:
        srv.close()


def main() -> int:
    print("소통달력 PRO · 자동 업데이트 검사")
    with tempfile.TemporaryDirectory(prefix="sotong-test-") as td:
        tmp = Path(td)
        test_versions()
        test_apply_update(tmp)
        test_check_and_update(tmp)
        test_resilience(tmp)
        test_running_skip(tmp)
    print(f"\n전체 통과 · {OK}개 확인")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
