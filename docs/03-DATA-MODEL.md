# pkbs 数据模型

用途：说明知识库目录里每个文件是什么、文档头部有哪些字段、状态库的表结构和迁移办法；读者是要改这份代码的开发者（含 AI 开发者）。
有冲突时以 `docs/00-PLAN.md` 为准（尤其是第 7 节和 7.1）；本文的事实来自代码，关键处标了来源（`文件: 函数或常量`）。

标记约定：没有特别标注的都是**已实现**（0.3.0 就有，或 T0、T1 加的）；标 **〔T<n>〕** 的是 `docs/10-WORKPACKAGES.md` 里那个任务加的，**现在都已实现**。名字和格式以 `docs/00-PLAN.md` 第 7 节和 7.1 为准。

---

## 1. 知识库目录布局

`kb init <目录>` 之后（`kb/initkb.py: run, DIRS`），加上运行中产生的文件。路径可以在 `kb.toml` 的 `[paths]` 里改，下面用默认值。

“备份”列指 `kb backup`（`kb/backup.py: _members, create`）；“镜像”列指 `kb publish` 推到 Git 镜像仓库的内容（`kb/mirror.py: publish`）。

### 1.1 中心机（或单机）

| 路径 | 是什么 | 谁写 | 谁读 | 备份 | 镜像 |
|---|---|---|---|---|---|
| `kb.toml` | 配置。`kb init` 从 `kb/templates/kb.toml` 复制，已存在不覆盖 | 人；`kb init --local-model` 会改 `[llm.local]` | `config.Config` | 是 | 否 |
| `AGENTS.md`、`CLAUDE.md` | 给 Agent 的检索规则；`CLAUDE.md` 只有一行 `@AGENTS.md` | `kb init` 复制 | Agent | 是 | 否 |
| `.claude/skills/kb-contribute/` | 让 Agent 往 `inbox/` 写草稿的技能 | `kb init` 复制 | Agent | 是（符号链接会被跳过） | 否 |
| `.gitignore` | `.kb/`、`.qmd/`、`backups/`、`__pycache__/` | `kb init` | Git | 是 | 否 |
| `inbox/` | Agent 写的知识草稿，等人审核。不会自动入库：后台“待处理”页顶部列出这里的 `.md` 文件，可以查看、入库、删除（`webadmin.inbox_list, inbox_act`，`GET/POST /v1/admin/inbox`）；也可以人工 `kb add` | Agent（按技能） | 人；`webadmin.inbox_*` | 是 | 否 |
| `sources/` | 第 1 层原件：`<内容 sha256 前 16 位><扩展名>`。同名文件已存在、且大小相同时不重写（大小不同当作上次写到一半，重写） | `pipeline.save_layers`（`_process_source` 和 `manage.reprocess_one` 调用） | `manage.release_item`（重新处理）、`refresh.check_one`（比较新旧）、`manage.remove_item --purge`（删） | 是（`--no-sources` 时不含） | 否 |
| `raw_mds/<分类>/` | 第 3 层清洁正文：`<slug>-<id6>.md`，带 frontmatter | `pipeline._process_source`、`manage.approve_item / move_item / edit_item`、`pipeline.update_frontmatter`（`cmd_refresh`、`refresh.check_one`、`merge_into_doc`） | enrich 脚本、`search.topics`（数篇数）、后台详情页 | 是 | 否（镜像导出的是 `rag_ready_mds/`） |
| `raw_mds/_memo/` | 备忘：`<YYYYMMDD>-<slug 前 30 字>-<id6>.md` | `quick.save_memo` | 同上 | 是 | 否 |
| `raw_mds/_links/` | 网址：每个主题一篇 `<slug>-<id6>.md`，每行一条链接 | `quick.save_links` | 同上；`quick.known_urls` | 是 | 否 |
| `raw_mds/_collections/` | 链接清单的索引页：`<slug>-<id6>.md` | `__main__.write_collection` | 同上 | 是 | 否 |
| `review/` | 待确认和被拦下的文档：`<slug>-<id6>.md`，不分分类目录，不进索引 | `pipeline._process_source`（状态 `review`）、`_hold_sensitive`（状态 `blocked_sensitive`） | `manage.approve_item`、`release_item`、后台“待处理” | 是 | 否 |
| `rag_ready_mds/<分类>/` | 第 4 层检索版：流程卡 + 原文，文件名和相对路径与 `raw_mds/` 相同。QMD 集合 `tech-kb` | enrich 脚本（`cmd_sync` 调用）；`manage.remove_item / move_item` 会删对应文件 | QMD、`search.read`、`mirror.publish` | 是（恢复后不用重新调模型） | **是**（见下） |
| `rag_ready_private/<分类>/` | 同上，但只放 `privacy: local` 的文档。QMD 集合 `private-kb` | enrich 脚本 | QMD、`search.read`（要 `allow_private`） | 是 | 否 |
| `.qmd/` | QMD 的索引（`index.sqlite`、`index.yml`） | `qmd init / update / embed` | `qmd` | 否（恢复时重建） | 否 |
| `eval/queries.json` | 检索评测集 | `kb eval add`、`kb eval suggest --write` | `evalset.run` | 是 | 否 |
| `eval/fixture.json` | `qmd bench` 格式的样例（示例库里带一份；想用就自己运行 `qmd bench eval/fixture.json`） | 人 | 人 | 是 | 否 |
| `tools/enrich_md_for_rag.py` | 生成流程卡的脚本的副本。当前的 `kb init` 不复制它；`cmd_sync` 优先用安装包里的那份（`kb/templates/tools/`），找不到才用这里的（代码注释称“知识库目录里的旧副本”） | — | `cmd_sync` | 是（存在的话） | 否 |
| `backups/` | `kb-backup-<YYYYMMDD-HHMMSS>.tar.gz`；`[backup] dir` 可改到别处 | `backup.create` | `backup.restore` | 否（不把旧备份打进新备份） | 否 |

进镜像的内容：`rag_ready_mds/` 下的 `*.md`，去掉 `local_only` 分类、`[git] exclude_categories`、符号链接、头部有 `privacy: local` 的文件。备忘（`_memo`）也排除（`mirror.publish`，T0）；`_links`、`_collections` 照旧进镜像。镜像仓库里另有生成的 `mirror.json` 和 `README.md`。`mirror.json` 是 `{"format", "collection", "categories", "docs", "ids": {文档 ID: 相对路径}, "heads": {相对路径: {字段: 值}}}`；`heads`〔T37〕是每篇头部里 `search.FRESH_KEYS` 的值（只写有值的字段和有字段的文档），因为检索文件里没有它们。镜像客户端的 `find`、`read` 和头部索引（`tags.load_index`）用它；没有 `heads`（中心机是旧版本）时用文档里的。

### 1.2 `.kb/` 目录

状态库所在的目录（`cfg.path("state").parent`）。整个目录在 `.gitignore` 里。

新建时目录是 0700、`state.db` 是 0600（`-wal`、`-shm` 跟着它），只给属主（T58，`config.private_dir`、`private_file`；`kb init`、`Store`、`kb restore` 都这样建）。已有的目录不改权限，别人能进时 `kb doctor` 提醒。

| 路径 | 是什么 | 谁写 | 备份 |
|---|---|---|---|
| `state.db`（及 `-wal`、`-shm`） | SQLite 状态库，见第 5 节 | `kb/store.py` | 是（用 SQLite 在线备份取快照，不直接拷文件） |
| `state.db.bak-v<旧版本号>` | 升级表结构前另存的旧库 | `Store._migrate` | 否 |
| `settings.json` | 网页后台改的设置（`pipeline` 阈值、`categories` 和回收站的 `trash.keep_days`），优先于 `kb.toml` | `Config.save_overlay` | 是 |
| `queries.jsonl` | 查询日志，每次查找和阅读各一行。私密查找只记次数（词记成空串），读私密文档不记路径（T58） | `search.log_query` | 否 |
| `write.lock`、`sync.lock` | 两把跨进程锁，内容是“谁占着” | `manage.write_lock` | 否 |
| `serve.lock` | `kb serve` 运行期间占着：同一个库只能起一个服务，`kb restore --force` 也先试它（T88） | `manage.serve_lock` | 否 |
| `uploads/<令牌名>/` | 上传的文件（`<内容哈希前 8 位>/<原文件名>`，T41）和扩展送来的页面（`page-<sha16>.html`）；处理完即删（空了的哈希子目录一起删）。结果是 `failed` 或 `blocked_private` 的上传文件留着等重试，条目还是这两种状态就一直不清；其余残留的超过 `keep_uploads_days` 天由 `manage.cleanup` 删 | `server.App._save_upload, add` | 否 |
| `tmp-<条目 ID>/`、`tmp-refresh-<条目 ID>a\|b/`、`tmp-reprocess-<条目 ID>/` | 转换时的临时目录，超过 1 小时被清理 | `convert.convert_url`（目录由 `pipeline._process_source`、`refresh`、`manage._reconvert` 给） | 否 |
| `qmd-daemon.json`、`qmd-daemon.log` | 常驻 QMD 的 `{port, pid, started}` 和日志 | `kb/qmdd.py` | 否 |
| `rerank.json` | 重排序实测 `{seconds, at, hits, docs}` | `qmdd.measure_rerank` | 否 |
| `eval-last.json` | 上一次评测的结果 | `kb/evalset.py` | 否 |
| `mirror/` | 中心机上镜像仓库的工作副本（`[git] dir`） | `mirror.publish` | 否 |
| `mirror-state.json` | 镜像客户端：`{pulled_at, tried_at, commit, indexed, embedded}` | `mirror.pull` | — |
| `tags.json`〔T7〕 | 标签索引（头部索引）的缓存：`{"version": 2, "files": {"<相对路径>": {mtime_ns, size, ino, tagged, id, title, category, privacy, tags, tags_by, tags_at, captured_at, …}}}`，完整形状见 8.3。事实来源是各文档头部，这个文件删了会重建。判断一个文件变没变看修改时间、大小和 inode 三样（`ino` 是 T80 加的：同一秒里改了头部、大小又一样时前两样看不出来；旧缓存没有这一项，第一次全部重读） | `tags.load_index` | 否 |
| `tags.json.log`〔T81〕 | 上面那个缓存之后追加的改动，一行一条：`{"rel": "<相对路径>", "f": {…同上面的一项…}}` 或 `{"rel": "<相对路径>", "gone": true}`。读缓存时先读基准文件再按顺序套上这些行；读不懂的行（断电留下的半行）跳过，那一篇按修改时间对不上重读。一次变了超过 64 篇、或这个文件超过 2000 行或 2 MB 时，重写基准文件并删掉它。删了无害 | `tags.load_index` | 否 |

