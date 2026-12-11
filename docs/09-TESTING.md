# 09 测试与验收

> 读者：AI 开发者、测试者。总纲是 `docs/00-PLAN.md`，冲突时以它为准。
> 本文里的测试**都已经写了并通过**。各节的来历不同：
>
> - 第 1 节：测试怎么跑、公共部件怎么用、0.3.0 就有的用例覆盖了什么、后来加的测试文件各管什么。事实来自 `tests/` 下的代码。
> - 第 2、3 节：0.4、0.5 动手之前写的测试规格和清单。用例名是当时建议的名字，实际的文件名和用例名以 `tests/` 为准（不同的地方在各节开头列了）。
> - 第 4、5 节：总验收清单，和这个开发环境测不了的事项。
> - 第 6 节：0.6 的测试清单。第 7 节：几千篇时的耗时。
>
> 处理逻辑的规格在 `docs/04-PIPELINE.md`（下面简称“04”），接口在 `docs/05-API.md`，扩展在 `docs/07-EXTENSION.md`。本文只写“怎么证明做对了”，不重复规格。

目录：1 现有测试 · 2 浏览器测试 · 3 各工作包的测试清单 · 4 总验收清单 · 5 本环境测不了的事项 · 6 0.6 的测试清单 · 7 几千篇时的耗时

---

## 1. 现有测试

### 1.1 怎么跑

在项目根目录：

```bash
python3 -m unittest discover -s tests -v            # 全部；要多久、有多少项见 README.md 的“测试”一节
python3 -m unittest tests.test_pipeline -v          # 一个文件
python3 -m unittest tests.test_pipeline.PipelineTest.test_low_confidence_goes_to_review -v   # 一个用例
python3 -m unittest discover -s tests -k near_copy  # 按名字筛
```

- `make test` 就是第一行（不带 `-v`），浏览器测试跳过；`make e2e` 前面加 `KB_E2E=1`，连浏览器测试一起跑（第 2 节）。
- CI（`.github/workflows/ci.yml`）：Python 3.12，装 `trafilatura`、`markdownify`、`lxml`、`pynacl` 之后跑全部测试，再查 `scripts/sync_templates.py` 生成的副本有没有改动，最后打包冒烟。CI 上没有 `qmd`，也不设 `KB_E2E`。
- 框架是标准库 `unittest`，没有 pytest，没有 `conftest.py`，不需要装任何测试依赖。
- 不联网，不需要真实模型。模型由 `tests/support.py` 的假接口顶替；网页抓取在需要的地方用 `mock.patch.object(fetch, "fetch")` 顶替。
- 每个用例建一个临时目录当知识库，结束时删掉，不碰真实的库。
- 依赖外部程序的用例在缺少时自动跳过，跳过不算失败：

  | 需要 | 跳过的用例 |
  |---|---|
  | `git` | `test_mirror_search.MirrorTest`（3 个）、`test_find_tag.FindTagMirrorTest`、`test_fresh_head.MirrorHeadsTest`、`test_t0.MirrorMemo` |
  | `qmd` | `test_mirror_search.SearchTest`（1 个）。别的用到检索的用例把 `qmd` 换成了假的，不跳过 |
  | `PyNaCl` | `test_vault.CryptoTest`（3 个），以及 `test_server`、`test_idem`、`test_backup_verify` 里要建保险箱的几条 |
  | `node` | `test_vault.CryptoTest.test_same_format_as_the_browser_code`（用 `tests/vault_node.js` 在 Node 里跑网页端的加密代码，和 Python 端互相解密）；`test_vectors.NodeVectorsTest` |
  | `trafilatura`、`lxml` | `test_codeblocks`、`test_media` 里要真的转换网页的用例 |
  | `KB_E2E=1` 和 Node 的 Playwright | `tests/test_e2e.py` 的全部浏览器测试（第 2 节） |

  交付前要在这些都装了的机器上跑一遍 `make e2e`。这时还会跳过的只有两项：没装 `web-ext` 时的 `web-ext lint`，和规则向量里“还没做完的任务”那一项（`PENDING` 是空的，它就跳过）。
- 当前结果：全部通过。现在的项数和耗时只写在 `README.md` 的“测试”一节（每个任务做完更新那一处）；各版发版时的项数在 `docs/DEPLOY.md` 第 8 节（验收清单）。数字以实际跑出来的为准。

### 1.2 `tests/support.py` 的用法

三样东西：常量、`MockLLM`、`KBCase`。

**常量**

| 名字 | 值 | 用途 |
|---|---|---|
| `VALID_ID` | `11010519491231002X` | 校验位正确的身份证号，用来触发敏感信息规则 |
| `VALID_CARD` | `6222020200112233446` | 过 Luhn 校验的 19 位卡号；规则还要求附近有“银行卡”之类的词 |
| `FAKE_KEY` | `sk-` 加 24 位字母数字 | 触发密钥规则 |

**`MockLLM`**：一个监听 `127.0.0.1` 随机端口的 OpenAI 兼容假接口（`ThreadingHTTPServer`）。

- `llm.url`：填进配置的接口地址。`llm.requests`：收到的每次请求 `{"kind": …, "text": 最后一条消息的文本, "max_tokens": …}`；图片请求的 `text` 是 `"<image>"`。`llm.sent()`：所有请求文本拼起来，用来断言“某段内容有没有被发出去”。`llm.usage`：设了就在每次回答里带上 `usage`（测用量统计）。`llm.close()`。
- `kind` 靠系统提示词里的字样判断：含“入库编辑”是 `analyze`，含“入库检查员”是 `injection`（0.4 加的 `link` 要先于 `analyze` 判断，见 1.3），其余是 `other`（返回 `{"topic": "测试流程卡"}`）。**改提示词时这两个词不能丢**，否则所有用例都会拿到空结果。
- `analyze` 的回答规则（从用户消息里的 `[编号] 文本` 行算出来）：

  | 字段 | 规则 |
  |---|---|
  | `category` | 默认 `reading`；消息里有 `venv` → `dev`，有 `Nginx` → `deploy`，有 `个人所得税` → `personal`（不分大小写，按这个顺序取第一个）；有“用户已指定分类：X”时用 X |
  | `confidence` | 默认 0.9；消息里有“拿不准” → 0.2 |
  | `title` | 第一段去掉开头的 `#`，截 40 字；没有段落时是“无标题” |
  | `tags` | `["示例"]` |
  | `summary`、`quality` | “测试摘要”、4 |
  | `drop_blocks` | 含“版权所有”的段落编号 |
  | `suspicious_blocks` | 含 `MODEL-ONLY-INJECT` 的段落编号（`injection` 请求同样） |

  所以写用例时用这些词来控制结果：想让文档进 `dev` 就在正文里写 `venv`，想让它进待确认就写“拿不准”，想测删段就写一段“版权所有”。

**`KBCase(unittest.TestCase)`**：用例基类。`setUp` 做的事：

- 建临时目录，写一份 `kb.toml`：分类 `deploy`、`dev`、`reading`、`personal`（`local_only = true`）；外部模型指向 `MockLLM`；没有本地模型。
- 类属性 `extra_toml`：追加到 `kb.toml` 末尾的配置。子类用它开关功能，例如 `ServerCase` 设 `auto_sync_seconds = 0`。
- 提供 `self.cfg`（`Config`）、`self.store`（`Store`）、`self.llm`（`MockLLM`）、`self.inbox`（投递目录）。
- `self.write(name, text)`：在投递目录里写一个文件，返回路径。
- `self.doc(title, extra="")`：拼一篇够长的 Markdown 文档文本。

最小的用例：

```python
from kb import pipeline
from tests.support import KBCase

class MyTest(KBCase):
    def test_note_goes_to_dev(self):
        p = self.write("a.md", self.doc("用 venv 管理环境"))
        r = pipeline.process_source(self.cfg, self.store, p, pipeline.Options())    # 返回一个字典
        self.assertEqual(r["status"], "archived")
        self.assertEqual(r["category"], "dev")
        self.assertIn("venv", self.llm.sent())
```

接口测试用 `tests/test_server.py` 的 `ServerCase`（它只有准备和工具方法；`ServerTest` 是继承它、放用例的类。**新的接口测试类继承 `ServerCase`，不要继承 `ServerTest`**，否则父类的用例会跟着再跑一遍）：`setUp` 里建三个令牌（管理、可写、只读，键是 `admin`、`writer`、`reader`）并在随机端口起服务；`self.call(method, path, body, token=…, headers=…)` 发请求并返回 `(状态码, JSON, 响应头)`，`self.upload(name, text, **字段)` 走 `/v1/add` 上传（默认用可写令牌）。新的接口测试继承它或照它写。

### 1.3 0.4、0.5 给 `MockLLM` 加的触发词〔已实现〕

都在 `tests/support.py` 里。原有规则不变（老用例靠它们），只加了触发词。全部靠消息里的字样触发，不加构造参数，这样接口测试也能用。

哪个任务加哪个触发词：`DROP-ME`、`CODE-RANGE-*` 归 T3，`TAGS=`（连同候选和示例）归 T7，`SUGGEST-CAT=` 归 T9，网址简介（`kind = "link"`）归 T10。

| 触发 | 回答 |
|---|---|
| 某一段含 `TAGS=a,b,c`（放在正文里） | `tags` 用这几个，代替 `["示例"]` |
| 消息里有【已有标签】一节 | 把这一节原文记到 `mock.requests[-1]["candidates"]`（列表），供断言 |
| 消息里有【标签示例】一节 | 记到 `mock.requests[-1]["examples"]` |
| 某一段含 `SUGGEST-CAT=名字` | `category` 填 `_unsorted`，`suggest_category = {"name": 名字, "description": "测试建议"}`；写成 `SUGGEST-CAT=名字：说明` 时用给的说明 |
| 某一段含 `MODEL-CAT=名字` | `category` 直接填这个名字（用来造“模型填了表里没有的分类”） |
| 某一段含 `CODE-RANGE-BEGIN`，其后某一段含 `CODE-RANGE-END` | `code_ranges` 加一项 `[前者编号, 后者编号]` |
| 某一段含 `DROP-ME` | 编号进 `drop_blocks`（用来让模型“要求删代码块”） |
| 系统提示词含“给网址写简介”（`LINK_SYSTEM`，04 的 5.3；它的第一句是“你是个人知识库的入库编辑，现在给网址写简介。”，所以这条要**先于**“入库编辑”判断） | `kind = "link"`；回答 `{"summary": "测试简介：<【标题】那一行的前 20 字>", "tags": ["示例"]}`（没有标题时是“测试简介：没有标题”）；消息含 `TAGS=` 时同上 |
| `link` 请求的消息里有 `NO-SUMMARY` | 回答 `{"summary": "", "tags": []}` |
| `link` 请求的消息里有 `MOCK-FAIL` | 返回 HTTP 500（测模型失败的路径）。别的请求不认这个词 |

后来又加了流程卡的两个触发词（T32，`tests/test_card_fallback.py` 用）：`other` 请求的消息里有 `CARD-ALWAYS-CUT`，或者有 `CARD-TOO-LONG` 且 `max_tokens` 小于 4096 时，返回写到一半的 JSON，`finish_reason` 是 `length`。

`KBCase` 没有 `add`：要用的测试类各自写一个（例如 `PipelineTest.add`、`tests/test_tags.py` 的 `TagCase.add`），参数各不相同。

### 1.4 现有用例覆盖了什么

用例名都省略了 `test_` 前缀。

**`tests/test_pipeline.py`**（`PipelineTest`，13 个）：常规入库的主干。

| 用例 | 断言的行为 |
|---|---|
| `plain_note_is_archived_and_cleaned` | 普通笔记入库；“版权所有”段被删；frontmatter 齐全 |
| `same_file_twice_is_unchanged_and_copy_is_duplicate` | 同一文件再投一次是 `unchanged`；内容相同的另一个文件是 `duplicate` |
| `low_confidence_goes_to_review` | 置信度低进待确认，文件在 `review/` |
| `private_without_local_model_sends_nothing` | 私密文档在没有本地模型时不调用任何模型，状态 `blocked_private` |
| `sensitive_content_is_held_before_any_model_call` | 命中敏感信息规则时一次模型调用都没发生，状态 `blocked_sensitive` |
| `release_redact_masks_before_sending` | 选“打码”后，发给模型的文本里没有原号码 |
| `release_local_never_reaches_external_model` | 选“只用本地”后外部模型没收到任何请求 |
| `release_allow_processes_as_is` | 选“照常处理”后原文发出并入库 |
| `release_works_after_original_file_is_gone` | 投递的原文件删了也能处理（用的是保存下来的原件） |
| `release_reject` | 选“丢弃”后草稿删掉，状态库里记成 `rejected` |
| `explicitly_private_is_not_scanned` | 用户已标私密的文档不做敏感扫描 |
| `injection_phrase_is_flagged_by_rules` | 规则命中的注入话术被包上可疑标记并进待确认 |
| `long_document_middle_is_checked` | 长文档中段的注入（`MODEL-ONLY-INJECT`）也查得到（走第二次 `injection` 调用） |

**`tests/test_sensitive.py`**（`ScanTest`，8 个）：`sensitive.scan`、`redact`、`injection_hits` 的纯函数测试。`id_card_needs_valid_checksum`、`bank_card_needs_luhn_and_context`、`keys`、`password_skips_placeholders`、`optional_rules_off_by_default`、`redact`、`summary_is_masked`、`injection_rules`。密码只露第 1 个字符、别的类型不变在 `tests/test_t62.py`；那里还钉住了“仅本地”分类没配本地模型时的几处提醒（08 第 11 节第 8 条）。

**`tests/test_remind.py`**（`ParseTest`，5 个）：`remind.parse` 和 `next_due`。固定的“现在”是 2026-12-06 10:30（东八区，周日）。`dates`、`clock_only_rolls_over`、`recurring`、`no_time`、`next_due`。04 第 8 节【现有问题 10】里的三种写法（“晚上 12 点”“今天 …”“半天后”）T16 修了，用例在 `tests/vectors/remind_parse.json` 和同一文件的 `ParseRulesTest`。

**`tests/test_manage.py`**（`ManageTest`，9 个）：`remove_deletes_files_and_allows_readd`、`remove_purge_deletes_source`、`move_changes_directory_and_metadata`、`move_never_loosens_privacy_silently`、`edit_note_tags_title`、`approve_review_item`、`cleanup_removes_old_uploads_but_keeps_pending`、`cleanup_trims_big_log`、`write_lock_blocks_second_process`。

**`tests/test_mirror_search.py`**（4 个）：`MirrorTest`：`publish_exports_only_public_docs`、`refuses_repo_with_other_content`、`client_pull_and_read_by_id`。`SearchTest.find_filter_and_read`：真的跑 `qmd` 建索引，再 `find`、按分类过滤、`read`。

**`tests/test_server.py`**（`ServerTest`，11 个）：`auth_and_scopes`、`session_login_requires_marker_header`、`upload_is_processed_and_temp_file_removed`、`sensitive_upload_is_held_then_released_from_admin`、`admin_edit_move_delete`、`static_page_has_strict_csp_and_share_redirects`、`writer_can_edit_body_and_delete_from_results`、`vault_stores_only_ciphertext`、`reminders`、`memo_bookmarks_and_later`、`memo_hint`（T17 加）。

**`tests/test_tier2.py`**（23 个）

| 类 | 用例 |
|---|---|
| `MigrationTest` | `old_database_is_upgraded_with_data_and_backup`、`newer_database_is_refused`、`upsert_keeps_fingerprint_when_not_given` |
| `ExcerptTest` | `selection_is_a_separate_document`、`excerpt_without_content_fails_clearly`、`resave_records_previous_version` |
| `NearDuplicateTest` | `near_copy_goes_to_review_and_can_be_kept`、`different_content_is_not_flagged`、`old_documents_get_fingerprint_on_demand`、`can_be_turned_off`、`fingerprint_basics` |
| `WebRefreshTest` | `unchanged_page_costs_no_model_call`、`changed_page_is_reprocessed_keeping_user_choices`、`dead_link_keeps_document_and_marks_it`、`shrunk_page_is_not_overwritten`、`blocked_fetch_counts_as_failed_and_is_retried_later` |
| `BackupTest` | `backup_and_restore_roundtrip`、`no_sources_and_rotation`、`restore_rejects_foreign_or_unsafe_archives`、`due` |
| `LockSplitTest` | `sync_lock_does_not_block_ingest`、`queue_hands_sync_and_other_tasks_to_different_workers`、`server_accepts_uploads_while_syncing` |

**`tests/test_tier3.py`**（13 个；0.3.0 时 `AdminExtrasTest` 继承 `ServerTest`，多跑 10 个，现在继承 `ServerCase`）

| 类 | 用例 |
|---|---|
| `StatsTest` | `summary`、`cold_documents_and_empty_log` |
| `EvalTest` | `add_run_and_compare`、`suggest_from_log_skips_known_and_private` |
| `RankingTest` | `rescore_prefers_own_and_demotes_deprecated`、`rerank_auto_follows_measured_speed` |
| `McpTest` | `handshake_and_tools`、`calls`、`stdio_keeps_stdout_clean` |
| `AdminExtrasTest(ServerCase)` | `mcp_over_http_needs_token_and_respects_private`、`bulk_and_stats_and_overview` |
| `PackagingTest` | `templates_match_project_files`（`kb/templates/` 里五份模板都在、仓库根目录没有 `kb.toml`；样式、加密代码的各份副本一致，不一致要跑 `python3 scripts/sync_templates.py`）、`init_works_from_templates` |

