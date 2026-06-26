# OCR parser plan — photographed / scanned WA transcripts

## Problem
Some transcripts arrive as **photos or scans** (image-only PDFs, 0 extractable text). They use
the **same WA State Transcript layout** as digital ones, so the analyzer/engine is unchanged —
we only need an **OCR front-end** that yields a text/token stream the existing
`app/parsing/wa_transcript.py` parser can consume.

## Constraints
- **FERPA → offline OCR only** (no cloud Vision/Textract).
- OCR is never perfect; **numbers (credits, GPA) and 5-digit state course codes** are where errors
  hurt most → output must be **human-verified**, not trusted.

## Pipeline
1. **Detect** image-only PDF (0 text chars + embedded image) in `parse_transcript` → OCR branch.
2. **Render** page(s) to ~300 dpi image (PyMuPDF `get_pixmap`).
3. **Preprocess** (OpenCV/Pillow): grayscale → deskew → Otsu binarize → upscale.
4. **OCR with word boxes** (`image_to_data`): word text + bbox + confidence.
5. **Reconstruct**: cluster words to lines by y; split the two columns by x-gap; order columns;
   emit token lines → feed existing `_parse_records` (GRADE + cred + cred) + section logic.
6. **Validate** with the existing checksum: summed parsed credits vs printed "Cumulative" line.
7. **Hand off to the reconcile table** (already editable): OCR pre-fills rows; flag low-confidence
   words for the counselor to correct.

## OCR engine decision
- **Tesseract** (pytesseract): offline, small, mature; needs the Tesseract **binary** bundled on
  Windows. Recommended default.
- **EasyOCR / PaddleOCR / docTR**: offline, pip-installable with bundled models (no separate
  binary) but heavy (PyTorch, 100s of MB). Worth a feasibility bake-off vs Tesseract on real photos.

## Phased build
1. **Feasibility**: install Tesseract, OCR a real photo, eyeball accuracy on numbers/codes.
2. **Coordinate reconstruction** → feed existing parser → checksum.
3. **Confidence flagging** in the reconcile table for human review.

## Reuse
- Engine, requirement configs, reconcile UI, and `_parse_records` are all reused.
- New code is isolated to an `ocr` module + one detection branch in `parse_transcript`.
