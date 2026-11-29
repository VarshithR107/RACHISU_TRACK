# Critic review — CPWD tender document pipeline

A phase-by-phase critique of this system: what each phase actually does, what
went wrong while building it, what is still weak, and what would fix it.

Every number here is measured on this machine against the live portal, not
estimated. Where a limitation has no fix yet, it says so rather than papering
over it.

Last updated: 2026-07-26. Companion to `SCRAPER_README.md` (how to run) and
`CONTINUATION.md` (project state).

---

## Phase 0 — Metadata crawl (`cpwd_scraper.py`)

**What it does.** Pages the portal's server-side DataTables grid 100 rows at a
time into `cpwd_tenders.db`: 110,669 opened + 151,881 awarded = 262,550 rows.

### Challenges hit
| Challenge | Resolution |
|---|---|
| `login.html` / `TenderDetailsHome.html` return **HTTP 405 on a direct GET** | The SPA only works entered via root `/`; every phase now enters that way |
| Root routing is flaky — sometimes lands on `login.html` | Wipe `cpwd_profile/` and relaunch; bootstrap retries 4× |
| Menu links are hidden hover-elements, not hrefs | Fire them as JS clicks (`#a_TenderDetailsHome`) |

### Still weak
1. **The awarded list has no document IDs.** All 151,881 awarded rows were
   captured with empty `pid`/`iid`, because the extraction JS looked only for
   `a.a_fnviewTenderDocuments` — a class the awarded table apparently does not
   use. **Consequence: 58% of the database cannot be document-harvested at all
   without a re-crawl**, and it is not yet confirmed whether awarded tenders
   even expose documents publicly. Unresolved.
2. **No refresh strategy.** `INSERT OR IGNORE` on `(tender_id, list_type)` means
   re-running never duplicates — but it also never *updates*. A tender whose
   status moved from "Opened" to "Cancelled" keeps its stale status forever.
   Should be an upsert on the mutable columns.
3. **Counts drift from the portal.** The portal reported 111,169 / 152,481; we
   captured 110,669 / 151,881 — 500 and 600 short. Almost certainly rows added
   or removed mid-crawl (the list is live), but it was never reconciled, so a
   silent paging bug cannot be ruled out.

---

## Phase 1 — Reaching a tender's documents (`cpwd_docs_fetch.py`)

**What it does.** Reconstructs the portal's own form POST to
`/ViewTenderDocuments.html` and submits it with an arbitrary `pid`/`iid`.

### The key insight
The Action link is not a URL — it calls
`fnviewTenderDocuments(pid, iid)`, which fills hidden fields on the
`tenderDetailsHome` form and POSTs. Because it is a *plain form POST*, any
tender can be opened from any page on the origin. **This removed the need to
page through 1,107 list pages hunting for each row** — the difference between a
feasible run and an infeasible one.

### Challenges hit
| Challenge | Evidence | Resolution |
|---|---|---|
| XHRs are RSA-encrypted (`encrypt?generateKeyPair`, `handshake`) | captured `api_responses/*.json` | Abandoned plain-HTTP replay; drive a real browser. **This is the single biggest cost driver** — see throughput below |
| `evaluate()` raced the navigation it triggered | **35 of 40 tenders failed** at 4 tabs | Submit via `setTimeout(…, 0)` so `evaluate` returns first, wrapped in `expect_navigation` → 40/40, then 60/60 |
| Session token (`hdfgsajkl`) expires | — | `SessionExpired` detection re-bootstraps and requeues the tender |
| Bulk-download button sometimes absent/slow | ~1 in 60 | Falls back to clicking each document link and assembling a zip in memory |

### Still weak
1. **~22 tenders/min is a hard ceiling, and it is the portal's, not ours.**
   8 tabs measured *slower* than 4 (21.3 vs 22.75/min) — the server serializes.
   Consequences: the full opened list is ~3.5 days of wall-clock, and there is
   **no code change that fixes this.** Only narrowing the scope helps, which is
   exactly why the ₹15–50 Cr band (957 tenders, ~2–3 h) is the practical unit of
   work.
2. **A headed browser is required.** Never validated headless; the portal is
   fingerprint-sensitive enough that this was not worth risking mid-run.
   Consequence: the machine cannot be used for anything that steals focus.
3. **No politeness controls.** No inter-request delay, no backoff on 5xx, no
   `robots.txt` check. At 22/min against a government portal this has been fine,
   but the pipeline would keep hammering a struggling server rather than backing
   off. Should add exponential backoff on consecutive failures.
