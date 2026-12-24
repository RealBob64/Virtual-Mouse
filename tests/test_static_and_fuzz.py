import glob
import os
import py_compile
import random
from collections import Counter

import pytest

from test_recognizer import Session

SRC = os.path.join(os.path.dirname(__file__), "..", "src")


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(SRC, "*.py"))))
def test_every_source_file_compiles(path, tmp_path):
    py_compile.compile(path, cfile=str(tmp_path / "x.pyc"), doraise=True)


def test_gui_wires_every_worker_api_that_exists():
    """GUI (needs Qt, not importable here) must only call worker members that exist."""
    import ast
    import MouseWorker
    tree = ast.parse(open(os.path.join(SRC, "MouseGUI.py")).read())
    used = {n.attr for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute)
            and n.value.attr == "worker"}
    for name in used:
        assert hasattr(MouseWorker.MouseWorker, name) or name in (
            "running", "paused", "wait", "frame_ready", "gesture_ready", "status_ready"), name


def random_user(rng):
    ring = rng.uniform(0.8, 1.6)
    return dict(index=rng.uniform(0.95, 1.75), middle=rng.uniform(0.95, 1.75),
                ring=ring, pinky=ring - rng.uniform(0.05, 0.2), thumb=rng.uniform(0.6, 1.6))


@pytest.mark.parametrize("seed", range(200))
def test_fuzz_random_users_calibrate_then_click_without_false_positives(clock, seed):
    rng = random.Random(seed)
    s = Session(clock, rest=random_user(rng), rot=rng.uniform(-1.5, 1.5),
                scale=rng.uniform(0.5, 2.5), noise=rng.uniform(0, 0.002), seed=seed,
                pos=(rng.uniform(0.3, 0.7), rng.uniform(0.4, 0.8)))
    quiet = Counter(s.run(150))
    assert quiet["LEFT_DOWN"] + quiet["RIGHT_DOWN"] + quiet["SCROLL"] == 0
    assert quiet["MOVE"] >= 140
    for finger, tag in (("left", "LEFT_DOWN"), ("right", "RIGHT_DOWN")):
        for _ in range(3):
            assert Counter(s.tap(finger, hold=rng.randint(8, 25),
                                 depth=rng.uniform(0.3, 0.6)))[tag] == 1
