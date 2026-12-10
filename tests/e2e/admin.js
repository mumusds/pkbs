/* 后台的浏览器测试（T13c）。用法：node admin.js <任务.json> <结果.json>，任务和结果的格式同 home.js。 */
'use strict';
const { main, shot, noOverflow } = require('./home.js');

const go = async (page, job, hash, sel) => {
  await page.goto(job.base + '/#/admin' + hash);
  await page.waitForSelector(sel);
};

const CASES = {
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
    for (const [hash, sel, name] of [['/pending', '.split .table tr.click', 'pending'], ['/items', '.split .table tr.click', 'items'], ['/tags', '#tags-all tbody tr', 'tags'],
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
    await page.waitForSelector('.toast');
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
    await page.fill('#tags-all input[type=search]', job.manual);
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
      await page.fill('#tags-all input[type=search]', job.remove);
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
    await page.fill('#tags-all input[type=search]', job.manualTo);
    await page.locator(`#tags-all tr[data-tag="${job.manualTo}"] [data-act=docs]`).click();
    await page.waitForSelector('.toolbar input[type=search], .page input[type=search]');
    out.jump = { hash: await page.evaluate(() => decodeURIComponent(location.hash)), filter: await page.inputValue('.page input[type=search]') };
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
    await page.click(`${D} [data-act=recheck]`);
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('检查完了')));
    out.recheck = await page.locator('.toast', { hasText: '检查完了' }).last().textContent();
    return out;
  },

  /* “只用过一次”超过 50 个（T45 欠的）：批量去掉分两次调接口，篇数加在一起 */
  async tags_bulk_many(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-single tbody tr');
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
    await go(page, job, '/tags', `${A} tbody tr[data-tag]`);
    const names = () => page.locator(`${A} tbody tr[data-tag]`).evaluateAll(xs => xs.map(x => x.dataset.tag));
    const pager = () => page.evaluate(s => [...document.querySelector(s + ' .pager').childNodes].map(n => n.textContent.trim()).filter(Boolean).join(' '), A);
    const only = async t => { await page.fill(`${A} input[type=search]`, t);
      await page.waitForFunction(([s, t]) => [...document.querySelectorAll(s + ' tbody tr[data-tag]')].map(x => x.dataset.tag).join('|') === t, [A, t]); };
    const n0 = await names();
    out.first = { rows: n0.length, head: n0.slice(0, 2), pager: await pager(), sortOn: await page.getAttribute(`${A} th.sortable.on`, 'data-sort'),
      heads: await page.locator(`${A} thead th`).allTextContents() };
    out.single = { count: await page.textContent('#tags-single .card-head .count'), cut: await page.textContent('#tags-single [data-cut]'),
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
    await page.waitForFunction(s => /没有这个标签/.test(document.querySelector(s + ' tbody').textContent), A);
    out.renameToast = await page.locator('.toast').last().textContent();
    await only(job.renameTo);
    out.renamed = await page.textContent(`${A} tr[data-tag="${job.renameTo}"] td.num`);
    // 重新检查：提示里是总数
    await page.click('#tags-dupes [data-act=recheck]');
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => /检查完了/.test(t.textContent)));
    out.recheck = await page.evaluate(() => [...document.querySelectorAll('.toast')].map(t => t.textContent).find(t => /检查完了/.test(t)));
    // 别名多于 3 个：列 3 个，后面写“等 N 个”
    await only(job.many);
    out.aliasMany = await page.textContent(`${A} tr[data-tag="${job.many}"] td.aliases`);
    const total = n => page.waitForFunction(([s, n]) => document.querySelector(s + ' .pager').textContent.startsWith(`共 ${n} 个`), [A, n]);
    const drop = async t => { const b = `${A} tr[data-tag="${t}"] [data-act=remove]`;
      await page.click(b); await page.waitForFunction(b => /确认去掉/.test(document.querySelector(b).textContent), b); await page.click(b); };
    // 去掉之后停在原来那一页
    await page.fill(`${A} input[type=search]`, '');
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
    await page.fill(`${A} input[type=search]`, job.step);
    await page.waitForFunction(s => /^共 \d+ 个上一页1 \//.test(document.querySelector(s + ' .pager').textContent), A);
    out.stepFirst = await pager();
    await page.click(`${A} [data-act=next]`);
    await page.waitForFunction(s => /2 \/ 2/.test(document.querySelector(s + ' .pager').textContent), A);
    const last = await names();
    await drop(last[0]);
    await page.waitForFunction(s => !/上一页/.test(document.querySelector(s + ' .pager').textContent), A);
    out.back = { last, pager: await pager(), rows: (await names()).length };
    return out;
  },

  /* “只用过一次”的多选和批量（T45）：按建议并入、从文档上去掉，都是就地确认 */
  async tags_bulk(page, job) {
    const out = {};
    await go(page, job, '/tags', '#tags-single tbody tr');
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
