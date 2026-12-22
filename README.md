# Air Mouse (Clean Offline Edition)

Offline-first, modular OpenCV + MediaPipe hand-tracking mouse and CAD 3D
navigation controller with a lightweight CustomTkinter HUD.

## Highlights

- **100% offline at runtime** — uses locally vendored
  `models/hand_landmarker.task` (verified by `models/SHA256SUMS.txt`). Zero
  network calls, CDNs, or telemetry.
- **Modular architecture** — capture, tracking, OS input control, rendering,
  configuration, and UI live in separate focused modules under `air_mouse/`.
- **Compact live status bar** — shows FPS, active camera index, tracking state,
  gesture mode, pause/resume hotkey (`F8`), and emergency kill-switch (`F12`).
- **Demo-ready overlays** — minimal hand bounding box and landmark skeleton can
  be toggled off via **Show Overlays** or `--no-overlay`.
- **Precision tuning** — deadzone radius (px), One-Euro smoothing, pinch
  sensitivity, active reach area, and scroll speed configurable in the UI or
  via `config/user_config.json`.
- **Clear visual feedback** — dedicated state pills and on-frame indicators
  for Click, Drag, Scroll (`▲`/`▼`), and CAD holds (`ORBIT`/`PAN`/`ZOOM`).
- **Graceful fallbacks** — friendly console/UI errors when no webcam is found,
  the model file is missing, global hotkeys are blocked, or OS input injection
  is denied.

## Plug-and-Play Setup (Mechanical Engineers & Sales)

No terminal commands required for end users. Start with the plain-English
[`QUICK_START.txt`](QUICK_START.txt) guide, and choose the distribution method
that fits your team:

1. **One-Click Launch (`Start_Air_Mouse.bat`)**
   Double-click **`Start_Air_Mouse.bat`**. On first launch it automatically
   creates a local `venv`, installs dependencies (preferring a local offline
   wheel bundle if present), runs a self-check, and launches cleanly with no
   console window on subsequent runs.
   - Inside the app, click **`CAD Mode (Engineers)`** for full 3D Orbit/Pan/Zoom
     with overlay guides, or **`Demo Mode (Sales)`** for a clean presentation
     feed with simplified, accidental-trigger-free gestures.
