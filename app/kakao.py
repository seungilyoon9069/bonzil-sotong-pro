"""카톡 발송 센터 — 기존 Windows 발송 도구(KakaoBatchSender.exe / LodgingSend.exe) 연결.

- 새 앱은 카톡을 직접 조작하지 않는다. 사용자가 이미 쓰던 exe 를 그대로 호출한다.
- 진행 상황은 exe 가 stdout 으로 내보내는 JSON 줄을 읽어 화면에 전달한다.
- 중단은 원본과 같은 방식으로 '<입력파일>.stop' 파일을 만든다.
- 발송 시작 후 12초에 죽이는 동작은 하지 않는다(원본의 간헐 멈춤 원인). 최대 30분까지 기다린다.
- 채팅방은 앱이 직접 고른다. 열려 있는 PC 카톡 방 목록을 앱이 읽어 보여 주고,
  고른 방마다 exe 를 차례로 호출하므로 발송 창이 닫히거나 다시 누를 일이 없다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import config, studio

LOCK = threading.RLock()
JOB: dict = {"id": "", "kind": "", "state": "idle", "phase": "", "message": "", "log": [],
             "sentText": 0, "sentImages": 0, "item": None, "started": "",
             "room": "", "rooms": [], "roomIndex": 0, "roomTotal": 0}
PROC: subprocess.Popen | None = None
STOP_FILE: Path | None = None
INPUT_FILE: Path | None = None
JOB_LOCK = threading.RLock()
# 방 사이(다음 방으로 넘어가기 전) 중단을 즉시 알아채기 위한 신호.
CANCEL = threading.Event()

GROUP_SLOTS = [2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24]
SLOT_COUNT = 25
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".jfif", ".heic", ".tif", ".tiff"}
SLOT_DIR = re.compile(r"^\s*0?(\d{1,2})\s*(?:번째|번)\s*$")
SLOT_LABELS = {
    1: "첫 인사 문구", 2: "수수료 비교 사진", 3: "수수료 비교 문구",
    4: "플레이스 SEO 사진", 5: "플레이스 SEO 문구", 6: "프라이빗 공간 사진",
    7: "비주얼 콘텐츠 문구", 8: "블로그 체험단 사진", 9: "블로그 체험단 문구",
    10: "인스타그램 사진", 11: "인스타그램 문구", 12: "블로그 기자단 사진",
    13: "블로그 기자단 문구", 14: "네이버 클립 사진", 15: "네이버 클립 문구",
    16: "실제 이용후기 사진", 17: "실제 이용후기 문구", 18: "윤승일 팀장 명함",
    19: "맞춤 컨설팅 문구", 20: "추가 자료 사진", 21: "추가 안내 문구",
    22: "포트폴리오 사진", 23: "포트폴리오 문구", 24: "예약·계약 화면 사진",
    25: "마무리 인사 문구",
}


class SendError(Exception):
    pass


# ---------------------------------------------------------------- 저장 파일
def _texts_path() -> Path:
    return config.DATA / "lodging_texts.json"


def default_texts() -> dict[int, str]:
    try:
        raw = json.loads((config.APP_DIR / "lodging_texts.json").read_text(encoding="utf-8"))
        # texts[0] → 1번, texts[1] → 3번 ... 홀수 번호에 순서대로
        odd = [1, 3, 5, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25]
        return {odd[i]: t for i, t in enumerate(raw[:len(odd)])}
    except Exception:
        return {}


def load_texts() -> dict[str, str]:
    base = {str(k): v for k, v in default_texts().items()}
    if _texts_path().exists():
        try:
            saved = json.loads(_texts_path().read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                base.update({str(k): str(v) for k, v in saved.items() if str(v).strip()})
        except Exception:
            pass
    return base


def save_texts(texts: dict) -> dict:
    clean = {str(int(k)): str(v)[:4000] for k, v in (texts or {}).items() if str(v).strip()}
    config.ensure_dirs()
    _texts_path().write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    return load_texts()


def _labels_path() -> Path:
    return config.DATA / "lodging_labels.json"


def load_labels() -> dict[str, str]:
    """칸 제목(기본값 + 대표님이 고친 이름)."""
    base = {str(k): v for k, v in SLOT_LABELS.items()}
    if _labels_path().exists():
        try:
            saved = json.loads(_labels_path().read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                base.update({str(int(k)): str(v)[:40] for k, v in saved.items()
                             if str(v).strip() and 1 <= int(k) <= SLOT_COUNT})
        except Exception:
            pass
    return base


def save_labels(labels: dict) -> dict:
    clean = {}
    if _labels_path().exists():
        try:
            clean = {k: v for k, v in json.loads(_labels_path().read_text(encoding="utf-8")).items()
                     if str(v).strip()}
        except Exception:
            clean = {}
    for k, v in (labels or {}).items():
        try:
            n = int(k)
        except Exception:
            continue
        if not 1 <= n <= SLOT_COUNT:
            continue
        text = str(v).strip()[:40]
        if text and text != SLOT_LABELS.get(n):
            clean[str(n)] = text
        elif not text:
            clean.pop(str(n), None)
    config.ensure_dirs()
    _labels_path().write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    return load_labels()


def _normalize_order(raw) -> list[int]:
    """1..SLOT_COUNT 카드 순서를 정규화한다(누락 번호는 뒤에 채운다)."""
    seen: set[int] = set()
    out: list[int] = []
    if isinstance(raw, list):
        for v in raw:
            try:
                n = int(v)
            except Exception:
                continue
            if 1 <= n <= SLOT_COUNT and n not in seen:
                seen.add(n)
                out.append(n)
    for n in range(1, SLOT_COUNT + 1):
        if n not in seen:
            out.append(n)
    return out


def load_order() -> list[int]:
    state = config.read_state()
    return _normalize_order(state.get("materials_order"))


def save_order(order: list) -> list[int]:
    cleaned = _normalize_order(order)
    config.write_state({"materials_order": cleaned})
    return cleaned


def materials_state() -> dict:
    state = config.read_state()
    root = resolve_root(state.get("materials_root") or "")
    overrides = state.get("materials_slots") or {}
    scanned = scan_root(root, overrides)
    labels = load_labels()
    return {
        "root": root,
        "groups": scanned.get("groups", {}),
        "samples": scanned.get("samples", {}),
        "overrides": scanned.get("overrides", {}),
        "auto": bool(not state.get("materials_root") and root),
        "texts": load_texts(),
        "labels": labels,
        "order": load_order(),
        "count": SLOT_COUNT,
        "slots": [{
            "number": n,
            "label": labels.get(str(n)) or f"{n}번째",
            "type": "photo" if n in GROUP_SLOTS else "text",
        } for n in range(1, SLOT_COUNT + 1)],
    }


def desktop_candidates() -> list[Path]:
    """윈도우 바탕화면 후보 경로(OneDrive·한글 이름 포함)."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    out = [home / "Desktop", home / "OneDrive" / "Desktop", home / "OneDrive" / "바탕 화면",
           home / "바탕 화면", home / "OneDrive" / "데스크톱"]
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        base = os.environ.get(var)
        if base:
            out += [Path(base) / "Desktop", Path(base) / "바탕 화면"]
    # 실제 바탕화면 경로(레지스트리/셸)
    if os.name == "nt":
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
                out.insert(0, Path(buf.value))
        except Exception:
            pass
    seen, uniq = set(), []
    for p in out:
        try:
            key = str(p).lower()
        except Exception:
            continue
        if key not in seen:
            seen.add(key)
            uniq.append(p)
    return uniq


