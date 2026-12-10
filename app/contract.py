"""계약서 — 회사 .hwp 양식 보관/채우기 + 초안(.docx) 만들기.

- 사장님이 직접 등록한 회사 계약서(.hwp)는 data/contract-templates/{기간}.hwp 로
  이 PC에만 보관한다(자동 업데이트가 건드리지 않는 폴더). 공개 저장소·zip 에는
  절대 넣지 않는다.
- 등록된 양식이 있으면 app/hwp_fill.py 가 그 양식 안의 값만 바꿔 실제 계약서를
  만든다. 등록된 양식이 없을 때만 .docx 초안을 쓴다.
"""
from __future__ import annotations

import base64
import io
import re
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from . import config, hwp_fill

# ── 대표자 칸 ────────────────────────────────────────────────────
# 업체 카드의 담당자(대표) 정보에는 '대표 010-2520-4447 (카톡)'처럼 연락처·메모가
# 섞여 있다. 그대로 계약서 '대표자' 칸에 넣으면 대표자 이름 자리에 전화번호가
# 찍히므로, 실제 성함이 남지 않으면 '{업체명} 대표'로 채운다.
_PHONE_RE = re.compile(r"(?<!\d)0\d{1,3}[\s.\-)]*\d{3,4}[\s.\-]*\d{4}(?!\d)")
_MEMO_RE = re.compile(r"[\(\[（【][^)\]）】]*[\)\]）】]")
_TITLE_RE = re.compile(r"(대표이사|대표자|대표님|대표|사장님|사장|실장님|실장|담당자|담당|팀장|매니저|"
                      r"점장|원장|부장|과장|차장|이사|소장|점주|주인장|사모님)")
_REP_NOISE_RE = re.compile(r"[\s,.·・|:;~\-–—_+☎✆]+")


def clean_rep(rep: str) -> str:
    """대표자 칸에서 전화번호·괄호 메모·단순 직함을 걷어낸 나머지(성함).

    '대표 010-2520-4447 (카톡)' → '', '김성호 실장' → '김성호',
    '김성호 010-1234-5678' → '김성호'. 성함이 없으면 빈 문자열.
    """
    text = str(rep or "")
    text = _MEMO_RE.sub(" ", text)
    text = _PHONE_RE.sub(" ", text)
    text = _TITLE_RE.sub(" ", text)
    return _REP_NOISE_RE.sub("", text).strip()


def rep_name(company: str, rep: str) -> str:
    """계약서 '대표자' 칸에 넣을 값.

    성함이 남아 있으면 손대지 않고(직접 적은 값 존중), 전화번호·메모·직함뿐이거나
    비어 있으면 '{업체명} 대표'로 채운다.
    """
    raw = str(rep or "").strip()
    if clean_rep(raw):
        return raw
    company = str(company or "").strip()
    return f"{company} 대표" if company else ""


CONTRACT_AMOUNT = 600_000
TEMPLATE_DIR = config.DATA / "contract-templates"
SLOTS = hwp_fill.SLOTS
SLOT_LABELS = hwp_fill.SLOT_LABELS
DEFAULT_AMOUNTS = hwp_fill.DEFAULT_AMOUNTS
DEFAULT_MONTHS = hwp_fill.DEFAULT_MONTHS
HwpError = hwp_fill.HwpError

CLAUSES = [
    ("제1조 (목적)",
     "본 계약은 “갑”이 운영하는 숙박업체의 온라인 마케팅 업무를 “을”에게 위탁하고, "
     "그 범위와 대금을 정하는 것을 목적으로 한다."),
    ("제2조 (업무 범위)",
     "“을”은 다음 업무를 수행한다. ① 네이버 플레이스 정보·사진·상세설명 세팅, "
     "② 검색(SEO)·AI 검색(GEO) 노출 점검과 개선안 제시, ③ 블로그·기자단·체험단 등 콘텐츠 운영 지원, "
     "④ 예약 문의 동선 점검과 월 1회 결과 보고. 리뷰 답글 작성은 “갑”의 업무로 한다."),
    ("제3조 (계약 기간)",
     "계약 기간은 {start}부터 {months}개월({end}까지)로 한다. "
     "기간 만료 30일 전까지 서로 서면으로 이의가 없으면 같은 조건으로 갱신한다."),
    ("제4조 (대금 및 지급)",
     "계약금은 {amount}원(부가세 별도)으로 하며, “갑”은 계약 체결일로부터 7일 이내에 지급한다. "
     "추가 작업이 필요한 경우 사전에 견적을 합의한 뒤 진행한다."),
    ("제5조 (자료 제공과 협조)",
     "“갑”은 플레이스·홈페이지 접근 권한, 사진·소개 자료 등 업무에 필요한 자료를 제공하고, "
     "사실과 다른 정보가 없도록 확인한다."),
    ("제6조 (비밀 유지)",
     "“을”은 업무 중 알게 된 “갑”의 매출·고객 정보를 제3자에게 제공하지 않는다. "
     "이 의무는 계약 종료 후에도 유지된다."),
    ("제7조 (성과의 한계)",
     "“을”은 검색 노출과 문의 환경을 개선하기 위해 노력하되, 순위·매출 등 특정 결과를 보장하지 않는다. "
     "노출과 예약은 플랫폼 정책과 시장 상황에 따라 달라질 수 있다."),
    ("제8조 (해지)",
     "당사자 일방이 계약을 위반하거나 신뢰 관계가 훼손된 경우, 상대방은 서면 통지로 계약을 해지할 수 있다. "
     "해지 시 이미 수행한 업무에 대한 대금은 정산한다."),
    ("제9조 (분쟁 해결)",
     "본 계약과 관련한 분쟁은 상호 협의로 해결하고, 협의가 어려운 경우 “갑”의 사업장 소재지 관할 법원에 제기한다."),
]


