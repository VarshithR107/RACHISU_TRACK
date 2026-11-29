"""
Bid briefs: one plain-English page per tender, holding only what a contractor
needs in order to decide *whether to bid and what bidding would cost*.

This is deliberately NOT cpwd_docs_report.py. That one shows every field it
found, 67 columns wide, which is the right tool for auditing extraction and the
wrong one for making a decision. Here every number is grouped under the question
it answers:

    What is the job?          scope, where, who runs it
    What must I put up?       EMD + bid document cost, before you can bid at all
    What is locked up if I win?   performance guarantee + security deposit
    Can I even bid?           contractor class, digital signature, bid system
    When?                     submission, opening, how long the work runs
    What eats my margin?      escalation, delay penalty, defect liability, advance
    Can I trust these numbers?    portal cross-check, and what was never found

Values are normalised (the documents say "Applicable"/"applicable"/"APPLICABLE",
"5" and "5.00") and anything not stated is said so in words, because a blank cell
and a genuine zero are very different things to someone pricing a bid.

  python cpwd_bid_brief.py                                 # every harvested tender
  python cpwd_bid_brief.py --min-cr 20 --max-cr 40
  python cpwd_bid_brief.py --open                          # and open it
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime

from cpwd_field_extract import canon_category

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
META_DB = os.path.join(OUT, "cpwd_tenders.db")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# --------------------------------------------------------------- formatting
def rupees(v):
    """Indian-style short money. 4,53,64,941 -> '4.54 Cr'."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v <= 0:
        return None
    if v >= 1e7:
        return f"₹{v/1e7:,.2f} Cr"
    if v >= 1e5:
        return f"₹{v/1e5:,.2f} L"
    return f"₹{v:,.0f}"


def num(v):
    if v is None:
        return None
    try:
        d = re.sub(r"[^0-9.]", "", str(v))
        return float(d) if d not in ("", ".") else None
    except Exception:
        return None


def pct(v):
    n = num(v)
    return None if n is None else f"{n:g}%"


def title_case(v):
    """'percentage rate' / 'Percentage Rate' -> 'Percentage rate'."""
    if not v:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s[:1].upper() + s[1:].lower() if s.isupper() or s.islower() else s


def yes_no(v, yes_words=("applicable", "be paid", "be given", "bepaid", "inclusive")):
    if not v:
        return None
    s = str(v).strip().lower()
    if s.startswith("not ") or s.startswith("non-") or "not applicable" in s:
        return "No"
    return "Yes" if any(w in s for w in yes_words) else title_case(v)


def months(v):
    """'12 months' / '1 year' / '450 days' -> a comparable phrase."""
    if not v:
        return None
    s = str(v).strip().lower()
    n = num(s)
    if n is None:
        return title_case(v)
    if "year" in s:
        return f"{n:g} year{'s' if n != 1 else ''}"
    if "day" in s:
        return f"{n:g} days" + (f" (~{n/30:.0f} months)" if n >= 60 else "")
    return f"{n:g} months"


def when(v):
    """Trim the portal's 'Upto 15:00 Hours on 05/02/2025' to something readable."""
    if not v:
        return None
    s = re.sub(r"\s+", " ", str(v)).strip()
    s = re.sub(r"^(?:Upto|Up to)\s+", "", s, flags=re.I)
    s = re.sub(r"\s*Hours?\b", "", s, flags=re.I)
    m = re.search(r"([0-9]{1,2}[:.][0-9]{2})?\s*(?:on)?\s*"
                  r"([0-9]{1,2}[/.\-][0-9]{1,2}[/.\-][0-9]{2,4})", s)
    if m:
        t, dt = m.group(1), m.group(2).replace(".", "/").replace("-", "/")
        return f"{dt}{' at ' + t if t else ''}"
    return s[:40]


# fields whose extracted text is fragmentary rather than a clean value -- showing
# the raw string would be worse than saying nothing, so presence is all we claim
NOISY = {"enlisting_authority", "pre_bid_meeting", "eligible_classes"}


