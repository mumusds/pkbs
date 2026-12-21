# pkbs 接口参考（HTTP、命令行、MCP）

全部来自代码，没有“计划中”的内容。第 5 章是 0.4、0.5 两版新增的接口（标签、`/v1/add` 的新字段、条目版本、图片等），**都已实现**；为了不打乱别处对“5.x”的引用，它们的详细说明仍然留在第 5 章，但已经并进第 2 章的接口总表、第 3 章的命令总表（3.9）。
读者：AI 开发者、要对接中心机的接入方（浏览器扩展、脚本、Agent）。

本文的依据是源码，不是设计文档。每个接口后面标了实现所在的函数，改代码时请同步改这里。

目录

1. 约定
2. HTTP 接口（现有）
3. 命令行（现有）
4. MCP
5. 0.4 和 0.5 新增的接口（都已实现）
6. 附录：状态值、类型值、已知的不一致

---

## 1. 约定

### 1.1 基础地址

`kb serve` 是中心机对外的唯一入口（`kb/server.py`）。默认监听 `127.0.0.1:8765`（`kb.toml` 的 `[serve] host / port`，或 `kb serve --host --port`）。
下文示例都用：

```bash
export KB=http://127.0.0.1:8765
export KB_TOKEN=kb_xxxxxxxx        # kb token add <设备名> 生成
```

- 协议是 HTTP/1.1，不带 TLS；公网使用要在前面放 HTTPS 反向代理。
- 路径会先做 URL 解码，再去掉结尾的 `/`（`/v1/topics/` 等同 `/v1/topics`）。
- 查询参数同名出现多次时只取第一个。
- 支持的方法只有 `GET`、`POST`、`PUT`、`DELETE`。其他方法（`PATCH`、`OPTIONS`、`HEAD`）由 Python 标准库直接回 501，响应体是 HTML 而不是 JSON。没有 CORS 响应头，浏览器里跨域调不通（扩展用自己的权限发请求）。

### 1.2 请求和响应格式

- 请求体：JSON 对象，UTF-8。空请求体按 `{}` 处理。不是合法 JSON → 400 `请求体不是合法的 JSON`；是 JSON 但不是对象 → 400 `请求体必须是 JSON 对象`。
- 服务器不检查 `Content-Type`，但建议写 `application/json`。
- 只有 `POST`，以及 `/v1/admin/` 下的 `PUT` 和 `DELETE`（`Content-Length` 不为 0 时）会读请求体；其余的 `GET`、`DELETE` 的请求体被忽略。
- 响应：JSON，`Content-Type: application/json; charset=utf-8`，带 `Cache-Control: no-store` 和 `X-Content-Type-Options: nosniff`。
- 时间一律是 Unix 时间戳（秒，浮点数），除非字段说明里另写。

### 1.3 鉴权

除了 `GET /v1/health`、`/share`、静态文件、`POST /v1/session`、`DELETE /v1/session` 之外，所有接口都要鉴权。两种方式二选一：

| 方式 | 写法 | 用在哪 |
|---|---|---|
| Bearer 令牌 | `Authorization: Bearer kb_...` | 命令行客户端、浏览器扩展、脚本、MCP |
| 会话 Cookie | `Cookie: kb_session=...`（由 `POST /v1/session` 发放） | 网页 |

规则（`server.App.auth`、`Handler._auth`）：

- 请求里有 `Authorization` 头时只看它，Cookie 被忽略。头的格式必须是 `Bearer <令牌>`，否则按“缺少令牌”处理。
- 令牌明文形如 `kb_` + 43 个字符，只在生成时显示一次；状态库只存 SHA-256。
- 会话 Cookie：`kb_session=<值>; Path=/; HttpOnly; SameSite=Strict; Max-Age=<session_days×86400>`。请求头里有 `X-Forwarded-Proto: https` 或配置了 `[serve] cookie_secure` 时加 `Secure`。有效期默认 30 天（`[serve] session_days`）。令牌被吊销后，由它换来的会话同时失效。
- `/mcp` 只接受 `Authorization` 头，不接受会话 Cookie。

鉴权失败的错误：

| 情况 | 状态码 | `error` |
|---|---|---|
| 没带令牌也没带会话 | 401 | `缺少令牌` |
| 令牌不存在或已吊销 | 401 | `令牌无效或已吊销` |
| 会话不存在或过期 | 401 | `登录已过期，请重新登录` |

注意：鉴权在路由匹配之前做，所以不带令牌访问一个不存在的路径得到的是 401，不是 404。不带 `Authorization` 的非 GET 请求还要先过 1.5 的来源检查：没带 `X-KB-Request: 1` 时先得到 403，轮不到 401（`/mcp` 例外，见 2.13）。

### 1.4 权限等级

每个令牌有一个等级（`scope`）和一个私密开关（`allow_private`）。

| 等级 | 值 | 能做什么 |
|---|---|---|
| `read` | 1 | 查找、阅读、看分类、看“最近”（只看到已入库的）、MCP |
| `write` | 2 | 以上，加：添加、查看和编辑条目、删除条目、处理被拦下的内容、任务进度、提醒、保险箱、`/v1/status`、导入预览 |
| `admin` | 3 | 以上，加：`/v1/admin/` 下的全部接口 |

等级不够时：403，`error` 是 `这个令牌只有读权限`（需要 write）或 `需要管理权限的令牌`（需要 admin）。

`allow_private`（和等级无关，单独授予）：

- `POST /v1/find` 带 `private: true` 时必须有，否则 403 `这个令牌无权访问私密文档`。
- `GET /v1/docs/<引用>` 读私密文档时，令牌要有 `allow_private`，**并且**请求里要写 `private=1`，两者缺一都是 403。
- `GET /v1/recent` 没有它时看不到私密条目。
- `GET /v1/items/<id>`、`POST /v1/items/<id>/edit`、`DELETE /v1/items/<id>` 操作私密条目时必须有，否则 403 `这是私密文档，当前令牌没有私密权限`。
- `/v1/admin/` 下：管理权限不等于私密权限。没有它的管理令牌在列表里看不到私密文档；对私密文档的查看、编辑、改分类、删除、重试回 403 `这是私密文档，当前令牌没有私密权限`（`webadmin.guard`）。例外是被拦下（`blocked_sensitive`）和搁置（`blocked_private`）的条目：它们本来就等管理员处理，可以操作，但不给看正文预览（`preview_note` 里说明）。没有它也不能签发带私密权限的令牌、不能取消分类的“仅本地”。

提醒和保险箱只对 `write` 及以上开放：设计意图是发给 Agent 的只读令牌完全碰不到它们。

### 1.5 CSRF / 来源检查

只针对“用会话 Cookie 发起的请求”，带 `Authorization` 头的请求不做这些检查（`Handler._auth`、`Handler._handle`）。

| 请求 | 检查 | 不通过时 |
|---|---|---|
| `POST /v1/session` | 必须带 `X-KB-Request: 1`（不管有没有 Authorization） | 403 `请求来源不被接受` |
| 没有 `Authorization` 头的非 GET 请求 | 必须带 `X-KB-Request: 1`；如果有 `Origin` 头，它的主机和端口必须等于 `Host` 头 | 403 `请求来源不被接受` |
| 没有 `Authorization` 头的 GET 请求 | 不检查 | — |
| `DELETE /v1/session` | 不检查、不鉴权 | — |

所以网页端的每个写请求都要加 `X-KB-Request: 1`。测试 `tests/test_server.py::test_session_login_requires_marker_header` 覆盖了这一条。

### 1.6 限速

- 每个令牌（按令牌名）60 秒滑动窗口内最多 `[serve] rate_per_minute` 次，默认 240（`config.DEFAULTS`）。超过 → 429 `请求过于频繁，稍后再试`，带响应头 `Retry-After: <秒>`（最早那一次滑出窗口还要多久；在线客户端照着等，最多等两回，T98）。用令牌和用它换来的会话算在同一个计数里。
- 登录（`POST /v1/session`）：同一个来源地址 5 分钟内失败 10 次后，返回 429 `尝试次数过多，请 5 分钟后再试`。每次失败另外延迟 0.4 秒。`[serve] trust_proxy = true` 时来源地址取 `X-Forwarded-For` 的最后一段。
- `/mcp` 的一个批量请求里，每一次 `tools/call` 各算一次（T78；以前一批算一次，一个请求能调几千次）：超了的那几条各自回 JSON-RPC 错误 `-32000 请求过于频繁，稍后再试`，别的照常。
- `/share` 不用登录，按来源地址限速：每分钟 20 次，超过 → 429（`App.share_ok`）。
- `/v1/health`、静态文件不限速。
- 计数在内存里，重启清零。

### 1.7 错误格式和状态码

所有错误都是：

```json
{"error": "给人看的中文说明", "code": "not_found"}
```

`error` 给人看，措辞会改；`code` 给程序读（T82 加的，以前没有），是一个小写加下划线的短名。现在的短名按状态码取（下表“短名”一栏，`search.ERROR_NAMES`）；以后个别错误会有更具体的名字（`KBError(…, name="…")`），所以调用方遇到不认识的 `code` 要按状态码处理，不要当成出错。`KBError` 默认是 400。`/mcp` 的 JSON-RPC 错误是另一种格式（2.13），里面的 `code` 是 JSON-RPC 的数字。

路径对、方法不对：405，并带 `Allow` 响应头列出这个路径接受的方法（T82 之前是 404）。`/v1/admin/` 下面的仍然是 404。先验令牌，再看路径和方法：没带令牌时不管路径对不对都是 401。

| 状态码 | 含义 | 典型来源 |
|---|---|---|
| 400 | 参数不对、内容不合法（默认）。短名 `bad_request` | 各处 `KBError(...)` |
| 401 | 没有令牌、令牌无效、会话过期。短名 `unauthorized` | `App.auth` |
| 403 | 等级不够、没有私密权限、来源检查不通过、保险箱换密钥时证明不对。短名 `forbidden` | `App.need`、`Handler._auth`、`vault.rekey` |
| 404 | 没有这个接口、没有这篇文档、没有这条提醒、没有这个任务。短名 `not_found` | 路由、`manage._one` |
| 405 | 路径对、方法不对（带 `Allow` 头）；`/mcp` 用了 POST 以外的方法。短名 `method_not_allowed` | `server.dispatch`、`Handler._handle` |
| 408 | 请求体没有在限定时间内传完（`[serve] request_timeout`）。短名 `request_timeout` | `Handler._body` |
| 409 | 状态不允许这个操作（不在待确认队列、不是被拦下的、保险箱已建好、令牌重名、原文件不在了、这一篇已经删除在回收站里）。短名 `conflict` | `manage.*`、`vault.*`、`webadmin.*` |
| 411 | 请求体用了分块传输、没带 `Content-Length`。短名 `length_required` | `Handler` |
| 413 | 请求体过大。短名 `too_large` | `Handler._body`、`_share`、`_mcp` |
| 423 | 另一个进程占着写入锁或同步锁，等到超时。短名 `locked` | `manage.write_lock` |
| 429 | 限速。短名 `rate_limited` | `App._who`、`App.login` |
| 500 | 服务器内部错误（固定文案 `服务器内部错误`，细节只写进服务端日志）；qmd 没装；常驻 QMD 起不来。短名 `internal` | 兜底 `except Exception` |
| 502 | qmd 执行失败；`remind-test` 推送失败。短名 `upstream_failed` | `search._qmd`、`webadmin.action` |
| 504 | 语义检索超时（默认 90 秒，`[qmd] deep_timeout`）。短名 `timeout` | `search._qmd` |
| 501 | 不支持的 HTTP 方法（标准库直接返回，HTML 响应体） | `http.server` |

数字参数写成了非数字（例如 `?n=abc`、`?from=x`、`{"n": "abc"}`）得到 400（`server.num`）。`tags`、`urls`、`links` 不是列表（`tags` 还可以是逗号分隔的字符串）也是 400。

### 1.8 请求体上限

| 入口 | 上限 | 超过时 |
|---|---|---|
| 一般 JSON 接口 | `max_upload_mb × 1024 × 1024 × 4/3 + 65536` 字节。`[serve] max_upload_mb` 默认 30，即约 40 MB（给 Base64 膨胀留了余量） | 413 `请求体过大（上限 30 MB）` |
| `/mcp` | 1 MiB；一个请求里最多 50 条消息（T78） | 413 `请求太大`、`一个请求里最多 50 条消息` |
| `POST /v1/session`（T78） | 64 KiB：登录只收一个令牌，没登录的人不给上传那么大的地方 | 413 `请求体过大` |
| `POST /share` | `min(12, max_upload_mb)` MiB，默认 12 MiB | 413 `分享的内容太大（上限 12 MB）…` |

连接和传输上的限制（T78）：

- 一个连接上每次读写最多等 `[serve] request_timeout` 秒（默认 30）：请求头发了一半、长连接上一直没有下一个请求，到时服务器关连接。请求体整段有期限：这个秒数加上按 20 KB/s 算的时间，超了 → 408 `请求体没有在限定时间内传完` 并关连接。
- 同时开着的连接最多 `[serve] max_connections` 个（默认 128）。满了的新连接直接得到 503 `服务器正忙，连接太多，稍后再试`（带 `Retry-After: 2`）并被关掉。
- 不认分块传输：带 `Transfer-Encoding` 的请求 → 411 `不支持分块传输（Transfer-Encoding），请带 Content-Length`，回完关连接。
- JSON 套得太深（几万层）→ 400 `请求体里的 JSON 套得太深`。
- 字段类型不对 → 400 和一句说明，不是 500：`category 要是一个分类名`、`html 要是页面的源码（一段文字）`、`memo 要是一段文字`、`urls 要是一个列表`、`tz_offset 要是分钟数（浏览器的 getTimezoneOffset()）`（以前 `tz_offset` 不是数字时被悄悄当成没给）。

其他数量上限（超过的部分被静默截断，不报错）：

| 字段 | 上限 |
|---|---|
| `/v1/add` 的 `urls` | 去重后前 200 个 |
| `/v1/add` 的 `links`（存为网址） | 前 5000 条 |
| `/v1/import/preview` 的 `urls` | 前 5000 个 |
| `/v1/add` 的 `tags` | 10 个，每个截到 40 字符（所有入口一致） |
| `/v1/add` 的 `note` | 500 字符 |
| `/v1/add` 的 `topic` | 60 字符 |
| 备忘正文 | 20000 字符，超过报 400 |
| `/v1/admin/items/bulk` 的 `ids` | 前 200 个 |
| `/v1/find` 的 `n` | 1 到 20（只带 `tag` 时 1 到 50） |
| `/v1/docs` 一次读取 | 2000 行（`all=1` 不截断） |

### 1.9 异步任务（job）模型

耗时操作不在请求里做完，而是排进状态库里的队列（表 `queue`），立即返回任务号，调用方轮询进度。

- 任务号 `job`：12 位小写十六进制。一个 job 下面有一到多个 task（`/v1/add` 的每个来源一个 task）。
- 产生 job 的接口：`POST /v1/add`（带 `"async": true`；存为网址且带 `describe: true` 时也会排一个，返回里有 `job`，见 5.2）、`POST /v1/admin/items/<id>/retry`、`POST /v1/admin/actions/{sync,refresh,retry,backup,publish}`。
- 查进度：`GET /v1/jobs/<job>`（write 权限）；`GET /v1/admin/queue` 看最近 40 个 task。
- task 的 `status`：`queued` → `running` → `done` 或 `failed`。
- task 的 `kind`：`add`、`linkinfo`（给存好的网址补写简介和标签〔T10〕）、`sync`、`publish`、`refresh`、`backup`。
- 两个工作线程：`sync`、`publish`、`backup` 一个线程，其余一个线程，互不等待。每个线程内部按排队顺序一次做一个。
- 队列落盘。服务重启时把上次 `running` 的任务重新排队；完成超过 30 天的记录在启动时和每小时的清理里清掉。
- 有文档入库（`archived`）后，服务会在空闲 `[serve] auto_sync_seconds`（默认 60，设 0 关闭）秒后自动同步一次索引。新入库的文档要等这次同步完才搜得到。

task 的字段（`server.task_view`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 整数 | 队列里的序号 |
| `kind` | 字符串 | 见上 |
| `label` | 字符串 | 显示名：网址、文件名或操作名 |
| `status` | 字符串 | `queued` / `running` / `done` / `failed` |
| `device` | 字符串 | 提交它的令牌名 |
| `created_at` / `finished_at` | 时间戳 / null | |
| `results` | 数组 | `add` 任务：每个来源的处理结果，字段同 `/v1/add` 同步返回的 `results`。处理过程中会逐条增长。`linkinfo` 任务：一项 `{id, status, url, summary, tags, reasons}`，是补写的结果（`quick.enrich_link`） |
| `total` | 整数 / null | `add` 任务：这个 task 展开后一共多少条（清单文件会展开成多条） |
| `error` | 字符串 / null | 任务本身抛了异常时 |
| `rc` | 整数 / null | `sync`、`refresh`、`backup`、`publish`：退出码，0 是成功 |
| `message` | 字符串 / null | `backup`、`publish`：结果说明 |

### 1.10 并发和锁

- 写入锁 `write`：入库、确认、删除、改分类、编辑。同一时间只有一个写入方（跨进程，文件锁 `.kb/write.lock`）。服务端的请求最多等 900 秒，等不到回 423。
- 同步锁 `sync`：生成流程卡、更新索引、发布镜像（`.kb/sync.lock`）。和写入锁互不相干，同步期间可以入库。
- 同步的 `POST /v1/add`（不带 `async`）会一直占着连接直到处理完（要调用模型）。网址多或文件大时请用 `async`。`kb` 命令行客户端的超时默认 120 秒（`[remote] timeout`）。

---

## 2. HTTP 接口

共 79 个接口（方法 + 路径算一个，不含静态文件）。前 59 个是 0.3.0 就有的；第 60–62 号是 0.4.0 加的，第 63–70 号是 0.5.0 加的，它们的详细说明在第 5 章；第 71–78 号是 0.6.0 加的，详细说明在第 7 章；第 79 号是 0.8.0 加的（T42），说明和标签的其他接口一起在 5.1。0.6.0 另外给三个现有的 POST 接口加了请求头 `Idempotency-Key`（7.6），它不是新路径，不计数。总表：

| # | 方法 | 路径 | 权限 | 小节 |
|---|---|---|---|---|
| 1 | POST | `/v1/session` | 无（凭令牌换会话） | 2.1 |
| 2 | DELETE | `/v1/session` | 无 | 2.1 |
| 3 | GET | `/v1/me` | 任意有效令牌 | 2.1 |
| 4 | POST | `/v1/find` | read | 2.2 |
| 5 | GET | `/v1/docs/<引用>` | read | 2.2 |
| 6 | GET | `/v1/topics` | read | 2.2 |
| 7 | POST | `/v1/add` | write | 2.3 |
| 8 | GET | `/v1/items/<id>` | write | 2.4 |
| 9 | POST | `/v1/items/<id>/edit` | write | 2.4 |
| 10 | DELETE | `/v1/items/<id>` | write | 2.4 |
| 11 | POST | `/v1/items/<id>/release` | write | 2.4 |
| 12 | GET | `/v1/recent` | read | 2.5 |
| 13 | POST | `/v1/import/preview` | write | 2.6 |
| 14 | GET | `/v1/jobs/<job>` | write | 2.7 |
| 15 | GET | `/v1/reminders` | write | 2.8 |
| 16 | POST | `/v1/reminders` | write | 2.8 |
| 17 | POST | `/v1/reminders/parse` | write | 2.8 |
| 18 | POST | `/v1/reminders/<id>` | write | 2.8 |
| 19 | DELETE | `/v1/reminders/<id>` | write | 2.8 |
| 20 | GET | `/v1/vault` | write | 2.9 |
| 21 | POST | `/v1/vault/init` | write | 2.9 |
| 22 | POST | `/v1/vault/rekey` | write | 2.9 |
| 23 | GET | `/v1/vault/items` | write | 2.9 |
| 24 | POST | `/v1/vault/items` | write | 2.9 |
| 25 | GET | `/v1/vault/items/<id>` | write | 2.9 |
| 26 | POST | `/v1/vault/items/<id>` | write | 2.9 |
| 27 | DELETE | `/v1/vault/items/<id>` | write | 2.9 |
| 28 | GET | `/v1/status` | write | 2.10 |
| 29 | GET | `/v1/admin/overview` | admin | 2.11 |
| 30 | GET | `/v1/admin/items` | admin | 2.11 |
| 31 | GET | `/v1/admin/items/<id>` | admin | 2.11 |
| 32 | POST | `/v1/admin/items/<id>/approve` | admin | 2.11 |
| 33 | POST | `/v1/admin/items/<id>/reject` | admin | 2.11 |
| 34 | POST | `/v1/admin/items/<id>/retry` | admin | 2.11 |
| 35 | POST | `/v1/admin/items/<id>/release` | admin | 2.11 |
| 36 | POST | `/v1/admin/items/<id>/move` | admin | 2.11 |
| 37 | POST | `/v1/admin/items/<id>/edit` | admin | 2.11 |
| 38 | DELETE | `/v1/admin/items/<id>` | admin | 2.11 |
| 39 | POST | `/v1/admin/items/bulk` | admin | 2.11 |
| 40 | GET | `/v1/admin/stats` | admin | 2.11 |
| 41 | GET | `/v1/admin/queue` | admin | 2.11 |
| 42 | GET | `/v1/admin/tokens` | admin | 2.11 |
| 43 | POST | `/v1/admin/tokens` | admin | 2.11 |
| 44 | DELETE | `/v1/admin/tokens/<name>` | admin | 2.11 |
| 45 | GET | `/v1/admin/settings` | admin | 2.11 |
| 46 | PUT | `/v1/admin/settings` | admin | 2.11 |
| 47 | POST | `/v1/admin/actions/sync` | admin | 2.11 |
| 48 | POST | `/v1/admin/actions/refresh` | admin | 2.11 |
| 49 | POST | `/v1/admin/actions/retry` | admin | 2.11 |
| 50 | POST | `/v1/admin/actions/doctor` | admin | 2.11 |
| 51 | POST | `/v1/admin/actions/backup` | admin | 2.11 |
| 52 | POST | `/v1/admin/actions/publish` | admin | 2.11 |
| 53 | POST | `/v1/admin/actions/qmd` | admin | 2.11 |
| 54 | POST | `/v1/admin/actions/remind-test` | admin | 2.11 |
| 55 | GET | `/v1/admin/inbox` | admin | 2.11 |
| 56 | POST | `/v1/admin/inbox` | admin | 2.11 |
| 57 | GET / POST | `/share` | 无 | 2.12 |
| 58 | POST | `/mcp` | read（只认 Bearer） | 2.13 |
| 59 | GET | `/v1/health` | 无 | 2.14 |
| 60 | GET | `/v1/items/<id>/versions` | write | 5.3 |
| 61 | GET | `/v1/items/<id>/versions/<版本>` | write | 5.3 |
| 62 | GET | `/v1/items/<id>/assets/<文件名>` | read | 5.5 |
| 63 | GET | `/v1/tags` | read | 5.1 |
| 64 | GET | `/v1/admin/tags/check` | admin | 5.1 |
| 65 | POST | `/v1/admin/tags/merge` | admin | 5.1 |
| 66 | POST | `/v1/admin/tags/alias` | admin | 5.1 |
| 67 | DELETE | `/v1/admin/tags/alias` | admin | 5.1 |
| 68 | POST | `/v1/admin/tags/notdup` | admin | 5.1 |
| 69 | GET | `/v1/admin/categories/suggestions` | admin | 5.1 |
| 70 | POST | `/v1/admin/categories/suggestions` | admin | 5.1 |
| 71 | GET | `/v1/repos` | read | 7.1 |
| 72 | GET | `/v1/links` | read | 7.2 |
| 73 | GET | `/v1/items/<id>/related` | read | 7.3 |
| 74 | POST | `/v1/items/<id>/restore` | write | 7.4 |
| 75 | GET | `/v1/admin/trash` | admin | 7.4 |
| 76 | DELETE | `/v1/admin/trash/<id>` | admin | 7.4 |
| 77 | DELETE | `/v1/admin/trash` | admin | 7.4 |
| 78 | GET | `/v1/review` | read | 7.5 |
| 79 | POST | `/v1/admin/tags/remove` | admin | 5.1 |

所有需要鉴权的接口都可能返回 1.3、1.4、1.6 里的 401 / 403 / 429，下面各小节的“错误”只列该接口特有的。

### 2.1 会话与身份

#### POST /v1/session — 用令牌换登录会话

实现：`Handler._handle`、`App.login`。权限：无，但必须带 `X-KB-Request: 1`。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `token` | 字符串 | 是 | 令牌明文，首尾空白会被去掉 |

返回（同时在响应头里 `Set-Cookie: kb_session=...`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | 字符串 | 令牌名（设备名） |
| `scope` | 字符串 | `read` / `write` / `admin` |
| `allow_private` | 布尔 | |

错误：403 没带 `X-KB-Request: 1`；401 `令牌无效`；429 失败次数过多。

```bash
curl -si -X POST $KB/v1/session -H 'X-KB-Request: 1' \
  -H 'Content-Type: application/json' -d "{\"token\": \"$KB_TOKEN\"}"
```

```json
{"name": "web", "scope": "admin", "allow_private": true}
```

#### DELETE /v1/session — 退出登录

删掉 Cookie 对应的会话，并回一个 `Max-Age=0` 的 Cookie。不鉴权、不检查来源；没有 Cookie 也返回 200。

```bash
curl -s -X DELETE $KB/v1/session -H 'Cookie: kb_session=...'
```

```json
{"ok": true}
```

#### GET /v1/me — 当前身份和服务端基本信息

权限：任意有效令牌或会话。无参数。

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` / `scope` / `allow_private` | | 同上 |
| `via` | 字符串 | 只在用会话访问时出现，值是 `session` |
| `version` | 字符串 | 服务端版本，如 `0.4.0` |
| `categories` | 数组 | 同 `GET /v1/topics` 的 `topics` |
| `max_upload_mb` | 整数 | 上传上限 |
| `auto_sync_seconds` | 整数 | 自动同步的延迟 |
| `counts` | 对象 | （T13）`{items, later, week_added}`：这个令牌看得到的已入库文档数（没有私密权限时不算私密的）、待看里还没读的条数、最近 7 天入库的篇数（`week_added`，T21）。主页用它决定显示空库引导、“待看”入口上的数字和一行回顾 |
| `trash_days` | 整数 | （T20）回收站保留天数，0 是关闭。删除的确认框据此写“会先放进回收站，保留 N 天” |
| `case_sensitive_tags` | 字符串数组 | （T44）区分大小写的标签写法：内置的 ReAct、LoRA、LoRa、PaLM，加上 `kb.toml` 的 `[tags] case_sensitive`，排好序。网页和扩展认两个标签是不是同一个时用（规则同 `tags.norm_key`）；没有这一项（旧服务器）时它们用内置的 |

```bash
curl -s $KB/v1/me -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"name": "laptop", "scope": "write", "allow_private": false, "version": "0.4.0",
 "categories": [{"name": "dev", "count": 42, "description": "开发环境与工具", "local_only": false}],
 "max_upload_mb": 30, "auto_sync_seconds": 60, "counts": {"items": 42, "later": 3, "week_added": 5}, "trash_days": 30,
 "case_sensitive_tags": ["LoRA", "LoRa", "PaLM", "ReAct"]}
