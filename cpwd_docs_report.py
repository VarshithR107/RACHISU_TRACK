"""
Arrange everything harvested from the tender documents into readable outputs.

Joins three sources into one row per tender:
  * list metadata   (cpwd_tenders.db      -> office, status, closing, EMD ...)
  * detail page     (cpwd_documents.db    -> procurement/bid/tender type ...)
  * document text   (cpwd_documents.db    -> ~30 fields parsed out of the NITs)

Outputs (into cpwd_output/):
  tender_master[_suffix].csv    one row per tender, every field
  tender_master[_suffix].xlsx   same, plus a Documents sheet and a Summary sheet
  tender_dossiers[_suffix].html browsable report: filter/sort + per-tender dossier

  python cpwd_docs_report.py                     # everything harvested
  python cpwd_docs_report.py --min-cr 15 --max-cr 50 --suffix _15_50cr
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sqlite3
import zlib
from datetime import datetime

import pandas as pd
from openpyxl.styles import PatternFill

from cpwd_field_extract import FIELD_ORDER

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "cpwd_output")
META_DB = os.path.join(OUT, "cpwd_tenders.db")
DOCS_DB = os.path.join(OUT, "cpwd_documents.db")

LIST_COLS = ["tender_id", "nit", "name_of_work", "office", "est_cost", "emd",
             "closing", "opening", "status"]
DETAIL_COLS = ["procurement_type", "bid_type", "tender_type",
               "competitive_bidding", "doc_count", "fetched_at"]
# per-tender confidence roll-up, prefixed so it cannot collide with a parsed field
CONF_COLS = {"n_fields": "conf_n_fields", "mean_score": "conf_mean_score",
             "n_low": "conf_n_low", "n_conflict": "conf_n_conflict",
             "low_fields": "conf_low_fields", "conflicts": "conf_conflicts",
             "n_ocr_pages": "conf_n_ocr_pages", "mean_ocr_conf": "conf_mean_ocr_conf"}


def load(min_cr=None, max_cr=None) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    con = sqlite3.connect(DOCS_DB)
    con.execute("ATTACH DATABASE ? AS meta", (META_DB,))

    where, params = ["1=1"], []
    if min_cr is not None:
        where.append("m.est_cost >= ?")
        params.append(min_cr * 1e7)
    if max_cr is not None:
        where.append("m.est_cost <= ?")
        params.append(max_cr * 1e7)

    tenders = pd.read_sql_query(f"""
        SELECT {', '.join('m.' + c for c in LIST_COLS)},
               {', '.join('d.' + c for c in DETAIL_COLS)},
               p.state AS harvest_state, p.n_docs, p.n_pages, p.n_chars
          FROM tender_detail d
          JOIN meta.tenders m
            ON m.tender_id = d.tender_id AND m.list_type = d.list_type
          LEFT JOIN progress p ON p.tender_id = d.tender_id
         WHERE {' AND '.join(where)}
         ORDER BY m.est_cost DESC""", con, params=params)

    fields = pd.read_sql_query(
        "SELECT tender_id, field, value, source, score, conf_band, reasons, "
        "       doc_uid, page_no "
        "  FROM tender_fields", con)
    conf_roll = pd.read_sql_query(
        f"SELECT tender_id, {', '.join(CONF_COLS)} FROM tender_confidence", con)
    docs = pd.read_sql_query("""
        SELECT doc_uid, tender_id, docid, file_name, description, size_bytes,
               uploaded_date, n_pages, n_chars, n_lines, extract_ok, error
          FROM documents ORDER BY tender_id, file_name""", con)
    con.close()

    if not fields.empty:
        wide = fields.pivot_table(index="tender_id", columns="field",
                                  values="value", aggfunc="first").reset_index()
        wide.columns.name = None
        tenders = tenders.merge(wide, on="tender_id", how="left")

    if not conf_roll.empty:
        tenders = tenders.merge(conf_roll.rename(columns=CONF_COLS),
                                on="tender_id", how="left")

    # a file-name roll-up is far more readable than a separate lookup
    if not docs.empty:
        roll = (docs.groupby("tender_id")["file_name"]
                    .apply(lambda s: " | ".join(s.astype(str))).rename("document_files"))
        tenders = tenders.merge(roll, on="tender_id", how="left")

    # order columns sensibly: identity -> money -> dates -> terms -> plumbing
    lead = [c for c in LIST_COLS + DETAIL_COLS if c in tenders.columns]
    parsed = [c for c in FIELD_ORDER if c in tenders.columns]
    rest = [c for c in tenders.columns if c not in lead + parsed]
    tenders = tenders[lead + parsed + rest]
    return tenders, docs, fields


def _excel_safe(df):
    """Portal-supplied text starting with = + - @ is executed as a formula by
    Excel. Prefix those cells with an apostrophe so they stay literal."""
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(
                lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v)
    return out


def write_excel(path, tenders, docs, fields):
    n_conflict = int(pd.to_numeric(tenders.get("conf_n_conflict"),
                                   errors="coerce").fillna(0).gt(0).sum()) \
        if "conf_n_conflict" in tenders else 0
    summary = pd.DataFrame({
        "metric": ["tenders", "documents", "pdf pages", "text characters",
                   "total estimated cost (Cr)", "median estimated cost (Cr)",
                   "avg EMD % of cost",
                   "extracted field values", "low-confidence values",
                   "values conflicting with the portal",
                   "tenders needing review", "mean field confidence", "generated"],
        "value": [
            len(tenders), len(docs),
            int(docs["n_pages"].fillna(0).sum()) if not docs.empty else 0,
            int(docs["n_chars"].fillna(0).sum()) if not docs.empty else 0,
            round(tenders["est_cost"].sum() / 1e7, 1) if len(tenders) else 0,
            round(tenders["est_cost"].median() / 1e7, 2) if len(tenders) else 0,
            round(pd.to_numeric(tenders.get("emd_pct_of_cost"), errors="coerce").mean(), 3)
            if "emd_pct_of_cost" in tenders else None,
            len(fields),
            int((fields["conf_band"] == "low").sum()) if not fields.empty else 0,
            int(fields["reasons"].fillna("").str.contains("CONFLICTS").sum())
            if not fields.empty else 0,
            n_conflict,
            round(pd.to_numeric(tenders.get("conf_mean_score"), errors="coerce").mean(), 3)
            if "conf_mean_score" in tenders else None,
            datetime.now().strftime("%Y-%m-%d %H:%M"),
        ]})

    # long-format confidence sheet: every extracted value with why it scored so
    conf = fields.copy()
    if not conf.empty:
        conf["conflicts_portal"] = conf["reasons"].fillna("").str.contains("CONFLICTS")
        order = {"low": 0, "medium": 1, "high": 2, "unknown": 3}
        conf = (conf.assign(_o=conf["conf_band"].map(order).fillna(3))
                    .sort_values(["conflicts_portal", "_o", "score"],
                                 ascending=[False, True, True])
                    .drop(columns="_o"))
        conf = conf[["tender_id", "field", "value", "source", "score",
                     "conf_band", "conflicts_portal", "reasons"]]

    sheets = [("Summary", summary), ("Tenders", tenders),
              ("Confidence", conf), ("Documents", docs)]
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets:
            _excel_safe(df).to_excel(xw, sheet_name=name, index=False)
        for name, df in sheets[1:]:
            ws = xw.sheets[name]
            ws.freeze_panes = "A2"
            if len(df):
                ws.auto_filter.ref = ws.dimensions
            for i, col in enumerate(df.columns, 1):
                width = min(60, max(12, int(df[col].astype(str).str.len().head(300).max() or 12) + 2))
                ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = width

        # colour the rows a human should actually look at
        if not conf.empty:
            ws = xw.sheets["Confidence"]
            red = PatternFill("solid", fgColor="F8D2C8")
            amber = PatternFill("solid", fgColor="FBEBC8")
            for r, rec in enumerate(conf.to_dict("records"), start=2):
                fill = red if rec["conflicts_portal"] else (
                    amber if rec["conf_band"] == "low" else None)
                if fill:
                    for c in range(1, len(conf.columns) + 1):
                        ws.cell(row=r, column=c).fill = fill


# --------------------------------------------------------------------- HTML
CSS = """
:root{--bg:#fbfbfa;--fg:#1a1a18;--mut:#6b6b66;--line:#e2e2dd;--card:#fff;--acc:#8a5a2b;--warn:#b4451f;--ok:#3f7d4e;--mid:#b8862b}
/* the explicit-toggle rule must be its own block: joining it to the @media below
   with a comma made the whole rule invalid, so data-theme=dark never applied */
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#16161a;--fg:#ececea;--mut:#9a9a94;--line:#2c2c33;--card:#1e1e24;--acc:#d9a066;--warn:#e0764a;--ok:#6fbf85;--mid:#d8b45c}}
:root[data-theme=dark]{--bg:#16161a;--fg:#ececea;--mut:#9a9a94;--line:#2c2c33;--card:#1e1e24;--acc:#d9a066;--warn:#e0764a;--ok:#6fbf85;--mid:#d8b45c}
:root[data-theme=light]{--bg:#fbfbfa;--fg:#1a1a18;--mut:#6b6b66;--line:#e2e2dd;--card:#fff;--acc:#8a5a2b;--warn:#b4451f;--ok:#3f7d4e;--mid:#b8862b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
header{padding:28px 32px 18px;border-bottom:1px solid var(--line)}
h1{margin:0 0 6px;font-size:22px;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:13px}
.kpis{display:flex;flex-wrap:wrap;gap:10px;padding:18px 32px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;min-width:130px}
.kpi .v{font-size:20px;font-weight:600;font-variant-numeric:tabular-nums}
.kpi .l{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em;margin-top:2px}
.controls{padding:0 32px 14px;display:flex;gap:10px;flex-wrap:wrap}
input,select{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px 11px;font-size:14px}
input#q{flex:1;min-width:260px}
.wrap{padding:0 32px 40px}
.tblbox{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:9px 11px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--bg);position:sticky;top:0;cursor:pointer;white-space:nowrap;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut)}
tr.row:hover{background:color-mix(in srgb,var(--acc) 7%,transparent)}
tr.row{cursor:pointer}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.work{max-width:420px}
.det{display:none;background:color-mix(in srgb,var(--acc) 4%,transparent)}
.det.open{display:table-row}
.det td{padding:16px 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px 22px}
.f{display:flex;justify-content:space-between;gap:12px;border-bottom:1px dotted var(--line);padding:4px 0}
.f .k{color:var(--mut);font-size:12px}
.f .v{font-weight:500;text-align:right}
.sect{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--acc);margin:16px 0 6px;font-weight:600}
.docs{font-size:12px}
.docs li{margin:3px 0}
.pill{display:inline-block;padding:2px 8px;border-radius:99px;font-size:11px;border:1px solid var(--line);background:var(--bg)}
.miss{color:var(--warn)}
/* --- extraction confidence --- */
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-left:7px;vertical-align:middle;flex:none}
.dot.high{background:var(--ok)}
.dot.medium{background:var(--mid)}
.dot.low{background:var(--warn)}
.dot.conflict{background:var(--warn);box-shadow:0 0 0 3px color-mix(in srgb,var(--warn) 28%,transparent)}
.f.low .v{color:var(--warn)}
.f[title]{cursor:help}
.review{border:1px solid var(--warn);border-radius:9px;padding:10px 14px;margin:14px 0 4px;
         background:color-mix(in srgb,var(--warn) 9%,transparent)}
