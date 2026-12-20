# 浏览器扩展规格

用途：浏览器扩展的完整规格。写的时候是“把 `extension/` 从 0.2.0 改到 0.3.0”的规格，现在都已实现，扩展是 0.3.13（0.3.5 到 0.3.13 的改动在第 14–22 节）；文中的“现状”指 0.2.0 时的样子，“目标”就是现在的样子。读者：扩展开发者和 AI 开发者。
本文描述的新功能属于 `docs/00-PLAN.md` 的 WP1（扩展端代码归一化）和 WP3。**0.4.0 发版时的状态：T4（第 3 节的代码归一化，请求带 `code_normalized: true`）已经实现，随 0.4.0 发的扩展是 0.2.1；T10（四种动作）、T11（调出输入框、`save-selection` 快捷键）、T12（Chromium 和 Firefox 两个包）在 0.5.0 里实现，随 0.5.0 发的扩展是 0.3.0；之后的改动在第 9–11 节，现在的扩展是 0.3.3。本文没有尚未实现的内容。Firefox 的包没有在真实的 Firefox 里试过；`web-ext lint` 在 T48 跑过，没有错误，两条警告（见 `docs/12-HANDOFF.md` 第 6 节）。**“现状”一节是已有的。界面样子以 `design/extension.html` 和 `design/SPEC.md` 为准；数据、接口、行为以 `docs/` 为准。

任务分工（`docs/10-WORKPACKAGES.md`）：

| 任务 | 内容 |
|---|---|
| T4 | 第 3 节：`KB.capture` 里的代码归一化，请求带 `code_normalized: true` |
| T10（已实现） | 第 2 节的四种动作；4.1 弹窗（“输入框”按钮除外）、4.2 右键菜单、4.3 取图、4.6 的“生成简介和标签”开关、4.7 保险箱页 |
| T11 | “调出输入框”：4.4 的两个命令 `save-selection` 和 `open-input`、4.5、弹窗头部的“输入框”按钮、4.6 的快捷键说明。这时清单还是单个 `manifest.json` |
| T12 | 第 5 节：清单拆分、构建脚本、两个包 |

## 1. 现状（扩展 0.2.0）

| 文件 | 作用 |
|---|---|
| `manifest.json` | MV3；权限 `activeTab` `scripting` `storage` `contextMenus`；`optional_host_permissions` 为全部 http/https（运行时只申请中心机那一个地址）；CSP 放开 `'wasm-unsafe-eval'`（保险箱用） |
| `lib.js` | `KB.config()`、`KB.api()`、`KB.capture()`（注入页面取渲染后的 HTML 和选区）、`KB.wrapSelection()` |
| `background.js` | 右键菜单三项：保存页面、保存选中内容、保存链接；结果显示在图标角标上 |
| `popup.html` `popup.js` | 保存当前页：备注、分类、标签、只存选中、只发网址、私密；轮询任务结果 |
| `options.html` `options.js` | 中心机地址和令牌；申请该地址的访问权限；连通测试 |
| `vault.html` `vaultpage.js` `vault.js` `sodium.js` | 保险箱页面（建立、解锁、查看、存入、换主密码、恢复） |
| `ui.css`、`icons/` | 样式和图标 |

已有行为要保持：令牌只存在 `chrome.storage.local`，只发给用户填的地址；发送前去掉脚本、样式、内嵌框架、事件属性；选中内容存成独立的“节选”。

> 2026-12-07 起扩展显示的名字是“pkbs 收藏”；样式不再自己写，用的是 `design/tokens.css` 和 `design/ext.css` 的副本（`extension/tokens.css`、`extension/ui.css`，由 `scripts/sync_templates.py` 同步）。本文其余地方出现的“kb 收藏”指的是同一个扩展。

## 2. 目标：四种动作 + 一个输入框

| 动作 | 触发 | 发给中心机的请求 | 结果 |
|---|---|---|---|
| 收藏文章 | 点图标后默认；快捷键 `Alt+Shift+K` 打开弹窗 | `POST /v1/add {url, title, html, code_normalized: true, note, category, tags, private, later, async: true}` | 提取正文和代码块，生成标题、摘要、标签 |
| 收藏为网址 | 弹窗顶部切到“网址”；页面或链接上的右键菜单“只收藏网址” | `POST /v1/add {bookmark: true, topic, links: [{url, title, note}], page: {description, excerpt, icon}, describe: true}` | 只存链接、标题、图标地址；生成简介和标签（默认带 `describe: true`，设置页可关）；不存正文 |
| 收藏图片 | 在图片上右键“保存图片到知识库” | 先在页面里取图片字节：`POST /v1/add {filename, content_b64, origin_url, origin_title, async: true}`；取不到时退回 `POST /v1/add {url: <图片地址>, origin_url, origin_title, async: true}`（两种形式都能带 `origin_*`） | 图片存档并识别文字；记录来源页面 |
| 收藏选中内容 | 选中文字后右键“保存选中的内容”；快捷键 `Alt+Shift+S` | `POST /v1/add {url, title, html: <节选>, selection: true, code_normalized: true, async: true}` | 存为片段，保留代码格式和来源链接 |
| 调出输入框 | 快捷键（Chromium 默认 `Ctrl+Shift+9`，全局；Firefox 默认 `Alt+Shift+L`，浏览器在前台时有效）；可在浏览器的快捷键设置里改 | 不发请求：打开一个小窗口加载中心机首页 | 就是网页首页那个输入框：搜索和全部斜杠命令 |

