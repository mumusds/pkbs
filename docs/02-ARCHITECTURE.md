# pkbs 架构

用途：说明 pkbs 由哪些进程和模块组成、它们怎么配合；读者是要改这份代码的开发者（含 AI 开发者）。
有冲突时以 `docs/00-PLAN.md` 为准；本文的事实来自代码，关键处标了来源（`文件: 函数或常量`）。

标记约定：没有特别标注的都是**已实现**；标 **〔T<n>〕** 的是 `docs/10-WORKPACKAGES.md` 里的任务：T0–T6d 在 0.4.0 里实现，T7–T13 在 0.5.0 里实现，T15–T23 在 0.6.0 里实现，T25–T29 在 0.7.0 里，之后的在 `main` 上（见 `README.md` 各版的说明），**现在都已实现**。

---

## 1. 部件图

### 1.1 总览

```
                       ┌──────────────────────────── 中心机（一个知识库目录）────────────────────────────┐
 浏览器网页 ──HTTP──►  │  kb serve（一个 Python 进程，kb/server.py）                                      │
 (kb/web/, Cookie)     │   ├─ HTTP 线程：ThreadingHTTPServer，每个请求一个线程                             │
 手机 PWA / 分享 ────► │   │    /  /app.js …静态页   /share   /v1/*   /v1/admin/*   /mcp                  │
 浏览器扩展 ──Bearer─► │   ├─ kb-queue 线程：入库队列（add / refresh / backup 任务）＋ 每小时清理、自动备份  │
 (extension/)          │   ├─ kb-sync 线程：队列里的 sync / publish 任务                                   │
 在线客户端 kb ─Bearer►│   ├─ threading.Timer：入库后延时 60 秒的自动同步（每次新建一个定时线程）           │
 Agent（MCP/HTTP）───► │   ├─ kb-remind 线程：每 30 秒检查到期提醒并推送                                   │
                       │   └─ kb-qmd-warm 线程：启动时一次性预热、实测重排序耗时                           │
                       │        │ 子进程                         │ HTTP 127.0.0.1:8182                      │
                       │        ▼                                ▼                                          │
                       │  enrich_md_for_rag.py（生成流程卡）   常驻 QMD：qmd mcp --http（独立进程）          │
                       │  qmd update / qmd embed / qmd search                                               │
                       │        │                                                                           │
                       │  文件：sources/ raw_mds/ review/ rag_ready_mds/ rag_ready_private/ .qmd/            │
                       │        .kb/state.db（SQLite, WAL）  .kb/settings.json  .kb/*.lock                   │
                       │                                                                                    │
                       │  同一目录上还可以同时跑：kb <命令>（命令行）、kb watch（监视文件夹）                 │
                       └───────────────┬────────────────────────────────────────────────────────────────────┘
                                       │ git push（kb publish，只有普通文档）
                                       ▼
                               Git 镜像仓库（裸仓库或私有托管）
                                       │ git clone / fetch（kb pull）
                                       ▼
                       ┌──── 镜像客户端 ────┐        ┌──── 在线客户端 ────┐
                       │ mirror/docs/ + 本机 │        │ 只有 kb.toml 的     │
                       │ .qmd 索引；查询不   │        │ [remote]；所有命令  │
                       │ 经过中心机          │        │ 转发给 kb serve     │
                       └─────────────────────┘        └─────────────────────┘

 Agent 的两条路：
   CLI：按 AGENTS.md 的规则调用 kb find / kb read / kb topics（本机、镜像或转发都一样）
   MCP：kb mcp（标准输入输出，本机子进程）或 kb serve 的 POST /mcp（HTTP，Bearer 令牌）
 外部依赖：外部模型接口（OpenAI 兼容）、本地模型（Ollama 或 OpenAI 兼容）、GitHub API、提醒的推送地址
```

### 1.2 中心机上的线程和进程

| 名称 | 类型 | 谁启动 | 做什么 | 来源 |
|---|---|---|---|---|
| HTTP | `ThreadingHTTPServer`，`daemon_threads = True` | `server.serve` | 静态页、`/share`、`/v1/*`、`/v1/admin/*`、`/mcp`。同步的 `POST /v1/add`（不带 `async`）直接在请求线程里入库 | `kb/server.py: make_handler, serve` |
| `kb-queue` | 线程 | `server.serve` → `App.worker` | 启动时 `queue_reset`（上次没做完的重新排队，删掉 30 天前完成的）；循环取 `kind NOT IN ('sync','publish')` 的任务；空闲超过 1 小时做一次 `_housekeeping`（清理 + 到期自动备份） | `App.worker, _loop(False), _housekeeping` |
| `kb-sync` | 线程 | `App.worker` | 循环取 `kind IN ('sync','publish','backup')` 的任务（后台页面点的“同步”“发布镜像”） | `App._loop(True)`，`store.queue_next(sync=True)` |
| 自动同步 | `threading.Timer` | `App.schedule_sync` | 有文档入库后延时 `[serve] auto_sync_seconds`（默认 60）运行一次 `cmd_sync`；期间再有入库则重新计时。**不经过队列**，但和 `kb-sync` 共用同步锁 | `App.schedule_sync, _sync` |
| `kb-remind` | 线程 | `App.worker` | 每 30 秒调用 `remind.tick`：到期且没推送过的提醒各推一次（没配推送地址时什么也不做） | `App._remind_loop`，`kb/remind.py: tick` |
| `kb-qmd-warm` | 线程（一次性） | `server.serve` | 发一次查询让向量模型加载；实测重排序耗时写进 `.kb/rerank.json` | `kb/qmdd.py: warm, measure_rerank` |
| 常驻 QMD | 独立进程 `qmd mcp --http --port 8182` | `qmdd.start`（`kb serve` 启动时，或 `kb daemon start`） | 只监听 127.0.0.1；`POST /query` 做“关键词 + 向量”检索。进程号记在 `.kb/qmd-daemon.json`，日志 `.kb/qmd-daemon.log`。`kb serve` 只在这次是它自己启动的时候才在退出时停掉它 | `kb/qmdd.py: start, stop, info, query` |
| 流程卡生成 | 子进程 | `cmd_sync` | `python enrich_md_for_rag.py --input-dir raw_mds --output-dir rag_ready_mds --private-output-dir rag_ready_private --prune` | `kb/__main__.py: cmd_sync` |
| `qmd` 命令行 | 子进程 | 多处 | `qmd search`（关键词）、`qmd query`（常驻进程不在时的语义检索）、`qmd update`、`qmd embed`、`qmd collection add/list`、`qmd init` | `kb/search.py: _qmd`、`kb/manage.py: reindex`、`kb/initkb.py`、`kb/mirror.py` |
| `kb doctor` | 子进程 | 后台“系统”页的自检按钮 | `python -m kb --config … doctor [--quick]` | `kb/webadmin.py: action` |

QMD 本身不对外：对外入口只有 `kb serve`，所有请求先校验令牌（`kb/server.py` 模块说明）。

### 1.3 客户端和入口

| 入口 | 认证 | 能做什么 | 代码 |
|---|---|---|---|
| 网页（`kb/web/`） | `POST /v1/session` 用令牌换 HttpOnly 会话 Cookie；修改请求必须带 `X-KB-Request: 1` 且同源 | 查找、添加、斜杠命令、阅读和编辑、提醒、保险箱存入；admin 令牌能进后台 | `kb/web/app.js`，`server.py: Handler._auth` |
| 手机 PWA / 系统分享 | 同上 | `manifest.webmanifest` 的 `share_target` → `POST /share`；`sw.js` 接住后转交页面，服务端兜底只做 303 跳转并预填，不写入任何东西 | `kb/web/sw.js`，`server.py: Handler._share` |
| 浏览器扩展（`extension/`，Chromium MV3 和 Firefox） | `Authorization: Bearer <令牌>`，令牌存 `chrome.storage.local` | 存整页（发送渲染后的 HTML）、存选中的部分、存为网址、存图片；右键菜单、快捷键、调出输入框小窗口；保险箱页面（建、解锁、查看、改密码） | `extension/lib.js: KB.capture`，`popup.js`，`background.js`，`vaultpage.js` |
| 在线客户端 `kb` | Bearer，令牌在环境变量（默认 `KB_TOKEN`） | `find read topics add status memo link recent remind vault mcp doctor` 转发；其余命令拒绝 | `kb/client.py`，`kb/__main__.py: main` |
| 镜像客户端 `kb` | 不需要（Git 凭据自管） | `find read topics` 查本机副本；`pull daemon doctor mcp`；配了 `[remote]` 时 `--hub`、`--private`、`add` 等交给中心机 | `kb/mirror.py: pull, maybe_pull`，`__main__.py: via_hub` |
| Agent：CLI | 同所在机器的 `kb` | `kb find / read / topics`（规则在 `AGENTS.md`） | `AGENTS.md` |
| Agent：MCP（stdio） | 同所在机器的 `kb`；私密要 `--allow-private` | 四个只读工具 `kb_topics` `kb_find` `kb_read` `kb_related` | `kb/mcp.py: serve_stdio, local_backend` |
| Agent：MCP（HTTP） | Bearer；私密要带私密权限的令牌 | 同上；每个请求一条或一组 JSON-RPC，不保持会话，只接受 POST | `server.py: Handler._mcp`，`kb/mcp.py: handle` |

