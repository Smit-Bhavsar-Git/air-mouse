"""
config.py — Configuration paths, JSON load/merge/validation/save helpers,
and slider-to-parameter mapping utilities.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_CONFIG,
    DEFAULT_GESTURE_MAPPINGS,
    MAX_CAMERA_INDEX,
    MAX_DEADZONE_PX,
    MAX_SLIDER,
    MIN_CAMERA_INDEX,
    MIN_DEADZONE_PX,
    MIN_SLIDER,
    MOVEMENT_ANCHORS,
    PRESET_PROFILES,
)


def _get_bundle_root() -> Path:
    """Return read-only resource root (handles PyInstaller frozen bundles)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def _get_writable_root() -> Path:
    """Return writable base directory for user configuration overrides."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


REPO_ROOT = _get_bundle_root()
WRITABLE_ROOT = _get_writable_root()
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "default_config.json"
USER_CONFIG_PATH = WRITABLE_ROOT / "config" / "user_config.json"
DEFAULT_MODEL_PATH = REPO_ROOT / "models" / "hand_landmarker.task"


def _clamp_int(value: Any, lo: int, hi: int, fallback: int) -> int:
    try:
        iv = int(round(float(value)))
    except (TypeError, ValueError):
        return fallback
    return max(lo, min(hi, iv))


def _clamp_float(value: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        fv = float(value)
    except (TypeError, ValueError):
        return fallback
    if fv != fv:  # NaN guard
        return fallback
    return max(lo, min(hi, fv))


def _coerce_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return fallback


def validate_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a clean, range-validated config dict merged over defaults."""
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return cfg

    for key, val in raw.items():
        if key not in ("gesture_mappings", "calibration"):
            cfg[key] = val

    cfg["camera_index"] = _clamp_int(
        cfg.get("camera_index"), MIN_CAMERA_INDEX, MAX_CAMERA_INDEX, 0
    )
    cfg["deadzone_px"] = _clamp_int(
        cfg.get("deadzone_px"), MIN_DEADZONE_PX, MAX_DEADZONE_PX, 4
    )
    cfg["smoothing_min_cutoff"] = _clamp_float(
        cfg.get("smoothing_min_cutoff"), 0.05, 20.0, 1.5
    )
    cfg["smoothing_beta"] = _clamp_float(
        cfg.get("smoothing_beta"), 0.0, 5.0, 0.01
    )
    cfg["active_area_margin"] = _clamp_float(
        cfg.get("active_area_margin"), 0.0, 0.45, 0.15
    )
    cfg["pinch_threshold"] = _clamp_float(
        cfg.get("pinch_threshold"), 0.05, 0.80, 0.28
    )
    cfg["scroll_speed"] = _clamp_int(cfg.get("scroll_speed"), 1, 20, 3)

    cfg["smoothness_slider"] = _clamp_int(
        cfg.get("smoothness_slider"), MIN_SLIDER, MAX_SLIDER, 5
    )
    cfg["reach_slider"] = _clamp_int(
        cfg.get("reach_slider"), MIN_SLIDER, MAX_SLIDER, 5
    )
    cfg["sensitivity_slider"] = _clamp_int(
        cfg.get("sensitivity_slider"), MIN_SLIDER, MAX_SLIDER, 5
    )
    cfg["scroll_speed_slider"] = _clamp_int(
        cfg.get("scroll_speed_slider"), MIN_SLIDER, MAX_SLIDER, 3
    )

    anchor = cfg.get("movement_anchor")
    if anchor not in MOVEMENT_ANCHORS:
        cfg["movement_anchor"] = DEFAULT_CONFIG["movement_anchor"]

    cfg["lock_calibration"] = _coerce_bool(cfg.get("lock_calibration"), False)
    cfg["show_preview"] = _coerce_bool(cfg.get("show_preview"), True)
    cfg["show_overlays"] = _coerce_bool(cfg.get("show_overlays"), True)

    # Merge gesture mappings over defaults
    merged_mappings = dict(DEFAULT_GESTURE_MAPPINGS)
    raw_mappings = raw.get("gesture_mappings")
    if isinstance(raw_mappings, dict):
        for gesture, action in raw_mappings.items():
            if isinstance(gesture, str) and isinstance(action, str):
                merged_mappings[gesture] = action
    cfg["gesture_mappings"] = merged_mappings

    # Keep calibration only if it is a dict
    raw_cal = raw.get("calibration")
    cfg["calibration"] = dict(raw_cal) if isinstance(raw_cal, dict) else {}

    return cfg