```

### 2.2 查找与阅读

#### POST /v1/find — 查找文档

实现：`App.find` → `search.find`。权限：read；`private: true` 时还要 `allow_private`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `query` | 字符串 | 是（有 `tag` 时否） | | 查询词。多个词是“且”的关系。以 `-` 开头的词会被去掉前导横线 |
| `tag` | 字符串或字符串数组 | 否 | | 只在带这个标签的文档里找〔T39〕。标签按 `kb tags` 的规则认（不分大小写，别名认成它指向的标签；文档上还是别名原来的写法时也算〔T40〕，给规范写法和给别名结果一样〔T95〕）。不带 `query` 时按日期列出这些文档（只列已经同步了的）。数组是几个标签，要同时带，最多 5 个〔T46〕；字符串就是一个标签，不按逗号拆。数组里有不是字符串的是 400 |
| `tag_any` | 字符串或字符串数组 | 否 | | 〔T64〕带其中任何一个标签就算；最多 5 个。认出来只剩一个时等于多给一个 `tag`。写法同 `tag`：字符串就是一个标签，不按逗号拆 |
| `tag_not` | 字符串或字符串数组 | 否 | | 〔T64〕不带这些标签；最多 5 个，库里没有的直接忽略。只给它、`tag` 和 `tag_any` 都没给时必须有 `query`，否则 400 |
| `category` | 字符串 | 否 | | 只在这个分类里找。必须是分类表里的名字，或内置的 `_collections`、`_links`、`_memo` |
| `type` | 字符串 | 否 | | 只找这种来源类型（文档头部的 `source_type`），见 6.2。不校验取值 |
| `trust` | 字符串 | 否 | | `own` 或 `external`。不校验取值 |
| `n` | 整数 | 否 | 5 | 返回条数，被夹到 1 到 20；只带 `tag`、不带 `query` 时夹到 1 到 50〔T40〕 |
| `deep` | 布尔 | 否 | false | 直接用语义检索（慢） |
| `private` | 布尔或 `"both"` | 否 | false | `true` 只查私密文档集合；`"both"` 普通和私密各查一次再合并，私密的结果带 `private: true`。两种都要令牌有 `allow_private` |
| `days` | 数字 | 否 | | 只要最近这么多天内更新或采集的 |
| `sort` | 字符串 | 否 | | 写 `new` 时按日期从新到旧排，其他值忽略 |

行为要点：

- 不带 `deep` 时先用关键词（`qmd search`）；零结果且 `[qmd] deep_fallback` 没关（默认开）时自动改用语义检索再试一次。这一次没跑成（多半是超时）而结果是空的时候，响应里多一个 `fallback_error`（原因，最长 200 字），文本提示改成“关键词没有找到；自动补的那一次语义检索没有跑成…”（T91）。
- 备忘（`source_type = memo`）默认不出现在结果里，除非 `type` 是 `memo` 或 `category` 是 `_memo`。
- `days` 和 `sort` 是在取回的前 25 条里再筛、再排，不是全库范围。
- 带 `tag` 和 `query`：带这个标签的文档的 ID 交给 QMD 做过滤（超过 2048 篇、或者有文档没有 ID 时改成取 25 条再筛；筛完不够数、QMD 那边又可能还有时，多要几倍再筛，关键词检索最多要到 400 条，语义检索最多 100 条〔T76〕）。只带 `tag`：不问 QMD，按更新日期（没有就用入库日期）从新到旧；`"both"` 合并时按入库日期。
- 每次查询记一行日志（`.kb/queries.jsonl`），`device` 是令牌名。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `mode` | 字符串 | `search`（关键词）、`query`（语义），或 `tag`（只带 `tag`、按日期列出） |
| `collection` | 字符串 | 查的是哪个 QMD 集合 |
| `results` | 数组 | 见下 |
| `tag`、`tag_docs` | 字符串、整数 | 带了 `tag` 时才有：展示用的标签写法（几个时用“、”连起来）、同时带这些标签的篇数（0 表示没有） |
| `tag_names`、`tag_missing` | 字符串数组 | 〔T46〕带了 `tag` 时才有：认出来的写法（顺序同给的，同一个只算一次）；库里一篇都没有的那几个（都有时是空数组；“含私密”时是两边都没有的）。`tag_docs` 是 0、`tag_missing` 是空数组，说明每个都有、只是没有文档同时带 |
| `tag_any_names`、`tag_any_missing`、`tag_not_names` | 字符串数组 | 〔T64〕带了 `tag_any` 或 `tag_not` 时才有：认出来的写法；`tag_any` 里库里一篇都没有的（“含私密”时是两边都没有的）；实际用上的“不带”的标签（“含私密”时是两边的并集）。旧版本的服务器没有这三项：客户端据此知道对方不认这两个参数 |

`results` 每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 文档 ID（10 位十六进制）；索引里没有时是空串 |
| `ref` | 字符串 | 相对路径形式的引用，如 `dev/xxx-259b28.md` |
| `title` | 字符串 | |
| `score` | 数字 / null | 相关度（经过属性微调，三位小数）；`mode` 是 `tag` 时为 null |
| `category` | 字符串 | |
| `source_type` | 字符串 | |
| `trust` | 字符串 | `own` / `external` / 空 |
| `status` | 字符串 | 文档头部的状态：`active`、`deprecated` 等 |
| `card_lines` | 整数 / null | 流程卡结束、原文开始的行号 |
| `unverified_count` | 整数 / null | 流程卡里“未在原文核实”的条数 |
| `line` | 整数 / null | 命中的行号 |
| `snippet` | 字符串 | 命中处的一小段 |
| 可选字段 | | 有值才出现：`source_url`、`repo`、`stars`、`pushed_at`、`archived`、`stale`、`note`、`verified_at`、`applies_to`、`link_dead`、`excerpt`、`captured_at`、`origin_url`、`origin_title`（图片的来源页面〔T10〕）、`code_blocks`（代码块个数〔T13〕）、`tags`（字符串数组，库里这篇头部现在的标签〔T40〕） |

错误：400 `查询不能为空`（`query` 和 `tag` 都没有）、`没有分类 '...'`；500 找不到 qmd 命令；502 qmd 失败；504 语义检索超时。

```bash
curl -s $KB/v1/find -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"query": "CUDA out of memory", "category": "dev", "n": 3}'
```

```json
{"mode": "search", "collection": "tech-kb", "results": [
  {"id": "259b28a8a8", "ref": "dev/cuda-oom-259b28.md", "title": "CUDA 显存不足的排查", "score": 0.912,
   "category": "dev", "source_type": "md", "trust": "own", "status": "active", "card_lines": 31,
   "unverified_count": 0, "line": 66, "snippet": "RuntimeError: CUDA out of memory ...",
   "captured_at": "2026-03-02"}]}
```

#### GET /v1/docs/<引用> — 读文档

实现：`App.read` → `search.read`。权限：read。

`<引用>` 可以是：文档 ID 或它的前缀（4 到 10 位十六进制，匹配到多篇时报 400）、`find` 结果里的 `ref` 相对路径、或 `qmd://<集合>/<路径>`。路径里的 `/` 不用转义。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `from` | 整数 | | 从第几行开始读（从 1 数） |
| `count` | 整数 | 80 | 读多少行。只有同时给了 `from` 才生效 |
| `raw` | `1` / `true` | | 跳过流程卡，从原文开头读 120 行 |
| `all` | `1` / `true` | | 读全文。优先级最高 |
| `private` | `1` / `true` | | 读私密文档时必须写，且令牌要有 `allow_private` |
| `blocks` | `1` / `true` | | 不把围栏代码块劈开（T83，见下）。不写时和以前一样，按行数硬切 |

优先级：`all` > `from` > `raw` > 默认。默认只返回流程卡（跳过文件头部的元数据）。
`from` / `raw` / 默认方式一次最多返回 2000 行；`all` 不截断。原链接失效的文档带 `link_dead: true`；状态是 `gone` 但文档还在的条目可以按 ID 读。

`blocks=1`（T83；网页的“读原文”“继续读”带着它）：一段的结尾落在围栏代码块里时，往后延到这个代码块的结束围栏，最多多给 400 行，`end` 是延过之后的行号；
代码块比这还长，就在 `text` 末尾补一行结束围栏。一段的开头落在代码块里（上一段就是这么切的）时，在 `text` 开头补上那个代码块的开始围栏。
补的行不算进 `start`、`end`：下一段照旧从 `end + 1` 读。命令行和 MCP 不带这个参数。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `ref` | 字符串 | 相对路径 |
| `private` | 布尔 | 这篇是不是私密文档 |
| `start` / `end` | 整数 | 实际返回的行范围（含两端） |
| `total` | 整数 | 全文行数 |
| `card_lines` | 整数 | 流程卡结束的行号（文档头部 `raw_start_line`；没有时取 60 和总行数里小的） |
| `text` | 字符串 | 内容，行之间用 `\n` |
| `link_dead` | 布尔 | 原链接已失效时才有，值是 `true` |
| `id`、`assets` | 字符串、对象 | 返回的这段正文里有存在本地的图片时才有：文档 ID，和 `{正文里的图片地址: 文件名}`〔T6a〕 |
| `note`、`stars`、`pushed_at`、`archived`、`stale` | | 文档头部里有值才有（从头部现取）：用户备注、星标数、最近提交、已归档、久未更新〔T37〕 |

错误：404 `找不到文档 ...`、`... 还没有入库（现在是“待确认”）`（状态用中文说法，T83）；400 前缀匹配到多篇；403 `这是私密文档。...`。

```bash
curl -s "$KB/v1/docs/259b28a8a8?from=60&count=40" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"ref": "dev/cuda-oom-259b28.md", "private": false, "start": 60, "end": 99, "total": 214,
 "card_lines": 31, "text": "## 现象\n..."}
```

#### GET /v1/topics — 分类表

实现：`search.topics`。权限：read。无参数。

返回 `{"topics": [...]}`，每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | 字符串 | 分类名 |
| `count` | 整数 | 这个分类目录下的文档数 |
| `description` | 字符串 | 说明 |
| `local_only` | 布尔 | 是不是“仅本地模型处理”的分类 |

用户定义的分类全部列出（包括 0 篇的）；内置分类 `_collections`、`_links`、`_memo` 只在有文档时出现。

```bash
curl -s $KB/v1/topics -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"topics": [{"name": "dev", "count": 42, "description": "开发环境与工具", "local_only": false},
            {"name": "_links", "count": 3, "local_only": false, "description": "网址：只收藏了链接本身，按主题合并成篇"}]}
```

### 2.3 添加：POST /v1/add

实现：`App.add`、`App._add_direct`、`App._base_options`、`App._run_add`。权限：write。

一个路径承担七种形态，按请求体里出现的字段判断，**判断顺序如下**（前面的命中就不再往后看）：

| 顺序 | 形态 | 判断条件 | 是否调用模型 | 是否支持 `async` |
|---|---|---|---|---|
| 1 | 备忘 | 有 `memo` 字段（不是 null） | 否 | 否（忽略） |
| 2 | 书签文件 / 网址清单文件存为网址 | 有 `content_b64`，且内容是浏览器书签文件，或 `bookmark: true` 且文件名后缀是 `.txt .html .htm .md .url .urls .list` | 否 | 否（忽略） |
| 3 | 存为网址 | `bookmark: true`，没有 `content_b64` | 否 | 否（忽略） |
| 4 | 浏览器送来的页面 / 选中内容 | 有 `html` 字段 | 是 | 是 |
| 5 | 上传文件 | 有 `content_b64` | 是 | 是 |
| 6 | 网址（由中心机抓取） | 有 `urls` 或 `url` | 是 | 是 |
| — | 都没有 | | | 400 `需要 url、urls、url+html 或 filename+content_b64 之一` |

#### 公共字段（所有形态都先解析）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `category` | 字符串 | | 指定分类，跳过模型分类。必须在分类表里，否则 400 `没有分类 '...'` |
| `tags` | 数组或逗号分隔的字符串 | `[]` | 中英文逗号都认。最多 10 个，每个截到 40 字符。既不是数组也不是字符串 → 400 |
| `private` | 布尔 | false | 私密：只交给本地模型。和 `memo`、`bookmark` 一起用会报 400 |
| `force` | 布尔 | false | 忽略去重，重新处理 |
| `note` | 字符串 | `""` | 用户备注，截到 500 字符 |
| `later` | 布尔 | false | 同时放进待看队列（结果是 `archived`、`review`、`unchanged` 的条目被标为未读） |
| `selection` | 布尔 | false | 只和 `html` 一起有意义：这是页面上选中的一段，单独成篇 |
| `bookmark` | 布尔 | false | 存为网址（只存链接，不抓正文） |
| `topic` | 字符串 | `""` | 存为网址时归到哪个主题，截到 60 字符；空则“未分组” |
| `async` | 布尔 | false | 排队处理，立即返回任务号（形态 4、5、6） |
| `job` | 字符串 | | 只和 `async` 一起用：12 位小写十六进制。给了就用它当任务号（用来把多次提交归到同一个任务），格式不对则服务器另生成 |
| `title` | 字符串 | | 只在 `async` + `html` 时用作任务的显示名（截到 120 字符），不影响入库后的标题 |
| `trust` | 字符串 | | `own` 或 `external`，覆盖按来源判断的可信度；其他值 400 `trust 只能是 own 或 external` |
| `no_llm` | 布尔 | false | 不调用模型（要同时给 `category`） |
| `dry_run` | 布尔 | false | 只列出将处理的来源，不入库；结果的 `status` 是 `would_process` |
| `describe` | 布尔 | false | 只和 `bookmark` 一起有意义：让模型给新存的网址补写简介和标签，在后台做，返回里多一个 `job`。只认布尔 `true`。见 5.2〔T10〕 |
| `page` | 对象 | | 只和 `bookmark` 一起、并且恰好一个网址时有意义：`{description, excerpt, icon}`。见 5.2〔T10〕 |
| `origin_url` / `origin_title` | 字符串 | | 图片所在的页面和它的标题；`origin_url` 不是 `http(s)` 网址时两个都丢掉。只对图片起作用。见 5.2〔T10〕 |
| `code_normalized` | 布尔 | false | 只和 `html` 一起有意义：扩展已经把代码块归一化了。只认布尔 `true`。见 5.2〔T4〕 |

`dry_run`、`no_llm` 和 `memo`、`bookmark` 一起用 → 400 `备忘和网址是直接保存的，不支持 dry_run 和 no_llm`；上传的是书签文件（形态 2，没带 `bookmark: true` 也算）时一样〔T55〕。命令行的 `--workers` 没有对应字段。

#### 同步返回（形态 4、5、6，不带 `async`）

```json
{"counts": {"archived": 1}, "results": [ {...} ]}
```

`counts` 是按 `status` 统计的条数。`results` 每项只包含有值的字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 文档 ID |
| `source` | 字符串 | 网址；上传的文件只给文件名（不给服务器上的路径） |
| `status` | 字符串 | 见 6.1：`archived`、`review`、`unchanged`、`duplicate`、`blocked_private`、`blocked_sensitive`、`failed`、`gone` |
| `title` | 字符串 | |
| `path` | 字符串 | 文档相对知识库目录的路径 |
| `category` | 字符串 | |
| `privacy` | 字符串 | `external`（可外发）或 `local`（私密） |
| `reasons` | 字符串数组 | 进待确认或被拦下的原因 |
| `error` | 字符串 | 失败原因 |
| `of` | 字符串 | `duplicate` 时：和哪篇文档内容相同 |

单个来源失败不会让整个请求失败：HTTP 仍是 200，那一条的 `status` 是 `failed`。

**库里已有的那一条是私密的、令牌没有 `allow_private`（T77）**：不处理，那一条 `status: "failed"`、`error: "这是私密文档，当前令牌没有私密权限"`，不带标题、路径、分类；请求里只有这一个来源（且不是 `async`）时整个请求回 403。被拦下还没处理的草稿在用户决定前也按私密算。提交的人有没有私密权限由令牌定，请求体里写 `allow_private` 没有用。

#### 异步返回（形态 4、5、6，带 `async: true`）

```json
{"job": "3f9c0a12b7de", "queued": 2}
```

`queued` 是这次排进去的 task 数。之后用 `GET /v1/jobs/<job>` 轮询。

#### 形态 1：备忘 `memo`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `memo` | 字符串 | 是 | 原样保存。第一行当标题（超过 40 字截断）。最多 20000 字符 |
| `tags`、`later` | | 否 | 见公共字段。其余公共字段不起作用 |

- 存进内置分类 `_memo`，类型 `memo`，不清洗、不分类、不写流程卡。
- ID 是内容 SHA-256 的前 10 位；内容完全相同再存一次返回 `unchanged`。
- 内容里像是有敏感信息时**不拦**，只在 `reasons` 里提醒。
- 结果项字段：`id`、`status`（`archived` / `unchanged`）、`title`、`category`、`path`（新建时）、`reasons`（有提醒时）、`hint`（有提醒时：像哪一类敏感信息，如 `credential`、`api_key`，见 7.7〔T17〕）。

错误：400 `备忘是空的`、`备忘最多 20000 字...`、`备忘和网址不支持“私密”...`。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"memo": "路由器后台密码在抽屉里\n第二行", "tags": "家"}'
```

```json
{"counts": {"archived": 1}, "results": [
  {"id": "8c1d0e5f2a", "status": "archived", "title": "路由器后台密码在抽屉里", "category": "_memo",
   "path": "raw_mds/_memo/20261206-路由器后台密码在抽屉里-8c1d0e.md"}]}
```

#### 形态 3：存为网址 `bookmark: true`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `bookmark` | 布尔 | 是 | `true` |
| `links` | 对象数组 | 三选一 | 每项 `{url, title?, note?, tags?}`。`title` 截到 200，`note` 截到 300；`tags` 是字符串数组（T13），这个网址的用户标签，最多 10 个。不是对象的项被忽略 |
| `urls` | 字符串数组 | 三选一 | 只有网址。只有一个网址时，公共字段 `note` 作为它的说明 |
| `url` | 字符串 | 三选一 | 单个网址。`urls` 非空时它被忽略；用它时公共字段 `note` 也作为说明〔T55〕 |
| `topic` | 字符串 | 否 | 主题 |
| `tags` | 数组或字符串 | 否 | （T13）这次请求里每个网址都加上的用户标签；和 `links[i].tags` 合并去重。规则见 04 的 7.3 |

- `links` 和 `urls` / `url` 可以同时给，会合并。
- 同一主题的链接合并在一篇“网址：<主题>”文档里（内置分类 `_links`，类型 `link`），每行一条。已经在那篇里的跳过。
- 没有标题的链接，服务器会去取网页标题，一次请求最多取 10 个。
- 用户标签存的时候就写进那一行的“标签：”续行；`describe: true` 时模型的标签补在后面。服务器**不**从 `note` 里猜标签：“旁边的字认成标签”是客户端（网页、`kb link`）在提交前做的，认出来的放进 `tags`。

返回比其他形态多 `added`、`duplicate`、`topics` 三个顶层字段，补写简介时还有 `job`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `counts` | 对象 | 按主题文档的状态统计 |
| `results` | 数组 | 每个主题一项：`id`、`status`（`archived` 有新增 / `unchanged` 全重复）、`title`、`category`、`added`、`duplicate`、`reasons` |
| `added` | 整数 | 一共新增多少条链接 |
| `duplicate` | 整数 | 多少条已经有了 |
| `topics` | 整数 | 涉及几个主题 |
| `job` | 字符串 | 带了 `describe: true` 且确实排了补写任务时才有（见 5.2）〔T10〕 |

错误：400 `没有找到可以保存的网址`、`备忘和网址不支持“私密”...`。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"bookmark": true, "topic": "工具", "links": [
        {"url": "https://example.com/a", "title": "甲"},
        {"url": "https://example.com/b", "title": "乙", "note": "说明"}]}'
```

```json
{"counts": {"archived": 1}, "results": [
  {"id": "a4f09b3c11", "status": "archived", "title": "网址：工具", "category": "_links",
   "added": 2, "duplicate": 0, "reasons": ["新增 2 条"]}],
 "added": 2, "duplicate": 0, "topics": 1}
```

#### 形态 2：上传书签文件或网址清单，存为网址

字段同“上传文件”（`filename` + `content_b64`）。满足下面任一条件就走这条路，不抓正文：

- 文件内容开头 2048 字节里有 `NETSCAPE-Bookmark-file`（Chrome、Edge、Firefox、Safari 导出的书签）。不需要 `bookmark: true`。
- `bookmark: true`，且 `filename` 后缀是 `.txt .html .htm .md .url .urls .list` 之一。

书签文件按文件夹分主题（取最里面两层，用 ` - ` 连接；“书签栏”这类根文件夹不算）；给了 `topic` 时全部归到它。
返回同形态 3。带 `dry_run`、`no_llm` → 400 `备忘和网址是直接保存的，不支持 dry_run 和 no_llm`；带 `private: true` → 400 `备忘和网址不支持“私密”...`，什么都不存〔T55〕。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d "{\"filename\": \"bookmarks.html\", \"content_b64\": \"$(base64 -w0 bookmarks.html)\"}"
```

```json
{"counts": {"archived": 2}, "results": [
  {"id": "5b7e2d9a40", "status": "archived", "title": "网址：开发", "category": "_links", "added": 2, "duplicate": 0, "reasons": ["新增 2 条"]},
  {"id": "0d3c6f1e88", "status": "archived", "title": "网址：未分组", "category": "_links", "added": 1, "duplicate": 0, "reasons": ["新增 1 条"]}],
 "added": 3, "duplicate": 0, "topics": 2}
```

#### 形态 4：浏览器送来的页面 `url` + `html`

浏览器扩展用：页面已经在浏览器里渲染好，中心机不再去抓。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `url` | 字符串 | 是 | 页面网址。不是合法网址 → 400 `提交页面内容时必须同时给出 url` |
| `html` | 字符串 | 是 | 页面 HTML 文本。服务器统一存成 UTF-8，并把里面的 charset 声明改成 UTF-8 |
| `selection` | 布尔 | 否 | `true` 表示这是选中的一段：单独成篇（来源标识是网址加 `#sel-<内容指纹>`），不覆盖同一网址的整页文档 |
| `title` | 字符串 | 否 | 只影响异步任务的显示名 |

这种形态总是按 `force` 处理（同一网址再存一次会重新处理）。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"url": "https://example.com/post", "html": "<html><body><h1>标题</h1><p>正文……</p></body></html>",
       "async": true, "title": "标题", "later": true}'
```

```json
{"job": "3f9c0a12b7de", "queued": 1}
```

#### 形态 5：上传文件 `filename` + `content_b64`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `filename` | 字符串 | 否 | 默认 `upload.txt`。只取文件名部分，特殊字符换成 `_`，截到 120 字符，再把后缀前面的部分截到 100 字符。后缀决定怎么处理 |
| `content_b64` | 字符串 | 是 | 标准 Base64（严格校验） |

支持的后缀：

- 文档：`.html .htm .mhtml .pdf .docx .txt .text .md .markdown .png .jpg .jpeg .webp .gif`（`convert.EXT_KIND`）
- 链接清单：`.txt .text .url .urls .list`（`linklist.LIST_EXT`）。`.url .urls .list` 一律当清单；`.txt .text` 里网址行占一半以上时当清单。清单会展开成多条，每条网址各抓一次正文，并生成一页清单索引（分类 `_collections`）。

上传的文件先存到 `.kb/uploads/<令牌名>/<内容哈希前 8 位>/<文件名>`：同名不同内容的两个文件各存各的。处理成功后这个临时文件会被删掉（原件另存在 `sources/`）；失败或“私密未处理”的留着供重试。

错误：400 `不支持的文件类型：...`、`content_b64 不是合法的 Base64`、`文件是空的`。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d "{\"filename\": \"a.md\", \"content_b64\": \"$(base64 -w0 a.md)\", \"category\": \"dev\"}"
```

```json
{"counts": {"archived": 1}, "results": [
  {"id": "1e4b7c9d02", "source": "a.md", "status": "archived", "title": "用 venv 管理环境",
   "path": "raw_mds/dev/yong-venv-1e4b7c.md", "category": "dev", "privacy": "external", "reasons": []}]}
```

被敏感信息检查拦下时（测试 `test_sensitive_upload_is_held_then_released_from_admin`）：

```json
{"counts": {"blocked_sensitive": 1}, "results": [
  {"id": "77a0c3e5b1", "source": "id.md", "status": "blocked_sensitive", "title": "证件信息",
   "path": "review/zheng-jian-77a0c3.md", "category": "", "privacy": "local",
   "reasons": ["含敏感信息，已拦下，没有发往任何模型：身份证号 1 处"]}]}
```

被拦下的条目在决定之前按私密对待（`privacy` 是 `local`，`category` 是空串）。`reasons` 里“：”后面的具体写法由 `sensitive.summarize` 生成，示例里的只是示意。之后用 `POST /v1/items/<id>/release` 决定怎么处理。

#### 形态 6：网址 `urls` / `url`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `urls` | 字符串数组 | 二选一 | 不是合法网址的项被丢掉；去重后取前 200 个 |
| `url` | 字符串 | 二选一 | 单个网址。`urls` 非空时它被忽略 |

GitHub 仓库地址会按“项目”处理（类型 `repo`）。默认拒绝抓取内网地址，除非启动时加了 `kb serve --allow-internal-fetch`。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"urls": ["https://example.com/a", "https://github.com/owner/repo"], "tags": ["工具"], "async": true}'
```

```json
{"job": "9a1b2c3d4e5f", "queued": 2}
```

### 2.4 条目

`<id>` 在路由里要求是 4 到 10 位小写十六进制。**但 `GET`、`POST .../edit`、`DELETE` 这三个要写完整的 10 位 ID**（内部按完整 ID 查），只有 `release` 接受前缀。见 6.3 第 8 条。
`/edit` 后缀只有 `POST` 认：`GET /v1/items/<id>/edit`、`DELETE /v1/items/<id>/edit` 是 404。

这组接口面向“提交的人自己”：write 权限即可。私密条目还要 `allow_private`。已删除的条目一律 404 `没有这篇文档`；`release` 例外，回 409（状态不是被拦下的）。

#### GET /v1/items/<id> — 查看一条

实现：`App.item` → `webadmin.item_detail`。权限：write。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | |
| `status` | 字符串 | 见 6.1 |
| `title` | 字符串 / null | |
| `category` | 字符串 / null | |
| `privacy` | 字符串 / null | `external` / `local` |
| `kind` | 字符串 | 状态库里的类型，见 6.2 |
| `source_key` | 字符串 | 来源标识：网址、`file:<文件名>`（状态库里存的是服务器上的绝对路径，接口只给文件名）、`memo:<id>`、`links:<主题>` |
| `source` | 字符串 | 便于显示的来源：文件只留文件名，其余同 `source_key` |
| `doc_path` | 字符串 / null | 文档相对路径 |
| `reasons` | 字符串 / null | 进待确认的原因。**这里是一个字符串**（多条用 `；` 连接），和 `/v1/add` 里的数组不同 |
| `error` | 字符串 / null | |
| `added_at` / `updated_at` | 时间戳 | |
| `later` | 整数 | 0 不在待看队列，1 未读，2 已读 |
| `preview` | 字符串 | 文档文件的前 30000 字符（含头部元数据）；没有文件时是空串 |
| `preview_note` | 字符串 | 预览被截断或不显示时的说明 |
| `assets` | 对象 | 存到本地的正文图片 `{"<正文里的图片地址>": "<文件名>", …}`，只列存下来的；没有（或没有文档文件）时是 `{}`〔T6a〕 |
| 下面这些只在文档文件存在时出现 | | |
| `note` | 字符串 | 用户备注 |
| `tags` | 字符串数组 | |
| `trust` | 字符串 | `own` / `external` |
| `body` | 字符串 / null | 正文（不含头部元数据）。超过 400000 字符时是 null，表示太长、不在网页里改 |
| `previous_sources` | 字符串数组 | 文档头部的 `previous_versions`：重新抓取时留下的旧**原件**记录。不是“正文旧版”（正文旧版见 5.3）〔T6〕 |
| `captured_at` | 字符串 | 采集日期 |
| `link_dead` | 布尔 | 原链接是否已失效 |
| `excerpt` | 布尔 | 是不是网页上选中的一段 |
| `origin_url` / `origin_title` | 字符串 | 图片所在的页面和它的标题，没有时是空串〔T10〕 |
| `code_blocks` / `code_sha256` | 整数 / 字符串 | 文档头部的代码块个数和指纹，没有时是 0 和空串〔T3〕 |

```bash
curl -s $KB/v1/items/1e4b7c9d02 -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "1e4b7c9d02", "status": "archived", "title": "用 venv 管理环境", "category": "dev", "privacy": "external",
 "kind": "md", "source_key": "file:a.md", "doc_path": "raw_mds/dev/yong-venv-1e4b7c.md",
 "reasons": null, "error": null, "added_at": 1796500000.1, "updated_at": 1796500000.1, "source": "a.md", "later": 0,
 "preview": "---\nid: \"1e4b7c9d02\"\n...", "preview_note": "", "assets": {}, "note": "", "tags": ["示例"], "previous_sources": [],
 "captured_at": "2026-12-06", "link_dead": false, "excerpt": false, "origin_url": "", "origin_title": "",
 "code_blocks": 0, "code_sha256": "", "body": "# 用 venv 管理环境\n...", "trust": "own"}
```

#### POST /v1/items/<id>/edit — 编辑一条

实现：`App.item` → `manage.edit_item`、`manage.move_item`。权限：write。
`POST /v1/items/<id>`（不带 `/edit`）是 404。

所有字段都可选，给了哪个改哪个：

| 字段 | 类型 | 说明 |
|---|---|---|
| `title` | 字符串 | 空白压成一个空格，截到 80 字符。空串被忽略 |
| `note` | 字符串 | 备注，截到 500 字符。传空串是清空 |
| `tags` | 数组或逗号分隔的字符串 | **整体替换**。去重、去空白，最多 10 个 |
| `body` | 字符串 | 新的正文（不含头部元数据）。不能为空，最长 2000000 字符。和原来一样时不算改动。改了正文的文档 `trust` 变成 `own` |
| `category` | 字符串 | 换分类。只有已入库的可以换；必须在分类表里。移进“仅本地”分类会变私密；私密的移到普通分类仍然私密（这个接口没有放宽的选项） |
| `later` | 字符串 | `todo` 放进待看、`done` 标为已读、`none` 移出待看。空串当没给；其他值 400 |

只有 `archived` 和 `review` 状态的条目可以改标题、备注、标签、正文。

返回（只包含有值的字段）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | |
| `status` | 字符串 | |
| `message` | 字符串 | `已保存`、`没有改动`、`已放进待看`、`已标为已读`、`已移出待看` |
| `category` | 字符串 | 换了分类时 |
| `title` / `note` / `tags` | | 实际写入的值（只回传这次改了的） |
| `body_changed` | 布尔 | 这次是否改了正文 |

错误：404 没有这篇文档、文档文件已不存在；403 私密文档；409 状态不允许（`... 的状态是 ...，没有可以修改的文档`、`只有已入库的文档可以改分类`；“已失效”的文档还在，算已入库，T98）；400 `正文不能为空...`、`正文太长`、`没有要修改的内容`、`没有分类 '...'`、`title 应该是文字`（`note`、`body` 同）、`tags 应该是数组或逗号分隔的文字`、`later 只能是 todo、done 或 none`；423 写入锁被占。

```bash
curl -s $KB/v1/items/1e4b7c9d02/edit -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"title": "新标题", "tags": "python，venv", "category": "deploy"}'
```

```json
{"id": "1e4b7c9d02", "status": "archived", "message": "已保存", "category": "deploy",
 "title": "新标题", "tags": ["python", "venv"], "body_changed": false}
