# CPWD Tender Intelligence — session history & continuation

Snapshot of what exists, the current state of the data, and exactly how to pick
up. Last updated: **2026-09-12** (completeness & accuracy session).

---

## ▶ START HERE — next session

**THE SYSTEM IS COMPLETE AND SELF-CHECKING.** `python cpwd_selftest.py` passes
every invariant. Nothing is mid-flight; nothing is blocking.

| Artifact | State |
|---|---|
| `cpwd_documents.db` | 1.38 GB — 957 tenders, 2,604 documents, **253,450 pages**, 566M chars |
| Unreadable documents | **0** (was 34) |
| Tenders with no text | **0** (was 2) |
| Empty documents | 24, and **every one records why** (19 archive containers, 4 image-only renders, 1 not retained) |
| FTS5 index | 253,450 of 253,450 — rebuilt after OCR |
| Field values | 22,455 scored (1,718 high / 20,638 medium / 99 low), 0 NULL |
| Field provenance | **20,774 of 22,455 (92.5%) name the page they came from** (was 0) |
| Confidence roll-ups | 957 of 957 (was 955) |
| OCR | 1,647 pages at mean confidence 0.942 |
| Awarded rows with document ids | **110,203** (was 0) |
| Reports | CSV 1.4 MB · Excel 1.7 MB · dossiers 11.6 MB · bid briefs 7.7 MB |

**Accuracy against the portal's independently published figures:**

| field | before | after |
|---|---|---|
| estimated cost | 84.8% | **93.6%** |
| earnest money | 95.2% | **96.6%** |

### Run it

```powershell
cd C:\Users\reddy\Desktop\RACHISU_TRACK
python cpwd_run.py                          # self-test, headline numbers, open the reports
python cpwd_run.py --no-open                # terminal only
python cpwd_run.py --tender 22126           # one tender: documents, values, provenance, confidence
python cpwd_run.py --search "price escalation"
python cpwd_run.py --rebuild                # regenerate everything first, then the above
```

`RUN.cmd` is the same thing for double-clicking, and forwards any arguments.

`cpwd_run.py` runs the self-test **before** it opens anything and refuses to
open a report over a corpus that failed, unless given `--force`. It exits
non-zero on failure, so it also works as a CI check.

### Rebuild everything

```powershell
cd C:\Users\reddy\Desktop\RACHISU_TRACK
python cpwd_docs_extract.py --all                 # fields + confidence + provenance
python cpwd_search.py --rebuild                   # NOT --build after an OCR pass
python cpwd_docs_report.py --min-cr 15 --max-cr 50 --suffix _15_50cr
python cpwd_bid_brief.py  --min-cr 15 --max-cr 50 --suffix _15_50cr
python cpwd_selftest.py                           # must print "all checks passed"
```

### The only work left

1. **Long-tail OCR** — 20,359 scan pages are recorded; 1,647 are done. The rest
   sit inside documents that already extract fine, so this adds depth, not
   completeness. `python cpwd_ocr_pass.py --empty-first --workers 8`, ~8.5 h,
   resumable, then re-run `--rebuild` and the reports.
2. **41,678 awarded rows** still have no `pid`/`iid` — they have no counterpart
   in the opened list, so only a re-crawl of the awarded view can reach them.
3. **57 estimated-cost values still disagree with the portal.** They are banded
   `low` and listed by `cpwd_selftest.py`; each needs a pattern or a look.
4. Ground truth is still only the portal's two figures. Section C of the
   self-test catches *changes*, not errors.

---

## 0. 2026-09-12 session — what was wrong and what fixed it

Everything below was **measured against the portal's published figures**, not
assumed. Several long-standing beliefs in this document turned out to be wrong.

### 0a. 34 documents were never readable — all 34 now are

The harvest reported "0 failures" at tender level while 34 individual documents
sat with `extract_ok = 0` and `unsupported format`. Three formats the PDF
pipeline had never been taught:

| magic | n | what | how it is read now |
|---|---|---|---|
| `d0cf11e0` | 10 | legacy Word `.doc` (OLE2) | Word COM converts to PDF, then the normal PDF path |
| `526172..` | 19 | RAR archives of drawing sets | Windows ships libarchive as `tar.exe`, which reads RAR natively |
| `ffd8ffe0` | 5 | JPEG press notices, layout plans | RapidOCR |

`cpwd_recover.py` does all three **offline** — `--keep-pdfs` had retained the
portal's own zip per tender, so nothing was re-crawled. Result: **2,097,711
characters, 281 new documents out of the archives, 0 failures.**

**This mattered far more than 34-of-2,323 suggests.** Tenders **22126** and
**22128** (EMRS schools, ₹32.8 Cr and ₹32.2 Cr) publish their *entire* NIT as
`.doc` and nothing else. Both sat in the database with zero pages, zero
characters and zero fields — the only two genuinely empty tenders in the band.
They now hold 296 and 286 pages.

