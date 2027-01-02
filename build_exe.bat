@echo off
title Build Ha-Gemi Executable
cd /d "%~dp0"

echo ===================================================
echo   Building Ha-Gemi Desktop Pet Executable (.exe)
echo ===================================================

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
)

echo [INFO] Using compiler: %PY_EXE%
"%PY_EXE%" -m PyInstaller HaGemi.spec --noconfirm --distpath dist --workpath build
if errorlevel 1 (
    echo.
    echo [ERROR] PyInstaller build failed!
    pause
    exit /b 1
)

robocopy "assets" "dist\Ha-Gemi\assets" /E /XD rig_parts _backup_ears >nul
if errorlevel 8 (
    echo [ERROR] Copying the assets failed!
    pause
    exit /b 1
)
copy /Y "config.example.json" "dist\Ha-Gemi\config.example.json" >nul
copy /Y "THIRD_PARTY_NOTICES.md" "dist\Ha-Gemi\THIRD_PARTY_NOTICES.md" >nul
copy /Y "LICENSE" "dist\Ha-Gemi\LICENSE" >nul
copy /Y "dist\Ha-Gemi\Ha-Gemi.exe" "dist\Ha-Gemi\Ha-Gemi-Dynamic.exe" >nul
echo.
echo [SUCCESS] Build finished! Unified executable is at dist\Ha-Gemi\Ha-Gemi.exe
echo [INFO] Also generated Ha-Gemi-Dynamic.exe alias for seamless auto-update from legacy Dynamic builds.
pause