令牌三级权限 `read < write < admin`（`server.py: RANK`），另有独立的 `allow_private` 位。提醒和保险箱要 `write`，所以只读令牌（通常给 Agent）碰不到。

---

## 2. 部署形态

### 2.1 三种部署形态（`docs/DEPLOY.md` 第 0 节）

| 形态 | 中心机 | 其他设备怎么连 | 说明 |
|---|---|---|---|
| 只有一台电脑 | 这台电脑 | 不需要 | 可以不跑 `kb serve`，只用命令行；想用网页就 `kb serve`（默认只监听 127.0.0.1）。语义检索加速用 `kb daemon start` |
| 家里一台常开的机器 | 家里那台 | Tailscale / WireGuard 地址 | `[serve] host` 改成内网地址；保险箱和 PWA 安装需要 HTTPS（`tailscale serve` 或 Caddy） |
| 云服务器 | 云服务器 | 域名 + HTTPS 反向代理，或 Tailscale | 反向代理后设 `[serve] trust_proxy = true`；本地模型可以放在家里的机器上，`[llm.local] base_url` 指过去（地址必须是本机、内网或 Tailscale，`kb/llm.py: host_is_own`） |

代码按 `kb.toml` 判断一台机器的角色（`kb/config.py: Config.remote, Config.mirror`）：两者都没配就是完整的知识库（单机或中心机）。

### 2.2 多机的两种模式

| | 在线查询（默认） | Git 镜像 |
|---|---|---|
| 客户端 `kb.toml` | 只有 `[remote] url / token_env` | `[mirror] url / dir / embed / auto_pull_hours`，可同时配 `[remote]` |
| 初始化 | `kb init <目录> --client <地址>` | `kb init <目录> --mirror <仓库> [--client <地址>]` |
| 数据在哪 | 全在中心机 | 普通文档的副本在本机 `mirror/docs/`，本机 `.qmd` 索引 |
| 查询 | 每次请求中心机 `POST /v1/find`、`GET /v1/docs/…` | 查本机；断网可用；查找前距上次拉取超过 `auto_pull_hours`（默认 6）先自动拉一次（`mirror.maybe_pull`） |
| 私密文档 | 令牌带 `allow_private` 且请求里写 `private` | 镜像里没有；`--private` 交给中心机，没配 `[remote]` 时报错 |
| 入库 | 转发 `POST /v1/add` | 配了 `[remote]` 才能入库 |
| 客户端要装 | Python + kb | 另需 Node 22 + QMD + Git；语义检索要下载约 640 MB 向量模型（`kb pull --no-embed` 可跳过） |
| 新内容多久能查到 | 中心机同步完（约 60 秒）即可 | 中心机 `kb sync` 结束自动 `publish`（`[git] auto_push`），客户端下次 `kb pull` |

镜像仓库的内容（`kb/mirror.py: publish`）：`docs/<分类>/<文档>.md`（从 `rag_ready_mds/` 复制，带流程卡）、`mirror.json`（`format`、`collection`、分类表、`ids`：文档 ID → 相对路径；`heads`：每篇的标签、备注、星标数这些常变字段，文档里没有它们，T37）、`README.md`。
跳过：`local_only` 分类、`[git] exclude_categories`、符号链接、头部写着 `privacy: local` 的文件（双重保险）。备忘（`_memo`）也跳过（T0）；`_links`、`_collections` 照旧进镜像。

---

## 3. 模块清单

依赖只列 `kb` 包内的模块；“延迟”表示在函数里才 import。Python 包本身没有第三方硬依赖（`pyproject.toml: dependencies = []`），可选依赖按格式分：`trafilatura`、`markdownify`、`pymupdf4llm`、`markitdown`、`pynacl`。

### 3.1 `kb/` 下的 Python 文件

不写行数（每个任务都在变）。“对外的主要函数”和“依赖”两栏由 `tests/test_docs.py` 对着代码查：名字要在那个模块里找得到，依赖要和 `from . import` 一致（模块顶上导入的在前，函数里才导入的写在“延迟”后面）。改了模块的导入，顺手改这一行。

