import random
from collections import Counter

import pytest

import MouseRecognizer as R
from MouseCalibrator import Calibrator
from conftest import make_hand, user_pose

REST = dict(index=1.4, middle=1.4, ring=1.2, pinky=1.1, thumb=1.3)
needs_scroll = pytest.mark.skipif(not R.Recognizer.SCROLL_ENABLED, reason="scroll is switched off")


class Session:
    """Drives a Recognizer with synthetic frames on a fake clock."""

    def __init__(self, clock, rest=REST, rot=0.0, scale=1.0, noise=0.0, seed=0, pos=(0.5, 0.6)):
        self.clock, self.rest, self.rot, self.scale = clock, dict(rest), rot, scale
        self.noise, self.rng, self.pos = noise, random.Random(seed), pos
        self.rec = R.Recognizer()
        self.rec.set_calibration(self.calibrate())
        self.log = []

    def frame(self, **over):
        p = dict(self.rest)
        p.update(over)
        return make_hand(**p, rot=self.rot, scale=self.scale, x=self.pos[0], y=self.pos[1],
                         noise=self.noise, rng=self.rng)

    def calibrate(self):
        cal = Calibrator()
        cal.start(self.clock())
        while not cal.update(self.frame(**user_pose(cal, self.clock(), self.rest)), self.clock()):
            self.clock.tick()
        assert cal.calibration is not None
        return cal.calibration

    def run(self, n, **over):
        out = []
        for _ in range(n):
            self.clock.tick()
            g = self.rec.get_gesture(self.frame(**over))
            out.append(g)
            self.log.append(g)
        return out

    def tap(self, finger, hold=12, depth=0.4, settle=15):
        key = {"left": "index", "right": "middle"}[finger]
        out = self.run(5)
        out += self.run(hold, **{key: self.rest[key] + depth})
        out += self.run(settle)
        return out


@pytest.fixture
def s(clock):
    return Session(clock)


# ------------------------------------------------------------ basics
def test_uncalibrated_never_acts(clock):
    r = R.Recognizer()
    assert {r.get_gesture(make_hand()) for _ in range(5)} == {"NONE"}


def test_degenerate_landmarks_are_none(s):
    assert s.rec.get_gesture([(0.5, 0.5, 0)] * 21) == "NONE"


def test_rest_pose_is_move(s):
    assert set(s.run(60)) == {"MOVE"}


# ------------------------------------------------------------ clicks
def test_left_tap_gives_exactly_one_left_click(s):
    c = Counter(s.tap("left"))
    assert c["LEFT_DOWN"] == 1 and c["RIGHT_DOWN"] == 0


def test_right_tap_gives_exactly_one_right_click(s):
    c = Counter(s.tap("right"))
    assert c["RIGHT_DOWN"] == 1 and c["LEFT_DOWN"] == 0


def test_click_fires_on_return_not_on_lift(s):
    lift = s.run(10, index=1.8)
    assert "LEFT_DOWN" not in lift and "LEFT_UP" in lift
    assert "LEFT_DOWN" in s.run(10)


def test_negative_direction_press_also_clicks(s):
    """Finger *curling* below its rest extension (pressing a button) must work too."""
    s.run(5)
    s.run(10, index=1.0)
    assert "LEFT_DOWN" in s.run(10)


def test_cursor_frozen_while_finger_lifted_and_just_after(s):
    s.run(5)
    during = s.run(10, index=1.8)
    assert "MOVE" not in during[3:]
    after = s.run(3)
    assert "MOVE" not in after


def test_cursor_resumes_after_click(s):
    s.tap("left")
    assert s.run(20)[-1] == "MOVE"


def test_single_frame_glitch_does_not_click(s):
    s.run(5)
    s.run(1, index=2.0)
    assert "LEFT_DOWN" not in s.run(15)


def test_long_hold_is_cancelled_not_clicked(s):
    s.run(5)
    s.run(60, index=1.8)         # 2 s
    assert "LEFT_DOWN" not in s.run(15)


