"""
camera.py — Dedicated threaded OpenCV webcam capture with graceful fallback
and clear diagnostic messages when no camera is available.
"""

from __future__ import annotations

import platform
import threading
import time
from typing import Any


class ThreadedCamera:
    """Grabs frames from a local webcam in a background daemon thread."""

    def __init__(self, src: int = 0, width: int = 640, height: int = 480):
        self.src = int(src)
        self.width = int(width)
        self.height = int(height)
        self.cap: Any = None
        self._frame: Any = None
        self._grabbed = False
        self._lock = threading.Lock()
        self._running = False
        self._thread: threading.Thread | None = None

    def _open_capture(self, cv2_mod: Any) -> Any:
        cap = None
        if platform.system() == "Windows" and hasattr(cv2_mod, "CAP_DSHOW"):
            cap = cv2_mod.VideoCapture(self.src, cv2_mod.CAP_DSHOW)
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                cap.release()
        cap = cv2_mod.VideoCapture(self.src)
        return cap

    def start(self) -> tuple[bool, str]:
        """
        Open the webcam and start the background capture loop.
        Returns (success, error_message).
        """
        try:
            import cv2
        except Exception as exc:
            return False, f"OpenCV could not be imported: {exc}"

        try:
            self.cap = self._open_capture(cv2)
        except Exception as exc:
            self.cap = None
            return False, f"Failed to open camera #{self.src}: {exc}"

        if self.cap is None or not self.cap.isOpened():
            self.cap = None
            return (
                False,
                f"No webcam detected at index {self.src}. "
                "Verify the camera is connected, not used by another app, and permitted in OS Privacy settings.",
            )

        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        # Warm-up check: ensure the device actually produces a frame or at least stays open
        ok, frame = self.cap.read()
        if ok and frame is not None:
            with self._lock:
                self._grabbed = True
                self._frame = frame

        self._running = True
        self._thread = threading.Thread(
            target=self._capture_loop, name=f"AirMouseCam-{self.src}", daemon=True
        )
        self._thread.start()
        return True, ""

    def _capture_loop(self) -> None:
        while self._running:
            cap = self.cap
            if cap is None:
                break
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.01)
                continue
            with self._lock:
                self._grabbed = ok
                self._frame = frame

    def read(self) -> tuple[bool, Any]:
        with self._lock:
            if self._frame is None:
                return False, None
            return self._grabbed, self._frame.copy()

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        with self._lock:
            self._grabbed = False
            self._frame = None


def probe_cameras(max_index: int = 4) -> list[int]:
    """Return a list of camera indices that open cleanly (best-effort)."""
    try:
        import cv2
    except Exception:
        return []

    found: list[int] = []
    use_dshow = platform.system() == "Windows" and hasattr(cv2, "CAP_DSHOW")
    for idx in range(max(1, int(max_index))):
        cap = None
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if use_dshow else cv2.VideoCapture(idx)
            if cap is not None and cap.isOpened():
                found.append(idx)
        except Exception:
            pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
    return found
