"""Planner section (lives at the bottom of the Analysis tab).

One combined row per subject area showing WA + CADR units still missing, the Summit
courses that can satisfy it, any retakes, and a grid of the remaining years. Picking a
course adds a PLANNED course (which raises the *projected* totals but leaves the top
"current state" untouched). The top total row shows planned classes per year and turns
red past the per-year block capacity. Off-block satisfiers (proficiency test, Expedition
PE, async tests, online college) don't count against that capacity.
"""
from __future__ import annotations

from functools import partial

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout, QWidget)

from ..analyzer import resolve
from ..models import PLANNED, Course
from . import theme
from .prefs import load_prefs
from .widgets import NoScrollComboBox

# Combined subject groups. wa/cadr list the buckets each advances; specials are off-block.
GROUPS = [
    {"id": "english", "label": "English", "wa": ["english"], "cadr": ["english"]},
    {"id": "math", "label": "Math", "wa": ["math"], "cadr": ["math"],
     "cadr_extra": [("Sr-yr quant", ["senior_quant"])]},
    {"id": "science", "label": "Science", "wa": ["science"], "cadr": ["science"]},
    {"id": "social", "label": "Social studies",
     "wa": ["us_history", "world_history", "civics", "ss_elective"], "cadr": ["social_science"]},
    {"id": "wl", "label": "World language", "wa": ["world_language"], "cadr": ["world_language"],
     "specials": [{"label": "Proficiency test", "credits": 2.0,
                   "satisfies": {"wa_minimum": ["world_language"], "cadr": ["world_language"]}}]},
    {"id": "arts", "label": "Arts", "wa": ["arts"], "cadr": ["arts"]},
    {"id": "fitness", "label": "Fitness", "wa": ["fitness"], "cadr": [],
     "specials": [{"label": "Expedition PE (0.5)", "credits": 0.5,
                   "satisfies": {"wa_minimum": ["fitness"], "cadr": []}},
                  {"label": "PE waiver (0.5)", "credits": 0.5,
                   "satisfies": {"wa_minimum": ["fitness"], "cadr": []}}]},
    {"id": "health", "label": "Health", "wa": ["health"], "cadr": [],
     "specials": [{"label": "Assign on Canvas", "credits": 0.5,
                   "satisfies": {"wa_minimum": ["health"], "cadr": []}}]},
    {"id": "cte", "label": "CTE", "wa": ["cte"], "cadr": []},
    {"id": "electives", "label": "Electives", "wa": ["electives"], "cadr": [],
     "specials": [{"label": "PE (0.5)", "credits": 0.5,
                   "satisfies": {"wa_minimum": ["electives"], "cadr": []}},
                  {"label": "Online college (Expedition)", "credits": 1.0,
                   "satisfies": {"wa_minimum": ["electives"], "cadr": []}}]},
]
_ORD = ["9", "10", "11", "12"]
_LABEL = {9: "9th", 10: "10th", 11: "11th", 12: "12th"}


