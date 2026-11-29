"""
Recover the documents the harvest could not read.

The full-band harvest finished with 0 tender-level failures, but 34 individual
documents were stored with `extract_ok = 0` and the error
`unsupported format (magic=..., N bytes)`. They are not corrupt -- they are
three formats the PDF pipeline was never taught:

    magic d0cf11e0  10 files  legacy Word .doc (OLE2 compound document)
    magic 526172..  19 files  RAR archives of drawing sheets
    magic ffd8ffe0   5 files  JPEG -- press notices and layout plans

That mattered more than 34-of-2,323 suggests. Tenders **22126** and **22128**
(EMRS schools, Rs 32.8 Cr and Rs 32.2 Cr) publish their *entire* NIT as .doc and
nothing else, so both sat in the database with zero pages, zero characters and
zero extracted fields -- the only two genuinely empty tenders in the band.

Nothing here touches the network. `--keep-pdfs` retained the portal's own zip per
tender under cpwd_output/_pdfs, so every one of these files is already on disk.

    .doc   -> Microsoft Word (COM) converts to PDF, then the normal PDF pipeline
              runs over it, so pages, tables and field extraction behave exactly
              as they do for every other tender. Macros are force-disabled: these
              are untrusted files downloaded from a public portal.
    .jpg   -> rendered straight through RapidOCR, stored as a single OCR page.
    .rar   -> Windows ships libarchive as tar.exe, which reads RAR natively, so
              no third-party unpacker is needed. Each inner PDF is registered as
              its own document named "ARCHITECTURAL1.rar!D&A-A-000-R-01.pdf".

  python cpwd_recover.py --dry-run
  python cpwd_recover.py
  python cpwd_recover.py --only 22126
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

import cpwd_ocr
from cpwd_docs_fetch import _one_file

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
PDF_DIRS = [os.path.join(OUT, "_pdfs"), os.path.join(OUT, "_survey_pdfs")]
TAR = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# --------------------------------------------------------------- locating bytes
def doc_bytes(tender_id: str, file_name: str):
    """Pull one document out of the retained per-tender bundles.

    Mirrors cpwd_ocr_pass.tender_bytes: a few tenders nest a second zip inside
    the portal's own, so one level of nesting is searched too.
    """
    for base in PDF_DIRS:
        tdir = os.path.join(base, str(tender_id))
        if not os.path.isdir(tdir):
            continue
        for entry in sorted(os.listdir(tdir)):
            path = os.path.join(tdir, entry)
            if entry == file_name and os.path.isfile(path):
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
            for n in z.namelist():
                if n.lower().endswith(".zip"):
                    try:
                        zz = zipfile.ZipFile(io.BytesIO(z.read(n)))
                    except Exception:
                        continue
                    for m in zz.namelist():
                        if os.path.basename(m) == file_name:
                            return zz.read(m)
    return None


# ------------------------------------------------------------------ .doc -> PDF
_WORD = None


def _word():
    """One Word instance for the whole run; COM start-up is ~2 s."""
    global _WORD
    if _WORD is None:
        import win32com.client as client
        app = client.gencache.EnsureDispatch("Word.Application")
        app.Visible = False
        app.DisplayAlerts = 0
        # msoAutomationSecurityForceDisable -- these .doc files came off a public
        # portal and are opened unattended, so macros must never run.
        try:
            app.AutomationSecurity = 3
        except Exception:
            pass
        _WORD = app
    return _WORD


def close_word():
    global _WORD
    if _WORD is not None:
        try:
            _WORD.Quit(0)
        except Exception:
            pass
        _WORD = None


def doc_to_pdf(raw: bytes) -> bytes:
    """Convert legacy Word to PDF with Word itself, and return the PDF bytes.

    Going through PDF rather than scraping the text directly is what keeps these
    two tenders consistent with the other 955: the same extract_pdf() then finds
    the same pages, the same ruled tables and the same fields.
    """
    tmp = tempfile.mkdtemp(prefix="cpwd_doc_")
    src = os.path.join(tmp, "in.doc")
    dst = os.path.join(tmp, "out.pdf")
    try:
        with open(src, "wb") as fh:
            fh.write(raw)
        app = _word()
        d = app.Documents.Open(src, ReadOnly=True, AddToRecentFiles=False,
                               ConfirmConversions=False, Visible=False)
        try:
            d.SaveAs2(dst, FileFormat=17)   # wdFormatPDF
        finally:
            d.Close(0)
        with open(dst, "rb") as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ image -> OCR
def image_pages(raw: bytes):
    """One scanned notice -> one OCR page record."""
    text, conf, nbox = cpwd_ocr.ocr_png(raw)
    if not text or text.startswith("[ocr failed") or not nbox:
        return [], 0, None
    return [(1, text.count("\n") + 1, text, 1, round(conf, 4))], 1, round(conf, 4)


# ------------------------------------------------------------------ rar -> files
def rar_members(raw: bytes):
    """Unpack a RAR with Windows' bundled libarchive (tar.exe). Yields (name, bytes)."""
    tmp = tempfile.mkdtemp(prefix="cpwd_rar_")
    arc = os.path.join(tmp, "a.rar")
    dest = os.path.join(tmp, "x")
    os.makedirs(dest, exist_ok=True)
    try:
        with open(arc, "wb") as fh:
            fh.write(raw)
        r = subprocess.run([TAR, "-xf", arc, "-C", dest],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return [], (r.stderr or "tar failed")[:160]
        out = []
        for path in sorted(glob.glob(os.path.join(dest, "**", "*"), recursive=True)):
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    out.append((os.path.relpath(path, dest).replace("\\", "/"),
                                fh.read()))
        return out, None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------- storage
def store_pages(con, doc_uid, rec):
    """Write one extracted record over an existing documents row."""
    con.execute("DELETE FROM doc_pages WHERE doc_uid = ?", (doc_uid,))
    con.execute("DELETE FROM doc_tables WHERE doc_uid = ?", (doc_uid,))
    con.executemany(
        """INSERT OR REPLACE INTO doc_pages
             (doc_uid, page_no, n_lines, text_z, is_ocr, ocr_conf)
           VALUES (?,?,?,?,?,?)""",
        [(doc_uid, p[0], p[1], zlib.compress((p[2] or "").encode("utf-8"), 6),
          p[3], p[4]) for p in rec["pages"]])
    for pno, tno, rows in rec.get("tables") or []:
        con.execute(
            """INSERT OR REPLACE INTO doc_tables
                 (doc_uid, page_no, table_no, n_rows, rows_json)
               VALUES (?,?,?,?,?)""",
            (doc_uid, pno, tno, len(rows), _json(rows)))
    con.execute(
        """UPDATE documents
              SET n_pages = ?, n_chars = ?, n_lines = ?, sha256 = ?,
                  extract_ok = 1, error = NULL, downloaded = 1,
                  n_ocr_pages = ?, mean_ocr_conf = ?, n_scan_pages = ?
            WHERE doc_uid = ?""",
        (rec["n_pages"], rec["n_chars"], rec["n_lines"], rec["sha256"],
         rec.get("n_ocr_pages") or 0, rec.get("mean_ocr_conf"),
         rec.get("n_scan_pages") or 0, doc_uid))


def _json(rows):
    import json
    return json.dumps(rows, ensure_ascii=False)


def new_document(con, tender_id, pid, docid, file_name, description, size):
    """Register an archive member as its own document row; returns its doc_uid."""
    cur = con.execute(
        """INSERT OR IGNORE INTO documents
             (tender_id, pid, docid, file_name, description, size_bytes,
              downloaded, extract_ok)
           VALUES (?,?,?,?,?,?,1,0)""",
        (tender_id, pid, docid, file_name, description, size))
    if cur.lastrowid and cur.rowcount:
        return cur.lastrowid
    row = con.execute(
        """SELECT doc_uid FROM documents
            WHERE tender_id = ? AND file_name = ? AND docid IS ?""",
        (tender_id, file_name, docid)).fetchone()
    return row[0] if row else None


# ------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="restrict to one tender_id")
    ap.add_argument("--skip-rar", action="store_true",
                    help="leave the drawing archives alone")
    args = ap.parse_args()

    con = sqlite3.connect(DOCS_DB, timeout=180)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=180000")

    q = """SELECT doc_uid, tender_id, pid, docid, file_name, description, size_bytes
             FROM documents WHERE extract_ok = 0"""
    params = ()
    if args.only:
        q += " AND tender_id = ?"
        params = (args.only,)
    todo = con.execute(q + " ORDER BY tender_id, file_name", params).fetchall()
    print(f"{len(todo)} unreadable documents")

    tally = {"doc": 0, "image": 0, "rar": 0, "rar_members": 0,
             "chars": 0, "failed": 0}
    t0 = time.time()

    for uid, tid, pid, docid, fn, desc, size in todo:
        low = (fn or "").lower()
        raw = doc_bytes(tid, fn)
        if raw is None:
            print(f"  [miss] {tid}/{fn[:52]} - not retained on disk")
            tally["failed"] += 1
            continue

        try:
            # ---------------------------------------------------- legacy Word
            if low.endswith((".doc", ".dot")) or raw[:8].hex().startswith("d0cf11e0"):
                if args.dry_run:
                    print(f"  [doc ] {tid}/{fn[:52]} ({len(raw):,} B)")
                    continue
                pdf = doc_to_pdf(raw)
                rec = _one_file(fn + ".pdf", pdf)
                rec["sha256"] = hashlib.sha256(raw).hexdigest()
                if rec.get("error") or not rec["pages"]:
                    raise RuntimeError(rec.get("error") or "no pages")
                store_pages(con, uid, rec)
                con.commit()
                tally["doc"] += 1
                tally["chars"] += rec["n_chars"]
                print(f"  [doc ] {tid}/{fn[:46]} -> {rec['n_pages']} pages, "
                      f"{rec['n_chars']:,} chars, {len(rec['tables'])} tables")

            # --------------------------------------------------------- images
            elif low.endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")):
                if args.dry_run:
                    print(f"  [img ] {tid}/{fn[:52]} ({len(raw):,} B)")
                    continue
                pages, nocr, conf = image_pages(raw)
                if not pages:
                    raise RuntimeError("OCR returned nothing")
                rec = {"sha256": hashlib.sha256(raw).hexdigest(),
                       "n_pages": 1, "n_chars": len(pages[0][2]),
                       "n_lines": pages[0][1], "pages": pages, "tables": [],
                       "n_ocr_pages": nocr, "mean_ocr_conf": conf,
                       "n_scan_pages": 1}
                store_pages(con, uid, rec)
                con.commit()
                tally["image"] += 1
                tally["chars"] += rec["n_chars"]
                print(f"  [img ] {tid}/{fn[:46]} -> {rec['n_chars']:,} chars "
                      f"@ conf {conf}")

            # --------------------------------------------------------- archives
            elif low.endswith((".rar", ".7z")):
                if args.skip_rar:
                    continue
                members, err = rar_members(raw)
                if err:
                    raise RuntimeError(err)
                inner = [(n, b) for n, b in members
                         if n.lower().endswith((".pdf", ".docx", ".xlsx", ".txt"))]
                if args.dry_run:
                    print(f"  [rar ] {tid}/{fn[:46]} -> {len(members)} members, "
                          f"{len(inner)} readable")
                    continue
                got = 0
                for name, blob in inner:
                    child = f"{fn}!{os.path.basename(name)}"
                    cuid = new_document(con, tid, pid, docid, child,
                                        f"(inside {fn}) {desc or ''}".strip(),
                                        len(blob))
                    if cuid is None:
                        continue
                    crec = _one_file(os.path.basename(name), blob)
                    if crec.get("error") and not crec["pages"]:
                        continue
                    store_pages(con, cuid, crec)
                    got += 1
                    tally["chars"] += crec["n_chars"]
                # the archive itself now has a known, recorded composition
                con.execute(
                    """UPDATE documents
                          SET extract_ok = 1, n_pages = 0, n_chars = 0, n_lines = 0,
                              sha256 = ?,
                              error = ?
                        WHERE doc_uid = ?""",
                    (hashlib.sha256(raw).hexdigest(),
                     f"archive: unpacked {got}/{len(members)} members as "
                     f"separate documents", uid))
                con.commit()
                tally["rar"] += 1
                tally["rar_members"] += got
                print(f"  [rar ] {tid}/{fn[:46]} -> {got} documents "
                      f"of {len(members)} members")
            else:
                print(f"  [?   ] {tid}/{fn[:52]} magic={raw[:8].hex()}")
                tally["failed"] += 1
        except Exception as e:
            tally["failed"] += 1
            print(f"  [FAIL] {tid}/{fn[:46]} - {type(e).__name__}: {str(e)[:110]}")
            if not args.dry_run:
                con.execute("UPDATE documents SET error = ? WHERE doc_uid = ?",
                            (f"recover failed: {type(e).__name__}: {str(e)[:150]}",
                             uid))
                con.commit()

    close_word()
    print(f"\n.doc {tally['doc']} · images {tally['image']} · archives "
          f"{tally['rar']} ({tally['rar_members']} inner documents) · "
          f"failed {tally['failed']}")
    print(f"{tally['chars']:,} characters recovered in {(time.time()-t0)/60:.1f} min")
    con.close()


if __name__ == "__main__":
    main()
