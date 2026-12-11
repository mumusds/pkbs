# 12 交接记录：新会话先读这一份

> 读者：接着在这个仓库里开发的 Agent。每个会话从零开始，不记得上一个会话；跨会话要记住的东西都写在这里。
> **规矩：每个任务做完、合进 `main` 之前，把这份文件的第 1 节和第 6 节更新一遍。** 仓库是公开的，这里不写密钥、令牌、邮箱和私密文档的内容。
> 最后更新：2026-12-11（排好 T64–T72 之后）。

## 1. 现在的状态

- 最近发的版是 **0.8.0**（2026-12-10）；上一版 0.7.0（2026-12-09）。0.6.0 及以前的包名是旧的。标签 `v0.7.0`（`6d159f0`）、`v0.8.0`（`ecaf021`）主人 2026-12-11 建好了，远端看得到。`main` 上是 **0.9.0.dev0**。浏览器扩展 0.3.4（T69 升的，还没发过；0.8.0 里是 0.3.3）。状态库第 6 版。
- `main` 上 CI 是绿的。没有进行中的任务。**T64–T72 排在 10 的末尾“0.8.0 之后”，主人 2026-12-11 说“按 T64–T72 开工”；做完的看各自的状态块，接着做没有状态块的第一个**：T64 按标签查找的“或”和“不带”；T65 后台疑似重复翻页、体检缓存、合并进度；T66 全部标签多选和跨页多选；T67 `kb doctor --fix`（旧的拦下原因、已有库的权限）；T68 两万篇提速；T69 扩展里只有 `srcset` 的图片；T70 发布到 PyPI 之前要改的；T71 Firefox 上架之前要改的；T72 发版 0.9.0 和给主人的验证清单。主人说“按 T<n> 开工”才开始。
- 主人 2026-12-11 说：功能做完了再去真实环境验证。所以第 6 节那些要主人动手的验证先不催，T72 会把它们收成一页 `docs/14-VERIFY.md`。
- PyPI 和 Firefox 商店的账号、上传、填表都由主人做；步骤在 DEPLOY 第 11 节“发布（给维护者）”（11.1 PyPI 是 T70 写的，11.2 Firefox 是 T71 写的；上架要填的文字在 `extension/store/`，源码包由 `make ext` 打）。**T70 只做了第一半**：主人说“传上去了”之后做第二半（`tests/test_rename.py` 的 `PUBLISHED` 改成 `True`，文档和提示改成按包名装，清单在 T70 的状态块里）。许可证主人还没定，定了之后要加的几行也在那儿。主人如果在 T70 之前就把 0.8.0 传上了 PyPI：T70 的“第二半”（文档里改成 `pip install pkbs`）可以直接做。
- T25（包名改成 pkbs）做完了：命令 `kb`、`kb.toml`、导入名 `kb`、`.kb/`、Firefox 扩展的 ID 都没改，以后也不要顺手改。
- T25–T63 都做完了（改名、三站真实页面核对、几千篇耗时和质量抽样工具、清文档标记、发版 0.7.0、扩展在 GitHub 文件页取整份文件、一条命令的验收脚本、用真实内容试用一轮、网页转换时不再丢图片和表格、泛泛的标签不再越滚越多、示例密码不再误拦并记得处理过的选择、react.dev 的在线示例认成代码块、只改标签备注星标不再重算向量、扩展在真实的 react.dev 上取全在线示例、按标签查找和 doctor 的误报、网页按标签查找、试用记录里剩下的小问题、`kb tags remove`、改掉过期的“运行 `kb sync`”提示、网页和扩展里认标签和服务器一样、后台“只用过一次”多选批量、按几个标签一起查找、后台“疑似重复”按建议全部合并和重新检查、补验证欠着的事里在这里能做的、后台“标签”页在标签多的库上能翻页且数字对、后台“标签”页改成数字块加标签页、后台“只用一次”分页、标签多时体检不再要好几秒、架构文档对一遍代码、03–08 正文逐句对一遍代码、对文档时查出来的后端缺陷和网页缺陷、其余文档逐句对一遍代码、安全清单里剩下能直接修的几条、抓取时固定检查过的地址、保险箱的公钥记在本机、Firefox 包写明会发出去的数据、拦下原因里密码只露第一个字符、发版 0.8.0）。08 第 11 节里仍然成立的只剩第 8、12 条和第 13 条的网页那一半，处理和不改的理由写在该行。
- **T32 的记录在 `docs/13-TRIAL.md`**：40 个真实网页的数字和 15 条问题。T32 修了 4 条（长文档流程卡失败后搜不到、VitePress 站代码块认不出、英文标题被翻译、标题旁的锚点链接），T33 修了图片和表格两条（逐页数字在 13 的 2.8），T34 修了标签滚雪球和 ReAct（对照数字在 13 问题 8），T35 修了示例密码误拦（13 问题 6），T36 修了 react.dev 的在线示例（13 问题 7），T37 修了改头部也重算向量（13 问题 9），T41 修了“轻微”那几条（11–15）。13 里的问题都修了。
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
- 标签和 Release 由主人自己建（见第 4 节）：每次发版后在报告里写清打在哪个提交上。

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
- 浏览器测试只要会走到查找（`/v1/find`），就要换掉 `kb.search.shutil.which` 和 `kb.search._qmd`（照 `TagSearchE2E.go`）：这个环境的新会话里没有 `qmd`，装着 `qmd` 时写的测试不换也能过，换个会话就失败（T64 时 `test_ime` 就是这样）。
- 按标签圈范围只有一处：`search.tag_scope`（T64，带全部、带任何一个、不带）。网页的三种小块是 `findTags`、`findAny`、`findNot`，要清就调 `clearTags()`，别只清 `findTags`。
- 后台只在 1000 宽以上的窗口里开（`ADMIN_MIN_WIDTH`），手机上进不去：后台的浏览器测试第二遍用“1000 宽暗色”，不要用 `PHONE`。
- 后台分几次调 `tags/merge`、`tags/remove` 时，篇数要用 `tally()` 按返回的 `files` 去重（T66），不要把每次的 `changed` 直接相加。
- 后台“标签”页的体检走 `webadmin.cached_check`（T65），返回的是缓存里那一份：要往行里填东西（比如建议）先复制。新加一种会影响体检结果的东西（现在是文档头部、别名表、“不是重复”表、区分大小写的词、日期），要加进 `_check_print` 的指纹，不然后台看到的是旧结果。测试里数 `kb.tags.check` 被调了几次（`tests/test_t65.py`）。
- `make e2e` 在这个环境里一轮约 13 分钟：放后台跑、输出进日志，前台的等待一次最多 10 分钟，要等两次。跑的时候别改 `kb/`、`tests/`、`docs/` 下的文件（测试是现读的）。
- 标签的键不再只是 `norm_key(tag)`：区分大小写的表（`tags.CASE_SENSITIVE` 加 `[tags] case_sensitive`）里的写法，键是 `(ReAct)` 这样带括号的。比较两个标签是不是同一个，用 `index.key(t)` 或 `norm_key(t, tags.case_sensitive(cfg))`；只写 `norm_key(t)` 时配置里追加的词不算数。`casefold()`、`lower()` 直接比的地方会把 ReAct 和 React 当成一个（T44 把网页和扩展里的几处都改成了 `tagNorm`）。这套规则现在有三份：`kb/tags.py` 的 `norm_key`、网页 `rules.js` 的 `tagNorm`、扩展 `lib.js` 的 `KB.tagNorm`，内置的表也各抄一份。改规则或改内置的表时三处一起改，用例在 `tests/vectors/tag_norm.json`，`tests/test_t44.py` 会拦三份表不一样。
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
- **改了入库的提示词（`ANALYZE_SYSTEM`），要用真实模型重跑看结果**，测试里的假模型看不出好坏。T41 的做法：在试用库的副本里，只重跑“清洗与分类”那一次调用（用户消息照 `pipeline._process_source` 拼，正文用存下的 `extract_file`），同一篇跑几次，比较分类、把握、质量和删掉的段落。改了哪条、跑了几次、结果怎样，写进 10 的状态块。04 的 5.2 是提示词全文的副本，改了要一起改。
- 网页上传的文件在 `.kb/uploads/<令牌名>/<内容哈希前 8 位>/<原文件名>`（T41）。文件名会变成清单的主题、没有标题时的标题，不要再往文件名上加东西。
- 改文档的标签时，想一下 `collections`（清单的主题）：重新入库时 `pipeline.topic_tags` 会把它们加回 `tags`。`kb tags remove` 因此一起去掉同名的（T42）；`kb tags merge` 不动 `collections`：记了别名时，重新入库加回来的旧写法会被别名表换成新写法；`--no-alias` 时旧写法会回来。
- `update_frontmatter` 把值是空列表的字段整个去掉，测试里读这类字段用 `meta.get(…)`。
- 命令改完文档后要不要提示 `kb sync`：只改了流程卡工具 `VOLATILE_KEYS` 里的字段（标签、备注、星标数……）不用，查找从头部现取；配了 Git 镜像的用 `__main__._mirror_hint` 加一句（T43）。改了标题、正文、分类、可信度、语言、许可证这些检索文件里有的，才提示同步。新命令照这个分。
- 后台页面上点了会重新读列表的按钮（合并、删别名、去掉……）之后，浏览器测试要先等重画完再点下一个，否则可能点到马上被换掉的按钮。等的条件要是重画之后才成立的（比如那一行没了），不要只等对话框关掉。T42 的标签页测试因此偶尔失败过。
- 主页上一次查找或列出还没回来时（`busy`），回车会被忽略。浏览器测试里选了 `/最近` 这类会马上列出的命令，要等结果区没有骨架和转圈再做下一步（T44 时 `tag_search` 因为这个在同一个类里多了数据后超时）。`home.js` 的 `settle` 超时时会打出结果区、小块和输入框的内容。
- 侧栏“标签”旁的数字、概览的“N 组标签疑似重复”、`kb doctor` 的提示都读 `meta.tags_check`，不是现算的。要更新它就调 `tags.record_check(store, res)`，而且 `res` 必须是看过整个库的体检（含私密文档）；只看公开文档的令牌读出来的数量不全，不要记（T47）。
- 浏览器测试里模拟中文输入法：`page.context().newCDPSession(page)`，`Input.imeSetComposition({text, selectionStart, selectionEnd})` 是组字（`input` 事件的 `isComposing` 为 true），`Input.insertText` 上屏（先 `compositionend`，再来一个不算组字的 `input`）。例子在 `tests/e2e/home.js` 的 `tag_ime`（T48）。
- 在这个环境里试 Claude Code 接 MCP：一定要用临时的 HOME（`HOME=<临时目录> claude mcp add …`），否则会改掉本会话自己的 `~/.claude.json`。`claude mcp list` 会真的把服务起起来握手，不调用模型（T48）。
- 这里的全局 git 配置有 `push.negotiate=true`，往本机的裸仓库推时会打一行 “push negotiation failed; proceeding anyway”，推是成功的，不用管。
- 真跑 `kb_sync.sh`、`kb restore` 这类会建索引的：先 `kb init` 出项目内的 `.qmd`，在那个目录里跑，跑完看一眼 `~/.cache/qmd/index.sqlite` 的修改时间没变（T48 就是这样确认没碰全局索引的）。`qmd` 的模型在 `~/.cache/qmd/models`（约 900 MB，已经下好了），所以不要换 HOME 跑 qmd。
- 测试里造很多标签：用 `t001`、`t002` 这种顺着编的名字，体检会把它们成组列成“疑似重复”（字面很接近），数字全乱。用哈希起名（`"x" + sha256(...)[:9]`），1200 个时 0 组重复（T49 的 `AdminE2E.test_tags_big`）。
- 后台“标签”页（T50）一次只显示一张卡片，别的卡片带着 `hidden`。浏览器测试要点、要填某张卡片里的东西，先切过去（`tests/e2e/admin.js` 的 `tagTab`），或者直接打开 `#/admin/tags/single` 这样的地址；读文字、数行数不用切。“找标签”有防抖，填完要等那张卡片的 `data-q` 变成这个词（`tagFind`），不然会点到马上被换掉的按钮。
- `tests/test_frontend_static.py` 按字面查 `kb/web/app.js` 里的几处写法（`TABS`、`Admin()` 的分发表如 `tags: () => Tags(page, param)`）。改了这些地方，只跑相关的浏览器测试是查不出来的；推之前跑一遍全部（T50 就是推上去才发现）。
- 浏览器测试读 `.pager` 这类按钮和文字挨着的地方，`textContent` 中间没有空格（“共 5 个上一页1 / 2下一页”）。要比较整句，按子节点取文字再用空格接起来（`tests/e2e/admin.js` 的 `tags_big` 里的 `pager`）。
- 加了 `kb/*.py` 模块、改了模块之间的 `import`、在 `kb/web/`、`extension/`、`scripts/` 里加了文件，或者加了接口、子命令：`tests/test_docs.py` 会要你同时改 02 第 3 节、05、README（T53）。依赖一栏写包内模块名，函数里才导入的写在“延迟”后面。
- `tags.load_index` 在同一个进程里会把上一次的索引原样再给出来（T68，`tags._loaded`）：**拿到的索引、`head_index` 的表、里面的每个字典都只读，要改先复制**。往索引上挂“从它算出来的东西”用 `index.memo`（“相关”的倒排表在那儿），索引换了自然就没了。新加一种会影响索引的输入（现在是文档头部、别名表、“不是重复”表、区分大小写的词）要放进 `tags._index_inputs`。测试里直接改 `.kb/tags.json` 或想量“从头读”的，先 `tags._loaded.clear()`。
- 造出来的库（`bench_scale.build`）正文指纹彼此很近：数“相关”的候选有多少之前先把 `simhash` 清掉（`tests/test_t68.py`）。
- `srcset` 取哪一张是第四处两边各一份的规则（`media._from_srcset`、扩展 `KB.capture` 里的 `srcsetBest`），用例 `tests/vectors/srcset.json`。扩展那份在要送进页面的函数里面，不能挪出去；测试靠 `KB_SRCSET_BEGIN / END` 两个标记取它。
- 升扩展版本：改 `extension/manifest.base.json`，`make sync`、`make ext`，再把 `tests/test_extension_build.py` 里写死的版本号一起改。
- 这个环境里系统自带的 setuptools（`/usr/lib/python3/dist-packages`，Debian 打过补丁）配 `/usr/local` 的 Python，不隔离就打不出安装包（`install_layout` 报错）。`build_release.py --pypi` 用隔离环境（要联网取 setuptools）没问题；`tests/test_t70.py` 里真打包的 3 项在这里跳过，要跑就建一个虚拟环境装上 `build setuptools wheel`，用它的 Python 跑 `-m unittest tests.test_t70`。
- `build_release.files()`（发版压缩包的白名单）和 `MANIFEST.in`（PyPI 源码包）是两份清单：仓库根目录加了新文件，两边都要想一下。
- 提速类的改动（T27、T52、T68）：把旧写法原样留在测试里当对照，断言新旧结果逐项相同；“不再两两比较”靠数函数被调了几次来断言，不量时间（CI 的机器快慢不定）。量时间用 `scripts/bench_scale.py`，量的时候别同时跑别的测试，前后各跑一遍旧代码（在规格提交上开个工作树）再比。
- 改了建表语句或 `config.DEFAULTS`：`tests/test_docs.py` 会要你同时改 03 第 5.1 节的 SQL、02 第 5.2 节的配置表（T54）。文档里写了 `kb 某命令 --某选项`、toml 片段、`make 某目标`、`tests/某文件`，它们必须真的有（T57 的 `UserFacing`）；改名、删选项时一起改文档。
- 状态库 `meta` 里先读后写的键：用 `Store.meta_update`，或者写入方都在写入锁里（03 第 7.1 节）。测“跨进程不丢更新”要让两个进程真的重叠：每个进程只写一两百次时，旧代码也测不出来（T55 用了 1500 次）。测试里写死了旧行为的（T55 之前 `test_trash` 断言放回后是 `status: review`），先对文档确认哪边对，再改测试。
- `mock.patch("kb.server.time.sleep")` 换掉的是 `time` 模块本身的 `sleep`（`kb.server.time` 就是 `time`），测试自己调的 `time.sleep` 也一起没了。测试里要真的等一会儿，用 `threading.Event().wait(秒)`（T58）。
- 新建的 `.kb/`、状态库、备份包只给属主（T58，`config.private_dir`、`private_file`）。测试里自己 `mkdir` 出来的 `.kb/` 是 0755，`kb doctor` 会多一条“状态目录别的用户也能进”的警告；数警告条数的测试要么用 `Store` 建目录，要么先 `chmod 700`。
- `make build` 里跑测试那一步以前把输出整个丢掉。T58 之后第一次 `make build` 在这一步失败过一次，看不出是哪一项；同一棵树上全量浏览器测试、再跑一次 `make build` 都过了，没有再出现。现在输出在系统临时目录的 `pkbs-build-tests.log`，失败时打印最后 60 行（`build_release.run_tests`）。再遇到时先看那个文件，多半是某个浏览器测试偶尔超时。
- 浏览器测试里要快进时间：`await page.clock.install()`，再 `page.clock.fastForward('04:00')`。在页面加载、列表画好之后再装，装完再 `reload` 会让主页的快捷入口一直出不来（T58 的 `vault_idle`）。
- `kb serve` 里（`fetch.GUARD_INTERNAL` 为真）直连抓网页、任何时候抓正文图片，连接都走 `fetch._pinned_connect`：解析一次、地址全查、直接连 IP（T59）。测试里用假域名时要同时换掉 `socket.getaddrinfo` 和 `socket.create_connection`，并清掉环境变量里的代理（这个环境设着 `https_proxy`，请求会被送到外面去）；写法照 `tests/test_t59.py`。连本机的测试服务要么关着 `GUARD_INTERNAL`，要么走 `--allow-internal-fetch`。
- 保险箱的公钥记在本机（T60）：扩展在 `chrome.storage.local` 的 `vaultPins`，命令行客户端在 `.kb/vault-pins.json`，都按中心机地址。浏览器测试里换公钥用 `context.route` 改 `?keys=1` 的响应（顶层的 `pubkey` 和 `record.pubkey` 是两处，分开换）；测试里的扩展每次是新的配置目录，一开始什么都没记。`ServerCase` 的请求日志打在标准错误上，捕获命令行的标准错误时别断言它是空的。
- 别同时在两棵工作树里跑 `make test` 和 `make e2e`：`tests/test_acceptance.py` 比对的是系统临时目录里所有的 `pkbs-accept-*`，两边互相看到对方的临时目录，会各失败一次（T60 时碰到过；单独再跑就过）。要省时间，就让一边跑完再开另一边。
- 改 `sensitive.summarize()` 的格式或 `Finding.masked` 的写法时，`kb/fix.py` 的 `remask()` 要一起看：它靠“（类型 片段，类型 片段 等）”这个样子认旧原因（T67）。
- 敏感信息的打码（`Finding.masked`）中间的星号最多 12 个。写测试的期望值时照 `min(长度 - 6, 12)` 算，别按长度数（T62 写错过一次）。
- 扩展的图标表（`extension/lib.js` 的 `ICONS`）T71 起按 XML 解析（`KB.svgFill`）：加图标时标签要闭合、属性要带引号，不然整个图标是空的（`tests/test_t71.py` 会拦）。别再给 `innerHTML` 赋值，`web-ext lint` 会多一条警告。
- `extension/` 下新加的文件默认会进安装包和源码包。不该进安装包的加到 `scripts/build_extension.py` 的 `SKIP`（文件）或 `SKIP_DIRS`（目录）；源码包要多带仓库里别处的文件时加到 `SOURCE_EXTRA`，否则“照 `BUILD.md` 重打”的测试会失败。
- 这个环境里 `npx --no-install web-ext` 找不到（没有全局装），`test_web_ext_lint` 是跳过的。T71 是在草稿目录里 `npm install web-ext`（10.9.0）之后手动跑的 `web-ext lint -s dist/kb-extension-firefox`。