```

#### DELETE /v1/items/<id> — 删除一条

实现：`App.item` → `manage.remove_item`。权限：write。

删掉索引目录里的副本；文档文件和它的正文旧版（`versions/<id>/`）移进回收站（`.kb/trash/<id>/`，见 7.4）〔T20〕。回收站关着（`[trash] keep_days = 0`）时这两样直接删掉。状态库里留一条 `removed` 记录（这样链接清单再次导入时不会把它抓回来）。
`sources/` 里的原件保留——要不进回收站、连原件一起删，用管理接口的 `?purge=1`。

返回：`id`、`status`（固定 `removed`）、`message`、`trashed`（进了回收站为真〔T20〕）。进了回收站时 `message` 是 `已删除《标题》，N 天内可以在回收站找回`，否则是 `已删除 标题`（没有标题时用 ID）。

```bash
curl -s -X DELETE $KB/v1/items/1e4b7c9d02 -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "1e4b7c9d02", "status": "removed", "message": "已删除《新标题》，30 天内可以在回收站找回", "trashed": true}
```

#### POST /v1/items/<id>/release — 处理被拦下的内容

实现：`Handler._handle` → `manage.release_item`。权限：write。`<id>` 可以是前缀。
只对 `blocked_sensitive`（含敏感信息、被拦下）的条目有效。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `action` | 字符串 | 是 | `local` 不外发：按私密处理，只交给本地模型；`redact` 打码：把命中的片段换成占位文字后照常处理；`allow` 是误报：原样照常处理；`reject` 丢弃 |

返回（只包含有值的字段）：`id`、`status`、`message`、`category`、`privacy`、`title`、`reasons`（数组）、`trashed`（只在 `reject` 时有：进了回收站为真〔T20〕）。
`status` 可能是 `archived`、`review`、`blocked_private`（转为私密但没有可用的本地模型）、`rejected`，或重新处理时的其他结果（如 `failed`）。

错误：400 `处理方式只能是 local、redact、allow 或 reject`、ID 前缀匹配到多条；404 ID 不存在、被拦下的文件或留存的原件已不存在；409 `... 的状态是 ...，不是被拦下的文档`。

只有提交这条内容的令牌（状态库 `items.device`）和管理令牌可以处理；别的令牌 → 403 `这条内容不是用这个令牌提交的；请用提交它的设备处理，或到管理后台处理`。不检查 `allow_private`（被拦下的内容还没成为文档）。

```bash
curl -s $KB/v1/items/77a0c3e5b1/release -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"action": "redact"}'
```

```json
{"id": "77a0c3e5b1", "status": "archived", "message": "已入库（已打码）", "category": "personal",
 "privacy": "external", "title": "证件信息", "reasons": []}
```

### 2.5 最近与待看：GET /v1/recent

实现：`App.recent`。权限：read。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `n` | 整数 | 8 | 条数，夹到 1 到 50 |
| `days` | 数字 | | 只要最近这么多天添加的 |
| `type` | 字符串 | | 类型。四个网页上的名字会映射：`web`→`web`、`html`；`note` 或 `md`→`md`、`txt`；`link`→`link`、`collection`。其他值按状态库里的 `kind` 原样匹配（如 `repo`、`memo`、`pdf`、`image`、`docx`） |
| `category` | 字符串 | | 只要这个分类的 |
| `q` | 字符串 | | 标题或来源里包含这个词（不分大小写） |
| `later` | 字符串 | | `1`：只列待看队列里未读的，**先存的在前**；`all`：未读和已读都列，新的在前；不写：不按待看筛选 |

可见范围：

- 已删除的永远不出现。
- read 令牌只看到 `archived`；write 及以上能看到所有未删除的状态（待确认、失败等）。
- 没有 `allow_private` 的令牌看不到私密条目。

返回 `{"items": [...]}`，按添加时间排序，每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` / `status` / `title` / `kind` / `category` | | 同条目字段 |
| `added_at` / `updated_at` | 时间戳 | |
| `later` | 整数 | 0 / 1 / 2 |
| `source` | 字符串 | 文件只留文件名，其余是来源标识 |

```bash
curl -s "$KB/v1/recent?later=1&n=20" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"items": [{"id": "1e4b7c9d02", "status": "archived", "title": "用 venv 管理环境", "kind": "md", "category": "dev",
            "updated_at": 1796500000.1, "added_at": 1796500000.1, "later": 1, "source": "a.md"}]}
```

把一条标为已读：`POST /v1/items/<id>/edit {"later": "done"}`。

### 2.6 导入预览：POST /v1/import/preview

实现：`App.import_preview` → `quick.known_urls`。权限：write。
导入一批网址之前，先看其中多少已经在库里。只读，不写入任何东西。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `urls` | 字符串数组 | 是 | 取前 5000 个；不是合法网址的被丢掉 |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | 整数 | 合法网址的个数 |
| `known` | 整数 | 其中已在库里的：作为文档已入库或待确认，或已经在某篇“网址”文档里 |

```bash
curl -s $KB/v1/import/preview -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"urls": ["https://example.com/a", "https://nowhere.example/z"]}'
```

```json
{"total": 2, "known": 1}
```

真正导入用 `POST /v1/add`（`bookmark: true` + `links`，或上传书签文件）。

### 2.7 任务进度：GET /v1/jobs/<job>

实现：`App.job`。权限：write。只有提交这个任务的令牌和管理令牌取得到；别的令牌得到 404，和任务不存在一样。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `job` | 字符串 | 任务号 |
| `done` | 布尔 | 所有 task 都是 `done` 或 `failed` 时为 true |
| `tasks` | 数组 | 每项字段见 1.9 |

错误：404 `没有这个任务`。

```bash
curl -s $KB/v1/jobs/9a1b2c3d4e5f -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"job": "9a1b2c3d4e5f", "done": false, "tasks": [
  {"id": 41, "kind": "add", "label": "https://example.com/a", "status": "done", "device": "laptop",
   "created_at": 1796500000.1, "finished_at": 1796500012.8,
   "results": [{"id": "c0ffee1234", "source": "https://example.com/a", "status": "archived", "title": "示例",
                "path": "raw_mds/reading/shi-li-c0ffee.md", "category": "reading", "privacy": "external", "reasons": []}],
   "total": 1, "error": null, "rc": null, "message": null},
  {"id": 42, "kind": "add", "label": "https://github.com/owner/repo", "status": "running", "device": "laptop",
   "created_at": 1796500000.2, "finished_at": null, "results": [], "total": null, "error": null, "rc": null, "message": null}]}
```

### 2.8 提醒

实现：`App.reminders` → `kb/remind.py`。权限：全部 write。提醒不进索引，Agent 查不到，只读令牌看不到。

提醒对象（`remind.view`）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 8 位十六进制 |
| `text` | 字符串 | 去掉时间词之后的内容 |
| `due_at` | 时间戳 | 到期时间 |
| `recur` | 字符串 | 重复规则：空串（不重复）、`daily`、`weekdays`、`weekly`、`monthly:<几号>`、`yearly`（2 月 29 日建的每年提醒存成 `yearly:29`，平年落在 2 月 28 日） |
| `recur_label` | 字符串 | 给人看的：`不重复`、`每天`、`每个工作日`、`每周`、`每月 1 号`、`每年` |
| `status` | 字符串 | `todo` / `done` |
| `created_at` | 时间戳 | |
| `done_at` | 时间戳 / null | |
| `overdue` | 布尔 | 未完成且已到期 |

时区：解析“明天 9 点”这类话时需要知道调用方的时区。用 `tz_offset` 传，含义同 JavaScript 的 `getTimezoneOffset()`（UTC 减本地，单位分钟；北京时间是 `-480`）。POST 时放请求体，也可以放查询参数。不传就用中心机的时区。
另外可以带 `tz`：时区名（`Intl.DateTimeFormat().resolvedOptions().timeZone` 给的，如 `Europe/Berlin`）。中心机认得这个名字时用它，不认得就退回 `tz_offset`。有夏令时的地方要带它：只凭偏移，跨切换日的时间会差一小时。网页每次都带。

#### GET /v1/reminders — 列出提醒

| 查询参数 | 默认 | 说明 |
|---|---|---|
| `which` | `todo` | `todo` 未完成（按到期时间）；`due` 已到期未完成；其他任何值（惯例写 `all`）是全部，未完成在前 |
| `q` | | 内容里包含这个词（不分大小写） |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `reminders` | 数组 | 最多 500 条 |
| `todo` | 整数 | 未完成的总数（不受 `which`、`q` 影响） |
| `due` | 整数 | 其中已到期的 |
| `push` | 布尔 | 是否配置了推送地址 |

```bash
curl -s "$KB/v1/reminders?which=due" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"reminders": [{"id": "4e9a1c07", "text": "吃药", "due_at": 1796499940.0, "recur": "daily", "recur_label": "每天",
                "status": "todo", "created_at": 1796490000.0, "done_at": null, "overdue": true}],
 "todo": 2, "due": 1, "push": false}
```

#### POST /v1/reminders/parse — 只解析，不保存

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `text` | 字符串 | 是 | 一句带时间的话 |
| `tz_offset` | 整数 | 否 | 见上 |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `due_at` | 时间戳 / null | 没看出时间时是 null |
| `recur` / `recur_label` | 字符串 | |
| `text` | 字符串 | 去掉时间词之后的内容 |
| `matched` | 字符串数组 | 被识别为时间的片段 |
| `in_past` | 布尔 | 0.6.0 起。认出的时间已经过了，而且不该替人挪（“今天 8 点”“2026-11-20”）。这时 `due_at` 是那个已过的时间；拿同一句话去 `POST /v1/reminders` 会得到 400 |

```bash
curl -s $KB/v1/reminders/parse -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"text": "每月 1 号 备份路由器", "tz_offset": -480}'
```

```json
{"due_at": 1798765200.0, "recur": "monthly:1", "recur_label": "每月 1 号", "text": "备份路由器", "matched": ["每月 1 号"], "in_past": false}
```

#### POST /v1/reminders — 新建

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `text` | 字符串 | 是 | 一句带时间的话。保存的内容是去掉时间词之后的部分，截到 500 字符 |
| `due` | 数字 | 否 | 直接指定到期时间戳，优先于从 `text` 里解析出来的 |
| `recur` | 字符串 | 否 | 直接指定重复规则，优先于解析出来的。只写 `monthly` 时自动补成 `monthly:<到期那天的日>` |
| `tz_offset` | 整数 | 否 | |

返回：提醒对象 + `"message": "已设好提醒"`。

错误：400 `提醒是空的`、`没有看出时间。...`、`这个时间已经过了（2026-11-23 周一 08:00）。改个时间再存`（0.6.0 起：句子里认出的时间已过；显式传了 `due` 时不检查）、`不认识的重复规则：...`、`时间格式不对`、`时间不对`（到期时间不在 2100 年以前）。

```bash
curl -s $KB/v1/reminders -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"text": "半小时后 关火", "tz_offset": -480}'
```

```json
{"id": "b72f0d15", "text": "关火", "due_at": 1796501800.0, "recur": "", "recur_label": "不重复", "status": "todo",
 "created_at": 1796500000.0, "done_at": null, "overdue": false, "message": "已设好提醒"}
```

#### POST /v1/reminders/<id> — 完成、恢复、推迟、修改、删除

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `action` | 字符串 | 是 | 见下表 |
| `minutes` | 数字 | 否 | `snooze`：推迟多少分钟，默认 60，最少 1 |
| `due` | 数字 | 否 | `snooze`：直接推迟到这个时间戳（优先于 `minutes`）；`edit`：新的到期时间 |
| `text` | 字符串 | 否 | `edit`：新的内容，截到 500 字符 |

| `action` | 效果 | `message` |
|---|---|---|
| `done` | 不重复的：标为完成。重复的：排到下一次，`status` 仍是 `todo` | `已完成` / `已完成，下一次 <时间>` |
| `undo` | 恢复为未完成 | `已恢复` |
| `snooze` | 推迟，并允许再推送一次 | `已推迟到 <时间>` |
| `edit` | 改内容或时间 | `已保存` |
| `delete` | 删除 | `已删除` |

返回：提醒对象 + `message`；`delete` 返回 `{"id", "deleted": true, "message": "已删除"}`。

错误：404 `没有这条提醒`；400 `不认识的操作：...`、`没有要修改的内容`、`时间格式不对`。

```bash
curl -s $KB/v1/reminders/b72f0d15 -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"action": "snooze", "minutes": 120}'
```

```json
{"id": "b72f0d15", "text": "关火", "due_at": 1796507200.0, "recur": "", "recur_label": "不重复", "status": "todo",
 "created_at": 1796500000.0, "done_at": null, "overdue": false, "message": "已推迟到 2026-12-06 周日 14:40"}
```

#### DELETE /v1/reminders/<id> — 删除

等同 `POST` + `{"action": "delete"}`。

```bash
curl -s -X DELETE $KB/v1/reminders/b72f0d15 -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "b72f0d15", "deleted": true, "message": "已删除"}
```

到期推送：配了 `[remind] webhook`（或 `webhook_env`）时，`kb serve` 每 30 秒检查一次，给到期、还没推送成功的提醒各推一次；推送失败的过 1 分钟、5 分钟各再试一次，三次都失败就放弃，不再推〔T16〕（`remind.tick`；失败次数只记在内存里，重启后重新数）。这不是对外的 HTTP 接口。

### 2.9 保险箱

实现：`App.vault` → `kb/vault.py` 上半部分。权限：全部 write。

服务器只存密文和明文名称。加密、解密都在调用方（浏览器、扩展、命令行）做，主密码不会发到服务器。
要写一个新的客户端，加解密格式看 `kb/vault.py` 下半部分和 `kb/web/vault.js`，以及 `docs/08-SECURITY.md`；这里只写接口。

Base64 字段都是标准 Base64，严格校验；下面写的字节数是解码后的长度。

#### GET /v1/vault — 状态

| 查询参数 | 说明 |
|---|---|
| `keys=1` | 额外返回 `record`（被主密码和恢复码包着的密钥，解锁要用） |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `exists` | 布尔 | 保险箱建了没有 |
| `count` | 整数 | 条数 |
| `web_unlock` | 布尔 | `[vault] web_unlock` 的值：是否允许在网页里解锁。服务器只是把这个设置告诉客户端，自己不据此拒绝请求 |
| `pubkey` | 字符串 | 建好后才有：X25519 公钥（32 字节） |
| `created_at` / `updated_at` | 时间戳 | 建好后才有 |
| `record` | 对象 | `keys=1` 且已建好时：`v`、`kdf`、`wrapped_ak`、`rc_kdf`、`wrapped_ak_rc`、`pubkey`、`wrapped_sk`。不含 `auth_hash` |

```bash
curl -s $KB/v1/vault -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"exists": false, "count": 0, "web_unlock": false}
```

#### POST /v1/vault/init — 建保险箱

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `v` | 整数 | 是 | 固定 `1` |
| `auth` | Base64 | 是 | 32 字节。由账户密钥算出的证明；服务器只存它的 SHA-256 |
| `kdf` | 对象 | 是 | `{alg: "argon2id13", ops: 1–20, mem: 8 MiB–1 GiB（字节数）, salt: Base64 16 字节}` |
| `wrapped_ak` | Base64 | 是 | 60 字节。主密码包着的账户密钥 |
| `rc_kdf` | 对象 | 是 | 格式同 `kdf`，恢复码用 |
| `wrapped_ak_rc` | Base64 | 是 | 60 字节。恢复码包着的账户密钥 |
| `pubkey` | Base64 | 是 | 32 字节 |
| `wrapped_sk` | Base64 | 是 | 60 字节。账户密钥包着的私钥 |

返回：`{"message": "保险箱已建好"}`。

错误：409 已经建好了；400 `不认识的保险箱版本`、`<字段> 的格式不对`。

#### POST /v1/vault/rekey — 换主密码或恢复码

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `auth` | Base64 | 是 | 和建库时同一个证明。对不上 → 403 |
| `wrapped_ak` + `kdf` | | 否 | 换主密码：两个一起给 |
| `wrapped_ak_rc` + `rc_kdf` | | 否 | 换恢复码：两个一起给 |

公钥和私钥不变，内容不用重新加密。返回：`{"message": "已更新"}`。

错误：404 `还没有保险箱`；403 `没有通过验证：...`（光有令牌换不掉，admin 也不行）；400 `没有要修改的内容`、格式不对。

#### GET /v1/vault/items — 按名称找

| 查询参数 | 说明 |
|---|---|
| `q` | 按空白拆成多个词，标签里都包含才算命中（不分大小写）。内容是密文，搜不到 |

返回 `{"items": [...]}`，每项不含密文：`id`、`label`、`wrap`、`created_at`、`updated_at`。

```bash
curl -s "$KB/v1/vault/items?q=vpn" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"items": [{"id": "0f3a9c21d4", "label": "公司 VPN 账号", "wrap": "seal", "created_at": 1796500000.0, "updated_at": 1796500000.0}]}
```

#### POST /v1/vault/items — 存入一条

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | 字符串 | 是 | 10 位小写十六进制，**由客户端生成**（它参与加密的附加数据，密文不能挪到别的条目上） |
| `label` | 字符串 | 是 | 明文标签，截到 200 字符。不能为空 |
| `wrap` | 字符串 | 是 | `ak`：数据密钥用账户密钥包（已解锁时）；`seal`：用公钥做封闭盒（没解锁也能存） |
| `wrapped_dek` | Base64 | 是 | `ak` 时 60 字节，`seal` 时 80 字节 |
| `ct` | Base64 | 是 | 密文，至少 28 字节；Base64 文本最长 400000 字符（约 290 KB 明文） |

返回：`id`、`label`、`wrap`、`created_at`、`updated_at`、`message`（`已加密存入保险箱`）。

错误：409 `还没有保险箱：...`、`这个 id 已经用过了`；400 `要写一个名称...`、`wrap 的格式不对`、`内容太长...`、`<字段> 的格式不对`、`id 的格式不对`。

#### GET /v1/vault/items/<id> — 取回密文

返回列表项的字段，加 `wrapped_dek`、`ct`。错误：404 `保险箱里没有这一条`。

```json
{"id": "0f3a9c21d4", "label": "公司 VPN 账号", "wrap": "seal", "created_at": 1796500000.0, "updated_at": 1796500000.0,
 "wrapped_dek": "…Base64…", "ct": "…Base64…"}
```

#### POST /v1/vault/items/<id> — 修改一条

可以只改标签（只给 `label`），也可以连密文一起换（给 `wrap` + `wrapped_dek` + `ct`）。
返回同存入，`message` 是 `已保存`。错误：404；400 `没有要修改的内容` 及格式错误。

```bash
curl -s $KB/v1/vault/items/0f3a9c21d4 -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"label": "VPN"}'
```

#### DELETE /v1/vault/items/<id> — 删除一条

返回：`{"id": "0f3a9c21d4", "deleted": true, "message": "已删除"}`。错误：404。

### 2.10 状态：GET /v1/status

实现：`App.status`。权限：write。给命令行客户端的 `kb status` 用。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `counts` | 对象 | 每种状态多少条，如 `{"archived": 120, "review": 3}` |
| `pending` | 数组 | 待处理的条目，最多 50 条，按更新时间从新到旧。状态是 `review`、`failed`、`blocked_private`、`blocked_sensitive` 四种之一 |
| `llm` | 对象 | `{limit, today}`：每日外部调用上限和今天的模型调用次数，格式同 `GET /v1/admin/stats` 的 `llm`，没有 `days`。客户端的 `kb status` 用它显示“今天调用模型”那一行〔T6c〕 |

`pending` 每项：`id`、`status`、`title`、`category`、`reasons`（字符串）、`error`、`source_key`。
私密的待处理条目只给这几种调用者看：有 `allow_private` 的令牌；提交者本人，但只限被拦下（`blocked_sensitive`）和搁置（`blocked_private`）的；被拦下的另外给管理令牌看（`App.can_see`）。私密的 `review`、`failed` 只有带 `allow_private` 的令牌看得到。

```bash
curl -s $KB/v1/status -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"counts": {"archived": 120, "review": 1, "removed": 4},
 "pending": [{"id": "ab12cd34ef", "status": "review", "title": "一篇拿不准的文章", "category": "reading",
              "reasons": "分类把握只有 0.20", "error": null, "source_key": "https://example.com/x"}],
 "llm": {"limit": 200, "today": {"external": {"calls": 31, "in": 52000, "out": 9100}, "local": {"calls": 4, "in": 3800, "out": 900}}}}
```

### 2.11 管理接口 /v1/admin/*

实现：`kb/webadmin.py` 的 `route`。全部需要 admin。请求体只在 `POST` / `PUT` / `DELETE` 且 `Content-Length` 非零时读取。

`<id>` 的写法：`GET items/<id>` 要完整 ID；`approve`、`reject`、`release`、`move`、`edit`、`DELETE` 接受前缀（匹配到多条 → 400，匹配不到 → 404）；`retry` 要完整 ID。

#### GET /v1/admin/overview — 概览

无参数。返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `version` | 字符串 | |
| `uptime` | 整数 | 服务已运行秒数 |
| `counts` | 对象 | 每种状态的条数 |
| `kinds` | 对象 | 已入库的文档按类型的条数 |
| `later` | 整数 | 待看队列里未读的条数（只算已入库的） |
| `daily` | 数组 | 最近 14 天，每项 `{day: "MM-DD", added, searches}` |
| `queue` | 对象 | 队列里 `queued`、`running` 各多少 |
| `topics` | 数组 | 同 `GET /v1/topics` |
| `last_sync` | 对象 / null | `{at, rc}` |
| `syncing` | 字符串 / null | 同步锁现在被谁占着，如 `kb serve 的自动同步（进程 123）` |
| `syncing_since` | 时间戳 / null | 本进程从什么时候开始同步 |
| `backup_warn_days` | 数字 | `[backup] warn_days`：上次备份超过这么多天，概览的“需要处理”里提醒；0 不提醒〔T57〕 |
| `last_backup` | 对象 / null | `{at, file, size}`；备份后验证过的再带 `verified`（布尔）和 `problems`（问题条数），用了 `--no-verify` 的那次没有这两个〔T6d〕 |
| `mirror` | 对象 / null | 配了 Git 镜像时：`{remote（去掉了账号密码）, auto_push, last}` |
| `qmd` | 对象 | `enabled`、`running`、`port`、`since`、`rerank_setting`、`rerank_on`、`rerank_seconds`、`rerank_max` |
| `models` | 对象 | `{external, local}`，每个是 null 或 `{model, vision_model, api, host}`（不含密钥） |
| `remind` | 对象 | `{todo, due, push, hint}` |
| `vault` | 对象 | `{exists, count, web_unlock, updated_at?}` |
| `tags_check` | 对象 / null | 最近一次看过整个库的标签体检：`{duplicates, singletons, at}`（两类问题的组数、时间）；没跑过是 null〔T8〕 |
| `category_suggestions` | 整数 | 没处理（没忽略）的分类建议条数〔T9〕 |
| `trash` | 对象 | `{count, bytes}`：回收站里的篇数和字节数；没有 `allow_private` 的令牌不算私密的〔T20〕 |
| `warnings` | 字符串数组 | 配置上的警告：外部模型没有密钥（T89）、有“仅本地”分类却没配本地模型 |
| `workers` | 对象 | 连着出错的后台线程：`{"queue"或"sync": {"errors": 次数, "last": "最后一次的原因"}}`；都正常时是空对象 |
| `auto_sync_seconds` | 整数 | |

```bash
curl -s $KB/v1/admin/overview -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"mirror": null, "qmd": {"enabled": true, "running": true, "port": 8182, "since": 1796400000.0, "rerank_setting": "auto",
 "rerank_on": false, "rerank_seconds": null, "rerank_max": 2.0}, "kinds": {"web": 80, "md": 30, "repo": 10}, "later": 2,
 "daily": [{"day": "12-05", "added": 3, "searches": 11}, {"day": "12-06", "added": 1, "searches": 4}],
 "remind": {"todo": 1, "due": 0, "push": false, "hint": false}, "vault": {"exists": false, "count": 0, "web_unlock": false},
 "tags_check": {"duplicates": 2, "singletons": 14, "at": 1796400000.0}, "trash": {"count": 1, "bytes": 20480},
 "category_suggestions": 0, "syncing": null, "syncing_since": null, "last_backup": null, "version": "0.4.0", "uptime": 86400,
 "counts": {"archived": 120, "review": 1}, "queue": {}, "topics": [], "last_sync": {"at": 1796499000.0, "rc": 0},
 "models": {"external": {"model": "gpt-x", "vision_model": "", "api": "openai", "host": "api.example.com"}, "local": null},
 "warnings": [], "auto_sync_seconds": 60}
```

（`daily` 实际有 14 项，这里省略。）

#### GET /v1/admin/items — 条目列表

实现：`route` → `Store.items_page`。

| 查询参数 | 默认 | 说明 |
|---|---|---|
| `status` | | 某一种状态；`pending` 表示 `review`、`failed`、`blocked_private`、`blocked_sensitive` 四种 |
| `q` | | 标题或来源包含它，或 ID 以它开头，或整个等于某个分类名；整个等于某个标签名（按 `norm_key` 认）时，用了这个标签的文档也列出〔T13〕 |
| `type` | | 类型，映射规则同 `/v1/recent` |
| `category` | | 分类 |
| `sort` | `updated` | `updated`、`added`、`title`、`category`、`kind`、`status`；其他值按 `updated` |
| `dir` | 降序 | 写 `asc` 是升序 |
| `limit` | 30 | 夹到 1 到 100 |
| `offset` | 0 | |

返回 `{"total": 整数, "items": [...]}`。每项：`id`、`status`、`title`、`category`、`privacy`、`kind`、`source_key`、`doc_path`、`reasons`（字符串）、`error`、`added_at`、`updated_at`、`source`、`later`。
包括已删除的（`status=removed`）。令牌没有 `allow_private` 时不含私密文档，被拦下和搁置的条目除外。

```bash
curl -s "$KB/v1/admin/items?status=pending&limit=10" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"total": 1, "items": [{"id": "77a0c3e5b1", "status": "blocked_sensitive", "title": "证件信息", "category": null,
  "privacy": "local", "kind": "md", "source_key": "file:id.md", "doc_path": "review/zheng-jian-77a0c3.md",
  "reasons": "含敏感信息，已拦下，没有发往任何模型：身份证号 1 处", "error": null, "added_at": 1796500000.0, "updated_at": 1796500000.0,
  "source": "id.md", "later": 0}]}
```

#### GET /v1/admin/items/<id> — 条目详情

字段同 `GET /v1/items/<id>`。区别：已删除的条目也能看。令牌没有 `allow_private` 时：私密文档 → 403；被拦下和搁置的私密条目返回元数据但不带正文，`preview_note` 是 `这是私密文档。当前令牌没有私密权限，不显示正文。`。
错误：404 `没有这篇文档`；403 `这是私密文档，当前令牌没有私密权限`。

#### POST /v1/admin/items/<id>/approve — 确认入库

实现：`manage.approve_item`。只对 `review` 状态有效。

| 参数 | 类型 | 说明 |
|---|---|---|
| `category` | 字符串 | 改用这个分类；不给就用模型给的 |
| `keep_suspicious` | 布尔 | 保留被标记为疑似注入的段落（默认删掉） |

返回：`id`、`status`（`archived`）、`path`、`category`、`removed`（删掉了几个疑似注入段落）、`message`。

错误：409 `... 的状态是 ...，不在待确认队列`；400 `需要指定分类，可选：...`；404 待确认的文件已不存在。

```bash
curl -s $KB/v1/admin/items/ab12cd34ef/approve -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"category": "dev"}'
```

```json
{"id": "ab12cd34ef", "status": "archived", "path": "raw_mds/dev/xxx-ab12cd.md", "category": "dev",
 "removed": 0, "message": "已入库 raw_mds/dev/xxx-ab12cd.md"}
```

#### POST /v1/admin/items/<id>/reject — 丢弃待确认的