class PlannerSection:
    def __init__(self, state, wa, cadr, core_retakes):
        self.state = state
        self.wa = wa
        self.cadr = cadr
        self.core_retakes = core_retakes
        self.catalog = state.catalog
        self.blocks = state.settings["capacity"]["academic_blocks_per_year"]
        self.years = list(range(state.student.expected_grade_level, 13))
        self.line_color = theme.palette(load_prefs()["dark"])["LINE"]

    def _divider(self, grid, row, ncols):
        sep = QWidget(); sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{self.line_color};")
        grid.addWidget(sep, row, 0, 1, ncols)

    # ---- helpers ----
    def _rem(self, result, bucket_ids):
        by = {b.id: b for b in result.buckets}
        return round(sum(max(0.0, by[b].required - by[b].projected) for b in bucket_ids if b in by), 2)

    def _options(self, group):
        opts, seen = [], set()
        for course in self.catalog.by_title.values():
            sat = course.get("satisfies", {}); dbl = course.get("double_counts", {})
            wa = set(sat.get("wa_minimum", [])) | set(dbl.get("wa_minimum", []))
            cd = set(sat.get("cadr", [])) | set(dbl.get("cadr", []))
            if (wa & set(group["wa"])) or (cd & set(group["cadr"])):
                label = course.get("display_abbrev") or course["full_title"]
                if label in seen:
                    continue
                seen.add(label)
                off = "not_in_capacity" in course.get("flags", [])
                opts.append((label, ("catalog", course["full_title"], course["credits"],
                                     list(course.get("flags", [])), off)))
        for sp in group.get("specials", []):
            opts.append((sp["label"], ("special", sp)))
        return opts

    def _planned(self, group_id, year):
        return [c for c in self.state.student.courses
                if c.status == PLANNED and c.plan_group == group_id and c.plan_year == year]

    def _year_total(self, year):
        return sum(1 for c in self.state.student.courses
                   if c.status == PLANNED and c.plan_year == year and not c.off_block)

    def _group_retakes(self, group):
        out = []
        for c in self.core_retakes:
            prim, _ = resolve(c, self.state.wa, self.catalog, True)
            if set(prim) & set(group["wa"]):
                out.append(c)
        return out

    # ---- actions ----
    # Mutations are deferred via QTimer so the rebuild (which deletes these widgets) happens
    # AFTER the triggering signal returns -- otherwise Qt frees the live sender and crashes.
    def _add(self, group_id, year, options, combo):
        idx = combo.currentIndex()
        if idx <= 0:
            return
        _, payload = options[idx - 1]
        QTimer.singleShot(0, lambda: self._commit_add(group_id, year, payload))

    def _commit_add(self, group_id, year, payload):
        if payload[0] == "catalog":
            _, title, credits, flags, off = payload
            c = Course(full_title=title, credits=credits, status=PLANNED, plan_year=year,
                       plan_group=group_id, off_block=off, flags=flags)
        else:
            sp = payload[1]
            c = Course(full_title=sp["label"], credits=sp["credits"], status=PLANNED,
                       plan_year=year, plan_group=group_id, off_block=True,
                       satisfies_override=sp["satisfies"])
        self.state.student.courses.append(c)
        self.state.notify()

    def _toggle_elective(self, course, checked):
        QTimer.singleShot(0, lambda: self._commit_toggle(course, checked))

    def _commit_toggle(self, course, checked):
        course.count_as_elective = checked
        self.state.notify()

    def _remove(self, course):
        QTimer.singleShot(0, lambda: self._commit_remove(course))

    def _commit_remove(self, course):
        try:
            self.state.student.courses.remove(course)
        except ValueError:
            pass
        self.state.notify()

    # ---- build ----
    def build(self):
        card = QFrame(); card.setObjectName("Card")
        v = QVBoxLayout(card); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(8)
        title = QLabel("Planner — schedule remaining requirements"); title.setObjectName("CardTitle")
        v.addWidget(title)
        hint = QLabel("Pick courses for each year. Missing units drop as you plan; the top of the "
                      "page stays the student's current (earned) state until courses are completed.")
        hint.setStyleSheet(f"color:{theme.NEED}; font-size:12px;"); hint.setWordWrap(True)
        v.addWidget(hint)

        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        # header
        for ci, yr in enumerate(self.years, start=1):
            h = QLabel(_LABEL[yr]); h.setStyleSheet("font-weight:600;")
            h.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(h, 0, ci)
        # total-classes row
        tot = QLabel("Total classes / year"); tot.setStyleSheet(f"color:{theme.NEED};")
        grid.addWidget(tot, 1, 0)
        for ci, yr in enumerate(self.years, start=1):
            n = self._year_total(yr)
            lbl = QLabel(str(n)); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            over = n > self.blocks
            lbl.setStyleSheet(f"color:{theme.DANGER if over else theme.OK}; font-weight:600;")
            lbl.setToolTip(f"{n} of {self.blocks} blocks" + (" — over capacity" if over else ""))
            grid.addWidget(lbl, 1, ci)

        ncols = len(self.years) + 1
        row = 2
        self._divider(grid, row, ncols); row += 1
        for group in GROUPS:  # show every bucket, even fully-met ones (0 left, green)
            wa_rem = self._rem(self.wa, group["wa"])
            cadr_rem = self._rem(self.cadr, group["cadr"]) if group["cadr"] else 0.0
            retakes = self._group_retakes(group)
            grid.addWidget(self._group_label(group, wa_rem, cadr_rem, retakes), row, 0,
                           Qt.AlignmentFlag.AlignTop)
            options = self._options(group)
            for ci, yr in enumerate(self.years, start=1):
                grid.addWidget(self._cell(group["id"], yr, options), row, ci,
                               Qt.AlignmentFlag.AlignTop)
            row += 1
            self._divider(grid, row, ncols); row += 1

        wrap = QWidget(); wrap.setLayout(grid); v.addWidget(wrap)
        return card

    def _group_label(self, group, wa_rem, cadr_rem, retakes):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(1)
        name = QLabel(group["label"]); name.setStyleSheet("font-weight:600;")
        lay.addWidget(name)
        parts = []
        if group["wa"]:
            c = theme.OK if wa_rem <= 0 else theme.NEED
            parts.append(f'<span style="color:{c}">WA {wa_rem:g} left</span>')
        if group["cadr"]:
            c = theme.OK if cadr_rem <= 0 else theme.NEED
            parts.append(f'<span style="color:{c}">CADR {cadr_rem:g} left</span>')
        for lbl, ids in group.get("cadr_extra", []):  # e.g. CADR senior-year quantitative
            rem = self._rem(self.cadr, ids)
            c = theme.OK if rem <= 0 else theme.NEED
            parts.append(f'<span style="color:{c}">{lbl} {rem:g} left</span>')
        sub = QLabel(" · ".join(parts))
        sub.setTextFormat(Qt.TextFormat.RichText)
        sub.setStyleSheet("font-size:11px;")
        lay.addWidget(sub)

        if group["id"] == "science":
            sci = next((b for b in self.wa.buckets if b.id == "science"), None)
            if sci:
                lab_left = max(0.0, sci.lab_required - sci.lab_projected)
                other_have = max(0.0, sci.projected - min(sci.lab_projected, sci.lab_required))
                other_left = max(0.0, (sci.required - sci.lab_required) - other_have)
                lab_txt = "Lab requirement met" if lab_left <= 0 else f"Lab science: {lab_left:g} left"
                other_txt = "other met" if other_left <= 0 else f"other science: {other_left:g} left"
                d = QLabel(f"{lab_txt} · {other_txt}")
                d.setStyleSheet(f"color:{theme.NEED}; font-size:11px;"); lay.addWidget(d)

        if group["id"] == "electives":
            elec = next((b for b in self.wa.buckets if b.id == "electives"), None)
            for cref in (elec.projected_courses if elec else []):
                erow = QHBoxLayout(); erow.setSpacing(5)
                cb = QCheckBox(); cb.setChecked(cref.counted)
                cb.setToolTip("Count this overflow toward electives")
                if cref.course is not None:
                    cb.toggled.connect(partial(self._toggle_elective, cref.course))
                else:
                    cb.setEnabled(False)
                erow.addWidget(cb)
                color = theme.NEED if cref.counted else self.line_color
                e = QLabel(f"{cref.label} — {cref.credits:g}")
                e.setStyleSheet(f"color:{color}; font-size:11px;"); e.setWordWrap(True)
                erow.addWidget(e, 1)
                lay.addLayout(erow)

        if group["id"] == "social":
            by = {b.id: b for b in self.wa.buckets}
            need = []
            for sid, lbl in (("us_history", "US history"), ("world_history", "World history"),
                             ("civics", "Civics"), ("ss_elective", "SS elective")):
                b = by.get(sid)
                if b and b.projected + 1e-9 < b.required:
                    need.append(f"{lbl} {b.required - b.projected:g}")
            d = QLabel("Needs: " + ", ".join(need) if need else "WA sub-reqs met")
            d.setStyleSheet(f"color:{theme.NEED}; font-size:11px;"); d.setWordWrap(True)
            lay.addWidget(d)

        if retakes:
            r = QLabel("retake: " + ", ".join(f"{c.display_abbrev}" for c in retakes))
            r.setStyleSheet(f"color:{theme.RETAKE}; font-size:11px;"); r.setWordWrap(True)
            lay.addWidget(r)
        return w

    def _cell(self, group_id, year, options):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(3)
        for c in self._planned(group_id, year):
            chip = QHBoxLayout(); chip.setSpacing(4)
            tag = QLabel(c.display_abbrev or c.full_title)
            tag.setStyleSheet(f"background:{theme.ACCENT_SOFT if False else 'rgba(129,140,248,0.18)'};"
                              "border-radius:6px; padding:2px 6px; font-size:11px;")
            chip.addWidget(tag, 1)
            x = QPushButton("✕"); x.setObjectName("Ghost"); x.setFixedSize(20, 20)
            x.setStyleSheet("padding:0; font-size:11px;")
            x.clicked.connect(partial(self._remove, c))
            chip.addWidget(x)
            lay.addLayout(chip)
        combo = NoScrollComboBox(); combo.addItem("Add…")
        for label, _payload in options:
            combo.addItem(label)
        combo.activated.connect(partial(self._add, group_id, year, options, combo))
        lay.addWidget(combo)
        return w