**All 281 archive members extracted text (934k chars) with none empty**, which
confirms the 2026-08-15 survey finding that CPWD drawing sets are born-digital
vector CAD rather than scans.

### 0b. "A table hit is exact; never overwrite it with a guess" — measured, and false for money

`extract()` gave table hits absolute precedence over the regex pass. Checked
against the portal over all 957 band tenders:

| field | table first | regex first |
|---|---|---|
| `estimated_cost` | 84.8% | **93.4%** |
| `earnest_money` | 95.2% | **96.7%** |

with **identical coverage** either way. A table cell is exact about *where* it
came from but not about *what* it is: `^Estimated Cost` matches a sub-component
row in a cost-breakdown table, and `^Earnest money` matched a contents-page
range ("124-127") and reported an EMD of **₹124**. The prose figure sits next to
its own label and is much harder to confuse. `REGEX_PREFERRED` now holds the two
money fields; everything else keeps table precedence, where it is not worse.

### 0c. A space inside a number cost ₹30 crore

`Estimated cost Rs. 30,73,77, 994/-` — a stray space after a comma in the PDF's
text layer. `AMT` stopped at the space and reported **₹3.07 lakh for a ₹30.7 Cr
tender**. Allowing one space after a comma fixes 3 values and breaks none.

### 0d. The single most valuable OCR target was excluded as a "drawing"

`cpwd_ocr_pass.DRAWING` ended in a CAD sheet-code alternative meant for
EL-01.pdf and WS-07.pdf. It also matched **`GCC2020.pdf`** — the 110-page
scanned General Conditions of Contract, attached byte-identically to 8 tenders.
**880 pages of contract terms, silently skipped.** Sheet codes carry at most
three digits, so the pattern now requires the hyphen or a short digit run.

### 0e. Identical files were being OCR'd once per tender

CPWD attaches the same standard annexes to tender after tender. The OCR pass now
OCRs one representative per `sha256` and copies the result to the rest: **8/8
duplicates served by copying 774 pages**, turning a 1,201-page job into 427.

### 0f. The OCR pass was starving its own workers

`pool.map()` was called once per document, so 14 workers sat idle at every
document boundary and a 3-page document left 11 of them doing nothing — 0.54
pages/s against a much higher ceiling. Pages are now streamed across document
boundaries from a producer thread with a bounded queue, so zip I/O and rendering
overlap with OCR instead of taking turns.

**But the ceiling is the model, not the scheduling.** Measured on identical pages:

| workers | 1 | 4 | 8 | 14 |
|---|---|---|---|---|
| pages/s | 0.31 | 0.73 | **0.89** | 0.86 |

**8 workers is the ceiling; 14 is slower.** Same shape as the crawler's "8 tabs
is no faster than 4". Budget ~0.45–0.9 pages/s, not cores × single-process rate.

### 0g. The awarded list did not need a re-crawl

Known gap #1 said all 151,881 awarded rows lack `pid`/`iid` and "needs a
re-crawl of that list". It does not. The two lists are the same tenders at
different statuses, and `tender_id` is stable between them. Over the 110,203
rows present in both, **the NIT number agrees 100% and the estimated cost agrees
100%** (`name_of_work` agrees only 3%, purely because the two views truncate the
description at different lengths). `cpwd_link_awarded.py` carries the ids across,
**but only where NIT and cost both agree**, so a coincidental id reuse cannot
attach the wrong documents. **110,203 of 151,881 rows (72.6%) linked, 0 crawled.**
The remaining 41,678 predate the opened list's retention window.

### 0h. Provenance, and why a backfill would not have held

`tender_fields.doc_uid` / `page_no` were NULL for all 22,371 values.
`cpwd_provenance.py` resolves them *after* extraction, in the same precedence
order extraction uses — table cell, then the field's own regex re-run page by
page, then a literal match, and only for values distinctive enough (>= 8 chars,
not a bare number) that finding one is actually evidence. Derived values
(`emd_pct_of_cost`) are recorded as unattributable rather than given a page.

**Crucially it is called from inside `cpwd_docs_extract.py`, not run as a
separate pass.** That file wrote `doc_uid, page_no` as literal NULL, so any
re-extraction would have wiped a backfill — the same drift that let
`extract_scored()` destroy all confidence data in §4c. **92.5% of values now name
their page**, and the dossier tooltips quote it ("found on p.33 of NIT.pdf").

### 0i. Other fixes