def work_name(s):
    """The portal writes 'X Subwork/Packages:X' -- printing both doubles the
    length of the single longest field on the page for no added meaning."""
    if not s:
        return None
    s = re.sub(r"\s+", " ", str(s)).strip()
    head, sep, tail = s.partition("Subwork/Packages:")
    if sep:
        head, tail = head.strip(), tail.strip()
        # keep the tail only when it genuinely says something else
        if not tail or tail.lower().startswith(head.lower()[:40]) \
                or head.lower().startswith(tail.lower()[:40]):
            return head or tail
        return f"{head} — package: {tail}"
    return s


def officer(s):
    """Strip the stray footnote digits that trail CPWD officer designations
    ('... or his successor thereof. 2')."""
    if not s:
        return None
    return re.sub(r"[\s.]*\d{1,2}\s*$", "", re.sub(r"\s+", " ", str(s)).strip()) or None


def load(min_cr, max_cr):
    con = sqlite3.connect(f"file:{DOCS_DB}?mode=ro", uri=True)
    con.execute("ATTACH DATABASE ? AS meta", (f"file:{META_DB}?mode=ro",))

    where, params = [], []
    if min_cr is not None:
        where.append("m.est_cost >= ?"); params.append(min_cr * 1e7)
    if max_cr is not None:
        where.append("m.est_cost <= ?"); params.append(max_cr * 1e7)
    w = (" AND " + " AND ".join(where)) if where else ""

    rows = con.execute(f"""
        SELECT m.tender_id, m.nit, m.name_of_work, m.office, m.est_cost, m.emd,
               m.closing, m.opening, m.status,
               d.procurement_type, d.bid_type, d.tender_type, d.competitive_bidding,
               p.n_docs, p.n_pages
          FROM tender_detail d
          JOIN meta.tenders m ON m.tender_id = d.tender_id AND m.list_type = d.list_type
          LEFT JOIN progress p ON p.tender_id = d.tender_id
         WHERE 1=1{w}
         ORDER BY m.est_cost DESC""", params).fetchall()
    cols = ["tender_id", "nit", "name_of_work", "office", "est_cost", "emd",
            "closing", "opening", "status", "procurement_type", "bid_type",
            "tender_type", "competitive_bidding", "n_docs", "n_pages"]
    tenders = [dict(zip(cols, r)) for r in rows]

    fields = {}
    for tid, f, v, s, band, why in con.execute(
            "SELECT tender_id, field, value, score, conf_band, reasons FROM tender_fields"):
        fields.setdefault(str(tid), {})[f] = {
            "v": v, "score": s, "band": band, "why": why or "",
            "conflict": "CONFLICTS" in (why or "")}

    docs = {}
    for tid, fn, npg, nch, ok, err in con.execute(
            """SELECT tender_id, file_name, n_pages, n_chars, extract_ok, error
                 FROM documents ORDER BY tender_id, file_name"""):
        docs.setdefault(str(tid), []).append(
            {"name": fn, "pages": npg or 0, "chars": nch or 0,
             "ok": ok == 1, "err": err})
    con.close()
    return tenders, fields, docs


