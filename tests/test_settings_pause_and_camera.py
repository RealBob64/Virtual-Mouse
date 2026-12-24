"""Opening settings must pause the app and then resume it; the camera must never be left dead."""
import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

import MouseCameras
import MouseWorker as W

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
FRAME = np.zeros((480, 640, 3), dtype=np.uint8)


# ------------------------------------------------------------ camera probing
def test_list_cameras_never_touches_the_skipped_camera(monkeypatch):
    opened = []

    def fake_capture(index, backend=None):
        opened.append(index)
        cap = MagicMock()
        cap.isOpened.return_value = True
        cap.read.return_value = (True, FRAME)
        return cap

    monkeypatch.setattr(MouseCameras, "cv2", SimpleNamespace(VideoCapture=fake_capture, CAP_DSHOW=700))
    found = MouseCameras.list_cameras(max_index=4, skip={0})
    assert 0 not in opened
    assert found == [1, 2, 3]


def test_list_cameras_without_skip_still_probes_everything(monkeypatch):
    opened = []

    def fake_capture(index, backend=None):
        opened.append(index)
        cap = MagicMock()
        cap.isOpened.return_value = False
        return cap

    monkeypatch.setattr(MouseCameras, "cv2", SimpleNamespace(VideoCapture=fake_capture, CAP_DSHOW=700))
    assert MouseCameras.list_cameras(max_index=3) == []
    assert opened == [0, 1, 2]


# ------------------------------------------------------------ worker survives camera trouble
class FakeVC:
    """A camera that plays back a script of read results, then stops the worker."""

    def __init__(self, worker, script):
        self.worker, self.script = worker, list(script)
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        if not self.script:
            self.worker.running = False
            return False, None
        ok = self.script.pop(0)
        return (ok, FRAME.copy()) if ok else (False, None)

    def release(self):
        self.released = True


@pytest.fixture
def worker(clock, monkeypatch):
    settings = SimpleNamespace(
        get=lambda key: {"camera_index": 0, "auto_calibrate": True}.get(key),
        load_calibration=lambda: None, save_calibration=lambda c: None)
    w = W.MouseWorker(settings)
    ctx = MagicMock()
    ctx.__enter__.return_value = SimpleNamespace(
        process=lambda img: SimpleNamespace(multi_hand_landmarks=None))
    w.mp_hands = SimpleNamespace(Hands=lambda **kw: ctx, HAND_CONNECTIONS=None)
    fake_cv2 = MagicMock()
    fake_cv2.flip = lambda f, code: f
    fake_cv2.cvtColor = lambda f, code: f
    monkeypatch.setattr(W, "cv2", fake_cv2)
    return w


def status(w):
    return [m[0] for m in w.status_ready.emitted]


def test_a_few_bad_reads_do_not_kill_the_worker(worker, monkeypatch):
    reopened = []
    monkeypatch.setattr(W, "open_camera", lambda i: reopened.append(i))
    worker.vc = FakeVC(worker, [True] * 3 + [False] * 5 + [True] * 4)
    worker.run()
    assert len(worker.frame_ready.emitted) == 7       # every good frame was processed
    assert reopened == []                             # no need to reopen for a short blip


def test_a_long_run_of_bad_reads_reopens_the_camera_and_carries_on(worker, monkeypatch):
    first = FakeVC(worker, [True] * 2 + [False] * (W.MouseWorker.READ_FAIL_LIMIT + 5))
    second = FakeVC(worker, [True] * 6)
    monkeypatch.setattr(W, "open_camera", lambda i: second)
    worker.vc = first
    worker.run()
    assert first.released
    assert worker.vc is second
    assert len(worker.frame_ready.emitted) == 2 + 6   # frames from before AND after the reconnect
    assert any("reconnecting" in m for m in status(worker))


