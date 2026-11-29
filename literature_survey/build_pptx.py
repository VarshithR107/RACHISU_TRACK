# -*- coding: utf-8 -*-
"""Build the presentation deck for the Rachisu Track literature survey.

Visual language follows the reference deck supplied by the user: near-black
ground, large thin centred all-caps sans titles, white serif body set justified.
Fourteen slides; the reviewed papers are confined to two of them.

Run:  python build_pptx.py
Out:  Literature_Survey_Presentation.pptx
"""
import os

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

from refs import n as refno

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Literature_Survey_Presentation.pptx")

W, H = Inches(13.333), Inches(7.5)
BG = RGBColor(0x17, 0x17, 0x18)
PANEL = RGBColor(0x21, 0x21, 0x23)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BODY = RGBColor(0xEC, 0xEC, 0xEE)
DIM = RGBColor(0xA8, 0xA8, 0xAE)
ACCENT = RGBColor(0xF2, 0x6B, 0x1F)
DEEP = RGBColor(0x7A, 0x2E, 0x06)

SANS = "Arial"
SERIF = "Times New Roman"

MARGIN = Inches(0.85)
CONTENT_W = W - 2 * MARGIN

prs = Presentation()
prs.slide_width, prs.slide_height = W, H
BLANK = prs.slide_layouts[6]


# ------------------------------------------------------------------ primitives
def fill_rect(slide, x, y, w, h, color, shape=MSO_SHAPE.RECTANGLE):
    sh = slide.shapes.add_shape(shape, x, y, w, h)
    sh.shadow.inherit = False
    sh.fill.solid()
    sh.fill.fore_color.rgb = color
    sh.line.fill.background()
    return sh


def new_slide(title=None):
    s = prs.slides.add_slide(BLANK)
    fill_rect(s, 0, 0, W, H, BG)
    if title:
        tb = s.shapes.add_textbox(MARGIN, Inches(0.28), CONTENT_W, Inches(1.0))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = title.upper()
        r.font.size = Pt(38)
        r.font.name = SANS
        r.font.bold = False
        r.font.color.rgb = WHITE
    return s


def body_frame(s, top=Inches(1.5), bottom=Inches(0.4), left=MARGIN, width=None):
    tb = s.shapes.add_textbox(left, top, width or CONTENT_W, H - top - bottom)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    return tf


def para(tf, text, size=17, color=BODY, bold=False, italic=False, font=SERIF,
         align=PP_ALIGN.JUSTIFY, space_before=0, space_after=8, first=False, bullet=None):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.space_before = Pt(space_before)
    p.space_after = Pt(space_after)
    if bullet:
        r = p.add_run()
        r.text = bullet + "   "
        r.font.size = Pt(size)
        r.font.name = font
        r.font.color.rgb = ACCENT
    for i, seg in enumerate(text.split("**")):
        if not seg:
            continue
        r = p.add_run()
        r.text = seg
        r.font.size = Pt(size)
        r.font.name = font
        r.font.bold = bold or (i % 2 == 1)
        r.font.italic = italic
        r.font.color.rgb = color
    return p


def bullets(s, items, size=17, top=Inches(1.6), space_after=11, align=PP_ALIGN.JUSTIFY):
    tf = body_frame(s, top=top)
    for i, it in enumerate(items):
        para(tf, it, size=size, first=(i == 0), space_after=space_after, bullet="•", align=align)
    return tf


def two_col(s, left_head, left_items, right_head, right_items, size=14, top=Inches(1.55)):
    gap = Inches(0.45)
    cw = (CONTENT_W - gap) / 2
    for idx, (head, items) in enumerate(((left_head, left_items), (right_head, right_items))):
        tf = body_frame(s, top=top, left=MARGIN + idx * (cw + gap), width=cw)
        para(tf, head.upper(), size=15, color=ACCENT, bold=True, font=SANS,
             align=PP_ALIGN.LEFT, first=True, space_after=12)
        for it in items:
            para(tf, it, size=size, space_after=9, bullet="•")


