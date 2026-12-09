# 12 交接记录：新会话先读这一份

> 读者：接着在这个仓库里开发的 Agent。每个会话从零开始，不记得上一个会话；跨会话要记住的东西都写在这里。
> **规矩：每个任务做完、合进 `main` 之前，把这份文件的第 1 节和第 6 节更新一遍。** 仓库是公开的，这里不写密钥、令牌、邮箱和私密文档的内容。
> 最后更新：2026-12-09（T40 做完之后）。

## 1. 现在的状态

- 最近发的版是 **0.7.0**（2026-12-09，包名 `pkbs`；0.6.0 及以前的包名是旧的）。**标签 `v0.7.0` 和 Release 还没建，等主人建**：标签打在 `6d159f0`（提交说明是“发版 0.7.0”）上，不要打在它后面改版本号的那个提交上。`main` 上现在是 **0.8.0.dev0**。浏览器扩展在 0.7.0 里是 0.3.2，`main` 上是 0.3.3。状态库第 6 版。
- `main` 上 CI 是绿的。进行中的是 T41（13 里剩下的“轻微”几条，主人 2026-12-09 说都修掉）。
- T25（包名改成 pkbs）做完了：命令 `kb`、`kb.toml`、导入名 `kb`、`.kb/`、Firefox 扩展的 ID 都没改，以后也不要顺手改。
- T25–T40 都做完了（改名、三站真实页面核对、几千篇耗时和质量抽样工具、清文档标记、发版 0.7.0、扩展在 GitHub 文件页取整份文件、一条命令的验收脚本、用真实内容试用一轮、网页转换时不再丢图片和表格、泛泛的标签不再越滚越多、示例密码不再误拦并记得处理过的选择、react.dev 的在线示例认成代码块、只改标签备注星标不再重算向量、扩展在真实的 react.dev 上取全在线示例、按标签查找和 doctor 的误报、网页按标签查找）。
- **T32 的记录在 `docs/13-TRIAL.md`**：40 个真实网页的数字和 15 条问题。T32 修了 4 条（长文档流程卡失败后搜不到、VitePress 站代码块认不出、英文标题被翻译、标题旁的锚点链接），T33 修了图片和表格两条（逐页数字在 13 的 2.8），T34 修了标签滚雪球和 ReAct（对照数字在 13 问题 8），T35 修了示例密码误拦（13 问题 6），T36 修了 react.dev 的在线示例（13 问题 7），T37 修了改头部也重算向量（13 问题 9）。13 里剩下的是“轻微”那几条（11–15），排成了 T41。
- T34 之后标签更具体了，只用一次的多了约四成五，讲数据库的英文文章大多不再带“数据库”。这是有意的取舍（13 问题 8），主人如果更想要大类标签，再开一个任务，别把提示词改回“必须照抄”。
- 以后想再试用一轮：按 13 第 5 节重跑，网址在 `tests/trial/urls.md`，检索问题在 `tests/trial/queries.tsv`。抓下来的内容不进仓库。
- **验收脚本 `scripts/acceptance.py`（`make accept`）是现在验证真实环境的入口**。改了入库、检索、服务、备份、提醒这些主流程之后，除了测试，再跑一遍它：`DEEPSEEK_API_KEY=proxy-injected python3 scripts/acceptance.py --base-url https://api.deepseek.com/v1 --model deepseek-chat --key-env DEEPSEEK_API_KEY`。密钥存在 `pkbs` 环境上，由网络代理加到请求里，所以环境变量里放一个占位的值就行，不要问主人要密钥、也不要把真密钥写进任何文件。`qmd` 要现装：`npm install -g @tobilu/qmd`（新会话里没有；第一次建索引会下约 300 MB 的模型）。
- 主人发来验收报告时：按失败项修；跳过的不用管。
- 测试的数量和耗时只写在 `README.md` 的“测试”一节，别的文档指向那里；每个任务做完只改那一处（`tests/test_docs.py` 会拦“182 项”这类旧数字，但拦不住新写的）。
- 主人如果发来 `quality-sample.md` 里不相关的例子：调 `kb/related.py` 开头的常量（门槛、各信号的分数），改完用 `tests/test_related.py` 兜住，并在 04 的 10.6 里记下改了什么、为什么。
- 主人如果发来公众号、CSDN、掘金、知乎的页面文件：按 `tests/samples/code/README.md` 末尾的步骤做成样本（`reduce.py` → `oracle.js` → 登记），规则对不上就改 `SITE_RULES`，并把那一站从 `UNVERIFIED_SITES` 里去掉。