- **`cpwd_scraper.py` used `INSERT OR IGNORE`**, which never updates, so
  re-running it to "refresh" refreshed nothing. Now an upsert that updates
  status/cost/dates, never overwrites a known `pid`/`iid` with a blank, and
  leaves `docs_downloaded` (this project's own harvest state) alone.
- **`cpwd_search.py --build` is incremental** and skips pages already indexed —
  correct when pages are only added, wrong after an OCR pass rewrites the text
  of pages that are already in the index, which leaves the new text
  unsearchable. **`--rebuild` added; use it after any OCR run.**
- **`--force-empty`** OCRs every page of a zero-character document regardless of
  the 30%-image-area scan test, which never fires for a vector elevation or a
  small photographed list. Whatever is still blank afterwards gets a recorded
  reason, so "empty" is never indistinguishable from a silent failure.

### 0j. What the accuracy numbers actually say

The earlier claim that portal disagreements "proved to be genuine
document/portal discrepancies, not extraction errors" was **half right**:

- **Earnest money: true.** The remaining 31 disagreements sit 57–64% apart —
  exactly the documented "2% of cost vs the slab-capped amount" pattern.
- **Estimated cost: false.** The large gaps were parse errors (₹95,014 and
  ₹1,457,688 against portal figures of ₹30 Cr and ₹15 Cr). Fixing them moved
  agreement 84.8% → 93.6%. **57 still disagree and are listed by the self-test.**

### 0k. New files

| File | Purpose |
|---|---|
| `cpwd_recover.py` | Reads the three formats the pipeline could not: legacy `.doc`, RAR, JPEG. Offline. |
| `cpwd_provenance.py` | Resolves which document and page each extracted value came from. |
| `cpwd_link_awarded.py` | Carries `pid`/`iid` from the opened list to the awarded list, NIT+cost verified. |
| `cpwd_selftest.py` | Completeness invariants · accuracy vs the portal · regression fixture. |
| `cpwd_fixture.json` | 30 tenders, 695 values frozen. Re-baseline only with `--update-fixture`. |

---

Companion docs: `SCRAPER_README.md` (how to run) · **`CRITIC_REVIEW.md`
(phase-by-phase critique — read before extending anything)**.

---

## 1. What this project is

Two layers over the public CPWD e-tender portal (`https://etender.cpwd.gov.in/`):

1. **Metadata layer (COMPLETE)** — every tender row from both portal lists.
2. **Document layer (IN PROGRESS)** — for each tender, download its documents,
   read every line of every PDF, extract ~35 structured fields with a
   confidence score, store the text, and discard the binary.

**Scope decision (2026-07-26): the document layer is limited to tenders with an
estimated cost of ₹15–50 Cr.** That is the band actually bid on. It is enforced
in code (`BAND_MIN_CR/BAND_MAX_CR` in `cpwd_docs_fetch.py`), not just by a flag.

---

## 2. Current data state

### Metadata DB — `cpwd_output/cpwd_tenders.db` (147 MB) — **COMPLETE, untouched**
- **262,550 rows**: 110,669 opened + 151,881 awarded. PK `(tender_id, list_type)`.
- In the ₹15–50 Cr band: **957 opened** (all with `pid`/`iid`, so harvestable)
  and **1,139 awarded** (no `pid`/`iid` — see Known gaps).

### Document DB — `cpwd_output/cpwd_documents.db` (1.3 GB) — **COMPLETE**
- **957/957 band tenders**, 2,323 documents, 252,578 pages, 561M chars, 0 failures.
- 20,060 scored field values; 955 `tender_confidence` roll-ups.
- **FTS index rebuilt clean** on 2026-08-16 (the old 8,573 stale rows were dropped
  first with `DROP TABLE page_fts; DROP TABLE fts_indexed;`) — 252,578/252,578.
- PDFs retained: `_pdfs/` 8.6 GB (871 tenders) + `_survey_pdfs/` 739 MB (86).

### Reports — regenerated over all 957 on 2026-08-16
`cpwd_output/tender_master_15_50cr.{csv,xlsx}` (1.4 / 1.6 MB) ·
`tender_dossiers_15_50cr.html` (10.2 MB). All three now surface confidence — see §4c.

---

## 3. Files

| File | Purpose |
|---|---|
| `cpwd_scraper.py` | Metadata harvester (list → SQLite). Done; only needed to refresh. |
| `cpwd_docs_fetch.py` | **Main document pipeline.** POSTs to each tender's document page, downloads, extracts text + tables + OCR, scores confidence, stores, discards binaries. Resumable. |
| `cpwd_field_extract.py` | Text/tables → ~35 fields, with per-field type validators. |
| `cpwd_confidence.py` | Per-field confidence 0–1 + reasons; cross-checks against portal figures. |
| `cpwd_ocr.py` | Selective OCR of genuinely scanned pages (RapidOCR, no system install). |
| `cpwd_docs_extract.py` | Re-run field extraction over stored text (no re-downloading). |
| `cpwd_search.py` | FTS5 full-text search over every line. |
| `cpwd_docs_report.py` | CSV + Excel + browsable HTML dossiers. |
| `cpwd_purge_band.py` | Delete all out-of-band data, then VACUUM. |
| `cpwd_page_survey.py` | Classifies retained PDFs into the eight page classes above; reports what the text pipeline drops and extrapolates to the band. Reads binaries, so the classifier can change without re-crawling. |
| `cpwd_drawing_extract.py` | Vector drawing sheets -> title block, floor levels, revisions, dimensions, notes, plus a `text_layer` verdict flagging stroke-font content only vision can read. |
| `build_dashboard.py` | Metadata dashboard (262k rows). Unchanged this session. |

Dependencies added: `pymupdf`, `openpyxl`, `rapidocr-onnxruntime` (all pip, no
admin rights needed; **no Tesseract required**).

---

## 4. How to resume

```powershell
cd C:\Users\reddy\Desktop\RACHISU_TRACK

# 1. harvest the band (defaults are already 15-50 Cr; highest value first)
python cpwd_docs_fetch.py --tabs 4 --ocr-workers 6 --ocr-pages-per-doc 3

# 1b. survey instead: 80 RANDOM band tenders, keeping the PDFs, then classify.
#     --sample-seed is what makes the sample representative; plain --limit takes
#     the largest tenders and reports the top of the band as if it were the band.
python cpwd_docs_fetch.py --limit 80 --sample-seed 42 --ocr-workers 0 \
    --keep-pdfs cpwd_output/_survey_pdfs
python cpwd_page_survey.py --render 4

#    variants:
#    --ocr-workers 0          no OCR, ~5 h   (fastest complete run)
#    --ocr-pages-per-doc 3    bounded OCR, ~10-14 h   <-- pending decision
#    (no cap flag)            8 pages/doc, ~21 h
#    --retry-failed           redo failures
#    --refetch-empty          redo tenders that yielded zero text

# 2. drop out-of-band leftovers and reclaim space
python cpwd_purge_band.py --dry-run
python cpwd_purge_band.py

# 3. search index + reports
python cpwd_search.py --build
python cpwd_docs_report.py --min-cr 15 --max-cr 50 --suffix _15_50cr
```

Progress is written to `cpwd_output/docs_status.json` and `docs_log.txt`.
If routing misbehaves, delete `cpwd_profile_docs/` and relaunch.

---

## 4b. PAGE SURVEY (2026-08-15) — what is actually on the pages

Measured on **80 randomly sampled band tenders** (`--sample-seed 42`), 190
documents, 21,958 pages, 0.88 GB retained. The classifier's page count matches
the fetcher's own tally exactly.

| Page class | Share | Per tender | Read by |
|---|---|---|---|
| DIGITAL_TEXT | 72.5% | 199.0 | current pipeline |
| RULED_TABLE | 17.5% | 48.1 | current pipeline |
| SCAN_NO_TEXT | 7.3% | 19.9 | **OCR / vision** |
| VECTOR_DRAWING | 1.2% | 3.2 | `cpwd_drawing_extract.py` |
| NEAR_EMPTY | 0.8% | 2.1 | — |
| SHEET_VECTOR (A0/A1 CAD) | 0.5% | 1.4 | `cpwd_drawing_extract.py` |
| SCAN_WITH_TEXT | 0.3% | 0.8 | text ok, image lost |
| SHEET_RASTER (scanned sheet) | 0.0% | 1 in 80 | **vision only** |

Extrapolated to 957: **262,673 pages, 23,435 the text pipeline drops, 19,104
needing vision, 10.5 GB of PDF to retain, ~4 h to crawl at 4.13 tenders/min.**

**Findings that change the plan:**

1. **Hand-drawn drawings are essentially absent.** One raster sheet in 80
   tenders, and it is a *scanned CAD plot*, not a sketch. Drawing sets are
   born-digital vector CAD whose text extracts exactly and for free.
2. **But vector sheets still need some vision.** CPWD sheets mix TrueType text
   (extracts) with **SHX stroke-font lettering, which exports as bare line
   segments and is invisible to text extraction**. On the sample A0 sheet the
   whole drawing-status block is stroked, and *which* approval box is ticked is
   a filled rectangle — not text in any font. `extract_sheet()` returns a
   `text_layer.needs_vision_pass` verdict rather than a silent partial result.
3. **Drawings are concentrated, not spread.** Only **5 of 80 tenders** carry any
   drawing sheet; one has 57. The median band tender has none. Budget drawing
   work per *project*, not per tender.
4. **The scanned sheet exists because it carries signatures.** Tender 153341's
   set is 15 vector + 1 raster; the raster one is the site layout, printed,
   signed by ~12 CPWD officers by hand, and scanned back. The authorization
   chain is the unique content, and only vision reads it.
5. **Dimension units vary per drawing** — metres on the Pune sheet, millimetres
   on Rourkela. Read the notes block per sheet; a global assumption is a 1000x
   error.
6. **Storage was overestimated 2x by a biased sample.** The old 19.5 MB/tender
   came from 5 tenders taken cost-descending, i.e. the largest in the band. The
   random sample gives 11 MB/tender. This is why `--sample-seed` exists.

## 4c. CONFIDENCE — three bugs found and fixed (2026-08-16)

The scoring layer had been computing and storing confidence since July, but:

1. **The report never showed it.** `cpwd_docs_report.py` had zero references to
   `score` / `conf_band` / `tender_confidence`. Now: a sortable Confidence column,
   a *Needs review / Conflicts with portal / Low / Clean* filter, a red review
   block per affected dossier quoting the reason verbatim, per-value colour dots
   with the score on hover, and an Excel `Confidence` sheet (every value, sorted
   conflicts-first, colour-filled).
2. **155 of 161 high-confidence values were invisible** even so — the cross-checked
   `estimated_cost_num` / `earnest_money_num` fields, i.e. the *only* ones verified
   against an independent source, were in no dossier section. Added, plus a
   catch-all "Other extracted values" block so a new field cannot go unshown.
3. **The self-consistency check outranked the external one.** In `score_field`,
   the "EMD ≈ 2% of cost" heuristic ran *after* the portal cross-check and did
   `max(score, 0.90)`, so a value that disagreed with the portal by 64% scored
   0.9/high. CPWD slab-caps EMD on large works, so a figure can be exactly 2% of
   cost *and* contradict the published EMD. The portal now always wins
   (`conflicted(reasons)` guard). Verified: agreement still scores 0.97; the 2%
   boost still applies when the portal has no EMD to compare.

**And one bug this introduced:** `cpwd_docs_extract.py --all` wrote fields with
NULL score/band/reasons, wiping all confidence data, because `extract_scored()`
lived inside `cpwd_docs_fetch.py` where the re-extraction tool could not reach it
— exactly the drift the "keep extraction in `cpwd_field_extract`" comment was
meant to prevent. `extract_scored()` now lives in `cpwd_field_extract.py`, both
entry points import it, and `cpwd_docs_extract.py` writes scores *and* the
`tender_confidence` roll-up. Re-running it is now safe and is the way to re-score.

**Result across all 957:** 151 conflicting values across 149 tenders — **~15.6%
of band tenders have a cost or EMD in their NIT that disagrees with the portal's
own published figure.** Sampled ones proved to be genuine document/portal
discrepancies (the 2% formula vs the slab-capped amount), not extraction errors.
Every conflict is now banded `low`; 0 are banded above it.

Also fixed: `cpwd_search.py` crashed with `UnicodeEncodeError` on any hit
containing `₹` under the console's cp1252 codepage; stdout is now forced to UTF-8.
And the HTML dark-mode toggle never worked — `:root[data-theme=dark],` was
comma-joined to an `@media` rule, invalidating the whole block.

---

## 5. OCR level — RESOLVED (ran with none; targeted pass deferred)

**Decision taken 2026-08-16: harvest with `--ocr-workers 0`, OCR later.**

Measured on the harvested corpus, scans are *concentrated*, not spread: 66% of
documents have zero scan pages and the top 5 documents held 39% of them. So a
per-document cap is the wrong control — `--ocr-pages-per-doc 3` would have
reached only **11.4%** of scan pages while adding ~7.5 h to the critical path.

Running with no OCR took ~1h 30m and still recorded `documents.n_scan_pages`
throughout, so the **20,352 scan pages are an exact work-list**: the targeted
pass can now select documents by scan count instead of guessing a cap in advance.

### Original A/B (kept for the throughput numbers)

Measured by clean A/B on the same tenders:

| Setting | Throughput | 957 tenders | What it buys |
|---|---|---|---|
| No OCR | 6.85/min | **~5 h** | every digital-text page (99.86% of pages) |
| 3 scan pages/doc | not measured | ~10–14 h est. | opening pages of scanned corrigenda / GOs |
| 8 scan pages/doc | 0.77/min | ~21 h | measured setting |
| Every scan page | — | **~42 h** | + scanned drawing sheets (little prose) |

OCR recovered **0.14% of pages / 0.08% of text**, at mean confidence **0.95**.
It is genuinely valuable where it applies (it recovered a scanned Government
Order that native extraction reduced to 46 characters) but most scanned pages in
large civil tenders are **drawings**, which carry almost no prose.

**Scan pages are counted in `documents.n_scan_pages` even when OCR is off**, so a
targeted OCR pass remains possible later without guessing.

User was asked to choose and had not answered when the session ended.
**Recommendation: `--ocr-pages-per-doc 3`.**

---

## 6. Storage required (measured, not estimated)

Per band tender: **356 pages · 772k chars · 348 KB compressed text · 72 KB tables**
(measured on the *largest* tenders in the band, so an upper bound).

| Item | Size for 957 tenders |
|---|---|
| Text + tables (compressed) | **0.40 GB** |
| Metadata, fields, overhead | 0.06 GB |
| FTS5 search index (text held uncompressed) | 0.74 GB |
| **Total with search** | **≈ 1.2 GB** |
| Total without search index | ≈ 0.46 GB |
| *(if PDFs were kept instead)* | *12.4 GB* |

Existing `cpwd_tenders.db` (147 MB) + dashboard (49 MB) + CSV (121 MB) are separate.
**Nothing has been uploaded anywhere; everything is local.**

---

## 7. What works, verified

- **Direct document access.** `fnviewTenderDocuments(pid, iid)` is a plain form
  POST, so any tender's documents open from any page on the origin — no paging
  through 1,107 list pages.
- **PDFs are digital text, not scans** → no OCR needed for ~99.9% of pages.
- **Confidence cross-check already caught a real error:** tender 45101's
  estimated cost extracted as ₹1,500 vs the portal's ₹46.2 Cr → scored `low`
  with the conflict recorded. This is the feature to trust.
- 100+ tenders harvested with 0 failures before the resets; ~22 tenders/min is
  the portal's ceiling for small tenders (8 tabs is no faster than 4).

## 8. Known gaps

1. **Awarded tenders (151,881 rows, incl. 1,139 in band) have no `pid`/`iid`** —
   the metadata crawl only looked for `a.a_fnviewTenderDocuments`. Needs a
   re-crawl of that list, and it is **unconfirmed whether awarded tenders expose
   documents publicly at all**.
2. **No ground-truth fixture.** ~30 hand-verified tenders would protect against
   silent extraction regressions. Highest-value missing work.
3. **Field provenance columns (`doc_uid`, `page_no`) are still written NULL** —
   you cannot yet ask which page a figure came from.
4. **Report does not yet surface confidence.** `tender_fields.score/conf_band`
   and `tender_confidence` are populated, but `cpwd_docs_report.py` was written
   before them and does not highlight low-confidence values yet. **This is the
   first thing to finish next session.**
5. Cloud/Postgres: recommended SQLite for harvest → mirror to the local
   PostgreSQL 18 for querying. `cpwd_to_postgres.py` was proposed, not written.

## 9. Notes

- Metadata captured 2026-07-25/26. `INSERT OR IGNORE` never updates existing
  rows, so tender *statuses* go stale — needs an upsert to refresh.
- Chrome processes started ~15:04 belong to the user, not the crawler.
- Run OCR/crawl unattended: it needs a headed browser and steals no focus, but
  the machine should stay awake.

## 10. 2026-09-14 — per-tender dossiers, and drawings found by geometry

Two new pipeline stages plus a new report. All three run over the whole band;
nothing here is a one-off script.

```
python cpwd_drawings.py          # scan every tender's PDFs -> drawings_final.json
python cpwd_salient.py           # clauses specific to each tender -> salient.json
python cpwd_dossier.py --all     # 957 dossiers -> cpwd_output/dossiers/

python cpwd_run.py --dossiers              # all three, reusing stored indexes
python cpwd_run.py --dossiers --reindex    # rescan drawings + clauses first
python cpwd_run.py --dossiers --no-images  # text only, ~1 min
```

**Measured state:** 1,307 drawing sheets across **76 of 957** tenders;
15,177 specific clauses across 956 tenders; 957 dossiers, 207 MB with sheets
rendered. Serve them locally rather than opening 957 files by hand:

```
cd cpwd_output/dossiers && python -m http.server 8765 --bind 127.0.0.1
```

### 2026-09-15 -- and the tender's own lines above each sheet

The reverse view of the chips. Above a sheet, the figures and clauses that were
read off the pages around it: label, value or quote, and the page it came from.
`assign_related()` builds it, `related_block()` prints it.

Assigning rather than matching is the whole trick. Sheets usually run
consecutively, so a clause on p.43 is within twenty pages of the sheets on p.43,
p.44 *and* p.45 -- listing every match printed the same four clauses above each
of them, which is the repetition the document-wide chips were dropped for. Each
line is now given to the one sheet it sits nearest, so it appears exactly once
and a sheet with nothing near it prints no block at all. Lines are also deduped
on what is displayed: two clauses can share their first 150 characters, and the
quote is cut for display, so both rows read identically.

19 blocks, 37 lines, across 16 dossiers -- 305 of 1,307 sheets have a line
within twenty pages, and most of those collapse onto the nearest sheet.

### 2026-09-15 -- sheets beside the figures and clauses they sit near

A figure or a clause now shows the sheets that sit within +/-20 pages of it in
the same document, labelled "sheets on nearby pages", with the same hover
preview and click-to-expand as the Drawings section. Chips are `.shot` too, so
the existing JS picks them up; the arrow-key sequence is taken from
`#drawings .shot`, which holds each sheet exactly once, and a chip enters that
sequence at its own sheet rather than adding a duplicate.

Why proximity and not something stronger. **Text gives nothing**: across 1,660
clauses on tenders that have drawings, zero contain an extracted drawing number
and exactly one names a sheet title -- so no clause can be matched to a sheet by
what it says. **The document alone gives too much**: 45% of clauses and 40% of
figures cite a file that also holds sheets, but the median clause is 88 pages
from the nearest one, so every clause in a 600-page NIT ends up showing the same
three thumbnails. That was built, looked at, and thrown away -- it is repetition
wearing the costume of information. Within 20 pages the sheet is in the same
annexure as the line, which the page numbers actually support.

Coverage is deliberately narrow: 62 chip groups, 113 chips, on 16 dossiers.
Everything else shows nothing rather than a guess.

### 2026-09-15 -- ruled tables with vertical headers were still drawings

Found by hovering a chip: the preview was a page of INFORMATION AND INSTRUCTIONS
FOR BIDDERS. `is_drawing()` trusted `rot_frac >= 0.05` on its own, and rotated
lettering is not only CAD dimensions -- a QA test schedule, a UPS point table or
the NIT cover table sets its column headers vertically too. 307 such pages were
in the index.

The oversize clause still stands alone. The rotated clause now also requires
that the paths are not glyph outlines (`med_diag < 4.0`). Only `med_diag` is
tested here: a genuine floor plan can carry a dense schedule, and 16888 p.399
reads `ch_in2` 32.8 while being a FIRST FLOOR PLAN. Six random rejects were
rendered and all six were ruled schedule tables.

1,530 -> 1,307 sheets, 105 -> 76 tenders. Most of the chips disappeared with
them, which is the honest result: what had been sitting near the clauses was
mostly the NIT's own tables, since real drawings ship in a separate file.

### 2026-09-15 -- each sheet beside its own information

The Drawings section was a grid of thumbnails with a caption: you had to open a
sheet to learn what it was. It is now one row per sheet -- the thumbnail on the
left, and on the right the sheet's own facts: title block title (file name as
fallback), source file and page, drawing number, revision, sheet size, path
count. Hovering the thumbnail pops a 600px preview positioned in JS so it flips
side and stays on screen; clicking still opens the full lightbox, and arrow keys
still walk the set. The preview's `src` is set on first hover -- putting 24 full
sheets in the markup would undo the thumbnails.