无参数。对 `review` 和被拦下的 `blocked_sensitive` 有效（后者等同于 `release` + `reject`）。文档文件进回收站〔T20〕。
返回：`{"id", "status": "rejected", "trashed", "title", "message"}`。`trashed` 是进没进回收站；`message` 进了时是 `已丢弃《标题》，N 天内可以在回收站找回`，否则是 `已丢弃 标题`（没有标题时用 ID）。错误：409 不在待确认队列。

#### POST /v1/admin/items/<id>/retry — 重新处理

实现：`webadmin.retry_item`。把这条的来源重新排进队列（`force`，保持原来的私密属性）。不检查当前状态。
返回：`{"job": "<任务号>"}`。错误：404；409 `原文件已经不在了，无法重试；请重新提交`。
原来指定的分类、标签、备注不会带上。

#### POST /v1/admin/items/<id>/release — 处理被拦下的

参数、返回、错误同 `POST /v1/items/<id>/release`。

#### POST /v1/admin/items/<id>/move — 改分类

实现：`manage.move_item`。只对 `archived` 状态有效。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `category` | 字符串 | 是 | 目标分类，必须在分类表里 |
| `make_public` | 布尔 | 否 | 原本私密的文档移到普通分类后改为可外发。默认保持私密 |

返回（只含有值的）：`id`、`status`、`message`、`category`、`privacy`。分类和私密属性都没变时 `message` 是 `分类没有变化`。
错误：409 `只有已入库的文档可以改分类...`；400 `没有分类 '...'，可选：...`；404。

```bash
curl -s $KB/v1/admin/items/1e4b7c9d02/move -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"category": "deploy"}'
```

```json
{"id": "1e4b7c9d02", "status": "archived", "message": "已移到 deploy", "category": "deploy", "privacy": "external"}
```

#### POST /v1/admin/items/<id>/edit — 改标题、备注、标签

| 参数 | 说明 |
|---|---|
| `title` / `note` / `tags` | 规则同 `POST /v1/items/<id>/edit`。**不能改正文**（`body` 被忽略），也不处理 `category`、`later` |

返回（只含有值的）：`id`、`status`、`message`、`title`。注意不回传 `note`、`tags`。
错误：400 `没有要修改的内容`；409；404。

```bash
curl -s $KB/v1/admin/items/1e4b7c9d02/edit -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"note": "网页上写的备注", "tags": "x，y"}'
```

```json
{"id": "1e4b7c9d02", "status": "archived", "message": "已保存"}
```

#### DELETE /v1/admin/items/<id> — 删除

| 查询参数 | 说明 |
|---|---|
| `purge=1` | 不进回收站，立刻删掉，连 `sources/` 里留存的原件（包括旧版原件）一起删 |

返回：`id`、`status`（`removed`）、`message`、`trashed`。不带 `purge` 时同 `DELETE /v1/items/<id>`：进回收站，`trashed: true`〔T20〕。

这一篇已经删除过（状态是 `removed`）时〔T99〕：不带 `purge` → 409 “<id> 已经删除，在回收站里：…”（给出恢复和彻底删除的办法）；带 `purge=1` → 把回收站里那一份和留存的原件一起清掉，`message` 是“已彻底删除 …（回收站里那份和留存的原件）”；回收站里也没有它了 → 409。

```bash
curl -s -X DELETE "$KB/v1/admin/items/1e4b7c9d02?purge=1" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "1e4b7c9d02", "status": "removed", "message": "已删除 新标题（含原件）", "trashed": false}
```

#### POST /v1/admin/items/bulk — 批量

实现：`webadmin.bulk`。逐条做，某一条失败不影响其余。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `ids` | 字符串数组 | 是 | 取前 200 个；不是 4 到 10 位十六进制的被丢掉 |
| `action` | 字符串 | 是 | `approve`、`reject`、`remove`、`move`、`retry` |
| `category` | 字符串 | `move` 必填 | `approve` 时可选：全部改用这个分类 |
| `purge` | 布尔 | 否 | `remove` 时连原件一起删 |

`reject` 遇到 `blocked_sensitive` 的条目按 `release` + `reject` 丢弃（和单条的 `reject` 一样）。

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `done` | 字符串数组 | 成功的 ID（原样回传请求里的写法） |
| `failed` | 数组 | 每项 `{id, error}` |
| `trashed` | 字符串数组 | 进了回收站的 ID（`remove`、`reject`），界面的“撤销”逐条放回〔T20〕 |
| `message` | 字符串 | 如 `已入库 3 篇，1 篇没有成功：<第一条的原因>`。有进了回收站的时，篇数后面加 `，N 天内可以在回收站找回` |

错误：400 `没有选中文档`、`没有这个操作`、`改分类需要选一个分类`。

```bash
curl -s $KB/v1/admin/items/bulk -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"ids": ["ab12cd34ef", "1e4b7c9d02"], "action": "move", "category": "deploy"}'
```

```json
{"done": ["1e4b7c9d02"], "failed": [{"id": "ab12cd34ef", "error": "ab12cd34ef 的状态是“待确认”；只有已入库的文档可以改分类（待确认的用“确认入库”时选分类）"}], "trashed": [],
 "message": "已改分类 1 篇，1 篇没有成功：ab12cd34ef 的状态是“待确认”；只有已入库的文档可以改分类（待确认的用“确认入库”时选分类）"}
```

#### GET /v1/admin/stats — 查询统计

实现：`webadmin.stats_view` → `stats.compute`。

| 查询参数 | 默认 | 说明 |
|---|---|---|
| `days` | 30 | 统计最近多少天，夹到 0 到 3650；写错了按 30 |

返回（每个榜单取前 12 条）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `days` | 数字 | |
| `searches` / `private_searches` / `reads` | 整数 | 查找、私密查找、阅读的次数。下面的统计不含私密查找 |
| `first` | 时间戳 / null | 范围内最早的一条记录 |
| `zero_hit` / `zero_rate` | 整数 / 比例或 null | 没有结果的次数和占比 |
| `fallback` | 整数 | 关键词没命中、自动改用语义检索的次数 |
| `semantic` | 整数 | 用了语义检索的次数 |
| `useful` / `useful_rate` | 整数 / 比例或 null | 查完随后读了结果的次数和占比 |
| `median_ms` / `median_deep_ms` | 整数 / null | 耗时中位数 |
| `devices` | 数组 | `{name, searches}` |
| `top_queries` / `zero_queries` / `unread_queries` | 数组 | `{query, count}`：最常查的、查不到的、有结果但没人读的 |
| `top_docs` | 数组 | `{id, title, reads, hits}` |
| `cold_count` / `docs` | 整数 | 没人碰过的文档数 / 已入库文档总数 |
| `cold_docs` | 数组 | `{id, title, category, added}`（`added` 是 `YYYY-MM-DD`） |
| `eval` | 对象 | `{count: 评测集的问题数, last: null 或 {at, count, modes: {<方式>: {top1, top3, found, mrr, seconds}}}}` |
| `llm` | 对象 | 模型调用次数和 token 数：`{limit, today, days}`，格式见 5.5 的 T6c 那一行。`days` 按请求的 `days` 截取，0 是留着的全部〔T6c〕 |

```bash
curl -s "$KB/v1/admin/stats?days=7" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"days": 7.0, "searches": 40, "private_searches": 0, "reads": 22, "first": 1795900000, "zero_hit": 5, "zero_rate": 0.125,
 "fallback": 3, "semantic": 6, "useful": 18, "useful_rate": 0.45, "median_ms": 180, "median_deep_ms": 2400,
 "devices": [{"name": "laptop", "searches": 31}], "top_queries": [{"query": "nginx", "count": 4}],
 "zero_queries": [{"query": "appendonly", "count": 2}], "unread_queries": [], "top_docs": [{"id": "259b28a8a8",
 "title": "CUDA 显存不足的排查", "reads": 5, "hits": 7}], "cold_count": 12, "docs": 120,
 "cold_docs": [{"id": "c0ffee1234", "title": "示例", "category": "reading", "added": "2026-10-01"}],
 "eval": {"count": 0, "last": null},
 "llm": {"limit": 0, "today": {"external": {"calls": 3, "in": 5200, "out": 900}, "local": {"calls": 0, "in": 0, "out": 0}},
         "days": [{"day": "2026-12-06", "external": {"calls": 3, "in": 5200, "out": 900}, "local": {"calls": 0, "in": 0, "out": 0}}]}}
```

#### GET /v1/admin/queue — 最近的后台任务

无参数。返回 `{"tasks": [...]}`，最近 40 个 task，新的在前，字段见 1.9。

#### GET /v1/admin/tokens — 令牌列表

返回 `{"tokens": [...]}`，每项：`name`、`scope`、`allow_private`、`created_at`、`last_used`（时间戳或 null）。不含令牌明文和哈希。

#### POST /v1/admin/tokens — 生成令牌

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `name` | 字符串 | 是 | | 设备名：1 到 40 个字符，只含字母、数字、汉字、下划线、点、`-` |
| `scope` | 字符串 | 否 | `read` | `read` / `write` / `admin` |
| `allow_private` | 布尔 | 否 | false | 调用者自己没有 `allow_private` 时不能设成 `true` |

返回：`{"name": "...", "token": "kb_..."}`。明文只在这里出现一次。
错误：400 `设备名不合法：...`、`权限只能是 read、write 或 admin`；403 `当前令牌没有私密权限，不能签发带私密权限的令牌…`；409 `已有名为 ... 的令牌`。

```bash
curl -s $KB/v1/admin/tokens -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"name": "agent", "scope": "read"}'
```

```json
{"name": "agent", "token": "kb_3Jx...（43 个字符）"}
```

#### DELETE /v1/admin/tokens/<name> — 吊销令牌

返回 `{"ok": true}`。错误：409 `不能吊销当前登录用的令牌`；404 `没有这个令牌`。

#### GET /v1/admin/settings — 看设置

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `pipeline` | 对象 | 三个把关阈值：`min_quality`（1–5 的整数）、`min_confidence`（0–1）、`max_drop_ratio`（0–1） |
| `categories` | 数组 | `{name, description, local_only, from_file, open_docs}`。`from_file` 表示定义在 `kb.toml` 里（否则是网页上加的）；`open_docs` 是这个分类里现在不是私密的文档数（已入库、待确认、已失效的）〔T86〕 |
| `unsealed` | 对象 | `{分类名: 篇数}`：“仅本地”分类里还没标成私密的文档（分类是在 `kb.toml` 里改成仅本地的，或者改之前入库的）。没有就是 `{}`〔T86〕 |
| `privacy_rules` | 数组 | `[privacy] rules` 原样 |
| `scan` | 对象 | 0.6.0 起。`{enabled, rules: [{name, label}], missing: [{name, label}]}`：入库前查哪几类敏感信息；`missing` 是 `kb.toml` 显式写了 `scan_rules` 而没带上的默认规则。只读，改不了 |
| `trash` | 对象 | `{keep_days}`：回收站保留天数，0 是关闭〔T20〕 |
| `models` | 对象 | 同 overview |
| `config_file` / `overlay_file` | 字符串 | `kb.toml` 和网页设置文件（`.kb/settings.json`）在服务器上的路径 |

#### PUT /v1/admin/settings — 改设置

改动写进 `.kb/settings.json`（覆盖在 `kb.toml` 之上），立即生效。不能删除分类。

| 参数 | 类型 | 说明 |
|---|---|---|
| `pipeline` | 对象 | 只能改上面三个阈值，值要在范围内 |
| `categories` | 数组 | 每项 `{name, description, local_only?}`：新增或覆盖一个分类。`name` 要匹配 `[a-z][a-z0-9_-]{1,30}`；`description` 必填，截到 300 字符 |
| `trash` | 对象 | `{keep_days}`：0 到 365 的整数，0 是关闭回收站〔T20〕 |
| `seal` | `true` | 把所有“仅本地”分类里还没标私密的文档补标上（`unsealed` 里列的那些）〔T86〕 |

一个分类从不是“仅本地”改成“仅本地”时，里面已有的文档跟着标成私密（头部和状态库都改，普通检索目录里的副本删掉，随后自动同步在私密那一套里重新生成）。只变严：取消“仅本地”不会把文档改回普通。

返回：同 `GET /v1/admin/settings`（改完之后的），多一个 `sealed: {分类名: 标了几篇}`。
错误：400 `不能在网页上修改 <键>`、`<键> 的值不合法`、`<键> 要在 <下限> 到 <上限> 之间`、`分类名 ... 不合法：...`、`分类 ... 需要一句说明...`、`categories 的每一项应该是对象`、`回收站保留天数要是整数`、`回收站保留天数要在 0 到 365 之间（0 是关闭回收站）`；403 没有 `allow_private` 的令牌想把“仅本地”的分类改成可外发。

```bash
curl -s -X PUT $KB/v1/admin/settings -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"pipeline": {"min_quality": 4}, "categories": [{"name": "ml", "description": "机器学习相关的笔记和论文"}]}'
```

```json
{"pipeline": {"min_quality": 4, "min_confidence": 0.6, "max_drop_ratio": 0.5},
 "categories": [{"name": "dev", "description": "开发环境与工具", "local_only": false, "from_file": true},
                {"name": "ml", "description": "机器学习相关的笔记和论文", "local_only": false, "from_file": false}],
 "privacy_rules": [], "models": {"external": null, "local": null},
 "config_file": "/srv/kb/kb.toml", "overlay_file": "/srv/kb/.kb/settings.json"}
（示例只列了一部分；其余字段见下面的字段表，以表为准）
```

#### POST /v1/admin/actions/<动作> — 维护动作

实现：`webadmin.action`。未知的动作名 → 404 `没有这个操作`。

| 动作 | 请求体 | 同步还是排队 | 返回 | 说明 |
|---|---|---|---|---|
| `sync` | 无 | 排队 | `{"job"}` | 生成流程卡并更新索引（等同 `kb sync`） |
| `refresh` | `{"type": "web"}` 可选 | 排队 | `{"job"}` | 默认更新 GitHub 项目信息；`type` 是 `web` 时检查网页有没有更新。`--full`、`--older-than`、`--limit` 这几个命令行选项从这里传不进去 |
| `retry` | `{"all": true}` 可选 | 排队 | `{"queued": 整数, "job": 字符串}` | 重新处理停在“私密未处理”的；`all` 时也重试失败的。每条各是一个任务，`job` 只是**最后一个**的任务号，没有可重试的时是空串 |
| `doctor` | `{"full": true}` 可选 | **同步** | `{"ok": 布尔, "output": 字符串}` | 跑 `kb doctor`。默认加 `--quick`，最多等 90 秒；`full` 时最多等 900 秒。超时返回 `{"ok": false, "output": "检查超时。"}` |
| `backup` | 无 | 排队 | `{"job"}` | 备份（等同 `kb backup`，用默认选项） |
| `publish` | 无 | 排队 | `{"job"}` | 发布 Git 镜像。没配 `[git] remote` → 400 |
| `qmd` | 无 | 同步 | `{"ok": true, "message"}` | 重启常驻 QMD。起不来 → 500，`error` 是具体原因 |
| `remind-test` | 无 | 同步 | `{"message"}` | 发一条测试推送。没配推送地址 → 400；推送失败 → 502 |

```bash
curl -s -X POST $KB/v1/admin/actions/sync -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"job": "5d0e7a91c3b2"}
```

```bash
curl -s $KB/v1/admin/actions/doctor -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' -d '{}'
```

```json
{"ok": true, "output": "…kb doctor --quick 的输出…"}
```

#### GET /v1/admin/inbox — Agent 写的草稿

实现：`webadmin.inbox_list`。列出知识库目录下 `inbox/` 里的 Markdown 文件（Agent 按 `kb-contribute` 技能写的知识草稿，等人审核）。符号链接和子目录不列。

返回 `{"drafts": [...], "total": N}`。草稿多于 100 份时只给最近改过的 100 份，`total` 是全部的份数（T90）。每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | 字符串 | 文件名，下面的接口用它指明是哪一份 |
| `title` | 字符串 | 头部的 `title`，没有就取第一个一级标题，再没有就是文件名；截到 120 字符 |
| `size` | 整数 | 字节数 |
| `updated_at` | 时间戳 | 文件修改时间 |
| `preview` | 字符串 | 文件开头，最多 20000 字符 |

#### POST /v1/admin/inbox — 入库或删除一份草稿

实现：`webadmin.inbox_act`。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `name` | 字符串 | 是 | 草稿的文件名（不能带路径，必须以 `.md` 结尾） |
| `action` | 字符串 | 是 | `add` 入库；`delete` 删除 |
| `category` | 字符串 | 否 | 只对 `add`：指定分类 |

`add` 走正常的入库流水线（写入锁），可信度记为 `own`（用户看过才入库）。结果是 `archived`、`review`、`unchanged`、`duplicate`、`blocked_sensitive` 时草稿文件被删掉；失败或“私密未处理”时留着。
返回：`add` → `{"id", "status", "message"}`，`message` 如 `已入库`、`已转入待确认`、`库里已经有同样的内容`；`delete` → `{"message": "已删除草稿 <文件名>"}`。
错误：404 `没有这份草稿`；400 `操作只能是 add 或 delete`。

```bash
curl -s $KB/v1/admin/inbox -H "Authorization: Bearer $KB_TOKEN"
curl -s $KB/v1/admin/inbox -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"name": "redis-oom.md", "action": "add", "category": "troubleshooting"}'
```

### 2.12 /share — 手机“分享”菜单的落点

实现：`Handler._share`。方法：GET 或 POST。**不鉴权**，不写入任何东西。只在 `[serve] web = true`（默认）时存在。

正常情况下由页面的 Service Worker 接住；它没生效时由这个接口兜底：取出标题、文字、链接，303 跳到首页并预填。

| 输入 | 说明 |
|---|---|
| GET 查询参数 | `title`、`text`、`url` |
| POST `multipart/form-data` | 同名的文本字段；带文件名的部分（文件）被丢弃 |
| POST 其他类型 | 按 `application/x-www-form-urlencoded` 解析同名字段 |

响应：`303`，`Location: /?share=1&title=...&text=...&url=...`。每个字段截到 4000 字符，空字段不出现。没有响应体。
错误：413 `分享的内容太大（上限 12 MB）…`；429 同一来源地址一分钟超过 20 次。

```bash
curl -si "$KB/share?url=https%3A%2F%2Fexample.com%2Fa&title=T"
```

```
HTTP/1.1 303 See Other
Location: /?share=1&title=T&url=https%3A%2F%2Fexample.com%2Fa
```

### 2.13 /mcp — MCP 的 HTTP 接法

方法：只有 POST（其他 → 405 `这个地址只接受 POST`，不提供服务器推送流）。
鉴权：必须带 `Authorization: Bearer`（没有 → 401 `需要在 Authorization 请求头里带访问令牌`），权限 read。
请求体：一条 JSON-RPC 2.0 消息，或一组（数组）。上限 1 MiB。无会话状态。

- 有需要回复的消息：200，响应体是 JSON-RPC 响应（或数组）。
- 只有通知（没有 `id`）：202，无响应体。
- 请求体不是合法 JSON：400，`{"jsonrpc": "2.0", "id": null, "error": {"code": -32700, "message": "Parse error"}}`。

工具和协议细节见第 4 章。

```bash
curl -s $KB/mcp -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "kb_find", "arguments": {"query": "nginx"}}}'
```

```json
{"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "1. Nginx 反向代理配置  （deploy · md · own）\n   引用 ..."}], "isError": false}}
```

### 2.14 GET /v1/health — 存活检查

不鉴权、不限速。

```bash
curl -s $KB/v1/health
```

```json
{"ok": true, "version": "0.4.0"}
```

### 2.15 静态文件（网页）

`[serve] web = true`（默认）时，下面这些 GET 路径不鉴权，直接返回 `kb/web/` 里的文件：

`/`、`/app.js`、`/rules.js`〔T15〕、`/app.css`、`/favicon.svg`、`/sw.js`、`/vault.js`、`/sodium.js`、`/manifest.webmanifest`、`/icon-192.png`、`/icon-512.png`、`/icon-maskable-512.png`、`/apple-touch-icon.png`

响应头：`Cache-Control: no-cache`、`ETag`，以及安全响应头。

`ETag` 是内容的 SHA-256 前 20 位（弱校验，`W/"…"`）。浏览器带 `If-None-Match` 来问、内容没变时回 304，不带响应体（T83；以前每次打开网页都把 `app.js` 整个重发）。
请求带 `Accept-Encoding: gzip` 时，文字类的文件（脚本、样式、网页、清单、SVG；1 KB 以上、压了能小一成的）压过再发，带 `Content-Encoding: gzip` 和 `Vary: Accept-Encoding`；
图片不压。读过、压过的内容按文件的修改时间和大小记在内存里，升级换了文件会重读。

安全响应头：

| 响应头 | 值 |
|---|---|
| `Content-Security-Policy` | `default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |
| `X-Frame-Options` | `DENY` |

这些安全响应头只加在静态文件上；JSON 响应只有 `nosniff` 和 `no-store`。
`web = false` 时这些路径和 `/share` 都不存在（落到鉴权，返回 401 或 404；不带 `Authorization` 的 `POST /share` 没带 `X-KB-Request: 1` 时是 403，见 1.3）。

---

## 3. 命令行（现有）

入口：`kb <命令>` 或 `python3 -m kb <命令>`（`kb/__main__.py`）。全部子命令见 3.9 的表（`kb --help` 也会列出）。

### 3.1 通用

| 项 | 说明 |
|---|---|
| `--config <路径>` | `kb.toml` 的位置。不写时读环境变量 `KB_CONFIG`，再不然从当前目录向上找 |
| `--version` | 打印 `kb <版本号>`（`kb/__init__.py` 的 `__version__`） |
| 退出码 | 0 成功；1 出错（错误以 `[错误] ...` 打到标准错误）；2 `kb find` 没有结果，或参数写错（argparse 报的错）；130 被 Ctrl+C 打断；141 输出被管道提前关掉（`kb status | head` 这类，安静退出）。只敲 `kb` 不带子命令：打印帮助，退出码 2 |

环境变量：

| 变量 | 用途 |
|---|---|
| `KB_CONFIG` | `kb.toml` 路径 |
| `KB_TOKEN` | 客户端访问中心机的令牌（变量名可用 `[remote] token_env` 改） |
| `KB_VAULT_PASSWORD` | `kb vault` 的主密码（不设则交互输入） |
| `KB_VAULT_NEW_PASSWORD` | `kb vault init / passwd / recover` 的新主密码 |
| `KB_VAULT_RECOVERY` | `kb vault recover` 的恢复码 |

### 3.2 三种机器和转发规则

一台机器是什么角色，由它的 `kb.toml` 决定（`config.Config.remote`、`.mirror`）：

| 角色 | 配置 | 说明 |
|---|---|---|
| 中心机 | 既没有 `[remote] url` 也没有 `[mirror] url` | 文档、状态库、索引都在本机 |
| 在线客户端 | 有 `[remote] url` | 命令转发给中心机的 `kb serve` |
| 镜像客户端 | 有 `[mirror] url` | 本机有一份只读的 Git 镜像和索引，断网也能查 |
| 两者都有 | 都配 | 查询走本机镜像，入库等交给中心机 |

`main()` 里的分发规则（按顺序）：

1. `init`、`restore` 和 `backup --verify`：不读配置，哪里都能跑。
2. 是客户端（有 `remote` 或 `mirror`）时：
   - `find`、`read`、`topics`、`doctor`、`mcp`、`repos`、`links`、`related`、`tags list`：可用。其中 `find`、`read`、`topics` 和 `mcp` 的工具按 `via_hub` 决定查哪里：
     - 没有镜像 → 转发给中心机；
     - 有镜像 → 查本机镜像；加了 `--hub` 或 `--private` 才转发给中心机（这时必须同时配了 `[remote]`，否则报错）。
   - `pull`、`daemon`：只在镜像客户端上可用。
   - `memo`、`link`、`recent`、`review`、`remind`、`vault`：配了 `[remote]` 时转发给中心机。
   - `add`、`status`：配了 `[remote]` 时转发（`remote_add`、`remote_status`）；只有镜像时报错“只有只读的镜像”。
   - 其余全部：`[错误] 这台机器是客户端；kb <命令> 要在中心机上运行。`
3. 是中心机时：直接执行。属于 `WRITE_CMDS` 或 `SYNC_CMDS` 的先拿锁；`kb tags merge`、`alias`、`remove` 也拿写入锁（列出和体检不拿）。

### 3.3 锁

```python
WRITE_CMDS = {"add", "approve", "release", "remove", "move", "edit", "retry", "refresh", "memo", "link", "reprocess"}
SYNC_CMDS  = {"sync", "publish"}
```

| 锁 | 命令 | 最多等 | 文件 |
|---|---|---|---|
| 写入锁 | `WRITE_CMDS` 里的 11 个，加上 `kb tags merge / alias / remove`、`kb trash restore / purge / empty`（`kb trash list` 不拿锁） | 300 秒 | `.kb/write.lock` |
| 同步锁 | `sync`、`publish` | 1800 秒 | `.kb/sync.lock` |

- 锁只在中心机上拿；客户端转发时不拿（由中心机的 `kb serve` 拿）。
- 等超过 2 秒会提示“正在等 … 做完”；等不到报错 `<占用者> 正在写入知识库，请稍后再试`（同步锁是“正在同步索引”；接口里是 423）。
- `kb watch` 不在这两个集合里，但它处理每个文件时自己拿写入锁（等 600 秒），同步时拿同步锁（等 1800 秒）。
- `kb remove`、`kb move` 做完后会短暂拿一下同步锁去更新索引（等 20 秒，拿不到就跳过并提示）。
- Windows 上没有 `fcntl`，不加锁。

### 3.4 入库类

#### kb add — 入库

用途：把网址、文件、目录或链接清单收进来，经过抽取、把关、模型清洗和分类。

| 参数 | 默认 | 说明 |
|---|---|---|
| `sources...` | 必填 | 网址、文件、目录（递归，跳过以 `.` 开头的和 `_done`、`_failed`），或链接清单文件 |
| `--category <名>` | | 直接指定分类，跳过模型分类 |
| `--tags <a,b>` | | 附加标签，逗号分隔 |
| `--private` | | 私密：只用本地模型处理 |
| `--trust own\|external` | 按类型推断 | 来源可信度 |
| `--force` | | 忽略去重，重新处理 |
| `--no-llm` | | 不调用模型，必须同时给 `--category` |
| `--workers <N>` | 4 | 并发数 |
| `--dry-run` | | 只列出将处理的来源 |

```bash
kb add https://example.com/post ./notes/ --tags 工具 --category dev
```

- 中心机：本地执行，写入锁。有文档入库后提示运行 `kb sync`。有失败的退出码 1；一个可处理的来源都没有时打印 `没有可处理的来源。`，退出码也是 1。
- 在线客户端：转发。网址一次 `POST /v1/add {urls}`；每个文件各一次 `POST /v1/add {filename, content_b64}`（同步，不用 `async`）。传 `--category`、`--tags`、`--private`、`--force`、`--trust`、`--no-llm`、`--dry-run`；只有 `--workers` 不转发（并发由中心机决定）。
- 只有镜像：不可用。

#### kb watch — 监视文件夹

用途：轮询一个文件夹，自动入库放进去的文件。子文件夹名和分类同名时，里面的文件直接归入该分类。处理完的移到 `_done/`，失败的移到 `_failed/`；链接清单留在原处，有改动时重新处理。

| 参数 | 默认 | 说明 |
|---|---|---|
| `directory` | 必填 | 要监视的文件夹（不存在会创建） |
| `--category --tags --private --trust --force --no-llm` | | 同 `kb add` |
| `--interval <秒>` | 10 | 检查间隔 |
| `--settle <秒>` | 3 | 文件最后修改后等多久再处理 |
| `--once` | | 只扫描一次后退出 |
| `--workers <N>` | 4 | 只对链接清单生效；普通文件一个一个处理 |
| `--sync` | | 每次有新文档入库后自动同步索引 |

```bash
kb watch ~/kb-inbox --sync
```

文件夹必须在知识库目录外面（T90）：知识库里的 `inbox/` 是 Agent 交草稿、等人审核的地方，监视它等于跳过审核。给了知识库里的目录会报 `不能监视知识库目录里的文件夹…`。

只在中心机可用。自己管锁（见 3.3）。

#### kb memo — 备忘

用途：原样存一小段文字，不调用模型；默认不参与 `kb find`。

| 参数 | 说明 |
|---|---|
| `text...` | 内容，多个词用空格连起来。不写或写 `-` 时从标准输入读 |
| `--tags <a,b>` | 逗号分隔 |
| `--later` | 同时放进待看队列 |

```bash
kb memo 路由器后台密码在抽屉里 --tags 家
echo "多行内容" | kb memo -
```

- 中心机：本地执行，写入锁（从标准输入读内容时，等输入的这段时间也占着锁）。
- 在线客户端：转发，`POST /v1/add {memo, tags, later}`。
- 只有镜像：不可用。

#### kb link — 只收藏网址

用途：只存链接本身（书签），不抓正文。

| 参数 | 说明 |
|---|---|
| `sources...` | 网址、每行一个网址的文本文件、浏览器导出的书签文件，或一段带网址的文字（如 `"rag 评测 https://…"`：网址前后的短词认成标签，规则见 04 的 7.3）〔T13〕 |
| `--topic <名>` | 归到哪个主题（默认“未分组”；书签文件按文件夹分） |
| `--note <说明>` | 只对直接写的网址有效 |
| `--tags <a,b>` | 给这些网址都加上的标签，逗号分隔（全角逗号也行）〔T13〕 |
| `--describe` | 【T10，已实现】为新存的网址生成一句简介和标签（见 5.2）。默认不生成。在线客户端转发时把 `describe: true` 一并带给中心机 |

```bash
kb link https://example.com/tool --topic 工具 --note "同事推荐"
kb link bookmarks.html
```

- 中心机：本地执行，写入锁。
- 在线客户端：文件在本机解析，然后 `POST /v1/add {bookmark: true, topic, links}`。**带文件夹的书签文件（解析出主题的）不能从客户端导入**，会报错让你去中心机或网页上导。
- 只有镜像：不可用。

#### kb retry — 重新处理

用途：重新处理停在“私密未处理”的来源（本地模型当时没开、现在开了）。

| 参数 | 说明 |
|---|---|
| `--all` | 同时重试失败的 |

只在中心机可用。写入锁。

#### kb refresh — 更新已入库的内容

用途：更新 GitHub 项目的星标数、最近提交时间、归档状态；或检查已入库的网页有没有变化、原链接是否失效。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--type repo\|web\|all` | `repo` | |
| `--full` | | repo：连 README 一起重新抓取并重新分析 |
| `--older-than <天数>` | 30 | web：只检查这么多天没检查过的 |
| `--limit <N>` | 50 | web：一次最多检查多少个，0 不限 |

