"""
Build a self-contained interactive dashboard from cpwd_tenders.db.

    python build_dashboard.py

Reads cpwd_output/cpwd_tenders.db and writes cpwd_output/dashboard.html
(open by double-click). Works on whatever data is in the DB so far, so it can
be re-run any time the crawl has progressed.

The dashboard is built for tender-bidding intelligence:
  - KPIs (count, total/median estimated value, EMD coverage, regions)
  - Status mix, value-band distribution, top regions, work-type mix,
    EMD-ratio distribution, financial-year timeline
  - A fully filterable / searchable / sortable table of every tender
"""

import json
import os
import re
import sqlite3
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "cpwd_output", "cpwd_tenders.db")
OUT = os.path.join(HERE, "cpwd_output", "dashboard.html")

# validated categorical palette (dataviz skill reference instance)
CAT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]


def rupee(n):
    """Indian-format a number of rupees into a compact ₹ string."""
    if n is None:
        return "—"
    n = float(n)
    if n >= 1e7:
        return f"₹{n/1e7:.2f} Cr"
    if n >= 1e5:
        return f"₹{n/1e5:.2f} L"
    return f"₹{n:,.0f}"


def region_of(office):
    if not office:
        return "Unknown"
    return office.split(" - ")[0].strip() or "Unknown"


WORK_TYPES = [
    ("Electrical / E&M", r"electric|e&m|e and m|moei|transformer|dg set|substation|sub station|led|pump|feeder|lift"),
    ("Construction", r"construction|building|block|hostel|quarter|structure"),
    ("Maintenance / Repair", r"maintenance|\bm/o\b|\bmo\b|repair|\ba/r\b|\bar &|running maintenance|upkeep"),
    ("Renovation / Upgradation", r"renovation|upgradation|refurbish|improvement"),
    ("Civil / Finishing", r"\bcivil\b|painting|tile|flooring|plaster|waterproof|furniture|wood"),
    ("Water / Sanitary", r"water supply|sanitary|plumbing|sewer|drainage|toilet"),
    ("Roads / External", r"\broad\b|pavement|boundary wall|landscap|horticulture|external develop"),
    ("Services / Manpower", r"manpower|outsourc|housekeep|security|computer operator|sweeper|services of"),
]


def work_type_of(name):
    n = (name or "").lower()
    for label, pat in WORK_TYPES:
        if re.search(pat, n):
            return label
    return "Other"


def value_band(c):
    if c is None:
        return "Unknown"
    if c < 1e5:
        return "< ₹1 L"
    if c < 5e5:
        return "₹1–5 L"
    if c < 1e6:
        return "₹5–10 L"
    if c < 5e6:
        return "₹10–50 L"
    if c < 1e7:
        return "₹50 L–1 Cr"
    if c < 5e7:
        return "₹1–5 Cr"
    if c < 25e7:
        return "₹5–25 Cr"
    return "> ₹25 Cr"


BAND_ORDER = ["< ₹1 L", "₹1–5 L", "₹5–10 L", "₹10–50 L", "₹50 L–1 Cr",
              "₹1–5 Cr", "₹5–25 Cr", "> ₹25 Cr", "Unknown"]


def emd_ratio_band(cost, emd):
    if not cost or not emd or cost <= 0:
        return None
    r = emd / cost * 100
    if r < 1:
        return "< 1%"
    if r < 1.9:
        return "1–1.9%"
    if r <= 2.1:
        return "~2%"
    if r <= 3:
        return "2.1–3%"
    if r <= 5:
        return "3–5%"
    return "> 5%"


RATIO_ORDER = ["< 1%", "1–1.9%", "~2%", "2.1–3%", "3–5%", "> 5%"]


def fy_of(closing):
    # closing like DD/MM/YYYY HH:MM
    m = re.search(r"/(\d{4})", closing or "")
    if not m:
        return "Unknown"
    y = int(m.group(1))
    mm = re.match(r"\d{2}/(\d{2})/", closing or "")
    month = int(mm.group(1)) if mm else 1
    fy = y if month >= 4 else y - 1
    return f"{fy}-{str(fy+1)[2:]}"


