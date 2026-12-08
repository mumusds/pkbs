// 给样稿截图：node design/build/shots.mjs [页面名…] [--only=分区id]
// 每个页面、亮暗各一套：整页（1 倍）和每个分区（2 倍）。输出到 design/screenshots/。
// 截完用 scripts 里没有的依赖做不了压缩，所以这里只出 PNG；体积由 design/build/shrink.py 压成 256 色。
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const only = (args.find(a => a.startsWith('--only=')) || '').slice(7);
const pages = args.filter(a => !a.startsWith('--'));
const browser = await chromium.launch();
for (const name of ['index', 'home', 'mobile', 'admin', 'extension']) {
  if (pages.length && !pages.includes(name)) continue;
  for (const theme of ['light', 'dark']) {
    const ctx = await browser.newContext({ viewport: { width: 1840, height: 1000 }, deviceScaleFactor: 2, colorScheme: theme });
    const page = await ctx.newPage();
    await page.goto(pathToFileURL(join(here, '..', name + '.html')).href);
    await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
    await page.waitForTimeout(400);
    for (const id of await page.$$eval('section.sec', els => els.map(e => e.id))) {
      if (only && id !== only) continue;
      await page.locator('#' + id).screenshot({ path: join(here, '..', 'screenshots', `${name}-${id}-${theme}.png`), animations: 'disabled' });
    }
    if (!only) {
      const one = await browser.newContext({ viewport: { width: 1840, height: 1000 }, deviceScaleFactor: 1, colorScheme: theme });
      const p1 = await one.newPage();
      await p1.goto(pathToFileURL(join(here, '..', name + '.html')).href);
      await p1.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
      await p1.waitForTimeout(400);
      await p1.screenshot({ path: join(here, '..', 'screenshots', `${name}-${theme}.png`), fullPage: true, animations: 'disabled' });
      await one.close();
    }
    await ctx.close();
  }
}
await browser.close();
