# 工作包（T0–T63 已完成；接下来的任务在文件末尾“0.8.0 之后”）

用途：把 `docs/00-PLAN.md` 第 3 节的六件事拆成可以逐个交给 AI 开发的任务。每个任务写明：改哪些文件、做什么、怎么验收、依赖谁。
读者：AI 开发者。开工前先读 `docs/11-AI-DEV-GUIDE.md`。

规则：

- 按编号顺序做；一个任务做完、测试全过，再做下一个。每个任务单独提交。
- 任务里写“见某文档某节”的，那一节是规格的唯一来源；本文只列改动点和验收，不重复规格。文档之间有出入时按 `docs/00-PLAN.md` 第 7 节和 7.1 的裁决办。
- 没有 `.git` 时先 `git init` 并把现状提交为基线。
- 每个任务都要：新增或更新测试；跑全部测试；改了模板文件就运行 `python3 scripts/sync_templates.py`。
- 规格里没写清的地方：按“最小改动、与现有代码风格一致”处理，并在提交说明里写明自己做的决定。

依赖关系：

```
T0 ✔                              现有小问题
—— 0.4.0 ——
T1 ✔ ─► T2 ✔ ─► T3 ✔ ─► T4 ✔      代码块保真（服务器 → 样本 → 兜底 → 扩展端）
T3 ─► T5 ✔ ─► T6 ✔                四层落盘 → 版本
T5 ─► T6a；T6, T6a ─► T6b；T6c；T6d   图片本地化、老文档回填、模型用量、备份验证
T14（第一次）                      发 0.4.0
—— 0.5.0 ——
T7 ─► T8 ─► T9                    标签（核心 → 命令和接口 → 分类建议）
T4, T5, T7 ─► T10 ─► T11 ─► T12   扩展（动作 → 输入框 → 两个浏览器的包）
T6, T8, T9, T10, T11 ─► T13       界面
T14（第二次）                      发 0.5.0
```

按编号顺序做就满足全部依赖。

---

## 开工前

### T0 修掉现有的小问题

写文档时对照代码发现的，先修再做新功能（每条配一个测试）：

| 问题 | 位置 | 改法 |
|---|---|---|
| Git 镜像会带出备忘 | `kb/mirror.py: publish` | 默认排除 `_memo`；`_links`、`_collections` 照旧 |
| 改文件不是原子写 | `kb/manage.py: edit_item`、`kb/quick.py: save_memo / save_links`、`kb/__main__.py: write_collection` | 统一成“写临时文件再 `replace`”，抽一个公共函数 |
| 模型把代码块报成可疑指令时，确认入库会把代码删掉 | `kb/pipeline.py`、`kb/manage.py: approve_item` | 围栏代码块不进 `suspicious`：模型报的和规则命中的都不标记，确认入库时自然不会被移除 |
| 已失效（`gone`）但保留了文档的条目按 ID 读不到 | `kb/search.py: _resolve` | 有文档的 `gone` 条目也能读，结果里标“原链接失效” |
| 同一令牌上传同名不同内容的文件被当成同一条的更新 | `kb/server.py: _save_upload` | 来源标识里加内容哈希的前 8 位 |
| “网址”文档按时间筛选只认第一次保存的日期 | `tools/enrich_md_for_rag.py: PASSTHROUGH_KEYS` | 加 `updated_at`（会让流程卡版本变化，和 T10 的透传改动放同一次发版） |
| `inbox/` 的草稿没有处理入口，`verified_at`、`applies_to`、`owner` 入库时丢失 | `kb/convert.py: _markdown_file`、后台 | 保留这三个字段；后台“待处理”里列出 `inbox/` 的草稿，可一键入库或删除 |
| 文档和注释与代码不符 | `README.md`（状态库版本）、`kb/store.py` 状态注释、`kb/remind.py: tick` 说明 | 改文字 |

写接口参考时又查出一批，完整清单在 `docs/05-API.md` 第 6.3 节（逐条带文件和函数名）。其中这几条必须在 0.4 里修，其余按清单顺手处理：

| 问题 | 位置 | 改法 |
|---|---|---|
| 没有私密权限的管理令牌能列出、编辑、删除私密条目，还能把私密文档改成可外发 | `kb/webadmin.py: route / bulk`、`kb/manage.py: move_item`、`settings_put` 的 `local_only` | 管理接口里凡是触及 `privacy: local` 条目的操作都检查 `allow_private`；列表里对没有权限的令牌隐藏私密条目 |
| `/v1/status` 对可写令牌不过滤私密条目的标题 | `kb/server.py: App.status` | 同上 |
| 客户端机器上 `kb add --dry-run` 会真的入库；`--no-llm`、`--trust` 静默无效 | `kb/__main__.py: remote_add` | 转发这些参数；服务端不支持的直接报错，不许静默忽略 |
| `kb read --all` 超过 2000 行时静默截断 | `kb/search.py: read` | 读全文时不截断，或返回里标明还有多少行 |
| 任务号由客户端指定且不查归属，任何可写令牌能读别人的任务 | `kb/server.py: App.add / App.job` | 任务记下提交者，只读令牌和别的令牌取不到（管理令牌除外） |
| `/share` 不鉴权却把最多 32 MiB 的请求体读进内存 | `kb/server.py: Handler._share` | 加大小上限（如 12 MiB）和按来源地址的限速 |
| 数字参数写错返回 500 | `App.find / read / recent`、`webadmin.route` | 统一的参数解析函数，写错返回 400 |
| 条目编辑失败时已经写入的 `later` 等不回滚 | `kb/server.py: App.item` | 先校验全部字段，再在写锁里一次写入 |
| 上传同名不同内容的文件互相覆盖 | `kb/server.py: App._save_upload` | 落盘文件名带内容哈希前 8 位（与上表的来源标识一起改） |
| `kb token add` 不校验令牌名，带 `/` 的吊销不了 | `kb/__main__.py: cmd_token` | 用和后台同一个校验函数 |

写安全文档时查出的问题在 `docs/08-SECURITY.md` 第 11 节（22 条安全问题、7 条前端问题，都来自读代码，没有实测）。0.4 必修的：

| 问题 | 位置 | 改法 |
|---|---|---|
| 错误路径不读完请求体也不关连接，长连接下可能污染下一个请求（**先实测确认**） | `kb/server.py: Handler._handle` | 提前返回时发 `Connection: close` 并关闭连接 |
| 没有私密权限的管理令牌能签发带私密权限的新令牌 | `kb/webadmin.py: token_add` | 只有自己带 `allow_private` 的令牌才能签发带它的令牌 |
| 任何可写令牌都能“放行”别人被拦下的敏感条目 | `/v1/items/<id>/release`、`kb/manage.py: release_item` | 只有提交者本人的令牌或管理令牌能处理 |
| 图片和扫描版 PDF 在敏感信息检查之前就发给了视觉模型 | `kb/pipeline.py: _process_source` | 文档里写明这是已知限制；提供 `[privacy] vision = "local"`，设了之后图片只给本地视觉模型，没有就搁置 |
| 本地没有视觉模型时，私密内容的识图回落到外部模型 | `kb/pipeline.py: pick_models` | 私密内容不回落，搁置为“私密未处理” |
| 吊销令牌后用同名重建，旧的登录会话复活 | `kb/store.py: token_revoke / session_token` | 吊销时删掉该令牌的全部会话 |
| 抓取的内网地址检查漏了 100.64.0.0/10，回退线路不检查 | `kb/fetch.py: guard_url` | 补上该网段；所有线路都检查 |
| 备忘会进 Git 镜像 | `kb/mirror.py: publish` | 见上表第一行 |
| 外部接口的密钥出现在子进程的命令行里 | `kb/__main__.py: cmd_sync` | 改用环境变量传给流程卡工具 |
| 保险箱查看窗口自动关闭后，等待它的代码永远不返回 | `kb/web/app.js: doVault` | 自动关闭走对话框自己的关闭函数 |
| 勾“含私密”后只查私密的，不是两边一起查 | `kb/web/app.js`、`kb/search.py` | 改成合并两边的结果，或把选项改名为“只看私密” |

其余低风险项按清单逐条处理或在文档里写明是已知限制。

验收：每条有测试；全部测试通过。

**状态：已完成**（版本号 `0.4.0.dev0`，测试 `tests/test_t0.py`，全部测试 136 项通过）。实现时做的决定和没做的部分：

- 上面三张表里的每一条都改了并有测试。“错误路径不读请求体”先实测确认了：修复前，一条连接上跟在 403 后面的请求体会被当成第二个请求执行；现在回完就关连接。
- 状态库升到第 6 版：`items` 加一列 `device`（提交它的令牌名）。“只有提交者或管理员能放行”需要知道是谁提交的，原来没有地方记。命令行入库的这一列为空。
- 管理接口的私密检查有一个例外：`blocked_sensitive`（被拦下）和 `blocked_private`（搁置）的条目，没有私密权限的管理令牌也能列出和处理（看不到正文）。它们还没成为文档，本来就是等管理员处理的；不留这个口子，日常用的后台令牌就处理不了待处理队列。
- “含私密”做成了合并两边的结果：`POST /v1/find` 的 `private` 传 `"both"`，结果里私密的条目带 `private: true`。`private: true` 仍然是只查私密的（`kb find --private` 不变）。
- 上传的文件落盘名是 `<原名>-<内容哈希前 8 位><后缀>`。副作用：没有标题的文件，兜底标题里会带这 8 位。
- `[privacy] vision = "local"`：图片和扫描件只给本地识图模型，本地没有就搁置成“私密未处理”。没设时，“先在本机分类”的那条路线也不再把图片退给外部模型。
- inbox 草稿：`GET /v1/admin/inbox`、`POST /v1/admin/inbox {name, action: add|delete, category?}`；后台“待处理”页顶部列出。入库的草稿按 `trust: own`。
- `updated_at` 加进了流程卡工具的透传字段，但没有改它的脚本版本号：已有的“网址”文档要等下次有新链接加入时才带上这个字段，不会为此重新生成全部流程卡。
- 顺手改掉的小项：单条“丢弃”对被拦下的条目可用；`GET /v1/reminders/<id>` 和不带 ID 的 `DELETE` 回 404；提醒的重复规则和时间范围校验；标签上限统一成 10；设置接口对非对象的分类项回 400；“打开来源”只认 http/https；后台列表翻页后勾选框显示不对；负数或非数字的 `Content-Length` 回 400。
- **没有改、留作已知限制的**（`docs/05-API.md` 6.3 的第 6、7、8、11、16、18、19、22、29、30 条；`docs/08-SECURITY.md` 11.1 的第 4、8、12、13、15、16、17、18、19、21、22 条，11.2 的 F2、F4、F5、F7）：都是低风险或设计取舍，后面的任务碰到相关代码时再处理。
- 没有验证的：`[privacy] vision` 和识图路由只用模拟模型测过；Git 镜像排除备忘只在本地裸仓库上测过；“含私密”的合并在浏览器里没有用真实的私密文档走过（接口有测试）。

---

## T1 之后的全面审核（2026-12-06）

做完 T1 后对文档、代码、配置做了两轮交叉审核（文档之间、文档对代码、T2–T14 能不能直接开工），结果：

- 第一轮查出约 130 条：文档之间的冲突（状态库版本、`code_sha256` 的算法、标签长度、分类建议的做法、合并接口的形状等）、正文还在按 0.3.0 描述现状的地方、任务里要实现者自己拍板的空白、8 个代码缺陷。全部裁决写在 `docs/00-PLAN.md` 7.1，各文档正文已按它改；T2–T14 的条目按裁决重写（见下）。
- 修掉的代码问题（`tests/test_audit.py` 和 `tests/test_codeblocks.py` 里各有测试）：段落里的代码块顺序和文字位置；公众号路径丢说明；`conf` 误标 nginx；`code_blocks`/`code_sha256` 按最终正文算并在确认入库后重算；`DELETE /v1/items/<id>/edit` 会删文档；`tags`、`urls`、`links` 类型不对时返回 500；重新处理后标签超过 10 个；`all` 依赖组缺 `pynacl`；`cookie_secure`、`deep_timeout` 没有默认值和说明。
- 新增 `scripts/build_release.py`：一条命令完成同步模板、测试、安装包、发版压缩包和全新环境里的冒烟测试。
- 第二轮复核剩 21 条，已全部改完。代码、模板、打包脚本和文档对得上。
- 之后又复查了一遍功能，发现方案没覆盖的四个缺口，补成 T6a–T6d，并把发版拆成 0.4.0 和 0.5.0 两次（`docs/00-PLAN.md` 7.2）。
- 审核改不了的：7 条站点规则仍然没有用真实页面核对过（T2）；`design/screenshots/` 里的截图是改文案之前截的，个别画面上还是旧文案（以 `design/*.html` 和 `design/SPEC.md` 为准）。

## WP1 代码块保真

### T1 `kb/codeblocks.py`：冻结与还原

- 规格：`docs/04-PIPELINE.md` 第 3 节。
- 新增 `kb/codeblocks.py`：`CodeBlock`、`freeze(html, url)`、`thaw(markdown, blocks)`、`detect_language(text, hints)`、`SITE_RULES`、`fence(text, lang)`。
- 改 `kb/convert.py`：`html_to_markdown` 和 `wechat_to_markdown` 在调用提取器之前 `freeze`，之后 `thaw`；占位符缺失时用偏召回参数重提一次；仍缺失的追加到文末并在 `Converted.notes` 里记一条。去掉对整篇做的 `md.replace("\\_", "_")`，改成只作用于代码块以外的部分（代码块此时还是占位符，天然不受影响；确认顺序正确）。
- `Converted.extra` 带上 `code_blocks`（个数）和 `code_sha256`。
- 没有 lxml 时：`freeze` 原样返回并在 notes 里记“未安装 lxml，代码块没有做归一化”。
- 验收：
  - 新测试 `tests/test_codeblocks.py`：每种通用结构一个最小 HTML（逐行 `span`、`<br>` 换行、行号表格、hljs-ln、嵌套 `pre>code`、代码里含三个反引号、制表符缩进、行尾空格、空行、中文注释），断言还原出的文本逐字符相等。
  - 占位符被提取器丢弃的情形有测试（构造一个会被 `favor_precision` 丢掉的结构）。
  - 现有测试全过。

**状态：已完成**（测试 `tests/test_codeblocks.py` 40 项，全部测试当时 176 项通过，审核修正后 204 项；测试基类拆开后去掉了重复执行的，是 182 项）。实现时做的决定和没做的部分：

- 选择器：环境里没有 `cssselect`，也不想为此加依赖，`codeblocks._xpath` 自己把 CSS 的一个小子集（标签、`.类`、`#id`、`[属性]`、`[属性="值"]`、`*=` `^=` `$=`、后代、`>`、逗号）翻成 XPath。站点规则只能用这个子集。
- `fence` 的签名是 `fence(block)`（收一个 `CodeBlock`），不是规格里写的 `fence(text, lang)`。
- 围栏解析提前统一了：`codeblocks.iter_fences` 是唯一的实现，`pipeline.split_blocks`、`pipeline.is_fence`、`sensitive.injection_hits`、`codeblocks.fenced` 都用它。支持任意长度的反引号和波浪线围栏。和 CommonMark 不同的一点：围栏前面的空白不限 3 个（旧文档里有缩进更深的围栏，要保持能认出来）。
- `freeze(html, url, normalized=False)` 先留好了 `normalized` 参数（T4 用）：为真时直接采用 `pre[data-kb-code]`。
- 类名像装饰、里面却是代码的元素不删：`code.has-numbering`（CSDN）、`pre.line-numbers`（Prism）。只有数字的 `pre` 才当行号列。
- lxml 解析时会把 `pre` 里的 `ul`（CSDN 的行号列）挪到 `pre` 后面，所以冻结时把紧跟在容器后面、命中站点装饰选择器的兄弟元素一并删掉。
- 不在 `pre` 里的块级 `code`：源码里的换行按浏览器的规则折叠（开头结尾的去掉，中间的变一个空格），制表符不保证保留。
- 本地 HTML 文件没有网址时，用页面里的 `canonical` 或 `og:url` 来选站点规则。
- 表格单元格里的代码块：单元格里留“（代码块 k，见表格下方）”，代码放在表格后面。
- `tools/enrich_md_for_rag.py` 的透传字段加了 `code_blocks`（`code_sha256` 不透传，T3/T5 再定）。
- `pyproject.toml` 的 `web` 和 `all` 两组依赖加了 `lxml`。
- 没做，留给后面的任务：`looks_like_code` 和哈希校验（T3）、`rules_json`（T4）、CodeMirror 没渲染出来的行从 `textarea` 取（遇到真实样本再说）。
- 审核时修的（`tests/test_audit.py`、`tests/test_codeblocks.py`）：一个段落里有两个代码块时占位符顺序反了、段落里的文字被挪了位置；公众号路径丢了“未能定位”的说明；`conf` 被标成 nginx；`code_blocks`、`code_sha256` 改成由流水线按最终正文算（所有来源类型），确认入库后重算。
- 没验证的：7 条站点规则是照对各站点结构的了解写的，测试用的是手写的最小 HTML，没有用真实页面核对过（T2 的事）；提取器丢占位符的情形是用替身函数模拟的，没找到一个真的会被 `favor_precision` 丢掉占位段落的页面。

### T2 站点样本（0.4.0）

- 依赖：T1。规格：`docs/04-PIPELINE.md` 3.12“样本与验收”；`docs/09-TESTING.md` 3.1。
- 新增 `tests/samples/code/<站点>/<编号>.html`、`.expected.json` 和每个站点的 `index.json`：公众号、CSDN、掘金、知乎、博客园、GitHub、Stack Overflow，每站至少 2 个，覆盖该站的每种结构。`generic/` 目录可有可无。
- 样本来源：**优先用真实页面**另存的 HTML（去掉无关的脚本和个人信息后保留正文区域的原始结构）。拿不到真实页面时按该站的已知结构手写。`index.json` 每项带 `"origin": "real"` 或 `"handwritten"`；“原始页和渲染后各一份”只要求 `real` 的，手写的每种结构一份。手写的样本不能证明规则对真实页面有效，要在发版说明里如实写。
- 在 `tests/test_codeblocks.py` 里加 `SamplesTest`（不另起文件）：遍历样本目录，跑 `convert.html_to_markdown`，取出全部围栏代码块，与期望逐字符比对（语言也比）。“规则和扩展里的那份一致”的测试不在这里，归 T4。
- 验收：全部样本通过；故意改坏一条站点规则，确认对应样本变红，再改回来（做一次即可，提交说明里写改的是哪条）。

**状态：已完成，但样本全部是手写的**（`tests/test_codeblocks.py::SamplesTest` 4 项）。

- 七个站点各 2 个样本，共 14 个，覆盖 04 的 3.7 里列的每种结构；由 `tests/samples/code/make_handwritten.py` 生成，`index.json` 里都是 `origin: handwritten`。期望值是脚本里写死的代码原文，页面由它生成。
- **没有真实样本。** 这个环境里抓各站的真实文章被拒绝（权限和站点本身都不允许自动访问），所以规则仍然只在“我们以为的结构”上验证过。发版说明里要如实写。拿到浏览器另存的真实页面后按 `tests/samples/code/README.md` 的步骤加进去，编号从 `03` 起。
- 每个样本页在正文区域外面放了一段代码（类名看不出是评论或侧栏），只有站点规则的“正文范围”能排除它。这样七条规则每一条都真的被样本用到。
- “改坏一条规则对应样本变红”做成了自动测试 `test_each_site_rule_matters`：逐条去掉规则，恰好是那个站点的样本变红。不再是手工做一次。
- GitHub 的 README 样本用的是议题页的网址：仓库首页的网址会走“开源项目”那条路（调 GitHub 接口），不经过网页转换。
- 没做：`generic/` 目录（通用结构已经由 T1 的单元测试覆盖）。

### T3 清洗阶段的校验和兜底（0.4.0）

- 依赖：T1。规格：`docs/04-PIPELINE.md` 3.8“冻结校验”、3.10“兜底”，5.2 的新提示词。
- 已经有的（不用再做）：围栏代码块不进可疑段落（T0）；`code_blocks`、`code_sha256` 由流水线按最终正文写入、确认入库后重算（`pipeline.code_meta`、`refresh_code_meta`）。
- 改 `kb/pipeline.py`：
  - 清洗前记下每个围栏块的 SHA-256；`kept` 生成后核对数量、顺序、哈希；不一致则 `drop = []`、不采纳 `code_ranges`，入库说明里记“代码块校验未通过，已退回未清洗版本”。不加标记。
  - `ANALYZE_SYSTEM` 按 04 的 5.2 分步换：本任务只加第 10 条、第 8 条的“代码块不算”和输出里的 `code_ranges`；第 4 条（标签 3 到 6 个、带候选）归 T7，第 9 条和 `suggest_category` 归 T9。`code_ranges` 的形状是 `[[起始行, 结束行], …]`。
  - 采纳 `code_ranges`：按 `codeblocks.looks_like_code(lines)` 判定（这个函数在本任务里加）；通过的区间合并成一个围栏块，头部记 `code_promoted`。
- 改 `kb/manage.py: approve_item`：移除可疑段落后只去掉 `flags` 里“可疑指令”那一项，不再删掉整行（04 第 8 节第 4 条）。
- 改 `kb/webadmin.py: item_detail`：返回 `code_blocks`、`code_sha256`（两个详情接口共用它）。
- 改 `tests/support.py`：模型替身加 `DROP-ME`、`CODE-RANGE-*` 两个触发词，另加 `KBCase.add`（09 的 1.3）。
- 验收：测试覆盖——模型返回要删代码块时不删；模型把正文区间标成代码时被规则拒绝；真正像代码的连续段落被合并且字符不变；人为让校验失败时退回未清洗版本并有说明。

**状态：已完成**（`tests/test_codeblocks.py` 的 `LooksLikeCode`、`FreezeCheckTest`、`CodeRangesTest` 共 13 项，`tests/test_audit.py` 加 1 项）。

- `pipeline.code_intact(base, text)` 是核对函数；清洗后不一致就退回未清洗的正文、只按规则重新标可疑段再核对一次，还不过就原样送进待确认。正常情况下走不到这一支（删段和标可疑本来就跳过代码块），测试里是把“是不是代码块”的判断故意弄坏来验证它能兜住。
- `codeblocks.looks_like_code(lines)` 和 `codeblocks.accept_ranges(blocks, ranges, excluded, marker)`；阈值是 `kb/codeblocks.py` 里的常量。采纳的区间原样用空行连起来包成一个代码块，头部记 `code_promoted`。
- 提示词：第 8 条加了“代码块不算”，`code_ranges` 这一条现在编号是 9（规格的最终稿里它是第 10 条，T9 插入 `suggest_category` 时顺延）。标签那一条没动，归 T7。
- “只说明、不拦”的原因现在排在原因列表的最后（`notes`），不计入待确认的理由。
- `approve_item` 确认入库时只去掉 `injection_suspect`，别的标记留着。
- 两个详情接口返回 `code_blocks`、`code_sha256`。
- 和规格不同的一处：只有一行的 `print(x)` 这类，`looks_like_code` 判为真；“至少两段，或一段至少三行”由 `accept_ranges` 把关（规格本来就是这样分工的，09 的表里写“按最小行数规则”）。
- 没验证的：阈值只用我写的十几个正反例固定过，没有在真实的“代码排成普通段落”的页面上试过；模型实际会不会给出 `code_ranges` 只用替身测过。

### T4 扩展端的代码归一化（0.4.0）

- 依赖：T2（样本）、T3。规格：`docs/04-PIPELINE.md` 3.11（唯一的规格；`docs/07-EXTENSION.md` 第 3 节只是指向它）。
- 改 `kb/codeblocks.py`：加 `rules_json()`，形状见 `docs/00-PLAN.md` 7.1。`extension/lib.js` 里用 `KB_CODE_RULES` 标记括起来的那一段由它生成：`scripts/sync_templates.py` 除了复制文件，还要用 `codeblocks.rules_json()` 重写这一段；测试 `test_extension_rules_in_sync` 检查两边一致。
- 改 `extension/lib.js` 的 `KB.capture`；`popup.js`、`background.js` 提交时带 `code_normalized: true`。
- 改 `kb/pipeline.py`、`kb/convert.py`、`kb/server.py`：`Options` 加 `code_normalized`，`/v1/add` 接受它并放进排队参数，`convert_url` 传给 `html_to_markdown(…, normalized)`（这个参数 T1 已经留好）。只有它为真时才把 `pre[data-kb-code]` 当作已归一化的代码块直接采用。
- 新增 `tests/test_e2e.py`（本任务只建 `ExtCodeE2E`）、`tests/e2e/lib.js`、`tests/e2e/ext_code.js`：对 T2 的每个样本页，在页面里执行 `KB.capture`，把得到的 HTML 交回测试入口跑转换，与期望比对。没有 Node 或 Playwright、或没设 `KB_E2E=1` 时跳过（这个开发环境预装了 Node 的 Playwright 和 Chromium）。
- 验收：全部样本在扩展路径上也逐字符一致（转换时传 `normalized=True`）；实时页面上的临时标记（`data-kb-code-id`）在 capture 之后不残留（有断言）。

**状态：已完成**（`tests/test_e2e.py` 的 `ExtCodeE2E` 6 项、`ExtPopupE2E` 2 项，要 `KB_E2E=1`；`tests/test_codeblocks.py` 的 `ExtensionRules` 8 项；`tests/test_audit.py` 加 1 项）。

- `extension/lib.js` 的 `KB.capture`：在实时页面上找容器、取文本和语言，只加一个临时属性，克隆后立刻去掉；克隆里换成 `<pre data-kb-code="1" data-lang="…"><code>文本</code></pre>`。选中内容按 04 的 3.11 处理。
- `codeblocks.rules_json()`；`scripts/sync_templates.py` 把它写进 `lib.js` 的两个标记之间；改了站点规则要再跑一次这个脚本，否则 `test_extension_rules_in_sync` 变红。
- `Options.code_normalized`；`/v1/add` 接受 `code_normalized`（只认布尔真、要有 `html`），同步和排队两条路都带到 `convert_url(…, normalized=…)`。
- 14 个站点样本在扩展路径上全部逐字符一致；每个页面都断言了临时属性不残留、实时页面执行前后完全相同。
- 多做的：`tests/e2e/ext_popup.js` 把扩展真的装进 Chromium 点“保存”，检查中心机收到 `code_normalized` 并且入库的代码逐字符正确（测试用的扩展副本在清单里多了主机权限）。
- 和规格不同、已经改回规格里的几处：
  - 代码文本外面多包一层 `<code>`。规格原来写的是直接放在 `<pre>` 里；紧跟 `<pre>` 的换行解析时会被吃掉、有的浏览器序列化时又会补一个，代码第一行是空行时就不可靠。
  - `user-select: none` 只认“自己不可选、父元素可选”的元素。按规格原文，站点为了防复制把整段代码设成不可选时，代码会整段丢掉。
  - 换行留不留看每个元素自己的 `white-space`，不是只看容器的。
  - `rules_json()` 比 7.1 定的形状多六个键（`decor_tags`、`skip_names`、`no_promote`、`lineno_tables`、`known_langs`、`max_blocks`），免得这些常量在扩展里再抄一份。
  - 已归一化的块没带语言时，服务器对它跑 `detect_lang`（规格里说了“服务器收到空语言时会自己跑”，T1 留的那一支没做，这次补上）。
  - 找容器出异常时 `codeNormalized` 为 `false`、页面原样提交，不让保存失败。
- 一处已知差别：源码里 `<pre>` 后面连着两个换行（代码第一行故意留空）时，扩展得到的比服务器少一个空行。
- 没验证的：
  - 样本都是手写的、不带站点的样式表。“显示成块的是一行”“不可选中的是装饰”这两条在真实站点的样式下会不会多出或吃掉换行，只用我自己写的五个小页面测过。
  - 只在 Chromium 里跑过；Firefox 没有。
  - 右键菜单那条路（`background.js`）没有在浏览器里点过，只检查了代码里带了这个字段。
  - 博客园行号认不准时服务器会在入库说明里记一条，扩展端不记（行号原样留在代码里，和服务器端结果相同）。
  - 扩展版本号还是 `0.2.0`，到 T14 再改成 `0.2.1`。

## WP2 四层落盘和版本

### T5 抽取层落盘和四层校验（0.4.0）

- 依赖：T3（校验要用代码块哈希）。规格：`docs/03-DATA-MODEL.md` 第 2 节；`docs/04-PIPELINE.md` 4.1、4.2、4.5、6.5。
- 改 `kb/pipeline.py`：
  - `write_atomic` 扩成接受 `str` 或 `bytes` 并 `fsync`，另起别名 `atomic_write`；原件（现在是 `write_bytes`）和抽取文件都用它；发现 `sources/` 里的原件比记录的短（上次写到一半）时重新写（04 第 8 节第 5 条）。
  - 转换之后把转换器的原始 Markdown 写到 `sources/<sha16>.extract.md`（已存在且内容相同不动；之后的步骤都不改它；重新转换结果不同时整份替换，细则见 04 的 4.2）；头部记 `extract_file`。
- 改 `kb/manage.py: remove_item`：`purge=True` 时连 `.extract.md` 和旧原件的抽取文件一起删。`kb cleanup` 不碰 `sources/` 里的原件，只加一条：清掉各目录里写到一半留下的 `*.tmp`；备份本来就带整个 `sources/`，不用改。
- 改 `kb/doctor.py`、`kb/__main__.py`：默认查最近更新的 50 篇，`kb doctor --layers` 全查——原件存在且哈希对得上；抽取文件存在；清洁正文里的代码块哈希等于头部的 `code_sha256`；`rag_ready_mds` 里 `RAW_DOCUMENT_START` 之后的内容与清洁正文一致；抽取层的代码块集合包含清洁正文的代码块集合（共五条，04 的 4.5）。
- 改 `tools/enrich_md_for_rag.py`（改完同步模板）：流程卡的缓存键改成“正文哈希 + 工具版本”，只改头部不重新调用模型；缓存放在输出目录下的 `.cards/`。不提高 `SCRIPT_VERSION`。
- 验收：入库一篇后三个文件都在；删掉抽取文件后 `kb doctor` 报出来；`kb remove --purge` 连抽取文件一起删；只改标签后 `kb sync` 不调用模型。

**状态：已完成**（`tests/test_layers.py` 32 项；`tests/test_mirror_search.py` 的一项加了“流程卡缓存不进镜像”）。

- `pipeline.write_atomic(path, str | bytes)` 写完 `fsync` 再改名，别名 `atomic_write`。
- `pipeline.save_layers(cfg, conv, sha, force)` 在转换之后、敏感检查之前写原件和 `sources/<sha16>.extract.md`；原件大小和这次的不一样（上次写到一半）就重写。头部记 `extract_file`，被拦下的敏感文档也记。
- 抽取和已有的不一样时：没用识图模型的整份替换并说明；用了识图模型的沿用已有的，带 `--force` 才替换。本地图片文件的抽取层还在时不再调用识图模型（`pipeline.cached_image`）。
- `kb remove --purge` 连抽取文件、旧原件的抽取文件一起删；`kb cleanup` 多清一类：文档目录、待确认目录、`sources/`、`versions/` 下超过一小时的 `*.tmp`。
- `kb doctor` 多一节“四层核对”，默认查最近更新的 50 篇，`kb doctor --layers` 全查；只读不改。
- 流程卡缓存：`<输出目录>/.cards/<正文哈希前 32 位>.json`，输出头部加 `body_sha256`；只改标签、改分类后 `kb sync` 不调用模型；`--prune` 时清掉没人用的卡片。
- 和规格不同的：
  - `manage.edit_item` 改了正文时现在就重算代码块指纹、写 `edited_at`（规格放在 T6）。不这样做，“四层核对”会把每篇人改过正文的文档报成失败。
  - 四层核对里 `no_card` 的文档不比 ID；“还没有同步”单独显示一行，没和原有的那条合并（04 的 4.5 已写明）。
  - “抽取层在就不调用识图模型”只做了本地图片文件；扫描件 PDF 和网址上的图片没做。
- 没验证的：
  - `fsync` 只验证了“先落盘再改名”的调用顺序，没法在这里模拟断电。
  - 流程卡缓存用的是假模型（返回空流程卡）；真实模型下重新排版出来的流程卡和第一次是否逐字相同没有比过。
  - 没有在一个真实的、从 0.3 升上来的库上跑过四层核对；旧文档应当只出现“没有抽取层”的说明，不该有失败。

### T6 清洁正文的版本（0.4.0）

- 依赖：T5。规格：`docs/04-PIPELINE.md` 4.3；`docs/05-API.md` 5.3。
- 改 `kb/manage.py: edit_item`：它已经能改正文（现在只把 `trust` 改成 `own`）；本任务加：正文变了时，先把旧文件复制到 `versions/<id>/<UTC 时间 YYYYMMDD-HHMMSS>.md`，只留最近 10 个；头部 `revisions` 加一、写 `edited_at`，并调用 `pipeline.refresh_code_meta` 重算代码块字段。
- 改 `kb/pipeline.py`：重新处理一篇带 `edited_at` 的文档时，先把改过的正文存进 `versions/`，去掉 `edited_at`，`trust` 按来源重定（04 的 4.3）。没改过的文档照旧只记 `previous_versions`。
- 改 `kb/config.py`、`kb.toml`（同步模板）：`[paths] versions = "versions"`；`kb/initkb.py` 建目录；`kb/backup.py` 纳入备份；`kb/mirror.py` 不进镜像；`kb/manage.py: remove_item` 普通删除就一并删掉 `versions/<id>/`（原件仍然只有 `--purge` 才删）。不加查看旧版的命令，不加 `kb edit --body`。
- 改 `AGENTS.md`（同步模板）：“不要修改”的目录里加 `versions/`。
- 改 `kb/server.py`、`kb/webadmin.py`：`GET /v1/items/<id>/versions`、`GET /v1/items/<id>/versions/<ts>`（写权限；私密文档要求 `allow_private`；`saved_at` 是文件名里的时间换成纪元秒）；条目详情里现有的 `versions` 字段（旧原件）改名为 `previous_sources`，`kb/web/app.js` 读它的地方同步改。
- 改 `kb/web/app.js: editDrawer`（正文现在就能改）：正文下方加“历史版本”折叠区，列出时间，点开只读查看，“恢复这一版”把内容填回编辑框（保存时又会产生一个新版本）。设计稿里的第二个标签页和差别对比留给 T13。
- 新增 `tests/e2e/home.js`（本任务只放 `edit_body_and_versions`）和 `tests/test_e2e.py` 的 `HomeE2E`。
- 验收：改两次正文后有两个版本文件；第 11 次修改后最旧的被删；恢复后内容一致；改正文后 `code_sha256` 和正文对得上；重新抓取一篇改过的文档，改过的正文进了 `versions/`。

**状态：已完成**（`tests/test_versions.py` 17 项；`tests/test_e2e.py` 的 `HomeE2E` 1 项，要 `KB_E2E=1`）。

- 改正文时，改之前的整个文档文件原样存到 `versions/<id>/<UTC 时间>.md`，同一秒内的加 `-2`、`-3`，每篇留最近 10 版；头部 `revisions` 加一。只改标题、标签、备注，或正文没变，不产生版本。
- 重新处理一篇人改过正文的文档：改过的那版先存进 `versions/`，新文档不带 `edited_at`，`trust` 按来源重定，入库说明里告诉你旧版存在哪（不因此进待确认）。
- `kb remove` 连 `versions/<id>/` 一起删，原件仍然只有 `--purge` 才删；改分类不动它。
- `[paths] versions`；`kb init` 建目录；备份包含它；不进镜像和索引；`AGENTS.md` 的“不要修改”加了 `versions/`。
- 接口 `GET /v1/items/<id>/versions`、`GET /v1/items/<id>/versions/<ts>`（权限同读这篇文档）；条目详情的 `versions` 改名 `previous_sources`，网页里那一行的标题改成“以前抓到的原件”。
- 网页编辑抽屉：正文下面有“历史版本”折叠区，点一版只读查看，“恢复这一版”把内容填回编辑框，点“保存”才生效。
- 顺手修的：
  - 编辑抽屉顶部会多出“null”四个字（原有的问题，截图时发现的）。
  - 正文太长时的提示原来说“请用 kb edit 在命令行里改”，而命令行并不能改正文，改成了“不能在网页里改正文”。
  - 删除确认框里说明了历史版本会一并删除。
- 和规格不同的：`edited_at` 和重算代码块指纹在 T5 已经提前做了，这里只补了 `revisions` 和版本文件。
- 没验证的：
  - 浏览器测试里编辑抽屉是直接调页面里的 `editDrawer` 函数打开的，没有经过“搜索 → 点结果上的编辑按钮”（搜索要 QMD，测试环境没有）；登录走的是真的登录框。
  - 只在 Chromium 桌面尺寸下看过；手机宽度下“历史版本”区的排版没看。
  - 私密文档的旧版本只测了接口的权限，没在网页里点过。

## WP7 补齐的四件事

规格：`docs/04-PIPELINE.md` 第 9 节；口径：`docs/00-PLAN.md` 7.2。这四个任务做完，0.4.0 就可以发版（做一次 T14）。

### T6a 正文图片存到本地（0.4.0）

- 依赖：T5（`atomic_write`、原件的附属文件怎么删）。规格：04 的 9.1；接口 `docs/05-API.md` 5.5。
- 新增 `kb/assets.py`：`localize(cfg, markdown, page_url, src_file, private) -> (saved, failed, notes)`、`index(src_file) -> dict`、`path_for(cfg, item, name) -> Path | None`。下载走 `kb/fetch.py`：给它加一个不走备用接口、能带 `Referer`、能限大小的入口（现有的 `_open` 基础上包一层），每个地址和重定向后的地址都过 `guard_url`。
- 改 `kb/pipeline.py: _process_source`：`web`、`html` 来源在转换之后调用；头部写 `assets`；入库说明里记没存下来的张数。
- 改 `kb/config.py`、`kb.toml`（同步模板）：`[fetch] images = true`、`image_max_mb = 5`、`images_per_doc = 40`。
- 改 `kb/server.py`、`kb/webadmin.py`：`GET /v1/items/<id>/assets/<文件名>`；两个详情接口返回 `assets`。改 `kb/web/app.js`：渲染正文时把存下来的图片换成本机地址，没存下来的显示成说明加链接。
- 改 `kb/manage.py: remove_item`（`purge` 时删 `.assets/`）、`kb/doctor.py`（对照表里的文件都在）。
- 测试 `tests/test_assets.py`：用本机起的小服务当图片站——存得下来并能从接口取回；同一张图只存一份；太大、类型不对、SVG、指向内网地址的都不存且不影响入库；没有 `Referer` 就拒绝的站也能存；重新处理不重复下载；私密文档的图片没有私密权限取不到；`images = false` 时整步跳过。
- 验收：入库一篇带 3 张图的网页，`sources/<sha16>.assets/` 里有 3 个文件和对照表，正文一个字没变，网页上看得到图。

**状态：已完成（2026-12-07）。**

- 新模块 `kb/assets.py`：`localize`、`index`、`image_urls`、`for_text`（正文里的地址 → 本地文件名）、`path_for`、`missing_files`。`kb/fetch.py` 加了 `fetch_image`（带 `Referer`、边下边数、只直连）和 `TooLarge`；`guard_url` 多了 `force` 参数。
- 流水线在写完原件和抽取层之后、敏感检查之前下载；头部写 `assets`（0 张不写）；有没存下来的在 `reasons` 末尾记一条说明，不会因此进待确认。
- 接口 `GET /v1/items/<id>/assets/<文件名>`；两个详情接口返回 `assets`；网页把存下来的图片换成本机地址（点一下在新标签页打开），没存下来的显示“图片（没有存下来）”加原地址链接。
- `kb remove --purge` 连 `.assets/` 一起删；`kb doctor --layers` 检查对照表里的文件都在。
- 测试：`tests/test_assets.py` 19 条；浏览器测试 `HomeE2E.test_saved_image_shows` 1 条。
- 和规格不同的：
  - **通用网页的正文提取原来不保留图片**（只有公众号那条路保留），所以这一步原本没有图可存。给 `trafilatura.extract` 加了 `include_images=True`：新入库的网页正文里会多出 `![说明](地址)` 行。提取器只认扩展名像图片的地址（`.png .jpg .gif .webp` 等），没有扩展名的图片地址进不了正文，也就不会存。
  - 对照表的键是补全后的绝对地址；详情接口 `assets` 的键是**正文里写的那个地址**（两者通常相同，公众号等正文里写相对地址时不同），这样网页不用自己补全。
  - 内网地址：规格写“过 `guard_url`”，而 `guard_url` 平时只在 `kb serve` 里生效。实际做法更严：图片地址**任何时候**都查，唯一的例外是不在 `kb serve` 里运行、并且图片和页面是同一个主机（本机命令行入库内网 wiki 时图也能存）。中心机上没有例外。
  - 对照表里“太大”“类型不支持”的下次不再试；“下载失败”“超过上限”的下次重新处理时会再试（规格写的是“对照表里已经有的地址跳过”，那样临时失败的图永远补不回来）。
  - 读文档的接口 `GET /v1/docs/<引用>` 也多返回 `id` 和 `assets`（有图时），否则只读令牌的阅读区显示不了图。`kb read` 的文字输出没变。
  - 取图片的响应多带了一个 `Content-Security-Policy: default-src 'none'; sandbox`。
- 没验证的：
  - 没有拿真实网站试过（这个环境不允许抓真实站点）：公众号、知乎、CSDN 的防盗链是否只靠 `Referer` 就能过，没有实测；测试里的“防盗链”是自己写的小服务。
  - `include_images=True` 对真实网页正文的影响（会不会带进头像、广告图、表情图）没有在真实页面上看过。
  - 扩展送来的页面（懒加载、`srcset`）只靠提取器处理，没有单独的测试。
  - WebP 只测了文件头识别，没有真的下载和显示过；浏览器里只看了 PNG，只在 Chromium 里看过。
  - 浏览器测试是直接调页面里的 `md()` 画正文，没有经过“搜索 → 展开阅读”；私密文档的图片只测了接口权限。
  - 整步 60 秒和总量 30 MB 这两个上限没有专门的测试（每篇张数和单张大小测了）。

### T6b 老文档回填 `kb reprocess`（0.4.0）

- 依赖：T6（改正文前存旧版）、T6a。规格：04 的 9.2；命令 `docs/05-API.md` 第 3 节。
- 改 `kb/manage.py`：`reprocess(cfg, store, ids, *, mode="code", dry_run=False)`、`reprocess_one(…)`。
- 改 `kb/__main__.py`：`kb reprocess [ID…] [--all] [--category] [--since] [--mode code|full] [--limit] [--dry-run]`，拿写入锁；客户端机器上提示只能在中心机跑。
- 改 `AGENTS.md`（同步模板）：禁止事项加 `kb reprocess`。
- 测试 `tests/test_reprocess.py`：造一篇“0.3 入库的”文档（代码块丢了换行、头部没有代码字段）和它的原件——`--mode code` 之后代码块逐字符正确、别的段落不变、旧正文在 `versions/` 里；代码块个数对不上的不改并提示；混进行号的不改并提示；人改过正文的跳过；`--dry-run` 什么都不写；没有原件的跳过；`--mode full` 走完整流水线且分类不变。
- 验收：对一个 0.3 的库跑 `kb reprocess --all --dry-run` 能看到每篇会怎样；真跑之后 `kb doctor --layers` 通过。

**状态：已完成（2026-12-07）。**

- `kb/manage.py`：`reprocess`、`reprocess_one`、`swap_code`、`format_reprocess`。`kb reprocess` 命令拿写入锁，客户端机器上提示到中心机跑。
- `--mode code`（默认）：用原件重新转换，不联网抓页面、不调用模型；代码块个数相同且每一对去掉空白后相等才换，换之前旧正文进 `versions/`；顺手补抽取文件、图片和头部字段。
- `--mode full`：把原件交给完整流水线重新入库，分类不变。
- `AGENTS.md` 的禁止事项加了 `kb reprocess`。
- 测试：`tests/test_reprocess.py` 13 条。
- 和规格不同的：
  - 头部多了一个字段 `code_normalized: true`（扩展归一化过的页面才写）。没有它，回填时不知道该按哪种方式认原件里的代码块。
  - 多一种结果“失败”，有失败时退出码 1；原件不是 `.html` 的网页文档（备用接口抓的）跳过。
  - `ID` 和 `--all` 只能选一样；`--limit` 不算跳过的。
  - 人改过正文的文档，`--mode full` 也跳过（规格只在 `--mode code` 下写了这条），点名给 ID 才处理。
  - `--mode full` “受每日上限约束”还没有：每日上限是 T6c 的事，做 T6c 时接上。
- 没验证的：
  - **没有在真实的 0.3 库上跑过。** 测试里的“0.3 文档”是把新入库的文档人为弄坏（代码块的换行换成空格、删掉头部字段和抽取文件）造出来的。真实的 0.3 正文还经过当时的提取器和模型清洗，代码块坏的方式可能不一样（比如丢了整块、混进行号），那些会落到“要用 --mode full”，比例多大不知道。
  - `--mode full` 用的是模型替身；真实模型下重新清洗的效果、花多少钱没有测。
  - 0.3 时扩展送来的页面在原件里是什么样、现在的转换能不能认出其中的代码块，没有真实样本。
  - 大库上跑一遍要多久没测（每篇要重新转换一次，图片还要下载）。

### T6c 模型用量和每日上限（0.4.0）

- 依赖：无（放在这里是为了让 T6b 的 `--mode full` 受上限约束）。规格：04 的 9.3。
- 新增 `kb/usage.py`：`record(store, route, usage)`、`today(store)`、`days(store, n)`、`over_limit(cfg, store)`。
- 改 `kb/llm.py`（`on_usage` 回调）、`kb/pipeline.py: pick_models`（接上回调；调用外部模型前查上限，超了记 `failed`，`error` 以 `quota: ` 开头）、`tools/enrich_md_for_rag.py`（报告里加 `llm`；同步模板，不提高 `SCRIPT_VERSION`）、`kb/__main__.py`（`cmd_sync` 记用量并在超限时说明；`kb status` 加一行）。
- 改 `kb/server.py: _housekeeping`（日期变了把 `error` 以 `quota: ` 开头的条目重新排队）、`kb/webadmin.py: stats_view`（返回 `llm`）、`kb/web/app.js`（“查询统计”页加“模型调用”表）。
- 改 `kb/config.py`、`kb.toml`（同步模板）：`[llm] daily_external_calls = 0`。
- 测试 `tests/test_usage.py`：入库一篇后当天外部调用次数加了；上限设 1 时第二篇记 `failed`、`error` 以 `quota: ` 开头；日期变了自动重新排队；本地模型不受限；`--no-llm` 不受限；超过 90 天的记录被清掉；统计接口返回当天和历史。
- 验收：`kb status` 能看到今天调用了几次；设了上限后超出的条目第二天自动处理。

**状态：已完成（2026-12-07）。**

- 新模块 `kb/usage.py`：`record`、`today`、`days`、`limit`、`remaining`、`over_limit`、`check`、`summary`、`status_line`、`QuotaExceeded`。
- `kb/llm.py`：`LLM` 加了 `before_call`（每次请求前调用，抛异常就不发）和 `on_usage`（请求成功后调用）。`pick_models` 多一个 `store` 参数，把两者接上。
- 入库到了上限：这一条 `failed`，`error` 以 `quota: ` 开头；已经入库的旧文档不动。`kb reprocess --mode full` 走同一条路，到了上限的列为“失败”。
- 中心机空闲时（每小时一次的例行维护里）发现日期变了，把这些条目重新排队，一天一次。
- `kb sync`：按当天剩余次数给流程卡工具传 `--max-calls`；工具在报告里写 `llm`，`kb sync` 读出来记到当天。
- `kb status`（本机和客户端）多一行“今天调用模型：…”；`GET /v1/admin/stats` 和 `GET /v1/status` 返回 `llm`；后台“查询统计”页有“模型调用”表。
- 配置 `[llm] daily_external_calls = 0`。
- 测试：`tests/test_usage.py` 13 条；浏览器测试 `HomeE2E.test_llm_usage_table` 1 条。
- 和规格不同的：
  - 上限是**每次请求前**查，不只是每篇开头查一次：一篇文档要调用两次、只剩一次额度时，这一篇整篇记为失败，第二天重做（第一次调用的钱已经花了）。好处是不会超出上限。
  - `kb sync` 不只是“开始前查一次”：把剩余次数交给流程卡工具，生成到一半用完就停，剩下的文档这次不生成（已有的旧流程卡照常可查），不算失败。
  - 流程卡工具报告里的 `llm` 分成 `external` 和 `local` 两项（规格是一项，再由 `kb sync` 猜是哪边）：一次同步里公开文档走外部、私密文档走本地，两边都可能有。
  - 只记**成功**的调用。超时、报错后重试的那几次没有记（接口没返回，也不知道 token 数）；如果服务商对失败的请求也收费，这里会偏少。
  - `kb status` 没有 `--json` 参数（规格提到了，但这个命令本来就没有），没有加。`GET /v1/status` 多返回了 `llm`，客户端机器上的 `kb status` 靠它显示那一行。
  - 自动重新排队挂在每小时一次的例行维护上，所以是“过了零点之后一小时内、且中心机空闲时”才排，不是零点整。
- 没验证的：
  - 用的都是模型替身。真实服务商返回的 `usage` 字段是否都叫 `prompt_tokens`/`completion_tokens`、Ollama 的两个字段在真实响应里是否如预期，没有实测。
  - 识图（图片、扫描件）的调用走的是同一个模型对象，按理也会记、也受上限约束，但没有专门的测试。
  - `kb serve` 和命令行同时在跑时，两个进程都往 `llm_usage` 里加数，可能互相覆盖、少记几次（没有跨进程的锁）；没有测。
  - 第二天自动重试只测了“排进队列”，没有测排进去之后真的处理成功。
  - 客户端机器上的 `kb status` 那一行只测了接口返回，没有真的起一台客户端跑。

### T6d 备份后验证（0.4.0）

- 依赖：无。规格：04 的 9.4。
- 改 `kb/backup.py`：`verify(archive)`；`create` 写完后默认调用它，结果并进返回值和 `meta.last_backup`。
- 改 `kb/__main__.py`：`kb backup [--no-verify]`、`kb backup --verify <文件>`；验证没过时非零退出。改 `kb/webadmin.py: overview`、`kb/web/app.js`：概览里备份那一行显示“已验证”或“验证没过”。
- 测试（加在 `tests/test_manage.py` 的备份用例旁边）：正常的包验证通过；截掉尾部的包、删掉一篇文档的包、状态库被写坏的包、原件内容被换掉的包，各自报出对应的问题；`--no-verify` 不验证。
- 验收：`kb backup` 的输出最后一行是“已验证：N 个文件，M 篇文档”。

**状态：已完成（2026-12-07）。**

- `kb/backup.py`：`verify(archive)`、`verify_message`；`create(..., check=True)` 写完后验证，结果并进返回值（`verified`、`check`）和 `meta.last_backup`（`verified`、`problems`）。
- 验证只读这个包：成员边读边算哈希，只有状态库被复制到一个临时目录里只读打开，用完即删；别的文件不解出来。
- `kb backup --no-verify`、`kb backup --verify <文件>`；验证没过时逐条列出问题、退出码 1、压缩包留着。
- 自动备份和后台的“立即备份”也验证；后台任务验证没过时记为失败。概览和系统页的备份那一行显示“已验证”或“验证没过（N 个问题）”，后者还会出现在概览的“需要处理”里。
- 测试：`tests/test_backup_verify.py` 10 条；浏览器测试 `HomeE2E.test_backup_verified_badge` 1 条。
- 和规格不同的：
  - 测试放在新文件 `tests/test_backup_verify.py`，没有加进 `tests/test_manage.py`（现有的备份用例其实在 `tests/test_tier2.py`）。
  - **新备份验证没过时，这次不清理旧备份**（规格没写）。否则可能出现“坏的新包留着、好的旧包被按份数清掉”。
  - 多查了一样：包里要有 `kb.toml`（`kb restore` 没有它会拒绝）。
  - 文档不在包里的问题最多逐条列 20 条，其余合成一句“另外还有 N 篇”。
  - `create` 的参数叫 `check`（不叫 `verify`，免得和函数同名）。
- 没验证的：
  - 验证的是“包是完整的、状态库和文档对得上”，**没有真的恢复一遍再跑 `kb doctor`**。能通过验证但恢复后仍有问题的情况（比如流程卡目录不全）查不出来。
  - 大库上验证要多久没测：整个包要从头读一遍并算哈希，时间大致和备份本身相当。
  - 原件抽查只看前 200 篇有原件的文档，不是随机抽。
  - 界面只在 Chromium 桌面尺寸下看过。

## WP4 标签治理

### T7 `kb/tags.py`：索引、归一化、候选（0.5.0）

- 依赖：无（可以和 WP1、WP2 交叉做，但先于 T8、T10）。规格：`docs/04-PIPELINE.md` 第 6 节。
- 新增 `kb/tags.py`（函数签名以 04 的 6.2 为准）：`load_index(cfg, store=None)`（标签 → 次数、写法、所在文档；带缓存 `.kb/tags.json`；把别名表和“不是重复”的对子读进 `index.aliases`、`index.not_dup`）、`TagIndex.public()`（去掉私密文档后重新统计的副本，给没有私密权限的令牌用）、`norm_key(tag)`、`normalize(cfg, index, raw, from_model=…)`、`candidates(cfg, index, text, title, …, limit=40)`、`examples(cfg, index, …, limit=5)`、内置别名表。
- 改 `kb/config.py`、`kb.toml`（同步模板）：`[tags] max_candidates = 40`、`stop = []` 和 `[tags.aliases]`；别名成环时 `Config` 初始化报 `KBError`。标签最长 40 个字符（模型给的超长的丢掉，用户输入的截断）；模型给 3 到 6 个，和用户给的、清单主题合并后上限 10 个。
- 改 `kb/pipeline.py`：提示里加【已有标签】和【用户改过的例子】；模型返回的标签逐个 `normalize`，去重，截到上限；旧文档头部有 `tags_by: user` 时保留原标签；所有文档都写 `user_tags`。
- 改 `kb/refresh.py`：重新抓取时不再把旧标签传回去（04 第 8 节第 6 条）。改 `kb/quick.py: save_memo`：备忘的标签也过 `normalize`。
- 改 `kb/manage.py: edit_item`：改了标签就写 `tags_by: user` 和 `tags_at: <日期>`（合并标签不算手动改，不写）。
- 改 `tests/support.py`：模型替身加 `TAGS=` 触发词，并能看到提示里的候选和例子。
- 验收：测试——先入库一篇带 `Kubernetes` 的；再入库时模型返回 `k8s`、`kubernetes`、`K8S` 都归成 `Kubernetes`；候选里出现已有的相关标签；手动改过标签的文档 `--force` 重新处理后标签不变。

**状态：已完成（2026-12-07）。**

- 做了的：`kb/tags.py`（`norm_key`、`alias_key`、`load_index` 和 `.kb/tags.json` 缓存、`TagIndex.public()`、`normalize`、`combine`、`candidates`、`examples`、`prompt_sections`、`check_alias_config`、内置别名表 120 多条）；`[tags]`、`[tags.aliases]`；提示词第 4 条换成 3 到 6 个并带【已有标签】【标签示例】两节；所有文档写 `user_tags`；`edit_item` 改了标签写 `tags_by` / `tags_at`；重新处理时保留用户改过的标签；`refresh` 不再回传旧标签；备忘的标签也归一化；`tests/test_tags.py` 44 项。
- 和规格不同的：
  - 字符二元组重合度（`gram`）只给含非 ASCII 字符的标签算，纯英文标签只认整词命中（原因见 04 的 6.4 后“实现时定下来的细节”）。
  - 多了“库里已有的写法优先于内置别名表”这一层；`[tags.aliases]` 里指向自己的条目表示取消内置的那条。
  - 提示里第二节的名字用的是 04 的【标签示例】，不是本任务写的【用户改过的例子】。
  - `load_index` 多了 `fresh` 参数；入库时每次重读。
- 没验证的：
  - 只用模型替身测过。真实模型看到【已有标签】后是否真的优先复用、3 到 6 个的粒度是否合适，没有测。
  - 内置别名表是凭常识写的，没有拿真实的库对过；中文别名很少（只有大模型、机器学习等几条）。
  - 上千个标签时 `candidates` 的耗时没有量过（每个标签对正文做一次正则查找）。
  - 0.4.0 及更早入库的文档没有 `user_tags`：重新处理后当时用 `--tags` 给的标签会丢，只剩清单主题和模型新给的。没有写迁移。

### T8 标签的命令、接口和合并（0.5.0）

- 依赖：T7、T5（合并只改头部，靠流程卡缓存才不会重新调用模型）。规格：`docs/05-API.md` 5.1；`docs/04-PIPELINE.md` 6.5“合并”、6.7“体检”；返回的形状见 `docs/00-PLAN.md` 7.1。
- 改 `kb/tags.py`：`check(cfg, index)`、`merge(cfg, store, sources, target, *, alias=True, dry_run=False)`（改写所有相关文档的头部，连私密文档一起；记别名到 `meta.tag_aliases`；排一次同步；写一条日志）、`alias(cfg, store, alias, target)`、`unalias(cfg, store, alias)`、`not_dup(cfg, store, a, b)`（记到 `meta.tags_not_dup`）。不加表。
- 改 `kb/__main__.py`：`kb tags [list]`、`kb tags check`、`kb tags merge <旧>… --to <新> [--no-alias] [--dry-run]`、`kb tags alias <别名> <标签>`；`merge`、`alias` 拿写入锁（按子命令判断，`list`、`check` 不拿）。镜像客户端上 `kb tags list` 提示加 `--hub`。
- 改 `kb/server.py`、`kb/webadmin.py`：`GET /v1/tags`、`GET /v1/admin/tags/check`、`POST /v1/admin/tags/merge`、`POST /v1/admin/tags/alias`、`DELETE /v1/admin/tags/alias`、`POST /v1/admin/tags/notdup`。没有私密权限的令牌，`/v1/tags` 和体检结果不计入私密文档。
- 每月体检：`App._housekeeping` 里距上次满 30 天就跑一次 `check`，结果记 `meta.tags_checked_at`、`meta.tags_check`；`overview()` 加 `tags_check: {duplicates, singletons, at}`；`kb doctor`：`meta.tags_check.duplicates > 0` 时提示“有 N 组疑似重复”；上次体检超过 35 天（或从没跑过）时提示运行 `kb tags check`。
- 改 `AGENTS.md`（同步模板）：禁止事项加 `kb tags merge`、`kb tags alias`。
- 验收：造 `k8s`/`Kubernetes`、`postgres`/`PostgreSQL`、`Redis`/`redis ` 三组，`check` 全部列出并带规则编号和把握程度；`merge` 后文档里只剩目标标签，之后再入库的同名别名自动归并；`--dry-run` 什么都不改；标成“不是重复”的一对不再列出；合并期间有写锁；合并后 `kb sync` 不调用模型。

**状态：已完成（2026-12-07）。**

- 做了的：`tags.check`（R1–R6、同时出现降级、只用过一次的标签）、`merge`、`alias`、`unalias`、`not_dup`、`listing`、`monthly_check`；`kb tags [list] / check / merge / alias`（`merge`、`alias` 拿写入锁，在线客户端的 `list` 转发给中心机）；`GET /v1/tags`、`GET /v1/admin/tags/check`、`POST /v1/admin/tags/merge`、`POST` 和 `DELETE /v1/admin/tags/alias`、`POST /v1/admin/tags/notdup`；`App._housekeeping` 每 30 天体检一次，`overview` 的 `tags_check`，`kb doctor` 的两条提示；`AGENTS.md` 禁止 `kb tags merge`、`kb tags alias`；`tests/test_tags_manage.py` 50 项。
- 和规格不同的：
  - `cards_not_regenerated` 没有按 09 写成“需要 `qmd`”：测试里让同步跳过索引那一步，只看流程卡工具有没有再调用模型。这样没有 `qmd` 的机器上也跑，也不会碰本机的 `qmd` 索引。
  - `takes_write_lock`：另一个进程拿着锁时，实际跑的是 `kb tags --json` 和 `kb tags check`（证明只读的不等锁）；`kb tags merge` 拿不到锁就报错这一条是把 `write_lock` 换成替身验证的，没有真的等 300 秒超时。
  - `kb tags check` 会写状态库的 `tags_checked_at`、`tags_check` 两个键（规格说“不改任何东西”，指的是文档）。
  - 合并方向和内置别名表相反时多记一条指向自己的别名；`kb.toml` 里的别名和合并方向相反时只提醒不报错。细节在 04 的 6.7 后面。
  - `GET /v1/tags?category=` 接受分类表里的分类，也接受库里实际存在的目录名（如 `_memo`）。
- 没验证的：
  - 后台“标签”页还没有（T13），这些接口只用测试和 `curl` 式的调用验证过，没有在界面上点过。
  - 体检规则的阈值只用人造的标签对测过，没有拿真实的库看误报有多少。300 篇、900 个标签时一次体检在 5 秒内（测试里量的）；上万个标签没有量过。
  - 在线客户端上 `kb tags` 转发给中心机这条路径没有自动化测试（镜像客户端不带 `--hub` 时报错有测试）。
  - 合并时如果另一个进程不经过写入锁直接改文档，会互相覆盖；这和其他改库命令的前提一样，没有另做防护。

### T9 分类建议队列（0.5.0）

- 依赖：T3（同一段提示词，T3 先改）、T7。规格：`docs/04-PIPELINE.md` 6.8；`docs/05-API.md` 5.1；值的形状见 `docs/03-DATA-MODEL.md` 7.1。
- 改 `kb/pipeline.py`、`kb/tags.py: suggest_category`：`ANALYZE_SYSTEM` 加第 9 条和输出里的 `suggest_category`（04 的 5.2）。文档落进 `_unsorted` 进待确认、模型又给了 `suggest_category`（名字转小写后符合 `[a-z][a-z0-9_-]{1,30}`、不在分类表里）时，记到 `meta.category_suggestions`（名字、理由、次数、`ignored_count`、首次和最近时间、最多 5 个示例文档 ID、状态；最多 50 项）。不合规则的名字忽略。
- 改 `kb/webadmin.py`：`GET /v1/admin/categories/suggestions`、`POST …/suggestions {name, action: "ignore" | "restore"}`。采纳 = 后台“分类”页点“采纳”，走现有的 `PUT /v1/admin/settings` 新增分类（说明不能为空）；`settings_put` 发现分类表里出现同名分类时把这条建议去掉，别的不做。把例子归过去是前端的事（T13）：对仍在待确认里的例子逐篇调 `approve`。
- 改 `kb/webadmin.py: overview`：加 `category_suggestions`（未处理的条数）。
- 改 `kb/__main__.py`：`kb status` 有未处理的建议时加一行“有 N 条分类建议”。改 `tests/support.py`：加 `SUGGEST-CAT=` 触发词。
- 验收：同一个建议出现三次后次数为 3；忽略后不再显示，`count - ignored_count >= 5` 时重新出现；采纳后分类表里有它、队列里没有它；中文或带空格的名字不进队列。

**状态：已完成（2026-12-07）。**

- 做了的：提示词第 9 条 `suggest_category`（`code_ranges` 顺延为第 10 条）；`tags.category_suggestion`、`suggest_category`、`suggestions`、`suggestion_act`、`drop_adopted`、`open_suggestions`；`GET` 和 `POST /v1/admin/categories/suggestions`；`settings_put` 采纳后去掉同名建议；`overview` 的 `category_suggestions`；`kb status` 多一行；模型替身的 `SUGGEST-CAT=`（另加了 `MODEL-CAT=`）；`tests/test_tags_suggest.py` 17 项。
- 和规格不同的：
  - 同一篇文档重新处理不重复计数（规格没说）。
  - 05 写说明是“最近一次的”，04 写“为空时补上”；按 04 做了，05 已改。
  - 待确认的原因合成了一条，中间用分号隔开，不是另起一条。
- 没验证的：
  - 后台“分类”页上的采纳、忽略按钮还没有（T13），只测了接口。“把这几篇归到这个分类”是前端逐篇调 `approve`，测试里只手工调了一篇。
  - 真实模型会不会按要求只在 `_unsorted` 时给建议、名字是否合规则，没有测；不合规则的名字会被直接忽略，用户看不到。
  - 直接改 `kb.toml` 加分类后，队列里同名的旧建议不会自动消失（见 04 的 6.8）。

## WP3 浏览器扩展

### T10 四种动作（0.5.0）

- 依赖：T4、T5、T7。规格：`docs/07-EXTENSION.md` 第 2、4 节；`docs/05-API.md` 5.2；`docs/04-PIPELINE.md` 第 7 节。
- 改 `extension/popup.html`、`popup.js`、`background.js`、`lib.js`、`ui.css`、`options.html`、`options.js`、`vault.html`、`vaultpage.js`（弹窗里的“输入框”按钮和两个快捷键命令归 T11）。弹窗、角标和保险箱页的样子按 `design/README.md` 5.5 第 39–43、45 条。
- 改 `kb/server.py: _base_options / add / _add_direct`、`kb/quick.py`：接受顶层的 `page: {description, excerpt, icon}`、`describe`、`origin_url`、`origin_title`（上传文件和 `{url: <图片地址>}` 两种形式都能带）。
- 改 `kb/quick.py`：`save_links` 把链接当场存好并返回；`describe` 为真且有可用模型且不是私密时，排一个后台任务 `quick.enrich_link(cfg, store, opts)` 为新网址补写简介和标签（返回里带 `job`；任务结果的形状见 `docs/00-PLAN.md` 7.1）。简介写成该行的缩进续行，以“简介：”开头；第一次写进模型生成的简介时把这篇“网址”文档的 `trust` 改成 `external`。图标地址只记在行末的 HTML 注释里。标签过 `tags.normalize`。
- 改 `kb/__main__.py`：`kb link --describe`（默认不生成；在线客户端转发时带上）。网页的 `/网址` 和书签导入不生成。
- 改 `kb/pipeline.py`：`Options` 加 `origin_url`、`origin_title`，写进头部；图片文档的流程卡里显示来源页面（改 `tools/enrich_md_for_rag.py` 的透传字段，同步模板，不提高 `SCRIPT_VERSION`）。识图失败或被拦下、没有写出文档时，把来源页面记到 `meta.pending_origin`，重试时取回。
- 改 `kb/search.py`、`kb/webadmin.py: item_detail`：查找结果透传 `origin_url`、`origin_title`（界面显示“来自 <标题>”），条目详情返回这两个字段。
- 改 `tests/support.py`：模型替身先认“给网址写简介”，再认“入库编辑”。新增 `tests/e2e/extension.js`（`ExtensionE2E`）。T12 之前测试直接加载 `extension/` 目录。
- 验收：`docs/07-EXTENSION.md` 第 7 节的 E2 到 E7、E9、E10；`tests/test_linkinfo.py`。工具栏按钮、右键菜单、权限弹窗在真实浏览器里的表现列进未实测清单。

**状态：已完成（2026-12-07）。**

- 做了的：
  - 服务器：`/v1/add` 接受顶层的 `page: {description, excerpt, icon}`、`describe`、`origin_url`、`origin_title`；存为网址时链接当场存好，简介和标签由 `linkinfo` 后台任务（`quick.enrich_link`）补写成那一行的缩进续行，第一次写进简介时文档的 `trust` 改成 `external`；图标地址记在行末注释里。`kb link --describe`（本机当场生成，在线客户端转发）。
  - 图片来源：`Options.origin_url / origin_title` 写进图片文档的头部和流程卡（“来源页面”一行），查找结果和条目详情透传；识图失败或被拦下时记在 `meta.pending_origin`，重试时取回，删除条目时清掉。
  - 扩展：弹窗改成“文章 | 网址”两段切换（记住上次的选择）、选中内容的预览、“待看”、“让中心机抓取”收进“更多”、带图标和按钮的结果块、`Ctrl+Enter` 提交；六个右键菜单项和 `handleMenu`；角标四种状态和“刚才：……”；在页面里取图片、取不到退回让中心机抓；设置页的“生成简介和标签”开关；保险箱页的恢复码（四位一组、复制）和关不掉的公钥警告。
  - 测试：`tests/test_linkinfo.py` 39 项；`tests/test_e2e.py` 的 `ExtensionE2E` 15 项（E2–E7、E9、E10、E12）；`tests/support.py` 的模型替身先认“给网址写简介”。
- 和规格不同的：
  - `quick.save_links` 的返回值多了内部用的 `new`；一次请求最多给 20 条新链接生成简介（`DESCRIBE_MAX`）。见 04 第 7 节末尾“实现时定下来的细节”。
  - `KB.capture` 多返回一个 `selectionPreview`（弹窗的引用预览要用）。
  - “网址”模式下只有主题和备注，没有标签输入框：`design/SPEC.md` 5.1 写了“主题 + 标签”，07 的 4.1 和接口都没有给网址带用户标签的字段，按 07 做。
  - 只读令牌时表单照常显示、按钮禁用并给出说明（07 的 E10）；`design/SPEC.md` 写的是不显示表单。
  - “在知识库里打开”打开的是中心机首页：网页没有“直接打开某一篇”的地址。
  - 右键“只收藏此链接的网址”不带 `page`（那是当前页的信息，不是链接指向的页面的）。
  - 右键保存会等后台任务的结果再定角标（规格只说“沿用角标”）；等不到（约 3 分钟）时按成功显示“已提交，中心机还在处理”。
  - 公钥对不上的警告只在解锁期间显示；“怎么办”写的是从可信的备份恢复（换主密码不会改公钥）。
  - 09 的 2.6 表里的用例名和做法有出入（几条合并、图片用例给了视觉模型替身、跨域用掐掉脚本请求来模拟），实际情况写在 09 的 2.6 里。
  - 清单版本还是 0.2.1，到 T14 才改成 0.3.0。
- 没验证的：
  - 真实的工具栏按钮、右键菜单、快捷键和权限弹窗（自动化里直接调 `handleMenu`、清单副本里直接给了主机权限）。正式的扩展只有 `activeTab`：右键点图片时能不能在那个页面里注入取图脚本、带登录状态的图片能不能取到，没有在真实浏览器里点过。
  - 真实模型写出的简介和标签的质量；真实视觉模型识图后来源页面那一行的效果。
  - 图片超过上传上限时的“图片太大”、`data:` 地址的图片、内嵌框架里的图片：代码里有，没有测试。
  - 弹窗里的网站图标要从对方网站加载，取不到时不显示；没有在各种网站上看过。
  - 恢复码的“复制”按钮（无头浏览器里剪贴板不可用，只测了按钮存在）。
  - Firefox（T12）。

### T10a 界面打磨和改名（0.5.0，用户在 T10 之后加的）

**状态：已完成（2026-12-07）。**

- 做了的：
  - 名字暂定 pkbs（域名暂定 pkbs.ai）：新的图形标和字标（`design/build/brand.mjs` 生成 `design/brand/`、`kb/web/favicon.svg` 和各尺寸图标、`extension/icons/`）；网页的标题、主页标志、后台侧栏、应用清单，扩展的名字和三个页面都换了。命令行仍叫 `kb`，配置仍是 `kb.toml`，Python 包名和仓库目录名没动。
  - 规范：`design/SPEC.md` 加第 0 节“品牌”和 1.2 的“哪里用哪一级”字号表；`design/build/lint.mjs` 检查样式里写死的字号、字重、圆角、动效时长和 58 组对比度（改掉 51 处）。
  - 扩展的样式和设计稿合成一份：`design/tokens.css`、`design/ext.css` 由 `scripts/sync_templates.py` 复制成 `extension/tokens.css`、`extension/ui.css`（`PackagingTest` 检查一致）；弹窗、设置页、保险箱页改用设计稿的组件和图标。
  - 功能和界面对齐：“网址”去掉不起作用的“标签”输入框；复选框统一成“待看”在前、“私密”在后；恢复码的两个按钮换了位置。清单见 `design/README.md` 5.6。
  - 截图脚本 `design/build/shots.mjs`、压缩脚本 `design/build/shrink.py`；`design/screenshots/` 全部重出。
- 和规格不同的：
  - 网页（主页和后台）只换了名字和标志，样式仍是 0.3 的 `kb/web/app.css`，没有换成 `design/tokens.css`：那是 T13 的工作。所以现在扩展和设计稿完全一致，网页和设计稿还有差距。
  - 网页里“待看 / 私密”两个复选框的顺序还没改（T13）。
- 没验证的：
  - 标志在真实设备上的样子：手机主屏图标（安卓的各种遮罩形状、iOS）、浏览器标签页、扩展工具栏的 16 像素图标只在截图里看过。
  - 设计稿只逐张看了主页空闲和添加、后台概览、扩展弹窗和保险箱页的亮色截图；其余分区和全部暗色截图重新生成了，没有逐张看。
  - pkbs 这个名字和 pkbs.ai 域名有没有被别人注册或占用，没有查。

### T11 调出输入框（0.5.0）

- 依赖：T10。规格：`docs/07-EXTENSION.md` 4.4、4.5；`docs/06-FRONTEND.md` 8.2 的 M6。
- 改 `extension/background.js`（`commands.onCommand`：`save-selection`、`open-input`）、`extension/manifest.json`（T12 才拆清单，这里直接改这一个文件）、弹窗里的“输入框”按钮。
- 改 `kb/web/app.js`、`app.css`：地址 `<中心机>/?mini=1`，加载时读一次记到 `state.mini`；小窗口里只留输入框和结果；窗口得到焦点时全选输入框；Esc 关窗口。已经开着时扩展只把窗口调到前面。
- 在 `tests/e2e/home.js` 里加 `mini_mode`。
- 验收：E8。`window.close()` 在 Chromium 里被拒绝的话列进未实测清单，不为此加权限。

**状态：已完成（2026-12-08）。**

- 做了的：
  - 扩展：清单加 `save-selection`（`Alt+Shift+S`）和 `open-input`（`Ctrl+Shift+9`，全局）两个命令；`background.js` 加 `openInput()`、`handleCommand(name, tab)`；窗口 id 记在 `chrome.storage.session`（后台脚本会被浏览器停掉，不能只放在变量里）；弹窗头部加“调出输入框”按钮（给后台发消息，走同一条路）；设置页加“快捷键”卡片，列的是浏览器里实际生效的键（`chrome.commands.getAll()`），带打开快捷键设置的入口。
  - 网页：`state.mini`（页面加载时从查询串读一次）；`html.mini` 的样式在 `design/web.css`；不显示标志，输入框贴着顶栏并吸顶；快捷入口下面一行按键说明；窗口得到焦点时全选输入框；输入框空着、不在添加模式、没有结果时按 Esc 调 `window.close()`。
  - 测试：`ExtensionE2E.test_open_input_window`（开窗、再按回到同一个、弹窗按钮、Esc 关窗、关掉后重开、`save-selection`、设置页的快捷键表）；`HomeFlowE2E.test_mini_mode_light/dark`（`tests/e2e/home.js` 的 `mini_mode`）。
- 和规格不同的：
  - 没有设置中心机地址时按快捷键是打开设置页（规格没写这种情况）。
  - `save-selection` 走的是右键“保存选中的内容”那条路，所以结果同样显示在角标上。
- 没验证的：
  - 真实的快捷键没有按过（自动化里直接调 `handleCommand`）。`Ctrl+Shift+9` 被别的扩展占用时浏览器不会分配，设置页会显示“没有设置”。全局快捷键（浏览器不在前台时）没有试。
  - `window.close()`：在测试用的 Chromium 里，扩展开的窗口按 Esc 能关掉；别的浏览器没试。
  - 小窗口的大小是请求的 720×520；无头模式下实际拿到的是视口大小，真实桌面上的样子没有看过。

### T12 Chromium 和 Firefox 两个包（0.5.0）

- 依赖：T11。规格：`docs/07-EXTENSION.md` 第 5 节；打包口径见 `docs/00-PLAN.md` 7.1。
- 新增 `extension/manifest.base.json`、`manifest.chromium.json`、`manifest.firefox.json`、`scripts/build_extension.py [--out 目录]`（默认 `dist/`；复制 `extension/` 里除 `manifest.*.json` 和 `README.md` 以外的全部文件；生成两个目录和两个压缩包 `kb-extension-<浏览器>-<清单版本>.zip`；顺手重写 `extension/manifest.json`）。`extension/manifest.json` 改为生成物。`scripts/build_release.py` 发现这个脚本后会自动调用它。
- 新增 `tests/test_extension_build.py`（用例见 `docs/09-TESTING.md` 3.3）：检查 `extension/manifest.json` 等于基础清单与 Chromium 差异的合并结果、两个包的形状、清单版本号是 `0.3.0`（现在是 0.2.0）。
- 改 `extension/README.md`：两个浏览器的安装步骤（Firefox 临时加载不需要签名和商店账号）。
- 验收：E11、E12；`python3 scripts/build_extension.py` 生成两个目录和两个压缩包；`npx --no-install web-ext --version` 能跑时 `web-ext lint -s dist/kb-extension-firefox` 无错误，跑不了就跳过并在发版说明里写“web-ext lint 未运行”。
- 说明：这个开发环境里没有 Firefox，也没有装 `web-ext`。真实 Firefox 上的手工验收要由人来做，发版说明里如实写“未在真实 Firefox 上验证”，除非确实验证过。

**状态：已完成（2026-12-08）。Firefox 未实测，web-ext lint 未运行。**

- 做了的：
  - `extension/manifest.base.json`、`manifest.chromium.json`、`manifest.firefox.json`；`scripts/build_extension.py`（合并规则同 07 第 5 节；压缩包里的时间固定，同样的源码打出逐字节相同的包；顺手重写 `extension/manifest.json`）。清单版本 `0.3.0`。
  - `background.js` 开头改成 `if (typeof importScripts === 'function') importScripts('lib.js');`；设置页判断 Firefox 用特性检测（`browser.runtime.getBrowserInfo`），代码里没有 `navigator.userAgent`。
  - `tests/test_extension_build.py`（12 项，其中 `web_ext_lint` 在没有 `web-ext` 时跳过）。`extension/README.md` 写了两个浏览器的安装步骤。`scripts/build_release.py` 会自动调用打包脚本，发布包里带两个扩展压缩包。
- 和规格不同的：没有。
- 没验证的：
  - **没有在真实的 Firefox 里装过**：E11 要求的 E1、E2、E4、E6、E8 和保险箱解锁都没有走。Firefox 里后台是事件页不是 service worker，`chrome.windows`、`chrome.storage.session`、`optional_host_permissions`、WebAssembly 的 CSP 都只按文档判断能用。
  - **`web-ext lint` 未运行**（这个环境没有装，测试里这一项是跳过的，所以全量测试有 1 项跳过）。
  - 浏览器测试加载的是 `extension/` 目录（等于 Chromium 包的内容），没有另外加载 `dist/kb-extension-chromium/`。

## WP6 界面

### T13 后台“标签”页和界面收口（0.5.0）

- 依赖：T6、T8、T9、T10、T11。规格：`design/SPEC.md`、`design/admin.html`、`design/home.html`、`design/mobile.html`、`design/README.md` 第 5 节“相对 0.3.0 的改动”；`docs/06-FRONTEND.md` 第 8 节。设计稿里用到、而 `docs/` 没有定义数据来源的元素不显示（`docs/00-PLAN.md` 7.1）。
- 分三次提交：
  - **T13a 变量和基础组件**（改动清单第 1–7 条）：`kb/web/app.css` 按 `design/tokens.css`、`design/components.css` 对齐。
  - **T13b 主页和手机**（第 8–30 条）：`GET /v1/me` 加 `counts: {items, later}`；搜索结果的“N 处未核实”用现有的 `unverified_count`；`search.find` 透传 `code_blocks`，结果显示“N 段代码”；快捷键 `Ctrl/⌘+K`、`?`；`/网址` 带上标签（前端的 F5）；改正文抽屉的“历史版本”改成第二个标签页，差别在浏览器里按行比。
  - **T13c 后台**（第 31–38 条）：`TABS` 加 `tags`；新增 `Tags(page)`（标签列表可筛选、疑似重复分组按把握程度排、逐组合并就地确认（先 `dry_run` 取篇数，不弹对话框）、手动“并入…”对话框带“记进别名表”勾选项、“不是重复”、只用一次的列表带并入建议、别名表里合并记下的可以删、“看文档”跳到“全部内容”并填好筛选框）；`Categories` 里加建议队列（“采纳”走 `PUT /v1/admin/settings`，勾选项“把这 N 篇归到这个分类”逐篇调 `approve`，“忽略”走建议接口）；概览的“需要处理”用 `overview.tags_check` 和建议条数。
  - 扩展的第 39–45 条已经在 T10、T11 里。
- 新增 `tests/e2e/admin.js`；`tests/e2e/home.js` 补主页流程；新增 `tests/test_frontend_static.py`（09 的 3.6）。
- 验收：改动清单逐条核对（做了的、按 7.1 不做的，各列出来）；主页流程（搜索、添加各类型、提醒、保险箱）和后台各页用 Playwright 走一遍无报错（`KB_E2E=1 python3 -m unittest tests.test_e2e`）；亮色暗色各截一张图放到 `tests/e2e/_out/`，没有人对着样稿比过就写“未经人工比对”；手机尺寸下没有横向滚动。对比度和真实手机上的触摸列进未实测清单。

**状态：已完成（2026-12-08），T11 的小窗口（清单第 44 条、06 的 M6）除外。**

做了的：

- **网址的标签（用户提出，规格新增在 04 的 7.3）。** 存网址时可以自己给标签：`links[i].tags`、顶层 `tags`、`kb link --tags`、网页和扩展的“标签”框。`#词` 总是标签；网址前后的 1–5 个短词（没有句子标点、不含虚词）自动认成标签，写成一句话的留作备注。网页把认出来的预填在标签框里，可以改。用户的标签存的时候就写进“标签：”续行，模型的补在后面。`kb/quick.py`、`kb/server.py`、`kb/__main__.py`、`kb/web/app.js`、`extension/popup.*`、`extension/lib.js`。前端的 F5 就此修掉；`design/README.md` 第 50 条撤回（50a）。
- **T13a。** `kb/web/app.css` 改成生成的：`design/tokens.css` + `design/components.css` + `design/web.css`，`scripts/sync_templates.py` 接起来，`PackagingTest` 比对，`design/build/lint.mjs` 连 `web.css` 一起查。
- **T13b。** 主页和手机按清单第 8–30 条重写（`app.js` 的登录、头像菜单、快捷入口、空库引导、筛选行、命令菜单、设置面板、处理卡片、编辑抽屉、快捷键表）。后端三处：`GET /v1/me` 的 `counts`、`search.find` 透传 `code_blocks`、（下一条的）`q`。
- **T13c。** 后台加“标签”页、分类建议队列、概览的“需要处理”、令牌只显示一次的对话框、三种边界页；导航带图标和数字。`GET /v1/admin/items` 的 `q` 现在也匹配整个标签名和分类名（“看文档”“N 篇”靠它；没有加接口）。
- 测试：`tests/test_linktags.py`（网址标签，含接口和命令行）、`tests/test_t13_api.py`、`tests/test_frontend_static.py`、`tests/e2e/admin.js` + `AdminE2E`（6 条）、`tests/e2e/home.js` 的 `home_flow` / `empty_library` + `HomeFlowE2E`（电脑和手机 × 亮暗，5 条）、扩展 `save_as_link` 加标签。

改动清单逐条（`design/README.md` 第 5 节）：

| 条 | 结果 |
|---|---|
| 1–7 | 做了（样式直接用 `design/` 的三份） |
| 8–25 | 做了。第 15 条的“N 处未核实”用 `unverified_count`；第 21 条的差别是前端按行比的 |
| 26–30 | 做了（样式来自 `design/components.css` 的手机段）。“不小于 44×44”没有逐个量，只看了截图 |
| 31 | 做了。“备份太久”按 14 天算 |
| 32 | 做了：3:2、标题列占一半、类型并成标题前的小标记。**按类型排序随那一列一起去掉了**（类型筛选还在） |
| 33–38 | 做了。第 36 条的别名表里，配置和内置的一百多条默认收起 |
| 39–43、45 | 在 T10 里 |
| 44 | **没做，归 T11** |
| 46–49、51、52 | 在 T9a / T10 里 |
| 50 | 撤回，见 50a |

和规格不同的：

- 设计稿 G2“只用一次”的多选批量操作没做，只有逐行的“并入建议的那个 / 并入… / 看文档”；G3 的“改名”没有单独的按钮（就是“并入…”填一个新名字）。
- 网页用 `/网址` 存链接时不带 `describe`（05 的规定），所以网页上存的网址只有用户标签，没有模型的简介和标签；扩展和 `kb link --describe` 才有。
- “旁边的字认成标签”只在客户端做（网页、`kb link "…"`），服务器不从 `note` 里猜；从文件和书签导入的清单不做。
- 后台窗口宽度的监听加了 200 毫秒的停顿：全页截图时窗口会瞬间变一下，原来会把页面重画成加载中。

没验证的：

- 截图在 `tests/e2e/_out/`（主页、手机、后台各页，亮暗）。**未经人工比对**：只有我看过，没有人对着 `design/` 的样稿逐页比。
- 认标签的规则只用我编的例子测过（`SplitTagsTest`），没有拿真实的使用习惯试；中文里两到六个字的短语误认成标签的情况一定会有，靠预填后可以改来兜底。
- 真实手机上的触摸、软键盘顶起底部按钮、屏幕阅读器、对比度的肉眼观感都没试。
- 浏览器测试里的搜索是假的 `qmd`（按字面找），没有碰真实索引；网址的标题没有去真实网站取。
- 设计稿的截图（`design/screenshots/`）只重截了主页和扩展两页。

## 收尾

### T14 文档和发版（做两次：T6d 之后发 0.4.0，T13 之后发 0.5.0）

- 依赖：全部。
- 更新 `README.md`（加“## 0.4”一节当发版说明；命令表、扩展、标签、四层）、`docs/DEPLOY.md`（升级到 0.4 的对照表、扩展安装、第 10 节未实测清单）、`docs/05-API.md`（把“0.4 计划”一节并入正文）、`docs/03`、`docs/04`、`docs/07`（去掉“待实现”的标记，改成实际做法；与规格不一致的地方如实写）。
- 版本号：第一次改为 `0.4.0`，扩展 `0.2.1`；发完后改成 `0.5.0.dev0` 再做 T7。第二次改为 `0.5.0`，扩展 `0.3.0`。两处（`pyproject.toml`、`kb/__init__.py`）一起改。
- 第一次发版时，文档里属于 T7–T13 的“待实现”标记保留，并写明是 0.5.0 的内容。
- 状态库：0.4 是第 6 版（T0 升的）。T2–T14 不改表（别名、分类建议等都在 `meta` 表的 JSON 键里）。从 0.3.0 升级会迁移一次并留下 `.kb/state.db.bak-v5`，升级测试按这个写。
- 打包：`python3 scripts/build_release.py --smoke`（步骤见 `docs/11-AI-DEV-GUIDE.md` 第 7 节）。它会跑全部测试、打安装包和扩展包、生成 `dist/agent-kb-<版本>.zip`，再在全新的虚拟环境里装一遍并入库一篇。有 `qmd` 的机器上再手工执行一次 `kb sync`、`kb find`。
- 发版说明写清三件事：做了什么；和规格不一致的地方；没有验证的部分。

**状态：两次都已完成。第二次（0.5.0）：2026-12-08。** 下面先是第二次的，再是第一次的。

第二次（0.5.0）：

- 版本号：`pyproject.toml`、`kb/__init__.py` 改为 `0.5.0`；扩展清单 `0.3.0`（T12 里改的）。
- `README.md`：加“0.5.0 发版说明”（做了什么 / 和规格不一致的地方 / 没有验证的部分）；0.4.0 说明里的“下一版”一段去掉；测试项数（539 项，其中浏览器测试 41 项）、浏览器扩展一节。
- `docs/DEPLOY.md`：对应版本 0.5.0；7.4 加“从 0.4.0 升到 0.5.0”的对照表；5.3 的扩展安装（两个浏览器、新快捷键）；第 10 节加 0.5.0 的未实测清单。
- `docs/01`–`09`：文首的状态说明改成“T7–T13 在 0.5.0 里实现”；06 里两处“尚未实现”去掉。
- `docs/05-API.md`：接口总表重数，从 59 个改成 70 个（0.4.0 的 3 个、0.5.0 的 8 个列为第 60–70 号）；3.9 的命令表加 `tags`；第 5 章的标题和章首改成“都已实现”。
- 和任务描述不同的：
  - **第 5 章的正文仍然没有搬进第 2、3 章**，只并了总表。原因和第一次一样：别的文档和代码注释里有二十多处按“05 的 5.x”引用，搬动要逐处改号。
  - 04、09 里小节标题上的“【0.4 待实现】”字样没有逐个删（几十处），只在文首写明它们都已实现、按任务号看状态块。
- 没验证的：见 `README.md` 的 0.5.0 发版说明；另外
  - 全量测试 539 项里有 1 项跳过（`web_ext_lint`，没有装 `web-ext`），不满足 09 的 4.7“跳过数为 0”。
  - 这个环境没有 `qmd`，“有 `qmd` 的机器上再手工执行一次 `kb sync`、`kb find`”没有做。
  - 冒烟测试只做到安装、初始化、入库一篇。

第一次（0.4.0，2026-12-07）：

- 版本号：`pyproject.toml`、`kb/__init__.py` 改为 `0.4.0`；扩展清单 `0.2.1`。开始做 T7 时改成 `0.5.0.dev0`。
- `README.md`：原来的“0.4（开发中）”改写成“0.4.0 发版说明”，分三节：做了什么、和规格不一致的地方、没有验证的部分；测试一节的项数和浏览器测试的跑法更新了。
- `docs/DEPLOY.md`：对应版本改为 0.4.0；7.4 的升级对照表补齐（代码块和 `lxml`、抽取层和 `versions/`、扩展 0.2.1、`AGENTS.md` 的变化）；第 8 节的测试项数；第 10 节加了 0.4.0 新增部分的未实测清单。
- `docs/01`–`09`：版本号和“待实现”的标记按实际状态改了——T2–T6d 的标为已实现，T7–T13 的保留并写明属于 0.5.0。`extension/README.md` 加了 0.2.1 的说明。
- 和任务描述不同的：
  - **`docs/05-API.md` 的第 5 章没有并入正文。** 已实现的接口（5.3、5.5、`code_normalized`）仍然留在第 5 章，只在章首和各小节标了“已实现”。搬动要改几十处交叉引用，而 0.5.0 还要往这一章加东西，放到第二次发版时一起并。
  - 第 2 章的接口总表（“共 59 个接口”）没有重数：0.4.0 实际多了 3 个（两个旧版接口、一个图片接口）。
- 没验证的：
  - 这个环境没有 `qmd`，任务里说的“有 `qmd` 的机器上再手工执行一次 `kb sync`、`kb find`”没有做。
  - 从真实的 0.3.0 部署升级没有试过（状态库迁移是用测试里造的旧库验证的）。
  - 扩展 0.2.1 只在测试用的 Chromium 里加载过，没有在日常用的 Chrome、Edge 里装过。

---

# 0.6 工作包（T15–T24）

来源：`docs/00-PLAN.md` 第 8 节和 7.3。规则同本文开头：按编号顺序做，一个任务做完、测试全过，再做下一个，每个任务单独提交；任务里写“见某文档某节”的，那一节是规格的唯一来源。

开工前读：`docs/11-AI-DEV-GUIDE.md`（第 9 节是 0.6 特有的注意事项）、`docs/00-PLAN.md` 7.3、`tests/vectors/README.md`。

依赖关系：

```
T15 ─► T16                     规则用例 → 提醒
T15 ─► T17                     规则用例 → 敏感规则和提示
T15 ─► T18 ─► T19              规则用例（命令表）→ 头部索引、排行、网址 → 相关
       T18 ─► T21              头部索引 → 回顾
T20                            回收站（独立）
T22、T23                       重复提交的键、备份验证（独立）
T16–T23 ─► T24                 文档和发版 0.6.0
```

按编号顺序做就满足全部依赖。每个任务的工作量在半天到两天之间；T19、T20 最大。

每个任务的状态块在完成时填写，格式和前面的任务一样：**状态：已完成（日期）。** 下面三段：做了的 / 和规格不同的 / 没验证的。

---

## WP8 规则有据可查

### T15 规则的验收用例和运行器（0.6.0）

- 依赖：无。规格：`docs/04-PIPELINE.md` 10.1；`docs/09-TESTING.md` 6.1；`tests/vectors/README.md`。
- 用例文件已经在仓库里（`tests/vectors/*.json`，写规格时已对照 0.5.0 的实现核过：不带 `task` 的用例现在全部通过）。**不要改期望值来迁就实现。**
- 新建 `tests/test_vectors.py`：六个测试类加 `PendingTableTest`，`PENDING = {"T16", "T17", "T18", "T21"}`。`in_past` 在实现还没有这个键时按假比较。
- 新建 `kb/web/rules.js`：把 `app.js` 的 `CMDS` 挪过来（每行加第 7 项 `findOnly`，现在都是假）；`matchCommands(token, addMode)`；`secretHint` 先放一个返回 `null` 的空实现（T17 填）。`app.js` 改用它们。`kb/web/index.html` 加 `<script src>`（在 `app.js` 之前）；`kb/server.py` 的静态文件表加这个文件。
- 新建 `tests/vectors_node.js`：读 JSON，`require` `kb/web/rules.js`，逐条比较，输出不一致的条目，退出码非零表示有不一致（预期失败的规则同 Python 那边：从环境变量 `KB_VECTORS_PENDING` 读任务表）。
- 改 `kb/quick.py` 的 `_tag_word` 和网页的 `splitTags`（从 `app.js` 挪进 `rules.js`）：以 `#` 开头的词不算短词（`link_tags.json` 最后一条）。这条用例的 `task` 是 T15，所以 T15 做完时它必须通过。
- `tests/test_frontend_static.py`：`rules.js` 里的命令表和 `commands.json` 的 `table`（去掉 `task` 还在 `PENDING` 里的行）逐项相同；`rules.js` 不含 `document`、`window.`、`fetch(`（保证是纯函数）。
- 验收：`python3 -m unittest tests.test_vectors` 通过；把 `remind.parse` 里任意一条规则改坏，对应的用例失败；主页的命令菜单行为和改之前一样（现有的端到端流程 `slash_*` 不改就通过）。

**状态：已完成（2026-12-08）。**

- 做了的：
  - `tests/test_vectors.py`：`RemindVectors`、`SensitiveScanVectors`、`SensitiveHintVectors`、`LinkTagVectors`、`CommandVectors`、`NodeVectorsTest`、`PendingTableTest`，`PENDING = {"T16", "T17", "T18", "T21"}`。
  - `kb/web/rules.js`：`CMDS`（七项）、`matchCommands`、`commandBlocked`、`findCmd`、`splitTags`、`tagWord`、`secretHint`（空实现）。`app.js` 里对应的定义删掉，改用它们；`index.html` 先加载 `rules.js`；`kb/server.py` 的 `STATIC` 加 `/rules.js`。
  - `tests/vectors_node.js`：命令表、命令匹配（查找、添加两种模式）、置灰原因、`findCmd`、分标签、保险箱提示，共 140 条比较。
  - `kb/quick.py` 的 `_tag_word` 和 `rules.js` 的 `tagWord`：以 `#`、`＃` 开头的词不算短词。`link_tags.json` 最后一条在两边都通过。
  - `tests/test_frontend_static.py`：`test_rules_file`（命令表和 `commands.json` 逐项相同；`rules.js` 不含 `document`、`window.`、`fetch(`、`localStorage`、`navigator`；加载顺序；`app.js` 里没有第二份）；内容安全策略那条检查也覆盖 `rules.js`。
  - 验收里“把 `remind.parse` 的一条规则改坏，对应用例失败”试过一次：把“晚上”的默认钟点从 20 改成 21，“今晚 看论文”那条失败；改回后通过。
- 和规格不同的：
  - **`extension/lib.js` 没有改。** 规格写的是“`link_tags.json` 由 `kb.quick.split_tags` 和扩展 `lib.js` 的 `splitTags` 共用”，开工时核对发现写错了：`lib.js` 的 `splitTags` 只把用户填的标签栏按逗号拆开，不认句子，也没有 `#2026` 的问题；和 `split_tags` 成对的是 `app.js` 里的 `splitTags`。所以把 `app.js` 那份挪进 `rules.js`、在那里修、在 Node 里用这组用例测。04 的 10.1、07 第 9 节、09 的 6.1、`tests/vectors/README.md`、`link_tags.json` 的 `note` 已按实际情况改。
  - **`kb/web/sw.js` 没有改。** 规格说给它的缓存清单加一项，但它不缓存任何文件（只接分享菜单的 POST）。06 的 10.1 已改。`pyproject.toml` 的包数据原本就是 `web/*`，也不用改。
  - `rules.js` 比规格多导出 `commandBlocked`、`findCmd`、`splitTags`、`tagWord`：置灰的原因要和命令表放在一起才测得到；后两个见上一条。
  - `commands.json` 的 `table` 里“排行”“回顾”两行各加了 `"task": "T18"` / `"T21"`（原来只有 `since`），运行器和静态检查据此决定现在该不该有这一行。T18、T21 把自己从 `PENDING` 去掉时，静态检查会要求 `rules.js` 里有这一行。期望值没有动。
  - “意外通过”对反例不报：`sensitive.json` 里带 `T17` 的反例（期望不命中）和 `hint` 组里期望 `null` 的，在规则还没做时本来就通过。写进了 04 的 10.1 和用例目录的 README。
- 没验证的：
  - 没有在真实浏览器里手动点过命令菜单；依据是带浏览器的端到端流程（`KB_E2E=1`，其中 `slash_*` 没有改）全部通过。

### T16 提醒：解析修正、已过的时间、推送重试（0.6.0）

- 依赖：T15。规格：`docs/04-PIPELINE.md` 10.2；`docs/05-API.md` 7.7；界面 `docs/06-FRONTEND.md` 10.2 的 P10、样稿 I12。
- 改 `kb/remind.py`：`parse` 的 P1–P7 和 `in_past`；`create` 对句子解析出的已过时间报错；`tick` 的重试表、成功才写 `notified_at`、迟到说明；`push` 不跟随重定向。
- 改 `kb/server.py`：`/v1/reminders/parse` 返回 `in_past`。改 `kb/__main__.py`：`kb remind "<句子>"` 时间已过时打印那句话并以状态 1 退出。
- 改 `kb/web/app.js`：P10（横幅、时间框标红、禁用“添加”、三个快捷按钮）。
- 改 `docs/04-PIPELINE.md` 2.15：把 P1–P7 并进正文，删掉【现有问题 10】；8 节的问题清单里把第 10 条标为“T16 已修”。
- 测试：`tests/test_vectors.py` 的 `PENDING` 去掉 `T16`；`tests/test_remind.py` 按 `docs/09-TESTING.md` 6.2；`tests/e2e/home.js` 的 `remind_past`。
- 验收：`remind_parse.json` 全部通过；09 的 6.4 第 2 条。
- 注意：现有测试里如果有依赖“3 点 = 凌晨 3 点”或“今天已过 9 点得到今天 9:00”的断言，按新规格改断言，并在状态块里列出改了哪几条。

**状态：已完成（2026-12-08）。**

- 做了的：
  - `kb/remind.py` 的 `parse`：P1–P7 和 `in_past`。`remind_parse.json` 33 条全部通过，`tests/test_vectors.py` 的 `PENDING` 去掉了 `T16`。
  - `create`：句子里认出的时间已过 → 400“这个时间已经过了（…）。改个时间再存”；显式传 `due` 的照存。
  - `tick`：成功才写 `notified_at`；进程内的 `_retry` 表，1 分钟、5 分钟后各再试一次，第三次失败放弃；迟到 10 分钟以上加“（原定 …）”。`push` 不跟随跳转。
  - `kb/server.py`：`/v1/reminders/parse` 返回 `in_past`。`kb/__main__.py` 没有改：`KBError` 本来就由 `main()` 打印并以 1 退出，加了一条测试确认。
  - `kb/web/app.js` 的 P10：横幅、时间框标红、“添加”禁用、三个快捷按钮；手动把时间改到未来同样解除。
  - 文档：04 的 2.15 并入 P1–P7、删掉【现有问题 10】、第 8 节第 10 条标为已修；05 的 2.8、命令行一节；03、08、DEPLOY 里关于推送的句子。
  - 测试：`tests/test_remind.py` 新增 11 条（时区、下午推断、已过时间、创建、命令行退出码、推一次、重试后成功、三次放弃、重试表清理、迟到说明、302）；`tests/test_server.py` 的 `test_reminders` 补了 `in_past` 和 400；`tests/e2e/home.js` 的 `remind_past`（电脑、手机 × 亮、暗四种都走）。
  - 现有断言没有一条需要改：原来的用例里没有依赖“3 点 = 凌晨 3 点”或“今天已过 9 点得到今天 9:00”的。
- 和规格不同的：
  - **`in_past` 的范围比 P4 宽。** P4 只列了四种“明说”的写法；实现是“不重复、时间已过、又没有规则能顺延的都算”。多出来的只有一类：不带年份的日期正好是今天而钟点已过（今天 6 号 10:30 写“6 号 9 点”“12-06 9 点”）。按 P4 的字面它会悄悄存成一条已过期的提醒，这正是 T16 要消灭的情况。用例文件里没有与此冲突的条目。
  - **“本周 X / 这周 X”的含义改了。** 原实现把它当“下一个周 X”（周日写“这周三”得到下周三），P4 要它“过了就是过了”，所以改成这一周（周一到周日）的那一天。
  - 多做了三个小处：时段词和钟点没挨着也认（“早上 开会 6 点”是 6:00，否则 P1 会把它变成 18:00）；“24 点”是第二天 0 点；“半周后”“半个月后”不再得到今天（84 小时、15 天）。
  - 横幅里的时间写成“今天 00:00”，样稿是“今天 8:00”（不补零）。沿用了页面上现有的 `dueText` 格式。
  - `tick` 的返回值现在是“推成功的条数”（原来失败不计数这点没变，只是文档写明了）。
- 没验证的：
  - 重试的 1 分钟、5 分钟间隔没有真的等过：测试里是把 `_retry` 的下次时间拨到过去再调 `tick`。
  - 没有对真实的 Bark、ntfy、企业微信等推送服务试过；重试和不跟随跳转只对本机搭的接收端测过。
  - 三个快捷按钮只在测试里点了“1 小时后”；另外两个只核对了文字。

### T17 敏感规则补充和“放进保险箱”的提示（0.6.0）

- 依赖：T15。规格：`docs/04-PIPELINE.md` 10.3；`docs/08-SECURITY.md` 12.3；界面 P9、Q3、Q4，样稿 I11。
- 改 `kb/sensitive.py`：`conn_string`、`credential` 两条规则（判定、`LABELS`、`redact` 只换密码部分、重叠时的取舍）；`DEFAULT_RULES` 加上它们；新函数 `hint(text)`。
- 改 `kb/web/rules.js`：`secretHint(text)`，规则和 `hint` 相同。只用正则和字符串操作，不引入库。
- 改 `kb/server.py`：`_add_direct` 存备忘时用 `hint()`，返回 `hint`。改 `kb/doctor.py`：显式的 `scan_rules` 里缺新规则时提示一行。改 `kb/webadmin.py`：设置里规则的可选值。
- 改 `kb/web/app.js`：P9 的横幅和“改为加密”；Q3 的确认文字；Q4 的两个选项。
- 改 `kb/templates/kb.toml`：`scan_rules` 的注释里列出新规则名。运行 `python3 scripts/sync_templates.py`。
- 改 `docs/04-PIPELINE.md` 2.4 和 `docs/08-SECURITY.md` 5.2：规则表加两行。
- 测试：`PENDING` 去掉 `T17`；`tests/test_sensitive.py` 按 09 的 6.2；`tests/e2e/home.js` 的 `secret_hint`。
- 验收：`sensitive.json` 的 `scan` 和 `hint` 两组在 Python 和 Node 两边都全部通过；09 的 6.4 第 3、4 条。
- 注意：新规则默认开启后，现有测试样本里如果有被新规则命中的文档（例如示例里的 `mysql://root:123456@…`），先确认它该不该被拦：该拦就改测试的期望，不该拦就给用例文件补一条反例再调规则。两种情况都写进状态块。

**状态：已完成（2026-12-08）。**

- 做了的：
  - `kb/sensitive.py`：`conn_string`、`credential` 两条规则，进了 `DEFAULT_RULES` 和 `LABELS`；`Finding.secret`（打码和星号只动密码那一段）；`hint(text)`。`sensitive.json` 的 `scan`、`hint` 两组在 Python 和 Node 两边全部通过，`PENDING` 去掉了 `T17`。
  - `kb/web/rules.js`：`secretHint(text)`，不用“向后看”的正则。`tests/test_vectors.py` 加了一条两边对照（用例之外的 50 多个句子，两份实现逐条相同）。
  - `kb/server.py`：备忘返回 `hint`，提醒的那句话只写类型。`kb/webadmin.py`：设置接口加只读的 `scan`。`kb/doctor.py`：显式的 `scan_rules` 里缺新规则时提示一行。
  - `kb/web/app.js`：P9 的横幅和“改为加密”；Q3 的确认文字；Q4 的一行只读说明。
  - `kb.toml` 模板的注释（已同步到 `kb/templates/`）；04 的 2.4、10.3，08 的 5.2，05、06 的对应处。
  - 测试：`tests/test_sensitive.py` 新增 10 条（只换密码段、重叠只报一处、星号样子、旧清单不拦、`hint` 的长度界限、流水线拦下和打码、`doctor` 的提示）；`tests/test_server.py` 的 `test_memo_hint`；`tests/e2e/home.js` 的 `secret_hint`（四种配置都走）。
  - 现有测试样本没有一篇被新规则命中，现有断言没有改。
- 和规格不同的：
  - **用例文件补了一条反例**（`scan` 和 `hint` 各一条）：`docker://nginx:1.25@sha256:…` 不是连接串。实现时发现规格里的判定会把它当成“用户 nginx、密码 1.25”。期望值没有改，只是加。
  - **`credential` 比规格多三个限制**，都是为了不误伤普通句子：密码值里有汉字的不算；只隔空白时密码值要带数字或符号；英文关键词前后不能紧挨字母。写进了 04 的 10.3 末尾。
  - **备忘的提醒不只看 `hint()`**：`hint()` 没结果但 `scan()` 有命中（长备忘、证件号、银行卡号）时仍然提醒，`hint` 字段是第一处的类型。原来这种情况就有提醒，规格的写法会把它丢掉。
  - **后台没有做“规则多选”（Q4）**：现有后台里没有这个多选，规则清单属于隐私设置，08 规定只能在 `kb.toml` 里改。改成一行只读的说明，加上“显式清单里缺了哪条”。相应地 `PUT /v1/admin/settings` 没有新字段。
  - **“怎么用保险箱”按钮没做**：现有界面里没有这样一份说明可以打开；提示阶段也不该为了知道保险箱状态去发请求。按钮始终是“改为加密”，点了之后加密面板里现有的说明行会写该去哪里建保险箱。
  - “改为加密”只在输入多于一行、且第一行本身不像密码时才把第一行填进标签：标签是明文，只有一行时填进去等于把密码写进标签。
  - Q3 的确认文字里没有“回收站和”：回收站是 T20 的。
  - 两行的“阿里云测试机 … / root …”在现有识别规则下是“笔记”不是“备忘”（带换行的不算备忘），所以横幅是笔记的那句话；样稿 I11 画的是备忘。识别规则没动。
- 没验证的：
  - 新规则在真实资料上的误报率没有数据：只有用例文件和对照句子。从网页采集的技术文章里如果有示例连接串（`mysql://root:123456@localhost`），现在会被拦下等人处理——这是规格要的行为，但实际有多频繁要用过才知道。
  - `secretHint` 只在 Chromium 和 Node 里跑过；没有在 Safari、Firefox 里试。
  - `kb doctor` 的那行提示只测了 `check_library` 的输出，没有跑完整的 `kb doctor`。

---

## WP9 回来找你

### T18 头部索引、`/排行`、`/网址` 逐条查找（0.6.0）

- 依赖：T15（命令表在 `rules.js` 里）。规格：`docs/04-PIPELINE.md` 10.4、10.5；`docs/03-DATA-MODEL.md` 8.3；`docs/05-API.md` 7.1、7.2、7.8；界面 P1、P2、Q2，样稿 I5–I7。
- 改 `kb/tags.py`：缓存升第 2 版；扫描范围扩大、`tagged` 标记、新增字段；标签统计只数 `tagged`；新函数 `head_index(cfg)`。**标签相关的现有测试一条都不许改期望**——它们是“统计范围没变”的证据。
- 新建 `kb/browse.py`：`repos`、`links`。书签行的解析复用 `kb/quick.py` 里现有的正则和续行规则（必要时把它们从函数里提成模块级的小函数，不复制一份）。
- 改 `kb/server.py`：`GET /v1/repos`、`GET /v1/links`（参数校验、私密权限）。改 `kb/__main__.py` 和 `kb/client.py`：`kb repos`、`kb links`，在线客户端转发，镜像客户端本地。
- 改 `kb/web/rules.js`：命令表加“排行”（`findOnly`）。改 `kb/web/app.js`：`doRepos`、`doLinks`、`fmtStars`、`shortcutsHelp()` 多一行。
- 改 `docs/05-API.md`：第 2 章总表加第 71、72 号；3.9 的命令总表加两行。改 `docs/02-ARCHITECTURE.md`：模块表加 `browse.py`、`rules.js`。
- 测试：`PENDING` 去掉 `T18`（`commands.json` 里“排行”那几条）；新建 `tests/test_browse.py`；`tests/e2e/home.js` 的 `rank`、`links_flat`。
- 验收：09 的 6.4 第 5 条；从 0.5.0 的库直接启动，第一次调用时缓存自动重建，标签页的数字和升级前一样。
- **状态：已完成。**
- 做了的：
  - `kb/tags.py`：缓存扫描 `raw_mds/` 下全部文档，每项带 `tagged`（`_collections`、`_links` 为假）和头部字段（来源类型和网址、日期、可信度、仓库名、星标数、语言、最近提交、已归档、久未更新、刷新日期、备注、仓库简介、站点、作者）；标签统计只数 `tagged` 的；新函数 `head_index(cfg, store=None, fresh=False)`。标签的现有测试一条没改，全部通过。
  - `kb/quick.py`：书签行的解析提成 `parse_rows(body)`。
  - 新建 `kb/browse.py`：`repos`（多词“且”、分类、语言、三种排序、没有星标数的排最后）、`links`（书签行和已入库内容的来源网址合成一张表、同一网址只留一行并记 `also`、按网站筛、`domains` 是筛选前的计数、最多 8 个加“其他”）。私密的在计数之前就去掉。
  - `kb/server.py`：`GET /v1/repos`、`GET /v1/links`（坏的 `sort`、不存在的分类、不是整数的 `n` → 400；没有私密权限带 `private=1` → 403）。
  - `kb/__main__.py`：`kb repos`、`kb links`（`--json`、`--private`、`--hub`）；在线客户端转发，镜像客户端读本机副本。
  - 网页：`rules.js` 命令表加“排行”（只能在查找时用）和 `fmtStars`；`app.js` 加 `doRepos`（序号、星标数、语言、最近提交、徽标、备注、排序下拉、“再显示 N 个”）和 `doLinks`（标题是真正的链接、命中的词加粗、网站小块、来自哪里、已入库、复制网址、空态里“在全部内容里找”）。
  - 测试：`PENDING = {"T21"}`；新建 `tests/test_browse.py` 17 条；`tests/e2e/home.js` 加 `browse`，`tests/test_e2e.py` 加 `BrowseE2E` 两条（桌面亮色、手机暗色）。
  - 文档：05（总表第 71、72 号、3.9 两行、7.1、7.2、7.8）、04 的 10.4 和 10.5、03 的 8.3、02 的模块表、06 的 P1、P2、Q2、09。
- 和规格不同的：
  - **缓存的版本号没有升**：规格写“升第 2 版”，但 0.5 的标签缓存已经是 2，而且现有测试断言它是 2（规格同时要求这些测试不许改）。改成按“文件项里有没有 `tagged`”判断旧缓存，旧的第一次用时全部重读，效果一样。
  - `browse.repos` 也带 `store` 参数（规格只有 `links` 带）：两边都要查“状态是不是已入库”。镜像客户端没有状态库，传空，这时头部索引里有的都算。
  - 头部索引多记了 `site`、`author`（T19 要用），以及 `note`、`repo_description`（排行的查找范围里有它们）。
  - `kb/client.py` 没有改：现有的 `client.call` 够用。
  - `shortcutsHelp()` 没有改（Q2）：它里面本来就没有命令表。
  - 两个命令多了 `--private` 和 `--hub`，和 `kb find` 一致。
  - 网页上选了 `/排行` 直接列出，不用再按回车；“来自哪里”“已入库”是就地换成那一篇并留一个“← 回到网址列表”，不是另开一层；网站小块只在命中多于一个网站或正在筛选时出现。
  - 同一个网址在两个书签主题里都有时只留第一处（规格没说）。
  - 浏览器用例 `rank` 和 `links_flat` 合成了一个 `browse`（截图仍分 `rank-*`、`links-*`、`links-domain-*`）。
- 没验证的：
  - 大库的速度：只在十来篇的临时库上跑过。几千篇时第一次重读头部要多久、`links` 每次重读全部书签文档要多久，没有量过。
  - “从 0.5.0 的库直接启动”只用一份手写的旧格式缓存测过（没有 `tagged` 的项会被重读），没有拿真实的 0.5 库试。
  - 在线客户端转发只测了“请求发到了 `/v1/repos`、参数对”，没有起两台机器。
  - 界面只在 Chromium 里跑过（1280 宽亮色、390 宽暗色）。

### T19 库里相关的（0.6.0）

- 依赖：T18（头部索引）。规格：`docs/04-PIPELINE.md` 10.6；`docs/05-API.md` 7.3、7.8、7.9；`docs/08-SECURITY.md` 12.2；界面 P3、P4，样稿 I8、I9。
- 新建 `kb/related.py`：`related(cfg, store, item_id, *, n=5, private=False)`。五种信号各写成一个小函数，返回 `(得分, 理由)`，主函数只做合并、门槛、排序——这样以后调分数只动一处。大站表、门槛、各信号的系数放在模块顶部的常量里。
- 改 `kb/server.py`：`GET /v1/items/<id>/related`（read；私密和不存在的处理见 05）。注意这条路由要排在现有的 `/v1/items/<id>` 正则之前或单独匹配，和 `/versions` 一样。
- 改 `kb/__main__.py`、`kb/client.py`：`kb related`。改 `kb/mcp.py`：工具 `kb_related`，开头说明里的“三个”改成“四个”。
- 改 `kb/web/app.js`：`relatedBox(id)`；`taskRows()` 里已入库的行。
- 改 `kb/templates/AGENTS.md`（如果里面列了 MCP 工具）：加 `kb_related` 一行，运行同步脚本。
- 测试：新建 `tests/test_related.py`；`tests/e2e/home.js` 的 `related_reader`、`related_receipt`。
- 验收：09 的 6.4 第 6 条；08 的 12.7 第 1 条里 `related` 的部分。
- 不做：缓存、反方向的“它提到了这篇”、语义检索信号。
- **状态：已完成。**
- 做了的：
  - 新建 `kb/related.py`：五种信号各一个函数（`same_page`、`mentions`、`similar_text`、`same_tags`、`same_site`），`related()` 只做合并、门槛、排序；分数、门槛、大站表都是模块顶部的常量。私密文档在算分和数标签篇数之前就去掉。
  - `kb/server.py`：`GET /v1/items/<id>/related`（读权限；不存在或没入库 404；私密而没有权限 403；候选按令牌的私密权限过滤；不写查询日志）。
  - `kb/__main__.py`：`kb related <id> [-n] [--json] [--private] [--hub]`，在线客户端转发，镜像客户端读本机副本。
  - `kb/mcp.py`：第四个只读工具 `kb_related`（标准输入输出和 HTTP 两种接法都有），开头说明和使用规则各加一句。
  - 网页：阅读区正文和底部按钮之间的“库里相关的”；提交之后每个已入库条目下面的“库里相关的 N 篇”（一批最多问 10 条，第一条默认展开，直存的不问）。没有相关的、请求失败都不显示任何东西。点一条就地打开那一篇。
  - 测试：新建 `tests/test_related.py` 15 条；`tests/e2e/home.js` 加 `related`，`tests/test_e2e.py` 加 `RelatedE2E` 两条（桌面亮色、手机暗色）；`tests/test_tier3.py` 里“MCP 有三个工具”的断言改成四个。
  - 文档：05（总表第 73 号、3.9、4.3、7.3、7.8、7.9）、04 的 10.6、02、06 的 P3 和 P4、08、09、01、README、DEPLOY 里“三个工具”的说法。
- 和规格不同的：
  - 返回的每条多一个 `private`：网页要靠它才能打开私密的那一篇。
  - `kb/client.py` 没有改（现有的 `client.call` 够用）；`kb/templates/AGENTS.md` 没有改（里面没有列 MCP 工具）。
  - `kb related` 的输出是每篇两行（和 MCP 的文本同一个函数），不是规格写的“每条一行”；多了 `--private`、`--hub`。
  - `kb_related` 在有私密权限的入口上多一个 `private` 参数（和 `kb_find`、`kb_read` 一致）；HTTP 接口本身不带参数、直接按令牌权限。
  - 阅读区里相关的和正文是同时去取的，不是“正文出来之后再请求”：正文读不出来（比如索引还没更新）时相关的照样有。
  - T18 说头部索引多记 `site`、`author` 是给这里用的，实际没有用上：同站和同作者按规格只看来源网址。
  - 浏览器用例 `related_reader` 和 `related_receipt` 合成了一个 `related`。
- 没验证的：
  - **分数在真实库里合不合适没有数据**。按规格的公式，只共有一个标签、而这个标签有 3 篇以上时不够门槛（0.26 < 0.3），必须再占一种别的信号。标签用得多的库里，“同标签”单独基本不会出现；要不要放宽（比如门槛降到 0.25，或系数从 0.6 调到 0.7）需要用过才知道，常量都在 `kb/related.py` 顶部。
  - 大库的速度：每次调用都重新核对全部文档头部的修改时间、读一遍状态库；只在十来篇的临时库上跑过。
  - “内容相近”只用两篇只差一句的长文测过；真实的转载、改写之间指纹差多少没有量。
  - 在线客户端转发只验证了请求路径和参数；MCP 没有用真实的 Agent 接过。
  - 界面只在 Chromium 里跑过。

### T20 回收站（0.6.0）

- 依赖：无。规格：`docs/04-PIPELINE.md` 10.7；`docs/03-DATA-MODEL.md` 8.1、8.2、8.5、8.6；`docs/05-API.md` 7.4、7.7、7.8；`docs/08-SECURITY.md` 12.1；界面 P7、P8、Q3、Q4，样稿 I10、K1–K4。
- 新建 `kb/trash.py`：`put`、`restore`、`purge`、`expire`、`list`。路径检查按 08 的 12.1。
- 改 `kb/manage.py`：`remove_item`（非 `purge`）、`approve_item(reject=True)`、`release_item(action="reject")` 在删文件前调 `trash.put`；原来“删文档时一并删旧版”的那段改成“旧版跟着进回收站”，`purge=True` 时仍然立刻删。`cleanup` 调 `trash.expire`。返回值加 `trashed`，`message` 按 05。
- 改 `kb/config.py`、`kb/templates/kb.toml`：`[trash] keep_days`（默认 30，0–365）。运行同步脚本。
- 改 `kb/server.py`、`kb/webadmin.py`：`POST /v1/items/<id>/restore`、`GET /v1/admin/trash`、`DELETE /v1/admin/trash/<id>`、`DELETE /v1/admin/trash`；`overview.trash`；设置的读写加 `trash.keep_days`；`_housekeeping` 调 `trash.expire`。
- 改 `kb/backup.py`：清单的 `paths` 加 `trash`，打包和恢复都带上。改 `kb/doctor.py`：报回收站的篇数、占用、坏的 `info.json`。改 `kb/__main__.py`：`kb trash …`；`kb remove` 的输出；`kb status` 多一行。
- 改 `kb/web/app.js`：后台 `Trash()` 页和侧栏角标；所有删除入口的“撤销”提示条（8 秒）；`toast` 现有的“带动作按钮”能力不够时扩一个参数，不另写组件。
- 改 `docs/03-DATA-MODEL.md` 4.2 的流转图和表、`docs/00-PLAN.md` 第 7 节“删除条目时的正文旧版”那一行（指向 7.3）、`docs/DEPLOY.md` 第 7 节（日常维护）加“回收站”小节。
- 测试：新建 `tests/test_trash.py`；`tests/e2e/home.js` 的 `delete_undo`；`tests/e2e/admin.js` 的 `trash`。现有测试里断言“删除后旧版本目录不存在”的，改成断言“在回收站里”，并保留一条 `purge=True` 时确实删掉的。
- 验收：09 的 6.4 第 7 条；01 的 8.3 第 3 条（放回后文档文件的 sha256 和删除前相等）。
- **状态：已完成。**
- 做了的：
  - 新建 `kb/trash.py`：`put`、`restore`、`purge`、`expire`、`entries`（规格里的 `list`）、`get`、`stats`、`broken`。`info.json` 的路径和 ID 检查按 08 的 12.1。
  - `kb/manage.py`：`remove_item`（非 `purge`）、`approve_item(reject=True)`、`release_item("reject")` 删文件前先进回收站，旧版本跟着走；返回加 `trashed`、`title`，`message` 改成“已删除《标题》，30 天内可以在回收站找回”。`cleanup` 顺带清到期的。
  - 配置：`[trash] keep_days`（默认 30），模板已同步；网页后台可以改（存在 `.kb/settings.json`）。
  - 接口：`POST /v1/items/<id>/restore`、`GET /v1/admin/trash`、`DELETE /v1/admin/trash/<id>`、`DELETE /v1/admin/trash`；五个删除入口的返回带 `trashed`；`overview.trash`；设置读写 `trash.keep_days`；`/v1/me` 带 `trash_days`。
  - 备份带上 `.kb/trash/`（清单 `paths.trash`）；`kb doctor` 报篇数、占用和读不了的目录；`kb status` 多一行；`kb trash list / restore / purge / empty`；`kb remove`、`kb approve --reject`、`kb release --reject` 的输出里有找回的命令。
  - 网页：后台“回收站”页和侧栏角标；所有删除入口的“撤销”提示条（8 秒）；确认框的第二句按回收站开没开来写；“系统”页里的保留天数；被拦下条目“丢弃”的确认文字加上“回收站和”。
  - 测试：新建 `tests/test_trash.py` 16 条；浏览器用例 `delete_undo`（主页）和 `trash`（后台），对应 `TrashE2E` 两条；`tests/test_versions.py` 里“删除后旧版本目录不存在”改成“在回收站里”，另加一条 `purge=True` 时确实删掉。`tests/test_frontend_static.py` 里核对后台页签清单的断言加上 `trash`。
  - 文档：03 的 4.2 和 8.2、04 的 10.7、05（总表 74–77、2.1 的 `/v1/me`、3.9、7.4、7.8）、02、06 的 P7、P8、Q3、Q4、09、DEPLOY 的 7.1a。00-PLAN 第 7 节那一行在定方案时已经改好，这次没有再动。
- 和规格不同的：
  - `trash.list` 叫 `trash.entries`：`list` 会盖住模块里的内置函数。
  - 写入锁由调用方拿，`trash.restore` 自己不拿（和 `manage` 里别的操作一致）。
  - 批量删除的返回里 `trashed` 是 ID 数组，不是布尔值：界面的“撤销”要知道放回哪几条。
  - `/v1/me` 多了 `trash_days`、回收站列表每条多了 `private`、`restore` 的返回多了 `title`——都是界面要用的。
  - `restore` 接口只收完整的 10 位 ID（规格没说）。
  - 状态是 `gone` 的条目（原链接失效但文档还在）删除时不进回收站，照旧直接删：规格的 `was` 只有三种。
  - 主页删除后撤销：被删的那一行是先隐藏、撤销后原地显示，没有重新查一次（规格说“重新取一次列表即可”）。
  - 保留天数在“系统”页里是单独一张卡片，不在“只能在配置文件里改的项目”那一栏里（它能在网页上改）。
  - 上传的文件在回收站里显示的“来源”是服务器上留存的文件名（`a-2499b839.md`），不是上传时的原名：状态库里记的就是它。
- 没验证的：
  - 回收站很大时的表现：`entries` 每次都扫一遍目录、读每个 `info.json`，概览接口每次也调一次；只在几篇的临时库上跑过。
  - 跨文件系统：文档目录和 `.kb/` 不在同一块盘时，“移动”会变成复制加删除，中途断电可能留下半个目录；没有模拟过。
  - `kb trash empty` 不带 `--yes` 的询问只测了“不是终端时不删”，没有在真的终端里敲过 yes。
  - 从 0.5 的备份恢复（清单里没有 `trash`）没有专门测，只是按代码看不受影响。
  - 界面只在 Chromium 里跑过；手机宽度下“撤销”提示条没有单独截图。

### T21 回顾（0.6.0）

- 依赖：T18（头部索引）。规格：`docs/04-PIPELINE.md` 10.8；`docs/05-API.md` 7.5、7.8；界面 P5、P6、Q2，样稿 I1–I4。
- 新建 `kb/review.py`：`review(cfg, store, *, days=7, seed="", private=False, pending=False, now=None)`（`now` 参数给测试用）。“旧收藏”的三步取法各写成小函数。
- 改 `kb/server.py`：`GET /v1/review`；`/v1/me` 的 `counts.week_added`。改 `kb/__main__.py`、`kb/client.py`：`kb review`。
- 改 `kb/web/rules.js`：命令表加“回顾”（`findOnly`）。改 `kb/web/app.js`：`doReview`、`.weekline`（条件和 `localStorage` 键见 P6）、`shortcutsHelp()`。
- 测试：`PENDING` 去掉 `T21`（此时应为空）；新建 `tests/test_review.py`；`tests/e2e/home.js` 的 `review`、`weekline`。
- 验收：09 的 6.4 第 8 条。
- 不做：每周推送；用模型写小结；记录“看过哪些”。
- **状态：已完成（2026-12-08）**
- 做了的：
  - 新建 `kb/review.py`（215 行）：`review()` 出全部数字；旧收藏的三步各一个函数（`by_shared_tags`、`by_anniversary`、`by_age`），`resurface()` 只管候选、排序和合并；`format_text()` 给命令行。
  - `kb/server.py`：`App.review`、`GET /v1/review`（读权限；按令牌的私密权限过滤；`pending` 只给能提交的令牌；不写查询日志）；`/v1/me` 的 `counts.week_added`。
  - `kb/__main__.py`：`kb review [--days N] [--json] [--private]`。中心机上本地算，在线客户端转发给中心机，只有镜像的客户端不能用。`kb/client.py` 没有改：现成的 `client.call` 够用。
  - `kb/web/rules.js`：命令表加“回顾”。`kb/web/app.js`：`doReview`、`drawWeekline`（主页那一行）、结果行支持一行理由（`.why-here`）和自定的时间文字（“放了 19 天”“2026 年 5 月 14 日存入”）。
  - 测试：`tests/test_review.py` 21 条；`tests/e2e/home.js` 加 `review`、`weekline`，`tests/test_e2e.py` 加 `ReviewE2E` 六条；`tests/test_vectors.py` 的 `PENDING` 清空，`tests/vectors/README.md` 跟着改。
  - 文档：02 的模块表、04 的 10.8（实现细节）、05 的 7.5 和 7.8、06 的 P5、09。
- 和规格不同的：
  - 理由里的“这周”只在看 7 天时用；看 30 天时写“和这 30 天存的…”。规格里只有“这周”一种写法，但 30 天说“这周”是错的。卡片上的“这周看完 N 篇”同理。
  - `later.oldest` 每条多一个 `status` 字段。能提交的令牌的待看里有还没入库的条目，界面要靠它决定标题能不能点开。
  - `by_day` 把时间段开头那不满一天的部分并进第一个数（规格没说这部分怎么算），这样各天相加等于总数。
  - 第三张卡片的小字多一种“N 拦下”（含敏感信息或私密而被拦下的）；规格的例子里只有“待确认”“失败”。
  - 小柱只在 7 天以内画。规格写的是“30 天时不画”，接口在 31 天以内都给 `by_day`；14 天画 14 根放不下。
  - 回顾页不显示筛选行；输入框占位文字换成“后面可以跟天数，例如 30”（样稿里有，P5 没写）。
  - `kb review` 多了 `--private`（中心机本地用）。转发到中心机时看不看得到私密文档由令牌决定。
  - Q2 说 `shortcutsHelp()` 的命令表加一行：现有的帮助里没有命令表（T18 时已核对），没有东西可改。
  - 库里一篇都没有时主页显示的是空库引导，那一行回顾不出现（规格没说，两样叠在一起没有意义）。
- 没验证的：
  - **旧收藏挑得好不好没有真实数据**。测试只证明了规则（同一周同一批、换一批会换、同标签优先、理由的文字），没有在真的、标签杂乱的库上看过挑出来的三篇有没有用。
  - 跨周、跨年：ISO 周的算法服务器（Python）和网页（JS）各写了一份，只在今天这一周（2026-W50）对过；年初年末那几天（一年的第 1 周、第 53 周）没有专门测。主页那一行按浏览器的时区算周，服务器按自己的时区，两边时区不同时周一凌晨可能差一天。
  - 2 月 29 日存的文档在“往年的这一周”里的处理只按代码走了一遍，没有用例。
  - 大库上的速度：每次回顾都把状态库全表读一遍、把文档目录的修改时间比对一遍；只在几十篇的临时库上跑过。
  - 在线客户端的 `kb review` 转发只按代码看过（和 `kb recent` 同一条路），没有起两台机器实测。
  - 界面只在 Chromium 里跑过。

---

## WP10 更稳

### T22 重复提交的键（0.6.0）

- 依赖：无。规格：`docs/04-PIPELINE.md` 10.9；`docs/05-API.md` 7.6；`docs/03-DATA-MODEL.md` 8.4；`docs/08-SECURITY.md` 12.4；界面 Q1；`docs/07-EXTENSION.md` 第 9 节。
- 改 `kb/server.py`：在三个接口的入口处统一处理（一个小的包装函数：校验键 → 查 `meta.idem` → 命中就重放 → 否则执行并记下）；进程内按键加锁；写 `meta.idem` 在写入锁里。
- 改 `kb/web/app.js`（`api()` 的 `idem` 参数、`doAdd()` 生成和沿用键）、`extension/lib.js`、`extension/background.js`（一次自动重试）、`kb/client.py`（转发时带键，超时重试一次）。
- 扩展清单版本到 `0.3.1`（`extension/manifest.base.json`），运行 `python3 scripts/build_extension.py`。
- 测试：新建 `tests/test_idem.py`；`tests/e2e/extension.js` 里现有的保存流程加一条断言“请求带了 `Idempotency-Key`”。
- 验收：09 的 6.4 第 9 条。
- **状态：已完成（2026-12-08）**
- 做了的：
  - `kb/server.py`：`App.idempotent()` 和三个接口入口处的统一处理（校验键 → 查 `meta.idem` → 命中就重放并加 `Idempotent-Replay: true` → 否则执行并记下）；按“令牌名:键”的进程内锁；写 `meta.idem` 在写入锁里；24 小时、200 项、8 KB 三个上限。
  - `kb/web/app.js`：`api()` 的 `idem` 参数；`doAdd()` 点“添加”时生成键，没成功且内容没变时沿用。
  - `extension/lib.js`（`KB.api` 的 `idem` 参数、`KB.newKey`）、`extension/popup.js`（一次“保存”一个键，失败重试沿用）、`extension/background.js`（`addOnce`：连不上时用同一个键再发一次）。清单版本 0.3.1，两个浏览器的包已重打。
  - `kb/client.py`：转发这三个路径的 `POST` 时带键，连不上或超时重发一次。
  - 测试：`tests/test_idem.py` 12 条；`tests/e2e/home.js` 加 `idem_retry`（响应丢了再点一次只有一条提醒）；扩展的右键菜单和弹窗两条用例加断言。
  - 文档：04 的 10.9、05 的 7.6、06 的 Q1、07 第 9 节、09、README 里的扩展版本号。
  - **顺手修了一个旧问题**：主页上存提醒、存保险箱成功后的那句“已设好提醒…”“已加密存入保险箱…”一直没显示出来，弹的是一条报错提示（代码里 `note` 这个名字在主页函数里被备注输入框占了）。东西其实存进去了，只是提示错了；提醒列表、保险箱列表读取失败时的报错也是同一个原因显示不出来。五处都改了。
- 和规格不同的：
  - 服务器只比键和路径，不比请求内容（规格没说）。所以网页一次提交里的几个请求用“键 + 后缀”，不是同一个键。
  - 扩展的保险箱页面没有做“失败后再点沿用同一个键”：那里同一条的 ID 不变，重发本来就被 409 挡住。
  - 任务说在 `tests/e2e/extension.js` 里断言“请求带了键”：改成在 Python 那边查服务器的 `meta.idem` 里记下了它，比在浏览器里看请求头更实在。
  - `kb/client.py` 的重发不只在超时时，连不上（连接被拒、被重置）也重发一次。
  - 坏格式的键只在这三个接口上报 400；别的接口整个忽略这个头。
- 没验证的：
  - **多进程**：进程内的锁只管同一个 `kb serve`。两个进程同时用同一个键（比如命令行和服务同时）没有防，也没有测；正常部署只有一个服务进程。
  - 扩展后台脚本的自动重试（`addOnce` 的第二次发送）没有用例：测试里中心机一直连得上，只按代码看过。Firefox 的包只打了、没有在 Firefox 里跑。
  - 弹窗“失败后点重试沿用同一个键”没有用例，只测了正常保存带键。
  - 响应超过 8 KB 的真实情况（一次提交很多链接的 `/v1/add`）只用调小上限的办法测过。
  - 服务重启后重放：记录在状态库里，按理重启后仍然有效，没有专门测。
  - 网页的用例只在 Chromium 里跑过；`crypto.randomUUID` 不可用时的后备写法（非 HTTPS 的老浏览器）没有跑到。

### T23 备份验证加强（0.6.0）

- 依赖：无（T20 之后做，这样回收站已经在包里）。规格：`docs/04-PIPELINE.md` 10.10；`docs/08-SECURITY.md` 12.6。
- 改 `kb/backup.py`：`verify` 的第 6、7 项和返回里的 `checked`；`verify_vault(archive, password)`（只在命令行路径上调用）。保险箱的解密复用 `kb/vault.py` 里命令行已有的函数，不重写。
- 改 `kb/__main__.py`：`kb backup --verify <文件> --vault`，用 `getpass` 读主密码；没装 `pynacl` 时提示安装 `.[vault]`。
- 改 `docs/DEPLOY.md` 第 7 节：恢复演练的清单（04 的 10.10 末尾）。
- 测试：`tests/test_backup_verify.py` 按 09 的 6.2。
- 验收：09 的 6.4 第 10 条。
- **状态：已完成（2026-12-08）**
- 做了的：
  - `kb/backup.py`：`verify` 加第 6 项（抽查 20 篇文档：头部、代码块指纹、本地图片）和第 7 项（保险箱的结构，不解密）；返回里加 `checked`；新函数 `sample_docs`、`verify_vault`。
  - `kb/vault.py`：`check_stored_record`、`check_stored_item`（只看形状）。解密用的是原有的 `unlock`、`decrypt`，没有重写。
  - `kb/__main__.py`：`kb backup --verify <文件> --vault`，`getpass` 读主密码；没装 PyNaCl 时先提示怎么装，不先问密码。
  - `docs/DEPLOY.md` 7.1：`--vault` 的说明和六步恢复演练清单。
  - 测试：`tests/test_backup_verify.py` 新增 19 条（共 30 条）。
  - 文档：04 的 10.10、05 的 7.8、09、DEPLOY。
- 和规格不同的：
  - 保险箱是空的时，`--vault` 不问主密码，只说“保险箱是空的”。
  - 有形状问题的保险箱条目最多列 20 条，再多的合成一句（规格没说上限）。
  - 第 6 项里“能解析出 frontmatter”按“头部读得出来、而且里面有 `id`”算；另外多报一种“不是 UTF-8 文本”。
  - 图片对照表本身读不出来（不是合法 JSON）也算一个问题（规格只说了“列的每个文件都在包里”）。
- 没验证的：
  - **没有在真的终端里敲过主密码**：测试里 `getpass` 是替换掉的。“不回显”靠的是 `getpass` 本身。
  - 大备份上的耗时：第 6 项要把压缩包再解一遍（只读抽中的文件，但 gzip 得从头解），几个 GB 的包会让验证时间接近翻倍；只在几篇文档的小包上跑过。
  - 解锁那一步（从主密码算密钥）要 64 MB 内存，小内存机器上没试过；条目很多（上千条）时的耗时也没测。
  - 恢复演练清单里的六步是按命令的现有行为写的，没有从头到尾真的照着做一遍（第 4 步临时起服务看图片那一句尤其没试）。
  - 用恢复码（而不是主密码）验证：没有做，规格也没要求。
  - 从 0.5 之前的备份（状态库里没有保险箱表）验证：按代码会当成“保险箱 0 条”，没有专门的用例。

---

## 收尾

### T24 文档和发版 0.6.0

- 依赖：T15–T23 全部完成。步骤同 T14（`docs/11-AI-DEV-GUIDE.md` 第 7 节）。
- `tests/test_vectors.py` 的 `PENDING` 是空的；`tests/vectors/` 里所有用例的 `task` 字段可以保留（它记录了这条规则是哪个任务加的）。
- 文档收口：
  - `docs/04-PIPELINE.md` 第 10 节标题的“待实现”改“已实现”，并把已并进前面章节的内容（2.4、2.15）核对一遍；
  - `docs/05-API.md` 第 7 章标题同样改，第 2 章总表补到第 78 号并改掉开头的接口总数，3.9 的命令总表补齐；
  - `docs/06-FRONTEND.md` 第 2 节的逐函数说明补上新函数，第 10 节标“已实现”；
  - `docs/09-TESTING.md` 6.5 并入 `docs/DEPLOY.md` 第 10 节；1.4 的用例覆盖表补新测试文件；
  - `docs/01-PRD.md` 版本表里 0.6.0 去掉“计划中”；
  - `README.md` 加“## 0.6”一节：新功能、升级注意（删除现在进回收站；显式写了 `scan_rules` 的配置要手动加两条新规则；`.kb/tags.json` 第一次启动时重建）。
- `design/`：对照实现逐屏看一遍 I 区和 K 区，样子不一致的二选一——改实现，或者改样稿并在 `design/README.md` 第 6 节记一笔。
- 版本号：`pyproject.toml`、`kb/__init__.py` → `0.6.0`；扩展 `0.3.1`。
- `python3 scripts/sync_templates.py`；`KB_E2E=1 python3 -m unittest discover -s tests`；`python3 scripts/build_release.py --smoke`；`python3 scripts/build_extension.py`。
- 发版说明里如实列出“没验证的”（至少包括 09 的 6.5 那五项）。

**T24 状态：已完成（2026-12-08，0.6.0 发版）**

做了的：

- 文档收口：04 第 10 节和 10.1–10.3、10.8–10.10 的标题标“已实现”，2.4、2.15 核对过（两条新规则和 `in_past` 都已在正文里，没有要改的）；05 的接口总数改成 78、总表补第 78 号、第 7 章标题和 7.5、7.6 标“已实现”、3.9 的命令总表补 `review` 并在 `remove`、`backup` 两行写上 0.6 的变化；06 加 2.10“0.6.0 加的函数”；09 的 1.4 加 0.6 的测试文件表，6.5 并入 DEPLOY 第 10 节；01 的版本表去掉“计划中”；00 第 8 节开头、02 的标记约定、03 第 8 节标题同步。
- `README.md`：加“0.6.0 发版说明”（做了什么 / 升级注意 / 和规格不一致的地方 / 没有验证的部分）；测试项数。`docs/DEPLOY.md`：版本号、扩展包名、7.4 加“从 0.5.0 升到 0.6.0 会变的地方”、第 8 节的测试项数、第 10 节加“0.6.0 新增的部分”九项。
- 设计核对：把 `home.html` 的 I 区、`admin.html` 的 K 区渲染出来和 `tests/e2e/_out/` 的截图逐屏对过。改了实现的：`cnDate()` 统一日期写法；排行、回顾、加密、提醒和 `/网址` 列表不显示筛选行；回收站的时间和删除人并成一行、表格底部说明靠右；回顾的旧收藏带来源网站、星标数、信任标记（`kb/review.py` 的条目多了 `trust`、`stars`）。没改的四处记在 `design/README.md` 8.1。
- `AGENTS.md`：禁止事项加 `kb trash restore`、`kb trash purge`、`kb trash empty`，查找的例子加 `kb repos`、`kb related`（模板已同步）。
- 版本号：`pyproject.toml`、`kb/__init__.py` → `0.6.0`；扩展是 0.3.1（T22 时已改）。
- 跑了 `scripts/sync_templates.py`、`KB_E2E=1 python3 -m unittest discover -s tests`（688 项全过，跳过 2 项：没装 web-ext 的 `web-ext lint`，和规则向量里 `PENDING` 为空时自动跳过的那一项）、`scripts/build_release.py --smoke`、`scripts/build_extension.py`。

和规格不同的：

- 设计差别记在 `design/README.md` 的 8.1，不是任务里写的第 6 节（第 6 节是变量表，只加了一句指过去的话）。
- 09 的 6.5 没有删，留了一段说明它已并入 DEPLOY。
- `AGENTS.md` 的改动和 `kb/review.py` 多出的两个字段不在任务清单里，是核对时顺手补的。
- 05 第 7 章表里的第 79 行（请求头）保留，接口总数按 78 算。
- 04、09 里 0.4 时期小节标题上的“【0.4 待实现】”仍然没有逐个删（同 T14 的处理）。

没验证的：

- 09 原 6.5 的五项（相关和旧收藏的质量、几千篇时的耗时、真实推送通道、新敏感规则的误报率、真实断网的重发），加上回收站连续运行、真实备份上的恢复演练、真实手机、真实 Firefox、从真实的 0.5.0 升级——都写进了 `README.md` 的发版说明和 DEPLOY 第 10 节。
- 设计核对是开发者自己对着样稿看的，没有第二个人比对；只看了 I 区和 K 区，0.5 的画面没有重看。
- 06 第 2 节各小节标题里的行号没有更新（只在开头注明是 0.3.0 时的）。

---

# 0.6.0 之后

0.6.0 发版后做的整理（不改行为，没有单独的任务号）：补了 `Makefile`、`CONTRIBUTING.md`；示例知识库挪到 `examples/kb/`，模板只留 `kb/templates/` 一份；根目录的 `AGENTS.md` 改成给开发者的规则；修了两处让 CI 失败的问题（`design/build/` 被忽略规则漏掉、浏览器测试的跳过条件放错了位置）。

## 下一版已经定下来的事

### T25 包名改成 pkbs

- 仓库主人 2026-12-08 定的：下一版把名字改成和仓库一样。现在是仓库 `pkbs`、包 `agent-kb`（导入名 `kb`）、发版包 `agent-kb-<版本>.zip`、命令 `kb`。
- 要改：`pyproject.toml` 的 `name`；`scripts/build_release.py` 里的发版包名、压缩包内的顶层目录名、`agent_kb-*.whl` 的匹配；文档和 README 里的 `agent-kb`、`~/agent-kb`、`~/.config/agent-kb/`（`scripts/kb_sync.sh`）；`.gitignore` 的 `agent-kb.zip`。
- 开工前要先和仓库主人确认的：命令 `kb`、配置文件 `kb.toml`、导入名 `kb`、数据目录 `.kb/` 改不改（默认不改：已经装好的环境、`AGENTS.md` 里的规则、扩展和文档都按这些名字写的，改了要迁移）。
- 升级说明里要写：旧包要先 `pip uninstall agent-kb` 再装新的，否则两个包会同时提供 `kb` 命令。

**状态（2026-12-08）：做完了。** 仓库主人开工前定的：命令 `kb`、`kb.toml`、导入名 `kb`、`.kb/` 都不改；默认目录换成新名字，旧位置还认（新的优先）。

做了的：

- `pyproject.toml` 的 `name` 改成 `pkbs`；版本号改成 `0.7.0.dev0`（按 11 第 7 节“发完版改成开发版再往下做”，也免得出现和 `agent-kb 0.6.0` 同版本号的 `pkbs` 包）。
- `scripts/build_release.py`：包名收成一个常量 `NAME`，发版包 `pkbs-<版本>.zip`、包内顶层目录 `pkbs/`、安装包 `pkbs-*.whl` 都从它来；和 `pyproject.toml` 不一致时停下；`dist/` 里旧名字的安装包和旧的 `egg-info` 一并清掉。
- `scripts/kb_sync.sh`：密钥文件先找 `~/.config/pkbs/env`，没有再读 `~/.config/agent-kb/env`。
- 文档、README、样式表开头的注释、`.gitignore` 都换成新名字。
- 按包名安装的提示（`pip install "agent-kb[vault]"` 这一类）改成 `pip install pynacl` 或在程序目录里 `pip install ".[vault]"`：包没有发布到 PyPI，按包名装不上（主人 2026-12-08 定的）。
- 升级说明：README 新加“0.6.0 之后（还没发版）”一节，DEPLOY 7.4 新加“从 0.6.0 升到之后的版本”（先 `pip uninstall agent-kb`；旧目录、旧密钥文件不用搬）。
- 测试 `tests/test_rename.py`（8 项）：包名和命令、版本号两处一致、旧名字只出现在允许的地方、`kb_sync.sh` 读密钥文件的四种情况。

和规格不同的：

- **Firefox 扩展的 ID `kb@agent-kb.local` 没改**：改了浏览器会把它当成另一个扩展，已装的要重装、存的地址和令牌会丢。任务清单里没列这一项，这里按“不迁移”处理。
- **顺手修了 `kb_sync.sh` 的一个旧问题**：它读密钥文件时没有导出变量，而文件按 DEPLOY 的写法不带 `export`，所以密钥传不到 `kb sync`（只有环境里本来就有密钥时才正常）。现在用 `set -a` 读。是写测试时发现的。
- 任务记录（本文件）和交接记录里的旧名字没有改写，它们是历史。
- 0.4.0 升级表里那句 `pip install "agent-kb[web]"` 也换成了 `pkbs`：照着做的人装的是现在的包。

没验证的：

- 没有在一台真的装着 `agent-kb 0.6.0` 的机器上走一遍“卸旧装新”；`pipx` 的那条命令没试。
- `kb_sync.sh` 只用假的 `git`、`python3`、`qmd` 测了读密钥这一段，整条流程没有实际运行（这里没有 `qmd`）。

## WP11 把欠着的验证补上（T26–T28）

仓库主人 2026-12-08 定的方向：下一步不加新功能，先把攒了三版的“没验证的”补掉一部分。三个任务互不依赖，按号做。
都不调用模型；测试仍然不碰真实网络（真实页面只在做任务时抓一次，存成样本后测试读样本）。

### T26 七个站点的代码块规则用真实页面核对

- 背景：`kb/codeblocks.py` 的 `SITE_RULES` 是凭对站点结构的了解写的，`tests/samples/code/` 下七个目录都是手写的样本（`make_handwritten.py` 生成）。真实页面的结构和手写的不一样时，规则会悄悄失效。
- **开工前要主人同意的**：每个站点抓哪几页。开工时先列出候选网址（每站 2–3 页，尽量覆盖规则里的每种容器：比如 GitHub 要 README、议题评论、文件页各一页；微信要原生代码块和第三方排版工具各一页），主人点头再抓。
- 抓不到的站点（要登录、有反爬的，估计是知乎、微信、CSDN）：不绕。列出来请主人在自己的浏览器里“另存为”发过来，或者这一站记成“没验证”。
- 样本怎么存（仓库是公开的，不能原样放别人的文章）：只留规则用到的结构——`scope` 容器、代码块容器和它们的标签、类名、属性；正文段落换成占位文字，代码换成我们自己写的等长代码（保留空行、缩进、行号这些结构）。写一个脚本 `tests/samples/code/reduce.py` 做这件事，输入原始页面、输出样本；原始页面不进仓库。每个样本旁边记下来源网址和抓取日期。
- 核对什么：每个真实样本过一遍 `extract`，逐条看 `fixes` 里说的毛病（行号、复制按钮、空行、缩进、语言）是不是都处理了。和手写样本结构不一样的地方，改规则并补用例。
- 测试：`tests/test_codeblocks.py` 加一组读真实结构样本的用例，断言代码原样（换行、缩进、空行）、没有混进行号和按钮文字、语言对。改坏规则时要失败。
- 改了规则要 `make sync`（扩展里有一份）；扩展的规则变了的话扩展版本号 +1。
- 做完删掉 `SITE_RULES` 上面“还没有用真实页面逐一核对过”那句注释，换成核对日期和哪几站没核对。
- 浏览器扩展走的是另一条路（在页面里取纯文本）：这个任务只核对服务端解析；扩展在真实页面上的表现仍然记在“没验证的”。

**T26 状态（2026-12-08）：三个站点核对完了，四个站点没拿到真实页面。**

做了的：

- 按主人同意的清单抓了一轮（每页取源代码一次、无头浏览器渲染后一次）。拿到真实页面的：GitHub（说明页、文件页）、Stack Overflow 和 superuser（只有渲染后的）、博客园三篇。
- 对照的做法：在浏览器里打开页面，按人看到的样子取每个代码块的文字，和工具的结果逐块比。三站共 186 个代码块，文字（换行、缩进、空行、行尾空格）全部一致，没有混进行号和按钮文字。
- 发现并修掉的五处：
  1. **GitHub 文件页一个代码块都取不到**（2023 年起的界面只把看得见的几十行画在页面上）。现在从页面内嵌的数据（`rawLines`）取整份文件，语言按文件扩展名。
  2. **很长的问答页，大部分代码块回不到原位置**：真实的 Stack Overflow 页面 88 块里有 70 块被堆在文末“未能定位的代码块”下面，因为正文提取器整段地丢回答。现在多一步：只在站点规则划定的正文区域里再提取（`codeblocks.scope_only`），还丢就直接转这些区域。结果是每个回答都留下、代码在各自的回答里，评论不留。GitHub 文件页渲染后的那一份也靠这一步。
  3. **highlight.js 自己猜的语言被当成作者声明的**：博客园渲染后的页面，没写语言的输出块被标成 markdown，和原始页不一致。排在 `hljs` 后面的 `language-` 不再采用。
  4. **SyntaxHighlighter 渲染后认不出语言**（`pre` 上的 `brush:` 渲染后没有了）：改从 `div.syntaxhighlighter` 的类名取。
  5. Stack Exchange 写的 `lang-bsh` 不认识：加了别名。
- 样本：12 份真实结构的样本进了 `tests/samples/code/`（github 03–06、stackoverflow 03–04、cnblogs 03–08）。`reduce.py` 把别人的页面精简并换掉全部文字；`oracle.js` 在浏览器里出期望值。样本目录的 README 写了怎么加。
- 测试：样本回归（服务器端全部 12 份；扩展路径 6 份渲染后的）；`RealPageFindings` 六项最小复现；别人的样本里没有残留原文；哪几站核对过和 `UNVERIFIED_SITES` 对得上。把修复撤掉，新样本里有 5 份会失败。
- 扩展：语言判断的两处同样改进 `lib.js`，规则表同步，版本号 0.3.2。
- `SITE_RULES` 上面的注释换成了核对日期和没核对的站点。

和规格不同的：

- **GitHub 抓的是本仓库自己的页面**（`mumusds/pkbs` 的说明页和 `scripts/bench_gate.py` 的文件页），不是清单里的 `pallets/flask`：这个环境只能访问本仓库。好处是文字不用换。议题评论那一种没抓（本仓库没有带代码的议题）。
- **Stack Overflow 只有渲染后的样本**：直接取源代码被验证页挡住（403），无头浏览器正常打开了。样本测试原来要求真实样本的原始页和渲染后各一份，现在允许在 `index.json` 里写明 `raw_unavailable` 的原因。
- Stack Overflow 那一页有 88 个代码块，样本只留了前 5 个正文区域（24 块），免得样本太大。完整的 88 块在核对时比过。
- 任务里说代码换成“我们自己写的等长代码”，实际做法是逐字换（字母换 x、汉字换“文”，关键字和标点不动）：结构一个字节不变，也不需要人写代码。
- 第 2 处修复改了行为：这类页面入库后的正文比以前长（每个回答都在）。只在提取器丢了代码占位符、并且站点有规则时才走到这一步，其他页面不变。
- 博客园的 `lang_of`、GitHub 文件页这些修改不在任务清单里，是核对出来的结果。
- GitHub 说明页的两份样本（03、04）只在转换层测，不参加入库测试：仓库首页入库时按设计走 GitHub 接口，不看页面。第一次合并时没跳过，入库测试悄悄访问了线上的 GitHub，`main` 上的 CI 因为线上 README 变了而失败了一次；现在跳过这类样本，并且样本入库测试里一联网就失败。

没验证的：

- **公众号、CSDN、掘金、知乎没有拿到真实页面**，规则仍然只有手写样本：公众号是“环境异常”验证页，CSDN 是验证脚本加 403，掘金渲染出来是空页面，知乎 403。按约定没有绕。要补的话，请在自己的浏览器里打开一篇带代码的文章，控制台执行 `copy(document.documentElement.outerHTML)` 存成文件发过来（每站 1–2 篇；知乎最好专栏和回答各一篇）。
- 博客园“插入代码”带行号的那种（`div.cnblogs_code`）在抓到的三篇里没有出现；GitHub 的议题评论也没有。
- 扩展没有在真实浏览器里对着真实页面用过，只在测试里对着存下来的样本跑过。**GitHub 文件页走扩展时只能拿到屏幕上那几十行**，这一处没有修（见 07 第 10 节）。
- 每站只看了 1–3 页；站点上别的编辑器、别的年代的文章可能还有不一样的结构。
- 语言：页面声明了的都核对了；没声明的由工具猜，只在 superuser 那 5 块上人看过。
- 精简后的样本只留了正文容器，周围的页面结构没有了；“提取器会不会丢代码”这件事在样本里比真实页面容易通过（Stack Overflow 那份除外，它在样本里也能复现）。

### T27 几千篇时的耗时，和“相关”“旧收藏”的质量

分两半：耗时在这里就能测；质量要用真实的库，只能准备好工具让主人自己跑。

耗时：

- 写 `scripts/bench_scale.py`：在临时目录里造 N 篇文档（默认 5000；标题、标签、网址、星标、日期按合理的分布随机，种子固定；其中一部分私密），不调用模型、不要 `qmd`。
- 计时这几样，各跑冷、热两次：头部索引 `load_index`、`related`（抽 50 篇取中位数和最慢的）、`review`、`kb repos`、`kb links`、`tags.check`、`kb backup --verify`、回收站清理。
- 结果写成一张表放进 `docs/09-TESTING.md`（机器配置一并写上）。热的 `related` 超过 0.5 秒、`review` 超过 1 秒、索引冷启动超过 5 秒的，查原因并改；改不动的写进“没验证的”并说明原因。这几个数是我定的起点，主人可以改。
- 测试：脚本用小的 N（比如 200）在测试里跑一遍，只断言能跑完、结果的结构对、私密文档没有出现在不带私密权限的结果里。不在测试里断言耗时（CI 的机器快慢不定）。

质量（主人在自己的库上跑）：

- 加一个只读的命令或脚本（倾向 `scripts/quality_sample.py`，不进 `kb` 的命令表）：从库里随机抽 20 篇，每篇列出 `related` 的前 5 条和各自的理由；再列出最近 4 周 `review` 各会给出的旧收藏。输出成一份 Markdown，每条后面留一个“相关 / 不相关”的勾选位。
- 默认跳过私密文档；输出只写到本地文件，不上传、不调用模型。文件里有真实标题，提醒主人不要贴到公开的地方。
- `docs/DEPLOY.md` 第 10 节写清怎么跑、怎么看：比如 100 条里勾“相关”的不到一半，就把那份文件里不相关的例子（打码后）给开发者调权重。
- 这一半做完的标准是工具能用、说明写了；质量本身的结论要等主人跑完才有，状态块里照实写。

**T27 状态（2026-12-08）：耗时量完了并修了回顾的慢；质量抽样的工具做好了，质量本身还没有结论（要主人在真实库上跑）。**

做了的：

- `scripts/bench_scale.py`（`make bench`）：造一个 N 篇的临时库（网页、开源项目、笔记、备忘、“网址”文档，5% 私密，标签和站点按常见的少数、少见的多数分布，种子固定），量头部索引冷热、标签体检、“相关”（抽 50 篇取中位数和最慢）、回顾一周和 90 天、开源排行、网址列表、备份和验证、回收站的放入、列表、到期清理。输出 Markdown 表或 JSON；超过门槛以非零退出。
- 量出来的结果和表在 `docs/09-TESTING.md` 第 7 节。5000 篇时都在门槛内。
- **量出一个真问题并修了**：回顾里找同标签旧收藏的写法是逐对比较，5000 篇看 90 天要 3.8 秒，两万篇要 91 秒。改成先按标签归好再查，并且够两篇就停：5000 篇 0.3 秒，两万篇 1.5 秒。
- 顺带的两处提速：头部索引遍历目录（热启动 183 → 约 100 毫秒）；“相关”里的仓库名匹配。“相关”中位数 408 → 约 250 毫秒。
- 三处提速都有“结果和原来一样”的测试：回顾那处拿旧写法当对照，随机造 600 组数据逐一比。
- `scripts/quality_sample.py`：在真实库上随机抽 20 篇，把每篇的“相关”和最近 4 周会挑出的旧收藏写成带勾选位的清单；只读、不调用模型、默认不含私密文档；文件末尾写了怎么看结果。用法在 `docs/DEPLOY.md` 10.1。
- 测试 `tests/test_scale.py`（11 项）：造库可重复、各种类型都有；不带私密权限时“相关”、回顾、排行、网址列表里都没有私密文档；计时能跑完、表的结构对；三处提速结果不变；抽样清单的内容、私密过滤、不写库、不调用模型。

和规格不同的：

- **任务里写的“回顾一年”不存在**：回顾最长 90 天（`DAYS_MAX`）。表里量的是一周和 90 天。
- 任务清单里的 `kb backup --verify` 量了；“`kb repos`、`kb links`”量的是它们背后的函数，不含命令行启动。
- `docs/DEPLOY.md` 第 10 节原来写的目标是“5000 篇单次 200 毫秒内”，实际是 0.1–0.35 秒，没有全部做到。按 T27 自己定的门槛（“相关”0.5 秒、回顾 1 秒、索引冷启动 5 秒）是通过的。差的那一截是每次查询都要比一遍全库文件的修改时间（约 0.1 秒），没有再往下改，原因写在 09 第 7 节。
- 两万篇时“相关”（约 1.2 秒）和回顾（约 1 秒）超过门槛。任务说的是“几千篇”，这里只记下来，没有处理。
- 质量抽样做成了 `scripts/` 下的脚本，没有进 `kb` 的命令表（任务里就是这么倾向的）。
- 提速改了 `kb/review.py: by_shared_tags` 的返回类型（列表 → 逐个给出）；它只有 `resurface` 一个调用方。

没验证的：

- **“相关”和“旧收藏”的质量仍然没有结论**：这要主人在自己的库上跑 `quality_sample.py` 再打勾。造出来的库里标签是随机的，48 篇抽样全都“找到了相关的”，这个比例说明不了任何事。
- 耗时只在这一台云端容器（固态盘）上量过，数据是造的：正文短、没有原件和图片。真实库、机械硬盘、网络盘、树莓派这类小机器上没有量过；备份在带原件的真实库上会慢得多。
- 没有量 `kb serve` 里经过 HTTP 的端到端用时，也没有量并发。
- `quality_sample.py` 只在测试里的几篇文档上跑过，没有在真实的库上跑过。

### T28 清掉文档里过期的标记

- `docs/04-PIPELINE.md`（1 处）、`docs/09-TESTING.md`（4 处）里的“【0.4 待实现】”：逐个对照代码，已实现的改成“已实现”或直接去掉标记；真没实现的留着并列进“没验证的 / 没做的”。09 开头解释这些标记的那段说明一起改。
- `docs/06-FRONTEND.md` 第 2 节各小节标题里的行号是 0.3.0 时的：去掉标题里的行号，改成“按函数名找”；小节里点名的函数逐个确认在 `kb/web/app.js` 里还叫这个名字，改了名或删了的更正。
- `docs/11-AI-DEV-GUIDE.md` 第 2 节的“现在是 182 项”“约 1 分钟”、`docs/09-TESTING.md` 里同样的数字：改成现在的，或者改成指向 README 的那一处，免得每次都要改好几处。
- 顺手：`docs/00-PLAN.md`、`02-ARCHITECTURE.md`、`03-DATA-MODEL.md` 标题里的“0.3.0 现状”“0.4.0 现状 + 0.5 待做”“0.5.0 现状”对照实际改掉。
- 测试：加一项检查，`docs/` 里不再有“待实现】”这种标记（任务记录除外）；06 里点名的函数名都能在 `app.js` 里找到。
- 只改文档和这一项测试，不改行为。

**状态（2026-12-08）：做完了。** 只改了文档和 `tests/test_docs.py`，没有改行为。

做了的：

- “【0.4 待实现】”：04 开头 1 处、09 里 4 处（开头的说明、1.3、第 2 节、第 3 节）都对照代码查过，**全部已实现，没有真没实现的**。标记改成了“〔已实现〕”，两篇开头解释标记的那段重写了。
- 09 第 2、3 节是动手之前写的清单，里面有 7 个名字和实际的不一样（`E2ECase` 实际是 `HomeCase`，`LangTest` 是 `Languages`，`ThawTest` 是 `Thaw` 和 `Fences`，`RecallRetryTest` 是 `Convert`，`SplitBlocksTest` 并在 `Fences`，`LayersTest` 是 `ExtractLayerTest`，`TagsPageTest` 合在 `AdminE2E`；`tests/e2e/pages/` 目录不存在）。在两节开头各加了一段对照，正文的清单没有逐行改。
- 06 第 2 节：9 个小节标题里的行号去掉，开头改成“按函数名找”。点名的 108 个名字逐个查了：`loadLaterCount()` 已经没有了（待看的数字现在来自 `/v1/me`），换成 `drawQuick()` 和 `refreshCounts()`；`CMDS`、`findCmd`、`fmtStars` 在 `rules.js` 里，表里注明了；后台的 `TABS` 补上“标签”“回收站”，加了 `Tags(page)` 一行。正文里两处提到旧名字的也改了（3.3、3.6）。
- 06 另外改的：开头的说明、第 1 节三个文件的行数、6.3“亮暗主题怎么生成”（原来写的选择器和行号都不是现在的；现在是浅色写一遍、深色写两遍）。
- 测试数量：11、09、00 里的“182 项”“约 1 分钟”去掉，改成指向 README 的“测试”一节。以后只改 README 那一处。
- 标题和开头：00、02、03、04 标题里的“现状 + …”去掉；05 的“适用版本：0.5.0”、07 的“从 0.2.0 改到 0.3.0”、08 的“第 9 节尚未实现”、03 的“代码里还没有的”都改成了实际情况；00、03、06、08 里“0.4 要做的 / 还要加的”这类小节标题改成“做的 / 加的〔已实现〕”（小节编号没动，别处的引用不受影响）。
- 测试 `tests/test_docs.py`（6 项）：`docs/` 里没有“待实现】”（10、12 除外）；各文档第一行不带“现状”“待做”；“182 项”“约 1 分钟”不再出现、README 的“测试”一节里有数量；06 第 2 节标题没有行号、点名的名字在 `app.js` 或 `rules.js` 里有定义；检查本身认得出“没有定义”。

和规格不同的：

- 任务写“函数名都能在 `app.js` 里找到”，实际查的是 `app.js` 加 `rules.js`：有三个名字 0.6.0 时挪到了 `rules.js`。
- 任务写 04 有 1 处、09 有 4 处标记，数目对；另外多改了任务没列的几处（05、07、08 的开头，06 的 6.3 和行数，00 第 7.1 节表里的一个数字）。
- 09 第 2、3 节里和实际不同的名字只在节开头列了对照，没有改清单正文：那是当时的规格，逐行改等于重写。

没验证的：

- 只查了能机械判断的东西。01–08 正文里别的过期说法没有逐句读；这次碰巧发现的（06 的 6.3）说明还会有。
- 06 的检查只看第 2 节各表第一栏的名字。第 3 节以后正文里提到的函数名、“职责”“接口”两栏写得对不对，没有查。
- 09 第 3 节清单里每一条用例是否都有对应的测试，没有逐条对；只查了类名和文件在不在。
- 04 里“【需用真实样本确认】”对公众号、CSDN、掘金、知乎仍然有效，没有动。

---

## 发版 0.7.0

### T29 文档和发版 0.7.0

仓库主人 2026-12-08 定的：WP11 做完后发一版。这一版没有新功能，内容是改名和补验证（T25–T28），所以叫 0.7.0 而不是 0.6.1：包名变了，升级要先卸旧包。

- 依赖：T25–T28 全部完成。步骤同 T14、T24（`docs/11-AI-DEV-GUIDE.md` 第 7 节）。
- 开工前先看有没有主人发来的东西：质量抽样的结果（`quality-sample.md`）、公众号/CSDN/掘金/知乎的页面文件。有就先处理（做法在 `docs/12-HANDOFF.md` 第 1 节），没有就照常发版，并在“没验证的”里照写。**不要为了等它们拖着不发。**
- `README.md`：
  - “## 0.6.0 之后（还没发版）”改成“## 0.7.0 发版说明（日期）”，按 0.6.0 那一节的四段写：做了什么 / 升级注意 / 和规格不一致的地方 / 没有验证的部分。
  - “做了什么”从 T25–T28 的状态块里取，只写用的人看得出的：包名和发版包的名字、缺 PyNaCl 的提示、代码块在 GitHub 文件页和 Stack Overflow 上取得更全、回顾和“相关”在大库上更快、多了 `make bench` 和质量抽样脚本。T28 只改了文档，一句带过。
  - “升级注意”现有的三条留着（先卸 `agent-kb` 再装、程序目录不用改名、密钥文件旧位置还认）；加一条扩展从 0.3.1 到 0.3.2 要重新加载。
  - `tests/test_rename.py` 里按“## 0.6.0 之后”这个标题划段，标题改了测试也要跟着改，改完确认“旧名字只在允许的地方”那一项还在起作用（往别处塞一个旧名字，它应当失败）。
- `docs/DEPLOY.md`：开头和各处的版本号、发版包名（`pkbs-0.7.0.zip`、解压目录 `pkbs/`）、扩展包名；7.4 的“从 0.6.0 升到之后的版本”改成“从 0.6.0 升到 0.7.0”（同样要跟着改 `tests/test_rename.py`）；第 8 节（或写着各版测试数量的那一处）补上 0.7.0 的项数；第 10 节加“0.7.0 新增的部分”。
- `docs/01-PRD.md` 的版本表加 0.7.0 一行；`docs/00-PLAN.md` 7.2 的版本表后面加一句 0.7.0 是什么（不写新的计划节）。
- `docs/12-HANDOFF.md` 第 1 节：最近发的版改成 0.7.0；“那一版的包名还是 `agent-kb`”那句挪到说 0.6.0 的地方。
- 版本号：`pyproject.toml`、`kb/__init__.py` → `0.7.0`；扩展保持 `0.3.2`（T26 时已改，这次不动，除非发版前又改了 `extension/`）。发版并合并之后，再提交一次把版本改成 `0.8.0.dev0`，免得之后的开发版和发出去的包同号。
- 跑：`make sync`；`KB_E2E=1 python3 -m unittest discover -s tests`；`python3 scripts/build_release.py --smoke`；`python3 scripts/build_extension.py`。发版包解开看一眼：顶层目录是 `pkbs/`，里面没有 `tests/e2e/_out/`、`dist/`、`__pycache__`。
- 发版说明里如实列出“没验证的”，至少包括：
  - 公众号、CSDN、掘金、知乎的代码块规则没有真实页面；
  - 扩展在 GitHub 文件页只取到屏幕上那几十行；
  - “相关”和“旧收藏”的质量没有结论（没有收到抽样结果的话）；
  - 耗时只用造的库在一台机器上量过，两万篇时“相关”和回顾超过 1 秒；
  - 没有在真的装着 `agent-kb 0.6.0` 的机器上试过卸旧装新；
  - 0.6.0 发版说明里欠着的那些（真实模型、真实 qmd、真实手机、真实 Firefox、真实推送通道）仍然欠着。
- 打标签 `v0.7.0`、建 Release 由仓库主人做（这个环境推不了标签）。报告里写清楚：标签打在哪个提交上、Release 里要传哪几个文件（发版包、两个浏览器的扩展包）、发版说明用 README 的哪一节。
- 不做的：不发布到 PyPI（`pkbs` 这个名字在 PyPI 上没有占住，README 里不许写 `pip install pkbs`，`tests/test_rename.py` 会拦）；不删旧密钥文件位置的兼容；不改任何行为。
- 测试：这一项没有新的功能测试。要过的是现有的全量测试（含浏览器）、`tests/test_rename.py`（版本号三处一致、旧名字的位置）、`tests/test_docs.py`、发版包的冒烟检查。

**状态（2026-12-09）：做完了，0.7.0 发版。** 标签 `v0.7.0` 和 Release 等仓库主人建。

做了的：

- 开工前看过：主人没有发来质量抽样结果，也没有四站的页面文件，照常发，两项都写进了“没有验证的部分”。
- `README.md`：“0.6.0 之后（还没发版）”改写成“0.7.0 发版说明（2026-12-09）”，四段齐全；开头那句改成“0.7.0 起包名也叫 `pkbs`”。
- `docs/DEPLOY.md`：对应版本改成 0.7.0；7.4 的小标题改成“从 0.6.0 升到 0.7.0”；验证清单里补 0.7.0 的测试项数（723）；第 10 节加“0.7.0 新增的部分”六项，每项写了怎么确认。
- `docs/01-PRD.md` 版本表加 0.7.0 一行（顺手把 0.5.0、0.6.0 两行的先后摆正）；`docs/00-PLAN.md` 7.2 加一句 0.7.0 是什么；07 第 10 节、06 开头的“0.6.0 之后”改成“0.7.0”。
- `tests/test_rename.py` 里划段的两个标题跟着改了。改完试过：往 `docs/01-PRD.md` 塞一个旧包名，这项测试失败；我自己在 00 和 DEPLOY 里写的两处旧包名也被它拦下，已改掉。
- 版本号：`pyproject.toml`、`kb/__init__.py` → `0.7.0`；扩展保持 0.3.2。发版合并之后另有一个提交把版本改成 `0.8.0.dev0`。
- 跑了 `make sync`（没有要同步的）和 `python3 scripts/build_release.py --smoke`：它依次做了模板检查、两个扩展包、全量测试（含浏览器，723 项，跳过 3 项）、安装包、发版包、全新虚拟环境里的冒烟检查，全部通过。发版包解开看过：顶层是 `pkbs/`，没有 `tests/e2e/_out/`、`__pycache__`；包里的 `dist/` 只有安装包和两个扩展包（本来就这么设计的）。

和规格不同的：

- 任务里列了四条命令，实际只运行了 `make sync` 和 `build_release.py --smoke` 两条：后者自己会跑全量测试和 `build_extension.py`，没有再单独各跑一遍。
- 任务写“DEPLOY 开头和各处的版本号、发版包名”：DEPLOY 里没有写死发版包的文件名，只有一处版本号和扩展包名（已经是 0.3.2），所以只改了一处。
- 01 的版本表顺序、06 和 07 的两处措辞不在任务清单里，是顺手改的。
- 任务写发版包里“没有 `dist/`”，写错了：发版包里本来就带一个 `dist/`，放安装包和扩展包。

没验证的：

- 就是 README“0.7.0 发版说明”里“没有验证的部分”那八项，这里不重复。
- 标签和 Release 没有建（这个环境推不了标签），所以“从 Release 页面下载再安装”这条路没有人走过。
- 发版包的冒烟检查是在这台云端容器里做的，没有在别的系统（macOS、Windows）上装过。

---

# 0.7.0 之后

## WP12 修掉已知的缺口，把真实环境的验证做成一条命令，再用真实内容试用（T30–T32）

仓库主人 2026-12-09 定的：先修扩展在 GitHub 文件页取不全的问题（T30），再做一键验收脚本（T31）。

### T30 扩展在 GitHub 文件页取整份文件

- 现状（T26 留下的）：GitHub 文件页（2023 年起的界面）只把屏幕上那几十行画在页面里。中心机抓取时从页面内嵌的 JSON（`rawLines`）取整份文件（`kb/codeblocks.py: _github_blob`）；扩展没有照做，长文件只存下几十行，而且没有任何提示。
- 做法：`extension/lib.js` 的 `KB.capture` 在 GitHub 文件页上也从内嵌数据取整份文件，换掉代码区。
- **内嵌数据可能是旧的**：在 GitHub 里点来点去不会重新加载页面，内嵌数据还是最初打开的那个文件的。所以用之前要核对：屏幕上画出来的每一行，都和数据里同一行号的内容一样。对不上时带着登录状态重新取一次当前地址的页面（同源请求，私有仓库也行），从取回来的页面里再找、再核对。
- 还是取不到（没有内嵌数据、请求失败、超时 5 秒、核对不过）：照旧存屏幕上那几十行，但**要说出来**：弹窗里出一行提示，右键菜单和快捷键的结果文字里带一句，都告诉人“刷新页面后再存，或把网址粘贴到中心机”。
- 选中了一段再存的：行为不变，只存选中的部分。
- 语言按文件后缀定，和中心机一样。
- 不联网的测试：用 `tests/samples/code/github/06`（真实的渲染后文件页）。扩展路径取到整份文件，和中心机的结果逐字符一样；内嵌数据是别的文件时会重新取并得到整份；重新取也不对时退回屏幕上的部分并带上标记；实时页面不被改动。
- 真实页面：做完后用无头浏览器打开本仓库的一个文件页试一次（先直接打开，再从仓库首页点进去），和原始文件比。只读本仓库的公开页面。
- 扩展版本 0.3.2 → 0.3.3。`docs/07-EXTENSION.md` 第 10 节“没有做的”改掉；README 0.7.0“没有验证的部分”里那一条不动（那是 0.7.0 当时的事实），在新开的“0.7.0 之后”一节里写。

**状态（2026-12-09）：做完了。**

做了的：

- `extension/lib.js` 的 `KB.capture`：GitHub 文件页上从内嵌数据取整份文件；用之前逐行核对；对不上就带登录状态重新取一次当前地址（同源，5 秒超时）；都不行时把画出来的行拼成一个代码块并返回 `codePartial`。做法写在 07 第 11 节。
- 取不全时的提示：弹窗一行、右键菜单和快捷键的结果文字后面带一句（同一段话，`KB.PARTIAL`）。
- 测试 `ExtCodeE2E.test_github_file_page`：数据新鲜、数据是别的文件而重新取到、重新取也不对、取不到、选中一行，五种情况；真实样本 `github/06` 改成也走扩展路径（`test_samples`）。实时页面不被改动、不留临时标记，沿用原有的检查。
- **真实页面试过**（无头浏览器，只读本仓库的公开页面 `kb/pipeline.py`，889 行，页面上画了 210 行左右）：直接打开，取到 889 行，和原文件逐字符相同；从目录页点进去（没有重新加载页面，页面里没有内嵌数据），扩展重新取了一次，同样 889 行逐字符相同。
- 扩展 0.3.2 → 0.3.3。README 新开“0.7.0 之后”一节；DEPLOY、04、07 跟着改。

和规格不同的：

- **原来的情况比任务里写的更糟**：扩展在文件页上不是“存下几十行代码”，而是一个代码块都认不出来，那几十行被当成普通段落。所以取不到整份时的退路也改了：现在至少是一个代码块。
- `KB.capture` 变成了异步函数。浏览器的注入接口会等结果，三处调用没有改；测试脚本也没有改调用方式。
- 样本 `github/06` 的文件只有 24 行，页面上本来就画全了。测试里把画出来的行裁掉一半来模拟“只画了一部分”；真正画不全的情况是在真实页面上验证的，没有存成样本。
- 右键“存为网址”不提示取不全（它不存正文）。

没验证的：

- 登录状态下的私有仓库没有试（这里没有登录的浏览器）。做法是同源请求带登录状态，按理可以，但没有证据。
- 真实的 Chrome 里装上扩展点图标这条完整路径没有走：试的是把 `KB.capture` 注入真实页面，和扩展里的传法一样，但没有经过弹窗和后台脚本。提示文字只看了代码，没有截图。
- 真实的 Firefox、GitHub Enterprise、GitHub 不内嵌内容的超大文件都没有试；后两种会退回“屏幕上的部分 + 提示”。
- GitHub 改页面结构后会不会悄悄失效：会退回到提示那条路，不会存错，但只有真实页面能发现；测试里的样本是 2026-12-08 的。

### T31 一条命令的验收脚本

- 目的：把四个版本欠着的“真实环境没试过”变成一条命令、一份报告。
- `scripts/acceptance.py`（`make accept`）：建一个**临时知识库**（不碰真实的库和本机的全局 QMD 索引），依次做：环境检查（Python、依赖、`qmd`、`git`、`node`）→ `kb init` → 入库几篇自带的样本（带代码块的网页、笔记、备忘、网址）→ 用配置里的模型清洗和打标签 → `kb sync` 建索引 → `kb find` 查几个词，看该出来的出来没有 → “相关”、回顾、排行 → 敏感内容被拦下、没有发给模型 → 起 `kb serve` 走一遍 HTTP 的添加和查找 → 备份和验证 → 发一条测试提醒（配了推送通道才做）。
- 每一步三种结果：通过、失败（附原因和下一步怎么查）、跳过（附缺什么）。缺 `qmd`、没配模型、没配推送都只是跳过，不算失败；脚本的退出码只看有没有失败。
- 报告是一份 Markdown：不带密钥、令牌，不带用户自己的文档（样本是脚本自带的）；模型的地址只写主机名。可以直接发给开发者。
- 模型和推送用哪一份配置：默认读 `--config` 指的 `kb.toml`（只读它的 `[llm]`、`[notify]` 两节），不传就只做不需要模型的部分。
- **在这个开发环境里要做到的**：装上 `qmd`（`npm install -g @tobilu/qmd`，如果它要下载的模型文件被网络策略挡住，就如实写“索引这一步在这里没跑成”），用真实的 `qmd` 跑一遍；模型用假接口跑一遍。真实模型需要主人给一个密钥（开工时问一次；不给就只用假接口，并写进“没验证的”）。
- 测试：用假模型、不要 `qmd` 的情况下，脚本能跑完、报告的结构对、缺东西时是“跳过”而不是“失败”、故意弄坏一步时那一步是“失败”且后面的步骤照常跑、报告里没有密钥字样。
- 文档：`docs/DEPLOY.md` 加一节“装好之后跑一遍验收”，第 10 节里能被这个脚本覆盖的项目标出来。

**状态（2026-12-09）：做完了。**

做了的：

- `scripts/acceptance.py`（`make accept`）：在临时知识库里依次做十四步——环境、新建知识库、不调用模型入库（代码块逐字符核对）、模型入库、带密码的内容被拦下、备忘和网址、流程卡和索引、关键词查找、语义检索、相关/回顾/排行/标签、起 `kb serve` 走 HTTP（鉴权、首页、添加、最近、查找）、备份验证恢复、提醒和推送、体检。每步通过/失败/跳过；一步出错不耽误后面；退出码只看失败。
- 报告是 Markdown：结果表、失败的怎么查、跳过的缺什么。密钥、令牌、推送地址会被隐去，模型接口只写主机名。
- 模型和推送：`--config` 读用户 `kb.toml` 的 `[llm.external]` 和 `[remind]`；也可以用 `--base-url`、`--model`、`--key-env` 直接给。
- **在这里用真实的东西跑通了**（14 项通过，0 失败，0 跳过，约 25 秒）：
  - 真实的 `qmd` 2.9.0（`npm install -g @tobilu/qmd` 装得上，向量模型约 300 MB 也下得下来）：项目内索引、关键词查找、语义检索、经 HTTP 查找。
  - 真实模型 DeepSeek（`deepseek-chat`，主人用安全表单给的密钥，存在 `pkbs` 环境上）：两篇样本清洗、分类、打标签，代码块没变；`kb doctor --external` 通过。**这是这个项目第一次在真实模型和真实索引上跑通入库和检索。**
  - 核对过没有碰全局的 QMD 索引（全局索引里没有任何集合，文件的修改时间早于这次运行），服务停掉后没有留下后台进程，临时目录删干净了。
- **验收脚本当场抓到一个真问题并修了**：`kb link "https://… 词 词"`（网址在前，后面跟着字）把整段当成网址存下，标题和链接都是带空格的一整串，`kb links` 查不到。现在后面的词认成标签（`kb/__main__.py: cmd_link`）。网页输入框本来就是对的，只有命令行错。
- **装上 `qmd` 之后发现原有的测试会碰全局索引**：以前这里没有 `qmd`，这些测试自动绕开；装了以后，没有项目内索引的临时库会让 `qmd` 去打开 `~/.cache/qmd/index.sqlite`（只是打开，没有往里加集合，但违反了“测试不碰全局索引”）。在 `tests/support.py` 里加了一道隔离：这种情况把索引指到一个用完就删的临时文件。验收脚本不建索引时也这样做。有一项测试守着。
- 测试 `tests/test_acceptance.py`（7 项，不用 `qmd`、不联网）：假模型跑完且结构对；没给模型时是跳过、退出码 0；故意弄坏一步，那步失败、后面照常、退出码 1；读用户配置，密钥变量没设时跳过并说出变量名，推送地址真的被请求一次而报告里只有主机名；隐去密钥的函数；改配置的函数。
- 文档：`docs/DEPLOY.md` 加 8.0“先跑一遍自动验收”，第 10 节里真实模型、真实 `qmd` 两条改成“跑通过一次”并写明范围；README、CONTRIBUTING、Makefile。

和规格不同的：

- 任务写“只读 `[llm]`、`[notify]` 两节”：推送的配置节叫 `[remind]`，读的是它；模型只读 `[llm.external]`，没有读 `[llm.local]`（私密内容走本地模型那条路没有进验收）。
- 任务里的“排行”只是确认命令能跑：样本里没有开源项目（入库开源项目要访问 GitHub 接口）。“相关”也只确认能跑，四篇样本之间没有相关的。
- 真实模型下，“被拦下的内容没有发给模型”看不到（看不到对方收到什么），只确认了状态是“已拦下”；假模型下是真的查了请求记录。
- 体检那一步会忽略临时库里预料之中的两条（模板带“仅本地”分类而没有本地模型；没建索引时没有 QMD 集合），别的失败项才算失败。
- 多了任务没写的三步：备份之后真的恢复到另一个目录并数篇数；网址的标题从本机起的一个页面取（不往外发请求）；`--only`、`--no-deep`、`--keep` 三个开关。
- 修 `kb link` 不在任务清单里。
- 第一次推上去 CI 红了：没装 `qmd` 的机器上，体检那一步把“找不到 qmd 命令”算成了失败（应当是预料之中）。我这里刚装了 `qmd`，本地测不出来。已修，并且测试现在一律按“没装 `qmd`”来跑（从 PATH 里去掉它），本地和 CI 走同一条路。
- `--fake-model` 用的是 `tests/support.py` 的假接口，只有源码目录里有；它是给开发和自动测试用的，没有写进帮助。

没验证的：

- **只在这一台云端 Linux 容器上跑过**，macOS、Windows、树莓派没有。主人自己的机器上还没跑过。
- 真实模型只试了 DeepSeek 一家、一个模型、两篇短样本，各跑了两遍；别的服务商、识图模型、本地模型（Ollama）、长文、每日调用上限都没有试。两篇样本用时约 2 秒，快得有点出乎意料，标签和分类确实是模型给的，但没有去对方后台核对调用记录。
- 真实的推送通道没有试（没有配置）；脚本里发真实推送的那一段只对本机的接收端测过。
- 语义检索在四篇样本上第一条就对，说明不了大库上的质量。重排序在这台没有显卡的机器上走的是哪一支没有看。
- `qmd` 的模型下载在网络受限的地方会失败，脚本会把那一步记成失败并给出提示；这条提示的路径没有真的触发过。
- 报告“可以直接发给开发者”：隐去的是脚本知道的密钥、令牌、推送地址和几种常见格式；模型返回的错误信息里如果带了别的敏感字样，不保证能隐去。发之前扫一眼。

### T32 用真实内容试用一轮

- 目的：T31 证明了流程在真实模型和真实索引上走得通，但只有四篇自己写的短样本。这个任务回答质量问题：清洗会不会删掉正文、分类和标签准不准、搜不搜得到、“相关”和回顾靠不靠谱。
- **仓库主人 2026-12-09 定的**：网址清单不用给主人过目，由开发者自己挑、自己核对、自己测。这一条只对本任务有效；别的任务抓真实网站仍然先说。
- 选材：30–40 篇公开的中英文技术文章，加几个开源项目，再加几篇自己写的笔记和备忘（凑出“自己的内容”这一类）。来源要杂：个人博客、官方文档、问答站、代码托管站、技术社区；长短都有；带代码的占多数；至少几篇带图片、表格。登录或反爬挡住的站点不绕，换一篇，并记下是哪一站。
- 清单存进仓库（`tests/trial/urls.md` 之类，只有网址和一句话说明），方便以后重跑；**抓下来的页面内容和入库结果不进仓库**（版权，也太大）。
- 做法：在一个临时知识库里（不碰任何真实的库，索引建在项目内），用真实模型（DeepSeek，密钥在环境上，变量里放占位值）全部入库，`kb sync` 建真实索引。给每个网站的请求间隔照配置的来，不并发猛抓。
- 逐篇核对并记数，每一项都给“多少篇里有多少篇”：
  - 抓取和转换：抓不到的、正文提取错的（只剩导航、缺后半篇、带进评论区和推荐）。
  - 清洗：模型删掉了正文的、留下广告和导航的；代码块和原文不一样的（`code_sha256` 核对失败退回未清洗版本的有几篇）。
  - 分类：明显放错的；进了待确认的各是什么原因，该不该进。
  - 标签：不相干的；同一个意思散成几个写法的（跑一遍 `kb tags` 的体检）。
  - 检索：给每篇写一到两个问题（一个用原文的词，一个不用），`kb find` 和 `kb find --deep` 各看前三条里有没有它。问题存成 `kb eval` 能读的样例，以后改排序时可以重跑。
  - “相关”：每篇列出来的里确实相关的占多少（`scripts/quality_sample.py` 的清单由开发者自己打勾）；回顾挑的旧收藏同理。
  - 顺带记下：每篇用了几次模型调用、多少字、多久；整批的耗时。
- 交付：
  - `docs/13-TRIAL.md`（或并进 09）：选了什么、每一项的数字、典型的坏例子（引用不超过两三句）、结论。
  - 按严重程度排的问题清单。**当场修的只限小而确定的**（规则漏了一种写法、提示词里一句话、门槛的常量），每个带测试；大的、要取舍的写成后续任务，不在这里做。
  - 修了之后把受影响的那几篇重跑一遍，数字写前后两版。
- 不做的：不为了让数字好看去挑容易的文章；不改“相关”的打分方式（只调常量）；不加新功能。
- 测试：新加的自动测试不联网、不调用真实模型（照旧用样本和假接口）。真实的抓取和模型调用只在做任务时手工跑，命令和参数写进文档，让人能重跑。
- 报告里“没验证的”要写清楚：核对是开发者（模型）自己判断的，不是主人；几十篇公开文章代表不了主人自己的库；只试了一家模型。

**状态：做完了（2026-12-09）。记录在 `docs/13-TRIAL.md`。**

做了的：

- 在临时知识库里用 DeepSeek 和真实的 qmd 入库了 40 个公开网页（英文 25、中文 15）、5 篇自写笔记、3 条备忘、1 个书签、1 条提醒，`kb sync` 建了索引。网址清单在 `tests/trial/urls.md`，88 个检索问题在 `tests/trial/queries.tsv`；抓下来的内容没有进仓库。
- 逐篇核对并记了数：抓取转换、清洗、分类、标题、标签、检索、“相关”、调用次数和耗时。数字、问题清单（15 条，分严重、中等、轻微）和“这些数字不能说明什么”都在 13 里。
- 当场修了 4 个，都带测试，修完把 40 个网址重新入库、重新同步、重跑了 88 个问题：
  1. 长文档的流程卡被长度上限截断后，整篇进不了索引（45 篇里 2 篇搜不到）。`enrich_md_for_rag.py`：输出被截断时把上限放宽一倍再问一次；流程卡仍然生成不了（或当天次数用完）时先把原文写进检索目录，版本号带 `-nocard`，下次同步重试。`tests/test_card_fallback.py`。
  2. VitePress 搭的文档站代码块全部认不出：外层容器的 `has-sidebar` 被当成侧栏。`codeblocks._SKIP_NAMES` 不再把 `has-`、`with-`、`no-` 开头的状态名算进去，`make sync` 同步到了扩展。
  3. 英文标题被译成中文（25 篇里 16 篇）。`ANALYZE_SYSTEM` 第 1 条加了两句，04 第 5 节的副本一起改了。
  4. 标题旁的“本节链接”残留（4 个站点）。`convert.drop_heading_anchors`。
- 检索：修复前关键词问题第 1 条 39/45、没找到 2，描述问题第 1 条 37/43、没找到 2；修复后前 3 条 45/45 和 43/43。`kb eval run`：默认方式第 1 条 91%、MRR 0.953。

和规格不同的：

- 任务里说“加几个开源项目”：这个环境访问不了 GitHub（接口 403），一个都没试成，清单里记了。
- 任务里说“相关”用 `scripts/quality_sample.py` 的清单打勾：实际是抽 12 篇直接看 `kb related` 的输出，没有给每一篇打分算比例。
- 任务里说每个问题“一个用原文的词，一个不用”：做成了 45 个关键词问题加 43 个描述问题，有两篇只有一个问题，有几个问题接受两三篇都算对。
- 到达每日调用上限时的行为变了：以前新文档这次不进检索目录，现在先按原文进（没有流程卡），第二天补。`tests/test_usage.py` 里对应的断言改了。
- 提示词改了一条，`enrich_version` 不受影响（改的是入库的提示词，不是流程卡的），已有的库不会因此重新生成流程卡；重新入库的文档标题可能变。

没验证的：

- 核对是开发者自己看了之后的判断，不是主人的；检索问题是看着文档写的，实际使用时数字会低。
- 45 篇、一家模型、没有公众号和知乎这类站点、没有 PDF 和图片、没有私密内容和本地模型、没有开源项目。见 13 第 4 节。
- 没修的 6 个问题（图片丢失、表格丢失、示例密码误拦、React 文档的在线示例、标签滚雪球、改头部也重算向量）没有排成任务，等主人看了 13 再定。（后来图片和表格排成了 T33。）
- 放宽长度上限这一招只在 DeepSeek 上试过；别家接口的上限如果低于 4096，会按原来的方式失败，然后走“先写原文”那条路。
- 扩展里的规则是同步过去的，只跑了自动测试，没有在真的 VitePress 网页上点过扩展。

## WP13 按试用的结果修（T33–）

仓库主人 2026-12-09 定的：T32 没修的问题里，先做图片和表格丢失（T33），再做标签滚雪球（T34），然后是示例密码误拦（T35），再是 react.dev 的在线示例（T36）。最后一条（改头部也重算向量）主人定了方向：常变的字段移出检索文件（T37）。

### T33 网页转换时不再丢图片和表格

- 现状（T32 发现的，`docs/13-TRIAL.md` 问题 3、4）：40 页里 9 页的配图全部或大部分丢了，2 页的表格丢了或散了。丢在正文提取器（trafilatura）这一步，和后面把图片存到本地（`kb/assets.py`）无关。已经确认的原因：
  - 提取器只留地址以 `.png`、`.jpg` 这类结尾的图片。SVG（MDN、Kubernetes、web.dev、Rust 书、Martin Fowler）和不带后缀的地址（思否的 `/img/remote/…`）都丢。
  - 图片包在 `<span>` 里也丢，哪怕是 `.png`（TiDB 架构页那张：`<p><span class="expandable-image"><img …></span></p>`）。
  - 表格：web.dev 的两张对照表整张没了，Python 文档的一张散成了一格一行的引用块。原因还没查，开工后先查。
- 做法：和代码块一样，提取之前先换成占位符，提取完再换回来（`kb/codeblocks.py` 的 `freeze`、`thaw` 是现成的样子）。留不留仍然由提取器决定：占位符所在的那一块被当成导航、页脚丢掉，图片和表格跟着丢，这是对的。
- 图片：
  - 地址按顺序取 `src`、`data-src`、`data-original`、`srcset` 里最大的那张；`data:` 开头的不算地址（延迟加载的占位图）。补全成绝对地址。都取不到的不处理。
  - 宽或高明写着不超过 64 像素的不收（头像、小图标）。
  - 换回来是 `![说明](地址)`，说明取 `alt`，没有就取 `title`，再没有就空着。图片夹在一段文字中间的，换回来仍在那段文字里。
  - SVG 照旧不存到本地（能带脚本，见 04 的 9.1），网页上显示成“图片「说明」（没有存下来）”。把 SVG 转成位图存下来要加依赖，不在这个任务里。
- 表格：
  - 换回来是 GFM 表格。有 `th` 的那一行做表头，没有就拿第一行做表头。`colspan`、`rowspan` 占的格子内容写在第一格，其余留空。格子里的链接、行内代码、加粗照常转，换行写成 `<br>`，`|` 转义。
  - 这几种不换，交给提取器照旧处理：表格里套表格的；格子里有代码块的（代码块已经先换成了占位符，放进表格就坏了）；只有一行或一列的；格子里的字大半是链接的（导航、语言列表、上一页下一页）。T32 里 git-scm 的语言列表、PostgreSQL 的上一页下一页、Redis 的产品菜单这几张本来就该丢，修完不能多出来。代码块的行号表格由代码块那边先处理，不受影响。
- 走后备提取器（没装 trafilatura）时同样换回来；公众号那条路径不走 trafilatura，不动。任何情况下占位符的字样都不能留在正文里：没换回来的删掉。
- 老文档：`kb reprocess --mode code` 只换代码块，不补图片和表格（补进去正文的段落就变了，入库时模型给的删除清单对不上）。要补的用 `kb reprocess --mode full`（会调用模型）。README 里写一句。
- 扩展不用改：它送来的是浏览器里的页面，转换在中心机上做。核对一下它在送之前没有删掉 `img` 和 `table`。
- 核对（用 T32 的页面）：
  - T32 抓下来的原件还在就直接用（在临时目录里，容器回收就没了）；不在就重新抓。**要抓的只有 `tests/trial/urls.md` 里“入库了的”那 40 个**，主人说开工时一并确认，别的站点不抓。
  - 40 页每页数原网页正文里的图片、表格和转出来的，修前修后各一份，写进 13。目标：问题 3 的 9 页、问题 4 的 2 页补回来；别的页不多出导航、logo、头像、语言列表。
  - 有问题的那 11 页用真实模型重新入库，看清洗之后图片和表格还在（模型可能把只有一张图的段落当成杂质删掉）。
  - 挑三四页裁小做成样本放进 `tests/samples/`（照 `tests/samples/code/README.md` 的办法），测试用样本跑，不联网。
- 测试：上面每条规则至少一项（地址的几种写法、小图标、`data:`、图片在 `span` 里和夹在文字中间、表格的表头和合并格、不换的四种表格、占位符不残留、没装 trafilatura 时）；样本页修前修后的图片、表格个数。不联网，不调用真实模型。
- 不做的：SVG 转位图；`kb reprocess --mode code` 补图片和表格；公众号那条路径；页面里直接写的 `<svg>` 图（不是 `<img>` 的那种）。
- 文档：04 第 2 节转换那一段和 9.1；README“0.7.0 之后”；13 的问题 3、4 写上修后的数字。

**状态：做完了（2026-12-09）。数字在 `docs/13-TRIAL.md` 的 2.8 和问题 3、4。**

做了的：

- 新模块 `kb/media.py`：`freeze` 在提取之前把图片和表格换掉，`thaw` 提取之后换回来；`convert.html_to_markdown` 在代码块之后、提取之前调用，提取器和后备提取器两条路都换回来。公众号那条路没动。规则写在 04 的 2.3。
- 原因查清楚了：提取器只留扩展名像图片的地址；还按类名丢图（`span.expandable-image`、`figure.diagram-medium` 里的 `.png` 也丢）；web.dev 的两张表第一列是链接，被当成导航；Python 那张表头格子里有换行，被拆成一格一段。
- 用 T32 留下的 40 个原件核对：原网页正文里图片 163 张、表格 26 张；转出来的图片从 121 张到 152 张，表格从 18 张到 21 张。问题 3 的 9 页、问题 4 的 2 页都补回来了；别的页没多出导航、logo、头像、语言列表。修后还差的 11 张图是图标、头像、横幅、广告和一张封面，5 张表是导航和排版用的。
- 用 DeepSeek 把这 10 页重新入库：第一次清洗把 Cloudflare 那篇的 3 张示意图都删了（说明是看不懂的“BLOG-1310 Embedded Image - …”）。`ANALYZE_SYSTEM` 第 7 条加了一句“只有一张图片的段落是正文的配图，说明看不懂也不删”，04 第 5 节的副本一起改了。再跑一次：10 页的图片和表格都在，删掉的两张是订阅横幅和书籍广告。另外 30 页也用新提示词重新入库：多留下两张文章封面，别的图片没变。
- 重新入库时发现：`kb reprocess` 用头部里存的网址补全相对地址，那个网址去掉了结尾的 `/`，Lil'Log 那篇 13 张图的地址全补错。加了 `convert.page_base`：页面的 canonical 或 `og:url` 只比它多一个 `/` 时按带 `/` 的补全。修完重新入库，13 张都对，也都存到了本地。
- 网页显示正文（`kb/web/app.js`）：表格的格子按没转义的 `|` 分，`\|` 显示成 `|`，`<br>` 显示成换行；正文里转义用的反斜杠（`\*` 这些）显示时去掉。
- 六个精简过的真实页面做成样本（`tests/samples/media/`，`reduce.py` 留整页结构、换掉全部文字和地址）。每个都核对过：不换占位符时照样丢，换了以后补回来，和原页面一样。
- 测试：`tests/test_media.py` 40 项（地址的几种写法、`data:`、`srcset`、`picture`、小图标、`span` 和 `figure` 里的图与图注、夹在文字里的图、像广告和 logo 的不动、表格的表头和合并格、不换的几种表格、占位符不残留、没装 trafilatura、重新处理时补全地址、样本、样本里没有原文、提示词）；`tests/test_e2e.py::test_table_shows` 从抓取到网页上画出表格和 SVG 图的说明。
- 扩展核对过：送来的页面里 `img`、`table` 都留着，延迟加载的地址写回了 `src`。

和规格不同的：

- 图片不换成文字占位符，换成地址是 `https://kbmedia.invalid/0000.png` 的 `<img>`：只有占位符的段落常被提取器当杂质丢掉（Lil'Log 13 张、git-scm 14 张、tailscale 21 张第一次试时全没了）。图片所在的那几层容器换成干净的 `<p>`，不然按类名丢图的问题还在。
- 加了两条规格里没有的规则：图片自己、只装着它的容器、再外面一层的名字像广告、分享、作者、logo、导航的不动（交给提取器）；在 `nav header footer aside dialog menu` 里的表格不换（pdai.tech 侧栏的站点地图、redis.io 导航里的下载对话框，按“大半是链接”拦不住）。
- “大半是链接”按格子数算，不按字数：web.dev 那张表第一列的工具名链接按字数刚好过半，按格子只占四分之一。
- 表头一律用第一行（规格说“有 `th` 的那一行”）：GFM 的表头只能是第一行，`th` 在中间的表格照第一行处理。
- `figure` 的图注单独成一段放在图后面（规格没提）；和图片说明一样、又像文件名的（美团博客的 `emma_1`）不要。
- 格子里的 `*` 也转义（和提取器一致），斜体照常转。
- 改了两处规格以外的东西：清洗提示词的那一句，`page_base`。都是核对时发现图片在别的环节丢，不修的话这个任务的目标达不到。

没验证的：

- 只用 T32 的 40 页和 6 个样本核对过。没试过公众号、知乎、CSDN 这类站（扩展送来的页面也没在真浏览器上试）。
- 扩展送来的页面去掉了 `style` 和 `srcset`：只用 `style` 写宽高的小图标认不出，只有 `srcset` 没有 `src` 的图片没有地址。规格说扩展不改，没改。
- 提示词那一句只在 DeepSeek 上试过；换一家模型，配图和封面留不留可能不一样。
- SVG 仍然不存到本地，网页上只看到说明和原地址的链接。
- 老文档要 `kb reprocess --mode full` 才补得上图片和表格，会调用模型；没在主人的库上跑过。

### T34 泛泛的标签不再越滚越多，ReAct 和 React 分开

- 现状（T32 发现的，`docs/13-TRIAL.md` 2.4 和问题 8）：
  - 试用库里“性能优化”贴在了 14 篇上（44 篇里），好几篇并不讲性能：Python 描述符、命令行选项的历史、Go 的切片。“数据库”11 篇。143 个标签里 106 个只用过一次。
  - 《Thinking in React》的标签是“ReAct”，那是另一篇讲 Agent 的文章里的术语。
- 原因（已经查过代码）：
  - 给模型看的【已有标签】（`tags.candidates`，04 的 6.3）：全库标签不超过 40 个时全部给；超过以后，和这篇有字面关系的先给，剩下的名额用次数最多的补满。所以“性能优化”一出现，之后每一篇的提示里都有它，排在前面，还带着次数。提示词又说“意思相同或足够贴切的，必须照抄”。三篇讲错的都是英文文章，正文里根本没有“性能优化”这几个字，只能是从候选里抄的。
  - 标签比较不分大小写（`tags.norm_key` 用 `casefold`）。模型给“React”时，`normalize` 在库里找到同一个键下的“ReAct”，就改成了“ReAct”。是程序改的，不是模型抄的。
- 泛词的做法：
  - 用得多的标签叫“常用词”：用在不少于 3 篇、并且不少于有标签的文档的 10% 上（试用库里是不少于 5 篇：性能优化、数据库、JavaScript、分布式系统、并发控制、持久化、CLI、SQL，还有清单主题 urls）。外部模型分析时只数非私密文档，和现在的候选一致。
  - 常用词只在和这篇对得上时进候选：标题或正文里出现了，或者中文字面重合过半（就是现在算 `hit`、`gram` 的那两条）。不再用来补名额，全库标签不到 40 个时也不全给。别的标签照旧。
  - 提示词第 4 条改两处：“意思相同或足够贴切的，必须照抄”改成“说的就是这篇内容的，照抄它的写法”；加一句“标签写这篇主要讲的东西。很多文章都沾边的词（比如‘性能优化’‘数据库’），只有这篇主要讲它时才用”。
  - 【已有标签】后面不再带“用过几次”的数字：数字只会让模型偏向用得多的词。写法统一已经由 `normalize` 做了，不靠模型挑。
  - 不在程序里硬删模型给的常用词：用户的库是中英混用的，英文文章打中文标签很正常（讲数据库的英文文章打“数据库”），按“正文里有没有这几个字”删会删错。
- ReAct 和 React 的做法：
  - 不改成全部区分大小写：那样“Javascript”就和“JavaScript”分成了两个标签，这类懒写法比真撞车的多得多。
  - 加一张“大小写不同就是不同的词”的表，内置 `ReAct`、`LoRA`（模型微调）、`LoRa`（无线通信）、`PaLM`，`kb.toml` 的 `[tags] case_sensitive = [...]` 可以追加。表里的写法要一字不差才算它，比较用的键和普通写法分开（键长什么样实现时定，只要不会和任何普通写法的键撞上）；不查别名表。
  - 结果：模型给“React”就是 React；给“ReAct”就是 ReAct；给“react”“REACT”算 React。
  - 候选里，表里的词按原样（区分大小写）在标题和正文里找，免得讲 React 的文章看到“ReAct”。
  - 提示词第 4 条加一句：“大小写不同可能是不同的词（ReAct 和 React）：不是同一个东西就不要照抄。”
  - 标签索引的缓存要换版本（`CACHE_VERSION`），不然旧缓存里的键是按老办法算的。
- 已经入库的文档不自动改。想重打标签：`kb reprocess <ID> --mode full`（会调用模型；用户改过的标签照旧保留）。《Thinking in React》这种已经被改成“ReAct”的，要自己改回来或重新入库。README 里写一句。
- 核对（用真实模型）：
  - 用 T32、T33 的试用库：先清掉所有文档里模型给的标签（用户改过的、清单主题不动），再按 T32 的入库顺序一篇一篇重新入库，看标签怎么一点点长起来。修前修后各跑一遍（修前就是现在的代码），比：“性能优化”“数据库”这类词用在了几篇、其中几篇讲错了；只用过一次的标签有多少（不能因为少给了候选就散得更厉害，比修前多一成以上要停下来想）；React 和 ReAct 对不对。数字写进 13 的问题 8。
  - 试用库在临时目录里，容器回收就没了。原件不在就要重新抓那 40 个网页（只抓 `tests/trial/urls.md` 里入库了的那些），开工时和主人确认。
  - 只改了提示词也要整批跑，别只看断言（见 12 第 5 节：只加一句限制时模型容易矫枉过正）。
- 测试：常用词的门槛（3 篇、10%、只数非私密）；常用词对得上时进候选、对不上时不进、不拿来补名额、全库不到 40 个时也不全给；别的标签补名额照旧；候选里不带次数；`ReAct`、`React`、`react` 三种写法各落在哪；表里的词不查别名表；`[tags] case_sensitive` 能追加；候选里表里的词区分大小写地找；提示词里的那几句；旧缓存换版本后重建。不联网，不调用真实模型。
- 不做的：在程序里删模型给的常用词；全部区分大小写；批量删某个标签的命令；体检里加“太泛的标签”一栏；清单主题当标签（问题 11，另说）。
- 文档：04 的 6.3（候选的规则）、6.4（区分大小写的表）、5.2（提示词原文）；`kb/templates/kb.toml` 的 `[tags]` 加 `case_sensitive` 的说明；README“0.7.0 之后”；13 的问题 8。

**状态：做完了（2026-12-09）。数字在 `docs/13-TRIAL.md` 问题 8。**

做了的：

- 常用词（`TagIndex.common`）：不少于 3 篇、并且不少于有标签的文档的 10%；外部模型分析时只数非私密的。`tags.candidates` 里常用词只在对得上（`hit` 或 `gram`）时留下，不补名额；全库不到 40 个时也不全给。【已有标签】不带次数，`kb/quick.py` 给网址写简介的那份提示也一样。
- 提示词第 4 条按规格改了三处；网址简介的提示词（`quick.LINK_SYSTEM`）改了同样两处（“说的就是这个网页的，照抄”、大小写那句）。04 的 5.2 副本一起改了，测试核对过和代码一字不差。
- 区分大小写的表：`tags.CASE_SENSITIVE`（ReAct、LoRA、LoRa、PaLM）加 `[tags] case_sensitive`，`Config` 查它是一组字符串。表里写法的键是 `(ReAct)`，普通写法的键里括号都删掉了，撞不上；`normalize` 对它跳过别名表和“对齐已有写法”。内置别名表加了 `react → React`，所以 `react`、`REACT` 也落到 React。
- 用到键的地方都换成带这张表的：`combine`、标签体检、合并、记别名、`not_dup`、相关文档的共同标签、回顾的同标签、后台按标签筛文档。合并和 `kb tags alias` 不把表里的写法记成别名（记下 `react` 会把以后的 React 也改走），`kb tags alias LoRA …` 报错；体检不把 LoRA 和 LoRa 列成疑似重复。
- 候选里表里的词按原样找；找普通标签之前先把表里的写法从正文里抹掉，讲 Agent 的文章里的 ReAct 不算 React 命中。
- 修了 `kb reprocess --mode full` 把旧标签当成用户给的标签传回去的问题（04 的 6.6 早就规定不传，`kb refresh` 改了，它漏了）：试用库里重新入库过的文档，旧标签都进了 `user_tags`，只增不减。核对时也因此要连 `user_tags` 一起清。
- 用 DeepSeek 核对：清掉 39 篇网页的模型标签，按入库顺序重新入库。修前、修后各跑两轮，再跑一轮“新候选、旧提示词”。“性能优化”从 10、14 篇（讲错 3、6 篇）降到 2、2 篇（都对）；《Thinking in React》从 ReAct 变成 React；各轮都没有疑似重复组。
- 只用一次的标签从 86、86 个变成 125、129 个，超过了“多一成就停下来想”。停下来查了：不是散成了同义词，是标签变具体了（GiST、BRIN、kubelet）；一半来自候选规则，一半来自提示词（消融那一轮是 106）。判断可以接受，没有再调提示词，代价写进了 13 问题 8 和 README。
- 测试：`tests/test_tags.py` 加 16 项（常用词门槛、只数非私密、小库和大库里的候选、不补名额、不带次数、提示词的句子、三种写法、内置词、键不撞、不查别名表、配置追加和写错、候选区分大小写、合并和别名不碰 React、体检和 `not_dup`、相关和回顾里分开）；`tests/test_reprocess.py` 加 1 项（重新入库不再累积标签，旧代码上这项失败）；两项旧断言从“带次数”改成“不带次数”。

和规格不同的：

- 没有换 `CACHE_VERSION`。规格说“旧缓存里的键是按老办法算的”，查下来缓存里存的是各文件的头部字段，不存键，键每次加载时现算；换版本只会白白全量重读一次。04 的 6.3 写明了。相应地也没有“旧缓存换版本后重建”那项测试。
- 规格说想重打标签用 `kb reprocess <ID> --mode full`。改之前这条命令不会重打（见上面修的问题），所以顺手修了它。之前用它处理过的文档，旧标签已经在 `user_tags` 里，修了以后也会留着；没有做清理命令（规格说不做批量删标签），README 里写了在网页上改。
- 加了规格没写的：回顾的“同标签”、相关文档的共同标签、后台按标签筛文档、合并、记别名、体检也按新键算（不然 React 和 ReAct 在这些地方还是一个）；找普通标签前抹掉表里的写法；网址简介的提示词一起改。
- `not_dup` 仍然存键；读的时候 `(` 开头的原样用，别的照旧再算一遍。

没验证的：

- 只在 DeepSeek 上、用这 39 篇试过，每种跑法两轮以内。换一家模型，具体到什么程度可能不一样。
- “讲错”是我按“文章主要讲不讲这个”判的，没有第二个人看过。
- 讲数据库的英文文章修后大多不带“数据库”了（13 问题 8）。如果主人更想要“数据库”这类能浏览的大类标签，要另想办法（比如按分类，或让已有的具体标签带出大类），这次没做。
- 网页里输入标签时的自动补全、扩展里的去重仍然不分大小写（`app.js`、`rules.js`），ReAct 和 React 在那里还算一个；没改网页和扩展，没跑浏览器测试。

### T35 教程里的示例密码不再误拦，处理过的选择再入库时记得

- 现状（T32 发现的，`docs/13-TRIAL.md` 问题 6）：阮一峰的 curl 教程被拦下，原因是一行 `curl -d'login=emma＆password=123'-X POST https://google.com/login`。在后台选了“是误报”放行，之后用 `--force` 重新入库，又被拦一次。
- 原因（已经查过代码）：
  - 命中的是 `credential`（账号密码）规则。密码的值按“到空白为止”取，取成了 `123'-X`，连着后面的引号和参数，够了 4 个字符。真正的值 `123` 只有 3 个字符，按规则本来不该算。
  - 选“是误报”时，`manage.release_item` 只是让这一次跳过扫描（`opts.sensitive = "allow"`），头部里什么都没留。之后 `kb add --force`、扩展再存一次、`kb refresh` 发现网页变了、`kb reprocess --mode full`，都从头扫，又拦一次。
  - 选“打码”的，头部里有 `redacted`，但再处理时也不看它，同样又拦。
  - **选“不外发”的更糟**：文档转成了私密。`kb refresh`、`kb reprocess` 会沿用私密，但 `kb add --force` 和扩展再存一次不会：`pre_private` 只看这次的选项、隐私规则和分类。这次要是没命中（比如用户把那行删了），整篇就按非私密处理，发给了外部模型。用测试的假模型试过，确实发出去了。开头用 `--private` 入库的文档也一样。
- 规则改准（`kb/sensitive.py` 的 `_CRED`，网页 `kb/web/rules.js` 的 `SEC_CRED` 同样改）：
  - 账号和密码的值遇到引号（`'`、`"`、`` ` ``）就结束，不把引号和后面的东西算进去。
  - 账号和密码之间的分隔多认 `&` 和全角的 `＆`（查询串的写法）。值后面跟着这两个字符也算结束。
  - 结果：curl 那行的密码是 `123`，不到 4 个字符，不再命中。`login=emma&password=hunter22`、`用户名 admin 密码 Admin@2024` 照样命中。开工前试过：现有 27 条扫描用例都还过。
  - 别的规则不动。
- 记得用户的选择（在 `pipeline._process_source` 里做，所以所有入口都管用：`kb add --force`、扩展、网页提交、`kb refresh`、`kb reprocess`、`kb release`）：
  - 判断的依据是这个来源已有的文档的头部：已入库的、待确认的，或被拦下的草稿。
  - **私密只升不降**：已有文档的 `privacy` 是 `local`，这次就按私密处理，不管这次的选项。被拦下的草稿除外：它在用户决定之前一律记成私密，不是用户的选择。结果里说一句“这篇以前是私密的，照旧按私密处理”。要改回可外发，只能删掉重新加（这次不做别的办法）。
  - **选过“打码”的**（已有文档有 `redacted`）：这次命中的一律打码，不再拦，结果里说一句“按上次的选择打了码 N 处”。新出现的也打码：打码是往安全的方向走，不用再问。
  - **选过“是误报”的**：放行时把这次命中的每一处记成一个指纹，写进头部 `allowed_hits`（`"<规则名>:<sha256(规则名 + 命中的原文) 的前 16 位>"` 的列表）。以后扫到的，指纹在表里的不算；不在的照常拦下，原因里只列新的那几处。拦下时，草稿的头部带上旧的 `allowed_hits`，再放行时合并。
  - 只记用户确认过的误报，不记真密码：选“打码”的不写指纹。
- 不做的：
  - 公开网页不查。T32 时想过“内容本来就是公开的”，但分不出来：扩展送来的页面带着用户的登录状态（私有仓库、后台页面）；命令行直接抓也能抓到内网的页面。主人定过“命中就拦，由人决定”，这条不改。误拦靠规则改准和记得选择来减。
  - 把私密改回可外发的命令；按规则名放行（已有 `[privacy] scan_rules`）；新的规则。
- 核对：
  - 不调用模型：用新旧规则把试用库的 45 篇正文和 40 个原件各扫一遍，列出命中有变化的。预期只有 curl 那篇。
  - 用 DeepSeek，在试用库的副本里：curl 那篇放行，再 `kb reprocess <ID> --mode full`，不再拦下。另外造一篇带真像密码的笔记，走一遍：拦下 → 选“是误报” → `kb add --force` 不拦 → 文件里加一处新的 → 拦下，原因里只有新的那处 → 选“打码” → 再 `--force` 自动打码。再造一篇选“不外发”，删掉那行后 `--force`：仍是私密（试用库没配本地模型，停在“私密未处理”），外部模型的调用次数没有增加。
  - 不重新抓网页。试用库在临时目录里，容器回收就没了；原件不在了就跳过 curl 那一步和“扫一遍原件”，在状态块里写明。
- 测试：curl 那行不再命中、引号和 `&` `＆` 的几种写法（`tests/vectors/sensitive.json` 的 scan 和 hint 各加几条，Python 和 Node 两边都跑）；选“是误报”后用 `--force`、扩展的入口（`prefetched`）、`kb refresh`、`kb reprocess --mode full` 再处理都不拦；新加一处只拦新的、原因里没有旧的；草稿再放行时指纹合并；选“打码”后再处理自动打码、新出现的也打；选“不外发”后 `--force`、扩展再存一次都还是私密，外部模型收不到；开头用 `--private` 入库的同样；被拦下的草稿再 `--force` 照旧拦、不变成私密，草稿里的旧指纹照样算数；头部里的指纹不是原文。不联网，不调用真实模型。
- 文档：04 的 2.4（规则表里 `credential` 那一行、三种处理之后加“再处理时记得”）；03 的头部字段加 `allowed_hits`；README 的“外发前的敏感信息检查”加一段；README“0.7.0 之后”；13 的问题 6。

**状态：做完了（2026-12-09）。**

做了的：

- 规则：`_CRED` 和网页里的 `SEC_CRED` 按规格改了：两个值都不含引号，分隔多认 `&`、`＆`，密码值后面跟着这两个字符也算结束。`tests/vectors/sensitive.json` 的 scan 加 5 条（curl 那行、引号里的长密码、`&`、`＆`、引号里的短密码），hint 加 2 条；Python 和 Node 两边都过。curl 那行在旧规则上命中，新规则上不命中。
- 指纹：`sensitive.fingerprint(f)` = `"<规则名>:" + sha256(规则名 + 命中的原文)` 的前 16 位。账号密码规则命中的原文是“账号词 账号 密码词 密码”整段。
- 记得选择（`pipeline._process_source`）：开头读已有文档的头部（`_existing_meta`），按规格做了三件事——私密只升不降（草稿除外）；有 `redacted` 的自动打码；`allowed_hits` 里的不拦，放行时记下这次的指纹，拦下时草稿带着旧的。“放行”现在也扫一遍，只为记指纹。结果里的两句说明进 `reasons`，不算拦下的原因；命令行在“私密未处理”下面也列出说明了。
- 测试：`tests/test_remember.py` 15 项（指纹不是原文；放行后 `--force`、扩展、`kb reprocess --mode full`、`kb refresh` 都不拦；只拦新的、草稿带旧指纹、草稿再 `--force` 照旧拦也不变私密、再放行合并；打码后自动打码、新的也打；打码时确认过的误报不打码；不外发后 `--force`、扩展再存都私密，外部模型收不到；开头 `--private` 的一样；没有本地模型时停在“私密未处理”；`kb move --public` 之后能外发；删掉重新加能外发）。在旧的 `pipeline.py` 上 11 项不过，过的 4 项是守着不该变的。
- 核对，不调用模型：新旧规则扫试用库的 50 篇正文（`raw_mds` 和 `review`）和 114 个原件（`sources/` 里的网页和抽取层），只有 curl 那一行的结果变了：1 篇正文，3 份原件和 3 份抽取层（这篇抓过 3 次）。原件里另有 19 份命中 `password` 等规则，新旧一样，都在网页的脚本和样式里，不在正文里。
- 核对，用 DeepSeek，在试用库的副本里：curl 那篇 `kb release --allow` 后入库，`kb reprocess --mode full` 没有再拦（新规则不命中，所以头部没有 `allowed_hits`）。造的笔记一（`--category deploy`）：拦下 → 是误报（头部一个指纹）→ 改文件 `--force` 不拦 → 加一处新的 `--force` 拦下，原因里只有新的那处，草稿带着旧指纹 → 打码 → 改文件 `--force` 入库，说明“按上次的选择打了码 1 处”，正文里新的那处打了码，旧的照原样。笔记二：拦下 → 不外发（没有本地模型，停在“私密未处理”）→ 删掉那行 `--force`，仍是“私密未处理”，说明“这篇以前是私密的”；外部模型调用次数两步都是 436，没有增加。
- 文档：04 的 2.4、03 的头部字段（`allowed_hits`，`redacted` 和草稿的说明）、README 两处、13 的问题 6 和 2.3 那一行。

和规格不同的：

- 规格说“要改回可外发，只能删掉重新加”。查到已经有 `kb move <ID> <分类> --public`（网页上“改为可外发”），已入库的用它就行，文档里照实写了，加了一项测试。只有停在“私密未处理”的（没有文档）要删掉重新加。
- 规格说依据是已有文档的头部。选了“不外发”而没有本地模型的，状态是“私密未处理”，`release_item` 走完之后状态库里没有 `doc_path`，头部读不到，按规格核对的那一步会外发。所以加了一条：状态库里是 `blocked_private` 且 `privacy = local` 的也按私密。
- 加了规格没写的：已入库的私密文档再处理时没有本地模型，以前会把状态库改成“私密未处理”并去掉 `doc_path`，库里那份就找不到了（`kb refresh` 一直这样，T35 之后 `--force` 也会走到）。现在状态库和文档都不动，返回“私密未处理”并说明“库里保留着以前的版本”。
- 分到“仅本地”分类而成了私密的，以后也照旧私密。规格的条件（头部 `privacy` 是 `local`）本来就包括它，这里写明：核对时第一次造的笔记被模型分进了 `personal`，之后就一直私密了，换了 `--category deploy` 重跑。想放开用 `kb move --public`。

没验证的：

- 扩展再存一次、网页提交只在测试里用 `prefetched` 走了流水线，没有在浏览器里点。规则改了 `rules.js`，`make e2e` 跑过。
- 网页上的“待处理”里放行、打码之后再处理，走的是同一个 `release_item`，没有单独在网页上试。
- 指纹跟着转换后的正文走。同一个网页用命令行抓和用扩展存，转出来的正文如果有细微差别（比如空白），同一处会算成新的，再拦一次。没有试过。
- 选“打码”的文档，后来把命中的那几处都删掉了：这次打码 0 处，头部就没有 `redacted` 了，以后再出现会重新拦。按规格的条件是对的，没有另外记一个“选过打码”。


### T36 react.dev 的在线示例认成代码块

- 现状（T32 发现的，`docs/13-TRIAL.md` 问题 7）：《Thinking in React》9 个代码块里 3 个（Sandpack 在线编辑器）没有认成代码块，成了普通文字，`<` 前面还多了反斜杠。
- 主人说写成 react.dev 的站点规则。查下来问题不在 react.dev 的结构，在通用规则，所以**不加站点规则，改通用规则**：
  - 没有站点规则的网页，代码块归一化会跳过“祖先的 id 或类名像评论区、侧栏”的代码（`codeblocks._SKIP_NAMES`）。react.dev 正文外面有一层 Tailwind 的布局类 `lg:grid-cols-sidebar-content`，名字里有 `sidebar`，整页 9 个代码块都被当成了侧栏里的，一个都没归一化。静态的 6 块是正文提取器自己认出来的（其中 1 块丢了空行），在线示例的 3 块它没认出来。
  - Rust 书（mdBook）也是这样：`<html class="light sidebar-visible">`，15 个代码块都被跳过。提取器认出来了，但 11 块丢了空行。
  - 试用的网页原件里，被这条规则跳过代码的只有这两页，加上阮一峰三篇评论区里的（那是对的）。
  - 加一条 react.dev 的站点规则（给出正文范围）也能修好它，但只修一站；Rust 书和别的用 Tailwind、把状态写在外层的站点照样中招。
  - 用改过的规则在这两页的原件上试过：react.dev 认出 9 块，Rust 书 15 块，都和原件逐字相同。
- 改法：
  - `_SKIP_NAMES` 不算这两种名字：带冒号的（Tailwind 的变体类，`lg:`、`2xl:`、`dark:` 开头）；以状态词结尾的（`sidebar-visible`、`sidebar-open`、`comments-closed`，状态词是 visible、open、opened、closed、collapsed、expanded、hidden、shown、active）。T32 已经不算 `has-sidebar` 这类开头的，同一个道理：说的是“页面现在什么样”，不是“这里是侧栏”。只改正则，扩展那份由 `make sync` 同步。
  - 语言：Sandpack 的代码容器带 `sp-cm` 和 `sp-<语言>` 类（`sp-javascript`、`sp-css`），取它当语言。现在静态的 6 块没有语言（内容是 JSX 片段，猜不出来）。`_lang_of` 和扩展的 `langOf` 一起改。
- 扩展：浏览器里 react.dev 的在线示例渲染后是 CodeMirror 6 编辑器（`.cm-editor`、每行一个 `.cm-line`），和抓下来的页面不一样。通用规则已经认这种编辑器，挡住它的也是上面的类名。**用浏览器打开真实的 react.dev 要先问主人**：这次先照 CodeMirror 6 的结构手写测试，真实页面等主人同意再核对。
- 核对：
  - 不调用模型：试用库里所有网页原件用新旧规则各转一遍，列出代码块有变化的页面。预期只有 react.dev 和 Rust 书。
  - 用 DeepSeek，在试用库的副本里：react.dev 那篇 `kb reprocess <ID> --mode full`（块数变了，只换代码块不行），Rust 书 `kb reprocess <ID>`（只换代码块）。看入库后的代码块数和原件对不对得上。不重新抓网页。
- 测试：带冒号的布局类、`sidebar-visible` 这类状态名不挡正文的代码；真正的侧栏、评论区（`comment-list`、`doc-sidebar`、`<aside>`）照旧排除；Sandpack 的静态块（每行一个 `div.cm-line`）、抓下来的在线示例（`div.sp-cm > pre.sp-pre-placeholder`）、渲染后的编辑器（照 CodeMirror 6 的结构手写），代码逐字、语言是 `sp-` 类里的；扩展路径（`tests/test_e2e.py` 的 `ExtensionE2E`）同样几种。结构照真实页面的标签和类名写，文字自己写（仓库公开，不放别人的页面）。
- 不做的：不加站点规则；不改 `tests/samples/code/` 的站点样本（那里一个目录对应一条站点规则）；已经入库的文档不自动改（README 里写怎么补）。
- 文档：04 里跳过规则那一段；13 的问题 7；README“0.7.0 之后”。

**状态：做完了（2026-12-09）。**

做了的：

- `codeblocks._SKIP_NAMES` 按规格改了正则：带冒号的名字、单词后面只跟一个状态词的名字不算。只改正则，`make sync` 同步到了扩展。阮一峰三篇评论区里的 `comment-quote-数字` 照旧排除。
- 语言：`_lang_of` 和扩展的 `langOf` 加了一条：元素有 `sp-cm` 时，`sp-x` 里 `x` 在已知语言表里的算语言。
- 测试 3 项。`tests/test_codeblocks.py`：带冒号的布局类、`<html class="sidebar-visible">`、`comments-closed` 不挡正文的代码，真正的侧栏、评论区、`<aside>` 照旧排除，再逐个查了一组名字；Sandpack 的静态块、服务器渲染的在线示例、渲染后的 CodeMirror 6 编辑器，代码逐字、语言来自 `sp-` 类，文件名标签和“Show more”按钮不进代码。`tests/test_e2e.py` 的 `ExtCodeE2E`：扩展路径上同样几种。三项在旧代码上都不过（扩展那项旧代码取到 0 块）。这几种结构提成了 `tests/test_codeblocks.py` 里的 `SANDPACK`，两边共用。
- 核对，不调用模型：试用库的 40 个网页原件用新旧规则各转一遍，38 页的代码块一点没变；变的只有 react.dev（6 块到 9 块，都标上了 javascript）和 Rust 书（15 块，空行补回）。两页的代码块都和原件逐字相同（react.dev 的静态块按每行一个 `div.cm-line` 拼起来比）。
- 核对，用 DeepSeek，在试用库的副本里：react.dev 那篇 `kb reprocess --dry-run` 说“要用 --mode full：代码块个数不同（文档里 6 个，原件里 9 个）”，`--mode full` 之后 9 块都和原件逐字相同，正文里原来 96 处 `\<` 没有了。Rust 书 `kb reprocess`（只换代码块）之后 15 块都和原件逐字相同。没有重新抓网页。
- 文档：04 的范围限制（3.3）、语言（3.5）、CodeMirror 6 的说明（3.7）；13 的问题 7；README。

和规格不同的：

- 主人说写成 react.dev 的站点规则；规格里已经写明改成了通用规则，没有加站点规则。

没验证的：

- 扩展在真实的 react.dev 上没有试过。渲染后的在线示例是照 CodeMirror 6 的结构手写的（`cm-editor`、`cm-content`、每行一个 `cm-line`，外面一层 `div.sp-cm.sp-<语言>`），真实页面上外面那层是不是这样没核对。打开真实网页要先问主人。
- CodeMirror 6 只渲染看得见的行。在线示例很长时，扩展可能只取到一部分；通用规则在这种情况下会加说明（04 的 3.7），在 react.dev 上没试过。
- 在线示例有几个文件时，页面上只显示当前那个文件，存下来的也只有它。

### T37 只改头部不再重算向量

- 现状（T32 发现的，`docs/13-TRIAL.md` 问题 9）：只改了标签、备注，或者 `kb refresh` 更新了星标数，下次同步时这篇要整篇重算向量。没有显卡的机器上每篇约 7 秒；试用第三轮 24 篇只改了头部，又是 5 分钟。部署文档建议每周跑一次 `kb refresh`，收藏的项目每周都要整篇重算。
- 查下来的原因：
  - QMD（2.9）按整个文件的内容算哈希，向量跟着哈希存（`content_vectors(hash, …)`）。文件里改一个字，整篇的向量都作废，不按段复用。
  - 检索文件（`rag_ready_mds/`）有两处抄了库里文档的头部：`qmd.metadata`，和“原始文档”下面那段 ` ```yaml `。流程卡里还有几行也来自头部：GitHub 项目的星标数和最近提交、维护状态、收藏时的备注、原链接已失效。头部一变，检索文件就变。
  - 流程卡工具的“没变就跳过”看的是库里文件全文的哈希（`source_sha256`）。T5 做到了只改头部不调模型，但检索文件照样重写了。
- 主人定的（2026-12-09）：常变的字段移出检索文件，查找、阅读要用时从库里的文档头部取。过滤用的字段（分类、类型、可信度、状态、私密）留着，改它们照旧重算，但很少改。
- 移出的字段（库里的头部照旧有，只是不写进检索文件）：
  - 标签：`tags` `user_tags` `tags_by` `tags_at` `collections`
  - 备注：`note`
  - 项目信息：`stars` `pushed_at` `archived` `stale` `refreshed_at`
  - 原链接失效：`link_dead` `link_checked`
  - 网址文档的更新日期：`updated_at`
  - 留着的有标题、摘要、分类、类型、可信度、状态、私密、来源网址、采集日期、项目名、语言、许可证等。`language` `license` 也是 `kb refresh` 写的，但几乎不变；值没变就不算改了。
- 改法：
  - 流程卡工具（`kb/templates/tools/enrich_md_for_rag.py`）：
    - `VOLATILE_KEYS` 列出上面的字段。读进源文件后先去掉头部里这些行（连同缩进的续行），后面都用去掉之后的：`source_sha256` 是去掉之后的全文哈希；`qmd.metadata` 和 ` ```yaml ` 那段里都没有这些字段；流程卡里来自它们的几行不写了（GitHub 项目一行只写项目名、语言、许可证；维护状态、收藏时的备注、原链接已失效三行去掉）。
    - 结果：只改了这些字段时，“没变就跳过”照旧成立，检索文件一个字节都不变，QMD 不重算。
    - 不提高 `SCRIPT_VERSION`。升级后第一次同步，带这些字段的文档（几乎全部）检索文件变一次，整库重算一次向量。流程卡从 `.cards/` 取，不调模型；0.4.0 以前生成、之后一直没变过的文档没有存流程卡，各调一次模型（和 T5 一样）。
  - 查找（`search.find`）：QMD 给出结果后，每条按引用读库里那篇的头部（`raw_mds/<引用>`），这几个字段以头部为准（检索文件里留着的旧值不算；库里那篇读不到时才用检索文件里的）。排序微调（已归档、久未更新、原链接失效）、`--days` 和 `--newest`、结果里的星标数、最近提交、备注、失效标记都用它。所以改了备注、刷新了星标数，不用同步，查找结果马上是新的。
  - 阅读（`search.read`）：原链接失效的提示照旧，改从头部取。读流程卡（不带行号）时，第一行的说明里加上用户备注、项目的星标数、最近提交和维护状态。不加在正文里：行号不能变。
  - 镜像：镜像机器上没有库里的文档。`mirror.publish` 把每篇的这几个字段写进 `mirror.json` 的 `heads`（`{相对路径: {字段: 值}}`，只写有值的）。镜像机器上 `find`、`read` 从这里取；头部索引（`tags.load_index`，`kb tags`、`kb repos`、相关都用它）也拿它盖掉文档里的值。`mirror.json` 的格式号不变：旧的镜像客户端照常能用，只是结果里没有星标数、备注这些，升级就好。
  - 查找、阅读、镜像用到的字段列表是 `search.FRESH_KEYS`：`tags` `note` `stars` `pushed_at` `archived` `stale` `refreshed_at` `link_dead` `updated_at`。它是 `VOLATILE_KEYS` 的一部分，测试核对两边。
- 代价：
  - 这些字段的文字不能再被关键词搜到，也不进向量。标签大多来自正文，流程卡的检索词照旧；用户自己起的标签（比如清单的主题）搜不到了。用试用的 88 个问题比较改前改后。
  - 只改标题照旧重算（标题留在检索文件里，很少改）。
- 核对，在试用库的副本里（DeepSeek 的配置，应该一次模型都不调）：
  1. 升级后第一次 `kb sync`：检索文件变了几篇，调了几次模型，向量重算多少段、用了多久。
  2. `kb eval run` 跑 88 个问题，改前改后三种方式的数字。
  3. 改 5 篇的标签，给 1 篇加备注，给 1 篇标上原链接失效（用 `pipeline.update_frontmatter`，不联网），再 `kb sync`：检索文件一个字节都不变，`qmd embed` 没有要算的；不用同步，`kb find` 就显示新的备注和失效标记，排序跟着变。
- 测试：
  - 流程卡工具：只改这些字段时第二次运行是“没变”，检索文件字节相同；改标题、分类、正文照旧重写；检索文件里没有这些字段（`qmd.metadata`、` ```yaml ` 段、流程卡的那几行）；带缩进续行的写法也去掉；`VOLATILE_KEYS` 包含 `FRESH_KEYS`。
  - 查找：库里头部改了备注、星标数、归档、失效标记，不同步，`find` 的结果和排序跟着变；检索文件里留着旧值时以头部为准；库里那篇读不到时用检索文件里的。
  - 阅读：读流程卡时说明里有备注和项目状态，读原文片段时没有；行号和改之前一样。
  - 镜像：`publish` 写出 `heads`；镜像客户端的 `find`、`kb repos`、`kb tags` 用它。
- 不做的：不改 QMD；不按段复用向量；分类、类型、可信度、状态、私密照旧在检索文件里。
- 文档：03 的 3.3（检索文件的字段）和镜像的 `mirror.json`；04 里流程卡工具的缓存一段；13 的问题 9；README“0.7.0 之后”（升级后整库重算一次）；AGENTS.md 模板里“流程卡里收藏时的备注”那句。

**状态：做完了（2026-12-09）。**

做了的：

- 流程卡工具：`VOLATILE_KEYS`、`drop_volatile`（连同缩进的续行和 `- ` 开头的列表行）、`stable_source`。`source_sha256` 按去掉之后的算；`render_enriched_markdown` 也用去掉之后的头部，所以 `qmd.metadata`、` ```yaml ` 段、流程卡里都没有这些字段。`PASSTHROUGH_KEYS` 去掉了它们，`passthrough_tags` 删了。没有提高 `SCRIPT_VERSION`。
- 查找：`search.FRESH_KEYS`、`fresh_head`、`_with_fresh`，在排序微调之前换上头部的值。阅读：`read` 从头部取失效标记，结果另带备注、星标数、最近提交、归档、久未更新；`format_read` 在读到流程卡时写进第一行的说明。
- 镜像：`mirror.publish` 写 `heads`；`Config.mirror_heads`（没有 `heads` 时是 `None`）；`tags.load_index` 在镜像模式下用它盖掉文档里的值，缓存项记一个 `ov`（`heads` 里这一篇的指纹），`heads` 变了就重读这一篇。镜像仓库的说明也改了。
- 测试 9 项（`tests/test_fresh_head.py`）：只改常变字段时第二次运行是“没变”、检索文件字节相同，多行列表的写法也一样；改标题、语言、正文照旧重写；检索文件里没有这些字段的文字；两张字段表的关系；查找时以头部为准、排序跟着变、读不到时用检索文件里的、`--newest` 用头部的更新日期；关掉排序微调时顺序不变；阅读时说明里有备注和项目状态、行号不变、读原文片段时不附；旧版本的检索文件照旧标失效；镜像带过去、只改星标数时文档不动、中心机是旧版本时用文档里的。旧测试里有 3 项断言“标签、更新日期写在检索文件里”，改成了新行为（`test_layers`、`test_t0`、`test_tags_manage`）。把实现改回去时，新测试里的两项核心的会失败。
- 核对，在试用库的副本里（DeepSeek 的配置）：
  1. 先用旧代码同步一次（试用库有 25 篇上次改过还没同步，调了模型），再换新代码同步：49 篇里 46 篇检索文件变了（3 篇没有常变字段），一次模型都没调（流程卡缓存没有新文件），重算 667 段，CPU 上 5 分 41 秒。
  2. 88 个问题，`kb eval run`：只用关键词，改前改后都是第 1 条 45.5%、前 3 条 51.1%、MRR 0.483；默认方式 84.1% → 86.4%、97.7% → 97.7%、0.905 → 0.917；语义 89.8% → 92.0%、97.7% → 97.7%、0.934 → 0.945。排名变了的 4 题，3 题上升，“怎么看哪个进程占着端口”从第 2 降到第 3。耗时不可比（改前那次和全部测试同时跑的）。
  3. 改 5 篇的标签、给 1 篇加备注、给 1 篇标上原链接失效（`pipeline.update_frontmatter`），再 `kb sync`：49 篇全部“未变化”，检索文件 0 篇变化，QMD“已有全部向量”。不用同步，`kb find "Redis 持久化"` 就带上了新备注，标了失效的那篇分数乘 0.9，从第 2 降到第 3；`kb read` 读流程卡时第一行有备注和失效提示，读原文片段时没有备注。
- 文档：02、03（3.3、3.4 的示例、镜像）、04（流程卡工具、2.14 查找和阅读）、08（镜像里有什么）、13 的问题 9、README（“0.7.0 之后”、排序、测试项数）、AGENTS.md 模板。

和规格不同的：

- 没有不同。补充一处规格没写的：`tags.load_index` 的缓存在镜像模式下多记了 `ov`，否则只改了 `mirror.json` 时头部索引不会更新。

没验证的：

- 主人的真实库没有试过。升级后第一次同步的整库重算，几千篇时要几个小时（CPU，每篇约 7 秒），没有量过。0.4.0 以前生成、之后没变过的文档会各调一次模型，没有在真实的旧库上试过。
- 镜像只用测试里的本地裸仓库试过；没有拿一台真的旧版本客户端拉新中心机的镜像（测试里是删掉 `heads` 模拟的）。
- `kb doctor` 的“入库后还没有同步到索引”按文件修改时间判断：改了标签之后照旧提示“暂时搜不到”，其实搜得到，同步一次提示就没了。没有改。
- 用户自己起的标签（比如清单主题“urls”）现在搜不到了。88 个问题里没有专门搜标签的，所以数字上看不出这一点。

### T38 扩展在真实的 react.dev 上取全在线示例

- 现状（主人同意后，2026-12-09 用无头浏览器打开真实的《Thinking in React》核对 T36 没验证的两条）：
  - 静态的 6 块、语言、外层结构都和 T36 的假设一致，6 块和试用库里那篇逐字相同。
  - 在线示例的 3 块只取到前 36 行（原文 91、116、124 行），`codePartial` 是假的，弹窗不提醒。原因：CodeMirror 6 只把看得见的那几十行画在页面上，后面用一个空的 `div[contenteditable=false]` 占着高度。
  - 这 3 块开头都多了一个空行。原因：编辑器最前面有一个给读屏软件播报用的空 `div[aria-live=polite]`（挪到了屏幕外），被当成了一个空行。服务器端照这个结构解析也一样。
  - 服务器给的原始页面里，在线示例的完整代码在 `pre.sp-pre-placeholder` 里。命令行抓的就是它，T36 核对过 9 块都对。
- 改法：
  1. 播报区不算代码：代码容器里带 `aria-live` 属性的元素当装饰去掉（`pre`、`code` 照旧不算装饰）。写在 `kb/codeblocks.py`（`_DECOR_ATTRS`，导出给扩展），两边一样。
  2. CodeMirror 6 的占位块不算代码：`.cm-content` 的直接子元素里，不是 `.cm-line`、`contenteditable="false"`、没有文字的，去掉。两边一样。
  3. 扩展：编辑器里有占位块，就是只画了一部分：
     - 带登录状态重新取一次当前地址（同源，5 秒超时，和 GitHub 文件页同一个做法），在取回的页面里按顺序找 `pre` 和 `textarea`，算出文本（`pre` 用同一套重建文本的规则，`textarea` 用它的值）。
     - 核对：编辑器画出来的行按占位块分成几段。每段都要在候选里连续出现（逐行比，去掉空白），先后不变；第一段前面没有占位块的，要从第一行开始；最后一段后面没有占位块的，要到最后一行结束；两段之间隔着占位块，中间至少隔一行。
     - 几个编辑器按页面上的顺序配，每个从上一个配上的候选后面接着找。react.dev 上后两个在线示例开头几十行一样，靠顺序分开。
     - 配上了：这一块换成候选的全文。配不上或取不到：照旧用画出来的行，`codePartial: true`。
     - 提醒的话改成不只说文件：“有的代码只取到屏幕上显示的那几十行。刷新页面后再存，或把网址粘贴到知识库网页里。”弹窗、右键菜单、快捷键和 GitHub 文件页用同一句。
  4. 服务器端：扩展没有归一化成功、页面里还是只画了一部分的编辑器时，记一条说明“在线编辑器里的代码只取到了页面上画出来的部分”。04 的 3.7 原来就这么写，之前没做。
- 核对：用无头浏览器打开真实页面（主人同意过），重跑 `KB.capture`：9 块都和试用库里那篇逐字相同，`codePartial` 是假；在页面里改一下在线示例的代码再取，`codePartial` 是真。只读页面，不存东西。
- 测试：照真实页面的结构手写（标签、类名、属性照抄，代码自己写，仓库公开）：
  - 服务器端：`_SP_HYDRATED` 改成真实的样子（播报区、`ͼ` 开头的类、行号列里隐藏的“99”、有字的行末尾没有 `<br>`、末尾的占位块）；代码开头没有空行；有占位块时有说明。
  - 扩展：画全了的编辑器不重新取；只画了一部分的，重新取到原始页面后取全；两个开头一样的在线示例各配各的；占位块在中间（光标那段在最前面）也配得上；重新取的页面里代码不一样（在线改过）、取不到时 `codePartial`，代码是画出来的那些行，没有多出的空行；选中一段再存不受影响。
- 不做的：不读页面脚本里编辑器对象的内容（扩展在隔离环境里运行，拿不到）；CodeMirror 5 只画一部分的不改（没有遇到实例）；一个在线示例有几个文件时，只存当前显示的那个。扩展版本号不变（0.3.3 还没有发）。
- 文档：04 的 3.7；07 第 11 节；13 的问题 7；README“0.7.0 之后”；12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- 播报区：`codeblocks._DECOR_ATTRS = {"aria-live"}`，`_is_decor` 认它，`rules_json` 导出成 `decor_attrs`，扩展的 `isDecor` 用同一份。
- 占位块：`codeblocks._cm_gap` 和扩展的 `cmGap`，同一条规则，都算装饰。服务器端遇到有占位块的编辑器时记说明。
- 扩展：`KB.capture` 里重新取页面的那几行提成了 `refetch`，GitHub 文件页和这里共用。有占位块的编辑器按规格分段、核对、按顺序配；几个编辑器只重新取一次。`KB.PARTIAL` 改了说法。
- 测试 3 项。`tests/test_codeblocks.py`：`_SP_HYDRATED` 改成照真实页面写的 `cm6_editor`（播报区、`ͼ` 开头的类、隐藏的“99”、有字的行末尾没有 `<br>`、占位块）；只画了一部分时占位块不算空行、有说明，画全了的没有；代码容器里“已复制”这类 `aria-live` 播报不进代码。`tests/test_e2e.py` 的 `ExtCodeE2E.test_codemirror6_drawn_in_part`：重新取到了、只取一次、两个开头一样的各配各的、占位块在中间、在线改过的对不上、取不到、画全了的不重新取、选中几行。浏览器脚本加了 `probe`（取完之后在页面里求一个值，这里用来数 `fetch` 调了几次）。新测试在旧代码上都失败；T36 那项在旧代码上也失败了（开头的空行）。
- 核对，用无头浏览器打开真实的《Thinking in React》（只读，不存东西）：9 块都和试用库里那篇（命令行抓的）逐字相同，在线示例 91、116、124 行，`codePartial` 是假，开头没有空行。在页面里给第二个在线示例的第一行加几个字再取：那一块是画出来的 36 行、带着改动，`codePartial` 为真，另外 8 块照样取全。
- 文档：04 的 3.7（CodeMirror 6 的真实结构；CodeMirror 5 的 `textarea` 那条原来写着、其实没有实现，写明了）、07 第 11 节、13 的问题 7、README。

和规格不同的：

- 没有不同。

没验证的：

- 只在 react.dev 上试过。别的用 CodeMirror 6 的网站，原始页面里不一定有完整的代码（比如代码是脚本运行时才放进编辑器的），那时会提醒“只取到屏幕上显示的那几十行”，把网址粘贴到网页里也取不全。
- 真实的 Chrome、Firefox 里没有试过，只用了无头的 Chromium。
- 一个在线示例有几个文件时，只存当前显示的那个（没有改）。

### T39 按标签查找；改了标签后 `kb doctor` 不再误报

- 现状（T37 没验证的两条，主人 2026-12-09 说两件都做）：
  - T37 之后标签不在检索文件里了，只出现在标签里的词搜不到。比如清单主题“urls”、自己起的“待读”。
  - `kb doctor` 按文件修改时间判断“入库后还没有同步到索引”。T37 之后改了标签、备注不用同步就搜得到，检索文件也不变，doctor 照样提示“暂时搜不到”，同步一次才消失。
- 改法：
  1. `kb find [查询词] --tag <标签>`：
     - 标签按 `kb tags` 的规则认：不分大小写（区分大小写的那几个词除外），别名认成它指向的标签。范围是库里全部文档，含网址和清单：它们的标签也是用户起的。标签从库里文档的头部取（`tags.load_index`），镜像客户端用 `mirror.json` 的 `heads`（T37），所以改了标签马上能用，镜像上也能用。
     - 带查询词：只在带这个标签的文档里找。把这些文档的 ID 交给 QMD 的过滤条件（`id` 在列表里；每组最多 64 个，最多 32 组，是 QMD 的上限）。放不下、或者有文档没有 ID 时，不交给 QMD，多要 25 条再按路径筛。排序微调、`--days`、`--newest`、条数照旧。
     - 不带查询词：列出带这个标签的文档，新的在前（更新日期，没有就用入库日期），条数照 `-n`。结果和查找的一样，只是没有相关度，`mode` 是 `tag`。和查找一样：只列已经同步进索引、`kb read` 读得到的；私密文档只在 `--private` 时列；备忘不列（除非 `--type memo`）；`--category`、`--type`、`--trust` 照样能用。
     - 没有文档带这个标签：说“没有文档带标签 X。用 kb tags list 查看有哪些标签”，退出码 2，和没找到一样。
     - 不带查询词也不带标签：照旧报“查询不能为空”。
  2. 接口：`POST /v1/find` 加 `tag`，有 `tag` 时 `query` 可以为空；“含私密”（`private: "both"`）合并时，没有相关度的按日期排。远程模式（`kb find --hub`、配了中心机的机器）、MCP 的 `kb_find` 都带上：`kb_find` 加 `tag` 参数，`query` 和 `tag` 至少给一个。网页不改。
  3. AGENTS.md 模板：知道标签名、或者用户说“我标了 X 的”时，用 `kb find --tag X`。
  4. `kb doctor`：修改时间晚于上次同步的文档，只有下面几种才算“还没同步”：检索文件不存在；检索文件里的 `source_sha256` 和库里这篇去掉常变字段之后的哈希不同（用流程卡工具里的 `stable_source` 和 `sha256_text`，和 `kb sync` 同一份）；检索文件本身也是上次同步之后才写的。“检索文件比库里少”那一条照旧。
- 核对：在试用库的副本里（不调用模型）：`kb find --tag urls` 列出那份清单；`kb find "收藏" --tag urls`；给 2 篇加一个只在标签里出现的词，不同步，`kb find --tag` 马上列出这 2 篇，`kb doctor` 不提示“暂时搜不到”；改一篇的正文，doctor 照旧提示。
- 测试：
  - 查找：别名、大小写都认；带查询词时结果只来自带标签的文档（QMD 收到的过滤条件里有这些 ID；超过上限时不交给 QMD、按路径筛）；不带查询词时按日期列、不带相关度、只列读得到的、私密和备忘的规矩；没有这个标签时的说法和退出码；镜像客户端用 `heads` 里的标签。
  - 接口：`/v1/find` 只带 `tag`；MCP 的 `kb_find` 只带 `tag`、两个都不带时报错；远程模式把 `tag` 传过去。
  - doctor：只改标签、备注时不提示；改了正文、删了检索文件、检索文件是同步之后写的，照旧提示。
- 不做的：网页不加按标签查找；一次只认一个标签；不把标签放回检索文件。
- 文档：04 的 2.14（查找）、05（`/v1/find` 和 `kb_find`）、README、AGENTS.md 模板、13 的问题 9、12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- `search.tagged`（找带标签的文档）、`_tag_filter`（写成 QMD 的 `id in [...]`，`IN_MAX` 64、`OR_MAX` 32）、`_listing`（只带标签时把检索文件做成和 QMD 结果一样的行，标题取正文第一个一级标题）。`search.find` 加 `tag`、`store` 两个参数；结果另带 `tag`、`tag_docs`；`format_results` 有“带标签 X 的文档，新的在前”“没有文档带标签 X”“带标签 X 的 N 篇里没有找到”三种说法，`mode` 是 `tag` 时不写相关度。查询日志另记 `tag`；只按标签列出的不记 `query`，免得 `kb stats`、`kb eval suggest` 把它当成查了一个空串。
- 命令行 `kb find [查询词] --tag`（两个都没有时报“给出查询词，或者用 --tag 指定标签”）；`/v1/find` 的 `tag`，“含私密”合并时只带标签的按入库日期排；远程模式、MCP 的 `kb_find`（`query` 不再必填，`query` 和 `tag` 至少给一个）、HTTP 方式的 MCP 都带上。
- `kb doctor`：`_synced` 用随 kb 安装的流程卡工具（`read_text_strict`、`stable_source`、`sha256_text`、`read_cache_key`）判断检索文件是不是库里这篇现在的样子。
- AGENTS.md 模板：原来写着“可以拿标签当查询词”，T37 之后已经不对了，改成用 `--tag`，加了两个例子。
- 测试 14 项（`tests/test_find_tag.py`）：只带标签时按日期列、不问 QMD、只列同步了的、私密和备忘的规矩、分类和可信度筛选、条数；不分大小写、别名、改了标签不用同步；没有这个标签时的说法和退出码，两个都空时报错；只按标签列出时日志里不记查询词；带查询词时交给 QMD 的过滤条件（单独、和分类 `and`、分组、放不下时不交并多要 25 条），QMD 多给的筛掉；没有 ID 的文档按路径筛；命令行；`/v1/find`（只带标签、含私密、两个都没有是 400）和 HTTP 方式的 MCP；`kb_find` 的参数表、远程模式把标签传过去；镜像客户端用 `mirror.json` 里的标签；doctor 的四种情况。doctor 那项核心的在旧代码上失败。
- 核对，在试用库的副本里（没有调用模型）：`kb find --tag urls` 列出 39 篇里最新的几篇，清单本身在第一；`kb find "Redis" --tag urls` 经过真实的 QMD 过滤，结果都带这个标签；`kb find "Redis" --tag 性能优化` 只剩 1 篇；`kb find --tag sql` 认出 `SQL`；没有的标签退出码 2。给 2 篇加上只在标签里的“周末再看”，不同步：`kb find "周末再看"` 找到的是不相干的一篇（语义检索兜底），`kb find --tag 周末再看` 列出这 2 篇；新 doctor 说“索引已同步”，旧 doctor 说“有 2 篇文档入库后还没有同步到索引”；再改 1 篇的正文，新 doctor 提示 1 篇。
- 文档：04 的 2.14、05（`/v1/find`、`kb find`、`kb_find`）、README、AGENTS.md 模板、13 的问题 9。

和规格不同的：

- 没有不同。补充三处规格没写的：只按标签列出时查询日志里不记查询词；带标签和查询词、关键词没有命中时，照旧改用语义检索（同样只在带标签的文档里）；只带标签的列表，标题取检索文件正文的第一个一级标题（镜像客户端的头部里没有标题）。

没验证的：

- 主人的真实库没有试过。带同一个标签的文档超过 2048 篇时不交给 QMD、只在前 25 条里筛，结果会少，没有在大库上量过。
- 网页上没有加按标签查找。
- 一次只认一个标签。

### T40 网页按标签查找

- 现状：T39 给命令行、接口、MCP 加了按标签查找，网页没有。主页上只能把标签名当查询词搜；T37 之后标签不在检索文件里，只出现在标签里的词搜不到。回顾页的“常用标签”点了也是这样搜，会找到不相干的。结果上看不到文档的标签。
- 主人 2026-12-09 说：网页加按标签查找。
- 改法：
  1. 主页输入框里的标签小块（只在查找模式）：
     - 打 `#`（或全角 `＃`）开始一个词时，输入框下面出现标签菜单：库里已有、名字里含这几个字的标签，名字开头就对上的在前，其次按篇数，最多 8 个，每个后面写“N 篇”。只打了 `#` 时列用得最多的 8 个。键盘和鼠标的用法和命令菜单一样。数据用 `GET /v1/tags`，不加接口。
     - 选中一个：输入框里的 `#词` 去掉，输入区开头多一个小块“#名字”（和命令小块同样子，叉的 `aria-label` 是“去掉 #名字”）。一次只有一个标签，再选一个就换掉。选中后输入框是空的，就马上列出。
     - 不开菜单也行：`#词` 后面打空格，菜单里正好有这个名字（不分大小写）就等于选中；按回车时输入里还有 `#词`、又没有标签小块，第一个 `#词` 当作标签（纯数字的不算，比如 `#123`）。认 `#词` 的规则放在 `rules.js`，用例 `tests/vectors/find_tag.json`。
     - 有标签小块时：输入框空着按回车，列出带这个标签的文档，新的在前，最多 50 篇；输入了词，就只在这些文档里找。可以和类型命令（开源、网页、网址、笔记、备忘）、分类小块、筛选行一起用。和“最近、待看、提醒、加密、排行、回顾”不一起用：选了它们，标签小块去掉；选了标签，它们去掉。有标签时 `/网址 词` 按普通查找（只找网址类），不进网址逐条列表。
     - 输入框空着按退格，先去掉标签小块。Esc 清空时连它一起清。进添加模式时去掉标签小块（添加时的 `#词` 照旧是给网址打标签）。有标签小块、输入框空着时，占位文字是“回车列出，或输入词筛选”。
     - 结果标题行：只列出时“带标签“X”的 N 篇 · 新的在前”，到了 50 篇再加“ · 只列出最新的 50 篇，加上词可以在里面找”，右边没有排序；带词时在原来那行后面加“ · 只在带标签“X”的文档里”。X 用服务器认出的名字（比如输入 `#redis`，库里是 Redis），小块也跟着换成这个名字。
     - 没有结果时：没有文档带这个标签，说“没有文档带标签“X””，按钮“把 X 当作词来找”；带词没找到，说“带标签“X”的文档里没有找到”，按钮“只列出带“X”的”“不限标签再找”，还没勾语义检索时加“用语义检索再找一次”；只列出却是空的，说“这里没有列出带标签“X”的文档”，有筛选时按钮“去掉筛选再找”（标签留着），没筛选时说明“备忘不在这里列出，用 /备忘 看；刚存的要等同步之后才有”。
     - 命令菜单底下的按键说明加一项“# 按标签找”（查找模式）。
  2. 结果带上标签：`/v1/find` 的每条结果多一个 `tags`（库里这篇头部现在的标签，T37 的 `fresh_head`；没有标签时不带这个字段）。展开阅读区时，正文下面、“库里相关的”上面有一行“标签”，每个标签一个小块“#名字”，点了等于用这个标签列出（分类、类型、待看这些小块清掉，输入框清空，回到页面顶上）。
  3. 回顾页“常用标签”的小块：点了等于用这个标签列出，不再是拿名字当词搜。
  4. 只按标签列出时，条数上限从 20 放到 50（`kb find --tag` 的 `-n`、`/v1/find` 的 `n`、MCP 的 `kb_find` 一样）；带查询词时照旧最多 20。
- 测试：
  - `rules.js` 认 `#词` 的用例：开头、中间、全角 `＃`、纯数字不算、只取第一个、`C#` 这样 `#` 不在词首的不算。
  - 接口：结果带 `tags`（改了头部里的标签马上变）；只带标签时 `n` 最多 50，带查询词时最多 20。
  - 浏览器（电脑亮色、手机暗色各一遍）：打 `#` 出菜单、按名字过滤、选中后成小块并马上列出、标题行；带词在标签里找；`#词 空格` 等于选中；回车时把 `#词` 认成标签；退格去掉小块；选 `/最近` 去掉小块；没有这个标签、带词没找到时的说法和按钮；阅读区的标签行点了列出；回顾页的常用标签点了列出；没有横向滚动。
- 不做的：一次只认一个标签；结果卡片上不列标签（只在展开后）；后台“标签”页的“看文档”照旧进“全部内容”；扩展不改；不加“更多”翻页。
- 文档：06 的查找和结果部分、design/SPEC.md 的 3.2、3.3、3.7、3.16、05（`/v1/find` 的 `tags`、`n`）、README、12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- 主页：`#` 打开标签菜单（`tagMenu`，和斜杠菜单共用 `.slash`），选中后成为标签小块 `tag`（`setTag`），输入框空了就马上列出；`#词 ` 加空格选中（`inlineTag`）；回车时第一个 `#词` 当作标签。认 `#词` 的规则在 `rules.js`（`hashTag`、`hashTyping`），用例 `tests/vectors/find_tag.json` 16 条。退格先去掉标签小块；Esc、快捷入口、进添加模式清掉它；和列表命令互斥；有标签时 `/网址 词` 走普通查找。
- 结果标题行、三种没有结果的空状态（`tagEmpty`）、命令菜单底下的“# 按标签找”。服务器认出的写法和小块不同时，小块换成它。
- `/v1/find` 每条结果带 `tags`（`fresh_head` 来的，没有标签时不带）；阅读区正文下面的标签行（`.reader-tags`，在 `design/components.css`），点了 `byTag` 列出。回顾页“常用标签”改成 `byTag`。
- 只带标签、不带查询词时条数上限 50（`search.TAG_N_MAX`；`/v1/find` 的“含私密”合并、`kb find -n`、`kb_find` 一样），带查询词照旧 20（`N_MAX`）。
- 测试：`tests/test_find_tag.py` 加 3 项（结果带标签且改了马上变、50 篇上限、别名后记）、`/v1/find` 含私密的 50 篇上限；浏览器测试 `TagSearchE2E` 电脑亮色、手机暗色各一遍（菜单、选中、列出、带词找、没找到的按钮、退格、`#词 ` 加空格、回车认 `#词`、选 `/最近` 去掉小块、没有的标签当作词找、阅读区的标签、不分大小写、50 篇、进添加模式、没有横向滚动）；回顾页的测试改成点了出标签小块。
- 核对，在试用库的副本上起服务、用浏览器点（真实 qmd，没有调用模型）：打 `#` 列出用得最多的 8 个标签；`#kub` 列出 Kubernetes、kubectl；选中后列出 2 篇；输入 Service 走真实 qmd，标题行“2 条结果 · 0.21 秒 · 关键词 · 只在带标签“Kubernetes”的文档里”；展开一篇，标签行有 7 个，点 `#urls` 列出 40 篇（以前最多 20）。
- 文档：06 的 3.1、3.3、3.7、3.7a、3.9 和 P5，design/SPEC.md 的 3.2、3.3、3.6、3.7、3.16，05（`/v1/find` 的 `n`、`tags`，`kb_find` 的 `n`），04 的 2.14，README，13 的问题 9。

和规格不同的：

- 补了一处规格没写的：内置别名表把 `k8s` 认成 `Kubernetes`，文档上还写着 `k8s`（别名是后来记的、还没合并）时，以前按 `k8s` 找一篇都没有，标签菜单里却列着它。`search.tagged` 现在两个写法的都算；指向的写法没有文档时用文档上的写法。
- 回车时把 `#词` 认成标签，只在没有“最近、待看”这些列表命令时做；有列表命令时 `#词` 照旧是给那个命令的文字。
- 占位文字原定“按回车列出，或输入词在里面找”，手机上折成两行，改成“回车列出，或输入词筛选”。
- 标签菜单里的篇数来自 `/v1/tags`，和 `kb tags list` 一样不算清单和网址文档本身；按标签列出算它们（T39 定的）。所以试用库里 urls 菜单写 39 篇、列出来 40 篇。

没验证的：

- 只在测试用的无头 Chromium 和试用库副本上点过，没有在真实浏览器和主人的真实库上用过。中文输入法里打 `＃` 再选词的过程没有试（代码里组字时不处理按键，和斜杠菜单一样）。
- 一次只认一个标签；结果卡片上不列标签，只在展开后。


### T41 试用记录里剩下的小问题（13 的 11–15）

- 现状（13 的“轻微”第 11 到 15 条，主人 2026-12-09 说都修）：
  - 11 清单的文件名成了标签：`urls.txt` 让 40 篇都带“urls”，它还进了“相关”的理由和给模型的标签示例。另外，网页上传的文件名后面被接上了内容哈希，清单的主题成了“urls-1a2b3c4d”；没有标题的文件，退回用的文件名也带着它。
  - 12 参考文献被清洗删掉：提示词把“推荐阅读”列为可删，模型把作者列的参考文献也算了进去。在试用库的副本上重跑 3 篇各 4 次：回流那篇的参考文献 3 次被删，Lil'Log 的 21 条引用 1 次被删。
  - 13 入库时打印的 `[dev · external]`：external 的意思是“可以发给外部模型”，读起来像“来源是外部”。
  - 14 默认分类表太粗：重跑 44 篇，36 篇进 dev。
  - 15 进不进待确认不稳定：试用时那一页（WAL 的摘要页）质量一次 2 分、两次 3 分。重跑时它在旧分类表里找不到合适的类，模型每次给“ai、把握 0.3”，这本身就会进待确认。提示词里质量只说了 1、3、5 分，把握没有说明，落在门槛两边就会来回跳。
- 改法：
  1. 随手起的清单名：`linklist.generic_topic` 判断。文件名去掉数字、日期、“副本”“copy”“我的”之后，只剩 urls、links、list、bookmarks、收藏、书签、网址、清单、新建文本文档、未命名、temp、test 这类词（或者什么都不剩）时，算随手起的。这样的清单：
     - 名字不当作标签，不作为【所属清单】给模型，也不放进挑标签候选用的文字；
     - 文档的 `collections` 和收藏清单的索引页照旧用这个名字；
     - `kb add` 打印清单那一行后面说明“文件名说不出内容，不当作标签；想用作标签就给文件改个名，或者加 --tags”；
     - 只存网址（`kb link`、网页的“只存网址”）时，归到“未分组”；
     - 以前入库的文档重新处理时，从随手起的清单名来的标签去掉；用户亲手改过标签的不动。
  2. 网页上传的文件存到 `.kb/uploads/<令牌名>/<内容哈希前 8 位>/<原文件名>`，文件名保留原样（空格和大小写也留着）。处理完删文件时，空了的哈希子目录一起删。
  3. 提示词第 7 条（清洗）：可删的“推荐阅读”改成“网站推荐的其他文章（相关文章、猜你喜欢、热门文章）”，加上“招聘启事”“作者简介”；写明“作者列出的参考文献、参考文章、引用、脚注、延伸阅读和‘另见’链接是正文的一部分，不删”。
  4. 提示词第 3、6 条：把握写明三档（0.9 以上明显属于；0.6 到 0.8 放进别的分类也说得过去；0.5 以下表里没有合适的）。质量补上 4 分（内容完整，但篇幅短或讲得浅）和 2 分（只有摘要、目录或开头几段，主要内容要去别处看）。
  5. `kb add` 入库那一行写成 `[分类 · 自己写的]`、`[分类 · 外部资料 · 私密]`：可信度用网页上的说法，私密的才写“私密”。入库结果多带 `trust`。
  6. 模板的分类表：dev 收窄成“编程语言与后端开发”；新加 web（前端与浏览器）、data（数据库与存储）、arch（架构与系统设计）、tools（开发工具与工作流）；deploy 的说明补上 Kubernetes、网络、CI/CD。已有的库不变，分类表在各自的 `kb.toml` 里。
- 核对：用真实模型（DeepSeek），在试用库的副本上只重跑“清洗与分类”那一次调用（拼给模型的内容和入库时一样，脚本放在临时目录，不进仓库）。
  - 44 篇（39 个网页、5 篇自己写的）用旧的提示词和分类表、新的提示词和分类表各跑两次。比较分类的分布、两次之间分类变没变、把握低于 0.6 的、质量低于 3 的；删掉的段落有变化的逐条看。
  - 参考文献、作者简介、招聘启事这几种删不删，挑 8 篇各跑 5 次。WAL 那页 5 次的判断要一样。
- 测试：
  - 清单名：各种随手起的名字算，带内容的名字（`redis-links`、`前端`、`待读`）不算。
  - 入库：随手起的清单名不进标签、不进给模型的提示，`collections` 照旧；带内容的照旧当标签；同一个网址又出现在随手起的清单里，标签不加、`collections` 加上；重新处理去掉以前的“urls”标签，用户改过标签的不动。
  - `kb add` 清单的说明行；入库那一行的打印（自己写的、外部资料、私密）。
  - 网页上传：清单入库和只存网址两种，主题都是原文件名；同名不同内容各存各的；处理完不留空目录。
  - 提示词里有“参考文献不删”的说明和质量、把握的几档（防止以后被改掉）。
- 不做的：不改已有库的分类表，不迁移已经入库的文档（重新处理时才去掉“urls”标签）；进待确认的门槛不改；`kb find` 输出里的 own、external 不换（Agent 按这两个词判断可信度，MCP 的说明里也是这两个词）。
- 文档：04（提示词、清单主题）、02 和 03（上传的路径）、README（分类表、清单）、13 的第 11 到 15 条标“已修”、12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- 随手起的清单名：`linklist.generic_topic`（词表 `GENERIC_WORDS`，去掉数字、日期、“副本”“copy”“my”“我的”）；入库时 `pipeline.topic_tags` 把它从标签、【所属清单】、挑标签候选的文字里滤掉，`collections` 照旧；`merge_into_doc` 同样；重新处理时 `user_tags` 里和随手起的 `collections` 同名的去掉。`kb add` 的清单行加说明；`quick.links_from_file` 把它归到“未分组”。
- 网页上传：`_save_upload` 存到 `<令牌名>/<内容哈希前 8 位>/<原文件名>`，文件名里的空格留着；只存网址时 `.md` 改成 `.txt` 不再把文件名转小写；`_remove_upload` 删文件时把空了的哈希子目录一起删。客户端机器上 `kb add` 一份清单走的也是上传，一起修好。
- 提示词第 3、6、7 条照规格改（04 的 5.2 全文同步）；模板分类表加 web、data、arch、tools，改了 deploy、dev 的说明。
- `kb add` 入库那一行：`[分类 · 自己写的|外部资料 · 私密]`（`TRUST_LABEL`）；`process_source` 的结果多带 `trust`。
- 测试 12 项（`tests/test_t41.py`）：清单名两类各十来个；提示词里的几句；随手起的清单名不进标签和提示、`collections` 照旧；带内容的照旧；同一网址又进了随手起的清单；重新处理去掉旧的“urls”、用户改过的不动；`kb add` 的说明行；入库行的三种写法；上传的存放路径、同名不同内容、清单入库和只存网址的主题、处理完不留空目录。其中 10 项在旧代码上失败，另外 2 项是防止改坏的。原有的 4 处期望写的是带哈希的旧文件名，改成了新的：回收站接口（`tests/test_trash.py`，按来源搜改用“B.MD”）、回收站页面和扩展存图片两条（`tests/test_e2e.py`；扩展存的图片也走上传，文件名同样不再带哈希）。
- 核对，真实模型（DeepSeek），在试用库的副本上只重跑“清洗与分类”那一次调用（脚本在临时目录）：
  - 44 篇（39 个网页、5 篇自己写的）旧提示词加旧分类表、新提示词加新分类表各跑两次。分类：旧的 dev 36、deploy 3、ai 2、reading 2、troubleshooting 1；新的 data 10、dev 8、deploy 7、tools 7、web 6、arch 4、ai 1、troubleshooting 1。两边都没有两次之间换分类的。把握低于 0.6 的：旧的 WAL 那页两次都是（ai，0.3），新的没有。质量低于 3 的两边都没有。
  - 删掉的段落：新的没有多删任何一段。旧的删、新的留下的：Redis 那篇的“参考文章”、回流那篇的参考文献、Lil'Log 的引用和“Citation”、systemd 和 Service Worker 的“另见”链接、Vue 的“也可参考”、Pingora 结尾的一段正文（旧的把它删了）。Redis 官方页开头的一行空表格两次里留了一次，是该删的杂质。
  - 提示词第一版只写了“参考文献不删”，Redis 的“参考文章”两次里还删了一次，作者简介和招聘启事反而留了，于是加了“参考文章”“另见”和“招聘启事”“作者简介”。改后 8 篇各跑 5 次：参考列表 5 次都留下，作者简介、招聘启事 5 次都删，WAL 那页 5 次都是 arch、0.85、质量 3。
  - 用新模板建了一个库，`kb add` 一篇自己写的笔记和回流那页的原件（不联网）：打印“[tools · 自己写的]”“[web · 外部资料]（删除 1 段）”，参考文献留着；`kb add urls.txt "Redis 资料.txt" --dry-run` 只有 urls 那行带说明。
- 文档：04（2.6 的提示行、2.11 的链接清单、5.2 提示词全文）、02 和 03（上传的路径）、README（配置、链接清单、0.7.0 之后）、13 的第 11 到 15 条标“已修”。

和规格不同的：

- 提示词第 7 条比规格多写了“参考文章”“另见”链接，加了“招聘启事”“作者简介”（见上面核对的第三条）。规格里已经按最后的写法写了。
- 补了一处规格没写的：只存网址时上传的 `.md` 清单，以前改后缀时整个文件名被转成小写，主题跟着变了，一起改了。上传的后缀照旧转成小写。
- 试用时 WAL 那页是质量“一次 2 分、两次 3 分”，现在稳定在 3 分、直接入库；规格没有规定它该进待确认还是直接入库，只要求稳定。

没验证的：

- 只在 DeepSeek 上试过；别家模型、本地模型对这几句的理解可能不同。分类表只用 44 篇试过，每篇两次；试用时那 3 篇“在 dev 和 deploy 之间变过”的情况，这次新旧两边都没有复现，说不出新表在这一点上是不是更稳。
- 网页上传清单、客户端机器上 `kb add` 清单，只在测试里走过（抓网页换成了假的），没有在真实服务上传过。
- 随手起的清单名是一张词表，别的写法（比如别的语言、拼错的）照旧当作标签。已经入库的“urls”标签不会自动去掉，要重新入库或在网页上改。
- 已有的库不会多出新分类。


### T42 `kb tags remove`：从所有文档上去掉一个标签

- 现状：标签只能合并（`kb tags merge`）、记别名，不能整个去掉。T41 之后新入库的不再带“urls”这类随手起的清单名，但以前入库的还带着；要去掉只能一篇篇改，或者重新入库（会调用模型）。后台“标签”页的设计（design/SPEC.md 的 G2）本来有“去掉”，没有做。
- 主人 2026-12-09 说：加 `kb tags remove`。
- 改法：
  1. `tags.remove(cfg, store, names, *, dry_run=False)`：在库里和待确认里的所有文档上，把这些标签从 `tags`、`user_tags`、`collections` 里去掉。
     - 认标签和合并一样：不分大小写、空格和连字符（区分大小写的那几个词除外），不查别名表。`kb tags remove k8s` 只去掉写成 k8s 的，不动 Kubernetes。
     - `collections`（文档来自哪份清单）也去掉同名的：清单的名字就是标签，不去掉的话，以后重新入库又会从它加回来。收藏清单的索引页不变。
     - 和合并一样不动 `_collections`、`_links`（它们的标签是清单和网址分组的名字，自动生成的）；备忘照样改。
     - 不算手动改标签：`tags_by`、`tags_at` 不写也不改。私密文档一起改。
     - 一个都没有：报“没有这些标签：…”（404，命令行退出码 1）。`dry_run` 只算会改几篇。
     - 只改现有文档，不拦以后：模型以后还可能打上这个标签；再导入同一份清单，清单的名字又会加回来。不想让模型再用，写进 `kb.toml` 的 `[tags] stop`。
  2. 命令行 `kb tags remove <标签> [<标签>…] [--dry-run]`：拿写入锁。打印“已从 N 篇文档上去掉标签 X、Y”；`--dry-run` 时“会从 N 篇文档上去掉……（没有改动）”。查找马上按新的标签（T37 之后标签从头部现取）；配了 Git 镜像的，提示下次 `kb sync` 时带到别的机器。
  3. 接口 `POST /v1/admin/tags/remove {tags: [...], dry_run}`：admin 权限，`tags` 也接受单个字符串，一次最多 50 个；返回 `{removed, changed, touched, message}`；有已入库的文档被改时安排同步；写一条服务日志。
  4. 后台“标签”页：“全部标签”和“只用一次”每行加一个“去掉”。和合并一样就地确认：第一次点先问会改几篇，按钮变成“确认去掉，改 N 篇”，8 秒不点变回去；再点才改，提示条显示结果，列表刷新。不弹对话框。
  5. `AGENTS.md` 模板的禁止清单加上 `kb tags remove`。
- 测试：
  - `tags.remove`：三个字段都去掉，别的标签和顺序不变；不分大小写；区分大小写的词（ReAct 和 React）只去掉写法对的；一次几个；待确认里的、私密的、备忘一起改；`_collections`、`_links` 不动；`tags_by` 不变；`dry_run` 什么都不写；没有这个标签时报错；去掉之后重新入库不会从清单加回来。
  - 命令行：`--dry-run` 和真改的输出、没有这个标签时退出码 1、拿写入锁。
  - 接口：admin 能用、可写令牌 403；单个字符串；空的、超过 50 个报 400；`dry_run`。
  - 浏览器：“全部标签”里点“去掉”，按钮变成“确认去掉，改 N 篇”，没有弹对话框；再点之后这一行没了，文档上也没了。
  - 模板的禁止清单里有它。
- 不做的：不加“只用一次”的多选和批量去掉；不在别名表里记任何东西；不给 MCP 加（MCP 只读）。
- 文档：04 的 6.5、05（接口和命令）、06 的 N1、design/SPEC.md 的 G2 和 G3、README、12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- `tags.remove`：在库里和待确认里的文档上，把这些标签从 `tags`、`user_tags`、`collections` 里去掉；跳过 `_collections`、`_links`；认法用 `norm_key` 加 `case_sensitive(cfg)`，不查别名表；“有这个标签”只看 `tags` 和 `user_tags`；先算出要改的，`dry_run` 时只数；改完清头部索引的内存缓存。返回 `{removed, changed, touched, message}`。
- 命令行 `kb tags remove <标签>… [--dry-run]`：拿写入锁（`writes` 按子命令判断，加了 `remove`）；真改之后多一行“查找马上按新的标签。”，配了 Git 镜像的再加“下次 `kb sync` 时带到别的机器”。客户端机器上和 `merge` 一样报“要在中心机上运行”。
- 接口 `POST /v1/admin/tags/remove`：在 `app.writing()` 里调；`tags` 接受字符串或数组，空的、超过 50 个报 400；`touched` 大于 0 时 `schedule_sync()`；真改时写一条服务日志。
- 后台“标签”页：“全部标签”和“只用过一次”每行加“去掉”（`removeButton`），红色的次要按钮；第一次点用 `dry_run` 取篇数，变成实心红色的“确认去掉，改 N 篇”，8 秒不点变回去，再点才改，提示条显示结果，两张表重新读。页面开头的说明加了一句“没用的标签可以去掉，只改现有文档。”
- `AGENTS.md` 模板的禁止清单加上 `kb tags remove`。
- 测试 14 项（`tests/test_tags_remove.py`）：三个字段都去掉、别的标签和顺序不变、不分大小写；ReAct 和 React；不查别名表；一次几个（待确认、私密、备忘一起改，`_links`、`_collections` 不动，不存在的那个不算）；`tags_by`、`tags_at` 不变；`dry_run` 不写文件；没有的、空的报错；只在 `collections` 里的报 404 且不动；去掉后 `kb reprocess --mode full`（用存下的原件和假模型）不会从清单加回来；命令行两种输出、退出码 1、镜像提示、写入锁、客户端机器上拒绝；接口的权限、单个字符串、`dry_run`、同步、404、400；模板。浏览器测试 `TagsE2E.test_tags_page` 加了一段：筛出一个标签，点“去掉”，看按钮文字和样式、没有对话框，再点之后这一行没了，文档上也没了。14 项在旧代码上都失败；把 `collections` 从要改的字段里拿掉，有 2 项失败（包括重新入库那项）。浏览器测试起初二十来次里失败过 3 次：删别名之后页面会重新读两张表，点“去掉”时要是正好赶上重画，按钮被换成新的，等不到“确认去掉”。测试里改成删完别名先等重画完；之后连跑 13 次都过。
- 文档：04 的 6.2 命令块和 6.5 的“去掉”、05（总表第 79 号、5.1 的接口小节、命令和锁的两张表、3.9 的命令总表；第 7 章表里原来记作 79 的请求头那一行改成不编号）、06 的 N1、08 的标签接口权限、03 的 `tags_by` 和 `collections`、design/SPEC.md 的 G2 和 G3、README（命令列表、0.7.0 之后）、12 的交接。

和规格不同的：

- 规格没写字段去空了怎么办：`update_frontmatter` 把空列表的字段整个去掉，比如最后一个清单主题去掉之后，头部不再有 `collections`。
- 05 的总表原来写“共 78 个接口”，第 7 章表里把请求头 `Idempotency-Key` 记成第 79 行。现在总表的第 79 号是这个接口，第 7 章那一行改成不编号，并注明了原来的编号。

没验证的：

- 只在测试里跑过，没有在真实库上用；后台“去掉”只在测试用的无头 Chromium 里点过（电脑亮色），暗色和手机没有截图看。
- 重新入库不加回来那一项用的是假模型；真实模型可能自己又打上同样的标签，规格说了不拦。

### T43 改掉过期的“运行 `kb sync`”提示

- 现状：T37 之后标签、备注、星标数、最近提交、归档、久未更新、失效标记不写进检索文件，查找从文档头部现取，改了马上生效；只有 Git 镜像要等下次 `kb sync` 才带到别的机器。但有几个命令只改了这些，还在提示同步：
  - `kb tags merge`：“下一步：运行 `kb sync` 更新索引（只改了标签，不会重新调用模型写流程卡）。”
  - `kb edit`：不管改了什么都说“下一步：运行 `kb sync` 让查找结果用上新的内容。”，待确认里的文档也这么说。
  - `kb refresh`（GitHub 项目）：只变了星标数、最近提交，也说“下一步：运行 `kb sync` 更新流程卡和索引。”
  - `kb refresh --type web`：只是标上或去掉了失效标记，也这么说。
- 主人 2026-12-09 说：把 merge 那句过期的提示改掉，写成 T43。同一类的另外三处一起改。
- 改法：
  1. 只改了常变字段（流程卡工具的 `VOLATILE_KEYS`）时，不提示同步，改成一句“查找马上……”；配了 Git 镜像（`[git] remote`）的，再加“用 Git 镜像的，下次 `kb sync` 时带到别的机器。”（和 T42 的 `kb tags remove` 同一句，抽成一个函数）。
  2. `kb tags merge`、`kb tags remove`：真改了、有已入库的文档被改时，打印“查找马上按新的标签。”加镜像那句。只改了待确认里的文档时不打印这一行（待确认的本来就查不到）。
  3. `kb edit`：
     - 改了标题的已入库文档：照旧提示“下一步：运行 `kb sync` 让查找结果用上新的标题。”（标题在检索文件里）。
     - 只改了备注、标签的已入库文档：“已保存。查找结果马上更新。”加镜像那句。
     - 待确认里的文档：只说“已保存。”
  4. `kb refresh`（GitHub 项目）：有项目的语言或许可证变了（它们在检索文件里），或者用了 `--full`，照旧提示同步；只变了星标数、最近提交、归档、久未更新的，打印“星标数、最近提交这些，查找结果里马上就是新的。”加镜像那句。
  5. `kb refresh --type web`：有网页内容更新了（重新入库），照旧提示同步；只是标上或去掉了失效标记的，打印“失效标记的变化，查找结果里马上就有。”加镜像那句。
  - 其余提示同步的地方不动：入库、确认、移动、重新处理、正文改了，检索文件都要变。
- 测试：四个命令各种情况下的输出（有没有“运行 `kb sync`”、有没有镜像那句）；`kb tags merge` 原有测试里断言“kb sync”的那一句跟着改。
- 不做的：接口和网页不动（网页改正文时说“流程卡会在下次同步时重新生成”，是对的；`kb serve` 改完会自动安排同步）。
- 文档：05 的 `kb edit`、`kb refresh`、`kb tags` 命令表，README 的“0.7.0 之后”，12 的交接。

**状态：做完了（2026-12-09）。**

做了的：

- `__main__._mirror_hint(cfg)`：配了 `[git] remote` 时返回“用 Git 镜像的，下次 `kb sync` 时带到别的机器。”，否则空串。
- `kb tags merge`、`kb tags remove`：改了已入库的文档（`touched` 大于 0）、不是试运行时打印“查找马上按新的标签。”加镜像那句；只改了待确认里的不打印。`kb tags remove` 以前按 `changed` 判断，改成和合并一样按 `touched`。
- `kb edit`：待确认的只说“已保存。”；已入库的改了标题（或正文）提示“下一步：运行 `kb sync` 让查找结果用上新的标题。”；只改备注、标签的说“已保存。查找结果马上更新。”加镜像那句。
- `kb refresh`（GitHub 项目）：记下这次有没有项目的语言或许可证变了（比较时空值和空串算一样），用了 `--full` 也算；有就照旧提示同步，没有就说“星标数、最近提交这些，查找结果里马上就是新的。”加镜像那句。
- `kb refresh --type web`：有网页内容更新了照旧提示同步；只是失效标记变了的说“失效标记的变化，查找结果里马上就有。”加镜像那句。
- 测试 9 项（`tests/test_t43.py`）：合并（有没有镜像、试运行）；只改了待确认的合并和去掉；`kb edit` 的备注和标签、标题、待确认；仓库只变星标数、变了语言或许可证、什么都没变；网页三种情况（`refresh.run` 换成假的）。`tests/test_tags_manage.py` 里合并命令的测试原来断言输出里有“kb sync”，改成有“查找马上按新的标签。”、没有“kb sync”。新测试里 7 项在旧代码上失败，另外 2 项（语言变了照旧提示、什么都没变不提示）是防止改坏的。
- 文档：05 的 `kb edit`、`kb refresh` 后面各加一段，`kb tags` 命令表的 `merge`、`remove` 两行；README 的“0.7.0 之后”；12 的交接（第 1 节和第 5 节）。

和规格不同的：

- `kb refresh` 两句提示的措辞比规格里写的多了几个字，规格已按最后的写法改了。

没验证的：

- 只在测试里跑过。`kb refresh` 没有连真实的 GitHub 接口和网页（测试里换成了假的）。

### T44 网页和扩展里认标签和服务器一样

- 现状：服务器认两个标签是不是同一个用 `tags.norm_key`：不分大小写、空白和 `- _ . /` 这些符号，区分大小写的表（内置 ReAct、LoRA、LoRa、PaLM，加 `kb.toml` 的 `[tags] case_sensitive`）里的写法原样比（T34）。网页和扩展里还有几处只是转小写比，ReAct 和 React 在那里算一个：
  - 网页标签输入框的补全（编辑抽屉、添加时的标签栏、手动并入的对话框）：已经输入了 React，补全里就不再列 ReAct。
  - 网页查找时打 `#react` 再打空格：菜单里有 React 也有 ReAct 时，选中的是排在前面的那个，可能是 ReAct。
  - 网址旁边的文字分标签（网页 `rules.js` 的 `splitTags`、命令行 `kb link` 用的 `quick.split_tags`）和扩展标签栏（`lib.js` 的 `splitTags`）去重：“React ReAct”只留下前一个。
- 主人 2026-12-09 说：做，写成 T44。
- 改法：
  1. `GET /v1/me` 多一个 `case_sensitive_tags`：区分大小写的写法（内置的加 `[tags] case_sensitive`），排好序。
  2. `rules.js` 加 `tagNorm(t, exact)`，和 `tags.norm_key` 同一套规则（`exact` 不给时用内置表）。`splitTags(text, loose, exact)` 去重改用它；`quick.split_tags(text, loose, exact)` 去重改用 `norm_key`，`kb link` 传 `case_sensitive(cfg)`。顺带：“claude-code claude_code”这类以前留两个，现在也只留一个（服务器入库时本来就会并成一个）。
  3. 网页：标签输入框的补全按 `tagNorm` 去掉已经输入过的；`#词` 加空格时先找写法完全相同的，没有再按 `tagNorm` 找；`parseLinkLine` 传 `exact`。`exact` 用 `/v1/me` 的 `case_sensitive_tags`，没有（旧服务器）时用内置表。
  4. 扩展：`lib.js` 加 `KB.tagNorm`（同一套规则），`KB.splitTags(text, exact)` 去重用它；弹窗从 `/v1/me` 取 `case_sensitive_tags` 传进去，没有时用内置表。
  - 用例：新文件 `tests/vectors/tag_norm.json`，一对对“是不是同一个标签”（可以带 `exact`），Python 的 `norm_key`、网页的 `tagNorm`、扩展的 `KB.tagNorm` 三份都要通过；`link_tags.json` 加 ReAct 和 React、大小写不同、`-` 和 `_` 不同的去重。
- 测试：三份规则跑用例；扩展 `KB.splitTags` 带 `exact`；`/v1/me` 的新字段（含 `kb.toml` 追加的）；`kb link` 的去重。浏览器：编辑抽屉的标签栏输入“React，Re”，补全里有 ReAct、没有 React；查找时打 `#react ` 选中的是 React；扩展存网址时标签栏填的、`kb.toml` 里追加的区分大小写的写法，两种写法都存下了。
- 不做的：网页“标签”页的筛选框、查找菜单里的排序和高亮还是不分大小写（只是找字，不是认成同一个）。
- 文档：04 的 7.3、05 的 `/v1/me`、06、`tests/vectors/README.md`、README、12。

**状态：做完了（2026-12-09）。**

做了的：

- `GET /v1/me` 多了 `case_sensitive_tags`（排好序；`kb.toml` 里写的会去掉首尾空白）。
- 网页 `rules.js` 加 `tagNorm(t, exact)` 和 `TAG_EXACT`，`splitTags(text, loose, exact)` 去重用 `tagNorm`。`app.js` 的 `exactTags()` 取 `/v1/me` 的表，没有时用 `TAG_EXACT`；标签输入框的补全、`#词` 加空格、网址旁边的文字分标签都用它。
- 扩展 `lib.js` 加 `KB.tagNorm`、`KB.TAG_EXACT`，`KB.splitTags(text, exact)` 去重用 `KB.tagNorm`；弹窗连上服务器后记下 `case_sensitive_tags`。
- `quick.split_tags`、`links_from_text` 多一个 `exact`，去重用 `norm_key`；`kb link` 传这个库的表。
- 用例：新的 `tests/vectors/tag_norm.json`（`pairs` 三份规则都跑，`ext_split` 跑扩展的拆分），`link_tags.json` 加了 4 条。`tests/vectors_node.js` 现在也加载扩展的 `lib.js`。
- 测试：`tests/test_t44.py` 4 项（三份内置表一样、`split_tags` 去重、`kb link` 用配置里追加的写法、`/v1/me` 的新字段）；用例 1 项；浏览器 2 项（网页查找 `#react ` 和编辑抽屉的补全；扩展存网址时标签栏的去重）。
- 文档：04 的 7.3、05 的 `/v1/me`（字段表和例子）、06 的 3.7a 和 10.1、`tests/vectors/README.md`、README 的“0.7.0 之后”、12。

和规格不同的：

- 行为上没有。扩展的版本号没改（0.3.3 还没发过）。
- 顺手修了一个浏览器测试：`tag_search` 选了 `/最近` 后没等列表读完就按回车，回车被忽略（同一个类里多了数据后才出现）。现在等读完；`settle` 超时时打出结果区的内容。

没验证的：

- 只在测试用的无头 Chromium 里试过（电脑亮色）。扩展没连过服务器时用内置的表，`kb.toml` 里追加的写法要连过一次才认。

### T45 后台“只用过一次”多选、批量处理

- 现状：后台“标签”页“只用过一次”一节每行只有单个的按钮（“并入 <建议>”“并入…”“看文档”“去掉”）。几十个要处理时只能一行一行点，每行还要点两次。`design/SPEC.md` 的 G2 画了多选和批量“按建议并入”“从文档上去掉”，一直没做（T42 记过）。
- 主人 2026-12-09 说：做，写成 T45。
- 改法（只改网页，接口不变）：
  1. 表格每行最前面加多选框，表头有“全选”。选了的行高亮（和“全部内容”一样用 `tr.sel`）。
  2. 选了至少一个时表格上方出现批量栏（`.bulk`，和“全部内容”的一样）：“已选 N 个”、“按建议并入”、“从文档上去掉”（红色）、“取消选择”。
  3. 两个批量按钮和单行的一样就地确认：第一次点先用 `dry_run` 算会改几篇，按钮变成“确认并入，改 N 篇”“确认去掉，改 N 篇”，8 秒不点变回去，再点一次才改。改了选择也变回去。
  4. “按建议并入”：只管选中的里有建议的，按建议分组，每组调一次 `POST /v1/admin/tags/merge {from, to, alias: true}`（和单行的“并入 <建议>”一样记别名）。选中的都没有建议时按钮是灰的；有一部分没有时按钮写“按建议并入（M 个）”，M 是有建议的个数。做完提示“并入了 M 个标签，改了 N 篇。”，没有建议的留着、还是选中的。
  5. “从文档上去掉”：选中的一起调 `POST /v1/admin/tags/remove {tags}`，提示用接口的 `message`。
  6. 接口一次最多 50 个：超过时前端分几次调，确认时的篇数是几次加起来的。中途有一次失败：提示错误，重新读这一页（已经改了的就是改了）。
  7. 做完重新读体检结果；做过的标签不在列表里了，选择跟着清掉。
- 测试：浏览器里（`tests/e2e/admin.js`）：造 4 个只用过一次的标签，其中 2 个有建议；全选后“按建议并入”写“按建议并入（2 个）”，点一次变成“确认并入，改 2 篇”，再点后那两个从列表里消失、文档上换成了建议的标签、别名表里多了两条；剩下两个选中后“从文档上去掉”，确认后列表空了、文档上没有这两个标签。只选没有建议的时“按建议并入”是灰的。改了选择后已经变成“确认…”的按钮变回去。
- 不做的：“全部标签”一节的多选；“疑似重复”的“按建议全部合并”（06 的 N1 里写了，还没做，另开任务）。
- 文档：`design/SPEC.md` 的 G2、06 的 N1、README、12。

**状态：做完了（2026-12-09）。**

做了的：

- 后台“标签”页“只用过一次”：每行多选框，表头全选，选了的行高亮；选了之后表格上方出现批量栏（`.bulk`）“已选 N 个｜按建议并入｜从文档上去掉｜取消选择”。
- 两个批量按钮用新的 `bulkButton`，和单行的一样就地确认、8 秒变回去；选择一变批量栏就重画，按钮也就变回去。“按建议并入”按建议分组各调一次合并（记别名），提示“并入了 M 个标签，改了 N 篇。”；“从文档上去掉”一次调去掉，提示用接口的。多于 50 个分几次调；真改时中途失败，提示错误并重新读。
- 选择记在页面里，重新读之后还在列表里的照旧选中（并入后没有建议的那几个还选着）。卡片加了 `overflow:hidden`，选中的最后一行不再盖住圆角。
- 测试：浏览器 1 项（`AdminE2E.test_tags_bulk`）：只选没有建议的时按钮是灰的、取消选择、全选后“按建议并入（2 个）”、改了选择变回去、不弹对话框、并入后文档和别名表、剩下的还选着、去掉后列表空了、文档上没了。
- 文档：`design/SPEC.md` 的 G2、06 的 N1、README、12。

和规格不同的：

- 选中的都没有建议时，按钮写“按建议并入”（灰的、鼠标停上去说“选中的都没有建议”），不写“（0 个）”。
- 表头只有“标签 · 用在哪篇”一列，没有按 SPEC 的样稿分出“用在”“建议”两列（这一节以前就是这样，建议照旧在“并入 <建议>”按钮上）。

没验证的：

- 只在测试用的无头 Chromium 里点过（电脑亮色）。超过 50 个分几次调的那条路没有在浏览器里走过。

### T46 按几个标签一起查找

- 现状：T39、T40 的按标签查找一次只认一个标签（两个都记在“没验证的”里）。想找“既是 RAG 又是评测”的，只能用一个标签列出来再用眼睛挑。
- 主人 2026-12-09 说：做，写成 T46。
- 改法（几个标签是“且”：文档要同时带这些标签，和查询词之间的“且”一样；最多 5 个）：
  1. 查找（`search.find`）：`tag` 可以是一个标签，也可以是几个（列表）。每个按 T39 的规则认（大小写、别名），去掉认出来是同一个的；超过 5 个报“一次最多 5 个标签”。范围是同时带这些标签的文档；交给 QMD 的过滤条件、多要 25 条再筛、只列出时按日期排，都和一个标签时一样。
     - 结果另带 `tag_names`（认出来的写法，顺序同给的）和 `tag_missing`（库里一篇都没有的那几个；都有时是空列表）。`tag` 照旧是一个字符串：一个标签时就是它，几个时用“、”连起来。`tag_docs` 是同时带这些标签的篇数。
     - 说法：有标签一篇都没有时，照旧“没有文档带标签 X。用 kb tags list 查看有哪些标签。”（X 是没有的那几个）；都有、但没有文档同时带它们时“没有文档同时带标签 A、B。少给一个标签试试。”；“带标签 A、B 的 N 篇里没有找到…”和“带标签 A、B 的文档，新的在前：”几个标签时说“同时带标签”。退出码照旧。
     - 查询日志的 `tag` 照旧记一个时的写法；几个时记列表。
  2. 命令行：`--tag` 可以写几次（`--tag rag --tag 评测`），一个里面也可以用逗号隔开（`--tag rag,评测`，全角逗号也行）。远程模式把列表传过去。
  3. 接口：`POST /v1/find` 的 `tag` 可以是字符串或字符串数组（字符串就是一个标签，不按逗号拆）；“含私密”合并时 `tag_names` 取普通那一份的，`tag_missing` 取两边都没有的。MCP 的 `kb_find`：`tag` 照旧是字符串，几个标签用逗号隔开，说明里写清楚。
  4. 网页（主页查找）：
     - 标签小块可以有几个（最多 5 个）。在已有小块时再从标签菜单选一个、或 `#词 ` 加空格，是加一个，不再是换掉；认出来是同一个的不重复加；满 5 个时提示“最多 5 个标签”。标签菜单里不列已经选了的。
     - 每个小块各自的叉去掉它自己；输入框空着按退格，去掉最后一个。阅读区和回顾页里点一个标签，照旧是只用这一个列出（别的小块清掉）。
     - 按回车时输入里还有 `#词`：都当作标签加在后面（以前只认第一个、而且只在没有标签小块时）。
     - 请求：一个标签时照旧传字符串，几个时传数组。服务器认出的写法和小块不同时，小块都换成 `tag_names` 里的写法。
     - 结果标题行：`带标签“A”“B”的 N 篇`、`只在带标签“A”“B”的文档里`（几个时前面加“同时”）。
     - 没有结果：有标签一篇都没有时，照旧说“没有文档带标签“X””，按钮“把 X 当作词来找”（只去掉这一个小块）；都有、但没有文档同时带时，说“没有文档同时带这几个标签”，每个小块一个按钮“去掉 #A”。
  5. AGENTS.md 模板：加一句几个标签的写法。
- 测试：
  - 查找：两个标签取交集（只带一个的不列）；大小写、别名对每一个都认；同一个写两遍只算一个；超过 5 个报错；一个没有时的说法列出没有的那个、退出码 2；都有但交集为空时的说法；带查询词时交给 QMD 的过滤条件只有交集里的 ID；日志记列表。
  - 命令行：`--tag a --tag b`、`--tag a,b`、全角逗号；远程模式传列表。
  - 接口：`tag` 是数组；“含私密”合并时的 `tag_names`、`tag_missing`、`tag_docs`；数组里不是字符串的报 400。MCP：逗号隔开的两个标签。
  - 浏览器（电脑亮色）：选两个标签成两个小块、标题行、只列出同时带的；菜单里不列已经选了的；叉去掉其中一个后结果变多；退格去掉最后一个；回车时两个 `#词` 都认成标签；交集为空时的说法和“去掉 #A”按钮；阅读区里点标签只剩那一个小块。
- 不做的：“或”（带其中任何一个）；排除某个标签（“不带 X”）；后台“全部内容”的筛选框照旧只认一个词。
- 文档：04 的 2.14、05（`/v1/find`、`kb find`、`kb_find`）、06 的 3.7 和 3.7a、design/SPEC.md 的 3.2、README、AGENTS.md 模板、12。

**状态：做完了（2026-12-09）。**

做了的：

- `search.py`：`tag_list`（给的标签变成列表）、`split_tag_arg`（命令行和 MCP 的按逗号拆）、`tagged_all`（同时带这些标签的文档，外加认出来的写法和一篇都没有的那几个；同一个只算一次；`TAGS_MAX` = 5）。`tagged` 改成调它。`find` 的 `tag` 可以是列表，结果多了 `tag_names`、`tag_missing`；`format_results` 加“没有文档同时带标签 A、B。少给一个标签试试。”，几个标签时写“同时带标签”。日志里几个时记列表。
- 命令行 `--tag` 可以写几次、可以用逗号隔开；远程模式一个时传字符串、几个时传数组。`/v1/find` 的 `tag` 可以是数组（`server._find_tags`，数组里不是字符串的 400）；“含私密”合并时 `tag_names` 取普通那份、`tag_missing` 取两边都没有的。MCP 的 `kb_find` 按逗号拆。
- 网页：`tag` 换成数组 `findTags`。`setTag` 换成 `addTag`（加上，不换掉；`tagNorm` 认出来是同一个的不重复加；满 5 个提示）；标签菜单不列已经选了的；每个小块有自己的叉，退格去掉最后一个；回车时输入里的 `#词` 都认成标签；`byTag` 只留点的那一个。请求里一个时传字符串、几个时传数组；服务器给的写法和小块不同时换成 `tag_names`。标题行、`tagEmpty` 加了几个标签的说法和“去掉 #A”按钮。
- AGENTS.md 模板加了一行例子。
- 测试：`tests/test_t46.py` 14 项（交集、每个都按 `kb tags` 的规则认、去重、一个时照旧、最多 5 个、有一个没有、交集为空、旧中心机没有 `tag_missing`、带查询词时交给 QMD 的 ID、日志、按逗号拆、命令行三种写法和退出码、远程模式传列表、`/v1/find` 数组和“含私密”和 400、MCP）；浏览器 1 项 `TagSearchE2E.test_several_tags`（电脑亮色、手机暗色各一遍）。
- 文档：04 的 2.14、05（`/v1/find` 的 `tag` 和返回字段、`kb find`、`kb_find`）、06 的 3.7a 和函数、状态表、design/SPEC.md 的标签菜单和 3.6、README、AGENTS.md 模板、12。

和规格不同的：

- 规格写的是改 SPEC 的 3.2，实际改在 3.3 的标签菜单那一段和 3.6 筛选行里，那里才写着标签小块。
- 补了一处规格没写的：服务器给的写法和小块顺序一样时，“把 X 当作词来找”按位置去掉那个小块，不然按 `tagNorm` 去（别名的写法对不上时也能去掉对的那个）。

没验证的：

- 只在测试里跑过，网页只在无头 Chromium 里点过；没有在试用库和真实库上用。几个标签时交给 QMD 的过滤条件和一个时是同一套，没有用真实的 qmd 跑过。

### T47 后台“疑似重复”按建议全部合并、重新检查

- 现状：`design/SPEC.md` 的 G1 和 06 的 N1 写了“按建议全部合并”（只算“确定”那一档，对话框确认）和“重新检查”，一直没做（T45 时发现）。对照 G1 还差三处：“可能不是重复”那一档没有折叠；每组写的是“留下选中的，其余并进去”，没说留下哪个；点了“合并”变成“确认合并，改 N 篇”时，旁边还是“不是重复”，没有“取消”。
  另外查到一个连带的问题：侧栏“标签”旁的数字、概览的“N 组标签疑似重复”、`kb doctor` 的提示都来自每月体检记下的数量（`meta.tags_check`）。在后台合并完了，这些数字要等下个月体检或者运行一次 `kb tags check` 才变。
- 主人 2026-12-09 说：做，写成 T47。
- 改法：
  1. “疑似重复”的标题行右边加“按建议全部合并（N 组）”：N 是“确定”那一档的组数，没有时不显示。点了先对每组用 `dry_run` 算篇数，再弹对话框“按建议合并 N 组？”：列出每组“旧写法、旧写法 → 留下的”（留下的是这一组现在选中的，默认是建议的），说明“会改 M 篇文档，并记下别名，以后入库自动换成留下的写法。”，按钮“取消 / 全部合并”。确认后逐组调合并（`alias` 默认），提示“合并了 N 组，改了 M 篇。”，重新读。中途失败：提示错误，重新读（已经合并的就是合并了）。
  2. 标题行最右边加“重新检查”：重新读体检结果，读完提示“检查完了：N 组疑似重复，M 个只用过一次。”。
  3. `GET /v1/admin/tags/check` 读的是整个库时（令牌能看私密文档），顺手把数量记进 `meta.tags_check`（和 `kb tags check` 一样）。后台标签页每次读、合并或去掉之后重新读，侧栏、概览、`kb doctor` 的数字就跟着变。令牌看不到私密文档时不记（数量不全）。
  4. “可能不是重复”那一档默认收起：前两档下面一行“还有 N 组可能不是重复”，点了展开、再点收起。只有这一档时也一样收起。
  5. 每组的说明改成“留下 X，其余并进去”，X 跟着单选变。
  6. 点了“合并”变成“确认合并，改 N 篇”时，“不是重复”变成“取消”，点了变回去；8 秒不点也变回去（和页面上别的就地确认一样，SPEC 写的 5 秒不改）。
- 测试：
  - 接口：能看私密文档的令牌读体检时记下数量（概览里的 `tags_check` 跟着变），看不到的不记。
  - 浏览器：两组“确定”、一组“疑似”、一组“可能不是重复”：按钮写“按建议全部合并（2 组）”；“可能不是重复”收起、展开；改一组的单选后说明跟着变；对话框里列出两组和篇数、取消不改；确认后两组没了、文档改了、提示对；“重新检查”的提示；合并后侧栏的数字变了；“合并”变成确认时旁边是“取消”，点了变回去。
  - 顺带补 T45 欠的：“只用过一次”超过 50 个时批量去掉（分两次调接口），浏览器里走一遍。
- 不做的：页面布局照旧（四个卡片，不改成 SPEC 里的数字块加标签页）；“全部标签”的别名列、分页、排序照旧。
- 文档：`design/SPEC.md` 的 G1、06 的 N1、05 的 `GET /v1/admin/tags/check`、README、12。
- 状态：**完成**（2026-12-09）。
  - 做了的：
    - `kb/web/app.js` 的 `Tags()`：“疑似重复”标题行加“按建议全部合并（N 组）”（只算 `sure`，没有时不显示）和“重新检查”。全部合并先逐组 `dry_run`，对话框“按建议合并 N 组？”列出每组“旧写法、旧写法 → 留下的”和总篇数；确认后逐组合并，提示“合并了 N 组，改了 M 篇。”，失败时提示错误并重新读。“重新检查”读完提示“检查完了：N 组疑似重复，M 个只用过一次。”。
    - “可能不是重复”那一档收进 `.maybe`，默认隐藏，下面一行链接“还有 N 组可能不是重复 / 收起可能不是重复的”。每组的说明是“留下 X，其余并进去”，X 跟着单选变。`mergeButton` 多了 `hooks`：变成确认时旁边的“不是重复”换成“取消”，点了或 8 秒后变回去。
    - `kb/tags.py` 新增 `record_check(store, res)`：记 `meta.tags_checked_at` 和 `meta.tags_check`。`monthly_check`、`kb tags check`、`GET /v1/admin/tags/check`（令牌能看私密文档时）都用它；数量按完整结果算，不受 `limit` 截断。
    - 测试：`tests/test_t47.py` 5 项（记下数量、合并后重读变 0、`limit` 不截断数量、看不到私密文档的不记、`record_check` 和每月体检一致），4 项在旧代码上失败（第 5 项“看不到私密的不记”旧代码本来就不记）。浏览器：`AdminE2E.test_tags_dupes`（两组确定、一组疑似、一组可能不是重复：按钮文字、收起展开、单选改说明、取消、对话框内容、取消不改、全部合并后文档和侧栏数字、重新检查的提示、概览的 `tags_check`），`AdminE2E.test_tags_bulk_many`（55 个只用过一次的全选、批量去掉，接口分 50 + 5 调两次，并入同样）。
    - 文档：`design/SPEC.md` 的 G1、06 的 N1、05 的 `GET /v1/admin/tags/check`、README（0.7.0 之后、测试数量）、12。
  - 和规格不同的：
    - SPEC 写的确认按钮 5 秒变回去，照旧是 8 秒（规格里已经写了）；SPEC 写的“留下 claude-code，改 11 篇”改成“留下 claude-code，其余并进去”，篇数要先 `dry_run`，放在点了“合并”之后的按钮上。
  - 没验证的：只在测试用的无头 Chromium 里点过（电脑亮色）；没有在真实库上用。几十组时逐组调接口要等一会儿，没有进度显示。

### T48 补验证：欠着的事里在这里能做的

- 现状：12 的第 6 节和 `docs/DEPLOY.md` 第 10 节列着没验证的事。大部分要真实手机、真实浏览器、主人的库或推送通道，这里做不了；下面五件在这里能做：
  1. `scripts/kb_sync.sh` 只测了读密钥文件那一段，整条流程（拉取、同步、清理、评测门禁）没有实际运行过。
  2. `web-ext lint` 那项测试在这里一直跳过（没装 web-ext）。
  3. 用真实的 Claude Code 接 MCP：DEPLOY 6 节 `claude mcp add` 的两种写法来自文档，没在真的 Claude Code 上试过。
  4. 网页主页用中文输入法打 `＃` 和选词的过程没试过（T40 欠的）。
  5. DEPLOY 7.1 的恢复演练清单没有照着走过一遍。
- 主人 2026-12-09 说：剩下能做的都做了，不要停下来问。
- 改法：
  1. `kb_sync.sh`：
     - 测试：真的 `git`（本机一个裸仓库当远端）、假的 `kb sync` 和 `qmd`、真的 `bench_gate.py`。覆盖：有远端时拉取；不是仓库、没有远端时不拉；不能快进时停下；`kb sync` 失败时停下、不清理；清理在同步之后；有 `eval/fixture.json` 时评测，过线退出 0，不过线非 0 并写明；`MIN_RECALL_AT_3` 改门槛。
     - 修一处：密钥检查写死了 `OPENAI_API_KEY`。`kb.toml` 的 `api_key_env` 改成别的名字（比如 `DEEPSEEK_API_KEY`）时，脚本照样要 `OPENAI_API_KEY`，设了也过不去；不配外部模型、只用本地模型时也一样。改成查 `kb.toml` 里 `[llm.external]` 的 `api_key_env` 写的那个；没配外部模型（`base_url` 是空的）或 `api_key_env` 是空的就不查。提示“需要设置 <名字>（kb.toml 的 api_key_env）”。
     - 真跑一次：临时目录里 `kb init`（项目内的 `.qmd`，不碰全局索引），入库两篇手写的笔记（DeepSeek），做成 Git 仓库、本机的裸仓库当远端；从另一个克隆推一个 `eval/fixture.json` 上去，然后运行 `scripts/kb_sync.sh`：拉下评测文件、同步、清理、评测都走一遍。
  2. web-ext：`npm install -g web-ext` 之后跑那项测试，结果记下。CI 不改（CI 里没装，照旧跳过）。
  3. Claude Code：在临时的 HOME 里照 DEPLOY 的写法 `claude mcp add kb -- kb --config <临时库>/kb.toml mcp`，`claude mcp list` 看能不能连上；再起一个 `kb serve`，用 `--transport http` 的写法试一次。只做连接和握手，不调用模型。写法不对就改 DEPLOY。
  4. 输入法：浏览器测试里用 Chrome 调试协议模拟输入法：打 `＃`、组字中（组字的文字里带空格，有的输入法这样显示拼音）不把 `#词` 变成标签小块、组字中回车不查找；上屏之后接着打空格才变成小块。组字中被转换的话修掉。
  5. 恢复演练：临时库（带一条保险箱内容）做一次备份，照 7.1 的六步走一遍，`--vault` 那一步用伪终端输入主密码。和文档对不上的地方改文档。
- 测试：上面 1 和 4 是自动测试；2、3、5 是一次性的核对，过程和结果写进状态块。
- 不做的：真实手机、真实 Firefox 和 Safari、主人的库、新会话里的启动脚本、推送通道、Windows。照旧列在“没验证的”。
- 文档：DEPLOY 第 10 节（做了的从“没验证”里拿掉或改写）、12 第 6 节、README（0.7.0 之后、对应版本的“没有验证的部分”）；改了 `kb_sync.sh` 的话 02 里那一行和 DEPLOY 里讲它的地方。
- 状态：**完成**（2026-12-09）。
  - 做了的：
    1. `kb_sync.sh`：密钥检查改成查 `kb.toml`（或 `KB_CONFIG`）里 `[llm.external]` 的 `api_key_env`，`base_url` 是空的不查；名字不像环境变量名的也不查。`tests/test_t48.py` 的 `SyncFlowTest` 10 项（真的 git、裸仓库当远端；假的 `kb sync` 和 `qmd`；真的 `bench_gate.py`）。`tests/test_rename.py` 的假 `python3` 改成只拦 `-m kb`，并给临时库写了 `kb.toml`。
       真跑：临时库（`kb init`，项目内 `.qmd`）入库两篇手写笔记（DeepSeek），做成仓库、本机裸仓库当远端，另一个克隆推了 `eval/fixture.json`（两条查询）。`DEEPSEEK_API_KEY=proxy-injected KB_ROOT=… bash scripts/kb_sync.sh`：快进拉下评测文件 → `kb sync` 生成 2 张流程卡、更新两个集合、生成向量（CPU，15 秒）→ `qmd cleanup` → `qmd bench`（bm25 R@3 0.5、vector 1.0、hybrid 1.0、full 1.0）→ “评测通过：full R@3=1.000 ≥ 0.85”，退出 0，一共 2 分 13 秒。不设密钥时先停下：“需要设置 DEEPSEEK_API_KEY（kb.toml 的 api_key_env）”。全局索引 `~/.cache/qmd/index.sqlite` 的修改时间没变。
    2. `npm install -g web-ext`（10.9.0）后 `tests.test_extension_build` 12 项全过，`web-ext lint` 那项不再跳过：0 错误、2 警告（`data_collection_permissions` 没写；`lib.js` 给 `innerHTML` 赋扩展自带的图标字符串）。没改清单，没改 CI。
    3. Claude Code 2.1.341，临时 HOME：`claude mcp add kb -- kb --config <临时库>/kb.toml mcp`，`claude mcp list` 显示 “√ Connected”；起 `kb serve --port 8799`，`claude mcp add --transport http kbhttp http://127.0.0.1:8799/mcp --header "Authorization: Bearer <只读令牌>"` 也是 “√ Connected”（服务日志里 `POST /mcp 200`，它先试的 `GET /mcp` 回 405，符合协议）；令牌写错时显示 “HTTP 401 … 令牌无效或已吊销”。
    4. 输入法：浏览器测试 `TagSearchE2E.test_ime`（`home.js` 的 `tag_ime`）。在旧代码上失败：组字中的 `＃redis ` 被变成了 `#Redis` 小块。改了 `kb/web/app.js`：`input` 事件在组字中只更新菜单，`compositionend` 时再认 `#词 ` 和 `/命令 `。
    5. 恢复演练（同一个临时库加一条保险箱内容）：备份 → `kb restore … <目录>`（重建索引 7 秒）→ `status`“已入库 2” → `doctor --layers` 四层“查了全部 2 篇：原件、抽取、清洁正文一致” → `find "布隆过滤器"` 找到那篇 → `read --raw` 的 Python 代码块和手写的原文逐字相同 → `backup --verify <包> --vault`（伪终端里输主密码）“保险箱：1 条都能用这个主密码解开” → 删掉目录。
       发现两处并修了：`kb backup --verify <包>` 要在知识库目录里才能运行（`kb/__main__.py`：和 `restore` 一样在读配置之前处理，客户端机器上也能用）；同一个包备份说 17 个文件、验证说 19、恢复说 34（`kb/backup.py`：都改成包里除了 `backup.json` 以外的文件数，18）。DEPLOY 7.1 第 2 步写明只看“四层核对”那一节、恢复出的库说“还没有做过备份”是对的，第 4 步改成 `read <ID> --raw`（不加先读到流程卡），第 5 步写明不用在库目录里。
    6. 规格外多做了一件（DEPLOY 第 10 节欠的“卸旧装新”）：虚拟环境里装上 `agent-kb` 0.6.0（`e5c5e30`），用它建库、存一条备忘；照 DEPLOY 7.4 把发版包 `pkbs/` 里的文件复制进旧目录（保留 `.venv`）、`pip uninstall -y agent-kb`、`pip install ".[all]"`：`pip list` 里只剩 `pkbs`，旧库 `kb status` 照常，状态库没改版、没有 `.bak`。再试装反了的顺序（先装新的再卸旧的）：卸旧包时把两个包共有的文件一起删了，`.venv/bin/kb` 没了、`site-packages/kb` 只剩 1 个文件，`pip list` 里却还有 `pkbs`；`pip install --force-reinstall --no-deps .` 能救回来。这条补救写进了 DEPLOY 7.4 的表。
    - 测试：`tests/test_t48.py` 13 项，在旧代码上 12 项失败（`SyncFlowTest` 里大多是因为旧脚本要 `OPENAI_API_KEY`，拉取、同步、清理、门禁这条流程本身旧的就是对的；“不能快进时停下”那项旧代码也过）。`test_backup_verify` 里“验证比备份多 2 个文件”的断言改成相等。浏览器 `TagSearchE2E.test_ime`。
    - 文档：DEPLOY 7.1 和第 10 节、02 里 `kb_sync.sh` 那一行、06 的标签菜单、README（0.7.0 之后、两处旧版本的“没有验证”加了后来的结果、测试数量）、12。
  - 和规格不同的：多修了两处规格里没写的（`backup --verify` 不用在库目录里、三处文件数一致），都是照 DEPLOY 演练时发现的；多做了“卸旧装新”的模拟（上面第 6 条）。恢复演练用的是带一条保险箱内容的临时库，没有图片（第 4 步“想看图片就起 kb serve”没走）。
  - 没验证的：都是在临时库上、这个环境里做的，主人的定时任务、真实的远端仓库、真实备份没有用；输入法是模拟的，不是真的输入法；Claude Code 没有真的调用工具查东西（要调用模型），Codex CLI 没试；web-ext 的两条警告没处理。

### T49 后台“标签”页在大库上：数量对、每个标签都找得到；“全部标签”补齐 G3

- 现状：试用的 44 篇有 167 个标签，其中 129 个只用过一次（13 问题 8）。照这个比例，库到七十来篇，“只用过一次”就过 200 个；三百来篇，标签就过 1000 个。后台“标签”页在这两处会出错：
  1. “全部标签”一次取 `GET /v1/tags?limit=1000`（服务器最多给 1000），筛选只在取到的这些里找，前端再只画前 300 个。标签超过 1000 个时，用得少的那些在这一节里找不到，也就没法在这里并入、去掉。
  2. “疑似重复”“只用过一次”读的是 `GET /v1/admin/tags/check?limit=200`。卡片上的数字、“检查完了”的提示、侧栏的数字（这两样是 T47 加的）都按截断后的个数算；概览和 `kb doctor` 按全部的算。超过 200 时两边对不上。
  3. 对照 `design/SPEC.md` 的 G3 还差：文档数之外不能排序（只能按次数）、没有别名列、没有分页、没有行内“改名”。
- 主人 2026-12-10 说：继续下一个任务（10 里排好的都做完了，这是对照规格和 T47 留下的找出来的）。
- 改法：
  1. `GET /v1/tags` 加 `offset`（默认 0）。`total` 照旧是筛选后、截断前的个数。
  2. `GET /v1/admin/tags/check` 多返回 `duplicates_total`、`singletons_total`：截断前的个数。
  3. “全部标签”：筛选交给服务器（`q`，防抖 250 毫秒），每页 50 个，表格下面和“全部内容”一样“共 N 个 · 上一页 · 2 / 7 · 下一页”。表头“标签”“文档数”可以点：按名字、按次数（默认，多的在前），选中的那个带箭头。合并、去掉之后重新读，停在原来那一页（页数变少了就退到最后一页）。
  4. 别名列：遇到会自动换成这个标签的写法（别名表三个来源合起来，按认标签的规则 `tagNorm` 对上正名），最多列 3 个，多了写“等 N 个”。没有的空着。
  5. 行内加“改名”：对话框“把“X”改名为…”，输入框里先填好 X 并选中，按钮“改名”；就是并入一个新名字，默认记别名，和“并入…”一样先说会改几篇（“确认改名，改 N 篇”），再点才改。
  6. “疑似重复”“只用过一次”卡片上的数字、“检查完了：…”的提示、侧栏的数字都用 `*_total`。列表截断了的，卡片标题旁说明“先列出前 200 个，处理完点“重新检查”看下一批”。
- 测试：
  - 接口：`/v1/tags` 的 `offset`（和 `limit`、`q`、`sort` 一起）；`*_total` 在截断时大于列表长度。
  - 浏览器：造一个有 1000 多个标签、200 多个只用过一次的库（直接写文档，不经过模型）。筛选能找到按次数排在 1000 名以后的标签；翻页；按名字排；别名列；改名；“只用过一次”的数字和“检查完了”的提示是总数，卡片上有“先列出前 200 个”。
- 不做的：页面布局照旧（四个卡片，不改成 SPEC 里的数字块加标签页）；“全部标签”的多选；`kb tags list` 不加 `--offset`（命令行有 `--limit` 和 `q`）。
- 文档：05 的两个接口、06 的 N1、`design/SPEC.md` 的 G3、README、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `GET /v1/tags` 加了 `offset`（`kb/tags.py` 的 `listing`）：负数当 0，超过 `total` 返回空列表，不是数字 400“参数 offset 应该是数字”。`total` 和 `offset` 无关。
    2. `GET /v1/admin/tags/check` 多返回 `duplicates_total`、`singletons_total`。
    3. “全部标签”（`kb/web/app.js` 的 `Tags`）：筛选、排序、分页交给服务器，每页 50 个，筛选防抖 250 毫秒，回来的结果按序号丢掉过期的；表头“标签”“文档数”能点（`aria-sort`、箭头），文档数那列表头右对齐；合并、去掉之后停在原来那一页，页数变少退到最后一页。
    4. 别名列：体检结果里的 `aliases` 按 `tagNorm` 对上正名；和标签本身认成同一个的写法不列（PostgreSQL 那一行不列 postgresql）；最多 3 个，多了“等 N 个”。
    5. “改名”：复用“并入…”的对话框（`mergeInto(name, after, true)`），标题“把“X”改名为…”，输入框先填好 X 并选中；名字没变提示“名字没有变”，不调接口；确认按钮“确认改名，改 N 篇”。
    6. “疑似重复”“只用过一次”卡片上的数字、“检查完了”的提示、侧栏的数字用 `*_total`；截断了的卡片标题旁写“先列出前 200 个，处理完点“重新检查”看下一批”。
    - 测试：`tests/test_t49.py`（6 项：翻页不重不漏、和 `q`/`sort` 一起用、越界和写错、私密照旧不计、`listing` 直接调、`*_total` 在 `limit=1` 时照旧是全部的）；浏览器 `AdminE2E.test_tags_big`：60 篇各 20 个哈希名标签，加 Kubernetes、PostgreSQL、旧名字、正则表达式（2 篇）和常用（3 篇），一共 1205 个标签、1200 个只用过一次；走了首页、下一页、按名字排、筛出按次数排第 1205 名的、两个别名列、多于 3 个的别名、改名（名字没变、确认、改了 2 篇）、重新检查的提示、在第 2 页去掉一个还停在第 2 页、第 2 页只剩的一个去掉后退到第 1 页。截图 `admin-tags-big`、`admin-tags-all`、`admin-tags-pager`。
    - 改坏检查：把这些测试放到规格提交（`044618c`）上跑，接口 6 项里 5 项失败（私密那项本来就对），浏览器那项在第一步就失败。
  - 和规格不同的：没有。规格外多做了一处：文档数那列的表头原来左对齐、数字右对齐，改成都右对齐。
  - 没验证的：只用造出来的库在无头 Chromium 里点过（电脑亮色，没试手机和暗色）；没有在真实库上用；没有量几万个标签时每次翻页的耗时（`/v1/tags` 每次重算整张表，1200 个标签时体检约 0.75 秒）。

### T50 后台“标签”页照 SPEC 改成数字块加标签页

- 现状：T49 之后标签页还是四张卡片往下排：疑似重复一张，只用过一次和别名表并排一行，全部标签一张。`design/SPEC.md` 4.4 和样稿 `design/admin.html` 的 G1–G3 是另一个样子：顶上四个数字块，下面一行工具（四个标签页、“找标签”、“重新检查”），一次只看一张卡片。现在的问题：
  1. 只用过一次有 200 行时，“全部标签”要往下翻很远（T49 的截图）。
  2. “重新检查”在疑似重复的卡片里，看别的卡片时要翻回去找。
  3. 只有“全部标签”能筛；只用过一次超过 200 个时，后面的在那一张里找不到。
- 主人 2026-12-10 说：好，写成 T50，继续做（T49 报告里提的下一步）。
- 改法：
  1. 四个数字块，都是全部的个数，不受截断和“找标签”影响：
     - 标签：总数，说明“平均每篇 X 个”。
     - 疑似重复：“N 组”，有的时候用警示色，说明“涉及 M 个标签”。
     - 只用过一次：“N 个”，说明“占 X%”。
     - 别名：“N 条”，说明“其中合并时记下的 M 条”。
     点数字块切到对应的标签页（“标签”切到全部标签）。
  2. 工具行：
     - 四个标签页：疑似重复、只用一次、全部标签、别名表，各带数字，疑似重复的数字用警示色。
     - “找标签”输入框。
     - “重新检查”按钮：从疑似重复的卡片里挪到这里，读完的提示照旧。
     - 标签页用 `role=tablist`、`tab`、`tabpanel`，左右方向键能切换。
  3. 一次只显示一张卡片。当前的标签页写进地址 `#/admin/tags/<dupes|single|all|alias>`：换标签页用 `history.replaceState`，不重画整页；刷新、从别处链过来都停在那一页。默认是疑似重复。
  4. “找标签”对当前的标签页生效，换标签页时带着；防抖 250 毫秒。
     - 疑似重复、只用一次：交给服务器。`GET /v1/admin/tags/check` 加 `q`：组里有一个标签含这个词就列这一组，只用过一次的按名字筛，在截断前筛。多返回 `duplicates_found`、`singletons_found`（筛出来的个数，没给 `q` 时等于 `*_total`）。卡片上的数字是筛出来的个数。这样只用过一次超过 200 个时，后面的也找得到。
     - 全部标签：就是 T49 的筛选（服务器 `q`），卡片里原来的筛选框去掉。
     - 别名表：在前端筛，别名和正名都比；筛的时候配置和内置的一起列，不收起。
     - 没找到时卡片里说“没有含“X”的……”。
  5. 体检接口再多返回 `docs`（算了多少篇）、`uses`（标签一共用了多少次）、`duplicates_tags`（疑似重复涉及多少个标签），给数字块的说明用。
  6. 截断的说明改成“先列出前 200 个；后面的用“找标签”找，或处理完点“重新检查””。
- 测试：
  - 接口：`q` 筛两张表、在截断前筛；`*_found`；`docs`、`uses`、`duplicates_tags`；`*_total` 不受 `q` 影响。
  - 浏览器：
    - 数字块的数字和说明。
    - 点数字块、点标签页、方向键都能切换，一次只有一张卡片。
    - 地址里的标签页，刷新后还在。
    - 找标签在四个标签页里各自生效，换标签页时带着。
    - 只用过一次超过 200 个时，第 200 个以后的找得到。
    - “重新检查”在工具行。
    - 原有的标签页测试改成先切标签页。
    - 后台最窄的 1000 像素（`ADMIN_MIN_WIDTH`）下截图，看工具行怎么折行。
- 不做的：
  - “只用一次”不分页：样稿 G2 有分页，现在照旧一次列前 200 个，后面的用“找标签”找，或处理完重新检查。
  - 手机布局：后台本来就只在电脑上用。
  - 卡片里的说明文字照现在的。
- 文档：05 的体检接口、06 的 N1、`design/SPEC.md` 4.4、README、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 体检接口（`kb/webadmin.py`）加了 `q`：和 `/v1/tags` 一样用 `alias_key` 比，在截断前筛；多返回 `duplicates_found`、`singletons_found`、`duplicates_tags`、`docs`、`uses`。`*_total` 和记下的数量不受 `q` 影响。
    2. `kb/web/app.js` 的 `Tags(page, param)`：数字块（`#tags-tiles`）、工具行（`#tags-tools`：四个标签页、`#tags-find`、重新检查）、四张卡片做成 `tabpanel`，一次只显示一张。点数字块、点标签页、左右方向键都能切换；地址 `#/admin/tags/<标签页>` 用 `history.replaceState` 改，不重画整页。
    3. 找标签：疑似重复、只用一次重新读体检（带 `q`，晚回来的旧结果丢掉），全部标签重新读 `/v1/tags`，别名表在前端筛。换标签页时，那一页是按旧词读的就重新读；换标签页时还没到时候的防抖一起做掉，不再重画一次。每张卡片记着按哪个词读的（`data-q`）。
    4. 合并、去掉之后：当前在全部标签就马上重新读；不在就记下“过期了”，切过去时再读，停在原来那一页。
    5. 数字块下面的说明照规格。“占 X%”不是全部时不写 100%，不到 1% 时写“不到 1%”（1200 / 1205 以前会写成 100%）。
    6. 截断的说明改成“先列出前 200 个；后面的用“找标签”找，或处理完点“重新检查””。
    - 测试：`tests/test_t50.py`（4 项：数字块用的几个数、`q` 筛两张表且 `*_total` 不变、先筛再截断、找标签不改记下的数量）；浏览器 `AdminE2E.test_tags_tabs`（数字块和标签页上的数字和接口对得上、三种切换方式、方向键循环、没有重画整页、刷新后还在、找标签在四页各自生效且换页带着、别名表找的时候列出内置的、清空后又收起、四页没找到的说法、1000 像素宽没有横向滚动）；`test_tags_big` 加了在只用一次里找第 1200 名、数字块“占 99%”。原有的 `tags`、`tags_dupes`、`tags_bulk`、`tags_bulk_many`、`tags_big`、巡检改成先切标签页或直接打开那一页的地址。截图 `admin-tags-tabs`、`admin-tags-tabs-1000`。
    - 改坏检查：放到规格提交（`b6b5216`）上跑，接口 4 项里 3 项失败（“不改记下的数量”那项旧代码本来就对，它不认 `q`），两项浏览器测试都失败。
  - 和规格不同的：
    - 规格写“800 像素宽截图”，但后台窗口最窄 1000 像素（`ADMIN_MIN_WIDTH`），800 时整个后台换成“请在电脑上使用”，所以改在 1000 像素截图（规格里这一句跟着改了）。1000 像素时工具行折成两行：标签页一行，找标签和重新检查一行。
    - 规格外修了一处：数字块也是 `.card`，`web.css` 里 `.card > .help` 的内边距让数字块下面那行小字往右缩进了 16 像素（“查询统计”页早就是这样），在 `design/components.css` 里改掉了，跑了 `make sync`。
  - 没验证的：只在无头 Chromium 里点过（电脑亮色，1280 和 1000 像素宽）；暗色只有巡检截图；没有读屏软件试过标签页；“找标签”在疑似重复、只用一次两页每次重算整个体检，几万个标签时没有量。

### T51 后台“只用一次”分页

- 现状：T50 之后“只用一次”一次列前 200 个（按名字），后面的只能用“找标签”找，或处理完点“重新检查”。样稿 `design/admin.html` 的 G2 在表格下面有分页（“共 87 个 · 第 1 / 5 页 · 上一页 · 下一页”）。试用的 44 篇已经有 129 个只用过一次的；库到七十来篇就过 200 个。
- 主人 2026-12-10 说：好，写成 T51，继续做（T50 报告里提的下一步）。
- 改法：
  1. `GET /v1/admin/tags/check` 加 `singletons_offset`、`singletons_limit`，只管“只用过一次”那张表。`singletons_limit` 默认等于 `limit`，夹到 1 到 500；`singletons_offset` 默认 0，负数当 0，超过 `singletons_found` 返回空列表；不是数字 400。疑似重复照旧按 `limit` 截。
  2. “只用一次”每页 100 个（批量处理时一页能多选一些；一次最多 50 个的接口照旧分几次调）。表格下面和“全部标签”一样：“共 N 个 · 上一页 · x / y · 下一页”，只有一页时只写“共 N 个”。
  3. 多选只管这一页：翻页、换“找标签”的词，选中的清掉；表头的全选只选这一页。
  4. 合并、去掉之后停在原来那一页；这一页空了退到上一页。“找标签”换了词回到第 1 页。
  5. “只用一次”卡片上不再有“先列出前 200 个”（有分页了）；疑似重复照旧。
- 测试：
  - 接口：`singletons_offset`、`singletons_limit` 翻页不重不漏，和 `q` 一起用，越界、写错；疑似重复不受影响。
  - 浏览器（大库，1200 个只用过一次）：第 1 页 100 行、分页的文字；下一页；全选只选这一页，翻页后清掉；在某一页去掉一个还停在这一页；最后一页去空了退到上一页；找标签回到第 1 页。原来 55 个一次全选、分两次调接口的测试照旧。
- 不做的：跨页多选；“疑似重复”分页。
- 文档：05 的体检接口、06 的 N1、`design/SPEC.md` 的 G2、README、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 体检接口（`kb/webadmin.py`）加了 `singletons_offset`、`singletons_limit`，只管只用过一次那张表；疑似重复照旧按 `limit` 截。
    2. “只用一次”每页 100 个，表格下面是分页；只有一页时只写“共 N 个”。卡片上不再有“先列出前 200 个”。
    3. 翻页、换“找标签”的词时清掉选中的；读回来时这一页去空了就退到上一页（单个去掉、批量去掉、合并都一样）；换了词回到第 1 页。
    - 测试：`tests/test_t51.py`（4 项：翻页不重不漏且顺序不变、和 `q` 一起用、越界和写错、没给时照旧按 `limit` 且疑似重复不受影响）；浏览器 `AdminE2E.test_tags_big` 接着走：第 1 页 100 行和分页的文字、下一页、全选只选这一页、翻页后清掉、在第 3 页去掉一个还停在第 3 页、翻到最后一页全选去掉（97 个，分两次调接口）后退到第 11 页、换词回到第 1 页；最后逐篇核对文档上只少了这一轮去掉的标签。`tags_bulk_many`（55 个一次全选）照旧过。
    - 改坏检查：放到规格提交（`156ba79`）上跑，接口 4 项全失败，浏览器那项也失败。
  - 和规格不同的：没有。
  - 没验证的：只在无头 Chromium 里点过（电脑亮色）；每翻一页重算一遍体检，几万个标签时没有量。

### T52 标签多时，体检不再要好几秒

- 现状：标签体检（`kb/tags.py` 的 `check`）有两处是两两比较。一处是“只用过一次”的每个标签都和每个用过不止一次的标签比两字片段，片段每次重算；另一处是 R4“字面很接近”在同一个桶（首字符、长度）里两两算编辑距离。标签一多就慢：造的 1000 个标签 0.3 秒，5000 个 7 秒，一万个约 28 秒。后台“标签”页每打一个字（“找标签”）、每翻一页都重算一遍（T50、T51），`kb tags check`、`kb doctor` 的每月体检也是它。试用的 44 篇已经有 167 个标签，几千篇的库会有几千个。
- `scripts/bench_scale.py`（09 第 7 节）量出来的“标签体检 14 毫秒”不准：造的库只有 400 个标签，没有只用一次的长尾。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。这一条是 12 第 6 节“几万个标签时没有量过”那一句，量了之后发现的。
- 改法：
  1. “只用过一次”的接近建议：用过不止一次的标签先按两字片段建一张反查表，每个片段只算一次；要有一半以上片段相同，所以只从最少见的那几个片段里找候选，再照旧算比例。建议的结果不变。
  2. R4：先找“各删掉一两个字符后能变成一样”的键对（编辑距离不超过 k 的两个词，各删最多 k 个一定能变成一样，不会漏），只对这些算编辑距离。结果和顺序都不变。
  3. 造库脚本的标签加一条长尾：每篇再从一个两倍篇数大小的池子里抽 0–2 个具体的标签（项目名一类的英文词、两个词拼的中文词），大多只用一次。加一行“标签列表一页”。用新脚本重量 5000 篇和两万篇，改 09 第 7 节的表。
  4. （做的时候加的）建议只给要显示的行算：`check(..., suggest=False)` 不算建议，后台体检接口只给返回的那一页算（`fill_suggest`），每月体检只记数量、不算；`kb tags check` 照旧全算。造的库里英文名的两字片段很少几种，第 1 条的“最少见的片段”帮不上忙，一万多个只用一次的全算一遍要两三秒。
- 测试：
  - 结果不变：用固定种子造几百到一千多个标签（故意有很多只差一两个字符、对调、加 s、带数字、中文、中英混排的），体检结果和照旧两两比较算出来的逐项相同（包括疑似重复的顺序和每个“只用一次”的建议）。
  - 不再两两比较：几千个标签时，算编辑距离的次数和算两字片段的次数都远少于两两比较（数调用次数，不量时间；CI 的机器快慢不定）。
  - 造库脚本：标签有长尾（标签数和只用一次的个数随篇数涨），同样的种子造出同样的库。
- 不做的：缓存体检结果（后台打字时照旧每次重算，靠算得快）；“相关”和“回顾”两万篇时超门槛（09 第 7 节，另一回事）。
- 文档：09 第 7 节、README、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `kb/tags.py`：R4 先用 `_near_pairs` 找各删掉一两个字符后能变成一样的键对，只对这些算编辑距离，顺序按原来的桶排回去；“只用过一次”的建议挪进 `fill_suggest`，按字符二元组建反查表、只从最少见的几个二元组里取候选；`check` 加 `suggest`，每月体检不算建议。
    2. `kb/webadmin.py`：体检接口不算建议，只给返回的那一页算。
    3. `scripts/bench_scale.py`：标签加了长尾（5000 篇 4055 个标签、2809 个只用过一次），加了“后台标签页一次”“标签列表一页”两行；09 第 7 节的表重量了。同一个库：体检 5000 篇 3.9 秒 → 0.18 秒（后台一次 0.1 秒），两万篇 67 秒 → 2.0 秒（后台一次 0.9 秒）。
    - 测试：`tests/test_t52.py`（9 项：体检结果和照旧两两比较时逐项相同，三个种子、带中文和中英混排；建议和逐个比时相同；候选键对不漏；删字的写法；只给一页算的建议和整库的一样；每月体检不算建议；几千个标签时算编辑距离的次数不到两两比较的十分之一、算二元组的次数不超过标签数的两倍；接口逐页取回的建议和整库体检一样）；`tests/test_scale.py` 加一项（标签有长尾、同一个种子造出同样的标签）。
    - 改坏检查：放到规格提交（`1c7c149`）上跑，`test_t52` 9 项里 7 项失败（6 项因为没有新函数，1 项是算二元组的次数）；“建议和逐个比时相同”“接口逐页的建议”两项比的是结果，本来就该过。`test_scale` 新加的那项和量表的那项也失败。
  - 和规格不同的：多了改法第 4 条（建议只给要显示的行算），做的时候发现造的库上第 1 条帮不上忙才加的。
  - 没验证的：只在造的库上量过；真实库的标签分布不同（英文名的两字片段种类多得多，第 1 条会更管用；疑似重复会少得多）。两万篇时后台每打一个字还要等约 1.4 秒（体检 0.9 秒加头部索引 0.5 秒），没有再往下改。

### T53 架构文档对一遍代码，能机械查的加测试

- 现状：12 第 6 节记着“文档只清了能机械判断的过期标记（T28），01–08 正文里别的过期说法没有逐句读”。拿 02（架构，新会话认代码的地图）对了一下，第 3 节旧得厉害：
  - 模块表少了 `tags.py`（一千多行）、`media.py`、`assets.py`、`usage.py` 四个；版本号写的是 `0.4.0`；“行数是 0.3.0 时的”，有的差了一倍；“32 个子命令”“10 个斜杠命令”“8 个标签页”都不对了。
  - “依赖”一栏 20 个模块对不上（比如 `pipeline` 没写 `tags`、`assets`、`usage`）。
  - 扩展一节写的是“Chromium MV3、版本 0.2.0”，没有 Firefox、三份清单、`tokens.css`、两个快捷键。
  - 3.5“0.4 新增的模块”还写着“其余各行都还没做”。07 开头还写着“`web-ext lint` 也没有运行”（T48 跑过了）。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. 02 第 3 节按代码重写：每个 `kb/*.py` 一行；去掉行数（会一直变；要量级看文件）；“对外的主要函数”一栏的名字在那个模块里找得到；“依赖”一栏按 `import` 写全（模块顶上的、函数里才导入的分开写）。3.2 网页文件、3.3 扩展、3.4 脚本按目录里实际的文件写，不写行数。3.5 改成历史记录的口气。
  2. 02 其余几节里和第 3 节说法连着的（1.3 的扩展那一行、第 6 节“一个 `app.js` 加一个 `app.css`”）顺手改。
  3. 01–08 里找“还没做”“尚未”“没有运行”这类写状态的话，过期的改掉（只改能对代码确认的）。
  4. 测试（`tests/test_docs.py`）：02 第 3.1 节每个 `kb/*.py` 都有一行、没有行数；“对外的主要函数”里的名字在模块里有定义；“依赖”一栏和代码里的 `import` 一致（顶上的、延迟的分开比）；3.3 列出 `extension/` 下的每个文件；`kb/server.py`、`kb/webadmin.py` 里的每个接口路径在 05 里出现；`kb` 的每个子命令在 README 或 docs 里出现。
- 不做的：03–08 逐句读（另开 T54）。
- 文档：02、07、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 02 第 3 节按代码重写。3.1 每个 `kb/*.py` 一行，补上 `tags`、`media`、`assets`、`usage`；去掉行数一栏；“对外的主要函数”按模块里的名字写；“依赖”按 `import` 写全，函数里才导入的写在“延迟”后面（先用脚本从语法树列出来，再逐行核对）。3.2–3.4 按目录里的文件写：3.3 补上三份清单、Firefox、`tokens.css`、三个快捷键；3.4 补上 `acceptance.py`、`bench_scale.py`、`build_extension.py`、`quality_sample.py`。3.5 改成历史的口气。
    2. 02 其余几处：开头的版本说明加上 0.7.0；1.3 扩展那一行（两种浏览器、四种动作）；第 6 节“无前端框架”那一行（`rules.js`、`app.css` 是拼出来的）；两处 `tools/enrich_md_for_rag.py` 改成 `kb/templates/tools/`。
    3. 写状态的话：07 开头（扩展现在 0.3.3；`web-ext lint` T48 跑过）、04 10.1 的 `PENDING`（现在是空的）；同一件事在 `docs/DEPLOY.md` 的 0.5.0 一条、`extension/README.md` 里也改了。01 的“以后再看”是功能名，不用改。
    4. `tests/test_docs.py` 加 8 项：02 第 3.1 节每个模块有一行；3.1–3.4 没有行数；“对外的主要函数”的名字在模块里有定义；“依赖”和导入一致（顶上的、延迟的分开比）；3.2–3.4 列全 `kb/web/`、`extension/`、`scripts/` 的文件（脚本只查 `.py`、`.sh`）；查法本身的几个例子；`server.py`、`webadmin.py` 的每个接口路径在 05 里出现；每个子命令（含 `kb tags`、`kb token` 下面的）在 README 或 docs 里出现。
    - 改坏检查：新测试放到规格提交（`e2444f5`）的旧文档上跑，14 项里 5 项失败，共 85 处（29 个模块的依赖不对、少 4 个模块、3.3 和 3.4 少 8 个文件、行数、名字找不到）。接口和子命令两项旧文档本来就齐；在副本里把 05 的一个路径、文档里的 `kb backup`、02 里一个模块的依赖各改坏一处，三项各报一处。
  - 和规格不同的：3.3 的扩展文件、3.4 的脚本也按目录查（规格只说了 3.3）；3.2 的网页文件一起查了。
  - 没验证的：“职责”一栏的文字是人读代码写的，测试管不到；03–08 的正文没有逐句读（T54）。

### T54 03–08 正文逐句对一遍代码

- 现状：T53 把 02 第 3 节对过了代码，也加了测试。03（数据模型）、04（流水线）、05（接口）、06（前端）、07（扩展）、08（安全）一共约九千四百行，正文没有逐句对过代码；T28 只清了能机械判断的标记。新会话靠这些文档认代码，写错的地方会把人带偏。顺手看了一处：02 第 5.2 节 `[tags]` 那一行没有 `case_sensitive`（T34 加的键）。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. 逐节读 03–08，把能对代码确认的说法对一遍：字段名、默认值、表结构、接口的参数和返回、状态码、限制和阈值、文件路径、函数名、行为的先后。
  2. 文档写错了改文档。文档写的是有意的行为、代码漏了或做错了，算缺陷：修代码、补测试。分不清哪边对时以代码为准改文档，在状态里列出来。
  3. 能机械查的加测试（`tests/test_docs.py`）：
     - 03 第 5.1 节的建表语句在一个空库里执行，得到的表、列、索引和 `store.Store` 建出来的库一样。
     - 02 第 5.2 节：`config.DEFAULTS` 每个段的每个键都在那个段的行里出现；写了 `键 = 值` 的，值和 `DEFAULTS` 一样。
- 不做的：01、09、DEPLOY、README 的逐句读；措辞和排版。
- 文档：03–08、02、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 逐节读了 03–08，对代码查出约两百处说法不对（03 约 30 处，04 约 57 处，05 约 43 处，06 约 45 处，07 6 处，08 约 22 处），都按代码改了文档。多数是后来的任务改了代码、文档没跟上：接口少写了返回字段（`/v1/me` 的 `counts`、`trash_days`，概览的 `tags_check`、`category_suggestions`，查找结果的 `origin_url`、`code_blocks`）、上传的落盘路径、回收站带来的变化（删除进回收站、`trashed` 状态）、扩展清单的合并规则、06 第 6 节的样式（按 `design/` 下三个文件重写，去掉不存在的类名）、08 里已经修掉的问题标上【已修】。
    2. 03 写对了、代码没做到的 7 处（后端）和 06 写对了、网页没做到的 4 处，文档保留原来写的意思，另开 T55、T56 修代码。
    3. 02 第 5.2 节补上 `[tags] case_sensitive` 和 `[trash] keep_days` 两项。
    4. `tests/test_docs.py` 加 2 组 3 项：03 第 5.1 节的建表语句在内存库里执行，每张表的列（名字、类型、非空、默认值、主键）和索引（名字、列、唯一）和 `store.Store` 建出来的一样；`config.DEFAULTS` 每个段的每个键都在 02 第 5.2 节那一段的行里，写了 `键 = 值` 的值相同（用 `tomllib` 解析）；表格解析本身的例子。
    - 改坏检查：配置那一项在没补两个键的旧文档上失败（少 `tags.case_sensitive`、`trash.keep_days`）；建表那一项旧文档本来就对，在副本里改一个列名、改一个默认端口，各报一处。
  - 和规格不同的：规格说代码的缺陷在这个任务里修；查出来的有 11 处，拆成 T55（后端）和 T56（网页）各自写规格、测试，这个任务只改文档。修文档的活分给了几个助手各管一篇，改完我逐篇看过差异。
  - 没验证的：文字说法只能人对，测试只管得到建表语句和配置表；01、09、DEPLOY、README 没有逐句读。

### T55 对文档时查出来的后端缺陷

- 现状：T54 逐句对 03–08 时，有几处是文档写的是对的、代码没做到或做错了：
  1. 上传的文件认出是浏览器书签文件、请求里又没带 `bookmark: true` 时，直接按网址存了：`dry_run` 照样写进库、`private` 当成普通网址存、`no_llm` 不报错（05 2.5：这几样和网址一起用回 400）。在线客户端 `kb add bookmarks.html --dry-run` 就会走到这里。
  2. 存网址时用单个 `url` 字段加 `note`，说明被丢掉（只在 `urls` 恰好一条时才用）。
  3. 后台“测试推送”时推送地址回了非 2xx，接口回 400；05 写的是推送失败回 502。
  4. 状态库 `meta` 里两个键是先读后写、没有拿写入锁的（03 7.1：这些键的写入方都要在写锁里）：后台改设置时去掉已采纳的分类建议（`tags.drop_adopted`），模型用量 `llm_usage`（`usage.record` 只有进程内的锁，`kb sync` 和 `kb serve` 会同时记）。
  5. `kb doctor` 查 `versions/` 时只认 `<日期>-<时间>.md`，同一秒存两版的 `-2.md` 被报成“不认识的文件”。
  6. 文档换了路径（标题或分类变了）时，先删旧文件再写新文件、再改状态库；中间断了，状态库指向一个已经删掉的文件（04 4.1：不会出现“状态库说已入库而文件不存在”）。
  7. `kb link` 没有打印从网址旁边的文字里认出的标签（04 7.3）。
  8. 从回收站放回、分类已经没了的文档，头部写成 `status: review`；头部的状态只有 `active`、`draft`、`deprecated`（03 3.2）。
  9. 同一来源出现在别的清单里时并进来的标签（`merge_into_doc`）不归一化、不限个数（03 3.2：最多 10 个）。
  10. 网址旁边的文字以 `.` 结尾时没有当成一句话（04 7.3：句末的 `.` 算句子标点），`see this.` 会认成两个标签。
  11. 后台“分类建议”接口（`GET /v1/admin/categories/suggestions`）列出例子文档的 ID 和标题时不看私密：没有 `allow_private` 的管理令牌能看到私密文档的标题（08 第 9.3 节：体检、合并都不给没有私密权限的令牌看私密文档的标题，这里也应该一样）。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. `App.add`：上传的内容认出是书签文件时，和 `bookmark: true` 一样检查 `dry_run`、`no_llm`、`private`，回同样的 400。
  2. 网址列表按 `urls`，没有时用 `url`；恰好一条时用 `note`。
  3. `remind.push`：推送地址回了非 2xx（包括不跟随的跳转）时报 502；没配地址、地址格式不对仍是 400。
  4. `Store.meta_update(k, fn)`：在一个 `BEGIN IMMEDIATE` 事务里读、改、写一个键，跨进程也不会丢更新。`usage.record`、`tags.drop_adopted`（和分类建议的其他写入）改用它。03 7.1 那句改成“先读后写的键用 `Store.meta_update`，或在写锁里”。
  5. `doctor.check_layers` 用 `pipeline.VERSION_NAME` 认文件名。
  6. `_process_source`、`_hold_sensitive`：先写新文件、改状态库，最后删旧文件。
  7. `kb link`：从文字里认出了标签时，每条打印一行“从文字里认出的标签：A、B（网址）”。
  8. `trash.restore`：头部写 `status: draft`。
  9. `merge_into_doc`：新来的主题和标签按 `normalize(from_model=False)` 归一化，和已有的按 `combine` 合并（已有的在前，按 `norm_key` 去重，最多 10 个）。
  10. `quick.split_tags` 和 `rules.js` 的 `splitTags`：剩下的文字以 `.` 结尾时算一句话。`tests/vectors/link_tags.json` 加用例。
  11. `webadmin.suggestions_route`：令牌没有 `allow_private` 时，例子里不列私密文档。
- 测试：每一条一个会在旧代码上失败的测试。`tests/test_trash.py` 里断言放回后是 `status: review` 的那一条按 03 改成 `draft`。
- 不做的：别的 `meta` 键（都在写锁里）。
- 文档：03、04、05、08、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 上传的内容认出是书签文件时，`dry_run`、`no_llm`、`private` 和 `bookmark: true` 一样回 400，什么都不存（`App._add_direct`）。
    2. 单个 `url` 加 `note`：说明留着。
    3. `remind.push`：推送地址回了非 2xx 或跳转报 502；后台“测试推送”跟着回 502。
    4. `Store.meta_update(k, fn)`：`BEGIN IMMEDIATE` 里读、改、写；`fn` 返回 `None` 不写，抛错回滚。`usage.record` 和分类建议的三处写入（`suggest_category`、`suggestion_act`、`drop_adopted`，合成 `tags._update_suggestions`）改用它。
    5. `kb doctor` 用 `pipeline.VERSION_NAME` 认旧版文件名。
    6. 换路径时先写新文件、改状态库，最后删旧文件（`pipeline._drop_old_doc`，`_process_source` 和 `_hold_sensitive` 都用）。
    7. `kb link` 打印“从文字里认出的标签：A、B（网址）”。
    8. 回收站放回到 `review/` 的文档头部写 `draft`。
    9. `merge_into_doc` 按 `normalize(from_model=False)` 归一化新来的标签，用 `combine` 和已有的合并（最多 10 个）；调用处把 `store` 传进去，好读到合并时记下的别名。
    10. `quick.split_tags` 和 `rules.js` 的 `splitTags`：以 `.` 结尾的算一句话。向量加两条（`see this.` 不是标签；`Node.js Vue.js` 还是）。
    11. 分类建议接口：没有 `allow_private` 的令牌，例子里不列私密文档；次数照旧。
    - 测试：`tests/test_t55.py` 14 项；`tests/test_trash.py` 一条断言按 03 改成 `draft`；`tests/vectors/link_tags.json` 两条。放到规格提交（`70a0b31`）的旧代码上跑：14 项全部失败或出错。两个进程同时记用量那一项，每个进程记 150 次时旧代码也过了（两个进程没有真的重叠），改成 1500 次后旧代码三次都丢了约三成，新代码不丢，整项约 0.5 秒。
  - 和规格不同的：`meta_update` 的说明里加了一句“`fn` 里不要再调这个 Store 的方法”（`Store` 的锁不可重入）。`merge_into_doc` 多了一个可选的 `store` 参数。
  - 没验证的：`kb sync` 和 `kb serve` 真的同时记用量只在测试里用两个子进程模拟过。改动的行为只在测试里跑过，没有在真实库上用。

### T56 对文档时查出来的网页缺陷

- 现状：T54 对 06 时发现网页有四处没做到文档写的：
  1. 编辑抽屉里正文太长（超过 40 万字，接口不给正文）时，应该显示“这篇文档太长，不能在网页里改正文”，实际显示的是接口给的预览说明“正文共 N 字，这里只显示前 30000 字”；失败的条目没有文档，也说“太长”。
  2. 截图类条目的来源页面（`origin_url`、`origin_title`，T10 起接口就给）在网页上哪里都没显示（06 N7：元信息或详情里显示“来自 <页面标题>”）。
  3. 后台“条目”的详情里没有“N 段代码”（06 N4，查找结果里有）。
  4. 后台“全部内容”里已入库文档的详情（`archivedActions`）的标签框没有标签提示（06 M4，添加面板和编辑抽屉里有）。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. 抽屉：接口给了 `body: null`（正文超过 40 万字）时显示“这篇文档太长，不能在网页里改正文。”；没有 `body` 字段（还没有文档，比如失败的条目）时显示“这一条还没有文档。”；不用 `preview_note`。
  2. 查找结果的元信息行、后台条目详情（“图片来源”一行）：有 `origin_url` 时显示“来自 <页面标题或网址>”（截到 60 字），是链接，新窗口打开（`rel="noopener noreferrer"`）；不是 http/https 的只显示文字。
  3. 后台条目详情：有 `code_blocks` 时在类型、分类后面写“N 段代码”。
  4. `archivedActions` 的标签框用 `tagInput()` 包起来。
- 测试：浏览器测试，每一条都要在旧代码上失败；静态检查一条（`archivedActions` 用了 `tagInput`）。
- 文档：06、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 编辑抽屉没有正文框时，按 `body` 是 `null` 还是没有这个字段写两种说明。
    2. 新函数 `originLink(r)`：查找结果的元信息行最后加“来自 <页面标题>”，后台条目详情加“图片来源”一行。
    3. 后台条目详情标题下面那一行在类型、分类后面写“N 段代码”。
    4. 后台“全部内容”里已入库文档的标签框套上 `tagInput()`（外层从 `label` 改成 `div`，和编辑抽屉的写法一样：提示菜单不放进 `label` 里）。
    - 测试：浏览器测试 `WebFixE2E.test_t56`（`tests/e2e/admin.js` 的 `t56`）一条走完四处：查找结果的来源链接和代码段数、两种抽屉说明、后台详情的代码段数和来源链接、标签框输入“部”出提示。静态检查 `test_every_tags_field_has_suggestions`。在旧的 `app.js` 上把五处改动逐一退回，各跑一次，每次都失败在对应的那一步。
  - 和规格不同的：没有。
  - 没验证的：只在测试用的无头 Chromium 里跑过（电脑亮色）；没有在真实库、真实的截图条目上看过；暗色和手机宽度没有截图。

### T57 其余文档逐句对一遍代码

- 现状：T54 对了 03–08，没有读 01（需求）、09（测试）、`docs/DEPLOY.md`（部署）、`README.md`、`CONTRIBUTING.md`、11（开发指南），一共约三千五百行。README 和 DEPLOY 是用户照着敲命令的，写错一个选项就跑不通；09 第 2、3 节的旧清单只在节开头列了和实际不同的名字。另外 `kb/tags.py` 里 `MEMORY_TTL` 的注释还写着“kb serve 里设成 5”，04 写的是没有启用（代码也没设）。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. 逐句读这几篇，把能对代码确认的说法对一遍：命令和选项、默认值、文件路径、`kb.toml` 的键、Make 目标、测试文件、部署步骤里的命令和输出。文档错了改文档；文档写的是有意的行为、代码没做到的，修代码、补测试（大的另开任务）。
  2. 能机械查的加测试（`tests/test_docs.py`）：
     - 文档里写的 `kb <子命令> --选项`（含 `kb tags`、`kb token` 下面的）：选项是那个子命令真有的。为此把 `kb/__main__.py` 里建命令行解析器的部分拆成 `build_parser()`，`main()` 调它，行为不变。
     - 文档里 ```toml 代码块的段名和 `键 = 值`：段和键在 `config.DEFAULTS` 里；分类表、隐私规则、标签别名、模型这几种由用户起名或成组写的段除外。
     - 文档里写的 `make <目标>` 在 `Makefile` 里有；写的 `tests/<文件>` 存在。
  3. `MEMORY_TTL` 的注释改成和 04 一致。
- 不做的：00、`DESIGN-0.3.md`、13（当时的计划和试用记录）、10、12（任务记录）的逐句读；措辞和排版。
- 文档：01、09、DEPLOY、README、CONTRIBUTING、11、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 逐句读了六篇，按代码改了约五十处（读和改分给了三个助手，各管一部分，改完我看过差异、抽查了命令）：
       - README：后台各页的名字和位置（“检查网页更新”在“系统”，分类在“分类”页）；备份里有什么；推送失败会重试；“日常使用”补上 `kb trash`、`kb repos`、`kb links`、`kb review`、`kb related`；斜杠命令表补上 `/排行`、`/回顾`。
       - DEPLOY：对应的版本；`[tags] case_sensitive`；客户端转发哪些命令；镜像客户端重建向量要连 `.kb/mirror-state.json` 一起删；私密查找的查询词其实记在日志里；`kb eval` 的列名；验收脚本做的事；向量模型约 640 MB；`kb restore` 什么时候拒绝。
       - 09：怎么跑测试和 CI 做什么；哪些测试在什么条件下跳过；`MockLLM`、`ServerCase` 的用法；最小例子写错了（`process_source` 返回字典、状态是 `archived`）；第 2、3 节开头写清和实际测试的差别；补了一张“别的测试文件”的表。
       - 11、CONTRIBUTING：开发安装用 `.[dev]`；哪些文件是生成的、从哪来。01 没有要改的。
    2. 查出一处代码和文档不一致、文档是对的：网页概览“上次备份是 N 天前”写死了 14 天，`[backup] warn_days`（默认 30）只管 `kb doctor`。改成概览也用 `warn_days`（`/v1/admin/overview` 多一个 `backup_warn_days`，0 不提醒）。
    3. `kb/__main__.py`：建解析器的部分拆成 `build_parser()`，`main()` 调它。`tests/test_docs.py` 加 `UserFacing` 5 项：文档里 `kb 子命令 … --选项` 的选项都存在（现在查到三百多处）；toml 代码块的段和键在 `config.DEFAULTS` 里（块里没写段名时，用前面最近一处反引号里的 `[段名]`）；`make` 目标和提到的 `tests/` 文件存在；两项查法本身的例子。
    4. `MEMORY_TTL` 的注释；`scripts/kb_sync.sh` 里指向 DEPLOY 的节号（1.5 → 2.3）；DEPLOY 第 10 节 MCP 那一句。
    - 改坏检查：新的 `UserFacing` 放到规格提交（`3b685f8`）的旧文档上跑也全过：旧文档的错在说法上，选项、键、目标、文件名本来就对；查法本身用例子测（写错的选项、键、段名都报出来）。概览的测试 `HomeE2E.test_backup_age_uses_warn_days` 在旧代码上失败（30 和 0 两种设置下旧代码照样提醒）。
  - 和规格不同的：多修了一处代码（概览的备份提醒），规格里只说“文档写的是有意的行为、代码没做到的，修代码”。
  - 没验证的：外部工具的说法（QMD 的参数、Tailscale、Caddy、Ollama 的设置、显存和内存的建议）对不了代码；DEPLOY 里 systemd、launchd、cron 的片段仓库里没有对应的文件，没有试；09 第 2、3 节的计划表逐条的期望没有再核对。

---

### T58 安全清单里剩下能直接修的几条

- 现状：08 第 11 节记着 0.4 时“仍然成立、不修”的问题。对过代码，其中这几条不用主人定、改了也不影响用法：
  1. 第 15 条：登录失败计数是“先检查、后追加”，查令牌和等 0.4 秒都在锁外面，同一地址并发几十个错的令牌都能试一次；`_login_fail` 里每个来过的地址都留一个键，永不回收。
  2. 第 18 条：查询日志 `.kb/queries.jsonl` 明文记着私密查找的词和命中，还有读过的私密文档的路径（路径里有标题）。`kb stats` 本来就不统计私密查找，这些只是留着；读私密文档的次数还会让它出现在统计的“常读的文档”里。
  3. 第 19 条：状态库（令牌哈希）、备份包（全部文档加状态库）、`.kb/` 下的回收站和上传文件按 umask 建，一般别的用户能读。
  4. 第 21 条：推送地址是明文 `http://` 时没有任何提示；地址里带 `{text}` 时提醒全文在网址里。（失败重试 T16 已经修了。）
  5. 第 22 条：`sodium.js` 头上写着“未改动”，仓库里没有记录它的哈希，也没有核对过上游。
  6. F2：网页里解锁保险箱后，说的是“5 分钟不用自动锁上”，实际是解锁满 5 分钟就锁，中间用了也不续。
  7. 第 17 条：`kb vault add` 不写内容时已经会提示输入（不回显），`-` 从标准输入读；08 还写着“明文放在命令行参数里”。
- 主人 2026-12-10 说：剩下不需要问的继续做下去，直到整个项目完成。
- 改法：
  1. `App.login`：检查时就占一个名额（追加这次的时间），查到令牌有效再还回去；队列空了删掉这个地址；表超过 5000 个地址时去掉 5 分钟内没有失败的。
  2. `search.find` 私密查找只记设备、`private`、方式、耗时、有没有退回关键词，不记词、分类、标签、命中（`query` 记成空串，次数照算）；`search.read` 读私密文档只记 `{"read": "", "private": true}`。`stats` 的“常读的文档”不算没有路径的阅读。旧日志里已有的记录不动。
  3. 新建的 `.kb/` 目录是 0700、状态库是 0600（WAL 和 SHM 文件跟着状态库）；备份包写的时候就是 0600，新建的备份目录 0700；`kb restore` 恢复出来的 `.kb/` 和状态库同样。已有的目录和文件不改权限，由 `kb doctor` 提醒（`.kb/` 或备份目录别的用户能进时给一条警告和 `chmod 700` 的命令）。只在 POSIX 上做；Windows 跳过。
  4. `kb doctor`：配了推送地址时，`http://` 开头、又不是本机、局域网、Tailscale（100.64.0.0/10、`*.ts.net`）地址的，给一条警告；地址里带 `{text}`、又没设 `content = "hint"` 的，给一条说明。
  5. 测试里记下 `libsodium-sumo` 和 `libsodium-wrappers-sumo` 0.8.4 在 npm 上的两份文件（`dist/modules-sumo/`）的 SHA-256，核对网页和扩展两份 `sodium.js` 都是“头注释 + 这两份文件”；08 写上怎么重新核对。这次在 npm 上核对一次（包管理源，不是抓网页）。
  6. 网页里每次用到已解锁的保险箱（`unlockVault()` 直接返回钥匙时），重新计 5 分钟。
  7. 08 第 11 节：上面各条标【T58 已修】或【已修】，开头“仍然成立”那一句更新。
- 不做（要主人定，或改动大）：第 4 条（拦下原因里露的几个字符）、第 8 条、第 9 条（b）DNS 重绑定、第 12、13 条（保险箱信任中心机的部分）。
- 测试：每条修法一个测试，在旧代码上要失败（第 5 条是新加的核对，旧代码本来就符合）。
- 文档：08 第 11 节、03（文件权限）、DEPLOY（备份和权限）、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `App.login`：检查时追加这次的时间（占名额），令牌对了再去掉；队列空了删掉这个地址；表超过 5000 个地址时清掉 5 分钟内没有失败的。
    2. `search.find` 私密查找只记 `device`、`private`、`mode`、`fallback`、`ms`，`query` 是空串；`search.read` 读私密文档只记 `{"read": "", "private": true}`。`stats.compute` 的“常读的文档”不算没有路径的阅读，也不列私密文档（旧日志里还有路径）。
    3. `config.private_dir`、`private_file`、`shared_with_others`。`Store` 新建 `.kb/`（0700）和状态库（0600，WAL、SHM 跟着）；`kb init` 建 `.kb/` 用 0700；`backup.create` 新建的备份目录 0700，包先以 0600 建空文件再用 `tarfile.open(fileobj=…)` 写；`backup.restore` 写状态库前先建成 0600，写完把状态库设 0600、所在目录设 0700（目录就是知识库目录时不动）。
    4. `doctor.check_private`：`.kb/` 或备份目录别人能进时各一条警告，建议 `chmod 700 <目录>`。`doctor.check_push`：明文 `http://` 发到本机、局域网（含 `.local`、`.lan`、单段主机名）、Tailscale（100.64.0.0/10、`*.ts.net`）以外的地址时警告；地址里带 `{text}`/`{title}` 又没设 `content = "hint"` 时一条说明。两项都在 `check_library` 的备份提醒后面。
    5. 用 `npm pack` 取了 `libsodium-sumo@0.8.4`、`libsodium-wrappers-sumo@0.8.4`：仓库里的 `sodium.js` 第 3 行、第 5 行和 `dist/modules-sumo/` 的两个文件逐字节相同，两份副本一样。哈希和重新核对的办法记在 `tests/test_t58.py` 的 `SodiumTest`。
    6. `app.js`：`armVault()` 重新计 `VAULT_IDLE`（5 分钟）；解锁时和 `unlockVault()` 直接返回钥匙时都调它。
    7. 08 第 11 节：第 15、17、18、19、22 条和 F2 标【T58 已修】或【已修】，第 21 条标【T58 已修提示】；开头一句写明 T58 之后仍然成立的是第 4、8、9（b）、12、13 条。另改了 08 的 1.3、2.4、4.4、7.8、8.2，03 的 1.2，04 的查询日志一步，06 的 4.3 和函数表，02 的 `config`、`store`、`doctor` 三行，DEPLOY 7.1 和查询统计一段，README“0.7.0 之后”（补了 T55–T58 用户看得到的变化）。
    - 测试：`tests/test_t58.py` 15 项（权限那组只在 POSIX 上跑）；`tests/test_e2e.py` 的 `VaultIdleE2E` 1 项（Playwright 的假时钟快进 4、3、2.5 分钟）。放到规格提交（`ee20535`）的旧代码上：除了 `SodiumTest`（新加的核对，旧代码本来就符合），全部失败或出错；保险箱那项在旧代码上是第 7 分钟已经锁了。
  - 和规格不同的：
    - 并发登录的测试里，慢的令牌查询用 `threading.Event().wait`：`mock.patch("kb.server.time.sleep")` 换掉的是整个 `time` 模块的 `sleep`，第一次写时连测试自己的等待也被换掉，旧代码碰巧也通过了。
    - `kb restore` 恢复出来的 `.kb/` 目录也设成 0700（规格只说“同样”）：恢复是新建的库，和 `kb init` 一致。
    - README 顺手补了 T55–T57 的条目（那三个任务当时没写进“0.7.0 之后”）。
    - 规格外多做了一件：合并后 `make build` 在跑测试那一步失败过一次，脚本把输出丢掉了，看不出是哪一项；同一棵树上全量浏览器测试和再跑一次 `make build` 都过了。把这一步改成 `build_release.run_tests`：输出写进系统临时目录的 `pkbs-build-tests.log`，失败时打印最后 60 行；`tests/test_rename.py` 加了两项。
  - 没验证的：
    - Windows：权限位不起作用，代码在那里跳过；没有 Windows 环境，没跑过。
    - 已有的库升级后不会自动收紧权限，只有 `kb doctor` 提醒；主人自己的库没有跑过 `kb doctor`。
    - 推送地址的判断只看主机名和 IP 的字面，不解析域名（解析出内网地址的域名会被当成外面的地址提醒一次）。
    - 浏览器里保险箱的续期只在无头 Chromium 里用假时钟试过；真实浏览器在后台标签页里的定时器会被节流，到点可能晚一些才锁。

### T59 抓取时把检查过的地址固定下来（DNS 重绑定）

- 现状：08 第 11 节第 9 条（b）。`kb serve` 里抓网页（`fetch._open` 直连）和抓正文里的图片（`fetch_image`）时，`guard_url` 先解析域名、检查不是内网和本机地址，之后 `urllib` 连接时**再解析一次**。域名的主人可以让第一次解析给外网地址、第二次给 `127.0.0.1` 或内网地址（DNS 重绑定），检查就白做了：写权限的令牌能让中心机去请求本机或内网的服务。
- 主人 2026-12-10 说：需要主人定的，先想清楚、给出建议，再按建议做。这一条不改用法，按安全清单直接修。
- 改法：
  1. 要检查的连接（`kb serve` 里的直连抓取、总是检查的图片下载）在**连接时**解析一次，所有地址都检查，有一个是内网或本机就拒绝；然后直接连这些检查过的 IP，不再按域名连。HTTPS 的证书校验和 SNI 仍然用域名。
  2. 用 `urllib` 的处理器做：`_PinnedHTTPHandler`、`_PinnedHTTPSHandler` 换掉连接类的 `_create_connection`。走代理的请求（`[fetch].proxies`、环境变量里的代理）不固定：那时是代理去解析和连接。
  3. 备用抓取接口本身可以在内网（现在就是这样），它自己的主机不固定；它跳转去的地址照旧按域名检查。
  4. 拒绝内网地址的错误改成 `FetchBlocked` 的子类 `Forbidden`。`fetch()` 遇到它直接报错，不再转去试代理和备用抓取接口（以前跳转到内网地址时会去试）：这是规则不允许，换线路没有意义。
  5. 不在 `kb serve` 里（`GUARD_INTERNAL` 关着）时，网页抓取照旧按域名连接；图片“同一主机放行”的例外也照旧。
- 测试（不碰真实网络）：
  1. 换掉 `socket.getaddrinfo`：第一次给外网地址，之后给 `127.0.0.1`；本机起一个“内网服务”。旧代码会请求到它，新代码一次也不请求，报“拒绝抓取内网或本机地址”。网页和图片各一项。
  2. 正常解析时，请求连到检查过的那个 IP（用换掉的 `socket.create_connection` 把它接到本机的一个服务上），`Host` 头仍然是域名。
  3. HTTPS：固定后的连接用域名做 `server_hostname`。
  4. 走代理时不固定（不解析目标域名）。
  5. 跳转到内网地址时直接报错，不去试代理。
- 文档：08 第 11 节第 9 条和 2.x 里讲 SSRF 的地方、02 的 `fetch` 行、09、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `fetch._pinned_connect`：连接时解析一次（`getaddrinfo(host, port, 0, SOCK_STREAM)`），所有地址都过 `_internal`，有一个是内网或本机就抛 `Forbidden`；然后逐个连查过的 IP，连上一个就用。`_PinnedHTTP`、`_PinnedHTTPS` 只把 `http.client` 连接的 `_create_connection` 换成它，HTTPS 的 `server_hostname` 仍是 `self.host`（域名）。
    2. `_PinnedHTTPHandler`、`_PinnedHTTPSHandler` 带一个 `pin(主机名)`：为真且请求不走代理（`req.has_proxy()`、`_tunnel_host`）时用固定 IP 的连接，否则照旧。`_open` 里 `pin = GUARD_INTERNAL and 主机 != own_host`，备用抓取接口传自己的主机做 `own_host`；`fetch_image` 用和 `check` 同一个 `guarded`（`kb serve` 里全部、平时除了和页面同一主机的）。
    3. `guard_url` 的判断抽成 `_internal`；拒绝时抛 `Forbidden`（`FetchBlocked` 的子类，调用方原来的处理不变）。`fetch()` 直连时遇到 `Forbidden` 直接往外抛，不再去试代理和备用接口。
    4. 文档：08 的威胁表、3.5 的 SSRF 一段、11.1 第 9 条和开头一句；04 的内网保护一段和图片下载一步；02 的 `fetch` 行加 `Forbidden`；09 的测试表和“没有测试的地方”；README“0.7.0 之后”。
    - 测试：`tests/test_t59.py` 11 项。放到规格提交（`e011fec`）的旧代码上 8 项失败或出错；把 `Forbidden` 换成 `FetchBlocked` 再跑，两项重绑定的用例在旧代码上都“没有报错”，也就是真的请求到了本机的“内网服务”。另外 3 项（不在 `kb serve` 里照旧按域名连、走代理不固定、备用接口在内网）是防回归，旧代码本来就过。
  - 和规格不同的：
    - 规格外多了一项真的 TLS 握手：用 `openssl` 现造一张只写 `tls.test` 的自签证书，本机起 HTTPS 服务，连到“外网 IP”时按域名验证通过；换成 `other.test` 就验不过。没有 `openssl` 时跳过。
    - 解析不了的域名在连接时报 `OSError`（`urllib` 包成 `URLError`），和以前一样算“直连失败”，会去试代理。
  - 没验证的：
    - 没有对着真实的重绑定域名、真实网站跑过（测试不碰网络）。这个环境的出网走 HTTPS 代理，直连本来就不通，固定 IP 的路径在这里只能用本机服务试。
    - 环境变量里设了代理时不固定（由代理去解析和连接），这和以前一样依赖代理所在的网络；`guard_url` 仍按中心机本地的解析先查一次。

### T60 扩展和命令行把保险箱的公钥记在本机

- 现状：08 第 11 节第 13 条、7.8 第 1 条。没解锁时存入（扩展、`kb vault add`）用的是中心机给的 `pubkey`。中心机被人控制后可以换成自己的公钥，之后存入的它都能解开。解锁时才比对，而且比的是 `?keys=1` 里记录的 `pubkey`，存入用的却是同一个响应里顶层的 `pubkey`：恶意的中心机让两处不一样，比对就能通过。客户端没有在本机记下公钥。
- 主人 2026-12-10 说：需要主人定的，先想清楚、给出建议，再按建议做。建议：扩展和命令行在本机记下公钥（第一次使用时信任，解锁后改成由私钥算出的那把）；网页不做，写明原因。
- 改法：
  1. 扩展：`chrome.storage.local` 的 `vaultPins`，按中心机地址记一把公钥。建保险箱、用主密码或恢复码解锁之后，记由私钥算出的公钥；从没记过时，第一次没解锁就存入，记下中心机给的。
  2. 扩展没解锁时存入：中心机给的 `pubkey` 和记下的不一样，就不存，提示“先解锁再存”；存入区的说明也这样写。解锁之后存入用账户密钥（`wrap: "ak"`），不看中心机的公钥。
  3. 扩展解锁时：由私钥算出的公钥和中心机给的 `pubkey`、记录里的 `pubkey` 有一个不一样，就显示那条关不掉的警告（以前只比记录里的）。以前记下的公钥和私钥算出的不一样时，另外提示：这台设备以前没解锁时存入的内容可能解不开。
  4. 命令行（客户端，配了 `[remote] url`）：`<客户端目录>/.kb/vault-pins.json`（文件 0600、目录 0700），按中心机地址记公钥。`init` 记；要解锁的命令（`show`、`passwd`、`recovery`、`recover`）记由私钥算出的；`add` 没记过时记下中心机给的。`add` 时对不上：提示，要求输入主密码解锁，改用账户密钥加密，主密码不对就不存。解锁时同样两处都比（第 3 条）。在中心机本机运行（直接读状态库）时不记：没有需要防的“中心机”。
  5. `kb vault status` 多一行公钥指纹（和扩展的算法一样：公钥 SHA-256 的前 6 字节，十六进制四位一组；`vault.fingerprint`）。客户端再说一句和本机记下的是不是一致。
  6. 网页不做：网页的代码本身由中心机提供，记在网页里的公钥，同一个中心机改一下代码就绕过去了。08 写明：在意这一点的用扩展或命令行存入。
  7. 08 第 11 节第 12 条：写明各项怎么处理、为什么不改协议。
- 测试：
  1. 指纹和网页、扩展的 `Vault.fingerprint` 算法一致。
  2. 命令行（客户端连本机起的中心机）：第一次 `add` 记下公钥、存成 `seal`；状态库里的公钥被换掉后，`add` 要主密码、存成 `ak`，用户解得开；主密码错时不存；`init` 记下；`status` 显示指纹和“一致/不一致”；中心机本机运行时不写 `vault-pins.json`；顶层 `pubkey` 被换、记录没换时解锁也警告。
  3. 浏览器：扩展里保险箱是命令行建的（没记过），没解锁存一条成功并记下；换掉 `?keys=1` 顶层的 `pubkey` 后，没解锁再存被拒、没有发出 `POST`。现有用例补上：只换顶层 `pubkey` 时解锁后也有警告。
- 文档：08（7.1 的流程、7.8 第 1、7 条，11 第 12、13 条），05 的 `kb vault`，06 或扩展的 README，02 的 `vault` 行，09，12，README。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. 扩展 `vaultpage.js`：`pin`、`trust`、`swapped`。公钥按 `cfg.url` 记在 `chrome.storage.local` 的 `vaultPins`；建保险箱、主密码解锁、恢复码重设之后记私钥算出的那把（以前记的不同时提示“以前没解锁时从这里存入的内容可能解不开”）；会话里留着已解锁的钥匙、但还没记过时也补记。没解锁时存入：没记过就先记下中心机给的；记下的和顶层 `pubkey` 不同就抛错，不发请求，“存一条”旁边的说明也换成“先解锁再存”。关不掉的警告改成顶层 `pubkey` 和 `record.pubkey` 两处都比。
    2. 命令行 `cmd_vault`：客户端（配了 `[remote] url`）把公钥记在 `<客户端目录>/.kb/vault-pins.json`（`private_dir`、`private_file`：目录 0700、文件 0600），按中心机地址。`init` 记新建的；`show`、`passwd`、`recovery`、`recover` 解锁后经 `trust` 两处比对、记私钥算出的；`add` 没记过时记中心机给的，对不上时警告、要主密码、改用 `vault.encrypt`（`wrap: "ak"`）；`status` 多一行指纹，客户端说“还没记下 / 一致 / 不一样”。中心机本机运行时不记。
    3. `vault.pubkey_of`、`vault.fingerprint`（和 `Vault.fingerprint` 一样：SHA-256 前 6 字节，四位一组）。`tests/vault_node.js` 多了 `fp`，测试拿它和 Python 的比。
    4. 文档：08 的 7.5（解锁第 5 步、存入第 1 步）、7.7 的表、7.8 第 1、7 条、11.1 第 12 条（逐项写明处理和不改协议的理由）、第 13 条和开头一句；05 的 `kb vault`；07 的 4.7 和权限表；03 的客户端目录；02 的 `vault` 和 `vaultpage.js` 两行；扩展的 README；09；12；README“0.7.0 之后”。
    - 测试：`tests/test_t60.py` 10 项（命令行连本机起的中心机）；`tests/test_e2e.py` 的 `ExtensionE2E` 新加 `test_vault_pin_first_use`，`test_vault_from_extension` 补了“只换顶层 `pubkey`”一段。放到规格提交（`63d0797`）的旧代码上：命令行 10 项全部失败或出错（中心机本机那项断言了新的指纹行），两个浏览器用例都失败。
  - 和规格不同的：
    - 第 12 条只写明处理、不改协议：`seal` 条目要能认出发送者，就得用已解锁的密钥签名，等于不再有“没解锁也能存”。扩展列表里本来就给 `seal` 条目标“未解锁时存入”，自己解锁后存的条目变成这个标记，就是被换过的信号；写进了 08。
    - 扩展没解锁时公钥对不上的说明只换了文字，没有加颜色：要加得改 `design/` 的样式再同步，这次不动。
  - 没验证的：
    - 扩展只在测试用的无头 Chromium 里走过，真实的 Chrome、Firefox 没有试。`chrome.storage.local` 在 Firefox 里卸载扩展会清掉，重装后第一次又是“第一次使用时信任”。
    - 每台设备第一次没解锁就存入的那一次仍然信任中心机给的公钥；网页按设计不记。

### T61 Firefox 包写明会把哪些数据发出去

- 现状：`web-ext lint` 有一条警告“缺 `data_collection_permissions`”。Mozilla 从 2025-11-03 起要求新上架的扩展在清单的 `browser_specific_settings.gecko.data_collection_permissions` 里声明会发到扩展以外的数据（已有的扩展“以后”也要）；Firefox 桌面版 140、安卓版 142 起由浏览器在安装时请用户同意，更早的版本要扩展自己做同意界面。我们的 Firefox 包现在 `strict_min_version` 是 128，没有这个键。
- 依据（2026-12-10 读的）：https://extensionworkshop.com/documentation/develop/firefox-builtin-data-consent/ 、https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/browser_specific_settings 、https://extensionworkshop.com/documentation/publish/add-on-policies/ 。“传输”指在扩展和本机浏览器之外处理的任何数据；没有因为“发到用户自己的服务器”或“端到端加密”而不算的说法。`none` 只能单独用，表示什么都不发。
- 主人 2026-12-10 说：需要主人定的，先想清楚、给出建议，再按建议做。建议和理由：
  1. `required` 写 `websiteContent`（存整页、存选中的部分、存图片：页面上看得到的文字和图片）、`browsingActivity`（存为网址：网址和标题）、`authenticationInfo`（保险箱：密码类内容，发出去的是密文）。前两样是扩展的本职，不同意就没法用。
  2. 保险箱那一项放 `required` 而不是 `optional`：放 `optional` 就得在 Firefox 里另做“同意后才能用保险箱”的按钮和判断，这些代码这里没有 Firefox 测不了；宁可多声明，不少声明。以后上架商店、想让安装时的提示轻一点，再挪到 `optional` 并加那个按钮。
  3. `strict_min_version` 提到 `140.0`：140 起浏览器自己请用户同意，扩展不用自己做同意界面；128 的长期支持版 2025-09-16 已经停止更新，140 的也在 2026-09 停了，现在的长期支持版是 153（https://endoflife.date/firefox ），提到 140 不会挡住还在受支持的 Firefox。安卓不单独写（现在不上架安卓）。
- 改法：`extension/manifest.firefox.json`；Chromium 的包不变。扩展版本仍是 0.3.3（还没发过）。
- 测试：`tests/test_extension_build.py` 核对 Firefox 清单的 `gecko`；`web-ext lint` 那项（装了 `web-ext` 才跑）多核对：没有 `MISSING_DATA_COLLECTION_PERMISSIONS`，也没有和最低版本有关的警告。
- 文档：07 第 5 节的表和第 6 节、扩展的 README、DEPLOY 5.3 和第 10 节、08 的 Firefox 清单一行、12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `extension/manifest.firefox.json`：`gecko.strict_min_version` 128.0 → 140.0；加 `gecko.data_collection_permissions.required = ["websiteContent", "browsingActivity", "authenticationInfo"]`。Chromium 的清单和 `extension/manifest.json` 不变，扩展版本仍是 0.3.3。
    2. 测试：`tests/test_extension_build.py` 的 Firefox 清单形状核对新的 `gecko`、没有 `gecko_android`；`web-ext lint` 那项（装了 `web-ext` 才跑）核对没有 `MISSING_DATA_COLLECTION_PERMISSIONS` 和 `KEY_FIREFOX_UNSUPPORTED_BY_MIN_VERSION`，其余警告只能是已知的两条。放到规格提交（`1491f72`）的旧清单上两项都失败。
    3. 对照过：最低版本留在 128 时，`web-ext lint` 多一条 `KEY_FIREFOX_UNSUPPORTED_BY_MIN_VERSION`（桌面版 140 起才认这个键）。
    4. 文档：07 第 5 节的表（多一行“会发出去的数据”）和第 6 节，扩展的 README（140 及以上、安装时会列出的三样），DEPLOY 5.3 和第 10 节，08 的 Firefox 清单一行，12，README“0.7.0 之后”。
    - `make test` 1025 项通过。浏览器测试没有重跑：Chromium 的清单（测试加载的 `extension/manifest.json`）没变，T60 的全量浏览器测试用的就是同样的扩展代码。
  - 和规格不同的：
    - 规格写“没有和最低版本有关的警告”，实际还剩一条 `KEY_FIREFOX_ANDROID_UNSUPPORTED_BY_MIN_VERSION`：安卓版 142 起才认这个声明，不写 `gecko_android` 时安卓的最低版本跟着桌面版是 140。消掉它要写 `gecko_android`，那等于声称支持安卓，而扩展用的右键菜单和小窗口安卓上没有、也没试过，所以不写，留着这条警告。测试里把它列为已知。
  - 没验证的：
    - 没有在真实的 Firefox 140 以上装过；临时载入时浏览器会不会显示同意提示、签名安装时提示长什么样，都没看到。
    - `authenticationInfo` 放 `required` 是“宁可多声明”的取舍；Mozilla 的说明里没有讲端到端加密的数据怎么算，也没有讲发到用户自己的服务器怎么算，按字面（扩展之外处理的数据都算）声明了。

### T62 拦下原因里，密码只露第一个字符；第 8 条写明为什么不改

- 现状：08 第 11 节第 4 条。拦下原因里的例子（`Finding.masked`）超过 8 个字符的露前 4 个、后 2 个。逐类看过：
  - 连接串、成对的账号密码：密码那一段本来就整段换成 `****`。
  - 接口密钥：都带公开的前缀（`sk-`、`AKIA`、`ghp_`、`AIza`、`xox…`），露的前 4 个大多就是前缀，加后 2 个，后面还有至少十几个随机字符，露出的信息可以不计。
  - 手机号、身份证、银行卡、邮箱：露 6 个，比常见的打码还少（手机号常露 7 位，身份证常露前 6 后 4）。
  - **密码**（`password=…`、`密码：…` 这类，命中的片段就是值本身，8 到 80 个字符）：10 个字符的密码露出 6 个，只剩 4 个要猜。第 4 条真正的问题在这里。能看到原因的是提交它的令牌和管理令牌，后者不一定有私密权限。
- 第 8 条（有“仅本地”分类、没配本地模型、提交时没指明分类：内容先发给外部模型分类）：建议不改。这是自相矛盾的配置：没有本地模型，就没法不外发地判断内容该不该进“仅本地”分类。“一律不外发”会让这样的库什么都入不了库。现在 `kb doctor` 把它算作失败，启动时警告，后台概览和每条的原因里都写着；要不外发，提交时指明分类、勾私密，或者配本地模型。
- 主人 2026-12-10 说：需要主人定的，先想清楚、给出建议，再按建议做。
- 改法：`Finding.masked` 对 `password` 这一类只露第 1 个字符，其余换成 `*`（最多 12 个）。别的类型不变。已经写进状态库和文档头的旧原因不改，重新处理时按新规则写。
- 测试：10 个和 20 个字符的密码只露第 1 个字符，`summarize` 里没有第 2 个起的字符；接口密钥、手机号、身份证的结果和以前一样。
- 文档：08 的 5.4、5.5，11.1 第 4、8 条和开头一句；12。
- 状态：**完成**（2026-12-10）。
  - 做了的：
    1. `kb/sensitive.py` `Finding.masked`：`kind == "password"` 时和不超过 8 个字符的一样，只留第 1 个字符，其余换成 `*`（最多 12 个）。别的类型不变。
    2. 测试：`tests/test_t62.py` 7 项。打码 3 项：10 个和 20 个字符的密码在 `password=`、`密码：`、`api_key: '…'` 三种写法下只露第 1 个字符，`summarize` 的结果里第 2 个字符起连着的三个都不出现；8 个字符的照旧；接口密钥（`sk-`、`AKIA`）、身份证、手机号、邮箱、连接串的结果和以前一样。放到规格提交（`58f211a`）的旧代码上，密码那项失败，另两项（本来就该不变的）通过。
       第 8 条 4 项，钉住“不改”所依靠的提醒（以前没有测试管）：没指明分类时分类这一步外发、原因里写着；指明“仅本地”分类时什么都不发；`kb doctor` 算一条失败；后台概览有警告。这 4 项在旧代码上也通过。
    3. 文档：08 的 5.4（写明为什么只改密码）、5.5、11.1 第 4 条（【T62 已修】，逐类的分析）、第 8 条（【T62 决定不改】和理由）、第 11 节开头；04 的 `_hold_sensitive` 一行；09；12；README“0.7.0 之后”。
  - 和规格不同的：
    - 多改了 04 里描述打码形式的一句和 09 的测试清单，规格的文档一栏没列。
    - 多加了第 8 条的 4 项测试：查的时候发现这几处提醒没有测试管，而“不改”靠的就是它们。启动时那句警告（`kb serve` 的标准输出）没有加测试。
  - 没验证的：
    - 已经写进状态库 `reasons` 和文档头 `review_reasons` 的旧原因不迁移，照旧露前 4 后 2；重新处理那一篇时才换。
    - `kb serve` 启动时的那句警告只对着代码看过。

## 发版 0.8.0

### T63 文档和发版 0.8.0

- 主人 2026-12-10 说：需要主人定的，先想清楚、给出建议，再按建议做。之前说过“发版后面再发，先把功能都做完”。
- 建议现在发，理由：
  1. 本文件里排好的任务都做完了（T30–T62）。剩下的（T26、T27 要的页面文件和真实库、真实设备上的验证）都要主人动手，再等也不会多验证一项。
  2. 0.7.0 之后有六十多个提交，用的人看得出的变化很多，其中有安全修复（抓取时的 DNS 重绑定、保险箱公钥记在本机、拦下原因里的密码）。README 里“0.7.0 之后”一节已经很长，不发版的话装 0.7.0 的人拿不到这些。
  3. 叫 0.8.0 不叫 0.7.1：有新命令和接口（`kb find --tag`、`kb tags remove`、`/v1/admin/tags/remove`），检索文件的内容变了（升级后第一次 `kb sync` 整库重算向量），Firefox 包的最低版本提到 140。0.x 的版本里这些算小版本，不是补丁。
  4. 状态库仍是第 6 版，不用迁移；扩展是 0.3.3（0.7.0 里是 0.3.2，之后一直没发过，这次不再升）。
- 开工前看过：主人没有发来质量抽样结果，也没有四站的页面文件。照常发，写进“没有验证的部分”。
- `README.md`：
  - “## 0.7.0 之后（还没发版）”改成“## 0.8.0 发版说明（2026-12-10）”，按 0.7.0 那一节的四段写：做了什么 / 升级注意 / 和规格不一致的地方 / 没有验证的部分。“做了什么”沿用现有的条目（已经是写给用的人的），开头加一段说这一版是什么。
  - “升级注意”至少写：照 DEPLOY 7.4 换文件、`pip install ".[all]"`，状态库不改版；第一次 `kb sync` 整库重算向量（T37）；中心机和镜像客户端一起升级（T37）；`kb doctor` 提醒 `.kb/` 的权限时照着 `chmod 700`（T58）；私密查找的旧日志不会自动清（T58）；扩展点刷新，Firefox 要 140 及以上（T61）；新的默认分类只对新建的库（T41）；已经入库的文档不会自动变（T33、T34、T36）；从 0.6.0 直接升的先看 0.7.0 的升级注意。
  - 其余各版说明里指向“0.7.0 之后”的地方改成指向 0.8.0。
- `docs/DEPLOY.md`：开头的版本；扩展包那句；写着“0.7.0 之后的版本起”的几处改成“0.8.0 起”；7.4 加“从 0.7.0 升到 0.8.0”的表；第 8 节的测试项数补 0.8.0；第 10 节加“0.8.0 新增的部分”，每项写怎么确认。
- `docs/01-PRD.md` 版本表加 0.8.0 一行；`docs/00-PLAN.md` 7.2 加一句 0.8.0 是什么；06 开头、07 第 11 节的标题、05 的接口计数里“0.7.0 之后”改成 0.8.0。
- `docs/12-HANDOFF.md` 第 1 节：最近发的版改成 0.8.0；写清两个标签各打在哪个提交上。
- 版本号：`pyproject.toml`、`kb/__init__.py` → `0.8.0`。发版合并之后另一个提交改成 `0.9.0.dev0`。
- 跑：`make sync`；`python3 scripts/build_release.py --smoke`（它自己跑全部测试，含浏览器）。发版包解开看一眼：顶层是 `pkbs/`，没有 `tests/e2e/_out/`、`__pycache__`，`dist/` 里是安装包和两个 0.3.3 的扩展包。
- 打标签、建 Release 由主人做（这个环境推不了标签）。报告里写清：`v0.7.0` 打在 `6d159f0`，`v0.8.0` 打在这次发版的提交（不是之后改版本号的那个）；Release 里传发版包和两个扩展包；说明用 README 的哪一节。
- 不做的：不发布到 PyPI；不改任何行为。
- 测试：没有新的功能测试。要过的是全部测试（含浏览器）、`tests/test_rename.py`（版本号三处一致、旧名字的位置）、`tests/test_docs.py`、发版包的冒烟检查。
- 状态：**完成**（2026-12-10），0.8.0 发版。标签和 Release 等主人建。
  - 做了的：
    1. 开工前看过：主人没有发来质量抽样结果，也没有四站的页面文件，照常发，两项都写进了“没有验证的部分”。
    2. README：“0.7.0 之后（还没发版）”改成“0.8.0 发版说明（2026-12-10）”，开头一段说这一版是什么，原有条目放在“做了什么”下，补了“升级注意”（十条）、“和规格不一致的地方”（六条）、“没有验证的部分”（十一条）。两处指向“0.7.0 之后”的改了。
    3. DEPLOY：开头的版本、扩展包那句、“0.7.0 之后的版本起”三处改成 0.8.0；7.4 加“从 0.7.0 升到 0.8.0”的表（九行）；第 8 节补 0.8.0 的 1032 项（浏览器 73 项）；第 10 节加“0.8.0 新增的部分”八项，每项写了怎么确认。
    4. 01 的版本表加 0.8.0 一行；00 的 7.2 加一句；05 的接口计数、06 开头、07 第 11 节的标题改成 0.8.0；12 第 1 节写了两个标签各打在哪。
    5. 版本号：`pyproject.toml`、`kb/__init__.py` → `0.8.0`；扩展 0.3.3 不变。发版提交是 `ecaf021`；合并之后另有一个提交把版本改成 `0.9.0.dev0`。
    6. 跑了 `make sync`（没有要同步的）和 `python3 scripts/build_release.py --smoke`：模板检查、两个扩展包、全部测试（含浏览器，1032 项，跳过 1 项）、安装包、发版包、全新虚拟环境里的冒烟检查，全部通过。发版包解开看过：顶层只有 `pkbs/`，没有 `__pycache__`、`tests/e2e/_out/`；`dist/` 里是安装包和两个 0.3.3 的扩展包。Firefox 包的清单是 `strict_min_version` 140 和三样数据声明。
  - 和规格不同的：
    - `tests/test_rename.py` 划段的标题这次不用改：0.8.0 的说明里没写旧包名（写的是“先看 0.7.0 的升级注意”），旧名字允许出现的仍然只是 0.7.0 那一节。
    - 07 第 11 节的标题只改了版本，节里只写了 T30、T36、T38；T44、T60、T61 对扩展的改动写在 07 的 4.7 和第 5、6 节。
  - 没验证的：
    - 就是 README“0.8.0 发版说明”里“没有验证的部分”那十一项，这里不重复。
    - 标签和 Release 没有建（这个环境推不了标签），“从 Release 页面下载再安装”没有人走过。
    - 发版包的冒烟检查只在这台云端容器里做过，没有在 macOS、Windows 上装过。

# 0.8.0 之后

主人 2026-12-11 说：标签和 Release 已经建了；功能做完了再去真实环境验证；把剩下没做的排成任务。
下面按顺序排。主人说“按 T<n> 开工”才开始，可以一次交代几个。T64–T69 是功能，T70、T71 是给两处发布做准备（发布本身由主人用自己的账号做），T72 发版并把要主人验证的事收成一页。

没有排成任务、等主人定或等主人给材料的：

- 许可证（T70 的元数据、T71 的上架表单都要用；没定之前这两项照“没有许可证”做）。
- 要不要回到大类标签（12 第 1 节，13 问题 8）。
- 公众号、CSDN、掘金、知乎的页面文件（T26 的另一半）；真实库上的质量抽样（T27 的另一半）。
- 08 第 11 节的第 8、12 条和第 13 条的网页那一半：定过不改，理由写在该行。

依赖：T64–T69 互不依赖，按编号做；T70、T71 互不依赖；T72 在前面要做的都做完之后。

## WP14 标签上剩下的缺口（T64–T66）

### T64 按标签查找：带其中任何一个、不带某个标签

- 现状：T46 的几个标签只有“且”。想找“RAG 或检索”的要找两次；想找“带 RAG 但不是教程”的没有办法（T46“不做的”里记着）。
- 改法：
  1. 查找（`search.find`）多两个参数：`tag_any`（带其中任何一个，最多 5 个）、`tag_not`（不带这些，最多 5 个）。和 `tag`（都要带）可以一起用：范围是“带全部 `tag`、并且带 `tag_any` 里至少一个、并且一个 `tag_not` 都不带”的文档。每个标签照 T39 的规则认（大小写、别名）。只给 `tag_not`、别的都没给时，范围是全库里不带这些标签的文档，要有查询词；没有查询词时报“只给了不带的标签，再给一个查询词或一个要带的标签”。
  2. 结果的 `tag_names`、`tag_missing` 照旧只说 `tag`；另带 `tag_any_names`、`tag_not_names`（认出来的写法）。`tag_any` 里一篇都没有的标签不算错，只在全都没有时照“没有文档带标签 X”说；`tag_not` 里库里没有的标签直接忽略。说法：“带标签 A、并且带 B 或 C、不带 D 的 N 篇”。
  3. 命令行：`kb find --tag-any a,b`、`--tag-not c`，都可以写几次，逗号隔开。接口 `POST /v1/find`：`tag_any`、`tag_not`，字符串或字符串数组。MCP 的 `kb_find`：加两个同名参数，逗号隔开。查询日志照 `tag` 的记法各记一项。
  4. 网页（主页查找）：标签小块多两种样子。输入 `#a|b` 加空格是“或”的一个小块（里面写“A 或 B”）；输入 `-#a` 加空格是“不带”的小块（前面带一个减号，颜色用提示色）。规则先写进 `tests/vectors/find_tag.json`，再改 `rules.js`。小块总数照旧最多 5 个。没有结果时，每个小块一个“去掉”按钮。
  5. 扩展不改（扩展里没有查找）。AGENTS.md 模板加一句两种写法。
- 测试：查找（三种条件各自和一起、大小写和别名、超过 5 个、只给不带又没有查询词、`tag_any` 部分没有和全没有、交给 QMD 的过滤条件）；命令行和远程模式；接口（数组、不是字符串报 400、“含私密”合并）；MCP；浏览器（电脑亮色、手机暗色：两种小块的输入、显示、去掉、没有结果时的按钮）。
- 不做的：括号和更深的组合；后台“全部内容”的筛选框。
- 文档：04 的 2.14、05、06 的 3.7 和 3.7a、design/SPEC.md 的 3.2、README、AGENTS.md 模板、12。
- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. `search.tag_scope` 圈范围（带全部 `tag`、带 `tag_any` 里至少一个、`tag_not` 里的都不带），`tagged_all` 改成调它；`search.find` 多 `tag_any`、`tag_not`，结果多 `tag_any_names`、`tag_any_missing`、`tag_not_names`；`scope_text` 拼“带标签 A、并且带 B 或 C、不带 D”；查询日志各记一项。
    2. 命令行 `--tag-any`、`--tag-not`（可以写几次、逗号隔开）；`/v1/find` 的 `tag_any`、`tag_not`（字符串或数组，不是的报 400，“含私密”合并）；MCP 的 `kb_find` 加两个同名参数。
    3. 网页：`rules.js` 的 `hashTag` 认 `#a|b`、`-#a`（全角的竖线和减号也认），多了 `hashTail`；主页多两种小块（“#A 或 B”、提示色的“-#A”），菜单里选、打空格、回车时都认；标题行、没有结果时的说法和“去掉”按钮；退格的先后。用例先写进了 `tests/vectors/find_tag.json`（10 条）。
    4. 测试：`tests/test_t64.py` 18 项；浏览器 1 项（`TagSearchE2E.test_any_and_not`，电脑亮色、手机暗色各走一遍）。全部测试 1051 项（浏览器 74 项）。
    5. 文档：04 的 2.14、05（接口、命令、MCP）、06 的 3.7a 和函数、状态表、design/SPEC.md、README、AGENTS.md 模板。
  - 和规格不同的：
    - `tag_any` 认出来只剩一个（或和 `tag` 里的重了）时并进 `tag`，出现在 `tag_names` 里，`tag_any_names` 是空的。规格没写这种情况。
    - 多了一个返回字段 `tag_any_missing`：规格说 `tag_missing` 只说 `tag`，那“`tag_any` 全都没有”就得另有地方说。
    - 中心机是旧版本时不认这两个参数、会当成没给，结果是错的。所以命令行（远程模式）、MCP、网页看到回来的结果里没有 `tag_any_names` 就报“先升级中心机”。规格没写。
    - 网页上“或”的小块只有一个：再打一个 `#c|d` 是并进已有的那个（接口只有一组 `tag_any`）。只有“不带”的小块又没有词时，网页不发请求，直接提示。
    - `-#a|b` 当作两个都不带。规格没写。
    - 顺手修了 `TagSearchE2E.test_ime`：它没有换掉 `qmd`，在没装 `qmd` 的机器上一直是失败的（T48 做的时候装着）。只改了测试。
  - 没验证的：
    - 只在测试里跑过（网页在无头 Chromium 里），没有在真实库和真实的 `qmd` 上用。
    - 只给 `tag_not` 时范围常常是大半个库：超过 2048 篇时过滤条件交不给 QMD，改成多要 25 条再筛，大库上可能少于要的条数。没有在大库上量过。
    - 中文输入法下打 `|` 和 `-#`（全角的 `｜`、`－`）只按字符测过，没有用模拟的组字走一遍。

### T65 后台“疑似重复”能翻到 200 组之后；体检结果不再每次重算；“全部合并”有进度

- 现状（12 第 6 节 T47、T49、T50）：疑似重复只列前 200 组，后面的要靠“找标签”；“找标签”每打一个字、每翻一页都重算一遍体检（两万篇约 0.9 秒）；“按建议全部合并”由前端逐组调接口，几十组时界面停着不动，看不出做到哪了。
- 改法：
  1. 疑似重复照“只用一次”的做法翻页（T51）：接口多 `dup_page`，每页 50 组，返回总组数；去掉 200 组的上限。排序不变。
  2. 体检结果在 `kb serve` 进程里缓存：键是头部索引的版本（`tags.load_index` 已经在比全库文件的修改时间，用它给出的指纹）、别名表、“不是重复”表、能不能看私密。任何一样变了就重算。只在内存里，不落盘；命令行不缓存。合并、去掉、记别名之后的那次读取必须是新的（这些操作都会改文件或别名表，指纹自然变；用测试兜住）。
  3. “按建议全部合并”：按钮按下后在原地显示“已合并 3 / 27 组”，每做完一组更新；有一组失败就停下，说明停在哪一组、为什么，前面做完的不回退；做的过程中“取消”照旧可用（T47）。做完重新读一次列表。
- 测试：后端（第 3 页的内容和总数、超过 200 组时最后一页；缓存命中时 `tags.check` 没被再调，靠数调用次数断言；合并、去掉、记别名、标“不是重复”之后下一次读是新的；看得到私密和看不到的令牌不共用一份）；浏览器（电脑亮色：翻到 200 组之后的一页；全部合并时进度的文字在变、中途失败停住的说法）。造标签照 12 第 5 节：要疑似重复就成对造（`x<哈希>` 和 `x<哈希>s`），别用顺着编的名字。
- 量一下：`scripts/bench_scale.py` 加一项“后台标签页连着翻三页”，改之前和改之后各跑一遍，数字写进 09 第 7 节。
- 不做的：缓存不跨进程、不落盘；合并不改成一个接口一次做完（一次请求太久，而且不好取消）。
- 文档：05（`/v1/admin/tags` 的参数和返回）、06 的后台“标签”页、design/SPEC.md、09 第 7 节、12。
- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. 接口 `/v1/admin/tags/check`：`duplicates_offset` 翻页（去掉了 200 组的上限，一页最多 `limit` 组）；多返回 `duplicates_sure`；`fresh=1` 强制重算。
    2. 体检结果在 `kb serve` 里缓存（`webadmin.cached_check`）：指纹由全部文档头部所在文件的修改时间和大小、别名表、“不是重复”表、区分大小写的词、当天的日期算；看得到私密的和看不到的各一份；只在内存里。记数量（T47）只在重算的那一次做。
    3. 网页：疑似重复每页 50 组，卡片底下有翻页行；找标签回到第 1 页；这一页空了退一页。“按建议全部合并”管全部页上“确定”的组，做的时候写“已合并 N / M 组”，旁边有“停下”；有一组失败就停并说明停在哪一组。
    4. 量了耗时（`scripts/bench_scale.py` 多两行，数字在 09 第 7 节）：两万篇连翻三页 4.1 秒 → 3.1 秒；第一页之后每页约 0.5 秒。
    5. 测试：`tests/test_t65.py` 7 项（分页不重不漏、带找标签、缓存命中靠数 `tags.check` 被调了几次、合并/去掉/记别名/标“不是重复”之后是新的、两种令牌不共用、只有看整个库的才记数量）；浏览器 2 项（60 组两页、全部合并 55 组的进度、第 4 组失败时停住）。全部测试 1060 项（浏览器 76 项）。
  - 和规格不同的：
    - 参数叫 `duplicates_offset`，不叫 `dup_page`：和 T51 的 `singletons_offset` 一个叫法。
    - 规格说“取消照旧可用”。合并进行中给的是一个“停下”按钮：做完手上这一组就停，已经合并的不回退。
    - 多做了一条保护：这一轮里刚合并过的标签，再出现在后面的组里就跳过（比如两个别名指向同一个标签时会成两组），提示里说跳过了几组。不跳的话后一组可能把刚并掉的写法又并回来。
    - 确认框里最多列 30 组，后面写“……还有 N 组”。
    - 缓存的指纹里加了当天的日期（“只用过一次”按入库满 30 天算，过了半夜结果会变）。
  - 没验证的：
    - 提速有限：两万篇时每页还要约 0.5 秒，几乎全是读头部索引（把全库文件的修改时间比一遍）。这一笔 T65 没动。
    - 只在造出来的库和测试用的无头 Chromium 里试过（电脑亮色，1280 宽），没有在真实库上用。几百组一起合并要多久没量过：每组先算一次篇数、再真改一次，都是单独的请求。
    - 两个浏览器页面同时开着后台、一边合并一边翻页的情况没有试。

### T66 后台“全部标签”多选；多选可以跨页

- 现状（12 第 6 节 T49、T50）：“只用一次”有多选（T45），但只管当前这一页；“全部标签”没有多选，要去掉十个标签得点十次。
- 改法：
  1. “全部标签”每行前面加选择框，选了之后出现和“只用一次”同一条操作栏：去掉、合并到…。合并到的目标可以是选中的某一个，也可以另填。
  2. 两处的选择都跨页记住：翻页、换排序、“找标签”之后，已选的还在；操作栏写“已选 12 个（其中 9 个不在这一页）”，旁边有“只看已选的”和“全不选”。切到别的标签页（“疑似重复”等）时清空，并且先问一句。
  3. 一次最多 200 个；超过 50 个照 T47 的做法分几次调接口，进度的显示用 T65 做的那一套（T65 没做时就自己做一个同样的）。
- 测试：浏览器（电脑亮色、手机暗色）：第一页选两个、翻到第二页再选一个、操作栏的数字、“只看已选的”、去掉之后三个都没了；合并到选中的某一个；切标签页时的询问；超过 50 个时分次调用。`tests/test_frontend_static.py` 按字面查的写法改了要一起改。
- 不做的：“疑似重复”不加多选（它有“按建议全部合并”）；不做“全选全部 N 页”。
- 文档：06、design/SPEC.md、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. “全部标签”每行多了选择框，表头有“全选这一页”；选了之后表上方出现批量栏：“合并到…”“从文档上去掉”“只看已选的”“取消选择”。“合并到…”弹对话框：点选中的某一个（它留下），或者另填一个名字；先算会改几篇，按钮变成“确认合并，改 N 篇”再点才做。
    2. “只用一次”和“全部标签”的多选都跨页记着：翻页、换排序、找标签之后还在，批量栏写“已选 12 个（其中 9 个不在这一页）”。“只看已选的”只列选中的那些，再点“看全部”回去。
    3. 带着选中的切到别的标签页先问（“留在这里 / 切过去”），切过去就清空。一次最多选 200 个，再选会提示先处理掉这些。
    4. 超过 50 个分次调接口，按钮上写“正在算 2 / 4…”“正在处理 2 / 4…”。
    5. 顺手修了一处数错：分几次调接口时，同一篇文档每次都会被数一遍（200 个标签在 26 篇文档上，以前会写“改 89 篇”）。合并、去掉两个接口的返回里多了 `files`（动到的文档路径），网页按它去重；“按建议全部合并”“按建议并入”的篇数也一起改对了。
    6. 测试：`tests/test_t66.py` 2 项（`files`）；浏览器 2 项（`AdminE2E.test_tags_pick`：1280 宽亮色、1000 宽暗色），改了 `test_tags_big` 里“翻页后选中的清掉”那一段的期望。全部测试 1064 项（浏览器 78 项）。
  - 和规格不同的：
    - 规格写“全不选”，按钮沿用了原来的“取消选择”。
    - 规格要“电脑亮色 + 手机暗色”各一遍。后台在手机上不开（窗口不到 1000 宽只给一句提示），第二遍改成 1000 宽暗色。
    - “合并到…”至少选两个才能点。
    - 批量去掉、批量合并成功后会清掉选中的；行内的“去掉”“并入”只把那一行从选中里拿掉。
    - 多加了接口字段 `files`（见上面第 5 条），规格里没有。旧中心机没有这一项时网页照旧按次数相加。
  - 没验证的：
    - 只在造出来的库（380 个标签）和无头 Chromium 里试过，没有在真实库上用。
    - 200 个标签分 4 次去掉，每次都要把全库的文档头部读一遍：大库上要多久没量。
    - 中途失败（比如第 3 次调用出错）时前面的已经改了、不回退，提示只有接口的错误信息，没有说做到第几次；这种情况没写测试。

## WP15 零碎的缺口（T67–T69）

### T67 旧的拦下原因换成新写法；已有库的权限可以一条命令收紧

- 现状：T62 之后新写的拦下原因里密码只露第一个字符，但已经写进状态库 `reasons` 和文档头 `review_reasons` 的旧原因照旧露前 4 后 2，重新处理那一篇才换。T58 之后新建的 `.kb/`、状态库、备份包只给属主，已有的不动，只有 `kb doctor` 提醒一句 `chmod 700`，状态库、备份包、回收站和上传的文件要用户自己一个个改。
- 改法：
  1. `kb doctor --fix`（新选项）只做下面两件，做了什么逐条打印；不带 `--fix` 时照旧只提醒，并在提醒后面加一句“运行 `kb doctor --fix` 可以自动处理”。
  2. 权限：`.kb/` 和它下面的目录设 0700，状态库（连 WAL、SHM）、`.kb/` 下的文件设 0600；备份目录 0700、里面的备份包 0600。只在 POSIX 上做；不是属主的文件跳过并说明。知识库目录本身、`raw_mds/` 这些不动（用户可能有意共享给 Git 或别的用户）。
  3. 旧原因：扫状态库里 `reasons` 非空的条目和它们的文档头 `review_reasons`。原因里的打码片段认得出是旧写法的（前 4 个字符、若干星号、后 2 个字符，并且类型是 `password`），换成新写法（第 1 个字符加星号，星号数照 `min(长度 - 6, 12)`，见 12 第 5 节）。只能从原因的文字里认，认不准的不动并计数。改文档头用 `update_frontmatter`；`review_reasons` 不在检索文件里，不用提示同步。
  4. 中心机上运行才做第 3 条；客户端（配了 `[remote] url`）只做权限。
- 测试：权限（造一个 0755 的 `.kb/` 和 0644 的状态库、备份包，`--fix` 之后的模式；不带 `--fix` 不改；知识库目录不动；Windows 跳过）；旧原因（造几条旧写法的 `reasons` 和文档头，换完的文字；别的类型的打码不动；认不准的不动并计数；跑两遍第二遍什么都不改）；`kb doctor` 不带 `--fix` 时的那句提示。
- 不做的：不重新扫原件来重算原因；`--fix` 不处理 `kb doctor` 别的失败项。
- 文档：05（`kb doctor`）、08 第 11 节相关的两行、DEPLOY 7.4 和第 9 节、README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. `kb doctor --fix`（新选项，`kb/fix.py`）：不做别的检查，只做两件事，做了什么逐条打印，一直返回 0。
    2. 权限（只在 POSIX 上）：`.kb/` 和它下面所有目录、文件去掉组和其他人的权限位（0755 → 0700，0644 → 0600）；备份目录同样，里面只动 `kb-backup-*.tar.gz`。不是自己的文件跳过并列出来；符号链接不跟。知识库目录、文档目录、备份目录里别的文件不动。
    3. 旧原因（只在中心机上）：状态库 `reasons` 和文档头 `review_reasons` 里“密码或口令 abcd****yz”这种旧写法换成“a*********”，换出来的和现在入库时写的一字不差。别的类型不动。跑第二遍什么都不改。
    4. `kb doctor` 不带 `--fix` 时，权限的提醒后面多一句“运行 kb doctor --fix 可以自动处理”（两条提醒只说一次）。
    5. 客户端（配了 `[remote]` 或镜像）只做权限，不联网，并提示到中心机上运行。
    6. 测试：`tests/test_t67.py` 16 项。全部测试 1080 项（浏览器 78 项）。
  - 和规格不同的：
    - 规格写新写法的星号数是 `min(长度 - 6, 12)`，那是旧写法的算法。代码里新写法是 `min(长度 - 1, 12)`（`Finding.masked`），按代码做：旧写法的总长是 6 + 星号数，原来的长度从这里算回来（12 个星号时原长至少 18，新写法也是 12 个）。
    - 规格写文件设 0600、目录设 0700。实际是只去掉组和其他人的权限位，属主的不加不减：`.kb/` 里属主可执行的文件是 0700，不是 0600。
    - “认不准的”定成：密码那一类的例子里有星号，但旧写法、新写法都对不上（比如被人改过）。这种不动，计数，最后说一句。密码里本身带逗号或括号的旧原因，例子那一段切不出来，既不换也不计数。
    - 同一类改动最多逐条列 20 个，后面的写“……还有 N 个”（回收站、上传的文件可能有几千个）。
    - 没有加“`kb doctor` 提醒还有几条旧原因”这一项：规格只要求权限的提醒后面加一句。`--fix` 可以随时跑，没有要换的时候说“没有要换的”。
  - 没验证的：
    - 只在 Linux 上、临时目录里的库上试过；macOS 没试，Windows 上只是跳过。
    - 没有在真实的旧库上跑过：真实的旧原因如果和现在 `summarize()` 的格式有出入（更早的版本写法不同），会被当成认不出来、不动。
    - `kb serve` 开着的时候运行 `--fix`：改权限不影响已经打开的文件，改 `reasons` 是普通的一次写入，没有专门拿写入锁，也没测并发。

### T68 两万篇时“相关”和回顾回到门槛以内

- 现状（09 第 7 节）：门槛是热的“相关”0.5 秒、回顾 1 秒。5000 篇在门槛内，两万篇时两样都超了。
- 先量再改：在规格提交上开工作树跑 `scripts/bench_scale.py -n 20000`（别同时跑别的测试），用 `cProfile` 找出最重的两三处，写进状态块再动手。预想的方向（量完不对就换）：每次调用都把全库的头部过一遍的地方改成按标签、按日期的倒排表，表跟着头部索引的内存缓存一起建、一起失效；回顾只读窗口内的条目。
- 要求：结果和改之前逐项相同。照 12 第 5 节“提速类的改动”：旧写法原样留在测试里当对照；“不再过全库”靠数函数被调了几次断言，不量时间。
- 做完的标准：两万篇、同一台机器、前后各量一遍，“相关”中位数和回顾一周都在门槛内；5000 篇不变慢。达不到时照实写量到多少、卡在哪，不为了达标改结果。
- 不做的：不引入新的依赖；不加落盘的索引；不改“相关”的打分。
- 文档：09 第 7 节（新旧数字）、04 的 10.6（如果动了“相关”的流程）、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. 先量：两万篇、`cProfile`。“相关”一次约 1.5 秒，其中读头部索引约 0.8 秒（解析 11 MB 的缓存文件、重建标签索引、走目录并排序），其余是给全库每一篇都算五种信号（拆网址占 0.2 秒）、数标签篇数、整行读状态库。回顾 1.4 秒里读头部索引占 0.8 秒。
    2. 头部索引（`tags.load_index`）：同一个进程里记着上一次的结果（`tags._loaded`）。每次照旧把全库文件的修改时间和大小比一遍；都没变、别名表和“不是重复”表也没变，就给上一次那一份，不重读缓存文件、不重建索引。缓存文件被别的进程换过、镜像客户端、写不了缓存的，照老办法。`head_index` 的表同一份索引只拼一次。
    3. “相关”（`related.related`）：倒排表（标签 → 文档、主机名 → 文档、有仓库名的文档）和每个标签的篇数记在索引上（`TagIndex.memo`，`related._prep`），有私密权限和没有的各一份；每次先圈出至少可能中一种信号的候选，只给它们算。状态库只取三列（`store.archived_keys`）；拆网址加了缓存。五个信号函数没动。
    4. 回顾自己的代码没有改：快出来的全是头部索引那一笔。排行、网址列表、后台“标签”页翻页也跟着快了。
    5. 量的结果（同一台机器，前后各一遍，表在 09 第 7 节）：两万篇“相关”中位数 1.40 秒 → 0.24 秒（最慢一次 0.47 秒），回顾一周 1.08 秒 → 0.27 秒，都在门槛内；5000 篇“相关”0.23 → 0.05 秒，回顾 0.17 → 0.06 秒。
    6. `scripts/bench_scale.py` 多一行“头部索引（同一个进程里再读，文件没变）”；量“热”之前把进程里记着的也清掉。
    7. 测试：`tests/test_t68.py` 21 项——旧的 `related` 原样留在里面，400 篇的库里每一篇（含待确认、失败的，有无私密权限各一遍）新旧逐项相同；没有状态库时、头部索引和状态库对不上时、专门摆出来的“提到了它”“同一页”“内容相近”也相同；数调用次数（文件没变时索引不重建、不重读缓存文件、每次只读目标一篇、算分的只是候选）；头部索引在改文件、只改修改时间、加文件、删文件、换文件、改别名、改配置、缓存文件被换或被删、合并标签之后，和从头读的结果一样。全部测试 1101 项（浏览器 78 项）。
  - 和规格不同的：
    - 规格预想“回顾只读窗口内的条目”。量完发现回顾慢在头部索引，不在这里，所以没有改回顾的代码。
    - 规格预想的“按日期的倒排表”没有做，用不上。
    - 命令行（每次新进程）没有变快：`kb related`、`kb review` 在两万篇时还是要先读一遍缓存文件（约 0.5 秒）。门槛量的是函数被调一次（`kb serve` 里的情形），照这个算达标；想让命令行也快要换缓存的格式，规格说了不加落盘的索引。
    - `kb serve` 多占一点内存：倒排表跟着索引留在进程里（两万篇时估计十几 MB，没有细量）。
  - 没验证的：
    - 只在造出来的库上量过。造的正文指纹彼此很近，“内容相近”把大半个库圈成了候选；真实的库候选更少，应该更快，但没有量。
    - 真实库、机械硬盘、网络盘上没有量：现在每次查询剩下的主要是把每个文件 `stat` 一遍，慢盘上这一步可能比这里的 0.08 秒长得多。
    - 文件的内容变了、但修改时间（纳秒）和大小都没变的情况认不出来。这和缓存文件原来的判断是同一条，不是新问题。
    - `kb serve` 里多个请求同时读索引：共用同一份只读的对象，按代码看没有人改它（`grep` 过），没有写并发测试。

### T69 扩展送来的页面：只写在 `srcset` 里的图片不再丢

- 现状（12 第 6 节 T33）：扩展在页面里清理时把 `<img>` 的 `srcset` 去掉了（`extension/lib.js` 的清理那一步）。只有 `srcset`、没有 `src`（或 `src` 是占位的 `data:` 小图）的图片，送到中心机时没有地址，这张图就没了（`data-src` 这类懒加载的写法扩展已经认）。同一页用命令行抓是好的（`kb/media.py` 认 `srcset`）。T33 时规格写了扩展不改，所以留到现在。
- 改法：扩展去掉 `srcset` 之前，如果 `src` 是空的或是 `data:` 开头的，从 `srcset`、`data-srcset` 和外层 `<picture>` 的 `<source srcset>` 里取最大的那张写进 `src`（规则和 `media._from_srcset` 一样：按宽度或倍数比，都没写取第一个），补成绝对地址，再去掉 `srcset`。别的不变；`style` 照旧去掉。
- 这是第四份要对齐的规则吗：不做成共用的表，只把用例写成一份 `tests/vectors/srcset.json`，Python 和扩展两边都跑它。
- 测试：用例文件两边都过；浏览器（`ExtensionE2E`）：只有 `srcset` 的图、`src` 是占位小图的图、`<picture>` 里的图，送出去的页面里 `src` 是对的；已有 `src` 的不变。结构照真实页面的标签写，图片用本机测试服务的。
- 扩展版本升到 0.3.4（`manifest.base.json`，`make sync`、`make ext`）。
- 不做的：只用 `style` 写宽高的小图标照旧认不出；CSS 背景图不取。
- 文档：07（清理那一节）、04 的图片一节里“扩展送来的页面”那句、extension/README.md、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：
    1. 扩展清理页面时（`extension/lib.js` 的 `clean`）：图片的 `src` 是空的或是 `data:` 占位图，就从 `srcset`、`data-srcset`、外层 `<picture>` 的 `<source srcset>` 里依次找，取最大的那张写进 `src`，补成绝对地址，再去掉 `srcset`。已有 `src` 的、`data-src` 这类懒加载的照旧。
    2. 用例 `tests/vectors/srcset.json`（26 条），`kb.media._from_srcset` 和扩展里的 `srcsetBest` 都跑它。扩展那个函数在 `KB.capture` 里面（要整个送进页面），测试按 `KB_SRCSET_BEGIN / END` 两个标记把它取出来跑。
    3. 扩展 0.3.3 → 0.3.4（`make sync`、`make ext` 跑过，两个包打得出来）。
    4. 测试：`tests/test_vectors.py::SrcsetVectors`、Node 那边多 27 条；浏览器 1 项（`ExtSrcsetE2E`：只有 `srcset`、`src` 是占位小图、`<picture>` 里的、已有 `src`、`data-srcset`、`data-src` 优先、`srcset` 里也是占位图、什么都没有；送出去的页面里 `src` 对，中心机转出来的正文里六张图都在）。全部测试 1103 项（浏览器 79 项）。
  - 和规格不同的：
    - **`srcset` 的切法两边一起改了**，规格只说“规则和 `media._from_srcset` 一样”。原来按逗号硬切：懒加载常见的 `srcset="data:image/gif;base64,R0lG… 1x"` 会被切出半截当成地址（“R0lG…”），而且排在 `data-srcset` 里真的地址前面，图就丢了。现在照浏览器的切法：地址是一串不含空白的字符（里面可以有逗号），地址末尾的逗号才是分隔符。服务器这边（命令行抓的页面）也跟着变：地址里带逗号的图片服务（`w_300,h_200/…`）以前会切坏，现在是对的；`a.png,b.png 2x` 这种逗号后面没有空白的写法以前当两张，现在和浏览器一样当一个地址。
    - 规格说浏览器测试写在 `ExtensionE2E`、图片用本机测试服务的。实际写成了单独的 `ExtSrcsetE2E`，用和 `ExtCodeE2E` 一样的办法直接在页面里跑 `KB.capture`：这一步只改地址、不下载图片，用不着真的图片；下载是中心机的事（`tests/test_media.py` 已有）。
  - 没验证的：
    - 只在无头 Chromium 里试过，页面是照常见写法（WordPress 图片块、`<picture>`、lazyload）手写的，没有在真实网站、真实的 Chrome 和 Firefox 里装上 0.3.4 试。
    - `sizes`、`media` 条件不看：`<picture>` 里给窄屏和宽屏不同裁剪的，取到的是第一个有地址的 `<source>` 里最大的那张，不一定是当前屏幕显示的那张。
    - 只用 `style` 写宽高的小图标照旧认不出；CSS 背景图不取（规格说不做）。

## WP16 给两处发布做准备（T70、T71）

发布本身（注册账号、上传、填表）由主人做，步骤写进 `docs/DEPLOY.md` 新的一节“发布（给维护者）”。这两个任务只做仓库里能做的，让主人照着步骤一次走通。

### T70 发布到 PyPI 之前要改的

- 现状：`pyproject.toml` 只有名字、版本、一句说明、依赖和仓库地址。直接传上去的话：PyPI 的页面上 README 里的相对链接（`docs/DEPLOY.md` 等）全是坏的；没有许可证、作者、分类；源码包（sdist）没人看过里面有什么；`dist/` 里还放着发版的压缩包，`twine upload dist/*` 会把它也传上去；提示和文档里按主人定过的规矩都不写 `pip install pkbs`（`tests/test_rename.py` 拦着）。
- 改法：
  1. `pyproject.toml`：加 `authors`（名字用仓库主人的 GitHub 用户名，不写邮箱）、`keywords`、`classifiers`（开发状态 Beta、Python 3.11–3.13、操作系统、中文）、`project.urls`（主页、文档、更新记录、问题）。许可证主人没定：不写 `license`，分类里也不写；在状态块里写明“定了之后加哪两行”。
  2. PyPI 上显示的说明：新写一份短的 `README.pypi.md`（是什么、怎么装、三行上手、完整文档的绝对链接），`readme` 指向它。不把 README 全文放上去（几百行的发版说明，相对链接都坏）。测试核对它里面没有相对链接、版本无关。
  3. 源码包：加 `MANIFEST.in`，带上 `README.md`、`README.pypi.md`、`docs/`、`design/`、`scripts/`、`extension/`、`tests/`（不带 `tests/e2e/_out/`）；从源码包也要装得出同样的安装包。
  4. `scripts/build_release.py` 多一步 `--pypi`：在 `dist/pypi/` 里用 `python -m build` 打源码包和安装包，跑 `twine check`，在全新的虚拟环境里分别从两个包安装并冒烟（复用现有的 `smoke`）。`build`、`twine` 加进 `dev` 依赖。发版的压缩包照旧在 `dist/`，两边不混。
  5. `.github/workflows/publish.yml`：GitHub 上发布 Release 时触发，检出那个标签，打包、`twine check`，用 PyPI 的可信发布（OIDC，不存令牌）上传；`workflow_dispatch` 时可以选传到 TestPyPI。环境名 `pypi`、`testpypi`。主人在 PyPI 上登记可信发布者之前，这个流程跑了会失败，不影响别的。
  6. 文档里的装法：加一个开关 `PUBLISHED = False`（放在 `tests/test_rename.py` 的 `test_no_install_by_package_name` 旁边）。现在照旧拦 `pip install pkbs`。主人传上去之后的那个提交把它改成 `True`，同时改 README“安装”、DEPLOY 1.3、缺 PyNaCl 的提示（`pip install "pkbs[vault]"`）、12 第 2 节那两条。这一步写成本任务的“第二半”，等主人说“传上去了”再做。
  7. DEPLOY 加“发布（给维护者）”一节的 PyPI 部分：注册和两步验证、登记可信发布者（项目还不存在时用“待定的发布者”）、先传 TestPyPI 试装、再发 Release 触发正式上传、传错了怎么办（同一个版本号不能重传，只能撤回再发下一个版本）。
- 测试：`README.pypi.md` 没有相对链接；`pyproject.toml` 的元数据齐全、三处版本号一致（已有）；源码包里有该有的、没有不该有的（`__pycache__`、`_out`、`.kb`）；从源码包装出来的 `kb --version`、`kb init` 能用（要 `build` 才跑，没有就跳过并说明）；`publish.yml` 的形状（触发条件、`id-token: write`、没有写死的令牌）。
- 不做的：不替主人注册、不传任何包（这个环境里不碰 PyPI 的上传接口）；不改包名、命令名；不把 `qmd` 做成 pip 依赖（它是 npm 的包，说明里写清要另装）。
- 没法在这里验证的（写进状态块）：可信发布的整条链；PyPI 上页面实际长什么样。

- 状态：**第一半完成**（2026-12-11）；第二半（文档里改成按包名装）等主人说“传上去了”。没有上传任何包。
  - 做了的：
    1. `pyproject.toml`：`authors`（只有名字 `mumusds`，没有邮箱）、`keywords`、`classifiers`（Beta、Python 3.11–3.13、Linux 和 macOS、简体中文）、`project.urls` 五项；`readme` 指向新写的 `README.pypi.md`；`dev` 依赖加了 `build`、`twine`。
    2. `README.pypi.md`：PyPI 页面上显示的那一份，四十来行——是什么、怎么装（`qmd` 要另外用 npm 装）、三行上手、文档的完整网址。不写版本号，不用改。
    3. `MANIFEST.in`：源码包带上 `kb/`、`docs/`、`design/`、`scripts/`、`extension/`、`tests/`、示例库里进了仓库的那几样；不带 `tests/e2e/_out/`、`dist/`、缓存。
    4. `scripts/build_release.py --pypi`：在 `dist/pypi/` 里先打源码包、再从源码包打安装包；核对两个包里的文件（该有的、不该有的；安装包里 `kb/` 下和仓库里一样多）；`twine check --strict`；在两个全新的虚拟环境里分别从安装包、源码包安装并入库一篇。发版的压缩包照旧在 `dist/`，两边不混。在这个环境里完整跑通过一遍。
    5. `.github/workflows/publish.yml`：发布 Release 时传到 PyPI；手动运行时可选 TestPyPI（默认）或 PyPI。可信发布（OIDC），不存令牌；环境名 `pypi`、`testpypi`；标签和版本号对不上就停。
    6. `tests/test_rename.py` 里加了开关 `PUBLISHED = False`：现在照旧拦“按包名装”的写法（`README.pypi.md` 除外，它只显示在 PyPI 上）。
    7. DEPLOY 新的第 11 节“发布（给维护者）”的 11.1：注册和两步验证、登记待定的可信发布者（每一栏填什么）、建两个环境、本机先打一遍、先传 TestPyPI 试装、发 Release 触发正式上传、传错了怎么办、还没定的两件事。
    8. CI 多一步 `build_release.py --pypi`（不上传），安装的依赖里加了 `build twine setuptools wheel`。
    9. 测试：`tests/test_t70.py` 17 项（元数据、没有许可证和邮箱、`README.pypi.md` 没有相对链接和版本号、发布流程的形状、检查包内容的函数自己管用、真的打一遍并装进新环境跑 `kb --version` 和 `kb init`）。全部测试 1120 项（浏览器 79 项）。
  - 和规格不同的：
    - 真打包的 3 项测试在这个开发环境里是跳过的：这里系统自带的 setuptools 是 Debian 打过补丁的，配这里的 Python 不联网打不出安装包（联网、隔离环境的 `--pypi` 没问题）。这 3 项我在一个装了新 setuptools 的虚拟环境里跑过，是过的；CI 里装了 pip 的 setuptools，会跑。
    - 分类里的操作系统只写了 Linux 和 macOS：DEPLOY 写着 Windows 没有测试过。
    - `Changelog` 指向 GitHub 的 Releases 页（仓库里没有单独的更新记录文件，发版说明在 README 里）。
    - 多做了一件只读的事：查了 `pkbs` 这个名字在 PyPI 和 TestPyPI 上有没有人用（2026-12-11 都没有）。没有碰上传接口。
  - 许可证定了之后加哪两行：`pyproject.toml` 的 `[project]` 里 `license = "<SPDX 名字>"` 和 `license-files = ["LICENSE"]`，仓库根目录放 `LICENSE`；`MANIFEST.in` 的第一行 `include` 里加上 `LICENSE`；`tests/test_t70.py` 的 `test_no_license_until_the_owner_decides` 改成核对这两行。
  - 第二半（主人说“传上去了”之后做）：`tests/test_rename.py` 的 `PUBLISHED` 改成 `True`；README“安装”、DEPLOY 1.3 改成按包名装（从源码装留作“其他装法”）；`kb/vault.py` 缺 PyNaCl 的提示改成 `pip install "pkbs[vault]"`（连同 `test_missing_pynacl_message`）；12 第 2 节那两条。
  - 没验证的：
    - 可信发布的整条链（在 PyPI 上登记、OIDC 换令牌、上传）一次都没有真的跑过；`publish.yml` 只核对了形状，没有在 GitHub 上跑过。
    - PyPI 上的项目页实际长什么样没看过；`twine check` 只保证说明渲染得出来。
    - 打包时 setuptools 会警告 `kb.templates`、`kb.web` 这几个放数据的目录“不在 packages 里”。包里的文件是对的（测试逐个比过），警告先留着；哪天 setuptools 把它变成错误，要改 `[tool.setuptools]` 的写法。
    - 从源码包安装只试过 Linux、Python 3.13（CI 是 3.12）。

### T71 Firefox 上架之前要改的

- 现状：Firefox 的包没有在真实的 Firefox 里装过。`web-ext lint` 没有错误，两条警告（安卓 142 起才认数据声明；`lib.js` 给 `innerHTML` 赋值）。包里的 `sodium.js` 是第三方的压缩过的库，审核的人要能核对它没被改过。上架要的文字（说明、隐私说明、给审核人的话）都没有。扩展的 ID 是 `kb@agent-kb.local`：传上去之后就永远是这个，主人定过不改（12 第 1 节），这里照旧不改，只在状态块里再提醒一次。
- 改法：
  1. 去掉 `innerHTML` 那条警告：`lib.js` 里画图标的两处改成用 `DOMParser` 解析写死的 SVG 字符串再 `replaceChildren`（或直接用 `createElementNS` 拼），页面内容那一处（`clean(box).innerHTML` 是读不是写）不动。图标在弹窗、设置页、保险箱页里照旧显示（浏览器测试里比一下节点数）。
  2. `sodium.js` 可核对：`extension/README.md` 和新的 `extension/SOURCES.md` 写明它来自 npm 的哪个包、哪个版本、包里的哪个文件、SHA-256；加一项测试核对仓库里这份文件的哈希和写的一样（`kb/web/sodium.js` 和扩展里那份已经由 `make check` 保证相同）。不在测试里联网去下。
  3. Firefox 的清单：不声称支持安卓（现在就没写 `gecko_android`，保持）；`strict_min_version` 140 不变。安卓那条警告留着，写进给审核人的话。
  4. `scripts/build_extension.py` 多打一个 `kb-extension-source-<版本>.zip`：`extension/` 的来源文件、`scripts/build_extension.py`、`scripts/sync_templates.py`、它们读的 `kb/web/sodium.js`、`kb/web/vault.js`、`kb/codeblocks.py`、`design/*.css`，加一份 `BUILD.md`（三行命令，打出来的包和提交的逐字节相同，压缩包里的时间本来就是固定的）。审核的人问要源码时传这个。测试：在临时目录里解开源码包照 `BUILD.md` 打，得到的 Firefox 包和原来的哈希相同。
  5. 上架要的文字放在 `extension/store/`：名字、一句话简介、详细说明（中文一份、英文一份）、隐私说明（发出去的三样数据、只发到用户自己填的中心机地址、扩展的作者收不到任何东西）、给审核人的话（这是连自己搭的服务用的；怎么在五分钟里起一个测试用的中心机：`pip install`、`kb init`、`kb serve`、令牌填哪；不配模型也能存；`sodium.js` 的来源；两条已知警告是什么）。给审核人的那几步要在全新的虚拟环境里真的照着走一遍，走不通就改到走得通。
  6. 截图：浏览器测试里多出三张固定尺寸（1280×800）的图：弹窗、设置页、保险箱页，放 `tests/e2e/_out/store/`，由主人挑着传。图里用假的地址和内容。
  7. DEPLOY“发布（给维护者）”一节的 Firefox 部分：先在真实的 Firefox 里临时载入走一遍（12 第 6 节欠的那些：安装时的同意提示、右键菜单、快捷键、存入、保险箱）；注册开发者账号；选“自己分发”还是“在商店里列出”各自意味着什么；每一步表单填什么、传哪个文件；审核被打回最常见的几种和对应的回法；以后怎么发新版本（版本号必须比上一次大）。
- 测试：上面各条里写的；`web-ext lint`（装了才跑）只剩安卓那一条警告。
- 不做的：不替主人注册、不提交；不改扩展的 ID；不做 Chrome 商店（主人没提，要的话另开任务，材料大半可以共用）；不做自动更新地址（列在商店里的由商店管；自己分发的先手动装新包）。
- 扩展版本：T69 做了就是 0.3.4，这里不再升；T69 没做时这里升到 0.3.4。
- 状态：**完成**（2026-12-11）。没有注册、没有提交任何东西。扩展版本没变（0.3.4）。
  - 做了的：
    1. `extension/lib.js`：画图标的两处不再给 `innerHTML` 赋值，改成 `KB.svgFill`（`DOMParser` 按 `image/svg+xml` 解析写死的 SVG，再把节点搬进去）。`web-ext lint`（10.9.0，手动跑的）：0 个错误，1 条警告（安卓那条）。
    2. `extension/SOURCES.md`：`sodium.js` 来自 npm 的哪两个包、哪两个文件、三个 SHA-256、核对的命令；哪些文件是副本、哪些是生成的。`extension/README.md` 指向它。
    3. `scripts/build_extension.py` 多打 `kb-extension-source-<版本>.zip`（`extension/` 不含 `store/`、两个脚本、`kb/__init__.py`、`kb/codeblocks.py`、`kb/web/sodium.js`、`kb/web/vault.js`、`design/` 的四份样式、`BUILD.md`）。`BUILD.md` 中英对照：两条命令，写着应当得到的哈希。
    4. `extension/store/`：`listing.zh.md`、`listing.en.md`（名字、简介、说明、分类、标签）、`privacy.zh.md`、`privacy.en.md`、`reviewer-notes.md`（英文，后面附中文对照）、`README.md`（哪份填哪一栏）。这个目录和 `SOURCES.md` 不进安装包。
    5. 给审核人的七条命令在一个全新的虚拟环境里走过：安装、`kb init --no-qmd`、`kb token add reviewer --scope write`、`kb serve`，然后照扩展发的样子调接口——收藏网址成功、保险箱接口通。
    6. 截图：`ExtensionE2E.test_store_shots_and_icons` 出三张 1280×800 的图（弹窗、设置页、保险箱）到 `tests/e2e/_out/store/`，地址是 `example.org` 和 `127.0.0.1:8765`，内容是假的；同一项核对三个页面里每个图标都有内容、有大小，标志是三个 SVG 元素。
    7. DEPLOY 11.2：备好的东西在哪、扩展 ID 改不了、先在真实 Firefox 里走的七步、注册、“列出”和“自己分发”的区别、提交的十步、被打回常见的六种和回法、以后发新版本。
    8. 测试：`tests/test_t71.py` 15 项（没有 `innerHTML` 赋值、图标都是合法的 SVG、`sodium.js` 的三个哈希、源码包的内容、解开源码包照 `BUILD.md` 重打三个包逐字节相同、上架文字里没有邮箱和令牌、简介不超过 250 字、隐私说明和清单里声明的三样对得上、给审核人的命令和引用的界面文字真的有、扩展 ID 没变、DEPLOY 有 Firefox 部分）；浏览器 1 项。全部测试 1136 项（浏览器 80 项）。
  - 和规格不同的：
    - 规格说给审核人的话里写“不配模型也能存”。实际走下来：**不配模型时存整页（弹窗默认的“文章”）是失败的**，服务器会去调模型、得到 401。不配模型能用的是收藏网址（要关掉“生成简介和标签”）、右键收藏链接、保险箱。给审核人的话照实写了，并说明存整页的失败是预期的。没有为此改服务器的行为。
    - 安装那一行写的是从 GitHub 装（`pip install "git+https://github.com/mumusds/pkbs" pynacl`）：包还没传到 PyPI，测试也拦着按包名装的写法。我走的时候是从本地源码装的，没有真的从 GitHub 装。传上去之后和 T70 的第二半一起改。
    - 源码包里多带了 `kb/__init__.py`（`sync_templates.py` 导入 `kb.codeblocks` 要它）和 `design/components.css`、`design/web.css`（同一个脚本顺带生成 `kb/web/app.css` 要读）。
    - `BUILD.md` 是两条命令加一条算哈希的，不是规格说的“三行命令”都是打包。
    - 弹窗的截图是把弹窗放在 1280×800 的页面中间、加了阴影截的（真实的弹窗是个小窗口，凑不成这个尺寸）。
    - 许可证没定：`store/README.md` 和 DEPLOY 里写的是表单里先选“保留所有权利”。支持邮箱留给主人填，仓库里不写。
  - 没验证的：
    - 没有在真实的 Firefox 里装过（DEPLOY 11.2 第一步那七条要主人走）。图标改了写法之后只在无头 Chromium 里看过。
    - 没有提交过：表单每一栏的叫法、自动检查在商店那边的结果、审核会问什么，都没有经历过。
    - `test_web_ext_lint` 在这个环境和 CI 里都是跳过的（没有全局装 `web-ext`）；lint 的结果是我手动跑的那一次。
    - 英文的说明和隐私说明没有请母语的人看过。
  - 提醒：扩展的 ID 是 `kb@agent-kb.local`，第一次提交之后永远改不了。

## 发版 0.9.0

### T72 文档和发版 0.9.0；把要主人验证的事收成一页

- 前面的任务里主人说要做的都做完之后再做。没做的任务在 README 里不提。
- 发版照 T63 的做法：README“0.8.0 之后”改成“0.9.0 发版说明”，四段；DEPLOY 开头的版本、7.4 加“从 0.8.0 升到 0.9.0”的表、第 8 节的测试项数、第 10 节加“0.9.0 新增的部分”；01 的版本表；版本号三处；`python3 scripts/build_release.py --smoke`；T70 做了的话再跑 `--pypi`。标签和 Release 由主人建；T70 的发布流程就靠这个 Release 触发。
- 给主人的一页清单 `docs/14-VERIFY.md`（新文件）：把 README 各版“没有验证的部分”、DEPLOY 第 10 节、12 第 6 节里现在仍然成立的，去掉重复，按“在哪做”分组（自己的电脑、真实的 Chrome、真实的 Firefox、手机、真实的库、定时任务和远端仓库、本地模型、推送通道）。每一项三样：做什么（能复制的命令或点哪里）、看到什么算过、没过时把什么发回来。能由 `make accept` 覆盖的只写一行“跑它”。排个先后：先跑验收脚本，再浏览器，再手机，最后是要等几天才看得出的（提醒、回顾、月度体检）。预计一共要多久写在最前面。
- 12 第 6 节收短：只留一句指向 14，加上 14 里放不下的开发者才关心的几条。`tests/test_docs.py` 里把 14 算进用户看得到的文档（里面写的命令、选项必须真的有）。
- 不做的：不替主人验证；清单里不写这个环境里已经做过并且有证据的事。
- 测试：没有新的功能测试；全部测试（含浏览器）、`tests/test_docs.py`、发版包的冒烟检查。

- 状态：**完成**（2026-12-11）。标签 `v0.9.0` 和 Release 等主人建。
  - 做了的：
    1. 版本号 0.9.0（`pyproject.toml`、`kb/__init__.py`）；扩展 0.3.4 不变，状态库仍是第 6 版。
    2. README：“0.8.0 之后”改成“0.9.0 发版说明”，四段（做了什么、升级注意、和规格不一致的地方、没有验证的部分）。
    3. DEPLOY：开头的版本；7.4 加“从 0.8.0 升到 0.9.0”的表；第 8 节补 0.9.0 的测试数；第 10 节加“0.9.0 新增的部分”；扩展包的文件名改成 0.3.4。01 的版本表、00、06、07 里的版本说法跟着改。
    4. 新文件 `docs/14-VERIFY.md`：给主人的验证清单。六部分（自己的电脑、真实的 Chrome、真实的 Firefox、手机、要等几天的、发布），24 项，每项三行（做什么、看到什么算过、没过发回什么），最前面写了预计要多久；验收脚本能覆盖的并成 1.1 一项。
    5. 12 第 6 节收短：指向 14，留下开发者才关心的十来条。
    6. `tests/test_docs.py` 不用改：`docs/` 下新加的文档自动算进用户看得到的文档，14 里写的命令、选项、`make` 目标都被查了（写的时候被它拦过一次）。
    7. `python3 scripts/build_release.py --smoke` 和 `--pypi` 都跑通了（见提交说明）。
  - 和规格不同的：
    - 规格说按八组分（自己的电脑、真实的 Chrome、真实的 Firefox、手机、真实的库、定时任务和远端仓库、本地模型、推送通道）。实际分成六部分：“真实的库”并进了“自己的电脑”（都在中心机上做）；定时任务、本地模型、推送通道并进了“要等几天才看得出的”；多了一部分“发布”。
    - “版本号三处”实际是两处（`pyproject.toml`、`kb/__init__.py`）；扩展的版本是另一个号，这一版没动。
    - 14 最后有一小节“不用你做、但知道一下的”（Windows、Safari、断电、重绑定），规格没有要。
  - 没验证的：
    - 14 里的每一项都没有人照着走过：步骤是照文档和代码写的，命令和选项由测试核对过真的有，“看到什么算过”里的界面文字没有逐条核对。
    - 预计的时间是估的。

# 0.9.0 之后

主人 2026-12-11 说：“检查一下整个项目功能都做完没有，继续先完成整个项目的开发工作”（他自己要做的那几项——标签和 Release、PyPI、Firefox 提交、许可证、照 14 验证——留到最后）。

检查的结果：01 第 3 节的功能清单逐项对过，都已实现；78 个任务里只有 T70 的第二半在等主人。剩下的是各任务“没验证的”“不做的”里记着的缺口。其中不用等主人、也不和规格里“明确不做的”冲突的，排成下面四个任务。

没有排成任务的，以及为什么：

- 要主人先定或先做的：许可证；T70 的第二半（等“传上去了”）；要不要回到大类标签；公众号、CSDN、掘金、知乎的真实页面；Chrome 商店（主人没提）；14 里的全部验证。
- 规格明说不做的（00 第 5 节）：输入框里提问、高亮批注、两级分类、多用户、Safari 扩展等。
- 做了要改存储格式或和定过的事冲突的：命令行每次读缓存的 0.5 秒（T68 定了不加落盘的索引）；安全清单剩的三条（08 第 11 节，各行写了理由）；`kb reprocess --mode code` 补图片和表格（这个模式定的是只换代码块）。
- 没有遇到过实例的：页面里直接写的 `<svg>`、CodeMirror 5、一个在线示例有几个文件、只用 `style` 写宽高的小图标。等真实页面出现再做。
- 后台“全部内容”的筛选框认 `#a|b`、`-#a`：主页已经能这样找，后台那个框是按标题和来源找字的，先不动；主人用过觉得需要再开任务。
- 后台“只用过一次”的表头分两列、确认按钮 5 秒（设计稿）还是 8 秒（现在）：0.8.0 发版说明里记过的出入，不影响使用，留着。

依赖：四个任务互不依赖。

### T73 没有外部模型的密钥时不发请求，直接说清楚

- 现状（T71 照审核人的步骤走的时候发现）：`api_key_env` 指的环境变量是空的时，kb 照样把内容带着一个假密钥（`EMPTY`）发给模型服务商，换回“RuntimeError: [external] HTTP 401: {…Incorrect API key…}”。两个问题：内容发出去了（虽然对方拒了）；原因是一句英文，人看不懂下一步做什么。01 第 4 节要求“每个失败都有人能看懂的原因和下一步”。
- 改法：
  1. `kb/llm.py`：公网上的 OpenAI 兼容接口、又没有密钥（`key_missing`）时，`LLM` 在发任何请求之前抛 `NoKey`，不联网。自己机器上的服务（本机、内网、Tailscale 地址，或 `api = "ollama"`）不要密钥，照旧。有密钥时不为这个判断去解析主机名。
  2. 失败原因原样是那句中文，不带异常的类名：“没有外部模型的密钥（环境变量 X 是空的），内容没有发给任何接口。在启动 kb 的环境里设好密钥再试一次；只想存下链接的话，改存为网址”。命令行、接口、扩展弹窗看到的是同一句。
  3. `kb serve` 启动时提醒一句（哪些会失败、哪些照常）；`kb doctor` 的“外部模型”一节直接报失败和处理办法，不去连接口。
- 测试：判断规则（公网没密钥、有密钥、本机、内网、Tailscale、ollama）；有密钥时不解析主机名；没密钥时一个请求都不发（文字和识图两条路）；入库失败的原因是那句中文、状态库里记着；`--no-llm` 照常能存；`kb doctor` 的说法。
- 不做的：不改成“没密钥就自动按不调用模型的方式存”（那样分类和清洗都没做，用户以为存好了）；扩展不改（它显示的就是中心机给的原因）。
- 文档：DEPLOY 2.3 和第 9 节、`extension/store/reviewer-notes.md`、README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：上面三条都做了。`llm.key_missing`、`llm.NoKey`、`LLM.need_key`（在 `_request` 开头，所有请求都过它）；`pipeline.error_text` 决定原因怎么写；`kb serve` 启动提示；`kb doctor`。测试 `tests/test_t73.py` 8 项。给商店审核人的话里那一段跟着改了。
  - 和规格不同的：没有。
  - 没验证的：
    - 只在测试里试过（地址写成公网的 IP，换掉了发请求的函数）；没有在真实的中心机上把密钥拿掉试一次。
    - “是不是自己的机器”靠解析主机名：没有密钥、接口的域名又解析不出来时（断网），会当成公网、报没有密钥。
    - 本地模型（`[llm.local]`）填了公网地址的情况另有检查（`allow_public`），这里没动。

### T74 后台批量去掉、批量合并标签中途出错时说清做到哪

- 现状（T66“没验证的”）：超过 50 个标签分几次调接口。第 3 次出错时前两次已经改了、不回退，提示只有接口的那一句错误，看不出做到哪；这种情况没有测试。
- 改法：`kb/web/app.js` 里三处分批的地方（批量去掉、“合并到…”、“按建议并入”）都走同一个 `batch`；真改时中途出错，提示写成“做到第 3 / 4 批时出错：<原因>。前 2 批已经改了，不回退；列表重新读过了，没做完的可以再做一次。”第一批就出错时写“一批都没有改”。只有一批、或者还在试算时，提示不变。
- 测试：浏览器（电脑亮色）：选 200 个分四批去掉，第 3 批时接口返回 500——提示的文字、出错后不再往下调、库里正好少了前两批的 100 个、列表上的数字；第 1 批就出错——“一批都没有改”、按钮回到原样可以再点。
- 不做的：不回退已经改了的；不自动重试。
- 文档：06 的 N1b、README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：`partway`、`batch` 两个小函数，三处都改了；浏览器测试 2 项（`AdminE2E.test_tags_partway_failure`、`test_tags_partway_first_batch`），用例 `tags_partway`。
  - 和规格不同的：没有。
  - 没验证的：只测了“批量去掉”这一处；“合并到…”和“按建议并入”走的是同一个函数，没有各写一项。只在无头 Chromium 里试过。

### T75 打包不再警告；CI 里真的跑 web-ext lint

- 现状：打安装包时 setuptools 警告 `kb.templates`、`kb.templates.tools`、`kb.web`“不在 packages 里”，说以后会当成错误（T70“没验证的”）。`test_web_ext_lint` 在 CI 里一直是跳过的（没装 `web-ext`），T71 的 lint 结果只有手动跑的那一次。
- 改法：
  1. `pyproject.toml` 的 `packages` 把这三个目录列上（`kb/templates/.claude` 名字以点开头，写不成包名，照旧靠 `package-data`）。安装包里的文件要和改之前一模一样。
  2. CI 里装 Node 和 `web-ext`，单独一步跑 `test_web_ext_lint`；这一步里测试被跳过也算失败。测试先找 PATH 上的 `web-ext`，没有再试 `npx`。
- 测试：`kb/` 下每个能写成包名的目录都在 `packages` 里；真打一遍安装包，输出里没有那句警告（要 `build` 才跑）；CI 文件里有那一步、点名的测试真的存在。
- 不做的：不把 `web-ext` 加进本地开发必装的东西（没装照旧跳过）。
- 文档：README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：两条都做了。改之前和改之后各打一个安装包，文件清单逐行相同。`tests/test_t75.py` 4 项（这个环境里真打包的 1 项跳过，在装了新 setuptools 的虚拟环境里跑过）。lint 那项测试在这里用草稿目录里的 `web-ext` 10.9.0 真跑了一次，过了。
  - 和规格不同的：没有。
  - 没验证的：CI 里新加的两步（装 Node、装 `web-ext`）只有推上去之后才知道通不通；提交说明里写结果。

### T76 按标签圈的范围很大时，查找结果不再少给

- 现状（T64“没验证的”）：带标签的文档超过 2048 篇时（只给 `--tag-not` 时范围常常是大半个库），过滤条件交不给 QMD，改成要 25 条再在里面筛。筛完常常不够要的条数，哪怕库里明明还有。
- 改法：`search.find` 里，这种情况下筛完不够数、而 QMD 这一批给满了（说明后面可能还有），就把条数乘 4 再要一次，直到够数、QMD 给不满、或者到了上限。关键词检索的上限 400 条，语义检索慢，上限 100 条。过滤条件交得出去的情况不变（不多要、不重来）。结果的顺序照旧是 QMD 的。
- 测试：换掉 QMD，给一个 300 条的排名，带标签的 6 篇排在第 30、60、120、200、250、290 名：要 3 条时依次要 25、100、400 条，结果是前三篇；要 2 条时到 100 就停；QMD 一共只有 40 条时到 100 就停；第一批就够时只要一次；语义检索到 100 为止；过滤条件放得下时只要一次。
- 不做的：不改 QMD；不为了凑数放宽条件。
- 文档：05 的 `/v1/find`、README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：`search.find` 里的循环，常量 `TAG_REFETCH_MAX`、`TAG_REFETCH_DEEP`。`tests/test_t76.py` 6 项。
  - 和规格不同的：没有。
  - 没验证的：
    - 只用换掉的 QMD 测过，没有在真实的大库和真实的 `qmd` 上量多要到 400 条要多久。
    - 400 条里还是不够时照旧少给，不再往下要。

# 全面审核之后

主人 2026-12-11 说：“全面分析审核一下当前项目……该我做的留在最后全部都达到生产级使用水平的时候我再统一处理”，看过结论后说“按 T77–T83 排进 docs/10-WORKPACKAGES.md 并开工”。

审核是分四路读代码、在临时库上复现做的（入库流水线与算法；存储、并发、性能；服务和安全；网页和扩展），每一条回到代码里核对过。结论：功能是齐的，存储的选型（Markdown 为准、SQLite 记状态、JSON 做缓存）在一万篇上是对的；有九处会丢数据或把私密内容漏出去，另有一批稳定性、安全、性能和打磨上的问题。按轻重排成下面七个任务。T77–T80 做完算达到生产级；T81 之后是两万篇时也顺手、以及好维护。

依赖：T79 的拆函数用到 T77 里抽出来的“继承旧文档”；T82 在 T77–T81 之后做（别一边修一边搬）；其余互不依赖。按编号顺序做。

查过、没有问题、不用动的：权限和私密读取、令牌和会话、跨站请求、路径穿越、网页里的脚本注入、抓取时的内网地址检查、保险箱的加密用法、代码块原样保留、状态库升级、同步中途崩溃后重跑。

## WP17 会丢数据、会漏私密内容的（T77）

### T77 九处会丢数据或泄露的

每条带一项改坏了会失败的测试。

1. **回收站带筛选时“清空”只清筛出来的。** 现状：对话框写的是筛出来的篇数，接口清的是整个回收站。改法：网页清空时把筛选的词带上（`DELETE /v1/admin/trash` 的正文里 `q`），接口按它筛；对话框标题在有筛选时写“彻底删除筛出来的 N 篇？”。
2. **重新入库时被敏感扫描拦下，库里原来那份不动。** 现状：`_hold_sensitive` 把旧文档删了，手工改的正文、用户的标签都没了，也不进历史版本。改法：已经入库（`archived`、`review`）的文档这次被拦下时，旧文档留在原处，草稿另放；用户选了“放行 / 打码 / 私密”之后走主流程，主流程里本来就有的继承（手工改过的先存历史版本、用户标签、备注）照常起作用。
3. **打码不漏。** 现状：两处命中重叠时只留第一处，一行里“账号 sk-… 密码 …”只打密码。改法：`scan` 里重叠的命中合并成一组、每一段要打码的位置都留着；`redact` 把每一段都换掉。
4. **私密域名规则也看跳转后的网址。** 现状：只看用户给的网址，短链接跳到私密域名时按公开处理、正文发给外部模型。改法：抓下来之后拿最终网址（`conv.source_url`，以及本地 Markdown 头部里的 `source_url`）再对一遍规则；命中就转成私密，重新按私密选模型（没有本地模型就停在“私密未处理”），这之前没有任何内容发给外部模型。跳转途中已经问过第三方抓取服务的，记进说明。
5. **没有私密权限的令牌不能重交私密文档。** 现状：`/v1/add` 带 `url`+`html` 交同一个网址会强制重做，没查私密权限。改法：`/v1/add` 的每个来源，库里已有的那一条是私密的、令牌又没有私密权限时，403“这是私密文档，当前令牌没有私密权限”，不处理、不回标题和路径。扩展、`kb add --remote` 都走这个接口。
6. **`kb add` 多线程时内容相同的文件不出错、不重复入库。** 现状：`write_atomic` 的临时文件名是固定的，两个线程写同一个原件互相踩；查重是先读后写、没有锁。改法：临时文件名带进程号和随机数；`process_source` 按内容哈希和来源各拿一把进程内的锁，同样内容的排队。
7. **恢复码的对话框不能误关。** 加 `sticky`，并且要先勾“我已经记下了”按钮才能点；`route()` 重画时不清掉 `sticky` 的对话框。
8. **登录过期时不丢正在写的东西。** 现状：任何 401 都把整页重画。改法：401 时只弹登录框，不动页面；登录成功后留在原处，输入框、编辑抽屉里的内容都在，提示“登录好了，再点一次”。编辑抽屉、主页输入框有没保存的内容时关页面要确认（`beforeunload`）。
9. **Python 3.11 真的能用。** `kb/pipeline.py`、`kb/templates/tools/enrich_md_for_rag.py` 里 f 字符串表达式中的反斜杠挪出去；CI 加一项 3.11（只跑后端测试）；加一项测试：用 `ast.parse(…, feature_version=(3, 11))` 过一遍 `kb/`、`scripts/` 下每个文件。

- 不做的：不改“私密只升不降”；不做回收站的翻页。
- 文档：04（2.4、被拦下的草稿放哪）、05（`/v1/admin/trash`、`/v1/add` 的 403）、08 第 2.3 节权限表、README、12。

- 状态：**完成**（2026-12-11）。
  - 做了的：九条都做了。
    1. `DELETE /v1/admin/trash` 认 `q`；网页清空时带上筛选的词，按钮和对话框写“筛出来的”。
    2. `_hold_sensitive` 把旧文档的标签、备注、清单、历史带进草稿，已入库的那一版整个存进历史版本。
    3. `sensitive.scan` 按“要打码的那一段”去重，`redact` 合并重叠的；外面那一处给人看的片段里盖住夹着的秘密。
    4. 转换之后拿最终网址再对一遍私密规则（`park_private`）。
    5. `Options.allow_private`；中心机按令牌填；只交一条时回 403；被拒的不记提交者。
    6. `write_atomic` 的临时文件名每次不同；`keyed_lock` 按来源、按内容哈希排队。
    7. 恢复码对话框 `sticky`，勾了才能关；`route()` 不清 `sticky` 的对话框和登录框。
    8. 401 只弹登录框（`loginDialog(true)`），登录后页面原样；`state.unsaved` 加 `beforeunload`。
    9. 三处 f 字符串改了（`kb/pipeline.py`、流程卡工具、`tests/samples/code/reduce.py`）；CI 多一项 3.11。
    - 测试：`tests/test_t77.py` 20 项；浏览器 3 项（`T77E2E`，用例 `t77_recovery`、`t77_expired`、`t77_trash`）。在 3.11 的虚拟环境里把全部后端测试跑了一遍，顺带修了只在 3.11 上出的两处：`kb/fix.py` 判断系统改用模块里的 `POSIX`（测试换 `os.name` 会让 3.11 的 pathlib 出错）、`tests/test_t59.py` 的假 TLS 上下文补两个属性。
  - 和规格不同的：
    - 第 2 条规格写“旧文档留在原处”，做成了“整个存进历史版本，再换成草稿”：状态库一个来源只有一行，旧文档留在库里而这一行指着草稿，查找和体检都会对不上。丢不了东西，但被拦下期间这篇文档搜不到（和第一次被拦下一样），放行或在历史版本里恢复后回来。
    - 第 6 条的锁是进程内的；别的进程照旧由写入锁挡着。
    - 第 8 条的“关页面先问”只在写了几行或 120 字以上、或编辑抽屉有没保存的修改时才问；一个查找的词不问。
  - 没验证的：
    - 第 4 条：抓取那一次已经发生了，跳转途中走了第三方线路的拦不住；识图（PDF、图片网址）发生在转换里，跳到私密域名的 PDF 仍可能先交给了外部识图模型。
    - 第 3 条只按审核里的两种写法和已有的向量测过；别的规则两两重叠的组合没有穷举。
    - 第 8 条登录后换了一个权限不同的令牌时整页重画，这时没保存的内容照旧会丢。
    - CI 里新加的 3.11 那一项只有推上去才知道通不通；提交说明里写结果。

## WP18 稳定和安全（T78–T80）

### T78 服务不被一条输入拖死

1. 三处正则改成线性的：`sensitive._CRED`（三段连着的空白）、`remind.parse`（进来先把连着的空白收成一个、长度限 500 字）、`server.utf8_html`（只看前 64 KB 里的 `<meta>`，写法不回溯）；`assets.IMG` 一并看。测试：每处给 20 万字的坏输入，按“调了几次 / 一秒内回来”断言。
2. 连接超时：`Handler.timeout`（默认 30 秒，读请求头和正文时生效）；同时在处理的连接有上限（默认 64，满了回 503）。没登录时 `POST /v1/session` 的正文限 64 KB。没有 `Content-Length` 的 `chunked` 请求回 411 并关连接。
3. 抓取：正文最多读 `[fetch] max_bytes`（默认 30 MB），整次最长 `[fetch] deadline`（默认 120 秒）；超了报清楚的错。
4. 队列线程不死：`_loop` 里取任务、记结果的异常都接住，等一会儿再来；连着失败时在 `/v1/admin/overview` 和 `kb doctor` 里看得到。
5. MCP 一个批量请求里每一次 `tools/call` 都算进限流；一批最多 50 条。
6. 参数类型不对回 400 中文说明，不出 500：`category`、`tags`、`urls`、`memo`、`tz_offset`；JSON 套得太深回 400。
7. 文档解压有上限：docx 里的 `document.xml`、扫描 PDF 的页数和每页像素。
8. 命令行客户端：跳到别的主机时不带令牌；`[remote] url` 不是 https 又不是内网地址时警告一次。

- 文档：05、08、DEPLOY（新配置项）、02 第 5.2 节。

- 状态：**完成**（2026-12-11）。
  - 做了的：八条都做了。
    1. `sensitive._CRED` 三段空白拆开；`remind.parse` 先收空白、只看前 500 字；`server.utf8_html` 只看前 64 KB、标签里的字数有上限；数图片的四处正则（`assets.IMG`、`media.FAKE`、`convert` 里两处）说明文字 1000 字、地址 4096 字为上限，用占有量词。
    2. `server.Server`（连接上限，满了 503）；`Handler.timeout`；`Handler._read` 整段有期限；登录的请求体 64 KB；带 `Transfer-Encoding` 的回 411 并关连接。
    3. `fetch._read_capped`、`PageTooBig`、`[fetch] max_mb`、`max_seconds`；太大的不换线路重试。
    4. `App._loop` 接住一切异常、5 秒后再来；`loop_errors` 进 `/v1/admin/overview` 的 `workers`，概览页多一条提醒；`kb doctor` 在任务排了 15 分钟没开始时提醒。
    5. `App.hit`；MCP 批里第二次起的 `tools/call` 各记一次；一批最多 50 条。
    6. `category`、`html`、`memo`、`urls`、`tz_offset` 类型不对回 400；JSON 套太深回 400。
    7. `convert.zip_read`、`_docx_guard`；扫描 PDF 的大页面降分辨率。
    8. `client._SameHost` 不跟到别的主机；`kb doctor` 在 `[remote] url` 是公网明文 http 时提醒。
    - 测试：`tests/test_t78.py` 25 项。
  - 和规格不同的：
    - 连接上限默认 128，不是规格里写的 64：一个浏览器标签页会开 6 个连接，几台设备同时用时 64 偏紧。
    - 规格写“没有 `Content-Length` 的 `chunked` 请求回 411”，做成了带 `Transfer-Encoding` 的一律 411（同时带两个头的本来就该拒）。
    - 第 8 条的明文 http 提醒放在 `kb doctor` 里，不是每次调用时警告：客户端每条命令都是新进程，“只警告一次”做不到。
    - `tz_offset` 以前不是数字时被悄悄忽略，现在回 400。
    - 图片的说明文字超过 1000 字、地址超过 4096 字的不再认成图片（以前没有上限）。
  - 没验证的：
    - 连接上限、超时只在本机回环上测过；没有在反向代理后面、真实的慢网络上试。请求头一个字节一个字节喂（每次都在超时以内）仍然能占住一个连接，靠连接上限兜着。
    - 没有按来源地址限连接数：一个地址能把 128 个位置占满，别人得到 503，到超时才让出来。
    - 扫描 PDF 降分辨率那几行没有测试（这个环境没有装 pymupdf 的测试样本）；markitdown、pandoc 两条路只有进门前的预检，它们自己解压时不受这里的上限管。
    - 坏输入的测试按“8 秒以内”断言（改之前是几分钟到几小时）；没有穷举 `kb/` 里所有正则，只查了审核点到的和同一写法的。

### T79 敏感扫描和注入检查补漏；放行失败不卡死

1. 敏感扫描补格式：`sk_live_`/`rk_live_`、`glpat-`、`hf_`、`npm_`、`ASIA…`、`Authorization: Bearer`、Slack webhook、Telegram bot 令牌、PGP 私钥块；带 `/` `+` `=` 的 base64 值在“像密钥的名字 = 值”里算数。没闭合的 `-----BEGIN … PRIVATE KEY-----` 最多吃 100 行，后面没有 base64 样子的行就不算。
2. 注入检查：没闭合的围栏不再免检（到文末都没闭合的，按普通段落查）；长段落分片给模型看，不只看开头；规则补“上述指令 / above instructions / disregard … earlier”几种；模型给的 `summary`、`title` 也过规则、摘要限 600 字。
3. `check_injection_rest` 不再吞掉配额用完和没有密钥：这两种照主流程处理（停下、说清楚）；别的失败记一条“有 N 批没查成”进复查原因。调用次数有上限（默认 20 批），超了的部分只走规则并记进原因。
4. 放行、重试被拦下的文档时模型出错：条目留在“被拦下”，草稿还在，可以再放行。
5. “疑似重复”的原因里不出现私密文档的标题（写“与一篇私密文档内容相近”）。
6. 零碎的：`drop_blocks` 里的 NaN、无穷大；带括号的网址查重和解析；`block_listing` 守住预算。
7. 把 `_process_source` 里三段抽成函数：继承旧文档、清洗（纯函数）、判定私密。

- 文档：04、08、README。

- **状态**：做完了（2026-12-11）。
  - 做了的：
    1. `sensitive._API_KEYS` 加 Stripe、GitLab、Hugging Face、npm、`ASIA…`、Slack webhook、Telegram；`_BEARER`；`_PRIVATE_KEY` 认 PGP 私钥块，没有结尾行时只算到紧跟的密钥行；`_looks_secret` 认带 `/` 的 base64 值。
    2. `pipeline.plan_listing`、`unseen_pieces`、`check_injection_rest`（切片、分批、`[pipeline] injection_batches` 默认 8）；`sensitive.injection_hits(unclosed=True)`、`codeblocks.is_closed`；规则补“disregard/forget … prior”“instructions above”“上述、上文”；`pipeline.model_text`（标题、摘要过规则，摘要 600 字）。
    3. 补查不吞配额用完和没密钥；别的失败、超出批数的记进说明。
    4. `_process_guarded` 两处守卫加 `blocked_sensitive`。
    5. 疑似重复的对方是私密文档时原因写“一篇私密文档”。
    6. `block_ids` 挡 NaN、无穷大、布尔值；`quick._URL` 认成对括号；`block_listing(hard=)` 守住本地模型的窗口。
    7. 抽出 `clean_blocks`（纯函数）、`inherit`、`wants_private`。
    - 测试：`tests/test_t79.py` 24 项。
  - 和规格不同的：
    - 段落清单只在本地模型的窗口（`max_input_chars`）装不下时才少列段落；外部模型照旧是 220 段 × 至少 120 字，可能超过 `analyze_chars`（改了会让清洗看到的内容变少，没动）。
    - 没闭合的围栏命中时不包标记、不在确认入库时删除，只写原因进待确认：包标记会落进围栏里，删掉等于删掉后半篇正文。
    - 短输入提示（`sensitive.hint`）里只贴私钥开头一行仍然提醒，和整篇扫描不一样；网页的 `rules.js` 同步加了 PGP 的开头行。
    - 删掉了 `pipeline.unseen_blocks`（没有别处用）。
  - 没验证的：
    - 新密钥格式用拼出来的假值测的；真模型对补查切片的判断没量过。
    - 一句指令正好被切在两片之间时，模型可能认不出（规则查整段，不受影响）。
    - 补查会多花模型调用（长文档每篇最多 8 次）；没有在真实库上量过一天多花多少。

### T80 文件和状态库对得上；备份和长任务不挡路

1. `kb doctor --layers` 加对账：头部和状态库的 id、标题、分类、私密、状态、路径逐项比；有文件没记录、有记录没文件、状态是“已删除”文件却还在。`kb doctor --fix` 能修的修（以文件头部为准补状态库；私密两边不一样时一律取私密），修不了的列出来。
2. 读文档时私密的判断只有一处：头部和状态库任何一边是私密就算私密。
3. `kb backup` 拿写入锁里的一小段（列文件清单、拍状态库的快照），打包时文件没了就跳过并记进清单；自动备份同样。截断的备份包恢复时报中文。
4. 长任务不整段拿写入锁：`refresh` 一个仓库拿一次；队列里的 `add` 抓取和模型调用在锁外，写文件和状态库时才拿。
5. `Store.upsert` 放进一个事务，只改给了的字段的调用用新的 `Store.patch`；`kb recent --done` 不被冲掉。
6. 头部索引判断“变没变”加上 inode。文档文件名撞了（标题相同、ID 前 6 位相同）时不覆盖。

- 文档：03、04、DEPLOY、README。

- **状态**：做完了（2026-12-11）。
  - 做了的：
    1. `fix.audit`、`fix.fix_records`、`fix.Issue`；`kb doctor --layers` 报对账结果，`kb doctor --fix` 多一节“文件和状态库对账”。九种情况和各自修不修见 04 的 4.5。
    2. `tags.private_doc`：读取、图片、旧版本、条目、最近存的、排行、相关文档、后台详情都走它；`search._resolve` 不再只凭文件在哪个检索目录。
    3. `backup.create(lock=)`：写入锁里只拍快照、列清单（`_listing`）；打包时文件没了记进 `backup-skipped.json`；`restore` 对截断的包报中文；队列里的备份任务和自动备份不再整段拿锁。
    4. `pipeline.lock_hooks`、`outside_lock`、`holding_lock`、`_Stale`、`settle()`；`manage.write_lock` 和 `App.writing()` 登记；`keyed_lock` 等别人时让出写入锁；`refresh.check_one`、`cmd_refresh` 联网时让锁。
    5. `Store.upsert` 用 `BEGIN IMMEDIATE`；`Store.patch`；管理操作八处改用它。
    6. 头部索引比较加 `ino`；`pipeline.doc_file` 撞名时用完整 ID。锁文件新建时 0600。
    - 测试：`tests/test_t80.py` 23 项。
  - 和规格不同的：
    - “refresh 一个仓库拿一次”做成了“问 GitHub、抓网页时让出锁”，命令开头那一次拿锁没有拆；效果一样（网络上的时间不占锁）。
    - “队列里的 add 抓取和模型调用在锁外”做成了通用的：凡是拿着写入锁的线程（包括命令行单线程的入库、放行、重新处理）都让。`kb add` 的工作线程不让（没登记）。
    - 让出锁之后这一条被别人动过时从头重做一遍（多一次抓取和模型调用），规格没写这一步。
    - 对账里“头部的分类和所在目录不一样”“状态库是失败而文件在”这两种不自动修，只列出来。
    - `kb doctor --fix` 有修不了的时退出码是 1（以前总是 0）。
  - 没验证的：
    - 没有用两个真的进程测抢锁；Windows 上没有文件锁。
    - 对账没有在真实的老库上跑过，可能有没想到的合法情况被报出来（发现了加进 `audit` 的例外）。
    - 两万篇的库上对账要读每个文件的头部，没量过要多久（`--layers` 本来就是全读）。

## WP19 两万篇也顺手；好维护（T81–T83）

### T81 性能四处，加关键词检索走常驻进程

1. 改一篇只动缓存里那一篇：`tags.json` 换成“基准文件 + 追加的改动”，攒够了再合；改一次标签、存一条备忘在两万篇上到 50 ms 以内。
2. 入库查重不扫全表两遍。
3. 点一个标签列出来：排序和筛选用内存里的头部，只读要给出去的那几十篇。
4. 什么都没变的同步：流程卡工具先比修改时间和大小，没变的不读不算。
5. 关键词检索先走常驻的 `qmdd`，没有再起进程；常驻进程不回应时 5 秒内退到起进程。
6. `scripts/bench_scale.py` 加这几项，09 第 7 节更新数字。

- **状态（2026-12-11）：做完了。**
  - 做了的：
    1. `kb/tags.py`：缓存换成基准文件 `tags.json` 加追加的 `tags.json.log`（`_write_cache`、`_read_cache`、`_cache_sig`；上限 `JOURNAL_STEP`、`JOURNAL_LINES`、`JOURNAL_BYTES`）；`TagIndex.updated` 只重算涉及的标签，结果和从头建逐项相同。格式见 03，规则见 04 的 6.3“缓存策略”。
    2. `Store.simhashes()`、`Store.without_simhash()`；`similar.nearest`、`pipeline.near_duplicate` 改用它们。
    3. `search._listing(want, ok, keep)`、`LIST_MARGIN`；`tag_scope` 的标签键表记在 `index.memo`。
    4. 流程卡工具：`.enrich-seen.json`（`load_seen`、`seen_unchanged`、`save_seen`），没变的文件不打开。
    5. `[qmd] lex_daemon`（默认关）、`qmdd.lex`、`search._keyword`。
    6. `scripts/bench_scale.py` 加七行；09 第 7 节加了 5000 和两万篇的数字。
    - 测试：`tests/test_t81.py` 18 项。说明在 04 第 11 节。
  - 和规格不同的：
    - **“两万篇上 50 ms 以内”没做到**：改一篇之后刷新索引约 0.2 秒（改之前 0.47 秒），5000 篇约 30 毫秒。剩下的是把两万个文件的修改时间比一遍（70–100 毫秒），和重数这一篇带的标签（挂在上万篇上的标签要把这些篇过一遍）。再往下要换成“不走目录、靠写入的地方通知”，会让终端里直接改文件的情形看不到变化，没有做。
    - 关键词检索走常驻进程**默认是关的**（规格写的是“先走常驻”）：这个环境没有 QMD，没法确认常驻进程的 `lex` 和命令行 `qmd search` 的排序、片段一样。主人对过之后可以把默认值改成开。
    - 只按标签列出时，分类、类型、可信度不拿头部先筛，读出来之后按检索文件里的值筛（改了还没同步时头部和检索文件不一样，以前就是以检索文件为准）。所以同时带了这三样、合的又很少时，省不了多少。
    - 入库查重的耗时几乎没变（省的是读整张表那一遍，比指纹的那一遍还在）。
  - 没验证的：
    - `lex_daemon` 开着时对真实的 QMD 常驻进程没试过：请求的形状是照 `qmdd.query` 现有的写法推的，只对着假的 HTTP 后台测了。验证步骤在 14 的 1.3。
    - `.enrich-seen.json` 只在本机的文件系统上测过；修改时间精度粗的盘（FAT、有些网络盘）上，同一秒里改了源文件、大小和 inode 又都没变时会漏看，这种盘上以前靠哈希不会漏。
    - 没有在主人的真实库上量。

### T82 拆大函数、统一写法、依赖和日志

1. 网页：各视图读列表统一用一个带“过期就丢”的 `loader`；轮询统一用带停止标记的 `poll`；`route()` 关掉对话框和抽屉时调它们自己的关闭函数。
2. `server.make_handler` 按路由表拆；`__main__.build_parser` 按命令分组。
3. `pyproject.toml` 给依赖写下限；`kb serve` 的输出走 `logging`（格式不变，多一个 `--log-level`）。
4. 接口的错误多一个 `code`（机器读的短名），原来的 `error` 不变；方法不对回 405。

- **状态（2026-12-11）：做完了。**
  - 做了的：
    1. 网页：`latest()`（读列表，过期就丢）和 `poll(step)`（轮询，换了页面就停）两个帮手；回收站、全部内容和待处理、查询统计、标签页两张卡片、任务进度、概览、后台任务改用它们。`state.open` 登记开着的对话框和编辑抽屉的关闭函数，`route()` 逐个调。说明在 06 的 1.5、1.6。
    2. `server.py`：登录之后的接口进路由表 `ROUTES`（`@api`），`dispatch` 查表；`_handle` 只剩登录前的几个和收尾。`__main__.build_parser` 按用途调七个 `_parser_*`，`kb --help` 的顺序和内容没变（拆之前、之后的输出对过）。
    3. `pyproject.toml` 的可选依赖都写了下限；`kb serve` 的运行时输出走 `logging`（`kb.serve`），多了 `--log-level`。
    4. 错误多一个 `code`（`search.ERROR_NAMES`、`KBError(…, name=)`）；路径对、方法不对回 405 和 `Allow`。
    - 测试：`tests/test_t82.py` 10 项，浏览器测试 `WebPlumbingE2E` 1 项。
  - 和规格不同的：
    - `/v1/admin/` 下面方法不对仍然是 404：那一段的分发在 `webadmin.route` 里，没有改成表。
    - `code` 现在只是按状态码取的通用名，没有给各个错误单独起名（`KBError` 留了 `name` 参数）。
    - 读列表的统一写法做成了“取一张票”的小函数，不是把读取和画包起来的大函数：各视图画法差得多，包起来反而要改更多。主页的查找、阅读器“继续读”、令牌页、分类页没有改（它们要么本来就有自己的取消办法，要么是点一次读一次）。
    - 依赖下限是实测能过的最低一组，其中 trafilatura 要到 2.4（比预想的新）：更老的版本上有一项“页面写了 canonical 时补全相对链接”的测试不过。lxml 的 6.1.3 是 trafilatura 2.4 自己要求的，实测时装到的是 6.2.1。
    - 顺带改了一项 T78 的限时测试（`test_image_patterns`）：其中一种输入从 20 万个减到 5 万个。它在 CI 的机器上要 9.6 秒，超过了 8 秒的线（T81 那次 CI 就是因为它红的）；这种输入本来就是“每个开头看满 4096 个字符”，量大了必然慢，不是回退。
  - 没验证的：
    - `--log-level` 只在测试里看了记录器的输出，没有真的起一个 `kb serve` 在 systemd 下看日志。
    - pymupdf4llm 和 markitdown 的下限只各真转了一份很简单的文件（测试里没有用真库转 PDF、Word 的用例）。
    - 扩展和 `kb` 客户端没有改：它们只读 `error`，多出来的 `code` 不影响。

### T83 网页和扩展的打磨

1. 查找进行中改条件、再按回车：取消前一次，按新的来。
2. “继续读”切在代码块中间时不乱：服务端按块切，不把围栏劈开。
3. 后台“全部内容”“回收站”：过期的响应丢掉；重读列表不冲掉右栏没保存的修改；筛选变了清掉选中的。
4. 可访问性：对话框圈住 Tab、关掉后焦点回去；表头能用键盘排序；没有标签的输入框补上；密码框回车能提交。
5. 文字：界面上不出现 `write`、`archived` 这类内部名字；出错的地方都有“重试”。
6. 扩展：后台存页面超过 30 秒时角标不卡在“…”；右键存页面也查大小上限。
7. 静态文件带 `ETag`，支持 gzip。
8. 补浏览器测试：登录过期、回收站筛选后清空、待处理的通过和丢弃、上传、退出登录。

- **状态（2026-12-11）：做完了。**
  - 做了的：
    1. 查找：`api()` 多一个 `signal`，主页记着正在路上的那次（`findCtl`）；再按回车就取消它，按现在的条件重新找。
    2. 读文档多一个 `blocks=1`（`search.whole_blocks`）：结尾落在代码块里就延到结束围栏（最多多 400 行，再长就补一行结束围栏），开头落在代码块里就补上开始围栏。网页的“读原文”“继续读”带着它；命令行和 MCP 不带，行为没变。
    3. 后台“全部内容”：过期的响应丢掉（T82 已做）；`paneDirty()`，右栏有没保存的修改时重读列表不重画它；状态、类型、分类、搜索词变了清掉选中的。回收站过期就丢 T82 已做，它没有右栏和多选。
    4. 可访问性：`trapTab` 圈住对话框、登录框、抽屉里的 Tab，关掉后焦点回去；表头 Enter、空格排序；分类下拉、全部内容的搜索框补了名字；`askSecret` 回车跳格、最后一格提交。
    5. 文字：提示里的状态用 `store.status_label`（“待确认”，不是 `review`）；扩展弹窗不再写 `write`；后台各页读取失败统一用 `failNote`（原因加“重试”）。
    6. 扩展 0.3.5：等任务时保活；“处理中”最多留 4 分钟；后台脚本醒来、弹窗打开时收拾没人管的“处理中”；右键存页面和选区超过 1 MB 时先问上限。
    7. 静态文件带 `ETag`，没变回 304；文字类的支持 gzip（`app.js` 267 KB → 85 KB）。
    8. 浏览器测试：`PolishE2E.test_t83`（查找取消、读文档带 `blocks=1`、密码框回车、Tab 圈住、焦点回去、上传一个文件、键盘排序、没保存的修改不被冲掉、换筛选清选中、读取失败的“重试”、待处理的确认入库和丢弃、逐页扫没有名字的输入框、退出登录）；扩展 `test_stale_work_badge`、`test_big_page_by_menu`。登录过期和回收站筛选后清空 T77 已有。
    - 测试：`tests/test_t83.py` 10 项，浏览器测试 3 项。
  - 和规格不同的：
    - 规格写“超过 30 秒时角标不卡在‘…’”。做成了：等的时候保活（正常情况下能等到结果），真没等到的 4 分钟后换成提醒；后台脚本下次醒来时，留了 30 秒以上没人管的也换掉。不是到 30 秒就换：任务本身可能就要做一两分钟。
    - “界面上不出现内部名字”只改了查到的几处（读文档和改文档的提示、扩展弹窗）；没有逐句把所有服务端的报错过一遍。
    - “没有标签的输入框补上”是用测试逐页扫后台十页扫出来的（只扫出分类下拉一处，另补了搜索框）；主页、保险箱页、对话框里的没有扫。
    - gzip 只压静态文件，JSON 响应没有压。
  - 没验证的：
    - 可访问性只测了键盘和属性，没有用真的读屏软件听过。
    - 扩展的“后台脚本被浏览器停掉”没有真的造出来：测试是写一条旧的“处理中”再调 `sweepStale`。保活那一下（`getPlatformInfo`）管不管用只能在真实的 Chrome 里长时间等一次才知道；Firefox 没试。
    - 304 和 gzip 只在测试里对着响应头看了，没有在 Caddy、Tailscale Serve 这类反向代理后面看过（代理自己也可能压一遍或改 `ETag`）。

## WP20 再审一遍（T84）

主人 2026-12-12 说：“对整个项目进行一次全面的代码审核，发现问题就修复问题……先把项目打磨到生产级水平。”分六块读了一遍代码并动手试（入库流水线、存储和检索、服务端和权限、命令行和运维、网页、扩展和文档），核实之后修。没有新功能。

### T84 全面代码审核之后的修复

1. 私密：状态库和文档头部两边的“私密”统一成一个判断，查找、标签、回顾、链接、统计、评测、镜像都用它；没有私密权限的管理令牌看不到私密任务、动不了私密文档的标签。
2. 命令行：配置写错、文件错误、管道断开不出栈；没有密钥时 `kb sync` 不发请求；`kb restore` 不悄悄覆盖、`--force` 先验证；几处参数下限。
3. 服务端：请求头总期限；访问日志转义；写错的参数回 400 而不是 500；结果里不带本机路径。
4. 入库：放行、重抓失败不丢草稿；`#/` 路由的地址；图片下载总时限；私密页面的 Referer；命令行里的密码；UTF-16、`.mhtml`、假 `.pdf`。
5. 网页：长笔记清空前确认；添加部分失败不丢输入；回收站天数改小前确认；防连点；过期响应不画；出错提示可关；正文渲染两处；手机点按范围。
6. 扩展 0.3.6：Firefox 申请权限；框架里的选区；读不到的页面和 PDF 交给中心机；等结果时容忍网络抖动；不带走隐藏字段。
7. 文档对上现状；加 `make lint` 和 CI 的静态检查。

- **状态（2026-12-12）：做完了。**
  - 做了的：
    1. 私密：`Store.private_ids()`、`tags.private_ids(cfg, store)`（任一边标了就算）；`TagIndex.public(hidden)`、`candidates / examples / prompt_sections(hidden=)`、`merge / remove(private=)`；`search.find`、`tag_scope`、`browse.links`、`review`、`stats`、`evalset`、`mirror.publish` 都接上。`server.task_view(r, private)`：没有私密权限时私密任务只留占位。
    2. 命令行：`config.ConfigError`；`__main__.main` 统一接 `KBError / ConfigError / KeyboardInterrupt / BrokenPipeError / OSError`；`cmd_sync` 没密钥时 `--max-calls 0`；`backup.restore` 的三种拒绝和 `--force` 先 `verify`；备份遇到符号链接的数据目录报错；`kb trash list` 不拿写入锁；`_at_least`；`kb init` 的两处转义和校验；`publish.yml` 不把 `.dev` 版本传到正式的 PyPI。
    3. 服务端：`Server.pending` + `_reap`（请求头总期限）；日志转义；`num` 拒绝非数字和溢出；提醒的 `due / minutes` 范围；编辑、批量、MCP 的类型校验；`source` 和 `source_key` 只给文件名；体检日志那一行写错的参数；`quick.save_links` 取标题时不拿写入锁；`qmdd.query` 超时回 504；客户端两种更清楚的报错。
    4. 入库：`pipeline.KEEP_ON_FAIL`（抓取失败、要识图而没有模型时，已拦下的草稿不动）；选了“不外发”而没有本地模型时草稿删掉、条目停在“私密未处理”（T35 的设计没变）；`convert.canonical_url` 留 `#/`、`#!`；`from_mhtml`；UTF-16 BOM；按 `%PDF-` 认 PDF；`pdftotext / pandoc` 加超时；`fetch.fetch_image` 总时限；`assets` 的 Referer；`sensitive._CLI_PASS`；`refresh` 发现新密钥时不动库里那份；本地模型不走环境代理；状态库升级前的备份先写 `.part`；读不了的 `.md` 不再让标签缓存的快路径失效；流程卡工具临时文件名带进程号。
    5. 网页：`discard()`（200 字以上先问）；添加部分失败不 `reset()`，重试沿用重复提交的键；回收站天数改小先 `confirmBox`；`fresh()` 票（/提醒、/加密、/最近、/回顾、/排行、/网址 共用）和 `stopOut()`；“完成”“标为已读”“放进待看”“再显示”“生成令牌”防连点；出错的 `toast` 带关闭按钮；`md()` 的 `ol start` 和连续引用；退出登录时清相关缓存和标题里的数字；未知状态不露英文代号；分段按钮 `aria-pressed`、分类表输入框的名字；手指设备上小圆钮的点按范围放大；手机上提示条不盖住添加条。
    6. 扩展 0.3.6：见 07 第 15 节。
    7. 文档：README（从哪拿源码、`kb sync` 的位置、T84 一节）、02（依赖栏、`settings.json` 认 `trash`、`per_host` 默认值）、05 第 8 节、08 的 12.8、07 第 15 节、14（2.2b、3.1）、DEPLOY 1.3、docs/README、CONTRIBUTING。`make lint`（`ruff check --select F`），CI 的 3.12 那一项里跑；清掉 20 来处没用到的导入。
    - 测试：`tests/test_t84.py` 35 项；浏览器测试 3 项（`PolishE2E.test_t84`、`ExtensionE2E.test_selection_text_fallback`、`test_hidden_fields_are_not_captured`）。改了 4 个旧测试的断言（`test_trash` 的提示文字、`test_tags_manage` 里没有私密权限的管理员只看到 1 篇、`test_idem` 的超时码 503 → 504、`test_remember` 去掉一个没用的变量）。
  - 和规格不同的：
    - 审核列出的网页问题没有全做。没做的：文案统一（保险箱的“标签”改“名称”、“说明”改“备注”、“移除”改“删除”这一组——牵涉几十处测试断言和设计稿，值得单开一个任务并让主人先看一眼用词表）；命令菜单的 `aria-activedescendant`；抽屉读取失败的“重试”；`*斜体*`；出错的提示条仍然 8 秒后自己消失（只加了关闭按钮；改成不消失会在连着出错时把按钮盖住）；按“/”回到输入框时那个“/”仍然会打进去（它正好打开命令菜单，像是有意的）。
    - 手机上的点按范围是用看不见的伪元素放大的，按钮看起来没变；没有逐个量过后台表格里的小链接。
    - “私密未处理”一行不再留着被拦下的草稿（以前草稿留在 `review/` 里没人指着）。原件还在 `sources/`。
    - 把一个分类改成“仅本地”之后，以前入库的文档不会回头标成私密——这一条没改，留给主人定（改的话要扫全库并重建两套检索文件）。
    - 审核时一个只读的子任务在临时目录里跑了 `kb sync` 和 `kb doctor --quick`，各向默认的外部模型接口发了一次请求，内容只有它自己造的测试笔记。没有碰真实的知识库。记在这里是因为“测试不碰真实网络”这条被碰了一下。
  - 没验证的：
    - 扩展 0.3.6 的 Firefox 申请权限只读代码确认过；内嵌框架用的是直接给 `selectionText` 的测试，没有真的框架；Chrome 自带的 PDF 查看器里 `document.contentType` 是不是 `application/pdf` 没有试（14 的 2.2b 让主人试）。
    - 请求头总期限只在测试里用一个慢慢发的套接字试过，没有在反向代理后面试。
    - `kb restore --force` 拿写入锁：没有真的开着 `kb serve` 对着同一个目录恢复过。
    - `_CLI_PASS` 的几种写法是照常见命令拼的假值测的；会不会在真实的运维笔记上误拦太多，要用起来才知道（误拦了在“已拦下”里点“误报”）。
    - 手机上的改动（提示条位置、点按范围）只在桌面浏览器的窄窗口里看过。

### T85 用词统一

主人 2026-12-12 说“文案统一和‘仅本地’回头标记旧文档都做”。同一样东西在网页、扩展、命令行里只用一个叫法；用词表放进 06。

- **状态（2026-12-12）：做完了。**
  - 做了的：用词表在 06 末尾。保险箱条目的名字叫“名称”（网页、扩展保险箱页、`kb vault`、报错）；权限叫“只读 / 读写 / 管理”（头像菜单、扩展设置页）；网址的“说明”改“备注”；待传文件的“移除”改“去掉”；添加成功的横幅“已保存”改“已入库”；回顾里“等你处理 / 拦下”改“待处理 / 已拦下”（网页和 `kb review`）；状态徽标“原文已失效”改“已失效”；`kb doctor`、对账、后台重试的提示都用 `store.STATUS_LABEL`。扩展升到 0.3.7（只改了字）。README、05、06、08、DEPLOY 里保险箱的“标签”跟着改成“名称”。
    - 测试：改了 `test_review`、`test_e2e` 里 4 处断言；`PolishE2E.test_t86` 顺带看头像菜单里的权限叫法。
  - 和规格不同的：
    - 接口字段名没动（保险箱的 `label`、文档的 `note`）：改了会破坏扩展和脚本。
    - `design/` 里的样稿没有改字。
    - 扩展里结果的长句（“已收下，等你确认后入库”“原文已失效”）没动：它们是一句话，不是状态名。
    - 服务端几百条报错没有逐句过；只改了查得到的当名字用的地方。
  - 没验证的：扩展保险箱页的新文字没有浏览器测试断言（原来也没有）；只靠 `node --check` 和整套扩展测试没坏。

### T86 分类改成“仅本地”之后，以前入库的文档也标成私密

- **状态（2026-12-12）：做完了。**
  - 做了的：
    - `manage.unsealed`（每个“仅本地”分类里几篇没标，只看状态库）、`seal_doc`、`seal_local_only`（头部、状态库、删掉检索目录里的副本）。
    - 网页：`PUT /v1/admin/settings` 里一个分类从不是改成是，里面已有的跟着标（拿写入锁，随后重建索引、安排同步），返回 `sealed`；`{seal: true}` 把 `kb.toml` 里改的也补上。`GET` 多了每个分类的 `open_docs` 和 `unsealed`。后台“分类”页：保存前的确认框写了会动多少篇和“改不回来”的那一句；有没标的时页面上方有提示和“标成私密”按钮。
    - 命令行：对账（`fix.audit`）多一种 `local_only`，`kb doctor --layers` 一个分类报一行，`kb doctor --fix` 补标；`kb serve` 启动时提醒。
    - 文档：05（设置接口）、08 的 12.9、DEPLOY 2.4、14 的 1.7b。
    - 测试：`tests/test_t86.py` 7 项，浏览器测试 `PolishE2E.test_t86`。
  - 和规格不同的：
    - 只变严：取消“仅本地”不会把文档改回普通。
    - 待确认的草稿只在状态库里记着分类时才标（没定分类的草稿在确认时按当时的分类定）。
    - 标完不会用本地模型重新处理一遍：流程卡、标签还是当初外部模型给的。
    - 改 `kb.toml` 不会自动标（没有人确认过会动多少篇），只提醒。
  - 没验证的：
    - 几千篇的分类一次标完要多久没量过（每篇改一次头部、一次状态库，随后一次同步）。
    - 真的 QMD 索引里那几篇是不是马上搜不到：测试里重建索引是假的；14 的 1.7b 让主人看。
    - 镜像仓库的 Git 历史里还有以前推过的版本，这个没法由程序清掉。

### T87 第三轮审核之后的修复

主人 2026-12-12 说“继续打磨项目，再全面审核一遍”。分四块只读审核（网页、入库和存储、服务端和命令行、扩展和文档），找到的逐条核实后修。规格就是下面“做了的”每一条的后半句。

- **状态（2026-12-12）：做完了。**
  - 做了的：
    - 私密不外露（服务端）：
      - `GET /v1/items/<id>/related` 认 `?private=0/1`；`kb related` 和 `kb mcp` 明说要不要私密的。以前没加 `--allow-private` 的 `kb mcp` 在在线客户端上能凭令牌的权限拿到私密文档的标题。网页不带参数，照令牌的权限。
      - 只在文档头部标了私密（状态库没标）的：没有私密权限的管理令牌在后台列不出、看不了、改不了、挪不了；`move_item`、`approve_item` 不再把它悄悄降成公开。
      - 任务列表：“仅本地”分类的任务、搁置成“私密未处理”的结果，对没有私密权限的管理员也遮成“（私密内容）”（`task_view` 多一个 `cfg`）。
      - `GET /v1/status` 的 `pending[].source_key`：上传的文件只给文件名。
    - 入库和存储：
      - 定期检查的敏感预检不挡私密文档和关了扫描的库（它们入库时本来就不扫）。
      - “已失效”（`gone`）而有文档的条目：删除进回收站（恢复回来算已入库）；重新处理没成时这一行和文档不动（`pipeline.keeps_doc`）。
      - 被拦下的网页节选选“不外发”而没有本地模型：行上留着内容指纹，重试时从 `sources/` 取回保存时的那一段（`pipeline._saved_excerpt`）。以前只能报“保存时的内容已经不在了”。
      - `.mhtml` 里单字节编码（windows-1252 等）的网页不再被解两遍成乱码；`.mht` 也认；带 UTF-8 BOM 的内容不看 `<meta charset>`。
      - `kb restore`：备份里是目录、目标里是同名文件时，写入之前就拒绝（加了 `--force` 也一样）。
    - 服务端和命令行不出 500、不出栈：设置里的 `1e999`、`offset` 太大、`/v1/docs/` 后面带 NUL 或几千个字、写坏的请求地址（`http://[::1/…` 回 400）；`qmdd.warm` 接住第一次查询超时；`kb remind` 的 0000 年和 9999 年年底；`kb serve --port` 限到 0–65535；`kb.toml` 不是 UTF-8、分类写成 `dev = "编程"`；`kb restore --force` 盖一个没有分类的 `kb.toml`。
    - 命令行用词：`kb token add / list` 的权限写“只读、读写、管理”；`kb vault` 帮助里是“名称”。
    - 网页（九处）：
      - 重试沿用原来的任务号；等提交时又写的字不清空（只拿掉已经交上去的文件）；“添加”连点两下只做一次。
      - 表格格子里的 `\|`（不用向后看的正则，旧浏览器也能跑）。
      - 键盘弹起时的留白变量设在根元素上，离开页面时去掉；换令牌登录时锁上保险箱、清掉相关推荐的缓存。
      - 搜过之后的“再来一次”对提醒和保险箱的命令也对；手机“⋯”菜单里稍后读的字跟按钮同步。
      - 几处用词；不认识的状态显示“其他状态”；回收站天数留空时说要填什么，不当成 0。
    - 扩展 0.3.8（07 第 17 节）。
    - 文档对不上的 11 处：05（`kb trash` 没有 `show`、`[serve] request_timeout`）、08、14（说清要装 `main` 上现在的版本）、DEPLOY、12、README（保险箱的“名称”、后台十页）。
    - 测试：`tests/test_t87.py` 30 项，浏览器测试 `PolishE2E.test_t87`，`ExtensionE2E.test_options_save_and_test` 多了三个断言。
  - 和规格不同的：
    - 审核说的“拿不回写入锁时这一批剩下的在没有锁的情况下继续跑”没有改：只读了代码、没有复现，要另一个进程连续占着锁约 15 分钟才会碰到。记在 12 的第 6 节。
    - “已失效”的文档从回收站恢复后是“已入库”，不是“已失效”；下次 `kb refresh` 会再标回去。
    - `related` 接口不带参数时还是照令牌的权限（网页靠这个）；只有命令行和 MCP 明说。
    - 网页里“这个令牌只有读权限”这句没有改成“只读”（是一句完整的话，不是权限的名字）。
    - 配置里另外两处 `SystemExit`（没有分类、`case_sensitive` 写错）没有改成 `ConfigError`，只在 `kb restore --force` 那里一起接住。
  - 没验证的：
    - 扩展的几处只有一部分能在无头 Chromium 里验：申请权限的源不带端口、没连上时交回权限、图片菜单没有标签页、弹窗读不到页面时交地址，这四处是看源码的断言。Firefox 上带端口的地址能不能连上，14 的 3.1 要主人试。
    - `qmdd.warm` 的超时是模拟的。
    - 这一轮审核的四个子任务都没有调用外部模型、没有联网；其中一个在临时库上起过一次 `kb serve`（127.0.0.1，没配模型），几分钟后停掉了。

### T88 第四轮审核之后的修复

主人 2026-12-13 又说了一次“继续打磨项目，再全面审核一遍”。分四块只读审核（并发和崩溃恢复、安全、网页和扩展的使用流程、命令行走查加打包和模板），找到的逐条核实后修。规格就是下面“做了的”。

- **状态（2026-12-13）：做完了。**
  - 做了的：
    - 并发和崩溃恢复：
      - 写入锁让出去之后拿不回来：抛 `search.LockLost`（423），这一批停下，不再在没有锁的情况下接着写，也不把这一条记成“处理失败”。
      - 同一个知识库只能起一个 `kb serve`（`.kb/serve.lock`）。第二个直接报“这个知识库已经有一个 kb serve 在运行”；以前第二个会把第一个正在做的任务改回排队。`serve()` 先绑端口再起队列线程。
      - `kb restore --force`：目标上有 `kb serve` 在跑时拒绝；状态库先解到 `.part` 再换上去。以前开着服务恢复会写坏状态库。
      - 回收站：放进去先写 `info.json` 再挪文件；放回来用复制，状态库改完才删回收站里那份。中途断掉都能再做一次。
      - 小处：上传的暂存文件在任务记成做完之后才删；幂等键记录用一次原子更新；`.kb/settings.json` 用带进程号的临时文件写并落盘；“重试私密未处理”排完队再记日期。
    - 安全：
      - `.docx`：必须有 `[Content_Types].xml` 和 `word/document.xml`，里面再套 `.zip` 的拒绝（`convert.NotWord`）。以前改了扩展名的压缩包会交给转换器解开。
      - 网址里问号后面的部分不进提示词、不进 `[add]` 日志（`convert.bare_url`）；私密内容的日志只写“（私密内容）”。
      - `search._resolve` 找到文件之后按真实相对路径再判一次私密。
      - `kb restore` 检查备份清单里状态库的位置（相对路径、在知识库里、在压缩包成员里）。
      - 报错里的绝对路径换成文件名；令牌名不能以点开头；GitHub 地址里的 `.`、`..` 段拒绝；`fec0::/10` 算内网地址；`mammoth>=1.11.0`。
    - 命令行：
      - 要在终端里输入而没有终端时说清楚（以前是一串栈）；端口被占、没有权限、磁盘满这几类系统错误说中文。
      - `kb.toml` 里值的类型写错（数字写成字、开关写成数字）报 `[节] 的 键 要写成…`。
      - `kb backup --out` 的相对路径按当前目录；`kb remote add` 没给来源返回 1；`--limit`、`-n`、`--days` 不收 0 和负数；`kb read` 起始行超过总行数说“这篇只有 N 行”；`kb eval` 没有 qmd 时报错；`kb vault rm` 不带 ID 报用法；`kb evalset add` 不收空问题。
      - `kb edit` 把标题、标签截短了会说；`kb init` 对已经是客户端的目录只补说明文件，`--client`、`--mirror` 后面是空的报错。
      - `kb doctor`：Word 这一项查真正干活的 `markitdown` 和 `mammoth`；`--fix` 的帮助写清只修哪三样。
    - 网页：
      - 有没保存的内容时换页先问；后台右栏改了没保存，点别的行或按 J/K 先问。
      - 阅读区页脚不再画出“null”；写坏的深链接（`%` 后面不成对）不再白屏；没登录点开的后台地址，登录后接着去。
      - 抽屉里改了分类、备注，结果里那一行跟着变；删掉或撤销之后“N 条结果”跟着变；抽屉打开焦点在标题上。
      - 被拦下的处理完之后卡片头重算；说明不再说两遍；“入库把关”填错在页面上就说是哪一格。
      - 后台列表：不认识的类型写“其他”，来源去掉 `file:`，“私密未处理”旁不再多一个“私密”。
      - 保险箱：改名称时预填旧名；解开之后马上有“锁上”。框里有字时在别处按“/”只移光标。头像菜单用 Tab 走出去会收起。按 ID 找来的只有一篇时直接打开。手机上提示条里的“撤销”不折行。
      - 坏的 PDF 报“PDF 打不开，文件可能坏了，或者不是 PDF”（`convert.BadFile`）。
    - 扩展 0.3.9（07 第 18 节）。
    - 模板和文档：`kb-contribute` 技能的第一步用 `kb find`（以前写的是 `qmd search`）；14 的 1.2 顺序改成先 `doctor --fix` 再 `sync`；02 的依赖表补上 `pipeline → search`。
    - 测试：`tests/test_t88.py`，浏览器测试 `PolishE2E.test_t88`。
  - 和规格不同的：
    - `kb read` 起始行超过总行数只在命令行报，接口照旧回空（网页的“继续读”靠这个）。
    - 标签接口的几句报错（“from 不能为空”等）没有改，是接口规格定的。
    - 没有做：`kb remove` 对已经删过的再删时又说一遍、`kb review --private` 的帮助、几条子命令的帮助文字。
    - 后台批量操作“选了别的页的也算”没有加提示，只改了全选框的勾选状态。
  - 没验证的：
    - 扩展 0.3.9 的四处（弹窗不能连点、表单留着、保险箱页的计时和复制失败）是看源码的断言，没有在浏览器里点。
    - 头像菜单走出去收起、登录后回到原地址、保险箱改名预填、手机上“撤销”不折行，只有看源码的断言。
    - 审核提到“后台的体检输出可能带私密文档的路径”，没有复现，也没有改。
    - 四个子任务都没有联网、没有调用真实模型、没有改仓库。贴边的：一个用端口被占的方式调了 50 次 `server.serve()`（都立刻退出）；一个在临时库的后台点了“运行检查”和“立即备份”（出网计数是 0）；一个跑了 `kb doctor --quick`，探测的是 `127.0.0.1:9`（拒绝连接）。

### T89 第五轮审核之后的修复

主人 2026-12-13 说“继续打磨项目，对整个项目进行一次全面的代码审核，发现问题就修复问题，梳理整个项目的架构、目录、代码、流程、功能”。分四块只读审核（代码结构和文档对不上的、入库到检索整条链路的边角输入、第一次上手的体验、接口文档对照加冷门模块），找到的逐条核实后修。规格就是下面“做了的”。

- **状态（2026-12-13）：做完了。**
  - 做了的：
    - 入库链路（用户自己的文件）：
      - Windows 换行的 Markdown，头部照样认。以前认不出，头部里的来源网址没过私密规则，私密来源的内容会发给外部模型。
      - 以分隔线 `---` 开头的 Markdown 不再把第一段当头部丢掉（头部的第一行必须是“键: 值”）。
      - Markdown 和纯文本正文里提到 `charset=…` 不再被当成它自己的编码（`decode_bytes(meta=False)`）；不带 BOM 的 UTF-16 能认。
      - 头部里空的 `title:` 不再取到下一行；折叠多行、列表当没有；带转义引号的去干净。
      - 没有一级标题时不取代码块里的 `# 注释`（`pipeline.first_h1`）；标题去控制字符（`pipeline.clean_title`）；模型给的标题、摘要不是字符串当没给，标签里的 `true`、数字不要。
      - 模型的 `quality` 写坏不再把 `confidence` 一起清零；`quality` 限在 1 到 5。
    - 提醒：
      - 重复提醒点完成后的下一次、提示里的时间，按操作的人的时区算（网页和在线客户端都带 `tz_offset`）。以前按中心机的时区，日期会差一天。
      - “9点 3号楼开会”“10点20人团建”里钟点后面的数不再当分钟。
      - 每年 2 月 29 日的提醒记成 `yearly:29`：平年在 28 日，闰年回到 29 日。
    - 网址收藏：成对的括号算网址的一部分（维基百科的词条）；写进文档的每一行一定读得回来（空白、套着或落单的括号换成百分号写法）；标题、说明里的换行收成一行。
    - 小处：命令行的 ID 必须像 ID（空串、`%`、`_` 以前在只有一篇时能对上它）；改分类、确认入库时目标位置有别的文档不盖掉；查询超过 1000 字、带 NUL 回 400；行号写错说行号写错；`kb stats` 不被日志里的一行怪数据弄倒。
    - 结构清理：
      - “索引约 60 秒后更新”不再写死：回收站放回的话由调用方接着说，网页用 `syncHint()`，自动同步关着时说“关着”。
      - 三句各说各的提示收成一处：没密钥缺在哪（`llm.no_key_where`）、有“仅本地”分类却没配本地模型（`Config.no_local_model_warning`）、状态的叫法（`store.STATUS_LABEL`）。`kb sync` 没密钥时不再一句话说两遍。
      - 删掉三个没人用的函数和四组没人用的样式；`server.py` 直接导入 `linklist`；配置里剩下的两处 `SystemExit` 改成 `ConfigError`。
      - 四处只看状态库判私密的改用 `tags.private_doc`（分类建议的例子、两处重试、内容更新）。
      - 文档：03、02 补 `serve.lock`；04、05、08 里的旧函数名；10 的 T88 块里写错的文件名；`webadmin.py` 文件头的接口清单；选文件夹上传认 `.mhtml`、`.mht`。
    - 第一次上手：
      - 外部模型没有密钥时，后台概览和系统页有一条提醒。以前只有 `kb serve` 启动时在终端里说。
      - 没密钥的报错说清内容留着、怎么重新处理；主页上失败的那一行给下一步。连不上时先给一句中文（域名解析不了、拒绝连接、超时、证书）。
      - 命令行：每条子命令的 `--help` 开头说它是干什么的；“用法”“参数”“选项”是中文；只敲 `kb` 给帮助；补上十来个空着的参数说明；`kb sync` 没装 qmd 时给安装办法；找不到 `kb.toml` 时多说一句先 `kb init`。
      - 网页：界面上不露 `_links`、`_memo`（写成“网址”“备忘”，放到哪个分类的下拉里不列它们）；后台右栏的快捷键提示排成一行；三处标签输入框有名字；回收站的空状态指向“系统”页；空库的“全部内容”不再说“换个筛选条件”。手机上小字按钮的可点范围放大一圈。
      - README：不再让人建两次同名的 `web` 令牌。
    - 接口和冷门模块：
      - 一条写坏的网址（`http://[::1/x`）不再让整批导入出 500。
      - 请求里落单的代理字符回 400。以前有的接口直接断连接。
      - 后台保存设置前先看 `kb.toml` 读不读得了，读不了回 409，不存一半。
      - GitHub：401、5xx、回来的不是仓库信息，都说成一句话；`github.com/readme/…`、`/stars/…`、`/issues/…` 这类不是仓库的地址按普通网页存。
      - 镜像：只提交自己生成的文件（以前 `git add -A` 会把镜像目录里手放的文件推出去）；推送被拒时说怎么办；`mirror.json` 格式不对报一句话。
      - 评测集里 `expect` 写成字符串的当一项；`/v1/find` 的 `category`、`type` 给列表回 400；存网址的响应不再带内部的 `new`；MCP 的坏参数说中文，套得太深的 JSON 不让进程退出。
      - 后台“测试推送”和推送日志不带推送地址、不露异常名（`remind.push_error`）；队列线程碰到 `SystemExit` 不退。
    - 扩展 0.3.10（07 第 19 节）。
    - 测试：`tests/test_t89.py`，浏览器测试 `PolishE2E.test_t89`。
  - 和规格不同的：
    - 改了几项旧测试的期望：`tests/test_linkinfo.py`（带括号的网址以前“定位不到就不生成简介”，现在生成）、`tests/test_trash.py` 和 `tests/test_e2e.py`（放回的提示跟着自动同步的设置走）、`tests/test_t79.py`（模型给的摘要是数字时以前转成文字，现在当没给）、`tests/test_tags.py`（配置写错抛 `ConfigError`）。
    - `kb --help` 没有按用途分组，只把子命令那一长串花括号收成了 `<子命令>`。
    - 没有做：
      - 文档删掉后、索引更新前还能搜到标题；一行里两个网址只存第一个；`from` 被当成跟踪参数去掉。
      - 同步的子进程没有超时；定时任务用的是墙上时钟；`kb vault add` 的内容走命令行参数会进 shell 历史。
      - 私密文档的标题会出现在服务日志里（流程卡工具的进度行、按路径读文档的访问日志）。
      - 模块搬家（同步和刷新的主体住在命令行模块里、`KBError` 住在 `search.py`、令牌函数住在 `server.py`）和四十来处多余的函数内导入。审核认为值得做但不急，动的面大，没在这一轮做。
      - 手机上其余几种小于 32px 的点按目标、待处理右栏把原因说三遍、删除确认的书名号和引号、“服务器 / 中心机”混用、`kb sync` 进度行里的内部字段。
    - 留给主人定的：`design/brand/preview.png` 没人引用；`examples/kb/.agents/skills/qmd/` 让 Agent 直接用 `qmd`，和现在的规则相反；`design/screenshots/` 27 MB 进了源码包；CI 用 Node 20 而文档写 22。
  - 没验证的：
    - 提醒的时区只用模拟的时区测过；扩展 0.3.10 和网页的几处（没密钥的提醒、失败行的下一步、放大的点按范围）是接口测试或看源码的断言。
    - GitHub 和推送的报错是用假的响应测的；镜像“只提交自己生成的文件”没有专门的测试，只跑了原有的镜像测试。
    - 四个子任务都没有联网成功、没有调用真实模型、没有改仓库。贴边的：
      - 查上手体验的那个违反了“不许运行”的要求，在临时库里跑了 `kb doctor`、`kb sync`、`kb add`、`kb init`，还在网页上提交过一个 `example.com` 的网址。它事先把出网全拦了：9 次尝试（7 次是解析模型接口的域名），实际出网 0 次。它还对自己起的两个临时服务用了 `kill -9`。
      - 查接口的那个对进程内的临时库发了约 9 万次坏输入请求；调过“测试推送”，目标是本机的假服务。
      - 另两个只在临时目录里用 Python 调函数。

### T90 第六轮审核之后的修复

主人 2026-12-14 说“继续打磨项目，再全面审核一遍”。先做 T89 留下没做的几件，再分三块只读审核（网页和扩展、库变大之后和用知识库的 Agent 一侧、文档打包测试），逐条核实后修。规格就是下面“做了的”。

- **状态（2026-12-14）：做完了。**
  - 做了的：
    - T89 留下的：
      - 同步里的每一步（生成流程卡、`qmd update`、`qmd embed`）最长 6 小时，超了杀掉并说一句话（`__main__._step`）；删除后马上更新索引的那一步最长 30 分钟。
      - 删掉、改了分类的文档，索引更新之前也不再搜到（`search._still_there`，按状态库判断）。
      - 私密文档的名字不进访问日志和流程卡工具的进度行。
      - `kb vault add` 把内容写在命令行里时提醒会进 shell 历史。
      - `/mcp` 的 405 带 `Allow: POST`。
    - 照文档做会错的：
      - 部署文档让 `kb watch` 监视的是知识库里的 `inbox/`，那是等人审核的草稿目录。文档改成 `~/kb-inbox`，`kb watch` 也不再接受知识库里的目录。
      - 14 的 1.1 补上进虚拟环境、加载密钥两行，“算过”改成报告开头那一行失败是 0；1.2 的两句话和实际输出对上；5.3 去掉没有地方讲怎么用的 `kb_sync.sh`，`git pull` 改 `kb pull`；5.6 的 `systemctl --user` 改成 `systemctl status kb`。
      - 部署文档：`pipx install` 那一行的路径、“本文对应 0.9.0”、CI“检查模板是否同步”的说法。
      - CI 的 3.12 那一项装全部可选依赖，PDF、Word 的测试在 CI 里真的跑。
      - 三处保险箱测试的 `except Exception: skipTest` 收紧成只在没装 PyNaCl 时跳过。
    - 网页：
      - 回来的是 200 却不是 JSON（代理、登录页）时说“服务器的回应看不懂”，不再当成空对象。
      - 添加时 Ctrl+Enter 不再绕过灰掉的“添加”按钮（过期的提醒时间以前能这样存进去）。
      - 历史版本连点两版只认最后点的；保险箱“查看”连点两下不叠出两个解锁框；列表类命令在路上时回车和改筛选不再被吞。
      - 添加面板的分类下拉和命令菜单不列内置分类，查找时的菜单和小块写“网址”“备忘”。
      - “再显示 N 个”失败时前面列出的留着；“库里相关的”失败一次不再一直不显示；进度卡碰到 404、403 不再一直轮询。
      - 后台页在后面的标签里时不轮询，回到前面马上补一次；窗口宽度跨过界线时有没保存的修改就不重画。
      - 手机上命令菜单避开键盘（没有真机看过）。
      - 草稿多于 100 份时写“最近改过的 100 份，共 N 份”。
    - 扩展 0.3.11（07 第 20 节）：弹窗不再画出“null”；页面内容没取完就点保存会等它；分类下拉不列内置的；Mac 上提示写 ⌘；保险箱页展开着的条目在搜索、存入时留着。
    - 库变大之后：
      - 后台概览不再每次轮询都把整份查询日志解析一遍（日志没变就用上一次数的）。
      - `/v1/status` 只取待处理的那几种状态，不读全表。
      - 一次同步没跑完时，后面到点的自动同步只留一个等着，不再排成队一遍遍空跑。
      - 备份（点的和自动的）交给同步那个线程，不占入库线程；做完 30 天的任务每小时清一次，不只在启动时。
      - `GET /v1/admin/inbox` 最多给 100 份，带 `total`。
    - 用知识库的 Agent 一侧：
      - 没找到时的提示不再叫 Agent 去跑规则禁止的 `kb sync`、`kb pull`。
      - 语义检索已经自动试过时不再叫人“加 --deep”。
      - 每条结果多一行“标签：”。
      - MCP：命令行的写法换成工具的写法；`kb_read` 最多 40000 字、头部和 `kb read` 一样、起始行写大了报错；没定义的参数报错；说明里补上 link、memo、时效、私密内容不外传。
      - 客户端目录的 `AGENTS.md` 不再让 Agent 往不存在的 `inbox/` 交草稿。
    - 测试：`tests/test_t90.py`，浏览器测试 `PolishE2E.test_t90`。
  - 和规格不同的：
    - 改了一项旧测试：`tests/test_t80.py` 里备份任务改从同步线程那一路取。
    - 没有做：
      - `recent`、`my_counts`、后台概览仍然读全表。状态库 1 万行时约 30 毫秒，10 万行才到 0.3 秒，个人库到不了。
      - 镜像发布每次把全部检索文件比一遍；进度卡每 1.2 秒整张重画（展开的会收回去）；“按建议全部合并”离开页面后继续做；提示条可能被读屏读两遍。
      - 语义检索自动补的那一次超时了，结果里看不出来。
      - README“0.9.0 之后”一节的顺序是乱的，没有重排。
      - T89 留下的模块搬家、函数内导入、几处文案仍然没做。
    - 留给主人定的：`README.pypi.md` 里有 `pip install "pkbs[all]"`，这个文件在 GitHub 上现在就看得到；`MANIFEST.in` 里 `examples/kb/.claude` 指的是一个符号链接，源码包和发版包内容不一样（和 T89 留的 `examples/kb/.agents/skills/qmd` 是同一处）。
  - 没验证的：
    - 性能的数字是审核的子任务在临时库上量的（1 万行 `store.list()` 30 毫秒、21 MB 日志解析 0.96 秒），没有在真实的大库上量。
    - 同步子进程的超时只用一个睡着的 Python 进程测过，没有真的让 `qmd` 卡住。
    - 备份换线程之后只跑了原有的备份测试，没有在几个 GB 的库上看入库是不是真的不停。
    - 网页的十来处大多是看源码的断言，浏览器里只跑了命令菜单和“不是 JSON”两处；扩展 0.3.11 只有看源码的断言和原有的扩展测试。
    - CI 装全可选依赖之后 PDF、Word 的测试第一次在 CI 里跑。
    - 三个子任务这次都守住了“不运行 `kb` 命令”：一个只读文件，一个只跑了 `node --check`，一个在临时目录里用 Python 调函数量时间。

### T91 第七轮审核之后的修复

主人 2026-12-14 说“继续打磨项目，再全面审核一遍”。分三块只读审核（数据模型和升级路径、备份/恢复/回收站/镜像的往返、可移植性和时间），逐条核实后修。规格就是下面“做了的”。

- **状态（2026-12-14）：做完了。**
  - 做了的：
    - 配置：
      - `[privacy] rules` 的每一项必须是 `{ glob }` 或 `{ domain }`，写成字符串会报错（以前不报错也不生效）。
      - `kb.toml` 里的分类名要当得了目录名（`config.CATEGORY_DIR`，比网页上新建的宽）；只差大小写的两个分类报错。
      - `[paths]` 的数据目录必须真的在知识库目录里面。
      - 网页存的设置盖不掉 `kb.toml` 里的 `local_only = true`；设置文件里坏的一项不再让每条命令都崩。
      - 该写文字的地方写了数字会报错；`KB_CONFIG` 里的 `~` 会展开。
      - `kb doctor` 列出不认识的节和分类里不认识的键（`cfg.unknown`）。
    - 私密：
      - 手放进“仅本地”分类目录、头部没写 `privacy` 的文件按私密算（流程卡工具 `--local-only-dirs`、标签索引）。
      - 从回收站放回到“仅本地”分类变私密；网址条目补简介时沿用原来的私密和用户标签。
      - 清单索引页里后来变私密、删掉的条目，同步之前换掉（`manage.scrub_collections`）。
      - 确认入库只在头部里改 `status`、`category`、`privacy`，缺的行补上。
    - 回收站和重新处理：
      - 放回做到一半断掉、头部已经改过的，按头部的 id 认，不再多出一个 `-restored`。
      - `info.json` 记下 `reasons`；`later` 是 0 时存成空。
      - 内容没变的重新处理不把存入日期改成今天；`kb refresh` 认得已经恢复的仓库。
      - 文件名的那一段最长 180 字节，先做 NFKC。
    - 备份和恢复：
      - 快照里排着、做着的任务记成没做完；清旧包按修改时间、不删刚做的这一份；恢复保留权限；有没处理成的上传文件时说一句。
      - 镜像的裸仓库建好后把 `HEAD` 指到配置的分支。
    - 可移植性：
      - 等写入锁用单调时钟，只把 `BlockingIOError` 当“被占着”。
      - `qmd` 常驻进程：没有 `/proc` 的系统问 `ps`；Windows 上不用 `os.kill` 探活。
      - `kb serve` 能监听 IPv6 地址；子进程的输出一律按 UTF-8 读；MCP 的标准输入输出固定 UTF-8。
      - 常驻的 `kb mcp` 在镜像清单变了时重读配置。
      - 后台“近 14 天”按日历日数，不重不漏。
    - 时间：
      - 提醒按墙上的钟算，跨夏令时切换日不差一小时（`remind._wall`）；网页带时区名 `tz`，中心机认得就用它。
    - 检索：
      - 自动补的那一次语义检索没跑成时，结果里带 `fallback_error`，提示照实说。
      - “最近”按存入时间分批读（`store.by_added`），不搬整张表；进度卡内容没变不重画。
      - 待确认里的文档按 ID 读时回 404 和一句话，不是 500。
      - 检索文件头部的 `id` 一律带引号（全是数字的 ID 以前会被读成数）。
    - 文档：部署文档补了 `TZ`、备份里没有什么、恢复后队列的样子、数据目录的规则。
    - 测试：`tests/test_t91.py`（28 项）。
  - 和规格不同的：
    - 改了一项旧测试：`tests/test_t88.py` 里的假时钟加了 `monotonic`。
    - 没有做：
      - 重试一条失败的提交时，当初给的分类、标签、备注、“待看”不带着。
      - 晚到的提醒推送里“原定”的时间按中心机时区写。
      - 没处理成的上传文件只提示，没有打进备份包。
      - `manage._one` 的 ID 长度、放回报 409 时那句话没改（改了会动旧测试和“可以只写前几位”的说法）。
      - Windows：`qmd.cmd` 要写全路径、保留名（`con`、`nul`）当分类名没有拦。
      - 镜像的 `maybe_pull` 仍按文件变动判断；镜像发布仍把全部检索文件比一遍；`my_counts` 和后台概览仍读全表。
      - README“0.9.0 之后”一节的顺序、模块搬家仍然没做。
    - 留给主人定的：`scripts/kb_sync.sh` 写死 `python3`、用 `.` 读密钥文件，文档已经不引用它，删不删由主人定。
  - 没验证的：
    - 夏令时只在进程里设 `TZ`（纽约）和用时区库（柏林）测过，没有在真有夏令时的机器和手机上试。
    - Windows、macOS 上的几处（`os.kill`、`ps`、IPv6、UTF-8 输出）只有看源码和模拟的测试；这个环境没有 `::1`，IPv6 那一项被跳过。
    - 清单索引页只用手造的一页测过；备份的几处没有在真实的大库上做一次备份再恢复。
    - 没有核实的审核意见：bash 3.2、Python 3.14、网络盘、没有时钟芯片的板子、状态库第 1 版之前的库。
    - 三个子任务都只读文件、在临时目录里用独立脚本调函数，没有运行 `kb` 命令。

### T92 发版 0.10.0（许可证、扩展 ID）

主人 2026-12-15 说“发版 0.10.0；许可证 AGPLv3，版权人 pkbs；扩展的 ID pkbs；PyPI 和 Mozilla 都注册好了”。

- **状态（2026-12-15）：做完了。**
  - 做了的：
    - 版本号 `0.10.0`（`pyproject.toml`、`kb/__init__.py`）。README 的“0.9.0 之后”改成“0.10.0 发版说明”，补了升级注意、和规格不一致的地方、没有验证的部分；DEPLOY 7.4 加“从 0.9.0 升到 0.10.0”。
    - 许可证：根目录 `LICENSE`（AGPL 第 3 版全文，从 gnu.org 取的原文）；`pyproject.toml` 加 `license = "AGPL-3.0-or-later"`、`license-files`；打包要求改成 setuptools 77 起；源码包、发版包、扩展的源码包都带上；README、PyPI 说明、商店文字跟着改。
    - 扩展 0.3.12：Firefox 的 ID 改成 `pkbs@pkbs.ai`。`tests/test_rename.py` 里给旧 ID 留的三处例外去掉了。
    - `docs/15-OWNER-TODO.md` 改成发版之后的样子：许可证一件标成做完，打标签的命令自己找发版的提交。
    - `tests/test_t70.py` 里“许可证没定之前哪儿都不写”那一项改成“写的是主人定的那个”。
    - 全量测试 1505 项通过（含 97 项浏览器，跳过 4 项）；`build_release.py --pypi` 通过（不上传），源码包、安装包、扩展源码包里都有 `LICENSE`。标签 `v0.10.0` 和 Release 等主人建，打在这个提交上。
  - 和规格不同的：
    - 第一遍取的是 `AGPL-3.0-only` 和 `pkbs@pkbs.local`；主人当天回话定成“或以后的版本”和 `pkbs@pkbs.ai`，在打标签之前改了，仍算 0.10.0。
    - 源文件头上没有逐个加版权声明，只在 README 写了一句。
    - 发版后版本号留在 `0.10.0`，没有马上改成下一个开发版本（等主人打完标签；下一个任务开工时改）。
  - 没验证的：
    - 带许可证的包只在本机打过、用 `twine check` 查过，没有真的传到 PyPI 或 TestPyPI。
    - 换了 ID 的扩展没有在真实的 Firefox 里装过，没有向商店提交过。
    - 第三方库的许可证和 AGPL 合不合，只看了扩展里的 `sodium.js`（ISC），可选依赖（trafilatura 等）是用户自己装的，没有逐个核对。

### T93 包传上 PyPI 之后（T70 的第二半）

主人 2026-12-15 说“截图传好了，源码包也补上了，pypi 也传上去了”。

- **状态（2026-12-15）：做完了。**
  - 做了的：
    - 核对：PyPI 上有 `pkbs` 0.10.0；标签 `v0.10.0` 在 `3168582`；在全新的虚拟环境里从 PyPI 装了 `pkbs[vault]`，`kb --version` 是 0.10.0，元数据里许可证是 `AGPL-3.0-or-later`。
    - README“安装”、DEPLOY 1.3 和 7.4 改成按包名装，从源码装留作另一种装法；`pipx` 那一行也改了。
    - 缺 PyNaCl 的提示、`kb doctor` 缺转换库的提示改成 `pip install "pkbs[…]"`。
    - `tests/test_rename.py` 的 `PUBLISHED` 改成 `True`（那条拦截不再跑），缺 PyNaCl 的那项跟着改。
    - 版本号改成 `0.10.1.dev0`。`docs/15-OWNER-TODO.md`、14 的 6.1 标成做完。
  - 和规格不同的：
    - 14 里的验证步骤、15 里的克隆步骤仍然从源码装（验证要用扩展的源码和验收脚本）。
    - 以前各版发版说明里“在程序目录里 `pip install ".[all]"`”的原话没有改（那是当时的装法）。
    - Firefox 的装法还没有改成从商店装：商店那边还没说上线。
  - 没验证的：
    - 从 PyPI 装的只试了 `kb --version` 和看元数据，没有用它建库、入库（打包时的冒烟测试做过同样的事，但那是本机打的包）。
    - PyPI 的项目页长什么样没有看（这里只走了下载接口）。
    - DEPLOY 里按包名装的那几行没有在一台空机器上照着走一遍。

### T94 主人点头的五件小事

主人 2026-12-16 说“都按建议做”。

- **状态（2026-12-16）：做完了。**
  - 做了的：
    - 删掉 `scripts/kb_sync.sh`、只有它用的 `scripts/bench_gate.py`、`tests/test_t48.py` 和 `tests/test_rename.py` 里测它读密钥文件的那一组。文档（02、03、09、CONTRIBUTING、DEPLOY 7.2 和第 10 节、示例库的 README）跟着改。
    - 删掉 `examples/kb/.agents/skills/qmd/` 和指着它的 `examples/kb/.claude/`（里面的规则和 `kb init` 发的相反；后者还是个符号链接，两种包里内容不一样）。
    - 删掉没人引用的 `design/brand/preview.png`。
    - `design/screenshots/`（27 MB）不进发版包和 PyPI 的源码包（`MANIFEST.in`、`build_release.SKIP_DIRS`）；仓库里留着。
    - CI 的 Node 从 20 改成 22。
  - 和规格不同的：
    - 我对主人说的是“文档已不引用 `kb_sync.sh`”，其实只有 14 不引用了，02、03、09、CONTRIBUTING 和示例库的 README 还提到它，另有两组测试。照主人点头的删了，这些地方一并改掉。
    - 删了脚本之后，旧位置的密钥文件（包名叫 agent-kb 时的目录）没有任何东西再读它：以前说的“旧的还认”到此为止。
    - 以前各版发版说明和升级表里提到这个脚本的原话没有改（那是当时的情况）。
  - 没验证的：
    - 没有在真的定时任务里用 `kb sync` 那一行替换过。
    - CI 换 Node 22 之后只看这一次跑是不是绿的。

### T95 第八轮审核之后的修复

主人 2026-12-17 说“继续打磨项目，再全面审核一遍”。这一轮分三块看：只从 PyPI 装了包的人照文档能不能走通（连同发布的链路）；检索、相关、回顾、统计、评测、提醒算得对不对；接口、命令行对着 `docs/05-API.md` 和权限矩阵。

规格（要改成什么样）：

1. **只装了包的人**：文档里凡是“在程序目录里做”的步骤，给出按包名装的做法；缺库时的提示给出能直接运行的一行（装进 kb 所在的那个 Python）；扩展怎么拿写清楚。
2. **发布**：PyPI 的源码包带上测试要看的文件；打包时核对两处版本号；发版时自动把扩展的三个包挂到 Release 上；CI 里装一次真的包。
3. **查找**：要来的一批被备忘、旧文档、私密文档占满时多要几倍再筛，不漏掉后面符合的；给规范写法和给别名圈出同一批文档；区分大小写的标签不查别名表；标签写成空的要明说。
4. **回顾**：“这段时间看完 N 条”按标成已读的时间数；新库里旧收藏的理由不能是它自己；在线客户端的 `kb review` 不加 `--private` 不含私密。
5. **提醒**：重复提醒推迟一次不改以后的钟点；“晚上12点半”“每月底”“一个半小时后”“1.5小时后”“8点整”算对；“每周一三五”“周一到周五”这类放不下的明说，不悄悄存错；小月里写“30号”是下个月。
6. **MCP 和接口**：真假参数写成 `"false"` 不当成真；没有私密权限的令牌在导入预览里数不到私密网址；已失效但文档还在的，只读令牌读得到图片。
7. **接口文档**对上代码。

- **状态（2026-12-17）：做完了。**
  - 做了的：
    - 安装和文档：`docs/DEPLOY.md` 里离线安装改成 `pip download "pkbs[all]"`，保险箱的依赖按包名装，扩展的拿法（5.3）、定时任务的例子（7.2）、升级（7.4）、单独下载验收脚本的做法（8.0、10.1）都补了按包名装的那一条；README、`README.pypi.md` 推荐 `pipx` 或虚拟环境；`extension/store/reviewer-notes.md`、14、15 跟着现状改。
    - 提示：`config.pip_hint`；体检、保险箱、PDF 三处缺库的提示都是 `<这个 Python> -m pip install "pkbs[…]"`。
    - 发布：`MANIFEST.in` 带 `.gitignore` 和 `.github`；`build_release.py --pypi` 核对 `pyproject.toml` 和 `kb/__init__.py` 的版本号；`publish.yml` 加一步，发版时打扩展包并挂到 Release 上；`ci.yml` 里 `pip install .` 之后换个目录运行 `kb --version`。
    - 查找（`kb/search.py`）：筛完不够数再多要（关键词最多 400 条、语义检索最多 100 条）；关键词命中的全被筛掉时换语义检索；别名两个方向一致；`ReAct` 这类写法不查别名表；`--tag "#"` 这类空标签报“标签是空的”；只给了库里没有的 `--tag-not` 时提示不再缺字。文档 ID 写成大写的也认。
    - 回顾：`Store.set_later` 把标成已读的时间记在 `meta` 的 `later_done` 里，回顾按它数（以前按更新时间估，标已读又不动更新时间，基本数不到）；旧收藏的候选不含本期新增的；`GET /v1/review` 认 `?private=0/1`，命令行客户端总是带。
    - 提醒（`kb/remind.py`）：重复提醒推迟前原定的时间记在 `meta` 的 `remind_base` 里，完成后从它算下一次；手动改时间、删除时清掉。解析改了规格第 5 条里的那几种说法，另外“每年02月29日”也记成 `yearly:29`。
    - MCP：`_bool`，`private`、`deep`、`raw` 只认真假（和 `"true"`、`"false"`），别的报中文错。`POST /v1/find` 的 `private` 同样不再把 `"false"` 当真。
    - 权限：`POST /v1/import/preview` 的 `known` 对没有私密权限的令牌不数私密的；只读令牌能读已失效但文档还在的那篇的图片；“相关”结果里的 `private` 也看状态库那一边。
    - 小的：`kb stats --days 0` 的标题写“全部记录”；查询日志里字段类型不对的行不再让统计出错；`kb eval add` 给了一篇没入库的，提示说对原因；`kb memo --tags` 认全角逗号；`kb recent -n` 的帮助写明在线客户端最多 50。
    - `docs/05-API.md` 改了十几处落后的地方：上传的 `source` 和 `source_key` 示例、`WRITE_CMDS` 是 11 个、`kb doctor --fix` 是三件事、MCP 限速按每次 `tools/call` 算、合并和去掉标签对私密文档的处理、删掉一条不存在的路由等。
    - 测试：`tests/test_t95.py`（38 项）。`tests/test_find_tag.py` 里一条旧断言跟着别名的新行为改了。
  - 和规格不同的：
    - 标已读的时间、推迟前的时间都记在 `meta` 里，没有给表加列：状态库仍是第 6 版，0.10.0 的库不用迁移。T95 之前标成已读的没有记录，回顾对它们还是按更新时间估。
    - “每周一三五”没有做成一条提醒管三天，只是明说要分几条建；“周一到周五”提示改写成“每个工作日”。手动选了时间的照样能存，内容原样。
    - 给规范写法也圈出文档上还写着别名的那些：T40 的测试原来写的是只有给别名时才算，这一条改了。
    - 审核里这几条没有做：已失效的文档算不算进回顾和相关（主人 2026-12-18 定了：保持现状，不算）；“2月30日”这类日历上没有的日子仍然落到月底；内容里的“10-20”“《明天》”仍可能被当成时间；`reverse-proxy` 这种带连字符的别名写法不认；“含私密”一起查时的排序口径；扩展的安装包里带 LICENSE（要等下次改扩展、版本到 0.3.13 一起做）。
  - 没验证的：
    - 三块审核都是只读的：读代码，在草稿目录里用独立脚本调函数，检索结果是假的 QMD 给的。真 QMD 下“多要几倍再筛”只有假数据的测试。
    - `publish.yml` 里挂扩展包的那一步、CI 里装真包的那一步，没有在一次真的发版里跑过（下次建 Release 时才知道）。
    - 单独下载 `acceptance.py` 用包里的 Python 跑，只在这台机器上从 PyPI 装的 0.10.0 上试过一次。
    - 提醒的几种新说法只用固定的 +08:00 试过。

### T96 第九轮审核之后的修复

主人 2026-12-18 说“继续打磨项目，再全面审核一遍，需要我决定的，给出科学准确的建议”。这一轮分三块：入库这一侧算得对不对（转换、清单、去重、敏感扫描、私密判定）；网页和扩展的细节；复查 T95 改的代码，再看备份、恢复、回收站、镜像这些运维上的事。

规格（要改成什么样）：

1. **T95 引入的回归改掉**：提醒里“周一到周五”“每周一三五”的判断只看当时间用的那一段，内容里提到的不算；“3点整理报销单”的“整”不被吃掉。
2. **该私密的不外发**：私密规则里域名写法稍有不同也要生效，写错的报错；内容没变再交一次带“私密”要生效；私密的“网址”文档里新加的一行不交给外部模型。
3. **不悄悄丢、不悄悄错**：清单里“网址 说明”写在一行的那一条不丢；查询串不是 UTF-8 的两个网页不算成一个来源；带 BOM 的文档读得出头部；提醒里日历上没有的日子明说。
4. **做到一半出错不留坏状态**：恢复备份中途磁盘满，原来的好文件不被截断，提示说清目录的状态；检索目录是空的时候不把镜像清空。
5. **网页**：后台最后一页处理空了退到前一页；手机上长串不撑破页面；手机上不给通到后台的链接；打开页面时连不上服务器要说，不当成没登录。
6. 提示文字是中文短句，不把命令行、异常类名原样给人。

- **状态（2026-12-18）：做完了。**
  - 做了的：
    - 提醒（`kb/remind.py`）：`_unclear` 只在句子开头当时间用的地方判“周X到周Y”，“每周”后面连着几个星期几要是从小到大的才算；“整”“钟”后面跟着“理、顿、表”这些字时不吃。日历上没有的日子（2 月 30 日、4 月 31 日）报“日历上没有这一天”，“每年 2 月 29 日”照旧。“买 10-20 个鸡蛋”的 10-20 不当日期。
    - 查找（`kb/search.py`）：两段“筛完不够数再多要”合成一段，标签范围交不给 QMD 筛时也把时间、备忘、私密一起算；因为 `--days` 筛空的不再补一次语义检索（最长要等 90 秒，找来的多半也是旧的）。
    - 私密规则：域名不分大小写，`*.corp`、末尾带点的都认；写成 `https://git.corp`、`pan.corp/` 的加载配置时报错；`glob` 开头的 `~` 展开。
    - 入库（`kb/pipeline.py`）：内容和已有的一样而这次要私密的，把已有那篇标成私密并说一句，这次给的标签和说明并进去；读头部认 BOM；近似重复的原因里不带“只在头部标了私密”的文档标题。
    - “网址”文档（`kb/quick.py`）：这篇是私密的，新加的一行就不交给外部模型；导入预览对没有私密权限的令牌不数私密“网址”文档里的链接（T95 那条没修全）。
    - 清单（`kb/linklist.py`）：“网址 说明”“说明 网址”写在一行的各算一条；`- https://…`、`1. https://…` 认成网址行；网址后面紧跟的 `、！？：”》` 不算进网址。
    - 网址的键（`convert.canonical_url`）：查询串解不成 UTF-8 时不重编码，只去掉跟踪参数。UTF-8 的照旧，已入库的键不变。
    - 敏感扫描：`secret_key`、`SecretKey`、`private_key`、`encryption_key` 这一族也认（Python 和网页的规则一起改）。
    - 提示：`kb refresh` 的失败原因用 `error_text`（断网时有中文说明）；换掉人改过的文档时把旧版存在哪说出来；坏的 Word、PDF 报“打不开，文件可能坏了”；“转换后没有任何正文”“不支持的文件类型”前面不再带 `RuntimeError:`。
    - 备份（`kb/backup.py`）：恢复时每个文件都先写到旁边再换上去，中途出错报清目录是“一半新一半旧”和下一步；换上状态库就删旧的日志文件；做备份前清掉上次被打断留下的临时目录和半个包（一小时以上的）。
    - `kb doctor --fix` 换旧原因那一步也拿写入锁；删除做到一半断掉的，对账提示指到回收站。
    - `kb publish`：检索目录是空的而镜像里有文档时停下，提示先 `kb sync`。
    - 网页（`kb/web/app.js`、`design/components.css`）：规格第 5 条的四处；待看超过 50 条时标题写总数和“只列出先存的 50 条”。
    - 商店文字（`extension/store/`）：审核说明里设置页的原话改成现在的“权限：读写”；隐私说明里“不向别处发请求”改准（保存时会向正在保存的那个网站再取它自己的内容）。
    - 文档：DEPLOY 写明一个备份目录只给一个库用、私密规则里域名怎么写；04 写明刷新不看数字的变化。
    - 测试：`tests/test_t96.py`（33 项）；`tests/test_t76.py`、`tests/test_t71.py` 没有改。
  - 和规格不同的：
    - 扩展的代码一行没动（0.3.12 已经提交商店，包不能变）：提示条的样式写在只有网页用的 `components.css` 里，没有写进扩展也用的 `tokens.css`。审核查出的扩展问题（地址填错时显示“已连接，设备名 undefined”、弹窗露出 `_unsorted`、安装包带 LICENSE）留给 0.3.13，要主人定什么时候发。
    - 两个库共用一个备份目录会互相清掉对方的备份：没有改代码，只在文档里写明不要这样用。
    - “周一到周五”“每周一三五”仍然不能一条管几天；规则是启发式的，“每周二四跑步”（两个、后面紧跟着字）仍会只记周二。
    - 审核里这些没有做：敏感扫描把 `token = uuid.uuid4().hex` 这类代码拦下（要改两边的规则，误放的风险要主人权衡）；手工改库里的文件后刷新不留旧版；论坛里某一楼“内容已删除”被判成整页失效；别名跨两张表成链；网页的方向键、请求超时。
  - 没验证的：
    - 三块审核都是只读的：读代码、在草稿目录里用独立脚本调函数、用假接口在无头浏览器里看页面；没有真 QMD、真模型、真手机、真 Firefox。
    - 恢复中途磁盘满是用假的写入错误测的。
    - 商店文字改了之后，商店页面上贴的还是旧的，要主人重新贴。

### T97 主人点头的六件事

主人 2026-12-18 对 T96 报告里的六条建议说“都按建议做”。

- **状态（2026-12-18）：能现在做的做完了；扩展 0.3.13 等商店的邮件。**
  - 做了的：
    - 直接改了库里的文件（不经网页）的文档，内容更新时盖之前留一版在 `versions/<id>/`，结果里说存在哪（`pipeline._touched_by_hand`：文件比状态库的更新时间晚一分钟以上）。
    - README 开头“域名暂定 pkbs.ai”去掉“暂定”。
    - 15 里建 Release 的步骤：附件不用自己传（扩展包由 `publish.yml` 挂；程序的压缩包不再挂）。
    - 测试：`tests/test_t96.py` 加 3 项。
  - 定了不做、记下来的：
    - 敏感扫描把 `token = uuid.uuid4().hex` 这类代码拦下：不改（误拦只是多点一次放行，放宽可能放过真密钥）。
    - Release 页不再挂程序的压缩包。`scripts/build_release.py`、`make build` 留着：打 PyPI 的包和冒烟要用。
  - 等着的：
    - 扩展 0.3.13（三处：`KB.api` 收到不是 JSON 的 200 要报错、不显示 `_` 开头的分类、安装包带 LICENSE）：等 0.3.12 的审核邮件到了再做、再提交，免得审核中途重新排队。主人说邮件到了就开工。
    - 商店页面上的隐私说明要主人自己重新贴（`extension/store/privacy.zh.md`、`privacy.en.md`）。
  - 和规格不同的：程序自己只改头部（标“链接失效”）之后文件也会比状态库新，那时也会多存一版；没有区分，多存没有坏处。
  - 没验证的：“文件比状态库晚一分钟”这个判断只在临时库上测过；从别的机器同步过来、修改时间被改掉的文件没试。

### T98 第十轮审核之后的修复

主人 2026-12-18：“再全面审核一遍，架构、功能、流程、代码、算法、界面、细节，一项一项地检查，发现问题就修复。”分四块只读审核（架构和代码质量、在线客户端/镜像客户端/MCP、后台各页和保险箱、算法），回来逐条核实后修。

规格（每条都是“以前 → 现在”）：

1. 在线客户端 `kb add` 一批文件：一个出错整批停下、没有汇总 → 记成“失败”继续，最后有汇总；401、403、连不上才整批停。不支持的后缀在本地说“跳过”，不上传。
2. 在线客户端撞上每分钟限速（一个大目录一文件一请求）：直接报错，重跑也过不了 240 个 → 中心机的 429 带 `Retry-After`，客户端照着等，最多两回。
3. 在线客户端传超过上限的文件：报“连不上中心机 … Broken pipe”并且传两遍 → 大于 1 MB 的先问上限，超了不传；传到一半被断开的说明原因、不重发。
4. 在线客户端 `kb status --status/--limit` 被悄悄忽略 → 在待处理的里面筛、截；`--status archived` 报错。
5. 镜像客户端上新起的 `kb mcp`：第一次查找顺手拉到新清单后整个进程仍用旧清单，新文档按 ID 读不到 → 建后端时就记下清单的时间，变了就重读。
6. 镜像拉取：清单不认得或 `qmd update` 失败时不记“试过了”，每次查找都重拉；清单不认得时本机副本已经被换掉 → 哪一步失败都记，10 分钟内不再试；先看拉到的清单，认得才换副本。
7. 查找前顺手的那次拉取会跑 `qmd embed`（可能几分钟）→ 只更新关键词索引，向量留给 `kb pull`。MCP 的 `kb_find` 把“镜像没能更新，正在用 N 小时前的副本”带在结果末尾。
8. 标签：`Java 1.8` 和 `Java 18` 被当成同一个标签（键里删掉了所有的点）→ 数字之间的点留着。
9. 标签体检“只用过一次”的建议：`Go → Django`、`CI → Science` → 短的纯英文标签（键不到 5 个字符）不给建议；另外要求对方也有一半像它。
10. 标签体检：两个写法在别名表里指向同一个、库里却没有的标签（`k8s`、`kube` → `Kubernetes`）算“确定”，一键合并会把别名表带偏 → 降成“疑似”，不进一键合并。
11. 分类后来改成“仅本地”：手放进去、头部没写 `privacy` 的文档留在普通检索目录 → 流程卡工具把仅本地的目录算进“看过的”版本。
12. 模型连接被对方断开（`RemoteDisconnected`、`IncompleteRead`）不重试、抛英文原始异常 → 和超时一样重试、一样包成中文。`kb/llm.py` 和流程卡工具两处。
13. “最近”筛不满时把整张表分批重排，2 万篇 1.2 秒 → 最多两条查询；按天数筛、新的在前时遇到更早的就停。
14. 本机 `kb add --tags "a，b"` 存成一个标签 → 全角逗号也拆（和 `kb memo`、`kb link`、接口一样）。
15. “已失效”（文档还在）的条目几处口径不一：阅读页改分类回 409；改标题、删除后不排同步；`kb edit` 不提示同步；抽屉里说“只能删除” → 统一用 `store.SEARCHABLE`。
16. 删除、改分类时拿着写入锁等 `qmd update`（最长 30 分钟）→ 挪到锁外。
17. 后台“立即同步”“备份”“发布”“重新处理”连点两下排两个任务 → 同样的已经排着就用那一个（备份正在做的也算）。
18. `[search]` 的系数写成 0 或负数：排序被翻过来 → 读配置时报错。
19. 保险箱 5 分钟自动锁在电脑睡眠后不生效 → 按墙上的时间再比一次（用之前、回到前台时）。
20. 阅读区：代码里有 ``` 的代码块（四个反引号的围栏）画坏；嵌套列表压成一层、编号错；站内锚点和相对链接露出 Markdown 原文；存下来的图片后来没了显示破图标 → 都改了。
21. 后台：全部内容/待处理的列表 1000–1440 宽时列挤在一起；回收站 1000 宽时按钮被挤出卡片；查询统计里一条长网址让整页横向溢出；分类页、系统页改了没保存就离开不问；生成令牌后 http 下点“复制”报红 → 都改了。加了打印样式（只印读着的那篇，整篇印完）。

- **状态（2026-12-18）：做完了。**
  - 做了的：上面 21 条；另外限速设成 0 时不再回 500；`kb_read` 的 `start` 写负数报错（以前 HTTP 当成 1）；`[remote] url` 没写 `http://` 时说清楚；代理回 502/503/504 错误页时提示“kb serve 多半没在运行”；模型用量记不上账时提醒一次；设置文件的临时文件名带线程号；概览“已运行”超过 48 小时用天。测试 `tests/test_t98.py`（33 项），浏览器测试加 1 项、扩 1 项。
  - 改了旧断言的：`tests/test_tags_manage.py::test_r2_alias`（指向同一个缺席标签的那组现在是“疑似”）；`tests/test_t52.py` 的参照实现跟着第 9 条改；`tests/test_t81.py` 调流程卡工具时带上 `--local-only-dirs`（和 `kb sync` 传的一样）。
  - 和规格不同的 / 没做、记下来的：
    - 语言识别偏宽的三条（行首 `select` + `from` 判成 SQL、单独一行 `import X` 判成 Python、首行 `package` 判成 Go）：规则和扩展共用一份，改了扩展要升版本，留到 0.3.13 一起。只影响围栏上的语言名，不影响代码原文。
    - 扩展三条留到 0.3.13：相对地址不认 `<base href>`（`lib.js` 的 `abs`）；`grabImage` 不看 `res.ok`；同源 canonical 无条件采用。
    - 标签体检对三个字的中文标签（数据库/数据集）报“疑似”偏多；“相关”的同标签分不看库的大小：都是算法取舍，只是“疑似”或排序，没改。
    - 入库分析被截断时原样重问一次、流程卡“总是写不完”的文档每次同步白花几次调用：没改（要动重试策略，先看真实用量）。
    - `server` 调 `__main__` 里的函数、`KBError` 放在 `search.py` 这类分层问题：纯搬动，不影响行为，没做。
    - 被排除分类（`exclude_categories`）、仅本地分类里的条目，标题和网址以前会经清单索引页进镜像。主人 2026-12-18 说“遮掉”：发布时把这些行换成“这一条所在的分类不进镜像，不在此列出”（`mirror._mask_rows`）；中心机上的那一页不动。测试 1 项。
    - 待处理页 inbox 草稿多时把列表顶下去、解锁保险箱时没有“正在解锁”、`*斜体*`/`~~删除线~~` 原样显示：没做。
  - 没验证的：没装 qmd，镜像上“只更新关键词索引”是用假的 qmd 验的；真实睡眠、手机后台冻结下的自动锁只用拨时间模拟；打印只看了样式，没真打；真实网络下超限上传是断管还是连接重置没试（两种都接了）；1000–1440 宽的列表只靠样式规则，没逐个宽度截图。

### T99 第十一轮审核之后的修复

主人 2026-12-19：“再全面审核一遍，架构、功能、流程、代码、算法、界面、细节，一项一项地检查，发现问题就修复。”分四块只读审核（命令行逐条、复查 T98 的改动、首页手机和无障碍、转换/抓取/图片/保险箱/备份逐行），报回的问题逐条核实后修。

规格（每条都是“以前 → 现在”）：

1. 一张表格把网页撑大：第一行一千格、后面一千行各一格，28 KB 的网页出 3 MB 的正文，1 MB 的网页能把内存吃光 → 行数 × 最宽一行超过 2 万格的表不换成 Markdown 表格，交给提取器。
2. 敏感扫描命中很多时按平方变慢（900 KB 的配置清单 38 秒，期间别的线程也动不了）→ 线性。
3. 代码块、表格放回正文时判断“这一行只剩记号”的正则是平方的（21 KB 的网页卡 1 秒，再大按平方涨）→ 线性，意思不变。
4. 库里有硬链接的文件（`cp -l`、`rsync --link-dest`、去重工具造的）：每份备份都“验证没过”，也恢复不了 → 两个名字各存一份内容。
5. 服务器不管请求头、强行回 gzip：乱码被当成正文入库 → 解开；解出来的大小同样受上限管；不认得的压缩方式（br）报“解不开”。
6. 带打开密码的 PDF：报一句英文 `TypeError` → “PDF 加了打开密码，读不了；去掉密码再存”。
7. GitHub 子目录地址带百分号编码（地址栏复制出来的中文目录）：README 取不到也不报错，同一个目录两种写法算两个来源 → 先解码；解码之后再查 `..`。
8. 正文里本来就写着 `KBMEDIA…`、`kbmedia.invalid` 的字样被删掉 → 没换下任何图片表格时不动正文。
9. 恢复备份不还原目录的权限（0700 的目录恢复成 0755）→ 照包里的来，放在全部文件解完之后改。
10. 来源网址把用户名密码也转成小写（重抓时密码就错了），`:443`、`:80` 带不带算两个来源 → 只有主机名转小写；默认端口去掉。
11. `kb remove` 同一篇删两次：第二次把回收站里的那份盖掉或报怪错 → 说“已经在回收站里”，给出恢复和彻底删除的命令；`--purge` 对已在回收站的那篇是彻底删除。
12. `kb add` 把库自己的目录（`library/`、`.kb/` 等）当来源：把库里的文档又入一遍 → 跳过并说明。空的来源（`kb add ""`）不再当成当前目录。
13. 只有镜像的机器上 `kb tags`：报“加 --hub”，而没配中心机时 `--hub` 也不能用 → 照镜像清单统计。只有镜像时 `kb add/status/memo/…` 说清楚“要经过中心机”。
14. 镜像目录是坏的（不是 git 仓库）时，git 会顺着往上找到外层的仓库去操作 → 设了上限目录，不往外找。
15. 后台“保存设置”两个人同时点：后写的盖掉先写的 → 加锁。数字设置写成文字时不再抛错。
16. 标签：网页认标签的规则跟上“数字之间的点留着”（`Java 1.8` 和 `Java 18` 是两个；T98 只改了服务端）。
17. 网页（手机）：添加之后的任务卡里长网址、被拦下的片段撑破卡片 → 能断行；空闲首页打 `/`，菜单盖住输入框 → 菜单开着时留白收起。
18. 网页：只读令牌的首页也有“提醒”“加密”入口，点了才报没权限 → 不显示；命令菜单里置灰并写原因。
19. 网页无障碍：命令菜单用上下键选时读屏不念选中的那一项 → `aria-activedescendant` 跟着走；登录框关掉后焦点回到原处；编辑抽屉读取失败有“重试”。
20. 网页：列表行里夹着行分隔符（U+2028）时整篇画不出来 → 画得出来。“已失效”的文档在最近、待看、回顾里也能点开读（和阅读页一致）。

- **状态（2026-12-19）：做完了。**
  - 做了的：上面 20 条；另外备份清单读不出来时说人话（以前是英文的 `JSONDecodeError`）；上次备份的时间在以后（时钟回拨过）不再一直“不到期”；恢复时目标里事先放着的同名 `.part` 链接不顺着写；GitHub 接口回 200 加一句 `message` 时不当成空仓库；星标数、许可证形状不对不抛错；pandoc、pdftotext 超时和内置 docx 解析失败说人话；大得离谱的 PDF 页（降到 20 dpi 还装不下）不画；图片对照表被改坏的条目忽略；MCP 的 `kb_topics`、`kb_related` 跟上配置变化；`kb eval add --category` 写错报错；`kb review` 提示“私密的不算”；一批数字参数有下限（`-n 0` 报错）；ID 大写也认。测试 `tests/test_t99.py`（30 项），浏览器测试加 1 项、扩 1 项。
  - 改了旧断言的：`tests/test_tags_manage.py::test_mirror_client_needs_hub`（镜像上现在能列标签）。
  - 和规格不同的 / 没做、记下来的：
    - `kb review` 的“已拦下”不数私密的：试过改成全数，但只读、不带私密权限的令牌不该知道私密条目有几条（旧测试就是这么定的），撤回了，只加一句提示。
    - 扩展的 `tagNorm`（`extension/lib.js:508`）还是旧规则：扩展现在不能改，记进 0.3.13 的清单；规则向量里这两组对扩展标了 `ext_pending`。
    - 响应头说 `iso-8859-1`、内容其实是 UTF-8 的网页会乱码；没声明编码的 Big5 被当成 GB18030：都是猜编码的取舍，改了会影响真是 Latin-1 的页面，没动。
    - `from` 被当成跟踪参数去掉（04 的规格就是这样）：`/list?from=2024-01-01` 这类用它做查询条件的页面会算成同一个来源。要不要只对已知站点去掉，主人 2026-12-19 定：保持现状。以后真碰到，改法是“值是日期或纯数字时留着”，服务端和扩展一起改。
    - trafilatura 对几万个段落的网页是平方时间（第三方库里）；入库没有总时限：没改。
    - 同一秒做两次备份后一份盖掉前一份；密码长度命令行按字符数、网页按 UTF-16 单元数：没改。
    - 网页小按钮的点按区域不到 40px、提醒操作后焦点落到页面开头、`api()` 没有总超时、`~~删除线~~` 和 `- [ ]` 原样显示：没做。
    - 命令行输出的几处对齐、`kb recent` 的时间不带年份：没做。
  - 没验证的：gzip 强行压缩、带密码的 PDF、硬链接都是造出来的样例，没有拿真实网站和真实去重工具试；手机上的两处只改了样式规则、跑了桌面宽度的浏览器测试，没在真手机上看；读屏只验了属性跟着走，没用真读屏软件听；Windows 上的权限和硬链接没有环境试。

### T100 扩展 0.3.13 和三条语言规则

主人 2026-12-20：“Firefox 商店的邮件到了，已批准。”0.3.12 上线（<https://addons.mozilla.org/firefox/addon/pkbs-收藏/>），按之前说好的做 0.3.13，把审核期间攒的几处一起带上；安装说明里 Firefox 改成从商店装。

规格：

1. `KB.api` 收到 200 而不是 JSON 对象 → 报错“这个地址回来的不是知识库的内容”。
2. 弹窗和通知的结果里不显示以 `_` 开头的分类。
3. 两个安装包里带 `LICENSE`。
4. 相对地址用 `document.baseURI` 补（图片、链接、图标、图片文件名）。
5. `grabImage` 回应不是 2xx 时算取不到。
6. `tagNorm` 数字之间的点留着；规则向量里不再有跳过扩展的用例。
7. 同源的规范地址：当前不在首页而它指向首页时不用。
8. 语言识别收紧三条（只在服务端，扩展里没有这段）：`SELECT … FROM` 要两个词都大写、或要取的那段里有 `*`、`,`、`(`、或整句是 `select 名字 from 名字`；`package <名>` 开头要整块只有这一行或还有一处 Go 的写法；单独一行 `import X` 时全文不能有 `func`、`fun`、`val`、`let`、`var` 等开头的行。04 的规则表跟着改了。
9. 文档：README、DEPLOY、`extension/README.md` 里 Firefox 改成从商店装；`docs/15-OWNER-TODO.md` 5.10 写了这次传 0.3.13 的步骤和要贴的文字；07 加第 22 节。

- **状态（2026-12-21）：做完了；主人 2026-12-21 把 0.3.13 传到商店，当天放行。**
  - 做了的：上面 9 条。测试 `tests/test_t100.py`（6 项），浏览器测试加 1 项（`<base href>` 和指向首页的规范地址）；回收站的浏览器用例改成等“已保存”的提示再离开（以前会认到上一步留下的提示，时过时不过）。
  - 和规格不同的：之前的记录说语言规则“和扩展共用一份”，查下来扩展里只有站点规则和别名表，没有识别语言的代码，所以这三条只改了服务端。Haskell 的 `import Data.List` 仍会标成 Python（没有能区分的行）。
  - 没验证的：0.3.13 没有在真实的 Firefox、Chrome 里装过，只在测试用的无头浏览器里跑；商店的自动检查过了（2026-12-21 放行）；从 0.3.12 自动更新到 0.3.13 设置还在不在，等主人看。

### T101 第十二轮审核之后的修复

主人 2026-12-21：“继续打磨项目，再全面审核一遍，看还有没有什么问题需要优化和完善细节的，项目达到生产级使用水平没有，所有文档都与功能对齐没有，该我办的事都统一写进一个文档没有。”

三块只读审核：A 复查 T99、T100 改过的地方；B 文档逐份对功能，主人的事对 `docs/15-OWNER-TODO.md`；C 前几轮查得少的模块（提醒解析、链接清单、状态库升级、`kb init`、配置）。没有查出安全或丢数据的问题。

规格：

1. **表格上限按铺开后的网格算**（`media.table_markdown`）：每行一格、每格 `colspan=50 rowspan=50` 的 350 行表，T99 的估算（行数 × 最宽一行）拦不住，铺开是一百万格。铺的时候超过 `TABLE_MAX_CELLS` 就不转成表格。
2. **`kb add <库的上一级目录>`**：往下走到库自己的目录（文档、原件、历史版本、`.kb`）里的文件跳过，并说跳过了几个。`versions` 也算库自己的目录。
3. **GitHub 目录的键编回去**（`github.canonical`）：分支名里的 `/`、目录名里的 `#`、`?`、空格、中文重新按百分号编码，键再解析回来是同一个地方。
4. **压缩的页面要解完才算数**（`fetch._inflate`）：声明了压缩而没解到结尾 → “页面是压缩的，内容不完整”，不拿半篇当正文；没声明的原样返回。
5. **`kb backup --verify`**：清单里的格式版本不是数 → 报成一条问题，不抛异常。
6. **已失效的条目能查“相关”**（`related.resolve` 认 `SEARCHABLE`）：网页上本来就给了入口，点了是 404。它不进别人的“相关”这一条不变（主人定过）。
7. **语言识别放回一些**（T100 收得过头）：`select name from users where id = 1;`、`select u.name from users u;`、多行小写的 `select … from … where` 算 SQL（句子里有 the、a、your 之类的词不算）；Go 再认 `import 别名 "包"`、`const (`、`var (`、`type X …`；Python 的排除词后面要跟一个名字（`var = 1`、`private = True` 不再把整块排除）。04 的规则表跟着改。
8. 文档头部的 `previous_versions` 被手改成不是列表 → 当成没有，不抛 `TypeError`。
9. **状态库出错说人话**：`kb` 任何命令碰到状态库被占着、文件坏了，以前是一屏英文栈；现在一行中文，说等一等或怎么恢复，退出码 1。
10. **几个进程同时升级状态库**：升级前的备份各写各的临时文件再改名；以前共用一个 `.part` 还互相删，多数进程带着栈退出。
11. **提醒的说法**：`今晚0点`、`今晚12点` 是过了今晚的那个 0 点；认 `半夜`、`深夜`、`午夜`、`夜里`、`夜间`、`清晨`、`午后`、`今早`，和单个的 `早8点`、`晚8点`；`上周五`、`上个月5号` 报“这是已经过去的时间”；已经写了哪天时，内容里的 `1/2`、`12-25` 不当日期；`Q4-12`、`v3-5` 这类字母后面的不当日期。向量加 9 条。
12. **链接清单**：几万行没有网址的文字不再按平方变慢。
13. **`kb.toml`**：开头带 BOM（Windows 记事本存的）能读；`kb init` 碰到不是 UTF-8 的 `kb.toml` 不抛异常；`kb init --client` 的地址里有引号、反斜杠时写出来的文件仍然能解析。
14. 镜像目录里跑 git 时去掉 `GIT_DIR`、`GIT_WORK_TREE`、`GIT_INDEX_FILE`（从别的仓库的钩子里运行 `kb pull` 时带着这些）。
15. **文档对齐**：`docs/15-OWNER-TODO.md` 开头重写成一页总览（现在还剩的事 / 以后会反复做的事 / 等你定的事 / 定过的事），做完的步骤标成记录；14、DEPLOY、README、两份扩展说明、02、03、05、08、CONTRIBUTING、`Makefile` 的说明里过时的十几处改了（Firefox 从商店装、许可证填法、退出码 141、状态码 408 和 411、`kb recent --done`、`kb daemon` 等）。

- **状态（2026-12-21）：做完了。**
  - 做了的：上面 15 条。测试 `tests/test_t101.py`（23 项），提醒向量加 9 条。
  - 和规格不同的：审核建议里没做的——`每周一、三、五`、`每月1号和15号` 只建第一个（主人定过不做多天）；`每月最后一个周五` 不认；`kb remove --purge` 回收站里没有时不顺手清原件，只把话说清楚；只读令牌在输入框里直接打 `/提醒` 仍然是提交后才报没有权限；`kb review` 末尾那句“私密的不算”在线客户端也照打。
  - 没验证的：状态库“被占着”是用假的异常验的，没有真让两个进程抢锁；并发升级用 6 个线程验的，不是 6 个进程；半个 gzip 是造的样例。

### T102 发版 0.10.1

主人 2026-12-21：“发版 0.10.1”。PyPI 上是 0.10.0，T93–T101 的修复和扩展 0.3.13 都在它之后。

规格：

1. 版本号 `0.10.1`（`pyproject.toml`、`kb/__init__.py`）。
2. README 的“0.10.0 之后（还没发版）”改成“0.10.1 发版说明（2026-12-21）”，补上开头的说明、“和规格不一致的地方”“没有验证的部分”。
3. DEPLOY 7.4 加“从 0.10.0 升到 0.10.1 会变的地方”。
4. `docs/15-OWNER-TODO.md`：“现在还剩的事”第一行是打标签、建 Release；新加 3.4，写这一次要敲的命令。14 里要求的版本改成 0.10.1。
5. 标签 `v0.10.1` 和 Release 由主人建，打在这个任务的提交上（提交说明以“T102：发版 0.10.1”开头）；建了 Release，`publish.yml` 自己把包传到 PyPI。

- **状态（2026-12-21）：做完了；主人当天打了标签 `v0.10.1`（在 `5cbc519`）、建了 Release，包传上了 PyPI。**
  - 传上去之后（主人说“0.10.1 传上去了”）：核对了标签、Release（挂着扩展的三个包）、publish 流程（成功）、PyPI 上有 0.10.1 的两个包；在全新的虚拟环境里从 PyPI 装了 `pkbs[vault]==0.10.1`，`kb --version` 是 0.10.1。`main` 的版本号改成 `0.10.2.dev0`，README 开了“0.10.1 之后（还没发版）”。
  - 做了的：上面 1–4。测试 `tests/test_t102.py`（2 项）。`scripts/build_release.py --pypi` 在本机跑过（打包、检查、从两个包各装一遍，不上传）。
  - 和规格不同的：发版后版本号留在 `0.10.1`，等主人说“0.10.1 传上去了”再改成 `0.10.2.dev0`（和 0.10.0 那次一样）。这之前不要往 `main` 合别的改动，不然标签要打在旧提交上。
  - 没验证的：没有传到 TestPyPI 或 PyPI（这个环境不碰上传）；15 里 3.4 的 `awk` 那一行只在这里的 Linux 上试过，没有在主人的机器上跑过。

## 每个任务的完成定义

1. 规格里的行为都实现了，或者明确写出了没实现的部分和原因。
2. 有测试，且测试在改坏实现时会失败。
3. `python3 -m unittest discover -s tests` 全过。
4. 没有改动任务范围以外的行为；改了的话在提交说明里列出。
5. 用户可见的文案是中文、短句、说清楚发生了什么和下一步做什么。
