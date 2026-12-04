"""실시간 지역 브리핑 — 뉴스·행사·날씨를 실제 공개 소스에서 가져온다.

원칙
1. 숫자와 일정은 가져온 값만 쓴다. 없는 행사·날짜·기온을 만들지 않는다.
2. 모든 문장에 출처(매체·날짜·링크, Open-Meteo 조회 시각)를 붙인다.
3. 가져오지 못하면 '확인된 소식 없음'이라고 쓴다. 추측으로 채우지 않는다.
4. 외부 요청이 실패하면 마지막 성공 캐시를 그대로 쓰고, 언제 받은 것인지 밝힌다.

소스
- 뉴스·행사: Google News 한국 RSS (https://news.google.com/rss/search?q=...&hl=ko&gl=KR&ceid=KR:ko)
- 날씨: Open-Meteo 예보 API (무료, 키 없음)
"""
from __future__ import annotations

import html
import json
import time
import re
import threading
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime

from . import config, net

CACHE_PATH = config.DATA / "briefings" / "live-cache.json"
CACHE_MINUTES = 25
NEWS_TIMEOUT = 8.0
WEATHER_TIMEOUT = 10.0

# 시·군·구 좌표(날씨 조회용). 값은 시청·군청 기준이며 소수점 3자리면 충분하다.
REGIONS: dict[str, tuple[float, float]] = {
    # 서울
    "서울": (37.566, 126.978), "서울 강남": (37.497, 127.048), "서울 종로": (37.573, 126.979),
    "서울 마포": (37.566, 126.901), "서울 송파": (37.514, 127.106), "서울 강서": (37.551, 126.849),
    # 부산·울산·경남
    "부산": (35.180, 129.075), "부산 중구": (35.106, 129.032), "부산 해운대": (35.163, 129.163),
    "부산 기장": (35.244, 129.222), "부산 수영": (35.145, 129.113),
    "울산": (35.538, 129.311), "창원": (35.228, 128.681), "진주": (35.180, 128.108),
    "통영": (34.854, 128.433), "거제": (34.880, 128.621), "남해": (34.837, 127.892),
    "하동": (35.067, 127.751), "산청": (35.415, 127.873), "함양": (35.520, 127.725),
    "거창": (35.687, 127.909), "합천": (35.566, 128.166), "밀양": (35.503, 128.746),
    "양산": (35.335, 129.037), "김해": (35.234, 128.889), "사천": (35.004, 128.064),
    "고성": (34.973, 128.322), "의령": (35.322, 128.262), "함안": (35.272, 128.406),
    "창녕": (35.545, 128.492),
    # 대구·경북
    "대구": (35.872, 128.601), "포항": (36.019, 129.343), "경주": (35.856, 129.225),
    "안동": (36.568, 128.729), "영주": (36.806, 128.624), "문경": (36.586, 128.187),
    "상주": (36.410, 128.159), "청송": (36.436, 129.057), "영양": (36.667, 129.112),
    "영덕": (36.415, 129.365), "봉화": (36.893, 128.732), "울진": (36.993, 129.400),
    "울릉": (37.484, 130.905), "김천": (36.139, 128.113), "구미": (36.119, 128.344),
    "영천": (35.973, 128.938), "경산": (35.825, 128.741), "청도": (35.647, 128.734),
    "고령": (35.726, 128.263), "성주": (35.919, 128.283), "예천": (36.657, 128.452),
    "의성": (36.352, 128.697),
    # 인천·경기
    "인천": (37.456, 126.705), "인천 강화": (37.747, 126.487), "인천 옹진": (37.446, 126.636),
    "가평": (37.831, 127.510), "양평": (37.492, 127.488), "포천": (37.895, 127.200),
    "남양주": (37.636, 127.216), "여주": (37.298, 127.637), "용인": (37.241, 127.177),
    "이천": (37.272, 127.435), "안성": (37.008, 127.280), "파주": (37.760, 126.780),
    "연천": (38.096, 127.075), "화성": (37.199, 126.831), "평택": (36.992, 127.113),
    "김포": (37.615, 126.716), "고양": (37.658, 126.832), "양주": (37.785, 127.046),
    "광주(경기)": (37.429, 127.255), "하남": (37.539, 127.215), "구리": (37.594, 127.130),
    "동두천": (37.903, 127.060), "부천": (37.503, 126.766),
    # 강원
    "춘천": (37.881, 127.730), "원주": (37.342, 127.920), "강릉": (37.752, 128.876),
    "동해": (37.524, 129.114), "태백": (37.164, 128.986), "속초": (38.207, 128.591),
    "삼척": (37.450, 129.165), "홍천": (37.697, 127.889), "횡성": (37.492, 127.984),
    "영월": (37.183, 128.462), "평창": (37.370, 128.390), "정선": (37.380, 128.660),
    "철원": (38.146, 127.313), "화천": (38.106, 127.708), "양구": (38.110, 127.989),
    "인제": (38.070, 128.170), "양양": (38.075, 128.619),
    # 대전·세종·충북·충남
    "대전": (36.350, 127.385), "세종": (36.480, 127.289), "청주": (36.642, 127.489),
    "충주": (36.991, 127.925), "제천": (37.132, 128.191), "단양": (36.984, 128.365),
    "보은": (36.489, 127.729), "옥천": (36.306, 127.571), "영동": (36.175, 127.783),
    "괴산": (36.815, 127.787), "음성": (36.940, 127.690), "진천": (36.855, 127.435),
    "천안": (36.815, 127.114), "공주": (36.447, 127.119), "보령": (36.333, 126.612),
    "아산": (36.790, 127.002), "서산": (36.785, 126.450), "태안": (36.745, 126.298),
    "당진": (36.893, 126.628), "금산": (36.108, 127.488), "부여": (36.275, 126.909),
    "서천": (36.080, 126.691), "청양": (36.459, 126.802), "홍성": (36.601, 126.660),
    "예산": (36.680, 126.845), "논산": (36.187, 127.099), "계룡": (36.274, 127.249),
    # 전북
    "전주": (35.824, 127.148), "군산": (35.967, 126.736), "익산": (35.948, 126.957),
    "정읍": (35.570, 126.856), "남원": (35.416, 127.390), "김제": (35.803, 126.880),
    "완주": (35.905, 127.162), "진안": (35.791, 127.425), "무주": (36.007, 127.661),
    "장수": (35.647, 127.521), "임실": (35.617, 127.289), "순창": (35.374, 127.137),
    "고창": (35.435, 126.702), "부안": (35.731, 126.733),
    # 광주·전남
    "광주": (35.159, 126.852), "목포": (34.811, 126.392), "여수": (34.760, 127.662),
    "순천": (34.950, 127.487), "나주": (35.016, 126.711), "광양": (34.940, 127.696),
    "담양": (35.321, 126.988), "곡성": (35.282, 127.292), "구례": (35.202, 127.462),
    "고흥": (34.611, 127.285), "보성": (34.771, 127.080), "화순": (35.064, 126.986),
    "장흥": (34.681, 126.907), "강진": (34.642, 126.767), "해남": (34.574, 126.599),
    "영암": (34.800, 126.697), "무안": (34.990, 126.481), "함평": (35.066, 126.517),
    "영광": (35.277, 126.512), "장성": (35.302, 126.785), "완도": (34.311, 126.755),
    "진도": (34.487, 126.263), "신안": (34.833, 126.350),
    # 제주
    "제주": (33.499, 126.531), "서귀포": (33.254, 126.560),
}