2. **Offline USB / SharePoint Bundle (`Prepare_Offline_USB.bat`)**
   Run **`Prepare_Offline_USB.bat`** once on a networked PC matching your team's
   Windows + Python version. Zip/copy the folder (skip `venv\`) and share it.
   Recipients unzip and double-click **`Start_Air_Mouse.bat`** completely offline.
3. **Standalone Zero-Python App (`packaging\Build_Standalone_EXE.bat`)**
   Run **`packaging\Build_Standalone_EXE.bat`** on a prepared build machine to
   create `dist\AirMouse\AirMouse.exe`. Share that folder so users never need
   Python installed at all.

## Requirements

- **Python:** `3.12` through `3.13` (tested on `3.13.14`; `numpy==2.5.4` requires Python `>= 3.12`)
- **Hardware:** Standard USB or built-in webcam (runs on CPU)
- **Dependencies:** See [`requirements.txt`](requirements.txt) and
  [`requirements-lock/README.md`](requirements-lock/README.md) for offline wheel
  installation.

## Quick Start

### Option A: Standard Setup (Virtual Environment)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

### Option B: Air-Gapped / Offline Setup

See [`requirements-lock/README.md`](requirements-lock/README.md) to install via:

```powershell
python -m pip install --no-index --find-links requirements-lock/wheels -r requirements-lock/requirements-full.lock.txt
python main.py --check-only
python main.py
```

### Windows Convenience Launcher

Double-click or run `run_air_mouse.bat`. It checks `venv\Scripts\python.exe`
first and falls back to `python` on `PATH`.

## CLI Options

```text
python main.py [--camera INDEX] [--config PATH] [--model PATH]
               [--no-overlay] [--no-preview] [--check-only]
```

| Flag | Description |
| --- | --- |
| `--camera INDEX` | Override default webcam index (e.g. `0`, `1`). |
| `--config PATH` | Path to a custom user configuration JSON file. |
| `--model PATH` | Override path to `hand_landmarker.task` (or set `AIR_MOUSE_MODEL_PATH`). |
| `--no-overlay` | Start with bounding box/landmark overlays hidden (Demo mode). |
| `--no-preview` | Start with the video preview disabled for lowest CPU usage. |
| `--check-only` | Verify Python version, local model file, and core imports without opening the GUI. |

## Hotkeys & Safety Controls

| Hotkey | Action |
| --- | --- |
| `F8` | Pause / Resume tracking (releases all held buttons/keys) |
| `F12` | Emergency Kill-Switch (stops tracking immediately and releases holds) |
| `Ctrl+Shift+Esc` | Alternate global Emergency Kill-Switch (when global hooks are permitted) |
| Move cursor to `(0, 0)` | PyAutoGUI failsafe abort |

> If corporate AV/EDR blocks global `pynput` hooks, `F8` and `F12` continue to
> work whenever the Air Mouse window has focus.

## Configuration JSON

- Defaults live in `config/default_config.json` (version-controlled).
- Your personal changes (tuning sliders, camera index, calibration, custom
  gesture mappings) are saved automatically to `config/user_config.json`, which
  is ignored by `.gitignore`.

## Running Tests (Offline, No Webcam Needed)

```powershell
python -m unittest discover -s tests -v
```

## Project Layout

```text
air-mouse-clean/
├── air_mouse/
│   ├── __init__.py
│   ├── camera.py            # Threaded OpenCV capture & camera probing
│   ├── config.py            # JSON config load/merge/validate/save + presets + frozen paths
│   ├── constants.py         # Landmarks, gestures, actions, presets, hotkeys
│   ├── filters.py           # One-Euro filter, Deadzone filter, geometry helpers
│   ├── gui.py               # CustomTkinter control panel, quick modes & status HUD
│   ├── hud_state.py         # Decoupled immutable/snapshot HUD state dataclasses
│   ├── input_controller.py  # Safe local OS input wrapper (pyautogui + pynput)
│   ├── renderer.py          # Lightweight OpenCV overlay & demo-mode renderer
│   └── tracker.py           # Offline MediaPipe tracking & gesture engine
├── config/
│   └── default_config.json
├── models/
│   ├── hand_landmarker.task
│   └── SHA256SUMS.txt
├── packaging/
│   ├── air_mouse.spec           # PyInstaller standalone EXE spec (onedir)
│   └── Build_Standalone_EXE.bat # One-click zero-Python bundle builder
├── requirements-lock/
│   ├── README.md
│   └── requirements-full.lock.txt
├── tests/
│   └── test_core.py
├── .gitignore
├── main.py
├── Prepare_Offline_USB.bat  # One-click offline wheel bundle builder
├── QUICK_START.txt          # Plain-English guide for Engineers & Sales
├── README.md
├── requirements.txt
├── run_air_mouse.bat        # Forwards cleanly to Start_Air_Mouse.bat
├── SECURITY_AND_IT_NOTES.md
└── Start_Air_Mouse.bat      # Primary one-click plug-and-play launcher
```

## Troubleshooting

- **No webcam detected:** Try another index (`0`, `1`, `2`) in the Controls tab
  or via `--camera 1`. Verify OS Camera Privacy settings allow Python.
- **Model file missing:** Ensure `models/hand_landmarker.task` exists, or pass
  `--model <path>`.
- **`INPUT BLOCKED` banner:** Your OS or corporate security policy blocked
  synthetic mouse/keyboard input. Tracking continues in Monitor-Only mode. See
  [`SECURITY_AND_IT_NOTES.md`](SECURITY_AND_IT_NOTES.md).
