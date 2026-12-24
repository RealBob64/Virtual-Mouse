import math
import os
import random
import sys
import time
import types
from unittest.mock import MagicMock

import pytest

SRC = os.path.join(os.path.dirname(__file__), "..", "src")
sys.path.insert(0, os.path.abspath(SRC))


# ---------------------------------------------------------------- fake libs
class FakePyAutoGUI(types.ModuleType):
    """Records calls instead of touching the real mouse."""

    def __init__(self):
        super().__init__("pyautogui")
        self.PAUSE = 0.1
        self.FAILSAFE = True
        self.screen = (1920, 1080)
        self.calls = []
        self.cursor = None

    def size(self):
        return self.screen

    def moveTo(self, x, y):
        assert 0 <= x < self.screen[0] and 0 <= y < self.screen[1], f"off-screen {x},{y}"
        self.calls.append(("move", x, y))
        self.cursor = (x, y)

    def position(self):
        """Where the real cursor is (screen centre until something moves it)."""
        return self.cursor if self.cursor else (self.screen[0] // 2, self.screen[1] // 2)

    def click(self, button="left"):
        self.calls.append(("click", button))

    def scroll(self, amount):
        self.calls.append(("scroll", amount))

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


_fake_pag = FakePyAutoGUI()
sys.modules["pyautogui"] = _fake_pag


class _Signal:
    def __init__(self, *a):
        self.name = None

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return obj.__dict__.setdefault("_sig_" + self.name, _BoundSignal())


class _BoundSignal:
    def __init__(self):
        self.emitted = []

    def emit(self, *a):
        self.emitted.append(a)

    def connect(self, f):
        pass


class _QThread:
    def __init__(self, *a, **k):
        pass

    def msleep(self, ms):
        pass


qtcore = types.ModuleType("PySide6.QtCore")
qtcore.QThread = _QThread
qtcore.Signal = _Signal
qtcore.Qt = MagicMock()
pyside = types.ModuleType("PySide6")
pyside.QtCore = qtcore
sys.modules.setdefault("PySide6", pyside)
sys.modules["PySide6.QtCore"] = qtcore
for name in ("cv2", "mediapipe"):
    sys.modules.setdefault(name, MagicMock())


@pytest.fixture
def pag():
    _fake_pag.calls.clear()
    _fake_pag.cursor = None
    _fake_pag.screen = (1920, 1080)
    return _fake_pag


# ---------------------------------------------------------------- clock
class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def tick(self, dt=1 / 30):
        self.t += dt


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(time, "monotonic", c)
    return c


# ---------------------------------------------------------------- synthetic hand
_MCP = {5: (-0.06, -0.19), 9: (0.0, -0.20), 13: (0.05, -0.19), 17: (0.09, -0.17)}
_TIP = {5: 8, 9: 12, 13: 16, 17: 20}


def make_hand(index=1.4, middle=1.4, ring=1.2, pinky=1.1, thumb=1.3,
              rot=0.0, scale=1.0, x=0.5, y=0.6, noise=0.0, rng=None):
    """
    Build 21 MediaPipe-style landmarks from finger *extension ratios*
    (tip-wrist / mcp-wrist). thumb is the thumb-tip->index-knuckle distance
    in units of hand scale. Optionally rotated/scaled/translated/noisy.
    """
    ext = {5: index, 9: middle, 13: ring, 17: pinky}
    pts = [[0.0, 0.0]] * 21
    pts = [list(p) for p in pts]
    for m, (mx, my) in _MCP.items():
        pts[m] = [mx, my]
        pts[_TIP[m]] = [mx * ext[m], my * ext[m]]
    # thumb tip placed `thumb*0.2` away from index knuckle (hand scale is 0.2)
    pts[2] = [-0.04, -0.06]
    pts[4] = [_MCP[5][0] - thumb * 0.2, _MCP[5][1]]
    c, s = math.cos(rot), math.sin(rot)
    out = []
    for px, py in pts:
        if noise and rng:
            px += rng.gauss(0, noise)
            py += rng.gauss(0, noise)
        px *= scale
        py *= scale
        out.append((px * c - py * s + x, px * s + py * c + y, 0.0))
    return out


@pytest.fixture
def hand():
    return make_hand


# ---------------------------------------------------------------- calibration helpers
CAL_REST = dict(index=1.4, middle=1.4, ring=1.2, pinky=1.1, thumb=1.3)
_CLICK_KEY = {"left": "index", "right": "middle"}


def user_pose(cal, now, rest=CAL_REST, depth=0.45, sympathy=0.0, period=1.0, lift=0.4):
    """
    The finger values a cooperative user would show at this moment of the guided calibration:
    resting grip normally, and during the click sections a click (lift and return) every
    `period` seconds. `sympathy` = fraction by which the *other* finger is dragged along.
    """
    pose = dict(rest)
    stage = cal.stage
    if stage in _CLICK_KEY and cal.is_recording(now):
        phase = (now - cal.record_t0) % period
        if 0.3 <= phase < 0.3 + lift:
            key = _CLICK_KEY[stage]
            other = "middle" if key == "index" else "index"
            pose[key] = rest[key] + depth
            pose[other] = rest[other] + depth * sympathy
    return pose


def drive_calibration(frames=None, fps=30, max_seconds=120, t_start=50.0, **pose_kw):
    """
    Run a Calibrator on fake time until it finishes (or max_seconds pass).
    frames(cal, t_rel, pose) -> landmarks or None; default: make_hand(**pose).
    Returns (calibrator, seconds_taken).
    """
    from MouseCalibrator import Calibrator
    cal = Calibrator()
    t = t_start
    cal.start(t)
    while True:
        pose = user_pose(cal, t, **pose_kw)
        lm = frames(cal, t - t_start, pose) if frames else make_hand(**pose)
        if cal.update(lm, t):
            break
        t += 1 / fps
        if t - t_start > max_seconds:
            break
    return cal, t - t_start
