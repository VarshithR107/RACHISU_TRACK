"""
Selective OCR for scanned pages inside CPWD tender PDFs.

Why selective: these NITs are digital text, so OCR would only *degrade* the 90%
of pages that extract cleanly. It earns its keep on the pages that are images --
scanned Government Orders, signed corrigenda, stamped annexures -- where native
extraction returns almost nothing.

Measured on a real NIT: page 83 yielded 46 characters natively (a page-margin
stamp) and OCR recovered a full scanned Government Order at 0.964 mean
confidence. Meanwhile pages 3 and 30 also yielded ~45 characters but were merely
"PART-A"/"PART-B" divider sheets -- OCR-ing those wastes ~5 s for nothing.

Hence the discriminator, verified against that document:
    low native text  AND  image covers >30% of the page  ->  it is a scan
    low native text  AND  little/no image area           ->  it is a divider
Divider pages measured 2.1% image area; the scanned annexure measured 49-85%.

OCR runs in a process pool because it is CPU-bound (~2-13 s/page at 200 dpi,
roughly halved at 150) while the fetch workers are I/O-bound on the portal.
"""

from __future__ import annotations

import os

# ---- tuning, set from measurement rather than taste -------------------------
# Measured on the ₹15-50 Cr band: OCR recovered 36 pages out of 25,609 (0.14% of
# pages, 0.08% of the stored text) while making the crawl ~10x slower -- 48 h
# instead of 4.7 h for 957 tenders. Nearly all of that cost went on scanned
# *drawing* sheets, which carry almost no extractable prose.
#
# So OCR stays on (a scanned corrigendum that changes an EMD matters far more
# than its page count suggests) but is bounded: the first few scan pages of each
# document, where scanned Government Orders and corrigenda actually begin.
OCR_DPI = 130               # 200->150->130: ~2.5x faster, still 0.9+ confidence
LOW_TEXT_CHARS = 400        # below this a page is a candidate
MIN_IMAGE_AREA_PCT = 30.0   # above this the page is really an image, not a divider
MAX_OCR_PAGES_PER_DOC = 8   # was 30; see the cost/benefit note above

# ONNX Runtime defaults to intra_op_num_threads = -1, i.e. *every* core, in
# *every* process. Under a 6-process pool on 16 cores that is 96 threads
# fighting over 16 cores: a --measure 200 run burned 17,800 CPU-seconds in 23
# minutes of wall clock (~89 CPU-s/page against the 2-13 s/page this module was
# built for) and had still not finished. One thread per worker process, with the
# pool providing the parallelism, is the configuration that actually matches the
# hardware. Override with CPWD_OCR_THREADS if a run is ever single-process.
OCR_THREADS = max(1, int(os.environ.get("CPWD_OCR_THREADS", "1")))
# Set before onnxruntime is imported anywhere, for the OpenMP-linked builds that
# read this instead of the session option.
os.environ.setdefault("OMP_NUM_THREADS", str(OCR_THREADS))

_ENGINE = None


def _engine():
    """One RapidOCR per process, created on first use (model load ~1-2 s)."""
    global _ENGINE
    if _ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR
        _ENGINE = RapidOCR(intra_op_num_threads=OCR_THREADS,
                           inter_op_num_threads=OCR_THREADS)
    return _ENGINE


def ocr_png(png_bytes: bytes) -> tuple[str, float, int]:
    """OCR one rendered page. Returns (text, mean_confidence, n_boxes).

    Runs in a worker process, so it must stay import-light and picklable.
    """
    try:
        res, _ = _engine()(png_bytes)
    except Exception as e:
        return (f"[ocr failed: {type(e).__name__}: {str(e)[:100]}]", 0.0, 0)
    if not res:
        return ("", 0.0, 0)
    texts, confs = [], []
    for box in res:
        # RapidOCR yields [bbox, text, confidence]
        try:
            texts.append(str(box[1]))
            confs.append(float(box[2]))
        except Exception:
            continue
    if not texts:
        return ("", 0.0, 0)
    return ("\n".join(texts), sum(confs) / len(confs), len(texts))


def image_area_pct(page) -> float:
    """Fraction of the page covered by image blocks, as a percentage."""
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


def is_scan_page(page, native_text: str) -> bool:
    """True when a page looks like scanned content rather than a divider."""
    if len((native_text or "").strip()) >= LOW_TEXT_CHARS:
        return False
    return image_area_pct(page) > MIN_IMAGE_AREA_PCT


def render_png(page, dpi: int = OCR_DPI) -> bytes:
    return page.get_pixmap(dpi=dpi).tobytes("png")