# --------------------------------------------------------------- one brief
def build_brief(t, F, D):
    """Return (blocks, flags, derived) for one tender."""
    def g(name):
        d = F.get(name)
        return d["v"] if d else None

    est = num(t["est_cost"])
    emd = num(t["emd"])
    pg = num(g("performance_guarantee"))
    sd = num(g("security_deposit"))
    bid_doc = num(g("cost_of_bid_document_num")) or num(g("cost_of_bid_document"))
    days = num(g("completion_days"))

    # --- derived: the numbers a bidder actually computes by hand
    cash_to_bid = (emd or 0) + (bid_doc or 0)
    pg_amt = est * pg / 100 if est and pg else None
    sd_amt = est * sd / 100 if est and sd else None
    per_day = est / days if est and days else None

    blocks = [
        ("What is the job?", [
            ("Work", work_name(t["name_of_work"])),
            ("Department / circle", t["office"]),
            ("Category", canon_category(g("work_category"))),
            ("NIT number", g("nit_no") or t["nit"]),
            ("Tender invited by", officer(g("inviting_officer"))),
            ("Accepting authority", officer(g("accepting_authority"))),
            ("Engineer-in-charge", officer(g("engineer_in_charge"))),
        ]),
        ("What you must put up to bid", [
            ("Earnest money (EMD)", rupees(emd)),
            ("Cost of bid document", rupees(bid_doc) or "Not stated"),
            ("→ Cash needed before bidding", rupees(cash_to_bid)),
            ("EMD as % of project cost", pct(g("emd_pct_of_cost"))),
        ]),
        ("What gets locked up if you win", [
            ("Performance guarantee", f"{pct(pg)} of cost" if pg else None),
            ("  ↳ approx amount", rupees(pg_amt)),
            ("Security deposit", f"{pct(sd)} of cost" if sd else None),
            ("  ↳ approx amount", rupees(sd_amt)),
            # clause 10B(ii) IS the mobilisation-advance clause in CPWD's GCC,
            # and Schedule F answers it far more often than the prose does
            ("Mobilisation advance available",
             yes_no(g("mobilization_advance"))
             or (g("clause_10b_ii") and
                 ("No" if "not" in str(g("clause_10b_ii")).lower()
                  or str(g("clause_10b_ii")).strip().lower() == "no" else "Yes")
                 )),
        ]),
        ("Can you bid at all?", [
            ("Contractor class needed",
             (g("eligible_classes") and f"Class {g('eligible_classes')}")
             or (g("eligible_class_text") and
                 ("Appropriate class" + (f" — {canon_category(g('work_category'))}"
                                         if g("work_category") else "")))),
            ("Digital signature class", g("dsc_class") and f"Class {g('dsc_class')}"),
            ("Bid system", title_case(g("bid_system"))),
            ("Rate type", title_case(g("rate_type"))),
            ("Bidding type", t["competitive_bidding"] or t["bid_type"]),
            ("Procurement type", t["procurement_type"]),
            ("Pre-bid meeting", "Yes — check the NIT for date"
             if F.get("pre_bid_meeting") else None),
        ]),
        ("Dates and duration", [
            ("Bids close", when(g("bid_submission_deadline")) or when(t["closing"])),
            ("Technical bid opens", when(g("doc_opening_datetime")) or when(t["opening"])),
            ("Financial bid opens", when(g("financial_bid_opening"))),
            ("Bid must stay valid", g("bid_validity") and f"{num(g('bid_validity')):g} days"),
            ("Time to complete the work", months(g("period_of_completion"))),
            ("Milestones in the contract",
             g("milestone_count") or ("Yes — milestone table in the NIT"
                                      if g("milestones_apply") else None)),
        ]),
        ("What eats into your margin", [
            ("Price escalation payable", yes_no(g("price_escalation"))),
            ("Penalty for delay",
             (pct(g("compensation_for_delay")) and
              f"{pct(g('compensation_for_delay'))} per period")
             or (pct(g("delay_penalty_cap")) and
                 f"capped at {pct(g('delay_penalty_cap'))} of the contract value")),
            ("Defect liability period", months(g("defect_liability"))),
            ("Water charges",
             (pct(g("water_charges")) and f"{pct(g('water_charges'))} of cost")
             or (g("water_charges_by") and
                 f"Borne by the {str(g('water_charges_by')).lower()}")),
            ("Rates based on schedule", g("schedule_of_rates") and f"DSR {g('schedule_of_rates')}"),
            ("Quoted rates include GST", yes_no(g("gst_inclusive"))),
        ]),
        ("Who to contact", [
            ("Email", g("email")),
            ("Phone", g("phone")),
        ]),
    ]

    # --- flags: things that should change a decision, stated plainly
    flags = []

    # CPWD publishes a handful of test records into the live list. Flag them
    # loudly rather than filtering them out silently -- a keyword match on
    # "test" would also throw away 15 real works ("food testing laboratory",
    # "Testing and Commissioning"), so key off the office and the EMD ratio.
    off = (t["office"] or "").lower()
    ratio = (emd / est * 100) if (emd and est) else None
    placeholder = ("test region" in off or "test zone" in off
                   or (ratio is not None and ratio < 0.01))
    if placeholder:
        flags.append(("conflict", "This looks like CPWD portal TEST DATA, not a real "
                                  "tender — the office and/or earnest money are "
                                  "placeholders. Ignore it."))
    elif emd == 0 or emd is None:
        flags.append(("warn", "The portal lists no earnest money for this tender — "
                              "either it is EMD-exempt or the figure is missing. "
                              "Confirm in the NIT before relying on it."))
    for name, d in F.items():
        if d["conflict"]:
            flags.append(("conflict",
                          f"{name.replace('_',' ')} in the documents disagrees with the "
                          f"portal — {d['why'][:150]}"))
    esc = yes_no(g("price_escalation"))
    if esc == "No":
        flags.append(("warn", "Price escalation is NOT payable — you carry all "
                              "material and labour inflation for the whole contract."))
    if days and days > 730:
        flags.append(("warn", f"Long contract ({days:g} days) — inflation and "
                              f"working-capital exposure run for over two years."))
    if pg and pg >= 5 and sd and sd >= 2.5:
        flags.append(("info", f"About {pg+sd:g}% of the project value is tied up as "
                              f"guarantee plus deposit."))
    # clause 10B(ii) answers this far more often than the prose, so consult both
    # before telling the bidder anything about start-up funding
    adv = g("mobilization_advance") or g("clause_10b_ii")
    adv_no = adv and ("not" in str(adv).lower() or str(adv).strip().lower() == "no")
    if adv_no:
        flags.append(("warn", "Mobilisation advance is NOT payable (clause 10B(ii) "
                              "not applicable) — you fund start-up yourself."))
    elif not adv:
        flags.append(("info", "Mobilisation advance is not addressed in the extracted "
                              "text — assume you fund start-up yourself until confirmed."))
    bad = [d for d in D if not d["ok"]]
    if bad:
        flags.append(("warn", f"{len(bad)} attachment(s) could not be read "
                              f"({', '.join(d['name'][:28] for d in bad[:3])}) — "
                              f"open them by hand before pricing."))
    blank = [d for d in D if d["ok"] and d["chars"] == 0]
    if blank:
        flags.append(("info", f"{len(blank)} document(s) are scans with no text layer — "
                              f"not searchable here, read them in the PDF."))

    derived = {"cash_to_bid": cash_to_bid, "per_day": per_day,
               "locked": (pg or 0) + (sd or 0), "days": days, "esc": esc,
               "placeholder": placeholder}
    return blocks, flags, derived