**`tests/test_vault.py`**（`CryptoTest`，3 个）：`roundtrip_password_recovery_and_rewrap`、`ciphertext_is_bound_to_its_item`、`same_format_as_the_browser_code`。

**0.6.0 加的测试文件**（T15–T23；用例清单在第 6 节，这里只列文件和范围）：

| 文件 | 0.6.0 时的项数 | 覆盖 |
|---|---|---|
| `tests/test_vectors.py`（加 `tests/vectors/*.json`、`tests/vectors_node.js`） | 11 | 四组规则的验收用例：提醒时间、敏感信息、命令匹配、网址旁的标签。提醒时间和敏感信息扫描只在 Python 这边跑；命令匹配、网址旁的标签、“放进保险箱”的提示还要在 Node 里对 `kb/web/rules.js` 跑一遍，结果要一致。`PENDING` 现在是空的。后来加了 `find_tag.json`（T40）、`tag_norm.json`（T44），见 6.1 |
| `tests/test_remind.py`、`tests/test_sensitive.py`（增补） | 16、18 | T16 的解析修正、`in_past`、推送重试和迟到说明；T17 的 `conn_string`、`credential` 和短输入提示 |
| `tests/test_browse.py` | 17 | 文档头部索引和缓存、`/v1/repos`、`/v1/links`、`kb repos`、`kb links`、私密过滤 |
| `tests/test_related.py` | 15 | 相关的打分和理由、门槛、私密过滤、MCP 的 `kb_related` |
| `tests/test_trash.py` | 16 | 删除进回收站、放回去后各处一致、彻底删除、过期清理、`kb trash` |
| `tests/test_review.py` | 21 | 回顾的三个数字、三种旧收藏、同一周内稳定、“换一批”、私密过滤、`kb review` |
| `tests/test_idem.py` | 12 | `Idempotency-Key`：重放、不同令牌互不影响、过期、数量和大小上限、命令行客户端的重试 |
| `tests/test_backup_verify.py`（增补到 30 项） | 30 | 备份验证的第 6、7 项：文档抽查、保险箱结构、`--vault` 试解 |
| `tests/test_e2e.py`（增补） | 54 | 新增 `BrowseE2E`、`RelatedE2E`、`TrashE2E`、`ReviewE2E`、`IdemE2E` 等，流程见 6.3 |

**别的测试文件**（上面和第 3 节的表里找不到文件名的；规格在 `docs/10-WORKPACKAGES.md` 的同名任务里，文件开头的说明也写了）：

| 文件 | 任务 | 覆盖 |
|---|---|---|
| `tests/test_t0.py` | T0 | 写 0.4 的文档时对照代码查出的问题，每条一个测试 |
| `tests/test_audit.py` | T1 之后 | 那次全面审核查出的问题，每条一个测试 |
| `tests/test_versions.py` | T6 | 人改正文时留旧版本（3.2 的 `VersionsTest`、`VersionsApiTest`） |
| `tests/test_tags_manage.py` | T8 | 标签的体检、合并、别名、命令和接口（3.4 的 `MergeTest`、`CheckTest`、`TagsCliTest`、`TagsApiTest`） |
| `tests/test_tags_suggest.py` | T9 | 分类建议队列（3.4 的 `CategorySuggestionTest`） |
| `tests/test_rename.py` | T25 | 包名改成 `pkbs`：打包配置、发版脚本、同步脚本读密钥文件的顺序；旧名字只留在该留的地方 |
| `tests/test_scale.py` | T27 | 造库计时脚本能跑、私密文档不漏；提速前后结果一样（第 7 节） |
| `tests/test_docs.py` | T28、T53 | 文档里没有过期标记；模块表、接口路径、子命令这些和代码对得上 |
| `tests/test_acceptance.py` | T31 | 验收脚本 `scripts/acceptance.py` 用假模型能跑完；测试不碰全局的 QMD 索引 |
| `tests/test_card_fallback.py` | T32 | 流程卡生成不出来时，文档也搜得到 |
| `tests/test_media.py`（加 `tests/samples/media/`） | T33 | 网页里的图片和表格在转换时不丢 |
| `tests/test_remember.py` | T35 | 被拦下时选过的处理方式，再入库时记得 |
| `tests/test_fresh_head.py` | T37 | 常变的头部字段不写进检索文件；查找、阅读时从头部现取 |
| `tests/test_find_tag.py` | T39 | `kb find --tag`；只改了标签时 `kb doctor` 不再提示“暂时搜不到” |
| `tests/test_tags_remove.py` | T42 | `kb tags remove` |
| `tests/test_t41.py`、`test_t43.py`、`test_t44.py`、`test_t46.py` 到 `test_t52.py`、`test_t55.py`、`test_t58.py`、`test_t59.py`、`test_t60.py`、`test_t62.py` | 文件名里的那个 | 各任务的后端部分；网页那一半在哪个浏览器用例，文件开头写了 |

**检索质量**：`examples/kb/eval/fixture.json` 是一份 3 条查询的示例（`qmd bench` 的格式；精确词、口语化描述、结构化查询各一条），给 `qmd bench` 和 `scripts/kb_sync.sh` 的评测门禁用，不在 `unittest` 里跑。`kb eval` 用的是知识库里的 `eval/queries.json`。

**现在没有测试的地方**（写 0.4 时列的，后来补上的已去掉；剩下的别假设它们被测过）：

- `convert.py` 的 PDF、Word 转换器没有单元测试。HTML 和公众号由 `tests/test_codeblocks.py`、`tests/test_media.py` 的样本测着。
- `fetch.py` 的线路切换只有 `tests/test_t59.py` 里两条（跳转到内网不试代理、备用接口在内网）。内网检查在 `tests/test_t0.py`、`tests/test_assets.py`、`tests/test_t59.py`（连接时固定 IP）。
- `linklist.py`、`github.py` 的解析没有专门的用例。

---

## 2. 浏览器测试〔0.4、0.5 写的，已实现〕

> 这一节是动手之前写的规格，留着说明做法。实际的做法有几处不同，以 `tests/test_e2e.py` 为准：
>
> - 主页和后台的公共基类叫 `HomeCase`（继承 `tests/test_server.py` 的 `ServerCase`），不叫 `E2ECase`。`ExtCodeE2E` 直接继承 `unittest.TestCase`，`ExtPopupE2E`、`ExtensionE2E` 直接继承 `ServerCase`。
> - 跑一个流程用 `run_case(case, **job)`，不叫 `run_js`。Python 把中心机地址、令牌、`case` 和别的参数写进一个任务文件，调 `node tests/e2e/<脚本> <任务.json> <结果.json>`，脚本把结果写进第二个文件。不用 `KB_BASE` 那几个环境变量，也不靠标准输出传结果。
> - 没有 `tests/e2e/pages/` 目录，也没有 `tests/e2e/README.md`：测试页面在 Python 里拼出来，由脚本用路由拦截送给浏览器。`lib.js` 只有 `loadKB`、`openPage`（`ext_code.js` 用）；截图的 `shot` 在 `home.js` 里，`admin.js` 从那里取。
> - 扩展的测试副本是直接复制 `extension/`，清单里加 `"host_permissions": ["<all_urls>"]`，没有 `build_test_extension`。浏览器用 `launchPersistentContext`，`channel: "chromium"`、`headless: true`。
> - 跳过的条件多一样：没装 `trafilatura` 也跳过。要用检索的流程用 `HomeFlowE2E.fake_qmd` 顶替 `qmd`，不跳过。
> - `TagsPageTest` 的用例合在 `AdminE2E` 里；另有 `ext_popup.js` 和后来加的几个类（第 6.3 节）。
>
> 现在的类和脚本：`ExtCodeE2E`（`ext_code.js`）、`ExtPopupE2E`（`ext_popup.js`）、`ExtensionE2E`（`extension.js`）；主页的 `HomeE2E`、`HomeFlowE2E`、`TagSearchE2E`、`BrowseE2E`、`RelatedE2E`、`ReviewE2E`、`IdemE2E`、`VaultIdleE2E`（`home.js`）；后台的 `AdminE2E`、`WebFixE2E`（`admin.js`）；`TrashE2E` 两个都用（主页的撤销、后台的回收站页）。

### 2.1 现状

0.3.0 开发时的浏览器流程是用 Node 的 Playwright 脚本实际跑过的（主页、后台、提醒、保险箱、扩展的保险箱页），但脚本没有收进仓库，`README.md` 和 `docs/DEPLOY.md` 第 10 节里“已在浏览器里实测”的说法没法复现。0.4 把它们收进 `tests/e2e/`。仓库里留下的唯一痕迹是 `extension/popup.js` 认 `?tab=<标签页 ID>` 参数（注释写着只用于自动化测试）：把弹窗当普通页面打开时，用它指定要保存哪个标签页。

这个开发环境里 Node 的 Playwright 是预装的（`require('playwright')` 可用，Chromium 在 `/opt/pw-browsers`）；没有的是 Python 版的 Playwright。所以浏览器测试用 Node 脚本写，由 Python 的测试入口调起。

### 2.2 目录和入口

```
tests/test_e2e.py       Python 入口（unittest）：起中心机和假模型，调起下面的脚本，再查后端
tests/e2e/
  lib.js                读出扩展的 lib.js、打开一个不联网的页面（ext_code.js 用）
  home.js               主页的各个流程；截图函数也在这里
  admin.js              后台各页，含“标签”页、回收站
  extension.js          扩展：四种动作、设置页、调出输入框、保险箱
  ext_popup.js          把扩展装进 Chromium，从弹窗保存
  ext_code.js           扩展端代码块保真（样本，见 04 的 3.12）
  _out/                 截图（不提交）
```

这些文件分几个任务建：T4 建了 `tests/test_e2e.py`、`lib.js`、`ext_code.js`、`ext_popup.js`（`ExtCodeE2E` 和 `ExtPopupE2E`）；T6 建 `home.js`（先只有 `edit_body_and_versions`）；T10 加了 `extension.js`（`ExtensionE2E`）；T11 给 `home.js` 加 `mini_mode`；T13 加 `admin.js` 并补齐 `home.js`。失败截图和对比用的截图都生成到 `tests/e2e/_out/`（不提交）。

- 用 Node 的 Playwright（`npm install playwright && npx playwright install chromium`；这个开发环境已预装）。脚本是普通的 `.js`，不引入测试框架。不进 `pyproject.toml` 的依赖，Python 这边只需要标准库。
- `tests/test_e2e.py` 开头：

  ```python
  HAVE_PW = bool(shutil.which("node")) and subprocess.run(
      ["node", "-e", "require('playwright')"], capture_output=True).returncode == 0

  @unittest.skipUnless(HAVE_PW and os.environ.get("KB_E2E") == "1", "需要 Node 和 Playwright，且设置 KB_E2E=1")
  class HomeE2E(E2ECase): ...
  ```

  所以 `python3 -m unittest discover -s tests` 默认跳过它们（不依赖浏览器）；跑浏览器测试用 `KB_E2E=1 python3 -m unittest tests.test_e2e -v`。
- 每个 Python 用例对应脚本里的一个流程：`self.run_js("home.js", "add_text_note")` 执行 `node tests/e2e/home.js add_text_note`，中心机地址、令牌、测试页面地址、输出目录通过环境变量传进去（`KB_BASE`、`KB_TOKEN_ADMIN`、`KB_TOKEN_WRITE`、`KB_TOKEN_READ`、`KB_PAGES`、`KB_OUT`）。脚本退出码非 0 即失败（错误信息在标准错误里）；标准输出的最后一行是一个 JSON，交回 Python 做断言。
- `tests/test_e2e.py` 里的类：`HomeE2E`（`home.js`）、`AdminE2E` 和 `TagsPageTest`（`admin.js`）、`ExtensionE2E`（`extension.js`）、`ExtCodeE2E`（`ext_code.js`）。`docs/10-WORKPACKAGES.md` 引用的就是这一套名字（现在的类见本节开头）。

### 2.3 公共部件

Python 这一侧（`tests/test_e2e.py`）：

```python
class E2ECase(KBCase):
    extra_toml = "[serve]\nauto_sync_seconds = 0\n"
    def setUp(self):
        super().setUp()                       # 临时库 + MockLLM
        self.tokens = {...}                   # 管理、可写、只读各一个（照 ServerTest 的做法）
        self.app, self.base = start_server(self.cfg)      # 127.0.0.1 随机端口，后台线程
        self.pages = start_static(...)        # 第二个静态服务，提供 tests/e2e/pages/
    def run_js(self, script, case, **env) -> dict: ...    # 调起 node，返回脚本最后一行的 JSON
    def build_test_extension(self, tmp): ...  # 见 2.5
```

浏览器这一侧（`tests/e2e/lib.js`）：

```js
async function browserPage({token, viewport = [1280, 800], dark = false} = {}) { ... }
async function extensionContext(extDir, profileDir) { ... }   // 见 2.5
async function shot(page, name) { ... }      // 失败时存 tests/e2e/_out/<用例>-<name>.png
```

- 服务用测试进程里的线程起（和 `ServerTest` 一样构造 `App` 和 `Handler`），不另起 `kb serve` 子进程：这样脚本跑完后 Python 能直接读 `self.store`、`self.llm.requests` 做断言。
- 模型就是 `MockLLM`。抓网页的地方：测试页面由 `E2ECase` 自己起的第二个静态服务（`127.0.0.1` 另一个端口）提供；`fetch.guard_url` 不允许抓本机地址，所以凡是会让中心机去抓网址的流程，用 `mock.patch.object(fetch, "fetch")` 顶替，或者只走“扩展把 HTML 交上来”的路径。
- 网页登录：打开 `KB_BASE + "/"`，在登录框里填令牌；或者直接往 `localStorage`/会话里写（看 `kb/web/app.js` 现在用的键）。
- 每个流程结束收集 `page.on("console")` 里的 `error` 和 `page.on("pageerror")`，非空即失败。页面是严格 CSP 的，被拦的内联脚本会在这里露出来。

### 2.4 网页的流程清单

每条是一个用例。断言同时看界面（文字、元素，在脚本里）和后端（`self.store`、文件，在 `tests/test_e2e.py` 里）。

`home.js`（`HomeE2E`）

| 用例 | 步骤 | 期望 |
|---|---|---|
| `login_and_logout` | 填错的令牌；填对的；退出 | 错的有提示；对的进主页；退出后回登录框，刷新仍在登录框 |
| `search_and_read` | 先用 `process_source` 入库两篇并同步；搜一个词；点结果 | 结果里有标题、分类、可信度标记；阅读层里是流程卡，能切到原文。没有 `qmd` 时跳过 |
| `add_text_note` | 输入框里贴一段文字，提交 | 出现“已入库”的状态；`raw_mds/` 多一个文件 |
| `add_file_upload` | `setInputFiles` 传一个 `.md` | 同上；上传的临时文件已删 |
| `memo_bookmark_later` | 用斜杠命令各存一条备忘、网址、稍后读 | 三个列表里各有一条；网址重复时提示已收藏 |
| `sensitive_hold_and_release` | 贴含 `VALID_ID` 的文字 | 提示被拦下；后台“待处理”里出现；点“打码后处理”后入库，`self.llm.sent()` 里没有号码 |
| `edit_body_and_versions`（WP2） | 打开一篇，改正文保存两次；展开“历史版本”；点旧版；恢复 | 列出两个时间；旧版内容正确；恢复后编辑框里是旧内容，保存后又多一版 |
| `reminder_create_and_done` | 建一条“明天 9 点”的提醒；标完成 | 列表里时间正确；完成后消失 |
| `vault_setup_unlock_view` | 建保险箱、存一条、锁定、解锁、查看 | 状态库里只有密文（不含明文字符串）；查看窗口到时自动关闭后页面仍可操作 |
| `mini_mode`（WP3） | 打开 `/?mini=1` | 只有输入框和结果区，光标在输入框里；能搜索、能用斜杠命令；窗口重新得到焦点时输入框全选；空输入框按 Esc 调了 `window.close()`（Chromium 不让关就记进“没验证的”，不为此加权限） |
| `mobile_no_horizontal_scroll` | 视口 390×844 走一遍主页和后台 | `document.documentElement.scrollWidth <= clientWidth` |

`admin.js`（`AdminE2E`）

| 用例 | 期望 |
|---|---|
| `every_tab_renders` | 逐个点后台的每个标签页，都有内容或空态文字，没有控制台错误 |
| `review_approve_with_category` | 待确认的文档改分类并通过，文件移到 `raw_mds/<分类>/` |
| `tokens_create_revoke` | 新建令牌只显示一次；吊销后用它请求得到 401 |
| `tags_page`（WP6） | 见 3.6 的 `TagsPageTest` |
| `category_suggestions`（WP6） | 见 3.6 的 `suggestions_accept_dismiss` |
| `empty_states` | 空库时每页显示空态说明，而不是空白或“undefined” |
| `screenshots_light_dark` | 主页和后台每页亮色、暗色各截一张存到 `tests/e2e/_out/`，供人和 `design/` 的样稿对比。这条只生成图，不做像素比对 |

### 2.5 扩展怎么加载

扩展只能在**持久化上下文**里加载，且要用带界面的 Chromium（无头模式用 `--headless=new`）：

```js
// ext 由 tests/test_e2e.py 的 build_test_extension(tmp) 生成：复制 dist/kb-extension-chromium/（或 extension/），改清单
const ctx = await chromium.launchPersistentContext(profileDir, {
  headless: false,
  args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--headless=new']});
const sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker');
const extId = sw.url().split('/')[2];
```

