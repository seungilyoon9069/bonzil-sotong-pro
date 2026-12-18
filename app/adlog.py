"""애드로그(adlog.kr) OpenAPI 클라이언트.

회사 IP에서 네이버를 직접 크롤링하지 않고, 애드로그 공식 OpenAPI를 통해
플레이스(1064) 키워드 등록·조회·재검색·일별 순위 이력을 가져온다.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import config

BASE_URL = "https://api.adlog.kr/api"
LIST_URL = "https://www.adlog.kr/api/getKeywordList.php"
MENU_PLACE = "1064"


class AdlogError(Exception):
    pass


def credentials() -> tuple[str, str]:
    uid = (config.get("ADLOG_USER_ID") or "").strip() or "bonzilplus1"
    key = (config.get("ADLOG_API_KEY") or "").strip()
    return uid, key


def is_configured() -> bool:
    uid, key = credentials()
    return bool(uid and key)


def _post(url: str, payload: dict, timeout: float = 20.0) -> dict:
    uid, key = credentials()
    if not key:
        raise AdlogError("설정에서 애드로그 API Key를 먼저 입력해 주세요.")
    body = dict(payload)
    body.setdefault("user_id", uid)
    body.setdefault("api_menu", MENU_PLACE)
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("User-Agent", "BonzilSotongPro/1.0")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise AdlogError(f"애드로그 API 오류 (HTTP {e.code}): {detail or e.reason}") from e
    except Exception as e:
        raise AdlogError(f"애드로그 서버 연결 실패: {e}") from e

    try:
        obj = json.loads(raw)
    except Exception as e:
        raise AdlogError(f"애드로그 응답 해석 실패: {raw[:200]}") from e

    code = str(obj.get("code") or "")
    if code and code != "0000":
        raise AdlogError(f"애드로그 응답 오류 ({code}): {obj.get('msg') or '실패'}")
    return obj


def get_keyword_list(page: int = 1, keyword: str = "", keyword2: str = "") -> list[dict]:
    payload: dict = {"page": str(page)}
    if keyword:
        payload["keyword"] = keyword
    if keyword2:
        payload["keyword2"] = str(keyword2)
    obj = _post(LIST_URL, payload)
    items = obj.get("items") or obj.get("data") or []
    return items if isinstance(items, list) else []


def create_keyword(keyword: str, place_id: str, memo: str = "", group_no: int = 0) -> dict:
    payload: dict = {
        "keyword": str(keyword)[:30],
        "keyword2": str(place_id)[:20],
    }
    if memo:
        payload["memo"] = str(memo)
    if group_no:
        payload["group_no"] = int(group_no)
    return _post(f"{BASE_URL}/createKeyword.php", payload)


def research_keywords(api_nos: list[int | str]) -> dict:
    arr = [int(x) for x in api_nos if str(x).isdigit()][:50]
    if not arr:
        return {"code": "0000", "items": []}
    return _post(f"{BASE_URL}/researchKeyword.php", {"api_no_arr": arr})


def get_keyword_detail(api_no: int | str, page: int = 1) -> list[dict]:
    obj = _post(f"{BASE_URL}/getKeywordListDetail.php", {"api_no": int(api_no), "page": int(page)})
    items = obj.get("items") or []
    return items if isinstance(items, list) else []


def list_keyword_rows(keyword: str = "", keyword2: str = "", max_pages: int = 5) -> list[dict]:
    """getKeywordList 를 페이지별로 이어 받아 모두 돌려준다(1페이지 50개)."""
    out: list[dict] = []
    for pg in range(1, max(1, int(max_pages)) + 1):
        rows = get_keyword_list(page=pg, keyword=keyword, keyword2=keyword2)
        if not rows:
            break
        out.extend(rows)
        if len(rows) < 50:
            break
    return out


def latest_detail(api_no: int | str) -> dict:
    """키워드의 가장 최근 순위 상세 1건(rank_date·rank_num·리뷰수·검색량·N1~N3·업체수).

    아직 집계 전(에러 2001)이면 빈 dict. 그 밖의 API 오류는 그대로 올린다.
    """
    try:
        items = get_keyword_detail(api_no, page=1)
    except AdlogError as e:
        if "(2001)" in str(e):
            return {}
        raise
    if not items:
        return {}
    try:
        items = sorted(items, key=lambda d: str(d.get("rank_date") or ""), reverse=True)
    except Exception:
        pass
    return items[0] if isinstance(items[0], dict) else {}
