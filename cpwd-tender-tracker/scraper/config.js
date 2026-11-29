// Central configuration for the CPWD tender tracker.
const path = require('path');

module.exports = {
  BASE_URL: 'https://etender.cpwd.gov.in/',
  DB_PATH: process.env.CPWD_DB || path.join(__dirname, '..', 'data', 'tenders.db'),

  // How many records to pull per category (newest first). Override with CPWD_MAX.
  // The portal holds >150k historical tenders; a few hundred newest is the useful set.
  MAX_RECORDS: parseInt(process.env.CPWD_MAX || '500', 10),
  PAGE_SIZE: parseInt(process.env.CPWD_PAGE_SIZE || '100', 10),

  HEADLESS: process.env.CPWD_HEADFUL !== '1',
  NAV_TIMEOUT: 60000,
  JSON_TIMEOUT: 30000,

  USER_AGENT:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',

  // The two public tender lists. Both render a DataTable that fetches base64-encoded
  // JSON (aaData = rows of 10 columns). Between them they cover the whole lifecycle.
  CATEGORIES: [
    {
      key: 'all',
      label: 'All / New Tenders',
      anchor: 'a_tenderAwardedDetails', // "All Tenders" menu item
    },
    {
      key: 'opened',
      label: 'Opened Tenders',
      anchor: 'a_TenderDetailsHome', // "Opened Tenders" menu item
    },
  ],

  // Column order is identical on both pages.
  COLUMNS: [
    'tender_id',
    'nit_no',
    'name_of_work',
    'office',
    'est_cost',
    'emd',
    'bid_close',
    'bid_open',
    'status',
    'action',
  ],
};