# ===================================================================== slides
# --- 1. title ---------------------------------------------------------------
s = prs.slides.add_slide(BLANK)
fill_rect(s, 0, 0, W, H, BG)
fill_rect(s, 0, 0, Inches(0.14), H, ACCENT)
fill_rect(s, Inches(0.62), Inches(6.28), Inches(0.62), Inches(0.62), ACCENT, MSO_SHAPE.OVAL)
fill_rect(s, Inches(12.18), Inches(1.32), Inches(0.34), Inches(0.34), DEEP, MSO_SHAPE.OVAL)
fill_rect(s, Inches(12.62), Inches(6.62), Inches(0.2), Inches(0.2), ACCENT, MSO_SHAPE.OVAL)
fill_rect(s, Inches(1.5), Inches(1.15), Inches(10.3), Inches(0.012), RGBColor(0x45, 0x45, 0x48))

tb = s.shapes.add_textbox(Inches(1.5), Inches(1.72), Inches(10.3), Inches(2.6))
tf = tb.text_frame
tf.word_wrap = True
para(tf, "Rachisu Track: An Integrated Digital Operations Platform "
         "for Construction Contracting",
     size=38, color=WHITE, bold=True, font=SERIF, align=PP_ALIGN.CENTER, first=True, space_after=18)

tb = s.shapes.add_textbox(Inches(1.5), Inches(4.35), Inches(10.3), Inches(2.2))
tf = tb.text_frame
tf.word_wrap = True
para(tf, "A Literature Survey Across the Full Contract Lifecycle — from Pre-Award Tender "
         "Intelligence to Execution, Payment and Statutory Compliance",
     size=18, color=BODY, font=SERIF, align=PP_ALIGN.CENTER, first=True, space_after=20)
para(tf, "70 works reviewed  ·  2023 – 2026  ·  69% published 2025 – 2026  ·  14 IEEE",
     size=14, color=DIM, font=SANS, align=PP_ALIGN.CENTER, space_after=6)
para(tf, "arXiv  ·  IEEE Xplore  ·  ACM  ·  Elsevier  ·  Emerald  ·  ASCE  ·  MDPI  ·  OECD",
     size=13, color=DIM, font=SANS, align=PP_ALIGN.CENTER, space_after=6)

# --- 2. introduction --------------------------------------------------------
s = new_slide("Introduction")
tf = body_frame(s, top=Inches(1.6))
para(tf, "Construction contracting is unusual in how far apart its software is spread. A contractor discovers "
         "work on a government tender portal, prices it in a spreadsheet, runs the site on paper or messaging "
         "apps, keeps accounts in a separate ledger package, and reconciles tax in a third system. The same "
         "fact is re-keyed at every boundary, and no single record survives end to end.",
     size=16.5, first=True, space_after=15)
para(tf, "Rachisu Track collapses that chain into one record. It is a deployed, multi-tenant platform covering "
         "project master, procurement and approvals, inventory, attendance and payroll, expenses, payments, "
         "ledger, GST reconciliation and audit — carrying a live Rs. 40.73 crore project, 244 recorded payments "
         "worth about Rs. 5.23 crore, 29 inventory groups worth about Rs. 2.68 crore, and Rs. 27.5 lakh of "
         "input tax credit under reconciliation.", size=16.5, space_after=15)
para(tf, "One stage sits upstream of all of it. Every capability above presupposes a contract that already "
         "exists. The platform's pre-award tender intelligence engine closes that gap — and because it is the "
         "feature with the least prior art and the most measured evidence, this survey examines it in the "
         "greatest depth.", size=16.5, space_after=0)

