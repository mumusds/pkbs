# 06 网页前端实现说明

对象：要改 `kb/web/` 的 AI 开发者。本文描述代码现状（到 0.9.0；第 2 节点名的函数都能在 `kb/web/app.js` 或 `kb/web/rules.js` 里按名字搜到，`tests/test_docs.py` 会查）。第 8 节和第 10 节是 0.4–0.6 各版改了什么，都已实现，留着当记录。
决定以 `docs/00-PLAN.md` 为准；界面规格以 `design/SPEC.md` 和样稿为准（`design/README.md` 是入口和改动清单，`design/tokens.css` 是变量和基础组件，样稿是 `design/home.html`、`design/mobile.html`、`design/admin.html`、`design/extension.html`，总览页 `design/index.html`）。

文件一览（全部由 `kb/server.py` 的 `STATIC` 表按固定路径提供，没有目录遍历，没有其他静态文件）：

| 路径 | 文件 | 作用 |
|---|---|---|
| `/` | `index.html` | 壳：`<div id="app">`、`<div id="toasts">`、两个脚本（`/rules.js` 在前、`/app.js` 在后，都带 `defer`）、一个样式表 |
| `/rules.js` | `rules.js`（T15 加的，手写） | 规则函数：命令表和命令匹配、网址旁边文字分标签、短输入提示。纯函数，Node 里也能加载（第 10.1 节） |
| `/app.js` | `app.js`（手写的普通脚本） | 全部界面逻辑 |
| `/app.css` | `app.css`（T13 起是**生成的**） | 全部样式。由 `scripts/sync_templates.py` 把 `design/tokens.css` + `design/components.css` + `design/web.css` 接起来；不要直接改它，改 `design/` 里的三份再跑脚本（`PackagingTest` 会比对）。`design/web.css` 放只有网页用、样稿里没有的样式 |
| `/sw.js` | `sw.js` | 只接住分享菜单的 POST |
| `/manifest.webmanifest` | 同名 | PWA 清单和分享目标 |
| `/vault.js` | `vault.js` | 保险箱加解密，用到时才加载；`extension/vault.js` 是它的副本（`scripts/sync_templates.py` 同步） |
| `/sodium.js` | `sodium.js` | libsodium.js 0.8.4 完整版（约 1.3 MB，未改动），用到时才加载 |
| `/favicon.svg`、`/icon-192.png`、`/icon-512.png`、`/icon-maskable-512.png`、`/apple-touch-icon.png` | 同名 | 图标 |

`[serve] web = false` 时 `_static()` 和 `/share` 都不提供，只剩接口。

---

## 1. 技术约束

### 1.1 无框架、无构建、单文件

- 一个 JS 文件、一个 CSS 文件，浏览器直接加载源码。不引入框架、打包器、TypeScript、CSS 预处理器（`docs/00-PLAN.md` 第 5 节明确不做）。
- `app.js` 开头是 `'use strict'`，普通脚本（不是 ES module），所有函数都是文件级的全局函数。
- 静态文件的响应头是 `Cache-Control: no-cache`（`_static()`），改完刷新即生效；service worker 不缓存页面。
- 第三方代码只有 `sodium.js`，并且只在保险箱里用。

### 1.2 `h(tag, attrs, ...kids)`

所有 DOM 都由它创建，返回元素本身。规则（见 `h()`）：

| `attrs` 的键 | 处理 |
|---|---|
| 值是 `null`、`undefined`、`false` | 跳过 |
| 以 `on` 开头（`onclick`、`oninput`、`onmousedown`…） | `addEventListener(键去掉 on, 值)` |
| `class` | `el.className = 值` |
| `style` | `el.style.cssText = 值`（走 CSSOM，不写 style 属性） |
| `value` | `el.value = 值` |
| `checked`、`disabled`、`hidden`、`selected` | 按布尔属性赋值 `el[k] = !!v` |
| 其他 | `setAttribute(k, v)`；值是 `true` 时写成空字符串 |

`kids` 会被 `flat(Infinity)`，`null` 和 `false` 跳过，有 `nodeType` 的直接追加，其余转成文本节点。所以：

```js
h('div', { class: 'row' }, cond ? h('b', {}, '标题') : null, [a, b], '文字', 123)
```

来自接口的任何字符串都只会成为文本节点，不会被当作 HTML 解析。`innerHTML` 只在三处用：`icon()`（写入 `ICON` 常量里的 SVG 路径）、`brandMark()`（图形标）、`Home()` 里的 `wordmark()`（字标），写入的都是代码里写死的 SVG。**不要在别处用 `innerHTML`、`insertAdjacentHTML`、`document.write`。**

注意两个坑：
- `checked: ''`（空字符串）会被 `!!v` 变成 `false`。`Items()` 里全选框的 `checked: boxes.every(b => b.checked) ? '' : null` 这种写法实际上永远是未选中；新代码直接传布尔值。
- `<textarea>` 的初值可以用 `value`（`h()` 对所有元素都设 `el.value`）。

### 1.3 严格内容安全策略下的写法

页面的 CSP（`kb/server.py` 的 `SECURITY_HEADERS`）是：

```
default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:;
connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'
```

对前端意味着：

| 不能做 | 怎么做 |
|---|---|
| 内联 `<script>`、`onclick="…"` 属性、`eval`、`new Function`、`javascript:` 链接 | 事件全部用 `h()` 的 `on*`；脚本只能是同源文件（`loadVault()` 动态加 `<script src>` 也是同源文件） |
| 内联 `<style>`、HTML 里的 `style="…"` 属性、`setAttribute('style', …)` | 静态样式写进 `app.css` 的类；动态值用 `h()` 的 `style` 键（`cssText`）或 `el.style.xxx = …`（CSSOM 不受 `style-src` 限制） |
| 外部图片、字体、CDN | 图片只能同源或 `data:`；没有 `font-src`，不能加载网络字体，用 `--font` 里的系统字体 |
| 向别的域名发请求 | `connect-src 'self'`：只能请求中心机自己 |
| `<iframe>`、`<object>`、表单提交到别处 | 不用 |

`'wasm-unsafe-eval'` 是 0.3 为了让 libsodium 的 WASM 能运行而加的，只放开 WebAssembly 编译，不放开 `eval`。

### 1.4 主题

- 三种：跟随系统（`''`）、浅色（`light`）、深色（`dark`），见 `THEMES`。
- `applyTheme(t)`：有值时设 `document.documentElement.dataset.theme = t` 并写 `localStorage['kb-theme']`；空值时删掉属性和键。`localStorage` 不可用时静默忽略。
- 脚本加载时立即执行一次 `applyTheme(localStorage.getItem('kb-theme') || '')`。脚本是 `defer` 的，所以手动选了与系统相反的主题时首屏可能闪一下。
- 切换入口在头像菜单“外观”那一行：一组三个按钮（`.seg`，按 `THEMES` 的顺序），点哪个用哪个，当前的那个带 `aria-checked="true"`。
- CSS 一侧见第 6.3 节。

### 1.5 路由

hash 路由，`hashchange` 事件 → `route()`。路由表：

| hash | 结果 |
|---|---|
| `#/`、空、其他 | `Home()` |
| `#/admin` | `Admin('', '', '')` → `Overview` |
| `#/admin/pending[/…]` | `Items(page, 'pending', param)` |
| `#/admin/items[/<状态>[/<筛选词或分类名>]]` | `Items(page, 状态, 筛选词)`；第三段若等于某个分类名（`cats0()`）就当作分类筛选。例：`#/admin/items/archived`、`#/admin/items//dev`、`#/admin/items//259b28a8a8` |
| `#/admin/tags[/<dupes\|single\|all\|alias>]` | `Tags(page, 标签页)`；不写或写的不是这四个时是“疑似重复” |
| `#/admin/cats` | `Categories` |
| `#/admin/tasks` | `Tasks` |
| `#/admin/stats` | `Stats` |
| `#/admin/tokens` | `Tokens` |
| `#/admin/system`、`#/admin/settings` | `System` |
| `#/admin/trash` | `Trash` |
| `#/admin/<未知>` | 后台外壳里一个空态“没有这一页”和“回到概览”按钮 |

`route()` 每次做的事，按顺序：
1. 执行并清空 `state.cleanup` 里的所有函数（移除全局事件、停掉定时器和轮询）。
2. 调 `state.open` 里每个关闭函数（T82）：开着的对话框按“取消”结束（等着它的代码拿到 `null` 继续走，键盘监听摘掉），编辑抽屉不问直接关。然后移除剩下的 `.overlay`（带 `.keep` 的除外）、`.drawer`、`.drawer-back`。以前只把元素摘掉：等着对话框的代码永远等下去，键盘监听留在 `document` 上。
3. 进 `admin` 前：没登录就把 hash 改成 `#/`；登录了但 `can('admin')` 不够，显示空态“这个令牌没有管理权限”（写着当前设备名和权限，以及怎么生成管理令牌）和“回到主页”；窗口宽度小于 `ADMIN_MIN_WIDTH`（1000）时显示“管理功能请在电脑上使用”。
4. `$app.replaceChildren(...)` 整页重画。

没有局部更新机制：切换路由就是销毁重建。组件里注册的全局监听、定时器**必须**把清理函数推进 `state.cleanup`，否则会泄漏并重复触发。

读列表和轮询各有一个统一的写法（T82），新的视图用它们，不要自己记序号和定时器：

- `latest()`：每个视图建一个，每次读之前取一张票 `const ok = fresh()`；请求回来后 `ok()` 是假就什么都不做（后发的请求先回来了，或者已经换了页面）。回收站、全部内容和待处理、查询统计、标签页的两张卡片用它。
- `poll(step)`：`step(alive)` 做一次，返回过多少毫秒再来，返回 0 就停；换了页面自动停，包括请求还在路上的那一次（以前概览和后台任务页在这种时候会把定时器又排上，离开之后一直在后台读）。返回 `{stop, now}`，`now()` 马上再做一次。任务进度（`watchJob`）、概览、后台任务用它。

`?share=1&…` 查询参数不属于路由，由 `readShare()` 在启动时读一次后用 `history.replaceState` 清掉（第 3.12 节）。

### 1.6 全局状态 `state`

```js
const state = { me: null, cleanup: [], open: new Set(), unsaved: new Set(), share: null, installPrompt: null, mini: new URLSearchParams(location.search).get('mini') === '1' };
```

| 字段 | 内容 | 谁写 |
|---|---|---|
| `me` | `GET /v1/me` 的结果：`name`、`scope`（`read`/`write`/`admin`）、`allow_private`、`via`、`version`、`categories`（`[{name, count, description, local_only}]`，含内置的 `_collections`、`_memo`、`_links`，仅当有文档时）、`max_upload_mb`、`auto_sync_seconds`、`counts`（`{items, later, week_added}`，主页的空库引导和待看数用）、`trash_days`、`case_sensitive_tags`（T44，认标签时不改大小写的那些）。未登录是 `null` | `boot()`；`api()` 收到 401 时清空；`Categories` 保存后刷新 |
| `cleanup` | 当前页面的清理函数数组 | 各组件 push，`route()` 清空 |
| `open` | 开着的对话框和编辑抽屉各自的关闭函数（T82） | `dialog()`（不是 `sticky` 的）、`editDrawer()` 开的时候加、关的时候删；`route()` 逐个调 |
| `unsaved` | 一个个“现在有没有没保存的东西”的函数（T77），关页面、刷新前问一句 | 编辑抽屉、输入框 |
| `share` | 分享带进来的 `{title, text, url, files}` | `readShare()` 写，`takeShare()` 取走并清空 |
| `installPrompt` | 浏览器的 `beforeinstallprompt` 事件 | 全局监听写，`mobileHelp()` 用 |
| `mini` | 地址带 `?mini=1`：扩展调出的小窗口（第 8.2 节 M6）。为真时 `<html>` 加类 `mini` | 页面加载时读一次，之后换路由不丢 |

模块级的另外四个变量属于保险箱：`vaultLib`、`vaultKeys`、`vaultTimer`、`vaultUntil`（自动上锁的时刻，头像菜单用它显示倒计时）（第 4 节）。相关列表的缓存 `relCache` 也是模块级的（第 2.10 节）。其余状态都是各组件函数里的局部变量（闭包），随 `route()` 重建而丢失。

权限判断用 `can(scope)`：`read < write < admin`。它只决定界面显示什么，真正的权限检查在服务器。

### 1.7 `api()`、错误处理、提示条

```js
async function api(method, path, body, idem, signal)
```

`signal`（T83）是 `AbortController` 的信号：主页的查找用它，查找还在路上时改了条件再按回车，前一次被取消（`findCtl.abort()`），按现在的条件重新找；
被取消的那一次不画结果、不报错。

打磨时加的几个统一写法（T83），新的视图照着用：

- `failNote(e, retry)`：读取失败时的那一条，说原因，带“重试”按钮。后台各页读不出来时都用它，不要只写一句原因。
- `trapTab(e, root)`：把 Tab 圈在 `root` 里。对话框、登录框、编辑抽屉的 `keydown` 里调它；关掉之后焦点回到打开之前的元素上。
- `askSecret` 的输入框：回车跳到下一格，最后一格回车等于点“确定”。
- 后台“全部内容”：筛选（状态、类型、分类、搜索词）变了就 `picked.clear()`；`paneDirty()` 说右栏里有没有没保存的修改，有的话重读列表不重画右栏。
- 表头排序的 `th.sortable` 有 `tabindex` 和 `aria-sort`，Enter、空格和点一下一样。
- 看得见的输入框都要有名字（`<label>`、`aria-label`、`title` 或提示文字）：`tests/e2e/admin.js` 的 `t83` 会逐页扫。
- 界面上的状态用中文（“待确认”“已入库”），不出现 `review`、`archived`、`write` 这类内部名字；服务端拼提示时用 `store.status_label`。

- `fetch(path, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-KB-Request': '1' }, body })`。
  `X-KB-Request: 1` 是服务器对“用登录会话发起的非 GET 请求”和“登录请求”的硬性要求（`Handler._auth`），少了会 403“请求来源不被接受”。**不要绕过 `api()` 直接 `fetch`。**
- 网络错误 → `Error('连不上服务器，请检查网络')`。
- 响应体按 JSON 解析，解析失败当作 `{}`。
- 状态码 401、路径不是 `/v1/session`、且 `state.me` 有值：清空 `state.me`，`route()` 重画，并弹出 `loginDialog()`。
- 非 2xx：抛 `Error(data.error || '请求失败（状态码）')`，并挂上 `status`。

错误展示的三种约定：

| 场景 | 做法 |
|---|---|
| 用户点了按钮、操作失败 | `catch (e) { fail(e); }` → 红色提示条 |
| 一块内容加载失败 | 在那一块里放 `h('div', { class: 'banner bad' }, e.message)` |
| 附加信息（角标数字、待处理条数） | `.catch(() => {})` 静默 |

`toast(msg, bad, action)`：往 `#toasts` 追加 `.toast`。普通的 4 秒后移除；错误的、带按钮的（`action = {label, run}`，例如“撤销”“去看看”）8 秒后移除；鼠标停在上面或焦点在里面时不消失。`fail(e)` 等于 `toast(e.message, true)`。

对话框：`dialog(title, body, buttons, opts)` 返回 Promise，按钮的 `value` 是结果（按钮带 `keep` 时点了不关，调 `keep(btns)`）；点遮罩或按 Esc 得到 `null`。`opts`：`autoCloseMs` 到时自动关（得到 `null`；第 4 个参数只传数字时就是它）、`sticky` 点遮罩和按 Esc 不关、`wide` 宽版、`cls` 额外的类、`noFocus` 不把焦点放进输入框。默认焦点：正文里有输入框时落在第一个输入框；否则有破坏性按钮（`danger`）时落在“取消”上，误按 Enter 不会执行；再否则落在最后一个按钮上。关掉后焦点回到打开前的元素。`confirmBox(title, text, okLabel, danger)` 是它的两键封装，返回 `true`/`false`/`null`。
不要用浏览器原生的 `alert`/`confirm`/`prompt`。

登录：`loginDialog()` 把令牌 `POST /v1/session {token}`，成功后 `boot()`。服务器回的是 HttpOnly Cookie，前端拿不到也不保存令牌。退出：`DELETE /v1/session`。

---

## 2. 文件结构：`app.js` 逐函数

> 这一节不写行号，**按函数名找**（在 `app.js` 里搜 `function 名字` 或 `const 名字`）。小节大致按文件里的先后排。0.6.0 加的函数列在 2.10；命令表和几个纯函数在 `kb/web/rules.js`（10.1），表里注明了。

“接口”一栏只列该函数直接调用的。

### 2.1 常量

| 名字 | 内容 |
|---|---|
| `$app` | `#app` 元素 |
| `state` | 见 1.6 |
| `STATUS` | 状态 → `[中文, 徽标样式类]`：`archived` 已入库/ok、`review` 待确认/warn、`failed` 失败/bad、`blocked_private` 私密未处理/private、`blocked_sensitive` 已拦下/warn、`removed`、`unchanged` 已存在、`duplicate` 内容重复、`gone` 已失效/bad、`rejected` 已丢弃、`queued` 排队中、`running` 处理中/info、`done` 完成/ok |
| `KIND` | 类型 → 中文：web/html 网页、pdf、image 图片、docx Word、txt 文本、md 笔记、repo 开源、collection 清单、memo 备忘、link 网址 |
| `ICON` | 图标名 → SVG 路径片段（24 格），和 `design/build/lib.mjs` 是同一套（`tests/test_frontend_static.py` 核对）。例如 `search`、`plus`、`x`、`edit`、`lock`、`trash`；全部名字看常量本身 |
| `CMD_ICON` | 命令名 → 图标名，命令菜单和快捷入口用 |

### 2.2 基础工具

| 函数 | 职责 | 接口 |
|---|---|---|
| `h(tag, attrs, ...kids)` | 建 DOM，见 1.2 | — |
| `icon(name, cls)` | 建一个 `<svg class="i" aria-hidden="true">`，路径取自 `ICON`；第二个参数是尺寸类（`s14`、`s16`、`s24`） | — |
| `brandMark(size)` | 图形标：蓝底圆角方块里的 p（后台侧栏和顶栏的品牌） | — |
| `badge(status)` | 状态徽标；`running` 用转圈，其余用圆点 | — |
| `api(method, path, body)` | 见 1.7 | 任意 |
| `toast(msg, bad, action)`、`fail(e)` | 提示条，见 1.7 | — |
| `localInput(ts)` | 时间戳 → `datetime-local` 输入框要的本地时间字符串 | — |
| `dueText(ts)` | “今天/明天/后天/昨天/MM-DD 周X HH:MM” | — |
| `fmtTime(ts)` | “刚刚 / N 分钟前 / N 小时前 / YYYY-MM-DD HH:MM” | — |
| `can(scope)` | 当前令牌够不够这个等级 | — |
| `dialog(title, body, buttons, opts)` | 模态对话框（Promise），见 1.7 | — |
| `confirmBox(title, text, okLabel, danger)` | 确认框 | — |
| `catSelect(value, firstLabel)` | 分类下拉框（排除 `_collections`，“仅本地”的分类名后加标注） | — |

