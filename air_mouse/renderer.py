"""
renderer.py — Lightweight OpenCV preview and HUD overlay renderer.

Pure rendering module with zero tracking or OS input logic. Frames are resized
to the preview dimensions first to keep CPU usage low on standard laptops.
When ``show_overlays=False`` (Demo Mode), bounding boxes and landmarks are
completely skipped so the video feed stays clean.
"""

from __future__ import annotations

import time
from typing import Any

from .constants import HAND_CONNECTIONS, INDEX_TIP, PAUSE_HOTKEY_LABEL
from .hud_state import HUDState, TrackingStatus


def fit_preview_size(
    frame_w: int,
    frame_h: int,
    max_w: int,
    max_h: int,
) -> tuple[int, int]:
    """
    Compute aspect-ratio-preserving preview dimensions fitting inside
    clamped container bounds (max_w in [160, 800], max_h in [120, 500]).
    Guarantees a minimum output size of (64, 48).
    """
    bound_w = max(160, min(800, int(max_w)))
    bound_h = max(120, min(500, int(max_h)))

    if frame_w <= 0 or frame_h <= 0:
        return bound_w, bound_h

    scale = min(bound_w / float(frame_w), bound_h / float(frame_h))
    out_w = max(64, min(bound_w, int(round(frame_w * scale))))
    out_h = max(48, min(bound_h, int(round(frame_h * scale))))
    return out_w, out_h


