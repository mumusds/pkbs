/* kb 网页入口。没有第三方依赖；所有来自文档的内容都按纯文本写入页面，不解析 HTML。 */
'use strict';

const $app = document.getElementById('app');
/* mini：扩展调出的小窗口（地址带 ?mini=1）。页面加载时读一次，之后换路由不丢（07 的 4.5，design/SPEC.md 5.5）。 */
const state = { me: null, cleanup: [], open: new Set(), unsaved: new Set(), share: null, installPrompt: null, mini: new URLSearchParams(location.search).get('mini') === '1' };
if (state.mini) document.documentElement.classList.add('mini');
const STATUS = {
  archived: ['已入库', 'ok'], review: ['待确认', 'warn'], failed: ['失败', 'bad'], blocked_private: ['私密未处理', 'private'],
  blocked_sensitive: ['已拦下', 'warn'], removed: ['已删除', ''],
  unchanged: ['已存在', ''], duplicate: ['内容重复', ''], gone: ['已失效', 'bad'], rejected: ['已丢弃', ''],
  queued: ['排队中', ''], running: ['处理中', 'info'], done: ['完成', 'ok'],
};
const KIND = { web: '网页', html: '网页', pdf: 'PDF', image: '图片', docx: 'Word', txt: '文本', md: '笔记', repo: '开源', collection: '清单', memo: '备忘', link: '网址' };
/* 图标：和 design/build/lib.mjs 是同一套路径，24 格、线宽由 .i 这个类定 */
const ICON = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.6-1.7"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3A4 4 0 0 0 13 5.3l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.500s-1 6-3.5 8.500c-2.5-2.5-3.5-5.5-3.5-8.500s1-6 3.5-8.500z"/>',
  code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
  file: '<path d="M7 3.500h7l4 4V20a.5.5 0 0 1-.5.5h-10.500a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5zM14 3.500V8h4M9.5 12.500h5M9.5 16h5"/>',
  memo: '<path d="M5 4.500h14v10l-5 5H5zM19 14.500h-5v5"/>',
  later: '<path d="M7 4h10v16l-5-3.500L7 20z"/>',
  import: '<path d="M12 4v10m0 0-4-4m4 4 4-4M5 16v3.500h14V16"/>',
  history: '<path d="M4.5 12a7.5 7.5 0 1 0 2.3-5.400M4 5v4h4M12 8v4l2.5 2"/>',
  trash: '<path d="M5 7h14M10 7V4.500h4V7M7 7l.8 12.500h8.400L17 7M10.5 10.500v6M13.5 10.500v6"/>',
  more: '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>',
  copy: '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6a1.5 1.5 0 0 0-1.5-1.500h-8A1.5 1.5 0 0 0 5 6v8.500A1.5 1.5 0 0 0 6.5 16H8"/>',
  ext: '<path d="M14 5h5v5M19 5l-8 8M11 6H6.500A1.5 1.5 0 0 0 5 7.500v10A1.5 1.5 0 0 0 6.5 19h10a1.5 1.5 0 0 0 1.5-1.500V13"/>',
  eye: '<path d="M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.500S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  tag: '<path d="M4 4.500h7l9 9-7 7-9-9zM8 8.500h.01"/>',
  sliders: '<path d="M5 7h8M18 7h1M5 12h2M11 12h8M5 17h6M16 17h3"/><circle cx="15.5" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="13.5" cy="17" r="2"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 17.500h2"/>',
  keyboard: '<rect x="3" y="6.5" width="18" height="11" rx="2"/><path d="M7 10.500h.01M11 10.500h.01M15 10.500h.01M8 14h8"/>',
  sun: '<circle cx="12" cy="12" r="3.5"/><path d="M12 3.500v2M12 18.500v2M3.5 12h2M18.5 12h2M6 6l1.4 1.400M16.6 16.6 18 18M6 18l1.4-1.400M16.6 7.4 18 6"/>',
  logout: '<path d="M10 5H6.500A1.5 1.5 0 0 0 5 6.500v11A1.5 1.5 0 0 0 6.5 19H10M14 8l4 4-4 4M18 12H9.5"/>',
  shield: '<path d="M12 3.5 5 6v5.500c0 4.2 2.9 7.4 7 9 4.1-1.6 7-4.8 7-9V6z"/>',
  alert: '<path d="M12 4 2.8 19.500h18.400zM12 10v4.500M12 17.200h.01"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.500M12 7.800h.01"/>',
  okc: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.200l2.8 2.8 5.2-6"/>',
  badc: '<circle cx="12" cy="12" r="8.5"/><path d="M9 9l6 6M15 9l-6 6"/>',
  image: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="m5 17 4.5-4.5 3.5 3.5 2.5-2.5 4 4"/>',
  upload: '<path d="M12 15V5m0 0-4 4m4-4 4 4M5 16v3.500h14V16"/>',
  refresh: '<path d="M19 6v4.500h-4.500M5 18v-4.500h4.500M18.5 10.500A7 7 0 0 0 6.2 8.200M5.5 13.500a7 7 0 0 0 12.3 2.3"/>',
  merge: '<path d="M6 4v16M6 9a5 5 0 0 0 5 5h7M15 11l3 3-3 3"/>',
  home: '<path d="M4 11.5 12 4.500l8 7M6.5 10v9.500h11V10"/>',
  inbox: '<path d="M4 13.5 6.5 5h11l2.5 8.500V19H4zM4 13.500h4.500a3.5 3.5 0 0 0 7 0H20"/>',
  list: '<path d="M8.5 7h11M8.5 12h11M8.5 17h11M4.5 7h.01M4.5 12h.01M4.5 17h.01"/>',
  chart: '<path d="M5 19v-9M10 19V5M15 19v-6M20 19V8"/>',
  key: '<circle cx="8" cy="15.5" r="3.5"/><path d="M10.5 13 19 4.500M15.5 8l2.5 2.5"/>',
  server: '<rect x="4" y="5" width="16" height="6" rx="1.5"/><rect x="4" y="13" width="16" height="6" rx="1.5"/><path d="M7.5 8h.01M7.5 16h.01"/>',
  folder: '<path d="M4 7a1.5 1.5 0 0 1 1.5-1.500h4l2 2h7A1.5 1.5 0 0 1 20 9v8.500a1.5 1.5 0 0 1-1.5 1.500h-13A1.5 1.5 0 0 1 4 17.500z"/>',
  activity: '<path d="M3.5 12h4l2.5-6.5 4 13 2.5-6.500h4"/>',
  star: '<path d="M12 4l2.4 5 5.4.7-4 3.8 1 5.4-4.8-2.6-4.8 2.6 1-5.4-4-3.8 5.4-.7z"/>',
  monitor: '<rect x="3.5" y="5" width="17" height="11.5" rx="1.5"/><path d="M9 20h6M12 16.500V20"/>',
  spark: '<path d="M11 4l1.7 4.800L17.5 10.500l-4.8 1.700L11 17l-1.7-4.800L4.5 10.500l4.8-1.700zM18.5 15l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>',
};
const CMD_ICON = { 开源: 'code', 网页: 'globe', 网址: 'link', 笔记: 'file', 备忘: 'memo', 提醒: 'bell', 待看: 'later', 加密: 'lock', 导入: 'import', 最近: 'history', 回顾: 'spark' };

/* ---------- 基础工具 ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'style') el.style.cssText = v;      // 通过 CSSOM 设置，符合页面的内容安全策略
    else if (k === 'value') el.value = v;
    else if (k === 'checked' || k === 'disabled' || k === 'hidden' || k === 'selected') el[k] = !!v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
function icon(name, cls) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'i' + (cls ? ' ' + cls : '')); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = ICON[name] || '';
  return svg;
}
/* 图形标：蓝底圆角方块里的 p（出处 design/build/brand.mjs） */
function brandMark(size) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'mark'); svg.setAttribute('viewBox', '0 0 32 32'); svg.setAttribute('width', size || 24); svg.setAttribute('height', size || 24); svg.setAttribute('aria-hidden', 'true');
  svg.innerHTML = '<rect width="32" height="32" rx="8" fill="var(--accent)"/><g fill="none" stroke="var(--on-accent)" stroke-width="3.2" stroke-linecap="round"><path d="M10.5 9.5V26"/><circle cx="17" cy="14.5" r="6.5"/></g><circle cx="17" cy="14.5" r="2.1" fill="var(--on-accent)"/>';
  return svg;
}
/* 横幅：页面里常驻的提示。kids 之后可以再跟一个按钮 */
function banner(cls, body, btn) {
  return h('div', { class: 'banner ' + cls, role: cls === 'bad' ? 'alert' : 'status' }, icon({ bad: 'alert', warn: 'alert', ok: 'okc', info: 'info' }[cls] || 'info'), h('div', { class: 'body' }, body), btn || null);
}
function note(cls, ...kids) { return banner(cls, kids); }
function empty(ic, title, text, btn, cls) { return h('div', { class: 'empty' + (cls ? ' ' + cls : '') }, ic ? icon(ic) : null, h('b', {}, title), text ? h('p', {}, text) : null, btn || null); }
function loading(text) { return h('div', { class: 'loading-line' }, h('span', { class: 'spinner' }), text || '读取中…'); }
/* 骨架屏：整块内容还没到时占位，内容到了不会整体跳一下 */
function skeleton(n) {
  return h('div', { class: 'skel-list', 'aria-busy': 'true', 'aria-label': '读取中' }, Array.from({ length: n || 3 }, () =>
    h('div', {}, h('span', { class: 'skel title' }), h('span', { class: 'skel w30' }), h('span', { class: 'skel w80' }))));
}
function skelRows(n) { return h('div', { class: 'card-pad stack', 'aria-busy': 'true', 'aria-label': '读取中' }, Array.from({ length: n || 4 }, (_, i) => h('span', { class: 'skel ' + ['w80', 'w60', 'w80', 'w30'][i % 4] }))); }
function statusName(s) { return (STATUS[s] || ['其他状态'])[0]; }
function badge(status) {
  const [label, cls] = STATUS[status] || ['其他状态', ''];      // 不认识的状态不把英文代号露给人
  return h('span', { class: 'badge ' + cls }, status === 'running' ? h('span', { class: 'spinner' }) : h('span', { class: 'dot' }), label);
}
/* idem：重复提交的键，只有 POST /v1/add、/v1/reminders、/v1/vault/items 认它。同一次提交重发时用同一个，服务器不会做两遍 */
const IDEM_PATHS = ['/v1/add', '/v1/reminders', '/v1/vault/items'];
const newIdem = () => (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 14));
async function api(method, path, body, idem, signal) {
  let r;
  const headers = { 'Content-Type': 'application/json', 'X-KB-Request': '1' };
  if (idem && method === 'POST' && IDEM_PATHS.includes(path)) headers['Idempotency-Key'] = idem;
  try {
    r = await fetch(path, { method, credentials: 'same-origin', headers, signal,
      body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) { throw Object.assign(new Error(signal && signal.aborted ? '已取消' : '连不上服务器，请检查网络'), { aborted: !!(signal && signal.aborted) }); }
  let data = {};
  let unread = false;
  try { data = await r.json(); } catch (e) { unread = r.status !== 204; }
  /* 回来的是 200 却不是 JSON（前面的代理、认证门户的登录页）：以前当成空对象，页面没有权限也不弹登录（T90） */
  if (r.ok && (unread || data === null || typeof data !== 'object')) throw new Error('服务器的回应看不懂（可能被代理或登录页拦住了），刷新页面再试');
  /* 登录过期：只弹登录框，页面不动——正在写的备忘、开着的编辑抽屉都还在，登录好了再点一次（T77；以前整页重画，内容就丢了） */
  if (r.status === 401 && path !== '/v1/session' && state.me) loginDialog(true);
  if (!r.ok) throw Object.assign(new Error(data.error || `请求失败（${r.status}）`), { status: r.status });
  return data;
}
/* 提示条：普通 4 秒，错误 8 秒；鼠标停在上面或焦点在里面时不消失 */
/* 结果里删掉或放回一篇之后，标题行的“N 条结果”“N 篇”跟着变（T88；以前删空了还写“1 条结果”） */
function recount() {
  const b = document.querySelector('#app .section-title b');
  if (b && /\d+ (条结果|篇)$/.test(b.textContent)) b.textContent = b.textContent.replace(/\d+(?= (条结果|篇)$)/, String(document.querySelectorAll('#app article.result:not([hidden])').length));
}
/* 新入库的什么时候能搜到。自动同步关着（0）时不能说“约 60 秒后”（T89） */
const syncHint = () => state.me.auto_sync_seconds > 0 ? `索引会在约 ${state.me.auto_sync_seconds} 秒后自动更新，之后就能搜到。` : '自动同步关着：在后台点“立即同步”，或在中心机上运行 kb sync，之后才能搜到。';
/* 来源给人看的写法：本机文件去掉前面的 file:；网址清单和备忘的内部写法（links:主题、memo:ID）换成字 */
const plainSource = s => String(s || '').replace(/^file:/, '').replace(/^links:/, '网址清单：').replace(/^memo:.*$/, '备忘');
/* action = { label, run }：提示条右边多一个下划线的按钮（撤销、去看看）；这种提示条停 8 秒 */
function toast(msg, bad, action) {
  const t = h('div', { class: 'toast' + (bad ? ' bad' : ''), role: bad ? 'alert' : 'status', tabindex: bad ? '0' : null }, icon(bad ? 'alert' : 'okc', 's16'), h('span', {}, msg),
    action ? h('button', { class: 'linkbtn', onclick: () => { t.remove(); action.run(); } }, action.label) : null,
    bad ? h('button', { class: 'tclose', 'aria-label': '关闭提示', onclick: () => t.remove() }, icon('x', 's14')) : null);     // 出错的提示可以自己关
  document.getElementById('toasts').append(t);
  let timer = 0, held = false;
  const arm = () => { clearTimeout(timer); timer = setTimeout(() => { if (!held) t.remove(); }, bad || action ? 8000 : 4000); };
  const hold = on => () => { held = on; if (!on) arm(); };
  t.addEventListener('mouseenter', hold(true)); t.addEventListener('mouseleave', hold(false));
  t.addEventListener('focusin', hold(true)); t.addEventListener('focusout', hold(false));
  arm();
  return t;
}
function fail(e) { toast(e.message || String(e), true); }
/* 删除、丢弃之后的提示条（设计 3.20）。res 是删除接口的返回：单条是 { id, trashed: true }，批量是 { trashed: [id…] }。
   进了回收站的带“撤销”：逐条放回，然后调 after()（重新取一次列表）。没进回收站的照旧只是一句话 */
function goneToast(res, okMsg, after) {
  const ids = Array.isArray(res.trashed) ? res.trashed : (res.trashed && res.id ? [res.id] : []);
  if (!ids.length) return toast(res.message || okMsg, !!(res.failed && res.failed.length));
  return toast(res.message || okMsg, !!(res.failed && res.failed.length), { label: '撤销', run: async () => {
    let done = 0, last = null;
    for (const id of ids) { try { last = await api('POST', `/v1/items/${id}/restore`); done++; } catch (e) { fail(e); } }
    if (done) toast(ids.length > 1 ? `已放回 ${done} 篇` : (last && last.status !== 'archived' ? last.message : '已放回'));
    if (after) after();
  } });
}
/* 确认框里的第二句：回收站开着时说“先放进回收站”，关着时是“不能恢复” */
function trashNote(off) { const n = state.me && state.me.trash_days; return n ? `会先放进回收站，保留 ${n} 天。` : (off || '删除后不能恢复。'); }
function fmtSize(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? Math.round(n / 1024) + ' KB' : (n || 0) + ' B'; }
function localInput(ts) { const d = new Date(ts * 1000), z = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`; }
function dueText(ts) {
  const d = new Date(ts * 1000), n = new Date(), z = x => String(x).padStart(2, '0');
  const diff = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(n.getFullYear(), n.getMonth(), n.getDate())) / 86400000);
  const day = diff === 0 ? '今天' : diff === 1 ? '明天' : diff === 2 ? '后天' : diff === -1 ? '昨天' : `${d.getFullYear() === n.getFullYear() ? '' : d.getFullYear() + '-'}${z(d.getMonth() + 1)}-${z(d.getDate())}`;
  return `${day} 周${'日一二三四五六'[d.getDay()]} ${z(d.getHours())}:${z(d.getMinutes())}`;
}
/* 列表里的日期（设计 3.16–3.19）：今年的写“12 月 6 日”，别的年份写“2025 年 3 月 14 日”。认不出来的原样返回 */
function hostOf(u) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch (e) { return ''; } }
function cnDate(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(s || ''));
  if (!m) return String(s || '');
  return (+m[1] === new Date().getFullYear() ? '' : `${+m[1]} 年 `) + `${+m[2]} 月 ${+m[3]} 日`;
}
function fmtTime(ts) {
  if (!ts) return '—';
  const d = (Date.now() / 1000) - ts;
  if (d < 60) return '刚刚';
  if (d < 3600) return Math.floor(d / 60) + ' 分钟前';
  if (d < 86400) return Math.floor(d / 3600) + ' 小时前';
  const t = new Date(ts * 1000), p = n => String(n).padStart(2, '0');
  return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())} ${p(t.getHours())}:${p(t.getMinutes())}`;
}
/* 读列表的统一写法（T82）。每个视图一个 latest()；每次读之前取一张票：
     const fresh = latest();
     async function load() { const ok = fresh(); let d; try { d = await api(…); } catch (e) { if (ok()) 报错; return; } if (!ok()) return; 画; }
   后发的请求先回来时，先发的那张票作废，它的结果丢掉；换了页面（route）之后所有的票都作废。 */
function latest() {
  let seq = 0, gone = false;
  state.cleanup.push(() => { gone = true; });
  return () => { const mine = ++seq; return () => !gone && mine === seq; };
}
/* 轮询的统一写法（T82）：step(alive) 做一次，返回过多少毫秒再来，0 或不返回就停。换了页面自动停，连还在路上的那一次也不再排下一次
   （以前各处自己记定时器：请求在路上时换了页面，回来又把定时器排上，一直在后台轮询）。
   返回 { stop, now }：now() 马上再做一次（正在做的话，做完紧接着再做一次）。 */
function poll(step) {
  let stopped = false, timer = 0, busy = false, again = false;
  const alive = () => !stopped;
  const stop = () => { stopped = true; clearTimeout(timer); };
  const tick = async () => {
    if (stopped) return;
    if (busy) { again = true; return; }
    if (document.hidden) { clearTimeout(timer); timer = setTimeout(tick, 5000); return; }      // 标签页在后面：先不请求，回到前面马上补一次（T90）
    busy = true; clearTimeout(timer);
    let wait = 0;
    try { wait = await step(alive); } catch (e) { wait = 0; }
    busy = false;
    if (stopped) return;
    if (again) { again = false; return tick(); }
    if (wait > 0) timer = setTimeout(tick, wait);
  };
  const onShow = () => { if (!document.hidden) tick(); };
  document.addEventListener('visibilitychange', onShow);
  state.cleanup.push(() => { stop(); document.removeEventListener('visibilitychange', onShow); });
  tick();
  return { stop, now: tick };
}
/* 把 Tab 圈在一个浮层里（T83）：到头了绕回去，焦点跑到外面了拉回来。浮层自己的键盘处理里调 */
function trapTab(e, root) {
  if (e.key !== 'Tab') return;
  const els = [...root.querySelectorAll('a[href], button, input, select, textarea, summary, [tabindex]')].filter(x => !x.disabled && x.tabIndex >= 0 && x.getClientRects().length);
  if (!els.length) return e.preventDefault();
  const first = els[0], last = els[els.length - 1], at = document.activeElement;
  if (!root.contains(at)) { e.preventDefault(); first.focus(); }
  else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
}
/* 读取失败时的那一条：说原因，带“重试”（T83；以前后台好几页只有一句原因） */
function failNote(e, retry) { return banner('bad', [h('b', {}, '读取失败。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => retry() }, '重试')); }
/* 这个窗口里进得了后台：管理权限，而且够宽。窄屏上不给通到后台的链接（T96：点过去是“请在电脑上使用”，回来处理结果也没了） */
const adminHere = () => can('admin') && window.innerWidth >= ADMIN_MIN_WIDTH;
const SEARCHABLE = ['archived', 'gone'];     // 文档还在的两种状态（和 store.SEARCHABLE 一样）：已失效的照样能读、能找“相关”
function can(scope) { return ({ read: 1, write: 2, admin: 3 }[state.me && state.me.scope] || 0) >= { read: 1, write: 2, admin: 3 }[scope]; }
/* 对话框。opts：autoCloseMs 到时自动关；sticky 点遮罩和按 Esc 不关、换页面时也留着（只显示一次的东西）；wide 宽版；cls 额外的类；onOpen(按钮们) 画好之后调。
   默认焦点：有破坏性按钮时落在“取消”上（误按 Enter 不会执行），否则落在最后一个按钮上。 */
function dialog(title, body, buttons, opts) {
  const o = typeof opts === 'number' ? { autoCloseMs: opts } : (opts || {});
  return new Promise(resolve => {
    let timer = 0;
    const before = document.activeElement;
    const shut = () => close(null);
    const until = o.autoCloseMs ? Date.now() + o.autoCloseMs : 0;
    /* 合上电脑、手机切到后台时定时器不走：回到前台按墙上的时间补一次（T98） */
    const onWake = () => { if (until && Date.now() >= until) close(null); };
    const close = v => { clearTimeout(timer); state.open.delete(shut); ov.remove(); document.removeEventListener('keydown', onKey); document.removeEventListener('visibilitychange', onWake); window.removeEventListener('pageshow', onWake); if (before && before.isConnected) before.focus(); resolve(v); };
    const onKey = e => {
      if (ov !== [...document.querySelectorAll('.overlay')].pop()) return;         // 上面还有一层：归它管
      if (e.key === 'Escape' && !o.sticky) close(null); else trapTab(e, ov);
    };
    const btns = buttons.map(b => h('button', { class: 'btn ' + (b.cls || ''), onclick: async () => { if (b.keep) return b.keep(btns); close(b.value); } }, b.label));
    const actions = h('div', { class: 'actions' }, btns);
    const ov = h('div', { class: 'overlay' + (o.sticky ? ' keep' : ''), onclick: e => { if (e.target === ov && !o.sticky) close(null); } },
      h('div', { class: 'dialog' + (o.wide ? ' wide' : '') + (o.cls ? ' ' + o.cls : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, h('h3', {}, title), body, actions));
    document.body.append(ov);
    document.addEventListener('keydown', onKey);
    if (!o.sticky) state.open.add(shut);      // 换页面时 route() 调它：等着这个对话框的代码拿到 null 继续走，键盘监听也摘掉
    const danger = buttons.findIndex(b => /danger/.test(b.cls || ''));
    const first = body && body.querySelector ? body.querySelector('input:not([type=checkbox]):not([hidden]), textarea') : null;
    if (first && !o.noFocus) setTimeout(() => first.focus(), 0);
    else (danger >= 0 ? btns[buttons.findIndex(b => !/danger/.test(b.cls || ''))] || btns[0] : btns[btns.length - 1]).focus();
    if (o.onOpen) o.onOpen(btns);
    if (o.autoCloseMs) { timer = setTimeout(() => close(null), o.autoCloseMs); document.addEventListener('visibilitychange', onWake); window.addEventListener('pageshow', onWake); }    // 走同一个关闭函数：等着它的代码才能继续
  });
}
/* 确认框：按钮写动作和数量（“删除 3 篇”），不写“确定” */
function confirmBox(title, text, okLabel, danger) {
  return dialog(title, h('p', {}, text), [{ label: '取消', value: false }, { label: okLabel, value: true, cls: danger ? 'danger solid' : 'primary' }]);
}
/* 内置分类（名字以 _ 开头）给人看的叫法：界面上不露 _links、_memo 这些内部名字（T89） */
const catName = n => ({ _links: '网址', _memo: '备忘', _unsorted: '未分类' })[n] || n || '';
/* builtin = true：筛选用，内置分类也列出来；默认是“放到哪个分类”，内置的不能选 */
function catSelect(value, firstLabel, builtin) {
  return h('select', { class: 'select', 'aria-label': '分类' }, h('option', { value: '' }, firstLabel),
    (state.me.categories || []).filter(c => c.name !== '_collections' && (builtin || c.name[0] !== '_')).map(c =>
      h('option', { value: c.name, selected: c.name === value }, catName(c.name) + (c.local_only ? '（仅本地）' : ''))));
}

/* ---------- 把 Markdown 画成 DOM（只支持常用语法，不解析 HTML） ---------- */
/* 列表按缩进分层：缩进多两格以上的行放进上一项里；同一层换了符号（- 变 1.）另起一个列表。
   以前全压成一层，“1. 下面两个 -，再 2.”画成 1 2 3 4（T98）。从 3 开始的编号照着 3 开始 */
function nestList(items, render) {
  const out = [];
  let k = 0;
  while (k < items.length) {
    const base = items[k].ind, ord = items[k].ord;
    const list = h(ord ? 'ol' : 'ul', ord && items[k].num !== 1 ? { start: String(items[k].num) } : {});
    let li = null;
    while (k < items.length && items[k].ind >= base && (items[k].ind >= base + 2 || items[k].ord === ord)) {
      if (li && items[k].ind >= base + 2) {
        let j = k;
        while (j < items.length && items[j].ind >= base + 2) j++;
        li.append(...nestList(items.slice(k, j), render)); k = j;
      } else { li = h('li', {}, render(items[k].text)); list.append(li); k++; }
    }
    out.push(list);
  }
  return out;
}
/* pics = { id, assets }：这篇文档存在本地的正文图片（正文里的地址 → 文件名）。存下来的显示本机那份；
   没存下来的只给说明和原地址的链接，不去加载外站（页面的安全策略也不允许）。 */
const unesc = s => s.replace(/\\([\\`*_{}\[\]()#+\-.!|<>~])/g, '$1');   // Markdown 里转义的 \* \| 这些，显示时去掉反斜杠
function inline(text, pics) {
  const out = [];
  const re = /(`[^`]+`)|(\*\*(?:\\\*|[^*])+\*\*)|!\[([^\]]*)\]\(\s*<?([^\s<>)]+)>?(?:\s+"[^"]*")?\s*\)|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>"'，。；）】]+)|\[([^\]]+)\]\((?:#|\.{0,2}\/)[^\s)]*\)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(unesc(text.slice(last, m.index)));
    if (m[1]) out.push(h('code', {}, m[1].slice(1, -1)));
    else if (m[4] !== undefined) {
      const file = pics && pics.assets && pics.assets[m[4]];
      if (file) {
        const src = `/v1/items/${pics.id}/assets/${file}`;       // 点一下在新标签页打开本机的那份
        /* 文件后来没了（404）：换成和“没有存下来”一样的一行，不留浏览器的破图标（T98） */
        const a = h('a', { href: src, target: '_blank', rel: 'noopener' }, h('img', { class: 'doc-img', src, alt: m[3] || '', loading: 'lazy',
          onerror: () => a.replaceWith(h('span', { class: 'img-missing' }, '图片' + (m[3] ? `「${m[3]}」` : '') + '（文件不在了）')) }));
        out.push(a);
      }
      else out.push(h('span', { class: 'img-missing' }, '图片' + (m[3] ? `「${m[3]}」` : '') + '（没有存下来）',
        /^https?:\/\//.test(m[4]) ? [' ', h('a', { href: m[4], target: '_blank', rel: 'noopener noreferrer' }, '原地址')] : null));
    }
    else if (m[2]) out.push(h('strong', {}, unesc(m[2].slice(2, -2))));
    else if (m[8] !== undefined) out.push(unesc(m[8]));      // 站内锚点、相对路径的链接在这里点不了：只留方括号里的字（T98）
    else out.push(h('a', { href: m[6] || m[7], target: '_blank', rel: 'noopener noreferrer' }, m[5] ? unesc(m[5]) : m[7]));
    last = re.lastIndex;
  }
  if (last < text.length) out.push(unesc(text.slice(last)));
  return out;
}
function md(text, pics) {
  const root = h('div', { class: 'prose' });
  const inline2 = t => inline(t, pics);
  const lines = text.replace(/\r/g, '').split('\n');
  let i = 0, para = [];
  const flush = () => { if (para.length) { root.append(h('p', {}, inline2(para.join(' ')))); para = []; } };
  if (lines[0] && lines[0].trim() === '---') {          // 文件头的元数据：折叠起来
    const end = lines.indexOf('---', 1);
    if (end > 0) {
      root.append(h('details', {}, h('summary', { class: 'help' }, '文档信息'), h('pre', {}, lines.slice(1, end).join('\n'))));
      i = end + 1;
    }
  }
  for (; i < lines.length; i++) {
    const line = lines[i], t = line.trim();
    const fm = /^(`{3,}|~{3,})/.exec(t);
    if (fm) {
      flush();
      /* 和 codeblocks.iter_fences 同一条规则：结束的围栏是同一种字符、不比开头短、后面没有别的字。
         代码里有 ``` 时入库写的是四个以上的围栏，只认三个会被里面那行提前关掉（T98） */
      const shutRe = new RegExp('^\\s*' + (fm[1][0] === '`' ? '`' : '~') + '{' + fm[1].length + ',}\\s*$'), buf = [];
      for (i++; i < lines.length && !shutRe.test(lines[i]); i++) buf.push(lines[i]);
      root.append(h('pre', {}, h('code', {}, buf.join('\n'))));
    } else if (!t || /^<!--.*-->$/.test(t)) { flush();
    } else if (/^#{1,6}\s/.test(t)) { flush(); const n = t.match(/^#+/)[0].length; root.append(h('h' + Math.min(4, n), {}, inline2(t.replace(/^#+\s*/, ''))));
    } else if (/^(-{3,}|\*{3,})$/.test(t)) { flush(); root.append(h('hr'));
    } else if (/^>/.test(t)) {                       // 连着的几行 > 是同一段引用
      flush();
      const q = [];
      for (; i < lines.length && /^>/.test(lines[i].trim()); i++) q.push(lines[i].trim().replace(/^>\s?/, ''));
      i--;
      root.append(h('blockquote', {}, q.map((x, j) => [j ? h('br') : null, inline2(x)])));
    } else if (/^\|.*\|$/.test(t)) {
      flush();
      const rows = [];
      for (; i < lines.length && /^\|.*\|$/.test(lines[i].trim()); i++) rows.push(lines[i].trim());
      i--;
      const cells = r => r.slice(1, -1).replace(/\\\|/g, '\u0001').split('|').map(c => c.trim().replace(/\u0001/g, '|'));   // 格子里的 \| 是字，不是分隔。不用向后看的正则：老一些的 Safari 不认，整个脚本都加载不了
      const cell = c => c.split(/<br\s*\/?>/i).map((x, j) => [j ? h('br') : null, inline2(x)]);          // 格子里的换行写成 <br>
      const body = rows.filter(r => !/^\|[\s:|-]+\|$/.test(r));
      root.append(h('table', {}, body.map((r, k) => h('tr', {}, cells(r).map(c => h(k === 0 && rows.length > body.length ? 'th' : 'td', {}, cell(c)))))));
    } else if (/^([-*+]|\d+[.)])\s/.test(t)) {
      flush();
      const items = [];
      for (; i < lines.length && /^\s*([-*+]|\d+[.)])\s/.test(lines[i]); i++) {
        const lm = /^(\s*)([-*+]|\d+[.)])\s+([\s\S]*)$/.exec(lines[i]);     // [\s\S]：行里夹着 U+2028 时 . 对不上，下一行就抛错、整篇画不出来（T99）
        items.push({ ind: lm[1].replace(/\t/g, '    ').length, ord: /^\d/.test(lm[2]), num: parseInt(lm[2], 10), text: lm[3] });
      }
      i--;
      root.append(...nestList(items, inline2));
    } else para.push(t);
  }
  flush();
  return root;
}

/* ---------- 登录、右上角头像 ---------- */
function loginDialog(again) {
  if (document.querySelector('.overlay.login')) return;
  const was = state.me;
  const input = h('input', { class: 'input lg mono', type: 'password', name: 'password', autocomplete: 'current-password', placeholder: 'kb_…', 'aria-label': '访问令牌', required: true });
  const err = h('div', { class: 'err', role: 'alert', hidden: true });
  const btn = h('button', { class: 'btn primary lg block', type: 'submit' }, '登录');
  const before = document.activeElement;
  const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); if (before && before.isConnected && before !== document.body) before.focus(); };     // 焦点回到打开之前的地方（T99）
  const onKey = e => { if (e.key === 'Escape') close(); else trapTab(e, ov); };
  const form = h('form', { class: 'dialog login-card', role: 'dialog', 'aria-modal': 'true', 'aria-label': '登录', onsubmit: async e => {
    e.preventDefault(); err.hidden = true; btn.disabled = true; btn.classList.add('is-loading'); btn.replaceChildren(h('span', { class: 'spinner' }), '正在登录…');
    try {
      await api('POST', '/v1/session', { token: input.value.trim() }); close();
      if (!again) {
        let want = ''; try { want = sessionStorage.getItem('kb-after-login'); sessionStorage.removeItem('kb-after-login'); } catch (e) { /* 存储被禁用 */ }
        if (want && want.startsWith('#/admin')) location.hash = want;     // 没登录时点开的后台地址：登录好了接着去（T88）
        return await boot();
      }
      const me = await api('GET', '/v1/me');
      if (was && me.name === was.name && me.scope === was.scope && !!me.allow_private === !!was.allow_private) { state.me = me; toast('登录好了。刚才没做成的那一步，再点一次'); }
      else { lockVault(); relCache.clear(); state.me = me; route(); }   // 换了一个令牌：能看的东西不一样，重画；上一个令牌取到的东西不留
    }
    catch (ex) { err.replaceChildren(icon('alert', 's16'), h('span', {}, ex.message)); err.hidden = false; input.setAttribute('aria-invalid', 'true'); btn.disabled = false; btn.classList.remove('is-loading'); btn.replaceChildren('登录'); input.select(); }
  } },
    h('h3', {}, again ? '登录过期了' : '登录'), h('p', {}, again ? '再输入一次访问令牌。页面上正在写的内容还在。' : '输入这台设备的访问令牌。'),
    h('input', { type: 'text', name: 'username', value: 'kb', autocomplete: 'username', hidden: true }),
    input, btn, err,
    h('details', {}, h('summary', {}, '没有令牌？'),
      h('p', { style: 'margin:8px 0 0' }, '在中心机上运行 ', h('code', {}, 'kb token add 设备名 --scope write'), '，把输出的令牌粘贴到这里。要进管理后台，用 ', h('code', {}, '--scope admin'), '。')));
  const ov = h('div', { class: 'overlay login keep', onclick: e => { if (e.target === ov) close(); } }, form);
  document.body.append(ov);
  document.addEventListener('keydown', onKey);
  setTimeout(() => input.focus(), 0);
}
const THEMES = [['', '跟随系统'], ['light', '浅色'], ['dark', '深色']];
function applyTheme(t) {
  if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
  try { if (t) localStorage.setItem('kb-theme', t); else localStorage.removeItem('kb-theme'); } catch (e) { /* 隐私模式下存不了，不影响使用 */ }
}
try { applyTheme(localStorage.getItem('kb-theme') || ''); } catch (e) { /* 同上 */ }
const TZ_NAME = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) { return ''; } })();     // 时区名：有夏令时的地方只给偏移算不对（T91）
const MAC = /Mac|iPhone|iPad/.test(navigator.platform || '');
function shortcutsHelp() {
  if (document.querySelector('.dialog.keys-dialog')) return;
  const mod = MAC ? '⌘' : 'Ctrl';
  const row = (k, t) => h('tr', {}, h('td', {}, k.map((x, i) => [i ? ' ' : '', h('kbd', {}, x)])), h('td', {}, t));
  dialog('快捷键和命令', h('div', { class: 'help-body' }, h('table', { class: 'keys' },
    row([mod, 'K'], '任何时候回到输入框，并选中里面的文字'),
    row(['/'], '回到输入框；在输入框开头输入 / 调出命令'),
    row([mod, 'I'], '切换查找 / 添加'),
    row(['Enter'], '查找时：搜索。添加时：换行'),
    row([mod, 'Enter'], '添加时：提交'),
    row(['Esc'], '逐层退出：命令菜单 → 添加模式 → 清空'),
    row(['?'], '打开这张表（焦点不在输入框里时）')),
    h('p', { class: 'keys-note' }, '命令既可以写中文，也可以写拼音首字母或英文，例如 /开源、/ky、/github、/g 是同一个。没点加号时命令用来筛选，点了加号用来决定怎么存。')),
    [{ label: '知道了', value: true, cls: 'primary' }], { cls: 'keys-dialog', wide: true });
}
/* “?” 在哪一页都能打开快捷键表：焦点在输入控件里时是打字，不拦 */
document.addEventListener('keydown', e => {
  if (e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey || !state.me) return;
  const a = document.activeElement;
  if (a && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable)) return;
  if (document.querySelector('.overlay')) return;
  e.preventDefault(); shortcutsHelp();
});
const ADMIN_MIN_WIDTH = 1000;
const SCOPE = { read: '只读', write: '读写', admin: '管理' };       // 和后台“访问令牌”页是同一套叫法（T85）
function Avatar() {
  if (!state.me) return h('button', { class: 'btn sm', onclick: () => loginDialog() }, '登录');
  const name = state.me.name || '?';
  const dot = h('i', { hidden: true });
  const btn = h('button', { class: 'avatar', 'aria-label': '账户：' + name, 'aria-haspopup': 'menu', 'aria-expanded': 'false', title: name }, [...name][0].toUpperCase(), dot);
  const item = (ic, label, end, fn, attrs) => h('button', { class: 'menu-item', role: 'menuitem', ...(attrs || {}), onclick: e => { e.stopPropagation(); fn(); } }, icon(ic), label, end ? h('span', { class: 'end' }, end) : null);
  const wide = window.innerWidth >= ADMIN_MIN_WIDTH, inAdmin = location.hash.startsWith('#/admin');
  const pendingCount = h('span', { class: 'count warn' });
  const pendingRow = can('admin') && wide ? h('a', { class: 'menu-item', role: 'menuitem', href: '#/admin/pending', hidden: true, 'data-act': 'pending' }, icon('inbox'), '待处理', h('span', { class: 'end' }, pendingCount))
    : h('div', { class: 'menu-item', 'aria-disabled': 'true', hidden: true, 'data-act': 'pending' }, icon('inbox'), '待处理', h('span', { class: 'end' }, pendingCount));
  const vaultLeft = h('span', {});
  const vaultRow = item('unlock', '立即锁上保险箱', vaultLeft, () => { lockVault(); toggle(false); toast('保险箱已锁上'); window.dispatchEvent(new Event('kb-vault-lock')); }, { hidden: true, 'data-act': 'lock-vault' });
  const sep = h('hr', { hidden: true });
  const seg = h('div', { class: 'seg sm', role: 'radiogroup', 'aria-label': '外观' });
  const drawTheme = () => seg.replaceChildren(...THEMES.map(([v, label]) => h('button', { role: 'radio', 'aria-checked': String((document.documentElement.dataset.theme || '') === v),
    onclick: e => { e.stopPropagation(); applyTheme(v); drawTheme(); } }, label)));
  drawTheme();
  const menu = h('div', { class: 'menu amenu', role: 'menu', hidden: true, onclick: e => e.stopPropagation() },
    h('div', { class: 'who' }, h('div', {}, h('b', {}, name), h('small', {}, (SCOPE[state.me.scope] || '其他权限') + (state.me.allow_private ? ' · 可读私密' : '')))),
    pendingRow, vaultRow, sep,
    h('div', { class: 'theme' }, icon('sun'), h('span', {}, '外观'), seg),
    item('phone', '手机使用', null, () => { toggle(false); mobileHelp(); }),
    window.innerWidth > 640 ? item('keyboard', '快捷键和命令', h('kbd', {}, '?'), () => { toggle(false); shortcutsHelp(); }) : null,
    h('hr'),
    can('admin') ? (wide ? item('sliders', inAdmin ? '回到主页' : '进入管理', null, () => { toggle(false); location.hash = inAdmin ? '#/' : '#/admin'; })
      : h('div', { class: 'menu-item', 'aria-disabled': 'true' }, icon('monitor'), '管理功能请在电脑上使用')) : null,
    item('logout', '退出登录', null, async () => { try { await api('DELETE', '/v1/session'); } catch (e) { /* 忽略 */ } lockVault(); relCache.clear(); document.title = document.title.replace(/^\(\d+\) /, ''); state.me = null; location.hash = ''; route(); }));
  let tick = 0;
  function drawVault() {
    const left = vaultKeys ? Math.max(0, vaultUntil - Date.now()) : 0;
    vaultRow.hidden = !left;
    if (left) vaultLeft.textContent = `${Math.floor(left / 60000)}:${String(Math.floor(left / 1000) % 60).padStart(2, '0')} 后自动锁`;
    sep.hidden = pendingRow.hidden && vaultRow.hidden;
  }
  function toggle(on) {
    menu.hidden = !on; btn.setAttribute('aria-expanded', String(on));
    clearInterval(tick);
    if (on) { drawVault(); tick = setInterval(drawVault, 1000); }
  }
  btn.addEventListener('click', e => { e.stopPropagation(); toggle(menu.hidden); });
  const away = () => toggle(false);
  const onKey = e => { if (e.key === 'Escape' && !menu.hidden) { toggle(false); btn.focus(); } };
  const onOut = e => { if (!menu.hidden && e.relatedTarget && !btn.contains(e.relatedTarget) && !menu.contains(e.relatedTarget)) toggle(false); };   // Tab 走出去就收起（T88）
  btn.addEventListener('focusout', onOut); menu.addEventListener('focusout', onOut);
  document.addEventListener('click', away); document.addEventListener('keydown', onKey);
  state.cleanup.push(() => { document.removeEventListener('click', away); document.removeEventListener('keydown', onKey); clearInterval(tick); });
  if (can('write')) api('GET', '/v1/status').then(s => {
    const c = s.counts || {}, n = (c.review || 0) + (c.blocked_sensitive || 0) + (c.blocked_private || 0) + (c.failed || 0);
    if (n) { dot.hidden = false; pendingRow.hidden = false; pendingCount.textContent = n; sep.hidden = false; btn.setAttribute('aria-label', `账户：${name}，${n} 条待处理`); }
  }).catch(() => { /* 附加信息 */ });
  return h('div', { class: 'acct' }, btn, menu);
}
function Topbar(inAdmin) {
  return h('header', { class: 'topbar' },
    inAdmin ? h('a', { class: 'brand', href: '#/' }, brandMark(24), 'pkbs 管理') : null,
    h('span', { class: 'spacer' }),
    Avatar());
}

/* ---------- 手机上使用：安装到主屏幕、分享菜单、书签 ---------- */
function copyBox(text, label) {
  const btn = h('button', { class: 'btn sm', onclick: async () => {
    try { await navigator.clipboard.writeText(text); toast('已复制'); }
    catch (e) { const r = document.createRange(); r.selectNodeContents(code); const sel = getSelection(); sel.removeAllRanges(); sel.addRange(r); toast('已选中，请手动复制'); }
  } }, label || '复制');
  const code = h('code', {}, text);
  return h('div', { class: 'copy-box' }, code, btn);
}
function mobileHelp() {
  const origin = location.origin;
  const mark = `javascript:location.href='${origin}/?share=1&url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title)`;
  const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone;
  const install = state.installPrompt ? h('button', { class: 'btn primary sm', onclick: async ev => {
    ev.target.disabled = true; state.installPrompt.prompt(); try { await state.installPrompt.userChoice; } catch (e) { /* 忽略 */ } state.installPrompt = null; ev.target.hidden = true;
  } }, '安装到这台设备') : null;
  const body = h('div', { class: 'help-body' },
    window.isSecureContext ? null : note('warn', '现在不是通过 HTTPS 打开的，安装到主屏幕和分享菜单都不可用。给中心机配上 HTTPS（例如 tailscale serve 或 Caddy）后再来。'),
    installed ? note('info', '已经安装在这台设备上。') : null,
    h('h4', {}, '安卓（Chrome、Edge）'),
    h('p', {}, '浏览器菜单里选“安装应用”或“添加到主屏幕”。装好后，在任何应用里点“分享”，选 kb，链接、文字、图片和 PDF 就会带着进来，补一句备注点“添加”即可。'), install,
    h('h4', {}, 'iPhone、iPad（Safari）'),
    h('p', {}, '点分享按钮，选“添加到主屏幕”，桌面上就有 kb 的图标。苹果不让网页应用出现在分享菜单里，要一步存链接，用下面两种办法之一：'),
    h('p', {}, h('b', {}, '快捷指令：'), '新建一个快捷指令，开启“在共享表单中显示”，只接收“URL”；依次加两个操作：“URL 编码”（输入选“快捷指令输入”），“打开 URL”，地址填：'),
    copyBox(`${origin}/?share=1&url=`, '复制地址'),
    h('p', {}, '并在地址末尾插入变量“已编码的 URL”。之后在 Safari 或其他应用里点分享，选这个快捷指令。'),
    h('p', {}, h('b', {}, '书签：'), '随便存一个书签，再编辑它，把网址换成下面这段。之后在要保存的页面上点这个书签（电脑浏览器同样适用）。'),
    copyBox(mark),
    h('p', { class: 'help' }, '这几种方式都是打开本页面并预填内容，用的是浏览器里已有的登录，不需要把令牌写进书签或快捷指令。'));
  dialog('在手机上使用', body, [{ label: '知道了', value: true, cls: 'primary' }]);
}
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); state.installPrompt = e; });

