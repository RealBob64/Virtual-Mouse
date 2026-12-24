import random
import statistics

import pytest

from conftest import make_hand
from MouseSmoother import LandmarkSmoother


def noisy(rng, x=0.5, y=0.6, amp=0.006):
    return [(px + rng.uniform(-amp, amp), py + rng.uniform(-amp, amp), pz + rng.uniform(-amp, amp))
            for px, py, pz in make_hand(x=x, y=y)]


def spread(seq):
    return statistics.pstdev(seq)


def test_jitter_on_a_still_hand_is_strongly_reduced():
    rng, sm = random.Random(3), LandmarkSmoother()
    raw, out = [], []
    for i in range(120):
        lm = noisy(rng)
        raw.append(lm[8][0])
        out.append(sm.smooth(lm, i / 30)[8][0])
    assert spread(out[30:]) < 0.45 * spread(raw[30:])


def test_a_fast_movement_is_followed_with_little_lag():
    sm = LandmarkSmoother()
    last = None
    for i in range(30):                       # hand sweeps 0.6 of the picture in 1 s
        last = sm.smooth(make_hand(x=0.2 + 0.02 * i), i / 30)
    target = make_hand(x=0.2 + 0.02 * 29)[0][0]
    assert abs(last[0][0] - target) < 0.04


def test_steady_hand_converges_to_the_true_position():
    sm = LandmarkSmoother()
    truth = make_hand()
    for i in range(60):
        out = sm.smooth(truth, i / 30)
    assert out[8] == pytest.approx(truth[8], abs=1e-6)


def test_old_positions_are_forgotten_after_the_hand_was_away():
    sm = LandmarkSmoother()
    sm.smooth(make_hand(x=0.2), 0.0)
    out = sm.smooth(make_hand(x=0.8), 2.0)
    assert out[0][0] == pytest.approx(make_hand(x=0.8)[0][0])


def test_output_keeps_21_points_of_three_coordinates():
    out = LandmarkSmoother().smooth(make_hand(), 0.0)
    assert len(out) == 21 and all(len(p) == 3 for p in out)


def test_reset_clears_the_history():
    sm = LandmarkSmoother()
    sm.smooth(make_hand(x=0.2), 0.0)
    sm.reset()
    assert sm.smooth(make_hand(x=0.8), 0.03)[0][0] == pytest.approx(make_hand(x=0.8)[0][0])
