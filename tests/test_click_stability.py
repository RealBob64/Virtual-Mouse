"""When you click, your whole hand moves a little. The click must still land on the spot
you were aiming at."""
import statistics

import pytest

import MouseController as C
from conftest import make_hand
from humansim import click_accuracy


def pct(errs, q):
    return errs[min(len(errs) - 1, int(q * len(errs)))]


@pytest.mark.parametrize("push", [0.0, 0.02, 0.04])
def test_click_lands_on_the_aimed_spot_even_when_the_hand_jolts(clock, pag, push):
    errs, missed = click_accuracy(clock, pag, push=push)
    assert missed <= 2
    assert statistics.median(errs) <= 20       # px; a typical button is 60+ px wide
    assert pct(errs, 0.9) <= 40


def test_a_bigger_jolt_does_not_make_the_click_worse(clock, pag):
    calm, _ = click_accuracy(clock, pag, push=0.0)
    jolt, _ = click_accuracy(clock, pag, push=0.04)
    assert statistics.median(jolt) <= statistics.median(calm) + 8


def test_it_also_holds_for_noisy_tracking(clock, pag):
    errs, missed = click_accuracy(clock, pag, push=0.03, noise=0.07, glitch=0.04, seeds=range(6))
    assert missed <= 4
    assert statistics.median(errs) <= 25


def test_absolute_mode_is_also_stable(clock, pag):
    errs, missed = click_accuracy(clock, pag, push=0.03, mode="absolute")
    assert missed <= 2 and statistics.median(errs) <= 20


# ------------------------------------------------------------ the rewind itself
def feed(c, clock, pts, dt=1 / 30):
    for x, y in pts:
        clock.tick(dt)
        c.handle("MOVE", make_hand(x=x, y=y))


def test_click_goes_back_to_where_the_cursor_was_holding_still(clock, pag):
    pag.cursor = (500, 500)
    c = C.Controller(mode="relative")
    feed(c, clock, [(0.5 + 0.004 * i, 0.6) for i in range(15)])       # aim: move right...
    feed(c, clock, [(0.5 + 0.004 * 14, 0.6)] * 12)                    # ...and stop
    aimed = pag.cursor
    t_still_end = clock()
    feed(c, clock, [(0.556 + 0.006 * i, 0.6 + 0.004 * i) for i in range(1, 8)])   # hand jolts
    assert pag.cursor[0] > aimed[0] + 30
    # the finger only becomes visible ~0.1 s after the jolt started
    c.handle("LEFT_DOWN", make_hand(), anchor=t_still_end + 0.1)
    assert abs(pag.cursor[0] - aimed[0]) <= 12 and abs(pag.cursor[1] - aimed[1]) <= 12
    assert pag.of("click")


def test_click_while_still_sweeping_uses_the_position_at_the_anchor(clock, pag):
    pag.cursor = (300, 500)
    c = C.Controller(mode="relative")
    feed(c, clock, [(0.5 + 0.003 * i, 0.6) for i in range(20)])       # never stops
    anchor = clock() - 0.1
    here = pag.cursor
    c.handle("LEFT_DOWN", make_hand(), anchor=anchor)
    assert pag.cursor[0] < here[0]                                    # went back a little
    assert pag.cursor[0] > 300                                        # but not to the start


def test_rewind_never_goes_back_further_than_the_limit(clock, pag):
    pag.cursor = (300, 500)
    c = C.Controller(mode="relative")
    feed(c, clock, [(0.5, 0.6)] * 20)                                 # still, long ago
    feed(c, clock, [(0.5 + 0.003 * i, 0.6) for i in range(1, 40)])    # then a long sweep
    anchor = clock() - 0.1
    c.handle("LEFT_DOWN", make_hand(), anchor=anchor)
    assert pag.cursor[0] > 300 + 100
