"""Courses / Reconcile screen.

Choice up front: upload a WA transcript (drag-drop or button) OR enter completed credits
fast via a guided per-subject form. Uploaded transcripts get a sortable, spreadsheet-style
reconcile table: arrow keys navigate cells, Enter opens a dropdown (CADR (B) / Subject map),
and Ctrl+C/Ctrl+V copies a subject across selected rows. Manual entry gives each course 4
credit columns that sum (PowerSchool-style) and round to the nearest 0.1."""
from __future__ import annotations

import copy

from PyQt6.QtCore import QEvent, QObject, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame,
                             QGraphicsScene, QGraphicsView, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMessageBox, QProgressDialog, QPushButton, QScrollArea,
                             QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QStyledItemDelegate,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..models import COMPLETED, Course, Student
from ..parsing.wa_transcript import parse_transcript
from .state import AppState
from .widgets import NoScrollComboBox

_ROLE = Qt.ItemDataRole.UserRole

SUBJECT_MAP = {
    "English": {"wa_minimum": ["english"], "cadr": ["english"], "flags": []},
    "Math": {"wa_minimum": ["math"], "cadr": ["math"], "flags": []},
    "Science - Lab": {"wa_minimum": ["science"], "cadr": ["science"], "flags": ["lab"]},
    "Science - Non lab": {"wa_minimum": ["science"], "cadr": ["science"], "flags": []},
    "Social Science - World": {"wa_minimum": ["world_history", "ss_elective"], "cadr": ["social_science"], "flags": []},
    "Social Science - US Hist": {"wa_minimum": ["us_history", "ss_elective"], "cadr": ["social_science"], "flags": []},
    "Social Science - Civics": {"wa_minimum": ["civics", "ss_elective"], "cadr": ["social_science"], "flags": []},
    "Social Science - Elective": {"wa_minimum": ["ss_elective"], "cadr": ["social_science"], "flags": []},
    "World Language": {"wa_minimum": ["world_language"], "cadr": ["world_language"], "flags": []},
    "Arts": {"wa_minimum": ["arts"], "cadr": ["arts"], "flags": []},
    "Health": {"wa_minimum": ["health"], "cadr": [], "flags": []},
    "Fitness": {"wa_minimum": ["fitness"], "cadr": [], "flags": []},
    "CTE": {"wa_minimum": ["cte"], "cadr": [], "flags": []},
    "Elective": {"wa_minimum": ["electives"], "cadr": [], "flags": []},
}
SUBJECTS = ["(unmapped)"] + list(SUBJECT_MAP)
CADR_OPTS = ["yes", "no", "unknown"]
# Grade-column dropdown (OCR often misreads grades, so let users pick). Blank = in-progress.
GRADE_CELL_OPTS = ["", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F",
                   "P", "NP", "NC", "W"]
COLS = ["Course (click to sort)", "Grade", "Credits", "Gr", "CADR (B)", "Subject map"]
COL_GRADE = 1
COL_CADR, COL_SUBJ = 4, 5
EDITABLE_TEXT = {0, 2, 3}  # col 1 (Grade) now uses a dropdown delegate, not free text

# Manual entry: a unit-type sets credits, a grade lets us flag D/D+ retakes.
UNIT_TYPES = {"—": 0.0, "Year (1.0)": 1.0, "Semester (0.5)": 0.5,
              "Trimester (0.33)": 0.33, "Quarter (0.25)": 0.25}
GRADE_OPTS = ["—", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "F", "P"]
STATE_REQS = [("hsbp", "High School & Beyond Plan"), ("wa_state_history", "WA State History"),
              ("grad_pathway_ela", "Graduation Pathway - English"),
              ("grad_pathway_math", "Graduation Pathway - Math")]
STATE_OPTS = {"—": None, "Met": "met", "Not met": "not_met"}
EXTRA_COLS = ["Course", "Credits", "Grade", "Subject"]
UNIT_W, GRADE_W, ROW_GAP = 130, 58, 6


def _sat(wa, cadr, flags=()):
    return {"wa_minimum": wa, "cadr": cadr, "flags": list(flags)}