### 2.3 Markdown 渲染

| 函数 | 职责 |
|---|---|
| `inline(text)` | 行内：`` `代码` ``、`**粗体**`、`[文字](http…)`、裸 `http(s)://` 链接。链接一律 `target=_blank rel="noopener noreferrer"`，只认 http/https |
| `md(text)` | 块级：开头的 `---` 元数据折叠进 `<details>`“文档信息”；围栏代码块（``` 或 ~~~）原样进 `<pre><code>`；标题（最多渲染到 h4）、分隔线、引用、表格、列表、段落；整行 HTML 注释跳过。**不解析 HTML**，原文里的标签按文本显示 |

### 2.4 登录、主题、头像

| 函数 | 职责 | 主要状态 | 接口 |
|---|---|---|---|
| `loginDialog()` | 登录卡片；带一个隐藏的 `username=kb` 输入框，让密码管理器能保存令牌 | — | `POST /v1/session` |
| `THEMES`、`applyTheme(t)` | 见 1.4 | `localStorage['kb-theme']` | — |
| `shortcutsHelp()` | “快捷键和命令”对话框 | — | — |
| `ADMIN_MIN_WIDTH` | 1000 | — | — |
| `Avatar()` | 未登录时是“登录”按钮；登录后是头像 + 菜单：设备名和权限；“待处理”和数字（有待处理时才有，管理员在宽窗口里点了进 `#/admin/pending`）；“立即锁上保险箱”和“M:SS 后自动锁”的倒计时（保险箱解锁着时才有，菜单开着时每秒更新）；外观（三个按钮，1.4）；手机使用；快捷键和命令（窗口宽于 640 px 时才有）；进入管理/回到主页；退出登录。有待处理内容时头像上出红点 | 菜单开合 | `GET /v1/status`（write 以上）、`DELETE /v1/session` |
| `Topbar(inAdmin)` | 顶栏。主页只有右侧头像 | — | — |

### 2.5 手机使用

| 函数 | 职责 |
|---|---|
| `copyBox(text, label)` | 一段可复制的文本 + 复制按钮；剪贴板不可用时选中文本让用户手动复制 |
| `mobileHelp()` | “在手机上使用”对话框：安卓安装、iOS 快捷指令和书签（第 7.4 节）、非 HTTPS 警告 |
| `beforeinstallprompt` 监听 | 存下事件，供“安装到这台设备”按钮用 |

### 2.6 主页

外层常量和保险箱辅助：

| 名字 | 职责 | 接口 |
|---|---|---|
| `URL_RE`、`REPO_RE` | 取链接；判断是不是 GitHub 仓库地址 | — |
| `CMDS` | 命令表，第 3.3 节。在 `rules.js` 里 | — |
| `vaultLib`、`vaultKeys`、`vaultTimer`、`vaultUntil`、`VAULT_IDLE` | 保险箱模块状态，第 4 节 | — |
| `loadVault()` | 按需加载 `/sodium.js`、`/vault.js` | 静态文件 |
| `lockVault()` | 丢掉内存里的密钥 | — |
| `armVault()` | 重新计 5 分钟，到点上锁（T58） | — |
| `askSecret(title, help, fields, okLabel)` | 带若干输入框的对话框，返回各框的值或 `null` | — |
| `unlockVault()` | 输主密码、解出密钥（仅 `web_unlock` 开时走到） | `GET /v1/vault?keys=1` |
| `createVault()` | 设主密码、建保险箱、显示恢复码 | `POST /v1/vault/init` |
| `findCmd(word)` | 按名字或别名找命令。在 `rules.js` 里 | — |

`Home()` 内部的函数（都是闭包，共享第 3.1 节的状态）：

| 函数 | 职责 | 接口 |
|---|---|---|
| `cats()` | 可选分类（排除 `_collections`） | — |
| `fillCats()` | 填两个分类下拉框（筛选的、添加的） | — |
| `drawChips()` | 画输入框里的命令小块（`/导入`、`/待看`、`/命令`、`/分类`、`#标签`），并同步几个控件的值 | — |
| `setMode(on)` | 切换查找/添加，第 3.2 节 | — |
| `setBig(on)`、`grow()` | 输入框展开成大框；按内容自动增高（24–192 px） | — |
| `parse()` | 把输入拆成 `{urls, rest, text}` | — |
| `detect(p)` | 识别内容类型，第 3.4 节 | — |
| `update()` | 根据当前状态重算所有显隐、提示文字、按钮可用性。任何状态变化后都要调它 | `GET /v1/vault`（识别为加密时一次） |
| `addFiles(list, fromDir)` | 接收文件（选择、拖入、粘贴、分享），做数量、大小、后缀检查 | — |
| `scheduleRemind(text)` | 防抖 250 ms 让服务器解析提醒时间 | `POST /v1/reminders/parse` |
| `Remind(r, refresh)` | 提醒列表里的一行：完成/恢复、推迟、删除 | `POST /v1/reminders/<id>` |
| `doReminders(q, all)` | `/提醒` 列表 | `GET /v1/reminders` |
| `doVault(q)` | `/加密` 列表：查看、改名称、删除、锁上 | `GET /v1/vault`、`GET /v1/vault/items`、`GET/POST/DELETE /v1/vault/items/<id>` |
| `loadDue()` | 到期提醒：角标数字、搜索框下的列表、页面标题前缀 `(N) ` | `GET /v1/reminders?which=due` |
| `schedulePreview(p, kind)` | 防抖 400 ms 的导入预览 | `POST /v1/import/preview` |
| `b64(file)` | 文件 → Base64（`FileReader.readAsDataURL`） | — |
| `reset()` | 清空输入和所有添加设置 | — |
| `menu()`、`closeMenu()`、`pick(item, rest)`、`inlineCmd()` | 斜杠菜单，第 3.10 节 | — |
| `tagMenu(w)`、`inlineTag()`、`addTag(name)`、`addScope(kind, names)`、`byTag(name)`、`tagEmpty(res, q, T, both, names, ST)` | 按标签查找（T40，第 3.7a 节）：标签菜单、`#词 ` 加空格选中、加一个标签小块（T46）、点一个标签就列出、带标签没有结果时的空状态 | `GET /v1/tags` |
| `rerun()` | 筛选条件变了：已经搜过就重新搜 | — |
| `submit()` | 回车/点按钮的总入口，分发到 `doAdd`、`doReminders`、`doVault`、`doRecent`、`doRepos`、`doReview`、`doLinks` 或查找（3.7） | `POST /v1/find` |
| `doRecent(q, byFilter)` | `/最近`、`/待看` 和“只选了类型或分类”的列表 | `GET /v1/recent` |
| `Result(r, isPrivate)` | 一条结果，第 3.8 节 | `GET /v1/docs/<引用>`、`POST /v1/items/<id>/edit` |
| `doAdd()` | 提交，第 3.6 节 | `/v1/add`、`/v1/vault*`、`/v1/reminders` |
| `takeShare()` | 处理分享进来的内容，第 3.12 节 | Cache API |
| `drawQuick()` | 输入框下面的快捷按钮；“待看”的数字来自 `state.me.counts.later`，“提醒”的来自到期列表（`dueCount`） | — |
| `refreshCounts()` | 重新取各种数量和分类，然后重画快捷按钮、回顾入口、分类下拉框。添加完成后调；别处改了数量时发 `kb-counts` 事件触发它 | `GET /v1/me` |

### 2.7 编辑、任务进度

| 函数 | 职责 | 接口 |
|---|---|---|
| `editDrawer(id, onDone)` | 右侧编辑抽屉，第 3.9 节 | `GET /v1/items/<id>`、`POST /v1/items/<id>/edit`、`DELETE /v1/items/<id>` |
| `srcName(s)` | 来源的显示名：网址原样，文件取文件名 | — |
| `taskRows(tasks)` | 把任务及其结果画成若干 `.task` 行：状态徽标、标题、分类/仅本地处理/来源、原因、错误、被拦下时的处理按钮 | — |
| `tasksCard(tasks, done, total)` | 一张处理卡片：标题行写“正在处理 N / M”或“处理完成”和各状态的个数，没完成时带进度条，下面是 `taskRows()` | — |
| `heldActions(r, base, onDone)` | 被拦下的内容：一句“还没有发给任何模型。”和原因，命中的片段一行一个，然后四个按钮：不外发仅本地处理（`local`）、打码后继续（`redact`）、是误报原样处理（`allow`，要二次确认）、丢弃（`reject`，要二次确认）。`r` 是这一条结果（用它的 `id` 和 `reasons`），`base` 是 `/v1/items/` 或 `/v1/admin/items/` | `POST <base><id>/release` |
| `watchJob(job, out)` | 每 1.2 秒轮询任务（出错后 4 秒重试），画处理卡片；完成后在下面加几条横幅（3.6）；离开页面时停止 | `GET /v1/jobs/<job>` |

### 2.8 管理后台

| 函数 | 职责 | 接口 |
|---|---|---|
| `TABS` | 侧栏：概览、待处理、全部内容、标签、分类、后台任务、查询统计、访问令牌、系统、回收站 | — |
| `Admin(tab, param, query)` | 外壳：左侧导航 + 右侧内容；导航上的数字（待处理、标签、分类、回收站，5.1） | `GET /v1/admin/overview` |
| `qmdLine(q)`、`modelLine(m)`、`syncLine(o)` | 把状态对象写成一行文字/徽标 | — |
| `dailyChart(daily)` | 最近 14 天入库/查找的柱状图（纯 div，高度用 `style`） | — |
| `Overview(page)` | 概览 | `GET /v1/admin/overview` |
| `Tasks(page)` | 后台任务 | `GET /v1/admin/queue` |
| `Stats(page)` | 查询统计 | `GET /v1/admin/stats?days=` |
| `Items(page, status, q)` | 待处理 / 全部内容，含内部的 `drawBulk`、`drawSeg`、`load`、`toggle`、`archivedActions` | `/v1/admin/items…` |
| `cats0(name)` | 名字是不是一个已有分类 | — |
| `Tokens(page)` | 访问令牌 | `GET/POST /v1/admin/tokens`、`DELETE /v1/admin/tokens/<name>` |
| `Tags(page)` | 标签页（第 8 节 N1–N7） | `GET /v1/tags`、`/v1/admin/tags/…` |
| `Categories(page)` | 分类表 | `GET/PUT /v1/admin/settings`、`GET /v1/admin/overview`、`GET /v1/me` |
| `System(page)` | 系统 | `GET/PUT /v1/admin/settings`、`GET /v1/admin/overview`、`POST /v1/admin/actions/<name>` |

### 2.9 路由和启动

| 函数 | 职责 |
|---|---|
| `route()` | 见 1.5 |
| `readShare()` | 读 `?share=1` 的参数到 `state.share`，清地址栏 |
| `boot()` | `GET /v1/me` → `state.me`（失败则 `null`）→ `route()` |
| 文件末尾 | 注册 `hashchange`；`readShare()`；安全上下文里注册 `/sw.js`；`boot()` |

---

### 2.10 0.6.0 加的函数

外层（不在 `Home()` 里）：

| 函数 | 职责 | 接口 |
|---|---|---|
| `banner(cls, body, btn)` | 面板里的一条横幅（`.banner` 加 `cls`）；`Home()` 里名字 `note` 是备注输入框，所以横幅一律用它 | — |
| `newIdem()` | 生成一个 `Idempotency-Key`（`crypto.randomUUID()`，没有时用时间加随机数） | — |
| `api(method, path, body, idem)` | 第 4 个参数有值时作为 `Idempotency-Key` 请求头发出（1.7） | — |
| `goneToast(res, okMsg, after)` | 删除成功后的提示条。返回里有 `trashed` 时带“撤销”按钮，8 秒内点了就放回去并调 `after` | `POST /v1/items/<id>/restore` |
| `originLink(r)`〔T56〕 | 图片的来源页面：“来自 <页面标题或网址>”，截到 60 字。`origin_url` 是 http/https 时是新窗口打开的链接（`rel="noopener noreferrer"`），否则只是文字。查找结果的元信息行和后台条目详情用 | — |
| `hostOf(u)` | 网址的主机名，去掉开头的 `www.`；不是网址时是空字符串 | — |
| `cnDate(s)` | 日期的中文写法：今年的“12 月 6 日”，别的年份“2025 年 3 月 14 日”。排行、网址列表、相关列表、回顾里的日期都用它 | — |
| `fmtStars(n)` | 星标数：不到一千原样，往上写成 `1.2k`、`12k`。在 `rules.js` 里 | — |
| `relatedFor(id)` | 取一篇文档的相关列表，出错时当作没有 | `GET /v1/items/<id>/related` |
| `relatedList(items)` | 把相关列表画成若干行：标题、类型小块（`KIND`）、理由、日期 | — |
| `Trash(page)` | 后台“回收站”页：筛选、放回去、彻底删除、清空（都要确认） | `GET /v1/admin/trash`、`POST /v1/items/<id>/restore`、`DELETE /v1/admin/trash[/<id>]` |

`Home()` 内部：

| 函数 | 职责 | 接口 |
|---|---|---|
| `doRepos(q)` | `/排行`：标题行、排序和语言筛选、带序号的行 | `GET /v1/repos` |
| `doLinks(q, domain)` | `/网址 词`：逐条列出、网站小块筛选；这时把类型和分类那一行筛选藏起来（`inLinkList`） | `GET /v1/links` |
| `doReview(q)` | `/回顾`：三个数字卡片、待看、三篇旧收藏和“换一批”；7 天和 30 天切换 | `GET /v1/review` |
| `drawWeekline()` | 空闲主页的一行回顾入口；点开或关掉后记在 `localStorage['kb-review-seen']`，同一周不再出现 | `GET /v1/me` 的 `counts` |
| `update()` 里新增的两段 | 识别为备忘或笔记且 `secretHint(text)` 有值时出“改为加密”横幅；提醒时间已过（`in_past`）时出三个改法 | `POST /v1/reminders/parse` |

`taskRows()` 在状态变成 `archived` 的行下面加“库里相关的 N 篇”（一批最多给前 10 条请求）；`Result()` 的阅读区在正文下面加“库里相关的”。

## 3. 主页 `Home()`

一个输入框做两件事：默认是**查找**，点左边的加号（或 Ctrl+I）变成**添加**。

DOM 结构（`stage` 是 `<main class="stage">`，没搜过、没展开设置、没有输出时带 `home` 类，把 logo 和输入框放到页面中上部）：

```
stage
├─ h1.logo
├─ .sbox（box）   dirInput  plus  .sfield[ chipsEl  ta ]  goBtn  slash  fileInput
├─ .quick         快捷按钮
├─ .duebox        到期的提醒
├─ .filters       查找后的筛选
├─ .setup         添加设置
└─ .out           结果 / 进度（aria-live=polite）
```

### 3.1 状态变量

| 变量 | 初值 | 含义 |
|---|---|---|
| `files` | `[]` | 待上传的 `File` 列表（最多 500 个） |
| `add` | `false` | 是否在添加模式 |
| `busy` | `false` | 正在请求。`submit()` 开头遇到它就返回，“添加”按钮禁用 |
| `big` | `false` | 输入框是否展开成大框（文本框最低 300px） |
| `rTimer`、`rKey` | `0`、`''` | 提醒时间解析的防抖定时器，和上次送去解析的文本 |
| `rEdited` | `false` | 用户手动改过提醒的时间或重复方式。改过之后服务器的解析结果不再覆盖这两个框 |
| `cmd` | `null` | 当前选中的命令（`CMDS` 里的一行）。`待看` 和 `导入` 不存这里 |
| `cat` | `''` | 当前选中的分类名 |
| `findTags` | `[]` | 查找时的标签小块（T40；T46 起可以有几个，要同时带，最多 5 个）。进添加模式、`reset()` 时清掉 |
| `findAny`、`findNot` | `[]` | 〔T64〕“带其中任何一个”的那一个小块里的标签（至少两个）、“不带”的小块。和 `findTags` 一起清；三种小块加起来最多 5 个（`chipCount()`）。`listable()`：有要带的或“或”的小块，不带词也能列出 |
| `tagItems`、`tagKey`、`tagTimer` | `[]`、`null`、`0` | 标签菜单最近一次取到的候选、它们是为哪个词取的、取候选的防抖定时器 |
| `later` | `false` | `/待看` 标记 |
| `imp` | `false` | `/导入` 标记（只在添加模式有意义；退出添加模式时清掉） |
| `pvTimer`、`pvKey` | `0`、`''` | 导入预览的防抖定时器和上次的输入指纹 |
| `noteEdited` | `false` | 用户手动改过备注。没改过时备注跟着“链接以外的文字”自动填 |
| `tagsEdited` | `false` | 用户手动改过标签框。没改过时，一行网址旁边认出的标签预填进标签框 |
| `searched` | `false` | 是否已经出过一次列表（查找、最近、提醒、保险箱）。决定筛选条和快捷按钮的显隐 |
| `menuSel`、`menuItems` | `0`、`[]` | 斜杠菜单里选中的序号和可选项 |
| `vState` | `null` | 保险箱状态的缓存：`null` 没取过；`{}` 正在取；`GET /v1/vault` 的结果；或 `{error}`。`reset()` 时清掉 |

控件上还有一些“状态”直接存在 DOM 里：`fTrust`、`fDays`、`fSort`、`fDeep`、`fPriv`（筛选）；`tags`、`note`、`priv`、`topic`、`vLabel`、`rDue`、`rRecur`（添加设置）。

### 3.2 模式切换 `setMode(on)`

- `on` 且未登录 → 弹登录框，不切换。`on` 且没有写权限 → 提示“这个令牌只有读权限，不能添加”，不切换。
- 切换时：`.sbox` 加/去 `add` 类（加号旋转 45° 变成叉、边框变强调色）；占位文字换成“粘贴链接、写点什么，或拖入文件”/“搜索，或输入 / 使用命令”；右侧按钮从“搜索”变成“展开输入框”。
- 退出添加：收起大框、清空 `files`、`imp = false`。**不清**输入文字、`cmd`、`cat`、`later`。
- 进入添加：`searched = false`，清空输出区。
- 最后 `update()` 并聚焦输入框。

右侧按钮 `goBtn`：查找模式下是“搜索”（等于回车）；添加模式下是“展开/收起输入框”，提交用下方的“添加”按钮或 Ctrl+Enter。

### 3.3 命令表 `CMDS`

