"""숙박업 자료 · 여러 채팅방 연속 발송 단위 검증.

실행: python3 devtest/test_kakao_rooms.py
- exe 없이 _run_queue 를 가짜로 바꿔 방 순서·완료 표시·실패 이어가기·중단을 확인한다.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import kakao  # noqa: E402

problems = []


def check(ok, label, detail=""):
    print(("  OK   " if ok else "  FAIL ") + label + (f" · {detail}" if detail else ""))
    if not ok:
        problems.append(label)
    return ok


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="sotong-rooms-"))
    kakao._rooms_path = lambda: tmp / "lodging_rooms.json"
    kakao._sleep_cancel = lambda seconds: None          # 테스트에서는 대기 생략
    kakao._exe = lambda name: Path("/bin/true")

    # ── 1. 채팅방 목록 저장·중복 정리
    rooms = kakao.save_rooms(["26.12.10 도휴", " 멍때리개 ", "26.12.10 도휴", ""])
    names = [r["name"] for r in rooms]
    check(names == ["26.12.10 도휴", "멍때리개"], "목록 저장 · 공백/중복 정리", names)

    kakao.remember_rooms(["빨간지붕민박", "26.12.10 도휴"])
    loaded = {r["name"]: r for r in kakao.load_rooms()}
    check("빨간지붕민박" in loaded, "보낸 방 자동 기억", list(loaded))
    check(loaded["26.12.10 도휴"]["count"] == 1, "발송 횟수 누적", loaded["26.12.10 도휴"])

    state = kakao.rooms_state()
    check(len(state["items"]) == 3 and state["windows"] is False, "화면용 목록 상태", len(state["items"]))

    # ── 2. payload → 방 목록
    check(kakao._room_list({"rooms": ["A", "B", "A"], "room": "B"}) == ["A", "B"],
          "선택 순서 유지 · 중복 제거")
    check(kakao._room_list({"room": "  C  "}) == ["C"], "직접 입력 방")
    try:
        kakao._room_list({"rooms": [f"방{i}" for i in range(13)]})
        check(False, "방 12개 초과 거부")
    except kakao.SendError:
        check(True, "방 12개 초과 거부")

    # ── 3. 여러 방 연속 발송
    sent: list[str] = []

    def fake_ok(exe, mode, payload, timeout=0):
        sent.append(payload["room"])
        if not isinstance(payload.get("items"), list) or not payload["items"]:
            raise AssertionError("items 가 빠졌습니다")
        return {"state": "done", "sentText": 3, "sentImages": 2}

    kakao._run_queue = fake_ok
    kakao._reset_job("materials")
    result = kakao._send_materials_rooms(Path("/bin/true"), [{"number": 1, "text": "안녕"}],
                                         ["26.12.10 도휴", "멍때리개", "빨간지붕민박"])
    states = [(r["name"], r["state"]) for r in kakao.JOB["rooms"]]
    check(sent == ["26.12.10 도휴", "멍때리개", "빨간지붕민박"], "고른 순서대로 한 방씩 호출", sent)
    check(all(s == "done" for _, s in states), "세 방 모두 완료 표시", states)
    check(kakao.JOB["roomTotal"] == 3 and kakao.JOB["roomIndex"] == 3, "진행 표시 3/3",
          f'{kakao.JOB["roomIndex"]}/{kakao.JOB["roomTotal"]}')
    check(result.get("state") == "done" and "3개 방" in result.get("message", ""), "완료 메시지", result)

    # ── 4. 한 방 실패 → 나머지는 계속
    sent.clear()

    def fake_fail(exe, mode, payload, timeout=0):
        sent.append(payload["room"])
        if payload["room"] == "멍때리개":
            raise kakao.SendError("방을 찾지 못했습니다")
        return {"state": "done"}

    kakao._run_queue = fake_fail
    kakao._reset_job("materials")
    result = kakao._send_materials_rooms(Path("/bin/true"), [{"number": 1, "text": "안녕"}],
                                         ["도휴", "멍때리개", "빨간지붕민박"])
    states = {r["name"]: r["state"] for r in kakao.JOB["rooms"]}
    check(sent == ["도휴", "멍때리개", "빨간지붕민박"], "실패해도 다음 방으로 진행", sent)
    check(states["멍때리개"] == "error" and states["도휴"] == "done", "실패한 방만 실패 표시", states)
    check("2개 완료" in result.get("message", "") and "1개 실패" in result.get("message", ""),
          "부분 실패 안내", result.get("message"))

    # ── 5. 중간 중단
    sent.clear()

    def fake_stop(exe, mode, payload, timeout=0):
        sent.append(payload["room"])
        kakao.CANCEL.set()
        return {"state": "done"}

    kakao._run_queue = fake_stop
    kakao._reset_job("materials")
    result = kakao._send_materials_rooms(Path("/bin/true"), [{"number": 1, "text": "안녕"}],
                                         ["도휴", "멍때리개"])
    check(sent == ["도휴"], "중단하면 다음 방은 보내지 않음", sent)
    check(result.get("state") == "stopped", "중단 상태 반환", result)

    # ── 6. 창 목록 읽기는 윈도우가 아니어도 조용히 빈 목록
    kakao.CANCEL.clear()
    detected = kakao.detect_rooms()
    check(isinstance(detected.get("detected"), list), "열린 방 감지 — 실패해도 예외 없음",
          detected.get("detected"))

    print()
    if problems:
        print("실패 항목:", problems)
        return 1
    print("모두 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
