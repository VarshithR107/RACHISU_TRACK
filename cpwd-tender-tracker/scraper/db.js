// SQLite storage shared by the scraper and the dashboard server.
const path = require('path');
const fs = require('fs');
const Database = require('better-sqlite3');
const { DB_PATH } = require('./config');

fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
const db = new Database(DB_PATH);
db.pragma('journal_mode = WAL');

db.exec(`
CREATE TABLE IF NOT EXISTS tenders (
  tender_id     TEXT PRIMARY KEY,
  nit_no        TEXT,
  name_of_work  TEXT,
  office        TEXT,
  est_cost_raw  TEXT,
  est_cost_num  REAL,
  emd_raw       TEXT,
  emd_num       REAL,
  bid_close_raw TEXT,
  bid_close_ts  INTEGER,
  bid_open_raw  TEXT,
  bid_open_ts   INTEGER,
  status        TEXT,
  bucket        TEXT,
  source        TEXT,
  first_seen    TEXT,
  last_seen     TEXT
);
CREATE INDEX IF NOT EXISTS idx_bucket ON tenders(bucket);
CREATE INDEX IF NOT EXISTS idx_close  ON tenders(bid_close_ts);

CREATE TABLE IF NOT EXISTS scrape_runs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at  TEXT,
  finished_at TEXT,
  fetched     INTEGER DEFAULT 0,
  inserted    INTEGER DEFAULT 0,
  updated     INTEGER DEFAULT 0,
  status      TEXT,
  error       TEXT
);
`);

const upsertStmt = db.prepare(`
INSERT INTO tenders (
  tender_id, nit_no, name_of_work, office, est_cost_raw, est_cost_num,
  emd_raw, emd_num, bid_close_raw, bid_close_ts, bid_open_raw, bid_open_ts,
  status, bucket, source, first_seen, last_seen
) VALUES (
  @tender_id, @nit_no, @name_of_work, @office, @est_cost_raw, @est_cost_num,
  @emd_raw, @emd_num, @bid_close_raw, @bid_close_ts, @bid_open_raw, @bid_open_ts,
  @status, @bucket, @source, @now, @now
)
ON CONFLICT(tender_id) DO UPDATE SET
  nit_no=excluded.nit_no, name_of_work=excluded.name_of_work, office=excluded.office,
  est_cost_raw=excluded.est_cost_raw, est_cost_num=excluded.est_cost_num,
  emd_raw=excluded.emd_raw, emd_num=excluded.emd_num,
  bid_close_raw=excluded.bid_close_raw, bid_close_ts=excluded.bid_close_ts,
  bid_open_raw=excluded.bid_open_raw, bid_open_ts=excluded.bid_open_ts,
  status=excluded.status, bucket=excluded.bucket, source=excluded.source,
  last_seen=excluded.last_seen
`);

// Returns 'inserted' | 'updated'
function upsertTender(rec, now) {
  const existed = db.prepare('SELECT 1 FROM tenders WHERE tender_id = ?').get(rec.tender_id);
  upsertStmt.run({ ...rec, now });
  return existed ? 'updated' : 'inserted';
}

const upsertMany = db.transaction((records, now) => {
  let inserted = 0;
  let updated = 0;
  for (const r of records) {
    if (upsertTender(r, now) === 'inserted') inserted++;
    else updated++;
  }
  return { inserted, updated };
});

function startRun(now) {
  const info = db
    .prepare("INSERT INTO scrape_runs (started_at, status) VALUES (?, 'running')")
    .run(now);
  return info.lastInsertRowid;
}
function finishRun(id, { fetched, inserted, updated, status, error, now }) {
  db.prepare(
    'UPDATE scrape_runs SET finished_at=?, fetched=?, inserted=?, updated=?, status=?, error=? WHERE id=?'
  ).run(now, fetched, inserted, updated, status, error || null, id);
}

module.exports = { db, upsertMany, startRun, finishRun };
