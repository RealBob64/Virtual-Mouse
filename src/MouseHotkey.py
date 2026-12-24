"""Global keyboard shortcut (works even when the app isn't focused). Needs the `keyboard` package."""
import logging

import keyboard
from PySide6.QtCore import QObject, Signal


class HotkeyListener(QObject):
    triggered = Signal()  # emitted on the Qt side whenever the hotkey is pressed

    def __init__(self, combo="ctrl+alt+m"):
        """Remember the key combo; don't register it until start() is called."""
        super().__init__()
        self.combo = combo
        self._handle = None  # what keyboard.add_hotkey gives back, needed to unregister

    def start(self):
        """
        Register the combo with the keyboard library. Its callback runs on another thread,
        so it should only emit `triggered` (Qt delivers the signal safely to the GUI thread).
        Returns True if the hotkey was registered, False if the combo was invalid.
        """
        self.stop()  # never register twice
        try:
            self._handle = keyboard.add_hotkey(self.combo, self.triggered.emit)
        except (ValueError, KeyError):
            logging.warning("Invalid hotkey %r", self.combo)
            self._handle = None
            return False
        return True

    def stop(self):
        """Unregister the hotkey. Call from the window's closeEvent."""
        if self._handle is not None:
            keyboard.remove_hotkey(self._handle)
            self._handle = None

    def set_combo(self, combo):
        """Change the shortcut at runtime (unregister the old one, register the new one)."""
        self.stop()
        self.combo = combo
        return self.start()
