"""
constants.py — Single source of truth for landmarks, gestures, actions,
hotkeys, Python version bounds, and default configuration values.
"""

# Supported Python version range (numpy==2.5.4 requires Python >= 3.12)
MIN_PYTHON = (3, 12)
MAX_TESTED_PYTHON = (3, 13)

# Hotkey labels (kept in sync with main.py and gui.py)
PAUSE_HOTKEY_LABEL = "F8"
KILL_HOTKEY_LABEL = "F12 / Ctrl+Shift+Esc"

# MediaPipe 21 Hand Landmark indices
WRIST = 0
THUMB_CMC = 1
THUMB_MCP = 2
THUMB_IP = 3
THUMB_TIP = 4
INDEX_MCP = 5
INDEX_PIP = 6
INDEX_DIP = 7
INDEX_TIP = 8
MIDDLE_MCP = 9
MIDDLE_PIP = 10
MIDDLE_DIP = 11
MIDDLE_TIP = 12
RING_MCP = 13
RING_PIP = 14
RING_DIP = 15
RING_TIP = 16
PINKY_MCP = 17
PINKY_PIP = 18
PINKY_DIP = 19
PINKY_TIP = 20

# Standard 21-point hand skeleton connections
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),          # thumb
    (0, 5), (5, 6), (6, 7), (7, 8),          # index
    (5, 9), (9, 10), (10, 11), (11, 12),     # middle
    (9, 13), (13, 14), (14, 15), (15, 16),   # ring
    (13, 17), (17, 18), (18, 19), (19, 20),  # pinky
    (0, 17),                                 # palm base
)

# Canonical list of recognizable gestures
GESTURE_NAMES = [
    # Pinches
    "Thumb + Index Pinch",
    "Thumb + Middle Pinch",
    "Thumb + Ring Pinch",
    "Thumb + Pinky Pinch",
    # Single fingers
    "Index Finger Point",
    "Middle Finger Only Up",
    "Pinky Finger Only Up",
    "Thumbs Up",
    # Two fingers
    "Index + Middle Fingers Up",
    "Thumb + Index Extended (L-Gun)",
    "Thumb + Pinky Extended (Shaka)",
    "Index + Pinky Up (Horns / Rock)",
    "Middle + Ring Fingers Up",
    # Three fingers
    "Three Fingers Up (Index + Middle + Ring)",
    "Three Fingers (Thumb + Index + Middle)",
    "Spider-Man (Thumb + Index + Pinky)",
    # Four & five fingers / fist
    "Four Fingers Up",
    "Open Palm (All 5 Fingers)",
    "Closed Fist",
]

# Supported actions (including CAD Orbit / Pan / Zoom)
ACTION_NAMES = [
    "Move Cursor",
    "Left Click",
    "Left Click & Hold (Drag)",
    "Right Click",
    "Right Click & Hold",
    "Middle Click",
    "Middle Click & Hold (CAD Orbit / Rotate)",
    "Shift + Middle Hold (CAD Pan)",
    "Ctrl + Middle Hold (CAD Zoom)",
    "Double Click",
    "Scroll Up / Down (Vertical Hand Motion)",
    "Browser Back",
    "Browser Forward",
    "Pause / Resume Mouse",
    "None (Disabled)",
]

MOVEMENT_ANCHORS = [
    "Index Finger Tip",
    "Middle Finger Tip",
    "Hand Center (Palm)",
    "Thumb Tip",
    "Index + Middle Midpoint",
]

