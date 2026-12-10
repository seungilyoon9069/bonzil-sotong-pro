"""한글(HWP 5.x) 계약서 양식에 값을 채워 넣는다. (표준 라이브러리만 사용)

사장님이 직접 등록한 회사 계약서(.hwp)를 그대로 두고, 안에 있는 값만 바꿔서
새 .hwp 파일을 만든다. 서식·로고·조항·표 모양은 원본 그대로 유지된다.

구조
- HWP 5.x 파일은 OLE2(복합 파일) 컨테이너 안에 BodyText/Section0 … 스트림을 담는다.
- 각 Section 스트림은 zlib(deflate, raw) 로 압축된 HWP5 레코드의 연속이다.
- 문단 글자는 HWPTAG_PARA_TEXT(0x43) 레코드에 UTF-16LE 로 들어 있고,
  앞의 HWPTAG_PARA_HEADER(0x42) 레코드가 글자 수(nChars)를 들고 있다.
- 값을 바꾸면 글자 수와 레코드 길이를 같이 고쳐 다시 압축하고,
  OLE2 컨테이너는 크기가 달라져도 되도록 직접 다시 쓴다(olefile 불필요).

주의
- 원본 파일은 절대 덮어쓰지 않는다. 부르는 쪽에서 다른 경로로 저장한다.
- 글자 수가 달라져도 표 칸 너비·줄바꿈은 한글이 열 때 다시 계산한다.
"""
from __future__ import annotations

import base64
import re
import struct
import zlib
from datetime import date
from pathlib import Path

__all__ = ["HwpError", "fill_hwp", "inspect", "slot_labels", "SLOTS", "defaults_for"]


class HwpError(ValueError):
    """한글 파일을 읽거나 채우지 못했을 때(잘못된 입력 → 서버가 400으로 응답)."""


# ══════════════════════════════════════════════════════════════
#  1. OLE2(CFB) 컨테이너 읽기 / 쓰기
# ══════════════════════════════════════════════════════════════
_FREE = 0xFFFFFFFF
_END = 0xFFFFFFFE
_FAT = 0xFFFFFFFD
_DIF = 0xFFFFFFFC
_MINI_CUTOFF = 4096
_MINI_SECTOR = 64
_SIG = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def _u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


