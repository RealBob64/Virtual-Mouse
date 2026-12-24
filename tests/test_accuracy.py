"""Regression tests for the accuracy fixes: finger dominance, 3D features, scroll gating,
grip hysteresis, and click rewind."""
import math
from collections import Counter

import pytest

import MouseController as C
import MouseRecognizer as R
import MouseSettings as S
from conftest import make_hand
from test_controller import hand_at
from test_recognizer import Session, REST, needs_scroll
from test_worker_pipeline import Rig


# ------------------------------------------------------------ helpers
def pitch(lm, theta):
    """Tilt the hand toward/away from the camera (rotate about the horizontal axis at the wrist)."""
    _, wy, wz = lm[0]
    c, s = math.cos(theta), math.sin(theta)
    return [(x, wy + (y - wy) * c - (z - wz) * s, wz + (y - wy) * s + (z - wz) * c)
            for x, y, z in lm]


def yaw(lm, theta):
    """Turn the hand about the vertical axis at the wrist."""
    wx, _, wz = lm[0]
    c, s = math.cos(theta), math.sin(theta)
    return [(wx + (x - wx) * c - (z - wz) * s, y, wz + (x - wx) * s + (z - wz) * c)
            for x, y, z in lm]


@pytest.fixture
def s(clock):
    return Session(clock)


@pytest.fixture
def rig(clock, pag):
    return Rig(clock, pag)


# ------------------------------------------------------------ 3D features
@pytest.mark.parametrize("theta", [0.3, 0.7, 1.0, -0.6])
def test_features_unchanged_when_hand_tilts_toward_camera(theta):
    a = R.extract_features(make_hand())
    b = R.extract_features(pitch(make_hand(), theta))
    for k in a:
        assert a[k] == pytest.approx(b[k], abs=1e-6)


@pytest.mark.parametrize("theta", [0.4, -0.8])
def test_features_unchanged_when_hand_turns_sideways(theta):
    a = R.extract_features(make_hand())
    b = R.extract_features(yaw(make_hand(), theta))
    for k in a:
        assert a[k] == pytest.approx(b[k], abs=1e-6)


def test_features_correct_on_non_square_camera():
    aspect = 4 / 3
    flat = R.extract_features(make_hand(rot=1.0))
    cam = [(x, y * aspect, z) for x, y, z in make_hand(rot=1.0)]   # as MediaPipe reports it
    fixed = R.extract_features(cam, aspect=aspect)
    naive = R.extract_features(cam)
    for k in flat:
        assert fixed[k] == pytest.approx(flat[k], abs=1e-6)
    assert any(abs(naive[k] - flat[k]) > 0.01 for k in flat)


def test_spread_feature_is_about_one_for_parallel_fingers():
    f = R.extract_features(make_hand())
    assert 1.0 < f["spread"] < 2.0
    h = list(make_hand())
    h[8] = (h[8][0] - 0.1, h[8][1], 0.0)
    h[12] = (h[12][0] + 0.1, h[12][1], 0.0)
    assert R.extract_features(h)["spread"] > 2 * f["spread"]


def test_tilting_the_hand_never_clicks_or_scrolls(s):
    out = []
    for i in list(range(40)) + list(range(40, 0, -1)):
        s.clock.tick()
        out.append(s.rec.get_gesture(pitch(s.frame(), 0.02 * i)))     # up to ~46 degrees
    c = Counter(out)
    assert c["LEFT_DOWN"] == c["RIGHT_DOWN"] == c["SCROLL"] == 0
    assert c["MOVE"] > 0.9 * len(out)


# ------------------------------------------------------------ left vs right vs scroll
def test_lifting_middle_drags_index_along_is_still_a_right_click(s):
    s.run(5)
    out = s.run(12, middle=REST["middle"] + 0.6, index=REST["index"] + 0.25)
    out += s.run(15)
    c = Counter(out)
    assert c["RIGHT_DOWN"] == 1 and c["LEFT_DOWN"] == 0 and c["SCROLL"] == 0
    assert "RIGHT_UP" in out