def _para(text: str, *, bold: bool = False, size: int = 21, align: str = "", space: int = 100) -> str:
    run = ('<w:r><w:rPr>'
           + ('<w:b/>' if bold else '')
           + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
           + ('<w:rFonts w:ascii="Malgun Gothic" w:hAnsi="Malgun Gothic" w:eastAsia="Malgun Gothic"/>')
           + '</w:rPr><w:t xml:space="preserve">' + escape(text) + '</w:t></w:r>')
    ppr = f'<w:pPr><w:spacing w:after="{space}"/>' + (f'<w:jc w:val="{align}"/>' if align else '') + '</w:pPr>'
    return f'<w:p>{ppr}{run}</w:p>'


def build_docx(company: str, rep: str, address: str, phone: str, months: int,
               start: date, amount: int = CONTRACT_AMOUNT, writer: str = "윤승일 팀장",
               writer_company: str = "(주)본질을 더하다") -> bytes:
    company = str(company or "").strip()
    rep = rep_name(company, rep)       # 연락처·메모뿐이면 '{업체명} 대표'
    if not isinstance(months, int) or months < 1 or months > 24:
        months = 6
    end_year = start.year + (start.month - 1 + months) // 12
    end_month = (start.month - 1 + months) % 12 + 1
    end = date(min(end_year, 2999), end_month, min(start.day, 28))
    fmt = lambda d: f"{d.year}년 {d.month}월 {d.day}일"
    body = [
        _para("광 고 대 행 계 약 서", bold=True, size=36, align="center", space=260),
        _para("※ 아래는 초안입니다. 서명 전에 내용을 확인해 주세요.", size=16, align="center", space=300),
        _para(f"업체명(상호): {company or ''}", bold=True),
        _para(f"대표자: {rep or ''}"),
        _para(f"주소: {address or ''}"),
        _para(f"연락처: {phone or ''}", space=240),
        _para("위 업체(이하 “갑”)와 " + writer_company + "(이하 “을”)는 "
              "온라인 마케팅 업무 위탁에 관하여 다음과 같이 계약한다.", space=220),
    ]
    for title, text in CLAUSES:
        filled = text.format(start=fmt(start), end=fmt(end), months=months,
                            amount=f"{amount:,}")
        body.append(_para(title, bold=True, space=60))
        body.append(_para(filled, space=160))
    body += [
        _para(f"계약일: {fmt(start)}", space=240),
        _para("“갑” (업체명) ______________________   (서명 또는 인)", space=120),
        _para(f"“을” {writer_company}  {writer}   (서명 또는 인)", space=240),
        _para("※ 계약금액은 부가세 별도이며, 입금 계좌와 사업자 정보는 별도 안내드립니다.", size=16),
    ]
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body>' + "".join(body) +
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1701" w:right="1418" w:bottom="1418" w:left="1418" '
                'w:header="851" w:footer="992" w:gutter="0"/></w:sectPr>'
                '</w:body></w:document>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                     '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
    return buf.getvalue()


def filename(company: str, months: int) -> str:
    safe = "".join(ch for ch in (company or "업체") if ch not in '\\/:*?"<>|').strip()[:40] or "업체"
    return f"{safe}_{months}개월_광고계약서_초안.docx"


# ══════════════════════════════════════════════════════════════
#  회사 계약서 양식(.hwp) 보관 / 채우기
# ══════════════════════════════════════════════════════════════
def template_dir() -> Path:
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    return TEMPLATE_DIR


def template_path(slot: str) -> Path:
    return template_dir() / f"{hwp_fill.norm_slot(slot)}.hwp"


def _meta_path(slot: str) -> Path:
    return template_dir() / f"{hwp_fill.norm_slot(slot)}.json"


