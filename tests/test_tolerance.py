"""Fingers drag each other along. These tests check that the calibration learns how much
and that every action tolerates it."""
import pytest

import MouseRecognizer as R
from conftest import drive_calibration, make_hand
from test_recognizer import Session, REST


@pytest.fixture
def s(clock):
    return Session(clock)


# ------------------------------------------------------------ calibration learns the drift
def test_calibrator_measures_how_far_other_fingers_drift():
    cal, _ = drive_calibration(depth=0.6, sympathy=0.0)
    assert cal.calibration.sympathy["index"] == pytest.approx(0.0, abs=0.05)


def test_calibration_without_demonstration_is_more_lenient_while_clicking():
    base = dict(index=1, middle=1, ring=1, pinky=1, thumb=1, spread=1)
    c = R.Calibration(base, {k: 0.02 for k in base}, (0.5, 0.5))
    for n in ("ring", "pinky", "thumb"):
        assert c.tol_click[n] > c.tol[n]


def test_click_tolerance_is_never_tighter_than_resting_and_is_capped():
    base = dict(index=1, middle=1, ring=1, pinky=1, thumb=1, spread=1)
    for drift in (0.0, 0.3, 5.0):
        c = R.Calibration(base, {k: 0.02 for k in base}, (0.5, 0.5),
                          sympathy={"index": drift, "middle": drift})
        for n in ("ring", "pinky", "thumb"):
            assert c.tol[n] <= c.tol_click[n] <= R.Calibration.TOL_CLICK_MAX


def test_bigger_demonstrated_drift_gives_bigger_click_tolerance():
    base = dict(index=1, middle=1, ring=1, pinky=1, thumb=1, spread=1)
    std = {k: 0.02 for k in base}
    small = R.Calibration(base, std, (0.5, 0.5), sympathy={"index": 0.1})
    big = R.Calibration(base, std, (0.5, 0.5), sympathy={"index": 0.6})
    assert big.tol_click["ring"] > small.tol_click["ring"]


def test_calibrator_still_rejects_other_finger_moving_as_much():
    cal, _ = drive_calibration(depth=0.6, sympathy=1.0, max_seconds=40)
    assert not cal.done and cal.attempts["left"] > 1


@pytest.mark.parametrize("sym", [0.3, 0.5, 0.75])
def test_calibrator_accepts_a_dragged_along_other_finger(sym):
    cal, _ = drive_calibration(depth=0.6, sympathy=sym)
    assert cal.done and cal.attempts == {"hold": 1, "left": 1, "right": 1}


# ------------------------------------------------------------ actions with dragged fingers
def clicks(out):
    return [g for g in out if g in ("LEFT_UP", "RIGHT_UP", "LEFT_CLICK", "RIGHT_CLICK")]


@pytest.mark.parametrize("sym", [0.0, 0.3, 0.5, 0.7])
def test_left_click_with_middle_finger_dragged_along(s, sym):
    out = s.run(5) + s.run(12, index=1.4 + 0.5, middle=1.4 + 0.5 * sym) + s.run(15)
    assert any(g.startswith("LEFT") for g in out)
    assert not any(g.startswith("RIGHT") for g in out)


@pytest.mark.parametrize("sym", [0.0, 0.3, 0.5, 0.7])
def test_right_click_with_index_finger_dragged_along(s, sym):
    out = s.run(5) + s.run(12, middle=1.4 + 0.5, index=1.4 + 0.5 * sym) + s.run(15)
    assert any(g.startswith("RIGHT") for g in out)
    assert not any(g.startswith("LEFT") for g in out)


def test_click_works_when_ring_pinky_and_thumb_move_with_it(s):
    # a finger lift also curls/uncurls the neighbours quite a bit
    out = (s.run(5)
           + s.run(12, index=1.4 + 0.5, ring=1.2 + 0.6, pinky=1.1 + 0.6, thumb=1.3 + 0.7)
           + s.run(15))
    assert any(g.startswith("LEFT") for g in out)


def test_cursor_resumes_after_a_click_with_dragged_fingers(s):
    s.run(5)
    s.run(12, index=1.4 + 0.5, ring=1.2 + 0.6, pinky=1.1 + 0.5)
    after = s.run(30)
    assert after[-5:] == ["MOVE"] * 5


def test_ring_and_pinky_drift_far_beyond_the_tolerance_is_still_not_a_grip(s):
    assert "MOVE" not in s.run(20, ring=1.2 + 1.5, pinky=1.1 + 1.5)


def test_open_hand_is_not_a_click(s):
    out = s.run(30, index=2.0, middle=2.0, ring=2.0, pinky=2.0, thumb=2.0)
    assert not clicks(out)


def test_both_fingers_equal_is_still_not_a_click(s):
    out = s.run(5) + s.run(12, index=1.4 + 0.5, middle=1.4 + 0.5) + s.run(15)
    assert not clicks(out)