/* ---------- 主页：一个输入框。默认查找；点了加号是添加 ---------- */
const URL_RE = /https?:\/\/[^\s<>"'“”，。；、）】]+/g;
const REPO_RE = /^https?:\/\/(www\.)?github\.com\/[^/\s]+\/[^/\s]+/i;
/* 命令表 CMDS、matchCommands、commandBlocked、findCmd、splitTags、tagNorm、secretHint 在 rules.js 里（先于这个文件加载） */
/* 区分大小写的标签写法（T44）：服务器 /v1/me 给的，旧服务器没有这一项时用 rules.js 里内置的 */
const exactTags = () => (state.me && state.me.case_sensitive_tags) || TAG_EXACT;
/* ---------- 保险箱：加密库只在用到时加载；主密码和明文不离开这个页面 ---------- */
let vaultLib = null, vaultKeys = null, vaultTimer = 0, vaultUntil = 0;
const VAULT_IDLE = 5 * 60000;
function loadVault() {
  if (!window.isSecureContext) return Promise.reject(new Error('保险箱要求页面通过 HTTPS 或 localhost 打开（否则浏览器不提供加密功能）'));
  const one = src => new Promise((ok, bad) => { const el = document.createElement('script'); el.src = src; el.onload = ok; el.onerror = () => bad(new Error('加密库加载失败')); document.head.append(el); });
  if (!vaultLib) vaultLib = one('/sodium.js').then(() => one('/vault.js')).then(() => window.Vault).catch(e => { vaultLib = null; throw e; });
  return vaultLib;
}
function lockVault() { vaultKeys = null; vaultUntil = 0; clearTimeout(vaultTimer); }
async function askSecret(title, help, fields, okLabel) {
  const inputs = fields.map(f => h('input', { class: 'input', type: f.plain ? 'text' : 'password', value: f.value || '', placeholder: f.label, 'aria-label': f.label, autocomplete: f.auto || 'off', spellcheck: 'false' }));
  setTimeout(() => { inputs[0].focus(); if (inputs[0].value) inputs[0].select(); }, 0);
  /* 回车：还有下一格就跳过去，最后一格就等于点“确定”（T83；以前只能用鼠标点） */
  const enter = btns => inputs.forEach((inp, i) => inp.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.isComposing) return;
    e.preventDefault();
    if (i < inputs.length - 1) inputs[i + 1].focus(); else btns[btns.length - 1].click();
  }));
  const ok = await dialog(title, h('div', { class: 'stack' }, help ? h('p', {}, help) : null, inputs), [{ label: '取消', value: false }, { label: okLabel || '确定', value: true, cls: 'primary' }], { onOpen: enter });
  return ok ? inputs.map(i => i.value) : null;
}
/* 解锁后 5 分钟不用就锁上：每用一次重新计时（T58，08 F2） */
function armVault() {
  clearTimeout(vaultTimer); vaultUntil = Date.now() + VAULT_IDLE;
  vaultTimer = setTimeout(() => { lockVault(); window.dispatchEvent(new Event('kb-vault-lock')); }, VAULT_IDLE);
}
/* 定时器在电脑睡眠、标签页被冻结时不走：醒来后密钥还在内存里。用的时候和回到前台时都按墙上的时间再看一次（T98） */
function vaultExpire() {
  if (vaultKeys && Date.now() >= vaultUntil) { lockVault(); window.dispatchEvent(new Event('kb-vault-lock')); }
}
document.addEventListener('visibilitychange', vaultExpire);
window.addEventListener('pageshow', vaultExpire);
/* 只有 kb.toml 里开了 [vault] web_unlock 才会走到这里：在网页里输主密码 */
let unlocking = null;                        // 正在进行的那次解锁：连点两下“查看”不叠出两个框（T90）
function unlockVault() {
  if (!unlocking) unlocking = unlockVault1().finally(() => { unlocking = null; });
  return unlocking;
}
async function unlockVault1() {
  vaultExpire();
  if (vaultKeys) { armVault(); return vaultKeys; }
  const V = await loadVault();
  const st = await api('GET', '/v1/vault?keys=1');
  const got = await askSecret('解锁保险箱', '主密码只在这个页面里用来解密，不会发给服务器。5 分钟不用自动锁上。', [{ label: '主密码', auto: 'current-password' }], '解锁');
  if (!got) return null;
  const keys = await V.unlock(st.record, got[0]);
  if (keys.pubkeyChanged) toast('服务器上保存的公钥和你的私钥对不上，可能被人换过', true);
  vaultKeys = keys; armVault();
  return keys;
}
async function createVault() {
  const V = await loadVault();
  const got = await askSecret('建立保险箱', '设一个主密码（至少 8 位）。它保护全部内容，不会上传，也没有“找回密码”——忘了只能用恢复码。', [{ label: '主密码', auto: 'new-password' }, { label: '再输一遍', auto: 'new-password' }], '建立');
  if (!got) return false;
  if (got[0] !== got[1]) { toast('两次输入的主密码不一样，没有建立。再来一次', true); return false; }
  const v = await V.create(got[0]);
  await api('POST', '/v1/vault/init', v.record);
  const noted = h('input', { type: 'checkbox' });        /* 只显示这一次：按 Esc、点空白处都不关，勾了才能关（T77） */
  await dialog('记下恢复码', h('div', { class: 'stack' }, h('p', {}, '只显示这一次。抄在纸上或存进别的密码管理器；忘了主密码时用它重设。两样都丢了，内容就永远解不开了。'), h('pre', { class: 'secret' }, v.recovery), h('label', { class: 'check' }, noted, ' 我已经把恢复码记在别处了')),
    [{ label: '关闭', value: true, cls: 'primary' }], { sticky: true, onOpen: b => { b[0].disabled = true; noted.onchange = () => { b[0].disabled = !noted.checked; }; noted.focus(); } });
  return true;
}
/* 图片的来源页面：“来自 <页面标题>”，链接到那一页。只认 http/https（06 N7） */
function originLink(r) {
  const text = '来自 ' + (r.origin_title || r.origin_url).slice(0, 60);
  return /^https?:\/\//i.test(r.origin_url) ? h('a', { class: 'origin', href: r.origin_url, target: '_blank', rel: 'noopener noreferrer', title: r.origin_url }, text) : h('span', { class: 'origin' }, text);
}
/* 标签输入框：输入时提示库里已有的标签和用过几次，减少“代码评审 / code-review / 评审”这样的重复 */
function tagInput(input, onEdit) {
  const menu = h('div', { class: 'menu', role: 'listbox', hidden: true });
  let timer = 0, key = null, sel = -1, items = [];
  const last = () => { const parts = input.value.split(/[,，]/); return parts[parts.length - 1].trim(); };
  const close = () => { menu.hidden = true; sel = -1; };
  const take = name => {
    const parts = input.value.split(/[,，]/).slice(0, -1).map(x => x.trim()).filter(Boolean);
    input.value = [...parts, name].join('，') + '，'; close(); input.focus(); if (onEdit) onEdit();
  };
  const draw = () => menu.replaceChildren(...items.map((t, i) => h('div', { class: 'menu-item' + (i === sel ? ' sel' : ''), role: 'option', 'aria-selected': String(i === sel),
    onmousedown: e => { e.preventDefault(); take(t.name); } }, icon('tag', 's16'), t.name, h('span', { class: 'end num' }, `用过 ${t.count} 次`))));
  input.addEventListener('input', () => {
    if (onEdit) onEdit();
    const w = last();
    clearTimeout(timer);
    if (!w) return close();
    timer = setTimeout(async () => {
      key = w;
      try {
        const r = await api('GET', '/v1/tags?limit=6&q=' + encodeURIComponent(w));
        if (key !== w || last() !== w) return;
        const ex = exactTags(), have = new Set(input.value.split(/[,，]/).slice(0, -1).filter(x => x.trim()).map(x => tagNorm(x, ex)));
        items = r.tags.filter(t => !have.has(tagNorm(t.name, ex)) && t.name !== w); sel = -1;
        menu.hidden = !items.length; draw();
      } catch (e) { close(); }
    }, 180);
  });
  input.addEventListener('keydown', e => {
    if (menu.hidden) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; draw(); }
    else if ((e.key === 'Enter' || e.key === 'Tab') && sel >= 0) { e.preventDefault(); e.stopPropagation(); take(items[sel].name); }
    else if (e.key === 'Escape') { e.stopPropagation(); close(); }
  });
  input.addEventListener('blur', () => setTimeout(close, 120));
  return h('div', { class: 'tagbox' }, input, menu);
}
/* 一行“文字 网址 文字”拆成 {url, title, note, tags} */
function parseLinkLine(line) {
  URL_RE.lastIndex = 0;
  const m = URL_RE.exec(line); URL_RE.lastIndex = 0;
  if (!m) return null;
  const url = m[0].replace(/[.,;:!?)\]]+$/, '');
  const trim = x => x.replace(/^[\s\-—:：|]+|[\s\-—:：|]+$/g, '');
  const ex = exactTags(), a = splitTags(trim(line.slice(0, m.index)), true, ex), b = splitTags(trim(line.slice(m.index + m[0].length)), true, ex);
  return { url, title: a.rest.slice(0, 200), note: b.rest.slice(0, 300), tags: [...a.tags, ...b.tags.filter(t => !a.tags.includes(t))].slice(0, 10) };
}
function Home() {
  const files = [];
  let add = false, busy = false, big = false, tagsEdited = false, rPending = false, rTimer = 0, rKey = '', rEdited = false, rPast = false, cmd = null, cat = '', later = false, imp = false, pvTimer = 0, pvKey = '', noteEdited = false, searched = false, menuSel = 0, menuItems = [];
  let findTags = [], findAny = [], findNot = [], tagItems = [], tagKey = null, tagTimer = 0;   // 查找时的标签小块（T40；几个是 T46，要同时带，最多 5 个）；标签菜单最近一次取到的候选
  /* T64：findAny 是“带其中任何一个”的那一个小块里的标签（至少两个才算），findNot 是“不带”的小块。三种小块加起来最多 5 个 */
  const chipCount = () => findTags.length + (findAny.length ? 1 : 0) + findNot.length;
  const listable = () => findTags.length + findAny.length > 0;          // 不带词也能列出：只有“不带”的不行
  const clearTags = () => { findTags = []; findAny = []; findNot = []; };
  const allTagNames = () => [...findTags, ...findAny, ...findNot];
  const cats = () => ((state.me && state.me.categories) || []).filter(c => c.name !== '_collections');
  const ownCats = () => cats().filter(c => c.name[0] !== '_');       // 能往里放东西的：内置的“网址”“备忘”不算（T90）

  const plus = h('button', { class: 'ic plus', 'aria-pressed': 'false', onclick: () => setMode(!add) }, icon('plus'));
  const ta = h('textarea', { rows: 1, 'aria-label': '搜索或添加', autocomplete: 'off', spellcheck: 'false', role: 'combobox', 'aria-expanded': 'false', 'aria-controls': 'slash', 'aria-autocomplete': 'list' });
  /* 写了几行、或者一长段还没存：关页面前浏览器先问一句（T77）。一个查找的词不算 */
  const typed = () => ta.isConnected && (ta.value.trim().includes('\n') || ta.value.trim().length >= 120);
  state.unsaved.add(typed); state.cleanup.push(() => state.unsaved.delete(typed));
  const chipsEl = h('span', { class: 'cmdchips', style: 'display:contents' });
  const goBtn = h('button', { class: 'ic go', onclick: () => { if (add) { setBig(!big); ta.focus(); } else submit(); } });
  const slash = h('div', { class: 'menu slash', id: 'slash', role: 'listbox', 'aria-label': '命令', hidden: true });
  const fileInput = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { addFiles(fileInput.files); fileInput.value = ''; } });
  const dirInput = h('input', { type: 'file', multiple: true, hidden: true, webkitdirectory: true, onchange: () => { addFiles(dirInput.files, true); dirInput.value = ''; } });
  const box = h('div', { class: 'sbox', role: 'search' }, dirInput, plus, h('div', { class: 'sfield' }, chipsEl, ta), goBtn, slash, fileInput);
  const quick = h('div', { class: 'quick', role: 'group', 'aria-label': '快捷入口' });
  const weekline = h('p', { class: 'weekline', hidden: true });
  let inLinkList = false;                  // 正在看 /网址 的逐条列表：它没有筛选行
  const guide = h('div', { class: 'guide', hidden: true });

  // 查找之后才出现的筛选。排序不算筛选，放在结果标题行的右边
  const pill = (label, onchange, ...opts) => h('select', { class: 'select sm pill', 'aria-label': label, onchange }, opts);
  const fCat = pill('分类', () => { cat = fCat.value; drawChips(); rerun(); });
  const fType = pill('类型', () => { cmd = fType.value ? CMDS.find(c => c[4] === fType.value) : null; drawChips(); rerun(); },
    h('option', { value: '' }, '全部类型'), CMDS.filter(c => c[4]).map(c => h('option', { value: c[4] }, c[0])));
  const fTrust = pill('来源', rerun, h('option', { value: '' }, '全部来源'), h('option', { value: 'own' }, '自己写的'), h('option', { value: 'external' }, '外部资料'));
  const fDays = pill('时间', rerun, h('option', { value: '' }, '时间不限'), h('option', { value: '7' }, '最近 7 天'), h('option', { value: '30' }, '最近 30 天'), h('option', { value: '365' }, '最近一年'));
  const fSort = pill('排序', rerun, h('option', { value: '' }, '按相关度'), h('option', { value: 'new' }, '新的在前'));
  const fDeep = h('input', { type: 'checkbox', onchange: rerun }), fPriv = h('input', { type: 'checkbox', onchange: rerun });
  const fClear = h('button', { class: 'linkbtn', hidden: true, onclick: () => { cmd = null; cat = ''; fTrust.value = ''; fDays.value = ''; drawChips(); rerun(); } }, '清除筛选');
  const filters = h('div', { class: 'filters', role: 'group', 'aria-label': '筛选', hidden: true }, fType, fCat, fDays, fTrust,
    h('label', { class: 'check', title: '说不出确切的词、只能描述现象时用；较慢' }, fDeep, h('span', {}, '语义检索')),
    state.me && state.me.allow_private ? h('label', { class: 'check' }, fPriv, h('span', {}, '含私密')) : null, fClear);
  /* 已经改过的选择框变成主色描边；有任何一个改过时末尾出现“清除筛选” */
  function markFilters() {
    let any = false;
    for (const sel of [fType, fCat, fDays, fTrust]) { const on = !!sel.value; sel.classList.toggle('on', on); any = any || on; }
    fClear.hidden = !any;
  }

  // 添加模式下、识别出内容之后才展开的设置
  const field = (label, control, cls) => h('label', { class: 'field' + (cls ? ' ' + cls : '') }, h('span', {}, label), control);
  const KINDS = ['网页', '开源', '网址', '笔记', '备忘', '提醒', '加密'];
  const kindSel = h('select', { 'aria-label': '识别为，点开可以改', onchange: () => { cmd = CMDS.find(c => c[0] === kindSel.value) || null; drawChips(); update(); } },
    KINDS.map(k => h('option', { value: k }, k)), h('option', { value: '文件' }, '文件'));
  const kindName = h('span', {});
  const kindChip = h('span', { class: 'chip accent', title: '点开可以改' }, kindName, icon('down', 's14'), kindSel);
  const vLabel = h('input', { class: 'input', placeholder: '例如：公司 VPN 账号', maxlength: 200, oninput: () => update() });
  const vHint = h('div', { class: 'help' });
  const vaultRow = h('div', { class: 'stack', hidden: true }, field('名称', vLabel), vHint);
  let vState = null;
  const rDue = h('input', { class: 'input', type: 'datetime-local', oninput: () => { rEdited = true; update(); } });
  const rRecur = h('select', { class: 'select', onchange: () => { rEdited = true; } },
    [['', '不重复'], ['daily', '每天'], ['weekdays', '每个工作日'], ['weekly', '每周'], ['monthly', '每月'], ['yearly', '每年']].map(([v, t]) => h('option', { value: v }, t)));
  const rHint = h('div', { class: 'help' });
  /* 没认出时间：按钮不可用，并给出三种写法（点一下就填进输入框开头） */
  const rExamples = h('div', { class: 'banner warn', hidden: true }, icon('clock'), h('div', { class: 'body' }, '没有看出时间。可以这样写：',
    ['明天 9 点', '周五下午 3 点', '每月 1 号'].map(x => [' ', h('button', { class: 'linkbtn', onclick: () => { ta.value = x + ' ' + ta.value.trim(); rKey = ''; update(); ta.focus(); } }, x)]), '，或在上面选一个时间。'));
  /* 认出的时间已经过了：不替人挪，说清楚并给三个改法；改成未来的时间之后才能添加（设计 3.15） */
  const rPastText = h('div', { class: 'body' });
  const rPastBanner = h('div', { class: 'banner warn', role: 'status', hidden: true }, icon('clock'), rPastText);
  const rFixBtns = h('div', { class: 'row' });
  const rFix = h('div', { class: 'field wide', hidden: true }, h('span', {}, '改成'), rFixBtns);
  const setDue = d => { rDue.value = localInput(d.getTime() / 1000); rEdited = true; update(); };
  const remindIsPast = () => rPast && !!rDue.value && new Date(rDue.value).getTime() <= Date.now();
  function drawPast() {
    const past = remindIsPast(), z = x => String(x).padStart(2, '0'), n = new Date();
    rPastBanner.hidden = !past; rFix.hidden = !past;
    if (past) rDue.setAttribute('aria-invalid', 'true'); else rDue.removeAttribute('aria-invalid');
    if (!past) return;
    const was = new Date(rDue.value);
    rPastText.replaceChildren(h('b', {}, dueText(was.getTime() / 1000).replace(/ 周. /, ' ') + ' 已经过了'), `（现在是 ${z(n.getHours())}:${z(n.getMinutes())}）。改一下时间再存。`);
    const at = (days, hh, mm) => new Date(n.getFullYear(), n.getMonth(), n.getDate() + days, hh, mm);
    const late = n.getHours() >= 20;
    rFixBtns.replaceChildren(
      h('button', { class: 'btn sm', onclick: () => setDue(new Date(Date.now() + 3600000)) }, '1 小时后'),
      h('button', { class: 'btn sm', onclick: () => setDue(at(late ? 1 : 0, 20, 0)) }, late ? '明晚 8 点' : '今晚 8 点'),
      h('button', { class: 'btn sm', onclick: () => setDue(at(1, was.getHours(), was.getMinutes())) }, `明天 ${was.getHours()}${was.getMinutes() ? ':' + z(was.getMinutes()) : ' 点'}`));
  }
  const remindRow = h('div', { class: 'stack', hidden: true }, rPastBanner, h('div', { class: 'setup-grid' }, field('时间', rDue), field('重复', rRecur), rFix), rHint, rExamples);
  const dueBox = h('div', { class: 'duebox', hidden: true });
  const kindHint = h('span', {});
  const fileChips = h('div', { class: 'files', hidden: true });
  const aCat = h('select', { class: 'select', onchange: () => { cat = aCat.value; drawChips(); } });
  const tags = h('input', { class: 'input', placeholder: '逗号分隔', 'aria-label': '标签', autocomplete: 'off' });
  const tagHint = h('div', { class: 'taghint', hidden: true });
  const tagBox = tagInput(tags, () => { tagsEdited = true; });
  const note = h('input', { class: 'input', placeholder: '这是什么、为什么存它', maxlength: 500, oninput: () => { noteEdited = true; } });
  const priv = h('input', { type: 'checkbox' });
  const topic = h('input', { class: 'input', placeholder: '未分组', maxlength: 60 });
  const topicRow = field('主题', topic);
  const catRow = field('分类', aCat);
  const tagRow = h('div', { class: 'field' }, h('span', {}, '标签'), tagBox, tagHint);
  const noteRow = field('备注', note, 'wide');
  const privRow = h('label', { class: 'check', title: '只交给本地模型处理，不发往外部接口' }, priv, h('span', {}, '私密（只交给本地模型）'));
  const laterBox = h('input', { type: 'checkbox', onchange: () => { later = laterBox.checked; drawChips(); } });
  const preview = h('div', { class: 'help', hidden: true });
  const dirBtn = h('button', { class: 'btn sm ghost', hidden: true, onclick: () => dirInput.click() }, icon('folder', 's16'), '选择文件夹');
  const addBtn = h('button', { class: 'btn primary', onclick: submit }, '添加');
  /* 写了一大段再按 Esc 或点“取消”：先问一句，手滑不丢字（T84）。短的照旧直接清 */
  const LONG = 200;
  const discard = async () => ta.value.trim().length < LONG || await confirmBox('清空输入的内容？', `已经写了 ${ta.value.trim().length} 个字，清空之后找不回来。`, '清空', true);
  const cancelAdd = async () => { if (await discard()) { reset(); setMode(false); } else ta.focus(); };
  const cancelBtn = h('button', { class: 'btn', onclick: cancelAdd }, '取消');
  const pickBtn = h('button', { class: 'btn sm ghost', onclick: () => fileInput.click() }, icon('upload', 's16'), '选择文件');
  const optRow = h('div', { class: 'setup-grid' }, catRow, topicRow, tagRow, noteRow);
  const laterRow = h('label', { class: 'check', title: '存进去的同时放进待看队列' }, laterBox, h('span', {}, '待看'));
  /* 短输入像账号密码、密钥、连接串：提示放进保险箱。只提示不拦；在浏览器里算，不发请求（设计 3.14） */
  const secText = h('div', { class: 'body' });
  const secBtn = h('button', { class: 'btn sm primary', onclick: () => {
    const lines = ta.value.trim().split('\n'), first = lines[0].trim().slice(0, 200);
    cmd = findCmd('加密');
    /* 第一行当名称——前提是它本身不像密码（名称是明文）。只有一行时留给人自己写 */
    if (!vLabel.value && lines.length > 1 && first && !secretHint(first)) vLabel.value = first;
    drawChips(); update(); (vLabel.value ? ta : vLabel).focus();
  } }, '改为加密');
  const secBanner = h('div', { class: 'banner warn', role: 'status', hidden: true }, icon('shield'), secText, secBtn);
  const SEC_TITLE = { credential: '看起来是账号和密码。', conn_string: '看起来是带密码的连接串。' };
  function drawSecret(kind, text) {
    const hit = (kind === '备忘' || kind === '笔记') && !files.length ? secretHint(text) : null;
    secBanner.hidden = !hit;
    if (hit) secText.replaceChildren(h('b', {}, SEC_TITLE[hit] || '看起来是密钥或密码。'),
      kind === '笔记' ? '笔记是明文保存的，会交给模型处理，能被查到，也会进备份。放进保险箱更合适。' : '备忘是明文保存的，能被查到，也会进备份。放进保险箱更合适。');
  }
  const setup = h('div', { class: 'setup', hidden: true },
    h('div', { class: 'setup-head' }, h('span', { class: 'lbl' }, '识别为'), kindChip, kindHint, h('span', { class: 'acts' }, dirBtn, pickBtn)),
    secBanner, fileChips, preview,
    remindRow, vaultRow, optRow,
    h('div', { class: 'setup-foot' }, laterRow, privRow,
      h('span', { class: 'spacer' }), h('span', { class: 'help' }, h('kbd', {}, MAC ? '⌘' : 'Ctrl'), h('kbd', {}, 'Enter')),
      cancelBtn, addBtn));
  /* 手机上：“取消 / 添加”固定在键盘上方（设置面板里的那一对在手机上不显示） */
  const barSum = h('span', { class: 'sum' });
  const barAdd = h('button', { class: 'btn primary', onclick: submit }, '添加');
  const addbar = h('div', { class: 'addbar', hidden: true }, barSum, h('button', { class: 'btn', onclick: cancelAdd }, '取消'), barAdd);
  const out = h('div', { class: 'out', 'aria-live': 'polite' });
  /* 字标：pkbs 四个单线字母，和 design/brand/wordmark.svg 是同一份路径（出处 design/build/brand.mjs）。颜色跟着主题走。 */
  function wordmark() {
    const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 -2 80 36'); svg.setAttribute('aria-hidden', 'true');
    svg.innerHTML = '<g fill="none" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round">'
      + '<path d="M2 8V32M2 16a8 8 0 1 0 16 0a8 8 0 1 0-16 0" stroke="var(--accent)"/>'
      + '<path transform="translate(23.2 0)" d="M2 0V24M2 17.5 11.5 8M5.6 14 12.5 24" stroke="var(--text)"/>'
      + '<path transform="translate(41.4 0)" d="M2 0V24M2 16a8 8 0 1 0 16 0a8 8 0 1 0-16 0" stroke="var(--text)"/>'
      + '<path transform="translate(64.6 0)" d="M11.6 11.2C10.4 9 8.6 8 6.6 8C3.8 8 2 9.6 2 11.8C2 17 12 14.6 12 20C12 22.4 9.9 24 7 24C4.6 24 2.6 22.8 1.6 20.6" stroke="var(--text)"/></g>';
    return svg;
  }
  const kb = t => h('kbd', {}, t);
  const miniHint = state.mini ? h('p', { class: 'hint mini-hint' }, kb('/'), ' 命令　', kb(MAC ? '⌘' : 'Ctrl'), ' ', kb('I'), ' 添加　', kb('Esc'), ' 关闭窗口') : null;
  const stage = h('main', { class: 'stage home' }, state.mini ? null : h('h1', { class: 'logo', 'aria-label': 'pkbs' }, wordmark()), box, quick, weekline, miniHint, guide, dueBox, filters, setup, out);

  function fillCats() {
    for (const [sel, first] of [[fCat, '全部分类'], [aCat, '自动']]) {
      sel.replaceChildren(h('option', { value: '' }, first), ...(sel === aCat ? ownCats() : cats()).map(c => h('option', { value: c.name, selected: c.name === cat }, catName(c.name) + (c.local_only ? '（仅本地）' : ''))));
      sel.value = cat;
    }
  }
  function drawChips() {
    const mk = (text, drop, cls) => h('span', { class: 'cmdchip' + (cls ? ' ' + cls : '') }, text, h('button', { 'aria-label': '去掉 ' + text, onclick: () => { drop(); drawChips(); update(); ta.focus(); } }, icon('x', 's14')));
    chipsEl.replaceChildren(...[imp ? mk('/导入', () => { imp = false; }) : null, later ? mk('/待看', () => { later = false; }) : null,
      cmd ? mk('/' + cmd[0], () => { cmd = null; }) : null, cat ? mk('/' + catName(cat), () => { cat = ''; }) : null, ...findTags.map(t => mk('#' + t, () => { findTags = findTags.filter(x => x !== t); })),
      findAny.length ? mk('#' + findAny.join(' 或 '), () => { findAny = []; }, 'any') : null,
      ...findNot.map(t => mk('-#' + t, () => { findNot = findNot.filter(x => x !== t); }, 'neg'))].filter(Boolean));
    laterBox.checked = later;
    if (!add) ta.placeholder = cmd && cmd[0] === '回顾' ? '后面可以跟天数，例如 30' : cmd && cmd[0] === '排行' ? '在项目里找，例如 rag' : listable() ? '回车列出，或输入词筛选' : findNot.length ? '输入词，在不带这些标签的文档里找' : '搜索，或输入 / 使用命令';
    fType.value = cmd && cmd[4] ? cmd[4] : ''; fCat.value = cat; aCat.value = cat;
    markFilters();
  }
  function setMode(on) {
    if (on && !state.me) return loginDialog();
    if (on && !can('write')) return toast('这个令牌只有读权限，不能添加', true);
    if (on && !add && busy && !adding) stopOut();                     // 还在路上的查找不要了：它回来时不再往结果区画
    add = on; box.classList.toggle('add', on); plus.setAttribute('aria-pressed', String(on));
    if (on && chipCount()) { clearTags(); drawChips(); }   // 添加时的 #词 是给网址打标签，不是查找的标签小块
    plus.title = on ? '回到查找（Esc）' : '添加（Ctrl+I）'; plus.setAttribute('aria-label', plus.title);
    ta.placeholder = on ? '粘贴链接、写点什么，或拖入文件' : '搜索，或输入 / 使用命令';
    if (!on) { setBig(false); files.length = 0; imp = false; drawChips(); }
    else { searched = false; out.replaceChildren(); }
    goBtn.replaceChildren(icon(on ? 'down' : 'search')); goBtn.title = on ? '展开输入框' : '搜索'; goBtn.setAttribute('aria-label', goBtn.title);
    update(); ta.focus();
  }
  function setBig(on) { big = on; box.classList.toggle('big', on); if (add) goBtn.replaceChildren(icon(on ? 'up' : 'down')); grow(); }
  function grow() { if (big) { ta.style.height = ''; return; } ta.style.height = '24px'; ta.style.height = Math.max(24, Math.min(ta.scrollHeight, 192)) + 'px'; box.classList.toggle('multi', ta.scrollHeight > 30); }
  function parse() {
    const text = ta.value;
    const urls = [...new Set((text.match(URL_RE) || []).map(u => u.replace(/[.,;:!?)\]]+$/, '')))];
    const rest = text.replace(URL_RE, ' ').split('\n').map(s => s.trim()).filter(Boolean).join(' ').trim();
    return { urls, rest, text: text.trim() };
  }
  /* 不写命令时按内容识别：全是链接 → 网页或开源；有成段的文字 → 笔记 */
  function detect(p) {
    if (cmd && ['开源', '网页', '网址', '笔记', '备忘', '提醒', '加密'].includes(cmd[0])) return cmd[0];
    if (!p.text) return files.length ? '文件' : '';
    const auto = p.urls.length && p.urls.every(u => REPO_RE.test(u)) ? '开源' : '网页';
    if (imp && p.urls.length) return auto;                       // 导入：文字里的每个链接都处理
    if (p.urls.length && p.rest.length < 40) return auto;
    if (later) return '备忘';                                    // 待看的文字原样存
    return p.text.length <= 120 && !p.text.includes('\n') ? '备忘' : '笔记';
  }
  function update() {
    grow();
    const p = parse(), kind = add ? detect(p) : '';
    const showSetup = add && (!!p.text || files.length > 0 || imp);
    setup.hidden = !showSetup; filters.hidden = add || !searched || !!(cmd && (['提醒', '加密', '回顾', '排行'].includes(cmd[0]) || (cmd[0] === '网址' && inLinkList)));
    const idle = !add && !searched && !p.text;
    const emptyLib = !!(state.me && state.me.counts && state.me.counts.items === 0);
    quick.hidden = !idle || emptyLib; guide.hidden = !idle || !emptyLib || !state.me;
    weekline.hidden = !idle || emptyLib || !weekline.childElementCount;
    dueBox.hidden = !idle || !dueBox.childElementCount;
    stage.classList.toggle('home', !searched && !showSetup && !out.childElementCount);
    addbar.hidden = !showSetup; document.body.classList.toggle('has-addbar', showSetup);
    markFilters();
    if (showSetup) {
      kindSel.value = kind || '文件'; kindName.textContent = kind || '文件';
      const repos = p.urls.filter(u => REPO_RE.test(u)).length, bits = [];
      if (kind === '开源') { bits.push(`${repos} 个项目`); if (p.urls.length > repos) bits.push(`另有 ${p.urls.length - repos} 个不是项目地址，会跳过`); }
      else if (kind === '网页') bits.push(p.urls.length === 1 ? p.urls[0].split('/')[2] : `${p.urls.length} 个链接`);
      else if (kind === '笔记') bits.push(`${p.text.length} 字` + (p.urls.length ? '，里面的链接原样保留、不抓取' : ''));
      else if (kind === '备忘') bits.push(`${p.text.length} 字，原样保存，不交给模型`);
      else if (kind === '网址') bits.push(p.urls.length ? `${p.urls.length} 个网址，只存链接不抓全文` : (files.length ? '从文件里取网址，只存链接不抓全文' : '还没有网址'));
      drawSecret(kind, p.text);
      const isV = kind === '加密', isR = kind === '提醒', direct = kind === '备忘' || kind === '网址' || isR || isV;
      remindRow.hidden = !isR; vaultRow.hidden = !isV; optRow.hidden = isR || isV; laterRow.hidden = isR || isV; pickBtn.hidden = isR || isV;
      if (isV) {
        bits.push('在这台设备上加密，服务器只存密文；不交给模型，Agent 查不到');
        if (!vState) { vState = {}; api('GET', '/v1/vault').then(r => { vState = r; update(); }).catch(e => { vState = { error: e.message }; update(); }); }
        vHint.textContent = !window.isSecureContext ? '页面不是通过 HTTPS 或 localhost 打开的，不能加密' : vState.error ? vState.error
          : vState.exists === false ? (vState.web_unlock ? '还没有保险箱，点“添加”时先设主密码' : '还没有保险箱：先在浏览器扩展里建，或在命令行运行 kb vault init')
          : '名称是明文，靠它搜索——别把密码本身写进名称';
      }
      if (isR) { bits.push(remindIsPast() ? '认出的时间已经过了' : '不进知识库，Agent 查不到'); drawPast(); scheduleRemind(p.text); rExamples.hidden = !p.text || !!rDue.value || rPending; }
      catRow.hidden = direct; privRow.hidden = direct; topicRow.hidden = kind !== '网址'; noteRow.hidden = kind === '备忘' || kind === '笔记';
      noteRow.classList.toggle('wide', true);
      dirBtn.hidden = !imp; schedulePreview(p, kind);
      if (files.length) bits.push(`${files.length} 个文件`);
      kindHint.textContent = imp && !p.text && !files.length ? '拖入或选择：链接清单（txt）、浏览器书签（html）、一批文档或整个文件夹' : bits.join(' · ');
      /* 网址：前后的短词认成标签，预填在标签框里，保存前能看到、能改；像一句话的仍然是说明 */
      const lines = kind === '网址' ? ta.value.split('\n').map(parseLinkLine).filter(Boolean) : [];
      if (kind === '网址' && lines.length === 1) {
        if (!tagsEdited) tags.value = lines[0].tags.join('，');
        if (!noteEdited) note.value = lines[0].note;
        tagHint.hidden = !lines[0].tags.length || tagsEdited;
        tagHint.textContent = '从网址旁边的文字里认出来的，可以改';
      } else if (kind === '网址' && lines.length > 1) {
        const n = lines.filter(x => x.tags.length).length;
        tagHint.hidden = false;
        tagHint.textContent = (n ? `${n} 行自带标签，各存各的；` : '') + '这里填的加给全部网址';
        if (!noteEdited) note.value = '';
        noteRow.hidden = true;
      } else {
        tagHint.hidden = true;
        if (!noteEdited) note.value = kind === '笔记' || kind === '备忘' ? '' : p.rest.slice(0, 500);
      }
      fileChips.hidden = !files.length;
      fileChips.replaceChildren(...files.map((f, i) => h('span', { class: 'chip' }, h('span', {}, f.name),
        h('button', { 'aria-label': '去掉 ' + f.name, onclick: () => { files.splice(i, 1); update(); } }, icon('x', 's14')))));
      addBtn.disabled = busy || (kind === '开源' && !repos && !files.length) || (kind === '网址' && !p.urls.length && !files.length) || (isR && (!p.text || !rDue.value || remindIsPast()))
        || (isV && (!p.text || !vLabel.value.trim() || !window.isSecureContext || !vState || vState.exists === undefined || (vState.exists === false && !vState.web_unlock)));
      barAdd.disabled = addBtn.disabled;
      barSum.textContent = [kind || '文件', bits[0] || ''].filter(Boolean).join(' · ');
    }
  }
  const OK_EXT = /\.(md|markdown|txt|text|pdf|docx|html?|mht(?:ml)?|png|jpe?g|webp|gif|url|urls|list)$/i;       // 和 convert.EXT_KIND、linklist.LIST_EXT 对着（tests/test_t89.py 查）
  function addFiles(list, fromDir) {
    if (!state.me) return loginDialog();
    if (!can('write')) return toast('这个令牌只有读权限，不能添加', true);
    const max = (state.me.max_upload_mb || 30) * 1024 * 1024;
    let skipped = 0;
    for (const f of list) {
      if (fromDir && (!OK_EXT.test(f.name) || /(^|\/)\./.test(f.webkitRelativePath || f.name))) { skipped++; continue; }
      if (files.length >= 500) { toast('一次最多 500 个文件，多出来的没有加入。更多的请用命令行 kb add <目录>', true); break; }
      if (f.size > max) { toast(`${f.name} 超过 ${state.me.max_upload_mb} MB，无法上传`, true); continue; }
      if (f.size === 0) { toast(`${f.name} 是空文件`, true); continue; }
      if (!files.some(x => x.name === f.name && x.size === f.size)) files.push(f);
    }
    if (skipped) toast(`跳过了 ${skipped} 个不支持或隐藏的文件`);
    if (!add) setMode(true); else update();
  }
  /* 提醒：边写边让服务器认时间，认出来的填进时间框；手动改过之后不再覆盖 */
  function scheduleRemind(text) {
    if (text === rKey) return;
    rKey = text; clearTimeout(rTimer); rPending = true;
    rTimer = setTimeout(async () => {
      try {
        const r = await api('POST', '/v1/reminders/parse', { text, tz_offset: new Date().getTimezoneOffset(), tz: TZ_NAME });
        if (text !== rKey) return;
        rPending = false;
        if (!rEdited) { rDue.value = r.due_at ? localInput(r.due_at) : ''; rRecur.value = (r.recur || '').split(':')[0]; rPast = !!r.in_past; }
        rHint.textContent = r.due_at ? `${rEdited ? '' : dueText(r.due_at) + ' · '}提醒内容：${r.text}` : '';
        update();
      } catch (e) { rPending = false; rHint.textContent = e.message; }
    }, 250);
  }
  /* 提醒列表里的一行 */
  function Remind(r, refresh) {
    const act = async body => { try { const res = await api('POST', '/v1/reminders/' + r.id, { ...body, tz_offset: new Date().getTimezoneOffset(), tz: TZ_NAME }); toast(res.message || '好了'); refresh(); } catch (e) { fail(e); } };
    const at = (days, hour) => { const d = new Date(); d.setDate(d.getDate() + days); d.setHours(hour, 0, 0, 0); return d.getTime() / 1000; };
    const snooze = h('select', { class: 'select sm', 'aria-label': '推迟', onchange: () => {
      const v = snooze.value; snooze.value = '';
      if (v === 'h') act({ action: 'snooze', minutes: 60 }); else if (v === 'e') act({ action: 'snooze', due: at(new Date().getHours() >= 20 ? 1 : 0, 20) });
      else if (v === 't') act({ action: 'snooze', due: at(1, 9) }); else if (v === 'w') act({ action: 'snooze', due: at(7, 9) });
    } }, h('option', { value: '' }, '推迟…'), h('option', { value: 'h' }, '1 小时后'), h('option', { value: 'e' }, '晚上 8 点'), h('option', { value: 't' }, '明天 9 点'), h('option', { value: 'w' }, '一周后'));
    const done = r.status === 'done';
    return h('div', { class: 'remind' + (r.overdue ? ' overdue' : '') + (done ? ' done' : '') },
      h('button', { class: 'tick', title: done ? '恢复' : '完成', 'aria-label': done ? '恢复' : '完成', onclick: async ev => { const b = ev.currentTarget; if (b.disabled) return; b.disabled = true; await act({ action: done ? 'undo' : 'done' }); b.disabled = false; } }, icon('check', 's14')),
      h('div', { class: 'body' }, h('div', { class: 'text' }, r.text),
        h('div', { class: 'meta' }, h('span', { class: r.overdue ? 'due' : '' }, (r.overdue ? '已到期 · ' : '') + dueText(r.due_at)), r.recur ? h('span', { class: 'tag' }, r.recur_label) : null)),
      done ? null : snooze,
      h('button', { class: 'ic sq', title: '删除', 'aria-label': '删除', onclick: async () => { if (await confirmBox('删除这条提醒？', r.text, '删除', true)) act({ action: 'delete' }); } }, icon('trash', 's16')));
  }
  async function doReminders(q, all) {
    searched = true; busy = true; update();
    try {
      const res = await fresh(api('GET', `/v1/reminders?which=${all ? 'all' : 'todo'}&q=${encodeURIComponent(q)}`));
      const again = () => { if (searched && !add && cmd && cmd[0] === '提醒') doReminders(q, all); loadDue(); };   // 人已经离开这个列表了就不重画
      const head = h('div', { class: 'section-title' }, `${all ? '全部提醒' : '未完成的提醒'} ${res.reminders.length} 条` + (res.push ? '' : ' · 没有配置推送，到期只在这里提示'), h('span', { class: 'spacer' }),
        h('button', { class: 'btn sm ghost', onclick: () => doReminders(q, !all) }, all ? '只看未完成' : '包括已完成'));
      out.replaceChildren(head, res.reminders.length ? h('div', { class: 'reminds' }, res.reminders.map(r => Remind(r, again)))
        : h('div', { class: 'empty' }, h('b', {}, q ? '没有找到' : '没有未完成的提醒'), '点左边的加号，输入 /提醒 再写一句带时间的话，例如“明天 9 点 给服务器续费”。'));
    } catch (e) { out.replaceChildren(failNote(e, () => doReminders(q, all))); }
    busy = false; update();
  }
  /* /加密：只能按名称找。内容是密文，服务器和这个页面（没解锁时）都看不到 */
  async function doVault(q) {
    searched = true; busy = true; update();
    try {
      const [st, res] = await fresh(Promise.all([api('GET', '/v1/vault'), api('GET', '/v1/vault/items?q=' + encodeURIComponent(q))]));
      const again = () => { if (searched && !add && cmd && cmd[0] === '加密') doVault(q); };
      const lockBtn = h('button', { class: 'btn sm ghost', hidden: !vaultKeys, onclick: () => { lockVault(); again(); } }, '锁上');
      const row = it => {
        const view = async () => {
          try {
            const keys = await unlockVault(); if (!keys) return;
            lockBtn.hidden = false;                       // 解开了：标题右边出现“锁上”（T88；以前要再搜一次才看得到）
            const text = await window.Vault.decrypt(keys, await api('GET', '/v1/vault/items/' + it.id));
            const pre = h('pre', { class: 'secret' }, text);
            const copy = await dialog(it.label, h('div', { class: 'stack' }, pre, h('p', { class: 'help' }, '一分钟后自动关闭。')), [{ label: '复制', value: 'copy' }, { label: '关闭', value: false, cls: 'primary' }], 60000);
            if (copy === 'copy') { await navigator.clipboard.writeText(text); toast('已复制。用完记得清掉剪贴板'); }
          } catch (e) { fail(e); }
        };
        const rename = async () => {
          const got = await askSecret('修改名称', '名称是明文，别把密码本身写进去。', [{ label: '名称', value: it.label, plain: true }], '保存');
          if (got && got[0].trim() && got[0].trim() !== it.label) { try { await api('POST', '/v1/vault/items/' + it.id, { label: got[0].trim() }); again(); } catch (e) { fail(e); } }
        };
        return h('div', { class: 'remind vrow' }, h('span', { class: 'lock' }, icon('lock')),
          h('div', { class: 'body' }, h('div', { class: 'text' }, it.label), h('div', { class: 'meta' }, fmtTime(it.updated_at), st.web_unlock ? null : h('code', {}, 'kb vault show ' + it.id))),
          st.web_unlock ? h('button', { class: 'btn sm', onclick: view }, '查看') : null,
          h('button', { class: 'btn sm ghost', onclick: rename }, '改名称'),
          h('button', { class: 'ic sq', title: '删除', 'aria-label': '删除', onclick: async () => { if (await confirmBox('删除这一条？', `“${it.label}”会从保险箱里删掉，不能恢复。`, '删除', true)) { try { await api('DELETE', '/v1/vault/items/' + it.id); again(); } catch (e) { fail(e); } } } }, icon('x')));
      };
      const head = h('div', { class: 'section-title' }, !st.exists ? '保险箱' : `保险箱 ${res.items.length} 条 · 只按名称找` + (st.web_unlock ? '' : ' · 内容要在浏览器扩展或命令行里查看'), h('span', { class: 'spacer' }),
        lockBtn);
      out.replaceChildren(head, res.items.length ? h('div', { class: 'reminds' }, res.items.map(row))
        : h('div', { class: 'empty' }, h('b', {}, !st.exists ? '还没有保险箱' : q ? '没有这个名称的' : '保险箱是空的'),
          !st.exists ? (st.web_unlock ? '点左边的加号，输入 /加密 存第一条时会让你设主密码。' : '先在浏览器扩展里建，或在命令行运行 kb vault init 设一个主密码。') : '点左边的加号，输入 /加密，写下内容和一个名称。'));
    } catch (e) { out.replaceChildren(failNote(e, () => doVault(q))); }
    busy = false; update();
  }
  /* 主页上：已经到期的提醒直接列在搜索框下面 */
  function loadDue() {
    if (!state.me || !can('write')) return;
    api('GET', '/v1/reminders?which=due').then(r => {
      dueCount = r.due || 0; drawQuick();
      dueBox.replaceChildren(...(r.reminders.length ? [h('div', { class: 'section-title' }, h('b', {}, '到期的提醒'), h('span', { class: 'num' }, `${r.reminders.length} 条`)), h('div', { class: 'reminds' }, r.reminders.slice(0, 5).map(x => Remind(x, loadDue))),
        r.reminders.length > 5 ? h('div', { class: 'help' }, `还有 ${r.reminders.length - 5} 条，输入 /提醒 查看全部`) : null].filter(Boolean) : []));
      update();
      document.title = (r.due ? `(${r.due}) ` : '') + document.title.replace(/^\(\d+\) /, '');
    }).catch(() => { /* 附加信息 */ });
  }
  /* 导入前的预览：链接清单和书签文件里有多少个网址、多少已经在库里 */
  function schedulePreview(p, kind) {
    const lists = files.filter(f => /\.(txt|text|html?|url|urls|list)$/i.test(f.name) && f.size < 8e6);
    const key = kind + '|' + lists.map(f => f.name + f.size).join(',') + '|' + (imp || kind === '网址' ? p.urls.join(',') : '');
    if (key === pvKey) return;
    pvKey = key; clearTimeout(pvTimer);
    if (!lists.length && !(imp && p.urls.length > 1)) { preview.hidden = true; return; }
    pvTimer = setTimeout(async () => {
      try {
        const urls = new Set(imp || kind === '网址' ? p.urls : []);
        let marks = 0;
        for (const f of lists) { const t = await f.text(); if (t.includes('NETSCAPE-Bookmark-file')) marks++; (t.match(URL_RE) || []).forEach(u => urls.add(u.replace(/[.,;:!?)\]"]+$/, ''))); }
        if (!urls.size || key !== pvKey) { preview.hidden = true; return; }
        const all = [...urls];
        if (all.length > 2000) { preview.hidden = false; preview.textContent = `共 ${all.length} 个链接，超过一次 2000 个的上限。请拆成几份，或用命令行。`; return; }
        const r = await api('POST', '/v1/import/preview', { urls: all });
        if (key !== pvKey) return;
        preview.hidden = false;
        preview.textContent = `预览：共 ${r.total} 个链接，其中 ${r.known} 个已经在库里` + (marks ? `；有 ${marks} 个浏览器书签文件，会按文件夹分主题存为网址，不抓全文` : (kind === '网址' ? '' : '；其余的会逐个抓取全文，遵守抓取间隔，可能要一阵子'));
      } catch (e) { preview.hidden = true; }
    }, 400);
  }
  const b64 = file => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] || ''); r.onerror = () => rej(new Error('读取文件失败：' + file.name)); r.readAsDataURL(file); });
  function reset() { ta.value = ''; files.length = 0; note.value = ''; tags.value = ''; topic.value = ''; priv.checked = false; noteEdited = false; tagsEdited = false; vLabel.value = ''; vState = null; rEdited = false; rPast = false; rKey = ''; rDue.value = ''; rRecur.value = ''; rHint.textContent = ''; cmd = null; cat = ''; clearTags(); later = false; imp = false; pvKey = ''; preview.hidden = true; drawChips(); update(); }

  /* ----- 斜杠命令菜单 ----- */
  function menu() {
    const typing = add ? null : hashTyping(ta.value);
    if (typing !== null) return tagMenu(typing);
    const m = /^\/(\S*)$/.exec(ta.value);
    if (!m) return closeMenu();
    slash.setAttribute('aria-label', '命令');
    const k = m[1].toLowerCase();
    const hit = matchCommands(k, add);
    const hitCats = (add ? ownCats() : cats()).filter(c => !k || c.name.toLowerCase().startsWith(k) || catName(c.name).toLowerCase().startsWith(k));
    /* 这个模式下不能用的命令置灰并写原因，不等选了之后才提示 */
    const why = c => commandBlocked(c, add) || (WRITE_ONLY.includes(c[0]) && !can('write') ? '这个令牌只有读权限' : '');     // 只读令牌碰不到提醒和保险箱：以前点了才报错（T99）
    menuItems = [...hit.filter(c => !why(c)).map(c => ({ cmd: c })), ...hitCats.map(c => ({ cat: c.name }))];
    if (!hit.length && !hitCats.length) return closeMenu();
    menuSel = Math.min(menuSel, Math.max(0, menuItems.length - 1));
    let n = 0;
    const name = label => (k && label.toLowerCase().startsWith(k) ? [h('mark', {}, label.slice(0, k.length)), label.slice(k.length)] : label);
    const opt = (ic, label, desc, alias, on, item) => {
      const i = on ? n++ : -1;
      return h('div', { class: 'opt' + (on ? '' : ' off') + (i === menuSel ? ' sel' : ''), role: 'option', id: on ? 'slash-opt-' + i : null, 'aria-selected': String(i === menuSel), 'aria-disabled': on ? null : 'true',
        onmousedown: e => { e.preventDefault(); if (on) pick(item); } }, icon(ic), h('b', {}, name(label)), h('span', {}, desc), alias ? h('code', {}, alias) : null);
    };
    const usable = hit.filter(c => !why(c)), off = hit.filter(c => why(c));
    slash.replaceChildren(h('div', { class: 'list' },
      hit.length ? h('div', { class: 'menu-label' }, '快捷') : null,
      ...usable.map(c => opt(CMD_ICON[c[0]], c[0], add ? c[3] : c[2], c[1].split(' ').slice(0, 2).map(a => '/' + a).join(' '), true, { cmd: c })),
      ...off.map(c => opt(CMD_ICON[c[0]], c[0], why(c), '', false, null)),
      hitCats.length ? h('div', { class: 'menu-label' }, '分类') : null,
      ...hitCats.map(c => opt('folder', catName(c.name), (add ? '存到这个分类' : '只在这个分类里找') + (c.description ? ' · ' + c.description : ''), '', true, { cat: c.name }))),
      menuFoot(!add));
    menuShown();
    const cur = slash.querySelector('.opt.sel'); if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: 'nearest' });
  }
  const menuFoot = hashHint => h('div', { class: 'foot' }, h('span', {}, h('kbd', {}, '↑'), ' ', h('kbd', {}, '↓'), ' 选择'), h('span', {}, h('kbd', {}, 'Enter'), ' 确认'), h('span', {}, h('kbd', {}, 'Esc'), ' 关闭'),
    hashHint === 'tag' ? h('span', {}, h('kbd', {}, '#a|b'), ' 或 ', h('kbd', {}, '-#a'), ' 不带') : hashHint ? h('span', {}, h('kbd', {}, '#'), ' 按标签找') : null);
  /* 标签菜单（T40）：输入框末尾在打“#词”时，列出名字里有这几个字的已有标签，开头就对上的在前，其次按篇数 */
  function tagMenu(w) {
    clearTimeout(tagTimer);
    const draw = () => {
      if (hashTyping(ta.value) !== w) return;
      const k = w.toLowerCase();
      menuItems = tagItems.map(t => ({ tag: t.name }));
      if (!menuItems.length) return closeMenu();
      menuSel = Math.min(menuSel, menuItems.length - 1);
      const name = n => { const i = k ? n.toLowerCase().indexOf(k) : -1; return i < 0 ? n : [n.slice(0, i), h('mark', {}, n.slice(i, i + k.length)), n.slice(i + k.length)]; };
      slash.setAttribute('aria-label', '标签');
      slash.replaceChildren(h('div', { class: 'list' }, h('div', { class: 'menu-label' }, '标签'),
        ...tagItems.map((t, i) => h('div', { class: 'opt' + (i === menuSel ? ' sel' : ''), role: 'option', id: 'slash-opt-' + i, 'aria-selected': String(i === menuSel),
          onmousedown: e => { e.preventDefault(); pick({ tag: t.name }); } }, icon('tag'), h('b', {}, name(t.name)), h('span', {}, `${t.count} 篇`)))), menuFoot('tag'));
      menuShown();
      const cur = slash.querySelector('.opt.sel'); if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: 'nearest' });
    };
    if (tagKey === w) return draw();                       // 上下键移动时不重新请求
    tagTimer = setTimeout(async () => {
      try {
        const r = await api('GET', '/v1/tags?limit=' + (w ? 50 : 8 + allTagNames().length) + '&q=' + encodeURIComponent(w));
        if (hashTyping(ta.value) !== w) return;
        const k = w.toLowerCase();
        tagKey = w; menuSel = 0;
        const ex = exactTags(), have = new Set(allTagNames().map(t => tagNorm(t, ex)));      // 已经选了的不列（T46）
        tagItems = r.tags.filter(t => !have.has(tagNorm(t.name, ex))).map((t, i) => [t, i]).sort((a, b) => (b[0].name.toLowerCase().startsWith(k) - a[0].name.toLowerCase().startsWith(k)) || a[1] - b[1]).map(x => x[0]).slice(0, 8);
        draw();
      } catch (e) { closeMenu(); }
    }, 150);
  }
  /* 加一个标签小块（T46：几个要同时带，最多 5 个；认出来是同一个的不重复加）。和“最近、待看、提醒、加密、排行、回顾”这些列表命令不一起用 */
  const TAGS_MAX = 5;
  function addTag(name) {
    const ex = exactTags();
    if (!findTags.some(t => tagNorm(t, ex) === tagNorm(name, ex))) {
      if (chipCount() >= TAGS_MAX) toast(`最多 ${TAGS_MAX} 个标签`, true);
      else findTags = [...findTags, name];
    }
    later = false;
    if (cmd && !cmd[4]) cmd = null;
    drawChips(); update();
  }
  /* T64：“带其中任何一个”的小块只有一个，再来就并进去（里面最多 5 个）；只有一个标签时就是普通的小块。“不带”的每个标签一个小块 */
  function addScope(kind, names) {
    const ex = exactTags(), same = (a, b) => tagNorm(a, ex) === tagNorm(b, ex);
    if (kind === 'not') {
      for (const n of names) {
        if (findNot.some(t => same(t, n))) continue;
        if (chipCount() >= TAGS_MAX) { toast(`最多 ${TAGS_MAX} 个标签`, true); break; }
        findNot = [...findNot, n];
      }
    } else {
      const all = findAny.slice();
      for (const n of names) if (!all.some(t => same(t, n)) && !findTags.some(t => same(t, n))) all.push(n);
      if (all.length < 2 && !findAny.length) return all.length ? addTag(all[0]) : undefined;
      if (all.length > TAGS_MAX) toast(`“或”里最多 ${TAGS_MAX} 个标签`, true);
      else if (!findAny.length && chipCount() >= TAGS_MAX) toast(`最多 ${TAGS_MAX} 个标签`, true);
      else findAny = all;
    }
    later = false;
    if (cmd && !cmd[4]) cmd = null;
    drawChips(); update();
  }
  /* 结果、阅读区、回顾页里点一个标签：只用这个标签列出（别的标签小块也清掉） */
  function byTag(name) {
    cmd = null; cat = ''; later = false; ta.value = ''; clearTags(); closeMenu();
    addTag(name); window.scrollTo({ top: 0 }); submit();
  }
  function closeMenu() { slash.hidden = true; menuSel = 0; tagKey = null; ta.setAttribute('aria-expanded', 'false'); ta.removeAttribute('aria-activedescendant'); stage.classList.remove('menu-open'); }
  /* 菜单画出来之后：读屏跟着选中的那一项念（T99，以前只有 aria-selected，焦点在输入框里时念不到）；手机上把首页的留白收起来，不然菜单盖住输入框 */
  function menuShown() {
    slash.hidden = false; ta.setAttribute('aria-expanded', 'true'); stage.classList.add('menu-open');
    if (menuItems.length) ta.setAttribute('aria-activedescendant', 'slash-opt-' + menuSel); else ta.removeAttribute('aria-activedescendant');
  }
  function pick(item, rest) {
    if (item.tag) {
      const tail = hashTail(ta.value) || { not: false, before: [] };      // “-#词”是不带，“#a|词”是带其中任何一个（T64）
      ta.value = ta.value.replace(/(^|[\s,，、;；])[-－]?[#＃][^\s#＃,，、;；]*\s?$/u, '$1').replace(/[\s,，、;；]+$/u, '').trim();
      closeMenu();
      if (tail.not) addScope('not', [...tail.before, item.tag]);
      else if (tail.before.length) addScope('any', [...tail.before, item.tag]);
      else addTag(item.tag);
      ta.focus();
      if (!ta.value && listable()) submit();
      return;
    }
    if (item.cmd && !item.cmd[4]) clearTags();          // 列表命令（最近、待看、提醒……）和标签小块不一起用
    if (item.cat) cat = item.cat;
    else if (item.cmd[0] === '待看') later = true;
    else if (item.cmd[0] === '导入') { if (add) imp = true; else toast('导入只能在添加时用：先点左边的加号'); }
    else if (add && commandBlocked(item.cmd, true)) toast(`“${item.cmd[0]}”只能在查找时用`);
    else cmd = item.cmd;
    ta.value = rest || ''; closeMenu(); drawChips(); update(); ta.focus();
    if (!add && item.cmd && ['最近', '待看', '排行', '回顾'].includes(item.cmd[0]) && !ta.value) submit();
  }
  /* “#词”后面打了空格：标签菜单里正好有这个名字，等于选中。先找写法完全相同的，再按认标签的规则（tagNorm：
     不分大小写，区分大小写的那几个词除外）找（T44） */
  function inlineTag() {
    const w = add || !/\s$/.test(ta.value) ? null : hashTyping(ta.value.slice(0, -1));     // “#a|词 ”认最后一段（T64）
    const ex = exactTags();
    const hit = w && tagKey === w && (tagItems.find(t => t.name === w) || tagItems.find(t => tagNorm(t.name, ex) === tagNorm(w, ex)));
    if (!hit) return false;
    pick({ tag: hit.name });
    return true;
  }
  /* 直接敲完“/g ”这样的命令加空格，也算选中 */
  function inlineCmd() {
    const m = /^\/(\S+)\s([\s\S]*)$/.exec(ta.value);
    if (!m) return false;
    const c = findCmd(m[1]), ct = (add ? ownCats() : cats()).find(x => x.name.toLowerCase() === m[1].toLowerCase());
    if (c && c[5]) { pick({ cmd: c }, m[2]); return true; }
    if (ct) { pick({ cat: ct.name }, m[2]); return true; }
    if (c) toast(`/${c[0]} 在后续版本提供`, true);
    return false;
  }

  /* ----- 查找 ----- */
  function rerun() { if (searched && !add) submit(); }
  /* 结果区的票（T84）：/提醒、/加密、/最近、/回顾、/排行、/网址 都往同一块地方画。后发的先回来时，先发的那次停在 await 上不再往下走 */
  let adding = false;
  const outTicket = latest();
  const fresh = p => { const ok = outTicket(), never = () => new Promise(() => {}); return p.then(v => ok() ? v : never(), e => ok() ? Promise.reject(e) : never()); };
  function stopOut() { outTicket(); if (findCtl) { findCtl.abort(); findCtl = null; } busy = false; }
  let findCtl = null;                                      // 正在路上的那次查找（T83）：再按回车就取消它，按现在的条件重新找
  async function submit() {
    if (busy) {                                            // 列表类命令（/最近、/排行…）在路上时也能重新来：以前回车和改筛选被吞掉（T90）
      if (add || adding) return;
      if (findCtl) { findCtl.abort(); findCtl = null; }
      busy = false; out.replaceChildren(); update();
    }
    if (!state.me) return loginDialog();
    outTicket();
    closeMenu(); inLinkList = false;
    if (add) { update(); if (adding || addBtn.disabled) return; adding = true; try { return await doAdd(); } finally { adding = false; } }   // adding：这一次的 busy 是添加的，不是查找的
    let q = ta.value.trim();
    if (!later && !(cmd && !cmd[4])) {                     // 输入里的“#词”都当作标签，加在已有的小块后面（T40；T46 起不止第一个）
      for (let ht = hashTag(q); ht.tag; ht = hashTag(q)) { ta.value = q = ht.rest; if (ht.kind === 'all') addTag(ht.tag); else addScope(ht.kind, ht.names); }
    }
    if (cmd && cmd[0] === '提醒') return doReminders(q, !!q);
    if (cmd && cmd[0] === '加密') return doVault(q);
    if (later || (cmd && cmd[0] === '最近')) return doRecent(q);
    if (cmd && cmd[0] === '排行') return doRepos(q);
    if (cmd && cmd[0] === '回顾') return doReview(q);
    if (cmd && cmd[0] === '网址' && q && !chipCount()) return doLinks(q);
    if (!q && findNot.length && !listable()) return toast('只有“不带”的标签：再输入一个词，或者加一个要带的标签', true);
    if (!q && !chipCount()) { if (cmd || cat) return doRecent('', true); return; }
    searched = true; busy = true; update();
    out.replaceChildren(h('div', { class: 'section-title' }, h('span', { class: 'spinner' }), fDeep.checked ? '语义检索中，可能需要几十秒…' : '查找中…'), skeleton(3));
    const t0 = performance.now(), ctl = findCtl = new AbortController();
    try {
      const limit = listable() && !q ? 50 : 10;
      const res = await api('POST', '/v1/find', { query: q, tag: findTags.length > 1 ? findTags : (findTags[0] || ''), ...(findAny.length ? { tag_any: findAny } : {}), ...(findNot.length ? { tag_not: findNot } : {}), n: limit, category: cat, type: cmd ? cmd[4] : '', trust: fTrust.value, deep: fDeep.checked, private: fPriv.checked ? 'both' : false, days: fDays.value, sort: fSort.value }, undefined, ctl.signal);
      if (ctl.signal.aborted) return;                       // 回来的时候已经被后一次取消了
      const secs = ((performance.now() - t0) / 1000).toFixed(2);
      /* 换成库里的写法：输入 #redis，库里是 Redis。几个标签时用 tag_names（旧服务器只有 tag） */
      const names = Array.isArray(res.tag_names) ? res.tag_names : (res.tag ? [res.tag] : []);
      if ((findAny.length || findNot.length) && !Array.isArray(res.tag_any_names)) throw new Error('服务器的版本不认“或”和“不带”的标签小块（0.9.0 起才有）。去掉它们再找，或者升级服务器。');
      const anyNames = res.tag_any_names || [], notNames = res.tag_not_names || [];
      if (chipCount() && res.tag_docs) {                    // 服务器认出来只剩一个的“或”并进了 tag_names；库里没有的“不带”不在 tag_not_names 里
        const was = [findTags, findAny, findNot].map(x => x.join('\n')).join('\n\n');
        if (names.length) findTags = names.slice();
        findAny = anyNames.slice();
        if (was !== [findTags, findAny, findNot].map(x => x.join('\n')).join('\n\n')) drawChips();
      }
      const quote = a => a.map(t => `“${t}”`).join(''), shown = names.length ? names : findTags;
      const tagPart = shown.length ? (shown.length > 1 ? '同时带标签' : '带标签') + quote(shown) : '';
      const anyPart = findAny.length ? (tagPart ? '并且带' : '带标签') + findAny.map(t => `“${t}”`).join('或') : '';
      const notPart = findNot.length ? (tagPart || anyPart ? '不带' : '不带标签') + quote(findNot) : '';
      const scope = [tagPart, anyPart, notPart].filter(Boolean).join('、');
      const T = quote(shown), both = !anyPart && !notPart ? (shown.length > 1 ? '同时带标签' : '带标签') : scope;
      const ST = !anyPart && !notPart ? both + T : scope;    // 标题行里说范围的那半句
      if (!res.results.length && chipCount()) out.replaceChildren(tagEmpty(res, q, T, both, names, ST));
      else if (!res.results.length) {
        /* 没有结果：给能直接点的下一步，而不只是一句“换个词” */
        const narrowed = !!(cmd || cat || fTrust.value || fDays.value);
        const steps = [
          narrowed ? h('button', { class: 'btn sm', onclick: () => { cmd = null; cat = ''; fTrust.value = ''; fDays.value = ''; drawChips(); submit(); } }, '去掉筛选再找') : null,
          !fDeep.checked ? h('button', { class: 'btn sm', onclick: () => { fDeep.checked = true; submit(); } }, '用语义检索再找一次') : null,
          can('write') ? h('button', { class: 'btn sm ghost', onclick: () => { ta.value = ''; setMode(true); } }, '存一篇进来') : null].filter(Boolean);
        out.replaceChildren(empty('search', '没有找到', '换一组更少、更准的词；多个词之间是“且”的关系，每多一个结果就更少。', steps.length ? h('div', { class: 'row', style: 'justify-content:center' }, steps) : null));
      }
      else out.replaceChildren(h('div', { class: 'section-title' }, res.mode === 'tag'
        ? h('span', {}, h('b', {}, `${ST}的 ${res.results.length} 篇`), ` · 新的在前${fPriv.checked ? ' · 含私密' : ''}${res.results.length >= limit ? ` · 只列出最新的 ${limit} 篇，加上词可以在里面找` : ''}`)
        : h('span', {}, h('b', {}, `${res.results.length} 条结果`), ` · ${secs} 秒 · ${res.mode === 'query' ? '语义检索' : '关键词'}${fPriv.checked ? ' · 含私密' : ''}${chipCount() ? ` · 只在${ST}的文档里` : ''}`),
        h('span', { class: 'spacer' }), res.mode === 'tag' ? null : fSort),
        h('div', { class: 'results' }, res.results.map(r => Result(r, !!r.private))));
    } catch (e) { if (ctl.signal.aborted) return; out.replaceChildren(banner('bad', [h('b', {}, '查找没有成功。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => submit() }, '重试'))); }
    if (findCtl !== ctl) return;
    findCtl = null;
    busy = false; update();
  }
  /* 带标签小块却没有结果（T40）：没有这个标签、没有文档同时带这几个（T46）、带词没找到、只列出却是空的，各给能直接点的下一步 */
  function tagEmpty(res, q, T, both, names, ST) {
    const mixed = findAny.length || findNot.length;
    const btn = (text, fn, cls) => h('button', { class: 'btn sm' + (cls ? ' ' + cls : ''), onclick: fn }, text);
    const row = steps => (steps = steps.filter(Boolean)).length ? h('div', { class: 'row', style: 'justify-content:center' }, steps) : null;
    /* 去掉一个小块：服务器给的写法和小块的顺序一样时按位置去，不然按认标签的规则去 */
    const drop = w => { const i = names.length === findTags.length ? names.indexOf(w) : -1, ex = exactTags();
      findTags = i >= 0 ? findTags.filter((_, j) => j !== i) : findTags.filter(t => tagNorm(t, ex) !== tagNorm(w, ex)); };
    if (!res.tag_docs) {
      const missing = Array.isArray(res.tag_missing) ? res.tag_missing : null;
      const anyGone = findAny.length && Array.isArray(res.tag_any_missing) && res.tag_any_missing.length >= findAny.length;
      if (anyGone && !(missing && missing.length))
        return empty('tag', `没有文档带标签${findAny.map(t => `“${t}”`).join('或')}`, '标签不分大小写。输入 # 和几个字，可以从已有的标签里选。',
          row([btn(`去掉 #${findAny.join(' 或 ')}`, () => { findAny = []; drawChips(); if (ta.value.trim() || chipCount()) submit(); else { searched = false; out.replaceChildren(); update(); } })]));
      if ((chipCount() > 1 || !findTags.length) && missing && !missing.length)
        return empty('tag', mixed ? '没有文档符合这几个标签条件' : '没有文档同时带这几个标签', mixed ? '去掉一个试试。' : '少选一个试试。',
          row([...findTags.map(t => btn(`去掉 #${t}`, () => { findTags = findTags.filter(x => x !== t); drawChips(); submit(); })),
            findAny.length ? btn(`去掉 #${findAny.join(' 或 ')}`, () => { findAny = []; drawChips(); submit(); }) : null,
            ...findNot.map(t => btn(`去掉 -#${t}`, () => { findNot = findNot.filter(x => x !== t); drawChips(); submit(); }))]));
      const w = (missing && missing[0]) || res.tag || findTags[0];
      return empty('tag', `没有文档带标签“${w}”`, '标签不分大小写。输入 # 和几个字，可以从已有的标签里选。',
        row([btn(`把 ${w} 当作词来找`, () => { drop(w); ta.value = (w + ' ' + q).trim(); drawChips(); submit(); })]));
    }
    if (q) return empty('search', `${ST}的文档里没有找到`, '换一组更少、更准的词，或者不限标签再找。',
      row([!listable() ? null : btn(mixed ? '只列出这些文档' : `只列出${both === '带标签' ? '带' : '同时带'}${T}的`, () => { ta.value = ''; submit(); }), btn('不限标签再找', () => { clearTags(); drawChips(); submit(); }),
        !fDeep.checked ? btn('用语义检索再找一次', () => { fDeep.checked = true; submit(); }) : null]));
    const narrowed = !!(cmd || cat || fTrust.value || fDays.value);
    return empty('tag', `这里没有列出${ST}的文档`, narrowed ? '它们都不在筛选的范围里。' : '备忘不在这里列出，用 /备忘 看；刚存的要等同步之后才有。',
      narrowed ? row([btn('去掉筛选再找', () => { cmd = null; cat = ''; fTrust.value = ''; fDays.value = ''; drawChips(); submit(); })]) : null);
  }
  /* /最近：按天分组。后面跟数字是最近几天，跟文字是在标题和来源里找 */
  async function doRecent(q, byFilter) {
    searched = true; busy = true; update();
    out.replaceChildren(skeleton(3));
    const days = /^\d{1,3}$/.test(q) ? q : '';
    const type = cmd && cmd[4] ? cmd[4] : '';
    const lt = later ? (q ? 'all' : '1') : '';
    try {
      const res = await fresh(api('GET', `/v1/recent?n=${days || later ? 50 : 20}&days=${days}&q=${encodeURIComponent(days ? '' : q)}&type=${type}&category=${encodeURIComponent(cat)}&later=${lt}`));
      if (later && !res.items.length) out.replaceChildren(empty('later', q ? '待看里没有找到' : '待看队列是空的', '点左边的加号，用 /待看 把想以后再看的链接或文字放进来。', can('write') ? h('button', { class: 'btn sm', onclick: () => { reset(); later = true; setMode(true); drawChips(); } }, '放一条进来') : null));
      else if (later) out.replaceChildren(h('div', { class: 'section-title' }, q ? `待看里找到 ${res.items.length} 条` : res.items.length >= 50 && state.me.counts && state.me.counts.later > res.items.length ? `还没看的 ${state.me.counts.later} 条 · 只列出先存的 ${res.items.length} 条` : `还没看的 ${res.items.length} 条 · 先存的在前`),
        h('div', { class: 'results' }, res.items.map(it => Result({ id: SEARCHABLE.includes(it.status) ? it.id : '', editId: it.id, title: it.title || it.source, category: it.category, source_type: it.kind, state: it.status, when: it.added_at, later: it.later }, false))));
      else
if (!res.items.length) out.replaceChildren(empty('history', '没有内容', byFilter ? '这个范围里还没有存过东西。' : '这段时间没有添加过内容。'));
      else {
        const day = ts => { const d = new Date(ts * 1000), n = new Date(), diff = Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000); return diff <= 0 ? '今天' : diff === 1 ? '昨天' : diff < 7 ? '本周' : '更早'; };
        const groups = new Map();
        for (const it of res.items) { const k = day(it.added_at); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(it); }
        out.replaceChildren(...[...groups].flatMap(([k, items]) => [h('div', { class: 'section-title' }, k),
          h('div', { class: 'results' }, items.map(it => Result({ id: SEARCHABLE.includes(it.status) ? it.id : '', editId: it.id, title: it.title || it.source, category: it.category, source_type: it.kind, state: it.status, when: it.added_at }, false)))]));
      }
    } catch (e) { out.replaceChildren(failNote(e, () => doRecent(q, byFilter))); }
    busy = false; update();
  }
  /* /回顾：这段时间存了什么、哪些待看还没看、三篇以前存的。后面跟 1–2 位数字是天数（设计 3.16） */
  let reviewSeed = 0;
  const isoWeek = () => {
    const d = new Date(), t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
    t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7));
    return `${t.getUTCFullYear()}-W${String(Math.ceil(((t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 86400000 + 1) / 7)).padStart(2, '0')}`;
  };
  const seenWeek = () => { try { localStorage.setItem('kb-review-seen', isoWeek()); } catch (e) { /* 存不了就下次还提示 */ } weekline.replaceChildren(); update(); };
  /* 空闲主页上的一行：这一周存了几篇、待看里几篇没看。不是通知：点开或关掉之后这一周不再出现 */
  function drawWeekline() {
    const c = (state.me && state.me.counts) || {};
    let seen = ''; try { seen = localStorage.getItem('kb-review-seen') || ''; } catch (e) { /* 同上 */ }
    if (!state.me || state.mini || !(c.week_added > 0 || c.later > 0) || seen === isoWeek()) { weekline.replaceChildren(); return update(); }
    const parts = [c.week_added > 0 ? ['这一周存了 ', h('b', {}, String(c.week_added)), ' 篇'] : null, c.later > 0 ? ['待看里有 ', h('b', {}, String(c.later)), ' 篇还没看'] : null].filter(Boolean);
    weekline.replaceChildren(icon('spark', 's16'), h('span', {}, parts.length > 1 ? [parts[0], '，', parts[1]] : parts[0]),
      h('button', { class: 'linkbtn', onclick: () => { seenWeek(); reset(); cmd = CMDS.find(x => x[0] === '回顾'); drawChips(); submit(); } }, '看回顾'),
      h('button', { class: 'ic sq', 'aria-label': '这周不再提示', title: '这周不再提示', onclick: seenWeek }, icon('x', 's14')));
    update();
  }
  async function doReview(q, keepSeed) {
    const days = /^\d{1,2}$/.test(q) ? Math.max(1, Math.min(90, +q)) : 7;
    if (!keepSeed) reviewSeed = 0;
    searched = true; busy = true; update();
    if (!keepSeed) out.replaceChildren(skeleton(3));
    try {
      const res = await fresh(api('GET', `/v1/review?days=${days}&seed=${reviewSeed || ''}`));
      const md0 = ts => { const d = new Date(ts * 1000); return `${d.getMonth() + 1} 月 ${d.getDate()} 日`; };
      const ymd = ts => { const d = new Date(ts * 1000); return `${d.getFullYear()} 年 ${d.getMonth() + 1} 月 ${d.getDate()} 日存入`; };
      const span = res.days === 7 ? '这周' : `这 ${res.days} 天`;
      const go = n => () => { ta.value = n === 7 ? '' : String(n); doReview(ta.value); };
      const seg = h('div', { class: 'seg sm', role: 'radiogroup', 'aria-label': '时间段' },
        [7, 30].map(n => h('button', { role: 'radio', 'aria-checked': String(res.days === n), onclick: go(n) }, `${n} 天`)));
      const parts = [h('div', { class: 'section-title' }, h('span', {}, h('b', {}, `最近 ${res.days} 天`), ` · ${md0(res.from)} – ${md0(res.to)}`), h('span', { class: 'spacer' }), seg)];
      const a = res.added, l = res.later, p = res.pending, old = res.resurfaced;
      if (res.empty) parts.push(empty('spark', `这 ${res.days} 天没有存新东西`, (can('write') ? '点左边的加号存一篇' : '这段时间库里没有新增') + (old.length ? '，或者看看下面这几篇以前存的。' : '。')));
      else {
        const top = Math.max(1, ...(a.by_day || []));
        const pn = p ? p.review + p.failed + p.held : 0;
        const bits = p ? [p.review ? `${p.review} 待确认` : '', p.failed ? `${p.failed} 失败` : '', p.held ? `${p.held} 已拦下` : ''].filter(Boolean).join(' · ') : '';
        parts.push(h('div', { class: 'rv-nums' },
          h('div', { class: 'rv-num', 'data-num': 'added' }, h('div', { class: 'l' }, '存入'), h('div', { class: 'n' }, String(a.total)),
            a.by_day && a.by_day.length <= 7 ? h('div', { class: 'rv-spark', role: 'img', 'aria-label': '每天存入：' + a.by_day.join('、') }, a.by_day.map(n => h('i', { style: `height:${Math.max(8, n / top * 100)}%` }))) : null),
          h('div', { class: 'rv-num', 'data-num': 'later' }, h('div', { class: 'l' }, '待看还没看'), h('div', { class: 'n' }, String(l.unread)), h('div', { class: 'help' }, `${span}看完 ${l.done} 篇`)),
          pn ? h('div', { class: 'rv-num', 'data-num': 'pending' }, h('div', { class: 'l' }, '待处理'), h('div', { class: 'n warn' }, String(pn)),
            h('div', { class: 'help' }, bits, can('admin') && window.innerWidth >= ADMIN_MIN_WIDTH ? [' ', h('a', { href: '#/admin/pending' }, '去处理')] : null)) : null));
        const RV_KIND = { web: '网页', repo: '开源', note: '笔记', memo: '备忘', link: '网址' };
        parts.push(h('div', { class: 'rv-row', 'data-row': 'kinds' }, h('span', { class: 'lbl' }, '存了什么'), a.by_kind.map(k => h('span', { class: 'tag' }, `${RV_KIND[k.kind] || KIND[k.kind] || k.kind} ${k.count}`))));
        if (a.tags.length) parts.push(h('div', { class: 'rv-row', 'data-row': 'tags' }, h('span', { class: 'lbl' }, '常用标签'),
          a.tags.map(t => h('button', { class: 'chip static', title: `列出带标签“${t.name}”的文档`, onclick: () => byTag(t.name) }, t.name, h('em', {}, String(t.count))))));
      }
      if (l.oldest.length) parts.push(h('div', { class: 'section-title' }, '放得最久的待看', h('span', { class: 'spacer' })),
        h('div', { class: 'results', 'data-list': 'oldest' }, l.oldest.map(it => Result({ id: SEARCHABLE.includes(it.status) ? it.id : '', editId: it.id, title: it.title || it.source, category: it.category, source_type: it.kind, state: it.status, site: /^https?:\/\//i.test(it.source || '') ? hostOf(it.source) : '', whenText: `放了 ${it.days} 天`, later: 1 }, false))));
      if (old.length) parts.push(h('div', { class: 'section-title' }, '以前存的，也许现在用得上', h('span', { class: 'spacer' }),
          h('button', { class: 'linkbtn', 'data-act': 'reshuffle', onclick: () => { reviewSeed += 1; doReview(q, true); } }, '换一批')),
        h('div', { class: 'results', 'data-list': 'old' }, old.map(it => Result({ id: it.id, title: it.title, category: it.category, source_type: it.kind, trust: it.trust === 'own' ? 'own' : '', stars: it.stars, whenText: ymd(it.added_at), why: it.why }, false))));
      out.replaceChildren(...parts);
    } catch (e) { out.replaceChildren(banner('bad', [h('b', {}, '没有取到回顾。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => doReview(q) }, '重试'))); }
    busy = false; update();
  }
  /* /排行：收藏的开源项目按星标数排。后面的词缩小范围，分类可以叠加（设计 3.17） */
  let repoSort = 'stars';
  async function doRepos(q, more) {
    searched = true; busy = true; update();
    const list = more ? out.querySelector('.results') : null, have = list ? list.childElementCount : 0;
    if (!list) out.replaceChildren(skeleton(3));
    try {
      const res = await fresh(api('GET', `/v1/repos?q=${encodeURIComponent(q)}&category=${encodeURIComponent(cat)}&sort=${repoSort}&n=50&offset=${have}`));
      const rows = res.items.map((it, i) => Result({ ...it, source_type: '', category: it.category, rank: have + i + 1 }, false));
      const moreBtn = have + rows.length < res.total ? h('div', { class: 'more' }, h('button', { class: 'btn sm', onclick: ev => { ev.currentTarget.disabled = true; doRepos(q, true); } }, `再显示 ${Math.min(50, res.total - have - rows.length)} 个`)) : null;
      if (list) { list.append(...rows); const m = out.querySelector('.more'); if (m) m.replaceWith(moreBtn || ''); }
      else if (!res.total) out.replaceChildren(q || cat ? empty('search', '没有找到', '收藏的开源项目里没有符合的。去掉一个词，或者去掉分类。') : empty('star', '还没有收藏开源项目', '点左边的加号，粘贴一个 GitHub 地址。'));
      else {
        const sortSel = h('select', { class: 'select sm pill', 'aria-label': '排序', onchange: () => { repoSort = sortSel.value; doRepos(q); } },
          [['stars', '星标多的在前'], ['pushed', '最近有提交的在前'], ['added', '最近存入的在前']].map(([v, t]) => h('option', { value: v, selected: v === repoSort }, t)));
        const by = { stars: '按星标数', pushed: '按最近提交', added: '按存入时间' }[repoSort];
        out.replaceChildren(h('div', { class: 'section-title' }, h('span', {}, h('b', {}, `${res.total} 个开源项目`), ` · ${by}` + (res.refreshed_at ? ` · 星标数最近一次更新是 ${cnDate(res.refreshed_at)}` : '')), h('span', { class: 'spacer' }), sortSel),
          h('div', { class: 'results' }, rows), moreBtn || '');
      }
    } catch (e) {
      if (more) { fail(e); const b = out.querySelector('.more button'); if (b) b.disabled = false; }      // 翻页失败：前面列出的留着（T90）
      else out.replaceChildren(banner('bad', [h('b', {}, '没有取到排行。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => doRepos(q) }, '重试')));
    }
    busy = false; update();
  }
  /* /网址 加词：每个网址一行（书签和已入库内容的来源网址），只做字面匹配；可以按网站筛（设计 3.18） */
  let linkDomain = '', linkQuery = '';
  async function doLinks(q, more) {
    if (q !== linkQuery) { linkQuery = q; linkDomain = ''; }      // 换了词，网站筛选不沿用
    inLinkList = true; searched = true; busy = true; update();
    const list = more ? out.querySelector('.results') : null, have = list ? list.childElementCount : 0;
    if (!list) out.replaceChildren(skeleton(3));
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    /* 命中的词加粗：按位置切开拼节点，不拼 HTML */
    const marked = text => {
      const low = String(text).toLowerCase(), parts = [];
      let i = 0;
      while (i < low.length) {
        let at = -1, len = 0;
        for (const w of words) { const p = low.indexOf(w, i); if (p >= 0 && (at < 0 || p < at)) { at = p; len = w.length; } }
        if (at < 0) break;
        if (at > i) parts.push(text.slice(i, at));
        parts.push(h('mark', {}, text.slice(at, at + len))); i = at + len;
      }
      parts.push(String(text).slice(i));
      return parts;
    };
    const row = it => {
      const path = it.url.replace(/^https?:\/\/(www\.)?/i, '').replace(/[?#].*$/, '').replace(/\/$/, '');
      const from = it.from.kind === 'bookmark' ? it.from.title : '已入库的' + (KIND[it.from.type] || '内容');
      /* 打开它所在的文档：就地换成那一篇并展开阅读区，上面留一个回到列表的入口 */
      const openDoc = (id, title, type) => {
        const r = Result({ id, title, source_type: type }, false);
        out.replaceChildren(h('div', { class: 'section-title' }, h('button', { class: 'linkbtn', onclick: () => doLinks(q) }, '← 回到网址列表')), h('div', { class: 'results' }, r));
        r.querySelector('.result-title').click();
      };
      return h('article', { class: 'result linkrow' },
        /^https?:\/\//i.test(it.url) ? h('a', { class: 'result-title', href: it.url, target: '_blank', rel: 'noopener noreferrer' }, marked(it.title)) : h('span', { class: 'result-title' }, it.title),
        h('div', { class: 'meta' }, h('span', { class: 'host' }, marked(path.slice(0, 80))),
          h('button', { class: 'linkbtn sep', title: '打开它所在的文档', onclick: () => openDoc(it.from.id, it.from.title, it.from.kind === 'bookmark' ? 'link' : it.from.type) }, marked(from)),
          it.also.length ? h('button', { class: 'linkbtn sep', title: '这个网址的内容也存进来了', onclick: () => openDoc(it.also[0], it.title, '') }, '已入库') : null,
          it.date ? h('span', { class: 'sep' }, cnDate(it.date)) : null, it.tags.map(t => h('span', { class: 'tag' }, marked(t)))),
        it.note ? h('p', { class: 'snippet' }, marked(it.note)) : null,
        h('div', { class: 'acts' }, h('button', { class: 'ic', title: '复制网址', 'aria-label': '复制网址：' + it.title, onclick: async () => {
          try { await navigator.clipboard.writeText(it.url); toast('已复制'); } catch (e) { toast('复制失败，请手动复制', true); }
        } }, icon('copy'))));
    };
    try {
      const res = await fresh(api('GET', `/v1/links?q=${encodeURIComponent(q)}&domain=${encodeURIComponent(linkDomain)}&n=50&offset=${have}`));
      const rows = res.items.map(row);
      const moreBtn = have + rows.length < res.total ? h('div', { class: 'more' }, h('button', { class: 'btn sm', onclick: ev => { ev.currentTarget.disabled = true; doLinks(q, true); } }, `再显示 ${Math.min(50, res.total - have - rows.length)} 个`)) : null;
      if (list) { list.append(...rows); const m = out.querySelector('.more'); if (m) m.replaceWith(moreBtn || ''); }
      else if (!res.total && !linkDomain) out.replaceChildren(empty('search', '没有找到', `没有找到带“${q}”的网址。去掉一个词，或者不带 /网址 在全部内容里找。`,
        h('div', { class: 'row', style: 'justify-content:center' }, h('button', { class: 'btn sm', onclick: () => { cmd = null; drawChips(); submit(); } }, '在全部内容里找'))));
      else {
        const shown = res.domains.filter(d => d.host).slice(0, 5), other = res.domains.reduce((a, d) => a + d.count, 0) - shown.reduce((a, d) => a + d.count, 0);
        const chip = d => h('button', { class: 'chip static' + (d.host === linkDomain ? ' accent' : ''), 'aria-pressed': String(d.host === linkDomain),
          onclick: () => { linkDomain = d.host === linkDomain ? '' : d.host; doLinks(q); } }, d.host, h('em', {}, String(d.count)));
        out.replaceChildren(...[h('div', { class: 'section-title' }, h('span', {}, h('b', {}, `${res.total} 个网址`), linkDomain ? ` · 只看 ${linkDomain}` : ` · 在标题、网址、备注和标签里找“${q}”`)),
          shown.length > 1 || linkDomain ? h('div', { class: 'domains', role: 'group', 'aria-label': '按网站筛选' }, h('span', { class: 'lbl' }, '网站'), shown.map(chip),
            other > 0 ? h('span', { class: 'chip static', title: '其余网站合在一起，不能筛' }, '其他', h('em', {}, String(other))) : null,
            linkDomain ? h('button', { class: 'linkbtn', onclick: () => { linkDomain = ''; doLinks(q); } }, '清除') : null) : null,
          h('div', { class: 'results' }, rows), moreBtn].filter(Boolean));
      }
    } catch (e) {
      if (more) { fail(e); const b = out.querySelector('.more button'); if (b) b.disabled = false; }
      else out.replaceChildren(banner('bad', [h('b', {}, '没有取到网址。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => doLinks(q) }, '重试')));
    }
    busy = false; update();
  }
  /* “网址”文档的阅读区：每条一行，带简介和标签（存的时候由模型写，或用户自己给的） */
  function linkList(text) {
    const rows = [], lines = text.split('\n');
    for (let i = 0; i < lines.length; i++) {
      const m = /^- \[(.*?)\]\((https?:\/\/[^)\s]+)\)(?:\s+—\s+(.*?))?(?:（(\d{4}-\d\d-\d\d)）)?\s*(?:<!--.*-->)?\s*$/.exec(lines[i]);
      if (!m) continue;
      const it = { title: m[1], url: m[2], note: m[3] || '', date: m[4] || '', summary: '', tags: [] };
      for (; i + 1 < lines.length && /^  (简介|标签)：/.test(lines[i + 1]); i++) {
        const v = lines[i + 1].slice(5);
        if (lines[i + 1].startsWith('  简介')) it.summary = v; else it.tags = v.split('、').map(x => x.trim()).filter(Boolean);
      }
      rows.push(it);
    }
    if (!rows.length) return null;
    return h('div', { class: 'linklist' }, rows.map(it => h('div', {},
      h('a', { href: it.url, target: '_blank', rel: 'noopener noreferrer' }, it.title),
      h('span', { class: 'u' }, it.url.replace(/^https?:\/\//, '')),
      it.summary ? h('p', {}, it.summary) : null,
      it.note ? h('p', { class: 'muted' }, '备注：' + it.note) : null,
      it.tags.length || it.date ? h('div', { class: 'row' }, it.tags.map(t => h('span', { class: 'tag' }, t)), it.date ? h('span', { class: 'muted' }, cnDate(it.date)) : null) : null)));
  }
  function Result(r, isPrivate) {
    const handle = r.id || r.ref;
    const reader = h('div', { class: 'reader', hidden: true });
    let loaded = false, end = 0;
    const qs = isPrivate ? '&private=1' : '';
    const isLink = r.source_type === 'link';
    const body = h('div', {});
    const foot = h('div', { class: 'reader-foot' });
    const rel = h('div', { class: 'related', hidden: true });
    async function load(params, append) {
      const sp = skelRows(4); body.append(sp); foot.hidden = true;
      try {
        const d = await api('GET', `/v1/docs/${encodeURIComponent(handle)}?${params}${qs}&blocks=1`);   // blocks=1：不把代码块劈开（T83）
        sp.remove(); end = d.end;
        if (!append) body.replaceChildren();
        const links = isLink && !append && d.end >= d.total ? linkList(d.text) : null;
        body.append(links || md(d.text, d.assets ? { id: d.id, assets: d.assets } : null));
        foot.hidden = false;
        foot.replaceChildren(...[                     // 可有可无的几样收进数组再筛掉空的：replaceChildren(null) 会画出“null”四个字（T88）
          d.end < d.total ? h('button', { class: 'btn sm', onclick: () => load(`from=${end + 1}&count=120`, true) }, append || params ? '继续读' : '读原文') : h('span', { class: 'help' }, links ? `${links.childElementCount} 个网址` : '已到文末'),
          links ? null : h('span', { class: 'help' }, `第 ${d.start}–${d.end} 行，共 ${d.total} 行`), h('span', { class: 'spacer' }),
          /^https?:\/\//i.test(r.source_url || '') ? h('a', { class: 'btn sm ghost', href: r.source_url, target: '_blank', rel: 'noopener noreferrer' }, icon('ext', 's16'), '打开来源') : null].filter(Boolean));
      } catch (e) { sp.remove(); body.append(banner('bad', e.message, h('button', { class: 'btn sm', onclick: ev => { ev.target.closest('.banner').remove(); load(params, append); } }, '重试'))); }
    }
    /* 这篇的标签（T40）：点一个就用它列出 */
    const tagRow = (r.tags || []).length ? h('div', { class: 'reader-tags' }, h('span', { class: 'lbl' }, '标签'),
      r.tags.slice(0, 10).map(t => h('button', { class: 'chip static', title: `列出带标签“${t}”的文档`, onclick: () => byTag(t) }, '#' + t))) : null;
    reader.append(...[body, tagRow, rel, foot].filter(Boolean));
    const title = h('button', { class: 'result-title', 'aria-expanded': 'false', disabled: !handle, onclick: () => {
      reader.hidden = !reader.hidden; title.setAttribute('aria-expanded', String(!reader.hidden));
      if (!loaded) {
        loaded = true; load('', false);
        /* 相关的和正文各取各的，谁也不等谁；它在正文下面，后到也不会推动正在读的内容 */
        if (r.id) relatedFor(r.id).then(items => {
          if (!items.length) return;
          rel.append(h('div', { class: 'related-head' }, icon('link', 's16'), h('b', {}, '库里相关的'), h('span', { class: 'muted' }, `${items.length} 篇`)), relatedList(items));
          rel.hidden = false;
        });
      }
    } }, r.title);
    const snippet = (r.snippet || '').replace(/\s+/g, ' ');
    const showSnippet = snippet && !snippet.startsWith('---') && !/\b(captured_at|source_url|unverified_count|source_sha256|keywords|enrich_version): /.test(snippet);
    const editId = r.editId || r.id;
    /* 元信息：先是方角的类型和分类、带颜色的状态，然后是用点隔开的文字 */
    const bits = [
      r.trust === 'own' ? '自己写的' : (r.trust === 'external' ? '外部资料' : ''),
      r.site || '',
      r.stars != null && !r.rank ? '★ ' + (r.why ? fmtStars(r.stars) : r.stars) : '',
      r.rank && r.language ? r.language : '',
      r.pushed_at ? '最近提交 ' + cnDate(r.pushed_at) : '',
      r.code_blocks ? `${r.code_blocks} 段代码` : '',
      r.whenText || (r.when ? fmtTime(r.when) : ''),
      r.later === 2 ? '已读' : ''].filter(Boolean).map((b, i) => h('span', { class: i ? 'sep' : '' }, b));
    if (r.origin_url) bits.push(h('span', { class: bits.length ? 'sep' : '' }, originLink(r)));        // 图片的来源页面（06 N7）
    const touch = matchMedia('(hover: none)').matches;
    /* 分类和备注各留一个位置：在抽屉里改了之后，这一行跟着变（T88） */
    const catTag = h('span', { class: 'tag', hidden: !(r.category && r.category[0] !== '_') }, r.category || '');
    const noteEl = h('div', { class: 'note', hidden: !r.note }, '备注：' + (r.note || ''));
    const row = h('article', { class: 'result' + (r.rank ? ' rank' : '') }, r.rank ? h('span', { class: 'rank-no' }, String(r.rank)) : null, title,
      h('div', { class: 'meta' },
        r.rank && r.stars != null ? h('span', { class: 'stars', title: `${r.stars} 个星标` }, icon('star', 's14'), fmtStars(r.stars)) : null,
        r.source_type ? h('span', { class: 'tag' }, KIND[r.source_type] || '其他') : null,
        catTag,
        r.state && r.state !== 'archived' ? badge(r.state) : null,
        isPrivate ? h('span', { class: 'badge private' }, '私密') : null,
        r.archived ? h('span', { class: 'badge warn' }, '已归档') : (r.stale ? h('span', { class: 'badge warn' }, '久未更新') : null),
        r.link_dead ? h('span', { class: 'badge warn' }, '原链接已失效') : null,
        r.status === 'deprecated' ? h('span', { class: 'badge bad' }, '已废弃') : null,
        r.unverified_count ? h('span', { class: 'badge warn' }, `${r.unverified_count} 处未核实`) : null,
        bits,
        r.later === 1 && can('write') ? h('button', { class: 'linkbtn' + (bits.length ? ' sep' : ''), onclick: async ev => {
          if (ev.target.disabled) return;
          ev.target.disabled = true;
          try { await api('POST', `/v1/items/${r.editId || r.id}/edit`, { later: 'done' }); ev.target.replaceWith(h('span', { class: bits.length ? 'sep' : '' }, '已读')); if (state.me.counts) { state.me.counts.later = Math.max(0, state.me.counts.later - 1); drawQuick(); } } catch (e) { ev.target.disabled = false; fail(e); }
        } }, '标为已读') : null),
      noteEl,
      showSnippet ? h('p', { class: 'snippet' }, snippet.slice(0, 260)) : null,
      r.why ? h('p', { class: 'why-here' }, r.why) : null,
      can('write') && editId ? h('div', { class: 'acts' }, h('button', { class: 'ic', title: '编辑', 'aria-label': '编辑：' + r.title,
        onclick: () => editDrawer(editId, res => { if (res.removed) { row.hidden = true; recount(); } else if (res.restored) { row.hidden = false; recount(); } else { if (res.title) title.textContent = res.title; if (res.category) { catTag.textContent = res.category; catTag.hidden = res.category[0] === '_'; } if (res.note != null) { noteEl.textContent = '备注：' + res.note; noteEl.hidden = !res.note; } } }) }, icon(touch ? 'more' : 'edit'))) : null,
      reader);
    return row;
  }

  /* 点了“库里相关的”里的一篇：在阅读区里就插到当前这篇下面；在处理卡片里就列在卡片下面。都直接展开 */
  openRelated = (it, el) => {
    const host = el.closest('.result'), card = el.closest('.card.tasks');
    let box = host ? host.parentNode : card && card.nextElementSibling;
    if (!host && !(box && box.matches('.results.rel-open'))) { box = h('div', { class: 'results rel-open' }); (card || out).after(box); }
    let row = [...box.children].find(x => x.dataset.rel === it.id);
    if (!row) {
      row = Result({ id: it.id, title: it.title, source_type: it.kind, category: it.category }, !!it.private);
      row.dataset.rel = it.id;
      if (host) host.after(row); else box.append(row);
      row.querySelector('.result-title').click();
    }
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    row.querySelector('.result-title').focus({ preventScroll: true });
  };

  /* ----- 添加 ----- */
  /* 点“添加”时生成一个键；没提交成功、内容也没改就再点，沿用同一个。一次提交里的几个请求各在后面加一段 */
  let idemKey = '', idemSig = '', idemJob = '';
  async function doAdd() {
    const p = parse(), kind = detect(p), fileList = files.slice();
    const tagList = tags.value.trim(), direct = [];
    const sig = JSON.stringify([kind, ta.value, tagList, note.value, cat, priv.checked, later, topic.value, rDue.value, rRecur.value, vLabel.value, fileList.map(f => [f.name, f.size, f.lastModified])]);
    if (!idemKey || sig !== idemSig) { idemKey = newIdem(); idemSig = sig; idemJob = [...crypto.getRandomValues(new Uint8Array(6))].map(b => b.toString(16).padStart(2, '0')).join(''); }
    const idem = idemKey, done = () => { if (idemKey === idem) idemKey = ''; };
    const job = idemJob, sent = ta.value;     // 任务号和重复提交的键一起记：重试时已经成的那几份还挂在原来的任务号下
    const base = { async: true, job, note: note.value.trim(), category: cat, tags: tagList, private: priv.checked, later };
    const bookmark = kind === '网址';
    let urls = [], memo = '', links = [];
    if (kind === '开源') urls = p.urls.filter(u => REPO_RE.test(u));
    else if (kind === '网页') urls = p.urls;
    else if (kind === '加密') {
      busy = true; update();
      try {
        const V = await loadVault();
        let st = await api('GET', '/v1/vault');
        if (!st.exists) { if (!st.web_unlock || !await createVault()) { busy = false; return update(); } st = await api('GET', '/v1/vault'); }
        // 只用公钥加密：存的时候不需要主密码。明文从这里开始不再出现在任何请求里
        const res = await api('POST', '/v1/vault/items', { ...await V.seal(st.pubkey, V.newId(), ta.value.replace(/\s+$/, '')), label: vLabel.value.trim() }, idem);
        done(); busy = false; if (ta.value === sent) reset();
        out.replaceChildren(banner('info', [`已加密存入保险箱：${res.label}。`, st.web_unlock ? '输入 /加密 查看。' : `查看要在浏览器扩展里，或在命令行运行 kb vault show ${res.id}`]));
      } catch (e) { busy = false; fail(e); }
      update(); ta.focus(); return;
    }
    else if (kind === '提醒') {
      busy = true; update();
      try {
        const res = await api('POST', '/v1/reminders', { text: p.text, due: rDue.value ? new Date(rDue.value).getTime() / 1000 : null, recur: rRecur.value, tz_offset: new Date().getTimezoneOffset(), tz: TZ_NAME }, idem);
        done(); busy = false; if (ta.value === sent) reset();
        out.replaceChildren(banner('info', `已设好提醒：${dueText(res.due_at)}${res.recur ? '（' + res.recur_label + '）' : ''} · ${res.text}`));
        loadDue();
      } catch (e) { busy = false; fail(e); }
      update(); ta.focus(); return;
    }
    else if (kind === '备忘') memo = p.text;
    else if (bookmark) {
      // 每行：“标题 网址”或“网址 说明”；前后的短词和 #词 是这条网址的标签
      links = ta.value.split('\n').map(parseLinkLine).filter(Boolean);
      if (links.length === 1) {              // 只有一条：标签和说明以面板里的为准（已经预填过认出来的，用户可能改了）
        links[0].tags = tagList.split(/[,，]/).map(x => x.trim()).filter(Boolean);
        links[0].note = note.value.trim() || links[0].note;
      }
    } else if (kind === '笔记' && p.text) {
      const t = new Date(), z = n => String(n).padStart(2, '0');
      fileList.unshift(new File([p.text + '\n'], `笔记-${t.getFullYear()}${z(t.getMonth() + 1)}${z(t.getDate())}-${z(t.getHours())}${z(t.getMinutes())}${z(t.getSeconds())}.md`, { type: 'text/markdown' }));
    }
    if (!urls.length && !fileList.length && !memo && !links.length) return toast('没有可以添加的内容', true);
    busy = true; update();
    const top = h('div', { class: 'card tasks' }, h('div', { class: 'tasks-head' }, h('span', { class: 'spinner' }), '正在提交…'));
    const jobBox = h('div', { class: 'out', style: 'margin-top:0' });
    out.replaceChildren(top, jobBox);
    let queued = 0, failed = '';
    const take = res => { if (res.results) direct.push(...res.results); else queued += res.queued || 1; };
    try {
      if (memo) take(await api('POST', '/v1/add', { memo, tags: tagList, later }, idem + '-m'));
      if (links.length) take(await api('POST', '/v1/add', { bookmark: true, topic: topic.value.trim(), links, tags: links.length > 1 ? tagList : '' }, idem + '-l'));
      if (urls.length) take(await api('POST', '/v1/add', { ...base, urls }, idem + '-u'));
      for (const [i, f] of fileList.entries()) take(await api('POST', '/v1/add', { ...base, bookmark, topic: topic.value.trim(), filename: f.name, content_b64: await b64(f) }, `${idem}-f${i}`));
    } catch (e) { failed = e.message; }
    busy = false;
    if (!failed) done();
    if (failed && !direct.length && !queued) {
      out.replaceChildren(banner('bad', [h('b', {}, '没有提交成功。'), ' ' + failed + ' 输入的内容还在，可以直接再试。'], h('button', { class: 'btn sm', onclick: () => submit() }, '重试')));
      return update();
    }
    if (direct.length) top.replaceChildren(...tasksCard([{ results: direct, status: 'done', label: '' }], true).childNodes);
    else top.remove();
    /* 有一部分没成：输入的内容留着。再点“添加”用的是同一个重复提交的键，已经成的那几份服务器不会再做一遍（T84） */
    if (failed) jobBox.before(banner('bad', [h('b', {}, '有一部分没有提交成功。'), ' ' + failed + ' 输入的内容还在；再点“添加”只补上没成的，已经成的不会重复。'], h('button', { class: 'btn sm', onclick: () => submit() }, '重试')));
    if (direct.some(r => r.status === 'archived')) jobBox.before(banner('info', '已入库。' + syncHint()));
    /* 等的时候输入框里又写了别的：不清，只把已经交上去的文件拿掉（T87） */
    if (!failed && ta.value === sent) { reset(); setBig(false); }
    else if (!failed) { for (const f of fileList) { const k = files.indexOf(f); if (k >= 0) files.splice(k, 1); } }
    if (queued) watchJob(job, jobBox);
    update(); ta.focus(); refreshCounts();
  }

  /* 输入法组字时（拼音还没上屏，有的输入法用空格分开拼音）只更新菜单，不把“#词 ”“/命令 ”变成小块；
     上屏时最后一个 input 事件还算组字中，所以在 compositionend 里再看一次（T48） */
  const onInput = e => { if (e && e.isComposing) { menu(); update(); return; } if (!inlineCmd() && !inlineTag()) { menu(); update(); } };
  ta.addEventListener('input', onInput);
  ta.addEventListener('compositionend', () => onInput());
  ta.addEventListener('keydown', e => {
    if (e.isComposing) return;
    const open = !slash.hidden;
    if (open && (e.key === 'ArrowDown' || e.key === 'ArrowUp') && menuItems.length) { e.preventDefault(); menuSel = (menuSel + (e.key === 'ArrowDown' ? 1 : -1) + menuItems.length) % menuItems.length; menu(); }
    else if (open && (e.key === 'Enter' || e.key === 'Tab')) { e.preventDefault(); if (menuItems[menuSel]) pick(menuItems[menuSel]); }
    else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); }
    else if (e.key === 'Enter' && !add && !e.shiftKey) { e.preventDefault(); submit(); }
    else if (e.key === 'Backspace' && !ta.value && (chipCount() || cmd || cat || later || imp)) { if (findNot.length) findNot = findNot.slice(0, -1); else if (findAny.length) findAny = []; else if (findTags.length) findTags = findTags.slice(0, -1); else if (cat) cat = ''; else if (cmd) cmd = null; else if (later) later = false; else imp = false; drawChips(); update(); }
    else if (e.key === 'Escape') {
      if (open) closeMenu(); else if (big) setBig(false); else if (ta.value || files.length || cmd || cat || chipCount() || later || imp) {
        if (ta.value.trim().length < LONG) reset();        // 短的当场清
        else setTimeout(() => discard().then(ok => { if (ok) reset(); ta.focus(); }), 0);   // 长的先问。等这一下 Esc 走完再弹：不然刚弹出的确认框会被同一下 Esc 关掉
      } else if (add) setMode(false);
      else if (searched) { stopOut(); searched = false; out.replaceChildren(); update(); }
      else if (state.mini) window.close();       // 小窗口：逐层退到头之后再按一次就关窗口（脚本开的窗口才关得掉）
    }
  });
  ta.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== ta) closeMenu(); }, 120));
  ta.addEventListener('paste', e => { if (e.clipboardData && e.clipboardData.files.length) { e.preventDefault(); addFiles(e.clipboardData.files); } });
  const onDragOver = e => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) { e.preventDefault(); box.classList.add('drag'); } };
  const onDragLeave = e => { if (!e.relatedTarget) box.classList.remove('drag'); };
  const onDrop = e => { if (e.dataTransfer && e.dataTransfer.files.length) { e.preventDefault(); box.classList.remove('drag'); addFiles(e.dataTransfer.files); } };
  const onKey = e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i' && !document.querySelector('.overlay, .drawer')) { e.preventDefault(); setMode(!add); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !document.querySelector('.overlay')) { e.preventDefault(); window.scrollTo({ top: 0 }); ta.focus(); ta.select(); }
    else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && add && e.target !== ta && !document.querySelector('.overlay, .drawer')) { e.preventDefault(); submit(); }
    else if (e.key === '/' && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && !document.activeElement.isContentEditable && !document.querySelector('.overlay, .drawer')) { ta.focus(); if (ta.value) e.preventDefault(); }   // 框里已经有字：只把光标放过去，不多打一个“/”（T88）
  };
  /* 小窗口：窗口得到焦点时全选输入框——再按一次快捷键回到这个窗口就能直接打字 */
  const onWinFocus = () => { if (!document.querySelector('.overlay, .drawer')) { ta.focus(); ta.select(); } };
  if (state.mini) { window.addEventListener('focus', onWinFocus); state.cleanup.push(() => window.removeEventListener('focus', onWinFocus)); setTimeout(onWinFocus, 0); }
  window.addEventListener('dragover', onDragOver); window.addEventListener('dragleave', onDragLeave);
  window.addEventListener('drop', onDrop); document.addEventListener('keydown', onKey);
  state.cleanup.push(() => { window.removeEventListener('dragover', onDragOver); window.removeEventListener('dragleave', onDragLeave);
    window.removeEventListener('drop', onDrop); document.removeEventListener('keydown', onKey); });

  async function takeShare() {
    // 从手机“分享”菜单、书签或快捷指令带进来的内容：进入添加模式并填好，等用户确认后点“添加”
    const sh = state.share; state.share = null;
    if (!can('write')) return toast('这个令牌只有读权限，不能添加分享的内容', true);
    setMode(true);
    const found = ((sh.url || '') + ' ' + (sh.text || '')).match(URL_RE);
    const link = found ? found[0].replace(/[.,;:!?)\]]+$/, '') : '';
    const text = (sh.text || '').replace(URL_RE, ' ').replace(/\s+/g, ' ').trim();
    if (link) { ta.value = link; note.value = [sh.title, text !== sh.title ? text : ''].filter(Boolean).join(' — ').slice(0, 500); noteEdited = true; }
    else if (text || sh.title) ta.value = (sh.title && sh.title !== text ? '# ' + sh.title + '\n\n' : '') + (sh.text || '');
    if (sh.files && window.caches) {
      try {
        const cache = await caches.open('kb-shared-v1'), got = [];
        for (const req of await cache.keys()) {
          const res = await cache.match(req);
          if (res) got.push(new File([await res.blob()], decodeURIComponent(res.headers.get('X-Name') || 'shared'), { type: res.headers.get('Content-Type') || '' }));
          await cache.delete(req);
        }
        if (got.length) addFiles(got); else toast('分享的文件没有取到，请点“选择文件”重新选', true);
      } catch (e) { toast('分享的文件没有取到，请点“选择文件”重新选', true); }
    }
    update();
  }
  /* 快捷入口：带图标的一行；数量只在大于 0 时显示。待看的数量来自 /v1/me 的 counts，提醒的来自到期列表 */
  let dueCount = 0;
  const QUICK = ['最近', '开源', '待看', '提醒', '加密'];
  const WRITE_ONLY = ['提醒', '加密'];
  function drawQuick() {
    if (!state.me) return quick.replaceChildren();
    const counts = state.me.counts || {};
    quick.replaceChildren(...QUICK.filter(name => can('write') || !WRITE_ONLY.includes(name)).map(name => {
      const c = CMDS.find(x => x[0] === name);
      const n = name === '待看' ? counts.later : name === '提醒' ? dueCount : 0;
      return h('button', { 'data-cmd': name, 'aria-label': name + (n ? `，${n} 条` : ''), onclick: () => {
        clearTags(); if (name === '待看') later = true; else cmd = c;
        drawChips(); if (name === '开源') doRecent('', true); else submit();
      } }, icon(CMD_ICON[name], 's16'), name, n ? h('em', { class: name === '提醒' ? 'hot' : '' }, n > 99 ? '99+' : String(n)) : null);
    }));
  }
  /* 库是空的：快捷入口换成一句引导 */
  function drawGuide() {
    const go = text => () => { setMode(true); if (text) { ta.value = text; update(); } };
    guide.replaceChildren(empty('spark', '库里还没有东西', can('write') ? '点输入框左边的加号，粘贴一个链接、写一段话，或拖一个文件进来。' : '这个令牌只有读权限。用读写权限的令牌登录后就能往里存。',
      can('write') ? h('div', { class: 'row', style: 'justify-content:center' },
        h('button', { class: 'btn sm primary', 'data-act': 'first-add', onclick: go('') }, icon('plus', 's16'), '存第一篇'),
        h('button', { class: 'btn sm ghost', onclick: () => { setMode(true); imp = true; drawChips(); update(); } }, icon('import', 's16'), '导入书签或链接清单')) : null, 'sm'));
  }
  async function refreshCounts() {
    if (!state.me) return;
    try { const me = await api('GET', '/v1/me'); state.me.counts = me.counts; state.me.categories = me.categories; drawQuick(); drawWeekline(); fillCats(); update(); } catch (e) { /* 附加信息 */ }
  }
  const onCounts = () => refreshCounts();
  const onVaultLock = () => { if (cmd && cmd[0] === '加密' && searched && !add) doVault(ta.value.trim()); };
  window.addEventListener('kb-counts', onCounts); window.addEventListener('kb-vault-lock', onVaultLock);
  /* 手机键盘弹出时，把操作条顶到键盘上方 */
  const vv = window.visualViewport;
  const onViewport = () => { document.documentElement.style.setProperty('--kb-inset', Math.max(0, window.innerHeight - vv.height - vv.offsetTop) + 'px'); };
  if (vv) { vv.addEventListener('resize', onViewport); vv.addEventListener('scroll', onViewport); }
  state.cleanup.push(() => { window.removeEventListener('kb-counts', onCounts); window.removeEventListener('kb-vault-lock', onVaultLock); document.body.classList.remove('has-addbar'); document.documentElement.style.removeProperty('--kb-inset');
    if (vv) { vv.removeEventListener('resize', onViewport); vv.removeEventListener('scroll', onViewport); } });
  if (state.me) {
    drawQuick(); drawWeekline(); drawGuide(); loadDue();
    const dueTimer = setInterval(() => { if (!stage.isConnected) return clearInterval(dueTimer); if (!document.hidden) loadDue(); }, 60000);
  }
  fillCats(); setMode(false);
  setTimeout(() => { if (state.share && state.me) takeShare(); else if (window.innerWidth > 640) ta.focus(); }, 0);
  return h('div', {}, Topbar(false), stage, addbar);
}

/* 按行比较两段文字：返回 [{t: 'same'|'add'|'del', s}]。add 是 b 里多出来的，del 是 a 里有而 b 里没有的。
   先去掉相同的开头和结尾；中间一段用最长公共子序列，太大时（超过 400 万格）就整段算作改动。 */
function lineDiff(a, b) {
  const A = a.replace(/\r/g, '').split('\n'), B = b.replace(/\r/g, '').split('\n');
  let head = 0, tail = 0;
  while (head < A.length && head < B.length && A[head] === B[head]) head++;
  while (tail < A.length - head && tail < B.length - head && A[A.length - 1 - tail] === B[B.length - 1 - tail]) tail++;
  const x = A.slice(head, A.length - tail), y = B.slice(head, B.length - tail), mid = [];
  if (x.length * y.length > 4e6) { x.forEach(l => mid.push({ t: 'del', s: l })); y.forEach(l => mid.push({ t: 'add', s: l })); }
  else {
    const n = x.length, m = y.length, w = m + 1, dp = new Uint32Array((n + 1) * w);
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i * w + j] = x[i] === y[j] ? dp[(i + 1) * w + j + 1] + 1 : Math.max(dp[(i + 1) * w + j], dp[i * w + j + 1]);
    let i = 0, j = 0;
    while (i < n && j < m) {
      if (x[i] === y[j]) { mid.push({ t: 'same', s: x[i] }); i++; j++; }
      else if (dp[(i + 1) * w + j] >= dp[i * w + j + 1]) mid.push({ t: 'del', s: x[i++] });
      else mid.push({ t: 'add', s: y[j++] });
    }
    while (i < n) mid.push({ t: 'del', s: x[i++] });
    while (j < m) mid.push({ t: 'add', s: y[j++] });
  }
  return [...A.slice(0, head).map(l => ({ t: 'same', s: l })), ...mid, ...A.slice(A.length - tail).map(l => ({ t: 'same', s: l }))];
}
/* 把比较结果画出来：改动前后各留 2 行，再长的相同部分折成一行“N 行相同” */
function diffView(rows) {
  const keep = new Array(rows.length).fill(false);
  rows.forEach((r, i) => { if (r.t !== 'same') for (let k = Math.max(0, i - 2); k <= Math.min(rows.length - 1, i + 2); k++) keep[k] = true; });
  const out = h('div', { class: 'diff', role: 'group', 'aria-label': '和现在的差别' });
  let changed = 0;
  for (let i = 0; i < rows.length; i++) {
    if (keep[i]) { out.append(h('div', { class: rows[i].t === 'same' ? '' : rows[i].t }, rows[i].s || ' ')); if (rows[i].t !== 'same') changed++; continue; }
    let j = i; while (j < rows.length && !keep[j]) j++;
    out.append(h('div', { class: 'gap' }, `${j - i} 行相同`)); i = j - 1;
  }
  return { el: out, changed };
}
/* 从结果里打开的编辑面板：改标题、分类、标签、备注、正文，或删除。第二个标签页是历史版本 */
async function editDrawer(id, onDone) {
  document.querySelectorAll('.drawer, .drawer-back').forEach(x => x.remove());
  const body = h('div', { class: 'drawer-body' }, skelRows(6));
  const foot = h('div', { class: 'drawer-foot', hidden: true });
  let dirty = () => false;
  const unsaved = () => dr.isConnected && dirty();
  const before = document.activeElement;
  const shut = () => { state.open.delete(shut); dr.remove(); back.remove(); document.removeEventListener('keydown', onKey); state.unsaved.delete(unsaved); if (before && before.isConnected) before.focus(); };
  /* 有没保存的修改时，关闭前先问一句 */
  const close = async () => {
    if (dirty() && !await dialog('有没保存的修改', h('p', {}, '关掉之后，刚才改的内容不会保存。'), [{ label: '继续编辑', value: false }, { label: '不保存，关闭', value: true, cls: 'danger' }])) return;
    shut();
  };
  const onKey = e => { if (document.querySelector('.overlay')) return; if (e.key === 'Escape') close(); else trapTab(e, dr); };
  const back = h('div', { class: 'drawer-back', onclick: close });
  const head = h('h3', {}, '编辑');
  const dr = h('aside', { class: 'drawer', role: 'dialog', 'aria-modal': 'true', 'aria-label': '编辑' },
    h('div', { class: 'drawer-head' }, head, h('span', { class: 'spacer' }), h('button', { class: 'ic', 'aria-label': '关闭', onclick: close }, icon('x'))), body, foot);
  document.body.append(back, dr);
  state.open.add(shut);
  state.unsaved.add(unsaved);
  document.addEventListener('keydown', onKey);
  requestAnimationFrame(() => dr.classList.add('on'));
  let d;
  try { d = await api('GET', '/v1/items/' + id); }
  catch (e) {       // 断网、超时：给一个重试，不用关掉再从结果里点一次（T99）
    return body.replaceChildren(banner('bad', e.message, h('button', { class: 'btn sm', 'data-act': 'retry', onclick: () => { shut(); editDrawer(id, onDone); } }, '重试')));
  }
  const editable = d.status === 'archived' || d.status === 'review' || d.status === 'gone';     // 已失效的文档还在，一样能改（服务端 T91 起就允许）
  const title = h('input', { class: 'input', value: d.title || '', maxlength: 80 });
  const cat = catSelect(d.category || '', '（不改）');
  const tags = h('input', { class: 'input', value: (d.tags || []).join('，'), placeholder: '逗号分隔', 'aria-label': '标签', autocomplete: 'off' });
  const note = h('input', { class: 'input', value: d.note || '', maxlength: 500 });
  const text = d.body != null ? h('textarea', { class: 'input code', spellcheck: 'false', value: d.body, 'aria-label': '正文（Markdown）' }) : null;
  const changes = () => {
    const req = {};
    if (title.value.trim() !== (d.title || '')) req.title = title.value.trim();
    if (note.value.trim() !== (d.note || '')) req.note = note.value.trim();
    if (tags.value.trim().replace(/[,，]\s*$/, '') !== (d.tags || []).join('，')) req.tags = tags.value.trim().replace(/[,，]\s*$/, '');
    if (cat.value && cat.value !== d.category) req.category = cat.value;
    if (text && text.value.trim() !== d.body.trim()) req.body = text.value;
    return req;
  };
  dirty = () => editable && Object.keys(changes()).length > 0;
  if (editable) setTimeout(() => { if (dr.contains(title) && !dr.contains(document.activeElement)) title.focus(); }, 0);   // 打开就能改标题（T88）
  const save = h('button', { class: 'btn primary', disabled: !editable, 'data-act': 'save', onclick: async () => {
    const req = changes();
    if (!Object.keys(req).length) return shut();
    save.disabled = true; save.classList.add('is-loading'); save.replaceChildren(h('span', { class: 'spinner' }), '正在保存…');
    try { const res = await api('POST', `/v1/items/${id}/edit`, req); toast(res.body_changed ? '已保存，流程卡会在下次同步时重新生成' : '已保存'); onDone({ title: req.title, category: req.category, note: req.note }); shut(); }
    catch (e) { fail(e); save.disabled = false; save.classList.remove('is-loading'); save.replaceChildren('保存'); }
  } }, '保存');
  const del = async () => {
    if (!await confirmBox('删除这篇文档？', `《${d.title || id}》会从知识库和索引里删除。${trashNote('改正文时留下的历史版本一并删除，不能恢复。')}抓到的原件仍留在 sources/ 里。`, '删除这篇', true)) return;
    try { const res = await api('DELETE', '/v1/items/' + id); goneToast(res, '已删除', () => onDone({ restored: true })); onDone({ removed: true }); shut(); } catch (e) { fail(e); }
  };
  const laterLbl = h('span', {});           // 手机上“⋯”菜单里的同一项：字跟着按钮变
  const laterBtn = h('button', { class: 'btn ghost', onclick: async () => {
    const to = d.later === 1 ? 'done' : 'todo';
    if (laterBtn.disabled) return;
    laterBtn.disabled = true;
    try { const r = await api('POST', `/v1/items/${id}/edit`, { later: to }); d.later = to === 'done' ? 2 : 1; toast(r.message); laterBtn.textContent = laterLbl.textContent = d.later === 1 ? '标为已读' : '放进待看'; window.dispatchEvent(new Event('kb-counts')); } catch (e) { fail(e); }
    laterBtn.disabled = false;
  } }, d.later === 1 ? '标为已读' : '放进待看');
  /* 内容页 */
  const formTab = h('div', { class: 'pane-tab', role: 'tabpanel' },
    editable ? null : banner('warn', `这条的状态是“${statusName(d.status)}”，还没有可以修改的文档，只能删除。`),
    h('label', { class: 'field' }, h('span', {}, '标题'), title),
    h('div', { class: 'grid2' }, h('label', { class: 'field' }, h('span', {}, '分类'), cat), h('div', { class: 'field' }, h('span', {}, '标签'), tagInput(tags))),
    h('label', { class: 'field' }, h('span', {}, '备注'), note),
    text ? h('div', { class: 'field grow' }, h('span', {}, '正文（Markdown）'), text) : h('div', { class: 'help', 'data-why': 'no-body' }, d.body === null ? '这篇文档太长，不能在网页里改正文。' : '这一条还没有文档。'));
  /* 历史版本页：每次保存改过的正文，改之前的那一版会留下（最近 10 版）。左边选一版，下面是它和现在编辑框里内容的差别；
     “填回正文”只是把内容填回编辑框，要点“保存”才生效——保存时现在这一版又会留下，所以恢复本身也能撤销。 */
  const histTab = h('div', { class: 'pane-tab', role: 'tabpanel', hidden: true });
  const when = t => new Date(t * 1000).toLocaleString('zh-CN', { hour12: false });
  let loaded = false;
  async function loadHistory() {
    if (loaded) return;
    loaded = true;
    histTab.replaceChildren(skelRows(4));
    let res;
    try { res = await api('GET', `/v1/items/${id}/versions`); } catch (e) { loaded = false; return histTab.replaceChildren(banner('bad', e.message, h('button', { class: 'btn sm', onclick: loadHistory }, '重试'))); }
    if (!res.versions.length) return histTab.replaceChildren(empty('history', '还没有旧版本', '在“内容”里改正文并保存之后，改之前的那一版会留在这里，最多留 10 版。', null, 'sm'));
    const view = h('div', { class: 'stack' });
    const list = h('div', { class: 'vers', role: 'listbox', 'aria-label': '历史版本' }, res.versions.map(v => h('div', { class: 'ver', role: 'option', tabindex: '0', 'data-ts': v.ts, 'aria-selected': 'false',
      onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.click(); } },
      onclick: async ev => {
        const me = ev.currentTarget;
        list.querySelectorAll('.ver').forEach(x => { x.classList.toggle('sel', x === me); x.setAttribute('aria-selected', String(x === me)); });
        view.replaceChildren(skelRows(4));
        let one;
        list.dataset.showing = v.ts;                       // 连点两版：只认最后点的那一版（T90）
        try { one = await api('GET', `/v1/items/${id}/versions/${v.ts}`); } catch (e) { if (list.dataset.showing === String(v.ts)) view.replaceChildren(banner('bad', e.message)); return; }
        if (list.dataset.showing !== String(v.ts)) return;
        const df = diffView(lineDiff(one.body, text.value));
        view.replaceChildren(
          h('div', { class: 'ver-bar' }, h('span', {}, df.changed ? `和现在相比有 ${df.changed} 行不同（绿色是现在多出来的，红色是这一版有而现在没有的）` : '和现在的正文一样'), h('span', { class: 'spacer' }),
            h('button', { class: 'btn sm', type: 'button', disabled: !editable || !df.changed, 'data-act': 'restore', onclick: () => { text.value = one.body; show(false); text.focus(); toast('已填回正文，点“保存”后生效'); } }, '填回正文')),
          df.el);
      } }, icon('history', 's16'), h('div', { class: 'body' }, h('div', {}, when(v.saved_at)), h('div', { class: 's' }, `${v.chars} 字` + (v.code_blocks ? ` · ${v.code_blocks} 个代码块` : ''))))));
    histTab.replaceChildren(h('div', { class: 'help' }, '每次保存改过的正文，改之前的那一版会留在这里。'), list, view);
  }
  const tabA = h('button', { role: 'tab', 'aria-selected': 'true', onclick: () => show(false) }, '内容');
  const tabB = h('button', { role: 'tab', 'aria-selected': 'false', 'data-act': 'history', onclick: () => show(true) }, '历史版本');
  function show(hist) {
    formTab.hidden = hist; histTab.hidden = !hist;
    tabA.setAttribute('aria-selected', String(!hist)); tabB.setAttribute('aria-selected', String(hist));
    if (hist) loadHistory();
  }
  head.textContent = d.title ? '编辑：' + d.title : '编辑';
  body.replaceChildren(...[text ? h('div', { class: 'seg', role: 'tablist' }, tabA, tabB) : null, formTab, text ? histTab : null].filter(Boolean));     // replaceChildren 会把 null 显示成“null”四个字
  /* 手机上删除和待看收进“⋯”；电脑上直接摆在左边 */
  const phone = window.innerWidth <= 640;
  laterLbl.textContent = laterBtn.textContent;
  const more = h('div', { class: 'menu float', hidden: true },
    h('button', { class: 'menu-item', onclick: () => { more.hidden = true; laterBtn.click(); } }, icon('later'), laterLbl),
    h('button', { class: 'menu-item danger', onclick: () => { more.hidden = true; del(); } }, icon('trash'), '删除'));
  foot.replaceChildren(...(phone
    ? [h('div', { style: 'position:relative' }, h('button', { class: 'ic', 'aria-label': '更多', 'aria-haspopup': 'menu', onclick: e => { e.stopPropagation(); more.hidden = !more.hidden; } }, icon('more')), more)]
    : [h('button', { class: 'btn ghost danger', 'data-act': 'delete', onclick: del }, icon('trash', 's16'), '删除'), laterBtn]),
    h('span', { class: 'spacer' }), h('button', { class: 'btn', onclick: close }, '取消'), save);
  dr.addEventListener('click', () => { more.hidden = true; });
  foot.hidden = false;
}
function srcName(s) { return !s ? '' : (/^https?:/.test(s) ? s : s.split(/[\\/]/).pop()); }
/* 处理卡片里的行。有问题的排在前面：已拦下、失败、待确认、私密未处理，然后才是已入库和其他 */
const TASK_ORDER = ['blocked_sensitive', 'failed', 'review', 'blocked_private', 'gone', 'archived', 'done', 'unchanged', 'duplicate', 'rejected'];
/* 库里相关的（设计 3.19）：阅读区正文下面、存完之后已入库的条目下面，用的是同一种行。
   每篇只问一次；没有相关的、请求失败都不显示任何东西。标题点了由首页就地打开那一篇（openRelated） */
const relCache = new Map();
let openRelated = null;
function relatedFor(id) {
  if (!relCache.has(id)) relCache.set(id, api('GET', `/v1/items/${id}/related`).then(d => d.items || [], () => { relCache.delete(id); return []; }));     // 失败不记：下次再问
  return relCache.get(id);
}
function relatedList(items) {
  return h('ul', { class: 'rel-list' }, items.map(it => h('li', {},
    h('a', { href: '#', onclick: ev => { ev.preventDefault(); if (openRelated) openRelated(it, ev.currentTarget); } }, it.title),
    it.kind ? h('span', { class: 'tag' }, KIND[it.kind] || it.kind) : null,
    h('span', { class: 'why' }, it.reasons.join(' · ')),
    it.captured_at ? h('span', { class: 'when' }, cnDate(it.captured_at)) : null)));
}
function taskRows(tasks) {
  const rows = [];
  let asked = 0;
  const all = tasks.flatMap(t => t.results.map(r => [t, r]));
  all.sort((a, b) => (TASK_ORDER.indexOf(a[1].status) + 99) % 99 - (TASK_ORDER.indexOf(b[1].status) + 99) % 99);
  for (const [t, r] of all) {
    const bad = r.status === 'failed' || r.status === 'gone';
    const row = h('div', { class: 'task' }, h('div', { class: 'state' }, badge(r.status)),
      h('div', { class: 'body' }, h('div', { class: 't' }, r.title || srcName(r.source) || t.label),
        h('div', { class: 's' }, [r.category && r.category[0] !== '_' ? r.category : '', r.privacy === 'local' ? '仅本地处理' : '', r.title ? srcName(r.source) : ''].filter(Boolean).join(' · ')),
        (r.tags || []).length ? h('div', { class: 'tags' }, [].concat(r.tags).map(x => h('span', { class: 'tag' }, x))) : null,
        (r.reasons || []).length && r.status !== 'blocked_sensitive' ? h('div', { class: ['archived', 'done', 'unchanged', 'duplicate'].includes(r.status) ? 's' : 'why' + (bad ? ' bad' : '') }, [].concat(r.reasons).join('；')) : null,
        r.error ? h('div', { class: 'why bad' }, r.error) : null,
        r.status === 'duplicate' ? h('div', { class: 's' }, '内容和已有的一篇相同，没有重复入库') : null,
        r.status === 'failed' && r.id ? h('div', { class: 's' }, adminHere() ? ['提交的内容留着。解决之后到 ', h('a', { href: '#/admin/pending' }, '待处理'), ' 里点“重新处理”'] : can('admin') ? '提交的内容留着。解决之后在电脑上打开后台，到“待处理”里点“重新处理”' : '提交的内容留着。解决之后请管理员在后台“待处理”里点“重新处理”') : null,   // 失败也给下一步（T89）
        r.status === 'review' ? h('div', { class: 's' }, adminHere() ? h('a', { href: '#/admin/pending' }, '去确认') : can('admin') ? '要在电脑上打开后台确认后才会入库' : '需要管理员在后台确认后才会入库') : null,
        r.status === 'blocked_sensitive' && r.id ? heldActions(r, '/v1/items/', res => {
          Object.assign(r, { status: res.status, reasons: res.reasons || [], category: res.category, privacy: res.privacy, title: res.title || r.title });
          const fresh = taskRows([{ results: [r], status: 'done' }])[0];
          row.replaceWith(fresh);
          /* 卡片头上的统计跟着重算：以前这一行已经是“已入库”，头上还写“已拦下 1”（T88） */
          const card = fresh.closest('.tasks'), sum = card && card.querySelector('.tasks-head .muted');
          if (sum) {
            const have = [...card.querySelectorAll('.task[data-status]')].map(x => x.dataset.status);
            sum.textContent = Object.keys(STATUS).map(st => { const k = have.filter(x => x === st).length; return k ? `${STATUS[st][0]} ${k}` : ''; }).filter(Boolean).join(' · ');
          }
          if (res.status === 'blocked_private') fresh.querySelector('.body').append(h('div', { class: 's' }, '已按私密处理，但本地模型不可用，暂时没有处理；没有发给任何外部接口。本地模型配好后在后台“待处理”里重新处理。'));
        }) : null));
    row.dataset.id = r.id || ''; row.dataset.status = r.status;
    /* 已入库的：下面挂“库里相关的 N 篇”。直存的（备忘、网址）不问；一批最多问 10 条；第一条默认展开 */
    if (r.status === 'archived' && r.id && !(r.category || '').startsWith('_') && asked < 10) {
      const first = !asked++;
      relatedFor(r.id).then(items => {
        if (items.length) row.querySelector('.body').append(h('details', { class: 'rel-fold', open: first }, h('summary', {}, `库里相关的 ${items.length} 篇`), relatedList(items)));
      });
    }
    rows.push(row);
  }
  for (const t of tasks) {
    const left = t.status === 'running' ? Math.max(1, (t.total || 1) - t.results.length) : 0;
    if (t.status === 'queued' || left) {
      rows.push(h('div', { class: 'task' }, h('div', { class: 'state' }, badge(t.status)),
        h('div', { class: 'body' }, h('div', { class: 't' }, t.label), left > 1 ? h('div', { class: 's' }, `还有 ${left} 条`) : null)));
    }
    if (t.status === 'failed' && t.error) rows.push(h('div', { class: 'task' }, h('div', { class: 'state' }, badge('failed')), h('div', { class: 'body' }, h('div', { class: 't' }, t.label), h('div', { class: 'why bad' }, t.error))));
  }
  return rows;
}
/* 一张处理卡片：标题行写结果的分布，下面是逐条的结果。提交后的结果不用提示条——会叠在一起而且会消失 */
function tasksCard(tasks, done, total) {
  const all = tasks.flatMap(t => t.results), n = st => all.filter(r => r.status === st).length;
  const parts = Object.keys(STATUS).map(st => n(st) ? `${STATUS[st][0]} ${n(st)}` : '').filter(Boolean);
  const head = done ? h('div', { class: 'tasks-head' }, h('b', {}, '处理完成'), h('span', { class: 'muted' }, parts.join(' · ') || '没有可处理的内容'))
    : h('div', { class: 'tasks-head' }, h('span', { class: 'spinner' }), h('b', {}, `正在处理 ${all.length} / ${total}`), h('span', { class: 'muted' }, parts.join(' · ')));
  const bar = done ? null : h('div', { class: 'progress' }, h('i', { style: `width:${Math.round(all.length * 100 / Math.max(1, total))}%` }));
  return h('div', { class: 'card tasks' }, head, bar, taskRows(tasks));
}
/* 被拦下的文档：还没有发给任何模型。列出命中的片段，让用户决定不外发、打码、放行还是丢弃 */
function heldActions(r, base, onDone) {
  const id = r.id, wrap = h('div', { class: 'held', role: 'group', 'aria-label': '已拦下，选择怎么处理' });
  const go = (action, confirmArgs) => async () => {
    if (confirmArgs && !await confirmBox(...confirmArgs)) return;
    wrap.querySelectorAll('button').forEach(b => { b.disabled = true; });
    const sp = h('span', { class: 'spinner' }); wrap.append(sp);
    try { const res = await api('POST', `${base}${id}/release`, { action }); if (action === 'reject') goneToast(res, '已丢弃', () => { if (location.hash.startsWith('#/admin')) route(); }); else toast(res.message || '已处理'); onDone(res); }
    catch (e) { fail(e); sp.remove(); wrap.querySelectorAll('button').forEach(b => { b.disabled = false; }); }
  };
  /* 原因是一句话：“密钥 1 处、手机号 2 处（密钥 sk-…，手机号 138****）”。括号里的例子拆成一行一个 */
  const why = [].concat(r.reasons || []).join('；');
  const m = /（([^（）]*)）/.exec(why);
  const found = m ? m[1].replace(/ 等$/, '').split('，').map(x => /^(\S+)\s+(.+)$/.exec(x.trim())).filter(Boolean) : [];
  wrap.append(
    h('div', {}, h('b', {}, '还没有发给任何模型。'), ' ' + ((found.length ? why.replace(/（[^（）]*）/, '') : why).replace(/^含敏感信息，已拦下，没有发往任何模型[：:，]?\s*/, '') || '内容里像是有证件号、密钥或密码。')),
    found.length ? h('div', { class: 'found' }, found.map(f => h('div', {}, h('span', { class: 'tag' }, f[1]), h('code', {}, f[2])))) : null,
    h('div', { class: 'opts' },
      h('button', { class: 'btn sm primary', title: '按私密处理，只交给本地模型；之后只有带私密权限的令牌能查到', onclick: go('local') }, '不外发，仅本地处理'),
      h('button', { class: 'btn sm', title: '把上面列出的片段换成“[已打码]”，其余内容照常处理', onclick: go('redact') }, '打码后继续'),
      h('button', { class: 'btn sm ghost', title: '这些不是真的敏感信息（例如示例号码），原样处理', onclick: go('allow', ['确认是误报？', '内容会原样发给外部模型处理，并可能进入 Git 镜像。', '原样处理']) }, '是误报，原样处理'),
      h('button', { class: 'btn sm ghost danger', onclick: go('reject', ['丢弃这篇内容？', '不会入库。如果里面是真的密钥或密码，记得去把它换掉：' + (state.me && state.me.trash_days ? '回收站和' : '') + '备份里可能还留着这份内容。', '丢弃', true]) }, '丢弃')));
  return wrap;
}
function watchJob(job, out) {
  const holder = h('div', {}), foot = h('div', { class: 'stack' });
  out.replaceChildren(holder, foot);
  poll(async alive => {
    if (!holder.isConnected) return 0;
    try {
      const j = await api('GET', '/v1/jobs/' + job);
      if (!alive() || !holder.isConnected) return 0;
      const all = j.tasks.flatMap(t => t.results), n = s => all.filter(r => r.status === s).length;
      const total = j.tasks.reduce((a, t) => a + Math.max(t.total || 1, t.results.length), 0);
      const sig = JSON.stringify([j.done, total, all.map(r => [r.status, r.id, r.title])]);       // 没变就不重画：展开的“库里相关的”不收回去，焦点不丢（T91）
      if (holder.dataset.sig !== sig && holder.querySelector('.held button:disabled, .held .spinner') == null) { holder.dataset.sig = sig; holder.replaceChildren(tasksCard(j.tasks, j.done, total)); }
      if (!j.done) return 1200;
      const notes = [];
      if (n('archived')) notes.push(banner('info', syncHint()));
      if (n('review')) notes.push(banner('warn', can('admin') && !adminHere() ? '有文档需要确认后才会入库。后台要在电脑上打开。' : '有文档需要确认后才会入库。', adminHere() ? h('a', { class: 'btn sm', href: '#/admin/pending' }, '去确认') : null));
      if (n('blocked_private')) notes.push(banner('warn', '私密内容没有处理：本地模型不可用。内容没有发往任何外部接口，本地模型恢复后可在后台重试。'));
      foot.replaceChildren(...notes);
      window.dispatchEvent(new Event('kb-counts'));
      return 0;
    } catch (e) {
      if (alive()) holder.replaceChildren(banner('bad', '无法获取进度：' + e.message));
      return e.status >= 400 && e.status < 500 && e.status !== 401 && e.status !== 423 ? 0 : 4000;      // 没有这个任务、没有权限：再问也不会好（T90）
    }
  });
}

/* ---------- 管理后台（只做电脑端）：左边导航，右边内容 ---------- */
const TABS = [['', '概览', 'home'], ['pending', '待处理', 'inbox'], ['items', '全部内容', 'list'], ['tags', '标签', 'tag'], ['cats', '分类', 'folder'],
  ['tasks', '后台任务', 'activity'], ['stats', '查询统计', 'chart'], ['tokens', '访问令牌', 'key'], ['system', '系统', 'server'], ['trash', '回收站', 'trash']];
function Admin(tab, param, query) {
  if (tab === 'settings') tab = 'system';
  const page = h('section', { class: 'page' }, skeleton(3));
  const count = k => h('span', { class: 'count' + (k === 'pending' ? ' warn' : ''), hidden: true, id: k + '-count' });
  const nav = h('nav', { class: 'side', 'aria-label': '管理导航' },
    h('a', { class: 'side-brand', href: '#/' }, brandMark(24), h('b', {}, 'pkbs'), h('span', {}, '管理')),
    TABS.map(([k, label, ic]) => h('a', { href: '#/admin' + (k ? '/' + k : ''), class: 'nav' + (k === tab ? ' on' : '') + (k === 'trash' ? ' apart' : ''), 'aria-current': k === tab ? 'page' : null }, icon(ic), label,
      k === 'pending' || k === 'tags' || k === 'cats' || k === 'trash' ? count(k) : null)),
    h('a', { class: 'nav back', href: '#/' }, icon('left'), '回到主页'));
  const pages = { '': Overview, pending: () => Items(page, 'pending', param), items: () => Items(page, param || '', query || ''), tags: () => Tags(page, param), tasks: Tasks, stats: Stats, cats: Categories, tokens: Tokens, system: System, trash: Trash };
  const known = Object.prototype.hasOwnProperty.call(pages, tab);
  if (known) pages[tab](page);
  else page.replaceChildren(empty('search', '没有这一页', '地址可能写错了。', h('a', { class: 'btn', href: '#/admin' }, '回到概览')));
  /* 导航上的数字：待处理的篇数、疑似重复的标签组数（每月体检的结果）、还没处理的分类建议 */
  const show = (k, n) => { const c = document.getElementById(k + '-count'); if (c) { c.textContent = n; c.hidden = !n; } };
  api('GET', '/v1/admin/overview').then(o => {
    const c = o.counts || {};
    show('pending', (c.review || 0) + (c.blocked_sensitive || 0) + (c.failed || 0) + (c.blocked_private || 0));
    show('tags', (o.tags_check && o.tags_check.duplicates) || 0);
    show('cats', o.category_suggestions || 0);
    show('trash', (o.trash && o.trash.count) || 0);
  }).catch(() => {});
  const title = (TABS.find(t => t[0] === tab) || ['', known ? '' : '管理'])[1];
  return h('div', { class: 'admin2' }, nav, h('div', { class: 'main' }, h('header', { class: 'main-head' }, h('h2', {}, title), h('span', { class: 'spacer' }), Avatar()), page));
}
/* 回收站（设计 4.5）：删除和丢弃的内容在这里留一段时间。行不能点开——要看就先放回去 */
function Trash(page) {
  const picked = new Set();
  const search = h('input', { class: 'input', type: 'search', placeholder: '按标题或来源筛选', 'aria-label': '按标题或来源筛选', style: 'width:240px' });
  const clear = h('button', { class: 'btn sm danger' }, '清空回收站');
  const note = h('span', { class: 'trash-note' });
  const body = h('div', { class: 'card' });
  const badge2 = n => { const c = document.getElementById('trash-count'); if (c) { c.textContent = n; c.hidden = !n; } };
  let timer = 0;
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 250); });
  const drawClear = () => { clear.textContent = picked.size ? `彻底删除 ${picked.size} 篇` : search.value.trim() ? '彻底删除筛出来的' : '清空回收站'; };
  const fresh = latest();
  async function load() {
    let d;
    const ok = fresh(), asked = search.value.trim();
    try { d = await api('GET', '/v1/admin/trash?q=' + encodeURIComponent(asked)); }
    catch (e) { if (ok()) body.replaceChildren(banner('bad', e.message, h('button', { class: 'btn sm', onclick: load }, '重试'))); return; }
    if (!ok()) return;                        // 打字时先发的晚回来：丢掉
    if (!search.value.trim()) badge2(d.total);
    [...picked].forEach(id => { if (!d.items.some(i => i.id === id)) picked.delete(id); });
    drawClear();
    if (!d.keep_days) { page.replaceChildren(empty('trash', '回收站已关闭', '删除的内容会直接删掉。要打开，在“系统”页把回收站的保留天数改成大于 0 的数。', h('a', { class: 'btn', href: '#/admin/system' }, '去系统页'))); return; }
    note.replaceChildren(icon('clock', 's16'), `删除的内容在这里保留 ${d.keep_days} 天，到期自动清掉`);
    clear.disabled = !d.total;
    clear.onclick = async () => {
      const n = picked.size || d.total, all = !picked.size;
      /* 筛过之后点清空：只清筛出来的，把词带给接口（T77；以前这里写的是筛出来的篇数，清的是整个回收站） */
      const ok = await dialog(!all ? `彻底删除 ${n} 篇？` : asked ? `彻底删除筛出来的 ${n} 篇？` : '清空回收站？', h('div', {}, h('p', {}, `${n} 篇文档和它们的历史版本会被彻底删除，不能找回。`),
        h('p', { class: 'help' }, '留存的原件（sources/ 里的那份）不受影响；要连原件一起删，用 kb remove --purge。')),
        [{ label: '取消', value: false }, { label: `彻底删除 ${n} 篇`, value: true, cls: 'danger solid' }]);
      if (!ok) return;
      try { const r = await api('DELETE', '/v1/admin/trash', all ? (asked ? { q: asked } : {}) : { ids: [...picked] }); toast(r.message); picked.clear(); load(); } catch (e) { fail(e); }
    };
    if (!d.total) {
      return body.replaceChildren(search.value.trim() ? empty('search', '没有找到', '回收站里没有符合的。')
        : empty('trash', '回收站是空的', `删除或丢弃的内容会在这里保留 ${d.keep_days} 天。保留天数在“系统”页里改，设成 0 就是直接删除。`));
    }
    const now = Date.now() / 1000;
    const all = h('input', { type: 'checkbox', 'aria-label': '全选', checked: d.items.every(i => picked.has(i.id)), onchange: () => { d.items.forEach(i => all.checked ? picked.add(i.id) : picked.delete(i.id)); load(); } });
    const row = it => {
      const left = Math.max(0, Math.ceil((it.expires_at - now) / 86400));
      const pick = h('input', { type: 'checkbox', 'aria-label': '选择：' + it.title, checked: picked.has(it.id), onchange: () => { pick.checked ? picked.add(it.id) : picked.delete(it.id); drawClear(); } });
      const back = h('button', { class: 'btn sm', onclick: async () => {
        back.disabled = true;
        try {
          const r = await api('POST', `/v1/items/${it.id}/restore`);
          toast(r.message, false, { label: '去看看', run: () => { location.hash = r.status === 'archived' ? '#/admin/items//' + encodeURIComponent(it.id) : '#/admin/pending'; } });
          load();
        } catch (e) { fail(e); back.disabled = false; }
      } }, '放回去');
      const gone = h('button', { class: 'btn sm ghost danger', onclick: async () => {
        if (!await confirmBox(`彻底删除《${it.title || it.id}》？`, '这篇文档和它的历史版本会被删除，不能找回。', '彻底删除', true)) return;
        try { const r = await api('DELETE', '/v1/admin/trash/' + it.id); toast(r.message); load(); } catch (e) { fail(e); }
      } }, '彻底删除');
      return h('tr', { 'data-id': it.id }, h('td', { class: 'pick' }, pick),
        h('td', {}, h('div', { class: 't' }, it.title || it.id, it.private ? h('span', { class: 'badge private' }, '私密') : null), h('div', { class: 'help' }, `${KIND[it.kind] || it.kind} · ${it.source}`)),
        h('td', {}, it.was === 'archived' ? (it.category && it.category[0] !== '_' ? it.category : (KIND[it.kind] || '—')) : h('span', { class: 'badge warn' }, '丢弃的草稿')),
        h('td', { class: 'muted' }, fmtTime(it.deleted_at) + (it.by ? ' · ' + it.by : '')),
        h('td', {}, h('span', { class: 'left-days' + (left <= 3 ? ' soon' : '') }, `还留 ${left} 天`)),
        h('td', { class: 'acts-cell' }, h('div', { class: 'row' }, back, gone)));
    };
    body.replaceChildren(h('div', { class: 'table-wrap' }, h('table', { class: 'table trash' },
      h('thead', {}, h('tr', {}, h('th', { class: 'pick' }, all), h('th', {}, '文档'), h('th', {}, '原来在'), h('th', {}, '删除时间 · 设备'), h('th', {}, '到期'), h('th', {}, ''))),
      h('tbody', {}, d.items.map(row)))),
      h('div', { class: 'table-foot help' }, `共 ${d.total} 篇 · 占 ${fmtSize(d.bytes)}`));
  }
  page.replaceChildren(h('div', { class: 'toolbar' }, search, h('span', { class: 'spacer' }), note, clear), body);
  load();
}
function qmdLine(q) {
  if (!q.enabled) return '常驻 QMD 已关闭，每次语义检索重新加载模型（较慢）';
  if (!q.running) return [h('span', { class: 'badge warn' }, '常驻 QMD 没有运行'), ' 语义检索退回命令行方式，较慢'];
  const rr = q.rerank_setting === true ? '重排序：总是' : q.rerank_setting === false ? '重排序：关闭'
    : q.rerank_seconds == null ? '重排序：还在测速，暂不使用'
    : q.rerank_on ? `重排序：已自动启用（实测 ${q.rerank_seconds} 秒）` : `重排序：自动停用（实测 ${q.rerank_seconds} 秒，超过 ${q.rerank_max} 秒）`;
  return [h('span', { class: 'badge ok' }, '常驻 QMD 运行中'), ' ', rr];
}
function modelLine(m) { return m ? `${m.model}${m.vision_model && m.vision_model !== m.model ? ' / ' + m.vision_model : ''} · ${m.host}` : '未配置'; }
function syncLine(o) {
  const last = o.last_sync;
  return o.syncing ? [h('span', { class: 'badge info' }, '正在同步索引'), ' 这期间可以照常入库'] : last ? [fmtTime(last.at), ' ', h('span', { class: 'badge ' + (last.rc ? 'bad' : 'ok') }, last.rc ? '有错误' : '成功')] : '还没有同步过';
}
/* 最近 14 天每天两根柱子：入库、查找 */
function dailyChart(daily) {
  const max = Math.max(1, ...daily.map(d => Math.max(d.added, d.searches)));
  return h('div', { class: 'chart', role: 'img', 'aria-label': '最近 14 天每天入库和查找的次数' }, daily.map(d =>
    h('div', { class: 'day', title: `${d.day}：入库 ${d.added}，查找 ${d.searches}` },
      h('div', { class: 'bars' }, h('i', { class: 'a', style: `height:${Math.round(d.added * 100 / max)}%` }), h('i', { class: 'b', style: `height:${Math.round(d.searches * 100 / max)}%` })),
      h('span', {}, d.day.slice(3)))));
}
async function Overview(page) {
  const watch = poll(async alive => {
    let o;
    try { o = await api('GET', '/v1/admin/overview'); } catch (e) { if (alive()) page.replaceChildren(failNote(e, () => watch.now())); return 0; }
    if (!alive()) return 0;
    const c = o.counts, queued = (o.queue.queued || 0) + (o.queue.running || 0);
    const tile = (n, label, cls, href) => h('a', { class: 'card tile ' + (n ? cls : ''), href }, h('div', { class: 'n' }, n || 0), h('div', { class: 'l' }, label));
    const todo = [];
    const need = (text, href, label, cls) => todo.push(h('div', { class: 'todo ' + (cls || 'warn') }, icon(cls === 'bad' ? 'badc' : cls === 'info' ? 'info' : 'alert'), h('span', {}, text), h('a', { class: 'btn sm', href }, label)));
    o.warnings.forEach(w => need(w, '#/admin/system', '查看'));
    if (c.review) need(`${c.review} 篇文档等你确认后才会入库`, '#/admin/pending', '去确认');
    if (c.blocked_sensitive) need(`${c.blocked_sensitive} 篇因含证件号、密钥或密码被拦下，没有外发`, '#/admin/pending', '去处理');
    if (c.failed) need(`${c.failed} 个来源处理失败`, '#/admin/pending', '查看', 'bad');
    if (c.blocked_private) need(`${c.blocked_private} 篇私密内容因本地模型不可用而搁置`, '#/admin/pending', '查看');
    if (o.tags_check && o.tags_check.duplicates) need(`${o.tags_check.duplicates} 组标签疑似重复`, '#/admin/tags', '去合并', 'info');
    if (o.category_suggestions) need(`模型建议新增 ${o.category_suggestions} 个分类`, '#/admin/cats', '去看看', 'info');
    if (!o.last_backup) need('还没有备份过', '#/admin/system', '去备份');
    else if (o.last_backup.verified === false) need(`上次备份验证没过（${o.last_backup.problems || 0} 个问题），可能恢复不出完整的库`, '#/admin/system', '重新备份', 'bad');
    else if (o.last_backup.at && o.backup_warn_days > 0 && Date.now() / 1000 - o.last_backup.at > o.backup_warn_days * 86400) need(`上次备份是 ${Math.floor((Date.now() / 1000 - o.last_backup.at) / 86400)} 天前`, '#/admin/system', '去备份');
    if (o.last_sync && o.last_sync.rc) need('上次同步索引有错误', '#/admin/system', '查看', 'bad');
    /* 后台线程连着出错（状态库被占、盘满）：任务会一直排着，这里说出来（T78） */
    Object.entries(o.workers || {}).forEach(([k, w]) => need(`${k === 'sync' ? '同步' : '后台任务'}的线程连着出错 ${w.errors} 次，任务没在做：${w.last}`, '#/admin/tasks', '看任务', 'bad'));
    if (o.qmd.enabled && !o.qmd.running) need('常驻 QMD 没有运行，语义检索会很慢', '#/admin/system', '查看');
    const kinds = Object.entries(o.kinds || {}).sort((a, b) => b[1] - a[1]), kmax = Math.max(1, ...kinds.map(k => k[1]));
    page.replaceChildren(h('p', { class: 'sub' }, `pkbs ${o.version} · 已运行 ${o.uptime < 3600 ? Math.max(1, Math.floor(o.uptime / 60)) + ' 分钟' : o.uptime < 48 * 3600 ? Math.floor(o.uptime / 3600) + ' 小时' : Math.floor(o.uptime / 86400) + ' 天'}`),
      h('div', { class: 'tiles' }, tile(c.archived, '已入库', '', '#/admin/items/archived'), tile((c.review || 0) + (c.blocked_sensitive || 0) + (c.failed || 0) + (c.blocked_private || 0), '待处理', 'warn', '#/admin/pending'),
        tile(o.later, '待看未读', '', '#/'), tile(queued, '后台任务进行中', '', '#/admin/tasks')),
      h('div', { class: 'card', id: 'todo-card' }, h('div', { class: 'card-head' }, h('h3', {}, '需要处理'), todo.length ? h('span', { class: 'count warn' }, todo.length) : null), todo.length ? h('div', { class: 'todos' }, todo) : empty('okc', '没有需要处理的事', '', null, 'sm')),
      h('div', { class: 'cols' },
        h('div', { class: 'card' }, h('h3', {}, '最近 14 天'), dailyChart(o.daily || []),
          h('div', { class: 'legend' }, h('i', { class: 'a' }), '入库', h('i', { class: 'b' }), '查找')),
        h('div', { class: 'card' }, h('h3', {}, '内容构成'), kinds.length ? h('div', { class: 'hbars' }, kinds.map(([k, n]) =>
          h('div', { class: 'hbar' }, h('span', {}, KIND[k] || k), h('div', {}, h('i', { style: `width:${Math.max(2, Math.round(n * 100 / kmax))}%` })), h('b', {}, n)))) : h('div', { class: 'empty' }, '还没有内容'))),
      h('div', { class: 'card' }, h('h3', {}, '运行状态'),
        h('dl', { class: 'kv' }, h('dt', {}, '索引同步'), h('dd', {}, syncLine(o), o.auto_sync_seconds > 0 ? h('span', { class: 'help' }, ` · 入库后空闲 ${o.auto_sync_seconds} 秒自动同步`) : h('span', { class: 'help' }, ' · 自动同步已关闭')),
          h('dt', {}, '语义检索'), h('dd', {}, qmdLine(o.qmd)),
          h('dt', {}, '备份'), h('dd', {}, o.last_backup ? [fmtTime(o.last_backup.at), ' ', backupCheck(o.last_backup), ' ', h('span', { class: 'help' }, o.last_backup.file)] : h('span', { class: 'badge warn' }, '还没有备份过')),
          h('dt', {}, 'Git 镜像'), h('dd', {}, o.mirror ? [o.mirror.last ? `${o.mirror.last.docs} 篇，上次发布 ${fmtTime(o.mirror.last.at)}` : h('span', { class: 'badge warn' }, '还没有发布过')] : '没有配置'))));
    return queued || o.syncing ? 4000 : 20000;
  });
}
async function Tasks(page) {
  const body = h('div', { class: 'card' });
  page.replaceChildren(h('p', { class: 'sub' }, '添加、导入、同步、备份这些在后台排队执行的事，最近 40 条。'), body);
  const watch = poll(async alive => {
    let q;
    try { q = await api('GET', '/v1/admin/queue'); } catch (e) { if (alive()) body.replaceChildren(failNote(e, () => watch.now())); return 0; }
    if (!alive()) return 0;
    body.replaceChildren(q.tasks.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('thead', {}, h('tr', {}, h('th', {}, '任务'), h('th', {}, '状态'), h('th', {}, '结果'), h('th', {}, '设备'), h('th', {}, '时间'))),
      h('tbody', {}, q.tasks.map(t => {
        const cnt = {}; t.results.forEach(r => { cnt[r.status] = (cnt[r.status] || 0) + 1; });
        const bad = t.results.filter(r => r.status === 'failed' && r.error);
        return h('tr', {}, h('td', {}, h('div', { class: 't' }, t.label), bad.slice(0, 3).map(r => h('div', { class: 's', style: 'color:var(--bad)' }, `${srcName(r.source)}：${r.error}`))), h('td', {}, badge(t.status)),
          h('td', { class: 's' }, t.error || t.message || Object.entries(cnt).map(([s, n]) => `${statusName(s)} ${n}`).join(' · ') || '—'), h('td', { class: 's' }, t.device), h('td', { class: 's' }, fmtTime(t.finished_at || t.created_at)));
      })))) : h('div', { class: 'empty' }, '还没有后台任务'));
    return q.tasks.some(t => t.status === 'queued' || t.status === 'running') ? 2500 : 15000;
  });
}
/* 上次备份有没有验证过：没有这个字段（用了 --no-verify，或是旧版做的备份）什么都不显示 */
function backupCheck(b) {
  if (b.verified === true) return h('span', { class: 'badge ok' }, '已验证');
  if (b.verified === false) return h('span', { class: 'badge warn' }, `验证没过（${b.problems || 0} 个问题）`);
  return null;
}

async function Stats(page) {
  let days = 30;
  const seg = h('div', { class: 'seg' });
  const body = h('div', {});
  const draw = () => seg.replaceChildren(...[[7, '7 天'], [30, '30 天'], [90, '90 天'], [0, '全部']].map(([v, l]) => h('button', { class: v === days ? 'on' : '', 'aria-pressed': String(v === days), onclick: () => { days = v; draw(); load(); } }, l)));
  const pct = v => v == null ? '—' : Math.round(v * 100) + '%';
  const list = (title, help, rows, cols, empty) => h('div', { class: 'card' }, h('h3', {}, title), help ? h('p', { class: 'help', style: 'padding:0 16px;margin:0 0 8px' }, help) : null,
    rows.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('tbody', {}, rows.map(r => h('tr', {}, cols(r)))))) : h('div', { class: 'empty' }, empty));
  const fresh = latest();
  async function load() {
    let s;
    const ok = fresh();
    try { s = await api('GET', '/v1/admin/stats?days=' + days); } catch (e) { if (ok()) body.replaceChildren(failNote(e, load)); return; }
    if (!ok()) return;
    const tile = (n, label, sub) => h('div', { class: 'card tile' }, h('div', { class: 'n' }, n), h('div', { class: 'l' }, label), sub ? h('div', { class: 'help' }, sub) : null);
    const ev = s.eval, MODES = { keyword: '关键词', auto: '默认', semantic: '语义', rerank: '语义 + 重排序' };
    const docLink = r => h('a', { href: '#/admin/items//' + encodeURIComponent(r.id) }, r.title);
    body.replaceChildren(...[
      !s.searches && !s.reads ? note('info', '这段时间还没有查询记录。Agent 或你自己用 kb find、网页查找之后，这里会有数据。') : null,
      h('div', { class: 'tiles' }, tile(s.searches, '查找', s.private_searches ? `另有 ${s.private_searches} 次私密查找不计入` : ''), tile(s.reads, '阅读'),
        tile(pct(s.zero_rate), '没有结果', `${s.zero_hit} 次`), tile(pct(s.useful_rate), '查完读了结果', `${s.useful} 次`),
        tile(s.median_ms == null ? '—' : s.median_ms + ' ms', '耗时中位数', s.median_deep_ms ? `语义检索 ${s.median_deep_ms} ms` : ''), tile(`${s.cold_count} / ${s.docs}`, '没人碰过的文档')),
      h('div', { class: 'cols' },
        list('搜不到的词', '库里缺这方面的内容，或者换个说法才搜得到。', s.zero_queries, r => [h('td', {}, r.query), h('td', { class: 'num' }, r.count + ' 次')], '没有搜不到的词'),
        list('有结果但没人读', '结果可能不对路。可以把它和正确的文档一起加进评测集。', s.unread_queries, r => [h('td', {}, r.query), h('td', { class: 'num' }, r.count + ' 次')], '没有这样的查找')),
      h('div', { class: 'cols' },
        list('读得最多的文档', '', s.top_docs, r => [h('td', {}, docLink(r)), h('td', { class: 'num' }, `读 ${r.reads} · 搜到 ${r.hits}`)], '还没有阅读记录'),
        list('没被搜到也没被读的文档', s.cold_count ? `共 ${s.cold_count} 篇，这里列入库最早的几篇。可能该清理，也可能是标题、标签没写好。` : '', s.cold_docs, r => [h('td', {}, docLink(r), h('div', { class: 's' }, r.category)), h('td', { class: 'num' }, r.added)], '每篇文档都被用到过')),
      h('div', { class: 'card' }, h('h3', {}, '检索评测'),
        ev.last ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('thead', {}, h('tr', {}, h('th', {}, '方式'), h('th', {}, '第 1 条就对'), h('th', {}, '前 3 条有'), h('th', {}, 'MRR'), h('th', {}, '每次耗时'))),
          h('tbody', {}, Object.entries(ev.last.modes).map(([k, m]) => h('tr', {}, h('td', {}, MODES[k] || k), h('td', {}, pct(m.top1)), h('td', {}, pct(m.top3)), h('td', {}, m.mrr), h('td', {}, m.seconds + ' 秒')))))) : null,
        h('p', { class: 'help', style: 'padding:0 16px 14px;margin:8px 0 0' }, ev.last ? `评测集 ${ev.count} 个问题，上次运行 ${fmtTime(ev.last.at)}。在中心机上运行 kb eval 重新评测。`
          : ev.count ? `评测集有 ${ev.count} 个问题，还没有运行过。在中心机上运行 kb eval。` : '还没有评测集。在中心机上用 kb eval suggest 从查询记录里挑样例，或 kb eval add "问题" <文档ID> 手动加，然后运行 kb eval。')),
      llmCard(s.llm)].filter(Boolean));
  }
  /* 模型调用：只显示次数和 token 数，不折算成钱（各家价格不同） */
  const llmCard = u => {
    if (!u) return null;
    const n = v => (v || 0).toLocaleString('en-US');
    const cells = c => [h('td', { class: 'num' }, n(c.calls)), h('td', { class: 'num' }, n(c.in)), h('td', { class: 'num' }, n(c.out))];
    return h('div', { class: 'card llm-usage' },
      h('h3', {}, '模型调用', h('span', { class: 'help', style: 'margin-left:10px;font-weight:400' }, `今天外部 ${n(u.today.external.calls)} 次` + (u.limit ? ` / 上限 ${n(u.limit)}` : '') + `，本地 ${n(u.today.local.calls)} 次`)),
      u.days.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
        h('thead', {}, h('tr', {}, h('th', {}, '日期'), h('th', { class: 'num' }, '外部 次数'), h('th', { class: 'num' }, '输入 token'), h('th', { class: 'num' }, '输出 token'), h('th', { class: 'num' }, '本地 次数'), h('th', { class: 'num' }, '输入 token'), h('th', { class: 'num' }, '输出 token'))),
        h('tbody', {}, u.days.map(d => h('tr', {}, h('td', {}, d.day), cells(d.external), cells(d.local))))))
        : h('div', { class: 'empty' }, '这段时间没有调用过模型'),
      h('p', { class: 'help', style: 'padding:0 16px 14px;margin:8px 0 0' }, u.limit ? `每天最多调用外部模型 ${n(u.limit)} 次（kb.toml 的 [llm] daily_external_calls）。到了上限的内容记为失败，第二天自动重试。` : '没有设每日上限。想防止意外花费，在 kb.toml 的 [llm] 里设 daily_external_calls。'));
  };
  page.replaceChildren(h('p', { class: 'sub' }, '来自查询记录：哪些词搜不到、哪些文档常用、哪些没人碰。'), h('div', { class: 'row' }, seg), body);
  draw(); load();
}
function Items(page, status, q) {
  let offset = 0, open = null;
  const limit = 25, pendingMode = status === 'pending';
  const filter = pendingMode ? 'pending' : status;
  const seg = h('div', { class: 'seg' });
  const search = h('input', { class: 'input', type: 'search', placeholder: '按标题、来源或 ID 筛选', 'aria-label': '按标题、来源或 ID 筛选', value: q || '', style: 'width:240px' });
  const body = h('div', { class: 'card' });
  const pane = h('aside', { class: 'pane card' });
  const kindSel = h('select', { class: 'select', 'aria-label': '类型', onchange: () => { offset = 0; picked.clear(); load(); } }, h('option', { value: '' }, '全部类型'),
    [['web', '网页'], ['repo', '开源'], ['note', '笔记'], ['pdf', 'PDF'], ['docx', 'Word'], ['image', '图片'], ['link', '网址'], ['memo', '备忘']].map(([v, l]) => h('option', { value: v }, l)));
  const catSel = catSelect(pendingMode ? '' : (cats0(q) ? q : ''), '全部分类', true);
  catSel.addEventListener('change', () => { offset = 0; picked.clear(); load(); });   // 筛选变了：选中的清掉（T83），不然会对着看不见的文档批量操作
  if (cats0(q)) q = '';
  let sort = 'updated', dir = 'desc', rowsNow = [], curId = '';
  const paneEmpty = () => pane.replaceChildren(h('div', { class: 'empty' }, h('b', {}, '点一行查看详情'), h('span', {}, pendingMode ? ['快捷键：', h('kbd', {}, 'J'), ' ', h('kbd', {}, 'K'), ' 上下，', h('kbd', {}, 'A'), ' 确认入库，', h('kbd', {}, 'X'), ' 丢弃'] : ['快捷键：', h('kbd', {}, 'J'), ' ', h('kbd', {}, 'K'), ' 上下'])));   // 包一层：.empty 是竖排的，直接放进去每个键各占一行（T89）
  let current = filter, t = null;
  const picked = new Set();
  const bulkBar = h('div', { class: 'bulk', hidden: true });
  function drawBulk() {
    bulkBar.hidden = !picked.size;
    if (!picked.size) return;
    const sel = catSelect('', '改到分类…');
    const go = (action, extra, confirmArgs) => async ev => {
      if (confirmArgs && !await confirmBox(...confirmArgs)) return;
      ev.target.disabled = true;
      try { const r = await api('POST', '/v1/admin/items/bulk', { ids: [...picked], action, ...(extra ? extra() : {}) }); goneToast(r, r.message, load); picked.clear(); load(); }
      catch (e) { fail(e); ev.target.disabled = false; }
    };
    const n = picked.size;
    bulkBar.replaceChildren(...[h('b', {}, `已选 ${n} 篇`),
      pendingMode || current === 'review' ? h('button', { class: 'btn sm primary', onclick: go('approve', null, [`确认入库 ${n} 篇？`, '按模型给出的分类入库；分类未确定的会跳过，需要逐篇处理。疑似针对 AI 的段落会被移除。', '确认入库']) }, '确认入库') : null,
      pendingMode || current === 'review' ? h('button', { class: 'btn sm', onclick: go('reject', null, [`丢弃 ${n} 篇？`, trashNote('待确认的文件会被删除。') + '原件仍保留在 sources/ 里。', '丢弃', true]) }, '丢弃') : null,
      pendingMode ? h('button', { class: 'btn sm', onclick: go('retry') }, '重新处理') : null,
      !pendingMode ? [sel, h('button', { class: 'btn sm', onclick: ev => { if (!sel.value) return toast('先选一个分类', true); go('move', () => ({ category: sel.value }))(ev); } }, '改分类')] : null,
      h('button', { class: 'btn sm danger', onclick: go('remove', null, [`删除 ${n} 篇？`, '文档会从知识库和索引里删除。' + (state.me.trash_days ? trashNote() : '') + '原件保留在 sources/ 里，之后可以重新入库。', '删除', true]) }, '删除'),
      h('button', { class: 'btn sm ghost', onclick: () => { picked.clear(); load(); } }, '取消选择')].flat().filter(Boolean));
  }
  const options = pendingMode ? [['pending', '全部待处理'], ['review', '待确认'], ['blocked_sensitive', '已拦下'], ['failed', '失败'], ['blocked_private', '私密未处理']]
    : [['', '全部'], ['archived', '已入库'], ['review', '待确认'], ['failed', '失败'], ['blocked_sensitive', '已拦下'], ['blocked_private', '私密未处理'], ['gone', '已失效'], ['rejected', '已丢弃'], ['removed', '已删除']];
  function drawSeg() { seg.replaceChildren(...options.map(([v, l]) => h('button', { class: v === current ? 'on' : '', 'aria-pressed': String(v === current), onclick: () => { current = v; offset = 0; open = null; picked.clear(); drawSeg(); load(); } }, l))); }
  search.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => { offset = 0; picked.clear(); load(); }, 250); });
  let paneDirty = () => false;               // 右栏里有没有还没保存的修改（T83）：有的话重读列表时不重画右栏
  const paneUnsaved = () => paneDirty();
  state.unsaved.add(paneUnsaved); state.cleanup.push(() => state.unsaved.delete(paneUnsaved));      // 离开这一页前也问（T88）
  const fresh = latest();
  async function load() {
    let res;
    const ok = fresh();
    try { res = await api('GET', `/v1/admin/items?status=${current}&q=${encodeURIComponent(search.value.trim())}&limit=${limit}&offset=${offset}&type=${kindSel.value}&category=${encodeURIComponent(catSel.value)}&sort=${sort}&dir=${dir}`); }
    catch (e) { if (ok()) body.replaceChildren(failNote(e, load)); return; }
    if (!ok()) return;                        // 连着换筛选、翻页时先发的晚回来：丢掉
    if (!res.items.length && res.total && offset > 0) { offset = Math.floor((res.total - 1) / limit) * limit; return load(); }   // 最后一页处理空了：退到现在的最后一页（T96；以前说“没有需要处理的文档”，其实前面还有）
    rowsNow = [];
    if (!res.items.length) { paneEmpty(); curId = ''; }
    if (!res.items.length) return body.replaceChildren(h('div', { class: 'empty' }, h('b', {}, pendingMode ? '没有需要处理的文档' : '没有文档'), pendingMode ? '待确认、已拦下、失败和私密未处理的文档会出现在这里。' : (search.value.trim() || kindSel.value || catSel.value || current ? '换个筛选条件试试。' : '库里还没有文档。回到主页存第一篇。')));
    const tbody = h('tbody');
    const boxes = [];
    for (const it of res.items) {
      const box = h('input', { type: 'checkbox', 'aria-label': '选择 ' + (it.title || it.source), checked: picked.has(it.id), onclick: e => e.stopPropagation(),
        onchange: () => { box.checked ? picked.add(it.id) : picked.delete(it.id); all.checked = boxes.every(b => b.checked); drawBulk(); } });
      boxes.push(box);
      const tr = h('tr', { class: 'click', tabindex: 0, onclick: () => pick(it, tr), onkeydown: e => { if (e.key === 'Enter' && e.target === tr) pick(it, tr); } },
        h('td', { class: 'pick', onclick: e => e.stopPropagation() }, box),
        h('td', {}, h('div', { class: 't' }, h('span', { class: 'tag' }, KIND[it.kind] || '其他'), ' ', it.title || plainSource(it.source)), h('div', { class: 's' }, it.title ? plainSource(it.source) : ''), it.reasons ? h('div', { class: 's', style: 'color:var(--warn)' }, it.reasons) : null, it.error ? h('div', { class: 's', style: 'color:var(--bad)' }, it.error) : null),
        h('td', {}, badge(it.status)), h('td', { class: 's' }, [catName(it.category), it.privacy === 'local' && it.status !== 'blocked_private' ? h('span', { class: 'badge private' }, '私密') : null]), h('td', { class: 's' }, fmtTime(it.updated_at)));
      tbody.append(tr); rowsNow.push({ it, tr });
    }
    const th = (label, key) => h('th', { class: 'sortable' + (sort === key ? ' on' : ''), tabindex: 0, 'aria-sort': sort === key ? (dir === 'asc' ? 'ascending' : 'descending') : null,
      onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.target.click(); } },
      onclick: () => { if (sort === key) dir = dir === 'asc' ? 'desc' : 'asc'; else { sort = key; dir = key === 'updated' ? 'desc' : 'asc'; } offset = 0; load(); } }, label, sort === key ? (dir === 'asc' ? ' ↑' : ' ↓') : '');
    const pages = Math.ceil(res.total / limit), cur = Math.floor(offset / limit) + 1;
    const all = h('input', { type: 'checkbox', 'aria-label': '选择这一页的全部', checked: boxes.length > 0 && boxes.every(b => b.checked),
      onchange: () => { boxes.forEach((b, i) => { b.checked = all.checked; all.checked ? picked.add(res.items[i].id) : picked.delete(res.items[i].id); }); drawBulk(); } });
    drawBulk();
    body.replaceChildren(bulkBar, h('div', { class: 'table-wrap' }, h('table', { class: 'table items' }, h('thead', {}, h('tr', {}, h('th', { class: 'pick' }, all), th('文档', 'title'), th('状态', 'status'), th('分类', 'category'), th('更新', 'updated'))), tbody)),
      h('div', { class: 'pager' }, `共 ${res.total} 篇`, pages > 1 ? [h('button', { class: 'btn sm', disabled: cur <= 1, onclick: () => { offset -= limit; load(); } }, '上一页'), `${cur} / ${pages}`, h('button', { class: 'btn sm', disabled: cur >= pages, onclick: () => { offset += limit; load(); } }, '下一页')] : null));
    const keep = rowsNow.find(r => r.it.id === curId) || (pendingMode ? rowsNow[0] : null)
      || (rowsNow.length === 1 && search.value.trim() === rowsNow[0].it.id ? rowsNow[0] : null);   // 按 ID 找来的只有这一篇：直接打开（T88）
    if (keep && keep.it.id === curId && paneDirty()) rowsNow.forEach(r => r.tr.classList.toggle('sel', r.tr === keep.tr));   // 只把那一行标出来
    else if (keep) toggle(keep.it, keep.tr);
    else if (!paneDirty()) { paneEmpty(); curId = ''; }                      // 这一页没有它了，但右栏里还有没保存的：留着
  }
  /* 右栏里改了还没保存，点别的行：先问（T88）。键盘 J/K 换行走的也是这里 */
  async function pick(it, tr) {
    if (it.id !== curId && paneDirty() && !(await confirmBox('换一篇？', '右边改了还没保存，换一篇就没有了。', '不保存，换一篇', true))) return;
    return toggle(it, tr);
  }
  async function toggle(it, tr) {
    rowsNow.forEach(r => r.tr.classList.toggle('sel', r.tr === tr));
    curId = it.id; paneDirty = () => false;
    const cell = pane;
    pane.replaceChildren(h('div', { class: 'pane-body detail' }, h('span', { class: 'spinner' })));
    try {
      const d = await api('GET', '/v1/admin/items/' + it.id);
      if (curId !== it.id) return;
      const sel = catSelect(d.category, '选择分类'), keep = h('input', { type: 'checkbox' });
      const run = (path, bodyObj, okMsg, confirmArgs) => async ev => {
        if (confirmArgs && !await confirmBox(...confirmArgs)) return;
        ev.target.disabled = true;
        try { const r = await api('POST', `/v1/admin/items/${d.id}/${path}`, bodyObj ? bodyObj() : {}); goneToast(r, okMsg, load); load(); }
        catch (e) { fail(e); ev.target.disabled = false; }
      };
      const actions = d.status === 'review'
        ? h('div', { class: 'row' }, sel, h('label', { class: 'check', title: '默认会删掉被标记为“疑似针对 AI 的指令”的段落' }, keep, '保留疑似注入段落'),
            h('button', { class: 'btn primary sm', 'data-key': 'a', onclick: run('approve', () => ({ category: sel.value, keep_suspicious: keep.checked }), '已入库') }, '确认入库'),
            h('button', { class: 'btn danger sm', 'data-key': 'x', onclick: run('reject', null, '已丢弃', ['丢弃这篇文档？', trashNote('待确认的文件会被删除。') + '原件仍保留在 sources/ 里。', '丢弃', true]) }, '丢弃'))
        : d.status === 'blocked_sensitive' ? heldActions(d, '/v1/admin/items/', () => load())
        : d.status === 'archived' ? archivedActions(d)
        : (['failed', 'blocked_private', 'gone'].includes(d.status) ? h('div', { class: 'row' }, h('button', { class: 'btn sm', onclick: run('retry', null, '已重新排队') }, '重新处理')) : null);
      cell.firstChild.replaceChildren(...[h('h3', { class: 'pane-title' }, d.title || plainSource(d.source)), h('div', { class: 'row', style: 'margin-bottom:8px' }, badge(d.status), h('span', { class: 's' }, [KIND[d.kind] || '其他', catName(d.category), d.code_blocks ? `${d.code_blocks} 段代码` : ''].filter(Boolean).join(' · '))),
        /* 详情的第一块固定是“为什么没有直接入库”（改动清单第 33 条） */
        d.status !== 'archived' && (d.reasons || d.error) ? h('div', { class: 'why-box' + (d.error ? ' bad' : '') }, icon(d.error ? 'badc' : 'alert'), h('div', {}, h('b', {}, d.status === 'failed' ? '处理失败' : d.status === 'blocked_sensitive' ? '为什么被拦下' : '为什么没有直接入库'), h('div', {}, [d.reasons, d.error].filter(Boolean).join('；')))) : null,
        d.status === 'archived' && d.reasons ? h('p', { class: 's' }, d.reasons) : null,
        actions, h('dl', { class: 'kv', style: 'padding:0' }, h('dt', {}, 'ID'), h('dd', {}, h('code', {}, d.id)), h('dt', {}, '来源'), h('dd', {}, /^https?:/.test(d.source_key) ? h('a', { href: d.source_key, target: '_blank', rel: 'noopener noreferrer' }, d.source_key) : plainSource(d.source_key)),
          d.doc_path ? [h('dt', {}, '文件'), h('dd', {}, h('code', {}, d.doc_path))] : null,
          d.origin_url ? [h('dt', {}, '图片来源'), h('dd', {}, originLink(d))] : null,
          d.excerpt ? [h('dt', {}, '范围'), h('dd', {}, '网页上选中的一段，不是整页')] : null,
          d.link_dead ? [h('dt', {}, '原链接'), h('dd', {}, h('span', { class: 'badge warn' }, '已失效'), ' 这里保存的是失效前抓到的内容')] : null,
          (d.previous_sources || []).length ? [h('dt', {}, '以前抓到的原件'), h('dd', {}, d.previous_sources.map(v => h('div', {}, v.split(' ')[0], ' ', h('code', {}, v.split(' ').slice(1).join(' ')))), h('div', { class: 'help' }, '内容更新前的原件，留在中心机的知识库目录里'))] : null,
          ),
        d.preview ? h('div', { class: 'preview' }, md(d.preview, { id: d.id, assets: d.assets || {} })) : null, d.preview_note ? h('p', { class: 'help' }, d.preview_note) : null].filter(Boolean));
    } catch (e) { if (curId === it.id) cell.firstChild.replaceChildren(failNote(e, () => toggle(it, tr))); }
  }
  function archivedActions(d) {
    const title = h('input', { class: 'input', value: d.title || '', maxlength: 80 });
    const note = h('input', { class: 'input', value: d.note || '', maxlength: 500, placeholder: '这是什么、为什么存它' });
    const tags = h('input', { class: 'input', value: (d.tags || []).join('，'), placeholder: '用逗号分隔', 'aria-label': '标签' });
    const sel = catSelect(d.category, '选择分类');
    const pub = h('input', { type: 'checkbox' });
    const was = [title.value, note.value, tags.value];
    paneDirty = () => title.isConnected && [title.value, note.value, tags.value].some((v, i) => v !== was[i]);
    const act = (fn, okMsg) => async ev => {
      ev.target.disabled = true;
      try { const r = await fn(); if (r === false) { ev.target.disabled = false; return; } paneDirty = () => false; goneToast(r || {}, okMsg, load); load(); }
      catch (e) { fail(e); ev.target.disabled = false; }
    };
    return h('div', { class: 'form', style: 'padding:0;gap:12px' },
      h('div', { class: 'grid' }, h('label', { class: 'field wide' }, h('span', {}, '标题'), title),
        h('label', { class: 'field wide' }, h('span', {}, '备注'), note), h('div', { class: 'field wide' }, h('span', {}, '标签'), tagInput(tags))),
      h('div', { class: 'row' },
        h('button', { class: 'btn primary sm', onclick: act(() => api('POST', `/v1/admin/items/${d.id}/edit`, { title: title.value, note: note.value, tags: tags.value }), '已保存') }, '保存修改'),
        h('span', { class: 'spacer' }), sel,
        d.privacy === 'local' ? h('label', { class: 'check', title: '默认移到普通分类后仍然是私密文档；勾选后它会发给外部模型生成流程卡' }, pub, '改为可外发') : null,
        h('button', { class: 'btn sm', onclick: act(() => sel.value ? api('POST', `/v1/admin/items/${d.id}/move`, { category: sel.value, make_public: pub.checked }) : (toast('先选一个分类', true), false), '已移动') }, '移到这个分类'),
        h('button', { class: 'btn danger sm', onclick: act(async () => {
          const purge = h('input', { type: 'checkbox' });
          const ok = await dialog('删除这篇文档？', h('div', {}, h('p', {}, `“${d.title || d.id}”会从知识库和索引里删除。${state.me.trash_days ? trashNote() : ''}`), h('label', { class: 'check' }, purge, state.me.trash_days ? '不进回收站，立刻删掉，连留存的原件（sources/ 里的那份）一起' : '同时删除留存的原件（sources/ 里的那份）')),
            [{ label: '取消', value: false }, { label: '删除', value: true, cls: 'danger' }]);
          return ok ? api('DELETE', `/v1/admin/items/${d.id}${purge.checked ? '?purge=1' : ''}`) : false;
        }, '已删除') }, '删除')));
  }
  drawSeg();
  // inbox/ 里 Agent 写的草稿：看过之后一键入库或删除
  const drafts = h('div', { class: 'card drafts', hidden: true });
  async function loadDrafts() {
    if (!pendingMode) return;
    let list = [];
    let draftTotal = 0;
    try { const got = await api('GET', '/v1/admin/inbox'); list = got.drafts; draftTotal = got.total || list.length; } catch (e) { return; }
    drafts.hidden = !list.length;
    const act = (d, action) => async ev => {
      if (action === 'delete' && !await confirmBox(`删除草稿 ${d.name}？`, '草稿文件会从 inbox/ 里删掉，不能恢复。', '删除', true)) return;
      ev.target.disabled = true;
      try { const r = await api('POST', '/v1/admin/inbox', { name: d.name, action }); toast(r.message); loadDrafts(); load(); } catch (e) { ev.target.disabled = false; fail(e); }
    };
    drafts.replaceChildren(h('h3', {}, `inbox 里的草稿（${draftTotal > list.length ? `最近改过的 ${list.length} 份，共 ${draftTotal} 份` : list.length}）`, h('span', { class: 'spacer' }), h('span', { class: 'help' }, 'Agent 解决问题后写的经验，等你看过再入库')),
      h('table', { class: 'table' }, h('tbody', {}, list.map(d => h('tr', {},
        h('td', {}, h('b', {}, d.title), h('div', { class: 's' }, `${d.name} · ${fmtTime(d.updated_at)}`)),
        h('td', { class: 'actions-cell' }, h('button', { class: 'btn sm', onclick: () => dialog(d.title, h('pre', { class: 'pre' }, d.preview), [{ label: '关闭', value: false, cls: 'primary' }]) }, '查看'), ' ',
          h('button', { class: 'btn sm primary', onclick: act(d, 'add') }, '入库'), ' ',
          h('button', { class: 'btn sm', onclick: act(d, 'delete') }, '删除')))))));
  }
  loadDrafts();
  page.replaceChildren(h('p', { class: 'sub' }, pendingMode ? '需要你确认、因含敏感信息被拦下、处理失败，或因本地模型不可用而搁置的文档。点一行查看详情。' : '所有提交过的来源及其状态。'),
    h('div', { class: 'toolbar' }, seg, h('span', { class: 'spacer' }), kindSel, pendingMode ? null : catSel, search), drafts, h('div', { class: 'split' }, body, pane));
  const onKey = e => {
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) || document.querySelector('.overlay, .drawer') || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key.toLowerCase(), i = rowsNow.findIndex(r => r.it.id === curId);
    if (k === 'j' || k === 'k') { const n = rowsNow[Math.max(0, Math.min(rowsNow.length - 1, i + (k === 'j' ? 1 : -1)))]; if (n) { e.preventDefault(); pick(n.it, n.tr); n.tr.scrollIntoView({ block: 'nearest' }); } }
    else if (k === 'a' || k === 'x') { const b = pane.querySelector(`[data-key="${k}"]`); if (b && !b.disabled) { e.preventDefault(); b.click(); } }
    else if (k === '/') { e.preventDefault(); search.focus(); }
  };
  document.addEventListener('keydown', onKey);
  state.cleanup.push(() => document.removeEventListener('keydown', onKey));
  paneEmpty(); load();
}
function cats0(name) { return !!name && ((state.me && state.me.categories) || []).some(c => c.name === name); }
async function Tokens(page) {
  const name = h('input', { class: 'input', placeholder: '例如 laptop、phone', maxlength: 40, required: true });
  const scope = h('select', { class: 'select' }, h('option', { value: 'read' }, '只读：查找和阅读'), h('option', { value: 'write' }, '读写：还能添加'), h('option', { value: 'admin' }, '管理：还能进后台'));
  const priv = h('input', { type: 'checkbox' });
  const list = h('div', { class: 'card' });
  async function load() {
    try {
      const r = await api('GET', '/v1/admin/tokens');
      list.replaceChildren(h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('thead', {}, h('tr', {}, h('th', {}, '设备'), h('th', {}, '权限'), h('th', {}, '创建'), h('th', {}, '最近使用'), h('th', {}))),
        h('tbody', {}, r.tokens.map(t => h('tr', {}, h('td', {}, h('div', { class: 't' }, t.name, t.name === state.me.name ? [' ', h('span', { class: 'badge info' }, '当前')] : null)),
          h('td', {}, h('span', { class: 'badge' }, { read: '只读', write: '读写', admin: '管理' }[t.scope]), t.allow_private ? [' ', h('span', { class: 'badge private' }, '可读私密')] : null),
          h('td', { class: 's' }, fmtTime(t.created_at)), h('td', { class: 's' }, t.last_used ? fmtTime(t.last_used) : '从未使用'),
          h('td', { class: 'num' }, t.name === state.me.name ? null : h('button', { class: 'btn danger sm', onclick: async () => {
            if (!await confirmBox(`吊销 ${t.name} 的令牌？`, '这台设备会立即失去访问权限，已登录的网页也会退出。', '吊销', true)) return;
            try { await api('DELETE', '/v1/admin/tokens/' + encodeURIComponent(t.name)); toast('已吊销'); load(); } catch (e) { fail(e); }
          } }, '吊销'))))))));
    } catch (e) { list.replaceChildren(failNote(e, load)); }
  }
  let making = false;                                       // 连按两下回车只生成一个
  const form = h('form', { class: 'form', onsubmit: async e => {
    e.preventDefault();
    if (making) return;
    making = true;
    try {
      const r = await api('POST', '/v1/admin/tokens', { name: name.value.trim(), scope: scope.value, allow_private: priv.checked });
      making = false; name.value = ''; priv.checked = false; load();
      /* 只显示这一次：点遮罩和按 Esc 不关，只能点“关闭”；主按钮是“复制”，复制后对话框还在 */
      await dialog(`${r.name} 的令牌`, h('div', { class: 'stack' }, h('p', {}, '它只显示这一次，关掉就再也看不到了。在那台设备上用它登录网页，或放进环境变量 KB_TOKEN。'), h('pre', { class: 'secret', 'data-token': '1' }, r.token)),
        [{ label: '关闭', value: false }, { label: '复制', cls: 'primary', keep: async btns => {
          try { await navigator.clipboard.writeText(r.token); btns[1].textContent = '已复制'; }
          catch (ex) {      // http 下没有剪贴板接口：替人把令牌选中（和 copyBox 一样），不报红
            const pre = document.querySelector('pre[data-token]'), rg = document.createRange(), sel = getSelection();
            if (pre) { rg.selectNodeContents(pre); sel.removeAllRanges(); sel.addRange(rg); }
            toast('已选中，请按 Ctrl+C（Mac 上是 ⌘C）复制');
          }
        } }], { sticky: true, wide: true, cls: 'token-once' });
    } catch (ex) { fail(ex); }
    making = false;
  } }, h('div', { class: 'cols' }, h('label', { class: 'field' }, h('span', {}, '设备名'), name), h('label', { class: 'field' }, h('span', {}, '权限'), scope)),
    h('div', { class: 'row' }, h('label', { class: 'check' }, priv, h('span', {}, '允许读取私密文档')), h('span', { class: 'spacer' }), h('button', { class: 'btn primary', type: 'submit' }, '生成令牌')));
  page.replaceChildren(h('p', { class: 'sub' }, '每台设备一个令牌，丢了哪台吊销哪台。库里只保存令牌的哈希。'), list, h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h3', {}, '新增设备')), form));
  load();
}
/* ---------- 标签页：疑似重复、只用一次、全部标签、别名表 ---------- */
async function Tags(page, param) {
  const CONF = { sure: ['确定', 'ok'], likely: ['疑似', 'warn'], unlikely: ['可能不是重复', ''] };
  const ORDER = { sure: 0, likely: 1, unlikely: 2 };
  /* 页面骨架（T50，设计 4.4）：顶上四个数字块；一行工具：四个标签页、找标签、重新检查；一次只显示一张卡片。
     当前的标签页记在地址里（#/admin/tags/single），换标签页不重画整页 */
  const TAB_KEYS = ['dupes', 'single', 'all', 'alias'], TAB_LABEL = { dupes: '疑似重复', single: '只用一次', all: '全部标签', alias: '别名表' };
  let tab = TAB_KEYS.includes(param) ? param : 'dupes';
  const find = h('input', { class: 'input', type: 'search', id: 'tags-find', placeholder: '找标签', 'aria-label': '找标签', autocomplete: 'off' });
  const fill = (el, ...kids) => el.replaceChildren(...h('div', {}, kids).childNodes);     // 和 h() 一样跳过 null、摊平数组
  const errBox = h('div', { hidden: true }), tiles = h('div', { class: 'tiles', id: 'tags-tiles' });
  const panels = Object.fromEntries(TAB_KEYS.map(k => [k, h('div', { class: 'card', id: 'tags-' + k, role: 'tabpanel', 'aria-labelledby': 'tags-tab-' + k, hidden: k !== tab, style: k === 'single' ? 'overflow:hidden' : null }, skeleton(3))]));
  const tabCount = Object.fromEntries(TAB_KEYS.map(k => [k, h('span', { class: 'count', hidden: true })]));
  const tabs = TAB_KEYS.map(k => h('button', { role: 'tab', id: 'tags-tab-' + k, 'data-tab': k, 'aria-controls': 'tags-' + k, 'aria-selected': String(k === tab), tabindex: k === tab ? 0 : -1,
    onclick: () => show(k) }, TAB_LABEL[k], tabCount[k]));
  const seg = h('div', { class: 'seg', role: 'tablist', 'aria-label': '标签', onkeydown: e => {      // 左右方向键换标签页
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    e.preventDefault(); show(TAB_KEYS[(TAB_KEYS.indexOf(tab) + d + TAB_KEYS.length) % TAB_KEYS.length], true);
  } }, tabs);
  const toolbar = h('div', { class: 'toolbar', id: 'tags-tools' }, seg, h('span', { class: 'spacer' }), h('div', { class: 'search' }, icon('search', 's16'), find),
    h('button', { class: 'btn', 'data-act': 'recheck', onclick: () => load(true) }, icon('refresh', 's16'), '重新检查'));
  function show(k, focus, sure) {
    /* T66：多选跨页记着，但不跨标签页。带着选中的离开“只用一次”或“全部标签”先问一句，切过去就清掉 */
    const cur = tab === 'single' ? picked : tab === 'all' ? pickedAll : null;
    if (!sure && k !== tab && cur && cur.size) {
      dialog(`切到“${TAB_LABEL[k]}”？`, h('p', {}, `“${TAB_LABEL[tab]}”里选中的 ${cur.size} 个标签会取消选择。`),
        [{ label: '留在这里', value: false }, { label: '切过去', value: true, cls: 'primary' }]).then(ok => {
        if (!ok) return;
        const was = tab;
        cur.clear(); if (was === 'single') onlyPicked = false; else onlyAll = false;
        show(k, focus, true);
        if (was === 'single') load(); else loadAll();            // 那一页的勾和批量栏跟着去掉
      });
      return;
    }
    tab = k;
    tabs.forEach(b => { const on = b.dataset.tab === k; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; if (on && focus) b.focus(); });
    TAB_KEYS.forEach(x => { panels[x].hidden = x !== k; });
    history.replaceState(null, '', '#/admin/tags/' + k); routedHash = location.hash;      // 不触发 hashchange：不重画整页，刷新后还在这一页
    clearTimeout(findTimer); sync();                         // 还没到时候的“找标签”这里一起做了，不再重画一次
  }
  /* 找标签：对当前的标签页生效，换标签页时带着。疑似重复、只用一次交给体检接口的 q，全部标签交给 /v1/tags 的 q，别名表在前端筛 */
  let checkQ = null, findTimer = 0;
  function sync() {
    const w = find.value.trim();
    if ((tab === 'dupes' || tab === 'single') && checkQ !== w) { singleOffset = 0; dupOffset = 0; load(); }      // 换了词：回到第 1 页
    else if (tab === 'all' && (allQ !== w || allStale)) { if (allQ !== w) allOffset = 0; loadAll(); }
    else if (tab === 'alias') drawAlias();
  }
  find.addEventListener('input', () => { clearTimeout(findTimer); findTimer = setTimeout(sync, 250); });
  const seeDocs = name => { location.hash = '#/admin/items//' + encodeURIComponent(name); };
  const merge = (from, to, extra) => api('POST', '/v1/admin/tags/merge', { from, to, ...(extra || {}) });
  /* 合并按钮：第一次点只是问会改几篇（dry_run），按钮就地变成“确认合并，改 N 篇”，再点一次才真的改。不弹对话框 */
  function mergeButton(getFrom, getTo, after, label, hooks) {
    let armed = false, timer = 0;
    const btn = h('button', { class: 'btn sm', 'data-act': 'merge', onclick: async () => {
      const from = getFrom(), to = getTo();
      if (!from.length || !to) return toast('先选一个要留下的标签', true);
      btn.disabled = true;
      try {
        if (!armed) {
          const r = await merge(from, to, { dry_run: true });
          armed = true; btn.classList.add('primary'); btn.textContent = `确认合并，改 ${r.changed} 篇`;
          if (hooks) hooks.arm();
          clearTimeout(timer); timer = setTimeout(disarm, 8000);
        } else { const r = await merge(from, to); toast(r.message); after(); }
      } catch (e) { fail(e); disarm(); }
      btn.disabled = false;
    } }, label || '合并');
    function disarm() { armed = false; clearTimeout(timer); btn.classList.remove('primary'); btn.textContent = label || '合并'; if (hooks) hooks.disarm(); }
    btn.disarm = disarm; btn.isArmed = () => armed;
    return btn;
  }
  /* 去掉（T42）：从所有文档上去掉这个标签。和合并一样就地确认：第一次点先问会改几篇，再点一次才改 */
  function removeButton(name, after) {
    let armed = false, timer = 0;
    const call = dry => api('POST', '/v1/admin/tags/remove', { tags: [name], dry_run: dry });
    const btn = h('button', { class: 'btn sm ghost danger', 'data-act': 'remove', title: `从所有文档上去掉“${name}”`, onclick: async () => {
      btn.disabled = true;
      try {
        if (!armed) {
          const r = await call(true);
          armed = true; btn.classList.remove('ghost'); btn.classList.add('solid'); btn.textContent = `确认去掉，改 ${r.changed} 篇`;
          clearTimeout(timer); timer = setTimeout(disarm, 8000);
        } else { const r = await call(false); toast(r.message); after(); }
      } catch (e) { fail(e); disarm(); }
      btn.disabled = false;
    } }, '去掉');
    function disarm() { armed = false; clearTimeout(timer); btn.classList.add('ghost'); btn.classList.remove('solid'); btn.textContent = '去掉'; }
    return btn;
  }
  /* 批量按钮（T45）：和单行的一样就地确认。run(dry) 返回 {changed, message}；真改时中途失败也重新读，改了的就是改了 */
  function bulkButton(label, confirm, act, danger, run) {
    let armed = false, timer = 0;
    const btn = h('button', { class: 'btn sm' + (danger ? ' danger' : ''), 'data-act': act, onclick: async () => {
      btn.disabled = true;
      try {
        if (!armed) {
          const r = await run(true, say('正在算'));
          armed = true; btn.classList.add(danger ? 'solid' : 'primary'); btn.textContent = `${confirm}，改 ${r.changed} 篇`;
          clearTimeout(timer); timer = setTimeout(disarm, 8000);
        } else { clearTimeout(timer); const r = await run(false, say('正在处理')); toast(r.message); return load(); }
      } catch (e) { fail(e); if (armed) { disarm(); return load(); } }
      btn.disabled = false;
    } }, label);
    function disarm() { armed = false; clearTimeout(timer); btn.classList.remove('solid', 'primary'); btn.textContent = label; }
    const say = verb => (i, n) => { if (n > 1) btn.textContent = `${verb} ${i} / ${n}…`; };     // 超过 50 个分几次调接口：写做到第几次（T66）
    return btn;
  }
  const chunks = xs => Array.from({ length: Math.ceil(xs.length / 50) }, (_, i) => xs.slice(i * 50, i * 50 + 50));   // 接口一次最多 50 个
  /* 分几次调接口时，同一篇文档可能每次都改到：按接口给的 files 数，一篇只算一次；旧中心机没有 files 就按次数加 */
  const tally = () => { const seen = new Set(); let n = 0, loose = false; return { add(r) { if (Array.isArray(r.files)) r.files.forEach(f => seen.add(f)); else { loose = true; n += r.changed; } }, get changed() { return loose ? n + seen.size : seen.size; } }; };
  /* 分几批真改的时候中途出错（T74）：说清做到第几批、前面的改了没有。前面的不回退，列表会重新读 */
  const partway = (e, i, n, dry) => {
    if (dry || n < 2) return e;
    const err = new Error(`做到第 ${i} / ${n} 批时出错：${e.message || e}。${i > 1 ? `前 ${i - 1} 批已经改了，不回退` : '一批都没有改'}；列表重新读过了，没做完的可以再做一次。`);
    err.status = e.status; return err;
  };
  const batch = async (parts, dry, each) => { let i = 0; for (const part of parts) { i++; try { await each(part, i); } catch (e) { throw partway(e, i, parts.length, dry); } } };
  async function removeMany(names, dry, say) {
    const count = tally(), parts = chunks(names);
    let message = '';
    await batch(parts, dry, async (part, i) => { say(i, parts.length); const x = await api('POST', '/v1/admin/tags/remove', { tags: part, dry_run: dry }); count.add(x); message = x.message; });
    return { changed: count.changed, message: parts.length > 1 ? `已从 ${count.changed} 篇文档上去掉 ${names.length} 个标签` : message };
  }
  /* 多选（T45）跨页记着（T66）：名字 → 那一行的数据（建议、篇数），翻页、换排序、找标签之后还在。一次最多 PICK_MAX 个 */
  const PICK_MAX = 200;
  const picked = new Map(), pickedAll = new Map();
  let onlyPicked = false, onlyAll = false, pickWarned = 0;
  const pickFull = () => { if (Date.now() - pickWarned > 2000) { pickWarned = Date.now(); toast(`一次最多选 ${PICK_MAX} 个：先处理掉这些，再选别的`, true); } };
  /* 手动“并入…”：选目标标签，可以不记进别名表 */
  /* 并入…；rename 时是“改名”（T49）：就是并入一个新名字，输入框里先填好原来的名字 */
  function mergeInto(name, after, rename) {
    const verb = rename ? '改名' : '并入';
    const target = h('input', { class: 'input', placeholder: rename ? '新名字' : '并入哪个标签（可以是一个新名字，相当于改名）', autocomplete: 'off', 'aria-label': rename ? '新名字' : '并入哪个标签' });
    const alias = h('input', { type: 'checkbox', checked: true });
    let armed = '';
    if (rename) target.value = name;
    target.addEventListener('input', () => { armed = ''; });
    dialog(rename ? `把“${name}”改名为…` : `把“${name}”并入…`, h('div', {}, h('p', {}, rename ? `所有带“${name}”的文档会改成新名字。` : `所有带“${name}”的文档会改成目标标签。`),
      h('div', { class: 'field' }, rename ? target : tagInput(target, () => { armed = ''; })),
      h('label', { class: 'check' }, alias, h('span', {}, '记进别名表', h('small', {}, `以后再出现“${name}”，入库时自动换成${rename ? '新名字' : '目标标签'}`)))),
      [{ label: '取消', value: false }, { label: verb, cls: 'primary', keep: async btns => {
        const to = target.value.trim().replace(/[,，]\s*$/, '');
        if (!to) return target.focus();
        if (to === name) { toast('名字没有变', true); return target.focus(); }
        btns[1].disabled = true;
        try {
          if (armed !== to) { const r = await merge([name], to, { dry_run: true, alias: alias.checked }); armed = to; btns[1].textContent = `确认${verb}，改 ${r.changed} 篇`; }
          else { const r = await merge([name], to, { alias: alias.checked }); toast(r.message); btns[0].click(); after(); }
        } catch (e) { fail(e); }
        btns[1].disabled = false;
      } }]);
    if (rename) setTimeout(() => { target.focus(); target.select(); }, 0);
  }
  /* 全部标签（T49）：筛选、排序、分页都交给服务器（标签可能有几千个，一次取不完），每页 50 个；别名列来自体检结果里的别名表 */
  const ALL_PAGE = 50;
  const allFresh = latest(), checkFresh = latest();
  let allSort = 'count', allOffset = 0, allQ = null, allStale = false, aliasOf = new Map();
  const allHead = h('thead'), allBody = h('tbody'), allPager = h('div', { class: 'pager' }), allCount = h('span', { class: 'count' });
  const allBulk = h('div', { class: 'bulk', hidden: true });
  fill(panels.all, h('div', { class: 'card-head' }, h('h3', {}, '全部标签'), allCount), allBulk, h('div', { class: 'table-wrap' }, h('table', { class: 'table mid' }, allHead, allBody)), allPager);
  /* 把选中的合并到一个标签（T66）：目标可以是选中的某一个（它留下），也可以另填 */
  function mergePickedTo() {
    const names = [...pickedAll.keys()], ex = exactTags();
    const target = h('input', { class: 'input', placeholder: '留下哪个，或者填一个新名字', autocomplete: 'off', 'aria-label': '合并到哪个标签' });
    const alias = h('input', { type: 'checkbox', checked: true });
    let armed = '';
    target.addEventListener('input', () => { armed = ''; });
    dialog(`把选中的 ${names.length} 个标签合并到…`, h('div', {}, h('p', {}, '点下面的某一个：它留下，其余并进去。也可以另填一个名字。'),
      h('div', { class: 'row', style: 'flex-wrap:wrap;margin-bottom:12px' }, names.slice(0, 30).map(n => h('button', { class: 'chip static', type: 'button', 'data-keep': n, onclick: () => { target.value = n; armed = ''; target.focus(); } }, n)),
        names.length > 30 ? h('span', { class: 'help' }, `等 ${names.length} 个`) : null),
      h('div', { class: 'field' }, target),
      h('label', { class: 'check' }, alias, h('span', {}, '记进别名表', h('small', {}, '以后再出现并掉的写法，入库时自动换成留下的')))),
      [{ label: '取消', value: false }, { label: '合并', cls: 'primary', keep: async btns => {
        const to = target.value.trim().replace(/[,，]\s*$/, '');
        if (!to) return target.focus();
        const from = names.filter(n => tagNorm(n, ex) !== tagNorm(to, ex));
        if (!from.length) { toast('选中的只有它自己，没有要并进去的', true); return target.focus(); }
        btns[1].disabled = true;
        try {
          const parts = chunks(from), dry = armed !== to;
          const count = tally();
          await batch(parts, dry, async (part, i) => { if (parts.length > 1) btns[1].textContent = `${dry ? '正在算' : '正在处理'} ${i} / ${parts.length}…`; count.add(await merge(part, to, { dry_run: dry, alias: alias.checked })); });
          const changed = count.changed;
          if (dry) { armed = to; btns[1].textContent = `确认合并，改 ${changed} 篇`; }
          else { toast(`把 ${from.length} 个标签合并到了“${to}”，改了 ${changed} 篇。`); pickedAll.clear(); onlyAll = false; btns[0].click(); load(); }
        } catch (e) { fail(e); if (armed === to) { pickedAll.clear(); onlyAll = false; btns[0].click(); load(); } }     // 真改到一半失败：改了的就是改了，重新读
        btns[1].disabled = false;
      } }]);
    setTimeout(() => target.focus(), 0);
  }
  const aliasCell = name => {
    const ex = exactTags(), k = tagNorm(name, ex);
    const list = (aliasOf.get(k) || []).filter(a => tagNorm(a, ex) !== k);
    return h('td', { class: 's aliases' }, list.slice(0, 3).flatMap((a, i) => [i ? '、' : '', h('code', {}, a)]), list.length > 3 ? ` 等 ${list.length} 个` : '');
  };
  const sortTh = (label, key) => h('th', { class: 'sortable' + (key === 'count' ? ' num' : '') + (allSort === key ? ' on' : ''), tabindex: 0, 'data-sort': key, 'aria-sort': allSort === key ? (key === 'name' ? 'ascending' : 'descending') : null,
    onclick: () => { if (allSort !== key) { allSort = key; allOffset = 0; loadAll(); } }, onkeydown: e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.target.click(); } } }, label, allSort === key ? (key === 'name' ? ' ↑' : ' ↓') : '');
  async function loadAll() {
    const ok = allFresh(), w = find.value.trim();
    let r;
    try { r = await api('GET', `/v1/tags?limit=${ALL_PAGE}&offset=${allOffset}&sort=${allSort}&q=${encodeURIComponent(w)}`); }
    catch (e) { if (ok()) allBody.replaceChildren(h('tr', {}, h('td', { colspan: 5 }, h('span', { class: 'muted' }, '读取失败：' + e.message)))); return; }
    if (!ok()) return;
    if (r.total && allOffset >= r.total) { allOffset = Math.floor((r.total - 1) / ALL_PAGE) * ALL_PAGE; return loadAll(); }   // 合并、去掉之后页数变少了：退到最后一页
    allQ = w; allStale = false; allCount.textContent = r.total; panels.all.dataset.q = w;      // data-q：这张卡片是按哪个词读的
    /* 多选（T66）：选中的跨页记着；这一页上有的顺手换成新读到的数据。“只看已选的”时列的是记着的那些，不翻页 */
    r.tags.forEach(t => { if (pickedAll.has(t.name)) pickedAll.set(t.name, t); });
    if (!pickedAll.size) onlyAll = false;
    const shown = onlyAll ? [...pickedAll.values()] : r.tags;
    const boxes = [];
    const allBox = h('input', { type: 'checkbox', 'aria-label': '全选这一页', onchange: () => { const on = allBox.checked; boxes.forEach(b => { if (b.checked !== on) { b.checked = on; b.onchange(); } }); } });
    const gone = n => () => { pickedAll.delete(n); load(); };          // 这一行改名、并入、去掉之后：它不在了，不再算选中的
    function drawAllBulk() {
      allBox.checked = boxes.length > 0 && boxes.every(b => b.checked);
      allBulk.hidden = !pickedAll.size;
      if (!pickedAll.size) return allBulk.replaceChildren();
      const names = [...pickedAll.keys()], away = names.filter(n => !r.tags.some(t => t.name === n)).length;
      const drop = bulkButton('从文档上去掉', '确认去掉', 'remove-picked', true, async (dry, say) => {
        const x = await removeMany(names, dry, say);
        if (!dry) { pickedAll.clear(); onlyAll = false; }
        return x;
      });
      allBulk.replaceChildren(h('b', {}, `已选 ${names.length} 个` + (away && !onlyAll ? `（其中 ${away} 个不在这一页）` : '')),
        h('button', { class: 'btn sm', 'data-act': 'merge-picked-to', disabled: names.length < 2, title: names.length < 2 ? '至少选两个' : null, onclick: mergePickedTo }, '合并到…'), drop, h('span', { class: 'spacer' }),
        h('button', { class: 'btn sm ghost', 'data-act': 'only-picked', 'aria-pressed': String(onlyAll), onclick: () => { onlyAll = !onlyAll; loadAll(); } }, onlyAll ? '看全部' : '只看已选的'),
        h('button', { class: 'btn sm ghost', 'data-act': 'unpick', onclick: () => { const was = onlyAll; pickedAll.clear(); onlyAll = false; boxes.forEach(b => { b.checked = false; b.closest('tr').classList.remove('sel'); }); drawAllBulk(); if (was) loadAll(); } }, '取消选择'));
    }
    allHead.replaceChildren(h('tr', {}, h('th', { class: 'pick' }, allBox), sortTh('标签', 'name'), sortTh('文档数', 'count'), h('th', {}, '别名'), h('th', {}, '')));
    allBody.replaceChildren(...shown.map(t => {
      const box = h('input', { type: 'checkbox', 'aria-label': '选择 ' + t.name, checked: pickedAll.has(t.name) });
      box.onchange = () => {
        if (box.checked && !pickedAll.has(t.name) && pickedAll.size >= PICK_MAX) { box.checked = false; pickFull(); }
        else if (box.checked) pickedAll.set(t.name, t); else pickedAll.delete(t.name);
        tr.classList.toggle('sel', box.checked); drawAllBulk();
      };
      boxes.push(box);
      const tr = h('tr', { class: pickedAll.has(t.name) ? 'sel' : null, 'data-tag': t.name }, h('td', { class: 'pick' }, box), h('td', {}, h('span', { class: 't' }, t.name)), h('td', { class: 'num' }, t.count + ' 篇'), aliasCell(t.name),
        h('td', { class: 'acts' }, h('button', { class: 'btn sm ghost', 'data-act': 'rename', onclick: () => mergeInto(t.name, gone(t.name), true) }, '改名'),
          h('button', { class: 'btn sm ghost', 'data-act': 'into', onclick: () => mergeInto(t.name, gone(t.name)) }, '并入…'), h('button', { class: 'btn sm ghost', 'data-act': 'docs', onclick: () => seeDocs(t.name) }, '看文档'), removeButton(t.name, gone(t.name))));
      return tr;
    }), ...(shown.length ? [] : [h('tr', {}, h('td', { colspan: 5 }, h('span', { class: 'muted' }, w ? `没有含“${w}”的标签` : '还没有标签')))]));
    drawAllBulk();
    const pages = onlyAll ? 1 : Math.ceil(r.total / ALL_PAGE), cur = Math.floor(allOffset / ALL_PAGE) + 1;
    allPager.replaceChildren(onlyAll ? `只列出选中的 ${shown.length} 个` : `共 ${r.total} 个`, ...(pages > 1 ? [h('button', { class: 'btn sm', 'data-act': 'prev', disabled: cur <= 1, onclick: () => { allOffset -= ALL_PAGE; loadAll(); } }, '上一页'), `${cur} / ${pages}`,
      h('button', { class: 'btn sm', 'data-act': 'next', disabled: cur >= pages, onclick: () => { allOffset += ALL_PAGE; loadAll(); } }, '下一页')] : []));
  }
  let showUnlikely = false;      // “可能不是重复”那一档默认收起（T47）；重新读之后照旧
  let chkLast = null, singleOffset = 0, dupOffset = 0, mergingAll = false;
  const DUP_PAGE = 50;                                      // “疑似重复”每页 50 组（T65）：以前只列前 200 组
  const SINGLE_PAGE = 100;                                  // “只用一次”每页 100 个（T51）：批量处理时一页能多选一些
  async function load(recheck) {
    if (mergingAll) return;                   // “按建议全部合并”正在一组一组做：做完它自己会重新读
    const ok = checkFresh(), w = find.value.trim();
    let chk;
    try { chk = await api('GET', `/v1/admin/tags/check?limit=${DUP_PAGE}&duplicates_offset=${dupOffset}&singletons_limit=${SINGLE_PAGE}&singletons_offset=${singleOffset}` + (w ? '&q=' + encodeURIComponent(w) : '') + (recheck === true ? '&fresh=1' : '')); }
    catch (e) { if (ok()) { errBox.hidden = false; fill(errBox, banner('bad', [h('b', {}, '读取失败。'), ' ' + e.message], h('button', { class: 'btn sm', onclick: () => load() }, '重试'))); } return; }
    if (!ok()) return;                        // 打字时先发的晚回来：丢掉
    const sFound = chk.singletons_found ?? chk.singletons.length;
    if (sFound && singleOffset >= sFound) { singleOffset = Math.floor((sFound - 1) / SINGLE_PAGE) * SINGLE_PAGE; return load(); }   // 这一页去空了：退到上一页
    const dFound = chk.duplicates_found ?? chk.duplicates.length;
    if (dFound && dupOffset >= dFound) { dupOffset = Math.floor((dFound - 1) / DUP_PAGE) * DUP_PAGE; return load(); }
    checkQ = w; chkLast = chk; errBox.hidden = true; errBox.replaceChildren();
    panels.dupes.dataset.q = panels.single.dataset.q = w;
    const dupes = chk.duplicates.slice().sort((a, b) => (ORDER[a.confidence] || 0) - (ORDER[b.confidence] || 0));
    // 两样都分页（T51、T65）；数字用全部的个数（T49），和侧栏、概览、kb doctor 一致。找标签时卡片上是筛出来的个数（T50）
    const dupTotal = chk.duplicates_total ?? chk.duplicates.length, singleTotal = chk.singletons_total ?? chk.singletons.length;
    const dupFound = chk.duplicates_found ?? dupTotal, singleFound = chk.singletons_found ?? singleTotal;
    const groupKey = g => g.tags.map(t => t.name).sort().join('\n');
    const dupeRow = (g, gi) => {
      const radios = g.tags.map(t => h('input', { type: 'radio', name: 'keep-' + gi, value: t.name, checked: t.name === g.suggest, onchange: () => { btn.disarm(); keepName.textContent = keep(); } }));
      const keep = () => (radios.find(r => r.checked) || {}).value || '';
      const from = () => g.tags.map(t => t.name).filter(n => n !== keep());
      const keepName = h('b', {}, keep());
      /* “不是重复”：合并按钮在等确认时（T47）变成“取消”，点了合并按钮变回去 */
      const notdup = h('button', { class: 'btn sm ghost', 'data-act': 'notdup', onclick: async () => {
        if (btn.isArmed()) return btn.disarm();
        notdup.disabled = true;
        try { const names = g.tags.map(t => t.name); for (let i = 0; i < names.length; i++) for (let j = i + 1; j < names.length; j++) await api('POST', '/v1/admin/tags/notdup', { a: names[i], b: names[j] }); toast('已记下，以后不再列成一组'); load(); }
        catch (e) { fail(e); notdup.disabled = false; }
      } }, '不是重复');
      const btn = mergeButton(from, keep, load, null, {
        arm: () => { notdup.textContent = '取消'; notdup.dataset.act = 'cancel'; },
        disarm: () => { notdup.textContent = '不是重复'; notdup.dataset.act = 'notdup'; } });
      const [cl, cc] = CONF[g.confidence] || [g.confidence, ''];
      if (g.confidence === 'sure') sure.push({ from, keep, key: groupKey(g) });
      return h('div', { class: 'dupe', 'data-rule': g.rule, 'data-conf': g.confidence },
        h('div', { class: 'names' }, g.tags.map((t, i) => h('label', { class: 'pick-tag', title: t.user ? `${t.user} 篇上是手动打的` : null }, radios[i], t.name, h('small', {}, t.count))),
          h('span', { class: 'arrow-into' }, '留下 ', keepName, '，其余并进去'),
          h('div', { class: 'why' }, h('span', { class: 'badge ' + cc }, cl), ' ' + g.reason)),
        h('div', { class: 'row' }, btn, notdup));
    };
    /* 按建议全部合并（T47）：只算“确定”那一档；每组留下现在选中的（默认是建议的）。先算篇数，再用对话框确认 */
    const sure = [];
    const dupeRows = dupes.map(dupeRow);
    const mainRows = dupeRows.filter((_, i) => dupes[i].confidence !== 'unlikely'), maybeRows = dupeRows.filter((_, i) => dupes[i].confidence === 'unlikely');
    const maybeBox = h('div', { hidden: !showUnlikely }, maybeRows);
    const moreLabel = () => showUnlikely ? '收起可能不是重复的' : `还有 ${maybeRows.length} 组可能不是重复`;
    const more = maybeRows.length ? h('button', { class: 'linkbtn', 'data-act': 'more-dupes', 'aria-expanded': String(showUnlikely), onclick: () => {
      showUnlikely = !showUnlikely; maybeBox.hidden = !showUnlikely; more.setAttribute('aria-expanded', String(showUnlikely)); more.textContent = moreLabel();
    } }, moreLabel()) : null;
    /* T65：算的是全部“确定”的组，不只这一页（别的页按建议留）；一组一组做，卡片头上写做到第几组，可以停下。
       有一组失败就停，前面做完的不回退。一组里的标签在这一轮里刚合并过（比如两个别名指向同一个）就跳过，重新检查后再看 */
    const sureTotal = chk.duplicates_sure ?? sure.length;
    const prog = h('span', { class: 'help', 'data-progress': '', role: 'status', hidden: true });
    const stopBtn = h('button', { class: 'btn sm ghost', 'data-act': 'stop-all', hidden: true }, '停下');
    const mergeAll = sureTotal ? h('button', { class: 'btn sm', 'data-act': 'merge-all', onclick: async () => {
      mergeAll.disabled = true;
      const say = t => { prog.hidden = false; prog.textContent = t; };
      const finish = () => { mergingAll = false; load(); };
      try {
        const here = new Map(sure.map(x => [x.key, x]));
        let groups = null;
        if (chk.duplicates_sure !== undefined && sureTotal > sure.length) {       // 别的页上还有：把“确定”的都取来（把握大的排在前面）
          groups = [];
          for (let off = 0; ; off += 500) {
            const r = await api('GET', `/v1/admin/tags/check?limit=500&duplicates_offset=${off}&singletons_limit=1` + (w ? '&q=' + encodeURIComponent(w) : ''));
            const part = r.duplicates.filter(g => g.confidence === 'sure');
            groups.push(...part);
            if (part.length < r.duplicates.length || r.duplicates.length < 500) break;
          }
        }
        const plan = groups ? groups.map(g => { const mine = here.get(groupKey(g)); return mine ? { from: mine.from(), to: mine.keep() } : { from: g.tags.map(t => t.name).filter(n => n !== g.suggest), to: g.suggest }; })
          : sure.map(x => ({ from: x.from(), to: x.keep() }));
        const count = tally(); let n = 0;
        for (const x of plan) { say(`正在算要改几篇 ${++n} / ${plan.length}`); count.add(await merge(x.from, x.to, { dry_run: true })); }
        const changed = count.changed;
        prog.hidden = true;
        const ok = await dialog(`按建议合并 ${plan.length} 组？`, h('div', {},
          h('ul', { class: 'merge-plan', style: 'margin:0 0 12px;padding-left:18px' }, plan.slice(0, 30).map(x => h('li', {}, x.from.join('、'), ' → ', h('b', {}, x.to))), plan.length > 30 ? h('li', {}, `……还有 ${plan.length - 30} 组`) : null),
          h('p', {}, `会改 ${changed} 篇文档，并记下别名，以后入库自动换成留下的写法。`)),
          [{ label: '取消', value: false }, { label: '全部合并', value: true, cls: 'primary' }]);
        if (!ok) { mergeAll.disabled = false; return; }
        let done = 0, total = 0, skipped = 0, stop = false, failed = null;
        const ex = exactTags(), used = new Set();
        const sum = tally();
        mergingAll = true; mergeAll.hidden = true; stopBtn.hidden = false; stopBtn.onclick = () => { stop = true; stopBtn.disabled = true; };
        say(`已合并 0 / ${plan.length} 组`);
        for (const x of plan) {
          if (stop) break;
          const keys = [...x.from, x.to].map(t => tagNorm(t, ex));
          if (keys.some(k => used.has(k))) { skipped++; continue; }
          try { sum.add(await merge(x.from, x.to)); total = sum.changed; done++; keys.forEach(k => used.add(k)); }
          catch (e) { failed = { x, e }; break; }
          say(`已合并 ${done} / ${plan.length} 组`);
        }
        const tail = skipped ? ` 跳过 ${skipped} 组（里面的标签刚合并过），重新检查后再看。` : '';
        if (failed) toast(`停在“${failed.x.from.join('、')} → ${failed.x.to}”这一组：${failed.e.message}。前面 ${done} 组已经合并，改了 ${total} 篇。`, true);
        else if (stop && done + skipped < plan.length) toast(`停下了：合并了 ${done} / ${plan.length} 组，改了 ${total} 篇。${tail}`);
        else toast(`合并了 ${done} 组，改了 ${total} 篇。${tail}`);
        finish();
      } catch (e) { fail(e); prog.hidden = true; if (mergingAll) finish(); else mergeAll.disabled = false; }
    } }, `按建议全部合并（${sureTotal} 组）`) : null;
    /* 多选跨页记着（T66）：这一页上有的换成新读到的数据（建议可能变了）；“只看已选的”时列的是记着的那些 */
    const pageRows = chk.singletons;
    pageRows.forEach(t => { if (picked.has(t.name)) picked.set(t.name, t); });
    if (!picked.size) onlyPicked = false;
    const singles = onlyPicked ? [...picked.values()] : pageRows;
    const boxes = [], bulk = h('div', { class: 'bulk', hidden: true });
    const allBox = h('input', { type: 'checkbox', 'aria-label': '全选这一页', onchange: () => { const on = allBox.checked; boxes.forEach(b => { if (b.checked !== on) { b.checked = on; b.onchange(); } }); } });
    const gone = n => () => { picked.delete(n); load(); };
    /* 批量栏：按建议并入（只管有建议的，按建议分组各调一次合并）、从文档上去掉。选择一变就重画，已经变成“确认…”的按钮也就变回去 */
    function drawBulk() {
      allBox.checked = boxes.length > 0 && boxes.every(b => b.checked);
      bulk.hidden = !picked.size;
      if (!picked.size) return bulk.replaceChildren();
      const sel = [...picked.values()], sug = sel.filter(t => t.suggest);
      const away = sel.filter(t => !pageRows.some(x => x.name === t.name)).length;
      const into = bulkButton(sug.length && sug.length < sel.length ? `按建议并入（${sug.length} 个）` : '按建议并入', '确认并入', 'merge-picked', false, async (dry, say) => {
        const groups = new Map();
        sug.forEach(t => groups.set(t.suggest, [...(groups.get(t.suggest) || []), t.name]));
        const calls = [...groups].flatMap(([to, names]) => chunks(names).map(part => [part, to]));
        const count = tally(); let i = 0;
        await batch(calls, dry, async ([part, to], k) => { say(k, calls.length); count.add(await merge(part, to, { dry_run: dry })); });
        const changed = count.changed;
        if (!dry) sug.forEach(t => picked.delete(t.name));
        return { changed, message: `并入了 ${sug.length} 个标签，改了 ${changed} 篇。` };
      });
      if (!sug.length) { into.disabled = true; into.title = '选中的都没有建议'; }
      const names = sel.map(t => t.name);
      const drop = bulkButton('从文档上去掉', '确认去掉', 'remove-picked', true, async (dry, say) => {
        const x = await removeMany(names, dry, say);
        if (!dry) { picked.clear(); onlyPicked = false; }
        return x;
      });
      bulk.replaceChildren(h('b', {}, `已选 ${sel.length} 个` + (away && !onlyPicked ? `（其中 ${away} 个不在这一页）` : '')), into, drop, h('span', { class: 'spacer' }),
        h('button', { class: 'btn sm ghost', 'data-act': 'only-picked', 'aria-pressed': String(onlyPicked), onclick: () => { onlyPicked = !onlyPicked; load(); } }, onlyPicked ? '看全部' : '只看已选的'),
        h('button', { class: 'btn sm ghost', 'data-act': 'unpick', onclick: () => { const was = onlyPicked; picked.clear(); onlyPicked = false; boxes.forEach(b => { b.checked = false; b.closest('tr').classList.remove('sel'); }); drawBulk(); if (was) load(); } }, '取消选择'));
    }
    const single = t => {
      const box = h('input', { type: 'checkbox', 'aria-label': '选择 ' + t.name, checked: picked.has(t.name) });
      box.onchange = () => {
        if (box.checked && !picked.has(t.name) && picked.size >= PICK_MAX) { box.checked = false; pickFull(); }
        else if (box.checked) picked.set(t.name, t); else picked.delete(t.name);
        tr.classList.toggle('sel', box.checked); drawBulk();
      };
      boxes.push(box);
      const tr = h('tr', { class: picked.has(t.name) ? 'sel' : null, 'data-tag': t.name }, h('td', { class: 'pick' }, box), h('td', {}, h('div', { class: 't' }, t.name), h('div', { class: 's' }, t.title || '')),
      h('td', { class: 'acts' },
        t.suggest ? mergeButton(() => [t.name], () => t.suggest, gone(t.name), `并入 ${t.suggest}`) : null,
        h('button', { class: 'btn sm ghost', 'data-act': 'into', onclick: () => mergeInto(t.name, gone(t.name)) }, '并入…'),
        h('button', { class: 'btn sm ghost', onclick: () => seeDocs(t.name) }, '看文档'), removeButton(t.name, gone(t.name))));
      return tr;
    };
    const singleRows = singles.map(single);
    drawBulk();
    aliasOf = new Map();                                    // 正名（按认标签的规则）→ 会自动换成它的写法
    for (const [a, t] of Object.entries(chk.aliases || {})) { const k = tagNorm(t, exactTags()); aliasOf.set(k, [...(aliasOf.get(k) || []), a]); }
    const dPages = Math.ceil(dupFound / DUP_PAGE), dCur = Math.floor(dupOffset / DUP_PAGE) + 1;
    const dTurn = d => { dupOffset += d * DUP_PAGE; load(); };
    const dupPager = dPages > 1 ? h('div', { class: 'pager' }, `共 ${dupFound} 组`, h('button', { class: 'btn sm', 'data-act': 'prev', disabled: dCur <= 1, onclick: () => dTurn(-1) }, '上一页'),
      `${dCur} / ${dPages}`, h('button', { class: 'btn sm', 'data-act': 'next', disabled: dCur >= dPages, onclick: () => dTurn(1) }, '下一页')) : null;
    fill(panels.dupes, h('div', { class: 'card-head' }, h('h3', {}, '疑似重复'), dupFound ? h('span', { class: 'count warn' }, dupFound) : null,
        h('span', { class: 'help' }, '只看字面和使用次数；把握大的排在前面'), h('span', { class: 'spacer' }), prog, stopBtn, mergeAll),
      dupes.length ? [mainRows, more ? h('div', { style: 'padding:10px 16px' }, more) : null, maybeBox, dupPager]
        : w ? empty('search', `没有含“${w}”的疑似重复`, '', null, 'sm') : empty('okc', '没有疑似重复的标签', '', null, 'sm'));
    /* 分页（T51）：和全部标签一样“共 N 个 · 上一页 · x / y · 下一页”；选中的翻页之后还记着（T66） */
    const sPages = onlyPicked ? 1 : Math.ceil(singleFound / SINGLE_PAGE), sCur = Math.floor(singleOffset / SINGLE_PAGE) + 1;
    const turn = d => { singleOffset += d * SINGLE_PAGE; load(); };
    const singlePager = h('div', { class: 'pager' }, onlyPicked ? `只列出选中的 ${singles.length} 个` : `共 ${singleFound} 个`, ...(sPages > 1 ? [h('button', { class: 'btn sm', 'data-act': 'prev', disabled: sCur <= 1, onclick: () => turn(-1) }, '上一页'),
      `${sCur} / ${sPages}`, h('button', { class: 'btn sm', 'data-act': 'next', disabled: sCur >= sPages, onclick: () => turn(1) }, '下一页')] : []));
    fill(panels.single, h('div', { class: 'card-head' }, h('h3', {}, '只用过一次'), singleFound ? h('span', { class: 'count' }, singleFound) : null),
      singles.length ? [bulk, h('table', { class: 'table mid' }, h('thead', {}, h('tr', {}, h('th', { class: 'pick' }, allBox), h('th', {}, '标签 · 用在哪篇'), h('th', {}, ''))),
        h('tbody', {}, singleRows)), singlePager] : empty(w ? 'search' : '', w ? `没有含“${w}”的只用过一次的标签` : '没有只用过一次的标签', '', null, 'sm'));
    /* 数字块（全部的个数，不受截断和找标签影响）；点了切到对应的标签页 */
    const nAlias = Object.keys(chk.aliases || {}).length, nMine = (chk.recorded || []).length;
    const avg = chk.docs ? (chk.uses / chk.docs).toFixed(1).replace(/\.0$/, '') : '';
    const share = (a, b) => { const p = Math.round(a / b * 100); return a && !p ? '不到 1%' : p === 100 && a < b ? '99%' : p + '%'; };   // 不是全部就不说 100%
    const tile = (k, label, n, help, warn) => h('a', { class: 'card tile' + (warn ? ' warn' : ''), href: '#/admin/tags/' + k, 'data-tab': k, onclick: e => { e.preventDefault(); show(k); } },
      h('div', { class: 'l' }, label), h('div', { class: 'n' }, n), h('div', { class: 'help' }, help));
    fill(tiles, tile('all', '标签', chk.total, avg ? `平均每篇 ${avg} 个` : '还没有文档'),
      tile('dupes', '疑似重复', `${dupTotal} 组`, dupTotal ? `涉及 ${chk.duplicates_tags} 个标签` : '没有要合并的', dupTotal > 0),
      tile('single', '只用过一次', `${singleTotal} 个`, chk.total ? '占 ' + share(singleTotal, chk.total) : '—'),
      tile('alias', '别名', `${nAlias} 条`, `其中合并时记下的 ${nMine} 条`));
    const setCount = (k, n, cls) => { tabCount[k].textContent = n; tabCount[k].hidden = !n; tabCount[k].className = 'count' + (cls ? ' ' + cls : ''); };
    setCount('dupes', dupTotal, 'warn'); setCount('single', singleTotal); setCount('all', chk.total); setCount('alias', nAlias);
    drawAlias();
    if (tab === 'all') loadAll(); else allStale = true;      // 合并、去掉之后全部标签也要重新读；没在看就等切过去再读
    const c = document.getElementById('tags-count'); if (c) { c.textContent = dupTotal; c.hidden = !dupTotal; }
    if (recheck === true) toast(`检查完了：${dupTotal} 组疑似重复，${singleTotal} 个只用过一次。`);
  }
  /* 别名表：合并时记下的（可以删）一直列着；配置和内置的有一百多条，收起来，要看再展开。找标签时别名和正名都比，配置和内置的一起列 */
  function drawAlias() {
    if (!chkLast) return;
    const recorded = new Set(chkLast.recorded || []), w = find.value.trim(), key = w.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ');
    const aliases = Object.entries(chkLast.aliases || {}).sort((a, b) => (recorded.has(b[0]) - recorded.has(a[0])) || a[0].localeCompare(b[0]));
    const aliasRow = ([a, t]) => h('tr', { 'data-alias': a }, h('td', {}, h('code', {}, a), ' → ', h('b', {}, t)),
      h('td', { class: 'acts' }, recorded.has(a) ? h('button', { class: 'btn sm ghost danger', 'data-act': 'unalias', onclick: async () => {
        if (!await confirmBox('删除这条别名？', `以后“${a}”不再自动换成“${t}”。已经改过的文档不会变回去。`, '删除别名', true)) return;
        try { const r = await api('DELETE', '/v1/admin/tags/alias', { alias: a }); toast(r.message); load(); } catch (e) { fail(e); }
      } }, '删除') : h('span', { class: 'help' }, '配置或内置')));
    const head = h('div', { class: 'card-head' }, h('h3', {}, '别名表'), h('span', { class: 'help' }, '入库时左边的写法自动换成右边的'));
    panels.alias.dataset.q = w;
    if (w) {
      const hit = aliases.filter(([a, t]) => a.includes(key) || t.normalize('NFKC').toLowerCase().includes(key));
      return fill(panels.alias, head, hit.length ? h('table', { class: 'table mid' }, h('tbody', {}, hit.map(aliasRow))) : empty('search', `没有含“${w}”的别名`, '', null, 'sm'));
    }
    if (!aliases.length) return fill(panels.alias, head, empty('', '还没有别名', '合并标签时会自动记下。', null, 'sm'));
    const mine = aliases.filter(([a]) => recorded.has(a)), rest = aliases.filter(([a]) => !recorded.has(a));
    const tb = h('tbody', {}, mine.map(aliasRow));
    const more = rest.length ? h('button', { class: 'linkbtn', 'data-act': 'more-alias', 'aria-expanded': 'false', onclick: () => {
      const open = more.getAttribute('aria-expanded') !== 'true';
      more.setAttribute('aria-expanded', String(open));
      tb.replaceChildren(...(open ? aliases : mine).map(aliasRow));
      more.textContent = open ? '收起配置和内置的别名' : `显示配置和内置的 ${rest.length} 条`;
    } }, `显示配置和内置的 ${rest.length} 条`) : null;
    fill(panels.alias, head, mine.length ? null : h('p', { class: 'help', style: 'padding:12px 16px 0;margin:0' }, '还没有合并时记下的别名。'),
      h('table', { class: 'table mid' }, tb), more ? h('div', { style: 'padding:10px 16px' }, more) : null);
  }
  page.replaceChildren(h('p', { class: 'sub' }, '标签是模型打的，也可以手动改。写法不一样的同一个意思（k8s / K8S / kubernetes）在这里合并；合并会改现有文档，并记下别名，以后入库自动归一。没用的标签可以去掉，只改现有文档。'),
    errBox, tiles, toolbar, ...TAB_KEYS.map(k => panels[k]));
  load();
}
async function Categories(page) {
  let s, o;
  try { [s, o] = await Promise.all([api('GET', '/v1/admin/settings'), api('GET', '/v1/admin/overview')]); } catch (e) { return page.replaceChildren(failNote(e, () => Categories(page))); }
  const count = Object.fromEntries(o.topics.map(t => [t.name, t.count]));
  const tbody = h('tbody'), rows = [];
  function addRow(cat, isNew) {
    const n = h('input', { class: 'input', value: cat.name, 'aria-label': '分类的名字', placeholder: '英文小写，如 finance', disabled: !isNew, style: 'width:150px;font-family:var(--mono);font-size:13px' });
    const desc = h('textarea', { class: 'input', rows: 2, 'aria-label': '分类的说明', placeholder: '一句话说明这个分类收什么，模型靠它来分类', maxlength: 300, style: 'width:100%' }); desc.value = cat.description;
    const lo = h('input', { type: 'checkbox', checked: cat.local_only });
    rows.push({ n, desc, lo, was: cat });
    tbody.append(h('tr', {}, h('td', {}, n), h('td', {}, desc), h('td', {}, h('label', { class: 'check', title: '这个分类的内容只交给本地模型，不发往外部接口' }, lo, '仅本地')),
      h('td', { class: 'num' }, isNew ? '新增' : h('a', { href: '#/admin/items//' + encodeURIComponent(cat.name) }, (count[cat.name] || 0) + ' 篇'))));
    if (isNew) n.focus();
  }
  s.categories.forEach(x => addRow(x, false));
  /* 改了没保存就离开：先问一句（T98；以前直接走，采纳了的建议也一起丢） */
  let saved = false;
  const catUnsaved = () => !saved && page.isConnected && (adopted.length > 0 || rows.some(r => r.n.value.trim() !== (r.was.name || '') || r.desc.value !== (r.was.description || '') || r.lo.checked !== !!r.was.local_only));
  state.unsaved.add(catUnsaved); state.cleanup.push(() => state.unsaved.delete(catUnsaved));
  const sealedText = d => { const n = Object.values(d || {}).reduce((a, x) => a + x, 0); return n ? `，${n} 篇已标成私密，${state.me.auto_sync_seconds > 0 ? `约 ${state.me.auto_sync_seconds} 秒后检索跟上` : '点“立即同步”之后检索跟上'}` : ''; };
  /* 在 kb.toml 里把分类改成“仅本地”的（不是在这里改的）：以前入库的还没标私密，这里说出来并给一个按钮（T86） */
  const leftN = Object.values(s.unsealed || {}).reduce((a, x) => a + x, 0);
  const sealNote = leftN ? banner('warn', [h('b', {}, `“仅本地”分类里有 ${leftN} 篇还没有标成私密。`), ` ${Object.keys(s.unsealed).join('、')}：它们是分类改成仅本地之前入库的，还在普通检索里，没有私密权限的令牌也看得到。`],
    h('button', { class: 'btn sm', onclick: async ev => {
      if (!await confirmBox(`把这 ${leftN} 篇标成私密？`, '标了之后只有带私密权限的令牌看得到，也不再推到镜像。它们以前已经交给外部模型处理过，这一点改不回来。', '标成私密', true)) return;
      ev.target.disabled = true;
      try { const r = await api('PUT', '/v1/admin/settings', { seal: true }); toast('好了' + sealedText(r.sealed)); route(); } catch (e) { fail(e); ev.target.disabled = false; }
    } }, '标成私密')) : null;
  const builtin = o.topics.filter(t => t.name[0] === '_');
  /* 模型建议的新分类：采纳 = 填成分类表的最后一行，等“保存”一起生效；忽略走建议接口 */
  const suggBox = h('div', { id: 'cat-suggestions' });
  const adopted = [];            // 采纳了、等保存的：{name, ids}
  async function loadSugg() {
    let r;
    try { r = await api('GET', '/v1/admin/categories/suggestions'); } catch (e) { return suggBox.replaceChildren(banner('bad', e.message)); }
    const list = r.suggestions.filter(x => !rows.some(row => row.n.value.trim() === x.name));
    if (!list.length) return suggBox.replaceChildren();
    suggBox.replaceChildren(h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h3', {}, '模型建议的新分类'), h('span', { class: 'count' }, list.length),
      h('span', { class: 'help' }, '模型觉得现有分类都不合适时会提一个；采纳之前不会生效')),
      list.map(x => {
        const waiting = x.items.filter(it => it.status === 'review');
        const move = h('input', { type: 'checkbox', checked: waiting.length > 0 });
        return h('div', { class: 'sugg', 'data-name': x.name },
          h('div', { class: 'body' }, h('div', { class: 't' }, h('code', {}, x.name), ' ', h('span', { class: 'muted' }, `被建议 ${x.count} 次`)),
            x.description ? h('div', { class: 's' }, x.description) : null,
            x.items.length ? h('div', { class: 's' }, '来自：' + x.items.map(it => it.title).join('、')) : null,
            waiting.length ? h('label', { class: 'check' }, move, h('span', {}, `保存时把这 ${waiting.length} 篇归到这个分类`)) : null),
          h('div', { class: 'row' },
            h('button', { class: 'btn sm primary', 'data-act': 'adopt', onclick: () => {
              addRow({ name: x.name, description: x.description || '', local_only: false }, true);
              adopted.push({ name: x.name, ids: move.checked ? waiting.map(it => it.id) : [] });
              toast(`已填进分类表最后一行，点“保存”后生效`); loadSugg();
            } }, '采纳'),
            h('button', { class: 'btn sm ghost', 'data-act': 'ignore', onclick: async ev => {
              ev.target.disabled = true;
              try { await api('POST', '/v1/admin/categories/suggestions', { name: x.name, action: 'ignore' }); toast('已忽略。再被建议 5 次以上才会重新出现'); loadSugg(); } catch (e) { fail(e); ev.target.disabled = false; }
            } }, '忽略')));
      })));
  }
  loadSugg();
  /* 保存之后：采纳时勾了“归到这个分类”的那几篇逐篇确认入库 */
  async function moveAdopted() {
    let ok = 0, bad = 0;
    for (const a of adopted.splice(0)) for (const id of a.ids) {
      try { await api('POST', `/v1/admin/items/${id}/approve`, { category: a.name }); ok++; } catch (e) { bad++; }
    }
    if (ok || bad) toast(`已把 ${ok} 篇归到新分类` + (bad ? `，${bad} 篇没有成功，请到“待处理”里逐篇处理` : ''), bad > 0);
  }
  page.replaceChildren(h('p', { class: 'sub' }, '模型分类时只能从这张表里选。说明会原样发给模型，写得越具体分得越准。'), ...(sealNote ? [sealNote] : []), suggBox,
    h('div', { class: 'card' }, h('div', { class: 'table-wrap' }, h('table', { class: 'table mid' }, h('thead', {}, h('tr', {}, h('th', {}, '分类名'), h('th', {}, '说明'), h('th', {}, '隐私'), h('th', { class: 'num' }, '文档'))), tbody)),
      h('div', { class: 'row', style: 'padding:12px 16px' }, h('button', { class: 'btn sm', onclick: () => addRow({ name: '', description: '', local_only: false }, true) }, '新增分类'), h('span', { class: 'spacer' }),
        h('button', { class: 'btn primary', onclick: async ev => {
          /* 改成“仅本地”的分类里已经有文档：它们会跟着标成私密。先说清楚动多少篇、意味着什么（T86） */
          const turned = rows.filter(r => r.lo.checked && !r.was.local_only && r.was.open_docs > 0);
          if (turned.length && !await confirmBox(`把“${turned.map(r => r.was.name).join('、')}”设成仅本地？`,
            `里面已有的 ${turned.reduce((a, r) => a + r.was.open_docs, 0)} 篇会一起标成私密：从普通检索里撤掉，只有带私密权限的令牌看得到，也不再推到镜像。它们以前已经交给外部模型处理过，这一点改不回来。`, '设成仅本地', true)) return;
          ev.target.disabled = true;
          try { const r = await api('PUT', '/v1/admin/settings', { categories: rows.filter(r => r.n.value.trim()).map(r => ({ name: r.n.value.trim(), description: r.desc.value, local_only: r.lo.checked })) }); saved = true; toast('分类表已保存' + sealedText(r.sealed)); await moveAdopted(); state.me = await api('GET', '/v1/me'); route(); }
          catch (e) { fail(e); ev.target.disabled = false; }
        } }, '保存'))),
    h('p', { class: 'help' }, '分类名定下后不能改名或删除（已有文档按分类名分目录存放）。保存在 ', h('code', {}, s.overlay_file), '，优先于 kb.toml。'),
    builtin.length ? h('div', { class: 'card' }, h('h3', {}, '内置的分类'), h('div', { class: 'table-wrap' }, h('table', { class: 'table' }, h('tbody', {},
      builtin.map(t => h('tr', {}, h('td', {}, h('code', {}, t.name)), h('td', { class: 's' }, t.description), h('td', { class: 'num' }, t.count + ' 篇'))))))) : '');
}
async function System(page) {
  let s, o;
  try { [s, o] = await Promise.all([api('GET', '/v1/admin/settings'), api('GET', '/v1/admin/overview')]); } catch (e) { return page.replaceChildren(failNote(e, () => System(page))); }
  const num = (v, step, min, max) => h('input', { class: 'input', type: 'number', value: v, step, min, max, style: 'width:110px' });
  const q = num(s.pipeline.min_quality, 1, 1, 5), c = num(s.pipeline.min_confidence, 0.05, 0, 1), d = num(s.pipeline.max_drop_ratio, 0.05, 0, 1);
  const keepDays = num((s.trash || {}).keep_days, 1, 0, 365);
  const base = new Map([q, c, d, keepDays].map(el => [el, el.value]));        // 读到的值；保存成功后更新
  const sysUnsaved = () => page.isConnected && [...base].some(([el, v]) => el.value !== v);
  state.unsaved.add(sysUnsaved); state.cleanup.push(() => state.unsaved.delete(sysUnsaved));
  keepDays.setAttribute('aria-label', '回收站保留天数');
  const act = (label, name, body, confirmText, primary) => h('button', { class: 'btn sm' + (primary ? ' primary' : ''), onclick: async ev => {
    if (confirmText && !await confirmBox(label, confirmText, '开始')) return;
    ev.target.disabled = true;
    try {
      const r = await api('POST', '/v1/admin/actions/' + name, body || {});
      if (name === 'doctor') await dialog(r.ok ? '检查通过' : '检查发现问题', h('pre', { class: 'pre', style: 'max-height:55vh;overflow:auto' }, r.output), [{ label: '关闭', value: true, cls: 'primary' }]);
      else toast(name === 'retry' ? (r.queued ? `已把 ${r.queued} 个来源重新排队` : '没有需要重试的来源') : (r.message || '已加入后台任务，进度见“后台任务”'));
    } catch (e) { fail(e); }
    ev.target.disabled = false;
  } }, label);
  const block = (title, state, help, ...btns) => h('div', { class: 'sysrow' }, h('div', {}, h('b', {}, title), h('div', { class: 's' }, state), help ? h('div', { class: 'help' }, help) : null), h('div', { class: 'row' }, btns.filter(Boolean)));
  page.replaceChildren(h('p', { class: 'sub' }, '维护动作、入库把关和只读的配置信息。'),
    ...o.warnings.map(w => note('warn', w)),
    h('div', { class: 'card' }, h('h3', {}, '维护'),
      block('索引', syncLine(o), o.auto_sync_seconds > 0 ? `新文档入库后空闲 ${o.auto_sync_seconds} 秒自动同步。` : '自动同步已关闭。', act('立即同步', 'sync')),
      block('备份', o.last_backup ? [fmtTime(o.last_backup.at), ' ', backupCheck(o.last_backup), ' · ', o.last_backup.file] : h('span', { class: 'badge warn' }, '还没有备份过'), '备份位置和自动备份在 kb.toml 的 [backup] 里设置。', act('立即备份', 'backup')),
      block('内容更新', '检查收藏的项目和已入库的网页有没有变化', '网页一次最多检查 50 个最久没查过的；有更新的重新处理，原链接失效的会标出来。', act('更新 GitHub 项目信息', 'refresh'), act('检查网页更新', 'refresh', { type: 'web' })),
      block('提醒', `未完成 ${o.remind.todo} 条，其中到期 ${o.remind.due} 条 · ${o.remind.push ? '已配置推送' + (o.remind.hint ? '（只推提示，不带原文）' : '') : '没有配置推送，到期只在网页里提示'}`, '推送地址在 kb.toml 的 [remind] 里设置；提醒在主页用 /提醒 管理。', o.remind.push ? act('发一条测试', 'remind-test') : null),
      block('保险箱', o.vault.exists ? `${o.vault.count} 条密文 · 网页里解锁：${o.vault.web_unlock ? '允许' : '不允许（只在扩展和命令行里解锁）'}` : '还没有建',
        '端到端加密：这里只有密文，后台看不到内容，也不能重设主密码。密文在状态库里，会随“备份”一起备份。是否允许网页解锁在 kb.toml 的 [vault] 里设置。'),
      block('语义检索', qmdLine(o.qmd), '', o.qmd.enabled ? act('重启常驻 QMD', 'qmd', null, '语义检索会中断几秒到几十秒（要重新加载模型）。') : null),
      block('Git 镜像', o.mirror ? [o.mirror.last ? `${o.mirror.last.docs} 篇，上次发布 ${fmtTime(o.mirror.last.at)}` : '还没有发布过', ' · ', o.mirror.remote] : '没有配置（其他机器只能在线查询）', o.mirror ? (o.mirror.auto_push ? '每次同步后自动发布。' : '手动发布。') : '', o.mirror ? act('发布镜像', 'publish') : null),
      block('私密内容', modelLine(o.models.local) === '未配置' ? '没有配置本地模型' : '本地模型：' + modelLine(o.models.local), '本地模型恢复后，把搁置的私密内容重新处理。', act('重试私密未处理', 'retry')),
      block('自检', '检查依赖、目录、索引和模型连通', '', act('运行检查', 'doctor'), act('完整检查本地模型', 'doctor', { full: true }, '会真实调用本地模型做分类、长文和识图测试，可能需要几分钟。'))),
    h('div', { class: 'card' }, h('h3', {}, '入库把关'), h('div', { class: 'form' },
      h('label', { class: 'field inline' }, q, h('span', {}, '最低质量评分（1–5）：低于它的文档进待确认')),
      h('label', { class: 'field inline' }, c, h('span', {}, '分类最低把握（0–1）：低于它的文档进待确认')),
      h('label', { class: 'field inline' }, d, h('span', {}, '最大删除比例（0–1）：清洗时删掉的内容超过它就进待确认')),
      h('div', { class: 'row' }, h('span', { class: 'help' }, '立即生效，保存在 ', h('code', {}, s.overlay_file)), h('span', { class: 'spacer' }), h('button', { class: 'btn primary', onclick: async ev => {
        /* 先在这里看一遍，说清是哪一格（T88；以前是服务器回一句带配置键名的话） */
        const num = (el, lo, hi, whole) => { const v = el.value.trim(), n = Number(v); return v !== '' && Number.isFinite(n) && n >= lo && n <= hi && (!whole || Number.isInteger(n)); };
        const wrong = !num(q, 1, 5, true) ? [q, '最低质量评分要填 1 到 5 的整数'] : !num(c, 0, 1) ? [c, '分类最低把握要填 0 到 1 之间的数'] : !num(d, 0, 1) ? [d, '最大删除比例要填 0 到 1 之间的数'] : null;
        [q, c, d].forEach(el => el.removeAttribute('aria-invalid'));
        if (wrong) { wrong[0].setAttribute('aria-invalid', 'true'); wrong[0].focus(); return toast(wrong[1], true); }
        ev.target.disabled = true;
        try { await api('PUT', '/v1/admin/settings', { pipeline: { min_quality: q.value, min_confidence: c.value, max_drop_ratio: d.value } }); [q, c, d].forEach(el => base.set(el, el.value)); toast('已保存'); } catch (e) { fail(e); }
        ev.target.disabled = false;
      } }, '保存')))),
    h('div', { class: 'card' }, h('h3', {}, '回收站'), h('div', { class: 'form' },
      h('label', { class: 'field inline' }, keepDays, h('span', {}, '回收站保留天数（0–365）。0 = 关闭回收站，删除就是直接删')),
      h('div', { class: 'row' }, h('button', { class: 'btn primary sm', onclick: async ev => {
        /* 改小了：超过新天数的会在下一次清理时永久删掉；改成 0：回收站里现有的全部清空。先问一句（T84） */
        if (!/^\d+$/.test(String(keepDays.value).trim())) return toast('保留天数填一个 0 到 365 的整数', true);
        const was = Number(state.me.trash_days ?? (s.trash || {}).keep_days), now = Number(keepDays.value);
        if (Number.isFinite(now) && Number.isFinite(was) && now < was && !await confirmBox(now <= 0 ? '关闭回收站？' : `保留天数从 ${was} 天改成 ${now} 天？`,
          now <= 0 ? '回收站里现有的内容会被永久删除；以后删除就是直接删，不能放回。' : `回收站里放了超过 ${now} 天的内容会被永久删除，不能放回。`, now <= 0 ? '关闭并清空' : '改小', true)) return;
        ev.target.disabled = true;
        try { const r = await api('PUT', '/v1/admin/settings', { trash: { keep_days: keepDays.value } }); state.me.trash_days = r.trash.keep_days; base.set(keepDays, keepDays.value); toast('已保存'); } catch (e) { fail(e); }
        ev.target.disabled = false;
      } }, '保存')))),
    h('div', { class: 'card' }, h('h3', {}, '只能在配置文件里改的项目'),
      h('dl', { class: 'kv' }, h('dt', {}, '外部模型'), h('dd', {}, modelLine(s.models.external)), h('dt', {}, '本地模型'), h('dd', {}, modelLine(s.models.local)),
        h('dt', {}, '隐私规则'), h('dd', {}, s.privacy_rules.length ? s.privacy_rules.map(r => h('div', {}, h('code', {}, r.glob ? '路径 ' + r.glob : '域名 ' + r.domain))) : '没有'),
        h('dt', {}, '敏感信息检查'), h('dd', {}, !s.scan || !s.scan.enabled ? '已关闭' : [s.scan.rules.map(r => h('span', { class: 'tag' }, r.label)),
          s.scan.missing.length ? h('div', { class: 'help' }, `kb.toml 里写了 scan_rules，没有包括：${s.scan.missing.map(r => r.label).join('、')}`) : null]),
        h('dt', {}, '配置文件'), h('dd', {}, h('code', {}, s.config_file))),
      h('p', { class: 'help', style: 'padding:0 16px 14px;margin:0' }, '模型地址、密钥、抓取线路、备份位置和隐私规则涉及安全，只能在中心机的 kb.toml 里修改，改后重启 kb serve。')));
}

