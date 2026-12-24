import math
import time

# Landmark indices (MediaPipe hands): finger -> (tip, mcp)
FINGERS = {
    "index": (8, 5),
    "middle": (12, 9),
    "ring": (16, 13),
    "pinky": (20, 17),
}
CLICK_FINGERS = ("index", "middle")
GATE_FINGERS = ("ring", "pinky", "thumb")

# Bump this whenever the meaning of the features changes, so old saved calibrations
# are thrown away instead of being compared against features computed a different way.
CALIBRATION_VERSION = 4


DEFAULT_DOMINANCE = 0.55   # how much the *other* click finger may move along with the clicking one


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _dist(lm, a, b, aspect=1.0):
    """
    3D distance between two landmarks, in units of image *width*.
    - y is divided by `aspect` (width/height): MediaPipe normalises x by width and y by
      height, so on a 640x480 camera one unit of y is physically longer than one of x.
    - z is included so that tilting the hand toward/away from the camera (which squashes
      the 2D picture of a finger) doesn't look like the finger moved.
    """
    dx = lm[a][0] - lm[b][0]
    dy = (lm[a][1] - lm[b][1]) / aspect
    dz = lm[a][2] - lm[b][2]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def hand_scale(lm, aspect=1.0):
    return _dist(lm, 0, 9, aspect)


def palm_center(lm):
    """Stable point on the palm (wrist + knuckles); barely moves when fingers move."""
    pts = (0, 5, 9, 13, 17)
    return (sum(lm[i][0] for i in pts) / len(pts),
            sum(lm[i][1] for i in pts) / len(pts))


def extract_features(lm, aspect=1.0):
    """
    Rotation- and scale-invariant description of the hand pose.
    Each finger: distance(tip, wrist) / distance(knuckle, wrist) -> "extension".
    Thumb: distance(thumb tip, index knuckle) / hand scale.
    Spread: how far apart the index and middle fingertips are, relative to how far apart
            their knuckles are (about 1 when the two fingers are held together).
    Returns None if the hand is degenerate.
    """
    scale = hand_scale(lm, aspect)
    if scale < 1e-4:
        return None
    feats = {}
    for name, (tip, mcp) in FINGERS.items():
        feats[name] = _dist(lm, 0, tip, aspect) / max(_dist(lm, 0, mcp, aspect), 1e-4)
    feats["thumb"] = _dist(lm, 4, 5, aspect) / scale
    feats["spread"] = _dist(lm, 8, 12, aspect) / max(_dist(lm, 5, 9, aspect), 1e-4)
    return feats