- `build_test_extension` 在清单副本里加 `"host_permissions": ["http://127.0.0.1/*"]`：自动化点不了浏览器的权限弹窗（`docs/07-EXTENSION.md` 第 7 节）。只改测试副本，不改发布的清单。
- 配置地址和令牌：打开 `chrome-extension://<ext_id>/options.html`，填表单并保存（顺带测了设置页）；或者 `sw.evaluate("chrome.storage.local.set({...})")`。
- 弹窗：浏览器工具栏点不到。先开目标页，取它的标签页 ID（`sw.evaluate("chrome.tabs.query({url: …})")`），再开 `chrome-extension://<ext_id>/popup.html?tab=<ID>`。
- 右键菜单点不到：`background.js` 把每个菜单项的处理写成可单独调用的 `handleMenu(id, info, tab)`，测试里 `sw.evaluate("handleMenu('kb-image', {...}, tab)")`。
- 快捷键：`chrome.commands` 的按键在自动化里不可靠，同样直接调用处理函数（`handleCommand('open-input')`），再断言出现了新窗口。真实按键属于手工验收（第 5 节）。
- 目标页面由 `E2ECase` 的静态服务提供（`tests/e2e/pages/`），都是 `http://127.0.0.1:<端口>/…`。

### 2.6 扩展的流程清单

`extension.js`（`ExtensionE2E`），编号对应 `docs/07-EXTENSION.md` 第 7 节。

| 用例 | 对应 | 步骤 | 期望 |
|---|---|---|---|
| `not_configured_opens_options` | E9 | 不配置，触发保存 | 打开了设置页 |
| `options_save_and_test` | — | 填地址和令牌，点“保存并测试” | 显示连接成功；填错令牌显示原因 |
| `save_page` | E1 的流程部分 | 开 `article.html`，弹窗点“保存” | 弹窗显示成功；库里多一篇，`source_url` 是页面地址；请求体带 `code_normalized: true` |
| `save_selection` | E6 | 用 `page.evaluate` 选中含一个代码块的一段，调用保存选中 | 存成节选（`excerpt: true`）；代码块完整；来源是页面地址 |
| `save_selection_inside_code` | E7 | 选区完全在一个 `<pre>` 里 | 节选只有一个代码块，语言正确 |
| `save_as_link` | E2 | 弹窗切到“网址”保存 | 当场显示“已收藏”；`_links` 文档多一行；等后台任务完成后这一行下面有“简介：测试简介”；没有正文文档 |
| `save_as_link_twice` | E3 | 再存一次 | 提示已经收藏过，行数不变 |
| `save_image_same_origin` | E4 | `handleMenu` 存 `image.html` 里的图 | 上传了图片；`Options.origin_url`、`origin_title` 是页面的。假模型没有视觉能力，文档会停在“需要视觉模型”，断言只看提交的字段和状态库 `meta.pending_origin` 里记下的来源页面 |
| `save_image_cross_origin_fallback` | E5 | 图片在另一个端口且不带 CORS 头 | 扩展改为把图片地址交给中心机；失败时角标有原因 |
| `readonly_token` | E10 | 用只读令牌配置 | 弹窗提示不能保存，按钮禁用 |
| `open_input_window` | E8 | `handleCommand` 两次 | 第一次出现一个小窗口，地址是 `<中心机>/?mini=1`；第二次聚焦同一个窗口，不新开 |
| `vault_from_extension` | E12 | 在扩展里解锁保险箱、存一条、查看 | 流程和 0.3 一致；密钥在 `storage.session` |

T10 实现后的实际情况（用例名以 `tests/test_e2e.py` 的 `ExtensionE2E` 为准，共 15 项；`open_input_window` 归 T11）：

- `extension.js` 一次跑一个用例，任务文件里的 `case` 决定走哪条路：`not_configured_opens_options`、`options_save_and_test`、`menu`（调 `handleMenu`，`menu` 字段是菜单编号）、`save_as_link`、`popup_article`、`readonly_token`、`vault_from_extension`。Python 这边一边等脚本、一边替队列线程执行任务，并记下每个任务的类型和参数。
- `save_page`、`save_selection`、`save_selection_inside_code` 走的是 `handleMenu`（`kb-page`、`kb-selection`），不是弹窗；弹窗存文章由 `ExtPopupE2E` 和 `test_popup_article_selection_preview_and_later` 覆盖。只有两行代码的节选会因为“正文过短”停在待确认，这一条断言的是琥珀色角标和节选内容。
- `save_as_link` 和 `save_as_link_twice` 合成了一条 `test_save_as_link`：弹窗存一次（带主题）、同一主题再存一次提示已经收藏过、右键“只收藏此页面的网址”存进“未分组”一次、再存一次提示已经收藏过。另有 `test_link_only_menu_uses_link_text`（设置里关掉“生成简介和标签”时不排任务，标题取链接文字）。
- 图片：测试里给了视觉模型（`vision_model = "mock-vision"`，`LLM.transcribe_image` 打桩），所以图片能真的入库，断言看文档头部和条目详情里的 `origin_url`、`origin_title`，不是表里写的 `meta.pending_origin`（那条路径在 `tests/test_linkinfo.py` 里测）。跨域的图片不是放在另一个端口上，而是把脚本发出的请求掐掉（Playwright 的 `route.fulfill` 会自动补上允许跨域的响应头）；中心机去抓这一步用 `kb.fetch.fetch` 打桩，一条成功、一条 403。另有一条没有后缀的图片地址按类型补 `.png`。
- `vault_from_extension` 比表里多：恢复码四位一组、Esc 跳不过、主密码错的提示、用恢复码重设、中心机返回的公钥被换掉之后那条关不掉的警告；最后在服务器的数据目录里搜不到明文。

`ext_code.js`（`ExtCodeE2E`）：样本驱动，规格在 04 的 3.12，这里只写执行方式。对 `tests/samples/code/*/index.json` 里每个 `extension` 不为 `false` 的样本（Python 这边一个样本一个 `subTest`）：

1. `tests/test_e2e.py` 把全部样本写成一个任务文件 `[{name, url, html, setup?}]`，调 `node tests/e2e/ext_code.js <任务.json> <结果.json>`（一次启动浏览器跑完全部页面）。
2. 脚本对每个任务：`page.route("**/*", …)` 把主页面的请求用 `route.fulfill` 返回任务里的 HTML，其余一律 `route.abort()`。样本因此在它真实的域名下打开，站点规则能匹配；同时不会真的联网。有 `setup` 的先在页面里执行（用来选中一段文字）。
3. `page.evaluate(KB.capture)`：`KB` 是 `tests/e2e/lib.js` 的 `loadKB()` 从 `extension/lib.js` 读出来的；函数被序列化后送进页面，和扩展里的 `chrome.scripting.executeScript` 一样，所以它引用了函数外面的变量就会在这里报错。
4. `tests/test_e2e.py` 读结果，`conv = convert.html_to_markdown(html, url, normalized=True)`（不带这个参数的话 `pre[data-kb-code]` 会被当成普通 `pre` 重新走服务器的规则，测不到扩展这条路），取出围栏代码块，和 `.expected.json` 比（个数、顺序、语言、逐字符）。
5. 每个页面都检查：`KB.capture()` 之后实时页面里没有 `data-kb-code-id`，`document.documentElement.outerHTML` 和执行前逐字符相同；返回的 `html`、`selectionHtml` 里也没有这个临时属性。

`ExtCodeE2E` 的用例（T4 已实现）：

| 用例 | 内容 |
|---|---|
| `test_samples` | 全部站点样本（`extension` 不为 `false` 的），扩展路径上逐字符等于期望 |
| `test_generic_structures` | Prism 行号、Rouge 行号表格、每行一个标签、`<br>` 换行、导航栏里的不动、向上提升：扩展的结果等于服务器直接解析原页面的结果 |
| `test_browser_only_rules` | 只有浏览器知道的：样式里设了不可选中的行号、整段代码被设成不可选中、靠 `display: block` 分行、隐藏的元素、靠 `white-space: pre` 保留换行 |
| `test_text_fidelity` | 尖括号、`&`、反引号、制表符、开头的空行、行内尾部空格经过“浏览器序列化 → 服务器解析”一个字符不变 |
| `test_selection` | 选区落在一个代码块里、整个包住一个代码块、两端各切到一个代码块；不管选没选，整页那份相同 |
| `test_flag_is_required` | 不带标记时 `pre[data-kb-code]` 按普通 `pre` 处理 |

后来又加了 `test_names_that_only_look_like_a_sidebar`、`test_codemirror6_drawn_in_part`、`test_github_file_page`。

`ext_popup.js`（`ExtPopupE2E`，T4 加的，规格里原来没有）：把扩展目录复制一份、清单里加上主机权限，真的装进 Chromium（`launchPersistentContext`，`channel: "chromium"`），在设置里写入中心机地址和令牌，打开样本页，再打开 `popup.html?tab=<标签页号>` 点“保存”。Python 这边起着真的服务并替队列线程做任务，检查：队列收到的参数里 `code_normalized` 为真、库里那篇的代码块逐字符等于期望。两个用例：整页（CSDN 样本）、选中代码块里的一段。右键菜单那条路（`background.js`）Playwright 点不到，只有一条静态检查（`ExtensionRules.test_extension_sends_the_flag`）。

---

## 3. 各工作包的测试清单〔0.4、0.5 写的，已实现〕

> 这一节是动手之前写的清单，用例名是当时建议的名字。测试都已写了并通过，实际的类名有几处不同，以 `tests/` 为准：`tests/test_codeblocks.py` 里 `NormalizeTest` 这一组实际是 `Structures`、`Sites`，`LangTest` 是 `Languages`，`ThawTest` 是 `Thaw` 和 `Fences`（`SplitBlocksTest` 的用例也在 `Fences` 里），`RecallRetryTest` 是 `Convert`，`looks_like_code` 的正反例在 `LooksLikeCode`（不在 `CodeRangesTest`）；`tests/test_layers.py` 里 `LayersTest` 是 `ExtractLayerTest`，`VersionsTest`、`VersionsApiTest` 在 `tests/test_versions.py`；3.3 里服务器接收扩展新字段的几条分在 `tests/test_codeblocks.py` 的 `ExtensionRules`、`tests/test_audit.py` 和 `tests/test_linkinfo.py` 的 `ImageOriginTest`；3.4 的 `MergeTest`、`CheckTest`、`TagsCliTest`、`TagsApiTest` 在 `tests/test_tags_manage.py`，`CategorySuggestionTest` 在 `tests/test_tags_suggest.py`；`TagsPageTest` 合在 `tests/test_e2e.py` 的 `AdminE2E` 里。用例名也有不少不同。标了“需要 `qmd`”的几条，实现时同步那一步把 `qmd` 当成没装、只跑流程卡工具，不会跳过；没有叫 `find_by_link_tag` 的用例。

约定：没写基类的都继承 `KBCase`；“入库”指 `pipeline.process_source`；模型的行为用 1.3 的触发词控制。每个工作包的用例在实现之前先写好并确认是红的。

### 3.1 WP1 代码块保真

新文件 `tests/test_codeblocks.py`。样本的目录、文件格式、怎么存、期望值怎么来，都在 04 的 3.12，这里不重复。

**`NormalizeTest`**（纯函数，不建库）：每条给一小段 HTML，调用 `codeblocks.freeze(html, url)`，断言 `blocks[i].text` 逐字符等于期望。结构的定义见 04 的 3.3、3.4。

| 用例 | 输入的结构 | 期望 |
|---|---|---|
| `plain_pre_code` | `<pre><code class="language-python">` 多行 | 原样；语言 `python` |
| `pre_leading_newline` | `<pre>` 后紧跟一个换行 | 开头那个换行不算内容（HTML 的规定），其余不动 |
| `span_per_line` | 每行一个 `<span class="line">`，行间没有换行符 | 行数对；不拼成一行 |
| `br_newlines` | `<pre>` 里用 `<br>` 换行 | 每个 `<br>` 一个换行；不产生空行 |
| `div_per_line` | 每行一个 `<div>` | 同上 |
| `blank_lines_kept` | 代码里有连续两个空行 | 空行数不变 |
| `trailing_spaces_kept` | 某行行尾两个空格 | 保留 |
| `tabs_kept` | 制表符缩进 | 仍是制表符 |
| `nbsp_to_space` | 缩进用 `&nbsp;` | 变成普通空格（U+0020），不是 U+00A0 |
| `entities` | `&lt; &gt; &amp; &quot;` | 还原成字符；不二次转义 |
| `gutter_table` | 行号和代码各占一格的表格 | 只留代码格；不产生 Markdown 表格 |
| `hljs_ln` | `hljs-ln` 逐行表格 | 行号去掉，行顺序对 |
| `line_number_spans` | 行内带 `class` 含 `line-number`、`lineno` 的元素 | 去掉 |
| `copy_button_removed` | 代码容器里有“复制”按钮和语言标签条 | 文本里没有“复制”“Copy”和语言名 |
| `nested_pre_code_once` | `pre > code` | 只算一个块 |
| `inline_code_untouched` | 段落里的 `<code>` | 不冻结，仍是行内代码 |
| `chinese_comment` | 含中文注释 | 不变 |
| `data_kb_code_wins` | `<pre data-kb-code data-lang="go">`，带 `code_normalized`；再不带试一次 | 带时直接取文本，不再套站点规则，语言 `go`；不带时按普通 `pre` 重新归一化 |
| `no_lxml` | 用 `mock.patch.dict(sys.modules, {"lxml": None})` | `freeze` 原样返回 HTML、空列表；转换结果的 `notes` 里有“未安装 lxml，跳过了代码块归一化，代码的换行和缩进可能不准” |

**`LangTest`**：`codeblocks.detect_lang(text)`（规则判断）和 `codeblocks.detect_language(text, hints)`（先看页面提示再用规则）。04 的 3.5 那张表里**每条规则一个正例一个反例**，用表驱动写（`for text, want in CASES: with self.subTest(text[:20])`）。必须有的几条：

| 类型 | 输入 | 期望 |
|---|---|---|
| 类名提示 | `hints=["language-js"]`、`["lang-py"]`、`["hljs", "typescript"]`、`["brush:", "bash"]` | 归一成 `javascript`、`python`、`typescript`、`bash` |
| 别名归一 | `sh`、`shell`、`zsh`、`yml`、`golang`、`c++` | 按 04 的别名表 |
| 提示无效 | `["hljs"]`、`["language-plaintext"]`、`["language-none"]` | 当作没有提示，走内容规则 |
| 内容：shebang | `#!/usr/bin/env python3\n…` | `python` |
| 内容：JSON | `{"a": 1, "b": [true]}` | `json`；反例 `{a: 1}`（不是合法 JSON）不是 `json` |
| 内容：shell | 每行以 `$ ` 开头；或 `sudo apt install …` | `bash`；反例：一句以“$”开头的价格说明不是 |
| 内容：SQL | `SELECT a FROM t WHERE …;` | `sql`；反例：英文句子里有单词 select 不是 |
| 内容：HTML | 以 `<!DOCTYPE html>` 或成对标签开头 | `html` |
| 内容：Dockerfile | `FROM python:3.12\nRUN …` | `dockerfile` |
| 内容：YAML、TOML、diff | 各一段 | 对应名字 |
| 判断不出 | 两行伪代码 | `""`（宁可不标，不乱标） |

**`ThawTest`**：`codeblocks.thaw(markdown, blocks)` 和围栏生成。

| 用例 | 输入 | 期望 |
|---|---|---|
| `standalone_line` | 占位符独占一行 | 换成围栏块，前后各一个空行 |
| `inside_list` | 占位符和列表项文字在同一行（`- 步骤一 KBCODEBLOCK0000X`） | 这一行在占位符处断开：列表项留下文字，围栏顶格、前后各一个空行；代码内容不变 |
| `inside_quote` | 占位符在 `> ` 引用里 | 围栏顶格，不带 `> `；只剩引用符号的那半行丢掉；取出后内容不变 |
| `inside_table_cell` | 占位符在表格单元格里 | 按 04 的 3.6 处理（移到表格之后），表格不坏 |
| `duplicate_placeholder` | 同一个占位符出现两次 | 只换第一次，第二次删掉 |
| `missing_placeholder` | 少一个占位符 | 这个块追加到文末“未能定位的代码块”一节；`notes` 记一条 |
| `escaped_placeholder` | 提取器把占位符写成了带反斜杠或加粗的样子 | 仍能认出 |
| `fence_longer_than_content` | 代码里有一行三个反引号 | 围栏用四个；代码里有四个则用五个 |
| `tilde_content` | 代码里有 `~~~` | 不受影响（围栏用反引号） |
| `lang_on_fence` | 语言 `python` | 开围栏是三个反引号加 `python` |

**`RecallRetryTest`**：`convert.html_to_markdown` 的整条路径。

| 用例 | 输入 | 期望 |
|---|---|---|
| `dropped_by_precision_is_recovered` | 构造一个会被 `favor_precision` 丢掉占位符的页面（代码块放在很短的 `<aside>` 或链接密集的区块里） | 用偏召回的参数重提一次后占位符回来，位置正确 |
| `still_missing_goes_to_tail` | `mock.patch` 让提取器两次都丢掉 | 代码块在文末那一节，逐字符一致 |
| `underscore_not_unescaped_in_code` | 代码里有 `a\_b` | 保持 `a\_b`；正文里的 `\_` 仍被还原 |
| `wechat_path` | 公众号结构的最小页面 | 走 `wechat_to_markdown`，同样冻结和还原 |

**`SplitBlocksTest`**：04 的 3.9。