## 2. 仓库主人定过的事（一直有效，不要再问）

产品上的：

- pip 的包名定为 `pkbs`（2026-12-08 查过，PyPI 上没人占；`kb`、`pkb` 已被占）。发布到 PyPI 由主人用自己的账号做，没发布之前名字不算占住。
- 包没有发布到 PyPI：提示和文档里不写 `pip install "pkbs[…]"`，写 `pip install pynacl` 这样的库名，或“在程序目录里 `pip install ".[vault]"`”。
- 0.6.0（包名 `agent-kb`）没有人装过，还在开发阶段：不用为它做兼容和迁移。
- 多机两种方式都要：在线客户端和 Git 镜像。
- 文档默认可以发给外部模型接口；不能外发的私密内容按分类设“仅本地模型处理”。
- 敏感信息命中时拦下来让用户处理，用户可以选不发或打码。
- 保险箱只有一条规则：明文只在用户的浏览器里出现，服务器、数据库、大模型、向量索引都只见到密文。主密码只在浏览器扩展和命令行里输入（网页解锁要显式打开 `[vault] web_unlock = true`）。
- 名字是 pkbs，包名也是 `pkbs`（T25）。命令 `kb`、配置 `kb.toml`、导入名 `kb`、数据目录 `.kb/` 不改；文档里的默认目录是 `~/pkbs`、`~/.config/pkbs/`，旧的 `~/.config/agent-kb/env` 还认，新的优先。
- 许可证先不加，等主人说。

做事方式上的：

- 一次做一个任务，任务写在 `docs/10-WORKPACKAGES.md`；主人说“按 T<n> 开工”才开始。可以一次交代几个，按顺序做完再统一报告。
- 做完在任务的条目后面写状态块：**做了的 / 和规格不同的 / 没验证的**。最后的报告用中文，同样三段，并说出下一个任务是什么。
- 规格互相冲突时的优先级：04 处理逻辑 > 05 接口 > 03 数据 > `design/SPEC.md` > 10 任务。规格没写清的，按合理的做法实现并写进“和规格不同的”。
- 0.6 起的新功能都不调用模型，没配模型的库也要能用。私密文档要在计数之前过滤掉。
- 在 `claude/<主题>` 分支上改；本地测试过、推上去等 **GitHub 上的 CI 变绿**，再快进合并到 `main`。主人已经同意按这个方式直接合。不开 PR，除非主人要。
- 标签和 Release 由主人自己建（见第 4 节），现在不急，等一个版本开发完再建。

## 3. 每个任务的固定流程

1. 读任务和它引用的规格；读 `docs/11-AI-DEV-GUIDE.md`。
2. 写实现和测试。
3. `make sync`（动了 `design/*.css`、`kb/web/sodium.js`、`vault.js`、代码块规则时）。
4. `make e2e`（全部测试连浏览器，约 9 分钟）。只改了文档或后端小处时可以先跑相关的那几个文件，但合并前要全量跑一次。
5. 更新文档、状态块和这份文件。
6. `make build`（打包并冒烟，可能超过 5 分钟）。
7. 推分支 → 等 CI 绿（`gh run list --repo mumusds/pkbs`、`gh run watch <id> --exit-status`）→ 合进 `main` → 再确认 `main` 的 CI。
8. 把 `dist/` 里的发版包和 `tests/e2e/_out/` 里相关的截图发给主人，再写报告。

