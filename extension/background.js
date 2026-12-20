/* 后台脚本：右键菜单。保存请求交给中心机处理，这里负责提交、等结果、在工具栏图标的角标上给出反馈。
   不申请通知权限：结果只靠角标和悬停文字；角标还在时点图标，弹窗顶部会显示“刚才：……”。 */
'use strict';
if (typeof importScripts === 'function') importScripts('lib.js');   // Chromium 的后台是 service worker；Firefox 由清单按顺序加载 lib.js

const MENUS = [
  ['kb-page', '保存此页面到知识库', 'page'],
  ['kb-page-link', '只收藏此页面的网址', 'page'],
  ['kb-selection', '保存选中的内容到知识库', 'selection'],
  ['kb-link', '保存此链接到知识库（抓全文）', 'link'],
  ['kb-link-only', '只收藏此链接的网址', 'link'],
  ['kb-image', '保存图片到知识库', 'image'],
];
const IDLE_TITLE = '保存到知识库';
const COLORS = { work: '#6b6a65', ok: '#18794e', warn: '#9a6100', bad: '#c22f2f' };

function buildMenus() {
  chrome.contextMenus.removeAll(() => { for (const [id, title, ctx] of MENUS) chrome.contextMenus.create({ id, title, contexts: [ctx] }, () => void chrome.runtime.lastError); });
}
chrome.runtime.onInstalled.addListener(details => {
  buildMenus();
  if (details.reason === 'install') chrome.runtime.openOptionsPage();
});
chrome.runtime.onStartup.addListener(buildMenus);        // 浏览器重开后菜单偶尔会丢（停用再启用、换了配置目录）：每次启动重建一遍（0.3.6）

/* 角标。level：work（处理中，一直留着）、ok（4 秒）、warn 和 bad（15 秒）。同时记下来给弹窗用。
   “处理中”最多留 WORK_MAX：等结果的时候后台脚本被浏览器停掉的话，没有人来把“…”换掉（0.3.5）。
   三道保险：等的时候每一轮碰一下扩展接口（不容易被停）；到时间了自己换成提醒；真被停了，下次醒来或打开弹窗时收拾。 */
const WORK_MAX = 240000;
const STALE_TEXT = '上一次保存没有等到结果：中心机可能还在处理，到知识库网页里看';
const timers = new Map();
async function badge(tabId, level, text) {
  const opt = tabId == null ? {} : { tabId };
  clearTimeout(timers.get(tabId));
  try {
    await chrome.action.setBadgeBackgroundColor({ color: COLORS[level], ...opt });
    await chrome.action.setBadgeText({ text: level === 'work' ? '…' : level === 'ok' ? '✓' : '!', ...opt });
    await chrome.action.setTitle({ title: text || IDLE_TITLE, ...opt });
  } catch (e) { /* 标签页已经关了 */ }
  const stay = level === 'work' ? 0 : level === 'ok' ? 4000 : 15000;
  await chrome.storage.session.set({ last: { tabId: tabId == null ? null : tabId, level, text, at: Date.now(), until: stay ? Date.now() + stay : Date.now() + 600000 } });
  if (!stay) timers.set(tabId, setTimeout(() => badge(tabId, 'warn', STALE_TEXT), WORK_MAX));
  if (stay) timers.set(tabId, setTimeout(async () => {
    try { await chrome.action.setBadgeText({ text: '', ...opt }); await chrome.action.setTitle({ title: IDLE_TITLE, ...opt }); } catch (e) { /* 同上 */ }
  }, stay));
}

/* 后台脚本刚醒来：上一次留下的“处理中”没有人管了（那次的脚本已经被停掉），换成提醒 */
async function sweepStale() {
  try {
    const last = (await chrome.storage.session.get('last')).last;
    if (last && last.level === 'work' && Date.now() - (last.at || 0) > 30000) await badge(last.tabId, 'warn', STALE_TEXT);
  } catch (e) { /* 存储读不了：不管 */ }
}
sweepStale();

const isWeb = u => /^https?:/.test(u || '');
async function inject(tabId, func, args, frameId) {
  const target = frameId ? { tabId, frameIds: [frameId] } : { tabId };
  const [{ result }] = await chrome.scripting.executeScript({ target, func, args: args || [] });
  return result;
}

/* 右键菜单和快捷键的每次动作一个键。连不上时自动再发一次，用同一个键：第一次其实到了的话，中心机不会存两遍 */
async function addOnce(cfg, body) {
  const key = KB.newKey();
  try { return await KB.api('POST', '/v1/add', body, cfg, key); }
  catch (e) { if (!e.network) throw e; }
  await new Promise(r => setTimeout(r, 1500));
  return KB.api('POST', '/v1/add', body, cfg, key);
}

