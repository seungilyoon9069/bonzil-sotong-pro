"""HWP 계약서 채우기 시험.

- 실제 회사 양식이 없는 환경(공개 저장소)에서도 돌아가게, 기본 검사는 형식·기간 목록만 본다.
- 개발 PC 에 사장님 양식 사본이 있으면(work/tmp/contract_sample) 그 양식으로 채워
  rhwp 가 있으면 본문·PDF 까지 확인한다. (사본은 절대 배포물에 넣지 않는다)

실행: python3 devtest/test_hwp_fill.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import hwp_fill  # noqa: E402

SAMPLES = ROOT.parent.parent / "work" / "tmp" / "contract_sample"
OUT = ROOT / "work" / "out"
# 파일 이름에 업체명이 들어 있으므로 여기에는 쓰지 않고 무늬로 찾는다.
CASES = [
    ("*1개월*.hwp", "1", "264,000원"),
    ("*3개월*요식업*.hwp", "3", "792,000원"),
    ("*6개월*.hwp", "6", "1,584,000원"),
    ("*12개월*.hwp", "12", "2,376,000원"),
    ("*재계약*.hwp", "renew3", "792,000원"),
]
VALUES = {
    "company": "시험용펜션", "rep": "김시험", "address": "강원 홍천군 시험길 1",
    "phone": "0507-0000-0000", "pay_date": "2026.12.04", "sign_date": "2026-12-04",
}


def main() -> int:
    problems: list[str] = []

    def check(ok: bool, label: str, detail: str = "") -> None:
        print(("  OK   " if ok else "  FAIL ") + label + (f" · {detail}" if detail else ""))
        if not ok:
            problems.append(label)

    print("· 기본")
    check(len(hwp_fill.slot_labels()) == 5, "기간 5종(1·3·6·12·재계약3)")
    check(hwp_fill.norm_slot("재계약 3개월") == "renew3", "기간 이름 해석")
    check(hwp_fill.defaults_for("6")["amount"] == 1584000, "6개월 기본 대금")
    try:
        hwp_fill.inspect_bytes(b"not a hwp")
        check(False, "한글 파일이 아니면 거부")
    except hwp_fill.HwpError:
        check(True, "한글 파일이 아니면 거부")
    try:
        hwp_fill.inspect_bytes(b"PK\x03\x04" + b"\x00" * 40)
        check(False, ".hwpx 는 거부하고 안내")
    except hwp_fill.HwpError as e:
        check("hwpx" in str(e), ".hwpx 는 거부하고 안내", str(e)[:40])

    if not SAMPLES.is_dir():
        print("· 실제 양식 사본 없음 — 형식 검사만 하고 끝냅니다.")
        return 0 if not problems else 1

    have_rhwp = shutil.which("rhwp") is not None
    OUT.mkdir(parents=True, exist_ok=True)
    print("· 사장님 양식 5종 채우기")
    for pattern, slot, amount in CASES:
        found = sorted(SAMPLES.glob(pattern))
        if not found:
            print("  skip  사본 없음:", pattern)
            continue
        src = found[0]
        info = hwp_fill.inspect(src)
        check(info.get("fillable") is True, f"{slot} 양식 칸 확인", ",".join(info.get("missing") or []) or "모두 찾음")
        vals = dict(VALUES, period="2026.12.04 ~ 2027.06.03", amount=amount)
        out = OUT / f"t_{slot}.hwp"
        res = hwp_fill.fill_hwp(src, out, vals)
        check(out.read_bytes()[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", f"{slot} CFB 저장")
        check(bool(res.get("fields")), f"{slot} 바꾼 칸", ",".join(res.get("fields", {}).keys()))
        if not have_rhwp:
            continue
        got = subprocess.run(["rhwp", "export-text", str(out), "--json"], capture_output=True, text=True)
        if got.returncode != 0:
            check(False, f"{slot} rhwp 열기", got.stderr[:120])
            continue
        doc = json.loads(got.stdout)
        page1 = doc["pages"][0]["text"]
        check("시험용펜션" in page1 and "김시험" in page1, f"{slot} 값 반영")
        pdf = OUT / f"t_{slot}.pdf"
        got_pdf = subprocess.run(["rhwp", "export-pdf", str(out), "-o", str(pdf),
                                  "--font-path", "/usr/share/fonts/pickle-hwp", "--json"],
                                 capture_output=True, text=True)
        check(got_pdf.returncode == 0 and pdf.exists(), f"{slot} PDF 렌더")

    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