## 4. 这个环境的脾气

- 云端环境选 **`pkbs`**（绑定本仓库；启动时自动 `pip install -e ".[dev]"`；网络不受限）。Node 的 Playwright 和 Chromium 是预装的，不要再装。
- 新会话里没有 `qmd`：`kb sync`、真实的 `kb find` 跑不了，要真实 `qmd` 的那一项测试自动跳过。要用就现装（`npm install -g @tobilu/qmd`，装得上）；装了之后那一项测试会真的跑，CI 上没有 `qmd`，两边的跳过数会差一项。**装着 `qmd` 时，没有 `.qmd` 目录的知识库会落到全局索引上**：测试里由 `tests/support.py` 开头的隔离挡住（指到临时文件），新写的测试只要导入了 `tests.support` 就受保护；自己起子进程调 `qmd` 的要自己带上 `INDEX_PATH`。
- **git 代理只让推分支**：标签和 Release 推不上去（403），让主人自己建，不要绕。
- 这个环境访问 GitHub 只限本仓库（别的仓库的网页和接口都是 403）；Stack Overflow 直接取是验证页，无头浏览器能打开；公众号、CSDN、掘金、知乎取不到，不要绕。
- 网络虽然放开了，**测试仍然不能碰真实网络**；要抓真实网站核对什么（比如七个站点的代码块规则），先告诉主人要抓哪些。
- 长时间的命令：不要写 `sleep N; 命令`（会被拦）。把输出重定向到日志、末尾 `echo DONE`，再用 `until grep -q DONE 日志; do sleep 10; done` 等；超时给足 10 分钟。
- 容器闲置会被回收：没推上去的改动会丢，做完一段就提交、推分支。
- CI 上没有 Playwright，也不设 `KB_E2E`：浏览器测试只在本地跑，CI 绿不代表界面没坏。

## 5. 踩过的坑

代码：

- `related`、`review`、`repos`、`links` 每次都要过一遍 `tags.load_index`（比全库文件的修改时间，5000 篇约 0.1 秒）。往这些路径上加东西时别再对全库做逐对比较：T27 的回顾就是这么慢下来的。改完跑 `make bench` 看一眼。
- 回顾最长 90 天（`review.DAYS_MAX`），传 365 也按 90 算。
- `kb/web/app.js` 的 `Home()` 里，名字 `note` 是备注输入框、`linkList` 是一个已有的函数。要画横幅用外层的 `banner(cls, body, btn)`；新变量别撞这两个名字。
- 日期统一用 `cnDate()`，星标数用 `fmtStars()`，不要各处自己拼。
- 模板只有 `kb/templates/` 一份；`kb/web/app.css`、`extension/` 里的样式和 `sodium.js`、`vault.js`、`extension/manifest.json` 是生成的或副本，改来源。