每行是 `[名字, 别名(空格分隔), 查找时的说明, 添加时的说明, 查找时的类型, 是否可用, 只能在查找时用]`。第 6 项现在都是 `true`；第 7 项 `findOnly` 只有排行、回顾为真。表在 `rules.js` 里（10.1），名字和别名以 `tests/vectors/commands.json` 的 `table` 为准。
“查找时的类型”是发给 `/v1/find` 的 `type` 和 `/v1/recent` 的 `type`；为空表示这个命令不是类型筛选。

| 命令 | 别名 | 类型 | 查找模式（没点加号） | 添加模式（点了加号） |
|---|---|---|---|---|
| `/开源` | ky github repo g | `repo` | 有词：`POST /v1/find` 带 `type=repo`。没词：按时间列出这一类（`doRecent('', true)`） | 只取 GitHub 仓库地址，其余链接跳过；`POST /v1/add {urls}` |
| `/网页` | wy web article w | `web` | 同上，`type=web`（`/v1/recent` 里对应 web、html 两种） | 文字里的每个链接都抓全文 |
| `/网址` | wz url link u | `link` | 有词（且没有标签小块）：`doLinks(q)` 逐条列出网址（第 10.2 节 P2）。没词：按时间列出这一类（`/v1/recent` 里对应 link、collection） | 只存链接：每行一条，`POST /v1/add {bookmark: true, links}`；出现“主题”输入框 |
| `/笔记` | bj note doc b | `md` | 同上，`type=md`（`/v1/recent` 里对应 md、txt） | 整段文字存成一个 `.md` 文件上传，里面的链接不抓 |
| `/备忘` | bw memo m | `memo` | 同上，`type=memo`。备忘只有在这里显式指定类型才搜得到 | 原样存，`POST /v1/add {memo}`，不经过模型 |
| `/提醒` | tx remind t | — | `doReminders(q, !!q)`：没词列未完成的，有词在全部提醒里找 | 存一条提醒；出现时间和重复两个框 |
| `/待看` | dk later d | — | 置 `later = true`，`doRecent(q)`：没词列未读（先存的在前），有词在未读和已读里找 | 置 `later = true`：存的同时放进待看队列；没有别的命令时，文字识别为备忘 |
| `/加密` | jm enc secret j | — | `doVault(q)`：按名称找 | 在本页加密后存入保险箱；出现“名称”输入框 |
| `/导入` | dr import i | — | 不能用：菜单里置灰，写“只能在添加时用：先点左边的加号”（`commandBlocked()`）；直接敲 `/导入 ` 时提示“导入只能在添加时用：先点左边的加号” | 置 `imp = true`：文字里的每个链接都处理（不受“旁边文字少于 40 字”的限制）、出现“选择文件夹”、显示导入预览 |
| `/最近` | zj recent z | — | `doRecent(q)`：纯数字（1–3 位）是最近几天，其他文字在标题和来源里找 | 不能用：菜单里置灰，写“只能在查找时用”；直接敲 `/最近 ` 时提示 `“最近”只能在查找时用` |
| `/排行` | ph top rank p | — | `doRepos(q)`：收藏的开源项目按星标数排（第 10.2 节 P1） | 不能用，同 `/最近` |
| `/回顾` | hg review h | — | `doReview(q)`：这段时间存了什么、哪些还没看（第 10.2 节 P5） | 不能用，同 `/最近` |

分类也在同一个菜单里：选中后置 `cat`。查找时作为 `category` 筛选，添加时作为指定分类。

命令和分类可以叠加：`later`、`imp`、一个 `cmd`、一个 `cat` 可以同时存在，输入框里各显示一个小块，点小块上的叉或在空输入框里按退格逐个去掉（退格的顺序：标签 → 分类 → 命令 → 待看 → 导入）。查找时还可以有几个标签小块 `findTags`（第 3.7a 节），退格先去掉最后一个。

输入框下面的快捷按钮（`.quick`，登录后才有；库是空的时换成一句引导）：`QUICK` 里的五个——最近、开源、待看、提醒、加密，各带一个图标（`CMD_ICON`）。点了先清掉标签小块；“待看”置 `later`，其余置 `cmd`；然后“开源”走 `doRecent('', true)`，其余四个走 `submit()`。“待看”“提醒”后面有数字（`state.me.counts.later`、`dueCount`；大于 0 才显示，超过 99 写“99+”），由 `drawQuick()` 画。

### 3.4 内容识别 `detect(p)`

`p = parse()`：
- `urls`：`URL_RE` 匹配到的所有链接，去掉结尾的 `.,;:!?)]`，去重。
- `rest`：去掉链接后的文字，各行去空白后用空格连起来。
- `text`：整个输入去首尾空白。

判定表（**从上到下，命中即返回**）：

| # | 条件 | 结果 |
|---|---|---|
| 1 | `cmd` 是 开源、网页、网址、笔记、备忘、提醒、加密 之一 | 就是这个命令 |
| 2 | 没有文字，有文件 | `文件` |
| 3 | 没有文字，没有文件 | `''`（设置区里显示为“文件”） |
| 4 | `imp` 为真，且有链接 | 链接全部是 GitHub 仓库地址 → `开源`，否则 `网页` |
| 5 | 有链接，且链接以外的文字少于 40 个字符 | 同上：`开源` 或 `网页` |
| 6 | `later` 为真 | `备忘` |
| 7 | 文字不超过 120 个字符且没有换行 | `备忘` |
| 8 | 其他 | `笔记` |

第 4、5 行里“全部是仓库地址”用 `REPO_RE`（`https?://(www.)?github.com/<owner>/<repo>`）。
设置区的“识别为”下拉框显示识别结果；用户改它等于选了对应的命令（置 `cmd`），选“文件”等于清掉 `cmd`。

### 3.5 添加设置区的显隐

设置区整体（`.setup`）：添加模式下，有文字、或有文件、或 `imp` 为真时显示。

| 行 / 控件 | 网页 | 开源 | 网址 | 笔记 | 备忘 | 提醒 | 加密 | 文件 |
|---|---|---|---|---|---|---|---|---|
| “识别为”下拉框、提示文字 `kindHint` | 显 | 显 | 显 | 显 | 显 | 显 | 显 | 显 |
| “选择文件”按钮 `pickBtn` | 显 | 显 | 显 | 显 | 显 | 隐 | 隐 | 显 |
| “选择文件夹”按钮 `dirBtn` | 仅 `imp` 为真时显示（与类型无关） |||||||| 
| 文件小块 `fileChips` | 有文件就显示 ||||||||
| 导入预览 `preview` | 由 `schedulePreview()` 决定（见下） ||||||||
| 提醒行 `remindRow`（时间、重复、提示） | 隐 | 隐 | 隐 | 隐 | 隐 | **显** | 隐 | 隐 |
| 保险箱行 `vaultRow`（名称、提示） | 隐 | 隐 | 隐 | 隐 | 隐 | 隐 | **显** | 隐 |
| 选项行 `optRow` 整行 | 显 | 显 | 显 | 显 | 显 | 隐 | 隐 | 显 |
| └ 分类 `catRow` | 显 | 显 | 隐 | 显 | 隐 | — | — | 显 |
| └ 主题 `topicRow` | 隐 | 隐 | **显** | 隐 | 隐 | — | — | 隐 |
| └ 标签 `tags` | 显 | 显 | 显 | 显 | 显 | — | — | 显 |
| └ 备注 `noteRow` | 显 | 显 | 显 | 隐 | 隐 | — | — | 显 |
| “私密（只交给本地模型）” `privRow` | 显 | 显 | 隐 | 显 | 隐 | 隐 | 隐 | 显 |
| “待看” `laterRow` | 显 | 显 | 显 | 显 | 显 | 隐 | 隐 | 显 |
| 取消、添加按钮 | 显 | 显 | 显 | 显 | 显 | 显 | 显 | 显 |

代码里的写法：`direct = 备忘 || 网址 || 提醒 || 加密`，`catRow`、`privRow` 在 `direct` 时隐藏。
“网址”的标签（F5 已修，T13）：每行网址前后的短词和 `#词` 认成这一行的标签（`parseLinkLine()` 里用 `splitTags()`，04 的 7.3）。只有一行时，认出的标签预填进标签框（`tagsEdited` 为假时），下面一行灰字“从网址旁边的文字里认出来的，可以改”（`.taghint`），提交时以标签框为准。几行时各行带各自的标签，标签框里填的加给全部网址，灰字写“N 行自带标签，各存各的；这里填的加给全部网址”，这时备注行藏起来。

提示文字 `kindHint`（用 ` · ` 连接）：

| 识别结果 | 内容 |
|---|---|
| 开源 | “N 个项目”；有非仓库链接时加“另有 M 个不是项目地址，会跳过” |
| 网页 | 一个链接时显示域名，多个时“N 个链接” |
| 笔记 | “N 字”；有链接时加“里面的链接原样保留、不抓取” |
| 备忘 | “N 字，原样保存，不交给模型” |
| 网址 | “N 个网址，只存链接不抓全文” / “从文件里取网址…” / “还没有网址” |
| 加密 | “在这台设备上加密，服务器只存密文；不交给模型，Agent 查不到” |
| 提醒 | “不进知识库，Agent 查不到” |
| 任何 | 有文件时加“N 个文件” |
| `imp` 且什么都没有 | “拖入或选择：链接清单（txt）、浏览器书签（html）、一批文档或整个文件夹” |

保险箱行的提示 `vHint`（按顺序取第一个成立的）：不是安全上下文 → “页面不是通过 HTTPS 或 localhost 打开的，不能加密”；取状态出错 → 错误文字；还没有保险箱 → `web_unlock` 开时“点‘添加’时先设主密码”，关时“先在浏览器扩展里建，或在命令行运行 kb vault init”；否则“名称是明文，靠它搜索——别把密码本身写进名称”。

备注自动填：`noteEdited` 为假时，笔记和备忘清空备注；网址只有一行时填这一行网址后面的说明，几行时清空；其余类型把 `rest` 的前 500 个字符填进备注。

“添加”按钮禁用的条件（任一成立）：
- `busy`；
- 开源：没有仓库地址也没有文件；
- 网址：没有链接也没有文件；
- 提醒：没有文字或没有时间；
- 加密：没有文字、没有名称、不是安全上下文、保险箱状态还没取到、或者还没有保险箱且 `web_unlock` 关着。

导入预览 `schedulePreview(p, kind)`：对象是文件里的清单类文件（`.txt .text .html .htm .url .urls .list`，小于 8 MB）加上（`imp` 或识别为网址时）输入里的链接。没有清单文件、也不是“导入且链接多于 1 个”时不显示。超过 2000 个链接只提示拆分，不请求。否则 `POST /v1/import/preview {urls}`，显示“共 N 个链接，其中 M 个已经在库里”，并根据是否有浏览器书签文件（内容含 `NETSCAPE-Bookmark-file`）补一句后续会怎么处理。

文件检查 `addFiles()`：单个不超过 `state.me.max_upload_mb`（默认 30）MB；不能是空文件；同名同大小去重；总数 500 封顶。来自“选择文件夹”的还要过后缀白名单 `OK_EXT`（md markdown txt text pdf docx htm html png jpg jpeg webp gif url urls list）并跳过隐藏文件和隐藏目录。不在添加模式时会自动切过去。

### 3.6 提交流程 `doAdd()`

先算出 `p = parse()`、`kind = detect(p)`，生成一个任务号 `job`（6 个随机字节的十六进制，12 位），以及公共字段：

```js
base = { async: true, job, note: 备注, category: cat, tags: 标签框原文, private: 私密勾选, later }
```

| 识别结果 | 请求 | 字段 | 返回后的处理 |
|---|---|---|---|
| 加密 | `GET /v1/vault` →（没有保险箱且允许时）`createVault()` → `POST /v1/vault/items` | `{ id, wrap: 'seal', wrapped_dek, ct, label }`。内容是输入框原文去掉结尾空白，用服务器给的公钥封好；明文不出现在任何请求里 | 清空输入，显示“已加密存入保险箱：<标签>”。**到此返回**，不走下面的通用流程，附带的文件不会上传 |
| 提醒 | `POST /v1/reminders` | `{ text: p.text, due: 时间框的值换成秒级时间戳或 null, recur, tz_offset: getTimezoneOffset() }` | 清空输入，显示“已设好提醒：…”，`loadDue()`。**到此返回** |
| 备忘 | `POST /v1/add` | `{ memo: p.text, tags, later }` | 同步返回 `results` |
| 网址 | `POST /v1/add` | `{ bookmark: true, topic, links: [{url, title, note, tags}], tags }`。逐行解析（`parseLinkLine()`）：两端的空白和 `- — : ： \|` 去掉；前后的短词和 `#词` 认成这一行的标签（最多 10 个），链接前面剩下的是标题（200 字内），后面剩下的是说明（300 字内）。只有一条时，这一条的标签换成标签框的内容，说明用备注框的内容（备注框空着时用认出的说明），外层 `tags` 是空串；几条时外层 `tags` 是标签框的原文，加给全部网址 | 同步返回 `results` |
| 开源 | `POST /v1/add` | `{ ...base, urls: 仓库地址 }` | 返回 `{job, queued}` |
| 网页 | `POST /v1/add` | `{ ...base, urls: 全部链接 }` | 返回 `{job, queued}` |
| 笔记 | 先把文字做成文件 `笔记-YYYYMMDD-HHMMSS.md` 放到文件列表最前面，再按“文件”处理 | — | — |
| 文件（每个文件一次请求，顺序发送） | `POST /v1/add` | `{ ...base, bookmark: 是否识别为网址, topic, filename, content_b64 }` | 普通文件返回 `{job, queued}`；书签文件、或识别为网址时的清单文件返回 `results` |

通用流程的顺序固定是：备忘 → 网址 → 链接 → 文件。任何一步抛错就停止后面的，已经成功的部分照常显示。

- 什么都没有可提交的：提示“没有可以添加的内容”。
- 全部失败：输出区一条红色横幅“**没有提交成功。**<原因> 输入的内容还在，可以直接再试。”，带“重试”按钮，**不清空输入**。
- 一部分失败：另加一条红色横幅“有一部分没有提交成功。<原因>”。
- 有同步结果（`direct`）：用 `tasksCard(…, true)` 画成一张“处理完成”的卡片；其中有 `archived` 的再加一条“已入库。索引会在约 N 秒后自动更新…”。
- 有排队的：`watchJob(job, jobBox)` 轮询。所有请求共用同一个 `job`，所以一个进度区能看到这次提交的全部任务。
- 最后 `reset()`、收起大框、`refreshCounts()`。

`watchJob` 完成后在处理卡片下面加几条横幅（不用提示条，免得叠在一起又自己消失）：有入库的 → 蓝色“索引会在约 N 秒后自动更新，之后就能搜到。”；有待确认的 → 黄色“有文档需要确认后才会入库。”，管理员多一个按钮“去确认”（`#/admin/pending`）；有私密未处理的 → 本地模型不可用的说明。被拦下的不加横幅：在卡片里那一行的按钮上选处理方式（`heldActions` 调 `/v1/items/<id>/release`）。最后发 `kb-counts` 事件刷新数量。

### 3.7 搜索流程 `submit()`

查找模式下的分发顺序：

1. `busy` → 返回；未登录 → 登录框；在添加模式 → `doAdd()`。
2. 没有列表命令时（`later` 为假，`cmd` 不是 `cmd[4]` 为空的那几个），输入里的 `#词` 都变成标签小块，加在已有的后面（第 3.7a 节）。
3. `cmd` 是提醒 → `doReminders(q, !!q)`。
4. `cmd` 是加密 → `doVault(q)`。
5. `later` 为真或 `cmd` 是最近 → `doRecent(q)`。
6. `cmd` 是排行 → `doRepos(q)`；是回顾 → `doReview(q)`（第 10.2 节）。
7. `cmd` 是网址、有词、没有标签小块 → `doLinks(q)`。
8. 没有词也没有标签小块：有 `cmd` 或 `cat` → `doRecent('', true)`；都没有 → 什么也不做。
9. 否则查找：

```js
POST /v1/find {
  query: q, tag,             // 标签小块（T40），可以没有词：一个时是字符串，几个时是数组（T46）；有“或”“不带”的小块时另带 tag_any、tag_not（T64）
  n: tag && !q ? 50 : 10, category: cat, type: cmd ? cmd[4] : '',
  trust: fTrust.value,       // '' | 'own' | 'external'
  deep: fDeep.checked,       // 语义检索
  private: fPriv.checked ? 'both' : false,   // 含私密；只有 allow_private 的令牌才显示这个勾选框
  days: fDays.value,         // '' | '7' | '30' | '365'
  sort: fSort.value          // '' | 'new'
}
```

结果标题行：“N 条结果 · X 秒 · 关键词/语义检索[ · 含私密]”（`res.mode === 'query'` 表示用了语义检索，包括关键词没有命中后自动退到语义的情况），右边是排序选择框 `fSort`（按相关度 / 新的在前）。没有结果时是空态，给能直接点的下一步：“去掉筛选再找”（有筛选时）、“用语义检索再找一次”（没勾时）、“存一篇进来”（有写权限时）。请求失败时是红色横幅“查找没有成功。”和“重试”。

筛选条 `.filters` 在搜过之后才出现（`cmd` 是提醒、加密、排行、回顾时不出现，在看 `/网址` 的逐条列表时也不出现）：类型、分类、时间、来源、语义检索、含私密。改过的选择框带主色描边（`.on`），这时末尾出现“清除筛选”（清掉类型、分类、时间、来源；`markFilters()`）。任何一个变化都 `rerun()`。排序不在筛选条里，在结果标题行的右边。类型和分类下拉框与命令小块双向同步（`drawChips()`）。

勾了“含私密”时发 `private: 'both'`：普通集合和私密集合各查一次，结果合在一起，私密的结果带“私密”徽标（T0 改的；以前只查私密集合）。接口上 `private: true` 仍然是只查私密。

### 3.7a 按标签查找（T40）