def load_config(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    """Load defaults from default_config.json and merge user overrides."""
    base: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)

    if DEFAULT_CONFIG_PATH.is_file():
        try:
            with DEFAULT_CONFIG_PATH.open("r", encoding="utf-8") as fh:
                disk_defaults = json.load(fh)
            if isinstance(disk_defaults, dict):
                base = validate_config(disk_defaults)
        except (OSError, json.JSONDecodeError) as exc:
            print(
                f"[config] Warning: failed to read {DEFAULT_CONFIG_PATH.name}: {exc}",
                file=sys.stderr,
            )

    target = Path(path) if path is not None else USER_CONFIG_PATH
    if target.is_file():
        try:
            with target.open("r", encoding="utf-8") as fh:
                user_data = json.load(fh)
            if isinstance(user_data, dict):
                merged = copy.deepcopy(base)
                for key, val in user_data.items():
                    if key == "gesture_mappings" and isinstance(val, dict):
                        gm = dict(merged.get("gesture_mappings", {}))
                        gm.update(val)
                        merged["gesture_mappings"] = gm
                    else:
                        merged[key] = val
                return validate_config(merged)
        except (OSError, json.JSONDecodeError) as exc:
            print(
                f"[config] Warning: could not parse {target.name}, using defaults: {exc}",
                file=sys.stderr,
            )

    return base


def save_config(
    config: dict[str, Any],
    path: str | os.PathLike[str] | None = None,
) -> bool:
    """
    Atomically write user configuration JSON to disk.
    Never overwrites config/default_config.json unless explicitly passed.
    """
    target = Path(path) if path is not None else USER_CONFIG_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        sanitized = validate_config(config)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".air_mouse_cfg_", suffix=".tmp", dir=str(target.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(sanitized, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return True
    except OSError as exc:
        print(f"[config] Warning: could not save config to {target}: {exc}", file=sys.stderr)
        return False


def resolve_model_path(cli_model_path: str | None = None) -> Path:
    """Resolve local model path from CLI arg, env var, or vendored default."""
    if cli_model_path:
        return Path(cli_model_path).expanduser().resolve()
    env_path = os.environ.get("AIR_MOUSE_MODEL_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return DEFAULT_MODEL_PATH


# ── Slider <-> parameter mapping helpers ──────────────────────


def smoothness_params(slider_val: float) -> tuple[float, float]:
    """Map smoothness slider (1..10) to One-Euro (min_cutoff, beta)."""
    clamped = max(1.0, min(10.0, float(slider_val)))
    t = (clamped - 1.0) / 9.0
    min_cutoff = 5.0 * (1.0 - t) + 0.3 * t
    beta = 0.5 * (1.0 - t) + 0.001 * t
    return min_cutoff, beta


def reach_margin(slider_val: float) -> float:
    """Map reach slider (1..10) to normalized active-area margin."""
    clamped = max(1.0, min(10.0, float(slider_val)))
    t = (clamped - 1.0) / 9.0
    return 0.02 * (1.0 - t) + 0.35 * t


def sensitivity_threshold(slider_val: float) -> float:
    """Map pinch sensitivity slider (1..10) to threshold (higher = easier)."""
    clamped = max(1.0, min(10.0, float(slider_val)))
    t = (clamped - 1.0) / 9.0
    return 0.15 * (1.0 - t) + 0.45 * t


def apply_preset(config: dict[str, Any], preset_name: str) -> dict[str, Any]:
    """
    Apply a named workflow preset from PRESET_PROFILES onto ``config`` in place
    and return the range-validated config dictionary.
    """
    preset = PRESET_PROFILES.get(preset_name)
    if preset is None:
        raise ValueError(f"Unknown preset: {preset_name!r}")

    for key in (
        "show_overlays",
        "deadzone_px",
        "smoothness_slider",
        "reach_slider",
        "sensitivity_slider",
        "scroll_speed_slider",
        "movement_anchor",
    ):
        if key in preset:
            config[key] = preset[key]

    mc, beta = smoothness_params(config["smoothness_slider"])
    config["smoothing_min_cutoff"] = mc
    config["smoothing_beta"] = beta
    config["active_area_margin"] = reach_margin(config["reach_slider"])
    config["pinch_threshold"] = sensitivity_threshold(config["sensitivity_slider"])
    config["scroll_speed"] = int(config["scroll_speed_slider"])
    config["gesture_mappings"] = dict(preset["gesture_mappings"])

    validated = validate_config(config)
    config.clear()
    config.update(validated)
    return config