def main():
    if not os.path.exists(DB):
        raise SystemExit(f"DB not found: {DB} (run the crawler first)")
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute("""SELECT tender_id,nit,name_of_work,office,est_cost,emd,
                          closing,opening,status,list_type FROM tenders""").fetchall()
    con.close()
    n = len(rows)

    # global status-code map (shared by the table pill across all lists)
    status_codes = {}

    def aggregate(subset):
        status_c, band_c, region_c = Counter(), Counter(), Counter()
        region_val = defaultdict(float)
        wt_c, ratio_c, fy_c = Counter(), Counter(), Counter()
        costs = []
        emd_cov = 0
        total_val = 0.0
        for r in subset:
            st = (r["status"] or "Unknown").strip()
            status_c[st] += 1
            band_c[value_band(r["est_cost"])] += 1
            reg = region_of(r["office"])
            region_c[reg] += 1
            if r["est_cost"]:
                region_val[reg] += r["est_cost"]
                costs.append(r["est_cost"])
                total_val += r["est_cost"]
            wt_c[work_type_of(r["name_of_work"])] += 1
            rb = emd_ratio_band(r["est_cost"], r["emd"])
            if rb:
                ratio_c[rb] += 1
            fy_c[fy_of(r["closing"])] += 1
            if r["emd"]:
                emd_cov += 1
        costs.sort()
        median = costs[len(costs)//2] if costs else None
        return {
            "kpis": {"total": len(subset), "total_val": total_val, "median": median,
                     "emd_cov": emd_cov, "regions": len(region_c)},
            "charts": {
                "status": status_c.most_common(),
                "band": [(b, band_c.get(b, 0)) for b in BAND_ORDER if band_c.get(b, 0)],
                "region": region_c.most_common(15),
                "region_val": sorted(region_val.items(), key=lambda x: -x[1])[:15],
                "worktype": wt_c.most_common(),
                "ratio": [(b, ratio_c.get(b, 0)) for b in RATIO_ORDER if ratio_c.get(b, 0)],
                "fy": sorted(fy_c.items()),
            },
        }

    # group by list_type
    by_list = defaultdict(list)
    for r in rows:
        by_list[r["list_type"] or "other"].append(r)
    lists = sorted(by_list.keys())          # e.g. ["awarded","opened"]

    bundles = {lt: aggregate(by_list[lt]) for lt in lists}

    # compact rows for the table (with a list index so the table can filter)
    compact = []
    for r in rows:
        st = (r["status"] or "Unknown").strip()
        if st not in status_codes:
            status_codes[st] = len(status_codes)
        compact.append([
            r["tender_id"], r["nit"] or "", (r["name_of_work"] or "")[:90],
            region_of(r["office"]), r["est_cost"], r["emd"], r["closing"] or "",
            status_codes[st], lists.index(r["list_type"] or "other"),
        ])

    status_list = [s for s, _ in sorted(status_codes.items(), key=lambda x: x[1])]

    payload = {"lists": lists, "bundles": bundles, "rows": compact,
               "statuses": status_list, "bands": BAND_ORDER}
    data_js = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

    html = HTML_TEMPLATE.replace("/*__DATA__*/", data_js)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    size_mb = os.path.getsize(OUT) / 1e6
    per = ", ".join(f"{lt}={len(by_list[lt]):,}" for lt in lists)
    print(f"Wrote {OUT}  ({size_mb:.1f} MB, {n:,} tenders — {per})")

    # also export a lightweight CSV of the full dataset (portable / Excel-friendly)
    import csv as _csv
    csv_path = os.path.join(HERE, "cpwd_output", "cpwd_tenders.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = _csv.writer(f)
        w.writerow(["tender_id", "list_type", "nit", "name_of_work", "office",
                    "region", "est_cost", "emd", "emd_pct_of_cost", "closing",
                    "opening", "status"])
        for r in rows:
            pct = (round(r["emd"] / r["est_cost"] * 100, 2)
                   if r["emd"] and r["est_cost"] else "")
            w.writerow([r["tender_id"], r["list_type"], r["nit"], r["name_of_work"],
                        r["office"], region_of(r["office"]), r["est_cost"], r["emd"],
                        pct, r["closing"], r["opening"], r["status"]])
    print(f"Wrote {csv_path}  ({os.path.getsize(csv_path)/1e6:.1f} MB)")


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CPWD Tender Intelligence</title>
<style>
:root{
  color-scheme: light;
  --plane:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
  --grid:#e1e0d9; --baseline:#c3c2b7; --ring:rgba(11,11,11,0.10);
  --s1:#2a78d6; --s2:#eb6834; --s3:#1baf7a; --s4:#eda100; --s5:#e87ba4; --s6:#008300; --s7:#4a3aa7; --s8:#e34948;
}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])){
  color-scheme: dark;
  --plane:#0d0d0d; --surface:#1a1a19; --ink:#fff; --ink2:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --baseline:#383835; --ring:rgba(255,255,255,0.10);
  --s1:#3987e5; --s2:#d95926; --s3:#199e70; --s4:#c98500; --s5:#d55181; --s6:#008300; --s7:#9085e9; --s8:#e66767;
}}
:root[data-theme="dark"]{
  color-scheme: dark;
  --plane:#0d0d0d; --surface:#1a1a19; --ink:#fff; --ink2:#c3c2b7; --muted:#898781;
  --grid:#2c2c2a; --baseline:#383835; --ring:rgba(255,255,255,0.10);
  --s1:#3987e5; --s2:#d95926; --s3:#199e70; --s4:#c98500; --s5:#d55181; --s6:#008300; --s7:#9085e9; --s8:#e66767;
}
*{box-sizing:border-box}
body{margin:0;background:var(--plane);color:var(--ink);
  font-family:system-ui,-apple-system,"Segoe UI",sans-serif;line-height:1.45}