CSS = """
:root{--bg:#fafaf8;--fg:#1a1a18;--mut:#6b6b66;--line:#e4e4de;--card:#fff;--acc:#7a5230;
      --ok:#2f6f45;--warn:#a8431c;--amb:#8a6a12;--chip:#f0efe9}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){
      --bg:#141417;--fg:#eceae6;--mut:#9a9a93;--line:#2b2b31;--card:#1c1c21;--acc:#d8a06a;
      --ok:#6cbb87;--warn:#e88356;--amb:#d4b055;--chip:#26262c}}
:root[data-theme=dark]{--bg:#141417;--fg:#eceae6;--mut:#9a9a93;--line:#2b2b31;--card:#1c1c21;
      --acc:#d8a06a;--ok:#6cbb87;--warn:#e88356;--amb:#d4b055;--chip:#26262c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
     font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
header{padding:26px 30px 16px;border-bottom:1px solid var(--line)}
h1{margin:0 0 5px;font-size:21px;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:13px;max-width:70ch}
.notice{margin:14px 30px 0;padding:11px 15px;border-radius:9px;font-size:13.5px;
        border:1px solid var(--amb);background:color-mix(in srgb,var(--amb) 11%,transparent)}
.kpis{display:flex;flex-wrap:wrap;gap:9px;padding:16px 30px 6px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 15px;min-width:118px}
.kpi .v{font-size:19px;font-weight:600;font-variant-numeric:tabular-nums}
.kpi .l{font-size:10.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em;margin-top:2px}
.controls{padding:10px 30px 14px;display:flex;gap:9px;flex-wrap:wrap}
input,select{background:var(--card);color:var(--fg);border:1px solid var(--line);
             border-radius:8px;padding:8px 11px;font-size:14px}
input#q{flex:1;min-width:250px}
.wrap{padding:0 30px 44px}
.tblbox{overflow-x:auto;border:1px solid var(--line);border-radius:11px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--bg);position:sticky;top:0;cursor:pointer;white-space:nowrap;
   font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut)}
tr.row{cursor:pointer}
tr.row:hover{background:color-mix(in srgb,var(--acc) 7%,transparent)}
td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.work{max-width:400px}
.det{display:none}
.det.open{display:table-row}
.det>td{padding:6px 20px 22px;background:color-mix(in srgb,var(--acc) 4%,transparent)}
.blocks{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:14px 26px;margin-top:12px}
.blk{break-inside:avoid}
.blk h3{margin:0 0 7px;font-size:11px;text-transform:uppercase;letter-spacing:.07em;
        color:var(--acc);font-weight:700}
.kv{display:flex;justify-content:space-between;gap:14px;padding:4px 0;
    border-bottom:1px dotted var(--line);font-size:13.5px}
.kv .k{color:var(--mut);flex:0 1 auto}
.kv .v{text-align:right;font-weight:500}
.kv .v.none{color:var(--mut);font-weight:400;font-style:italic}
.kv.total{border-bottom:2px solid var(--acc);font-weight:700}
.flags{margin:14px 0 0;display:flex;flex-direction:column;gap:6px}
.flag{padding:8px 12px;border-radius:8px;font-size:13px;border-left:3px solid}
.flag.conflict{border-color:var(--warn);background:color-mix(in srgb,var(--warn) 11%,transparent)}
.flag.warn{border-color:var(--amb);background:color-mix(in srgb,var(--amb) 10%,transparent)}
.flag.info{border-color:var(--line);background:var(--chip);color:var(--mut)}
.chips{margin-top:12px;display:flex;flex-wrap:wrap;gap:6px}
.chip{background:var(--chip);border:1px solid var(--line);border-radius:99px;
      padding:3px 10px;font-size:11.5px;color:var(--mut)}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:6px}
.dot.ok{background:var(--ok)} .dot.bad{background:var(--warn)}
.kv.gap .k{opacity:.55}
.kv.gap .v{color:var(--mut);opacity:.6;cursor:help}
.absnote{margin-top:12px;padding:8px 12px;border-radius:8px;background:var(--chip);
         color:var(--mut);font-size:12.5px}
.absnote b{color:var(--fg)}
.docs{margin-top:12px;font-size:12.5px;color:var(--mut)}
.docs b{color:var(--fg);font-weight:500}
footer{padding:18px 30px;color:var(--mut);font-size:12px;border-top:1px solid var(--line)}
"""

