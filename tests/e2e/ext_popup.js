/* 把扩展真的装进 Chromium，打开弹窗点“保存”，走完“页面 → 扩展 → 中心机”整条路。
   用法：node ext_popup.js <任务.json> <结果.json>
   任务：{ext, hub, token, url, html, setup?}。ext 是扩展目录的一份副本，清单里多了主机权限：
   正式的扩展靠用户点图标临时获得当前页的权限，自动化测试里没有这一下点击。 */
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { chromium } = require('playwright');

(async () => {
  const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'kb-e2e-'));
  const context = await chromium.launchPersistentContext(profile, {
    channel: 'chromium', headless: true,
    args: [`--disable-extensions-except=${job.ext}`, `--load-extension=${job.ext}`],
  });
  const out = {};
  try {
    await context.route(job.url, route => route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: job.html }));
    let [worker] = context.serviceWorkers();
    if (!worker) worker = await context.waitForEvent('serviceworker', { timeout: 15000 });
    const base = `chrome-extension://${new URL(worker.url()).host}`;
    const options = await context.newPage();
    await options.goto(base + '/options.html');
    await options.evaluate(cfg => chrome.storage.local.set(cfg), { url: job.hub, token: job.token });
    const target = await context.newPage();
    await target.goto(job.url, { waitUntil: 'domcontentloaded' });
    if (job.setup) await target.evaluate(job.setup);
    const tabId = await options.evaluate(async url => (await chrome.tabs.query({})).find(t => t.url === url).id, job.url);
    const popup = await context.newPage();
    await popup.goto(`${base}/popup.html?tab=${tabId}`);
    await popup.waitForSelector('#form:not([hidden])', { timeout: 15000 });
    out.notice = await popup.evaluate(() => (document.getElementById('notice').hidden ? '' : document.getElementById('notice').textContent));
    out.selectionOffered = await popup.evaluate(() => !document.getElementById('selRow').hidden);
    await popup.click('#save');
    await popup.waitForSelector('#result b', { timeout: 60000 });
    out.result = await popup.evaluate(() => document.getElementById('result').textContent);
    out.leftover = await target.evaluate(() => document.querySelectorAll('[data-kb-code-id]').length);
  } catch (e) {
    out.error = String(e && e.stack || e);
  }
  await context.close();
  fs.rmSync(profile, { recursive: true, force: true });
  fs.writeFileSync(process.argv[3], JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