Putting a title block in a labelled row raised the bar on it. The reader returns
the cell *next to* the one it wants often enough that 163 of 478 extracted
"scale" values were things like NORTH:, LEGEND:-, MINISTRY OF TRIBAL AFFAIRS and
once the Hindi for "date"; 31 of 182 drawing numbers were "S" or "PROPOSED"; and
revisions came back as "DATE OF ISSUE-" and whole project names. A caption can
carry that; a row headed **Scale** cannot. So each field is now checked for
shape -- `plausible_scale` wants a ratio or NTS, a drawing number wants a digit,
`plausible_revision` wants something like 0/R1/A -- and `tb_value` drops cells
that are just the label itself. A field that fails is omitted, never guessed.
The same filters run over the caption, which the preview and lightbox share.

What survives is real: GROUND FLOOR PLAN, TERRACE FLOOR PLAN, 3RD & 4TH FLOOR
PLAN, scales 1:10 through 1:1000, revisions 0/R0/R1/S.

Note `cpwd_dossier.py --tender X` rewrites index.html from that one tender and
sets its prev/next to None. To rebuild a subset, drive `build()` with the full
id list for `order` and finish with `--all --index-only`.

### 2026-09-15 -- text documents were showing up as drawings

`is_drawing()` admitted any page over 1,200 paths outright, and 261 of the 1,791
sheets were documents: ruled BOQ and schedule grids (dense ones reach 4,800
paths on their rules alone -- the band table above assumed 800), and prose whose
glyphs are vector outlines, where each letter is counted as a path. Four tenders
ship the same "4.2 Barricading Work and Worker Housing" page, each measuring
paths=1222, spans=78 with nothing extractable as text.

