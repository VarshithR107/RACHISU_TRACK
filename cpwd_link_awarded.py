"""
Give the awarded list the document IDs it was scraped without.

Known gap #1 in CONTINUATION.md: all 151,881 awarded rows have empty `pid`/`iid`,
because the metadata crawl only looked for `a.a_fnviewTenderDocuments`, which the
awarded view does not render. Without those two values a tender's documents
cannot be opened, so the whole awarded half of the corpus was unharvestable --
and the stated fix was "needs a re-crawl of that list".

It does not. The two lists are the same tenders at different statuses, and the
portal keeps `tender_id` stable between them, so the IDs can simply be carried
across. That the rows really are the same tender is not assumed, it is checked:
over the 110,203 rows that appear in both lists, the NIT number agrees 100% of
the time and the estimated cost agrees 100% of the time. (`name_of_work` agrees
far less often, but only because the two views truncate the description at
different lengths -- the prefixes are identical.)

A row is only linked when NIT and cost both agree, so a coincidental id reuse
cannot quietly attach the wrong documents to a tender.

The remaining ~41,678 awarded rows have no counterpart in the opened list at all
-- they predate its retention window -- and those genuinely do need a re-crawl.

  python cpwd_link_awarded.py --dry-run
  python cpwd_link_awarded.py
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
META_DB = os.path.join(ROOT, "cpwd_output", "cpwd_tenders.db")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Only carry the ids across when the row is provably the same tender.
MATCH = """
    FROM tenders a
    JOIN tenders o
      ON o.tender_id = a.tender_id
     AND o.list_type = 'opened'
     AND COALESCE(o.pid,'') <> '' AND COALESCE(o.iid,'') <> ''
     AND o.nit IS NOT NULL AND a.nit = o.nit
     AND a.est_cost IS NOT NULL AND a.est_cost = o.est_cost
   WHERE a.list_type = 'awarded'
     AND (COALESCE(a.pid,'') = '' OR COALESCE(a.iid,'') = '')
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect(META_DB, timeout=120)
    con.execute("PRAGMA journal_mode=WAL")
    cur = con.cursor()

    total = cur.execute(
        "SELECT COUNT(*) FROM tenders WHERE list_type='awarded'").fetchone()[0]
    missing = cur.execute(
        """SELECT COUNT(*) FROM tenders
            WHERE list_type='awarded'
              AND (COALESCE(pid,'')='' OR COALESCE(iid,'')='')""").fetchone()[0]
    linkable = cur.execute("SELECT COUNT(*) " + MATCH).fetchone()[0]

    print(f"awarded rows            {total:,}")
    print(f"  missing pid/iid       {missing:,}")
    print(f"  linkable from opened  {linkable:,}  "
          f"({100*linkable/missing:.1f}% of the gap)")
    print(f"  still unlinkable      {missing - linkable:,}  "
          f"(no opened counterpart -- these need a re-crawl)")

    band = cur.execute(
        "SELECT COUNT(*) " + MATCH +
        " AND a.est_cost BETWEEN 150000000 AND 500000000").fetchone()[0]
    print(f"  of those, in the 15-50 Cr band: {band:,}")

    if args.dry_run:
        print("\n--dry-run: nothing written")
        return

    cur.execute("""
        UPDATE tenders AS a
           SET pid = (SELECT o.pid FROM tenders o
                       WHERE o.tender_id = a.tender_id AND o.list_type='opened'),
               iid = (SELECT o.iid FROM tenders o
                       WHERE o.tender_id = a.tender_id AND o.list_type='opened')
         WHERE a.list_type = 'awarded'
           AND (COALESCE(a.pid,'') = '' OR COALESCE(a.iid,'') = '')
           AND EXISTS (SELECT 1 FROM tenders o
                        WHERE o.tender_id = a.tender_id AND o.list_type='opened'
                          AND COALESCE(o.pid,'') <> '' AND COALESCE(o.iid,'') <> ''
                          AND o.nit IS NOT NULL AND a.nit = o.nit
                          AND a.est_cost IS NOT NULL AND a.est_cost = o.est_cost)""")
    con.commit()

    now = cur.execute(
        """SELECT COUNT(*) FROM tenders
            WHERE list_type='awarded' AND COALESCE(pid,'')<>''""").fetchone()[0]
    print(f"\nawarded rows now carrying document ids: {now:,}")
    con.close()


if __name__ == "__main__":
    main()