PROVINCES = {
    "서울": (37.566, 126.978), "부산": (35.180, 129.075), "대구": (35.872, 128.601),
    "인천": (37.456, 126.705), "광주": (35.159, 126.852), "대전": (36.350, 127.385),
    "울산": (35.538, 129.311), "세종": (36.480, 127.289), "경기": (37.413, 127.518),
    "강원": (37.822, 128.155), "충북": (36.800, 127.700), "충남": (36.518, 126.800),
    "전북": (35.717, 127.144), "전남": (34.867, 126.991), "경북": (36.575, 128.506),
    "경남": (35.238, 128.692), "제주": (33.499, 126.531),
}

METRO = {"서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종"}
PROVINCE_ALIAS = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산",
    "세종특별자치시": "세종", "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원",
    "충청북도": "충북", "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북",
    "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
    "제주특별자치도": "제주", "제주도": "제주",
}

WEEKDAY_KO = "월화수목금토일"  # date.weekday() 기준

WEATHER_TEXT = {
    0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개",
    51: "약한 이슬비", 53: "이슬비", 55: "이슬비", 56: "어는 이슬비", 57: "어는 이슬비",
    61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비",
    71: "약한 눈", 73: "눈", 75: "많은 눈", 77: "눈 알갱이",
    80: "약한 소나기", 81: "소나기", 82: "강한 소나기", 85: "소나기 눈", 86: "많은 소나기 눈",
    95: "뇌우", 96: "뇌우·우박", 99: "뇌우·우박",
}