| 文件 | 职责 | 对外的主要函数 / 常量 | 依赖 |
|---|---|---|---|
| `__init__.py` | 版本号 | `__version__` | — |
| `__main__.py` | 命令行入口：全部子命令的参数解析和分发（`kb --help` 列出；`build_parser` 按用途调七个 `_parser_*`，T82）；客户端转发的分流；来源展开；清单索引页；调用同步 | `main`、`build_parser`、`expand_sources`、`run_batch`、`write_collection`、`cmd_sync`、`cmd_refresh`、`cmd_watch`、`cmd_tags`、`via_hub`、`remote_add`、`LABEL`、`WRITE_CMDS`、`SYNC_CMDS` | `client config convert fetch github linklist manage pipeline search store usage`；延迟 `backup browse doctor evalset fix initkb llm mcp mirror qmdd quick refresh related remind review server stats tags trash vault` |
| `config.py` | 读 `kb.toml`，叠加默认值和 `.kb/settings.json`；镜像模式下改写路径和分类表；新建只有自己能读的目录和文件（T58） | `Config`（`path`、`categories`、`local_only`、`has_local_only`、`llm`、`remote`、`mirror`、`overlay_file`、`save_overlay`）、`find_config`、`DEFAULTS`、`private_dir`、`private_file`、`shared_with_others` | 延迟 `tags` |
| `store.py` | SQLite 状态库：建表、迁移、全部读写 | `Store`（`upsert`、`get`、`by_key`、`by_sha`、`find_prefix`、`list`、`counts`、`items_page`、`set_fields`、`meta_get/set`、`token_*`、`session_*`、`queue_*`、`reminder_*`、`vault_*`、`backup_to`）、`SCHEMA`、`MIGRATIONS`、`SCHEMA_VERSION` | `config` |
| `pipeline.py` | 入库流水线：来源标识、隐私路由、转换、敏感检查、清洗与分类（一次模型调用）、标签归一、把关、归档；四层落盘（原件、抽取层、历史版本、代码块校验）；文档头部的读写 | `process_source`、`Options`、`source_key`、`pick_models`、`private_by_rule`、`split_blocks`、`block_listing`、`save_layers`、`save_version`、`list_versions`、`code_intact`、`render_doc`、`read_frontmatter`、`update_frontmatter`、`write_atomic` | `assets codeblocks config convert fetch github linklist llm search sensitive similar store tags usage` |
| `convert.py` | 各种来源 → Markdown：HTML（trafilatura，缺失时内置提取器；公众号专用提取；代码块、图片和表格先换成占位符再提取）、PDF、Word、图片（视觉模型）、文本、Markdown | `convert_url`、`convert_file`、`html_to_markdown`、`wechat_to_markdown`、`Converted`、`NeedsVision`、`is_url`、`canonical_url`、`decode_bytes` | `codeblocks media` |
| `fetch.py` | 下载网页：按域名限速、识别“被限制/已失效”、代理和备用接口轮换、内网地址防护 | `fetch`、`throttle`、`classify`、`guard_url`、`FetchBlocked`、`FetchGone`、`Forbidden`、`GUARD_INTERNAL` | — |
| `github.py` | GitHub 仓库：API 取信息和 README | `parse_repo_url`、`canonical`、`repo_facts`、`readme`、`status_line` | `fetch` |
| `linklist.py` | 链接清单文件的识别和解析；随手起的文件名不当主题 | `looks_like_list`、`parse`、`source_key`、`LinkList`、`Entry`、`URL_RE`、`LIST_EXT` | `convert github` |
| `llm.py` | 模型接口：OpenAI 兼容和 Ollama 原生；JSON 对话、图片转写；本地地址校验 | `LLM`（`chat_json`、`transcribe_image`、`max_input_chars`、`vision_model`）、`extract_json`、`host_is_own` | — |
| `usage.py` | 模型用量（状态库 `meta.llm_usage`，按天、按外部 / 本地累计）和外部模型的每日上限 | `record`、`check`、`summary`、`status_line`、`over_limit`、`quota_message`、`QuotaExceeded` | `config store` |
| `sensitive.py` | 外发前的敏感信息规则检查、打码、命中内容的指纹（记住处理过的选择）；注入指令的规则检查 | `scan`、`redact`、`fingerprint`、`summarize`、`hint`、`injection_hits`、`DEFAULT_RULES`、`LABELS` | `codeblocks` |
| `codeblocks.py` | 代码块保真：提取之前把网页里的代码容器换成占位符（`freeze`），提取之后换回围栏代码块（`thaw`）；语言判断；站点规则；围栏解析的唯一实现 | `CodeBlock`、`freeze`、`thaw`、`fence`、`iter_fences`、`fenced`、`is_fence`、`hashes`、`detect_language`、`site_rule`、`rules_json` | —（第三方 `lxml`） |
| `media.py` | 网页正文里的图片和表格：提取之前换成占位符，提取之后换回 Markdown（T33） | `freeze`、`thaw`、`image_markdown`、`table_markdown`、`image_src`、`Item` | — |
| `assets.py` | 正文图片存到本地：下载到 `sources/<sha16>.assets/`，对照表 `index.json`；接口按它找文件（T6a） | `localize`、`index`、`image_urls`、`for_text`、`path_for`、`missing_files`、`assets_dir`、`sniff` | `codeblocks config fetch`；延迟 `pipeline` |
| `similar.py` | simhash 指纹、近似重复、两版正文差多少字 | `simhash`、`distance`、`nearest`、`normalize`、`changed_chars` | — |
| `tags.py` | 标签治理：标签索引和头部索引（缓存 `.kb/tags.json`，T81 起加上追加的 `.kb/tags.json.log`，改一篇只重算涉及的标签）、归一化和别名、给模型的候选、体检（疑似重复、只用过一次）、合并、去掉、别名、分类建议 | `load_index`、`head_index`、`TagIndex`、`norm_key`、`alias_key`、`normalize`、`candidates`、`check`、`fill_suggest`、`listing`、`merge`、`remove`、`alias`、`not_dup`、`monthly_check`、`suggest_category`、`BUILTIN_ALIASES`、`CASE_SENSITIVE` | `config`；延迟 `pipeline search` |
| `browse.py` | 开源项目排行、网址逐条查找：只读头部索引和书签行，不走 QMD | `repos`、`links`、`host_of`、`REPO_SORTS` | `config linklist pipeline quick search tags` |
| `related.py` | 库里相关的：五种信号（同一页、这篇提到了它、内容相近、同标签、同站 / 同作者）各一个函数，合并、门槛、排序；不走 QMD、不调模型 | `related`、`resolve`、`format_text`，各信号函数和顶部的分数常量 | `config linklist pipeline search similar tags` |
| `trash.py` | 回收站：删除和丢弃的文档先移到 `.kb/trash/<id>/`，可以原样放回；到期清理；路径检查 | `put`、`restore`、`purge`、`expire`、`entries`、`get`、`stats`、`broken`、`keep_days`、`base` | `config pipeline search` |
| `review.py` | 回顾：一段时间里存了什么、待看、待处理的数，三篇旧收藏（同标签、往年的这一周、按放了多久补齐）和各自的理由；纯统计，不调用模型 | `review`、`resurface`、`by_shared_tags`、`by_anniversary`、`by_age`、`week_of`、`order_key` | `config tags` |
| `quick.py` | 不经过模型的直存：备忘、网址（含浏览器书签文件）、待看标记；网址的简介和标签 | `save_memo`、`save_links`、`links_from_file`、`parse_bookmarks`、`is_bookmark_file`、`describe_jobs`、`enrich_link`、`known_urls`、`Link`、`MEMO_CATEGORY`、`LINKS_CATEGORY` | `config convert linklist pipeline search store tags`；延迟 `fetch sensitive usage` |
| `manage.py` | 管理操作（命令行和后台共用）和跨进程锁（写入、同步两把，加上 `kb serve` 占库的 `serve.lock`）：确认、处理被拦下的、删除（进回收站）、改分类、编辑、历史版本、重新处理 | `write_lock`、`serve_lock`、`lock_holder`、`reindex`、`approve_item`、`release_item`、`remove_item`、`move_item`、`edit_item`、`item_versions`、`reprocess`、`cleanup`、`scrub_collections` | `assets codeblocks config convert pipeline search store trash`；延迟 `linklist tags` |
| `search.py` | 查找和阅读的本机实现；按标签找；标签、备注这些从文档头部现取；查询日志；属性微调排序 | `find`、`read`、`whole_blocks`、`topics`、`tagged`、`format_results`、`format_read`、`log_query`、`qmd_env`、`KBError`、`FRESH_KEYS`、`HIDDEN_TYPES`、`BUILTIN_CATEGORIES` | `config store`；延迟 `assets codeblocks pipeline qmdd tags` |
| `qmdd.py` | 常驻 QMD 的启停、查询、重排序实测 | `start`、`stop`、`info`、`query`、`warm`、`measure_rerank`、`rerank_measured`、`use_rerank` | `config`；延迟 `search` |
| `refresh.py` | `kb refresh --type web`：重抓比较、失效标记 | `run`、`check_one`、`candidates` | `config convert fetch pipeline similar store`；延迟 `sensitive` |
| `server.py` | `kb serve`：认证、限速、`/v1` 接口（管理接口交给 `webadmin`）、队列线程、自动同步、提醒线程、静态页和 CSP。登录之后的接口在路由表 `ROUTES` 里一行一个（`@api("GET", "/v1/me")`），`dispatch` 查表、算 405；运行时的输出走 `logging`（记录器 `kb.serve`，T82） | `serve`、`ROUTES`、`dispatch`、`log`、`App`（`find read recent item status add job enqueue vault reminders writing syncing schedule_sync`）、`make_handler`、`new_token`、`utf8_html`、`task_view`、`RANK`、`STATIC` | `config convert fetch linklist pipeline search store tags trash`；延迟 `__main__ assets backup browse llm manage mcp mirror qmdd quick related remind review sensitive usage vault webadmin` |
| `webadmin.py` | `/v1/admin/*`：概览、条目列表和操作、批量、Agent 的草稿、回收站、标签治理、分类建议、任务、统计、令牌、设置 | `route`、`overview`、`item_detail`、`bulk`、`action`、`retry_item`、`trash_route`、`tags_route`、`suggestions_route`、`settings_get/put`、`tokens_get`、`token_add`、`token_revoke`、`THRESHOLDS` | `config manage pipeline search store tags trash`；延迟 `assets backup evalset llm qmdd remind sensitive server stats usage vault` |
| `client.py` | 在线客户端：把命令变成对中心机的 HTTP 请求 | `call`、`find`、`read`、`add_url`、`add_file` | `config search` |
| `mirror.py` | Git 镜像：中心机导出推送，客户端拉取建索引 | `publish`、`pull`、`maybe_pull`、`ensure_index`、`repo_dir`、`mirror_dir`、`state` | `config search`；延迟 `tags` |
| `backup.py` | 备份、写完自动验证、恢复 | `create`、`verify`、`restore`、`due`、`last`、`backup_dir` | `config search store`；延迟 `manage pipeline vault` |
| `remind.py` | 提醒：中文时间解析、重复规则、推送 | `parse`、`create`、`act`、`listing`、`next_due`、`push`、`tick`、`webhook`、`client_tz` | `config search store` |
| `vault.py` | 保险箱。上半：服务端只做格式校验和密文存取；下半：命令行的加解密（需 PyNaCl） | 服务端 `status init rekey items get put delete`；命令行 `create unlock rewrap new_recovery new_id seal encrypt decrypt pubkey_of fingerprint` | `search store` |
| `mcp.py` | MCP（JSON-RPC 2.0）：四个只读工具 | `handle`、`Backend`、`local_backend`、`serve_stdio`、`INSTRUCTIONS`、`PROTOCOLS` | `search`；延迟 `client config mirror related` |
| `stats.py` | 从 `.kb/queries.jsonl` 算查询统计 | `compute`、`records`、`pairs`、`format_stats` | `config`；延迟 `tags` |
| `evalset.py` | 检索评测集和评测运行 | `load`、`save`、`add`、`suggest`、`run`、`previous`、`format_report` | `config search stats`；延迟 `tags` |
| `doctor.py` | 自检：模型、上下文是否被截断、识图、目录和索引、四层落盘、镜像、常驻 QMD、标签体检和备份的提醒、状态目录和备份目录的权限、推送地址（T58） | `run`、`check_model`、`check_library`、`check_layers`、`check_sharing`、`check_mirror`、`check_private`、`check_push` | `config llm pipeline`；延迟 `assets backup client codeblocks convert fix manage mirror qmdd remind search sensitive store tags trash` |
| `fix.py` | 〔T67、T80〕`kb doctor --fix`：把状态目录和备份包收紧到只给属主；把旧写法的拦下原因（密码露前 4 后 2）换成新写法；文档文件和状态库对账，能修的修（以头部为准补状态库，私密两边不一样取私密），修不了的列出来 | `run`、`fix_perms`、`fix_reasons`、`remask`、`audit`、`fix_records`、`Issue`、`HINT` | `config sensitive store`；延迟 `backup convert github manage pipeline tags` |
| `initkb.py` | `kb init`：建目录、复制模板、建 QMD 集合、生成管理令牌；客户端和镜像模式的初始化 | `run`、`DIRS`、`GITIGNORE`、`CLIENT_TOML`、`MIRROR_TOML` | 延迟 `config mirror search server store` |