def test_double_click_two_separate_taps(s):
    out = s.tap("left") + s.tap("left")
    assert Counter(out)["LEFT_DOWN"] == 2


def test_rapid_flutter_is_rate_limited(s):
    out = []
    for _ in range(6):
        out += s.run(3, index=1.8)
        out += s.run(2)
    assert Counter(out)["LEFT_DOWN"] <= 3


@pytest.mark.parametrize("depth", [0.22, 0.25, 0.4, 0.7])
def test_various_press_depths_click(s, depth):
    assert Counter(s.tap("left", depth=depth))["LEFT_DOWN"] == 1


def test_tiny_motion_below_threshold_never_clicks(s):
    s.run(5)
    assert "LEFT_DOWN" not in s.run(30, index=1.4 + 0.06) + s.run(10)


def test_sympathetic_middle_motion_still_allows_left_click(s):
    s.run(5)
    out = s.run(12, index=1.85, middle=1.4 + 0.08)   # middle twitches a bit, below threshold
    out += s.run(12)
    assert Counter(out)["LEFT_DOWN"] == 1


# ------------------------------------------------------------ scroll
@needs_scroll
def test_both_fingers_lifted_scrolls_and_never_clicks(s):
    out = s.run(20, index=1.85, middle=1.85) + s.run(15)
    assert "SCROLL" in out
    assert "LEFT_DOWN" not in out and "RIGHT_DOWN" not in out


def test_scroll_not_triggered_by_short_two_finger_blip(s):
    out = s.run(3, index=1.85, middle=1.85) + s.run(15)
    assert "SCROLL" not in out


@needs_scroll
def test_scroll_delta_tracks_motion_direction(s):
    s.run(5)
    s.run(10, index=1.85, middle=1.85)   # arm scroll
    moved = []
    for i in range(10):
        s.clock.tick()
        h = list(s.frame(index=1.85, middle=1.85))
        for k in (8, 12):                 # move both fingertips down the image
            h[k] = (h[k][0], h[k][1] + 0.01 * (i + 1), 0)
        g = s.rec.get_gesture(h)
        moved.append((g, s.rec.scroll_delta))
    deltas = [d for g, d in moved if g == "SCROLL" and d]
    assert deltas and all(d < 0 for d in deltas)       # fingers down -> negative (scroll down)

    s.run(15)
    s.run(10, index=1.85, middle=1.85)
    ups = []
    for i in range(10):
        s.clock.tick()
        h = list(s.frame(index=1.85, middle=1.85))
        for k in (8, 12):
            h[k] = (h[k][0], h[k][1] - 0.01 * (i + 1), 0)
        s.rec.get_gesture(h)
        ups.append(s.rec.scroll_delta)
    assert any(d > 0 for d in ups)


def test_scroll_still_while_fingers_held_still(s):
    s.run(5)
    out = []
    for _ in range(30):
        s.run(1, index=1.85, middle=1.85)
        out.append(s.rec.scroll_delta)
    assert all(abs(d) < 1e-9 for d in out[10:])


def test_scroll_ignores_whole_hand_translation(s):
    s.run(5)
    s.run(12, index=1.85, middle=1.85)
    for i in range(10):
        s.pos = (0.5, 0.6 + 0.01 * i)           # hand drifts, fingers fixed relative to palm
        s.clock.tick()
        s.rec.get_gesture(s.frame(index=1.85, middle=1.85))
        assert abs(s.rec.scroll_delta) < 1e-6


def test_scroll_delta_zero_outside_scroll(s):
    s.run(20)
    assert s.rec.scroll_delta == 0


def test_releasing_one_finger_mid_scroll_does_not_click(s):
    s.run(5)
    out = s.run(15, index=1.85, middle=1.85) + s.run(10, index=1.85) + s.run(15)
    assert "LEFT_DOWN" not in out and "RIGHT_DOWN" not in out