请求里的 `code_normalized`、`page`、`describe`、`origin_url`、`origin_title` 是 0.4 给 `/v1/add` 新增的字段，定义见 `docs/05-API.md` 5.2 节。存为网址的链接当场存好并返回；简介和标签由后台任务补写，返回里带 `job`。

## 3. 页面内容的获取（`KB.capture`）

`KB.capture` 会被序列化后注入页面执行，**不能引用函数体外的任何变量**；需要的辅助函数全部写在函数体里。

### 3.1 代码归一化：以 04 的 3.11 为准

代码容器怎么找、文本怎么取、语言怎么取、选区怎么处理、克隆和清理的先后顺序，规格只有一份：`docs/04-PIPELINE.md` 3.11（它引用同一篇的 3.3–3.5）。这里不重复，实现时照那一节做。几个容易记错的点：

- 实时页面上的临时属性叫 `data-kb-code-id`，克隆之后立刻删掉（放在 `finally` 里）。
- 克隆里的容器换成 `<pre data-kb-code="1" data-lang="<语言>"><code>文本</code></pre>`，文本用 `textContent` 写进 `<code>`（紧跟 `<pre>` 的换行会被解析器吃掉，紧跟 `<code>` 的不会）；认不出语言时不写 `data-lang`。
- 扩展只从页面的属性和类名取语言，不按内容猜；取不到留空，服务器再判断。
- 选区完全落在一个代码容器里：按 04 的遍历取文本并按选区裁剪，作为一个代码块（不用 `selection.toString()`）。选区跨多个元素：完整包含和部分包含的容器都归一化，部分包含的只留选中的部分。
- 不用 `innerText` 取代码：它受 CSS 影响，不同浏览器结果不一致。
- 选择器、装饰表达式、行元素、别名表是 `kb/codeblocks.py` 里那一份的副本，由 `scripts/sync_templates.py` 写进 `lib.js` 的 `KB_CODE_RULES` 标记之间，不手改。

### 3.2 返回值

`{url, title, html, selectionHtml, selectionChars, codeNormalized, codeBlocks, description, excerpt, icon}`

- `codeNormalized`：正常是 `true`；找代码容器时出了异常是 `false`（页面原样提交，由中心机自己归一化）。`codeBlocks`：归一化了几个容器。提交时请求体带 `code_normalized: page.codeNormalized === true`。
- 上面这两项 T4 已实现；`description`、`excerpt`、`icon` 是 T10 的（已实现）。T10 另加了一个 `selectionPreview`：选中文字压掉空白后的前 240 字，弹窗里“只保存选中的部分”下面的引用预览用。
- `description`：`meta[name=description]` 或 `meta[property="og:description"]` 的内容，最多 500 字。
- `excerpt`：`article`、`main`、`[role=main]` 里第一个存在的元素的 `innerText`，都没有取 `document.body.innerText`；空白压成单个空格后取前 1500 字（存为网址时给模型写简介用）。
- `icon`：`link[rel~=icon]` 的绝对地址，没有就用 `<origin>/favicon.ico`。
- 节选的 HTML 仍用 `KB.wrapSelection(title, html)` 包成完整文档；标题和来源链接用页面的。

### 3.3 清理

和现在一样，在归一化之后做：去掉脚本、样式、iframe、svg 等；图片取真实地址并改成绝对地址（`data-src` 这类懒加载的属性；〔T69，0.3.4〕`src` 是空的或 `data:` 占位图时，从 `srcset`、`data-srcset`、外层 `<picture>` 的 `<source srcset>` 里取最大的那张），然后去掉 `srcset`；链接改成绝对地址；去掉 `on*` 和 `style` 属性。`data-kb-code`、`data-lang` 和代码文本不受影响。

## 4. 各部分的改动

### 4.1 弹窗

- 顶部加分段切换：**文章 | 网址**。默认“文章”；记住上次的选择（`chrome.storage.local` 的 `mode`）。
- “文章”模式：现有表单不变，去掉“只发送网址”复选框（它的作用是让中心机自己去抓，改名为“让中心机抓取”并收进“更多”折叠区，默认不勾）。加“待看”复选框。
- “网址”模式：显示页面标题（可改）、网址、图标（扩展弹窗里的；中心机网页 0.4 不显示网址图标）；“主题”输入框（默认空 = 未分组）和“标签”输入框（T13；逗号分隔，放进 `links[0].tags`，你填的排在前面，模型给的补在后面）；备注。提交后直接显示结果（这类请求当场完成，不用轮询）。
- 有选中内容时两种模式下都显示“只保存选中的部分”，勾上即走“收藏选中内容”。
- 结果区沿用现有的状态文案表，加两条：`added`（网址已收藏）、图片的“已收下，正在识别文字”。
- 头部链接：打开知识库、保险箱、设置（已有）。加一个“输入框”按钮，作用同快捷键。

### 4.2 右键菜单（`background.js`）

| id | 标题 | 出现在 | 动作 |
|---|---|---|---|
| `kb-page` | 保存此页面到知识库 | 页面 | 收藏文章 |
| `kb-page-link` | 只收藏此页面的网址 | 页面 | 收藏为网址 |
| `kb-selection` | 保存选中的内容到知识库 | 选中文字 | 收藏选中内容 |
| `kb-link` | 保存此链接到知识库（抓全文） | 链接 | 现有行为 |
| `kb-link-only` | 只收藏此链接的网址 | 链接 | 收藏为网址，标题用链接文字 |
| `kb-image` | 保存图片到知识库 | 图片 | 收藏图片 |