def resolve_root(root: str = "") -> str:
    """저장된 경로가 없거나 사라졌으면 바탕화면에서 '숙박업 자료 사진' 폴더를 찾는다."""
    if root:
        p = Path(root)
        if p.is_dir():
            return str(p)
    names = ["숙박업 자료 사진", "숙박업 자료", "숙박업자료", "숙박업 자료 사진모음"]
    for base in desktop_candidates():
        try:
            if not base.is_dir():
                continue
        except OSError:
            continue
        for name in names:
            for cand in (base / name, base / name.replace(" ", "")):
                if cand.is_dir() and any(scan_slot_dir(d) for d in cand.iterdir() if d.is_dir()):
                    return str(cand)
    return ""


def _images(folder: Path, recursive: bool = True) -> list[Path]:
    try:
        it = folder.rglob("*") if recursive else folder.iterdir()
        files = [f for f in it if f.is_file() and f.suffix.lower() in IMAGE_EXT]
    except OSError:
        return []
    files.sort(key=lambda f: natural_key(str(f.relative_to(folder))))
    return files


def scan_slot_dir(folder: Path) -> list[Path]:
    return _images(folder)


def scan_root(root: str, overrides: dict | None = None) -> dict:
    """1번째·2번째… 폴더의 사진을 센다. 하위 폴더까지, 확장자 대소문자 무시.

    overrides: {"2": "C:\\...\\내사진"} 처럼 슬롯별로 다른 폴더를 쓸 수 있다.
    """
    overrides = overrides or {}
    p = Path(root) if root else None
    groups: dict[str, list[str]] = {}
    if p and p.is_dir():
        try:
            entries = sorted(p.iterdir(), key=lambda f: natural_key(f.name))
        except OSError:
            entries = []
        for entry in entries:
            if not entry.is_dir():
                continue
            m = SLOT_DIR.match(entry.name)
            if not m or int(m.group(1)) not in GROUP_SLOTS:
                continue
            files = _images(entry)
            if files:
                key = str(int(m.group(1)))
                groups[key] = groups.get(key, []) + [str(f) for f in files]
    used_overrides = {}
    for number, folder in overrides.items():
        try:
            n = int(number)
        except Exception:
            continue
        if n not in GROUP_SLOTS or not folder:
            continue
        files = _images(Path(folder)) if Path(folder).is_dir() else []
        if files:
            groups[str(n)] = [str(f) for f in files]
            used_overrides[str(n)] = folder
    return {
        "root": str(p) if p and p.is_dir() else (root or ""),
        "groups": {k: len(v) for k, v in groups.items()},
        "samples": {k: v[:12] for k, v in groups.items()},
        "paths": groups,
        "overrides": used_overrides,
        "folders": {k: str(Path(v[0]).parent) for k, v in groups.items()},
    }


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


