"""Logging setup. A packaged windowed app has no console, so errors must go to a file."""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtWidgets import QApplication, QMessageBox

from AppPaths import user_data_dir


def setup_logging():
    """
    Configure the root logger once at startup:
      - rotating file handler writing to AppPaths.user_data_dir()/virtualmouse.log
      - also log to the console when running from source
    Also install sys.excepthook so uncaught exceptions are logged (and shown in a
    QMessageBox) instead of the app silently closing.
    """
    root = logging.getLogger()
    if root.handlers:           # already set up; don't add duplicate handlers
        return
    root.setLevel(logging.INFO)

    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    log_path = os.path.join(user_data_dir(), "virtualmouse.log")
    file_handler = RotatingFileHandler(
        log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    if not getattr(sys, "frozen", False):
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        root.addHandler(console)

    def handle_exception(exc_type, exc_value, exc_traceback):
        # Let Ctrl+C behave normally instead of showing an error dialog.
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return

        logging.critical("Uncaught exception",
                         exc_info=(exc_type, exc_value, exc_traceback))

        # Only show a dialog if the Qt app exists (an error during startup may come earlier).
        if QApplication.instance() is not None:
            QMessageBox.critical(
                None, "Virtual Mouse - unexpected error",
                f"{exc_type.__name__}: {exc_value}\n\nDetails were saved to:\n{log_path}")

    sys.excepthook = handle_exception