4. **Single browser context is a single point of failure.** If Chrome dies, all
   4 workers die. Resumability makes this survivable, not invisible.

---

## Phase 2 — Text extraction

**What it does.** Explodes each downloaded zip and pulls the text of every page
of every PDF with PyMuPDF, then **discards the binary** (the user's explicit
choice: 73 KB of text per tender vs 3.06 MB of PDF).

### The good news, measured
**CPWD NITs are real text, not scans** — 117 pages / 277,333 chars with zero
near-empty pages on the first document tested. No OCR anywhere in the pipeline.
Had they been scanned, this project would need Tesseract and roughly 100× the
CPU time.

### Challenges hit — two silent-data-loss bugs found in the live run
| Bug | Evidence | Resolution |
|---|---|---|
| Payloads not recognised as zips were stored as one file with **zero text** and the error string `"not a pdf"` | 3 of 147 documents, one of them 12.8 MB | `zipfile.is_zipfile()` instead of a `PK` magic check; gzip unwrapping; recursive nested zips; **unknown formats now record their magic bytes and length** so nothing fails anonymously again |
| `.docx` tender notices could not be read at all | `NIT44.docx` (tender 161838) | Added `.docx` (unzip `word/document.xml`) and `.xlsx` (openpyxl, for BOQ sheets) extraction |

Both were found only because the harvest logged per-document page counts. **A
pipeline that had reported "success" per *tender* would have hidden them.**

### Still weak
1. **Discarding the PDFs is irreversible, and it already bit.** Table geometry
   (Phase 3) can only be recovered from the binary. It is now extracted during
   the fetch — but **any future improvement needing PDF internals (images,
   drawings, signatures, layout) requires re-downloading**, at 22/min. This is
   the pipeline's most consequential design constraint. It is a deliberate,
   user-chosen trade; it is not free.
2. **Non-extractable formats are counted, not read.** `.doc` (old binary),
   `.dwg` drawings and `.pdf`s that are genuinely scanned yield a row with zero
   text. They are visible (`extract_ok=0` plus the reason) but not handled.
3. **"Every line" means every line of text.** Text inside images, stamps and
   signature blocks is not captured, and no OCR fallback is triggered when a
   page yields suspiciously little text. A scanned NIT would pass through as a
   near-empty document with `extract_ok=1`.
4. **Page text preserves lines but not layout.** Column-major reading order
   scrambles multi-column pages — the direct cause of the Phase 3 problem.

---

## Phase 3 — Field extraction (`cpwd_field_extract.py`)

**What it does.** Turns a tender's document text into ~35 structured fields
(EMD, completion period, submission/opening datetimes, performance guarantee,
security deposit, eligible classes, inviting officer, bid system …).

### This phase was rebuilt once, and the reason matters
The first version was regex-over-flattened-text. Measured on 139 tenders:

| Field group | Hit rate (regex only) |
|---|---|
| `dsc_class`, `nit_no`, `security_deposit`, `earnest_money` | 83–92% |
| `estimated_cost` | 71% |
| `period_of_completion` | 50% |
| `eligible_classes` | 8% |
| `doc_opening_datetime`, `financial_bid_opening`, `milestone_count`, `water_charges`, `work_category` | **2–4%** |

**Root cause, verified:** a CPWD NIT keeps its hard facts in *ruled tables*.
Flattened text emits them column-major, so `"Earnest money"` and
`"Rs.42,328/-"` end up separated by several unrelated cells — no same-line regex
can bridge that. `page.find_tables()` recovers the same table exactly:

```
['4', 'Earnest money',                            'Rs.42,328/-']
['5', 'Stipulated Period of completion of work',  '30 Days']
['7', 'Time & date of online opening of documents','16:30 Hours on 25/07/2026']
```

After making tables authoritative and regex the fallback, that tender went from
~7 fields to **32 of 38**.

### …and then the honest measurement contradicted that claim
The "7 → 32" figure is **misleading, and it was my own overclaim.** It compared
table-extraction against the *old, buggy* regex set (which had broken officer
patterns and 8 fewer fields defined). A clean A/B — the *same* 11 tenders, run
through both extractors, only the table input varying — shows:

| | field values found | avg per tender |
|---|---|---|
| regex only | 230 | 19.2 |
| tables + regex | 238 | **19.8** |