- 正文提取器（trafilatura）只留地址以 `.png`、`.jpg` 这类结尾的图片，还按类名丢图（`span.expandable-image`、`figure.diagram-medium`），只有一个占位符的段落也常被它当杂质丢掉。T33 的做法是把图片换成 `https://kbmedia.invalid/NNNN.png` 的 `<img>`、装着它的几层容器换成干净的 `<p>`（`kb/media.py`）。改这里之后用 T32 的 40 页逐页对一遍图片和表格，别只看总数。
- lxml 不知道 `<source>` 没有结束标签：`<picture><source><img></picture>` 解析出来 `img` 在 `source` 里面。
- 数 Markdown 里的图片时先去掉代码块：Rust 代码里的 `#![allow(unused)]` 也长得像 `![`（T32 因此把“丢 5 张”记成了“丢 3 张”）。
- 头部里存的 `source_url` 是 `canonical_url` 处理过的，结尾的 `/` 去掉了。拿它补全相对地址会补错（`posts/abc/x.png` 变成 `posts/x.png`）：`kb reprocess` 就是这样把 Lil'Log 的 13 张图补错的。补全地址用 `convert.page_base`。
- 清洗的模型看不懂图片说明时会把只有一张图的段落当杂质删掉（Cloudflare 的“BLOG-1310 Embedded Image - …”）。`ANALYZE_SYSTEM` 第 7 条有一句专门说这个，别删。
- `codeblocks._SKIP_NAMES` 是按类名里的词跳过“评论区、侧栏”的：`has-sidebar`（VitePress）、`sidebar-visible`（mdBook，写在 `<html>` 上）、`lg:grid-cols-sidebar-content`（react.dev 的 Tailwind 布局类）都曾经让整页的代码块被跳过，现在都排除了。加词之前想一下它会不会出现在整页的外层容器上。被跳过时不报错，提取器多半还能认出代码块，只是丢空行、丢语言，所以很难发现：怀疑时用 `cb.freeze(html, url)` 看块数是不是 0。
- 代码容器里空的块元素会被当成一个空行。遇到“代码开头多一个空行”先找这种元素：react.dev 的在线编辑器（CodeMirror 6）最前面有一个给读屏软件用的空 `div[aria-live]`，现在算装饰（T38）。CodeMirror 6 还只画看得见的那几十行，没画的用空的 `div[contenteditable=false]` 占着。手写这类测试时用 `tests/test_codeblocks.py` 的 `cm6_editor`，它照真实页面写的。
- 改入库的提示词（`ANALYZE_SYSTEM`）只加一句限制时，模型容易矫枉过正（只说“标题别翻译”会得到“13.1. Introduction”）。改完用真实模型把一批文档重跑一遍看结果，别只看断言。
- 标签的键不再只是 `norm_key(tag)`：区分大小写的表（`tags.CASE_SENSITIVE` 加 `[tags] case_sensitive`）里的写法，键是 `(ReAct)` 这样带括号的。比较两个标签是不是同一个，用 `index.key(t)` 或 `norm_key(t, tags.case_sensitive(cfg))`；只写 `norm_key(t)` 时配置里追加的词不算数。`casefold()`、`lower()` 直接比的地方会把 ReAct 和 React 当成一个（网页的 `app.js`、扩展的 `rules.js` 里还有两处）。
- 往【已有标签】里加东西之前想一下“常用词”：T32 试用里“性能优化”就是靠“用得最多的标签补名额”和“必须照抄”滚起来的。候选的规则在 04 的 6.3。
- 重新处理一篇文档（`kb refresh`、`kb reprocess --mode full`）时不要把旧的 `tags` 传成 `Options.tags`：那是“用户给的标签”，会进 `user_tags`，以后永远留着。用户的选择由流水线按 `tags_by`、`user_tags`、清单主题保留（04 的 6.6）。`reprocess` 以前就这么错过，T34 修的。
- 用真实模型比标签时，先连 `tags` 和 `user_tags` 一起清掉，再按入库顺序一篇一篇重跑；同一份代码跑两轮，“性能优化”在 10 和 14 篇之间晃，只用一次的标签两轮都是 86。只跑一轮别下结论。
- 用户在“被拦下”时的选择记在文档头部（T35，04 的 2.4）：头部 `privacy: "local"`（不是 `held` 草稿）的再处理一律私密，`redacted` 的自动打码，`allowed_hits` 里的指纹不拦。新加入库入口不用管这些，只要走 `process_source`；但不要在流水线外面另写一份“这次私密不私密”的判断。被拦下的草稿头部也是 `privacy: "local"`，那不是用户的选择，判断时要排除 `held`。
- 状态库 `upsert` 没给的字段会被清成空（`doc_path` 也是）。已入库的文档在某条路径上只是“这次没处理成”时，别 `upsert` 一个新状态，不然库里那份就找不到了（T35 修了私密文档没有本地模型时的这一处）。
- 流程卡生成失败的文档会先按原文写进检索目录，版本号带 `-nocard`；`read_cache_key` 对不上，下次同步自然重试。不要把这个后缀加进 `config_fingerprint`。
- 检索文件里没有常变的头部字段（T37）：标签、备注、星标数、最近提交、归档、久未更新、失效标记、更新日期。往文档头部加新字段时先想它常不常变：常变的加进流程卡工具的 `VOLATILE_KEYS`，查找要用的再加进 `search.FRESH_KEYS`（测试核对后者是前者的一部分），不要加进 `PASSTHROUGH_KEYS`。QMD 按整个文件算哈希，检索文件改一个字就整篇重算向量。所以标签的文字搜不到，按标签找走 `kb find --tag`（T39，来源是 `tags.load_index` 的头部）。`kb doctor` 判断“还没同步”也按检索文件里的 `source_sha256` 和 `stable_source` 比，不只看修改时间。
- 主页的标签小块（T40）和斜杠菜单共用一个 `.slash` 和 `menuItems`：项是 `{cmd}`、`{cat}` 或 `{tag}`，`pick()` 先看 `item.tag`。认 `#词` 的规则在 `rules.js`（`hashTag`、`hashTyping`），改了先改 `tests/vectors/find_tag.json`。手机上菜单底下的按键说明是藏着的，别把只在那里出现的提示当成手机上也看得到。
- 内置的别名表把 `k8s` 认成 `Kubernetes` 这类：测试里直接写头部的文档如果用了别名原来的写法，按标签找时靠 `search.tagged` 里“原来的写法也算”那一条才找得到（T40 补的）。造标签数据时尽量避开内置别名表里的词，或者想清楚它会被认成什么。
- 查找结果、排序、`kb read` 里的这些字段来自 `search.fresh_head`：中心机读 `raw_mds/<引用>` 的头部，镜像客户端读 `mirror.json` 的 `heads`。新代码要用它们时调 `fresh_head`，别从 QMD 结果的 `metadata` 里直接读（那里只有 `find` 里 `_with_fresh` 换过的才对）。

