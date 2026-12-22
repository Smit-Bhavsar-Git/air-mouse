@echo off
setlocal
title Air Mouse - Build Standalone EXE
cd /d "%~dp0.."

set "VENV_PY=%CD%\venv\Scripts\python.exe"

echo.
echo ============================================================
echo   Air Mouse - Standalone EXE Builder (Zero-Python Bundle)
echo ============================================================
echo.

if not exist "%VENV_PY%" (
    echo [ERROR] Local venv not found.
    echo Run Start_Air_Mouse.bat once first to create and populate venv\.
    pause
    exit /b 1
)

if not exist "models\hand_landmarker.task" (
    echo [ERROR] Missing offline model: models\hand_landmarker.task
    pause
    exit /b 1
)

"%VENV_PY%" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller into local venv...
    "%VENV_PY%" -m pip install --disable-pip-version-check pyinstaller
    if errorlevel 1 (
        echo.
        echo [ERROR] Could not install PyInstaller.
        pause
        exit /b 1
    )
)

echo Building dist\AirMouse\AirMouse.exe ...
echo.
"%VENV_PY%" -m PyInstaller --clean --noconfirm "packaging\air_mouse.spec"
if errorlevel 1 (
    echo.
    echo [ERROR] Build failed. Review details above.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Build complete!
echo ============================================================
echo   Output folder: dist\AirMouse\
echo   Share the entire dist\AirMouse\ folder (zip it) with
echo   Mechanical Engineers or Sales teams.
echo   They just unzip it and double-click AirMouse.exe.
echo   No Python installation or internet required!
echo ============================================================
echo.
pause
