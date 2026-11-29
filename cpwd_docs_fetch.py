"""
CPWD tender-document harvester + full-text extractor.

For every tender in cpwd_tenders.db this:
  1. POSTs to /ViewTenderDocuments.html (the portal's own form POST, so no
     row-hunting on the list page is needed -- any pid/iid works from any page),
  2. stores the tender's *detail-page* fields (procurement type, bid type,
     tender type, competitive bidding type ... none of which are on the list),
  3. records every document listed for that tender,
  4. bulk-downloads the documents zip, extracts the text of every page of every
     PDF, stores it, then DELETES the binary (text-only storage),
  5. marks the tender done so the run is fully resumable.

Output DB: cpwd_output/cpwd_documents.db  (separate from the metadata DB)

Usage
-----
  python cpwd_docs_fetch.py --limit 25            # try a batch
  python cpwd_docs_fetch.py --tabs 5              # full run, 5 parallel tabs
  python cpwd_docs_fetch.py --list awarded
  python cpwd_docs_fetch.py --retry-failed
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import time
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

import fitz  # PyMuPDF

import cpwd_ocr
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "cpwd_output")
META_DB = os.path.join(OUT_DIR, "cpwd_tenders.db")
DOCS_DB = os.path.join(OUT_DIR, "cpwd_documents.db")
PROFILE = os.path.join(ROOT, "cpwd_profile_docs")
TMP_DL = os.path.join(OUT_DIR, "_dl_tmp")
LOG_FILE = os.path.join(OUT_DIR, "docs_log.txt")
STATUS_FILE = os.path.join(OUT_DIR, "docs_status.json")

# ---- scope of the system -----------------------------------------------------
# This pipeline is deliberately limited to the value band that is actually bid
# on. Tenders outside it are not harvested, and cpwd_purge_band.py removes any
# out-of-band data harvested by earlier runs.
BAND_MIN_CR = 15.0
BAND_MAX_CR = 50.0

ORIGIN = "https://etender.cpwd.gov.in"
# A same-origin URL that reliably returns 200 on a plain GET (the SPA's own
# pages 405 on GET). We only need to be on the origin to POST the form.
ORIGIN_ANCHOR = ORIGIN + "/resources/jsFiles/script.js"

_log_lock = asyncio.Lock()


def _ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg: str) -> None:
    line = f"[{_ts()}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# --------------------------------------------------------------------- database
def open_docs_db() -> sqlite3.Connection:
    con = sqlite3.connect(DOCS_DB, timeout=60)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(
        """
        -- one row per tender: everything the detail page shows
        CREATE TABLE IF NOT EXISTS tender_detail(
            tender_id TEXT PRIMARY KEY,
            list_type TEXT, pid TEXT, iid TEXT,
            nit TEXT, name_of_work TEXT,
            procurement_type TEXT, bid_type TEXT, tender_type TEXT,
            est_cost_text TEXT, est_cost REAL,
            closing TEXT, competitive_bidding TEXT,
            detail_raw_json TEXT,
            doc_count INTEGER, fetched_at TEXT);

        -- one row per document file of a tender
        CREATE TABLE IF NOT EXISTS documents(
            doc_uid INTEGER PRIMARY KEY AUTOINCREMENT,
            tender_id TEXT, pid TEXT, docid TEXT,
            file_name TEXT, description TEXT,
            size_bytes INTEGER, uploaded_date TEXT, doc_path TEXT,
            downloaded INTEGER DEFAULT 0,
            n_pages INTEGER, n_chars INTEGER, n_lines INTEGER,
            sha256 TEXT, extract_ok INTEGER DEFAULT 0, error TEXT,
            UNIQUE(tender_id, file_name, docid));

        -- full text of every page of every document (zlib-compressed).
        -- is_ocr marks pages whose text came from OCR of a scanned image, and
        -- ocr_conf carries the engine's mean confidence for that page.
        CREATE TABLE IF NOT EXISTS doc_pages(
            doc_uid INTEGER, page_no INTEGER, n_lines INTEGER,
            text_z BLOB, is_ocr INTEGER DEFAULT 0, ocr_conf REAL,
            PRIMARY KEY(doc_uid, page_no));

        -- ruled tables recovered from the PDFs. These carry the label->value
        -- facts that flattened text cannot preserve, and they cannot be
        -- reconstructed later because the binaries are not kept.
        CREATE TABLE IF NOT EXISTS doc_tables(
            doc_uid INTEGER, page_no INTEGER, table_no INTEGER,
            n_rows INTEGER, rows_json TEXT,
            PRIMARY KEY(doc_uid, page_no, table_no));

        -- structured fields parsed out of the documents, each with where it came
        -- from (table cell / regex over text / OCR-only text) and a confidence
        -- score cross-checked against the portal's own published figures.
        CREATE TABLE IF NOT EXISTS tender_fields(
            tender_id TEXT, field TEXT, value TEXT,
            source TEXT, score REAL, conf_band TEXT, reasons TEXT,
            doc_uid INTEGER, page_no INTEGER,
            PRIMARY KEY(tender_id, field));

        -- per-tender confidence roll-up, so low-confidence tenders can be
        -- surfaced to the user without recomputing anything
        CREATE TABLE IF NOT EXISTS tender_confidence(
            tender_id TEXT PRIMARY KEY,
            n_fields INTEGER, mean_score REAL,
            n_low INTEGER, n_conflict INTEGER,
            low_fields TEXT, conflicts TEXT,
            n_ocr_pages INTEGER, mean_ocr_conf REAL,
            updated_at TEXT);

        -- crawl bookkeeping -> makes the whole run resumable
        CREATE TABLE IF NOT EXISTS progress(
            tender_id TEXT PRIMARY KEY, list_type TEXT,
            state TEXT,             -- done | nodocs | failed
            attempts INTEGER DEFAULT 0,
            zip_bytes INTEGER, n_docs INTEGER, n_pages INTEGER, n_chars INTEGER,
            last_error TEXT, updated_at TEXT);

        CREATE INDEX IF NOT EXISTS ix_documents_tender ON documents(tender_id);
        CREATE INDEX IF NOT EXISTS ix_progress_state   ON progress(state);
        """
    )
    # additive migrations for databases created by earlier versions
    for table, col, decl in [
            ("doc_pages", "is_ocr", "INTEGER DEFAULT 0"),
            ("doc_pages", "ocr_conf", "REAL"),
            ("documents", "n_ocr_pages", "INTEGER DEFAULT 0"),
            ("documents", "mean_ocr_conf", "REAL"),
            ("documents", "n_scan_pages", "INTEGER DEFAULT 0"),
            ("tender_fields", "source", "TEXT"),
            ("tender_fields", "score", "REAL"),
            ("tender_fields", "conf_band", "TEXT"),
            ("tender_fields", "reasons", "TEXT")]:
        try:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        except sqlite3.OperationalError:
            pass  # already present
    con.commit()
    return con


def pending_tenders(con: sqlite3.Connection, list_type: str, limit: int | None,
                    retry_failed: bool, min_cost: float | None = None,
                    max_cost: float | None = None,
                    refetch_empty: bool = False,
                    sample_seed: int | None = None) -> list[tuple[str, str, str]]:
    """(tender_id, pid, iid) still to do, highest value first.

    Ordering by estimated cost descending means the biggest -- and for a bidder
    the most consequential -- tenders land in the database first, so partial
    results are immediately useful.

    sample_seed switches to a *random* order instead. That matters for surveying:
    document composition correlates with tender size (the biggest jobs carry the
    full A1/A0 drawing sets), so a cost-ordered LIMIT measures the top of the
    band and reports it as if it were the band. Only use this for sampling."""
    con.execute("ATTACH DATABASE ? AS meta", (META_DB,))
    skip = "('done','nodocs')" if retry_failed else "('done','nodocs','failed')"
    state_clause = f"(p.state IS NULL OR p.state NOT IN {skip})"
    if refetch_empty:
        # tenders that downloaded but yielded no text at all: they are recorded
        # 'done', so no retry flag would ever pick them up again
        state_clause = ("(p.state IS NULL OR p.n_chars IS NULL OR p.n_chars = 0"
                        f" OR p.state NOT IN {skip})")
    where = ["t.list_type = ?", "t.pid IS NOT NULL", "t.pid <> ''", state_clause]
    params: list = [list_type]
    if min_cost is not None:
        where.append("t.est_cost >= ?")
        params.append(min_cost)
    if max_cost is not None:
        where.append("t.est_cost <= ?")
        params.append(max_cost)
    sql = f"""
        SELECT t.tender_id, t.pid, t.iid
          FROM meta.tenders t
          LEFT JOIN progress p ON p.tender_id = t.tender_id
         WHERE {' AND '.join(where)}
         GROUP BY t.tender_id
         ORDER BY {'t.tender_id' if sample_seed is not None else 't.est_cost DESC'}
    """
    if limit and sample_seed is None:
        sql += f" LIMIT {int(limit)}"
    rows = con.execute(sql, params).fetchall()
    con.execute("DETACH DATABASE meta")
    if sample_seed is not None:
        # Shuffle in Python, not via SQLite's RANDOM(): SQLite's RNG cannot be
        # seeded from here, so an ORDER BY RANDOM() sample is unrepeatable. The
        # SQL above orders by tender_id purely to give the shuffle a stable
        # input, which is what makes the seed reproduce the same sample.
        rng = random.Random(sample_seed)
        rng.shuffle(rows)
        if limit:
            rows = rows[:int(limit)]
    return rows


# ------------------------------------------------------------------ text/parsing
def _num(s):
    if not s:
        return None
    d = re.sub(r"[^0-9.]", "", str(s))
    if d in ("", "."):
        return None
    try:
        return float(d) if "." in d else float(int(d))
    except Exception:
        return None


# Field extraction lives in cpwd_field_extract so that the downloader and the
# re-extraction tool (cpwd_docs_extract.py) can never drift apart.
from cpwd_field_extract import extract as extract_fields
from cpwd_field_extract import extract_tables as extract_table_fields
# extract_scored now lives beside extract() in cpwd_field_extract so that
# cpwd_docs_extract.py shares it too -- it used to be defined here, which is
# why re-extraction wrote NULL scores and destroyed stored confidence data.
from cpwd_field_extract import extract_scored
from cpwd_confidence import score_tender, summarise as summarise_confidence


# A CPWD NIT keeps its hard facts in ruled tables ("Sl.No | Description |
# Details", Schedules A-F). Flattened page text scrambles those label/value
# pairs -- column-major reading order separates "Earnest money" from
# "Rs.42,328/-" by several cells -- which is why regex-only extraction misses
# table-bound fields. So tables are extracted structurally *while the PDF bytes
# are still in hand*; once the binary is discarded the geometry is gone for good.
TABLE_PAGE_HINTS = re.compile(
    r"Sl\.?\s*No|Estimated\s*Cost|Earnest\s*money|Period\s*of\s*completion|"
    r"Schedule|Performance\s*Guarantee|Security\s*Deposit|Time\s*(?:&|and)\s*date|"
    r"Last\s*date|Description\s+Details|Officer\s*inviting", re.I)
MAX_TABLE_PAGES = 40  # layout analysis is the expensive part; cap it per document


def extract_pdf(data: bytes, ocr_pool=None) -> dict:
    """Page-by-page text for one PDF (every line of every page), plus the ruled
    tables on the pages that look like they carry the tender's key facts, plus
    OCR text for the pages that are scans rather than digital text.

    Page records are (page_no, n_lines, text, is_ocr, ocr_conf)."""
    res = {"pages": [], "tables": [], "n_chars": 0, "n_lines": 0, "error": None,
           "n_ocr_pages": 0, "ocr_conf_sum": 0.0, "n_scan_pages": 0}
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        res["error"] = f"open: {e}"
        return res
    scanned = 0
    ocr_jobs = []  # (page_index, png_bytes) for pages that are scans
    try:
        for i, page in enumerate(doc):
            try:
                txt = page.get_text("text") or ""
            except Exception as e:
                txt = ""
                res["error"] = f"page {i}: {e}"
            lines = txt.count("\n") + (1 if txt else 0)
            res["pages"].append((i + 1, lines, txt, 0, None))
            res["n_chars"] += len(txt)
            res["n_lines"] += lines

            # Detection is nearly free (image-area arithmetic), so scan pages are
            # counted even when OCR is off or capped -- that way the database
            # always records how much scanned content exists but was not read.
            if cpwd_ocr.is_scan_page(page, txt):
                res["n_scan_pages"] += 1
                if (ocr_pool is not None
                        and len(ocr_jobs) < cpwd_ocr.MAX_OCR_PAGES_PER_DOC):
                    try:
                        ocr_jobs.append((i, cpwd_ocr.render_png(page)))
                    except Exception:
                        pass

            if scanned < MAX_TABLE_PAGES and txt and TABLE_PAGE_HINTS.search(txt):
                scanned += 1
                try:
                    for tno, t in enumerate(page.find_tables().tables):
                        rows = [[(c or "").replace("\n", " ").strip() for c in r]
                                for r in t.extract()]
                        rows = [r for r in rows if any(c for c in r)]
                        if rows:
                            res["tables"].append((i + 1, tno, rows))
                except Exception:
                    pass  # table analysis is best-effort; the text is the guarantee
    finally:
        doc.close()

    # OCR the scan pages in parallel; their text is appended to (never replaces)
    # whatever the page held natively, and is tagged so confidence scoring can
    # treat OCR-derived values as weaker evidence.
    if ocr_jobs:
        try:
            results = list(ocr_pool.map(cpwd_ocr.ocr_png, [png for _, png in ocr_jobs]))
        except Exception as e:
            _log(f"    ! OCR pool failed: {str(e)[:120]}")
            results = []
        for (pidx, _), (otext, oconf, nboxes) in zip(ocr_jobs, results):
            if not otext or not nboxes:
                continue
            pno, lines, txt, _, _ = res["pages"][pidx]
            merged = (txt + "\n" if txt.strip() else "") + otext
            res["pages"][pidx] = (pno, merged.count("\n") + 1, merged, 1, round(oconf, 4))
            res["n_chars"] += len(otext)
            res["n_lines"] += otext.count("\n") + 1
            res["n_ocr_pages"] += 1
            res["ocr_conf_sum"] += oconf
    return res


def process_archive(data: bytes, suggested: str, depth: int = 0,
                    ocr_pool=None) -> list[dict]:
    """Explode a downloaded payload into per-file text records.

    Handles: zip (the normal bulk-download case), gzip-wrapped payloads, nested
    zips, and bare single files. Anything unrecognised records its magic bytes in
    the error so an unknown format can never fail *silently* -- an earlier version
    stored 12 MB payloads as "not a pdf" with zero text and no way to tell why.
    """
    results: list[dict] = []
    if depth > 3:
        return [{"file_name": suggested, "error": "nesting too deep", "pages": []}]

    # gzip-wrapped payload (seen when the server content-encodes the archive)
    if data[:2] == b"\x1f\x8b":
        try:
            import gzip
            return process_archive(gzip.decompress(data), suggested, depth + 1, ocr_pool)
        except Exception as e:
            return [{"file_name": suggested, "error": f"gzip: {e}", "pages": [],
                     "size": len(data)}]

    if zipfile.is_zipfile(io.BytesIO(data)):
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except Exception as e:
            return [{"file_name": suggested, "error": f"bad zip: {e}", "pages": [],
                     "size": len(data)}]
        for info in [i for i in zf.infolist() if not i.is_dir()]:
            try:
                raw = zf.read(info.filename)
            except Exception as e:
                results.append({"file_name": info.filename, "pages": [],
                                "error": f"read: {e}"})
                continue
            if raw[:2] == b"PK" and info.filename.lower().endswith(".zip"):
                results.extend(process_archive(raw, info.filename, depth + 1, ocr_pool))
            else:
                results.append(_one_file(info.filename, raw, ocr_pool))
        if not results:
            results.append({"file_name": suggested, "pages": [],
                            "error": "zip contained no files", "size": len(data)})
        return results

    return [_one_file(suggested, data, ocr_pool)]


def _docx_text(raw: bytes) -> list[tuple[int, int, str]]:
    """Word .docx is a zip of XML -- pull the paragraph text out of it."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return [(1, text.count("\n") + 1, text)]


