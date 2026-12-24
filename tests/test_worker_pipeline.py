"""Worker logic (with fake camera/mediapipe/Qt) and full calibrate->use sessions."""
import time
from collections import Counter
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

import MouseWorker as W
from conftest import make_hand, user_pose

REST = dict(index=1.4, middle=1.4, ring=1.2, pinky=1.1, thumb=1.3)


def to_mp(lms):
    return SimpleNamespace(landmark=[SimpleNamespace(x=x, y=y, z=z) for x, y, z in lms])


class Rig:
    """A MouseWorker whose camera & mediapipe are replaced by scripted hand frames."""

    def __init__(self, clock, pag):
        self.clock, self.pag = clock, pag
        settings = SimpleNamespace(
            get=lambda key: {"camera_index": 0, "auto_calibrate": True}.get(key),
            load_calibration=lambda: None,
            save_calibration=lambda calibration: None,
        )
        self.w = W.MouseWorker(settings)
        self.frame = np.zeros((480, 640, 3), dtype=np.uint8)

    def step(self, lms):
        self.clock.tick()
        res = SimpleNamespace(multi_hand_landmarks=[to_mp(lms)] if lms else None)
        w = self.w
        w.controller.cam_aspect = 640 / 480
        landmarks = [(p.x, p.y, p.z) for p in res.multi_hand_landmarks[0].landmark] if lms else None
        cal = w.calibrator
        now = self.clock()
        if cal is not None:
            return w._calibrate(cal, landmarks, self.frame.copy(), now)
        return w._control(landmarks, now)

    def calibrate(self, **over):
        p = dict(REST); p.update(over)
        g = None
        while self.w.calibrator is not None:
            cal = self.w.calibrator
            pose = user_pose(cal, self.clock(), rest=p)
            g = self.step(make_hand(**pose, x=0.5, y=0.6))
        return g

    def run(self, n, **over):
        p = dict(REST); p.update(over)
        return [self.step(make_hand(**p, x=0.5, y=0.6)) for _ in range(n)]


@pytest.fixture
def rig(clock, pag):
    return Rig(clock, pag)


def status(rig):
    return [m[0] for m in rig.w.status_ready.emitted]


# ------------------------------------------------------------ startup
def test_worker_starts_in_calibration_mode(rig):
    assert rig.w.calibrator is not None
    assert not rig.w.recognizer.calibrated


def test_no_mouse_activity_during_calibration(rig, pag):
    rig.calibrate()
    assert pag.calls == []


def test_calibration_reports_calibrating_then_success(rig):
    gestures = []
    while rig.w.calibrator is not None:
        pose = user_pose(rig.w.calibrator, rig.clock(), rest=REST)
        gestures.append(rig.step(make_hand(**pose)))
    assert gestures[0] == "CALIBRATING"
    assert rig.w.recognizer.calibrated
    assert any("Calibrated" in s for s in status(rig))


def test_calibration_announces_each_section_as_it_completes(rig):
    rig.calibrate()
    msgs = status(rig)
    assert any("grip recorded" in m.lower() for m in msgs)
    assert any("left click recorded" in m.lower() for m in msgs)
    assert msgs[-1].startswith("Calibrated")     # the last section hands over to the final message


def test_calibration_with_no_hand_keeps_asking_and_stays_inert(rig, pag):
    for _ in range(30 * 20):                 # 20 s without a hand
        rig.step(None)
    assert rig.w.calibrator is not None      # still waiting for the user, no giving up
    assert not rig.w.recognizer.calibrated
    assert any("couldn't see" in m.lower() for m in status(rig))
    assert pag.calls == []


def test_one_bad_section_is_repeated_and_the_rest_are_kept(rig):
    """Left-click section: the user doesn't click the first time. Only that section repeats."""
    cal = rig.w.calibrator
    quiet_until = None
    while rig.w.calibrator is not None:
        cal = rig.w.calibrator
        pose = user_pose(cal, rig.clock(), rest=REST)
        if cal.stage == "left" and cal.attempts["left"] == 1:
            pose = dict(REST)                # no clicking on the first attempt
        rig.step(make_hand(**pose))
    assert cal.attempts == {"hold": 1, "left": 2, "right": 1}
    msgs = status(rig)
    assert any("redo the left click step" in m.lower() for m in msgs)
    assert not any("redo the mouse grip" in m.lower() for m in msgs)
    assert rig.w.recognizer.calibrated


def test_calibration_draws_overlay_without_crashing(rig):
    for _ in range(40):
        rig.step(None)
        rig.step(make_hand())


def test_calibration_centers_cursor_mapping_on_users_hand(rig):
    rig.calibrate()
    import MouseRecognizer as R
    assert rig.w.controller.center == pytest.approx(R.palm_center(make_hand(x=0.5, y=0.6))[:2], abs=0.02)


# ------------------------------------------------------------ live use
def test_after_calibration_hand_moves_cursor(rig, pag):
    rig.calibrate()
    pag.calls.clear()
    for i in range(30):
        rig.step(make_hand(**REST, x=0.5 + 0.005 * i, y=0.6))
    assert pag.of("move")