/* ---------- 路由 ---------- */
function route() {
  state.cleanup.splice(0).forEach(fn => { try { fn(); } catch (e) { /* 忽略 */ } });
  [...state.open].forEach(fn => { try { fn(); } catch (e) { /* 忽略 */ } });   // 开着的对话框和抽屉：调它们自己的关闭函数（T82），不是只把元素摘掉
  document.querySelectorAll('.overlay:not(.keep)').forEach(x => x.remove());
  document.querySelectorAll('.drawer, .drawer-back').forEach(x => x.remove());
  const parts = location.hash.replace(/^#\/?/, '').split('/');
  if (parts[0] === 'admin') {
    const stop = (ic, title, text) => $app.replaceChildren(h('div', {}, Topbar(true), h('main', { class: 'narrow' }, empty(ic, title, text, h('a', { class: 'btn', href: '#/' }, '回到主页')))));
    if (!state.me) { try { sessionStorage.setItem('kb-after-login', location.hash); } catch (e) { /* 存储被禁用：登录后回首页 */ } location.hash = '#/'; return; }   // 登录之后回到这里（T88）
    if (!can('admin')) return stop('shield', '这个令牌没有管理权限', `现在登录的是“${state.me.name}”（${SCOPE[state.me.scope] || state.me.scope}）。在中心机上运行 kb token add 设备名 --scope admin 生成一个管理令牌，再用它登录。`);
    if (window.innerWidth < ADMIN_MIN_WIDTH) return stop('monitor', '管理功能请在电脑上使用', `后台有表格和并排的详情，窗口至少要 ${ADMIN_MIN_WIDTH} 像素宽。手机上可以查找、阅读和添加。`);
    let word = '';
    try { word = decodeURIComponent(parts[3] || ''); } catch (e) { /* 地址写坏了（%后面不是两位十六进制）：当成没带筛选词（T88） */ }
    return $app.replaceChildren(Admin(parts[1] || '', parts[2] || '', word));
  }
  $app.replaceChildren(Home());
}
function readShare() {
  const q = new URLSearchParams(location.search);
  if (!q.has('share')) return;
  const sh = { title: (q.get('title') || '').trim(), text: (q.get('text') || '').trim(), url: (q.get('url') || '').trim(), files: parseInt(q.get('files') || '0', 10) || 0 };
  if (sh.title || sh.text || sh.url || sh.files) state.share = sh;
  history.replaceState(null, '', location.pathname + '#/');       // 地址栏清干净：刷新页面不会重复带入
}
async function boot() {
  let failed = null;
  try { state.me = await api('GET', '/v1/me'); } catch (e) { state.me = null; if (e.status !== 401) failed = e; }
  route();
  /* 不是“没登录”而是没连上、服务器出错：以前只剩一个登录按钮，像是被登出了（T96） */
  if (failed) $app.prepend(h('div', { class: 'boot-fail' }, banner('bad', [h('b', {}, '没有连上知识库。'), ' ' + failed.message], h('button', { class: 'btn sm', onclick: () => boot() }, '重试'))));
}
/* 站内跳转（点导航、后退、改地址栏）前，有没保存的东西先问一句：以前只有关页面、刷新时问（T88） */
const dirty = () => { for (const fn of [...state.unsaved]) { try { if (fn()) return true; } catch (x) { state.unsaved.delete(fn); } } return false; };
let routedHash = location.hash, leaveOk = false, leaveAsking = false;
window.addEventListener('hashchange', async () => {
  const want = location.hash;
  if (!leaveOk && dirty()) {
    history.replaceState(null, '', routedHash || '#/');        // 先回到原来的地址（不触发 hashchange），问完再走
    if (leaveAsking) return;
    leaveAsking = true;
    const go = await confirmBox('离开这一页？', '还有没保存的内容，离开之后就没有了。', '离开', true);
    leaveAsking = false;
    if (!go) return;
    leaveOk = true; location.hash = want; return;
  }
  leaveOk = false; routedHash = want; route();
});
/* 有没保存的东西时关页面、刷新：浏览器先问一句（T77）。state.unsaved 里是一个个“现在有没有没保存的”函数 */
window.addEventListener('beforeunload', e => {
  for (const fn of [...state.unsaved]) { let on = false; try { on = fn(); } catch (x) { state.unsaved.delete(fn); } if (on) { e.preventDefault(); e.returnValue = ''; return; } }
});
/* 后台只在够宽时显示：窗口跨过这条线时重画（J4） */
let wasWide = window.innerWidth >= ADMIN_MIN_WIDTH;
let resizeTimer = null;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);                    // 等窗口停下来再看：拖动中途和一闪而过的变化不重画（重画会丢掉没保存的输入）
  resizeTimer = setTimeout(() => {
    const wide = window.innerWidth >= ADMIN_MIN_WIDTH;
    if (wide !== wasWide && location.hash.startsWith('#/admin')) {
      if (dirty()) return;                      // 有没保存的修改：先不重画，保存或放弃之后再调窗口（T90）
      route();
    }
    wasWide = wide;
  }, 200);
});
readShare();
if ('serviceWorker' in navigator && window.isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => { /* 没有它只是不能从分享菜单接收文件 */ });
boot();
