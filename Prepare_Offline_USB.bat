@echo off
setlocal
title Air Mouse - Prepare Offline USB Bundle
cd /d "%~dp0"

echo.
echo ============================================================
echo   Air Mouse - Offline USB / SharePoint Bundle Builder
echo ============================================================
echo   Run this ONCE on a networked PC matching your team's
echo   Windows + Python version. Recipients can then double-click
echo   Start_Air_Mouse.bat completely offline.
echo ============================================================
echo.

set "PY_CMD="
if exist "%~dp0venv\Scripts\python.exe" (
    set "PY_CMD=%~dp0venv\Scripts\python.exe"
) else (
    for %%V in (3.13 3.12) do (
        if not defined PY_CMD (
            py -%%V --version >nul 2>&1
            if not errorlevel 1 set "PY_CMD=py -%%V"
        )
    )
)
if not defined PY_CMD (
    python --version >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERROR] Python 3.12 - 3.13 not found on this PC.
    pause
    exit /b 1
)

if not exist "models\hand_landmarker.task" (
    echo [ERROR] Offline model file missing: models\hand_landmarker.task
    echo Restore it before sharing this bundle.
    pause
    exit /b 1
)

if not exist "requirements-lock\wheels" mkdir "requirements-lock\wheels"

echo Downloading locked offline wheels into requirements-lock\wheels ...
echo (Using: %PY_CMD%)
echo.
"%PY_CMD%" -m pip download -r "requirements-lock\requirements-full.lock.txt" -d "requirements-lock\wheels"
if errorlevel 1 (
    echo.
    echo [ERROR] Download failed. Check internet/proxy access and try again.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Offline bundle ready!
echo ============================================================
echo   How to share with Engineers or Sales:
echo     1. Copy or zip this entire folder (skip the venv\ folder).
echo     2. Share via USB drive or SharePoint/OneDrive.
echo     3. Recipients unzip it and double-click Start_Air_Mouse.bat.
echo        No internet access is required on their PC.
echo ============================================================
echo.
pause
