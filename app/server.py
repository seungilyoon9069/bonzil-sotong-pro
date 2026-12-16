"""소통달력 PRO 로컬 서버 (127.0.0.1:3458).

표준 라이브러리 http.server 만 쓴다. 외부에 열지 않고 이 PC 안에서만 접속된다.
- web/ 의 SPA 와 API 를 같은 오리진에서 서빙한다(CORS 불필요).
- 원본 메모(.txt) 읽기·쓰기, 짱구비서, 진단 리포트, 카톡 발송을 모두 이 서버가 중계한다.
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import threading
import time
import traceback
import urllib.parse
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import briefing, clients as client_parser, config, contract, diag, kakao, live, llm, memo, place_setup, rank_tracker, reply, scratchpad, studio, updater, weekly_check
from .util import now

PORT_DEFAULT = 3458
MAX_BODY = 40 * 1024 * 1024
SERVER_STATE = config.DATA / "server.json"
SHUTDOWN = threading.Event()


def _json_safe(obj):
    try:
        return json.loads(json.dumps(obj, ensure_ascii=False, default=str))
    except Exception:
        return obj


def memo_session() -> dict:
    """현재 연결된 메모 상태(내용은 요청 시에만 읽는다)."""
    path = config.get("MEMO_PATH").strip() or config.read_state().get("memo_path", "")
    if not path:
        return {"connected": False}
    p = Path(path)
    if not p.exists():
        return {"connected": False, "lost": True, "path": path, "name": p.name,
                "error": "메모 파일을 찾지 못했습니다. 파일을 옮겼다면 다시 연결해 주세요."}
    st = p.stat()
    try:
        with p.open("rb") as f:
            head = f.read(4096)
    except Exception:
        head = b""
    return {"connected": True, "path": str(p), "name": p.name, "folder": str(p.parent),
            "size": st.st_size, "mtime": st.st_mtime,
            "encoding": memo.detect_encoding(head)}


def connect_memo(path: str) -> dict:
    p = Path(path.strip().strip('"'))
    if not p.exists() or not p.is_file():
        raise memo.MemoError("메모 파일을 찾지 못했습니다.")
    info = memo.read_memo(p)
    if not memo.has_client(info["text"]):
        raise memo.MemoError("업체명(상호) 항목이 있는 원본 메모장을 선택해 주세요.")
    config.update({"MEMO_PATH": str(p)})
    config.write_state({"memo_path": str(p)})
    return info


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


def open_roots() -> list[Path]:
    """화면에서 폴더·파일을 열어도 되는 기본 자리(output·data·backups·web·assets).

    사진 자료 폴더와 연결한 메모 위치처럼 사용자가 직접 고른 자리만 더한다.
    """
    roots = [config.OUTPUT, config.DATA, config.BACKUPS, config.WEB_DIR, config.ASSETS]
    try:
        state = config.read_state()
    except Exception:
        state = {}
    extra = [state.get("materials_root")]
    extra += list((state.get("materials_slots") or {}).values())
    extra.append(config.get("MEMO_PATH").strip() or state.get("memo_path") or "")
    for raw in extra:
        s = str(raw or "").strip()
        if not s:
            continue
        p = Path(s)
        roots.append(p.parent if p.suffix else p)
    return [r for r in roots if r]


def open_allowed(p: Path) -> bool:
    """열기 요청이 허용된 자리 안에 있는지."""
    return any(_inside(p, r) for r in open_roots())


class Handler(BaseHTTPRequestHandler):
    server_version = f"SotongPro/{config.VERSION}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ------------------------------------------------------------ 응답
    def _json(self, obj, code: int = 200):
        body = json.dumps(_json_safe(obj), ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _err(self, msg: str, code: int = 400):
        self._json({"ok": False, "error": msg}, code)

    def _bytes(self, data: bytes, ctype: str, filename: str = ""):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            quoted = urllib.parse.quote(filename)
            self.send_header("Content-Disposition",
                             f"attachment; filename=\"contract.docx\"; filename*=UTF-8''{quoted}")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        if n > MAX_BODY:
            raise ValueError("요청이 너무 큽니다.")
        raw = self.rfile.read(n)
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}

    def _file(self, path: Path, download: bool = False):
        if not path.exists() or not path.is_file():
            self._err("파일이 없습니다.", 404)
            return
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix.lower() == ".pdf":
            ctype = "application/pdf"
        elif path.suffix.lower() in (".woff2",):
            ctype = "font/woff2"
        elif path.suffix.lower() in (".html", ".htm"):
            ctype = "text/html; charset=utf-8"
        elif path.suffix.lower() in (".js",):
            ctype = "application/javascript; charset=utf-8"
        elif path.suffix.lower() in (".css",):
            ctype = "text/css; charset=utf-8"
        elif path.suffix.lower() in (".hwp", ".hwpx"):
            ctype = "application/x-hwp"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        return bool(re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$", origin))

    # ------------------------------------------------------------ GET
    def do_GET(self):
        if not self._host_ok():
            self._err("이 주소로는 접근할 수 없습니다.", 403)
            return
        u = urllib.parse.urlparse(self.path)
        path = u.path
        query = urllib.parse.parse_qs(u.query)
        try:
            if path.startswith("/api/"):
                self._get_api(path, query)
                return
            if path == "/file":
                raw = (query.get("path") or [""])[0]
                p = Path(raw)
                if not raw or not (_inside(p, config.OUTPUT) or _inside(p, config.DATA)
                                   or _inside(p, config.BACKUPS)):
                    self._err("허용되지 않은 경로입니다.", 403)
                    return
                self._file(p)
                return
            if path in ("/", "/index.html"):
                self._file(config.WEB_DIR / "index.html")
                return
            if path.startswith("/assets/"):
                p = config.ROOT / path.lstrip("/")
                if _inside(p, config.ASSETS) and p.is_file():
                    self._file(p)
                    return
            rel = path.lstrip("/")
            if re.match(r"^[\w\-. /]+$", rel):
                p = config.WEB_DIR / rel
                if _inside(p, config.WEB_DIR) and p.is_file():
                    self._file(p)
                    return
            self._err("없는 주소입니다.", 404)
        except Exception as e:
            self._err(f"{type(e).__name__}: {e}", 500)

    def _get_api(self, path: str, query: dict):
        key_info = llm.key_info()
        if path == "/api/health":
            self._json({
                "ok": True,
                "version": config.VERSION,
                "settings": dict(config.public_settings(), has_gemini=key_info["has_key"]),
                "key": key_info,
                "memo": memo_session(),
                "studio": studio.status(),
                "browser": diag.browser.capabilities(),
                "now": now().isoformat(),
                "goal": config.as_int("CALL_GOAL", 60),
                "update": updater.status(),
            })
            return
        if path == "/api/memo":
            sess = memo_session()
            if not sess.get("connected"):
                self._json({"ok": True, "memo": sess})
                return
            info = memo.read_memo(sess["path"])
            info["connected"] = True
            self._json({"ok": True, "memo": info})
            return
        if path == "/api/memo/stat":
            self._json({"ok": True, "memo": memo_session()})
            return
        if path == "/api/memo/backups":
            self._json({"ok": True, "backups": memo.list_backups()})
            return
        if path == "/api/studio":
            self._json({"ok": True, "studio": studio.status(), "key": key_info})
            return
        if path == "/api/briefing/recent":
            self._json({"ok": True, "items": briefing.recent()})
            return
        if path == "/api/briefing/regions":
            self._json({"ok": True, **self._live_regions()})
            return
        if path == "/api/briefing/topics":
            self._json({"ok": True, "topics": [
                {"id": k, "label": v["label"], "kicker": v["kicker"]} for k, v in briefing.TOPICS.items()
            ]})
            return
        if path == "/api/reply/manual":
            self._json({"ok": True, "manual": reply.manual()})
            return
        if path == "/api/send/state":
            self._json({"ok": True, "studio": studio.status(), "job": kakao.job_state(),
                        "materials": kakao.materials_state(), "rooms": kakao.rooms_state(),
                        "history": kakao.history()})
            return
        if path == "/api/send/progress":
            self._json({"ok": True, "job": kakao.job_state()})
            return
        if path == "/api/send/materials/photo":
            # 25칸 미리보기 썸네일(img src)은 GET 으로 온다.
            try:
                number = int((query.get("number") or ["0"])[0] or 0)
                index = int((query.get("i") or ["0"])[0] or 0)
            except ValueError:
                self._err("사진 번호가 올바르지 않습니다.")
                return
            files = kakao.slot_files(number)
            if not files or index < 0 or index >= len(files):
                self._err("사진이 없습니다.", 404)
                return
            p = Path(files[index])
            if not p.is_file():
                self._err("사진이 없습니다.", 404)
                return
            self._file(p)
            return
        if path == "/api/diag/health":
            self._json({"ok": True, "version": config.VERSION, "settings": config.public_settings(),
                        "browser": diag.browser.capabilities(), "key": key_info,
                        "recent": diag.recent_reports()})
            return
        if path.startswith("/api/diag/job/"):
            jid = path.rsplit("/", 1)[-1]
            job = diag.JOBS.get(jid)
            if not job:
                self._err("작업을 찾지 못했습니다.", 404)
                return
            self._json(dict(diag.job_public(job), ok=True))
            return
        if path.startswith("/api/diag/prompt/"):
            jid = path.rsplit("/", 1)[-1]
            try:
                self._json({"ok": True, "prompt": diag.prompt_for(jid)})
            except ValueError as e:
                self._err(str(e), 404)
            return
        if path == "/api/diag/sample":
            self._json(diag.sample())
            return
        if path == "/api/diag/recent":
            self._json({"ok": True, "items": diag.recent_reports()})
            return
        if path == "/api/care/recent":
            self._json({"ok": True, "items": diag.care.recent_reports()})
            return
        if path.startswith("/api/care/prompt/"):
            jid = path.rsplit("/", 1)[-1]
            try:
                self._json({"ok": True, "prompt": diag.care_prompt_for(jid)})
            except ValueError as e:
                self._err(str(e), 404)
            return
        if path == "/api/diag/history":
            self._json({"ok": True, "items": diag.list_history()})
            return
        if path == "/api/rank/list":
            self._json({"ok": True, "items": rank_tracker.list_tracked()})
            return
        if path.startswith("/api/rank/detail/"):
            pid = path.rsplit("/", 1)[-1]
            self._json({"ok": True, "record": rank_tracker.get_tracked(pid)})
            return
        if path == "/api/contract/state":
            self._json({"ok": True, **contract.templates_state(),
                        "company": config.get("COMPANY", "(주)본질을 더하다")})
            return
        if path == "/api/ui-state":
            fp = config.DATA / "ui_state.json"
            state = {}
            if fp.exists():
                try:
                    state = json.loads(fp.read_text(encoding="utf-8"))
                except Exception:
                    state = {}
            self._json({"ok": True, "state": state if isinstance(state, dict) else {}})
            return
        if path == "/api/weekly/list":
            self._json({"ok": True, "items": weekly_check.list_items()})
            return
        if path == "/api/setup/latest":
            self._json({"ok": True, "record": place_setup.get_latest()})
            return
        if path == "/api/setup/list":
            self._json({
                "ok": True,
                "items": place_setup.list_setups(),
                "diag_sources": diag.recent_reports(20),
            })
            return
        self._err("없는 주소입니다.", 404)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            self._err("이 주소로는 접근할 수 없습니다.", 403)
            return
        u = urllib.parse.urlparse(self.path)
        path = u.path
        try:
            body = self._body()
        except Exception as e:
            self._err(str(e), 413)
            return
        try:
            self._post_api(path, body)
        except memo.MemoError as e:
            self._err(str(e), 400)
        except kakao.SendError as e:
            self._err(str(e), 400)
        except llm.LLMError as e:
            self._err(str(e), 400)
        except ValueError as e:
            self._err(str(e), 400)
        except Exception as e:
            traceback.print_exc()
            self._err(f"{type(e).__name__}: {e}", 500)

    def _post_api(self, path: str, body: dict):
        # -------------------------------------------------- 낙서장
        if path == "/api/scratchpad/parse":
            text = str(body.get("text") or "")
            clients = body.get("clients")
            if not isinstance(clients, list):
                clients = []
                sess = memo_session()
                if sess.get("connected"):
                    info = memo.read_memo(sess["path"])
                    clients = info.get("clients") or []
            res = scratchpad.parse_scratchpad(text, clients, today=str(body.get("today") or ""))
            self._json({"ok": True, **res})
            return
        # -------------------------------------------------- 메모
        if path == "/api/memo/connect":
            info = connect_memo(body.get("path") or "")
            self._json({"ok": True, "memo": dict(info, connected=True)})
            return
        if path == "/api/memo/pick":
            picked = studio.pick_file()
            if not picked:
                self._err("파일 선택이 취소되었거나 창을 열지 못했습니다. 파일 경로를 직접 입력해 주세요.")
                return
            info = connect_memo(picked)
            self._json({"ok": True, "memo": dict(info, connected=True)})
            return
        if path == "/api/memo/disconnect":
            config.update({"MEMO_PATH": ""})
            config.write_state({"memo_path": ""})
            self._json({"ok": True, "memo": {"connected": False}})
            return
        if path == "/api/memo/reload":
            sess = memo_session()
            if not sess.get("connected"):
                self._err("메모가 연결되어 있지 않습니다.")
                return
            info = memo.read_memo(sess["path"])
            self._json({"ok": True, "memo": dict(info, connected=True)})
            return
        if path == "/api/memo/log":
            self._memo_write(body, mode="log")
            return
        if path == "/api/memo/change":
            self._memo_write(body, mode="change")
            return
        if path == "/api/memo/append":
            self._memo_write(body, mode="append")
            return
        if path == "/api/memo/update":
            sess = memo_session()
            if not sess.get("connected"):
                self._err("원본 메모가 연결되어 있지 않습니다.")
                return
            data = Path(sess["path"]).read_bytes()
            fields = body.get("fields") or {}
            if not isinstance(fields, dict):
                self._err("수정할 항목이 없습니다.")
                return
            new = memo.update_client(data, body.get("client") or {}, fields)
            info = memo.write_memo(sess["path"], new, expect=str(body.get("expect") or ""))
            self._json({"ok": True, "memo": dict(info, connected=True)})
            return
        if path == "/api/memo/restore":
            name = str(body.get("name") or "")
            target = config.BACKUPS / Path(name).name
            if not target.exists():
                self._err("백업 파일을 찾지 못했습니다.")
                return
            sess = memo_session()
            if not sess.get("connected"):
                self._err("메모가 연결되어 있지 않습니다.")
                return
            current = memo.backup_file(sess["path"], tag="before-restore")
            shutil.copy2(target, sess["path"])
            info = memo.read_memo(sess["path"])
            self._json({"ok": True, "memo": dict(info, connected=True), "safety_backup": current["name"]})
            return
        # -------------------------------------------------- 짱구비서
        if path == "/api/briefing/live":
            labels = body.get("regions") or []
            if isinstance(labels, str):
                labels = [labels]
            labels = [str(x).strip() for x in labels if str(x).strip()][:6]
            pool, source = self._live_clients(body.get("clients"))
            result = live.build(pool, labels or None, refresh=bool(body.get("refresh")),
                                max_regions=int(body.get("max_regions") or 6),
                                cache_only=bool(body.get("cache_only")))
            result["client_source"] = source
            self._json({"ok": True, "result": result})
            return
        if path == "/api/briefing/regions":
            pool, source = self._live_clients(body.get("clients"))
            self._json({"ok": True, **self._live_regions(pool, source)})
            return
        if path == "/api/contract/docx":
            try:
                start = date.fromisoformat(str(body.get("start") or "")[:10])
            except Exception:
                start = date.today()
            try:
                months = int(body.get("months") or 6)
            except Exception:
                months = 6
            try:
                amount = int(body.get("amount") or contract.CONTRACT_AMOUNT)
            except Exception:
                amount = contract.CONTRACT_AMOUNT
            data = contract.build_docx(
                str(body.get("company") or ""), str(body.get("rep") or ""),
                str(body.get("address") or ""), str(body.get("phone") or ""),
                months, start, amount,
                writer=f"{config.get('AUTHOR_NAME', '')} {config.get('AUTHOR_TITLE', '')}".strip()
                       or "윤승일 팀장",
                writer_company=config.get("COMPANY", "(주)본질을 더하다"))
            self._bytes(data,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        contract.filename(str(body.get("company") or ""), months))
            return
        # -------------------------------------------------- 회사 .hwp 양식
        if path == "/api/contract/template/upload":
            data = contract.read_hwp_data(str(body.get("data") or ""))
            info = contract.save_template(str(body.get("slot") or ""), data, str(body.get("name") or ""))
            self._json({"ok": True, **info, **contract.templates_state()})
            return
        if path == "/api/contract/template/pick":
            slot = str(body.get("slot") or "")
            picked = studio.pick_file("회사 계약서 양식(.hwp) 선택 — " + str(body.get("label") or slot),
                                      "한글 문서 (*.hwp;*.hwpx)|*.hwp;*.hwpx|모든 파일 (*.*)|*.*")
            if not picked:
                self._err("파일 선택이 취소되었습니다.")
                return
            p = Path(picked)
            if not p.is_file():
                self._err("파일을 찾지 못했습니다.")
                return
            if p.stat().st_size > 20 * 1024 * 1024:
                self._err("20MB가 넘는 파일은 등록할 수 없습니다.")
                return
            info = contract.save_template(slot, p.read_bytes(), p.name)
            self._json({"ok": True, "source": str(p), **info, **contract.templates_state()})
            return
        if path == "/api/contract/template/delete":
            state = contract.delete_template(str(body.get("slot") or ""))
            self._json({"ok": True, **state})
            return
        if path == "/api/contract/template/restore":
            state = contract.restore_template(str(body.get("slot") or ""))
            self._json({"ok": True, **state})
            return
        if path == "/api/contract/fill":
            res = contract.fill(str(body.get("slot") or ""), body.get("values") or {})
            opened = False
            if body.get("open"):
                try:
                    if hasattr(os, "startfile"):
                        os.startfile(res["path"])  # type: ignore[attr-defined]
                        opened = True
                    else:
                        opened = bool(studio.reveal(res["path"]))
                except Exception:
                    opened = False
            self._json({"ok": True, **res, "opened": opened})
            return
        if path == "/api/contract/save":
            import base64
            name = str(body.get("name") or "계약서.hwp")
            raw = str(body.get("data") or "")
            if not raw:
                self._err("저장할 계약서 내용이 없습니다.")
                return
            try:
                data = base64.b64decode(raw)
            except Exception:
                self._err("계약서 파일을 만들지 못했습니다.")
                return
            folder = config.OUTPUT / "contracts"
            folder.mkdir(parents=True, exist_ok=True)
            safe = "".join(ch for ch in name if ch not in '\\/:*?"<>|').strip() or "계약서.hwp"
            target = folder / safe
            n = 2
            while target.exists():
                target = folder / f"{Path(safe).stem}({n}){Path(safe).suffix}"
                n += 1
            target.write_bytes(data)
            opened = False
            if body.get("open"):
                try:
                    if hasattr(os, "startfile"):
                        os.startfile(str(target))  # type: ignore[attr-defined]
                        opened = True
                    else:
                        opened = bool(studio.reveal(str(target)))
                except Exception:
                    opened = False
            self._json({"ok": True, "path": str(target), "name": target.name, "opened": opened})
            return
        if path == "/api/shutdown":
            self._json({"ok": True, "bye": True})
            threading.Thread(target=lambda: (time.sleep(0.3), SHUTDOWN.set()), daemon=True).start()
            return
        if path == "/api/briefing/build":
            payload = body.get("payload") or {}
            self._json({"ok": True, "result": briefing.build(payload)})
            return
        if path == "/api/briefing/prompt":
            payload = body.get("payload") or {}
            self._json({"ok": True, "prompt": briefing.build_prompt(payload)})
            return
        if path == "/api/briefing/ai":
            payload = body.get("payload") or {}
            raw = llm.generate(briefing.build_prompt(payload), temperature=0.5, max_tokens=2400,
                               json_mode=True)
            obj = llm.extract_json(raw)
            self._json({"ok": True, "result": briefing.from_ai(obj, payload), "raw": raw})
            return
        if path == "/api/briefing/paste":
            payload = body.get("payload") or {}
            text = str(body.get("text") or "")
            try:
                obj = llm.extract_json(text)
                result = briefing.from_ai(obj, payload)
            except Exception:
                kakao_text = briefing.clean(text)
                result = {
                    "ok": True, "engine": "paste", "topic": briefing.pick_topic(payload),
                    "topic_label": briefing.TOPICS[briefing.pick_topic(payload)]["label"],
                    "week": briefing.week_label(), "headline": kakao_text.split("\n", 1)[0][:120],
                    "kakao": kakao_text, "points": [], "action": [],
                    "sources": [], "experts": [], "warnings": briefing.validate(kakao_text, payload),
                    "generated_at": now().isoformat(timespec="seconds"),
                }
            self._json({"ok": True, "result": result})
            return
        if path == "/api/briefing/save":
            result = body.get("result") or {}
            payload = body.get("payload") or {}
            if not (result.get("kakao") or "").strip():
                self._err("저장할 브리핑이 없습니다.")
                return
            self._json({"ok": True, "saved": briefing.save(result, payload)})
            return
        if path == "/api/reply/prompt":
            self._json({"ok": True, "prompt": reply.build_prompt(body.get("received") or "", body.get("request") or "")})
            return
        if path == "/api/reply/ai":
            self._json({"ok": True, "result": reply.generate(body.get("received") or "", body.get("request") or "")})
            return
        if path == "/api/reply/paste":
            self._json({"ok": True, "result": reply.from_paste(body.get("text") or "")})
            return
        # -------------------------------------------------- 카톡 발송
        if path == "/api/send/report/inspect":
            self._json({"ok": True, **kakao.inspect_folder(body.get("folder") or "")})
            return
        if path == "/api/send/report/start":
            job = kakao.start_report(body.get("folder") or "", body.get("room") or "")
            self._json({"ok": True, "job": job})
            return
        if path == "/api/send/materials/start":
            job = kakao.start_materials(body)
            self._json({"ok": True, "job": job})
            return
        if path == "/api/send/rooms":
            rooms = kakao.save_rooms(body.get("names") or [])
            self._json({"ok": True, "rooms": {"items": rooms, "windows": os.name == "nt"}})
            return
        if path == "/api/send/rooms/detect":
            self._json({"ok": True, **kakao.detect_rooms()})
            return
        if path == "/api/send/stop":
            self._json({"ok": True, "job": kakao.stop()})
            return
        if path == "/api/send/materials/save":
            texts = kakao.save_texts(body.get("texts") or {})
            self._json({"ok": True, "texts": texts})
            return
        if path == "/api/send/materials/labels":
            labels = kakao.save_labels(body.get("labels") or {})
            self._json({"ok": True, "labels": labels})
            return
        if path == "/api/send/materials/order":
            order = kakao.save_order(body.get("order") or [])
            self._json({"ok": True, "order": order})
            return
        if path == "/api/send/materials/root":
            root = str(body.get("root") or "").strip()
            if root and not Path(root).is_dir():
                self._err("폴더를 찾지 못했습니다. 경로를 확인해 주세요.")
                return
            if root:
                config.write_state({"materials_root": root})
            else:
                root = kakao.resolve_root(config.read_state().get("materials_root") or "")
            scanned = kakao.scan_root(root)
            self._json({"ok": True, "root": scanned.get("root", "") or root,
                        "groups": scanned.get("groups", {}), "samples": scanned.get("samples", {}),
                        "overrides": scanned.get("overrides", {}),
                        "folders": scanned.get("folders", {}),
                        "auto": bool(not body.get("root") and root)})
            return
        if path == "/api/send/materials/slot-folder":
            self._json({"ok": True, **kakao.set_slot_folder(int(body.get("number") or 0),
                                                         str(body.get("path") or ""))})
            return
        if path == "/api/send/materials/upload":
            files = body.get("files") or []
            if not isinstance(files, list):
                self._err("사진 형식이 아닙니다.")
                return
            self._json(kakao.save_slot_images(int(body.get("number") or 0), files))
            return
        if path == "/api/send/pick-folder":
            picked = studio.pick_folder(str(body.get("title") or "폴더 선택"))
            if not picked:
                self._err("폴더 선택이 취소되었습니다.")
                return
            self._json({"ok": True, "path": picked})
            return
        if path == "/api/send/copy-text":
            self._json(kakao.copy_text(int(body.get("number") or 0), body.get("text") or ""))
            return
        if path == "/api/send/copy-images":
            self._json(kakao.copy_images(int(body.get("number") or 0), body.get("root") or ""))
            return
        if path == "/api/send/reveal":
            if body.get("path"):
                p = Path(str(body["path"]))
                if not p.exists():
                    self._err("폴더를 찾지 못했습니다.")
                    return
                if not open_allowed(p):
                    self._err("허용되지 않은 경로입니다.", 403)
                    return
                studio.reveal(str(p))
                self._json({"ok": True, "opened": str(p)})
                return
            self._json(kakao.reveal_slot(int(body.get("number") or 0), body.get("root") or ""))
            return
        # -------------------------------------------------- 설정
        if path == "/api/settings":
            allowed = {
                "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "MODEL_GEMINI", "MODEL_CLAUDE", "BRIEF_MODEL",
                "NAVER_AD_CUSTOMER_ID", "NAVER_AD_API_KEY", "NAVER_AD_SECRET_KEY",
                "ADLOG_USER_ID", "ADLOG_API_KEY",
                "COMPANY", "AUTHOR_NAME", "AUTHOR_TITLE", "AUTHOR_PHONE", "REPORT_SUBTITLE",
                "COMPETITOR_COUNT", "CALL_GOAL", "STUDIO_DIR",
            }
            changes = {}
            for k in allowed:
                if k in body and body[k] is not None:
                    v = str(body[k]).strip()
                    if k in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "NAVER_AD_API_KEY", "NAVER_AD_SECRET_KEY", "ADLOG_API_KEY") and v == "":
                        continue
                    changes[k] = v
            if changes:
                config.update(changes)
            info = llm.key_info()
            self._json({"ok": True, "settings": dict(config.public_settings(), has_gemini=info["has_key"]),
                        "key": info, "studio": studio.status()})
            return
        if path == "/api/studio/key/import":
            key = studio.read_studio_key(force=True)
            self._json({"ok": True, "found": bool(key), "key": llm.key_info()})
            return
        if path == "/api/open":
            target = str(body.get("path") or "")
            if not target:
                self._err("열 경로가 없습니다.")
                return
            p = Path(target)
            if not p.exists():
                self._err("파일을 찾지 못했습니다.")
                return
            if not open_allowed(p):
                self._err("허용되지 않은 경로입니다.", 403)
                return
            ok = studio.reveal(str(p))
            self._json({"ok": bool(ok), "opened": str(p)})
            return
        if path == "/api/briefing/reveal":
            target = str(body.get("path") or "")
            p = config.DATA / "briefings" / Path(target).name
            if not p.exists():
                self._err("파일이 없습니다.")
                return
            self._file(p)
            return
        # -------------------------------------------------- 진단 리포트
        if path == "/api/diag/collect":
            if not (body.get("place_url") or "").strip():
                self._err("네이버 플레이스 주소를 넣어 주세요.")
                return
            job = diag.start_collect({
                "business_name": (body.get("business_name") or "").strip(),
                "place_url": (body.get("place_url") or "").strip(),
                "homepage_url": (body.get("homepage_url") or "").strip(),
                "keyword": (body.get("keyword") or "").strip(),
                "force_refresh": bool(body.get("force_refresh")),
            })
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/diag/ai":
            job = diag.start_ai(body.get("job_id") or "", body.get("provider") or "gemini",
                                body.get("text") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/diag/report":
            job = diag.start_report(body.get("job_id") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/diag/compare":
            job = diag.start_compare(body.get("before_path") or "", body.get("after_path") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/diag/delete":
            ok = diag.delete_report(body.get("folder") or "")
            self._json({"ok": ok})
            return
        if path == "/api/care/ai":
            job = diag.start_care_ai(body.get("job_id") or "", body.get("provider") or "gemini",
                                     body.get("text") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/care/report":
            job = diag.start_care_report(body.get("job_id") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/care/delete":
            ok = diag.delete_report(body.get("folder") or "")
            self._json({"ok": ok})
            return
        if path == "/api/rank/check":
            url = (body.get("place_url") or "").strip()
            if not url:
                self._err("네이버 플레이스 주소 또는 업체 ID를 넣어 주세요.")
                return
            kws = body.get("keywords")
            if isinstance(kws, str):
                kws = [k.strip() for k in kws.replace(",", "\n").splitlines() if k.strip()]
            job = diag.start_rank_check(url, keywords=kws, re_extract=bool(body.get("re_extract")))
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/rank/delete":
            ok = rank_tracker.delete_tracked(body.get("pid") or "")
            self._json({"ok": ok})
            return
        if path == "/api/setup/start":
            job = place_setup.start_setup_job(body)
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/setup/save":
            rec = place_setup.save_setup(body)
            self._json({"ok": True, "record": rec})
            return
        if path == "/api/setup/open-ext":
            ext_dir = config.ROOT / "extension"
            ext_dir.mkdir(parents=True, exist_ok=True)
            try:
                if hasattr(os, "startfile"):
                    os.startfile(str(ext_dir))
            except Exception:
                pass
            self._json({"ok": True, "path": str(ext_dir)})
            return
        if path == "/api/diag/demo":
            job = diag.start_demo()
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/diag/geo":
            src = diag.JOBS.get(body.get("job_id") or "")
            if not src or not src.get("facts"):
                self._err("먼저 1단계 수집을 마쳐 주세요.")
                return
            facts = src["facts"]
            checks = body.get("checks") or {}
            clean = {}
            for key in ("chatgpt", "gemini", "perplexity"):
                c = checks.get(key) or {}
                clean[key] = {
                    "local": c.get("local") if c.get("local") in ("언급", "미언급") else "미측정",
                    "brand": c.get("brand") if c.get("brand") in ("언급", "미언급") else "미측정",
                    "note": str(c.get("note") or "")[:120],
                }
            facts["geo_checks"] = clean
            if body.get("queries"):
                facts["geo_queries"] = {
                    "local": str((body["queries"] or {}).get("local") or "")[:80],
                    "brand": str((body["queries"] or {}).get("brand") or "")[:80],
                }
            src["facts"] = facts
            self._json({"ok": True, "rows": diag.geo.engine_rows(facts),
                        "queries": diag.geo.queries_for(facts)})
            return
        if path == "/api/diag/geo/gemini":
            job = diag.start_geo_probe(body.get("job_id") or "")
            self._json({"ok": True, "job": job["id"]})
            return
        if path == "/api/ui-state":
            config.ensure_dirs()
            fp = config.DATA / "ui_state.json"
            cur = {}
            if fp.exists():
                try:
                    cur = json.loads(fp.read_text(encoding="utf-8"))
                except Exception:
                    cur = {}
            if not isinstance(cur, dict):
                cur = {}
            patch = body.get("state") if isinstance(body.get("state"), dict) else {}
            for k, v in patch.items():
                if v is not None:
                    cur[k] = v
            tmp = fp.with_suffix(".tmp")
            tmp.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(fp)
            self._json({"ok": True, "state": cur})
            return
        if path == "/api/weekly/save":
            try:
                item = weekly_check.upsert_item(body)
                self._json({"ok": True, "item": item})
            except Exception as e:
                self._err(str(e))
            return
        if path == "/api/weekly/delete":
            cid = str(body.get("id") or "")
            self._json({"ok": True, "deleted": weekly_check.delete_item(cid)})
            return
        if path == "/api/weekly/recheck":
            try:
                job = weekly_check.start_recheck(str(body.get("id") or ""))
                self._json({"ok": True, "job": job["id"]})
            except ValueError as e:
                self._err(str(e))
            return
        if path == "/api/diag/open":
            if body.get("path"):
                p = Path(str(body["path"]))
            else:
                src = diag.JOBS.get(body.get("job_id") or "")
                meta = (src or {}).get("result") or {}
                if not meta:
                    self._err("아직 결과가 없습니다.")
                    return
                target = body.get("target") or "images"
                found = {"pdf": meta.get("pdf"), "images": meta.get("image_folder"),
                         "html": meta.get("html"), "folder": meta.get("folder")}.get(target)
                p = Path(found) if found else None
            if not p or not p.exists():
                self._err("파일이 아직 없습니다.")
                return
            if not open_allowed(p):
                self._err("허용되지 않은 경로입니다.", 403)
                return
            diag.browser.open_path(p)
            self._json({"ok": True, "opened": str(p)})
            return
        self._err("없는 주소입니다.", 404)

    # ------------------------------------------------------------ 브리핑 도우미
    def _live_clients(self, provided) -> tuple[dict, str]:
        """브리핑에 쓸 업체 목록. 화면이 보낸 값 → 없으면 원본 메모를 서버에서 해석."""
        if isinstance(provided, list) and provided:
            out = {}
            for c in provided:
                if not isinstance(c, dict) or not c.get("name"):
                    continue
                key = json.dumps([c.get("name"), c.get("id") or c.get("name"), c.get("manager")],
                                 ensure_ascii=False)
                out[key] = c
            if out:
                return out, "screen"
        sess = memo_session()
        if sess.get("connected"):
            items = client_parser.from_memo(sess["path"])
            return {json.dumps([c["name"], c["name"], c.get("manager", "")], ensure_ascii=False): c
                    for c in items}, "memo"
        return {}, "none"

    def _live_regions(self, pool: dict | None = None, source: str = "") -> dict:
        if pool is None:
            pool, source = self._live_clients(None)
        rows = live.all_regions(pool)
        return {"source": source, "regions": [
            {"label": r["label"], "count": r["count"], "known": r.get("known", False),
             "province": r.get("province", ""),
             "firms": r["firms"][:8]} for r in rows]}

    # ------------------------------------------------------------ 메모 쓰기
    def _memo_write(self, body: dict, mode: str):
        sess = memo_session()
        if not sess.get("connected"):
            self._err("원본 메모가 연결되어 있지 않습니다. 먼저 메모를 연결해 주세요.")
            return
        path = sess["path"]
        data = Path(path).read_bytes()
        expect = str(body.get("expect") or "")
        if mode == "log":
            entry = memo.build_entry(body.get("status") or "", body.get("memo") or "",
                                     body.get("calendarDay") or "")
            new = memo.insert_log(data, body.get("client") or {}, entry)
        elif mode == "change":
            new = memo.change_memo(data, body.get("client") or {}, int(body.get("sourceLine") or 0),
                                   str(body.get("oldText") or ""), body.get("newText"))
        else:
            new = memo.append_client(data, str(body.get("raw") or ""))
        info = memo.write_memo(path, new, expect=expect)
        self._json({"ok": True, "memo": dict(info, connected=True),
                    "entry": entry if mode == "log" else ""})


def serve(port: int | None = None, open_browser: bool = True) -> None:
    config.ensure_dirs()
    settings = config.load()
    port = port or int(settings.get("PORT") or PORT_DEFAULT)
    httpd = None
    chosen = port
    for p in range(port, port + 10):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            chosen = p
            break
        except OSError:
            continue
    if not httpd:
        print(f"포트 {port}부터 10개를 모두 쓸 수 없습니다. 다른 프로그램을 닫고 다시 실행해 주세요.")
        raise SystemExit(1)
    url = f"http://127.0.0.1:{chosen}/"
    try:
        SERVER_STATE.parent.mkdir(parents=True, exist_ok=True)
        SERVER_STATE.write_text(json.dumps({
            "pid": os.getpid(), "port": chosen, "url": url,
            "started": now().isoformat(timespec="seconds"), "version": config.VERSION,
        }, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    print("=" * 60)
    print("  소통달력 PRO · 본질을 더하다 영업 데스크")
    print(f"  주소: {url}")
    print("  이 창을 닫으면 프로그램이 종료됩니다.")
    print("=" * 60)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    threading.Thread(target=_wait_shutdown, args=(httpd,), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
    finally:
        try:
            httpd.server_close()
        except Exception:
            pass
        try:
            state = json.loads(SERVER_STATE.read_text(encoding="utf-8"))
            if state.get("pid") == os.getpid():
                SERVER_STATE.unlink()
        except Exception:
            pass


def _wait_shutdown(httpd) -> None:
    SHUTDOWN.wait()
    httpd.shutdown()
