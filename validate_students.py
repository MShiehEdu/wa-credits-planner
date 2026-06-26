"""Validate the engine against real transcripts by hand-entering courses (no parser yet).

Run:  python validate_students.py
"""
from __future__ import annotations

from app.analyzer import analyze, capacity, core_retake_courses
from app.config import load_catalog, load_settings, load_standard
from app.models import COMPLETED, Course, Student


def C(title, credits, grade, code, desig="", abbrev="", flags=None):
    return Course(
        full_title=title, credits=credits, letter_grade=grade, status=COMPLETED,
        state_code=code, designations=list(desig), display_abbrev=abbrev or title,
        flags=flags or [],
    )


# --- Jack Derning: incoming transfer (Seattle), seeking grade 11 placement ---
jack = Student(
    name="Jack Derning", expected_grade_level=11, transfer_status="in_state",
    entered_grade=11, gpa=2.725, school_of_record="Chief Sealth International HS",
    grad_requirements_year=2028,
    non_credit={"hsbp": "not_met", "wa_state_history": "met", "grad_pathway": "not_met"},
    courses=[
        C("Chinese 1A", 0.5, "A", "24402", "B", "Chin 1A"),
        C("Chinese 1B", 0.5, "A-", "24402", "B", "Chin 1B"),
        C("Intro Lit Comp 9A", 0.5, "B-", "01053", "B", "Intro Lit 9A"),
        C("Algebra 1A", 0.5, "A", "02052", "B", "Alg 1A"),
        C("Personal Fitness", 0.5, "A-", "08113", "", "Pers Fit"),
        C("Physics A", 0.5, "A", "03151", "BQS", "Physics"),
        C("World History 1", 0.5, "D+", "04051", "B", "World Hist 1"),
        C("Chinese 2A", 0.5, "A-", "24403", "B", "Chin 2A"),
        C("Career Connect 1", 0.5, "D+", "22153", "", "Career Conn 1"),
        C("Intro Lit Comp 9B", 0.5, "B-", "01053", "B", "Intro Lit 9B"),
        C("Algebra 1B", 0.5, "C+", "02052", "B", "Alg 1B"),
        C("Chemistry A", 0.5, "A-", "03101", "BQS", "Chemistry"),
        C("Eth Studies World Hist 2", 0.5, "C+", "04051", "B", "Eth St Wld Hist 2"),
        C("Chinese 2B", 0.5, "B-", "24403", "B", "Chin 2B"),
        C("Family Health", 0.5, "C", "08051", "B", "Family Health"),
        C("Ceramics Beginning", 0.5, "C", "05159", "B", "Ceramics"),
        C("Wrld Lit Comp 10A", 0.5, "C-", "01058", "B", "Wrld Lit 10A"),
        C("Geometry A", 0.5, "C", "02072", "B", "Geometry"),
        C("Biology A", 0.5, "C", "03051", "BS", "Biology"),
        C("Chinese 3A", 0.5, "B-", "24404", "B", "Chin 3A"),
    ],
)


def fmt(v: float) -> str:
    return f"{v:g}"


def print_standard(res, indent="  "):
    print(f"\n{indent}{res.label}")
    if res.total_required:
        print(f"{indent}Total credits: {fmt(res.total_earned)} earned "
              f"(-> {fmt(res.total_projected)} projected) / {fmt(res.total_required)}")
    if res.gpa_ok is not None:
        print(f"{indent}Admission GPA gate: {'PASS' if res.gpa_ok else 'FAIL'} (min {res.gpa_min})")
    for b in res.buckets:
        lead = indent + ("    " if b.parent_id else "  ")
        status = "OK " if b.met else ("..." if b.projected_met else "  X")
        line = f"{lead}[{status}] {b.label:<26} {fmt(b.earned)}/{fmt(b.required)}"
        if b.courses:
            line += "   " + ", ".join(c.label for c in b.courses)
        print(line)


def print_flags(student, retakes):
    print("\n  Flags")
    if retakes:
        print("    Core courses to retake (D or below): "
              + ", ".join(f"{c.display_abbrev} ({c.letter_grade})" for c in retakes))
    labels = {"met": "met", "not_met": "NOT met"}
    for key, label in (("hsbp", "High School & Beyond Plan"),
                       ("wa_state_history", "WA State History"),
                       ("grad_pathway", "Graduation Pathway")):
        if key in student.non_credit:
            print(f"    {label}: {labels.get(student.non_credit[key], student.non_credit[key])}")


def run(student):
    wa = load_standard("wa_minimum.json")
    cadr = load_standard("cadr.json")
    catalog = load_catalog()
    settings = load_settings()

    print("=" * 78)
    print(f"{student.name}  |  expected grade {student.expected_grade_level}  |  "
          f"{student.transfer_status}  |  GPA {student.gpa}")
    print("=" * 78)

    core_retakes = core_retake_courses(student, wa, catalog)
    no_credit = frozenset(id(c) for c in core_retakes)
    wa_res = analyze(student, wa, catalog, no_credit)
    cadr_res = analyze(student, cadr, catalog, no_credit)
    print_standard(wa_res)
    print_standard(cadr_res)
    print_flags(student, core_retakes)

    cap = capacity(student, wa_res, settings)
    print(f"\n  Capacity verdict: {cap.verdict.upper().replace('_', ' ')}")
    print(f"    {cap.note}")
    print(f"    ~{cap.courses_needed_est} courses needed vs {cap.remaining_blocks} blocks available\n")


if __name__ == "__main__":
    run(jack)