def test_lifting_index_drags_middle_along_is_still_a_left_click(s):
    s.run(5)
    out = s.run(12, index=REST["index"] + 0.6, middle=REST["middle"] + 0.25)
    out += s.run(15)
    c = Counter(out)
    assert c["LEFT_DOWN"] == 1 and c["RIGHT_DOWN"] == 0 and c["SCROLL"] == 0
    assert "LEFT_UP" in out


@needs_scroll
def test_two_fingers_lifted_about_equally_still_scrolls(s):
    out = s.run(5) + s.run(20, index=REST["index"] + 0.5, middle=REST["middle"] + 0.4)
    out += s.run(15)
    c = Counter(out)
    assert c["SCROLL"] > 0 and c["LEFT_DOWN"] == c["RIGHT_DOWN"] == 0


def test_fingers_spread_apart_do_not_scroll(s):
    s.run(5)
    out = []
    for _ in range(30):
        s.clock.tick()
        h = list(s.frame(index=1.85, middle=1.85))
        h[8] = (h[8][0] - 0.12, h[8][1], 0.0)
        h[12] = (h[12][0] + 0.12, h[12][1], 0.0)
        out.append(s.rec.get_gesture(h))
    assert "SCROLL" not in out


@needs_scroll
def test_brief_spread_flicker_during_scroll_is_tolerated(s):
    s.run(5)
    out = []
    for i in range(40):
        s.clock.tick()
        h = list(s.frame(index=1.85, middle=1.85))
        if i in (12, 13):                       # tracker briefly sees the tips apart
            h[8] = (h[8][0] - 0.12, h[8][1], 0.0)
            h[12] = (h[12][0] + 0.12, h[12][1], 0.0)
        out.append(s.rec.get_gesture(h))
    assert out.count("SCROLL") > 15


def test_scroll_only_comes_from_two_fingers_never_from_one(s):
    out = s.run(5) + s.run(60, index=1.9) + s.run(20) + s.run(60, middle=1.9) + s.run(20)
    assert "SCROLL" not in out


# ------------------------------------------------------------ grip tolerance
def test_grip_just_past_tolerance_is_not_a_grip_from_the_start(s):
    assert "MOVE" not in s.run(20, ring=REST["ring"] + 0.56)


def test_grip_does_not_flicker_at_the_boundary(s):
    s.run(20, ring=REST["ring"] + 0.3)
    out = s.run(30, ring=REST["ring"] + 0.56)     # beyond 0.40 but inside 1.3 x 0.40
    assert set(out) == {"MOVE"}


def test_clearly_leaving_the_grip_still_stops_the_cursor(s):
    s.run(20)
    assert "MOVE" not in s.run(20, ring=REST["ring"] + 0.9)[5:]


# ------------------------------------------------------------ click lands where you aimed
def test_click_rewinds_cursor_to_where_finger_started_moving(pag, clock):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.5))
    for _ in range(30):
        clock.tick()
        c.handle("MOVE", hand_at(0.5, 0.5))
    steady = pag.of("move")[-1]
    anchor = clock()
    for i in range(4):                      # palm drifts while the finger starts to lift
        clock.tick()
        c.handle("MOVE", hand_at(0.5 + 0.02 * (i + 1), 0.5))
    drifted = pag.of("move")[-1]
    assert abs(drifted[1] - steady[1]) > 20

    clock.tick()
    c.handle("LEFT_DOWN", hand_at(0.58, 0.5), anchor=anchor)
    assert pag.calls[-1] == ("click", "left")
    back = pag.calls[-2]
    assert back[0] == "move" and abs(back[1] - steady[1]) <= 2


def test_click_without_anchor_does_not_move_cursor(pag, clock):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.5))
    for _ in range(10):
        clock.tick()
        c.handle("MOVE", hand_at(0.5, 0.5))
    n = len(pag.calls)
    c.handle("RIGHT_DOWN", hand_at(0.5, 0.5))
    assert pag.calls[n:] == [("click", "right")]


def test_rewind_with_empty_history_is_harmless(pag):
    c = C.Controller()
    c.handle("LEFT_DOWN", hand_at(0.5, 0.5), anchor=123.0)
    assert pag.calls == [("click", "left")]