class Calibration:
    """The user's personal 'resting on a mouse' pose plus tolerances derived from it."""

    # Tolerances. Real hands wobble, so thresholds are never allowed below these floors.
    HI_MIN_DEMO = 0.12                   # lowest threshold when the user showed small clicks
    HI_MIN, HI_MAX = 0.18, 0.55          # how far an index/middle finger must move to count
    TOL_RING_PINKY = (0.50, 0.90)        # how far ring/pinky may stray from the grip
    TOL_THUMB = (0.65, 1.00)
    TOL_CLICK_MAX = 1.3                  # cap on the looser tolerance used *while clicking*

    def __init__(self, base, std, center, press=None, coupling=None, sympathy=None):
        """
        base/std : the user's resting mouse grip (median and robust spread of each feature)
        center   : palm position during the grip
        press    : (optional) how far each click finger moved when the user demonstrated a
                   click, e.g. {"index": 0.6, "middle": 0.5}. Sets the click thresholds.
        coupling : (optional) how much the *other* click finger moved along with it, as a
                   fraction, e.g. {"index": 0.3, "middle": 0.5}. Sets how strictly the two
                   fingers must be told apart.
        """
        self.base = dict(base)
        self.std = dict(std)
        self.center = center  # palm position (normalized) during calibration
        self.press = dict(press or {})
        self.coupling = dict(coupling or {})
        self.sympathy = dict(sympathy or {})

        # index/middle: deviation needed to count as "lifted/pressed", with hysteresis.
        # Never below the floor, never below what this hand's wobble allows, and a fraction
        # of the user's own demonstrated click so big clickers aren't triggered by small drift.
        self.hi = {}
        self.lo = {}
        for n in CLICK_FINGERS:
            hi = max(self.HI_MIN, 3.5 * std[n], 0.4 * self.press.get(n, 0.0))
            if n in self.press:
                # the user's own demonstrated click must clear the threshold with room to spare
                hi = min(hi, max(self.HI_MIN_DEMO, 0.7 * self.press[n]))
            self.hi[n] = min(self.HI_MAX, hi)
            self.lo[n] = 0.5 * self.hi[n]

        # other fingers: how far they may stray from the user's grip and still be "mouse hold"
        self.tol = {
            "ring": min(self.TOL_RING_PINKY[1], max(self.TOL_RING_PINKY[0], 6.0 * std["ring"])),
            "pinky": min(self.TOL_RING_PINKY[1], max(self.TOL_RING_PINKY[0], 6.0 * std["pinky"])),
            "thumb": min(self.TOL_THUMB[1], max(self.TOL_THUMB[0], 6.0 * std["thumb"])),
        }

        # While a finger is clicking, ring/pinky/thumb are dragged along. Allow what this user
        # showed (plus a margin); without a demonstration just be 1.5x more lenient.
        drift = max(self.sympathy.values()) if self.sympathy else None
        self.tol_click = {}
        for n, t in self.tol.items():
            if drift is None:
                wide = 1.5 * t
            else:
                wide = 1.5 * drift + 0.15
            self.tol_click[n] = min(self.TOL_CLICK_MAX, max(t, wide))

        # per finger: the other finger may reach this fraction of its own (threshold-relative)
        # movement and the gesture still counts as a click of this finger. Learned from how
        # much this user's fingers drag each other along.
        self.dominance = {}
        for n in CLICK_FINGERS:
            other = "middle" if n == "index" else "index"
            c = self.coupling.get(n)
            if c is None:
                self.dominance[n] = DEFAULT_DOMINANCE
            else:
                in_thresholds = c * self.hi[n] / self.hi[other]
                self.dominance[n] = _clamp(1.25 * in_thresholds + 0.12, 0.55, 0.92)

        # two-finger scroll: the fingertips must stay "together" (not spread into a V).
        # Allowed spread = what the user showed at rest, plus a generous margin.
        self.spread_max = None
        if "spread" in self.base:
            self.spread_max = 1.35 * self.base["spread"] + 0.25 + 3.0 * std.get("spread", 0.0)


class _FingerState:
    def __init__(self):
        self.reset()

    def reset(self):
        self.active = False
        self.enter = 0
        self.exit = 0
        self.over = 0        # frames the deviation exceeded the threshold in this press
        self.t_start = 0.0


