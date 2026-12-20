'use strict';
const $ = id => document.getElementById(id);
const HINTS = {
  article: '把你现在看到的页面内容发给中心机，清洗后全文存档。需要登录才能看的页面也能存。',
  link: '只存链接，不存全文。会带上标题和开头 1500 字，让模型写一句简介、打 3 到 6 个标签。',
  linkPlain: '只存链接和标题，不存全文。',
};
const ICON = { ok: 'okc', warn: 'alert', bad: 'badc', info: 'info' };
let cfg, tab, page = null, mode = 'article', articleOff = false, readOnly = false, busy = false;

function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (k.startsWith('on')) n.addEventListener(k.slice(2), v); else if (v != null && v !== false) n.setAttribute(k, v === true ? '' : v); }
  n.append(...kids.filter(k => k != null && k !== ''));
  return n;
}
const settings = () => chrome.runtime.openOptionsPage();
const button = (text, fn) => el('button', { class: 'btn', type: 'button', onclick: fn }, text);
const outLink = (text, href) => el('a', { class: 'btn', href, target: '_blank', rel: 'noopener' }, text);

/* 一个信息块 .msg：左边图标，右边一句结论和几行说明。cls 为 work 时图标是转圈、结论不加粗。 */
function block(cls, title, lines, icon) {
  return el('div', { class: 'msg ' + (cls === 'work' ? 'info' : cls), role: cls === 'bad' ? 'alert' : 'status' },
    cls === 'work' ? el('span', { class: 'spinner' }) : KB.icon(icon || ICON[cls] || 'info', ''),
    el('div', { class: 'body' }, el(cls === 'work' ? 'span' : 'b', {}, title), ...(lines || []).filter(Boolean).map(x => el('small', {}, x))));
}
function fill(box, cls, title, lines, actions, icon) {
  box.hidden = false;
  box.replaceChildren(...[block(cls, title, lines, icon), (actions || []).filter(Boolean).length ? el('div', { class: 'actions' }, ...actions.filter(Boolean)) : null].filter(Boolean));     // replaceChildren(null) 会画出“null”四个字
}
/* 说明块：这一页为什么不能存、现在能做什么。 */
function notice(text, cls, ...actions) { fill($('notice'), cls || 'info', text, [], actions); }
/* 结果块：提交之后的进度和结果。 */
function result(cls, title, lines, actions, icon) { fill($('result'), cls, title, lines, actions, icon); }

const selecting = () => !!(page && page.selectionHtml && $('selOnly').checked);
const kind = () => selecting() ? 'selection' : mode;
function refresh() {
  const k = kind(), link = k === 'link';
  $('modeArticle').setAttribute('aria-pressed', String(mode === 'article')); $('modeLink').setAttribute('aria-pressed', String(mode === 'link'));
  $('modeArticle').disabled = articleOff;
  $('modeHint').textContent = mode === 'link' ? (cfg.describe ? HINTS.link : HINTS.linkPlain) : HINTS.article;
  $('title').hidden = link; $('titleInput').hidden = !link;
  $('icon').hidden = !(link && $('icon').dataset.ok);
  $('articleFields').hidden = link; $('articleOptions').hidden = link; $('linkFields').hidden = !link;
  $('more').hidden = k === 'selection';
  $('save').textContent = k === 'selection' ? '保存选中内容' : link ? '存为网址' : '保存';
  $('save').disabled = readOnly || busy;       // 正在提交时换方式、改选项，按钮不能跟着亮回来（0.3.9）
}
function setMode(m, remember) {
  mode = m === 'link' || articleOff ? 'link' : 'article'; idemKey = '';
  if (remember) chrome.storage.local.set({ mode });
  refresh();
}

async function showLast() {
  let last = (await chrome.storage.session.get('last')).last;
  if (last && last.level === 'work' && Date.now() - (last.at || 0) > 240000) {       // “处理中”挂了四分钟：后台脚本多半被浏览器停了，这里收拾（0.3.5）
    last = { ...last, level: 'warn', text: '上一次保存没有等到结果：中心机可能还在处理，到知识库网页里看', until: Date.now() + 15000 };
    try { await chrome.storage.session.set({ last }); await chrome.action.setBadgeText({ text: '', ...(last.tabId == null ? {} : { tabId: last.tabId }) }); } catch (e) { /* 标签页关了 */ }
  }
  if (!last || last.until < Date.now() || (last.tabId != null && tab && last.tabId !== tab.id)) return;
  $('last').replaceWith(Object.assign(block(last.level, '刚才：' + last.text), { id: 'last' }));
}

