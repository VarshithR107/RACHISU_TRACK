# CPWD Tender Intelligence — system overview

> **Document harvesting** (reading the actual tender PDFs, not just the list
> metadata) is a second pipeline layered on this one:
>
> | script | purpose |
> |---|---|
> | `cpwd_docs_fetch.py`   | download every document of a tender, extract the text of every page, store it, discard the binary |
> | `cpwd_field_extract.py`| turn that text (+ recovered tables) into ~35 structured fields |
> | `cpwd_docs_extract.py` | re-run field extraction over stored text — no re-downloading |
> | `cpwd_search.py`       | FTS5 full-text search across every line of every document |
> | `cpwd_docs_report.py`  | CSV + Excel + browsable HTML dossiers |
>
> ```powershell
> python cpwd_docs_fetch.py --min-cr 15 --max-cr 50 --tabs 4   # harvest a value band
> python cpwd_docs_report.py --min-cr 15 --max-cr 50 --suffix _15_50cr
> python cpwd_search.py --build ; python cpwd_search.py "price escalation"
> ```
>
> **Read `CRITIC_REVIEW.md` before trusting or extending any of it** — it is a
> phase-by-phase account of the measured limitations, including two silent
> data-loss bugs found in a live run and a feature whose benefit was overstated.

A local system that captures CPWD e-tender data into a database and renders an
interactive bidding-intelligence dashboard. Everything runs on your machine; the
data comes from the **public** CPWD portal (no login required).

## Files

| File | Purpose |
|------|---------|
| `cpwd_scraper.py`   | Interactive browser harvester (opens Chrome, drives the portal) |
| `build_dashboard.py`| Reads the database → writes `cpwd_output/dashboard.html` |
| `cpwd_output/`      | All output (database, dashboard, snapshots, downloads) |
| `cpwd_output/cpwd_tenders.db` | SQLite database of every captured tender |
| `cpwd_output/dashboard.html`  | The interactive dashboard (double-click to open) |
| `cpwd_profile/`     | Chrome profile (kept between runs) |

## How the data is captured

The portal is a JavaScript app whose tender list is a **server-side DataTables**
grid backed by `TenderDetailsHomeJson.html`. The scraper drives that grid page by
page (100 rows/page) and stores every row. Key facts discovered:

- **Opened Tenders** list = 111,169 records · **All (awarded) Tenders** = 152,481
- Each tender's Action link (`a.a_fnviewTenderDocuments`, `data-pid`/`data-iid`)
  opens `ViewTenderDocuments.html`, which lists its documents and a
  **Bulk Download** button (a zip of all its PDFs).

## Running the scraper

```powershell
cd C:\Users\reddy\Desktop\RACHISU_TRACK
python cpwd_scraper.py            # opens Chrome, runs in the background
```

It watches `cpwd_output/commands.txt` — append one command per line:

| command | action |
|---------|--------|
| `openlist a_TenderDetailsHome` | load the **Opened Tenders** list |
| `openlist a_tenderAwardedDetails` | load the **All (awarded) Tenders** list |
| `meta opened`            | crawl the whole current list → SQLite (resumable, dedup) |
| `meta opened 20`         | crawl only 20 pages (2,000 tenders) |
| `meta opened 20 300`     | crawl 20 pages starting at page 300 (resume) |
| `docs 50`                | open the first 50 tenders on the list, save each detail + download its documents zip |
| `snap <name>`            | capture the current page (HTML, text, screenshot, tables, links, files) |
| `js <expression>`        | run arbitrary JS in the page (diagnostics) |
| `goto <url>` / `click <sel>` | navigate |
| `url` / `api` | status helpers |
| `quit` | close |

### Database schema (`tenders` table)
`tender_id, list_type, nit, name_of_work, office, est_cost_text, est_cost,
emd_text, emd, closing, opening, status, pid, iid, docs_downloaded, captured_at`

Numbers (`est_cost`, `emd`) are parsed from the ₹ text for analysis.

## Building / refreshing the dashboard

```powershell
python build_dashboard.py
```

Reads whatever is in the DB and writes `cpwd_output/dashboard.html`. Re-run any
time the crawl has progressed. The dashboard has KPI tiles, six charts (status,
value bands, top regions by count and by value, work-type mix, EMD ratio) and a
searchable/filterable/sortable table of every tender. It is self-contained and
theme-aware; open it by double-clicking.

## Scope notes / honesty

- **Metadata** for the entire 111k / 152k lists is feasible (~15–25 min per list).
- **Downloading every PDF** for 111k+ tenders is hundreds of GB and will be
  throttled by the portal — do it for a **shortlist** (`docs N` on a filtered
  list), not the whole database.
- Resumability: `meta` uses `INSERT OR IGNORE` on `(tender_id, list_type)`, so
  re-running never duplicates; pass a start-page to resume a specific point.