`kb/templates/`（随安装包发布，`kb init` 从这里复制）：`kb.toml`、`AGENTS.md`、`CLAUDE.md`、`tools/enrich_md_for_rag.py`、`.claude/skills/kb-contribute/SKILL.md`。这里是唯一的一份，直接改（0.6.0 之后仓库根目录不再放同名文件；示例文档和评测样例在 `examples/kb/`）。`cmd_sync` 优先用 `kb/templates/tools/` 里的那份脚本。

### 3.2 `kb/web/`

| 文件 | 内容 |
|---|---|
| `index.html` | 外壳：`<div id="app">`、`<div id="toasts">`、`<script src="/rules.js" defer>`、`<script src="/app.js" defer>`。没有内联脚本和样式 |
| `rules.js`（T15） | 规则函数：斜杠命令表（`CMDS`）和匹配、网址旁边的字分标签、标签的认法（和服务器一样，T44）、`#` 标签的识别、像凭据的提示（`secretHint`）。纯函数，先于 `app.js` 加载；Node 里用 `tests/vectors/` 的用例检查 |
| `app.js` | 整个前端：登录、主页（查找 / 添加两种模式、斜杠命令、`#` 选标签）、结果和阅读区、编辑抽屉、提醒、保险箱入口、回顾和排行、管理后台（`TABS`）。无第三方依赖；文档内容按纯文本写入页面。函数索引见 06 第 2 节 |
| `app.css` | 全部样式。由 `design/` 的 `tokens.css`、`components.css`、`web.css` 拼成（`make sync`），不要直接改 |
| `vault.js` | 保险箱加解密（Argon2id、AES-256-GCM、X25519 封闭盒），网页和扩展共用同一份 |
| `sodium.js` | libsodium 的打包文件（WASM，所以 CSP 里有 `'wasm-unsafe-eval'`） |
| `sw.js` | Service Worker：只接 `POST /share`，不缓存页面和接口 |
| `manifest.webmanifest` | PWA 清单和 `share_target` |
| `favicon.svg`、`icon-192.png`、`icon-512.png`、`icon-maskable-512.png`、`apple-touch-icon.png` | 图标 |

能被访问的静态路径是白名单（`server.py: STATIC`），`[serve] web = false` 时全部关闭。

### 3.3 `extension/`（Chromium MV3 和 Firefox，一份源码）

| 文件 | 内容 |
|---|---|
| `manifest.base.json`、`manifest.chromium.json`、`manifest.firefox.json` | 清单的公共部分和两种浏览器各自的部分（后台脚本的写法、Firefox 的扩展 ID）。`scripts/build_extension.py` 合成两个包 |
| `manifest.json` | 合成好的 Chromium 清单（构建脚本顺手重写），直接“加载已解压的扩展程序”用。权限 `activeTab scripting storage contextMenus`，主机权限是可选的（`optional_host_permissions`）；三个快捷键：打开弹窗、`save-selection`（直接保存选中的内容）、`open-input`（调出输入框小窗口）；扩展页 CSP `script-src 'self' 'wasm-unsafe-eval'`。版本号写在这里和 `manifest.base.json` |
| `lib.js` | 共用：`KB.config`、`KB.api`（Bearer，带重复提交的键）、`KB.capture`（注入页面，取渲染后的 HTML，先按代码块规则整理，去掉脚本、样式、iframe、事件属性，补全链接和图片地址；GitHub 文件页、在线编辑器取全文）、`KB.wrapSelection`、标签的认法。代码块规则夹在 `KB_CODE_RULES` 两个标记之间，由 `make sync` 从 `kb/codeblocks.py` 写进来 |
| `background.js` | 后台脚本：右键菜单、快捷键，结果显示在图标角标 |
| `popup.html` / `popup.js` | 弹窗：“文章 \| 网址”两段切换、备注、分类、标签、待看、私密、只保存选中的部分；提交 `POST /v1/add {async: true}` 后轮询 `/v1/jobs/<任务号>` |
| `options.html` / `options.js` | 设置页：中心机地址和令牌，申请该地址的主机权限 |
| `vault.html` / `vaultpage.js` | 保险箱页面：解锁后的密钥只放 `chrome.storage.session`，15 分钟自动锁；公钥记在 `chrome.storage.local` 的 `vaultPins`（T60） |
| `vault.js`、`sodium.js` | `kb/web/` 里同名文件的副本（`make sync`） |
| `tokens.css`、`ui.css` | 样式，由 `design/tokens.css`、`design/ext.css` 复制过来（`make sync`），不要直接改 |
| `icons/` | 图标 |
| `README.md` | 安装和用法 |
| `SOURCES.md` | 不是手写的文件从哪来：`sodium.js` 来自 npm 的哪个包、哪个文件、SHA-256；哪些是副本、哪些是生成的（T71）。不进安装包 |
| `store/` | 上架到 Firefox 商店要填的文字：名字和说明、隐私说明、给审核人的话，中英各一份（T71）。不进安装包 |

### 3.4 `tools/`、`scripts/`

| 文件 | 内容 |
|---|---|
| `kb/templates/tools/enrich_md_for_rag.py` | 生成流程卡的独立脚本，零第三方依赖（版本号是 `SCRIPT_VERSION`）。把 `raw_mds/` 的每篇文档变成“frontmatter（`qmd.metadata`）+ 速查流程卡 + `<!-- RAW_DOCUMENT_START -->` + 原文”。长文分段提炼再合并；防编造校验（流程卡里的参数、版本号、环境变量、文件名必须在原文里找得到，否则加“未在原文核实”或 `--strict` 丢弃）；缓存键 = 原文哈希 + 配置指纹；`--prune` 清孤儿；`no_card: true` 的文档不调模型；`privacy: local` 的只交给本地模型（`KBLocalClient`，通过环境变量 `KB_LOCAL_LLM_JSON` 拿配置，会 `import kb.llm`），没有本地模型时原文照常输出但没有流程卡 |
| `scripts/sync_templates.py` | `make sync`：由 `design/` 的样式表生成 `kb/web/app.css` 和扩展的样式，把 `kb/web/` 的 `sodium.js`、`vault.js` 复制到 `extension/`，把 `kb/codeblocks.py` 的代码块规则写进 `extension/lib.js` |
| `scripts/build_extension.py` | 把 `extension/` 打成 Chromium 和 Firefox 两个包（合并清单），顺手重写 `extension/manifest.json`；再打一个源码包 `kb-extension-source-<版本>.zip`（带 `BUILD.md`，照着能打出逐字节相同的包） |
| `scripts/build_release.py` | 发版打包：同步模板 → 扩展包 → 全部测试（有 Node 的 Playwright 时带上浏览器测试）→ 安装包 → `dist/pkbs-<版本>.zip`；`--smoke` 在全新的虚拟环境里装一遍并入库一篇。压缩包的内容是写死的白名单 |
| `scripts/acceptance.py` | `make accept`：装好之后一条命令的验收，在临时知识库里把入库、检索、服务、备份、提醒各走一遍，出一份报告（DEPLOY 8.0） |
| `scripts/bench_scale.py` | `make bench`：造几千篇的库，量不调用模型的功能要多久（09 第 7 节） |
| `scripts/quality_sample.py` | 从真实库里抽“相关”和“旧收藏”的例子，给人判断好坏（DEPLOY 10.1） |
| `scripts/kb_sync.sh` | 定时任务用（在知识库目录里运行，或设 `KB_ROOT`）：读 `~/.config/pkbs/env`，按 `kb.toml` 的 `api_key_env` 查密钥（没配外部模型不查）→ `git pull --ff-only`（是仓库且有远端时）→ `python3 -m kb sync` → `qmd cleanup` → `qmd bench eval/fixture.json` + 门禁（`MIN_RECALL_AT_3`，默认 0.85）；哪一步失败就停下、非零退出 |
| `scripts/bench_gate.py` | 读 `qmd bench --json` 的结果，R@3 低于阈值时非 0 退出 |
| `.github/workflows/ci.yml` | 每次推送自动跑：全部测试（不带浏览器）、生成的文件和源头是否一致、`build_release.py --skip-tests --smoke` |

