import random

import pytest

import MouseRecognizer as R
from MouseCalibrator import Calibrator
from conftest import CAL_REST, drive_calibration, make_hand, user_pose


# ------------------------------------------------------------ features
def test_features_match_construction():
    f = R.extract_features(make_hand(index=1.5, middle=1.7, ring=1.2, pinky=1.0, thumb=0.9))
    assert f["index"] == pytest.approx(1.5, abs=1e-6)
    assert f["middle"] == pytest.approx(1.7, abs=1e-6)
    assert f["ring"] == pytest.approx(1.2, abs=1e-6)
    assert f["pinky"] == pytest.approx(1.0, abs=1e-6)
    assert f["thumb"] == pytest.approx(0.9, abs=1e-6)


@pytest.mark.parametrize("rot", [0, 0.3, 1.0, 2.0, 3.14, -1.5])
def test_features_rotation_invariant(rot):
    a = R.extract_features(make_hand())
    b = R.extract_features(make_hand(rot=rot))
    for k in a:
        assert a[k] == pytest.approx(b[k], abs=1e-6)


@pytest.mark.parametrize("scale", [0.3, 0.5, 2.0, 4.0])
def test_features_scale_invariant(scale):
    a = R.extract_features(make_hand())
    b = R.extract_features(make_hand(scale=scale))
    for k in a:
        assert a[k] == pytest.approx(b[k], abs=1e-6)


def test_features_translation_invariant():
    a = R.extract_features(make_hand(x=0.1, y=0.1))
    b = R.extract_features(make_hand(x=0.9, y=0.8))
    for k in a:
        assert a[k] == pytest.approx(b[k], abs=1e-9)


def test_features_degenerate_hand_returns_none():
    assert R.extract_features([(0.5, 0.5, 0)] * 21) is None


def test_palm_center_ignores_finger_motion():
    a = R.palm_center(make_hand(index=1.2))
    b = R.palm_center(make_hand(index=2.0, middle=2.0))
    assert a == pytest.approx(b, abs=1e-9)


def test_palm_center_follows_hand():
    a = R.palm_center(make_hand(x=0.3, y=0.3))
    b = R.palm_center(make_hand(x=0.6, y=0.7))
    assert b[0] - a[0] == pytest.approx(0.3)
    assert b[1] - a[1] == pytest.approx(0.4)


# ------------------------------------------------------------ Calibration thresholds
def _std(**over):
    s = dict(index=0.0, middle=0.0, ring=0.0, pinky=0.0, thumb=0.0)
    s.update(over)
    return s


def test_calibration_minimum_thresholds_for_perfectly_still_hand():
    c = R.Calibration(dict(index=1, middle=1, ring=1, pinky=1, thumb=1), _std(), (0.5, 0.5))
    assert c.hi["index"] == pytest.approx(0.18)
    assert c.lo["index"] < c.hi["index"]
    assert c.tol["ring"] >= 0.40 and c.tol["thumb"] >= 0.55


def test_calibration_shakier_hand_gets_wider_tolerance():
    steady = R.Calibration({}, _std(index=0.01, ring=0.01), (0, 0))
    shaky = R.Calibration({}, _std(index=0.08, ring=0.2), (0, 0))
    assert shaky.hi["index"] > steady.hi["index"]
    assert shaky.tol["ring"] > steady.tol["ring"]


def test_calibration_thresholds_are_capped():
    c = R.Calibration({}, _std(index=5, middle=5, ring=5, pinky=5, thumb=5), (0, 0))
    assert c.hi["index"] <= 0.55 and c.tol["ring"] <= 0.9 and c.tol["thumb"] <= 1.0
    assert all(v <= R.Calibration.TOL_CLICK_MAX for v in c.tol_click.values())


# ------------------------------------------------------------ Calibrator flow (guided, 3 sections)
def test_calibration_runs_three_sections_in_reasonable_time():
    cal, took = drive_calibration()
    assert cal.done and cal.calibration is not None
    assert cal.attempts == {"hold": 1, "left": 1, "right": 1}
    assert 15 <= took <= 40


def test_calibration_sections_come_in_order():
    seen = []
    def frames(cal, t, pose):
        if not seen or seen[-1] != cal.stage:
            seen.append(cal.stage)
        return make_hand(**pose)
    drive_calibration(frames=frames)
    assert seen == ["hold", "left", "right"]