_ADMIN_SUFFIX = re.compile(r"(특별자치시|특별자치도|광역시|특별시|시|군|구|도)$")
_ADMIN_TOKEN = re.compile(r"(특별자치시|특별자치도|광역시|특별시|시|군|구|도)$")


# ------------------------------------------------------------ 지역 이름
def short_name(token: str) -> str:
    t = token.strip()
    return _ADMIN_SUFFIX.sub("", t) or t


def _tokens(address: str) -> list[str]:
    """주소를 토큰으로. '업체 주소 :', '(우)12345', 머리 장식은 떼어 낸다."""
    text = (address or "").strip()
    text = re.sub(r"^[\s*＊★☆▶▷►▸•·●○■□◆◇※\-–—]+\s*", "", text)
    text = re.sub(r"^(?:업체|매장|숙소|펜션)?\s*주소\s*[:：·|]?\s*", "", text)
    text = re.sub(r"^\(?\s*우\s*\)?\s*\d{5}\s*", "", text)
    text = re.sub(r"^\d{5}\s+", "", text)
    # 첫 토큰이 지역 이름이 아니면(건물명·도로명) 뒤에서 지역 이름을 찾는다.
    return [t for t in re.split(r"\s+", re.sub(r"\s+", " ", text)) if t]


def _is_region_token(token: str) -> bool:
    t = PROVINCE_ALIAS.get(token, short_name(token))
    if token in PROVINCE_ALIAS or t in PROVINCES or t in REGIONS:
        return True
    return bool(_ADMIN_TOKEN.search(token))


def region_of(address: str) -> dict:
    """주소 → {label, province, key, lat, lon, known}

    label 예: '부산 중구', '제주', '홍천'
    '▶ 업체 주소 : ', '업체주소 · ', '(우)12345 ' 같은 머리말이 붙어도 지역을 찾는다.
    """
    tokens = _tokens(address)
    if not tokens:
        return {"label": "", "province": "", "key": "", "lat": None, "lon": None, "known": False}
    start = next((i for i, t in enumerate(tokens[:4]) if _is_region_token(t)), 0)
    tokens = tokens[start:]
    first = PROVINCE_ALIAS.get(tokens[0], short_name(tokens[0]))
    second = tokens[1] if len(tokens) > 1 else ""
    label = first
    if first in METRO:
        if second and re.search(r"(구|군)$", second):
            short = short_name(second)
            # '강남구' → '서울 강남', '중구' → '부산 중구' (한 글자 구는 그대로)
            if second.endswith("구") and (len(short) < 2 or short in ("중", "동", "서", "남", "북")):
                label = f"{first} {second}"
            else:
                label = f"{first} {short}"
    elif second and re.search(r"(시|군|구)$", second):
        label = short_name(second)
        if label == "고성":  # 강원·경남 고성 구분
            label = f"{first} 고성" if first in ("강원", "경남") else label
    elif first not in PROVINCES and first not in REGIONS:
        label = short_name(tokens[0])
    key = label
    lat = lon = None
    for cand in (label, f"{first} {short_name(second)}", short_name(second), first):
        if cand and cand in REGIONS:
            lat, lon = REGIONS[cand]
            key = cand
            break
    if lat is None and first in PROVINCES:
        lat, lon = PROVINCES[first]
        key = first
    return {"label": label or first, "province": first, "key": key,
            "lat": lat, "lon": lon, "known": lat is not None}


def all_regions(clients: dict) -> list[dict]:
    """메모 업체들에서 지역 목록을 뽑는다(업체 많은 순)."""
    bucket: dict[str, dict] = {}
    for c in (clients or {}).values():
        r = region_of(c.get("address") or "")
        if not r["label"]:
            continue
        item = bucket.setdefault(r["label"], {**r, "count": 0, "firms": []})
        item["count"] += 1
        if c.get("name") and c["name"] not in item["firms"]:
            item["firms"].append(c["name"])
    out = sorted(bucket.values(), key=lambda x: (-x["count"], x["label"]))
    return out


