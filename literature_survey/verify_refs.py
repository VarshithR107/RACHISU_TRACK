# -*- coding: utf-8 -*-
"""Audit every reference against an authoritative registry.

DOIs      -> Crossref REST API (api.crossref.org)
arXiv IDs -> Semantic Scholar Graph API

Prints, per entry, whether the record RESOLVES and whether the stored title and
author list MATCH the registry. Anything that does not resolve is a fabricated or
mis-transcribed citation and must be removed or corrected.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from refs import REFS

UA = {"User-Agent": "RachisuLitSurvey/1.0 (mailto:c.schikkanna@livegage.ai)"}


def get(url, tries=4):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.loads(urllib.request.urlopen(req, timeout=45).read())
        except Exception as ex:
            last = ex
            time.sleep(4)
    return {"__error__": str(last)}


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def crossref(doi):
    d = get("https://api.crossref.org/works/" + urllib.parse.quote(doi))
    if "__error__" in d or "message" not in d:
        return None
    m = d["message"]
    authors = []
    for a in m.get("author", []) or []:
        fam = a.get("family")
        if fam:
            authors.append(((a.get("given", "") or "")[:1] + ". " + fam).strip())
        elif a.get("name"):
            authors.append(a["name"])
    dt = (m.get("published-print") or m.get("published-online")
          or m.get("issued") or {}).get("date-parts", [[None]])[0]
    return {
        "title": (m.get("title") or [""])[0],
        "authors": authors,
        "venue": (m.get("container-title") or [""])[0] or m.get("publisher", ""),
        "year": dt[0] if dt else None,
        "type": m.get("type"),
    }


def s2(arxiv_id):
    d = get("https://api.semanticscholar.org/graph/v1/paper/arXiv:%s"
            "?fields=title,authors,year,venue,publicationDate,externalIds" % arxiv_id)
    if "__error__" in d or "title" not in d:
        return None
    return {
        "title": d.get("title"),
        "authors": [a["name"] for a in d.get("authors", [])],
        "venue": d.get("venue"),
        "year": (d.get("publicationDate") or str(d.get("year") or ""))[:4],
        "type": "preprint/paper",
    }


DOI_RE = re.compile(r"doi\.org/(10\.[^\s]+)")
ARX_RE = re.compile(r"arXiv:(\d{4}\.\d{4,5})", re.I)

ok = warn = bad = 0
report = []
for key, authors, title, venue, url in REFS:
    ident, rec, kind = None, None, None
    m = DOI_RE.search(url)
    if m:
        ident, kind = m.group(1), "DOI"
        rec = crossref(ident)
    else:
        m = ARX_RE.search(venue) or re.search(r"arxiv\.org/abs/(\d{4}\.\d{4,5})", url)
        if m:
            ident, kind = m.group(1), "arXiv"
            rec = s2(ident)

    if ident is None:
        status = "NO-IDENTIFIER"
        detail = "not registry-checkable (report/chapter without DOI)"
        warn += 1
    elif rec is None:
        status = "UNRESOLVED"
        detail = "%s %s did not resolve" % (kind, ident)
        bad += 1
    else:
        t_ok = norm(title)[:55] in norm(rec["title"]) or norm(rec["title"])[:55] in norm(title)
        stored_surnames = set(re.findall(r"[A-Z][a-z]{2,}", authors))
        reg_surnames = set(re.findall(r"[A-Z][a-z]{2,}", " ".join(rec["authors"])))
        a_ok = bool(stored_surnames & reg_surnames) or not rec["authors"]
        if t_ok and a_ok:
            status, detail = "OK", "%s %s | %s (%s)" % (
                kind, ident, rec["venue"] or "-", rec["year"])
            ok += 1
        else:
            status = "MISMATCH"
            detail = "title_ok=%s authors_ok=%s | registry: %s | %s" % (
                t_ok, a_ok, rec["title"][:70], ", ".join(rec["authors"][:4]))
            warn += 1
    report.append((key, status, title[:58], detail))
    time.sleep(0.6)

w = max(len(r[2]) for r in report)
for key, status, title, detail in report:
    print("%-4s %-14s %-*s  %s" % (key, status, w, title, detail))
print("\nOK=%d  NEEDS-ATTENTION=%d  UNRESOLVED=%d  of %d" % (ok, warn, bad, len(REFS)))
