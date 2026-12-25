"""Settings window opened from the main GUI or the tray menu."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QLineEdit, QSlider, QVBoxLayout,
)

from MouseCameras import list_cameras


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        """
        Build the form: camera dropdown, sensitivity slider, hotkey field,
        checkboxes (start minimized, auto-calibrate, show video), OK/Cancel buttons.
        `settings` is a MouseSettings.Settings instance used to fill the initial values.
        """
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(440)

        # --- widgets, filled with the current saved values ---
        self.camera_combo = QComboBox()
        self.populate_cameras()

        self.sensitivity_slider = QSlider(Qt.Horizontal)
        self.sensitivity_slider.setMinimum(1)
        self.sensitivity_slider.setMaximum(10)
        self.sensitivity_slider.setValue(settings.get("sensitivity"))

        self.movement_combo = QComboBox()
        self.movement_combo.addItem("Relative (like a mouse)", "relative")
        self.movement_combo.addItem("Absolute (hand position = screen position)", "absolute")
        self.movement_combo.setCurrentIndex(
            max(0, self.movement_combo.findData(settings.get("movement_mode"))))

        self.hotkey_edit = QLineEdit(settings.get("hotkey"))
        self.hotkey_edit.setPlaceholderText("e.g. ctrl+alt+m")

        self.start_minimized_box = QCheckBox("Start minimized to the tray")
        self.start_minimized_box.setChecked(settings.get("start_minimized"))

        self.auto_calibrate_box = QCheckBox("Calibrate on every launch")
        self.auto_calibrate_box.setChecked(settings.get("auto_calibrate"))

        self.show_video_box = QCheckBox("Show camera preview")
        self.show_video_box.setChecked(settings.get("show_video"))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        # --- layout ---
        form = QFormLayout()
        form.addRow("Camera:", self.camera_combo)
        form.addRow("Sensitivity:", self.sensitivity_slider)
        form.addRow("Movement:", self.movement_combo)
        form.addRow("Pause/resume hotkey:", self.hotkey_edit)

        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(18)
        layout = QVBoxLayout()
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(10)
        layout.addLayout(form)
        layout.addWidget(self.start_minimized_box)
        layout.addWidget(self.auto_calibrate_box)
        layout.addWidget(self.show_video_box)
        layout.addWidget(buttons)
        self.setLayout(layout)

    def populate_cameras(self):
        """Fill the camera dropdown using MouseCameras.list_cameras()."""
        current = self.settings.get("camera_index")
        indices = list_cameras(skip={current})   # never touch the camera that's running

        # The app is probably using the current camera right now, so the probe can't
        # open it and it would be missing from the list. Add it back.
        if current not in indices:
            indices.append(current)
            indices.sort()

        self.camera_combo.clear()
        for index in indices:
            self.camera_combo.addItem(f"Camera {index}", index)  # text shown, index stored

        self.camera_combo.setCurrentIndex(self.camera_combo.findData(current))

    def accept(self):
        """Write every widget's value back into `settings`, save, then close the dialog."""
        self.settings.set("camera_index", self.camera_combo.currentData())
        self.settings.set("sensitivity", self.sensitivity_slider.value())
        self.settings.set("movement_mode", self.movement_combo.currentData())
        self.settings.set("hotkey", self.hotkey_edit.text().strip().lower())
        self.settings.set("start_minimized", self.start_minimized_box.isChecked())
        self.settings.set("auto_calibrate", self.auto_calibrate_box.isChecked())
        self.settings.set("show_video", self.show_video_box.isChecked())
        super().accept()
