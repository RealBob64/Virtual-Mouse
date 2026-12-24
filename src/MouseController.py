import math
import time
from collections import deque

import pyautogui

from MouseRecognizer import palm_center

pyautogui.PAUSE = 0          # default 0.1s delay after every call made the cursor laggy
pyautogui.FAILSAFE = False   # we clamp to the screen ourselves


class _OneEuro:
    """1-Euro filter: heavy smoothing when slow (kills jitter), light when fast (low lag)."""

    def __init__(self, min_cutoff=1.5, beta=8.0, d_cutoff=1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.reset()

    def reset(self):
        self.x = None
        self.dx = 0.0
        self.t = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, t):
        if self.x is None or t - self.t > 0.4:
            self.x, self.dx, self.t = x, 0.0, t
            return x
        dt = max(t - self.t, 1e-3)
        dx = (x - self.x) / dt
        self.dx += self._alpha(self.d_cutoff, dt) * (dx - self.dx)
        cutoff = self.min_cutoff + self.beta * abs(self.dx)
        self.x += self._alpha(cutoff, dt) * (x - self.x)
        self.t = t
        return self.x


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Controller:
    """
    Turns hand motion into cursor motion.

    mode="relative" (default) works like a real mouse: only the *change* in hand position
    moves the cursor, so a small movement can cross the whole screen, a quick flick goes
    farther than a slow drift (pointer acceleration), and when the hand leaves the mouse
    grip the cursor stays put - like lifting a mouse to put it back down.

    mode="absolute": the hand's place in the camera picture is the cursor's place on screen.
    """
    DEADZONE_PX = 3          # absolute mode: ignore sub-3px jitter
    REWIND_MAX = 0.6         # how far back (s) a click may look for the spot the user aimed at
    DWELL_SECONDS = 0.15     # holding still this long counts as 'aiming at it'
    DWELL_RADIUS = 10        # px: how still the cursor must be during that time
    HISTORY_SECONDS = 2.0    # how far back cursor positions are remembered (for click rewind)

    # relative mode (distances are in "camera widths", i.e. 1.0 = the whole picture's width)
    GAIN_MIN, GAIN_MAX = 1.2, 8.0   # screen widths of cursor travel per camera width of hand
                                    # travel, at sensitivity 1 and 10, for a slow movement
    ACCEL_MAX = 2.0                 # fast movements are up to (1 + this) times as strong
    ACCEL_KNEE = 0.5                # hand speed (camera widths / s) at which half of it applies
    SPEED_SMOOTH = 0.5              # EMA applied to the measured hand speed
    MIN_MOVE = 0.0005               # hand displacement below this is noise; it accumulates
                                    # until it exceeds it, so slow drifts still register

    def __init__(self, mode="relative"):
        self.mode = mode if mode in ("relative", "absolute") else "relative"
        self.fx = _OneEuro()                       # absolute mode filters (screen units)
        self.fy = _OneEuro()
        self.rx = _OneEuro(min_cutoff=1.2, beta=13.0)   # relative mode filters (camera units)
        self.ry = _OneEuro(min_cutoff=1.2, beta=13.0)
        self.center = (0.5, 0.5)
        self.span = 0.6          # absolute mode: fraction of camera width covering the screen
        self.gain = self._gain_for(5)
        self.cam_aspect = 4 / 3  # camera width / height
        self.last_sent = None
        self.scroll_accum = 0.0
        self.history = deque()   # (time, x, y) of recent cursor targets
        self._declutch()

    # ---- configuration ----
    def set_center(self, center):
        """Palm position from calibration = middle of the screen (absolute mode)."""
        self.center = center

    @classmethod
    def _gain_for(cls, value):
        v = _clamp(value, 1, 10)
        return cls.GAIN_MIN + (cls.GAIN_MAX - cls.GAIN_MIN) * (v - 1) / 9.0

    def set_sensitivity(self, value):
        """value 1..10 -> smaller hand movement needed for higher values."""
        self.span = 0.9 - 0.06 * value
        self.gain = self._gain_for(value)

    def set_mode(self, mode):
        if mode in ("relative", "absolute") and mode != self.mode:
            self.mode = mode
            self.reset()

    def _declutch(self):
        """Forget where the hand was: the next movement starts from the cursor's position."""
        self.rx.reset()
        self.ry.reset()
        self.prev = None         # filtered palm position at the last applied movement
        self.prev_t = None
        self.speed = 0.0
        self.pos = None          # cursor position in pixels (relative mode)

    def reset(self):
        self.fx.reset()
        self.fy.reset()
        self.last_sent = None
        self.scroll_accum = 0.0
        self.history.clear()
        self._declutch()

    # ---- absolute mapping ----
    def map_normalized(self, point):
        """Camera-space point -> 0..1 position on the screen."""
        sw, sh = pyautogui.size()
        span_x = self.span
        span_y = min(1.0, self.span * (sh / sw) * self.cam_aspect)

        # keep the active window inside the camera frame so every edge is reachable
        cx = min(max(self.center[0], span_x / 2), 1 - span_x / 2)
        cy = min(max(self.center[1], span_y / 2), 1 - span_y / 2)

        nx = (point[0] - (cx - span_x / 2)) / span_x
        ny = (point[1] - (cy - span_y / 2)) / span_y
        return min(max(nx, 0.0), 1.0), min(max(ny, 0.0), 1.0)

    def map_to_screen(self, point):
        sw, sh = pyautogui.size()
        nx, ny = self.map_normalized(point)
        return nx * (sw - 1), ny * (sh - 1)

    def move(self, landmarks):
        if self.mode == "relative":
            self._move_relative(landmarks)
        else:
            self._move_absolute(landmarks)

    def _move_absolute(self, landmarks):
        now = time.monotonic()
        nx, ny = self.map_normalized(palm_center(landmarks))
        # filter in normalized units (the filter's parameters are tuned for 0..1 coordinates)
        nx = self.fx(nx, now)
        ny = self.fy(ny, now)
        sw, sh = pyautogui.size()
        x = min(max(nx, 0.0), 1.0) * (sw - 1)
        y = min(max(ny, 0.0), 1.0) * (sh - 1)
        self._remember(now, x, y)
        if (self.last_sent is not None
                and abs(x - self.last_sent[0]) < self.DEADZONE_PX
                and abs(y - self.last_sent[1]) < self.DEADZONE_PX):
            return
        self.last_sent = (x, y)
        pyautogui.moveTo(int(x), int(y))

    # ---- relative (mouse-like) movement ----
    @staticmethod
    def _cursor_position():
        """Where the cursor really is right now (the user may also use a real mouse)."""
        try:
            p = pyautogui.position()
            return float(p[0]), float(p[1])
        except Exception:
            return None

    def _move_relative(self, landmarks):
        now = time.monotonic()
        sw, sh = pyautogui.size()
        px, py = palm_center(landmarks)
        fx = self.rx(px, now)
        fy = self.ry(py, now)

        if self.prev is None:                       # (re)start: anchor here, cursor stays put
            self.prev, self.prev_t, self.speed = (fx, fy), now, 0.0
            start = self._cursor_position() or self.last_sent or ((sw - 1) / 2, (sh - 1) / 2)
            self.pos = start
            self._remember(now, *self.pos)
            return

        # hand displacement in camera widths (y converted so both axes use the same unit)
        dx = fx - self.prev[0]
        dy = (fy - self.prev[1]) / self.cam_aspect
        dist = math.hypot(dx, dy)
        if dist < self.MIN_MOVE:                    # noise: keep the anchor so drift adds up
            self._remember(now, *self.pos)
            return

        dt = max(now - self.prev_t, 1e-3)
        self.speed += self.SPEED_SMOOTH * (dist / dt - self.speed)
        accel = 1.0 + self.ACCEL_MAX * self.speed / (self.speed + self.ACCEL_KNEE)
        scale = sw * self.gain * accel              # pixels per camera width of hand travel

        x = _clamp(self.pos[0] + dx * scale, 0, sw - 1)
        y = _clamp(self.pos[1] + dy * scale, 0, sh - 1)
        self.pos = (x, y)
        self.prev, self.prev_t = (fx, fy), now
        self._remember(now, x, y)
        if (self.last_sent is None or int(x) != int(self.last_sent[0])
                or int(y) != int(self.last_sent[1])):
            self.last_sent = (x, y)
            pyautogui.moveTo(int(x), int(y))

    # ---- click accuracy ----
    def _remember(self, t, x, y):
        self.history.append((t, x, y))
        while self.history and t - self.history[0][0] > self.HISTORY_SECONDS:
            self.history.popleft()

    def _rewind(self, anchor):
        """
        Starting to click moves the palm a little before the finger is recognised, so the
        cursor has already drifted by the time the click fires. Put it back where it was
        just before the finger began to move.
        """
        if anchor is None:
            return
        hist = list(self.history)
        idx = None
        for i, (t, _, _) in enumerate(hist):
            if t <= anchor:
                idx = i
            else:
                break
        if idx is None:
            return
        target = (hist[idx][1], hist[idx][2])
        # The hand usually starts to drift a moment *before* the finger visibly moves. Look back
        # for the place where the cursor was last holding still (the spot the user aimed at).
        for j in range(idx, -1, -1):
            tj = hist[j][0]
            if anchor - tj > self.REWIND_MAX:
                break
            win = [h for h in hist[:j + 1] if tj - h[0] <= self.DWELL_SECONDS]
            if len(win) < 3 or tj - win[0][0] < 0.6 * self.DWELL_SECONDS:
                continue
            cx = sum(h[1] for h in win) / len(win)
            cy = sum(h[2] for h in win) / len(win)
            if max(math.hypot(h[1] - cx, h[2] - cy) for h in win) <= self.DWELL_RADIUS:
                target = (cx, cy)
                break
        if (self.last_sent is None or abs(target[0] - self.last_sent[0]) >= 1
                or abs(target[1] - self.last_sent[1]) >= 1):
            pyautogui.moveTo(int(target[0]), int(target[1]))
            self.last_sent = target

    def handle(self, gesture, landmarks, scroll_delta=0.0, anchor=None):
        if gesture == "MOVE":
            self.move(landmarks)
        else:
            self._declutch()     # hand left the mouse grip / is clicking: the "mouse" is lifted
            if gesture == "LEFT_DOWN":
                self._rewind(anchor)
                pyautogui.click(button="left")
            elif gesture == "RIGHT_DOWN":
                self._rewind(anchor)
                pyautogui.click(button="right")
            elif gesture == "SCROLL":
                self.scroll_accum += scroll_delta
                amount = int(self.scroll_accum)
                if amount:
                    self.scroll_accum -= amount
                    pyautogui.scroll(amount)
        if gesture != "SCROLL":
            self.scroll_accum = 0.0
