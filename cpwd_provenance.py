"""
Answer "which page did this figure come from?" for every extracted field.

`tender_fields.doc_uid` and `tender_fields.page_no` have existed since the first
schema and were written NULL for all 22,371 values, because extraction runs over
one concatenated string per tender -- the regexes never knew where they were.

Threading positions through ~50 regexes would be invasive and easy to get
subtly wrong. Attribution is instead established *after* extraction, by asking
where each value can be found, in the same precedence order extraction itself
uses:

  1. table   -- the value sits in a recovered table cell. doc_tables already
                carries doc_uid and page_no, so this is exact, and it is tried
                first because a table hit beats a regex hit during extraction.
  2. pattern -- the field's own compiled regex is re-run against each page in
                document order and the first page whose match yields the stored
                value wins. Same patterns, same first-match-wins rule, so the
                page it names is genuinely the one extraction read.
  3. literal -- the value appears verbatim on a page. Only used for values
                distinctive enough that a coincidental match is implausible
                (>= 8 characters and not a bare number), because "5" or "Yes"
                occurs on hundreds of pages and naming one of them would be a
                fabricated citation rather than a provenance record.

Derived values inherit: estimated_cost_num is computed from estimated_cost, so
it is attributed to whatever page estimated_cost was found on. Values that are
computed from other fields rather than read off a page (emd_pct_of_cost) have no
page and are left NULL -- honestly unattributable, not missing.

  python cpwd_provenance.py --backfill        # fill in the whole table
  python cpwd_provenance.py --sample 5        # show what it finds, write nothing
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import zlib

from cpwd_field_extract import _COMPILED, _norm, NUMERIC, _TABLE_LABELS

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_DB = os.path.join(ROOT, "cpwd_output", "cpwd_documents.db")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Fields computed from other fields rather than read off a page. Naming a page
# for these would be a lie, so they are recorded as unattributable.
DERIVED = {"emd_pct_of_cost", "emd_ratio_suspect", "milestone_count",
           "completion_days", "eligible_classes"}

# Patterns grouped by field, preserving the order in PATTERNS (first match wins).
BY_FIELD: dict[str, list] = {}
for _k, _rx in _COMPILED:
    BY_FIELD.setdefault(_k, []).append(_rx)

MIN_LITERAL = 8          # below this a verbatim match is not evidence of origin


def _cmp(a, b) -> bool:
    """Loose equality: the stored value may have been whitespace-normalised,
    stripped of a trailing full stop, or turned into a float."""
    if a is None or b is None:
        return False
    sa, sb = str(a).strip(), str(b).strip()
    if sa == sb:
        return True
    na = re.sub(r"\s+", " ", sa).strip(" .,:;-").lower()
    nb = re.sub(r"\s+", " ", sb).strip(" .,:;-").lower()
    if na == nb:
        return True
    # numeric forms: "4,53,64,941" vs 453649410.0 vs "45364941.00"
    da = re.sub(r"[^0-9.]", "", sa)
    db = re.sub(r"[^0-9.]", "", sb)
    if da and db:
        try:
            return abs(float(da) - float(db)) < 0.01
        except ValueError:
            pass
    return False


def tender_pages(con, tender_id):
    """[(doc_uid, page_no, normalised_text)] in the same order extraction read them."""
    out = []
    for uid, pno, tz in con.execute(
            """SELECT p.doc_uid, p.page_no, p.text_z
                 FROM doc_pages p JOIN documents d ON d.doc_uid = p.doc_uid
                WHERE d.tender_id = ?
                ORDER BY p.doc_uid, p.page_no""", (tender_id,)):
        try:
            out.append((uid, pno, _norm(zlib.decompress(tz).decode("utf-8", "replace"))))
        except Exception:
            continue
    return out


def tender_tables(con, tender_id):
    """[(doc_uid, page_no, rows)] -- doc_tables already knows where it came from."""
    out = []
    for uid, pno, js in con.execute(
            """SELECT t.doc_uid, t.page_no, t.rows_json
                 FROM doc_tables t JOIN documents d ON d.doc_uid = t.doc_uid
                WHERE d.tender_id = ?
                ORDER BY t.doc_uid, t.page_no, t.table_no""", (tender_id,)):
        try:
            out.append((uid, pno, json.loads(js)))
        except Exception:
            continue
    return out


def _from_tables(field, value, tables):
    """Locate a value in a recovered table cell, using the same label map that
    put it there. Returns (doc_uid, page_no, 'table') or None."""
    for uid, pno, rows in tables:
        for row in rows:
            if not row:
                continue
            head = " ".join(str(c) for c in row[:2] if c)
            if not any(rx.search(head) for rx, f in _TABLE_LABELS
                       if f == field or f == field + "_text"):
                continue
            for cell in reversed(row):
                if cell and _cmp(cell, value):
                    return uid, pno, "table"
    return None


def _from_patterns(field, value, pages):
    """Re-run the field's own regexes page by page; first page that reproduces
    the stored value is the page extraction read it from."""
    rxs = BY_FIELD.get(field)
    if not rxs:
        return None
    for uid, pno, text in pages:
        for rx in rxs:
            for m in rx.finditer(text):
                try:
                    got = m.group(1)
                except IndexError:
                    got = m.group(0)
                if _cmp(got, value):
                    return uid, pno, "pattern"
    return None


def _from_literal(field, value, pages):
    """Last resort: the value appears verbatim, and is distinctive enough that
    finding it somewhere is actually evidence."""
    s = re.sub(r"\s+", " ", str(value)).strip()
    if len(s) < MIN_LITERAL or re.fullmatch(r"[\d.,%]+", s):
        return None
    needle = s.lower()
    for uid, pno, text in pages:
        if needle in text.lower():
            return uid, pno, "literal"
    return None


def locate(field, value, pages, tables):
    """(doc_uid, page_no, how) for one field value, or (None, None, reason)."""
    if field in DERIVED:
        return None, None, "derived"
    base = field
    for src, num in NUMERIC.items():          # estimated_cost_num -> estimated_cost
        if field == num:
            base = src
            break
    hit = (_from_tables(base, value, tables)
           or _from_patterns(base, value, pages)
           or _from_literal(base, value, pages))
    if hit:
        return hit
    return None, None, "unlocated"


def backfill(con, ids, write=True, verbose=False):
    stats = {"table": 0, "pattern": 0, "literal": 0,
             "derived": 0, "unlocated": 0}
    for n, tid in enumerate(ids, 1):
        rows = con.execute(
            "SELECT field, value FROM tender_fields WHERE tender_id = ?",
            (tid,)).fetchall()
        if not rows:
            continue
        pages = tender_pages(con, tid)
        tables = tender_tables(con, tid)
        ups = []
        for field, value in rows:
            uid, pno, how = locate(field, value, pages, tables)
            stats[how] = stats.get(how, 0) + 1
            ups.append((uid, pno, tid, field))
            if verbose:
                where = f"doc {uid} p{pno}" if uid else "-"
                print(f"    {field:26s} {str(value)[:34]:34s} {how:9s} {where}")
        if write:
            con.executemany(
                "UPDATE tender_fields SET doc_uid = ?, page_no = ? "
                " WHERE tender_id = ? AND field = ?", ups)
            con.commit()
        if n % 50 == 0:
            print(f"  {n}/{len(ids)} tenders", flush=True)
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--only")
    args = ap.parse_args()

    con = sqlite3.connect(DOCS_DB, timeout=180)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=180000")

    if args.only:
        ids = [args.only]
    else:
        ids = [r[0] for r in con.execute(
            "SELECT DISTINCT tender_id FROM tender_fields ORDER BY tender_id")]
    if args.sample:
        ids = ids[:args.sample]
    print(f"{len(ids)} tenders")

    stats = backfill(con, ids, write=args.backfill or bool(args.only),
                     verbose=bool(args.sample or args.only))
    total = sum(stats.values()) or 1
    print("\nprovenance resolved:")
    for k in ("table", "pattern", "literal", "derived", "unlocated"):
        print(f"  {k:10s} {stats.get(k,0):6,d}  {100*stats.get(k,0)/total:5.1f}%")
    located = stats.get("table", 0) + stats.get("pattern", 0) + stats.get("literal", 0)
    print(f"  {'LOCATED':10s} {located:6,d}  {100*located/total:5.1f}%")
    con.close()


if __name__ == "__main__":
    main()