# ---------------------------------------------------------------- 상태
def _reset_job(kind: str) -> dict:
    with JOB_LOCK:
        CANCEL.clear()
        JOB.clear()
        JOB.update({"id": uuid.uuid4().hex[:12], "kind": kind, "state": "running", "phase": "starting",
                    "message": "시작하는 중입니다.", "log": [], "sentText": 0, "sentImages": 0,
                    "item": None, "started": datetime.now().isoformat(timespec="seconds"),
                    "room": "", "rooms": [], "roomIndex": 0, "roomTotal": 0})
        return dict(JOB)


def _log(msg: str) -> None:
    with JOB_LOCK:
        JOB["log"].append(f"{datetime.now():%H:%M:%S}  {msg}")
        if len(JOB["log"]) > 300:
            del JOB["log"][:80]


def job_state() -> dict:
    with JOB_LOCK:
        return json.loads(json.dumps(JOB, ensure_ascii=False))


def busy() -> bool:
    with JOB_LOCK:
        return JOB.get("state") == "running"


# ---------------------------------------------------------------- 실행
def _exe(name: str) -> Path:
    p = studio.find_exe(name)
    if not p:
        raise SendError(
            f"{name} 를 찾지 못했습니다. 기존 소통달력 폴더"
            r"(%LOCALAPPDATA%\BonjilDailyContactsTeam)가 이 PC에 있는지 확인해 주세요."
        )
    return p