| 用例 | 输入 | 期望 |
|---|---|---|
| `nested_fence` | 四个反引号的围栏里有三个反引号的行 | 整个是一段（【现有问题 1】的回归用例；现在的代码会切成三段） |
| `tilde_and_backtick_do_not_close_each_other` | `~~~` 开的围栏里有一行三个反引号 | 不结束 |
| `unclosed_fence` | 只有开没有关 | 到文末都算代码；不抛异常 |
| `indented_fence_in_list` | 列表里缩进的围栏 | 认得出 |

**`FreezeCheckTest`**（建库，入库）：04 的 3.8。

| 用例 | 输入 | 期望 |
|---|---|---|
| `model_cannot_drop_code` | 文档里一个代码块含 `DROP-ME` | 入库后代码块还在 |
| `model_cannot_mark_code_suspicious` | 代码块含 `MODEL-ONLY-INJECT` | 没有被包上可疑标记（【现有问题 2】）；规则命中的情况按 04 的 3.8 |
| `frontmatter_has_code_fields` | 两个代码块的文档 | `code_blocks: 2`；`code_sha256` 等于按 04 的 3.6 重算的值（`codeblocks.combined_sha(codeblocks.hashes(正文))`：只算代码文本，不含围栏行） |
| `verification_failure_falls_back` | `mock.patch` 让核对函数在第一次返回不一致 | 文档用未清洗的版本（“版权所有”段还在）；原因里有“代码块校验未通过，已退回未清洗版本”；代码块逐字符一致 |
| `approve_keeps_code` | 进待确认的含代码文档，`approve_item` | 通过后代码块不变 |

**`CodeRangesTest`**：04 的 3.10。先是 `looks_like_code(lines)` 的纯函数正反例（阈值的定义在 04，这里固定行为）：

| 输入 | 期望 |
|---|---|
| 六行 Python（有缩进、冒号、括号） | 真 |
| 四行 shell 命令 | 真 |
| 三行 JSON | 真 |
| 三段中文正文 | 假 |
| 一个 Markdown 列表 | 假 |
| 一段英文散文里夹一个行内命令 | 假 |
| 只有一行 | 按 04 的最小行数规则 |

再是入库：

| 用例 | 输入 | 期望 |
|---|---|---|
| `real_code_is_wrapped` | 提取器没认出来的代码：`CODE-RANGE-BEGIN` 起的三段像代码的文字到 `CODE-RANGE-END` | 合并成一个围栏块；块里的字符和原来各段连起来完全一样（包括段间空行）；`code_blocks` 加一 |
| `prose_is_rejected` | 模型把三段正文标成代码 | 不采纳，正文不变 |
| `range_overlapping_fence_ignored` | 区间和已有围栏块重叠 | 不采纳 |
| `invalid_range_ignored` | `start > end`、编号越界、不是整数 | 不采纳，不抛异常 |
| `ranges_ignored_after_verification_failure` | 同时触发校验失败 | 不采纳 `code_ranges` |

**`SamplesTest`**：遍历 `tests/samples/code/`。执行方式照 04 的 3.12 那段代码：转换一遍比对，再入库一遍比对。另外两条元测试：

- `test_every_site_has_samples`：七个站点目录都在，`index.json` 里的每一项都有对应的 `.html` 和 `.expected.json`，`kind` 是 `raw` 或 `rendered`，`origin` 是 `real` 或 `handwritten`。真实样本（`real`）每种结构要原始页和渲染后各一份；手写的每种结构一份、`kind` 写它模仿的那种。`generic/` 目录可有可无，不在这条检查里。
- “站点规则和扩展里的那份一致”（`test_extension_rules_in_sync`：`extension/lib.js` 两个标记之间的内容等于 `codeblocks.rules_json()` 的输出，04 的 3.11）不在这个任务里：`rules_json()` 和标记到 T4 才有，这条用例归 T4。

**规则确实在起作用的证明**（验收时手工做一次，不进自动化）：把 `SITE_RULES` 里任意一个站点的规则注释掉，对应站点的样本应该变红。全绿说明样本没覆盖到那条规则。做一条规则就够，在提交说明里写明是哪一条。后来做成了自动化：`SamplesTest.test_each_site_rule_matters` 逐条去掉站点规则，断言变红的正好是那个站点的样本。

扩展端：第 2.6 节的 `ext_code.js`。

### 3.2 WP2 四层落盘和版本

新文件 `tests/test_layers.py`。规格在 04 第 4 节和 `docs/03-DATA-MODEL.md`。

| 类 | 用例 | 输入 | 期望 |
|---|---|---|---|
| `LayersTest` | `all_layers_exist_after_ingest` | 用 `prefetched` 入库一个 HTML 页面 | `sources/<sha16>.html`、`sources/<sha16>.extract.md`、`raw_mds/…md` 都在；frontmatter 的 `source_file`、`extract_file` 指向它们；同步后 `rag_ready_mds/` 里也有 |
| | `extract_is_converter_output` | 同上，页面里有“版权所有”段 | 抽取文件里有这段（未清洗），清洁正文里没有 |
| | `extract_not_rewritten` | 同一来源不变再处理一次（`--force`） | 抽取文件的 `mtime` 和内容不变 |
| | `changed_source_gets_new_extract` | 来源内容变了再处理 | 新的 `<sha16>` 一对文件；旧的一对还在；`previous_versions` 有记录 |
| | `redacted_doc_layers` | 含 `VALID_ID` 的文档选“打码” | 按 04 的 4.2：抽取层的处理和私密目录的规则；外部可见的任何一层都没有原号码 |
| | `private_layers_stay_private` | 私密文档（配一个本地模型） | 各层都在私密位置；`kb publish` 的导出里没有它的任何一层 |
| | `purge_removes_extract` | `remove_item(purge=True)` | 原件和抽取文件都删了 |
| | `cleanup_keeps_extract` | `kb cleanup` | `sources/` 下的原件和 `.extract.md` 都不动（`kb cleanup` 本来就不碰 `sources/`） |
| | `backup_includes_extract_and_versions` | 备份再恢复到新目录 | 抽取文件和 `versions/` 都回来了 |
| | `memo_and_link_have_no_source` | 存备忘、网址 | 没有原件和抽取文件；`kb doctor` 不为此报错 |
| `AtomicWriteTest` | `no_partial_file_on_crash` | `mock.patch("os.replace", side_effect=OSError)` 调用 `pipeline.write_atomic`（T5 起接受 `str` 或 `bytes` 并 `fsync`，`atomic_write` 是它的别名） | 目标文件保持旧内容；目录里没有留下临时文件 |
| | `truncated_source_is_repaired` | 先放一个长度不对的 `sources/<sha16>.html`，再入库同一内容 | 原件被重写，哈希对得上（【现有问题 5】） |
| | `edit_and_memo_use_atomic_write` | 对 `manage.edit_item`、`quick.save_memo`、`quick.save_links`、`pipeline._hold_sensitive` 各做一次同样的注入 | 原文件不坏 |
| `VersionsTest` | `edit_body_saves_old_version` | `edit_item(body=…)` 两次 | `versions/<id>/` 下两个文件，名字是 UTC 时间 `YYYYMMDD-HHMMSS.md`；内容分别是改之前的全文；`revisions: 2` |
| | `same_second_edits_do_not_collide` | 同一秒内改两次（`mock.patch` 固定时间） | 两个版本都在（按 04 的 4.3 的重名规则） |
| | `keeps_last_10` | 改 11 次 | 剩 10 个，最旧的那个没了 |
| | `metadata_only_edit_makes_no_version` | 只改标题或标签 | `versions/` 不变 |
| | `unchanged_body_makes_no_version` | `body` 和现在相同 | 不产生版本 |
| | `refresh_does_not_use_versions` | 网页内容变了，`refresh.check_one` | 走 `previous_versions`；`versions/` 不变 |
| | `refresh_keeps_user_edited_body` | 先手改正文，再让网页更新 | 按 04 的 4.3：手改的那一版进了 `versions/`，可以找回（【现有问题 6】后半） |
| | `remove_deletes_versions` | `remove_item`（不带 `purge`） | `versions/<id>/` 整个删掉；原件还在（原件只有 `purge` 才删，04 的 4.3） |
| | `versions_not_in_mirror` | `kb publish` | 导出里没有 `versions/` |
| `VersionsApiTest(ServerCase)` | `list_and_get` | `GET /v1/items/<id>/versions`、`…/versions/<ts>` | 列出时间；取到全文；只读令牌 403；私密文档要求 `allow_private`；`<ts>` 里带 `..` 返回 400；`GET /v1/items/<id>` 里旧原件记录的字段名是 `previous_sources` |
| `DoctorLayersTest` | `healthy_library_passes` | 入库三篇后 `doctor.check_layers` | 没有问题 |
| | `missing_source` / `missing_extract` | 各删一个文件 | 报出是哪一篇、缺哪一层 |
| | `source_hash_mismatch` | 往原件末尾加一个字节 | 报出哈希不符 |
| | `code_hash_mismatch` | 直接改 `raw_mds` 里一个代码块的一个字符 | 报出代码块哈希不符 |
| | `extract_lacks_code_block` | 直接删掉抽取文件里的一个代码块 | 报出清洁正文里有抽取层没有的代码块 |
| | `rag_copy_out_of_date` | 改 `raw_mds` 正文后不同步 | 报出流程卡文件里的原文和清洁正文不一致，提示运行 `kb sync` |
| | `samples_at_most_50` | 造 60 篇 | 默认只查最近更新的 50 篇，输出里说明是抽查；`kb doctor --layers` 查全部 60 篇 |

### 3.3 WP3 浏览器扩展

自动化部分是第 2.6 节的 `extension.js`、`ext_code.js`（由 `tests/test_e2e.py` 调起）。不需要浏览器的部分放 `tests/test_extension_build.py`：

| 用例 | 期望 |
|---|---|
| `manifest_is_generated` | `extension/manifest.json` 等于 `manifest.base.json` 和 `manifest.chromium.json` 合并的结果 |
| `build_makes_two_packages` | 在临时目录跑 `scripts/build_extension.py`：得到 `kb-extension-chromium/`、`kb-extension-firefox/` 和两个压缩包；两边的 `.js`、`.html`、`.css` 文件逐字节相同，只有清单不同 |
| `firefox_manifest_shape` | 有 `browser_specific_settings.gecko.id`；`background.scripts` 是 `["lib.js", "background.js"]`；没有 `service_worker`；命令里没有 `global` |
| `no_browser_sniffing` | `extension/*.js` 里没有 `navigator.userAgent` |
| `no_new_permissions` | 两份清单的 `permissions` 等于 `docs/07-EXTENSION.md` 第 6 节那张表 |
| `versions_agree` | 两个包的清单和 `manifest.base.json` 是同一个版本号，号码在测试里写定（0.4.0 时是 `0.3.0`） |
| （实现时加的）`merge_rules`、`build_is_repeatable`、`chromium_manifest_shape`、`commands`、`referenced_files_exist` | 合并规则（`null` 删键、不改入参）；同样的源码打出逐字节相同的压缩包；Chromium 清单的形状；三个命令和默认键；清单和页面引用的文件都在包里 |
| `web_ext_lint`（`npx --no-install web-ext --version` 成功时才跑，否则跳过；跳过了要在发版说明里写“web-ext lint 未运行”） | `npx --no-install web-ext lint -s dist/kb-extension-firefox` 没有错误 |

服务器端接收扩展新字段的用例（`tests/test_server.py` 或新文件，继承 `ServerCase`）：

| 用例 | 请求 | 期望 |
|---|---|---|
| `code_normalized_is_honored` | `/v1/add` 带 `html`（里面有 `<pre data-kb-code data-lang="go">`）和 `code_normalized: true` | 代码块原样入库，语言 `go` |
| `data_kb_code_without_flag` | 同样的 HTML，不带这个字段 | 按 `docs/05-API.md` 的规定处理（不信任这个属性，走服务器端规则）；结果仍然正确 |
| `origin_fields_only_for_images` | 上传图片带 `origin_url`、`origin_title`；上传文本也带 | 图片的记录里有；文本的没有 |
| `origin_url_must_be_http` | `origin_url: "javascript:…"` | 忽略，不报错 |

### 3.4 WP4 标签治理

新文件 `tests/test_tags.py`。规格在 04 第 6 节。

**`NormKeyTest`、`NormalizeTest`**（纯函数；索引用几篇入库的文档或直接构造）

| 用例 | 输入 | 期望 |
|---|---|---|
| `norm_key_basics` | `Kubernetes`、`kubernetes `、`KUBERNETES`、`Ｋubernetes`（全角） | 键相同 |
| `norm_key_keeps_plus_and_hash` | `C`、`C++`、`C#` | 三个键互不相同 |
| `norm_key_punct` | `Node.js`、`nodejs`、`node-js`、`Node JS` | 键相同 |
| `cleanup` | `"#docker"`、`" “标签” "`、`""`、41 个字符的串 | `docker` 对齐后的写法；去掉引号；空串丢弃；41 个字符的：模型给的丢弃，用户输入的截到 40 |
| `stopwords_only_for_model` | `["教程", "Docker"]`，`from_model` 真和假各一次 | 真：只剩 `Docker`；假：两个都在 |
| `category_name_dropped` | 模型给了和分类同名的标签 `dev` | 丢弃 |
| `builtin_alias` | `k8s`、`K8S`、`golang`、`postgres` | `Kubernetes`、`Kubernetes`、`Go`、`PostgreSQL` |
| `config_alias_wins` | `[tags.aliases] "es" = "ECMAScript"` | `es` → `ECMAScript`（盖过内置的 Elasticsearch） |
| `merge_alias_between` | 合并记下 `pg → Postgres 数据库`，内置是 `PostgreSQL` | 用合并记下的；配置里再写一条则用配置的 |
| `existing_spelling_wins` | 库里已有 `FastAPI`，模型给 `fastapi` | `FastAPI` |
| `dedupe_and_limit` | 模型给 9 个，其中两对同义 | 去重后最多 6 个，顺序是先出现的在前 |
| `fewer_than_three_is_ok` | 模型给 1 个 | 就 1 个，不报错 |
| `alias_cycle_is_config_error` | `a = "b"`、`b = "a"` | 加载配置时报错，指出这两项 |
| `alias_chain_resolved` | `a = "b"`、`b = "C"` | `a` → `C` |

**`IndexTest`**

| 用例 | 期望 |
|---|---|
| `counts_and_spelling` | 三篇分别用 `Docker`、`Docker`、`docker`：一个标签，次数 3，展示写法 `Docker` |
| `excludes_review_links_collections` | 待确认的草稿、`_links`、`_collections` 的标签不进索引；`_memo` 的进 |
| `cache_file_written_and_reused` | 第一次后有 `.kb/tags.json`；第二次调用时 `mock.patch` 住读 frontmatter 的函数，断言一次都没调用 |
| `cache_sees_edit_remove_move` | 改一篇的标签、删一篇、移一篇，再 `load_index`：次数随之变化 |
| `corrupt_cache_rebuilds` | 把缓存文件写成乱码：不报错，结果正确 |

**`CandidatesTest`**

| 用例 | 输入 | 期望 |
|---|---|---|
| `all_when_few` | 库里 12 个标签 | 12 个都给 |
| `literal_hit_ranks_first` | 库里 60 个标签，新文档正文里有 `Redis` | `Redis` 在前 30 个里，且排在没命中的常用标签前面 |
| `alias_hit` | 库里有 `Kubernetes`，正文只写了 `k8s` | 候选里有 `Kubernetes` |
| `ascii_word_boundary` | 库里有 `Go`，正文只有 `google` | `Go` 不因此算命中 |
| `fill_with_most_used` | 只命中 3 个 | 总数仍是 40，其余按使用次数从高到低 |
| `limit_from_config` | `[tags] max_candidates = 10` | 最多 10 个 |
| `deterministic` | 调用两次 | 顺序相同 |
| `external_hides_private_tags` | 一个标签只出现在私密文档上；`external=True` | 候选里没有它；`external=False` 时有 |

**`PromptTest`**（入库，看 `self.llm.requests`）

| 用例 | 期望 |
|---|---|
| `candidates_in_prompt` | 先入库一篇带 `TAGS=Kubernetes,Docker` 的；再入库一篇：第二次 `analyze` 请求的 `candidates` 里有这两个 |
| `no_section_when_empty` | 空库入库第一篇：消息里没有【已有标签】一节 |
| `examples_in_prompt` | 先 `edit_item` 改一篇的标签，再入库新文档：`examples` 里有那篇的标题和标签；改过 6 篇时只有最近 5 篇 |
| `private_examples_not_sent_external` | 私密文档被用户改过标签：外部模型的请求里没有它的标题 |
| `mock_keywords_still_present` | 新的 `ANALYZE_SYSTEM` 里仍有“入库编辑”四个字（假模型靠它识别） |

**`ReuseTest`**（总纲验收“同一概念三种写法只留一个”）

| 用例 | 步骤 | 期望 |
|---|---|---|
| `three_spellings_one_tag` | 入库三篇，正文分别带 `TAGS=Kubernetes`、`TAGS=k8s`、`TAGS=K8S`；另一篇 `TAGS=kubernetes` | 四篇的 `tags` 里都是 `Kubernetes`；`kb tags` 只列出一个，次数 4 |
| `user_alias_for_chinese` | 配置 `"容器编排" = "Kubernetes"`，入库 `TAGS=容器编排` | `Kubernetes` |
| `user_tags_go_first` | `Options(tags=["我的标签"])`，模型给 6 个 | 用户的在最前；总数不超过 10；`user_tags` 里记了它 |

**`UserTagsTest`**（总纲验收“手动改的标签重新处理后还在”）

