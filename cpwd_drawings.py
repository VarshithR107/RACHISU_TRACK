"""Find every drawing sheet in the corpus, by CAD geometry rather than by name.

Why not the file name: a name filter is what once excluded GCC2020.pdf (a
110-page scanned General Conditions) because the CAD sheet-code pattern matched
the year. Names like "NIT PART E.pdf" hold drawings; names like "TENDER
DRAWING.pdf" sometimes hold none.

Why not the page text: text cannot separate "is a drawing" from "mentions a
drawing". A prose clause reading "Connection & interconnection of various panel
as per SLD drawing No. CPWD/RBI/2021/EL/3/101" carries the same words -- DRAWING
NO, SCALE, PLAN -- as a 1,000-span elevation sheet. Three successive text
heuristics each passed their own numeric check and each was still wrong; they
were only caught by rendering the hits and looking at them.

What does work is vector path count. Measured on this corpus:

    a CPWD civil sheet          13,664 paths
    a prose page                    39 paths
    a testing-equipment annexure    86 paths

but the threshold is not 300 -- ruled BOQ and index tables reach 800. Banding
all 19,219 candidate pages by path count separates them cleanly:

    paths     n       mean rotated-span fraction   larger than A3
    300-500   12,382  0.005                         0%
    500-700    3,889  0.006                         0%
    700-900    1,067  0.016                         0%
    900-1200     305  0.018                         0%
    1200-2000    227  0.192                        10%
    >10000       829  0.400                        67%

Rotated text and oversized sheets appear together, and only above ~1200 paths:
that is CAD lettering along dimension lines on an A1/A0 sheet.

Path count alone is not enough, though. Admitting every page over 1,200 paths
let 261 documents in -- ruled BOQ grids (dense ones reach 4,800 paths on their
rules), and prose whose glyphs are vector outlines, where every letter counts as
a path. So a page with no CAD signal must additionally not look like text; see
is_text_page(). That test is applied ONLY without a CAD signal: a real A1 sheet
letters in outlines too, and running it everywhere threw away genuine column
layouts and floor plans.

Together they take 19,219 candidates down to 1,530 sheets across 105 of 957
tenders -- verified by rendering samples of both what is kept and what is
dropped and looking at them, which is the only check that caught the earlier
mistakes. Roughly 1 in 6 of the 83 sheets that survive on path count alone is
still not a drawing; a Notice Inviting Tender cover page with a decorative
border measures med_diag 3.55, just under the cut.

    python cpwd_drawings.py                 scan everything, write the index
    python cpwd_drawings.py --filter-only   re-apply the rule to the last scan
    python cpwd_drawings.py --tender 56327  scan one tender and report
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import statistics
import sqlite3
import time
import zipfile
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
RAW = os.path.join(OUT, "drawings_raw.json")
FINAL = os.path.join(OUT, "drawings_final.json")

# Cheap pre-filter: below this a page cannot be a drawing, and skipping the
# span walk on 250k text pages is most of the runtime.
PATH_FLOOR = 300
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def tender_zip(tid):
    """The PDFs are not on disk as PDFs. Each tender's files live inside
    cpwd_output/_pdfs/<tender_id>/DocumentsList.zip; documents.doc_path records
    only "TenderDocuments", the folder name inside the archive."""
    return os.path.join(OUT, "_pdfs", str(tid), "DocumentsList.zip")


def scan_tender(tid):
    import fitz

    z = tender_zip(tid)
    if not os.path.exists(z):
        return tid, None, "no zip"
    try:
        zf = zipfile.ZipFile(z)
    except Exception as e:
        return tid, None, "bad zip: %s" % e

    hits = []
    for name in zf.namelist():
        ext = os.path.splitext(name)[1].lower()
        if ext in IMG_EXT:
            # A tender occasionally ships a layout as a plain image; it has no
            # geometry to measure, so it is taken at face value and flagged.
            hits.append({"file": name, "page": 1, "kind": "image", "paths": None,
                         "w_in": None, "h_in": None, "spans": None, "rot": None})
            continue
        if ext != ".pdf":
            continue
        try:
            doc = fitz.open(stream=zf.read(name), filetype="pdf")
        except Exception:
            continue
        for i in range(len(doc)):
            try:
                pg = doc[i]
                npaths = len(pg.get_drawings())
            except Exception:
                continue
            if npaths < PATH_FLOOR:
                continue
            spans = rot = 0
            try:
                for b in pg.get_text("dict")["blocks"]:
                    for line in b.get("lines", []):
                        d = line.get("dir", (1, 0))
                        for _s in line.get("spans", []):
                            spans += 1
                            if abs(d[1]) > 0.01:
                                rot += 1
            except Exception:
                pass
            r = pg.rect
            # Two measures of "is this page really text". get_cdrawings returns
            # plain tuples rather than Point objects, which matters on an
            # 83,000-path sheet.
            med_diag = ch_in2 = None
            try:
                diags = []
                for d in pg.get_cdrawings():
                    x0, y0, x1, y1 = d["rect"]
                    diags.append(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
                if diags:
                    med_diag = round(statistics.median(diags), 2)
                area_in2 = (r.width / 72.0) * (r.height / 72.0)
                if area_in2:
                    ch_in2 = round(len(pg.get_text("text").strip()) / area_in2, 1)
            except Exception:
                pass
            hits.append({"file": name, "page": i + 1, "kind": "vector",
                         "paths": npaths, "w_in": round(r.width / 72, 1),
                         "h_in": round(r.height / 72, 1), "spans": spans, "rot": rot,
                         "med_diag": med_diag, "ch_in2": ch_in2})
        doc.close()
    return tid, hits, None


def is_text_page(p):
    """A page admitted on path count alone that is really a document.

    Two kinds reach 1,200 paths without being drawings. A ruled BOQ or schedule
    grid gets there on its rules -- dense ones reach 4,800, well past the 800
    the band table assumed. And a page whose glyphs are vector outlines rather
    than text counts every letter as a path: four tenders ship the same prose
    page on barricading and worker housing, each measuring paths=1222, spans=78.

    Median path diagonal separates them. A glyph outline is letter-sized (5-9
    pt); a CAD segment is a short stroke (0.3-2.4 pt). Characters per square
    inch catches the tables that survive that -- prose and schedules run 17-72,
    a drawing's labels 0.1-17.

    Only ever applied where there is no CAD signal. On a real A1 sheet the
    lettering is outlines too (median diagonal up to 32), so applying this test
    to an oversized or rotated-lettering page throws away genuine column layouts
    and floor plans -- checked by rendering them and looking.
    """
    md = p.get("med_diag")
    return (md is not None and md >= 4.0) or (p.get("ch_in2") or 0) >= 20


def is_drawing(p):
    """See the band table in the module docstring for where these come from."""
    if p["kind"] == "image":
        return True
    n = p["paths"] or 0
    spans = p.get("spans") or 0
    rot_frac = (p.get("rot") or 0) / spans if spans else 0
    oversize = max(p.get("w_in") or 0, p.get("h_in") or 0) > 17      # larger than A3
    if n >= 400 and oversize:
        return True                      # larger than A3: trusted on its own
    if n >= 400 and rot_frac >= 0.05:
        # Rotated lettering means CAD dimensions on a big sheet -- but on a
        # normal-size page it is just as often a ruled schedule with vertical
        # column headers (QA test tables, UPS point schedules, the NIT cover
        # table). 307 such pages were sitting in the index. Glyph size settles
        # it: outlined text measures 4pt and up, a CAD stroke 0.3-2.4. Only
        # med_diag is used here -- a genuine floor plan can carry a dense
        # schedule, so ch_in2 would throw real sheets away (16888 p.399 reads
        # 32.8 and is a FIRST FLOOR PLAN).
        md = p.get("med_diag")
        return not (md is not None and md >= 4.0)
    if n < 1200:
        return False
    return not is_text_page(p)           # admitted on paths alone -- prove it


def apply_filter(raw):
    out = {}
    for tid, pages in raw.items():
        keep = []
        for p in pages:
            if not is_drawing(p):
                continue
            spans = p.get("spans") or 0
            p["rot_frac"] = round((p.get("rot") or 0) / spans, 3) if spans else None
            keep.append(p)
        if keep:
            out[tid] = keep
    return out


def summarise(final, raw=None):
    pages = [p for v in final.values() for p in v]
    if raw is not None:
        print("  candidate pages (>=%d paths) : %d"
              % (PATH_FLOOR, sum(len(v) for v in raw.values())))
    print("  tenders with drawings        : %d" % len(final))
    print("  drawing sheets               : %d" % len(pages))
    sizes = collections.Counter()
    for p in pages:
        if p["kind"] == "image":
            sizes["image file"] += 1
            continue
        mx = max(p.get("w_in") or 0, p.get("h_in") or 0)
        sizes["A4/A3 (<=17in)" if mx <= 17 else
              "A2/A1 (17-24in)" if mx <= 24 else "A1/A0 (>24in)"] += 1
    for k, v in sizes.most_common():
        print("      %-18s %d" % (k, v))
    if final:
        per = sorted(len(v) for v in final.values())
        print("  sheets per tender            : min %d  median %d  max %d"
              % (per[0], per[len(per) // 2], per[-1]))


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tender", help="scan a single tender and print what it finds")
    ap.add_argument("--filter-only", action="store_true",
                    help="re-apply is_drawing() to the stored scan, no re-reading")
    ap.add_argument("--workers", type=int, default=8,
                    help="parallel workers (8 is the measured ceiling on this box)")
    a = ap.parse_args()

    if a.filter_only:
        if not os.path.exists(RAW):
            print("no stored scan at %s -- run without --filter-only first" % RAW)
            return 1
        raw = json.load(open(RAW))
        final = apply_filter(raw)
        json.dump(final, open(FINAL, "w"))
        summarise(final, raw)
        print("wrote %s" % FINAL)
        return 0

    con = sqlite3.connect("file:%s?mode=ro" % DOCS_DB, uri=True)
    if a.tender:
        tids = [a.tender]
    else:
        tids = [str(r[0]) for r in con.execute(
            "SELECT DISTINCT tender_id FROM documents ORDER BY tender_id")]

    t0, raw, errs = time.time(), {}, {}
    if a.tender or a.workers <= 1:
        results = (scan_tender(t) for t in tids)
    else:
        pool = Pool(a.workers)
        results = pool.imap_unordered(scan_tender, tids, chunksize=2)
    for n, (tid, hits, err) in enumerate(results, 1):
        if err:
            errs[tid] = err
        elif hits:
            raw[tid] = hits
        if n % 40 == 0:
            el = time.time() - t0
            print("  %d/%d tenders  %.0fs  (%.1f/s)" % (n, len(tids), el, n / el),
                  flush=True)
    if not a.tender and a.workers > 1:
        pool.close()
        pool.join()

    final = apply_filter(raw)
    if a.tender:
        summarise(final, raw)
        for p in final.get(a.tender, []):
            print("    %s p.%s  %s paths  %sx%s in"
                  % (os.path.basename(p["file"]), p["page"], p["paths"],
                     p["w_in"], p["h_in"]))
        return 0

    json.dump(raw, open(RAW, "w"))
    json.dump(final, open(FINAL, "w"))
    print("\nscanned %d tenders in %.0fs" % (len(tids), time.time() - t0))
    summarise(final, raw)
    if errs:
        by = collections.Counter(errs.values())
        print("  not scannable                : %d  %s" % (len(errs), dict(by)))
        print("      (a tender with no local zip cannot have its sheets rendered;"
              " .rar members were never retained)")
    print("wrote %s and %s" % (RAW, FINAL))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
