"""WA Credits Planner -- offline desktop app entry point."""
import sys


def _preload_vc_runtime() -> None:
    """Load a modern VC++ runtime BEFORE PyQt6 does. PyQt6 ships an OLDER msvcp140/vcruntime140
    (in its Qt6/bin); if that lands on the DLL search path first, onnxruntime's native module
    fails to initialize and OCR breaks. Loading the newer runtime first (the bundled copy when
    frozen, else the system copy) locks the compatible version into the process. This covers
    running from source; rthook_vcruntime.py does the same, earlier, for the packaged build.
    No-op off Windows."""
    if not sys.platform.startswith("win"):
        return
    import ctypes
    import os
    base = getattr(sys, "_MEIPASS", "")
    for name in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        target = os.path.join(base, name) if base else name  # bundled copy, else system search
        try:
            ctypes.WinDLL(target)
        except OSError:
            pass


_preload_vc_runtime()


def _selftest() -> int:
    """`WACreditsPlanner.exe --selftest`: verify bundled config + OCR engine, write a log.

    Loads the requirement standards, then imports and INSTANTIATES the OCR engine (which
    loads the ONNX models). Used to confirm a packaged build is healthy without opening the
    GUI. Result is written next to the log so a counselor can send it back if OCR misbehaves."""
    from app.paths import user_data_dir

    lines = []
    ok = True
    try:
        from app.ui.state import AppState
        s = AppState()
        lines.append(f"config OK: {s.wa.label[:40]}... / {s.cadr.label[:40]}...")
    except Exception as exc:  # noqa: BLE001
        ok = False; lines.append(f"config FAILED: {exc!r}")
    try:
        from app.parsing.ocr import ocr_available, _engine_instance
        if ocr_available():
            _engine_instance()  # loads the ONNX models -- the real test of model bundling
            lines.append("OCR OK: engine + ONNX models loaded")
        else:
            from app.parsing.ocr import unavailable_hint
            ok = False; lines.append("OCR FAILED:\n" + unavailable_hint())
    except Exception as exc:  # noqa: BLE001
        ok = False; lines.append(f"OCR FAILED: {exc!r}")

    report = ("PASS" if ok else "FAIL") + "\n" + "\n".join(lines) + "\n"
    log = user_data_dir() / "selftest.log"
    log.write_text(report, encoding="utf-8")
    print(report)
    return 0 if ok else 1


def main() -> None:
    if "--selftest" in sys.argv:
        sys.exit(_selftest())

    from PyQt6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow
    from app.ui.prefs import load_prefs
    from app.ui.theme import build_stylesheet

    app = QApplication(sys.argv)
    prefs = load_prefs()
    app.setStyleSheet(build_stylesheet(prefs["dark"], prefs["font_pt"]))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