```bash
kb refresh --type web --limit 20
```

只在中心机可用。写入锁。

跑完的提示（T43）：有项目的语言或许可证变了、用了 `--full`、有网页内容更新了（这些在检索文件里），提示运行 `kb sync`；只变了星标数、最近提交、归档、久未更新、失效标记的，说查找结果里马上就是新的（从头部现取），配了 Git 镜像的再加一句下次 `kb sync` 时带到别的机器。

### 3.5 查询类

#### kb find — 查找

| 参数 | 默认 | 说明 |
|---|---|---|
| `query` | 必填（带 `--tag` 时可以不给） | 查询词，一般 1 到 3 个，多个词是“且” |
| `--tag <标签>` | | 只在带这个标签的文档里找；不给查询词时按日期列出这些文档〔T39〕。可以写几次，或者用逗号隔开（全角也行）：要同时带，最多 5 个〔T46〕。远程模式一个时传字符串，几个时传数组 |
| `--tag-any <标签>` | | 〔T64〕带其中任何一个标签就算；可以写几次或用逗号隔开，最多 5 个。可以和 `--tag` 一起用 |
| `--tag-not <标签>` | | 〔T64〕不带这些标签；可以写几次或用逗号隔开，最多 5 个。只给它时还要给查询词。远程模式下中心机是旧版本时报“先升级中心机” |
| `--category <名>` | | 只在这个分类里找 |
| `--type <类型>` | | 只找这种来源：`repo`、`web`、`pdf`、`link`、`memo` … |
| `--trust own\|external` | | |
| `-n <N>` | 5 | 返回条数（上限 20；只带 `--tag`、不给查询词时上限 50〔T40〕） |
| `--deep` | | 用语义检索 |
| `--private` | | 查私密文档集合 |
| `--json` | | 输出 JSON（结构同 `POST /v1/find` 的返回） |
| `--hub` | | 镜像模式下改问中心机 |

```bash
kb find "CUDA out of memory" --category dev -n 8
kb find "代码评审" --type repo --json
kb find --tag 待读 -n 10                 # 列出标了“待读”的，新的在前
kb find "缓存" --tag Redis
kb find --tag RAG --tag 评测             # 同时带这两个标签的；也可以写 --tag RAG,评测
kb find --tag-any RAG,检索 --tag-not 教程  # 带 RAG 或检索、并且不带教程的
```

- 中心机：本地执行，不加锁。
- 在线客户端：转发 `POST /v1/find`。
- 镜像客户端：查本机镜像（先按 `[mirror] auto_pull_hours` 自动拉取；这一次不算向量，失败后 10 分钟内不再试，MCP 的 `kb_find` 会把“镜像没能更新”那句带在结果末尾）；`--hub` 或 `--private` 转发。
- 命令行没有 HTTP 接口的 `days` 和 `sort`。没有结果时退出码是 2。

#### kb read — 读文档

| 参数 | 说明 |
|---|---|
| `ref` | `引用[:起始行[:行数]]`。引用是文档 ID（或前缀）或路径 |
| `--raw` | 从原文开头读（跳过流程卡） |
| `--all` | 读全文（不截断） |
| `--private` | 允许读私密文档 |
| `--json` | 输出 JSON（结构同 `GET /v1/docs` 的返回） |
| `--hub` | 镜像模式下改问中心机 |

```bash
kb read 259b28a8a8
kb read 259b28a8a8:60:40
```

可用性同 `kb find`。转发时是 `GET /v1/docs/<引用>?from=&count=&raw=&all=&private=`。

#### kb topics — 分类表

无参数。列出分类、篇数、说明。可用性同 `kb find`（没有 `--hub` 选项；镜像客户端总是看本机）。转发时是 `GET /v1/topics`。

#### kb recent — 最近添加的和待看队列

| 参数 | 默认 | 说明 |
|---|---|---|
| `-n <N>` | 20 | 条数 |
| `--days <天数>` | | 只看最近这么多天 |
| `--type <类型>` | | `web`、`repo`、`md`、`memo`、`link` … |
| `--later` | | 只列待看队列里未读的，先存的在前 |
| `--done <ID>` | | 把这条标为已读，然后退出 |

```bash
kb recent --later
kb recent --done 1e4b7c9d02
```

- 中心机：本地执行，不加锁。直接读状态库：不做私密过滤，`--type` 按状态库里的类型**原样**比较（不做 `/v1/recent` 的那种映射），`--done` 要写完整 ID。
- 在线客户端：转发 `GET /v1/recent?n=&days=&type=&later=`；`--done` 是 `POST /v1/items/<ID>/edit {"later": "done"}`。
- 只有镜像：不可用。

#### kb status — 入库状态

| 参数 | 默认 | 说明 |
|---|---|---|
| `--status <状态>` | | 只列这种状态：`archived`、`review`、`failed`、`gone`、`blocked_private`、`blocked_sensitive`、`rejected`、`removed`。不写时列出除已入库、已删除、已丢弃之外的 |
| `--limit <N>` | 30 | |

- 中心机：本地执行。
- 在线客户端：转发 `GET /v1/status`（要 write 令牌）。中心机只给待处理的（最多 50 条）：`--status` 在这些里面筛，`--limit` 截条数；`--status archived` 报错并指到 `kb recent`（T98，以前两个参数都被悄悄忽略）。
- 只有镜像：不可用。

#### kb stats — 查询统计

| 参数 | 默认 | 说明 |
|---|---|---|
| `--days <天数>` | 30 | 0 表示日志里的全部 |
| `--top <N>` | 10 | 每个榜单列多少条 |
| `--json` | | 结构同 `GET /v1/admin/stats`（不含 `eval` 和 `llm`） |

只在中心机可用。不加锁。

#### kb eval — 检索评测

| 参数 | 默认 | 说明 |
|---|---|---|
| `action` | `run` | `run` 运行评测；`add "问题" <文档ID>...` 加样例；`suggest` 从查询日志里挑样例；`list` 列出样例 |
| `rest...` | | `add` 时：问题，后面跟一个或多个文档 ID |
| `--category <名>` | | `add`：这个问题查找时限定的分类 |
| `--rerank` | | `run`：加测“语义 + 重排序” |
| `--mode keyword\|auto\|semantic\|rerank` | | `run`：只测一种方式 |
| `-n <N>` | 5 | 每个问题取前几条 |
| `--verbose` | | 列出所有没排在第 1 条的问题 |
| `--min-mrr <X>` | | MRR 低于它时退出码 1 |
| `--no-save` | | 不把这次的结果记为“上次” |
| `--days <天数>` | 90 | `suggest`：看最近多少天的日志 |
| `--write` | | `suggest`：把挑出来的样例写进评测集 |
| `--json` | | |

```bash
kb eval add "CUDA 显存不足怎么办" 259b28a8a8
kb eval --min-mrr 0.7
```

只在中心机可用。不加锁。

### 3.6 管理类

#### kb approve — 确认待确认的文档

| 参数 | 说明 |
|---|---|
| `id` | 文档 ID 或前缀 |
| `--category <名>` | 改用这个分类 |
| `--reject` | 丢弃 |
| `--keep-suspicious` | 保留被标记为疑似注入的段落 |

只在中心机可用。写入锁。

#### kb release — 处理被拦下的文档

| 参数 | 说明 |
|---|---|
| `id` | 文档 ID 或前缀 |
| `--local` / `--redact` / `--allow` / `--reject` | 四选一，必填。含义同 `POST /v1/items/<id>/release` 的 `action` |

```bash
kb release 77a0c3e5b1 --redact
```

只在中心机可用。写入锁。结果是已入库、待确认、已丢弃时退出码 0，否则 1。

#### kb remove — 删除

| 参数 | 说明 |
|---|---|
| `ids...` | 文档 ID 或前缀，可以写多个 |
| `--purge` | 不进回收站，立刻删掉，连 `sources/` 里留存的原件一起删。对已经在回收站里的那一篇：把回收站里那一份和原件一起清掉〔T99〕 |

对已经删除的那一篇再删一次（不带 `--purge`）〔T99〕：报“已经删除，在回收站里”，并给出 `kb trash restore <ID>` 和 `kb remove <ID> --purge` 两条命令。ID 大写也认。

默认进回收站〔T20〕：每篇输出一行 `已删除《标题》，N 天内可以在回收站找回（kb trash restore <ID>）`；回收站关着或用了 `--purge` 时是 `已删除 标题`（`--purge` 再加“（含原件）”）。有删不掉的退出码 1。

只在中心机可用。写入锁。

#### kb move — 改分类

| 参数 | 说明 |
|---|---|
| `id` | 文档 ID 或前缀 |
| `category` | 目标分类 |
| `--public` | 文档原本是私密的，移到普通分类后改为可外发 |

只在中心机可用。写入锁。

#### kb edit — 改标题、备注、标签

| 参数 | 说明 |
|---|---|
| `id` | 文档 ID 或前缀 |
| `--title <标题>` | |
| `--note <备注>` | 传空字符串清空 |
| `--tags <a,b>` | 整体替换 |

只在中心机可用。写入锁。命令行不能改正文，0.4 也不加 `--body`；正文用 HTTP 的 `POST /v1/items/<id>/edit` 或网页改。

改完的提示（T43）：已入库的文档改了标题，提示运行 `kb sync`（标题在检索文件里）；只改了备注、标签，说“查找结果马上更新”（从头部现取），配了 Git 镜像的再加一句下次 `kb sync` 时带到别的机器；待确认里的文档只说“已保存”。

#### kb sync — 生成流程卡并更新索引

无参数。给 `raw_mds/` 里的文档生成流程卡，写进 `rag_ready_mds/`（私密的写进 `rag_ready_private/`，只用本地模型），然后 `qmd update`、`qmd embed`；做完清理临时文件；配了 Git 镜像且 `auto_push` 时顺便发布。

只在中心机可用。同步锁。

#### kb publish — 发布 Git 镜像

| 参数 | 说明 |
|---|---|
| `--no-push` | 只导出并提交，不推送 |

只在中心机可用。同步锁。

#### kb pull — 拉取镜像

| 参数 | 说明 |
|---|---|
| `--no-embed` | 不生成向量（只用关键词查找） |

只在镜像客户端可用。本地执行，不加锁。在中心机上运行会报“这台机器没有配置镜像”。

#### kb cleanup — 清理临时文件

无参数。清理上传的临时文件、转换临时目录、过大的日志、写到一半留下的 `*.tmp`，以及回收站里过了保留天数的〔T20〕（`kb sync` 和 `kb serve` 会自动做）。只在中心机可用。不加锁。

#### kb backup — 备份

| 参数 | 默认 | 说明 |
|---|---|---|
| `--out <目录>` | `[backup] dir`，没设就是 `backups/` | 备份放在哪里 |
| `--keep <N>` | 7 | 只留最近 N 份，0 不清理 |
| `--no-sources` | | 不含 `sources/` 里的原件 |
| `--no-verify` | | 〔T6d〕写完后不验证。默认会验证 |
| `--verify <文件>` | | 〔T6d〕不做备份，只验证一个已有的包 |
| `--vault` | | 〔T23〕只能和 `--verify` 一起用：在终端里问保险箱的主密码，把包里每一条在内存里解开一遍（不显示内容），见 7.8 |

只在中心机可用；`--verify` 不读配置，哪台机器都能跑（换了机器、库坏了时也能查）。不加锁（服务运行中也可以做）。〔T6d〕验证没过时逐条列出问题并以非零状态退出，压缩包留着不删；细节见 5.5。

#### kb restore — 恢复

| 参数 | 默认 | 说明 |
|---|---|---|
| `file` | 必填 | `kb backup` 生成的 `.tar.gz` |
| `dir` | `.` | 恢复到哪个目录 |
| `--force` | | 目录里已有知识库时，覆盖同名文件 |
| `--no-index` | | 只恢复文件，不重建索引 |

不读配置，任何机器都能运行。不加锁。

#### kb token — 管理令牌

| 子命令 | 参数 | 说明 |
|---|---|---|
| `kb token add <name>` | `--scope read\|write\|admin`（默认 `read`）、`--allow-private` | 生成令牌，明文只显示一次。重名时报错 |
| `kb token list` | | 列出令牌 |
| `kb token revoke <name>` | | 吊销 |

```bash
kb token add laptop --scope write
kb token add agent --scope read
```

只在中心机可用。不加锁。直接写状态库，不需要 `kb serve` 在运行。

#### kb doctor — 自检

| 参数 | 说明 |
|---|---|
| `--quick` | 只检查连通性，不做调用测试 |
| `--external` | 对外部模型也做一次真实调用 |
| `--layers` | 【T5】四层校验查全部文档；不带时只查最近更新的 50 篇 |
| `--fix` | 〔T67〕不做检查，只处理下面三件事，做了什么逐条打印。都修好返回 0，有修不了的返回 1 |

中心机和客户端都可用（在本机执行，不转发）。不加锁。

〔T67〕`kb doctor --fix`（`kb/fix.py`）：

- **权限**（只在 Linux、macOS 上）：状态目录 `.kb/` 和它下面所有的目录、文件，去掉组和其他人的权限位（0755 → 0700，0644 → 0600；属主的权限不加不减）；备份目录同样，里面只动备份包 `kb-backup-*.tar.gz`。不是自己的文件跳过并列出来，符号链接不跟。知识库目录本身、文档目录（`raw_mds/` 等）、备份目录里别的文件不动。每条打印成 `[已改] .kb/state.db 0644 → 0600`，同一类超过 20 条时后面合成一句。
- **旧的拦下原因**（只在中心机上；客户端提示“到中心机上运行”）：T62 以前写下的原因里，密码露前 4 个和后 2 个字符。把状态库 `reasons` 和文档头 `review_reasons` 里这样的片段换成现在的写法（只露第 1 个字符，后面最多 12 个 `*`）。只从文字里认：只认“密码或口令”这一类的例子；有星号但新旧两种写法都对不上的不动，最后说有几处。不重新扫原件；`review_reasons` 不在检索文件里，不用同步。跑第二遍什么都不改。

- **对账**〔T80〕（只在中心机上）：文档文件的头部和状态库对不上的，能修的修，修不了的逐条列出该怎么办；细则见 `docs/04-PIPELINE.md` 4.5。修不了的有一处，退出码是 1。`kb doctor --layers` 只报不修。

不带 `--fix` 时，状态目录或备份目录别人能进的提醒后面多一句“运行 kb doctor --fix 可以自动处理”。

### 3.7 服务类

#### kb serve — 启动服务

| 参数 | 默认 | 说明 |
|---|---|---|
| `--host <地址>` | `[serve] host`（`127.0.0.1`） | 监听地址 |
| `--port <端口>` | `[serve] port`（8765） | |
| `--allow-internal-fetch` | | 允许抓取内网地址（默认拒绝） |
| `--log-level <级别>` | `info` | 运行时往标准错误写多少（T82）：`debug`、`info`（每个请求一行，后台线程做了什么）、`warning`（只留提醒和出错）、`error`。每行的样子没变。启动时的那几行说明不受它管 |

只在中心机可用。命令本身不拿锁；每个写请求在服务内部拿写入锁（等 900 秒），同步拿同步锁（等 3600 秒）。启动时带起常驻 QMD、队列线程、提醒线程。

#### kb daemon — 常驻 QMD

| 参数 | 说明 |
|---|---|
| `action` | `start`、`stop`、`status` |

中心机和镜像客户端可用（只配了 `[remote]` 的在线客户端不可用）。不加锁。`kb serve` 会自动带起，一般不用手动。

#### kb mcp — MCP 入口（stdio）

| 参数 | 说明 |
|---|---|
| `--allow-private` | 允许 Agent 查私密文档（默认不允许） |

所有机器都可用。不加锁。见第 4 章。

#### kb init — 新建知识库或设成客户端

| 参数 | 默认 | 说明 |
|---|---|---|
| `dir` | `.` | 知识库目录 |
| `--client <URL>` | | 这台机器只做客户端：填中心机地址 |
| `--mirror <GIT地址>` | | 这台机器用 Git 镜像；可以和 `--client` 一起用 |
| `--local-model <NAME>` | | 本地模型（Ollama） |
| `--local-url <URL>` | `http://127.0.0.1:11434` | Ollama 地址 |
| `--admin-token <NAME>` | | 顺便生成一个管理权限的令牌 |
| `--no-qmd` | | 不建立 QMD 索引 |

不读配置，任何机器都能运行。不加锁。

### 3.8 周边

#### kb remind — 提醒

| 参数 | 说明 |
|---|---|
| `text...` | 一句带时间的话。不写时列出未完成的。认出的时间已经过了（“今天 8 点”）时不存，打印 `[错误] 这个时间已经过了（…）。改个时间再存`，退出码 1 |
| `--all` | 列出时包括已完成的 |
| `--done <ID>` | 标为完成（重复的排到下一次） |
| `--delete <ID>` | 删除 |

```bash
kb remind "明天 9 点 给服务器续费"
kb remind "每月 1 号 备份路由器配置"
kb remind --done 4e9a1c07
```

- 中心机：本地执行，不加锁。
- 在线客户端：转发。新建 `POST /v1/reminders {text, tz_offset}`（带本机时区）；`--done` / `--delete` 是 `POST /v1/reminders/<ID> {"action": "done" | "delete"}`；列出是 `GET /v1/reminders?which=todo|all`。
- 只有镜像：不可用。

#### kb vault — 保险箱

| `action` | 其余参数 | 说明 |
|---|---|---|
| `status` | | 有没有保险箱、多少条、公钥指纹（和扩展里显示的算法相同）；客户端还说和本机记下的公钥是不是一致（T60） |
| `init` | | 设主密码（至少 8 位），显示恢复码（只显示一次） |
| `add` | `<名称> [内容 \| -]` | 存一条。不写内容会提示输入（不回显），`-` 从标准输入读。不用输主密码（只用公钥加密）。客户端先拿中心机给的公钥和本机记下的比：对不上时要求输主密码，解锁后用账户密钥加密（T60） |
| `list` | `[关键词...]` | 列出条目（只有名称，不解密）；给了关键词就只列名称里有这些词的 |
| `show` | `<id>` | 输主密码，解密并打印 |
| `rm` | `<id>...` | 删除 |
| `passwd` | | 换主密码（恢复码不变） |
| `recover` | | 用恢复码重设主密码，旧恢复码作废，给一个新的 |
| `recovery` | | 换一个新的恢复码 |

```bash
kb vault init
kb vault add "公司 VPN 账号"
kb vault show 0f3a9c21d4
```

加解密都在运行命令的这台机器上做，需要 PyNaCl（`pip install "pkbs[vault]"`，要装进 kb 所在的那个 Python；缺的时候命令会给出完整的那一行）。

- 中心机：直接读写状态库，不加锁。
- 在线客户端：转发到 `/v1/vault...`（要 write 令牌）；传输的只有密文。公钥按中心机地址记在客户端目录的 `.kb/vault-pins.json`（文件 0600、目录 0700）：`init`、解锁的命令（`show`、`passwd`、`recovery`、`recover`）记由私钥算出的，`add` 第一次用时记中心机给的（T60）。
- 只有镜像：不可用。

### 3.9 总表

“客户端”两列：本地 = 在这台机器上执行；转发 = 交给中心机的 `kb serve`；× = 不可用。“都配”的机器按“在线”和“镜像”里更宽的那个算（查询类优先走镜像）。

| 命令 | 用途 | 中心机 | 在线客户端 | 镜像客户端 | 锁 |
|---|---|---|---|---|---|
| `add` | 入库 | 本地 | 转发 | × | 写入 |
| `watch` | 监视文件夹 | 本地 | × | × | 自己管（写入 + 同步） |
| `memo` | 备忘 | 本地 | 转发 | × | 写入 |
| `link` | 只收藏网址 | 本地 | 转发（书签文件夹除外） | × | 写入 |
| `retry` | 重新处理 | 本地 | × | × | 写入 |
| `refresh` | 更新已入库内容 | 本地 | × | × | 写入 |
| `reprocess`（0.4.0，详见 5.5） | 老文档回填 | 本地 | × | × | 写入 |
| `find` | 查找 | 本地 | 转发 | 本地；`--hub` / `--private` 转发 | 无 |
| `read` | 读文档 | 本地 | 转发 | 本地；`--hub` / `--private` 转发 | 无 |
| `topics` | 分类表 | 本地 | 转发 | 本地 | 无 |
| `tags`（0.5.0，详见 5.1） | 标签：列出、体检、合并、别名、去掉（T42） | 本地 | `list` 转发；其余 × | × | `merge` / `alias` / `remove` 拿写入锁，其余无 |
| `recent` | 最近与待看 | 本地 | 转发 | × | 无 |
| `status` | 入库状态 | 本地 | 转发 | × | 无 |
| `stats` | 查询统计 | 本地 | × | × | 无 |
| `eval` | 检索评测 | 本地 | × | × | 无 |
| `approve` | 确认入库 | 本地 | × | × | 写入 |
| `release` | 处理被拦下的 | 本地 | × | × | 写入 |
| `remove` | 删除：默认进回收站，`--purge` 彻底删除（7.8） | 本地 | × | × | 写入 |
| `move` | 改分类 | 本地 | × | × | 写入 |
| `edit` | 改标题、备注、标签 | 本地 | × | × | 写入 |
| `sync` | 流程卡和索引 | 本地 | × | × | 同步 |
| `publish` | 发布镜像 | 本地 | × | × | 同步 |
| `pull` | 拉取镜像 | ×（报错） | × | 本地 | 无 |
| `cleanup` | 清理临时文件 | 本地 | × | × | 无 |
| `backup` | 备份；`--verify <文件>` 验证一个备份包，再加 `--vault` 用主密码试解保险箱（7.8） | 本地 | `--verify` 本地；其余 × | `--verify` 本地；其余 × | 无 |
| `restore` | 恢复 | 本地 | 本地 | 本地 | 无 |
| `token` | 管理令牌 | 本地 | × | × | 无 |
| `doctor` | 自检 | 本地 | 本地 | 本地 | 无 |
| `serve` | 启动服务 | 本地 | × | × | 请求内部拿 |
| `daemon` | 常驻 QMD | 本地 | × | 本地 | 无 |
| `mcp` | MCP 入口 | 本地 | 本地（工具转发） | 本地（工具查镜像） | 无 |
| `init` | 新建或设成客户端 | 本地 | 本地 | 本地 | 无 |
| `trash` | 回收站：列出、放回去、彻底删除、清空（7.8） | 本地 | × | × | 写入 |
| `related` | 库里相关的（7.8） | 本地 | 转发 | 本地（`--hub` 改问中心机） | 无 |
| `repos` | 开源项目排行（7.8） | 本地 | 转发 | 本地（`--hub` 改问中心机） | 无 |
| `links` | 网址逐条查找（7.8） | 本地 | 转发 | 本地（`--hub` 改问中心机） | 无 |
| `review` | 回顾：这段时间存了什么、待看、三篇旧收藏（7.8） | 本地 | 转发 | × | 无 |
| `remind` | 提醒 | 本地 | 转发 | × | 无 |
| `vault` | 保险箱 | 本地 | 转发（只传密文） | × | 无 |

---

## 4. MCP

实现：`kb/mcp.py`。让支持 MCP 的 Agent 把知识库当成四个**只读**工具用。入库和管理不走 MCP；提醒、保险箱、统计都不在 MCP 里。

### 4.1 两种接法

| | stdio：`kb mcp` | HTTP：`POST /mcp` |
|---|---|---|
| 怎么连 | Agent 在本机把 `kb mcp` 当子进程启动，标准输入输出每行一条 JSON-RPC 消息 | Agent 直接请求中心机，每个请求一条（或一组）消息，直接以 JSON 回复，无会话、无推送流 |
| 那台机器要装 kb 吗 | 要 | 不用 |
| 鉴权 | 无（本机进程）。在客户端上转发给中心机时用 `KB_TOKEN` | `Authorization: Bearer <令牌>`，read 权限即可；不认会话 Cookie |
| 私密文档 | 启动时加 `--allow-private` 才行 | 令牌要有 `allow_private` |
| 查的是哪里 | 和 `kb find` 一样：中心机查本机；在线客户端转发；镜像客户端查镜像（私密查询转发给中心机） | 中心机本机 |
| 查询日志里的 `device` | `mcp`（本机查时） | 令牌名 |
| 限速 | 无（转发时受中心机限速） | 每一次 `tools/call` 各算一次（一组消息里有几次算几次，T78） |

接入示例：

```bash
# stdio
claude mcp add kb -- kb mcp

# HTTP
claude mcp add --transport http kb http://<中心机地址>:8765/mcp --header "Authorization: Bearer <只读令牌>"
```

### 4.2 协议

JSON-RPC 2.0。支持的协议版本：`2025-06-18`、`2025-03-26`、`2024-11-05`；客户端要求的版本不在其中时回 `2025-06-18`。

| 方法 | 返回 |
|---|---|
| `initialize` | `protocolVersion`、`capabilities: {"tools": {"listChanged": false}}`、`serverInfo: {"name": "kb", "title": "个人知识库", "version": <版本号>}`（版本号是 `kb/__init__.py` 的 `__version__`）、`instructions`（一段检索规范，内容和 `AGENTS.md` 一致的精简版） |
| `ping` | `{}` |
| `tools/list` | `{"tools": [...]}` |
| `tools/call` | `{"content": [{"type": "text", "text": "..."}], "isError": 布尔}` |
| `resources/list` | `{"resources": []}` |
| `prompts/list` | `{"prompts": []}` |
| 其他 | 错误 `-32601 Method not found: <方法>` |

- 没有 `id` 的消息是通知，不回复。
- 消息格式不对：错误 `-32600 Invalid Request`。不是合法 JSON：`-32700 Parse error`。
- `tools/call` 的工具名不认识：错误 `-32602 Unknown tool: <名字>`；`arguments` 不是对象、带了没定义的参数：`-32602 Invalid params: <中文说明>`。
- **工具本身的失败不是 JSON-RPC 错误**：按正常结果返回，`isError: true`，`text` 是 `失败：<原因>`。这样 Agent 能看到原因、换个查法。内部异常统一是 `失败：知识库内部错误`。

### 4.3 工具

四个工具（第四个 `kb_related` 是 T19 加的，定义见 7.9）都带 `annotations: {"readOnlyHint": true, "openWorldHint": false}`，`inputSchema` 都是 `additionalProperties: false`。
返回都是**一段文本**（不是结构化 JSON），格式和命令行输出相同。

只有允许访问私密文档时（stdio 加了 `--allow-private`，或 HTTP 的令牌有 `allow_private`），`kb_find`、`kb_read`、`kb_related` 的参数表里才会出现 `private`。不允许时传 `private: true` 会得到 `失败：这个入口不允许访问私密文档`。

#### kb_topics — 知识库有哪些分类

参数：无。

返回：每个分类一行，`<分类名>（<N> 篇[，私密]）：<说明>`。没有分类时是 `知识库里还没有分类。`

```json
{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "kb_topics", "arguments": {}}}
```

```json
{"jsonrpc": "2.0", "id": 2, "result": {"content": [{"type": "text",
  "text": "dev（42 篇）：开发环境与工具\npersonal（3 篇，私密）：个人资料"}], "isError": false}}
```

