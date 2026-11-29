"""
Read the information off CPWD tender drawing sheets.

CPWD drawings arrive as vector CAD exports, not scans. Every label, dimension,
level and title-block field is real text at a real coordinate -- 1,030 spans on
a single A0 elevation sheet in the sample. cpwd_docs_fetch.py already pulls that
text, but flattens it into reading order, which for a drawing is no order at
all: "3300" arrives with no indication of which wall it dimensions, and the
drawing number sits in the same undifferentiated blob as a material note.

This module keeps the geometry. It reads a page's spans with their positions,
sizes and rotations, and recovers:

    title block   drawing no, revision, scale, date, drawn/checked/approved,
                  project, client, consultant -- the sheet's identity
    levels        +600FFL GROUND FLOOR ... +26700FFL MUMTY FLOOR
    revisions     the revision schedule, with dates
    dimensions    numeric callouts, with orientation and position retained
    notes         the general-notes block

The title block is the highest-value target: it carries the drawing's identity
and status ("GOOD FOR CONSTRUCTION" vs "FOR APPROVAL"), which is what tells a
bidder whether the design is settled or still moving.

Nothing here is OCR. On a vector sheet OCR would be strictly worse -- it
rasterises text that is already exact and re-guesses it.
"""

from __future__ import annotations

import re
from collections import Counter

# Title-block labels seen on CPWD and consultant sheets. Matching is on a
# normalised form (letters only), so "DRG. NO.-" and "DRAWING NO :" both hit.
TITLE_LABELS = {
    "drgno": "drawing_no", "drawingno": "drawing_no", "dwgno": "drawing_no",
    "rev": "revision", "revno": "revision", "revision": "revision",
    "scale": "scale", "date": "date",
    "drawn": "drawn_by", "drawnby": "drawn_by",
    "checked": "checked_by", "checkedby": "checked_by",
    "approved": "approved_by", "approvedby": "approved_by",
    "designed": "designed_by",
    "project": "project", "client": "client", "title": "title",
    "designconsultant": "consultant", "consultant": "consultant",
    "leadarchitect": "lead_architect", "projectarchitect": "project_architect",
    "sheetno": "sheet_no", "drawingtitle": "title",
}

# Drawing status checkboxes: which one is ticked changes what the sheet means.
STATUS_TERMS = [
    "good for construction", "for construction", "for approval",
    "approval only", "general arrangement", "for advance copy",
    "for tender", "preliminary", "not for construction",
]

LEVEL_RE = re.compile(r"([+-]\s?\d{2,5})\s*(?:FFL|F\.F\.L\.?|LVL)?", re.I)
DIM_RE = re.compile(r"^\d{2,6}$")
SCALE_RE = re.compile(r"\b1\s*:\s*\d{1,5}\b")
DATE_RE = re.compile(r"\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b")


def _norm(s: str) -> str:
    """Label form used for matching: letters only, lowercased."""
    return re.sub(r"[^a-z]", "", (s or "").lower())


def spans(page) -> list[dict]:
    """Every text span on the page, with position, size and rotation.

    Rotation matters: on the sample sheet 91 of 1,030 spans are rotated 90
    degrees. Those are the vertical dimension strings, and flattening them into
    reading order is exactly how the information gets lost."""
    out = []
    for b in page.get_text("dict")["blocks"]:
        if b.get("type") != 0:
            continue
        for line in b["lines"]:
            dx, dy = line.get("dir", (1.0, 0.0))
            rot = 0 if abs(dy) < 0.5 else (90 if dy < 0 else 270)
            for s in line["spans"]:
                t = (s.get("text") or "").strip()
                if not t:
                    continue
                x0, y0, x1, y1 = s["bbox"]
                out.append({"text": t, "x": x0, "y": y0, "x1": x1, "y1": y1,
                            "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2,
                            "size": round(s.get("size", 0), 1), "rot": rot})
    return out


# A CAD export leaks the draughtsman's local file path into the sheet (the
# logo's source, typically). It is never a field value, and being physically
# near an empty label it is exactly what a nearest-neighbour search grabs.
JUNK_VALUE_RE = re.compile(r"(^[\\/]{2})|([A-Za-z]:\\)|(\.(jpg|png|dwg|pdf|bmp)$)", re.I)

# Fields written as a stacked paragraph rather than one cell value. "title" is
# deliberately NOT here: it is a single line, and gathering it greedily swallows
# the whole lower title block.
MULTILINE_FIELDS = {"project", "client", "consultant"}


