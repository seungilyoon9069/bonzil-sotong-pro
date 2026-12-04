"""짱구 캐릭터 스프라이트 준비 (개발용 1회 실행).

기존 소통달력(exe)에 내장된 캐릭터 시트 9장을 잘라
`assets/zz/<시트>-<행>-<열>.png` 로 저장하고, 단계별 사용 표를
`assets/zz/manifest.json` 에 쓴다.

시트 출처: 소통달력 exe 안의 calendar.html `studioCharacterAssets`
  idle.png        480x360   4열 x 3행   (기본 / 액션가면 / 아이언맨 대기)
  walk.webp       320x320   4열 x 4행   (기본 / 흰둥이 / 액션가면 / 아이언맨 걷기)
  tantrum.webp    320x320   4열 x 4행   (화남·제자리 동작)
  airborne.webp   320x320   4열 x 4행   (뛰어오르기)
  landing.webp    320x320   4열 x 4행   (착지)
  heroWalk.png    1254x1254 4열 x 4행   (액션가면 고해상 걷기, 배경 제거 필요)
  heroAction.png  1261x1247 4열 x 4행   (액션가면 고해상 동작)
  iron.png        1448x1086 4열 x 3행   (아이언맨 대기, 배경 제거 필요)
  ironAction.png  1448x1086 4열 x 3행   (아이언맨 동작)

사용:
  python devtest/prepare_sprites.py [원본폴더]
  기본 원본폴더: devtest/_zz_source  (파일이 없으면 아무 것도 하지 않는다)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "zz"
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "devtest" / "_zz_source"

SHEETS = {
    # key: (파일, 열, 행, 배경제거)
    "idle": ("idle.png", 4, 3, False),
    "walk": ("walk.webp", 4, 4, False),
    "tantrum": ("tantrum.webp", 4, 4, False),
    "airborne": ("airborne.webp", 4, 4, False),
    "landing": ("landing.webp", 4, 4, False),
    "heroWalk": ("heroWalk.png", 4, 4, True),
    "heroAction": ("heroAction.png", 4, 4, True),
    "iron": ("iron.png", 4, 3, True),
    "ironAction": ("ironAction.png", 4, 3, True),
}

CANVAS = 192        # 저장 프레임 크기(정사각)
CONTENT = 168       # 캐릭터 최대 높이
BOTTOM = 6          # 아래 여백
QUALITY = 86        # WebP 품질(투명도 유지)


def clear_backdrop(img: Image.Image, tolerance: int = 30) -> Image.Image:
    """가장자리부터 배경색을 따라가며 투명하게 만든다(원본 clearBackdrop 과 같은 방식)."""
    img = img.convert("RGBA")
    px = img.load()
    w, h = img.size
    base = px[0, 0][:3]
    seen = bytearray(w * h)
    stack = []
    for x in range(w):
        stack.append((x, 0))
        stack.append((x, h - 1))
    for y in range(h):
        stack.append((0, y))
        stack.append((w - 1, y))
    while stack:
        x, y = stack.pop()
        i = y * w + x
        if seen[i]:
            continue
        seen[i] = 1
        r, g, b, a = px[x, y]
        dist = max(abs(r - base[0]), abs(g - base[1]), abs(b - base[2]))
        if dist > tolerance:
            continue
        px[x, y] = (r, g, b, round(a * max(0, dist - 12) / max(1, tolerance - 12)))
        if x > 0:
            stack.append((x - 1, y))
        if x < w - 1:
            stack.append((x + 1, y))
        if y > 0:
            stack.append((x, y - 1))
        if y < h - 1:
            stack.append((x, y + 1))
    return img


def main() -> int:
    if not SRC.exists():
        print(f"원본 폴더가 없습니다: {SRC}")
        print("기존 소통달력 calendar.html 에서 추출한 시트 9장을 이 폴더에 두고 다시 실행하세요.")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    made = 0
    for key, (name, cols, rows, backdrop) in SHEETS.items():
        path = SRC / name
        if not path.exists():
            print(f"건너뜀(파일 없음): {name}")
            continue
        img = Image.open(path)
        if backdrop:
            img = clear_backdrop(img)
        else:
            img = img.convert("RGBA")
        cw, ch = img.width / cols, img.height / rows
        for r in range(rows):
            for c in range(cols):
                box = (round(c * cw), round(r * ch), round((c + 1) * cw), round((r + 1) * ch))
                cell = img.crop(box)
                bbox = cell.getbbox()
                if not bbox:
                    continue
                cell = cell.crop(bbox)
                scale = min(CONTENT / cell.height, (CANVAS - 16) / cell.width)
                cell = cell.resize((max(1, round(cell.width * scale)), max(1, round(cell.height * scale))),
                                   Image.LANCZOS)
                frame = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
                frame.alpha_composite(cell, ((CANVAS - cell.width) // 2, CANVAS - BOTTOM - cell.height))
                frame.save(OUT / f"{key}-{r}-{c}.webp", quality=QUALITY, method=6)
                made += 1
    manifest = build_manifest()
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(p.stat().st_size for p in OUT.glob("*.webp"))
    print(f"프레임 {made}장 · {total/1024/1024:.2f}MB → {OUT}")
    return 0


def seq(key: str, row: int, cols=(0, 1, 2, 3)) -> list[str]:
    return [f"{key}-{row}-{c}.webp" for c in cols]


def build_manifest() -> dict:
    """0~12단계별 사용 프레임(원본 family/armorRow 규칙을 그대로 따른다).

    원본 규칙
      family(단계) = 0~2 기본 / 3~4 흰둥이 / 5~8 액션가면 / 9~12 아이언맨
      액션가면 5~8 = hero 시트의 행 (단계-5): 기본 → 망토 → 별빛 → 오라
      아이언맨 9 = iron 0행, 10~11 = 1행(버스터), 12 = 2행(통합 갑옷)
    """
    levels = []
    names = [
        (0, "기본 짱구"), (1, "기본 짱구 · 간식"), (2, "기본 짱구 · 출동 준비"),
        (3, "흰둥이 짱구"), (4, "흰둥이 짱구 · 비행"),
        (5, "액션가면 짱구"), (6, "액션가면 · 망토"), (7, "액션가면 · 별빛"), (8, "액션가면 · 오라"),
        (9, "아이언맨 짱구"), (10, "아이언맨 · 버스터"), (11, "아이언맨 · 버스터 강화"), (12, "통합 갑옷"),
    ]
    for lv, label in names:
        if lv <= 2:
            row = 0
            idle = [f"idle-0-{0 if lv == 0 else 1}.webp"]
            walk = seq("walk", row)
            cheer = seq("tantrum", row)
            fly = seq("airborne", row)
            land = seq("landing", row)
        elif lv <= 4:
            row = 1
            idle = [f"idle-0-{2 if lv == 3 else 3}.webp"]
            walk = seq("walk", row)
            cheer = seq("tantrum", row)
            fly = seq("airborne", row)
            land = seq("landing", row)
        elif lv <= 8:
            row = lv - 5
            idle = seq("heroWalk", row)
            walk = seq("heroWalk", row)
            cheer = seq("heroAction", row)
            fly = seq("heroAction", row, (1, 1, 2, 2))
            land = seq("heroAction", row, (2, 2, 3, 3))
        else:
            row = 0 if lv == 9 else 1 if lv < 12 else 2
            idle = seq("iron", row)
            walk = seq("iron", row)
            cheer = seq("ironAction", row)
            fly = seq("ironAction", row, (1, 1, 2, 2))
            land = seq("ironAction", row, (2, 2, 3, 3))
        levels.append({"level": lv, "label": label, "idle": idle, "walk": walk,
                       "cheer": cheer, "fly": fly, "land": land})
    return {"canvas": CANVAS, "levels": levels}


if __name__ == "__main__":
    raise SystemExit(main())
