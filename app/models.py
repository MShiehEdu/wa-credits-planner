"""Core data models for the WA Credits Planner engine.

Deliberately framework-free (plain dataclasses) so the engine can be unit-tested and
driven from hand-entered data, a transcript parser, or a UI interchangeably.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# Grade points (matches the WA transcript Grade Point Table). Loaded default;
# the authoritative copy is settings.json.
_GRADE_POINTS = {
    "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0,
    "C-": 1.7, "D+": 1.3, "D": 1.0, "E": 0.0, "F": 0.0,
}
NON_GPA_GRADES = {"P", "N", "CR", "NC", "S", "U", "W", "I", "V"}

COMPLETED = "completed"
IN_PROGRESS = "in_progress"
PLANNED = "planned"


@dataclass
class Course:
    full_title: str
    credits: float
    letter_grade: str = ""               # "A", "C+", "P", "" (planned), ...
    status: str = COMPLETED              # completed | in_progress | planned
    display_abbrev: str = ""
    subject: Optional[str] = None        # canonical subject key (english, math, ...)
    state_code: Optional[str] = None     # OSPI/CEDARS code; first 2 digits = subject
    designations: list[str] = field(default_factory=list)  # B, S, Q, A, R, ...
    language: Optional[str] = None       # for world language same-language checks
    flags: list[str] = field(default_factory=list)         # lab, algebra_based, ap, ...
    grade_level: Optional[int] = None
    term: str = ""
    school: str = ""
    # Optional explicit per-standard bucket assignment, e.g. {"wa_minimum": ["science"]}.
    satisfies_override: dict[str, list[str]] = field(default_factory=dict)
    manual: bool = False                 # hand-entered (vs parsed from a transcript)
    grade_guess: bool = False            # letter_grade was OCR-guessed (snapped) -> flag for review
    count_as_elective: bool = True       # advisor can exclude this course's overflow from electives
    # Planner-only fields (status == PLANNED):
    plan_year: Optional[int] = None      # grade level the planned course is slotted into
    plan_group: str = ""                 # planner subject group id
    off_block: bool = False              # earned off the 6-block schedule (Expedition/async/test)

    def __post_init__(self) -> None:
        if not self.display_abbrev:
            self.display_abbrev = self.full_title

    @property
    def code2(self) -> Optional[str]:
        return self.state_code[:2] if self.state_code else None

    @property
    def grade_points(self) -> Optional[float]:
        return _GRADE_POINTS.get(self.letter_grade.upper())

    @property
    def is_gpa_grade(self) -> bool:
        return self.letter_grade.upper() not in NON_GPA_GRADES and self.grade_points is not None

    @property
    def is_passing(self) -> bool:
        """Earned credit: any non-F letter, or a P/CR/S, or in-progress/planned."""
        if self.status in (IN_PROGRESS, PLANNED):
            return True
        g = self.letter_grade.upper()
        if g in {"P", "CR", "S"}:
            return True
        gp = self.grade_points
        return gp is not None and gp > 0.0

    @property
    def has_cadr_designation(self) -> bool:
        return "B" in self.designations

    @property
    def is_retake_candidate(self) -> bool:
        """Grade of D or below (<= D+ on the WA scale). Skip conditions are decided by a human."""
        gp = self.grade_points
        return self.status == COMPLETED and gp is not None and gp <= 1.3


@dataclass
class Student:
    name: str
    expected_grade_level: int
    ssid: str = ""                       # WA state student id (from transcript)
    transfer_status: str = "none"        # none | in_state | out_of_state | international
    entered_grade: Optional[int] = None
    gpa: Optional[float] = None
    courses: list[Course] = field(default_factory=list)
    # From the transcript "Additional State Requirements" block.
    non_credit: dict[str, str] = field(default_factory=dict)  # {"hsbp": "not_met", ...}
    school_of_record: str = ""
    grad_requirements_year: Optional[int] = None

    @property
    def entered_out_of_state_11_12(self) -> bool:
        return (
            self.transfer_status in ("out_of_state", "international")
            and (self.entered_grade or 0) >= 11
        )
