"""원본 메모(.txt) 읽기·쓰기 어댑터.

원칙
- 사용자의 메모장 .txt가 유일한 원본이다. 이 앱은 같은 파일을 같은 문법으로 읽고 되쓴다.
- 쓰기는 반드시 이 모듈의 insert_log / change_memo / append_client 만 통과한다.
- 쓰기 전 backups/ 에 타임스탬프 백업을 만들고, 쓴 뒤 바이트를 다시 읽어 검증한다.
  검증에 실패하면 백업으로 즉시 되돌린다.
- 인코딩(UTF-8 / UTF-16LE / UTF-16BE / EUC-KR)과 줄바꿈을 그대로 보존한다.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import config

CLIENT_LINE = re.compile(r"^\*?\s*업체명(?:\s*\(상호\))?\s*[:：]\s*(.+)")
ANNOUNCE_LINE = re.compile(r"^[★☆*\s]*\d[\d. /-]*발표|^[★☆].*발표")
CALENDAR_MARKER = re.compile(r" \[통화 대상일 (\d{4}-\d{2}-\d{2})\]$")
PLACE_TOKEN = re.compile(
    r"(?:https?://[^\s<>\"]+|(?:naver\.me|(?:map|m\.place|pcmap\.place)\.naver\.com)/[^\s<>\"]+)",
    re.I,
)


class MemoError(Exception):
    pass


# ---------------------------------------------------------------- 인코딩
def detect_encoding(data: bytes) -> str:
    if data[:2] == b"\xff\xfe":
        return "utf-16le"
    if data[:2] == b"\xfe\xff":
        return "utf-16be"
    head = data[:400]
    if len(head) >= 8:
        odd_zero = sum(1 for i in range(1, len(head), 2) if head[i] == 0)
        even_zero = sum(1 for i in range(0, len(head), 2) if head[i] == 0)
        half = len(head) / 2
        if odd_zero > half * 0.3 and even_zero < half * 0.05:
            return "utf-16le"
        if even_zero > half * 0.3 and odd_zero < half * 0.05:
            return "utf-16be"
    for enc in ("utf-8", "cp949"):
        try:
            data.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "cp949"


def decode(data: bytes) -> tuple[str, str]:
    enc = detect_encoding(data)
    try:
        return data.decode(enc), enc
    except UnicodeDecodeError as e:
        raise MemoError(f"메모 파일을 읽지 못했습니다. ({enc}) {e}") from e


def encode(text: str, enc: str) -> bytes:
    try:
        return text.encode(enc)
    except UnicodeEncodeError as e:
        raise MemoError(
            "원본 메모의 문자 형식(EUC-KR)에 없는 글자가 있습니다. "
            "메모장에서 파일을 UTF-8로 저장한 뒤 다시 시도해 주세요."
        ) from e


def _bom(enc: str) -> bytes:
    return {"utf-16le": b"\xff\xfe", "utf-16be": b"\xfe\xff", "utf-8": b""}.get(enc, b"")


# ---------------------------------------------------------------- 줄 위치
def line_starts(data: bytes, enc: str) -> list[int]:
    """각 줄의 시작 바이트 위치 목록(마지막에 EOF 위치를 덧붙이지 않는다)."""
    starts = [len(_bom(enc)) if enc in ("utf-16le", "utf-16be") else (3 if data[:3] == b"\xef\xbb\xbf" else 0)]
    if enc == "utf-16le":
        i = starts[0]
        while i + 1 < len(data):
            if data[i] == 0x0A and data[i + 1] == 0x00:
                starts.append(i + 2)
            i += 2
    elif enc == "utf-16be":
        i = starts[0]
        while i + 1 < len(data):
            if data[i] == 0x00 and data[i + 1] == 0x0A:
                starts.append(i + 2)
            i += 2
    else:
        pos = data.find(b"\n", starts[0])
        while pos >= 0:
            starts.append(pos + 1)
            pos = data.find(b"\n", pos + 1)
    return starts


def splice(data: bytes, pos: int, enc: str, add: str) -> bytes:
    payload = encode(add, enc)
    return data[:pos] + payload + data[pos:]


def _nl_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def place_link(value: str) -> str:
    """analyze.js placeLink 와 같은 판정(네이버 도메인만 허용)."""
    m = PLACE_TOKEN.search(str(value or ""))
    if not m:
        return ""
    token = m.group(0).rstrip("),;")
    if not re.match(r"^https?://", token, re.I):
        token = "https://" + token
    from urllib.parse import urlsplit

    try:
        u = urlsplit(token)
    except Exception:
        return ""
    host = (u.hostname or "").lower()
    if not re.match(r"^(?:naver\.me|(?:[\w-]+\.)*naver\.com)$", host):
        return ""
    if u.username or u.password:
        return ""
    return token


def _client_name(line: str) -> str:
    m = CLIENT_LINE.match(line)
    if not m:
        return ""
    raw = m.group(1)
    inner = re.match(r"^\(([^)]+)\)", raw)
    return (inner.group(1) if inner else raw).strip()


# ---------------------------------------------------------------- 읽기
def read_memo(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise MemoError("메모 파일을 찾지 못했습니다. 파일을 다시 연결해 주세요.")
    data = p.read_bytes()
    text, enc = decode(data)
    return {
        "path": str(p),
        "name": p.name,
        "folder": str(p.parent),
        "encoding": enc,
        "size": len(data),
        "mtime": p.stat().st_mtime,
        "text": text,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


# ---------------------------------------------------------------- 백업·검증
def backup_file(path: str | Path, tag: str = "memo") -> dict:
    p = Path(path)
    config.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{tag}-{stamp}-{p.stem}.txt"
    dst = config.BACKUPS / name
    n = 2
    while dst.exists():
        dst = config.BACKUPS / f"{tag}-{stamp}-{n}-{p.stem}.txt"
        n += 1
    shutil.copy2(p, dst)
    _prune_backups()
    return {"name": dst.name, "path": str(dst), "size": dst.stat().st_size}


def _prune_backups(keep: int = 200) -> None:
    try:
        items = sorted(config.BACKUPS.glob("memo-*.txt"), key=lambda f: f.stat().st_mtime, reverse=True)
        for old in items[keep:]:
            old.unlink(missing_ok=True)
    except Exception:
        pass


def list_backups(limit: int = 60) -> list[dict]:
    config.ensure_dirs()
    out = []
    for f in sorted(config.BACKUPS.glob("memo-*.txt"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        st = f.stat()
        out.append({
            "name": f.name,
            "size": st.st_size,
            "mtime": st.st_mtime,
            "when": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return out


def _verify(path: Path, expected: bytes) -> None:
    actual = path.read_bytes()
    if hashlib.sha256(actual).hexdigest() != hashlib.sha256(expected).hexdigest():
        raise MemoError("저장한 내용이 원본과 다릅니다. 파일을 다시 확인해 주세요.")


def write_memo(path: str | Path, data: bytes, *, expect: str = "") -> dict:
    """백업 → 원자적 교체 → 바이트 검증. 실패하면 백업으로 되돌린다."""
    p = Path(path)
    if expect:
        current = p.read_bytes()
        if hashlib.sha256(current).hexdigest() != expect:
            raise MemoError(
                "메모 파일이 앱을 보는 사이에 바뀌었습니다. 새로 고친 뒤 다시 시도해 주세요."
            )
    backup = backup_file(p)
    tmp = p.with_name(p.name + f".{os.getpid()}.pro.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, p)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        try:
            shutil.copy2(backup["path"], p)
        except Exception:
            pass
        raise MemoError(f"메모 파일에 저장하지 못했습니다. {type(e).__name__}: {e}") from e
    try:
        _verify(p, data)
    except Exception as e:
        try:
            shutil.copy2(backup["path"], p)
        except Exception:
            pass
        raise MemoError(f"저장 검증에 실패해 원래 내용으로 되돌렸습니다. ({e})") from e
    text, enc = decode(p.read_bytes())
    return {
        "path": str(p),
        "name": p.name,
        "encoding": enc,
        "size": p.stat().st_size,
        "mtime": p.stat().st_mtime,
        "sha256": hashlib.sha256(data).hexdigest(),
        "text": text,
        "backup": backup["name"],
    }


# ---------------------------------------------------------------- 쓰기(원본 앱과 동일 규칙)
def insert_log(data: bytes, client: dict, entry: str) -> bytes:
    """업체 블록의 끝에 기록 한 줄을 넣는다(원본 insertLog 와 같은 규칙)."""
    text, enc = decode(data)
    name = str(client.get("name") or "").strip()
    place = place_link(client.get("place") or client.get("id") or "")
    if not name:
        raise MemoError("업체명이 없습니다.")
    lines = re.split(r"\r?\n", text)
    hits: list[dict] = []
    block = None
    for i in range(len(lines) + 1):
        line = (lines[i] if i < len(lines) else "").strip()
        m = CLIENT_LINE.match(line)
        if i == len(lines) or m or ANNOUNCE_LINE.match(line):
            if block and block["name"] == name:
                block["end"] = i
                hits.append(block)
            block = {"start": i, "name": _client_name(line)} if m else None
    candidates = hits
    if place:
        candidates = []
        for b in hits:
            if any(place_link(x) == place for x in lines[b["start"]:b["end"]]):
                candidates.append(b)
    if not candidates:
        raise MemoError("원본 메모에서 이 업체를 찾지 못했습니다. 메모 연결을 확인해 주세요.")
    if len(candidates) > 1:
        raise MemoError("원본에 같은 이름의 업체가 여러 곳이라 어디에 기록할지 확정할 수 없습니다.")
    start, end = candidates[0]["start"], candidates[0]["end"]
    while end > start + 1 and re.match(r"^\s*(?:[xX×=*_-]{3,})?\s*$", lines[end - 1]):
        end -= 1
    if re.search(r"결정\s*업체\s*등록\s*$", entry.strip()):
        last_dec = None
        for ln in lines[start:end]:
            m_dec = re.search(r"결정\s*업체\s*(등록|해제)", ln)
            if m_dec:
                last_dec = m_dec.group(1)
        if last_dec == "등록":
            return data
    starts = line_starts(data, enc)
    pos = starts[end] if end < len(starts) else len(data)
    nl = _nl_of(text)
    add = (nl if end < len(lines) else "") + entry + nl
    new = splice(data, pos, enc, add)
    if len(new) <= len(data):
        raise MemoError("기록을 넣지 못했습니다. 원본 형식을 확인해 주세요.")
    return new


def _trailing_nl(raw: bytes, enc: str) -> bytes:
    if enc == "utf-16le":
        for nl in (b"\r\x00\n\x00", b"\n\x00"):
            if raw.endswith(nl):
                return nl
        return b""
    if enc == "utf-16be":
        for nl in (b"\x00\r\x00\n", b"\x00\n"):
            if raw.endswith(nl):
                return nl
        return b""
    for nl in (b"\r\n", b"\n"):
        if raw.endswith(nl):
            return nl
    return b""


def change_memo(data: bytes, client: dict, source_line: int, old_text: str, new_text: str | None) -> bytes:
    """원본의 해당 줄에서 기록 문장만 바꾼다(원본 changeMemo 와 같은 규칙).

    new_text 가 None 이고 최초 메모가 아니면 그 줄을 지운다.
    """
    text, enc = decode(data)
    lines = re.split(r"\r?\n", text)
    if source_line < 0 or source_line >= len(lines):
        raise MemoError("원본 메모 구조가 달라졌습니다. 새로 고친 뒤 다시 시도해 주세요.")
    if not old_text:
        raise MemoError("바꿀 기록 문장이 비어 있습니다.")
    line = lines[source_line]
    bare = CALENDAR_MARKER.sub("", line)
    start = bare.rfind(old_text)
    if start < 0:
        raise MemoError("원본에서 이 기록을 찾지 못했습니다. 새로 고친 뒤 다시 시도해 주세요.")
    starts = line_starts(data, enc)
    frm = starts[source_line]
    to = starts[source_line + 1] if source_line + 1 < len(starts) else len(data)
    if new_text is None:
        # 원본 changeMemo 와 같이 그 줄 자체를 지운다.
        return data[:frm] + data[to:]
    new_line = line[:start] + new_text + line[start + len(old_text):]
    add = encode(new_line, enc) + _trailing_nl(data[frm:to], enc)
    return data[:frm] + add + data[to:]


FIELD_LABELS = {
    "manager": "담당자(대표) 정보",
    "phone": "매장 연락처",
    "place": "플레이스 URL",
    "address": "업체 주소",
    "demographic": "연령 및 성별",
    "rate": "객실가격",
}
FIELD_ORDER = ["manager", "phone", "place", "address", "demographic", "rate"]


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _field_line_key(line: str) -> str:
    """'담당자(대표) 정보 : 김성호' → 'manager' (없으면 '')."""
    s = line.strip().lstrip("*▶▷•·- ").strip()
    for key, label in FIELD_LABELS.items():
        if s.startswith(label):
            return key
    if s.startswith("연령") and "성별" in s:
        return "demographic"
    return ""


def update_client(data: bytes, client: dict, fields: dict) -> bytes:
    """업체 블록의 항목 값을 바꾼다(없는 항목은 추가, 빈 값은 줄 삭제).

    다른 업체·기록 줄은 건드리지 않는다. 이름·담당자로 블록을 찾는다.
    """
    text, enc = decode(data)
    nl = "\r\n" if "\r\n" in text else "\n"
    trailing = text.endswith("\n")
    contents = re.split(r"\r?\n", text)
    if trailing and contents and contents[-1] == "":
        contents = contents[:-1]

    name = (client.get("name") or "").strip()
    manager = (client.get("manager") or "").strip()
    if not name:
        raise MemoError("어느 업체를 고칠지 알 수 없습니다.")

    candidates = [i for i, ln in enumerate(contents) if _client_name(ln) == name]
    if manager:
        match = [i for i in candidates if manager in "\n".join(contents[i:i + 14])]
        if match:
            candidates = match
    if not candidates:
        raise MemoError("원본 메모에서 이 업체를 찾지 못했습니다. 새로 고친 뒤 다시 시도해 주세요.")
    start = candidates[0]

    end = len(contents)
    for j in range(start + 1, len(contents)):
        ln = contents[j].strip()
        if CLIENT_LINE.match(ln) or ANNOUNCE_LINE.match(ln):
            end = j
            break

    block = contents[start:end]

    def set_line(line: str, key: str, value: str) -> str:
        label = FIELD_LABELS[key]
        stripped = line.lstrip()
        prefix = line[:len(line) - len(stripped)]
        prefix = prefix if prefix.strip() in ("*", "▶", "▷", "•", "·", "-") else ""
        return f"{prefix}{label} : {value}".rstrip()

    present = {}
    for i, ln in enumerate(block):
        k = _field_line_key(ln)
        if k and k not in present:
            present[k] = i

    new_block = list(block)
    for key in FIELD_ORDER:
        if key not in fields or key not in present:
            continue
        value = str(fields.get(key) or "").strip()
        idx = present[key]
        if not value:
            new_block[idx] = None
            continue
        if key == "place":
            link = place_link(value)
            if not link:
                raise MemoError("플레이스 링크는 네이버 주소(naver.me 등)만 넣을 수 있습니다.")
            value = link
        new_block[idx] = set_line(new_block[idx], key, value)
    cleaned = [ln for ln in new_block if ln is not None]

    for key in FIELD_ORDER:
        if key not in fields or key in present:
            continue
        value = str(fields.get(key) or "").strip()
        if not value:
            continue
        if key == "place":
            value = place_link(value)
            if not value:
                raise MemoError("플레이스 링크는 네이버 주소(naver.me 등)만 넣을 수 있습니다.")
        insert_at = 1
        for i, ln in enumerate(cleaned):
            k = _field_line_key(ln)
            if k and FIELD_ORDER.index(k) < FIELD_ORDER.index(key):
                insert_at = i + 1
        cleaned.insert(insert_at, set_line("", key, value))

    if fields.get("name") and fields["name"].strip() != name:
        cleaned[0] = re.sub(r"^(\*?\s*업체명(?:\s*\(상호\))?\s*[:：]\s*).*$",
                            lambda m: m.group(1) + fields["name"].strip(), cleaned[0])

    merged = contents[:start] + cleaned + contents[end:]
    out = nl.join(merged)
    if trailing:
        out += nl
    return encode(out, enc)


def append_client(data: bytes, raw: str) -> bytes:
    """원본 끝에 새 업체 블록을 붙인다(원본 appendClient 와 같은 규칙)."""
    text, enc = decode(data)
    if text.strip() and not _has_client(text):
        raise MemoError("선택한 파일에서 업체 양식을 확인할 수 없습니다. 연결 파일을 확인해 주세요.")
    nl = "\n" if ("\n" in text and "\r\n" not in text) else "\r\n"
    body = raw.strip().replace("\r\n", "\n").replace("\n", nl)
    add = ((nl + nl) if text.strip() else "") + body + nl
    return splice(data, len(data), enc, add)


def _has_client(text: str) -> bool:
    return any(CLIENT_LINE.match(line.strip()) for line in re.split(r"\r?\n", text))


def has_client(text: str) -> bool:
    return _has_client(text)


# ---------------------------------------------------------------- 기록 문구
def stamp_now(dt: datetime | None = None) -> str:
    d = dt or datetime.now()
    hour = d.hour
    return f"{'오전' if hour < 12 else '오후'} {hour % 12 or 12}:{d.minute:02d} {d:%Y-%m-%d}"


def build_entry(status: str = "", memo: str = "", calendar_day: str = "", dt: datetime | None = None) -> str:
    d = dt or datetime.now()
    body = " · ".join([part.strip() for part in (status, memo) if part and part.strip()])
    if not body:
        raise MemoError("기록할 내용이 없습니다.")
    body = re.sub(r"\s*[\r\n]+\s*", " ", body)
    marker = ""
    if calendar_day and calendar_day != f"{d:%Y-%m-%d}":
        marker = f" [통화 대상일 {calendar_day}]"
    return f"{stamp_now(d)} {body}{marker}"
