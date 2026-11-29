"""
CPWD e-Tender interactive scraper
==================================

Opens a REAL Chrome window (Playwright). YOU log in + solve the CAPTCHA and
navigate to whatever tender list / tender detail you want. The script captures
*everything* and stores each tender in its own folder.

What gets captured
------------------
1. api_responses/  -> every JSON the portal's app fetches in the background
                      (usually the cleanest, fully-structured tender data).
2. snap_NNN_<name>/ -> for the page currently shown, when you type `snap`:
                        - page.html   (full rendered HTML)
                        - page.txt    (visible text)
                        - page.png    (full-page screenshot)
                        - tables.json / table_N.csv (every HTML table parsed)
                        - links.json  (every link on the page)
                        - files/      (every linked PDF/XLS/DOC/ZIP downloaded)

The browser profile is saved in ./cpwd_profile so your login persists between
runs (log in once, reuse it).

Usage
-----
    python cpwd_scraper.py

Then, in THIS terminal, use these commands:
    snap [name]  -> capture the page currently shown in the browser
    list         -> auto-scrape the results table on the current page,
                    clicking "Next" through all pages into one master CSV
    harvest      -> best-effort: click each row's detail on the current list
                    page, snapshot each tender, then come back
    api          -> flush + report how many JSON API responses captured so far
    url          -> print the current page URL
    help         -> show commands
    quit         -> save everything and close
"""

import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

# ---------------------------------------------------------------- configuration
START_URL   = "https://etender.cpwd.gov.in/"
OUT_DIR     = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cpwd_output")
PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cpwd_profile")
API_DIR     = os.path.join(OUT_DIR, "api_responses")
DOC_EXT     = (".pdf", ".xls", ".xlsx", ".doc", ".docx", ".zip", ".rar",
               ".csv", ".png", ".jpg", ".jpeg", ".rtf", ".p7s", ".xml")

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(API_DIR, exist_ok=True)

_snap_counter = 0
_api_counter  = 0


