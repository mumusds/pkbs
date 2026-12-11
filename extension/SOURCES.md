# 扩展里不是手写的文件 / Third-party and generated files

## sodium.js（第三方库，没有改动 / third-party, unmodified）

| | |
|---|---|
| 是什么 / What | libsodium.js 0.8.4（sumo 版：带 Argon2id）。ISC License，Copyright (c) 2015-2025 Ahmad Ben Mrad, Frank Denis, Ryan Lester |
| 上游 / Upstream | https://github.com/jedisct1/libsodium.js |
| npm 的包 / npm packages | `libsodium-sumo@0.8.4`、`libsodium-wrappers-sumo@0.8.4` |
| 包里的文件 / Files in the packages | `dist/modules-sumo/libsodium-sumo.js`、`dist/modules-sumo/libsodium-wrappers.js` |
| 用在哪 / Used for | 保险箱：Argon2id（由主密码算出密钥）、X25519 封闭盒、XChaCha20-Poly1305。标准版不带 Argon2id，所以用 sumo 版 |

`extension/sodium.js` 是这样拼成的：两行说明（一个 `/* … */` 注释）、`libsodium-sumo.js` 原样、一个空行、`libsodium-wrappers.js` 原样、一个空行。没有改动、没有重新压缩。

`extension/sodium.js` = a 2-line header comment + `libsodium-sumo.js` verbatim + one blank line + `libsodium-wrappers.js` verbatim + one blank line. Nothing is modified or re-minified.

SHA-256：

```
29d85051df93784b7ed438973c15574bacf0b9db8e20282057b71f5f8ab98314  extension/sodium.js
a3d0b7eb2c24ba6b5401d88717e65bc6a92786d211bc8b91ed746d24226180f3  libsodium-sumo.js
4e2c5442899321d7d9aea69bef71a3c24a6eab5911b74a5c1ad8bc8c733b0a15  libsodium-wrappers.js
```

自己核对 / To verify:

```
npm pack libsodium-sumo@0.8.4 libsodium-wrappers-sumo@0.8.4
tar xzf libsodium-sumo-0.8.4.tgz && sha256sum package/dist/modules-sumo/libsodium-sumo.js && rm -r package
tar xzf libsodium-wrappers-sumo-0.8.4.tgz && sha256sum package/dist/modules-sumo/libsodium-wrappers.js
```

仓库里的测试（`tests/test_t58.py` 的 `SodiumTest`、`tests/test_t71.py`）每次都核对：把说明去掉、从空行处切开，两段的哈希等于上面两个上游的值；整份文件的哈希等于上面第一个值。测试不联网。

## 副本和生成的部分 / Copies and generated sections

| 文件 / File | 来自 / Source |
|---|---|
| `sodium.js`、`vault.js` | `kb/web/` 下的同名文件（网页和扩展用同一份加密代码） |
| `tokens.css`、`ui.css` | `design/tokens.css`、`design/ext.css` |
| `lib.js` 里 `KB_CODE_RULES_BEGIN` 和 `KB_CODE_RULES_END` 之间的一段 | 由 `kb/codeblocks.py` 生成（代码块的站点规则，和服务端同一份） |
| `manifest.json` | `manifest.base.json` + `manifest.chromium.json`；Firefox 的包用 `manifest.firefox.json` |

这些由 `python3 scripts/sync_templates.py` 和 `python3 scripts/build_extension.py` 同步和生成。其余文件都是手写的，没有压缩或混淆。

All other files are hand-written, not minified, not obfuscated. There is no bundler.
