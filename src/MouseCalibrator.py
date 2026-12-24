import statistics

from MouseRecognizer import Calibration, extract_features, palm_center

FEATURES = ("index", "middle", "ring", "pinky", "thumb", "spread")
KEYS = ("index", "middle", "ring", "pinky", "thumb")

# which finger does which click
FINGER = {"left": "index", "right": "middle"}
OTHER = {"index": "middle", "middle": "index"}
LABEL = {"hold": "mouse grip", "left": "left click", "right": "right click"}


class Calibrator:
    """
    Guided calibration in three sections. The user shows us:
      1. hold   - how they hold the mouse (resting grip)             ~8 s
      2. left   - how they left click  (about 5 clicks, index finger) ~8 s
      3. right  - how they right click (about 5 clicks, middle finger) ~8 s

    Each section is checked on its own. If one wasn't good (hand not visible, no clicks seen,
    clicks too small, fingers not separate enough...), ONLY that section is repeated and the
    sections already done are kept. A new Calibrator (the Calibrate button) starts over.

    What the user demonstrates becomes their personal settings: the grip is the baseline, the
    click size sets how far a finger must move to count, and how much the neighbouring finger
    got dragged along sets how strictly the two fingers are told apart.
    """
    STAGES = ("hold", "left", "right")

    HOLD_PREP, HOLD_RECORD = 3.0, 5.0
    CLICK_PREP, CLICK_RECORD = 2.0, 15.0   # clicks section ends early once enough clicks are seen
    TARGET_PRESSES = 5
    MIN_PRESSES = 3

    MIN_SAMPLES = 60            # tracked frames needed for the grip section (~2 s at 30 fps)
    MAX_HOLD_STD = 0.15         # wobble of the click fingers beyond which the grip isn't "held"
    SMOOTH = 0.5                # same smoothing the live recognizer uses
    DETECT_MIN = 0.08           # smallest finger movement we look for when finding clicks
    DETECT_MAX = 0.16
    MIN_PRESS_FRAMES = 3        # a click lasts at least this many frames
    MAX_PRESS_SECONDS = 3.0     # holding longer than this isn't a click
    MIN_AMPLITUDE = 0.15        # a typical click must move the finger at least this much
    BASELINE_RATE = 0.05        # how fast the 'rest' level follows a drifting grip
    MAX_COUPLING = 0.95         # the other finger may move at most this much as the clicking one

    def __init__(self, aspect=1.0):
        self.aspect = aspect      # camera width / height; the worker keeps this up to date
        self.t0 = None
        self.stage_index = 0
        self.stage_t0 = None
        self.attempts = {s: 1 for s in self.STAGES}
        self.calibration = None
        self.error = None         # kept for older callers; sections retry instead of failing
        self.done = False
        self._notice = None

        self.hold = None          # (base, std, center) once the grip section is accepted
        self.press = {}           # finger -> typical click amplitude
        self.coupling = {}        # finger -> how much the other finger moves along (fraction)
        self.sympathy = {}        # finger -> how far ring/pinky/thumb drift while it clicks

        self._feat = None
        self._recent = []
        self._reset_stage_data()

    # ---- state ----
    @property
    def stage(self):
        return None if self.done else self.STAGES[self.stage_index]

    def _prep(self):
        return self.HOLD_PREP if self.stage == "hold" else self.CLICK_PREP

    @property
    def record_t0(self):
        """Time at which the current section starts recording (after its countdown)."""
        return None if self.stage_t0 is None else self.stage_t0 + self._prep()

    def is_recording(self, now):
        return self.stage_t0 is not None and now - self.stage_t0 >= self._prep()

    def _reset_stage_data(self):
        self.samples = []
        self.centers = []
        self.presses = []         # (peak, other_peak, drift) of every click seen
        self._seg = None          # click in progress (see _record_click)
        self._bl = None           # the grip's current 'rest' level, per finger
        self._prep_feats = []     # the grip as shown during the countdown

    def start(self, now):
        self.t0 = now
        self.stage_t0 = now

    def pop_notice(self):
        """A message about what just happened (section done / section redone), once."""
        n, self._notice = self._notice, None
        return n

    # ---- progress text ----
    def elapsed(self, now):
        return 0.0 if self.t0 is None else now - self.t0

    def progress(self, now):
        """0..1 over the whole calibration."""
        if self.done:
            return 1.0
        if self.stage_t0 is None:
            return 0.0
        e = now - self.stage_t0
        if self.stage == "hold":
            frac = e / (self.HOLD_PREP + self.HOLD_RECORD)
        else:
            frac = max(e / (self.CLICK_PREP + self.CLICK_RECORD),
                       len(self.presses) / self.TARGET_PRESSES)
        return (self.stage_index + min(1.0, max(0.0, frac))) / len(self.STAGES)

    def message(self, now):
        if self.done:
            return "Calibrated"
        step = f"Step {self.stage_index + 1}/{len(self.STAGES)}"
        retry = f" (try {self.attempts[self.stage]})" if self.attempts[self.stage] > 1 else ""
        e = self.elapsed_in_stage(now)
        left = int(self._prep() - e) + 1
        if self.stage == "hold":
            if e < self._prep():
                return (f"{step}{retry}: hold your hand as if gripping your mouse. "
                        f"Starting in {left}...")
            secs = int(self.HOLD_PREP + self.HOLD_RECORD - e) + 1
            return f"{step}{retry}: keep holding your mouse grip ({secs}s)"
        finger = "index" if self.stage == "left" else "middle"
        name = LABEL[self.stage]
        if e < self._prep():
            return (f"{step}{retry}: keep your grip, then {name} {self.TARGET_PRESSES} times "
                    f"with your {finger} finger. Starting in {left}...")
        return (f"{step}{retry}: {name} now with your {finger} finger  "
                f"{min(len(self.presses), self.TARGET_PRESSES)}/{self.TARGET_PRESSES}")

    def elapsed_in_stage(self, now):
        return 0.0 if self.stage_t0 is None else now - self.stage_t0

    def _despike(self, feats):
        """Median of the last 3 frames: a single wild tracking frame is thrown away."""
        if feats is None:
            self._recent = []
            return None
        self._recent = (self._recent + [feats])[-3:]
        if len(self._recent) < 3:
            return feats
        return {k: statistics.median(r[k] for r in self._recent) for k in feats}

    # ---- main entry ----
    def update(self, landmarks, now):
        """Feed one frame (landmarks may be None). Returns True once everything is done."""
        if self.done:
            return True
        if self.stage_t0 is None:
            self.start(now)

        feats = extract_features(landmarks, self.aspect) if landmarks is not None else None
        feats = self._despike(feats)
        if feats is None:
            self._feat = None
        elif self._feat is None:
            self._feat = dict(feats)
        else:
            for k, v in feats.items():
                self._feat[k] += self.SMOOTH * (v - self._feat[k])

        if not self.is_recording(now) and self.stage != "hold" and self._feat is not None:
            self._prep_feats = (self._prep_feats + [dict(self._feat)])[-30:]   # grip during the countdown
        if self.is_recording(now):
            if self.stage == "hold":
                self._record_hold(landmarks, feats, now)
            else:
                self._record_click(now)
        return self.done

    # ---- section 1: the grip ----
    def _record_hold(self, landmarks, feats, now):
        if feats is not None:
            self.samples.append(feats)
            self.centers.append(palm_center(landmarks))
        if now - self.record_t0 >= self.HOLD_RECORD:
            self._finish_hold(now)

    def _finish_hold(self, now):
        if len(self.samples) < self.MIN_SAMPLES:
            return self._retry(now, "I couldn't see your hand well enough. Keep it fully in "
                                    "view of the camera.")
        base, std = {}, {}
        for k in FEATURES:
            vals = [s[k] for s in self.samples]
            med = statistics.median(vals)
            mad = statistics.median(abs(v - med) for v in vals)
            base[k] = med
            std[k] = 1.4826 * mad  # robust standard deviation
        if max(std["index"], std["middle"]) > self.MAX_HOLD_STD:
            return self._retry(now, "Your hand moved too much - hold your mouse grip steady.")
        cx = statistics.median(c[0] for c in self.centers)
        cy = statistics.median(c[1] for c in self.centers)
        self.hold = (base, std, (cx, cy))
        self._next_stage(now, "Mouse grip recorded.")

    # ---- sections 2 and 3: the clicks ----
    @staticmethod
    def _drift(f, base):
        """How far the 'other' fingers (ring, pinky, thumb) strayed from the grip right now."""
        return max(abs(f[n] - base[n]) for n in ("ring", "pinky", "thumb"))

    @staticmethod
    def _robust_peak(values):
        """Peak of a noisy curve: the mean of its 3 biggest values (one glitch can't fake it)."""
        top = sorted(values, reverse=True)[:3]
        return sum(top) / len(top)

    def _record_click(self, now):
        f = self._feat
        base, std, _ = self.hold
        own = FINGER[self.stage]
        oth = OTHER[own]
        if self._bl is None:                      # the grip as it is *now* (it drifts a bit)
            pf = self._prep_feats
            if len(pf) >= 8:
                self._bl = {k: statistics.median(x[k] for x in pf) for k in KEYS}
            else:
                self._bl = {k: base[k] for k in KEYS}
        if f is not None:
            bl = self._bl
            d_own = abs(f[own] - bl[own])
            d_oth = abs(f[oth] - bl[oth])
            drift = max(abs(f[n] - bl[n]) for n in ("ring", "pinky", "thumb"))
            detect = min(self.DETECT_MAX, max(self.DETECT_MIN, 3.0 * std[own]))
            seg = self._seg
            if seg is None:
                if d_own > detect:
                    self._seg = {"t0": now, "own": [d_own], "oth": [d_oth], "drift": [drift],
                                 "low": 0}
                else:                              # at rest: follow slow changes of the grip
                    for k in KEYS:
                        bl[k] += self.BASELINE_RATE * (f[k] - bl[k])
            else:
                seg["own"].append(d_own)
                seg["oth"].append(d_oth)
                seg["drift"].append(drift)
                peak = max(seg["own"])
                # the click is over once the finger is back near rest (2 frames in a row)
                seg["low"] = seg["low"] + 1 if d_own < max(0.5 * detect, 0.4 * peak) else 0
                if seg["low"] >= 2:
                    n = len(seg["own"]) - seg["low"]
                    if n >= self.MIN_PRESS_FRAMES and now - seg["t0"] <= self.MAX_PRESS_SECONDS:
                        keep = slice(0, n)
                        self.presses.append((self._robust_peak(seg["own"][keep]),
                                             self._robust_peak(seg["oth"][keep]),
                                             self._robust_peak(seg["drift"][keep])))
                    self._seg = None
                elif now - seg["t0"] > self.MAX_PRESS_SECONDS:
                    self._seg = None               # held, not clicked: take this as the new rest
                    self._bl = {k: f[k] for k in KEYS}

        enough = len(self.presses) >= self.TARGET_PRESSES and self._seg is None
        if enough or now - self.record_t0 >= self.CLICK_RECORD:
            self._finish_click(now)

    def _finish_click(self, now):
        name = LABEL[self.stage]
        own = FINGER[self.stage]
        if len(self.presses) < self.MIN_PRESSES:
            return self._retry(now, f"I only saw {len(self.presses)} {name}s. Lift and press "
                                    f"your {own} finger clearly, at least {self.MIN_PRESSES} times.")
        median_peak = statistics.median(p[0] for p in self.presses)
        if median_peak < self.MIN_AMPLITUDE:
            return self._retry(now, f"Your {own} finger barely moved. Make the {name} "
                                    f"movement bigger.")
        good = [t for t in self.presses if t[0] >= 0.6 * median_peak]
        if len(good) < self.MIN_PRESSES:
            return self._retry(now, f"Your {name}s were uneven. Click the same way each time.")
        ratios = sorted(o / p for p, o, _ in good)
        coupling = statistics.median(ratios)
        if coupling > self.MAX_COUPLING:
            other = OTHER[own]
            return self._retry(now, f"Your {other} finger moved as much as your {own} finger. "
                                    f"Try to move only your {own} finger.")
        self.press[own] = statistics.median(p for p, _, _ in good)
        self.sympathy[own] = statistics.median(d for _, _, d in good)
        # keep the upper end of how much the other finger followed, not the middle: a person's
        # clicks vary, and the worst ones must still be recognised
        self.coupling[own] = ratios[min(len(ratios) - 1, int(0.8 * len(ratios)))]
        self._next_stage(now, f"{name.capitalize()} recorded.")

    # ---- moving between sections ----
    def _retry(self, now, reason):
        """This section wasn't good: redo it (and only it)."""
        self.attempts[self.stage] += 1
        self._notice = f"{reason} Let's redo the {LABEL[self.stage]} step."
        self._reset_stage_data()
        self.stage_t0 = now

    def _next_stage(self, now, text):
        self._notice = text
        self._reset_stage_data()
        self.stage_index += 1
        self.stage_t0 = now
        if self.stage_index >= len(self.STAGES):
            self._finish_all()

    def _finish_all(self):
        base, std, center = self.hold
        self.calibration = Calibration(base, std, center,
                                       press=self.press, coupling=self.coupling,
                                       sympathy=self.sympathy)
        self.done = True
