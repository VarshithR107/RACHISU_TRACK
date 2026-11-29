// Turn a raw 10-cell DataTable row into a clean tender record.

function stripHtml(s) {
  return String(s == null ? '' : s)
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&#x20B9;/g, '₹')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

// "₹ 27,56,340" -> 2756340
function toNumber(s) {
  const digits = String(s || '').replace(/[^0-9.]/g, '');
  const n = parseFloat(digits);
  return Number.isFinite(n) ? n : null;
}

// "30/07/2026 15:00" (DD/MM/YYYY HH:mm) -> epoch ms (UTC-ish, for sorting only)
function toTimestamp(s) {
  const m = String(s || '').match(/(\d{2})\/(\d{2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/);
  if (!m) return null;
  const [, dd, mm, yyyy, hh = '0', min = '0'] = m;
  const t = Date.UTC(+yyyy, +mm - 1, +dd, +hh, +min);
  return Number.isFinite(t) ? t : null;
}

// Map a raw status string into one of the three buckets the user asked for.
//  completed  -> tender process concluded: awarded (LOA/AOC) or terminated
//  opened     -> bids have been opened and are under evaluation (not yet awarded)
//  ongoing    -> still live / open for bidding
function classify(status) {
  const s = String(status || '').toLowerCase();
  if (/\baoc\b|award of contract|awarded|\bloa\b|loc issued|letter of (award|accept|comm)|cancel|retender|withdraw|rejected|discharge|closed/.test(s))
    return 'completed';
  if (/opened|evaluation|technical|financial|under process|scrutiny/.test(s))
    return 'opened';
  return 'ongoing'; // new / live / published / invited — still open for bidding
}

function normalizeRow(cells, source) {
  const c = cells.map(stripHtml);
  const tender_id = c[0];
  if (!tender_id) return null;
  const status = c[8];
  // name_of_work often repeats "...<b>Subwork/Packages:</b>..." — keep the primary part.
  let name = c[2];
  const subIdx = name.indexOf('Subwork/Packages:');
  if (subIdx > 0) name = name.slice(0, subIdx).trim();

  return {
    tender_id,
    nit_no: c[1],
    name_of_work: name,
    office: c[3],
    est_cost_raw: c[4],
    est_cost_num: toNumber(c[4]),
    emd_raw: c[5],
    emd_num: toNumber(c[5]),
    bid_close_raw: c[6],
    bid_close_ts: toTimestamp(c[6]),
    bid_open_raw: c[7],
    bid_open_ts: toTimestamp(c[7]),
    status,
    bucket: classify(status),
    source,
  };
}

module.exports = { normalizeRow, stripHtml, toNumber, toTimestamp, classify };