/* 提交一个要排队处理的请求，等到有结果。返回 {level, text}。 */
async function submit(cfg, body, what, tabId, working) {
  const { job } = await addOnce(cfg, body);
  await badge(tabId, 'work', working || '已提交，中心机正在处理');
  const r = await KB.waitJob(cfg, job, 150, () => chrome.runtime.getPlatformInfo());   // 碰一下扩展接口：等的时候不被当成空闲
  if (!r) return { level: 'ok', text: what + '已提交，中心机还在处理，结果请到知识库网页里看' };
  const [label, cls] = KB.STATUS[r.status] || [r.status, 'info'];
  const level = cls === 'ok' ? 'ok' : cls === 'bad' ? 'bad' : 'warn';
  if (r.status === 'archived') return { level, text: what + '已入库' + (r.category && !r.category.startsWith('_') ? ' · 分类 ' + r.category : ''), result: r };
  if (r.status === 'failed') return { level, text: '保存失败：' + (r.error || [].concat(r.reasons || []).join('；') || '中心机没有给出原因'), result: r };
  const next = r.status === 'blocked_sensitive' ? '。点图标去处理' : r.status === 'review' ? '。点图标去确认' : '';
  return { level, text: label + next, result: r };
}

async function saveLink(cfg, link, page) {
  const res = await addOnce(cfg, KB.linkBody(cfg, link, '', page));
  if (res.added) return { level: 'ok', text: '网址已收藏' + (res.job ? '，简介和标签稍后补上' : ''), job: res.job || '' };
  if (res.duplicate) return { level: 'warn', text: '这个网址已经收藏过' };
  return { level: 'bad', text: '保存失败：这不是一个能收藏的网址' };
}

async function saveImage(cfg, info, tab) {
  const src = info.srcUrl || '';
  if (!isWeb(src) && !src.startsWith('data:image/')) throw new Error('这张图片取不到（不是网页地址）');
  const origin = isWeb(tab && tab.url) ? { origin_url: tab.url, origin_title: (tab.title || '').slice(0, 200) } : {};
  const me = await KB.api('GET', '/v1/me', undefined, cfg);
  const max = (me.max_upload_mb || 30) * 1024 * 1024;
  let got = { error: 'fetch' };
  try { if (tab && tab.id != null) got = await inject(tab.id, KB.grabImage, [src, max], info.frameId) || got; } catch (e) { /* 页面不让注入：退回让中心机抓 */ }
  if (got.error === 'too_big') throw new Error('图片太大，超过了中心机的上传上限（' + (me.max_upload_mb || 30) + ' MB）');
  let body;
  if (!got.error) body = { filename: got.filename, content_b64: got.content_b64, ...origin, async: true };
  else if (isWeb(src)) body = { url: src, ...origin, async: true };                       // 页面里读不到：让中心机自己去抓
  else throw new Error('这张图片取不到');
  const out = await submit(cfg, body, '图片', tab && tab.id, '已收下，正在识别文字');
  return { ...out, via: got.error ? 'hub' : 'page' };
}

