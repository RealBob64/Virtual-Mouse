"""Persistent user settings (saved as JSON in AppPaths.user_data_dir())."""
import json
import os

from AppPaths import user_data_dir
from MouseRecognizer import CALIBRATION_VERSION, Calibration

DEFAULTS = {
    "camera_index": 0,          # which webcam to open
    "sensitivity": 5,           # 1-10, same scale as the GUI slider
    "hotkey": "ctrl+alt+m",     # global pause/resume shortcut
    "start_minimized": False,   # launch straight to the tray
    "auto_calibrate": True,     # run calibration on every launch
    "show_video": True,         # hide the camera preview to save CPU
    "movement_mode": "relative",  # "relative" (like a mouse) or "absolute" (hand = screen)
    "calibration": None,        # last saved Calibration (so you can skip re-calibrating)
}


class Settings:
    def __init__(self):
        """Start with a copy of DEFAULTS, then call load()."""
        self.values = dict(DEFAULTS)
        self.load()

    def load(self):
        """
        Read settings.json if it exists and merge it over DEFAULTS.
        If the file is missing or corrupt, keep the defaults (never crash on startup).
        """
        path = os.path.join(user_data_dir(), "settings.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(saved, dict):
            self.values.update(saved)

    def save(self):
        """Write the current values to settings.json (pretty-printed). Call after any change."""
        path = os.path.join(user_data_dir(), "settings.json")
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(self.values, f, indent=4)
        os.replace(tmp_path, path)

    def get(self, key):
        """Return the value for `key`, falling back to DEFAULTS."""
        return self.values.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        """Update `key` and save immediately."""
        self.values[key] = value
        self.save()

    def save_calibration(self, calibration):
        """
        Convert a MouseRecognizer.Calibration (base, std, center) to plain dicts/lists
        so it can be stored in JSON, then save().
        """
        self.values["calibration"] = {
            "version": CALIBRATION_VERSION,
            "base": dict(calibration.base),
            "std": dict(calibration.std),
            "center": list(calibration.center),
            "press": dict(calibration.press),
            "coupling": dict(calibration.coupling),
            "sympathy": dict(calibration.sympathy),
        }
        self.save()

    def load_calibration(self):
        """
        Rebuild a MouseRecognizer.Calibration from the saved data, or return None if
        nothing was saved. The worker can use this to skip the 10 s calibration.
        """
        data = self.get("calibration")
        if not isinstance(data, dict) or data.get("version") != CALIBRATION_VERSION:
            return None   # nothing saved, or saved with older measurements: recalibrate
        try:
            return Calibration(data["base"], data["std"], tuple(data["center"]),
                               press=data.get("press"), coupling=data.get("coupling"),
                               sympathy=data.get("sympathy"))
        except (KeyError, TypeError, ValueError):
            return None