# --- 3. platform feature map ------------------------------------------------
s = new_slide("Platform Feature Map")
FEATURES = [
    ("F1", "Tender Intelligence", "Reads the public tender record and scores it", True),
    ("F2", "Project Master", "Project, client, tender value, cost baseline", False),
    ("F3", "Procurement & Approvals", "PO, GRN and one queue across six object types", False),
    ("F4", "Inventory", "HSN-keyed materials, issue to workers, returns", False),
    ("F5", "Attendance & Payroll", "Daily batches, wage approval, weekly payment", False),
    ("F6", "Payments & Ledger", "FIFO invoice allocation, UTR from bank e-mail", False),
    ("F7", "GST & Compliance", "GSTR-2B reconciliation as actions, GSTR-1", False),
    ("F8", "Platform Foundations", "Multi-tenancy, roles, audit trail, feature flags", False),
]
gap = Inches(0.22)
cw = (CONTENT_W - gap * 3) / 4
for i, (code, name, desc, hero) in enumerate(FEATURES):
    r_, c_ = divmod(i, 4)
    x = MARGIN + c_ * (cw + gap)
    y = Inches(1.68) + r_ * (Inches(1.72) + gap)
    box = fill_rect(s, x, y, cw, Inches(1.72), DEEP if hero else PANEL, MSO_SHAPE.ROUNDED_RECTANGLE)
    try:
        box.adjustments[0] = 0.07
    except (IndexError, AttributeError):
        pass
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(0.16)
    para(tf, code, size=13, color=ACCENT if hero else DIM, bold=True, font=SANS,
         align=PP_ALIGN.CENTER, first=True, space_after=3)
    para(tf, name, size=15, color=WHITE, bold=True, font=SERIF, align=PP_ALIGN.CENTER, space_after=5)
    para(tf, desc, size=11.5, color=BODY if hero else DIM, font=SERIF,
         align=PP_ALIGN.CENTER, space_after=0)
tf = body_frame(s, top=Inches(5.4), bottom=Inches(0.3))
para(tf, "F2–F8 are deployed and carrying live data. F1 is complete and self-checking but still runs as a "
         "separate engine — wiring it into the Projects screen's \"AI from Document\" action is the open seam, "
         "and the highest-value next step.",
     size=14, color=BODY, first=True, align=PP_ALIGN.CENTER)

# --- 4-5. literature survey -------------------------------------------------
SURVEY_A = [
    (refno("P1"), "Synergy Between Integrated Project Delivery and Digital Management Platforms",
     "Eng. Construction & Architectural Mgmt., 2026",
     "Argues the delivery model and the platform must be designed together, since a platform imposed on a "
     "fragmented delivery structure merely digitises the fragmentation. Addresses tier-one firms, not the "
     "contracting SME."),
    (refno("P2"), "Leveraging Construction Site Data for Business Intelligence Using Enterprise Digital Twins",
     "Construction Research Congress, ASCE, 2026",
     "Finds the obstacle to site-data business intelligence in UK contractors is not sensing but the absence of "
     "a coherent organisational data model. Presumes a digital-twin stack this platform does not have."),
    (refno("P3"), "SME-ERP-X: An Integrated AI/ML–Tamper-Evident Audit Ledger–Digital Twin ERP Architecture for SMEs",
     "IEEE SIST, 2026",
     "The closest published analogue to this platform's intent, with an explicit financial feasibility analysis. "
     "Its audit ledger is cryptographically tamper-evident; this platform's audit trail is not."),
    (refno("P4"), "BIM-Based Quantity Takeoff: Current State and Future Opportunities",
     "Automation in Construction, 2024",
     "Finds quantity takeoff still bounded by model quality and classification consistency rather than "
     "algorithms. Presumes a BIM model — this platform bids on published bills of quantities instead."),
    (refno("P5"), "Mining Patterns for Proactive Management of Procure-to-Pay Exceptions",
     "IEEE ICDMW, 2024",
     "Recognises that in procure-to-pay the exceptions, not the happy path, are the work. This platform's "
     "approval queue shows what is pending but does not yet mine which approvals habitually stall."),
    (refno("P9"), "Advancing Construction Site Workforce Safety Monitoring Through BIM and Computer Vision",
     "Automation in Construction, 2024",
     "Infers worker presence automatically from cameras. Produces evidence about who was on site; a wage "
     "dispute instead turns on what was agreed and approved."),
]

