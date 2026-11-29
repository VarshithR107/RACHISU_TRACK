"""
Full-text search across every line of every harvested tender document.

The page text lives zlib-compressed in `doc_pages`, which SQLite cannot search
directly, so this maintains an FTS5 index over the decompressed text. The index
is built incrementally -- re-running only adds documents harvested since last
time -- and can be rebuilt from the stored text at any point.

  python cpwd_search.py --build                     # build/refresh the index
  python cpwd_search.py "price escalation"          # search it
  python cpwd_search.py "escalation NEAR/5 clause"  # FTS5 syntax works
  python cpwd_search.py "mobilisation advance" --limit 30 --context 240
  python cpwd_search.py --stats
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import zlib

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_DB = os.path.join(ROOT, "cpwd_output", "cpwd_documents.db")

# Tender text is full of the rupee sign, which the Windows console's cp1252
# codepage cannot encode -- printing a single hit raised UnicodeEncodeError and
# killed the search. Force UTF-8 out and degrade rather than crash.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def connect():
    con = sqlite3.connect(DOCS_DB, timeout=120)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def ensure_schema(con):
    con.executescript("""
        CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
            text,
            tender_id UNINDEXED, doc_uid UNINDEXED,
            page_no UNINDEXED, file_name UNINDEXED,
            tokenize='porter unicode61');
        -- which (doc_uid,page_no) pairs are already indexed, so --build resumes
        CREATE TABLE IF NOT EXISTS fts_indexed(
            doc_uid INTEGER, page_no INTEGER,
            PRIMARY KEY(doc_uid, page_no));
    """)
    con.commit()


def rebuild(con):
    """Drop the index and build it from scratch.

    --build is incremental: it skips any (doc_uid, page_no) already in
    fts_indexed. That is right when pages are only ever added, and wrong the
    moment a page's *text* changes -- an OCR pass rewrites text_z on pages that
    are already indexed, so the index keeps serving the empty pre-OCR version
    and the new text is unsearchable. There is no cheap way to know which pages
    changed after the fact, so re-indexing is a drop and rebuild.
    """
    con.executescript("DROP TABLE IF EXISTS page_fts; DROP TABLE IF EXISTS fts_indexed;")
    con.commit()
    print("index dropped; rebuilding over every page")
    return build(con)


def build(con, batch=2000):
    ensure_schema(con)
    todo = con.execute("""
        SELECT p.doc_uid, p.page_no, p.text_z, d.tender_id, d.file_name
          FROM doc_pages p
          JOIN documents d ON d.doc_uid = p.doc_uid
         WHERE NOT EXISTS (SELECT 1 FROM fts_indexed f
                            WHERE f.doc_uid = p.doc_uid AND f.page_no = p.page_no)
    """)
    n = 0
    rows, marks = [], []
    for doc_uid, page_no, tz, tender_id, file_name in todo:
        try:
            text = zlib.decompress(tz).decode("utf-8", "replace")
        except Exception:
            continue
        rows.append((text, tender_id, doc_uid, page_no, file_name))
        marks.append((doc_uid, page_no))
        if len(rows) >= batch:
            n += _flush(con, rows, marks)
            rows, marks = [], []
            print(f"  indexed {n:,} pages", flush=True)
    n += _flush(con, rows, marks)
    print(f"index up to date: {n:,} new pages")
    return n


def _flush(con, rows, marks):
    if not rows:
        return 0
    con.executemany(
        "INSERT INTO page_fts(text,tender_id,doc_uid,page_no,file_name) VALUES (?,?,?,?,?)",
        rows)
    con.executemany("INSERT OR IGNORE INTO fts_indexed(doc_uid,page_no) VALUES (?,?)", marks)
    con.commit()
    return len(rows)


def stats(con):
    ensure_schema(con)
    idx = con.execute("SELECT count(*) FROM fts_indexed").fetchone()[0]
    tot = con.execute("SELECT count(*) FROM doc_pages").fetchone()[0]
    ten = con.execute("SELECT count(DISTINCT tender_id) FROM documents").fetchone()[0]
    print(f"pages indexed : {idx:,} of {tot:,}")
    print(f"tenders       : {ten:,}")
    if idx < tot:
        print(f"  -> {tot-idx:,} pages not yet indexed; run --build")


def search(con, query, limit, context):
    ensure_schema(con)
    if not con.execute("SELECT count(*) FROM fts_indexed").fetchone()[0]:
        print("index is empty -- run: python cpwd_search.py --build")
        return
    try:
        rows = con.execute(f"""
            SELECT f.tender_id, f.file_name, f.page_no,
                   snippet(page_fts, 0, '>>>', '<<<', ' … ', 24) AS snip,
                   bm25(page_fts) AS score
              FROM page_fts f
             WHERE page_fts MATCH ?
             ORDER BY score
             LIMIT ?""", (query, limit)).fetchall()
    except sqlite3.OperationalError as e:
        print(f"bad FTS query: {e}")
        return

    if not rows:
        print("no matches")
        return

    hits = con.execute("SELECT count(*) FROM page_fts WHERE page_fts MATCH ?",
                       (query,)).fetchone()[0]
    tids = {r[0] for r in rows}
    print(f"{hits:,} matching pages across {len(tids)} tenders (showing {len(rows)})\n")

    meta = {}
    for tid in tids:
        r = con.execute("SELECT nit, name_of_work, est_cost_text FROM tender_detail"
                        " WHERE tender_id=?", (tid,)).fetchone()
        meta[tid] = r or ("", "", "")

    for tender_id, file_name, page_no, snip, score in rows:
        nit, work, cost = meta.get(tender_id, ("", "", ""))
        head = f"tender {tender_id}"
        if nit:
            head += f"  NIT {nit}"
        if cost:
            head += f"  {cost}"
        print(head)
        if work:
            print(f"   {work[:110]}")
        print(f"   {file_name} p.{page_no}")
        text = re.sub(r"\s+", " ", snip).strip()
        print(f"   {text[:context]}")
        print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?", help="FTS5 query")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--rebuild", action="store_true",
                    help="drop and rebuild -- required after an OCR pass, which "
                         "rewrites the text of pages that are already indexed")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--context", type=int, default=300)
    args = ap.parse_args()

    if not os.path.exists(DOCS_DB):
        sys.exit(f"no document database at {DOCS_DB}")
    con = connect()
    if args.rebuild:
        rebuild(con)
    elif args.build:
        build(con)
    if args.stats:
        stats(con)
    if args.query:
        search(con, args.query, args.limit, args.context)
    if not (args.build or args.stats or args.query):
        ap.print_help()
    con.close()


if __name__ == "__main__":
    main()
