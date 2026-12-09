/* 在真的浏览器里对每个页面执行扩展的 KB.capture，把结果交回 Python 那边去转换和比对。
   用法：node ext_code.js <任务.json> <结果.json>
   任务：[{name, url, html, setup?, refetch?, probe?}]；setup 是一段在页面里先执行的脚本（比如选中一段文字）；
   refetch 是页面用 fetch 重新取当前地址时给它的内容；probe 是取完之后在页面里求值的一个表达式，结果放进 probe。
   KB.capture 的传法和扩展里一样：函数被序列化后送进页面，所以它引用了函数外面的变量就会在这里报错。 */
'use strict';
const fs = require('fs');
const { chromium } = require('playwright');
const { loadKB, openPage } = require('./lib.js');

(async () => {
  const jobs = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const KB = loadKB();
  const browser = await chromium.launch();
  const context = await browser.newContext();
  const out = {};
  for (const job of jobs) {
    const page = await openPage(context, job.url, job.html, job.refetch);
    try {
      if (job.setup) await page.evaluate(job.setup);
      const before = await page.evaluate(() => document.documentElement.outerHTML);
      const res = await page.evaluate(KB.capture);
      const after = await page.evaluate(() => document.documentElement.outerHTML);
      out[job.name] = { ...res, leftover: await page.evaluate(() => document.querySelectorAll('[data-kb-code-id]').length), pageUnchanged: before === after };
      if (job.probe) out[job.name].probe = await page.evaluate(job.probe);
    } catch (e) {
      out[job.name] = { error: String(e && e.stack || e) };
    }
    await page.close();
  }
  await browser.close();
  fs.writeFileSync(process.argv[3], JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
