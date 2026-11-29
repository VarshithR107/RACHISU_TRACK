// CPWD e-tender scraper.
// Drives the public portal with a real browser (so the site's own JS handles the
// per-page CSRF token + field-name encryption), captures the base64-encoded JSON
// each DataTable fetches, decodes it, and upserts normalized records into SQLite.
const { chromium } = require('playwright');
const cfg = require('./config');
const { normalizeRow } = require('./normalize');
const { upsertMany, startRun, finishRun } = require('./db');

const nowIso = () => new Date().toISOString();
const log = (...a) => console.log(`[scrape ${new Date().toLocaleTimeString()}]`, ...a);

function decodeJsonBody(body) {
  if (!body) return null;
  try { return JSON.parse(body); } catch (_) {}
  try { return JSON.parse(Buffer.from(body, 'base64').toString('utf-8')); } catch (_) {}
  return null;
}

async function scrapeCategory(page, category, jsonQueue) {
  log(`category "${category.key}" (${category.label}) — navigating`);
  await page.goto(cfg.BASE_URL, { waitUntil: 'domcontentloaded', timeout: cfg.NAV_TIMEOUT });
  await page.waitForSelector(`#${category.anchor}`, { state: 'attached', timeout: cfg.NAV_TIMEOUT });

  jsonQueue.length = 0;
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'domcontentloaded', timeout: cfg.NAV_TIMEOUT }).catch(() => {}),
    page.evaluate((id) => document.querySelector('#' + id).click(), category.anchor),
  ]);

  // Wait for the DataTable to initialise and fire its first AJAX call.
  const dtId = await page
    .waitForFunction(
      () => {
        const $ = window.jQuery;
        if (!$ || !$.fn || !$.fn.dataTable) return false;
        const t = [...document.querySelectorAll('table[id]')].find((x) => $.fn.dataTable.isDataTable(x));
        return t ? t.id : false;
      },
      { timeout: cfg.NAV_TIMEOUT }
    )
    .then((h) => h.jsonValue());
  log(`  DataTable id = ${dtId}`);

  const records = [];
  const seen = new Set();
  const pageSize = cfg.PAGE_SIZE;

  // Wait until the DataTable's initial AJAX draw has completed (rows present),
  // so subsequent draws aren't dropped for being issued mid-request.
  await page.waitForFunction(
    (id) => {
      const t = document.querySelector('#' + id + ' tbody');
      return t && t.querySelectorAll('tr').length > 0;
    },
    dtId,
    { timeout: cfg.NAV_TIMEOUT }
  ).catch(() => {});

  // Draw (change length / page) and resolve only once DataTables finishes the
  // resulting server request — signalled by its own 'xhr.dt' event. Then pick
  // the newest captured body that decodes to a rows payload.
  async function drawAndCapture(kind, value) {
    const before = jsonQueue.length;
    await page.evaluate(
      ({ id, kind, value }) =>
        new Promise((resolve) => {
          const $ = window.jQuery;
          const dt = $('#' + id).DataTable();
          $('#' + id).one('xhr.dt', () => setTimeout(resolve, 150));
          if (kind === 'len') dt.page.len(value).draw(false);
          else dt.page(value).draw(false);
          setTimeout(resolve, 20000); // safety net
        }),
      { id: dtId, kind, value }
    );
    for (let i = jsonQueue.length - 1; i >= before; i--) {
      const d = decodeJsonBody(jsonQueue[i].body);
      if (d && Array.isArray(d.aaData)) return d;
    }
    return null;
  }

  // First: bump page length to PAGE_SIZE.
  let data = await drawAndCapture('len', pageSize);

  const total = data && Number.isFinite(data.iTotalDisplayRecords) ? data.iTotalDisplayRecords : null;
  log(`  server reports ${total == null ? '?' : total.toLocaleString()} total records`);

  let pageIndex = 0;
  while (data && Array.isArray(data.aaData) && data.aaData.length) {
    for (const row of data.aaData) {
      const rec = normalizeRow(row, category.key);
      if (rec && !seen.has(rec.tender_id)) {
        seen.add(rec.tender_id);
        records.push(rec);
      }
    }
    log(`  page ${pageIndex} → collected ${records.length}/${cfg.MAX_RECORDS}`);
    if (records.length >= cfg.MAX_RECORDS) break;
    if (data.aaData.length < pageSize) break; // last page

    pageIndex += 1;
    data = await drawAndCapture('page', pageIndex);
  }

  log(`  category "${category.key}" done: ${records.length} records`);
  return records.slice(0, cfg.MAX_RECORDS);
}

async function run() {
  const runId = startRun(nowIso());
  const browser = await chromium.launch({ headless: cfg.HEADLESS });
  const ctx = await browser.newContext({ userAgent: cfg.USER_AGENT });
  const page = await ctx.newPage();

  // Collect every DataTable JSON body the page fetches.
  const jsonQueue = [];
  page.on('response', async (resp) => {
    if (/Json\.html/i.test(resp.url())) {
      try { jsonQueue.push({ url: resp.url(), body: await resp.text() }); } catch (_) {}
    }
  });

  const all = [];
  let error = null;
  try {
    for (const category of cfg.CATEGORIES) {
      const recs = await scrapeCategory(page, category, jsonQueue);
      all.push(...recs);
    }
  } catch (e) {
    error = e;
    log('ERROR:', e.message);
  } finally {
    await browser.close();
  }

  // Merge duplicates across categories (a tender may appear in both lists).
  // Prefer the "opened" source record (later lifecycle state wins) when both exist.
  const byId = new Map();
  for (const r of all) {
    const prev = byId.get(r.tender_id);
    if (!prev || r.source === 'opened') byId.set(r.tender_id, r);
  }
  const merged = [...byId.values()];

  const { inserted, updated } = merged.length ? upsertMany(merged, nowIso()) : { inserted: 0, updated: 0 };
  finishRun(runId, {
    fetched: merged.length,
    inserted,
    updated,
    status: error ? 'error' : 'ok',
    error: error ? error.message : null,
    now: nowIso(),
  });

  log(`FINISHED: fetched=${merged.length} inserted=${inserted} updated=${updated}${error ? ' (with error)' : ''}`);
  if (error && merged.length === 0) process.exitCode = 1;
}

if (require.main === module) {
  run().catch((e) => { console.error(e); process.exit(1); });
}

module.exports = { run };