# ------------------------------------------------------------ 날씨
def _get_json(url: str, timeout: float) -> dict:
    _, raw = net.fetch(url, ua=net.DESKTOP_UA, timeout=timeout, max_bytes=2_000_000)
    return json.loads(raw.decode("utf-8", "replace"))


WWO_TEXT = {
    113: "맑음", 116: "구름 조금", 119: "구름 많음", 122: "흐림", 143: "안개", 248: "안개", 260: "어는 안개",
    176: "소나기", 179: "눈 소나기", 182: "진눈깨비", 185: "이슬비", 200: "뇌우",
    227: "눈보라", 230: "강한 눈보라", 263: "약한 이슬비", 266: "이슬비", 281: "어는 이슬비", 284: "어는 이슬비",
    293: "약한 비", 296: "비", 299: "비", 302: "비", 305: "강한 비", 308: "강한 비",
    311: "어는 비", 314: "어는 비", 317: "진눈깨비", 320: "진눈깨비",
    323: "약한 눈", 326: "눈", 329: "눈", 332: "눈", 335: "많은 눈", 338: "많은 눈",
    350: "얼음 알갱이", 353: "약한 소나기", 356: "소나기", 359: "강한 소나기",
    362: "진눈깨비 소나기", 365: "진눈깨비 소나기", 368: "눈 소나기", 371: "많은 눈 소나기",
    374: "얼음 알갱이", 377: "얼음 알갱이", 386: "뇌우·비", 389: "뇌우·강한 비",
    392: "뇌우·눈", 395: "뇌우·많은 눈",
}


def _weather_open_meteo(lat: float, lon: float) -> dict:
    qs = urllib.parse.urlencode({
        "latitude": round(lat, 3), "longitude": round(lon, 3),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max",
        "timezone": "Asia/Seoul", "forecast_days": 7,
    })
    data = _get_json("https://api.open-meteo.com/v1/forecast?" + qs, WEATHER_TIMEOUT)
    daily = data.get("daily") or {}
    days = []
    for i, iso in enumerate(daily.get("time") or []):
        code = int((daily.get("weather_code") or [0])[i] or 0)
        days.append({
            "date": iso,
            "dow": WEEKDAY_KO[date.fromisoformat(iso).weekday()],
            "tmax": round(float((daily.get("temperature_2m_max") or [0])[i])),
            "tmin": round(float((daily.get("temperature_2m_min") or [0])[i])),
            "pop": int((daily.get("precipitation_probability_max") or [0])[i] or 0),
            "rain": round(float((daily.get("precipitation_sum") or [0])[i] or 0), 1),
            "wind": round(float((daily.get("wind_speed_10m_max") or [0])[i] or 0)),
            "code": code,
            "text": WEATHER_TEXT.get(code, "흐림"),
        })
    return {"days": days, "source": "Open-Meteo 예보", "fetched_at": datetime.now().isoformat(timespec="minutes")}


