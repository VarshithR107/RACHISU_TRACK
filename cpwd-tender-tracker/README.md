# CPWD Tender Tracker

Tracks tenders from the CPWD e-tender portal (**https://etender.cpwd.gov.in**) into a
local database and shows them in a dashboard, bucketed into **Ongoing · Opened · Completed**.

- **Ongoing** — live tenders still open for bidding (portal status *"New Tenders"*).
- **Opened** — bids opened, under evaluation (*"Opened – Evaluation in progress"*).
- **Completed** — awarded or terminated (*"Only LOA Issued"*, *"LOA+LOC Issued"*, *"Cancelled"*, etc.).

No login is required — this reads only the portal's **public** tender lists.

---

## How it works

The portal is a NIC/CPWD eProcurement stack that protects every page with a single-use
CSRF token, client-side encryption of form field names, and session sequencing — so plain
HTTP scraping fails (`{"SessionTimeOut": true}`). Instead, the scraper drives the site with a
real headless browser (Playwright + Chromium), lets the portal's own JavaScript handle the
token/encryption, and captures the **base64-encoded JSON** each results table fetches. That
JSON is decoded, normalized, and stored in SQLite. The dashboard is a small Express app that
reads the DB and can trigger a re-scrape.

```
scraper/            Playwright scraper + SQLite layer
  config.js         URLs, categories, record cap (CPWD_MAX), page size
  scrape.js         main scraper (navigate → capture JSON → paginate → upsert)
  normalize.js      row → clean record + status→bucket classification
  db.js             better-sqlite3 schema + upsert
server/
  server.js         Express API + Refresh endpoint
  public/index.html dashboard UI
data/tenders.db     the SQLite database (created on first scrape; gitignored)
```

---

## Setup (first time)

Requires Node ≥ 20.

```bash
cd cpwd-tender-tracker
npm install
npx playwright install chromium     # one-time browser download
```

## Usage

**1. Pull the latest tenders into the DB:**

```bash
npm run scrape
```

By default this fetches the newest **500** tenders from each of the two public lists (~1000
total, deduplicated). The portal holds 150k+ historical tenders; the newest few hundred are
the useful, current set. To pull more/fewer:

```bash
CPWD_MAX=1000 npm run scrape     # newest 1000 per list
```

**2. Start the dashboard:**

```bash
npm run serve
# → http://localhost:4000
```

Open the URL. Click the **Ongoing / Opened / Completed** tiles to filter, search by work /
office / NIT no / tender id, sort by closing date or cost, and hit **↻ Refresh** to re-scrape
live from the dashboard.

---

## Configuration (env vars)

| Var | Default | Meaning |
|-----|---------|---------|
| `CPWD_MAX` | `500` | Max records fetched per list (newest first) |
| `CPWD_PAGE_SIZE` | `100` | Rows requested per page while paginating |
| `CPWD_HEADFUL` | unset | Set to `1` to watch the browser (debugging) |
| `CPWD_DB` | `data/tenders.db` | SQLite file path |
| `PORT` | `4000` | Dashboard port |

## Data captured per tender

`tender_id`, `nit_no`, `name_of_work`, `office`, estimated cost, EMD, bid closing &
opening date/time, raw `status`, derived `bucket`, and source list. Re-scraping **upserts**
by `tender_id`, so statuses update in place and history isn't lost.

## Keeping it current

Re-run `npm run scrape` (or click Refresh) whenever you want fresh data. To automate, schedule
`npm run scrape` with Windows Task Scheduler (e.g. every few hours).

## Notes / limits

- Scope is CPWD-wide (all regions). Use the dashboard search (e.g. `Bengaluru`, `Delhi`) to
  narrow by office/region.
- Bucket classification is rule-based on the portal's status text (see `normalize.js`); the
  raw status is always shown on each row so nothing is hidden.
- If CPWD changes their page structure, the scraper's selectors (`config.js` anchors + the
  DataTable detection in `scrape.js`) are where to look first.