结果反馈沿用图标角标（成功 ✓ 4 秒，失败 ! 15 秒，悬停看原因）。没有配置时打开设置页。

实现时定下来的细节（T10）：

- `handleMenu(id, info, tab)` 提交后会等后台任务出结果（最多约 3 分钟）再定角标：处理中是灰底“…”；已入库、已收藏是绿底“✓”；待确认、已拦下、已经存过是琥珀底“!”；失败是红底“!”。等不到时按成功显示“已提交，中心机还在处理”。
- 每次的结果记在 `chrome.storage.session` 的 `last`（`{tabId, level, text, until}`）里；角标还在的时候打开弹窗，顶部显示“刚才：……”。
- “只收藏此链接的网址”不带 `page`；标题在页面里按 `href` 找到那个链接取文字，取不到留空（中心机会自己去取标题）。
- “只收藏此页面的网址”读不到页面内容时只发地址和标题。
- 右键存的网址都进“未分组”。同一个网址在不同主题里各算一条（去重是按主题文档做的，见 04 的 2.11）。

### 4.3 收藏图片的取图办法

按顺序尝试，前一种失败才用后一种：

1. 在页面里执行（`chrome.scripting.executeScript`，有 `activeTab`）：`fetch(srcUrl, {credentials: 'include'})` → `blob` → base64。能拿到同源图片和允许跨域的图片，带着用户的登录状态。超过中心机的上传上限时报错“图片太大”。
2. 把图片地址交给中心机自己去抓（`url: srcUrl`）。拿不到需要登录的图片。
3. 都失败：角标显示失败和原因。

文件名取地址最后一段；没有后缀时按 `blob.type` 补（`image/png` → `.png`）。`data:` 地址的图片直接解码。
不为了取图片去申请所有网站的访问权限。

### 4.4 快捷键（`manifest.json` 的 `commands`）

| 命令 | Chromium 默认 | Firefox 默认 | 作用 |
|---|---|---|---|
| `_execute_action` | `Alt+Shift+K` | `Alt+Shift+K` | 打开弹窗（收藏文章） |
| `save-selection` | `Alt+Shift+S` | `Alt+Shift+S` | 直接保存选中内容；没有选中时保存整页 |
| `open-input` | `Ctrl+Shift+9`，`"global": true` | `Alt+Shift+L` | 调出输入框 |

Chromium 的全局快捷键只允许 `Ctrl+Shift+0` 到 `9`；Firefox 不支持全局。两边都可以由用户在浏览器的扩展快捷键页面里改（设置页里放一个说明和入口：Chromium 是 `chrome://extensions/shortcuts`，Firefox 是“附加组件 → 齿轮 → 管理扩展快捷键”）。

### 4.5 调出输入框

`chrome.windows.create({url: <中心机地址> + '/?mini=1', type: 'popup', width: 720, height: 520, focused: true})`。`mini=1` 放在查询串里，不放在 `#` 后面：网页的路由会改写 `#` 后面的部分，放在那里一跳转就丢了。
已经开着就把它带到前面（记住窗口 id；`chrome.windows.update(id, {focused: true})` 失败说明已关，重新创建）。扩展只负责把窗口调到前面，不往页面里发消息。
这个窗口用的是浏览器里对中心机的登录（会话 Cookie），和扩展的令牌无关；没登录时网页会显示登录框。
网页端对 `mini=1` 的处理（T11 一起做，界面细节见 `docs/06-FRONTEND.md` 和 `design/SPEC.md` 5.5）：页面加载时读一次查询串，记到 `state.mini`；隐藏不必要的留白；窗口得到焦点（`window` 的 `focus` 事件）时全选输入框，所以再按一次快捷键回到这个窗口就能直接打字；`Esc` 在输入框为空时关闭窗口（`window.close()`）。

### 4.6 设置页

现有内容不变。加：快捷键说明和入口；“存为网址时生成简介和标签”开关（默认开，关掉后不带 `describe`）。

### 4.7 保险箱页

按 `design/README.md` 第 45 条和 `design/SPEC.md` 改恢复码的显示（四个一组、复制按钮）和公钥不符的警告；加密流程不变（T10，已实现）。公钥不符的警告只在解锁期间显示（锁着的时候手里没有私钥，没法比对）：每次画页面时拿解锁后的公钥和中心机返回的 `record.pubkey`、顶层的 `pubkey` 比（后一个是 T60 加的），对不上就一直显示，没有关闭按钮。

〔T60〕公钥按中心机地址记在 `chrome.storage.local` 的 `vaultPins`：建保险箱、解锁（主密码或恢复码）后记由私钥算出的；从没记过时，第一次没解锁存入记下中心机给的。没解锁时中心机给的 `pubkey` 和记下的不一样：“存一条”旁边写“中心机给的公钥和这台设备记下的不一样，可能被人换过。先解锁再存。”，点保存也不发请求。解锁时以前记下的和私钥算出的不一样：提示“以前没解锁时从这里存入的内容可能解不开”。

## 5. 两个浏览器，一份源码

源码仍在 `extension/`，清单拆成公共部分和各浏览器的差异，由 `scripts/build_extension.py` 生成两个可加载的目录和两个压缩包：

