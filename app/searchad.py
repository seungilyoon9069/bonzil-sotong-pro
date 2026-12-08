"""네이버 검색광고 API — 키워드별 월간 검색량(PC + 모바일) 조회."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config


def _to_num(v) -> int:
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v or "").strip()
    if "<" in s:
        return 5
    try:
        return int(float(s.replace(",", "")))
    except Exception:
        return 0


def _sign(ts: str, method: str, uri: str, secret: str) -> str:
    msg = f"{ts}.{method}.{uri}".encode("utf-8")
    mac = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).digest()
    return base64.b64encode(mac).decode("utf-8")


def fetch_volumes(keywords: list[str], log=None) -> dict[str, int]:
    """키워드 목록의 월간 합산 검색량을 돌려준다. 키가 없으면 빈 dict."""
    cid = (config.get("NAVER_AD_CUSTOMER_ID") or "").strip()
    api_key = (config.get("NAVER_AD_API_KEY") or "").strip()
    secret = (config.get("NAVER_AD_SECRET_KEY") or "").strip()
    if not (cid and api_key and secret):
        if log:
            log("검색광고 API 키 미설정 (월간 검색량 생략)")
        return {}

    out: dict[str, int] = {}
    cleaned = []
    for kw in keywords:
        ns = "".join(str(kw or "").split())
        if ns:
            cleaned.append((kw, ns))

    uri = "/keywordstool"
    last_err = ""
    for i in range(0, len(cleaned), 5):
        batch = cleaned[i:i + 5]
        hints = ",".join(ns for _, ns in batch)
        qs = urllib.parse.urlencode({"hintKeywords": hints, "showDetail": "1"})
        ts = str(int(time.time() * 1000))
        headers = {
            "X-Timestamp": ts,
            "X-API-KEY": api_key,
            "X-Customer": cid,
            "X-Signature": _sign(ts, "GET", uri, secret),
        }
        try:
            req = urllib.request.Request(f"https://api.searchad.naver.com{uri}?{qs}", headers=headers)
            with urllib.request.urlopen(req, timeout=12) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
            by_rel = {
                "".join(str(row.get("relKeyword") or "").split()): _to_num(row.get("monthlyPcQcCnt")) + _to_num(row.get("monthlyMobileQcCnt"))
                for row in (data.get("keywordList") or [])
            }
            for orig, ns in batch:
                if ns in by_rel:
                    out[orig] = by_rel[ns]
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")[:160]
            except Exception:
                body = ""
            last_err = f"HTTP {e.code} {body}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
    if log:
        if out:
            log(f"월간 검색량 {len(out)}개 조회 완료")
        elif last_err:
            log(f"검색광고 API 오류: {last_err}")
    return out