- **标签菜单** `tagMenu(w)`：查找模式下，输入框末尾在打 `#词`（`#` 或全角 `＃` 在开头、空白或逗号顿号分号后面）时打开，和斜杠菜单用同一个 `.slash`，`aria-label` 换成“标签”。候选来自 `GET /v1/tags?q=<词>`（防抖 150 ms；只打了 `#` 时取用得最多的 8 个），名字开头就对上的排前面，其次按篇数，最多 8 个，每个后面“N 篇”。认 `#词` 的两个规则函数在 `rules.js`：`hashTyping(text)`（末尾正在打的词）、`hashTag(text)`（第一个 `#词` 和去掉它之后的文字），用例 `tests/vectors/find_tag.json`。
- **选中** `pick({tag})`：去掉输入框末尾的 `#词`，`addTag(name)` 加一个标签小块“#名字”（T46：以前是换掉；按 `tagNorm` 认出来是同一个的不重复加；满 5 个时提示“最多 5 个标签”）；输入框空了就马上 `submit()`。标签菜单里不列已经选了的。`#词` 后面打空格、菜单里正好有这个名字时等于选中（`inlineTag()`）：先找写法完全相同的，再按 `tagNorm` 找（T44：打 `#react` 选的是 React，不是 ReAct）。输入法组字时（拼音还没上屏，`input` 事件的 `isComposing` 是 true）只更新菜单，不做这个转换，`/命令 ` 也一样；上屏时最后一个 `input` 还算组字中，所以在 `compositionend` 里再看一次（T48；有的输入法组字时用空格分开拼音，以前会被当成选中）。回车时没有列表命令，输入里的 `#词` 都当作标签加上（纯数字的不算；T46 以前只认第一个、而且只在没有标签小块时）。每个小块的叉去掉它自己。
- **和别的小块**：类型命令、分类、筛选行照常叠加。和“最近、待看、提醒、加密、排行、回顾”互斥：选了它们清掉 `findTags`，`addTag` 清掉它们（`later` 和 `cmd[4]` 为空的命令）。有标签时 `/网址 词` 走普通查找。快捷入口、进添加模式、`reset()` 都清掉 `findTags`。占位文字是“回车列出，或输入词筛选”。
- **结果标题行**：`res.mode === 'tag'`（只列出）时是“带标签“X”的 N 篇 · 新的在前[ · 含私密]”，N 到了 50 再加“ · 只列出最新的 50 篇，加上词可以在里面找”，没有排序选择框；带词时原来那行后面加“ · 只在带标签“X”的文档里”。X 是服务器认出的写法（`res.tag_names`，旧服务器只有 `res.tag`）；和小块不同、并且有文档带它时，小块也换成它。几个标签时（T46）X 是“A”“B”，前面的“带标签”写成“同时带标签”。
- **没有结果** `tagEmpty(res, q, T, both, names)`：`tag_docs` 为 0 → 有标签一篇都没有（`tag_missing` 里的第一个）时“没有文档带标签“X””和按钮“把 X 当作词来找”（只去掉这个小块，把名字放回输入框再找）；几个都有、只是没有文档同时带（`tag_missing` 是空数组）时“没有文档同时带这几个标签”，每个小块一个按钮“去掉 #A”（T46）；带词 → “带标签“X”的文档里没有找到”和“只列出带“X”的”“不限标签再找”“用语义检索再找一次”（没勾语义检索时）；只列出却是空的 → “这里没有列出带标签“X”的文档”，有筛选时按钮“去掉筛选再找”（标签留着），没有时说明“备忘不在这里列出，用 /备忘 看；刚存的要等同步之后才有”。
- **带其中任何一个、不带**〔T64〕：`rules.js` 的 `hashTag` 认 `#a|b`（`kind` 是 `any`）和 `-#a`（`not`；`-#a|b` 是两个都不带），竖线和减号的全角写法也认；`hashTyping` 给的是最后一段，所以打到 `#a|` 之后菜单照常列；`hashTail` 说末尾那个词前面有没有减号、竖线前面已经有哪几个。`pick({tag})` 据此调 `addScope('not', …)`、`addScope('any', …)` 或 `addTag`。`addScope`：“或”的小块只有一个，再来的并进去（里面最多 5 个），只有一个标签时就是普通小块；“不带”的每个标签一个小块（类名多一个 `neg`，提示色）。小块写作“#A 或 B”“-#A”。请求里多 `tag_any`、`tag_not`（有才带）；回来没有 `tag_any_names` 说明服务器是旧的，报错并说明。小块的写法照 `tag_names`、`tag_any_names` 换。标题行说范围的那半句：“带标签“A”、并且带“B”或“C”、不带“D”的 N 篇”。只有“不带”的又没有词：不发请求，提示“只有“不带”的标签：再输入一个词，或者加一个要带的标签”。没有结果：“或”里一个都没有时“没有文档带标签“A”或“B””和“去掉”按钮；条件对不上时“没有文档符合这几个标签条件”，每个小块一个“去掉”。退格先去掉“不带”的，再去掉“或”的，最后是要带的。标签菜单底下的说明是“`#a|b` 或 `-#a` 不带”。
- **点一个标签就列出** `byTag(name)`：清掉命令、分类、待看、输入框和别的标签小块，只留这一个，回到页面顶上，`submit()`。用在阅读区的标签行和回顾页的“常用标签”。
- 斜杠菜单底下的按键说明在查找模式多一项“# 按标签找”（手机上按键说明本来就不显示）。

### 3.8 各个列表

**`/最近` 和按类型/分类浏览 `doRecent(q, byFilter)`**

`GET /v1/recent?n=&days=&q=&type=&category=&later=`：`n` 默认 20，指定了天数或在待看里是 50；`q` 是纯数字时作为 `days`，否则作为标题/来源的子串。
普通情况下按添加时间分组显示：今天、昨天、本周（7 天内）、更早。只读令牌只看得到已入库的；没有私密权限的看不到私密的（服务器 `App.recent`）。
没入库的条目（`status !== 'archived'`）标题不可点（`id` 传空），但写权限的令牌仍能编辑（`editId`）。

**`/待看`**

同一个接口，`later=1`（没词：未读，先存的在前）或 `later=all`（有词：未读和已读）。不分组。未读的条目在元信息里有“标为已读”链接（`POST /v1/items/<id>/edit {later: 'done'}`），已读的显示“已读”。

**`/提醒` `doReminders(q, all)`**

`GET /v1/reminders?which=todo|all&q=`。标题行有“包括已完成/只看未完成”切换；没配置推送时注明“到期只在这里提示”。每行（`Remind`）：
- 左边的圆圈：完成 / 恢复（`{action: 'done' | 'undo'}`）。
- 文字、到期时间（过期的标红并写“已到期”）、重复方式。
- “推迟…”下拉框：1 小时后（`{action:'snooze', minutes:60}`）、晚上 8 点（已过 20 点则明晚）、明天 9 点、一周后（后三个传 `due` 时间戳）。
- 删除（确认后 `{action: 'delete'}`）。

主页上另有 `loadDue()`：登录且有写权限时，启动时和之后每 60 秒（页面可见时）取 `which=due`，把到期的前 5 条列在输入框下面（`.duebox`），更新“提醒”按钮的角标和页面标题的 `(N) ` 前缀。

**`/加密` `doVault(q)`** 见第 4 节。

### 3.9 结果项 `Result(r, isPrivate)` 和编辑抽屉 `editDrawer(id, onDone)`

`Result` 接受的字段（来自 `/v1/find` 的结果，或 `doRecent` 拼出来的精简对象）：

| 字段 | 显示 |
|---|---|
| `title` | 标题按钮；点击展开/收起阅读区 |
| `id` 或 `ref` | 读文档用的引用；都没有时标题禁用 |
| `editId` | 编辑用的 ID（没有就用 `id`） |
| `source_type` | 类型小标签（`KIND` 翻译） |
| `category` | 分类小标签（以 `_` 开头的内置分类不显示） |
| `state` | 不是 `archived` 时显示状态徽标 |
| `trust` | “自己写的”/“外部资料” |
| `stars`、`pushed_at`、`archived`、`stale` | 开源项目：星数、最近提交、“已归档”或“久未更新” |
| `when` | 时间 |
| `link_dead` | “原链接已失效” |
| `status === 'deprecated'` | “已废弃” |
| `unverified_count` | “N 处未核实” |
| `later` | 1：有写权限时显示“标为已读”；2：“已读” |
| `note` | “备注：…” |
| `snippet` | 命中片段，最多 260 字；像是文件头元数据的片段不显示 |
| `tags` | 阅读区里正文下面的一行“标签”，每个一个小块“#名字”，点了 `byTag(name)`（T40）。最多 10 个 |
| `source_url` | 阅读区里的“打开来源”按钮 |

阅读区：第一次展开时 `GET /v1/docs/<引用>`（不带参数，只取流程卡），用 `md()` 渲染；下面有“读原文/继续读”按钮（`from=<上次结尾+1>&count=120`，追加在后面）和“第 a–b 行，共 n 行”。私密结果的每次请求都加 `&private=1`。

右上角的铅笔按钮（有写权限且有 `editId` 时）打开编辑抽屉。

`editDrawer`：
- 同一时刻只有一个抽屉；打开时先移除旧的。从右侧滑入（加 `on` 类），点背景、点叉、点“取消”、按 Esc（没有对话框时）关闭。有没保存的修改时先问一句“有没保存的修改”：“继续编辑”或“不保存，关闭”。
- `GET /v1/items/<id>` 取详情（服务器 `webadmin.item_detail`）：`title`、`category`、`tags`、`note`、`body`（正文，超过 40 万字符时为 `null`）、`status`、`later`、`preview_note` 等。私密文档且令牌没有私密权限时接口直接 403。
- 可改：标题（80 字内）、分类、标签（中文逗号连接显示，中英文逗号都能分隔）、备注（500 字内）、正文（Markdown，等宽字体的大文本框）。没有正文框时，下面一行说明为什么（`[data-why=no-body]`，T56）：`body` 是 `null`（正文超过 40 万字）写“这篇文档太长，不能在网页里改正文。”；没有 `body` 字段（还没有文档，比如失败的条目）写“这一条还没有文档。”。不用 `preview_note`（那是预览截断的说明）。
- 只有 `archived`、`review` 状态可保存；其他状态顶部有提示，只能删除。
- 保存：只把**改过的字段**发给 `POST /v1/items/<id>/edit`；什么都没改就直接关。成功后提示“已保存”，改了正文时提示“流程卡会在下次同步时重新生成”；调 `onDone({title})` 更新结果里的标题。
- 删除：确认后 `DELETE /v1/items/<id>`，`onDone({removed: true})` 把那一行藏起来；进了回收站时提示条带“撤销”（`goneToast()`，撤销后 `onDone({restored: true})` 再显示）。原件留在 `sources/`。
- 底部还有“放进待看/标为已读”切换（`{later: 'todo' | 'done'}`）。

### 3.10 斜杠菜单

触发：输入框的全部内容匹配 `^/(\S*)$`（只有一个斜杠开头的词、没有空白）时，`menu()` 打开 `.slash`。

- 候选：名字或任一别名以已输入的字开头的命令（`matchCommands()`）；名字以它开头的分类。两者都没有就关闭。
- 分组标题：“快捷”（命令）、“分类”。当前模式下不能用的命令（`commandBlocked()` 给出原因的，比如查找时的“导入”、添加时的“最近”“排行”“回顾”）排在“快捷”组的最后，灰色不可选，说明一栏写原因；↑↓ 跳过它们。
- 每项显示：图标（`CMD_ICON`，分类是文件夹）、名字（不带斜杠，已输入的那几个字用 `<mark>` 标出）、说明（按当前模式取查找或添加的说明；分类是“存到这个分类/只在这个分类里找 · 分类说明”）、右侧是前两个别名（如 `/ky /github`；灰色的命令和分类没有）。底部一行按键说明。

键盘（`ta` 的 `keydown`，输入法组字中 `e.isComposing` 时全部忽略）：

| 键 | 菜单打开时 | 菜单关闭时 |
|---|---|---|
| ↑ / ↓ | 移动选中项，首尾循环 | 默认行为 |
| Enter、Tab | 选中当前项（`pick`） | 见 3.11 |
| Esc | 关闭菜单 | 见 3.11 |
| 鼠标按下 | 选中该项（用 `mousedown` 并 `preventDefault`，输入框不失焦） | — |

不用菜单也行：直接敲完 `/g ` 这样的“命令 + 空白”，`inlineCmd()` 就当作选中，空白后面的内容留在输入框里。分类名同理。

`pick(item, rest)`：标签见 3.7a；分类 → 置 `cat`；待看 → `later = true`；导入 → 添加模式下 `imp = true`，否则提示；添加模式下选了只能在查找时用的命令 → 提示，不置；其余 → 置 `cmd`。选了列表命令（`cmd[4]` 为空的）会清掉标签小块。然后输入框内容换成 `rest`（没有就清空）。查找模式下选了“最近”“待看”“排行”“回顾”且没有其他输入时立即 `submit()`。

输入框失焦 120 ms 后菜单自动关闭。窄屏（≤640 px）下菜单固定在屏幕底部，像抽屉一样弹出。

### 3.11 快捷键总表

主页（`Home` 里的 `onKey` 和 `ta` 的 `keydown`）：

| 键 | 条件 | 作用 |
|---|---|---|
| `/` | 焦点不在输入控件里，且没有对话框或抽屉 | 聚焦输入框 |
| Ctrl/⌘ + I | 任何时候 | 切换查找/添加 |
| Ctrl/⌘ + K | 没有对话框时（0.5.0） | 回到页面顶上和输入框，并全选 |
| `?` | 焦点不在输入控件里（0.5.0） | 打开快捷键表 |
| Enter | 输入框，查找模式，没按 Shift | 搜索 |
| Enter | 输入框，添加模式 | 换行 |
| Shift + Enter | 输入框，查找模式 | 换行 |
| Ctrl/⌘ + Enter | 输入框，任一模式 | 提交（查找模式下等于搜索） |
| Ctrl/⌘ + Enter | 添加模式，焦点在别处（如备注框），没有对话框或抽屉 | 提交 |
| Backspace | 输入框为空，且有小块 | 去掉一个小块：标签（最后一个）→ 分类 → 命令 → 待看 → 导入 |
| Esc | 输入框 | 逐层退出：斜杠菜单 → 大输入框 → 清空输入和小块（`reset()`）→ 退出添加模式 → 清掉搜索结果 → 小窗口里关掉窗口 |
| ↑ ↓ Enter Tab | 斜杠菜单打开 | 见 3.10 |

其他输入方式：粘贴文件（剪贴板里有文件时接管，变成附件）；把文件拖到窗口任何位置（输入框变虚线框）。

全局：对话框里 Esc 关闭；编辑抽屉里 Esc 关闭（上面没有对话框时）。

管理后台“待处理/全部内容”（`Items` 里的 `onKey`，焦点不在输入控件、没有对话框或抽屉、没按修饰键时）：

| 键 | 作用 |
|---|---|
| J / K | 下一行 / 上一行，右侧面板跟着换 |
| A | 点右侧面板里带 `data-key="a"` 的按钮（确认入库） |
| X | 点带 `data-key="x"` 的按钮（丢弃，仍会弹确认） |
| / | 聚焦筛选框 |
| Enter | 焦点在某一行上时打开它 |

### 3.12 分享进来的内容 `takeShare()`

入口有四个，最终都是带着 `?share=1&title=&text=&url=[&files=N]` 打开首页：安卓分享菜单（经 `sw.js` 或服务器的 `/share` 兜底）、iOS 快捷指令、书签脚本、手动拼的链接。

1. `readShare()`（脚本加载时）：读参数存进 `state.share`，然后 `history.replaceState` 把地址换成 `/#/`，刷新不会重复带入。
2. `Home()` 末尾的 `setTimeout`：`state.share` 和 `state.me` 都有时调 `takeShare()`。没登录的话 `state.share` 留着，登录成功后 `boot()` 重画时再处理。
3. `takeShare()`：
   - 没有写权限：提示后放弃。
   - 进入添加模式。
   - 在 `url + ' ' + text` 里找第一个链接。找到：输入框填这个链接，备注填“标题 — 其余文字”（500 字内），并置 `noteEdited`。没找到但有文字或标题：输入框填 `# 标题\n\n文字`（会被识别成备忘或笔记）。
   - `files > 0`：从 Cache Storage 的 `kb-shared-v1` 里逐个取出、还原成 `File`（名字在响应头 `X-Name` 里，URL 编码）、取完即删，然后 `addFiles()`。取不到时提示重新选择。
4. **不自动提交**：用户看一眼、补备注后自己点“添加”。这是有意的——带参数的链接谁都能构造，自动提交等于让别的网站替用户往库里写东西。

---

## 4. 保险箱在网页里的实现

密码学细节（密钥层级、密文格式）见 `docs/08-SECURITY.md` 第 7 节。这里只讲网页这一层。

### 4.1 懒加载

`loadVault()`：
- 先查 `window.isSecureContext`，不是 HTTPS 或 localhost 就直接拒绝（浏览器不提供 `crypto.subtle`）。
- 依次往 `<head>` 里加 `<script src="/sodium.js">`、`<script src="/vault.js">`，完成后返回 `window.Vault`。
- Promise 缓存在 `vaultLib`，只加载一次；失败时清掉缓存，下次重试。
- 1.3 MB 的 `sodium.js` 只在用户第一次存入或查看时才下载，不影响首页。

`window.Vault` 的方法：`newId`、`create`、`unlock`、`unlockRecovery`、`rewrap`、`newRecovery`、`seal`、`encrypt`、`decrypt`、`fingerprint`、`exportKeys`、`importKeys`。网页只用了其中的 `create`、`unlock`、`seal`、`newId`、`decrypt`。

### 4.2 `web_unlock` 开关下的两种行为

开关在中心机 `kb.toml` 的 `[vault] web_unlock`，默认 `false`；前端从 `GET /v1/vault` 的 `web_unlock` 字段得知。它只是服务器告诉页面“该不该显示解锁入口”，不是密码学上的限制。

| | `web_unlock = false`（默认） | `web_unlock = true` |
|---|---|---|
| 存入（`/加密` + 添加） | 可以。只用公钥做封闭盒（`Vault.seal`），不需要主密码 | 同左 |
| 还没有保险箱时存入 | “添加”按钮禁用，提示去扩展或命令行里建 | 点“添加”时先 `createVault()`：设主密码（输两遍，至少 8 位）→ `POST /v1/vault/init` → 显示一次恢复码 |
| 列表（`/加密`） | 只显示名称、时间、和一行 `kb vault show <id>` | 每行多一个“查看”按钮 |
| 查看内容 | 不能。标题行写“内容要在浏览器扩展或命令行里查看” | `unlockVault()` → `Vault.decrypt` |
| 改标签、删除 | 可以（都不需要密钥） | 可以 |
| 换主密码、用恢复码重设、换恢复码 | 网页里没有入口（两种情况都没有），在扩展或命令行里做 | 同左 |

网页里存入的条目永远是 `wrap: 'seal'`，即使已经解锁也不用账户密钥包。

### 4.3 内存里密钥的生命周期

- `unlockVault()`：`vaultKeys` 有值就重新计时（`armVault()`）并直接返回。否则 `GET /v1/vault?keys=1` 取记录 → `askSecret` 问主密码 → `Vault.unlock(record, 密码)`（Argon2id 在本页计算，几百毫秒到几秒）→ 得到 `{ak, sk, pk, pubkeyChanged}`。
- `pubkeyChanged` 为真（服务器上的公钥和私钥算出来的对不上）时弹红色提示“可能被人换过”，但仍然解锁。
- 密钥存在模块变量 `vaultKeys` 里，`armVault()` 设 `vaultTimer = setTimeout(lockVault, VAULT_IDLE)`（5 分钟）。
  解锁时和之后每次 `unlockVault()` 直接返回钥匙时都调 `armVault()`，重新计时：5 分钟不用才锁，和对话框里说的一样（T58，08 F2）。