GUIDED = [
    ("English", [(f"English {g}", _sat(["english"], ["english"])) for g in (9, 10, 11, 12)]),
    ("Math", [("Math I", _sat(["math"], ["math"])), ("Math II", _sat(["math"], ["math"])),
              ("Math III", _sat(["math"], ["math"])),
              ("Senior math (Calc/Stats)", _sat(["math"], ["senior_quant"]))]),
    ("Science", [("Lab science 1", _sat(["science"], ["science"], ["lab"])),
                 ("Lab science 2", _sat(["science"], ["science"], ["lab"])),
                 ("Science 3", _sat(["science"], ["science"]))]),
    ("Social studies", [("World history", _sat(["world_history", "ss_elective"], ["social_science"])),
                        ("US history", _sat(["us_history", "ss_elective"], ["social_science"])),
                        ("Civics / Gov", _sat(["civics", "ss_elective"], ["social_science"])),
                        ("Social studies elective", _sat(["ss_elective"], ["social_science"]))]),
    ("World language", [(f"Language year {y}", _sat(["world_language"], ["world_language"]))
                        for y in (1, 2, 3, 4)]),
    ("Arts", [("Art year 1", _sat(["arts"], ["arts"])), ("Art year 2", _sat(["arts"], ["arts"]))]),
    ("Health & Fitness", [("Health", _sat(["health"], [])), ("Fitness / PE", _sat(["fitness"], []))]),
    ("CTE", [("CTE course", _sat(["cte"], []))]),
    ("Electives", [(f"Elective {n}", _sat(["electives"], [])) for n in (1, 2, 3, 4)]),
]


class _ParseWorker(QObject):
    """Runs parse_transcript off the UI thread so OCR (which can take ~a minute on a photo)
    doesn't freeze the window. Emits page progress during OCR, then the ParseResult (or a
    message on failure). progress(pages_done, page_count) is relayed via a signal so the UI
    thread can update the dialog safely."""
    done = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, int)

    def __init__(self, path):
        super().__init__()
        self._path = path

    def run(self):
        try:
            pr = parse_transcript(self._path, progress=lambda d, t: self.progress.emit(d, t))
            self.done.emit(pr)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))


class _TranscriptViewer(QWidget):
    """Side panel that shows the uploaded transcript (photo OR normal PDF) for verification against
    the parsed table. Click and drag to pan; the −/+ buttons (bottom) zoom; "Fit width" resets.
    Render-only and in-memory (FERPA: nothing written to disk). Pages are rendered once at a high
    DPI into a graphics scene; zoom is a smooth view transform (no re-render)."""

    def __init__(self):
        super().__init__()
        self._fit_pending = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        title = QLabel("Transcript — drag to move")
        title.setStyleSheet("font-weight:600;")
        v.addWidget(title)

        self._scene = QGraphicsScene(self)
        self._view = QGraphicsView(self._scene)
        self._view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)   # click-drag to pan
        self._view.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform)
        self._view.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(self._view, 1)

        zoom = QHBoxLayout()
        zoom.addStretch(1)
        zoom.addWidget(QLabel("Zoom"))
        self._btn_out = QPushButton("−"); self._btn_in = QPushButton("+")
        for b in (self._btn_out, self._btn_in):
            b.setObjectName("Ghost"); b.setFixedWidth(40)
        self._btn_out.setToolTip("Zoom out"); self._btn_in.setToolTip("Zoom in")
        self._btn_out.clicked.connect(lambda: self._zoom(1 / 1.25))
        self._btn_in.clicked.connect(lambda: self._zoom(1.25))
        fit = QPushButton("Fit width"); fit.setObjectName("Ghost")
        fit.clicked.connect(self._fit_width)
        zoom.addWidget(self._btn_out); zoom.addWidget(self._btn_in); zoom.addWidget(fit)
        v.addLayout(zoom)

    def load(self, path):
        self._scene.clear()
        self._view.resetTransform()
        if not path:
            return
        import fitz
        doc = fitz.open(path)
        y = 0.0
        for p in range(doc.page_count):
            pix = doc[p].get_pixmap(dpi=150)
            fmt = QImage.Format.Format_RGBA8888 if pix.alpha else QImage.Format.Format_RGB888
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()
            item = self._scene.addPixmap(QPixmap.fromImage(img))
            item.setPos(0, y)
            y += pix.height + 12  # small gap between pages
        doc.close()
        self._scene.setSceneRect(self._scene.itemsBoundingRect())
        self._fit_width()

    def _zoom(self, factor):
        self._fit_pending = False  # user took manual control; stop auto-fitting on resize
        self._view.scale(factor, factor)

    def _fit_width(self):
        rect = self._scene.itemsBoundingRect()
        vw = self._view.viewport().width()
        if rect.width() <= 0 or vw <= 0:
            self._fit_pending = True  # viewport not realized yet; fit on the next resize
            return
        self._view.resetTransform()
        self._view.scale(vw / rect.width(), vw / rect.width())
        self._view.horizontalScrollBar().setValue(0)
        self._view.verticalScrollBar().setValue(0)
        self._fit_pending = True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit_pending:
            self._fit_width()


