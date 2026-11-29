"""
Survey what is actually ON the pages of CPWD tender documents.

The document pipeline (cpwd_docs_fetch.py) reads text. This asks the prior
question: what fraction of pages *are* text, and what fraction carry their
information some other way -- as scanned images, as CAD vector geometry, or as
hand-drawn sheets that no text extractor will ever see?

That distinction decides the extraction architecture, because the three cases
need three different tools:

    vector drawing  -> positioned-text + geometry extraction (free, exact)
    scanned page    -> OCR with bounding boxes
    hand-drawn      -> a vision model; nothing else reads it

Run cpwd_docs_fetch.py with --keep-pdfs (and --sample-seed, so the sample is
of the band rather than of its largest tenders), then point this at that dir.
Reading retained binaries means the survey can be re-run with a changed
classifier without re-crawling the portal -- which matters, because the
classifier below is a hypothesis and the first run will probably revise it.

Usage:
    python cpwd_docs_fetch.py --limit 80 --sample-seed 42 --ocr-workers 0 \
        --keep-pdfs cpwd_output/_survey_pdfs
    python cpwd_page_survey.py --render 3
"""

from __future__ import annotations

import argparse
import io
import json
import os
import zipfile
from collections import Counter, defaultdict

import fitz  # PyMuPDF

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(ROOT, "cpwd_output")
DEFAULT_PDF_DIR = os.path.join(OUT_DIR, "_survey_pdfs")
REPORT_JSON = os.path.join(OUT_DIR, "page_survey.json")
RENDER_DIR = os.path.join(OUT_DIR, "_survey_pages")

# ---- thresholds ------------------------------------------------------------
# Measured on 974 pages of three band tenders (Jul-2026 sample). Each is a
# hypothesis this survey exists to test at n=80, not a settled constant.
LARGE_SHEET_IN = 20.0   # long edge; A1 is 33.1in, A0 is 46.8in. NIT body is 11.7in.
BIG_IMAGE_PCT = 30.0    # image coverage above which the page really is an image
LOW_TEXT_CHARS = 400    # native chars below which there is no usable text layer
VECTOR_OPS = 150        # drawing operations suggesting geometry rather than prose
TABLE_TEXT_DENSITY = 12.0  # chars per sq inch; a ruled table is text-dense, a
                           # drawing is not. This is the discriminator that stops
                           # BOQ tables (whose cell borders are hundreds of vector
                           # ops) from being counted as drawings.


def image_area_pct(page) -> float:
    """Percentage of the page covered by image blocks."""
    try:
        parea = abs(page.rect.width * page.rect.height) or 1.0
        iarea = 0.0
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") == 1:
                x0, y0, x1, y1 = b["bbox"]
                iarea += abs((x1 - x0) * (y1 - y0))
        return iarea / parea * 100.0
    except Exception:
        return 0.0


def classify(page) -> tuple[str, dict]:
    """One page -> (class, measurements). Order matters: sheet size is checked
    first because a large sheet is a drawing whatever else it looks like."""
    r = page.rect
    long_in = max(r.width, r.height) / 72.0
    area_in2 = (r.width * r.height) / 5184.0 or 1.0
    text = page.get_text().strip()
    nchars = len(text)
    pct = image_area_pct(page)
    density = nchars / area_in2

    # get_drawings() parses every vector operator on the page and is by far the
    # most expensive call here -- seconds on a 247k-operator A0 sheet. Only the
    # small-format branch actually needs the count, so defer it rather than
    # paying it on all ~340k pages of the band.
    _ops: list[int] = []

    def nops() -> int:
        if not _ops:
            try:
                _ops.append(len(page.get_drawings()))
            except Exception:
                _ops.append(0)
        return _ops[0]

    def meas(n=None):
        return {"chars": nchars, "img_pct": round(pct, 1),
                "ops": n if n is not None else -1,
                "long_in": round(long_in, 1), "density": round(density, 1)}

    if long_in >= LARGE_SHEET_IN:
        # A drawing sheet. Which kind decides which tool reads it. Size and image
        # coverage settle that on their own -- no operator count needed.
        if pct > BIG_IMAGE_PCT:
            return "SHEET_RASTER", meas()   # scanned/photographed -> vision model
        return "SHEET_VECTOR", meas()       # CAD export -> geometry extraction
    if pct > BIG_IMAGE_PCT:
        return ("SCAN_NO_TEXT" if nchars < LOW_TEXT_CHARS else "SCAN_WITH_TEXT"), meas()
    n = nops()
    if n > VECTOR_OPS:
        # Geometry-heavy but small format: a drawing only if it is NOT text-dense.
        # This must be tested BEFORE the near-empty check: a detail drawing
        # carrying only a couple of labels is a drawing, not a blank page.
        return ("VECTOR_DRAWING" if density < TABLE_TEXT_DENSITY
                else "RULED_TABLE"), meas(n)
    if nchars < 100:
        return "NEAR_EMPTY", meas(n)
    return "DIGITAL_TEXT", meas(n)