def _read_meta(slot: str) -> dict:
    try:
        import json
        data = json.loads(_meta_path(slot).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_meta(slot: str, info: dict) -> None:
    import json
    try:
        _meta_path(slot).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _template_info(slot: str) -> dict:
    p = template_path(slot)
    if not p.is_file():
        return {"registered": False}
    meta = _read_meta(slot)
    info = {"registered": True, "name": meta.get("name") or p.name, "size": p.stat().st_size,
            "saved": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "fillable": False, "missing": [], "note": ""}
    try:
        got = hwp_fill.inspect(p)
        info.update({"fillable": got.get("fillable", False), "missing": got.get("missing", [])})
        if not got.get("fillable"):
            info["note"] = "이 양식에서 찾지 못한 칸: " + ", ".join(got.get("missing", []))
    except Exception as e:  # 파일이 깨졌거나 한글 문서가 아님
        info["note"] = str(e)
    return info


def templates_state() -> dict:
    rows = []
    for s in SLOTS:
        rows.append({"slot": s, "label": SLOT_LABELS[s], "amount": DEFAULT_AMOUNTS[s],
                     "months": DEFAULT_MONTHS[s], "template": _template_info(s)})
    return {"slots": rows, "dir": str(template_dir())}


def save_template(slot: str, data: bytes, filename: str = "") -> dict:
    if not data:
        raise HwpError("양식 파일이 비어 있습니다.")
    if data[:4] == b"PK\x03\x04":
        raise HwpError("한글 2014 이후 .hwpx 말고 한글 .hwp(HWP 5.x) 양식을 등록해 주세요.")
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise HwpError("한글 문서(.hwp)가 아닙니다. 한글에서 '다른 이름으로 저장 → 한글 문서(*.hwp)'로 저장한 파일을 등록해 주세요.")
    s = hwp_fill.norm_slot(slot)
    info = hwp_fill.inspect_bytes(data)
    p = template_path(s)
    backup = None
    if p.exists():
        backup = p.with_name(f"{s}.prev.hwp")
        try:
            backup.write_bytes(p.read_bytes())
        except Exception:
            backup = None
    p.write_bytes(data)
    _write_meta(s, {"name": filename or p.name, "saved": datetime.now().strftime("%Y-%m-%d %H:%M")})
    return {"slot": s, "label": SLOT_LABELS[s], "name": filename or p.name,
            "size": len(data), "fillable": info.get("fillable", False),
            "missing": info.get("missing", []), "template": _template_info(s)}


def delete_template(slot: str) -> dict:
    s = hwp_fill.norm_slot(slot)
    p = template_path(s)
    if p.exists():
        p.unlink()
    prev = template_dir() / f"{s}.prev.hwp"
    if prev.exists():
        prev.unlink()
    meta = _meta_path(s)
    if meta.exists():
        meta.unlink()
    return templates_state()


def restore_template(slot: str) -> dict:
    s = hwp_fill.norm_slot(slot)
    prev = template_dir() / f"{s}.prev.hwp"
    if not prev.exists():
        raise HwpError("되돌릴 이전 양식이 없습니다.")
    template_path(s).write_bytes(prev.read_bytes())
    return templates_state()


def _safe_name(text: str, limit: int = 40) -> str:
    return "".join(ch for ch in (text or "") if ch not in '\\\\/:*?"<>|').strip()[:limit]


def fill(slot: str, values: dict, folder: Path | None = None) -> dict:
    """등록된 회사 양식(.hwp)에 값을 채워 output/contracts 에 저장한다."""
    s = hwp_fill.norm_slot(slot)
    tpl = template_path(s)
    if not tpl.is_file():
        raise HwpError("이 기간의 회사 양식(.hwp)이 아직 등록되지 않았습니다. '내 회사 계약서 양식 등록'에서 먼저 올려 주세요.")
    vals = dict(values or {})
    start = vals.get("start") or ""
    end = vals.get("end") or ""
    amount = int(vals.get("amount") or DEFAULT_AMOUNTS[s])
    pay = vals.get("pay_date") or start
    sign = vals.get("sign_date") or start
    company = str(vals.get("company") or "").strip()
    payload = {
        "company": company,
        "rep": rep_name(company, vals.get("rep")),      # 연락처·메모뿐이면 '{업체명} 대표'
        "address": str(vals.get("address") or "").strip(),
        "phone": str(vals.get("phone") or "").strip(),
        "period": _period_text(start, end),
        "amount": f"{amount:,}원",
        "pay_date": _dot(pay),
        "sign_date": sign,
        "own_company": config.get("COMPANY", "(주)본질을 더하다"),
    }
    if not payload["company"]:
        raise HwpError("업체명을 먼저 넣어 주세요.")
    folder = folder or (config.OUTPUT / "contracts")
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{_safe_name(payload['company']) or '업체'}_{SLOT_LABELS[s]}_광고계약서.hwp"
    target = folder / name
    n = 2
    while target.exists():
        target = folder / f"{Path(name).stem}({n}).hwp"
        n += 1
    res = hwp_fill.fill_hwp(tpl, target, payload)
    res.update({"name": target.name, "slot": s, "label": SLOT_LABELS[s]})
    return res


def _dot(text: str) -> str:
    t = str(text or "").strip()
    if len(t) >= 10 and t[4] == "-":
        return t[:10].replace("-", ".")
    return t


def _period_text(start: str, end: str) -> str:
    a, b = _dot(start), _dot(end)
    if a and b:
        return f"{a} ~ {b}"
    return b or a


def read_hwp_data(raw_b64: str) -> bytes:
    try:
        return base64.b64decode(str(raw_b64 or ""), validate=False)
    except Exception as exc:
        raise HwpError("양식 파일을 읽지 못했습니다.") from exc
