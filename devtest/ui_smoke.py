"""UI 스모크 테스트: 서버를 스레드로 띄우고 headless Chromium 으로 화면을 확인한다.

실행: python3 devtest/ui_smoke.py
결과: devtest/shots/*.png  (콘솔 오류는 표준출력)
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

PORT = 3499
SHOTS = ROOT / "devtest" / "shots"


def api(path, data=None):
    url = f"http://127.0.0.1:{PORT}{path}"
    body = None
    headers = {}
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def main() -> int:
    if os.environ.get("PW_LIBS"):
        os.environ["LD_LIBRARY_PATH"] = os.environ["PW_LIBS"] + ":" + os.environ.get("LD_LIBRARY_PATH", "")
    SHOTS.mkdir(parents=True, exist_ok=True)
    config.ensure_dirs()
    memo_src = ROOT / "devtest" / "sample_memo.txt"
    memo_dst = ROOT / "devtest" / "_smoke_memo.txt"
    shutil.copy2(memo_src, memo_dst)

    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    time.sleep(0.6)
    print("memo connect:", api("/api/memo/connect", {"path": str(memo_dst)})["memo"]["name"])

    from playwright.sync_api import sync_playwright

    errors = []
    problems = []

    def check(ok, label, detail=""):
        print(("  OK   " if ok else "  FAIL ") + label + ((" · " + str(detail)) if detail else ""))
        if not ok:
            problems.append(label)

    with sync_playwright() as p:
        browser = p.chromium.launch(env=dict(os.environ))
        ctx = browser.new_context(viewport={"width": 1560, "height": 1000}, device_scale_factor=1, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console:{m.type}:{m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror:{e}"))
        page.goto(f"http://127.0.0.1:{PORT}/", wait_until="networkidle")
        page.wait_for_timeout(1200)

        # ── 홈: 통화 인폼 · 칩 · 짱구
        inform = page.input_value("#informText")
        check("독채 반론" in inform and len(inform) > 300, "통화 인폼 스크립트", f"{len(inform)}자")
        check(page.locator("#informToggle").is_visible(), "인폼 접기 버튼")
        page.fill("#informText", inform + "\n(테스트 저장 확인)")
        page.wait_for_timeout(600)
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(1000)
        check("테스트 저장 확인" in page.input_value("#informText"), "인폼 자동 저장(새로고침 후 유지)")
        # 접기/열기
        page.click("#informToggle")
        page.wait_for_timeout(200)
        check(page.locator("#informOpen").is_visible(), "인폼 접힘 · 열기 버튼")
        page.click("#informOpen")
        page.wait_for_timeout(300)

        check(page.locator("#newChipsCount").inner_text() != "", "오늘 신규 등록 칩", page.locator("#newChipsCount").inner_text())
        check(page.locator("#annChipsCount").inner_text() != "", "오늘 발표 칩", page.locator("#annChipsCount").inner_text())
        zz_src = page.get_attribute("#zzSprite", "src") or ""
        check("/assets/zz/" in zz_src, "짱구 스프라이트 로드", zz_src.split("/")[-1])
        check(page.locator("#zzLevel").inner_text().startswith("Lv."), "짱구 단계 표시", page.locator("#zzLevel").inner_text())
        check(page.locator("#zzSpriteBtn").is_visible(), "화면 아래 짱구(자유 이동)")
        check(page.evaluate("() => getComputedStyle(document.querySelector('#zzSpriteBtn')).position") == "fixed",
              "짱구 position: fixed")
        roam_a = page.evaluate("() => document.querySelector('#zzSpriteBtn').style.transform")
        page.wait_for_timeout(2600)
        roam_b = page.evaluate("() => document.querySelector('#zzSpriteBtn').style.transform")
        check(roam_a != roam_b, "짱구가 화면을 걸어 다님", f"{roam_a} → {roam_b}")
        page.screenshot(path=str(SHOTS / "01-홈.png"), full_page=False)
        page.screenshot(path=str(SHOTS / "01-home.png"))
        print("KPI:", page.inner_text("#kpis").replace("\n", " | "))
        print("rows:", page.locator(".qrow").count())

        # ── 짱구: 계약 등록 → 레벨업
        lv_before = page.evaluate("() => App.zz.ledger.level()")
        page.evaluate("""() => {
          document.querySelector('.zz-contracts').open = true;
          const sel=document.querySelector('#zzMonths'); sel.value='12';
          document.querySelector('#zzName').value='레벨업테스트펜션';
          document.querySelector('#zzAdd').click();
        }""")
        page.wait_for_timeout(700)
        lv_after = page.evaluate("() => App.zz.ledger.level()")
        check(lv_after >= lv_before + 1, "계약 등록 → 짱구 레벨업", f"Lv.{lv_before} → Lv.{lv_after}")
        check(page.evaluate("() => !!document.querySelector('.zz-card.levelup') || App.zz.ledger.month().length>0"),
              "레벨업 애니메이션/원장")
        # 미리보기
        page.select_option("#zzPreview", "12")
        page.wait_for_timeout(300)
        check("통합" in page.inner_text("#zzLevel"), "단계 미리보기 Lv.12", page.inner_text("#zzLevel"))
        page.select_option("#zzPreview", "")
        page.wait_for_timeout(200)
        # 숨기기 토글 (캐릭터만 숨고 레벨·계약 카드는 남는다)
        page.click("#zzHide")
        page.wait_for_timeout(250)
        check(not page.locator("#zzSpriteBtn").is_visible(), "캐릭터 숨기기")
        check(page.locator("#zzCard").is_visible(), "숨겨도 짱구 레벨 카드는 유지")
        check("보이기" in page.inner_text("#zzHide"), "헤더 토글 라벨", page.inner_text("#zzHide"))
        page.click("#zzHide")
        page.wait_for_timeout(250)
        check(page.locator("#zzSpriteBtn").is_visible(), "캐릭터 다시 보이기")

        # ── 금일 관리 리포트 발송 업체 (계약일 기준 매달 같은 날)
        print("careDue:", json.dumps(page.evaluate("""() => ({
          dec10: App.careDue.dueMonth('2026-11-10','2026-12-10'),
          sameDay: App.careDue.dueMonth('2026-12-10','2026-12-10'),
          jan31_feb28: App.careDue.dueMonth('2026-01-31','2026-02-28'),
          jan31_mar31: App.careDue.dueMonth('2026-01-31','2026-03-31'),
          next: App.careDue.nextDue('2026-11-10','2026-12-10'),
          nextClamp: App.careDue.nextDue('2026-01-31','2026-02-28')
        })"""), ensure_ascii=False))
        check(page.evaluate("() => App.careDue.dueMonth('2026-11-10','2026-12-10')") == 1, "계약일 기준 1개월차 계산")
        check(page.evaluate("() => App.careDue.dueMonth('2026-12-10','2026-12-10')") == 0, "계약 당일은 제외")
        check(page.evaluate("() => App.careDue.dueMonth('2026-01-31','2026-02-28')") == 1, "31일 계약 → 2월 말일 도래")
        check(page.evaluate("() => App.careDue.dueMonth('2026-01-31','2026-03-31')") == 2, "31일 계약 → 3월 31일 2개월차")
        check(page.locator("#careDueCard").is_visible(), "홈 · 금일 관리 리포트 발송 업체 카드")
        today_s = page.evaluate("() => App.state.today")
        injected = page.evaluate("""(today) => {
          const y = +today.slice(0,4), m = +today.slice(5,7), d = +today.slice(8,10);
          if (d > 28) return '';
          let py = y, pm = m - 1; if (pm < 1) { pm = 12; py -= 1; }
          const day = py + '-' + String(pm).padStart(2,'0') + '-' + String(d).padStart(2,'0');
          const key = 'bonjil-contract-ledger:' + (App.state.memo && App.state.memo.path ? App.state.memo.path : 'default');
          const raw = JSON.parse(localStorage.getItem(key) || '{"entries":[]}');
          raw.entries = (raw.entries || []).filter(e => e.name !== '관리리포트테스트펜션');
          raw.entries.unshift({ key: JSON.stringify(['관리리포트테스트펜션','관리리포트테스트펜션','']), id: '관리리포트테스트펜션',
            name: '관리리포트테스트펜션', manager: '', day: day, month: day.slice(0,7), months: 6, amount: 600000 });
          localStorage.setItem(key, JSON.stringify(raw));
          App.careDue.render();
          return day;
        }""", today_s)
        if injected:
            page.wait_for_timeout(300)
            txt_due = page.inner_text("#careDueList")
            check("관리리포트테스트펜션" in txt_due and "1개월차" in txt_due, "무료 발송 대상 업체 목록", f"계약 {injected} · {txt_due.replace(chr(10), ' | ')}")
            check(page.inner_text("#careDueCount") == "1", "발송 대상 N곳 표시", page.inner_text("#careDueCount"))
            page.screenshot(path=str(SHOTS / "01b-관리리포트발송.png"))
            page.click('#careDueList [data-care-sent]')
            page.wait_for_timeout(400)
            check(page.inner_text("#careDueCount") == "0", "발송 완료 체크 → 대상 0곳", page.inner_text("#careDueList").replace(chr(10), ' | '))
            check("발송 완료 ✓" in page.inner_text("#careDueList"), "완료 표시 유지")
            page.click('#careDueList [data-care-sent]')
            page.wait_for_timeout(300)
            check(page.inner_text("#careDueCount") == "1", "발송 완료 해제")
            page.click('#careDueList [data-care-write]')
            page.wait_for_timeout(700)
            check(page.locator("#page-care").is_visible(), "관리 리포트 작성 → 관리 리포트 탭")
            check(page.input_value("#crName") == "관리리포트테스트펜션", "업체명 프리필", page.input_value("#crName"))
            page.click('#nav button[data-tab="home"]')
            page.wait_for_timeout(400)
            page.evaluate("""() => {
              const key = 'bonjil-contract-ledger:' + (App.state.memo && App.state.memo.path ? App.state.memo.path : 'default');
              const raw = JSON.parse(localStorage.getItem(key) || '{"entries":[]}');
              raw.entries = (raw.entries || []).filter(e => e.name !== '관리리포트테스트펜션');
              localStorage.setItem(key, JSON.stringify(raw));
              App.careDue.render();
            }""")
        else:
            print("  info  오늘 날짜가 29~31일이라 발송 대상 주입은 건너뜁니다.")

        # 짱구 클릭 → 카톡 답변 모달
        page.click("#zzSpriteBtn")
        page.wait_for_timeout(400)
        check(page.locator("#zzModal").is_visible(), "짱구 클릭 → 카톡 답변 모달")
        page.fill("#zrReceived", "주말에 4인 예약 가능한가요?")
        page.fill("#zrRequest", "가능 여부와 입금 안내를 짧게")
        page.click("#zrUsePaste")  # 빈 붙여넣기 → 오류 토스트만
        page.wait_for_timeout(200)
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        check(not page.locator("#zzModal").is_visible(), "짱구 모달 닫기")

        # ── 큐 · 드로어 · Enter 저장 → 자동 다음
        if page.locator(".qrow").count():
            page.locator(".qrow").first.click()
            page.wait_for_timeout(500)
            name1 = page.inner_text("#dwName")
            print("drawer:", name1, "| history:", page.locator(".hentry").count())
            check(page.locator("#dwBadges").inner_text().strip() != "", "발표일 배지", page.inner_text("#dwBadges"))
            for sel, label in (("#dwPriority", "주요업체"), ("#dwFeeQuick", "수수료"), ("#dwContract", "계약서"),
                               ("#dwContractDone", "계약 완료"), ("#dwEdit", "업체 정보 수정"), ("#dwPasteAnswer", "답변 붙여넣기")):
                check(page.locator(sel).is_visible(), f"드로어 버튼 · {label}")
            page.screenshot(path=str(SHOTS / "02-업체카드.png"))
            before = len(memo_dst.read_text(encoding="utf-8"))
            page.fill("#dwMemo", "엔터 저장 스모크")
            page.press("#dwMemo", "Enter")
            page.wait_for_timeout(1200)
            after = len(memo_dst.read_text(encoding="utf-8"))
            check(after > before, "Enter로 통화 기록 저장", f"+{after - before} bytes")
            name2 = page.inner_text("#dwName") if page.is_visible("#dwName") else "(닫힘)"
            # 오늘 목록에 1곳뿐이면 그 업체에 머무는 것이 정상이다. 밀린 목록에서 다음 이동을 따로 확인한다.
            print("  info  Enter 저장 후 화면:", name1, "→", name2)
            # 주요업체 지정
            if page.is_visible("#dwPriority"):
                page.click("#dwPriority")
                page.wait_for_timeout(400)
                check(page.evaluate("() => App.isPriority(App.state.clients[App.state.drawerKey])"), "주요업체 지정 반영")
            # 업체 정보 수정
            if page.is_visible("#dwEdit"):
                page.click("#dwEdit")
                page.wait_for_timeout(300)
                old_name = page.input_value("#edName")
                page.fill("#edManager", "스모크담당")
                page.click("#edSave")
                page.wait_for_timeout(900)
                txt = memo_dst.read_text(encoding="utf-8")
                check("스모크담당" in txt, "업체 정보 수정 → 원본 메모 저장", old_name)
            # 계약서 프리필
            if page.is_visible("#dwContract"):
                page.click("#dwContract")
                page.wait_for_timeout(500)
                check(page.locator("#page-contract").is_visible(), "드로어 → 계약서 작성 화면")
                check(page.input_value("#ctName") != "", "계약서 업체명 프리필", page.input_value("#ctName"))
        if page.is_visible("#dwClose"):
            page.click("#dwClose")
            page.wait_for_timeout(200)

        # ── 필터들 (밀린 목록에서 자동 다음 이동 확인)
        page.click('.kpi[data-filter="late"]')
        page.wait_for_timeout(300)
        if page.locator(".qrow").count() >= 2:
            page.locator(".qrow").first.click()
            page.wait_for_timeout(400)
            n1 = page.inner_text("#dwName")
            page.fill("#dwMemo", "밀린 목록 자동 이동 확인")
            page.press("#dwMemo", "Enter")
            page.wait_for_timeout(1100)
            n2 = page.inner_text("#dwName") if page.is_visible("#dwName") else "(닫힘)"
            check(n2 != n1, "저장 후 자동 다음 이동(밀린 목록)", f"{n1} → {n2}")
            if page.is_visible("#dwClose"):
                page.click("#dwClose")
                page.wait_for_timeout(200)
        page.wait_for_timeout(250)
        print("late rows:", page.locator(".qrow").count())
        page.click('#lateFilters button[data-sub="followup"]')
        page.wait_for_timeout(250)
        print("followup rows:", page.locator(".qrow").count())
        page.click('.kpi[data-filter="signal"]')
        page.wait_for_timeout(250)
        print("signal rows:", page.locator(".qrow").count())
        page.click('.kpi[data-filter="today"]')
        page.wait_for_timeout(250)

        # ── 신규 업체: 통째로 붙여넣기
        page.click("#headerNewClient")
        page.wait_for_timeout(350)
        check(page.locator("#newClientModal").is_visible(), "헤더 + 신규 업체 등록 버튼")
        page.click('#nwTabs button[data-nw="raw"]')
        page.wait_for_timeout(200)
        raw_prefill = page.input_value("#nwRaw")
        check("발표" in raw_prefill and "***" in raw_prefill, "붙여넣기 양식 머리글", raw_prefill.splitlines()[0][:40])
        page.fill("#nwRaw", raw_prefill + "*업체명(상호) : 스모크신규펜션\n담당자(대표) 정보 : 테스트\n매장 연락처 : 0507-0000-0000\n"
                  "플레이스 URL : https://naver.me/SmokeRaw1\n업체 주소 : 강원 춘천시 스모크길 1\n객실가격 : 주말 20만 / 평일 15만\n"
                  f"신규 등록일 : {page.evaluate('() => App.state.today')}\n통화내용 : 붙여넣기 등록 테스트\n")
        page.click("#nwSave")
        page.wait_for_timeout(1200)
        found = page.evaluate("() => Object.values(App.state.clients).some(c=>c.name==='스모크신규펜션')")
        check(found, "붙여넣기 → 원본 메모 추가")
        check("스모크신규펜션" in page.inner_text("#newChips") or "스모크신규펜션" in page.inner_text("#chipsCard"),
              "오늘 신규 등록 칩에 반영")

        # ── 계약서: HWP · PNG
        page.click('#nav button[data-tab="home"]')
        page.wait_for_timeout(200)
        page.evaluate("() => App.go('contract')")
        page.wait_for_timeout(400)
        page.fill("#ctName", "계약서스모크펜션")
        page.fill("#ctRep", "홍길동")
        page.fill("#ctPhone", "0507-1111-2222")
        page.fill("#ctAddress", "강원 홍천군 서면 1")
        page.select_option("#ctMonths", "6")
        page.wait_for_timeout(300)
        check(page.locator("#ctTplRows .ct-tpl-row").count() == 5, "회사 양식 등록 줄 5개(1·3·6·12·재계약3)")
        page.select_option("#ctMonths", "1")
        page.wait_for_timeout(200)
        check(page.input_value("#ctAmount") == "264000", "1개월 기본 대금 264,000원", page.input_value("#ctAmount"))
        page.select_option("#ctMonths", "renew3")
        page.wait_for_timeout(200)
        check(page.input_value("#ctAmount") == "792000", "재계약 3개월 대금 자동", page.input_value("#ctAmount"))
        page.select_option("#ctMonths", "6")
        page.wait_for_timeout(300)
        sheet = page.inner_text("#ctSheet")
        check("계약 기간" in sheet and "서비스" in sheet and "총 광고 대금" in sheet,
              "미리보기 = 광고계약서 구조")
        registered = "등록됨" in page.inner_text("#ctTplRows")
        if registered:
            check("회사 양식(.hwp)으로 저장" in page.inner_text("#ctBadge"), "등록 양식 배지", page.inner_text("#ctBadge")[:40])
        else:
            check("등록되지 않았습니다" in page.inner_text("#ctBadge"), "양식 미등록 안내 배지")
        # (계약 요약 PNG 버튼은 회사 양식(.hwp)·초안(.docx)로 바뀌어 사라졌다 — 2026-12-10 확인)
        with page.expect_download(timeout=20000) as dl3:
            page.click("#ctDocx")
        docx = SHOTS / "contract-smoke.docx"
        dl3.value.save_as(str(docx))
        check(docx.read_bytes()[:2] == b"PK", "초안(.docx) 저장", f"{docx.stat().st_size}B")
        if registered:
            with page.expect_download(timeout=30000) as dl:
                page.click("#ctFill")
            hwp = SHOTS / "contract-smoke.hwp"
            dl.value.save_as(str(hwp))
            head = hwp.read_bytes()[:8]
            check(head == bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]),
                  "회사 양식(.hwp) 계약서 생성(CFB 서명)", head.hex())
        else:
            print("  skip  회사 양식(.hwp) 미등록 — 실제 계약서 생성 시험은 등록 후에")
        page.screenshot(path=str(SHOTS / "04-계약서.png"), full_page=True)
        # 원장 등록
        page.click("#ctLedger")
        page.wait_for_timeout(600)
        check(page.evaluate("() => App.zz.ledger.month().some(e=>e.name==='계약서스모크펜션')"), "계약 원장 등록")

        # ── 실시간 브리핑
        page.click('#nav button[data-tab="secretary"][data-sub="live"]')
        page.wait_for_timeout(600)
        check(page.locator("#secLive").is_visible(), "브리핑 기본 탭 = 실시간")
        page.wait_for_timeout(400)
        check(page.locator("#livePresets .rp-chip").count() >= 8, "지역 빠른 선택 버튼", page.locator("#livePresets .rp-chip").count())
        check(page.locator("#liveRegionInput").is_visible() and page.locator("#liveMemoPick").is_visible(),
              "지역 직접 입력 · 메모 지역 자동 선택")
        memo_chips = page.locator("#liveMemoChips [data-region]").count()
        check(memo_chips > 0, "메모 지역 칩", memo_chips)
        # 빠른 선택 버튼으로 지역 고르기 (이미 켜져 있으면 그대로 둔다)
        chip = page.locator('#livePresets [data-preset="가평"]')
        was_on = 'on' in (chip.get_attribute('class') or '')
        if not was_on:
            chip.click()
            page.wait_for_timeout(250)
        note1 = page.inner_text("#livePickNote")
        check("가평" in note1 and "선택한 지역" in note1, "빠른 선택 → 선택 요약에 반영", note1[:60])
        if not was_on:
            chip.click()
            page.wait_for_timeout(200)
        page.evaluate("() => { liveStateSelected = true; }")
        page.click("#liveFetch")
        for _ in range(40):
            page.wait_for_timeout(1000)
            if page.evaluate("() => !!document.querySelector('#liveIndustry a')") or "실패" in page.inner_text("#liveStatus"):
                break
        page.wait_for_timeout(1500)
        page.wait_for_timeout(4300)  # 토스트가 사라진 뒤 화면을 찍는다
        industry = page.locator("#liveIndustry a").count()
        demand = page.locator("#liveDemand li").count()
        counts = page.inner_text("#liveCounts")
        print("live:", page.inner_text("#liveStatus")[:70], "| industry", industry, "| demand", demand)
        print("counts:", counts)
        check(industry > 0, "업계 소식(실시간 뉴스)", industry)
        check(demand > 0, "수요가 몰릴 만한 날", demand)
        check("지역 일치" in counts and "완료" in counts, "지역별 발송 카운트")
        check(page.locator("#liveFirmList .srow").count() > 0, "지역별 발송 목록")
        msg = page.input_value("#liveMsg")
        check(len(msg) > 120 and "출처" in msg, "업체에 보낼 카톡 문구", f"{len(msg)}자")
        page.screenshot(path=str(SHOTS / "03-짱구브리핑.png"), full_page=False)
        page.screenshot(path=str(SHOTS / "03-live-brief.png"), full_page=True)

        # 주제별 브리핑(기존 엔진)
        page.click('#secTabs button[data-sec="brief"]')
        page.wait_for_timeout(300)
        page.fill("#brRegion", "홍천")
        page.fill("#brName", "라메르펜션")
        page.fill("#brRate", "25")
        page.select_option("#brTopic", "fee")
        page.click("#brBuild")
        page.wait_for_timeout(900)
        out = page.input_value("#brOut")
        check(len(out) > 400, "주제별 브리핑 엔진", f"{len(out)}자")
        page.screenshot(path=str(SHOTS / "11-brief.png"), full_page=True)

        # ── 탭들
        for tab, name in (("calendar", "06-calendar"), ("diagnosis", "08-diagnosis"),
                          ("send", "09-send"), ("fee", "10-fee")):
            page.click(f'#nav button[data-tab="{tab}"]')
            page.wait_for_timeout(500)
            page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=(tab in ("send", "fee")))

        # ── 달력: 다른 달 날짜 클릭 → 그 달로 이동 + 목록
        page.click('#nav button[data-tab="calendar"]')
        page.wait_for_timeout(400)
        first_title = page.inner_text("#calTitle")
        out_cell = page.locator(".cal-cell.out").first
        out_day = out_cell.get_attribute("data-day")
        out_cell.click()
        page.wait_for_timeout(400)
        title2 = page.inner_text("#calTitle")
        check(title2 != first_title or out_day[:7] in title2, "다른 달 날짜 클릭 → 달 이동", f"{first_title} → {title2}")
        page.locator('.cal-cell[data-day="2026-11-24"]').click()
        page.wait_for_timeout(400)
        print("day list:", page.inner_text("#dayList")[:120].replace("\n", " / "))
        check(page.locator(".day-item").count() > 0, "날짜 클릭 → 그날 업체 목록")
        if page.locator(".day-item").count():
            page.locator(".day-item").first.click()
            page.wait_for_timeout(500)
            check(page.locator("#drawer").is_visible(), "날짜 목록에서 업체 → 통화 카드")
            page.click("#dwClose")
        page.screenshot(path=str(SHOTS / "13-calendar-day.png"))
        with page.expect_download(timeout=15000) as dl3:
            page.click("#icsAll")
        ics = SHOTS / "calendar.ics"
        dl3.value.save_as(str(ics))
        print("ics events:", ics.read_text(encoding="utf-8-sig").count("BEGIN:VEVENT"))

        # ── 수수료 계산
        page.click('#nav button[data-tab="fee"]')
        page.wait_for_timeout(400)
        page.fill("#feeName", "라메르펜션")
        page.fill("#feeRegion", "홍천")
        page.fill("#feeRate", "250000")
        page.fill("#feeNights", "40")
        page.wait_for_timeout(400)
        print("fee big:", page.inner_text("#feeBig"))
        with page.expect_download(timeout=20000) as dl4:
            page.click("#feePng")
        dl4.value.save_as(str(SHOTS / "fee-download.png"))

        # ── 발송 센터(폴더 스캔)
        page.click('#nav button[data-tab="send"]')
        page.wait_for_timeout(600)
        slot_txt = page.inner_text("#matGrid")
        check("2번째" in slot_txt and "사진 추가" in slot_txt, "숙박업 자료 25칸 · 사진 칸 버튼")
        check("25번" in slot_txt and "20번째" in slot_txt and "24번째" in slot_txt, "20·22·24번째 사진 칸과 25번 문구 칸")
        check(page.locator("#matGrid .slot").count() == 25, "칸 25개", page.locator("#matGrid .slot").count())
        check(page.locator("#matStartAt option").count() == 25, "시작 번호 25개")
        check(page.locator("#matGrid .slot-label").count() == 25, "칸 제목 수정 입력")

        # ── 보낼 채팅방 목록 (여러 방 연속 발송)
        check(page.locator("#roomList").count() == 1, "보낼 채팅방 목록 상자")
        check(page.locator("#roomRefresh").is_visible() and page.locator("#roomAdd").is_visible(),
              "열린 방 새로고침 · 목록 추가 버튼")
        api("/api/send/rooms", {"names": []})
        page.evaluate("() => App.state.pages.send.refresh()")
        page.wait_for_timeout(600)
        page.fill("#roomNew", "26.12.10 도휴")
        page.click("#roomAdd")
        page.wait_for_timeout(700)
        check(page.locator('#roomList input[data-room]').count() == 1, "방 목록에 추가")
        check(page.is_checked('#roomList input[data-room]'), "추가한 방 자동 선택")
        check("이 방으로 보내기" in page.inner_text("#matStart"), "1개 선택 시 버튼 문구", page.inner_text("#matStart"))
        page.fill("#roomNew", "멍때리개")
        page.click("#roomAdd")
        page.wait_for_timeout(700)
        check(page.locator('#roomList input[data-room]').count() == 2, "방 두 개")
        check("2개 방 순서대로" in page.inner_text("#matStart"), "여러 개 선택 시 버튼 문구", page.inner_text("#matStart"))
        page.screenshot(path=str(SHOTS / "09b-send-rooms.png"), clip={"x": 0, "y": 0, "width": 1560, "height": 620})

        # ── 문구 자동 저장 (포커스 아웃 · 800ms 디바운스)
        before = api("/api/send/state")["materials"]["texts"].get("3", "")
        page.fill('#matGrid textarea[data-text="3"]', "자동 저장 확인 문구")
        page.wait_for_timeout(1500)
        check("자동 저장됨" in page.inner_text("#matMsg"), "문구 자동 저장 안내", page.inner_text("#matMsg"))
        saved = api("/api/send/state")["materials"]["texts"].get("3", "")
        check(saved.startswith("자동 저장 확인"), "자동 저장이 서버에 반영", saved[:20])
        page.fill('#matGrid textarea[data-text="3"]', before)
        page.wait_for_timeout(1200)
        api("/api/send/rooms", {"names": []})

        page.screenshot(path=str(SHOTS / "09-send.png"), full_page=True)

        # ── 알림 토글
        page.click('#nav button[data-tab="home"]')
        page.wait_for_timeout(300)
        page.click("#notifyToggle")
        page.wait_for_timeout(400)
        check(page.evaluate("() => localStorage.getItem('sotong:notify')==='1'"), "알림 켜기 토글")
        page.click("#notifyToggle")
        page.wait_for_timeout(200)

        # ── 진단 prefill
        if page.locator(".qrow").count():
            page.locator(".qrow").first.click()
            page.wait_for_timeout(400)
            page.click('#dwLinks button[data-a="diag"]')
            page.wait_for_timeout(500)
            print("diag prefill:", page.input_value("#dgName"), page.input_value("#dgPlace"))
            check(page.input_value("#dgPlace") != "", "진단 리포트 프리필")

        # ── 메모 연결 해제 상태
        api("/api/memo/disconnect", {})
        page2 = ctx.new_page()
        errs2 = []
        page2.on("pageerror", lambda e: errs2.append(str(e)))
        page2.goto(f"http://127.0.0.1:{PORT}/", wait_until="networkidle")
        page2.wait_for_timeout(900)
        check(page2.locator("#connectNow").count() > 0, "메모 연결 안내", len(errs2))
        page2.screenshot(path=str(SHOTS / "16-no-memo.png"))

        # ── 진짜 '무창 실행' 정지 API
        print("health:", api("/api/health")["version"])
        browser.close()

    print("ERRORS:", len(errors))
    for e in errors[:20]:
        print(" -", e)
    httpd.shutdown()
    if problems:
        print("실패 항목:", problems)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
