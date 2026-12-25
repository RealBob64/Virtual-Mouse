# PyInstaller build recipe (Python syntax). Build with:  pyinstaller VirtualMouse.spec
import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

root = os.path.abspath(".")
icon = os.path.join(root, "assets", "icon.ico")

datas = collect_data_files("mediapipe")           # the hand-tracking model files
if os.path.isdir(os.path.join(root, "assets")):
    datas += [(os.path.join(root, "assets"), "assets")]
binaries = collect_dynamic_libs("mediapipe")

a = Analysis(
    [os.path.join(root, "src", "app.py")],
    pathex=[os.path.join(root, "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["keyboard"],
    excludes=["tkinter", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="VirtualMouse",
    console=False,                                # errors go to the log file (MouseLogger)
    icon=icon if os.path.exists(icon) else None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="VirtualMouse")