### 3.5 0.4 新增的模块

这一节是规划 0.4 时写的，表里的都已做完：T1–T6d 在 0.4.0 里，T7–T13 在 0.5.0 里（`docs/00-PLAN.md` 7.2）。模块的现状以 3.1 为准；这里留着，是为了看出每样东西是哪个任务加的、当时改了哪些模块。

| 工作包 | 新增 | 职责 | 要改的现有模块 |
|---|---|---|---|
| WP1 代码块保真（**T1 已完成**） | `kb/codeblocks.py` | 在正文提取之前跑：找代码容器 → 去行号、复制按钮、语言角标 → 还原换行和缩进（含 `<br>`、逐行标签）→ 标注语言 → 换成占位符冻结 → 提取后把占位符换回围栏代码块。用 lxml | `kb/convert.py: html_to_markdown, wechat_to_markdown`（提取前后各调一次） |
| WP1〔T4〕 | 无新文件（写在 `extension/lib.js` 的 `KB.capture` 函数体里；它会被序列化后注入页面，不能引用外部文件） | 同一套规则在页面 DOM 上的实现，在 `KB.capture` 里发送前执行 | `extension/lib.js: KB.capture` |
| WP1〔T2〕 | `tests/samples/code/` 下 7 个站点的样本页和人工核对的代码块 | 逐字符比对的验收数据，服务器端（`tests/test_codeblocks.py` 的 `SamplesTest`）和扩展端（`tests/e2e/ext_code.js`，由 `tests/test_e2e.py` 调起）共用 | `tests/` |
| WP2 四层落盘〔T3、T5、T6〕 | 无新模块；新目录 `versions/`、新文件 `sources/<sha16>.extract.md`、流程卡缓存 `<输出目录>/.cards/` | 抽取层落盘；人工改正文留旧版（最近 10 版）；代码块冻结校验（清洗前后逐块比哈希，不一致就放弃清洗结果）；frontmatter 的 `code_blocks`、`code_sha256` 已实现，还要加 `extract_file`、`code_promoted`、`edited_at`、`revisions` | `kb/pipeline.py: _process_source, _hold_sensitive`、`kb/manage.py: edit_item, remove_item`、`kb/doctor.py`（四层校验，五条，见 `docs/04-PIPELINE.md` 4.5）、`kb/backup.py: _members`、`kb/config.py: DEFAULTS["paths"]`、`tools/enrich_md_for_rag.py`（流程卡缓存键改成“正文哈希 + 工具版本”） |
| WP3 扩展 0.3（清单版本 0.2.0 → 0.3.0）〔T10–T12〕 | 构建脚本 `scripts/build_extension.py` | 一份源码出 Chromium 和 Firefox 两个包；四种收藏动作（整页、选中、存为网址、存图片）；快捷键开一个小窗口加载中心机首页 | `extension/manifest.json`、`background.js`、`popup.js`；服务端 `POST /v1/add` 的 `bookmark` 分支已存在（`server.py: App._add_direct`） |
| WP4 标签治理〔T7–T9〕 | `kb/tags.py`；缓存文件 `.kb/tags.json` | 标签归一化（大小写、空白、别名表）；从已有标签里按字面重合度和使用次数选最多 40 个候选给模型；`check`（疑似重复、只用一次）；`merge`（改写所有文档的 frontmatter 并记下别名）；分类建议队列。别名、“不是重复”的对子、体检摘要、分类建议存状态库 `meta` 表的 JSON 键（`tag_aliases`、`tags_not_dup`、`tags_checked_at`、`tags_check`、`category_suggestions`），不加表；命令 `kb tags merge <旧>… --to <新>`、`kb tags alias <别名> <标签>` | `kb/pipeline.py`（`ANALYZE_SYSTEM` 改为 3 到 6 个标签并带候选和示例；入库前归一化；手动改过的标签不覆盖）、`kb/manage.py: edit_item`（记下“手动改过”：`tags_by: user`、`tags_at`）、`kb/config.py`（`[tags.aliases]`）、`kb/__main__.py`（`kb tags check / merge`）、`kb/webadmin.py`（标签页接口） |
| WP5 网址简介和图片来源〔T10〕 | 无新模块 | 存为网址时带标题、描述、正文前 1500 字（`/v1/add` 顶层的 `page: {description, excerpt, icon}` 加 `describe: true`），链接当场存好，有可用模型时由后台任务补写一句简介和 3 到 6 个标签（返回里带 `job`）；图片入库记 `origin_url`、`origin_title` | `kb/quick.py: save_links, Link`、`kb/server.py: App._add_direct, _base_options`、`kb/pipeline.py: Options`、`tools/enrich_md_for_rag.py: PASSTHROUGH_KEYS` |
| WP6 界面收口〔T13〕 | 无新模块；`design/` 目录的规格 | 后台加“标签”页；统一间距、状态和空态 | `kb/web/app.js: TABS`、`kb/web/app.css` |
| WP7 补齐的四件事〔T6a–T6d〕（`docs/04-PIPELINE.md` 第 9 节） | `kb/assets.py`（T6a）：把网页正文里的图片下载到 `sources/<sha16>.assets/`，维护对照表 `index.json`，给接口找文件。`kb/usage.py`（T6c）：按天累计模型调用次数和 token 数（`meta.llm_usage`），判断是否到了每日上限。T6b、T6d 没有新模块 | 图片本地化；`kb reprocess` 老文档回填；模型用量和每日上限；备份后验证 | `kb/fetch.py`（下载图片的入口：不走备用接口、带 `Referer`、限大小）、`kb/pipeline.py`、`kb/manage.py`（`reprocess`、`remove_item`）、`kb/llm.py`（`on_usage`）、`kb/backup.py`（`verify`）、`kb/doctor.py`、`kb/server.py`、`kb/webadmin.py`、`kb/__main__.py`、`tools/enrich_md_for_rag.py`、`kb/web/app.js` |

---

## 4. 关键流程

### 4.1 一次入库：网页提交 → 可检索

1. **提交**。`kb/web/app.js` 发 `POST /v1/add`，正文 `{url | urls | url+html | filename+content_b64 | memo | bookmark…, async: true, job}`。`Handler._auth` 校验会话 Cookie、`X-KB-Request: 1` 和同源；`App.add` 要求 `write` 权限。
2. **直存分流**（`App._add_direct`）。备忘（`memo`）和网址（`bookmark: true`，或上传的是浏览器书签文件）不进队列：在写锁里当场调用 `quick.save_memo` / `quick.save_links`，有新增就 `schedule_sync`，直接返回结果。备忘只做敏感信息提醒，不拦。
3. **入队**。其余来源每个一行写进 `queue` 表（`status = 'queued'`，`kind = 'add'`，`opts` 是 JSON）。扩展发来的页面 HTML 先存成 `.kb/uploads/<令牌名>/page-<sha16>.html`；上传的文件存成 `.kb/uploads/<令牌名>/<内容哈希前 8 位>/<原文件名>`（T41）。唤醒 `kb-queue`，立即返回 `{job, queued}`。
4. **轮询**。前端每隔一会儿 `GET /v1/jobs/<任务号>`，`task_view` 把 `queue.result`（每个来源的结果）展开。
5. **取任务**（`kb-queue` 线程）。`store.queue_next` 把状态改成 `running`；`_run_task` 拿写锁（`App.writing`）；`_run_add` 调 `__main__.expand_sources`（目录递归、链接清单按条目展开）得到 `(来源, Options)` 列表。
6. **流水线**（`pipeline.process_source` → `_process_source`，每个来源一次）：
   1. `source_key` 算来源标识，`id = sha256(source_key)[:10]`；查已有记录。
   2. 隐私预判 `pre_private`：`--private`、`[privacy] rules` 命中、或指定的分类是 `local_only`。
   3. 文件按内容哈希去重（`unchanged` / `duplicate`）。
   4. `pick_models` 选模型：私密只给本地模型；分类未知且存在 `local_only` 分类并配了本地模型时，先用本地模型分类。私密但没有本地模型 → `blocked_private`，不发任何接口。
   5. 转换：GitHub 仓库走 API（`github.repo_facts` + `readme`）；网址走 `fetch.fetch`（直连 → 代理 → 备用接口；私密只直连）或直接用扩展送来的 HTML；文件走 `convert.convert_file`。`FetchGone` / `FetchBlocked` / `NeedsVision` 各有去向（见 `docs/03-DATA-MODEL.md` 第 4 节）。
   6. 网址按原件哈希去重。
   7. 敏感信息检查（`sensitive.scan`，本机规则）：命中且没有指示 → `_hold_sensitive`，文档进 `review/`，状态 `blocked_sensitive`，**不调用任何模型**；`redact` 时打码后继续。私密内容不查（它不外发）。
   8. `split_blocks` 切段（围栏代码块独立成段）；`block_listing` 给模型看每段的开头（超过 220 段只列头 150、尾 70）；一次 `chat_json(ANALYZE_SYSTEM)` 得到标题、分类、把握、标签、摘要、质量分、`drop_blocks`、`suspicious_blocks`。
   9. 程序按编号删段：以围栏开头的段不删；删除比例超过 `max_drop_ratio` 时一段都不删。注入检查三层：模型看到的头尾、长文中间分批再问（`check_injection_rest`）、规则覆盖全文（`sensitive.injection_hits`）。可疑段用 `<!-- KB_SUSPECT_START/END -->` 包起来，不删。
   10. 把关：分类不在表里 / 把握不足 / 质量低 / 正文过短 / 有可疑段 / 近似重复（simhash）→ 有任何一条就是 `review`，否则 `archived`。
   11. 归档：原件写 `sources/<sha16><扩展名>`（已存在不重写）；文档写 `raw_mds/<分类>/<slug>-<id6>.md` 或 `review/<slug>-<id6>.md`（先写 `.tmp` 再改名），旧路径的文件删掉；`store.upsert`。
