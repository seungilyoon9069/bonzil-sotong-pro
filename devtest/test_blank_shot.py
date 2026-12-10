"""빈 화면(회색 스켈레톤) 캡처 방지 검사.

확인하는 것
- 플레이스 화면이 그려졌는지 판단(place_page_ready / _js_place_ready)
  · 회색 스켈레톤·흰 화면 글자는 '아직 안 그려짐'
  · 업체명 + 탭 이름(홈·정보·리뷰·사진·길찾기·저장·전화)이 보이면 '그려짐'
- 저장된 캡처가 사실상 빈 화면인지 판단(looks_blank_image)
  · 흰 화면·회색 스켈레톤은 빈 화면, 진짜 플레이스 화면은 아님
- 4쪽 '화면으로 보는 문제점' 두 문제가 같은 캡처(info)를 두 번 쓰지 않는지

실행: python devtest/test_blank_shot.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from app import browser, template  # noqa: E402

OK = 0


def check(cond: bool, label: str = "", detail: str = "") -> None:
    global OK
    if not cond:
        raise AssertionError(f"{label} {detail}")
    OK += 1
    print(f"  OK · {label}" + (f" ({detail})" if detail else ""))


# ------------------------------------------------------------------ 화면 그려짐 판정
SKELETON_TEXT = "비엔토\n불러오는 중"
SPARSE_TEXT = "비엔토\n홈"
GOOD_TEXT = ("비엔토\n홈 객실 리뷰 사진 지도 주변 정보\n"
             "럭셔리 홀리데이 렌탈, 하이엔드 웰니스 스테이 비엔토입니다.\n"
             "강화도 선원면의 고요한 자연 속에 자리한 신축 프라이빗 독채 펜션으로,\n"
             "하루 오직 한 팀만을 위한 온전한 휴식과 깊은 웰니스 경험을 선사합니다.\n"
             "체크인 15:00 · 체크아웃 11:00\n길찾기 저장 전화")


def test_place_ready() -> None:
    print("[1] 플레이스 화면이 그려졌는지 판단")
    check(browser.is_place_url("https://m.place.naver.com/pension/1/home"), "플레이스 주소 인식")
    check(not browser.is_place_url("https://map.kakao.com/?q=x"), "다른 주소는 플레이스 아님")

    check(not browser.place_page_ready(""), "빈 글자는 아직 안 그려짐")
    check(not browser.place_page_ready(SKELETON_TEXT), "회색 스켈레톤 글자는 아직 안 그려짐",
          repr(SKELETON_TEXT))
    check(not browser.place_page_ready(" " * 400), "공백만 있는 화면은 안 그려짐")
    check(not browser.place_page_ready(SPARSE_TEXT, min_len=520), "짧은 화면은 안 그려짐")
    check(not browser.place_page_ready("홈", "비엔토"), "업체명만 있는 화면은 탭이 없어 안 그려짐")
    check(browser.place_page_ready(GOOD_TEXT, "비엔토"), "업체명·탭 이름이 보이면 그려짐")
    check(browser.place_page_ready(GOOD_TEXT), "업체명을 못 받아도 탭 이름 2개면 그려짐")
    long_text = "가" * 1200
    check(browser.place_page_ready(long_text), "본문이 1000자 이상이면 그려짐")

    # 브라우저 안에서 쓰는 조건식도 같은 규칙을 담고 있어야 한다
    js = browser.BrowserSession._js_place_ready("비엔토", min_len=520)
    check("비엔토" in js and "길찾기" in js and "불러오는 중" in js, "브라우저 조건식에 같은 규칙 포함")
    check(js.strip().startswith("() =>") and js.strip().endswith("}"), "브라우저 조건식 형태")


# ------------------------------------------------------------------ 빈 캡처 판정
def _save(path: Path, draw) -> Path:
    im = Image.new("RGB", (390, 844), (255, 255, 255))
    draw(ImageDraw.Draw(im))
    im.save(path, "JPEG", quality=82)
    return path


def test_blank_image(tmp: Path) -> None:
    print("[2] 저장된 캡처가 빈 화면인지 판단")
    white = _save(tmp / "white.jpg", lambda d: None)
    check(browser.looks_blank_image(white), "흰 화면은 빈 캡처", f"{white.stat().st_size} bytes")

    def skeleton(d):
        d.rectangle([0, 0, 390, 844], fill=(242, 242, 242))
        for y in (80, 140, 200, 260, 320, 380):
            d.rounded_rectangle([24, y, 366, y + 30], radius=8, fill=(230, 230, 230))
        for y in (460, 520, 580):
            d.rounded_rectangle([24, y, 240, y + 18], radius=6, fill=(232, 232, 232))

    gray = _save(tmp / "skeleton.jpg", skeleton)
    check(browser.looks_blank_image(gray), "회색 스켈레톤은 빈 캡처", f"{gray.stat().st_size} bytes")

    def real(d):
        d.rectangle([0, 0, 390, 844], fill=(255, 255, 255))
        d.rectangle([0, 0, 390, 90], fill=(30, 120, 90))
        d.rectangle([0, 100, 390, 420], fill=(180, 140, 90))
        d.rectangle([0, 430, 390, 500], fill=(250, 250, 250))
        for y in range(440, 820, 26):
            d.rectangle([20, y, 360 - (y % 60), y + 12], fill=(70, 70, 70))

    good = _save(tmp / "real.jpg", real)
    check(not browser.looks_blank_image(good), "내용이 있는 화면은 빈 캡처가 아님", f"{good.stat().st_size} bytes")

    def textish(d):
        # example.com 처럼 흰 배경에 글자 몇 줄만 있는 화면 — 진짜 화면이므로 버리면 안 된다
        d.rectangle([0, 0, 390, 844], fill=(255, 255, 255))
        d.rectangle([60, 120, 330, 136], fill=(30, 30, 30))
        d.rectangle([60, 170, 300, 182], fill=(40, 40, 40))
        d.rectangle([60, 210, 320, 222], fill=(40, 40, 40))

    sparse = _save(tmp / "text_only.jpg", textish)
    check(not browser.looks_blank_image(sparse), "글자 몇 줄만 있는 흰 화면은 빈 캡처가 아님",
          f"{sparse.stat().st_size} bytes")

    check(browser.looks_blank_image(tmp / "없는파일.jpg"), "없는 파일은 빈 캡처로 본다")
    tiny = tmp / "tiny.jpg"
    tiny.write_bytes(b"x" * 100)
    check(browser.looks_blank_image(tiny), "3KB 미만 파일은 빈 캡처로 본다")

    # 실제 수집된 플레이스 화면이 남아 있으면 그것도 빈 캡처로 보이면 안 된다
    real_shots = list((ROOT / "data").glob("*/captures/place_home.jpg")) if (ROOT / "data").exists() else []
    if real_shots:
        check(not browser.looks_blank_image(real_shots[0]), "실제 수집한 플레이스 첫 화면은 정상 캡처",
              str(real_shots[0].name))


# ------------------------------------------------------------------ 4쪽 문제점 캡처 중복
def _facts(keys: list[str]) -> dict:
    return {
        "place": {"name": "비엔토", "category": "펜션", "review_visitor": 12, "photo_total": 30},
        "input": {"business_name": "비엔토", "keyword": "강화도 펜션"},
        "competitors": {"top": [], "area_exposure": [], "rank_of_target": 7},
        "market": {"median_reviews": 40},
        "kakao": {"found": True, "reviews": 3},
        "google": {"found": False},
        "figure_files": {k: f"assets/{k}.jpg" for k in keys},
    }


def _report(img1: str, img2: str) -> dict:
    return {
        "score": {"total": 60},
        "issues": [
            {"title": "전화 버튼은 열려 있는데 0507이 아님", "body": "본문", "image": img1},
            {"title": "인원·침실 숫자가 화면마다 다름", "body": "본문", "image": img2},
        ],
    }


def test_issue_images() -> None:
    print("[3] 4쪽 두 문제가 같은 캡처를 쓰지 않는지")
    settings = {}

    d = template.normalize(_report("info", "info"), _facts(["home", "info", "review", "kakao"]), settings)
    k1, k2 = d["issues"]["items"][0]["key"], d["issues"]["items"][1]["key"]
    check(k1 != k2, "둘 다 info를 가리켜도 서로 다른 캡처로 바뀐다", f"{k1} / {k2}")
    check(bool(d["issues"]["items"][1]["image"]), "바꾼 캡처 파일이 실제로 들어간다")

    d = template.normalize(_report("info", ""), _facts(["home", "info", "review"]), settings)
    k1, k2 = d["issues"]["items"][0]["key"], d["issues"]["items"][1]["key"]
    check(k1 == "info" and k2 != "info", "2번이 비어 있으면 1번과 다른 캡처를 고른다", f"{k1} / {k2}")
    check(d["issues"]["items"][1]["caption"] == "네이버 플레이스 첫 화면 — 손님이 처음 보는 화면입니다.",
          "바꾼 캡처의 설명글이 함께 바뀐다", d["issues"]["items"][1]["caption"])

    # info 캡처가 아예 없으면 있는 캡처(home/review) 중에서 고른다
    d = template.normalize(_report("info", "info"), _facts(["home", "review"]), settings)
    keys = [d["issues"]["items"][0]["key"], d["issues"]["items"][1]["key"]]
    check(all(k in ("home", "review") or not k for k in keys), "info가 없으면 있는 캡처로 채운다", str(keys))
    check(keys[0] != keys[1] or not keys[1], "그래도 두 문제는 서로 다른 캡처", str(keys))

    # 캡처가 하나뿐이면 2번은 그림 없이 둔다(같은 그림 두 번 금지)
    d = template.normalize(_report("home", "home"), _facts(["home"]), settings)
    check(d["issues"]["items"][1]["image"] == "", "캡처가 하나뿐이면 2번은 그림을 비운다",
          str(d["issues"]["items"][1]["key"]))


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        test_place_ready()
        test_blank_image(tmp)
        test_issue_images()
    print(f"\n모두 통과 · {OK}개 확인")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