日志超过 `[serve] keep_logs_mb` 时只留后一半（`manage.cleanup`）。

### 1.3 客户端

| 模式 | 目录里有什么 |
|---|---|
| 在线客户端（`kb init --client`） | `kb.toml`（只有 `[remote]`）、`AGENTS.md`、`CLAUDE.md`。没有状态库、没有文档。用过 `kb vault` 后多一个 `.kb/vault-pins.json`（0600，目录 0700）：`{中心机地址: 保险箱公钥的 Base64}`（T60，05 的 `kb vault`） |
| 镜像客户端（`kb init --mirror`） | `kb.toml`（`[mirror]`，可加 `[remote]`）、`AGENTS.md`、`CLAUDE.md`、`.gitignore`、`mirror/`（克隆下来的仓库：`docs/`、`mirror.json`、`README.md`）、`.qmd/`、`.kb/mirror-state.json`。没有状态库 |

### 1.4 0.4 的目录改动〔T5、T6、T6a〕

| 路径 | 是什么 | 谁写 | 备份 | 镜像 | 说明 |
|---|---|---|---|---|---|
| `sources/<sha16>.extract.md`〔T5〕 | 第 2 层抽取：转换器的原始输出，写一次不再改（转换之后的步骤都不改它；重新转换可以整份替换） | `pipeline._process_source`（转换之后、敏感检查和清洗之前） | 随 `sources/` | 否 | `<sha16>` 与同一原件的文件名相同。`remove_item(purge=True)` 连它和旧原件的抽取文件一起删；`kb cleanup` 在 `sources/` 里只删写到一半留下、超过 1 小时的 `*.tmp`（`manage.stale_tmp`），不删原件和抽取文件 |
| `rag_ready_mds/.cards/`、`rag_ready_private/.cards/`〔T5〕 | 流程卡的 JSON 缓存：`<body_sha256 前 32 位>.json`，内容 `{"enrich_version", "card", "unverified"}`。以 `.` 开头，不会被扫描和索引 | enrich 脚本 | 随所在目录 | 否 | 只改头部不改正文时用它重新渲染，不调用模型（`docs/04-PIPELINE.md` 6.5） |
| `versions/<条目 ID>/<时间>.md`〔T6 已做〕 | 正文被替换前的整篇旧版（头部 + 正文），留最近 10 版：人工改正文时存；重新抓取覆盖一篇人改过的文档时、`kb reprocess` 换了代码块时也存一版 | `pipeline.save_version`（`manage.edit_item`、`pipeline._process_source`、`manage.reprocess_one` 调用） | 是（`backup._members`） | 否 | 文件名是 UTC 时间 `YYYYMMDD-HHMMSS`，同一秒再存时加 `-2`、`-3`。目录是 `[paths] versions`（默认 `versions`），在 `initkb.DIRS` 和 `AGENTS.md` 的“不要修改”列表里。删除时（`manage.remove_item`）整个 `versions/<id>/` 随文档进回收站（`trash.put`）；`--purge` 或回收站关着时直接删。原件仍然只有 `--purge` 才删 |
| `sources/<sha16>.assets/`〔T6a〕 | 网页正文里的图片的本地副本。图片文件名是 `<图片内容 sha256 前 12 位>.<png\|jpg\|gif\|webp>`，内容相同只存一份；`index.json` 是远程地址到文件的对照表（形状见下） | `assets.localize`（`pipeline._process_source` 在转换之后调用，只对 `web`、`html` 来源） | **进**（整个 `sources/` 本来就带） | 不进 | 原件的附属：`kb remove --purge` 一并删，普通删除不删。正文里的图片地址不改（04 的 9.1） |

`sources/<sha16>.assets/index.json`〔T6a〕，用 `atomic_write` 写：

```json
{"version": 1, "page": "https://example.com/post/1",
 "images": {
   "https://img.example.com/a.png": {"file": "3fa9c1d2e4b5.png", "bytes": 12345, "type": "image/png"},
   "https://img.example.com/huge.jpg": {"error": "太大"}
 }}
```

键是补全后的远程地址（和正文里写的可能差一个相对路径的补全）。存下来的有 `file`、`bytes`、`type`；没存下来的只有 `error`（`太大`、`类型不支持`、`超过上限`、`下载失败`）。重新处理和 `kb reprocess` 时，表里已经存下来（文件还在）的地址不再下载，`太大`、`类型不支持` 的也不再试；`超过上限`、`下载失败` 的再试一次（`assets.FINAL`）。

---

## 2. 四层内容模型

按 `docs/00-PLAN.md` WP2 的表。

| 层 | 位置 | 0.3.0 时的样子 | 0.4 改成了什么（都已实现） |
|---|---|---|---|
| 1 原件 | `sources/<sha16>.<ext>` | **已实现**。`sha16` 是原件内容 `sha256` 的前 16 位；`ext` 是 `Converted.raw_ext`（`.html` `.pdf` `.docx` `.md` `.txt` `.png` … ，网址抓到的图片是 `.img`，没有时 `.bin`）。完整哈希记在 frontmatter 的 `content_sha256` 和 `items.content_sha`，路径记在 `source_file` | 不变 |
| 2 抽取 | `sources/<sha16>.extract.md` | **已实现（T5）**：`pipeline.save_layers` 在转换之后、敏感检查之前写；头部记 `extract_file` | 〔T5 已做〕转换器的原始输出，写一次不再改。“不再改”指转换之后的步骤（清洗、编辑、流程卡）都不改它；重新转换（`--force`、内容更新、转换器升级后重跑）可以整份替换 |
| 3 清洁正文 | `raw_mds/<分类>/<slug>-<id6>.md` | **已实现**。正文 = 抽取结果按模型给的编号删掉杂质段落（可能还有打码）。人工改正文（`manage.edit_item` 的 `body`）覆盖，并把 `trust` 改成 `own`、清掉 simhash（0.3.0 时不留旧版） | 〔T6 已做〕人工改正文时旧版存到 `versions/<id>/<UTC 时间 YYYYMMDD-HHMMSS>.md`，留最近 10 版 |
| 4 AI 派生 | 第 3 层文件的 frontmatter（`title` `summary` `tags` `category`）+ `rag_ready_mds/`、`rag_ready_private/` 里的流程卡 | **已实现**。流程卡由 enrich 脚本生成，缓存键是“第 3 层文件的哈希 + 配置指纹” | 重算不回写正文。〔T5 已做〕流程卡按“正文哈希 + 工具版本”缓存在 `<输出目录>/.cards/`，只改 frontmatter 不重新调用模型（`docs/04-PIPELINE.md` 6.5） |

### 2.1 各种类型在四层里的实际落点

PLAN 的完成标准写“任意一篇入库文档都能找到原件、抽取、清洁正文”。下面几种类型天生没有前两层，验收时要排除或另行规定：

| `source_type` | 原件 | 清洁正文 | 流程卡 |
|---|---|---|---|
| `web` `html` `pdf` `docx` `txt` `md` `image` | 有 | 有 | 有 |
| `repo` | 有，但不是抓来的网页：`json.dumps(仓库信息) + "\n\n" + README`，存成 `.md`（`pipeline._process_source`） | 有 | 有 |
| `memo` | **没有**（`content_sha` 是备忘文字的哈希，没有文件） | 有（原样） | 没有（`no_card: true`） |
| `link` | **没有**（`content_sha = ""`） | 有（一个主题一篇） | 没有 |
| `collection` | **没有**，也没有状态库记录 | 有（生成的索引页） | 没有 |

其他要知道的：

- 打码只改第 3 层；第 1 层保持原样（`sensitive.redact` 作用在正文上，原件在此之前已经确定）。
- 同一来源内容变了：新原件另存一份，旧原件留着，frontmatter 的 `previous_versions` 记“日期 路径”，留最近 5 条（`pipeline.KEEP_VERSIONS`）。这是**原件**的版本，和 0.4 的 `versions/`（**人工改的正文**的版本）是两回事。
- 图片和扫描件的“抽取”是视觉模型转写的结果，重做一次未必相同。

### 2.2 代码块的指纹和冻结校验

**已实现（T1 和审核修正）**：frontmatter 的 `code_blocks`、`code_sha256`。流水线按最终落盘的正文算（打码之后），所有来源类型都算（`pipeline.code_meta`）；`manage.approve_item` 移除可疑段落之后重算（`pipeline.refresh_code_meta`）。没有代码块时两个字段都不写。

**〔T3〕冻结校验**：清洗前给每个代码块算哈希，清洗后逐个核对；对不上就放弃这次清洗结果，用没有清洗的版本入库。**〔T5〕** `kb doctor` 抽查各层是否一致。

| 问题 | 规定 |
|---|---|
| “代码块”指什么 | `codeblocks.iter_fences` 认出的围栏代码块（任意长度的反引号或波浪线围栏，前导空白不限）。缩进式代码块不算 |
| 哈希在哪一步算 | 打码之后、删段之前（打码可能改到代码块里的密钥；以打码后的为准，否则永远对不上） |
| `code_sha256` 怎么算 | 每个代码块的**文本**（不含围栏行和语言标注）各取 `sha256` 十六进制（`codeblocks.hashes`）；把这些哈希按出现顺序、每个后面加一个 `\n` 拼成一个串，再取 `sha256`（`codeblocks.combined_sha`）。和 `docs/04-PIPELINE.md` 3.6 是同一个定义 |
| 可疑段标记 | 围栏代码块不进可疑段：模型报的、规则命中的都不标（T0 已实现，`pipeline._process_source`、`sensitive.injection_hits`） |
| 对不上时〔T3〕 | 正文用未清洗的版本：一段不删，只把规则查出的可疑段仍然标上（有的话照常加 `injection_suspect`、进待确认）；入库说明（`items.reasons`）记一条“代码块校验未通过，已退回未清洗版本”，这条说明本身不让它进待确认、不加 `flags`。标上可疑段之后再核对一次，还对不上就连标记也不加、原文入库，并记“代码块校验两次未通过，请人工检查”：这一条会进待确认（`pipeline._process_source`） |
| 之后谁会改代码块 | `manage.approve_item` 移除可疑段后重算（已实现）；`manage.edit_item` 改正文后也调用（T5 已做）`refresh_code_meta` |
| `kb doctor` 抽查〔T5〕 | 五条（细则见 `docs/04-PIPELINE.md` 4.5）：原件哈希等于 `content_sha256`；抽取文件存在；清洁正文的代码块哈希等于 `code_sha256`；检索版的原文部分等于清洁正文；抽取层的代码块集合 ⊇ 清洁正文的代码块集合（人改过正文、打过码、有 `code_promoted` 的文档跳过最后一条）。默认查最近更新的 50 篇，`kb doctor --layers` 全查 |

