"""
Re-run field extraction over document text already stored in cpwd_documents.db.

Because the fetcher stores the full text of every page, the structured-field
extraction can be improved and re-applied at any time without re-downloading a
single document.

  python cpwd_docs_extract.py             # extract for tenders not yet extracted
  python cpwd_docs_extract.py --all       # re-extract everything
  python cpwd_docs_extract.py --sample 5  # print what was found, don't write
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import zlib
from datetime import datetime

from cpwd_field_extract import extract, extract_scored, FIELD_ORDER, _norm
from cpwd_provenance import locate
from cpwd_confidence import summarise as summarise_confidence

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_DB = os.path.join(ROOT, "cpwd_output", "cpwd_documents.db")
META_DB = os.path.join(ROOT, "cpwd_output", "cpwd_tenders.db")


def tender_tables(con, tender_id):
    """(page_no, table_no, rows) for extraction, plus (doc_uid, page_no, rows)
    for provenance -- the same rows, read once."""
    rows = con.execute("""
        SELECT t.doc_uid, t.page_no, t.table_no, t.rows_json
          FROM doc_tables t JOIN documents d ON d.doc_uid = t.doc_uid
         WHERE d.tender_id = ? ORDER BY t.doc_uid, t.page_no, t.table_no""",
                       (tender_id,)).fetchall()
    out, located = [], []
    for uid, pno, tno, js in rows:
        try:
            parsed = json.loads(js)
        except Exception:
            continue
        out.append((pno, tno, parsed))
        located.append((uid, pno, parsed))
    return out, located


def tender_text(con, tender_id):
    """(all_page_texts, ocr_only_texts, mean_ocr_confidence, located_pages).

    OCR pages are kept separable because provenance scoring needs to know which
    values only appear once OCR text is included -- those are the weakest.

    `located_pages` is the same text tagged with (doc_uid, page_no) and
    whitespace-normalised, so cpwd_provenance can say which page each value came
    off without decompressing all 253k pages a second time.
    """
    rows = con.execute(
        """SELECT p.doc_uid, p.page_no, p.text_z, p.is_ocr, p.ocr_conf
             FROM doc_pages p JOIN documents d ON d.doc_uid = p.doc_uid
            WHERE d.tender_id = ?
            ORDER BY p.doc_uid, p.page_no""", (tender_id,)).fetchall()
    parts, ocr_parts, confs, located = [], [], [], []
    for uid, pno, tz, is_ocr, oconf in rows:
        try:
            t = zlib.decompress(tz).decode("utf-8", "replace")
        except Exception:
            continue
        parts.append(t)
        located.append((uid, pno, _norm(t)))
        if is_ocr:
            ocr_parts.append(t)
            if oconf is not None:
                confs.append(float(oconf))
    mean_conf = round(sum(confs) / len(confs), 4) if confs else None
    return parts, ocr_parts, mean_conf, located


def meta_rows(meta_db):
    """{tender_id: {est_cost, emd}} -- the portal's own published figures, which
    are what the confidence cross-check verifies extracted values against."""
    if not os.path.exists(meta_db):
        print(f"WARNING: {meta_db} not found -- scoring without the portal "
              f"cross-check, so nothing can be verified against it")
        return {}
    m = sqlite3.connect(f"file:{meta_db}?mode=ro", uri=True)
    out = {str(t): {"est_cost": ec, "emd": em} for t, ec, em in m.execute(
        "SELECT tender_id, est_cost, emd FROM tenders WHERE list_type='opened'")}
    m.close()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--sample", type=int, default=0)
    args = ap.parse_args()

    con = sqlite3.connect(DOCS_DB, timeout=60)
    con.execute("PRAGMA journal_mode=WAL")
    if args.all:
        ids = [r[0] for r in con.execute(
            "SELECT DISTINCT tender_id FROM documents WHERE extract_ok=1")]
    else:
        ids = [r[0] for r in con.execute(
            """SELECT DISTINCT d.tender_id FROM documents d
                WHERE d.extract_ok=1
                  AND NOT EXISTS (SELECT 1 FROM tender_fields f
                                   WHERE f.tender_id = d.tender_id)""")]
    if args.sample:
        ids = ids[:args.sample]
    print(f"{len(ids)} tenders to extract")

    metas = meta_rows(META_DB)
    hits = {}
    for n, tid in enumerate(ids, 1):
        parts, ocr_parts, mean_conf, located_pages = tender_text(con, tid)
        if not parts:
            continue
        tables, located_tables = tender_tables(con, tid)
        # score as we extract -- writing values without their scores would
        # destroy the confidence data the fetcher stored
        scored = extract_scored(parts, ocr_parts, tables,
                                meta_row=metas.get(str(tid)), ocr_conf=mean_conf)
        fields = {k: d["value"] for k, d in scored.items()}
        for k in fields:
            hits[k] = hits.get(k, 0) + 1
        if args.sample:
            print(f"\n--- tender {tid}  ({sum(len(p) for p in parts):,} chars)")
            for k in FIELD_ORDER + [k for k in fields if k not in FIELD_ORDER]:
                if k in scored:
                    d = scored[k]
                    print(f"    {k:<26} {str(d['value'])[:44]:<46} "
                          f"{d['band']:<7} {d['score']}  {d['source']}")
            continue
        # Provenance is resolved here rather than in a separate backfill pass.
        # Writing NULL and fixing it up afterwards is what let the columns sit
        # empty for the whole corpus: any re-extraction silently wiped them
        # again. Same lesson as extract_scored() -- if it is not written on the
        # path that writes the row, it drifts back out.
        con.execute("DELETE FROM tender_fields WHERE tender_id=?", (tid,))
        rows_out = []
        for k, d in scored.items():
            uid, pno, _how = locate(k, d["value"], located_pages, located_tables)
            rows_out.append((tid, k, str(d["value"]), d["source"], d["score"],
                             d["band"], "; ".join(d["reasons"]), uid, pno))
        con.executemany(
            """INSERT OR REPLACE INTO tender_fields
               (tender_id,field,value,source,score,conf_band,reasons,doc_uid,page_no)
               VALUES (?,?,?,?,?,?,?,?,?)""", rows_out)
        roll = summarise_confidence(scored)
        con.execute(
            """INSERT OR REPLACE INTO tender_confidence
               (tender_id,n_fields,mean_score,n_low,n_conflict,low_fields,
                conflicts,n_ocr_pages,mean_ocr_conf,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (tid, roll["n_fields"], roll["mean_score"], roll["n_low"],
             roll["n_conflict"], roll["low_fields"], roll["conflicts"],
             len(ocr_parts), mean_conf,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        if n % 200 == 0:
            con.commit()
            print(f"  {n}/{len(ids)} extracted", flush=True)
    con.commit()

    if ids:
        print("\nfield hit-rate:")
        for k in FIELD_ORDER + [k for k in hits if k not in FIELD_ORDER]:
            if k in hits:
                print(f"  {k:<26} {hits[k]:>6} / {len(ids)}  ({hits[k]/len(ids)*100:.0f}%)")
    con.close()


if __name__ == "__main__":
    main()