- `lockVault()`：`vaultKeys = null`，清定时器。JS 无法真正擦除内存，旧的 `Uint8Array` 等垃圾回收。
- 手动上锁：解锁后保险箱列表标题行出现“锁上”按钮；头像菜单里也有“立即锁上保险箱”，旁边是离自动上锁还有多久（`vaultUntil`）。
- 密钥**不写入**任何存储（localStorage、IndexedDB、Cookie 都没有）。刷新、关闭页面即丢失。
- 切换路由（进后台再回来）**不会**上锁：`vaultKeys` 是模块级变量，不在 `state.cleanup` 里。
- `createVault()` 建完后不保留密钥：`Vault.create` 返回的 `keys` 被丢弃，之后查看要再输一次主密码。

### 4.4 查看对话框

`doVault` 里的 `view()`：
1. `unlockVault()`；取消则返回。
2. `GET /v1/vault/items/<id>` 取密文，`Vault.decrypt(keys, item)` 得到明文。
3. 明文放进 `<pre class="secret">`（`user-select: all`，点一下全选），下面一行“一分钟后自动关闭。”，用 `dialog()` 显示，按钮是“复制”和“关闭”。
4. `dialog()` 的第 4 个参数传 `60000`（`autoCloseMs`）：到点走对话框自己的关闭函数，得到 `null`，`keydown` 监听也一起移除。
5. 点“复制”：`navigator.clipboard.writeText`，提示“已复制。用完记得清掉剪贴板”（页面不会自动清剪贴板）。

明文只存在于：解密后的 JS 字符串、对话框的 DOM、（用户点了复制的话）系统剪贴板。

---

## 5. 管理后台

入口：头像菜单“进入管理”（`can('admin')` 且窗口宽度 ≥ 1000 时才有），或直接访问 `#/admin`。所有接口都在 `/v1/admin/` 下，服务器要求 admin 权限（`kb/webadmin.py`）。

### 5.1 外壳 `Admin(tab, param, query)`

```
.admin2（两列网格：216px + 剩余）
├─ nav.side        品牌、TABS 里的导航项（当前项带 on 类和 aria-current；“回收站”和上面隔开一点）、“回到主页”
└─ .main
   ├─ header.main-head   页标题、右上角头像（Avatar）
   └─ section.page       各页自己填
```

各页函数拿到 `page` 元素后自己 `replaceChildren`。先放一个骨架屏（`skeleton(3)`）。导航上的数字都来自一次 `GET /v1/admin/overview`，是 0 时不显示：“待处理”是 `counts` 里待确认、被拦下、失败、私密未处理之和；“标签”是 `tags_check.duplicates`；“分类”是 `category_suggestions`；“回收站”是 `trash.count`。

### 5.2 各页

| 页 | 数据来源 | 内容和交互 | 自动刷新 |
|---|---|---|---|
| 概览 `Overview` | `GET /v1/admin/overview` | 四块数字（已入库、待处理、待看未读、后台任务进行中，都是链接）；“需要处理”清单（警告、待确认、被拦下、失败、私密搁置、标签疑似重复、模型建议的新分类、没备份过、备份验证没过、备份太久（超过 `backup_warn_days` 天，0 不提醒）、同步出错、QMD 没运行，各带一个跳转按钮）；最近 14 天柱状图；内容构成横条；运行状态（索引同步、语义检索、备份、Git 镜像） | 有任务或在同步时 4 秒，否则 20 秒 |
| 待处理 / 全部内容 `Items` | `GET /v1/admin/items?status=&q=&limit=25&offset=&type=&category=&sort=&dir=`；详情 `GET /v1/admin/items/<id>` | 见 5.3 | 无（操作后重新加载） |
| 后台任务 `Tasks` | `GET /v1/admin/queue` | 最近 40 条：任务名、状态、结果统计（失败的前 3 条原因直接列出）、设备、时间 | 有排队或运行中的 2.5 秒，否则 15 秒 |
| 查询统计 `Stats` | `GET /v1/admin/stats?days=7\|30\|90\|0` | 时间段切换；六块数字（查找、阅读、没有结果的比例、查完读了的比例、耗时中位数、没人碰过的文档）；四张表（搜不到的词、有结果但没人读、读得最多的、没被用过的）；检索评测结果 | 无 |
| 分类 `Categories` | `GET /v1/admin/settings`、`GET /v1/admin/overview`；保存 `PUT /v1/admin/settings {categories}` | 每行：分类名（已有的不可改）、说明（多行）、“仅本地”勾选、篇数（链接到该分类的文档列表）。“新增分类”加一行。保存后重新取 `/v1/me` 并 `route()`。下面只读列出内置分类 | 无 |
| 访问令牌 `Tokens` | `GET /v1/admin/tokens`；`POST /v1/admin/tokens {name, scope, allow_private}`；`DELETE /v1/admin/tokens/<name>` | 列表（设备、权限、可读私密、创建、最近使用、吊销；当前登录用的那个不能吊销）。新增后明文令牌只在对话框里显示一次，可复制 | 无 |
| 系统 `System` | `GET /v1/admin/settings`、`GET /v1/admin/overview`；动作 `POST /v1/admin/actions/<sync\|backup\|refresh\|remind-test\|qmd\|publish\|retry\|doctor>`；`PUT /v1/admin/settings {pipeline}` | “维护”：索引、备份、内容更新、提醒、保险箱（只读状态）、语义检索、Git 镜像、私密内容、自检，每行一句状态 + 按钮。“入库把关”：三个阈值。“只能在配置文件里改的项目”：模型、隐私规则、配置文件路径 | 无 |

系统页的动作多数返回任务号，提示“已加入后台任务”；`doctor` 同步返回输出，用对话框显示；`qmd`（重启常驻 QMD）和“完整检查本地模型”先弹确认。

### 5.3 `Items` 的细节

- 两种模式：`pending`（待处理：待确认、已拦下、失败、私密未处理）和普通（全部状态）。顶部的分段按钮切换状态。
- 工具栏：类型下拉框、分类下拉框（待处理模式没有）、筛选框（250 ms 防抖）。
- 草稿卡片 `.card.drafts`（T0 加的，只在待处理模式、`inbox/` 里有草稿时出现，在工具栏和表格之间）：标题“inbox 里的草稿（N）”，右边一句说明“Agent 解决问题后写的经验，等你看过再入库”。每行是草稿的标题、文件名和修改时间，三个按钮：“查看”（对话框里显示前一段内容）、“入库”（`POST /v1/admin/inbox {name, action: 'add'}`）、“删除”（先弹确认，`action: 'delete'`）。列表来自 `GET /v1/admin/inbox` 的 `drafts`；读取失败时卡片不出现。操作完重新读草稿和表格。
- 左侧表格：复选框、文档（类型小块和标题、来源、原因、错误）、状态、分类（私密的加徽标）、更新时间。四个表头可点排序（`title`、`status`、`category`、`updated`），再点反向。每页 25 条。
- 右侧面板 `.pane`（粘在视口顶部）：点一行显示详情——标题、状态、**动作区**、ID、来源、文件路径、节选/原链接失效/以前的版本/原因/错误、正文预览（前 3 万字，`md()` 渲染）。待处理模式下加载后自动选中第一行。
- 动作区按状态：

| 状态 | 动作 | 接口 |
|---|---|---|
| `review` | 选分类、“保留疑似注入段落”、确认入库（A）、丢弃（X） | `POST …/approve {category, keep_suspicious}`、`POST …/reject` |
| `blocked_sensitive` | `heldActions`：不外发 / 打码 / 误报 / 丢弃 | `POST …/release {action}` |
| `archived` | `archivedActions`：改标题、备注、标签；移到另一个分类（私密文档多一个“改为可外发”）；删除（可选同时删原件） | `POST …/edit`、`POST …/move {category, make_public}`、`DELETE …[?purge=1]` |
| `failed`、`blocked_private`、`gone` | 重新处理 | `POST …/retry` |

- 批量：勾选后表格上方出现 `.bulk` 条——确认入库、丢弃、重新处理（按模式和当前状态显示）、改分类、删除、取消选择。`POST /v1/admin/items/bulk {ids, action, category?}`，返回 `{done, failed, message}`，有失败的用红色提示条。一次最多 200 篇（服务器限制）。

### 5.4 最小宽度

`ADMIN_MIN_WIDTH = 1000`，在两处用到：
- `Avatar()`：窗口窄于它时，管理员的菜单里“进入管理”换成一行灰字“管理功能请在电脑上使用”。
- `route()`：窄于它时访问 `#/admin…` 显示一个空态和“回到主页”按钮。

（T13 起）窗口宽度跨过这条线并停下 200 毫秒后重画一次（只在 `#/admin…` 下；中途一闪而过的变化不重画，免得丢掉没保存的输入）。下面这句是 0.4 的现状，留作对照：两处都只在渲染那一刻读 `window.innerWidth`，**没有监听 `resize`**：把窗口拖窄不会自动退出后台，拖宽也不会自动出现入口，要等下一次路由。后台的布局（两列网格、`.split` 右栏最小 360 px）没有为窄屏做适配；`app.css` 里 820 px 断点下的 `.admin`、`.nav` 规则是 0.2 旧后台留下的，现在的后台用的是 `.admin2`、`.side`。

---

## 6. 样式 `app.css`

### 6.1 三份源文件

`kb/web/app.css` 是生成的：`make sync`（`scripts/sync_templates.py` 的 `WEB_STYLES`）把 `design/` 下的三份按顺序接起来，每份前面加一行 `/* ===== design/<文件名> ===== */`。改样式只改这三份，改完运行 `make sync`；`PackagingTest` 会比对 `app.css` 是不是最新的。每份里的分区都用标题注释隔开，按标题找。

| 文件 | 是什么 | 分区（按文件顺序） |
|---|---|---|
| `design/tokens.css` | 设计变量和基础组件。样稿也直接引用它，扩展里的 `extension/tokens.css` 是它的副本 | 1 颜色（6.3）；2 与主题无关的变量（6.2）；3 基础：盒模型、`body`、链接、`:focus-visible`、`[hidden]`、`.sr`、图标 `.i`、`code`、`kbd`、`.muted`、`.help`、`.row`、`.stack`；4 按钮 `.btn`、`.ic`、`.linkbtn`；5 表单 `.input`、`.select`、`.field`、`.check`；6 `.tag`、`.chip`、`.badge`、`.count`；7 加载 `.spinner`、`.skel`、`.progress`；8 横幅 `.banner` 和提示条 `.toast`；9 `.card`、`.kv`、`.empty`；10 菜单 `.menu`；11 分段切换 `.seg`；12 对话框 `.overlay`、`.dialog`、`.secret`；13 抽屉 `.drawer*`；14 表格 `.table`、`.pager`；15 减少动态效果；16 手机 |
| `design/components.css` | 组合组件：用基础组件拼出来、样稿里画了的部分 | 前台顶栏和头像菜单（`.topbar`、`.avatar`、`.amenu`）；主页的舞台、标志、搜索框（`.stage`、`.logo`、`.sbox`、`.sfield`、`.cmdchip`）；命令菜单 `.slash`；快捷行和到期提醒（`.quick`、`.duebox`、`.section-title`）；筛选行 `.filters` 和输出区 `.out`；结果和阅读区（`.result`、`.meta`、`.snippet`、`.note`、`.reader`、`.prose`、`.linklist`）；添加设置面板（`.setup*`、`.files`）；任务进度（`.tasks`、`.task`、`.held`）；提醒和保险箱的列表行（`.reminds`、`.remind`）；编辑抽屉里的内容（`.grid2`、历史版本 `.vers`、`.ver`、`.diff`）；登录卡片和快捷键表（`.login-card`、`.keys`、`.copy-box`）；手机（≤640px）；后台（`.admin2`、`.side`、`.main`、`.page`、`.tiles`、`.cols`、`.todo`、`.chart`、`.hbars`、`.toolbar`、`.split`、`.pane`、`.why-box`、`.bulk`、`.sysrow`、`.form`、`.narrow`）；标签页（`.dupe`、`.pick-tag`）；扩展的示意（`.chrome-bar`、`.bdg` 这些，只给样稿用）；手机上的添加操作条 `.addbar`；`.taghint`；0.6 一段（`.weekline`、回顾 `.rv-*`、排行 `.rank-no`、网址逐条 `.domains`、`.reader-tags`、相关 `.related`、`.rel-list`、`.rel-fold`、回收站 `.trash-note`、`.left-days`、`.table-foot`） |
| `design/web.css` | 只有网页用、样稿里没有的 | 顶栏里的品牌 `.topbar .brand`；登录遮罩；正文里样稿没画的元素（`.prose` 的 `h4`、`hr`、表格、`details`，`.doc-img`、`.img-missing`、`.pre`）；帮助对话框 `.help-body`；主页的补充（`.menu.float`、`.tagbox`、`.skel-list`、`.guide`）；编辑抽屉的补充（`.pane-tab`、`.ver-bar`）；后台的补充（`.table-wrap`、`.detail`、`.drafts`、分类建议 `.sugg`、`.card > h3`）；手机的补充；小窗口 `html.mini` |

后接的覆盖先接的同名规则（比如 `.todo.info > .i` 的颜色，components.css 里是灰的，web.css 里改成了 `--info`）。新样式放哪：基础组件进 `tokens.css`；样稿里也要用的组合组件进 `components.css`，放进对应的分区，或在末尾新开一个带标题注释的分区；样稿里没有、只有网页用的进 `web.css`。`design/ext.css`（扩展的，复制成 `extension/ui.css`）和 `design/mock.css`（样稿页面自己的）不进 `app.css`。0.2 留下的旧类（`.hero`、`.box-row`、`.panel`、`.icon-btn` 这些）已经清掉（第 8.2 节 M5）。

### 6.2 设计变量

都在 `design/tokens.css` 的第 1、2 段，组件里只用变量，不写死颜色。

| 组 | 变量 | 浅色值 | 深色值 |
|---|---|---|---|
| 底色 | `--bg` / `--surface` / `--surface-2` | `#f7f7f5` / `#ffffff` / `#f1f1ee` | `#131312` / `#1c1c1a` / `#252523` |
| 边框 | `--border` / `--border-strong` / `--border-control`（输入框、选择框、复选框的边） | `#e3e2dd` / `#cfcdc6` / `#8f8d86` | `#30302d` / `#45443f` / `#74736c` |
| 文字 | `--text` / `--muted` / `--faint` | `#1c1c1a` / `#6b6a65` / `#73716a` | `#ececE8` / `#a3a29b` / `#8f8e86` |
| 强调 | `--accent` / `--accent-hover` / `--accent-press` / `--accent-soft` / `--on-accent` | `#3451d1` / `#2a42b0` / `#223793` / `#e9edfc` / `#ffffff` | `#8ea2ff` / `#a9b8ff` / `#c0cbff` / `#232a4d` / `#10142b` |
| 聚焦光晕 | `--ring` | `rgba(52, 81, 209, .28)` | `rgba(142, 162, 255, .36)` |
| 语义 | `--ok` `--warn` `--bad` `--info` `--private`，各有一个 `-soft` 底色；另有 `--bad-hover`、`--on-bad`（实心红按钮和错误提示条上的字） | 绿 `#18794e`、黄 `#9a6100`、红 `#c22f2f`、蓝同强调色、紫 `#7a3fb5` | `#5fcf97`、`#e5b454`、`#ff8a80`、`#8ea2ff`、`#c79bf2` |
| 遮罩、阴影 | `--scrim`；`--shadow-1` / `--shadow-2` / `--shadow-3`（`--shadow` 是 0.3 的名字，等于 `--shadow-2`） | 浅阴影 | 深阴影 |
| 提示条、分段 | `--toast-bg` / `--toast-text`（提示条是反色的）；`--seg-on`（分段切换里选中的那段） | `#262624` / `#f4f4f1`；`#ffffff` | `#ececE8` / `#1c1c1a`；`#3d3c38` |
| 字体 | `--font`（系统字体栈，含中文字体）/ `--mono`（等宽） | 不随主题变 | |
| 字号 | `--fs-xs` 12 / `--fs-sm` 13 / `--fs-md` 14 / `--fs-base` 15 / `--fs-input` 16 / `--fs-lg` 17 / `--fs-xl` 22 / `--fs-2xl` 28（px） | 不随主题变 | |
| 行高、字重 | `--lh` 1.6、`--lh-tight` 1.4；`--fw-normal` / `--fw-medium` / `--fw-bold` | 不随主题变 | |
| 间距 | `--sp-1` 4 到 `--sp-16` 64（4 的倍数） | 不随主题变 | |
| 圆角 | `--radius-xs` 4 / `--radius-sm` 8 / `--radius` 12 / `--radius-lg` 16 / `--radius-xl` 26 / `--radius-full` | 不随主题变 | |
| 控件高度 | `--h-sm` 30 / `--h-md` 36 / `--h-lg` 44 / `--h-search` 52 | 不随主题变 | |
| 动效 | `--dur-1` 120ms / `--dur-2` 180ms / `--dur-3` 240ms；`--ease`、`--ease-in` | 不随主题变 | |
| 层级 | `--z-sticky` / `--z-menu` / `--z-drawer` / `--z-overlay` / `--z-toast` | 不随主题变 | |
| 版心、字标 | `--w-home` 640 / `--w-stage` 760 / `--w-admin` 1400 / `--w-side` 216；`--logo-h` 60 / `--logo-h-phone` 48 | 不随主题变 | |

基准字号是 `body` 的 `var(--fs-base)/var(--lh)`，即 15px/1.6。间距有变量，但不少地方还直接写着数值（比如 `.card-head` 的 `padding: 14px 16px 10px`）。

### 6.3 亮暗主题怎么生成

三段，都在 `design/tokens.css` 里（`app.css` 是生成的，不直接改）：

1. `:root, [data-theme=light] { … }`：浅色值（默认，也是手动选浅色时的值）。
2. `@media (prefers-color-scheme: dark) { :root:not([data-theme=light]) { … } }`：系统是深色、又没有手动选浅色时换成深色值。
3. `[data-theme=dark] { … }`：手动选深色。`data-theme` 也可以写在任意容器上，样稿用它在同一页里并排放亮色和暗色。

所以浅色值只写一遍，**深色值写了两遍**（第 2 段和第 3 段）。**改一个深色的颜色要同时改两处**，新增变量三段都要加；改完运行 `make sync`。
`index.html` 里的 `<meta name="color-scheme" content="light dark">` 让表单控件和滚动条跟随系统；`<meta name="theme-color" content="#3451d1">` 和清单里的 `theme_color` 是固定值，不随主题变。