# ------------------------------------------------------------ not a mouse grip
@pytest.mark.parametrize("over", [dict(ring=2.0), dict(pinky=2.0), dict(thumb=2.4), dict(ring=0.6)])
def test_non_grip_pose_does_not_move_cursor(s, over):
    out = s.run(20, **over)
    assert "MOVE" not in out


def test_open_hand_does_not_move_cursor(s):
    assert "MOVE" not in s.run(20, index=2.0, middle=2.0, ring=2.0, pinky=2.0, thumb=2.0)


def test_fist_does_not_move_cursor(s):
    assert "MOVE" not in s.run(20, index=0.8, middle=0.8, ring=0.8, pinky=0.8, thumb=0.5)


def test_grip_slightly_off_is_still_move(s):
    """Real hands aren't perfect: moderate ring/pinky/thumb deviations are tolerated."""
    assert set(s.run(30, ring=1.2 + 0.15, pinky=1.1 - 0.15, thumb=1.3 + 0.2)) == {"MOVE"}


def test_returns_to_move_after_non_grip(s):
    s.run(10, ring=2.0)
    assert s.run(15)[-1] == "MOVE"


def test_ring_pinky_sympathetic_motion_during_click_is_ignored(s):
    s.run(5)
    out = s.run(12, index=1.85, ring=2.0, pinky=1.8)
    out += s.run(12)
    assert Counter(out)["LEFT_DOWN"] == 1


# ------------------------------------------------------------ real-world tolerance
@pytest.mark.parametrize("rot", [-1.2, -0.5, 0.0, 0.5, 1.2, 2.5])
def test_any_hand_rotation_works(clock, rot):
    s = Session(clock, rot=rot)
    assert set(s.run(30)) == {"MOVE"}
    assert Counter(s.tap("left"))["LEFT_DOWN"] == 1
    assert Counter(s.tap("right"))["RIGHT_DOWN"] == 1


@pytest.mark.parametrize("scale", [0.4, 0.7, 1.5, 3.0])
def test_any_distance_from_camera_works(clock, scale):
    s = Session(clock, scale=scale)
    assert set(s.run(30)) == {"MOVE"}
    assert Counter(s.tap("left"))["LEFT_DOWN"] == 1


@pytest.mark.parametrize("rest", [
    dict(index=1.0, middle=1.05, ring=0.9, pinky=0.85, thumb=0.8),   # tightly curled grip
    dict(index=1.7, middle=1.7, ring=1.5, pinky=1.4, thumb=1.5),     # flat, extended grip
    dict(index=1.3, middle=1.5, ring=1.1, pinky=1.0, thumb=1.0),
])
def test_works_for_different_users_grips(clock, rest):
    s = Session(clock, rest=rest, rot=0.4)
    assert set(s.run(30)) == {"MOVE"}
    assert Counter(s.tap("left"))["LEFT_DOWN"] == 1
    assert Counter(s.tap("right"))["RIGHT_DOWN"] == 1


@pytest.mark.parametrize("seed", range(8))
def test_landmark_jitter_never_causes_false_clicks(clock, seed):
    s = Session(clock, noise=0.002, seed=seed, rot=seed * 0.3)
    out = s.run(600)
    c = Counter(out)
    assert c["LEFT_DOWN"] == 0 and c["RIGHT_DOWN"] == 0 and c["SCROLL"] == 0
    assert c["MOVE"] > 0.95 * len(out)


@pytest.mark.parametrize("seed", range(6))
def test_clicks_reliable_under_jitter(clock, seed):
    s = Session(clock, noise=0.002, seed=seed, rot=seed * 0.5)
    hits = sum(Counter(s.tap("left"))["LEFT_DOWN"] == 1 for _ in range(10))
    hits += sum(Counter(s.tap("right"))["RIGHT_DOWN"] == 1 for _ in range(10))
    assert hits >= 19, f"only {hits}/20 clean clicks"


