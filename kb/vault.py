"""保险箱：端到端加密的一小段文字（密码、密钥、证件号）。服务器只存密文和你写的明文名称。

这个文件有两部分：
  - 上半部分是服务器端：只做存取和校验格式，不接触密钥，也不需要任何加密库；
  - 下半部分是命令行用的加解密，格式和 kb/web/vault.js 完全一样，需要 PyNaCl（pip install "pkbs[vault]"，或只装这一个库：pip install pynacl）。

    主密码 --Argon2id--> KEK --AES-256-GCM--> 账户密钥 AK
    恢复码 --Argon2id--> RK  --AES-256-GCM--> 同一把 AK
    AK --AES-256-GCM--> X25519 私钥；公钥明文
    每条内容一把随机 DEK；DEK 用 AK 包（wrap = "ak"）或用公钥做封闭盒（wrap = "seal"，没解锁的入口用）
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import sys
import unicodedata
from typing import Any

from .search import KBError
from .store import Store

V = "kb-vault:v1:"
MAX_CT = 400_000                      # 一条密文（base64 之后）最多这么长，约 290 KB 明文
ID_RE = re.compile(r"[0-9a-f]{10}")


# ================= 服务器端：只存密文 =================
def _b64(v: Any, name: str, min_len: int, max_len: int) -> str:
    try:
        raw = base64.b64decode(v, validate=True) if isinstance(v, str) else None
    except (binascii.Error, ValueError):
        raw = None
    if raw is None or not (min_len <= len(raw) <= max_len):
        raise KBError(f"{name} 的格式不对")
    return v


def _kdf(v: Any, name: str) -> dict[str, Any]:
    if not isinstance(v, dict) or v.get("alg") != "argon2id13" or not isinstance(v.get("ops"), int) or not isinstance(v.get("mem"), int) \
            or not (1 <= v["ops"] <= 20) or not (8 << 20 <= v["mem"] <= 1 << 30):
        raise KBError(f"{name} 的格式不对")
    return {"alg": "argon2id13", "ops": v["ops"], "mem": v["mem"], "salt": _b64(v.get("salt"), name, 16, 16)}


def _record(b: dict[str, Any]) -> dict[str, Any]:
    if b.get("v") != 1:
        raise KBError("不认识的保险箱版本")
    return {"v": 1, "auth_hash": hashlib.sha256(_b64(b.get("auth"), "auth", 32, 32).encode()).hexdigest(), "kdf": _kdf(b.get("kdf"), "kdf"), "wrapped_ak": _b64(b.get("wrapped_ak"), "wrapped_ak", 60, 60),
            "rc_kdf": _kdf(b.get("rc_kdf"), "rc_kdf"), "wrapped_ak_rc": _b64(b.get("wrapped_ak_rc"), "wrapped_ak_rc", 60, 60),
            "pubkey": _b64(b.get("pubkey"), "pubkey", 32, 32), "wrapped_sk": _b64(b.get("wrapped_sk"), "wrapped_sk", 60, 60)}


def check_stored_record(raw: Any) -> list[str]:
    """状态库里存着的密钥记录形状对不对（备份验证用，不解密）。返回问题列表，空表就是没问题。"""
    try:
        rec = json.loads(raw)
    except (ValueError, TypeError):
        rec = None
    if not isinstance(rec, dict):
        return ["不是合法的 JSON"]
    bad = []
    if rec.get("v") != 1:
        bad.append("不认识的版本")
    if not isinstance(rec.get("auth_hash"), str) or not re.fullmatch(r"[0-9a-f]{64}", rec["auth_hash"]):
        bad.append("auth_hash 缺失或格式不对")
    for name, check in (("kdf", _kdf), ("rc_kdf", _kdf), ("wrapped_ak", lambda v, n: _b64(v, n, 60, 60)), ("wrapped_ak_rc", lambda v, n: _b64(v, n, 60, 60)),
                        ("pubkey", lambda v, n: _b64(v, n, 32, 32)), ("wrapped_sk", lambda v, n: _b64(v, n, 60, 60))):
        if name not in rec:
            bad.append(f"缺少 {name}")
            continue
        try:
            check(rec[name], name)
        except KBError as e:
            bad.append(str(e))
    return bad


def check_stored_item(vid: Any, wrap: Any, wrapped_dek: Any, ct: Any) -> str:
    """一条保险箱内容的形状。没问题返回空串。长度见 docs/08-SECURITY.md 7.3。"""
    if not isinstance(vid, str) or not ID_RE.fullmatch(vid):
        return "ID 的格式不对"
    if wrap not in ("ak", "seal"):
        return "wrap 不是 ak 或 seal"
    n = 60 if wrap == "ak" else 80
    try:
        _b64(wrapped_dek, "wrapped_dek", n, n)
        _b64(ct, "ct", 28, MAX_CT)
    except KBError as e:
        return str(e)
    return ""


def record(store: Store) -> dict[str, Any] | None:
    row = store.vault_keys()
    return json.loads(row["record"]) if row else None


def _public(rec: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in rec.items() if k != "auth_hash"}


def status(store: Store, cfg: Any, full: bool = False) -> dict[str, Any]:
    """保险箱的公开信息。full 时带上被主密码和恢复码包着的密钥（解锁要用；没有主密码拿到也解不开）。"""
    rec, row = record(store), store.vault_keys()
    out: dict[str, Any] = {"exists": bool(rec), "count": store.vault_count(), "web_unlock": bool(cfg["vault"].get("web_unlock"))}
    if rec:
        out.update(pubkey=rec["pubkey"], created_at=row["created_at"], updated_at=row["updated_at"])
        if full:
            out["record"] = _public(rec)
    return out


def init(store: Store, body: dict[str, Any]) -> dict[str, Any]:
    if record(store):
        raise KBError("保险箱已经建好了。要换主密码用“修改主密码”，不能重新初始化", 409)
    store.vault_keys_set(json.dumps(_record(body)))
    return {"message": "保险箱已建好"}


def rekey(store: Store, body: dict[str, Any]) -> dict[str, Any]:
    """换主密码或恢复码：只替换包着账户密钥的那两段，公钥和私钥不变。原来的记录留一份，换错了能找回。"""
    rec = record(store)
    if not rec:
        raise KBError("还没有保险箱", 404)
    # 要证明自己解得开（由账户密钥算出的值）：光有令牌、没有主密码或恢复码的人换不掉密钥
    if not hmac.compare_digest(hashlib.sha256(str(body.get("auth") or "").encode()).hexdigest(), rec["auth_hash"]):
        raise KBError("没有通过验证：换主密码或恢复码之前要先用现在的主密码或恢复码解锁", 403)
    new = dict(rec)
    if body.get("wrapped_ak") is not None:
        new.update(kdf=_kdf(body.get("kdf"), "kdf"), wrapped_ak=_b64(body["wrapped_ak"], "wrapped_ak", 60, 60))
    if body.get("wrapped_ak_rc") is not None:
        new.update(rc_kdf=_kdf(body.get("rc_kdf"), "rc_kdf"), wrapped_ak_rc=_b64(body["wrapped_ak_rc"], "wrapped_ak_rc", 60, 60))
    if new == rec:
        raise KBError("没有要修改的内容")
    store.vault_keys_set(json.dumps(new))
    return {"message": "已更新"}


def _view(r: Any, full: bool = False) -> dict[str, Any]:
    out = {"id": r["id"], "label": r["label"], "wrap": r["wrap"], "created_at": r["created_at"], "updated_at": r["updated_at"]}
    if full:
        out.update(wrapped_dek=r["wrapped_dek"], ct=r["ct"])
    return out


def items(store: Store, q: str = "") -> list[dict[str, Any]]:
    """按名称找。只有名称是明文，内容服务器看不到，所以搜不到内容里的字。"""
    words = q.lower().split()
    rows = [r for r in store.vault_items() if all(w in r["label"].lower() for w in words)]
    return [_view(r) for r in rows]


def get(store: Store, vid: str) -> dict[str, Any]:
    r = store.vault_item(vid)
    if not r:
        raise KBError("保险箱里没有这一条", 404)
    return _view(r, True)


def _label(v: Any) -> str:
    label = re.sub(r"\s+", " ", str(v or "")).strip()
    if not label:
        raise KBError("要写一个名称，以后靠它找这一条（名称是明文，别把密码本身写进去）")
    return label[:200]


def put(store: Store, body: dict[str, Any], vid: str = "") -> dict[str, Any]:
    """新建（不带 vid）或修改一条。修改时可以只改名称，也可以连密文一起换。"""
    if not record(store):
        raise KBError("还没有保险箱：先在浏览器扩展或命令行（kb vault init）里设一个主密码", 409)
    old = store.vault_item(vid) if vid else None
    if vid and not old:
        raise KBError("保险箱里没有这一条", 404)
    f: dict[str, Any] = {}
    if not old or body.get("label") is not None:
        f["label"] = _label(body.get("label"))
    if not old or body.get("ct") is not None:
        if body.get("wrap") not in ("ak", "seal"):
            raise KBError("wrap 的格式不对")
        n = 60 if body["wrap"] == "ak" else 80                   # AES-GCM：12+32+16；封闭盒：32+32+16
        ct = body.get("ct")
        if not isinstance(ct, str) or len(ct) > MAX_CT:
            raise KBError("内容太长，保险箱一条最多约 290 KB")
        f.update(wrap=body["wrap"], wrapped_dek=_b64(body.get("wrapped_dek"), "wrapped_dek", n, n), ct=_b64(ct, "ct", 28, MAX_CT))
    if old:
        if not f:
            raise KBError("没有要修改的内容")
        store.vault_item_update(old["id"], **f)
        return {**_view(store.vault_item(old["id"])), "message": "已保存"}
    new_id = str(body.get("id") or "")
    if not ID_RE.fullmatch(new_id):
        raise KBError("id 的格式不对")
    if store.vault_item(new_id):
        raise KBError("这个 id 已经用过了", 409)
    store.vault_item_add(new_id, **f)
    return {**_view(store.vault_item(new_id)), "message": "已加密存入保险箱"}


def delete(store: Store, vid: str) -> dict[str, Any]:
    if not store.vault_item(vid):
        raise KBError("保险箱里没有这一条", 404)
    store.vault_item_delete(vid)
    return {"id": vid, "deleted": True, "message": "已删除"}


# ================= 命令行用的加解密（格式同 kb/web/vault.js）=================
KDF = {"alg": "argon2id13", "ops": 3, "mem": 64 * 1024 * 1024}
_e = lambda b: base64.b64encode(b).decode()
_d = lambda s: base64.b64decode(s)


def _nacl() -> Any:
    try:
        import nacl.bindings
        import nacl.public
        import nacl.pwhash
        return nacl
    except ImportError:
        raise KBError(f'命令行里解锁保险箱需要 PyNaCl：{sys.executable or "python3"} -m pip install "pkbs[vault]"（或只装这一个库：pip install pynacl）') from None


def _gcm(key: bytes, nonce: bytes, data: bytes, aad: bytes, encrypt: bool) -> bytes:
    try:                                             # 装了 cryptography 就用它；否则用 libsodium 自带的（要求 CPU 支持 AES 指令）
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        a = AESGCM(key)
        return a.encrypt(nonce, data, aad) if encrypt else a.decrypt(nonce, data, aad)
    except ImportError:
        b = _nacl().bindings
        return (b.crypto_aead_aes256gcm_encrypt if encrypt else b.crypto_aead_aes256gcm_decrypt)(data, aad, nonce, key)


def _enc(key: bytes, plain: bytes, aad: str) -> str:
    nonce = os.urandom(12)
    return _e(nonce + _gcm(key, nonce, plain, (V + aad).encode(), True))


def _dec(key: bytes, blob: str, aad: str) -> bytes:
    raw = _d(blob)
    return _gcm(key, raw[:12], raw[12:], (V + aad).encode(), False)


def _derive(secret: str, k: dict[str, Any]) -> bytes:
    return _nacl().pwhash.argon2id.kdf(32, unicodedata.normalize("NFKC", secret).encode(), _d(k["salt"]), opslimit=k["ops"], memlimit=k["mem"])


def _new_kdf() -> dict[str, Any]:
    return {**KDF, "salt": _e(os.urandom(16))}


def _clean_code(code: str) -> str:
    return re.sub(r"[^A-Z2-7]", "", code.upper())


def _wrap_recovery(ak: bytes) -> dict[str, Any]:
    code = base64.b32encode(os.urandom(20)).decode()
    k = _new_kdf()
    return {"recovery": "-".join(code[i:i + 4] for i in range(0, 32, 4)), "rc_kdf": k, "wrapped_ak_rc": _enc(_derive(code, k), ak, "ak:rc")}


def auth_token(ak: bytes) -> str:
    return _e(hashlib.sha256((V + "auth:").encode() + ak).digest())


def check_password(pw: str) -> None:
    if len(pw) < 8:
        raise KBError("主密码至少 8 位。它保护全部内容，建议用一句话或四个以上不相关的词")


def create(password: str) -> tuple[dict[str, Any], str, dict[str, bytes]]:
    """新建：返回（交给服务器的记录, 恢复码, 已解锁的密钥）。"""
    check_password(password)
    nacl = _nacl()
    ak, sk, k = os.urandom(32), nacl.public.PrivateKey.generate(), _new_kdf()
    rc = _wrap_recovery(ak)
    rec = {"v": 1, "auth": auth_token(ak), "kdf": k, "wrapped_ak": _enc(_derive(password, k), ak, "ak:pw"), "rc_kdf": rc["rc_kdf"], "wrapped_ak_rc": rc["wrapped_ak_rc"],
           "pubkey": _e(bytes(sk.public_key)), "wrapped_sk": _enc(ak, bytes(sk), "sk")}
    return rec, rc["recovery"], {"ak": ak, "sk": bytes(sk), "pk": bytes(sk.public_key)}


def _open(rec: dict[str, Any], ak: bytes) -> dict[str, Any]:
    sk = _dec(ak, rec["wrapped_sk"], "sk")
    pk = bytes(_nacl().public.PrivateKey(sk).public_key)
    return {"ak": ak, "sk": sk, "pk": pk, "pubkey_changed": _e(pk) != rec["pubkey"]}


def unlock(rec: dict[str, Any], password: str = "", recovery: str = "") -> dict[str, Any]:
    try:
        ak = _dec(_derive(_clean_code(recovery), rec["rc_kdf"]), rec["wrapped_ak_rc"], "ak:rc") if recovery \
            else _dec(_derive(password, rec["kdf"]), rec["wrapped_ak"], "ak:pw")
    except KBError:
        raise
    except Exception:
        raise KBError("恢复码不对" if recovery else "主密码不对") from None
    return _open(rec, ak)


def rewrap(keys: dict[str, Any], password: str) -> dict[str, Any]:
    check_password(password)
    k = _new_kdf()
    return {"auth": auth_token(keys["ak"]), "kdf": k, "wrapped_ak": _enc(_derive(password, k), keys["ak"], "ak:pw")}


def new_recovery(keys: dict[str, Any]) -> dict[str, Any]:
    return {"auth": auth_token(keys["ak"]), **_wrap_recovery(keys["ak"])}


def new_id() -> str:
    return os.urandom(5).hex()


def pubkey_of(keys: dict[str, Any]) -> str:
    """解锁后由私钥算出的公钥（Base64）。这把才可信：中心机给的 pubkey 可能被换过。"""
    return _e(keys["pk"])


def fingerprint(pubkey: str) -> str:
    """公钥指纹：SHA-256 的前 6 字节，十六进制四位一组。和网页、扩展的 Vault.fingerprint 一样，给人核对用。"""
    h = hashlib.sha256(_d(pubkey)).hexdigest()[:12]
    return " ".join(h[i:i + 4] for i in range(0, 12, 4))


def seal(pubkey: str, vid: str, text: str) -> dict[str, Any]:
    """没解锁也能存：只用公钥。"""
    nacl, dek = _nacl(), os.urandom(32)
    return {"id": vid, "wrap": "seal", "wrapped_dek": _e(nacl.public.SealedBox(nacl.public.PublicKey(_d(pubkey))).encrypt(dek)),
            "ct": _enc(dek, text.encode(), "item:" + vid)}


def encrypt(keys: dict[str, Any], vid: str, text: str) -> dict[str, Any]:
    dek = os.urandom(32)
    return {"id": vid, "wrap": "ak", "wrapped_dek": _enc(keys["ak"], dek, "dek:" + vid), "ct": _enc(dek, text.encode(), "item:" + vid)}


def decrypt(keys: dict[str, Any], item: dict[str, Any]) -> str:
    try:
        if item["wrap"] == "ak":
            dek = _dec(keys["ak"], item["wrapped_dek"], "dek:" + item["id"])
        else:
            nacl = _nacl()
            dek = nacl.public.SealedBox(nacl.public.PrivateKey(keys["sk"])).decrypt(_d(item["wrapped_dek"]))
        return _dec(dek, item["ct"], "item:" + item["id"]).decode()
    except KBError:
        raise
    except Exception:
        raise KBError("这条内容解不开：密文被改过，或者不是用这个保险箱的密钥加密的") from None