# Classes whose content the text-only pipeline cannot represent.
UNREADABLE = {"SHEET_RASTER", "SHEET_VECTOR", "SCAN_NO_TEXT", "VECTOR_DRAWING"}
# Classes that need a vision model specifically (OCR/geometry will not do).
NEEDS_VISION = {"SHEET_RASTER", "SCAN_NO_TEXT"}


MAX_ZIP_DEPTH = 4


def _walk_archive(name: str, raw: bytes, depth: int = 0):
    """Yield (name, pdf_bytes) from a file that may be a PDF or an archive.

    Zips nest: the portal's per-file fallback wraps the documents in a zip, and
    when the bulk-download button *did* respond first the payload it wrote is
    itself a DocumentsList.zip -- so a tender can arrive as a zip inside a zip.
    Walking only one level silently skips such a tender entirely (tender 44060
    in the survey sample: 258 pages, dropped without a warning). The fetcher's
    process_archive() recurses for the same reason."""
    if raw[:4] == b"%PDF":
        yield name, raw
        return
    if raw[:2] != b"PK" or depth >= MAX_ZIP_DEPTH:
        return
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        return
    for info in zf.infolist():
        if info.is_dir():
            continue
        try:
            member = zf.read(info)
        except Exception:
            continue
        yield from _walk_archive(f"{name}::{info.filename}", member, depth + 1)