def test_after_calibration_a_still_hand_leaves_the_cursor_alone(rig, pag):
    rig.calibrate()
    pag.calls.clear()
    rig.run(60)
    assert pag.of("move") == []


def test_left_click_end_to_end(rig, pag):
    rig.calibrate()
    rig.run(10)
    out = rig.run(12, index=1.85) + rig.run(15)
    assert pag.of("click") == [("click", "left")]
    assert "LEFT_DOWN" in out


def test_right_click_end_to_end(rig, pag):
    rig.calibrate()
    rig.run(10)
    rig.run(12, middle=1.85); rig.run(15)
    assert pag.of("click") == [("click", "right")]


def test_click_label_flashes_in_ui_for_a_moment(rig):
    rig.calibrate()
    rig.run(10); rig.run(12, index=1.85)
    out = rig.run(30)
    i = out.index("LEFT_DOWN")
    assert out[i + 1] == "LEFT_DOWN"          # still shown on next frame (flash)
    assert out[-1] == "MOVE"                  # but not forever


def test_scroll_end_to_end_no_clicks(rig, pag):
    rig.calibrate()
    rig.run(10)
    rig.run(25, index=1.85, middle=1.85)
    rig.run(15)
    assert pag.of("click") == []


def test_hand_disappearing_resets_and_no_actions(rig, pag):
    rig.calibrate()
    rig.run(10)
    pag.calls.clear()
    for _ in range(20):
        assert rig.step(None) == "NONE"
    assert pag.calls == []
    rig.run(10, index=1.85)
    for _ in range(15):                   # lost for half a second mid-press
        rig.step(None)
    rig.run(15)
    assert pag.of("click") == []          # press interrupted by tracking loss is not a click


def test_a_single_dropped_frame_does_not_cancel_a_click(rig, pag):
    rig.calibrate()
    rig.run(10)
    pag.calls.clear()
    rig.run(5, index=1.85)
    rig.step(None)                        # the tracker blinked for one frame
    rig.run(6, index=1.85)
    rig.run(15)
    assert len(pag.of("click")) == 1


def test_non_mouse_pose_does_not_move_cursor(rig, pag):
    rig.calibrate()
    pag.calls.clear()
    rig.run(30, index=2.0, middle=2.0, ring=2.0, pinky=2.0, thumb=2.0)
    assert pag.of("move") == [] and pag.of("click") == []


def test_recalibrate_while_running_swaps_profile(rig, pag):
    rig.calibrate()
    rig.run(10)
    rig.w.request_calibration()
    new = dict(index=1.0, middle=1.0, ring=0.8, pinky=0.7, thumb=0.6)
    assert rig.step(make_hand(**new)) == "CALIBRATING"
    rig.calibrate(**new)
    assert set(rig.run(20, **new)[5:]) == {"MOVE"}


def test_unfinished_recalibration_keeps_old_profile_in_use(rig, pag):
    rig.calibrate()
    rig.w.request_calibration()
    for _ in range(30 * 20):                 # user walks away mid-calibration
        rig.step(None)
    assert rig.w.calibrator is not None
    assert rig.w.recognizer.calibrated       # the previous profile is still what runs


def test_sensitivity_passthrough(rig):
    rig.w.set_sensitivity(10)
    assert rig.w.controller.span == pytest.approx(0.3)
    rig.w.set_sensitivity(1)
    assert rig.w.controller.span == pytest.approx(0.84)


def test_stop_flag(rig):
    rig.w.stop()
    assert rig.w.running is False


def test_pause_is_flag_not_thread_kill(rig):
    rig.w.paused = True
    assert rig.w.running is True


# ------------------------------------------------------------ long realistic session
def test_long_session_with_wobble_gives_expected_events(rig, pag):
    import random
    rng = random.Random(11)
    rig.calibrate()
    expected_left = expected_right = 0
    for round_ in range(30):
        for _ in range(rng.randint(15, 40)):          # move around with natural jitter
            rig.step(make_hand(**{k: v + rng.gauss(0, .02) for k, v in REST.items()},
                               x=0.4 + 0.2 * rng.random(), y=0.5 + 0.2 * rng.random(),
                               noise=0.001, rng=rng))
        which = rng.choice(["index", "middle"])
        n = rng.randint(7, 20)
        for _ in range(n):
            p = dict(REST); p[which] += rng.uniform(0.3, 0.6)
            rig.step(make_hand(**p, x=0.5, y=0.6, noise=0.001, rng=rng))
        if which == "index": expected_left += 1
        else: expected_right += 1
        for _ in range(15):
            rig.step(make_hand(**REST, x=0.5, y=0.6, noise=0.001, rng=rng))
    clicks = Counter(c[1] for c in pag.of("click"))
    assert clicks["left"] == expected_left
    assert clicks["right"] == expected_right
    assert pag.of("scroll") == []
