"""
test_core.py — Offline Unit Tests for Air Mouse Core Modules

Runs using Python's standard library ``unittest`` with zero webcam,
MediaPipe, or GUI requirements.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

# Ensure repository root is importable when invoked directly
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from unittest import mock

from air_mouse.config import (
    _get_bundle_root,
    _get_writable_root,
    apply_preset,
    load_config,
    reach_margin,
    save_config,
    sensitivity_threshold,
    smoothness_params,
    validate_config,
)
from air_mouse.constants import DEFAULT_CONFIG
from air_mouse.filters import (
    CursorSmoother,
    DeadzoneFilter,
    OneEuroFilter,
    hand_size,
    normalized_pinch_distance,
)
from air_mouse.hud_state import FeedbackEvent, HUDState, TrackingStatus
from air_mouse.input_controller import InputController
from air_mouse.renderer import HUDRenderer, fit_preview_size
from air_mouse.tracker import GestureState, HandTracker


def _lm(x: float, y: float, z: float = 0.0) -> SimpleNamespace:
    return SimpleNamespace(x=x, y=y, z=z)


class TestFilters(unittest.TestCase):
    def test_one_euro_smooths_jitter(self):
        f = OneEuroFilter(freq=30.0, min_cutoff=1.0, beta=0.01)
        out = [f(100.0 + (2.0 if i % 2 == 0 else -2.0), timestamp=i / 30.0) for i in range(1, 20)]
        # Variance of steady-state filtered values should be much smaller than input jump (+/-2)
        self.assertLess(abs(out[-1] - out[-2]), 1.5)

    def test_deadzone_holds_inside_radius_and_moves_outside(self):
        dz = DeadzoneFilter(radius_px=5.0)
        self.assertEqual(dz.apply(100.0, 100.0), (100.0, 100.0))
        self.assertEqual(dz.apply(103.0, 102.0), (100.0, 100.0))
        self.assertEqual(dz.apply(106.0, 100.0), (106.0, 100.0))
        dz.reset()
        self.assertEqual(dz.apply(107.0, 101.0), (107.0, 101.0))

    def test_cursor_smoother_combines_smoothing_and_deadzone(self):
        s = CursorSmoother(min_cutoff=1.5, beta=0.01, deadzone_px=10.0)
        x0, y0 = s.smooth(500.0, 500.0, timestamp=0.0)
        self.assertEqual((x0, y0), (500.0, 500.0))
        x1, y1 = s.smooth(502.0, 501.0, timestamp=0.033)
        self.assertEqual((x1, y1), (500.0, 500.0))
        x2, y2 = s.smooth(600.0, 500.0, timestamp=0.066)
        self.assertGreater(x2, 510.0)
        # Filter still carries a small smoothed fraction of y1=501.0
        self.assertGreaterEqual(y2, 500.0)
        self.assertLess(y2, 501.0)

    def test_scale_invariant_geometry(self):
        lms = [_lm(0.0, 0.0) for _ in range(21)]
        lms[0] = _lm(0.5, 0.8)   # wrist
        lms[9] = _lm(0.5, 0.6)   # middle MCP -> hand_size = 0.2
        lms[4] = _lm(0.5, 0.5)   # thumb tip
        lms[8] = _lm(0.55, 0.5)  # index tip -> dist = 0.05 -> norm = 0.25
        self.assertAlmostEqual(hand_size(lms), 0.2, places=6)
        self.assertAlmostEqual(normalized_pinch_distance(lms, 8), 0.25, places=6)


class TestConfig(unittest.TestCase):
    def test_validate_clamps_out_of_range_values(self):
        raw = {
            "camera_index": -3,
            "deadzone_px": 999,
            "active_area_margin": 0.99,
            "movement_anchor": "Invalid Anchor",
            "show_overlays": "false",
            "gesture_mappings": {"Closed Fist": "None (Disabled)"},
        }
        cfg = validate_config(raw)
        self.assertEqual(cfg["camera_index"], 0)
        self.assertEqual(cfg["deadzone_px"], 20)
        self.assertEqual(cfg["active_area_margin"], 0.45)
        self.assertEqual(cfg["movement_anchor"], DEFAULT_CONFIG["movement_anchor"])
        self.assertFalse(cfg["show_overlays"])
        self.assertEqual(cfg["gesture_mappings"]["Closed Fist"], "None (Disabled)")
        # Unspecified mappings are preserved from defaults
        self.assertEqual(cfg["gesture_mappings"]["Index Finger Point"], "Move Cursor")

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "user_config.json"
            sample = dict(DEFAULT_CONFIG)
            sample["camera_index"] = 2
            sample["deadzone_px"] = 9
            sample["show_overlays"] = False
            self.assertTrue(save_config(sample, cfg_path))
            self.assertTrue(cfg_path.is_file())
            loaded = load_config(cfg_path)
            self.assertEqual(loaded["camera_index"], 2)
            self.assertEqual(loaded["deadzone_px"], 9)
            self.assertFalse(loaded["show_overlays"])

    def test_corrupt_json_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "bad.json"
            cfg_path.write_text("{not valid json", encoding="utf-8")
            loaded = load_config(cfg_path)
            self.assertEqual(loaded["camera_index"], 0)
            self.assertEqual(loaded["deadzone_px"], 4)

    def test_slider_helpers_monotonic(self):
        mc1, b1 = smoothness_params(1)
        mc10, b10 = smoothness_params(10)
        self.assertGreater(mc1, mc10)
        self.assertGreater(b1, b10)
        self.assertLess(reach_margin(1), reach_margin(10))
        self.assertLess(sensitivity_threshold(1), sensitivity_threshold(10))

    def test_apply_presets_for_engineers_and_sales(self):
        cfg = validate_config({})
        apply_preset(cfg, "Presentation / Demo (Sales)")
        self.assertFalse(cfg["show_overlays"])
        self.assertEqual(cfg["deadzone_px"], 6)
        self.assertEqual(cfg["smoothness_slider"], 6)
        self.assertEqual(
            cfg["gesture_mappings"]["Thumb + Ring Pinch"], "None (Disabled)"
        )
        self.assertEqual(
            cfg["gesture_mappings"]["Thumb + Index Pinch"], "Left Click"
        )

        apply_preset(cfg, "CAD (Engineers)")
        self.assertTrue(cfg["show_overlays"])
        self.assertEqual(cfg["deadzone_px"], 4)
        self.assertEqual(
            cfg["gesture_mappings"]["Thumb + Ring Pinch"],
            "Middle Click & Hold (CAD Orbit / Rotate)",
        )

        with self.assertRaises(ValueError):
            apply_preset(cfg, "Nonexistent Preset")

    def test_bundle_and_writable_roots_frozen_vs_source(self):
        self.assertEqual(_get_bundle_root(), REPO_ROOT)
        self.assertEqual(_get_writable_root(), REPO_ROOT)

        with tempfile.TemporaryDirectory() as tmp_meipass, tempfile.TemporaryDirectory() as tmp_exe_dir:
            fake_exe = str(Path(tmp_exe_dir) / "AirMouse.exe")
            with mock.patch.object(sys, "frozen", True, create=True), \
                 mock.patch.object(sys, "_MEIPASS", tmp_meipass, create=True), \
                 mock.patch.object(sys, "executable", fake_exe):
                self.assertEqual(_get_bundle_root(), Path(tmp_meipass))
                self.assertEqual(_get_writable_root(), Path(tmp_exe_dir).resolve())


class TestGestureLogic(unittest.TestCase):
    def test_gesture_state_hysteresis(self):
        gs = GestureState(enter_frames=3, exit_frames=2)
        self.assertFalse(gs.update(True))
        self.assertFalse(gs.update(True))
        self.assertTrue(gs.update(True))
        self.assertTrue(gs.update(False))
        self.assertFalse(gs.update(False))

    def test_classify_hand_poses(self):
        empty_pinches = {
            "thumb_index": False,
            "thumb_middle": False,
            "thumb_ring": False,
            "thumb_pinky": False,
        }
        none_up = dict(thumb=False, index=False, middle=False, ring=False, pinky=False)
        self.assertEqual(HandTracker._classify_hand_pose(none_up, empty_pinches), "Closed Fist")

        middle_only = dict(none_up, middle=True)
        self.assertEqual(
            HandTracker._classify_hand_pose(middle_only, empty_pinches),
            "Middle Finger Only Up",
        )

        pinky_only = dict(none_up, pinky=True)
        self.assertEqual(
            HandTracker._classify_hand_pose(pinky_only, empty_pinches),
            "Pinky Finger Only Up",
        )

        all_up = dict(thumb=True, index=True, middle=True, ring=True, pinky=True)
        self.assertEqual(
            HandTracker._classify_hand_pose(all_up, empty_pinches),
            "Open Palm (All 5 Fingers)",
        )

        pinch = dict(empty_pinches, thumb_index=True)
        self.assertEqual(
            HandTracker._classify_hand_pose(all_up, pinch),
            "Thumb + Index Pinch",
        )


class TestInputController(unittest.TestCase):
    def test_permission_error_triggers_monitor_only_mode(self):
        blocked_reasons = []

        class FakePyAutoGUI:
            PAUSE = 0.1
            FAILSAFE = False

            class FailSafeException(Exception):
                pass

            def size(self):
                return (1280, 720)

            def moveTo(self, x, y, _pause=False):
                raise PermissionError("blocked by policy")

        ctrl = InputController(
            pyautogui_mod=FakePyAutoGUI(),
            on_input_blocked=blocked_reasons.append,
        )
        self.assertEqual(ctrl.get_screen_size(), (1280, 720))
        self.assertFalse(ctrl.move_cursor(100, 100))
        self.assertTrue(ctrl.input_blocked)
        self.assertEqual(len(blocked_reasons), 1)
        self.assertIn("Monitor-Only", ctrl.last_error)

    def test_failsafe_invokes_callback_without_crashing(self):
        reasons = []

        class FakeFailSafe(Exception):
            pass

        class FakePyAutoGUI:
            PAUSE = 0.1
            FAILSAFE = True
            FailSafeException = FakeFailSafe

            def moveTo(self, x, y, _pause=False):
                raise FakeFailSafe("corner")

        ctrl = InputController(
            pyautogui_mod=FakePyAutoGUI(),
            on_failsafe=reasons.append,
        )
        self.assertFalse(ctrl.move_cursor(0, 0))
        self.assertEqual(len(reasons), 1)
        self.assertIn("failsafe", reasons[0].lower())


class _FakeCV2:
    FONT_HERSHEY_SIMPLEX = 0
    LINE_AA = 16

    def __init__(self):
        self.calls: list[str] = []

    def resize(self, frame, size):
        self.calls.append("resize")
        return {"frame": frame, "size": size}

    def rectangle(self, *args, **kwargs):
        self.calls.append("rectangle")

    def line(self, *args, **kwargs):
        self.calls.append("line")

    def circle(self, *args, **kwargs):
        self.calls.append("circle")

    def arrowedLine(self, *args, **kwargs):
        self.calls.append("arrowedLine")

    def putText(self, *args, **kwargs):
        self.calls.append("putText")


class TestHUDRenderer(unittest.TestCase):
    def _sample_state(self) -> HUDState:
        lms = tuple((0.3 + (i % 5) * 0.05, 0.3 + (i // 5) * 0.05) for i in range(21))
        return HUDState(
            fps=30,
            camera_index=0,
            tracking_state=TrackingStatus.TRACKING,
            hand_detected=True,
            gesture_name="Index Finger Point",
            landmarks_2d=lms,
            anchor_norm=(0.5, 0.5),
            bbox_norm=(0.25, 0.25, 0.75, 0.75),
            deadzone_px=6,
            scroll_direction="UP",
            recent_event=FeedbackEvent("click", "Left Click", time.monotonic()),
        )

    def test_demo_mode_skips_all_overlays(self):
        fake_cv2 = _FakeCV2()
        renderer = HUDRenderer(cv2_mod=fake_cv2)
        renderer.render("raw", self._sample_state(), show_overlays=False, target_size=(320, 200))
        self.assertEqual(fake_cv2.calls, ["resize"])

    def test_overlay_mode_draws_bbox_skeleton_and_feedback(self):
        fake_cv2 = _FakeCV2()
        renderer = HUDRenderer(cv2_mod=fake_cv2)
        renderer.render("raw", self._sample_state(), show_overlays=True, target_size=(320, 200))
        self.assertIn("resize", fake_cv2.calls)
        self.assertIn("rectangle", fake_cv2.calls)
        self.assertIn("line", fake_cv2.calls)
        self.assertIn("circle", fake_cv2.calls)
        self.assertIn("arrowedLine", fake_cv2.calls)
        self.assertIn("putText", fake_cv2.calls)


class TestPreviewSizing(unittest.TestCase):
    def test_fit_preview_preserves_4_3_and_16_9_aspect(self):
        w43, h43 = fit_preview_size(640, 480, 440, 260)
        self.assertLessEqual(w43, 440)
        self.assertLessEqual(h43, 260)
        self.assertAlmostEqual(w43 / h43, 4 / 3, delta=0.02)

        w169, h169 = fit_preview_size(1280, 720, 440, 260)
        self.assertLessEqual(w169, 440)
        self.assertLessEqual(h169, 260)
        self.assertAlmostEqual(w169 / h169, 16 / 9, delta=0.02)

    def test_fit_preview_clamps_hidpi_and_handles_invalid_frame(self):
        wc, hc = fit_preview_size(1920, 1080, 2000, 1200)
        self.assertLessEqual(wc, 800)
        self.assertLessEqual(hc, 500)
        self.assertEqual(fit_preview_size(0, 0, 440, 260), (440, 260))

    def test_gui_preview_label_avoids_text_unit_collapse(self):
        gui_src = (REPO_ROOT / "air_mouse" / "gui.py").read_text(encoding="utf-8")
        self.assertIn("self.preview_frame.pack_propagate(False)", gui_src)
        self.assertNotIn("width=60,", gui_src)
        self.assertNotIn("height=15,", gui_src)


if __name__ == "__main__":
    unittest.main()