def _weather_wttr(lat: float, lon: float) -> dict:
    url = f"https://wttr.in/{round(lat, 3)},{round(lon, 3)}?format=j1"
    data = _get_json(url, WEATHER_TIMEOUT + 4)
    days = []
    for row in (data.get("weather") or [])[:5]:
        hourly = row.get("hourly") or []
        pop = max([int(h.get("chanceofrain") or 0) for h in hourly] or [0])
        code = int((hourly[len(hourly) // 2] if hourly else {}).get("weatherCode") or 113)
        iso = row.get("date")
        if not iso:
            continue
        days.append({
            "date": iso,
            "dow": WEEKDAY_KO[date.fromisoformat(iso).weekday()],
            "tmax": round(float(row.get("maxtempC") or 0)),
            "tmin": round(float(row.get("mintempC") or 0)),
            "pop": pop, "rain": 0.0,
            "wind": round(float(((hourly[len(hourly) // 2] if hourly else {}).get("windspeedKmph") or 0)) * 0.28),
            "code": code,
            "text": WWO_TEXT.get(code, "흐림"),
        } | {"wwo": code})
    if not days:
        raise net.FetchError("wttr 응답에 날씨가 없습니다.")
    return {"days": days, "source": "wttr.in 예보", "fetched_at": datetime.now().isoformat(timespec="minutes")}


def weather(lat: float, lon: float) -> dict:
    """날씨 예보. Open-Meteo 우선, 안 되면 wttr.in 으로 받는다."""
    last = None
    for attempt in range(2):
        try:
            return _weather_open_meteo(lat, lon)
        except Exception as e:
            last = e
            if attempt == 0:
                time.sleep(1.2)
    try:
        return _weather_wttr(lat, lon)
    except Exception as e:
        raise net.FetchError(f"날씨를 가져오지 못했습니다 ({type(e).__name__})") from (last or e)


def _is_wet(day: dict) -> bool:
    return day["pop"] >= 60 or day["rain"] >= 3 or day["code"] in (61, 63, 65, 71, 73, 75, 80, 81, 82, 95, 96, 99)


def _is_snow(day: dict) -> bool:
    return day["code"] in (71, 73, 75, 77, 85, 86)


def weekend_days(days: list[dict]) -> list[dict]:
    """앞으로 7일 중 금·토·일(이번 주말 중심)."""
    return [d for d in days if d["dow"] in ("금", "토", "일")]


# ------------------------------------------------------------ 뉴스
def _rss(query: str, days: int = 14, limit: int = 8) -> list[dict]:
    qs = urllib.parse.urlencode({"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    url = "https://news.google.com/rss/search?" + qs
    _, raw = net.fetch(url, ua=net.DESKTOP_UA, timeout=NEWS_TIMEOUT, max_bytes=2_000_000)
    root = ET.fromstring(raw)
    cutoff = datetime.now().astimezone() - timedelta(days=days)
    out = []
    for item in root.iter("item"):
        title = html.unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        pub = item.findtext("pubDate") or ""
        source = ""
        src_el = item.find("source")
        if src_el is not None:
            source = html.unescape((src_el.text or "").strip())
        try:
            when = parsedate_to_datetime(pub).astimezone()
        except Exception:
            when = None
        if when and when < cutoff:
            continue
        # 제목 끝의 ' - 매체명' 제거
        clean_title = re.sub(r"\s+-\s+[^-]{2,20}$", "", title).strip()
        out.append({"title": clean_title, "link": link, "source": source or "뉴스",
                    "date": when.strftime("%Y-%m-%d") if when else "",
                    "when": when.isoformat(timespec="minutes") if when else ""})
        if len(out) >= limit:
            break
    # 제목 중복 제거
    seen, uniq = set(), []
    for it in out:
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", it["title"])[:26]
        if k in seen:
            continue
        seen.add(k)
        uniq.append(it)
    return uniq


def industry_news(limit: int = 6) -> list[dict]:
    """업계 소식(전국). 숙박·여행·캠핑·축제 수요 관련."""
    queries = ["펜션 예약", "캠핑장 예약", "국내여행 숙박"]
    items: list[dict] = []
    for q in queries:
        try:
            items += _rss(q, days=7, limit=4)
        except Exception:
            continue
    seen, out = set(), []
    for it in items:
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", it["title"])[:24]
        if k in seen:
            continue
        seen.add(k)
        out.append({**it, "kind": "industry"})
    out.sort(key=lambda x: x.get("when") or "", reverse=True)
    return out[:limit]


EVENT_WORDS = re.compile(r"축제|페스티벌|개막|불꽃|빛축제|마켓|콘서트|공연|전시|체험")
EVENT_SKIP = re.compile(r"소방|기념행사|성료|채용|설명회|포럼|협약|점검|훈련|간담회|선거|정책|지원사업|공모")


def region_events(label: str, query_name: str, limit: int = 5) -> list[dict]:
    """지역 축제·행사. 제목에 행사 단어가 있는 것만 남긴다."""
    items: list[dict] = []
    for q in (f"{query_name} 축제", f"{query_name} 행사"):
        try:
            items += _rss(q, days=45, limit=6)
        except Exception:
            continue
    seen, out = set(), []
    for it in items:
        if not EVENT_WORDS.search(it["title"]) or EVENT_SKIP.search(it["title"]):
            continue
        if it.get("date") and not _event_date_ok(it["date"]):
            continue
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", it["title"])[:24]
        if k in seen:
            continue
        seen.add(k)
        out.append({**it, "kind": "event"})
    return out[:limit]


def region_news(label: str, query_name: str, limit: int = 4) -> list[dict]:
    items: list[dict] = []
    for q in (f"{query_name} 관광", f"{query_name} 숙박"):
        try:
            items += _rss(q, days=14, limit=4)
        except Exception:
            continue
    seen, out = set(), []
    for it in items:
        k = re.sub(r"[^가-힣A-Za-z0-9]", "", it["title"])[:24]
        if k in seen:
            continue
        seen.add(k)
        out.append({**it, "kind": "news"})
    return out[:limit]


# ------------------------------------------------------------ 조언 문장
def _fmt_day(d: dict) -> str:
    return f"{int(d['date'][5:7])}월 {int(d['date'][8:10])}일({d['dow']})"


def _event_date_ok(iso: str) -> bool:
    """행사 소식은 최근 3일 안에 올라온 것만 쓴다(지난 행사 안내 방지)."""
    try:
        d = date.fromisoformat(iso[:10])
    except Exception:
        return True
    return -3 <= (d - date.today()).days <= 45


def _recent_date(iso: str, days: int = 10) -> bool:
    try:
        return (date.today() - date.fromisoformat(iso[:10])).days <= days
    except Exception:
        return True


def demand_notes(region: dict) -> list[dict]:
    """'수요가 몰릴 만한 날' — 날씨·행사에서 규칙으로만 만든다."""
    notes: list[dict] = []
    w = region.get("weather") or {}
    src = w.get("source") or "날씨 예보"
    days = sorted(weekend_days(w.get("days") or []), key=lambda d: (not _is_wet(d), d["date"]))[:2]
    for d in days:
        if _is_snow(d):
            notes.append({
                "when": _fmt_day(d),
                "text": f"{region['label']} 눈 예보(강수 {d['pop']}% · {d['tmin']}~{d['tmax']}도). "
                        f"진입로·주차 안내와 실내 동선을 미리 정리해 두면 문의 응대가 빨라집니다.",
                "source": src, "link": "",
            })
        elif _is_wet(d):
            notes.append({
                "when": _fmt_day(d),
                "text": f"{region['label']} 비 예보(강수 {d['pop']}% · {d['tmin']}~{d['tmax']}도). "
                        f"야외 바비큐·수영장 대신 실내·온수풀·조식 안내를 먼저 준비하세요.",
                "source": src, "link": "",
            })
        elif d["pop"] <= 20 and 8 <= d["tmax"] <= 27:
            notes.append({
                "when": _fmt_day(d),
                "text": f"{region['label']} 맑고 선선한 주말({d['tmin']}~{d['tmax']}도, 강수 {d['pop']}%). "
                        f"야외·바비큐·산책 수요가 움직이는 날입니다. 잔여 객실과 주변 코스를 함께 안내하세요.",
                "source": src, "link": "",
            })
    for ev in [e for e in (region.get("events") or []) if _event_date_ok(e.get("date", ""))][:2]:
        notes.append({
            "when": ev.get("date") or "최근",
            "text": f"{region['label']} {ev['title']} 소식이 있습니다. 행사 전후로 문의가 몰리는 시기이니 "
                    f"객실·주차·이동 시간 안내를 미리 준비하세요.",
            "source": ev.get("source") or "뉴스", "link": ev.get("link") or "",
        })
    if not notes:
        notes.append({
            "when": "이번 주",
            "text": f"{region['label']}은 이번 주 확인된 행사·특이 날씨가 없습니다. "
                    f"기본 안내(예약 가능 날짜·주차·입실 시간)만 정리해 두면 충분합니다.",
            "source": "확인된 소식 없음", "link": "",
        })
    return notes[:3]


def headline_for(regions: list[dict]) -> str:
    wet, events = [], []
    for r in regions:
        wk = [d for d in weekend_days((r.get("weather") or {}).get("days") or []) if _is_wet(d)]
        if wk:
            wet.append(r["label"])
        for ev in r.get("events") or []:
            events.append((r["label"], ev))
    labels = ", ".join(dict.fromkeys(wet))
    if wet:
        return f"이번 주말 {labels}에 비·눈 소식… 야외시설과 이동 안내를 서두르세요"
    if events:
        label, ev = events[0]
        return f"{label} {ev['title'][:40]} — 행사 전후 예약 문의 대비 시점입니다"
    if regions:
        return f"{regions[0]['label']} 이번 주 날씨와 지역 소식, 예약 문의 대비용으로 정리했습니다"
    return "지역을 고르면 날씨·행사·뉴스를 모아 브리핑을 만듭니다"


# ------------------------------------------------------------ 카톡 문구
def firm_message(region: dict, firm: dict) -> str:
    label = region["label"]
    days = (region.get("weather") or {}).get("days") or []
    lines: list[str] = [f"대표님, 안녕하세요.", "",
                        f"{label} {firm.get('name', '')} 예약 문의 대비로 이번 주 소식만 정리해 공유드립니다.", ""]
    idx = 1
    wk = weekend_days(days)[:1] or days[:1]
    if wk:
        d = wk[0]
        lines.append(f"{idx}) 날씨 — {_fmt_day(d)} {d['text']}, 최고 {d['tmax']}도·최저 {d['tmin']}도, 강수 {d['pop']}%")
        if _is_snow(d):
            lines.append("   진입로·주차 안내와 실내 동선을 미리 준비해 두시면 좋습니다.")
        elif _is_wet(d):
            lines.append("   야외 시설 대신 실내·온수풀·조식 안내를 먼저 챙겨 주세요.")
        else:
            lines.append("   야외·바비큐 문의가 움직이는 날입니다. 잔여 객실과 주변 코스를 함께 안내해 주세요.")
        lines.append("")
        idx += 1
    evs = [e for e in (region.get("events") or []) if _event_date_ok(e.get("date", ""))]
    if evs:
        ev = evs[0]
        when = f" ({ev['date']})" if ev.get("date") else ""
        lines.append(f"{idx}) 지역 소식 — {ev['title']}{when}")
        lines.append(f"   출처: {ev.get('source') or '뉴스'}{' · ' + ev['link'] if ev.get('link') else ''}")
        lines.append("")
        idx += 1
    news = region.get("news") or []
    if news:
        n = news[0]
        lines.append(f"{idx}) 지역 뉴스 — {n['title']}")
        lines.append(f"   출처: {n.get('source') or '뉴스'}{' · ' + n['link'] if n.get('link') else ''}")
        lines.append("")
    lines.append("문의 오시면 바로 안내할 수 있게 정리해 두겠습니다. 필요하신 부분만 말씀 주세요.")
    lines.append("")
    lines.append(f"출처 · 날씨 {(region.get('weather') or {}).get('source', '예보')}"
                 f"({(region.get('weather') or {}).get('fetched_at', '')} 조회)")
    lines.append(f"{config.get('COMPANY', '(주)본질을 더하다')} · "
                 f"{config.get('AUTHOR_NAME', '')} {config.get('AUTHOR_TITLE', '')}".strip())
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ------------------------------------------------------------ 캐시
_cache_lock = threading.Lock()


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(data: dict) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _cache_fresh(cached_at: str) -> bool:
    try:
        return (datetime.now() - datetime.fromisoformat(cached_at)) < timedelta(minutes=CACHE_MINUTES)
    except Exception:
        return False


# ------------------------------------------------------------ 본체
def build(clients: dict, labels: list[str] | None = None, refresh: bool = False,
          max_regions: int = 6, cache_only: bool = False) -> dict:
    """지역별 실시간 브리핑. labels 가 없으면 메모의 지역을 업체 수 순으로 쓴다.

    cache_only=True 이면 네트워크를 쓰지 않고 마지막으로 받아 둔 지역만 돌려준다.
    (화면을 처음 열 때 빈 화면 대신 캐시를 바로 보여 주려고)
    """
    pool = all_regions(clients)
    by_label = {r["label"]: r for r in pool}
    if labels:
        chosen = [by_label.get(l) or {**region_of(l), "label": l, "count": 0, "firms": []} for l in labels]
        chosen = [c for c in chosen if c.get("label")]
    else:
        chosen = pool[:max_regions]
    chosen = chosen[:max_regions]

    cache = _load_cache()
    cached_regions = cache.get("regions") or {}
    errors: list[str] = []
    fetched: list[dict] = []

    def one(region: dict) -> dict | None:
        label = region["label"]
        key = region.get("key") or label
        entry = dict(region)
        old = cached_regions.get(key) or {}
        if cache_only:
            return {**old, **{k: region[k] for k in ("label", "count", "firms", "province")}} if old else None
        if not refresh and old and _cache_fresh(old.get("fetched_at", "")):
            return {**old, **{k: region[k] for k in ("label", "count", "firms", "province")}}
        data = {"label": label, "key": key, "fetched_at": datetime.now().isoformat(timespec="minutes")}
        # 날씨
        lat, lon = region.get("lat"), region.get("lon")
        if lat is not None:
            try:
                data["weather"] = weather(lat, lon)
            except Exception as e:
                errors.append(f"{label} 날씨를 가져오지 못했습니다 ({type(e).__name__})")
                if old.get("weather"):
                    data["weather"] = old["weather"]
                    data["weather_stale"] = True
        # 행사·뉴스 (지역 이름으로 검색)
        query_name = label.replace("(경기)", "")
        if label.startswith(tuple(METRO)):
            query_name = label
        try:
            tools = {}
            with ThreadPoolExecutor(max_workers=3) as ex:
                futs = {
                    "events": ex.submit(region_events, label, query_name),
                    "news": ex.submit(region_news, label, query_name),
                    "industry": ex.submit(industry_news, 4),
                }
                for k, f in futs.items():
                    try:
                        tools[k] = f.result(timeout=NEWS_TIMEOUT + 6)
                    except Exception as e:
                        tools[k] = []
                        errors.append(f"{label} {k} 검색 실패 ({type(e).__name__})")
            data["events"] = tools.get("events") or old.get("events") or []
            data["news"] = tools.get("news") or old.get("news") or []
            data["industry"] = tools.get("industry") or old.get("industry") or []
        except Exception as e:
            errors.append(f"{label} 검색 실패 ({type(e).__name__})")
            data["events"], data["news"] = old.get("events") or [], old.get("news") or []
            data["industry"] = old.get("industry") or []
        data["demand"] = demand_notes(data)
        return data

    with ThreadPoolExecutor(max_workers=min(6, max(1, len(chosen)))) as ex:
        fetched = [x for x in ex.map(one, chosen) if x]

    # 업체 붙이기
    today = date.today()
    for region in fetched:
        firms = []
        for c in (clients or {}).values():
            r = region_of(c.get("address") or "")
            if r["label"] != region["label"]:
                continue
            hist = (c.get("history") or [])
            last = hist[0] if hist else None
            last_day = (last or {}).get("day") or c.get("registeredOn") or ""
            recent = bool(last_day) and (today - date.fromisoformat(last_day)).days <= 182 if _is_iso(last_day) else False
            firms.append({
                "key": json.dumps([c.get("name"), c.get("id") or c.get("name"), c.get("manager")], ensure_ascii=False),
                "name": c.get("name") or "", "manager": c.get("manager") or "",
                "address": c.get("address") or "", "phone": c.get("phone") or "",
                "place": c.get("place") or "",
                "lastMemo": (last or {}).get("text") or "", "lastDay": last_day,
                "recent6": recent,
            })
        firms.sort(key=lambda x: (not x["recent6"], x["lastDay"] or ""), reverse=False)
        region["firms"] = firms
        region["count"] = len(firms)
        if firms:
            region["message"] = firm_message(region, firms[0])
        else:
            region["message"] = firm_message(region, {"name": region["label"]})

    # 전국 업계 소식(한 번만)
    industry = []
    for region in fetched:
        if region.get("industry"):
            industry = region["industry"]
            break
    if not industry:
        industry = (cache.get("industry") or [])

    result = {
        "fetched_at": datetime.now().isoformat(timespec="minutes"),
        "regions": fetched,
        "industry": industry,
        "headline": headline_for(fetched),
        "errors": errors[:6],
        "cached": cache_only,
        "notices": [] if fetched else (
            ["저장된 브리핑이 아직 없습니다. 위에서 지역을 고르고 [실시간으로 가져오기]를 눌러 주세요."]
            if cache_only else
            ["메모에 주소가 있는 업체가 없습니다. 위 지역 선택에서 직접 골라도 브리핑을 만들 수 있습니다. "
             "원본 메모의 주소 줄을 확인해 주세요."]),
    }
    with _cache_lock:
        data = _load_cache()
        regs = data.get("regions") or {}
        for region in fetched:
            regs[region.get("key") or region["label"]] = region
        data["regions"] = regs
        if industry:
            data["industry"] = industry
        data["fetched_at"] = result["fetched_at"]
        _save_cache(data)
    return result


def _is_iso(s: str) -> bool:
    try:
        date.fromisoformat(s[:10])
        return len(s) >= 10
    except Exception:
        return False