class ComboDelegate(QStyledItemDelegate):
    """Spreadsheet-style dropdown editor: opens on Enter/double-click, commits on pick."""

    def __init__(self, options, on_commit, parent=None):
        super().__init__(parent)
        self.options = options
        self.on_commit = on_commit

    def createEditor(self, parent, option, index):
        cb = QComboBox(parent)
        cb.addItems(self.options)
        cb.activated.connect(lambda *_: (self.commitData.emit(cb), self.closeEditor.emit(cb)))
        return cb

    def setEditorData(self, editor, index):
        val = index.data() or ""
        if val in self.options:
            editor.setCurrentText(val)
        editor.showPopup()

    def setModelData(self, editor, model, index):
        value = editor.currentText()
        # Commit to the course FIRST (row is still valid). setData can re-sort the table
        # if it's sorted by this column, which would invalidate index.row().
        self.on_commit(index.row(), value)
        model.setData(index, value, Qt.ItemDataRole.DisplayRole)


class CoursesTab(QWidget):
    def __init__(self, state: AppState):
        super().__init__()
        self.state = state
        self._loading = False
        self.setAcceptDrops(True)
        self._guided_slots = []
        self._extra_courses = []
        self._statereq_combos = []
        self._copied = None  # (column, value) for Ctrl+C / Ctrl+V
        self._undo = []       # snapshots of student.courses for Ctrl+Z
        self._transcript_path = None  # last uploaded PDF, for the side-by-side viewer

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        q = QLabel("Do you have a WA State Transcript to upload?  (a PDF — can't be a picture)")
        q.setStyleSheet("font-weight:600;")
        root.addWidget(q)

        bar = QHBoxLayout()
        self.btn_upload = QPushButton("Yes — upload transcript")
        self.btn_upload.clicked.connect(lambda: self._set_mode(0))
        self.btn_manual = QPushButton("No — enter manually")
        self.btn_manual.clicked.connect(lambda: self._set_mode(1))
        bar.addWidget(self.btn_upload); bar.addWidget(self.btn_manual)
        self.btn_reset = QPushButton("Reset / new student")
        self.btn_reset.setObjectName("Ghost")
        self.btn_reset.clicked.connect(self._reset)
        bar.addWidget(self.btn_reset)
        bar.addStretch(1)
        bar.addWidget(QLabel("Expected grade"))
        self.grade_spin = QSpinBox()
        self.grade_spin.setRange(9, 12); self.grade_spin.setValue(11)
        self.grade_spin.valueChanged.connect(self._grade_changed)
        bar.addWidget(self.grade_spin)
        root.addLayout(bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_upload_page())
        self.stack.addWidget(self._build_manual_page())
        root.addWidget(self.stack)
        self._set_mode(0)

    def _reset(self):
        """Clear the current student, the reconcile table, and the manual form so a new
        student can be evaluated from scratch."""
        self._loading = True
        for slot in self._guided_slots:
            slot["unit"].setCurrentIndex(0)
            slot["name"].clear()
            for g in slot["grades"]:
                g.setCurrentIndex(0)
        for combo in self._statereq_combos:
            combo.setCurrentIndex(0)
        self._extra_courses = []
        self.extra_table.setRowCount(0)
        self.table.setRowCount(0)
        self._copied = None
        self._transcript_path = None
        self.viewer.load(None)
        self.viewer.hide()
        self.btn_view.setChecked(False)
        self.btn_view.setEnabled(False)
        self.btn_view.setText("Show transcript")
        self.grade_spin.setValue(11)
        self.hint.setText("Cleared. Upload a transcript or switch to manual entry for a new student.")
        self._loading = False
        self.state.set_student(None)

    def _set_mode(self, idx):
        self.stack.setCurrentIndex(idx)
        self.btn_upload.setObjectName("" if idx == 0 else "Ghost")
        self.btn_manual.setObjectName("Ghost" if idx == 0 else "")
        for b in (self.btn_upload, self.btn_manual):
            b.style().unpolish(b); b.style().polish(b)

    # ---- upload / reconcile page ----
    def _build_upload_page(self):
        page = QWidget()
        v = QVBoxLayout(page); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        self.hint = QLabel("Drag a transcript PDF here, or use the button. 'Add class' for "
                           "unofficial grades; select a row + Delete (or 'Delete selected') to "
                           "remove a false course; Ctrl+Z undoes the last change. Arrow keys move "
                           "between cells; Enter opens a dropdown; Ctrl+C/Ctrl+V copies a subject. "
                           "Uncoded rows are highlighted.")
        self.hint.setStyleSheet("color:#9BA1AE;"); self.hint.setWordWrap(True)
        self.hint.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        v.addWidget(self.hint)
        btn = QPushButton("Choose transcript file…"); btn.clicked.connect(self._pick_file)
        add_btn = QPushButton("Add class"); add_btn.setObjectName("Ghost")
        add_btn.setToolTip("Add an unofficial course not on the WA transcript")
        add_btn.clicked.connect(self._add_reconcile_course)
        del_btn = QPushButton("Delete selected"); del_btn.setObjectName("Ghost")
        del_btn.setToolTip("Delete the selected row(s) — e.g. a false course the parser picked up")
        del_btn.clicked.connect(self._delete_selected)
        self.btn_view = QPushButton("Show transcript"); self.btn_view.setObjectName("Ghost")
        self.btn_view.setCheckable(True)
        self.btn_view.setEnabled(False)  # enabled once a transcript PDF is loaded
        self.btn_view.setToolTip("Show the uploaded transcript beside the table to verify the parse")
        self.btn_view.clicked.connect(self._toggle_viewer)
        row = QHBoxLayout(); row.addWidget(btn); row.addWidget(add_btn); row.addWidget(del_btn)
        row.addWidget(self.btn_view)
        row.addStretch(1); v.addLayout(row)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        # Don't auto-sort while typing (it makes rows jump). Sort only on header click.
        self.table.setSortingEnabled(False)
        self._sort_order = {}
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        # AnyKeyPressed lets you tab to a cell and start typing without double-clicking.
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                   | QAbstractItemView.EditTrigger.EditKeyPressed
                                   | QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.table.setItemDelegateForColumn(COL_GRADE, ComboDelegate(GRADE_CELL_OPTS, self._grade_commit, self))
        self.table.setItemDelegateForColumn(COL_CADR, ComboDelegate(CADR_OPTS, self._cadr_commit, self))
        self.table.setItemDelegateForColumn(COL_SUBJ, ComboDelegate(SUBJECTS, self._subject_commit, self))
        self.table.installEventFilter(self)
        h = self.table.horizontalHeader()
        h.setSectionsClickable(True)
        h.sectionClicked.connect(self._sort_by)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, len(COLS)):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        # Grade + Subject hold dropdowns whose values were getting elided to "…". Size them in
        # _size_dropdown_cols() (after each rebuild) to the actual content width + extra room
        # (Grade +50%, Subject +30%). Interactive so the auto-resize doesn't undo our width and
        # the user can still drag to adjust.
        for col in (COL_GRADE, COL_SUBJ):
            h.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        self.table.itemChanged.connect(self._item_changed)

        # Table on the left, optional transcript image on the right (toggled by btn_view).
        self.viewer = _TranscriptViewer()
        self.viewer.hide()
        self._split = QSplitter(Qt.Orientation.Horizontal)
        self._split.addWidget(self.table)
        self._split.addWidget(self.viewer)
        self._split.setStretchFactor(0, 3)
        self._split.setStretchFactor(1, 2)
        # Stretch 1 so the splitter (table + viewer) absorbs all the vertical slack; otherwise a
        # horizontal QSplitter (which doesn't expand vertically) lets the hint label balloon.
        v.addWidget(self._split, 1)
        return page

    def _toggle_viewer(self):
        show = self.btn_view.isChecked() and self._transcript_path is not None
        self.viewer.setVisible(show)
        self.btn_view.setText("Hide transcript" if show else "Show transcript")

    def eventFilter(self, obj, event):
        if obj is self.table and event.type() == QEvent.Type.KeyPress:
            if event.matches(QKeySequence.StandardKey.Copy):
                col = self.table.currentColumn()
                if col in (COL_CADR, COL_SUBJ):
                    it = self.table.item(self.table.currentRow(), col)
                    if it:
                        self._copied = (col, it.text())
                return True
            if event.matches(QKeySequence.StandardKey.Paste) and self._copied is not None:
                col, value = self._copied
                rows = {i.row() for i in self.table.selectionModel().selectedRows()} \
                    or {self.table.currentRow()}
                # Resolve courses BEFORE mutating (setText/rebuild would shift rows under us).
                courses = [self._course_of_row(r) for r in rows]
                self._push_undo()
                apply = self._apply_cadr if col == COL_CADR else self._apply_subject
                for c in courses:
                    apply(c, value)
                self._rebuild()
                self.state.notify()
                return True
            if event.matches(QKeySequence.StandardKey.Undo):
                self._undo_last()
                return True
            if event.key() == Qt.Key.Key_Delete:
                self._delete_selected()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                idx = self.table.currentIndex()
                if idx.column() in (COL_CADR, COL_SUBJ):
                    self.table.edit(idx)
                    return True
        return super().eventFilter(obj, event)

    # ---- undo / delete ----
    def _push_undo(self):
        if self.state.student:
            self._undo.append(copy.deepcopy(self.state.student.courses))
            del self._undo[:-50]  # cap history

    def _undo_last(self):
        if self._undo and self.state.student:
            self.state.student.courses = self._undo.pop()
            self._rebuild()
            self.state.notify()

    def _delete_selected(self):
        if not self.state.student:
            return
        rows = {i.row() for i in self.table.selectionModel().selectedRows()}
        if not rows:
            return
        courses = [self._course_of_row(r) for r in rows]  # resolve before removing
        self._push_undo()
        for c in courses:
            if c in self.state.student.courses:
                self.state.student.courses.remove(c)
        self._rebuild()
        self.state.notify()

    # ---- manual page ----
    def _build_manual_page(self):
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        inner = QWidget()
        v = QVBoxLayout(inner); v.setContentsMargins(2, 2, 12, 2); v.setSpacing(10)
        tip = QLabel("Pick a unit type (credits per term) and enter up to 4 term grades per course. "
                     "Each grade is one unit of that type; D/D+ are flagged for retake. Use a 'P' "
                     "grade for ungraded credit. Add unusual classes at the bottom.")
        tip.setStyleSheet("color:#9BA1AE;"); tip.setWordWrap(True)
        v.addWidget(tip)
        v.addWidget(self._manual_header())
        for section, slots in GUIDED:
            card = QFrame(); card.setObjectName("Card")
            cv = QVBoxLayout(card); cv.setContentsMargins(14, 10, 14, 10); cv.setSpacing(4)
            title = QLabel(section); title.setObjectName("CardTitle"); cv.addWidget(title)
            for slot_title, satisfies in slots:
                row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(ROW_GAP)
                lbl = QLabel(slot_title); lbl.setMinimumWidth(108)
                row.addWidget(lbl)
                name = QLineEdit(); name.setPlaceholderText(slot_title)
                name.editingFinished.connect(self._guided_changed)
                row.addWidget(name, 1)
                unit = NoScrollComboBox(); unit.addItems(UNIT_TYPES.keys()); unit.setFixedWidth(UNIT_W)
                unit.currentTextChanged.connect(self._guided_changed)
                row.addWidget(unit)
                grades = []
                for _ in range(4):
                    g = NoScrollComboBox(); g.addItems(GRADE_OPTS); g.setFixedWidth(GRADE_W)
                    g.currentTextChanged.connect(self._guided_changed)
                    row.addWidget(g); grades.append(g)
                self._guided_slots.append({"unit": unit, "grades": grades, "name": name,
                                           "title": slot_title, "satisfies": satisfies})
                cv.addLayout(row)
            v.addWidget(card)

        v.addWidget(self._build_extra_card())
        v.addWidget(self._build_statereq_card())
        v.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _manual_header(self):
        w = QWidget()
        h = QHBoxLayout(w); h.setContentsMargins(14, 2, 14, 2); h.setSpacing(ROW_GAP)
        style = "color:#9BA1AE; font-size:12px; font-weight:500;"
        course = QLabel("Course"); course.setStyleSheet(style); h.addWidget(course, 1)
        unit = QLabel("Unit type"); unit.setFixedWidth(UNIT_W); unit.setStyleSheet(style)
        unit.setAlignment(Qt.AlignmentFlag.AlignCenter); h.addWidget(unit)
        grades = QLabel("Grades"); grades.setFixedWidth(GRADE_W * 4 + ROW_GAP * 3)
        grades.setStyleSheet(style); grades.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(grades)
        return w

    def _build_extra_card(self):
        card = QFrame(); card.setObjectName("Card")
        cv = QVBoxLayout(card); cv.setContentsMargins(14, 10, 14, 10); cv.setSpacing(6)
        head = QHBoxLayout()
        title = QLabel("Other classes (unusual units)"); title.setObjectName("CardTitle")
        head.addWidget(title); head.addStretch(1)
        add = QPushButton("Add class"); add.setObjectName("Ghost"); add.clicked.connect(self._add_extra)
        head.addWidget(add)
        cv.addLayout(head)
        self.extra_table = QTableWidget(0, len(EXTRA_COLS))
        self.extra_table.setHorizontalHeaderLabels(EXTRA_COLS)
        self.extra_table.verticalHeader().setVisible(False)
        self.extra_table.setMaximumHeight(180)
        self.extra_table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked
                                         | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.extra_table.setItemDelegateForColumn(3, ComboDelegate(SUBJECTS, self._extra_subject_commit, self))
        eh = self.extra_table.horizontalHeader()
        eh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        eh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.extra_table.setColumnWidth(3, 190)  # readable Subject dropdown
        self.extra_table.itemChanged.connect(self._extra_item_changed)
        cv.addWidget(self.extra_table)
        return card

    def _build_statereq_card(self):
        card = QFrame(); card.setObjectName("Card")
        cv = QVBoxLayout(card); cv.setContentsMargins(14, 10, 14, 10); cv.setSpacing(4)
        title = QLabel("State requirements"); title.setObjectName("CardTitle"); cv.addWidget(title)
        for key, label in STATE_REQS:
            row = QHBoxLayout(); row.addWidget(QLabel(label), 1)
            combo = NoScrollComboBox(); combo.addItems(STATE_OPTS.keys()); combo.setMaximumWidth(120)
            combo.currentTextChanged.connect(lambda _v, k=key, c=combo: self._statereq_changed(k, c))
            self._statereq_combos.append(combo)
            row.addWidget(combo)
            cv.addLayout(row)
        return card

    def _ensure_student(self):
        if not self.state.student:
            self.state.student = Student(name="(manual entry)",
                                         expected_grade_level=self.grade_spin.value())

    def _guided_changed(self, _=None):
        if self._loading:
            return
        self._ensure_student()
        courses = []
        for slot in self._guided_slots:
            unit = UNIT_TYPES.get(slot["unit"].currentText(), 0.0)
            if unit <= 0:
                continue
            sat = slot["satisfies"]
            title = slot["name"].text().strip() or slot["title"]
            for g_combo in slot["grades"]:
                g = g_combo.currentText()
                if g == "—":
                    continue
                courses.append(Course(full_title=title, credits=unit, letter_grade=g,
                                      status=COMPLETED, manual=True,
                                      satisfies_override={"wa_minimum": sat["wa_minimum"],
                                                          "cadr": sat["cadr"]},
                                      flags=list(sat.get("flags", []))))
        courses += [c for c in self._extra_courses if c.credits > 0]
        self.state.student.courses = courses
        self.state.notify()

    # ---- "Other classes" extras ----
    def _add_extra(self):
        self._ensure_student()
        self._extra_courses.append(Course(full_title="New class", credits=0.5, letter_grade="A",
                                          status=COMPLETED, manual=True))
        self._rebuild_extras()
        self._guided_changed()

    def _rebuild_extras(self):
        self._loading = True
        self.extra_table.setRowCount(len(self._extra_courses))
        for r, c in enumerate(self._extra_courses):
            self._extra_set(r, 0, c.full_title, course=c)
            self._extra_set(r, 1, f"{c.credits:g}")
            self._extra_set(r, 2, c.letter_grade)
            self._extra_set(r, 3, self._current_subject(c))
        self._loading = False

    def _extra_set(self, r, c, text, course=None):
        item = QTableWidgetItem(text)
        if course is not None:
            item.setData(_ROLE, course)
        self.extra_table.setItem(r, c, item)

    def _extra_item_changed(self, item):
        if self._loading:
            return
        c = self.extra_table.item(item.row(), 0).data(_ROLE)
        if c is None or item.column() == 3:
            return
        text = item.text().strip(); col = item.column()
        if col == 0:
            c.full_title = text; c.display_abbrev = text
        elif col == 1:
            try:
                c.credits = float(text)
            except ValueError:
                pass
        elif col == 2:
            c.letter_grade = text
        self._guided_changed()

    def _extra_subject_commit(self, row, value):
        if self._loading:
            return
        c = self.extra_table.item(row, 0).data(_ROLE)
        if c is None:
            return
        if value in SUBJECT_MAP:
            mp = SUBJECT_MAP[value]
            c.satisfies_override = {"wa_minimum": mp["wa_minimum"], "cadr": mp["cadr"]}
            c.flags = [f for f in c.flags if f != "lab"] + (["lab"] if "lab" in mp["flags"] else [])
        else:
            c.satisfies_override = {}
        self._guided_changed()

    def _statereq_changed(self, key, combo):
        if self._loading:
            return
        self._ensure_student()
        val = STATE_OPTS.get(combo.currentText())
        if val:
            self.state.student.non_credit[key] = val
        else:
            self.state.student.non_credit.pop(key, None)
        self.state.notify()

    # ---- drag & drop ----
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(".pdf")
                                          for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".pdf"):
                self._set_mode(0); self._load_path(u.toLocalFile()); break

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open WA transcript", "", "PDF files (*.pdf)")
        if path:
            self._load_path(path)

    def _add_reconcile_course(self):
        """Add an unofficial course (not on the transcript) as an editable, uncoded row."""
        if not self.state.student:
            self.state.student = Student(name="(manual entry)",
                                         expected_grade_level=self.grade_spin.value())
        self._push_undo()
        self.state.student.courses.append(
            Course(full_title="New class", credits=1.0, letter_grade="A",
                   status=COMPLETED, manual=True))
        self._rebuild()
        self.state.notify()

    def _load_path(self, path):
        if getattr(self, "_parse_thread", None) is not None:
            return  # a parse is already running; ignore re-entry
        self._transcript_path = path
        # Read the transcript on a background thread. Text PDFs finish in a blink; photo/scan
        # transcripts go through OCR (~a minute), and we don't want the window to freeze.
        dlg = QProgressDialog("Reading transcript…\n\nPhotos and scans are read with OCR and can "
                              "take up to a minute.", "", 0, 0, self)
        dlg.setWindowTitle("Reading transcript")
        dlg.setCancelButton(None)            # OCR can't be safely interrupted mid-run
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.show()

        thread = QThread(self)
        worker = _ParseWorker(path)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_parse_progress)
        worker.done.connect(lambda pr: self._on_parse_done(pr, None))
        worker.failed.connect(lambda msg: self._on_parse_done(None, msg))
        # Keep refs alive (a GC'd thread/worker mid-run crashes Qt); cleared in _on_parse_done.
        self._parse_thread, self._parse_worker, self._parse_dlg = thread, worker, dlg
        thread.start()

    def _on_parse_progress(self, done, total):
        # Only photo/scan transcripts report progress. Show a real page-by-page percentage when
        # there are several pages; for a single page keep the indeterminate "busy" animation
        # (a determinate bar would just sit at 0% then jump to 100% -- looks more frozen, not less).
        if self._parse_dlg is None:
            return
        if total > 1:
            self._parse_dlg.setMaximum(total)
            self._parse_dlg.setValue(done)
            self._parse_dlg.setLabelText(f"Reading transcript with OCR…\n\nPage {done + 1} of {total}.")

    def _on_parse_done(self, pr, error):
        self._parse_dlg.close()
        self._parse_thread.quit()
        self._parse_thread.wait()
        self._parse_thread = self._parse_worker = self._parse_dlg = None
        if error is not None:
            QMessageBox.critical(self, "Parse error", error)
            return
        self._apply_parse_result(pr)

    def _apply_parse_result(self, pr):
        self.state.set_student(pr.student)
        n = len(pr.student.courses)
        if pr.ocr:
            self.grade_spin.setValue(pr.student.expected_grade_level)
            guessed = sum(1 for c in pr.student.courses if c.grade_guess)
            extra = (f"  {guessed} grade(s) the OCR was unsure of are highlighted amber — check those."
                     if guessed else "")
            self.hint.setText(f"⚠ Read via OCR from a photo/scan — {n} courses extracted. VERIFY "
                              "every course, grade, and credit against the document; blank grades "
                              "are in-progress (fill them in); use 'Add class' for any missed." + extra)
            QMessageBox.warning(
                self, "Read via OCR — verify carefully",
                f"This transcript was a photo/scan, so {n} courses were extracted with OCR.\n\n"
                "OCR makes mistakes — check every course, grade, and credit against the original, "
                "fill in blank (in-progress) grades, and add anything missed with “Add class”.")
        elif pr.scanned:
            from ..parsing.ocr import unavailable_hint
            self.hint.setText("⚠ Scanned/photo transcript — OCR engine not available for this "
                              "Python (see dialog). For now, use 'Add class' to enter by hand.")
            QMessageBox.warning(
                self, "OCR engine not available",
                "This transcript is a scan/photo, but the OCR engine isn't installed for the "
                "Python running this app.\n\n" + unavailable_hint()
                + "\n\nThen reopen the transcript. For now, use “Add class” to enter manually.")
        else:
            self.grade_spin.setValue(pr.student.expected_grade_level)
            self.hint.setText(f"Parsed {n} courses. Click a column header to sort; Enter opens a "
                              "dropdown; Ctrl+C/Ctrl+V copies a subject across rows."
                              + ("" if pr.checksum_ok else "  Credit checksum mismatch — review."))
        # Make the original transcript available beside the table. Auto-open for OCR results
        # (where checking against the image matters most); otherwise leave it a click away.
        self.viewer.load(self._transcript_path)
        self.btn_view.setEnabled(True)
        self.btn_view.setChecked(bool(pr.ocr))
        self._toggle_viewer()
        self._rebuild()

    # ---- reconcile table ----
    def _sort_by(self, col):
        order = Qt.SortOrder.AscendingOrder
        if self._sort_order.get(col) == Qt.SortOrder.AscendingOrder:
            order = Qt.SortOrder.DescendingOrder
        self._sort_order[col] = order
        self.table.sortItems(col, order)
        self.table.horizontalHeader().setSortIndicator(col, order)

    def _rebuild(self):
        self._loading = True
        courses = self.state.student.courses if self.state.student else []
        self.table.setRowCount(len(courses))
        for r, c in enumerate(courses):
            uncoded = not c.state_code
            self._set_item(r, 0, c.display_abbrev or c.full_title, course=c)
            self._set_item(r, COL_GRADE, c.letter_grade, editable=True)
            self._set_item(r, 2, f"{c.credits:g}")
            self._set_item(r, 3, str(c.grade_level or ""), editable=True)
            self._set_item(r, COL_CADR, self._current_cadr(c, uncoded), editable=True)
            self._set_item(r, COL_SUBJ, self._current_subject(c), editable=True)
            if uncoded:
                for col in range(len(COLS)):
                    it = self.table.item(r, col)
                    if it:
                        it.setBackground(QColor("#3A2E1C"))
            if c.grade_guess:  # amber = OCR-guessed grade, verify against the transcript
                gi = self.table.item(r, COL_GRADE)
                if gi:
                    gi.setBackground(QColor("#7A5D00"))
        self._size_dropdown_cols()
        self._loading = False

    def _size_dropdown_cols(self):
        """Width the Grade/Subject dropdown columns to their actual content (or header, whichever
        is wider) plus extra room — Grade +50%, Subject +30% — so values aren't clipped to '…'."""
        fm = self.table.fontMetrics()
        for col, header, factor in ((COL_GRADE, "Grade", 1.5), (COL_SUBJ, "Subject map", 1.3)):
            content = self.table.sizeHintForColumn(col)          # widest actual cell value
            header_w = fm.horizontalAdvance(header) + 28          # header text + sort-indicator room
            self.table.setColumnWidth(col, int(max(content, header_w) * factor))

    def _set_item(self, r, c, text, course=None, editable=None):
        item = QTableWidgetItem(text)
        is_editable = editable if editable is not None else (c in EDITABLE_TEXT)
        if not is_editable:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if course is not None:
            item.setData(_ROLE, course)
        self.table.setItem(r, c, item)

    def _current_cadr(self, c, uncoded):
        return "yes" if c.has_cadr_designation else ("unknown" if uncoded else "no")

    def _current_subject(self, c):
        ov = c.satisfies_override.get("wa_minimum")
        if ov:
            want_lab = "lab" in c.flags
            for name, mp in SUBJECT_MAP.items():
                if mp["wa_minimum"] != ov:
                    continue
                if ov == ["science"] and ("lab" in mp["flags"]) != want_lab:
                    continue
                return name
        if c.state_code:
            subj = self.state.catalog.state_code_subject_map.get(c.state_code[:2])
            if subj == "science":
                lab = "lab" in c.flags or "S" in c.designations
                return "Science - Lab" if lab else "Science - Non lab"
            if subj == "social_studies":
                return "(unmapped)"
            if subj == "health_fitness":
                return "Fitness" if any(k in c.full_title.lower()
                                        for k in ("fit", "pe", "physical", "sport")) else "Health"
            return {"english": "English", "math": "Math", "world_language": "World Language",
                    "arts": "Arts", "cte": "CTE"}.get(subj, "(unmapped)")
        return "(unmapped)"

    # ---- handlers ----
    def _course_of_row(self, row):
        it = self.table.item(row, 0)
        return it.data(_ROLE) if it else None

    def _item_changed(self, item):
        if (self._loading or not self.state.student
                or item.column() == COL_GRADE or item.column() >= COL_CADR):
            return  # Grade / CADR / Subject columns commit via their dropdown delegates
        c = self._course_of_row(item.row())
        if c is None:
            return
        self._push_undo()
        text = item.text().strip(); col = item.column()
        if col == 0:
            c.full_title = text; c.display_abbrev = text
        elif col == 2:
            try:
                c.credits = float(text)
            except ValueError:
                pass
        elif col == 3:
            c.grade_level = int(text) if text.isdigit() else None
        self.state.notify()

    def _apply_cadr(self, c, value):
        if c is None:
            return
        c.designations = [d for d in c.designations if d != "B"] + (["B"] if value == "yes" else [])

    def _apply_subject(self, c, value):
        if c is None:
            return
        if value in SUBJECT_MAP:
            mp = SUBJECT_MAP[value]
            c.satisfies_override = {"wa_minimum": mp["wa_minimum"], "cadr": mp["cadr"]}
            c.flags = [f for f in c.flags if f != "lab"] + (["lab"] if "lab" in mp["flags"] else [])
        else:
            c.satisfies_override = {}

    def _grade_commit(self, row, value):
        if self._loading:
            return
        c = self._course_of_row(row)
        if c is None:
            return
        self._push_undo()
        c.letter_grade = value
        if c.grade_guess:  # user just confirmed/changed it -> no longer an unverified guess
            c.grade_guess = False
            it = self.table.item(row, COL_GRADE)
            if it:
                it.setBackground(QColor("#3A2E1C") if not c.state_code else QBrush())
        self.state.notify()

    def _cadr_commit(self, row, value):
        if self._loading:
            return
        self._push_undo()
        self._apply_cadr(self._course_of_row(row), value)
        self.state.notify()

    def _subject_commit(self, row, value):
        if self._loading:
            return
        self._push_undo()
        self._apply_subject(self._course_of_row(row), value)
        self.state.notify()

    def _grade_changed(self, value):
        if self.state.student:
            self.state.student.expected_grade_level = value
            self.state.notify()