```
extension/
  manifest.base.json        公共部分
  manifest.chromium.json    差异：background.service_worker、open-input 的默认键和 global
  manifest.firefox.json     差异：background.scripts、browser_specific_settings、Firefox 的默认键
  …其余文件两边共用
dist/
  kb-extension-chromium/    可直接“加载已解压的扩展程序”
  kb-extension-firefox/     可在 about:debugging 里临时载入
  kb-extension-chromium-<版本>.zip
  kb-extension-firefox-<版本>.zip
```

`scripts/build_extension.py [--out 目录]`，默认输出到 `dist/`：

- 清单的合并规则：`manifest.base.json` 和浏览器那一份做字典的递归合并；列表和标量用浏览器那份的；浏览器那份里值是 `null` 的键表示从结果里删掉（现在两份都没用到：公共部分里没有 `background`，`open-input` 也只有说明，后台脚本、默认键和 `global` 由各浏览器那份加上）。
- `extension/` 下除了 `manifest.*.json` 和 `README.md` 以外的文件全部复制进两个目录。
- 压缩包名里的版本取合并后清单的 `version`。
- 顺手重写 `extension/manifest.json`（见下）。

为了不破坏“直接加载 `extension/` 目录”的现有用法，`extension/manifest.json` 保留，内容等于 Chromium 版的合并结果，由构建脚本生成并提交；测试检查它和合并结果一致。

