/* 保险箱的加解密。网页、浏览器扩展共用这一个文件（扩展里的是副本，scripts/sync_templates.py 负责同步）；
   命令行用 kb/vault.py 里同一套格式的 Python 实现。

   明文和主密码只在这段代码所在的设备上出现，服务器只存密文：
     主密码 --Argon2id--> KEK --AES-256-GCM--> 账户密钥 AK（随机 32 字节）
     恢复码 --Argon2id--> RK  --AES-256-GCM--> 同一把 AK（忘了主密码时用）
     AK --AES-256-GCM--> X25519 私钥；公钥明文存服务器
     每条内容一把随机数据密钥 DEK，AES-256-GCM 加密内容；
     DEK 的包法有两种：已解锁的设备用 AK 包（wrap = "ak"）；没解锁的入口用公钥做封闭盒（wrap = "seal"）。
   所有 AES-GCM 的结果都是 base64(12 字节随机数 + 密文 + 标签)，附加数据里带上用途和条目 ID，密文不能挪到别的条目上。 */
'use strict';
(function (root) {
  const te = new TextEncoder(), td = new TextDecoder();
  const V = 'kb-vault:v1:';
  const KDF = { alg: 'argon2id13', ops: 3, mem: 64 * 1024 * 1024 };
  const B32 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const subtle = () => {
    if (!root.crypto || !root.crypto.subtle) throw new Error('这个页面不是通过 HTTPS 或 localhost 打开的，浏览器不提供加密功能，保险箱不能用');
    return root.crypto.subtle;
  };
  const rand = n => root.crypto.getRandomValues(new Uint8Array(n));
  const b64 = bytes => { let s = ''; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000)); return btoa(s); };
  const unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const hex = bytes => [...bytes].map(b => b.toString(16).padStart(2, '0')).join('');
  async function sodium() {
    if (!root.sodium) throw new Error('加密库没有加载');
    await root.sodium.ready;
    return root.sodium;
  }
  async function gcm(keyBytes, usage) { return subtle().importKey('raw', keyBytes, 'AES-GCM', false, [usage]); }
  async function enc(keyBytes, plain, aad) {
    const nonce = rand(12);
    const ct = new Uint8Array(await subtle().encrypt({ name: 'AES-GCM', iv: nonce, additionalData: te.encode(V + aad) }, await gcm(keyBytes, 'encrypt'), plain));
    const out = new Uint8Array(12 + ct.length); out.set(nonce); out.set(ct, 12);
    return b64(out);
  }
  async function dec(keyBytes, blob, aad) {
    const raw = unb64(blob);
    return new Uint8Array(await subtle().decrypt({ name: 'AES-GCM', iv: raw.subarray(0, 12), additionalData: te.encode(V + aad) }, await gcm(keyBytes, 'decrypt'), raw.subarray(12)));
  }
  async function kdf(secret, k) {
    if (k.alg !== 'argon2id13') throw new Error('不认识的密钥派生算法：' + k.alg);
    const s = await sodium();
    return s.crypto_pwhash(32, te.encode(secret.normalize('NFKC')), unb64(k.salt), k.ops, k.mem, s.crypto_pwhash_ALG_ARGON2ID13);
  }
  const newKdf = () => ({ ...KDF, salt: b64(rand(16)) });
  const cleanCode = code => code.toUpperCase().replace(/[^A-Z2-7]/g, '');
  function newCode() {
    const raw = rand(20); let bits = '', out = '';
    for (const b of raw) bits += b.toString(2).padStart(8, '0');
    for (let i = 0; i < bits.length; i += 5) out += B32[parseInt(bits.slice(i, i + 5), 2)];
    return out.match(/.{4}/g).join('-');
  }
  async function wrapRecovery(ak) {
    const recovery = newCode(), rc_kdf = newKdf();
    return { recovery, rc_kdf, wrapped_ak_rc: await enc(await kdf(cleanCode(recovery), rc_kdf), ak, 'ak:rc') };
  }
  /* 证明“我解得开这个保险箱”：由账户密钥算出来的一个值，服务器只存它的哈希。换主密码时要出示，
     这样光有令牌、没有主密码的人换不掉你的密钥。 */
  async function authToken(ak) {
    const a = te.encode(V + 'auth:'), buf = new Uint8Array(a.length + ak.length); buf.set(a); buf.set(ak, a.length);
    return b64(new Uint8Array(await subtle().digest('SHA-256', buf)));
  }
  function checkPassword(pw) {
    if (typeof pw !== 'string' || pw.length < 8) throw new Error('主密码至少 8 位。它保护全部内容，建议用一句话或四个以上不相关的词');
  }

  const Vault = {
    newId: () => hex(rand(5)),
    /* 新建保险箱。返回要交给服务器的记录、只显示一次的恢复码、以及已解锁的密钥。 */
    async create(password) {
      checkPassword(password);
      const s = await sodium();
      const ak = rand(32), pair = s.crypto_box_keypair(), k = newKdf();
      const rc = await wrapRecovery(ak);
      const record = { v: 1, auth: await authToken(ak), kdf: k, wrapped_ak: await enc(await kdf(password, k), ak, 'ak:pw'), rc_kdf: rc.rc_kdf, wrapped_ak_rc: rc.wrapped_ak_rc,
        pubkey: b64(pair.publicKey), wrapped_sk: await enc(ak, pair.privateKey, 'sk') };
      return { record, recovery: rc.recovery, keys: { ak, sk: pair.privateKey, pk: pair.publicKey } };
    },
    async _open(record, ak) {
      const s = await sodium();
      const sk = await dec(ak, record.wrapped_sk, 'sk');
      const pk = s.crypto_scalarmult_base(sk);
      // 公钥以私钥算出来的为准：服务器上那份明文公钥如果被换过，这里能发现
      return { ak, sk, pk, pubkeyChanged: b64(pk) !== record.pubkey };
    },
    async unlock(record, password) {
      let ak;
      try { ak = await dec(await kdf(password, record.kdf), record.wrapped_ak, 'ak:pw'); } catch (e) { if (e.name === 'OperationError') throw new Error('主密码不对'); throw e; }
      return Vault._open(record, ak);
    },
    async unlockRecovery(record, code) {
      let ak;
      try { ak = await dec(await kdf(cleanCode(code), record.rc_kdf), record.wrapped_ak_rc, 'ak:rc'); } catch (e) { if (e.name === 'OperationError') throw new Error('恢复码不对'); throw e; }
      return Vault._open(record, ak);
    },
    /* 换主密码：只重新包一次账户密钥，内容不用重新加密 */
    async rewrap(keys, password) {
      checkPassword(password);
      const k = newKdf();
      return { auth: await authToken(keys.ak), kdf: k, wrapped_ak: await enc(await kdf(password, k), keys.ak, 'ak:pw') };
    },
    async newRecovery(keys) { return { auth: await authToken(keys.ak), ...await wrapRecovery(keys.ak) }; },
    /* 没解锁也能存：用公钥把数据密钥封起来 */
    async seal(pubkey, id, text) {
      const s = await sodium(), dek = rand(32);
      return { id, wrap: 'seal', wrapped_dek: b64(s.crypto_box_seal(dek, unb64(pubkey))), ct: await enc(dek, te.encode(text), 'item:' + id) };
    },
    async encrypt(keys, id, text) {
      const dek = rand(32);
      return { id, wrap: 'ak', wrapped_dek: await enc(keys.ak, dek, 'dek:' + id), ct: await enc(dek, te.encode(text), 'item:' + id) };
    },
    async decrypt(keys, item) {
      try {
        let dek;
        if (item.wrap === 'ak') dek = await dec(keys.ak, item.wrapped_dek, 'dek:' + item.id);
        else { const s = await sodium(); dek = s.crypto_box_seal_open(unb64(item.wrapped_dek), keys.pk, keys.sk); }
        return td.decode(await dec(dek, item.ct, 'item:' + item.id));
      } catch (e) { throw new Error('这条内容解不开：密文被改过，或者不是用这个保险箱的密钥加密的'); }
    },
    async fingerprint(pubkey) { return hex(new Uint8Array(await subtle().digest('SHA-256', unb64(pubkey))).subarray(0, 6)).match(/.{4}/g).join(' '); },
    exportKeys: keys => ({ ak: b64(keys.ak), sk: b64(keys.sk), pk: b64(keys.pk) }),
    importKeys: o => ({ ak: unb64(o.ak), sk: unb64(o.sk), pk: unb64(o.pk) }),
  };
  root.Vault = Vault;
})(typeof self !== 'undefined' ? self : globalThis);