SURVEY_B = [
    (refno("P13"), "Enhancing Invoice Processing Automation Through DevOps Methodologies and Machine Learning",
     "Systems, MDPI, 2025",
     "Treats the payables pipeline as software to be operated rather than a model to be trained — the same "
     "stance this platform takes. Does not address reconciliation against an external banking source."),
    (refno("P14"), "VLM-APMatch: A Vision-Language Framework for Cross-Document Matching in Accounts Payable",
     "IEEE ICADEIS, 2026",
     "Matches payment to invoice by document content. This platform instead waits for the bank's own "
     "confirmation e-mail and attaches the UTR — evidence rather than inference, where the source exists."),
    (refno("P15"), "Digital Compliance and Revenue Buoyancy Under India's Goods and Services Tax, 2017–2024",
     "Cogent Social Sciences, 2026",
     "Shows GST digitisation changed compliance behaviour, not merely its recording. Analyses the regime; does "
     "not address which of several hundred reconciliation mismatches a contractor should act on first."),
    (refno("P19"), "Rethinking Tamper-Evident Logging: A High-Performance, Co-Designed Auditing System",
     "ACM CCS, 2025",
     "Attacks the usual objection that audit integrity costs too much throughput to deploy. This platform's "
     "audit trail records actions for review but is not cryptographically tamper-evident — a named gap."),
    (refno("R11"), "Docling: An Efficient Open-Source Toolkit for AI-Driven Document Conversion",
     "arXiv, 2025",
     "Establishes the debuggable pipeline architecture the tender engine adopts for reading tender documents. "
     "Assumes the source document is retained rather than discarded after extraction."),
    (refno("R25"), "Beyond Logprobs: A Multi-Signal Confidence Engine for Document Field Extraction",
     "arXiv, 2026",
     "Grounds confidence in two structurally different readings, routing low-confidence values to review. "
     "Assumes no external source of truth exists — the tender engine has one, and lets it always win."),
]


def survey_slide(title, entries):
    s = new_slide(title)
    tf = body_frame(s, top=Inches(1.4), bottom=Inches(0.25))
    for i, (num, name, venue, desc) in enumerate(entries):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_before = Pt(0)
        p.space_after = Pt(2)
        for txt, sz, fnt, bold, col in (
                ("[%d]  " % num, 13.5, SERIF, True, ACCENT),
                (name, 13.5, SERIF, True, WHITE),
                ("   (%s)" % venue, 11.5, SANS, False, DIM)):
            r = p.add_run()
            r.text = txt
            r.font.size = Pt(sz)
            r.font.name = fnt
            r.font.bold = bold
            r.font.color.rgb = col
        para(tf, desc, size=12, color=BODY, space_after=12)
    return s


survey_slide("Literature Survey  (1 of 2)", SURVEY_A)
survey_slide("Literature Survey  (2 of 2)", SURVEY_B)

# --- 6. research gap --------------------------------------------------------
s = new_slide("Research Gap")
bullets(s, [
    "**The seam between capabilities is unstudied.** The literature argues for integration and separately "
    "optimises each capability, but nothing measures what integration is actually worth — whether a fact "
    "captured once and carried forward reduces error or cost.",
    "**Pre-award is absent from construction platform research.** Tender discovery is studied as procurement "
    "policy, never as a capability belonging inside a contractor's own operating system.",
    "**Acquisition economics are unmodelled.** Web-agent research optimises client-side reasoning cost; the "
    "real ceiling on this portal is server-side serialisation — eight browser tabs measured slower than four.",
    "**Benchmarks report gains, never costs.** A feature that costs 35% of throughput for 3.5% more extracted "
    "values is indistinguishable from a free improvement.",
    "**Calibration assumes no external oracle, and provenance durability is unstudied** — provenance is treated "
    "as an output artefact, not as something that must survive the next pipeline run.",
    "**Informal-labour wage accountability is not addressed.** Workforce research senses presence; nobody "
    "models the approval chain that actually settles a daily-wage dispute.",
], size=15, top=Inches(1.58), space_after=13)