def _safe(name: str, maxlen: int = 60) -> str:
    """Make a string safe to use as a folder/file name."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", (name or "").strip())
    return (name or "item")[:maxlen].strip("_") or "item"


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ---------------------------------------------------------- network JSON capture
def attach_network_capture(context):
    """Save every JSON-ish response the app fetches. This is where the real,
    structured tender data usually lives in an Angular/SPA portal."""
    def on_response(response):
        global _api_counter
        try:
            ct = (response.headers or {}).get("content-type", "")
            url = response.url
            looks_json = "json" in ct.lower() or url.lower().endswith(".json")
            # also grab XHR/fetch that return json even with odd content-types
            if not looks_json and response.request.resource_type not in ("xhr", "fetch"):
                return
            body = response.text()
            if not body or not body.strip():
                return
            stripped = body.lstrip()
            if not looks_json and not (stripped.startswith("{") or stripped.startswith("[")):
                return
            # validate it parses
            try:
                data = json.loads(body)
            except Exception:
                if not looks_json:
                    return
                data = None
            _api_counter += 1
            path_part = _safe(urlparse(url).path.replace("/", "_"), 50)
            fname = f"{_api_counter:04d}_{path_part}.json"
            fpath = os.path.join(API_DIR, fname)
            with open(fpath, "w", encoding="utf-8") as f:
                if data is not None:
                    json.dump({"_url": url, "_status": response.status, "data": data},
                              f, ensure_ascii=False, indent=2)
                else:
                    f.write(body)
            print(f"  [{_ts()}] api#{_api_counter:04d} captured  {url[:90]}")
        except Exception:
            # never let capture crash the session
            pass

    context.on("response", on_response)


# ----------------------------------------------------------------- page snapshot
def snapshot(page, label="page"):
    """Capture EVERYTHING about the page currently shown in the browser."""
    global _snap_counter
    _snap_counter += 1
    folder = os.path.join(OUT_DIR, f"snap_{_snap_counter:03d}_{_safe(label)}")
    os.makedirs(folder, exist_ok=True)
    print(f"  [{_ts()}] snapshotting -> {os.path.relpath(folder, OUT_DIR)}")

    # 1. full HTML
    try:
        html = page.content()
        with open(os.path.join(folder, "page.html"), "w", encoding="utf-8") as f:
            f.write(html)
    except Exception as e:
        print("    ! html failed:", e)

    # 2. visible text
    try:
        text = page.evaluate("() => document.body ? document.body.innerText : ''")
        with open(os.path.join(folder, "page.txt"), "w", encoding="utf-8") as f:
            f.write(f"URL: {page.url}\nCAPTURED: {datetime.now()}\n\n{text}")
    except Exception as e:
        print("    ! text failed:", e)

    # 3. full-page screenshot
    try:
        page.screenshot(path=os.path.join(folder, "page.png"), full_page=True)
    except Exception as e:
        print("    ! screenshot failed:", e)

    # 4. every table -> json + csv
    try:
        tables = page.evaluate(r"""() => {
            const out = [];
            document.querySelectorAll('table').forEach(t => {
                const rows = [];
                t.querySelectorAll('tr').forEach(tr => {
                    const cells = [];
                    tr.querySelectorAll('th,td').forEach(c =>
                        cells.push(c.innerText.replace(/\s+/g,' ').trim()));
                    if (cells.length) rows.push(cells);
                });
                if (rows.length) out.push(rows);
            });
            return out;
        }""")
        if tables:
            with open(os.path.join(folder, "tables.json"), "w", encoding="utf-8") as f:
                json.dump(tables, f, ensure_ascii=False, indent=2)
            for i, rows in enumerate(tables, 1):
                with open(os.path.join(folder, f"table_{i}.csv"), "w",
                          newline="", encoding="utf-8-sig") as f:
                    csv.writer(f).writerows(rows)
            print(f"    saved {len(tables)} table(s)")
    except Exception as e:
        print("    ! tables failed:", e)

    # 5. every link
    try:
        links = page.evaluate(r"""() => {
            const out = [];
            document.querySelectorAll('a[href]').forEach(a =>
                out.push({text: a.innerText.replace(/\s+/g,' ').trim(), href: a.href}));
            return out;
        }""")
        with open(os.path.join(folder, "links.json"), "w", encoding="utf-8") as f:
            json.dump(links, f, ensure_ascii=False, indent=2)
    except Exception as e:
        links = []
        print("    ! links failed:", e)

    # 6. download document links (carry the logged-in cookies via context.request)
    docs = [l["href"] for l in links
            if any(l["href"].lower().split("?")[0].endswith(ext) for ext in DOC_EXT)]
    if docs:
        fdir = os.path.join(folder, "files")
        os.makedirs(fdir, exist_ok=True)
        for href in docs:
            try:
                resp = page.context.request.get(href)
                if resp.ok:
                    base = _safe(os.path.basename(urlparse(href).path)) or "file"
                    with open(os.path.join(fdir, base), "wb") as f:
                        f.write(resp.body())
                    print(f"    downloaded {base}")
            except Exception as e:
                print(f"    ! download failed {href[:60]}: {e}")

    print(f"  [{_ts()}] snapshot complete: {os.path.relpath(folder, OUT_DIR)}")
    return folder


# ------------------------------------------------------- auto list + pagination
def scrape_list(page):
    """Grab the biggest table on the page and click Next through all pages."""
    master = []
    header = None
    page_no = 0
    while True:
        page_no += 1
        rows = page.evaluate(r"""() => {
            let best = null, bestCount = -1;
            document.querySelectorAll('table').forEach(t => {
                const n = t.querySelectorAll('tr').length;
                if (n > bestCount) { bestCount = n; best = t; }
            });
            if (!best) return [];
            const out = [];
            best.querySelectorAll('tr').forEach(tr => {
                const cells = [];
                tr.querySelectorAll('th,td').forEach(c =>
                    cells.push(c.innerText.replace(/\s+/g,' ').trim()));
                if (cells.length) out.push(cells);
            });
            return out;
        }""")
        if not rows:
            print("    no table found on this page")
            break
        if header is None:
            header = rows[0]
            master.append(header)
            master.extend(rows[1:])
        else:
            # skip the repeated header row on later pages
            start = 1 if rows and rows[0] == header else 0
            master.extend(rows[start:])
        print(f"    page {page_no}: +{len(rows)} rows (total {len(master)})")

        # try to find and click a "Next" control
        clicked = False
        for sel in ["a:has-text('Next')", "button:has-text('Next')",
                    "a[title='Next']", "li.next a", "a.paginate_next",
                    "a:has-text('>')", "[aria-label='Next']"]:
            try:
                el = page.query_selector(sel)
                if el and el.is_enabled() and el.is_visible():
                    cls = (el.get_attribute("class") or "").lower()
                    if "disabled" in cls:
                        continue
                    el.click()
                    page.wait_for_timeout(1500)
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            print("    no further pages")
            break
        if page_no > 500:   # safety cap
            print("    hit 500-page safety cap")
            break

    out_csv = os.path.join(OUT_DIR, f"list_{datetime.now():%Y%m%d_%H%M%S}.csv")
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(master)
    print(f"  saved {len(master)-1} data rows -> {os.path.relpath(out_csv, OUT_DIR)}")
    return out_csv


# ---------------------------------------------------------- auto detail harvest
def harvest_details(page):
    """Best-effort: on the current list page, click each row's first link,
    snapshot the tender detail, then go back. DOM varies, so this is a helper —
    if it misbehaves, use `snap` on each tender manually instead."""
    n = page.evaluate("""() => {
        let best=null,bc=-1;
        document.querySelectorAll('table').forEach(t=>{const k=t.querySelectorAll('tr').length; if(k>bc){bc=k;best=t;}});
        if(!best) return 0;
        return best.querySelectorAll('tr').length;
    }""")
    if not n:
        print("    no table/rows to harvest")
        return
    print(f"    found ~{n} rows; attempting to open each detail...")
    for i in range(1, n):
        try:
            link = page.evaluate_handle(f"""() => {{
                let best=null,bc=-1;
                document.querySelectorAll('table').forEach(t=>{{const k=t.querySelectorAll('tr').length; if(k>bc){{bc=k;best=t;}}}});
                const rows = best.querySelectorAll('tr');
                if (!rows[{i}]) return null;
                return rows[{i}].querySelector('a,button');
            }}""")
            el = link.as_element()
            if not el:
                continue
            label = (el.inner_text() or f"row{i}").strip()
            el.click()
            page.wait_for_load_state("networkidle", timeout=15000)
            page.wait_for_timeout(1000)
            snapshot(page, f"detail_{i:03d}_{label}")
            page.go_back()
            page.wait_for_load_state("networkidle", timeout=15000)
            page.wait_for_timeout(800)
        except Exception as e:
            print(f"    ! row {i} failed: {e}; continuing")
            try:
                page.go_back(); page.wait_for_timeout(800)
            except Exception:
                pass
    print("    harvest pass done")


DB_PATH = os.path.join(OUT_DIR, "cpwd_tenders.db")


def _num(s):
    """'₹21,16,412' -> 2116412 ; 'N/A' -> None."""
    if not s:
        return None
    d = re.sub(r"[^0-9.]", "", str(s))
    if d in ("", "."):
        return None
    try:
        return float(d) if "." in d else int(d)
    except Exception:
        return None


def _db():
    import sqlite3
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS tenders(
        tender_id TEXT, list_type TEXT, nit TEXT, name_of_work TEXT,
        office TEXT, est_cost_text TEXT, est_cost REAL,
        emd_text TEXT, emd REAL, closing TEXT, opening TEXT, status TEXT,
        pid TEXT, iid TEXT, docs_downloaded INTEGER DEFAULT 0, captured_at TEXT,
        PRIMARY KEY(tender_id, list_type))""")
    con.commit()
    return con