.wrap{max-width:1280px;margin:0 auto;padding:24px 20px 64px}
header.top{display:flex;align-items:baseline;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:4px}
h1{font-size:22px;margin:0;letter-spacing:-.01em}
.sub{color:var(--ink2);font-size:13px}
.theme-btn{margin-left:auto;background:var(--surface);border:1px solid var(--ring);color:var(--ink2);
  border-radius:8px;padding:6px 12px;font-size:12px;cursor:pointer}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin:20px 0 8px}
.kpi{background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:16px 18px}
.kpi .v{font-size:26px;font-weight:650;letter-spacing:-.02em}
.kpi .l{font-size:12px;color:var(--ink2);margin-top:2px}
.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;margin-top:16px}
@media(max-width:820px){.grid{grid-template-columns:1fr}}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:18px 18px 20px}
.card h2{font-size:14px;margin:0 0 14px;font-weight:600}
.card h2 span{color:var(--muted);font-weight:400}
.bar-row{display:grid;grid-template-columns:150px 1fr auto;align-items:center;gap:10px;margin:7px 0;font-size:12.5px}
.bar-row .name{color:var(--ink2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar-track{display:block;background:var(--grid);border-radius:5px;height:16px;overflow:hidden;width:100%}
.bar-fill{display:block;height:100%;border-radius:5px;min-width:2px}
.bar-row .val{color:var(--ink);font-variant-numeric:tabular-nums;min-width:64px;text-align:right}
.tablecard{margin-top:24px;background:var(--surface);border:1px solid var(--ring);border-radius:14px;padding:18px}
.controls{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.controls input,.controls select{background:var(--plane);border:1px solid var(--ring);color:var(--ink);
  border-radius:8px;padding:8px 10px;font-size:13px}
.controls input[type=search]{flex:1;min-width:200px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--ink2);font-weight:600;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--surface)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.tblwrap{max-height:620px;overflow:auto;border-radius:10px;border:1px solid var(--grid)}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;border:1px solid var(--ring);color:var(--ink2);white-space:nowrap}
.pager{display:flex;gap:8px;align-items:center;margin-top:12px;font-size:13px;color:var(--ink2)}
.pager button{background:var(--plane);border:1px solid var(--ring);color:var(--ink);border-radius:8px;padding:6px 12px;cursor:pointer}
.pager button:disabled{opacity:.4;cursor:default}
.foot{color:var(--muted);font-size:11px;margin-top:26px;text-align:center}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:11.5px;color:var(--ink2);margin-bottom:10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:middle}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <h1>CPWD Tender Intelligence</h1>
      <div class="sub" id="sub"></div>
    </div>
    <div style="margin-left:auto;display:flex;gap:10px;align-items:center">
      <select id="listsel" class="theme-btn" style="cursor:pointer"></select>
      <button class="theme-btn" id="theme" style="margin-left:0">◐ Theme</button>
    </div>
  </header>

  <section class="kpis" id="kpis"></section>

  <div class="grid">
    <div class="card"><h2>Tenders by status <span id="c-status-n"></span></h2><div id="c-status"></div></div>
    <div class="card"><h2>Estimated-value distribution <span>— count of tenders per value band</span></h2><div id="c-band"></div></div>
    <div class="card"><h2>Top regions <span>— by number of tenders</span></h2><div id="c-region"></div></div>
    <div class="card"><h2>Top regions <span>— by total estimated value</span></h2><div id="c-regionval"></div></div>
    <div class="card"><h2>Work-type mix <span id="c-wt-n"></span></h2><div id="c-worktype"></div></div>
    <div class="card"><h2>EMD as % of estimated cost <span>— should cluster at ~2%</span></h2><div id="c-ratio"></div></div>
  </div>

  <div class="tablecard">
    <h2 style="font-size:14px;margin:0 0 14px">Every tender <span style="color:var(--muted);font-weight:400" id="tbl-count"></span></h2>
    <div class="controls">
      <input type="search" id="q" placeholder="Search tender ID, NIT, work, region…">
      <select id="f-status"><option value="">All statuses</option></select>
      <select id="f-band"><option value="">All value bands</option></select>
      <select id="sortby">
        <option value="tid">Sort: Tender ID</option>
        <option value="cost">Sort: Estimated cost ↑</option>
        <option value="cost_d">Sort: Estimated cost ↓</option>
        <option value="closing">Sort: Closing date</option>
      </select>
    </div>
    <div class="tblwrap">
      <table>
        <thead><tr>
          <th>Tender ID</th><th>NIT / RFP</th><th>Name of work</th><th>Region</th>
          <th class="num">Est. cost</th><th class="num">EMD</th><th>Closing</th><th>Status</th>
        </tr></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
    <div class="pager">
      <button id="prev">‹ Prev</button><span id="pageinfo"></span><button id="next">Next ›</button>
    </div>
  </div>

  <div class="foot">Generated locally from CPWD e-tender public data · self-contained, no external requests</div>