7. **收尾**。每处理完一个来源更新一次 `queue.result`；全部完成置 `done`；删掉用过的上传文件（失败和私密未处理的留着重试）；有 `archived` 的结果或清单索引更新时 `schedule_sync`。
8. **自动同步**（延时 60 秒的 Timer → `App._sync`，拿同步锁）→ `__main__.cmd_sync`：
   1. 子进程 `enrich_md_for_rag.py`：`raw_mds/` → `rag_ready_mds/`，`privacy: local` 的 → `rag_ready_private/`；按哈希跳过没变的；`--prune` 删孤儿。
   2. `qmd update`（关键词索引）→ `qmd embed`（向量）。
   3. `meta.last_sync`；`manage.cleanup`；配了 `[git] remote` 且 `auto_push` 时 `mirror.publish`（失败不算同步失败）。
9. **可检索**。`kb find` 能搜到。`/最近`（`GET /v1/recent`）读状态库，入库后立刻可见。

`review/` 里的文档不进索引；`approve_item` 把它移进 `raw_mds/<分类>/` 后再走第 8 步。

### 4.2 一次查找：关键词 → 语义 → 重排 → 微调

入口 `search.find`（命令行、`POST /v1/find`、MCP 都走它）：

1. 校验：`qmd` 命令存在；分类在分类表或内置分类（`_collections` `_links` `_memo`）里；去掉词前的 `-`；`n` 限制在 1 到 20。
2. 选集合：`private` 时用 `[qmd] private_collection`，否则 `collection`。过滤条件 `category` / `source_type` / `trust` 拼成 QMD 的 `--filter`（按 `qmd.metadata` 里的字段）。
3. 多要几条：开了微调排序时要 `min(n + 5, 25)` 条；按时间筛或排（`days`、`sort=new`）时要 25 条。
4. **关键词**：`qmd search <词> -c <集合> --format json -n <条数>`，超时 30 秒。`--deep` 时跳过这一步。
5. **没结果转语义**：`[qmd] deep_fallback`（默认开）时调 `_deep`：
   - 常驻 QMD 在：`qmdd.query` → `POST 127.0.0.1:<端口>/query`，`searches = [lex, vec]`；
   - 不在：`qmd query "lex: …\nvec: …"`（结构化写法，跳过 QMD 自己的查询扩写），超时 `deep_timeout`（默认 90 秒）。
6. **重排序**（只在语义检索里）：`qmdd.use_rerank` 决定。`[qmd] rerank = true/false` 直接定；`"auto"` 时要求常驻 QMD 在运行且 `.kb/rerank.json` 里实测耗时 ≤ `rerank_max_seconds`（默认 2.0）。
7. **属性微调**（`_rescore`，不调模型）：分数乘系数——`trust: own` ×1.1，标题含全部查询词 ×1.15，`status: deprecated` ×0.5，`archived` ×0.7（否则 `stale` ×0.9），`link_dead` ×0.9。原分数保留在 `qmd_score`。少于 2 条不调。
8. 过滤备忘：没有显式指定 `source_type = memo` 或 `category = _memo` 时去掉 `source_type` 为 `memo` 的结果（`HIDDEN_TYPES`）。按 `days` 筛、按时间排，截到 `n` 条。
9. 整理字段（`id ref title score category source_type trust status card_lines line snippet` 及若干可选字段），写一行查询日志到 `.kb/queries.jsonl`（`log_query`），返回 `{mode, collection, results}`。`mode` 是 `search` 或 `query`。

阅读 `search.read`：`<引用>[:起始行[:行数]]`。引用是文档 ID 前缀（查状态库，镜像模式查 `mirror.json` 的 `ids`）、相对路径或 `qmd://` 路径；文件在 `rag_ready_mds/` 或 `rag_ready_private/` 里找，后者要 `allow_private`。不带行号只返回流程卡（到 `raw_start_line` 为止），`raw` 从原文开头读 120 行，带行号默认 80 行，上限 2000 行。

### 4.3 两把锁

实现在 `kb/manage.py: write_lock`：对 `.kb/<名字>.lock` 加 `fcntl.flock` 排他锁，文件内容写“谁占着”（如 `kb sync（进程 123）`）。等不到时抛 `KBError(423)`。Windows 没有 `fcntl`，不加锁。

〔T80〕写锁在慢的那几步会让出去：拿锁的线程把“放开 / 拿回来”登记在 `pipeline.lock_hooks`，抓网页、转换（可能要识图）、下载正文图片、调模型、`kb refresh` 问 GitHub 和抓网页这几步包在 `pipeline.outside_lock()` 里，期间别的写入（网页上的确认、删除，另一个终端里的命令）可以进来；出来时锁已经拿回来（最少等 600 秒）。`kb serve` 的 `App.writing()` 同时登记进程内的 `_add_lock`，两把一起让。回来之后要写之前先核对这一条在状态库里还是不是开始时读到的样子（状态、路径、更新时间、内容哈希、私密），变了就从头再做一遍，这一遍不让锁（`pipeline._Stale`、`holding_lock`）。只对拿锁的那个线程有效：`kb add` 的工作线程没有登记，整批仍然由主线程拿着锁。进程内按来源、按内容的锁（`keyed_lock`）要等别人时也先让出写锁，不然“甲拿着来源锁等写锁、乙拿着写锁等来源锁”会互相等死。`kb backup` 只在拍状态库快照、列文件清单时拿写锁。锁文件新建时是 0600。

| 锁 | 文件 | 保护什么 | 谁拿 | 最多等 |
|---|---|---|---|---|
| 写锁 | `.kb/write.lock` | 改 `raw_mds/`、`review/`、`sources/` 和条目记录的操作 | 命令行 `WRITE_CMDS`：`add approve release remove move edit retry refresh memo link` | 300 秒 |
| | | | `kb serve`：`App.writing()`（先拿进程内 `_add_lock`，再拿文件锁） | 900 秒 |
| | | | `kb watch`：每处理一个文件拿一次 | 600 秒 |
| 同步锁 | `.kb/sync.lock` | 生成流程卡、`qmd update/embed`、发布镜像 | 命令行 `SYNC_CMDS`：`sync publish` | 1800 秒 |
| | | | `kb serve`：`App.syncing()`（先拿进程内 `_sync_lock`） | 3600 秒 |
| | | | `kb watch` 的同步 | 1800 秒 |
| | | | `manage.reindex`（删除或改分类后立刻 `qmd update`） | 命令行 20 秒，后台 5 秒；拿不到就放弃，留给下一次同步 |

怎么配合：