## 6. 还没验证、欠着的事

完整清单在 `README.md` 各版“没有验证的部分”和 `docs/DEPLOY.md` 第 10 节。最要紧的几件：

- 真实模型（DeepSeek）和真实 `qmd` 在这个环境里跑过验收脚本（T31，四篇样本）和一轮 45 篇的试用（T32，结论和局限见 13）；主人自己的机器上还没跑过。仍然一样都没试过的：真实手机、真实 Firefox、真实推送通道、本地模型、从旧版本的真实部署升级。
- “相关”和“旧收藏”的质量没有结论：工具有了（`scripts/quality_sample.py`，DEPLOY 10.1），要主人在真实库上跑。几千篇的耗时用造的库量过（09 第 7 节），真实库和慢磁盘上没量过；两万篇时“相关”和回顾 T68 之后回到门槛内（`kb serve` 里；命令行每次还要读一遍缓存文件，约 0.5 秒）。两条新敏感规则的误报率只用人造数据测过。
- 七个站点的代码块规则：GitHub、Stack Overflow、博客园用真实页面核对过（T26）；公众号、CSDN、掘金、知乎被验证挡住，仍然只有手写样本。扩展在 GitHub 文件页取整份文件（T30）用无头浏览器在真实页面上试过，没有在登录着的真实浏览器和私有仓库上试过。
- 界面只有开发者自己对着样稿看过。
- `pkbs` 环境的启动脚本只手工跑过，没有在一个全新的会话里验证。`scripts/kb_sync.sh` 在临时库上真跑过一次（T48），没有在主人的定时任务和真实的远端仓库上跑过。
- 改名之后没有在真的装着 `agent-kb 0.6.0` 的机器上试过“卸旧装新”；T48 在虚拟环境里照 DEPLOY 7.4 模拟过（顺序对时只剩 `pkbs`；装反了 `kb` 命令会没，补救写进了 7.4）。
- 标签（T34）只在 DeepSeek 上、用试用的 39 篇网页核对过，每种跑法两轮；“讲错”是开发者自己判的。
- 扩展的在线编辑器（CodeMirror 6）只在 react.dev 上用无头浏览器试过（T38），别的网站、真实的 Chrome 和 Firefox 没有试过。
- T37 只在试用库的副本里核对过。真实库升级后第一次同步要整库重算向量（几千篇在 CPU 上要几个小时），没有量过；0.4.0 以前生成、之后没变过的文档会各调一次模型。旧版本的镜像客户端拉新中心机的镜像，只在测试里模拟过。`kb doctor` 的误报 T39 修了。
- T39（按标签查找）只在试用库的副本里核对过。几个标签一起找（T46）只在测试里跑过（网页在无头 Chromium 里，电脑亮色、手机暗色），没有在真实库上用；只有“且”，没有“或”和“不带某个标签”。
- T44（网页和扩展里认标签）只在测试用的无头 Chromium 里试过；扩展里拿 `case_sensitive_tags` 要先连过一次服务器，没连过时用内置的表。旧服务器没有这一项，网页和扩展也用内置的。
- T48 补的几件只在这个环境里做过：`kb_sync.sh` 和恢复演练用的是临时库（两篇手写的笔记、一条保险箱内容）；Claude Code 只做了连接和握手，没有让它真的调用 `kb_find`；Codex CLI 等没试。`web-ext lint`（10.9.0）没有错误，有两条警告：`data_collection_permissions` 没写（只有上架 addons.mozilla.org 时要，现在是“临时载入”，要上架时由主人定怎么填），`lib.js` 给 `innerHTML` 赋值（赋的是扩展自带的图标字符串，不是网页内容）。CI 里没装 web-ext，那项照旧跳过。第一条警告 T61 补上了。
- T45（“只用过一次”多选批量）和 T47（“疑似重复”按建议全部合并、重新检查、收起、取消）只在测试用的无头 Chromium 里点过（电脑亮色）；超过 50 个分几次调接口 T47 补走了（55 个）。没有在真实库上用；“按建议全部合并”是前端逐组调接口，几十组时要等一会儿，没有进度。
- T49（后台“标签”页在大库上）只用造出来的库（1205 个标签、1200 个只用过一次，名字是哈希，互不接近）在测试用的无头 Chromium 里点过（电脑亮色）；没有在真实库上用。翻页和体检的耗时 T52 在造的库上量过（09 第 7 节）。“只用过一次”T51 起可以翻页；疑似重复仍然只列前 200 组，后面的用“找标签”找（T50），或处理完点“重新检查”。“全部标签”没有多选。
- T50（数字块加标签页）只在无头 Chromium 里点过（电脑亮色，1280 和 1000 像素宽）；暗色只在巡检的截图里有。“找标签”和 T51 的翻页每次都重算一遍体检，没有缓存。多选只管这一页，没有跨页多选。
- T52（体检提速）只在造的库上量过：5000 篇（约 4000 个标签）后台一次 0.1 秒，两万篇（约一万六千个）0.9 秒，再加头部索引 0.5 秒。造的英文名是拼音节拼的，两字片段种类少、疑似重复多，和真实库不一样。结果和以前逐项相同靠的是测试里的对照（随机造的几百到一千多个标签），真实库上没有对比过。
- T42（`kb tags remove`）只在测试里跑过，没有在真实库上用；后台“去掉”按钮只在测试用的无头 Chromium 里点过（电脑亮色）。
- T41 的提示词和分类表只在 DeepSeek 上、用试用的 44 篇核对过（每篇两次，8 篇各 5 次）；别家模型、本地模型没有试。新分类表只对新建的库生效，已有库要自己加。随手起的清单名是一张词表，漏掉的写法（比如别的语言）照旧当标签。
- T40（网页按标签查找）只在测试用的无头 Chromium 里点过（电脑亮色、手机暗色），没有在真实浏览器和真实库上用过。中文输入法（T48）是用 Chrome 调试协议模拟的组字和上屏，不是真的输入法；各家输入法组字时 `input` 事件的细节不同（比如上屏后有没有一个不算组字的 `input`），真机上没试。
- 记得处理过的选择（T35）只在测试和试用库的副本里走过（命令行）。网页“待处理”里的按钮、扩展再存一次没有在浏览器里点过；同一网页用命令行抓和用扩展存，正文如果有细微差别，指纹对不上，会再拦一次。
- 图片和表格（T33）只用 T32 的 40 页和 6 个精简样本核对过；扩展送来的页面去掉了 `style` 和 `srcset`，只用 `style` 写宽高的小图标认不出；只有 `srcset` 的图片扩展 0.3.4 起会补上地址（T69，只在无头 Chromium 里试过）。清洗提示词“配图不删”那一句只在 DeepSeek 上试过。
- T58 的文件权限只在 Linux 上试过；Windows 上跳过。已有的库用 `kb doctor --fix` 收紧（T67，macOS 没试）。网页保险箱的续期只在无头 Chromium 里用假时钟试过。
- T59（固定检查过的地址）只用换掉的解析和连接、本机的测试服务试过；没有对着真实的重绑定域名、真实的 HTTPS 网站跑（HTTPS 用本机的自签证书做过真握手）。
- T60（保险箱公钥记在本机）：扩展只在测试用的无头 Chromium 里走过（第一次记下、被换后拦下、只换顶层 `pubkey` 时解锁警告），真实的 Chrome 和 Firefox 没有试；命令行只在测试里连本机起的中心机跑过。
- T61（Firefox 的数据收集声明）只过了 `web-ext lint`（T71 之后只剩一条已知警告：安卓 142 起才认这个声明）；没有在真实的 Firefox 140 以上装过，安装时的同意提示没有看到过。
- T71（Firefox 上架的准备）：没有提交过，审核会问什么没有经历过；DEPLOY 11.2 里表单每一栏的叫法是照 Mozilla 的文档写的。给审核人的七条命令在这里的新虚拟环境里走过（从本地源码装的，没有真的从 GitHub 装）。**不配模型时存整页是失败的**（服务器去调模型、得到 401），能用的是收藏网址和保险箱——给审核人的话里照实写了。扩展的 ID 第一次提交之后就永远改不了。
- T62（拦下原因里密码只露第一个字符）只管以后写的原因。已经写进状态库 `reasons` 和文档头 `review_reasons` 的旧原因照旧露前 4 后 2，要在中心机上跑 `kb doctor --fix` 才换（T67，没在真实的旧库上跑过）；或者重新处理那一篇时才换。
- 文档只清了能机械判断的过期标记（T28）。02 第 3 节按代码重写过，模块、依赖、文件清单、接口路径、子命令由测试对着代码查（T53）；“职责”这类文字测试管不到。03–08 正文逐句对过一遍代码（T54），建表语句和 02 第 5.2 节的配置表由测试查；01、09、DEPLOY、README、CONTRIBUTING、11 也对过（T57），文档里写的命令选项、kb.toml 片段、make 目标、测试文件由测试查；09 第 2、3 节的旧清单只在节开头列了和实际不同的名字。改到哪一节，就顺手把那一节对一遍代码。
