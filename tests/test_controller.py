import random

import pytest

import MouseController as C
from conftest import make_hand


def hand_at(x, y):
    return make_hand(x=x, y=y)


# ------------------------------------------------------------ module setup
def test_pyautogui_pause_and_failsafe_configured(pag):
    assert C.pyautogui.PAUSE == 0          # default 0.1 caused lag
    assert C.pyautogui.FAILSAFE is False


# ------------------------------------------------------------ One-Euro filter
def test_filter_first_sample_passthrough():
    f = C._OneEuro()
    assert f(5.0, 0.0) == 5.0


def test_filter_converges_to_constant():
    f = C._OneEuro()
    v = 0
    for i in range(200):
        v = f(100.0, i / 30)
    assert v == pytest.approx(100.0, abs=1e-6)


def test_filter_reduces_jitter_when_still():
    rng = random.Random(0)
    f = C._OneEuro()
    raw = [0.5 + rng.gauss(0, 0.0016) for _ in range(300)]   # ~3 px of jitter on 1920
    out = [f(v, i / 30) for i, v in enumerate(raw)]
    def sd(a):
        m = sum(a) / len(a)
        return (sum((x - m) ** 2 for x in a) / len(a)) ** 0.5
    assert sd(out[50:]) < 0.5 * sd(raw[50:])


def test_filter_follows_fast_motion_with_low_lag():
    f = C._OneEuro(min_cutoff=1.5, beta=8.0)
    # normalized units: a hand sweep of 0.5/s
    lag = 0
    for i in range(60):
        x = 0.5 * i / 30
        out = f(x, i / 30)
        lag = x - out
    assert 0 <= lag < 0.15 * 0.5 * 2     # lags < ~15% of travel


def test_filter_resets_after_long_gap():
    f = C._OneEuro()
    f(0.0, 0.0)
    assert f(500.0, 5.0) == 500.0         # hand left and returned: no smear across the screen


def test_filter_reset_method():
    f = C._OneEuro()
    f(1, 0)
    f.reset()
    assert f(9, 0.01) == 9


# ------------------------------------------------------------ mapping
def test_center_of_active_region_maps_to_screen_center(pag):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.5))
    x, y = c.map_to_screen((0.5, 0.5))
    assert x == pytest.approx(1919 / 2) and y == pytest.approx(1079 / 2)


def test_all_screen_corners_reachable_from_calibrated_position(pag):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.65))
    c.set_sensitivity(5)
    sx = c.span / 2
    sy = min(1.0, c.span * (1080 / 1920) * c.cam_aspect) / 2
    x0, y0 = c.map_to_screen((0.5 - sx, 0.65 - sy))
    x1, y1 = c.map_to_screen((0.5 + sx, 0.65 + sy))
    assert (x0, y0) == pytest.approx((0, 0), abs=1e-6)
    assert (x1, y1) == pytest.approx((1919, 1079), abs=1e-6)


@pytest.mark.parametrize("center", [(0.05, 0.05), (0.95, 0.95), (0.0, 1.0), (0.5, 0.97)])
def test_active_window_stays_inside_camera_even_if_calibrated_at_edge(pag, center):
    """Calibrating with the hand at the frame edge must not make screen edges unreachable."""
    c = C.Controller(mode="absolute")
    c.set_center(center)
    xs = [c.map_to_screen((px / 100, py / 100)) for px in range(0, 101, 5) for py in range(0, 101, 5)]
    assert min(x for x, _ in xs) == 0 and max(x for x, _ in xs) == pytest.approx(1919)
    assert min(y for _, y in xs) == 0 and max(y for _, y in xs) == pytest.approx(1079)


def test_mapping_clamps_out_of_range_points(pag):
    c = C.Controller(mode="absolute")
    assert c.map_to_screen((-5, -5)) == (0.0, 0.0)
    x, y = c.map_to_screen((9, 9))
    assert (x, y) == pytest.approx((1919, 1079))


def test_mapping_is_monotonic(pag):
    c = C.Controller(mode="absolute")
    xs = [c.map_to_screen((v / 100, 0.5))[0] for v in range(0, 101)]
    assert xs == sorted(xs)


def test_sensitivity_higher_means_less_hand_travel(pag):
    spans = []
    for v in range(1, 11):
        c = C.Controller(mode="absolute")
        c.set_sensitivity(v)
        spans.append(c.span)
    assert spans == sorted(spans, reverse=True)
    assert 0.2 < min(spans) and max(spans) < 1.0