| 用例 | 步骤 | 期望 |
|---|---|---|
| `edit_sets_tags_by_user` | `edit_item(tags=[…])` | frontmatter 有 `tags_by: user` 和 `tags_at`（当天日期） |
| `edit_same_tags_does_not_set` | 传入和原来一样的标签 | 不设 |
| `reprocess_keeps_user_tags_exactly` | 改标签后 `process_source(force=True)`，模型这次给别的标签 | `tags` 和改完时完全一样，顺序也一样 |
| `reprocess_adds_new_topic` | 同上，但这次带一个新的清单主题 | 原标签在前，新主题追加在后 |
| `reprocess_without_user_edit_recomputes` | 没改过标签，重新处理，模型给不同的标签 | 用新的；入库时用户给的标签（`user_tags`）仍在 |
| `refresh_does_not_accumulate` | 网页更新三次，模型每次给不同的标签 | 标签数不随次数增长（【现有问题 6】前半） |
| `merge_keeps_tags_by` | 用户改过标签的文档被合并波及 | 标签换了，`tags_by` 和 `tags_at` 没变（合并不算手动改；原来没有标记的文档合并后也没有） |

现有的 `WebRefreshTest.changed_page_is_reprocessed_keeping_user_choices` 必须继续通过。

**`MergeTest`**

| 用例 | 步骤 | 期望 |
|---|---|---|
| `rewrites_library_and_review` | 入库两篇带 `k8s`、一篇待确认的带 `k8s`；合并到 `Kubernetes` | 三篇都改了；返回的 `changed` 是 3 |
| `dedupes_when_both_present` | 一篇同时有 `k8s` 和 `Kubernetes` | 合并后只有一个 `Kubernetes`，位置是先出现的那个 |
| `records_alias_for_future` | 合并一个内置表里没有的词（`容器网络` → `CNI`），之后入库 `TAGS=容器网络` | `CNI` |
| `no_alias_chain` | 先 `a → b`，再 `b → c` | 别名表里 `a → c`、`b → c`；入库 `TAGS=a` 得到 `c` |
| `case_only_merge` | 库里 `redis` 和 `Redis` 并存，合并到 `Redis` | 统一成 `Redis` |
| `unknown_source_fails` | 来源标签不存在 | 报错，什么都没改 |
| `into_itself_fails` | 合并到自己 | 报错 |
| `links_and_collections_untouched` | `_links` 文档的标签里有来源词 | 不动 |
| `schedules_sync` | 合并后 | 有一次待执行的同步 |
| `takes_write_lock` | 另一个进程拿着写入锁时运行 `kb tags merge` | 等待或报“另一个 kb 正在写入”，照 `test_write_lock_blocks_second_process` 的写法 |
| `cards_not_regenerated`（需要 `qmd`，否则跳过） | 入库、同步；合并；再同步 | 第二次同步时流程卡工具没有调用模型（看 `self.llm.requests` 里 `other` 的个数没变）；流程卡文件里的标签是新的（【现有问题 17】） |

**`CheckTest`**：`tags.check`。每条造两个标签（各入库几篇），断言在不在 `duplicates` 里、`rule` 是哪条、`confidence` 是哪一档（“确定”= `sure`，“疑似”= `likely`，“可能不是重复”= `unlikely`）。阈值的定义在 04 的 6.7。

| 用例 | 标签对 | 期望 |
|---|---|---|
| `r1_spelling` | `Redis` / `redis `（直接写进 frontmatter，绕过入库时的归一化） | 确定 |
| `r2_alias` | `postgres` / `PostgreSQL`（直接写进 frontmatter，绕过入库时的归一化） | 确定 |
| `r3_plural` | `container` / `containers` | 疑似；`go` / `gos` 不列（太短） |
| `r4_edit_distance` | `Kubernetes` / `Kubernetis`（长度 10，距离 1） | 疑似 |
| `r4_long` | `elasticsearch` / `elastcsearch`（距离 1）、距离 3 的一对 | 前者列，后者不列 |
| `r4_short_not_flagged` | `vue` / `vie`（长度 3） | 不列 |
| `r4_digits_not_flagged` | `python2` / `python3`、`http2` / `http3` | 不列 |
| `r4_cjk` | `机器学习` / `机械学习` | 疑似；两个字的中文词差一个字不列 |
| `r5_initials` | `CI` / `Continuous Integration` | 疑似 |
| `r6_numeronym` | `i18n` / `internationalization`（两个都直接写进 frontmatter） | 疑似 |
| `cooccurrence_downgrades` | `Docker` / `Dockers` 同时出现在 2 篇文档上 | 降为“可能不是重复”，排最后 |
| `direction_prefers_user_then_count` | 一边次数多，另一边是用户改过的文档在用 | 建议合并到用户用的那个；都不是用户改的时合并到次数多的 |
| `singletons` | 一个标签只用了一次，文档 `captured_at` 是 40 天前 | 列出，`suggest` 是最接近的已有标签（没有就是空串）；10 天前的不列；用户改过标签的那篇不列 |
| `not_dup_is_remembered` | `tags.not_dup(cfg, store, a, b)`（接口 `POST /v1/admin/tags/notdup`）把一对标成“不是重复” | 之后的 `check` 不再列出这一对 |
| `check_changes_nothing` | 跑一次 `check` | 所有文档的 `mtime` 不变 |

这是总纲验收“`kb tags check` 能列出人为制造的重复”的自动化形式。`docs/10-WORKPACKAGES.md` T8 说的三组（`k8s`/`Kubernetes`、`postgres`/`PostgreSQL`、`Redis`/`redis `）对应 `r1` 和 `r2`（前两组都是别名），另外再用 `r4` 证明编辑距离也能查出来。

**`CategorySuggestionTest`**

| 用例 | 步骤 | 期望 |
|---|---|---|
| `queued_not_applied` | 入库一篇带 `SUGGEST-CAT=ml` 的 | 文档进待确认，分类 `_unsorted`，原因里有建议的名字；队列里一条 `ml`，次数 1；分类表没变 |
| `counts_accumulate` | 三篇都建议 `ml`（其中一篇写 `ML`） | 一条，次数 3，记了三篇的 ID |
| `existing_category_ignored` | `SUGGEST-CAT=dev` | 不进队列 |
| `invalid_name_ignored` | 名字以 `_` 开头、超过 31 个字符、为空 | 不进队列，不抛异常 |
| `unknown_category_counts_as_suggestion` | 模型在 `category` 里直接填了表里没有的名字 | 进队列 |
| `dismiss_hides` | 忽略 `ml`，再入库一篇建议 `ml` 的 | 列表里不显示（重新出现的条件按 04 的 6.8） |
| `accept_adds_category` | 采纳 `ml`（走现有的 `PUT /v1/admin/settings` 新增分类，和后台“采纳”按钮同一条路） | 分类表里有了 `ml`；队列里这条建议随即去掉；服务器不动文档，待确认里的那几篇例子（最多 5 篇）由调用方逐篇 `approve_item(category="ml")` |

**命令行和接口**（`TagsCliTest` 用 `subprocess` 跑 `python3 -m kb`，或直接调 `__main__.main([...])`；`TagsApiTest(ServerCase)`）

| 用例 | 期望 |
|---|---|
| `tags_list_json` | `kb tags --json` 是合法 JSON，含名字和次数 |
| `tags_check_json` | 两类问题都在 |
| `tags_merge_cli` | `kb tags merge <旧> <旧> --to <新>`：合并生效，输出里有改了几篇 |
| `tags_alias_cli` | `kb tags alias <别名> <标签>`：别名表多一条，现有文档没动 |
| `api_tags_requires_auth` | `GET /v1/tags` 没令牌 401；只读令牌可以；结果里没有只出现在私密文档上的标签，除非令牌带私密权限（没有私密权限的令牌，私密文档不计入标签和次数） |
| `api_alias_admin_only` | `POST /v1/admin/tags/alias {alias, tag}` 可写令牌 403，管理令牌 200；别名表多一条，现有文档没动 |
| `api_merge_admin_only` | `POST /v1/admin/tags/merge` 可写令牌 403，管理令牌 200；请求体和返回按 `docs/05-API.md` |
| `api_check_admin_only` | 同上 |
| `api_suggestions` | 列出、忽略，按 `docs/05-API.md` |
| `agents_md_forbids_merge` | `kb/templates/AGENTS.md` 的禁止清单里有 `kb tags merge`、`kb tags alias`（模板只有这一份） |
| `housekeeping_runs_monthly_check` | 把 `meta.tags_checked_at` 设成 31 天前，调用一次日常维护：`meta.tags_checked_at`、`meta.tags_check` 记了新的体检时间和问题数量，`overview` 的 `tags_check` 里看得到；29 天前则不跑 |

### 3.5 WP5 存为网址的简介和标签、图片来源

新文件 `tests/test_linkinfo.py`。规格在 04 第 7 节；字段名按 `docs/05-API.md`。

| 类 | 用例 | 步骤 | 期望 |
|---|---|---|---|
| `LinkInfoTest` | `summary_and_tags_written` | 存一条网址，带标题、描述、正文摘录；执行后台任务 | 这一行下面有“简介：测试简介”和“标签：…”两行续行；第一行没变 |
| | `saved_immediately` | 只存，不执行任务 | 这一行已经在文件里；此时模型没有收到请求 |
| | `prompt_has_fields_and_candidates` | 库里已有标签 | `link` 请求的文本里有标题、描述、摘录；有【已有标签】 |
| | `excerpt_truncated` | 摘录 5000 字 | 发出去的不超过 1500 字 |
| | `tags_are_normalized` | `TAGS=k8s,教程` | 续行里是 `Kubernetes`；没有“教程” |
| | `no_model_configured` | 配置里去掉模型 | 不排任务；这一行和 0.3 一样；返回里没有错误 |
| | `private_domain_never_external` | `[[privacy.rules]]` 配一个域名，存这个域名下的网址；没有本地模型 | 外部模型一次请求都没收到；没有简介；不报错 |
| | `private_domain_uses_local` | 同上，但配了本地模型（另起一个 `MockLLM`） | 只有本地那个收到请求 |
| | `sensitive_excerpt_not_sent` | 摘录里有 `VALID_ID` | 模型没收到；没有简介；任务结果里有原因 |
| | `model_failure_is_silent` | 标题里带 `MOCK-FAIL` | 没有简介；这一行还在；任务状态不是让用户处理的错误 |
| | `idempotent` | 同一个任务执行两次 | 续行只有一份 |
| | `row_deleted_meanwhile` | 存完后把这一行从文件里删掉，再执行任务 | 不报错，不把行加回来 |
| | `duplicate_url_no_second_call` | 同一网址存两次 | 第二次提示已收藏；模型只被调用一次 |
| | `dedupe_still_works_with_continuation_lines` | 有续行的文档里再存同一网址（带不同的追踪参数） | 仍判为重复 |
| | `url_with_parenthesis` | `https://en.wikipedia.org/wiki/Rust_(programming_language)` 存两次 | 0.4 不修【现有问题 15】：存得进去、不抛异常；定位不到这一行时不生成简介（04 的 7.1） |
| | `doc_tags_aggregate` | 一个主题下存 12 条，标签各不相同 | 文档 `tags` 的第一个是主题名，总数不超过 10 |
| | `cli_reuses_title_fetch` | `mock.patch` 住取标题的函数，让它返回带 `<meta name="description">` 的 HTML；`kb link --describe <网址>`；再不带 `--describe` 存另一个网址 | 只发了一次网页请求；简介生成时用上了描述 |
| | `links_not_in_tag_index` | 网址的标签 | `kb tags` 里不出现 |
| | `find_by_link_tag`（需要 `qmd`） | 搜索续行里的标签词，`--type link` | 能找到这篇网址文档 |
| `LinkApiTest(ServerCase)` | `bookmark_with_page_and_describe` | 按 `docs/05-API.md` 的请求体 | 立即返回成功；返回里有任务号；任务完成后有简介 |
| | `bookmark_without_describe` | 不要求生成简介 | 和 0.3 一样，模型没被调用 |
| | `private_bookmark_still_rejected` | `private: true` | 仍然拒绝；报错文案不再提“请等保险箱功能”（【现有问题 11】） |
| `ImageOriginTest` | `origin_in_frontmatter` | 入库一张图（`mock.patch` 住视觉转写让它返回一段文字），`Options(origin_url=…, origin_title=…)` | frontmatter 有这两个字段；`source_url` 的含义没变 |
| | `origin_in_prompt` | 同上 | `analyze` 请求里有“图片来自网页”那一行 |
| | `origin_private_rule` | `origin_url` 的域名命中隐私规则，没有本地模型 | 外部模型没收到任何请求，状态 `blocked_private` |
| | `origin_in_card`（需要 `qmd`） | 同步 | 流程卡里有“来源页面”一行；`kb find` 的结果里带 `origin_url` |
| | `no_vision_model` | 不配视觉模型 | 和 0.3 一样的失败状态；来源页面记在 `meta.pending_origin` 里，之后重试能用上；成功或删除后这条记录清掉 |
| | `non_image_ignores_origin` | 文本文档带这两个选项 | frontmatter 里没有 |

### 3.6 WP6 界面

界面的验收以 `design/` 下的样稿和 `docs/06-FRONTEND.md` 为准。自动化能做的：

| 位置 | 用例 | 期望 |
|---|---|---|
| `tests/test_e2e.py::TagsPageTest`（脚本 `tests/e2e/admin.js`） | `list_and_filter` | “标签”页列出标签和次数；输入筛选词后只剩匹配的 |
| | `duplicates_merge` | 造 `k8s` / `Kubernetes`；页面显示这一组和建议方向；点“合并”并确认：组消失；文档的标签改了；出现“已合并，改了 N 篇”的提示 |
| | `swap_direction` | 点对调再合并：合并到另一个 |
| | `not_duplicate` | 点“不是重复”：组消失，刷新后仍不出现 |
| | `singletons_listed` | 造一个 40 天前的单次标签：列出，带所在文档的标题 |
| | `empty_state` | 没有任何问题时：显示“没有发现重复标签”之类的空态，不是空白 |
| | `suggestions_accept_dismiss` | 造两条分类建议，在“分类”页一条点“采纳”一条忽略：采纳的出现在分类列表里；忽略的消失 |
| | `overview_badge` | 有待处理的重复时：概览页显示数量，点了能到“标签”页 |
| `tests/test_e2e.py::AdminE2E`（`tests/e2e/admin.js`） | `every_tab_renders`、`empty_states`、`screenshots_light_dark` | 见 2.4 |
| `tests/test_e2e.py::HomeE2E`（`tests/e2e/home.js`） | `mobile_no_horizontal_scroll` | 见 2.4 |
| `tests/test_frontend_static.py`（不需要浏览器） | `no_framework` | `kb/web/` 下没有新增的第三方脚本文件；`app.js` 里没有 `import … from "http`；`index.html` 引用的脚本都在本目录 |
| | `csp_still_strict` | 现有的 `static_page_has_strict_csp_and_share_redirects` 继续通过；`index.html`、`app.js` 里没有内联事件属性（`onclick=`）和 `style=` 字符串拼接出的内联样式（CSP 会拦） |
| | `tokens_used` | `app.css` 里的颜色、间距只用 `design/tokens.css` 定义的变量：用正则找出 `app.css` 中变量定义以外的十六进制颜色，应为零（或在一个明确的豁免列表里） |
| | `tabs_include_tags` | `app.js` 的 `TABS` 里有 `tags` |

> **T13 实现时的对应关系**：`TagsPageTest` 的用例合在 `AdminE2E` 里（`test_tags_page` 一条走完合并、不是重复、手动并入、删别名、看文档；`test_category_suggestions`；`test_tour_light/dark` 走每一页并截图；`test_token_shown_once`；`test_edges`）。`swap_direction` 没有单独的用例（页面上是单选留哪个，测试用的是默认选中的）。主页流程在 `HomeFlowE2E`。另外新增 `tests/test_linktags.py`（04 的 7.3：`SplitTagsTest`、`LinkTagsTest`、`LinkTagsApiTest`、`LinkTagsCliTest`）和 `tests/test_t13_api.py`（`counts`、`code_blocks`、`q` 匹配标签）。

“统一间距、状态、空态”里自动化判断不了的部分（好不好看、和样稿像不像），由人对着 `screenshots_light_dark` 生成的图和 `design/` 的样稿逐页看，记在验收清单里。

### 3.6a WP7 补齐的四件事（T6a–T6d，属于 0.4.0）

规格：04 第 9 节；接口：05 的 5.5。

**`tests/test_assets.py`**（T6a）。用测试进程里起的小 HTTP 服务当图片站（线程，随机端口；页面和图片都在 `127.0.0.1` 上，靠“不在 `kb serve` 里运行时同主机放行”这条规则下载，不用 `mock.patch`；“指向内网”的用例用 `localhost`（另一个主机名）、跳转和打开 `GUARD_INTERNAL` 来测）。已实现：19 条，另有浏览器测试 `HomeE2E.test_saved_image_shows`。实际的用例名和下表略有出入，覆盖的内容相同；整步 60 秒、总量 30 MB 两个上限没有用例。

