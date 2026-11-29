# -*- coding: utf-8 -*-
"""Find IEEE-published work relevant to this module, with verified metadata.

Crossref member 263 = IEEE. Querying Crossref rather than scraping IEEE Xplore
means every hit returned is already an authoritative registry record, so the
citation cannot be mis-transcribed.
"""
import json
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "RachisuLitSurvey/1.0 (mailto:c.schikkanna@livegage.ai)"}
BASE = ("https://api.crossref.org/works?filter=member:263,from-pub-date:2023-01-01"
        "&rows=6&select=DOI,title,author,container-title,issued,type&query.bibliographic=")

QUERIES = [
    "public procurement tendering artificial intelligence adoption",
    "tender document information extraction natural language processing",
    "document layout analysis key information extraction deep learning",
    "table detection table structure recognition document images",
    "optical character recognition scanned document pipeline",
    "construction project cost estimation machine learning",
    "web data extraction crawler structured information",
    "entity resolution record linkage blocking",
    "retrieval augmented generation enterprise documents",
    "engineering drawing symbol recognition deep learning",
]


def fetch(url):
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.loads(urllib.request.urlopen(req, timeout=45).read())
        except Exception:
            time.sleep(5)
    return None


for q in QUERIES:
    print("### " + q)
    d = fetch(BASE + urllib.parse.quote(q))
    if not d:
        print("   (query failed)\n")
        continue
    for it in d["message"]["items"]:
        au = []
        for a in it.get("author", []) or []:
            if a.get("family"):
                au.append((a.get("given", "")[:1] + ". " + a["family"]).strip())
        yr = (it.get("issued") or {}).get("date-parts", [[None]])[0][0]
        if yr is None or yr < 2023:
            continue
        print("   T: %s" % (it.get("title") or [""])[0][:105])
        print("   A: %s | %s | %s" % (", ".join(au[:4]) or "-",
                                      (it.get("container-title") or [""])[0][:55], yr))
        print("   DOI: %s  [%s]" % (it["DOI"], it.get("type")))
    print()
    time.sleep(1.5)
