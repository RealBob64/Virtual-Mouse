"""A messy, human-like source of hand frames (not a perfect robot): tracking noise and glitches,
a wandering grip, clicks of uneven size and timing, fingers that drag each other along,
and the occasional lost frame. Used to check calibration/recognition the way a person
would actually exercise them."""
import math
import random

from conftest import make_hand

REST = dict(index=1.4, middle=1.4, ring=1.2, pinky=1.1, thumb=1.3)


class Human:
    def __init__(self, seed=0, push=0.0, noise=0.04, glitch=0.02, drop=0.04, amp=(0.25, 0.55),
                 coupling=(0.3, 0.8), drag=(0.15, 0.4), wander=0.03, rest=REST,
                 slip=0.08):
        self.r = random.Random(seed)
        self.noise, self.glitch, self.drop = noise, glitch, drop
        self.amp, self.coupling, self.drag = amp, coupling, drag
        self.rest = dict(rest)
        self.wander = wander
        self.slip = slip
        self.push = push          # how far the whole hand jolts (camera widths) when clicking
        self.pushes = []
        self.offset = {k: 0.0 for k in rest}
        self.regrip()
        self.pos = [0.5, 0.6]
        self.tremor = [0.0, 0.0]
        self.presses = []          # [(start, dur, amp, finger)]
        self.last_stage = None
        self._now = 0.0
        self.t_stage = 0.0

    def regrip(self):
        """Settling back into the grip never lands on exactly the same pose."""
        for k in self.offset:
            self.offset[k] = self.r.uniform(-self.slip, self.slip)

    def _plan(self, stage, t_rec):
        """Schedule a sloppy run of clicks for this section, starting around t_rec."""
        finger = "index" if stage == "left" else "middle"
        t = t_rec + self.r.uniform(0.3, 1.8)
        self.presses = []
        for _ in range(self.r.randint(5, 8)):
            dur = self.r.uniform(0.25, 0.9)
            amp = self.r.uniform(*self.amp)
            self.presses.append((t, dur, amp, finger))
            t += dur + self.r.uniform(0.5, 1.5)

    def frame(self, cal, now):
        """Landmarks (or None) for this instant, given the Calibrator being driven."""
        stage = cal.stage
        key = (stage, cal.stage_t0)          # a retried section starts a new attempt
        if key != self.last_stage:
            self.last_stage = key
            self.regrip()
            if stage in ("left", "right"):
                self._plan(stage, now + cal._prep())
        pose = {k: self.rest[k] + self.offset[k] + self.wander * math.sin(now * 0.7 + i)
                for i, k in enumerate(self.rest)}
        self.pose_press(pose, now)
        self._now = now
        return self.render(pose)

    def pose_press(self, pose, now):
        for start, dur, amp, finger in self.presses:
            if start <= now <= start + dur:
                ph = (now - start) / dur
                shape = math.sin(math.pi * ph) ** 0.6        # quick up, hold, quick down
                other = "middle" if finger == "index" else "index"
                c = self.r.uniform(*self.coupling) if ph < 0.05 else getattr(self, "_c", 0.5)
                self._c = c
                pose[finger] += amp * shape
                pose[other] += amp * c * shape
                d = self.r.uniform(*self.drag) if ph < 0.05 else getattr(self, "_d", 0.3)
                self._d = d
                for k in ("ring", "pinky", "thumb"):
                    pose[k] += amp * d * shape

    def plan_pushes(self):
        """People move the whole hand a little as they click: it starts just before the
        finger is seen moving and carries on through the press."""
        self.pushes = []
        for start, dur, _, _ in self.presses:
            ang = self.r.uniform(0, 2 * math.pi)
            mag = self.push * self.r.uniform(0.5, 1.0)
            self.pushes.append((start - self.r.uniform(0.1, 0.3), start + dur + 0.1,
                                mag * math.cos(ang), mag * math.sin(ang)))

    def palm_push(self, now):
        dx = dy = 0.0
        for t0, t1, px, py in self.pushes:
            if t0 <= now <= t1 + 0.3:
                k = min(1.0, (now - t0) / max(t1 - t0, 1e-3))
                k = k * k * (3 - 2 * k)                       # ease in
                if now > t1:
                    k *= max(0.0, 1 - (now - t1) / 0.3)       # then back off
                dx += px * k
                dy += py * k
        return dx, dy

    def render(self, pose):
        if self.r.random() < self.drop:
            return None
        p = {k: v + self.r.gauss(0, self.noise) for k, v in pose.items()}
        if self.r.random() < self.glitch:
            k = self.r.choice(list(p))
            p[k] += self.r.choice((-1, 1)) * self.r.uniform(0.3, 0.7)
        # slow tremor (mean-reverting) plus a little tracking jitter on the palm position
        self.tremor[0] += 0.1 * (-self.tremor[0]) + self.r.gauss(0, 0.0004)
        self.tremor[1] += 0.1 * (-self.tremor[1]) + self.r.gauss(0, 0.0004)
        px, py = self.palm_push(self._now) if self.pushes else (0.0, 0.0)
        return make_hand(**p, x=self.pos[0] + self.tremor[0] + px + self.r.gauss(0, 0.0004),
                         y=self.pos[1] + self.tremor[1] + py + self.r.gauss(0, 0.0004))


