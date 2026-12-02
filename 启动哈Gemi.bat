@echo off
title HaGemi Dev Launcher (Unified Edition)
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

set "PY_CMD="
if exist "C:\Python314\python.exe" (
    "C:\Python314\python.exe" -c "import PyQt6" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=C:\Python314\python.exe"
)
if not defined PY_CMD if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import PyQt6" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=.venv\Scripts\python.exe"
)
if not defined PY_CMD if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -c "import PyQt6" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
)
if not defined PY_CMD set "PY_CMD=python"

:START_APP
powershell -NoProfile -Command "foreach($p in Get-CimInstance Win32_Process){if($p.CommandLine -match 'main(_dynamic)?\.py'){Stop-Process $p.ProcessId -Force -EA 0}}" >nul 2>&1
ping -n 2 127.0.0.1 >nul
echo [DEV] Using Python: %PY_CMD%
echo [DEV] Starting Ha-Gemi Unified Edition (main.py, default: dynamic)...
start "HaGemi" /B "%PY_CMD%" "main.py"

:WAIT_CMD
echo.
echo --------------------------------------------------------
echo   [R] Restart   [K] Kill Process   [Q] Quit
echo --------------------------------------------------------
choice /C RKQ /N /M "Select [R/K/Q]: "
if errorlevel 3 goto QUIT_APP
if errorlevel 2 goto KILL_ONLY
if errorlevel 1 goto START_APP
goto WAIT_CMD

:KILL_ONLY
powershell -NoProfile -Command "foreach($p in Get-CimInstance Win32_Process){if($p.CommandLine -match 'main(_dynamic)?\.py'){Stop-Process $p.ProcessId -Force -EA 0}}" >nul 2>&1
echo [DEV] Stopped Ha-Gemi.
goto WAIT_CMD

:QUIT_APP
powershell -NoProfile -Command "foreach($p in Get-CimInstance Win32_Process){if($p.CommandLine -match 'main(_dynamic)?\.py'){Stop-Process $p.ProcessId -Force -EA 0}}" >nul 2>&1
exit /b 0
