"""GitHub 자동 업데이트 (소통달력 PRO).

실행.bat → run_hidden.vbs 가 app/main.py 앞에서 이 파일을 먼저 실행한다.
그래서 새 버전을 받아 두면 그 실행부터 새 코드가 곧바로 올라온다.

원칙
- 원격 version.json 은 3초 안에 확인하고, 새 버전일 때만 zip(20초)을 받는다.
- app/, web/, assets/, samples/, 배치·설명 파일만 덮어쓴다.
- data/, output/, backups/, .env 는 절대 건드리지 않는다(설정·메모 연결·PDF·계약서 보존).
- 인터넷이 없거나 무엇이 실패해도 프로그램 실행을 막지 않는다. 로그만 남긴다.
- 어떤 파일도 지우지 않는다. 바뀐 파일은 backups/update-* 에 먼저 복사해 둔다.

저장소: https://github.com/seungilyoon9069/bonzil-sotong-pro (public)
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent

REPO = "seungilyoon9069/bonzil-sotong-pro"
BRANCH = "main"
RAW_BASE = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
ZIP_URL = f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip"

VERSION_TIMEOUT = 3.0
ZIP_TIMEOUT = 20.0
LOCK_SECONDS = 300
BACKUP_KEEP = 3
LOG_MAX_BYTES = 200 * 1024

# 업데이트해도 되는 것만. data/output/backups/.env/devtest 는 여기에 없다.
UPDATE_DIRS = ("app", "web", "assets", "samples", "extension")
UPDATE_FILES = (
    "version.json", "README.md", "requirements.txt", ".env.example",
    "사용설명서.txt", "설치.bat", "실행.bat", "종료.bat", "run_hidden.vbs",
)
SKIP_DIRS = {"__pycache__", ".git", ".venv", "data", "output", "backups", "work", "tmp", "shots"}
SKIP_SUFFIX = {".pyc", ".pyo", ".log", ".tmp"}
SKIP_NAMES = {"_smoke_memo.txt", "_ui_memo.txt", "_drawer_memo.txt", "server.json"}


class UpdateError(Exception):
    pass


# ------------------------------------------------------------------ 버전
def version_key(text: str) -> tuple:
    """'3.2.1' → (3, 2, 1, 0). 숫자가 아닌 글자는 구분자로 본다."""
    nums = []
    cur = ""
    for ch in str(text or ""):
        if ch.isdigit():
            cur += ch
        elif cur:
            nums.append(int(cur))
            cur = ""
    if cur:
        nums.append(int(cur))
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums[:4])


def read_version_file(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def local_version(root: Path | None = None) -> dict:
    root = Path(root or ROOT)
    info = read_version_file(root / "version.json")
    if not str(info.get("version") or "").strip():
        # version.json 이 없으면 코드에 박힌 값으로 대신한다.
        try:
            sys.path.insert(0, str(root))
            from app import config  # noqa: WPS433
            info["version"] = config.VERSION
        except Exception:
            info["version"] = "0.0.0"
    info["version"] = str(info.get("version") or "").strip()
    info["build"] = str(info.get("build") or "").strip()
    return info


def is_newer(remote: dict, local: dict) -> bool:
    """원격이 더 새 버전인가. 버전이 같으면 build 문자열(시간순)로 비교한다."""
    rv = str(remote.get("version") or "").strip()
    lv = str(local.get("version") or "").strip()
    if not rv:
        return False
    rk, lk = version_key(rv), version_key(lv)
    if rk != lk:
        return rk > lk
    rb = str(remote.get("build") or "").strip()
    lb = str(local.get("build") or "").strip()
    if rb and lb:
        return rb > lb
    return bool(rb) and not lb


# ------------------------------------------------------------------ 통신
def fetch_json(url: str, timeout: float = VERSION_TIMEOUT) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": "bonzil-sotong-pro-updater",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(512 * 1024)
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise UpdateError("version.json 형식이 아닙니다.")
    return data


def fetch_zip(url: str, timeout: float = ZIP_TIMEOUT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "bonzil-sotong-pro-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if not data or data[:2] != b"PK":
        raise UpdateError("내려받은 파일이 zip이 아닙니다.")
    return data


# ------------------------------------------------------------------ 설치
def _skip(rel: PurePosixPath) -> bool:
    parts = list(rel.parts)
    if not parts:
        return True
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return True
    if parts[-1] in SKIP_NAMES:
        return True
    return PurePosixPath(parts[-1]).suffix.lower() in SKIP_SUFFIX


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    dest = dest.resolve()
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        rel = PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise UpdateError(f"압축 파일 안에 잘못된 경로가 있습니다: {name}")
        target = (dest.joinpath(*rel.parts)).resolve()
        if dest not in target.parents and target != dest:
            raise UpdateError(f"압축 파일 밖으로 나가는 경로: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 256)


def _package_root(temp: Path) -> Path:
    """GitHub zip 은 bonzil-sotong-pro-main/ 아래에 파일이 들어 있다."""
    top = [p for p in temp.iterdir() if p.is_dir()]
    for p in top:
        if (p / "version.json").exists() or (p / "app" / "main.py").exists():
            return p
    raise UpdateError("압축 파일에서 프로그램 폴더를 찾지 못했습니다.")


def plan_update(pkg: Path, root: Path) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    for d in UPDATE_DIRS:
        base = pkg / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            rel = PurePosixPath(p.relative_to(pkg).as_posix())
            if _skip(rel):
                continue
            pairs.append((p, root.joinpath(*rel.parts)))
    for name in UPDATE_FILES:
        p = pkg / name
        if p.is_file():
            pairs.append((p, root / name))
    # version.json 은 맨 마지막에 쓴다. 중간에 실패하면 '이미 업데이트됨'으로 남지 않게.
    pairs.sort(key=lambda pr: pr[1].name == "version.json")
    return pairs


def _copy_retry(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new-tmp")
    last = None
    for _ in range(6):
        try:
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            return
        except (PermissionError, OSError) as exc:  # 백신·실행 중 잠금
            last = exc
            time.sleep(0.4)
    try:
        tmp.unlink()
    except Exception:
        pass
    raise UpdateError(f"파일을 바꾸지 못했습니다: {dst.name} ({last})")


def _backup(root: Path, pairs: list[tuple[Path, Path]], build: str) -> Path | None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = root / "backups" / f"update-{stamp}"
    saved = 0
    for _src, dst in pairs:
        if not dst.exists():
            continue
        rel = dst.relative_to(root)
        out = target.joinpath(*rel.parts)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, out)
            saved += 1
        except Exception:
            continue
    if not saved:
        return None
    _prune_backups(root)
    return target


def _prune_backups(root: Path) -> None:
    """업데이트 백업은 최근 3개만 남긴다(용량이 계속 늘지 않게)."""
    try:
        base = root / "backups"
        dirs = sorted(p for p in base.iterdir() if p.is_dir() and p.name.startswith("update-"))
        for old in dirs[:-BACKUP_KEEP]:
            shutil.rmtree(old, ignore_errors=True)
    except Exception:
        pass


def apply_update(zip_path: str | Path, root: Path | None = None, remote: dict | None = None) -> dict:
    """zip 파일 하나를 받아 안전하게 덮어쓴다(테스트에서도 이 함수를 쓴다)."""
    root = Path(root or ROOT)
    root.mkdir(parents=True, exist_ok=True)
    _purge_pycache(root / "app")
    with tempfile.TemporaryDirectory(prefix="sotong-update-") as td:
        temp = Path(td)
        try:
            with zipfile.ZipFile(zip_path) as zf:
                _safe_extract(zf, temp)
        except zipfile.BadZipFile as exc:
            raise UpdateError(f"zip 파일이 손상되었습니다: {exc}") from exc
        pkg = _package_root(temp)
        pkg_ver = read_version_file(pkg / "version.json")
        pairs = plan_update(pkg, root)
        if not pairs:
            raise UpdateError("바꿀 파일이 없습니다.")
        backup = _backup(root, pairs, str((remote or pkg_ver).get("build") or ""))
        changed = 0
        for src, dst in pairs:
            _copy_retry(src, dst)
            changed += 1
    _purge_pycache(root / "app")
    new = local_version(root)
    return {"files": changed, "backup": str(backup) if backup else "", "version": new.get("version", ""),
            "build": new.get("build", "")}


def _purge_pycache(app_dir: Path) -> None:
    try:
        for p in app_dir.rglob("__pycache__"):
            shutil.rmtree(p, ignore_errors=True)
    except Exception:
        pass


# ------------------------------------------------------------------ 상태·로그
def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_status(root: Path, payload: dict) -> dict:
    data = dict(payload)
    data.setdefault("checked_at", _now())
    try:
        (root / "data").mkdir(parents=True, exist_ok=True)
        tmp = root / "data" / "update_status.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, root / "data" / "update_status.json")
    except Exception:
        pass
    return data


def status(root: Path | None = None) -> dict:
    """화면에 보여 줄 마지막 업데이트 결과."""
    root = Path(root or ROOT)
    info = read_version_file(root / "data" / "update_status.json")
    info.setdefault("state", "")
    info.setdefault("message", "")
    local = local_version(root)
    info["current_version"] = local.get("version", "")
    info["current_build"] = local.get("build", "")
    return info


def _log(root: Path, line: str) -> None:
    try:
        (root / "data").mkdir(parents=True, exist_ok=True)
        path = root / "data" / "update.log"
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            path.write_text("", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {line}\n")
    except Exception:
        pass


def _running_elsewhere(root: Path) -> bool:
    """이미 켜져 있는 앱이 있으면 파일을 건드리지 않는다."""
    try:
        st = json.loads((root / "data" / "server.json").read_text(encoding="utf-8"))
        port = int(st.get("port") or 0)
    except Exception:
        return False
    if not port:
        return False
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def _lock(root: Path) -> bool:
    """같은 순간에 두 번 받지 않게. 5분이 지난 잠금 파일은 버린다."""
    lock = root / "data" / ".update.lock"
    try:
        (root / "data").mkdir(parents=True, exist_ok=True)
        if lock.exists():
            age = time.time() - lock.stat().st_mtime
            if age < LOCK_SECONDS:
                return False
        lock.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


def _unlock(root: Path) -> None:
    try:
        (root / "data" / ".update.lock").unlink()
    except Exception:
        pass


# ------------------------------------------------------------------ 본체
def check_and_update(root: Path | None = None, *, base_url: str = RAW_BASE, zip_url: str = ZIP_URL,
                     version_timeout: float = VERSION_TIMEOUT, zip_timeout: float = ZIP_TIMEOUT,
                     verbose: bool = False) -> dict:
    """한 번 확인하고, 새 버전이면 받아서 설치한다. 절대 예외를 밖으로 던지지 않는다."""
    root = Path(root or ROOT)
    local = local_version(root)

    if not _lock(root):
        return status(root)

    try:
        if _running_elsewhere(root):
            result = _write_status(root, {
                "state": "running", "message": "앱이 이미 실행 중이라 업데이트를 건너뜁니다.",
                "local_version": local.get("version", ""), "local_build": local.get("build", ""),
            })
            if verbose:
                print("이미 실행 중 · 업데이트 건너뜀")
            return result

        bust = int(time.time())
        try:
            remote = fetch_json(f"{base_url}/version.json?t={bust}", version_timeout)
        except (urllib.error.URLError, urllib.error.HTTPError, socket.timeout, TimeoutError, OSError) as exc:
            result = _write_status(root, {
                "state": "offline", "message": "인터넷 연결 없음 · 이전 버전으로 실행",
                "local_version": local.get("version", ""), "local_build": local.get("build", ""),
                "detail": str(exc)[:200],
            })
            _log(root, f"확인 실패(오프라인) · {local.get('version')} · {str(exc)[:120]}")
            if verbose:
                print("오프라인 · 그냥 실행")
            return result

        if not str(remote.get("version") or "").strip():
            raise UpdateError("원격 version.json 에 version 이 없습니다.")

        if not is_newer(remote, local):
            result = _write_status(root, {
                "state": "latest", "message": "최신 버전입니다.",
                "local_version": local.get("version", ""), "local_build": local.get("build", ""),
                "remote_version": remote.get("version", ""), "remote_build": remote.get("build", ""),
            })
            _log(root, f"최신 · {local.get('version')} (원격 {remote.get('version')})")
            if verbose:
                print(f"최신 {local.get('version')}")
            return result

        _log(root, f"새 버전 발견 {local.get('version')} → {remote.get('version')} ({remote.get('build')})")
        if verbose:
            print(f"업데이트 {local.get('version')} → {remote.get('version')} 내려받는 중…")

        with tempfile.TemporaryDirectory(prefix="sotong-dl-") as td:
            zp = Path(td) / "main.zip"
            zp.write_bytes(fetch_zip(f"{zip_url}?t={bust}", zip_timeout))
            applied = apply_update(zp, root, remote)

        result = _write_status(root, {
            "state": "updated", "message": f"{local.get('version')} → {applied.get('version')} 업데이트 완료",
            "local_version": local.get("version", ""), "local_build": local.get("build", ""),
            "remote_version": remote.get("version", ""), "remote_build": remote.get("build", ""),
            "files": applied.get("files", 0), "backup": applied.get("backup", ""),
        })
        _log(root, f"업데이트 완료 {local.get('version')} → {applied.get('version')} · {applied.get('files')}개 파일"
                   f" · 백업 {Path(applied.get('backup') or '-').name}")
        if verbose:
            print(f"업데이트 완료 · {applied.get('files')}개 파일")
        return result

    except Exception as exc:  # 어떤 실패도 실행을 막지 않는다
        detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        _write_status(root, {
            "state": "error", "message": "업데이트 확인 실패 · 이전 버전으로 실행",
            "local_version": local.get("version", ""), "local_build": local.get("build", ""),
            "detail": detail[:300],
        })
        _log(root, f"실패 · {detail[:200]}")
        if verbose:
            print(f"업데이트 실패(무시하고 실행): {detail}")
        return status(root)
    finally:
        _unlock(root)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--status" in argv:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return 0
    if "--no-update" in argv:
        return 0
    try:
        check_and_update(verbose=True)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
