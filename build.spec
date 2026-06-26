# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for WA Credits Planner.
#   Build:  pyinstaller build.spec
#   Output: dist/WACreditsPlanner/WACreditsPlanner.exe   (one-folder; double-click to run)
#
# One-FOLDER (not one-file) on purpose: the OCR engine ships big ONNX models + onnxruntime
# DLLs. One-file would unpack all of that to a temp dir on every launch (slow start, AV-prone).
# One-folder launches fast. To hand off: zip the dist/WACreditsPlanner folder.
from PyInstaller.utils.hooks import collect_all

# Read-only bundled data: requirement standards / catalog / settings, and the Word template.
datas = [('config', 'config'), ('assets', 'assets')]
binaries = []
hiddenimports = [
    'fitz', 'pymupdf', 'docx',
    'PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets',
    'cv2', 'PIL', 'yaml', 'six',          # rapidocr's runtime deps (lazy-imported)
]

# OCR: bundle the package + its ONNX model files, the onnxruntime DLLs, and numpy.
for pkg in ('rapidocr_onnxruntime', 'onnxruntime', 'numpy'):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    # Force the newest bundled VC++ runtime to load before Qt's older copy, else
    # onnxruntime's native module fails to initialize (WinError 1114). See rthook file.
    runtime_hooks=['rthook_vcruntime.py'],
    excludes=['tkinter', 'matplotlib', 'scipy', 'pandas', 'reportlab'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WACreditsPlanner',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                # UPX can corrupt onnxruntime / Qt DLLs -- leave off.
    console=False,            # GUI app: no console window.
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='WACreditsPlanner',
)
