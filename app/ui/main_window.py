"""Main window: header bar + Courses / Analysis / Config tabs sharing one AppState."""
from __future__ import annotations

from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                             QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from ..export.report import export_docx
from .analysis_tab import AnalysisTab
from .courses_tab import CoursesTab
from .prefs import load_prefs
from .settings_tab import SettingsTab
from .state import AppState
from .theme import build_stylesheet


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WA Credits Planner")
        self.resize(1060, 760)
        self.state = AppState()

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header.setObjectName("HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 12, 20, 12)
        col = QVBoxLayout()
        title = QLabel("WA Credits Planner"); title.setObjectName("AppTitle")
        sub = QLabel("Washington graduation + CADR analysis · offline / FERPA-safe")
        sub.setObjectName("AppSub")
        col.addWidget(title); col.addWidget(sub)
        hl.addLayout(col)
        hl.addStretch(1)
        export_btn = QPushButton("Export plan (.docx)"); export_btn.setObjectName("Ghost")
        export_btn.clicked.connect(self._export)
        hl.addWidget(export_btn)
        root.addWidget(header)

        tabs = QTabWidget()
        tabs.addTab(CoursesTab(self.state), "Courses")
        tabs.addTab(AnalysisTab(self.state), "Analysis")
        tabs.addTab(SettingsTab(self.apply_theme), "Config")
        root.addWidget(tabs)

        self.setCentralWidget(central)

    def _export(self) -> None:
        if not self.state.student:
            QMessageBox.information(self, "No student", "Load or enter a student first.")
            return
        safe = "".join(c for c in self.state.student.name if c.isalnum() or c in " -_").strip()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export graduation plan", f"{safe or 'student'} - WA plan.docx",
            "Word files (*.docx)")
        if not path:
            return
        try:
            export_docx(self.state, path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export error", str(exc))
            return
        self._reveal(path)

    def _reveal(self, path: str) -> None:
        """Open the file's folder (selecting it) so the user can drag it to Drive."""
        import os
        import subprocess
        import sys
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path])
            else:
                from PyQt6.QtCore import QUrl
                from PyQt6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        except Exception:  # noqa: BLE001 -- revealing is best-effort
            QMessageBox.information(self, "Exported", f"Saved:\n{path}")

    def apply_theme(self, prefs: dict) -> None:
        app = QApplication.instance()
        if app:
            app.setStyleSheet(build_stylesheet(prefs["dark"], prefs["font_pt"]))
        # Analysis text uses explicit sizes (it can't inherit QSS px), so re-render it.
        self.state.notify()
