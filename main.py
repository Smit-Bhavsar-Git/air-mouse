"""
main.py — Offline-First Entry Point for Air Mouse

Run:
    python main.py
    python main.py --check-only
    python main.py --camera 1 --no-overlay
"""

from __future__ import annotations

import argparse
import signal
import sys

from air_mouse.config import load_config, resolve_model_path, save_config
from air_mouse.constants import MAX_TESTED_PYTHON, MIN_PYTHON


def _show_fatal_dialog(title: str, message: str) -> None:
    """Show a native error popup when launched without a console (safe no-op if headless)."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        pass


def check_python_version() -> bool:
    """Verify Python meets minimum version; warn if newer than tested range."""
    ver = sys.version_info[:2]
    if ver < MIN_PYTHON:
        msg = (
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required.\n"
            f"Detected Python {sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}."
        )
        print(f"[Air Mouse] ERROR: {msg}", file=sys.stderr)
        if getattr(sys, "frozen", False) or sys.stderr is None:
            _show_fatal_dialog("Air Mouse — Unsupported Python", msg)
        return False
    if ver > MAX_TESTED_PYTHON:
        print(
            f"[Air Mouse] Warning: Python {ver[0]}.{ver[1]} is newer than the tested "
            f"range ({MIN_PYTHON[0]}.{MIN_PYTHON[1]}-{MAX_TESTED_PYTHON[0]}.{MAX_TESTED_PYTHON[1]}). "
            "Some prebuilt wheels (e.g., MediaPipe/OpenCV) may not be compatible.",
            file=sys.stderr,
        )
    return True


def run_preflight_check(model_path_arg: str | None = None) -> int:
    """Verify Python version, local model file, and core offline dependencies."""
    ok = check_python_version()
    model_path = resolve_model_path(model_path_arg)
    print(f"[check] Python: {sys.version_info[0]}.{sys.version_info[1]}.{sys.version_info[2]}")

    if model_path.is_file() and model_path.stat().st_size >= 1024:
        print(f"[check] Model OK: {model_path} ({model_path.stat().st_size} bytes)")
    else:
        print(f"[check] Model MISSING or invalid: {model_path}", file=sys.stderr)
        ok = False

    deps = (
        ("cv2", "opencv-python"),
        ("mediapipe", "mediapipe"),
        ("numpy", "numpy"),
        ("pyautogui", "PyAutoGUI"),
        ("customtkinter", "customtkinter"),
        ("pynput", "pynput"),
        ("PIL", "pillow"),
    )
    for mod_name, pkg_name in deps:
        try:
            __import__(mod_name)
            print(f"[check] Import OK: {pkg_name}")
        except Exception as exc:
            print(f"[check] Import MISSING: {pkg_name} ({exc})", file=sys.stderr)
            ok = False

    return 0 if ok else 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Air Mouse — Offline-first OpenCV + MediaPipe hand-tracking controller"
    )
    parser.add_argument(
        "--camera", type=int, default=None, help="Webcam index override (e.g., 0, 1)."
    )
    parser.add_argument(
        "--config", type=str, default=None, help="Path to user JSON configuration file."
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Path to local hand_landmarker.task model file.",
    )
    parser.add_argument(
        "--no-overlay",
        action="store_true",
        help="Start with bounding box and landmark overlays disabled (Demo mode).",
    )
    parser.add_argument(
        "--no-preview",
        action="store_true",
        help="Start with webcam preview disabled for minimum CPU load.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Verify Python version, local model file, and imports without opening GUI.",
    )
    return parser.parse_args(argv)


def _start_global_hotkeys(tracker, keyboard_mod):
    """
    Start optional global hotkey listener:
      - F8: Pause / Resume
      - F12 or Ctrl+Shift+Esc: Emergency Kill-Switch
    Returns the listener instance or None if blocked by OS/AV permissions.
    """
    pressed_mods: set[str] = set()

    def _mod_name(key) -> str | None:
        if key in (keyboard_mod.Key.ctrl, keyboard_mod.Key.ctrl_l, keyboard_mod.Key.ctrl_r):
            return "ctrl"
        if key in (keyboard_mod.Key.shift, keyboard_mod.Key.shift_l, keyboard_mod.Key.shift_r):
            return "shift"
        return None

    def _on_press(key):
        try:
            mod = _mod_name(key)
            if mod is not None:
                pressed_mods.add(mod)
                return

            if key == keyboard_mod.Key.f8 and tracker.is_running:
                tracker.toggle_pause()
            elif key == keyboard_mod.Key.f12 and tracker.is_running:
                tracker.emergency_kill("Emergency kill-switch (F12) triggered.")
            elif (
                key == keyboard_mod.Key.esc
                and {"ctrl", "shift"}.issubset(pressed_mods)
                and tracker.is_running
            ):
                tracker.emergency_kill("Emergency kill-switch (Ctrl+Shift+Esc) triggered.")
        except Exception:
            pass

    def _on_release(key):
        try:
            mod = _mod_name(key)
            if mod is not None:
                pressed_mods.discard(mod)
        except Exception:
            pass

    try:
        listener = keyboard_mod.Listener(on_press=_on_press, on_release=_on_release)
        listener.daemon = True
        listener.start()
        return listener
    except Exception as exc:
        print(
            f"[Air Mouse] Warning: global hotkey hook unavailable ({exc}). "
            "In-app F8 / F12 shortcuts remain active while the window is focused.",
            file=sys.stderr,
        )
        return None


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check_only:
        return run_preflight_check(args.model)

    if not check_python_version():
        _show_fatal_dialog(
            "Air Mouse — Unsupported Python",
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}-"
            f"{MAX_TESTED_PYTHON[0]}.{MAX_TESTED_PYTHON[1]} is required.\n"
            "Please run Start_Air_Mouse.bat or contact IT for the standalone EXE.",
        )
        return 1

    config = load_config(args.config)
    if args.camera is not None:
        config["camera_index"] = max(0, int(args.camera))
    if args.no_overlay:
        config["show_overlays"] = False
    if args.no_preview:
        config["show_preview"] = False

    model_path = resolve_model_path(args.model)
    config_save_path = args.config

    def _save(cfg: dict) -> bool:
        return save_config(cfg, config_save_path)

    try:
        from air_mouse.gui import AirMouseApp
        from air_mouse.tracker import HandTracker
    except Exception as exc:
        msg = (
            f"Failed to load application components: {exc}\n\n"
            "Close and double-click Start_Air_Mouse.bat to repair setup automatically."
        )
        print(
            f"[Air Mouse] ERROR: Failed to import application modules: {exc}\n"
            "Run `python main.py --check-only` to diagnose missing offline dependencies.",
            file=sys.stderr,
        )
        _show_fatal_dialog("Air Mouse — Startup Error", msg)
        return 1

    tracker = HandTracker(config, model_path=model_path)
    app = AirMouseApp(tracker, config, save_fn=_save)

    hotkey_listener = None
    try:
        from pynput import keyboard as pynput_keyboard

        hotkey_listener = _start_global_hotkeys(tracker, pynput_keyboard)
    except Exception as exc:
        print(
            f"[Air Mouse] Warning: pynput keyboard hook unavailable ({exc}). "
            "In-app F8 / F12 shortcuts remain active while the window is focused.",
            file=sys.stderr,
        )

    def _shutdown() -> None:
        if hotkey_listener is not None:
            try:
                hotkey_listener.stop()
            except Exception:
                pass
        tracker.stop()
        _save(config)
        try:
            app.destroy()
        except Exception:
            pass

    def _sigint_handler(_sig, _frame) -> None:
        _shutdown()

    signal.signal(signal.SIGINT, _sigint_handler)
    app.protocol("WM_DELETE_WINDOW", _shutdown)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
