# -*- coding: utf-8 -*-
"""Find literature for the whole Rachisu Track platform, not just the tender module.

Queries Crossref directly so every candidate returned is already an authoritative
registry record - metadata cannot be mis-transcribed from a results page.
"""
import json
import sys
import time
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {"User-Agent": "RachisuLitSurvey/1.0 (mailto:c.schikkanna@livegage.ai)"}
BASE = ("https://api.crossref.org/works?filter=from-pub-date:2023-01-01,type:journal-article"
        "&rows=5&select=DOI,title,author,container-title,issued,type,is-referenced-by-count"
        "&sort=relevance&query.bibliographic=")
BASE_CONF = BASE.replace("type:journal-article", "type:proceedings-article")

TOPICS = [
    ("ERP", "construction enterprise resource planning digital transformation adoption contractor"),
    ("ERP2", "integrated digital platform construction project management cost control site data"),
    ("P2P", "procure to pay automation purchase order goods receipt three way matching"),
    ("INVOICE", "invoice processing automation accounts payable machine learning"),
    ("RECON", "bank statement reconciliation transaction matching automation machine learning"),
    ("TAX", "electronic invoicing tax compliance automation value added tax digital reporting"),
    ("GST", "goods and services tax input tax credit compliance India digital"),
    ("LABOUR", "construction workforce labour productivity monitoring attendance tracking site"),
    ("PAYROLL", "payroll automation wage payment informal construction workers digital"),
    ("INV", "construction materials inventory management waste tracking site"),
    ("TENANT", "multi-tenant SaaS architecture data isolation design"),
    ("RBAC", "role based access control authorization policy enterprise application"),
    ("AUDIT", "audit trail tamper evident logging accountability information system"),
    ("WORKFLOW", "business process workflow approval automation enterprise systems"),
]


def fetch(url):
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.loads(urllib.request.urlopen(req, timeout=45).read())
        except Exception:
            time.sleep(4)
    return None


for tag, q in TOPICS:
    for label, base in (("J", BASE), ("C", BASE_CONF)):
        d = fetch(base + urllib.parse.quote(q))
        print("### %s [%s] %s" % (tag, label, q[:58]))
        if not d:
            print("   (failed)")
            continue
        for it in d["message"]["items"]:
            au = []
            for a in it.get("author", []) or []:
                if a.get("family"):
                    au.append((a.get("given", "")[:1] + ". " + a["family"]).strip())
            yr = (it.get("issued") or {}).get("date-parts", [[None]])[0][0]
            if not yr or yr < 2023:
                continue
            print("   T: %s" % (it.get("title") or [""])[0][:100])
            print("   A: %s | %s | %s | cites %s" % (
                ", ".join(au[:4]) or "-", (it.get("container-title") or [""])[0][:48],
                yr, it.get("is-referenced-by-count")))
            print("   DOI: %s" % it["DOI"])
        print()
        time.sleep(1.2)