async function init() {
  KB.decorate();
  $('settings').addEventListener('click', settings);
  for (const ev of ['input', 'change']) $('form').addEventListener(ev, () => { idemKey = ''; });      // 表单改过：算一次新的提交
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') window.close();
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !$('form').hidden && !$('save').disabled) { e.preventDefault(); $('form').requestSubmit(); }
  });
  if (/Mac|iPhone|iPad/.test(navigator.platform || '')) { const k = document.querySelector('.foot .help kbd'); if (k) k.textContent = '⌘'; }
  cfg = await KB.config();
  const forced = new URLSearchParams(location.search).get('tab');          // 只用于自动化测试
  try { tab = forced ? await chrome.tabs.get(Number(forced)) : (await chrome.tabs.query({ active: true, currentWindow: true }))[0]; } catch (e) { tab = null; }
  if (!cfg.url || !cfg.token) return notice('还没有设置中心机地址和令牌。', 'warn', button('去设置', settings));
  $('open').href = cfg.url + '/'; $('open').hidden = false;
  $('input').hidden = false;
  $('input').addEventListener('click', async () => { try { await chrome.runtime.sendMessage({ type: 'open-input' }); } catch (e) { /* 后台脚本没应答：窗口多半已经开了 */ } window.close(); });
  await showLast();
  if (!tab || !/^https?:/.test(tab.url || '')) return notice('这个页面不能保存：只支持 http 和 https 的网页。浏览器自己的页面和扩展商店不允许扩展读取。');
  $('title').textContent = tab.title || tab.url; $('titleInput').value = tab.title || ''; $('url').textContent = tab.url;
  $('pageBox').hidden = false; $('form').hidden = false;
  $('modeArticle').addEventListener('click', () => setMode('article', true));
  $('modeLink').addEventListener('click', () => setMode('link', true));
  $('selOnly').addEventListener('change', refresh);
  $('form').addEventListener('submit', save);
  setMode(cfg.mode, false);
  $('note').focus();
  try {
    const me = await KB.api('GET', '/v1/me', undefined, cfg);
    cfg.maxBytes = (me.max_upload_mb || 30) * 1024 * 1024;
    if (Array.isArray(me.case_sensitive_tags)) cfg.exactTags = me.case_sensitive_tags;     // T44：认标签和服务器一样
    for (const c of me.categories || []) {
      if (c.name[0] === '_') continue;                 // 内置的（网址、备忘、合集）不是能选的分类
      $('category').append(el('option', { value: c.name }, c.name + (c.local_only ? '（仅本地）' : '')));
    }
    if (me.scope === 'read') { readOnly = true; refresh(); notice('这个令牌是只读的，不能保存。在中心机上生成一个能写的令牌（kb token add 设备名 --scope write），填到设置里。', 'warn', button('去设置', settings)); }
  } catch (e) {
    readOnly = true; refresh();
    notice(e.message + (e.network ? '。先看中心机是不是开着、这台设备连不连得上它；地址换过的话到设置里重新保存一次。' : ''), 'bad', e.status === 401 || e.network ? button('检查设置', settings) : null);
  }
  try {
    const [{ result: got }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: KB.capture });
    page = got;
    if (page.contentType && !/html|xml/i.test(page.contentType)) {       // 浏览器自己打开的文件（PDF 等）：没有网页内容可取，交给中心机按地址去取（0.3.6）
      page = null;
      if (!readOnly) notice('这是浏览器直接打开的文件，不是网页。保存时只把地址交给中心机，由它自己去取内容。', 'info');
      return setMode(mode, false);
    }
    if (page.codePartial && !page.selectionHtml && !readOnly) notice(KB.PARTIAL, 'warn');
    if (page.icon) { const img = $('icon'); img.addEventListener('load', () => { img.dataset.ok = '1'; refresh(); }); img.src = page.icon; }
    if (page.selectionHtml) {
      $('selRow').hidden = false; $('selOnly').checked = true;
      $('selInfo').textContent = `已选中 ${page.selectionChars} 个字。存成一条节选，记下它来自哪个页面。`;
      $('selQuote').textContent = page.selectionPreview || '';
    }
  } catch (e) {
    page = null;
    /* 网页地址而读不到（Firefox 自带的 PDF 查看器等）：和右键一样，把地址交给中心机去取，不是只能收藏网址（0.3.8） */
    if (/^https?:/i.test(tab.url || '')) { if (!readOnly) notice('读不到这个页面的内容（浏览器不允许扩展访问它）。保存时只把地址交给中心机，由它自己去取内容。', 'info'); }
    else { articleOff = true; if (!readOnly) notice('读不到这个页面的内容（浏览器不允许扩展访问它），只能存为网址。', 'warn'); }
  } finally { pageRead(); }
  setMode(mode, false);
}

