"""사용자 PC의 기존 소통달력 실행 도구(%LOCALAPPDATA%\\BonjilDailyContactsTeam) 연결.

카카오톡 자동 발송·Gemini 키 보관은 기존 exe 들이 그대로 담당한다.
이 모듈은 그 exe 들을 찾아 상태를 보여 주고, 필요한 순간에만 실행한다.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

from . import config

IS_WINDOWS = os.name == "nt"
_DIALOG_LOCK = threading.Lock()
_KEY_CACHE: dict[str, str] = {}
_KEY_FAILED_AT = 0.0
_KEY_FAIL_TTL = 60.0   # exe 를 못 읽었을 때 60초 동안은 다시 실행하지 않는다

EXE_NAMES = {
    "KakaoBatchSender.exe": "카톡 자동 발송기",
    "LodgingSend.exe": "사진 폴더 · 클립보드 도우미",
    "StudioGeminiKey.exe": "Gemini 키 보관소",
    "ChromePlace-v1.exe": "플레이스 크롬 열기",
    "ContractExport-v2.exe": "계약서 한글 열기",
    "ContractExport-v1.exe": "계약서 한글 열기(구형)",
}


def studio_dir() -> Path | None:
    custom = config.get("STUDIO_DIR").strip()
    if custom:
        return Path(custom)
    if not IS_WINDOWS:
        return None
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    return Path(base) / "BonjilDailyContactsTeam"


def _release_dirs(root: Path) -> list[Path]:
    base = root / "StudioRuntimeCache" / "release"
    if not base.exists():
        return []
    dirs = [d for d in base.iterdir() if d.is_dir()]
    dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    return dirs


def find_exe(name: str) -> Path | None:
    root = studio_dir()
    if not root:
        return None
    direct = root / name
    if direct.exists():
        return direct
    for d in _release_dirs(root):
        p = d / name
        if p.exists():
            return p
    return None


def status() -> dict:
    root = studio_dir()
    exists = bool(root and root.exists())
    exes = {}
    for name, label in EXE_NAMES.items():
        p = find_exe(name)
        exes[name] = {
            "label": label,
            "found": bool(p),
            "path": str(p) if p else "",
            "size": p.stat().st_size if p else 0,
            "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime)) if p else "",
        }
    memo_key = bool(root and (root / "studio-gemini-key.dpapi").exists())
    session = bool(root and (root / "studio-codex-session.js").exists())
    return {
        "windows": IS_WINDOWS,
        "root": str(root) if root else "",
        "exists": exists,
        "exes": exes,
        "gemini_key_file": memo_key,
        "session_file": session,
        "ready": bool(exes["KakaoBatchSender.exe"]["found"]),
    }


# ---------------------------------------------------------------- Gemini 키
def _key_helper_exe() -> Path | None:
    return find_exe("StudioGeminiKey.exe")


def read_studio_key(force: bool = False) -> str:
    global _KEY_FAILED_AT
    if "studio" in _KEY_CACHE:
        return _KEY_CACHE["studio"]
    # 키가 없을 때 GET 요청(health 등)마다 exe 를 다시 띄우지 않는다.
    # [키 불러오기]처럼 사용자가 직접 요청한 순간에는 force 로 바로 읽는다.
    if not force and _KEY_FAILED_AT and (time.time() - _KEY_FAILED_AT) < _KEY_FAIL_TTL:
        return ""
    exe = _key_helper_exe()
    if not exe:
        _KEY_FAILED_AT = time.time()
        return ""
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    try:
        proc = subprocess.run(
            [str(exe), "read"], input=b"", capture_output=True, timeout=6, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        key = proc.stdout.decode("utf-8", "replace").strip()
    except Exception:
        _KEY_FAILED_AT = time.time()
        return ""
    if proc.returncode == 0 and 8 <= len(key) <= 512 and "\n" not in key:
        _KEY_CACHE["studio"] = key
        _KEY_FAILED_AT = 0.0
        return key
    _KEY_FAILED_AT = time.time()
    return ""


def save_studio_key(key: str) -> bool:
    global _KEY_FAILED_AT
    exe = _key_helper_exe()
    if not exe:
        return False
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    try:
        proc = subprocess.run(
            [str(exe), "write"], input=(key.strip() + "\n").encode("utf-8"),
            capture_output=True, timeout=6, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ok = proc.returncode == 0
    except Exception:
        ok = False
    if ok:
        _KEY_CACHE["studio"] = key.strip()
        _KEY_FAILED_AT = 0.0
    else:
        _KEY_FAILED_AT = time.time()
    return ok


def gemini_key() -> tuple[str, str]:
    """(키, 출처) — .env 우선, 없으면 기존 소통달력 DPAPI 키."""
    env_key = config.get("GEMINI_API_KEY").strip()
    if env_key:
        return env_key, "설정(.env)"
    studio = read_studio_key()
    if studio:
        return studio, "기존 소통달력 키"
    return "", ""


# ---------------------------------------------------------------- 다이얼로그
def _ps_lit(s) -> str:
    """PowerShell 작은따옴표 문자열 — 따옴표는 두 번 써서 이스케이프한다."""
    text = str(s if s is not None else "").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return "'" + text.replace("'", "''") + "'"


def _run_ps(script: str, timeout: int = 300) -> str:
    exe = "powershell.exe"
    kw = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if IS_WINDOWS else {}
    full = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + script
    proc = subprocess.run(
        [exe, "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-Command", full],
        capture_output=True, timeout=timeout, **kw,
    )
    return proc.stdout.decode("utf-8", "replace").strip()


def pick_file(title: str = "원본 메모(.txt) 선택", filter_: str = "텍스트 파일 (*.txt)|*.txt|모든 파일 (*.*)|*.*") -> str:
    with _DIALOG_LOCK:
        if IS_WINDOWS:
            script = (
                "Add-Type -AssemblyName System.Windows.Forms | Out-Null;"
                "$f = New-Object System.Windows.Forms.Form;"
                "$f.TopMost = $true; $f.ShowInTaskbar = $false; $f.FormBorderStyle = 'None';"
                "$f.StartPosition = 'CenterScreen'; $f.Width = 1; $f.Height = 1; $f.Opacity = 0;"
                "$d = New-Object System.Windows.Forms.OpenFileDialog;"
                f"$d.Title = {_ps_lit(title)};$d.Filter = {_ps_lit(filter_)};$d.Multiselect = $false;"
                "$f.Show(); $f.Activate();"
                "$r = $d.ShowDialog($f); $f.Dispose();"
                "if($r -eq 'OK'){[Console]::Out.Write($d.FileName)}"
            )
            try:
                out = _run_ps(script)
                if out:
                    return out.splitlines()[-1].strip()
            except Exception:
                pass
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askopenfilename(title=title, filetypes=[("텍스트 파일", "*.txt"), ("모든 파일", "*.*")])
            root.destroy()
            return path or ""
        except Exception:
            return ""


def pick_folder(title: str = "폴더 선택") -> str:
    with _DIALOG_LOCK:
        if IS_WINDOWS:
            script = (
                "Add-Type -AssemblyName System.Windows.Forms | Out-Null;"
                "$f = New-Object System.Windows.Forms.Form;"
                "$f.TopMost = $true; $f.ShowInTaskbar = $false; $f.FormBorderStyle = 'None';"
                "$f.StartPosition = 'CenterScreen'; $f.Width = 1; $f.Height = 1; $f.Opacity = 0;"
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
                f"$d.Description = {_ps_lit(title)};$d.ShowNewFolderButton = $false;"
                "$f.Show(); $f.Activate();"
                "$r = $d.ShowDialog($f); $f.Dispose();"
                "if($r -eq 'OK'){[Console]::Out.Write($d.SelectedPath)}"
            )
            try:
                out = _run_ps(script)
                if out:
                    return out.splitlines()[-1].strip()
            except Exception:
                pass
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askdirectory(title=title)
            root.destroy()
            return path or ""
        except Exception:
            return ""


# ---------------------------------------------------------------- 클립보드
def set_clipboard(text: str) -> bool:
    if IS_WINDOWS:
        try:
            script = "$t = [Console]::In.ReadToEnd(); Set-Clipboard -Value $t"
            proc = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script],
                                  input=text.encode("utf-8"), capture_output=True, timeout=15)
            return proc.returncode == 0
        except Exception:
            pass
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        root.destroy()
        return True
    except Exception:
        return False


def reveal(path: str) -> bool:
    p = Path(path)
    if not p.exists():
        return False
    try:
        if IS_WINDOWS:
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif os.name == "posix":
            subprocess.Popen(["xdg-open", str(p)])
        return True
    except Exception:
        return False