</div>

<script>
const DATA = /*__DATA__*/;
const CAT = ["var(--s1)","var(--s2)","var(--s3)","var(--s4)","var(--s5)","var(--s6)","var(--s7)","var(--s8)"];
const fmtN = n => n==null? "—" : n.toLocaleString("en-IN");
function rupee(n){ if(n==null) return "—"; n=+n;
  if(n>=1e7) return "₹"+(n/1e7).toFixed(2)+" Cr";
  if(n>=1e5) return "₹"+(n/1e5).toFixed(2)+" L";
  return "₹"+n.toLocaleString("en-IN"); }

// ---- list switcher (opened / awarded)
const LISTS = DATA.lists;
const LABELS = {opened:"Opened (live / biddable)", awarded:"Awarded (completed)", other:"Other"};
let activeList = LISTS.includes("opened") ? "opened" : LISTS[0];
const listSel = document.getElementById("listsel");
LISTS.forEach(lt => listSel.insertAdjacentHTML("beforeend",
  `<option value="${lt}">${LABELS[lt]||lt}</option>`));
listSel.value = activeList;

// ---- horizontal bar chart helper
function bars(elId, pairs, {color, valfmt=fmtN, single=true}={}){
  const max = Math.max(1, ...pairs.map(p=>p[1]));
  const el = document.getElementById(elId);
  el.innerHTML = pairs.map((p,i)=>{
    const c = single ? (color||"var(--s1)") : CAT[i%8];
    const w = (p[1]/max*100).toFixed(1);
    return `<div class="bar-row"><span class="name" title="${String(p[0]).replace(/"/g,'&quot;')}">${p[0]}</span>`+
      `<span class="bar-track"><span class="bar-fill" style="width:${w}%;background:${c}"></span></span>`+
      `<span class="val">${valfmt(p[1])}</span></div>`;
  }).join("");
}

