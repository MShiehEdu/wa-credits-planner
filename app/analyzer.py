"""The credit-analysis engine.

Two parallel ledgers per standard:
  1. Subject buckets  -- shared/double-counted courses allowed.
  2. Total credits    -- each course counted once.

A course's bucket assignment per standard is resolved from (in priority order):
  - an explicit per-course override,
  - the Summit catalog (`satisfies` = exclusive priority alternatives; `double_counts` = simultaneous),
  - inference from the OSPI state course code + title keywords.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .config import Catalog, Standard
from .models import COMPLETED, Course, Student

_SS_KEYWORDS = [
    (("us history", "u.s. history", "apush", "united states history"), "us_history"),
    (("civics", "government", "gov", "democracy", "civil disobedience"), "civics"),
    (("world history", "world studies", "modern world", "world hist"), "world_history"),
]


def _is_lab(course: Course) -> bool:
    return "lab" in course.flags or "S" in course.designations


def resolve(course: Course, standard: Standard, catalog: Catalog,
            b_present: bool = True) -> tuple[list[str], list[str]]:
    """Return (primary alternatives, simultaneous double-counts) as leaf bucket ids.

    `b_present` is whether the source transcript uses CADR "B" designations at all.
    When it does, a CADR-inferred course must carry "B"; when it doesn't (e.g. Summit's
    own transcripts), we fall back to catalog/subject inference instead of gating on B.
    """
    sid = standard.id

    if sid in course.satisfies_override:
        prim = [b for b in course.satisfies_override[sid] if b in standard.buckets]
        return prim, []

    m = catalog.match(course.full_title)
    if m and sid in m.get("satisfies", {}):
        prim = [b for b in m["satisfies"][sid] if b in standard.buckets]
        dbl = [b for b in m.get("double_counts", {}).get(sid, []) if b in standard.buckets]
        return prim, dbl

    # --- inference for non-catalog (transfer / out-of-district) courses ---
    # If the transcript uses B designations, respect them: a non-B course is intentionally
    # not CADR. If it uses none, infer eligibility from subject (the "no-B school" case).
    if sid == "cadr" and b_present and not course.has_cadr_designation:
        return [], []

    code2 = course.code2
    # Social studies (code 04) has sub-buckets on WA -- classify by title.
    if code2 == "04" and "ss_elective" in standard.buckets:
        return _classify_ss(course, standard), []
    # Health and Fitness share code 08 -- split by title.
    if code2 == "08":
        hf = _classify_health_fitness(course)
        return ([hf] if hf in standard.buckets else []), []
    bid = standard.bucket_for_subject_code(code2)
    if bid and bid in standard.buckets:
        return [bid], []
    return [], []


def _classify_ss(course: Course, standard: Standard) -> list[str]:
    t = course.full_title.lower()
    for keys, sub in _SS_KEYWORDS:
        if any(k in t for k in keys) and sub in standard.buckets:
            return [sub, "ss_elective"] if "ss_elective" in standard.buckets else [sub]
    return ["ss_elective"] if "ss_elective" in standard.buckets else []


def _classify_health_fitness(course: Course) -> str:
    t = course.full_title.lower()
    if any(k in t for k in ("fitness", "pe", "physical", "movement", "sport", "weight")):
        return "fitness"
    return "health"


@dataclass
class CourseRef:
    label: str
    retake: bool = False
    credits: float = 0.0
    course: Optional[Course] = None   # originating course (for the elective Y/N toggle)
    counted: bool = True              # whether this elective overflow is currently counted


@dataclass
class BucketResult:
    id: str
    label: str
    required: float
    earned: float = 0.0
    projected: float = 0.0
    parent_id: Optional[str] = None
    courses: list[CourseRef] = field(default_factory=list)
    projected_courses: list[CourseRef] = field(default_factory=list)
    hint: str = ""
    lab_earned: float = 0.0
    lab_projected: float = 0.0
    lab_required: float = 0.0

    @property
    def met(self) -> bool:
        return self.earned + 1e-9 >= self.required

    @property
    def projected_met(self) -> bool:
        return self.projected + 1e-9 >= self.required


def _allocate(courses: list[Course], standard: Standard, catalog: Catalog, b_present: bool = True,
              no_credit_ids: frozenset = frozenset()):
    """Assign passing courses to buckets. Returns (filled, attribution). Courses in
    `no_credit_ids` (e.g. D-or-below retake candidates) still display but contribute 0
    credit -- per Summit policy a D is treated as a required unit not yet earned."""
    filled: dict[str, float] = {bid: 0.0 for bid in standard.buckets}
    lab_filled: dict[str, float] = {bid: 0.0 for bid in standard.buckets}
    attrib: dict[str, list[CourseRef]] = {bid: [] for bid in standard.buckets}
    unmapped: list[CourseRef] = []
    flex = standard.flexible_bucket_id

    # Process more-specific courses first (fewer primary options) so specific
    # requirements are filled by their natural courses before surplus spills.
    def specificity(c: Course) -> int:
        prim, _ = resolve(c, standard, catalog, b_present)
        return len([b for b in prim if not standard.buckets[b].flexible]) or 99

    for course in sorted(courses, key=specificity):
        prim, dbl = resolve(course, standard, catalog, b_present)
        cr = course.credits
        count_cr = 0.0 if id(course) in no_credit_ids else cr
        is_lab = "lab" in course.flags or "S" in course.designations
        label = f"{course.display_abbrev} ({course.letter_grade or course.status[:4]})"
        retake = course.is_retake_candidate
        if not prim and not dbl:
            unmapped.append(CourseRef(label, retake, cr))
            continue

        if count_cr <= 1e-9:
            # No-credit (retake) course: show it in its primary bucket without filling.
            show = next((b for b in prim if not standard.buckets[b].flexible),
                        prim[0] if prim else None)
            if show is not None:
                attrib[show].append(CourseRef(label, retake, cr))
        else:
            remaining = count_cr
            # Fill hard primary alternatives in order, each only up to its remaining need;
            # the overflow cascades to the next alternative, then to electives. So a 1.0
            # course in a 0.5 sub-bucket fills 0.5 and spills 0.5 onward.
            for b in prim:
                if remaining <= 1e-9:
                    break
                bk = standard.buckets[b]
                if bk.flexible:
                    continue
                need = bk.credits_required - filled[b]
                if need > 1e-9:
                    take = min(need, remaining)
                    filled[b] += take
                    remaining -= take
                    if is_lab:
                        lab_filled[b] += take
                    attrib[b].append(CourseRef(label, retake, round(take, 3)))
            if remaining > 1e-9:  # overflow to a flexible bucket (electives); CADR has none
                ov = next((b for b in prim if standard.buckets[b].flexible), flex)
                if ov is not None:
                    counted = getattr(course, "count_as_elective", True)
                    if counted:
                        filled[ov] += remaining
                        if is_lab:
                            lab_filled[ov] += remaining
                    lbl = label if counted else label + " (excluded)"
                    attrib[ov].append(CourseRef(lbl, retake, round(remaining, 3),
                                                course=course, counted=counted))

        for b in dbl:  # simultaneous double-counts (don't over-fill past requirement)
            if filled[b] + 1e-9 < standard.buckets[b].credits_required:
                filled[b] += count_cr
                attrib[b].append(CourseRef(label + " [2x]", retake, cr))  # marks a double-count
    return filled, attrib, unmapped, lab_filled


@dataclass
class StandardResult:
    standard_id: str
    label: str
    buckets: list[BucketResult]
    total_required: Optional[float]
    total_earned: float
    total_projected: float
    gpa_min: Optional[float]
    gpa_ok: Optional[bool]
    unmapped: list[CourseRef] = field(default_factory=list)

    @property
    def unmet(self) -> list[BucketResult]:
        return [b for b in self.buckets if not b.projected_met]


def analyze(student: Student, standard: Standard, catalog: Catalog,
            no_credit_ids: frozenset = frozenset()) -> StandardResult:
    passing = [c for c in student.courses if c.is_passing]
    completed = [c for c in passing if c.status == COMPLETED]
    b_present = any("B" in c.designations for c in student.courses)

    earned_fill, attrib, unmapped, lab_fill = _allocate(completed, standard, catalog, b_present, no_credit_ids)
    proj_fill, proj_attrib, _, proj_lab = _allocate(passing, standard, catalog, b_present, no_credit_ids)

    buckets = []
    for bid in standard.display_order:
        b = standard.buckets[bid]
        lab_req = float(b.rules.get("min_lab_credits", 0.0))
        buckets.append(BucketResult(
            id=bid, label=b.label, required=b.credits_required,
            earned=round(earned_fill[bid], 3), projected=round(proj_fill[bid], 3),
            parent_id=b.parent_id, courses=attrib[bid], projected_courses=proj_attrib[bid],
            hint=b.hint, lab_earned=round(lab_fill[bid], 3), lab_projected=round(proj_lab[bid], 3),
            lab_required=lab_req,
        ))

    total_earned = round(sum(c.credits for c in completed if id(c) not in no_credit_ids), 3)
    total_proj = round(sum(c.credits for c in passing if id(c) not in no_credit_ids), 3)
    gpa_ok = None
    if standard.admission_gpa_min is not None and student.gpa is not None:
        gpa_ok = student.gpa + 1e-9 >= standard.admission_gpa_min

    return StandardResult(
        standard_id=standard.id, label=standard.label, buckets=buckets,
        total_required=standard.total_credits_required,
        total_earned=total_earned, total_projected=total_proj,
        gpa_min=standard.admission_gpa_min, gpa_ok=gpa_ok, unmapped=unmapped,
    )


@dataclass
class CapacityVerdict:
    remaining_years: int
    remaining_blocks: int
    block_credit_gap: float
    courses_needed_est: int
    verdict: str          # on_track | tight | at_risk
    note: str
    credits_behind: float = 0.0


def capacity(student: Student, wa_result: StandardResult, settings: dict) -> CapacityVerdict:
    cap = settings["capacity"]
    exclude = set(cap.get("exclude_subjects_from_blocks", []))
    remaining_years = max(0, cap["graduates_after_grade"] - student.expected_grade_level + 1)
    remaining_blocks = remaining_years * cap["academic_blocks_per_year"]

    # Credits still needed in block subjects (Health/Fitness excluded -- earned off-block).
    gap = sum(max(0.0, b.required - b.earned) for b in wa_result.buckets if b.id not in exclude)
    courses_needed = round(gap)
    behind = round(gap - remaining_blocks, 2)

    th = settings["verdict_thresholds"]
    if behind < th["off_track_behind_min"]:
        verdict = "on_track"
    elif behind < th["severe_behind_min"]:
        verdict = "tight"
    else:
        verdict = "at_risk"

    fit = (f"{behind:g} credit(s) over capacity" if behind > 0
           else f"{-behind:g} credit(s) of room")
    note = (f"~{gap:g} block credits needed vs {remaining_blocks} blocks across "
            f"{remaining_years} yr - {fit}. Expeditions add PE + online-college flexibility.")
    return CapacityVerdict(remaining_years, remaining_blocks, round(gap, 2),
                           courses_needed, verdict, note, credits_behind=behind)


def retake_candidates(student: Student, recency_grades: int = 2) -> list[Course]:
    """D-or-below courses worth a retake conversation. Scoped to recent years and to
    coded WA courses -- uncoded international/transfer rows aren't reliably gradeable for
    retake and would just add noise (e.g. a 9th-grade course from abroad)."""
    cutoff = student.expected_grade_level - recency_grades
    return [c for c in student.courses
            if c.is_retake_candidate and (c.state_code or c.manual)
            and (c.grade_level is None or c.grade_level >= cutoff)]


def core_retake_courses(student: Student, standard: Standard, catalog: Catalog) -> list[Course]:
    """Retake candidates (D or below) that satisfy a CORE (non-elective) requirement.
    Elective D's are treated as non-essential -- they still earn credit and aren't flagged."""
    b_present = any("B" in c.designations for c in student.courses)
    out = []
    for c in retake_candidates(student):
        prim, _ = resolve(c, standard, catalog, b_present)
        if any(not standard.buckets[b].flexible for b in prim):
            out.append(c)
    return out


def enrich_with_catalog(courses: list[Course], catalog: Catalog) -> None:
    """Apply Summit catalog display abbreviations to matched courses (cosmetic)."""
    for c in courses:
        m = catalog.match(c.full_title)
        if m and m.get("display_abbrev"):
            c.display_abbrev = m["display_abbrev"]


@dataclass
class NeededItem:
    bucket: str
    remaining: float
    suggestions: list[str]


def summit_courses_needed(student: Student, result: StandardResult, standard: Standard,
                          catalog: Catalog) -> list[NeededItem]:
    """For each still-unmet bucket, the remaining credits and suggested Summit courses
    that would fill it (excluding courses the student already has)."""
    taken = {c.full_title.strip().lower() for c in student.courses}
    out: list[NeededItem] = []
    for b in result.buckets:
        if b.projected_met:
            continue
        remaining = round(b.required - b.projected, 2)
        if remaining <= 0:
            continue
        suggestions = []
        for course in catalog.by_title.values():
            sat = course.get("satisfies", {}).get(standard.id, [])
            dbl = course.get("double_counts", {}).get(standard.id, [])
            if (b.id in sat or b.id in dbl) and course["full_title"].lower() not in taken:
                suggestions.append(course.get("display_abbrev") or course["full_title"])
        out.append(NeededItem(b.label, remaining, suggestions[:3]))
    return out