class Recognizer:
    # tunables
    SCROLL_ENABLED = False  # scroll gesture is switched off for now (flip to True to bring it back)
    SMOOTH = 0.5            # EMA factor on features (lower = smoother)
    CONFIRM_FRAMES = 3      # frames a change must persist (debounce)
    SCROLL_FRAMES = 8       # frames both fingers must be lifted together to start scrolling
    MIN_OVER_FRAMES = 4     # a real press stays past the threshold this many frames
    CLICK_MIN = 0.10        # s (rejects 1-2 frame tracker glitches)
    CLICK_MAX = 1.5         # s (longer = treated as a cancelled press)
    FREEZE_AFTER = 0.25     # s cursor stays frozen after a finger action
    CLICK_COOLDOWN = 0.35   # s
    SETTLE_FRAMES = 12      # frames of stillness before a shifted grip counts as the new rest
    SETTLE_RANGE = 0.06     # ...i.e. the click fingers moved less than this
    SETTLE_RATE = 0.08      # how fast the baseline follows a settled, shifted grip
    SETTLE_MAX = 0.8        # ...but only if it is within this fraction of the click threshold
    STUCK_SECONDS = 2.0     # a finger held lifted, motionless, this long = new resting grip
    ADAPT = 0.004           # per-frame baseline drift toward current resting pose
    SCROLL_GAIN = 1500.0
    SCROLL_DEADZONE = 0.006
    SCROLL_SMOOTH = 0.5     # EMA on the fingertip height used for scrolling

    # Telling the two fingers apart. Fingers share tendons, so lifting one drags the other
    # along a little. The finger that moved clearly more is "the" finger; the other one only
    # counts if it moved nearly as much (-> that's a two-finger gesture, not a click).
    DOMINANCE = DEFAULT_DOMINANCE   # used when the calibration didn't learn a personal value
    EPISODE_START = 0.5     # a finger moved this fraction of its threshold -> a gesture began
    EPISODE_END = 0.5       # ...and it ends once everything is back below this
    EPISODE_IDLE = 0.6      # s of no active finger after which a lingering episode is dropped
    ANCHOR_BACK = 0.10      # s before the gesture began that the click should land on
    GRIP_HYST = 1.5         # once in the mouse grip, leave it only at 1.5x the tolerance
    GRIP_GRACE = 0.25       # s: ring/pinky/thumb move *with* a click, so a gesture may start
                            # if the hand was in the grip a moment ago

    def __init__(self):
        self.calibration = None
        self.base = None
        self.scroll_delta = 0.0
        self.cam_aspect = 1.0       # camera width / height, set by the worker
        self.reset()

    # ---- setup ----
    def set_calibration(self, calibration):
        self.calibration = calibration
        self.base = dict(calibration.base) if calibration else None
        self.reset()

    @property
    def calibrated(self):
        return self.calibration is not None

    def reset(self):
        """Call when the hand disappears."""
        self.feat = None
        self.last_seen = None
        self._recent = []           # last raw feature frames (for despiking)
        self._still = []            # recent (index, middle) values, to notice a settled hand
        self.fingers = {n: _FingerState() for n in CLICK_FINGERS}
        self.both_frames = 0
        self.grip = False
        self.grip_t = float("-inf")   # last time the hand was in the mouse grip
        self.prev_rel = None
        self.last_release = 0.0
        self.last_click = 0.0
        self.scroll_delta = 0.0
        self.click_anchor = None    # time the cursor should be rewound to when a click fires
        self._clear_episode()

    def _clear_episode(self):
        self.ep_t0 = None           # when the finger gesture began (None = no gesture)
        self.ep_last = 0.0          # last time a finger was active
        self.ep_peak = {n: 0.0 for n in CLICK_FINGERS}   # biggest deviation / threshold
        self.ep_top = {n: [] for n in CLICK_FINGERS}     # the 3 biggest values behind ep_peak
        self.ep_dur = {n: 0.0 for n in CLICK_FINGERS}    # longest time each finger was active
        self.ep_over = {n: 0 for n in CLICK_FINGERS}
        self.ep_pending = False     # a finger was released and the click is not decided yet
        self.episode_scroll = False
        self.episode_both = False   # both fingers were lifted at some point
        self.both_frames = 0

    # ---- helpers ----
    HAND_GRACE = 0.25       # s: a hand missing for less than this (a dropped frame) is ignored

    def no_hand(self, now):
        """The tracker saw no hand this frame. Only a real absence resets everything; one or
        two dropped frames in the middle of a click must not cancel it. Returns True if reset."""
        if self.last_seen is not None and now - self.last_seen <= self.HAND_GRACE:
            return False
        self.reset()
        return True

    def _settled(self):
        """The click fingers have been (nearly) motionless for the last ~0.4 s."""
        h = self._still
        if len(h) < self.SETTLE_FRAMES:
            return False
        return all(max(v[i] for v in h) - min(v[i] for v in h) < self.SETTLE_RANGE
                   for i in (0, 1))

    def _despike(self, feats):
        """Median of the last 3 frames: one wild tracking frame is thrown away."""
        self._recent = (self._recent + [feats])[-3:]
        if len(self._recent) < 3:
            return feats
        return {k: sorted(r[k] for r in self._recent)[1] for k in feats}

    def _clicking(self, now):
        """A click finger is (or just was) moving."""
        return self.ep_t0 is not None or (self.ep_last > 0 and now - self.ep_last <= 0.5)

    def _update_grip(self, f, cal, now):
        """Is the hand still in the user's mouse grip? (with hysteresis against flicker)"""
        k = self.GRIP_HYST if self.grip else 1.0
        # during a click the other fingers are dragged along, so use the looser tolerance
        tol = cal.tol_click if self._clicking(now) else cal.tol
        self.grip = all(abs(f[n] - self.base[n]) <= k * tol[n] for n in GATE_FINGERS)
        return self.grip

    def _decide_click(self, now):
        """Called once when the fingers are back at rest. Returns 'index', 'middle' or None."""
        if self.episode_scroll:
            return None
        dom = max(CLICK_FINGERS, key=lambda n: self.ep_peak[n])
        other = "middle" if dom == "index" else "index"
        if self.ep_peak[dom] < 1.0:
            return None
        if self.ep_peak[other] > self.calibration.dominance[dom] * self.ep_peak[dom]:
            return None            # both fingers moved about equally: not a click
        if self.ep_over[dom] < self.MIN_OVER_FRAMES:
            return None
        if not (self.CLICK_MIN <= self.ep_dur[dom] <= self.CLICK_MAX):
            return None
        if now - self.last_click <= self.CLICK_COOLDOWN:
            return None
        return dom

    # ---- main entry ----
    def get_gesture(self, landmarks):
        now = time.monotonic()
        self.scroll_delta = 0.0
        self.click_anchor = None
        cal = self.calibration
        if cal is None:
            return "NONE"

        self.last_seen = now
        raw = extract_features(landmarks, self.cam_aspect)
        if raw is None:
            return "NONE"
        raw = self._despike(raw)
        if self.feat is None:
            self.feat = dict(raw)
        else:
            for k, v in raw.items():
                self.feat[k] += self.SMOOTH * (v - self.feat[k])
        f = self.feat
        self._still = (self._still + [(f["index"], f["middle"])])[-self.SETTLE_FRAMES:]

        grip_ok = self._update_grip(f, cal, now)
        if grip_ok:
            self.grip_t = now

        # how far each click finger is from rest, in units of its own threshold (1.0 = counts)
        norm = {n: abs(f[n] - self.base[n]) / cal.hi[n] for n in CLICK_FINGERS}
        motion = max(norm.values())

        # a new finger gesture may only *start* while the hand is in the mouse grip
        # (so tilting/rotating the hand or an open hand can't fake a click or scroll)
        can_start = (grip_ok or self.ep_t0 is not None
                     or now - self.grip_t <= self.GRIP_GRACE)
        if self.ep_t0 is None and can_start and motion >= self.EPISODE_START:
            self.ep_t0 = now
        if self.ep_t0 is not None:
            for n in CLICK_FINGERS:
                # robust peak: mean of the 3 biggest values, so one wild frame can't fake a
                # big movement (or hide behind a small one)
                top = sorted(self.ep_top[n] + [norm[n]], reverse=True)[:3]
                self.ep_top[n] = top
                self.ep_peak[n] = sum(top) / len(top)

        # --- per-finger debounced state with hysteresis ---
        released = []
        for name in CLICK_FINGERS:
            st = self.fingers[name]
            d = abs(f[name] - self.base[name])
            d_start = d if can_start else 0.0
            if d_start > cal.hi[name]:
                st.over += 1
            elif not st.active:
                st.over = 0
            if st.active:
                if d < cal.lo[name]:
                    st.exit += 1
                    if st.exit >= self.CONFIRM_FRAMES:
                        st.active = False
                        st.exit = 0
                        released.append((name, now - st.t_start, st.over))
                        st.over = 0
                else:
                    st.exit = 0
            else:
                if d_start > cal.hi[name]:
                    st.enter += 1
                    if st.enter >= self.CONFIRM_FRAMES:
                        st.active = True
                        st.t_start = now
                        st.enter = 0
                        st.exit = 0
                else:
                    st.enter = 0

        # A finger that stays "lifted" and perfectly still for a couple of seconds isn't clicking:
        # the hand has simply settled into a slightly different grip. Take that as the new rest
        # instead of freezing the cursor forever.
        if any(self.fingers[n].active and now - self.fingers[n].t_start > self.STUCK_SECONDS
               for n in CLICK_FINGERS) and self._settled():
            for k in self.base:
                self.base[k] = f[k]
            self.fingers = {n: _FingerState() for n in CLICK_FINGERS}
            self._clear_episode()
            self.last_release = now

        idx = self.fingers["index"].active
        mid = self.fingers["middle"].active
        if idx or mid:
            self.ep_last = now

        for name, dur, over in released:
            self.last_release = now
            self.ep_dur[name] = max(self.ep_dur[name], dur)
            self.ep_over[name] = max(self.ep_over[name], over)
            self.ep_pending = True

        # --- two fingers lifted *together* -> arm scrolling ---
        if idx and mid:
            self.episode_both = True
            lo_pk, hi_pk = sorted(self.ep_peak.values())
            balanced = lo_pk >= min(cal.dominance.values()) * hi_pk
            together = cal.spread_max is None or f["spread"] <= cal.spread_max
            if balanced and together:
                self.both_frames += 1
            else:
                self.both_frames = max(0, self.both_frames - 1)   # tolerate a flicker
            if self.SCROLL_ENABLED and self.both_frames >= self.SCROLL_FRAMES:
                self.episode_scroll = True
        else:
            self.both_frames = 0

        # --- clicks are decided once the fingers are back at rest ---
        click = None
        if not idx and not mid:
            if self.ep_pending:
                finger = self._decide_click(now)
                if finger:
                    click = "LEFT_DOWN" if finger == "index" else "RIGHT_DOWN"
                    self.last_click = now
                    self.click_anchor = (self.ep_t0 or now) - self.ANCHOR_BACK
                self.ep_pending = False
            if motion < self.EPISODE_END or now - self.ep_last > self.EPISODE_IDLE:
                self._clear_episode()

        if click:
            return click

        # --- scrolling ---
        if self.episode_scroll and idx and mid:
            scale = hand_scale(landmarks, self.cam_aspect)
            _, py = palm_center(landmarks)
            rel = (((landmarks[8][1] + landmarks[12][1]) / 2 - py) / self.cam_aspect) / scale
            if self.prev_rel is None:
                self.prev_rel = rel
            else:
                smoothed = self.prev_rel + self.SCROLL_SMOOTH * (rel - self.prev_rel)
                dy = smoothed - self.prev_rel
                if abs(dy) > self.SCROLL_DEADZONE:
                    self.scroll_delta = -dy * self.SCROLL_GAIN
                self.prev_rel = smoothed
            return "SCROLL"
        self.prev_rel = None

        # --- finger lifted: cursor frozen so it doesn't drift while clicking ---
        if idx and mid:
            pk_i, pk_m = self.ep_peak["index"], self.ep_peak["middle"]
            if pk_m <= cal.dominance["index"] * pk_i:
                return "LEFT_UP"
            if pk_i <= cal.dominance["middle"] * pk_m:
                return "RIGHT_UP"
            return "NONE"
        if idx:
            return "LEFT_UP"
        if mid:
            return "RIGHT_UP"
        if now - self.last_release < self.FREEZE_AFTER:
            return "NONE"

        # --- at rest: is this still the user's mouse grip? ---
        if not grip_ok:
            return "NONE"

        # follow the user's natural drift in grip: slowly when close to the baseline, and
        # faster when the hand has settled somewhere a little different (re-gripped)
        rate = 0.0
        if all(abs(f[n] - self.base[n]) < 0.5 * cal.lo[n] for n in CLICK_FINGERS):
            rate = self.ADAPT
        elif self._settled() and all(abs(f[n] - self.base[n]) < self.SETTLE_MAX * cal.hi[n]
                                     for n in CLICK_FINGERS):
            rate = self.SETTLE_RATE
        if rate:
            for k in self.base:
                self.base[k] += rate * (f[k] - self.base[k])

        return "MOVE"