Two measures separate them, both recorded by the scanner now:

- `med_diag`, the median path bounding-box diagonal. A glyph outline is
  letter-sized (5-9 pt); a CAD segment is a short stroke (0.3-2.4 pt).
- `ch_in2`, characters per square inch. Prose and schedules run 17-72, a
  drawing's labels 0.1-17.

Reject on `med_diag >= 4.0 or ch_in2 >= 20` -- but **only where there is no CAD
signal**. Applying it everywhere rejected 46% of sheets including 563 oversized
or rotated-lettering pages; rendering those showed column layouts, sections and
floor plans. On a real A1 sheet the lettering is outlines too (`med_diag` up to
32), so the test destroys the sheets it is meant to protect. Oversize or rotated
lettering stays trusted on its own, exactly as before.

Result 1,791 -> 1,530 sheets, 135 -> 105 tenders. Known residual: about 1 in 6
of the 83 sheets still surviving on path count alone is not a drawing -- a NIT
cover page with a decorative border sits at `med_diag` 3.55, and tightening to
3.0 comes within 1.1 pt of a confirmed real drawing.

Re-running this needs a full `cpwd_drawings.py` scan: `--filter-only` re-applies
the rule to `drawings_raw.json`, which predates the two new fields, and a page
missing them falls through the text test as if it were a drawing.

