"""Per-tender dossier: what THIS tender actually says, with every claim sourced.

The bid brief asks the same 44 questions of all 957 tenders and shows a blank
wherever a tender is unusual -- which is exactly where a bid is won or lost. A
dossier works the other way round. It carries only what the documents of one
tender actually contain:

  * categorisation      derived from the work's own description, not a fixed list
  * key figures         only the fields this tender states, each citing the file
                        and page it was read from
  * what is unusual     clauses that are rare across the band and land in a topic
                        that changes a bid (site access, cost exclusions,
                        penalties, clearances, payment, quality, safety)
  * drawings            the tender's own sheets as a thumbnail grid, opening full
                        size, each labelled with file, page, sheet size and
                        whatever its title block says

Nothing here is a template value: a section with no evidence is omitted rather
than shown empty.

Typefaces are system stacks on purpose. These pages are read off a local disk,
often with no network, and a webfont link would silently fall back to Times.

  python cpwd_dossier.py                    tenders that have drawings
  python cpwd_dossier.py --all              every tender
  python cpwd_dossier.py --tender 17334     one tender
  python cpwd_dossier.py --all --no-images  text only -- WARNING: this
                                            overwrites existing dossiers without
                                            their sheets; re-run without it to
                                            restore them
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sqlite3
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_DB = os.path.join(ROOT, "cpwd_output", "cpwd_documents.db")
OUT = os.path.join(ROOT, "cpwd_output", "dossiers")
ASSETS = os.path.join(OUT, "sheets")

# Rendered sheets are capped per dossier: a 174-sheet structural set would make a
# 20 MB page nobody opens. The rest are still listed with their source, so the
# dossier never silently hides that they exist.
MAX_RENDERED = 24
SHEET_PX = 1500
THUMB_PX = 460          # the grid loads these, not the full sheets

# ---------------------------------------------------------------- categorising
# Derived from the work's own name. A work can be several things at once (a
# school *and* a hostel), so every match is reported rather than the first.
WORK_TYPES = [
    ("Hospital / health", r"hospital|health\s*centre|dispensar|medical\s*college|AIIMS|ESIC|\bPHC\b"),
    ("School / educational", r"school|EMRS|kendriya|vidyalaya|navodaya|college|universit|institute|\bIIT\b|\bIIM\b|\bNIT\b|academic|lecture|classroom|laborator"),
    ("Hostel / residential", r"hostel|quarter|housing|residential|\bflats?\b|type[\s-]*[IVX]+|barrack|dormitor"),
    ("Office / administrative", r"office|bhawan|bhavan|headquarter|administrat|secretariat|court|police\s*station"),
    ("Water & sanitation", r"water\s*supply|sewer|drainage|\bSTP\b|\bWTP\b|sanitary|plumbing|tube\s*well|rain\s*water"),
    ("Electrical / E&M", r"electrical|sub[\s-]*station|transformer|\bHT\b|\bLT\b|solar|lighting|lift|elevator|HVAC|air\s*condition"),
    ("Fire fighting", r"fire\s*fight|fire\s*alarm|sprinkler|fire\s*safety"),
    ("Roads & external", r"\broad|pavement|parking|footpath|culvert|boundary\s*wall|fencing|approach"),
    ("Horticulture / landscape", r"horticult|landscap|garden|plantation|lawn|nursery"),
    ("Maintenance / repair", r"maintenance|repair|renovat|upgradat|retrofit|refurbish|restoration|special\s*repair"),
]
_WORK_TYPES = [(n, re.compile(p, re.I)) for n, p in WORK_TYPES]


def work_types(name):
    if not name:
        return []
    return [n for n, rx in _WORK_TYPES if rx.search(name)]


_SH = re.compile(r"\s*\bSH\s*[:.]\s*", re.I)


def split_name(name):
    """(heading, sub-head) -- CPWD writes the whole scope as one string.

    "Construction of Hostel Block (G+4) ... SH: Building portion including
    internal water supply, ..." is a 400-character name; as an <h1> it runs to
    eight lines and buries everything under it. The part before "SH:" names the
    work, which is what a heading is for.
    """
    if not name:
        return "", ""
    parts = _SH.split(name, maxsplit=1)
    head = parts[0].strip(" .,-")
    sub = parts[1].strip() if len(parts) > 1 else ""
    # No sub-head marker, but still too long to be a heading: break at the last
    # sentence-ish boundary inside the first 150 characters.
    if not sub and len(head) > 150:
        cut = max(head.rfind(", ", 0, 150), head.rfind(" including ", 0, 150))
        if cut > 60:
            head, sub = head[:cut].strip(" .,-"), head[cut:].strip(" .,-")
        else:
            head, sub = head[:150].rstrip() + "...", head[150:].strip()
    return head, sub


def clip(text, n):
    """Truncate on a word boundary -- a hard slice left "including street lightin"."""
    text = (text or "").strip()
    if len(text) <= n:
        return text
    cut = text.rfind(" ", 0, n)
    return text[:cut if cut > n * 0.6 else n].rstrip(" ,.;:-") + "…"


def value_band(cr):
    if cr is None:
        return None
    for lo, hi, lab in ((0, 20, "15-20 Cr"), (20, 30, "20-30 Cr"),
                        (30, 40, "30-40 Cr"), (40, 10 ** 9, "40-50 Cr")):
        if lo <= cr < hi:
            return lab
    return None


def money(v):
    try:
        v = float(v)
    except Exception:
        return None
    if v >= 1e7:
        return "Rs {:,.2f} Cr".format(v / 1e7)
    if v >= 1e5:
        return "Rs {:,.2f} L".format(v / 1e5)
    return "Rs {:,.0f}".format(v)


# ------------------------------------------------------------------ data access
FIGURE_ORDER = [
    ("estimated_cost_num", "Estimated cost", money),
    ("earnest_money_num", "Earnest money", money),
    ("emd_pct_of_cost", "EMD as % of cost", lambda v: "{:.2f}%".format(float(v))),
    ("period_of_completion", "Period of completion", str),
    ("bid_submission_deadline", "Bid submission closes", str),
    ("bid_validity", "Bid validity", lambda v: str(v) + " days"),
    ("performance_guarantee", "Performance guarantee", lambda v: str(v) + "%"),
    ("security_deposit", "Security deposit", lambda v: str(v) + "%"),
    ("defect_liability", "Defect liability", str),
    ("mobilization_advance", "Mobilisation advance", str),
    ("clause_10b_ii", "Clause 10B(ii)", str),
    ("price_escalation", "Price escalation (10CC)", str),
    ("delay_penalty_cap", "Delay compensation cap", lambda v: str(v) + "%"),
    ("water_charges_by", "Water charges borne by", str),
    ("milestones_apply", "Milestones", str),
    ("schedule_of_rates", "Schedule of rates", str),
    ("dsc_class", "Digital signature class", str),
]
CATEGORY_FIELDS = [("work_category", "Category"), ("rate_type", "Rate type"),
                   ("bid_system", "Bid system"), ("eligible_class_text", "Eligibility")]
PEOPLE_FIELDS = [("inviting_officer", "Officer inviting bids"),
                 ("engineer_in_charge", "Engineer-in-Charge"),
                 ("accepting_authority", "Accepting authority"),
                 ("invited_by_office", "Office"), ("email", "Email"), ("phone", "Phone")]


def load_tender(con, tid):
    f = {}
    for field, value, uid, page in con.execute(
            "SELECT field, value, doc_uid, page_no FROM tender_fields WHERE tender_id=?", (tid,)):
        if value is None or not str(value).strip():
            continue
        f[field] = {"value": value, "doc_uid": uid, "page": page}
    det = con.execute(
        "SELECT nit, name_of_work, tender_type, bid_type, est_cost, closing, doc_count "
        "FROM tender_detail WHERE tender_id=?", (tid,)).fetchone()
    docs = con.execute(
        "SELECT doc_uid, file_name, n_pages, n_chars, n_scan_pages FROM documents "
        "WHERE tender_id=? ORDER BY n_pages DESC", (tid,)).fetchall()
    return f, det, docs


# -------------------------------------------------------------------- rendering
# Cells the title-block reader picks up when it lands one column off. These are
# the labels themselves, not values: printing them under a heading of the same
# name reads as data when it is not.
TB_LABELS = {"purpose of issue", "released for", "revision suffix", "title",
             "drawing no", "drawing no.", "scale", "date", "rev", "revision",
             "design by", "drawn by", "checked by", "approved by", "north"}


def tb_value(v):
    """A title-block cell, or None when it is really the label next door."""
    v = (v or "").strip().strip(":-.– ").strip()
    if not v or v.lower() in TB_LABELS:
        return None
    return v


def plausible_revision(v):
    """A revision is "0", "R2", "A" -- not "DATE OF ISSUE-" or a project name.

    Same mis-pick as the scale: the reader returns the cell beside the one it
    wanted, which on these sheets is the work's whole name.
    """
    v = (v or "").strip()
    return bool(re.fullmatch(r"(?i)[A-Z]?\d{1,3}[A-Z]?", v) or re.fullmatch(r"(?i)[A-Z]", v))


def plausible_scale(v):
    """Is this title-block cell actually a scale?

    The reader takes whatever sits next to the word, and on a third of sheets
    that is the neighbouring cell instead: NORTH:, LEGEND:-, MINISTRY OF TRIBAL
    AFFAIRS, and on one sheet the Hindi for "date". 163 of 478 extracted values
    were of that kind. A caption could get away with printing them; a row
    labelled "Scale" cannot, so anything that is not scale-shaped is dropped
    rather than shown.
    """
    v = (v or "").strip()
    if not v:
        return False
    if re.fullmatch(r"(?i)n\.?\s?t\.?\s?s\.?", v):
        return True
    if re.search(r"\d\s*[:=]\s*\d", v):
        return True
    return bool(re.fullmatch(r"\d{1,4}", v))


def render_sheets(tid, sheets):
    """Render each sheet at full size and as a grid thumbnail.

    The grid used to load the full 1500px sheets and scale them down in CSS,
    which meant a 24-sheet tender pulled ~5 MB before anything was visible. The
    thumbnails are ~25 KB each, so the grid paints immediately and the full
    sheet is fetched only when one is opened.
    """
    import fitz
    from cpwd_drawing_extract import extract_sheet

    z = os.path.join(ROOT, "cpwd_output", "_pdfs", str(tid), "DocumentsList.zip")
    if not os.path.exists(z):
        return []
    os.makedirs(ASSETS, exist_ok=True)
    try:
        zf = zipfile.ZipFile(z)
    except Exception:
        return []
    names = zf.namelist()
    out, opened = [], {}
    for i, s in enumerate(sheets[:MAX_RENDERED]):
        fn = s["file"]
        member = fn if fn in names else next(
            (n for n in names if os.path.basename(n) == os.path.basename(fn)), None)
        if not member:
            continue
        try:
            if member not in opened:
                if s["kind"] == "image":
                    opened[member] = ("image", zf.read(member))
                else:
                    opened[member] = ("pdf", fitz.open(stream=zf.read(member), filetype="pdf"))
            kind, obj = opened[member]
            rel = "{}_{:03d}.jpg".format(tid, i)
            trel = "{}_{:03d}_t.jpg".format(tid, i)
            dest = os.path.join(ASSETS, rel)
            tdest = os.path.join(ASSETS, trel)
            meta = {}
            import io as _io

            from PIL import Image
            if kind == "image":
                im = Image.open(_io.BytesIO(obj)).convert("RGB")
                im.thumbnail((SHEET_PX, SHEET_PX))
                im.save(dest, "JPEG", quality=74)
            else:
                pg = obj[s["page"] - 1]
                scale = SHEET_PX / max(pg.rect.width, pg.rect.height)
                pg.get_pixmap(matrix=fitz.Matrix(scale, scale)).pil_save(
                    dest, format="JPEG", quality=74)
                try:
                    meta = {k: v for k, v in extract_sheet(pg)["title_block"].items() if v}
                except Exception:
                    meta = {}
            # The thumbnail is downscaled from the file just written, so the
            # full sheet is only rasterised once.
            with Image.open(dest) as full:
                th = full.convert("RGB")
                th.thumbnail((THUMB_PX, THUMB_PX))
                th.save(tdest, "JPEG", quality=70)
            rec = dict(s)
            rec["img"] = "sheets/" + rel
            rec["thumb"] = "sheets/" + trel
            rec["title_block"] = meta
            rec["member"] = member
            out.append(rec)
        except Exception:
            continue
    return out


# ------------------------------------------------------------------------- HTML
# One palette, two themes, no webfonts. The neutrals carry a slight green bias
# toward the accent so they read as chosen rather than as default grey.
CSS = """
:root{
  --paper:#EFF2F1; --surface:#FFFFFF; --sunk:#E4E9E7;
  --ink:#11171A; --muted:#5B6A6B; --rule:#CBD5D2; --rule-strong:#A6B4B1;
  --accent:#1C5B49; --accent-soft:#DDEAE4; --signal:#A8442A;
  --sans:"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif;
  --serif:Georgia,"Iowan Old Style","Times New Roman",serif;
  --mono:"Cascadia Mono",Consolas,ui-monospace,SFMono-Regular,Menlo,monospace;
  --bar:60px;
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --paper:#0D1211; --surface:#151B1A; --sunk:#111716;
    --ink:#E3EAE8; --muted:#8DA09C; --rule:#25302E; --rule-strong:#3A4846;
    --accent:#6BC8A6; --accent-soft:#17302A; --signal:#E0866B;
  }
}
:root[data-theme="dark"]{
  --paper:#0D1211; --surface:#151B1A; --sunk:#111716;
  --ink:#E3EAE8; --muted:#8DA09C; --rule:#25302E; --rule-strong:#3A4846;
  --accent:#6BC8A6; --accent-soft:#17302A; --signal:#E0866B;
}
*{box-sizing:border-box}
/* A class that sets display beats the UA's [hidden] rule on specificity, which
   is how the lightbox rendered over the page on load. */