# --- 7. problem statement ---------------------------------------------------
s = new_slide("Problem Statement")
bullets(s, [
    "**The contract lifecycle is fragmented across tools** — discovery, estimation, execution, payment and tax "
    "compliance live in separate systems, so the same fact is re-keyed at every boundary.",
    "**The pre-award end is barely served.** Tenders are published rather than distributed; the facts that "
    "decide a bid sit inside bundles that routinely exceed 300 pages.",
    "**Site reality is recorded informally.** Daily-wage attendance, material issues and petty expenses are "
    "captured on paper, then reconstructed later — which is where leakage and disputes originate.",
    "**Money moves faster than its paperwork.** A bank transfer, the invoice it settles and the tax credit it "
    "carries arrive through three channels at three different times.",
    "**Compliance is periodic but the evidence is continuous.** GSTR-2B reconciliation fails at filing time on "
    "transactions recorded months earlier.",
    "**Wrong data is worse than missing data.** A confidently incorrect value propagates into a bid, a payment "
    "or a return — and every figure must be traceable to its source.",
], size=15, top=Inches(1.58), space_after=13)

# --- 8. objectives ----------------------------------------------------------
s = new_slide("Objectives")
bullets(s, [
    "Hold the whole contract lifecycle — discovery through compliance — against a single project record, so a "
    "fact entered once is never re-keyed.",
    "Read the public tender record automatically, at a scope bounded by what the business can actually bid on, "
    "and publish it as structured evidence rather than as documents.",
    "Attach a confidence score and a source citation to every machine-extracted value, cross-checked against an "
    "independent source wherever one exists.",
    "Route every consequential change — expense, vendor, PO, goods receipt, worker, attendance — through one "
    "approval queue with an auditable decision.",
    "Reconcile money automatically where the evidence allows: invoices against payments, bank credits against "
    "recorded transfers, purchase bills against GSTR-2B.",
    "Express compliance exceptions as actions a person can take, not statuses they must interpret.",
    "Keep the platform multi-tenant, role-scoped and fully audited, so one deployment can serve several legal "
    "entities without leakage.",
], size=15, top=Inches(1.5), space_after=10)

# --- 9. methodology ---------------------------------------------------------
s = new_slide("Proposed Methodology")
STAGES = [
    ("1. Discover", "Harvest the CPWD tender register, bound it in code to the cost band actually bid on, and "
                    "open each tender's documents by replaying the portal's own form POST."),
    ("2. Read & score", "Extract text and table geometry, OCR only classified scan pages, resolve ~35 fields "
                        "with type validators, and score each value against the portal's published figures."),
    ("3. Qualify", "Publish dossiers and bid briefs in which every value carries a confidence band and the "
                   "document and page it came from, so an estimator can check the claim."),
    ("4. Set up", "On award, seed the project master with the extracted value, period, deposits and milestones "
                  "rather than re-keying them."),
    ("5. Execute", "Run procurement, goods receipt, HSN-keyed inventory and daily attendance batches through "
                   "one approval queue spanning six object types."),
    ("6. Settle", "Allocate vendor payments to outstanding invoices first-in-first-out, and auto-fill the UTR "
                  "when the bank's own confirmation e-mail is ingested by a scheduled job."),
    ("7. Comply & audit", "Reconcile purchase bills against GSTR-2B, classify every mismatch into an action, "
                          "and record the whole chain in a tenant-scoped audit trail."),
]
tf = body_frame(s, top=Inches(1.5))
for i, (head, desc) in enumerate(STAGES):
    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
    p.alignment = PP_ALIGN.JUSTIFY
    p.space_after = Pt(9)
    for txt, sz, bold, col in ((head + " : ", 14.5, True, WHITE), (desc, 14, False, BODY)):
        r = p.add_run()
        r.text = txt
        r.font.size = Pt(sz)
        r.font.name = SERIF
        r.font.bold = bold
        r.font.color.rgb = col

