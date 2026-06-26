# WA Credits Planner — Design Doc

A FERPA-safe, fully offline desktop tool for Summit Public Schools (WA) counselors. It
ingests a Washington State High School Transcript (or manually-entered out-of-state /
international coursework), and reports — side by side — a student's progress toward **WA
graduation** and **CADR** (public 4-year admission), plus how many courses they realistically
have left and whether grade-level placement is feasible.

This is a sibling to the California `summit-ag-analyzer`, but a **new, standalone app** with a
distinct look. The retired `wa-gpa-auditor` is not a dependency.

---

## 1. Goals & non-negotiables

- **Two standards, side by side:** WA Minimum (graduation) and CADR (admission). SPS's own
  stricter requirements are *reference only*, not a gate — transfers aren't held to them. **No A-G.**
- **FERPA / offline:** no cloud, no telemetry, no auto-update callbacks, no temp files. Exports
  are built in-memory. All student data stays on the device. The user may *choose* to upload an
  exported file to their district Google Workspace.
- **Advising aid, not adjudicator:** the "can they stay at grade level / be held back" output is a
  decision-support prompt for a counselor, never an automated verdict.
- **Accommodate messy reality:** out-of-state/international transcripts, fractional credits,
  pending grades, retakes, waivers, and transcripts that do/don't carry CADR designations.

## 2. Tech stack

- Python + **PyQt6** (matches existing Summit tools; native, offline).
- **PyMuPDF** for transcript text extraction.
- **ReportLab** for PDF export; **python-docx** for editable `.docx` export.
- Config-driven rules: requirement standards and the Summit catalog live in `config/*.json` so
  non-engineers can edit them without touching code.

## 3. The two standards (summary)

| Subject | WA Minimum | CADR |
|---|---|---|
| English | 4.0 | 4 (≥3 college-prep; ESL = elective only) |
| Math | 3.0 | 3 — through Algebra II / Integrated III (stats, CS, logic, bridge **not** accepted for the 3) |
| Senior-yr quantitative | — | 1 (more math, stats/applied, **algebra-based science**, AP CS A, Bridge to College) |
| Science | 3.0 (2 lab) | 3 — 1 algebra-based, 1 bio/chem/physics, 2 lab |
| Social studies | 3.0 (US Hist 1.0, World Hist 0.5, Civics 0.5, elective 1.0) | 3 (history/social sciences; religion, consumer econ, student gov, community service excluded) |
| World language | 2.0 (PPR-substitutable; proficiency waiver) | 2 same language (proficiency waiver; MS HS-level counts) |
| Arts | 2.0 (1 PPR-substitutable) — **VERIFY split** | 1 (fine/visual/performing, or 1 credit beyond minimum in another CADR subject) |
| Health | 0.5 | — |
| Fitness | 1.5 (waiver-eligible, 0.5 increments) | — |
| CTE | 1.0 | — |
| Electives | 4.0 | — |
| **Total** | **24** | (admission also requires GPA ≥ 2.0) |
| Non-credit | Graduation Pathway, High School & Beyond Plan, WA State History | — |

Sources: WSAC CADR (eff. 2022-08-01), SBE graduation pages + FAQs, and Summit's WA planning doc.
Rules live in `config/wa_minimum.json` and `config/cadr.json`.

## 4. Data model