class _Cfb:
    """OLE2 복합 파일을 읽고, 스트림 크기가 달라져도 다시 쓸 수 있게 한다."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 512 or data[:8] != _SIG:
            raise HwpError("한글 5.x(.hwp) 파일이 아닙니다.")
        self.data = data
        self.minor = struct.unpack_from("<H", data, 24)[0]
        self.major = struct.unpack_from("<H", data, 26)[0]
        if self.major == 3:
            self.ss = 512
        elif self.major == 4:
            self.ss = 4096
        else:
            raise HwpError("지원하지 않는 OLE2 형식입니다.")
        if struct.unpack_from("<H", data, 28)[0] != 0xFFFE:
            raise HwpError("OLE2 바이트 순서가 올바르지 않습니다.")
        self.n_fat = _u32(data, 44)
        self.dir_start = _u32(data, 48)
        self.trans = _u32(data, 52)
        self.mini_start = _u32(data, 60)
        self.n_mini = _u32(data, 64)
        self.difat_start = _u32(data, 68)
        self.n_difat = _u32(data, 72)
        self._load_fat()
        self._load_dir()
        self._load_mini()

    # ------------------------------------------------ 저수준
    def _sector(self, n: int) -> bytes:
        off = (n + 1) * self.ss
        return self.data[off:off + self.ss]

    def _chain(self, start: int) -> list[int]:
        out: list[int] = []
        seen = set()
        n = start
        while n not in (_END, _FREE) and n < len(self.fat) and n not in seen:
            seen.add(n)
            out.append(n)
            n = self.fat[n]
        return out

    def _load_fat(self) -> None:
        difat = [_u32(self.data, 76 + i * 4) for i in range(109)]
        nxt, guard = self.difat_start, 0
        per = self.ss // 4
        while nxt not in (_END, _FREE) and guard < 1024:
            buf = self._sector(nxt)
            for i in range(per - 1):
                difat.append(_u32(buf, i * 4))
            nxt = _u32(buf, (per - 1) * 4)
            guard += 1
        fat: list[int] = []
        for sec in difat:
            if sec in (_END, _FREE) or sec >= 0xFFFFFFFA:
                continue
            buf = self._sector(sec)
            for i in range(per):
                fat.append(_u32(buf, i * 4))
        self.fat = fat

    def _read_fat_stream(self, start: int, size: int) -> bytes:
        parts = [self._sector(n) for n in self._chain(start)]
        return b"".join(parts)[:size]

    def _load_dir(self) -> None:
        self.dir_bytes = self._read_fat_stream(self.dir_start, 1 << 40)
        count = len(self.dir_bytes) // 128
        self.entries: list[dict] = []
        for i in range(count):
            raw = self.dir_bytes[i * 128:(i + 1) * 128]
            name_len = struct.unpack_from("<H", raw, 64)[0]
            name = ""
            if 2 <= name_len <= 64:
                name = raw[:name_len - 2].decode("utf-16-le", "replace")
            self.entries.append({
                "raw": raw,
                "name": name,
                "type": raw[66],
                "left": _u32(raw, 68),
                "right": _u32(raw, 72),
                "child": _u32(raw, 76),
                "start": _u32(raw, 116),
                "size": _u32(raw, 120),
            })

    def _load_mini(self) -> None:
        self.mini_fat: list[int] = []
        if self.n_mini and self.mini_start not in (_END, _FREE):
            raw = self._read_fat_stream(self.mini_start, self.n_mini * self.ss)
            for i in range(len(raw) // 4):
                self.mini_fat.append(_u32(raw, i * 4))
        # 루트 엔트리의 스트림 = 미니 스트림 저장소
        root = self.entries[0]
        self.mini_data = b""
        if root["size"] and root["start"] not in (_END, _FREE):
            self.mini_data = self._read_fat_stream(root["start"], root["size"])

    def _mini_chain(self, start: int) -> list[int]:
        out, seen = [], set()
        n = start
        while n not in (_END, _FREE) and n < len(self.mini_fat) and n not in seen:
            seen.add(n)
            out.append(n)
            n = self.mini_fat[n]
        return out

    # ------------------------------------------------ 스트림
    def paths(self) -> dict[tuple[str, ...], int]:
        """전체 경로 → 디렉터리 엔트리 번호."""
        out: dict[tuple[str, ...], int] = {}
        seen: set[int] = set()

        def walk(node: int, prefix: tuple[str, ...]) -> None:
            stack = [node]
            while stack:
                i = stack.pop()
                if i in (_FREE, _END, 0xFFFFFFFF) or i >= len(self.entries) or i in seen:
                    continue
                seen.add(i)
                ent = self.entries[i]
                if not ent["name"]:
                    continue
                path = prefix + (ent["name"],)
                out[path] = i
                if ent["child"] not in (_FREE, _END, 0xFFFFFFFF):
                    walk(ent["child"], path if ent["type"] == 1 else prefix)
                for sib in (ent["left"], ent["right"]):
                    if sib not in (_FREE, _END, 0xFFFFFFFF):
                        stack.append(sib)

        if self.entries and self.entries[0]["child"] not in (_FREE, _END, 0xFFFFFFFF):
            walk(self.entries[0]["child"], ())
        return out

    def read(self, *path: str) -> bytes:
        table = self.paths()
        want = tuple(path)
        idx = table.get(want)
        if idx is None:
            for k, v in table.items():
                if len(k) == len(want) and all(a.lower() == b.lower() for a, b in zip(k, want)):
                    idx = v
                    break
        if idx is None:
            raise HwpError(f"파일 안에서 {chr(47).join(path)} 를 찾지 못했습니다.")
        ent = self.entries[idx]
        if ent["type"] != 2:
            raise HwpError("스트림이 아닙니다.")
        if ent["size"] < _MINI_CUTOFF:
            chunks = [self.mini_data[n * _MINI_SECTOR:(n + 1) * _MINI_SECTOR]
                      for n in self._mini_chain(ent["start"])]
            return b"".join(chunks)[:ent["size"]]
        return self._read_fat_stream(ent["start"], ent["size"])

    def has(self, *path: str) -> bool:
        try:
            self.read(*path)
            return True
        except HwpError:
            return False

    # ------------------------------------------------ 쓰기
    def write(self, changed: dict[tuple[str, ...], bytes]) -> bytes:
        """바뀐 스트림만 갈아 끼운 새 OLE2 파일 바이트를 만든다."""
        table = self.paths()
        lowered = {tuple(p.lower() for p in k): v for k, v in table.items()}
        payload: dict[int, bytes] = {}
        for path, data in changed.items():
            idx = table.get(tuple(path))
            if idx is None:
                idx = lowered.get(tuple(p.lower() for p in path))
            if idx is None:
                continue
            payload[idx] = data

        ss = self.ss
        # 1) 미니 스트림(<4096)과 큰 스트림 나누기 — 원본 순서를 지킨다.
        chunks: list[tuple[int, bytes]] = []
        for i, ent in enumerate(self.entries):
            if ent["type"] != 2:
                continue
            data = payload.get(i)
            if data is None:
                data = self.read(*self._path_of(i, table))
            chunks.append((i, data))

        mini_data = bytearray()
        mini_fat: list[int] = []
        start_of: dict[int, int] = {}
        size_of: dict[int, int] = {}
        big: list[tuple[int, bytes]] = []
        for i, data in chunks:
            size_of[i] = len(data)
            if len(data) == 0:
                start_of[i] = _END
                continue
            if len(data) >= _MINI_CUTOFF:
                big.append((i, data))
                continue
            first = len(mini_data) // _MINI_SECTOR
            n = (len(data) + _MINI_SECTOR - 1) // _MINI_SECTOR
            for k in range(n):
                mini_fat.append(first + k + 1 if k + 1 < n else _END)
            mini_data += data
            mini_data += b"\x00" * (n * _MINI_SECTOR - len(data))
            start_of[i] = first

        dir_bytes = bytearray()
        big_idx = {i for i, _ in big}
        for i, ent in enumerate(self.entries):
            raw = bytearray(ent["raw"])
            if i in size_of and i not in big_idx:
                struct.pack_into("<I", raw, 116, start_of[i] & 0xFFFFFFFF)
                struct.pack_into("<I", raw, 120, size_of[i] & 0xFFFFFFFF)
                struct.pack_into("<I", raw, 124, 0)
            dir_bytes += raw
        while len(dir_bytes) % ss:
            dir_bytes += b"\x00"

        def pad(b: bytes) -> bytes:
            return b + b"\x00" * ((ss - len(b) % ss) % ss)

        dir_sectors = len(dir_bytes) // ss
        minifat_bytes = pad(b"".join(struct.pack("<I", v) for v in mini_fat)) if mini_fat else b""
        minifat_sectors = len(minifat_bytes) // ss
        mini_padded = pad(bytes(mini_data))
        bigs = [(i, pad(d)) for i, d in big]
        data_sectors = dir_sectors + minifat_sectors + len(mini_padded) // ss + sum(len(d) // ss for _, d in bigs)

        f = 1
        while True:
            total = f + data_sectors
            need = (total * 4 + ss - 1) // ss
            if need <= f:
                break
            f = need
        if f > 109:
            raise HwpError("파일이 너무 커서 저장할 수 없습니다(희귀한 경우).")

        fat = [_FREE] * (f * ss // 4)
        for i in range(f):
            fat[i] = _FAT

        pos = f
        dir_start = pos
        pos += dir_sectors
        minifat_start = _END if not minifat_sectors else pos
        pos += minifat_sectors
        mini_start = _END
        if minifat_sectors and mini_padded:
            mini_start = pos
        if mini_padded:
            for k in range(len(mini_padded) // ss):
                fat[pos + k] = pos + k + 1 if k + 1 < len(mini_padded) // ss else _END
            pos += len(mini_padded) // ss
        big_starts: dict[int, int] = {}
        for i, d in bigs:
            n = len(d) // ss
            big_starts[i] = pos
            for k in range(n):
                fat[pos + k] = pos + k + 1 if k + 1 < n else _END
            pos += n
        for k in range(dir_sectors):
            fat[dir_start + k] = dir_start + k + 1 if k + 1 < dir_sectors else _END
        for k in range(minifat_sectors):
            fat[minifat_start + k] = minifat_start + k + 1 if k + 1 < minifat_sectors else _END

        # 2) 디렉터리: 큰 스트림/미니 저장소의 시작 섹터와 크기를 다시 적는다.
        for i, start in big_starts.items():
            struct.pack_into("<I", dir_bytes, i * 128 + 116, start & 0xFFFFFFFF)
            struct.pack_into("<I", dir_bytes, i * 128 + 120, size_of[i] & 0xFFFFFFFF)
            struct.pack_into("<I", dir_bytes, i * 128 + 124, 0)
        # 루트 엔트리 = 미니 스트림 저장소
        struct.pack_into("<I", dir_bytes, 116, mini_start)
        struct.pack_into("<I", dir_bytes, 120, len(mini_data))
        struct.pack_into("<I", dir_bytes, 124, 0)

        # 3) 헤더 + 섹터 쓰기 (남는 섹터는 0으로 채운다)
        total_sectors = max(pos, dir_start + dir_sectors)
        fat_padded = b"".join(struct.pack("<I", v) for v in fat)
        fat_padded += b"\xff" * (f * ss - len(fat_padded))

        out = bytearray(512 + total_sectors * ss)
        hdr = bytearray(self.data[:512])
        struct.pack_into("<H", hdr, 24, self.minor or 0x003E)
        struct.pack_into("<H", hdr, 26, self.major)
        struct.pack_into("<H", hdr, 28, 0xFFFE)
        struct.pack_into("<H", hdr, 30, 9 if ss == 512 else 12)
        struct.pack_into("<H", hdr, 32, 6)
        struct.pack_into("<I", hdr, 40, dir_sectors if self.major == 4 else 0)
        struct.pack_into("<I", hdr, 44, f)
        struct.pack_into("<I", hdr, 48, dir_start)
        struct.pack_into("<I", hdr, 52, self.trans)
        struct.pack_into("<I", hdr, 56, _MINI_CUTOFF)
        struct.pack_into("<I", hdr, 60, minifat_start)
        struct.pack_into("<I", hdr, 64, minifat_sectors)
        struct.pack_into("<I", hdr, 68, _END)       # DIFAT 섹터 없음 (FAT ≤ 109)
        struct.pack_into("<I", hdr, 72, 0)
        for k in range(109):
            struct.pack_into("<I", hdr, 76 + k * 4, k if k < f else _FREE)
        out[0:512] = hdr

        def put(start: int, blob: bytes) -> None:
            off = (start + 1) * ss
            out[off:off + len(blob)] = blob

        put(0, fat_padded)
        put(dir_start, bytes(dir_bytes))
        if minifat_sectors:
            put(minifat_start, minifat_bytes)
        if mini_padded:
            put(mini_start, mini_padded)
        for i, d in bigs:
            put(big_starts[i], d)
        return bytes(out)

    def _path_of(self, idx: int, table: dict[tuple[str, ...], int] | None = None) -> tuple[str, ...]:
        table = table or self.paths()
        for p, i in table.items():
            if i == idx:
                return p
        raise HwpError("스트림 경로를 찾지 못했습니다.")


# ══════════════════════════════════════════════════════════════
#  2. HWP5 레코드
# ══════════════════════════════════════════════════════════════
# 미리보기 그림(PrvImage)은 다른 업체 이름이 찍힌 채로 남기지 않는다 — 1×1 흰 GIF
_BLANK_GIF = base64.b64decode("R0lGODlhAQABAIAAAP///////yH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==")

_TAG_PARA_HEADER = 0x42
_TAG_PARA_TEXT = 0x43
_TAG_PARA_CHAR_SHAPE = 0x44
_TAG_PARA_LINE_SEG = 0x45
_TAG_CTRL_HEADER = 0x47
_TAG_LIST_HEADER = 0x48


def _parse_records(raw: bytes) -> list[dict]:
    recs: list[dict] = []
    off, n = 0, len(raw)
    while off + 4 <= n:
        head = struct.unpack_from("<I", raw, off)[0]
        tag = head & 0x3FF
        level = (head >> 10) & 0x3FF
        size = (head >> 20) & 0xFFF
        off += 4
        if size == 0xFFF:
            if off + 4 > n:
                break
            size = struct.unpack_from("<I", raw, off)[0]
            off += 4
        if off + size > n:
            break
        recs.append({"tag": tag, "level": level, "payload": raw[off:off + size]})
        off += size
    return recs


def _build_records(recs: list[dict]) -> bytes:
    parts: list[bytes] = []
    for r in recs:
        size = len(r["payload"])
        head = r["tag"] | (r["level"] << 10)
        if size >= 0xFFF:
            parts.append(struct.pack("<II", head | (0xFFF << 20), size))
        else:
            parts.append(struct.pack("<I", head | (size << 20)))
        parts.append(r["payload"])
    return b"".join(parts)


class _Para:
    __slots__ = ("ph", "text", "level", "cell", "text_idx")

    def __init__(self, ph: int, text: str, level: int, cell: bool, text_idx: int | None):
        self.ph = ph
        self.text = text
        self.level = level
        self.cell = cell
        self.text_idx = text_idx

    def plain(self) -> str:
        """표시용 글자만 (제어문자 제거, 앞뒤 공백 제거)."""
        return "".join(ch for ch in self.text if ch >= " " or ch == "\t").strip()


def _paragraphs(recs: list[dict]) -> list[_Para]:
    out: list[_Para] = []
    for i, r in enumerate(recs):
        if r["tag"] != _TAG_PARA_HEADER:
            continue
        text, text_idx = "", None
        j = i + 1
        while j < len(recs) and recs[j]["tag"] != _TAG_PARA_HEADER:
            if recs[j]["tag"] == _TAG_PARA_TEXT and text_idx is None:
                text_idx = j
                try:
                    text = recs[j]["payload"].decode("utf-16-le", "replace")
                except Exception:
                    text = ""
            j += 1
        prev = [recs[k]["tag"] for k in range(max(0, i - 3), i)]
        out.append(_Para(i, text, r["level"], _TAG_LIST_HEADER in prev, text_idx))
    return out


def _set_text(recs: list[dict], paras: list[_Para], para: _Para, value: str) -> None:
    """문단 글자를 바꾸고 글자 수(nChars)를 맞춘다. 글자 모양·줄 정보는 그대로 둔다."""
    value = str(value).replace("\r", " ").replace("\n", " ").replace("\x00", "")
    ph = recs[para.ph]
    buf = bytearray(ph["payload"])
    old = struct.unpack_from("<I", buf, 0)[0]
    flag = old & 0x80000000
    struct.pack_into("<I", buf, 0, flag | (len(value) + 1))
    ph["payload"] = bytes(buf)
    payload = (value + "\r").encode("utf-16-le")
    if para.text_idx is not None:
        recs[para.text_idx]["payload"] = payload
    else:
        # 빈 칸은 PARA_TEXT 레코드가 없다 → 문단 머리 바로 뒤에 끼워 넣고 뒤 인덱스를 밀어 준다.
        recs.insert(para.ph + 1, {"tag": _TAG_PARA_TEXT, "level": ph["level"] + 1, "payload": payload})
        for p in paras:
            if p.ph > para.ph:
                p.ph += 1
            if p.text_idx is not None and p.text_idx > para.ph:
                p.text_idx += 1
        para.text_idx = para.ph + 1
    para.text = value + "\r"


# ══════════════════════════════════════════════════════════════
#  3. 계약서 채우기
# ══════════════════════════════════════════════════════════════
SLOTS = ("1", "3", "6", "12", "renew3")
SLOT_LABELS = {
    "1": "1개월",
    "3": "3개월",
    "6": "6개월",
    "12": "12개월",
    "renew3": "재계약 3개월",
}
_SLOT_ALIASES = {
    "1": "1", "1m": "1", "1개월": "1",
    "3": "3", "3m": "3", "3개월": "3",
    "6": "6", "6m": "6", "6개월": "6",
    "12": "12", "12m": "12", "12개월": "12",
    "renew3": "renew3", "renew": "renew3", "재계약": "renew3", "재계약3": "renew3",
    "재계약 3개월": "renew3", "재계약3개월": "renew3",
}
DEFAULT_AMOUNTS = {"1": 264000, "3": 792000, "6": 1584000, "12": 2376000, "renew3": 792000}
DEFAULT_MONTHS = {"1": 1, "3": 3, "6": 6, "12": 12, "renew3": 3}


def slot_labels() -> list[dict]:
    """화면에 보여 줄 기간 목록."""
    return [{"slot": s, "label": SLOT_LABELS[s], "amount": DEFAULT_AMOUNTS[s],
             "months": DEFAULT_MONTHS[s]} for s in SLOTS]


def norm_slot(slot: str) -> str:
    key = str(slot or "").strip().lower().replace(" ", "")
    if key in _SLOT_ALIASES:
        return _SLOT_ALIASES[key]
    for s in SLOTS:
        if key == s.lower():
            return s
    raise HwpError(f"알 수 없는 계약 기간입니다: {slot}")


def defaults_for(slot: str) -> dict:
    s = norm_slot(slot)
    return {"slot": s, "label": SLOT_LABELS[s], "amount": DEFAULT_AMOUNTS[s], "months": DEFAULT_MONTHS[s]}


def _won(n: int) -> str:
    return f"{int(n):,}"


def _dot(d: date | None) -> str:
    return f"{d.year:04d}.{d.month:02d}.{d.day:02d}" if d else ""


def _keep_tail(old: str, new_core: str) -> str:
    """원본 양식의 꼬리말(' (VAT 포함)', ' (3개월 표기)')을 살린다."""
    if not new_core:
        return ""
    m = re.search(r"\s*(\([^()]{0,40}\))\s*$", old or "")
    return new_core + ((" " + m.group(1).strip()) if m else "")


def _as_date(text: str) -> date | None:
    if not text:
        return None
    if isinstance(text, date):
        return text
    t = str(text).strip()[:10]
    try:
        y, m, d = t.split("-")
        return date(int(y), int(m), int(d))
    except Exception:
        return None


def _value_date(d: date) -> str:
    return f"{d.year}년   {d.month:02d}월   {d.day:02d}일"


_DATE_RE = re.compile(r"^\s*(\d{4})\s*년\s+(\d{1,2})\s*월\s+(\d{1,2})\s*일\s*$")


def _next_cell(paras: list[_Para], start: int, limit: int = 200) -> int | None:
    for k in range(start + 1, min(start + limit, len(paras))):
        if paras[k].cell:
            return k
    return None


def _find_cell(paras: list[_Para], label: str, start: int = 0, limit: int = 400) -> int | None:
    for k in range(start, min(start + limit, len(paras))):
        if paras[k].cell and paras[k].plain() == label:
            return k
    return None


def _apply_field(recs: list[dict], paras: list[_Para], label: str, value: str,
                 start: int, log: dict, field: str) -> int:
    """'상호' 같은 이름표 칸을 찾아 바로 다음 칸(값)에 value 를 넣는다."""
    li = _find_cell(paras, label, start)
    if li is None:
        return start
    vi = _next_cell(paras, li)
    if vi is None:
        return li
    old = paras[vi].text.rstrip("\r")
    merged = _keep_tail(old, value) if field in ("period", "amount") else value
    if merged != old:
        _set_text(recs, paras, paras[vi], merged)
        log[field] = {"before": old, "after": merged, "label": label}
    return vi


def _sign_anchor(labels: list[str]) -> int | None:
    """서명란의 '광고주 (갑)' 위치 — 본문 머리 표에도 같은 글자가 있어 마지막 것을 쓴다."""
    found = None
    for k, t in enumerate(labels):
        compact = t.replace(" ", "")
        if compact in ("광고주(갑)", "광고주[갑]"):
            found = k
        elif compact == "광고주":
            nxt = labels[k + 1].replace(" ", "") if k + 1 < len(labels) else ""
            if nxt in ("(갑)", "[갑]"):
                found = k
    return found


def _is_own_sign_cell(text: str, own: str) -> bool:
    """서명란 왼쪽 (을) 우리 회사 칸인지 — 건드리지 않는다."""
    t = (text or "").replace(" ", "")
    if own and own.replace(" ", "") in t:
        return True
    return ("본질" in t) or ("법인등록번호" in t) or ("사업자등록" in t)


def _fill_sign_company(recs: list[dict], paras: list[_Para], labels: list[str],
                       data: dict, log: dict) -> None:
    """마지막 서명란 '광고주 (갑)' 아래 '업체명' 칸에 업체명을 넣는다.

    양식은 [광고사 (을) | 광고주 (갑)] / [업체명 | ㈜본질을더하다 | 업체명 | (빈칸)] /
    [대표자 | (서명 또는 날인)] 순서라, (을) 쪽 '업체명'을 건너뛰고
    '대표자' 이름표 바로 앞의 '업체명'을 (갑) 칸으로 본다.
    """
    company = str(data.get("company") or "")
    if not company:
        return
    anchor = _sign_anchor(labels)
    if anchor is None:
        return
    own = str(data.get("own_company") or "")

    target = None
    rep_idx = next((k for k in range(anchor + 1, len(paras))
                    if paras[k].cell and paras[k].plain() == "대표자"), None)
    if rep_idx is not None:
        for k in range(rep_idx - 1, anchor, -1):
            if paras[k].cell and paras[k].plain() == "업체명":
                vi = _next_cell(paras, k)
                if vi is None or not _is_own_sign_cell(paras[vi].plain(), own):
                    target = k
                break
    if target is None:      # 다른 모양의 양식 — (을) 칸만 피해서 첫 '업체명'을 쓴다.
        for k in range(anchor + 1, len(paras)):
            if not (paras[k].cell and paras[k].plain() == "업체명"):
                continue
            vi = _next_cell(paras, k)
            if vi is None or not _is_own_sign_cell(paras[vi].plain(), own):
                target = k
                break
    if target is None:
        return
    vi = _next_cell(paras, target)
    if vi is None:
        return
    old = paras[vi].text.rstrip("\r")
    if old == company:
        return
    _set_text(recs, paras, paras[vi], company)
    log["sign_company"] = {"before": old, "after": company, "label": "업체명"}


def _fill_section(raw: bytes, data: dict, log: dict) -> bytes:
    recs = _parse_records(raw)
    paras = _paragraphs(recs)
    if not paras:
        return raw

    labels = paras and [p.plain() for p in paras] or []
    anchor = next((k for k, t in enumerate(labels) if t == "광고주"), None)
    if anchor is None:
        anchor = next((k for k, t in enumerate(labels) if t.startswith("광고주")), None)
    if anchor is None:
        return raw

    # 칸은 무조건 덮어쓴다 — 양식에 남아 있는 다른 업체 값이 새 계약서에 따라오지 않게.
    pos = anchor
    plan = [("company", "상호"), ("rep", "대표자"), ("address", "주소"), ("phone", "전화번호(매장)")]
    for field, label in plan:
        pos = _apply_field(recs, paras, label, str(data.get(field) or ""), pos, log, field)

    # 계약 기간 · 대금 · 결제일 — 같은 표 아래쪽
    tail = [("period", "계약 기간"), ("amount", "총 광고 대금"), ("pay_date", "대금 결제일")]
    pos2 = anchor
    for field, label in tail:
        li = _find_cell(paras, label, pos2)
        if li is None:
            continue
        vi = _next_cell(paras, li)
        if vi is None:
            continue
        old = paras[vi].text.rstrip("\r")
        merged = _keep_tail(old, str(data.get(field) or ""))
        if merged != old:
            _set_text(recs, paras, paras[vi], merged)
            log[field] = {"before": old, "after": merged, "label": label}
        pos2 = vi

    # 서명란('광고사 (을)' / '광고주 (갑)')은 양식 원본 그대로 두고,
    # '광고주 (갑)' 아래 '업체명' 칸만 채운다. (대표자 칸의 '(서명 또는 날인)'은 그대로)
    _fill_sign_company(recs, paras, labels, data, log)

    # 서명일 — '2026년   01월   00일' 모양 문단
    sign = _as_date(data.get("sign_date"))
    if sign:
        for p in paras:
            m = _DATE_RE.match(p.text.rstrip("\r"))
            if not m:
                continue
            t = p.text.rstrip("\r")
            new = (t[:m.start(1)] + f"{sign.year:04d}" + t[m.end(1):m.start(2)]
                   + f"{sign.month:02d}" + t[m.end(2):m.start(3)] + f"{sign.day:02d}" + t[m.end(3):])
            if new != t:
                _set_text(recs, paras, p, new)
                log["sign_date"] = {"before": t, "after": new, "label": ""}
            break

    return _build_records(recs)


def _fill_prvtext(raw: bytes, log: dict) -> bytes:
    """미리보기 텍스트(PrvText)도 같은 값으로 바꾼다 — 탐색기 미리보기에 옛 이름이 남지 않게."""
    try:
        text = raw.decode("utf-16-le")
    except Exception:
        return raw
    for info in log.values():
        label = str(info.get("label") or "")
        old, new = str(info.get("before") or ""), str(info.get("after") or "")
        if not new or old == new:
            continue
        if label:
            # "<상호><값>" 모양이라 이름표를 붙여 정확히 그 칸만 바꾼다.
            if old:
                text = text.replace(f"<{label}><{old}>", f"<{label}><{new}>")
            else:
                text = text.replace(f"<{label}><>", f"<{label}><{new}>")
        elif old and old in text:
            text = text.replace(old, new)
    return text.encode("utf-16-le")


def _section_names(cfb: _Cfb) -> list[tuple[str, ...]]:
    return [p for p in cfb.paths() if len(p) == 2 and p[0] == "BodyText" and p[1].startswith("Section")]


def inspect(path: str | Path) -> dict:
    """등록한 .hwp 양식이 이 프로그램으로 채울 수 있는 모양인지 확인한다."""
    p = Path(path)
    if not p.is_file():
        raise HwpError("양식 파일이 없습니다.")
    return inspect_bytes(p.read_bytes())


def _guard(fn, *args, **kwargs):
    """깨진 파일이 서버 오류(500)로 새지 않게 — 모두 HwpError 로 바꾼다."""
    try:
        return fn(*args, **kwargs)
    except HwpError:
        raise
    except Exception as exc:  # 구조가 깨진 한글 파일
        raise HwpError("한글 파일 구조를 읽지 못했습니다. 한글에서 열어 '다른 이름으로 저장'한 뒤 다시 등록해 주세요.") from exc


def inspect_bytes(data: bytes) -> dict:
    """양식 바이트를 바로 검사한다(저장 전 확인용)."""
    return _guard(_inspect_bytes, data)


def _inspect_bytes(data: bytes) -> dict:
    if data[:4] == b"PK\x03\x04":
        raise HwpError("한글 2014 이후 .hwpx 말고 한글 .hwp(HWP 5.x) 양식을 등록해 주세요.")
    cfb = _Cfb(data)
    fh = cfb.read("FileHeader")
    if not fh.startswith(b"HWP Document File"):
        raise HwpError("한글 문서 파일이 아닙니다.")
    flags = _u32(fh + b"\x00" * 4, 36) if len(fh) >= 40 else 0
    if flags & 0x02:
        raise HwpError("암호가 걸린 문서입니다. 한글에서 암호를 풀고 다시 저장한 뒤 등록해 주세요.")
    if flags & 0x04:
        raise HwpError("배포용(읽기 전용) 문서입니다. 한글에서 '배포용 해제' 후 다시 저장해 주세요.")
    found: list[str] = []
    for sec in _section_names(cfb):
        try:
            raw = cfb.read(*sec)
            if flags & 0x01:
                raw = zlib.decompress(raw, -15)
        except Exception:
            continue
        labels = [x.plain() for x in _paragraphs(_parse_records(raw))]
        for want in ("광고주", "상호", "대표자", "주소", "전화번호(매장)",
                     "계약 기간", "총 광고 대금", "대금 결제일"):
            if want in labels and want not in found:
                found.append(want)
    need = ["상호", "대표자", "주소", "전화번호(매장)", "계약 기간", "총 광고 대금", "대금 결제일"]
    missing = [x for x in need if x not in found]
    return {"ok": True, "pages": len(_section_names(cfb)), "found": found, "missing": missing,
            "fillable": not missing, "title": ""}


def fill_hwp(template_path: str | Path, out_path: str | Path, values: dict) -> dict:
    """등록한 .hwp 양식에 값을 채워 out_path 로 저장한다.

    values 키: company, rep, address, phone, period, amount, pay_date, sign_date
    (period/amount 는 화면에서 만든 문자열, sign_date 는 'YYYY-MM-DD')
    """
    return _guard(_fill_hwp, template_path, out_path, values)


def _fill_hwp(template_path: str | Path, out_path: str | Path, values: dict) -> dict:
    tpl = Path(template_path)
    out = Path(out_path)
    if not tpl.is_file():
        raise HwpError("등록된 회사 양식(.hwp)을 찾지 못했습니다.")
    data = tpl.read_bytes()
    if data[:4] == b"PK\x03\x04":
        raise HwpError("한글 2014 이후 .hwpx 말고 한글 .hwp(HWP 5.x) 양식을 등록해 주세요.")
    cfb = _Cfb(data)
    fh = cfb.read("FileHeader")
    if not fh.startswith(b"HWP Document File"):
        raise HwpError("한글 문서 파일이 아닙니다.")
    flags = _u32(fh + b"\x00" * 4, 36) if len(fh) >= 40 else 0
    if flags & 0x02:
        raise HwpError("암호가 걸린 문서입니다. 암호를 풀고 다시 저장한 뒤 등록해 주세요.")
    if flags & 0x04:
        raise HwpError("배포용 문서입니다. '배포용 해제' 후 다시 저장한 뒤 등록해 주세요.")

    log: dict = {}
    changed: dict[tuple[str, ...], bytes] = {}
    for sec in _section_names(cfb):
        raw = cfb.read(*sec)
        if flags & 0x01:
            try:
                plain = zlib.decompress(raw, -15)
            except zlib.error as exc:
                raise HwpError("문서 본문을 읽지 못했습니다.") from exc
        else:
            plain = raw
        filled = _fill_section(plain, values, log)
        if filled == plain:
            continue
        if flags & 0x01:
            comp = zlib.compressobj(9, zlib.DEFLATED, -15)
            filled = comp.compress(filled) + comp.flush()
        changed[sec] = filled

    if not log:
        raise HwpError("양식에서 값을 넣을 칸을 찾지 못했습니다. '상호·대표자·주소' 칸이 있는 계약서인지 확인해 주세요.")

    if cfb.has("PrvText"):
        try:
            changed[("PrvText",)] = _fill_prvtext(cfb.read("PrvText"), log)
        except Exception:
            pass
    if cfb.has("PrvImage"):
        changed[("PrvImage",)] = _BLANK_GIF

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(cfb.write(changed))
    return {"ok": True, "path": str(out), "fields": log}


# ══════════════════════════════════════════════════════════════
#  4. 개발용 실행 (python -m app.hwp_fill ...)
# ══════════════════════════════════════════════════════════════
def _main(argv: list[str] | None = None) -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="HWP 계약서 양식 채우기 시험")
    ap.add_argument("template")
    ap.add_argument("out")
    ap.add_argument("--company", default="테스트펜션")
    ap.add_argument("--rep", default="홍길동")
    ap.add_argument("--address", default="강원 홍천군 서면 마곡길 12")
    ap.add_argument("--phone", default="0507-1234-5678")
    ap.add_argument("--period", default="2026.12.04 ~ 2027.06.03")
    ap.add_argument("--amount", default="1,584,000원")
    ap.add_argument("--pay-date", default="2026.12.04")
    ap.add_argument("--sign-date", default=date.today().isoformat())
    ap.add_argument("--inspect", action="store_true")
    a = ap.parse_args(argv)
    if a.inspect:
        print(json.dumps(inspect(a.template), ensure_ascii=False, indent=1))
        return 0
    res = fill_hwp(a.template, a.out, {
        "company": a.company, "rep": a.rep, "address": a.address, "phone": a.phone,
        "period": a.period, "amount": a.amount, "pay_date": a.pay_date, "sign_date": a.sign_date,
    })
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
