# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Air Mouse (standalone onedir Windows bundle).

Produces dist/AirMouse/AirMouse.exe with the offline MediaPipe model,
default JSON config, and CustomTkinter assets bundled locally.
No Python installation is required on target user laptops.
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None

REPO_ROOT = Path(SPECPATH).resolve().parent

ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all("customtkinter")
mp_datas = collect_data_files("mediapipe")

datas = [
    (str(REPO_ROOT / "models" / "hand_landmarker.task"), "models"),
    (str(REPO_ROOT / "models" / "SHA256SUMS.txt"), "models"),
    (str(REPO_ROOT / "config" / "default_config.json"), "config"),
    *ctk_datas,
    *mp_datas,
]

hiddenimports = [
    *ctk_hiddenimports,
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
]

a = Analysis(
    [str(REPO_ROOT / "main.py")],
    pathex=[str(REPO_ROOT)],
    binaries=ctk_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "unittest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AirMouse",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AirMouse",
)
