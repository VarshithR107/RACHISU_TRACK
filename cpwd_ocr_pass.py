"""
Targeted OCR pass over the scanned pages already identified during the harvest.

The crawl ran with OCR off, which was the right call: scan pages are heavily
concentrated (two thirds of documents have none, the top 5 documents held 39% of
them), so a per-document cap would have paid for hours of drawing sheets to
reach a tenth of the real prose. Instead `documents.n_scan_pages` was recorded
throughout, so the work-list is now exact rather than guessed:

    20,352 scan pages, of which  16,103  NIT / schedules
                                  1,348  GCC / general conditions
                                  2,542  other
                                    351  drawings          <- skipped by default

Only 1.7% is drawings, and drawings carry almost no prose, so `--skip-drawings`
(the default) buys back very little cost but avoids the one category where OCR
reliably wastes time.

Pages are re-rendered from the PDFs retained under cpwd_output/_pdfs, so this
needs no network access and can be stopped and restarted freely -- a page whose
`doc_pages.is_ocr` is already 1 is never redone.

  python cpwd_ocr_pass.py --measure 40        # time it on 40 pages, write nothing
  python cpwd_ocr_pass.py --limit 50          # OCR 50 documents
  python cpwd_ocr_pass.py                     # the whole work-list
"""

from __future__ import annotations

import argparse
import io
import os
import re
import queue
import sqlite3
import sys
import threading
import time
import zipfile
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

import fitz  # PyMuPDF

from cpwd_ocr import is_scan_page, ocr_png, render_png

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
PDF_DIRS = [os.path.join(OUT, "_pdfs"), os.path.join(OUT, "_survey_pdfs")]

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# The trailing alternative is meant for CAD sheet codes -- EL-01.pdf, WS-07.pdf,
# DL-08.pdf. As `^[a-z]{1,3}-?\d+\.pdf` it also matched **GCC2020.pdf**, the
# 110-page scanned General Conditions of Contract, which CPWD attaches to tender
# after tender: 880 pages of contract prose across 8 tenders, silently excluded
# from OCR as "drawings". Sheet codes carry at most three digits, and an
# unhyphenated one is short, so requiring either the hyphen or a short digit run
# separates them from a document named after a year.
DRAWING = re.compile(
    r"draw|arch|struct|elect|plumb|hvac|layout|sheet|"
    r"^[a-z]{1,3}-\d+\.pdf|^[a-z]{1,3}\d{1,3}\.pdf", re.I)


def tender_bytes(tender_id: str, file_name: str):
    """Fetch one document's bytes out of the retained bundles.

    --keep-pdfs stored the portal's own zip per tender, and a few of those hold
    a further zip inside (44 PDFs across 3 tenders were only reachable that
    way), so nested archives are searched too.
    """
    for base in PDF_DIRS:
        tdir = os.path.join(base, str(tender_id))
        if not os.path.isdir(tdir):
            continue
        for entry in os.listdir(tdir):
            path = os.path.join(tdir, entry)
            if entry.lower().endswith(".pdf") and entry == file_name:
                with open(path, "rb") as fh:
                    return fh.read()
            if not entry.lower().endswith(".zip"):
                continue
            try:
                z = zipfile.ZipFile(path)
            except Exception:
                continue
            for n in z.namelist():
                if os.path.basename(n) == file_name:
                    return z.read(n)
            for n in z.namelist():          # one level of nesting
                if n.lower().endswith(".zip"):
                    try:
                        zz = zipfile.ZipFile(io.BytesIO(z.read(n)))
                    except Exception:
                        continue
                    for m in zz.namelist():
                        if os.path.basename(m) == file_name:
                            return zz.read(m)
    return None