### Why the drawing test is geometry and not a name or a keyword

A name filter is what once excluded `GCC2020.pdf`; and text cannot tell "is a
drawing" from "mentions a drawing" — a clause reading *"as per SLD drawing No.
CPWD/RBI/2021/EL/3/101"* carries DRAWING NO, SCALE and PLAN just like a real
sheet. Three text heuristics each passed their own numeric check and were each
still wrong; only rendering the hits and looking at them caught it.

Vector path count separates them — 13,664 paths on a civil sheet against 39–86
on a prose page — but **300 is not the threshold**: ruled BOQ and index tables
reach 800. Banding all 19,219 candidate pages:

| paths | pages | mean rotated-span fraction | larger than A3 |
|---|---|---|---|
| 300–500 | 12,382 | 0.005 | 0% |
| 500–900 | 4,956 | 0.006–0.016 | 0% |
| 900–1200 | 305 | 0.018 | 0% |
| 1200–2000 | 227 | 0.192 | 10% |
| >10000 | 829 | 0.400 | 67% |

Rotated lettering and oversized sheets appear together and only above ~1200
paths. Hence `is_drawing()`: `paths>=1200 or (paths>=400 and (rot_frac>=0.05 or
sheet>A3))`. Re-tune it with `cpwd_drawings.py --filter-only`, which re-applies
the rule to `drawings_raw.json` in seconds instead of re-reading every PDF.