颜色都走变量。`color-mix()` 只用来从变量或 `currentColor` 调出半透明色（按钮加载中的转圈、出错输入框的聚焦光晕、命令小块的叉）。写死颜色的只有扩展工具栏示意里的 `.bdg`，那是样稿用的，网页里不出现。

### 6.4 响应式断点

| 条件 | 影响 |
|---|---|
| `max-width: 640px` | 手机，三份里各有一段。`tokens.css`：输入控件字号 16px、高 44px（小于 16px 时 iOS 聚焦会放大页面），按钮加高，对话框内边距变小、贴着屏幕底部弹出。`components.css`：顶栏避开刘海；`.stage` 边距收窄，字标变小；图标按钮 44px；斜杠菜单和头像菜单固定在屏幕底部（斜杠菜单最高 72vh，留出底部安全区）；快捷行收紧；筛选行不换行、横向滚动；设置区单列；任务行上下排；提醒行换行；编辑抽屉全屏宽、两列表单变一列；被拦下的处理按钮各占一行；添加时的“取消 / 添加”换成固定在键盘上方的操作条 `.addbar`；回顾的数字卡片两列、排行的序号列收窄。`web.css`：结果的“更多”菜单和 `.menu.float` 从底部弹出；登录框贴底；阅读区不限高；设置区不显示 Ctrl+Enter 的提示 |
| `hover: none` | 结果上的操作按钮一直显示，不靠悬停（这时 JS 也把铅笔换成“⋯”） |
| `prefers-reduced-motion: reduce` | 动画和过渡几乎为零；转圈保留，但变慢 |
| `prefers-color-scheme: dark` | 主题，见 6.3 |

安全区没有单独的条件：`env(safe-area-inset-*)` 直接写在要避开刘海和底部横条的规则里（手机上的顶栏、`.stage`、底部弹出的菜单和操作条，以及 `.toasts`、`.drawer-foot`、遮罩）。

JS 里也有断点：`ADMIN_MIN_WIDTH = 1000`（第 5.4 节）；按 640 分的有三处：窄屏的头像菜单不列“快捷键和命令”，编辑抽屉把删除和待看收进“⋯”，打开主页时不自动聚焦输入框。

### 6.5 主要组件类名表

| 类 | 用在 | 修饰类 / 状态 |
|---|---|---|
| `.i` | 图标（`icon()` 建的 `<svg>`，20px） | `s14`、`s16`、`s24` |
| `.btn` | 按钮 | `primary`、`danger`（`danger solid` 是实心红，只在确认框里用）、`ghost`、`sm`、`lg`、`block`；`is-loading`（文案换成“正在…”，前面放转圈）；`:disabled` |
| `.ic` | 图标按钮（40px 的圆，手机上 44px） | `sq`（32px 方角）、`solid`；搜索框里的 `plus`、`go` |
| `.linkbtn` | 文字链接样式的按钮 | — |
| `.input`、`.select` | 输入框、下拉框 | `sm`（30px 高）、`lg`（44px）、`.input.mono`；`textarea.input`；`.select.pill`（筛选行和标题行里的圆角下拉，改过时加 `on`）；`[aria-invalid=true]` |
| `.check` | 复选框或单选框 + 文字的 `<label>` | — |
| `.field` | 标签在上的表单项 | `inline`（控件和说明排成一行）、`wide`（在 `.setup-grid` 里占满一行）、`grow`（抽屉里的正文框） |
| `.row`、`.stack`、`.spacer` | 横向排列；纵向排列；占位把后面的推到右边 | — |
| `.tag` | 类型和分类，方角、不带颜色 | — |
| `.chip` | 可以去掉的东西（文件、标签），圆角 | `accent`（“识别为”）、`static`（不能去掉的，比如能点的标签）；`<em>` 是数字 |
| `.badge` | 状态徽标 | `ok` `warn` `bad` `info` `private`；`.dot` 是前面的圆点 |
| `.count` | 导航和菜单里的数字 | `warn`、`bad` |
| `.banner` | 页面里常驻的横幅（`banner()` 建，`.body` 是正文） | `info` `ok` `warn` `bad` |
| `.toasts`、`.toast` | 底部浮动的提示条和它的容器 `#toasts` | `.toast.bad` |
| `.help`、`.muted` | 小号灰字；灰字 | — |
| `.empty` | 空态（`empty()` 建，`<b>` 是主句） | `sm` |
| `.section-title` | 列表上方的小标题行 | — |
| `.spinner`、`.skel`、`.skel-list` | 转圈、骨架屏（`skeleton()`、`skelRows()`） | `.skel.title`、`w30`、`w60`、`w80` |
| `.menu`、`.menu-item`、`.menu-label` | 头像菜单、命令菜单、标签框的提示、“更多”菜单 | `.menu-item.sel`、`.menu-item.danger`、`[aria-disabled=true]`；`.menu.float` |
| `.seg` | 分段切换 | `sm`、`block`；选中的一段带 `on` 或 `aria-selected`、`aria-pressed`、`aria-checked` 为 `true` |
| `.overlay`、`.dialog`、`.actions` | 遮罩、对话框、按钮区 | `.overlay.login`；`.dialog.wide`；`login-card`、`keys-dialog`、`token-once` |
| `.secret`、`.pre` | 等宽显示：明文、恢复码、令牌（`.secret`，点一下全选）；草稿预览、自检输出（`.pre`） | — |
| `.drawer`、`.drawer-back`、`.drawer-head`、`.drawer-body`、`.drawer-foot` | 编辑抽屉 | `.drawer.on`（已滑入） |
| `.grid2`、`.pane-tab`、`.vers`、`.ver`、`.ver-bar`、`.diff` | 抽屉里的两列表单、两个标签页、历史版本和差别 | `.ver.sel`；`.diff` 里的 `add`、`del`、`gap`；`textarea.code`（正文框） |
| `.topbar`、`.acct`、`.avatar`、`.amenu` | 顶栏、头像和菜单（头像里的 `<i>` 是红点） | `.amenu .who`、`.amenu .theme` |
| `.stage` | 主页容器 | `home`（初始居中态） |
| `.logo` | 主页字标 | — |
| `.sbox` | 输入框外框 | `add`（添加模式）、`big`（展开）、`multi`（多行）、`drag`（拖入中） |
| `.sfield`、`.cmdchip` | 输入区、命令和标签小块 | — |
| `.slash`、`.opt` | 斜杠菜单（也是标签菜单）、菜单项；`.foot` 是底部的按键说明 | `.opt.sel`、`.opt.off` |
| `.quick` | 快捷按钮行（`<em>` 是数字） | `em.hot`（有到期提醒） |
| `.weekline`、`.guide`、`.duebox` | 空闲主页上的一行回顾、空库引导、到期提醒 | — |
| `.filters` | 筛选条 | — |
| `.setup`、`.setup-head`、`.setup-grid`、`.setup-foot`、`.files`、`.tagbox`、`.taghint` | 添加设置区、文件小块、标签框和它下面的说明 | — |
| `.addbar` | 手机上固定在键盘上方的“取消 / 添加” | 显示时 `body` 加 `has-addbar` |
| `.out` | 输出区 | — |
| `.results`、`.result`、`.result-title`、`.meta`、`.note`、`.snippet`、`.why-here`、`.acts` | 结果列表及其内部 | `.result.rank`（排行，`.rank-no` 是序号）、`.result.linkrow`（网址逐条）；`.meta .sep`、`.meta .host`、`.meta .stars` |
| `.reader`、`.reader-foot`、`.reader-tags`、`.prose`、`.linklist` | 阅读区、Markdown 正文、网址文档的逐条显示 | — |
| `.related`、`.rel-list`、`.rel-fold` | 库里相关的（阅读区里、处理卡片里） | — |
| `.rv-nums`、`.rv-num`、`.rv-spark`、`.rv-row`、`.domains` | 回顾的数字卡片和两行小块；网址逐条的网站筛选 | `.rv-num .n.warn` |
| `.card`、`.card-head`、`.card-pad` | 卡片容器、卡片标题行、带内边距的卡片内容 | `.card.tile`、`.card.tasks`、`.card.drafts`、`.pane.card` |
| `.tasks`、`.tasks-head`、`.task`（`.state` `.body` `.t` `.s` `.why`） | 处理卡片和其中的任务/结果行 | `.why.bad` |
| `.held` | 被拦下内容的处理区（`.found` 是命中的片段，`.opts` 是按钮） | — |
| `.progress` | 进度条（里面的 `<i>` 用 `style.width`） | — |
| `.reminds`、`.remind`、`.tick` | 提醒和保险箱列表行 | `overdue`、`done`、`vrow` |
| `.admin2`、`.side`、`.side-brand`、`.main`、`.main-head`、`.page`、`.narrow` | 后台外壳；后台进不去时的说明页 | `.side a.nav.on`、`.nav.apart`（回收站）、`.nav.back`；`.page > .sub` |
| `.tiles`、`.tile`、`.cols`、`.todos`、`.todo`、`.chart`、`.legend`、`.hbars`、`.hbar`、`.kv` | 概览里的各块 | `.tile.warn`、`.tile.bad`；`.todo.warn`、`.todo.bad`、`.todo.info` |
| `.toolbar`、`.split`、`.pane`、`.pane-body`、`.pane-title`、`.detail`、`.preview`、`.why-box`、`.bulk`、`.pager` | 文档列表页 | `.why-box.bad` |
| `.table`、`.table-wrap`、`.table-foot` | 表格 | `.table.mid`、`.table.trash`；`tr.click`、`tr.sel`、`th.sortable`（`on`）、`.pick`、`.num`、`.t`、`.s` |
| `.sysrow`、`.form` | 系统页里的一行；卡片里的表单 | — |
| `.sugg`、`.dupe`、`.pick-tag` | 分类建议的一行；疑似重复的一组和里面可选的标签 | — |
| `.trash-note`、`.left-days` | 回收站工具栏的说明、“还留 N 天” | `.left-days.soon` |
| `.help-body`、`.copy-box`、`.keys`、`.keys-note`、`kbd` | 帮助对话框 | — |
| `html.mini`、`.mini-hint` | 小窗口（第 8.2 节 M6） | — |

---

## 7. PWA 与手机

### 7.1 清单 `manifest.webmanifest`

- `name`“pkbs 个人知识库”、`short_name`“pkbs”、`id`/`start_url`/`scope` 都是 `/`、`display: standalone`。
- 图标：192、512、512 maskable 三个 PNG。iOS 用 `index.html` 里的 `apple-touch-icon`。
- `share_target`：`action: /share`、`method: POST`、`enctype: multipart/form-data`，参数 `title`、`text`、`url`，文件字段名 `files`，接受 PDF、图片、纯文本、Markdown、HTML、docx。
- 响应的类型是 `application/manifest+json`；CSP 里有 `manifest-src 'self'`。

安装到主屏幕和分享目标都要求 HTTPS（或 localhost）。`mobileHelp()` 在非安全上下文时会显示警告。

### 7.2 service worker 只做一件事

`sw.js` 的 `fetch` 处理器只拦 `POST /share`，其余请求一概不管（不 `respondWith`，照常走网络）。**不缓存页面、脚本、接口**，所以没有“页面是旧的”这类问题；断网时页面本来也用不了。

`install` 时 `skipWaiting()`，`activate` 时 `clients.claim()`：新版本立即接管。
`app.js` 只在安全上下文里注册它，注册失败静默（后果只是不能从分享菜单收文件）。

**不要给它加离线缓存。** 加了之后升级 kb 时用户会拿到旧的 `app.js`，而接口已经是新的。

### 7.3 分享目标的流程（安卓 Chrome、Edge）

```
别的应用点“分享”→ 选 kb
  → 浏览器向 /share 发 multipart POST（title、text、url、files…）
  → sw.js 拦下：
       title/text/url 各截到 4000 字符，放进查询参数
       files 取前 10 个非空文件，存进 Cache Storage "kb-shared-v1"
           键是 /_shared/0、/_shared/1…；Content-Type 和 X-Name（URL 编码的文件名）在响应头里
           存之前先清掉上一次没取走的
       303 跳到 /?share=1&title=…&text=…&url=…&files=N
  → 页面加载，readShare() 读参数并清地址栏
  → Home() → takeShare() 进添加模式、预填、从缓存取回文件（取一个删一个）
  → 用户点“添加”
```

service worker 没生效时（刚安装、被系统清掉）由服务器的 `Handler._share` 兜底：同样取出 `title`、`text`、`url` 跳到 `/?share=1&…`，**文件丢弃**。它不需要登录，也不写入任何东西。`GET /share?title=&text=&url=` 也走这个兜底。

共享的文件只在浏览器本地的 Cache Storage 里停留，直到页面取走；它们真正上传是在用户点“添加”之后，走普通的 `/v1/add`。

### 7.4 iOS 的替代做法

苹果不让网页应用出现在分享菜单里。`mobileHelp()` 给了两种办法，原理都是“打开 `/?share=1&url=…`”，用的是浏览器里已有的登录，**不需要把令牌写进快捷指令或书签**：

- **快捷指令**：新建一个，开启“在共享表单中显示”、只接收 URL；两个操作：“URL 编码”（输入选“快捷指令输入”）、“打开 URL”，地址是 `<中心机地址>/?share=1&url=` 加上“已编码的 URL”变量。
- **书签脚本**：把一个书签的网址换成
  `javascript:location.href='<中心机地址>/?share=1&url='+encodeURIComponent(location.href)+'&title='+encodeURIComponent(document.title)`。
  电脑浏览器同样适用。

“添加到主屏幕”在 Safari 里手动做（分享按钮 → 添加到主屏幕）。`index.html` 里的 `apple-mobile-web-app-capable` 等几个 meta 就是为它准备的；`viewport-fit=cover` 加上 CSS 里的安全区处理让全屏时不被刘海挡住。

---

## 8. 0.4、0.5 改的地方〔已实现〕

> **0.5.0 发版时的状态：本节全部已实现**（M6 的 `?mini=1` 小窗口在 T11 里做了：`state.mini`、`html.mini` 的样式、窗口得到焦点时全选、输入框空着时 Esc 关窗口）。 逐条的完成情况见 `docs/10-WORKPACKAGES.md` 里 T13 的状态块。和本节原文不同的两处：N6 里“网址的标签由模型打”改成了“用户也能给标签，旁边的短词自动认成标签”（04 的 7.3，F5 就此修掉）；样式不再手写在 `app.css`，改为从 `design/` 生成（第 1 节的表）。

> 这一节的依据是 `docs/00-PLAN.md` 的 WP4（标签治理）、WP6（界面收口），以及受 WP2、WP5、WP7 影响的界面。发版分两次（总纲 7.2）：N3 的折叠区（T6）和 N8–N10（T6a、T6c、T6d）属于 0.4.0，其余属于 0.5.0。
> 视觉和交互细节**以 `design/SPEC.md` 和 `design/` 里的样稿为准**：主页看 `design/home.html`，手机看 `design/mobile.html`，后台（含“标签”页、分类建议）看 `design/admin.html`，扩展看 `design/extension.html`；变量在 `design/tokens.css`，改动清单在 `design/README.md`，从 `design/index.html` 进。本节只列前端要新增、修改的组件和它们依赖的数据；接口的形状以 `docs/05-API.md` 为准。样子和文案以 `design/SPEC.md` 为准，数据和行为以 `docs/` 为准；设计稿里用到而 `docs/` 没有定义数据来源的元素不显示（总纲 7.1）。

约束不变：不引入框架和构建；继续用 `h()`；遵守第 1.3 节的 CSP 写法；新样式用现有的设计变量。

### 8.1 新增

