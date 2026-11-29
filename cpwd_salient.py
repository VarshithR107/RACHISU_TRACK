"""What a bidder needs to know about THIS tender that the other 956 do not.

A fixed field list asks the same questions of every tender and goes blank
wherever one is unusual -- which is exactly where a bid is won or lost. This
finds the opposite: the clause that is specific to this work.

Rarity alone does not do it. A BOQ line and an approved-makes list are both rare
across the band (wording varies endlessly) and tell a bidder nothing they cannot
already price from the schedule. So a clause has to be BOTH uncommon AND land in
a topic that changes a bid: site access, cost exclusions, penalties, statutory
clearances, payment, quality regime, safety and labour.

Two traps cost real time here, both recorded in the patterns below:

  * a bare /access/ matched "Access Switch PoE Specifications" and "ACCESS
    CONTROL SYSTEM" -- equipment, not a site constraint;
  * CPWD page furniture prefixes the clause on the same line, in about a dozen
    spellings ("299 Correction = Nil, Addition = Nil ... AE(C)/P AE(E)/P
    Sub-Head: XIII ..."), and the separator is whatever that PDF's text layer
    made of an en-dash. Enumerating the forms does not work; stripping tokens by
    *shape* does.

    python cpwd_salient.py              rebuild cpwd_output/salient.json
    python cpwd_salient.py --tender 56327   print one tender's clauses
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sqlite3
import time
import zlib

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")
SALIENT = os.path.join(OUT, "salient.json")

SENT = re.compile(r"(?<=[.;])\s+(?=[A-Z0-9(])")
WS = re.compile(r"\s+")
DIGITS = re.compile(r"\d+")
NONWORD = re.compile(r"[^a-z0-9 #&/%.-]")

TOPICS = [
    # It has to be access *to a site*: bare /access/ matched network equipment.
    ("Site access & constraints", re.compile(
        r"\b(?:gate|entry|entrance|site\s*access|access\s+to\s+(?:the\s+)?site|access\s*road"
        r"|occupied|running|functioning|campus|premises|working\s+hours?|night|traffic"
        r"|barricad|shifting|existing\s+(?:structure|building|services)|dismantl|demolit"
        r"|tree|encroach|hospital\s+function|academic\s+session)\b", re.I)),
    ("Cost exclusions", re.compile(
        r"\b(?:nothing\s+extra|no\s+extra|at\s+his\s+own\s+cost|at\s+their\s+own\s+cost"
        r"|borne\s+by\s+the\s+contractor|shall\s+not\s+be\s+paid|without\s+any\s+extra)\b", re.I)),
    ("Penalty & recovery", re.compile(
        r"\b(?:penalty|recovered|recovery|risk\s+and\s+cost|liquidated|forfeit|debar"
        r"|blacklist|terminat)\w*\b", re.I)),
    ("Statutory & clearances", re.compile(
        r"\b(?:clearance|no\s+objection|NOC|municipal|pollution|forest|railway|airport"
        r"|statutory|local\s+body|permission\s+from|sanction\s+from|CEA|MSEDCL"
        r"|fire\s+depart)\b", re.I)),
    ("Payment & advances", re.compile(
        r"\b(?:mobili[sz]ation\s+advance|secured\s+advance|running\s+account|part\s+rate"
        r"|retention|escalation|price\s+variation|release\s+of\s+payment)\b", re.I)),
    ("Quality & testing", re.compile(
        r"\b(?:third\s+party|quality\s+assurance|mandatory\s+test|testing\s+of"
        r"|samples?\s+shall|got\s+approved|approved\s+by\s+the\s+engineer)\b", re.I)),
    ("Safety & labour", re.compile(
        r"\b(?:safety|accident|insurance|labour\s+laws?|EPF|ESI|minimum\s+wages"
        r"|child\s+labour|PPE)\b", re.I)),
]
# A clause a bidder prices states an obligation; a heading or a spec line does not.
OBLIG = re.compile(r"\b(?:shall|must|will\s+be\s+allowed|not\s+be\s+permitted|responsible"
                   r"|liable|required\s+to)\b", re.I)

BOQ = re.compile(r"^\s*\(?[\dA-Za-z]{1,4}[.)]?\s*(?:Providing|Supplying|Laying|Fixing"
                 r"|Making|Dismantling|Earth\s?work|Carriage)\b", re.I)
MAKES = re.compile(r"(?:[A-Z][A-Za-z&.\- ]{2,22}\s*/\s*){3,}")
UNITY = re.compile(r"\b(?:Metre|Sqm|Cum|Each|Nos\.?|Kg|RMT)\b.*"
                   r"\b(?:Metre|Sqm|Cum|Each|Nos\.?|Kg|RMT)\b", re.I)
FOOT = re.compile(r"(?:Correction|Deletion|Insertion|Addition|Over\s?writing)"
                  r"\s*[-.:=]*\s*Nil", re.I)
NILRUN = re.compile(r"^\s*(?:(?:Correction|Deletion|Insertion|Addition|Omission"
                    r"|Over\s?writing|Cor|Ins|Omi|Ovw|Del|[CDIOA])"
                    r"\s*\W{0,6}\s*Nil\s*[,.;]?\s*)+", re.I)
# The running header sits in front of the clause on every page of some NITs:
# "NIT/CE(PATNA)/CPWD/2025-26 OFFICE OF CE (PATNA)), CPWD, Patna (BIHAR) Page:E-109".
PAGEHDR = re.compile(r"^\s*NIT\s*/[^.]{0,110}?Page\s*[:.]?\s*[A-Za-z]?\s*-?\s*\d+\s*", re.I)
# Three or more NILs is the correction block itself, whatever abbreviations that
# division happens to use -- never a clause.
NILCOUNT = re.compile(r"\bNIL\b", re.I)
LEADNUM = re.compile(r"^\s*\d{1,4}\s+(?=[A-Z])")
SIGN = re.compile(r"\s*(?:AE\s*\([A-Z]\)(?:/[A-Z])?\s*)+"
                  r"(?:EE\s*\([A-Z]\)(?:/[A-Z])?\s*)*$", re.I)
ALPHA = re.compile(r"[A-Za-z]")


def is_furniture(tok):
    """An initials/page-number token, as opposed to a real word.

    Shape, not a list: furniture is short ("AE", "Nil") or carries digits and
    punctuation with barely any letters ("AE-1", "EE&SM1", "(C/E)", "148"). A
    real all-caps heading word such as DESIGN or LABORATORY is alphabetic and
    long, so it survives -- which is what the enumerated patterns kept eating.
    """
    if not ALPHA.search(tok):
        return True                                   # pure digits or punctuation
    if tok.isalpha():
        # Uppercase only: a bare length test also ate the opening "The".
        return len(tok) <= 3 and (tok.isupper() or tok.lower() == "nil")
    return len(ALPHA.findall(tok)) <= 4               # AE-1, EE&SM1, (C/E)


def strip_furniture(s):
    s = NILRUN.sub("", PAGEHDR.sub("", s))
    s = NILRUN.sub("", s)
    toks = s.split()
    i = 0
    while i < len(toks) and i < 14 and is_furniture(toks[i]):
        i += 1
    return " ".join(toks[i:])


def norm(s):
    """Digits become '#' so the same clause with a different figure counts once."""
    return WS.sub(" ", NONWORD.sub("", DIGITS.sub("#", s.lower()))).strip()


def key(s):
    # A stable digest, not hash(): PYTHONHASHSEED randomises str hashing, which
    # would make the document-frequency counts differ between runs.
    return hashlib.blake2b(norm(s).encode("utf-8"), digest_size=8).digest()


def candidates(text):
    for s in SENT.split(WS.sub(" ", text)):
        s = SIGN.sub("", strip_furniture(LEADNUM.sub("", s.strip()))).strip()
        if not 70 <= len(s) <= 420:
            continue
        if len(NILCOUNT.findall(s)) >= 3:
            continue
        if BOQ.match(s) or MAKES.search(s) or FOOT.search(s) or UNITY.search(s):
            continue
        if not OBLIG.search(s):
            continue
        topics = [n for n, rx in TOPICS if rx.search(s)]
        if topics:
            yield s, topics


def walk(con):
    """Yield (tender_id, [(doc_uid, file_name, page_no, text), ...]) per tender."""
    cur = con.execute(
        "SELECT d.tender_id, p.doc_uid, d.file_name, p.page_no, p.text_z "
        "FROM doc_pages p JOIN documents d ON d.doc_uid = p.doc_uid "
        "WHERE p.text_z IS NOT NULL ORDER BY d.tender_id")
    cur_tid, buf = None, []
    for tid, uid, fn, pno, tz in cur:
        tid = str(tid)
        if cur_tid is not None and tid != cur_tid:
            yield cur_tid, buf
            buf = []
        cur_tid = tid
        try:
            buf.append((uid, fn, pno, zlib.decompress(tz).decode("utf-8", "replace")))
        except Exception:
            pass
    if cur_tid is not None:
        yield cur_tid, buf


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tender", help="print one tender's clauses instead of writing the file")
    ap.add_argument("--rare-pct", type=float, default=5.0,
                    help="a clause counts as specific if it appears in at most this "
                         "percentage of tenders (default 5)")
    ap.add_argument("--per-topic", type=int, default=3)
    ap.add_argument("--max", type=int, default=16)
    a = ap.parse_args()

    con = sqlite3.connect("file:%s?mode=ro" % DOCS_DB, uri=True)
    t0 = time.time()

    # Pass 1: how many tenders each candidate clause appears in. Only candidates
    # are counted, which keeps this to ~35k clauses rather than every sentence.
    df = collections.Counter()
    n = 0
    for tid, pages in walk(con):
        seen = set()
        for _uid, _fn, _pno, text in pages:
            for s, _t in candidates(text):
                seen.add(key(s))
        df.update(seen)
        n += 1
    print("  pass 1: %d tenders, %d candidate clauses, %.0fs"
          % (n, len(df), time.time() - t0), flush=True)

    rare = max(3, int(a.rare_pct / 100.0 * n))
    out = {}
    for tid, pages in walk(con):
        pick = {}
        for uid, fn, pno, text in pages:
            for s, topics in candidates(text):
                k = key(s)
                if df[k] <= rare and k not in pick:
                    pick[k] = {"text": s, "topics": topics, "df": df[k],
                               "doc_uid": uid, "file": fn, "page": pno}
        # Spread across topics rather than letting one topic fill the list.
        by_topic = collections.defaultdict(list)
        for v in sorted(pick.values(), key=lambda x: (x["df"], -len(x["text"]))):
            by_topic[v["topics"][0]].append(v)
        sel = []
        for name, _rx in TOPICS:
            sel.extend(by_topic.get(name, [])[:a.per_topic])
        if sel:
            out[tid] = sel[:a.max]

    if a.tender:
        for c in out.get(a.tender, []):
            print("\n  [%s]  in %d of %d tenders  --  %s p.%s"
                  % (c["topics"][0], c["df"], n, os.path.basename(c["file"]), c["page"]))
            print("    %s" % c["text"])
        return 0

    json.dump(out, open(SALIENT, "w"))
    total = sum(len(v) for v in out.values())
    print("  pass 2: %d tenders carry %d specific clauses (appearing in <= %d tenders)"
          % (len(out), total, rare))
    for name, _rx in TOPICS:
        c = sum(1 for v in out.values() for x in v if x["topics"][0] == name)
        print("      %-28s %d" % (name, c))
    print("wrote %s  (%.0fs)" % (SALIENT, time.time() - t0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
