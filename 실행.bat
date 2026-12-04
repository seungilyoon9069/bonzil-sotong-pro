@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

rem 검은 창이 남지 않도록 VBScript 로 pythonw 를 숨김 실행한다.
if exist "run_hidden.vbs" (
  start "" wscript.exe //nologo "%~dp0run_hidden.vbs"
  exit /b 0
)

rem VBS 가 없을 때만 오는 길 — 그래도 업데이트를 먼저 확인한다
if not exist "app\updater.py" goto skipupdate
if exist ".venv\Scripts\pythonw.exe" (
  ".venv\Scripts\pythonw.exe" "app\updater.py"
) else (
  pythonw "app\updater.py"
)
:skipupdate
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "app\main.py"
  exit /b 0
)
where pythonw >nul 2>nul
if errorlevel 1 goto nopython
start "" pythonw "app\main.py"
exit /b 0

:nopython
echo.
echo  [Python 없음] 먼저 설치 파일(설치.bat)을 실행해 주세요.
echo  https://www.python.org/downloads/windows/
echo.
pause
exit /b 1
