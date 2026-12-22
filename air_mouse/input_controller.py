"""
input_controller.py — Safe wrapper around local OS input APIs
(pyautogui + pynput) with graceful fallback when accessibility or
synthetic-input permissions are blocked.
"""

from __future__ import annotations

import sys
from typing import Any, Callable


class InputController:
    """
    Centralizes local mouse and keyboard control so the tracking engine never
    depends directly on OS hooking libraries and degrades gracefully if input
    permissions are denied by the OS or corporate security tools.
    """

    def __init__(
        self,
        pyautogui_mod: Any = None,
        mouse_ctrl: Any = None,
        key_ctrl: Any = None,
        button_enum: Any = None,
        key_enum: Any = None,
        on_failsafe: Callable[[str], None] | None = None,
        on_input_blocked: Callable[[str], None] | None = None,
    ):
        self._pyautogui = pyautogui_mod
        self._mouse = mouse_ctrl
        self._keyboard = key_ctrl
        self._button_enum = button_enum
        self._key_enum = key_enum
        self._on_failsafe = on_failsafe
        self._on_input_blocked = on_input_blocked

        self._failsafe_exc: type[BaseException] | None = None
        self._initialized_backends = (
            pyautogui_mod is not None or mouse_ctrl is not None or key_ctrl is not None
        )

        self.input_blocked = False
        self.last_error = ""
        self._error_logged = False
        self._consecutive_errors = 0
        self._max_consecutive_errors = 5

        if self._pyautogui is not None:
            self._configure_pyautogui(self._pyautogui)

    def _configure_pyautogui(self, mod: Any) -> None:
        try:
            mod.PAUSE = 0
            mod.FAILSAFE = True
        except Exception:
            pass
        self._failsafe_exc = getattr(mod, "FailSafeException", None)

    def ensure_backends(self) -> bool:
        """Lazily import pyautogui and pynput; return False if unavailable."""
        if self._initialized_backends:
            return not self.input_blocked

        self._initialized_backends = True
        errors: list[str] = []

        if self._pyautogui is None:
            try:
                import pyautogui as _pg

                self._pyautogui = _pg
                self._configure_pyautogui(_pg)
            except Exception as exc:
                errors.append(f"pyautogui unavailable: {exc}")

        if self._mouse is None or self._keyboard is None:
            try:
                from pynput.keyboard import Controller as KeyController, Key
                from pynput.mouse import Button, Controller as MouseController

                if self._mouse is None:
                    self._mouse = MouseController()
                if self._keyboard is None:
                    self._keyboard = KeyController()
                self._button_enum = Button
                self._key_enum = Key
            except Exception as exc:
                errors.append(f"pynput unavailable: {exc}")

        if self._pyautogui is None and self._mouse is None:
            self._mark_blocked(
                "OS input backend unavailable (" + "; ".join(errors) + "). "
                "Running in Monitor-Only mode."
            )
            return False

        if errors:
            self.last_error = "; ".join(errors)
            self._log_once(f"[input] Warning: {self.last_error}")

        return True

    def _log_once(self, message: str) -> None:
        if not self._error_logged:
            print(message, file=sys.stderr)
            self._error_logged = True

    def _mark_blocked(self, reason: str) -> None:
        already = self.input_blocked
        self.input_blocked = True
        self.last_error = reason
        self._log_once(f"[input] {reason}")
        if not already and self._on_input_blocked is not None:
            self._on_input_blocked(reason)

    def _handle_exception(self, op_name: str, exc: BaseException) -> None:
        if self._failsafe_exc is not None and isinstance(exc, self._failsafe_exc):
            msg = "PyAutoGUI corner failsafe triggered at (0, 0). Tracking stopped."
            print(f"[input] {msg}", file=sys.stderr)
            if self._on_failsafe is not None:
                self._on_failsafe(msg)
            return

        if isinstance(exc, PermissionError):
            self._mark_blocked(
                f"OS input permission blocked during {op_name}: {exc}. "
                "Check accessibility/endpoint security permissions. Running in Monitor-Only mode."
            )
            return

        self._consecutive_errors += 1
        if self._consecutive_errors >= self._max_consecutive_errors:
            self._mark_blocked(
                f"Synthetic OS input repeatedly failed during {op_name}: {exc}. "
                "Running in Monitor-Only mode."
            )

    def _record_success(self) -> None:
        self._consecutive_errors = 0

    def reset_block_state(self) -> None:
        """Clear transient error counter (called when user explicitly restarts)."""
        self._consecutive_errors = 0
        self.input_blocked = False
        self.last_error = ""
        self._error_logged = False

    def get_screen_size(self) -> tuple[int, int]:
        """Return (width, height) of primary monitor, defaulting to 1920x1080."""
        self.ensure_backends()
        if self._pyautogui is None:
            return 1920, 1080
        try:
            w, h = self._pyautogui.size()
            if int(w) > 0 and int(h) > 0:
                return int(w), int(h)
        except Exception as exc:
            self._handle_exception("screen_size", exc)
        return 1920, 1080

    def _resolve_button(self, name: str) -> Any:
        if self._button_enum is None:
            return name
        return getattr(self._button_enum, name)

    def _resolve_key(self, name: str) -> Any:
        if self._key_enum is None:
            return name
        return getattr(self._key_enum, name)

    def move_cursor(self, x: int, y: int) -> bool:
        if self.input_blocked:
            return False
        self.ensure_backends()
        if self._pyautogui is None:
            return False
        try:
            self._pyautogui.moveTo(int(x), int(y), _pause=False)
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception("move_cursor", exc)
            return False

    def click(self, button: str, count: int = 1) -> bool:
        if self.input_blocked:
            return False
        self.ensure_backends()
        if self._mouse is None:
            return False
        try:
            self._mouse.click(self._resolve_button(button), count)
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception(f"click({button})", exc)
            return False

    def press(self, button: str) -> bool:
        if self.input_blocked:
            return False
        self.ensure_backends()
        if self._mouse is None:
            return False
        try:
            self._mouse.press(self._resolve_button(button))
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception(f"press({button})", exc)
            return False

    def release(self, button: str) -> bool:
        if self._mouse is None:
            return False
        try:
            self._mouse.release(self._resolve_button(button))
            return True
        except Exception:
            return False

    def key_press(self, key_name: str) -> bool:
        if self.input_blocked:
            return False
        self.ensure_backends()
        if self._keyboard is None:
            return False
        try:
            self._keyboard.press(self._resolve_key(key_name))
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception(f"key_press({key_name})", exc)
            return False

    def key_release(self, key_name: str) -> bool:
        if self._keyboard is None:
            return False
        try:
            self._keyboard.release(self._resolve_key(key_name))
            return True
        except Exception:
            return False

    def hotkey(self, *keys: str) -> bool:
        if self.input_blocked:
            return False
        self.ensure_backends()
        if self._pyautogui is None:
            return False
        try:
            self._pyautogui.hotkey(*keys)
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception(f"hotkey({','.join(keys)})", exc)
            return False

    def scroll(self, amount: int) -> bool:
        if self.input_blocked or amount == 0:
            return False
        self.ensure_backends()
        if self._pyautogui is None:
            return False
        try:
            self._pyautogui.scroll(int(amount))
            self._record_success()
            return True
        except Exception as exc:
            self._handle_exception("scroll", exc)
            return False

    def release_all_holds(self) -> None:
        """Best-effort release of all mouse buttons and modifier keys."""
        for btn in ("left", "middle", "right"):
            self.release(btn)
        for key in ("shift", "ctrl"):
            self.key_release(key)
