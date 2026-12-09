/* 浏览器端到端测试的公共部分：载入扩展的 lib.js，打开一个不联网的页面。 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..', '..');

/* 扩展的 lib.js 是给浏览器写的（挂在 self 上）。这里放进一个空环境里执行，拿到 KB 对象。 */
function loadKB() {
  const box = { self: {} };
  vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'extension', 'lib.js'), 'utf8'), box);
  return box.self.KB;
}

/* 打开一个页面，内容由测试给，地址用样本的真实地址（站点规则按主机名匹配）。别的请求一律拦掉，测试不联网。 */
/* refetch：页面自己用 fetch 再取一次当前地址时给它的内容（字符串）；不传就和别的请求一样拦掉。 */
async function openPage(context, url, html, refetch) {
  const page = await context.newPage();
  const ok = body => ({ status: 200, contentType: 'text/html; charset=utf-8', body });
  await page.route('**/*', route => {
    const req = route.request();
    if (req.isNavigationRequest() && req.frame() === page.mainFrame()) return route.fulfill(ok(html));
    if (typeof refetch === 'string' && req.resourceType() === 'fetch' && req.url() === url) return route.fulfill(ok(refetch));
    return route.abort();
  });
  await page.goto(url, { waitUntil: 'domcontentloaded' });
  return page;
}

module.exports = { ROOT, loadKB, openPage };
