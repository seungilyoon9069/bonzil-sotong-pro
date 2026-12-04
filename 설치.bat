@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Sotong Calendar PRO - Setup

echo.
echo  ============================================================
echo   소통달력 PRO · 설치
echo  ============================================================
echo.

set "PY="
where py >nul 2>nul
if errorlevel 1 goto trypython
py -3 -c "import sys" >nul 2>nul
if errorlevel 1 goto trypython
set "PY=py -3"
goto found

:trypython
where python >nul 2>nul
if errorlevel 1 goto nopython
python -c "import sys" >nul 2>nul
if errorlevel 1 goto nopython
set "PY=python"
goto found

:found
echo  Python 확인: %PY%
%PY% -c "import sys; print('  Python', sys.version.split()[0])"

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  [1/3] 전용 환경(.venv)을 만듭니다. 1분 정도 걸립니다.
  %PY% -m venv .venv
) else (
  echo.
  echo  [1/3] 전용 환경이 이미 있습니다.
)
if not exist ".venv\Scripts\python.exe" goto venvfail

set "VPY=.venv\Scripts\python.exe"

echo  [2/3] pip 준비
"%VPY%" -m pip install --upgrade pip --quiet --disable-pip-version-check

echo  [3/3] 화면 캡처 라이브러리(playwright) 설치
echo        실패해도 설치된 Edge/Chrome 으로 PDF·이미지를 만듭니다.
"%VPY%" -m pip install playwright --quiet --disable-pip-version-check
if errorlevel 1 (
  echo        ! playwright 건너뜀. Edge/Chrome 으로 대신 동작합니다.
) else (
  echo        완료. 브라우저를 따로 내려받지 않고 설치된 Edge/Chrome 을 씁니다.
)

echo.
echo  ============================================================
echo   설치가 끝났습니다. 이제 '실행.bat'을 두 번 눌러 주세요.
echo  ============================================================
echo.
pause
exit /b 0

:venvfail
echo.
echo  [문제] .venv 를 만들지 못했습니다.
echo   - Python 설치 때 "Add python.exe to PATH" 를 체크했는지 확인하세요.
echo   - Python 3.10 이상: https://www.python.org/downloads/windows/
echo.
pause
exit /b 1

:nopython
echo.
echo  [Python 없음]
echo   1. https://www.python.org/downloads/windows/ 접속
echo   2. "Windows installer (64-bit)" 내려받기
echo   3. 첫 화면에서 "Add python.exe to PATH" 체크 후 Install Now
echo   4. 이 창을 닫고 설치 파일을 다시 실행
echo.
start "" https://www.python.org/downloads/windows/
pause
exit /b 1