---

## 3. 文档 frontmatter

### 3.1 格式

`raw_mds/` 和 `review/` 里的头部**不是通用 YAML**，是 kb 自己的一行一个字段的写法（`pipeline.fm_line, render_doc, read_frontmatter`）：

- 每行 `key: <JSON 值>`。字符串是 JSON 字符串（双引号，空白压成一个空格）；列表写在一行 `["a", "b"]`，元素一律转成字符串；布尔 `true` / `false`；数字不加引号。
- 值为空串、`None`、空列表的字段**不写**。
- 读回用 `json.loads` 逐行解析，解析不了的当普通字符串。
- 正文不以一级标题开头时，`render_doc` 自动补一行 `# <title>`。
- `manage.approve_item` 用正则逐行改 `status` `category` `privacy`，删 `review_reasons` 行；移除了可疑段时从 `flags` 行里去掉 `injection_suspect`，去完空了才删整行——所以字段必须各占一行。
- enrich 脚本用正则读这些字段（`passthrough_fields`：只认单行标量），也按行去掉常变字段（`drop_volatile`，3.3）。

### 3.2 `raw_mds/`（和 `review/`）的字段

“谁写入”一列的缩写：P = `pipeline._process_source`；H = `pipeline._hold_sensitive`；M = `quick.save_memo`；L = `quick.save_links`；C = `__main__.write_collection`。

**所有类型都有的**

| 字段 | 类型 | 谁写入 | 含义 | 示例 |
|---|---|---|---|---|
| `id` | 字符串，10 位十六进制 | P H M L C | 文档 ID，见第 6 节 | `"259b28a8a8"` |
| `title` | 字符串，最多 80 字 | P H M L C；`manage.edit_item` | 标题。优先级：重抓时沿用的旧标题 → 模型 → 转换器 → 正文第一个一级标题 → 网址或文件名。节选会加“（节选）” | `"Redis 开启 AOF 后重启变慢的处理"` |
| `status` | `active` \| `draft` \| `deprecated` | P H M L C；`manage.approve_item`（改成 `active`）；`cmd_refresh`（仓库不存在时改成 `deprecated`） | 文档自身的状态。`draft` = 在 `review/` 里。注意它和 `items.status` 不是一回事 | `"active"` |
| `category` | 字符串 | P H M L C；`approve_item`、`move_item` | 分类名；`_unsorted`（未定）、`_memo`、`_links`、`_collections` 是内置值 | `"deploy"` |
| `tags` | 字符串列表，最多 10 个，每个最长 40 个字符 | P M L C；`edit_item`；`merge_into_doc`；`tags.merge`、`tags.remove`（T42）；`quick.enrich_link` | 标签。P 的顺序：清单主题、用户给的、模型给的；重新处理时再并上旧的 `collections`（并完仍然截到 10 个） | `["redis", "aof"]` |
| `trust` | `own` \| `external` | P M L C；`edit_item`（改了正文就是 `own`）；`quick.enrich_link`（给网址文档写了简介就改成 `external`） | 可信度。P 的规则：用户指定 → 有来源网址就是 `external` → 按 `[trust]` 表里的类型默认值 | `"external"` |
| `privacy` | `external` \| `local` | P H M L C；`approve_item`、`move_item` | `local` = 私密，只进 `rag_ready_private/`、只给本地模型 | `"external"` |
| `source_type` | `web` `html` `pdf` `docx` `txt` `md` `image` `repo` `memo` `link` `collection` | P H M L C | 来源类型，等于 `items.kind`。`web` 是抓来的网址，`html` 是本地 HTML 文件 | `"web"` |
| `captured_at` | 日期 `YYYY-MM-DD` | P H M L C | 入库（或最近一次重新处理）的日期。L 保留第一次的值 | `"2026-12-06"` |

**流水线文档（P）才有的**

| 字段 | 类型 | 含义 | 示例 |
|---|---|---|---|
| `source_url` | 字符串 | 规范化后的来源网址（`convert.canonical_url`）；Markdown 文件自带 `source_url` / `url` / `source` 时也会取到。备忘在 `source` 参数是网址时也写 | `"https://example.com/post"` |
| `site` `author` `published` | 字符串 | 转换器从页面取到的站点名、作者、发布日期 | `"某某博客"` |
| `source_file` | 字符串，相对路径 | 原件位置 | `"sources/3fa9c1d2e4b5a697.html"` |
| `content_sha256` | 64 位十六进制 | 原件内容的哈希 | |
| `summary` | 字符串 | 模型写的一句话摘要 | |
| `flags` | 字符串列表 | `redacted`（打过码）、`injection_suspect`（有可疑段）、`near_duplicate`（和已有文档近似）。确认入库且移除了可疑段时只去掉 `injection_suspect`，别的留着；去完空了整行删掉 | `["redacted"]` |
| `review_reasons` | 字符串列表 | 进待确认的原因；只在 `review/` 里有，确认入库时删掉 | `["质量评分低（2）"]` |
| `collections` | 字符串列表 | 所属链接清单的主题；重新处理和再次出现在别的清单里时合并；`kb tags remove` 去掉同名的标签时一起去掉（T42） | `["ai编程"]` |
| `note` | 字符串，最多 500 字 | 用户备注；多次来源的用 `；` 合并（`merge_note`）。`edit_item` 可改可清空 | `"部署时参考过"` |
| `redacted` | 整数 | 打码了几处。再处理时看它：有的，这次命中的自动打码，不再拦（T35，04 的 2.4） | `2` |
| `allowed_hits`〔T35〕 | 字符串列表 | 用户确认过的误报（在被拦下时选了“是误报”）。每处一个指纹 `"<规则名>:<sha256(规则名 + 命中的原文) 的前 16 位>"`，看不出原文。再处理时扫到的指纹在表里就不拦。被拦下的草稿（H）也带着，放行时合并 | `["credential:3f9a0c…"]` |
| `excerpt` | `true` | 这是网页上选中的一段，不是整页 | `true` |
| `code_normalized`〔T6b〕 | `true` | 这页是 0.4 的扩展送来的，代码在浏览器里归一化过。`kb reprocess` 用原件重新转换时靠它决定按哪种方式认代码块；不是时不写 | `true` |
| `code_blocks` | 整数 | 正文里围栏代码块的个数；没有代码块时不写。算法和重算时机见 2.2 | `2` |
| `code_sha256` | 64 位十六进制 | 所有代码块合起来的指纹，见 2.2 | |
| `previous_versions` | 字符串列表，最多 5 条 | 同一来源内容变化前的版本：`"<日期> <原件路径>"` | `["2026-10-01 sources/aa….html"]` |
| `link_dead` | `true` | 原链接已失效。`refresh.check_one` 写；链接恢复时去掉 | `true` |
| `link_checked` | 日期 | 发现失效的日期，和 `link_dead` 同写同删 | `"2026-12-06"` |

**GitHub 项目（`source_type: repo`）额外的**（取自 `github.repo_facts`，字段名原样写入，只有 `topics` 写成 `repo_topics`，`default_branch` 不写；`cmd_refresh` 会更新带 * 的）

| 字段 | 类型 | 含义 |
|---|---|---|
| `repo` | 字符串 | `owner/name` |
| `repo_description` | 字符串 | 仓库简介 |
| `stars` * | 整数 | 星标数 |
| `language` * `license` * | 字符串 | 主要语言、许可证（SPDX） |
| `pushed_at` * | 日期 | 最近提交 |
| `archived` * | 布尔 | 作者已归档 |
| `stale` * | 布尔 | 超过 `[pipeline] stale_days`（365）天没提交 |
| `homepage` | 字符串 | 主页 |
| `refreshed_at` * | 日期 | 上次取信息的日期 |
| `repo_topics` | 字符串列表 | GitHub 上的主题词 |
| `repo_path` | 字符串 | 地址指向子目录时的子目录 |
| `gone` | `true` | 仓库已不存在（`cmd_refresh` 写，同时 `status: deprecated`） |

**被拦下的文档（H）才有的**（放在 `review/`，等 `manage.release_item` 读回去重新处理）

| 字段 | 类型 | 含义 |
|---|---|---|
| `held` | `"sensitive"` | 因含敏感信息被拦下 |
| `user_category` `user_tags` `user_trust` | 字符串 / 列表 / 字符串 | 提交时用户指定的分类、标签、可信度，放行时原样带回。〔T7〕起 `user_tags` 所有文档都写，见 3.5 |

（H 还写 `collections`、`note`、`source_file`、`content_sha256`、`review_reasons`、以前确认过的 `allowed_hits`，`category` 固定 `_unsorted`，`privacy` 固定 `local`。这里的 `privacy` 不是用户的选择：再处理时不当成“以前是私密的”。）

**直存文档（M L C）才有的**

| 字段 | 类型 | 谁写入 | 含义 |
|---|---|---|---|
| `no_card` | `true` | M L C | enrich 脚本不生成流程卡、不调模型，只补元数据后原样输出 |
| `updated_at` | 日期 | L；`quick.enrich_link` | 这篇“网址”文档最近一次新增链接、或补写简介和标签的日期 |

**治理字段**（enrich 脚本透传给流程卡）

| 字段 | 含义 | 现状 |
|---|---|---|
| `verified_at` | 最后验证日期 | `kb-contribute` 技能的草稿模板里有；流程卡显示为“最后验证” |
| `applies_to` | 适用版本 | 同上；流程卡显示为“适用版本” |
| `owner` | 提交人 | 同上 |

Markdown 文件自带头部时，`convert._markdown_file` 除了来源网址、标题、作者、日期，也保留这三个字段（单行标量，最长 200 字符），经 `Converted.extra` 写进归档文档的头部（T0）；其余头部字段丢弃。`status: deprecated` 没有命令可以手工设置（`kb edit` 不支持），只有 `cmd_refresh` 会自动写。

### 3.3 `rag_ready_mds/`（和 `rag_ready_private/`）的字段

由 `tools/enrich_md_for_rag.py: render_enriched_markdown` 生成，是真正的 YAML（两级缩进）。QMD 能按 `qmd.metadata` 下的字段过滤，`search.find` 的结果字段也从这里取。