.review .sect{margin-top:0;color:var(--warn)}
.review ul{margin:6px 0 0;padding-left:18px;font-size:12.5px}
.review li{margin:3px 0}
.review code{font-size:12px;color:var(--mut)}
td.conf{white-space:nowrap;font-variant-numeric:tabular-nums}
footer{padding:20px 32px;color:var(--mut);font-size:12px;border-top:1px solid var(--line)}
"""

JS = """
const rows=[...document.querySelectorAll('tr.row')];
function apply(){
  const q=document.getElementById('q').value.toLowerCase().trim();
  const st=document.getElementById('fstatus').value;
  const cf=document.getElementById('fconf').value;
  let n=0;
  rows.forEach(r=>{
    const okq=!q||r.dataset.search.includes(q);
    const oks=!st||r.dataset.status===st;
    const okc=!cf||(cf==='conflict'?r.dataset.conflict==='1'
                 :cf==='low'?r.dataset.low==='1'
                 :cf==='review'?(r.dataset.conflict==='1'||r.dataset.low==='1')
                 :cf==='clean'?(r.dataset.conflict!=='1'&&r.dataset.low!=='1'):true);
    const show=okq&&oks&&okc; r.style.display=show?'':'none';
    const d=document.getElementById('d'+r.dataset.tid);
    if(d&&!show)d.classList.remove('open');
    if(show)n++;
  });
  document.getElementById('shown').textContent=n;
}
document.getElementById('q').addEventListener('input',apply);
document.getElementById('fstatus').addEventListener('change',apply);
document.getElementById('fconf').addEventListener('change',apply);
rows.forEach(r=>r.addEventListener('click',()=>{
  const d=document.getElementById('d'+r.dataset.tid); if(d)d.classList.toggle('open');
}));
document.querySelectorAll('th[data-i]').forEach(th=>th.addEventListener('click',()=>{
  const i=+th.dataset.i, tb=document.querySelector('tbody');
  const asc=th.dataset.asc!=='1'; th.dataset.asc=asc?'1':'0';
  const pairs=rows.map(r=>[r,document.getElementById('d'+r.dataset.tid)]);
  pairs.sort((a,b)=>{
    const av=a[0].children[i].dataset.v??a[0].children[i].textContent;
    const bv=b[0].children[i].dataset.v??b[0].children[i].textContent;
    const an=parseFloat(av),bn=parseFloat(bv);
    const c=(!isNaN(an)&&!isNaN(bn))?an-bn:String(av).localeCompare(String(bv));
    return asc?c:-c;
  });
  pairs.forEach(([r,d])=>{tb.appendChild(r); if(d)tb.appendChild(d);});
}));
"""

SECTIONS = [
    ("Identity", ["tender_id", "nit", "nit_no", "office", "invited_by_office",
                  "inviting_officer", "engineer_in_charge", "accepting_authority"]),
    ("Scope & type", ["name_of_work", "name_of_work_pdf", "procurement_type",
                      "tender_type", "bid_type", "rate_type", "work_category",
                      "competitive_bidding", "bid_system"]),
    # the *_num fields are the ones cross-checked against the portal's own
    # figures, so they carry the only genuinely high-confidence scores -- they
    # must be visible, not just folded into the roll-up
    ("Money", ["est_cost", "estimated_cost", "estimated_cost_num",
               "emd", "earnest_money", "earnest_money_num", "emd_pct_of_cost",
               "emd_ratio_suspect", "cost_of_bid_document",
               "cost_of_bid_document_num", "performance_guarantee",
               "security_deposit", "water_charges", "compensation_for_delay"]),
    ("Timeline", ["closing", "bid_submission_deadline", "opening",
                  "doc_opening_datetime", "financial_bid_opening",
                  "pre_bid_meeting", "period_of_completion", "completion_days",
                  "bid_validity", "defect_liability", "milestone_count"]),
    ("Eligibility", ["eligible_classes", "enlisting_authority", "dsc_class",
                     "status", "harvest_state"]),
    ("Other terms", ["mobilization_advance", "price_escalation",
                     "schedule_of_rates", "gst_inclusive", "email", "phone"]),
]

PRETTY = {
    "tender_id": "Tender ID", "nit": "NIT (list)", "nit_no": "NIT (from PDF)",
    "est_cost": "Estimated cost (list)", "estimated_cost": "Estimated cost (PDF)",
    "emd": "EMD (list)", "earnest_money": "EMD (PDF)",
    "emd_pct_of_cost": "EMD % of cost", "name_of_work": "Name of work (list)",
    "name_of_work_pdf": "Name of work (PDF)", "closing": "Bid closing (list)",
    "opening": "Bid opening (list)", "harvest_state": "Harvest state",
    "estimated_cost_num": "Estimated cost (parsed ↔ portal)",
    "earnest_money_num": "EMD (parsed ↔ portal)",
    "cost_of_bid_document_num": "Bid document cost (parsed)",
    "emd_ratio_suspect": "EMD/cost ratio suspect",
}

# every key any section renders -- anything extracted but absent from this set
# is caught by the "Other extracted values" block so nothing is silently dropped
SECTION_KEYS = {k for _, keys in SECTIONS for k in keys}


def fmt(k, v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return None
    if k in ("est_cost", "emd") and isinstance(v, (int, float)):
        return f"₹{v/1e7:,.2f} Cr" if v >= 1e7 else f"₹{v:,.0f}"
    if isinstance(v, float) and v.is_integer():
        return f"{int(v):,}"
    return str(v)


def build_html(path, tenders, docs, fields, title, note):
    # doc_uid -> file name, so an extracted value can cite the document it was
    # read from rather than an opaque row id
    doc_names = dict(zip(docs["doc_uid"], docs["file_name"]))         if "doc_uid" in docs else {}
    by_doc = {}
    for r in docs.to_dict("records"):
        by_doc.setdefault(r["tender_id"], []).append(r)

    # {tender_id: {field: {value, score, band, reasons, conflict}}}
    by_conf = {}
    for r in fields.to_dict("records"):
        reasons = r.get("reasons") or ""
        by_conf.setdefault(str(r["tender_id"]), {})[r["field"]] = {
            "score": r.get("score"), "band": r.get("conf_band") or "unknown",
            "source": r.get("source") or "", "value": r.get("value"),
            "reasons": reasons, "conflict": "CONFLICTS" in reasons,
            "doc_uid": r.get("doc_uid"), "page_no": r.get("page_no"),
        }

    n_low_v = int((fields["conf_band"] == "low").sum()) if not fields.empty else 0
    n_conf_v = int(fields["reasons"].fillna("").str.contains("CONFLICTS").sum()) \
        if not fields.empty else 0
    n_review = sum(1 for c in by_conf.values()
                   if any(d["conflict"] or d["band"] == "low" for d in c.values()))

    tot = tenders["est_cost"].sum() if len(tenders) else 0
    kpis = [
        (f"{len(tenders):,}", "tenders"),
        (f"{int(docs['n_pages'].fillna(0).sum()):,}" if not docs.empty else "0", "PDF pages read"),
        (f"{len(docs):,}", "documents"),
        (f"₹{tot/1e7:,.0f} Cr", "total value"),
        (f"₹{tenders['est_cost'].median()/1e7:,.1f} Cr" if len(tenders) else "-", "median value"),
        (f"{int(docs['n_chars'].fillna(0).sum())/1e6:,.1f} M" if not docs.empty else "0", "characters of text"),
        (f"{len(fields):,}", "field values extracted"),
        (f"{n_conf_v:,}", "conflict with portal"),
        (f"{n_review:,}", "tenders needing review"),
    ]
    statuses = sorted(x for x in tenders["status"].dropna().unique())

    head_cols = [("tender_id", "Tender"), ("nit", "NIT"), ("name_of_work", "Name of work"),
                 ("office", "Office"), ("est_cost", "Est. cost"),
                 ("period_of_completion", "Completion"), ("closing", "Closing"),
                 ("n_docs", "Docs"), ("n_pages", "Pages"), ("status", "Status"),
                 ("__conf", "Confidence")]

    out = [f"<meta charset='utf-8'><title>{html.escape(title)}</title><style>{CSS}</style>",
           f"<header><h1>{html.escape(title)}</h1>"
           f"<div class='sub'>{html.escape(note)}</div></header>",
           "<div class='kpis'>"]
    for v, l in kpis:
        out.append(f"<div class='kpi'><div class='v'>{html.escape(v)}</div><div class='l'>{html.escape(l)}</div></div>")
    out.append("</div>")
    out.append("<div class='controls'>"
               "<input id='q' placeholder='Search tender id, NIT, work, office, officer, any extracted field...'>"
               "<select id='fstatus'><option value=''>All statuses</option>"
               + "".join(f"<option>{html.escape(s)}</option>" for s in statuses)
               + "</select>"
               "<select id='fconf'>"
               "<option value=''>Any confidence</option>"
               "<option value='review'>Needs review (conflict or low)</option>"
               "<option value='conflict'>Conflicts with portal</option>"
               "<option value='low'>Has a low-confidence value</option>"
               "<option value='clean'>Clean only</option>"
               "</select></div>")
    out.append("<div class='wrap'><div class='tblbox'><table><thead><tr>"
               + "".join(f"<th data-i='{i}'>{html.escape(lbl)}</th>"
                         for i, (_, lbl) in enumerate(head_cols))
               + "</tr></thead><tbody>")

    for rec in tenders.to_dict("records"):
        tid = str(rec.get("tender_id"))
        cmap = by_conf.get(tid, {})
        conflicts = {k: d for k, d in cmap.items() if d["conflict"]}
        lows = {k: d for k, d in cmap.items()
                if d["band"] == "low" and k not in conflicts}
        blob = " ".join(str(v).lower() for v in rec.values() if v is not None and str(v) != "nan")
        out.append(f"<tr class='row' data-tid='{html.escape(tid)}' "
                   f"data-status=\"{html.escape(str(rec.get('status') or ''))}\" "
                   f"data-conflict='{1 if conflicts else 0}' "
                   f"data-low='{1 if lows else 0}' "
                   f"data-search=\"{html.escape(blob[:3000])}\">")
        for key, _ in head_cols:
            if key == "__conf":
                mean = rec.get("conf_mean_score")
                mean = None if mean is None or str(mean) == "nan" else float(mean)
                if conflicts:
                    lbl, dot, why = f"{len(conflicts)} conflict", "conflict", \
                        "; ".join(f"{k}: {d['reasons']}" for k, d in conflicts.items())
                elif lows:
                    lbl, dot, why = f"{len(lows)} low", "low", \
                        "; ".join(f"{k}: {d['reasons']}" for k, d in lows.items())
                elif cmap:
                    lbl, dot, why = "ok", ("high" if (mean or 0) >= 0.85 else "medium"), \
                        f"{len(cmap)} values, mean score {mean:.2f}" if mean else ""
                else:
                    lbl, dot, why = "-", "", "no fields extracted"
                # sort key: conflicts first, then lows, then by mean score
                sv = -2 if conflicts else (-1 if lows else (mean if mean is not None else 9))
                txt = f"{lbl}" + (f" · {mean:.2f}" if mean is not None and not conflicts and not lows else "")
                dot_html = f"<span class='dot {dot}'></span>" if dot else ""
                out.append(f"<td class='conf' data-v='{sv}' title=\"{html.escape(why[:400])}\">"
                           f"{html.escape(txt)}{dot_html}</td>")
                continue
            v = rec.get(key)
            disp = fmt(key, v) or ""
            cls = " class='num'" if key in ("est_cost", "n_docs", "n_pages") else (
                " class='work'" if key == "name_of_work" else "")
            raw = "" if v is None or str(v) == "nan" else html.escape(str(v))
            out.append(f"<td{cls} data-v=\"{raw}\">{html.escape(disp)}</td>")
        out.append("</tr>")

        # ---- dossier row
        out.append(f"<tr class='det' id='d{html.escape(tid)}'><td colspan='{len(head_cols)}'>")

        # what a human should check first, before reading anything else
        if conflicts or lows:
            out.append("<div class='review'><div class='sect'>Needs review</div><ul>")
            for k, d in list(conflicts.items()) + list(lows.items()):
                tag = "conflicts with the portal" if d["conflict"] else "low confidence"
                out.append(
                    f"<li><b>{html.escape(PRETTY.get(k, k.replace('_',' ')))}</b> "
                    f"= {html.escape(str(d['value'])[:60])} — {tag} "
                    f"(score {d['score']}) <code>{html.escape(d['reasons'][:200])}</code></li>")
            out.append("</ul></div>")

        def item(k):
            """One label/value pair, annotated with how much to trust it."""
            d = fmt(k, rec.get(k))
            if not d:
                return None
            c = cmap.get(k)
            dot = tip = klass = ""
            if c:
                b = "conflict" if c["conflict"] else c["band"]
                dot = f"<span class='dot {b}'></span>"
                where = ""
                # pandas turns a SQL NULL into NaN, which is truthy -- a plain
                # `if c.get("page_no")` passes and then int(NaN) raises
                pno = c.get("page_no")
                if pno is not None and pd.notna(pno):
                    fname = doc_names.get(c.get("doc_uid")) or "document"
                    where = f" · found on p.{int(pno)} of {fname}"
                tip = (f" title=\"score {c['score']} · "
                       f"{html.escape(c['reasons'][:220])}{html.escape(where[:160])}\"")
                klass = " low" if (c["conflict"] or c["band"] == "low") else ""
            return (f"<div class='f{klass}'{tip}><span class='k'>{html.escape(PRETTY.get(k, k.replace('_',' ')))}</span>"
                    f"<span class='v'>{html.escape(d)}{dot}</span></div>")

        for sect, keys in SECTIONS:
            items = [x for x in (item(k) for k in keys) if x]
            if items:
                out.append(f"<div class='sect'>{html.escape(sect)}</div><div class='grid'>{''.join(items)}</div>")

        extra = [x for x in (item(k) for k in sorted(cmap) if k not in SECTION_KEYS) if x]
        if extra:
            out.append("<div class='sect'>Other extracted values</div>"
                       f"<div class='grid'>{''.join(extra)}</div>")
        dl = by_doc.get(tid, [])
        if dl:
            out.append("<div class='sect'>Documents read</div><ul class='docs'>")
            for d in dl:
                bits = [f"<b>{html.escape(str(d['file_name']))}</b>"]
                if d.get("description"):
                    bits.append(html.escape(str(d["description"])))
                bits.append(f"{int(d['n_pages'] or 0)} pages")
                bits.append(f"{int(d['n_lines'] or 0):,} lines")
                if d.get("size_bytes"):
                    bits.append(f"{int(d['size_bytes'])/1e6:.2f} MB")
                if d.get("error"):
                    bits.append(f"<span class='miss'>{html.escape(str(d['error'])[:80])}</span>")
                out.append("<li>" + " · ".join(bits) + "</li>")
            out.append("</ul>")
        missing = [k for k in FIELD_ORDER if k in tenders.columns
                   and (rec.get(k) is None or str(rec.get(k)) == "nan")]
        if missing:
            out.append("<div class='sect'>Not found in this tender's documents</div>"
                       "<div class='docs'>"
                       + " ".join(f"<span class='pill miss'>{html.escape(m.replace('_',' '))}</span>"
                                  for m in missing) + "</div>")
        out.append("</td></tr>")

    out.append("</tbody></table></div>")
    out.append(f"<footer><span id='shown'>{len(tenders)}</span> of {len(tenders):,} tenders shown "
               "&middot; click any row for its full dossier &middot; click a column header to sort "
               "&middot; every line of every document is stored in cpwd_documents.db "
               "(search it with <code>python cpwd_search.py \"...\"</code>)"
               "<div style='margin-top:8px'>Confidence: "
               "<span class='dot high'></span> high (&ge;0.85) "
               "<span class='dot medium'></span> medium "
               "<span class='dot low'></span> low (&lt;0.60) "
               "<span class='dot conflict'></span> disagrees with the portal's own figure "
               "&middot; hover any value for the reasons behind its score"
               f"&middot; {n_low_v:,} of {len(fields):,} values scored low</div>"
               "</footer></div>")
    out.append(f"<script>{JS}</script>")

    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-cr", type=float, default=None)
    ap.add_argument("--max-cr", type=float, default=None)
    ap.add_argument("--suffix", default="")
    args = ap.parse_args()

    tenders, docs, fields = load(args.min_cr, args.max_cr)
    if tenders.empty:
        print("no harvested tenders match that filter yet")
        return
    keep = set(tenders["tender_id"])
    docs = docs[docs["tender_id"].isin(keep)]
    fields = fields[fields["tender_id"].isin(keep)]

    base = os.path.join(OUT, f"tender_master{args.suffix}")
    tenders.to_csv(base + ".csv", index=False, encoding="utf-8-sig")
    write_excel(base + ".xlsx", tenders, docs, fields)

    band = ""
    if args.min_cr or args.max_cr:
        band = f" · ₹{args.min_cr or 0:g}–{args.max_cr or '∞'} Cr band"
    note = (f"Every document of every tender, read line by line. "
            f"{len(docs):,} documents · "
            f"{int(docs['n_pages'].fillna(0).sum()):,} PDF pages · "
            f"generated {datetime.now().strftime('%d %b %Y %H:%M')}")
    build_html(os.path.join(OUT, f"tender_dossiers{args.suffix}.html"),
               tenders, docs, fields, "CPWD Tender Dossiers" + band, note)

    n_conflict = int(fields["reasons"].fillna("").str.contains("CONFLICTS").sum()) \
        if not fields.empty else 0
    n_low = int((fields["conf_band"] == "low").sum()) if not fields.empty else 0
    print(f"tenders : {len(tenders):,}")
    print(f"documents: {len(docs):,}  pages: {int(docs['n_pages'].fillna(0).sum()):,}")
    print(f"columns : {len(tenders.columns)}")
    print(f"fields  : {len(fields):,} values  "
          f"({n_low:,} low confidence, {n_conflict:,} conflicting with the portal)")
    print("wrote:")
    for p in (base + ".csv", base + ".xlsx",
              os.path.join(OUT, f"tender_dossiers{args.suffix}.html")):
        print(f"   {p}  ({os.path.getsize(p)/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