[hidden]{display:none!important}
html{scroll-behavior:smooth;scroll-padding-top:calc(var(--bar) + 12px)}
body{margin:0;background:var(--paper);color:var(--ink);font:400 16px/1.6 var(--serif)}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
h1,h2,h3,.lbl,dt,th,.btn,.chip,.tag,input,select{font-family:var(--sans)}

/* ---------- top bar: always know where you are and how to get back ---------- */
.topbar{position:sticky;top:0;z-index:30;height:var(--bar);display:flex;
  align-items:center;gap:14px;padding-inline:clamp(12px,3vw,26px);
  background:var(--surface);border-bottom:1px solid var(--rule-strong)}
.topbar .home{font:600 13px/1 var(--sans);letter-spacing:.02em;text-decoration:none;
  color:var(--accent);white-space:nowrap}
.topbar .tid{font:500 12px/1 var(--mono);color:var(--muted);border:1px solid var(--rule);
  padding:5px 8px;border-radius:3px;white-space:nowrap}
.topbar .now{flex:1;min-width:0;font:400 14px/1.35 var(--sans);color:var(--muted);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pager{display:flex;gap:6px}
.btn{display:inline-flex;align-items:center;gap:5px;font:500 13px/1 var(--sans);
  text-decoration:none;color:var(--ink);background:var(--sunk);
  border:1px solid var(--rule);border-radius:4px;padding:8px 11px;white-space:nowrap}
.btn:hover{border-color:var(--rule-strong)}
.btn[aria-disabled="true"]{opacity:.38;pointer-events:none}

.wrap{max-width:900px;margin:0 auto;padding-block:26px 80px;
  padding-inline:clamp(16px,4vw,26px)}
h1{font-size:clamp(21px,3vw,28px);line-height:1.25;font-weight:600;margin:0 0 8px;
  text-wrap:balance}
.meta{margin:6px 0 0;font:400 13px/1.5 var(--mono);color:var(--muted);
  word-break:break-word}
.scope{margin:10px 0 0;color:var(--muted);font-size:15px;max-width:70ch}
.tags{display:flex;flex-wrap:wrap;gap:6px;list-style:none;padding:0;margin:14px 0 0}
.tag{font:500 12.5px/1 var(--sans);color:var(--accent);background:var(--accent-soft);
  border:1px solid var(--rule);border-radius:3px;padding:6px 10px}

/* ---------- contents: a long page needs a way to skip ---------- */
.toc{display:flex;flex-wrap:wrap;gap:6px;margin:22px 0 0;padding:0;list-style:none}
.toc a{font:500 13px/1 var(--sans);text-decoration:none;color:var(--ink);
  background:var(--surface);border:1px solid var(--rule);border-radius:4px;
  padding:8px 11px;display:inline-flex;gap:6px;align-items:baseline}
.toc a:hover{border-color:var(--accent)}
.toc .n{font:500 11.5px/1 var(--mono);color:var(--muted)}

section{margin-top:46px;scroll-margin-top:calc(var(--bar) + 14px)}
h2{font-size:12.5px;letter-spacing:.14em;text-transform:uppercase;color:var(--accent);
  font-weight:600;margin:0;padding-bottom:7px;border-bottom:2px solid var(--accent)}
.note{margin:12px 0 0;color:var(--muted);font-size:14px;max-width:68ch}

table{border-collapse:collapse;width:100%;margin-top:14px;font-size:15px}
th[scope="row"]{text-align:left;font-weight:500;width:38%;padding:9px 14px 9px 0;
  border-bottom:1px solid var(--rule);vertical-align:top;font-size:14.5px}
td{padding:9px 0;border-bottom:1px solid var(--rule);vertical-align:top}
td.val{font:500 15px/1.5 var(--mono);font-variant-numeric:tabular-nums;
  padding-right:14px;width:34%;word-break:break-word}
td.cite{text-align:right}
.prov{font:400 11.5px/1.5 var(--mono);color:var(--muted)}
.prov-derived{color:var(--signal)}

.clauses{display:flex;flex-direction:column;gap:12px;margin-top:16px}
.clause{background:var(--surface);border:1px solid var(--rule);
  border-left:3px solid var(--accent);border-radius:0 4px 4px 0;padding:12px 15px}
.clause header{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:baseline;
  justify-content:space-between;margin-bottom:6px}
.lbl{font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);
  font-weight:600}