# --- 10. feature spotlight --------------------------------------------------
s = new_slide("Feature Spotlight: F1 Tender Intelligence")
STATS = [("262,550", "tender register rows"), ("957", "tenders in the Rs. 15–50 Cr band"),
         ("253,450", "pages read and indexed"), ("566 M", "characters of document text"),
         ("22,455", "scored field values"), ("92.5%", "of values name their source page"),
         ("93.6% / 96.6%", "agreement with the portal's\npublished cost / deposit figures"),
         ("0", "unreadable documents (was 34)")]
gap = Inches(0.25)
cw = (CONTENT_W - gap * 3) / 4
for i, (val, label) in enumerate(STATS):
    r_, c_ = divmod(i, 4)
    x = MARGIN + c_ * (cw + gap)
    y = Inches(1.75) + r_ * (Inches(1.5) + gap)
    box = fill_rect(s, x, y, cw, Inches(1.5), PANEL, MSO_SHAPE.ROUNDED_RECTANGLE)
    try:
        box.adjustments[0] = 0.06
    except (IndexError, AttributeError):
        pass
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    para(tf, val, size=25, color=ACCENT, bold=True, font=SANS,
         align=PP_ALIGN.CENTER, first=True, space_after=4)
    para(tf, label, size=11.5, color=DIM, font=SANS, align=PP_ALIGN.CENTER, space_after=0)
tf = body_frame(s, top=Inches(5.32), bottom=Inches(0.3))
para(tf, "No annotated corpus exists for CPWD works tenders, so this one was built without human labels. The "
         "portal's two independently published figures — estimated cost and earnest money — serve as an external "
         "check on every tender, and a frozen fixture of 30 tenders and 695 values guards against regression.",
     size=14, color=BODY, first=True, align=PP_ALIGN.CENTER)

# --- 11. existing vs new ----------------------------------------------------
s = new_slide("What Exists vs What Is New")
two_col(s,
        "Adopted from existing work",
        ["The **integrated-platform thesis** itself [%d]–[%d]" % (refno("P1"), refno("P3")),
         "**Procure-to-pay process framing** [%d], [%d]" % (refno("P5"), refno("P7")),
         "**Accounts-payable matching** concepts [%d], [%d]" % (refno("P13"), refno("P14")),
         "**GST digital-compliance regime** [%d], [%d]" % (refno("P15"), refno("P16")),
         "**Multi-tenant SaaS** architecture [%d]; **RBAC** [%d]" % (refno("P17"), refno("P18")),
         "**PyMuPDF, RapidOCR, SQLite FTS5/BM25** for F1 [%d], [%d], [%d]"
         % (refno("R11"), refno("R16"), refno("R30")),
         "**Confidence banding and provenance** as trust primitives [%d]–[%d]"
         % (refno("R24"), refno("R29"))],
        "Newly implemented here",
        ["**One approval queue across six object types** — organised by the reviewer's job, not the document's "
         "lifecycle",
         "**HSN-keyed inventory** — stock, POs and GST returns reconcile on the tax key, with no mapping table",
         "**Approved attendance batches, not sensed presence** — the artefact a wage dispute actually turns on",
         "**UTR auto-filled from the bank's own e-mail** — evidence rather than inference",
         "**GST mismatches classified into actions**, not statuses, each with a count and a value",
         "**A pre-award engine inside an execution platform** — neither literature treats these as one system",
         "**F1's twelve measured contributions** — per-field source arbitration, external-source primacy, "
         "provenance that survives re-extraction, zero-crawl linkage, executable invariants"],
        size=13, top=Inches(1.5))

# --- 12. key results --------------------------------------------------------
s = new_slide("Key Results")
tf = body_frame(s, top=Inches(1.5))
para(tf, "Every substantive improvement in the tender engine came from a measurement that disproved something "
         "the project already believed.", size=15, color=DIM, italic=True, first=True,
     align=PP_ALIGN.CENTER, space_after=16)
