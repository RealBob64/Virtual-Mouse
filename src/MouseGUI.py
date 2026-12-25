from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
    QPushButton, QSlider
)
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtCore import Qt
import cv2
#from MouseWidget import MouseWidget  # needs PyOpenGL; re-enable together with the 3D mouse
from MouseSettingsDialog import SettingsDialog


class MouseGUI(QWidget):
    # what the screen says for each internal gesture name (display only)
    GESTURE_NAMES = {
        "MOVE": "Move",
        "LEFT_UP": "Left Click", "LEFT_DOWN": "Left Click",
        "RIGHT_UP": "Right Click", "RIGHT_DOWN": "Right Click",
        "SCROLL": "Scroll",
        "CALIBRATING": "Calibrating",
        "NONE": "None",
    }

    def __init__(self, worker, settings):
        super().__init__()

        self.worker = worker
        self.settings = settings
        self.hotkey = None          # set by app.py (a MouseHotkey.HotkeyListener)
        self.tray = None            # set by app.py once the tray icon exists
        self.really_quit = False    # True only when the user chooses Quit
        self.settings_open = False  # the worker is paused while the settings dialog is up

        self.setWindowTitle("Virtual Mouse")

        # --- UI Elements ---
        self.video_label = QLabel("Starting camera...")
        self.video_label.setObjectName("video")
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setMinimumSize(660, 500)
        self.gesture_label = QLabel("Gesture: None")
        self.gesture_label.setObjectName("chip")
        self.status_label = QLabel("Starting calibration...")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)

        #self.mouse3d = MouseWidget()
        #self.mouse3d.setMinimumSize(300, 300)

        # Controls
        self.toggle_button = QPushButton("Pause")
        self.toggle_button.clicked.connect(self.toggle_worker)

        self.calibrate_button = QPushButton("Calibrate")
        self.calibrate_button.setObjectName("primary")
        self.calibrate_button.setCursor(Qt.PointingHandCursor)
        self.toggle_button.setCursor(Qt.PointingHandCursor)
        self.calibrate_button.clicked.connect(self.calibrate)

        self.settings_button = QPushButton("Settings")
        self.settings_button.setCursor(Qt.PointingHandCursor)
        self.settings_button.clicked.connect(self.open_settings)

        self.sensitivity_slider = QSlider(Qt.Horizontal)
        self.sensitivity_slider.setMinimum(1)
        self.sensitivity_slider.setMaximum(10)
        self.sensitivity_slider.setValue(self.settings.get("sensitivity"))
        self.sensitivity_slider.setFixedWidth(170)
        self.sensitivity_value = QLabel(str(self.sensitivity_slider.value()))   # just shows the number
        self.sensitivity_value.setObjectName("value")
        self.sensitivity_slider.valueChanged.connect(lambda v: self.sensitivity_value.setText(str(v)))
        self.sensitivity_slider.valueChanged.connect(self.update_sensitivity)
        self.sensitivity_slider.sliderReleased.connect(self.save_sensitivity)

        # --- Layouts ---
        main_layout = QVBoxLayout()
        main_layout.setContentsMargins(24, 20, 24, 24)
        main_layout.setSpacing(16)

        title = QLabel("Virtual Mouse")
        title.setObjectName("title")
        subtitle = QLabel("Control your computer with your hand")
        subtitle.setObjectName("subtitle")
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header = QHBoxLayout()
        header.addLayout(title_box)
        header.addStretch(1)
        header.addWidget(self.gesture_label, 0, Qt.AlignVCenter)

        top_layout = QHBoxLayout()
        top_layout.addWidget(self.video_label)
        #top_layout.addWidget(self.mouse3d)

        sens_caption = QLabel("Sensitivity")
        sens_caption.setObjectName("caption")
        controls_layout = QHBoxLayout()
        controls_layout.setSpacing(10)
        controls_layout.addWidget(self.toggle_button)
        controls_layout.addWidget(self.calibrate_button)
        controls_layout.addWidget(self.settings_button)
        controls_layout.addStretch(1)
        controls_layout.addWidget(sens_caption)
        controls_layout.addWidget(self.sensitivity_slider)
        controls_layout.addWidget(self.sensitivity_value)

        main_layout.addLayout(header)
        main_layout.addLayout(top_layout, 1)
        main_layout.addWidget(self.status_label)
        main_layout.addLayout(controls_layout)

        self.setLayout(main_layout)

        # --- Connections ---
        self.worker.frame_ready.connect(self.update_frame)
        self.worker.gesture_ready.connect(self.update_gesture)
        self.worker.status_ready.connect(self.update_status)
        self.worker.set_sensitivity(self.sensitivity_slider.value())

        self.running = True

    def update_frame(self, frame):
        if not self.settings.get("show_video"):
            return
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape

        image = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(image)

        self.video_label.setPixmap(pixmap)

    def update_gesture(self, gesture):
        self.gesture_label.setText(f"Gesture: {self.GESTURE_NAMES.get(gesture, gesture)}")

        # update 3D mouse
        #self.mouse3d.update_state(gesture)

    # --- Controls ---
    def toggle_worker(self):
        self.running = not self.running
        self.worker.paused = (not self.running) or self.settings_open
        self.toggle_button.setText("Pause" if self.running else "Resume")
        if self.tray is not None:
            self.tray.update_paused(not self.running)

    def calibrate(self):
        if not self.running:
            self.toggle_worker()
        self.worker.request_calibration()

    def update_status(self, text):
        self.status_label.setText(text)

    def update_sensitivity(self, value):
        self.worker.set_sensitivity(value)
        if not self.sensitivity_slider.isSliderDown():  # keyboard / click changes: save now
            self.settings.set("sensitivity", value)

    def save_sensitivity(self):
        """Called when the mouse lets go of the slider: save once instead of on every tick."""
        self.settings.set("sensitivity", self.sensitivity_slider.value())

    def open_settings(self):
        """Show the settings dialog and apply the results if the user pressed OK."""
        self.settings_open = True
        self.worker.paused = True             # pause while the dialog is open...
        try:
            dialog = SettingsDialog(self.settings, self)
            accepted = dialog.exec()
        finally:                              # ...and always resume, however it was closed
            self.settings_open = False
            self.worker.paused = not self.running
        if accepted:
            self.worker.set_camera(self.settings.get("camera_index"))
            self.worker.set_movement_mode(self.settings.get("movement_mode"))
            self.sensitivity_slider.setValue(self.settings.get("sensitivity"))
            if self.hotkey is not None:
                if not self.hotkey.set_combo(self.settings.get("hotkey")):
                    self.status_label.setText("That hotkey isn't valid - try something like ctrl+alt+m")
            if not self.settings.get("show_video"):
                self.video_label.clear()

    def quit_app(self):
        """Really close the app (used by the tray's Quit item)."""
        self.really_quit = True
        self.close()
        QApplication.quit()  # needed: with a tray, closing the last window doesn't quit

    def closeEvent(self, event):
        if self.tray is not None and not self.really_quit:
            self.hide()          # keep running in the tray
            event.ignore()
            return
        self.worker.stop()
        self.worker.wait()
        event.accept()