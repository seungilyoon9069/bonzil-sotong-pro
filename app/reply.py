"""짱구비서 · 카톡 답장 초안.

기준 문서: app/kakao-reply-manual.md (기존 소통달력의 짱구비서 시스템 프롬프트를 그대로 사용)
- 답장 본문 끝에 '(주)본질을 더하다' 서명을 자동으로 붙인다.
- '확인 질문'으로 시작하는 답변은 서명 없이 그대로 둔다.
"""
from __future__ import annotations

import re
from datetime import datetime

from . import config, llm

SIGN = "(주)본질을 더하다"


def manual() -> str:
    path = config.APP_DIR / "kakao-reply-manual.md"
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return "숙박업 대표님께 보낼 한국어 카톡 답장을 쓴다. 간결한 존댓말, 메시지 본문만 출력한다."


def postprocess(answer: str) -> str:
    text = (answer or "").replace("\r\n", "\n").strip()
    text = re.sub(r"^\s*```[a-zA-Z]*\s*$", "", text, flags=re.M).strip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    body = re.sub(r"(?:^|\n)\(주\)본질을 더하다[^\n]*$", "", text).strip()
    if text.startswith("확인 질문"):
        return text
    if not body:
        return text
    return f"{body}\n\n{SIGN}"


def build_prompt(received: str, request: str) -> str:
    received = (received or "").strip()
    request = (request or "").strip() or "받은 카톡에 자연스럽게 답장해 줘."
    parts = [manual(), "\n\n---\n\n[받은 카톡]", received or "(없음 — 내가 쓴 요청만 다듬기)", "", "[부탁]", request]
    return "\n".join(parts)


def generate(received: str, request: str) -> dict:
    prompt = build_prompt(received, request)
    raw = llm.generate(
        prompt,
        system=manual(),
        temperature=0.5,
        max_tokens=1400,
        timeout=120,
    )
    answer = postprocess(raw)
    return {
        "ok": True,
        "engine": "gemini",
        "answer": answer,
        "warnings": validate(answer),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def from_paste(text: str) -> dict:
    answer = postprocess(text)
    return {"ok": True, "engine": "paste", "answer": answer, "warnings": validate(answer),
            "generated_at": datetime.now().isoformat(timespec="seconds")}


def validate(text: str) -> list[str]:
    warns: list[str] = []
    if re.search(r"01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}", text):
        warns.append("개인 휴대폰 번호로 보이는 숫자가 있습니다. 빼 주세요.")
    if "숙소" in text:
        warns.append("'숙소' 대신 '펜션'으로 바꿔 주세요.")
    if len(text) > 1200:
        warns.append("답장이 깁니다. 카톡에서 두 번 이상 스크롤되면 핵심이 묻힙니다.")
    if not text.strip():
        warns.append("답장이 비어 있습니다.")
    return warns