def calibrate(human, fps=30, max_seconds=180, t0=50.0):
    """Run the guided calibration with this human. Returns (calibrator, seconds)."""
    from MouseCalibrator import Calibrator
    cal = Calibrator()
    t = t0
    cal.start(t)
    while not cal.update(human.frame(cal, t), t):
        t += 1 / fps
        if t - t0 > max_seconds:
            break
    return cal, t - t0


def live_session(human, recognizer, clicks, clock, fps=30, idle_tail=2.0):
    """
    Feed a calibrated recognizer a messy live session. `clicks` = [(finger, amp)] performed
    one after another at human pace. Returns (events, expected) where events is the list of
    gestures that would act (LEFT_DOWN/RIGHT_DOWN/SCROLL) and expected the intended order.
    """
    t = clock()
    plan, t_plan = [], t + 1.5
    for finger, amp in clicks:
        dur = human.r.uniform(0.25, 0.8)
        plan.append((t_plan, dur, amp, finger))
        t_plan += dur + human.r.uniform(0.8, 1.6)
    human.presses = plan
    human.plan_pushes()
    end = t_plan + idle_tail
    events = []
    while clock() < end:
        clock.tick(1 / fps)
        pose = {k: human.rest[k] + human.offset[k]
                + human.wander * math.sin(clock() * 0.7 + i)
                for i, k in enumerate(human.rest)}
        human.pose_press(pose, clock())
        human._now = clock()
        lm = human.render(pose)
        g = recognizer.get_gesture(lm) if lm is not None else (recognizer.no_hand(clock()) and "NONE")
        if g in ("LEFT_DOWN", "RIGHT_DOWN", "SCROLL"):
            events.append((clock(), g))
    expected = [(a, a + d, "LEFT_DOWN" if f == "index" else "RIGHT_DOWN") for a, d, _, f in plan]
    return events, expected


def score(events, expected, grace=1.2):
    """Per intended click: hit / wrong finger / missed; and clicks fired when none was intended."""
    hit = wrong = missed = 0
    used = set()
    for start, end, want in expected:
        inside = [i for i, (t, g) in enumerate(events) if start - 0.1 <= t <= end + grace]
        used.update(inside)
        if not inside:
            missed += 1
        elif events[inside[0]][1] == want and len(inside) == 1:
            hit += 1
        elif events[inside[0]][1] == want:
            hit += 1                                     # right click, plus a stray one
        else:
            wrong += 1
    extra = len(events) - len(used)
    return dict(hit=hit, wrong=wrong, missed=missed, extra=extra, total=len(expected))


def click_accuracy(clock, pag, push=0.02, seeds=range(8), mode="relative", clicks=8, sens=8, **human_kw):
    """
    End to end (calibration -> recognizer -> controller): a person aims the cursor, stays
    still, then clicks while the whole hand jolts a bit (`push` camera widths). Returns
    (errors_in_px, missed) where each error is the distance between the spot aimed at and
    where the click really landed.
    """
    import MouseController as C
    import MouseRecognizer as R
    errs, missed = [], 0
    for s in seeds:
        h = Human(seed=s, push=push, **human_kw)
        cal, _ = calibrate(h)
        rec = R.Recognizer()
        rec.set_calibration(cal.calibration)
        rec.cam_aspect = 4 / 3
        ctl = C.Controller(mode=mode)
        ctl.cam_aspect = 4 / 3
        ctl.set_center(cal.calibration.center)
        ctl.set_sensitivity(sens)
        pag.calls.clear()
        pag.cursor = (960, 540)
        rng = random.Random(s)
        t = clock()
        tp, plan = t + 1.5, []
        for _ in range(clicks):
            f = rng.choice(["index", "middle"])
            d = h.r.uniform(0.25, 0.8)
            plan.append((tp, d, rng.uniform(0.3, 0.6), f))
            tp += d + h.r.uniform(1.0, 1.8)
        h.presses = plan
        h.plan_pushes()
        trace, hits = [], []
        while clock() < tp + 1:
            clock.tick(1 / 30)
            pose = {k: h.rest[k] + h.offset[k] + h.wander * math.sin(clock() * 0.7 + i)
                    for i, k in enumerate(h.rest)}
            h.pose_press(pose, clock())
            h._now = clock()
            lm = h.render(pose)
            if lm is None:
                if rec.no_hand(clock()):
                    ctl.reset()
                continue
            g = rec.get_gesture(lm)
            n = len(pag.calls)
            ctl.handle(g, lm, rec.scroll_delta, anchor=rec.click_anchor)
            trace.append((clock(), pag.cursor))
            hits += [(clock(), pag.cursor) for c in pag.calls[n:] if c[0] == "click"]
        for start, d, _, _ in plan:
            before = [c for tt, c in trace if tt <= start - 0.5]
            got = [c for tt, c in hits if start - 0.2 <= tt <= start + d + 1.2]
            if not got:
                missed += 1
            elif before:
                errs.append(math.hypot(got[0][0] - before[-1][0], got[0][1] - before[-1][1]))
    return sorted(errs), missed