def iter_pdfs(pdf_dir: str):
    """Yield (tender_id, name, bytes) for every PDF, at any zip nesting depth."""
    for tid in sorted(os.listdir(pdf_dir)):
        tdir = os.path.join(pdf_dir, tid)
        if not os.path.isdir(tdir):
            continue
        for fn in sorted(os.listdir(tdir)):
            try:
                with open(os.path.join(tdir, fn), "rb") as fh:
                    raw = fh.read()
            except OSError:
                continue
            for name, pdf in _walk_archive(fn, raw):
                yield tid, name, pdf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-dir", default=DEFAULT_PDF_DIR)
    ap.add_argument("--render", type=int, default=0,
                    help="render this many sample pages per class to PNG. The "
                         "hand-drawn question is settled by looking, not by counting.")
    ap.add_argument("--dpi", type=int, default=90)
    args = ap.parse_args()

    if not os.path.isdir(args.pdf_dir):
        raise SystemExit(
            f"no such dir: {args.pdf_dir}\n"
            "Run the fetcher with --keep-pdfs first, e.g.:\n"
            "  python cpwd_docs_fetch.py --limit 80 --sample-seed 42 "
            "--ocr-workers 0 --keep-pdfs cpwd_output/_survey_pdfs")

    counts = Counter()
    per_tender = defaultdict(Counter)
    samples = defaultdict(list)      # class -> [(tid, doc, page_no, measurements)]
    n_docs = n_tenders = 0
    total_bytes = 0
    seen_tenders = set()

    for tid, name, raw in iter_pdfs(args.pdf_dir):
        try:
            doc = fitz.open(stream=raw, filetype="pdf")
        except Exception:
            continue
        n_docs += 1
        total_bytes += len(raw)
        seen_tenders.add(tid)
        for i, page in enumerate(doc):
            try:
                cls, m = classify(page)
            except Exception:
                continue
            counts[cls] += 1
            per_tender[tid][cls] += 1
            if len(samples[cls]) < max(args.render, 8):
                samples[cls].append({"tender": tid, "doc": name,
                                     "page": i + 1, **m})
        doc.close()

    n_tenders = len(seen_tenders)
    total = sum(counts.values())
    if not total:
        raise SystemExit(f"found no readable PDF pages under {args.pdf_dir}")

    print(f"\n{n_tenders} tenders | {n_docs} documents | {total:,} pages | "
          f"{total_bytes/1e9:.2f} GB")
    print(f"{'':<16} {'pages':>8} {'share':>7}   per tender")
    print("-" * 52)
    for cls, n in counts.most_common():
        print(f"{cls:<16} {n:>8,} {100*n/total:>6.1f}%   {n/n_tenders:>7.1f}")

    unreadable = sum(n for c, n in counts.items() if c in UNREADABLE)
    vision = sum(n for c, n in counts.items() if c in NEEDS_VISION)
    print("-" * 52)
    print(f"{'text-only pipeline cannot represent':<40} "
          f"{unreadable:>6,} ({100*unreadable/total:.1f}%)")
    print(f"{'of which needs a vision model':<40} "
          f"{vision:>6,} ({100*vision/total:.1f}%)")

    # The question this survey exists to answer.
    raster_sheets = counts.get("SHEET_RASTER", 0)
    print()
    vec_sheets = counts.get("SHEET_VECTOR", 0)
    if raster_sheets:
        n_with = sum(1 for t, c in per_tender.items() if c.get("SHEET_RASTER"))
        print(f"HAND-DRAWN CANDIDATES: {raster_sheets} raster drawing sheets across "
              f"{n_with}/{n_tenders} tenders.")
        print("  These are large-format pages that are images, not text or vector "
              "geometry -- scanned or photographed drawings.")
        print("  Render them (--render) and look before costing a vision pass.")
    else:
        print(f"NO raster drawing sheets found in {n_tenders} tenders -- "
              f"all {vec_sheets} drawing sheets are vector CAD.")
        print("  That does NOT mean the drawings need no vision pass. CPWD sheets"
              " mix TrueType text (extracts exactly) with SHX stroke-font"
              " lettering, which exports as bare line segments and is invisible"
              " to text extraction -- on the sample sheet the entire"
              " drawing-status block is stroked, and WHICH approval box is"
              " ticked is a filled rectangle, not text in any font.")
        print("  So: bulk sheet content extracts free (cpwd_drawing_extract.py);"
              " the status block and stroked labels still need vision.")

    # Extrapolation to the full band, stated as such.
    band_total = 957
    if n_tenders:
        print(f"\nExtrapolated to {band_total} band tenders (+/- sampling error):")
        print(f"  {total/n_tenders*band_total:>10,.0f} pages total")
        print(f"  {unreadable/n_tenders*band_total:>10,.0f} pages the text pipeline drops")
        print(f"  {vision/n_tenders*band_total:>10,.0f} pages needing a vision model")
        print(f"  {total_bytes/n_tenders*band_total/1e9:>10.1f} GB of PDF to retain")

    report = {
        "n_tenders": n_tenders, "n_docs": n_docs, "n_pages": total,
        "bytes": total_bytes, "counts": dict(counts),
        "unreadable_pages": unreadable, "vision_pages": vision,
        "thresholds": {"LARGE_SHEET_IN": LARGE_SHEET_IN,
                       "BIG_IMAGE_PCT": BIG_IMAGE_PCT,
                       "LOW_TEXT_CHARS": LOW_TEXT_CHARS,
                       "VECTOR_OPS": VECTOR_OPS,
                       "TABLE_TEXT_DENSITY": TABLE_TEXT_DENSITY},
        "samples": {k: v for k, v in samples.items()},
        "per_tender": {k: dict(v) for k, v in per_tender.items()},
    }
    with open(REPORT_JSON, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(f"\nwrote {REPORT_JSON}")

    if args.render:
        os.makedirs(RENDER_DIR, exist_ok=True)
        by_key = defaultdict(list)
        for cls, items in samples.items():
            for s in items[:args.render]:
                by_key[(s["tender"], s["doc"])].append((cls, s["page"]))
        n = 0
        for (tid, name), wants in by_key.items():
            raw = None
            for t2, n2, r2 in iter_pdfs(args.pdf_dir):
                if t2 == tid and n2 == name:
                    raw = r2
                    break
            if raw is None:
                continue
            doc = fitz.open(stream=raw, filetype="pdf")
            for cls, pno in wants:
                try:
                    safe = f"{cls}_{tid}_p{pno}.png".replace("/", "_")
                    doc[pno - 1].get_pixmap(dpi=args.dpi).save(
                        os.path.join(RENDER_DIR, safe))
                    n += 1
                except Exception:
                    continue
            doc.close()
        print(f"rendered {n} sample pages to {RENDER_DIR} -- open the "
              f"SHEET_RASTER_* and SCAN_NO_TEXT_* ones first")


if __name__ == "__main__":
    main()
