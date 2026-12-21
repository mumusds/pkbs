# Notes to reviewer

（这一份整段贴进提交表单的“Notes to Reviewer”。英文在前；后面的中文是给维护者自己看的对照，不用贴。）

## What this add-on is

A companion for **pkbs**, an open-source, self-hosted personal knowledge base (https://github.com/mumusds/pkbs). The add-on sends the page the user chooses to save to the user's own `kb serve` instance. It sends data to no other host; while saving, it may re-request the current page's own content (the page, a chosen image, the favicon) from the site being saved. There is no hosted service and no test account: the server runs on the user's machine. The steps below start a throwaway one in about five minutes.

The interface is in Simplified Chinese. The labels you need are quoted below with a translation.

## Start a test server (Python 3.11+; no Node.js, no database)

```
python3 -m venv kbtest
. kbtest/bin/activate
pip install "pkbs[vault]"
kb init kbtest-lib --no-qmd
cd kbtest-lib
kb token add reviewer --scope write
kb serve
```

`kb token add` prints a token once; copy it. `kb serve` listens on `http://127.0.0.1:8765` and keeps running in the terminal. Everything lives in the `kbtest` and `kbtest-lib` directories; delete them afterwards.

## Connect the add-on

1. The settings page opens after installation. In "中心机地址" (server address) enter `http://127.0.0.1:8765`; in "访问令牌" (access token) paste the token.
2. Untick "生成简介和标签" (generate summary and tags) — it needs a language model, which the test server does not have.
3. Click "保存并测试" (save and test). Firefox asks for permission for `http://127.0.0.1:8765/*` only; allow it. The page reports "已连接，设备名 reviewer，权限：读写" (connected, device name reviewer, scope: read-write).

## What works without a language model

- **Bookmark a link**: open any web page, click the toolbar button, switch the top selector to "网址" (link), click the save button. Result: "网址已收藏" (bookmarked). Open `http://127.0.0.1:8765/` and sign in with the same token to see it.
- **Context menu**: right-click a link → "只收藏此链接的网址" (bookmark this link). The toolbar badge shows a green ✓.
- **Vault** (end-to-end encryption): click the lock icon in the popup. Choose a master password, click "建立" (create), note the recovery code, then add an item and click "加密并保存" (encrypt and save). Lock and unlock again to read it back. The server only ever receives ciphertext.

## What needs a language model on the server

Saving the full text of a page ("文章" mode, the default in the popup) is processed on the server by an OpenAI-compatible model that the user configures there. On the test server above no model key is configured, so the server refuses to process the page and the add-on shows the server's reason: "没有外部模型的密钥…内容没有发给任何接口", meaning: no key for the external model; the content was not sent anywhere. Nothing is sent to any third party in this case. This is expected and is a server-side message; the add-on itself has done its part once the request is accepted.

## Data and permissions

- `activeTab` + `scripting`: read the current page when the user clicks the button, a shortcut or a context-menu entry. Nothing is read in the background; there are no content scripts declared in the manifest.
- `storage`: server address, token, settings.
- `contextMenus`: the six save entries.
- `optional_host_permissions` (`http://*/*`, `https://*/*`): the server address is chosen by the user, so it cannot be listed in advance. At runtime the add-on requests only the origin the user typed.
- `data_collection_permissions`: `websiteContent`, `browsingActivity` (URL and title of saved pages), `authenticationInfo` (vault items, ciphertext only). All are sent only to the user's own server.

## Source code

- All files are hand-written and unminified, except `sodium.js`.
- `sodium.js` is libsodium.js 0.8.4 (npm `libsodium-sumo@0.8.4` + `libsodium-wrappers-sumo@0.8.4`, files `dist/modules-sumo/libsodium-sumo.js` and `dist/modules-sumo/libsodium-wrappers.js`), concatenated verbatim under a 2-line header comment. Hashes and a way to verify them are in `extension/SOURCES.md` in the source archive.
- The source archive `kb-extension-source-<version>.zip` contains `BUILD.md`: two commands, Python 3.11+ only, no network, producing a byte-identical package.

## Known linter output

- One warning: `data_collection_permissions` is only supported on Firefox for Android from version 142. The add-on does not declare Android support (`gecko_android` is absent).
- No errors and no other warnings (`web-ext lint` 10.x).

---

## 中文对照（不用贴）

- 这是连自己搭的服务用的扩展，没有公共的服务和测试账号；上面七条命令在五分钟里起一个测试用的中心机。**这七条命令在一个全新的虚拟环境里实际走过**（那一次是从本地源码装的；现在第三条改成按包名从 PyPI 装，这一条单独验过一次（T93），七条没有按新写法整套重走），令牌、收藏网址、保险箱的接口都通。
- 不配模型时：收藏网址（关掉“生成简介和标签”）、右键收藏链接、保险箱都能用。存整页（“文章”）要服务器上配了模型，没配时服务器直接说“没有外部模型的密钥”、不向任何接口发东西（T73）——这是预期的，写明了。
- 权限和数据声明各是干什么的；`sodium.js` 的来源；源码包和 `BUILD.md`；已知的警告。
- 安装那一行是按包名从 PyPI 装（T95 改的；2026-12-15 提交 0.3.12 时贴的还是从 GitHub 装的那一行；2026-12-21 传 0.3.13 时贴的已经是这份新的）。传新版本时开头加的那一句在 `docs/15-OWNER-TODO.md` 5.10。
