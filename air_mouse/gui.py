"""
gui.py — Modular CustomTkinter Control Panel & Compact HUD

Separates UI layout and periodic state polling completely from capture,
tracking, and overlay drawing. Uses only locally bundled CustomTkinter
assets and fonts (zero CDN or remote resource fetches).
"""

from __future__ import annotations

import sys
import time
import tkinter as tk
from typing import Any, Callable

import customtkinter as ctk
import cv2
from PIL import Image, ImageTk

from .config import (
    apply_preset,
    reach_margin,
    sensitivity_threshold,
    smoothness_params,
)
from .constants import (
    ACTION_NAMES,
    DEFAULT_CONFIG,
    DEFAULT_GESTURE_MAPPINGS,
    GESTURE_NAMES,
    KILL_HOTKEY_LABEL,
    MAX_DEADZONE_PX,
    MIN_DEADZONE_PX,
    MOVEMENT_ANCHORS,
    PAUSE_HOTKEY_LABEL,
)
from .hud_state import HUDState, TrackingStatus
from .renderer import HUDRenderer, fit_preview_size

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

_STATUS_COLORS = {
    TrackingStatus.STOPPED: "#7f8c8d",
    TrackingStatus.TRACKING: "#2ecc71",
    TrackingStatus.PAUSED: "#f39c12",
    TrackingStatus.CALIBRATING: "#3498db",
    TrackingStatus.INPUT_BLOCKED: "#e67e22",
    TrackingStatus.KILLED: "#e74c3c",
    TrackingStatus.ERROR: "#e74c3c",
}