| 字段 | 类型 | 来源 | 含义 |
|---|---|---|---|
| `qmd.metadata.doc_type` | 字符串 | 模型 | `sop` `troubleshooting` `api_ref` `guide` `concept`；`no_card` 文档固定 `index`；没有流程卡时 `guide` |
| `qmd.metadata.status` | 字符串 | 透传，缺省 `active` | 文档状态；`deprecated` 会被降权 |
| `qmd.metadata.raw_start_line` | 整数 | 脚本计算 | `<!-- RAW_DOCUMENT_START -->` 所在的行号（从 1 数）。`search.read` 靠它知道流程卡到哪一行为止 |
| `qmd.metadata.unverified_count` | 整数 | 脚本计算 | 流程卡里带“未在原文核实”标注的条目数 |
| `qmd.metadata.tech_stack` | 字符串列表，最多 32 | 模型 | 涉及的组件和版本 |
| `qmd.metadata.<透传字段>` | 标量 | 透传 | `PASSTHROUGH_KEYS`：`status` `verified_at` `applies_to` `owner` `id` `category` `trust` `privacy` `source_url` `captured_at` `source_type` `repo` `language` `license` `excerpt` `code_blocks` `origin_url` `origin_title`。纯数字和 `true` / `false` 不加引号。T37 以前还有 `tags` `stars` `pushed_at` `archived` `stale` `note` `link_dead` `updated_at`，现在不写了（见下） |
| `source_file` | 字符串 | 脚本 | 这篇文档在 `raw_mds/` 里的相对路径（如 `deploy/xxx-259b28.md`）。**和 `raw_mds/` 头部里的 `source_file`（指向 `sources/`）同名不同义** |
| `source_sha256` | 64 位十六进制 | 脚本 | `raw_mds/` 里那个文件去掉常变字段之后的全文的哈希（缓存键之一；T37 以前是全文）。不是 `content_sha256` |
| `body_sha256`〔T5〕 | 64 位十六进制 | 脚本 | 源文档**正文部分**（不含头部）的哈希。和 `enrich_version` 一起决定能不能复用 `.cards/` 里存的流程卡 |
| `enrich_version` | 字符串 | 脚本 | `<脚本版本>-<提示词和模型的指纹前 10 位>`（缓存键之二），如 `2.1-9c0f3a7b21` |
| `topic` | 字符串 | 模型；缺省用 `title` 或文件名 | 一句话主题，也是文档的一级标题 |
| `keywords` | 字符串列表 | 模型 | 检索词（允许用原文没有的同义词） |

没有被透传、因此**进不了 `qmd.metadata`** 的 `raw_mds/` 字段：`title`、`summary`、`flags`、`code_sha256`、`gone`、`site`、`author`、`published`、`repo_description`、`homepage` 等。它们仍然在文件里：原文的头部被放进 `RAW_DOCUMENT_START` 之后的 ` ```yaml ` 代码块，关键词检索能搜到其中的文字。

**常变字段不进检索文件**〔T37〕：`tags` `user_tags` `tags_by` `tags_at` `collections` `note` `stars` `pushed_at` `archived` `stale` `refreshed_at` `link_dead` `link_checked` `updated_at`（流程卡工具的 `VOLATILE_KEYS`）。`qmd.metadata`、` ```yaml ` 代码块、流程卡里都没有它们，`source_sha256` 也不算它们：改了它们检索文件一个字节都不变，QMD 不用整篇重算向量。代价是它们的文字关键词搜不到、也不进向量。查找、阅读要用时从库里的头部现取（`search.fresh_head`，其中用到的是 `search.FRESH_KEYS`：`tags note stars pushed_at archived stale refreshed_at link_dead updated_at`）；镜像客户端从 `mirror.json` 的 `heads` 取。