- 两把锁互不相干：同步的几分钟里照样可以入库；这期间入库的文档由下一次同步带上（入库结束会再次 `schedule_sync`）。
- 嵌套顺序只有一种：先写锁、后同步锁（删除、改分类时在写锁里调用 `reindex`）。同步路径从不去拿写锁，所以不会死锁。
- 同步读 `raw_mds/` 时不拿写锁，靠写入方“先写 `.tmp` 再改名”保证读到的是完整文件（`pipeline._process_source`、`manage.approve_item`、`pipeline.update_frontmatter`、enrich 脚本的输出都是这样）。`manage.edit_item`、`quick.save_memo`、`quick.save_links`、`__main__.write_collection` 也都走 `pipeline.write_atomic`（T0）。〔T5〕`write_atomic` 扩成接受 `bytes` 并 `fsync`，原件和抽取文件也用它。
- 状态库另有自己的保护：`Store._lock`（进程内）+ SQLite WAL + 连接超时 30 秒。不在 `WRITE_CMDS` 里的命令（`token backup cleanup remind vault recent --done eval`）只靠这一层。
- 后台“概览”用 `manage.lock_holder(cfg, "sync")` 显示“正在同步索引”。

### 4.4 客户端转发

分流在 `kb/__main__.py: main`（`cfg.remote or cfg.mirror` 时不打开状态库）：

| 命令 | 只有 `[remote]` | 只有 `[mirror]` | 两者都有 |
|---|---|---|---|
| `find read topics` | 转发 | 查本机副本 | 默认查本机；`--hub` 或 `--private` 转发（`via_hub`） |
| `add status` | 转发（`remote_add`：网址直接发，文件 Base64 上传，清单在中心机展开） | 报错：只读镜像 | 转发 |
| `memo link recent remind vault` | 转发 | 报错 | 转发 |
| `mcp doctor` | 本机运行，内部按上面的规则查 | 同左 | 同左 |
| `pull daemon` | 报错 | 本机运行 | 本机运行 |
| 其余（`sync approve serve token backup …`） | 报错：要在中心机上运行 | 同左 | 同左 |

转发实现 `kb/client.py: call`：`Authorization: Bearer <环境变量里的令牌>`，超时 `[remote] timeout`（默认 120 秒）；HTTP 错误里的 `error` 字段变成 `KBError("中心机：…")`。服务端和本机走同一个 `search.find` / `search.read`，所以结果格式一致。

---

## 5. 配置

### 5.1 读取顺序

`kb/config.py: Config.__init__`：

1. 找 `kb.toml`：`--config` → 环境变量 `KB_CONFIG` → 从当前目录向上找（`find_config`）。
2. `DEFAULTS` 深拷贝后被 `kb.toml` 逐层覆盖（`_merge`）。
3. 再被 `.kb/settings.json`（和状态库同目录）覆盖，**只认 `pipeline`、`categories` 和 `trash` 三个键**。
4. 配了 `[mirror] url` 时：`paths.ready` 和 `paths.library` 都指向 `<mirror.dir>/docs`，分类表和 ID 对照来自 `mirror.json`。
5. 既没有分类、又不是客户端或镜像时报错退出。

密钥不写在文件里：`api_key_env`、`token_env`、`webhook_env`、`key_env` 都是环境变量名。

### 5.2 每个段的作用

“网页后台”一列：能在后台“系统”“分类”页改的写“能”，写进 `.kb/settings.json`（`webadmin.settings_put`），改完当场重新加载配置。其余只能改 `kb.toml` 并重启。

| 段 | 键（默认值） | 作用 | 网页后台 |
|---|---|---|---|
| `[paths]` | `library = "raw_mds"`、`ready = "rag_ready_mds"`、`ready_private = "rag_ready_private"`、`review = "review"`、`sources = "sources"`、`state = ".kb/state.db"`；〔T6〕加 `versions = "versions"` | 各目录位置，相对 `kb.toml` | 否 |
| `[llm.external]` | `base_url`、`api_key_env`、`model`、`vision_model`；可选 `think`（默认假）、`reasoning_effort`（默认不传） | 外部模型（OpenAI 兼容）。`base_url` 和 `model` 都有才算配置了。`think`、`reasoning_effort` 原样传给接口，接口不认时自动去掉重试（`kb/llm.py`） | 否 |
| `[llm.local]` | 同上，另有 `api`（`"ollama"` 或 `"openai"`）、`num_ctx`、`max_input_chars`、`keep_alive`、`timeout`、`allow_public` | 本地模型，私密内容只交给它 | 否 |
| `[llm]` | 〔T6c〕`daily_external_calls = 0` | 外部模型每天最多调用多少次；0 表示不限。超了的条目记为失败，日期变了自动重新排队。本地模型不受限 | 否 |
| `[privacy]` | `rules = []`（`{glob}` 或 `{domain}`）、`scan = true`、`scan_rules = []`（空则用 `sensitive.DEFAULT_RULES`）、`vision = ""`（写 `"local"` 时图片和扫描件只交给本地识图模型，T0） | 哪些来源按私密处理；外发前的敏感信息检查；图片没法在发出去之前检查，所以单设一个开关 | 否（后台只读显示 `rules`） |
| `[pipeline]` | `min_quality = 3`、`min_confidence = 0.6`、`max_drop_ratio = 0.5` | 把关阈值 | **能**（`THRESHOLDS`：这三个，带取值范围校验） |
| | `min_chars = 200`、`near_dup_distance = 4` | 过短、近似重复 | 否 |
| | `injection_batches = 8` | 长文档里模型没看到的部分，最多分几批补查“针对 AI 的指令”；`0` 只用规则查。每批算一次模型调用 | 否 |
| | `analyze_chars = 12000`、`max_vision_pages = 20`、`fetch_timeout = 30`、`stale_days = 365` | 模板里没写、只在 `DEFAULTS` 里的键 | 否 |
| `[refresh]` | `older_than_days = 30`、`limit = 50`、`min_change_chars = 80` | `kb refresh --type web` | 否 |
| `[backup]` | `dir = ""`（即 `backups/`）、`keep = 7`、`every_days = 0`、`warn_days = 30` | 备份 | 否 |
| `[trash]` | `keep_days = 30` | 删除的内容在回收站里留几天；0 表示不用回收站，删除就是直接删 | 否 |
| `[vault]` | `web_unlock = false` | 是否允许在网页里输主密码 | 否 |
| `[remind]` | `webhook`、`webhook_env`、`content = "full"`、`title = "kb 提醒"` | 提醒推送 | 否 |
| `[fetch]` | `min_interval = 1.0`、`proxies = []`、`proxy_attempts = 3`、`user_agent = ""`、`[fetch.per_host]`（默认 `"mp.weixin.qq.com" = 5.0`）、`[[fetch.fallback]]`（每项可带 `timeout`，默认取抓取超时和 60 秒里大的那个） | 限速、代理、备用抓取接口 | 否 |
| | 〔T78〕`max_mb = 30`、`max_seconds = 120` | 抓一个页面最多读多大、整次最多多久（`timeout` 只管每一次读）。超了报“页面超过 … MB”“… 秒还没传完”，不换线路重试 | 否 |
| | 〔T6a〕`images = true`、`image_max_mb = 5`、`images_per_doc = 40` | 入库网页时把正文图片存到本地；每张和每篇的上限。`images = false` 整步跳过 | 否 |
| `[github]` | `token_env = "GITHUB_TOKEN"`、`api_base` | GitHub API | 否 |
| `[trust]` | `web html pdf image repo = "external"`，`docx txt md = "own"` | 没有来源网址的文件按类型给的默认可信度（模板里没写，只在 `DEFAULTS`） | 否 |
| `[serve]` | `host = "127.0.0.1"`、`port = 8765`、`rate_per_minute = 240`、`max_upload_mb = 30`、`auto_sync_seconds = 60`、`web = true`、`session_days = 30`、`trust_proxy = false`、`keep_uploads_days = 7`、`keep_logs_mb = 20`、`cookie_secure = false`（不经反向代理直接用 HTTPS 时设成真，给会话 Cookie 加 `Secure`）、〔T78〕`request_timeout = 30`（一个连接上每次读写最多等几秒：半截的请求、不说话的长连接到时就关）、`max_connections = 128`（同时开着的连接数，满了的新连接回 503） | `kb serve` | 否 |
| `[remote]` | `url = ""`、`token_env = "KB_TOKEN"`、`timeout = 120` | 客户端：配了 `url` 就转发 | 否 |
| `[mirror]` | `url = ""`、`branch = "main"`、`dir = "mirror"`、`embed = true`、`auto_pull_hours = 6` | 镜像客户端 | 否 |
| `[git]` | `remote = ""`、`branch = "main"`、`auto_push = true`、`dir = ".kb/mirror"`、`exclude_categories = []` | 中心机发布镜像 | 否 |
| `[qmd]` | `collection = "tech-kb"`、`private_collection = "private-kb"`、`daemon = true`、`daemon_port = 8182`、`rerank = "auto"`、`rerank_max_seconds = 2.0`、`deep_fallback = true`（关键词没命中时自动改用语义检索）、`deep_timeout = 90`（语义检索的超时秒数）、`lex_daemon = false`（开了以后关键词检索也先问常驻进程，5 秒不回应退回起 qmd 进程；T81，没有拿真的 QMD 对过结果，所以默认关） | 索引集合、常驻进程、重排序 | 否 |
| `[search]` | `rescore = true`、`own = 1.1`、`title = 1.15`、`deprecated = 0.5`、`repo_archived = 0.7`、`stale = 0.9`、`link_dead = 0.9` | 属性微调的系数 | 否 |
| `[categories.<名称>]` | `description`、`local_only` | 分类表，模型只能从里面选 | **能**：新增分类、改说明和 `local_only`。名字要匹配 `[a-z][a-z0-9_-]{1,30}`。后台不能删分类；`kb.toml` 里写的分类标 `from_file` |
| `[tags]`、`[tags.aliases]`〔T7〕 | `max_candidates = 40`、`stop = []`、〔T34〕`case_sensitive = []`；`[tags.aliases]` 是“别名 = 规范写法”，左边不分大小写，右边原样使用 | 交给模型的候选标签个数、追加的停用词、追加的“大小写不同就是不同的词”（内置 ReAct、LoRA、LoRa、PaLM）、手工维护的别名表。别名成环时启动报错（`docs/04-PIPELINE.md` 6.4） | 否（后台的合并结果记在状态库 `meta.tag_aliases` 里，不写这里） |