.rarity{font:400 11px/1 var(--mono);color:var(--muted)}
.clause p{margin:0 0 8px;font-size:15px;line-height:1.56}
.clause footer{border-top:1px dotted var(--rule);padding-top:6px}

/* ---------- drawings: each sheet beside the information about it ----------
   A bare grid of thumbnails made you open a sheet to find out what it was. The
   sheet and its own facts -- source file, page, sheet size, scale, title block
   -- now sit on one row: readable without a click, and the thumbnail is still
   only ~25 KB. Hover enlarges, click opens full size. */
.sheets{margin-top:16px;display:flex;flex-direction:column;gap:14px}
/* One sheet and, above it, the tender's own lines read off the pages
   around it -- the mirror of the chips beside a figure or clause. */
.sheetitem{display:flex;flex-direction:column}
.relinfo{background:var(--sunk);border:1px solid var(--rule);
  border-bottom:0;border-radius:4px 4px 0 0;padding:8px 12px 9px}
.relinfo .rhead{font:500 10px/1 var(--sans);letter-spacing:.05em;
  text-transform:uppercase;color:var(--muted);margin-bottom:6px}
.relinfo ul{margin:0;padding:0;list-style:none;display:flex;
  flex-direction:column;gap:4px}
.relinfo li{display:grid;grid-template-columns:auto 1fr auto;gap:9px;
  align-items:baseline;font:400 12px/1.5 var(--sans)}
.relinfo .rl{font:500 11.5px/1.5 var(--sans);color:var(--accent);
  white-space:nowrap}
.relinfo .rv{color:var(--ink);min-width:0}
.relinfo li.rcl .rv{color:var(--muted)}
.relinfo .rp{font:400 11px/1.5 var(--mono);color:var(--muted);
  white-space:nowrap}
.relinfo .rmore{display:block;font:400 11px/1.5 var(--mono);color:var(--muted)}
.sheetitem .relinfo + .sheetrow{border-radius:0 0 4px 4px}
@media (max-width:720px){.relinfo li{grid-template-columns:1fr}}
.sheetrow{display:grid;grid-template-columns:210px 1fr;gap:14px;
  background:var(--surface);border:1px solid var(--rule);border-radius:4px;
  overflow:hidden}
.sheetrow:hover{border-color:var(--accent)}
.shot{display:block;background:#fff;border-right:1px solid var(--rule);
  text-decoration:none;color:inherit;position:relative}
