"""Webcam discovery, so the user can pick which camera to use."""
import cv2

def list_cameras(max_index=5, skip=()):
    """
    Probe cv2.VideoCapture(0..max_index-1) and return a list of indices that open and
    deliver a frame. Release each capture right after testing. Called from the settings
    dialog (and may be slow, so consider calling it from a background thread).
    Indices in `skip` are not touched at all: opening a camera that the app is already
    using, even briefly, can break the running stream.
    """
    found = []
    for index in range(max_index):
        if index in skip:
            continue
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        try:
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    found.append(index)
        finally:
            cap.release()
    return found


def open_camera(index):
    """
    Open the camera at `index` (use the cv2.CAP_DSHOW backend on Windows for faster startup),
    set a sensible resolution (e.g. 640x480), and return the VideoCapture, or None on failure.
    MouseWorker should use this instead of calling cv2.VideoCapture(0) directly.
    """
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap.release()
        return None
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return cap