// ---- render KPIs + charts for the active list bundle
function renderBundle(lt){
  const b = DATA.bundles[lt], k = b.kpis, C = b.charts;
  document.getElementById("sub").textContent =
    (LABELS[lt]||lt)+" · "+fmtN(k.total)+" tenders · total estimated value "+rupee(k.total_val);
  const kpiDefs = [
    ["Tenders", fmtN(k.total)],
    ["Total estimated value", rupee(k.total_val)],
    ["Median estimate", rupee(k.median)],
    ["With EMD specified", fmtN(k.emd_cov)+"  ("+Math.round(k.emd_cov/k.total*100)+"%)"],
    ["Distinct regions", fmtN(k.regions)],
  ];
  document.getElementById("kpis").innerHTML = kpiDefs.map(([l,v])=>
    `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");
  document.getElementById("c-status-n").textContent = "— "+C.status.length+" states";
  bars("c-status", C.status, {single:false});
  bars("c-band", C.band, {color:"var(--s1)"});
  bars("c-region", C.region, {color:"var(--s1)"});
  bars("c-regionval", C.region_val, {color:"var(--s3)", valfmt:rupee});
  document.getElementById("c-wt-n").textContent = "— "+C.worktype.length+" categories";
  bars("c-worktype", C.worktype, {single:false});
  bars("c-ratio", C.ratio, {color:"var(--s4)"});
}

// ---- table
const ROWS = DATA.rows;   // [tid,nit,name,region,cost,emd,closing,statusCode,listIdx]
const STAT = DATA.statuses;
const fSt = document.getElementById("f-status");
STAT.forEach((s,i)=> fSt.insertAdjacentHTML("beforeend",`<option value="${i}">${s}</option>`));
const fBand = document.getElementById("f-band");
DATA.bands.forEach(b=> fBand.insertAdjacentHTML("beforeend",`<option value="${b}">${b}</option>`));

function bandOf(c){ if(c==null)return"Unknown";
  if(c<1e5)return"< ₹1 L"; if(c<5e5)return"₹1–5 L"; if(c<1e6)return"₹5–10 L";
  if(c<5e6)return"₹10–50 L"; if(c<1e7)return"₹50 L–1 Cr"; if(c<5e7)return"₹1–5 Cr";
  if(c<25e7)return"₹5–25 Cr"; return"> ₹25 Cr"; }

let page=0, PER=50, filtered=ROWS;
const q=document.getElementById("q"), sortSel=document.getElementById("sortby");
function apply(){
  const term=q.value.trim().toLowerCase();
  const st=fSt.value, bd=fBand.value;
  const li=LISTS.indexOf(activeList);
  filtered=ROWS.filter(r=>{
    if(r[8]!==li) return false;
    if(st!=="" && r[7]!=+st) return false;
    if(bd!=="" && bandOf(r[4])!==bd) return false;
    if(term){ const hay=(r[0]+" "+r[1]+" "+r[2]+" "+r[3]).toLowerCase(); if(!hay.includes(term)) return false; }
    return true;
  });
  const s=sortSel.value;
  if(s==="cost") filtered=[...filtered].sort((a,b)=>(a[4]??-1)-(b[4]??-1));
  else if(s==="cost_d") filtered=[...filtered].sort((a,b)=>(b[4]??-1)-(a[4]??-1));
  else if(s==="closing") filtered=[...filtered].sort((a,b)=>String(a[6]).split("/").reverse().join("").localeCompare(String(b[6]).split("/").reverse().join("")));
  else filtered=[...filtered].sort((a,b)=>String(b[0]).localeCompare(String(a[0])));
  page=0; render();
}
function render(){
  const tot=filtered.length, pages=Math.max(1,Math.ceil(tot/PER));
  page=Math.min(page,pages-1);
  const slice=filtered.slice(page*PER,page*PER+PER);
  document.getElementById("tbody").innerHTML = slice.map(r=>
    `<tr><td>${r[0]}</td><td>${r[1]}</td><td>${r[2]}</td><td>${r[3]}</td>`+
    `<td class="num">${rupee(r[4])}</td><td class="num">${rupee(r[5])}</td>`+
    `<td>${r[6]}</td><td><span class="pill">${STAT[r[7]]||""}</span></td></tr>`).join("");
  document.getElementById("pageinfo").textContent = `Page ${page+1} / ${pages} · ${fmtN(tot)} tenders`;
  document.getElementById("tbl-count").textContent = "— "+fmtN(tot)+" match current filters";
  document.getElementById("prev").disabled=page<=0;
  document.getElementById("next").disabled=page>=pages-1;
}
document.getElementById("prev").onclick=()=>{page--;render()};
document.getElementById("next").onclick=()=>{page++;render()};
[q,fSt,fBand,sortSel].forEach(e=>e.addEventListener("input",apply));
listSel.addEventListener("change",()=>{ activeList=listSel.value; fSt.value=""; renderBundle(activeList); apply(); });
renderBundle(activeList);
apply();

// ---- theme toggle
document.getElementById("theme").onclick=()=>{
  const r=document.documentElement;
  const cur=r.getAttribute("data-theme");
  const dark=cur? cur==="dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  r.setAttribute("data-theme", dark?"light":"dark");
};
</script>
</body>
</html>"""


if __name__ == "__main__":
    main()