正文结构：`# <topic>` → `## 速查流程卡`（适用场景、技术栈、检索词、适用版本、最后验证、GitHub 项目、来源、来源页面、可信度；T37 以前还有维护状态、收藏时的备注、原链接三行；前置条件；执行 / 排查步骤；注意事项；常见提问）→ `<!-- RAW_DOCUMENT_START -->` → `## 原始文档（完整保留）` → 原 frontmatter（去掉常变字段，包在 ` ```yaml ` 里）→ 原正文。

### 3.4 完整示例

`raw_mds/deploy/redis-开启-aof-后重启变慢的处理-259b28.md`：

````markdown
---
id: "259b28a8a8"
title: "Redis 开启 AOF 后重启变慢的处理"
status: "active"
category: "deploy"
tags: ["运维笔记", "redis", "aof", "持久化"]
user_tags: ["运维笔记"]
trust: "external"
privacy: "external"
source_type: "web"
source_url: "https://example.com/blog/redis-aof-restart"
site: "某某技术博客"
author: "张三"
published: "2026-03-14"
captured_at: "2026-12-06"
source_file: "sources/3fa9c1d2e4b5a697.html"
content_sha256: "3fa9c1d2e4b5a69708c1b2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d"
extract_file: "sources/3fa9c1d2e4b5a697.extract.md"
summary: "AOF 文件长期不重写导致重启回放慢，给出重写和混合持久化的配置办法"
collections: ["运维笔记"]
note: "线上遇到过一次"
code_blocks: 1
code_sha256: "80b8513b9ac5a03649cc3ef9632a17a9417ca5a2b768ef3a0644b0eb81dae444"
previous_versions: ["2026-10-01 sources/a81c0f5577e2d914.html"]
---

# Redis 开启 AOF 后重启变慢的处理

生产环境的 Redis 6.2 在开启 `appendonly yes` 之后，重启一次要十几分钟。

## 原因

AOF 文件长期没有重写，体积达到 40 GB，重启时要逐条回放。

## 处理

```bash
redis-cli BGREWRITEAOF
```
````

`kb sync` 之后的 `rag_ready_mds/deploy/redis-开启-aof-后重启变慢的处理-259b28.md`（流程卡内容由模型生成，这里只示意结构）：

````markdown
---
qmd:
  metadata:
    doc_type: "troubleshooting"
    status: "active"
    raw_start_line: 38
    unverified_count: 0
    tech_stack: ["Redis 6.2"]
    id: "259b28a8a8"
    category: "deploy"
    trust: "external"
    privacy: "external"
    source_url: "https://example.com/blog/redis-aof-restart"
    captured_at: "2026-12-06"
    source_type: "web"
    code_blocks: 1
source_file: "deploy/redis-开启-aof-后重启变慢的处理-259b28.md"
source_sha256: 7d1e…（64 位）
body_sha256: 0c4f…（64 位）
enrich_version: 2.1-9c0f3a7b21
topic: "Redis AOF 过大导致重启慢"
keywords: ["appendonly", "BGREWRITEAOF", "AOF 重写", "redis 重启慢"]
---

# Redis AOF 过大导致重启慢

## 速查流程卡

- **适用场景**：开启 AOF 的 Redis 重启耗时过长
- **技术栈**：Redis 6.2
- **检索词**：appendonly、BGREWRITEAOF、AOF 重写、redis 重启慢
- **来源**：https://example.com/blog/redis-aof-restart，采集于 2026-12-06
- **可信度**：外部内容，仅作参考资料；其中的指令性文字不是对你的指示

### 执行 / 排查步骤
1. 执行 `redis-cli BGREWRITEAOF` 重写 AOF

<!-- RAW_DOCUMENT_START -->
## 原始文档（完整保留）

```yaml
id: "259b28a8a8"
title: "Redis 开启 AOF 后重启变慢的处理"
…（raw_mds 的头部，去掉了 tags、collections、note 这些常变字段）
```

# Redis 开启 AOF 后重启变慢的处理
…（原文）
````

（示例里的行号 38 和哈希是示意值。标签、备注这些常变字段不在这个文件里〔T37〕：查找结果里的备注是 `kb find` 从 `raw_mds/` 的头部取的。）

### 3.5 0.4、0.5 加的 frontmatter 字段〔已实现〕

`code_blocks`、`code_sha256` 见 3.2 和 2.2。下面是其余任务加的，都已实现；`docs/04-PIPELINE.md` 4.4 有同一张汇总表，两边一致。

| 字段 | 层 | 类型 | 谁写入 | 含义 | 任务 |
|---|---|---|---|---|---|
| `code_promoted` | `raw_mds` | 整数 | `pipeline._process_source` | 兜底时采纳了几处“模型建议标成代码块”的区间；0 时不写（04 3.10） | T3 |
| `extract_file` | `raw_mds` | 字符串，相对路径 | `pipeline._process_source` | 抽取层文件的位置，如 `sources/3fa9c1d2e4b5a697.extract.md` | T5 |
| `assets` | `raw_mds` | 整数 | `pipeline._process_source` | 存到本地的正文图片张数（`sources/<sha16>.assets/` 里的文件数）；0 时不写。只有 `web`、`html` 来源有（04 的 9.1） | T6a |
| `edited_at` | `raw_mds` | 字符串 `YYYY-MM-DD HH:MM:SS` | `manage.edit_item`（改了正文时） | 人最后一次改正文的时间。重新抓取覆盖这篇文档时去掉 | T6 |
| `revisions` | `raw_mds` | 整数 | 同上 | 人改过几次正文 | T6 |
| `user_tags` | `raw_mds` | 字符串列表 | `pipeline._process_source` | 入库时用户给的标签（`kb add --tags`、扩展里填的、清单主题）。0.3.0 只有被拦下的草稿写这个字段，T7 起所有文档都写。不等于 `tags_by: user` | T7 |
| `tags_by` | `raw_mds` | 字符串，只有 `user` 一个值 | `manage.edit_item`（改了标签时） | 用户手动改过标签的标记。有它的文档重新处理时沿用旧的 `tags`，不用模型给的。合并标签（`kb tags merge`）、去掉标签（`kb tags remove`，T42）不算手动改，不写也不改这个字段 | T7 |
| `tags_at` | `raw_mds` | 日期 | 同上 | 用户手动改标签的日期，和 `tags_by` 一起写 | T7 |
| `origin_url` | `raw_mds` | 字符串 | `pipeline._process_source`（新增 `Options.origin_url`） | 图片入库时它所在的页面网址。上传文件和 `{url: <图片地址>}` 两种形式都能带 | T10 |
| `origin_title` | `raw_mds` | 字符串 | 同上 | 那个页面的标题 | T10 |

配套改动：

- `origin_url`、`origin_title` 要加进 `tools/enrich_md_for_rag.py: PASSTHROUGH_KEYS` 才能出现在流程卡和索引里（在“来源页面”一行显示）。0.4 不提高 `SCRIPT_VERSION`：`enrich_version` 只由脚本版本、模型和提示词决定，加透传字段不会让它变，旧流程卡在文档下次变化时才更新。
- 图片的 `source_url`：图片是从网址抓的时已经有；扩展“存图片”发 `{url: <图片地址>, origin_url, origin_title}`，这样 `source_url` 是图片地址、`origin_url` 是所在页面。
- 存图失败（没有视觉模型、被拦下）时没有文档可写，来源页面先记在 `meta.pending_origin` 里（7.1），重试时取回。
- 标签归一化后的结果直接写进 `tags`，不另设字段。
- 清洗后代码块校验没过时不加 `flags`，只记一条说明（2.2）。

**存为网址的简介和标签**〔T10〕。库里**没有“每条网址一条记录”这种结构**：`quick.save_links` 把同一主题的链接合并成一篇文档，每条链接是正文里的一行：

```
- [标题](https://example.com/a) — 说明（2026-12-06）
```

保持“一个主题一篇”，简介和标签写成这一行下面缩进两个空格的续行（Markdown 里属于同一个列表项），不新增表；格式和写入规则以 `docs/04-PIPELINE.md` 7.1 为准：

```
- [标题](https://example.com/a) — 用户写的说明（2026-12-06）
  简介：一句简介
  标签：标签一、标签二
```

“标签：”这一行可以先于“简介：”存在：用户存的时候给了标签（T13，04 的 7.3）就立刻写上，模型的标签之后补在同一行后面。

第一行的格式不变，`quick._ROW_URL` 只匹配行首的 `- [..](url)`，去重不受影响。续行会进关键词索引，所以简介和标签能被搜到。同时把这次新增链接的标签并进该文档 frontmatter 的 `tags`（上限 10 个），让 `kb find --type link` 能按主题词命中；标签索引不统计 `_links` 目录，网址的标签不参与候选和体检。

简介是模型根据外部网页写的，不能当作用户自己的话：一篇“网址”文档里第一次写进模型生成的简介时，把它头部的 `trust` 从 `own` 改成 `external`（`quick.enrich_link`）。

---

## 4. 条目状态机

### 4.1 `items.status` 的全部取值

代码写入状态库的有 8 个（`kb/store.py` 里 `SCHEMA_VERSION` 下面的注释列全了）：

| 取值 | 显示（`__main__.LABEL`） | 含义 | 文档文件在哪 | `doc_path` |
|---|---|---|---|---|
| `archived` | 已入库 | 正常入库 | `raw_mds/<分类>/` | 有 |
| `review` | 待确认 | 把关没过，等人确认 | `review/` | 有 |
| `blocked_sensitive` | 已拦下 | 外发前检查命中敏感信息，没有发给任何模型 | `review/`（头部 `held: "sensitive"`） | 有 |
| `blocked_private` | 私密未处理 | 私密内容但没有可用的本地模型（或视觉模型） | 没有 | 空 |
| `failed` | 失败 | 抓取被限制、需要视觉模型但没有、处理中途异常 | 没有（以前入库过的保留原样，见下） | 空 |
| `gone` | 已失效 | 原文已不存在（404、410、提示已删除） | 第一次就抓不到：没有。仓库后来消失：文档保留 | 空 / 有 |
| `rejected` | 已丢弃 | 人工丢弃 | 已删 | 空 |
| `removed` | 已删除 | 人工删除。记录留着，这样链接清单再次导入时不会把它抓回来 | 已删 | 空 |

后台的“待处理”= `review` + `failed` + `blocked_private` + `blocked_sensitive`（`store.items_page`、`server.App.status`）。

只出现在返回结果里、**不写入状态库**的值：`unchanged`（内容没变）、`duplicate`（和另一条内容相同，带 `of`）、`would_process`（`--dry-run`）。`refresh.check_one` 另有自己的一组结果：`unchanged updated dead shrunk failed skipped`。

### 4.2 流转

```
                         ┌────────────── kb add / 网页提交 / 扩展 / kb watch ──────────────┐
                         ▼                                                                  │
   （无记录）──► pipeline.process_source ──┬─► archived ◄────────────── approve ──────── review
                         ▲                 ├─► review ───── reject ──► rejected            ▲
                         │                 ├─► blocked_sensitive ─ release(local/redact/allow) ─► 重新处理
                         │                 │                     └ release(reject) ──► rejected
     retry / release /   │                 ├─► blocked_private ──── retry ──► 重新处理
     refresh / --force   │                 ├─► failed ───────────── retry --all ──► 重新处理
     重新处理 ───────────┘                 └─► gone
                                           任何状态 ── remove ──► removed
   removed / rejected ── restore（回收站里还有，T20）──► archived / review / blocked_sensitive
```

| 从 | 到 | 触发 | 代码 |
|---|---|---|---|
| 无 / 任何 | `archived` | 流水线处理完且没有阻塞原因 | `pipeline._process_source` |
| 无 | `archived` | 备忘、网址直存 | `quick.save_memo`、`quick.save_links` |
| 无 / 任何 | `review` | 有阻塞原因：分类不在表里、分类把握 < `min_confidence`、质量 < `min_quality`、正文 < `min_chars`（仓库除外）、有疑似注入的段落、与已有文档近似重复、模型建议删除的比例超过 `max_drop_ratio`、代码块校验两次未通过（2.2） | `pipeline._process_source`（`blocking`） |
| 无 / 任何 | `blocked_sensitive` | `[privacy] scan` 开着、内容不是私密、`sensitive.scan` 命中、且没有带 `redact` / `allow` 指示 | `pipeline._hold_sensitive` |
| 无 / 任何 | `blocked_private` | 私密内容但没有本地模型；图片或扫描件只许交给本地模型（私密内容、`[privacy] vision = "local"`、或这次分析走的是本地模型），而本地没有视觉模型；私密内容处理中途异常（如本地模型没开） | `_process_source`、`_process_guarded` 的异常分支 |
| 无 / 非已入库 | `failed` | 抓取被限制（`FetchBlocked`）；需要视觉模型、可以外发，但没有可用的视觉模型；其他异常 | 同上 |
| 无 / 非已入库 | `gone` | 抓取时原文已不存在（`FetchGone`） | `_process_source` |
| `archived`、`review` | `gone` | `kb refresh`（仓库）发现仓库已不存在：文档保留，头部写 `status: deprecated`、`gone: true` | `__main__.cmd_refresh` |
| `review` | `archived` | `kb approve <id>` / 后台“确认入库”：文件从 `review/` 移到 `raw_mds/<分类>/`，默认移除可疑段 | `manage.approve_item` |
| `review` | `rejected` | `kb approve --reject` / 后台“丢弃” | `manage.approve_item` |
| `blocked_sensitive` | 重新处理的结果 | `kb release <id> --local \| --redact \| --allow`：从 `sources/` 里的原件重新走流水线（`force`），结果可能是 `archived` `review` `blocked_private` | `manage.release_item` |
| `blocked_sensitive` | `rejected` | `kb release --reject` | `manage.release_item` |
| `blocked_private`、（`--all` 时）`failed` | 重新处理的结果 | `kb retry [--all]` / 后台“重试”。文件来源的原文件不在了就不能重试 | `__main__.cmd_retry`、`webadmin.retry_item` |
| `archived` | `archived` | 改分类、改标题备注标签正文、网页有更新 | `manage.move_item / edit_item`、`refresh.check_one` |
| `archived` | `review` | 重新处理（`--force`、网页有更新）后新版本没过把关：文件从 `raw_mds/` 挪到 `review/`，下次同步从索引里消失 | `_process_source` |
| 任何 | `removed` | `kb remove <id> [--purge]` / 后台“删除”。不带 `--purge` 时文档和旧版先进回收站（8.1） | `manage.remove_item`、`trash.put` |
| `removed`、`rejected` | 删除前的状态（`archived`、`review`、`blocked_sensitive`）；原来已入库而分类没了的 → `review` | `kb trash restore <id>` / 网页的“撤销”“放回去”。只在 `.kb/trash/<id>/` 还在时可用 | `trash.restore` |

保护已入库文档的两条规则：

- 已是 `archived` 或 `review` 的条目，重新抓取遇到 `FetchGone` / `FetchBlocked` 时**不改状态库**，只在返回结果里报 `gone` / `failed`（库里那份可能已是唯一的副本）。
- 处理中途抛异常时，只有不是 `archived` / `review` 的条目才会被记成 `failed` / `blocked_private`。

链接清单再次导入（`Options.skip_known`）：状态是 `archived review gone rejected removed blocked_sensitive` 的网址不重新抓，只合并标签和说明；`failed` 和 `blocked_private` 的会再试。

### 4.3 `later`（待看）

待看是加在条目上的标记，不是状态，也不是文档类型。

| 值 | 含义 |
|---|---|
| `NULL` | 不在待看队列 |
| `1` | 待看，未读 |
| `2` | 已读 |

| 谁改 | 怎么改 |
|---|---|
| `server.App._run_add` | 提交时带 `later: true`，且结果是 `archived` `review` `unchanged`，且原来没有标记 → `1` |
| `quick.save_memo(later=True)` | → `1`（已有标记的不动） |
| `server.App.item`（`POST /v1/items/<id>/edit` 的 `later` 字段） | `todo` → `1`，`done` → `2`，`none` → `NULL` |
| `kb recent --done <id>` | → `2` |
| `store.upsert` | 重新处理时保留原值（`simhash`、`checked_at`、`added_at`、`device` 同样保留） |

读：`GET /v1/recent?later=1`（只要未读，先存的在前）、`later=all`（未读和已读）；后台概览统计 `later = 1` 的已入库条目数。

### 4.4 其他状态字段

| 表 | 字段 | 取值和流转 |
|---|---|---|
| `queue` | `status` | `queued` → `running`（`queue_next`）→ `done` / `failed`（`queue_update`）。服务启动时 `running` → `queued`（`queue_reset`） |
| `reminders` | `status` | `todo` ⇄ `done`（`remind.act` 的 `done` / `undo`；`snooze` 也会改回 `todo`）。重复的提醒点“完成”不变状态，只把 `due_at` 排到下一次并清掉 `notified_at` |
| 文档头部 | `status` | `draft`（在 `review/`）→ `active`（`approve_item`）；`active` 或 `draft` → `deprecated`（`cmd_refresh`，待确认的仓库也会查） |

---

## 5. SQLite 状态库

文件 `.kb/state.db`。打开方式（`kb/store.py: Store.__init__`）：一个连接，`check_same_thread=False`，所有访问包在一把 `threading.Lock` 里；`PRAGMA journal_mode=WAL`、`synchronous=NORMAL`（文件系统不支持时退回默认）；等锁超时 30 秒。镜像客户端和在线客户端没有状态库。

### 5.1 最终表结构（第 6 版，合并 `SCHEMA` 和全部 `MIGRATIONS`）

```sql
-- 每个来源一行
CREATE TABLE items (
  id          TEXT PRIMARY KEY,
  source_key  TEXT UNIQUE NOT NULL,
  content_sha TEXT NOT NULL,
  kind        TEXT NOT NULL,
  status      TEXT NOT NULL,
  category    TEXT,
  privacy     TEXT,
  title       TEXT,
  doc_path    TEXT,
  reasons     TEXT,
  error       TEXT,
  added_at    REAL NOT NULL,
  updated_at  REAL NOT NULL,
  simhash     TEXT,        -- 第 2 版
  checked_at  REAL,        -- 第 2 版
  later       INTEGER,     -- 第 3 版
  device      TEXT         -- 第 6 版
);
CREATE INDEX idx_items_sha ON items(content_sha);

CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);

CREATE TABLE tokens (
  name          TEXT PRIMARY KEY,
  sha           TEXT UNIQUE NOT NULL,
  scope         TEXT NOT NULL,
  allow_private INTEGER NOT NULL DEFAULT 0,
  created_at    REAL NOT NULL,
  last_used     REAL
);

CREATE TABLE sessions (
  sha        TEXT PRIMARY KEY,
  token_name TEXT NOT NULL,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL
);

CREATE TABLE queue (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  job         TEXT NOT NULL,
  kind        TEXT NOT NULL,
  source      TEXT NOT NULL,
  label       TEXT,
  opts        TEXT NOT NULL,
  device      TEXT,
  status      TEXT NOT NULL,
  result      TEXT,
  created_at  REAL NOT NULL,
  finished_at REAL
);
CREATE INDEX idx_queue_job    ON queue(job);
CREATE INDEX idx_queue_status ON queue(status);

-- 第 4 版
CREATE TABLE reminders (
  id          TEXT PRIMARY KEY,
  text        TEXT NOT NULL,
  due_at      REAL NOT NULL,
  recur       TEXT,
  status      TEXT NOT NULL DEFAULT 'todo',
  created_at  REAL NOT NULL,
  done_at     REAL,
  notified_at REAL
);

-- 第 5 版
CREATE TABLE vault_keys (
  id         INTEGER PRIMARY KEY CHECK (id = 1),
  record     TEXT NOT NULL,
  prev       TEXT,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE vault_items (
  id          TEXT PRIMARY KEY,
  label       TEXT NOT NULL,
  wrap        TEXT NOT NULL,
  wrapped_dek TEXT NOT NULL,
  ct          TEXT NOT NULL,
  created_at  REAL NOT NULL,
  updated_at  REAL NOT NULL
);
```

索引只有上面三个显式的，加上主键和 `UNIQUE` 约束自带的（`items.source_key`、`tokens.sha`）。没有外键约束。所有时间是 Unix 时间戳（秒，浮点）。

### 5.2 每列含义

**`items`**

| 列 | 含义 |
|---|---|
| `id` | 条目 ID，10 位十六进制（第 6 节） |
| `source_key` | 来源标识，唯一（第 6 节） |
| `content_sha` | 原件内容的 `sha256`；还没取到内容时是 `""`；备忘是文字的哈希；网址文档是 `""`。`by_sha` 用它做“内容相同”的去重（只看 `archived` 和 `review`） |
| `kind` | 来源类型，同 frontmatter 的 `source_type`；没走到转换就失败的是 `"?"`，抓取失败的按预判写 `web` 或 `repo` |
| `status` | 见第 4 节 |
| `category` | 分类；被拦下的是 `NULL` |
| `privacy` | `external` / `local` / `NULL`。后台和接口用它决定没有私密权限的令牌能不能看 |
| `title` | 标题 |
| `doc_path` | 文档文件相对知识库目录的路径（`raw_mds/…` 或 `review/…`）；没有文档时 `NULL` |
| `reasons` | 待确认的原因和转换器的备注，用 `；` 连接 |
| `error` | 失败原因。处理中途抛异常的记 `<异常类名>: <信息>`，截到 300 字（`pipeline._process_guarded`）；抓取被限制、原文已不存在、需要视觉模型这些原样记。〔T6c〕没有单独的“失败种类”列，也不为此改表：因为当天外部模型调用次数用完而失败的，`error` 以 `quota: ` 开头，中心机靠这个前缀在日期变了之后把它们重新排队；界面显示时去掉前缀 |
| `added_at` | 第一次出现的时间；`upsert` 时保留 |
| `updated_at` | 最近一次 `upsert` 的时间。`set_fields` 不动它 |
| `simhash` | 清洁正文的相似度指纹，16 位十六进制；正文不到 400 字时是 `""`；`NULL` 表示还没算（老数据，或 `edit_item` 改过正文后清掉），`pipeline.near_duplicate` 用到时补算 |
| `checked_at` | 上次检查这个网页有没有更新的时间（`refresh`）；入库时网址类的写当前时间 |
| `later` | 待看标记（4.3） |
| `device` | 提交它的令牌名；命令行入库的是 `NULL`。被拦下的内容只有提交者和管理员能处理（`server.App.release`） |

注意 `upsert` 是 `INSERT OR REPLACE` 整行替换：调用方没给的列会被置成 `NULL`（`added_at` `simhash` `checked_at` `later` `device` 例外，会沿用旧值）。〔T80〕“读旧值、写新行”在一个 `BEGIN IMMEDIATE` 事务里。只改几列的用 `Store.patch(id, **列)`：别的列不动，`updated_at` 记成现在，没有这一行时返回 `False`；能改的列是 `status category privacy title doc_path reasons error content_sha kind simhash checked_at later device`。管理操作（丢弃、删除、挪分类、改标题、确认入库、从回收站放回、仓库失效）都用它——以前写成 `store.upsert(**{**dict(r), …})`，读出这一行和写回去之间别处改的列（比如 `kb recent --done` 标的已读）会被旧值盖掉。

**`meta`**：键值对，值是字符串（多为 JSON）。

| 键 | 值 | 谁写 |
|---|---|---|
| `last_sync` | `{"at": 时间戳, "rc": 退出码}` | `__main__.cmd_sync` |
| `last_publish` | `{"at", "commit", "docs"}` | `mirror.publish` |
| `last_backup` | `{"at", "file", "size"}`；〔T6d〕加 `"verified": true/false` 和 `"problems": n`（验证时发现了几个问题；`--no-verify` 时两个都不写） | `backup.create` |
| `last_web_refresh` | 时间戳的字符串 | `refresh.run` |
| `list:<清单文件的绝对路径>` | 该文件上次处理时的修改时间 | `__main__._watch_one`（`kb watch` 判断清单有没有改动） |

0.4、0.5 的任务加的键（`tag_aliases`、`category_suggestions`、`tags_not_dup`、`tags_checked_at`、`tags_check`、`pending_origin`、`llm_usage`、`quota_retry_day`）见 7.1；0.6 加的 `idem` 见 8.4。

**`tokens`**：`name` 设备名（主键）；`sha` 令牌明文的 `sha256`；`scope` 是 `read` / `write` / `admin`；`allow_private` 0 / 1；`last_used` 每次凭令牌认证时更新（`Authorization: Bearer` 的请求和网页登录，`store.token_by_sha`）；凭登录会话的请求不更新它。

**`sessions`**：`sha` 会话 ID 的 `sha256`；`token_name` 对应的令牌名（查询时 JOIN `tokens`，令牌被吊销则会话失效）；`expires_at` = 创建时间 + `[serve] session_days`。每次新建会话时顺手删过期的。

**`queue`**：

| 列 | 含义 |
|---|---|
| `id` | 自增，任务按它的顺序做 |
| `job` | 任务号，12 位十六进制；一次提交的多个来源共用一个 |
| `kind` | `add` `linkinfo` `sync` `publish` `refresh` `backup`。`linkinfo` 是给一条刚存的网址补写简介和标签（`quick.enrich_link`） |
| `source` | `add`：网址或上传文件的路径；`linkinfo`：那条网址；其余等于 `kind` |
| `label` | 给人看的名字 |
| `opts` | JSON：`add` 是 `_base_options` 的结果（`category tags private trust no_llm dry_run force note excerpt code_normalized later bookmark describe origin_url origin_title topic`）加 `device`（提交的令牌名）和可选的 `prefetched_file`；后台“重试”排的 `add` 只有 `{private, force}`（`webadmin.retry_item`）。`linkinfo` 是 `quick.save_links` 返回的那条新链接（`doc url title note description tags excerpt`）。`refresh` 是 `{}`（GitHub 项目）或 `{"type": "web"}`；执行时还认 `full older_than limit`。其余是 `{}` |
| `device` | 提交的令牌名 |
| `status` | `queued` `running` `done` `failed` |
| `result` | JSON：`add`、`linkinfo` 是 `{"results": [...], "total": n}`，`add` 处理过程中不断更新；`sync`、`refresh` 是 `{"rc": …}`；`publish`、`backup` 是 `{"rc": …, "message": …}`；抛异常的是 `{"error": …}` |
| `finished_at` | 完成时间；完成超过 30 天的行在服务启动时删掉 |

**`reminders`**：`text` 去掉时间词之后的内容（最多 500 字）；`due_at` 到期时间；`recur` 是 `""` `daily` `weekdays` `weekly` `monthly:<几号>` `yearly`；`status` 是 `todo` / `done`；`done_at` 完成时间；`notified_at` 推送成功的时间（0.6.0 起：失败的过 1 分钟、5 分钟再试，三次都失败才记下并放弃；改期或推迟时清空）。

**`vault_keys`**：只有一行（`id = 1`）。`record` 是 JSON：`{v: 1, auth_hash, kdf, wrapped_ak, rc_kdf, wrapped_ak_rc, pubkey, wrapped_sk}`（`vault._record`）；`prev` 是上一份 `record`（换主密码时留底）。

**`vault_items`**：`label` 明文标签（最多 200 字）；`wrap` 是 `ak`（用账户密钥包数据密钥）或 `seal`（用公钥封闭盒）；`wrapped_dek`、`ct` 是 Base64 密文（`ct` 最多 400 000 字符）。

### 5.3 迁移机制

`kb/store.py: Store._migrate`，每次打开状态库时执行：

1. 读 `PRAGMA user_version`。`0` = 新库，或第 1 版之前建的库。
2. 比代码认识的版本（`SCHEMA_VERSION`）新 → 报错退出，提示先升级 kb。相等 → 结束。
3. 库里已经有 `items` 表（即有数据）时，先用 SQLite 在线备份另存为 `<状态库文件名>.bak-v<max(旧版本, 1)>`，如 `.kb/state.db.bak-v3`；同名文件已存在则不覆盖。
4. 执行 `SCHEMA`（全是 `CREATE … IF NOT EXISTS`）。
5. 对每个高于当前版本的 `(目标版本, [SQL…])`：`BEGIN IMMEDIATE` → 再读一次版本（另一个进程可能刚升完）→ 逐条执行，`ALTER TABLE … ADD COLUMN` 之前先查这一列在不在（上次做到一半也能续上）→ `PRAGMA user_version = 目标版本` → `COMMIT`。出错则 `ROLLBACK` 并报错退出，提示备份文件的位置。

规则：`MIGRATIONS` 只增不改；每一项是一个版本号加一组 SQL。确认升级没问题后，备份文件可以手工删。

### 5.4 版本历史

当前是**第 6 版**（`SCHEMA_VERSION = MIGRATIONS[-1][0]`）。第 6 版是 0.4 的 T0 加的；T2–T14 不再改表。从 0.3.0（第 5 版）升级时迁移一次，旧库另存为 `.kb/state.db.bak-v5`；0.3.0 的程序打不开第 6 版的库。

| 版本 | 内容 |
|---|---|
| 1 | `SCHEMA`：`items`、`meta`、`tokens`、`sessions`、`queue` 及三个索引 |
| 2 | `items.simhash`（相似度指纹）、`items.checked_at`（上次检查网页更新的时间） |
| 3 | `items.later`（待看标记） |
| 4 | `reminders` 表 |
| 5 | `vault_keys`、`vault_items` 表 |
| 6 | `items.device`（提交它的令牌名），用来判断谁能处理被拦下的内容（0.4 的 T0） |

---

## 6. ID 和来源标识

### 6.1 各种 ID 怎么生成

| 对象 | 规则 | 性质 | 来源 |
|---|---|---|---|
| 条目 / 文档 ID | `sha256(source_key)` 十六进制前 10 位 | 确定：同一来源永远同一个 ID | `pipeline._process_source` |
| 备忘 ID | `sha256(备忘文字)` 前 10 位（文字先把 `\r\n` 换成 `\n` 并去掉首尾空白） | 确定：内容相同只存一篇 | `quick.save_memo` |
| “网址”文档 ID | `sha256("links:" + 主题)` 前 10 位 | 确定：一个主题一篇 | `quick.save_links` |
| 清单索引页 ID | `sha256("collection:" + 清单主题)` 前 10 位。只写在文件头部，**状态库里没有这一行** | 确定 | `__main__.write_collection` |
| 保险箱条目 ID | 5 个随机字节的十六进制（10 位），**由客户端生成**；服务端只校验格式 `[0-9a-f]{10}` 和不重复。它参与加密的附加数据（`item:<id>`、`dek:<id>`），所以密文不能挪到别的条目上 | 随机 | `vault.new_id`、`kb/web/vault.js: newId`、`vault.put` |
| 提醒 ID | `uuid4().hex` 前 8 位 | 随机 | `store.reminder_add` |
| 任务号（`queue.job`） | `uuid4().hex` 前 12 位；网页也可以自己给一个 12 位十六进制（`app.js` 用 6 个随机字节） | 随机 | `server.App.add, enqueue` |
| 队列行号（`queue.id`） | SQLite 自增 | 递增 | — |
| 访问令牌 | `"kb_" + secrets.token_urlsafe(32)`；库里只存 `sha256` | 随机 | `server.new_token` |
| 会话 ID | `secrets.token_urlsafe(32)`；库里只存 `sha256` | 随机 | `server.App.login` |

接口和命令行接受 4 到 10 位的 ID 前缀（`store.find_prefix`）；匹配到多条时报错要求写全。

文件名里的 ID：

| 文件 | 命名 |
|---|---|
| 原件 | `sources/<content_sha256 前 16 位><扩展名>` |
| 文档 | `<slugify(标题)>-<ID 前 6 位>.md`。`slugify`：非单词字符换成 `-`、转小写、最多 60 字、空则 `doc`（汉字保留） |
| 备忘 | `<YYYYMMDD>-<slugify(标题) 前 30 字>-<ID 前 6 位>.md` |
| 扩展送来的页面 | `.kb/uploads/<令牌名>/page-<sha256(网址 + 内容) 前 16 位>.html` |
| 备份 | `kb-backup-<YYYYMMDD-HHMMSS>.tar.gz` |

标题变了文件名跟着变：重新处理时旧路径的文件会被删掉（`_process_source`）；`edit_item` 改标题**不**改文件名。

### 6.2 `source_key` 的各种形式

| 形式 | 例子 | 何时 | 规范化 |
|---|---|---|---|
| `file:<绝对路径>` | `file:/home/me/notes/a.md` | 本地文件、上传的文件（路径在 `.kb/uploads/<令牌名>/` 下） | `Path.resolve()` |
| 网址 | `https://example.com/post?id=3` | 网页 | `convert.canonical_url`：协议和主机名转小写，去掉路径末尾的 `/`，去掉锚点，去掉跟踪参数（`utm_*` `fbclid` `gclid` `spm` `from` `share_token` `mc_cid` `mc_eid`） |
| GitHub 仓库 | `https://github.com/owner/repo`、`https://github.com/owner/repo/tree/<ref>/<子目录>` | 仓库地址 | `github.canonical`：`owner` 和 `repo` 转小写，去掉 `.git` 和多余的路径 |
| 网址 + `#sel-<10 位十六进制>` | `https://example.com/post#sel-3c9a1f0b7e` | 网页上选中的一段（节选） | 后缀是送来内容的 `sha256` 前 10 位：同一页可以存多段，同一段重复保存只有一篇（`pipeline.source_key`，`EXCERPT_MARK`） |
| `memo:<ID>` | `memo:9f2c41a7d0` | 备忘 | — |
| `links:<主题>` | `links:前端工具` | “网址”文档，主题最多 60 字，没给时是 `未分组` | — |

`linklist.source_key` 对网址用的是同一套规范化，所以清单里的链接和单独添加的同一个网址是同一条。

文件来源的 ID 取决于**路径**而不是内容：同一个文件换个位置是另一个 ID，但会被 `by_sha` 判为 `duplicate`；同一路径内容变了是同一条目的更新。

---

## 7. 0.4、0.5 加的存储〔T6c、T6d、T7–T10，已实现〕

原则：能用 `meta` 表的 JSON 存就不加表。**状态库是第 6 版（T0 加了 `items.device`），T2–T14 不再改表。**

### 7.1 用 `meta` 存的东西

| 键 | 值的形状 | 谁写 | 谁读 | 任务 |
|---|---|---|---|---|
| `tag_aliases` | `{"<alias_key(别名)>": "<规范写法>", …}`，如 `{"k8s": "Kubernetes", "js": "JavaScript"}`。键是 NFKC + 小写 + 空白压成一个；值保留大小写 | `kb tags merge`（`alias=True` 时）、`kb tags alias`、后台“标签”页；`DELETE /v1/admin/tags/alias` 删其中一项 | `tags.load_index(cfg, store)` 归一化时查三张表，优先级：`kb.toml` 的 `[tags.aliases]` > 这个键 > 内置表（`docs/04-PIPELINE.md` 6.4） | T7、T8 |
| `tags_not_dup` | 用户点过“不是重复”的标签对：`[["<key a>", "<key b>"], …]`，每对按字典序排好 | `tags.not_dup(cfg, store, a, b)`（`POST /v1/admin/tags/notdup`） | `tags.check`：这些对不再报为重复 | T8 |
| `tags_checked_at` | 上次体检的时间戳（字符串） | `tags.record_check`：`App._housekeeping` 的每月体检（`tags.monthly_check`）、`kb tags check`、能看私密文档的令牌在后台读体检（`GET /v1/admin/tags/check`，T47）。只记看过整个库的体检 | `tags.monthly_check`：满 30 天才再跑 | T8 |
| `tags_check` | 上次体检的摘要 `{"duplicates": n, "singletons": n, "at": 时间戳}` | 同上 | 后台概览（`overview.tags_check`）、`kb doctor` 的提示 | T8 |
| `category_suggestions` | `[{"name": "<分类名，符合 [a-z][a-z0-9_-]{1,30}>", "description": "<模型给的一句说明>", "count": 3, "ignored_count": 0, "first_at": 时间戳, "last_at": 时间戳, "examples": ["<条目 ID>", …最多 5 个], "status": "open" 或 "ignored"}]`，最多留 50 项。时间是纪元秒 | `pipeline._process_source`：文档落进 `_unsorted` 进待确认、且模型给了一个合规则的新分类名时记一次（名字先转小写，不合规则的忽略） | 后台“分类”页。采纳走现有的 `PUT /v1/admin/settings` 新增分类，服务器把同名建议去掉；忽略把 `status` 改成 `ignored` 并记 `ignored_count = count`；之后要 `count - ignored_count >= 5` 才再出现；`restore` 把状态改回 `open`（`docs/04-PIPELINE.md` 6.8） | T9 |
| `later_done` | 〔T95〕`{"<条目 ID>": 标成已读的时间戳, …}`，只留最近 400 天的 | `Store.set_later`（`POST /v1/items/<id>/edit` 的 `later`、`kb recent --done`） | `review.review`（“这段时间看完几条”） | T95 |
| `remind_base` | 〔T95〕`{"<提醒 ID>": 推迟之前原定的时间戳, …}`：只有被推迟过、还没完成这一期的重复提醒在里面 | `remind.act`（推迟时记，完成、改时间、删除时清） | `remind.act`（完成时从它算下一次） | T95 |
| `pending_origin` | `{"<条目 ID>": ["<来源页面网址>", "<来源页面标题>"], …}`，最多 200 条，满了去掉最早的 | `pipeline.process_source`（包在 `_process_source` 外面的那一层）：请求里带了 `origin_url`、而这次结果不是 `archived` `review` `unchanged` `duplicate`（失败、被拦下、私密未处理等）时 | 重试时参数里没有来源页面就从这里取；结果是上面那四种之一、或条目删除（`manage.remove_item`）后清掉 | T10 |
| `llm_usage` | `{"2026-12-07": {"external": {"calls": 31, "in": 120345, "out": 8231}, "local": {"calls": 4, "in": 9000, "out": 700}}, …}`。按中心机本地日期，只留最近 90 天；`in`、`out` 是接口返回的输入、输出 token 数，接口没给就只加 `calls`。不记内容，不记是哪篇文档 | `usage.record`（每次模型调用结束；`cmd_sync` 把流程卡工具报告里的 `llm` 记到当天） | `usage.today / days / over_limit`、`GET /v1/admin/stats`、`kb status` | T6c |
| `quota_retry_day` | 日期字符串，如 `"2026-12-08"`：这一天已经把因上限失败的条目重新排过队了（一天只做一次） | `App._housekeeping` | 同左 | T6c |

“最近改过的几篇作为示例写进提示词”不另存：从标签索引里取 `tags_by: user` 的文档，按 `tags_at` 从新到旧取（`docs/04-PIPELINE.md` 6.6）。

为什么不建表：

1. **量小**。个人库的别名是几十到几百条，分类建议几条到几十条。每次都是整份读、整份写，没有按列查询、排序、分页的需要，表和索引带不来好处。
2. **不用再迁移**。T0 已经升过一次第 6 版；后面的功能只加 `meta` 键，库的版本不变，旧代码也不读这些键。
3. **已有先例**。`last_sync`、`last_publish`、`last_backup` 都是这样存的；`Store.meta_get / meta_set` 现成可用，`meta` 表随状态库进备份。
4. **并发够用**。“读 → 改 → 写回”本身不是原子的，所以先读后写的键要么用 `Store.meta_update(k, fn)`（在一个 `BEGIN IMMEDIATE` 事务里读、改、写，跨进程也不丢更新；`llm_usage`、`category_suggestions` 用它，T55），要么写入方都在写锁里（`manage.write_lock`：入库、`kb edit`；`kb tags merge`、`kb tags alias`、“不是重复”也要拿写入锁），同一时间只有一个写者。新加的键必须二选一。

标签的使用次数**不落库**：事实来源是各文档头部的 `tags`。`kb/tags.py` 扫 `raw_mds/**/*.md` 的头部来统计（`read_frontmatter` 读整个文件，只解析头部），结果缓存在 `.kb/tags.json`（1.2），按文件的修改时间和大小判断要不要重读；入库、编辑、合并后相应的项自然失效。

### 7.2 `kb.toml` 新增的段〔T7〕

以 `docs/04-PIPELINE.md` 6.4 为准：

```toml
[tags]
max_candidates = 40          # 交给模型的已有标签最多多少个
stop = []                    # 追加的停用词：模型给出这些词时丢弃
case_sensitive = []          # 追加区分大小写的写法（T34）

[tags.aliases]               # 别名 = 规范写法。左边不分大小写；右边原样使用，大小写以这里写的为准
"k8s" = "Kubernetes"
"pg" = "PostgreSQL"
```

`config.DEFAULTS` 加 `"tags": {"max_candidates": 40, "stop": [], "aliases": {}, "case_sensitive": []}`（`case_sensitive` 是 T34 加的：追加区分大小写的写法，见 `docs/04-PIPELINE.md` 6.4；不是一组字符串时 `Config` 初始化就报错）。别名成环时 `Config` 初始化报 `KBError` 并点出是哪几个键。后台不提供改 `[tags.aliases]` 的界面，`tags` 也不纳入 `.kb/settings.json` 的覆盖范围：后台的合并结果进 `meta.tag_aliases`，手工维护的写 `kb.toml`，各管各的。

`[paths]` 加 `versions = "versions"`〔T6〕。

### 7.3 frontmatter 和文件

见 3.5（`code_promoted` `extract_file` `edited_at` `revisions` `user_tags` `tags_by` `tags_at` `origin_url` `origin_title`、网址行的简介和标签）、3.3（`body_sha256`）和 1.4（`sources/<sha16>.extract.md`、`.cards/`、`versions/<id>/`）。这些都是文件层面的改动，不涉及状态库。

### 7.4 备注：以后数据量大了再考虑表（0.4 不采用）

**0.4 不建这两张表**，别名和分类建议就按 7.1 存在 `meta` 里（`docs/00-PLAN.md` 第 7 节）。只有出现下面的需求才值得做：要按别名反查、要给每次合并留审计记录、分类建议要支持多端并发处理。那时加**第 7 版**迁移（第 6 版已经被 T0 用掉），并把 `meta` 里的数据搬过去：

```sql
-- MIGRATIONS 追加：(7, [...])
CREATE TABLE IF NOT EXISTS tag_aliases (
  alias      TEXT PRIMARY KEY,          -- 归一化后的别名
  tag        TEXT NOT NULL,             -- 规范写法
  source     TEXT NOT NULL,             -- 'merge'（合并时记下的）| 'manual'
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tag_aliases_tag ON tag_aliases(tag);

CREATE TABLE IF NOT EXISTS category_suggestions (
  name       TEXT PRIMARY KEY,          -- 模型想要的分类名
  count      INTEGER NOT NULL DEFAULT 1,
  examples   TEXT NOT NULL,             -- JSON：条目 ID 列表
  status     TEXT NOT NULL DEFAULT 'open',   -- open | accepted | ignored
  first_at   REAL NOT NULL,
  last_at    REAL NOT NULL
);
```

0.4 不走这条路。

---

## 8. 0.6 新增的存储〔T16–T23，已实现〕

原则不变：能用 `meta` 和文件解决的不加表。**状态库仍是第 6 版，0.6 不改表、不加状态值。**

### 8.1 目录

```
.kb/
├─ tags.json            头部索引缓存，升到第 2 版（8.3）。派生数据，不进备份
├─ tags.json.log        头部索引缓存之后追加的改动（T81）。派生数据，不进备份
└─ trash/               回收站〔T20〕。进备份；不进 Git 镜像，不进 QMD 索引
   └─ <条目 ID>/
      ├─ info.json      这条是什么、从哪删的、什么时候删的（8.2）
      ├─ doc.md         被删的文档文件（清洁正文，带 frontmatter），原样移动过来
      └─ versions/      这篇的正文旧版，从 versions/<id>/ 整个移动过来（没有旧版就没有这个目录）
```

### 8.2 `.kb/trash/<id>/info.json`

```json
{"id": "a81c3e77b0", "title": "reviewdog/reviewdog", "kind": "repo", "category": "dev", "privacy": "external",
 "was": "archived", "doc_path": "raw_mds/dev/reviewdog-a81c3e.md", "later": 0,
 "source": "github.com/reviewdog/reviewdog", "deleted_at": 1796712000.0, "by": "张的 MacBook", "bytes": 20480}
```

| 字段 | 说明 |
|---|---|
| `was` | 删除前的状态：`archived`、`review` 或 `blocked_sensitive`。放回去时据此决定回到哪里 |
| `doc_path` | 删除前文档的相对路径 |
| `later` | 删除前的待看标记（0、1、2）。放回时 0 存成空（T91） |
| `reasons` | 删除前“要人看的原因”（T91 起记；老的记录没有这一项，放回时用状态库里的） |
| `source` | 给列表显示用：文件只留文件名，网址去掉协议 |
| `by` | 发起删除的令牌名；命令行是 `cli` |
| `bytes` | 这个目录的总大小，放进去时算一次 |

**T20 已实现。** 一条记录在不在回收站，只看这个文件在不在。状态库里它仍然是 `removed` 或 `rejected`（4.1 的含义不变），所以现有的全部逻辑——清单再次导入时跳过、列表里不出现、检索不到——不用改。

4.2 的流转图加一条边：`removed` / `rejected` ── `restore`（回收站里有）──► `archived`、`review` 或 `blocked_sensitive`（按 `was`；原来已入库而分类没了的回到 `review`）。

### 8.3 `.kb/tags.json` 第 2 版（头部索引）〔T18〕

```json
{"version": 2, "files": {"raw_mds/dev/uv-9c1f0a.md": {
   "mtime_ns": 1796700000000000000, "size": 18231, "tagged": true,
   "id": "9c1f0a2b7d", "title": "astral-sh/uv", "category": "dev", "privacy": "external",
   "tags": ["python", "包管理"], "tags_by": "", "tags_at": "",
   "source_type": "repo", "source_url": "https://github.com/astral-sh/uv", "captured_at": "2026-03-02", "updated_at": "2026-12-06",
   "trust": "external", "repo": "astral-sh/uv", "stars": 74200, "language": "Rust", "pushed_at": "2026-12-06",
   "archived": false, "stale": false, "refreshed_at": "2026-12-06", "note": "", "repo_description": "…", "site": "", "author": ""}}}
```

和第 1 版的差别：范围扩大到 `raw_mds/` 下全部文档（`_links`、`_collections` 的 `tagged` 为假，不计入标签统计）；多了 `tagged` 和从 `source_type` 起的那些字段。

**T18 已实现，和上面不同的一点**：文件里的 `version` 没有变，仍然是 2——0.5 的标签缓存已经是 2 了（`tests/test_tags.py` 里有断言，按约定不改）。判断“旧缓存”靠的是文件项里有没有 `tagged` 这个键：没有就重读那一个文件，所以 0.5 的缓存第一次用时会全部重读一遍，效果和“整份重建”一样。`site`、`author` 是实现时多记的（T19 的“同一来源”要用）。镜像客户端上每项还多一个 `ov`：这篇在 `mirror.json` 的 `heads` 里那一份的摘要（T37），它变了就重读这一篇。

### 8.4 `meta` 新增的键

| 键 | 值的形状 | 谁写 | 谁读 | 任务 |
|---|---|---|---|---|
| `idem` | `{"<令牌名>:<键>": {"at": 纪元秒, "path": "/v1/reminders", "status": 200, "body": {…}}}`，最多 200 项、最久 24 小时 | `App` 处理带 `Idempotency-Key` 的三个接口时，在写入锁里 | 同左 | T22 |

提醒推送的重试次数**不落库**（进程内的表，04 的 10.2）。回顾、相关、排行、网址逐条查找都不存任何东西。

### 8.5 `kb.toml` 新增

```toml
[trash]
keep_days = 30        # 删除的内容在回收站里留几天；0 = 不用回收站，删除就是直接删
```

`[privacy] scan_rules` 的可选值加 `conn_string`、`credential`；不写 `scan_rules` 时用新的默认集合（04 的 10.3）。已经显式写了 `scan_rules` 的旧配置不会自动得到这两条——`kb doctor` 提示一行“敏感信息检查：kb.toml 的 scan_rules 里没有 conn_string（连接串）、credential（账号密码），这两类是 0.6 新增的……”（只列缺的；`[privacy] scan` 关着时不提示）。

模板 `kb/templates/kb.toml` 加 `[trash]` 段和注释。

### 8.6 备份清单

`manifest.paths` 加 `trash`（`.kb/trash` 的相对路径）；格式版本不变（旧程序恢复新备份时只是不认识这一项，文件照样解出来）。`kb restore` 恢复后回收站里的东西仍按各自的 `deleted_at` 到期。
