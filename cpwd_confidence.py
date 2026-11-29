"""
Confidence scoring for extracted tender fields.

Every extracted value carries a score in 0..1 plus the reasons behind it, so a
figure that was read cleanly out of a ruled table and agrees with the portal's
own metadata is visibly different from one inferred by a regex off an OCR'd page.

Scoring inputs
--------------
  source          table hit > regex match > OCR-only text          (base score)
  validator       did the value pass its type check                (gate)
  cross-check     does it agree with the list metadata             (strong signal)
  ocr             mean OCR confidence for the page(s) it came from  (penalty)

The cross-check is the important one and it is nearly free: the portal's tender
list already publishes `est_cost` and `emd` for every tender. Comparing those to
what the PDF says is real verification against an independent source, not a
self-consistency check -- if the NIT and the portal agree on the estimated cost,
both are almost certainly right.

Bands:  >=0.85 high  |  0.60-0.85 medium  |  <0.60 low (surfaced to the user)
"""

from __future__ import annotations

import re

HIGH, MEDIUM = 0.85, 0.60

# base confidence by where the value came from
SOURCE_BASE = {
    "table": 0.80,   # exact label -> value cell out of a ruled table
    "regex": 0.62,   # pattern match over flattened text
    "ocr": 0.40,     # only present because a page was OCR'd
}

# fields that can be checked against the portal's own list metadata
CROSS_CHECKS = {
    "estimated_cost_num": "est_cost",
    "earnest_money_num": "emd",
}


def conflicted(reasons) -> bool:
    """True once the portal cross-check has recorded a disagreement."""
    return any("CONFLICTS" in r for r in reasons)


def _num(v):
    if v is None:
        return None
    try:
        d = re.sub(r"[^0-9.]", "", str(v))
        return float(d) if d not in ("", ".") else None
    except Exception:
        return None


def score_field(field, value, *, source="regex", ocr_conf=None,
                meta_row=None, tolerance=0.01):
    """Return (score, [reasons]) for one extracted field value."""
    reasons = []
    score = SOURCE_BASE.get(source, 0.5)
    reasons.append(f"source={source}")

    if source == "ocr" and ocr_conf is not None:
        # OCR text is only as good as the recognition behind it
        score = min(score, 0.25 + 0.55 * float(ocr_conf))
        reasons.append(f"ocr_conf={float(ocr_conf):.2f}")

    # --- verification against the portal's published metadata
    meta_field = CROSS_CHECKS.get(field)
    if meta_field and meta_row is not None:
        theirs = _num(meta_row.get(meta_field))
        ours = _num(value)
        if theirs and ours:
            rel = abs(ours - theirs) / max(theirs, 1)
            if rel <= tolerance:
                score = max(score, 0.97)
                reasons.append(f"matches portal {meta_field} exactly")
            elif rel <= 0.05:
                score = max(score, 0.80)
                reasons.append(f"within 5% of portal {meta_field}")
            else:
                score = min(score, 0.30)
                reasons.append(
                    f"CONFLICTS with portal {meta_field} "
                    f"({ours:,.0f} vs {theirs:,.0f}, {rel*100:.0f}% apart)")
        elif theirs and not ours:
            reasons.append("unparseable amount")
            score = min(score, 0.35)

    # --- internal consistency: EMD should sit near 2% of estimated cost
    if field == "earnest_money_num" and meta_row is not None:
        ec = _num(meta_row.get("est_cost"))
        em = _num(value)
        if ec and em:
            pct = em / ec * 100
            if 1.5 <= pct <= 2.5:
                # A self-consistency check must never outrank the portal
                # cross-check above. CPWD slab-caps EMD on large works, so a
                # figure can be exactly 2% of cost AND still disagree with the
                # published EMD -- raising the score there hid real conflicts.
                if not conflicted(reasons):
                    score = max(score, 0.90)
                    reasons.append(f"EMD {pct:.2f}% of cost (CPWD norm ~2%)")
                else:
                    reasons.append(
                        f"EMD {pct:.2f}% of cost matches the 2% norm but the "
                        f"portal publishes a different figure (slab cap?) "
                        f"-- portal wins")
            elif not (0.1 <= pct <= 10):
                score = min(score, 0.25)
                reasons.append(f"EMD {pct:.2f}% of cost is implausible")

    return round(min(1.0, max(0.0, score)), 3), reasons


def band(score) -> str:
    if score is None:
        return "unknown"
    return "high" if score >= HIGH else ("medium" if score >= MEDIUM else "low")


def score_tender(fields: dict, sources: dict, meta_row: dict | None,
                 ocr_conf: float | None = None) -> dict:
    """Score every field of one tender.

    fields   {field: value}
    sources  {field: 'table'|'regex'|'ocr'}
    meta_row {'est_cost':…, 'emd':…} from the portal list, or None
    Returns  {field: {'value','score','band','reasons'}}
    """
    out = {}
    for f, v in fields.items():
        src = sources.get(f, "regex")
        s, why = score_field(f, v, source=src, ocr_conf=ocr_conf,
                             meta_row=meta_row)
        out[f] = {"value": v, "score": s, "band": band(s), "reasons": why}
    return out


def summarise(scored: dict) -> dict:
    """Per-tender roll-up used by the report to flag what needs a human look."""
    if not scored:
        return {"n_fields": 0, "mean_score": None, "n_low": 0, "n_conflict": 0,
                "low_fields": "", "conflicts": ""}
    scores = [d["score"] for d in scored.values()]
    lows = [f for f, d in scored.items() if d["band"] == "low"]
    conf = [f for f, d in scored.items()
            if any("CONFLICTS" in r for r in d["reasons"])]
    return {
        "n_fields": len(scored),
        "mean_score": round(sum(scores) / len(scores), 3),
        "n_low": len(lows),
        "n_conflict": len(conf),
        "low_fields": ", ".join(sorted(lows)),
        "conflicts": ", ".join(sorted(conf)),
    }
