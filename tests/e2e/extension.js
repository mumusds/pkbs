/* 扩展的四种动作，在真的 Chromium 里走一遍：弹窗、右键菜单的处理函数（handleMenu）、设置页、保险箱页。
   用法：node extension.js <任务.json> <结果.json>
   任务：{ext, hub, token, case, url, html, setup?, routes?: {<网址>: {type, b64, blocked?}}, ...}。
   ext 是扩展目录的一份副本，清单里多了主机权限（自动化里没有“用户点了图标”这一下）。
   右键菜单点不到，所以直接在后台脚本里调用 handleMenu(id, info, tab)。 */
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
  const out = { pageErrors: [] };
  const watch = p => { p.on('pageerror', e => out.pageErrors.push(String(e))); return p; };
  try {
    if (job.url) await context.route(job.url, route => route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: job.html }));
    for (const [u, r] of Object.entries(job.routes || {})) {
      // blocked：模拟“跨域且不允许读取”。<img> 照常显示，脚本里的 fetch 拿不到（Playwright 的 fulfill 会自动补上允许跨域的头，所以直接掐掉）
      await context.route(u, route => (r.blocked && route.request().resourceType() !== 'image') ? route.abort('failed')
        : route.fulfill({ status: 200, contentType: r.type, body: Buffer.from(r.b64, 'base64') }));
    }
    let [worker] = context.serviceWorkers();
    if (!worker) worker = await context.waitForEvent('serviceworker', { timeout: 15000 });
    const base = `chrome-extension://${new URL(worker.url()).host}`;
    const optionsOpen = () => context.pages().filter(p => p.url().startsWith(base + '/options.html')).length;
    await new Promise(r => setTimeout(r, 800));                 // 安装时扩展自己会开一次设置页，等它开完再数
    const helper = watch(await context.newPage());
    await helper.goto(base + '/options.html');
    if (job.case !== 'not_configured_opens_options' && job.case !== 'options_save_and_test')
      await helper.evaluate(cfg => chrome.storage.local.set(cfg), { url: job.hub, token: job.token, ...(job.storage || {}) });

    let target = null, tabId = null;
    if (job.url) {
      target = await context.newPage();
      await target.goto(job.url, { waitUntil: 'load' });
      if (job.setup) await target.evaluate(job.setup);
      tabId = await helper.evaluate(async url => (await chrome.tabs.query({})).find(t => t.url === url).id, job.url);
    }
    const menu = (id, info) => worker.evaluate(async ([id, info, tabId]) => handleMenu(id, info, await chrome.tabs.get(tabId)), [id, info || {}, tabId]);
    const badgeNow = () => worker.evaluate(async tabId => ({ text: await chrome.action.getBadgeText({ tabId }), title: await chrome.action.getTitle({ tabId }) }), tabId);
    const openPopup = async () => {
      const p = watch(await context.newPage());
      await p.goto(`${base}/popup.html?tab=${tabId}`);
      return p;
    };
    const text = (p, sel) => p.evaluate(s => { const n = document.querySelector(s); return n && !n.hidden ? n.textContent : ''; }, sel);

    if (job.case === 'not_configured_opens_options') {
      for (const p of context.pages()) if (p.url().startsWith(base + '/options.html')) await (p === helper ? p.goto(base + '/vault.html') : p.close());
      const before = optionsOpen();                     // 设置页已经开着时浏览器只会把它调到前面，所以先都关掉
      out.menu = await menu('kb-page');
      await new Promise(r => setTimeout(r, 800));
      out.opened = optionsOpen() - before;
      out.badge = await badgeNow();
      const popup = await openPopup();
      await popup.waitForSelector('#notice:not([hidden])');
      out.notice = await text(popup, '#notice');
      out.formHidden = await popup.evaluate(() => document.getElementById('form').hidden);

    } else if (job.case === 'options_save_and_test') {
      await helper.fill('#url', job.hub + '/');
      await helper.fill('#token', job.token);
      await helper.click('button[type=submit]');
      await helper.waitForSelector('#msg:not([hidden])');
      out.msg = await text(helper, '#msg');
      out.describeDefault = await helper.evaluate(() => document.getElementById('describe').checked);
      await helper.click('#describe');
      out.stored = await helper.evaluate(() => chrome.storage.local.get(['url', 'token', 'describe']));
      await helper.fill('#url', 'ftp://nope');
      await helper.evaluate(() => { document.getElementById('url').type = 'text'; });
      await helper.click('button[type=submit]');
      await helper.waitForFunction(() => document.getElementById('msg').textContent.includes('不合法'));
      out.bad = await text(helper, '#msg');
      /* 0.3.8：等结果时代理临时回 502 不算失败；别的错照旧抛出 */
      out.soft = await helper.evaluate(async () => {
        const real = KB.api; let n = 0;
        KB.api = async () => { if (n++ < 2) { const e = new Error('请求失败（502）'); e.status = 502; throw e; } return { done: true, tasks: [{ results: [{ status: 'archived' }] }] }; };
        try { return [(await KB.waitJob({}, 'x', 10)).status, n]; } finally { KB.api = real; }
      });
      out.hard = await helper.evaluate(async () => {
        const real = KB.api;
        KB.api = async () => { const e = new Error('没有这个任务'); e.status = 404; throw e; };
        try { await KB.waitJob({}, 'x', 10); return ''; } catch (e) { return e.message; } finally { KB.api = real; }
      });

    } else if (job.case === 'menu') {                 // 右键菜单的一项：job.menu 是编号，job.info 是浏览器给的点击信息
      out.menu = await menu(job.menu, job.info);
      out.badge = await badgeNow();
      out.leftover = await target.evaluate(() => document.querySelectorAll('[data-kb-code-id]').length);
      const popup = await openPopup();
      await popup.waitForSelector('#form:not([hidden])');
      out.last = await text(popup, '#last');

    } else if (job.case === 'stale_badge') {         // “处理中”没人管了（0.3.5）：后台脚本醒来时、打开弹窗时都会收拾
      await worker.evaluate(async tabId => {
        await chrome.action.setBadgeText({ text: '…', tabId });
        await chrome.storage.session.set({ last: { tabId, level: 'work', text: '正在处理…', at: Date.now() - 60000, until: Date.now() + 600000 } });
      }, tabId);
      out.before = await badgeNow();
      await worker.evaluate(() => sweepStale());
      out.swept = await badgeNow();
      out.sweptLast = await worker.evaluate(async () => (await chrome.storage.session.get('last')).last.level);
      await worker.evaluate(async tabId => {                 // 刚开始的“处理中”不动
        await chrome.action.setBadgeText({ text: '…', tabId });
        await chrome.storage.session.set({ last: { tabId, level: 'work', text: '正在处理…', at: Date.now() - 2000, until: Date.now() + 600000 } });
        await sweepStale();
      }, tabId);
      out.fresh = await badgeNow();
      await worker.evaluate(async tabId => chrome.storage.session.set({ last: { tabId, level: 'work', text: '正在处理…', at: Date.now() - 300000, until: Date.now() + 600000 } }), tabId);
      const popup = await openPopup();
      await popup.waitForSelector('#form:not([hidden])');
      out.last = await text(popup, '#last');
      out.popupBadge = await badgeNow();

    } else if (job.case === 'save_as_link') {
      const popup = await openPopup();
      await popup.waitForSelector('#form:not([hidden])');
      out.modeBefore = await popup.evaluate(() => document.getElementById('modeArticle').getAttribute('aria-pressed'));
      await popup.click('#modeLink');
      out.button = await text(popup, '#save');
      out.hint = await text(popup, '#modeHint');
      out.title = await popup.inputValue('#titleInput');
      out.articleFieldsHidden = await popup.evaluate(() => document.getElementById('articleFields').hidden && document.getElementById('articleOptions').hidden);
      await popup.fill('#titleInput', job.title);
      await popup.fill('#topic', job.topic);
      out.tagFieldShown = await popup.evaluate(() => !document.getElementById('linkFields').hidden && document.getElementById('linkTags').offsetWidth > 0);
      if (job.tags) await popup.fill('#linkTags', job.tags);
      await popup.fill('#note', job.note);
      await popup.keyboard.press('Control+Enter');
      await popup.waitForSelector('#result b');
      out.first = await text(popup, '#result');
      await popup.waitForFunction(() => /简介：|没有写出来/.test(document.getElementById('result').textContent), null, { timeout: 60000 });
      out.result = await text(popup, '#result');
      out.mode = (await helper.evaluate(() => chrome.storage.local.get('mode'))).mode;
      const again = await openPopup();                 // 再存一次：记住了“网址”，提示已经收藏过
      await again.waitForSelector('#form:not([hidden])');
      out.rememberedButton = await text(again, '#save');
      await again.fill('#topic', job.topic);
      await again.click('#save');
      await again.waitForSelector('#result b');
      out.second = await text(again, '#result');
      out.menuFirst = await menu('kb-page-link');      // 右键存的进“未分组”：那一组里还没有
      out.menuAgain = await menu('kb-page-link');

    } else if (job.case === 'popup_article') {          // 弹窗存文章：选中内容的预览、待看、让中心机抓取收在“更多”里
      const popup = await openPopup();
      await popup.waitForSelector('#form:not([hidden])');
      out.selection = await popup.evaluate(() => ({ shown: !document.getElementById('selRow').hidden, checked: document.getElementById('selOnly').checked,
        info: document.getElementById('selInfo').textContent, quote: document.getElementById('selQuote').textContent }));
      out.button = await text(popup, '#save');
      out.moreOpen = await popup.evaluate(() => document.getElementById('more').open);
      if (job.uncheck) { await popup.click('#selOnly'); out.buttonAfter = await text(popup, '#save'); }
      if (job.later) await popup.check('#later');
      await popup.click('#save');
      await popup.waitForSelector('#result b', { timeout: 60000 });
      out.result = await text(popup, '#result');
      out.actions = await popup.evaluate(() => [...document.querySelectorAll('#result .actions .btn')].map(b => b.textContent));

    } else if (job.case === 'readonly_token') {
      const popup = await openPopup();
      await popup.waitForFunction(() => !document.getElementById('notice').hidden);
      out.notice = await text(popup, '#notice');
      out.disabled = await popup.evaluate(() => document.getElementById('save').disabled);
      await popup.click('#modeLink');
      out.disabledInLinkMode = await popup.evaluate(() => document.getElementById('save').disabled);
      out.menu = await menu('kb-page');

    } else if (job.case === 'vault_from_extension') {
      const v = watch(await context.newPage());
      await v.goto(base + '/vault.html');
      await v.waitForSelector('#create:not([hidden])');
      await v.fill('#newpw', job.password); await v.fill('#newpw2', job.password);
      await v.click('#create button[type=submit]');
      await v.waitForSelector('#codeBox:not([hidden])', { timeout: 60000 });
      out.groups = await v.evaluate(() => [...document.querySelectorAll('#codeText span')].map(s => s.textContent));
      out.codeButtons = await v.evaluate(() => [...document.querySelectorAll('#codeBox button')].map(b => b.textContent));
      await v.keyboard.press('Escape');
      out.codeStillShown = await v.evaluate(() => !document.getElementById('codeBox').hidden);
      await v.click('#codeDone');
      await v.waitForSelector('#main:not([hidden])');
      await v.fill('#label', job.label); await v.fill('#text', job.secret);
      await v.click('#add button[type=submit]');
      await v.waitForSelector('.vitem');
      await v.click('#lock');
      await v.waitForSelector('#unlock:not([hidden])');
      await v.fill('#pw', 'wrong-password'); await v.click('#unlock button[type=submit]');
      await v.waitForSelector('#msg:not([hidden])', { timeout: 60000 });
      out.wrong = await text(v, '#msg');
      await v.fill('#pw', job.password); await v.click('#unlock button[type=submit]');
      await v.waitForSelector('#lock:not([hidden])', { timeout: 60000 });
      out.warnNormally = await v.evaluate(() => !document.getElementById('pubkeyWarn').hidden);
      await v.click('.vhead');
      await v.waitForSelector('.vbody textarea');
      out.read = await v.inputValue('.vbody textarea');
      // 用恢复码重设主密码，再用新密码解锁
      await v.click('#lock');
      await v.click('#forgot');
      await v.fill('#code', out.groups.join('-')); await v.fill('#rpw', job.password2); await v.fill('#rpw2', job.password2);
      await v.click('#recover button[type=submit]');
      await v.waitForSelector('#codeBox:not([hidden])', { timeout: 60000 });
      out.newGroups = await v.evaluate(() => [...document.querySelectorAll('#codeText span')].map(s => s.textContent));
      await v.click('#codeDone');
      await v.click('#lock');
      // 中心机上的公钥被换掉：解锁后出现一条关不掉的警告。swap 选换哪一处：记录里的，或存入用的顶层 pubkey（T60）
      let swap = 'record';
      const fake = Buffer.alloc(32, 7).toString('base64');
      await context.route(u => u.href.startsWith(job.hub + '/v1/vault') && u.search.includes('keys=1'), async route => {
        const res = await route.fetch();
        const data = await res.json();
        if (swap === 'record' && data.record) data.record.pubkey = fake;
        if (swap === 'top') data.pubkey = fake;
        await route.fulfill({ response: res, json: data });
      });
      await v.reload();
      await v.waitForSelector('#unlock:not([hidden])');
      out.warnWhileLocked = await v.evaluate(() => !document.getElementById('pubkeyWarn').hidden);
      await v.fill('#pw', job.password2); await v.click('#unlock button[type=submit]');
      await v.waitForSelector('#lock:not([hidden])', { timeout: 60000 });
      out.warn = await text(v, '#pubkeyWarn');
      out.warnHasClose = await v.evaluate(() => !!document.querySelector('#pubkeyWarn button, #pubkeyWarn a'));
      await v.keyboard.press('Escape');
      out.warnAfterEsc = await v.evaluate(() => !document.getElementById('pubkeyWarn').hidden);
      // 只换顶层的 pubkey、记录里给真的（T60）：没解锁时不让存，一个 POST 都不发；解锁后也有警告
      await v.click('#lock');
      swap = 'top';
      await v.reload();
      await v.waitForSelector('#unlock:not([hidden])');
      out.topAddState = await text(v, '#addState');
      let posts = 0;
      v.on('request', r => { if (r.method() === 'POST' && r.url().includes('/v1/vault/items')) posts++; });
      await v.fill('#label', '换了之后'); await v.fill('#text', 'nope');
      await v.click('#add button[type=submit]');
      await v.waitForSelector('#msg:not([hidden])');
      out.topAddMsg = await text(v, '#msg');
      out.topPosts = posts;
      await v.fill('#pw', job.password2); await v.click('#unlock button[type=submit]');
      await v.waitForSelector('#lock:not([hidden])', { timeout: 60000 });
      out.topWarn = await v.evaluate(() => !document.getElementById('pubkeyWarn').hidden);
    } else if (job.case === 'vault_pin') {
      /* T60：保险箱是别处建的，这台设备还没记过公钥。第一次没解锁存入时记下；之后中心机换了公钥，没解锁就不让存 */
      const v = watch(await context.newPage());
      let swap = false, posts = 0;
      await context.route(u => u.href.startsWith(job.hub + '/v1/vault') && u.search.includes('keys=1'), async route => {
        const res = await route.fetch();
        const data = await res.json();
        if (swap) data.pubkey = Buffer.alloc(32, 9).toString('base64');
        await route.fulfill({ response: res, json: data });
      });
      v.on('request', r => { if (r.method() === 'POST' && r.url().includes('/v1/vault/items')) posts++; });
      const pins = () => v.evaluate(async () => (await chrome.storage.local.get('vaultPins')).vaultPins || null);
      await v.goto(base + '/vault.html');
      await v.waitForSelector('#unlock:not([hidden])');
      out.pinBefore = await pins();
      out.stateBefore = await text(v, '#addState');
      await v.fill('#label', '第一条'); await v.fill('#text', 'one');
      await v.click('#add button[type=submit]');
      await v.waitForSelector('.vitem');
      out.okMsg = await text(v, '#msg');
      out.pinAfter = await pins();
      swap = true;
      await v.reload();
      await v.waitForSelector('#unlock:not([hidden])');
      out.stateSwapped = await text(v, '#addState');
      await v.fill('#label', '第二条'); await v.fill('#text', 'two');
      await v.click('#add button[type=submit]');
      await v.waitForSelector('#msg:not([hidden])');
      out.refused = await text(v, '#msg');
      out.posts = posts;
      out.pinEnd = await pins();
    } else if (job.case === 'open_input_window') {
      /* E8：快捷键点不到，直接调后台脚本里的 handleCommand */
      const minis = () => context.pages().filter(p => p.url().startsWith(job.hub + '/?mini=1'));
      const cmd = name => worker.evaluate(async ([name, tabId]) => handleCommand(name, tabId == null ? undefined : await chrome.tabs.get(tabId)), [name, tabId]);
      const waitMini = async () => { for (let i = 0; i < 50 && !minis().length; i++) await new Promise(r => setTimeout(r, 100)); return minis()[0]; };
      out.commands = await helper.evaluate(async () => (await chrome.commands.getAll()).map(c => c.name).sort());
      out.keyRows = await helper.evaluate(() => [...document.querySelectorAll('#keyRows tr')].map(tr => [tr.dataset.cmd, tr.lastChild.textContent]));
      out.first = await cmd('open-input');
      const mini = watch(await waitMini());
      out.url = mini.url();
      out.win = await worker.evaluate(async id => { const w = await chrome.windows.get(id); return { type: w.type, width: w.width, height: w.height }; }, out.first.id);
      out.second = await cmd('open-input');
      await new Promise(r => setTimeout(r, 300));
      out.countAfterSecond = minis().length;
      // 小窗口用的是网页自己的登录：没登录时照常弹登录框；登录后是不带标志的主页
      await mini.waitForSelector('.sbox');
      out.isMini = await mini.evaluate(() => document.documentElement.classList.contains('mini') && state.mini);
      out.logo = await mini.locator('.logo').count();
      await mini.evaluate(() => loginDialog());
      await mini.fill('input[aria-label="访问令牌"]', job.token);
      await mini.click('.login-card button[type=submit]');
      await mini.waitForSelector('.overlay.login', { state: 'detached' });
      await mini.waitForSelector('.mini-hint');
      out.hint = await mini.textContent('.mini-hint');
      out.urlAfterLogin = mini.url();
      // 弹窗头部的按钮走的是同一条路：还是这个窗口
      const popup = await openPopup();
      await popup.waitForSelector('#input:not([hidden])');
      const closed = popup.waitForEvent('close').catch(() => null);
      await popup.click('#input');
      await closed;
      await new Promise(r => setTimeout(r, 300));
      out.countAfterPopup = minis().length;
      // 输入框是空的时候按 Esc：关窗口
      await mini.bringToFront();
      await mini.focus('.sbox textarea');
      const gone = mini.waitForEvent('close', { timeout: 4000 }).then(() => true, () => false);
      await mini.keyboard.press('Escape').catch(() => null);      // 窗口随这一下关掉时，按键的应答回不来
      out.closedByEsc = await gone;
      if (!out.closedByEsc) await mini.close();
      // 关掉之后再按：重新开一个
      out.third = await cmd('open-input');
      await waitMini();
      out.countAfterReopen = minis().length;
      // 另一个快捷键：直接保存选中的内容
      out.saveSelection = await cmd('save-selection');
    } else if (job.case === 'store_shots') {
      // T71：上架用的三张图（1280×800），顺便数一下图标：不用 innerHTML 之后每个图标里照旧有东西
      const size = { width: 1280, height: 800 };
      const icons = p => p.evaluate(() => ({
        svgs: [...document.querySelectorAll('svg.i')].map(s => s.childNodes.length),
        logo: [...document.querySelectorAll('svg.logo-s')].map(s => [...s.childNodes].map(n => n.nodeName + ':' + n.namespaceURI.split('/').pop())),
        left: document.querySelectorAll('[data-icon], [data-mark]').length,
        box: (() => { const s = document.querySelector('svg.i'); if (!s) return null; const r = s.firstElementChild.getBoundingClientRect(); return r.width > 0 && r.height > 0; })(),
      }));
      const shot = async (p, name) => { await p.setViewportSize(size); await new Promise(r => setTimeout(r, 300)); await p.screenshot({ path: path.join(job.shots, name + '.png') }); };
      // 设置页：填好、测通
      await helper.setViewportSize(size);
      await helper.reload();
      await helper.fill('#url', job.hub); await helper.fill('#token', job.token);
      await helper.click('button[type=submit]');
      await helper.waitForSelector('#msg:not([hidden])');
      out.optionsMsg = await text(helper, '#msg');
      out.options = await icons(helper);
      await helper.evaluate(shown => { document.getElementById('url').value = shown; document.getElementById('token').value = 'x'.repeat(32); }, job.shownHub);
      await shot(helper, 'options');
      // 弹窗：真实的弹窗是个小窗口，这里把它放在页面中间
      const popup = await openPopup();
      await popup.waitForSelector('#form:not([hidden])');
      await popup.fill('#note', job.note);
      out.popup = await icons(popup);
      out.popupTitle = await text(popup, '#title');
      await popup.addStyleTag({ content: 'html{height:100%;display:grid;place-items:center;background:var(--bg-sunken,#eceef1)}body{box-shadow:0 12px 40px rgba(0,0,0,.18);border-radius:12px;overflow:hidden}' });
      await shot(popup, 'popup');
      // 保险箱：建一个、存两条
      const v = watch(await context.newPage());
      await v.setViewportSize(size);
      await v.goto(base + '/vault.html');
      await v.waitForSelector('#create:not([hidden])');
      await v.fill('#newpw', job.password); await v.fill('#newpw2', job.password);
      await v.click('#create button[type=submit]');
      await v.waitForSelector('#codeBox:not([hidden])', { timeout: 60000 });
      await v.click('#codeDone');
      await v.waitForSelector('#main:not([hidden])');
      let n = 0;
      for (const [label, secret] of job.items) {
        await v.fill('#label', label); await v.fill('#text', secret);
        await v.click('#add button[type=submit]');
        await v.waitForFunction(n => document.querySelectorAll('.vitem').length === n, ++n);
      }
      out.vault = await icons(v);
      out.vaultItems = await v.evaluate(() => [...document.querySelectorAll('.vitem b')].map(b => b.textContent));
      await shot(v, 'vault');
    } else throw new Error('不认识的用例 ' + job.case);
  } catch (e) {
    out.error = String(e && e.stack || e);
  }
  await context.close();
  fs.rmSync(profile, { recursive: true, force: true });
  fs.writeFileSync(process.argv[3], JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