def test_recognizer_reports_anchor_before_the_gesture_began(s):
    s.run(10)
    t_lift = s.clock()
    s.run(10, index=1.85)
    anchor = None
    for _ in range(12):
        s.clock.tick()
        if s.rec.get_gesture(s.frame()) == "LEFT_DOWN":
            anchor = s.rec.click_anchor     # only valid on the frame the click fires
    assert anchor is not None
    assert t_lift - 0.5 < anchor <= t_lift + 2 / 30      # just before the finger started moving


def test_worker_click_lands_on_original_spot(rig, pag):
    rig.calibrate()

    def frame(x, **over):
        p = dict(REST); p.update(over)
        return make_hand(**p, x=x, y=0.6)

    for i in range(30):                     # steer the cursor somewhere with a slow sweep
        rig.step(frame(0.5 + 0.002 * i))
    x0 = 0.5 + 0.002 * 29
    before = pag.of("move")[-1]
    for i in range(12):                     # lift the index finger; the palm drifts at first
        rig.step(frame(x0 + 0.01 * min(i + 1, 3), index=REST["index"] + 0.45))
    for _ in range(15):
        rig.step(frame(x0))
    clicks = [i for i, c in enumerate(pag.calls) if c[0] == "click"]
    assert len(clicks) == 1
    landed = [c for c in pag.calls[:clicks[0]] if c[0] == "move"][-1]
    drifted = max(c[1] for c in pag.calls[:clicks[0]] if c[0] == "move")
    # the palm drifted the cursor ~170px while the finger lifted; the click must land
    # within about one frame of the sweep (~20px) of where the finger started to move
    assert drifted - before[1] > 100
    assert abs(landed[1] - before[1]) <= 30


# ------------------------------------------------------------ saved calibration versioning
def test_old_or_corrupt_saved_calibration_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    base = dict(index=1, middle=1, ring=1, pinky=1, thumb=1, spread=1)
    std = {k: 0.02 for k in base}
    st = S.Settings()
    st.values["calibration"] = {"base": base, "std": std, "center": [0.5, 0.5]}   # no version
    assert st.load_calibration() is None
    st.values["calibration"] = "garbage"
    assert st.load_calibration() is None

    st.save_calibration(R.Calibration(base, std, (0.5, 0.5)))
    again = S.Settings().load_calibration()
    assert again is not None and again.center == (0.5, 0.5)


def test_personal_click_values_survive_save_and_reload(monkeypatch, tmp_path):
    from conftest import drive_calibration
    monkeypatch.setenv("APPDATA", str(tmp_path))
    cal, _ = drive_calibration(depth=0.8, sympathy=0.3)
    S.Settings().save_calibration(cal.calibration)
    back = S.Settings().load_calibration()
    assert back.hi == pytest.approx(cal.calibration.hi)
    assert back.dominance == pytest.approx(cal.calibration.dominance)
    assert back.press["index"] == pytest.approx(0.8, abs=0.05)


def test_click_tolerance_survives_save_and_reload(monkeypatch, tmp_path):
    from conftest import drive_calibration
    monkeypatch.setenv("APPDATA", str(tmp_path))
    cal, _ = drive_calibration(depth=0.8, sympathy=0.5)
    S.Settings().save_calibration(cal.calibration)
    back = S.Settings().load_calibration()
    assert back.sympathy == pytest.approx(cal.calibration.sympathy)
    assert back.tol_click == pytest.approx(cal.calibration.tol_click)


def test_movement_mode_defaults_to_relative():
    assert S.DEFAULTS["movement_mode"] == "relative"


def test_worker_switches_movement_mode_on_request(rig):
    assert rig.w.controller.mode == "relative"
    rig.w.set_movement_mode("bogus")
    assert rig.w._pending_mode is None
    rig.w.set_movement_mode("absolute")
    mode, rig.w._pending_mode = rig.w._pending_mode, None
    rig.w.controller.set_mode(mode)
    assert rig.w.controller.mode == "absolute"
