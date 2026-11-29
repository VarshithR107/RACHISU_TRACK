# -*- coding: utf-8 -*-
"""Build the literature survey (DOCX) for the Rachisu Track construction
operations platform, of which the CPWD tender intelligence engine is one feature.

Run:  python build_docx.py
Out:  Literature_Survey_Rachisu_Track.docx
"""
import os
import re

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from refs import REFS, cite, rng, n

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Literature_Survey_Rachisu_Track.docx")

ACCENT = RGBColor(0xC0, 0x45, 0x00)
INK = RGBColor(0x1A, 0x1A, 0x1A)
MUTED = RGBColor(0x55, 0x55, 0x55)

_MARKUP = re.compile(r"(\*\*.+?\*\*|\*[^*]+?\*)", re.S)


# ------------------------------------------------------------------ scaffolding
def setup(doc):
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.space_after = Pt(5)
    st.paragraph_format.line_spacing = 1.08

    for name, size in (("Heading 1", 13.5), ("Heading 2", 11.5), ("Heading 3", 10.5)):
        s = doc.styles[name]
        s.font.name = "Times New Roman"
        s.font.size = Pt(size)
        s.font.color.rgb = ACCENT if name == "Heading 1" else INK
        s.font.bold = True
        s.paragraph_format.space_before = Pt(9)
        s.paragraph_format.space_after = Pt(4)
        s.paragraph_format.keep_with_next = True

    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Inches(0.85)
        sec.top_margin = sec.bottom_margin = Inches(0.75)


def page_numbers(doc):
    p = doc.sections[0].footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    for kind in ("begin", "PAGE", "end"):
        if kind == "PAGE":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = " PAGE "
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        run._r.append(el)
    run.font.size = Pt(9)
    run.font.name = "Times New Roman"


def _runs(par, text, italic=False, size=None):
    for seg in _MARKUP.split(text):
        if not seg:
            continue
        bold = seg.startswith("**") and seg.endswith("**") and len(seg) > 4
        ital = (not bold) and seg.startswith("*") and seg.endswith("*") and len(seg) > 2
        if bold:
            seg = seg[2:-2]
        elif ital:
            seg = seg[1:-1]
        r = par.add_run(seg)
        r.bold = bold
        r.italic = italic or ital
        if size:
            r.font.size = Pt(size)


def h1(doc, t):
    doc.add_heading(t, level=1)


def h2(doc, t):
    doc.add_heading(t, level=2)


def p(doc, text, italic=False, size=None, align=None, after=5):
    par = doc.add_paragraph()
    par.paragraph_format.space_after = Pt(after)
    par.alignment = align or WD_ALIGN_PARAGRAPH.JUSTIFY
    _runs(par, text, italic=italic, size=size)
    return par


def bullet(doc, text):
    par = doc.add_paragraph(style="List Bullet")
    par.paragraph_format.left_indent = Inches(0.25)
    par.paragraph_format.space_after = Pt(2)
    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _runs(par, text)


def numbered(doc, text):
    par = doc.add_paragraph(style="List Number")
    par.paragraph_format.left_indent = Inches(0.25)
    par.paragraph_format.space_after = Pt(2)
    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    _runs(par, text)


def caption(doc, text):
    par = doc.add_paragraph()
    par.paragraph_format.space_before = Pt(2)
    par.paragraph_format.space_after = Pt(8)
    r = par.add_run(text)
    r.italic = True
    r.font.size = Pt(8.5)
    r.font.color.rgb = MUTED


def _shade(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)


def table(doc, headers, rows, widths=None, font=8.5):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, htxt in enumerate(headers):
        c = t.rows[0].cells[i]
        c.text = ""
        par = c.paragraphs[0]
        par.paragraph_format.space_after = Pt(1)
        r = par.add_run(htxt)
        r.bold = True
        r.font.size = Pt(font)
        _shade(c, "F0E4DA")
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(1)
            _runs(par, str(val), size=font)
    if widths:
        for r_ in t.rows:
            for i, w in enumerate(widths):
                r_.cells[i].width = Inches(w)
    return t


