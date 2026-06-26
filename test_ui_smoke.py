"""Headless smoke test of the UI (offscreen Qt). Verifies the widgets build and the
parser -> state -> analysis path works, including the reconcile subject-mapping."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from app.ui.analysis_tab import AnalysisTab  # noqa: E402
from app.ui.courses_tab import SUBJECT_MAP, CoursesTab  # noqa: E402
from app.ui.state import AppState  # noqa: E402
from app.parsing.wa_transcript import parse_transcript  # noqa: E402

JACK = r"C:\Users\guide\Downloads\School\Transcript- Derning, J (1).pdf"
KAHEA = r"C:\Users\guide\Downloads\Rec Letters\WA_T_2008_beyond_06162026 (5).pdf"


def english_earned(state):
    wa = state.analyze_all()[0]
    return next(b.earned for b in wa.buckets if b.id == "english")


def main():
    app = QApplication([])  # noqa: F841
    state = AppState()
    courses = CoursesTab(state)
    analysis = AnalysisTab(state)

    # Load Jack through the app path (parser defaults expected grade to 11).
    state.set_student(parse_transcript(JACK).student)
    courses._rebuild()
    assert state.student.expected_grade_level == 11
    wa, cadr, cap, retakes = state.analyze_all()
    print(f"[Jack] rows={courses.table.rowCount()} WA={wa.total_earned:g}/24 "
          f"verdict={cap.verdict} retakes={len(retakes)}")
    assert courses.table.rowCount() == 20
    assert cap.verdict == "tight"  # 13 needed - 12 blocks = 1 behind -> off track

    # Load Kahealani and exercise the reconcile mapping on an uncoded English course.
    state.set_student(parse_transcript(KAHEA).student)
    courses._rebuild()
    before = english_earned(state)
    mapped = 0
    for c in state.student.courses:
        if not c.state_code and "English" in c.full_title:
            c.satisfies_override = dict(SUBJECT_MAP["English"])
            mapped += 1
    state.notify()
    after = english_earned(state)
    print(f"[Kahea] uncoded English courses mapped={mapped}  English credit {before:g} -> {after:g}")
    assert after > before

    # Guided quick-entry: English 9 = Year (1.0), grade A -> english bucket 1.0.
    state.set_student(None)
    for slot in courses._guided_slots:
        if slot["title"] == "English 9":
            slot["unit"].setCurrentText("Quarter (0.25)")
            for g in slot["grades"]:  # four quarter grades -> 1.0 total
                g.setCurrentText("A")
            break
    eng = english_earned(state)
    print(f"[Guided] English 9 = 4x Quarter/A -> english bucket {eng:g}")
    assert abs(eng - 1.0) < 0.001

    # Manual D+ in a core course is flagged for retake and earns 0 credit.
    for slot in courses._guided_slots:
        if slot["title"] == "Math I":
            slot["unit"].setCurrentText("Year (1.0)")
            slot["grades"][0].setCurrentText("D+")
            break
    res2 = state.analyze_all()
    math = next(b for b in res2[0].buckets if b.id == "math")
    core = res2[3]
    print(f"[Guided] Math I D+ -> math earned {math.earned:g}, core retakes {len(core)}")
    assert math.earned == 0.0 and any("Math I" in c.full_title for c in core)

    # Planner: scheduling a course raises projected (planner remaining drops) but the top
    # "current/earned" state is untouched until the course is actually completed.
    from app.ui.planner import PlannerSection
    from app.models import PLANNED, Course as C2
    state.set_student(parse_transcript(JACK).student)
    r = state.analyze_all()
    ps = PlannerSection(state, r[0], r[1], r[3])
    assert ps.years == [11, 12]
    before = ps._rem(r[0], ["english"])
    state.student.courses.append(C2(full_title="AP English Literature", credits=1.0,
                                    status=PLANNED, plan_year=11, plan_group="english"))
    r2 = state.analyze_all()
    ps2 = PlannerSection(state, r2[0], r2[1], r2[3])
    earned = next(b.earned for b in r2[0].buckets if b.id == "english")
    after = ps2._rem(r2[0], ["english"])
    print(f"[Planner] english remaining {before:g}->{after:g}, top earned still {earned:g}, "
          f"yr11 classes {ps2._year_total(11)}")
    assert after == before - 1.0 and earned == 1.5 and ps2._year_total(11) == 1

    print("UI smoke test PASSED")


if __name__ == "__main__":
    main()
