/* 测试用：在 Node 里加载网页用的 sodium.js 和 vault.js，和 Python 实现互相解密。
   用法：node vault_node.js make <主密码> <内容>      → 输出 {record, recovery, sealed, wrapped}
        node vault_node.js open <主密码或恢复码> < {record, items, recovery?}   → 输出解出的明文数组
        node vault_node.js fp <公钥>                     → 输出公钥指纹（T60 拿来和 Python 的 vault.fingerprint 比） */
'use strict';
const fs = require('fs'), path = require('path'), vm = require('vm');
const web = path.join(__dirname, '..', 'kb', 'web');
const ctx = { crypto: globalThis.crypto, TextEncoder, TextDecoder, setTimeout, clearTimeout, WebAssembly, console, btoa, atob, Uint8Array, performance };
ctx.self = ctx; ctx.window = ctx;
vm.createContext(ctx);
for (const f of ['sodium.js', 'vault.js']) vm.runInContext(fs.readFileSync(path.join(web, f), 'utf8'), ctx, { filename: f });
const Vault = ctx.Vault;
(async () => {
  const [mode, secret, text] = process.argv.slice(2);
  if (mode === 'fp') {
    console.log(await Vault.fingerprint(secret));
  } else if (mode === 'make') {
    const v = await Vault.create(secret);
    const sealed = await Vault.seal(v.record.pubkey, Vault.newId(), text);
    const wrapped = await Vault.encrypt(v.keys, Vault.newId(), text);
    console.log(JSON.stringify({ record: v.record, recovery: v.recovery, sealed, wrapped }));
  } else {
    const inp = JSON.parse(fs.readFileSync(0, 'utf8'));
    const keys = inp.recovery ? await Vault.unlockRecovery(inp.record, secret) : await Vault.unlock(inp.record, secret);
    const out = [];
    for (const it of inp.items) out.push(await Vault.decrypt(keys, it));
    console.log(JSON.stringify({ texts: out, pubkeyChanged: keys.pubkeyChanged }));
  }
})().catch(e => { console.error(e.message); process.exit(1); });