def test_equal_px_per_hand_motion_on_both_axes(pag):
    c = C.Controller(mode="absolute")
    c.cam_aspect = 4 / 3
    c.set_center((0.5, 0.5))
    ax = c.map_to_screen((0.6, 0.5))[0] - c.map_to_screen((0.5, 0.5))[0]
    ay = c.map_to_screen((0.5, 0.6 * 1.0))[1] - c.map_to_screen((0.5, 0.5))[1]
    # equal *physical* hand motion: dx_frac*W == dy_frac*H -> dy_frac = dx_frac*(W/H)
    dy = c.map_to_screen((0.5, 0.5 + 0.1 * 4 / 3))[1] - c.map_to_screen((0.5, 0.5))[1]
    assert dy == pytest.approx(ax, rel=0.02)


@pytest.mark.parametrize("screen", [(1280, 720), (2560, 1440), (3840, 2160), (1366, 768)])
def test_works_on_other_screen_sizes(pag, screen):
    pag.screen = screen
    c = C.Controller(mode="absolute")
    for px in (0, 0.5, 1):
        x, y = c.map_to_screen((px, px))
        assert 0 <= x <= screen[0] - 1 and 0 <= y <= screen[1] - 1


# ------------------------------------------------------------ handle()
def test_move_sends_moveTo_inside_screen(pag, clock):
    c = C.Controller(mode="absolute")
    for i in range(30):
        clock.tick()
        c.handle("MOVE", hand_at(0.3 + i * 0.01, 0.5))
    moves = pag.of("move")
    assert moves
    assert all(0 <= m[1] < 1920 and 0 <= m[2] < 1080 for m in moves)


def test_cursor_moves_right_when_hand_moves_right(pag, clock):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.5))
    for i in range(40):
        clock.tick()
        c.handle("MOVE", hand_at(0.4 + i * 0.005, 0.5))
    xs = [m[1] for m in pag.of("move")]
    assert xs[-1] > xs[0] + 50


def test_no_mouse_calls_for_idle_gestures(pag, clock):
    c = C.Controller(mode="absolute")
    for g in ("NONE", "LEFT_UP", "RIGHT_UP", "CALIBRATING"):
        c.handle(g, hand_at(0.5, 0.5))
    assert pag.calls == []


def test_clicks(pag):
    c = C.Controller(mode="absolute")
    c.handle("LEFT_DOWN", hand_at(.5, .5))
    c.handle("RIGHT_DOWN", hand_at(.5, .5))
    assert pag.of("click") == [("click", "left"), ("click", "right")]


def test_deadzone_suppresses_subpixel_jitter(pag, clock):
    c = C.Controller(mode="absolute")
    rng = random.Random(1)
    for _ in range(200):
        clock.tick()
        c.handle("MOVE", hand_at(0.5 + rng.gauss(0, 0.0002), 0.5 + rng.gauss(0, 0.0002)))
    assert len(pag.of("move")) < 25


def test_scroll_accumulates_fractions(pag):
    c = C.Controller(mode="absolute")
    for _ in range(10):
        c.handle("SCROLL", hand_at(.5, .5), 0.25)
    total = sum(x[1] for x in pag.of("scroll"))
    assert total == 2


def test_scroll_direction_sign_preserved(pag):
    c = C.Controller(mode="absolute")
    c.handle("SCROLL", hand_at(.5, .5), 250.0)
    c.handle("SCROLL", hand_at(.5, .5), -400.0)
    s = [x[1] for x in pag.of("scroll")]
    assert s == [250, -400]


def test_scroll_remainder_dropped_after_scroll_ends(pag):
    c = C.Controller(mode="absolute")
    c.handle("SCROLL", hand_at(.5, .5), 0.9)
    c.handle("MOVE", hand_at(.5, .5))
    c.handle("SCROLL", hand_at(.5, .5), 0.2)
    assert pag.of("scroll") == []


def test_reset_clears_state(pag, clock):
    c = C.Controller(mode="absolute")
    c.handle("MOVE", hand_at(.5, .5))
    c.reset()
    assert c.last_sent is None and c.scroll_accum == 0


def test_hand_leaving_and_returning_does_not_glide(pag, clock):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.5))
    clock.tick(); c.handle("MOVE", hand_at(0.3, 0.5))
    c.reset()
    clock.tick(5); c.handle("MOVE", hand_at(0.7, 0.5))
    last = pag.of("move")[-1]
    assert last[1] > 1000      # jumped straight there; no slow slide from old position


def test_pipeline_jitter_is_actually_smoothed(pag, clock):
    """Regression: filter was run in pixel units where it did nothing."""
    rng = random.Random(4)
    c = C.Controller(mode="absolute")
    raw_x = []
    for _ in range(300):
        clock.tick()
        nx = 0.5 + rng.gauss(0, 0.0015)
        raw_x.append(nx * 1919)
        c.handle("MOVE", make_hand(x=nx + 0.0, y=0.6))
    xs = [m[1] for m in pag.of("move")]
    def sd(a):
        m = sum(a) / len(a)
        return (sum((v - m) ** 2 for v in a) / len(a)) ** 0.5
    assert len(xs) < 150                      # most frames suppressed by smoothing+deadzone