| # | 组件 | 位置 | 内容 | 依赖的数据 |
|---|---|---|---|---|
| N1 | 后台“标签”页 `Tags(page, param)` | `TABS` 加一项 `['tags', '标签']`；`Admin()` 的分发表加 `tags: () => Tags(page, param)`；路由 `#/admin/tags`，标签页在第三段 `#/admin/tags/<dupes\|single\|all\|alias>`〔T50〕 | 布局〔T50，设计 4.4〕：顶上四个数字块（`#tags-tiles`）——标签（总数，“平均每篇 X 个”，`uses / docs`）、疑似重复（“N 组”，有的时候警示色，“涉及 M 个标签”）、只用过一次（“N 个”，“占 X%”，不是全部时不写 100%、不到 1% 时写“不到 1%”）、别名（“N 条”，“其中合并时记下的 M 条”），都是全部的个数，点了切到对应的标签页（“标签”切到全部标签）。下面一行工具（`#tags-tools`）：`.seg[role=tablist]` 里四个标签页（疑似重复、只用一次、全部标签、别名表，各带数字），左右方向键切换；“找标签”输入框（`#tags-find`）；“重新检查”。一次只显示一张卡片（`[role=tabpanel]`，id 照旧是 `tags-dupes`、`tags-single`、`tags-all`、`tags-alias`）；换标签页用 `history.replaceState` 改地址，不重画整页，刷新后还在这一页；默认疑似重复。“找标签”对当前的标签页生效，换标签页时带着，防抖 250 毫秒：疑似重复、只用一次传体检接口的 `q`（卡片上的数字是 `*_found`），全部标签传 `/v1/tags` 的 `q`，别名表在前端筛（别名和正名都比，筛的时候配置和内置的一起列）；没找到写“没有含“X”的……”。每张卡片按哪个词读的记在 `data-q` 上（浏览器测试等它）。“全部标签”〔T49〕：三列——标签、文档数、别名（不做“最近使用”）。筛选、排序、分页都交给服务器（标签可能有几千个，一次取不完）：筛选用工具行的“找标签”〔T50〕，传 `q`；表头“标签”“文档数”可以点，按名字（升序）或按次数（默认，多的在前），选中的那个带箭头、`aria-sort`；每页 50 个，表格下面和“全部内容”一样“共 N 个 · 上一页 · 2 / 7 · 下一页”。合并、去掉之后重新读，停在原来那一页，页数变少了就退到最后一页。别名列是遇到会自动换成这个标签的写法：体检结果里的别名表按 `tagNorm` 对上正名，和标签本身认成同一个的不列，最多列 3 个，多了写“等 N 个”。每个标签的“看文档”跳到“全部内容”并把标签名填进筛选框；“改名”〔T49〕就是合并到一个新名字：对话框“把“X”改名为…”，输入框里先填好 X 并选中，名字没变提示“名字没有变”，和“并入…”一样先用 `dry_run` 说会改几篇（“确认改名，改 N 篇”），再点才改；“去掉”〔T42〕在“全部标签”和“只用过一次”的每一行，调 `POST /v1/admin/tags/remove`，和合并一样就地确认：先用 `dry_run` 取到会改几篇，按钮变成实心的“确认去掉，改 N 篇”，8 秒不点变回去，再点才改。“只用过一次”〔T45〕每行有多选框，表头全选；选了之后表格上方出现批量栏（`.bulk`）：“按建议并入”只管有 `suggest` 的，按 `suggest` 分组各调一次合并（记别名）；“从文档上去掉”调一次去掉；接口一次最多 50 个，多了分几次调。两个按钮都就地确认（`bulkButton`），选择一变就重画、变回去；做完重新读，还在列表里的照旧选中。“体检”区：疑似重复的分组按把握分三档显示（`confidence`：`sure` 确定、`likely` 疑似、`unlikely` 可能不是重复，排最后），每组预选 `suggest` 作为保留的那个，其余合并进它，说明写“留下 X，其余并进去”，X 跟着单选变〔T47〕；每组有“不是重复”，点了这一组不再出现；“可能不是重复”那一档默认收起，前两档下面一行“还有 N 组可能不是重复”，点了展开、再点收起〔T47〕；只用过一次的标签，`suggest` 不是空串时显示“并入 <suggest>”。“重新检查”〔T47〕就是重新读体检结果，读完提示“检查完了：N 组疑似重复，M 个只用过一次。”；“按建议全部合并（N 组）”〔T47〕只算 `sure` 那一档，没有时不显示：前端先对每组用 `dry_run` 算篇数，弹对话框列出每组“旧写法 → 留下的”和一共会改几篇，确认后逐组调合并（`alias` 默认），提示“合并了 N 组，改了 M 篇。”，重新读；中途失败就提示错误、重新读。逐组合并按 SPEC 就地确认：先用 `dry_run` 取到影响多少篇，按钮变成“确认合并，改 N 篇”，旁边的“不是重复”变成“取消”〔T47〕，8 秒不点变回去，不弹对话框，`alias` 默认 true；“记进别名表”的勾选项只在手动“并入…”的对话框里（默认勾，对应 `alias`）。别名表：只有合并时记下的那些有“删除”按钮，`kb.toml` 里写的和内置的没有。体检每样只列前 200 个（`limit=200`）；卡片上的数字、“检查完了”的提示、侧栏的数字用 `duplicates_total`、`singletons_total`，截断了的卡片标题旁说明“先列出前 200 个；后面的用“找标签”找，或处理完点“重新检查””〔T49、T50〕；“只用一次”〔T51〕不截断，分页：每页 100 个（`singletons_limit=100&singletons_offset=…`），表格下面“共 N 个 · 上一页 · x / y · 下一页”；多选只管这一页，翻页、换“找标签”的词就清掉；合并、去掉之后停在原来那一页，去空了退到上一页；换了词回到第 1 页。侧栏“标签”旁的数字和概览页“需要处理”里的那一行来自 `overview.tags_check`（每月体检的结果；`kb tags check` 和能看私密文档的令牌在后台读体检时也会更新它〔T47〕，所以在这一页合并、去掉之后数字就跟着变） | 标签列表 `GET /v1/tags?limit=50&offset=…&sort=…&q=…`；体检 `GET /v1/admin/tags/check?limit=200&singletons_limit=100&singletons_offset=…&q=…`（对应 `kb tags check`）；合并 `POST /v1/admin/tags/merge {from, to, alias, dry_run}`（对应 `kb tags merge <旧>… --to <新>`）；去掉 `POST /v1/admin/tags/remove {tags, dry_run}`（对应 `kb tags remove`）；不是重复 `POST /v1/admin/tags/notdup {a, b}`；记别名 `POST /v1/admin/tags/alias`，删别名 `DELETE /v1/admin/tags/alias {alias}`。权限见 `docs/08-SECURITY.md` 第 9 节 |
| N1a | 〔T65〕`Tags` 里的 `load(recheck)` | 疑似重复分页：`DUP_PAGE` = 50、`dupOffset`，请求带 `duplicates_offset`；这一页空了退到最后一页；找标签换了词回到第 1 页。“重新检查”带 `fresh=1`。“按建议全部合并”：组数取 `duplicates_sure`；别的页上还有“确定”的组时先按 `limit=500` 把它们都取来；`mergingAll` 为真时 `load()` 什么都不做（免得打字把进度那一行画没了），做完再读；这一轮里合并过的标签（按 `tagNorm`）再出现在后面的组里就跳过，提示里说跳过了几组 |
| N1b | 〔T66〕`Tags` 里的多选 | 〔T74〕分几批真改时中途出错，`partway` 把提示改成“做到第 3 / 4 批时出错：…。前 2 批已经改了，不回退；列表重新读过了，没做完的可以再做一次。”，三处分批的地方都走 `batch`。`picked`（只用一次）、`pickedAll`（全部标签）是 `Map`（名字 → 那一行的数据），翻页、换排序、找标签都不清；`PICK_MAX` = 200，满了 `pickFull()` 提示。批量栏 `.bulk`：`b` 里写“已选 N 个（其中 M 个不在这一页）”；`[data-act=merge-picked-to]`（只在全部标签，至少两个，`mergePickedTo()` 对话框里 `[data-keep]` 点一个留下或另填）、`[data-act=merge-picked]`（只用一次）、`[data-act=remove-picked]`、`[data-act=only-picked]`（`onlyPicked` / `onlyAll`：只列选中的，翻页行写“只列出选中的 N 个”）、`[data-act=unpick]`。`show(k, focus, sure)`：带着选中的离开这两个标签页先 `dialog`（“留在这里 / 切过去”），切过去清空。超过 50 个按 `chunks()` 分次调接口，`bulkButton` 的 `say(i, n)` 把按钮写成“正在算 / 正在处理 i / n…”；篇数用 `tally()` 按返回的 `files` 去重 | `POST /v1/admin/tags/remove`、`/merge`（`files`） |
| N2 | 分类建议队列 | 放在“分类”页 `Categories` 的上方（样式见 `design/admin.html`） | 模型想新增的分类只进这个队列，不自动生效（WP4）。每条：建议的名字、说明、来自哪几篇文档（最多 5 篇例子，都是落进 `_unsorted`、在待确认里的）、出现次数。动作：“采纳”按钮（加进分类表，等于现有“新增分类”并预填，填成分类表的最后一行，提示“点‘保存’后生效”，走现有的 `PUT /v1/admin/settings`，不加新接口；说明为空要先填；服务器只把这条建议去掉，不动文档）、忽略。每条建议里直接有一个勾选项“保存时把这 N 篇归到这个分类”（不弹对话框）：N 是例子里仍在待确认的篇数，默认勾上；采纳后点“保存”时，勾着的就由前端逐篇调 `POST /v1/admin/items/<id>/approve {category}`；N 是 0 时不显示这一项 | 建议列表 `GET /v1/admin/categories/suggestions`；忽略 `POST /v1/admin/categories/suggestions {name, action: "ignore"}`；采纳 `PUT /v1/admin/settings` |
| N3 | 编辑抽屉里的历史版本 | T6：`editDrawer()` 正文框下方，一个可折叠的区块，只有查看和恢复。T13：改成设计稿的样子，抽屉里第二个标签页“历史版本”（不带数字；正文能在网页里改时才有这两个标签页），多一个“和当前的差别”（前端把两份正文按行比，`lineDiff()`、`diffView()`，不加接口）。不做“版本冲突”提示 | 人工改正文时旧版存到 `versions/<id>/<UTC 时间 YYYYMMDD-HHMMSS>.md`，留最近 10 版（WP2）。列出各版的时间、字数；点一版，下面显示它和编辑框里现在的内容差在哪（只读）；“填回正文”把它填回正文框，由用户再点保存（恢复本身也会产生一个新的旧版）。注意这和后台详情里现有的“以前的版本”（`previous_versions`，是内容更新前的**原件**）不是一回事，文案要区分；详情接口里这个旧字段从 `versions` 改名为 `previous_sources`，前端读它的地方同步改 | `GET /v1/items/<id>/versions`（版本列表）；`GET /v1/items/<id>/versions/<ts>`（读取某一版正文） |
| N4 | 结果里的代码块数量 | `Result()` 的元信息行；后台 `Items` 的详情面板（标题下面类型、分类那一行的后面，T56） | frontmatter 新增 `code_blocks`（个数）（WP2）。大于 0 时显示“N 段代码”。`/v1/find` 的结果和详情接口都带这个字段 | `code_blocks` 字段 |
| N5 | 清洗被放弃的提示 | `taskRows()` 的原因行；后台详情 | 冻结校验对不上时会“放弃这次清洗的结果，用没有清洗的版本入库并记一条原因”（WP2）。原因的文字是“代码块校验未通过，已退回未清洗版本”，走现有的 `reasons` 显示；不加标记，也不加别的界面 | 现有的 `reasons` |
| N6 | 网址的简介和标签 | 网址类结果的显示；“网址”文档的阅读区 | 存为网址时由模型生成一句简介和 3–6 个标签（WP5）。列表里每条网址显示简介和标签（它们是该列表项的缩进续行，用 `md()` 渲染就行，不加字段）；图标 0.4 不显示（地址只记在行末的 HTML 注释里，内容安全策略不允许加载外站图片）。网页的 `/网址` 和书签导入不带 `describe`、不生成简介。同时修掉第 3.5 节提到的现状（F5，归 T13）：在主页用 `/网址` 存文字里的链接时，标签框的内容没有发出去 | 文档正文里的续行；任务结果见 05 的 `linkinfo` |
| N7 | 图片的来源 | `Result()` 的元信息行（最后一项）；后台 `Items` 详情的“图片来源”一行（T56） | 图片入库时记录 `origin_url`、`origin_title`（WP5）。显示“来自 <页面标题，没有时写网址>”（截到 60 字，`originLink()`），链接到来源页（只认 http/https，`target=_blank rel="noopener noreferrer"`；别的协议只显示文字） | `origin_url`、`origin_title` |
| N8 | 存在本地的正文图片〔T6a，已实现〕 | 阅读区（主页读文档、编辑抽屉的预览、后台详情）里 Markdown 的图片 | 现在 `md()` 渲染出的外站图片会被 CSP 拦住（`img-src 'self' data:`），显示不出来。T6a 之后：详情接口返回 `assets: {远程地址: 文件名}`；渲染时命中的图片把 `src` 换成 `/v1/items/<id>/assets/<文件名>`（同源，用会话 Cookie 取），加 `loading="lazy"` 和原来的说明文字；没命中的不产生 `<img>`，显示成一行“图片（没有存下来）”加原地址的链接（只认 http/https，`target=_blank rel=noopener`）。不放宽 CSP。图片宽度不超过阅读区，点一下在新标签页打开本机的那份 | `GET /v1/items/<id>` 和 `GET /v1/admin/items/<id>` 的 `assets`（05 的 5.5） |
| N9 | “模型调用”表〔T6c，已实现〕 | 后台“查询统计”页 `Stats`，放在现有四张表后面 | 一张小表：日期、外部模型（次数、输入 token、输出 token）、本地模型（同样三列），新的在前，行数跟着页面上选的时间段。表头旁边写今天的次数和上限（“今天外部 31 次 / 上限 200”；没设上限时只写次数）。只显示次数和 token 数，不折算成钱。没有任何调用时显示空态“这段时间没有调用过模型” | `GET /v1/admin/stats` 的 `llm`（05 的 5.5） |
| N10 | 备份是否验证过〔T6d，已实现〕 | 后台概览 `Overview` 和系统页 `System` 里备份那一行 | 上次备份时间后面加一个状态：`verified` 为真显示“已验证”；为假显示警告色的“验证没过（N 个问题）”，并出现在概览的“需要处理”里；没有这个字段（用了 `--no-verify`，或是 0.3 做的备份）什么都不加 | `GET /v1/admin/overview` 的 `last_backup.verified`、`problems` |

### 8.2 修改

| # | 位置 | 改动 |
|---|---|---|
| M1 | 全局间距、状态、空态 | WP6：“主页和后台按 `design/` 里的规格统一间距、状态和空态”。逐页对照样稿。建议先把间距做成变量（现在是写死的数值），再替换 |
| M2 | 所有 `.empty` | 空态的文案和结构按 `design/SPEC.md` 统一。现有的空态分散在 `doReminders`、`doVault`、`doRecent`、`submit`、`Overview`、`Tasks`、`Items`、`Stats` 里 |
| M3 | 加载、错误、禁用状态 | 统一“加载中”（现在有“读取中…”“加载中…”“查找中…”“正在提交…”几种写法）和错误条的样式 |
| M4 | 标签输入（添加设置区的 `tags`、编辑抽屉的 `tags`、后台 `archivedActions` 的 `tags`） | WP4 要求优先复用已有标签。输入时提示已有标签：数据用 `GET /v1/tags`，前端按前缀和包含过滤，不加接口；样子按 `design/SPEC.md`。每个标签最长 40 个字符、每篇最多 10 个。用户手动改过的标签（frontmatter 的 `tags_by: user`、`tags_at`）重新处理时不覆盖，这是服务器的事 |
| M5 | `app.css` 的旧块 | 清掉确认不再使用的 0.2 类（第 6.1 节末尾的清单）；两份重复的颜色值保持同步 |
| M6 | 扩展的“调出输入框”小窗口 | WP3（T11）：扩展开一个小窗口加载 `<中心机>/?mini=1`（参数在 `?` 后面，不放在 `#` 后面：`route()` 只从 `location.search` 读参数）。页面加载时读一次，记到 `state.mini`，之后换路由不丢。`state.mini` 为真时：`<html>` 加类 `mini`（样式是 `design/web.css` 里的 `html.mini`；样子见 `design/SPEC.md` 5.5）；顶栏留着，收到 48px 高；不显示字标和每周一行回顾，快捷入口下面多一行按键说明（`/` 命令、Ctrl+I 添加、Esc 关闭窗口，搜过之后不显示）；`.stage` 没有顶部留白，搜索框吸顶；加载完光标在输入框里；`window` 每次得到 `focus` 时把输入框全选（扩展第二次按快捷键只把窗口调到前面，全选靠这个）；Esc 逐层退完（菜单、内容、添加模式、结果都没有了）再按一次调 `window.close()`。没登录时和普通页面一样，右上角是“登录”，按回车或点加号弹登录框；登录后还是小窗口 |
| M7 | `shortcutsHelp()` | 有新快捷键或命令时同步更新这张表。0.4 加两个：`Ctrl/⌘+K` 回到输入框并全选，`?` 打开快捷键表（焦点在输入框里时 `?` 照常输入） |
| M8 | 空库引导和快捷入口上的数字 | `GET /v1/me` 加 `counts: {items, later}`（只数这个令牌看得到的文档，见 05）。`items` 是 0 时主页显示空库引导；“待看”入口上的数字用 `later`（T13） |
| M9 | 结果里的“N 处未核实” | 沿用现有的 `unverified_count`，不加字段；0 时不显示徽标 |

### 8.3 明确不做（`docs/00-PLAN.md` 第 5 节）

输入框里“提问”、阅读器高亮批注、两级分类的界面、多用户、保险箱的附件和自动填充、前端框架和构建。另外 0.4 不做（总纲 7.1）：失败条目的“改存为网址”、编辑时的“版本冲突”提示、标签的“最近使用”、网址的图标、后台改 `[tags.aliases]`。设计稿里有这些也不显示。有人提这类需求时指回 PLAN。

---

## 9. 前端开发的检查清单

### 9.1 写代码时

- [ ] 没有新增 `innerHTML`、内联事件属性、`setAttribute('style', …)`、`eval`、外部资源。
- [ ] 请求都走 `api()`。
- [ ] 接口返回的字符串只作为 `h()` 的子节点或属性值；作为 `href` 时先确认是 `http(s)://`。
- [ ] 注册了全局监听、定时器、轮询的，清理函数已推进 `state.cleanup`。
- [ ] 改了状态之后调了 `update()`（主页）或重新 `load()`（后台）。
- [ ] 改颜色、加变量：改的是 `design/tokens.css`（深色值有两处，新变量三段都加，第 6.3 节），然后运行了 `make sync`；没有直接改 `app.css`。
- [ ] 改了 `kb/web/vault.js` 或 `sodium.js`：运行 `scripts/sync_templates.py` 同步到 `extension/`，并确认与 `kb/vault.py` 的格式仍然一致（`docs/08-SECURITY.md` 第 7 节）。
- [ ] 新增静态文件：在 `kb/server.py` 的 `STATIC` 表里登记，否则是 404。
- [ ] 新增命令：先在 `tests/vectors/commands.json` 的 `table` 里加（名字和别名以它为准；别名不能和已有的重复，要有一个单字母的），再在 `rules.js` 的 `CMDS` 加一行；`app.js` 的 `CMD_ICON` 给它一个图标；能存的类型还要同步 `detect()` 的命令清单和 `KINDS`（“识别为”的选项）；`submit()` 的分发、`shortcutsHelp()` 视情况同步。

### 9.2 改完手动走一遍

启动一个测试库的 `kb serve`，用浏览器开发者工具的**控制台**看着（CSP 违规会在这里报错）。浅色、深色各看一眼；宽屏和 ≤640 px 各看一眼。

登录和权限
- [ ] 未登录打开首页：有“登录”按钮；点加号弹登录框；错误令牌显示错误、不清空输入框。
- [ ] 只读令牌：能搜、能读；点加号提示没有写权限；结果上没有编辑按钮；快捷按钮里的“提醒”“加密”点了是 403 的错误条。
- [ ] 写权限令牌：没有“进入管理”。管理员令牌：有。
- [ ] 退出登录后回到未登录状态。

查找
- [ ] 输入词回车出结果；筛选条出现；改任何一个筛选自动重搜。
- [ ] 展开一条结果读流程卡，“读原文”“继续读”到文末。
- [ ] 中文输入法组字时按回车不触发搜索。
- [ ] `/` 调出菜单，↑↓ 移动，Enter/Tab 选中，Esc 关闭；`/g ` 加空格直接生效；空输入框退格逐个去掉小块。
- [ ] `/最近`、`/最近 7`、`/最近 某词`；`/待看`；选一个分类不输词（按时间列出）。
- [ ] Esc 逐层退出到初始状态。

添加
- [ ] 贴一个普通链接 → 识别为网页；贴 GitHub 仓库地址 → 开源；一句短话 → 备忘；一段带换行的长文 → 笔记；“链接 + 一大段文字” → 笔记。
- [ ] 逐个切换“识别为”，对照第 3.5 节的表看各行的显隐。
- [ ] 提交网页：进度条走完，结果行状态正确；提交备忘：立即显示“已入库”。
- [ ] 拖入文件、粘贴截图、“选择文件”；超大文件和空文件有提示。
- [ ] `/导入`：出现“选择文件夹”；拖入链接清单后出现预览。
- [ ] `/提醒 明天 9 点 测试`：时间框自动填好；手动改时间后再改文字，时间不被覆盖；提交后出现在 `/提醒` 里；完成、推迟、删除都生效。
- [ ] 用 `/笔记` 提交一段含假密钥的文字（例如 `password: Abc12345xyz`）：结果是“已拦下”，四个处理按钮都能用。同样的内容不加命令、作为备忘提交时不会被拦，只在结果里多一句提醒（备忘不外发，服务器 `_add_direct` 只提示）。
- [ ] Ctrl+Enter 在输入框里、在备注框里都能提交。
- [ ] 提交失败（比如停掉服务再点）时输入内容还在。