def test_reconnect_that_fails_keeps_trying_instead_of_dying(worker, monkeypatch, clock):
    later = FakeVC(worker, [True] * 3)
    answers = iter([None, None, later])
    monkeypatch.setattr(W, "open_camera", lambda i: next(answers))
    worker.vc = FakeVC(worker, [False] * W.MouseWorker.READ_FAIL_LIMIT)

    original = worker.msleep
    def msleep(ms):                                    # let fake time pass so retries are due
        clock.tick(0.5)
        original(ms)
    worker.msleep = msleep
    worker.run()
    assert len(worker.frame_ready.emitted) == 3
    assert any("Camera connected" in m for m in status(worker))


def test_worker_with_no_camera_at_start_connects_when_one_appears(worker, monkeypatch):
    cam = FakeVC(worker, [True] * 4)
    monkeypatch.setattr(W, "open_camera", lambda i: cam)
    worker.vc = None
    worker.run()
    assert len(worker.frame_ready.emitted) == 4
    assert "Camera connected" in status(worker)


def test_no_camera_retries_are_rate_limited(worker, monkeypatch, clock):
    attempts = []
    monkeypatch.setattr(W, "open_camera", lambda i: attempts.append(clock()))
    worker.vc = None
    for _ in range(50):                               # 50 ticks of ~33 ms = 1.6 s of fake time
        clock.tick()
        worker._retry_camera()
    assert 1 <= len(attempts) <= 3


def test_paused_worker_does_not_grab_a_camera(worker, monkeypatch):
    attempts = []
    monkeypatch.setattr(W, "open_camera", lambda i: attempts.append(i))
    worker.vc = None
    worker.paused = True
    worker._retry_camera()
    assert attempts == []


# ------------------------------------------------------------ GUI: pause while settings is open
GUI_SCRIPT = textwrap.dedent('''
    import sys
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("SKIP"); sys.exit(0)
    from unittest.mock import MagicMock
    app = QApplication([])
    import MouseGUI as G

    vals = {"sensitivity": 5, "show_video": True, "camera_index": 0, "hotkey": "ctrl+alt+m"}
    settings = MagicMock(); settings.get.side_effect = lambda k: vals.get(k)
    worker = MagicMock(); worker.paused = False
    g = G.MouseGUI(worker, settings)
    seen = {}

    class Dlg:
        def __init__(self, s, parent): pass
        def exec(self):
            seen["paused"], seen["open"] = worker.paused, g.settings_open
            return 1

    G.SettingsDialog = Dlg
    g.open_settings()
    assert seen == {"paused": True, "open": True}, seen          # paused while open
    assert worker.paused is False and g.settings_open is False   # resumed afterwards
    worker.set_camera.assert_called_once_with(0)

    g.toggle_worker(); assert worker.paused is True              # user paused by hand...
    g.open_settings(); assert worker.paused is True              # ...stays paused after settings
    g.toggle_worker(); assert worker.paused is False

    class Dlg2(Dlg):
        def exec(self):
            g.toggle_worker(); g.toggle_worker()                 # hotkey pressed twice meanwhile
            seen["during"] = worker.paused
            return 0
    G.SettingsDialog = Dlg2
    g.open_settings()
    assert seen["during"] is True and worker.paused is False

    class Dlg3(Dlg):
        def exec(self): raise RuntimeError("boom")
    G.SettingsDialog = Dlg3
    try:
        g.open_settings()
    except RuntimeError:
        pass
    assert worker.paused is False and g.settings_open is False   # an error can't leave it frozen
    print("OK")
''')


def test_settings_dialog_pauses_then_always_resumes():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=SRC)
    r = subprocess.run([sys.executable, "-c", GUI_SCRIPT], env=env, cwd=SRC,
                       capture_output=True, text=True, timeout=120)
    if r.stdout.strip() == "SKIP":
        pytest.skip("PySide6 not installed")
    assert r.returncode == 0 and r.stdout.strip() == "OK", r.stdout + r.stderr