#### kb_find — 在知识库里查找

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `query` | 字符串 | 和 `tag` 至少给一个 | | 查询词，1 到 3 个，多个词是“且” |
| `tag` | 字符串 | 和 `query` 至少给一个 | | 只在带这个标签的文档里找；只给它时按日期列出〔T39〕。几个标签用逗号隔开，要同时带，最多 5 个〔T46〕 |
| `tag_any` | 字符串 | 否 | | 〔T64〕带其中任何一个标签就算；逗号隔开，最多 5 个 |
| `tag_not` | 字符串 | 否 | | 〔T64〕不带这些标签；逗号隔开，最多 5 个。只给它时还要给 `query` |
| `category` | 字符串 | 否 | | 只在这个分类里找 |
| `type` | 字符串 | 否 | | 只找这种来源：`repo`、`web`、`pdf`、`md` 等 |
| `deep` | 布尔 | 否 | false | 用语义检索 |
| `n` | 整数 | 否 | 5 | 1 到 20；只给 `tag` 时 1 到 50〔T40〕 |
| `private` | 布尔 | 否 | false | 只在允许时存在 |

没有 `trust`、`days`、`sort`（HTTP 的 `/v1/find` 有）。

返回：和 `kb find` 不带 `--json` 时一样的文本。每条结果两到数行：标题和（分类 · 类型 · 可信度）、`引用 <ID> · 流程卡 N 行 · 命中第 N 行 · 相关度 X`、项目信息、各种“注意”、用户备注、摘录。末尾一行提示改成了 `读流程卡：kb_read(ref)    读原文片段：kb_read(ref, start, count)`。
没有结果时是一段“没有找到。换一组更少、更准的词再试……”的文字，`isError` 仍是 false。

失败：`query 和 tag 至少给一个`、`没有分类 '...'`、qmd 相关的错误。只给 `tag` 而没有文档带它时不算失败，返回“没有文档带标签 X……”的文字。

#### kb_read — 读知识库里的文档

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `ref` | 字符串 | 是 | | `kb_find` 结果里的引用（文档 ID） |
| `start` | 整数 | 否 | | 从第几行开始读 |
| `count` | 整数 | 否 | 80 | 读多少行，上限 400。**只在给了 `start` 时生效** |
| `raw` | 布尔 | 否 | false | 跳过流程卡，从原文开头读 |
| `private` | 布尔 | 否 | false | 只在允许时存在 |

不给 `start` 和 `raw` 时只返回流程卡。没有“读全文”的选项。

返回：第一行是 `[<路径> 第 A–B 行，共 N 行；继续读：kb_read(ref="...", start=B+1)]`（读到末尾时没有“继续读”），后面是内容。

T90 起：

- 第一行和 `kb read` 用同一个函数拼，读流程卡时带上“原链接已失效”“项目：★… · 最近提交…”“用户备注：…”。
- 一次最多给 40000 个字，在行边界截，第一行多一句“太长，只给到第 N 行”；单独一行就超了的截在字上，写“第 N 行有 M 个字，只给了前 40000 个”。
- `start` 超过总行数回错误 `这篇只有 N 行，start 写大了`。
- 四个工具都不收没定义的参数：回 `kb_find 没有参数 tags。可用的有：…`。以前悄悄忽略。
- `arguments` 不是对象回 JSON-RPC 错误 `Invalid params: arguments 应该是一个对象`（以前说成 `Unknown tool`）。
- 提示里的命令行写法换成工具的写法（`--deep` → `deep=true`、`--category / --type` → `category、type 参数`、`--private` → `private=true`）。
- `kb_find` 的每条结果多一行 `标签：a、b`（最多 8 个；`kb find` 也一样）。语义检索试过仍没有结果时说“关键词和语义检索都试过了”，不再叫人加 `--deep`。

失败：`ref 不能为空`、`找不到文档 ...`、`这是私密文档。...`。

```json
{"jsonrpc": "2.0", "id": 3, "method": "tools/call",
 "params": {"name": "kb_read", "arguments": {"ref": "259b28a8a8", "start": 60, "count": 40}}}
```

```json
{"jsonrpc": "2.0", "id": 3, "result": {"content": [{"type": "text",
  "text": "[dev/cuda-oom-259b28.md 第 60–99 行，共 214 行；继续读：kb_read(ref=\"259b28a8a8\", start=100)]\n## 现象\n..."}], "isError": false}}
```

### 4.4 权限小结

| 能力 | stdio | HTTP |
|---|---|---|
| 四个工具 | 总是可用 | read 及以上 |
| 私密文档 | `--allow-private` | 令牌的 `allow_private` |
| 备忘 | `kb_find` 加 `type: "memo"` 或 `category: "_memo"` 才查得到 | 同左 |
| 提醒、保险箱、入库、管理 | 没有 | 没有 |

---

## 5. 0.4 和 0.5 新增的接口（都已实现）

> **0.5.0 发版时的状态：本章的接口、字段和命令全部已实现。** 0.4.0 里有的：5.2 的 `code_normalized`（T4）、5.3（T6）、5.5（T6a–T6d）；0.5.0 新增的：5.1（标签 T8、分类建议 T9）、5.2 的 `page` / `describe` / `origin_*`（T10）和网址的 `tags`（T13）、5.4 里标了 T7–T13 的行。接口已列进第 2 章的总表（第 60–70 号）。
> 接口的路径、参数、返回字段以本章为准；处理逻辑以 `docs/04-PIPELINE.md` 为准；哪个任务做哪个接口以 `docs/10-WORKPACKAGES.md` 为准（`docs/00-PLAN.md` 7.1）。
> 归属：5.1 的标签接口和命令 T8，分类建议 T9；5.2 的 `page` / `describe` / `origin_*` T10，`code_normalized` T4；5.3 T6；5.4 各行标了任务；5.5 是 T6a–T6d。

设计原则（和现有接口保持一致）：

- 路径用 `/v1/` 前缀、小写名词；管理操作放 `/v1/admin/` 下。
- 错误仍是 `{"error": "中文说明"}` + HTTP 状态码（T82 起另带一个 `code`，见 1.7）。
- 权限沿用 read / write / admin 三级和 `allow_private`：只读的汇总信息给 read；改动全库的治理操作给 admin；条目自己的历史跟着条目接口走（write + 私密检查）。
- 改动文档的操作在服务端拿写入锁；改完已入库的文档后调用 `schedule_sync()`。
- 返回里带一个给人看的 `message`。
- `/v1/add` 的新字段都是可选的，老客户端不带也能用；服务器不认识的字段照旧忽略。

### 5.1 标签（WP4）

背景：分类保持一级；标签开放、多选，每条 3 到 6 个；入库前归一化（大小写、空白、别名表）；别名表有三个来源：内置的一小张、`kb.toml` 的 `[tags.aliases]`、历次合并自动记下的（状态库 `meta` 表的 `tag_aliases` 键；分类建议在 `category_suggestions` 键，不加表）。每篇最多 10 个，每个最长 40 个字符（模型给的超长标签丢掉，用户输入的截到 40）。

#### GET /v1/tags — 标签和次数　【T8，已实现】

权限：read。只读令牌（Agent）也可以看，方便它用标签缩小范围。
没有 `allow_private` 的令牌：私密文档上的标签不计入；有的令牌一律计入，没有另外的开关。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `q` | 字符串 | | 标签里包含这个词（不分大小写） |
| `category` | 字符串 | | 只统计这个分类里的文档 |
| `sort` | 字符串 | `count` | `count` 按次数从多到少；`name` 按名字 |
| `limit` | 整数 | 200 | 夹到 1 到 1000 |
| `offset` | 整数 | 0 | 跳过排好序的前几个，用来翻页〔T49〕；负数当 0，超过 `total` 返回空的 `tags` |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | 整数 | 不同标签的个数（筛选后、截断前，和 `offset` 无关） |
| `tags` | 数组 | 每项 `{name, count}`。`name` 是归一化之后的写法 |

```bash
curl -s "$KB/v1/tags?limit=3" -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"total": 87, "tags": [{"name": "python", "count": 31}, {"name": "nginx", "count": 12}, {"name": "备份", "count": 9}]}
```

错误：400 `没有分类 '...'`；`limit`、`offset` 不是数字时 400 `参数 <名> 应该是数字`。

统计范围（`docs/04-PIPELINE.md` 6.3）：已入库文档头部的 `tags`；不含 `review/`、`_collections`、`_links`（那里的标签是自动生成的主题名），包含 `_memo`（用户自己打的）。

#### GET /v1/admin/tags/check — 标签体检　【T8，已实现】

权限：admin。列出疑似重复的标签组，和只用过一次的标签。不改文档和别名。
没有 `allow_private` 的令牌：私密文档不计入（它们的标签、标题都不出现）。
有 `allow_private` 的令牌读的是整个库：顺手把两类问题的数量（不受 `limit` 截断）记进状态库 `meta.tags_check`，和 `kb tags check`、每月体检一样，`GET /v1/admin/overview` 的 `tags_check`、侧栏的数字、`kb doctor` 跟着变〔T47〕。没有的不记（数量不全）。
〔T65〕体检结果在 `kb serve` 的内存里缓存（`webadmin.cached_check`）：打字找标签、翻页都读这个接口，库没变就不重算。指纹由每篇文档头部所在文件的修改时间和大小、别名表、“不是重复”表、区分大小写的词、当天的日期算出来，任何一样变了就重算；看得到私密的和看不到的各存一份。只在内存里，不落盘，命令行不用它。上面说的“记下数量”只在重算的那一次做。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `limit` | 整数 | 50 | 每个榜单最多多少项，夹到 1 到 500 |
| `singletons_limit` | 整数 | 同 `limit` | 只管 `singletons`：这一页最多多少个，夹到 1 到 500〔T51〕 |
| `singletons_offset` | 整数 | 0 | 只管 `singletons`：跳过前几个，用来翻页（顺序按名字）〔T51〕。负数当 0，超过 `singletons_found` 返回空列表。疑似重复用 `duplicates_offset` 翻页 |
| `duplicates_offset` | 整数 | 0 | 只管 `duplicates`：跳过前几组，用来翻页（顺序是把握大的在前）〔T65〕。负数当 0，超过 `duplicates_found` 返回空列表。这一页最多 `limit` 组 |
| `fresh` | `1` | | 〔T65〕不用缓存，重新算一遍体检（网页的“重新检查”）。平时不用给：库、别名表、“不是重复”表一变，缓存自己就失效 |
| `q` | 字符串 | | 找标签〔T50〕：疑似重复只列有一个标签含这个词的组，只用过一次的按名字筛；比法和 `GET /v1/tags` 的 `q` 一样（不分大小写，全角半角算一样）。在截断前筛，所以排在 `limit` 后面的也找得到。不影响下面的 `*_total` 和记下的数量 |

返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | 整数 | 不同标签的总数 |
| `docs` | 整数 | 算了多少篇文档（没有标签的也算；清单和网址文档不算）〔T50〕 |
| `uses` | 整数 | 标签一共用了多少次（每篇每个标签算一次）；`uses / docs` 是平均每篇几个〔T50〕 |
| `duplicates` | 数组 | 疑似重复的组，每项见下 |
| `duplicates_total` | 整数 | 疑似重复一共多少组，不受 `limit` 截断，也不受 `q` 影响〔T49〕 |
| `singletons_total` | 整数 | 只用过一次的一共多少个，不受 `limit` 截断，也不受 `q` 影响〔T49〕 |
| `duplicates_found` | 整数 | 按 `q` 筛出来多少组（截断前）；没给 `q` 时等于 `duplicates_total`〔T50〕 |
| `duplicates_sure` | 整数 | 〔T65〕`confidence` 是 `sure` 的有多少组（给了 `q` 时是筛出来的里面的；不受翻页影响）。网页的“按建议全部合并（N 组）”用它。旧版本没有这一项 |
| `singletons_found` | 整数 | 按 `q` 筛出来多少个（截断前）；没给 `q` 时等于 `singletons_total`〔T50〕 |
| `duplicates_tags` | 整数 | 疑似重复一共涉及多少个不同的标签（全部的组，不受 `q`、`limit` 影响）〔T50〕 |
| `singletons` | 数组 | 只用过一次的标签。每项 `{name, id, title, suggest}`：`id` 和 `title` 是用它的那篇文档；`suggest` 是最接近的已有标签（`kb/tags.py` 的候选算法算的），没有就是空串，界面不显示建议。只给返回的这一页算，和整库体检时算出来的一样（T52） |
| `aliases` | 对象 | 当前生效的别名表：`{<别名>: <正名>}`，三个来源合并之后的 |
| `recorded` | 字符串数组 | `aliases` 里哪些别名是合并时记下的（存在状态库里，可以用 `DELETE /v1/admin/tags/alias` 删）；其余来自 `kb.toml` 或内置，删不了 |

`duplicates` 每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `tags` | 数组 | `[{name, count, user}, …]`。`user` 是有多少篇文档上这个标签是用户手动打的 |
| `suggest` | 字符串 | 建议留下的那个。顺序按 `docs/04-PIPELINE.md` 6.7：用户手动打的 > 使用次数多的 > 别名表里的正名 > 更长的 |
| `rule` | 字符串 | 命中的规则 `R1` 到 `R6`（同上一节） |
| `confidence` | 字符串 | `sure` 确定 / `likely` 疑似 / `unlikely` 可能不是重复（两个标签在 2 篇以上文档里同时出现时降到这一档） |
| `reason` | 字符串 | 给人看的依据，如 `只差大小写`、`只差空白或连字符`、`字面很接近` |

判定只用字面重合度和使用次数，不用向量。标过“不是重复”的两个标签不再成组（见下面的 `notdup`）。

```bash
curl -s $KB/v1/admin/tags/check -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"total": 87,
 "duplicates": [{"tags": [{"name": "k8s", "count": 14, "user": 3}, {"name": "K8S", "count": 2, "user": 0}],
                 "suggest": "k8s", "rule": "R1", "confidence": "sure", "reason": "只差大小写"}],
 "singletons": [{"name": "临时笔记", "id": "c0ffee1234", "title": "示例", "suggest": ""}],
 "duplicates_total": 1, "singletons_total": 1, "duplicates_found": 1, "singletons_found": 1,
 "duplicates_tags": 2, "docs": 40, "uses": 164,
 "aliases": {"kubernetes": "k8s", "js": "javascript"}, "recorded": ["kubernetes"]}
```

每月自动跑一次（`App._housekeeping`），结果的条数记在 `GET /v1/admin/overview` 的 `tags_check: {duplicates, singletons, at}` 里（没跑过时是 null），后台导航上的数字用它。

#### POST /v1/admin/tags/notdup — 标记“不是重复”　【T8，已实现】

权限：admin。请求体 `{"a": "…", "b": "…"}`：这两个标签以后不再被体检列成一组（记在状态库 `meta` 表的 `tags_not_dup`）。拿写入锁。
返回 `{"message": "已记下：a 和 b 不是重复"}`。错误：400 `a 和 b 都要填`、`两个标签不能相同`。

#### POST /v1/admin/tags/merge — 合并标签　【T8，已实现】

权限：admin。把 `from` 里的标签在所有文档上换成 `to`，并把 `from → to` 记进别名表（以后入库时自动归一）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `from` | 字符串数组 | 是 | | 要合并掉的标签，1 到 50 个。不能包含 `to` |
| `to` | 字符串 | 是 | | 留下的标签。可以是一个还不存在的新名字（相当于改名）。截到 40 字符 |
| `alias` | 布尔 | 否 | true | 是否把这次合并记进别名表。`false` 时只改现有文档 |
| `dry_run` | 布尔 | 否 | false | 只算会影响多少篇，不改 |

返回（`tags.merge(cfg, store, sources, target, *, alias=True, dry_run=False)` 的结果）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `to` | 字符串 | 归一化之后的目标标签 |
| `merged` | 字符串数组 | 实际合并掉的标签（库里确实有的那些） |
| `changed` | 整数 | 改了多少篇文档 |
| `aliases_added` | 整数 | 新记了多少条别名（`alias: false` 或 `dry_run` 时是 0） |
| `touched` | 整数 | 其中已入库、需要重新同步的篇数 |
| `files` | 字符串数组 | 〔T66〕动到（`dry_run` 时是会动到）的文档，相对知识库目录的路径，排过序。网页分几次调这个接口时用它数一共改几篇，同一篇只算一次。旧版本没有这一项 |
| `message` | 字符串 | 如 `已把 2 个标签合并到 k8s，改了 7 篇` |

行为约定：

- 拿写入锁；逐篇改文档头部的 `tags`（去重、保持顺序），走和 `manage.edit_item` 相同的写法。
- 合并**不算**手动改标签：不写也不改文档头部的 `tags_by`、`tags_at`（“手动改过”的标记，见 `docs/04-PIPELINE.md` 6.6）。
- 有已入库的文档被改动时 `schedule_sync()`。
- 私密文档：令牌有 `allow_private` 时一起改；没有时计划和执行都跳过私密文档，返回里的篇数也不含它们（T84；以前总是一起改）。命令行 `kb tags merge` 总是一起改。
- `dry_run` 时什么都不写，`changed` 是会改的篇数。
- 每次合并写一条服务日志（谁、哪些标签并到哪个、改了几篇）。

错误：400 `from 不能为空`、`to 不能为空`、`to 不能出现在 from 里`、`一次最多合并 50 个标签`；404 `没有这些标签`（`from` 里一个都不存在）；423 写入锁被占。

实现时定下来的细节（T8）：`from` 也接受单个字符串；`kb.toml` 的 `[tags.aliases]` 和这次合并方向相反时，`message` 末尾多一句提醒（配置的优先级最高，要改得改配置）；合并的方向和内置别名表相反时（如把 `Kubernetes` 并到 `k8s`），别名表里另记一条指向目标自己的项来盖过内置表，所以 `aliases_added` 可能比 `from` 的个数多 1。

```bash
curl -s $KB/v1/admin/tags/merge -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"from": ["K8S", "kubernetes"], "to": "k8s"}'
```

```json
{"to": "k8s", "merged": ["K8S", "kubernetes"], "changed": 7, "aliases_added": 2, "touched": 7,
 "message": "已把 2 个标签合并到 k8s，改了 7 篇"}
```

只记别名、不改现有文档（命令行的 `kb tags alias <别名> <标签>`）用单独的接口：

#### POST /v1/admin/tags/alias — 只记一条别名　【T8，已实现】

权限：admin。请求体 `{"alias": "…", "tag": "…"}`：把 `alias → tag` 记进别名表（状态库 `meta` 表的 `tag_aliases`），不改现有文档。拿写入锁。错误：400 `alias 不能为空`、`tag 不能为空`、`别名不能和标签相同`。

```bash
curl -s $KB/v1/admin/tags/alias -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"alias": "容器编排", "tag": "k8s"}'
```

#### DELETE /v1/admin/tags/alias — 删一条别名　【T8，已实现】

权限：admin。请求体 `{"alias": "…"}`。只能删合并或上一个接口记下的别名（状态库里的）；`kb.toml` 的 `[tags.aliases]` 和内置表里的删不了。不改现有文档。拿写入锁。
返回 `{"message": "已删除别名 …"}`。错误：404 `没有这条别名`；400 `这条别名写在 kb.toml 里或是内置的，不能在这里删`。

#### POST /v1/admin/tags/remove — 去掉标签　【T42，已实现】

权限：admin。把 `tags` 里的标签从所有文档上去掉（命令行的 `kb tags remove`）。处理逻辑见 `docs/04-PIPELINE.md` 6.5 的“去掉”。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `tags` | 字符串数组或字符串 | 是 | | 要去掉的标签，1 到 50 个 |
| `dry_run` | 布尔 | 否 | false | 只算会改几篇，不改 |

返回（`tags.remove(cfg, store, names, *, dry_run=False)` 的结果）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `removed` | 字符串数组 | 实际去掉的标签（至少有一篇文档的 `tags` 或 `user_tags` 里有的那些） |
| `changed` | 整数 | 改了多少篇文档 |
| `touched` | 整数 | 其中已入库、需要重新同步的篇数 |
| `message` | 字符串 | 如 `已从 3 篇文档上去掉标签 urls`；`dry_run` 时 `会从 3 篇文档上去掉标签 urls（没有改动）` |

行为约定：

- 拿写入锁。改的是 `tags`、`user_tags`，还有 `collections` 里同名的（清单的名字，不去掉的话重新入库会加回来）。不动 `_links`、`_collections`。
- 认法和合并一样（不分大小写、空格和连字符，区分大小写的那几个词除外），不查别名表。
- 不算手动改标签：`tags_by`、`tags_at` 不动。私密文档的处理同合并（看令牌有没有 `allow_private`）。
- 不记别名，不拦以后：模型以后还可能打上这个标签。不想让模型再用，写进 `kb.toml` 的 `[tags] stop`。
- `touched` 大于 0 时 `schedule_sync()`；真改时写一条服务日志（谁、去掉了哪些、改了几篇）。
- 〔T66〕返回里还有 `files`（字符串数组）：动到的文档，含义同合并接口的 `files`。

错误：400 `tags 不能为空：要给出去掉的标签`、`一次最多去掉 50 个标签`；404 `没有这些标签：…`（一个都不在 `tags` 和 `user_tags` 里）；423 写入锁被占。

```bash
curl -s $KB/v1/admin/tags/remove -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"tags": ["urls"], "dry_run": true}'
```

```json
{"removed": ["urls"], "changed": 3, "touched": 3, "message": "会从 3 篇文档上去掉标签 urls（没有改动）"}
```

#### GET /v1/admin/categories/suggestions — 分类建议队列　【T9，已实现】

权限：admin。模型想新增的分类只进建议队列，不自动生效；这里列出来给人决定。
建议只在一种情况下产生：模型觉得现有分类都不合适，文档落进 `_unsorted` 进了待确认，同时模型给了一个新分类名（`docs/04-PIPELINE.md` 6.8）。所以触发建议的文档都还在待确认里，没有入库到别的分类。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `status` | 字符串 | `open` | `open` 还没处理的；`ignored` 已忽略的；`all` 全部 |

返回 `{"suggestions": [...]}`，每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | 字符串 | 模型建议的分类名。记录之前先转小写，不符合分类名规则 `[a-z][a-z0-9_-]{1,30}` 的直接忽略，所以这里的名字都能直接用来建分类 |
| `description` | 字符串 | 模型给的一句说明（第一次给的；原来为空时用后来的补上，按 `docs/04-PIPELINE.md` 6.8） |
| `count` | 整数 | 被建议过多少次 |
| `ignored_count` | 整数 | 被忽略时的 `count`；没忽略过是 0 |
| `items` | 数组 | 触发建议的文档，最多 5 项 `{id, title, status}`。读的时候按存下的例子 ID 现查；已经不在库里的例子不出现；令牌没有 `allow_private` 时私密文档不出现（`count` 照旧算它们）〔T55〕。`status` 仍是 `review` 的才能被“采纳时一并归类” |
| `first_at` / `last_at` | 时间戳 | 第一次和最近一次被建议的时间（纪元秒） |
| `status` | 字符串 | `open` / `ignored` |

```bash
curl -s $KB/v1/admin/categories/suggestions -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"suggestions": [{"name": "ml", "description": "机器学习相关的笔记和论文", "count": 4,
  "ignored_count": 0,
  "items": [{"id": "c0ffee1234", "title": "LoRA 微调笔记", "status": "review"}],
  "first_at": 1796400000.0, "last_at": 1796500000.0, "status": "open"}]}
```

#### POST /v1/admin/categories/suggestions — 处理建议　【T9，已实现】

权限：admin。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `name` | 字符串 | 是 | 建议的分类名 |
| `action` | 字符串 | 是 | `ignore` 忽略：记下 `ignored_count = count`，之后要 `count - ignored_count >= 5` 才重新变回 `open`；`restore` 取消忽略，状态改回 `open` |

返回：`{"name", "status": "ignored" | "open", "message": "已忽略" | "已恢复"}`。
错误：404 `没有这条建议`；400 `没有这个操作`。

“采纳”不在这个接口里做，也不加命令：后台“分类”页点“采纳”就是新增一个分类，用现有的 `PUT /v1/admin/settings {"categories": [{name, description}]}`。`settings_put` 里发现分类表出现了同名分类，就把对应的建议从队列里去掉；服务器只做这一件事，不动任何文档。建议里的说明为空时界面要求先填一句（`description` 必填）。
界面上的勾选项“把这 N 篇归到这个分类”由前端做：对 `items` 里 `status` 仍是 `review` 的每一篇调 `POST /v1/admin/items/<id>/approve {"category": "<新分类>"}`（最多 5 篇）。

```bash
curl -s $KB/v1/admin/categories/suggestions -H "Authorization: Bearer $KB_TOKEN" \
  -H 'Content-Type: application/json' -d '{"name": "ml", "action": "ignore"}'
```

```json
{"name": "ml", "status": "ignored", "message": "已忽略"}
```

#### kb tags — 命令行　【T8，已实现】

```
kb tags [list]                     列出标签和次数
kb tags check                      列出疑似重复的和只用过一次的
kb tags merge <旧> [<旧>…] --to <新>  把一个或多个旧标签合并到新标签（改现有文档，并记别名）
kb tags alias <别名> <标签>         只记一条别名，不改现有文档
kb tags remove <标签> [<标签>…]     从所有文档上去掉这些标签（T42）
```

| 子命令 | 参数 | 说明 |
|---|---|---|
| `list`（默认） | `--category <名>`、`-n <N>`（默认 50）、`--json` | 对应 `GET /v1/tags` |
| `check` | `--json` | 对应 `GET /v1/admin/tags/check` |
| `merge <旧>… --to <新>` | `--to <新>`（必填）、`--dry-run`（只算会改几篇）、`--no-alias`（不记别名） | 对应 `POST /v1/admin/tags/merge {from: [旧, …], to: 新, alias, dry_run}`。一次可以给多个旧标签。改了已入库的文档时打印“查找马上按新的标签。”，配了 Git 镜像的再加一句下次 `kb sync` 时带到别的机器（T43；以前提示运行 `kb sync`，T37 之后标签从头部现取，不用了） |
| `alias <别名> <标签>` | | 对应 `POST /v1/admin/tags/alias {alias, tag}`。写进状态库 `meta` 表的 `tag_aliases`（不改 `kb.toml`） |
| `remove <标签>…` | `--dry-run`（只算会改几篇） | 对应 `POST /v1/admin/tags/remove {tags: [标签, …], dry_run}`（T42）。没有这些标签时退出码 1。改了已入库的文档时的提示同 `merge` |

可用性和锁：

| 子命令 | 中心机 | 在线客户端 | 镜像客户端 | 锁 |
|---|---|---|---|---|
| `list` | 本地 | 转发 `GET /v1/tags` | ×（镜像里没有状态库，不从文档头部统计；提示加 `--hub`） | 无 |
| `check` | 本地 | × | × | 无 |
| `merge` | 本地 | × | × | 写入 |
| `alias` | 本地 | × | × | 写入 |
| `remove` | 本地 | × | × | 写入 |

实现时要改的地方：`WRITE_CMDS` 不能直接加 `"tags"`（`list` 和 `check` 不该拿锁），需要按子命令判断；`main()` 的客户端分支要加 `tags list` 的转发。`AGENTS.md` 的禁止事项里加上 `kb tags merge`、`kb tags alias`、`kb tags remove`（改完运行 `scripts/sync_templates.py`）。“不是重复”和删别名只有接口和网页，不加子命令。`kb status` 在有未处理的分类建议时多一行“有 N 条分类建议”（T9）。

### 5.2 /v1/add 的新字段（WP1、WP5）

全部是 `POST /v1/add` 请求体里的可选字段。还没实现它们的服务器会忽略它们（`App._base_options` 只取认识的字段），所以新扩展连老服务器不会报错，只是没有效果。

#### 存为网址时：`page` 和 `describe`　【T10，已实现】

用在形态 3（`bookmark: true`）。扩展在“存为网址”时带上页面的基本信息；有可用的模型时生成一句简介和 3 到 6 个标签，写进这条网址的记录。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `page` | 对象 | 否 | 页面信息 `{description, excerpt, icon}`，见下。页面标题不放这里，照旧用 `links[].title`。只在这次请求**恰好一个网址**时有意义（`url`，或 `links` / `urls` 只有一项）；多个网址时忽略 |
| `page.description` | 字符串 | 否 | 页面的 `<meta name="description">` 或 `og:description`。截到 500 字符 |
| `page.excerpt` | 字符串 | 否 | 正文开头的纯文本。截到 1500 字符（PLAN 定的长度） |
| `page.icon` | 字符串 | 否 | 网站图标的网址。必须是 `http://` 或 `https://`，截到 500 字符；不合法就丢掉，不报错。服务器只存这个网址（记在该行末尾的 HTML 注释里），不去下载；0.4 不在界面上显示（内容安全策略 `img-src 'self' data:` 不允许加载外站图片，也不打算为此放开） |
| `describe` | 布尔 | 否 | `true` 时请求生成简介和标签。默认 `false`。扩展默认带（设置页可关）；`kb link --describe` 才带；网页的 `/网址` 和书签导入不带、不生成。没有可用的模型、或模型调用失败时不算错误：照常保存，只是没有简介 |

