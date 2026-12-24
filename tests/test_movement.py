"""Relative (mouse-like) movement: a small hand movement should travel far, a still hand
should do nothing, and lifting out of the grip behaves like lifting a mouse."""
import random

import pytest

import MouseController as C
from conftest import make_hand

SW, SH = 1920, 1080


def hand(x, y=0.6):
    return make_hand(x=x, y=y)


def drive(c, clock, pts, gesture="MOVE", dt=1 / 30):
    for x, y in pts:
        clock.tick(dt) if hasattr(clock, "tick") else None
        c.handle(gesture, hand(x, y))


def sweep(x0, x1, n, y=0.6):
    return [(x0 + (x1 - x0) * i / (n - 1), y) for i in range(n)]


def last(pag):
    m = pag.of("move")
    return (m[-1][1], m[-1][2]) if m else None


@pytest.fixture
def ctl(pag, clock):
    pag.cursor = (SW // 2, SH // 2)
    c = C.Controller(mode="relative")
    c.set_sensitivity(5)
    return c


# ------------------------------------------------------------ stillness and noise
def test_still_hand_does_not_move_the_cursor(ctl, pag, clock):
    drive(ctl, clock, [(0.5, 0.6)] * 60)
    assert pag.of("move") == []


def test_tracking_jitter_does_not_make_the_cursor_wander(ctl, pag, clock):
    rng = random.Random(1)
    drive(ctl, clock, [(0.5 + rng.uniform(-0.0004, 0.0004), 0.6 + rng.uniform(-0.0004, 0.0004))
                       for _ in range(300)])
    x, y = last(pag) or (SW // 2, SH // 2)
    assert abs(x - SW // 2) < 60 and abs(y - SH // 2) < 60


def test_cursor_starts_from_where_the_real_cursor_is(pag, clock):
    pag.cursor = (300, 200)
    c = C.Controller(mode="relative")
    drive(c, clock, sweep(0.5, 0.52, 10))
    x, y = last(pag)
    assert 300 <= x < 700 and abs(y - 200) < 5


# ------------------------------------------------------------ direction and size
@pytest.mark.parametrize("dx,dy,sx,sy", [(0.03, 0, 1, 0), (-0.03, 0, -1, 0),
                                         (0, 0.03, 0, 1), (0, -0.03, 0, -1)])
def test_cursor_follows_the_hand_direction(ctl, pag, clock, dx, dy, sx, sy):
    drive(ctl, clock, [(0.5 + dx * i / 14, 0.6 + dy * i / 14) for i in range(15)])
    x, y = last(pag)
    assert (x - SW // 2) * sx > 0 if sx else abs(x - SW // 2) < 5
    assert (y - SH // 2) * sy > 0 if sy else abs(y - SH // 2) < 5


def test_small_hand_movement_crosses_the_screen_at_max_sensitivity(pag, clock):
    pag.cursor = (0, SH // 2)
    c = C.Controller(mode="relative")
    c.set_sensitivity(10)
    drive(c, clock, sweep(0.45, 0.55, 20))           # 10% of the picture width
    assert last(pag)[0] >= SW - 2


def test_relative_travels_much_farther_than_absolute_for_the_same_stroke(pag, clock):
    pag.cursor = (SW // 2, SH // 2)
    rel = C.Controller(mode="relative")
    rel.set_sensitivity(10)
    drive(rel, clock, sweep(0.5, 0.56, 20))
    rel_travel = abs(last(pag)[0] - SW // 2)

    pag.calls.clear()
    ab = C.Controller(mode="absolute")
    ab.set_sensitivity(10)
    drive(ab, clock, sweep(0.5, 0.56, 20))
    ab_travel = abs(last(pag)[0] - SW // 2)
    assert rel_travel > 2 * ab_travel


def test_fast_stroke_travels_farther_than_slow_stroke(pag, clock):
    out = {}
    for n in (6, 60):
        pag.cursor = (200, SH // 2)
        pag.calls.clear()
        c = C.Controller(mode="relative")
        drive(c, clock, sweep(0.5, 0.53, n) + [(0.53, 0.6)] * 30)   # let the filter settle
        out[n] = last(pag)[0] - 200
    assert out[6] > 1.2 * out[60]


def test_sensitivity_makes_the_cursor_travel_farther(pag, clock):
    travel = []
    for sens in (1, 4, 7, 10):
        pag.cursor = (200, SH // 2)
        pag.calls.clear()
        c = C.Controller(mode="relative")
        c.set_sensitivity(sens)
        drive(c, clock, sweep(0.5, 0.52, 15))
        travel.append(last(pag)[0] - 200)
    assert travel == sorted(travel) and travel[-1] > 2 * travel[0]


def test_equal_hand_movement_gives_equal_pixel_movement_on_both_axes(pag, clock):
    # 4:3 camera: 0.03 of the width right is 0.03*640 px, so the same distance down is 0.04 of the height
    c = C.Controller(mode="relative"); c.cam_aspect = 4 / 3
    drive(c, clock, sweep(0.5, 0.53, 15))
    dx = last(pag)[0] - SW // 2
    pag.cursor = (SW // 2, SH // 2); pag.calls.clear()
    c2 = C.Controller(mode="relative"); c2.cam_aspect = 4 / 3
    drive(c2, clock, [(0.5, 0.6 + 0.04 * i / 14) for i in range(15)])
    dy = last(pag)[1] - SH // 2
    assert dx == pytest.approx(dy * SW / SW, rel=0.25)


def test_cursor_never_leaves_the_screen(ctl, pag, clock):
    drive(ctl, clock, sweep(0.1, 0.9, 40))
    drive(ctl, clock, sweep(0.9, 0.1, 40, y=0.1))
    for m in pag.of("move"):
        assert 0 <= m[1] <= SW - 1 and 0 <= m[2] <= SH - 1


# ------------------------------------------------------------ clutching like a mouse
def test_hand_leaving_the_grip_does_not_move_or_jump_the_cursor(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.52, 10))
    here = last(pag)
    n = len(pag.of("move"))
    drive(ctl, clock, sweep(0.52, 0.2, 10), gesture="NONE")      # hand carried elsewhere
    assert len(pag.of("move")) == n
    drive(ctl, clock, [(0.2, 0.6)] * 10)                          # back in the grip, far away
    assert last(pag) == here                                      # no jump to the new place


def test_cursor_continues_from_where_it_was_after_re_gripping(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.52, 10))
    here = last(pag)
    drive(ctl, clock, [(0.2, 0.6)] * 3, gesture="NONE")
    drive(ctl, clock, sweep(0.2, 0.21, 8))
    assert last(pag)[0] > here[0]


def test_reset_re_anchors_without_a_jump(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.52, 10))
    here = last(pag)
    ctl.reset()
    drive(ctl, clock, [(0.8, 0.3)] * 10)
    assert last(pag) == here


def test_clicking_lifts_the_mouse(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.52, 10))
    ctl.handle("LEFT_DOWN", hand(0.52))
    assert ctl.prev is None and ctl.pos is None


# ------------------------------------------------------------ click rewind in relative mode
def test_click_rewinds_in_relative_mode(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.53, 20))
    t0 = clock()
    before = last(pag)
    for _ in range(6):                                  # palm drifts while the finger lifts
        clock.tick(1 / 30)
        ctl.handle("MOVE", hand(0.53 + 0.01 * _))
    drifted = last(pag)
    ctl.handle("LEFT_DOWN", hand(0.6), anchor=t0)
    assert last(pag)[0] < drifted[0]
    assert abs(last(pag)[0] - before[0]) <= abs(drifted[0] - before[0]) * 0.2 + 5
    assert pag.of("click")


def test_movement_resumes_from_the_rewound_position(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.53, 20))
    t0 = clock()
    drive(ctl, clock, sweep(0.53, 0.58, 6))
    ctl.handle("LEFT_DOWN", hand(0.58), anchor=t0)
    rewound = last(pag)
    drive(ctl, clock, sweep(0.58, 0.59, 8))
    assert last(pag)[0] >= rewound[0]
    assert last(pag)[0] - rewound[0] < 600


# ------------------------------------------------------------ modes
def test_switching_mode_resets_state(ctl, pag, clock):
    drive(ctl, clock, sweep(0.5, 0.52, 10))
    ctl.set_mode("absolute")
    assert ctl.mode == "absolute" and ctl.prev is None
    ctl.set_mode("nonsense")
    assert ctl.mode == "absolute"


def test_unknown_mode_falls_back_to_relative():
    assert C.Controller(mode="warp").mode == "relative"


def test_absolute_mode_still_maps_hand_position_to_screen(pag, clock):
    c = C.Controller(mode="absolute")
    c.set_center((0.5, 0.6))
    c.set_sensitivity(5)
    for _ in range(30):
        clock.tick(1 / 30)
        c.handle("MOVE", hand(0.5, 0.6))
    x, y = last(pag)
    assert abs(x - SW / 2) < 100
    for _ in range(30):
        clock.tick(1 / 30)
        c.handle("MOVE", hand(0.6, 0.6))
    assert last(pag)[0] > x + 100            # hand right -> cursor right
