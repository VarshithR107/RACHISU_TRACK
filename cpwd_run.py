"""
The front door. One command to check the system and show it.

    python cpwd_run.py                      verify, print the headline, open the reports
    python cpwd_run.py --no-open            verify and print only (no browser)
    python cpwd_run.py --search "escalation"   search every page instead
    python cpwd_run.py --tender 22126       everything known about one tender
    python cpwd_run.py --rebuild            regenerate fields, index and reports
    python cpwd_run.py --dossiers           build the per-tender dossiers
    python cpwd_run.py --dossiers --reindex rescan drawings and clauses first

Running the self-test first is deliberate: it is the fastest honest answer to
"is this thing actually complete?", and it exits non-zero if it is not, so this
script refuses to open a report over a broken corpus unless told to.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
META_DB = os.path.join(OUT, "cpwd_tenders.db")

REPORTS = ["bid_briefs_15_50cr.html", "tender_dossiers_15_50cr.html"]
DRAWINGS = os.path.join(OUT, "drawings_final.json")
SALIENT = os.path.join(OUT, "salient.json")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def run(*cmd, check=True):
    r = subprocess.run([sys.executable, "-u", *cmd], cwd=ROOT)
    if check and r.returncode:
        sys.exit(r.returncode)
    return r.returncode


def rule(title):
    # Subprocesses write straight to the file descriptor while this process's
    # stdout is block-buffered when piped, so an unflushed header arrives after
    # the output it is meant to introduce.
    print(f"\n{title}\n{'=' * len(title)}", flush=True)


def headline():
    """The numbers worth saying out loud, read live rather than hard-coded."""
    if not os.path.exists(DOCS_DB):
        print(f"  {DOCS_DB} not found -- nothing harvested yet")
        return
    d = sqlite3.connect(f"file:{DOCS_DB}?mode=ro", uri=True)
    one = lambda q: d.execute(q).fetchone()[0]

    tenders = one("SELECT COUNT(*) FROM tender_detail")
    docs = one("SELECT COUNT(*) FROM documents")
    pages = one("SELECT COUNT(*) FROM doc_pages")
    chars = one("SELECT COALESCE(SUM(n_chars),0) FROM documents")
    values = one("SELECT COUNT(*) FROM tender_fields")
    traced = one("SELECT COUNT(*) FROM tender_fields WHERE doc_uid IS NOT NULL")
    ocr = one("SELECT COUNT(*) FROM doc_pages WHERE is_ocr = 1")
    cost = one("SELECT COALESCE(SUM(est_cost),0) FROM tender_detail")

    print(f"  {tenders:>9,}  tenders read end to end")
    print(f"  {docs:>9,}  documents")
    print(f"  {pages:>9,}  pages")
    print(f"  {chars/1e6:>9,.0f}M characters of searchable text")
    print(f"  {ocr:>9,}  pages recovered by OCR")
    print(f"  {values:>9,}  extracted values, {traced:,} ({100*traced/max(values,1):.0f}%) "
          f"citing the page they came from")
    print(f"  {cost/1e7:>9,.0f}  Cr of work covered (₹)")

    if os.path.exists(META_DB):
        m = sqlite3.connect(f"file:{META_DB}?mode=ro", uri=True)
        rows = m.execute("SELECT COUNT(*) FROM tenders").fetchone()[0]
        print(f"  {rows:>9,}  tenders in the metadata layer (both portal lists)")
        m.close()
    d.close()


def show_tender(tid):
    d = sqlite3.connect(f"file:{DOCS_DB}?mode=ro", uri=True)
    t = d.execute("""SELECT name_of_work, est_cost, nit, doc_count
                       FROM tender_detail WHERE tender_id = ?""", (tid,)).fetchone()
    if not t:
        print(f"tender {tid} is not in the harvested band")
        return
    rule(f"TENDER {tid}")
    print(f"  {t[0][:150]}")
    print(f"  NIT {t[2]}   ₹{(t[1] or 0)/1e7:,.2f} Cr")

    print("\n  documents")
    for fn, np_, nc, noc in d.execute(
            """SELECT file_name, n_pages, n_chars, n_ocr_pages FROM documents
                WHERE tender_id = ? ORDER BY n_pages DESC""", (tid,)):
        tag = f"  ({noc} OCR'd)" if noc else ""
        print(f"    {(fn or '')[:54]:56s} {np_ or 0:>4} p  {nc or 0:>9,} c{tag}")

    print("\n  extracted values           (* = names the page it came from)")
    for f, v, band, score, pno, fn in d.execute(
            """SELECT tf.field, tf.value, tf.conf_band, tf.score, tf.page_no, doc.file_name
                 FROM tender_fields tf
                 LEFT JOIN documents doc ON doc.doc_uid = tf.doc_uid
                WHERE tf.tender_id = ? ORDER BY tf.field""", (tid,)):
        src = f"  * p.{pno} of {fn[:28]}" if pno else ""
        print(f"    {f:26s} {str(v)[:34]:36s} {band or '':7s} {score}{src}")

    c = d.execute("""SELECT n_fields, mean_score, n_low, n_conflict, conflicts
                       FROM tender_confidence WHERE tender_id = ?""", (tid,)).fetchone()
    if c:
        print(f"\n  confidence: {c[0]} fields, mean {c[1]}, {c[2]} low, "
              f"{c[3]} conflicting with the portal")
        if c[4]:
            print(f"    {c[4][:300]}")
    d.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-open", action="store_true", help="do not open the reports")
    ap.add_argument("--search", metavar="QUERY", help="full-text search every page")
    ap.add_argument("--tender", metavar="ID", help="show one tender in full")
    ap.add_argument("--rebuild", action="store_true",
                    help="regenerate fields, search index and reports first")
    ap.add_argument("--dossiers", action="store_true",
                    help="build the per-tender dossiers (drawings rendered inline)")
    ap.add_argument("--reindex", action="store_true",
                    help="with --dossiers, rescan drawings and rebuild the clause "
                         "index instead of reusing the stored ones")
    ap.add_argument("--no-images", action="store_true",
                    help="with --dossiers, skip rendering sheets (text only, fast)")
    ap.add_argument("--force", action="store_true",
                    help="open the reports even if the self-test fails")
    args = ap.parse_args()

    if args.search:
        return run("cpwd_search.py", args.search, "--limit", "8")
    if args.tender:
        return show_tender(args.tender)

    if args.rebuild:
        rule("REBUILD")
        run("cpwd_docs_extract.py", "--all")
        run("cpwd_search.py", "--rebuild")
        run("cpwd_docs_report.py", "--min-cr", "15", "--max-cr", "50",
            "--suffix", "_15_50cr")
        run("cpwd_bid_brief.py", "--min-cr", "15", "--max-cr", "50",
            "--suffix", "_15_50cr")

    # The dossiers depend on two indexes that are expensive and rarely need
    # redoing: the drawing scan re-reads every PDF's geometry (~6 min on 8
    # workers) and the clause index makes two passes over all 253k pages
    # (~5 min). They are kept out of --rebuild for that reason, and rebuilt
    # only when asked or when the index is missing entirely.
    if args.dossiers:
        rule("DRAWING INDEX")
        if args.reindex or not os.path.exists(DRAWINGS):
            run("cpwd_drawings.py")
        else:
            print(f"  using existing {os.path.basename(DRAWINGS)} "
                  f"(--reindex to rescan)")
        rule("SPECIFIC-CLAUSE INDEX")
        if args.reindex or not os.path.exists(SALIENT):
            run("cpwd_salient.py")
        else:
            print(f"  using existing {os.path.basename(SALIENT)} "
                  f"(--reindex to rebuild)")
        rule("DOSSIERS")
        run("cpwd_dossier.py", "--all", *(["--no-images"] if args.no_images else []))

    rule("SELF-TEST")
    ok = run("cpwd_selftest.py", check=False) == 0

    rule("WHAT IS IN THERE")
    headline()

    if args.no_open:
        return 0 if ok else 1
    if not ok and not args.force:
        print("\nself-test failed -- not opening the reports. "
              "Fix it, or pass --force to look anyway.")
        return 1

    rule("REPORTS")
    for name in REPORTS:
        path = os.path.join(OUT, name)
        if not os.path.exists(path):
            print(f"  missing: {name}  (run with --rebuild)")
            continue
        print(f"  opening {name}  ({os.path.getsize(path)/1e6:.1f} MB)")
        os.startfile(path) if hasattr(os, "startfile") else \
            subprocess.run(["xdg-open", path], check=False)
    print("\n  hover any value in the dossiers to see the page it was read from.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