行为约定：

- `describe` 用到 `page` 里的内容；没有 `page` 时服务器可以退回到自己取标题（现有的 `_page_info`），但不为此抓全文。
- 隐私路由和入库一致：`page.excerpt` 先过敏感信息检查；命中时不发给外部模型，简介留空，并在结果的 `reasons` 里说明。
- 生成的标签要走 5.1 的归一化（别名表、优先复用已有标签）。
- 简介写成该网址那一行的缩进续行，以“简介：”开头。一篇“网址”文档第一次写进模型生成的简介时，它头部的 `trust` 改成 `external`：简介来自外部网页，不能当作用户自己的话（`docs/00-PLAN.md` 7.1）。
- 现在的“存为网址”是同步、不调用模型的。加了 `describe` 之后要调用模型，做法：**链接本身仍然同步存好并立即返回**，简介和标签在后台任务里补写，这样扩展的“存为网址”不会变慢。返回里多一个任务号 `job`。

返回：在形态 3 现有返回的基础上，

| 新字段 | 位置 | 说明 |
|---|---|---|
| `job` | 顶层 | `describe: true` 且确实排了任务时出现；用 `GET /v1/jobs/<job>` 查 |

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"bookmark": true, "topic": "工具", "describe": true,
       "links": [{"url": "https://example.com/tool", "title": "Example Tool"}],
       "page": {"description": "一个命令行小工具", "excerpt": "正文前 1500 字……",
                "icon": "https://example.com/favicon.ico"}}'
```

```json
{"counts": {"archived": 1}, "results": [
  {"id": "a4f09b3c11", "status": "archived", "title": "网址：工具", "category": "_links",
   "added": 1, "duplicate": 0, "reasons": ["新增 1 条"]}],
 "added": 1, "duplicate": 0, "topics": 1, "job": "7c2e9d01ab34"}
```

后台任务的类型是 `linkinfo`（`quick.enrich_link(cfg, store, opts: dict) -> dict`）。`GET /v1/jobs/<job>` 完成后的 `results`：

```json
{"results": [{"id": "a4f09b3c11", "status": "done", "url": "https://example.com/tool",
  "summary": "一个命令行小工具，用来……", "tags": ["cli", "工具"], "reasons": []}], "total": 1}
```

没生成出简介（没有模型、调用失败、摘录含敏感信息）时 `summary` 是空串、`tags` 是空数组，`reasons` 里说明原因；`status` 仍是 `done`。

存储格式（“网址”文档里每行一条，怎么放简介、标签、图标）见 `docs/03-DATA-MODEL.md` 和 `docs/04-PIPELINE.md` 第 7 节。

#### 图片的来源：`origin_url`、`origin_title`　【T10，已实现】

两种形态都能带：形态 5（`filename` + `content_b64`，文件是图片 `.png .jpg .jpeg .webp .gif`），和形态 6 里 `url` 指向一张图片的情况（`{"url": "<图片地址>"}`，服务器下载后发现是图片）。扩展“存图片”时带上图片所在的页面。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `origin_url` | 字符串 | 否 | 图片所在页面的网址。必须是合法的 `http(s)` 网址，否则丢掉、不报错。截到 2000 字符 |
| `origin_title` | 字符串 | 否 | 那个页面的标题。截到 200 字符 |

行为约定：

- 写进文档头部的同名字段 `origin_url`、`origin_title`。
- **不要**写进 `source_url`：`source_url` 表示“这篇文档的内容来自这个网址”，去重、内容更新检查（`kb refresh --type web`）都按它工作；图片的来源页只是出处。
- `GET /v1/items/<id>` 的返回里加这两个字段；`POST /v1/find` 的结果里把 `origin_url`、`origin_title` 加进“有值才出现”的那组字段（界面显示“来自 <标题>”）。
- 内容不是图片时这两个字段被忽略。
- `async: true` 时要把它们存进任务的 `opts`，排到时再用。
- 图片处理失败或被拦下（没有识图模型、只许本地识图等）时还没有文档可写：把 `[origin_url, origin_title]` 记进状态库 `meta` 表的 JSON 键 `pending_origin`（以条目 ID 为键，最多 200 条）。重试时请求里没带就从这里取；成功或删除条目后清掉。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d "{\"filename\": \"arch.png\", \"content_b64\": \"$(base64 -w0 arch.png)\",
       \"origin_url\": \"https://example.com/post\", \"origin_title\": \"系统架构说明\", \"async\": true}"
```

```json
{"job": "e81f4a6093bc", "queued": 1}
```

#### 扩展提交 HTML 时：`code_normalized`　【T4，已实现】

用在形态 4（`url` + `html`）。WP1 要求在正文提取之前做代码块归一化，服务器端和扩展端各实现一遍同一套规则。扩展在页面 DOM 上做完之后，用这个字段告诉服务器。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `code_normalized` | 布尔 | 否 | `true` 表示 `html` 里的代码块已经由扩展归一化成 `<pre data-kb-code="1" data-lang="<语言>"><code>…</code></pre>`。默认 `false`；只认布尔 `true`，没有 `html` 时不起作用 |

约定的标记格式：

- 每个代码块是一个 `<pre>`，带属性 `data-kb-code="1"`（服务器只看有没有这个属性，不看值）和 `data-lang`（语言名，小写；认不出语言时不写这个属性）。细节以 `docs/04-PIPELINE.md` 3.11 为准。
- `<pre>` 里是一个 `<code>`，`<code>` 的内容是纯文本（已转义的 HTML 文本节点）；服务器取整个 `<pre>` 的文本内容：行号、复制按钮、语言角标已去掉；换行是真实的 `\n`，不是 `<br>` 或逐行的标签；缩进已还原。
- 没有带 `data-kb-code` 的 `<pre>`（扩展没认出来的代码容器）不受这个约定保护。

服务器的行为：

- `code_normalized: true`：对带 `data-kb-code` 的 `<pre>` **跳过**服务器端的归一化，直接冻结成占位符 → 正文提取 → 换回围栏代码块，语言取 `data-lang`，没写时按服务器的高精度规则判断。其余的代码容器仍按服务器端规则处理。
- `code_normalized` 不是 `true`：`html` 里即使有 `data-kb-code` 属性也不算数，按普通 `pre` 重新归一化，全部按服务器端规则处理。
- 之后的冻结校验（WP2：清洗前后逐块核对哈希）不受这个字段影响，照常做。
- 这个字段不影响返回格式。
- `async: true` 时要存进任务的 `opts`。

```bash
curl -s $KB/v1/add -H "Authorization: Bearer $KB_TOKEN" -H 'Content-Type: application/json' \
  -d '{"url": "https://example.com/post", "code_normalized": true, "async": true,
       "html": "<html><body><h1>标题</h1><pre data-kb-code=\"1\" data-lang=\"bash\">pip install .\nkb init .</pre></body></html>"}'
```

```json
{"job": "0b9d3e7f5a21", "queued": 1}
```

### 5.3 条目版本（WP2）

背景：人工改正文时（`POST /v1/items/<id>/edit` 带 `body`），旧版存到 `versions/<id>/<UTC 时间 YYYYMMDD-HHMMSS>.md`，留最近 10 版。

和现有字段的关系：`GET /v1/items/<id>` 里已经有一个 `versions` 字段，它来自文档头部的 `previous_versions`，记录的是**重新抓取时留下的旧原件**，不是这里说的“正文旧版”。两者含义不同、名字相撞。0.4 的决定（`docs/00-PLAN.md` 第 7 节）：条目详情里现有的 `versions` 字段改名为 `previous_sources`（内容不变，仍是旧原件记录）；正文旧版只通过下面的 `/v1/items/<id>/versions` 接口暴露，不往条目详情里加字段。网页前端读这个字段的地方要同步改名。

`<ts>` 的格式：版本文件名里的时间，UTC 的 `YYYYMMDD-HHMMSS`。路由里用 `[0-9]{8}-[0-9]{6}(-[0-9]+)?` 匹配（同一秒内第二次写入时文件名带 `-2`、`-3`，见 `docs/04-PIPELINE.md` 4.3）。

权限：和 `GET /v1/items/<id>` 一致——write；私密条目还要 `allow_private`；已删除的条目 404。`<id>` 的写法也和它一致。

#### GET /v1/items/<id>/versions — 旧版列表　【T6，已实现】

无参数。返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | 文档 ID |
| `versions` | 数组 | 新的在前，最多 10 项 |

`versions` 每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `ts` | 字符串 | 版本标识，用在下一个接口的路径里 |
| `saved_at` | 时间戳 | 这一版被替换下来的时间：文件名里的 UTC 时间换算成的纪元秒 |
| `chars` | 整数 | 正文字符数 |
| `code_blocks` | 整数 | 代码块个数（WP2 在头部记的那个字段；旧版没有时省略） |

没有旧版时返回 `{"id": "...", "versions": []}`，不是 404。

错误：404 `没有这篇文档`；403 `这是私密文档，当前令牌没有私密权限`。

```bash
curl -s $KB/v1/items/1e4b7c9d02/versions -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "1e4b7c9d02", "versions": [
  {"ts": "20261206-142233", "saved_at": 1796509353.0, "chars": 4180, "code_blocks": 3},
  {"ts": "20261201-090500", "saved_at": 1796058300.0, "chars": 3920, "code_blocks": 3}]}
```

#### GET /v1/items/<id>/versions/<ts> — 读一个旧版　【T6，已实现】

无参数。返回：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | 字符串 | |
| `ts` | 字符串 | |
| `saved_at` | 时间戳 | |
| `title` | 字符串 | 那一版的标题 |
| `body` | 字符串 | 那一版的正文（不含头部元数据），格式同 `GET /v1/items/<id>` 的 `body`。不做 400000 字符的截断：旧版就是用来整篇找回的 |

错误：404 `没有这篇文档`、`没有这个版本`；403 私密。

```bash
curl -s $KB/v1/items/1e4b7c9d02/versions/20261201-090500 -H "Authorization: Bearer $KB_TOKEN"
```

```json
{"id": "1e4b7c9d02", "ts": "20261201-090500", "saved_at": 1796058300.0, "title": "用 venv 管理环境",
 "body": "# 用 venv 管理环境\n..."}
```

恢复旧版不需要新接口：取回旧版的 `body`，再 `POST /v1/items/<id>/edit {"body": ...}`。这次保存又会把当前版存成一个旧版，所以恢复本身也可以撤销。

实现时要改的地方：

- `server.py` 里给新路径单独写一条分支（现有的条目路由是 `GET`/`DELETE /v1/items/<id>` 和 `POST /v1/items/<id>/edit` 两条正则，不会吞掉 `/versions`）。
- `manage.edit_item` 在写回之前把旧正文存到 `versions/<id>/`，并清理到只剩 10 版；写回时调用 `pipeline.refresh_code_meta`，让头部的 `code_blocks`、`code_sha256` 和新正文一致；头部记 `edited_at`。
- 重新抓取一篇带 `edited_at` 的文档：先把改过的正文存进 `versions/`，去掉 `edited_at`，`trust` 按来源重定（`docs/04-PIPELINE.md` 4.3）。
- `manage.remove_item`：普通删除就一并删掉 `versions/<id>/`（旧版里可能留着用户特意删掉的内容）；原件仍然只有 `purge` 才删（见 `docs/04-PIPELINE.md` 4.3）。0.4 不加查看旧版的命令，只有这两个接口和网页。
- 旧版文件不进 Git 镜像、不进索引；`kb backup` 要包含 `versions/`。

### 5.4 0.4 对现有接口的其他影响

| 任务 | 接口 | 变化 |
|---|---|---|
| 已实现（T1 及审核修正） | 文档头部 | 有代码块的文档带 `code_blocks`（个数）和 `code_sha256`，按最终落盘的正文算；确认入库移除可疑段落后重算 |
| T3 | `GET /v1/items/<id>`、`GET /v1/admin/items/<id>` | 把 `code_blocks`、`code_sha256` 原样返回 |
| T3 | `/v1/add` 结果的 `reasons` | 清洗后代码块校验没过、退回未清洗的正文时，多一条 `代码块校验未通过，已退回未清洗版本`。不加标记字段 |
| T6 | `GET /v1/items/<id>` | 现有的 `versions` 字段（旧原件）改名为 `previous_sources`，见 5.3 |
| T7 | `POST /v1/items/<id>/edit`、`/v1/admin/items/<id>/edit` 的 `tags` | 手动改过标签的文档打标记，重新处理时不覆盖。标记是文档头部的 `tags_by: user` 和 `tags_at: <日期>`；合并标签不算手动改 |
| T7 | `/v1/add` 的 `tags`、`GET /v1/tags` | 入库前归一化：请求里的标签写法和返回的可能不同 |
| T8 | `GET /v1/admin/overview` | 加 `tags_check: {duplicates, singletons, at}`（每月体检的结果，没跑过是 null） |
| T9 | `GET /v1/admin/overview` | 加 `category_suggestions`：未处理的分类建议条数 |
| T10 | `/v1/add` | 扩展新增“存为网址”“存图片”，用 5.2 的字段 |
| T10 | `POST /v1/find` 的结果 | “有值才出现”的那组字段加 `origin_url`、`origin_title` |
| T11 | 无 | “调出输入框”直接加载 `<中心机>/?mini=1`，不需要新接口 |
| T13 | `GET /v1/me` | 加 `counts: {items, later}`：这个令牌看得到的已入库文档数、待看里未读的条数。主页用它决定空库引导和快捷入口上的数字 |
| T13 | `POST /v1/find` 的结果 | “N 处未核实”用现有的 `unverified_count`，0 或 null 时不显示；“有值才出现”的那组字段加 `code_blocks`（结果里显示“N 段代码”用） |
| T13 | 后台“标签”页 | 用 5.1 的接口。“看文档”跳到“全部内容”并把标签名填进筛选框（现有的 `q`），不加接口 |
| T13 | `GET /v1/admin/items` 的 `q` | 除了标题、来源、ID 前缀，现在还匹配：**整个等于**某个标签名（按 `norm_key`，列出用了它的文档）或某个分类名。标签页的“看文档”和分类页的“N 篇”靠它 |
| T13 | `/v1/add` 存为网址 | `links[i].tags`、顶层 `tags`：用户给的标签（5.2 形态 3，04 的 7.3） |

0.4 明确不做的（见 `docs/00-PLAN.md` 第 5 节），所以也不会有对应的接口：输入框里“提问”、阅读器高亮和批注、两级分类、块级 ID、多用户和分享、保险箱附件。

### 5.5 补齐的四件事（WP7，T6a–T6d，属于 0.4.0）

处理逻辑见 `docs/04-PIPELINE.md` 第 9 节，口径见 `docs/00-PLAN.md` 7.2。

#### GET /v1/items/<id>/assets/<文件名> — 存在本地的正文图片〔T6a〕

权限：read；私密文档要求 `allow_private`（否则 403）。实现：`server.py` 里单独一条分支，文件由 `assets.path_for(cfg, item, name)` 找。

- `<文件名>` 必须匹配 `[0-9a-f]{12}\.(png|jpg|gif|webp)`，并且在这篇文档的对照表（`sources/<sha16>.assets/index.json`）里；不匹配、不在表里、文件不在了都是 404。
- 响应体是图片的字节。响应头：`Content-Type` 用对照表里记的类型，`X-Content-Type-Options: nosniff`，`Cache-Control: private, max-age=86400`。
- 另带 `Content-Security-Policy: default-src 'none'; sandbox`。待确认、被拦下的文档只有写权限以上能取。
- 不支持范围请求，不支持改、删（删跟着 `kb remove --purge`）。
- 状态：已实现（T6a）。`GET /v1/docs/<引用>` 在这段正文里有存下来的图片时，也多返回 `id` 和 `assets`（键是正文里写的图片地址）。

```bash
curl -s "$KB/v1/items/3fa9c1d2e4/assets/3fa9c1d2e4b5.png" -H "Authorization: Bearer $KB_TOKEN" -o a.png
```

#### 对现有接口和命令的影响

| 任务 | 接口或命令 | 变化 |
|---|---|---|
| T6a | `GET /v1/items/<id>`、`GET /v1/admin/items/<id>` | 加 `assets: {"<远程地址>": "<文件名>", …}`，只列存下来的；没有就是 `{}`。网页渲染正文时据此把图片换成上面那个接口的地址 |
| T6a | `/v1/add` 结果的 `reasons` | 有图片没存下来时多一条 `N 张图片没存下来（防盗链、超时或太大）`。不影响入库状态 |
| T6a | 文档头部 | `assets`：存到本地的图片张数，0 时不写 |
| T6c | `GET /v1/admin/stats` | 加 `llm: {"limit": N, "today": {"external": {"calls", "in", "out"}, "local": {…}}, "days": [{"day": "2026-12-07", "external": {…}, "local": {…}}, …]}`。`limit` 是 `[llm] daily_external_calls`（0 表示不限）；`days` 按请求的 `days` 截取，新的在前；某天某一边没有调用时那一边是 `{"calls": 0, "in": 0, "out": 0}` |
| T6c | `/v1/add` 的结果、任务结果 | 到了每日上限时这一条的 `status` 是 `failed`，`reasons` 里是 `今天的外部模型调用次数用完了（N 次），明天会自动重试` |
| T6c | `kb status` | 加一行 `今天调用模型：外部 31 次，本地 4 次（上限 200）`；没设上限时不写括号里的部分。`--json` 里是和上面一样的 `llm`（不含 `days`） |
| T6c | `kb sync` | 开始前查一次上限；到了就不生成新的流程卡（已有缓存的照常），输出里说明 |
| T6c（实现时加的） | `GET /v1/status` | 多返回 `llm: {limit, today}`（没有 `days`），客户端机器上的 `kb status` 靠它显示那一行。`kb status` 没有 `--json` 参数，上面那行里提到的 `--json` 没有做 |
| T6d | `GET /v1/admin/overview` 的 `last_backup` | 加 `verified`（布尔）和 `problems`（问题条数）；用了 `--no-verify` 的那次两个字段都没有 |
| T6d | `POST /v1/admin/actions/backup` | 照常排队，备份后验证；任务结果的 `message` 末尾带 `已验证：N 个文件，M 篇文档` 或 `验证没过：K 个问题`；验证没过时任务状态是 `failed`（已实现） |
| T6d | `kb backup` | 见 3.6 的 `--no-verify`、`--verify <文件>` |

#### kb reprocess — 用留存的原件重新转换〔T6b〕

```
kb reprocess [ID…] [--all] [--category 分类] [--since 日期] [--mode code|full] [--limit N] [--dry-run]
```

| 参数 | 默认 | 说明 |
|---|---|---|
| `ID…` | | 要处理的条目。和 `--all` 至少给一个，都不给时报错并提示用法 |
| `--all` | | 全部符合条件的文档；可以再用下面两个缩小 |
| `--category <分类>` | | 只处理这个分类 |
| `--since <YYYY-MM-DD>` | | 只处理这天之后入库的 |
| `--mode code` | 默认 | 不调用模型。只把代码块换成归一化后的：新旧代码块个数相同、且每一对去掉全部空白后相等才换；顺手补抽取文件、图片和头部缺的字段 |
| `--mode full` | | 调用模型：用原件按现在的流水线重新入库一遍（重新清洗、重新写流程卡），分类不重新判断。受每日上限约束 |
| `--limit <N>` | 不限 | 最多处理多少篇 |
| `--dry-run` | | 走完全部判断，不写任何文件，不下载图片 |

对象：状态 `archived`、类型 `web` 或 `html`、头部有 `source_file` 且文件还在。不满足的列为“跳过”并写明原因。人改过正文（带 `edited_at`）的跳过，除非点名给了 ID。正文要变时，旧正文先存进 `versions/`。

输出逐篇一行，最后汇总，并提示运行 `kb sync`：

```
3fa9c1d2e4  已更新（3 个代码块）       虚拟环境用法
7b20c4e1aa  只补了头部                 vLLM 部署记录
91d0e3f5c2  要用 --mode full：第 2 个代码块对不上   CSDN 上的一篇
c41e8a77b0  跳过：没有原件             手写的笔记
已更新 1，只补了头部 1，没有变化 0，要用 --mode full 1，跳过 1
```

只在中心机可用（在线客户端和镜像客户端上提示到中心机上跑）；拿写入锁；没有对应的 HTTP 接口。实现：`manage.reprocess(cfg, store, ids, *, mode="code", dry_run=False)`。要加进 `AGENTS.md` 的禁止事项和 3.9 的总表（`reprocess` | 老文档回填 | 本地 | × | × | 写入）。

状态：已实现（T6b）。和上面写的有几处不同：

- `ID…` 和 `--all` 只能选一样（都给也报错）。`--limit` 数的是处理了的篇数，跳过的不算。
- 输出里多一种结果 `失败：<原因>`（原件转换不了、`--mode full` 重新入库失败）；有失败时退出码是 1。`--mode full` 的结果写成 `已更新（重新入库了）`，进了待确认的会接着写出原因。
- 原件不是 `.html` 的网页文档（抓取时走的备用接口，留下的是转换后的文本）列为跳过。
- `--dry-run` 结束时多一行说明“这是试运行”；没有符合条件的文档时只输出“没有符合条件的文档。”。
- 函数签名多了几个参数：`manage.reprocess(cfg, store, ids=(), *, mode, dry_run, category, since, limit, log)`，返回 `{items, counts, touched}`。

---

## 6. 附录

### 6.1 条目状态

状态库 `items.status` 里会出现的：

| 值 | 中文 | 说明 |
|---|---|---|
| `archived` | 已入库 | 在 `raw_mds/<分类>/` 里，同步后可查 |
| `review` | 待确认 | 质量、分类把握、过短、近似重复、疑似注入等原因，等人确认 |
| `blocked_sensitive` | 已拦下 | 含敏感信息，没有发给外部模型，等人决定（`release`） |
| `blocked_private` | 私密未处理 | 私密内容但没有可用的本地模型 |
| `failed` | 失败 | 抓取或处理出错，`error` 里有原因 |
| `gone` | 已失效 | 网址或仓库已不存在 |
| `rejected` | 已丢弃 | 人工丢弃 |
| `removed` | 已删除 | 人工删除，留一条记录防止清单导入时再抓回来 |

只出现在处理结果里（`/v1/add` 的 `results[].status`、任务的 `results`）、不写进状态库的：

| 值 | 中文 | 说明 |
|---|---|---|
| `unchanged` | 未变化 | 同一来源、内容没变 |
| `duplicate` | 重复 | 内容和另一篇相同，`of` 是那一篇的 ID |
| `would_process` | 将处理 | 只在试运行时：命令行 `--dry-run`，或 `/v1/add` 带 `dry_run: true` |

“待处理”（`pending`）指 `review`、`failed`、`blocked_private`、`blocked_sensitive` 四种。

### 6.2 类型

有两套名字，别混：

- **状态库里的 `kind`**（`/v1/recent`、`/v1/items`、`/v1/admin/items` 返回的 `kind`）：`web`、`html`、`pdf`、`docx`、`txt`、`md`、`image`、`repo`、`memo`、`link`；还没处理到能判断类型就失败或停在“私密未处理”的条目是 `?`。清单索引页（类型 `collection`）是直接写文件的，不在状态库里。
- **文档头部的 `source_type`**（`/v1/find` 的 `type` 参数和结果里的 `source_type`）：同上，另有 `collection`。

`/v1/recent` 和 `/v1/admin/items` 的 `type` 参数额外认四个网页上的名字：`web`→`web`+`html`，`note`→`md`+`txt`，`md`→`md`+`txt`，`link`→`link`+`collection`。`/v1/find` 的 `type` 不做这个映射。

内置分类：`_memo`（备忘）、`_links`（网址）、`_collections`（清单索引页）。它们不在 `kb.toml` 的分类表里，不能作为 `/v1/add` 的 `category`，也不能作为改分类的目标。

### 6.3 代码里已知的不一致和缺口

写这份文档时逐行读代码发现的。接入方据此避坑；修不修由 `docs/10-WORKPACKAGES.md` 决定。

> **现状（0.4.0）**：标了【已修】的条目在 T0 或之后的审核里修掉了，留着是为了说明和 0.3.0 的差别；没标的仍然成立。
> 另外修了一处没列在下面的：`/v1/items/<id>/edit` 以前对 `GET` 和 `DELETE` 也生效（`DELETE …/edit` 会删掉文档），现在 `/edit` 只认 `POST`。
> 和 0.3.0 相比接口上的变化（正文各节已经按现状写）：
>
> - `POST /v1/find`：`private` 可以传 `"both"`，普通和私密的各查一次再合并，私密的结果带 `private: true`（要有私密权限）。
> - `POST /v1/add`：新增 `dry_run`、`no_llm`、`trust`（`own` | `external`）；备忘和网址带 `dry_run` / `no_llm` 回 400。上传的文件落盘名带内容哈希前 8 位。任务号撞到别的令牌的任务时换一个新的。
> - `GET /v1/jobs/<任务号>`：只有提交它的令牌和管理令牌取得到，别人得到 404。
> - `POST /v1/items/<id>/release`：只有提交者的令牌和管理令牌可以，别人得到 403。
> - `GET /v1/status`：私密的待处理条目只给有私密权限的令牌、提交者本人看（被拦下的还给管理令牌看）。
> - `POST /v1/items/<id>/edit`：先校验全部字段再写；任何一项不合法都回 400 且什么都不改。
> - `GET /v1/docs/<引用>?all=1`：不再截断到 2000 行；原链接失效的文档带 `link_dead: true`。状态是 `gone` 但文档还在的条目可以按 ID 读。
> - `/v1/admin/`：没有私密权限的管理令牌，列表里看不到私密文档，对它们的查看、编辑、改分类、删除、重试回 403（被拦下和搁置的条目除外）；不能签发带私密权限的令牌；不能取消分类的“仅本地”。
> - 新增 `GET /v1/admin/inbox`（返回 `{drafts: [{name, title, size, updated_at, preview}]}`）和 `POST /v1/admin/inbox {name, action: "add"|"delete", category?}`。
> - `POST /v1/admin/items/<id>/reject` 对被拦下的条目可用。
> - `/share`：请求体上限 12 MB，按来源地址每分钟 20 次。
> - 数字参数写错回 400；请求体没被读取的响应带 `Connection: close`。