**Tables contribute +3.5%, not a transformation.** Nearly all of the real gain
came from fixing the regex patterns and adding fields, not from table geometry.

Two lessons, both worth more than the feature:
1. **A confounded comparison flattered a change I had already committed to.**
   Two variables moved at once and I attributed the whole delta to the one I was
   excited about. The clean A/B took five minutes and should have come first.
2. **197 tenders of completed work were discarded to enable this** (see
   Cross-cutting #2). Justified by an expected large gain; the measured gain was
   marginal. **In hindsight that was a bad trade.**

The full price, measured on the ₹15–50 Cr band: **3.4 tenders/min with table
extraction vs 5.36/min without** — a **35% throughput cost** (4.7 h instead of
3.0 h for 957 tenders) for +3.5% more fields.

Table extraction is nonetheless *kept*, for one defensible reason: it is exact
where regex is inference, and — because the PDF binaries are discarded — it can
never be added retroactively without a full re-download. It is insurance bought
at 1.7 hours on a background run. It is not the win it was first reported as,
and on a 110k-tender run that same trade would cost ~15 extra hours and should
be re-examined before starting one.

### The correction that mattered more than the improvement
Table extraction promptly produced **two confidently wrong values** on the next
tender: `earnest_money = 5` (actual: 11,248) and
`period_of_completion = "Not Applicable"`, from rows whose cells were merged or
shifted. Wrong data is worse than missing data, because it silently propagates
into every downstream report. Fixes:
- **per-field type validators** — money must parse ≥ threshold, durations must
  match `\d+ (day|week|month|year)`, datetimes must contain a date or time, and
  percentages must be 0–100;
- **a cross-field sanity check** — EMD is ~2% of estimated cost on ~98% of CPWD
  tenders, so a ratio outside 0.1–10% means a bad parse. The extractor then
  tries the other source, and if that also fails it **drops the field and
  records `emd_ratio_suspect`** rather than publishing a number it does not
  trust.

Both wrong values became correct (11,248 → 2.0%; "01 Month").

### Still weak
1. **Coverage is uneven by document template.** The electrical-division NIT
   still yields 19 fields to the building NIT's 32 — different divisions use
   materially different templates. Nothing is *wrong* in the sparse case, but
   "complete details for every tender" is **not** achieved uniformly, and hit
   rates on the ₹15–50 Cr band are not yet measured (that run is in flight).
2. **Table hint pages are capped at 40 per document.** Layout analysis costs
   ~50–150 ms/page. On a 342-page tender — the band average — tables past the
   40th hinted page are never examined. Facts buried deep in Schedule F of a
   long document can be missed.
3. **Validators catch type errors, not plausibility errors.** A completion
   period of "3 Days" on a ₹40 Cr project passes every check.
4. **First match wins.** Where a document restates a field (an amendment,
   corrigendum, or a recalled NIT bound into the same PDF), the extractor takes
   the first occurrence, which may be the superseded value. Corrigenda are not
   modelled at all.
5. **No ground-truth test set.** Correctness has been verified by reading
   individual tenders by hand. There is no fixture of, say, 30 tenders with
   manually confirmed fields to catch regressions — so the next pattern change
   could silently degrade a field and nobody would know. **This is the single
   most valuable missing piece of engineering.**

---

## Phase 4 — Storage

**What it does.** SQLite (`cpwd_documents.db`, WAL): `tender_detail`,
`documents`, `doc_pages` (zlib-compressed page text), `doc_tables`,
`tender_fields`, `progress`.

### Measured
- 73 KB per tender on disk; compression ratio **0.457** on page text
- Projections: **8.2 GB** for the opened list, 19.5 GB for both lists — against
  339 GB / 804 GB had the PDFs been kept

### Challenges hit
- 4 concurrent workers on one SQLite file — solved with a single writer
  connection behind an `asyncio` lock plus WAL. DB writes are ~2 ms against
  ~11 s/tender of portal wait, so there is no case for a heavier engine on
  ingest.

### Still weak
1. ~~Full-text search is not built yet.~~ **FIXED after this review** —
   `cpwd_search.py` now maintains an incremental FTS5 index over the
   decompressed page text (`--build` resumes; 8,573 pages indexed and searched
   successfully with ranked `bm25` snippets). Remaining caveat: index growth at
   full scale is still untested, and the FTS table duplicates the text
   uncompressed, so expect the DB to roughly double once everything is indexed.
2. **`doc_pages` will reach ~6.5 M rows** for the full opened list. Fine for
   SQLite, but an FTS index over ~14 GB of raw text will add several GB and take
   a long while to build. Untested at that scale.
3. **Cannot be pointed at a synced folder.** OneDrive/Drive rewriting the file
   under an active writer corrupts it. Crawl local, sync copies. Unenforced in
   code — it would be easy to add a path check that refuses to run.
4. **No integrity checks.** Nothing verifies a stored page against its source
   document (the sha256 is per file, and the binary is gone). A truncated
   download that still parses would be indistinguishable from a short document.
5. **`tender_fields` is key/value with a `(tender_id, field)` primary key**, so
   the `doc_uid`/`page_no` provenance columns are always written NULL. Provenance
   was designed in and then not wired up — you cannot currently ask "which page
   did this EMD figure come from?"

---

## Phase 5 — Reporting (`cpwd_docs_report.py`)

**What it does.** Joins list metadata + detail-page fields + extracted document
fields into one row per tender → CSV, multi-sheet Excel, and a self-contained
browsable HTML dossier report (filter, sort, per-tender expansion, and an
explicit "not found in this tender's documents" list).

### Deliberate choice
Full document text is **not** embedded in the HTML (957 tenders × ~300 KB would
be a ~290 MB page). Dossiers carry the structured fields and document inventory;
the text stays queryable in the database.

### Still weak
1. **Not yet run end-to-end** — it is written against the schema and the band
   harvest is still in flight. Unproven at 957 rows.
2. ~~Excel formula-injection exposure.~~ **FIXED after this review** — cells
   whose text begins `=`, `+`, `-` or `@` are prefixed with an apostrophe so
   Excel treats portal-supplied text as literal.
3. **The dossier shows what was found, but never how confident it is.** A
   table-sourced EMD and a regex-guessed one look identical. Provenance
   (Phase 4, weakness 5) would fix this; the review recommends surfacing it.
4. **No analysis, only arrangement.** It arranges the details as asked, but does
   not answer the bidding question behind the request — win-margin history,
   competitiveness by division, which offices recall tenders most.

---

## Cross-cutting

1. **Every design claim here that rested on a small sample turned out wrong.**
   Regex-only extraction looked fine on 3 hand-checked tenders and collapsed to
   2–4% on 139; table extraction then looked transformative on 1 tender and
   measured at +3.5% on 11. **Small samples flattered whichever version was
   being advocated at the time.** Treat anything measured on fewer than ~100
   tenders as provisional, including the current band hit-rates.
2. **197 tenders of completed work were deliberately discarded** when table
   extraction was added, because their text was already stored without table
   geometry and the binaries were gone. Cost: ~35 minutes of crawling, spent on
   a feature later measured at +0.6 fields per tender. **The trade was made on
   an unmeasured expectation and it did not pay off.** The general point stands
   and is the real lesson: because the source PDFs are discarded, storage-format
   changes are only cheap *before* a long run starts — so the format should be
   settled by testing on a handful of documents first, which is precisely what
   was not done.
3. **Scope honesty.** "Every document of every tender" is 262,550 tenders;
   what is actually achievable and in progress is **957 opened tenders in the
   ₹15–50 Cr band**. 151,881 awarded tenders are blocked on Phase 0's missing
   IDs, and the remaining ~109k opened tenders are a ~3.5-day run that has not
   been started.
4. **Nothing has left this machine.** No cloud upload, no external service.

## Ranked recommendations

| # | Action | Why |
|---|---|---|
| 1 | Build a 30-tender ground-truth fixture with hand-verified fields | Only way to stop silent extraction regressions (Phase 3, w5) |
| 2 | Build FTS5 + `cpwd_search.py` | Every line is stored but unsearchable; the report already claims otherwise (Phase 4, w1) |
| 3 | Wire up field provenance (doc_uid/page_no) and show confidence in the report | Distinguishes exact table hits from guesses (Phase 4 w5, Phase 5 w3) |
| 4 | Resolve whether awarded tenders expose documents; re-crawl their IDs if so | Unblocks 58% of the database (Phase 0, w1) |
| 5 | Escape `=`/`+`/`-`/`@` leading characters in Excel export | Formula-injection correctness (Phase 5, w2) |
| 6 | Add OCR fallback when a page yields < ~40 chars | Silent zero-text pages currently pass as success (Phase 2, w3) |
| 7 | Add backoff on consecutive portal failures | Politeness toward a government server (Phase 1, w3) |