# ---------------------------------------------------------------------- content
def build():
    doc = Document()
    setup(doc)
    page_numbers(doc)

    # ---- masthead
    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.paragraph_format.space_after = Pt(1)
    r = par.add_run("LITERATURE SURVEY")
    r.bold = True
    r.font.size = Pt(12)
    r.font.color.rgb = ACCENT

    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.paragraph_format.space_after = Pt(2)
    r = par.add_run("Rachisu Track: An Integrated Digital Operations Platform "
                    "for Construction Contracting")
    r.bold = True
    r.font.size = Pt(16)

    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.paragraph_format.space_after = Pt(10)
    r = par.add_run("Covering the full contract lifecycle, from pre-award tender intelligence "
                    "to post-award execution, payment and statutory compliance\n"
                    "70 works reviewed - 2023 to 2026 - compiled 12 September 2026")
    r.italic = True
    r.font.size = Pt(10)
    r.font.color.rgb = MUTED

    # ------------------------------------------------------------------ abstract
    h1(doc, "Abstract")
    p(doc,
      "Construction contracting is unusual among industries in how far apart its software is spread. A "
      "contractor typically discovers work on a government tender portal, prices it in a spreadsheet, runs the "
      "site on paper or messaging apps, keeps accounts in a separate ledger package, and reconciles tax in a "
      "third system. Rachisu Track is a deployed, multi-tenant platform that collapses that chain into one "
      "record: tender discovery, project master, procurement, inventory, attendance and wages, expenses and "
      "approvals, payments, ledger, GST reconciliation and audit. This survey reviews seventy works, "
      "sixty-nine per cent of them from 2025-2026, against each of the platform's capability areas, and "
      "separates what the platform **adopts from existing work** from what it **implements newly**. Its "
      "central observation is that the literature is strong on individual capabilities - BIM-based quantity "
      "takeoff, procure-to-pay process mining, computer-vision workforce monitoring, invoice automation, "
      "tamper-evident audit logging - and comparatively silent on the seam between them, and on the "
      "pre-award end of the lifecycle altogether. The platform's pre-award **tender intelligence engine** is "
      "examined in most depth because it is the component with the least prior art and the most measured "
      "evidence: 253,450 pages read across 957 tenders, every extracted value confidence-scored and 92.5% of "
      "them attributed to a source page, at 93.6% and 96.6% agreement with the procuring authority's own "
      "published figures.")

    # -------------------------------------------------------------- introduction
    h1(doc, "1. Introduction")

    h2(doc, "1.1 The platform and the lifecycle it spans")
    p(doc,
      "Rachisu Track (app.rachisu.com) is a deployed, multi-tenant operations platform for a construction "
      "contracting business. Its navigation is organised in three layers. **Operations** covers Expenses, "
      "Approvals, Procurement, Attendance and Payments. **Intelligence** covers Project Master, Inventory, "
      "Ledger, Reports, GST and GSTR-1, Accounts and an Audit Trail. **Tools** covers Masters and Settings - "
      "multi-state GSTIN registration, vendors, workers, users, roles and access, bank accounts, chart of "
      "accounts, HSN codes, PO terms, tenant configuration, integrations, feature flags, notifications, error "
      "logs and storage usage.")
    p(doc,
      "The platform is transactional rather than a reporting layer over a spreadsheet. Attendance batches flow "
      "into a wage-approval queue and then into weekly payment and payroll; vendor payments allocate to "
      "outstanding invoices first-in-first-out and auto-fill their UTR when the corresponding bank e-mail is "
      "ingested by a scheduled mail-fetch job; inventory is grouped by HSN with issue and return tracking "
      "against workers; the GST screen reconciles purchase bills against GSTR-2B and classifies every mismatch "
      "into an action rather than a status; and the Ledger reconciles invoices against payments by vendor and "
      "by project. At the time of writing the deployed instance carries a live project of about Rs. 40.73 "
      "crore, 244 recorded payments totalling about Rs. 5.23 crore, 29 inventory groups valued at about "
      "Rs. 2.68 crore, 41 pending approvals and Rs. 27.5 lakh of input tax credit under reconciliation.")
    p(doc,
      "One stage of the lifecycle sits upstream of all of this. Every capability above presupposes that a "
      "contract already exists - the live project entered the platform as a tender that had already been won. "
      "The **tender intelligence engine** is the platform's answer to that gap: it harvests the Central Public "
      "Works Department (CPWD) e-tender register, reads every page of every document each tender publishes, and "
      "produces the structured, confidence-scored, page-attributed record a human estimator needs in order to "
      "decide whether to bid. Table 1 places it among the platform's other features.")

    table(doc,
          ["#", "Platform feature", "What it does", "State", "Section"],
          [["F1", "**Tender intelligence**", "Harvests the CPWD register, reads tender documents, extracts "
            "~35 scored and page-attributed fields, publishes dossiers and bid briefs",
            "Engine complete and self-checking; **not yet wired into the web app**", "3.2"],
           ["F2", "Project master", "Project record, tender value, client, location, schedule and cost baseline",
            "Deployed", "3.3"],
           ["F3", "Procurement and approvals", "Purchase orders, goods receipt, and a single approval queue "
            "spanning expense, vendor, PO, GRN, worker and attendance", "Deployed", "3.4"],
           ["F4", "Inventory", "HSN-grouped materials, issue to workers, returns, per-project valuation",
            "Deployed", "3.5"],
           ["F5", "Attendance and payroll", "Daily attendance batches, wage approval, weekly payment, payroll, "
            "worker master", "Deployed", "3.6"],
           ["F6", "Payments and ledger", "Vendor payments with FIFO invoice allocation, UTR auto-fill from "
            "ingested bank e-mail, invoice-versus-payment reconciliation", "Deployed", "3.7"],
           ["F7", "GST and compliance", "GSTR-2B reconciliation with action-classified exceptions, GSTR-1, "
            "accounts, multi-state GSTIN", "Deployed", "3.8"],
           ["F8", "Platform foundations", "Multi-tenancy, roles and access, audit trail, feature flags, error "
            "logs, storage accounting", "Deployed", "3.9"]],
          widths=[0.25, 1.15, 2.85, 1.55, 0.45], font=8)
    caption(doc, "Table 1. The platform's features, their deployment state, and where each is reviewed. F1 is "
                 "examined in most depth because it has the least prior art and the most measured evidence.")

    h2(doc, "1.2 Problem statement")
    bullet(doc, "**The contract lifecycle is fragmented across tools.** Discovery, estimation, execution, "
                "payment and tax compliance typically live in separate systems, so the same fact is re-keyed at "
                "each boundary and no single record survives end to end.")
    bullet(doc, "**The pre-award end is barely served at all.** Tenders are published rather than distributed; "
                "the facts that decide a bid sit inside document bundles that routinely exceed 300 pages, so "
                "the binding constraint is reading capacity, not availability.")
    bullet(doc, "**Site reality is recorded informally.** Daily-wage attendance, material issues and petty "
                "expenses are captured on paper or messaging apps, then reconstructed later - which is where "
                "both leakage and disputes originate.")
    bullet(doc, "**Money moves faster than its paperwork.** A bank transfer, the invoice it settles and the "
                "tax credit it carries arrive through three different channels at three different times.")
    bullet(doc, "**Compliance is periodic but the evidence is continuous.** GSTR-2B reconciliation fails at "
                "filing time on transactions that were recorded months earlier.")
    bullet(doc, "**Wrong data is worse than missing data, and every figure must be defensible.** A confidently "
                "incorrect value propagates silently into a bid, a payment or a return; a user must be able to "
                "ask where any number came from.")

    h2(doc, "1.3 Objectives")
    numbered(doc, "Hold the whole contract lifecycle - discovery through compliance - against a single "
                  "project record, so that a fact entered once is never re-keyed.")
    numbered(doc, "Read the public tender record automatically, at a scope bounded by what the business can "
                  "actually bid on, and publish it as structured evidence rather than as documents.")
    numbered(doc, "Attach a confidence score and a source citation to every machine-extracted value, and "
                  "cross-check against an independent source wherever one exists.")
    numbered(doc, "Route every consequential change - expense, vendor, purchase order, goods receipt, worker, "
                  "attendance - through one approval queue with an auditable decision.")
    numbered(doc, "Reconcile money automatically where the evidence allows: invoices against payments, bank "
                  "credits against recorded transfers, purchase bills against GSTR-2B.")
    numbered(doc, "Express compliance exceptions as actions a person can take, not as statuses they must "
                  "interpret.")
    numbered(doc, "Keep the platform multi-tenant, role-scoped and fully audited, so the same deployment can "
                  "serve several legal entities without leakage.")

    # --------------------------------------------------------------- methodology
    h1(doc, "2. Review Methodology")
    p(doc,
      "Sources were drawn primarily from open-access and major indexed venues - arXiv, the ACL Anthology, "
      "PubMed Central, Elsevier (*Automation in Construction*, *Cleaner Logistics and Supply Chain*), Emerald, "
      "Taylor and Francis, MDPI, ASCE, ACM and the OECD iLibrary - together with **IEEE Xplore**, which supplies "
      "fourteen of the seventy entries across document analysis, procure-to-pay, workforce tracking, tax "
      "technology, access control and multi-tenant architecture. The window is 2023-2026, with priority to "
      "2025-2026. A work is included if it bears on a decision one of the platform's features actually had to "
      "make.")
    p(doc,
      "**Two different kinds of evidence are used about the system itself, and they are not equally strong.** "
      "The tender intelligence engine (F1) is described from its source code and from the measured output of "
      "its own self-test, so its figures are reproducible. Features F2-F8 are described from the deployed "
      "application's own screens and the data visible in them; their internal implementation was not inspected "
      "for this survey. Claims about F2-F8 are therefore claims about observable behaviour, not about code, and "
      "Section 6.2 records this as a limitation.")

    h2(doc, "2.1 Verification of sources")
    p(doc,
      "**Every reference was verified programmatically against an authoritative registry**, not transcribed "
      "from search results. The thirty-five arXiv entries were resolved through the Semantic Scholar Graph API "
      "and the thirty-four DOI-bearing entries through the Crossref REST API; the scripts are included "
      "alongside this document and can be re-run. Sixty-nine of seventy resolved. The exception is the OECD "
      "chapter, a report in a series that carries no DOI, cited by its institutional author as is correct for "
      "that series.")
    p(doc,
      "The audit found three real defects: three entries had carried a publisher or proceedings name in the "
      "author field, and the registry supplied the actual author lists, which are now used " +
      cite("R5", "R6", "R44") + ". One publication year was wrong. A fourth lesson is recorded because it "
      "generalises: a first pass using the Semantic Scholar single-paper endpoint reported eighteen entries "
      "unresolved, which would have been damning had it been true. It was rate-limiting - HTTP 429 returned by "
      "the API and treated by the checker as absence. Re-running through the batch endpoint resolved 35 of 35. "
      "**A verification tool that cannot distinguish absence from refusal produces false accusations**, which "
      "is precisely the failure mode Section 5.3 (N11) guards against inside the pipeline itself.")

    table(doc,
          ["Capability area", "Refs", "Capability area", "Refs", "Capability area", "Refs"],
          [["A. Construction digitalisation", "3", "F. Confidence and calibration", "3",
            "K. Inventory and supply chain", "1"],
           ["B. Tender data and procurement", "7", "G. Provenance and attribution", "3",
            "L. Workforce and attendance", "3"],
           ["C. Web acquisition", "4", "H. Retrieval at scale", "2",
            "M. Payments and payables", "3"],
           ["D. Document parsing, OCR, tables", "14", "I. Drawings, linkage, contracts", "10",
            "N. Tax and compliance", "2"],
           ["E. Key information extraction", "3", "J. Cost, bidding and quantities", "6",
            "O. Platform foundations", "3"]],
          widths=[1.62, 0.38, 1.62, 0.38, 1.62, 0.38], font=8)
    caption(doc, "Table 2. Distribution of the seventy reviewed works. Forty-eight (69%) were published in 2025 "
                 "or 2026; fourteen are IEEE publications.")

    # ----------------------------------------------------------- thematic review
    h1(doc, "3. Thematic Review")

    h2(doc, "3.1 Construction digitalisation and integrated operations platforms")
    p(doc,
      "The premise that a contractor should run on one integrated record rather than a chain of disconnected "
      "tools is itself an active research position. Liu and Liu " + cite("P1") + " study the synergy mechanisms "
      "between integrated project delivery and digital management platforms, arguing that the delivery model "
      "and the platform have to be designed together, because a platform imposed on a fragmented delivery "
      "structure simply digitises the fragmentation. Badamasi, Xie and Kassem " + cite("P2") + " examine how UK "
      "contractor organisations turn construction site data into business intelligence through enterprise "
      "digital twins, and find the persistent obstacle is not sensing but the absence of a coherent "
      "organisational data model. Ospanov et al. " + cite("P3") + " propose SME-ERP-X, an ERP architecture for "
      "small and medium enterprises combining AI/ML components with a tamper-evident audit ledger and a digital "
      "twin, with an explicit financial feasibility analysis - the closest published analogue to this "
      "platform's intent.")
    p(doc,
      "**Relation to this platform.** Rachisu Track is exactly the artefact this literature argues for, built "
      "for a segment it does not usually address: a single contracting SME rather than a tier-one firm, and "
      "without BIM, sensors or a digital twin. Its integration claim is narrower and more concrete - one "
      "project record from tender through to tax return - and its distinctive element is at the pre-award end, "
      "which none of " + cite("P1", "P2", "P3") + " covers. The finding that a platform must match the delivery "
      "structure " + cite("P1") + " is also the reason F1 is not yet wired into the web application: the "
      "estimator's decision and the site's execution are, today, genuinely separate activities in this business, "
      "and Section 6.3 treats closing that seam as the highest-value next step.")

    h2(doc, "3.2 Feature F1 - Pre-award tender intelligence")
    p(doc,
      "This is the platform's most technically involved feature and the one with the least prior art, so it is "
      "reviewed across the four stages of its own pipeline.")

    p(doc,
      "**Acquire.** Public procurement is now treated as a data-science domain. Lima et al. " + cite("R1") +
      " released BidCorpus, over 370,000 Brazilian procurement documents with 9,000 annotations supporting "
      "red-flag and section classification, with models exceeding 80% and robust to deliberate evasion; Nai et "
      "al. " + cite("R4") + " model Italian tender complaints; the OECD " + cite("R2") + " catalogues the "
      "accountability risks of automating procurement decisions; Saha " + cite("R3") + " reviews India's "
      "Government e-Marketplace; and two IEEE studies address adoption in competitive tendering directly "
      + cite("I1", "I2") + ". On acquisition itself, Ning et al. " + cite("R7") + " survey WebAgents, Huang et "
      "al. " + cite("R8") + " generate reusable scrapers, Bohra et al. " + cite("R9") + " enumerate lists behind "
      "dynamic controls, and Chen et al. " + cite("R10") + " attack context cost. **Relation.** No open corpus "
      "exists for CPWD works tenders, so this one was built without human annotation, using the portal's own "
      "published figures as an external check. The portal's asynchronous requests are RSA-encrypted, defeating "
      "replay, and its document links are JavaScript calls rather than URLs; the engine reverse-engineers the "
      "underlying form POST once and reconstructs it deterministically, so any tender opens from any page on "
      "the origin without paging through 1,107 list pages. The decisive finding is absent from this literature: "
      "**the throughput ceiling is the server's**. Eight browser tabs measured slower than four (21.3 against "
      "22.75 tenders per minute) because the portal serialises, so only narrowing scope helps.")

    p(doc,
      "**Read.** Document conversion has split into pipeline architectures " + cite("R11") + " and end-to-end "
      "vision-language models, with Zhang et al. " + cite("R14") + " framing the trade-off and OmniDocBench "
      + cite("R12") + " and READoc " + cite("R13") + " supplying benchmarks; Li et al. " + cite("I6") +
      " review semi-structured extraction and Fehlis et al. " + cite("R15") + " address production operation. "
      "In OCR, Dong et al. " + cite("R16") + " present a unified recogniser, Gandikota et al. " + cite("I3") +
      " a region-segmented OCR-LLM pipeline, and Sun et al. " + cite("R17") + " show recognition errors "
      "propagate into retrieval unpredictably. On tables, Soric et al. " + cite("R18") + " and Alexiou et al. "
      + cite("I4") + " both find detection and structure recognition unsolved, Horn and Keuper " + cite("R19") +
      " question exact-match evaluation, and Singh et al. " + cite("R20") + " and Jirachanchaisiri et al. "
      + cite("I5") + " target business tables. **Relation.** The engine is a pipeline, because a bid must be "
      "defensible. It departs in three measured ways: it **discards the PDF binary** after extraction (0.457 "
      "compression, ~73 KB per tender against 3.06 MB - 8.2 GB instead of 339 GB across the register, and "
      "irreversibly so); it **gates and deduplicates OCR** (only 7.3% of pages are scans, and recognising one "
      "representative per SHA-256 digest turned a 1,201-page job into 427, with throughput peaking at eight "
      "workers and *falling* at fourteen); and it **measured the cost of table geometry** rather than assuming "
      "it - a clean A/B gives 238 field values against 230, **+3.5% at a 35% throughput cost**.")

    p(doc,
      "**Trust.** Ji et al. " + cite("R21") + " and Joshi et al. " + cite("R22") + " benchmark field-level "
      "extraction on regulated documents, and Aggarwal et al. " + cite("R23") + " apply LLMs to fiscal "
      "documents. On confidence, Liu et al. " + cite("R26") + " survey calibration, Roy et al. " + cite("R24") +
      " show clean-document benchmarks overstate confidence quality, and Kumar " + cite("R25") + " grounds "
      "confidence in two structurally different readings. On provenance, Onweller et al. " + cite("R28") +
      " document citations that are present but unverifiable, Martin-Boyle et al. " + cite("R27") + " show "
      "granular claim-evidence provenance changes reader caution, and Wang et al. " + cite("R29") + " survey "
      "evidence tracing. **Relation.** Three measurements contradicted the engine's own principles. Table hits "
      "had absolute precedence on the ground that an exact cell beats an inferred match; across all 957 tenders "
      "**that is false for money** - estimated cost agreed 84.8% table-first against **93.4%** regex-first, and "
      "earnest money 95.2% against **96.7%**, at identical coverage, because a table cell is exact about *where* "
      "a value came from, not *what it is*. A self-consistency heuristic was outranking the external "
      "cross-check and scoring 0.90 on values contradicting the published figure by 64%; **an external source "
      "now always wins**. And provenance, first written as NULL by the extraction routine, is now resolved "
      "*inside* extraction - the only arrangement that survives a re-run - giving 92.5% of 22,455 values a "
      "document and page, with derived values marked unattributable rather than given a misleading one.")

    p(doc,
      "**Use.** Akarsu et al. " + cite("R30") + " find sparse lexical retrieval beats dense retrieval on "
      "identifier-dense documents, and Astrino " + cite("R31") + " demonstrates a local hybrid stack; drawing "
      "research " + rng("R32", "R35") + " uniformly assumes raster input; entity-resolution work "
      + rng("R36", "R39") + " has been re-energised by language models, with Dasanaike " + cite("R37") +
      " targeting linkage without training data. **Relation.** The engine indexes all 253,450 pages in SQLite "
      "FTS5 with BM25, which " + cite("R30") + " independently vindicates, and contributes a *maintenance "
      "invariant* the literature does not address: incremental indexing is silently wrong after an OCR pass "
      "rewrites indexed text, so a full rebuild is mandatory and the self-test asserts index cardinality equals "
      "page cardinality. A seed-controlled survey of 80 random tenders (21,958 pages) found CPWD drawing sets "
      "are **born-digital vector CAD**, not raster - but that their **SHX stroke-font lettering exports as bare "
      "line segments, invisible to text extraction and OCR alike**, so the extractor returns an explicit "
      "*needs-vision* verdict rather than a silent partial result. And the awarded list, long believed to need "
      "a full re-crawl, did not: NIT number and cost agree 100% across 110,203 overlapping rows, so identifiers "
      "carry across behind a dual-field agreement gate - **110,203 of 151,881 rows linked with zero crawling**.")

    h2(doc, "3.3 Feature F2 - Project master, quantities and cost baselines")
    p(doc,
      "Alathamneh, Collins and Azhar " + cite("P4") + " survey the current state of BIM-based quantity takeoff "
      "and find it still bounded by model quality and classification consistency rather than by algorithms. "
      "Jafary et al. " + cite("R43") + " align quantity take-offs with cost indexes using an ensemble NLP model "
      "and, in a companion systematic review " + cite("R44") + ", map AI and machine learning across BIM-based "
      "cost estimation. Lyu et al. " + cite("R45") + " forecast material prices econometrically and with "
      "machine learning; Oo et al. " + cite("R42") + " predict bidder counts over 913 public-sector projects, "
      "finding economic indicators matter alongside project size; and BIDIT " + cite("R5") + " evaluates bids "
      "with machine-learning models and multi-criteria ranking. **Relation.** The platform's project master "
      "carries the tender value, client, location and schedule as the cost baseline, but it is **not** a BIM or "
      "5D system: there is no model, so no automated quantity takeoff. This is a deliberate scope choice - the "
      "business bids on published bills of quantities rather than generating them - and it means "
      + cite("P4", "R44") + " describe a capability the platform does not have. What the platform does have, "
      "and what those models presuppose, is the clean per-tender record F1 produces. The loop is not yet closed: "
      "110,203 awarded rows now carry document identifiers, but no win-margin or bidder-count model has been "
      "built over them.")

    h2(doc, "3.4 Feature F3 - Procurement, approvals and workflow")
    p(doc,
      "Samudrala, Bhookya and Natu " + cite("P5") + " mine patterns in procure-to-pay event logs to manage "
      "exceptions proactively rather than reactively - the recognition that in P2P the exceptions, not the happy "
      "path, are the work. Nugroho, Alamsyah and Tricahyono " + cite("P6") + " propose a governance-aligned, "
      "object-centric policy-as-code framework for agentic P2P, addressing the question of who is accountable "
      "when an automated step approves something. Silvares, Sao Mamede and Costa " + cite("P7") + " study how "
      "business process automation should be described in the first place, which is the unglamorous "
      "precondition for either. **Relation.** The platform implements a **single approval queue spanning six "
      "object types** - expense, vendor, purchase order, goods receipt, worker and attendance - rather than a "
      "separate workflow per module, with batch selection and per-item approve/reject. That unification is the "
      "platform's own design decision and matches " + cite("P7") + "'s emphasis on one describable process. What "
      "it does not yet have is " + cite("P5") + "'s exception mining: the queue shows what is pending, not "
      "which approvals habitually stall or which vendors generate repeat mismatches. Nor is there a policy "
      "layer in " + cite("P6") + "'s sense - authority is role-based rather than policy-as-code.")

    h2(doc, "3.5 Feature F4 - Inventory and materials supply chain")
    p(doc,
      "Ding and Jie " + cite("P8") + " study supply-chain uncertainty and risk across Australian construction "
      "projects and conclude that the dominant risks are informational - unclear specification, late "
      "confirmation, poor visibility of what is actually on site - rather than logistical. **Relation.** The "
      "platform's inventory is organised **by HSN code** rather than by an internal material taxonomy, which is "
      "an unusual and deliberate choice: HSN is the classification the tax system already imposes, so grouping "
      "by it makes inventory, purchase orders and GST returns reconcile against the same key without a mapping "
      "table. Materials are issued to named workers and tracked through returns, giving the on-site visibility "
      + cite("P8") + " identifies as the scarce commodity. The platform does not forecast demand or model "
      "waste, and " + cite("P8") + " is the only work reviewed in this area - a thinness that reflects how "
      "little published work addresses materials accounting at the level of a single contracting SME.")

    h2(doc, "3.6 Feature F5 - Workforce attendance, wages and payroll")
    p(doc,
      "The construction workforce literature is dominated by sensing. Kulinan et al. " + cite("P9") + " "
      "integrate BIM with computer vision for site workforce safety monitoring; Malaekeh, Ghoddousi and "
      "Shirzadi Javid " + cite("P10") + " present an incremental-learning framework for edge-AI worker tracking "
      "and productivity monitoring; Renjith et al. " + cite("P11") + " build an IoT attendance-tracking unit "
      "for remote workforce management. All three infer presence automatically from cameras, edge devices or "
      "sensors. **Relation.** The platform takes the opposite approach, and the contrast is the interesting "
      "part. Attendance is **entered by a supervisor as a dated batch, then approved**, producing an explicit "
      "chain from headcount to wage to payment - 29 workers, a date, a named submitter, a rupee value, an "
      "approver. For daily-wage labour this is not a weaker substitute for sensing; it is a different artefact. "
      "Sensor-derived presence " + cite("P9", "P10", "P11") + " is evidence about *who was on site*, whereas a "
      "wage dispute turns on *what was agreed and approved*. The platform optimises for the second. The "
      "literature offers nothing on that reading of the problem, and the obvious synthesis - sensed presence "
      "proposing a batch that a supervisor then approves - is unexplored.")

    h2(doc, "3.7 Feature F6 - Payments, payables and bank reconciliation")
    p(doc,
      "Dragomirescu, Craciun and Bologa " + cite("P13") + " combine DevOps practice with machine learning to "
      "automate invoice processing, treating the pipeline as software to be operated rather than a model to be "
      "trained. Kevin and Sudiana " + cite("P14") + " present VLM-APMatch, using a vision-language model for "
      "cross-document matching and reconciliation in accounts payable - the closest published analogue to "
      "matching a payment against the invoice it settles. Elazouni, Gajpal and Fares " + cite("P12") + " model "
      "the negotiation of payment terms between contractors and subcontractors, a reminder that in construction "
      "the payment schedule is itself a contested commercial object. **Relation.** The platform automates this "
      "seam with evidence rather than inference. Payments allocate to outstanding invoices **first-in-first-out** "
      "- a deterministic rule, not a learned matcher - and the UTR field **auto-fills when the bank's own "
      "confirmation e-mail is ingested** by a scheduled mail-fetch job whose batches are visible on the "
      "dashboard. Where " + cite("P14") + " matches two documents by their content, the platform waits for the "
      "bank to state the fact and then attaches it. That is cheaper and more defensible when the confirming "
      "source exists, and useless when it does not - the same external-source-first principle that governs "
      "confidence scoring in F1 (Section 3.2). The platform has no model of payment-term negotiation "
      + cite("P12") + ".")

    h2(doc, "3.8 Feature F7 - Ledger, GST and statutory compliance")
    p(doc,
      "Jagtiani " + cite("P15") + " examines digital compliance and revenue buoyancy under India's Goods and "
      "Services Tax from 2017 to 2024, evidence that the digitisation of GST changed compliance behaviour and "
      "not merely its recording. Kaur et al. " + cite("P16") + " survey blockchain's role in GST, addressing "
      "input-tax-credit fraud through shared immutable records. **Relation.** The platform's GST screen "
      "reconciles purchase bills against GSTR-2B and - this is its distinctive move - **classifies every "
      "mismatch into an action rather than a status**: *load 2B* (the return period was never synced), *chase "
      "supplier* (the bill is in our books but not in 2B), *add to books* (in 2B but not in our books) and "
      "*waiting* (still within the window). Each carries a count and a rupee value, so Rs. 27.5 lakh of pending "
      "input tax credit decomposes into work someone can do today. The compliance literature "
      + cite("P15", "P16") + " analyses the regime and proposes infrastructure; it does not address the "
      "contractor's operational question of which of several hundred mismatches to act on first. Multi-state "
      "GSTIN registration with per-project mapping means a project in Kerala bills under the Kerala "
      "registration automatically.")

    h2(doc, "3.9 Feature F8 - Platform foundations: tenancy, access control and audit")
    p(doc,
      "Ouh and Gan " + cite("P17") + " study architectural style and effort estimation for multi-tenant "
      "microservices-based SaaS, quantifying what tenancy actually costs to build. Kaf, Sabri and Obeid "
      + cite("P18") + " propose temporal defeasible role-group-task access control, a logic-based framework "
      "whose point is **explainable** authorisation - being able to say why a subject was permitted or refused. "
      "Zhao et al. " + cite("P19") + " rethink tamper-evident logging with a co-designed, high-performance "
      "auditing system, attacking the usual objection that audit integrity costs too much throughput to deploy. "
      "**Relation.** The platform is multi-tenant with per-tenant configuration, roles and access, an audit "
      "trail, feature flags, error logs and storage accounting exposed as first-class screens rather than "
      "buried in administration. Its access model is role-based and therefore simpler than " + cite("P18") +
      "'s, with no temporal or defeasible reasoning - adequate for a single contracting organisation, and a "
      "limitation once several entities share a deployment with overlapping staff. The audit trail records "
      "actions for review but is not cryptographically tamper-evident in the sense of " + cite("P19") +
      " or of the audit ledger in " + cite("P3") + "; given that the same records underpin statutory filings, "
      "that gap is worth naming.")

    # ------------------------------------------------------------- comparison
    h1(doc, "4. Comparative Analysis")
    p(doc,
      "Table 3 states, per feature, what the literature does and what the platform implements. **Existing** "
      "means adopted broadly as intended; **Adapted** means an established idea materially reshaped by the "
      "domain; **New** means the reviewed literature does not address it; **Gap** means the literature is ahead "
      "of the platform.")
    table(doc,
          ["Feature / capability", "Lit.", "What the platform does", "Status"],
          [["Integrated lifecycle platform", "[1]-[3]", "One project record from tender to tax return, for a contracting SME", "**Adapted**"],
           ["F1 Portal acquisition", "[11]-[14]", "Deterministic replay of the portal's own form POST; no model in the loop", "**New**"],
           ["F1 Throughput model", "[11], [14]", "Server-side ceiling measured (8 tabs slower than 4); scope narrowed instead", "**New**"],
           ["F1 Document conversion", "[15]-[20]", "PyMuPDF pipeline; **binary discarded** at 0.457 compression", "**Adapted**"],
           ["F1 OCR invocation", "[21]-[23]", "Class-gated + SHA-256 dedup (1,201 pages to 427); ceiling at 8 workers", "**New**"],
           ["F1 Table recognition", "[24]-[28]", "Kept, with its cost measured (+3.5% fields, -35% throughput)", "**Adapted**"],
           ["F1 Source arbitration", "[29]-[31]", "**Per-field** precedence set by measurement (money is regex-first)", "**New**"],
           ["F1 Confidence arbitration", "[32]-[34]", "**External source always outranks internal heuristic**", "**New**"],
           ["F1 Provenance durability", "[35]-[37]", "Resolved **inside** extraction, so re-runs cannot wipe it", "**New**"],
           ["F1 Retrieval + index coherence", "[38], [39]", "FTS5/BM25 over 253,450 pages; mandatory rebuild after OCR", "**New**"],
           ["F1 Drawings", "[40]-[43]", "Vector title blocks + explicit **needs-vision** verdict for SHX text", "**New**"],
           ["F1 Cross-list linkage", "[44]-[47]", "Stable key + dual-field agreement gate; 110,203 rows, zero crawl", "**Adapted**"],
           ["F2 Quantities and cost baseline", "[50]-[55]", "Tender value as baseline; **no BIM, no automated takeoff**", "**Gap**"],
           ["F3 Approvals and workflow", "[56]-[58]", "**One queue across six object types**, batch approve/reject", "**Adapted**"],
           ["F3 Exception analytics", "[56]", "Not implemented - the queue shows pending, not patterns", "**Gap**"],
           ["F4 Inventory", "[59]", "**HSN-keyed** so stock, POs and returns reconcile on the tax key", "**New**"],
           ["F5 Attendance and wages", "[60]-[62]", "**Approved batches**, not sensed presence - optimised for wage disputes", "**New**"],
           ["F6 Invoice-payment allocation", "[64], [65]", "Deterministic FIFO allocation rather than a learned matcher", "**Adapted**"],
           ["F6 Bank reconciliation", "[65]", "**UTR auto-filled from the bank's own e-mail** - evidence, not inference", "**New**"],
           ["F7 GST reconciliation", "[66], [67]", "Mismatches classified into **actions**, each with count and value", "**New**"],
           ["F8 Multi-tenancy", "[68]", "Per-tenant config, roles, feature flags, storage accounting", "**Existing**"],
           ["F8 Access control", "[69]", "Role-based; no temporal or defeasible reasoning", "**Existing**"],
           ["F8 Audit integrity", "[3], [70]", "Audit trail present but **not cryptographically tamper-evident**", "**Gap**"],
           ["Quality assurance (F1)", "-", "Executable invariants + frozen fixture + external accuracy, CI-gated", "**New**"]],
          widths=[1.55, 0.72, 3.6, 0.68], font=8)
    caption(doc, "Table 3. Capability-by-capability comparison. Bracketed numbers refer to Section 7.")

    # ----------------------------------------------- existing vs newly built
    h1(doc, "5. What Exists and What Is Newly Implemented")

    h2(doc, "5.1 Adopted from existing work")
    p(doc, "The platform is deliberately built on established components and established ideas. None of the "
           "following is claimed as a contribution.")
    table(doc,
          ["Adopted element", "Origin", "Where it is used"],
          [["Integrated-platform thesis", "[1], [2], [3]", "The premise that one record should span the lifecycle"],
           ["PDF text and table geometry", "PyMuPDF; pipeline design per [15], [18]", "F1 - all 253,450 pages"],
           ["Selective OCR engine", "RapidOCR on ONNX; [21], [22]", "F1 - 1,647 scan pages at confidence 0.942"],
           ["Sparse full-text retrieval", "SQLite FTS5 / BM25; vindicated by [38]", "F1 - ranked search over every page"],
           ["Browser-driven acquisition", "Standard practice; surveyed in [11]", "F1 - portal XHRs are RSA-encrypted"],
           ["Confidence banding, review routing", "[32], [33], [34]", "F1 - high / medium / low, needs-review queue"],
           ["Provenance as a trust primitive", "[35], [36], [37]", "F1 - document-and-page citation per value"],
           ["Procure-to-pay process framing", "[56], [58]", "F3 - one describable approval process"],
           ["Accounts-payable matching concept", "[64], [65]", "F6 - invoice-to-payment allocation"],
           ["GST digital-compliance regime", "[66], [67]", "F7 - GSTR-2B and GSTR-1 reconciliation"],
           ["Multi-tenant SaaS architecture", "[68]", "F8 - tenant isolation and configuration"],
           ["Role-based access control", "[69]", "F8 - roles and access screens"]],
          widths=[1.75, 2.15, 2.7], font=8)
    caption(doc, "Table 4. Components and ideas adopted from existing work.")

    h2(doc, "5.2 Platform-level contributions")
    p(doc, "These are design decisions visible in the deployed product that the reviewed literature does not "
           "describe. They are stated as observed behaviour, per Section 2.")
    table(doc,
          ["#", "Contribution", "Why it is not simply an adoption"],
          [["P1", "**One approval queue across six object types** - expense, vendor, PO, GRN, worker, attendance.",
            "The literature models P2P approval as a process per document class [56]-[58]; unifying the queue makes the "
            "reviewer's job, not the document's lifecycle, the organising unit."],
           ["P2", "**HSN-keyed inventory.** Stock is grouped by the tax classification rather than an internal code.",
            "Makes inventory, purchase orders and GST returns reconcile on a key the tax system already imposes, "
            "removing a mapping table that is a standard source of drift."],
           ["P3", "**Approved attendance batches instead of sensed presence.**",
            "Construction workforce research infers presence from vision, edge AI or IoT [60]-[62]. A wage dispute "
            "turns on what was approved, not who was detected; the platform produces that artefact directly."],
           ["P4", "**UTR auto-filled from the bank's own confirmation e-mail**, ingested by a scheduled job.",
            "Accounts-payable research matches documents by content [65]. Where the confirming source exists, waiting "
            "for it and attaching it is cheaper and more defensible than inferring the match."],
           ["P5", "**GST mismatches classified into actions**, not statuses - load 2B, chase supplier, add to books, waiting.",
            "Compliance research analyses the regime [66], [67]; it does not address which of several hundred "
            "mismatches a contractor should act on first."],
           ["P6", "**A pre-award feature inside an execution platform.**",
            "Neither the construction-platform literature [1]-[3] nor the procurement literature [4]-[10] treats tender "
            "discovery and site execution as one system with one record."]],
          widths=[0.3, 2.5, 3.77], font=8)
    caption(doc, "Table 5. Platform-level design contributions.")

    h2(doc, "5.3 Contributions of the tender intelligence engine (F1)")
    p(doc, "F1's contributions are stated separately because, unlike the rest, each is backed by a measurement "
           "from the engine's own self-test.")
    table(doc,
          ["#", "Contribution", "Supporting measurement"],
          [["N1", "**Deterministic form-POST document access.**",
            "Any tender opens from any page on the origin; removes 1,107 pages of paging. A submit/navigation race "
            "failed 35 of 40 tenders until deferred one event-loop tick, then 60 of 60."],
           ["N2", "**Scope bounded in code, not by a flag.**",
            "Rs. 15-50 crore band: 957 tenders instead of 110,669 - the only response that works against a "
            "server-side ceiling."],
           ["N3", "**Text-first storage with stated irreversibility.**",
            "0.457 compression, ~73 KB/tender vs 3.06 MB; 8.2 GB instead of 339 GB. A trade-off, not a free win."],
           ["N4", "**Selective, deduplicated OCR with a measured worker ceiling.**",
            "SHA-256 dedup served 774 pages by copy (1,201 to 427); 0.31 / 0.73 / 0.89 / 0.86 pages/s at 1 / 4 / 8 / 14 workers."],
           ["N5", "**Eight-class page taxonomy from a seed-controlled random sample.**",
            "80 tenders, 190 documents, 21,958 pages: 72.5% digital text, 17.5% ruled table, 7.3% scans, 1.7% drawings. "
            "An earlier cost-descending sample had overestimated storage twofold."],
           ["N6", "**Vector-drawing extraction with an explicit needs-vision verdict.**",
            "SHX stroke-font lettering exports as line segments, invisible to extraction and OCR alike; the extractor "
            "says so rather than returning a silent partial result."],
           ["N7", "**Per-field source arbitration validated against an external oracle.**",
            "Table-first is false for money: cost 84.8% to **93.4%**, deposit 95.2% to **96.7%**, at identical coverage."],
           ["N8", "**External-source primacy in confidence scoring.**",
            "A 2%-of-cost heuristic scored 0.90 on values contradicting the published figure by 64%, because CPWD "
            "slab-caps deposits. The external source now always wins."],
           ["N9", "**Provenance resolved inside extraction so it cannot be wiped.**",
            "92.5% of 22,455 values name document and page; derived values marked unattributable."],
           ["N10", "**Cross-list linkage by stable key with a dual-field agreement gate.**",
            "NIT number and cost agree 100% across 110,203 overlapping rows; 72.6% of the awarded list linked with zero crawling."],
           ["N11", "**Offline format recovery and empty-with-reason discipline.**",
            "Legacy .doc via Word COM, RAR via the libarchive Windows ships as tar.exe, JPEG via OCR - all offline: "
            "2,097,711 characters, 281 new documents, zero failures. Two tenders had been sitting completely empty."],
           ["N12", "**Executable completeness and accuracy invariants.**",
            "Self-test asserts completeness, accuracy against the portal, and regression against a frozen 30-tender / "
            "695-value fixture; the report tool refuses to publish over a failed corpus and exits non-zero."]],
          widths=[0.3, 2.45, 3.82], font=8)
    caption(doc, "Table 6. The twelve contributions of the tender intelligence engine, each with its measurement.")

    h2(doc, "5.4 The threshold applied")
    p(doc,
      "Three of F1's twelve deserve a caveat. N1 and N11 are **portal-specific engineering**: new relative to "
      "the literature but not generalisable findings, claimed only as the solved instance of a hard acquisition "
      "problem. N3 is a **trade-off, not a win** - two orders of magnitude of storage bought at the price of "
      "irreversibility, a price already paid once. The remaining nine generalise, as do the six platform-level "
      "decisions: measure a precedence rule rather than assume it; let an external oracle outrank an internal "
      "heuristic; produce derived columns from the code path that owns the row; rebuild an index whose input "
      "was mutated; check for a stable key before training a matcher; key a subsidiary ledger on the "
      "classification an external authority already imposes; and classify exceptions by the action they require "
      "rather than by their status.")

    # --------------------------------------------------------- gaps & limits
    h1(doc, "6. Research Gaps, Limitations and Conclusion")

    h2(doc, "6.1 Gaps in the literature")
    numbered(doc, "**The seam between capabilities is unstudied.** " + cite("P1", "P2", "P3") + " argue for "
                  "integration and " + rng("P5", "P7") + ", " + cite("P9", "P13") + " each optimise one "
                  "capability, but nothing measures what integration is worth - whether a fact captured once "
                  "and carried forward actually reduces error or cost.")
    numbered(doc, "**Pre-award is absent from construction platform research.** Tender discovery and bid "
                  "qualification are studied as procurement policy " + cite("R2", "R3", "I1") + ", not as a "
                  "capability belonging inside a contractor's operating system.")
    numbered(doc, "**Acquisition economics are unmodelled.** Web-agent research " + cite("R7", "R8", "R9") +
                  " optimises client-side reasoning cost while the binding constraint is a server-side "
                  "serialisation ceiling no client sophistication can raise.")
    numbered(doc, "**Benchmarks report gains, not costs.** " + cite("R12", "R18") + " report accuracy without "
                  "throughput, so a feature costing 35% of throughput for 3.5% more values looks free.")
    numbered(doc, "**Calibration assumes no external oracle** " + cite("R24", "R25", "R26") + ", and "
                  "**provenance durability is unstudied** " + cite("R27", "R28", "R29") + " - provenance is "
                  "treated as an output artefact, not as something that must survive the next pipeline run.")
    numbered(doc, "**Informal-labour wage accountability is not addressed.** Workforce research senses presence "
                  + cite("P9", "P10", "P11") + "; nobody models the approval chain that actually settles a "
                  "daily-wage dispute.")
    numbered(doc, "**Vector-native drawings are under-served.** " + rng("R32", "R35") + " assume raster input, "
                  "yet public-works sets are born-digital CAD whose stroke-font lettering is invisible to both "
                  "extraction and OCR.")

    h2(doc, "6.2 Limitations")
    bullet(doc, "**Evidence about F2-F8 is observational.** Those features are described from the deployed "
                "application's screens and the data visible in them, not from their source code. Claims about "
                "them are claims about behaviour; only F1's figures are reproducible from a self-test.")
    bullet(doc, "**F1 is not integrated.** The engine runs locally and does not yet feed the web application; "
                "the \"AI from Document\" action on the Projects screen is the intended seam, still open. Until "
                "it is closed, the platform's lifecycle claim is an architecture, not a delivered path.")
    bullet(doc, "**F1's ground truth is two fields wide.** Accuracy is measured against the only two figures "
                "the portal publishes independently, so the self-test detects *change* in the other thirty-odd "
                "fields, not error. Fifty-seven estimated-cost values still disagree with the portal.")
    bullet(doc, "**Coverage is uneven by document template**; validators catch type errors, not implausibility "
                "(three days on a Rs. 40 crore project passes); and corrigenda are not modelled.")
    bullet(doc, "**Discarding PDF binaries is irreversible** and has already cost this project 197 tenders of "
                "completed work, for a feature later measured at +0.6 fields per tender.")
    bullet(doc, "**Scope honesty.** F1 covers 957 tenders in one cost band, not the 262,550-row register; "
                "41,678 awarded rows remain unlinked; there are no politeness controls on the crawler. The "
                "platform has been exercised by one contracting organisation on one live project, so nothing "
                "here is evidence of multi-tenant behaviour at scale.")
    bullet(doc, "**Survey limitations.** Metadata is registry-verified, but the works themselves were assessed "
                "from abstracts and landing pages rather than replicated; several 2026 citations are preprints "
                "whose peer review is incomplete; and English-language venues are over-represented. Some "
                "capability areas - notably inventory - yielded thin literature at this scale of organisation.")

    h2(doc, "6.3 Conclusion and future work")
    p(doc,
      "The reviewed literature solves most of what this platform needed at the level of individual "
      "capabilities: quantity takeoff " + cite("P4") + ", procure-to-pay analytics " + cite("P5") + ", "
      "workforce monitoring " + cite("P9") + ", invoice automation " + cite("P13") + ", tax digitalisation "
      + cite("P15") + ", multi-tenancy " + cite("P17") + ", access control " + cite("P18") + " and audit "
      "integrity " + cite("P19") + " are all mature fields, and the platform adopts them rather than "
      "reinventing them. Where it contributes is in the joins and at the edges: one approval queue rather than "
      "one per document class; an inventory keyed on the tax classification so three ledgers reconcile without "
      "a mapping; an attendance record built around approval rather than detection; reconciliation that waits "
      "for the bank's own evidence rather than inferring a match; compliance exceptions expressed as actions; "
      "and, above all, a pre-award intelligence engine inside an execution platform, which neither literature "
      "treats as one system.")
    p(doc, "Five extensions follow, in descending order of expected value:")
    numbered(doc, "**Close the F1-to-F2 seam** - route a won tender's already-extracted fields into the project "
                  "record through the \"AI from Document\" path, so value, period, deposits and milestones are "
                  "never re-keyed. This is what turns the lifecycle claim from architecture into product.")
    numbered(doc, "**Outcome models over the linked awarded data** - bidder-count prediction in the manner of "
                  + cite("R42") + ", win-margin distribution and competitiveness by division - feasible only "
                  "because 110,203 rows now carry document identifiers.")
    numbered(doc, "**Clause-level contract risk scoring** over the now-indexed General Conditions of Contract, "
                  "following " + cite("R40", "R41") + ", which is the largest remaining gap between F1 and the "
                  "literature.")
    numbered(doc, "**Exception analytics on the approval queue and the GST reconciler**, in the manner of "
                  + cite("P5") + " - surfacing which approvals stall and which vendors generate repeat "
                  "mismatches, rather than only what is pending.")
    numbered(doc, "**Tamper-evident audit integrity** " + cite("P19", "P3") + ", given that the same records "
                  "underpin statutory filings, and a human-verified fixture for F1 beyond the two "
                  "externally-checkable fields " + cite("R22") + ".")
    p(doc,
      "The broader observation is methodological. Every substantive improvement recorded in F1's history came "
      "from an A/B measurement that disproved something the project believed, and several beliefs survived for "
      "months because they were plausible and untested. The platform features have not yet been subjected to "
      "that discipline - which is itself the most useful thing this survey has to say about them.")

    # ------------------------------------------------------------- references
    h1(doc, "7. References")
    p(doc,
      "All entries verified programmatically on 12 September 2026: arXiv identifiers through the Semantic "
      "Scholar Graph API, DOIs through the Crossref REST API. 69 of 70 resolved; entry [%d] is an OECD report "
      "chapter carrying no DOI." % n("R2"), italic=True, size=8.5)
    for i, (_k, authors, title, venue, url) in enumerate(REFS, 1):
        par = doc.add_paragraph()
        par.paragraph_format.left_indent = Inches(0.32)
        par.paragraph_format.first_line_indent = Inches(-0.32)
        par.paragraph_format.space_after = Pt(2)
        r = par.add_run("[%d] " % i)
        r.bold = True
        r.font.size = Pt(8)
        r = par.add_run("%s, \"%s,\" " % (authors, title))
        r.font.size = Pt(8)
        r = par.add_run(venue + ". ")
        r.italic = True
        r.font.size = Pt(8)
        r = par.add_run(url)
        r.font.size = Pt(7)
        r.font.color.rgb = MUTED

    # -------------------------------------------------------------- appendix
    h1(doc, "Appendix A. Source Verification")
    p(doc,
      "Three scripts accompany this document and reproduce the audit in Section 2.1. *verify_refs.py* resolves "
      "every DOI against Crossref and every arXiv identifier against Semantic Scholar, comparing stored titles "
      "and author surnames with the registry record. *verify_arxiv_batch.py* repeats the arXiv half through the "
      "batch endpoint, which tolerates the request rate that defeats the single-paper endpoint. "
      "*find_ieee.py* and *find_platform_refs.py* query Crossref directly - the second across every platform "
      "capability area - so candidate references arrived as registry records rather than as transcriptions from "
      "a results page.")
    table(doc,
          ["Check", "Registry", "Entries", "Result"],
          [["arXiv identifier resolves", "Semantic Scholar Graph API", "35", "**35 resolved, 0 missing**"],
           ["DOI resolves", "Crossref REST API", "34", "**34 resolved, 0 missing**"],
           ["No registry identifier", "-", "1", "OECD report chapter, cited by institutional author"],
           ["Title matches registry", "both", "70", "70 of 70"],
           ["Author list matches registry", "both", "70", "67 initially; **3 corrected**"],
           ["Publication year", "both", "70", "69 correct; **1 corrected**"]],
          widths=[1.75, 2.0, 0.7, 2.15], font=8)
    caption(doc, "Table 7. Result of the reference audit, 12 September 2026.")
    p(doc,
      "The three corrected entries had carried a publisher or proceedings name where the author list belongs - "
      "a defect invisible to a reader but fatal to anyone trying to find the work. They are the reason this "
      "appendix exists: an unverified citation list is indistinguishable from a fabricated one, and the only "
      "remedy is a check someone else can re-run.")

    doc.save(OUT)
    return OUT


if __name__ == "__main__":
    path = build()
    print("written:", path, os.path.getsize(path), "bytes")
