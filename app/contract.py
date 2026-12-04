"""계약서 초안(.docx) 만들기.

한글(HWP) 원본 양식 3·6·12개월은 기존 소통달력 안의 HWP 편집 라이브러리에
의존해 이번 빌드에 넣지 않았다. 대신 같은 내용을 담은 .docx 초안을 만들어
한글에서 열어 서명·날인만 하면 되게 한다. (금액·기간은 계약 원장과 같은 값)
"""
from __future__ import annotations

import io
import zipfile
from datetime import date
from xml.sax.saxutils import escape

CONTRACT_AMOUNT = 600_000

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
    if months not in (3, 6, 12):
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
