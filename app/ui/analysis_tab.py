"""Analysis dashboard: WA graduation and CADR side by side, flags, capacity verdict."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget)

from . import theme
from .planner import PlannerSection
from .prefs import load_prefs
from .state import AppState

_DOT = {"done": theme.OK, "wip": theme.WARN, "need": theme.NEED}
_VERDICT = {"on_track": (theme.OK, "On track"),
            "tight": (theme.WARN, "Off track"),
            "at_risk": (theme.DANGER, "Severely off track")}
DOT_W = 18
VAL_W = 52


class AnalysisTab(QWidget):
    def __init__(self, state: AppState):
        super().__init__()
        self.state = state
        self.state.changed.connect(self.refresh)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        # Persistent content widget -- we rebuild its layout in place rather than swapping the
        # widget, so the scroll position is preserved with no flicker.
        self._content = QWidget()
        self._lay = QVBoxLayout(self._content)
        self._lay.setContentsMargins(20, 16, 20, 20)
        self._lay.setSpacing(14)
        self.scroll.setWidget(self._content)
        outer.addWidget(self.scroll)
        self.refresh()

    def _clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                self._clear(item.layout())

    def refresh(self):
        self._clear(self._lay)
        self.fp = load_prefs()["font_pt"]
        self.course_fp = max(11, self.fp - 1)
        lay = self._lay

        res = self.state.analyze_all()
        if not res:
            empty = QLabel("Load a transcript on the Courses tab to see the analysis.")
            empty.setStyleSheet(f"color:{theme.NEED}; font-size:{self.fp + 1}px;")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(empty)
            lay.addStretch(1)
            return

        wa, cadr, cap, retakes = res
        s = self.state.student

        head = QLabel(s.name)
        head.setStyleSheet(f"font-size:{self.fp + 5}px; font-weight:600;")
        lay.addWidget(head)
        sub = QLabel(f"Expected grade {s.expected_grade_level}"
                     + (f" · grad-req year {s.grad_requirements_year}" if s.grad_requirements_year else "")
                     + (f" · GPA {s.gpa}" if s.gpa is not None else ""))
        sub.setStyleSheet(f"color:{theme.NEED}; font-size:{self.fp - 1}px;")
        lay.addWidget(sub)

        lay.addWidget(self._verdict_banner(cap))

        cols = QHBoxLayout()
        cols.setSpacing(14)
        cols.addWidget(self._column(self._standard_card(
            "WA graduation", f"{wa.total_earned:g} / {wa.total_required:g} credits", wa, self.state.wa)))
        gpa = ""
        if cadr.gpa_ok is not None:
            gpa = f"GPA gate {'PASS' if cadr.gpa_ok else 'FAIL'}"
        cols.addWidget(self._column(self._standard_card("CADR (admission)", gpa, cadr, self.state.cadr)))
        lay.addLayout(cols)

        if wa.unmapped:
            lay.addWidget(self._unmapped_card(wa.unmapped))
        lay.addWidget(self._flags_card(s, retakes))
        lay.addWidget(PlannerSection(self.state, wa, cadr, retakes).build())
        lay.addStretch(1)

    # ---- verdict ----
    def _verdict_banner(self, cap):
        color, label = _VERDICT[cap.verdict]
        ink = "#412402" if cap.verdict == "tight" else "white"  # dark text on the yellow banner
        box = QFrame()
        box.setStyleSheet(f"background:{color}; border-radius:10px;")
        h = QHBoxLayout(box)
        h.setContentsMargins(14, 11, 14, 11)
        t = QLabel(f"{label}.")
        t.setStyleSheet(f"color:{ink}; font-weight:600; font-size:{self.fp + 1}px;")
        h.addWidget(t)
        detail = QLabel(cap.note)
        detail.setStyleSheet(f"color:{ink};")
        detail.setWordWrap(True)
        h.addWidget(detail, 1)
        return box

    def _column(self, card):
        """Wrap a card so it top-anchors (keeps both column headers aligned)."""
        w = QWidget()
        v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.addWidget(card); v.addStretch(1)
        return w

    def _unmapped_card(self, unmapped):
        card = QFrame(); card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        total = sum(c.credits for c in unmapped)
        t = QLabel(f"Unmapped ({total:g} cr) — counts toward total, not a requirement")
        t.setObjectName("CardTitle")
        v.addWidget(t)
        v.addSpacing(4)
        sub = QLabel("Map these on the Courses tab if they should satisfy a requirement.")
        sub.setStyleSheet(f"color:{theme.NEED}; font-size:{self.fp - 2}px;")
        v.addWidget(sub)
        for cref in unmapped:
            line = QHBoxLayout(); line.setSpacing(8)
            name = QLabel(cref.label); name.setStyleSheet(f"font-size:{self.course_fp}px;")
            name.setWordWrap(True)
            line.addWidget(name, 1)
            cu = QLabel(f"{cref.credits:g}"); cu.setFixedWidth(VAL_W)
            cu.setStyleSheet(f"color:{theme.NEED}; font-size:{self.course_fp}px;")
            cu.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(cu)
            v.addLayout(line)
        return card

    # ---- standard card ----
    def _standard_card(self, title, subtitle, res, standard):
        card = QFrame()
        card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(2)
        header = QHBoxLayout()
        t = QLabel(title); t.setObjectName("CardTitle")
        header.addWidget(t)
        header.addStretch(1)
        if subtitle:
            st = QLabel(subtitle); st.setStyleSheet(f"color:{theme.NEED}; font-size:{self.fp - 2}px;")
            header.addWidget(st)
        v.addLayout(header)
        v.addSpacing(6)

        shown_parents = set()
        for b in res.buckets:
            if b.parent_id and b.parent_id not in shown_parents:
                shown_parents.add(b.parent_id)
                p = standard.parents[b.parent_id]
                earned = sum(x.earned for x in res.buckets if x.parent_id == b.parent_id)
                v.addWidget(self._row(p.label, earned, p.credits_required, [], bold=True))
            state = "done" if b.met else ("wip" if b.projected or b.earned else "need")
            v.addWidget(self._row(b.label, b.earned, b.required, b.courses,
                                  indented=bool(b.parent_id), state=state))
            if b.lab_required > 0:  # science: show lab vs. any-science breakdown
                lab_cap = min(b.lab_earned, b.lab_required)
                v.addWidget(self._row("Lab science", b.lab_earned, b.lab_required, [], indented=True))
                v.addWidget(self._row("Other science", round(b.earned - lab_cap, 3),
                                      round(b.required - b.lab_required, 3), [], indented=True))
            if b.hint:
                h = QLabel(b.hint); h.setWordWrap(True)
                h.setStyleSheet(f"color:{theme.NEED}; font-size:{self.course_fp}px; "
                                f"margin-left:{DOT_W + 14}px;")
                v.addWidget(h)
        return card

    def _row(self, label, earned, required, courses, bold=False, indented=False, state=None):
        if state is None:
            state = "done" if earned + 1e-9 >= required else ("wip" if earned else "need")
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 3, 0, 3)
        outer.setSpacing(2)

        top = QHBoxLayout()
        top.setSpacing(8)
        dot = QLabel("●")
        dot.setFixedWidth(DOT_W + (14 if indented else 0))
        dot.setStyleSheet(f"color:{_DOT[state]}; font-size:{self.fp}px;")
        dot.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(dot)
        name = QLabel(label)
        weight = "600" if bold else "400"
        name.setStyleSheet(f"font-weight:{weight}; font-size:{self.fp}px;")
        top.addWidget(name, 1)
        val = QLabel(f"{earned:g}/{required:g}")
        val.setFixedWidth(VAL_W)
        val.setStyleSheet(f"color:{theme.NEED}; font-size:{self.fp - 1}px; font-weight:{weight};")
        val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(val)
        outer.addLayout(top)

        for cref in courses:
            line = QHBoxLayout()
            line.setContentsMargins(DOT_W + 24, 0, 0, 0)  # indent classes under the header
            line.setSpacing(8)
            cl = QLabel(cref.label)
            color = theme.RETAKE if getattr(cref, "retake", False) else theme.NEED
            cl.setStyleSheet(f"color:{color}; font-size:{self.course_fp}px;")
            cl.setWordWrap(True)
            line.addWidget(cl, 1)
            cu = QLabel(f"{cref.credits:g}")
            cu.setFixedWidth(VAL_W)
            cu.setStyleSheet(f"color:{theme.NEED}; font-size:{self.course_fp}px;")
            cu.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(cu)
            outer.addLayout(line)
        return w

    # ---- flags ----
    def _flags_card(self, s, retakes):
        card = QFrame(); card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 14, 16, 14)
        t = QLabel("Flags & state requirements"); t.setObjectName("CardTitle")
        v.addWidget(t)
        v.addSpacing(4)
        if retakes:
            head = QLabel("Core courses to retake (count as still needed):")
            head.setStyleSheet(f"color:{theme.RETAKE}; font-weight:500;")
            v.addWidget(head)
            for c in retakes:
                gp = c.grade_points
                if gp is not None and gp > 0:  # D/D+ earned the credit -> exemption is an option
                    txt = (f"   • {c.display_abbrev} ({c.letter_grade}) — retake, "
                           f"or director exemption ({c.credits:g} unit)")
                else:  # F / no credit earned -> must retake
                    txt = f"   • {c.display_abbrev} ({c.letter_grade}) — must retake (no credit)"
                line = QLabel(txt); line.setStyleSheet(f"color:{theme.RETAKE};")
                line.setWordWrap(True)
                v.addWidget(line)
        # (key, label, fallback). Missing values flag red as a precaution. The English/Math
        # pathways fall back to the transcript's single combined "grad_pathway" when present.
        items = [("hsbp", "High School & Beyond Plan", None),
                 ("wa_state_history", "WA State History", None),
                 ("grad_pathway_ela", "Graduation Pathway — English", "grad_pathway"),
                 ("grad_pathway_math", "Graduation Pathway — Math", "grad_pathway")]
        for key, label, fallback in items:
            status = s.non_credit.get(key) or (s.non_credit.get(fallback) if fallback else None)
            if status == "met":
                text, color = f"✓  {label}: met", theme.OK
            elif status == "not_met":
                text, color = f"✕  {label}: not met", theme.DANGER
            else:
                text, color = f"✕  {label}: not provided", theme.DANGER
            row = QLabel(text); row.setStyleSheet(f"color:{color};")
            v.addWidget(row)
        return card