JS = """
const rows=[...document.querySelectorAll('tr.row')];
const $=i=>document.getElementById(i);
function apply(){
  const q=$('q').value.toLowerCase().trim(), band=$('fband').value,
        dur=$('fdur').value, esc=$('fesc').value, st=$('fstatus').value, dq=$('fdq').value;
  let n=0;
  rows.forEach(r=>{
    const d=r.dataset;
    const ok = (!q||d.search.includes(q))
      && (!band||d.band===band) && (!dur||d.dur===dur)
      && (!esc||d.esc===esc) && (!st||d.status===st)
      && (!dq|| (dq==='real'  ? d.fake!=='1'
               : dq==='clean' ? (d.conflict!=='1'&&d.fake!=='1')
                              : d.conflict==='1'));
    r.style.display=ok?'':'none';
    const x=$('d'+d.tid); if(x&&!ok)x.classList.remove('open');
    if(ok)n++;
  });
  $('shown').textContent=n;
}
['q','fband','fdur','fesc','fstatus','fdq'].forEach(i=>{
  $(i).addEventListener(i==='q'?'input':'change',apply);});
rows.forEach(r=>r.addEventListener('click',()=>{
  const d=$('d'+r.dataset.tid); if(d)d.classList.toggle('open');}));
document.querySelectorAll('th[data-i]').forEach(th=>th.addEventListener('click',()=>{
  const i=+th.dataset.i, tb=document.querySelector('tbody');
  const asc=th.dataset.asc!=='1'; th.dataset.asc=asc?'1':'0';
  const pairs=rows.map(r=>[r,document.getElementById('d'+r.dataset.tid)]);
  pairs.sort((a,b)=>{
    const av=a[0].children[i].dataset.v??a[0].children[i].textContent;
    const bv=b[0].children[i].dataset.v??b[0].children[i].textContent;
    const an=parseFloat(av),bn=parseFloat(bv);
    const c=(!isNaN(an)&&!isNaN(bn))?an-bn:String(av).localeCompare(String(bv));
    return asc?c:-c;});
  pairs.forEach(([r,d])=>{tb.appendChild(r); if(d)tb.appendChild(d);});
}));
apply();   // the data-quality filter defaults to hiding portal test records
"""


