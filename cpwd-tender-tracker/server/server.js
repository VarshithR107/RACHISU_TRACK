// Dashboard server: read-only API over the SQLite store + a Refresh endpoint
// that runs the scraper in a child process.
const path = require('path');
const { spawn } = require('child_process');
const express = require('express');
const { db } = require('../scraper/db');

const app = express();
const PORT = process.env.PORT || 4000;

app.use(express.static(path.join(__dirname, 'public')));

const BUCKETS = ['ongoing', 'opened', 'completed'];

// ---- read API -------------------------------------------------------------
app.get('/api/summary', (req, res) => {
  const counts = { all: 0 };
  for (const b of BUCKETS) counts[b] = 0;
  for (const r of db.prepare('SELECT bucket, COUNT(*) c FROM tenders GROUP BY bucket').all()) {
    counts[r.bucket] = r.c;
    counts.all += r.c;
  }
  const lastRun = db
    .prepare('SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1')
    .get();
  res.json({ counts, lastRun, refreshing: refreshState.running });
});

app.get('/api/tenders', (req, res) => {
  const { bucket = 'all', q = '', sort = 'close', dir = 'asc' } = req.query;
  const limit = Math.min(parseInt(req.query.limit || '200', 10), 2000);
  const offset = parseInt(req.query.offset || '0', 10);

  const where = [];
  const params = {};
  if (bucket && bucket !== 'all') { where.push('bucket = @bucket'); params.bucket = bucket; }
  if (q) {
    where.push('(name_of_work LIKE @q OR office LIKE @q OR nit_no LIKE @q OR tender_id LIKE @q OR status LIKE @q)');
    params.q = `%${q}%`;
  }
  const whereSql = where.length ? `WHERE ${where.join(' AND ')}` : '';

  const sortCol = { close: 'bid_close_ts', open: 'bid_open_ts', cost: 'est_cost_num', id: 'tender_id' }[sort] || 'bid_close_ts';
  const sortDir = String(dir).toLowerCase() === 'desc' ? 'DESC' : 'ASC';

  const total = db.prepare(`SELECT COUNT(*) c FROM tenders ${whereSql}`).get(params).c;
  const rows = db
    .prepare(`SELECT * FROM tenders ${whereSql} ORDER BY ${sortCol} IS NULL, ${sortCol} ${sortDir} LIMIT @limit OFFSET @offset`)
    .all({ ...params, limit, offset });
  res.json({ total, rows });
});

// ---- refresh (run the scraper) -------------------------------------------
const refreshState = { running: false, startedAt: null, log: [] };

app.post('/api/refresh', (req, res) => {
  if (refreshState.running) return res.status(409).json({ error: 'already running' });
  refreshState.running = true;
  refreshState.startedAt = new Date().toISOString();
  refreshState.log = [];

  const child = spawn(process.execPath, [path.join(__dirname, '..', 'scraper', 'scrape.js')], {
    env: process.env,
  });
  const cap = (d) => { refreshState.log.push(d.toString()); if (refreshState.log.length > 200) refreshState.log.shift(); };
  child.stdout.on('data', cap);
  child.stderr.on('data', cap);
  child.on('close', (code) => { refreshState.running = false; refreshState.exitCode = code; });

  res.json({ started: true });
});

app.get('/api/refresh/status', (req, res) => {
  res.json({
    running: refreshState.running,
    startedAt: refreshState.startedAt,
    exitCode: refreshState.exitCode,
    tail: refreshState.log.slice(-6).join(''),
  });
});

app.listen(PORT, () => {
  console.log(`CPWD Tender Tracker dashboard → http://localhost:${PORT}`);
});