def _value_for(label: dict, cand: list[dict], multiline: bool = False) -> str | None:
    """The value belonging to a title-block label.

    Title blocks are ruled grids, so the value sits either immediately right of
    the label in the same cell row, or directly beneath it. Prefer the right-hand
    neighbour, which is the commoner layout, and fall back to below.

    multiline gathers the whole stacked block: a project name runs to three
    lines ("PROPOSED 500 CAPACITY" / "GIRLS' HOSTEL (G+6) AT" / "...ROURKELA."),
    and taking only the nearest span truncates it mid-sentence."""
    h = max(label["y1"] - label["y"], 1.0)
    ok = lambda s: not JUNK_VALUE_RE.search(s["text"])
    right = [s for s in cand
             if ok(s) and s["x"] >= label["x1"] - 1
             and abs(s["cy"] - label["cy"]) < h * 0.9
             and s["x"] - label["x1"] < h * 42]
    if right and not multiline:
        return min(right, key=lambda s: s["x"])["text"]
    below = [s for s in cand
             if ok(s) and s["y"] >= label["y1"] - 1
             and abs(s["cx"] - label["cx"]) < h * 14
             and s["y"] - label["y1"] < h * (9 if multiline else 3.5)]
    if not below:
        return min(right, key=lambda s: s["x"])["text"] if right else None
    below.sort(key=lambda s: (s["y"], s["x"]))
    if not multiline:
        return below[0]["text"]
    # Keep consecutive lines: stop at the first vertical gap wider than a line,
    # which is where the cell ends and the next field begins.
    out, prev = [below[0]], below[0]
    for s in below[1:]:
        # Stop at a vertical gap (end of cell) or at the next field's label --
        # otherwise "PROJECT" runs on and absorbs "CLIENT:-" and everything after.
        if s["y"] - prev["y1"] > h * 1.6 or _norm(s["text"]) in TITLE_LABELS:
            break
        out.append(s)
        prev = s
    return " ".join(s["text"] for s in out)


def title_block(sp: list[dict], page_rect) -> dict:
    """Label/value pairs from the sheet's title block.

    Scanning the whole page rather than assuming a corner: the block is usually
    bottom-right, but consultants place it down the right edge or along the
    bottom too, and a wrong assumption silently returns nothing."""
    out: dict[str, str] = {}
    horiz = [s for s in sp if s["rot"] == 0]
    for s in horiz:
        key = TITLE_LABELS.get(_norm(s["text"]))
        if not key or key in out:
            continue
        v = _value_for(s, [c for c in horiz if c is not s],
                       multiline=key in MULTILINE_FIELDS)
        if v and _norm(v) not in TITLE_LABELS:   # don't pair a label to a label
            out[key] = v

    blob = " ".join(s["text"] for s in horiz)
    if "scale" not in out:
        m = SCALE_RE.search(blob)
        if m:
            out["scale"] = m.group(0).replace(" ", "")
    low = blob.lower()
    hits = [t for t in STATUS_TERMS if t in low]
    if hits:
        out["status_terms_present"] = "; ".join(sorted(set(hits)))
    return out


def text_layer_gaps(sp: list[dict], page) -> dict:
    """What is on this sheet that text extraction cannot see.

    CAD sheets mix two kinds of lettering. TrueType text exports as real glyphs
    and extracts exactly. SHX stroke fonts -- AutoCAD's native lettering -- export
    as bare line segments, so the words are visibly on the page and completely
    absent from the text layer. On the sample A0 sheet the entire drawing-status
    block ("FOR APPROVAL ONLY" / "GOOD FOR CONSTRUCTION") and the revision-table
    headers are stroked, and none of it appears in the 1,030 extracted spans.

    Worse, the fact those labels exist to convey -- WHICH status box is ticked --
    is a filled rectangle. It is not text in any font, so no extractor will ever
    read it; only a vision pass or dedicated geometry analysis will.

    So this returns a per-sheet verdict rather than a silent partial result. A
    sheet whose scaffolding words are missing has stroked lettering, and its
    extraction must be reported as incomplete rather than passed off as whole."""
    low = " ".join(s["text"] for s in sp).lower()
    # Words every title block contains. Their absence is the tell.
    scaffold = {"rev": "rev" in low or "revision" in low,
                "date": "date" in low,
                "description": "descr" in low,
                "drawing_for": "drawing for" in low}
    missing = [k for k, present in scaffold.items() if not present]
    status_known = any(t in low for t in STATUS_TERMS)
    try:
        n_ops = len(page.get_drawings())
    except Exception:
        n_ops = 0
    stroked = bool(missing) or not status_known
    return {
        "stroke_font_text_likely": stroked,
        "missing_scaffold_labels": missing,
        "approval_status_readable": status_known,
        "drawing_ops": n_ops,
        "needs_vision_pass": stroked,
        "why": ("part of the lettering is CAD stroke-font vector paths, and the "
                "status checkbox is geometry; neither is recoverable as text"
                if stroked else
                "all expected title-block lettering is present as real text"),
    }


