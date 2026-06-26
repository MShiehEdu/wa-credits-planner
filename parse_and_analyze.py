"""Parse a WA transcript PDF and run the credit analysis.

Run:  python parse_and_analyze.py "path/to/transcript.pdf" [expected_grade]
"""
from __future__ import annotations

import sys

from app.analyzer import analyze, capacity, core_retake_courses, enrich_with_catalog
from app.config import load_catalog, load_settings, load_standard
from app.parsing.wa_transcript import parse_transcript
from validate_students import print_flags, print_standard


def main(path: str, expected_grade: int | None = None) -> None:
    pr = parse_transcript(path)
    student = pr.student
    if expected_grade:
        student.expected_grade_level = expected_grade
    enrich_with_catalog(student.courses, load_catalog())

    print("=" * 78)
    print(f"{student.name}  |  grad-req year {student.grad_requirements_year}  |  "
          f"GPA {student.gpa}  |  expected grade {student.expected_grade_level}")
    print(f"Parsed {len(student.courses)} courses  |  "
          f"credits earned {pr.parsed_credits_earned} / attempted {pr.parsed_credits_attempted}")
    if pr.printed_cumulative:
        c = pr.printed_cumulative
        ok = "OK" if pr.checksum_ok else "MISMATCH"
        print(f"Transcript cumulative: earned {c['cred_earn']} / attempted {c['cred_attp']}  "
              f"[checksum {ok}]")
    print("=" * 78)

    catalog, settings = load_catalog(), load_settings()
    wa_std, cadr_std = load_standard("wa_minimum.json"), load_standard("cadr.json")
    core_retakes = core_retake_courses(student, wa_std, catalog)
    no_credit = frozenset(id(c) for c in core_retakes)
    wa = analyze(student, wa_std, catalog, no_credit)
    cadr = analyze(student, cadr_std, catalog, no_credit)
    print_standard(wa)
    print_standard(cadr)
    print_flags(student, core_retakes)

    cap = capacity(student, wa, settings)
    print(f"\n  Capacity verdict: {cap.verdict.upper().replace('_', ' ')}")
    print(f"    {cap.note}\n")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    grade = int(sys.argv[2]) if len(sys.argv) > 2 else None
    main(sys.argv[1], grade)