/* 每个菜单项的处理。单独成函数是为了能在自动化测试里直接调用（右键菜单点不到）。返回 {level, text}。 */
async function handleMenu(id, info, tab) {
  const tabId = tab && tab.id;
  let out;
  try {
    const cfg = await KB.config();
    if (!cfg.url || !cfg.token) throw Object.assign(new Error('还没有设置中心机地址和令牌'), { setup: true });
    await badge(tabId, 'work', '正在保存…');
    if (id === 'kb-link') {
      if (!isWeb(info.linkUrl)) throw new Error('这个链接不是网页地址');
      out = await submit(cfg, { url: info.linkUrl, async: true }, '链接', tabId);
    } else if (id === 'kb-link-only') {
      if (!isWeb(info.linkUrl)) throw new Error('这个链接不是网页地址');
      let title = '';
      try { title = await inject(tabId, KB.linkText, [info.linkUrl], info.frameId) || ''; } catch (e) { /* 没有标题时中心机会自己去取 */ }
      out = await saveLink(cfg, { url: info.linkUrl, title, note: '' }, null);
    } else if (id === 'kb-image') {
      out = await saveImage(cfg, info, tab);
    } else if (id === 'kb-page-link') {
      if (!tab || !isWeb(tab.url)) throw new Error('这个页面不能保存');
      let page = null;
      try { page = await inject(tabId, KB.capture); } catch (e) { /* 读不到页面内容：只存地址和标题 */ }
      out = await saveLink(cfg, { url: page ? page.url : tab.url, title: (page ? page.title : tab.title) || '', note: '' }, page);
    } else if (id === 'kb-page' || id === 'kb-selection') {
      if (!tab || !isWeb(tab.url)) throw new Error('这个页面不能保存');
      let page = null;
      try { page = await inject(tabId, KB.capture); } catch (e) { /* 浏览器不让扩展读这个页面 */ }
      /* 选中的内容在内嵌的框架里（0.3.6）：顶层页面看不到它，到那个框架里再取一次；还取不到就用浏览器给的纯文字 */
      let picked = page ? { html: page.selectionHtml, chars: page.selectionChars, norm: page.codeNormalized === true } : { html: '', chars: 0, norm: false };
      if (id === 'kb-selection' && !picked.html && info.frameId) {
        try { const sub = await inject(tabId, KB.capture, [], info.frameId); if (sub && sub.selectionHtml) picked = { html: sub.selectionHtml, chars: sub.selectionChars, norm: sub.codeNormalized === true }; } catch (e) { /* 框架不让读 */ }
      }
      if (id === 'kb-selection' && !picked.html && (info.selectionText || '').trim()) {
        const text = info.selectionText.trim(), esc = t => t.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
        picked = { html: text.split(/\n+/).map(l => '<p>' + esc(l) + '</p>').join(''), chars: text.length, norm: false };
      }
      const part = id === 'kb-selection' && !!picked.html;
      /* 读不到内容的页面、浏览器自己打开的文件（PDF 等）：只把地址交给中心机，让它自己去取（0.3.6；以前直接报错，或者存下一个空壳） */
      if (!part && (!page || (page.contentType && !/html|xml/i.test(page.contentType)))) {
        out = await submit(cfg, { url: tab.url, async: true }, '页面', tabId, '已提交，中心机自己去取这个页面');
        await badge(tabId, out.level, out.text);
        return { ...out, via: 'hub' };
      }
      const title = page ? page.title : (tab.title || ''), url = page ? page.url : tab.url;
      const html = part ? KB.wrapSelection(title, picked.html) : page.html;
      if (KB.bytes(html) > 1024 * 1024) {                // 大页面先问一下上限（0.3.5；以前右键存不查，传完才被拒）。小的不多问这一次
        const me = await KB.api('GET', '/v1/me', undefined, cfg);
        if (KB.bytes(html) > (me.max_upload_mb || 30) * 1024 * 1024) throw new Error(`这个页面太大，超过了中心机的上传上限（${me.max_upload_mb || 30} MB）。可以右键“只收藏此页面的网址”，或者先选中要存的部分`);
      }
      out = await submit(cfg, { url, title, async: true, selection: part, code_normalized: part ? picked.norm : page.codeNormalized === true,
        html }, part ? `选中的 ${picked.chars} 个字` : '页面', tabId);
      if (page && page.codePartial && !part && out.level !== 'bad') out = { ...out, level: 'warn', text: out.text + '。' + KB.PARTIAL };
    } else throw new Error('不认识的菜单项 ' + id);
  } catch (e) {
    out = { level: 'bad', text: '保存失败：' + e.message, setup: !!e.setup };
    if (e.setup) chrome.runtime.openOptionsPage();
  }
  await badge(tabId, out.level, out.text);
  return out;
}

chrome.contextMenus.onClicked.addListener((info, tab) => { handleMenu(info.menuItemId, info, tab); });

/* ---------- 调出输入框：一个 720×520 的小窗口，加载 <中心机>/?mini=1（docs/07 的 4.5） ----------
   已经开着就把它带到前面，不开第二个。窗口 id 记在 storage.session 里：后台脚本随时会被浏览器停掉。
   扩展只负责把窗口调到前面，不往页面里发消息；全选输入框是页面在窗口得到焦点时自己做的。 */
async function openInput() {
  const cfg = await KB.config();
  if (!cfg.url) { chrome.runtime.openOptionsPage(); return { opened: false, setup: true }; }
  const store = chrome.storage.session || chrome.storage.local;
  const { inputWindow } = await store.get('inputWindow');
  if (inputWindow != null) {
    try { await chrome.windows.update(inputWindow, { focused: true }); return { opened: false, id: inputWindow }; } catch (e) { /* 已经关了：重新开 */ }
  }
  const win = await chrome.windows.create({ url: cfg.url + '/?mini=1', type: 'popup', width: 720, height: 520, focused: true });
  await store.set({ inputWindow: win.id });
  return { opened: true, id: win.id };
}
/* 快捷键。save-selection：有选中的存选中的，没有就存整页（和右键“保存选中的内容”是同一条路）。 */
async function handleCommand(name, tab) {
  if (name === 'open-input') return openInput();
  if (name === 'save-selection') {
    if (!tab) [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    return handleMenu('kb-selection', {}, tab);
  }
  return null;
}
chrome.commands.onCommand.addListener((name, tab) => { handleCommand(name, tab); });
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg || msg.type !== 'open-input' || sender.id !== chrome.runtime.id) return false;
  openInput().then(reply, e => reply({ error: e.message }));
  return true;
});