_EXTRACT_ROWS_JS = r"""(tableId) => {
    const rows = [];
    document.querySelectorAll('#'+tableId+' tbody tr').forEach(tr => {
        const tds = tr.querySelectorAll('td');
        if (!tds.length) return;
        const cell = i => (tds[i] ? tds[i].innerText.replace(/\s+/g,' ').trim() : '');
        const a = tr.querySelector('a.a_fnviewTenderDocuments');
        rows.push({
            cells: [cell(0),cell(1),cell(2),cell(3),cell(4),cell(5),cell(6),cell(7),cell(8)],
            pid: a ? a.getAttribute('data-pid') : '',
            iid: a ? a.getAttribute('data-iid') : ''
        });
    });
    return rows;
}"""


def _wait_table_idle(page, table, timeout=25000):
    try:
        page.wait_for_function(
            """(t) => { const p=document.querySelector('#'+t+'_processing');
                 const rows=document.querySelectorAll('#'+t+' tbody tr').length;
                 const hidden = !p || p.style.display==='none' || getComputedStyle(p).display==='none';
                 return hidden && rows>0; }""",
            arg=table, timeout=timeout)
    except Exception:
        pass
    page.wait_for_timeout(400)


def bulk_meta(page, table="pagetable13", list_type="opened", max_pages=None, start_page=0):
    """Page through a server-side DataTables list, storing every row into SQLite.
    Resumable: dedups on (tender_id, list_type); can jump to start_page."""
    con = _db()
    cur = con.cursor()
    # auto-detect the DataTable id on the current page if the default isn't present
    try:
        if not page.evaluate(f"() => !!document.querySelector('#{table}')"):
            detected = page.evaluate(
                "() => { let id=null; document.querySelectorAll('table[id]').forEach(t=>{"
                " if(document.querySelector('#'+t.id+'_info')) id=t.id; }); return id; }")
            if detected:
                _log(f"meta: auto-detected DataTable '#{detected}' (was '#{table}')")
                table = detected
    except Exception:
        pass
    # set page size to 100
    try:
        page.evaluate(f"() => jQuery('#{table}').DataTable().page.len(100).draw(false)")
    except Exception as e:
        _log(f"meta: cannot init DataTable on #{table}: {e}")
        con.close()
        return
    _wait_table_idle(page, table)
    info = page.evaluate(f"() => {{ const i=jQuery('#{table}').DataTable().page.info(); return {{pages:i.pages, recordsTotal:i.recordsTotal}}; }}")
    total_pages = info.get("pages", 0)
    _log(f"meta[{list_type}]: {info.get('recordsTotal')} records across {total_pages} pages of 100")

    if start_page > 0:
        try:
            page.evaluate(f"(p) => jQuery('#{table}').DataTable().page(p).draw(false)", start_page)
            _wait_table_idle(page, table)
        except Exception:
            pass

    saved = 0
    p = start_page
    limit_pages = total_pages if max_pages is None else min(total_pages, start_page + max_pages)
    now = datetime.now().isoformat(timespec="seconds")
    while p < limit_pages:
        rows = page.evaluate(_EXTRACT_ROWS_JS, table)
        batch = []
        for r in rows:
            c = r["cells"]
            if not c or not c[0]:
                continue
            batch.append((c[0], list_type, c[1], c[2], c[3], c[4], _num(c[4]),
                          c[5], _num(c[5]), c[6], c[7], c[8], r["pid"], r["iid"], now))
        # Upsert, not INSERT OR IGNORE. The original never updated an existing
        # row, so a second run over the same list was a no-op and tender
        # *statuses* silently froze at whatever they were on first capture --
        # re-running the scraper to "refresh" the data refreshed nothing.
        #
        # docs_downloaded is deliberately not in the SET list: it records this
        # project's own harvest state, not the portal's, and must survive a
        # metadata refresh.
        cur.executemany(
            """INSERT INTO tenders
               (tender_id,list_type,nit,name_of_work,office,est_cost_text,est_cost,
                emd_text,emd,closing,opening,status,pid,iid,captured_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(tender_id, list_type) DO UPDATE SET
                 nit=excluded.nit, name_of_work=excluded.name_of_work,
                 office=excluded.office,
                 est_cost_text=excluded.est_cost_text, est_cost=excluded.est_cost,
                 emd_text=excluded.emd_text, emd=excluded.emd,
                 closing=excluded.closing, opening=excluded.opening,
                 status=excluded.status,
                 -- the document IDs are what make a tender harvestable at all,
                 -- so never overwrite a known pid/iid with a blank one
                 pid=COALESCE(NULLIF(excluded.pid,''), tenders.pid),
                 iid=COALESCE(NULLIF(excluded.iid,''), tenders.iid),
                 captured_at=excluded.captured_at""", batch)
        con.commit()
        saved += len(batch)
        if p % 10 == 0 or p == limit_pages - 1:
            total_in_db = cur.execute("SELECT COUNT(*) FROM tenders WHERE list_type=?", (list_type,)).fetchone()[0]
            _log(f"  meta[{list_type}] page {p+1}/{total_pages} | +{len(batch)} | db total {total_in_db}")
        # advance
        has_next = page.evaluate(
            f"""() => {{ const dt=jQuery('#{table}').DataTable(); const i=dt.page.info();
                 if(i.page < i.pages-1){{ dt.page('next').draw(false); return true; }} return false; }}""")
        if not has_next:
            break
        _wait_table_idle(page, table)
        p += 1
    total_in_db = cur.execute("SELECT COUNT(*) FROM tenders WHERE list_type=?", (list_type,)).fetchone()[0]
    con.close()
    _log(f"meta[{list_type}] DONE: saved this run={saved}, db total for list={total_in_db} -> {DB_PATH}")