def test_calibration_ignores_prep_phase_samples():
    # during the countdown the hand is in a totally different pose; must not pollute the grip
    def frames(cal, t, pose):
        if cal.stage == "hold" and t < 3:
            return make_hand(index=2.0, middle=2.0, ring=2.0, pinky=2.0)
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames, rest=dict(CAL_REST, index=1.3))
    assert cal.calibration.base["index"] == pytest.approx(1.3, abs=0.01)
    assert cal.calibration.base["ring"] == pytest.approx(1.2, abs=0.01)


def test_calibration_learns_this_users_grip():
    rng = random.Random(3)
    rest = dict(index=1.1, middle=1.15, ring=0.9, pinky=0.85, thumb=0.7)
    cal, _ = drive_calibration(
        rest=rest, frames=lambda c, t, pose: make_hand(**pose, rot=0.8, noise=0.002, rng=rng))
    b = cal.calibration.base
    assert b["index"] == pytest.approx(1.1, abs=0.05)
    assert b["ring"] == pytest.approx(0.9, abs=0.05)
    assert b["thumb"] == pytest.approx(0.7, abs=0.05)


def test_calibration_records_hand_position():
    cal, _ = drive_calibration(frames=lambda c, t, pose: make_hand(**pose, x=0.3, y=0.7))
    cx, cy = cal.calibration.center
    assert cx == pytest.approx(0.3, abs=0.05)
    assert 0.4 < cy < 0.8


def test_calibration_robust_to_outlier_frames_in_the_grip():
    rng = random.Random(1)
    def frames(cal, t, pose):
        if cal.stage == "hold" and rng.random() < 0.1:   # 10% garbage frames (tracker glitches)
            return make_hand(index=rng.uniform(0.5, 2.2), middle=rng.uniform(0.5, 2.2))
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert cal.calibration.base["index"] == pytest.approx(1.4, abs=0.03)
    assert cal.calibration.base["middle"] == pytest.approx(1.4, abs=0.03)


def test_calibration_succeeds_with_intermittent_dropouts():
    rng = random.Random(5)
    cal, _ = drive_calibration(
        frames=lambda c, t, pose: make_hand(**pose) if rng.random() < 0.8 else None)
    assert cal.calibration is not None


# ---- a bad section is redone on its own
def test_no_hand_never_finishes_and_explains_why():
    cal, _ = drive_calibration(frames=lambda c, t, pose: None, max_seconds=40)
    assert not cal.done and cal.calibration is None
    assert cal.attempts["hold"] >= 3 and cal.stage == "hold"


def test_hand_seen_only_briefly_in_grip_section_repeats_that_section():
    def frames(cal, t, pose):
        # grip section, first try: hand only visible for half a second
        if cal.stage == "hold" and cal.attempts["hold"] == 1 and not (3.0 <= t < 3.5):
            return None
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert cal.done and cal.attempts == {"hold": 2, "left": 1, "right": 1}


def test_unsteady_grip_is_redone():
    rng = random.Random(2)
    def frames(cal, t, pose):
        if cal.stage == "hold" and cal.attempts["hold"] == 1:
            pose = dict(pose, index=1.4 + rng.uniform(-0.5, 0.5), middle=1.4 + rng.uniform(-0.5, 0.5))
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert cal.attempts["hold"] == 2 and cal.done


def test_missing_left_clicks_redo_only_the_left_section_and_keep_the_grip():
    grip_seen = []
    def frames(cal, t, pose):
        if cal.stage == "left" and cal.attempts["left"] == 1:
            pose = dict(CAL_REST)                      # the user forgot to click
        if cal.stage == "left" and cal.hold:
            grip_seen.append(cal.hold[0]["index"])
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert cal.done
    assert cal.attempts == {"hold": 1, "left": 2, "right": 1}
    assert len(set(grip_seen)) == 1                    # the grip was not re-recorded


def test_right_click_section_can_be_redone_without_touching_the_others():
    def frames(cal, t, pose):
        if cal.stage == "right" and cal.attempts["right"] == 1:
            pose = dict(CAL_REST)
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert cal.attempts == {"hold": 1, "left": 1, "right": 2}
    assert "index" in cal.press and "middle" in cal.press