function describeLink(res, topic) {
  const lines = ['主题：' + (topic || '未分组')];
  if (res.summary) lines.push('简介：' + res.summary);
  if ((res.tags || []).length) lines.push('标签：' + res.tags.join('、'));
  return lines;
}
async function saveLink() {
  const topic = $('topic').value.trim();
  const link = { url: page ? page.url : tab.url, title: $('titleInput').value.trim().slice(0, 200), note: $('note').value.trim().slice(0, 300) };
  const tags = KB.splitTags($('linkTags').value, cfg.exactTags);   // 你填的标签排在前面，模型给的补在后面
  if (tags.length) link.tags = tags;
  const res = await KB.api('POST', '/v1/add', KB.linkBody(cfg, link, topic, page), cfg, idemKey);
  $('form').hidden = true;
  if (!res.added && !res.duplicate) $('form').hidden = false;      // 没存成：填的东西留着，不用重新打开弹窗（0.3.9）
  if (!res.added) return result(res.duplicate ? 'info' : 'bad', res.duplicate ? '这个网址已经收藏过' : '保存失败', res.duplicate ? ['没有重复保存。'] : ['这不是一个能收藏的网址。']);
  result('ok', '网址已收藏', describeLink({ tags }, topic).concat(res.job ? ['正在写简介和标签…'] : []), [outLink('打开知识库', cfg.url + '/')]);
  if (!res.job) return;
  let info = null;
  try { info = await KB.waitJob(cfg, res.job, 60); } catch (e) { /* 链接已经存好，简介补不上不算失败 */ }
  result('ok', '网址已收藏', describeLink(info && (info.tags || []).length ? info : Object.assign({}, info, { tags }), topic).concat(info && info.summary ? [] : ['简介没有写出来，之后可以在知识库里补。']), [outLink('打开知识库', cfg.url + '/')]);
}

async function saveArticle(part) {
  const body = { async: true, note: $('note').value.trim(), category: $('category').value, tags: $('tags').value.trim(), private: $('private').checked, later: $('later').checked };
  if (!part && ($('linkOnly').checked || !page)) body.url = tab.url;
  else {
    body.url = page.url; body.title = page.title;
    body.selection = part;                                      // 选中的一段单独成篇，不覆盖这个网址的整页文档
    body.html = part ? KB.wrapSelection(page.title, page.selectionHtml) : page.html;
    body.code_normalized = page.codeNormalized === true;        // 代码块已经在页面里取成纯文本，中心机直接采用
    if (KB.bytes(body.html) > (cfg.maxBytes || 30 * 1024 * 1024)) {
      $('result').hidden = true;
      return notice('这个页面太大，超过了中心机的上传上限。可以改存为网址，或者先选中要存的部分再点图标。', 'bad', button('改存为网址', () => { $('notice').hidden = true; setMode('link', false); }));
    }
  }
  const { job } = await KB.api('POST', '/v1/add', body, cfg, idemKey);
  $('form').hidden = true;
  result('work', '已提交，中心机正在处理', ['可以关掉这个窗口，不影响处理。']);
  const r = await KB.waitJob(cfg, job, 200);
  if (!r) return result('info', '处理时间较长', ['结果请到知识库网页里查看。'], [outLink('打开知识库', cfg.url + '/')]);
  const [label, cls] = KB.STATUS[r.status] || [r.status, 'info'];
  const lines = [r.title, r.category && !r.category.startsWith('_') ? '分类：' + r.category : '', (r.tags || []).length ? '标签：' + [].concat(r.tags).join('、') : '', [].concat(r.reasons || []).join('；'), r.error];
  const actions = r.status === 'archived' ? [outLink('在知识库里打开', cfg.url + '/')]
    : r.status === 'review' ? [outLink('去确认', cfg.url + '/#/admin/pending')]
    : r.status === 'blocked_sensitive' ? [outLink('去处理', cfg.url + '/#/admin/pending')]
    : r.status === 'failed' ? [button('重试', () => { $('result').hidden = true; $('form').requestSubmit(); }), button('检查设置', settings)] : [];
  result(cls, label, lines, actions, r.status === 'blocked_sensitive' ? 'shield' : '');
  if (r.status === 'failed') { $('form').hidden = false; $('save').disabled = readOnly; }      // 失败时表单内容保留
}

/* 点一次“保存”生成一个键；没成功、表单也没改就再点（或点“重试”），沿用同一个 */
let idemKey = '';
/* 页面内容取完之前点了保存：等它取完。以前这时只发网址，要登录的页面存成登录墙，选中的文字也丢了（0.3.11）。 */
let pageRead; const pageReady = new Promise(r => { pageRead = r; });
async function save(e) {
  e.preventDefault();
  if (readOnly || busy) return;
  busy = true; $('save').disabled = true;
  await pageReady;
  busy = false;
  if (readOnly) return;
  const k = kind();
  idemKey = idemKey || KB.newKey();
  busy = true; $('save').disabled = true; $('notice').hidden = true;
  result('work', '正在提交…');
  try {
    if (k === 'link') await saveLink(); else await saveArticle(k === 'selection');
    idemKey = '';
  } catch (err) {
    result('bad', '保存失败', [err.message], [button('重试', () => { $('result').hidden = true; $('form').requestSubmit(); }), button('检查设置', settings)]);
    $('form').hidden = false;
  }
  busy = false;
  if (!$('form').hidden) $('save').disabled = readOnly;
}
init();