def _run_queue(exe: Path, mode: str, payload, *, timeout: int, subjob: bool = False) -> dict:
    """exe 를 실행하고 stdout JSON 줄을 진행 상태로 반영한다."""
    global PROC, STOP_FILE, INPUT_FILE
    config.ensure_dirs()
    tag = f"{mode}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    inp = config.DATA / f"{tag}.json"
    inp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    stop = inp.with_suffix(".json.stop")
    INPUT_FILE, STOP_FILE = inp, stop
    log_path = config.DATA / "send-logs" / f"{tag}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "OPENAI_API_KEY"}
    latest: dict = {}
    try:
        PROC = subprocess.Popen(
            [str(exe), mode, str(inp)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", env=env, bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        inp.unlink(missing_ok=True)
        raise SendError(f"발송 도구를 실행하지 못했습니다. {type(e).__name__}: {e}") from e
    deadline = time.time() + timeout
    # 출력이 없어도 시간이 지나면 멈춘다(예전 12초 즉사 대신 최대 30분).
    def _watchdog():
        with JOB_LOCK:
            if PROC is not None and PROC.poll() is None:
                JOB["message"] = "시간이 초과되어 발송 도구를 종료합니다. 마지막 항목을 카톡에서 확인해 주세요."
                JOB["phase"] = "timeout"
                try:
                    PROC.kill()
                except Exception:
                    pass
    watchdog = threading.Timer(timeout, _watchdog)
    watchdog.daemon = True
    watchdog.start()
    with log_path.open("a", encoding="utf-8") as logf:
        assert PROC.stdout is not None
        for line in PROC.stdout:
            line = line.rstrip("\n")
            if not line:
                continue
            logf.write(line + "\n")
            logf.flush()
            if len(line) > 400_000:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            latest = ev
            with JOB_LOCK:
                if isinstance(ev.get("item"), int):
                    JOB["item"] = ev["item"]
                if isinstance(ev.get("sentText"), int):
                    JOB["sentText"] = ev["sentText"]
                if isinstance(ev.get("sentImages"), int):
                    JOB["sentImages"] = ev["sentImages"]
                if isinstance(ev.get("phase"), str):
                    JOB["phase"] = ev["phase"]
                if isinstance(ev.get("message"), str) and ev["message"]:
                    JOB["message"] = ev["message"]
                if isinstance(ev.get("state"), str):
                    st = ev["state"]
                    if subjob:
                        JOB["state"] = "running"
                    else:
                        JOB["state"] = st if st != "sending" else "running"
                    if st in ("done", "error", "stopped"):
                        break
            if stop.exists():
                _log("중단 요청을 보냈습니다.")
            if time.time() > deadline:
                _log("시간이 초과되어 발송 도구를 종료합니다.")
                PROC.kill()
                break
        try:
            PROC.wait(timeout=4)
        except Exception:
            try:
                PROC.terminate()
                PROC.wait(timeout=2)
            except Exception:
                PROC.kill()
    watchdog.cancel()
    code = PROC.returncode
    PROC = None
    # stop 파일은 지우기 전에 먼저 확인한다(지운 뒤에는 중단인지 알 수 없다).
    stopped = stop.exists() or latest.get("state") == "stopped"
    for p in (inp, stop):
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass
    if latest.get("state") == "error":
        raise SendError(latest.get("message") or "발송 도구가 오류로 끝났습니다.")
    if stopped:
        latest["state"] = "stopped"
    elif latest.get("state") in ("done", "sending") or code == 0:
        latest["state"] = "done"
    return latest


def _bg(kind: str, fn) -> dict:
    job = _reset_job(kind)

    def work():
        try:
            result = fn()
            with JOB_LOCK:
                if JOB.get("state") == "running":
                    JOB["state"] = (result or {}).get("state") or "done"
                if isinstance(result, dict):
                    for k in ("message", "phase", "sentText", "sentImages", "item"):
                        if result.get(k) not in (None, ""):
                            JOB[k] = result[k]
        except SendError as e:
            with JOB_LOCK:
                JOB["state"] = "error"
                JOB["message"] = str(e)
            _log(f"오류 · {e}")
        except Exception as e:
            with JOB_LOCK:
                JOB["state"] = "error"
                JOB["message"] = f"{type(e).__name__}: {e}"
            _log(f"예상치 못한 오류 · {e}")

    threading.Thread(target=work, daemon=True).start()
    return job


def stop() -> dict:
    with JOB_LOCK:
        if JOB.get("state") != "running":
            return job_state()
        JOB["message"] = "중단을 요청했습니다."
        JOB["phase"] = "stopping"
    # 지금 보내는 방은 .stop 파일로, 다음 방으로 넘어가는 것은 CANCEL 로 멈춘다.
    CANCEL.set()
    try:
        if STOP_FILE:
            STOP_FILE.write_text("", encoding="utf-8")
    except Exception:
        pass
    return job_state()


# ---------------------------------------------------------------- 보고서 발송
def inspect_folder(folder: str) -> dict:
    if not folder or not Path(folder).is_absolute():
        raise SendError("보낼 문안과 사진이 들어 있는 폴더를 선택해 주세요.")
    if busy():
        raise SendError("다른 발송이 끝난 뒤 다시 시도해 주세요.")
    exe = _exe("KakaoBatchSender.exe")
    result = _run_queue(exe, "inspect", {"folder": folder, "room": ""}, timeout=30)
    files = []
    try:
        p = Path(folder)
        files = sorted([f.name for f in p.iterdir() if f.is_file()])[:40]
    except Exception:
        pass
    return {"ok": True, "result": result, "files": files}


def start_report(folder: str, room: str = "") -> dict:
    if not folder or not Path(folder).is_absolute():
        raise SendError("보낼 문안과 사진이 들어 있는 폴더를 선택해 주세요.")
    if busy():
        raise SendError("다른 발송이 끝난 뒤 다시 시도해 주세요.")
    exe = _exe("KakaoBatchSender.exe")

    def work():
        _log("보고서 발송을 시작합니다.")
        if room:
            _log(f"채팅방 '{room}' 을(를) 찾습니다.")
        else:
            _log("2초 안에 보낼 카카오톡 채팅방을 클릭해 주세요.")
        return _run_queue(exe, "send", {"folder": folder, "room": (room or "").strip()}, timeout=1800)

    return _bg("report", work)


# ---------------------------------------------------------------- 채팅방 목록
def _rooms_path() -> Path:
    return config.DATA / "lodging_rooms.json"


def load_rooms() -> list[dict]:
    """보낼 채팅방 목록 — 이름과 마지막 발송 시각만 남긴다(사라지지 않고 계속 쌓인다)."""
    try:
        data = json.loads(_rooms_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("rooms")
    if not isinstance(data, list):
        return []
    out, seen = [], set()
    for item in data:
        name = (item.get("name") if isinstance(item, dict) else item)
        name = str(name or "").strip()
        if not name or name.lower() in seen or len(name) > 80:
            continue
        seen.add(name.lower())
        meta = item if isinstance(item, dict) else {}
        out.append({
            "name": name,
            "added": str(meta.get("added") or ""),
            "sentAt": str(meta.get("sentAt") or ""),
            "count": int(meta.get("count") or 0),
        })
    return out


def _write_rooms(rooms: list[dict]) -> list[dict]:
    config.ensure_dirs()
    try:
        tmp = _rooms_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(rooms, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_rooms_path())
    except Exception:
        pass
    return rooms


def save_rooms(names: list) -> list[dict]:
    """화면에서 정한 순서 그대로 목록을 저장한다(지운 방은 빠진다)."""
    old = {r["name"].lower(): r for r in load_rooms()}
    now = datetime.now().isoformat(timespec="seconds")
    out, seen = [], set()
    for raw in (names or []):
        name = str(raw or "").strip()
        if not name or name.lower() in seen or len(name) > 80:
            continue
        seen.add(name.lower())
        prev = old.get(name.lower()) or {}
        out.append({"name": name, "added": prev.get("added") or now,
                    "sentAt": prev.get("sentAt") or "", "count": int(prev.get("count") or 0)})
    return _write_rooms(out)


def remember_rooms(names: list) -> list[dict]:
    """방금 보낸 방을 목록에 남긴다(다음에 또 고를 수 있게)."""
    rooms = load_rooms()
    index = {r["name"].lower(): r for r in rooms}
    now = datetime.now().isoformat(timespec="seconds")
    for raw in (names or []):
        name = str(raw or "").strip()
        if not name:
            continue
        hit = index.get(name.lower())
        if hit:
            hit["sentAt"] = now
            hit["count"] = int(hit.get("count") or 0) + 1
        else:
            item = {"name": name, "added": now, "sentAt": now, "count": 1}
            rooms.append(item)
            index[name.lower()] = item
    return _write_rooms(rooms)


def _window_rooms() -> list[str]:
    """열려 있는 PC 카톡 채팅방 창 제목을 읽는다(윈도우 전용, 실패하면 빈 목록)."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return []
    titles: list[str] = []
    seen: set[str] = set()
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.IsWindowVisible.argtypes = [wintypes.HWND]

        def _proc_name(hwnd) -> str:
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if not pid.value:
                return ""
            handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if not handle:
                return ""
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                    return ""
                return os.path.basename(buf.value).lower()
            finally:
                k32.CloseHandle(handle)

        def _class_name(hwnd) -> str:
            buf = ctypes.create_unicode_buffer(256)
            u32.GetClassNameW(hwnd, buf, 256)
            return buf.value.lower()

        def _callback(hwnd, _lparam):
            try:
                if not u32.IsWindowVisible(hwnd):
                    return True
                length = u32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                u32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if not title or title.lower() in seen:
                    return True
                if title in ("카카오톡", "KakaoTalk"):
                    return True
                proc = _proc_name(hwnd)
                cls = _class_name(hwnd)
                if not (proc.startswith("kakaotalk") or "kakao" in cls or cls.startswith("eva")):
                    return True
                seen.add(title.lower())
                titles.append(title)
            except Exception:
                return True
            return True

        u32.EnumWindows(WNDENUMPROC(_callback), 0)
    except Exception:
        return []
    return titles


def rooms_state() -> dict:
    return {"items": load_rooms(), "windows": os.name == "nt"}


def detect_rooms() -> dict:
    """PC 카톡에 열려 있는 방을 읽어 목록에 더한다."""
    found = _window_rooms()
    rooms = load_rooms()
    known = {r["name"].lower() for r in rooms}
    now = datetime.now().isoformat(timespec="seconds")
    added = 0
    for name in found:
        if name.lower() in known:
            continue
        rooms.append({"name": name, "added": now, "sentAt": "", "count": 0})
        known.add(name.lower())
        added += 1
    if added:
        rooms = _write_rooms(rooms)
    return {"items": rooms, "detected": found, "added": added, "windows": os.name == "nt"}


def _room_list(payload: dict) -> list[str]:
    """이번 발송에서 보낼 방 이름(선택한 순서 그대로, 중복 없이)."""
    names = []
    raw = payload.get("rooms")
    if isinstance(raw, list):
        names += [str(r or "").strip() for r in raw]
    names.append(str(payload.get("room") or "").strip())
    out = []
    for name in names:
        if name and name not in out:
            out.append(name)
    if len(out) > 12:
        raise SendError("한 번에 12개 방까지 보낼 수 있습니다.")
    return out


def _sleep_cancel(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end and not CANCEL.is_set():
        time.sleep(0.2)


# ---------------------------------------------------------------- 숙박업 자료 발송
def start_materials(payload: dict) -> dict:
    if busy():
        raise SendError("다른 발송이 끝난 뒤 다시 시도해 주세요.")
    exe = _exe("KakaoBatchSender.exe")
    root = (payload.get("root") or "").strip()
    texts = payload.get("texts") or load_texts()
    skip = {int(n) for n in (payload.get("skip") or [])}
    start_at = int(payload.get("start") or 1)
    scanned = scan_root(root, _overrides(root)) if root else {"groups": {}, "paths": {}}
    groups = scanned.get("groups") or {}
    paths = scanned.get("paths") or {}

    order = _normalize_order(payload.get("order") or load_order())
    start_pos = order.index(start_at) if start_at in order else 0

    items = []
    missing = []
    for n in order[start_pos:]:
        if n in skip:
            continue
        if n in GROUP_SLOTS:
            files = paths.get(str(n)) or []
            if not files:
                missing.append(f"{n}번째 사진 폴더")
                continue
            # 사진 장수 제한 없음 — 폴더에 있는 만큼 그대로 보낸다.
            items.append({"number": n, "paths": files})
        else:
            text = str(texts.get(str(n)) or "").strip()
            if not text:
                missing.append(f"{n}번 문구")
                continue
            if len(text) > 4000:
                raise SendError(f"{n}번 문구가 4,000자를 넘습니다. 줄여 주세요.")
            items.append({"number": n, "text": text})
    if not items:
        raise SendError("보낼 자료가 없습니다. 문구나 사진 폴더를 먼저 채워 주세요.")
    if not root and any(i.get("paths") for i in items):
        raise SendError("사진 폴더를 먼저 연결해 주세요.")

    def work():
        import shutil
        rooms = _room_list(payload)
        _log(f"{len(items)}개 항목을 순서대로 보냅니다." + (f" (건너뜀: {', '.join(missing)})" if missing else ""))
        if not rooms:
            stage_dir = _stage_materials_folder(items)
            try:
                _log("2초 안에 보낼 카카오톡 채팅방을 클릭해 주세요.")
                return _run_queue(exe, "send", {"folder": str(stage_dir), "room": ""}, timeout=1800)
            finally:
                shutil.rmtree(stage_dir, ignore_errors=True)
        return _send_materials_rooms(exe, items, rooms)

    return _bg("materials", work)


def _stage_materials_folder(items: list) -> Path:
    """KakaoBatchSender.exe 'send' 모드가 읽을 수 있도록 발송 순번(seq)으로 임시 폴더를 만든다."""
    import shutil
    stage = config.DATA / "send-stage" / f"mat-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    stage.mkdir(parents=True, exist_ok=True)
    for seq, item in enumerate(items, 1):
        if "text" in item:
            body = str(item["text"] or "").strip()
            if body:
                (stage / f"{seq:02d}_text.txt").write_text(body, encoding="utf-8")
        elif "paths" in item:
            for i, src_str in enumerate(item["paths"] or [], 1):
                src = Path(src_str)
                if not src.is_file():
                    continue
                ext = src.suffix or ".jpg"
                dst = stage / f"{seq:02d}_{i:03d}{ext}"
                try:
                    os.link(src, dst)
                except Exception:
                    shutil.copy2(src, dst)
    return stage


def _bring_room_to_front(room: str) -> None:
    """Windows 포커스 잠금을 우회해 대상 카톡 채팅방 창을 강제로 맨 앞으로 띄운다."""
    if os.name != "nt" or not room:
        return
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.SetForegroundWindow.argtypes = [wintypes.HWND]
        u32.BringWindowToTop.argtypes = [wintypes.HWND]
        u32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        k32.GetCurrentThreadId.restype = wintypes.DWORD

        u32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
        target_low = room.strip().lower()
        exact_hwnd = None
        partial_hwnd = None

        def _cb(hwnd, _lp):
            nonlocal exact_hwnd, partial_hwnd
            if not u32.IsWindowVisible(hwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(256)
            u32.GetClassNameW(hwnd, cls_buf, 256)
            cls = cls_buf.value.lower()
            if not ("kakao" in cls or cls.startswith("eva")):
                return True
            ln = u32.GetWindowTextLengthW(hwnd)
            if ln <= 0:
                return True
            buf = ctypes.create_unicode_buffer(ln + 1)
            u32.GetWindowTextW(hwnd, buf, ln + 1)
            t = buf.value.strip()
            if not t or t in ("카카오톡", "KakaoTalk"):
                return True
            t_low = t.lower()
            if t_low == target_low:
                exact_hwnd = hwnd
                return False
            if target_low in t_low and partial_hwnd is None:
                partial_hwnd = hwnd
            return True

        u32.EnumWindows(WNDENUMPROC(_cb), 0)
        hwnd = exact_hwnd or partial_hwnd
        if not hwnd:
            _log(f"카톡방 창을 찾지 못했습니다: '{room}'")
            return
        u32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint, ctypes.c_size_t]
        for _ in range(3):
            fg = u32.GetForegroundWindow()
            if fg == hwnd:
                break
            fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
            cur_tid = k32.GetCurrentThreadId()
            tgt_tid = u32.GetWindowThreadProcessId(hwnd, None)
            attached = False
            if fg_tid and fg_tid != cur_tid:
                attached = bool(u32.AttachThreadInput(cur_tid, fg_tid, True))
            try:
                u32.keybd_event(0x12, 0, 0, 0)  # VK_MENU down
                u32.ShowWindow(hwnd, 9)  # SW_RESTORE
                u32.BringWindowToTop(hwnd)
                u32.SetForegroundWindow(hwnd)
                if tgt_tid and tgt_tid != cur_tid:
                    u32.AttachThreadInput(cur_tid, tgt_tid, True)
                    u32.SetForegroundWindow(hwnd)
                    u32.AttachThreadInput(cur_tid, tgt_tid, False)
            finally:
                u32.keybd_event(0x12, 0, 2, 0)  # VK_MENU up
                if attached:
                    u32.AttachThreadInput(cur_tid, fg_tid, False)
            time.sleep(0.25)
        if u32.GetForegroundWindow() != hwnd:
            fg_now = u32.GetForegroundWindow()
            ln2 = u32.GetWindowTextLengthW(fg_now) if fg_now else 0
            b2 = ctypes.create_unicode_buffer(max(ln2, 0) + 1)
            if ln2 > 0:
                u32.GetWindowTextW(fg_now, b2, ln2 + 1)
            _log(f"카톡방 앞 화면 전환 미확인 (현재 앞 창: '{b2.value}')")
    except Exception:
        pass


def _run_ps_room(room: str, items: list, *, timeout: int = 1800, subjob: bool = False) -> dict:
    """PowerShell STA 네이티브 발송기(kakao_send.ps1)로 지정된 카톡방에 순차 발송한다."""
    global PROC, STOP_FILE, INPUT_FILE
    if os.name != "nt":
        raise SendError("Windows 환경에서만 카카오톡 자동 발송이 가능합니다.")
    ps_script = Path(__file__).resolve().parent / "kakao_send.ps1"
    if not ps_script.is_file():
        raise SendError("발송 스크립트(kakao_send.ps1)를 찾지 못했습니다.")
    config.ensure_dirs()
    tag = f"ps-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    inp = config.DATA / f"{tag}.json"
    stop = inp.with_suffix(".json.stop")
    inp.write_text(json.dumps({
        "room": room,
        "items": items,
        "stopFile": str(stop),
    }, ensure_ascii=False), encoding="utf-8-sig")
    INPUT_FILE, STOP_FILE = inp, stop
    log_path = config.DATA / "send-logs" / f"{tag}.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    latest: dict = {}
    try:
        PROC = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-STA",
             "-File", str(ps_script), str(inp)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        inp.unlink(missing_ok=True)
        raise SendError(f"PowerShell 발송기를 실행하지 못했습니다. {type(e).__name__}: {e}") from e
    deadline = time.time() + timeout

    def _watchdog():
        with JOB_LOCK:
            if PROC is not None and PROC.poll() is None:
                JOB["message"] = "시간이 초과되어 발송을 종료합니다."
                JOB["phase"] = "timeout"
                try:
                    PROC.kill()
                except Exception:
                    pass

    watchdog = threading.Timer(timeout, _watchdog)
    watchdog.daemon = True
    watchdog.start()
    with log_path.open("a", encoding="utf-8") as logf:
        assert PROC.stdout is not None
        for line in PROC.stdout:
            line = line.rstrip("\n")
            if not line:
                continue
            logf.write(line + "\n")
            logf.flush()
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            latest = ev
            with JOB_LOCK:
                if isinstance(ev.get("item"), int):
                    JOB["item"] = ev["item"]
                if isinstance(ev.get("sentText"), int):
                    JOB["sentText"] = ev["sentText"]
                if isinstance(ev.get("sentImages"), int):
                    JOB["sentImages"] = ev["sentImages"]
                if isinstance(ev.get("phase"), str):
                    JOB["phase"] = ev["phase"]
                if isinstance(ev.get("message"), str) and ev["message"]:
                    JOB["message"] = ev["message"]
                if isinstance(ev.get("state"), str):
                    st = ev["state"]
                    if subjob:
                        JOB["state"] = "running"
                    else:
                        JOB["state"] = st if st != "sending" else "running"
                    if st in ("done", "error", "stopped"):
                        break
            if time.time() > deadline:
                _log("시간이 초과되어 발송 도구를 종료합니다.")
                PROC.kill()
                break
        try:
            PROC.wait(timeout=4)
        except Exception:
            try:
                PROC.terminate()
                PROC.wait(timeout=2)
            except Exception:
                PROC.kill()
    watchdog.cancel()
    code = PROC.returncode
    stderr_out = ""
    try:
        if PROC.stderr:
            stderr_out = PROC.stderr.read().strip()
    except Exception:
        pass
    PROC = None
    stopped = stop.exists() or latest.get("state") == "stopped"
    for p in (inp, stop):
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass
    if latest.get("state") == "error":
        raise SendError(latest.get("message") or "발송 중 오류가 발생했습니다.")
    if not latest and code not in (0, None):
        raise SendError(stderr_out[:300] or f"발송기가 비정상 종료되었습니다(코드 {code}).")
    if stopped:
        latest["state"] = "stopped"
    elif latest.get("state") in ("done", "sending") or code == 0:
        latest["state"] = "done"
    return latest


def _send_materials_rooms(exe: Path, items: list, rooms: list[str]) -> dict:
    """고른 방마다 같은 자료를 차례로 보낸다(방 하나가 실패해도 다음 방으로 계속)."""
    import shutil
    total = len(rooms)
    with JOB_LOCK:
        JOB["rooms"] = [{"name": r, "state": "waiting", "message": ""} for r in rooms]
        JOB["roomTotal"] = total
        JOB["roomIndex"] = 0
    remember_rooms(rooms)
    stage_dir = _stage_materials_folder(items)
    failed: list[str] = []
    done = 0
    try:
        for idx, room in enumerate(rooms, 1):
            if CANCEL.is_set():
                break
            with JOB_LOCK:
                JOB["state"] = "running"
                JOB["roomIndex"] = idx
                JOB["room"] = room
                JOB["rooms"][idx - 1]["state"] = "sending"
                JOB["message"] = f"{idx}/{total} · '{room}' 으로 보내는 중입니다."
                JOB["phase"] = "발송 중"
            _log(f"[{idx}/{total}] '{room}' 으로 {len(items)}개 항목을 보냅니다.")
            try:
                _bring_room_to_front(room)
                _sleep_cancel(0.4)
                if CANCEL.is_set():
                    break
                result = _run_queue(exe, "send", {"folder": str(stage_dir), "room": room}, timeout=1800, subjob=True)
                if not result:
                    raise SendError("방을 찾지 못한 것 같습니다. 카톡에서 방 이름을 확인해 주세요.")
            except SendError as e:
                failed.append(room)
                with JOB_LOCK:
                    JOB["rooms"][idx - 1]["state"] = "error"
                    JOB["rooms"][idx - 1]["message"] = str(e)
                _log(f"[{idx}/{total}] '{room}' 실패 · {e}")
                if CANCEL.is_set():
                    break
                _sleep_cancel(1.5)
                continue
            if (result or {}).get("state") == "stopped":
                with JOB_LOCK:
                    JOB["rooms"][idx - 1]["state"] = "stopped"
                _log(f"[{idx}/{total}] '{room}' 발송을 중단했습니다.")
                break
            done += 1
            with JOB_LOCK:
                JOB["rooms"][idx - 1]["state"] = "done"
                JOB["message"] = f"{idx}/{total} · '{room}' 완료 ✓"
            _log(f"[{idx}/{total}] '{room}' 완료 ✓")
            if CANCEL.is_set():
                break
            if idx < total:
                _log(f"다음 방으로 넘어갑니다({idx + 1}/{total}).")
                _sleep_cancel(2.0)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    stopped = CANCEL.is_set()
    if stopped:
        msg = f"{total}개 방 중 {done}개 보냄 · 나머지는 중단했습니다."
        _log(msg)
        return {"state": "stopped", "message": msg}
    if failed and done == 0:
        raise SendError(f"{total}개 방 모두 발송하지 못했습니다. 방 이름과 카톡 창 상태를 확인해 주세요.")
    if failed:
        msg = f"{total}개 방 중 {done}개 완료, {len(failed)}개 실패({', '.join(failed)})."
    else:
        msg = f"{total}개 방에 모두 보냈습니다."
    _log(msg)
    return {"state": "done", "message": msg}


def copy_text(number: int, text: str) -> dict:
    if not str(text or "").strip():
        raise SendError("복사할 문구가 비어 있습니다.")
    ok = studio.set_clipboard(text)
    if not ok:
        raise SendError("클립보드에 복사하지 못했습니다.")
    return {"ok": True, "copied": number}


def copy_images(number: int, root: str) -> dict:
    if busy():
        raise SendError("다른 발송이 끝난 뒤 다시 시도해 주세요.")
    scanned = scan_root(root, _overrides(root))
    files = (scanned.get("paths") or {}).get(str(number)) or []
    if not files:
        raise SendError(f"{number}번째 폴더에 사진이 없습니다. 폴더 지정이나 사진 추가로 채워 주세요.")
    exe = _exe("LodgingSend.exe")
    result = _run_queue(exe, "copy", files, timeout=120)
    return {"ok": True, "result": result, "count": len(files)}


def reveal_slot(number: int, root: str) -> dict:
    scanned = scan_root(root, _overrides(root))
    files = (scanned.get("paths") or {}).get(str(number)) or []
    folder = (scanned.get("folders") or {}).get(str(number)) or ""
    if folder:
        studio.reveal(folder)
        return {"ok": True, "folder": folder, "count": len(files)}
    raise SendError(f"{number}번째 폴더에 사진이 없습니다. [폴더 지정]으로 사진 폴더를 골라 주세요.")


def _overrides(root: str) -> dict:
    state = config.read_state()
    return state.get("materials_slots") or {}


def slot_files(number: int, root: str = "") -> list[str]:
    state = config.read_state()
    scanned = scan_root(root or state.get("materials_root") or "", state.get("materials_slots") or {})
    return (scanned.get("paths") or {}).get(str(int(number))) or []


def set_slot_folder(number: int, folder: str) -> dict:
    n = int(number)
    if n not in GROUP_SLOTS:
        raise SendError("사진 칸 번호가 아닙니다.")
    path = Path(folder)
    if not path.is_dir():
        raise SendError("폴더를 찾지 못했습니다.")
    files = _images(path)
    if not files:
        raise SendError(f"{path.name} 폴더에 사진이 없습니다.")
    state = config.read_state()
    overrides = dict(state.get("materials_slots") or {})
    overrides[str(n)] = str(path)
    config.write_state({"materials_slots": overrides})
    return {"number": n, "folder": str(path), "count": len(files)}


def save_slot_images(number: int, files: list[dict]) -> dict:
    """화면에서 고른 사진을 root 의 N번째 폴더에 저장한다(드래그·파일 선택)."""
    import base64
    n = int(number)
    if n not in GROUP_SLOTS:
        raise SendError("사진 칸 번호가 아닙니다.")
    if not files:
        raise SendError("저장할 사진이 없습니다.")
    state = config.read_state()
    root = resolve_root(state.get("materials_root") or "")
    if not root:
        root = str(config.DATA / "lodging-materials")
    target = Path(root) / f"{n}번째"
    target.mkdir(parents=True, exist_ok=True)
    saved = 0
    for item in files:
        name = Path(str(item.get("name") or "photo.jpg")).name
        if Path(name).suffix.lower() not in IMAGE_EXT:
            name += ".jpg"
        try:
            data = base64.b64decode(str(item.get("data") or ""), validate=False)
        except Exception:
            continue
        if not data:
            continue
        dest = target / name
        i = 2
        while dest.exists():
            dest = target / f"{Path(name).stem}({i}){Path(name).suffix}"
            i += 1
        dest.write_bytes(data)
        saved += 1
    config.write_state({"materials_root": root})
    overrides = dict(state.get("materials_slots") or {})
    overrides.pop(str(n), None)
    config.write_state({"materials_slots": overrides})
    scanned = scan_root(root)
    return {"ok": True, "root": root, "saved": saved, "groups": scanned.get("groups", {}),
            "samples": scanned.get("samples", {})}


# ---------------------------------------------------------------- 이력
def history(limit: int = 30) -> list[dict]:
    folder = config.DATA / "send-logs"
    if not folder.exists():
        return []
    kind_map = {"send": "보고서", "lodging": "숙박업 자료", "inspect": "미리보기", "copy": "사진 복사"}
    out = []
    for p in sorted(folder.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:limit]:
        last = {}
        count = 0
        try:
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                count += 1
                try:
                    ev = json.loads(line)
                    if isinstance(ev, dict):
                        last = ev
                except Exception:
                    continue
        except Exception:
            continue
        name = p.stem
        prefix = name.split("-")[0]
        out.append({
            "name": p.name,
            "kind": kind_map.get(prefix, prefix),
            "when": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "state": last.get("state") or "",
            "message": last.get("message") or "",
            "sentText": last.get("sentText") or 0,
            "sentImages": last.get("sentImages") or 0,
            "lines": count,
        })
    return out
