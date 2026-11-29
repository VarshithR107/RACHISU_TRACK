# Literature Survey — Rachisu Track

Literature survey for **Rachisu Track** (`app.rachisu.com`), the integrated digital
operations platform for construction contracting. The CPWD tender intelligence engine in
this repository is **feature F1** of that platform, and is examined in the greatest depth
because it has the least prior art and the most measured evidence.

## Deliverables

| File | What it is |
|---|---|
| `Literature_Survey_Rachisu_Track.docx` | The survey — **13 pages**, 7 tables, 70 references |
| `Literature_Survey_Presentation.pptx` | **14 slides**, 16:9, dark theme matching the supplied reference deck |

## Scope: the platform, not just one module

| # | Feature | State | Survey section |
|---|---|---|---|
| F1 | Tender intelligence (this repo) | Engine complete; **not yet wired into the web app** | 3.2 |
| F2 | Project master | Deployed | 3.3 |
| F3 | Procurement and approvals | Deployed | 3.4 |
| F4 | Inventory | Deployed | 3.5 |
| F5 | Attendance and payroll | Deployed | 3.6 |
| F6 | Payments and ledger | Deployed | 3.7 |
| F7 | GST and compliance | Deployed | 3.8 |
| F8 | Platform foundations | Deployed | 3.9 |

**Two kinds of evidence, and they are not equally strong.** F1 is described from its source
and the measured output of its self-test, so its figures are reproducible. F2–F8 are
described from the deployed application's screens and the data visible in them; their code
was not inspected. The document states this in §2 and records it as a limitation in §6.2.

## Source verification

**All 70 references were verified programmatically, not transcribed from search results.**

| Check | Registry | Entries | Result |
|---|---|---|---|
| arXiv identifier resolves | Semantic Scholar Graph API | 35 | **35 resolved, 0 missing** |
| DOI resolves | Crossref REST API | 34 | **34 resolved, 0 missing** |
| No registry identifier | — | 1 | OECD report chapter (no DOI), cited by institutional author |
| Author list matches registry | both | 70 | 67 initially — **3 corrected** |
| Publication year | both | 70 | 69 correct — **1 corrected** |

Re-run it yourself:

```powershell
python verify_refs.py           # every DOI vs Crossref, every arXiv id vs Semantic Scholar
python verify_arxiv_batch.py    # arXiv half via the batch endpoint
python find_ieee.py             # Crossref restricted to IEEE (member 263)
python find_platform_refs.py    # Crossref across every platform capability area
```

> **Caveat worth knowing:** the first audit pass used the Semantic Scholar *single-paper*
> endpoint and reported 18 entries unresolved. That was HTTP 429 rate-limiting, not absence.
> The *batch* endpoint resolved 35 of 35. A checker that cannot tell *absent* from *refused*
> produces false accusations — `verify_arxiv_batch.py` exists for exactly that reason.

## Sources

arXiv · IEEE Xplore (14 entries) · ACM · Elsevier (*Automation in Construction*, *Cleaner
Logistics and Supply Chain*) · Emerald · Taylor & Francis · MDPI · ASCE · Springer · OECD ·
PubMed Central · Frontiers. Window 2023–2026; **48 of 70 works (69%) from 2025–2026**.

## Structure

**Document** — Abstract · Introduction (platform, feature map, problem statement,
objectives) · Review methodology (incl. source verification) · Thematic review (§3.1
integrated platforms, §3.2 F1 in four pipeline stages, §3.3–3.9 one per remaining feature) ·
Comparative analysis · **What exists vs what is newly implemented** (adopted · six
platform-level contributions · F1's twelve measured contributions) · Gaps, limitations and
conclusion · References · Appendix A (verification).

**Deck** — Title · Introduction · Platform Feature Map · Literature Survey (1/2) ·
Literature Survey (2/2) · Research Gap · Problem Statement · Objectives · Proposed
Methodology · Feature Spotlight: F1 · What Exists vs What Is New · Key Results · Scope and
Limitations · Conclusion. Reviewed papers are confined to the two Literature Survey slides.

## Regenerating

```powershell
cd C:\Users\reddy\Desktop\RACHISU_TRACK\literature_survey
python build_docx.py     # -> Literature_Survey_Rachisu_Track.docx
python build_pptx.py     # -> Literature_Survey_Presentation.pptx
```

Requires `python-docx` and `python-pptx`. `refs.py` holds the verified reference list and is
shared by both builders; citation numbers are generated from it, so inserting a reference
renumbers every citation automatically. Edit the builder scripts and re-run — do not
hand-edit the generated `.docx` / `.pptx`, since the next run overwrites them.

## Where the claims come from

F1's measured figures (accuracy against the portal, page counts, throughput ceilings, the
A/B results) trace to `CONTINUATION.md` and `CRITIC_REVIEW.md` in the repository root.
Platform capability descriptions trace to screenshots of the deployed application.
