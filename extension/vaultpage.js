/* 保险箱页面：解锁、查看、存入、改密码。解锁后的密钥只放在 chrome.storage.session 里
   （只在内存里，关掉浏览器就没了，网页脚本读不到），15 分钟不用自动锁上。
   公钥按中心机地址记在 chrome.storage.local 的 vaultPins 里（T60）：没解锁时存入只用公钥，公钥又来自中心机，
   记下来才发现得了被换。解锁后记由私钥算出的那把；从没记过时，第一次没解锁存入记下中心机给的。 */
'use strict';
const $ = id => document.getElementById(id);
const LOCK_AFTER = 15 * 60000;
let cfg, st, keys = null, items = [], pinned = '';

function msg(text, cls) {
  const m = $('msg'); m.hidden = !text; m.className = 'msg ' + (cls || 'info'); m.setAttribute('role', cls === 'bad' ? 'alert' : 'status');
  m.replaceChildren(...(text ? [KB.icon({ ok: 'okc', warn: 'alert', bad: 'badc' }[cls] || 'info', ''), el('div', { class: 'body' }, text)] : []));
}
function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (k.startsWith('on')) n.addEventListener(k.slice(2), v); else if (v === true) n.setAttribute(k, ''); else if (v !== false && v != null) n.setAttribute(k, v); }
  n.append(...kids.filter(k => k != null));
  return n;
}
const api = (method, path, body) => KB.api(method, '/v1/vault' + path, body, cfg);
async function run(fn, btn) {
  if (btn) btn.disabled = true;
  try { msg(''); await fn(); } catch (e) { msg(e.message, 'bad'); }
  if (btn) btn.disabled = false;
}
async function saveKeys() { await chrome.storage.session.set({ vault: keys ? { keys: Vault.exportKeys(keys), until: Date.now() + LOCK_AFTER, url: cfg.url } : null }); }
async function lock() { keys = null; await saveKeys(); show(); }
async function pin(pk) {
  const all = (await chrome.storage.local.get('vaultPins')).vaultPins || {};
  all[cfg.url] = pinned = pk;
  await chrome.storage.local.set({ vaultPins: all });
}
/* 解锁之后记下私钥算出的公钥。以前记的和它不一样时返回提示：那时没解锁存入的，用的可能是别人的公钥 */
async function trust(k) {
  const mine = Vault.exportKeys(k).pk, stale = pinned && pinned !== mine;
  await pin(mine);
  return stale ? '这台设备以前记下的公钥和你的私钥对不上：以前没解锁时从这里存入的内容可能解不开。' : '';
}
const swapped = () => !keys && !!pinned && st.pubkey !== pinned;
let shownCode = '';
/* 恢复码只出现这一次：四位一组显示，可以复制；只有点“我已经记下了”才能离开这一步。 */
function showCode(code) {
  shownCode = code;
  const groups = code.replace(/[^0-9A-Za-z]/g, '').match(/.{1,4}/g) || [];
  $('codeText').replaceChildren(...groups.map(g => el('span', {}, g)));
  $('codeState').textContent = '';
  for (const id of ['create', 'unlock', 'recover']) $(id).hidden = true;
  $('codeBox').hidden = false; $('main').hidden = true; $('codeDone').focus();
}
function twice(a, b) { if ($(a).value !== $(b).value) throw new Error('两次输入不一样'); return $(a).value; }

