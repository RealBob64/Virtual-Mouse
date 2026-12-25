import sys

from MouseLogger import setup_logging
setup_logging()

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle, QSystemTrayIcon
from AppPaths import resource_path
from MouseSettings import Settings
from MouseTray import MouseTray
from MouseWorker import MouseWorker
from MouseGUI import MouseGUI
from MouseHotkey import HotkeyListener
from MouseTheme import apply_theme

app = QApplication(sys.argv)
apply_theme(app)

settings = Settings()
worker = MouseWorker(settings)
window = MouseGUI(worker, settings)

hotkey = HotkeyListener(settings.get("hotkey"))
hotkey.triggered.connect(window.toggle_worker)
hotkey.start()
window.hotkey = hotkey
app.aboutToQuit.connect(hotkey.stop)

tray = None
if QSystemTrayIcon.isSystemTrayAvailable():
    icon = QIcon(resource_path("assets/icon.ico"))
    if icon.isNull():  # no icon.ico yet: fall back to a built-in Qt icon
        icon = app.style().standardIcon(QStyle.SP_ComputerIcon)
    app.setWindowIcon(icon)
    tray = MouseTray(window, worker, icon)
    window.tray = tray
    app.setQuitOnLastWindowClosed(False)  # keep running in the tray when the window closes
    worker.status_ready.connect(
        lambda text: tray.notify("Virtual Mouse", text)
        if text.startswith("Calibrated") and not window.isVisible() else None)
    tray.show()

window.resize(760, 740)
if tray is None or not settings.get("start_minimized"):
    window.show()

worker.start()

sys.exit(app.exec())