class HUDRenderer:
    """Draws minimal, low-latency overlays onto resized BGR frames."""

    # BGR palette (clean high-contrast tones)
    COL_ACTIVE_AREA = (90, 90, 90)
    COL_BBOX = (110, 175, 130)
    COL_SKELETON = (95, 210, 120)
    COL_LANDMARK = (220, 160, 70)
    COL_ANCHOR = (0, 230, 255)
    COL_DEADZONE = (140, 140, 140)
    COL_CLICK = (80, 255, 180)
    COL_DRAG = (0, 185, 255)
    COL_SCROLL = (255, 180, 70)
    COL_CAD_ORBIT = (255, 210, 0)
    COL_CAD_PAN = (0, 220, 255)
    COL_CAD_ZOOM = (230, 130, 255)
    COL_TEXT = (240, 240, 240)
    COL_PAUSED = (70, 130, 255)
    COL_WARN = (0, 165, 255)
    COL_ERROR = (65, 65, 235)

    def __init__(self, cv2_mod: Any = None):
        self._cv2 = cv2_mod

    def _get_cv2(self) -> Any:
        if self._cv2 is None:
            import cv2 as _cv2

            self._cv2 = _cv2
        return self._cv2

    def render(
        self,
        frame_bgr: Any,
        state: HUDState,
        show_overlays: bool = True,
        target_size: tuple[int, int] = (440, 280),
        now: float | None = None,
    ) -> Any:
        """Return an annotated (or clean demo) BGR frame sized to target_size."""
        if frame_bgr is None:
            return None

        cv2 = self._get_cv2()
        tw, th = int(target_size[0]), int(target_size[1])
        canvas = cv2.resize(frame_bgr, (tw, th))

        # Demo mode: skip bounding box, active area, skeleton, and telemetry HUD
        if not show_overlays:
            if state.tracking_state == TrackingStatus.PAUSED:
                cv2.putText(
                    canvas,
                    "PAUSED",
                    (10, 22),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    self.COL_PAUSED,
                    1,
                    cv2.LINE_AA,
                )
            return canvas

        current_time = time.monotonic() if now is None else now
        font = cv2.FONT_HERSHEY_SIMPLEX

        # 1. Subtle active-area guide rectangle
        m = max(0.0, min(0.45, float(state.active_margin)))
        ax1, ay1 = int(m * tw), int(m * th)
        ax2, ay2 = int((1.0 - m) * tw), int((1.0 - m) * th)
        cv2.rectangle(canvas, (ax1, ay1), (ax2, ay2), self.COL_ACTIVE_AREA, 1)

        # 2. Minimal hand bounding box & skeleton landmarks
        if state.hand_detected:
            if state.bbox_norm is not None:
                bx1, by1, bx2, by2 = state.bbox_norm
                cv2.rectangle(
                    canvas,
                    (int(bx1 * tw), int(by1 * th)),
                    (int(bx2 * tw), int(by2 * th)),
                    self.COL_BBOX,
                    1,
                )

            if state.landmarks_2d is not None and len(state.landmarks_2d) >= 21:
                pts = [
                    (int(lx * tw), int(ly * th)) for lx, ly in state.landmarks_2d
                ]
                for p1, p2 in HAND_CONNECTIONS:
                    cv2.line(canvas, pts[p1], pts[p2], self.COL_SKELETON, 1, cv2.LINE_AA)
                for idx, pt in enumerate(pts):
                    color = self.COL_ANCHOR if idx == INDEX_TIP else self.COL_LANDMARK
                    radius = 3 if idx == INDEX_TIP else 2
                    cv2.circle(canvas, pt, radius, color, -1)

            # 3. Anchor crosshair, deadzone ring, and action state feedback ring
            if state.anchor_norm is not None:
                cx = int(state.anchor_norm[0] * tw)
                cy = int(state.anchor_norm[1] * th)

                # Small scaled deadzone indicator
                dz_r = max(4, min(24, int(round(state.deadzone_px * 0.75)) + 3))
                cv2.circle(canvas, (cx, cy), dz_r, self.COL_DEADZONE, 1, cv2.LINE_AA)

                # Crosshair
                cv2.line(canvas, (cx - 5, cy), (cx + 5, cy), self.COL_ANCHOR, 1)
                cv2.line(canvas, (cx, cy - 5), (cx, cy + 5), self.COL_ANCHOR, 1)

                # Active click pulse
                if (
                    state.recent_event is not None
                    and state.recent_event.kind == "click"
                    and state.recent_event.is_active(current_time)
                ):
                    cv2.circle(canvas, (cx, cy), dz_r + 7, self.COL_CLICK, 2, cv2.LINE_AA)

                # Continuous hold rings
                if state.is_dragging:
                    cv2.circle(canvas, (cx, cy), dz_r + 5, self.COL_DRAG, 2, cv2.LINE_AA)
                elif state.is_middle_holding:
                    cv2.circle(canvas, (cx, cy), dz_r + 5, self.COL_CAD_ORBIT, 2, cv2.LINE_AA)
                elif state.is_shift_middle_holding:
                    cv2.circle(canvas, (cx, cy), dz_r + 5, self.COL_CAD_PAN, 2, cv2.LINE_AA)
                elif state.is_ctrl_middle_holding:
                    cv2.circle(canvas, (cx, cy), dz_r + 5, self.COL_CAD_ZOOM, 2, cv2.LINE_AA)

                # Scroll cue arrows
                if state.scroll_direction == "UP":
                    cv2.arrowedLine(
                        canvas, (cx + 16, cy + 8), (cx + 16, cy - 10),
                        self.COL_SCROLL, 2, tipLength=0.4
                    )
                elif state.scroll_direction == "DOWN":
                    cv2.arrowedLine(
                        canvas, (cx + 16, cy - 8), (cx + 16, cy + 10),
                        self.COL_SCROLL, 2, tipLength=0.4
                    )

        # 4. Lightweight top status strip
        overlay_msg, overlay_col = self._top_label(state, current_time)
        cv2.rectangle(canvas, (0, 0), (tw, 24), (20, 24, 30), -1)
        cv2.putText(
            canvas, overlay_msg[:46], (8, 16), font, 0.43, overlay_col, 1, cv2.LINE_AA
        )
        fps_text = f"{state.fps:2d} FPS"
        cv2.putText(
            canvas, fps_text, (tw - 60, 16), font, 0.42, (200, 220, 120), 1, cv2.LINE_AA
        )

        return canvas

    def _top_label(self, state: HUDState, now: float) -> tuple[str, tuple[int, int, int]]:
        if state.tracking_state == TrackingStatus.PAUSED:
            return f"PAUSED ({PAUSE_HOTKEY_LABEL} to resume)", self.COL_PAUSED
        if state.tracking_state == TrackingStatus.CALIBRATING:
            return "CALIBRATING...", self.COL_WARN
        if state.tracking_state == TrackingStatus.KILLED:
            return "EMERGENCY STOP (KILLED)", self.COL_ERROR
        if state.tracking_state == TrackingStatus.INPUT_BLOCKED:
            return "MONITOR ONLY (INPUT BLOCKED)", self.COL_WARN
        if state.tracking_state == TrackingStatus.ERROR:
            return "ERROR", self.COL_ERROR

        # Active state badge takes precedence over idle gesture label
        if state.is_dragging:
            return "DRAG ACTIVE", self.COL_DRAG
        if state.is_middle_holding:
            return "CAD ORBIT", self.COL_CAD_ORBIT
        if state.is_shift_middle_holding:
            return "CAD PAN", self.COL_CAD_PAN
        if state.is_ctrl_middle_holding:
            return "CAD ZOOM", self.COL_CAD_ZOOM
        if state.scroll_direction:
            return f"SCROLL {state.scroll_direction}", self.COL_SCROLL
        if state.recent_event is not None and state.recent_event.is_active(now):
            return state.recent_event.label.upper(), self.COL_CLICK

        if state.hand_detected:
            return f"{state.gesture_name}", self.COL_TEXT
        return "No hand detected", (175, 175, 175)
