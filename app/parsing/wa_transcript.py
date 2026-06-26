"""Parser for the Washington State High School Transcript (PDF).

Strategy: PyMuPDF linearizes the (often two-column) academic record in reading order.
We walk lines, track MO/YR + GRD LEV section headers, drop header/footer noise, then
parse course rows from the token stream using the fact that every row ends with
GRADE <cred earn> <cred attp> [designation].

A built-in checksum compares summed parsed credits to the transcript's printed
"Cumulative" line so callers can detect parse drift.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

import fitz

from ..models import COMPLETED, Course, Student
from .ocr import ocr_available, ocr_lines

GRADES = {"A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "E", "F",
          "P", "N", "CR", "NC", "S", "U", "W", "I", "V"}
DESIG_LETTERS = set("ABCHIKLNQRSTZ")
CRED_RE = re.compile(r"^\d+\.\d{2,3}$")  # 0.50 or 0.500 (some districts use 3 decimals)
STATE_RE = re.compile(r"^\d{5}$")
DIST_RE = re.compile(r"^[A-Z]{1,4}\d{2,}[A-Z0-9]*$")

_NOISE = (
    "washington state high", "transcript", "grade point table", "legal name",
    "district student", "parent", "school of record", "school name", "district name",
    "report date", "graduation date", "ssid", "graduation requirements year",
    "for information", "authorization", "title", "page", "* indicates",
    "schools attended", "course designation key", "academic record", "state crs",
    "dist course", "description", "cred earn", "course", "not used", "pass/no pass",
    "credit/no credit", "satisfactory", "withdraw", "incomplete", "waived covid",
    "entry", "exit", "city, state", "advanced placement", "cadr", "college in the hs",
    "honors option", "intl baccalaureate", "cambridge", "comp test", "science lab",
    "tech prep", "national comp", "quantitative", "non-instructional", "running start",
)
_NOISE_TOKENS = {"code", "state", "crs", "dsg", "grd", "ltr", "description", "course"}
_TERMINATORS = ("report period and cumulative", "additional state requirements",
                "end of transcript")
_GPT_RE = re.compile(r"^[A-Z][+-]?\s*=\s*[\d.]+")


def _is_noise(line: str) -> bool:
    low = line.lower()
    if any(n in low for n in _NOISE):
        return True
    if low in _NOISE_TOKENS:
        return True
    if _GPT_RE.match(line):
        return True
    return False


def _is_desig(tok: str) -> bool:
    return 1 <= len(tok) <= 4 and tok.isupper() and all(c in DESIG_LETTERS for c in tok)


@dataclass
class _Rec:
    state_code: Optional[str]
    dist_code: Optional[str]
    desc: str
    grade: str
    earn: float
    attp: float
    desig: list[str] = field(default_factory=list)
    grade_guess: bool = False  # grade was snapped from a garbled OCR read -> flag for review


# OCR misreads single grade glyphs because there's no surrounding word to self-correct on:
# A<->4, B<->8/6, D<->0/O, etc. These maps power _snap_grade (OCR mode only).
_GRADE_LETTERS = "ABCDF"
_OCR_DIGIT_TO_LETTER = {"4": "A", "8": "B", "6": "B", "0": "D", "5": "S", "7": "P", "9": "P"}


def _snap_grade(token: str) -> Optional[str]:
    """Best-effort map a garbled OCR token to the closest plausible letter grade, or None.
    Conservative: only 1-2 char tokens (a real title word is longer), only grade-shaped reads."""
    t = token.strip().upper()
    if not t or len(t) > 2:
        return None
    if t in GRADES:
        return t
    suffix = "-" if any(c in t for c in "-_~") else ("+" if "+" in t else "")
    head = _OCR_DIGIT_TO_LETTER.get(t[0], t[0])
    if head in _GRADE_LETTERS:
        return (head + suffix) if (head + suffix) in GRADES else (head if head in GRADES else None)
    if head in ("P", "W"):
        return head
    return None


def _parse_records(tokens: list[str], guess_grades: bool = False) -> list[_Rec]:
    recs: list[_Rec] = []
    i, n = 0, len(tokens)
    while i < n:
        state = dist = None
        if STATE_RE.match(tokens[i]):
            state = tokens[i]; i += 1
            if i < n and DIST_RE.match(tokens[i]):
                dist = tokens[i]; i += 1
        desc: list[str] = []
        matched = False
        while i < n:
            # Anchor A: GRADE + cred + cred (completed course).
            if (tokens[i] in GRADES and i + 2 < n
                    and CRED_RE.match(tokens[i + 1]) and CRED_RE.match(tokens[i + 2])):
                grade, earn, attp, grade_guess = tokens[i], float(tokens[i + 1]), float(tokens[i + 2]), False
                i += 3
            # Anchor B: cred + cred with no clean letter grade (in-progress / blank / garbled).
            elif (CRED_RE.match(tokens[i]) and i + 1 < n and CRED_RE.match(tokens[i + 1])):
                grade, earn, attp, grade_guess = "", float(tokens[i]), float(tokens[i + 1]), False
                # In OCR mode, the grade glyph usually got mis-read and parked at the end of desc.
                # Snap it to the closest plausible grade and flag it for the advisor to verify.
                if guess_grades and desc and (snapped := _snap_grade(desc[-1])):
                    grade, grade_guess = snapped, True
                    if len(desc) > 1:
                        desc = desc[:-1]  # don't let snapping empty the title
                i += 2
            elif STATE_RE.match(tokens[i]) and desc:
                break  # next record starts; current is malformed
            else:
                desc.append(tokens[i]); i += 1
                continue
            desig = []
            if i < n and _is_desig(tokens[i]):
                desig = list(tokens[i]); i += 1
            if desc:
                recs.append(_Rec(state, dist, " ".join(desc), grade, earn, attp, desig, grade_guess))
            matched = True
            break
        if not matched and not desc:
            i += 1
    return recs


def _student_fields(text: str) -> dict:
    out: dict = {}
    m = re.search(r"LEGAL NAME[^\n]*\n\s*([^\n]+)", text)
    if m:
        out["name"] = m.group(1).strip()
    m = re.search(r"SSID:\s*\n?\s*(\d+)", text)
    if m:
        out["ssid"] = m.group(1)
    m = re.search(r"BIRTHDATE[\s\S]{0,60}?(\d{2}/\d{2}/\d{4})", text)
    if m:
        out["dob"] = m.group(1)
    m = re.search(r"GRADUATION REQUIREMENTS YEAR\s*\n?\s*(\d{4})", text)
    if m:
        out["grad_year"] = int(m.group(1))
    return out


def _state_requirements(text: str) -> dict:
    def status(label: str) -> Optional[str]:
        m = re.search(label + r"\s*\n?\s*(NOT MET|MET|Met|Not Met)", text, re.IGNORECASE)
        if not m:
            return None
        return "not_met" if "not" in m.group(1).lower() else "met"
    return {
        "hsbp": status(r"HIGH SCHOOL AND BEYOND PLAN"),
        "wa_state_history": status(r"WASHINGTON STATE HISTORY"),
        "grad_pathway": status(r"GRADUATION PATHWAY"),
    }


def _cumulative(text: str) -> Optional[dict]:
    m = re.search(r"Cumulative:\s*([\d.\sNA/]+)", text)
    if not m:
        return None
    nums = re.findall(r"\d+\.\d+", m.group(1))
    if len(nums) >= 2:
        return {"cred_earn": float(nums[0]), "cred_attp": float(nums[1]),
                "gpa": float(nums[-1]) if len(nums) >= 3 else None}
    return None


@dataclass
class ParseResult:
    student: Student
    printed_cumulative: Optional[dict]
    parsed_credits_earned: float
    parsed_credits_attempted: float
    scanned: bool = False   # image-only PDF (photo/scan)
    ocr: bool = False       # courses were extracted via OCR (verify carefully)

    @property
    def checksum_ok(self) -> bool:
        if not self.printed_cumulative:
            return False
        return abs(self.parsed_credits_attempted - self.printed_cumulative["cred_attp"]) < 0.05


_BODY_END = ("student information", "washington state high", "grade point table",
             "for information about", "report period and cumulative",
             "additional state requirements", "end of transcript")


def _academic_body_lines(doc) -> list[str]:
    """Per page, keep only the academic-record body: the lines AFTER the table column header
    (which ends with a standalone 'Dsg') and BEFORE the footer / summary. This excludes each
    page's top student-info header and bottom footer, so multi-page transcripts don't leak
    header/footer text (school name, address, phone, 'Page 1 of 2', etc.) into course rows."""
    out: list[str] = []
    for p in range(doc.page_count):
        plines = [ln.rstrip() for ln in doc[p].get_text("text").splitlines()]
        start = 0
        for i, ln in enumerate(plines):
            if ln.strip().lower() == "dsg":  # end of the table's column-header block
                start = i + 1
                break
        end = len(plines)
        for i in range(start, len(plines)):
            if any(m in plines[i].lower() for m in _BODY_END):
                end = i
                break
        out.extend(plines[start:end])
    return out


def parse_transcript(pdf_path: str, progress=None) -> ParseResult:
    """`progress`, if given, is forwarded to the OCR step as progress(pages_done, page_count)
    so a caller can show page-by-page progress while a photo/scan is read."""
    doc = fitz.open(pdf_path)
    raw = "\n".join(doc[p].get_text("text") for p in range(doc.page_count))
    # Photo/scan: little/no extractable text but the page carries an image.
    has_images = any(doc[p].get_images() for p in range(doc.page_count))
    scanned = len(raw.strip()) < 200 and has_images
    used_ocr = False
    if scanned and ocr_available():
        lines = ocr_lines(doc, progress=progress)   # reconstruct text from the image via OCR
        used_ocr = True
    else:
        lines = _academic_body_lines(doc)  # per-page bodies only (no headers/footers)
    meta_text = "\n".join(lines) if used_ocr else raw  # for header/cumulative/state-req regexes

    courses: list[Course] = []
    in_section = False
    grade_level: Optional[int] = None
    term = ""
    buffer: list[str] = []
    highest_grade = 0

    def flush():
        nonlocal buffer
        for r in _parse_records(buffer, guess_grades=used_ocr):
            earned = r.attp if r.grade.upper() not in {"N", "F", "E", "W", "U", "NC"} else r.earn
            courses.append(Course(
                full_title=r.desc, credits=r.attp, letter_grade=r.grade, status=COMPLETED,
                state_code=r.state_code, designations=r.desig, grade_level=grade_level, term=term,
                grade_guess=r.grade_guess,
            ))
        buffer = []

    for ln in lines:
        if "MO/YR:" in ln:
            flush()
            in_section = True
            mm = re.search(r"MO/YR:\s*(\d{1,2}/\d{4})", ln)
            term = mm.group(1) if mm else ""
            gm = re.search(r"GRD LEV:\s*(\d+)", ln)
            if gm:
                grade_level = int(gm.group(1)); highest_grade = max(highest_grade, grade_level)
            continue
        if "GRD LEV:" in ln:
            gm = re.search(r"GRD LEV:\s*(\d+)", ln)
            if gm:
                grade_level = int(gm.group(1)); highest_grade = max(highest_grade, grade_level)
            continue
        if any(t in ln.lower() for t in _TERMINATORS):
            flush(); in_section = False
            continue
        if in_section and ln.strip() and not _is_noise(ln):
            buffer.extend(ln.split())
    flush()

    fields = _student_fields(meta_text)
    cum = _cumulative(meta_text)
    reqs = _state_requirements(meta_text)

    student = Student(
        name=fields.get("name", "(unknown)"),
        ssid=fields.get("ssid", ""),
        # Default to the grade they'd be entering after their last completed year; this is
        # the usual placement question. It's a starting guess -- the user adjusts it.
        expected_grade_level=min(12, highest_grade + 1) if highest_grade else 9,
        gpa=(cum or {}).get("gpa"),
        grad_requirements_year=fields.get("grad_year"),
        courses=courses,
        non_credit={k: v for k, v in reqs.items() if v},
    )
    earned = round(sum(c.credits for c in courses if c.is_passing), 3)
    attempted = round(sum(c.credits for c in courses), 3)
    return ParseResult(student, cum, earned, attempted, scanned=scanned, ocr=used_ocr)
