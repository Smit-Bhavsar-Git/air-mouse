"""
filters.py — One-Euro Smoothing Filter, Deadzone Filter, and Geometry Helpers

The One-Euro Filter eliminates micro-jitter when the hand is still while
preserving responsiveness during fast motion. The DeadzoneFilter suppresses
tiny sub-threshold cursor drift around the last emitted screen point.
"""

from __future__ import annotations

import math


class LowPassFilter:
    """Simple exponential-smoothing low-pass filter."""

    def __init__(self, alpha: float = 0.5):
        self._alpha = alpha
        self._initialized = False
        self._prev = 0.0

    def __call__(self, value: float, alpha: float | None = None) -> float:
        if alpha is not None:
            self._alpha = alpha
        if self._initialized:
            result = self._alpha * value + (1.0 - self._alpha) * self._prev
        else:
            result = value
            self._initialized = True
        self._prev = result
        return result

    def reset(self) -> None:
        self._initialized = False
        self._prev = 0.0


class OneEuroFilter:
    """Adaptive low-pass filter (Casiez et al., CHI 2012)."""

    def __init__(
        self,
        freq: float = 30.0,
        min_cutoff: float = 1.5,
        beta: float = 0.01,
        d_cutoff: float = 1.0,
    ):
        self.freq = max(1.0, float(freq))
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x_filt = LowPassFilter()
        self._dx_filt = LowPassFilter()
        self._last_time: float | None = None

    def _alpha(self, cutoff: float) -> float:
        safe_cutoff = max(1e-4, cutoff)
        te = 1.0 / max(1e-4, self.freq)
        tau = 1.0 / (2.0 * math.pi * safe_cutoff)
        return 1.0 / (1.0 + tau / te)

    def __call__(self, x: float, timestamp: float | None = None) -> float:
        if timestamp is not None and self._last_time is not None:
            dt = timestamp - self._last_time
            if dt > 1e-6:
                self.freq = 1.0 / dt
        self._last_time = timestamp

        prev = self._x_filt._prev if self._x_filt._initialized else x
        dx = (x - prev) * self.freq
        edx = self._dx_filt(dx, alpha=self._alpha(self.d_cutoff))

        cutoff = self.min_cutoff + self.beta * abs(edx)
        return self._x_filt(x, alpha=self._alpha(cutoff))

    def reset(self) -> None:
        self._x_filt.reset()
        self._dx_filt.reset()
        self._last_time = None


class DeadzoneFilter:
    """
    Holds the last emitted screen coordinate until the filtered point moves
    strictly beyond ``radius_px`` Euclidean pixels.
    """

    def __init__(self, radius_px: float = 0.0):
        self.radius_px = max(0.0, float(radius_px))
        self._last_x: float | None = None
        self._last_y: float | None = None

    def apply(self, x: float, y: float) -> tuple[float, float]:
        if self._last_x is None or self._last_y is None or self.radius_px <= 0.0:
            self._last_x = x
            self._last_y = y
            return x, y

        dx = x - self._last_x
        dy = y - self._last_y
        if math.hypot(dx, dy) > self.radius_px:
            self._last_x = x
            self._last_y = y
        return self._last_x, self._last_y

    def set_radius(self, radius_px: float) -> None:
        self.radius_px = max(0.0, float(radius_px))

    def reset(self) -> None:
        self._last_x = None
        self._last_y = None


class CursorSmoother:
    """Combines dual One-Euro filters (X, Y) with an optional DeadzoneFilter."""

    def __init__(
        self,
        freq: float = 30.0,
        min_cutoff: float = 1.5,
        beta: float = 0.01,
        d_cutoff: float = 1.0,
        deadzone_px: float = 0.0,
    ):
        self.fx = OneEuroFilter(freq, min_cutoff, beta, d_cutoff)
        self.fy = OneEuroFilter(freq, min_cutoff, beta, d_cutoff)
        self.deadzone = DeadzoneFilter(deadzone_px)

    def smooth(
        self, x: float, y: float, timestamp: float | None = None
    ) -> tuple[float, float]:
        sx = self.fx(x, timestamp)
        sy = self.fy(y, timestamp)
        return self.deadzone.apply(sx, sy)

    def update_params(
        self,
        min_cutoff: float | None = None,
        beta: float | None = None,
        deadzone_px: float | None = None,
    ) -> None:
        for filt in (self.fx, self.fy):
            if min_cutoff is not None:
                filt.min_cutoff = float(min_cutoff)
            if beta is not None:
                filt.beta = float(beta)
        if deadzone_px is not None:
            self.deadzone.set_radius(deadzone_px)

    def reset(self) -> None:
        self.fx.reset()
        self.fy.reset()
        self.deadzone.reset()


# ── Scale-invariant geometry helpers ──────────────────────────


def landmark_distance_2d(lm1, lm2) -> float:
    """2-D Euclidean distance between two normalized landmarks."""
    return math.hypot(lm1.x - lm2.x, lm1.y - lm2.y)


def landmark_distance_3d(lm1, lm2) -> float:
    """3-D Euclidean distance between two normalized landmarks."""
    return math.sqrt(
        (lm1.x - lm2.x) ** 2 + (lm1.y - lm2.y) ** 2 + (lm1.z - lm2.z) ** 2
    )


def hand_size(landmarks) -> float:
    """Reference hand scale: distance from WRIST (0) to MIDDLE_MCP (9)."""
    return landmark_distance_2d(landmarks[0], landmarks[9])


def normalized_pinch_distance(landmarks, finger_tip_idx: int) -> float:
    """Distance from THUMB_TIP (4) to ``finger_tip_idx`` normalized by hand_size."""
    hs = hand_size(landmarks)
    if hs < 1e-6:
        return 1.0
    return landmark_distance_2d(landmarks[4], landmarks[finger_tip_idx]) / hs
