"""메모 쓰기 어댑터 테스트 (인코딩·백업·바이트 위치).

실행: python3 devtest/test_memo.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, memo  # noqa: E402

BASE = """******************************* 11.24발표 *******************************
*업체명(상호) : 라메르펜션
담당자(대표) 정보 : 김성호
플레이스 URL : https://naver.me/AbCdEf01
업체 주소 : 강원 홍천군 서면 마곡길 12
객실가격 : 주말 25만 / 평일 18만
신규 등록일 : 2026-11-24
통화내용 : 네이버 예약 비중을 늘리고 싶다고 하심
*통화시간 2026-11-24
오후 2:10 2026-11-24 소통 완료 · 수수료 비교 자료 카톡 발송

******************************* 11.30발표 *******************************
*업체명(상호) : 페넥스풀빌라
담당자(대표) 정보 : 박정민
플레이스 URL : https://naver.me/AbCdEf02
통화내용 : 사진은 많은데 설명이 비어 있다고 함
*통화시간 2026-12-03
오후 3:20 2026-12-03 부재 · 전화 안 받음
"""

CLIENT = {"name": "라메르펜션", "id": "https://naver.me/AbCdEf01", "manager": "김성호", "place": "https://naver.me/AbCdEf01"}


def check(name, cond):
    if not cond:
        raise AssertionError(name)
    print("OK ·", name)


def test_insert(text_encoding: str):
    data = BASE.encode(text_encoding)
    entry = "오후 4:30 2026-12-04 소통 완료 · 테스트"
    new = memo.insert_log(data, CLIENT, entry)
    decoded, enc = memo.decode(new)
    check(f"{text_encoding} 인코딩 유지", enc.replace("cp949", "cp949") == text_encoding)
    lines = decoded.splitlines()
    idx = next(i for i, l in enumerate(lines) if entry in l)
    nxt = next(i for i, l in enumerate(lines) if "페넥스풀빌라" in l)
    check(f"{text_encoding} 라메르 블록 끝에 들어감", idx < nxt)
    check(f"{text_encoding} 기존 줄 보존", "오후 2:10 2026-11-24 소통 완료 · 수수료 비교 자료 카톡 발송" in decoded)
    check(f"{text_encoding} 두 번째 업체 보존", "오후 3:20 2026-12-03 부재 · 전화 안 받음" in decoded)


def test_change():
    data = BASE.encode("utf-8")
    new = memo.change_memo(data, CLIENT, 9, "수수료 비교 자료 카톡 발송", "수수료 비교 자료 카톡 발송 · 다음 주 재통")
    text, _ = memo.decode(new)
    check("기록 수정", "수수료 비교 자료 카톡 발송 · 다음 주 재통" in text)
    check("수정 뒤 줄 보존", "오후 2:10 2026-11-24" in text)
    gone = memo.change_memo(data, CLIENT, 9, "수수료 비교 자료 카톡 발송", None)
    text2, _ = memo.decode(gone)
    check("기록 삭제(줄 제거)", "카톡 발송" not in text2 and len(text2.splitlines()) == len(BASE.splitlines()) - 1)
    try:
        memo.change_memo(data, CLIENT, 9, "없는 문장", "x")
        raise AssertionError("없는 문장인데 통과")
    except memo.MemoError:
        print("OK · 없는 문장은 거부")


def test_append_and_backup():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "메모.txt"
        p.write_bytes(BASE.encode("utf-8"))
        before = p.read_bytes()
        info = memo.read_memo(p)
        raw = ("******************************* 12.04발표 *******************************\n"
               "*업체명(상호) : 한옥스테이온\n담당자(대표) 정보 : 배수민\n신규 등록일 : 2026-12-04")
        new = memo.append_client(p.read_bytes(), raw)
        out = memo.write_memo(p, new, expect=info["sha256"])
        check("백업 생성", (config.BACKUPS / out["backup"]).exists())
        text = p.read_text(encoding="utf-8")
        check("새 업체 추가", "한옥스테이온" in text and text.count("업체명(상호)") == 3)
        check("원본 줄 보존", "페넥스풀빌라" in text)
        # 백업으로 되돌리기
        import shutil
        shutil.copy2(config.BACKUPS / out["backup"], p)
        check("백업 되돌리기", p.read_bytes() == before)
        # 잘못된 기대 해시는 거부
        try:
            memo.write_memo(p, new, expect="0" * 64)
            raise AssertionError("해시 불일치인데 통과")
        except memo.MemoError:
            print("OK · 동시 변경 감지")


def test_bad_encoding_char():
    data = BASE.encode("cp949")
    try:
        memo.insert_log(data, CLIENT, "오후 4:30 2026-12-04 소통 완료 · 😊")
        raise AssertionError("EUC-KR 에 없는 글자인데 통과")
    except memo.MemoError as e:
        print("OK · EUC-KR 에 없는 글자 거부:", str(e)[:40])


def test_place_match():
    data = BASE.encode("utf-8")
    other = dict(CLIENT, place="https://naver.me/OTHER00")
    try:
        memo.insert_log(data, other, "오후 4:30 2026-12-04 부재")
        raise AssertionError("다른 링크인데 통과")
    except memo.MemoError:
        print("OK · 다른 플레이스 링크는 거부")


def test_update_client():
    data = BASE.encode("utf-8")
    out = memo.update_client(data, CLIENT, {
        "manager": "새담당", "phone": "0507-9999-0000", "address": "강원 홍천군 서면 99",
        "demographic": "40대, 여", "rate": "주말 30만 / 평일 20만",
    }).decode("utf-8")
    assert "담당자(대표) 정보 : 새담당" in out, out
    assert "매장 연락처 : 0507-9999-0000" in out
    assert "업체 주소 : 강원 홍천군 서면 99" in out
    assert "연령 및 성별 : 40대, 여" in out
    assert "객실가격 : 주말 30만 / 평일 20만" in out
    # 다른 줄(통화 기록)은 그대로
    assert "오후 2:10 2026-11-24 소통 완료" in out
    # 빈 값은 줄 삭제
    out2 = memo.update_client(out.encode("utf-8"), dict(CLIENT, manager="새담당"),
                              {"demographic": ""}).decode("utf-8")
    assert "연령 및 성별" not in out2
    # 없는 항목은 추가, 이름 변경
    out3 = memo.update_client(out2.encode("utf-8"), dict(CLIENT, manager="새담당"),
                              {"place": "https://naver.me/NEWLINK1", "name": "라메르펜션2"}).decode("utf-8")
    assert "플레이스 URL : https://naver.me/NEWLINK1" in out3
    assert "*업체명(상호) : 라메르펜션2" in out3
    # 잘못된 링크는 거부
    try:
        memo.update_client(out3.encode("utf-8"), dict(CLIENT, name="라메르펜션2", manager="새담당"),
                           {"place": "https://example.com/x"})
        raise AssertionError("네이버가 아닌 링크인데 통과")
    except memo.MemoError:
        pass
    print("OK · 업체 정보 수정(항목 교체·추가·삭제·이름 변경)")


if __name__ == "__main__":
    config.ensure_dirs()
    test_insert("utf-8")
    test_insert("utf-16le")
    test_insert("cp949")
    test_change()
    test_append_and_backup()
    test_place_match()
    test_update_client()
    print("전체 통과")
