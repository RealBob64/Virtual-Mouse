import textwrap
import time

import cv2
import mediapipe as mp
from PySide6.QtCore import QThread, Signal

import MouseController
from MouseSmoother import LandmarkSmoother
import MouseRecognizer
from MouseCalibrator import Calibrator
from MouseCameras import open_camera


def _put_text(frame, text, y, scale=0.6):
    """Draw text on the camera picture, wrapped onto several lines so nothing is cut off at
    the right edge. Returns the y of the last line drawn (so the next text can go below it)."""
    chars = max(20, int((frame.shape[1] - 24) / (17 * scale)))     # roughly how many fit
    for line in textwrap.wrap(text, chars) or [""]:
        cv2.putText(frame, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(frame, line, (10, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)
        y += int(38 * scale)
    return y - int(38 * scale)


class MouseWorker(QThread):
    frame_ready = Signal(object)
    gesture_ready = Signal(str)
    status_ready = Signal(str)

    CLICK_FLASH = 0.4  # seconds a click stays visible in the UI
    READ_FAIL_LIMIT = 30   # failed reads in a row (~1 s) before the camera is reopened
    RETRY_SECONDS = 1.0    # how often a missing camera is tried again

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.running = True
        self.paused = False

        self._camera_index = settings.get("camera_index")
        self.vc = open_camera(self._camera_index)  # None if it couldn't be opened
        self._read_failures = 0
        self._next_retry = 0.0

        self.mp_drawing = mp.solutions.drawing_utils
        self.mp_hands = mp.solutions.hands

        mode = settings.get("movement_mode")
        self.controller = MouseController.Controller(
            mode=mode if mode in ("relative", "absolute") else "relative")
        sens = settings.get("sensitivity")
        if sens is not None:
            self.controller.set_sensitivity(sens)
        self.recognizer = MouseRecognizer.Recognizer()
        self.smoother = LandmarkSmoother()

        # calibrate on launch, unless auto_calibrate is off and a saved calibration exists
        self.calibrator = Calibrator()
        saved = settings.load_calibration()
        if saved is not None and not settings.get("auto_calibrate"):
            self.recognizer.set_calibration(saved)
            self.controller.set_center(saved.center)
            self.calibrator = None
        self._flash = ("", 0.0)
        self._pending_camera = None  # camera index requested by set_camera()
        self._pending_mode = None    # movement mode requested by set_movement_mode()

    # ---- called from the GUI thread ----
    def set_camera(self, index):
        """Ask the worker to switch to camera `index`. The thread does the actual swap."""
        self._pending_camera = index

    def set_movement_mode(self, mode):
        """Ask the worker to switch between 'relative' and 'absolute' movement."""
        if mode in ("relative", "absolute"):
            self._pending_mode = mode

    def request_calibration(self):
        self.calibrator = Calibrator()

    def set_sensitivity(self, value):
        self.controller.set_sensitivity(value)

    def stop(self):
        self.running = False

    # ---- thread ----
    def _apply_pending_camera(self):
        """Runs on the worker thread: perform the switch that set_camera() asked for."""
        index = self._pending_camera
        if index is None:
            return
        self._pending_camera = None
        self._camera_index = index
        self._read_failures = 0

        if self.vc is not None:
            self.vc.release()
        self.vc = open_camera(index)
        if self.vc is None:
            self.status_ready.emit(f"Camera {index} not available - pick another in Settings")
        else:
            self.status_ready.emit(f"Switched to camera {index}")

    def _retry_camera(self):
        """No camera right now: try again every RETRY_SECONDS (unless paused)."""
        now = time.monotonic()
        if self.paused or now < self._next_retry:
            return
        self._next_retry = now + self.RETRY_SECONDS
        self.vc = open_camera(self._camera_index)
        if self.vc is not None:
            self._read_failures = 0
            self.status_ready.emit("Camera connected")

    def _camera_read_failed(self):
        """One bad frame is normal; a long run of them means the camera needs reopening."""
        self._read_failures += 1
        if self._read_failures < self.READ_FAIL_LIMIT:
            self.msleep(10)
            return
        self._read_failures = 0
        self.status_ready.emit("Camera stopped responding - reconnecting...")
        self.vc.release()
        self.vc = open_camera(self._camera_index)   # None -> _retry_camera keeps trying

    def run(self):
        if self.vc is None:
            self.status_ready.emit("Camera not available - check it isn't in use by another app")

        with self.mp_hands.Hands(
            max_num_hands=1,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.5
        ) as hands:

            while self.running:
                self._apply_pending_camera()
                mode, self._pending_mode = self._pending_mode, None
                if mode is not None:
                    self.controller.set_mode(mode)
                if self.vc is None:
                    self._retry_camera()
                    self.msleep(30)
                    continue
                if self.paused:
                    self.msleep(30)
                    continue

                read_success, frame = self.vc.read()
                if not read_success:
                    self._camera_read_failed()
                    continue
                self._read_failures = 0

                frame = cv2.flip(frame, 1)
                h, w = frame.shape[:2]
                self.controller.cam_aspect = w / h
                self.recognizer.cam_aspect = w / h
                results = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                now = time.monotonic()

                landmarks = None
                if results.multi_hand_landmarks:
                    hand_landmarks = results.multi_hand_landmarks[0]
                    landmarks = self.smoother.smooth(
                        [(lm.x, lm.y, lm.z) for lm in hand_landmarks.landmark], now)
                    for lm, (x, y, z) in zip(hand_landmarks.landmark, landmarks):
                        lm.x, lm.y, lm.z = x, y, z      # draw the steadied points too
                    self.mp_drawing.draw_landmarks(
                        frame, hand_landmarks, self.mp_hands.HAND_CONNECTIONS)

                calibrator = self.calibrator
                if calibrator is not None:
                    gesture = self._calibrate(calibrator, landmarks, frame, now)
                else:
                    gesture = self._control(landmarks, now)

                self.frame_ready.emit(frame)
                self.gesture_ready.emit(gesture)

        if self.vc is not None:
            self.vc.release()

    def _calibrate(self, calibrator, landmarks, frame, now):
        if calibrator.t0 is None:
            calibrator.start(now)
            self.status_ready.emit("Calibrating...")

        h, w = frame.shape[:2]
        calibrator.aspect = w / h
        finished = calibrator.update(landmarks, now)
        notice = calibrator.pop_notice()
        if notice and not finished:
            self.status_ready.emit(notice)   # a section was accepted, or has to be redone
        if finished:
            self.calibrator = None
            self.recognizer.set_calibration(calibrator.calibration)
            self.controller.set_center(calibrator.calibration.center)
            self.controller.reset()
            self.settings.save_calibration(calibrator.calibration)
            self.status_ready.emit("Calibrated - move your hand to control the mouse")
            return "NONE"

        last_y = _put_text(frame, calibrator.message(now), 28)
        progress = calibrator.progress(now)
        cv2.rectangle(frame, (10, h - 24), (w - 10, h - 10), (80, 80, 80), 1)
        cv2.rectangle(frame, (10, h - 24), (10 + int((w - 20) * progress), h - 10), (0, 200, 0), -1)
        if landmarks is None:
            _put_text(frame, "No hand detected", last_y + 30)
        return "CALIBRATING"

    def _control(self, landmarks, now):
        if landmarks is None:
            if self.recognizer.no_hand(now):     # gone for good, not just a dropped frame
                self.controller.reset()
            return "NONE"

        gesture = self.recognizer.get_gesture(landmarks)
        self.controller.handle(gesture, landmarks, self.recognizer.scroll_delta,
                               anchor=self.recognizer.click_anchor)

        if gesture in ("LEFT_DOWN", "RIGHT_DOWN"):
            self._flash = (gesture, now + self.CLICK_FLASH)
        elif now < self._flash[1]:
            return self._flash[0]
        return gesture
