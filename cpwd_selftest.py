"""
Does the corpus hold together, and is what it extracted actually right?

Three different questions, kept apart on purpose because they carry very
different weight as evidence:

  A. COMPLETENESS -- invariants over the database. Cheap, exhaustive, and the
     only section that can fail on "data emptiness": a document that stores no
     text, a tender with no fields, a search index that disagrees with the pages
     table. These are pass/fail.

  B. ACCURACY vs an INDEPENDENT SOURCE -- the portal publishes an estimated cost
     and an EMD for every tender, and it does not come from the PDF. So for
     those two fields, and only those two, there is real ground truth to check
     the extraction against. Everything else in the corpus is self-reported by
     the documents and cannot be verified this way; this section says so rather
     than implying broader coverage than it has.

  C. REGRESSION -- a frozen snapshot of what extraction currently produces for a
     fixed set of tenders. This proves nothing about correctness. It catches the
     thing that actually goes wrong in practice: a pattern edit that silently
     changes 400 other values. Re-baseline deliberately with --update-fixture,
     never to make a failure go away.

  python cpwd_selftest.py                     # A and B, plus C if a fixture exists
  python cpwd_selftest.py --update-fixture    # re-freeze section C
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
META_DB = os.path.join(OUT, "cpwd_tenders.db")
FIXTURE = os.path.join(ROOT, "cpwd_fixture.json")

BAND_MIN_CR, BAND_MAX_CR = 15.0, 50.0
FIXTURE_SIZE = 30
# The portal rounds and the NIT occasionally states a figure inclusive of items
# the portal excludes; anything inside this is agreement, not a finding.
TOLERANCE = 0.01

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


class Report:
    def __init__(self):
        self.rows = []
        self.failed = 0

    def check(self, name, ok, detail=""):
        self.rows.append((bool(ok), name, detail))
        if not ok:
            self.failed += 1

    def note(self, name, detail):
        self.rows.append((None, name, detail))

    def show(self, title):
        print(f"\n{title}")
        print("-" * len(title))
        for ok, name, detail in self.rows:
            mark = "  ok  " if ok else ("FAIL  " if ok is False else "  --  ")
            print(f"{mark}{name:<46} {detail}")
        self.rows = []


# ------------------------------------------------------------ A. completeness
def section_a(con, rep):
    def one(sql, args=()):
        return con.execute(sql, args).fetchone()[0]

    tenders = one("SELECT COUNT(*) FROM tender_detail")
    rep.check("tenders harvested", tenders > 0, f"{tenders:,}")

    bad = one("SELECT COUNT(*) FROM documents WHERE extract_ok = 0")
    rep.check("every document parsed", bad == 0,
              f"{bad} unreadable" if bad else f"{one('SELECT COUNT(*) FROM documents'):,} documents")

    # "Holds no text" and "is broken" are different things, and collapsing them
    # would either hide real gaps or cry wolf over documents that are working
    # exactly as intended. Three legitimate reasons to hold no characters:
    #   - an archive whose contents were unpacked into their own documents
    #   - a drawing sheet, which carries geometry and a title block, not prose
    #   - a scan whose pages are recorded but not yet OCR'd
    # Anything else is an unexplained blank, and that is the real failure.
    # The assertion that matters is not "nothing is empty" -- an archive whose
    # members were unpacked into their own documents, and an architectural
    # perspective render that carries no words, are both legitimately empty. It
    # is that nothing is empty *without saying why*. A blank with no recorded
    # reason is indistinguishable from a silent failure, and that is the thing
    # to fail on.
    empty_docs = one("SELECT COUNT(*) FROM documents WHERE COALESCE(n_chars,0) = 0")
    unexplained = one("""SELECT COUNT(*) FROM documents
                          WHERE COALESCE(n_chars,0) = 0
                            AND COALESCE(error,'') = ''""")
    rep.check("every empty document records why it is empty", unexplained == 0,
              f"{unexplained} blank with no reason recorded" if unexplained
              else f"{empty_docs} hold no text, all accounted for")
    for reason, n in con.execute(
            """SELECT CASE
                        WHEN error LIKE 'archive:%'            THEN 'archive unpacked into child documents'
                        WHEN error LIKE 'no text layer:%'      THEN 'no text layer (render / vector / blank)'
                        WHEN error LIKE 'not retained locally:%' THEN 'bytes not retained locally'
                        ELSE substr(error, 1, 48) END AS why, COUNT(*)
                 FROM documents WHERE COALESCE(n_chars,0) = 0
                GROUP BY why ORDER BY COUNT(*) DESC"""):
        rep.note(f"    {reason}", f"{n}")

    empty_tenders = one("""SELECT COUNT(*) FROM tender_detail t WHERE COALESCE(
        (SELECT SUM(n_chars) FROM documents d WHERE d.tender_id = t.tender_id),0) = 0""")
    rep.check("no tender holds zero characters", empty_tenders == 0,
              f"{empty_tenders} empty" if empty_tenders else "")

    nofields = one("""SELECT COUNT(*) FROM tender_detail t WHERE NOT EXISTS
        (SELECT 1 FROM tender_fields f WHERE f.tender_id = t.tender_id)""")
    rep.check("every tender yielded fields", nofields == 0,
              f"{nofields} with none" if nofields else
              f"{one('SELECT COUNT(*) FROM tender_fields'):,} values")

    noconf = one("""SELECT COUNT(*) FROM tender_detail t WHERE NOT EXISTS
        (SELECT 1 FROM tender_confidence c WHERE c.tender_id = t.tender_id)""")
    rep.check("every tender has a confidence roll-up", noconf == 0,
              f"{noconf} missing" if noconf else "")

    nullscore = one("SELECT COUNT(*) FROM tender_fields WHERE score IS NULL")
    rep.check("every field value is scored", nullscore == 0,
              f"{nullscore} unscored" if nullscore else "")

    pages = one("SELECT COUNT(*) FROM doc_pages")
    try:
        fts = one("SELECT COUNT(*) FROM page_fts")
        rep.check("search index covers every page", fts == pages,
                  f"{fts:,} indexed of {pages:,}")
    except sqlite3.OperationalError:
        rep.check("search index covers every page", False, "page_fts missing")

    # provenance: derived values legitimately have no page, so measure the rest
    located = one("SELECT COUNT(*) FROM tender_fields WHERE doc_uid IS NOT NULL")
    total = one("SELECT COUNT(*) FROM tender_fields")
    pct = 100.0 * located / total if total else 0
    rep.check("field values traceable to a page", pct >= 85.0,
              f"{located:,}/{total:,} = {pct:.1f}%")

    for label, db in (("documents", DOCS_DB), ("metadata", META_DB)):
        if not os.path.exists(db):
            rep.check(f"{label} DB integrity", False, "missing")
            continue
        c2 = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        v = c2.execute("PRAGMA integrity_check").fetchone()[0]
        c2.close()
        rep.check(f"{label} DB integrity", v == "ok", v)


# --------------------------------------------- B. accuracy vs the portal figures
def portal_figures():
    if not os.path.exists(META_DB):
        return {}
    m = sqlite3.connect(f"file:{META_DB}?mode=ro", uri=True)
    out = {str(t): (ec, em) for t, ec, em in m.execute(
        "SELECT tender_id, est_cost, emd FROM tenders WHERE list_type = 'opened'")}
    m.close()
    return out


def section_b(con, rep):
    portal = portal_figures()
    if not portal:
        rep.note("portal cross-check", "metadata DB unavailable")
        return

    for field, idx, label in (("estimated_cost_num", 0, "estimated cost"),
                              ("earnest_money_num", 1, "earnest money")):
        rows = con.execute(
            "SELECT tender_id, value FROM tender_fields WHERE field = ?",
            (field,)).fetchall()
        agree = disagree = nocompare = 0
        worst = []
        for tid, val in rows:
            truth = portal.get(str(tid), (None, None))[idx]
            try:
                got = float(val)
            except (TypeError, ValueError):
                continue
            if not truth:
                nocompare += 1
                continue
            rel = abs(got - float(truth)) / float(truth)
            if rel <= TOLERANCE:
                agree += 1
            else:
                disagree += 1
                worst.append((rel, tid, got, float(truth)))
        checked = agree + disagree
        pct = 100.0 * agree / checked if checked else 0.0
        rep.note(f"{label}: agrees with portal",
                 f"{agree:,}/{checked:,} = {pct:.1f}%  "
                 f"({disagree} differ, {nocompare} not published)")
        worst.sort(reverse=True)
        for rel, tid, got, truth in worst[:3]:
            rep.note(f"    largest gap  tender {tid}",
                     f"NIT {got:,.0f} vs portal {truth:,.0f}  ({rel*100:.0f}% apart)")

    # A disagreement is only useful if the scorer noticed it.
    flagged = con.execute(
        """SELECT COUNT(*) FROM tender_fields
            WHERE field IN ('estimated_cost_num','earnest_money_num')
              AND conf_band = 'low'""").fetchone()[0]
    rep.note("cross-check disagreements banded low", f"{flagged:,} values")


# ------------------------------------------------------------- C. regression
def snapshot(con, ids):
    out = {}
    for tid in ids:
        out[tid] = {f: v for f, v in con.execute(
            "SELECT field, value FROM tender_fields WHERE tender_id = ? ORDER BY field",
            (tid,))}
    return out


def fixture_ids(con):
    """A stable, spread-out sample: every Nth tender by id, so it is not the
    top of the cost band (which is what --limit alone would have given) and does
    not move when new tenders arrive."""
    ids = [r[0] for r in con.execute(
        "SELECT DISTINCT tender_id FROM tender_fields ORDER BY tender_id")]
    if len(ids) <= FIXTURE_SIZE:
        return ids
    step = len(ids) / FIXTURE_SIZE
    return [ids[int(i * step)] for i in range(FIXTURE_SIZE)]


def section_c(con, rep, update):
    ids = fixture_ids(con)
    now = snapshot(con, ids)
    if update or not os.path.exists(FIXTURE):
        with open(FIXTURE, "w", encoding="utf-8") as fh:
            json.dump({"tenders": now}, fh, indent=1, ensure_ascii=False,
                      sort_keys=True)
        n = sum(len(v) for v in now.values())
        rep.note("fixture written", f"{len(ids)} tenders, {n:,} values -> "
                 f"{os.path.basename(FIXTURE)}")
        return

    with open(FIXTURE, encoding="utf-8") as fh:
        old = json.load(fh)["tenders"]

    changed, added, removed = [], 0, 0
    for tid in set(old) | set(now):
        o, n = old.get(tid, {}), now.get(tid, {})
        for f in set(o) | set(n):
            if f not in o:
                added += 1
            elif f not in n:
                removed += 1
            elif str(o[f]) != str(n[f]):
                changed.append((tid, f, o[f], n[f]))
    rep.check("extraction matches the frozen fixture",
              not changed and not removed,
              f"{len(changed)} changed, {removed} lost, {added} new"
              if (changed or removed or added) else
              f"{sum(len(v) for v in now.values()):,} values identical")
    for tid, f, o, n in changed[:5]:
        rep.note(f"    {tid} {f}", f"{str(o)[:30]!r} -> {str(n)[:30]!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update-fixture", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{DOCS_DB}?mode=ro", uri=True, timeout=60)

    rep = Report()
    section_a(con, rep)
    rep.show("A. COMPLETENESS  (pass/fail invariants)")

    section_b(con, rep)
    rep.show("B. ACCURACY vs the portal's own published figures  "
             "(the only independent source)")

    section_c(con, rep, args.update_fixture)
    rep.show(f"C. REGRESSION  ({FIXTURE_SIZE} tenders frozen in "
             f"{os.path.basename(FIXTURE)})")

    print()
    if rep.failed:
        print(f"{rep.failed} check(s) FAILED")
    else:
        print("all checks passed")
    con.close()
    return 1 if rep.failed else 0


if __name__ == "__main__":
    sys.exit(main())