RESULTS = [
    ("“A table hit is exact — never overwrite it with a guess”",
     "False for money. Regex-first beats table-first at identical coverage", "cost 84.8% → 93.6%"),
    ("“Portal disagreements are genuine document discrepancies”",
     "Half right: true for deposits (slab caps), parse errors for cost", "deposit 95.2% → 96.6%"),
    ("“The awarded list needs a full re-crawl to get document IDs”",
     "False. Stable key; NIT and cost agree 100% over 110,203 rows", "110,203 rows, 0 crawled"),
    ("“Table extraction was transformative (7 → 32 fields)”",
     "Confounded comparison. A clean A/B gives 238 against 230 values", "+3.5%, at −35% speed"),
    ("“More workers and more tabs mean more throughput”",
     "Memory-bandwidth and server bound: 14 workers < 8, and 8 tabs < 4", "scope, not concurrency"),
    ("“Provenance can be backfilled later”",
     "The next re-extraction writes NULL straight over it", "must run inside extraction"),
]
for belief, finding, effect in RESULTS:
    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.LEFT
    p.space_after = Pt(1)
    r = p.add_run()
    r.text = belief
    r.font.size = Pt(13.5)
    r.font.name = SERIF
    r.font.italic = True
    r.font.color.rgb = DIM

    p = tf.add_paragraph()
    p.alignment = PP_ALIGN.LEFT
    p.space_after = Pt(12)
    for txt, fnt, bold, col in (("→   ", SANS, False, ACCENT), (finding + "   ", SERIF, False, BODY),
                                ("[ %s ]" % effect, SANS, True, ACCENT)):
        r = p.add_run()
        r.text = txt
        r.font.size = Pt(13.5)
        r.font.name = fnt
        r.font.bold = bold
        r.font.color.rgb = col

# --- 13. scope and limitations ----------------------------------------------
s = new_slide("Scope and Limitations")
two_col(s,
        "Scope",
        ["Eight features spanning the full contract lifecycle, F2–F8 deployed and carrying live data",
         "F1: 957 opened tenders in the Rs. 15–50 crore band — not the full 262,550-row register",
         "~35 commercial fields per tender, each scored and, in 92.5% of cases, page-attributed",
         "One approval queue, HSN-keyed inventory, FIFO payment allocation, GSTR-2B reconciliation",
         "Multi-tenant with roles, audit trail, feature flags and storage accounting"],
        "Limitations",
        ["**F1 is not yet integrated** — the engine runs separately, so the lifecycle claim is an architecture, "
         "not yet a delivered path",
         "**Evidence about F2–F8 is observational** — described from the deployed screens, not from source; only "
         "F1's figures come from a self-test",
         "**F1's ground truth is two fields wide**; 57 estimated-cost values still disagree with the portal",
         "**No BIM or automated quantity takeoff**, no exception analytics on the approval queue",
         "**The audit trail is not cryptographically tamper-evident**, though it underpins statutory filings",
         "**One organisation, one live project** — nothing here is evidence of multi-tenant behaviour at scale"],
        size=13, top=Inches(1.5))

# --- 14. conclusion ---------------------------------------------------------
s = new_slide("Conclusion")
tf = body_frame(s, top=Inches(1.7))
para(tf, "The reviewed literature solves most of what this platform needed at the level of individual "
         "capabilities — quantity takeoff, procure-to-pay analytics, workforce monitoring, invoice automation, "
         "tax digitalisation, multi-tenancy, access control and audit integrity are all mature fields, and the "
         "platform adopts them rather than reinventing them.",
     size=16.5, first=True, space_after=15)
para(tf, "Where it contributes is in the joins and at the edges: one approval queue rather than one per "
         "document class; an inventory keyed on the tax classification so three ledgers reconcile without a "
         "mapping; an attendance record built around approval rather than detection; reconciliation that waits "
         "for the bank's own evidence rather than inferring a match; compliance exceptions expressed as actions; "
         "and a pre-award intelligence engine inside an execution platform, which neither literature treats as "
         "one system.", size=16.5, space_after=15)
para(tf, "The immediate next step is to close the seam between them — routing a won tender's already-extracted "
         "fields into the project record — which is what turns the lifecycle claim from an architecture into a "
         "product.", size=16.5, space_after=0)

prs.save(OUT)
print("written:", OUT, os.path.getsize(OUT), "bytes,", len(prs.slides._sldIdLst), "slides")
