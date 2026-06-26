# WA Credits Planner

An offline desktop tool for Washington State school counselors. It reads a student's WA State
Transcript and analyzes it against **both** the **Washington graduation requirements** (the
24-credit College & Career Ready framework) and **CADR** (the College Academic Distribution
Requirements for admission to WA public four-year universities), then helps build a 4-year plan
and export it to the Summit Washington Graduation Plan (Word) template.

Companion to the California [summit-ag-analyzer](https://github.com/MShiehEdu/summit-ag-analyzer).

## Download (no install required)

Grab the latest build from the **[Releases page](../../releases/latest)** — download
`WACreditsPlanner.zip`, unzip it anywhere, and double-click **`WACreditsPlanner.exe`**.
No Python, no setup, no terminal.

> First launch may show a blue Windows SmartScreen prompt (the app isn't code-signed) —
> click **More info → Run anyway**.

## What it does

- **Reads a WA transcript PDF** — including photos/scans, via built-in offline OCR.
- **Analyzes two standards side by side** — WA graduation (24-credit) and CADR, with subject
  buckets, lab-science tracking, retake flags, and the non-credit gates (High School & Beyond
  Plan, WA State History, Graduation Pathway).
- **Reconcile screen** — a spreadsheet-style table to correct anything the parser misread
  (dropdowns for grade / CADR / subject), with the original transcript shown side by side.
- **4-year planner** — slot future courses by year and see what each standard still needs.
- **Word export** — fills Summit's Washington Graduation Plan template.

## Privacy (FERPA)

Fully **offline**. No cloud, no telemetry, no network calls — transcripts and student data never
leave the counselor's computer. OCR runs locally with bundled models. Exports are written only
where the counselor chooses to save them.

## Running from source (developers)

```
pip install -r requirements.txt
python main.py
```

Building the standalone Windows app and the release/distribution process are documented in
[docs/BUILD.md](docs/BUILD.md).
