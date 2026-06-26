"""Offline OCR for photo/scanned WA transcripts (rapidocr-onnxruntime, CPU, no system binary).

Renders each page, OCRs to positioned word boxes, then reconstructs a line/token stream the
existing `wa_transcript` parser can consume: split the page into two columns (the WA academic
record is two-column), cluster boxes into rows, order each row left-to-right. OCR is imperfect —
results are meant to PRE-FILL the reconcile table for human verification, not to be trusted.
"""
from __future__ import annotations

import sys

_engine = None
_import_error = None


def ocr_available() -> bool:
    global _import_error
    try:
        import rapidocr_onnxruntime  # noqa: F401
        _import_error = None
        return True
    except Exception as exc:  # noqa: BLE001
        _import_error = exc
        return False


def unavailable_hint() -> str:
    """Actionable message when OCR can't load -- which Python is running, and how to install."""
    msg = ("The OCR engine isn't available in the Python running this app:\n"
           f"    {sys.executable}\n\nInstall it into THAT Python, then restart:\n"
           f'    "{sys.executable}" -m pip install rapidocr-onnxruntime')
    if _import_error is not None:
        msg += f"\n\n(import error: {_import_error})"
    return msg


def _engine_instance():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def ocr_lines(doc, dpi: int = 200, y_tol: int = 28, progress=None) -> list[str]:
    """Return reconstructed text lines (left column top-to-bottom, then right column) per page.

    `progress`, if given, is called as progress(pages_done, page_count) at the start of each page
    so a caller can show page-by-page progress (OCR has no finer-grained signal within a page)."""
    import numpy as np

    eng = _engine_instance()
    out: list[str] = []
    for p in range(doc.page_count):
        if progress is not None:
            progress(p, doc.page_count)
        pix = doc[p].get_pixmap(dpi=dpi)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 4:
            img = img[:, :, :3]
        res, _ = eng(img)
        if not res:
            continue
        mid = pix.width / 2
        for left in (True, False):  # left column first, then right (reading order)
            boxes = [b for b in res if (b[0][0][0] < mid) == left]
            boxes.sort(key=lambda b: b[0][0][1])  # by y (top of box)
            row, last_y = [], None
            for b in boxes:
                y = b[0][0][1]
                if last_y is not None and abs(y - last_y) > y_tol:
                    out.append(_join(row)); row = []
                row.append(b); last_y = y
            if row:
                out.append(_join(row))
    return out


def _join(row_boxes) -> str:
    row_boxes.sort(key=lambda b: b[0][0][0])  # left-to-right
    return " ".join(str(b[1]) for b in row_boxes)