def test_each_redo_is_explained_to_the_user():
    notices = []
    def frames(cal, t, pose):
        if cal.stage == "left" and cal.attempts["left"] == 1:
            pose = dict(CAL_REST)
        n = cal.pop_notice()
        if n:
            notices.append(n)
        return make_hand(**pose)
    drive_calibration(frames=frames)
    assert any("left click" in n.lower() and "redo" in n.lower() for n in notices)
    assert any("grip recorded" in n.lower() for n in notices)


def test_tiny_clicks_are_rejected_and_redone():
    # a "click" smaller than the minimum amplitude is never accepted as a demonstration
    cal, _ = drive_calibration(depth=0.15, max_seconds=40)
    assert not cal.done and cal.stage == "left" and cal.attempts["left"] >= 2


def test_both_fingers_moving_equally_is_rejected_for_a_click_section():
    cal, _ = drive_calibration(sympathy=1.0, max_seconds=40)
    assert not cal.done and cal.stage == "left" and cal.attempts["left"] >= 2


# ---- what the demonstration teaches
def test_bigger_clicks_give_higher_thresholds():
    small, _ = drive_calibration(depth=0.35)
    big, _ = drive_calibration(depth=0.9)
    assert big.calibration.hi["index"] > small.calibration.hi["index"]
    assert big.calibration.press["index"] == pytest.approx(0.9, abs=0.05)


def test_thresholds_never_drop_below_the_floor():
    cal, _ = drive_calibration(depth=0.3)
    assert cal.calibration.hi["index"] >= R.Calibration.HI_MIN


def test_finger_that_drags_its_neighbour_gets_a_looser_separation_rule():
    clean, _ = drive_calibration(sympathy=0.0)
    draggy, _ = drive_calibration(sympathy=0.5)
    assert draggy.calibration.dominance["index"] > clean.calibration.dominance["index"]
    assert draggy.calibration.coupling["index"] == pytest.approx(0.5, abs=0.05)


def test_dominance_is_always_within_sane_limits():
    for sym in (0.0, 0.5, 0.85):
        cal, _ = drive_calibration(sympathy=sym)
        for v in cal.calibration.dominance.values():
            assert 0.55 <= v <= 0.92


def test_calibration_without_demonstration_uses_default_dominance():
    c = R.Calibration(dict(index=1, middle=1, ring=1, pinky=1, thumb=1), _std(), (0.5, 0.5))
    assert c.dominance == {"index": R.DEFAULT_DOMINANCE, "middle": R.DEFAULT_DOMINANCE}


# ---- messages and bookkeeping
def test_calibrator_message_shows_step_and_countdown():
    cal = Calibrator()
    cal.start(0.0)
    m = cal.message(0.1)
    assert "Step 1/3" in m and "3" in m
    assert "Step 1/3" in cal.message(5.0) and "keep holding" in cal.message(5.0)


def test_calibrator_message_names_the_click_to_perform():
    cal = Calibrator()
    cal.start(0.0)
    cal.hold = ({}, {}, (0, 0))                 # pretend the grip section is done
    cal.stage_index = 1
    assert "left click" in cal.message(0.5) and "index" in cal.message(0.5)
    cal.stage_index = 2
    assert "right click" in cal.message(0.5) and "middle" in cal.message(0.5)


def test_progress_goes_from_zero_to_one_and_never_backwards():
    values = []
    def frames(cal, t, pose):
        values.append(cal.progress(50.0 + t))     # drive_calibration starts its clock at 50 s
        return make_hand(**pose)
    cal, _ = drive_calibration(frames=frames)
    assert values[0] == 0.0 and cal.progress(0) == 1.0
    assert all(b >= a - 1e-9 for a, b in zip(values, values[1:]))
    assert Calibrator().progress(0.0) == 0.0


def test_calibrator_update_after_done_is_stable():
    cal, _ = drive_calibration()
    base = dict(cal.calibration.base)
    assert cal.update(make_hand(index=2), 999) is True
    assert cal.calibration.base == base


def test_calibrator_elapsed_before_start_is_zero():
    assert Calibrator().elapsed(123.0) == 0.0