测试：

- **仓库首页的网址（`github.com/<用户>/<仓库>`）一进 `pipeline.process_source` 就会去调 GitHub 接口**，传了 `prefetched` 也一样。测试里用这种网址入库就是在碰真实网络，而且线上内容一变就红（T26 时 `main` 的 CI 因此失败过一次）。`KBCase` 本身不拦联网，拿不准时在测试里把 `urllib.request.urlopen` 换成一调就失败的。
- 正文提取器（trafilatura）在很长的页面上会整段地丢内容，手写的短页面复现不出来；这类问题要用真实结构的样本测（`tests/samples/code/stackoverflow/03.html`）。
- 测试里加载 `tests/samples/code/reduce.py` 会在样本目录下生成 `__pycache__`：遍历样本目录时只认有 `index.json` 的。
- `ServerCase.call(method, path, body, token, headers)` 返回 **三个值** `(状态码, JSON, 响应头)`。
- 测试里没有 `qmd`：`POST /v1/find` 不打补丁会卡到超时。浏览器测试用 `HomeFlowE2E.fake_qmd`；后端测试换一个不走检索的接口。
- 空库的主页不显示快捷入口（`.quick`），浏览器测试里等 `.sbox .plus`。
- 头部索引有内存缓存：测试里改了文件再读，要传 `fresh=True`。
- **装饰器和它修饰的类之间不要插东西。** `tests/test_e2e.py` 里 `@unittest.skipUnless(_ready(), …)` 必须紧贴 `class HomeCase`；曾经在中间插了一个函数，七个浏览器测试类在 CI 上全挂。
- `.gitignore` 的规则要写成只匹配根目录（`/build/`、`/dist/`）；曾经因为 `build/` 把 `design/build/` 漏在了仓库外面。新增目录后用 `git status --ignored` 看一眼。
- 旧包名 `agent-kb` 只能留在 `tests/test_rename.py` 列出的地方；文档里要提旧名字，写在 README“0.7.0 发版说明”或 DEPLOY 7.4 那一段里，否则这项测试会失败。
- 本地环境如果还装着旧的 `agent-kb`（`pip list` 看），先 `pip uninstall agent-kb` 再 `make install`。
- 本地通过不等于 CI 通过（本地多了 Playwright 等）。合并前看 CI。

