# -*- coding: utf-8 -*-
"""Definitive arXiv verification via the Semantic Scholar BATCH endpoint.

The single-paper endpoint rate-limits aggressively and returns HTTP 429, which a
naive checker reports as "unresolved" - indistinguishable from a fabricated
citation. The batch endpoint is far more tolerant, so it is used here to settle
whether each arXiv identifier in refs.py corresponds to a real record.
"""
import json
import re
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from refs import REFS

UA = {"Content-Type": "application/json",
      "User-Agent": "RachisuLitSurvey/1.0 (mailto:c.schikkanna@livegage.ai)"}
URL = ("https://api.semanticscholar.org/graph/v1/paper/batch"
       "?fields=title,authors,year,venue,publicationDate,externalIds")

ids, meta = [], {}
for key, authors, title, venue, url in REFS:
    m = re.search(r"arXiv:(\d{4}\.\d{4,5})", venue) or \
        re.search(r"arxiv\.org/abs/(\d{4}\.\d{4,5})", url)
    if m:
        ids.append(m.group(1))
        meta[m.group(1)] = (key, authors, title)


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


resolved, missing = {}, []
for i in range(0, len(ids), 12):
    chunk = ids[i:i + 12]
    body = json.dumps({"ids": ["arXiv:" + x for x in chunk]}).encode()
    data = None
    for attempt in range(8):
        try:
            req = urllib.request.Request(URL, data=body, headers=UA)
            data = json.loads(urllib.request.urlopen(req, timeout=60).read())
            break
        except Exception:
            time.sleep(10)
    if data is None:
        print("BATCH FAILED (network), ids:", ", ".join(chunk))
        continue
    for aid, rec in zip(chunk, data):
        if rec:
            resolved[aid] = rec
        else:
            missing.append(aid)
    time.sleep(3)

print("=" * 100)
for aid in ids:
    key, authors, title = meta[aid]
    rec = resolved.get(aid)
    if not rec:
        print("%-4s arXiv:%-11s  *** NOT FOUND IN REGISTRY ***  stored: %s" % (key, aid, title[:55]))
        continue
    t_ok = norm(title)[:55] in norm(rec["title"]) or norm(rec["title"])[:55] in norm(title)
    reg_auth = ", ".join(a["name"] for a in rec.get("authors", [])[:4])
    stored_sur = set(re.findall(r"[A-Z][a-z]{2,}", authors))
    reg_sur = set(re.findall(r"[A-Z][a-z]{2,}", reg_auth))
    a_ok = bool(stored_sur & reg_sur)
    flag = "OK      " if (t_ok and a_ok) else "CHECK   "
    print("%-4s %s arXiv:%-11s %-58s | %s | %s (%s)" % (
        key, flag, aid, rec["title"][:58], reg_auth[:42],
        rec.get("venue") or "-", (rec.get("publicationDate") or str(rec.get("year")))[:7]))

print("=" * 100)
print("arXiv entries: %d | resolved: %d | NOT FOUND: %d" % (len(ids), len(resolved), len(missing)))
if missing:
    print("NOT FOUND:", ", ".join(missing))