编辑
- [ ] 铅笔打开抽屉；只改标题保存，结果里的标题跟着变；不改直接点保存等于关闭；删除后那一行消失；Esc 关闭。

保险箱（要在 localhost 或 HTTPS 下）
- [ ] `web_unlock = false`：`/加密` 能存；列表里没有“查看”，有 `kb vault show <id>`；没有保险箱时“添加”禁用并有提示。
- [ ] `web_unlock = true`：第一次存时建保险箱并显示恢复码；“查看”要主密码，错的提示“主密码不对”；内容显示后 60 秒自动关；“锁上”后再看要重新输。
- [ ] 用 `kb vault show <id>` 能解开网页存的条目；用 `kb vault add` 存的条目网页能解开（验证两端格式一致）。
- [ ] 开发者工具的网络面板里，存入和查看的请求体、响应体中都没有明文和主密码。

分享
- [ ] 打开 `/?share=1&url=https://example.com&title=测试`：进入添加模式，链接和备注已填好，地址栏变回 `/#/`，**没有自动提交**；刷新后不再带入。
- [ ] 未登录时打开同样的链接：登录后内容仍然被带入。

后台（窗口宽度 ≥ 1000）
- [ ] `TABS` 里的每一页都能打开，没有报错。
- [ ] 待处理：J/K 移动、A 确认、X 丢弃（弹确认）；批量勾选后批量条出现。
- [ ] 全部内容：排序、翻页、按类型和分类筛选；改标题、移分类、删除。
- [ ] 令牌：新增（明文只显示一次）、吊销；当前令牌没有吊销按钮。
- [ ] 分类：新增一个并保存，主页的斜杠菜单里出现它。
- [ ] 系统：“运行检查”弹出结果；改一个阈值并保存。
- [ ] 把窗口拖到 1000 以下再访问 `#/admin`：显示“请在电脑上使用”。

### 9.3 不能破坏的行为

1. 文档内容永远按纯文本进页面。`md()` 不解析 HTML；`inline()` 的链接只认 http/https。
2. 页面在现有 CSP 下零违规。不为了省事去放宽 `SECURITY_HEADERS`；确实要改 CSP 的，先在 `docs/08-SECURITY.md` 里写明理由。
3. 令牌不进 `localStorage`、不进 URL、不进任何前端存储。登录态只靠 HttpOnly Cookie。
4. 保险箱：主密码和明文不出现在任何请求里；密钥只在内存里；`web_unlock` 关着时页面上不出现输入主密码的入口。
5. 分享、书签带进来的内容只预填，不自动提交。
6. 输入法组字时的按键不触发提交和菜单操作（`e.isComposing`）。
7. 提交失败时不清空用户的输入。
8. service worker 不缓存页面和接口。
9. 手机（≤640 px）上查找、阅读、添加可用；输入控件字号不小于 16 px。
10. 键盘能完成主流程：`/` 聚焦、Ctrl+I 切换、Enter/Ctrl+Enter 提交、Esc 退出；对话框能用 Esc 关。
11. 只读令牌看不到写操作的入口；写权限令牌看不到后台入口。界面隐藏只是体验，服务器的检查才算数——新接口必须在服务器上做权限检查。
12. 切换路由后没有残留的定时器、轮询、全局监听。

---

## 10. 0.6 改的地方〔T15–T22，已实现〕

> 样子和文案以 `design/SPEC.md` 的 3.14–3.19、4.5 和样稿 `design/home.html` 的 I 区、`design/admin.html` 的 K 区为准；数据以 `docs/05-API.md` 第 7 节为准。新样式已经写在 `design/components.css` 末尾的“0.6”一段里（随 `scripts/sync_templates.py` 进了 `app.css`），实现时直接用这些类名，不另写。
> 约束不变：不引入框架和构建；继续用 `h()`；遵守 1.3 的 CSP 写法。

### 10.1 新文件 `kb/web/rules.js`（T15）

纯函数，不碰 DOM，浏览器和 Node 都能加载（文件末尾 `if (typeof module !== 'undefined') module.exports = {...}`）。`index.html` 里在 `app.js` 之前用 `<script src>` 引入；静态文件路由加一项（service worker 不缓存任何文件，没有清单要改）。

| 导出 | 说明 |
|---|---|
| `CMDS` | 从 `app.js` 挪过来的命令表，每行加第 7 项 `findOnly`（排行、回顾为真） |
| `matchCommands(token, addMode)` | 返回命中的命令行数组，规则和顺序见 `tests/vectors/commands.json`；当前模式下不能用的命令仍然在结果里，由菜单置灰 |
| `commandBlocked(row, addMode)` | 这条命令在当前模式下不能用的原因，能用时是空字符串：“导入”只能在添加时用；“最近”和 `findOnly` 的命令只能在查找时用 |
| `findCmd(word)` | 整个词正好是某条命令的名字或别名（不分大小写）时返回那一行 |
| `splitTags(text, loose, exact)` | 网址旁边的文字分成标签和说明，和 `kb.quick.split_tags` 同一套规则，用例 `link_tags.json`。去重用 `tagNorm`（T44） |
| `tagNorm(t, exact)`、`TAG_EXACT` | 两个标签是不是同一个（T44）：和 `kb.tags.norm_key` 同一套规则，用例 `tag_norm.json`。`exact` 是区分大小写的写法，`app.js` 的 `exactTags()` 给 `/v1/me` 的 `case_sensitive_tags`，没有时用内置的 `TAG_EXACT`。扩展 `lib.js` 里有同样的 `KB.tagNorm`、`KB.TAG_EXACT`，用例相同 |
| `secretHint(text)` | 04 的 10.3；返回类型名或 `null` |

`app.js` 里原来的 `CMDS`、`findCmd`、`splitTags` 和菜单过滤、置灰那两行都改成用这些导出，`app.js` 里不留第二份。

### 10.2 新增

| # | 组件 | 位置 | 内容 | 数据 | 任务 |
|---|---|---|---|---|---|
| P1 | `/排行` `doRepos(q)` | 命令表加 `['排行', 'ph top rank p', …, findOnly]`；`submit()` 的分发加一支 | 样稿 I5。标题行：`N 个开源项目 · 按星标数 · 星标数最近一次更新是 <refreshed_at>`，右边排序下拉（星标多的在前 / 最近有提交的在前 / 最近存入的在前）。每行：序号、标题（点开是阅读区，和普通结果一样）、星标数（`fmtStars`：不到 1000 原样，否则一位小数加 k，整数时去掉 `.0`）、分类、语言、最近提交、`archived` → 徽标“已归档”、`stale` → “久未更新”、备注。底部“再显示 50 个”（`offset`）。分类小块可以叠加（`category`）。空态：“还没有收藏开源项目。点左边的加号，粘贴一个 GitHub 地址。” | `GET /v1/repos` | T18 已实现。选了 `/排行` 就直接列出（不用再按回车）；“再显示 N 个”的 N 是剩下的数，最多 50 |
| P2 | `/网址` 有词时 `doLinks(q)` | `submit()` 里 `cmd === '网址' && q` 的分支，原来调 `/v1/find type=link` | 样稿 I6、I7。标题行写明在哪里找；网站小块（`domains`，最多 5 个加“其他”，“其他”不可点）；点一个置 `domain` 重新请求，再点取消。每行：标题是真正的链接（`target=_blank rel="noopener noreferrer"`，只认 http/https）、主机加路径（绿色）、来自哪里（书签的主题，或“已入库的网页 / 开源项目 / …”，可点：书签打开那篇网址文档，文档打开阅读区）、日期、标签、说明；右侧“复制网址”。命中的词加粗（前端按 `q` 的词做，转义后再加 `<mark>`——用 `h()` 拼节点，不拼字符串）。空态：“没有找到带‘<词>’的网址。去掉一个词，或者不带 /网址 在全部内容里找。” | `GET /v1/links` | T18 已实现。和左边不同的：网站小块只在命中多于一个网站、或正在筛选时出现；“来自哪里”和“已入库”点了是就地换成那一篇并展开阅读区，上面有“← 回到网址列表”；筛选时多一个“清除” |
| P3 | 阅读区的“库里相关的”（`Result()` 里用 `relatedFor(id)` 取、`relatedList(items)` 画） | `Result()` 展开阅读区时，在正文和底部按钮之间 | 样稿 I8。阅读区打开后再请求（不挡正文）；`items` 为空就不渲染任何东西；请求失败静默。每条：标题（点了在当前列表里就地打开这篇的阅读区——实现为把它插到当前结果下面展开；简单起见可以直接把输入框清空、按 ID 打开）、类型小块、理由（`reasons` 用“ · ”连起来）、存入日期 | `GET /v1/items/<id>/related` | T19 已实现。相关的和正文各取各的（正文读不出来时相关的照样显示）；点一条是把那一篇插到当前结果下面并展开，再点同一条只是滚过去；每篇文档在这次打开页面期间只问一次 |
| P4 | 提交之后的“库里相关的” | `taskRows()`：状态变成 `archived` 的行 | 样稿 I9。每个已入库的条目各请求一次（一批超过 10 条时只给前 10 条请求）；有结果才出现一行 `<details>`“库里相关的 N 篇”，第一条默认展开。直存的类型（备忘、网址、提醒、加密）不显示 | 同上 | T19 已实现。点其中一条：那一篇列在处理卡片下面并展开 |
| P5 | `/回顾` `doReview(q)` | 命令表加 `['回顾', 'hg review h', …, findOnly]` | 样稿 I2–I4。`q` 是 1–2 位数字时作为天数；标题行右边“7 天 / 30 天”切换。三个数字卡片（存入带每日小柱、待看还没看、待处理——只在返回里有 `pending` 且三个数之和大于 0 时显示第三张）；“存了什么”“常用标签”两行（标签小块点了等于搜这个标签；T40 起改成用这个标签列出）；“放得最久的待看”（复用待看的行，带“标为已读”）；“以前存的，也许现在用得上”（普通结果行加一行理由 `.why-here`，右上“换一批”把 `seed` 加一）。`empty` 为真时按 I4。只读令牌没有第三张卡片。〔T21 实现：回顾页不显示筛选行（类型、分类这些对它没有意义）；输入框的占位文字换成“后面可以跟天数，例如 30”；小柱只在 7 天以内画；“换一批”不闪骨架屏；“去处理”只给管理员、而且窗口够宽能进后台时才有〕 | `GET /v1/review` | T21 |
| P6 | 空闲主页的一行回顾 `.weekline` | `Home()` 空闲状态，快捷入口下面、到期提醒上面 | 样稿 I1。条件：已登录、`counts.week_added > 0 \|\| counts.later > 0`、`localStorage['kb-review-seen']` 不是当前 ISO 周、不是小窗口模式。文案：“这一周存了 N 篇，待看里有 M 篇还没看”（哪个是 0 就省掉哪半句）。“看回顾”等于执行 `/回顾`；叉号只记下本周已看。两个动作都写 `kb-review-seen` | `GET /v1/me` 的 `counts` | T21 |
| P7 | 后台“回收站”页 `Trash()` | `TABS` 末尾加 `['trash', '回收站']`（和“系统”之间留一个间隔）；侧栏角标用 `overview.trash.count`，为 0 不显示 | 样稿 K1–K4。表格列：多选、文档（标题、类型 · 来源）、原来在（分类；`was` 不是 `archived` 时是徽标“丢弃的草稿”）、删除时间 · 设备、到期（“还留 N 天”，N ≤ 3 用警示色）、“放回去”“彻底删除”。工具栏：筛选框、一句说明、“清空回收站”（有多选时变成“彻底删除 N 篇”）。清空和彻底删除都要确认（K3，焦点默认在取消上）。`keep_days` 为 0 时整页是一个空态：“回收站已关闭。删除的内容会直接删掉。在 kb.toml 的 [trash] keep_days 里打开。” | 05 的 7.4 | T20 已实现。“去看看”：放回成已入库的跳到“全部内容”并按 ID 筛出它，放回待处理的跳到“待处理”。筛选框有内容时不改侧栏角标。私密条目标题旁有“私密”徽标 |
| P8 | 删除后的“撤销” | 所有调用删除接口的地方：`editDrawer` 的删除、结果的更多菜单、后台 `Items` 的删除和批量删除、待处理的“丢弃” | 样稿 I10。返回里 `trashed` 为真时提示条带“撤销”按钮，停留 8 秒（普通提示是 4 秒）；点了调 `POST /v1/items/<id>/restore`，成功后刷新当前列表并提示返回的 `message`。批量删除的提示条写“已删除 N 篇，30 天内可以在回收站找回”，撤销逐条调。`trashed` 为假时照旧 | 05 的 7.4 | T20 已实现：`toast(msg, bad, {label, run})` 加了第三个参数；`goneToast(res, okMsg, after)` 是所有删除入口共用的。主页结果里被删的那一行是隐藏、撤销后原地显示（不重新查找）。确认框的第二句由 `trashNote()` 按 `state.me.trash_days` 给 |
| P9 | 短输入的“放进保险箱”提示 | `Home()` 添加模式的设置面板，`detect()` 之后 | 样稿 I11。识别为“备忘”或“笔记”且 `secretHint(text)` 有值时，面板里出横幅。标题按类型：`credential` → “看起来是账号和密码。”，`conn_string` → “看起来是带密码的连接串。”，`api_key`、`private_key`、`password` → “看起来是密钥或密码。”；后半句固定“备忘是明文保存的，能被查到，也会进备份。放进保险箱更合适。”（识别为笔记时把“备忘”换成“笔记”，并加一句“笔记还会交给模型处理”）。按钮“改为加密”置 `cmd = '加密'`；输入多于一行且第一行本身不像密码时，把第一行预填进标签框（标签是明文，所以只有一行时留给人自己写）。**已实现（T17）**，和这里不同的一点：保险箱还没建立或网页不能加密存入时按钮不换成“怎么用保险箱”——照样是“改为加密”，点了之后加密面板里现有的那行说明会写清楚该去哪里建（提示阶段不为了知道保险箱状态去发请求） | 无请求 | T17 |
| P10 | 提醒时间已过 | 添加模式识别为“提醒”时的设置面板 | 样稿 I12。`/v1/reminders/parse` 返回 `in_past` 时：横幅“<认出的时间> 已经过了（现在是 <时:分>）。改一下时间再存。”，时间框 `aria-invalid`，“添加”禁用；下面三个快捷按钮“1 小时后 / 今晚 8 点（已过 20 点则明晚 8 点）/ 明天 <原钟点>”，点了把时间框填上并解除禁用。用户手动把时间框改成未来的时间同样解除 | `POST /v1/reminders/parse` | T16 |

### 10.3 修改

| # | 位置 | 改动 | 任务 |
|---|---|---|---|
| Q1 | `api()` | 对 `POST /v1/add`、`/v1/reminders`、`/v1/vault/items` 接受一个可选的 `idem` 参数并作为 `Idempotency-Key` 发出。`doAdd()` 在点“添加”时生成一次（`crypto.randomUUID()`，没有就用时间戳加随机数），失败后用户再点“添加”且内容没变时沿用同一个。〔T22 实现：一次提交里的几个 `/v1/add` 请求在键后面各加一段（`-m`、`-l`、`-u`、`-fN`），因为服务器只比键不比内容；“内容没变”按输入框、标签、备注、分类、私密、待看、主题、提醒时间、保险箱标签和文件名单比较〕 | T22 |
| Q2 | `shortcutsHelp()` | 命令表多两行（排行、回顾）；说明里的别名例子不变。〔T18 核对：现有的 `shortcutsHelp()` 里没有命令表，只有按键说明，所以这一条没有东西可改；命令从 `/` 菜单里看〕 | T18、T21 |
| Q3 | 被拦下卡片 `held` | 命中类型可能是“连接串”“账号密码”，沿用现有的列表样式；“丢弃”的确认文字加一句“如果里面是真的密钥或密码，记得去把它换掉：备份里可能还留着这份内容”（T17 已实现；T20 起回收站开着时是“回收站和备份里可能还留着这份内容”） | T17、T20 |
| Q4 | 后台 `Settings` | “只能在配置文件里改的项目”里加一行只读的“敏感信息检查”，列出在查的类型和显式清单里缺的（T17 已实现；规则清单属于隐私设置，按 08 的约定不能在网页上改，所以不是多选）；新加一行“回收站保留天数”（数字框，0–365，0 旁边注明“关闭回收站”；T20 已实现，是“系统”页里单独的一张“回收站”卡片，带保存按钮） | T17、T20 |
| Q5 | 手机 | `/回顾` 的数字卡片在窄屏上两列（存入占整行）；`/排行` 的序号列收窄；回收站只在后台，手机上没有。删除后的“撤销”提示条在手机上同样出现 | T18–T21 |

### 10.4 明确不做

主页不加导航、不加“发现”页；回顾不做每周推送；相关不做“它提到了这篇”的反向；排行不做图表；回收站不做手机版。输入框仍然不自动判断“存还是搜”。

## 用词表〔T85〕

界面、扩展、命令行的提示里，同一样东西只用一个叫法。新写的文字照这张表；测试里的断言也按它。

| 东西 | 叫法 | 不再用 |
|---|---|---|
| 条目的状态 | 已入库、待确认、已拦下、私密未处理、失败、已失效、已丢弃、已删除（`kb/store.py: STATUS_LABEL`，网页的 `STATUS`） | 被拦下（当状态名时）、原文已失效、原链接失效、含敏感信息待处理 |
| 等人来处理的几种状态合在一起 | 待处理 | 等你处理 |
| 令牌的权限 | 只读、读写、管理 | 可提交、管理员、`write` |
| 保险箱一条的明文名字 | 名称 | 标签（“标签”只指文档的标签） |
| 用户给文档、网址写的那句话 | 备注 | 说明（“说明”只指分类的说明） |
| 把一篇文档、一条提醒拿掉 | 删除 | 移除 |
| 把一个小块、一个筛选、一个待传的文件拿掉 | 去掉 | 移除 |
| 文档进了库 | 已入库 | 已保存（“已保存”只用在设置、编辑） |

句子里的“被拦下”（“因含密钥被拦下”）、“管理员”（指人）照常用；表里管的是当名字用的地方。`design/` 里的样稿没有跟着改字。