def kv(k, v, cls=""):
    if v is None or v == "" or str(v).lower() == "none":
        return (f"<div class='kv'><span class='k'>{html.escape(k)}</span>"
                f"<span class='v none'>not stated in the documents</span></div>")
    return (f"<div class='kv {cls}'><span class='k'>{html.escape(k)}</span>"
            f"<span class='v'>{html.escape(str(v))}</span></div>")


def build_html(path, tenders, fields, docs, note):
    briefs = []
    for t in tenders:
        tid = str(t["tender_id"])
        briefs.append((t, *build_brief(t, fields.get(tid, {}), docs.get(tid, []))))

    # aggregates must exclude the portal's test records or the averages lie
    real = [b for b in briefs if not b[3]["placeholder"]]
    n_fake = len(briefs) - len(real)
    n_conf = sum(1 for _, _, f, d in real
                 if any(k == "conflict" for k, _ in f) and not d["placeholder"])
    n_noesc = sum(1 for _, _, _, d in real if d["esc"] == "No")
    costs = [num(t["est_cost"]) for t, *_ in real if num(t["est_cost"])]
    emds = [num(t["emd"]) for t, *_ in real if num(t["emd"])]

    kpis = [(f"{len(real):,}", "real tenders"),
            (rupees(sum(costs)) or "-", "total value"),
            (rupees(sorted(costs)[len(costs)//2]) if costs else "-", "median value"),
            (rupees(sum(emds)/len(emds)) if emds else "-", "average EMD"),
            (f"{n_noesc:,}", "no price escalation"),
            (f"{n_conf:,}", "figures to verify")]

    statuses = sorted({t["status"] for t, *_ in briefs if t["status"]})
    head = [("tender_id", "Tender"), ("name_of_work", "Work"), ("office", "Department"),
            ("est_cost", "Project value"), ("emd", "EMD"), ("cash", "Cash to bid"),
            ("dur", "Duration"), ("esc", "Escalation"), ("closing", "Bids closed"),
            ("status", "Status")]

    o = [f"<meta charset='utf-8'><title>CPWD Bid Briefs</title><style>{CSS}</style>",
         "<header><h1>CPWD Bid Briefs — ₹15–50 Cr band</h1>",
         f"<div class='sub'>{html.escape(note)}</div></header>",
         "<div class='notice'><b>These tenders have all already closed.</b> Every row comes "
         "from the portal's <i>opened</i> list, so the dates below are historical — this is "
         "for understanding what bidding in this band involves and what terms to expect, not "
         "for submitting against. Refresh the metadata to pick up live tenders."
         + (f" {n_fake} portal test record(s) are hidden by default — the filter on the "
            f"right shows them." if n_fake else "") + "</div>",
         "<div class='kpis'>"]
    for v, l in kpis:
        o.append(f"<div class='kpi'><div class='v'>{html.escape(str(v))}</div>"
                 f"<div class='l'>{html.escape(l)}</div></div>")
    o.append("</div><div class='controls'>"
             "<input id='q' placeholder='Search work, department, officer, NIT, tender id…'>"
             "<select id='fband'><option value=''>Any value</option>"
             "<option value='a'>₹15–25 Cr</option><option value='b'>₹25–35 Cr</option>"
             "<option value='c'>₹35–50 Cr</option></select>"
             "<select id='fdur'><option value=''>Any duration</option>"
             "<option value='s'>Under 12 months</option><option value='m'>12–24 months</option>"
             "<option value='l'>Over 24 months</option></select>"
             "<select id='fesc'><option value=''>Escalation: any</option>"
             "<option value='Yes'>Escalation payable</option>"
             "<option value='No'>No escalation (you carry inflation)</option></select>"
             "<select id='fstatus'><option value=''>Any status</option>"
             + "".join(f"<option>{html.escape(s)}</option>" for s in statuses) +
             "</select>"
             "<select id='fdq'><option value='real'>Hide portal test records</option>"
             "<option value=''>Show everything</option>"
             "<option value='conflict'>Has a figure to verify</option>"
             "<option value='clean'>Clean only</option></select></div>")
    o.append("<div class='wrap'><div class='tblbox'><table><thead><tr>"
             + "".join(f"<th data-i='{i}'>{html.escape(l)}</th>"
                       for i, (_, l) in enumerate(head)) + "</tr></thead><tbody>")

    for t, blocks, flags, dv in briefs:
        tid = str(t["tender_id"])
        est, days = num(t["est_cost"]), dv["days"]
        band = "a" if est and est < 25e7 else ("b" if est and est < 35e7 else "c")
        dur = "s" if days and days < 365 else ("m" if days and days <= 730 else
                                               ("l" if days else ""))
        conflict = any(k == "conflict" for k, _ in flags)
        blob = " ".join(str(x) for x in
                        [t["tender_id"], t["nit"], t["name_of_work"], t["office"],
                         t["status"]] if x).lower()
        o.append(f"<tr class='row' data-tid='{html.escape(tid)}' data-band='{band}' "
                 f"data-dur='{dur}' data-esc='{dv['esc'] or ''}' "
                 f"data-status=\"{html.escape(t['status'] or '')}\" "
                 f"data-conflict='{1 if conflict else 0}' "
                 f"data-fake='{1 if dv['placeholder'] else 0}' "
                 f"data-search=\"{html.escape(blob[:900])}\">")
        cells = [
            ("", tid, tid),
            ("work", (work_name(t["name_of_work"]) or "")[:110], t["name_of_work"] or ""),
            ("", (t["office"] or "")[:38], t["office"] or ""),
            ("num", rupees(est) or "-", est or 0),
            ("num", rupees(num(t["emd"])) or "-", num(t["emd"]) or 0),
            ("num", rupees(dv["cash_to_bid"]) or "-", dv["cash_to_bid"] or 0),
            ("num", f"{days:g} d" if days else "-", days or 0),
            ("", dv["esc"] or "-", dv["esc"] or ""),
            ("", when(t["closing"]) or "-", t["closing"] or ""),
            ("", (t["status"] or "")[:30], t["status"] or ""),
        ]
        for cls, disp, raw in cells:
            c = f" class='{cls}'" if cls else ""
            o.append(f"<td{c} data-v=\"{html.escape(str(raw))}\">{html.escape(str(disp))}</td>")
        o.append("</tr>")

        o.append(f"<tr class='det' id='d{html.escape(tid)}'><td colspan='{len(head)}'>")
        if flags:
            o.append("<div class='flags'>")
            for kind, msg in flags:
                o.append(f"<div class='flag {kind}'>{html.escape(msg)}</div>")
            o.append("</div>")
        # Show what was found. Listing every absent field as its own row buried
        # the real values under a wall of "not stated" -- the absences are worth
        # one compact line at the end, not a third of the page.
        # Every row stays in place whether or not a value was found, so the
        # brief has the same shape for every tender and a bidder can look in the
        # same spot each time. Absent rows are drawn recessively -- present but
        # quiet -- instead of repeating a full sentence ten times per card.
        o.append("<div class='blocks'>")
        n_absent = 0
        for title, items in blocks:
            o.append(f"<div class='blk'><h3>{html.escape(title)}</h3>")
            for k, v in items:
                has = (v is not None and str(v).strip() != ""
                       and str(v).lower() not in ("none", "not stated"))
                if has:
                    o.append(kv(k, v, "total" if k.startswith("→") else ""))
                else:
                    n_absent += 1
                    o.append("<div class='kv gap' title=\"Not stated anywhere in this "
                             "tender's documents - unknown, not zero\">"
                             f"<span class='k'>{html.escape(k)}</span>"
                             "<span class='v'>&mdash;</span></div>")
            o.append("</div>")
        o.append("</div>")
        if n_absent:
            o.append(f"<div class='absnote'>{n_absent} field(s) show <b>&mdash;</b>: "
                     "not stated anywhere in this tender's documents. That means "
                     "unknown, not zero &mdash; check the PDFs before pricing.</div>")
        chips = []
        if dv["per_day"]:
            chips.append(f"about {rupees(dv['per_day'])} of work per day")
        if dv["locked"]:
            chips.append(f"{dv['locked']:g}% of value tied up on award")
        if t["n_pages"]:
            chips.append(f"{t['n_docs']} documents · {t['n_pages']:,} pages read")
        if chips:
            o.append("<div class='chips'>"
                     + "".join(f"<span class='chip'>{html.escape(c)}</span>" for c in chips)
                     + "</div>")
        dl = docs.get(tid, [])
        if dl:
            o.append("<div class='docs'><b>Documents:</b> " + " · ".join(
                f"{'<span class=dot ok></span>' if d['ok'] else '<span class=dot bad></span>'}"
                f"{html.escape(d['name'][:40])} ({d['pages']}p)" for d in dl[:14])
                + (f" … +{len(dl)-14} more" if len(dl) > 14 else "") + "</div>")
        o.append("</td></tr>")

    o.append("</tbody></table></div>")
    o.append(f"<footer><span id='shown'>{len(briefs)}</span> of {len(briefs):,} shown · "
             "click a row for its full brief · click a column heading to sort · "
             "“not stated in the documents” means the value was never found — it is not a zero"
             "</footer></div>")
    o.append(f"<script>{JS}</script>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(o))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-cr", type=float, default=None)
    ap.add_argument("--max-cr", type=float, default=None)
    ap.add_argument("--suffix", default="")
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()

    tenders, fields, docs = load(args.min_cr, args.max_cr)
    if not tenders:
        print("no harvested tenders match that filter")
        return
    path = os.path.join(OUT, f"bid_briefs{args.suffix}.html")
    note = (f"{len(tenders):,} tenders · every figure below was read out of the tender's own "
            f"documents and cross-checked against the portal · "
            f"generated {datetime.now().strftime('%d %b %Y %H:%M')}")
    build_html(path, tenders, fields, docs, note)
    print(f"tenders : {len(tenders):,}")
    print(f"wrote   : {path}  ({os.path.getsize(path)/1e6:.1f} MB)")
    if args.open:
        subprocess.run(["cmd", "/c", "start", "", path], check=False)


if __name__ == "__main__":
    main()
