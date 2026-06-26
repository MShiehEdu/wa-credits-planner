"""Small shared widgets."""
from __future__ import annotations

from PyQt6.QtWidgets import QComboBox


class NoScrollComboBox(QComboBox):
    """A combo box that ignores the mouse wheel, so scrolling the page over it scrolls the
    page instead of changing the selection (and accidentally triggering actions)."""

    def wheelEvent(self, event):  # noqa: N802 (Qt naming)
        event.ignore()