def levels(sp: list[dict]) -> list[dict]:
    """Floor levels: the +NNNN marks and the storey each names.

    The level value and its name are separate spans sitting side by side
    ("+7200FFL" next to "SECOND FLOOR"), so the name is recovered by
    proximity rather than by parsing one string."""
    out, seen = [], set()
    for s in sp:
        m = LEVEL_RE.fullmatch(s["text"].replace(" ", "")) or \
            LEVEL_RE.match(s["text"].replace(" ", ""))
        if not m:
            continue
        try:
            mm = int(m.group(1).replace(" ", ""))
        except ValueError:
            continue
        if not (-30000 <= mm <= 200000):
            continue
        h = max(s["y1"] - s["y"], 1.0)
        near = [c for c in sp
                if c is not s and c["rot"] == s["rot"]
                and abs(c["cy"] - s["cy"]) < h * 1.6
                and 0 < abs(c["cx"] - s["cx"]) < h * 30
                and re.search(r"[A-Za-z]{3}", c["text"])]
        name = (min(near, key=lambda c: abs(c["cx"] - s["cx"]))["text"]
                if near else None)
        key = (mm, _norm(name or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append({"level_mm": mm, "name": name,
                    "x": round(s["cx"], 1), "y": round(s["cy"], 1)})
    return sorted(out, key=lambda d: d["level_mm"])


def revisions(sp: list[dict]) -> list[dict]:
    """Revision schedule rows: a date with its description on the same line.

    Revision history is the cheapest signal that a design is still moving --
    a sheet revised twice in six months is not settled."""
    out = []
    for s in sp:
        if s["rot"] != 0 or not DATE_RE.fullmatch(s["text"].strip()):
            continue
        h = max(s["y1"] - s["y"], 1.0)
        row = [c for c in sp
               if c is not s and c["rot"] == 0
               and abs(c["cy"] - s["cy"]) < h * 1.2
               and c["x"] > s["x1"]
               and len(c["text"]) > 8]
        row.sort(key=lambda c: c["x"])
        out.append({"date": s["text"].strip(),
                    "description": " ".join(c["text"] for c in row[:4]) or None})
    return out


def dimensions(sp: list[dict]) -> dict:
    """Dimension callouts, kept with orientation.

    Returned as a summary rather than a raw list: on a single sheet these run to
    hundreds of values, and what is actually useful downstream is the set of
    distinct dimensions and how often each recurs (a repeated 3300 is a typical
    floor-to-floor, a lone 23700 an overall height)."""
    vals = [int(s["text"]) for s in sp if DIM_RE.fullmatch(s["text"])]
    vals = [v for v in vals if 50 <= v <= 500000]
    c = Counter(vals)
    return {"n_dimensions": len(vals),
            "distinct": len(c),
            "most_common": [{"mm": v, "count": n} for v, n in c.most_common(12)],
            "max_mm": max(vals) if vals else None}


def notes(sp: list[dict]) -> list[str]:
    """The general-notes block -- units, whether the drawing may be scaled, who
    to tell about discrepancies. Short, and it governs how every other number on
    the sheet is read."""
    horiz = sorted([s for s in sp if s["rot"] == 0], key=lambda s: (s["y"], s["x"]))
    out: list[str] = []
    anchor = None
    for s in horiz:
        t = s["text"].strip()
        if anchor is None:
            if _norm(t).startswith("notes"):
                anchor = s
            continue
        # Notes are a left-aligned column directly under the heading. Anything
        # that breaks that column is a different part of the sheet -- without
        # this the walk runs on into elevation callouts ("Chajja projection").
        h = max(s["y1"] - s["y"], 1.0)
        if abs(s["x"] - anchor["x"]) > h * 12 or s["y"] - anchor["y"] > h * 30:
            break
        # A level mark or storey name that happens to share the notes column is
        # not a note. Real note lines are prose and run long; storey labels
        # ("MUMTY FLOOR") are short, so length is the cheap discriminator.
        if LEVEL_RE.fullmatch(t.replace(" ", "")) or len(t) < 15:
            continue
        out.append(t)
        if len(out) >= 12:
            break
    return out


def extract_sheet(page) -> dict:
    """Everything recoverable from one drawing sheet."""
    sp = spans(page)
    r = page.rect
    return {
        "width_in": round(r.width / 72.0, 1),
        "height_in": round(r.height / 72.0, 1),
        "n_spans": len(sp),
        "n_rotated_spans": sum(1 for s in sp if s["rot"]),
        "title_block": title_block(sp, r),
        "text_layer": text_layer_gaps(sp, page),
        "levels": levels(sp),
        "revisions": revisions(sp),
        "dimensions": dimensions(sp),
        "notes": notes(sp),
    }


if __name__ == "__main__":
    import argparse
    import json

    import fitz

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pdf")
    ap.add_argument("--page", type=int, required=True, help="1-indexed page")
    a = ap.parse_args()
    doc = fitz.open(a.pdf)
    print(json.dumps(extract_sheet(doc[a.page - 1]), indent=2, ensure_ascii=False))