1. 【已修】**数字参数不校验，写错得到 500。** `App.find`（`n`、`days`）、`App.read`（`from`、`count`）、`App.recent`（`n`、`days`）、`webadmin.route` 的 `items`（`limit`、`offset`）、`Handler._body` / `_share` / `_mcp`（`Content-Length`）都直接 `int()` / `float()`，`ValueError` 落到兜底分支，返回 500 `服务器内部错误` 而不是 400。
2. 【已修】**限速默认值两处不一样。** `config.DEFAULTS["serve"]["rate_per_minute"]` 是 240，`App._who` 里的后备值写的是 120。实际生效的是 240（后备值用不到）。`App.scfg.get("max_upload_mb", 30)` 等其余后备值和默认值一致。
3. 【已修】**`server.py` 文件头的接口清单过时。** 说“除 /v1/health 外都要带 Authorization”，实际 `/share`、静态文件、`/v1/session` 都不用；没列 `/v1/me`、`/v1/recent`、`/v1/items/*`、`/v1/vault/*`、`/v1/reminders/*`、`/v1/import/preview`、`/mcp`；`/v1/find` 少了 `days`、`sort`；`/v1/add` 少了 `memo`、`bookmark`、`links`、`selection`、`later`、`topic`、`async`、`job`、`title`。
4. 【已修】**`webadmin.py` 文件头的接口清单过时。** `actions` 少了 `remind-test`；`items` 的查询参数少了 `type`、`sort`、`dir`、`category`；`items/bulk` 少了 `purge`；“status=pending 表示待处理的三种状态”实际是四种（`Store.items_page`）。
5. 【已修】**“读全文”最多 2000 行。** `search.read` 里 `whole=True` 先把 `count` 设成总行数，随后又被 `min(count, 2000)` 截断。`GET /v1/docs/<引用>?all=1` 和 `kb read --all` 对超过 2000 行的文档只返回前 2000 行，没有任何提示（可以从 `end < total` 看出来）。
6. **`/v1/find` 的 `days`、`sort` 只作用于前 25 条。** `search.find` 先按相关度取 25 条，再筛日期、再排序。符合条件但相关度排在 25 名之后的文档不会出现。
7. **`reasons` 的类型不统一。** `/v1/add` 和 `release` 的结果里是字符串数组；状态库里存的是用 `；` 连起来的一个字符串，所以 `/v1/status`、`/v1/items/<id>`、`/v1/admin/items` 返回的是字符串。
8. **ID 前缀的支持不统一。** `/v1/items/<id>` 的路由接受 4 到 10 位，但 `App.item` 用 `Store.get` 精确匹配，短前缀得到 404；同一组里的 `/v1/items/<id>/release` 用 `manage._one`，支持前缀。`/v1/admin/items/<id>` 的 `GET` 和 `retry` 要完整 ID，其余动作支持前缀。
9. 【已修】**`POST /v1/items/<id>/edit` 可能只做了一半。** `App.item` 里 `later` 的修改在拿写入锁之前就写进了状态库，也在其余字段的校验之前；后面的 `edit_item` 或 `move_item` 报错时（例如 `category` 不存在），`later` 和已经写好的标题、正文不会回滚，但调用方收到的是 4xx。
10. 【已修】**`/v1/add` 的 `private` + `memo` 的报错文案过时。** `App.add` 里写的是“不想明文保存的内容请等保险箱功能”，保险箱在 0.3.0 已经有了。
11. **`/v1/add` 的 `async` 对备忘和存为网址无效，且不提示。** `App.add` 先走 `_add_direct`，这两种形态直接同步返回 `counts` / `results`，调用方如果按 `job` 去取会拿不到。
12. 【已修】**`/v1/admin/` 下的操作不检查 `allow_private`。** 只有 `item_detail` 的正文预览检查。没有私密权限的 admin 令牌可以：在 `GET /v1/admin/items` 里看到私密条目的标题和来源；对私密条目 `release`、`edit`、`DELETE`；用 `move` + `make_public: true` 把私密文档改成可外发（`webadmin.route`、`manage.move_item`）；用 `PUT /v1/admin/settings` 覆盖 `kb.toml` 里某个分类的 `local_only`（`webadmin.settings_put` 允许覆盖 `from_file` 的分类）。`GET /v1/status`（`App.status`）对 write 令牌同样不过滤私密条目。
13. 【已修】**任务号可以由客户端指定，且任务不分归属。** `App.add` 接受请求里的 `job`（12 位十六进制），不检查它是否已经属于别的令牌；`App.job` 允许任何 write 令牌读任何任务（里面有来源网址、标题、文件路径）。
14. 【已修】**同名文件的异步上传会互相覆盖。** `App._save_upload` 存到 `.kb/uploads/<令牌名>/<文件名>`。同一个令牌连续两次 `async` 上传同名但内容不同的文件，第二次会在第一个任务被处理之前覆盖它，结果两个任务处理的都是第二份。（页面内容的临时文件名带内容哈希，没有这个问题。）
15. 【已修】**客户端的 `kb add` 丢选项。** `__main__.remote_add` 只转发 `--category`、`--tags`、`--private`、`--force`。`--dry-run` 被忽略意味着在客户端上 `kb add --dry-run <网址>` 会**真的入库**；`--no-llm`、`--trust`、`--workers` 同样无效且没有提示。
16. **`kb recent` 在中心机和客户端上行为不同。** `__main__.cmd_recent` 本地分支：`--type` 按 `kind` 原样比较、不过滤私密、默认 20 条、`--done` 要完整 ID 且不拿写入锁；转发时走 `App.recent`：`type` 有映射（`web` 含 `html` 等）、按令牌过滤私密和状态。同一条命令在两种机器上列出的东西可能不一样。
17. 【已修】**单条 `reject` 和批量 `reject` 对被拦下的条目处理不同。** `webadmin.bulk` 遇到 `blocked_sensitive` 会改走 `release_item(..., "reject")`；单条的 `POST /v1/admin/items/<id>/reject` 直接调 `approve_item`，得到 409。
18. **`actions/retry` 只返回最后一个任务号。** `webadmin.action` 给每个条目各排一个任务，但返回的 `job` 只是最后一个，前面的无法用返回值追踪（只能看 `/v1/admin/queue`）。`retry_item` 也不带上原来的分类、标签、备注，不检查条目当前的状态。
19. **`actions/refresh` 传不了选项。** `App._run_task` 会读 `opts` 里的 `full`、`older_than`、`limit`，但 `webadmin.action` 只可能放进 `{"type": "web"}`。
20. 【已修】**提醒的路由有两个怪行为。** `App.reminders`：`DELETE /v1/reminders`（不带 ID）会走到“新建”分支，返回 400 `提醒是空的`，而不是 404 / 405；`GET /v1/reminders/<id>` 忽略 ID，返回整个列表。
21. 【已修】**提醒的 `recur` 校验不完整。** `remind.create` 只检查冒号前的部分，`monthly:abc`、`monthly:99` 都能存进去；`due` 不检查范围。`remind.tick` 的注释写“每分钟调用一次”，实际 `App._remind_loop` 是 30 秒一次。
22. **`[vault] web_unlock` 服务器端不强制。** `vault.status` 只是把它返回给客户端；`GET /v1/vault?keys=1` 不管这个设置，对任何 write 令牌都返回 `record`（被包着的密钥）。是否允许网页解锁完全靠前端自觉。
23. 【已修】**令牌名的校验只在接口里有。** `webadmin.token_add` 限制了字符集和长度，`__main__.cmd_token`（`kb token add`）不检查。命令行建的带 `/` 或空格的令牌名，无法用 `DELETE /v1/admin/tokens/<name>` 吊销。
24. 【已修】**`PUT /v1/admin/settings` 的 `categories` 项不是对象时得到 500。** `webadmin.settings_put` 直接对每一项调 `.get`。
25. 【已修】**标签数量上限三处不同。** `App._base_options` 留 12 个；`quick.save_memo` 只存前 10 个；`manage.edit_item` 留 10 个。0.4 各入口统一成 10 个（`docs/00-PLAN.md` 第 7 节）。
26. 【已修】**请求体可能没读完就回了响应。** `Handler` 用的是 HTTP/1.1 长连接，但在鉴权失败、413、404 等提前返回的路径上没有把请求体读掉；带请求体的 `DELETE` 也不读。同一条连接上的下一个请求可能被当成垃圾数据。客户端遇到 4xx 后最好关闭连接重连。（按代码推断，未做实测。）
27. 【已修】**`/share` 不鉴权却会把整个请求体读进内存。** `Handler._share` 的上限是 `(max_upload_mb + 2)` MiB，默认 32 MiB；不限速。暴露在公网时是一个不需要令牌的内存压力点。
28. **`docs/DESIGN-0.3.md` 里的接口和实现不符**（那是历史设计记录，以本文为准）：它写的 `GET/PUT /v1/vault/keys` 实际是 `GET /v1/vault?keys=1` + `POST /v1/vault/init` + `POST /v1/vault/rekey`，修改用 `POST` 而不是 `PUT`；`POST /v1/import` 实际只有 `POST /v1/import/preview`，提交走 `/v1/add`；`PATCH /v1/items/<id>` 实际是 `POST /v1/items/<id>/edit`；`/v1/add` 的 `kind`、`due` 字段没有实现（用 `memo`、`bookmark` 字段区分形态，提醒走 `/v1/reminders`）。
29. **MCP 工具比 HTTP 接口少几个参数，且有一处静默忽略。** `mcp._tools` 的 `kb_find` 没有 `trust`、`days`、`sort`；`kb_read` 没有“读全文”，并且 `mcp._call` 在没给 `start` 时丢掉 `count`（只给 `count` 不会报错，也不会生效）。
30. **小问题。** `__main__._quick_done` 的类型标注用了没有导入的 `Any`（因为 `from __future__ import annotations` 不会出错）；`__main__._watch_one` 里留着两层 `if True:`；`kb memo` 从标准输入读内容时已经拿着写入锁，等输入期间会挡住其他写入。

---

## 7. 0.6 新增的接口和命令【T16–T23，都已实现】

> 处理逻辑以 `docs/04-PIPELINE.md` 第 10 节为准；本章只定路径、参数、返回和错误。设计原则同第 5 章开头（权限沿用三级加 `allow_private`、改动文档的操作拿写入锁）。
> 第 2 章的总表已经补到第 78 号。下表最后一行是一个请求头，不是路径，所以总表里没有它，也不编号（0.6.0 时这一行记作第 79 号；总表现在的第 79 号是 T42 加的 `POST /v1/admin/tags/remove`）。

| # | 方法 | 路径 | 权限 | 小节 | 任务 |
|---|---|---|---|---|---|
| 71 | GET | `/v1/repos` | read | 7.1 | T18 |
| 72 | GET | `/v1/links` | read | 7.2 | T18 |
| 73 | GET | `/v1/items/<id>/related` | read | 7.3 | T19 |
| 74 | POST | `/v1/items/<id>/restore` | write | 7.4 | T20 |
| 75 | GET | `/v1/admin/trash` | admin | 7.4 | T20 |
| 76 | DELETE | `/v1/admin/trash/<id>` | admin | 7.4 | T20 |
| 77 | DELETE | `/v1/admin/trash` | admin | 7.4 | T20 |
| 78 | GET | `/v1/review` | read | 7.5 | T21 |
| — | — | 请求头 `Idempotency-Key`（不是新路径，记在这里） | — | 7.6 | T22 |

### 7.1 GET /v1/repos — 开源项目排行　【T18，已实现】

实现：`kb/server.py` 路由里直接调 `browse.repos(cfg, store, …)`（04 的 10.5），没有单独的 `App.repos`。权限：read。`n`、`offset` 不是整数 → 400。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `q` | 字符串 | | 按空白拆词，每个词都要出现在标题、仓库名、标签、备注、仓库简介里 |
| `category` | 字符串 | | 只要这个分类；不存在的分类 → 400 `没有分类 '…'` |
| `language` | 字符串 | | 主要语言，不分大小写，整词相等 |
| `sort` | 字符串 | `stars` | `stars`、`pushed`、`added`；别的值 → 400 |
| `n` | 整数 | 50 | 夹到 1–100 |
| `offset` | 整数 | 0 | |
| `private` | `1` | | 带上且令牌有 `allow_private` 时包含私密的；没有权限 → 403 |

```json
{"total": 163, "refreshed_at": "2026-12-06",
 "items": [{"id": "9c1f0a2b7d", "title": "ollama/ollama", "repo": "ollama/ollama", "stars": 158000, "language": "Go",
            "pushed_at": "2026-12-05", "archived": false, "stale": false, "category": "ai", "tags": ["本地模型"],
            "note": "本地模型都靠它起", "captured_at": "2026-03-02"}]}
```

没有任何仓库时 `{"total": 0, "items": [], "refreshed_at": ""}`。

### 7.2 GET /v1/links — 网址逐条查找　【T18，已实现】

实现：路由里直接调 `browse.links(cfg, store, …)`。权限：read。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `q` | 字符串 | | 字面匹配（标题、网址、说明、简介、标签、主题），多个词是“且” |
| `domain` | 字符串 | | 只要这个网站的（含子域名） |
| `n` | 整数 | 50 | 夹到 1–200 |
| `offset` | 整数 | 0 | |
| `private` | `1` | | 同 7.1 |

```json
{"total": 12,
 "domains": [{"host": "github.com", "count": 4}, {"host": "sspai.com", "count": 3}, {"host": "", "count": 3}],
 "items": [{"url": "https://conventionalcomments.org/", "host": "conventionalcomments.org", "title": "Conventional Comments",
            "note": "给评审意见加统一前缀的约定", "tags": ["评审", "约定"], "date": "2026-11-30",
            "from": {"kind": "bookmark", "id": "5b0e7d11aa", "title": "网址：代码评审"}, "also": []},
           {"url": "https://github.com/google/eng-practices", "host": "github.com", "title": "google/eng-practices",
            "note": "", "tags": ["评审"], "date": "2026-10-12",
            "from": {"kind": "item", "id": "77aa01c2de", "title": "google/eng-practices", "type": "repo"}, "also": []}]}
```

`q` 和 `domain` 都不带时按日期列出全部。`domains` 里 `host` 为空的那一项是“其他”。

网页的 `/网址`：查找模式下**有词**时从 `/v1/find type=link` 改成调这个接口；没词时仍是现有的“按时间列出网址文档”。

### 7.3 GET /v1/items/&lt;id&gt;/related — 库里相关的　【T19，已实现】

实现：`App.related` → `related.related`（04 的 10.6）。每条结果比下面的例子多一个 `private: bool`（这篇是不是私密文档；网页打开它时要据此带 `private=1`）。`<id>` 可以只写前 4–10 位，对应不止一篇 → 400；`n` 不是整数 → 400。权限：read（注意：`GET /v1/items/<id>` 本身是 write，这个子路径单独放宽到 read，因为阅读区对只读令牌也显示）。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `n` | 整数 | 5 | 夹到 1–10 |

- 目标不存在或不是 `archived` → 404 `没有这篇文档`。只读令牌看不到非 `archived` 的条目，一律 404。
- 目标是私密的而令牌没有 `allow_private` → 403（文字同 1.4）。
- 候选按令牌的私密权限过滤（有权限就包含私密的，不需要另带参数）。

```json
{"items": [{"id": "3d2e9f0a11", "title": "RAG 检索评测：我们踩过的五个坑", "kind": "md", "category": "ai",
            "score": 0.71, "reasons": ["同标签：RAG、评测"], "captured_at": "2026-05-14"},
           {"id": "c07d5e2291", "title": "explodinggradients/ragas", "kind": "repo", "category": "ai",
            "score": 0.7, "reasons": ["这篇里提到了它"], "captured_at": "2026-03-02"}]}
```

没有相关的：`{"items": []}`。

### 7.4 回收站　【T20，已实现】

处理逻辑见 04 的 10.7。和下面写的不同的几处：

- `POST /v1/items/<id>/restore` 的 `<id>` 必须是完整的 10 位 ID；返回多一个 `title`。私密条目而令牌没有私密权限 → 403。
- `GET /v1/admin/trash` 的每条多一个 `private: bool`。
- `POST /v1/admin/items/bulk` 的返回里 `trashed` 是**数组**（进了回收站的那些 ID），界面的“撤销”逐条放回；`message` 是“已删除 N 篇，30 天内可以在回收站找回”。单条的几个接口是布尔值。
- `DELETE /v1/admin/trash/<id>` 也能删“坏的”目录（`info.json` 读不了的），这时 `message` 里是 ID。
- `GET /v1/me` 多一个 `trash_days`（保留天数，0 是关闭）：界面的确认框据此写“会先放进回收站，保留 N 天”。

#### 对现有删除接口的影响

`DELETE /v1/items/<id>`、`DELETE /v1/admin/items/<id>`、`POST /v1/admin/items/bulk {action: "remove"}`、`POST /v1/admin/items/<id>/reject`、`POST /v1/items/<id>/release {action: "reject"}`：行为不变，返回里多一个 `trashed: true/false`（进了回收站为真）。`message` 在进了回收站时改成“已删除《标题》，30 天内可以在回收站找回”（天数取配置；两个 `reject` 是“已丢弃《标题》，…”）。`?purge=1`（仅 admin 的两个删除接口）照旧直接删，`trashed: false`。

#### POST /v1/items/&lt;id&gt;/restore — 放回去

权限：write（主页删除后的“撤销”要用；私密条目要 `allow_private`）。无请求体。

- 回收站里没有这条 → 404 `回收站里没有这篇`。
- 状态库里这条已不是 `removed` / `rejected` → 409（文字见 04）。

```json
{"id": "a81c3e77b0", "status": "archived", "category": "dev", "doc_path": "raw_mds/dev/reviewdog-a81c3e.md",
 "message": "已放回 dev 分类。索引约 60 秒后更新，之后就能搜到"}
```

`message` 的后半句跟着自动同步的设置走（T89）：间隔是 N 秒就写“索引约 N 秒后更新”；关着时是 `自动同步关着：在后台点“立即同步”之后才能搜到`。

#### GET /v1/admin/trash — 列出

权限：admin。查询参数 `q`（标题或来源的子串）。没有 `allow_private` 的管理令牌看不到私密条目，`total` 也不算它们。

```json
{"keep_days": 30, "total": 4, "bytes": 1258291,
 "items": [{"id": "a81c3e77b0", "title": "reviewdog/reviewdog", "kind": "repo", "category": "dev", "was": "archived",
            "source": "github.com/reviewdog/reviewdog", "deleted_at": 1796712000.0, "by": "张的 MacBook",
            "expires_at": 1799304000.0, "bytes": 20480}]}
```

`keep_days` 为 0 时 `{"keep_days": 0, "total": 0, "bytes": 0, "items": []}`，界面显示“回收站已关闭”。

#### DELETE /v1/admin/trash/&lt;id&gt; — 彻底删除一条

权限：admin。返回 `{"id", "message": "已彻底删除《标题》"}`。不存在 → 404。

#### DELETE /v1/admin/trash — 清空

权限：admin。请求体可选 `{"ids": ["…", …]}`（只删这些；不带就是全部，仍受私密权限限制）、`{"q": "词"}`（T77：只删标题或来源里有这个词的，和 `GET` 的 `q` 是同一个筛法；网页在筛过之后点“清空”时带它。和 `ids` 一起给时两个条件都要满足）。`q` 不是字符串 → 400。返回 `{"removed": 4, "bytes": 1258291, "message": "已彻底删除 4 篇"}`。

`GET /v1/admin/overview` 加 `trash: {count, bytes}`（侧栏角标用）。

### 7.5 GET /v1/review — 回顾　【T21，已实现】

实现：`App.review` → `review.review`（04 的 10.8）。权限：read。

| 查询参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `days` | 整数 | 7 | 夹到 1–90 |
| `seed` | 字符串 | | “换一批”用，最多 8 个字符 |
| `private` | `0` 或 `1` | | 〔T95〕不带：按令牌的私密权限。`0`：不含私密的。`1`：含私密的，令牌没有私密权限时回 403。命令行客户端总是带（`kb review` 不加 `--private` 就是 `0`） |

```json
{"days": 7, "from": 1796140800.0, "to": 1796745600.0, "empty": false,
 "added": {"total": 23, "by_kind": [{"kind": "web", "count": 11}, {"kind": "repo", "count": 6}, {"kind": "note", "count": 3},
                                    {"kind": "memo", "count": 2}, {"kind": "link", "count": 1}],
           "by_day": [2, 5, 1, 0, 6, 4, 5],
           "tags": [{"name": "RAG", "count": 6}, {"name": "评测", "count": 4}]},
 "later": {"unread": 3, "done": 2,
           "oldest": [{"id": "e1f20b3c44", "title": "Agents in production: what we learned", "kind": "web", "category": "ai",
                       "source": "simonwillison.net", "added_at": 1795104000.0, "days": 19}]},
 "pending": {"review": 1, "failed": 1, "held": 0},
 "resurfaced": [{"id": "3d2e9f0a11", "title": "RAG 检索评测：我们踩过的五个坑", "kind": "md", "category": "ai",
                 "added_at": 1778716800.0, "why": "和这周存的《RAG 评测到底该测什么》同标签：RAG、评测"}]}
```

- `pending` 只在令牌是 write 及以上时出现。
- `later.oldest` 每条还有 `status`（能提交的令牌看得到还没入库的待看）。`added.by_day` 只在 `days ≤ 31` 时有。
- `days` 不是数字 → 400；`seed` 超过 8 个字符的部分被忽略。不写查询日志。
- 只读令牌的 `added` 只数 `archived` 的（本来就是）；没有私密权限时所有数字和列表都不含私密文档。

`GET /v1/me` 的 `counts` 加 `week_added`（T21）。

### 7.6 请求头 Idempotency-Key　【T22，已实现】

规则见 04 的 10.9。适用：`POST /v1/add`、`POST /v1/reminders`、`POST /v1/vault/items`。

| 情况 | 响应 |
|---|---|
| 第一次 | 照常；2xx 且响应不超过 8 KB 时记下 |
| 同令牌、同键、同路径再来（24 小时内） | 原状态码和原响应体，加响应头 `Idempotent-Replay: true` |
| 同键用在另一个路径 | 409 `这个键已经用在别的请求上了` |
| 键的格式不对 | 400 `Idempotency-Key 只能是 1 到 64 个字母、数字、- 或 _` |

只比键和路径，不比请求内容。4xx、5xx 不记，改对之后同一个键可以再用。别的接口忽略这个请求头（格式不对也不报错）。

服务器没有跨域响应头（扩展靠主机权限直接请求），不用为这个请求头加任何跨域配置。

### 7.7 对现有接口的其他影响

| 接口 | 改动 | 任务 |
|---|---|---|
| `POST /v1/reminders/parse` | 返回加 `in_past: bool`（T16 已实现，见 2.8） | T16 |
| `POST /v1/reminders` | 句子解析出的时间已过 → 400 `这个时间已经过了（…）。改个时间再存`；显式传 `due` 时不检查 | T16 |
| `POST /v1/add {memo}` | 结果条目加 `hint: "<kind>"`（`credential`、`conn_string`、`api_key`、`private_key`、`password`，长备忘里还可能是 `id_card`、`bank_card`）；`reasons` 的那句话只写类型，不再带打了星号的片段。不像凭据的备忘没有这个键。T17 已实现 | T17 |
| `POST /v1/add`、`release` 的拦下原因 | 可能出现两种新类型：“连接串”“账号密码” | T17 |
| `GET /v1/admin/settings`、`PUT` | 返回加只读的 `scan`（见 4 章的设置接口；规则清单仍然只能在 `kb.toml` 里改，T17 已实现）；新段 `trash: {keep_days}` 可读可改（0–365） | T17、T20 |
| `GET /v1/admin/overview` | 加 `trash: {count, bytes}` | T20 |
| `GET /v1/me` | `counts.week_added` | T21 |
| `POST /v1/admin/actions/backup` | 没有改动：任务结果仍只有 `rc` 和 `message`（末尾是验证摘要）。`checked` 只加在 `backup.verify` 的返回里，命令行用（见 7.8） | T23 |

### 7.8 命令行

| 命令 | 说明 | 中心机 | 在线客户端 | 镜像客户端 | 锁 | 任务 |
|---|---|---|---|---|---|---|
| `kb repos [词…] [--sort stars\|pushed\|added] [--category C] [--lang L] [-n N] [--json] [--private] [--hub]` | 开源项目排行。输出一行一个：序号、星标数、仓库名、分类、最近提交、“已归档 / 久未更新”、文档 ID；末行是总数和星标数的更新日期 | 本地 | 转发 | 本地 | 无 | T18 已实现 |
| `kb links [词…] [--domain D] [-n N] [--json] [--private] [--hub]` | 网址逐条查找。输出一行一个：日期、标题、网址、说明；末行是总数 | 本地 | 转发 | 本地 | 无 | T18 已实现 |
| `kb related <id> [-n N] [--json] [--private] [--hub]` | 库里相关的。每篇两行：`标题（分类 · 类型）`、`  引用 <ID> · 原因：…`（和 MCP 的文本一样）；没有时一行“库里没有和这篇相关的文档” | 本地 | 转发（私密按令牌的权限） | 本地（没有状态库：没有“内容相近”这一种） | 无 | T19 已实现 |
| `kb trash [list]`、`kb trash restore <id>`、`kb trash empty [--older-than 天数] [--yes]`、`kb trash purge <id>` | 回收站。`empty` 不带 `--yes` 时先列出要删的并询问（不在终端里运行时只列出、不删，退出码 1）。`list` 可加 `--json`；`restore`、`purge` 可以一次写多个 ID | 本地 | × | × | `restore`、`purge`、`empty` 拿写入锁，`list` 不拿 | T20 已实现 |
| `kb review [--days N] [--json] [--private]` | 回顾，文本版：三行数字、待看、三篇旧收藏和各自的理由 | 本地 | 转发 | × | 无 | T21 已实现 |
| `kb backup --verify <文件> --vault` | 验证时用主密码试解保险箱（04 的 10.10）。成功多一行“保险箱：N 条都能用这个主密码解开。”；主密码不对或有解不开的条目时列出问题、退出码 1。`backup.verify` 的返回（也在 `kb backup` 的结果 `check` 里）多了 `checked: {docs, vault_items, vault_opened}` | 本地 | × | × | 无 | T23 已实现 |

现有命令的变化：`kb remove <id>` 默认进回收站，输出 `已删除《标题》，30 天内可以在回收站找回（kb trash restore <id>）`（天数取配置）；`kb remove --purge` 不变。`kb approve --reject`、`kb release --reject` 同样进回收站，输出的写法一样（“已丢弃”）。`kb remind "<句子>"` 时间已过时报错退出（状态码 1）。`kb cleanup` 顺带清到期的回收站。`kb doctor` 多报一行回收站。`kb status` 多一行“回收站 N 篇”（有才显示）。

### 7.9 MCP

加第四个只读工具（T19，已实现；有私密权限的入口多一个 `private` 参数，和另外两个工具一样；`ref` 也收 `kb_find` 结果里的文档路径）：

```json
{"name": "kb_related", "title": "库里和这篇相关的文档",
 "description": "给出一篇文档的 ID（kb_find 结果里的“引用”），返回库里和它相关的几篇，每篇带原因（同标签、内容相近、这篇里提到了它、同站）。读完一篇想知道用户还存过什么相关的东西时用。",
 "inputSchema": {"type": "object", "required": ["ref"], "additionalProperties": false, "properties": {
                 "ref": {"type": "string", "description": "文档 ID 的前 4–10 位"},
                 "n": {"type": "integer", "minimum": 1, "maximum": 10, "description": "最多几篇，默认 5"}}},
 "annotations": {"readOnlyHint": true, "openWorldHint": false}}
```

返回文本，每篇两行：`标题（分类 · 类型）` 和 `引用 <ID> · 原因：…`；没有时返回“库里没有和这篇相关的文档”。权限和私密规则同 `kb_read`。`kb/mcp.py` 开头的说明文字里“只提供三个只读工具”改成四个。回顾、排行、回收站不进 MCP。

## 8. T84 审核之后的行为变化

没有新接口。下面是已有接口和命令变了的地方。

| 接口或命令 | 改动 |
|---|---|
| `POST /v1/find` | `days` 只收 0–36500，超出回 400（以前太大的数会让服务器出错）；`n` 这类数字参数是 `1e999`、数组、布尔时回 400。没有私密权限时，状态库或文档头部任一边标了私密的结果都不给 |
| `POST /v1/find`（语义检索） | 常驻 QMD 超时回 504 `检索超时…`，不再悄悄退回命令行再等一遍。只查关键词（`lex_daemon`）的超时仍旧退回命令行 |
| `GET /v1/docs/<引用>` | 引用是空白时回 400 |
| `GET /v1/tags`、`GET /v1/admin/tags/check` | 没有私密权限时，只在私密文档上用过的标签不出现，次数里不算私密文档 |
| `POST /v1/admin/tags/merge`、`remove` | 没有私密权限的管理令牌：计划和执行都跳过私密文档 |
| `GET /v1/admin/queue`、`GET /v1/jobs/<id>` | 没有私密权限时，私密任务的 `label` 是“（私密内容）”，`results` 里每项只留 `id`、`status`、`privacy` |
| `POST /v1/add`（上传文件） | 结果里的 `source` 只有文件名，不带服务器上的临时路径 |
| `GET /v1/admin/items…` | `source_key` 对本机文件是 `file:<文件名>` |
| `POST /v1/reminders/<id>` | `snooze` 的 `minutes` 上限 5256000（十年），`due` 是 NaN、无穷大或超出范围回 400；`edit` 的 `text` 不是字符串回 400 |
| `POST /v1/items/<id>/edit`、后台的编辑 | `title`、`note`、`body`、`tags`、`category` 类型不对回 400 |
| `POST /v1/admin/items/bulk` | `ids` 不是数组回 400 |
| `POST /v1/admin/items/<id>/release` | 没放行成（网页抓不到、模型出错）时条目留在 `blocked_sensitive`，`message` 是“没有放行成功：…。条目还在‘已拦下’里，可以再试一次” |
| `/mcp` | `params` 不是对象回 JSON-RPC 错误 -32602 |
| 所有接口 | 请求头在 `[serve] request_timeout` 秒（默认 30）内没发完，连接被断开 |
| `kb`（客户端模式） | 中心机回了 200 却不是 JSON 时报“…回的不是知识库的响应（多半是前面的代理给的登录页或错误页）”（502）；读超时报 504“可能还在处理，稍后用 kb status 看” |
| `kb sync` | 没有外部模型的密钥时不调用模型（等于 `--max-calls 0`），先说缺哪个环境变量；流程卡和索引照常 |
| `kb restore` | 目标是文件 → 报错；目标里有同名文件且没有 `--force` → 拒绝并列出前几个；`--force` 先验证备份，没过不动；恢复到已有的知识库时拿写入锁 |
| `kb backup` | 数据目录是符号链接 → 报错（以前跳过不说） |
| `kb trash list` | 不拿写入锁（`kb serve` 忙的时候也能看）；`restore`、`purge`、`empty` 照旧拿 |
| `kb find --tag X`（不带查询词） | 不要求装了 `qmd` |
| `kb watch --interval`、`kb refresh --older-than`、`kb trash empty --older-than`、`kb backup --keep` | 小于下限（1、0、0、0）时报参数错误 |
| `kb remind` | `--done` 和 `--delete` 一次只能用一个 |
| `kb init` | `--local-model`、`--local-url` 里的引号和反斜杠写进 `kb.toml` 时转义；`--admin-token` 的名字先校验 |
| 任何命令 | `kb.toml` 语法错、是目录、读不了：一行 `[错误] …`，退出码 1；输出被管道关掉（`| head`）安静退出；Ctrl-C 退出码 130 |