### Gotchas worth not rediscovering

- **The PDFs are not on disk as PDFs.** Each tender's files are inside
  `cpwd_output/_pdfs/<tender_id>/DocumentsList.zip`; `documents.doc_path` says
  only `"TenderDocuments"`, the folder *inside* the archive. Open them with
  `fitz.open(stream=zf.read(name), filetype="pdf")`.
- 89 tenders have no local zip, so their sheets cannot be rendered at all, and
  `.rar` members were never retained — those are hard gaps, not bugs.
- `cpwd_salient.py` uses a blake2b digest, not `hash()`: `PYTHONHASHSEED`
  randomises str hashing and the document-frequency counts would differ per run.
- CPWD page furniture prefixes clauses on the same line in about a dozen
  spellings, the separator being whatever that PDF made of an en-dash. Strip it
  token-wise by *shape* (short, or few letters among digits/punctuation); an
  enumerated pattern either misses forms or eats into the clause.

### The dossier UI (rebuilt 2026-09-15)

`index.html` is a working surface, not a list: live search over work/tender
id/category, filter chips (each carrying its own count), sortable columns, a
running "N of 957" count. Each dossier has a sticky bar (back to index, tender
id, prev/next), a contents strip, and drawings as a **thumbnail grid** that opens
a lightbox (click, or arrow keys, Esc to close).