DEFAULT_GESTURE_MAPPINGS = {
    "Index Finger Point": "Move Cursor",
    "Thumb + Index Pinch": "Left Click",
    "Thumb + Middle Pinch": "Right Click",
    "Thumb + Ring Pinch": "Middle Click & Hold (CAD Orbit / Rotate)",
    "Thumb + Pinky Pinch": "Shift + Middle Hold (CAD Pan)",
    "Index + Middle Fingers Up": "Scroll Up / Down (Vertical Hand Motion)",
    "Thumb + Index Extended (L-Gun)": "Middle Click & Hold (CAD Orbit / Rotate)",
    "Thumb + Pinky Extended (Shaka)": "Ctrl + Middle Hold (CAD Zoom)",
    "Index + Pinky Up (Horns / Rock)": "Double Click",
    "Three Fingers Up (Index + Middle + Ring)": "Browser Back",
    "Three Fingers (Thumb + Index + Middle)": "None (Disabled)",
    "Spider-Man (Thumb + Index + Pinky)": "None (Disabled)",
    "Middle Finger Only Up": "None (Disabled)",
    "Pinky Finger Only Up": "None (Disabled)",
    "Thumbs Up": "Middle Click",
    "Middle + Ring Fingers Up": "None (Disabled)",
    "Four Fingers Up": "Left Click & Hold (Drag)",
    "Closed Fist": "Pause / Resume Mouse",
    "Open Palm (All 5 Fingers)": "None (Disabled)",
}

# Simplified presentation preset to avoid accidental CAD triggers during demos
SALES_DEMO_GESTURE_MAPPINGS = {
    "Index Finger Point": "Move Cursor",
    "Thumb + Index Pinch": "Left Click",
    "Thumb + Middle Pinch": "Right Click",
    "Thumb + Ring Pinch": "None (Disabled)",
    "Thumb + Pinky Pinch": "None (Disabled)",
    "Index + Middle Fingers Up": "Scroll Up / Down (Vertical Hand Motion)",
    "Thumb + Index Extended (L-Gun)": "None (Disabled)",
    "Thumb + Pinky Extended (Shaka)": "None (Disabled)",
    "Index + Pinky Up (Horns / Rock)": "None (Disabled)",
    "Three Fingers Up (Index + Middle + Ring)": "Browser Back",
    "Three Fingers (Thumb + Index + Middle)": "None (Disabled)",
    "Spider-Man (Thumb + Index + Pinky)": "None (Disabled)",
    "Middle Finger Only Up": "None (Disabled)",
    "Pinky Finger Only Up": "None (Disabled)",
    "Thumbs Up": "None (Disabled)",
    "Middle + Ring Fingers Up": "None (Disabled)",
    "Four Fingers Up": "Left Click & Hold (Drag)",
    "Closed Fist": "Pause / Resume Mouse",
    "Open Palm (All 5 Fingers)": "None (Disabled)",
}

PRESET_PROFILES = {
    "CAD (Engineers)": {
        "show_overlays": True,
        "deadzone_px": 4,
        "smoothness_slider": 5,
        "reach_slider": 5,
        "sensitivity_slider": 5,
        "scroll_speed_slider": 3,
        "movement_anchor": "Index Finger Tip",
        "gesture_mappings": dict(DEFAULT_GESTURE_MAPPINGS),
    },
    "Presentation / Demo (Sales)": {
        "show_overlays": False,
        "deadzone_px": 6,
        "smoothness_slider": 6,
        "reach_slider": 5,
        "sensitivity_slider": 5,
        "scroll_speed_slider": 3,
        "movement_anchor": "Index Finger Tip",
        "gesture_mappings": dict(SALES_DEMO_GESTURE_MAPPINGS),
    },
}

DEFAULT_CONFIG = {
    "camera_index": 0,
    "deadzone_px": 4,
    "smoothing_min_cutoff": 1.5,
    "smoothing_beta": 0.01,
    "active_area_margin": 0.15,
    "pinch_threshold": 0.28,
    "scroll_speed": 3,
    "movement_anchor": "Index Finger Tip",
    "lock_calibration": False,
    "show_preview": True,
    "show_overlays": True,
    "smoothness_slider": 5,
    "reach_slider": 5,
    "sensitivity_slider": 5,
    "scroll_speed_slider": 3,
    "gesture_mappings": dict(DEFAULT_GESTURE_MAPPINGS),
    "calibration": {},
}

# Tuning parameter bounds
MIN_CAMERA_INDEX = 0
MAX_CAMERA_INDEX = 10
MIN_DEADZONE_PX = 0
MAX_DEADZONE_PX = 20
MIN_SLIDER = 1
MAX_SLIDER = 10
