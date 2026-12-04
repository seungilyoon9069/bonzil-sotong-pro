"""Gemini 호출 (브리핑·카톡 답장 공용).

키는 .env → 기존 소통달력 DPAPI 순서로 찾는다. 키 원문은 화면·로그에 남기지 않는다.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from . import config, studio

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(Exception):
    pass


def key_info() -> dict:
    key, source = studio.gemini_key()
    return {
        "has_key": bool(key),
        "source": source,
        "model": config.get("BRIEF_MODEL").strip() or config.get("MODEL_GEMINI", "gemini-2.5-flash"),
    }


def _explain(code: int, detail: str) -> str:
    low = (detail or "").lower()
    if code == 400 and ("api key not valid" in low or "invalid" in low and "key" in low):
        return "Gemini 키가 올바르지 않습니다. 설정에서 키를 다시 확인해 주세요."
    if code in (401, 403):
        return "Gemini 키 권한을 확인해 주세요. Google AI Studio에서 키와 프로젝트를 확인하면 됩니다."
    if code == 429 or "quota" in low or "rate limit" in low:
        return "Gemini 무료 한도에 도달했습니다. 잠시 뒤 다시 시도하거나, 프롬프트 복사(0원) 모드로 Claude·ChatGPT에 붙여넣어 주세요."
    if code == 404:
        return "Gemini 모델 이름을 찾지 못했습니다. 설정의 모델 이름을 확인해 주세요."
    if code >= 500:
        return "Gemini 서버가 잠시 응답하지 않습니다. 1~2분 뒤 다시 시도해 주세요."
    return f"Gemini 호출에 실패했습니다. (HTTP {code})"


def generate(prompt: str, *, system: str = "", temperature: float = 0.45, max_tokens: int = 2200,
             json_mode: bool = False, timeout: int = 180) -> str:
    key, source = studio.gemini_key()
    if not key:
        raise LLMError("Gemini 키가 없습니다. 설정에서 키를 넣거나 프롬프트 복사(0원) 모드를 쓰세요.")
    model = config.get("BRIEF_MODEL").strip() or config.get("MODEL_GEMINI", "gemini-2.5-flash")
    body: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": float(temperature), "maxOutputTokens": int(max_tokens)},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(ENDPOINT.format(model=model), data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("x-goog-api-key", key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:800]
        except Exception:
            detail = ""
        raise LLMError(_explain(e.code, detail)) from e
    except urllib.error.URLError as e:
        raise LLMError(f"인터넷 연결을 확인해 주세요. ({getattr(e, 'reason', e)})") from e
    except Exception as e:
        raise LLMError(f"Gemini 응답을 받지 못했습니다. ({type(e).__name__})") from e
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise LLMError("Gemini 응답을 해석하지 못했습니다.") from e
    cands = obj.get("candidates") or []
    if not cands:
        fb = obj.get("promptFeedback") or {}
        raise LLMError(f"Gemini가 답을 만들지 못했습니다. ({fb.get('blockReason') or '이유 없음'})")
    cand = cands[0]
    parts = ((cand.get("content") or {}).get("parts") or [])
    text = "\n".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought"))
    if not text.strip():
        raise LLMError("Gemini 응답이 비어 있습니다. 다시 시도해 주세요.")
    if cand.get("finishReason") not in (None, "STOP") and len(text) < 40:
        raise LLMError("Gemini가 답을 끝까지 작성하지 못했습니다. 길이를 줄여 다시 시도해 주세요.")
    return text.strip()


def extract_json(text: str) -> dict:
    """코드블록·설명이 섞여 있어도 첫 JSON 객체를 꺼낸다."""
    if not text:
        raise LLMError("AI 응답이 비어 있습니다.")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I | re.M)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    start = cleaned.find("{")
    while start >= 0:
        depth = 0
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(cleaned[start:i + 1])
                        if isinstance(obj, dict):
                            return obj
                    except Exception:
                        break
        start = cleaned.find("{", start + 1)
    raise LLMError("AI 응답에서 JSON을 찾지 못했습니다. 답변 전체를 복사해 붙여넣어 주세요.")