## 6. 还没验证、欠着的事

完整清单在 `README.md` 各版“没有验证的部分”和 `docs/DEPLOY.md` 第 10 节。最要紧的几件：

- 真实模型（DeepSeek）和真实 `qmd` 在这个环境里跑过验收脚本（T31，四篇样本）和一轮 45 篇的试用（T32，结论和局限见 13）；主人自己的机器上还没跑过。仍然一样都没试过的：真实手机、真实 Firefox、真实推送通道、本地模型、从旧版本的真实部署升级。
- “相关”和“旧收藏”的质量没有结论：工具有了（`scripts/quality_sample.py`，DEPLOY 10.1），要主人在真实库上跑。几千篇的耗时用造的库量过（09 第 7 节），真实库和慢磁盘上没量过；两万篇时“相关”和回顾超过 1 秒。两条新敏感规则的误报率只用人造数据测过。
- 七个站点的代码块规则：GitHub、Stack Overflow、博客园用真实页面核对过（T26）；公众号、CSDN、掘金、知乎被验证挡住，仍然只有手写样本。扩展在 GitHub 文件页取整份文件（T30）用无头浏览器在真实页面上试过，没有在登录着的真实浏览器和私有仓库上试过。
- 界面只有开发者自己对着样稿看过。
- `pkbs` 环境的启动脚本只手工跑过，没有在一个全新的会话里验证；`scripts/kb_sync.sh` 只测了读密钥文件那一段，整条流程没有实际运行。
- 改名之后没有在真的装着 `agent-kb 0.6.0` 的机器上试过“卸旧装新”。
- 标签（T34）只在 DeepSeek 上、用试用的 39 篇网页核对过，每种跑法两轮；“讲错”是开发者自己判的。网页里输入标签的自动补全、扩展里的去重还不分大小写。
- 扩展的在线编辑器（CodeMirror 6）只在 react.dev 上用无头浏览器试过（T38），别的网站、真实的 Chrome 和 Firefox 没有试过。
- T37 只在试用库的副本里核对过。真实库升级后第一次同步要整库重算向量（几千篇在 CPU 上要几个小时），没有量过；0.4.0 以前生成、之后没变过的文档会各调一次模型。旧版本的镜像客户端拉新中心机的镜像，只在测试里模拟过。`kb doctor` 的误报 T39 修了。
- T39（按标签查找）只在试用库的副本里核对过；一次只认一个标签。
- T40（网页按标签查找）只在测试用的无头 Chromium 里点过（电脑亮色、手机暗色），没有在真实浏览器和真实库上用过；中文输入法打 `＃` 时的选词过程没有试。
- 记得处理过的选择（T35）只在测试和试用库的副本里走过（命令行）。网页“待处理”里的按钮、扩展再存一次没有在浏览器里点过；同一网页用命令行抓和用扩展存，正文如果有细微差别，指纹对不上，会再拦一次。
- 图片和表格（T33）只用 T32 的 40 页和 6 个精简样本核对过；扩展送来的页面去掉了 `style` 和 `srcset`，只用 `style` 写宽高的小图标认不出、只有 `srcset` 的图片没有地址（规格说扩展不改）。清洗提示词“配图不删”那一句只在 DeepSeek 上试过。
- 文档只清了能机械判断的过期标记（T28）。01–08 正文里别的过期说法没有逐句读；09 第 2、3 节的旧清单只在节开头列了和实际不同的名字。改到哪一节，就顺手把那一节对一遍代码。
