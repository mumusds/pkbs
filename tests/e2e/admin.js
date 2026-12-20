/* 后台的浏览器测试（T13c）。用法：node admin.js <任务.json> <结果.json>，任务和结果的格式同 home.js。 */
'use strict';
const { main, shot, noOverflow } = require('./home.js');

const go = async (page, job, hash, sel) => {
  await page.goto(job.base + '/#/admin' + hash);
  await page.waitForSelector(sel);
};

/* 标签页（T50）：切到某个标签页；找标签，等那张卡片按这个词读完（卡片上的 data-q） */
const tagTab = async (page, k) => { await page.click(`#tags-tab-${k}`); await page.waitForSelector(`#tags-${k}:not([hidden])`); };
const tagFind = async (page, k, w) => {
  await page.fill('#tags-find', w);
  await page.waitForFunction(([k, w]) => document.getElementById('tags-' + k).dataset.q === w, [k, w]);
};

const CASES = {
  /* T77：回收站筛过之后点清空，只清筛出来的 */
  async t77_trash(page, job) {
    const out = {};
    const titles = () => page.locator('.table.trash tbody tr td:nth-child(2)').evaluateAll(tds => tds.map(td => td.textContent));
    await go(page, job, '/trash', '.table.trash tbody tr');
    out.clearText = await page.textContent('.toolbar .btn.danger');
    await page.fill('input[aria-label="按标题或来源筛选"]', '发票');
    await page.waitForFunction(() => document.querySelectorAll('.table.trash tbody tr').length === 2);
    out.clearFiltered = await page.textContent('.toolbar .btn.danger');
    await page.click('.toolbar .btn.danger');
    await page.waitForSelector('.dialog');
    out.dialog = await page.textContent('.dialog');
    await shot(page, job, 't77-trash-filtered');
    await page.click('.dialog .btn.danger');
    await page.waitForSelector('.page .empty');
    out.toast = await page.textContent('.toast');
    await page.fill('input[aria-label="按标题或来源筛选"]', '');
    await page.waitForSelector('.table.trash tbody tr');
    out.left = (await titles()).length;
    out.leftText = await page.textContent('.table.trash tbody');
    return out;
  },
  /* T90：命令菜单里内置分类写中文名、添加时不列它们；回来的是 200 却不是 JSON 时说得清 */
  async t90(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    await page.goto(job.base + '/#/');
    await page.waitForSelector(ta);
    await page.fill(ta, '/'); await page.waitForSelector('.slash .opt');
    out.findMenu = await page.textContent('.slash');
    await page.fill(ta, ''); await page.press(ta, 'Control+i');
    await page.waitForSelector('.ic.plus[aria-pressed=true]');
    await page.fill(ta, '/'); await page.waitForSelector('.slash .opt');
    out.addMenu = await page.textContent('.slash');
    out.addCats = await page.evaluate(() => [...document.querySelectorAll('select')].filter(s => [...s.options].some(o => o.textContent === '自动')).flatMap(s => [...s.options].map(o => o.value)));
    await page.route('**/v1/topics', r => r.fulfill({ status: 200, contentType: 'text/html', body: '<html>请先登录</html>' }));
    out.notJson = await page.evaluate(() => api('GET', '/v1/topics').then(() => 'ok', e => e.message));
    return out;
  },
  /* T89：内置分类不露内部名字、后台右栏的空提示排成一行、标签输入框有名字、自动同步关着时不说“约 60 秒” */
  async t89(page, job) {
    const out = {};
    await go(page, job, '/items', '.table tbody tr.click');
    out.catOptions = await page.locator('.toolbar select[aria-label="分类"] option').allTextContents();
    out.tableText = await page.textContent('.table tbody');
    out.hintInOneBox = await page.evaluate(() => { const e = document.querySelector('.split .empty'); return e ? [...e.children].map(x => x.tagName) : null; });
    await page.evaluate(id => editDrawer(id, () => {}), job.id);
    await page.waitForSelector('.drawer [data-act=save]');
    out.drawerCats = await page.locator('.drawer select[aria-label="分类"] option').evaluateAll(os => os.map(o => o.value));
    out.tagInputs = await page.locator('.drawer input[aria-label="标签"]').count();
    const hint = n => page.evaluate(n => { const was = state.me.auto_sync_seconds; state.me.auto_sync_seconds = n; const t = syncHint(); state.me.auto_sync_seconds = was; return t; }, n);
    out.hintOn = await hint(45);
    out.hintOff = await hint(0);
    return out;
  },
  /* T88：阅读区页脚不画“null”、抽屉保存后这一行跟着变、删掉后结果数减一、框里有字时按“/”不多打一个、
     右栏没保存点别的行先问、离开这一页先问、坏的深链接不白屏、入库把关填错在页面上就说 */
  async t88(page, job) {
    const out = {};
    const nap = ms => new Promise(r => setTimeout(r, ms));
    const ta = '.sbox textarea';
    await page.goto(job.base + '/#/');
    await page.waitForSelector(ta);
    await page.fill(ta, 'venv'); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    out.head = await page.textContent('.section-title b');
    await page.click('.results .result .result-title');
    await page.waitForSelector('.results .result .reader-foot:not([hidden])');
    out.foot = await page.textContent('.results .result .reader-foot');
    /* 框里有字，在别处按“/”：光标过去，字不变 */
    await page.evaluate(() => document.activeElement.blur());
    await page.keyboard.press('/');
    out.slash = [await page.evaluate(() => document.activeElement.tagName), await page.inputValue(ta)];
    /* 抽屉：打开焦点在标题上；改备注保存，这一行出现备注 */
    const row = page.locator('.results .result').first();
    await row.hover();
    await row.locator('.acts .ic').click();
    await page.waitForSelector('.drawer [data-act=save]');
    await nap(100);
    out.drawerFocus = await page.evaluate(() => { const a = document.activeElement; return a.tagName + ':' + a.value; });
    await page.fill('.drawer input[maxlength="500"]', '改过的备注');
    await page.click('.drawer [data-act=save]');
    await page.waitForSelector('.drawer', { state: 'detached' });
    out.note = await row.locator('.note').textContent();
    out.noteShown = await row.locator('.note').isVisible();
    /* 删掉一篇：标题行的数字跟着少 */
    await row.locator('.acts .ic').click();
    await page.waitForSelector('.drawer [data-act=save]');
    await page.evaluate(() => [...document.querySelectorAll('.drawer-foot button, .drawer-foot .menu-item')].find(b => b.textContent.trim() === '删除').click());
    await page.waitForSelector('.dialog');
    await page.click('.dialog .btn.danger');
    await page.waitForSelector('.drawer', { state: 'detached' });
    await page.waitForFunction(() => document.querySelector('.results .result').hidden);
    out.headAfter = await page.textContent('.section-title b');
    await page.click('.toast .linkbtn');                              // 撤销：放回来，数字也回来
    await page.waitForFunction(() => !document.querySelector('.results .result').hidden);
    out.headBack = await page.textContent('.section-title b');
    /* 后台：坏的深链接照样画得出来 */
    await page.goto(job.base + '/#/admin/items//%E0%A4%A');
    await page.waitForSelector('.table tbody tr.click');
    out.badLink = await page.locator('.table tbody tr.click').count();
    out.kinds = await page.locator('.table tbody tr.click .tag').allTextContents();
    /* 右栏改了没保存，点另一行：先问；不换，改的还在 */
    await page.click('.table tbody tr.click >> nth=0');
    await page.waitForSelector('.pane-body input[maxlength="80"]');
    await page.fill('.pane-body input[maxlength="80"]', '改了一半的标题');
    await page.click('.table tbody tr.click >> nth=1');
    await page.waitForSelector('.dialog');
    out.pickAsk = await page.textContent('.dialog');
    await page.click('.dialog .actions button >> nth=0');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.pickKept = await page.inputValue('.pane-body input[maxlength="80"]');
    /* 这时候换页：先问；留下，地址不变；再走一次点“离开”才走 */
    const at = await page.evaluate(() => location.hash);
    await page.evaluate(() => { location.hash = '#/admin/trash'; });
    await page.waitForSelector('.dialog');
    out.leaveAsk = await page.textContent('.dialog');
    await page.click('.dialog .actions button >> nth=0');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.stayed = (await page.evaluate(() => location.hash)) === at;
    out.stayKept = await page.inputValue('.pane-body input[maxlength="80"]');
    await page.evaluate(() => { location.hash = '#/admin/trash'; });
    await page.waitForSelector('.dialog');
    await page.click('.dialog .btn.danger');
    await page.waitForFunction(() => location.hash === '#/admin/trash' && !document.querySelector('.pane-body input[maxlength="80"]'));
    out.left = await page.evaluate(() => location.hash);
    /* 入库把关：填 9 分，页面上直接说，不发请求 */
    await go(page, job, '/settings', '.card h3');
    let puts = 0;
    page.on('request', r => { if (r.method() === 'PUT' && r.url().includes('/v1/admin/settings')) puts++; });
    const card = page.locator('.card', { has: page.locator('h3', { hasText: '入库把关' }) });
    await card.locator('input >> nth=0').fill('9');
    await card.locator('.btn.primary').click();
    await page.waitForSelector('.toast.bad');
    out.gateToast = await page.textContent('.toast.bad');
    out.gatePuts = puts;
    return out;
  },
  /* T87：表格里带竖线的格子、不认识的状态、重试沿用任务号、等提交时新写的字不清、回收站天数留空 */
  async t87(page, job) {
    const out = {};
    const nap = ms => new Promise(r => setTimeout(r, ms));
    const ta = '.sbox textarea';
    await page.goto(job.base + '/#/');
    await page.waitForSelector(ta);
    out.cells = await page.evaluate(() => [...md('| a \\| b | c |\n|---|---|\n| 1 | 2 |').querySelectorAll('th')].map(x => x.textContent));
    out.status = await page.evaluate(() => [statusName('archived'), statusName('没见过的')]);
    /* 两个文件，第二个发不出去：重试时四个请求带的是同一个任务号 */
    const jobs = [];
    let n = 0;
    await page.keyboard.press('Control+i');
    await page.waitForSelector('.sbox.add');
    await page.route('**/v1/add', async r => { jobs.push((r.request().postDataJSON() || {}).job); if (++n === 2) await r.abort(); else await r.continue(); });
    await page.setInputFiles('input[type=file]:not([webkitdirectory])', [
      { name: '甲篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.doc1, 'utf8') },
      { name: '乙篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.doc2, 'utf8') }]);
    await page.waitForFunction(() => /2 个文件|乙篇/.test(document.querySelector('.setup').textContent));
    await page.click('.setup-foot .btn.primary');
    await page.waitForSelector('.banner.bad');
    await page.click('.banner.bad .btn');
    await page.waitForFunction(() => !document.querySelector('.banner.bad') && /乙篇/.test((document.querySelector('.tasks') || {}).textContent || ''), null, { timeout: 60000 });
    await page.unroute('**/v1/add');
    out.jobs = jobs;
    /* 提交要等一会儿，这时候又写了一句：成了之后新写的还在 */
    await page.route('**/v1/add', async r => { await nap(1500); await r.continue(); });
    await page.fill(ta, '');
    await page.setInputFiles('input[type=file]:not([webkitdirectory])', [{ name: '丙篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.doc3, 'utf8') }]);
    await page.waitForFunction(() => /丙篇/.test(document.querySelector('.setup').textContent));
    await page.click('.setup-foot .btn.primary');
    await nap(300);
    await page.fill(ta, '等的时候又写的一句');
    await page.waitForFunction(() => /丙篇/.test((document.querySelector('.tasks') || {}).textContent || ''), null, { timeout: 60000 });
    await page.unroute('**/v1/add');
    await nap(300);
    out.typed = await page.inputValue(ta);
    out.fileGone = await page.evaluate(() => document.querySelector('.setup').hidden || !/丙篇/.test(document.querySelector('.setup').textContent));
    /* 回收站天数留空：不当成 0（那等于关掉回收站），直接说要填什么 */
    await go(page, job, '/settings', '.card h3');
    const card = page.locator('.card', { has: page.locator('h3', { hasText: '回收站' }) });
    await card.locator('input').fill('');
    await card.locator('.btn.primary').click();
    await page.waitForSelector('.toast.bad');
    out.daysToast = await page.textContent('.toast.bad');
    out.daysAsk = await page.locator('.dialog').count();
    out.trashDays = await page.evaluate(async () => (await api('GET', '/v1/admin/settings')).trash.keep_days);
    return out;
  },
  /* T86：把分类改成“仅本地”——先说会动多少篇，确认后里面已有的文档标成私密；T85：头像菜单里的权限叫法 */
  async t86(page, job) {
    const out = {};
    await go(page, job, '/cats', '.table.mid tbody tr');
    const at = await page.evaluate(cat => [...document.querySelectorAll('.table.mid tbody tr')].findIndex(tr => tr.querySelector('input[aria-label="分类的名字"]').value === cat), job.cat);
    await page.locator('.table.mid tbody tr').nth(at).locator('input[type=checkbox]').check();
    await page.click('.card:has(.table.mid) .btn.primary');
    await page.waitForSelector('.dialog');
    out.ask = await page.textContent('.dialog');
    await page.click('.dialog .btn.danger');
    await page.waitForSelector('.toast');
    out.toast = await page.textContent('.toast');
    await page.waitForSelector('.table.mid tbody tr');
    out.warnLeft = await page.locator('.banner.warn').count();
    await page.click('.avatar');
    out.who = await page.textContent('.amenu .who');
    return out;
  },
  /* T84：正文里的编号和引用、出错的提示能关、写了一大段再按 Esc 先问、对话框开着时 Ctrl+I 不动输入框、
     添加到一半失败内容不丢且重试用同一个键、回收站天数改小先问 */
  async t84(page, job) {
    const out = {};
    const nap = ms => new Promise(r => setTimeout(r, ms));
    const ta = '.sbox textarea';
    await page.goto(job.base + '/#/');
    await page.waitForSelector(ta);
    out.md = await page.evaluate(() => md('3. 三\n4. 四\n\n> 甲\n> 乙\n\n1. 一').innerHTML);
    await page.evaluate(() => { toast('坏了', true); });
    await page.click('.toast.bad .tclose');
    out.toastLeft = await page.locator('.toast.bad').count();
    /* 写了一大段：Esc 先问 */
    await page.keyboard.press('Control+i');
    await page.waitForSelector('.sbox.add');
    await page.fill(ta, '很长的一段笔记。'.repeat(40));
    /* Esc 是一层一层退的：先收起命令菜单、放大的输入框，再轮到清空 */
    const escToDialog = async () => { for (let i = 0; i < 4 && !(await page.locator('.dialog').count()); i++) { await page.press(ta, 'Escape'); await nap(200); } await page.waitForSelector('.dialog'); };
    await escToDialog();
    out.askText = await page.textContent('.dialog');
    await page.keyboard.press('Control+i');                 // 对话框开着：不切换添加模式
    out.addKept = await page.locator('.sbox.add').count();
    await page.click('.dialog .btn:not(.danger)');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.keptLen = (await page.inputValue(ta)).length;
    await page.focus(ta);
    await escToDialog();
    await page.click('.dialog .btn.danger');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.clearedLen = (await page.inputValue(ta)).length;
    /* 短的照旧直接清 */
    await page.fill(ta, '短短一句');
    await page.press(ta, 'Escape');
    await nap(150);
    out.shortAsk = await page.locator('.dialog').count();
    out.shortLen = (await page.inputValue(ta)).length;
    /* 两个文件，第二个发不出去：输入的还在；重试时两个请求用的还是原来的键 */
    const keys = [];
    let n = 0;
    await page.route('**/v1/add', async r => { keys.push(r.request().headers()['idempotency-key']); if (++n === 2) await r.abort(); else await r.continue(); });
    await page.setInputFiles('input[type=file]:not([webkitdirectory])', [
      { name: '第一篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.doc1, 'utf8') },
      { name: '第二篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.doc2, 'utf8') }]);
    await page.waitForFunction(() => /2 个文件|第二篇/.test(document.querySelector('.setup').textContent));
    await page.click('.setup-foot .btn.primary');
    await page.waitForSelector('.banner.bad');
    out.partText = await page.textContent('.banner.bad');
    out.filesKept = await page.evaluate(() => /第二篇/.test(document.querySelector('.setup').textContent) && !document.querySelector('.setup').hidden);
    await page.click('.banner.bad .btn');
    await page.waitForFunction(() => !document.querySelector('.banner.bad') && /第二篇/.test((document.querySelector('.tasks') || {}).textContent || ''), null, { timeout: 60000 });
    await page.unroute('**/v1/add');
    out.keys = keys;
    out.afterRetryCleared = await page.evaluate(() => document.querySelector('.setup').hidden || !/第二篇/.test(document.querySelector('.setup').textContent));
    /* 回收站天数改成 0：先问；点取消就不改 */
    await go(page, job, '/settings', '.card h3');
    const card = page.locator('.card', { has: page.locator('h3', { hasText: '回收站' }) });
    await card.locator('input').fill('0');
    await card.locator('.btn.primary').click();
    await page.waitForSelector('.dialog');
    out.trashAsk = await page.textContent('.dialog');
    await page.click('.dialog .btn:not(.danger)');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.trashDays = await page.evaluate(async () => (await api('GET', '/v1/admin/settings')).trash.keep_days);
    out.pressed = await page.evaluate(() => { location.hash = '#/admin/items'; return true; });
    /* T98：格子里还留着没保存的 0，离开系统页先问一句 */
    await page.waitForSelector('.dialog');
    out.leaveAsk = await page.textContent('.dialog');
    await page.click('.dialog .btn.danger');
    await page.waitForSelector('.seg button[aria-pressed]');
    out.segPressed = await page.locator('.seg button[aria-pressed="true"]').count();
    return out;
  },
  /* T83：查找取消前一次、对话框圈住 Tab、密码框回车、上传、表头键盘排序、没保存的修改不被冲掉、筛选变了清选中、出错有“重试”、
     待处理的通过和丢弃、输入框都有名字、退出登录 */
  async t83(page, job) {
    const out = {};
    const nap = ms => new Promise(r => setTimeout(r, ms));
    const ta = '.sbox textarea';
    /* 主页：第一次查找被拖住，改了词再按回车——只画第二次的结果 */
    await page.goto(job.base + '/#/');
    await page.waitForSelector(ta);
    let finds = 0;
    await page.route('**/v1/find', async r => { if (++finds === 1) await nap(1500); await r.continue().catch(() => {}); });
    await page.fill(ta, 'venv'); await page.press(ta, 'Enter');
    await nap(300);
    await page.fill(ta, job.second); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    await nap(1600);                                        // 被拖住的那一次这时早该回来了
    out.findTitles = await page.locator('.results .result .result-title').allTextContents();
    out.finds = finds;
    await page.unroute('**/v1/find');
    const reads = [];
    page.on('request', r => { if (r.url().includes('/v1/docs/')) reads.push(r.url()); });
    await page.click('.results .result .result-title');
    await page.waitForSelector('.results .result .reader-foot:not([hidden])');
    await nap(200);
    out.readBlocks = reads.length > 0 && reads.every(u => u.includes('blocks=1'));
    /* 两格的密码框：第一格回车跳到第二格，第二格回车等于点“确定” */
    const asked = page.evaluate(() => askSecret('测试', '', [{ label: '甲' }, { label: '乙' }]));
    await page.waitForSelector('.dialog input[aria-label="甲"]');
    await page.waitForFunction(() => document.activeElement && document.activeElement.getAttribute('aria-label') === '甲');
    await page.keyboard.type('abc'); await page.keyboard.press('Enter');
    out.secretSecond = await page.evaluate(() => document.activeElement.getAttribute('aria-label'));
    await page.keyboard.type('def'); await page.keyboard.press('Enter');
    out.secret = await asked;
    /* 对话框：Tab 怎么按焦点都在里面；关掉后焦点回到原来的地方 */
    await page.focus(ta);
    page.evaluate(() => confirmBox('测试', '内容', '好'));
    await page.waitForSelector('.dialog');
    out.trap = [];
    for (const k of ['Tab', 'Tab', 'Tab', 'Tab', 'Shift+Tab', 'Shift+Tab', 'Shift+Tab']) {
      await page.keyboard.press(k);
      out.trap.push(await page.evaluate(() => !!document.activeElement.closest('.dialog')));
    }
    await page.keyboard.press('Escape');
    await page.waitForSelector('.dialog', { state: 'detached' });
    out.focusBack = await page.evaluate(() => document.activeElement.tagName);
    /* 上传一个文件 */
    await page.fill(ta, '');
    await page.click('.sbox .plus');
    await page.setInputFiles('input[type=file]:not([webkitdirectory])', { name: '上传的一篇.md', mimeType: 'text/markdown', buffer: Buffer.from(job.uploadText, 'utf8') });
    await page.waitForSelector('.setup:not([hidden])');
    await page.click('.setup-foot .btn.primary');
    await page.waitForFunction(() => /已入库/.test((document.querySelector('.tasks') || {}).textContent || ''), null, { timeout: 60000 });
    out.uploadText = await page.textContent('.tasks');

    /* 全部内容：表头用键盘排序 */
    await go(page, job, '/items/archived', '.table tbody tr');
    const sortOf = () => page.locator('th.sortable').evaluateAll(ths => ths.map(t => t.getAttribute('aria-sort')).filter(Boolean));
    out.sort0 = await sortOf();
    await page.focus('th.sortable:not(.on)');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => { const t = document.querySelector('th.sortable.on'); return t && document.querySelectorAll('th.sortable.on').length === 1 && t === document.querySelector('th.sortable'); }).catch(() => {});
    out.sort1 = await page.locator('th.sortable').evaluateAll(ths => ths.map(t => t.getAttribute('aria-sort')));
    await page.focus('th.sortable.on');
    await page.keyboard.press(' ');
    await nap(400);
    out.sort2 = await page.locator('th.sortable').evaluateAll(ths => ths.map(t => t.getAttribute('aria-sort')));
    /* 右栏改了没保存，这时列表重读：改的还在 */
    await page.click('.table tbody tr.click');
    await page.waitForSelector('.pane input.input');
    await page.fill('.pane input.input', '改了一半的标题');
    const search = '.toolbar input[type=search], .toolbar input.input';
    const listed = page.waitForResponse(r => r.url().includes('/v1/admin/items?') && r.url().includes('q=venv'));
    await page.fill(search, 'venv');
    await listed; await nap(300);
    out.paneKept = await page.inputValue('.pane input.input').catch(() => '右栏被重画了');
    /* 勾了一行，换类型：选中的清掉 */
    await page.check('.table tbody tr .pick input');
    out.bulkOn = await page.isVisible('.bulk');
    await page.selectOption('.toolbar select[aria-label="类型"]', { index: 1 });
    await page.waitForFunction(() => { const b = document.querySelector('.bulk'); return !b || b.hidden; });
    await page.selectOption('.toolbar select[aria-label="类型"]', { index: 0 });   // 换回来：那一行又出现了，但不再是选中的
    await page.waitForSelector('.table tbody tr .pick input');
    out.bulkOff = !(await page.isVisible('.bulk')) && !(await page.isChecked('.table tbody tr .pick input'));

    /* 任务页读不出来：有“重试”，放开后点它能读出来 */
    await page.route('**/v1/admin/queue', r => r.abort());
    await page.goto(job.base + '/#/admin/tasks');
    await page.waitForSelector('.banner.bad .btn');
    out.failText = await page.textContent('.banner.bad');
    await page.unroute('**/v1/admin/queue');
    await page.click('.banner.bad .btn');
    await page.waitForSelector('.banner.bad', { state: 'detached' });
    out.failGone = true;

    /* 待处理：第一篇确认入库，第二篇丢弃 */
    await go(page, job, '/pending', '.table tbody tr.click');
    out.pending0 = await page.locator('.table tbody tr.click').count();
    await page.click('.table tbody tr.click');
    await page.waitForSelector('.pane [data-key=a]');
    await page.selectOption('.pane select', 'dev').catch(() => {});
    await page.click('.pane [data-key=a]');
    await page.waitForFunction(() => document.querySelectorAll('.table tbody tr.click').length === 1);
    out.approveToast = await page.locator('.toast').allTextContents();
    await page.click('.table tbody tr.click');
    await page.waitForSelector('.pane [data-key=x]');
    await page.click('.pane [data-key=x]');
    await page.waitForSelector('.dialog .btn.danger');
    await page.click('.dialog .btn.danger');
    await page.waitForFunction(() => !document.querySelector('.table tbody tr.click'));
    out.rejectToast = await page.locator('.toast').allTextContents();

    /* 每一页：看得见的输入框都有名字（标签、aria-label、title 或提示文字） */
    out.unnamed = [];
    for (const hash of ['', '/tasks', '/pending', '/items', '/trash', '/tags', '/tokens', '/cats', '/settings', '/system']) {
      await page.goto(job.base + '/#/admin' + hash);
      await nap(700);
      const bad = await page.evaluate(() => [...document.querySelectorAll('.page input, .page select, .page textarea')].filter(el => el.getClientRects().length && el.type !== 'hidden'
        && !(el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title || el.placeholder || el.closest('label') || (el.id && document.querySelector(`label[for="${el.id}"]`))))
        .map(el => el.tagName + '.' + el.className + '[' + (el.type || '') + ']'));
      bad.forEach(b => out.unnamed.push(hash + ' ' + b));
    }

    /* 退出登录：之后这个浏览器读不了 */
    await page.click('.avatar');
    await page.click('text=退出登录');
    await page.waitForFunction(() => !document.querySelector('.avatar'));
    out.afterLogout = await page.evaluate(async () => (await fetch('/v1/me')).status);
    return out;
  },
  /* T82：读列表“过期就丢”、轮询换了页面就停、换页面时调对话框和抽屉自己的关闭函数 */
  async t82(page, job) {
    const out = {};
    const nap = ms => new Promise(r => setTimeout(r, ms));
    await go(page, job, '', '.tiles');
    out.latest = await page.evaluate(async () => {
      const fresh = latest(), a = fresh(), b = fresh(), first = [a(), b()];
      const c = fresh();
      location.hash = '#/admin/tasks';
      await new Promise(r => setTimeout(r, 150));
      return [...first, c()];
    });
    out.poll = await page.evaluate(async () => {
      let n = 0;
      const p = poll(async () => { n++; await new Promise(r => setTimeout(r, 40)); return 10; });
      await new Promise(r => setTimeout(r, 400));
      const before = n;
      p.now(); p.now();                                   // 正在做的时候再催：不会变成两条线
      await new Promise(r => setTimeout(r, 300));
      const rate = n - before;
      location.hash = '#/admin/trash';
      await new Promise(r => setTimeout(r, 150));
      const at = n;
      await new Promise(r => setTimeout(r, 500));
      return { before, rate, grew: n - at };
    });
    out.dialog = await page.evaluate(async () => {
      const p = dialog('测试', h('p', {}, '内容'), [{ label: '好', value: 1 }]);
      const open = state.open.size;
      location.hash = '#/admin/tokens';
      const v = await Promise.race([p, new Promise(r => setTimeout(() => r('没有结束'), 1500))]);
      return { open, v, left: state.open.size, overlays: document.querySelectorAll('.overlay').length };
    });
    await page.evaluate(id => { editDrawer(id, () => {}); }, job.id);
    await page.waitForSelector('.drawer .drawer-body input');
    out.drawerOpen = await page.evaluate(() => state.open.size);
    await page.evaluate(() => { location.hash = '#/admin/stats'; });
    await page.waitForSelector('.drawer', { state: 'detached' });
    out.drawerLeft = await page.evaluate(() => [state.open.size, state.unsaved.size]);
    /* 回收站：先发的请求（筛“发”）晚回来，不能盖掉后发的（筛“发票”） */
    await page.route(/\/v1\/admin\/trash\?q=%E5%8F%91$/, async r => { await nap(900); await r.continue(); });
    await go(page, job, '/trash', '.table.trash tbody tr');
    const box = 'input[aria-label="按标题或来源筛选"]';
    await page.fill(box, '发');
    await nap(350);                                        // 过了 250 毫秒的防抖：第一个请求已经发出去，被拖着
    await page.fill(box, '发票');
    await page.waitForFunction(() => document.querySelectorAll('.table.trash tbody tr').length === 2);
    await nap(1200);                                       // 等被拖着的那个回来
    out.trashRows = await page.locator('.table.trash tbody tr td:nth-child(2)').evaluateAll(tds => tds.map(td => td.textContent));
    /* 概览页：请求还在路上时换了页面，回来之后不画、也不再排下一次 */
    let overview = 0;
    await page.route(/\/v1\/admin\/overview$/, async r => { overview++; await nap(500); await r.continue(); });
    await page.clock.install();                            // 页面里的定时器换成假的：下面一下子拨过去一分钟
    await page.evaluate(() => { location.hash = '#/admin'; });
    await nap(150);
    await page.evaluate(() => { location.hash = '#/admin/tasks'; });
    await page.waitForSelector('.page .card');
    await nap(900);                                        // 概览的那次请求这时候才回来
    const asked = overview;                                // 左边栏的数字每次进后台也读一次概览，所以不是 1
    await page.clock.fastForward(60000);
    await nap(700);
    out.overview = { later: overview - asked, title: await page.textContent('.main-head h2'), tiles: await page.locator('.tiles').count() };
    return out;
  },
  /* T56：编辑抽屉没有正文时说清楚为什么；图片的来源页面和代码段数；后台“已入库”的标签框有提示 */
  async t56(page, job) {
    const out = {};
    /* 查找结果的元信息行 */
    await page.goto(job.base + '/');
    await page.waitForSelector('.sbox textarea');
    await page.fill('.sbox textarea', 'venv'); await page.press('.sbox textarea', 'Enter');
    await page.waitForSelector('.results .result .meta a.origin');
    out.resultOrigin = await page.locator('.results .result .meta a.origin').evaluateAll(as => as.map(a => ({ text: a.textContent, href: a.getAttribute('href'), target: a.target, rel: a.rel })));
    out.resultMeta = await page.locator('.results .result .meta').allTextContents();
    /* 编辑抽屉：太长的、还没有文档的 */
    const why = async id => {
      await page.evaluate(id => editDrawer(id, () => {}), id);
      await page.waitForSelector('.drawer [data-why=no-body]');
      const t = await page.textContent('.drawer [data-why=no-body]');
      await page.click('.drawer .drawer-head .ic');
      await page.waitForSelector('.drawer', { state: 'detached' });
      return t;
    };
    out.long = await why(job.long);
    out.failed = await why(job.failed);
    /* 后台“全部内容”的详情 */
    await page.goto(job.base + '/#/admin/items');
    await page.waitForSelector('.split .table tr.click');
    await page.click(`.split .table tr.click:has-text("${job.title}")`);
    await page.waitForSelector('.pane-body .pane-title');
    await page.waitForFunction(t => document.querySelector('.pane-body .pane-title').textContent === t, job.title);
    out.sub = await page.textContent('.pane-body .pane-title + .row .s');
    out.kv = await page.locator('.pane-body dl.kv').evaluate(dl => {
      const dts = [...dl.querySelectorAll('dt')];
      const dt = dts.find(x => x.textContent === '图片来源');
      const a = dt && dt.nextElementSibling.querySelector('a');
      return a ? { text: a.textContent, href: a.getAttribute('href'), target: a.target, rel: a.rel } : null;
    });
    /* 标签框：输入时提示库里已有的标签 */
    const box = '.pane-body .form .tagbox input';
    out.tagbox = await page.locator(box).count();
    await page.click(box);
    await page.keyboard.press('End');
    await page.keyboard.type('，部');
    await page.waitForSelector('.pane-body .tagbox .menu:not([hidden]) .menu-item');
    out.menu = await page.locator('.pane-body .tagbox .menu-item').allTextContents();
    await shot(page, job, 'admin-item-origin');
    return out;
  },

  /* 每一页都能打开、没有脚本错误；导航、概览的“需要处理” */
  async tour(page, job) {
    const out = { pages: {} };
    await go(page, job, '', '#todo-card');
    out.nav = await page.locator('.side a.nav').evaluateAll(as => as.map(a => a.textContent));
    out.navIcons = await page.locator('.side a.nav svg.i').count();
    await page.waitForFunction(() => !document.getElementById('tags-count').hidden && !document.getElementById('cats-count').hidden);
    out.counts = await page.evaluate(() => Object.fromEntries(['pending', 'tags', 'cats'].map(k => [k, document.getElementById(k + '-count').textContent])));
    out.todos = await page.locator('#todo-card .todo').evaluateAll(xs => xs.map(x => x.textContent));
    out.title = await page.textContent('.main-head h2');
    await shot(page, job, 'admin-overview', true);
    for (const [hash, sel, name] of [['/pending', '.split .table tr.click', 'pending'], ['/items', '.split .table tr.click', 'items'], ['/tags', '#tags-tiles .tile', 'tags'],
      ['/cats', '#cat-suggestions .sugg', 'cats'], ['/tasks', '.page .card', 'tasks'], ['/stats', '.llm-usage', 'stats'], ['/tokens', '.page .table', 'tokens'], ['/system', '.sysrow', 'system']]) {
      await go(page, job, hash, sel);
      out.pages[name] = { title: await page.textContent('.main-head h2'), h2s: await page.locator('.page h2').count(), overflow: await noOverflow(page) };
      if (name === 'pending') { await page.click('.split .table tr.click'); await page.waitForSelector('.pane .pane-title, .pane .held, .pane h3'); out.paneText = await page.textContent('.pane'); }
      await shot(page, job, 'admin-' + name, true);
    }
    await go(page, job, '/nothing', '.page .empty');
    out.unknown = await page.textContent('.page .empty');
    return out;
  },

  /* trash（T20）：侧栏角标、回收站页、放回去、清空 */
  async trash(page, job) {
    const out = {};
    await go(page, job, '/trash', '.table.trash tbody tr');
    await page.waitForFunction(() => !document.getElementById('trash-count').hidden);
    out.badge = await page.textContent('#trash-count');
    out.badgeClass = await page.getAttribute('#trash-count', 'class');
    out.title = await page.textContent('.main-head h2');
    out.rows = await page.locator('.table.trash tbody tr').evaluateAll(rs => rs.map(r => [...r.querySelectorAll('td')].slice(1, 5).map(td => td.textContent)));
    out.note = await page.textContent('.trash-note');
    out.foot = await page.textContent('.table-foot');
    out.clearText = await page.textContent('.toolbar .btn.danger');
    out.overflow = await noOverflow(page);
    await shot(page, job, 'admin-trash', true);
    await page.click('.table.trash tbody tr >> nth=0 >> input[type=checkbox]');
    out.clearPicked = await page.textContent('.toolbar .btn.danger');
    await page.click('.table.trash tbody tr >> nth=0 >> input[type=checkbox]');
    await page.click(`.table.trash tr[data-id="${job.restore}"] .btn.sm:not(.danger)`);     // 放回去：不用确认
    await page.waitForSelector('.toast .linkbtn');
    out.restoreToast = await page.textContent('.toast');
    await page.waitForFunction(() => document.querySelectorAll('.table.trash tbody tr').length === 1);
    out.badgeAfter = await page.textContent('#trash-count');
    await page.click('.toast .linkbtn');                                                    // 去看看：全部内容里有它
    await page.waitForSelector('.split .table tr.click');
    out.itemsRows = await page.locator('.split .table tr.click').count();
    out.itemsText = await page.textContent('.split .table tbody');
    await go(page, job, '/trash', '.table.trash tbody tr');
    await page.click('.toolbar .btn.danger');
    await page.waitForSelector('.dialog .actions .btn.danger');
    out.clearDialog = await page.textContent('.dialog');
    out.clearFocus = await page.evaluate(() => document.activeElement.textContent);          // 默认焦点在“取消”上
    await shot(page, job, 'admin-trash-clear');
    await page.click('.dialog .actions .btn.danger');
    await page.waitForSelector('.page .empty');
    out.empty = await page.textContent('.page .empty');
    out.badgeHidden = await page.evaluate(() => document.getElementById('trash-count').hidden);
    await shot(page, job, 'admin-trash-empty');
    // 设置里的保留天数：改成 0 → 回收站页是“已关闭”
    await go(page, job, '/system', 'input[aria-label="回收站保留天数"]');
    out.keepDays = await page.inputValue('input[aria-label="回收站保留天数"]');
    await page.fill('input[aria-label="回收站保留天数"]', '0');
    await page.click('.card:has(input[aria-label="回收站保留天数"]) .btn.primary');
    await page.waitForSelector('.dialog');                  // 关掉回收站之前先问一句（T84）
    out.closeAsk = await page.textContent('.dialog');
    await page.click('.dialog .btn.danger');
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('已保存')));   // 等这一次保存的提示：前面清空回收站的提示可能还在，认错了就会在保存完成之前离开
    await go(page, job, '/trash', '.page .empty');
    out.closed = await page.textContent('.page .empty');
    return out;
  },

  /* 标签页：就地确认的合并、不是重复、手动并入、删别名、看文档 */
  async tags(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-dupes .dupe');
    out.groups = await page.locator('#tags-dupes .dupe').evaluateAll(xs => xs.map(x => ({ names: [...x.querySelectorAll('.pick-tag')].map(l => l.textContent), why: x.querySelector('.why').textContent, keep: (x.querySelector('input:checked') || {}).value })));
    out.singles = await page.locator('#tags-single tbody tr').count();
    // 第一组：点“合并”只是算篇数，按钮就地变成确认；再点一次才合并
    const first = page.locator('#tags-dupes .dupe').first();
    await first.locator('[data-act=merge]').click();
    await page.waitForFunction(() => /确认合并/.test(document.querySelector('#tags-dupes .dupe [data-act=merge]').textContent));
    out.armed = await first.locator('[data-act=merge]').textContent();
    out.dialogsWhileArmed = await page.locator('.overlay').count();
    await shot(page, job, 'admin-tags-armed', true);
    await first.locator('[data-act=merge]').click();
    await page.waitForFunction(n => document.querySelectorAll('#tags-dupes .dupe').length === n - 1, out.groups.length);
    out.afterMerge = await page.locator('#tags-dupes .dupe').count();
    // 下一组：不是重复
    if (out.afterMerge) {
      await page.locator('#tags-dupes .dupe').first().locator('[data-act=notdup]').click();
      await page.waitForFunction(n => document.querySelectorAll('#tags-dupes .dupe').length === n - 1, out.afterMerge);
    }
    out.afterNotDup = await page.locator('#tags-dupes .dupe').count();
    // 别名表里多了合并时记下的一条，可以删
    out.aliasRows = await page.locator('#tags-alias tbody tr').evaluateAll(xs => xs.map(x => x.textContent));
    // 手动并入：对话框里先算篇数，再确认；不记别名
    await tagTab(page, 'all');
    await tagFind(page, 'all', job.manual);
    await page.locator(`#tags-all tr[data-tag="${job.manual}"] [data-act=into]`).click();
    await page.waitForSelector('.overlay .dialog');
    await page.fill('.overlay .dialog .tagbox input', job.manualTo);
    await page.uncheck('.overlay .dialog .check input');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForFunction(() => /确认并入/.test(document.querySelector('.overlay .dialog .actions .btn.primary').textContent));
    out.manualArmed = await page.textContent('.overlay .dialog .actions .btn.primary');
    await shot(page, job, 'admin-tags-into');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForSelector('.overlay', { state: 'detached' });
    await page.waitForFunction(t => !document.querySelector(`#tags-all tr[data-tag="${t}"]`), job.manual);
    // 删一条合并时记下的别名
    await page.fill('#tags-find', '');
    await tagTab(page, 'alias');
    const del = page.locator('#tags-alias [data-act=unalias]').first();
    out.canDeleteAlias = await del.count();
    if (out.canDeleteAlias) {
      await del.click();
      await page.waitForSelector('.overlay .dialog');
      out.confirmFocus = await page.evaluate(() => document.activeElement.textContent);
      out.confirmLabel = await page.textContent('.overlay .dialog .actions .btn.danger');
      await page.click('.overlay .dialog .actions .btn.danger');
      await page.waitForSelector('.overlay', { state: 'detached' });
      // 删完会重新读两张表；等它画完再往下点，不然点到的按钮会被换掉（机器忙时见过）
      await page.waitForFunction(() => !document.querySelector('#tags-alias [data-act=unalias]'));
    }
    // 去掉（T42）：也是就地确认，不弹对话框；改完这一行没了
    if (job.remove) {
      await tagTab(page, 'all');
      await tagFind(page, 'all', job.remove);
      const sel = `#tags-all tr[data-tag="${job.remove}"] [data-act=remove]`;
      out.removeLabel = await page.textContent(sel);
      await page.click(sel);
      await page.waitForFunction(s => /确认去掉/.test(document.querySelector(s).textContent), sel);
      out.removeArmed = await page.textContent(sel);
      out.removeSolid = await page.evaluate(s => document.querySelector(s).className, sel);
      out.removeDialogs = await page.locator('.overlay').count();
      await shot(page, job, 'admin-tags-remove', true);
      await page.click(sel);
      await page.waitForFunction(t => !document.querySelector(`#tags-all tr[data-tag="${t}"]`), job.remove);
      out.removeEmpty = await page.textContent('#tags-all tbody');
    }
    // 看文档：跳到“全部内容”，筛选框里填好标签名
    await tagTab(page, 'all');
    await tagFind(page, 'all', job.manualTo);
    await page.locator(`#tags-all tr[data-tag="${job.manualTo}"] [data-act=docs]`).click();
    await page.waitForSelector('#tags-find', { state: 'detached' });             // 标签页自己也有搜索框：等它走了再读“全部内容”的
    await page.waitForSelector('.toolbar input[type=search], .page input[type=search]');
    out.jump = { hash: await page.evaluate(() => decodeURIComponent(location.hash)), filter: await page.inputValue('.page input[type=search]') };
    return out;
  },

  /* 数字块加标签页（T50）：数字块、切标签页（点数字块、点标签页、方向键）、地址里的标签页、找标签跟着标签页走、重新检查在工具行 */
  async tags_tabs(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-tiles .tile');
    const state = () => page.evaluate(() => ({
      shown: [...document.querySelectorAll('[role=tabpanel]')].filter(p => !p.hidden).map(p => p.id),
      selected: [...document.querySelectorAll('#tags-tools [role=tab]')].filter(b => b.getAttribute('aria-selected') === 'true').map(b => b.dataset.tab),
      hash: location.hash, focus: document.activeElement.id || '' }));
    out.tiles = await page.locator('#tags-tiles .tile').evaluateAll(xs => xs.map(x => ({ tab: x.dataset.tab, l: x.querySelector('.l').textContent, n: x.querySelector('.n').textContent,
      help: x.querySelector('.help').textContent, warn: x.classList.contains('warn') })));
    out.tabs = await page.locator('#tags-tools [role=tab]').evaluateAll(xs => xs.map(x => [x.dataset.tab, x.textContent, x.querySelector('.count').className]));
    out.first = await state();
    out.recheck = [await page.locator('#tags-tools [data-act=recheck]').count(), await page.locator('[role=tabpanel] [data-act=recheck]').count()];
    await shot(page, job, 'admin-tags-tabs', true);
    // 点数字块：切到对应的标签页，地址跟着变，没有重画整页
    await page.evaluate(() => { document.getElementById('tags-tiles').__same = 1; });     // 整页重画过的话，这个元素就换了
    await page.click('#tags-tiles [data-tab=single]');
    out.byTile = await state();
    // 方向键：右、右、右（回到第一个）、左
    await page.focus('#tags-tab-single');
    out.keys = [];
    for (const k of ['ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowLeft']) { await page.keyboard.press(k); out.keys.push(await state()); }
    await page.click('#tags-tab-single');
    out.byTab = await state();
    out.same = await page.evaluate(() => document.getElementById('tags-tiles').__same === 1);
    // 刷新：还在“只用一次”
    await page.reload();
    await page.waitForSelector('#tags-single tbody tr');
    out.reload = await state();
    // 找标签：在“只用一次”里找，换到别的标签页时带着
    const rows = (k, attr) => page.locator(`#tags-${k} [data-${attr}]`).evaluateAll((xs, a) => xs.map(x => x.dataset[a]), attr);
    await tagFind(page, 'single', job.word);
    out.find = { single: await rows('single', 'tag'), count: await page.textContent('#tags-single .card-head .count') };
    await tagTab(page, 'dupes');
    await page.waitForFunction(w => document.getElementById('tags-dupes').dataset.q === w, job.word);
    out.find.dupes = await page.locator('#tags-dupes .dupe').evaluateAll(xs => xs.map(x => [...x.querySelectorAll('.pick-tag input')].map(i => i.value)));
    await tagTab(page, 'all');
    await page.waitForFunction(w => document.getElementById('tags-all').dataset.q === w, job.word);
    out.find.all = await rows('all', 'tag');
    await tagTab(page, 'alias');
    out.find.alias = await rows('alias', 'alias');
    out.find.tiles = await page.locator('#tags-tiles .tile .n').allTextContents();           // 数字块不跟着找标签变
    // 别名表：找的时候配置和内置的一起列；清空后又收起来
    await tagFind(page, 'alias', job.aliasWord);
    out.aliasFound = await rows('alias', 'alias');
    await tagFind(page, 'alias', '');
    out.aliasCleared = [await rows('alias', 'alias'), await page.locator('#tags-alias [data-act=more-alias]').count()];
    // 没找到
    out.none = {};
    for (const k of ['dupes', 'single', 'all', 'alias']) {
      await tagTab(page, k);
      await tagFind(page, k, job.none);
      out.none[k] = (await page.textContent(`#tags-${k}`)).trim();
    }
    await tagFind(page, 'alias', '');
    // 后台最窄的 1000 像素：工具行放得下或者折行，没有横向滚动
    await tagTab(page, 'dupes');
    await page.setViewportSize({ width: 1000, height: 900 });
    await page.waitForTimeout(200);
    out.narrow = { overflow: await noOverflow(page), tools: await page.evaluate(() => { const t = document.getElementById('tags-tools').getBoundingClientRect(); return t.height; }) };
    await shot(page, job, 'admin-tags-tabs-1000', true);
    return out;
  },

  /* 疑似重复（T47）：按建议全部合并（对话框确认）、重新检查、“可能不是重复”收起、留下哪个、确认时的“取消” */
  async tags_dupes(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-dupes .dupe');
    const D = '#tags-dupes';
    const shown = () => page.locator(`${D} .dupe`).evaluateAll(xs => xs.filter(x => x.offsetParent).map(x => x.dataset.conf));
    out.conf = await page.locator(`${D} .dupe`).evaluateAll(xs => xs.map(x => x.dataset.conf));
    out.shown = await shown();
    out.mergeAll = await page.textContent(`${D} [data-act=merge-all]`);
    // “可能不是重复”收起，点了展开、再点收起
    const more = `${D} [data-act=more-dupes]`;
    out.more = await page.textContent(more);
    await page.click(more);
    out.expanded = [await shown(), await page.textContent(more)];
    await page.click(more);
    out.collapsed = await shown();
    // 改单选：说明跟着变
    const likely = page.locator(`${D} .dupe[data-conf=likely]`);
    out.arrow0 = await likely.locator('.arrow-into').textContent();
    await likely.locator('.pick-tag', { hasText: job.other }).click();
    out.arrow1 = await likely.locator('.arrow-into').textContent();
    // 点“合并”等确认时，旁边是“取消”；点了变回去
    await likely.locator('[data-act=merge]').click();
    await page.waitForFunction(s => /确认合并/.test(document.querySelector(s).textContent), `${D} .dupe[data-conf=likely] [data-act=merge]`);
    out.armed = [await likely.locator('[data-act=merge]').textContent(), await likely.locator('[data-act=cancel]').textContent()];
    await likely.locator('[data-act=cancel]').click();
    out.cancelled = [await likely.locator('[data-act=merge]').textContent(), await likely.locator('[data-act=notdup]').textContent()];
    // 按建议全部合并：先取消，再确认
    await page.click(`${D} [data-act=merge-all]`);
    await page.waitForSelector('.overlay .dialog');
    out.dialog = { title: await page.textContent('.overlay .dialog h3'), plan: await page.locator('.overlay .dialog li').allTextContents(),
      text: await page.textContent('.overlay .dialog p'), buttons: await page.locator('.overlay .dialog .actions button').allTextContents() };
    await shot(page, job, 'admin-tags-merge-all');
    await page.click('.overlay .dialog .actions button >> nth=0');
    await page.waitForSelector('.overlay', { state: 'detached' });
    out.afterCancel = await page.locator(`${D} .dupe`).count();
    await page.click(`${D} [data-act=merge-all]`);
    await page.waitForSelector('.overlay .dialog');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForSelector('.overlay', { state: 'detached' });
    await page.waitForFunction(s => !document.querySelector(s + ' .dupe[data-conf=sure]'), D);
    out.toast = await page.locator('.toast').last().textContent();
    out.after = [await page.locator(`${D} .dupe`).evaluateAll(xs => xs.map(x => x.dataset.conf)), await page.locator(`${D} [data-act=merge-all]`).count()];
    out.nav = await page.evaluate(() => { const c = document.getElementById('tags-count'); return c ? [c.textContent, c.hidden] : null; });
    // 重新检查
    await page.click('#tags-tools [data-act=recheck]');
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('检查完了')));
    out.recheck = await page.locator('.toast', { hasText: '检查完了' }).last().textContent();
    return out;
  },

  /* T65：疑似重复翻页；“按建议全部合并”算的是全部页上“确定”的组，做的时候写做到第几组；中途失败停住 */
  async tags_dupes_pages(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-dupes .dupe');
    const D = '#tags-dupes';
    const pager = () => page.locator(`${D} .pager`).evaluate(el => [...el.childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' '));
    const first = () => page.locator(`${D} .dupe .pick-tag`).first().textContent();
    out.page1 = { rows: await page.locator(`${D} .dupe`).count(), pager: await pager(), count: await page.textContent(`${D} .card-head .count`),
      mergeAll: await page.textContent(`${D} [data-act=merge-all]`), cut: await page.locator(`${D} [data-cut]`).count(), first: await first() };
    await page.click(`${D} .pager [data-act=next]`);
    await page.waitForFunction(s => document.querySelector(s + ' .pager').textContent.includes('2 / 2'), D);
    out.page2 = { rows: await page.locator(`${D} .dupe`).count(), pager: await pager(), first: await first(),
      conf: await page.locator(`${D} .dupe`).evaluateAll(xs => [...new Set(xs.map(x => x.dataset.conf))]) };
    // 找标签：回到第 1 页，筛出来的不够一页就没有翻页
    await tagFind(page, 'dupes', job.word);
    out.found = { rows: await page.locator(`${D} .dupe`).count(), pager: await page.locator(`${D} .pager`).count() };
    await tagFind(page, 'dupes', '');
    out.backTo = await pager();
    // 体检接口被调了几次、合并接口真改了几次；第 failAt 次真改时让它失败
    let real = 0;
    await page.route('**/v1/admin/tags/merge', async route => {
      const body = route.request().postDataJSON();
      if (body.dry_run) return route.continue();
      real++;
      if (job.failAt && real === job.failAt) return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: '模拟的失败' }) });
      await new Promise(r => setTimeout(r, 120));          // 慢一点：看得到进度在变
      return route.continue();
    });
    await page.click(`${D} [data-act=merge-all]`);
    await page.waitForSelector('.overlay .dialog');
    out.dialog = { title: await page.textContent('.overlay .dialog h3'), items: await page.locator('.overlay .dialog li').count(),
      last: await page.locator('.overlay .dialog li').last().textContent() };
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForFunction(s => /已合并 [1-9]\d* \/ \d+ 组/.test((document.querySelector(s + ' [data-progress]') || {}).textContent || ''), D);
    out.progress = { text: (await page.textContent(`${D} [data-progress]`)).replace(/\d+ \//, 'N /'), stop: await page.locator(`${D} [data-act=stop-all]:visible`).count(),
      button: await page.locator(`${D} [data-act=merge-all]:visible`).count() };
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => /合并了 \d+ 组|停在/.test(t.textContent)), null, { timeout: 60000 });
    out.toast = await page.locator('.toast', { hasText: /合并了 \d+ 组|停在/ }).last().textContent();
    await page.waitForFunction(s => !document.querySelector(s + ' [data-progress]:not([hidden])'), D);
    out.after = { sure: await page.locator(`${D} .dupe[data-conf=sure]`).count(), rows: await page.locator(`${D} .dupe`).count(),
      tile: await page.textContent('#tags-tiles [data-tab=dupes] .n'), real };
    await shot(page, job, 'admin-tags-dupes-pages');
    return out;
  },

  /* T66：“全部标签”多选（去掉、合并到…）；两处的多选都跨页记着；只看已选的；切标签页先问；超过 50 个分次调接口 */
  /* T74：分四批去掉 200 个标签，第三批时接口出错：说清做到第几批、前面的改了；列表重新读，选中的清掉 */
  async tags_partway(page, job) {
    const out = {}, S = '#tags-single';
    await go(page, job, '/tags/single', `${S} tbody tr[data-tag]`);
    const bulk = () => page.evaluate(s => { const b = document.querySelector(s + ' .bulk'); return b.hidden ? null : b.querySelector('b').textContent; }, S);
    await page.check(`${S} thead input`);
    await page.click(`${S} .pager [data-act=next]`);
    await page.waitForFunction(s => document.querySelector(s + ' .pager').textContent.includes('2 / '), S);
    await page.check(`${S} thead input`);
    out.picked = await bulk();
    let real = 0;
    await page.route('**/v1/admin/tags/remove', async route => {
      const b = route.request().postDataJSON();
      if (!b.dry_run && ++real === job.failAt) return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: '磁盘满了' }) });
      return route.continue();
    });
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => document.querySelector(s + ' [data-act=remove-picked]').textContent.includes('确认去掉'), S);
    out.armed = await page.textContent(`${S} [data-act=remove-picked]`);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForSelector('.toast.bad');
    out.toast = await page.locator('.toast.bad span').last().textContent();
    await page.waitForFunction(([s, want]) => document.querySelector(s + ' .card-head .count').textContent === want && !document.querySelector(s + ' [data-act=remove-picked]').disabled, [S, job.total]);
    out.total = await page.textContent(`${S} .card-head .count`);
    out.button = await page.textContent(`${S} [data-act=remove-picked]`);
    out.realCalls = real;
    await shot(page, job, 'admin-tags-partway');
    return out;
  },
  async tags_pick(page, job) {
    const out = {};
    const A = '#tags-all', S = '#tags-single';
    await go(page, job, '/tags/all', `${A} tbody tr[data-tag]`);
    const names = P => page.locator(`${P} tbody tr[data-tag]`).evaluateAll(xs => xs.map(x => x.dataset.tag));
    const bulk = P => page.evaluate(s => { const b = document.querySelector(s + ' .bulk'); return b.hidden ? null : b.querySelector('b').textContent; }, P);
    const pagerOf = P => page.evaluate(s => [...document.querySelector(s + ' .pager').childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' '), P);
    const box = (P, t) => `${P} tr[data-tag="${t}"] td.pick input`;
    const turn = async (P, act, want) => { await page.click(`${P} .pager [data-act=${act}]`); await page.waitForFunction(([s, w]) => document.querySelector(s + ' .pager').textContent.includes(w), [P, want]); };
    const armThen = async (P, act, word) => {
      await page.click(`${P} [data-act=${act}]`);
      await page.waitForFunction(([s, a, w]) => document.querySelector(`${s} [data-act=${a}]`).textContent.includes(w), [P, act, word]);
      const text = await page.textContent(`${P} [data-act=${act}]`);
      await page.click(`${P} [data-act=${act}]`);
      return text;
    };
    // 全部标签：第一页选两个，翻到第二页再选一个
    const p1 = await names(A);
    await page.check(box(A, p1[3])); await page.check(box(A, p1[4]));
    out.two = { bulk: await bulk(A), sel: await page.locator(`${A} tr.sel`).count(), mergeOff: await page.isDisabled(`${A} [data-act=merge-picked-to]`) };
    await turn(A, 'next', '2 / ');
    const p2 = await names(A);
    await page.check(box(A, p2[0]));
    out.three = await bulk(A);
    out.wide = await page.evaluate(s => { const b = document.querySelector(s + ' .bulk').getBoundingClientRect(); return document.documentElement.scrollWidth > innerWidth || b.right > innerWidth + 1; }, A);   // 手机上批量栏折行，不撑出横向滚动
    await shot(page, job, 'admin-tags-pick');
    // 换排序、找标签之后还记着
    await page.click(`${A} th[data-sort=name]`);
    await page.waitForFunction(s => document.querySelector(s + ' th[data-sort=name]').classList.contains('on'), A);
    out.afterSort = (await bulk(A)).replace(/（.*）/, '');
    await tagFind(page, 'all', p1[3]);
    out.afterFind = { bulk: await bulk(A), checked: await page.isChecked(box(A, p1[3])) };
    await tagFind(page, 'all', '');
    // 只看已选的
    await page.click(`${A} [data-act=only-picked]`);
    await page.waitForFunction(s => document.querySelector(s + ' .pager').textContent.includes('只列出选中的'), A);
    out.only = { rows: (await names(A)).sort(), pager: await pagerOf(A), button: await page.textContent(`${A} [data-act=only-picked]`), bulk: await bulk(A) };
    await page.click(`${A} [data-act=only-picked]`);
    await page.waitForFunction(s => document.querySelector(s + ' .pager').textContent.includes('共 '), A);
    // 切标签页：先问；留在这里不动，切过去清掉
    await page.click('#tags-tab-alias');
    await page.waitForSelector('.overlay .dialog');
    out.ask = { title: await page.textContent('.overlay .dialog h3'), text: await page.textContent('.overlay .dialog p'), buttons: await page.locator('.overlay .dialog .actions button').allTextContents() };
    await page.click('.overlay .dialog .actions button >> nth=0');
    await page.waitForSelector('.overlay', { state: 'detached' });
    out.stayed = [await page.getAttribute('#tags-tab-all', 'aria-selected'), await bulk(A)];
    // 合并到…：点选中的某一个，它留下
    await page.click(`${A} [data-act=merge-picked-to]`);
    await page.waitForSelector('.overlay .dialog');
    out.mergeDialog = { title: await page.textContent('.overlay .dialog h3'), keeps: (await page.locator('.overlay .dialog [data-keep]').allTextContents()).sort() };
    await page.click(`.overlay .dialog [data-keep="${p1[3]}"]`);
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForFunction(() => /确认合并/.test(document.querySelector('.overlay .dialog .actions .btn.primary').textContent));
    out.mergeArmed = await page.textContent('.overlay .dialog .actions .btn.primary');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForSelector('.overlay', { state: 'detached' });
    await page.waitForFunction(s => document.querySelector(s + ' .bulk').hidden, A);
    out.mergeToast = await page.locator('.toast').last().textContent();
    // 去掉：第一页选一个、第二页选一个，一起去掉
    await tagFind(page, 'all', '');
    await page.click(`${A} th[data-sort=count]`);
    await page.waitForFunction(s => document.querySelector(s + ' th[data-sort=count]').classList.contains('on'), A);
    const q1 = await names(A);
    await page.check(box(A, q1[5]));
    await turn(A, 'next', '2 / ');
    const q2 = await names(A);
    await page.check(box(A, q2[1]));
    out.dropBulk = await bulk(A);
    out.dropArmed = await armThen(A, 'remove-picked', '确认去掉');
    await page.waitForFunction(s => document.querySelector(s + ' .bulk').hidden, A);
    out.dropped = [q1[5], q2[1]];
    out.afterDrop = { total: await page.textContent(`${A} .card-head .count`) };
    // 切过去：清掉
    await page.check(box(A, (await names(A))[0]));
    await page.click('#tags-tab-single');
    await page.waitForSelector('.overlay .dialog');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForFunction(() => document.querySelector('#tags-tab-single').getAttribute('aria-selected') === 'true');
    await page.waitForSelector(`${S} tbody tr[data-tag]`);
    await tagTab(page, 'all');
    await page.waitForFunction(s => document.querySelector(s + ' .bulk').hidden && !document.querySelector(s + ' tr.sel'), A);
    out.cleared = await page.locator(`${A} td.pick input:checked`).count();
    // 只用一次：跨页选满，超过 200 个不让选；超过 50 个分次调接口，按钮上写做到第几次
    await tagTab(page, 'single');
    await page.check(`${S} thead input`);
    await turn(S, 'next', '2 / ');
    await page.check(`${S} thead input`);
    out.s200 = await bulk(S);
    await turn(S, 'next', '3 / ');
    const s3 = await names(S);
    await page.click(box(S, s3[0]));          // 选不上：check() 会因为状态没变报错，所以用 click
    await page.waitForSelector('.toast.bad');
    out.full = { toast: await page.locator('.toast.bad span').last().textContent(), checked: await page.isChecked(box(S, s3[0])), bulk: await bulk(S) };
    const calls = [], seen = new Set();
    await page.route('**/v1/admin/tags/remove', async route => {
      const b = route.request().postDataJSON();
      calls.push([b.tags.length, !!b.dry_run]);
      await new Promise(r => setTimeout(r, 150));
      return route.continue();
    });
    const watch = page.evaluate(s => new Promise(res => { const got = new Set(); const t = setInterval(() => { const b = document.querySelector(s + ' [data-act=remove-picked]'); if (b && /\d+ \/ \d+…/.test(b.textContent)) got.add(b.textContent.replace(/\d+ \//, 'N /')); if (document.querySelector(s + ' .bulk').hidden) { clearInterval(t); res([...got].sort()); } }, 30); }), S);
    out.sArmed = await armThen(S, 'remove-picked', '确认去掉');
    out.sProgress = await watch;
    out.sCalls = calls;
    await page.waitForFunction(s => document.querySelector(s + ' .pager') && /共 \d+ 个/.test(document.querySelector(s + ' .pager').textContent), S);
    out.sAfter = await page.textContent(`${S} .card-head .count`);
    return out;
  },

  /* “只用过一次”超过 50 个（T45 欠的）：批量去掉分两次调接口，篇数加在一起 */
  async tags_bulk_many(page, job) {
    const out = {};
    await go(page, job, '/tags/single', '#tags-single tbody tr');
    const S = '#tags-single';
    out.rows = await page.locator(`${S} tbody tr`).count();
    const calls = [];
    page.on('request', r => { if (r.url().endsWith('/v1/admin/tags/remove')) calls.push(JSON.parse(r.postData()).tags.length); });
    await page.check(`${S} thead input`);
    out.picked = await page.textContent(`${S} .bulk b`);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => /确认去掉/.test(document.querySelector(s + ' [data-act=remove-picked]').textContent), S);
    out.armed = await page.textContent(`${S} [data-act=remove-picked]`);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => !document.querySelector(s + ' tbody tr'), S);
    out.toast = await page.locator('.toast').last().textContent();
    out.calls = calls;
    return out;
  },

  /* 大库（T49）：一千多个标签、两百多个只用过一次。全部标签的筛选、翻页、排序交给服务器；别名列；改名；体检的数字是总数 */
  async tags_big(page, job) {
    const out = {};
    const A = '#tags-all';
    await go(page, job, '/tags/all', `${A} tbody tr[data-tag]`);
    const names = () => page.locator(`${A} tbody tr[data-tag]`).evaluateAll(xs => xs.map(x => x.dataset.tag));
    const pager = () => page.evaluate(s => [...document.querySelector(s + ' .pager').childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' '), A);
    const only = async t => { await page.fill('#tags-find', t);
      await page.waitForFunction(([s, t]) => [...document.querySelectorAll(s + ' tbody tr[data-tag]')].map(x => x.dataset.tag).join('|') === t, [A, t]); };
    const n0 = await names();
    out.first = { rows: n0.length, head: n0.slice(0, 2), pager: await pager(), sortOn: await page.getAttribute(`${A} th.sortable.on`, 'data-sort'),
      heads: await page.locator(`${A} thead th`).allTextContents() };
    out.single = { count: await page.textContent('#tags-single .card-head .count'), cut: await page.locator('#tags-single [data-cut]').count(),
      rows: await page.locator('#tags-single tbody tr').count() };
    await shot(page, job, 'admin-tags-big');
    await page.$eval(A, el => el.scrollIntoView({ block: 'start' }));
    await shot(page, job, 'admin-tags-all');
    await page.$eval(`${A} .pager`, el => el.scrollIntoView({ block: 'end' }));
    await shot(page, job, 'admin-tags-pager');
    // 下一页
    await page.click(`${A} [data-act=next]`);
    await page.waitForFunction(s => /2 \/ /.test(document.querySelector(s + ' .pager').textContent), A);
    out.page2 = { head: (await names()).slice(0, 2), pager: await pager() };
    // 按名字排：回到第 1 页
    await page.click(`${A} th[data-sort=name]`);
    await page.waitForFunction(s => document.querySelector(s + ' th.sortable.on').dataset.sort === 'name' && /1 \//.test(document.querySelector(s + ' .pager').textContent), A);
    out.byName = { head: (await names()).slice(0, 2), th: await page.textContent(`${A} th.sortable.on`) };
    // 筛选：按次数排在 1000 名以后的也找得到
    await only(job.far);
    out.far = await pager();
    // 别名列：内置的别名对上正名；和标签本身认成同一个的写法不列
    await only('Kubernetes');
    out.aliasK8s = await page.textContent(`${A} tr[data-tag="Kubernetes"] td.aliases`);
    await only('PostgreSQL');
    out.aliasPg = await page.textContent(`${A} tr[data-tag="PostgreSQL"] td.aliases`);
    // 改名：输入框里先填好原来的名字；先说会改几篇，再点才改
    await only(job.rename);
    await page.click(`${A} tr[data-tag="${job.rename}"] [data-act=rename]`);
    await page.waitForSelector('.overlay .dialog');
    out.renameDialog = { title: await page.textContent('.overlay .dialog h3, .overlay .dialog .title'), value: await page.inputValue('.overlay .dialog .field input'),
      selected: await page.evaluate(() => { const i = document.querySelector('.overlay .dialog .field input'); return i.selectionEnd - i.selectionStart; }) };
    await page.click('.overlay .dialog .actions .btn.primary');                // 名字没变：不调接口
    out.same = await page.locator('.toast').last().textContent();
    await page.fill('.overlay .dialog .field input', job.renameTo);
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForFunction(() => /确认改名/.test(document.querySelector('.overlay .dialog .actions .btn.primary').textContent));
    out.renameArmed = await page.textContent('.overlay .dialog .actions .btn.primary');
    await page.click('.overlay .dialog .actions .btn.primary');
    await page.waitForSelector('.overlay', { state: 'detached' });
    await page.waitForFunction(s => /没有含/.test(document.querySelector(s + ' tbody').textContent), A);
    out.renameToast = await page.locator('.toast').last().textContent();
    await only(job.renameTo);
    out.renamed = await page.textContent(`${A} tr[data-tag="${job.renameTo}"] td.num`);
    // 重新检查：提示里是总数
    await page.click('#tags-tools [data-act=recheck]');
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => /检查完了/.test(t.textContent)));
    out.recheck = await page.evaluate(() => [...document.querySelectorAll('.toast')].map(t => t.textContent).find(t => /检查完了/.test(t)));
    // 只用过一次超过 200 个：排在 200 名以后的，用“找标签”找得到（T50）
    await tagTab(page, 'single');
    await tagFind(page, 'single', job.far);
    out.singleFar = { rows: await page.locator('#tags-single tbody tr').evaluateAll(xs => xs.map(x => x.dataset.tag)), count: await page.textContent('#tags-single .card-head .count'),
      cut: await page.locator('#tags-single [data-cut]').count(), tile: await page.textContent('#tags-tiles [data-tab=single] .n'), tab: await page.textContent('#tags-tab-single .count') };
    out.singleShare = await page.textContent('#tags-tiles [data-tab=single] .help');
    await tagTab(page, 'all');
    // 别名多于 3 个：列 3 个，后面写“等 N 个”
    await only(job.many);
    out.aliasMany = await page.textContent(`${A} tr[data-tag="${job.many}"] td.aliases`);
    const total = n => page.waitForFunction(([s, n]) => document.querySelector(s + ' .pager').textContent.startsWith(`共 ${n} 个`), [A, n]);
    const drop = async t => { const b = `${A} tr[data-tag="${t}"] [data-act=remove]`;
      await page.click(b); await page.waitForFunction(b => /确认去掉/.test(document.querySelector(b).textContent), b); await page.click(b); };
    // 去掉之后停在原来那一页
    await page.fill('#tags-find', '');
    await total(job.total);
    await page.click(`${A} th[data-sort=count]`);                              // 前面换成了按名字排，换回来
    await page.waitForFunction(s => document.querySelector(s + ' th.sortable.on').dataset.sort === 'count', A);
    await page.click(`${A} [data-act=next]`);
    await page.waitForFunction(s => /2 \/ /.test(document.querySelector(s + ' .pager').textContent), A);
    const gone = (await names())[0];
    await drop(gone);
    await total(job.total - 1);
    out.stay = { gone, pager: await pager(), still: (await names()).includes(gone) };
    // 这一页空了：退到上一页
    await page.fill('#tags-find', job.step);
    await page.waitForFunction(s => /^共 \d+ 个上一页1 \//.test(document.querySelector(s + ' .pager').textContent), A);
    out.stepFirst = await pager();
    await page.click(`${A} [data-act=next]`);
    await page.waitForFunction(s => /2 \/ 2/.test(document.querySelector(s + ' .pager').textContent), A);
    const last = await names();
    await drop(last[0]);
    await page.waitForFunction(s => !/上一页/.test(document.querySelector(s + ' .pager').textContent), A);
    out.back = { last, pager: await pager(), rows: (await names()).length };
    // “只用一次”分页（T51）：每页 100 个；全选只选这一页；去掉一个停在这一页；最后一页去空了退一页
    const S = '#tags-single';
    const sNames = () => page.locator(`${S} tbody tr`).evaluateAll(xs => xs.map(x => x.dataset.tag));
    const sPager = () => page.evaluate(s => [...document.querySelector(s + ' .pager').childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' '), S);
    const sPage = n => page.waitForFunction(([s, n]) => new RegExp(`(^|\\D)${n} / `).test(document.querySelector(s + ' .pager').textContent), [S, n]);
    await tagTab(page, 'single');
    await tagFind(page, 'single', '');
    let rows = await sNames();
    out.sp1 = { rows: rows.length, head: rows[0], pager: await sPager() };
    await page.click(`${S} [data-act=next]`);
    await sPage(2);
    rows = await sNames();
    await page.check(`${S} thead input`);
    out.sp2 = { rows: rows.length, head: rows[0], picked: await page.textContent(`${S} .bulk b`) };
    await page.click(`${S} [data-act=next]`);
    await sPage(3);
    const g = (await sNames())[0];
    out.sp3 = { head: g, bulk: await page.textContent(`${S} .bulk b`), allBox: await page.isChecked(`${S} thead input`) };      // T66：翻页之后选中的还记着
    await page.click(`${S} [data-act=unpick]`);
    await page.waitForFunction(s => document.querySelector(s + ' .bulk').hidden, S);
    const rm = `${S} tr[data-tag="${g}"] [data-act=remove]`;
    await page.click(rm);
    await page.waitForFunction(b => /确认去掉/.test(document.querySelector(b).textContent), rm);
    await page.click(rm);
    await page.waitForFunction(([s, g]) => !document.querySelector(`${s} tr[data-tag="${g}"]`), [S, g]);
    out.sp3after = { pager: await sPager(), head: (await sNames())[0] };
    // 翻到最后一页，全选去掉：这一页空了，退到上一页
    while (!(await page.isDisabled(`${S} [data-act=next]`))) {
      const cur = await sPager();
      await page.click(`${S} [data-act=next]`);
      await page.waitForFunction(([s, c]) => { const p = document.querySelector(s + ' .pager'); return p && [...p.childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' ') !== c; }, [S, cur]);
    }
    out.lastPage = { pager: await sPager(), rows: (await sNames()).length };
    await page.check(`${S} thead input`);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => /确认去掉/.test(document.querySelector(s + ' [data-act=remove-picked]').textContent), S);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(([s, c]) => { const p = document.querySelector(s + ' .pager'); return p && !p.textContent.includes(c); }, [S, out.lastPage.pager.split(' ')[1]]);
    await page.waitForFunction(s => document.querySelector(s + ' tbody tr'), S);
    out.backPage = { pager: await sPager(), head: (await sNames())[0], rows: (await sNames()).length };
    // 找标签换了词：回到第 1 页
    await tagFind(page, 'single', 'x0');
    out.findFirst = await sPager();
    return out;
  },

  /* “只用过一次”的多选和批量（T45）：按建议并入、从文档上去掉，都是就地确认 */
  async tags_bulk(page, job) {
    const out = {};
    await go(page, job, '/tags/single', '#tags-single tbody tr');
    const S = '#tags-single';
    const names = () => page.locator(`${S} tbody tr`).evaluateAll(xs => xs.map(x => x.dataset.tag));
    const picked = () => page.locator(`${S} tbody tr`).evaluateAll(xs => xs.filter(x => x.querySelector('td.pick input').checked).map(x => x.dataset.tag));
    const bulk = () => page.evaluate(s => { const b = document.querySelector(s + ' .bulk'); return b.hidden ? null : { text: b.querySelector('b').textContent, into: b.querySelector('[data-act=merge-picked]').textContent, intoOff: b.querySelector('[data-act=merge-picked]').disabled, drop: b.querySelector('[data-act=remove-picked]').textContent }; }, S);
    const box = t => `${S} tr[data-tag="${t}"] td.pick input`;
    out.rows = await names();
    out.bulk0 = await bulk();
    // 只选一个没有建议的：“按建议并入”是灰的
    await page.check(box(job.plain));
    out.plainOnly = await bulk();
    out.selClass = await page.getAttribute(`${S} tr[data-tag="${job.plain}"]`, 'class');
    await page.click(`${S} [data-act=unpick]`);
    out.afterUnpick = [await bulk(), await picked()];
    // 全选：按建议并入只管有建议的
    await page.check(`${S} thead input`);
    out.all = await bulk();
    await page.click(`${S} [data-act=merge-picked]`);
    await page.waitForFunction(s => /确认并入/.test(document.querySelector(s + ' [data-act=merge-picked]').textContent), S);
    out.intoArmed = (await bulk()).into;
    // 改了选择：已经变成“确认…”的按钮变回去
    await page.uncheck(box(job.plain));
    out.disarmed = [(await bulk()).into, await page.isChecked(`${S} thead input`)];
    await page.check(box(job.plain));
    await page.click(`${S} [data-act=merge-picked]`);
    await page.waitForFunction(s => /确认并入/.test(document.querySelector(s + ' [data-act=merge-picked]').textContent), S);
    out.dialogs = await page.locator('.overlay').count();
    await page.click(`${S} [data-act=merge-picked]`);
    await page.waitForFunction(([s, n]) => document.querySelectorAll(s + ' tbody tr').length === n, [S, out.rows.length - 2]);
    out.toast = await page.locator('.toast').last().textContent();
    out.afterInto = [await names(), await picked(), await bulk()];
    // 剩下的从文档上去掉
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => /确认去掉/.test(document.querySelector(s + ' [data-act=remove-picked]').textContent), S);
    out.dropArmed = [(await bulk()).drop, await page.getAttribute(`${S} [data-act=remove-picked]`, 'class')];
    await shot(page, job, 'admin-tags-bulk', true);
    await page.click(`${S} [data-act=remove-picked]`);
    await page.waitForFunction(s => !document.querySelector(s + ' tbody tr'), S);
    out.end = await page.textContent(S);
    return out;
  },

  /* 分类页：建议队列的采纳（连同那几篇一起归类）和忽略 */
  async cats(page, job) {
    const out = {};
    await go(page, job, '/cats', '#cat-suggestions .sugg');
    out.suggestions = await page.locator('#cat-suggestions .sugg').evaluateAll(xs => xs.map(x => x.textContent));
    await shot(page, job, 'admin-cats-suggest', true);
    await page.locator(`#cat-suggestions .sugg[data-name="${job.ignore}"] [data-act=ignore]`).click();
    await page.waitForFunction(n => !document.querySelector(`#cat-suggestions .sugg[data-name="${n}"]`), job.ignore);
    await page.locator(`#cat-suggestions .sugg[data-name="${job.adopt}"] [data-act=adopt]`).click();
    await page.waitForFunction(n => !document.querySelector(`#cat-suggestions .sugg[data-name="${n}"]`), job.adopt);
    out.lastRow = await page.evaluate(() => { const tr = [...document.querySelectorAll('.page .table tbody tr')].filter(r => r.querySelector('input.input')).pop(); return [tr.querySelector('input.input').value, tr.querySelector('textarea').value]; });
    await page.click('.page .card .btn.primary');
    await page.waitForFunction(n => state.me.categories.some(c => c.name === n), job.adopt);
    await page.waitForTimeout(600);
    return out;
  },

  /* 新令牌只显示一次：点遮罩和按 Esc 不关 */
  async token_once(page, job) {
    const out = {};
    await go(page, job, '/tokens', '.page form');
    await page.fill('.page form input.input', job.name);
    await page.click('.page form button[type=submit]');
    await page.waitForSelector('.dialog.token-once .secret');
    out.token = await page.textContent('.dialog.token-once .secret');
    await page.keyboard.press('Escape');
    await page.mouse.click(5, 5);
    out.stillOpen = await page.locator('.dialog.token-once').count();
    out.buttons = await page.locator('.dialog.token-once .actions .btn').allTextContents();
    await shot(page, job, 'admin-token-once');
    await page.click('.dialog.token-once .actions .btn.primary');
    await page.waitForFunction(() => document.querySelector('.dialog.token-once .actions .btn.primary').textContent === '已复制');
    out.afterCopy = await page.locator('.dialog.token-once').count();
    out.clip = await page.evaluate(() => navigator.clipboard.readText());
    await page.click('.dialog.token-once .actions .btn:first-child');
    await page.waitForSelector('.overlay', { state: 'detached' });
    return out;
  },

  /* 边界状态：窗口太窄、没有管理权限 */
  async edges(page, job) {
    await page.goto(job.base + '/#/admin');
    await page.waitForSelector('.narrow .empty');
    await shot(page, job, 'admin-edge-' + job.tag);
    return { text: await page.textContent('.narrow .empty'), side: await page.locator('.side').count(), overflow: await noOverflow(page) };
  },
};

main(CASES).catch(e => { console.error(e); process.exit(1); });
