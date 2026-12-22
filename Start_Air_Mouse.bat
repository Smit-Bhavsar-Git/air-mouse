@echo off
setlocal
title Air Mouse
cd /d "%~dp0"

set "VENV_PY=%~dp0venv\Scripts\python.exe"
set "VENV_PYW=%~dp0venv\Scripts\pythonw.exe"
set "WHEEL_DIR=%~dp0requirements-lock\wheels"

rem ── Fast path: already set up and passing offline check ─────────
if exist "%VENV_PY%" (
    "%VENV_PY%" main.py --check-only >nul 2>&1
    if not errorlevel 1 goto :launch
)

echo.
echo ============================================================
echo   Air Mouse - First-Time Plug-and-Play Setup
echo ============================================================
echo   Preparing Air Mouse on this computer.
echo   This only runs once and usually takes 1-2 minutes.
echo ============================================================
echo.

rem ── If venv exists, verify its Python actually runs (handles copied folders) ──
if exist "%VENV_PY%" (
    "%VENV_PY%" --version >nul 2>&1
    if errorlevel 1 (
        echo [INFO] Detected stale environment from another PC. Rebuilding...
        rmdir /s /q venv
    ) else (
        goto :install_deps
    )
)

rem ── Find a compatible Python (3.12 - 3.13) ──────────────────────
set "SYS_PY="
for %%V in (3.13 3.12) do (
    if not defined SYS_PY (
        py -%%V --version >nul 2>&1
        if not errorlevel 1 set "SYS_PY=py -%%V"
    )
)
if not defined SYS_PY (
    python --version >nul 2>&1
    if not errorlevel 1 set "SYS_PY=python"
)

if not defined SYS_PY (
    echo [ERROR] Python 3.12 - 3.13 was not found on this PC.
    echo.
    echo   Option 1: Ask IT to install Python 3.13, then double-click
    echo             Start_Air_Mouse.bat again.
    echo   Option 2: Ask your team lead for the standalone AirMouse.exe
    echo             folder (no Python install needed).
    echo.
    pause
    exit /b 1
)

echo [1/3] Creating local app environment using %SYS_PY% ...
%SYS_PY% -m venv venv
if errorlevel 1 (
    echo.
    echo [ERROR] Could not create the local app environment.
    echo Check that you have write permission in this folder and try again.
    echo.
    pause
    exit /b 1
)

:install_deps
if exist "%WHEEL_DIR%\*.whl" (
    echo [2/3] Installing from local offline bundle (no internet required)...
    "%VENV_PY%" -m pip install --disable-pip-version-check --no-index --find-links "%WHEEL_DIR%" -r "requirements-lock\requirements-full.lock.txt"
) else (
    echo [2/3] Installing required Air Mouse components...
    "%VENV_PY%" -m pip install --disable-pip-version-check -r "requirements.txt"
)

if errorlevel 1 (
    echo.
    echo ============================================================
    echo   [ERROR] Setup could not install required components.
    echo ============================================================
    echo   If this PC is offline or behind a corporate firewall:
    echo     Ask IT or your team lead to run Prepare_Offline_USB.bat
    echo     on an internet-connected PC and share the folder with you.
    echo.
    pause
    exit /b 1
)

echo [3/3] Verifying Air Mouse installation...
"%VENV_PY%" main.py --check-only
if errorlevel 1 (
    echo.
    echo ============================================================
    echo   [ERROR] Setup finished, but a required file is missing.
    echo ============================================================
    echo   Review the messages above and try again, or contact IT.
    echo.
    pause
    exit /b 1
)

:launch
if exist "%VENV_PYW%" (
    start "" "%VENV_PYW%" main.py %*
    exit /b 0
)
"%VENV_PY%" main.py %*
if errorlevel 1 (
    echo.
    echo Air Mouse closed with an error. Review details above.
    pause
    exit /b 1
)
exit /b 0
