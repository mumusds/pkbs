'use strict';
const $ = id => document.getElementById(id);
/* 测试结果：一句结论加一句怎么办，图标跟着颜色走。 */
function show(text, cls) {
  const m = $('msg'), [title, ...rest] = text.split(/(?<=[。])/);
  const body = document.createElement('div'); body.className = 'body';
  const b = document.createElement('b'); b.textContent = title.replace(/。$/, ''); body.append(b);
  if (rest.length) { const small = document.createElement('small'); small.textContent = rest.join(''); body.append(small); }
  m.className = 'msg ' + cls; m.setAttribute('role', cls === 'bad' ? 'alert' : 'status');
  m.replaceChildren(KB.icon({ ok: 'okc', warn: 'alert', bad: 'badc' }[cls] || 'info', ''), body); m.hidden = false;
}
KB.decorate();
function isOwnNetwork(host) {
  return /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)/.test(host) || /\.(ts\.net|local|lan|internal)$/.test(host) || !host.includes('.');
}
(async () => { const c = await KB.config(); $('url').value = c.url; $('token').value = c.token; $('describe').checked = c.describe; })();
$('describe').addEventListener('change', () => chrome.storage.local.set({ describe: $('describe').checked }));
$('form').addEventListener('submit', async e => {
  e.preventDefault();
  let u;
  try { u = new URL($('url').value.trim()); if (!/^https?:$/.test(u.protocol)) throw new Error(); } catch (err) { return show('地址不合法，要以 http:// 或 https:// 开头。', 'bad'); }
  const cfg = { url: u.origin + u.pathname.replace(/\/+$/, ''), token: $('token').value.trim() };
  const origins = [u.origin + '/*'];
  try {                                                   // 必须在点击事件里直接申请
    if (!(await chrome.permissions.contains({ origins })) && !(await chrome.permissions.request({ origins }))) {
      return show('没有获得访问这个地址的权限，扩展无法连接中心机。再点一次“保存并测试”，在浏览器的提示里选择允许。', 'bad');
    }
  } catch (err) { return show('申请权限失败：' + err.message, 'bad'); }
  $('state').textContent = '正在测试…';
  try {
    const me = await KB.api('GET', '/v1/me', undefined, cfg);
    await chrome.storage.local.set(cfg);
    const plain = u.protocol === 'http:' && !isOwnNetwork(u.hostname);
    if (me.scope === 'read') show(`已连接，设备名 ${me.name}。但这个令牌只有读权限，不能保存页面；请换一个 write 权限的令牌。`, 'warn');
    else if (plain) show(`已连接，设备名 ${me.name}。注意：这是公网上的明文 HTTP 地址，令牌和页面内容在传输中没有加密。请在中心机前面加 HTTPS。`, 'warn');
    else show(`已连接，设备名 ${me.name}，权限 ${me.scope}。现在可以点工具栏上的图标保存页面了。`, 'ok');
  } catch (err) { show(err.message + (err.status === 401 ? '。请检查令牌是否粘贴完整、是否已被吊销。' : ''), 'bad'); }
  $('state').textContent = '';
});
/* 快捷键：读浏览器里现在实际生效的（用户可能改过，也可能和别的扩展冲突而没有分到）。 */
const KEY_ORDER = ['_execute_action', 'save-selection', 'open-input'];
const KEY_TEXT = { _execute_action: '打开弹窗，保存当前页面', 'save-selection': '直接保存选中的内容（没有选中时保存整页）', 'open-input': '调出输入框小窗口（查找、添加）' };
(async () => {
  const firefox = typeof browser !== 'undefined' && !!(browser.runtime && browser.runtime.getBrowserInfo);   // 特性检测：这个接口只有 Firefox 有
  $('keysOpen').hidden = firefox; $('keysHow').hidden = !firefox;
  $('keysOpen').addEventListener('click', () => chrome.tabs.create({ url: 'chrome://extensions/shortcuts' }));
  let all = [];
  try { all = await chrome.commands.getAll(); } catch (e) { /* 读不到就只列说明 */ }
  const rows = KEY_ORDER.map(name => {
    const c = all.find(x => x.name === name) || {};
    const tr = document.createElement('tr'), k = document.createElement('td'), d = document.createElement('td');
    if (c.shortcut) c.shortcut.split('+').forEach((part, i) => { if (i) k.append(' '); const kbd = document.createElement('kbd'); kbd.textContent = part; k.append(kbd); });
    else { k.className = 'none'; k.textContent = '没有设置'; }
    d.textContent = KEY_TEXT[name];
    tr.dataset.cmd = name; tr.append(k, d);
    return tr;
  });
  $('keyRows').replaceChildren(...rows);
})();
