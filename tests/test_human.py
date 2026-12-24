"""How the program copes with a *person* rather than a robot: noisy tracking, dropped frames,
sloppy and uneven clicks, a grip that wanders, fingers that drag each other along."""
import math
import random

import pytest

import MouseRecognizer as R
from humansim import Human, calibrate, live_session, score

SEEDS = range(12)
PROFILES = {
    "typical": dict(),
    "noisy tracking": dict(noise=0.07, glitch=0.04),
    "small clicks": dict(amp=(0.2, 0.45), coupling=(0.4, 0.9)),
}


def calibrated(seed, **kw):
    h = Human(seed=seed, **kw)
    cal, _ = calibrate(h)
    return h, cal


@pytest.mark.parametrize("name", PROFILES)
def test_calibration_usually_passes_first_time(name):
    first_try = 0
    for seed in SEEDS:
        _, cal = calibrated(seed, **PROFILES[name])
        assert cal.done
        first_try += sum(cal.attempts.values()) == 3
    assert first_try >= 10, f"only {first_try}/12 first-try calibrations ({name})"


@pytest.mark.parametrize("name", PROFILES)
def test_calibration_never_needs_many_retries(name):
    for seed in SEEDS:
        _, cal = calibrated(seed, **PROFILES[name])
        assert cal.done and sum(cal.attempts.values()) - 3 <= 3


def run_live(clock, name, seeds=range(10)):
    tot = dict(hit=0, wrong=0, missed=0, extra=0, total=0)
    for seed in seeds:
        h, cal = calibrated(seed, **PROFILES[name])
        rec = R.Recognizer()
        rec.set_calibration(cal.calibration)
        rng = random.Random(seed)
        clicks = [(rng.choice(["index", "middle"]), rng.uniform(0.3, 0.6)) for _ in range(12)]
        events, expected = live_session(h, rec, clicks, clock)
        for k, v in score(events, expected).items():
            tot[k] += v
    return tot


def test_typical_person_gets_nearly_every_click_right(clock):
    t = run_live(clock, "typical")
    assert t["hit"] / t["total"] >= 0.93
    assert t["wrong"] / t["total"] <= 0.03
    assert t["extra"] == 0


def test_noisy_tracking_still_mostly_works_and_rarely_clicks_the_wrong_button(clock):
    t = run_live(clock, "noisy tracking")
    assert t["hit"] / t["total"] >= 0.8
    assert t["wrong"] / t["total"] <= 0.08
    assert t["extra"] == 0


# ------------------------------------------------------------ no clicks when none was meant
def idle_gestures(clock, seed, seconds, **pose_extra):
    h, cal = calibrated(seed)
    rec = R.Recognizer()
    rec.set_calibration(cal.calibration)
    h.presses = []
    out = []
    end = clock() + seconds
    while clock() < end:
        clock.tick(1 / 30)
        pose = {k: h.rest[k] + h.offset[k] + h.wander * math.sin(clock() * 0.7 + i)
                for i, k in enumerate(h.rest)}
        for k, v in pose_extra.items():
            pose[k] += v
        lm = h.render(pose)
        out.append(rec.get_gesture(lm) if lm is not None else (rec.no_hand(clock()) and "NONE"))
    return out


def test_a_resting_hand_never_clicks(clock):
    for seed in range(8):
        out = idle_gestures(clock, seed, 40)
        assert not {"LEFT_DOWN", "RIGHT_DOWN", "SCROLL"} & set(out)
        seen = [g for g in out if g]                 # (dropped frames give no gesture)
        assert seen.count("MOVE") > 0.9 * len(seen)


def test_both_fingers_lifted_together_is_not_a_click(clock):
    h, cal = calibrated(1)
    rec = R.Recognizer()
    rec.set_calibration(cal.calibration)
    seen = []
    for rep in range(6):
        for step in range(40):
            clock.tick(1 / 30)
            lift = 0.5 if 5 <= step < 25 else 0.0
            pose = dict(h.rest, index=h.rest["index"] + lift, middle=h.rest["middle"] + lift)
            lm = h.render(pose)
            seen.append(rec.get_gesture(lm) if lm is not None else (rec.no_hand(clock()) and "NONE"))
    assert not {"LEFT_DOWN", "RIGHT_DOWN"} & set(seen)


def test_shifting_the_other_fingers_alone_is_not_a_click(clock):
    h, cal = calibrated(2)
    rec = R.Recognizer()
    rec.set_calibration(cal.calibration)
    seen = []
    for step in range(200):
        clock.tick(1 / 30)
        shift = 0.5 if 40 <= step < 100 else 0.0
        pose = dict(h.rest, ring=h.rest["ring"] + shift, pinky=h.rest["pinky"] + shift)
        lm = h.render(pose)
        seen.append(rec.get_gesture(lm) if lm is not None else (rec.no_hand(clock()) and "NONE"))
    assert not {"LEFT_DOWN", "RIGHT_DOWN"} & set(seen)


def test_regripping_the_mouse_after_calibrating_still_works(clock):
    """The grip is never identical to the one calibrated with."""
    h, cal = calibrated(4)
    rec = R.Recognizer()
    rec.set_calibration(cal.calibration)
    for k in h.offset:
        h.offset[k] += 0.09
    events, expected = live_session(h, rec, [("index", 0.45), ("middle", 0.45)] * 4, clock)
    s = score(events, expected)
    assert s["hit"] >= 6 and s["extra"] == 0
