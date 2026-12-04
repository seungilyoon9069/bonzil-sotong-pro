@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title 소통달력 PRO 종료

echo.
echo  소통달력 PRO 를 종료합니다...
echo.

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" "app\stop.py"
  goto done
)

where py >nul 2>nul
if errorlevel 1 goto trypython
py -3 "app\stop.py"
goto done

:trypython
where python >nul 2>nul
if errorlevel 1 goto powershell
python "app\stop.py"
goto done

:powershell
rem 파이썬이 없으면 포트로 프로세스를 찾아 종료한다.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$p=3458..3467 | ForEach-Object { Get-NetTCPConnection -LocalPort $_ -State Listen -ErrorAction SilentlyContinue }; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Write-Host '  종료했습니다.' } else { Write-Host '  실행 중이 아닙니다.' }"

:done
echo.
timeout /t 3 >nul
exit /b 0
