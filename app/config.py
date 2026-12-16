"""경로·설정 관리 (소통달력 PRO).

설정(.env)은 프로그램 폴더의 한 파일에만 저장한다.
API 키는 코드·로그·리포트에 남기지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
WEB_DIR = ROOT / "web"
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
SAMPLES = ROOT / "samples"
OUTPUT = ROOT / "output"
DATA = ROOT / "data"
BACKUPS = ROOT / "backups"
ENV_PATH = ROOT / ".env"
STATE_PATH = DATA / "state.json"


def _read_version(default: str = "3.2.9") -> str:
    """version.json 한 곳에서 버전을 읽는다(자동 업데이트가 이 파일을 바꾼다)."""
    try:
        data = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        v = str(data.get("version") or "").strip()
        if v:
            return v
    except Exception:
        pass
    return default


VERSION = _read_version()

DEFAULTS = {
    "PORT": "3458",
    # AI (진단·브리핑·답장 공용)
    "GEMINI_API_KEY": "",
    "ANTHROPIC_API_KEY": "",
    "NAVER_AD_CUSTOMER_ID": "",
    "NAVER_AD_API_KEY": "",
    "NAVER_AD_SECRET_KEY": "",
    "ADLOG_USER_ID": "bonzilplus1",
    "ADLOG_API_KEY": "",
    "MODEL_GEMINI": "gemini-2.5-flash",
    "MODEL_CLAUDE": "claude-sonnet-4-5",
    "MAX_TOKENS": "12000",
    "AI_TEMPERATURE": "0.4",
    # 리포트 작성자 정보
    "COMPANY": "(주)본질을 더하다",
    "AUTHOR_NAME": "윤승일",
    "AUTHOR_TITLE": "팀장",
    "AUTHOR_PHONE": "070-4544-6992",
    "REPORT_SUBTITLE": "네이버 플레이스 · 지도 채널 종합 진단",
    "REPORT_KICKER": "NAVER PLACE · MAP CHANNEL DIAGNOSIS",
    # 수집
    "COMPETITOR_COUNT": "3",
    "MARKET_DEPTH": "100",
    "SCREENSHOT": "true",
    "HEADLESS": "true",
    # 브라우저 실행 파일을 직접 지정하고 싶을 때
    "BROWSER_PATH": "",
    # 영업 설정
    "CALL_GOAL": "60",
    "BRIEF_MODEL": "",           # 비우면 MODEL_GEMINI
    "STUDIO_DIR": "",            # 비우면 %LOCALAPPDATA%\BonjilDailyContactsTeam 자동 탐색
    "MEMO_PATH": "",             # 마지막으로 연결한 원본 메모(.txt)
}

_lock = threading.RLock()
_cache: dict | None = None


def ensure_dirs() -> None:
    for d in (OUTPUT, DATA, ASSETS, FONTS, SAMPLES, BACKUPS):
        d.mkdir(parents=True, exist_ok=True)


def _parse_env(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out[k.strip()] = v
    return out


def load(reload: bool = False) -> dict:
    global _cache
    with _lock:
        if _cache is not None and not reload:
            return dict(_cache)
        values = dict(DEFAULTS)
        if ENV_PATH.exists():
            try:
                values.update(_parse_env(ENV_PATH.read_text(encoding="utf-8")))
            except Exception:
                pass
        for key in DEFAULTS:
            if os.environ.get(key):
                values[key] = os.environ[key]
        _cache = values
        return dict(values)


def get(key: str, default: str = "") -> str:
    return str(load().get(key, default))


def as_bool(key: str, default: bool = False) -> bool:
    v = get(key, "true" if default else "false").strip().lower()
    return v in ("1", "true", "yes", "y", "on")


def as_int(key: str, default: int) -> int:
    try:
        return int(float(get(key, str(default))))
    except Exception:
        return default


def _env_value(v) -> str:
    """.env 한 줄에 들어갈 수 있게 정리한다(값에 줄바꿈이 있으면 다른 키가 끊기게 된다)."""
    return re.sub(r"[\r\n]+", " ", "" if v is None else str(v)).strip()


def update(changes: dict) -> dict:
    """바꿀 값만 .env에 다시 쓴다. 기존 주석과 순서는 최대한 보존한다."""
    global _cache
    with _lock:
        current = load(reload=True)
        changes = {k: _env_value(v) for k, v in (changes or {}).items()}
        current.update(changes)

        lines: list[str] = []
        if ENV_PATH.exists():
            try:
                lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
            except Exception:
                lines = []
        if not lines:
            lines = ["# 본질을 더하다 · 소통달력 PRO 설정", ""]

        written = set()
        out = []
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k = s.split("=", 1)[0].strip()
                if k in changes:
                    out.append(f"{k}={current[k]}")
                    written.add(k)
                    continue
            out.append(line)
        for k in changes:
            if k not in written:
                out.append(f"{k}={current[k]}")
        ENV_PATH.write_text("\n".join(out) + "\n", encoding="utf-8")
        _cache = current
        return dict(current)


def public_settings() -> dict:
    """화면에 내려도 되는 값만. API 키는 원문 대신 설정 여부만 알려 준다."""
    v = load()
    return {
        "company": v["COMPANY"],
        "author_name": v["AUTHOR_NAME"],
        "author_title": v["AUTHOR_TITLE"],
        "author_phone": v["AUTHOR_PHONE"],
        "report_subtitle": v["REPORT_SUBTITLE"],
        "report_kicker": v["REPORT_KICKER"],
        "model_gemini": v["MODEL_GEMINI"],
        "model_claude": v["MODEL_CLAUDE"],
        "has_gemini": bool(v["GEMINI_API_KEY"].strip()),
        "has_anthropic": bool(v["ANTHROPIC_API_KEY"].strip()),
        "has_naver_ad": bool(v["NAVER_AD_CUSTOMER_ID"].strip() and v["NAVER_AD_API_KEY"].strip() and v["NAVER_AD_SECRET_KEY"].strip()),
        "has_adlog": bool((v.get("ADLOG_USER_ID") or "").strip() and (v.get("ADLOG_API_KEY") or "").strip()),
        "adlog_user_id": (v.get("ADLOG_USER_ID") or "").strip() or "bonzilplus1",
        "call_goal": as_int("CALL_GOAL", 60),
        "studio_dir": v["STUDIO_DIR"],
        "port": v["PORT"],
        "version": VERSION,
        "root": str(ROOT),
    }


# ---------------------------------------------------------------- 앱 상태
def read_state() -> dict:
    try:
        if STATE_PATH.exists():
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def write_state(patch: dict) -> dict:
    with _lock:
        state = read_state()
        state.update(patch or {})
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            tmp = STATE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(STATE_PATH)
        except Exception:
            pass
        return state