def _xlsx_text(raw: bytes) -> list[tuple[int, int, str]]:
    """Bill-of-quantities sheets carry the item list -- flatten each sheet."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    pages = []
    for n, ws in enumerate(wb.worksheets, 1):
        lines = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None and str(c).strip() != ""]
            if cells:
                lines.append("\t".join(cells))
        txt = f"[sheet: {ws.title}]\n" + "\n".join(lines)
        pages.append((n, len(lines) + 1, txt))
    wb.close()
    return pages


def _one_file(name: str, raw: bytes, ocr_pool=None) -> dict:
    sha = hashlib.sha256(raw).hexdigest()
    low = (name or "").lower()
    base = {"file_name": name, "sha256": sha, "size": len(raw)}

    def done(pages, err=None, tables=None, n_ocr=0, ocr_conf=None, n_scan=0):
        # page records: (page_no, n_lines, text, is_ocr, ocr_conf)
        pages = [p if len(p) == 5 else (p[0], p[1], p[2], 0, None) for p in pages]
        return {**base, "n_pages": len(pages),
                "n_chars": sum(len(p[2]) for p in pages),
                "n_lines": sum(p[1] for p in pages),
                "pages": pages, "tables": tables or [], "error": err,
                "n_ocr_pages": n_ocr, "mean_ocr_conf": ocr_conf,
                "n_scan_pages": n_scan}

    try:
        if low.endswith(".pdf") or raw[:4] == b"%PDF":
            ex = extract_pdf(raw, ocr_pool)
            mean_conf = (round(ex["ocr_conf_sum"] / ex["n_ocr_pages"], 4)
                         if ex["n_ocr_pages"] else None)
            return done(ex["pages"], ex["error"], ex["tables"],
                        ex["n_ocr_pages"], mean_conf, ex["n_scan_pages"])
        if low.endswith((".docx", ".docm")):
            return done(_docx_text(raw))
        if low.endswith((".xlsx", ".xlsm")):
            return done(_xlsx_text(raw))
        if low.endswith((".txt", ".csv")):
            t = raw.decode("utf-8", "replace")
            return done([(1, t.count("\n") + 1, t)])
    except Exception as e:
        return {**base, "n_pages": 0, "n_chars": 0, "n_lines": 0, "pages": [],
                "error": f"extract failed: {type(e).__name__}: {str(e)[:120]}"}

    # unknown format: record what it actually was so it can be handled later
    return {**base, "n_pages": 0, "n_chars": 0, "n_lines": 0, "pages": [],
            "error": f"unsupported format (magic={raw[:8].hex()}, {len(raw)} bytes)"}


# ------------------------------------------------------------- browser plumbing
SUBMIT_DOC_FORM_JS = r"""(a) => {
    const old = document.getElementById('__cpwdjump');
    if (old) old.remove();
    const f = document.createElement('form');
    f.id = '__cpwdjump';
    f.method = 'POST';
    f.action = '/ViewTenderDocuments.html';
    const add = (n, v) => { const i = document.createElement('input');
        i.type = 'hidden'; i.name = n; i.value = v; f.appendChild(i); };
    add('hdnProcurementID', a.pid);
    add('hdnIndentID', a.iid);
    add('popUPRequestParameter', 'popUPRequestParameter');
    add('hdnFromStatus', 'moretenders');
    add('hdnPreviousPage', 'TenderDetailsHome.html');
    add('hdfgsajkl', a.token);
    add('hdnEncryptNames', 'hdnEncryptNames');
    add('hdnEncryptValues', 'hdnEncryptValues');
    document.body.appendChild(f);
    // Submit on the next tick so this evaluate() call returns *before* the
    // navigation tears down the execution context (otherwise Playwright raises
    // "Execution context was destroyed").
    setTimeout(() => f.submit(), 0);
}"""

# Scrape the documents page: detail key/values + the documents table rows.
SCRAPE_DOC_PAGE_JS = r"""() => {
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    const detail = {};
    const docs = [];
    document.querySelectorAll('table').forEach(t => {
        const rows = [...t.querySelectorAll('tr')];
        rows.forEach(tr => {
            const tds = [...tr.querySelectorAll('td')].map(td => clean(td.innerText));
            // key/value pairs laid out as label,value[,label,value]
            if (tds.length >= 2 && tds.length <= 4 && !tr.querySelector('a.tdLink')) {
                for (let i = 0; i + 1 < tds.length; i += 2) {
                    if (tds[i] && tds[i].length < 60) detail[tds[i]] = tds[i + 1];
                }
            }
        });
    });
    document.querySelectorAll('a.tdLink').forEach(a => {
        const tr = a.closest('tr');
        const tds = tr ? [...tr.querySelectorAll('td')].map(td => clean(td.innerText)) : [];
        docs.push({
            docid: a.getAttribute('data-docid') || '',
            file_name: a.getAttribute('data-docname') || clean(a.innerText),
            path: a.getAttribute('data-path') || '',
            sno: tds[0] || '', description: tds[2] || '',
            size_bytes: tds[3] || '', uploaded: tds[4] || ''
        });
    });
    return {
        detail: detail, docs: docs, url: location.href,
        token: (document.querySelector('input[name=hdfgsajkl]') || {}).value || '',
        has_bulk: !!document.querySelector('.btnBulkDownLoad'),
        title: clean(document.title),
        body_head: clean((document.body || {}).innerText || '').slice(0, 400)
    };
}"""


async def bootstrap(context) -> str:
    """Land on the public opened-tenders list and return the session token."""
    page = context.pages[0] if context.pages else await context.new_page()
    for attempt in range(4):
        try:
            await page.goto(ORIGIN + "/", wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(2500)
            # fire the hidden menu link to the public opened list
            await page.evaluate(
                "() => { const a = document.querySelector('#a_TenderDetailsHome');"
                " if (a) { a.click(); } }")
            await page.wait_for_timeout(4000)
            tok = await page.evaluate(
                "() => (document.querySelector('input[name=hdfgsajkl]')||{}).value || ''")
            if tok:
                log(f"bootstrap ok (attempt {attempt+1}); token={tok[:8]}...  url={page.url}")
                return tok
            log(f"bootstrap attempt {attempt+1}: no token yet (url={page.url})")
        except Exception as e:
            log(f"bootstrap attempt {attempt+1} failed: {e}")
        await page.wait_for_timeout(2000)
    raise RuntimeError("could not bootstrap a session on the CPWD portal")


class Fetcher:
    def __init__(self, context, con, token, keep_pdfs_dir=None, ocr_pool=None):
        self.context = context
        self.con = con
        self.token = token
        self.keep_pdfs_dir = keep_pdfs_dir
        self.ocr_pool = ocr_pool
        self.db_lock = asyncio.Lock()
        self.token_lock = asyncio.Lock()
        self._meta_cache = {}
        self.stats = {"done": 0, "nodocs": 0, "failed": 0, "docs": 0,
                      "pages": 0, "chars": 0, "bytes": 0, "ocr_pages": 0,
                      "started": time.time()}

    def meta_row(self, tid):
        """The portal's own published figures for this tender -- the independent
        source that extracted values are verified against."""
        if tid in self._meta_cache:
            return self._meta_cache[tid]
        row = None
        try:
            self.con.execute("ATTACH DATABASE ? AS meta2", (META_DB,))
        except sqlite3.OperationalError:
            pass  # already attached
        try:
            r = self.con.execute(
                "SELECT est_cost, emd, office, status FROM meta2.tenders"
                " WHERE tender_id=? LIMIT 1", (tid,)).fetchone()
            if r:
                row = {"est_cost": r[0], "emd": r[1], "office": r[2], "status": r[3]}
        except Exception:
            row = None
        self._meta_cache[tid] = row
        return row

    # ---------------------------------------------------------------- db writes
    async def save(self, tid, pid, iid, list_type, info, files, zip_bytes):
        async with self.db_lock:
            cur = self.con.cursor()
            d = info.get("detail", {})

            def g(*names):
                for n in names:
                    for k, v in d.items():
                        if k.lower().rstrip(":") == n.lower():
                            return v
                return None

            est_text = g("Estimated Cost")
            cur.execute(
                """INSERT OR REPLACE INTO tender_detail
                   (tender_id,list_type,pid,iid,nit,name_of_work,procurement_type,
                    bid_type,tender_type,est_cost_text,est_cost,closing,
                    competitive_bidding,detail_raw_json,doc_count,fetched_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (tid, list_type, pid, iid, g("NIT/RFP NO", "NIT/RFP No"),
                 g("Name of Work"), g("Procurement Type"), g("Bid Type"),
                 g("Tender Type"), est_text, _num(est_text),
                 g("Bid Submission Closing Date"), g("Competitive Bidding Type"),
                 json.dumps(d, ensure_ascii=False), len(info.get("docs", [])), _ts()))

            listed = {(x.get("file_name") or "").strip(): x for x in info.get("docs", [])}
            n_pages = n_chars = 0
            all_text = []
            ocr_text = []
            all_tables = []
            n_ocr_pages = 0
            ocr_confs = []
            for f in files:
                meta = listed.get((f.get("file_name") or "").strip(), {})
                cur.execute(
                    """INSERT OR IGNORE INTO documents
                       (tender_id,pid,docid,file_name,description,size_bytes,
                        uploaded_date,doc_path,downloaded,n_pages,n_chars,n_lines,
                        sha256,extract_ok,error)
                       VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?,?,?)""",
                    (tid, pid, meta.get("docid", ""), f.get("file_name"),
                     meta.get("description", ""),
                     int(_num(meta.get("size_bytes")) or f.get("size") or 0),
                     meta.get("uploaded", ""), meta.get("path", ""),
                     f.get("n_pages"), f.get("n_chars"), f.get("n_lines"),
                     f.get("sha256"), 0 if f.get("error") else 1, f.get("error")))
                row = cur.execute(
                    "SELECT doc_uid FROM documents WHERE tender_id=? AND file_name=? AND docid=?",
                    (tid, f.get("file_name"), meta.get("docid", ""))).fetchone()
                if not row:
                    continue
                uid = row[0]
                cur.executemany(
                    "INSERT OR REPLACE INTO doc_pages(doc_uid,page_no,n_lines,text_z,is_ocr,ocr_conf)"
                    " VALUES (?,?,?,?,?,?)",
                    [(uid, pno, nl, zlib.compress(txt.encode("utf-8", "replace"), 6),
                      is_ocr, oconf)
                     for pno, nl, txt, is_ocr, oconf in f.get("pages", [])])
                cur.execute("UPDATE documents SET n_ocr_pages=?, mean_ocr_conf=?,"
                            " n_scan_pages=? WHERE doc_uid=?",
                            (f.get("n_ocr_pages") or 0, f.get("mean_ocr_conf"),
                             f.get("n_scan_pages") or 0, uid))
                cur.executemany(
                    "INSERT OR REPLACE INTO doc_tables(doc_uid,page_no,table_no,n_rows,rows_json) VALUES (?,?,?,?,?)",
                    [(uid, pno, tno, len(rows), json.dumps(rows, ensure_ascii=False))
                     for pno, tno, rows in f.get("tables", [])])
                all_tables.extend(f.get("tables", []))
                n_pages += f.get("n_pages") or 0
                n_chars += f.get("n_chars") or 0
                for _, _, txt, is_ocr, _ in f.get("pages", []):
                    all_text.append(txt)
                    if is_ocr:
                        ocr_text.append(txt)
                n_ocr_pages += f.get("n_ocr_pages") or 0
                if f.get("mean_ocr_conf") is not None:
                    ocr_confs.append(f["mean_ocr_conf"])

            # structured extraction + provenance + confidence
            if all_text:
                mean_ocr = (round(sum(ocr_confs) / len(ocr_confs), 4)
                            if ocr_confs else None)
                scored = extract_scored(
                    all_text, ocr_text, all_tables,
                    meta_row=self.meta_row(tid), ocr_conf=mean_ocr)
                cur.executemany(
                    """INSERT OR REPLACE INTO tender_fields
                       (tender_id,field,value,source,score,conf_band,reasons,doc_uid,page_no)
                       VALUES (?,?,?,?,?,?,?,NULL,NULL)""",
                    [(tid, k, str(d["value"]), d["source"], d["score"], d["band"],
                      "; ".join(d["reasons"])) for k, d in scored.items()])
                roll = summarise_confidence(scored)
                cur.execute(
                    """INSERT OR REPLACE INTO tender_confidence
                       (tender_id,n_fields,mean_score,n_low,n_conflict,low_fields,
                        conflicts,n_ocr_pages,mean_ocr_conf,updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (tid, roll["n_fields"], roll["mean_score"], roll["n_low"],
                     roll["n_conflict"], roll["low_fields"], roll["conflicts"],
                     n_ocr_pages, mean_ocr, _ts()))

            state = "done" if files else "nodocs"
            cur.execute(
                """INSERT INTO progress(tender_id,list_type,state,attempts,zip_bytes,
                        n_docs,n_pages,n_chars,last_error,updated_at)
                   VALUES (?,?,?,1,?,?,?,?,NULL,?)
                   ON CONFLICT(tender_id) DO UPDATE SET state=excluded.state,
                        attempts=progress.attempts+1, zip_bytes=excluded.zip_bytes,
                        n_docs=excluded.n_docs, n_pages=excluded.n_pages,
                        n_chars=excluded.n_chars, last_error=NULL,
                        updated_at=excluded.updated_at""",
                (tid, list_type, state, zip_bytes, len(files), n_pages, n_chars, _ts()))
            self.con.commit()
            self.stats[state] += 1
            self.stats["docs"] += len(files)
            self.stats["pages"] += n_pages
            self.stats["chars"] += n_chars
            self.stats["ocr_pages"] += n_ocr_pages
            self.stats["bytes"] += zip_bytes or 0

    async def mark_failed(self, tid, list_type, err):
        async with self.db_lock:
            self.con.execute(
                """INSERT INTO progress(tender_id,list_type,state,attempts,last_error,updated_at)
                   VALUES (?,?,'failed',1,?,?)
                   ON CONFLICT(tender_id) DO UPDATE SET state='failed',
                        attempts=progress.attempts+1, last_error=excluded.last_error,
                        updated_at=excluded.updated_at""",
                (tid, list_type, str(err)[:400], _ts()))
            self.con.commit()
            self.stats["failed"] += 1

    # ------------------------------------------------------------- one tender
    async def fetch_one(self, page, tid, pid, iid, list_type):
        # 1) POST into the documents page (the portal's own form POST, so any
        #    pid/iid can be opened from any page on the origin)
        try:
            async with page.expect_navigation(wait_until="domcontentloaded", timeout=45000):
                await page.evaluate(SUBMIT_DOC_FORM_JS,
                                    {"pid": pid, "iid": iid, "token": self.token})
        except Exception as e:
            raise RuntimeError(f"navigation to documents page failed: {str(e)[:120]}")
        await page.wait_for_timeout(300)

        info = None
        for _ in range(3):  # the SPA renders the tables a beat after DOMContentLoaded
            try:
                info = await page.evaluate(SCRAPE_DOC_PAGE_JS)
                if info.get("docs") or info.get("body_head"):
                    break
            except Exception:
                pass
            await page.wait_for_timeout(700)
        if info is None:
            raise RuntimeError("could not read the documents page")
        head = (info.get("body_head") or "").lower()
        if "session" in head and "out" in head:
            raise SessionExpired(info.get("url"))
        if not info.get("docs"):
            # no documents listed for this tender (valid outcome, e.g. cancelled)
            if "viewtenderdocuments" not in (info.get("url") or "").lower():
                raise RuntimeError(f"unexpected page: {info.get('url')} :: {head[:120]}")
            await self.save(tid, pid, iid, list_type, info, [], 0)
            return "nodocs"

        # 2) download the payload
        data, suggested = await self.download(page, info)
        if data is None:
            raise RuntimeError("download produced no bytes")

        # 3) extract text off the event loop (CPU-bound)
        nbytes = len(data)
        files = await asyncio.to_thread(process_archive, data, suggested, 0,
                                       self.ocr_pool)
        if self.keep_pdfs_dir:
            await asyncio.to_thread(self._keep, tid, suggested, data)
        del data  # text-only storage: the binary is dropped here

        await self.save(tid, pid, iid, list_type, info, files, nbytes)
        return "done"

    def _keep(self, tid, suggested, data):
        d = os.path.join(self.keep_pdfs_dir, str(tid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, re.sub(r"[^A-Za-z0-9._-]", "_", suggested or "download.bin")), "wb") as f:
            f.write(data)

    async def download(self, page, info):
        """Bulk-download button first (one zip); else click each document link."""
        if info.get("has_bulk"):
            try:
                async with page.expect_download(timeout=90000) as dl:
                    await page.click(".btnBulkDownLoad", timeout=10000)
                d = await dl.value
                path = await d.path()
                if path:
                    data = await asyncio.to_thread(_read_and_unlink, path)
                    return data, (d.suggested_filename or "DocumentsList.zip")
            except Exception as e:
                log(f"    bulk download failed ({str(e)[:90]}); falling back to per-file")
        # per-file fallback: concatenate into a synthetic zip in memory
        buf = io.BytesIO()
        got = 0
        with zipfile.ZipFile(buf, "w") as zf:
            n = len(info.get("docs", []))
            for i in range(n):
                try:
                    async with page.expect_download(timeout=90000) as dl:
                        await page.eval_on_selector_all(
                            "a.tdLink", "(els, i) => els[i] && els[i].click()", i)
                    d = await dl.value
                    p = await d.path()
                    if not p:
                        continue
                    raw = await asyncio.to_thread(_read_and_unlink, p)
                    zf.writestr(d.suggested_filename or f"doc_{i}.pdf", raw)
                    got += 1
                except Exception as e:
                    log(f"    ! per-file doc {i} failed: {str(e)[:80]}")
        if got:
            return buf.getvalue(), "per_file.zip"
        return None, None

    # ------------------------------------------------------------------ worker
    async def worker(self, wid, queue, list_type):
        page = await self.context.new_page()
        try:
            await page.goto(ORIGIN_ANCHOR, wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            log(f"worker {wid}: anchor nav failed ({e}); continuing anyway")
        while True:
            try:
                tid, pid, iid = queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            try:
                # transient navigation/timeout hiccups are common on this portal;
                # give each tender a few goes before recording a failure
                last = None
                for attempt in range(3):
                    try:
                        state = await self.fetch_one(page, tid, pid, iid, list_type)
                        last = None
                        break
                    except SessionExpired:
                        raise
                    except Exception as e:
                        last = e
                        await page.wait_for_timeout(800 * (attempt + 1))
                        try:
                            await page.goto(ORIGIN_ANCHOR,
                                            wait_until="domcontentloaded", timeout=30000)
                        except Exception:
                            pass
                if last is not None:
                    raise last
                n = self.stats["done"] + self.stats["nodocs"] + self.stats["failed"]
                if n % 25 == 0 or state == "nodocs":
                    self.report()
            except SessionExpired:
                log(f"worker {wid}: session expired -> re-bootstrapping")
                async with self.token_lock:
                    try:
                        self.token = await bootstrap(self.context)
                    except Exception as e:
                        log(f"re-bootstrap failed: {e}")
                await queue.put((tid, pid, iid))
            except Exception as e:
                log(f"worker {wid}: tender {tid} failed: {str(e)[:160]}")
                await self.mark_failed(tid, list_type, e)
                try:
                    await page.goto(ORIGIN_ANCHOR, wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    pass
            finally:
                queue.task_done()
        await page.close()

    def report(self):
        s = self.stats
        n = s["done"] + s["nodocs"] + s["failed"]
        el = max(1e-6, time.time() - s["started"])
        rate = n / el
        payload = {
            "updated": _ts(), "processed": n, "done": s["done"],
            "nodocs": s["nodocs"], "failed": s["failed"],
            "documents": s["docs"], "pdf_pages": s["pages"],
            "text_chars": s["chars"],
            "elapsed_sec": round(el, 1),
            "tenders_per_min": round(rate * 60, 2),
            "avg_sec_per_tender": round(1 / rate, 2) if rate else None,
        }
        try:
            with open(STATUS_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
        except Exception:
            pass
        log(f"progress: {n} processed ({s['done']} done, {s['nodocs']} nodocs, "
            f"{s['failed']} failed) | {s['docs']} docs, {s['pages']} pages, "
            f"{s['chars']/1e6:.1f}M chars | {payload['tenders_per_min']}/min")


class SessionExpired(Exception):
    pass


def _read_and_unlink(path):
    with open(path, "rb") as f:
        data = f.read()
    try:
        os.unlink(path)
    except Exception:
        pass
    return data


# --------------------------------------------------------------------------- main
async def run(args):
    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(TMP_DL, exist_ok=True)
    con = open_docs_db()
    if args.no_band:
        lo = hi = None
        log("WARNING: --no-band given; harvesting outside the "
            f"{BAND_MIN_CR:g}-{BAND_MAX_CR:g} Cr scope")
    else:
        lo = args.min_cr * 1e7 if args.min_cr is not None else None
        hi = args.max_cr * 1e7 if args.max_cr is not None else None
    todo = pending_tenders(con, args.list, args.limit, args.retry_failed, lo, hi,
                           args.refetch_empty, args.sample_seed)
    if not todo:
        log("nothing pending -- all tenders already processed for this filter")
        return
    band = ""
    if lo is not None or hi is not None:
        band = f" | value band {args.min_cr or 0}-{args.max_cr or '∞'} Cr"
    log(f"pending: {len(todo)} tenders ({args.list}){band}; tabs={args.tabs}")

    queue: asyncio.Queue = asyncio.Queue()
    for row in todo:
        queue.put_nowait(row)

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            PROFILE, headless=args.headless, accept_downloads=True,
            downloads_path=TMP_DL, viewport={"width": 1400, "height": 900},
            args=["--disable-blink-features=AutomationControlled"])
        pool = None
        try:
            if args.ocr_workers > 0:
                # OCR is CPU-bound while the fetch workers idle on the portal, so
                # it runs in separate processes and costs little wall-clock.
                pool = ProcessPoolExecutor(max_workers=args.ocr_workers)
                log(f"OCR enabled: {args.ocr_workers} worker processes, "
                    f"{cpwd_ocr.OCR_DPI} dpi, scan pages only "
                    f"(<{cpwd_ocr.LOW_TEXT_CHARS} chars and >"
                    f"{cpwd_ocr.MIN_IMAGE_AREA_PCT:.0f}% image area)")
            else:
                log("OCR disabled (--ocr-workers 0)")
            token = await bootstrap(context)
            f = Fetcher(context, con, token,
                        keep_pdfs_dir=args.keep_pdfs if args.keep_pdfs else None,
                        ocr_pool=pool)
            workers = [asyncio.create_task(f.worker(i, queue, args.list))
                       for i in range(args.tabs)]
            await asyncio.gather(*workers)
            f.report()
            log("run complete")
        finally:
            try:
                await context.close()
            except Exception:
                pass
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)
    con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", default="opened", choices=["opened", "awarded"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--tabs", type=int, default=4)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--refetch-empty", action="store_true",
                    help="also redo tenders recorded done but with zero extracted text")
    # The system is scoped to the value band the user bids in. These defaults are
    # the scope, not a convenience filter: anything outside is not harvested.
    ap.add_argument("--min-cr", type=float, default=BAND_MIN_CR,
                    help=f"only tenders with estimated cost >= this many crore (default {BAND_MIN_CR})")
    ap.add_argument("--max-cr", type=float, default=BAND_MAX_CR,
                    help=f"only tenders with estimated cost <= this many crore (default {BAND_MAX_CR})")
    ap.add_argument("--ocr-pages-per-doc", type=int, default=None,
                    help="cap OCR pages per document (default %d)" % cpwd_ocr.MAX_OCR_PAGES_PER_DOC)
    ap.add_argument("--ocr-workers", type=int, default=6,
                    help="processes for OCR of scanned pages (0 disables OCR)")
    ap.add_argument("--no-band", action="store_true",
                    help="override the value-band scope and harvest any tender")
    ap.add_argument("--keep-pdfs", default=None,
                    help="optional dir to ALSO keep the raw downloads (default: discard)")
    ap.add_argument("--sample-seed", type=int, default=None,
                    help="take --limit tenders at RANDOM (reproducibly, from this seed) "
                         "instead of the largest ones. Use for surveying: a cost-ordered "
                         "sample measures the top of the band, not the band.")
    args = ap.parse_args()
    if args.ocr_pages_per_doc is not None:
        cpwd_ocr.MAX_OCR_PAGES_PER_DOC = args.ocr_pages_per_doc
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
