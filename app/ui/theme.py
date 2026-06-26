"""Theme builder -- dark (default) and light palettes, with adjustable base font size."""

# Status colors (shared; tuned to read on both palettes).
OK = "#34D399"
WARN = "#FBBF24"
NEED = "#9CA3AF"
DANGER = "#FB7185"
RETAKE = "#FBBF24"

_DARK = dict(
    BG="#15171E", CARD="#1E2129", LINE="#2E323D", INK="#E7E9EE", MUTED="#9BA1AE",
    ACCENT="#818CF8", ACCENT_SOFT="#272A38", HEADER="#1A1D25", UNCODED="#3A2E1C",
)
_LIGHT = dict(
    BG="#F6F7F9", CARD="#FFFFFF", LINE="#E5E7EB", INK="#1E2230", MUTED="#6B7280",
    ACCENT="#4F46E5", ACCENT_SOFT="#EEF0FE", HEADER="#FFFFFF", UNCODED="#FFF7ED",
)


def palette(dark: bool) -> dict:
    return dict(_DARK if dark else _LIGHT)


def build_stylesheet(dark: bool = True, font_pt: int = 14) -> str:
    p = palette(dark)
    fs = font_pt
    return f"""
QMainWindow, QWidget {{ background: {p['BG']}; color: {p['INK']};
    font-family: 'Segoe UI', system-ui, sans-serif; font-size: {fs}px; }}
QLabel {{ background: transparent; }}

#HeaderBar {{ background: {p['HEADER']}; border-bottom: 1px solid {p['LINE']}; }}
#AppTitle {{ font-size: {fs + 4}px; font-weight: 600; color: {p['INK']}; }}
#AppSub {{ color: {p['MUTED']}; font-size: {fs - 2}px; }}

QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {p['MUTED']}; padding: 9px 18px;
    border: none; border-bottom: 2px solid transparent; font-weight: 500; }}
QTabBar::tab:selected {{ color: {p['ACCENT']}; border-bottom: 2px solid {p['ACCENT']}; }}
QTabBar::tab:hover {{ color: {p['INK']}; }}

QPushButton {{ background: {p['ACCENT']}; color: white; border: none; border-radius: 8px;
    padding: 8px 16px; font-weight: 500; }}
QPushButton:hover {{ background: {p['ACCENT']}; }}
QPushButton:disabled {{ background: {p['LINE']}; color: {p['MUTED']}; }}
QPushButton#Ghost {{ background: {p['CARD']}; color: {p['INK']}; border: 1px solid {p['LINE']}; }}
QPushButton#Ghost:hover {{ background: {p['ACCENT_SOFT']}; }}

QComboBox, QSpinBox, QLineEdit {{ background: {p['CARD']}; border: 1px solid {p['LINE']};
    border-radius: 7px; padding: 3px 8px; padding-right: 20px; min-height: 24px; color: {p['INK']}; }}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border: 1px solid {p['ACCENT']}; }}
QComboBox QAbstractItemView {{ background: {p['CARD']}; color: {p['INK']};
    selection-background-color: {p['ACCENT']}; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 20px; }}

QTableWidget {{ background: {p['CARD']}; border: 1px solid {p['LINE']}; border-radius: 10px;
    gridline-color: {p['LINE']}; color: {p['INK']}; }}
QHeaderView::section {{ background: {p['CARD']}; color: {p['MUTED']}; border: none;
    border-bottom: 1px solid {p['LINE']}; padding: 8px; font-weight: 600; }}
QTableWidget::item {{ padding: 5px 10px; }}
QTableWidget::item:selected {{ background: {p['ACCENT_SOFT']}; color: {p['INK']}; }}

#Card {{ background: {p['CARD']}; border: 1px solid {p['LINE']}; border-radius: 12px; }}
#CardTitle {{ font-size: {fs + 1}px; font-weight: 600; }}
QScrollArea {{ border: none; background: {p['BG']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {p['LINE']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {p['ACCENT']}; width: 16px; height: 16px;
    margin: -7px 0; border-radius: 8px; }}
"""
