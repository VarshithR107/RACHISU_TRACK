// Screenshots each reference site and records whether it could be reached.
// node shoot.cjs <list.json> <outdir>
//   list.json: [{ id, group, name, url }]
const { chromium } = require('C:/Users/reddy/Desktop/RACHISU_TRACK/cpwd-tender-tracker/node_modules/playwright');
const fs = require('fs');
const path = require('path');
const [listFile, outDir] = process.argv.slice(2);
const list = JSON.parse(fs.readFileSync(listFile, 'utf8'));
fs.mkdirSync(outDir, { recursive: true });
const resultsFile = path.join(outDir, 'results.json');
const results = fs.existsSync(resultsFile) ? JSON.parse(fs.readFileSync(resultsFile, 'utf8')) : {};

const BLOCK = /just a moment|attention required|access denied|verify you are human|are you a robot|captcha|403 forbidden|cf-chl/i;
const LOGIN = /\/(login|signin|sign-in|sign_in|session|auth)\b/i;

(async () => {
  // a plain automated browser: sites that refuse automation are recorded as blocked, not worked around
  const browser = await chromium.launch({ channel: 'chrome' });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-IN' });
  let n = 0;
  for (const item of list) {
    n++;
    const t0 = Date.now();
    const p = await ctx.newPage();
    const r = { ...item, status: 'ok', note: '', finalUrl: '', title: '' };
    try {
      const resp = await p.goto(item.url, { waitUntil: 'domcontentloaded', timeout: 35000 });
      await p.waitForLoadState('networkidle', { timeout: 12000 }).catch(() => {});
      await p.waitForTimeout(2500);
      // close common cookie banners so they don't cover the page
      for (const label of ['Accept all', 'Accept All', 'Accept', 'I agree', 'Got it', 'Allow all', 'OK']) {
        const b = p.getByRole('button', { name: label, exact: true }).first();
        if (await b.isVisible().catch(() => false)) { await b.click({ timeout: 2000 }).catch(() => {}); await p.waitForTimeout(500); break; }
      }
      r.httpStatus = resp ? resp.status() : null;
      r.finalUrl = p.url();
      r.title = (await p.title()).slice(0, 140);
      const text = (await p.evaluate(() => document.body?.innerText?.slice(0, 3000) || '')).trim();
      if (BLOCK.test(r.title) || BLOCK.test(text.slice(0, 600)) || (r.httpStatus && r.httpStatus >= 400)) {
        r.status = 'blocked'; r.note = `HTTP ${r.httpStatus}; ${r.title}`;
      } else if (LOGIN.test(new URL(r.finalUrl).pathname) && !LOGIN.test(new URL(item.url).pathname)) {
        r.status = 'login'; r.note = 'redirected to a sign-in page';
      } else if (text.length < 40) {
        r.status = 'empty'; r.note = 'page rendered almost no text';
      }
      await p.screenshot({ path: path.join(outDir, `${item.id}.png` ) });
      // a taller capture of the page, capped so huge pages stay readable
      const h = await p.evaluate(() => Math.min(document.documentElement.scrollHeight, 5400));
      if (h > 950) {
        await p.evaluate(async () => { for (let y = 0; y < Math.min(document.documentElement.scrollHeight, 5400); y += 700) { window.scrollTo(0, y); await new Promise((res) => setTimeout(res, 180)); } window.scrollTo(0, 0); });
        await p.waitForTimeout(800);
        await p.screenshot({ path: path.join(outDir, `${item.id}-long.png`), fullPage: true, clip: { x: 0, y: 0, width: 1440, height: h } }).catch(() => {});
      }
    } catch (e) {
      r.status = 'failed'; r.note = String(e.message).split('\n')[0].slice(0, 160);
    }
    r.ms = Date.now() - t0;
    results[item.id] = r;
    fs.writeFileSync(resultsFile, JSON.stringify(results, null, 2));
    console.log(`[${n}/${list.length}] ${r.status.padEnd(7)} ${item.name}  ${r.note || r.title}`);
    await p.close();
  }
  await browser.close();
})();
