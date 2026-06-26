"""Config screen: theme (dark/light) and a font-size preset. Applies + persists live."""
from __future__ import annotations

from typing import Callable

from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
                             QRadioButton, QVBoxLayout, QWidget)

from .prefs import load_prefs, save_prefs

# Named presets (label -> base px). Ordered small to large.
FONT_PRESETS = [("Tiny", 11), ("Smaller", 12), ("Default", 14), ("Bigger", 17), ("Huge", 20)]


def _preset_label(pt: int) -> str:
    return min(FONT_PRESETS, key=lambda p: abs(p[1] - pt))[0]


class SettingsTab(QWidget):
    def __init__(self, apply_cb: Callable[[dict], None]):
        super().__init__()
        self.apply_cb = apply_cb
        self.prefs = load_prefs()

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        card = QFrame(); card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(14)

        title = QLabel("Display"); title.setObjectName("CardTitle")
        v.addWidget(title)

        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Theme"))
        theme_row.addStretch(1)
        self.dark_rb = QRadioButton("Dark")
        self.light_rb = QRadioButton("Light")
        grp = QButtonGroup(self)
        grp.addButton(self.dark_rb); grp.addButton(self.light_rb)
        (self.dark_rb if self.prefs["dark"] else self.light_rb).setChecked(True)
        self.dark_rb.toggled.connect(self._changed)
        theme_row.addWidget(self.dark_rb)
        theme_row.addWidget(self.light_rb)
        v.addLayout(theme_row)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("Font size"))
        font_row.addStretch(1)
        self.font_combo = QComboBox()
        for label, _pt in FONT_PRESETS:
            self.font_combo.addItem(label)
        self.font_combo.setCurrentText(_preset_label(self.prefs["font_pt"]))
        self.font_combo.currentTextChanged.connect(self._changed)
        font_row.addWidget(self.font_combo)
        v.addLayout(font_row)

        root.addWidget(card)
        root.addStretch(1)

    def _changed(self, *_):
        pt = dict(FONT_PRESETS)[self.font_combo.currentText()]
        self.prefs = {"dark": self.dark_rb.isChecked(), "font_pt": pt}
        save_prefs(self.prefs)
        self.apply_cb(self.prefs)
