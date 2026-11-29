# Rachisu Track

**Construction project management and CPWD tender intelligence platform for Rachisu Constructions, Bangalore.**

Rachisu Track is an integrated digital operations platform for construction contracting. It combines a full-stack **web application** (expense management, procurement, inventory, attendance, payments, GST compliance) with a local **CPWD tender intelligence engine** that scrapes, parses, and analyzes government tenders from the CPWD e-tender portal.

> **Production:** [app.rachisu.com](https://app.rachisu.com) — self-hosted on OCI via Coolify.

---

## 📁 Project Structure

```
RACHISU_TRACK/
├── rachisu-app/              # Web app (git submodule) — Next.js + TypeScript + Supabase
│   ├── web/                  # Frontend — React + Vite + Tailwind
│   ├── server/               # API server
│   └── data/                 # Seed/fixture data
│
├── cpwd_scraper.py           # Interactive browser scraper (Playwright + Chrome)
├── cpwd_run.py               # Front door — self-test + open reports
├── cpwd_docs_fetch.py        # Download & extract text from tender PDFs
├── cpwd_docs_extract.py      # Re-run field extraction (no re-downloading)
├── cpwd_docs_report.py       # Generate CSV, Excel & HTML dossier reports
├── cpwd_field_extract.py     # Extract ~35 structured fields from document text
├── cpwd_search.py            # FTS5 full-text search across all tender pages
├── cpwd_bid_brief.py         # Generate bid brief summaries
├── cpwd_dossier.py           # Build per-tender dossier pages
├── cpwd_drawings.py          # Extract & process construction drawings
├── cpwd_drawing_extract.py   # Drawing page extraction pipeline
├── cpwd_ocr.py               # RapidOCR for scanned pages inside tender PDFs
├── cpwd_ocr_pass.py          # Parallel OCR pass over the document corpus
├── cpwd_confidence.py        # Confidence scoring for extracted fields
├── cpwd_provenance.py        # Provenance tracking (which page a value came from)
├── cpwd_salient.py           # Extract salient terms from documents
├── cpwd_link_awarded.py      # Link awarded tenders to document records
├── cpwd_page_survey.py       # Survey and classify all document pages
├── cpwd_purge_band.py        # Purge tenders outside a value band
├── cpwd_recover.py           # Recovery/repair tool for broken records
├── cpwd_selftest.py          # Self-test suite — validates entire corpus
├── build_dashboard.py        # Build interactive HTML dashboard from DB
├── serve_dossiers.py         # Threaded HTTP server for dossier browser
│
├── cpwd-tender-tracker/      # Node.js tender tracker (Express + Playwright + SQLite)
│   ├── scraper/              # JS scraper modules
│   └── server/               # Express dashboard server (port 4000)
│
├── design-references/        # UI design reference screenshots & tools
├── literature_survey/        # Academic literature survey (papers, slides, reports)
│
├── RUN.cmd                   # Double-click launcher for cpwd_run.py
├── SERVE.cmd                 # Start both dashboard servers (ports 4000 & 8000)
├── STOP.cmd                  # Stop the servers
│
├── ONBOARDING.md             # New engineer onboarding guide
├── SCRAPER_README.md         # CPWD scraper system documentation
├── CONTINUATION.md           # Session history & data state snapshot
├── CRITIC_REVIEW.md          # Phase-by-phase review of limitations
└── cpwd_fixture.json         # Test fixture data
```

---

## ⚙️ Prerequisites

### System Requirements

| Tool | Version | Purpose |
|------|---------|---------|
| **Python** | ≥ 3.10 | CPWD scraper & intelligence pipeline |
| **Node.js** | ≥ 20 | Web app & tender tracker dashboard |
| **npm** | ≥ 10 | Node package management |
| **Git** | any recent | Version control |
| **Google Chrome** | latest | Playwright drives a real Chrome window |

### Check Your Versions

```powershell
python --version      # need >= 3.10
node --version        # need >= 20
npm --version         # need >= 10
git --version         # any recent
```

**Install missing tools:**
- **Python:** [python.org/downloads](https://www.python.org/downloads/) (check "Add to PATH")
- **Node.js:** [nodejs.org](https://nodejs.org/) (LTS recommended), or via `nvm install 20`
- **Git:** [git-scm.com](https://git-scm.com/downloads)

---

## 🚀 Installation

### 1. Clone the Repository

```powershell
git clone --recurse-submodules https://github.com/VarshithR107/RACHISU_TRACK.git
cd RACHISU_TRACK
```

> If you already cloned without `--recurse-submodules`, run:
> ```powershell
> git submodule update --init --recursive
> ```

### 2. Install Python Dependencies

```powershell
pip install playwright pymupdf rapidocr-onnxruntime python-docx python-pptx openpyxl
```

`pymupdf` reads the tender PDFs and `rapidocr-onnxruntime` does the OCR. Its models ship inside the package, so there is nothing else to install (no Tesseract).

Then install the Playwright browser:

```powershell
python -m playwright install chromium
```

### 3. Install Node.js Dependencies

**For the tender tracker dashboard:**
```powershell
cd cpwd-tender-tracker
npm install
cd ..
```

**For the web app (rachisu-app):**
```powershell
cd rachisu-app
npm install
cd ..
```

### 4. Environment Setup (Web App Only)

The web app (`rachisu-app/`) requires a `.env.local` file with Supabase credentials and other secrets. This file is **not committed** to the repo. Contact the project admin for the environment bundle.

Required environment variables are listed in `rachisu-app/CLAUDE.md` → "Required Environment Variables".

### 5. Restore the Scraped Data (optional, ~11 GB)

The scraped data (`cpwd_output/`, `cpwd-tender-tracker/data/`) is too large for git and is published as split archives on the [`data-2026-11-29` release](https://github.com/VarshithR107/RACHISU_TRACK/releases/tag/data-2026-11-29). From the repo root, after downloading the parts:

```bash
sha256sum -c SHA256SUMS.txt                                   # verify downloads
cat rachisu-core.tar.gz.part* | tar -xzf -                    # DBs, CSVs, dossiers, reports (required)
cat rachisu-survey-pdfs.tar.part* | tar -xf -                 # survey PDFs (optional)
cat rachisu-pdfs.tar.part* | tar -xf -                        # raw tender PDFs, 8.6 GB (optional)
```

On Windows run these in Git Bash. Chrome profiles (`cpwd_profile*/`) are intentionally not published — they are recreated on the first scraper run.

---

## ▶️ Running the Project

### Quick Start — CPWD Intelligence Pipeline

**Option A: Double-click launcher**
- Double-click `RUN.cmd` — runs self-test, prints headline numbers, opens reports in browser.

**Option B: Command line**
```powershell
cd RACHISU_TRACK

# Self-test + open reports
python cpwd_run.py

# Terminal output only (no browser)
python cpwd_run.py --no-open

# Search across all 253,450+ tender pages
python cpwd_run.py --search "price escalation"

# Deep dive into a specific tender
python cpwd_run.py --tender 22126

# Rebuild all reports from scratch
python cpwd_run.py --rebuild

# Build per-tender dossiers
python cpwd_run.py --dossiers
```

### Start the Dashboard Servers

**Option A: Double-click `SERVE.cmd`** — starts both servers and opens them in browser.

**Option B: Manual**
```powershell
# Terminal 1 — Tender tracker dashboard (port 4000)
cd cpwd-tender-tracker
node server/server.js

# Terminal 2 — Dossier browser (port 8000)
python serve_dossiers.py
```

| Server | URL | What it shows |
|--------|-----|---------------|
| Tender Dashboard | http://localhost:4000/ | Interactive dashboard with KPI tiles, charts, filterable table |
| Dossier Browser | http://127.0.0.1:8000/dossiers/ | Per-tender pages, drawings, thumbnail grid with lightbox |

**Stop both servers:**
- Double-click `STOP.cmd`, or press `Ctrl+C` in each terminal.

### Run the Web Scraper

```powershell
python cpwd_scraper.py
```

This opens a **real Chrome window** via Playwright. Navigate to the CPWD portal, solve the CAPTCHA manually, then use terminal commands:

| Command | Action |
|---------|--------|
| `snap [name]` | Capture current page (HTML, text, screenshot, tables, links, files) |
| `list` | Auto-scrape the results table, paginating through all pages |
| `harvest` | Click each row's detail, snapshot each tender |
| `api` | Report captured JSON API responses |
| `url` | Print current page URL |
| `quit` | Save everything and close |

### Run the Web App

```powershell
cd rachisu-app
npm run dev
```

Opens at http://localhost:5173 (Vite dev server).

### Document Harvesting Pipeline

```powershell
# 1. Download & extract text from tender PDFs (value band: ₹15–50 Cr)
python cpwd_docs_fetch.py --min-cr 15 --max-cr 50 --tabs 4

# 2. Generate reports (CSV + Excel + HTML dossiers)
python cpwd_docs_report.py --min-cr 15 --max-cr 50 --suffix _15_50cr

# 3. Build full-text search index
python cpwd_search.py --build

# 4. Search across all documents
python cpwd_search.py "price escalation"
```

### Literature Survey

```powershell
cd literature_survey

# Regenerate the survey document
python build_docx.py    # → Literature_Survey_Rachisu_Track.docx

# Regenerate the presentation
python build_pptx.py    # → Literature_Survey_Presentation.pptx

# Verify all 70 references
python verify_refs.py
```

Requires `python-docx` and `python-pptx`.

---

## 🧪 Self-Test / Verification

```powershell
python cpwd_selftest.py
```

Validates the entire corpus — checks database integrity, page counts, field extraction completeness, FTS index coverage, OCR quality, and provenance tracking. Exits non-zero on failure.

---

## 📊 Current Data State

| Artifact | Size / Count |
|----------|-------------|
| Documents DB | 1.38 GB — 957 tenders, 2,604 documents, 253,450 pages |
| FTS5 index | 253,450 of 253,450 pages indexed |
| Field values | 22,455 scored (92.5% with page provenance) |
| OCR | 1,647 scanned pages at mean confidence 0.942 (RapidOCR, 130 dpi, at most 8 pages per document) |
| Accuracy (est. cost) | 93.6% vs portal figures |
| Accuracy (EMD) | 96.6% vs portal figures |

---

## 🏗️ Tech Stack

| Component | Technology |
|-----------|-----------|
| **Web App** | Next.js 14 (App Router) · TypeScript · Supabase · Tailwind CSS |
| **Frontend** | React · Vite · Tailwind |
| **Scraper** | Python · Playwright · Chrome |
| **Database** | SQLite (local) · Supabase/PostgreSQL (production) |
| **Tender Tracker** | Node.js · Express · better-sqlite3 · Playwright |
| **OCR** | RapidOCR (`rapidocr-onnxruntime`, ONNX models, CPU) on pages rendered by PyMuPDF |
| **Reports** | HTML dashboards · CSV · Excel (openpyxl) |
| **Hosting** | OCI VM · Coolify (auto-deploy on `git push`) |

---

## 📄 Key Documentation

| Document | Description |
|----------|-------------|
| [`ONBOARDING.md`](ONBOARDING.md) | New engineer setup guide — machine setup, first task, design language |
| [`SCRAPER_README.md`](SCRAPER_README.md) | CPWD scraper system overview — files, data capture, commands, schema |
| [`CONTINUATION.md`](CONTINUATION.md) | Session history, data state snapshot, continuation instructions |
| [`CRITIC_REVIEW.md`](CRITIC_REVIEW.md) | Phase-by-phase limitations review, known bugs, accuracy measurements |
| [`literature_survey/README.md`](literature_survey/README.md) | Literature survey — 70 verified references, methodology, deliverables |
| [`rachisu-app/CLAUDE.md`](rachisu-app/CLAUDE.md) | Web app constitution — conventions, audit checklist, design system |

---

## 🤝 Contributing

1. Read `ONBOARDING.md` before writing any code.
2. Read `rachisu-app/CLAUDE.md` for conventions and the audit checklist.
3. Mobile is not optional — ship desktop and mobile in the same PR.
4. Run `python cpwd_selftest.py` before committing CPWD pipeline changes.

---

## 📝 License

Private repository — Rachisu Constructions, Bangalore.