def download_docs(page, folder):
    """On a ViewTenderDocuments page, download the actual files. Tries the
    'Bulk Download' button first (one zip of everything), else clicks each
    per-document link (a.tdLink). Uses the browser download event."""
    fdir = os.path.join(folder, "files")
    os.makedirs(fdir, exist_ok=True)
    got = 0
    # 1) bulk download button
    try:
        btn = page.query_selector(".btnBulkDownLoad")
        if btn and btn.is_visible():
            with page.expect_download(timeout=45000) as dl:
                btn.click()
            d = dl.value
            fn = _safe(d.suggested_filename) or "bulk_download.zip"
            d.save_as(os.path.join(fdir, fn))
            got += 1
            _log(f"    bulk-downloaded {fn}")
            return got
    except Exception as e:
        _log(f"    bulk download failed ({e}); trying per-file")
    # 2) per-document links
    try:
        n = len(page.query_selector_all("a.tdLink"))
    except Exception:
        n = 0
    for i in range(n):
        try:
            links = page.query_selector_all("a.tdLink")
            if i >= len(links):
                break
            a = links[i]
            name = a.get_attribute("data-docname") or f"doc_{i}"
            with page.expect_download(timeout=45000) as dl:
                a.click()
            d = dl.value
            d.save_as(os.path.join(fdir, _safe(name)))
            got += 1
            _log(f"    downloaded {name}")
        except Exception as e:
            _log(f"    ! doc {i} download failed: {e}")
    return got


