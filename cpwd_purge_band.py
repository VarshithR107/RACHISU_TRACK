"""
Enforce the ₹15-50 Cr scope: delete every harvested document, page, table and
field belonging to a tender outside the band.

The metadata database (`cpwd_tenders.db`, all 262,550 rows) is left untouched --
it is the index used to decide what is in band, and it is small. What gets
purged is the expensive document data in `cpwd_documents.db`.

  python cpwd_purge_band.py --dry-run     # show what would go
  python cpwd_purge_band.py               # do it, then VACUUM to reclaim space
"""

from __future__ import annotations

import argparse
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
META_DB = os.path.join(OUT, "cpwd_tenders.db")

from cpwd_docs_fetch import BAND_MIN_CR, BAND_MAX_CR


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--min-cr", type=float, default=BAND_MIN_CR)
    ap.add_argument("--max-cr", type=float, default=BAND_MAX_CR)
    args = ap.parse_args()

    lo, hi = args.min_cr * 1e7, args.max_cr * 1e7
    con = sqlite3.connect(DOCS_DB, timeout=60)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("ATTACH DATABASE ? AS meta", (META_DB,))

    # in-band tender ids, per the portal's own estimated cost
    con.execute("CREATE TEMP TABLE in_band AS "
                "SELECT DISTINCT tender_id FROM meta.tenders "
                "WHERE est_cost >= ? AND est_cost <= ?", (lo, hi))
    n_band = con.execute("SELECT count(*) FROM in_band").fetchone()[0]

    out = con.execute("""SELECT count(DISTINCT tender_id) FROM progress
                          WHERE tender_id NOT IN (SELECT tender_id FROM in_band)"""
                      ).fetchone()[0]
    docs = con.execute("""SELECT count(*) FROM documents
                           WHERE tender_id NOT IN (SELECT tender_id FROM in_band)"""
                       ).fetchone()[0]
    pages = con.execute("""SELECT count(*) FROM doc_pages WHERE doc_uid IN
                            (SELECT doc_uid FROM documents WHERE tender_id NOT IN
                              (SELECT tender_id FROM in_band))""").fetchone()[0]
    bytes_z = con.execute("""SELECT coalesce(sum(length(text_z)),0) FROM doc_pages
                              WHERE doc_uid IN (SELECT doc_uid FROM documents
                               WHERE tender_id NOT IN (SELECT tender_id FROM in_band))"""
                          ).fetchone()[0]

    before = os.path.getsize(DOCS_DB)
    print(f"band                : ₹{args.min_cr:g}-{args.max_cr:g} Cr "
          f"({n_band:,} tenders in the metadata index)")
    print(f"out-of-band harvested: {out:,} tenders, {docs:,} documents, "
          f"{pages:,} pages, {bytes_z/1e6:.1f} MB of stored text")
    if args.dry_run:
        print("\n--dry-run: nothing deleted")
        return
    if not out:
        print("nothing to purge")
        return

    cur = con.cursor()
    cur.execute("""CREATE TEMP TABLE kill_docs AS SELECT doc_uid FROM documents
                    WHERE tender_id NOT IN (SELECT tender_id FROM in_band)""")
    for sql in [
            "DELETE FROM doc_pages  WHERE doc_uid IN (SELECT doc_uid FROM kill_docs)",
            "DELETE FROM doc_tables WHERE doc_uid IN (SELECT doc_uid FROM kill_docs)",
            "DELETE FROM documents  WHERE doc_uid IN (SELECT doc_uid FROM kill_docs)",
            "DELETE FROM tender_fields     WHERE tender_id NOT IN (SELECT tender_id FROM in_band)",
            "DELETE FROM tender_detail     WHERE tender_id NOT IN (SELECT tender_id FROM in_band)",
            "DELETE FROM tender_confidence WHERE tender_id NOT IN (SELECT tender_id FROM in_band)",
            "DELETE FROM progress          WHERE tender_id NOT IN (SELECT tender_id FROM in_band)"]:
        cur.execute(sql)
        print(f"  {cur.rowcount:>7,} rows  <- {sql.split(' WHERE')[0][12:]}")
    # the FTS index, if built, must lose those pages too
    try:
        cur.execute("DELETE FROM page_fts WHERE tender_id NOT IN (SELECT tender_id FROM in_band)")
        cur.execute("""DELETE FROM fts_indexed WHERE doc_uid NOT IN
                        (SELECT doc_uid FROM documents)""")
        print("  cleaned FTS index")
    except sqlite3.OperationalError:
        pass  # no FTS index yet
    con.commit()
    con.execute("DETACH DATABASE meta")
    print("reclaiming space (VACUUM)...")
    con.execute("VACUUM")
    con.close()
    after = os.path.getsize(DOCS_DB)
    print(f"database: {before/1e6:.1f} MB -> {after/1e6:.1f} MB "
          f"(freed {(before-after)/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