| 差异点 | Chromium | Firefox |
|---|---|---|
| 后台脚本 | `"background": {"service_worker": "background.js"}`，在脚本里 `importScripts('lib.js')` | `"background": {"scripts": ["lib.js", "background.js"]}`；`background.js` 开头改成 `if (typeof importScripts === 'function') importScripts('lib.js');` |
| 扩展 ID | 不需要 | `"browser_specific_settings": {"gecko": {"id": "pkbs@pkbs.ai", "strict_min_version": "140.0", …}}`（T61 起 140，以前是 128；ID 在 T92 改的，以前是带旧名字的那个） |
| 会发出去的数据 | 不需要 | 〔T61〕`gecko.data_collection_permissions.required` 写 `websiteContent`（页面内容、选中的部分、图片）、`browsingActivity`（网址和标题）、`authenticationInfo`（保险箱，发出去的是密文）。Firefox 140 起安装时由浏览器列出来请用户同意；更早的版本要扩展自己做同意界面，所以最低版本提到 140。保险箱那项放 `required` 不放 `optional`：放 `optional` 要另做“同意后才能用保险箱”的按钮，这里没有 Firefox 测不了；宁可多声明。不写 `gecko_android`（不声称支持安卓：没有右键菜单和小窗口）。依据：Mozilla 的 [内置同意说明](https://extensionworkshop.com/documentation/develop/firefox-builtin-data-consent/) |
| 全局快捷键 | 支持 | 不支持，去掉 `global` |
| API 命名空间 | `chrome.*`（返回 Promise） | `chrome.*` 在 MV3 下同样可用并返回 Promise；代码里只用 `chrome.*`，不引入 polyfill |
| 可选的站点权限 | `optional_host_permissions` | 128 起支持同名字段 |
| `chrome.storage.session` | 支持 | 115 起支持 |
| WebAssembly 的 CSP | 需要 `'wasm-unsafe-eval'` | 同样需要 |

代码里不许出现浏览器判断（`navigator.userAgent`）；差异只放在清单里。个别 API 行为不同的地方用特性检测。

在 Firefox 里试用不需要签名，也不需要商店账号：`about:debugging` → “此 Firefox” → “临时载入附加组件”，选 `dist/kb-extension-firefox/manifest.json`（重启浏览器后要重新载入）。上架商店不在 0.4 的范围里。

## 6. 权限

| 权限 | 用来做什么 | 备注 |
|---|---|---|
| `activeTab` | 用户点图标、快捷键或右键菜单时，读当前页 | 不申请所有网站的常驻权限 |
| `scripting` | 注入 `KB.capture` 和取图片的函数 | |
| `storage` | 地址、令牌、偏好、保险箱的公钥（`vaultPins`，T60）；保险箱解锁后的密钥放 `storage.session` | |
| `contextMenus` | 右键菜单 | |
| 可选站点权限 | 只申请中心机那一个地址 | 在设置页点“保存并测试”时申请 |

不新增任何权限。`windows.create` 不需要权限。Firefox 包另外写明会发出去的数据（第 5 节的表，T61），那不是权限，是给用户看的声明。

## 7. 验收

| # | 场景 | 期望 |
|---|---|---|
| E1 | 在 7 个站点的样本页上点“保存” | 中心机得到的每个代码块与期望逐字符一致（`docs/09-TESTING.md` 2.6） |
| E2 | 弹窗切到“网址”保存 | 当场显示“已收藏”；库里多一条网址记录，后台任务（返回里的 `job`）完成后有简介和标签；没有正文文档 |
| E3 | 同一网址再存一次 | 提示已经收藏过，不重复 |
| E4 | 在图片上右键保存（同源图片） | 图片入库，类型为图片，记录了来源页面的地址和标题 |
| E5 | 跨域且不允许跨域读取的图片 | 自动退回让中心机抓取；仍失败时角标给出原因 |
| E6 | 选中一段含代码的内容，右键保存 | 存成节选；代码块完整、缩进和换行正确；来源链接是该页面 |
| E7 | 选区完全在一个代码块内 | 节选是一个代码块，语言正确 |
| E8 | 按“调出输入框”的快捷键 | 出现小窗口，光标在输入框里；再按一次回到同一个窗口；能搜索、能用斜杠命令 |
| E9 | 没有配置地址和令牌时触发任一动作 | 打开设置页 |
| E10 | 只读令牌 | 弹窗提示不能保存，保存按钮禁用 |
| E11 | Firefox 包 | `npx web-ext lint` 无错误；在真实 Firefox 里手工走 E1、E2、E4、E6、E8 和保险箱解锁。开发环境里没有 `web-ext` 或没有 Firefox 时：检查跳过，发版说明里写明“web-ext lint 未运行”“Firefox 未实测” |
| E12 | 保险箱 | 现有流程不受影响（建立、解锁、查看、存入、换主密码、恢复） |

Chromium 的 E1 到 E10、E12 用 Node 的 Playwright 脚本自动化（`tests/e2e/extension.js`、`tests/e2e/ext_popup.js`、`tests/e2e/ext_code.js`，由 `tests/test_e2e.py` 调起，设 `KB_E2E=1` 才跑，见 `docs/09-TESTING.md` 第 2 节；脚手架 `tests/test_e2e.py`、`tests/e2e/lib.js` 和 `ext_code.js` 由 T4 建，`extension.js` 归 T10。`ext_code.js` 不装扩展，直接把 `KB.capture` 送进页面执行；另外两个用持久化上下文装扩展，装的是 `extension/` 目录复制到临时目录的副本（它的 `manifest.json` 就是 Chromium 版的合并结果），副本的清单里加上 `"host_permissions": ["<all_urls>"]`，因为自动化里没有“用户点了图标”这一下）。
右键菜单在自动化里点不到：把每个菜单项的处理逻辑写成可以单独调用的函数（`handleMenu(id, info, tab)`，`id` 就是 4.2 表里的编号，存图是 `kb-image`），测试直接调用它。真实的工具栏按钮、右键菜单、权限弹窗只能手工点，列在发版说明的“没验证的”里。

## 8. 已知限制

- 浏览器内置页面、扩展商店页面不允许注入脚本，无法保存。
- 页面用 `canvas` 或图片渲染的代码取不到文本。
- 需要登录且不允许跨域读取的图片存不了（只能右键另存后拖进网页）。
- Firefox 下“调出输入框”只在浏览器处于前台时有效。
- Safari 没有扩展。

---

## 9. 0.6 的改动（扩展 0.3.1）〔T15、T22〕

扩展在 0.6 里没有新功能，只有一处跟着服务器改：

| 改动 | 说明 | 任务 |
|---|---|---|
| 请求带 `Idempotency-Key` | `lib.js` 发 `POST /v1/add`、`/v1/vault/items` 时带键：弹窗点一次“保存”生成一个，失败后再点沿用；右键菜单和快捷键的每次动作各生成一个。后台脚本里的一次自动重试（网络错误时）用同一个键 | T22 |

`lib.js` 的 `splitTags` 不改：它只把弹窗里用户填的标签栏按逗号、顿号、分号和换行拆开（不按空格），去掉开头的 `#`，每个截到 40 字，去重，最多 10 个（去重〔T44〕起按 `KB.tagNorm`，和服务器同一套规则），不负责从一句话里认标签；“纯数字的 `#2026` 被当成标签”那个问题出在服务器的 `kb.quick.split_tags` 和网页的 `splitTags`（现在在 `kb/web/rules.js`），T15 已在那两处修。

〔T22 实现〕`KB.api(method, path, body, cfg, idem)` 多一个参数；不给时对这两个路径每次请求自己生成一个（保险箱页面就是这样：它的“保存”失败后再点是一个新键，但同一条的 ID 相同，服务器本来就回 409，不会存两条）。弹窗的键在表单任何一项改动或切换“文章 / 网址”时作废。后台脚本的 `addOnce()` 在连不上时等 1.5 秒再发一次。扩展不发 `POST /v1/reminders`。

删除、回收站、回顾、排行都不进扩展：弹窗只管存。清单版本到 `0.3.1`，两个浏览器的包照 `scripts/build_extension.py` 重新打。

---

## 10. 0.7.0 的改动（扩展 0.3.2）〔T26〕

用真实页面核对代码块规则时跟着服务器改了 `lib.js` 里判断语言的两处，界面和接口没变：

| 改动 | 说明 |
|---|---|
| highlight.js 自己猜的语言不算声明 | 它高亮时先加 `hljs`、再把猜的语言加成 `language-xxx`；排在 `hljs` 后面的 `language-` 不采用（博客园上没写语言的输出块会被猜成 markdown）。语言留空，由服务器再判断 |
| SyntaxHighlighter 渲染后的语言 | 从 `div.syntaxhighlighter` 的类名里取（原来 `pre` 上的 `brush:` 渲染后已经没有了），这个 `div` 包在站点自己的容器里面时也找得到 |
| 规则表多一个别名 | `bsh` → `bash`（Stack Exchange 的写法），由 `scripts/sync_templates.py` 同步进来 |

**GitHub 文件页**：0.3.2 时没有做，0.3.3 做了，见第 11 节。

渲染后的真实结构样本（博客园三份、GitHub 说明页、Stack Overflow、superuser）在 `tests/test_e2e.py::test_samples` 里也走扩展路径，和服务器端一样逐字符核对。清单版本到 `0.3.2`。

---

## 11. 0.8.0 的改动（扩展 0.3.3）〔T30、T36、T38〕

GitHub 文件页（2023 年起的界面）只把看得见的那些行画在页面上，整份文件在页面内嵌的 JSON 里（`script[type="application/json"]` 里的 `rawLines`）。`KB.capture` 现在和服务器（`kb/codeblocks.py: _github_blob`）取同一处：

1. 页面是 GitHub 的、有 `.react-code-lines` 时才走这一段。
2. 从当前页面的内嵌数据里找 `rawLines`。**用之前核对**：画出来的每一行（`.react-file-line[data-line-number]`），去掉空白后都和数据里同一行号的内容一样。
3. 对不上或没有（在 GitHub 里点进来的页面不会重新加载，内嵌数据是先前那个页面的）：`fetch(location.href)` 重新取一次当前地址，带登录状态、同源、5 秒超时，从取回的页面里再找、再核对。
4. 成了：代码区的内容换成一个 `pre[data-kb-code]`，里面是整份文件，语言按文件后缀定。外层的 `.react-code-lines` 留着，服务器的站点规则靠它认代码区。
5. 不成：把画出来的那些行按行拼成一个代码块（以前连代码块都认不成），返回值里 `codePartial: true`。弹窗出一行提示，右键菜单和快捷键的结果文字后面带同一句（`KB.PARTIAL`）。
6. 选中一段再存的不受影响，只存选中的部分，也不提示。

`KB.capture` 因此变成了异步函数；`chrome.scripting.executeScript` 会等它的结果，三处调用不用改。

测试：`tests/test_e2e.py::ExtCodeE2E.test_github_file_page`（数据新鲜、数据是别的文件而重新取到了、重新取也不对、取不到、选中一行），样本 `github/06` 也进了 `test_samples`。2026-12-09 用无头浏览器在本仓库的真实文件页上试过：直接打开、从目录页点进去（页面里没有内嵌数据，重新取了一次），889 行都逐字符相同。

没有试过的：登录状态下的私有仓库；GitHub Enterprise（域名不是 `github.com`，不走这一段）；真实的 Firefox；特别大的文件（GitHub 自己不内嵌、要点“查看原始文件”的那种，会退回第 5 步）。

**T36**：代码块规则跟着服务器改（`make sync`）：带冒号的类名、`sidebar-visible` 这类名字不算侧栏；Sandpack 的 `sp-<语言>` 类当语言（`langOf`）。

**在线编辑器只画了一部分（T38）**：CodeMirror 6（react.dev 的在线示例等）只把看得见的那几十行画在页面上，没画的用 `.cm-content` 里一个空的 `div[contenteditable=false]` 占着高度（`cmGap`，和服务器的 `_cm_gap` 同一条，算装饰）。编辑器里有占位块时：

1. 和 GitHub 文件页一样重新取一次当前地址（几个编辑器共用这一次），在取回的页面里按顺序找 `pre` 和 `textarea`，算出文本（`pre` 用同一个 `textOf`，`textarea` 用它的值）。
2. 核对：画出来的行按占位块分成几段，每段都要在候选里连续出现（逐行比，去掉空白），先后不变；第一段前面没有占位块的要从第一行开始，最后一段后面没有的要到最后一行结束；两段之间至少隔一行。
3. 几个编辑器按页面上的顺序配，每个从上一个配上的候选后面接着找。react.dev 上后两个在线示例开头几十行一样，靠顺序分开。
4. 配上了：这一块换成候选的全文。配不上（在线改过代码）或取不到：照旧用画出来的行，`codePartial: true`。

`KB.PARTIAL` 改成不只说文件：“有的代码只取到屏幕上显示的那几十行。刷新页面后再存，或把网址粘贴到知识库网页里。”另外，带 `aria-live` 的元素（编辑器最前面给读屏软件播报用的空 `div`）算装饰，以前它让在线示例的代码开头多一个空行。

测试：`tests/test_e2e.py::ExtCodeE2E.test_codemirror6_drawn_in_part`（重新取到了、几个编辑器只取一次、两个开头一样的各配各的、占位块在中间、在线改过的对不上、取不到、画全了的不重新取、选中几行）。结构照真实页面手写，`tests/test_codeblocks.py` 的 `cm6_editor`。2026-12-09 用无头浏览器在真实的《Thinking in React》上试过：9 块都和命令行抓的逐字相同（在线示例 91、116、124 行，页面上只画了 36 行）；在页面里改一下第二个在线示例再存，那一块是画出来的 36 行、带着改动，`codePartial` 为真，另外 8 块照样取全。

没有试过的：CodeMirror 5 只画一部分的情况（没有处理）；一个在线示例有几个文件时，只存当前显示的那个；别的用 CodeMirror 6 的网站。

---

## 12. 0.9.0 的改动（扩展 0.3.4）〔T69〕

**地址只写在 `srcset` 里的图片不再丢。** 清理页面时（`clean`）以前直接把 `<img>` 的 `srcset` 去掉；只有 `srcset`、没有 `src`（或 `src` 是 `data:` 占位图）的图片，送到中心机时就没有地址了。现在去掉之前先补 `src`：

1. `data-src`、`data-original`、`data-lazy-src` 有的，照旧用它。
2. 这之后 `src` 还是空的，或以 `data:` 开头：依次看 `srcset`、`data-srcset`、外层 `<picture>` 里每个 `<source>` 的 `srcset`，各取最大的那张（`srcsetBest`），用第一个不是 `data:`、`blob:`、`javascript:`、`about:` 的。
3. 补成绝对地址，去掉 `srcset`。已有正常 `src` 的图片不变。

`srcsetBest` 和服务器的 `kb/media.py: _from_srcset` 是同一条规则：切法照浏览器的（地址里可以有逗号，地址末尾的逗号是分隔符，地址后面到下一个逗号之前是大小）；大小是数字加 `w` 或 `x`，只比数字，取最大的，没写的当 0。用例在 `tests/vectors/srcset.json`，两边都跑；扩展这个函数在 `KB.capture` 里面，测试按 `KB_SRCSET_BEGIN`、`KB_SRCSET_END` 两个标记取出来跑，标记不要动。

测试：`tests/test_e2e.py::ExtSrcsetE2E`。没有试过的：真实网站、真实的 Chrome 和 Firefox；`sizes` 和 `<source media>` 不看，取到的不一定是当前屏幕显示的那一张。

## 13. 为上架 Firefox 商店做的准备（0.9.0）〔T71〕

这一节做的时候扩展版本没变（0.3.4）；之后 T83 升到了 0.3.5（第 14 节），提交商店时用当时 `manifest.json` 里的版本。

- **不再给 `innerHTML` 赋值。** `lib.js` 画图标的两处（`icon()` 和 `decorate()` 里的标志）改成 `KB.svgFill`：用 `DOMParser` 按 `image/svg+xml` 解析那几段写死的 SVG，再把节点搬进去。图标表现在是按 XML 解析的，写错一个标签整个图标就画不出来，所以测试把表里每一段都解析一遍。`clean(box).innerHTML` 是读，不动。`web-ext lint` 剩一条警告（安卓 142 起才认数据声明；不声称支持安卓）。
- **`sodium.js` 可核对。** `extension/SOURCES.md` 写着它来自 npm 的哪两个包、哪两个文件、三个 SHA-256、怎么自己核对；测试每次核对。
- **源码包。** `scripts/build_extension.py` 多打一个 `kb-extension-source-<版本>.zip`：`extension/`（不含 `store/`）、两个脚本、它们读的 `kb/__init__.py`、`kb/codeblocks.py`、`kb/web/sodium.js`、`kb/web/vault.js`、`design/` 的四份样式，加一份 `BUILD.md`（两条命令、只要 Python、不联网，里面写着应当得到的哈希）。测试在临时目录里解开它照着打，三个包逐字节相同。
- **上架用的文字**在 `extension/store/`（不进安装包）：名字和说明、隐私说明各中英一份，给审核人的话一份。给审核人的七条命令在全新的虚拟环境里走过。
- **截图**：`tests/test_e2e.py::ExtensionE2E::test_store_shots_and_icons` 出三张 1280×800 的图（弹窗、设置页、保险箱），在 `tests/e2e/_out/store/`；同一项测试核对三个页面里的图标都画出来了。
- 步骤在 `docs/DEPLOY.md` 第 11.2 节。

没有试过的：真实的 Firefox；提交和审核本身。

## 14. 0.3.5 的改动〔T83〕

- **角标不再卡在“…”。** 存页面是排队的任务，后台脚本等结果的时候可能被浏览器停掉（MV3 的后台脚本闲 30 秒就会被停），那之后没有人来把“…”换掉。现在：
  - 等任务的每一轮调一次 `chrome.runtime.getPlatformInfo()`，让后台脚本在等的时候不算闲着（`KB.waitJob` 的第四个参数 `tick`）。
  - “处理中”最多留 4 分钟（`WORK_MAX`），到时换成“!”和一句“上一次保存没有等到结果：中心机可能还在处理，到知识库网页里看”。
  - 后台脚本每次醒来先看一眼（`sweepStale`）：上一次留下的“处理中”超过 30 秒没人管，就换成上面那句。弹窗打开时也收拾挂了 4 分钟的。
  - 这时候中心机上的任务多半还在做或已经做完，扩展只是没等到结果；不会重传。
- **右键“保存此页面”“保存选中的内容”也查大小。** 页面超过 1 MB 时先问一次 `/v1/me` 拿上限，超过就不传，提示改用“只收藏此页面的网址”或先选中一部分。以前只有弹窗查，右键的传完才被拒。小页面不多问这一次。
- 弹窗里权限不够的提示不再写 `write` 这个内部名字。

测试：`tests/test_e2e.py::ExtensionE2E.test_stale_work_badge`、`test_big_page_by_menu`。没有试过的：真的让浏览器把后台脚本停掉（测试里是直接写一条旧的“处理中”再调 `sweepStale`）；Firefox。

## 15. 0.3.6 的改动〔T84〕

- **Firefox 上申请权限。** 设置页“保存并测试”里，`permissions.request` 之前不再有别的 `await`（以前先 `await permissions.contains`，Firefox 在第一个 `await` 之后就不认这是用户的操作，申请直接失败）。已经有权限时 `request` 直接返回 true，不弹提示。
- **换了中心机地址**，保存成功后把旧地址的访问权限交回去（`permissions.remove`）。连不上时的提示多了三条该检查的事；弹窗里连不上时也有“检查设置”按钮。
- **选中的内容在内嵌框架里**（右键“保存选中的内容”）：顶层页面取不到选区时，到 `info.frameId` 那个框架里再取一次；还取不到就用浏览器给的 `info.selectionText`（纯文字，按行成段）。以前这种情况悄悄存成了整页。
- **读不到内容的页面、浏览器直接打开的文件（PDF 等）**：右键“保存此页面”改成只把地址交给中心机（`{url, async: true}`），由它自己去取；弹窗里说明一句。`KB.capture` 的返回值多了 `contentType`。以前是直接报错，或者存下一个只有播放器外壳的页面。
- **等结果时网络抖动**：`KB.waitJob` 里单次连不上不算失败，连着 5 次才不等了（返回 null，和“等太久”一样的提示）。
- **不带走表单里看不见的东西**：`input[type=hidden]`、`input[type=password]`、名字里带 `csrf` / `token` 的 `<meta>`、输入框的 `value` 属性，在取页面时去掉。
- 右键菜单在浏览器每次启动时重建一遍（`runtime.onStartup`）。

测试：`tests/test_e2e.py::ExtensionE2E.test_selection_text_fallback`、`test_hidden_fields_are_not_captured`。没有试过的：真实的 Firefox（申请权限那一条只在这里读代码确认过）；真的内嵌框架（测试里是直接给 `selectionText`）；Chrome 自带的 PDF 查看器。

## 16. 0.3.7 的改动〔T85〕

只改了字，行为没有变：

- 保险箱页里条目的明文名字统一叫“名称”（以前叫“标签”，和文档的标签是两回事，容易混）：输入框的提示、“改名称”按钮、找不到时的那句话。
- 设置页里令牌的权限写“读写”，不再写 `write`。

## 17. 0.3.8 的改动〔T87〕

- 设置页：连上之后写“权限：读写”（以前直接显示 `write`）。
- 设置页：申请访问权限用的源不带端口（`http://主机/*`）。Firefox 的匹配模式不认端口，带着端口可能申请得到却匹配不上；不带端口在 Chromium 和 Firefox 上都行，范围是这台主机的所有端口。
- 设置页：测试没连上时，刚申请到的新地址的权限交回去（配置本来就没存）。以前填错一次主机名并点了允许，这个权限就一直留着。
- 弹窗：网页地址而读不到内容（Firefox 自带的 PDF 查看器等）时，和右键一样把地址交给中心机去取。以前弹窗里只能“存为网址”。
- 右键存图片：没有标签页信息时（在扩展自己的页面里右键）不再报一句英文错，直接让中心机去抓。
- 等结果：前面的代理临时回 502、503、504、429 和连不上一样对待，连着 5 次才不等了。以前第一次就显示“保存失败”，其实任务已经提交。

## 18. 0.3.9 的改动〔T88〕

- 弹窗：正在提交的时候换“存文章 / 存为网址”或改选项，“保存”按钮不再亮回来（以前能点第二次）。
- 弹窗：中心机回“不是能收藏的网址”时表单留着，填的标题和备注还在。
- 保险箱页：展开的条目两分钟不动自动收起，每条只留一个计时。手动收起时清掉；在框里打字重新计。以前收起再展开，上一次的计时会把刚展开的提前收掉。
- 保险箱页：浏览器不让复制时把内容选中，提示按 Ctrl+C（以前没有任何反应）。
- 设置页：申请权限出错时说中文，不再带浏览器的英文原话。

## 19. 0.3.10 的改动〔T89〕

- 保险箱页：十一个输入框都有名字（`aria-label`），读屏读得出是哪一格。以前只有占位字。
- 保险箱页：还没设置中心机地址和令牌时，提示旁边有“去设置”按钮（和弹窗一样）。

## 20. 0.3.11 的改动〔T90〕

- 弹窗：没有按钮的提示下面不再多出“null”四个字。
- 弹窗：页面内容还没取完就点“保存”，会等它取完。以前这时只发网址：要登录的页面存成登录墙，选中的文字也丢了。
- 弹窗：分类下拉不再列内置的 `_links`、`_memo`。
- 弹窗：Mac 上的快捷键提示写 ⌘。
- 保险箱页：展开着的条目在搜索、存入新条目时原样留着。以前整张列表重画，正在改的内容没有提示就没了。

## 21. 0.3.12 的改动〔T92〕

- Firefox 的扩展 ID 改成 `pkbs@pkbs.ai`（主人定的；以前是带旧名字的那个）。这是在第一次提交商店之前改的：提交之后就不能再改。
- 代码没有别的改动。源码包里多了仓库的 `LICENSE`。
- 影响：Firefox 把新 ID 当成另一个扩展。以前临时载入过旧 ID 的，卸掉再装，中心机地址和令牌重新填一次。Chrome、Edge 不看这个 ID，照常刷新。

## 22. 0.3.13 的改动〔T100〕

0.3.12 在 2026-12-20 被 Firefox 商店批准上线（<https://addons.mozilla.org/firefox/addon/pkbs-收藏/>）。这一版是审核期间攒下的修复，没有新权限、没有新功能：

- `KB.api`：回应是 200 却不是 JSON 对象时报错“这个地址回来的不是知识库的内容”（带 `network: true`，和连不上一样处理）。以前当成空对象，设置页显示“已连接，设备名 undefined”。204 仍算成功。
- `KB.capture`：补全相对地址用 `document.baseURI`（页面有 `<base href>` 时以前补错目录）；图标地址同样。
- `KB.capture`：`link[rel=canonical]` 只在同源、并且不是“当前不在首页、它却指向首页”时采用。
- `KB.grabImage`：回应不是 2xx 时返回 `{error: 'fetch'}`，由调用方退回让中心机去抓。以前 404 的错误页被当成图片传上去。
- `KB.tagNorm`：数字之间的点留着，和服务器的 `tags.norm_key`、网页的 `tagNorm` 一样（`tests/vectors/tag_norm.json`，三份实现共用，不再有只跳过扩展的用例）。
- 弹窗和通知里的结果不显示以 `_` 开头的分类（`_unsorted` 是内部用的）。
- 安装包（两个浏览器的 zip）里带仓库的 `LICENSE`。