| 类 | 用例 | 做什么 | 期望 |
|---|---|---|---|
| `LocalizeTest(KBCase)` | `saves_and_indexes` | 入库一篇带 3 张图的网页 | `sources/<sha16>.assets/` 里有 3 个文件和 `index.json`；头部 `assets: 3`；**正文和不存图片时逐字符相同** |
| | `same_image_once` | 两个地址返回同样的字节 | 只有一个文件，对照表里两个地址指向它 |
| | `too_big` / `wrong_type` / `svg` | 超过 `image_max_mb`；返回 `text/html`；返回 SVG（响应头说是 png 但文件头不是，也算） | 都不落盘，对照表里记 `error`，入库状态不受影响，`reasons` 里有“N 张图片没存下来” |
| | `private_address_blocked` | 图片地址指向 `127.0.0.1`、`100.64.0.1`；另一张先返回 302 跳到内网地址 | 都不下载（小服务没有收到请求） |
| | `needs_referer` | 小服务没有 `Referer` 就回 403 | 存得下来（请求带了页面地址） |
| | `caps` | `images_per_doc = 2`，页面有 5 张 | 只存 2 张，其余记“超过上限” |
| | `no_redownload` | 同一篇 `--force` 重新处理 | 小服务的请求次数没有增加 |
| | `disabled` | `[fetch] images = false` | 没有 `.assets/` 目录，头部没有 `assets` |
| | `no_fallback_no_proxy` | 配了 `[[fetch.fallback]]` 和代理，文档是私密的 | 备用接口和代理都没有被调用 |
| | `purge_removes_assets` | `remove_item(purge=True)` / 普通删除 | 前者删掉 `.assets/`，后者不删 |
| `AssetsApiTest(ServerCase)` | `serve` | `GET /v1/items/<id>/assets/<文件名>` | 200，字节相同，`Content-Type` 对，有 `nosniff` |
| | `bad_names` | 文件名是 `../x`、别的文档的图片名、不合格式的名字 | 404 |
| | `private_needs_scope` | 私密文档，没有私密权限的读令牌 | 403；有权限的 200 |
| | `detail_lists_assets` | 两个详情接口 | 返回 `assets`，只列存下来的 |
| `DoctorLayersTest` 加一条 | `missing_asset` | 删掉一个图片文件 | `kb doctor` 报出是哪一篇 |

**`tests/test_reprocess.py`**（T6b，已实现：13 条；用例名和下表略有出入，另有本地 HTML 文件、节选、命令行输出三条）。用例开头造一篇“0.3 入库的”文档：原件是一页带代码块的 HTML，`raw_mds` 里的正文把代码块的换行弄丢（模拟旧版提取的结果），头部去掉 `code_blocks`、`code_sha256`、`extract_file`。

| 用例 | 做什么 | 期望 |
|---|---|---|
| `code_mode_fixes_blocks` | `reprocess(ids, mode="code")` | 代码块逐字符等于原件里的；别的段落一个字没变；旧正文在 `versions/<id>/` 里；头部补上了代码字段；模型替身没有收到请求 |
| `count_mismatch_untouched` | 旧正文少一个代码块 | 正文不变，结果是“要用 --mode full”并说明个数不同 |
| `line_numbers_untouched` | 旧代码块里混着行号 | 正文不变，结果里写明是第几块对不上 |
| `header_only` | 正文本来就对，只是头部缺字段 | 结果“只补了头部”，`versions/` 里没有新文件 |
| `edited_skipped` | 文档带 `edited_at`；再点名给 ID 跑一次 | 第一次跳过并说明原因，第二次处理 |
| `no_source_skipped` / `not_web_skipped` | 原件文件不在了；类型是 `md` | 跳过并说明原因 |
| `dry_run_writes_nothing` | `dry_run=True` | 文档、`versions/`、`.assets/`、状态库都没有变化；返回的结果和真跑时相同 |
| `full_mode` | `mode="full"` | 模型替身收到了请求；分类没变；走完后是 `archived` |
| `cli_requires_target` | `kb reprocess` 不带 ID 也不带 `--all` | 报错并提示用法，退出码非 0 |
| `filters` | `--all --category dev --since <日期> --limit 1` | 只处理符合条件的 1 篇 |

**`tests/test_usage.py`**（T6c，已实现：13 条，另有浏览器测试 `HomeE2E.test_llm_usage_table`；用例名和下表略有出入）。

| 类 | 用例 | 做什么 | 期望 |
|---|---|---|---|
| `UsageTest(KBCase)` | `counts_calls` | 入库一篇（走外部模型替身） | `meta.llm_usage` 当天 `external.calls` 增加；替身返回 `usage` 时 `in`、`out` 也加上，没返回时只加次数 |
| | `local_counted_separately` | 私密文档走本地替身 | 记在 `local` 下 |
| | `limit_blocks` | `daily_external_calls = 1`，入库两篇 | 第二篇是 `failed`，`reasons` 里有“今天的外部模型调用次数用完了”，`items.error` 以 `quota: ` 开头；替身只收到第一篇的请求 |
| | `local_and_no_llm_not_limited` | 到了上限后：入库私密文档；带 `--no-llm` 入库 | 都照常 |
| | `prunes_old_days` | 往 `llm_usage` 里塞 100 天前的记录后再记一笔 | 超过 90 天的没了 |
| | `sync_records_card_usage` | 流程卡工具的报告里带 `llm` | `cmd_sync` 把它记到当天；到了上限时不生成新流程卡并在输出里说明 |
| | `status_line` | `kb status` | 有“今天调用模型：外部 N 次”这一行 |
| `UsageApiTest(ServerCase)` | `stats_has_llm` | `GET /v1/admin/stats?days=7` | 有 `llm.limit`、`llm.today`、`llm.days` |
| | `retry_next_day` | 有一条 `quota` 失败的条目，把“今天”拨到第二天后调 `_housekeeping` 两次 | 这一条被重新排队一次（第二次不再排） |

**备份验证**（T6d，已实现：实际放在新文件 `tests/test_backup_verify.py`，10 条，另有浏览器测试 `HomeE2E.test_backup_verified_badge`）。

| 用例 | 做什么 | 期望 |
|---|---|---|
| `verify_ok` | `backup.create` | 返回里 `verified` 为真，`meta.last_backup.verified` 为真；`kb backup` 的输出最后一行是“已验证：N 个文件，M 篇文档” |
| `verify_truncated` | 把压缩包截掉后一半再 `backup.verify` | `ok` 为假，问题里说明包读不完 |
| `verify_missing_doc` | 重新打一个少了一篇文档的包 | 报出是哪条的 `doc_path` 不在包里 |
| `verify_bad_state` | 把包里的状态库换成一段乱码 | 报出状态库打不开 |
| `verify_source_changed` | 把包里一个原件的内容换掉 | 报出哈希和文件名对不上 |
| `verify_path_escape` | 包里有一个路径是 `../x` 的成员 | 报出来，且没有任何文件被写到临时目录之外 |
| `no_verify` | `kb backup --no-verify` | 不验证，`last_backup` 里没有 `verified` |
| `cli_exit_code` | `kb backup --verify <坏的包>` | 退出码非 0，压缩包还在 |

### 3.7 顺带修的问题各自的回归用例

04 第 8 节里标了工作包的问题，上面各节已经带了用例（标了【现有问题 n】）。在哪个工作包里修，用例就跟着进哪个文件。第 3、9、10、12、13、15、16 条 0.4 不修（总纲 7.1），下面的用例留给以后修的时候用：