def test_natural_wobble_within_tolerance_no_false_events(clock):
    rng = random.Random(42)
    s = Session(clock, noise=0.001, seed=1)
    out = []
    for _ in range(500):
        out += s.run(1, index=1.4 + rng.gauss(0, 0.03), middle=1.4 + rng.gauss(0, 0.03),
                     ring=1.2 + rng.gauss(0, 0.05), pinky=1.1 + rng.gauss(0, 0.05),
                     thumb=1.3 + rng.gauss(0, 0.05))
    c = Counter(out)
    assert c["LEFT_DOWN"] + c["RIGHT_DOWN"] + c["SCROLL"] == 0


def test_whole_hand_movement_does_not_click(s):
    out = []
    for i in range(100):
        s.pos = (0.3 + 0.004 * i, 0.4 + 0.003 * i)
        out += s.run(1)
    assert set(out) == {"MOVE"}


def test_baseline_adapts_to_slow_grip_drift(s):
    # user gradually relaxes ring finger by 0.25 over ~20 s; should stay MOVE throughout
    out = []
    for i in range(600):
        out += s.run(1, ring=1.2 + 0.25 * i / 600, pinky=1.1 + 0.25 * i / 600)
    assert set(out) == {"MOVE"}
    assert s.rec.base["ring"] > REST["ring"]


def test_baseline_does_not_adapt_when_not_at_rest(s):
    b0 = s.rec.base["index"]
    s.run(40, index=1.9)       # finger held lifted (not rest)
    assert s.rec.base["index"] == pytest.approx(b0)


def test_baseline_does_not_creep_into_click_threshold(s):
    s.run(300, index=1.4 + 0.07)   # sits below hi (0.15): allowed to adapt, but boundedly
    assert abs(s.rec.base["index"] - 1.4) <= 0.08


def test_hand_loss_resets_state_and_prevents_phantom_click(s):
    s.run(5)
    s.run(8, index=1.85)
    s.rec.reset()                   # tracker lost the hand mid-press
    assert "LEFT_DOWN" not in s.run(15)


def test_recalibration_replaces_old_profile(clock):
    s = Session(clock, rest=REST)
    new = dict(index=1.0, middle=1.0, ring=0.8, pinky=0.7, thumb=0.6)
    s2 = Session(clock, rest=new)
    s.rec.set_calibration(s2.rec.calibration)
    s.rest = new
    assert set(s.run(20)) == {"MOVE"}


def test_set_calibration_none_disables(s):
    s.rec.set_calibration(None)
    assert set(s.run(5)) == {"NONE"}
    assert not s.rec.calibrated


@pytest.mark.parametrize("frames", [6, 8, 10])
def test_fast_real_taps_still_register(s, frames):
    s.run(5)
    s.run(frames, index=1.85)
    assert "LEFT_DOWN" in s.run(12)


@pytest.mark.parametrize("n", [1, 2])
def test_one_or_two_frame_glitches_never_click(s, n):
    s.run(5)
    s.run(n, index=2.2, middle=2.2)
    out = s.run(15)
    assert "LEFT_DOWN" not in out and "RIGHT_DOWN" not in out


# ------------------------------------------------------------ scroll switched off
@pytest.mark.skipif(R.Recognizer.SCROLL_ENABLED, reason="scroll is switched on")
def test_scroll_disabled_two_fingers_lifted_does_nothing(s):
    out = s.run(5) + s.run(40, index=1.85, middle=1.85) + s.run(20)
    c = Counter(out)
    assert c["SCROLL"] == 0 and c["LEFT_DOWN"] == 0 and c["RIGHT_DOWN"] == 0
    assert s.rec.scroll_delta == 0
    assert "MOVE" not in out[10:45]          # cursor stays put while both fingers are up
    assert s.run(20)[-1] == "MOVE"           # and works normally afterwards