function show() {
  for (const id of ['create', 'unlock', 'recover', 'codeBox']) $(id).hidden = true;
  $('lock').hidden = !keys; $('main').hidden = !st.exists;
  // 关不掉的警告：手里有私钥、而中心机给的公钥（存入用的顶层 pubkey、记录里的 pubkey，两处都比）和它对不上。只在解锁期间显示
  const mine = keys && Vault.exportKeys(keys).pk;
  $('pubkeyWarn').hidden = !(mine && st.exists && [st.pubkey, st.record && st.record.pubkey].some(p => p && p !== mine));
  if (!st.exists) { $('create').hidden = false; $('newpw').focus(); return; }
  $('unlock').hidden = !!keys;
  $('addState').textContent = keys ? '' : swapped() ? '中心机给的公钥和这台设备记下的不一样，可能被人换过。先解锁再存。' : '没解锁也能存（只用公钥加密）；查看要先解锁';
  $('passwd').parentElement.hidden = !keys;
  if (keys) Vault.fingerprint(Vault.exportKeys(keys).pk).then(f => { $('fp').textContent = '公钥指纹 ' + f + '。换主密码不用重新加密内容；恢复码不变。'; });
  draw();
}
function draw() {
  const q = $('q').value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  /* 展开着的那一条原样留着：以前在上面搜一下、存一条新的，整张列表重画，正在改的内容就没了（0.3.11） */
  const open = new Map([...$('list').querySelectorAll('.vitem')].filter(x => !x.querySelector('.vbody').hidden).map(x => [x.dataset.key, x]));
  const key = it => it.id + ':' + it.updated_at;
  const rows = items.filter(it => open.has(key(it)) || q.every(w => it.label.toLowerCase().includes(w)));
  const node = it => open.get(key(it)) || row(it);
  $('list').replaceChildren(...(rows.length ? rows.map(it => { const n = node(it); n.dataset.key = key(it); return n; }) : [el('p', { class: 'help pad' }, items.length ? '没有这个名称的。' : '保险箱是空的。')]));
}
function row(it) {
  const body = el('div', { class: 'vbody', hidden: true });
  /* 两分钟不动自动收起。每一条只留一个计时：手动收起时清掉，在框里打字重新计（0.3.9；
     以前收起再展开，上一次的计时还在，会把刚展开的提前收掉，正在改的内容也一起没了） */
  let timer = 0;
  const fold = () => { clearTimeout(timer); body.hidden = true; body.replaceChildren(); };
  const arm = () => { clearTimeout(timer); timer = setTimeout(fold, 120000); };
  const open = async () => {
    if (!body.hidden) return fold();
    if (!keys) { msg('先解锁才能查看。', 'warn'); $('pw').focus(); return; }
    await run(async () => {
      const text = await Vault.decrypt(keys, await api('GET', '/items/' + it.id));
      await saveKeys();                                       // 用了一次，重新计时
      const ta = el('textarea', { class: 'input mono', rows: Math.min(10, text.split('\n').length + 1), spellcheck: 'false' });
      ta.value = text;
      ta.addEventListener('input', arm);
      body.replaceChildren(ta, el('div', { class: 'row' },
        el('button', { class: 'btn sm', type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(ta.value); msg('已复制。用完记得清掉剪贴板。', 'ok'); } catch (e) { ta.select(); msg('浏览器没让复制。内容已经选中，按 Ctrl+C（Mac 上是 ⌘C）。', 'warn'); } } }, '复制'),
        el('button', { class: 'btn sm', type: 'button', onclick: () => run(async () => { await api('POST', '/items/' + it.id, await Vault.encrypt(keys, it.id, ta.value)); msg('已保存。', 'ok'); }) }, '保存修改'),
        el('button', { class: 'btn sm ghost', type: 'button', onclick: () => run(async () => { const l = prompt('新的名称（明文）', it.label); if (l && l.trim()) { await api('POST', '/items/' + it.id, { label: l.trim() }); await load(); } }) }, '改名称'),
        el('span', { class: 'spacer' }),
        el('button', { class: 'btn sm ghost danger', type: 'button', onclick: () => run(async () => { if (confirm(`删除“${it.label}”？不能恢复。`)) { await api('DELETE', '/items/' + it.id); await load(); } }) }, '删除')));
      body.hidden = false;
      arm();
    });
  };
  return el('div', { class: 'vitem' }, el('button', { class: 'vhead', type: 'button', onclick: open }, KB.icon('right'), el('b', {}, it.label),
    el('small', {}, new Date(it.updated_at * 1000).toLocaleDateString() + (it.wrap === 'seal' ? ' · 未解锁时存入' : ''))), body);
}
async function load() { items = (await api('GET', '/items')).items; draw(); }