Sheets are rendered twice -- full at 1500px and a 460px thumbnail. The grid used
to load the full sheets and scale them in CSS, which pulled **5.0 MB** before a
24-sheet page showed anything; it now pulls **466 KB**.

`python cpwd_dossier.py --all --index-only` rewrites `index.html` from the
database in ~1 min without touching the dossier pages or re-rendering a single
sheet. Use it when iterating on the index.

Four bugs the one screenshot caught that the structural checks did not:

- `.lb{display:flex}` beats the UA's `[hidden]{display:none}` on specificity, so
  the lightbox covered every dossier on load. Needs `[hidden]{display:none!important}`.
- No `<meta charset="utf-8">`: `python -m http.server` sends no charset, the
  browser fell back to windows-1252, and every "·" rendered as "Â·".
- CPWD names carry the whole scope in one string; as an `<h1>` that is an
  eight-line heading. `split_name()` breaks on "SH:" (sub-head) -- the work is
  the heading, the sub-head is the line under it.
- A hard `name[:120]` on the index cut mid-word ("including street lightin").

### Known limits of these two stages

- Topic assignment is regex-based and lands in the wrong bucket roughly 1 in 8.
- ~1.3% of clauses still carry a fragment of page furniture.
- Only about a third of sheets yield a usable title block; the rest have text
  the vector layer does not resolve into labelled fields.
- `cpwd_dossier.py` renders at most 24 sheets per tender (`MAX_RENDERED`); the
  rest are listed with their source but not drawn.
