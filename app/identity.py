"""AI 결과(진단·관리 점검)가 진단 대상 업체의 것인지 확인한다.

다른 업체 결과를 복붙하면 점수·리뷰·문안이 그 업체 기준으로 채워진다.
- 결과가 스스로 밝힌 업체명이 진단 대상과 명백히 다르면 → ValueError 로 거부
- 다른 업체 이름이 여러 번 나오거나 리뷰 수가 크게 어긋나면 → 확인 경고
"""
from __future__ import annotations

import json
import re

from .util import to_int

# 업체명 뒤에 붙는 업종 꼬리표
_TAIL = (r"(?:풀빌라펜션|풀빌라|펜션|캠핑장|글램핑|리조트|호텔|모텔|민박|"
         r"게스트하우스|스테이|독채)")
_MENTION_RE = re.compile(r"([가-힣A-Za-z0-9]{2,15})\s*" + _TAIL)
_NAME_FIELDS = ("business_name", "place_name", "target_name", "업체명")
_DICT_FIELDS = ("business", "place", "store", "shop")
_REVIEW_RE = re.compile(r"방문자\s*리뷰\s*(?:는|가|은|이|:)?\s*([\d,]+)\s*건")

# 업체 이름이 아니라 특징·시설을 가리키는 말
_GENERIC = {
    "지역", "업종", "주변", "상위", "경쟁", "우리", "해당", "같은", "다른", "기타", "전체",
    "브랜드", "숙박", "숙소", "플레이스", "네이버", "지도", "예약", "리뷰", "사진", "문안",
    "본문", "업체", "대표", "고객", "손님", "시장", "권역", "최근", "현재", "다음", "이번",
    "목표", "기존", "신규", "추천", "비교", "상위권", "1위", "2위", "3위",
    "온수풀", "개별바베큐", "바베큐", "불멍", "사우나", "애견동반", "스파", "수영장",
    "노래방", "캠핑", "프라이빗", "패밀리", "커플", "단체", "반려견", "오션뷰", "리버뷰",
    "마운틴뷰", "복층", "신축", "리모델링", "풀빌라", "독채", "전원", "계곡", "산속",
}


def norm(s) -> str:
    """업체명 비교용 — 공백·기호·대소문자를 없앤다."""
    return re.sub(r"[\s\u00a0()\[\]{}'\",·.:;!?~\-_/|*]+", "", str(s or "").lower())


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _same_any(name: str, allowed: set[str]) -> bool:
    return any(_same(name, a) for a in allowed if a)


def _claims(report: dict) -> list[str]:
    """결과에 적힌 업체명 후보(스키마상 이름 칸만)."""
    out = []
    for key in _NAME_FIELDS:
        v = report.get(key)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    for key in _DICT_FIELDS:
        v = report.get(key)
        if isinstance(v, dict):
            n = v.get("name")
            if isinstance(n, str) and n.strip():
                out.append(n.strip())
    return out


def _review_texts(report: dict) -> list[str]:
    texts = []
    score = report.get("score") or {}
    if isinstance(score, dict):
        for key in ("summary", "grade_desc", "grade_note"):
            v = score.get(key)
            if isinstance(v, str):
                texts.append(v)
    for row in report.get("funnel") or []:
        if isinstance(row, dict) and isinstance(row.get("evidence"), str):
            texts.append(row["evidence"])
    for item in report.get("issues") or []:
        if isinstance(item, dict):
            for key in ("body", "note"):
                v = item.get(key)
                if isinstance(v, str):
                    texts.append(v)
            texts += [b for b in (item.get("bullets") or []) if isinstance(b, str)]
    return texts


def audit(report: dict, facts: dict, extra_texts: list[str] | None = None) -> tuple[list[str], str]:
    """(확인 경고 목록, 거부 사유). 거부 사유가 있으면 호출 쪽에서 ValueError 로 올린다."""
    facts = facts or {}
    place = facts.get("place") or {}
    target = str(place.get("name") or (facts.get("input") or {}).get("business_name") or "").strip()
    if not isinstance(report, dict) or not target:
        return [], ""
    tn = norm(target)
    allowed = {tn}
    # 이 업체의 대표키워드(예: '경주독채펜션')는 업체 이름처럼 보여도 다른 업체가 아니다.
    for kw in (place.get("keywords") or []):
        if isinstance(kw, str) and kw.strip():
            allowed.add(norm(kw))
    for c in ((facts.get("competitors") or {}).get("top") or []):
        nm = c.get("name") if isinstance(c, dict) else c
        if nm:
            allowed.add(norm(nm))

    # 1) 결과가 스스로 밝힌 업체명이 다르면 → 거부
    for claim in _claims(report):
        cn = norm(claim)
        if not cn or _same(cn, tn):
            continue
        return [], (
            f"AI 결과의 업체명이 '{claim}'로, 진단 대상 '{target}'과 다릅니다. "
            "다른 업체 결과를 붙여넣은 것 같습니다. 이 업체 기준으로 다시 만들어 주세요."
        )

    warns: list[str] = []
    text = json.dumps(report, ensure_ascii=False)

    # 2) 다른 업체 이름이 여러 번 나오면 → 확인 경고
    #    (우리 업체 이름이 아예 없으면 2번부터 경고한다.)
    counts: dict[str, int] = {}
    for m in _MENTION_RE.finditer(text):
        full = norm(m.group(0))
        if not full or full in _GENERIC:
            continue
        counts[full] = counts.get(full, 0) + 1
    target_seen = bool(tn) and tn in norm(text)
    need = 3 if target_seen else 2
    others = sorted(((n, c) for n, c in counts.items() if c >= need and not _same_any(n, allowed)),
                    key=lambda x: -x[1])
    if others:
        sample = ", ".join(f"'{n}'" for n, _ in others[:3])
        warns.append(f"결과에 다른 업체 이름({sample})이 여러 번 나옵니다. 다른 업체 결과가 섞였는지 확인해 주세요.")

    # 3) 방문자 리뷰 수가 수집값과 크게 다르면 → 확인 경고
    rv = to_int(place.get("review_visitor"))
    joined = "\n".join(_review_texts(report) + [str(t) for t in (extra_texts or []) if t])
    nums = [n for n in (to_int(x) for x in _REVIEW_RE.findall(joined)) if n]
    if rv and nums and not any(abs(n - rv) < max(5, rv * 0.5) for n in nums):
        shown = ", ".join(str(n) for n in nums[:3])
        warns.append(f"결과에 적힌 방문자 리뷰 수({shown}건)가 수집값({rv}건)과 크게 다릅니다. 다른 업체 결과가 섞였는지 확인해 주세요.")
    return warns, ""


def check(report: dict, facts: dict, extra_texts: list[str] | None = None) -> list[str]:
    """거부 사유가 있으면 ValueError, 없으면 경고 목록만 돌려준다."""
    warns, fatal = audit(report, facts, extra_texts)
    if fatal:
        raise ValueError(fatal)
    return warns
