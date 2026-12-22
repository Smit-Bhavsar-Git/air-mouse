"""
hud_state.py — Decoupled state dataclasses shared between the tracking engine,
the lightweight OpenCV renderer, and the CustomTkinter UI.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import time


class TrackingStatus(str, Enum):
    STOPPED = "STOPPED"
    TRACKING = "TRACKING"
    PAUSED = "PAUSED"
    CALIBRATING = "CALIBRATING"
    INPUT_BLOCKED = "INPUT BLOCKED"
    KILLED = "KILLED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class FeedbackEvent:
    """Short-lived visual feedback cue (e.g., left/secondary/double click)."""

    kind: str  # "click" | "scroll" | "pause" | "resume" | "hotkey" | "error"
    label: str
    timestamp: float
    duration: float = 0.45

    def is_active(self, now: float | None = None) -> bool:
        current = time.monotonic() if now is None else now
        return (current - self.timestamp) <= self.duration


@dataclass(frozen=True)
class HUDState:
    """Snapshot passed from HandTracker to HUDRenderer and AirMouseApp."""

    fps: int = 0
    camera_index: int = 0
    tracking_state: TrackingStatus = TrackingStatus.STOPPED
    hand_detected: bool = False
    handedness: str = ""
    gesture_name: str = "None"
    mapped_action: str = "None (Disabled)"
    gesture_mode: str = "IDLE"
    fingers_summary: str = "No hand"
    landmarks_2d: tuple[tuple[float, float], ...] | None = None
    anchor_norm: tuple[float, float] | None = None
    bbox_norm: tuple[float, float, float, float] | None = None
    active_margin: float = 0.15
    deadzone_px: int = 4
    is_dragging: bool = False
    is_middle_holding: bool = False
    is_shift_middle_holding: bool = False
    is_ctrl_middle_holding: bool = False
    is_right_holding: bool = False
    scroll_direction: str = ""  # "UP" | "DOWN" | ""
    recent_event: FeedbackEvent | None = None
    status_message: str = "Ready"
    input_blocked: bool = False
    input_error: str = ""