# ------------------------------------------- CPWD-specific tender-document harvest
def harvest_documents(list_page, context, limit=None):
    """CPWD tender list: each row's Action is
    <a class="a_fnviewTenderDocuments" data-pid=".." data-iid="..">.
    Click each one, capture the detail/documents page (handles new-tab popup or
    same-tab navigation), and save each tender in its own folder named by pid."""
    ids = list_page.evaluate(r"""() => {
        const out = [];
        document.querySelectorAll('a.a_fnviewTenderDocuments').forEach(a =>
            out.push({pid: a.getAttribute('data-pid'), iid: a.getAttribute('data-iid')}));
        return out;
    }""")
    if not ids:
        _log("no '.a_fnviewTenderDocuments' Action links found on this page")
        return
    total = len(ids) if limit is None else min(limit, len(ids))
    _log(f"found {len(ids)} tenders; capturing detail for {total}")

    # persist the pid/iid map so the list CSV can be cross-referenced
    try:
        with open(os.path.join(OUT_DIR, "tender_ids.json"), "w", encoding="utf-8") as f:
            json.dump(ids, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    for i in range(total):
        pid = ids[i].get("pid") or f"row{i}"
        iid = ids[i].get("iid") or ""
        try:
            els = list_page.query_selector_all("a.a_fnviewTenderDocuments")
            if i >= len(els):
                _log(f"  row {i} (pid {pid}) vanished; skipping")
                continue
            el = els[i]
            el.scroll_into_view_if_needed()
            before_pages = len(context.pages)
            before_url = list_page.url

            detail = None
            try:
                with context.expect_page(timeout=6000) as pop:
                    el.click()
                detail = pop.value            # opened in a new tab
            except Exception:
                detail = None                 # no popup -> same-tab nav or modal

            if detail is not None:
                try:
                    detail.wait_for_load_state("networkidle", timeout=20000)
                except Exception:
                    pass
                detail.wait_for_timeout(1200)
                folder = snapshot(detail, f"tender_{pid}")
                download_docs(detail, folder)
                detail.close()
            else:
                list_page.wait_for_timeout(2000)
                if list_page.url != before_url:
                    folder = snapshot(list_page, f"tender_{pid}")
                    download_docs(list_page, folder)
                    try:
                        list_page.go_back(); list_page.wait_for_timeout(1500)
                    except Exception:
                        pass
                else:
                    # likely a modal / in-place panel rendered on the same page
                    folder = snapshot(list_page, f"tender_{pid}")
                    download_docs(list_page, folder)
            _log(f"  captured tender {i+1}/{total}  pid={pid} iid={iid}")
        except Exception as e:
            _log(f"  ! tender pid={pid} failed: {e}; continuing")
            # make sure we're back on the list
            try:
                extra = [p for p in context.pages if p is not list_page and not p.is_closed()]
                for p in extra:
                    p.close()
            except Exception:
                pass
    _log("docs harvest complete")


# --------------------------------------------------------------------------- main
HELP = """
commands:
  snap [name]  capture the page currently shown in the browser
  list         auto-scrape results table + click Next through all pages -> CSV
  harvest      auto-open each row's detail on the current list page + snap each
  api          report JSON API responses captured so far
  url          print current page URL
  help         show this
  quit         save + close
"""


CMD_FILE    = os.path.join(OUT_DIR, "commands.txt")
STATUS_FILE = os.path.join(OUT_DIR, "status.txt")
LOG_FILE    = os.path.join(OUT_DIR, "log.txt")


def _log(msg: str):
    line = f"[{_ts()}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _write_status(context, extra=""):
    try:
        pages = [p for p in context.pages if not p.is_closed()]
        cur = pages[-1].url if pages else "(no page)"
    except Exception:
        cur = "(unknown)"
    try:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            f.write(
                f"updated   : {datetime.now()}\n"
                f"cur_url   : {cur}\n"
                f"api_json  : {_api_counter}\n"
                f"snapshots : {_snap_counter}\n"
                f"{extra}\n"
            )
    except Exception:
        pass


def _active_page(context):
    """Follow whichever tab the user is actually using (last opened, not closed)."""
    pages = [p for p in context.pages if not p.is_closed()]
    return pages[-1] if pages else context.new_page()


def execute(context, cmd, arg):
    """Run one command. Returns True to keep going, False to quit."""
    page = _active_page(context)
    if cmd == "snap":
        snapshot(page, arg.strip() or "page")
    elif cmd == "list":
        scrape_list(page)
    elif cmd == "harvest":
        harvest_details(page)
    elif cmd == "docs":
        limit = int(arg) if arg.strip().isdigit() else None
        harvest_documents(page, context, limit)
    elif cmd == "meta":
        parts = arg.split()
        lt = parts[0] if parts else "opened"
        mp = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        sp = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
        bulk_meta(page, "pagetable13", lt, mp, sp)
    elif cmd == "openlist":
        # fire a hidden-menu link's click handler by element id (arg = element id)
        eid = arg.strip() or "a_TenderDetailsHome"
        try:
            page.evaluate(f"() => {{ const a=document.querySelector('#{eid}'); if(a) a.click(); }}")
            page.wait_for_timeout(3500)
            _log(f"openlist #{eid} -> {page.url}")
        except Exception as e:
            _log(f"openlist error: {e}")
    elif cmd == "api":
        try:
            page.evaluate("() => 1")   # pump queued response events
        except Exception:
            pass
        _log(f"JSON API responses captured so far: {_api_counter}")
    elif cmd == "url":
        _log("current url: " + page.url)
    elif cmd == "js":
        try:
            res = page.evaluate(arg)
            with open(os.path.join(OUT_DIR, "js_result.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2, default=str)
            s = json.dumps(res, ensure_ascii=False, default=str)
            _log("js result: " + (s[:1500] + (" ...[truncated]" if len(s) > 1500 else "")))
        except Exception as e:
            _log("js error: " + str(e))
    elif cmd == "click":
        target = arg.strip()
        done = False
        for sel in [f"text={target}", f"a:has-text('{target}')", target]:
            try:
                page.click(sel, timeout=5000)
                done = True
                break
            except Exception:
                continue
        page.wait_for_timeout(3000)
        _log(f"click {'ok' if done else 'FAILED'}: '{target}' -> {page.url}")
    elif cmd == "goto":
        target = arg.strip()
        try:
            page.goto(target, timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
            _log("navigated to: " + page.url)
        except Exception as e:
            _log(f"! goto failed: {e}")
    elif cmd in ("quit", "exit", "q"):
        return False
    else:
        _log(f"unknown command: {cmd}")
    return True


def main():
    _log("Launching Chrome (login profile persists in ./cpwd_profile)...")
    # reset control files for a fresh session
    open(CMD_FILE, "w", encoding="utf-8").close()
    open(LOG_FILE, "w", encoding="utf-8").close()

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            PROFILE_DIR,
            headless=False,
            accept_downloads=True,
            viewport={"width": 1500, "height": 900},
            args=["--start-maximized"],
        )
        attach_network_capture(context)
        page = context.pages[0] if context.pages else context.new_page()
        try:
            page.goto(START_URL, timeout=60000)
        except Exception as e:
            _log(f"(couldn't auto-open start URL: {e} - navigate manually)")

        # File-driven by default (so it survives when launched in the background).
        # Pass --interactive to get the keyboard REPL when running it yourself.
        interactive = "--interactive" in sys.argv

        if interactive:
            # -------- keyboard REPL (when you run it yourself in a terminal) ----
            print("\n" + "=" * 70)
            print("Chrome is open. LOG IN + solve the CAPTCHA, then browse to a")
            print("tender list / detail, then type commands here.")
            print("=" * 70)
            print(HELP)
            while True:
                try:
                    raw = input("cpwd> ").strip()
                except (EOFError, KeyboardInterrupt):
                    raw = "quit"
                if not raw:
                    continue
                c, _, a = raw.partition(" ")
                try:
                    if not execute(context, c.lower(), a):
                        break
                except Exception as e:
                    _log(f"! command error: {e}")
        else:
            # -------- file-driven loop (when launched in the background) --------
            _log("=" * 60)
            _log("Chrome is open. LOG IN + solve the CAPTCHA in that window,")
            _log("then browse to the tender list. JSON is auto-captured.")
            _log(f"Control file: {CMD_FILE}")
            _log("=" * 60)
            processed = 0
            while True:
                # pump network events + refresh status
                try:
                    _active_page(context).evaluate("() => 1")
                except Exception:
                    pass
                _write_status(context)
                # read new commands
                try:
                    with open(CMD_FILE, "r", encoding="utf-8") as f:
                        lines = [ln.strip() for ln in f.read().splitlines()]
                    lines = [ln for ln in lines if ln and not ln.startswith("#")]
                except Exception:
                    lines = []
                if len(lines) > processed:
                    for raw in lines[processed:]:
                        processed += 1
                        c, _, a = raw.partition(" ")
                        _log(f"> executing: {raw}")
                        try:
                            if not execute(context, c.lower(), a):
                                _write_status(context, "state: quitting")
                                _log("quit received")
                                context.close()
                                _log(f"Done. Output in: {OUT_DIR}")
                                return
                        except Exception as e:
                            _log(f"! command error: {e}")
                    _write_status(context)
                time.sleep(2)

        _write_status(context, "state: closed")
        _log(f"Done. Output in: {OUT_DIR}  (api_json={_api_counter}, snaps={_snap_counter})")
        context.close()


if __name__ == "__main__":
    main()
