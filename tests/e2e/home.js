/* 主页的浏览器测试。用法：node home.js <任务.json> <结果.json>
   任务：{base, token, id, case}。每个 case 是一个函数，返回给 Python 那边核对的结果。 */
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const OUT = path.join(__dirname, '_out');
fs.mkdirSync(OUT, { recursive: true });
/* 给人看的截图：放在 tests/e2e/_out/ 下，名字里带上亮暗和宽度 */
async function shot(page, job, name, full) {
  await page.waitForTimeout(250);          // 等进入动画放完
  await page.screenshot({ path: path.join(OUT, `${name}-${job.scheme || 'light'}-${(job.viewport || { width: 1280 }).width}.png`), fullPage: !!full });
}
/* 页面没有横向滚动：整页的内容宽度不超过窗口 */
const noOverflow = page => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);

async function login(page, job) {
  await page.goto(job.base + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('.sbox');
  await page.evaluate(() => loginDialog());           // 没登录时页面在第一次要权限的操作上弹这个框；这里直接叫出来
  await page.fill('input[aria-label="访问令牌"]', job.token);
  await page.click('.login-card button[type=submit]');
  await page.waitForSelector('.overlay.login', { state: 'detached' });
  await page.waitForFunction(() => state.me && state.me.scope);
}

const CASES = {
  /* T77：恢复码只显示一次——按 Esc、点空白处、换页面都不关；勾了“记下了”才能关 */
  async t77_recovery(page, job) {
    const out = {};
    await page.evaluate(() => { window.__cv = createVault().then(v => { window.__cvDone = v; }); });
    await page.fill('input[aria-label="主密码"]', job.password);
    await page.fill('input[aria-label="再输一遍"]', job.password);
    await page.click('.dialog button:has-text("建立")');
    await page.waitForSelector('.dialog pre.secret', { timeout: 90000 });
    out.code = await page.textContent('.dialog pre.secret');
    out.disabled = await page.isDisabled('.dialog .actions button');
    await page.keyboard.press('Escape');
    await page.mouse.click(4, 4);
    await page.evaluate(() => { location.hash = '#/nowhere'; });
    await page.waitForTimeout(300);
    await page.evaluate(() => route());
    out.still = await page.locator('.dialog pre.secret').count();
    await shot(page, job, 't77-recovery');
    await page.check('.dialog label.check input');
    out.enabled = !await page.isDisabled('.dialog .actions button');
    await page.click('.dialog .actions button');
    await page.waitForSelector('.dialog pre.secret', { state: 'detached' });
    await page.waitForFunction(() => window.__cvDone === true);
    out.done = true;
    return out;
  },
  /* T77：登录过期时只弹登录框，页面不动；登录好了内容还在 */
  async t77_expired(page, job) {
    const out = {};
    const text = '第一行备忘\n第二行，还没存';
    await page.fill('.sbox textarea', text);
    out.unsaved = await page.evaluate(() => [...state.unsaved].some(f => f()));
    await page.evaluate(id => editDrawer(id, () => {}), job.id);
    await page.waitForSelector('.drawer input');
    await page.fill('.drawer input >> nth=0', '改过的标题 还没保存');
    await page.context().clearCookies();
    out.code = await page.evaluate(() => api('GET', '/v1/status').then(() => 0, e => e.status));
    await page.waitForSelector('.overlay.login');
    out.title = await page.textContent('.overlay.login h3');
    out.hint = await page.textContent('.overlay.login p');
    out.textarea = await page.inputValue('.sbox textarea');
    out.drawer = await page.inputValue('.drawer input >> nth=0');
    await shot(page, job, 't77-expired');
    await page.fill('input[aria-label="访问令牌"]', job.token);
    await page.click('.login-card button[type=submit]');
    await page.waitForSelector('.overlay.login', { state: 'detached' });
    await page.waitForSelector('.toast');
    out.toast = await page.textContent('.toast');
    out.textareaAfter = await page.inputValue('.sbox textarea');
    out.drawerAfter = await page.inputValue('.drawer input >> nth=0');
    out.ok = await page.evaluate(() => api('GET', '/v1/status').then(() => true, () => false));
    return out;
  },
  /* T58（08 F2）：网页里解锁保险箱后，5 分钟不用才锁上；每用一次重新计时。用 Playwright 的假时钟快进 */
  async vault_idle(page, job) {
    const out = {};
    await page.reload(); await page.waitForSelector('.quick button');      // 库里有文档时才有快捷入口
    await page.click('.quick button[data-cmd="加密"]');
    await page.waitForSelector('.vrow');
    await page.clock.install();                   // 列表出来之后再换时钟：解锁的计时在这之后才开始
    const unlocked = () => page.evaluate(() => !!vaultKeys);
    const view = async () => {
      await page.click('.vrow button:has-text("查看")');
      const asked = await page.waitForSelector('input[aria-label="主密码"], pre.secret', { timeout: 60000 });
      const prompted = await asked.evaluate(e => e.tagName === 'INPUT');
      if (prompted) {
        await page.fill('input[aria-label="主密码"]', job.password);
        await page.click('.dialog button:has-text("解锁")');
        await page.waitForSelector('pre.secret', { timeout: 60000 });
      }
      const text = await page.textContent('pre.secret');
      await page.click('.dialog button:has-text("关闭")');
      await page.waitForSelector('pre.secret', { state: 'detached' });
      return { prompted, text };
    };
    out.first = await view();                     // 输主密码解锁
    await page.clock.fastForward('04:00');
    out.after4 = await unlocked();
    out.second = await view();                    // 第 4 分钟又用了一次：不用再输
    await page.clock.fastForward('03:00');        // 离解锁 7 分钟，离上次用 3 分钟
    out.after7 = await unlocked();
    await page.clock.fastForward('02:30');        // 离上次用 5 分半
    out.afterIdle = await unlocked();
    /* T98：电脑睡了一觉，定时器没走、墙上的时间过了：再用时要重新问主密码；回到前台时也锁上 */
    out.third = await view();
    await page.evaluate(() => { vaultUntil = Date.now() - 1; });
    out.slept = await view();
    await page.evaluate(() => { vaultUntil = Date.now() - 1; document.dispatchEvent(new Event('visibilitychange')); });
    out.woke = await unlocked();
    return out;
  },
  /* T98：正文的几种写法直接交给 md() 画 */
  async md_shapes(page, job) {
    return { html: await page.evaluate(texts => Object.fromEntries(Object.entries(texts).map(([k, t]) => [k, md(t, null).innerHTML])), job.texts) };
  },
  /* T99：命令菜单开着时读屏跟着选中项；手机上首页的留白收起来 */
  async menu_a11y(page, job) {
    const ta = '.sbox textarea';
    const snap = () => page.evaluate(() => {
      const t = document.querySelector('.sbox textarea'), sel = document.querySelector('.slash .opt.sel');
      return { active: t.getAttribute('aria-activedescendant'), sel: sel ? sel.id : null, open: document.querySelector('.stage').classList.contains('menu-open'), auto: t.getAttribute('aria-autocomplete') };
    });
    await page.click(ta); await page.keyboard.type('/');
    await page.waitForSelector('.slash:not([hidden]) .opt.sel');
    const first = await snap();
    await page.keyboard.press('ArrowDown');
    await page.waitForFunction(id => document.querySelector('.sbox textarea').getAttribute('aria-activedescendant') !== id, first.active);
    const second = await snap();
    await page.keyboard.press('Escape');
    await page.waitForSelector('.slash', { state: 'hidden' });
    return { first, second, closed: await snap(), quick: await page.locator('.quick button').allTextContents() };
  },
  /* T40：输入框里打 # 选标签；按标签列出、在标签里找；没有结果时的下一步；阅读区里点标签 */
  /* T44：认标签和服务器一样，ReAct 和 React 是两个 */
  async tag_norm(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    await page.click(ta); await page.keyboard.type('#react');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === 'ReAct2 篇|React1 篇');
    out.menu = await page.locator('.slash .opt').allTextContents();
    await page.keyboard.type(' ');
    await page.waitForSelector('.sbox .cmdchip');
    out.chips = await page.locator('.sbox .cmdchip').allTextContents();
    // 编辑抽屉的标签栏：已经输入了 React，补全里还有 ReAct
    await page.evaluate(id => editDrawer(id, () => {}), job.id);
    await page.waitForSelector('.drawer .tagbox input');
    await page.fill('.drawer .tagbox input', 'React，Re');
    await page.waitForSelector('.drawer .tagbox .menu:not([hidden]) .menu-item');
    out.suggest = await page.locator('.drawer .tagbox .menu .menu-item').allTextContents();
    await shot(page, job, 'tag-norm');
    return out;
  },
  async tag_search(page, job) {
    const out = { overflow: {} };
    const ta = '.sbox textarea';
    const chips = () => page.locator('.sbox .cmdchip').allTextContents();
    const opts = () => page.locator('.slash .opt').allTextContents();
    const title = () => page.locator('.out .section-title > span').first().textContent();
    const rows = () => page.locator('.results .result-title').allTextContents();
    /* 等结果区换成新的一份：标题行或空状态里出现这段字 */
    const settle = async text => page.waitForFunction(t => (document.querySelector('.out') || {}).textContent.includes(t) && !document.querySelector('.out .skel, .out .spinner'), text).catch(async e => { throw new Error(e.message + '\nOUT=' + await page.locator('.out').textContent() + '\nCHIPS=' + (await chips()).join('|') + '\nTA=' + await page.inputValue(ta)); });
    const snap = async () => ({ chips: await chips(), input: await page.inputValue(ta), title: (await title() || '').trim(), rows: await rows(),
      sort: await page.locator('.out .section-title select[aria-label=排序]').count(), placeholder: await page.getAttribute(ta, 'placeholder') });
    const emptyOf = async () => ({ text: await page.locator('.out .empty b').first().textContent(), buttons: await page.locator('.out .empty button').allTextContents() });

    // 只打 #：列出用得最多的标签
    await page.click(ta); await page.keyboard.type('#');
    await page.waitForSelector('.slash:not([hidden]) .opt');
    out.menuAll = await opts();
    await page.keyboard.type('re');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === 'Redis2 篇');
    out.menuRe = await opts();
    await shot(page, job, 'tag-menu');
    // 选中：成小块，输入框空着，马上列出
    await page.keyboard.press('Enter');
    await settle('带标签“Redis”的 2 篇');
    out.listed = await snap();
    out.overflow.listed = await noOverflow(page);
    await shot(page, job, 'tag-list');

    // 输入词：只在带这个标签的里面找
    await page.fill(ta, '缓存'); await page.press(ta, 'Enter');
    await settle('只在带标签');
    out.inTag = await snap();
    // 带词没找到
    await page.fill(ta, '没有的词'); await page.press(ta, 'Enter');
    await settle('的文档里没有找到');
    out.missIn = await emptyOf();
    await page.click('.out .empty button >> nth=0');
    await settle('带标签“Redis”的 2 篇');
    out.relisted = await rows();
    // 输入框空着按退格：先去掉标签小块
    await page.focus(ta); await page.keyboard.press('Backspace');
    out.afterBackspace = await chips();

    // “#词”后面打空格：菜单里正好有这个名字就等于选中
    await page.keyboard.type('#k8s');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].some(o => o.textContent.startsWith('k8s')));
    await page.keyboard.type(' ');
    await settle('带标签“k8s”的 1 篇');
    out.inline = await snap();

    // 按回车时把输入里的 #词 认成标签
    await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
    await page.fill(ta, '#Redis 部署'); await page.press(ta, 'Enter');
    await settle('只在带标签“Redis”');
    out.onEnter = await snap();
    // 选了 /最近：标签小块去掉
    await page.fill(ta, '/zj');
    await page.waitForSelector('.slash:not([hidden]) .opt');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => [...document.querySelectorAll('.sbox .cmdchip')].map(c => c.textContent).join() === '/最近');
    await page.waitForFunction(() => !document.querySelector('.out .skel, .out .spinner'));   // 列表还在读时按回车会被忽略：等它读完
    out.afterRecent = await chips();

    // 没有这个标签：给“当作词来找”
    await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
    await page.fill(ta, '#没有这个 '); await page.press(ta, 'Enter');
    await settle('没有文档带标签');
    out.unknown = await emptyOf();
    await page.click('.out .empty button >> nth=0');
    await settle('没有找到');
    out.asWord = [await page.inputValue(ta), await chips()];

    // 阅读区里的标签：点了用它列出
    await page.fill(ta, 'Python'); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    await page.click('.results .result-title >> nth=0');
    await page.waitForSelector('.reader:not([hidden]) .reader-tags');
    out.readerTags = (await page.locator('.reader-tags').first().evaluate(el => [...el.children].map(c => c.textContent)));
    await shot(page, job, 'tag-reader');
    await page.click('.reader-tags button >> nth=0');
    await settle('带标签“Python”的 1 篇');
    out.fromReader = await snap();

    // 不分大小写：小块换成库里的写法
    await page.focus(ta); await page.keyboard.press('Escape');
    await page.fill(ta, '#redis 缓存'); await page.press(ta, 'Enter');
    await settle('只在带标签“Redis”');
    out.canon = await chips();

    // 只列出时最多 50 篇
    await page.fill(ta, ''); await page.keyboard.press('Backspace');
    await page.focus(ta); await page.keyboard.type('#批量');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].some(o => o.textContent.startsWith('批量')));
    await page.keyboard.press('Enter');
    await settle('带标签“批量”的 50 篇');
    out.cap = await snap();
    out.overflow.cap = await noOverflow(page);

    // 命令菜单底下的说明；进添加模式时去掉标签小块
    await page.fill(ta, '/');
    await page.waitForSelector('.slash:not([hidden]) .opt');        // 手机上按键说明是藏着的
    out.slashFoot = await page.locator('.slash .foot').textContent();
    await page.fill(ta, '');
    await page.click('.sbox .plus');
    out.addMode = await chips();
    return out;
  },

  /* 几个标签一起找（T46）：几个小块，要同时带 */
  /* T48：用中文输入法打 ＃ 和选词。无头 Chromium 里没有真的输入法，用调试协议模拟组字（Input.imeSetComposition）和上屏（Input.insertText） */
  async tag_ime(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    const cdp = await page.context().newCDPSession(page);
    const chips = () => page.locator('.sbox .cmdchip').allTextContents();
    const opts = () => page.locator('.slash .opt').allTextContents();
    const compose = async text => { await cdp.send('Input.imeSetComposition', { text, selectionStart: text.length, selectionEnd: text.length }); await page.waitForTimeout(400); };
    const state = async () => ({ chips: await chips(), input: await page.inputValue(ta), out: ((await page.locator('.out').textContent()) || '').trim() });
    await page.evaluate(() => { window.__events = []; const t = document.querySelector('.sbox textarea');
      for (const n of ['compositionstart', 'compositionend', 'input']) t.addEventListener(n, e => window.__events.push(n + (e.isComposing ? '*' : ''))); });

    await page.click(ta);
    await cdp.send('Input.insertText', { text: '＃' });                         // 中文标点模式下 Shift+3 直接上屏全角的 ＃
    await page.waitForSelector('.slash:not([hidden]) .opt');
    out.menuAll = (await opts()).length;
    // 组字：拼音还没上屏时，菜单可以跟着变，但不能把它变成标签小块
    await compose('redis');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === 'Redis2 篇');
    out.menuComposing = await opts();
    await compose('redis ');                                                    // 有的输入法组字时用空格分开拼音
    out.composingSpace = await state();
    // 组字中按回车：是输入法在上屏，页面不能拿去查找
    await page.evaluate(() => document.querySelector('.sbox textarea').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true })));
    await page.waitForTimeout(300);
    out.composingEnter = await state();
    // 上屏英文，再打空格：这时才变成小块，马上列出
    await cdp.send('Input.insertText', { text: 'redis' });
    out.committed = await state();
    await page.waitForTimeout(400);                                             // 菜单按上屏的词重新取（150 毫秒后）；更快打空格的，回车时认
    await page.keyboard.type(' ');
    await page.waitForFunction(() => (document.querySelector('.out') || {}).textContent.includes('带标签“Redis”的 2 篇') && !document.querySelector('.out .skel, .out .spinner'))
      .catch(async e => { throw new Error(e.message + '\n' + JSON.stringify({ ...out, now: await state(), menu: await opts(), events: await page.evaluate(() => window.__events) })); });
    out.chipAfterSpace = await state();

    // 中文标签：打拼音选词上屏
    await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelectorAll('.sbox .cmdchip').length);
    await cdp.send('Input.insertText', { text: '＃' });
    for (const t of ['h', 'hu', 'huan', 'huan c', 'huan cun']) await compose(t);
    out.pinyin = await state();
    await cdp.send('Input.insertText', { text: '缓存' });
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === '缓存1 篇');
    out.menuHanzi = await opts();
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => (document.querySelector('.out') || {}).textContent.includes('带标签“缓存”的 1 篇') && !document.querySelector('.out .skel, .out .spinner'));
    out.hanzi = await state();
    out.events = await page.evaluate(() => [...new Set(window.__events)]);
    return out;
  },

  /* T64：“#a|b”带其中任何一个、“-#a”不带 */
  async tag_scope(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    const chips = () => page.locator('.sbox .cmdchip').allTextContents();
    const title = async () => ((await page.locator('.out .section-title > span').first().textContent()) || '').trim();
    const rows = () => page.locator('.results .result-title').allTextContents();
    const settle = async text => page.waitForFunction(t => (document.querySelector('.out') || {}).textContent.includes(t) && !document.querySelector('.out .skel, .out .spinner'), text).catch(async e => { throw new Error(e.message + '\nOUT=' + await page.locator('.out').textContent() + '\nCHIPS=' + (await chips()).join('|')); });
    const emptyOf = async () => ({ text: await page.locator('.out .empty b').first().textContent(), buttons: await page.locator('.out .empty button').allTextContents() });
    const clear = async () => { await page.focus(ta); await page.keyboard.press('Escape'); await page.waitForFunction(() => !document.querySelector('.sbox .cmdchip')); };

    // 带其中任何一个：一个小块里写“A 或 B”
    await page.click(ta);
    await page.fill(ta, '#Redis|k8s '); await page.press(ta, 'Enter');
    await settle('带标签“Redis”或“k8s”的 3 篇');
    out.any = { chips: await chips(), title: await title(), rows: await rows() };
    // 再加一个不带的
    await page.fill(ta, '-#缓存 '); await page.press(ta, 'Enter');
    await settle('不带“缓存”的 2 篇');
    out.anyNot = { chips: await chips(), title: await title(), rows: await rows() };
    out.negClass = await page.locator('.sbox .cmdchip.neg').allTextContents();
    out.colors = await page.locator('.sbox .cmdchip').evaluateAll(els => els.map(e => getComputedStyle(e).color));
    await shot(page, job, 'tag-scope');
    // 带词：只在这个范围里找
    await page.fill(ta, '部署'); await page.press(ta, 'Enter');
    await settle('只在带标签');
    out.withWord = await title();
    // 输入框空着按退格：先去掉不带的那个
    await page.fill(ta, ''); await page.focus(ta); await page.keyboard.press('Backspace');
    out.afterBackspace = await chips();
    // “-#”后面从菜单里选：是不带
    await page.keyboard.type('-#Py');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === 'Python1 篇');
    out.menuFoot = await page.locator('.slash .foot').textContent();
    await page.keyboard.press('Enter');
    await settle('不带“Python”的 3 篇');
    out.pickedNot = await chips();
    // 只有不带的、又没有词：不发请求，说一句
    await clear();
    await page.fill(ta, '-#Python '); await page.press(ta, 'Enter');
    await page.waitForSelector('.toast.bad');
    out.onlyNot = { toast: await page.locator('.toast.bad span').first().textContent(), chips: await chips() };
    // 只有不带的，加上词就能找
    await page.fill(ta, '缓存'); await page.press(ta, 'Enter');
    await settle('只在不带标签“Python”的文档里');
    out.onlyNotWord = await title();
    // “#a|”后面从菜单里选：并成一个“或”的小块
    await clear();
    await page.click(ta); await page.keyboard.type('#Redis|k');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === 'k8s1 篇');
    await page.keyboard.press('Enter');
    await settle('带标签“Redis”或“k8s”的 3 篇');
    out.pickedAny = await chips();
    // 要带的和“或”一起
    await page.fill(ta, '#部署 '); await page.press(ta, 'Enter');
    await settle('带标签“部署”、并且带“Redis”或“k8s”的 1 篇');
    out.allAny = { chips: await chips(), rows: await rows() };
    // 条件对不上：每个小块一个“去掉”
    await clear();
    await page.fill(ta, '#Python -#Python '); await page.press(ta, 'Enter');
    await settle('没有文档符合这几个标签条件');
    out.none = await emptyOf();
    await page.locator('.out .empty button', { hasText: '去掉 -#Python' }).click();
    await settle('带标签“Python”的 1 篇');
    out.afterDrop = await chips();
    // “或”里的标签一个都没有
    await clear();
    await page.fill(ta, '#没有甲|没有乙 '); await page.press(ta, 'Enter');
    await settle('没有文档带标签“没有甲”或“没有乙”');
    out.anyGone = await emptyOf();
    out.overflow = await noOverflow(page);
    return out;
  },
  async tag_multi(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    const chips = () => page.locator('.sbox .cmdchip').allTextContents();
    const opts = () => page.locator('.slash .opt').allTextContents();
    const title = async () => ((await page.locator('.out .section-title > span').first().textContent()) || '').trim();
    const rows = () => page.locator('.results .result-title').allTextContents();
    const settle = async text => page.waitForFunction(t => (document.querySelector('.out') || {}).textContent.includes(t) && !document.querySelector('.out .skel, .out .spinner'), text).catch(async e => { throw new Error(e.message + '\nOUT=' + await page.locator('.out').textContent() + '\nCHIPS=' + (await chips()).join('|')); });
    const emptyOf = async () => ({ text: await page.locator('.out .empty b').first().textContent(), buttons: await page.locator('.out .empty button').allTextContents() });

    // 回车时输入里的两个 #词 都认成标签（后面带空格：不等标签菜单）
    await page.click(ta);
    await page.fill(ta, '#Redis #缓存 '); await page.press(ta, 'Enter');
    await settle('同时带标签“Redis”“缓存”的 1 篇');
    out.both = { chips: await chips(), title: await title(), rows: await rows() };
    await shot(page, job, 'tag-multi');
    // 带词：只在同时带的里面找
    await page.fill(ta, '穿透'); await page.press(ta, 'Enter');
    await settle('只在同时带标签');
    out.withWord = await title();
    // 输入框空着按退格：去掉最后一个
    await page.fill(ta, ''); await page.focus(ta); await page.keyboard.press('Backspace');
    out.afterBackspace = await chips();
    // 标签菜单里不列已经选了的；从菜单里选是加上一个
    await page.keyboard.type('#');
    await page.waitForSelector('.slash:not([hidden]) .opt');
    out.menu = await opts();
    await page.keyboard.type('缓');
    await page.waitForFunction(() => [...document.querySelectorAll('.slash .opt')].map(o => o.textContent).join('|') === '缓存1 篇');
    await page.keyboard.press('Enter');
    await settle('同时带标签“Redis”“缓存”的 1 篇');
    out.picked = await chips();
    // 叉去掉其中一个，再回车：结果变多
    await page.click('.sbox .cmdchip button[aria-label="去掉 #缓存"]');
    out.afterX = await chips();
    await page.press(ta, 'Enter');
    await settle('带标签“Redis”的 2 篇');
    out.relisted = await rows();
    // 没有文档同时带：每个小块一个“去掉”
    await page.fill(ta, '#部署 '); await page.press(ta, 'Enter');
    await settle('没有文档同时带这几个标签');
    out.none = await emptyOf();
    await page.locator('.out .empty button', { hasText: '去掉 #部署' }).click();
    await settle('带标签“Redis”的 2 篇');
    out.afterDrop = await chips();
    // 阅读区里点一个标签：只剩它
    await page.fill(ta, '#缓存 '); await page.press(ta, 'Enter');
    await settle('同时带标签“Redis”“缓存”的 1 篇');
    await page.click('.results .result-title >> nth=0');
    await page.waitForSelector('.reader:not([hidden]) .reader-tags');
    await page.locator('.reader-tags button', { hasText: '#缓存' }).click();
    await settle('带标签“缓存”的 1 篇');
    out.fromReader = await chips();
    out.overflow = await noOverflow(page);
    return out;
  },

  /* 主页走一遍：快捷入口、搜索和筛选、命令菜单、存网址带标签、提醒、快捷键、头像菜单 */
  async home_flow(page, job) {
    const out = { overflow: {} };
    const ta = '.sbox textarea';
    await page.waitForSelector('.quick button');
    await page.waitForSelector('.duebox .remind');
    out.quick = await page.locator('.quick button').evaluateAll(bs => bs.map(b => b.textContent));
    out.quickIcons = await page.locator('.quick button svg.i').count();
    out.dueRows = await page.locator('.duebox .remind').count();
    out.overflow.home = await noOverflow(page);
    await shot(page, job, 'home');

    // 搜索：结果、元信息、排序在标题行、筛选行
    await page.fill(ta, job.query); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    out.results = await page.locator('.results .result').count();
    out.meta = await page.locator('.results .result .meta').allTextContents();
    out.sortInTitle = await page.locator('.out .section-title select[aria-label=排序]').count();
    out.filterPills = await page.locator('.filters select.pill').count();
    out.clearBefore = await page.isVisible('.filters .linkbtn');
    out.overflow.results = await noOverflow(page);
    await shot(page, job, 'results');
    await page.selectOption('.filters select[aria-label=类型]', 'md');
    await page.waitForFunction(() => document.querySelector('.filters select[aria-label=类型]').classList.contains('on'));
    out.clearAfter = await page.isVisible('.filters .linkbtn');
    out.chip = await page.locator('.sbox .cmdchip').allTextContents();
    await page.click('.filters .linkbtn');
    await page.waitForFunction(() => !document.querySelector('.filters select.on'));

    // 点开一条：阅读区
    await page.click('.results .result-title >> nth=0');
    await page.waitForSelector('.reader .prose, .reader .linklist, .reader .banner');    // 测试里没有 qmd 索引，读正文会给出一条带“重试”的横幅
    await shot(page, job, 'reader');

    // 没有结果：能直接点的下一步
    await page.fill(ta, '完全不存在的词zzqq'); await page.press(ta, 'Enter');
    await page.waitForSelector('.out .empty');
    out.emptyButtons = await page.locator('.out .empty .btn').allTextContents();
    await shot(page, job, 'no-results');

    // 命令菜单：底部按键说明、不能用的命令置灰并写原因
    await page.fill(ta, '/');
    await page.waitForSelector('.slash .opt');
    out.slashFoot = (await page.locator('.slash .foot').count()) ? await page.textContent('.slash .foot') : '';
    out.slashOff = await page.locator('.slash .opt.off').allTextContents();
    out.slashIcons = await page.locator('.slash .opt svg.i').count();
    out.overflow.slash = await noOverflow(page);
    await shot(page, job, 'slash');
    await page.keyboard.press('Escape');

    // 存一个网址：前后的短词预填成标签，可以改
    await page.fill(ta, '');
    await page.click('.sbox .plus');
    await page.fill(ta, '/网址 ');
    await page.type(ta, job.linkLine);
    await page.waitForSelector('.setup:not([hidden])');
    out.kind = await page.textContent('.setup-head .chip > span');
    out.tagsPrefill = await page.inputValue('.setup .tagbox input');
    out.notePrefill = await page.inputValue('.setup input[placeholder^="这是什么"]');
    out.tagHint = await page.textContent('.setup .taghint');
    out.checks = await page.locator('.setup-foot .check:visible').allTextContents();
    out.addbarVisible = await page.isVisible('.addbar');
    out.overflow.setup = await noOverflow(page);
    await shot(page, job, 'setup-link');
    await page.fill('.setup .tagbox input', out.tagsPrefill + '，手动加的');
    await page.fill('.setup input[placeholder="未分组"]', '测试主题');
    await page.click(job.touch ? '.addbar .btn.primary' : '.setup-foot .btn.primary');
    await page.waitForSelector('.tasks .task');
    out.taskText = await page.textContent('.tasks');
    await shot(page, job, 'tasks');

    // 提醒没认出时间：按钮不可用，给出三种写法
    if (!await page.evaluate(() => document.querySelector('.sbox').classList.contains('add'))) await page.click('.sbox .plus');     // 添加完还留在添加模式
    await page.fill(ta, '/提醒 ');
    await page.type(ta, '给服务器续费');
    await page.waitForSelector('.setup .banner.warn:not([hidden])');
    out.remindDisabled = await page.isDisabled('.setup-foot .btn.primary');
    out.remindExamples = await page.locator('.setup .banner.warn .linkbtn').allTextContents();
    await shot(page, job, 'setup-remind');
    await page.click('.setup .banner.warn .linkbtn >> nth=0');
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    out.remindFilled = await page.inputValue(ta);

    // remind_past：认出的时间已经过了——不替人挪，添加不可用，给三个改法；点一个就能存
    await page.fill(ta, '/提醒 ');
    await page.type(ta, '今天 0:00 给李工回电话');
    await page.waitForSelector('.setup .banner.warn:not([hidden]) b');
    out.pastBanner = await page.textContent('.setup .banner.warn:not([hidden])');
    out.pastDisabled = await page.isDisabled('.setup-foot .btn.primary');
    out.pastInvalid = await page.getAttribute('.setup input[type=datetime-local]', 'aria-invalid');
    out.pastFixes = await page.locator('.setup .field.wide:not([hidden]) .btn.sm').allTextContents();
    await shot(page, job, 'setup-remind-past');
    await page.click('.setup .field.wide:not([hidden]) .btn.sm >> nth=0');
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    out.pastFixedBanner = await page.locator('.setup .banner.warn:not([hidden])').count();
    out.pastFixedInvalid = await page.getAttribute('.setup input[type=datetime-local]', 'aria-invalid');
    out.pastFixedDue = new Date(await page.inputValue('.setup input[type=datetime-local]')).getTime() - Date.now();

    // secret_hint：短输入像账号密码——只提示，不拦；点“改为加密”等于选了 /加密，第一行成为标签
    await page.click('.cmdchip button');                                   // 去掉上一步的“提醒”
    await page.fill(ta, '');
    await page.type(ta, '打印机在 3 楼东侧');
    await page.waitForSelector('.setup:not([hidden])');
    out.hintPlain = await page.locator('.setup .banner.warn:not([hidden])').count();
    await page.fill(ta, '阿里云测试机 47.98.12.6\nroot Xk9#mP2vLq');
    await page.waitForSelector('.setup .banner.warn:not([hidden]) .btn.sm.primary');
    out.hintText = await page.textContent('.setup .banner.warn:not([hidden]) .body');
    out.hintKind = await page.inputValue('.setup-head select');
    out.hintAddDisabled = await page.isDisabled('.setup-foot .btn.primary');
    await shot(page, job, 'setup-secret-hint');
    await page.click('.setup .banner.warn:not([hidden]) .btn.sm.primary');
    await page.waitForFunction(() => document.querySelector('.setup-head select').value === '加密');
    out.hintLabel = await page.inputValue('.setup input[maxlength="200"]');
    out.hintAfter = await page.locator('.setup .banner.warn:not([hidden])').count();
    out.hintBody = await page.inputValue(ta);
    await page.keyboard.press('Escape'); await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
    if (!await page.evaluate(() => document.querySelector('.sbox').classList.contains('add'))) await page.click('.sbox .plus');
    await page.keyboard.press('Escape'); await page.keyboard.press('Escape'); await page.keyboard.press('Escape');

    if (!job.touch) {
      // 快捷键：? 打开快捷键表；Ctrl+K 回到输入框并全选
      await page.evaluate(() => document.activeElement.blur());
      await page.keyboard.press('?');
      await page.waitForSelector('.dialog .keys');
      out.keys = await page.locator('.dialog .keys tr').count();
      await shot(page, job, 'shortcuts');
      await page.keyboard.press('Escape');
      await page.fill(ta, 'abc'); await page.evaluate(() => document.activeElement.blur());
      await page.keyboard.press('Control+k');
      out.ctrlK = await page.evaluate(() => document.activeElement.tagName === 'TEXTAREA' && document.activeElement.selectionStart === 0 && document.activeElement.selectionEnd === 3);
      await page.fill(ta, '');
    }
    // 头像菜单：待处理是可以点的一行；外观是三段切换
    await page.click('.avatar');
    await page.waitForSelector('.amenu:not([hidden])');
    out.menuItems = await page.locator('.amenu .menu-item:visible').allTextContents();
    out.themeSeg = await page.locator('.amenu .seg button').allTextContents();
    out.overflow.menu = await noOverflow(page);
    await shot(page, job, 'avatar-menu');
    await page.click('.amenu .seg button >> nth=2');
    out.themeAfter = await page.evaluate(() => document.documentElement.dataset.theme);
    await page.click('.amenu .seg button >> nth=0');
    out.themeReset = await page.evaluate(() => document.documentElement.dataset.theme || '');
    await page.keyboard.press('Escape');

    // 提醒列表、保险箱列表：能打开，不报错
    for (const name of ['提醒', '加密', '待看', '最近']) {
      await page.goto(job.base + '/#/'); await page.reload(); await page.waitForSelector('.quick button');
      await page.click(`.quick button[data-cmd="${name}"]`);
      await page.waitForSelector('.out .section-title, .out .empty, .out .results');
      out.overflow[name] = await noOverflow(page);
      await shot(page, job, 'list-' + name);
    }
    // 编辑抽屉
    await page.evaluate(id => editDrawer(id, () => {}), job.id);
    await page.waitForSelector('.drawer textarea.code');
    out.drawerTabs = await page.locator('.drawer .seg [role=tab]').allTextContents();
    out.drawerWidth = await page.evaluate(() => document.querySelector('.drawer').getBoundingClientRect().width);
    out.overflow.drawer = await noOverflow(page);
    await shot(page, job, 'drawer');
    await page.fill('.drawer .tagbox input', 'k');
    await page.waitForSelector('.drawer .tagbox .menu:not([hidden]) .menu-item');
    out.tagSuggest = await page.locator('.drawer .tagbox .menu .menu-item').allTextContents();
    return out;
  },
  /* 小窗口（?mini=1）：没有标志、输入框在最上面并有焦点、窗口得到焦点时全选、Esc 逐层退出 */
  async mini_mode(page, job) {
    const out = {};
    await page.goto(job.base + '/?mini=1');
    await page.waitForSelector('.mini-hint');
    out.logo = await page.locator('.logo').count();
    out.hint = await page.textContent('.mini-hint');
    out.boxTop = await page.evaluate(() => Math.round(document.querySelector('.sbox').getBoundingClientRect().top));
    await page.waitForFunction(() => document.activeElement === document.querySelector('.sbox textarea'));
    out.focused = true;
    await shot(page, job, 'mini');
    await page.fill('.sbox textarea', job.query);
    await page.evaluate(() => { document.querySelector('.sbox textarea').setSelectionRange(0, 0); window.dispatchEvent(new Event('focus')); });
    out.selected = await page.evaluate(() => { const t = document.querySelector('.sbox textarea'); return t.value.slice(t.selectionStart, t.selectionEnd); });
    await page.keyboard.press('Enter');
    await page.waitForSelector('.results .result');
    out.results = await page.locator('.results .result').count();
    out.hintWhileResults = await page.isVisible('.mini-hint');
    await shot(page, job, 'mini-results');
    await page.evaluate(() => window.scrollTo(0, 400));
    out.boxTopScrolled = await page.evaluate(() => Math.round(document.querySelector('.sbox').getBoundingClientRect().top));
    await page.click('.avatar');                       // 换一次路由再回来：还是小窗口
    await page.keyboard.press('Escape');
    await page.evaluate(() => { location.hash = '#/x'; });
    await page.evaluate(() => { location.hash = '#/'; });
    await page.waitForSelector('.mini-hint');
    out.stillMini = await page.evaluate(() => state.mini && location.search === '?mini=1' && !document.querySelector('.logo'));
    // Esc：有字先清空，不关窗口；空了再按才关（这里的窗口不是脚本开的，关不掉，只记下有没有去关）
    await page.evaluate(() => { window.__closed = 0; window.close = () => { window.__closed++; }; });
    await page.fill('.sbox textarea', 'abc');
    await page.keyboard.press('Escape');
    out.afterFirstEsc = [await page.inputValue('.sbox textarea'), await page.evaluate(() => window.__closed)];
    await page.keyboard.press('Escape');
    out.afterSecondEsc = await page.evaluate(() => window.__closed);
    out.overflow = await noOverflow(page);
    return out;
  },
  /* 库是空的：快捷入口换成一句引导 */
  /* rank、links_flat（T18）：/排行 按星标数列出收藏的项目；/网址 加词逐条列出，可以按网站筛 */
  async browse(page, job) {
    const out = { overflow: {} };
    const ta = '.sbox textarea';
    await page.waitForSelector('.quick button');
    await page.fill(ta, '/');
    await page.waitForSelector('.slash:not([hidden]) .opt');
    out.menuHasRank = (await page.locator('.slash .opt').allTextContents()).some(t => t.includes('排行'));
    await page.fill(ta, '/排行 ');
    await page.waitForSelector('.result.rank');
    out.rankTitle = await page.textContent('.out .section-title');
    out.rankRows = await page.locator('.result.rank').evaluateAll(rs => rs.map(r => [r.querySelector('.rank-no').textContent, r.querySelector('.result-title').textContent, (r.querySelector('.stars') || {}).textContent || '', [...r.querySelectorAll('.badge')].map(b => b.textContent).join()]));
    out.rankSorts = await page.locator('.out .section-title select option').allTextContents();
    out.overflow.rank = await noOverflow(page);
    out.rankStray = await page.evaluate(() => [...document.querySelector('.out').childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent));
    await shot(page, job, 'rank');
    await page.selectOption('.out .section-title select', 'added');
    await page.waitForFunction(() => (document.querySelector('.out .section-title') || {textContent: ''}).textContent.includes('按存入时间'));
    out.rankByAdded = await page.locator('.result.rank .result-title').allTextContents();
    await page.type(ta, '评审 ci');
    await page.keyboard.press('Enter');
    await page.waitForFunction(() => document.querySelectorAll('.result.rank').length === 1);
    out.rankFiltered = await page.locator('.result.rank .result-title').allTextContents();
    await page.click('.result.rank .result-title');                    // 点标题和普通结果一样展开阅读区
    await page.waitForSelector('.result.rank .reader:not([hidden])');
    await page.click('.cmdchip button');
    // 网址：有词时逐条列出
    await page.fill(ta, '/网址 ');
    await page.type(ta, '评审');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.result.linkrow');
    out.linkTitle = await page.textContent('.out .section-title');
    out.linkRows = await page.locator('.result.linkrow').evaluateAll(rs => rs.map(r => { const a = r.querySelector('a.result-title'); return [a.textContent, a.getAttribute('href'), a.target, a.rel, r.querySelector('.host').textContent, [...r.querySelectorAll('.meta .linkbtn')].map(b => b.textContent).join('|')]; }));
    out.linkMarks = await page.locator('.result.linkrow mark').count();
    out.domains = await page.locator('.domains .chip').allTextContents();
    out.overflow.links = await noOverflow(page);
    out.linkStray = await page.evaluate(() => [...document.querySelector('.out').childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent));
    await shot(page, job, 'links');
    await page.click('.domains button.chip >> nth=0');
    await page.waitForSelector('.domains .chip.accent');
    out.domainTitle = await page.textContent('.out .section-title');
    out.domainRows = await page.locator('.result.linkrow .host').allTextContents();
    out.domainsAfter = await page.locator('.domains .chip').allTextContents();          // 计数是筛选之前的，不变
    await shot(page, job, 'links-domain');
    await page.click('.result.linkrow .acts .ic >> nth=0');
    out.copied = await page.evaluate(() => navigator.clipboard.readText());
    await page.click('.domains .linkbtn');                             // 清除
    await page.waitForFunction(() => !document.querySelector('.domains .chip.accent'));
    await page.click('.result.linkrow .meta .linkbtn >> nth=0');       // 来自哪里：打开那篇文档
    await page.waitForSelector('.results .result .reader:not([hidden])');
    out.openedTitle = await page.textContent('.results .result .result-title');
    await page.click('.out .section-title .linkbtn');                  // 回到网址列表
    await page.waitForSelector('.result.linkrow');
    out.backRows = await page.locator('.result.linkrow').count();
    // 没有结果
    await page.fill(ta, '没有这个词');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.out .empty');
    out.emptyText = await page.textContent('.out .empty');
    // 添加模式下“排行”置灰
    await page.click('.cmdchip button');
    await page.click('.sbox .plus');
    await page.fill(ta, '/排');
    await page.waitForSelector('.slash:not([hidden])');
    out.addModeRank = await page.locator('.slash .opt.off, .slash .off').allTextContents();
    return out;
  },
  /* related_reader、related_receipt（T19）：阅读区正文下面和存完之后的“库里相关的” */
  async related(page, job) {
    const out = { overflow: {} };
    const ta = '.sbox textarea';
    await page.waitForSelector('.quick button');
    await page.fill(ta, job.query); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    await page.click('.results .result-title >> nth=0');
    await page.waitForSelector('.reader .prose, .reader .banner');             // 测试里没有 qmd 索引，正文可能只是一条横幅
    await page.waitForSelector('.reader .related:not([hidden]) li');
    out.head = await page.textContent('.reader .related-head');
    out.rows = await page.locator('.reader .related li').evaluateAll(ls => ls.map(l => [l.querySelector('a').textContent, (l.querySelector('.tag') || {}).textContent || '', l.querySelector('.why').textContent, (l.querySelector('.when') || {}).textContent || '']));
    out.order = await page.evaluate(() => { const r = document.querySelector('.reader'); return [...r.children].map(c => c.className.split(' ')[0] || 'body'); });
    out.overflow.reader = await noOverflow(page);
    await page.locator('.reader .related').scrollIntoViewIfNeeded();
    await shot(page, job, 'related-reader');
    await page.click('.reader .related li a >> nth=0');                // 点一篇：插到这篇下面并展开
    await page.waitForSelector('.result[data-rel] .reader:not([hidden])');
    out.opened = await page.textContent('.result[data-rel] .result-title');
    out.openedAfter = await page.evaluate(() => document.querySelector('.result[data-rel]').previousElementSibling.querySelector('.result-title').textContent);
    await page.click('.reader .related li a >> nth=0');                // 再点同一篇不会多出一行
    out.openedCount = await page.locator('.result[data-rel]').count();
    // 没有相关的：整块不出现
    await page.fill(ta, job.lonely); await page.press(ta, 'Enter');
    await page.waitForFunction(q => { const t = document.querySelector('.results .result-title'); return t && t.textContent.includes(q); }, job.lonelyTitle);
    const asked = page.waitForResponse(r => /\/related$/.test(new URL(r.url()).pathname));
    await page.click('.results .result-title >> nth=0');
    await page.waitForSelector('.reader .prose, .reader .banner');             // 测试里没有 qmd 索引，正文可能只是一条横幅
    await asked; await page.waitForTimeout(150);
    out.lonelyBoxes = await page.locator('.reader .related:not([hidden])').count();
    out.lonelyText = await page.textContent('.results .result .reader');
    // 存一篇笔记：处理完，那一行下面有“库里相关的 N 篇”，第一条默认展开
    await page.fill(ta, '');
    await page.click('.sbox .plus');
    await page.fill(ta, job.note);
    await page.waitForSelector('.setup:not([hidden])');
    out.kind = await page.inputValue('.setup-head select');
    await page.click(job.touch ? '.addbar .btn.primary' : '.setup-foot .btn.primary');
    await page.waitForSelector('.tasks .task[data-status=archived] .rel-fold', { timeout: 30000 });
    out.foldSummary = await page.textContent('.tasks .rel-fold summary');
    out.foldOpen = await page.evaluate(() => document.querySelector('.tasks .rel-fold').open);
    out.foldRows = await page.locator('.tasks .rel-fold li a').allTextContents();
    out.foldWhy = await page.locator('.tasks .rel-fold li .why').allTextContents();
    out.overflow.receipt = await noOverflow(page);
    await shot(page, job, 'related-receipt');
    await page.click('.tasks .rel-fold li a >> nth=0');                // 点一篇：列在卡片下面并展开
    await page.waitForSelector('.results.rel-open .result .reader:not([hidden])');
    out.receiptOpened = await page.textContent('.results.rel-open .result-title');
    return out;
  },
  /* T22：提醒已经存到服务器、但响应在路上丢了——再点一次“添加”用同一个键，不会多出一条；改了内容再点就是新的键 */
  async idem_retry(page, job) {
    const out = { keys: [] };
    const ta = '.sbox textarea';
    await page.waitForSelector('.sbox .plus');
    let drop = true;
    await page.route('**/v1/reminders', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      out.keys.push(route.request().headers()['idempotency-key'] || '');
      if (!drop) return route.continue();
      drop = false;
      await route.fetch();                     // 服务器做完了
      await route.abort('connectionreset');    // 响应没有回到页面
    });
    await page.click('.sbox .plus');
    await page.fill(ta, '/提醒 ');
    await page.type(ta, '明天 9 点 给服务器续费');
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    await page.click('.setup-foot .btn.primary');
    await page.waitForSelector('.toast.bad');
    out.failToast = await page.textContent('.toast.bad');
    out.kept = await page.inputValue(ta);
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    await page.click('.setup-foot .btn.primary');
    await page.waitForSelector('.out .banner.info');
    out.done = await page.textContent('.out .banner.info');
    // 第二条：内容不同，键也不同
    await page.fill(ta, '/提醒 ');
    await page.type(ta, '后天 9 点 另一件事');
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    await page.click('.setup-foot .btn.primary');
    await page.waitForFunction(() => /另一件事/.test((document.querySelector('.out .banner.info') || {}).textContent || ''));
    // 备忘走 /v1/add：也带键
    const addKey = page.waitForRequest(r => r.url().endsWith('/v1/add') && r.method() === 'POST');
    await page.fill(ta, '一条随手记的备忘');
    await page.waitForFunction(() => !document.querySelector('.setup-foot .btn.primary').disabled);
    await page.click('.setup-foot .btn.primary');
    out.addKey = (await addKey).headers()['idempotency-key'] || '';
    await page.waitForSelector('.tasks, .out .banner');
    return out;
  },

  /* T21：/回顾——三张数字卡片、存了什么、常用标签、放得最久的待看、三篇旧收藏和“换一批”、30 天 */
  async review(page, job) {
    const out = { overflow: {} };
    const ta = '.sbox textarea';
    await page.waitForSelector('.quick button');
    await page.fill(ta, '/');
    await page.waitForSelector('.slash:not([hidden]) .opt');
    out.menu = (await page.locator('.slash .opt').allTextContents()).find(t => t.includes('回顾')) || '';
    await page.fill(ta, '/回顾 ');
    await page.waitForSelector('.out [data-list=old] .result, .out .empty');
    const read = async () => ({
      title: await page.textContent('.out .section-title >> nth=0'),
      seg: await page.locator('.out .section-title .seg button').evaluateAll(bs => bs.map(b => [b.textContent, b.getAttribute('aria-checked')])),
      cards: await page.locator('.rv-num').evaluateAll(cs => cs.map(c => [c.dataset.num, c.querySelector('.l').textContent, c.querySelector('.n').textContent, (c.querySelector('.help') || {}).textContent || ''])),
      spark: await page.locator('.rv-spark i').count(),
      sparkLabel: await page.locator('.rv-spark').count() ? await page.getAttribute('.rv-spark', 'aria-label') : '',
      kinds: await page.locator('[data-row=kinds] .tag').allTextContents(),
      tags: await page.locator('[data-row=tags] .chip').allTextContents(),
      oldest: await page.locator('[data-list=oldest] .result').evaluateAll(rs => rs.map(r => [r.querySelector('.result-title').textContent, r.querySelector('.meta').textContent])),
      old: await page.locator('[data-list=old] .result').evaluateAll(rs => rs.map(r => [r.querySelector('.result-title').textContent, (r.querySelector('.why-here') || {}).textContent || '', r.querySelector('.meta').textContent])),
      empty: await page.locator('.out .empty').count() ? await page.textContent('.out .empty') : '',
      sections: await page.locator('.out .section-title').evaluateAll(ts => ts.slice(1).map(t => t.textContent)),
    });
    out.first = await read();
    out.placeholder = await page.getAttribute(ta, 'placeholder');
    out.chip = await page.locator('.sbox .cmdchip').allTextContents();
    out.stray = await page.evaluate(() => [...document.querySelector('.out').childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent));
    out.cardsLeft = await page.evaluate(() => { const c = document.querySelectorAll('.rv-num'), g = document.querySelector('.rv-nums'); return c.length ? [Math.round(c[0].getBoundingClientRect().width), Math.round(g.getBoundingClientRect().width)] : []; });
    out.overflow.review = await noOverflow(page);
    await shot(page, job, 'review', true);
    if (job.emptyOnly) return out;

    // 换一批：最多点三次，旧收藏换了别的；数字卡片不闪成骨架
    const before = JSON.stringify(out.first.old.map(r => r[0]));
    out.reshuffled = false;
    for (let i = 0; i < 3 && !out.reshuffled; i++) {
      await page.click('[data-act=reshuffle]');
      try { await page.waitForFunction(b => JSON.stringify([...document.querySelectorAll('[data-list=old] .result-title')].map(t => t.textContent)) !== b, before, { timeout: 2500 }); out.reshuffled = true; } catch (e) { /* 碰巧同一批：再换 */ }
    }
    out.second = await read();

    // 待看里标为已读（只读令牌没有这个按钮）
    out.markButtons = await page.locator('[data-list=oldest] .linkbtn').count();
    if (out.markButtons) {
      await page.click('[data-list=oldest] .result >> nth=0 >> .linkbtn');
      await page.waitForFunction(() => /已读$/.test(document.querySelector('[data-list=oldest] .result .meta').textContent));
    }

    // 30 天：直接在命令后面写天数，再用分段切回 7 天
    await page.fill(ta, '30'); await page.press(ta, 'Enter');
    await page.waitForFunction(() => /最近 30 天/.test((document.querySelector('.out .section-title') || {}).textContent || ''));
    out.thirty = await read();
    await shot(page, job, 'review-30', true);
    await page.click('.out .section-title .seg button >> nth=0');
    await page.waitForFunction(() => /最近 7 天/.test((document.querySelector('.out .section-title') || {}).textContent || ''));
    out.backToSeven = [await page.inputValue(ta), (await read()).cards.map(c => c[2])];

    // 点一个常用标签：用这个标签列出（T40）
    await page.click('[data-row=tags] .chip >> nth=0');
    await page.waitForSelector('.results .result, .out .empty, .out .banner');
    out.afterTag = [await page.inputValue(ta), await page.locator('.sbox .cmdchip').allTextContents()];
    return out;
  },

  /* T21：空闲主页上的一行。点叉或“看回顾”之后这一周不再出现；小窗口模式下没有 */
  async weekline(page, job) {
    const out = {};
    await page.waitForSelector('.weekline:not([hidden]) .linkbtn');
    out.text = await page.textContent('.weekline span');
    out.bold = await page.locator('.weekline b').allTextContents();
    out.order = await page.evaluate(() => { const y = s => document.querySelector(s).getBoundingClientRect(); return [Math.round(y('.weekline').top - y('.quick').bottom), document.querySelector('.duebox').hidden || y('.duebox').top >= y('.weekline').bottom]; });
    out.closeLabel = await page.getAttribute('.weekline button.ic', 'aria-label');
    out.docTitle = await page.title();
    out.overflow = await noOverflow(page);
    await shot(page, job, 'weekline');
    await page.click('.weekline button.ic');
    await page.waitForSelector('.weekline', { state: 'hidden' });
    out.seen = await page.evaluate(() => localStorage.getItem('kb-review-seen'));
    await page.reload(); await page.waitForSelector('.quick button');
    await page.waitForTimeout(400);
    out.afterClose = await page.isVisible('.weekline');
    await page.evaluate(() => localStorage.removeItem('kb-review-seen'));
    await page.goto(job.base + '/?mini=1'); await page.waitForSelector('.mini-hint');
    await page.waitForTimeout(400);
    out.inMini = await page.isVisible('.weekline');
    await page.goto(job.base + '/'); await page.waitForSelector('.weekline:not([hidden]) .linkbtn');
    await page.click('.weekline .linkbtn');
    await page.waitForSelector('.rv-nums, .out .empty');
    out.opened = [await page.locator('.sbox .cmdchip').allTextContents(), await page.evaluate(() => localStorage.getItem('kb-review-seen'))];
    await page.reload(); await page.waitForSelector('.quick button');
    await page.waitForTimeout(400);
    out.afterOpen = await page.isVisible('.weekline');
    return out;
  },

  /* delete_undo（T20）：删一篇 → 提示条有“撤销”；点了 → 那一行回来；再删一次不点 → 8 秒后提示条自己消失 */
  async delete_undo(page, job) {
    const out = {};
    const ta = '.sbox textarea';
    await page.waitForSelector('.quick button');
    await page.fill(ta, job.query); await page.press(ta, 'Enter');
    await page.waitForSelector('.results .result');
    const del = async () => {
      await page.click('.results .result .acts .ic');
      await page.waitForSelector('.drawer [data-act=delete]');
      await page.click('.drawer [data-act=delete]');
      await page.waitForSelector('.dialog .actions .btn.danger');
      const text = await page.textContent('.dialog p');
      const focus = await page.evaluate(() => document.activeElement.textContent);
      await page.click('.dialog .actions .btn.danger');
      await page.waitForSelector('.toast .linkbtn');
      return [text, focus];
    };
    [out.confirmText, out.confirmFocus] = await del();
    out.toast = await page.textContent('.toast');
    out.rowHidden = await page.evaluate(() => document.querySelector('.results .result').hidden);
    await shot(page, job, 'delete-undo');
    await page.click('.toast .linkbtn');
    await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('已放回')));
    await page.waitForFunction(() => !document.querySelector('.results .result').hidden);
    out.afterUndo = await page.locator('.results .result:visible .result-title').allTextContents();
    await page.evaluate(() => document.querySelectorAll('.toast').forEach(t => t.remove()));
    await del();
    const t0 = Date.now();
    await page.waitForTimeout(5000);
    out.stillAt5s = await page.locator('.toast .linkbtn').count();           // 普通提示 4 秒就走了，这种要留 8 秒
    await page.waitForSelector('.toast .linkbtn', { state: 'detached', timeout: 6000 });
    out.goneAfterMs = Date.now() - t0;
    return out;
  },
  async empty_library(page, job) {
    await page.waitForSelector('.guide:not([hidden]) .empty');
    await shot(page, job, 'home-empty');
    return { guide: await page.textContent('.guide'), quickHidden: !(await page.isVisible('.quick')), overflow: await noOverflow(page) };
  },
  /* 改正文 → 历史版本里看到改之前的那版 → 恢复 → 保存 */
  async edit_body_and_versions(page, job) {
    const out = {};
    const open = async () => {
      await page.evaluate(id => editDrawer(id, () => {}), job.id);      // 抽屉平时从结果列表的“编辑”按钮打开；这里直接调同一个函数
      await page.waitForSelector('.drawer textarea.code');
    };
    const save = async () => {
      await page.click('.drawer .drawer-foot .btn.primary');
      await page.waitForSelector('.drawer', { state: 'detached' });
    };
    const history = async () => { await page.click('.drawer [data-act=history]'); };
    await open();
    out.original = await page.inputValue('.drawer textarea.code');
    await history();
    await page.waitForSelector('.drawer .empty');
    out.emptyText = await page.textContent('.drawer .empty');
    await page.click('.drawer [role=tab]:first-child');
    await page.fill('.drawer textarea.code', job.newBody);
    /* 有没保存的修改：关闭前要确认；选“继续编辑”留在抽屉里 */
    await page.click('.drawer .drawer-head .ic');
    await page.waitForSelector('.overlay .dialog');
    out.confirmText = await page.textContent('.overlay .dialog');
    out.confirmFocus = await page.evaluate(() => document.activeElement.textContent);
    await page.click('.overlay .dialog .actions .btn:first-child');
    out.stillOpen = await page.locator('.drawer').count();
    await save();

    await open();
    out.afterEdit = await page.inputValue('.drawer textarea.code');
    await history();
    await page.waitForSelector('.drawer .ver');
    out.rows = await page.locator('.drawer .ver').count();
    await page.click('.drawer .ver');
    await page.waitForSelector('.drawer .diff');
    out.del = await page.locator('.drawer .diff .del').allTextContents();      // 这一版有、现在没有的行
    out.add = await page.locator('.drawer .diff .add').allTextContents();      // 现在多出来的行
    out.barText = await page.textContent('.drawer .ver-bar');
    if (process.env.KB_SHOTS) await page.screenshot({ path: require('path').join(process.env.KB_SHOTS, 'edit-versions.png') });   // 给人看的截图，默认不存
    await page.click('.drawer [data-act=restore]');
    out.backOnForm = await page.isVisible('.drawer textarea.code');
    out.filled = await page.inputValue('.drawer textarea.code');
    await save();

    await open();
    out.afterRestore = await page.inputValue('.drawer textarea.code');
    await history();
    await page.waitForSelector('.drawer .ver');
    out.rowsAfterRestore = await page.locator('.drawer .ver').count();
    return out;
  },

  /* 存在本地的正文图片在页面上显示出来；没存下来的只给说明和原地址 */
  async image_shows(page, job) {
    const info = await page.evaluate(async id => {
      const d = await api('GET', '/v1/items/' + id);
      const box = md(d.body || d.preview, { id: d.id, assets: d.assets || {} });   // 管理页的预览和阅读区都是这样画正文的；这里直接调同一个函数
      box.id = 'probe';
      document.body.append(box);
      return { assets: Object.keys(d.assets || {}).length };
    }, job.id);
    await page.waitForFunction(() => [...document.querySelectorAll('#probe img')].every(i => i.complete));
    if (process.env.KB_SHOTS) await page.screenshot({ path: require('path').join(process.env.KB_SHOTS, 'doc-image.png') });
    return Object.assign(info, await page.evaluate(() => ({
      imgs: [...document.querySelectorAll('#probe img')].map(i => ({ src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight, alt: i.alt })),
      missing: [...document.querySelectorAll('#probe .img-missing')].map(e => ({ text: e.textContent, href: (e.querySelector('a') || {}).href || '' })),
      external: [...document.querySelectorAll('#probe img')].filter(i => !i.getAttribute('src').startsWith('/v1/items/')).length,
    })));
  },
  /* 网页里的表格转成 Markdown 存下来以后，页面上画成表格：格子里的 | 和换行都对（T33） */
  async table_shows(page, job) {
    await page.evaluate(async id => {
      const d = await api('GET', '/v1/items/' + id);
      const box = md(d.body || d.preview, { id: d.id, assets: d.assets || {} });
      box.id = 'probe';
      document.body.append(box);
    }, job.id);
    if (process.env.KB_SHOTS) await page.screenshot({ path: require('path').join(process.env.KB_SHOTS, 'doc-table.png') });
    return page.evaluate(() => ({
      rows: [...document.querySelectorAll('#probe table tr')].map(tr => [...tr.children].map(c => ({ tag: c.tagName.toLowerCase(), text: c.textContent, br: c.querySelectorAll('br').length, code: c.querySelectorAll('code').length, links: c.querySelectorAll('a').length }))),
      missing: [...document.querySelectorAll('#probe .img-missing')].map(e => e.textContent),
      text: document.querySelector('#probe').textContent,
    }));
  },
  /* 概览和系统页里“备份”那一行：已验证 / 验证没过 */
  async backup_badge(page, job) {
    const out = {};
    for (const [key, hash, mark] of [['overview', '#/admin', '备份'], ['system', '#/admin/system', '立即备份']]) {
      await page.goto(job.base + '/' + hash);
      await page.waitForFunction(m => document.querySelector('main, #app, body').textContent.includes(m), mark);
      await page.waitForTimeout(300);
      out[key] = await page.evaluate(() => ({
        badges: [...document.querySelectorAll('.badge')].map(b => [b.className, b.textContent]).filter(b => /验证/.test(b[1])),
        text: document.body.textContent,
      }));
      if (process.env.KB_SHOTS) await page.screenshot({ path: require('path').join(process.env.KB_SHOTS, `backup-${key}-${job.tag}.png`), fullPage: true });
    }
    return out;
  },

  /* 后台“查询统计”页的“模型调用”表 */
  async llm_table(page, job) {
    await page.goto(job.base + '/#/admin/stats');
    await page.waitForSelector('.llm-usage');
    if (process.env.KB_SHOTS) await page.screenshot({ path: require('path').join(process.env.KB_SHOTS, 'llm-usage.png'), fullPage: true });
    return page.evaluate(() => ({
      head: document.querySelector('.llm-usage h3').textContent,
      rows: [...document.querySelectorAll('.llm-usage tbody tr')].map(tr => [...tr.children].map(td => td.textContent)),
      empty: (document.querySelector('.llm-usage .empty') || {}).textContent || '',
      help: document.querySelector('.llm-usage p.help').textContent,
    }));
  },
};

async function main(CASES) {
  const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: job.viewport || { width: 1280, height: 800 }, colorScheme: job.scheme || 'light', hasTouch: !!job.touch, isMobile: !!job.touch });
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) errors.push('console: ' + m.text()); });
  let out;
  try {
    await login(page, job);
    out = await CASES[job.case](page, job);
  } catch (e) {
    out = { error: String(e && e.stack || e) };
    try { await page.screenshot({ path: path.join(OUT, `error-${job.case}.png`) }); } catch (e2) { /* 截不了就算了 */ }
  }
  out.pageErrors = errors;
  await browser.close();
  fs.writeFileSync(process.argv[3], JSON.stringify(out));
}
module.exports = { login, main, shot, noOverflow, OUT };
if (require.main === module) main(CASES).catch(e => { console.error(e); process.exit(1); });
