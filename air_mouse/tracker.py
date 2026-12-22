"""
tracker.py — Offline-First Multi-Threaded Hand Tracking & Gesture Engine

Zero network calls, zero auto-downloads, and zero OpenCV drawing calls.
Emits immutable HUDState snapshots and raw frame references for rendering
by ``HUDRenderer`` and display in ``AirMouseApp``.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .camera import ThreadedCamera
from .config import resolve_model_path
from .constants import (
    GESTURE_NAMES,
    INDEX_MCP,
    INDEX_PIP,
    INDEX_TIP,
    MIDDLE_MCP,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_MCP,
    PINKY_PIP,
    PINKY_TIP,
    RING_MCP,
    RING_PIP,
    RING_TIP,
    THUMB_IP,
    THUMB_MCP,
    THUMB_TIP,
    WRIST,
)
from .filters import (
    CursorSmoother,
    hand_size,
    landmark_distance_2d,
    normalized_pinch_distance,
)
from .hud_state import FeedbackEvent, HUDState, TrackingStatus
from .input_controller import InputController


class GestureState:
    """Hysteresis filter for stable gesture enter/exit transitions."""

    def __init__(self, enter_frames: int = 3, exit_frames: int = 3):
        self.enter_frames = enter_frames
        self.exit_frames = exit_frames
        self.active = False
        self._enter_count = 0
        self._exit_count = 0

    def update(self, detected: bool) -> bool:
        if detected:
            self._exit_count = 0
            self._enter_count += 1
            if self._enter_count >= self.enter_frames:
                self.active = True
        else:
            self._enter_count = 0
            self._exit_count += 1
            if self._exit_count >= self.exit_frames:
                self.active = False
        return self.active

    def reset(self) -> None:
        self.active = False
        self._enter_count = 0
        self._exit_count = 0


def _derive_gesture_mode(
    is_dragging: bool,
    is_middle_holding: bool,
    is_shift_middle_holding: bool,
    is_ctrl_middle_holding: bool,
    is_right_holding: bool,
    scroll_direction: str,
    mapped_action: str,
) -> str:
    """Compute compact gesture mode string for the HUD status bar."""
    if is_middle_holding:
        return "CAD ORBIT"
    if is_shift_middle_holding:
        return "CAD PAN"
    if is_ctrl_middle_holding:
        return "CAD ZOOM"
    if is_dragging:
        return "DRAG"
    if is_right_holding:
        return "R-HOLD"
    if scroll_direction:
        return f"SCROLL {scroll_direction}"
    if mapped_action == "Move Cursor":
        return "CURSOR"
    if mapped_action and mapped_action != "None (Disabled)":
        return "ACTION"
    return "IDLE"


def _compute_bbox(landmarks: Any) -> tuple[float, float, float, float]:
    xs = [float(pt.x) for pt in landmarks]
    ys = [float(pt.y) for pt in landmarks]
    pad = 0.02
    x1 = max(0.0, min(xs) - pad)
    y1 = max(0.0, min(ys) - pad)
    x2 = min(1.0, max(xs) + pad)
    y2 = min(1.0, max(ys) + pad)
    return (x1, y1, x2, y2)


class HandTracker:
    """
    Orchestrates local webcam capture, offline MediaPipe HandLandmarker,
    gesture classification with hysteresis, cursor smoothing + deadzone,
    and safe OS input execution.
    """

    def __init__(
        self,
        config: dict[str, Any],
        model_path: str | os.PathLike[str] | None = None,
        input_controller: InputController | None = None,
    ):
        self.config = config
        self.model_path: Path = (
            Path(model_path).expanduser().resolve()
            if model_path is not None
            else resolve_model_path()
        )

        self.input_ctrl = input_controller or InputController(
            on_failsafe=self._handle_failsafe,
            on_input_blocked=self._handle_input_blocked,
        )
        self.screen_w = 1920
        self.screen_h = 1080

        self.detector: Any = None
        self.camera: ThreadedCamera | None = None
        self._camera_index = int(config.get("camera_index", 0))

        self.smoother = CursorSmoother(
            min_cutoff=config.get("smoothing_min_cutoff", 1.5),
            beta=config.get("smoothing_beta", 0.01),
            deadzone_px=config.get("deadzone_px", 4),
        )

        self.gesture_states: dict[str, GestureState] = {
            gname: GestureState(3, 3) for gname in GESTURE_NAMES
        }

        # Runtime flags
        self._running = False
        self._paused = False
        self._killed = False
        self._show_preview = bool(config.get("show_preview", True))
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self._frame_for_gui: Any = None
        self._hud_state = HUDState(
            camera_index=self._camera_index,
            active_margin=float(config.get("active_area_margin", 0.15)),
            deadzone_px=int(config.get("deadzone_px", 4)),
        )

        # Active holds and scroll state
        self._dragging = False
        self._middle_holding = False
        self._shift_middle_holding = False
        self._ctrl_middle_holding = False
        self._right_holding = False
        self._scroll_prev_y: float | None = None
        self._scroll_direction = ""
        self._scroll_clear_at = 0.0
        self._recent_event: FeedbackEvent | None = None
        self._status_message = "Ready"
        self._fps = 0
        self._hand_detected = False
        self._current_pose_name = "None"
        self._current_fingers_summary = "No hand"

        # Calibration state
        self._calibrating = False
        self._cal_step = 0
        self._cal_samples: list[float] = []
        self._cal_data: dict[str, float] = {}
        self._cal_start = 0.0
        self._cal_callback: Callable[[str, str], None] | None = None

    # ── Read-only properties ─────────────────────────────────

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def is_killed(self) -> bool:
        return self._killed

    @property
    def camera_index(self) -> int:
        return self._camera_index

    @property
    def fps(self) -> int:
        return self._fps

    @property
    def hand_detected(self) -> bool:
        return self._hand_detected

    @property
    def current_pose_name(self) -> str:
        return self._current_pose_name

    @property
    def current_fingers_summary(self) -> str:
        return self._current_fingers_summary

    def get_hud_state(self) -> HUDState:
        with self._state_lock:
            return self._hud_state

    def get_preview_snapshot(self) -> tuple[Any, HUDState]:
        """Return (latest_raw_bgr_frame_or_None, HUDState) atomically."""
        with self._state_lock:
            return self._frame_for_gui, self._hud_state

    # ── Lifecycle ────────────────────────────────────────────

    def _validate_model_file(self) -> tuple[bool, str]:
        if not self.model_path.is_file():
            return (
                False,
                f"Offline model file not found at: {self.model_path}\n"
                "Restore models/hand_landmarker.task or pass --model <path>.",
            )
        try:
            size = self.model_path.stat().st_size
        except OSError as exc:
            return False, f"Cannot read model file {self.model_path}: {exc}"
        if size < 1024:
            return (
                False,
                f"Model file appears incomplete ({size} bytes): {self.model_path}",
            )
        return True, ""

    def start(self, camera_index: int | None = None) -> tuple[bool, str]:
        """
        Validate local model, initialize MediaPipe & webcam, and launch worker thread.
        Returns (success, error_message).
        """
        if self._running:
            return True, ""

        if camera_index is not None:
            self._camera_index = max(0, int(camera_index))
            self.config["camera_index"] = self._camera_index

        ok, model_err = self._validate_model_file()
        if not ok:
            self._set_error_state(model_err)
            return False, model_err

        # Reset kill / transient input block flags on explicit user start
        self._killed = False
        self.input_ctrl.reset_block_state()
        self.screen_w, self.screen_h = self.input_ctrl.get_screen_size()

        try:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision as mp_vision
        except Exception as exc:
            msg = f"MediaPipe could not be imported: {exc}"
            self._set_error_state(msg)
            return False, msg

        try:
            base_options = mp_python.BaseOptions(
                model_asset_path=str(self.model_path)
            )
            options = mp_vision.HandLandmarkerOptions(
                base_options=base_options,
                num_hands=1,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.6,
                min_tracking_confidence=0.6,
            )
            self.detector = mp_vision.HandLandmarker.create_from_options(options)
        except Exception as exc:
            self.detector = None
            msg = f"Failed to load local HandLandmarker model: {exc}"
            self._set_error_state(msg)
            return False, msg

        self.camera = ThreadedCamera(src=self._camera_index)
        cam_ok, cam_err = self.camera.start()
        if not cam_ok:
            try:
                self.detector.close()
            except Exception:
                pass
            self.detector = None
            self.camera = None
            self._set_error_state(cam_err)
            return False, cam_err

        self._running = True
        self._paused = False
        self._status_message = (
            self.input_ctrl.last_error
            if self.input_ctrl.input_blocked
            else "Tracking active"
        )
        self.smoother.reset()
        for gs in self.gesture_states.values():
            gs.reset()

        self._publish_hud(
            tracking_state=(
                TrackingStatus.INPUT_BLOCKED
                if self.input_ctrl.input_blocked
                else TrackingStatus.TRACKING
            ),
            status_message=self._status_message,
        )

        self._thread = threading.Thread(
            target=self._loop, name="AirMouseTracker", daemon=True
        )
        self._thread.start()
        return True, ""

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        if self.camera is not None:
            self.camera.stop()
            self.camera = None
        self._release_all_holds()
        self._scroll_prev_y = None
        self._scroll_direction = ""
        self._hand_detected = False
        self._current_pose_name = "None"
        self._current_fingers_summary = "No hand"
        self._fps = 0
        self._calibrating = False
        for gs in self.gesture_states.values():
            gs.reset()
        self.smoother.reset()

        final_status = TrackingStatus.KILLED if self._killed else TrackingStatus.STOPPED
        if not self._killed:
            self._status_message = "Stopped"
        with self._state_lock:
            self._frame_for_gui = None
        self._publish_hud(
            tracking_state=final_status,
            hand_detected=False,
            landmarks_2d=None,
            anchor_norm=None,
            bbox_norm=None,
            status_message=self._status_message,
        )

    def pause(self) -> None:
        if not self._running or self._paused:
            return
        self._paused = True
        self._release_all_holds()
        self._scroll_prev_y = None
        self._scroll_direction = ""
        self._emit_event("pause", "Paused")
        self._status_message = "Paused (F8 to resume)"
        self._publish_hud(
            tracking_state=TrackingStatus.PAUSED,
            status_message=self._status_message,
        )

    def resume(self) -> None:
        if not self._running or not self._paused:
            return
        self._paused = False
        self.smoother.reset()
        for gs in self.gesture_states.values():
            gs.reset()
        self._scroll_prev_y = None
        self._scroll_direction = ""
        self._emit_event("resume", "Resumed")
        self._status_message = (
            self.input_ctrl.last_error
            if self.input_ctrl.input_blocked
            else "Tracking active"
        )
        self._publish_hud(
            tracking_state=(
                TrackingStatus.INPUT_BLOCKED
                if self.input_ctrl.input_blocked
                else TrackingStatus.TRACKING
            ),
            status_message=self._status_message,
        )

    def toggle_pause(self) -> None:
        if not self._running:
            return
        if self._paused:
            self.resume()
        else:
            self.pause()

    def emergency_kill(self, reason: str = "Emergency kill-switch activated.") -> None:
        """Immediately halt tracking, release all holds, and mark status KILLED."""
        self._killed = True
        self._paused = False
        self._status_message = reason
        self._emit_event("error", "Killed", duration=1.5)
        self._release_all_holds()
        # Avoid joining self if triggered from inside the tracker thread
        if threading.current_thread() is self._thread:
            self._running = False
            self._publish_hud(
                tracking_state=TrackingStatus.KILLED,
                status_message=reason,
            )
        else:
            self.stop()

    def _handle_failsafe(self, reason: str) -> None:
        self.emergency_kill(reason)

    def _handle_input_blocked(self, reason: str) -> None:
        self._status_message = reason
        self._emit_event("error", "Input Blocked", duration=2.0)
        self._publish_hud(
            tracking_state=TrackingStatus.INPUT_BLOCKED,
            status_message=reason,
        )

    def _set_error_state(self, message: str) -> None:
        self._status_message = message
        print(f"[Air Mouse] Error: {message}", file=sys.stderr)
        self._publish_hud(
            tracking_state=TrackingStatus.ERROR,
            status_message=message,
        )

    # ── Runtime settings ─────────────────────────────────────

    def set_camera_index(self, index: int) -> None:
        self._camera_index = max(0, int(index))
        self.config["camera_index"] = self._camera_index
        self._publish_hud()

    def toggle_preview(self, show: bool) -> None:
        self._show_preview = bool(show)
        if not self._show_preview:
            with self._state_lock:
                self._frame_for_gui = None

    def update_smoothing(
        self,
        min_cutoff: float | None = None,
        beta: float | None = None,
    ) -> None:
        self.smoother.update_params(min_cutoff=min_cutoff, beta=beta)

    def update_deadzone(self, radius_px: float) -> None:
        clamped = max(0.0, float(radius_px))
        self.config["deadzone_px"] = int(round(clamped))
        self.smoother.update_params(deadzone_px=clamped)
        self._publish_hud()

    def _emit_event(self, kind: str, label: str, duration: float = 0.45) -> None:
        self._recent_event = FeedbackEvent(
            kind=kind,
            label=label,
            timestamp=time.monotonic(),
            duration=duration,
        )

    def _publish_hud(self, **overrides: Any) -> None:
        mapped = self._action_for(self._current_pose_name) if self._hand_detected else "None (Disabled)"
        mode = _derive_gesture_mode(
            self._dragging,
            self._middle_holding,
            self._shift_middle_holding,
            self._ctrl_middle_holding,
            self._right_holding,
            self._scroll_direction,
            mapped,
        )
        if "tracking_state" in overrides:
            t_state = overrides.pop("tracking_state")
        elif self._killed:
            t_state = TrackingStatus.KILLED
        elif not self._running:
            t_state = TrackingStatus.STOPPED
        elif self._calibrating:
            t_state = TrackingStatus.CALIBRATING
        elif self._paused:
            t_state = TrackingStatus.PAUSED
        elif self.input_ctrl.input_blocked:
            t_state = TrackingStatus.INPUT_BLOCKED
        else:
            t_state = TrackingStatus.TRACKING

        with self._state_lock:
            prev = self._hud_state
            self._hud_state = HUDState(
                fps=overrides.get("fps", self._fps),
                camera_index=self._camera_index,
                tracking_state=t_state,
                hand_detected=overrides.get("hand_detected", self._hand_detected),
                handedness=overrides.get("handedness", prev.handedness),
                gesture_name=overrides.get("gesture_name", self._current_pose_name),
                mapped_action=overrides.get("mapped_action", mapped),
                gesture_mode=mode,
                fingers_summary=overrides.get(
                    "fingers_summary", self._current_fingers_summary
                ),
                landmarks_2d=overrides.get("landmarks_2d", prev.landmarks_2d),
                anchor_norm=overrides.get("anchor_norm", prev.anchor_norm),
                bbox_norm=overrides.get("bbox_norm", prev.bbox_norm),
                active_margin=float(self.config.get("active_area_margin", 0.15)),
                deadzone_px=int(self.config.get("deadzone_px", 4)),
                is_dragging=self._dragging,
                is_middle_holding=self._middle_holding,
                is_shift_middle_holding=self._shift_middle_holding,
                is_ctrl_middle_holding=self._ctrl_middle_holding,
                is_right_holding=self._right_holding,
                scroll_direction=self._scroll_direction,
                recent_event=self._recent_event,
                status_message=overrides.get("status_message", self._status_message),
                input_blocked=self.input_ctrl.input_blocked,
                input_error=self.input_ctrl.last_error,
            )

    # ── Finger-up detection & pose classification ────────────

    @staticmethod
    def _is_finger_extended(landmarks: Any, tip: int, pip: int, mcp: int) -> bool:
        wrist = landmarks[WRIST]
        d_tip = landmark_distance_2d(wrist, landmarks[tip])
        d_pip = landmark_distance_2d(wrist, landmarks[pip])
        return (d_tip > d_pip * 1.08) and (
            landmarks[tip].y < landmarks[pip].y or d_tip > d_pip * 1.25
        )

    @staticmethod
    def _is_thumb_extended(landmarks: Any) -> bool:
        d_tip_pinky = landmark_distance_2d(landmarks[THUMB_TIP], landmarks[PINKY_MCP])
        d_ip_pinky = landmark_distance_2d(landmarks[THUMB_IP], landmarks[PINKY_MCP])
        d_tip_wrist = landmark_distance_2d(landmarks[THUMB_TIP], landmarks[WRIST])
        d_mcp_wrist = landmark_distance_2d(landmarks[THUMB_MCP], landmarks[WRIST])
        return (d_tip_pinky > d_ip_pinky * 1.08) and (d_tip_wrist > d_mcp_wrist * 1.08)

    def _fingers_up(self, landmarks: Any) -> dict[str, bool]:
        return {
            "thumb": self._is_thumb_extended(landmarks),
            "index": self._is_finger_extended(landmarks, INDEX_TIP, INDEX_PIP, INDEX_MCP),
            "middle": self._is_finger_extended(landmarks, MIDDLE_TIP, MIDDLE_PIP, MIDDLE_MCP),
            "ring": self._is_finger_extended(landmarks, RING_TIP, RING_PIP, RING_MCP),
            "pinky": self._is_finger_extended(landmarks, PINKY_TIP, PINKY_PIP, PINKY_MCP),
        }

    @staticmethod
    def _classify_hand_pose(fingers: dict[str, bool], pinches: dict[str, bool]) -> str:
        """Classify finger extension + pinch flags into a canonical gesture name."""
        if pinches.get("thumb_index"):
            return "Thumb + Index Pinch"
        if pinches.get("thumb_middle"):
            return "Thumb + Middle Pinch"
        if pinches.get("thumb_ring"):
            return "Thumb + Ring Pinch"
        if pinches.get("thumb_pinky"):
            return "Thumb + Pinky Pinch"

        t = bool(fingers.get("thumb", False))
        i = bool(fingers.get("index", False))
        m = bool(fingers.get("middle", False))
        r = bool(fingers.get("ring", False))
        p = bool(fingers.get("pinky", False))
        count = t + i + m + r + p

        if count >= 5:
            return "Open Palm (All 5 Fingers)"
        if count == 0:
            return "Closed Fist"

        # Single fingers (fixed so Middle Only & Pinky Only are reachable)
        if t and count == 1:
            return "Thumbs Up"
        if i and count == 1:
            return "Index Finger Point"
        if m and count == 1:
            return "Middle Finger Only Up"
        if p and count == 1:
            return "Pinky Finger Only Up"

        # Two fingers
        if i and m and count == 2:
            return "Index + Middle Fingers Up"
        if t and i and count == 2:
            return "Thumb + Index Extended (L-Gun)"
        if t and p and count == 2:
            return "Thumb + Pinky Extended (Shaka)"
        if i and p and count == 2:
            return "Index + Pinky Up (Horns / Rock)"
        if m and r and count == 2:
            return "Middle + Ring Fingers Up"

        # Three fingers
        if i and m and r and count == 3:
            return "Three Fingers Up (Index + Middle + Ring)"
        if t and i and m and count == 3:
            return "Three Fingers (Thumb + Index + Middle)"
        if t and i and p and count == 3:
            return "Spider-Man (Thumb + Index + Pinky)"

        # Four fingers
        if i and m and r and p and not t:
            return "Four Fingers Up"

        parts = []
        if t:
            parts.append("Thumb")
        if i:
            parts.append("Index")
        if m:
            parts.append("Middle")
        if r:
            parts.append("Ring")
        if p:
            parts.append("Pinky")
        return " + ".join(parts) + " Up"

    def _detect_gestures(self, landmarks: Any) -> tuple[dict[str, bool], dict[str, bool], str]:
        fingers = self._fingers_up(landmarks)
        threshold = float(self.config.get("pinch_threshold", 0.28))

        d_idx = normalized_pinch_distance(landmarks, INDEX_TIP)
        d_mid = normalized_pinch_distance(landmarks, MIDDLE_TIP)
        d_rng = normalized_pinch_distance(landmarks, RING_TIP)
        d_pnk = normalized_pinch_distance(landmarks, PINKY_TIP)

        pinches = {
            "thumb_index": d_idx < threshold,
            "thumb_middle": d_mid < threshold and not (d_idx < threshold),
            "thumb_ring": d_rng < threshold and not (d_idx < threshold or d_mid < threshold),
            "thumb_pinky": (
                d_pnk < threshold
                and not (d_idx < threshold or d_mid < threshold or d_rng < threshold)
            ),
        }

        active_pose = self._classify_hand_pose(fingers, pinches)
        detections = {gname: (gname == active_pose) for gname in GESTURE_NAMES}
        detections[active_pose] = True
        return detections, fingers, active_pose

    # ── Movement anchor & screen mapping ─────────────────────

    def _get_movement_point(self, landmarks: Any) -> tuple[float, float]:
        anchor = self.config.get("movement_anchor", "Index Finger Tip")
        if anchor == "Middle Finger Tip":
            return float(landmarks[MIDDLE_TIP].x), float(landmarks[MIDDLE_TIP].y)
        if anchor == "Thumb Tip":
            return float(landmarks[THUMB_TIP].x), float(landmarks[THUMB_TIP].y)
        if anchor == "Hand Center (Palm)":
            mx = (landmarks[WRIST].x + landmarks[INDEX_MCP].x + landmarks[PINKY_MCP].x) / 3.0
            my = (landmarks[WRIST].y + landmarks[INDEX_MCP].y + landmarks[PINKY_MCP].y) / 3.0
            return float(mx), float(my)
        if anchor == "Index + Middle Midpoint":
            return (
                float(landmarks[INDEX_TIP].x + landmarks[MIDDLE_TIP].x) / 2.0,
                float(landmarks[INDEX_TIP].y + landmarks[MIDDLE_TIP].y) / 2.0,
            )
        return float(landmarks[INDEX_TIP].x), float(landmarks[INDEX_TIP].y)

    def _map_to_screen(self, lm_x: float, lm_y: float) -> tuple[float, float]:
        margin = float(self.config.get("active_area_margin", 0.15))
        span = max(1.0 - 2.0 * margin, 0.01)
        x = max(0.0, min(1.0, (lm_x - margin) / span))
        y = max(0.0, min(1.0, (lm_y - margin) / span))
        return x * self.screen_w, y * self.screen_h

    # ── Action execution ─────────────────────────────────────

    def _action_for(self, gesture_key: str) -> str:
        return self.config.get("gesture_mappings", {}).get(
            gesture_key, "None (Disabled)"
        )

    def _exec_action(self, action: str, landmarks: Any, just_on: bool) -> None:
        if action in ("None (Disabled)", "Move Cursor"):
            return

        if action == "Left Click" and just_on:
            self._emit_event("click", "Left Click")
            self.input_ctrl.click("left", 1)
        elif action == "Right Click" and just_on:
            self._emit_event("click", "Right Click")
            self.input_ctrl.click("right", 1)
        elif action == "Double Click" and just_on:
            self._emit_event("click", "Double Click")
            self.input_ctrl.click("left", 2)
        elif action == "Middle Click" and just_on:
            self._emit_event("click", "Middle Click")
            self.input_ctrl.click("middle", 1)

        elif action == "Middle Click & Hold (CAD Orbit / Rotate)":
            if just_on and not self._middle_holding:
                if self.input_ctrl.press("middle") or self.input_ctrl.input_blocked:
                    self._middle_holding = True
        elif action == "Shift + Middle Hold (CAD Pan)":
            if just_on and not self._shift_middle_holding:
                self.input_ctrl.key_press("shift")
                self.input_ctrl.press("middle")
                self._shift_middle_holding = True
        elif action == "Ctrl + Middle Hold (CAD Zoom)":
            if just_on and not self._ctrl_middle_holding:
                self.input_ctrl.key_press("ctrl")
                self.input_ctrl.press("middle")
                self._ctrl_middle_holding = True
        elif action == "Left Click & Hold (Drag)":
            if just_on and not self._dragging:
                self.input_ctrl.press("left")
                self._dragging = True
        elif action == "Right Click & Hold":
            if just_on and not self._right_holding:
                self.input_ctrl.press("right")
                self._right_holding = True

        elif action == "Scroll Up / Down (Vertical Hand Motion)":
            self._do_scroll(landmarks)

        elif action == "Browser Back" and just_on:
            self._emit_event("hotkey", "Back")
            self.input_ctrl.hotkey("alt", "left")
        elif action == "Browser Forward" and just_on:
            self._emit_event("hotkey", "Forward")
            self.input_ctrl.hotkey("alt", "right")
        elif action == "Pause / Resume Mouse" and just_on:
            self.toggle_pause()

    def _on_deactivation(self, action: str) -> None:
        if action == "Middle Click & Hold (CAD Orbit / Rotate)" and self._middle_holding:
            self.input_ctrl.release("middle")
            self._middle_holding = False
        elif action == "Shift + Middle Hold (CAD Pan)" and self._shift_middle_holding:
            self.input_ctrl.release("middle")
            self.input_ctrl.key_release("shift")
            self._shift_middle_holding = False
        elif action == "Ctrl + Middle Hold (CAD Zoom)" and self._ctrl_middle_holding:
            self.input_ctrl.release("middle")
            self.input_ctrl.key_release("ctrl")
            self._ctrl_middle_holding = False
        elif action == "Left Click & Hold (Drag)" and self._dragging:
            self.input_ctrl.release("left")
            self._dragging = False
        elif action == "Right Click & Hold" and self._right_holding:
            self.input_ctrl.release("right")
            self._right_holding = False
        elif action == "Scroll Up / Down (Vertical Hand Motion)":
            self._scroll_prev_y = None
            self._scroll_direction = ""

    def _release_all_holds(self) -> None:
        if self._middle_holding:
            self.input_ctrl.release("middle")
            self._middle_holding = False
        if self._shift_middle_holding:
            self.input_ctrl.release("middle")
            self.input_ctrl.key_release("shift")
            self._shift_middle_holding = False
        if self._ctrl_middle_holding:
            self.input_ctrl.release("middle")
            self.input_ctrl.key_release("ctrl")
            self._ctrl_middle_holding = False
        if self._dragging:
            self.input_ctrl.release("left")
            self._dragging = False
        if self._right_holding:
            self.input_ctrl.release("right")
            self._right_holding = False

    def _do_scroll(self, landmarks: Any) -> None:
        cur_y = float(landmarks[INDEX_TIP].y)
        speed = int(self.config.get("scroll_speed", 3))
        if self._scroll_prev_y is not None:
            delta = self._scroll_prev_y - cur_y
            amount = int(delta * speed * 50)
            if abs(amount) > 0:
                self._scroll_direction = "UP" if amount > 0 else "DOWN"
                self._scroll_clear_at = time.monotonic() + 0.35
                self._emit_event("scroll", f"Scroll {self._scroll_direction}", duration=0.35)
                self.input_ctrl.scroll(amount)
        self._scroll_prev_y = cur_y

    # ── Calibration ──────────────────────────────────────────

    def start_calibration(self, callback: Callable[[str, str], None] | None = None) -> None:
        self._calibrating = True
        self._cal_step = 1
        self._cal_samples = []
        self._cal_data = {}
        self._cal_start = time.monotonic()
        self._cal_callback = callback
        if callback:
            callback(
                "step1",
                "Step 1/2: Hold an OPEN HAND at a comfortable distance (3 sec)...",
            )

    def _process_calibration(self, landmarks: Any) -> None:
        elapsed = time.monotonic() - self._cal_start
        if self._cal_step == 1:
            self._cal_samples.append(hand_size(landmarks))
            if elapsed >= 3.0:
                mean_hs = sum(self._cal_samples) / max(1, len(self._cal_samples))
                self._cal_data["hand_size_baseline"] = float(mean_hs)
                self._cal_data["center_x"] = float(landmarks[INDEX_TIP].x)
                self._cal_data["center_y"] = float(landmarks[INDEX_TIP].y)
                self._cal_step = 2
                self._cal_samples = []
                self._cal_start = time.monotonic()
                if self._cal_callback:
                    self._cal_callback(
                        "step2",
                        "Step 2/2: Perform 2-3 natural thumb-index PINCHES (5 sec)...",
                    )
        elif self._cal_step == 2:
            self._cal_samples.append(normalized_pinch_distance(landmarks, INDEX_TIP))
            if elapsed >= 5.0:
                if self._cal_samples:
                    sorted_s = sorted(self._cal_samples)
                    idx = max(0, int(0.10 * (len(sorted_s) - 1)))
                    self._cal_data["pinch_threshold"] = round(sorted_s[idx] * 1.5, 3)
                self._calibrating = False
                self._cal_step = 0
                self.config["calibration"] = self._cal_data
                self.config["pinch_threshold"] = self._cal_data.get(
                    "pinch_threshold", 0.28
                )
                if self._cal_callback:
                    self._cal_callback("done", "Calibration complete and saved.")

    def _adaptive_update(self, landmarks: Any) -> None:
        if self.config.get("lock_calibration", False):
            return
        cal = self.config.get("calibration", {})
        stored = cal.get("hand_size_baseline")
        if stored is None:
            return
        hs = hand_size(landmarks)
        alpha = 0.002
        cal["hand_size_baseline"] = float(alpha * hs + (1.0 - alpha) * stored)

    # ── Main background loop ─────────────────────────────────

    def _loop(self) -> None:
        import cv2
        import mediapipe as mp

        fps_count = 0
        fps_timer = time.monotonic()

        try:
            while self._running:
                if self.camera is None or self.detector is None:
                    break
                ok, frame = self.camera.read()
                if not ok or frame is None:
                    time.sleep(0.005)
                    continue

                frame = cv2.flip(frame, 1)

                fps_count += 1
                now = time.monotonic()
                if now - fps_timer >= 1.0:
                    self._fps = fps_count
                    fps_count = 0
                    fps_timer = now

                if self._scroll_direction and now >= self._scroll_clear_at:
                    self._scroll_direction = ""

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                detection_result = self.detector.detect(mp_img)

                has_hand = bool(
                    detection_result.hand_landmarks
                    and len(detection_result.hand_landmarks) > 0
                )
                self._hand_detected = has_hand

                landmarks_2d = None
                anchor_norm = None
                bbox_norm = None
                handedness = ""

                if has_hand:
                    lm = detection_result.hand_landmarks[0]
                    landmarks_2d = tuple((float(p.x), float(p.y)) for p in lm)
                    bbox_norm = _compute_bbox(lm)
                    anchor_norm = self._get_movement_point(lm)

                    if detection_result.handedness and len(detection_result.handedness) > 0:
                        handedness = detection_result.handedness[0][0].category_name or ""

                    if self._calibrating:
                        self._process_calibration(lm)
                    elif not self._paused:
                        self._adaptive_update(lm)

                        raw, fingers, pose_name = self._detect_gestures(lm)
                        self._current_pose_name = pose_name
                        self._current_fingers_summary = " ".join(
                            f"{label}:{'1' if fingers[key] else '0'}"
                            for label, key in (
                                ("T", "thumb"),
                                ("I", "index"),
                                ("M", "middle"),
                                ("R", "ring"),
                                ("P", "pinky"),
                            )
                        )

                        # Hysteresis state updates
                        stable: dict[str, bool] = {}
                        just_on: dict[str, bool] = {}
                        just_off: dict[str, bool] = {}
                        for gname, is_det in raw.items():
                            gs = self.gesture_states.get(gname)
                            if gs is None:
                                gs = GestureState(3, 3)
                                self.gesture_states[gname] = gs
                            was = gs.active
                            cur = gs.update(is_det)
                            stable[gname] = cur
                            just_on[gname] = cur and not was
                            just_off[gname] = not cur and was

                        # Smooth cursor movement (One-Euro + Deadzone)
                        sx, sy = self._map_to_screen(anchor_norm[0], anchor_norm[1])
                        sx, sy = self.smoother.smooth(sx, sy, now)
                        self.input_ctrl.move_cursor(int(sx), int(sy))

                        # Dispatch gesture actions
                        for gname, is_active in stable.items():
                            action = self._action_for(gname)
                            if is_active:
                                self._exec_action(action, lm, just_on.get(gname, False))
                            elif just_off.get(gname, False):
                                self._on_deactivation(action)
                else:
                    self._release_all_holds()
                    self._scroll_prev_y = None
                    self._scroll_direction = ""
                    self._current_pose_name = "None"
                    self._current_fingers_summary = "No hand"
                    for gs in self.gesture_states.values():
                        gs.reset()

                if self._show_preview:
                    with self._state_lock:
                        self._frame_for_gui = frame

                self._publish_hud(
                    fps=self._fps,
                    hand_detected=has_hand,
                    handedness=handedness,
                    landmarks_2d=landmarks_2d,
                    anchor_norm=anchor_norm,
                    bbox_norm=bbox_norm,
                )

                time.sleep(0.001)
        except Exception as exc:
            self._set_error_state(f"Tracking loop error: {exc}")
        finally:
            self._release_all_holds()
            if self.detector is not None:
                try:
                    self.detector.close()
                except Exception:
                    pass
                self.detector = None
