# 소통달력 PRO · 본질을 더하다

기존 `소통달력`(메모 기반 일정·통화 큐) + `짱구비서`(펜션 영업 브리핑·카톡 답장) +
`7쪽 진단 리포트 생성기` + `카톡 발송 센터` + `수수료 리포트`를 하나로 합친
윈도우용 로컬 웹앱입니다. 파이썬 표준 라이브러리만으로 동작하고,
화면은 `127.0.0.1:3458`에서 열립니다.

## 실행

```
설치.bat   (최초 1회: .venv + playwright 선택 설치)
실행.bat   (검은 창 없이 pythonw 로 켜짐 · 브라우저 자동 열림)
종료.bat   (포트 3458~3467 정상 종료)
```

## 구조

| 경로 | 역할 |
|---|---|
| `app/main.py` | 진입점 |
| `app/server.py` | 로컬 HTTP 서버(SPA + API), 127.0.0.1 전용 |
| `app/memo.py` | 원본 메모 읽기·쓰기 어댑터 (UTF-8/UTF-16LE·BE/EUC-KR, 바이트 단위 삽입, 백업·검증) |
| `app/briefing.py` | 펜션 영업 브리핑 엔진 (사실 자료 + 4전문가 기준 + Gemini/복붙) |
| `app/live.py` | 실시간 지역 브리핑 (Google News RSS · Open-Meteo/wttr.in · 지역 업체 매칭) |
| `app/clients.py` | 원본 메모 → 업체 목록(서버 쪽 가벼운 해석) |
| `app/contract.py` | 계약서 — 회사 .hwp 양식 보관/채우기(data/contract-templates) · 초안(.docx) |
| `app/hwp_fill.py` | 한글(HWP 5.x) 양식 채우기 — OLE2 컨테이너 읽기/쓰기 + PARA_TEXT 치환 (표준 라이브러리만) |
| `app/reply.py` | 카톡 답장 초안 (kakao-reply-manual.md + 서명 규칙) |
| `app/llm.py` | Gemini 호출 (.env → 기존 소통달력 DPAPI 키 순서) |
| `app/studio.py` | `%LOCALAPPDATA%\BonjilDailyContactsTeam` 탐색, 파일/폴더 선택, 클립보드 |
| `app/kakao.py` | 카톡 발송 센터 (보고서·25칸 자료), 진행 로그·중단 |
| `app/diag.py` | 진단 리포트 작업 큐 (수집 → AI → 7쪽) |
| `app/collector.py` `naver.py` `maps.py` `net.py` `geo.py` | 수집 |
| `app/promptkit.py` `template.py` `report.py` | 진단 프롬프트·7쪽 템플릿·PDF/PNG |
| `app/browser.py` `ai.py` `config.py` `util.py` | 공용 |
| `app/updater.py` | GitHub 자동 업데이트 (실행 직전에 version.json 확인 → zip 교체, data·output 보존) |
| `web/analyze.js` | 기존 `analyze()` 파서 1:1 이식(브라우저에서 직접 실행) |
| `web/zz.js` | 짱구 캐릭터(0~12단계 스프라이트) · 계약 원장 · 짱구 비서 모달 |
| `web/alerts.js` | 재통·오늘 할 일 알림 (Notification API + 화면 배너 + 소리) |
| `web/contract.js` · `web/contract-hwp.js` · `web/contract-templates.js` | 계약서 화면(양식 등록·미리보기·원장) · 기본 HWP 양식(3·6·12개월) · 요약 PNG |
| `assets/zz/` | 캐릭터 스프라이트(기존 소통달력 내장 시트에서 추출) + manifest |
| `web/core.js` … | SPA 모듈 (홈·달력·짱구비서·진단·발송·수수료·설정) |

## 자동 업데이트

`실행.bat` → `run_hidden.vbs` 가 `app/main.py` 앞에서 `app/updater.py` 를 먼저 돌린다.
새 `.py` 파일이 그 실행부터 바로 올라오게 하려는 것이다.

- 원격 확인: `https://raw.githubusercontent.com/seungilyoon9069/bonzil-sotong-pro/main/version.json` (3초 제한)
- 새 버전일 때만: `https://github.com/seungilyoon9069/bonzil-sotong-pro/archive/refs/heads/main.zip` (20초 제한)
- 덮어쓰는 것: `app/`, `web/`, `assets/`, `samples/`, `version.json`, 배치·설명 파일
- 절대 안 건드리는 것: `data/`, `output/`, `backups/`, `.env`, `work/`, `devtest/`
- 바꾼 파일은 `backups/update-<시각>/` 에 먼저 복사(최근 3개 보관). 실패해도 예외 없이 이전 버전으로 실행.
- 상태: `data/update_status.json`, 기록: `data/update.log`, 설정 화면 버전 옆에 마지막 결과 표시.

버전 올려 배포할 때는 `version.json` 의 `version`/`build` 만 올리고 `python devtest/export_github.py` 로
깨끗한 폴더를 만든 뒤 그 폴더에서 commit·push 한다(zip 과 같은 파일 목록).

## 데이터 원칙

1. 원본 메모(.txt)가 유일한 원본이다. 앱은 같은 문법으로 읽고 되쓴다.
2. 모든 쓰기는 `memo.insert_log / change_memo / append_client`만 통과한다.
3. 쓰기 전 `backups/`에 타임스탬프 백업, 쓴 뒤 바이트 해시 검증, 실패 시 자동 복원.
4. 인코딩·줄바꿈을 보존한다. EUC-KR에 없는 글자는 저장을 거부한다.

## 테스트

```bash
python -m py_compile app/*.py
python devtest/test_memo.py        # 인코딩·백업·삽입 위치·동시 변경 감지
python devtest/test_parse.py       # 기존 진단 모듈(JSON·지도·템플릿·GEO·프롬프트)
python devtest/test_diag_demo.py   # 샘플 → 7쪽 PDF·PNG
python devtest/ui_smoke.py         # headless 브라우저로 화면·기록·신규등록·수정 확인
```

`ui_smoke.py`는 리눅스 개발 환경 기준이며 `LD_LIBRARY_PATH`를 자동 설정합니다.
윈도우에서는 `devtest/ui_smoke.py` 없이 실제 PC에서 확인하세요.

## 패키징

`downloads/bonzil-sotong-pro.zip`에는 `app`, `web`, `assets`, `samples`,
`devtest`, `version.json`, `설치.bat`, `실행.bat`, `종료.bat`, `run_hidden.vbs`,
`사용설명서.txt`, `.env.example`만 들어갑니다.
(`.env`, `data`, `output`, `backups`, `work`, `__pycache__`, `.venv` 제외)

```bash
python devtest/build_zip.py        # zip 만들기
python devtest/test_package.py     # 개인정보·키 검사
python devtest/export_github.py    # GitHub 에 올릴 깨끗한 폴더
```
