"""2단계 AI 호출: Gemini 무료 API, Claude API.

표준 라이브러리(urllib)만 쓴다. 키는 요청 헤더/쿼리에만 쓰고 저장하지 않는다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import config
from .util import parse_json_loose


class AIError(Exception):
    pass


def _post(url: str, body: dict, headers: dict, timeout: int = 300) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:1200]
        except Exception:
            pass
        raise AIError(_explain_http(e.code, detail)) from e
    except urllib.error.URLError as e:
        raise AIError(f"인터넷 연결을 확인해 주세요. ({getattr(e, 'reason', e)})") from e
    except Exception as e:
        raise AIError(f"{type(e).__name__} · {e}") from e
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise AIError("AI 응답을 해석하지 못했습니다.") from e


def _explain_http(code: int, detail: str) -> str:
    low = (detail or "").lower()
    if code == 401 or "api key not valid" in low or "invalid api key" in low or "authentication" in low:
        return "API 키가 올바르지 않습니다. 설정에서 키를 다시 확인해 주세요."
    if code == 403:
        return "이 키로는 호출 권한이 없습니다. 키 발급 화면에서 API 사용 설정을 확인해 주세요."
    if code == 429 or "quota" in low or "rate limit" in low:
        return "무료 한도 또는 호출 한도를 넘었습니다. 잠시 뒤 다시 시도하거나 다른 모드를 쓰세요."
    if code == 400 and ("credit" in low or "billing" in low):
        return "API 크레딧이 부족합니다. 프롬프트 복사(0원) 모드를 쓰시면 됩니다."
    if code == 404:
        return "모델 이름을 찾지 못했습니다. 설정의 모델 이름을 확인해 주세요."
    if code >= 500:
        return "AI 서버가 잠시 응답하지 않습니다. 1~2분 뒤 다시 시도해 주세요."
    return f"AI 호출 실패 (HTTP {code}) · {detail[:300]}"


def _gemini_key() -> str:
    key = config.get("GEMINI_API_KEY").strip()
    if key:
        return key
    try:  # 기존 소통달력의 DPAPI 키(%LOCALAPPDATA%\BonjilDailyContactsTeam)를 빌려 쓴다.
        from . import studio
        return studio.gemini_key()[0]
    except Exception:
        return ""


def gemini(prompt: str, *, model: str = "", temperature: float = 0.4, max_tokens: int = 12000) -> str:
    key = _gemini_key()
    if not key:
        raise AIError("Gemini API 키가 없습니다. 설정에서 키를 넣거나 프롬프트 복사 모드를 쓰세요.")
    model = (model or config.get("MODEL_GEMINI") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": int(max_tokens),
            "responseMimeType": "application/json",
        },
    }
    try:
        data = _post(url, body, {}, timeout=300)
    except AIError as e:
        # responseMimeType 을 지원하지 않는 모델이면 빼고 한 번 더
        if "HTTP 400" in str(e) or "해석" in str(e):
            body["generationConfig"].pop("responseMimeType", None)
            data = _post(url, body, {}, timeout=300)
        else:
            raise
    cands = data.get("candidates") or []
    if not cands:
        fb = data.get("promptFeedback") or {}
        raise AIError(f"AI가 답을 만들지 못했습니다. ({fb.get('blockReason') or '이유 없음'})")
    parts = ((cands[0].get("content") or {}).get("parts") or [])
    text = "\n".join(p.get("text", "") for p in parts if p.get("text"))
    if not text.strip():
        raise AIError("AI 응답이 비어 있습니다. 다시 시도해 주세요.")
    return text


def ask_gemini(prompt: str, *, model: str = "", temperature: float = 0.6, max_tokens: int = 900) -> str:
    """JSON 없이 글 답변을 받는다(AI 검색 실측 질의용)."""
    key = _gemini_key()
    if not key:
        raise AIError("Gemini API 키가 없습니다. 설정에서 키를 넣어 주세요.")
    model = (model or config.get("MODEL_GEMINI") or "gemini-2.5-flash").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": int(max_tokens)},
    }
    data = _post(url, body, {}, timeout=120)
    cands = data.get("candidates") or []
    if not cands:
        raise AIError("Gemini가 답을 만들지 못했습니다.")
    parts = ((cands[0].get("content") or {}).get("parts") or [])
    return "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()


def claude(prompt: str, *, model: str = "", temperature: float = 0.4, max_tokens: int = 12000) -> str:
    key = config.get("ANTHROPIC_API_KEY").strip()
    if not key:
        raise AIError("Claude API 키가 없습니다. 설정에서 키를 넣거나 프롬프트 복사 모드를 쓰세요.")
    model = (model or config.get("MODEL_CLAUDE") or "claude-sonnet-4-5").strip()
    body = {
        "model": model,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
        "system": "너는 한국 숙박업 네이버 플레이스 진단 실무자다. 요청한 JSON만 출력한다.",
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    data = _post("https://api.anthropic.com/v1/messages", body, headers, timeout=300)
    blocks = data.get("content") or []
    text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    if not text.strip():
        raise AIError("AI 응답이 비어 있습니다. 다시 시도해 주세요.")
    return text


def run(provider: str, prompt: str) -> tuple[dict, str]:
    """provider: gemini | claude. (JSON, 원문)"""
    if provider == "gemini":
        raw = gemini(prompt)
    elif provider in ("claude", "anthropic"):
        raw = claude(prompt)
    else:
        raise AIError(f"알 수 없는 모드입니다: {provider}")
    try:
        obj = parse_json_loose(raw)
    except ValueError as e:
        raise AIError(f"{e} (원문 길이 {len(raw)}자)") from e
    return obj, raw
