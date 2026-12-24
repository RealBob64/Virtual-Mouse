"""System-tray icon so the app can keep controlling the mouse while its window is hidden."""
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


class MouseTray(QSystemTrayIcon):
    def __init__(self, window, worker, icon):
        """
        Create the tray icon and its right-click menu:
          Show/Hide window | Pause/Resume | Recalibrate | Settings | Quit
        Wire each action to the matching method on `window` / `worker`.
        """
        super().__init__(icon)
        self.window = window
        self.worker = worker
        self.setToolTip("Virtual Mouse")

        self.menu = QMenu()  # keep a reference, or Qt may delete the menu
        show_action = self.menu.addAction("Show / Hide window")
        self.pause_action = self.menu.addAction("Pause")
        recalibrate_action = self.menu.addAction("Recalibrate")
        settings_action = self.menu.addAction("Settings...")
        self.menu.addSeparator()
        quit_action = self.menu.addAction("Quit")

        show_action.triggered.connect(self.toggle_window)
        self.pause_action.triggered.connect(self.window.toggle_worker)
        recalibrate_action.triggered.connect(self.window.calibrate)
        settings_action.triggered.connect(self.open_settings)
        quit_action.triggered.connect(self.window.quit_app)

        self.setContextMenu(self.menu)
        self.activated.connect(self.on_activated)

    def toggle_window(self):
        """Hide the window if it is showing, otherwise bring it to the front."""
        if self.window.isVisible():
            self.window.hide()
        else:
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()

    def open_settings(self):
        """Show the main window (the dialog needs a parent) and open the settings dialog."""
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.window.open_settings()

    def on_activated(self, reason):
        """Left/double-click on the tray icon: toggle showing the main window."""
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_window()

    def update_paused(self, paused):
        """Change the Pause/Resume menu text (and optionally the icon) to match the worker state."""
        self.pause_action.setText("Resume" if paused else "Pause")

    def notify(self, title, message):
        """Show a tray balloon notification (e.g. "Calibration finished")."""
        self.showMessage(title, message, QSystemTrayIcon.Information, 3000)