async function init() {
  cfg = await KB.config();
  if (!cfg.url || !cfg.token) {                          // 和弹窗一样给一个“去设置”（0.3.10）
    msg('还没有设置中心机地址和令牌。', 'warn');
    $('msg').append(' ', el('button', { class: 'btn sm', type: 'button', onclick: () => chrome.runtime.openOptionsPage() }, '去设置'));
    return;
  }
  st = await api('GET', '?keys=1');
  const saved = (await chrome.storage.session.get('vault')).vault;
  if (saved && saved.until > Date.now() && saved.url === cfg.url) keys = Vault.importKeys(saved.keys);
  pinned = ((await chrome.storage.local.get('vaultPins')).vaultPins || {})[cfg.url] || '';
  if (keys && !pinned) await trust(keys);
  if (st.exists) await load();
  show();
  setInterval(async () => { const s = (await chrome.storage.session.get('vault')).vault; if (keys && (!s || s.until < Date.now())) lock(); }, 30000);
}

$('create').addEventListener('submit', e => { e.preventDefault(); run(async () => {
  const v = await Vault.create(twice('newpw', 'newpw2'));
  await api('POST', '/init', v.record);
  keys = v.keys; await trust(keys); await saveKeys(); st = await api('GET', '?keys=1'); $('newpw').value = $('newpw2').value = '';
  show(); showCode(v.recovery);
}, e.submitter); });
$('unlock').addEventListener('submit', e => { e.preventDefault(); run(async () => {
  const k = await Vault.unlock(st.record, $('pw').value);
  $('pw').value = ''; keys = k; const stale = await trust(k); await saveKeys(); show();
  if (stale) msg(stale, 'warn');
}, e.submitter); });
$('forgot').addEventListener('click', e => { e.preventDefault(); $('unlock').hidden = true; $('recover').hidden = false; $('code').focus(); });
$('recoverCancel').addEventListener('click', show);
$('recover').addEventListener('submit', e => { e.preventDefault(); run(async () => {
  const pw = twice('rpw', 'rpw2');
  const k = await Vault.unlockRecovery(st.record, $('code').value);
  const rc = await Vault.newRecovery(k);
  await api('POST', '/rekey', { ...await Vault.rewrap(k, pw), rc_kdf: rc.rc_kdf, wrapped_ak_rc: rc.wrapped_ak_rc });
  keys = k; const stale = await trust(k); await saveKeys(); st = await api('GET', '?keys=1'); $('code').value = $('rpw').value = $('rpw2').value = '';
  show(); showCode(rc.recovery); msg('主密码已重设，旧的恢复码作废。' + (stale ? stale : ''), stale ? 'warn' : 'ok');
}, e.submitter); });
$('codeDone').addEventListener('click', () => { shownCode = ''; $('codeText').replaceChildren(); show(); });
$('codeCopy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(shownCode); $('codeState').textContent = '已复制。存好之后记得清掉剪贴板。'; }
  catch (e) { $('codeState').textContent = '复制不了，请手抄。'; }
});
$('lock').addEventListener('click', lock);
$('q').addEventListener('input', draw);
$('add').addEventListener('submit', e => { e.preventDefault(); run(async () => {
  const label = $('label').value.trim(), text = $('text').value.replace(/\s+$/, '');
  if (!label || !text) throw new Error('名称和内容都要写');
  const id = Vault.newId();
  // 解锁了就用账户密钥包（服务器伪造不了）；没解锁用公钥，先和这台设备记下的比
  if (swapped()) throw new Error('中心机给的公钥和这台设备记下的不一样，可能被人换过。先解锁再存：解锁后用你自己的密钥加密。');
  if (!keys && !pinned) await pin(st.pubkey);
  await api('POST', '/items', { ...(keys ? await Vault.encrypt(keys, id, text) : await Vault.seal(st.pubkey, id, text)), label });
  $('label').value = $('text').value = ''; await load(); msg('已加密保存。', 'ok');
}, e.submitter); });
$('passwd').addEventListener('submit', e => { e.preventDefault(); run(async () => {
  await api('POST', '/rekey', await Vault.rewrap(keys, twice('npw', 'npw2')));
  st = await api('GET', '?keys=1'); $('npw').value = $('npw2').value = ''; msg('主密码已修改。', 'ok');
}, e.submitter); });
$('newCode').addEventListener('click', e => run(async () => {
  const rc = await Vault.newRecovery(keys);
  await api('POST', '/rekey', { auth: rc.auth, rc_kdf: rc.rc_kdf, wrapped_ak_rc: rc.wrapped_ak_rc });
  st = await api('GET', '?keys=1'); showCode(rc.recovery);
}, e.target));
KB.decorate();
init().catch(e => msg(e.message, 'bad'));
