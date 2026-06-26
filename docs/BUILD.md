# Building & distributing WA Credits Planner

The app ships as a **standalone Windows folder** — counselors double-click `WACreditsPlanner.exe`.
No Python, no pip, no terminal. Python, PyQt6, PyMuPDF, python-docx, and the OCR engine
(rapidocr-onnxruntime + its ONNX models + onnxruntime) are all bundled.

## Build

```
pip install -r requirements.txt pyinstaller
pyinstaller build.spec --noconfirm --clean
```

Output: `dist/WACreditsPlanner/` (~350 MB; the OCR models + onnxruntime are large).
The exe is at `dist/WACreditsPlanner/WACreditsPlanner.exe`.

**Always pass `--clean`.** Incremental rebuilds (without `--clean`) have been observed to silently
drop bundled data files (the `config/*.json` and `cv2/config.py`), producing an app that launches
but fails to load standards or OCR. Always rebuild clean, then run `--selftest` (below) to confirm.

## Verify the build

`--selftest` loads the requirement standards and instantiates the OCR engine (loads the ONNX
models), writes the result to `%APPDATA%\WACreditsPlanner\selftest.log`, and exits 0 on pass:

```
dist\WACreditsPlanner\WACreditsPlanner.exe --selftest
```

A green run prints/logs `PASS` with `OCR OK: engine + ONNX models loaded`.

## Distribute

Zip `dist/WACreditsPlanner/` and send it. The counselor unzips anywhere and runs the exe.
First launch may be a few seconds (Windows SmartScreen / AV scanning the unsigned exe).

- **One-folder, not one-file** on purpose: one-file unpacks the OCR models + onnxruntime DLLs
  to a temp dir on every launch (slow start, AV-prone). One-folder launches fast.
- **Writable data** (UI prefs) goes to `%APPDATA%\WACreditsPlanner\`, never inside the app
  folder (which may sit under Program Files / be read-only).

## The one non-obvious gotcha: VC++ runtime conflict

PyQt6 bundles an **older** Visual C++ runtime (14.26) in `Qt6\bin`, and its PyInstaller hook
puts that dir on the DLL search path. onnxruntime 1.27's native module is built against a
**newer** runtime (14.40+) and fails to initialize (`WinError 1114`) if the old copy loads first.

This bites **both** the packaged app and running from source, so there are two coordinated fixes —
**don't remove either** or OCR breaks:
- Packaged: [`rthook_vcruntime.py`](../rthook_vcruntime.py) — a PyInstaller runtime hook (wired in
  `build.spec`'s `runtime_hooks`) force-loads the newest bundled `vcruntime140*.dll` / `msvcp140.dll`
  (14.44, in `_internal`) at startup, before Qt's old copy.
- From source: `main.py`'s `_preload_vc_runtime()` loads the system VC runtime before PyQt6 imports.

Both lock a modern runtime into the process first, so Qt and onnxruntime share it.

## OCR runs in the background

Reading a photo/scan transcript with OCR takes ~20–40s. It runs on a worker thread
([`courses_tab._load_path`](../app/ui/courses_tab.py)) behind a "Reading transcript…" progress
dialog, so the window never freezes. (onnxruntime inference is thread-safe once the VC-runtime
fixes above let its DLL load.)