# A scan page is one the *fetcher* called a scan: under 400 native characters
# and more than 30% image area. `n_lines = 0` is not that test and never was --
# a scanned page carrying a margin stamp, a page number or a signature line
# extracts a handful of short lines and is still entirely an image. Selecting on
# it found 2,359 of the 20,352 recorded scan pages, i.e. **11.6%** -- the very
# coverage this pass exists to avoid (see the module docstring on why a
# per-document cap was rejected for reaching 11.4%).
#
# text_z is zlib of the page text, so its length bounds the character count from
# above: under-400-character text cannot exceed ~411 compressed bytes. 512 is a
# deliberately loose superset, since the authoritative discriminator
# (`is_scan_page`, the fetcher's own) re-runs per page once the PDF is open and
# rejects whatever slips through. Loose here costs a get_text() call; tight here
# silently drops pages.
CAND_TEXT_Z = 512


def copy_from_twin(con, uid, sha):
    """If an identical file (same sha256) has already been OCR'd, copy its pages.

    CPWD attaches the same standard annexes to tender after tender: the 110-page
    scanned GCC2020.pdf is byte-identical under 8 different tenders, i.e. 880
    pages of the same OCR. Returns the number of pages copied.
    """
    if not sha:
        return 0
    twin = con.execute(
        """SELECT doc_uid FROM documents
            WHERE sha256 = ? AND doc_uid <> ? AND COALESCE(n_ocr_pages, 0) > 0
            ORDER BY n_ocr_pages DESC LIMIT 1""", (sha, uid)).fetchone()
    if not twin:
        return 0
    src = twin[0]
    rows = con.execute(
        """SELECT page_no, text_z, n_lines, ocr_conf FROM doc_pages
            WHERE doc_uid = ? AND is_ocr = 1""", (src,)).fetchall()
    if not rows:
        return 0
    ok = 0
    for pno, tz, nl, conf in rows:
        cur = con.execute(
            """UPDATE doc_pages SET text_z = ?, n_lines = ?, is_ocr = 1, ocr_conf = ?
                WHERE doc_uid = ? AND page_no = ? AND COALESCE(is_ocr, 0) = 0""",
            (tz, nl, conf, uid, pno))
        ok += cur.rowcount
    if ok:
        agg = con.execute(
            """SELECT COUNT(*), SUM(LENGTH(text_z)), AVG(ocr_conf), SUM(n_lines)
                 FROM doc_pages WHERE doc_uid = ? AND is_ocr = 1""", (uid,)).fetchone()
        chars = con.execute(
            "SELECT COALESCE(SUM(n_chars),0) FROM documents WHERE doc_uid = ?",
            (src,)).fetchone()[0]
        con.execute(
            """UPDATE documents
                  SET n_ocr_pages = ?, mean_ocr_conf = ?,
                      n_chars = COALESCE(n_chars, 0) + ?, n_lines = COALESCE(n_lines,0) + ?
                WHERE doc_uid = ?""",
            (agg[0], round(agg[2], 4) if agg[2] is not None else None,
             chars, agg[3] or 0, uid))
        con.commit()
    return ok


def pages_to_do(con, doc_uid):
    return [r[0] for r in con.execute(
        """SELECT page_no FROM doc_pages
            WHERE doc_uid = ? AND COALESCE(is_ocr, 0) = 0
              AND (text_z IS NULL OR LENGTH(text_z) <= ?)
            ORDER BY page_no""", (doc_uid, CAND_TEXT_Z))]


def empty_worklist(con, limit=None):
    """Documents that extract to zero characters, whatever the page classifier said.

    is_scan_page() calls a page a scan only when an image covers more than 30% of
    it, which is the right test for finding scanned prose inside a mostly-digital
    NIT. It is the wrong test for a document that yielded *nothing at all*: a
    vector elevation drawing, a 4-page bank list photographed small, a one-page
    receipt. Those come back with n_scan_pages = 0 and no text, so the ordinary
    worklist cannot see them and they stay blank with no reason recorded.

    Here every page of such a document is OCR'd regardless. Either it produces
    text, or the document is demonstrated to carry none -- which is itself the
    answer, and gets written back as the reason.
    """
    rows = con.execute("""
        SELECT d.doc_uid, d.tender_id, d.file_name, d.sha256,
               (SELECT COUNT(*) FROM doc_pages p
                 WHERE p.doc_uid = d.doc_uid AND COALESCE(p.is_ocr, 0) = 0) AS todo
          FROM documents d
         WHERE COALESCE(d.n_chars, 0) = 0 AND d.downloaded = 1
           AND COALESCE(d.error,'') NOT LIKE 'archive:%'
         ORDER BY todo DESC""").fetchall()
    out = [(uid, str(tid), fn, todo, sha) for uid, tid, fn, sha, todo in rows if todo]
    return out[:limit] if limit else out


