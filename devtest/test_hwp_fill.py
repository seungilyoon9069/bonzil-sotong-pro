"""HWP 계약서 채우기 시험.

- 실제 회사 양식이 없는 환경(공개 저장소)에서도 돌아가게, 기본 검사는 형식·기간 목록과
  대표자 보정만 본다.
- 개발 PC 에 사장님 양식 사본이 있으면(work/tmp/contract_sample) 그 양식으로 채워
  rhwp 가 있으면 본문·PDF 까지 확인한다. (사본은 절대 배포물에 넣지 않는다)

실행: python3 devtest/test_hwp_fill.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import contract, hwp_fill  # noqa: E402

_SAMPLE_DIRS = [
    ROOT.parent.parent / "work" / "tmp" / "contract_sample",
    ROOT.parent / "work" / "tmp" / "contract_sample",
]
SAMPLES = next((p for p in _SAMPLE_DIRS if p.is_dir()), _SAMPLE_DIRS[0])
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
SIGN_VALUES = {
    "company": "강화도 소나무와 거위들", "rep": "대표 010-2520-4447 (카톡)",
    "address": "인천 강화군 길상면 해안남로 1", "phone": "0507-1111-2222",
    "start": "2026-12-10", "end": "2027-06-09", "amount": 1584000,
    "pay_date": "2026-12-10", "sign_date": "2026-12-10",
}


def _docx_xml(data: bytes) -> str:
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("word/document.xml").decode("utf-8")


def _hwp_text(path: Path) -> list[str]:
    got = subprocess.run(["rhwp", "export-text", str(path), "--json"], capture_output=True, text=True)
    if got.returncode != 0:
        raise RuntimeError(got.stderr[:200])
    return [p["text"] for p in json.loads(got.stdout)["pages"]]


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

    print("· 대표자 칸 보정 — 성함이 없으면 '{업체명} 대표'")
    for raw, want in [
        ("대표 010-2520-4447 (카톡)", "가나다펜션 대표"),
        ("", "가나다펜션 대표"),
        ("   ", "가나다펜션 대표"),
        ("010-2520-4447", "가나다펜션 대표"),
        ("01025204447", "가나다펜션 대표"),
        ("(카톡)", "가나다펜션 대표"),
        ("대표", "가나다펜션 대표"),
        ("사장님 010-2520-4447", "가나다펜션 대표"),
        ("실장 0507-1234-5678", "가나다펜션 대표"),
        ("02-123-4567", "가나다펜션 대표"),
        ("김성호", "김성호"),
        ("김성호 실장", "김성호 실장"),
        ("가나다펜션 대표", "가나다펜션 대표"),
    ]:
        got = contract.rep_name("가나다펜션", raw)
        check(got == want, f"'{raw}' → '{want}'", "" if got == want else f"실제 '{got}'")
    check(contract.rep_name("", "대표 010-2520-4447") == "", "업체명도 없으면 빈 칸")

    print("· 초안(.docx) 대표자 칸")
    doc = contract.build_docx("시험용펜션", "대표 010-2520-4447 (카톡)", "강원 홍천군 시험길 1",
                              "0507-0000-0000", 6, date(2026, 12, 4), 1584000)
    xml = _docx_xml(doc)
    check("시험용펜션 대표" in xml, "대표자 = '시험용펜션 대표'")
    check("010-2520-4447" not in xml, "전화번호가 대표자 칸으로 새지 않음")
    check("김시험" in _docx_xml(contract.build_docx("시험용펜션", "김시험", "", "", 6,
                                                    date(2026, 12, 4), 1584000)),
          "직접 적은 성함은 그대로")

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
        check(res.get("fields", {}).get("sign_company", {}).get("after") == VALUES["company"],
              f"{slot} 서명란 (갑) 업체명", str(res.get("fields", {}).get("sign_company")))
        if not have_rhwp:
            continue
        try:
            pages = _hwp_text(out)
        except RuntimeError as e:
            check(False, f"{slot} rhwp 열기", str(e)[:120])
            continue
        page1 = pages[0]
        check("시험용펜션" in page1 and "김시험" in page1, f"{slot} 값 반영")
        tail = pages[-1]
        k = tail.find("광고주")
        sig = tail[k:] if k >= 0 else ""
        check(VALUES["company"] in sig, f"{slot} 마지막 장 서명란 업체명", sig[:24].replace("\n", " "))
        check("㈜본질을더하다" in sig, f"{slot} 서명란 (을) 회사는 그대로")
        check("(서명 또는 날인)" in sig, f"{slot} 서명 줄은 그대로")
        pdf = OUT / f"t_{slot}.pdf"
        got_pdf = subprocess.run(["rhwp", "export-pdf", str(out), "-o", str(pdf),
                                  "--font-path", "/usr/share/fonts/pickle-hwp", "--json"],
                                 capture_output=True, text=True)
        check(got_pdf.returncode == 0 and pdf.exists(), f"{slot} PDF 렌더")

    print("· 계약서 만들기(contract.fill) — 대표자 보정 + 서명란 업체명")
    src6 = sorted(SAMPLES.glob("*6개월*.hwp"))
    if not src6:
        print("  skip  사본 없음: 6개월")
    else:
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td) / "tpl"
            tdir.mkdir()
            shutil.copy(src6[0], tdir / "6.hwp")
            old_dir = contract.TEMPLATE_DIR
            contract.TEMPLATE_DIR = tdir
            try:
                res = contract.fill("6", SIGN_VALUES, folder=Path(td) / "out")
            finally:
                contract.TEMPLATE_DIR = old_dir
            fields = res.get("fields", {})
            rep_after = (fields.get("rep") or {}).get("after")
            check(rep_after == "강화도 소나무와 거위들 대표", "대표자 칸 = '{업체명} 대표'", str(rep_after))
            sign_after = (fields.get("sign_company") or {}).get("after")
            check(sign_after == SIGN_VALUES["company"], "서명란 (갑) 업체명", str(sign_after))
            check((fields.get("company") or {}).get("after") == SIGN_VALUES["company"], "상호 칸")
            if have_rhwp:
                try:
                    pages = _hwp_text(Path(res["path"]))
                except RuntimeError as e:
                    pages = []
                    check(False, "만든 계약서 열기", str(e)[:120])
                if pages:
                    tail = pages[-1]
                    k = tail.find("광고주")
                    sig = tail[k:] if k >= 0 else ""
                    check(SIGN_VALUES["company"] in sig, "마지막 장 업체명 반영",
                          sig[:24].replace("\n", " "))
                    check("㈜본질을더하다" in sig, "마지막 장 (을) 회사 유지")

    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
