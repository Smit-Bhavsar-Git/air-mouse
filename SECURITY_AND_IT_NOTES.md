# Security & Corporate IT Notes

This document summarizes how **Air Mouse** interacts with the host OS, endpoint
security software, and corporate environments.

## 1. Local OS Input APIs Only

Cursor control and gesture actions are issued exclusively through local OS input
libraries:

- **`pyautogui`** — pointer movement, scroll events, and shortcut chords.
- **`pynput`** — mouse button press/release, modifier holds for CAD navigation,
  and optional global hotkey listening (`F8` pause/resume, `F12` /
  `Ctrl+Shift+Esc` emergency kill-switch).

Platform APIs invoked under the hood by those libraries:

- **Windows:** `SendInput` and optional low-level keyboard hook (`WH_KEYBOARD_LL`).
- **macOS:** Quartz / CoreGraphics events and Accessibility APIs.
- **Linux:** X11 (`XTest` / `libX11`).

No kernel drivers, elevated services, or browser extensions are installed.

## 2. Offline-First & Zero Telemetry

- **No outbound network calls at startup or runtime.** All automatic model
  download logic has been removed.
- **No telemetry, analytics, crash reporting, or remote logging.**
- **Local model file:** `models/hand_landmarker.task` is vendored locally and
  can be verified with `models/SHA256SUMS.txt`. You can also point to an
  IT-approved path using `--model <path>` or `AIR_MOUSE_MODEL_PATH`.
- **No remote UI assets:** CustomTkinter uses only locally bundled themes and
  fonts. No CDNs, web fonts, or remote icons are referenced.

## 3. Camera & Privacy Handling

- Webcam frames are captured via OpenCV (`cv2.VideoCapture`) and processed
  strictly in volatile RAM.
- Frames are **never** written to disk, recorded, or transmitted.
- Preview rendering is optional and can be disabled via **Show Camera Preview**
  or `--no-preview`.

## 4. Expected IT / AV / OS Permission Prompts

Corporate endpoint security (AV/EDR) or OS privacy controls may prompt or block:

1. **Camera Access:** Allow Python/the terminal under OS Camera Privacy
   settings. If no camera is found or access is denied, the app reports a clear
   error instead of crashing.
2. **Input-Hooking / Synthetic Input Heuristics:** Because `pynput` registers a
   low-level keyboard listener for global hotkeys and sends synthetic input,
   some EDR/AV tools may flag or block it.
   - If global hotkeys are blocked, in-app `F8` and `F12` shortcuts remain active
     when the window is focused.
   - If OS synthetic input permissions are blocked (e.g., macOS Accessibility /
     Input Monitoring or restricted desktop policy), the tracker gracefully
     switches to **Monitor-Only (`INPUT BLOCKED`)** mode with a visible alert.
3. **Windows UIPI (User Interface Privilege Isolation):** A standard-privilege
   process cannot inject cursor/key events into an elevated (Administrator)
   window. Do not elevate the app unnecessarily; run both apps at the same
   privilege level only if IT policy allows.

## 5. Built-In Safety Controls

- **`F8`** — Pause / Resume tracking (releases all held buttons and modifier keys).
- **`F12`** or **`Ctrl+Shift+Esc`** — Emergency Kill-Switch (stops tracking,
  releases all holds immediately, locks state to `KILLED` until restarted).
- **Top-Left Corner Failsafe:** PyAutoGUI `FAILSAFE=True` stops tracking and
  releases all holds if the cursor is forced to `(0, 0)`.
- **Hand-Loss Failsafe:** All held mouse buttons and modifier keys (`Shift`,
  `Ctrl`, middle/left/secondary buttons) are released whenever the hand leaves
  the camera frame.

## 6. Note on Vendored Model Binary

`models/hand_landmarker.task` (~7.8 MB) is included so the repository works
offline out of the box. If your organization prohibits binary model artifacts in
Git, remove it from Git tracking, add it to an internal artifact store, and pass
its path via `--model` or `AIR_MOUSE_MODEL_PATH`.
