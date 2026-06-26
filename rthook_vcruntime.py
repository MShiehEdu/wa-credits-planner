# PyInstaller runtime hook -- runs before the main script and before Qt/onnxruntime load.
# Force the bundled NEWEST VC++ runtime (in _internal root) to load first, so it wins over
# the OLDER copy PyQt6 ships in Qt6/bin. onnxruntime's native module is built against a newer
# MSVC runtime; if Qt's old msvcp140.dll loads first, onnxruntime init fails (WinError 1114).
import os
import sys

if getattr(sys, "frozen", False):
    import ctypes
    base = getattr(sys, "_MEIPASS", "")
    for _name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        _p = os.path.join(base, _name)
        if os.path.isfile(_p):
            try:
                ctypes.WinDLL(_p)
            except OSError:
                pass
