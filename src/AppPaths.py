import os
import sys
"""Where files live, both when running from source and when packaged with PyInstaller."""


def resource_path(relative):
    """
    Return the absolute path of a bundled read-only file (icons, etc.).
    - When frozen by PyInstaller, files are unpacked to sys._MEIPASS, so join relative to that.
    - When running from source, join relative to the project root (the folder above src/).
    Use this for anything under assets/.
    """
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def user_data_dir():
    """
    Return (and create if missing) the per-user writable folder for this app,
    e.g. %APPDATA%\\VirtualMouse on Windows. Settings and logs go here, NOT next to the .exe,
    because the install folder may be read-only.
    """
    app_data = os.environ.get("APPDATA")
    if app_data is None:
        app_data = os.path.expanduser("~")
    path = os.path.join(app_data, "VirtualMouse")
    os.makedirs(path, exist_ok=True)
    return path