def worklist(con, skip_drawings=True, limit=None, empty_first=False):
    """Documents holding un-OCR'd scan pages, densest first.

    `empty_first` promotes the documents that currently extract to *zero*
    characters. Those are the sharpest case of missing data in the corpus -- a
    stored document that says nothing at all -- and there are only ~116 of them
    against ~19k scan pages overall, so doing them first buys the largest
    visible completeness gain for a small fraction of the total cost.
    """
    rows = con.execute("""
        SELECT d.doc_uid, d.tender_id, d.file_name, d.n_scan_pages,
               COALESCE(d.n_chars, 0) AS chars, d.sha256,
               (SELECT COUNT(*) FROM doc_pages p
                 WHERE p.doc_uid = d.doc_uid AND COALESCE(p.is_ocr, 0) = 0
                   AND (p.text_z IS NULL OR LENGTH(p.text_z) <= ?)) AS todo
          FROM documents d
         WHERE COALESCE(d.n_scan_pages, 0) > 0 AND d.downloaded = 1
         ORDER BY todo DESC""", (CAND_TEXT_Z,)).fetchall()
    out = []
    for uid, tid, fn, nsc, chars, sha, todo in rows:
        if not todo:
            continue
        if skip_drawings and DRAWING.search(fn or ""):
            continue
        out.append((uid, str(tid), fn, todo, chars, sha))
    if empty_first:
        out.sort(key=lambda r: (r[4] != 0, -r[3]))
    out = [(uid, tid, fn, todo, sha) for uid, tid, fn, todo, _, sha in out]
    return out[:limit] if limit else out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="max documents")
    ap.add_argument("--measure", type=int, default=0,
                    help="time N pages and write nothing")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    ap.add_argument("--include-drawings", action="store_true")
    ap.add_argument("--force-empty", action="store_true",
                    help="OCR every page of every document that currently holds "
                         "zero characters, ignoring the scan-page test")
    ap.add_argument("--empty-first", action="store_true",
                    help="OCR the documents that currently hold zero characters "
                         "before anything else")
    args = ap.parse_args()

    con = sqlite3.connect(DOCS_DB, timeout=120)
    con.execute("PRAGMA journal_mode=WAL")
    if args.force_empty:
        work = empty_worklist(con, limit=args.limit)
    else:
        work = worklist(con, skip_drawings=not args.include_drawings,
                        limit=args.limit, empty_first=args.empty_first)
    total_pages = sum(w[3] for w in work)
    print(f"{len(work):,} documents / {total_pages:,} candidate pages"
          f"  (workers={args.workers}, {'MEASURE ONLY' if args.measure else 'writing'})")

    done_pages = ocr_pages = 0
    t0 = time.time()
    budget = args.measure or None

    # ---- streaming submission -------------------------------------------
    # The original loop called pool.map() once per document, so the pool sat
    # idle at every document boundary and a document with 3 scan pages left 11
    # of 14 workers doing nothing. Measured: 0.54 pages/s against a 4.6 pages/s
    # ceiling (rendering is 0.06 s/page, OCR 3.06 s/page single-process), i.e.
    # ~12% utilisation and a 14 h projection. Pages are now submitted one at a
    # time across document boundaries with a rolling in-flight window, so a
    # worker only ever waits on its own next page.
    def page_stream(pcon):
        """Yield (doc_uid, page_no, png) across every document in the worklist.

        Takes its own connection: sqlite3 refuses a connection used from a
        thread other than the one that created it, and this runs on the
        producer thread.
        """
        for n, (uid, tid, fn, todo, sha) in enumerate(work, 1):
            # One representative per distinct file is OCR'd; every other copy of
            # the same bytes is served from it once it lands (see twins below).
            if sha:
                if sha in seen_sha:
                    twins.append((uid, tid, fn, sha))
                    continue
                seen_sha.add(sha)
            data = tender_bytes(tid, fn)
            if not data:
                print(f"  [skip] {tid}/{fn[:44]} - not found on disk", flush=True)
                missing_on_disk.add(uid)
                continue
            try:
                doc = fitz.open(stream=data, filetype="pdf")
            except Exception as e:
                print(f"  [skip] {tid}/{fn[:44]} - {type(e).__name__}", flush=True)
                continue
            try:
                for pno in pages_to_do(pcon, uid):
                    try:
                        page = doc[pno - 1]
                    except Exception:
                        continue
                    # same discriminator the fetcher used, so divider sheets
                    # ("PART-B" on an otherwise blank page) are not paid for twice.
                    # --force-empty deliberately bypasses it: the document already
                    # yielded nothing, so there is no text to protect.
                    if not args.force_empty and not is_scan_page(
                            page, page.get_text("text")):
                        continue
                    yield uid, pno, render_png(page), n
            finally:
                doc.close()

    missing_on_disk = set()   # documents whose bytes are not retained locally
    seen_sha = set()      # distinct files already sent for OCR this run
    twins = []            # (uid, tid, fn, sha) served by copying afterwards
    pending = {}          # doc_uid -> [(page_no, text, conf), ...]
    remaining = {}        # doc_uid -> pages still in flight
    last_doc = [0]

    def flush(uid):
        """Write one document's OCR results once all its pages are back."""
        rows, confs, chars = [], [], 0
        for pno, text, conf in pending.pop(uid, []):
            if not text or text.startswith("[ocr failed"):
                continue
            rows.append((zlib.compress(text.encode("utf-8"), 6),
                         len(text.splitlines()), round(conf, 4), uid, pno))
            confs.append(conf); chars += len(text)
        if not rows:
            return 0
        con.executemany(
            """UPDATE doc_pages SET text_z = ?, n_lines = ?, is_ocr = 1,
                                    ocr_conf = ?
                WHERE doc_uid = ? AND page_no = ?""", rows)
        con.execute(
            """UPDATE documents
                  SET n_ocr_pages = COALESCE(n_ocr_pages, 0) + ?,
                      mean_ocr_conf = ?,
                      n_chars = COALESCE(n_chars, 0) + ?,
                      n_lines = COALESCE(n_lines, 0) + ?
                WHERE doc_uid = ?""",
            (len(rows), round(sum(confs) / len(confs), 4), chars,
             sum(r[1] for r in rows), uid))
        con.commit()
        return len(rows)

    def harvest(fut_map, done_futs):
        nonlocal done_pages, ocr_pages
        for f in done_futs:
            uid, pno = fut_map.pop(f)
            try:
                text, conf, nbox = f.result()
            except Exception as e:
                text, conf = f"[ocr failed: {type(e).__name__}]", 0.0
            pending.setdefault(uid, []).append((pno, text, conf))
            remaining[uid] -= 1
            done_pages += 1
            if remaining[uid] == 0:
                remaining.pop(uid)
                if not args.measure:
                    ocr_pages += flush(uid)
                else:
                    pending.pop(uid, None)

    # The parent has to open a tender's retained zip (some are 270 MB), inflate
    # the member and render the page before a worker has anything to chew on.
    # Doing that on the submitting thread left 14 workers at 25% of one core
    # each -- they were starved, not busy. The producer runs on its own thread
    # and hands pages over through a bounded queue, so zip I/O and rendering
    # overlap with OCR instead of taking turns with it.
    inflight = max(2, args.workers * 3)
    q = queue.Queue(maxsize=inflight * 2)
    DONE = object()

    def produce():
        pcon = sqlite3.connect(f"file:{DOCS_DB}?mode=ro", uri=True, timeout=180)
        pcon.execute("PRAGMA busy_timeout=180000")
        try:
            for item in page_stream(pcon):
                q.put(item)
        except Exception as e:                       # pragma: no cover
            print(f"  [producer] {type(e).__name__}: {str(e)[:120]}", flush=True)
        finally:
            pcon.close()
            q.put(DONE)

    fut_map = {}
    stop = False
    producer = threading.Thread(target=produce, daemon=True)
    producer.start()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        while True:
            while len(fut_map) < inflight and not stop:
                try:
                    item = q.get(timeout=0.05)
                except queue.Empty:
                    break
                if item is DONE:
                    stop = True
                    break
                uid, pno, png, docn = item
                remaining[uid] = remaining.get(uid, 0) + 1
                fut_map[pool.submit(ocr_png, png)] = (uid, pno)
                last_doc[0] = docn
            if not fut_map:
                if stop:
                    break
                continue
            done_futs, _ = wait(fut_map, return_when=FIRST_COMPLETED)
            harvest(fut_map, done_futs)

            el = time.time() - t0
            if done_pages and (done_pages % 200 < len(done_futs) or budget):
                rate = done_pages / el if el else 0
                eta = (total_pages - done_pages) / rate / 3600 if rate else 0
                print(f"  doc {last_doc[0]}/{len(work)} · {done_pages:,} pages OCR'd · "
                      f"{rate:.2f} pages/s · {ocr_pages:,} written · ETA {eta:.1f} h",
                      flush=True)
            if budget and done_pages >= budget:
                stop = True
                fut_map.clear()
                break

    # any document whose pages were all collected but never flushed (budget cut)
    if not args.measure:
        for uid in list(pending):
            ocr_pages += flush(uid)

    # Duplicates are served from their source now that it has been OCR'd. This
    # is where the saving lands: the 110-page scanned GCC2020.pdf is attached
    # byte-identically to 8 tenders, and only one of them was ever rendered.
    copied_pages = copied_docs = 0
    if not args.measure:
        for uid, tid, fn, sha in twins:
            got = copy_from_twin(con, uid, sha)
            if got:
                copied_docs += 1
                copied_pages += got
        if twins:
            print(f"  {copied_docs}/{len(twins)} duplicate documents served by "
                  f"copying {copied_pages:,} pages from an identical file",
                  flush=True)

    # Whatever is still blank after this pass is blank for a reason, and the
    # reason gets written down. A document that holds no prose (an architectural
    # perspective render, a vector elevation) is a fact about the document; a
    # document whose bytes were never retained is a fact about the crawl.
    # Recording them as the same thing -- or as nothing at all -- is what makes
    # "empty" look like a bug when it is an answer.
    if args.force_empty and not args.measure:
        if missing_on_disk:
            con.executemany(
                """UPDATE documents
                      SET error = 'not retained locally: no copy under _pdfs, so it could not be re-read without another crawl'
                    WHERE doc_uid = ? AND COALESCE(n_chars,0) = 0""",
                [(u,) for u in missing_on_disk])
        cur = con.execute(
            """UPDATE documents
                  SET error = 'no text layer: OCR of every page returned nothing (image-only render, vector drawing or blank sheet)'
                WHERE COALESCE(n_chars,0) = 0 AND downloaded = 1
                  AND COALESCE(error,'') NOT LIKE 'archive:%'
                  AND COALESCE(error,'') NOT LIKE 'not retained locally:%'""")
        con.commit()
        still = con.execute(
            "SELECT COUNT(*) FROM documents WHERE COALESCE(n_chars,0)=0").fetchone()[0]
        print(f"{still} documents hold no text; every one now records why "
              f"({cur.rowcount} newly labelled)", flush=True)

    el = time.time() - t0
    rate = done_pages / el if el else 0
    print(f"\n{done_pages:,} pages in {el/60:.1f} min = {rate:.2f} pages/s")
    if rate:
        print(f"projected for all {total_pages:,} pages: {total_pages/rate/3600:.1f} h")
    con.close()


if __name__ == "__main__":
    main()
