"""Standalone (no GUI) runner. Guided calibration, then controls the mouse. Esc quits."""
import time

import cv2
import mediapipe as mp

import MouseController
import MouseRecognizer
from MouseCalibrator import Calibrator

vc = cv2.VideoCapture(0)

mp_drawing = mp.solutions.drawing_utils
mp_hands = mp.solutions.hands

controller = MouseController.Controller()
recognizer = MouseRecognizer.Recognizer()
calibrator = Calibrator()

with mp_hands.Hands(max_num_hands=1, min_detection_confidence=0.7, min_tracking_confidence=0.5) as hands:
    while vc.isOpened():
        read_success, frame = vc.read()
        if not read_success:
            break

        frame = cv2.flip(frame, 1)
        recognizer.cam_aspect = frame.shape[1] / frame.shape[0]
        controller.cam_aspect = recognizer.cam_aspect
        results = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        now = time.monotonic()

        landmarks = None
        if results.multi_hand_landmarks:
            hand_landmarks = results.multi_hand_landmarks[0]
            landmarks = [(lm.x, lm.y, lm.z) for lm in hand_landmarks.landmark]
            mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)

        if calibrator is not None:
            if calibrator.t0 is None:
                calibrator.start(now)
            calibrator.aspect = frame.shape[1] / frame.shape[0]
            finished = calibrator.update(landmarks, now)
            notice = calibrator.pop_notice()
            if notice:
                print(notice)
            if finished:
                recognizer.set_calibration(calibrator.calibration)
                controller.set_center(calibrator.calibration.center)
                calibrator = None
            else:
                cv2.putText(frame, calibrator.message(now), (10, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        elif landmarks is not None:
            gesture = recognizer.get_gesture(landmarks)
            controller.handle(gesture, landmarks, recognizer.scroll_delta, anchor=recognizer.click_anchor)
            cv2.putText(frame, gesture, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        else:
            recognizer.reset()
            controller.reset()

        cv2.imshow('Video', frame)

        if cv2.waitKey(1) & 0xFF == 27:
            break

vc.release()
cv2.destroyAllWindows()
