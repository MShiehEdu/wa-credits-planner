"""Shared application state: the current student + loaded config, with a change signal."""
from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from ..analyzer import analyze, capacity, core_retake_courses, enrich_with_catalog
from ..config import load_catalog, load_settings, load_standard
from ..models import Student


class AppState(QObject):
    changed = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.student: Optional[Student] = None
        self.wa = load_standard("wa_minimum.json")
        self.cadr = load_standard("cadr.json")
        self.catalog = load_catalog()
        self.settings = load_settings()

    def set_student(self, student: Optional[Student]) -> None:
        self.student = student
        if student:
            enrich_with_catalog(student.courses, self.catalog)
        self.changed.emit()

    def notify(self) -> None:
        self.changed.emit()

    def analyze_all(self):
        if not self.student:
            return None
        core_retakes = core_retake_courses(self.student, self.wa, self.catalog)
        no_credit = frozenset(id(c) for c in core_retakes)
        wa = analyze(self.student, self.wa, self.catalog, no_credit)
        cadr = analyze(self.student, self.cadr, self.catalog, no_credit)
        cap = capacity(self.student, wa, self.settings)
        return wa, cadr, cap, core_retakes