.shot img{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;
  background:#fff;max-width:100%}
.shot .zoom{position:absolute;right:5px;bottom:5px;font:500 10px/1 var(--sans);
  letter-spacing:.04em;text-transform:uppercase;color:var(--muted);
  background:rgba(255,255,255,.88);border:1px solid var(--rule);
  border-radius:3px;padding:3px 5px}
.shot:hover .zoom{color:var(--accent);border-color:var(--accent)}
.sheetinfo{padding:10px 12px 11px 0;min-width:0}
.sheetinfo .t{font:500 13px/1.4 var(--sans);color:var(--ink);
  word-break:break-word;margin-bottom:2px}
.sheetinfo .src{font:400 11.5px/1.5 var(--mono);color:var(--muted);
  word-break:break-word}
.sheetinfo dl{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;
  margin:7px 0 0;font:400 11.5px/1.5 var(--mono)}
.sheetinfo dt{color:var(--muted)}
.sheetinfo dd{margin:0;color:var(--ink);word-break:break-word}
.sheetinfo .none{color:var(--muted);font-style:italic}

/* Sheets shown beside a figure or a clause. Deliberately small and labelled:
   the link is "this line was read from a document that also holds these
   sheets", not "this sheet illustrates this line" -- see sheet_chips(). */
.chips{display:flex;align-items:center;gap:5px;flex-wrap:wrap;margin-top:5px}
.chiplbl{font:400 10px/1 var(--sans);letter-spacing:.04em;text-transform:uppercase;
  color:var(--muted);margin-right:1px}
.chip{display:block;width:44px;height:34px;border:1px solid var(--rule);
  border-radius:3px;overflow:hidden;background:#fff;flex:0 0 auto}
.chip img{width:100%;height:100%;object-fit:cover;display:block}
.chip:hover{border-color:var(--accent)}
.chipmore{font:400 10.5px/1 var(--mono);color:var(--muted)}
.clause footer .chips{margin-top:7px}

/* Hover preview. The full sheet is ~1 MB, so its src is set on first hover
   rather than in the markup -- 24 of them in the page would defeat the
   thumbnails entirely. Positioned in JS so it can flip side and stay on
   screen; a pure-CSS popup runs off the edge on the last row. */
.pv{position:fixed;z-index:40;background:#fff;border:1px solid var(--rule-strong);
  border-radius:4px;box-shadow:0 10px 34px rgba(8,12,11,.3);padding:6px;
  pointer-events:none}
.pv img{display:block;max-width:100%;max-height:100%;object-fit:contain}
.pv .pvcap{font:400 11px/1.4 var(--mono);color:var(--muted);padding:5px 3px 1px}
/* the caption's <b> is display:block in the row and inline here, so without
   this the page number collides with the sheet size: "p.133.1x23.4 in" */
.pv .pvcap b{color:var(--ink);font-weight:500;margin-right:10px}
@media (max-width:720px){
  .sheetrow{grid-template-columns:1fr}
  .shot{border-right:0;border-bottom:1px solid var(--rule)}
  .sheetinfo{padding:10px 12px 12px}
  .pv{display:none}
}
.more{margin-top:14px;padding:0;list-style:none;display:grid;
  grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}
.more li{font:400 12px/1.4 var(--mono);color:var(--muted);background:var(--sunk);
  border:1px solid var(--rule);border-radius:3px;padding:7px 9px}

/* ---------- lightbox ---------- */
.lb{position:fixed;inset:0;z-index:50;background:rgba(8,12,11,.93);
  display:flex;flex-direction:column}
.lb img{flex:1;min-height:0;width:100%;object-fit:contain;padding:12px}
.lb .lbbar{display:flex;align-items:center;gap:12px;padding:10px 14px;
  background:var(--surface);border-top:1px solid var(--rule-strong)}
.lb .lbcap{flex:1;min-width:0;font:400 12px/1.5 var(--mono);color:var(--muted)}
.lb .lbcap b{color:var(--ink);font-weight:500;margin-right:10px}

details.docs{margin-top:14px;background:var(--surface);border:1px solid var(--rule);
  border-radius:4px}
details.docs summary{cursor:pointer;padding:11px 14px;font:500 14px/1 var(--sans);
  list-style:none}
details.docs summary::-webkit-details-marker{display:none}
details.docs summary::before{content:"▸ ";color:var(--accent)}
details.docs[open] summary::before{content:"▾ "}
details.docs .body{border-top:1px solid var(--rule);padding:4px 14px 12px}

@media (max-width:600px){
  th[scope="row"]{width:auto;display:block;padding-bottom:2px;border-bottom:0}
  td.val{display:block;width:auto;padding-top:0}
  td.cite{display:block;text-align:left;padding-top:0;padding-bottom:9px}
  .topbar .now{display:none}
}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""

LIGHTBOX_JS = """
(function(){
  var links=[].slice.call(document.querySelectorAll('.shot'));
  if(!links.length)return;
  /* Every .shot opens the lightbox, but a sheet can appear twice -- once in the
     Drawings section and again as a chip beside a figure or clause. The arrow
     keys walk the Drawings section, which holds each sheet exactly once; a chip
     enters that sequence at its own sheet. */
  var seq=[].slice.call(document.querySelectorAll('#drawings .shot'));
  if(!seq.length)seq=links;
  var at={};seq.forEach(function(a,n){at[a.getAttribute('href')]=n;});
  var lb=document.getElementById('lb'),img=document.getElementById('lbimg'),
      cap=document.getElementById('lbcap'),i=0;
  function show(n){
    i=(n+seq.length)%seq.length;
    var a=seq[i];
    img.src=a.getAttribute('href');
    cap.innerHTML=a.getAttribute('data-cap');
    lb.hidden=false;document.body.style.overflow='hidden';
  }
  function hide(){lb.hidden=true;img.src='';document.body.style.overflow='';}
  links.forEach(function(a){a.addEventListener('click',function(e){
    e.preventDefault();
    var h=a.getAttribute('href');
    if(h in at){show(at[h]);}
    else{img.src=h;cap.innerHTML=a.getAttribute('data-cap');
         lb.hidden=false;document.body.style.overflow='hidden';}
  });});
  document.getElementById('lbprev').addEventListener('click',function(){show(i-1);});
  document.getElementById('lbnext').addEventListener('click',function(){show(i+1);});
  document.getElementById('lbclose').addEventListener('click',hide);
  lb.addEventListener('click',function(e){if(e.target===lb)hide();});
  document.addEventListener('keydown',function(e){
    if(lb.hidden)return;
    if(e.key==='Escape')hide();
    else if(e.key==='ArrowLeft')show(i-1);
    else if(e.key==='ArrowRight')show(i+1);
  });

  /* Hover preview. The full sheet is fetched on first hover and then cached by
     the browser; putting 24 of them in the markup would undo the thumbnails.
     Positioned here rather than in CSS so it can flip to the other side and
     stay inside the viewport on the last row of a long page. */
  var pv=document.createElement('div');
  pv.className='pv';pv.hidden=true;
  var pvimg=document.createElement('img'),pvcap=document.createElement('div');
  pvcap.className='pvcap';
  pv.appendChild(pvimg);pv.appendChild(pvcap);document.body.appendChild(pv);
  var hoverTimer=null;

  function place(a){
    var GAP=14,PAD=12;
    var w=Math.min(600,window.innerWidth-2*PAD),
        h=Math.min(560,window.innerHeight-2*PAD);
    pv.style.width=w+'px';
    pvimg.style.maxHeight=(h-34)+'px';
    var r=a.getBoundingClientRect(),
        right=r.right+GAP,left=r.left-GAP-w,x;
    if(right+w<=window.innerWidth-PAD)x=right;
    else if(left>=PAD)x=left;
    else x=Math.max(PAD,Math.min(window.innerWidth-w-PAD,r.left));
    var y=r.top+r.height/2-h/2;
    y=Math.max(PAD,Math.min(window.innerHeight-h-PAD,y));
    pv.style.left=Math.round(x)+'px';pv.style.top=Math.round(y)+'px';
  }
  function preview(a){
    if(!lb.hidden)return;              /* the lightbox is already open */
    var full=a.getAttribute('href');
    if(pvimg.getAttribute('src')!==full)pvimg.src=full;
    pvcap.innerHTML=a.getAttribute('data-cap');
    pv.hidden=false;place(a);
  }
  links.forEach(function(a){
    a.addEventListener('mouseenter',function(){
      clearTimeout(hoverTimer);
      hoverTimer=setTimeout(function(){preview(a);},120);
    });
    a.addEventListener('mouseleave',function(){
      clearTimeout(hoverTimer);pv.hidden=true;
    });
  });
  window.addEventListener('scroll',function(){pv.hidden=true;},{passive:true});
})();
"""


def esc(s):
    return html.escape(str(s), quote=True)


def sheet_facts(s):
    """(title, source line, [(label, value)]) for one sheet, filtered."""
    tb = s.get("title_block") or {}
    src = "{} &middot; p.{}".format(esc(os.path.basename(s["member"])), s["page"])
    t = tb_value(tb.get("title"))
    title = esc(t)[:90] if t else         esc(os.path.splitext(os.path.basename(s["member"]))[0])[:90]
    facts = []
    dno = tb_value(tb.get("drawing_no"))
    if dno and re.search(r"\d", dno):
        facts.append(("Drawing no", esc(dno)[:60]))
    rev = tb_value(tb.get("revision"))
    if rev and plausible_revision(rev):
        facts.append(("Revision", esc(rev)[:30]))
    if plausible_scale(tb.get("scale")):
        facts.append(("Scale", esc(tb["scale"].strip())[:40]))
    if s.get("w_in"):
        facts.append(("Sheet", "{}&times;{} in".format(s["w_in"], s["h_in"])))
    if s.get("paths"):
        facts.append(("Geometry", "{:,} paths".format(s["paths"])))
    return title, src, facts


def sheet_caption(s):
    """The caption the hover preview and the lightbox share."""
    title, src, facts = sheet_facts(s)
    bits = ["{}: {}".format(k.lower(), v) for k, v in facts
            if k in ("Sheet", "Geometry", "Drawing no", "Scale")]
    return "<b>{}</b>{}".format(src, " &middot; ".join([title] + bits))


MAX_CHIPS = 3
CHIP_WINDOW = 20        # pages either side of the cited page


def sheet_chips(by_doc, fn, page):
    """Sheets sitting within a few pages of the line this was read from.

    Only proximity inside one document is defensible. Text gives nothing: no
    clause in the corpus contains an extracted drawing number (0 of 1,660) and
    exactly one names a sheet title. Document alone gives too much -- 45% of
    clauses cite a file that holds sheets, but the median clause is 88 pages
    from the nearest one, so every clause in a big NIT ends up showing the same
    three thumbnails, which is repetition rather than information.

    Within +/-20 pages the sheet is in the same annexure as the line, which is a
    claim the page numbers actually support. That fires for 158 clauses and 96
    figures across 52 of the 105 tenders that have drawings. Everything else
    gets nothing rather than a guess.
    """
    if not fn or not page:
        return ""
    near = [s for s in by_doc.get(os.path.basename(fn), [])
            if s.get("page") and abs(s["page"] - page) <= CHIP_WINDOW]
    if not near:
        return ""
    near.sort(key=lambda s: abs(s["page"] - page))
    shown = near[:MAX_CHIPS]
    chips = "".join(
        '<a class="shot chip" href="{}" data-cap="{}">'
        '<img src="{}" alt="Sheet from {} page {}" loading="lazy" decoding="async">'
        '</a>'.format(esc(s["img"]), s["_cap"], esc(s.get("thumb") or s["img"]),
                      esc(os.path.basename(s["member"])), s["page"])
        for s in shown)
    rest = len(near) - len(shown)
    more = '<span class="chipmore">+{}</span>'.format(rest) if rest > 0 else ""
    return ('<div class="chips"><span class="chiplbl">sheets on nearby pages</span>'
            '{}{}</div>'.format(chips, more))


MAX_RELATED = 4


def assign_related(items, rendered):
    """Give each tender line to the one sheet it sits nearest to.

    The mirror of sheet_chips(): there a clause points at nearby sheets, here a
    sheet carries the lines read off the pages around it. Same +/-20 page rule
    and the same reason -- no clause names a sheet, and "same document" averages
    88 pages, so only adjacency inside a document means anything.

    Assigning rather than matching matters. Sheets often run consecutively, so a
    clause on p.43 is within twenty pages of the sheets on p.43, p.44 and p.45
    alike, and simply listing every match printed the same four clauses above
    each of them. Each line now appears once, above its nearest sheet.
    """
    out = {}
    if not rendered:
        return out
    for kind, lbl, val, fn, pg in items:
        best = None
        for n, sh in enumerate(rendered):
            if os.path.basename(sh["member"]) != fn or not sh.get("page"):
                continue
            d = abs(sh["page"] - pg)
            if d <= CHIP_WINDOW and (best is None or d < best[0]):
                best = (d, n)
        if best:
            out.setdefault(best[1], []).append((best[0], kind, lbl, val, pg))
    return out


def related_block(assigned, n):
    """The block printed above sheet number `n`."""
    near = assigned.get(n)
    if not near:
        return ""
    near.sort(key=lambda r: (r[0], r[2]))
    # Two clauses can share their opening 150 characters -- the quote is cut for
    # display, so both lines read identically. Show such a line once.
    seen, uniq = set(), []
    for r in near:
        key = (r[2], r[3])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    near = uniq
    lis = "".join(
        '<li class="{}"><span class="rl">{}</span>'
        '<span class="rv">{}</span><span class="rp">p.{}</span></li>'.format(
            kind, lbl, val, pg)
        for _d, kind, lbl, val, pg in near[:MAX_RELATED])
    rest = len(near) - MAX_RELATED
    more = '<li class="rmore">+{} more on nearby pages</li>'.format(rest) if rest > 0 else ""
    return ('<div class="relinfo"><div class="rhead">Read from pages around this '
            'sheet</div><ul>{}{}</ul></div>'.format(lis, more))


def src_line(names, uid, page):
    if uid is None:
        return '<div class="prov prov-derived">derived - not read off a page</div>'
    fn = names.get(uid, "doc {}".format(uid))
    p = ", p.{}".format(page) if page else ""
    return '<div class="prov">{}{}</div>'.format(esc(os.path.basename(fn)), p)


def build(tid, f, det, docs, sheets, salient, names, prev_id, next_id, n_sheets):
    nit, name, ttype, btype, est, closing, dcount = (det or (None,) * 7)
    name = name or (f.get("name_of_work_pdf") or {}).get("value") or "Tender {}".format(tid)
    cr = None
    try:
        cr = float(f.get("estimated_cost_num", {}).get("value", est or 0)) / 1e7
    except Exception:
        pass

    # CPWD names carry the whole scope in one string, separated by "SH:"
    # (sub-head). Read at 28px that is an eight-line heading. The head is the
    # work; the sub-head is what it includes, and belongs in the line below.
    head, sub = split_name(name)

    o = ['<meta charset="utf-8">'
         '<meta name="viewport" content="width=device-width,initial-scale=1">'
         '<title>Tender {} - {}</title><style>{}</style>'.format(
             esc(tid), esc(head[:60]), CSS)]

    # ---- sticky bar
    prev_a = ('<a class="btn" href="{}.html">&lsaquo; Prev</a>'.format(esc(prev_id))
              if prev_id else '<span class="btn" aria-disabled="true">&lsaquo; Prev</span>')
    next_a = ('<a class="btn" href="{}.html">Next &rsaquo;</a>'.format(esc(next_id))
              if next_id else '<span class="btn" aria-disabled="true">Next &rsaquo;</span>')
    o.append('<header class="topbar"><a class="home" href="index.html">&larr; All tenders</a>'
             '<span class="tid">{}</span><span class="now">{}</span>'
             '<nav class="pager">{}{}</nav></header>'.format(
                 esc(tid), esc(head[:110]), prev_a, next_a))

    o.append('<div class="wrap">')
    o.append("<h1>{}</h1>".format(esc(head)))
    bits = [b for b in ("NIT {}".format(nit) if nit else None,
                        (f.get("invited_by_office") or {}).get("value"),
                        "closes {}".format(closing) if closing else None) if b]
    if bits:
        o.append('<p class="meta">{}</p>'.format(esc(" · ".join(str(b) for b in bits))))
    if sub:
        o.append('<p class="scope">{}</p>'.format(esc(sub)))

    tags = work_types(name) + [t for t in (value_band(cr), ttype, btype) if t]
    for fld, _ in CATEGORY_FIELDS:
        if fld in f:
            tags.append(str(f[fld]["value"]))
    seen, uniq = set(), []
    for t in tags:
        k = str(t).strip().lower()
        if k and k not in seen:
            seen.add(k)
            uniq.append(t)
    if uniq:
        o.append('<ul class="tags">{}</ul>'.format(
            "".join('<li class="tag">{}</li>'.format(esc(t)) for t in uniq)))

    # ---- build the sections, then a contents strip from whatever exists
    rendered = [s for s in sheets if s.get("img")]
    # Index the rendered sheets by the document they came out of, so a figure or
    # a clause can show the sheets that live in the same file.
    by_doc = {}
    # The tender's own lines, so a sheet can show what was read near it.
    related = []
    for s_ in rendered:
        s_["_cap"] = sheet_caption(s_)
        by_doc.setdefault(os.path.basename(s_["member"]), []).append(s_)

    figrows = []
    for fld, label, fmt in FIGURE_ORDER:
        if fld not in f:
            continue
        try:
            shown = fmt(f[fld]["value"])
        except Exception:
            shown = str(f[fld]["value"])
        figrows.append('<tr><th scope="row">{}</th><td class="val">{}</td>'
                       '<td class="cite">{}{}</td></tr>'.format(
                           esc(label), esc(shown),
                           src_line(names, f[fld]["doc_uid"], f[fld]["page"]),
                           sheet_chips(by_doc, names.get(f[fld]["doc_uid"]),
                                       f[fld]["page"])))
        _fn = names.get(f[fld]["doc_uid"])
        if _fn and f[fld].get("page"):
            related.append(("rfig", esc(label), esc(shown),
                            os.path.basename(_fn), f[fld]["page"]))
    people = [(l, f[fld]) for fld, l in PEOPLE_FIELDS if fld in f]

    toc = []
    if figrows:
        toc.append(('#states', 'Figures', len(figrows)))
    if people:
        toc.append(('#who', 'Who', len(people)))
    if salient:
        toc.append(('#specific', 'Specific clauses', len(salient)))
    if n_sheets:
        toc.append(('#drawings', 'Drawings', n_sheets))
    if docs:
        toc.append(('#docs', 'Documents', len(docs)))
    if toc:
        o.append('<ul class="toc">{}</ul>'.format("".join(
            '<li><a href="{}">{} <span class="n">{}</span></a></li>'.format(h, t, n)
            for h, t, n in toc)))

    if figrows:
        o.append('<section id="states"><h2>What this tender states</h2>'
                 '<table><tbody>{}</tbody></table></section>'.format("".join(figrows)))

    if people:
        o.append('<section id="who"><h2>Who</h2><table><tbody>{}</tbody></table>'
                 '</section>'.format("".join(
                     '<tr><th scope="row">{}</th><td class="val">{}</td>'
                     '<td class="cite">{}</td></tr>'.format(
                         esc(l), esc(d["value"]), src_line(names, d["doc_uid"], d["page"]))
                     for l, d in people)))

    for c in salient:
        if c.get("file") and c.get("page"):
            related.append(("rcl", esc(c["topics"][0]), esc(c["text"])[:150],
                            os.path.basename(c["file"]), c["page"]))

    if salient:
        cl = "".join(
            '<article class="clause"><header><span class="lbl">{}</span>'
            '<span class="rarity">in {} of 957 tenders</span></header><p>{}</p>'
            '<footer>{}{}</footer></article>'.format(
                esc(c["topics"][0]), c["df"], esc(c["text"]),
                src_line(names, c["doc_uid"], c["page"]),
                sheet_chips(by_doc, c.get("file"), c.get("page")))
            for c in salient)
        o.append('<section id="specific"><h2>Specific to this tender</h2>'
                 '<p class="note">Clauses that appear in few other tenders in the band and '
                 'bear on cost, access or risk. Quoted from this tender\'s own text. Topic '
                 'assignment is pattern-based and lands in the wrong bucket roughly one time '
                 'in eight.</p><div class="clauses">{}</div></section>'.format(cl))

    if n_sheets:
        o.append('<section id="drawings"><h2>Drawings</h2>')
        more = ""
        if n_sheets > len(rendered):
            more = " Showing {} of them; the rest are listed below.".format(len(rendered))
        o.append('<p class="note">{} sheet(s), identified by CAD geometry rather than by '
                 'file name. Each sheet is shown beside what is known about it. Hover a '
                 'sheet to enlarge it, click to open it full size; arrow keys move between '
                 'them.{}</p>'.format(n_sheets, more))
        if rendered:
            rows = []
            assigned = assign_related(related, rendered)
            for _n, s in enumerate(rendered):
                title, src, facts = sheet_facts(s)
                dl = "".join("<dt>{}</dt><dd>{}</dd>".format(k, v) for k, v in facts)
                if not dl:
                    dl = '<dt>&nbsp;</dt><dd class="none">no title block read</dd>'
                rows.append(
                    '<div class="sheetitem">'
                    '{}'
                    '<div class="sheetrow">'
                    '<a class="shot" href="{}" data-cap="{}">'
                    '<img src="{}" alt="Sheet from {} page {}" loading="lazy" '
                    'decoding="async"><span class="zoom">open</span></a>'
                    '<div class="sheetinfo"><div class="t">{}</div>'
                    '<div class="src">{}</div><dl>{}</dl></div>'
                    '</div></div>'.format(
                        related_block(assigned, _n),
                        esc(s["img"]), s["_cap"], esc(s.get("thumb") or s["img"]),
                        esc(os.path.basename(s["member"])), s["page"],
                        title, src, dl))
            o.append('<div class="sheets">{}</div>'.format("".join(rows)))
        rest = [s for s in sheets if not s.get("img")]
        if rest:
            o.append('<ul class="more">{}</ul>'.format("".join(
                '<li>{} &middot; p.{}</li>'.format(
                    esc(os.path.basename(s["file"])), s["page"]) for s in rest)))
        o.append("</section>")

    if docs:
        rows = "".join(
            '<tr><th scope="row">{}</th><td class="val">{} pp</td>'
            '<td class="cite"><span class="prov">{} chars{}</span></td></tr>'.format(
                esc(os.path.basename(fn)), "{:,}".format(np_ or 0),
                "{:,}".format(nc or 0), ", {} scanned".format(nsc) if nsc else "")
            for _u, fn, np_, nc, nsc in docs)
        o.append('<section id="docs"><h2>Documents read</h2>'
                 '<details class="docs"{}><summary>{} file(s), {} pages</summary>'
                 '<div class="body"><table><tbody>{}</tbody></table></div></details>'
                 '</section>'.format(" open" if len(docs) <= 12 else "",
                         len(docs),
                         "{:,}".format(sum(d[2] or 0 for d in docs)), rows))

    o.append("</div>")

    if rendered:
        o.append('<div class="lb" id="lb" hidden><img id="lbimg" alt="">'
                 '<div class="lbbar"><span class="lbcap" id="lbcap"></span>'
                 '<button class="btn" id="lbprev">&lsaquo; Prev</button>'
                 '<button class="btn" id="lbnext">Next &rsaquo;</button>'
                 '<button class="btn" id="lbclose">Close</button></div></div>')
        o.append("<script>{}</script>".format(LIGHTBOX_JS))
    return "\n".join(o)


# ------------------------------------------------------------------------ index
INDEX_JS = """
(function(){
  var q=document.getElementById('q'),rows=[].slice.call(
        document.querySelectorAll('#grid tbody tr')),
      count=document.getElementById('count'),
      chips=[].slice.call(document.querySelectorAll('.chip')),
      sel=new Set();
  function apply(){
    var t=q.value.trim().toLowerCase(),n=0;
    rows.forEach(function(r){
      var okText=!t||r.dataset.search.indexOf(t)>-1;
      var okChip=true;
      sel.forEach(function(c){
        if(c==='drawings'){if(+r.dataset.sheets===0)okChip=false;}
        else if(r.dataset.types.indexOf('|'+c+'|')===-1)okChip=false;
      });
      var show=okText&&okChip;
      r.hidden=!show; if(show)n++;
    });
    count.textContent=n+' of '+rows.length+' tenders';
  }
  q.addEventListener('input',apply);
  chips.forEach(function(c){c.addEventListener('click',function(){
    var k=c.dataset.key;
    if(sel.has(k)){sel.delete(k);c.setAttribute('aria-pressed','false');}
    else{sel.add(k);c.setAttribute('aria-pressed','true');}
    apply();
  });});
  var tb=document.querySelector('#grid tbody'),dir={};
  [].slice.call(document.querySelectorAll('#grid th[data-sort]')).forEach(function(th){
    th.addEventListener('click',function(){
      var k=th.dataset.sort,num=th.dataset.num==='1';
      dir[k]=!dir[k];var s=dir[k]?1:-1;
      rows.sort(function(a,b){
        var x=a.dataset[k],y=b.dataset[k];
        if(num){return (parseFloat(x||0)-parseFloat(y||0))*s;}
        return x.localeCompare(y)*s;
      });
      rows.forEach(function(r){tb.appendChild(r);});
    });
  });
  apply();
})();
"""

INDEX_CSS = """
.controls{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:20px 0 0}
#q{flex:1;min-width:230px;font:400 15px/1.3 var(--sans);color:var(--ink);
  background:var(--surface);border:1px solid var(--rule-strong);border-radius:4px;
  padding:11px 13px}
#q::placeholder{color:var(--muted)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 0;padding:0;list-style:none}
.chip{font:500 12.5px/1 var(--sans);color:var(--ink);background:var(--surface);
  border:1px solid var(--rule);border-radius:3px;padding:7px 11px;cursor:pointer}
.chip[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);
  color:var(--surface)}
#count{margin:14px 0 0;font:400 13px/1 var(--mono);color:var(--muted)}
#grid{margin-top:10px;font-size:14.5px}
#grid th{position:sticky;top:var(--bar);z-index:10;background:var(--paper);
  text-align:left;font:600 11px/1 var(--sans);letter-spacing:.11em;
  text-transform:uppercase;color:var(--muted);padding:10px 10px 10px 0;
  border-bottom:1px solid var(--rule-strong)}
#grid th[data-sort]{cursor:pointer}
#grid th[data-sort]:hover{color:var(--accent)}
#grid td{padding:10px 10px 10px 0;border-bottom:1px solid var(--rule);
  vertical-align:top}
#grid td.n{font:500 14px/1.4 var(--mono);font-variant-numeric:tabular-nums;
  text-align:right;padding-right:14px;white-space:nowrap}
#grid td:first-child{text-align:left;padding-right:18px}
#grid th:first-child{padding-right:18px}
#grid td.work a{text-decoration:none;color:var(--ink);font-weight:500}
#grid td.work a:hover{color:var(--accent)}
#grid td.work .t{display:block;font:400 11.5px/1.5 var(--mono);color:var(--muted);
  margin-top:3px}
#grid tr:hover td{background:var(--surface)}
.idhead{max-width:68ch}
@media (max-width:760px){ #grid .hide-sm{display:none} }
"""


def build_index(rows, totals):
    """rows: (tid, name, n_sheets, n_clauses, n_fields, cr, types)"""
    types = {}
    for _t, _n, _s, _c, _f, _cr, tp in rows:
        for x in tp:
            types[x] = types.get(x, 0) + 1
    chips = ['<li><button class="chip" data-key="drawings" aria-pressed="false">'
             'Has drawings ({})</button></li>'.format(
                 sum(1 for r in rows if r[2]))]
    for name, n in sorted(types.items(), key=lambda kv: -kv[1]):
        chips.append('<li><button class="chip" data-key="{}" aria-pressed="false">'
                     '{} ({})</button></li>'.format(esc(name), esc(name), n))

    body = []
    for tid, name, ns, nc, nf, cr, tp in rows:
        search = " ".join([str(tid), name or "", " ".join(tp)]).lower()
        body.append(
            '<tr data-search="{}" data-types="|{}|" data-sheets="{}" data-clauses="{}" '
            'data-cost="{}" data-tid="{}" data-name="{}">'
            '<td class="n"><a href="{}.html">{}</a></td>'
            '<td class="work"><a href="{}.html">{}</a>'
            '<span class="t">{}</span></td>'
            '<td class="n hide-sm">{}</td><td class="n">{}</td>'
            '<td class="n hide-sm">{}</td><td class="n hide-sm">{}</td></tr>'.format(
                esc(search), esc("|".join(tp)), ns, nc, cr or 0, esc(tid),
                esc((name or "")[:80].lower()),
                esc(tid), esc(tid), esc(tid), esc(clip(name, 118)),
                esc(" · ".join(tp[:3])),
                "{:,.1f}".format(cr) if cr else "",
                ns or "", nc or "", nf))

    return (
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>CPWD Tender Dossiers</title><style>{css}{icss}</style>'
        '<header class="topbar"><span class="home">CPWD tender dossiers</span>'
        '<span class="now">{tot}</span></header>'
        '<div class="wrap" style="max-width:1100px">'
        '<h1>{n} tenders, read end to end</h1>'
        '<p class="scope idhead">Every figure in a dossier cites the file and page it was '
        'read from. Search by work, tender id or category; filter with the chips; click a '
        'column heading to sort.</p>'
        '<div class="controls"><input id="q" type="search" placeholder="Search work, '
        'tender id or category..." autocomplete="off"></div>'
        '<ul class="chips">{chips}</ul>'
        '<p id="count"></p>'
        '<table id="grid"><thead><tr>'
        '<th data-sort="tid" data-num="1">Tender</th>'
        '<th data-sort="name">Work</th>'
        '<th class="n hide-sm" data-sort="cost" data-num="1">Cr</th>'
        '<th class="n" data-sort="sheets" data-num="1">Sheets</th>'
        '<th class="n hide-sm" data-sort="clauses" data-num="1">Clauses</th>'
        '<th class="n hide-sm">Fields</th>'
        '</tr></thead><tbody>{body}</tbody></table></div>'
        '<script>{js}</script>'
    ).format(css=CSS, icss=INDEX_CSS, tot=esc(totals), n=len(rows),
             chips="".join(chips), body="".join(body), js=INDEX_JS)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tender")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--no-images", action="store_true",
                    help="skip rendering sheets -- overwrites existing dossiers "
                         "without them")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--index-only", action="store_true",
                    help="rewrite index.html from the database without touching "
                         "the dossier pages or re-rendering any sheet")
    ap.add_argument("--drawings",
                    default=os.path.join(ROOT, "cpwd_output", "drawings_final.json"))
    ap.add_argument("--salient",
                    default=os.path.join(ROOT, "cpwd_output", "salient.json"))
    a = ap.parse_args()

    draw = json.load(open(a.drawings)) if os.path.exists(a.drawings) else {}
    sal = json.load(open(a.salient)) if os.path.exists(a.salient) else {}
    con = sqlite3.connect("file:{}?mode=ro".format(DOCS_DB), uri=True)

    if a.tender:
        ids = [a.tender]
    elif a.all:
        ids = [str(r[0]) for r in con.execute(
            "SELECT DISTINCT tender_id FROM documents ORDER BY tender_id")]
    else:
        ids = sorted(draw, key=lambda t: -len(draw[t]))
    if a.limit:
        ids = ids[:a.limit]

    # Prev/Next follow the order the index presents: most drawings first, so
    # paging through the set walks the tenders worth looking at.
    order = sorted(ids, key=lambda t: (-len(draw.get(t, [])), t))
    pos = {t: i for i, t in enumerate(order)}

    os.makedirs(OUT, exist_ok=True)
    index = []
    for n, tid in enumerate(ids, 1):
        f, det, docs = load_tender(con, tid)
        if not f and not det:
            continue
        names = {uid: fn for uid, fn, _a, _b, _c in docs}
        raw = draw.get(tid, [])
        sheets = raw
        if raw and not a.no_images and not a.index_only:
            sheets = render_sheets(tid, raw) + raw[MAX_RENDERED:]
        if a.index_only:
            sheets = raw
        i = pos.get(tid, 0)
        page = None if a.index_only else build(tid, f, det, docs, sheets, sal.get(tid, []), names,
                     order[i - 1] if i > 0 else None,
                     order[i + 1] if i + 1 < len(order) else None,
                     len(raw))
        if page is not None:
            with open(os.path.join(OUT, "{}.html".format(tid)), "w",
                      encoding="utf-8") as fh:
                fh.write(page)
        nm = (det[1] if det else None) or "Tender {}".format(tid)
        cr = None
        try:
            cr = float(f.get("estimated_cost_num", {}).get("value",
                                                           (det[4] if det else 0) or 0)) / 1e7
        except Exception:
            pass
        tp = work_types(nm)
        vb = value_band(cr)
        if vb:
            tp = tp + [vb]
        index.append((tid, nm, len(raw), len(sal.get(tid, [])), len(f), cr, tp))
        if n % 50 == 0:
            print("  {}/{} dossiers".format(n, len(ids)), flush=True)

    index.sort(key=lambda r: (-r[2], r[0]))
    d = sqlite3.connect("file:{}?mode=ro".format(DOCS_DB), uri=True)
    totals = "{:,} documents · {:,} pages · {:,} sourced values".format(
        d.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
        d.execute("SELECT COUNT(*) FROM doc_pages").fetchone()[0],
        d.execute("SELECT COUNT(*) FROM tender_fields").fetchone()[0])
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(build_index(index, totals))
    if a.index_only:
        print("rewrote index.html for {} tenders -> {}".format(len(index), OUT))
    else:
        print("wrote {} dossiers -> {}".format(len(index), OUT))


if __name__ == "__main__":
    main()
