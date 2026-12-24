# PyInstaller build recipe (Python syntax). Build with:  pyinstaller VirtualMouse.spec
#
# TODO - fill in an Analysis(...) / PYZ / EXE / COLLECT using the notes below:
#   entry script : src/app.py
#   pathex       : ['src']  (so `import MouseWorker` etc. resolve)
#   datas        : assets/ folder -> 'assets', plus mediapipe's model/data files
#                  (use PyInstaller.utils.hooks.collect_data_files('mediapipe'))
#   name         : 'VirtualMouse'
#   icon         : assets/icon.ico
#   console      : False  (windowed app; errors go to the log file, see MouseLogger)
#   mode         : one-folder (starts much faster than one-file; mediapipe is large)