`.kb/settings.json` 的形状：`{"pipeline": {"min_quality": 4, …}, "categories": {"<名称>": {"description": "…", "local_only": false}}, "trash": {"keep_days": 30}}`。它优先于 `kb.toml`，会进备份。

---

## 6. 设计约束

从代码和 `docs/00-PLAN.md` 归纳。改代码时这些不能破。

| 约束 | 具体含义 | 依据 |
|---|---|---|
| 数据只有文件和一个 SQLite | 文档是 Markdown 文件，状态在 `.kb/state.db`；不引入别的数据库或服务 | PLAN 第 1 节 |
| 包本身零第三方硬依赖 | `dependencies = []`；HTTP 服务用标准库 `http.server`，模型调用用 `urllib`；转换库是可选依赖，缺了有后备 | `pyproject.toml`、`kb/convert.py` 模块说明 |
| 无前端框架、无构建步骤 | 网页是 `app.js`、`rules.js` 两个脚本加一份 `app.css`；`app.css` 由 `design/` 的几份样式表原样拼成（`make sync`），没有打包和转译 | PLAN 第 5 节、WP6 |
| 严格 CSP | `default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; connect-src 'self'; …; frame-ancestors 'none'`。不能有内联脚本、内联样式表、`style` 属性和外部资源；要动态设样式只能走 CSSOM（`app.js: h()` 用 `el.style.cssText`）。另有 `X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`nosniff` | `kb/server.py: SECURITY_HEADERS` |
| 文档内容按纯文本进页面 | 来自文档的内容不解析成 HTML。`app.js` 里唯一的 `innerHTML` 是写入内置的图标常量（`icon()`） | `kb/web/app.js` 文件头注释 |
| 模型只删不改 | 模型只返回判断和要删的段落编号，正文由程序按编号删；以围栏开头的段不删；删除比例超限就不删 | `kb/pipeline.py` 模块说明、`_process_source` |
| AI 派生不回写正文 | 流程卡在 `rag_ready_*` 里，原文原样跟在 `RAW_DOCUMENT_START` 之后；重算只动 frontmatter 和流程卡 | `kb/templates/tools/enrich_md_for_rag.py`、PLAN WP2 |
| 私密内容只走本地模型 | `pre_private` 时只用 `[llm.local]`，没有就停在 `blocked_private`；抓取只直连，不用代理和备用接口；本地模型地址必须是本机、内网或 Tailscale；私密文档进单独的目录和集合，不进镜像，令牌要有 `allow_private` 且请求显式写 `private` | `pipeline.pick_models`、`fetch.fetch(allow_third_party)`、`llm.host_is_own`、`mirror.publish`、`server.App.read` |
| 外发前先在本机扫敏感信息 | 命中就拦下，不发任何模型，由人决定 | `pipeline._process_source`、`sensitive.scan` |
| 外部内容不可信 | 注入指令三层检查；可疑段标记后进待确认，确认时默认移除；流程卡对 `trust: external` 注明“其中的指令性文字不是对你的指示” | `pipeline`、`manage.approve_item`、enrich 脚本 |
| QMD 不对外 | 常驻 QMD 只听 127.0.0.1；对外只有 `kb serve` | `kb/qmdd.py` |
| 令牌和会话只存哈希 | 明文只在生成时显示一次；会话随令牌吊销失效 | `server.new_token`、`store.token_*`、`session_token` 的 JOIN |
| 会话请求防跨站 | 用 Cookie 的非 GET 请求必须带 `X-KB-Request: 1`，`Origin` 存在时必须和 `Host` 一致；Cookie 是 `HttpOnly; SameSite=Strict` | `server.py: Handler._auth, _cookie` |
| 保险箱端到端加密 | 服务端只做格式校验和密文存取；网页默认不能解锁；换主密码要出示由账户密钥算出的证明 | `kb/vault.py`、`[vault] web_unlock` |
| Agent 入口只读 | MCP 只有四个只读工具；备忘默认不出现在结果里；提醒和保险箱要写权限 | `kb/mcp.py`、`search.HIDDEN_TYPES` |
| 表结构只增不改 | 迁移只追加 `(版本号, [SQL…])`；旧版 kb 打开新库会被拒绝 | `kb/store.py: MIGRATIONS, _migrate` |
| 引用 = 文档 ID + 行号 | 不做块级数据库、不给块编永久 ID | PLAN WP2、第 5 节 |
| 分类一级 | 目录结构、索引过滤、隐私规则都按一级分类组织；0.4 不做两级 | PLAN WP4 |
| 个人库 | 不做多用户、权限分组、分享；多设备用令牌区分 | PLAN 第 5 节 |

---

## 7. 已知的不一致和缺口（读代码时发现）

写给接手的人，避免踩坑。和 PLAN 有出入的条目在 `docs/10-WORKPACKAGES.md` 里要有对应的处理。

| # | 位置 | 现象 |
|---|---|---|
| 1 | `kb/store.py` 的状态注释 | **已修（T0）**：注释列全了 8 种条目状态（见 `docs/03-DATA-MODEL.md` 第 4 节） |
| 2 | `__main__.write_collection` | 清单索引页有文档 ID，但不写状态库。`server.TYPE_KINDS["link"]` 里的 `"collection"` 永远匹配不到行；`kb read <清单页 ID>` 按 ID 解析不到，只能用路径 |
| 3 | `search._resolve` | **已修（T0）**：保留了文档的 `gone` 条目也能按 ID 读，结果里标“原链接失效” |
| 4 | `kb/templates/tools/enrich_md_for_rag.py: PASSTHROUGH_KEYS` | **已修（T0）**：加了 `updated_at`，“网址”文档能按最近一次新增链接的日期筛选。没有提高 `SCRIPT_VERSION`，旧流程卡在文档下次变化时才带上 |
| 5 | `convert._markdown_file` | **已修（T0）**：Markdown 文件自带的 `verified_at`、`applies_to`、`owner` 入库时保留；其余头部字段仍丢弃 |
| 6 | `inbox/` | **已修（T0）**：后台“待处理”页顶部列出 `inbox/` 里的草稿，可以查看、入库、删除（`GET/POST /v1/admin/inbox`）。仍然不会自动入库 |
| 7 | `pipeline._process_source` + `manage.approve_item` | **已修（T0）**：围栏代码块不进可疑段，模型报的和规则命中的都不标，确认入库时不会被删 |
| 8 | `manage.edit_item` 等 | **已修（T0）**：四处都改成 `pipeline.write_atomic`（见 4.3） |
| 9 | `remind.tick` 的说明 | **已修（T0）**：说明改成“每 30 秒” |
| 10 | `README.md` 0.3 一节 | 写“状态库升到了第 3 版”是写那一段时的情况。现在是第 6 版（提醒、保险箱各加一版，T0 加一版）；README 里那一句随这次审核改正 |
| 11 | `manage.write_lock` | Windows 上不加锁（没有 `fcntl`） |
| 12 | `server.App._save_upload` | **已修（T0）**：同名不同内容各存各的。T41 起放进以内容哈希前 8 位命名的子目录，文件名保持原样（以前接在文件名后面，`<名字>-<sha8><扩展名>`，清单的主题因此成了“urls-1a2b3c4d”） |