**Student**
- `name`, `student_id`, `ssid`, `dob`
- `expected_grade_level` (primary placement input; we do not store an intended grad year — it
  changes yearly. Grad year may be read from the transcript's "Graduation Requirements Year".)
- `transfer_status`: `none | in_state | out_of_state | international`, with entry grade/date
- `flags`: `entered_out_of_state_11_12` (→ WA State History exempt), applied waivers, etc.
- `schools_attended[]`, `cumulative_gpa`

**Course**
- `full_title` (internal) + `display_abbrev` (UI)
- `catalog_id` if matched to the Summit catalog
- `state_course_code`, `district_code`, `designations[]` (B, S, Q, A, R, C, T, …)
- `subject` (from state code → fallback to title keywords)
- `term` (MO/YR), `grade_level_when_taken`, `school`
- `credits_earned`, `credits_attempted` (raw) and `credits_wa` (normalized)
- `letter_grade`, `status`: `completed | in_progress | planned`
- `cadr_designation`: `yes | no | unknown` (from `B` designation; advisor-overridable)
- `satisfies`: per standard, the **set** of bucket ids it can fill (from catalog or manual map)
- derived flags: `is_lab`, `is_algebra_based`, `is_ap`, `retake_candidate`, `pending`

**RequirementStandard** (from JSON): list of buckets `{id, label, credits_required, sub_buckets[],
rules{min_lab, same_language, …}, flexible}`, plus non-credit requirements and waiver definitions.

**SummitCatalog** (from JSON): per course → default `satisfies` sets, credit value, flags, abbrev.

## 5. The matching engine

Per standard, keep **two parallel ledgers**:
1. **Subject buckets** — shared courses allowed (a true double-count fills multiple buckets).
2. **Total credit count** — each course counted **once** toward the 24.

So double-satisfaction (APES, etc.) fills two buckets but does **not** reduce the 24 total; it
**frees an elective slot.** Allocation order:
1. Apply true by-rule double-counts (e.g., APES → science + CTE on WA; science + senior-quant on CADR).
2. Fill still-unmet **required** buckets first.
3. Spill genuine surplus into **flexible** buckets (electives; CADR arts via "1 beyond minimum").

Projections: compute `completed`, then `+ in_progress`, then `+ planned` separately so the readout
can say "on track *if planned/in-progress courses pass*."

**Waivers & substitutions** (always logged, never silent):
- PE/Fitness waiver — 0.5-credit increments, stackable; reduces the fitness requirement.
- Local credit waiver — up to 2 credits for individual circumstances; readout still shows the real
  gap ("could meet 24 if…").
- World-language proficiency — award 1–4 credits by proficiency (Novice Mid 1 / Novice High 2 /
  Intermediate Low 3 / Intermediate Mid+ 4); satisfies WL on both standards; surplus → electives.
- Personalized Pathway Requirement (PPR) — extra math/science/world-language tied to the student's plan.
- WA State History — exempt for out-of-state 11th/12th transfers; otherwise assign async tests.

**Retake policy:** flag any grade of **D or below** as a retake candidate **unless** the class is
non-essential, has no Summit equivalent, or retaking would prevent on-time graduation. The engine
flags; the counselor decides.

**Pending grades:** when a transcript is missing the most recent term (e.g., Jack's SY25–26
semester 2), mark those courses `in_progress` and raise a "grades pending" flag — final outcomes
affect both the ledgers and the capacity verdict.

## 6. Capacity model

- Base capacity = **6 academic blocks per year** until end of grade 12.
- `remaining_blocks = (12 - expected_grade_level + 1 partials) × 6` (computed from expected grade).
- **Health** (async self-tests) and **PE/Fitness** (earned during Expeditions) do **not** consume
  the 6 blocks — exclude them from the capacity math.
- **Expeditions** are a flexibility release valve: students can earn online-college credits and
  ~1.5 PE credits/year there. We do **not** count these in base capacity, but the verdict notes
  them so a student needing more than the blocks allow isn't reported as fully locked out.
- Verdict = required-courses-remaining vs. remaining blocks → `on track | tight | at risk`, phrased
  as an advising prompt.

## 7. Parsing strategy

WA State Transcript is highly structured — lean on it:
- **State Course Code → subject:** first 2 digits (OSPI/CEDARS): `01` English, `02` Math, `03`
  Science, `04` Social Studies, `05` Fine Arts, `08` Health/Fitness, `22` CTE, `24` World Language.
  Classify by code first; fall back to title keywords only when code is absent.
- **Designation column:** `B`=CADR, `S`=Science Lab, `Q`=Quantitative, `A`=AP, `R`=Running Start,
  `C`=College in HS, `T`=CTE Dual Credit. Read CADR-eligibility and lab status directly.
- **"Additional State Requirements" block:** parse HSBP / WA State History / Graduation Pathway
  (Met/Not Met) straight into the non-credit checklist.
- **Credit normalization:** sum varying credit values — 1.0 (Summit), 0.5 (Seattle semesters),
  0.33/0.34 (French trimester), 0.25/0.19/0.13 (Waldorf). International/transfer rows often lack
  state codes → route to manual mapping.
- **Two entry paths** (separate tabs): (a) load a WA State Transcript; (b) manual entry for
  out-of-state/international, with a per-course mapping row (buckets per standard, normalized
  credits, CADR-eligible toggle).

Per the user's sequencing: design first, then harden the parser. The parser is unproven and will
be iterated against real transcripts (Jack, Kahealani, and more).

## 8. UI screens

1. **Profile** — student info, expected grade, transfer status + exemption flags, capacity config.
2. **Courses / Reconcile** — two entry paths (WA transcript | manual). Per-course status + CADR (B)
   tri-state. (Color coding is shown on the analysis screen.)
3. **Analysis dashboard** — WA | CADR side by side; each bucket shows met/partial/none, **the
   courses that satisfy it**, sub-buckets (SS, health/fitness), lab markers; capacity verdict
   banner (concise); flags strip (pending, retakes, non-credit checklist); double-count callouts;
   WL proficiency control. Status colors: green=met, yellow=partial/in-progress, white=none yet.
4. **Planner** — remaining years × subjects; drop in planned Summit courses (abbreviated chips);
   both ledgers + capacity update live.

## 9. Output / exports

- **PDF** (print-friendly) **and editable `.docx`** (opens cleanly in Google Docs). Both offered —
  not everyone has Word locally.
- Contents: student info header; remaining credits for WA and CADR; planned courses for the
  remaining years; double-count options; capacity verdict; flags/checklist. FERPA footer.

## 10. Config files

- `config/wa_minimum.json` — WA graduation buckets, sub-buckets, non-credit requirements, waivers.
- `config/cadr.json` — CADR buckets and rules, admission GPA gate.
- `config/summit_catalog.json` — Summit courses (full title, abbrev, state code, credits, per-standard
  `satisfies`, flags) + the state-code→subject map.
- `config/settings.json` — capacity defaults, GPA scale, app constants.

## 11. Open action items (user to confirm internally)

1. **APES — 1 or 2 credits?** (observed 1.0 on transcript). Affects double-count math.
2. **Can excess Expedition PE count toward the Personalized Pathway Requirement?**
3. **Mentor SDL** elective-credit application rules (applied some years, not others).
4. **Verify** the exact WA Arts (2.0?) / World Language (2.0) / PPR credit split against SBE
   class-year pages + Summit policy before finalizing `wa_minimum.json` totals.

## 12. Build roadmap (proposed)

1. ✅ Spec + config foundation (this commit).
2. Engine on hand-entered courses (no parsing) — prove the two-ledger + double-count + capacity math
   against Jack and Kahealani by typing their courses in.
3. WA transcript parser (state codes, designations, summary, additional requirements).
4. UI (the four screens) wired to the engine.
5. Manual-entry / out-of-state reconciliation path.
6. PDF + DOCX export.
7. Harden parser against more real transcripts.
