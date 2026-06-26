"""Fill Summit's Washington Graduation Plan template (assets/wa_grad_template.docx) in place:
- header table: Name / SSID / Grade
- requirements grid: shade the Summit-course cell green (done) / yellow (partial) by credit progress
- Notes column: add retake / director-exemption flags per subject
- the four-year plan grid: drop completed + planned courses into Freshman..Senior
- a short auto-status block at the bottom (capacity verdict, state requirements)
Everything else in the template (logo, columns, text, planning grids) is left untouched.
"""
from __future__ import annotations

from ..analyzer import resolve
from ..models import COMPLETED, PLANNED
from ..paths import resource_path

TEMPLATE_PATH = resource_path("assets/wa_grad_template.docx")
GREEN, YELLOW = "C8F0D0", "FCE8B2"

# Requirements-grid category (col 0 text) -> (WA bucket ids, per-row credit weight).
CATEGORY_MAP = {
    "English": (["english"], 1.0),
    "Math": (["math"], 1.0),
    "Social Science": (["us_history", "world_history", "civics", "ss_elective"], 1.0),
    "Science": (["science"], 1.0),
    "World Language": (["world_language"], 1.0),
    "Art": (["arts"], 2.0),
    "Health": (["health"], 0.5),
    "Fitness": (["fitness"], 1.5),
}
GRADE_COL = {9: 0, 10: 1, 11: 2, 12: 3}  # Freshman..Senior columns in the plan grid


def _shade(cell, hexcolor):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    el = OxmlElement("w:shd"); el.set(qn("w:val"), "clear"); el.set(qn("w:fill"), hexcolor)
    cell._tc.get_or_add_tcPr().append(el)


def _progress_colors(earned, weights):
    out, rem = [], earned
    for w in weights:
        if rem + 1e-9 >= w:
            out.append(GREEN); rem -= w
        elif rem > 1e-9:
            out.append(YELLOW); rem = 0
        else:
            out.append(None)
    return out


def _find_tables(doc):
    req = plan = header = None
    for t in doc.tables:
        head = " ".join(c.text.lower() for c in t.rows[0].cells)
        allcells = " ".join(c.text.lower() for row in t.rows for c in row.cells)
        if "summit public schools" in head:
            req = t
        elif "freshman" in head:
            plan = t
        elif "ssid" in allcells or "last, first" in allcells:
            header = t
    return req, plan, header


def _replace_text(doc, old, new):
    """Plain run-level find/replace across tables and body paragraphs."""
    def fix(paras):
        for p in paras:
            if old in p.text:
                for run in p.runs:
                    if old in run.text:
                        run.text = run.text.replace(old, new)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                fix(cell.paragraphs)
    fix(doc.paragraphs)


def _state_line(s, k, lbl):
    v = s.non_credit.get(k) or (s.non_credit.get("grad_pathway") if "pathway" in k else None)
    return f"{lbl}: {'met' if v == 'met' else 'NOT met' if v == 'not_met' else 'not provided'}"


def export_docx(state, path: str) -> None:
    from docx import Document
    from docx.shared import Pt

    wa, cadr, cap, retakes = state.analyze_all()
    s = state.student
    wb = {b.id: b for b in wa.buckets}
    doc = Document(str(TEMPLATE_PATH))
    _replace_text(doc, "Personalised", "Personalized")
    req, plan, header = _find_tables(doc)

    # ---- header: fill the value column next to the labels (Name / SSID / Grade) ----
    if header is not None:
        for row in header.rows:
            cells = row.cells
            li = next((i for i, c in enumerate(cells)
                       if "ssid" in c.text.lower() or "student name" in c.text.lower()), None)
            if li is None or li + 1 >= len(cells):
                continue
            vals = []
            for p in cells[li].paragraphs:
                low = p.text.lower()
                if not p.text.strip():
                    continue
                if "name" in low:
                    vals.append(s.name)
                elif "ssid" in low:
                    vals.append(s.ssid or "")
                elif "grade" in low:
                    vals.append(str(s.expected_grade_level))
                else:
                    vals.append("")
            vc = cells[li + 1]
            vc.text = vals[0] if vals else ""
            for v in vals[1:]:
                vc.add_paragraph(v)
            for p in vc.paragraphs:  # match the 10pt labels so lines align
                for run in p.runs:
                    run.font.size = Pt(10)
            break

    # ---- requirements grid: shade course + CADR + WA Minimum columns; add notes ----
    if req is not None:
        retake_by_bucket = {}
        for c in retakes:
            prim, _ = resolve(c, state.wa, state.catalog, True)
            for b in prim:
                retake_by_bucket.setdefault(b, []).append(c)

        groups = []  # [(category, [row indices])]
        for ri in range(1, len(req.rows)):
            cat = req.cell(ri, 0).text.strip()
            course = req.cell(ri, 1).text.strip()
            if cat in CATEGORY_MAP and course:
                if groups and groups[-1][0] == cat:
                    groups[-1][1].append(ri)
                else:
                    groups.append((cat, [ri]))

        for cat, rows in groups:
            wa_ids, weight = CATEGORY_MAP[cat]
            earned = round(sum(wb[b].earned for b in wa_ids if b in wb), 3)
            for ri, color in zip(rows, _progress_colors(earned, [weight] * len(rows))):
                if color:
                    for col in (2, 3):  # CADR + WA Minimum only (SPS column left for the user)
                        _shade(req.cell(ri, col), color)
            bits, seen = [], set()
            for b in wa_ids:
                for c in retake_by_bucket.get(b, []):
                    if id(c) in seen:
                        continue
                    seen.add(id(c))
                    gp = c.grade_points
                    if gp is not None and gp > 0:
                        bits.append(f"Retake {c.display_abbrev} ({c.letter_grade}) "
                                    f"or director exemption ({c.credits:g}u)")
                    else:
                        bits.append(f"Retake {c.display_abbrev} ({c.letter_grade}) — no credit")
            if bits:
                req.cell(rows[0], 4).add_paragraph("  ·  ".join(bits))

    # ---- four-year plan grid (8pt) ----
    if plan is not None and len(plan.rows) >= 2:
        by_year = {g: [] for g in GRADE_COL}
        for c in s.courses:
            name = c.display_abbrev or c.full_title
            if c.status == COMPLETED and c.grade_level in by_year:
                by_year[c.grade_level].append(name)
            elif c.status == PLANNED and c.plan_year in by_year:
                by_year[c.plan_year].append(name + " (planned)")
        cells = plan.rows[1].cells
        for g, col in GRADE_COL.items():
            if col < len(cells):
                cells[col].text = "\n".join(by_year[g])
                for p in cells[col].paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8)

    # ---- auto status into the plan's Notes row (editable by the user) ----
    if plan is not None and len(plan.rows) >= 3:
        nc = plan.rows[2].cells[0]
        nc.add_paragraph(f"Capacity: {cap.verdict.replace('_', ' ')} — {cap.note}")
        for k, lbl in (("hsbp", "High School & Beyond Plan"), ("wa_state_history", "WA State History"),
                       ("grad_pathway_ela", "Grad Pathway — English"),
                       ("grad_pathway_math", "Grad Pathway — Math")):
            nc.add_paragraph(_state_line(s, k, lbl))
        for p in nc.paragraphs:
            for run in p.runs:
                run.font.size = Pt(8)
    doc.save(path)