class AirMouseApp(ctk.CTk):
    """Lightweight dark-mode HUD and configuration panel for Air Mouse."""

    PREVIEW_W = 440
    PREVIEW_H = 260
    CAMERA_OPTIONS = ["0", "1", "2", "3"]

    def __init__(
        self,
        tracker: Any,
        config: dict[str, Any],
        save_fn: Callable[[dict[str, Any]], Any] | None = None,
        renderer: HUDRenderer | None = None,
    ):
        super().__init__()
        self.tracker = tracker
        self.config_data = config
        self.save_fn = save_fn
        self.renderer = renderer or HUDRenderer()

        self.title("Air Mouse — Offline Controller")
        self.geometry("500x820")
        self.minsize(460, 680)
        self.resizable(True, True)

        self._preview_photo: ImageTk.PhotoImage | None = None
        self._last_frame_ref: Any = None
        self._last_state_ref: HUDState | None = None
        self._last_overlay_flag: bool | None = None
        self._preview_error_logged = False
        self._cal_msg = ""
        self._cal_step = ""
        self._captured_gesture = "Index Finger Point"
        self._mapping_vars: dict[str, ctk.StringVar] = {}
        self._slider_widgets: dict[str, tuple[ctk.CTkSlider, ctk.CTkLabel]] = {}

        self._build_ui()
        self._bind_local_hotkeys()

        # Lightweight polling intervals (preview ~30 FPS, status ~6-7 Hz)
        self.after(33, self._update_preview)
        self.after(140, self._update_status)

    def _bind_local_hotkeys(self) -> None:
        """Backup in-app hotkeys when global OS keyboard hooks are blocked."""
        self.bind("<F8>", lambda _e: self._on_pause())
        self.bind("<F12>", lambda _e: self._on_kill())

    # ── UI Construction ──────────────────────────────────────

    def _build_ui(self) -> None:
        self._build_status_bar()
        self._build_alert_banner()
        self._build_preview_area()
        self._build_feedback_pills()

        self.tabs = ctk.CTkTabview(self, height=350)
        self.tabs.pack(padx=10, pady=(4, 8), fill="both", expand=True)
        tab_ctrl = self.tabs.add("Controls")
        tab_map = self.tabs.add("Gesture & CAD Map")

        self._build_controls_tab(tab_ctrl)
        self._build_mapping_tab(tab_map)

    def _build_status_bar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color="#1b222c", corner_radius=8)
        bar.pack(padx=10, pady=(8, 4), fill="x")

        top = ctk.CTkFrame(bar, fg_color="transparent")
        top.pack(padx=8, pady=(5, 2), fill="x")

        self.state_pill = ctk.CTkLabel(
            top,
            text="STOPPED",
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#7f8c8d",
            text_color="#101418",
            corner_radius=6,
            width=102,
            height=22,
        )
        self.state_pill.pack(side="left", padx=(0, 8))

        self.fps_lbl = ctk.CTkLabel(
            top, text="FPS: --", font=ctk.CTkFont(size=11, weight="bold")
        )
        self.fps_lbl.pack(side="left", padx=(0, 10))

        self.cam_lbl = ctk.CTkLabel(
            top,
            text=f"Cam #{self.config_data.get('camera_index', 0)}",
            font=ctk.CTkFont(size=11),
            text_color="#b2bec3",
        )
        self.cam_lbl.pack(side="left", padx=(0, 10))

        self.mode_lbl = ctk.CTkLabel(
            top,
            text="Mode: IDLE",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#74b9ff",
        )
        self.mode_lbl.pack(side="right")

        bottom = ctk.CTkFrame(bar, fg_color="transparent")
        bottom.pack(padx=8, pady=(0, 5), fill="x")

        ctk.CTkLabel(
            bottom,
            text=f"Pause/Resume: {PAUSE_HOTKEY_LABEL}   |   Emergency Kill: {KILL_HOTKEY_LABEL}",
            font=ctk.CTkFont(size=10),
            text_color="#95a5a6",
        ).pack(side="left")

        ctk.CTkLabel(
            bottom,
            text="Offline Mode",
            font=ctk.CTkFont(size=10),
            text_color="#55efc4",
        ).pack(side="right")

    def _build_alert_banner(self) -> None:
        self.alert_frame = ctk.CTkFrame(self, fg_color="#3b2020", corner_radius=6)
        self.alert_lbl = ctk.CTkLabel(
            self.alert_frame,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#ffb3b3",
            wraplength=455,
            justify="left",
        )
        self.alert_lbl.pack(padx=10, pady=5, anchor="w")

    def _show_alert(self, message: str, color: str = "#3b2020", text_color: str = "#ffb3b3") -> None:
        self.alert_frame.configure(fg_color=color)
        self.alert_lbl.configure(text=message, text_color=text_color)
        if not self.alert_frame.winfo_ismapped():
            self.alert_frame.pack(
                padx=10, pady=(0, 4), fill="x", before=self.preview_frame
            )

    def _hide_alert(self) -> None:
        if self.alert_frame.winfo_ismapped():
            self.alert_frame.pack_forget()

    def _build_preview_area(self) -> None:
        self.preview_frame = ctk.CTkFrame(
            self, fg_color="#11151b", corner_radius=8, height=self.PREVIEW_H + 8
        )
        self.preview_frame.pack(padx=10, pady=(2, 4), fill="x")
        # Keep container height fixed in pixels whether showing text or video frame
        self.preview_frame.pack_propagate(False)

        self.preview_label = tk.Label(
            self.preview_frame,
            bg="#0b0e12",
            fg="#7f8c8d",
            text="Preview idle — click Start Tracking",
            font=("Segoe UI", 10),
            anchor="center",
            borderwidth=0,
            highlightthickness=0,
        )
        self.preview_label.pack(padx=4, pady=4, fill="both", expand=True)

    def _build_feedback_pills(self) -> None:
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(padx=10, pady=(0, 2), fill="x")

        self.pill_click = self._make_feedback_pill(row, "CLICK")
        self.pill_drag = self._make_feedback_pill(row, "DRAG")
        self.pill_scroll = self._make_feedback_pill(row, "SCROLL")
        self.pill_cad = self._make_feedback_pill(row, "CAD")

    def _make_feedback_pill(self, parent: Any, text: str) -> ctk.CTkLabel:
        lbl = ctk.CTkLabel(
            parent,
            text=text,
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color="#232a34",
            text_color="#636e72",
            corner_radius=6,
            height=22,
        )
        lbl.pack(side="left", padx=2, expand=True, fill="x")
        return lbl

    # ── Controls Tab ─────────────────────────────────────────

    def _build_controls_tab(self, parent: Any) -> None:
        scroll_c = ctk.CTkScrollableFrame(parent)
        scroll_c.pack(padx=2, pady=2, fill="both", expand=True)

        # Primary actions
        btn_row = ctk.CTkFrame(scroll_c, fg_color="transparent")
        btn_row.pack(padx=8, pady=(4, 4), fill="x")

        self.start_btn = ctk.CTkButton(
            btn_row,
            text="Start Tracking",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color="#2ecc71",
            hover_color="#27ae60",
            text_color="#101418",
            height=36,
            command=self._on_start_stop,
        )
        self.start_btn.pack(side="left", padx=(0, 4), expand=True, fill="x")

        self.pause_btn = ctk.CTkButton(
            btn_row,
            text=f"Pause ({PAUSE_HOTKEY_LABEL})",
            height=36,
            width=115,
            command=self._on_pause,
        )
        self.pause_btn.pack(side="left", padx=(0, 4))

        self.kill_btn = ctk.CTkButton(
            btn_row,
            text="Kill (F12)",
            height=36,
            width=84,
            fg_color="#c0392b",
            hover_color="#e74c3c",
            command=self._on_kill,
        )
        self.kill_btn.pack(side="left")

        # One-click workflow presets (plug-and-play for Engineers & Sales)
        preset_fr = ctk.CTkFrame(scroll_c, fg_color="#1e252f", corner_radius=6)
        preset_fr.pack(padx=8, pady=(4, 2), fill="x")

        ctk.CTkLabel(
            preset_fr,
            text="Quick Mode:",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color="#b2bec3",
        ).pack(side="left", padx=(8, 6), pady=5)

        ctk.CTkButton(
            preset_fr,
            text="CAD Mode (Engineers)",
            height=26,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#0984e3",
            hover_color="#3498db",
            command=lambda: self._on_apply_preset("CAD (Engineers)"),
        ).pack(side="left", padx=(0, 4), pady=5, expand=True, fill="x")

        ctk.CTkButton(
            preset_fr,
            text="Demo Mode (Sales)",
            height=26,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#00b894",
            hover_color="#00cec9",
            text_color="#101418",
            command=lambda: self._on_apply_preset("Presentation / Demo (Sales)"),
        ).pack(side="left", padx=(0, 6), pady=5, expand=True, fill="x")

        # Camera index & movement anchor
        meta_row = ctk.CTkFrame(scroll_c, fg_color="transparent")
        meta_row.pack(padx=8, pady=(6, 2), fill="x")

        ctk.CTkLabel(meta_row, text="Camera:", font=ctk.CTkFont(size=12)).pack(side="left")
        self.cam_var = ctk.StringVar(value=str(self.config_data.get("camera_index", 0)))
        cam_menu = ctk.CTkOptionMenu(
            meta_row,
            variable=self.cam_var,
            values=self.CAMERA_OPTIONS,
            width=64,
            command=self._on_camera_change,
        )
        cam_menu.pack(side="left", padx=(6, 14))

        ctk.CTkLabel(meta_row, text="Anchor:", font=ctk.CTkFont(size=12)).pack(side="left")
        self.anchor_var = ctk.StringVar(
            value=self.config_data.get("movement_anchor", "Index Finger Tip")
        )
        anchor_menu = ctk.CTkOptionMenu(
            meta_row,
            variable=self.anchor_var,
            values=MOVEMENT_ANCHORS,
            width=175,
            command=self._on_anchor_change,
        )
        anchor_menu.pack(side="right")

        # Switches
        sw_row = ctk.CTkFrame(scroll_c, fg_color="transparent")
        sw_row.pack(padx=8, pady=(6, 4), fill="x")

        self._preview_var = ctk.BooleanVar(
            value=bool(self.config_data.get("show_preview", True))
        )
        ctk.CTkSwitch(
            sw_row,
            text="Preview",
            variable=self._preview_var,
            command=self._on_preview_toggle,
            width=40,
        ).pack(side="left", padx=(0, 12))

        self._overlay_var = ctk.BooleanVar(
            value=bool(self.config_data.get("show_overlays", True))
        )
        ctk.CTkSwitch(
            sw_row,
            text="Show Overlays",
            variable=self._overlay_var,
            command=self._on_overlay_toggle,
            width=40,
        ).pack(side="left", padx=(0, 12))

        self._lock_var = ctk.BooleanVar(
            value=bool(self.config_data.get("lock_calibration", False))
        )
        ctk.CTkSwitch(
            sw_row,
            text="Lock Cal",
            variable=self._lock_var,
            command=self._on_lock_toggle,
            width=40,
        ).pack(side="left")

        # Precision Tuning Panel
        panel = ctk.CTkFrame(scroll_c, fg_color="#1e252f", corner_radius=8)
        panel.pack(padx=8, pady=(6, 6), fill="x")

        panel_hdr = ctk.CTkFrame(panel, fg_color="transparent")
        panel_hdr.pack(padx=10, pady=(6, 2), fill="x")
        ctk.CTkLabel(
            panel_hdr,
            text="Deadzone, Smoothing & Sensitivity",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#74b9ff",
        ).pack(side="left")
        ctk.CTkButton(
            panel_hdr,
            text="Reset Tuning",
            height=22,
            width=92,
            font=ctk.CTkFont(size=10),
            fg_color="#34495e",
            hover_color="#4a6278",
            command=self._on_reset_tuning,
        ).pack(side="right")

        slider_defs = [
            ("Deadzone (px)", "deadzone_px", MIN_DEADZONE_PX, MAX_DEADZONE_PX, 4),
            ("Cursor Smoothness", "smoothness_slider", 1, 10, 5),
            ("Pinch Sensitivity", "sensitivity_slider", 1, 10, 5),
            ("Active Reach Area", "reach_slider", 1, 10, 5),
            ("Scroll Speed", "scroll_speed_slider", 1, 10, 3),
        ]
        for label, key, lo, hi, default in slider_defs:
            val = self.config_data.get(key, default)
            fr = ctk.CTkFrame(panel, fg_color="transparent")
            fr.pack(padx=10, pady=(3, 0), fill="x")
            ctk.CTkLabel(fr, text=label, font=ctk.CTkFont(size=11)).pack(side="left")
            val_lbl = ctk.CTkLabel(
                fr,
                text=str(int(round(val))),
                width=28,
                font=ctk.CTkFont(size=11, weight="bold"),
            )
            val_lbl.pack(side="right")

            slider = ctk.CTkSlider(
                panel,
                from_=lo,
                to=hi,
                number_of_steps=hi - lo,
                command=lambda v, k=key, vl=val_lbl: self._on_slider(k, v, vl),
            )
            slider.set(val)
            slider.pack(padx=10, pady=(0, 4), fill="x")
            self._slider_widgets[key] = (slider, val_lbl)

        # Calibration
        self.cal_btn = ctk.CTkButton(
            scroll_c,
            text="Calibrate Hand (8 sec)",
            height=30,
            fg_color="#34495e",
            hover_color="#2c3e50",
            command=self._on_calibrate,
        )
        self.cal_btn.pack(padx=8, pady=(2, 2), fill="x")

        self.cal_lbl = ctk.CTkLabel(
            scroll_c,
            text="",
            font=ctk.CTkFont(size=11),
            text_color="#f1c40f",
            wraplength=420,
            justify="left",
        )
        self.cal_lbl.pack(padx=10, pady=(0, 4), anchor="w")

    # ── Gesture & CAD Mapping Tab ────────────────────────────

    def _build_mapping_tab(self, parent: Any) -> None:
        scroll_m = ctk.CTkScrollableFrame(parent)
        scroll_m.pack(padx=2, pady=2, fill="both", expand=True)

        cap_box = ctk.CTkFrame(scroll_m, fg_color="#1e272e", corner_radius=8)
        cap_box.pack(padx=4, pady=(4, 8), fill="x")

        ctk.CTkLabel(
            cap_box,
            text="Live Pose Capture & Quick Assign",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#00d2d3",
        ).pack(padx=8, pady=(6, 2), anchor="w")

        self.live_pose_lbl = ctk.CTkLabel(
            cap_box,
            text="Live Pose: [ None ]",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#f1c40f",
        )
        self.live_pose_lbl.pack(padx=8, pady=1, anchor="w")

        self.live_fingers_lbl = ctk.CTkLabel(
            cap_box,
            text="Fingers: No hand",
            font=ctk.CTkFont(size=11),
            text_color="#bdc3c7",
        )
        self.live_fingers_lbl.pack(padx=8, pady=1, anchor="w")

        ctk.CTkButton(
            cap_box,
            text="Capture Current Hand Pose",
            height=28,
            fg_color="#0984e3",
            hover_color="#74b9ff",
            command=self._on_capture_pose,
        ).pack(padx=8, pady=4, fill="x")

        targ_row = ctk.CTkFrame(cap_box, fg_color="transparent")
        targ_row.pack(padx=8, pady=(2, 4), fill="x")

        self.target_lbl = ctk.CTkLabel(
            targ_row,
            text="Target: Index Finger Point",
            font=ctk.CTkFont(size=11, weight="bold"),
            wraplength=180,
            justify="left",
        )
        self.target_lbl.pack(side="left", padx=(0, 4))

        self.quick_action_var = ctk.StringVar(
            value="Middle Click & Hold (CAD Orbit / Rotate)"
        )
        ctk.CTkOptionMenu(
            targ_row,
            variable=self.quick_action_var,
            values=ACTION_NAMES,
            width=195,
        ).pack(side="right")

        ctk.CTkButton(
            cap_box,
            text="Assign Action to Captured Pose",
            height=26,
            fg_color="#00b894",
            hover_color="#55efc4",
            text_color="#101418",
            command=self._on_assign_captured,
        ).pack(padx=8, pady=(2, 6), fill="x")

        ctk.CTkLabel(
            scroll_m,
            text="All Gesture & CAD Mappings",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#74b9ff",
        ).pack(padx=4, pady=(4, 2), anchor="w")

        self.mappings_container = ctk.CTkFrame(scroll_m, fg_color="transparent")
        self.mappings_container.pack(padx=2, pady=2, fill="x")
        self._refresh_mappings_table()

        ctk.CTkButton(
            scroll_m,
            text="Reset Mappings to CAD Defaults",
            height=30,
            fg_color="#e67e22",
            hover_color="#d35400",
            command=self._on_reset_defaults,
        ).pack(padx=8, pady=(8, 6), fill="x")

    def _refresh_mappings_table(self) -> None:
        for widget in self.mappings_container.winfo_children():
            widget.destroy()

        mappings = self.config_data.get("gesture_mappings", dict(DEFAULT_GESTURE_MAPPINGS))
        all_keys = list(GESTURE_NAMES)
        for key in mappings:
            if key not in all_keys:
                all_keys.append(key)

        self._mapping_vars.clear()
        for gesture in all_keys:
            row = ctk.CTkFrame(self.mappings_container, fg_color="transparent")
            row.pack(padx=2, pady=2, fill="x")

            current = mappings.get(gesture, "None (Disabled)")
            is_cad = "CAD" in str(current)
            ctk.CTkLabel(
                row,
                text=gesture,
                font=ctk.CTkFont(size=11),
                text_color="#55efc4" if is_cad else "#ecf0f1",
                wraplength=175,
                justify="left",
                anchor="w",
            ).pack(side="left", padx=(0, 4))

            var = ctk.StringVar(value=current)
            self._mapping_vars[gesture] = var
            ctk.CTkOptionMenu(
                row,
                variable=var,
                values=ACTION_NAMES,
                width=205,
                command=lambda v, g=gesture: self._on_mapping(g, v),
            ).pack(side="right")

    # ── Callbacks ────────────────────────────────────────────

    def _on_start_stop(self) -> None:
        if not self.tracker.is_running:
            show_preview = bool(self._preview_var.get())
            self.tracker.toggle_preview(show_preview)
            self._last_frame_ref = None
            self._last_state_ref = None
            self._last_overlay_flag = None
            self._preview_error_logged = False
            if show_preview:
                self.preview_label.configure(image="", text="Starting camera...")
                self.preview_label.image = None

            cam_idx = int(self.cam_var.get())
            ok, err = self.tracker.start(camera_index=cam_idx)
            if not ok:
                self._clear_preview()
                self._show_alert(err)
                return
            self._hide_alert()
            self.start_btn.configure(
                text="Stop Tracking",
                fg_color="#e74c3c",
                hover_color="#c0392b",
                text_color="#ffffff",
            )
            self._save()
        else:
            self.tracker.stop()
            self.start_btn.configure(
                text="Start Tracking",
                fg_color="#2ecc71",
                hover_color="#27ae60",
                text_color="#101418",
            )
            self._clear_preview()

    def _on_pause(self) -> None:
        if self.tracker.is_running:
            self.tracker.toggle_pause()

    def _on_kill(self) -> None:
        if self.tracker.is_running:
            self.tracker.emergency_kill()
            self.start_btn.configure(
                text="Start Tracking",
                fg_color="#2ecc71",
                hover_color="#27ae60",
                text_color="#101418",
            )
            self._clear_preview()
            self._show_alert(
                "Emergency Kill-Switch activated. All holds released. Click Start Tracking to resume."
            )

    def _on_camera_change(self, value: str) -> None:
        idx = int(value)
        self.tracker.set_camera_index(idx)
        self.cam_lbl.configure(text=f"Cam #{idx}")
        self._save()
        if self.tracker.is_running:
            self._show_alert(
                f"Camera changed to #{idx}. Stop and Start Tracking to switch device.",
                color="#2e2d1b",
                text_color="#f7dc6f",
            )

    def _on_anchor_change(self, value: str) -> None:
        self.config_data["movement_anchor"] = value
        self._save()

    def _on_preview_toggle(self) -> None:
        show = bool(self._preview_var.get())
        self.config_data["show_preview"] = show
        self.tracker.toggle_preview(show)
        if not show:
            self._clear_preview(text="Preview disabled (lowest CPU mode)")
        self._save()

    def _on_overlay_toggle(self) -> None:
        self.config_data["show_overlays"] = bool(self._overlay_var.get())
        self._save()

    def _on_lock_toggle(self) -> None:
        self.config_data["lock_calibration"] = bool(self._lock_var.get())
        self._save()

    def _on_calibrate(self) -> None:
        if not self.tracker.is_running:
            self.cal_lbl.configure(text="Start tracking first, then run calibration.")
            return
        self.tracker.start_calibration(callback=self._cal_callback)

    def _cal_callback(self, step: str, msg: str) -> None:
        self._cal_step = step
        self._cal_msg = msg

    def _on_slider(self, key: str, value: float, val_label: ctk.CTkLabel) -> None:
        ival = int(round(value))
        val_label.configure(text=str(ival))
        self.config_data[key] = ival

        if key == "deadzone_px":
            self.tracker.update_deadzone(ival)
        elif key == "smoothness_slider":
            mc, beta = smoothness_params(ival)
            self.config_data["smoothing_min_cutoff"] = mc
            self.config_data["smoothing_beta"] = beta
            self.tracker.update_smoothing(min_cutoff=mc, beta=beta)
        elif key == "reach_slider":
            self.config_data["active_area_margin"] = reach_margin(ival)
        elif key == "sensitivity_slider":
            self.config_data["pinch_threshold"] = sensitivity_threshold(ival)
        elif key == "scroll_speed_slider":
            self.config_data["scroll_speed"] = ival

        self._save()

    def _on_reset_tuning(self) -> None:
        tuning_keys = (
            "deadzone_px",
            "smoothness_slider",
            "sensitivity_slider",
            "reach_slider",
            "scroll_speed_slider",
        )
        for key in tuning_keys:
            default_val = DEFAULT_CONFIG[key]
            self.config_data[key] = default_val
            if key in self._slider_widgets:
                slider, lbl = self._slider_widgets[key]
                slider.set(default_val)
                lbl.configure(text=str(int(default_val)))

        mc, beta = smoothness_params(DEFAULT_CONFIG["smoothness_slider"])
        self.config_data["smoothing_min_cutoff"] = mc
        self.config_data["smoothing_beta"] = beta
        self.config_data["active_area_margin"] = reach_margin(DEFAULT_CONFIG["reach_slider"])
        self.config_data["pinch_threshold"] = sensitivity_threshold(
            DEFAULT_CONFIG["sensitivity_slider"]
        )
        self.config_data["scroll_speed"] = DEFAULT_CONFIG["scroll_speed_slider"]

        self.tracker.update_deadzone(DEFAULT_CONFIG["deadzone_px"])
        self.tracker.update_smoothing(min_cutoff=mc, beta=beta)
        self._save()

    def _on_capture_pose(self) -> None:
        pose = self.tracker.current_pose_name
        if pose and pose != "None":
            self._captured_gesture = pose
            self.target_lbl.configure(text=f"Target: {pose}")
            current = self.config_data.get("gesture_mappings", {}).get(
                pose, "Middle Click & Hold (CAD Orbit / Rotate)"
            )
            self.quick_action_var.set(current)
        else:
            self.target_lbl.configure(text="Hold hand in front of camera first.")

    def _on_assign_captured(self) -> None:
        pose = self._captured_gesture
        action = self.quick_action_var.get()
        if pose and pose != "None":
            self.config_data.setdefault("gesture_mappings", {})[pose] = action
            if pose in self._mapping_vars:
                self._mapping_vars[pose].set(action)
            else:
                self._refresh_mappings_table()
            self._save()
            self.target_lbl.configure(text=f"Assigned: {pose} -> {action}")

    def _on_mapping(self, gesture: str, action: str) -> None:
        self.config_data.setdefault("gesture_mappings", {})[gesture] = action
        self._save()

    def _on_apply_preset(self, preset_name: str) -> None:
        apply_preset(self.config_data, preset_name)
        self._overlay_var.set(bool(self.config_data.get("show_overlays", True)))
        self.anchor_var.set(self.config_data.get("movement_anchor", "Index Finger Tip"))

        for key, (slider, lbl) in self._slider_widgets.items():
            val = self.config_data.get(key)
            if val is not None:
                slider.set(val)
                lbl.configure(text=str(int(round(val))))

        self.tracker.update_deadzone(self.config_data["deadzone_px"])
        self.tracker.update_smoothing(
            min_cutoff=self.config_data["smoothing_min_cutoff"],
            beta=self.config_data["smoothing_beta"],
        )
        self._refresh_mappings_table()
        self._save()

        self._show_alert(
            f"Switched to {preset_name} preset and saved settings.",
            color="#19382d",
            text_color="#82e0aa",
        )
        self.after(3000, self._clear_preset_notice)

    def _clear_preset_notice(self) -> None:
        if "Switched to " in str(self.alert_lbl.cget("text")):
            self._hide_alert()

    def _on_reset_defaults(self) -> None:
        self.config_data["gesture_mappings"] = dict(DEFAULT_GESTURE_MAPPINGS)
        self._refresh_mappings_table()
        self._save()

    # ── Periodic UI Updates ──────────────────────────────────

    def _update_preview(self) -> None:
        try:
            if self._preview_var.get() and self.tracker.is_running:
                frame, state = self.tracker.get_preview_snapshot()
                if frame is not None:
                    show_overlays = bool(self._overlay_var.get())
                    now = time.monotonic()
                    event_expiring = (
                        state.recent_event is not None
                        and not state.recent_event.is_active(now)
                        and state.recent_event.is_active(now - 0.06)
                    )
                    if (
                        frame is self._last_frame_ref
                        and state is self._last_state_ref
                        and show_overlays == self._last_overlay_flag
                        and not event_expiring
                    ):
                        return

                    avail_w = self.preview_label.winfo_width()
                    avail_h = self.preview_label.winfo_height()
                    if avail_w < 50 or avail_h < 50:
                        avail_w, avail_h = self.PREVIEW_W, self.PREVIEW_H

                    fh, fw = frame.shape[:2]
                    target_size = fit_preview_size(fw, fh, avail_w, avail_h)

                    rendered = self.renderer.render(
                        frame,
                        state,
                        show_overlays=show_overlays,
                        target_size=target_size,
                        now=now,
                    )
                    rgb = cv2.cvtColor(rendered, cv2.COLOR_BGR2RGB)
                    img = Image.fromarray(rgb)
                    photo = ImageTk.PhotoImage(img)
                    self._preview_photo = photo
                    self.preview_label.image = photo
                    self.preview_label.configure(image=photo, text="")
                    self._last_frame_ref = frame
                    self._last_state_ref = state
                    self._last_overlay_flag = show_overlays
        except Exception as exc:
            if not self._preview_error_logged:
                print(f"[gui] Preview render error: {exc}", file=sys.stderr)
                self._preview_error_logged = True
        finally:
            self.after(33, self._update_preview)

    def _update_feedback_pills(self, state: HUDState, now: float) -> None:
        # Click pill
        if (
            state.recent_event is not None
            and state.recent_event.kind == "click"
            and state.recent_event.is_active(now)
        ):
            self.pill_click.configure(
                text=state.recent_event.label.upper(),
                fg_color="#2ecc71",
                text_color="#101418",
            )
        else:
            self.pill_click.configure(
                text="CLICK", fg_color="#232a34", text_color="#636e72"
            )

        # Drag pill
        if state.is_dragging:
            self.pill_drag.configure(
                text="DRAG ACTIVE", fg_color="#f39c12", text_color="#101418"
            )
        else:
            self.pill_drag.configure(
                text="DRAG", fg_color="#232a34", text_color="#636e72"
            )

        # Scroll pill
        if state.scroll_direction == "UP":
            self.pill_scroll.configure(
                text="SCROLL ▲", fg_color="#3498db", text_color="#ffffff"
            )
        elif state.scroll_direction == "DOWN":
            self.pill_scroll.configure(
                text="SCROLL ▼", fg_color="#3498db", text_color="#ffffff"
            )
        else:
            self.pill_scroll.configure(
                text="SCROLL", fg_color="#232a34", text_color="#636e72"
            )

        # CAD hold pill
        if state.is_middle_holding:
            self.pill_cad.configure(
                text="CAD ORBIT", fg_color="#00cec9", text_color="#101418"
            )
        elif state.is_shift_middle_holding:
            self.pill_cad.configure(
                text="CAD PAN", fg_color="#fdcb6e", text_color="#101418"
            )
        elif state.is_ctrl_middle_holding:
            self.pill_cad.configure(
                text="CAD ZOOM", fg_color="#a29bfe", text_color="#101418"
            )
        else:
            self.pill_cad.configure(
                text="CAD", fg_color="#232a34", text_color="#636e72"
            )

    def _update_status(self) -> None:
        now = time.monotonic()
        state = self.tracker.get_hud_state()

        pill_color = _STATUS_COLORS.get(state.tracking_state, "#7f8c8d")
        self.state_pill.configure(
            text=state.tracking_state.value, fg_color=pill_color
        )
        self.fps_lbl.configure(
            text=f"FPS: {state.fps}" if self.tracker.is_running else "FPS: --"
        )
        self.cam_lbl.configure(text=f"Cam #{state.camera_index}")
        self.mode_lbl.configure(text=f"Mode: {state.gesture_mode}")

        # Sync Start button if stopped externally (e.g. failsafe / global kill hotkey)
        if not self.tracker.is_running:
            self.start_btn.configure(
                text="Start Tracking",
                fg_color="#2ecc71",
                hover_color="#27ae60",
                text_color="#101418",
            )
            self.pause_btn.configure(text=f"Pause ({PAUSE_HOTKEY_LABEL})")
        else:
            self.pause_btn.configure(
                text=(
                    f"Resume ({PAUSE_HOTKEY_LABEL})"
                    if self.tracker.is_paused
                    else f"Pause ({PAUSE_HOTKEY_LABEL})"
                )
            )

        # Surface runtime warnings/errors (input blocked, killed, camera error)
        if state.tracking_state in (TrackingStatus.ERROR, TrackingStatus.KILLED):
            self._show_alert(state.status_message)
        elif state.tracking_state == TrackingStatus.INPUT_BLOCKED:
            self._show_alert(
                state.input_error or state.status_message,
                color="#3b2d18",
                text_color="#f8c471",
            )

        # Live pose monitor
        if self.tracker.is_running and state.hand_detected:
            self.live_pose_lbl.configure(text=f"Live Pose: [ {state.gesture_name} ]")
            self.live_fingers_lbl.configure(text=f"Fingers: {state.fingers_summary}")
        else:
            self.live_pose_lbl.configure(text="Live Pose: [ None ]")
            self.live_fingers_lbl.configure(text="Fingers: No hand")

        self._update_feedback_pills(state, now)

        if self._cal_msg:
            self.cal_lbl.configure(text=self._cal_msg)
            if self._cal_step == "done":
                self._save()
                self.after(3500, lambda: self.cal_lbl.configure(text=""))
            self._cal_msg = ""

        self.after(140, self._update_status)

    def _clear_preview(self, text: str = "Preview idle — click Start Tracking") -> None:
        self._last_frame_ref = None
        self._last_state_ref = None
        self._last_overlay_flag = None
        self.preview_label.configure(image="", text=text)
        self.preview_label.image = None
        self._preview_photo = None

    def _save(self) -> None:
        if self.save_fn is not None:
            self.save_fn(self.config_data)