| 问题 | 用例 |
|---|---|
| 3 `block_listing` 超预算 | 250 段的文档：`len(block_listing(blocks, 12000)) <= 12000`，且每段至少露出编号 |
| 9 抓取超时不换线路 | `mock.patch` 直连抛 `TimeoutError`：会接着试代理和备用接口 |
| 10 提醒时间（已修，T16） | “晚上 12 点”是次日 0:00；10:30 时说“今天提醒我 …”不得到已过去的时间；“半天后”是 12 小时后（T16 的做法：“今天 …”已过时照算，返回里 `in_past` 为真，建提醒时拒绝） |
| 12 清单索引页 | `kb find` 给出的引用能被 `kb read` 读到 |
| 13 `kb doctor` 的 Word 检查 | 判断的依据和 `convert.docx_to_markdown` 实际用的转换器一致 |
| 16 透传字段的转义 | 备注里有 `"` 和 `\` 的文档，流程卡里显示的是原字符 |

---

## 4. 总验收清单

`docs/00-PLAN.md` 第 4 节逐条展开。每条写了怎么证明；全部勾上才算 0.4 完成。做不到的条目不许悄悄去掉，要在发版说明里写明。

### 4.1 代码保真

- [ ] `tests/samples/code/` 下有 `wechat`、`csdn`、`juejin`、`zhihu`、`cnblogs`、`github`、`stackoverflow` 七个目录，每个至少 2 个样本，覆盖 04 的 3.7 为该站点列出的每种结构（`SamplesTest.test_every_site_has_samples` 通过，并人工对一遍结构清单）。
- [ ] 样本目录的 `README.md` 逐个标明是真实页面还是按结构手写。手写的样本只能证明规则对“我们以为的结构”有效；发版说明里如实写出哪些站点只有手写样本。
- [ ] 每个样本的期望值是人工核对的，不是本工具的输出（抽 5 个，对着原页面看）。
- [ ] 服务器端：`python3 -m unittest tests.test_codeblocks -v` 全过，样本逐字符一致（语言标注也一致）。
- [ ] 扩展端：`KB_E2E=1 python3 -m unittest tests.test_e2e.ExtCodeE2E -v` 全过。
- [ ] 注释掉任意一条站点规则，对应样本变红（做一次，记下试的是哪条）。
- [ ] 代码块经过清洗、待确认通过、重新处理之后都不变：`FreezeCheckTest`、`CodeRangesTest` 全过。
- [ ] 在真实环境里各存一篇七个站点的真实文章（服务器抓取和扩展保存各一次），肉眼核对代码块（第 5 节，要人做）。

### 4.2 四层

- [ ] 任取一篇常规入库的文档，按 frontmatter 的 `source_file`、`extract_file` 能打开原件和抽取结果，`raw_mds/` 里是清洁正文，`rag_ready_mds/` 里是带流程卡的版本（`LayersTest.all_layers_exist_after_ingest`）。备忘、网址、清单索引页没有原件，这是规定内的例外（04 第 8 节 B）。
- [ ] 改一次正文后，旧版在 `versions/<id>/` 里，网页的“历史版本”能看到并恢复（`VersionsTest`、`HomeE2E.edit_body_and_versions`）。
- [ ] 改 11 次后只剩 10 版。
- [ ] 所有写文档的地方都是原子写（`AtomicWriteTest`；再用 `grep -n "write_text\|write_bytes" kb/*.py` 过一遍，剩下的每一处都能说明为什么不需要）。
- [ ] 在一个入库了 20 篇以上的库上 `kb doctor` 通过；人为删掉一个抽取文件、改一个代码块后各报出对应的问题（`DoctorLayersTest`）。
- [ ] `kb backup` 再 `kb restore` 之后四层都在，`kb doctor` 仍通过。
- [ ] 从 0.3.0 的库升级：旧文档没有抽取文件，`kb doctor` 给出的是“升级前入库的文档，没有抽取层”的说明而不是报错；重新处理后补上。

### 4.3 扩展

- [ ] 四种动作在 Chromium 上自动化通过：存整页、存选中、存为网址、存图片（`ExtensionE2E` / `tests/e2e/extension.js` 的 `save_page`、`save_selection`、`save_as_link`、`save_image_same_origin`）。
- [ ] “调出输入框”的处理逻辑自动化通过（`open_input_window`）；真实按键在 Chromium 上手工按过一次（记下系统和浏览器版本）。
- [ ] `docs/07-EXTENSION.md` 第 7 节的 E1 到 E10、E12 全过。
- [ ] 一份源码出两个包：`python3 scripts/build_extension.py` 成功，`tests/test_extension_build.py` 全过。
- [ ] Firefox 包 `npx web-ext lint` 没有错误（警告逐条看过）；这台机器没装 `web-ext` 时写明“web-ext lint 未运行”。
- [ ] 在真实 Firefox 里手工走一遍 E1、E2、E4、E6、E8 和保险箱解锁。这个开发环境没有 Firefox；没人做过就在发版说明里写“未在真实 Firefox 上验证”。
- [ ] 没有新增权限；代码里没有浏览器判断。

### 4.4 标签

- [ ] 同一概念的三种写法入库后只留一个标签（`ReuseTest.three_spellings_one_tag`）。
- [ ] `kb tags check` 列出人为制造的重复（`CheckTest` 的 `r1`、`r2`、`r4`），不把 `python2`/`python3` 这类列进去。
- [ ] 一键合并后文档里只剩目标标签，之后入库的同名别名自动归并（`MergeTest`）。
- [ ] 手动改过的标签重新处理后还在（`UserTagsTest.reprocess_keeps_user_tags_exactly`；`WebRefreshTest.changed_page_is_reprocessed_keeping_user_choices`）。
- [ ] 用户改过的标签出现在后续的提示词里，最多 5 篇（`PromptTest.examples_in_prompt`）。
- [ ] 模型建议的新分类只进队列，不自动生效（`CategorySuggestionTest.queued_not_applied`）。
- [ ] 私密文档的标签和标题不会出现在发给外部模型的提示词里（`CandidatesTest.external_hides_private_tags`、`PromptTest.private_examples_not_sent_external`）。
- [ ] 合并标签不会让受影响的文档重新调用模型生成流程卡（`MergeTest.cards_not_regenerated`）。
- [ ] 在真实模型上入库 20 篇主题相近的文章，看标签有没有膨胀（第 5 节，要人做）。

### 4.5 存为网址和图片

- [ ] 存为网址当场返回，简介和标签随后补上（`LinkInfoTest`）。
- [ ] 没有可用模型、私密域名、摘录含敏感信息这三种情况都不报错、不外发（`no_model_configured`、`private_domain_never_external`、`sensitive_excerpt_not_sent`）。
- [ ] 图片记录了来源页面的网址和标题，流程卡里看得到（`ImageOriginTest`）。

### 4.6 界面

- [ ] 后台有“标签”页，能筛选、合并；“分类”页能采纳、忽略分类建议（`TagsPageTest`）。
- [ ] 每个页面都有空态；每个会等待的操作都有进行中和失败的状态（`empty_states`，加人工逐页看）。
- [ ] 亮色、暗色截图生成到 `tests/e2e/_out/`；手机宽度没有横向滚动。截图和 `design/` 的样稿有人逐页对过才算对过，没人对就在发版说明里写“未经人工比对”。
- [ ] 没有引入前端框架（`test_frontend_static.no_framework`）。

### 4.7 回归

- [ ] 0.3.0 原有的测试全过，一条都没删、没改断言。确实要改的（行为按规格变了，例如标签个数）逐条列在发版说明里并写明原因。
- [ ] 在 `git`、`qmd`、PyNaCl、`node` 都装了的机器上跑，跳过数为 0。
- [ ] 每个新功能都有测试，且改坏实现时测试会失败（每个工作包抽一条，故意改坏试一次）。
- [ ] `python3 scripts/sync_templates.py` 跑过，`PackagingTest` 通过。
- [ ] 状态库是第 6 版（T0 升的），T2–T14 不再改表（别名和分类建议在 `meta` 表的 `tag_aliases`、`category_suggestions` 键里）。`MigrationTest` 有用例：0.3.0 的库（第 5 版）用 0.4 打开会迁移一次到第 6 版并留下 `.kb/state.db.bak-v5`；第 6 版的库再打开不迁移、不生成 `.bak`，这两个键读写正常；更高版本的库仍然拒绝打开。
- [ ] 重建安装包，在干净的虚拟环境里 `pip install` 后：`kb init`、入库一篇、`kb sync`、`kb find`、`kb tags`、`kb doctor` 都正常。

### 4.7a 补齐的四件事（T6a–T6d）

- [ ] 入库一篇带图的网页：图片在 `sources/<sha16>.assets/` 里，正文没变，网页上看得到图；断网后刷新页面图还在（`LocalizeTest`、`AssetsApiTest`）。
- [ ] 指向内网地址的图片、SVG、超大图片都没有落盘（`LocalizeTest`）。
- [ ] 在一个 0.3 的库上 `kb reprocess --all --dry-run` 列出每篇会怎样；真跑之后 `kb doctor --layers` 通过，人改过正文的没有被动（`tests/test_reprocess.py`）。
- [ ] `kb status` 和后台“查询统计”能看到模型调用次数；设了上限后超出的条目第二天自动处理（`tests/test_usage.py`）。
- [ ] `kb backup` 的输出以“已验证”结尾；故意弄坏的包验证时报出问题并以非零状态退出。

### 4.8 文档

- [ ] `docs/DEPLOY.md` 按 0.4 更新：升级步骤、扩展两个包的安装、`[tags]` 配置、第 10 节的未实测清单。
- [ ] `README.md` 的命令表有 `kb tags` 一族；扩展说明和测试一节（项数、怎么跑浏览器测试）同步。
- [ ] `extension/README.md` 写了两个浏览器的安装步骤。
- [x] `docs/03`、`04`、`05`、`07` 里“尚未实现”“待实现”的标记改成实际做法；和规格不一样的地方如实写。（0.4.0：T2–T6d 的已改；T7–T13 的保留并写明属于 0.5.0）
- [ ] 各文档的写法与 `docs/00-PLAN.md` 第 7 节“统一口径”一致和 7.1“审核后定下的事”一致。
- [ ] `AGENTS.md` 的禁止清单更新，并提到 `versions/` 不要改。

---

## 5. 这个开发环境测不了、要到真实环境确认的事项

来源：`README.md` 的测试一节、`docs/DEPLOY.md` 第 10 节、`extension/README.md`，加上 0.4 新增的。这个环境是一台没有显卡、没有图形界面的 Linux 容器，网络出口受限，没有真实的模型接口。下面每一条都要有人在真实环境里做过才能说“验证过”；没做的在发版说明里照实列出。

### 5.1 0.3 留下来的（仍然没有实测）

| 事项 | 怎么确认 |
|---|---|
| 真实的本地模型（Ollama 等）和真实外部模型的输出质量 | 各入库 10 篇不同类型的文档，看分类、标签、删段是否合理；看本地模型会不会因为输入过长报错（04【现有问题 3】） |
| systemd 服务、macOS 开机自启 | 按 `docs/DEPLOY.md` 配一遍，重启机器后服务在、日志正常 |
| Tailscale、Caddy 反向代理、公网 HTTPS | 从另一台设备访问；会话 Cookie 在 HTTPS 下正常；上传大文件不被代理截断 |
| 通过 SSH 或托管平台的 Git 镜像 | `kb publish` 到真实远端，另一台机器 `kb pull` |
| 手机上安装到主屏、系统分享、iOS 快捷指令 | 真实的 Android 和 iPhone 各做一次 |
| 浏览器扩展的右键菜单（真实点击）、Firefox、Safari | 见 5.2；Safari 没有扩展 |
| 真实的 Agent（Claude Code、Codex 等）接 MCP | 配好后让它查一个库里有的问题，看它是否按 `AGENTS.md` 的步骤走 |
| cron 的写法、按天数自动备份连续跑多天 | 真实放一周，看备份个数和轮换 |
| 有显卡的机器上重排序自动启用 | 这里实测一次重排序约 17 秒，走的是自动关闭那条路；有显卡时应自动打开 |
| 从真实的 0.1 库升级 | 拿一个旧库的副本升级，核对文档数和内容 |
| Windows | 整套流程；尤其是文件锁、路径、原子替换（`os.replace` 在目标被占用时会失败） |
| 提醒推送到真实的 Bark、ntfy、企业微信、钉钉、飞书 | 每种发一条 |
| 保险箱在 Firefox、Safari、真实手机、反向代理后的 HTTPS 下；低内存手机上的 Argon2id | 每种环境建立、解锁、查看各一次；记下解锁耗时 |
| 真实的书签导出文件、整个文件夹上传 | 用自己浏览器导出的文件试 |

### 5.2 0.4 新增的

| 事项 | 为什么这里测不了 | 怎么确认 |
|---|---|---|
| 七个站点的真实页面结构（T26 核对了 GitHub、Stack Overflow、博客园三站；剩公众号、CSDN、掘金、知乎，以及博客园“插入代码”带行号的那种） | 这四站被登录或验证挡住；04 的 3.7 里的选择器都标了“需用真实样本确认” | 每个站点找 2 到 3 篇带代码的真实文章，按 04 的 3.12 存成样本换掉手写的；再用服务器抓取和扩展保存各存一次，肉眼核对 |
| 站点改版 | 样本是某一天的快照 | 每次发版前重新存一轮样本；规则对不上时按“新增站点规则的固定步骤”处理 |
| 登录后或带反爬的页面（知乎、CSDN 的折叠代码、公众号的验证页） | 服务器抓到的可能是壳页面 | 确认这类页面走扩展保存时结果正确，服务器抓取时给出的是明确的失败原因而不是一篇空文档 |
| 扩展在真实 Chromium 里的权限弹窗、工具栏弹窗、右键菜单、真实快捷键 | 自动化里绕过了这几样（2.5） | 手工：装未改清单的包，首次保存时出现并通过权限申请；四种动作各做一次；改一次快捷键 |
| 界面和样稿是否一致、对比度、真机触控 | 截图只是生成到 `tests/e2e/_out/`，没有人逐页和 `design/` 的样稿比；`design/SPEC.md` 第 10 节里的对比度和真机手感这里测不了 | 人逐页比一遍亮色和暗色；真实手机上走一遍主页和分享 |
| Firefox | 没有 Firefox；`web-ext lint` 只查清单和静态问题 | 真实 Firefox 128 以上，临时加载 Firefox 包，走 E1、E2、E4、E6、E8、保险箱 |
| Edge、Brave、Arc 等 Chromium 系 | 只装了 Playwright 自带的 Chromium | 至少在 Chrome 和 Edge 各走一遍四种动作 |
| “调出输入框”的全局快捷键（浏览器不在前台时） | 需要真实的窗口系统 | macOS、Windows、Linux 桌面各试一次；Firefox 不支持全局，确认文档写了 |
| 跨域图片在真实网站上的表现（防盗链、需要登录的图） | 测试页是本机的 | 在公众号、知乎、推特各右键存一张图 |
| 标签在真实模型下的表现 | 假模型按触发词回答 | 用真实模型连续入库 30 篇主题相近的文章：新标签的增长应明显放缓；模型确实在复用候选；记下一个月后 `kb tags check` 列出多少组 |
| 候选打分对中文的效果 | 没有真实的中文库 | 在一个几百篇的真实库上，抽 20 篇看候选前 10 个里有没有该用的标签 |
| 几千篇文档时标签索引和体检的耗时（T27 已量：5000 篇时冷 0.3 秒、热 0.1 秒、体检 0.01 秒，见第 7 节） | 测试库只有几篇 | `make bench` |
| 合并标签后 `qmd` 的增量更新耗时 | 这里的 `qmd` 向量化很慢 | 在真实库上合并一个用了 100 篇的标签，看同步用时，确认没有调用模型 |
| 网址简介在真实模型下的质量和耗时 | 假模型 | 存 20 个不同类型的网址，看简介是否只根据给的内容写、有没有编造 |
| 视觉模型对来源提示的利用 | 没有视觉模型 | 存 5 张带来源页面的图，看标题和分类是否比不带时好 |
| 界面的观感：间距、动效、暗色对比度、真实手机上的触控 | 自动化只查结构 | 人对着 `design/` 的样稿逐页看；真实手机上走一遍主页 |
| 大库上的 `kb doctor` 抽查 | 测试库小 | 在真实库上跑，确认抽查 50 篇的用时可以接受，没有误报 |
| 断电或强杀时的原子写 | 测试只模拟了 `os.replace` 失败 | 在入库和编辑的过程中 `kill -9` 几次，之后 `kb doctor` 应通过或给出能照做的修复提示 |

---

## 6. 0.6 的测试清单【T15–T23，已实现】

总的要求不变（第 1 节）：不碰真实网络、不碰本机的全局 QMD 索引、不调用真实模型。0.6 的功能本来就不调用模型，测试里不需要 `MockLLM` 的新触发词。

### 6.1 规则向量 `tests/test_vectors.py`（T15）

| 类 | 读哪个文件 | 被测 |
|---|---|---|
| `RemindVectors` | `tests/vectors/remind_parse.json` | `remind.parse(input, now)`：比较 `due`（转成带时区的 ISO 字符串）、`text`、`recur`、`in_past`（实现还没有这个键时按假算） |
| `SensitiveScanVectors` | `sensitive.json` 的 `scan` | `sorted({f.kind for f in sensitive.scan(input)})` |
| `SensitiveHintVectors` | `sensitive.json` 的 `hint` | `sensitive.hint(input)`（整组属于 T17） |
| `LinkTagVectors` | `link_tags.json` | `quick.split_tags(input)`（网页那份 `rules.js` 的 `splitTags` 在 Node 那边） |
| `TagNormVectors` | `tag_norm.json` 的 `pairs` | `tags.norm_key`：两个标签算不算同一个（T44 加） |
| `CommandVectors` | `commands.json` | 用 `table` 按规则算出的结果等于 `expect`（保证用例自洽）；名字和别名不重复，每条命令有一个单字母键；`rules.js` 的检查在 Node 那边 |
| `NodeVectorsTest` | `commands.json`、`link_tags.json`、`sensitive.json` 的 `hint`、`tag_norm.json`、`find_tag.json` | 调 `node tests/vectors_node.js`：`rules.js` 的命令表、`matchCommands`、`commandBlocked`、`findCmd`、`splitTags`、`secretHint`、`tagNorm`、`hashTag`、`hashTyping`，扩展 `lib.js` 的 `KB.tagNorm`、`KB.splitTags`；另有一条拿用例之外的句子逐条对照 `secretHint` 和 `sensitive.hint`；一条把 `KB_VECTORS_PENDING` 清空再跑，确认运行器真的会报不一致（`PENDING` 是空的时跳过）。`remind_parse.json` 和 `sensitive.json` 的 `scan` 只在 Python 这边跑。没有 Node 时跳过 |
| `PendingTableTest` | — | `PENDING` 里的每个任务，在向量文件里至少还有一条用例（防止表里留着已经没有用例的任务；任务做完忘了删表由用例的“意外通过”报出来） |

“预期失败”的约定见 `tests/vectors/README.md`。T15 完成时：不带 `task` 的用例全部通过；`PENDING = {"T16", "T17", "T18", "T21"}`。发 0.6.0 时 `PENDING` 必须是空的（T24 的验收）。

### 6.2 各任务的用例

**T16 `tests/test_remind.py`（补）**

- `parse`：向量之外再测时区（`now` 用 UTC−8 时“明天 9 点”是那个时区的明天）。
- `create`：句子的时间已过 → `KBError` 400；显式 `due` 已过 → 照存。
- `tick`：用假的 `push`。①成功 → 写 `notified_at`，只推一次；②前两次抛异常、第三次成功 → 中间没有 `notified_at`，时间没到不重试（把 `_retry` 的下次时间拨到过去再调）；③三次都失败 → 写 `notified_at`、不再推；④`due_at` 比现在早 20 分钟 → 推送文字以“（原定 ”开头；`content = "hint"` 时没有这段；⑤推送地址回 302 → 当失败。
- 接口：`POST /v1/reminders/parse` 返回 `in_past`；`POST /v1/reminders` 对已过的句子回 400。

**T17 `tests/test_sensitive.py`（补）**

- 向量之外：`redact` 对 `conn_string` 只换密码段（主机名还在）、对 `credential` 只换密码值；`credential` 和 `password` 重叠时只报一处。
- 流水线：一篇带连接串的笔记 → `blocked_sensitive`，原因里是“连接串”和打了星号的样子；`release --redact` 之后正文里密码段是 `[已打码：连接串]`。
- 配置里显式写了旧的 `scan_rules` → 不拦连接串；`kb doctor` 的输出里有那一行提示。
- 备忘：`POST /v1/add {memo: "阿里云测试机 47.98.12.6\nroot Xk9#mP2vLq"}` 返回 `hint: "credential"`，内容照存；普通备忘没有 `hint`。

**T18 `tests/test_browse.py`（新，已实现 17 条；浏览器用例 `rank`、`links_flat` 合成了 `home.js` 的一个 `browse`，对应 `BrowseE2E` 两条）**

- 头部索引：建 6 篇（2 个仓库、1 篇网页、1 篇笔记、1 篇网址文档、1 篇私密仓库）；`.kb/tags.json` 是第 2 版；放一个第 1 版的缓存 → 自动重建；`tags.load_index` 的标签计数和升级前一样（`_links` 的主题名不算标签）。
- `repos`：按星标、最近提交、存入时间排序各一次；`q` 多词是“且”；`category`、`language`；没有星标数的排最后；没有私密权限时不含私密仓库、`total` 也不含。
- `links`：书签行和文档来源网址合成一张表；同一网址两边都有时只出现一次且 `also` 有那篇文档；`domain` 含子域名；`domains` 的计数是筛选前的、超过 8 个时有“其他”；私密文档的来源网址对普通令牌不可见。
- 接口和命令：`GET /v1/repos`、`GET /v1/links` 的参数校验（坏的 `sort` → 400）；`kb repos`、`kb links` 的文本输出各一条；在线客户端转发。

**T19 `tests/test_related.py`（新，已实现 15 条；浏览器用例 `related_reader`、`related_receipt` 合成了 `home.js` 的一个 `related`，对应 `RelatedE2E` 两条）**

- 每种信号各一条用例，断言理由文字：同一页的节选；这篇里提到了它（正文里有候选的网址；正文里有 `github.com/owner/repo`）；内容相近（造两篇只差几句的长文）；同标签（少见的标签得分高于常见的）；同站；同一作者；大站不算同站。
- 多种信号叠加时总分更高、`reasons` 按得分排、最多 3 条；总分不到 0.3 的不出现；`n` 夹到 1–10。
- 备忘、网址文档、清单不作候选；非 `archived` 的不作候选；自己不出现。
- 私密：目标私密而令牌没有权限 → 403；候选里的私密文档对普通令牌不出现，且不影响别的候选的得分（同标签的 `count` 按可见文档算）。
- 接口 404（不存在、只读令牌看非入库条目）；`kb related`；MCP `kb_related` 的文本。

**T20 `tests/test_trash.py`（新，已实现 16 条；浏览器用例 `delete_undo`、`trash` 对应 `TrashE2E` 两条）**

- `remove_item` 后：文档文件在 `.kb/trash/<id>/doc.md`，`versions/` 跟着过去，`info.json` 字段齐全；状态库是 `removed`；`raw_mds/` 和索引目录里没有它。
- `restore`：回到原路径、状态 `archived`、待看标记还在、旧版本回到 `versions/<id>/`；原分类被删掉了 → 进 `review/`，原因里有那句话；原路径被占 → 文件名带 `-restored`；这条已经重新入库 → 409。
- 丢弃待确认的草稿 → 进回收站，`was: "review"`，放回去回到待处理。
- `purge=True`、`keep_days = 0`、没有文档文件的条目 → 不进回收站。
- `expire`：把 `deleted_at` 改到 31 天前 → 被清掉；30 天内的还在。`_housekeeping` 会调它。
- 同一篇删两次（中间重新入库过）→ 回收站里只有最后一次。
- 坏的 `info.json`（`doc_path` 是 `../../etc/x`，或 `id` 和目录名不符）→ `restore` 拒绝，`list` 跳过，`kb doctor` 报出来。
- 接口：五个删除入口的返回都有 `trashed`；`POST /v1/items/<id>/restore` 写权限可用、只读 403；`GET /v1/admin/trash` 的私密过滤和 `q`；`DELETE` 一条、清空、带 `ids` 清空；`overview.trash`。
- 备份：包里有 `.kb/trash/…`；恢复后还能 `restore`。`kb publish` 的产物里没有回收站。
- 命令：`kb remove` 的输出里有找回的办法；`kb trash list / restore / purge / empty --older-than 10 --yes`。

**T21 `tests/test_review.py`（新，已实现 21 条；浏览器用例 `review`、`weekline` 对应 `ReviewE2E` 六条：桌面亮色、手机暗色、只读令牌、什么都没存、主页那一行两条）**

T21 做完后 `tests/test_vectors.py` 的 `PENDING` 是空的。

- 用固定的 `now` 和造好的 `added_at`：`added.total`、`by_kind` 的归并和排序、`by_day` 的长度等于天数且各天对得上、`tags` 前 5。
- `later`：未读数、段内读完数、最久的 5 条按先存的在前、`days` 是整数天。
- `pending`：写权限有、只读没有。
- `resurfaced`：同一周同一个 `seed` 两次调用结果相同；换 `seed` 结果不同（候选够多时）；有共同标签的优先且理由里是那篇新增的标题和共同标签；“一年前的这一周”；库不到 10 篇 → 空；库龄不到 180 天时门槛降到 30 天；备忘、网址文档不出现。
- `empty`；`days` 夹到 1–90；私密过滤（数字和列表都不含）。
- `GET /v1/me` 的 `counts.week_added`；`kb review` 的文本输出。

**T22 `tests/test_idem.py`（新，已实现 12 条；浏览器用例 `idem_retry` 对应 `IdemE2E` 一条；扩展的两条现有用例加了“服务器记下了这个键”的断言）**

- `POST /v1/reminders` 带同一个键发两次 → 只有一条提醒，第二次的响应体相同且有 `Idempotent-Replay: true`。
- `POST /v1/vault/items` 同理（两次的密文不同也只存第一次的）。
- 同键不同路径 → 409；坏格式 → 400；另一个令牌用同一个键 → 各自执行。
- 4xx 的响应不记（改对之后用同一个键能成功）。
- 超过 24 小时、超过 200 项的清理（直接改 `meta.idem` 里的 `at`）。
- 两个线程同时用同一个键 → 只执行一次。
- `kb/client.py`：转发时带了这个头（用测试服务器抓请求头）。

**T23 `tests/test_backup_verify.py`（补，已实现：新增 19 条，文件里共 30 条）**

- 包里某篇文档的代码块被改了一个字符 → 第 6 项报出这篇的 ID。
- 抽查的 20 篇是确定的（同一个库两次验证查的是同一批）。
- `vault_items` 的 `ct` 不是合法 base64、长度不对；`vault_keys.record` 缺字段；有条目没有密钥记录 → 各报一条。
- `--vault`：正确的主密码 → `vault_opened` 等于条数；错的 → “主密码不对，或密钥记录损坏”，以非零状态退出；某一条的密文被改坏 → 列出它的 ID 和标签。测试里用补丁替换 `getpass`。
- 输出和日志里没有主密码和任何明文。

### 6.3 浏览器流程（`KB_E2E=1`）

`tests/e2e/home.js` 加：

| 名字 | 步骤和断言 | 任务 |
|---|---|---|
| `rank` | 输入 `/ph` 回车 → 出现带序号的列表，第一行星标数最大；换排序 → 顺序变；`/排行 uv` 只剩匹配的 | T18 |
| `links_flat` | `/网址 评审` → 每个网址一行，有网站小块；点一个小块 → 只剩这个网站的，标题行变化；再点取消；标题是 `target=_blank` 的链接 | T18 |
| `related_reader` | 打开一篇有相关文档的 → 阅读区里出现“库里相关的”和理由；打开一篇没有的 → 没有这一块 | T19 |
| `related_receipt` | 存一篇和库里已有文档同标签的笔记 → 处理完成后那一行下面有“库里相关的 N 篇” | T19 |
| `delete_undo` | 删一篇 → 提示条有“撤销”；点撤销 → 列表里又有它；再删一次不点 → 8 秒后提示条消失 | T20 |
| `review` | `/回顾` → 三张卡片的数字和种子数据一致；“换一批”后旧收藏变了；`/回顾 30` → 标题行是 30 天；只读令牌没有第三张卡片 | T21 |
| `weekline` | 空闲主页有那一行；点叉号后刷新不再出现；清掉 `localStorage` 后又出现；小窗口模式下没有 | T21 |
| `secret_hint` | 添加模式输入两行“IP + root + 密码” → 出现横幅；点“改为加密” → 识别为变成加密；输入普通备忘没有横幅 | T17 |
| `remind_past` | `/提醒 今天 0点 测试`（任何时刻都已过）→ 横幅、时间框标红、“添加”禁用；点“1 小时后” → 可以添加 | T16 |

`tests/e2e/admin.js` 加 `trash`：删两篇 → 侧栏角标是 2；回收站页两行；“放回去”一条 → 提示条、角标变 1、全部内容里有它；“清空回收站” → 确认框焦点在取消上，确认后是空态。

每个流程亮、暗各跑一遍并截图到 `tests/e2e/_out/`，和现有流程一样。

实现时：`rank`、`links_flat` 合成了 `home.js` 的 `browse`，`related_reader`、`related_receipt` 合成了 `related`（6.2 写了）；`secret_hint`、`remind_past` 并进了主页的整套流程 `home_flow`（`HomeFlowE2E`）；另加了 `idem_retry`（`IdemE2E`，T22）。回收站的两条（`TrashE2E`）和 `idem_retry` 只跑一遍，没有分亮暗。

### 6.4 0.6 的总验收清单

- [ ] `tests/vectors/` 四个文件的用例全部通过，`PENDING` 是空的；Python 和浏览器两边的实现结果一致。
- [ ] “3点 开会”得到下午 3 点；“今天 8点”在 10 点时不能直接存；中心机停了一小时后恢复，期间到期的提醒收到推送且写着原定时间。
- [ ] 一篇带 `postgres://user:真密码@host/db` 的笔记被拦下，没有任何模型调用（假模型的调用计数为 0）。
- [ ] 输入“IP + root + 密码”两行时出现“放进保险箱”的提示，不理它也能存。
- [ ] `/排行` 的第一名是库里星标最多的项目；`/网址 词` 逐条列出并能按网站筛。
- [ ] 打开任意一篇文档，相关列表里的每一条都有看得懂的理由；没有相关的文档不显示这一块。
- [ ] 删除一篇后 8 秒内能撤销；30 天内能在回收站放回，放回后内容、标签、旧版本、待看标记都和删除前一样。
- [ ] `/回顾` 在没有配置任何模型的库上能用；同一周内每次打开看到的旧收藏相同，“换一批”会换。
- [ ] 断网重发：同一条提醒只存下一条。
- [ ] `kb backup` 之后 `kb backup --verify <包> --vault` 能用主密码解开全部保险箱条目。
- [ ] 没有私密权限的令牌在所有新接口里看不到私密文档的任何痕迹（08 的 12.7）。
- [ ] 全部测试通过；`scripts/build_release.py --smoke` 通过。

### 6.5 这个环境测不了的

0.6.0 发版时已并入 `docs/DEPLOY.md` 第 10 节的“0.6.0 新增的部分”（五项：相关和旧收藏在真实库上的质量、几千篇时的耗时、提醒推送在真实通道上的重试和迟到说明、新敏感规则的误报率、真实断网时的重发），每项怎么确认也写在那里。这里不再保留第二份。

---

## 7. 几千篇时的耗时〔T27、T52〕

`scripts/bench_scale.py`（`make bench`）在临时目录里造一个库再计时：不调用模型、不联网、不需要 `qmd`，种子固定。
量的是函数被调一次要多久，不含启动 Python 和 HTTP 那一层。超过门槛时脚本以非零状态退出。
测试（`tests/test_scale.py`）只用 120–200 篇跑一遍，看它能跑完、结构对、私密文档不漏；**不在测试里断言耗时**（CI 的机器快慢不定）。

2026-12-11（T68 之后）在开发用的云端容器上（固态盘，前后几次有两三成的波动）：

规模：5000 篇（web 2987、repo 741、md 880、memo 392、link 20）。机器：x86_64，Linux，Python 3.13.18。

| 量的是什么 | 用时 | 门槛 | 说明 |
|---|---|---|---|
| 头部索引（冷：没有缓存文件） | 315 毫秒 | 5 秒 | 升级后第一次、缓存被删后 |
| 头部索引（热：缓存文件在） | 101 毫秒 |  | 命令行每次都要付的：读缓存文件，逐个文件比修改时间 |
| 头部索引（同一个进程里再读，文件没变） | 17 毫秒 |  | kb serve 里平时每次查询付的：只把文件的修改时间比一遍（T68） |
| 标签体检 tags check | 180 毫秒 |  | 4055 个标签，2815 个只用过一次，169 组疑似重复 |
| 后台标签页一次（体检，建议只算一页） | 95 毫秒 |  | 加上头部索引（热）就是打一个字、翻一页要等的 |
| 后台标签页连翻三页（每次重算体检） | 378 毫秒 |  | T65 之前的做法，留着对比 |
| 后台标签页连翻三页（体检有缓存） | 158 毫秒 |  | 第一页算一次体检，后两页用缓存；含三次头部索引（热） |
| 标签列表一页 GET /v1/tags | 6 毫秒 |  | 后台“全部标签”翻一页 |
| 相关（一篇，中位数） | 55 毫秒 | 0.5 秒 | 抽 49 篇；其中 48 篇找到了相关的 |
| 相关（一篇，最慢的一次） | 85 毫秒 |  |  |
| 回顾（一周） | 62 毫秒 | 1 秒 |  |
| 回顾（90 天，最长） | 63 毫秒 |  |  |
| 开源排行 repos | 26 毫秒 |  | 709 个项目 |
| 网址逐条查找 links | 134 毫秒 |  | 4342 个网址 |
| 备份（写完自动验证） | 2.2 秒 |  |  |
| 备份验证 backup --verify | 770 毫秒 |  | 2.6 MB |
| 放进回收站 200 篇 | 129 毫秒 |  |  |
| 回收站列表 | 22 毫秒 |  |  |
| 回收站到期清理 200 篇 | 119 毫秒 |  |  |

同一台机器、两万篇：

| 量的是什么 | 用时 | 门槛 | 说明 |
|---|---|---|---|
| 头部索引（冷：没有缓存文件） | 1.4 秒 | 5 秒 | 升级后第一次、缓存被删后 |
| 头部索引（热：缓存文件在） | 476 毫秒 |  | 命令行每次都要付的：读缓存文件，逐个文件比修改时间 |
| 头部索引（同一个进程里再读，文件没变） | 80 毫秒 |  | kb serve 里平时每次查询付的：只把文件的修改时间比一遍（T68） |
| 标签体检 tags check | 1.8 秒 |  | 16001 个标签，11232 个只用过一次，2325 组疑似重复 |
| 后台标签页一次（体检，建议只算一页） | 776 毫秒 |  | 加上头部索引（热）就是打一个字、翻一页要等的 |
| 后台标签页连翻三页（每次重算体检） | 2.4 秒 |  | T65 之前的做法，留着对比 |
| 后台标签页连翻三页（体检有缓存） | 1.1 秒 |  | 第一页算一次体检，后两页用缓存；含三次头部索引（热） |
| 标签列表一页 GET /v1/tags | 27 毫秒 |  | 后台“全部标签”翻一页 |
| 相关（一篇，中位数） | 243 毫秒 | 0.5 秒 | 抽 48 篇；其中 47 篇找到了相关的 |
| 相关（一篇，最慢的一次） | 466 毫秒 |  |  |
| 回顾（一周） | 266 毫秒 | 1 秒 |  |
| 回顾（90 天，最长） | 280 毫秒 |  |  |
| 开源排行 repos | 101 毫秒 |  | 2887 个项目 |
| 网址逐条查找 links | 543 毫秒 |  | 17499 个网址 |
| 备份（写完自动验证） | 8.7 秒 |  |  |
| 备份验证 backup --verify | 3.0 秒 |  | 10.3 MB |
| 放进回收站 200 篇 | 120 毫秒 |  |  |
| 回收站列表 | 22 毫秒 |  |  |
| 回收站到期清理 200 篇 | 122 毫秒 |  |  |

怎么读这张表：

- **门槛**是 T27 定的起点：热的“相关”0.5 秒、“回顾”1 秒、头部索引冷启动 5 秒。5000 篇和两万篇都在门槛内（两万篇时“相关”和“回顾”在 T68 之前是超的，见下）。
- **量的是同一个进程里连着调用**，也就是 `kb serve` 里的情形。T68 起，同一个进程里文件没变时，头部索引只把 `raw_mds/` 下每个文件的修改时间和大小比一遍（“同一个进程里再读”那一行），不再重读缓存文件、不重建标签索引。命令行每次是新进程，付的是“头部索引（热）”那一行，T68 没有动它：两万篇时 `kb related`、`kb review` 光这一步就要约半秒，再加上启动 Python。
- 备份的用时主要是打包和压缩，和篇数、原件大小成正比；造出来的库没有原件（`sources/`），真实库会慢得多。
- **标签**：T52 起造的库有一条长尾（每篇再从一个两倍篇数的池子里抽 0–2 个具体的标签），标签数大约是篇数的八成，七成只用过一次；以前只有 400 个标签，体检量出来十几毫秒，不准。“疑似重复”的组数偏多：池子里的英文名是拼音节拼的，只差一个音节的多，真实库会少得多。“后台标签页一次”是后台体检接口的主要开销：体检，加上只给这一页算建议（T52）；再加上头部索引（热），就是在“找标签”里打一个字、翻一页要等的。

T65（2026-12-11）起后台“标签”页的体检结果在 `kb serve` 里缓存，库没变时翻页、打字不再重算。同一台机器、同一个种子，`scripts/bench_scale.py` 多了两行：

| 量的是什么 | 5000 篇 | 两万篇 |
|---|---|---|
| 后台标签页连翻三页（每次重算体检，T65 之前的做法） | 716 毫秒 | 4.1 秒 |
| 后台标签页连翻三页（体检有缓存） | 489 毫秒 | 3.1 秒 |

两万篇时分开量：头部索引（热）0.47 秒、算指纹 0.014 秒、体检 0.73 秒、一页的建议 0.02 秒。所以第一页约 1.2 秒，之后每页约 0.5 秒，剩下的几乎全是头部索引那一笔（每次请求都要把全库文件的修改时间比一遍），T65 没有动它。（T68 之后这一笔在 `kb serve` 里降到约 0.08 秒，上面的表是 T65 当时的数字。）

T68（2026-12-11）改之前和之后，同一台机器、同一个种子，前后各量一遍（改之前的代码也加了“同一个进程里再读”那一行来量，那时它和“热”是一回事）：

| 量的是什么 | 5000 篇，之前 | 5000 篇，之后 | 两万篇，之前 | 两万篇，之后 |
|---|---|---|---|---|
| 头部索引（同一个进程里再读，文件没变） | 103 毫秒 | 17 毫秒 | 582 毫秒 | 80 毫秒 |
| 相关（一篇，中位数） | 234 毫秒 | 55 毫秒 | 1.4 秒 | 243 毫秒 |
| 相关（一篇，最慢的一次） | 342 毫秒 | 85 毫秒 | 1.8 秒 | 466 毫秒 |
| 回顾（一周） | 173 毫秒 | 62 毫秒 | 1.1 秒 | 266 毫秒 |
| 回顾（90 天，最长） | 190 毫秒 | 63 毫秒 | 1.1 秒 | 280 毫秒 |
| 开源排行 repos | 135 毫秒 | 26 毫秒 | 911 毫秒 | 101 毫秒 |
| 网址逐条查找 links | 262 毫秒 | 134 毫秒 | 1.3 秒 | 543 毫秒 |
| 后台标签页连翻三页（体检有缓存） | 548 毫秒 | 158 毫秒 | 3.2 秒 | 1.1 秒 |

先用 `cProfile` 在两万篇上看了慢在哪（“相关”一次约 1.5 秒）：读头部索引约 0.8 秒（解析 11 MB 的缓存文件 0.25 秒、重建标签索引 0.3 秒、走目录并排序 0.12 秒、逐篇建对象），其余 0.7 秒是给全库每一篇候选都算五种信号（其中拆网址 0.2 秒）、数每个标签有几篇、把状态库的两万行整行读出来。回顾 1.4 秒里读头部索引占 0.8 秒。改了三处，结果逐项相同（`tests/test_t68.py`，旧写法留在里面对照）：

| 改了什么 | 原来慢在哪 |
|---|---|
| 头部索引：同一个进程里，上一次的结果记着（`tags._loaded`）。每次照旧把全库文件的修改时间和大小比一遍；都没变、别名表这些也没变，就给上一次那一份。缓存文件被别的进程换过就从头来 | 每次都重读并解析缓存文件、排序、重建标签索引 |
| “相关”：按标签、按主机名的倒排表和每个标签的篇数记在这一份索引上；每次先圈出可能有关系的候选（同标签、同站、头部里有仓库名、同一页、正文里提到、指纹相近），只给它们算五种信号 | 每次给全库每一篇都算五种信号，标签篇数每次重数 |
| “相关”：状态库只取已入库的三列（`store.archived_keys`）；拆网址加了缓存 | 整行读出两万行；同一个网址每次都重新拆 |

回顾自己的代码没有改，快出来的全是头部索引那一笔；排行、网址列表、后台“标签”页翻页也跟着快了。造出来的正文都是那几句话拼的，指纹彼此很近，“内容相近”会把大半个库圈成候选（两万篇里一次约 1.3 万篇）；真实的库候选会少得多。

T52 改之前，同样的库（同一个种子造的）：标签体检 5000 篇 3.9 秒、两万篇 67.1 秒；后台每打一个字、每翻一页都要这么久。改了两处（结果逐项相同，`tests/test_t52.py`），再加上建议只给要显示的那一页算：

| 改了什么 | 原来慢在哪 |
|---|---|
| R4“字面很接近”：先找各删掉一两个字符后能变成一样的键对，只对这些算编辑距离 | 同一个桶（首字符、长度）里两两算编辑距离 |
| “只用过一次”的建议：按字符二元组建反查表，只从这个标签最少见的几个二元组里取候选 | 每个只用过一次的标签和每个用过不止一次的标签比，二元组每次重算 |

下面是 T27 时的记录（2026-12-08；那时造的库只有 400 个标签）。

T27 改之前，同样的 5000 篇：头部索引热 183 毫秒，“相关”中位数 408 毫秒、最慢 570 毫秒，回顾一周 825 毫秒、90 天 3.8 秒；两万篇时回顾一周 12.7 秒、90 天 91 秒。改了三处，结果都不变（`tests/test_scale.py::SpeedupsKeepResults`）：

| 改了什么 | 原来慢在哪 |
|---|---|
| 回顾里找“和新增条目同标签的旧收藏”：先按标签把新增条目归好，每个旧文档只查自己的标签；并且一篇一篇地给，够两篇就停 | 每个旧文档和每个新增条目逐对比较，篇数翻两番用时翻十几倍 |
| 头部索引遍历目录改用 `os.scandir`；`norm_key` 加缓存 | `rglob` 之后逐个算相对路径、逐个 `stat`；同一个标签每次查询归一几万次 |
| “相关”里判断“正文提到了这个仓库”：先做子串查找，找到了再看后面是不是断开 | 每个候选仓库各编一条正则 |

T81（2026-12-11）给 `scripts/bench_scale.py` 加了七行（上面两张大表是 T68 之后量的，没有重排；这七行是 T81 做完后同一台机器、同一个种子量的）：

| 量的是什么 | 5000 篇 | 两万篇 |
|---|---|---|
| 改一篇之后的头部索引（同一个进程） | 31 毫秒 | 227 毫秒 |
| 存一条备忘 | 11 毫秒 | 174 毫秒 |
| 入库查重（内容相近） | 28 毫秒 | 122 毫秒 |
| 只按标签列出 50 篇（只读排在前面的） | 24 毫秒 | 98 毫秒 |
| 只按标签列出 50 篇（每篇都读，T81 之前） | 216 毫秒 | 918 毫秒 |
| 同步时判断全部没变（只比修改时间和大小） | 69 毫秒 | 275 毫秒 |
| 同步时判断全部没变（每篇读出来算哈希，T81 之前） | 201 毫秒 | 750 毫秒 |

- “改一篇之后的头部索引”改之前在两万篇上量过是 468 毫秒（整份缓存 11 MB 重新序列化、写盘，标签索引从头建）。现在剩下的主要是把两万个文件的修改时间比一遍（上面“同一个进程里再读”那一行，70–100 毫秒），以及重数这一篇带的标签：造出来的库里有一个标签挂在近七成的文档上，改到带它的文档就要把这一万多篇过一遍；真实的库里标签没有这么集中。规格写的“50 毫秒以内”在两万篇上没有做到，5000 篇时做到了。
- “入库查重”改之前两万篇是 115 毫秒左右，改之后差不多：省掉的是读整张表的那一遍（约 50 毫秒），比指纹的那一遍还在，这台机器前后几次的波动就有这么大。
- “同步时判断全部没变”量的只是判断这一步，不含起进程和 `qmd update`。
- `tests/test_t81.py` 不断言这些耗时，只断言“少做了哪些事”：缓存的基准文件没有重写、没变的文件没有被打开、列出时只读了 `n + 10` 篇、查重没有调 `store.list`。
