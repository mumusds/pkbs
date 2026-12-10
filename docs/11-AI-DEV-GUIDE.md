# 给 AI 开发者的工作指南

用途：让一个没有上下文的 AI 开发者能在这个仓库里安全、一致地干活。先读本文，再读 `docs/00-PLAN.md`，然后按 `docs/10-WORKPACKAGES.md` 的任务顺序做。

## 1. 先了解什么

> 跨会话的工作记忆在 `docs/12-HANDOFF.md`：当前状态、已经定下来的事、环境的限制和踩过的坑。先读它。

| 想知道 | 读 |
|---|---|
| 这个项目是什么、做到哪了、接下来做什么 | `docs/00-PLAN.md` |
| 功能和验收标准 | `docs/01-PRD.md` |
| 代码怎么组织 | `docs/02-ARCHITECTURE.md` |
| 文件和数据库长什么样 | `docs/03-DATA-MODEL.md` |
| 入库每一步的算法 | `docs/04-PIPELINE.md` |
| 接口、命令、MCP | `docs/05-API.md` |
| 网页前端 | `docs/06-FRONTEND.md`、`design/` |
| 浏览器扩展 | `docs/07-EXTENSION.md` |
| 安全和加密 | `docs/08-SECURITY.md` |
| 测试 | `docs/09-TESTING.md`；规则的验收用例 `tests/vectors/` |
| 部署和运维 | `docs/DEPLOY.md` |

文档和代码不一致时：**已实现的功能以代码为准**（并顺手改正文档）；**还没做的任务以文档为准**。

## 2. 环境和常用命令

```bash
pip install -e ".[dev]"                # 开发安装（等于 make install）
```

```bash
python3 -m unittest discover -s tests  # 全部测试；耗时和项数见 README.md 的“测试”一节
```

```bash
KB_E2E=1 python3 -m unittest tests.test_e2e -v   # 浏览器端到端测试（0.4 新增）：调起 tests/e2e/*.js 的 Node Playwright 脚本；不设 KB_E2E=1 时跳过
```

```bash
python3 -m unittest tests.test_server.ServerTest.test_reminders   # 单个测试
```

```bash
python3 scripts/sync_templates.py      # 改了 design/ 的样式表、kb/web/sodium.js、kb/web/vault.js、代码块规则之后必须运行（模板直接改 kb/templates/，不用同步）
```

```bash
node --check kb/web/app.js             # 前端没有构建步骤，至少做语法检查
```

本地起一个可以点的服务（临时目录里）：

```bash
kb init /tmp/kbdev && cd /tmp/kbdev && kb token add web --scope admin && kb serve --port 8791
```

测试用模拟的模型接口（`tests/support.py`），不需要真实的模型和网络。QMD 没装时相关测试会跳过。这个环境预装了 Node 的 Playwright（`require('playwright')` 可用，Chromium 在 `/opt/pw-browsers`），没有 Python 版的 Playwright，所以浏览器测试用 Node 脚本写（`docs/09-TESTING.md` 第 2 节）。

## 3. 代码约定

### Python

- Python 3.11+（用到了 `tomllib`），标准库优先。新增第三方依赖必须是可选的（`pyproject.toml` 的 extras），缺失时功能降级并给出一句说明，不能让 `import kb` 失败。
- 面向用户的错误用 `KBError(消息, 状态码)`；消息是中文，说清发生了什么和下一步做什么。内部异常不透给调用方。
- 写文件用“写临时文件再 `replace`”；改 frontmatter 用 `pipeline.update_frontmatter`。
- 会改知识库内容的操作要拿写锁（命令行由 `WRITE_CMDS` 统一处理，服务端用 `app.writing()`）；改完需要重建索引的调用 `app.schedule_sync()` 或 `webadmin._reindex(app)`。
- 状态库改表结构：只在 `kb/store.py` 的 `MIGRATIONS` 末尾追加一版；只加表、加列，不改不删；`upsert` 里要保留的列记得加进保留清单。
- 注释和文档字符串用中文，写“为什么”，不写“做了什么”。
- 一行不超过约 150 个字符；不引入格式化工具带来的大面积改动。

### 前端（`kb/web/`）

- 不用框架、不用构建、不引外部资源。DOM 用 `h(tag, attrs, ...kids)` 生成。
- 内容安全策略很严：不能有内联脚本和内联样式；样式通过类名或 CSSOM 设置；不能用 `eval`、`new Function`、`innerHTML` 拼接不可信内容（Markdown 渲染走 `md()`，它不解析 HTML）。
- 新样式先用 `design/tokens.css` 里的变量；亮暗两套都要看。
- 文案：中文、短句、不带感叹号；按钮写动作（“添加”“删除”），不写“确定”。
- 所有可点的东西键盘可达，有 `aria-label` 或可见文字。

### 浏览器扩展（`extension/`）

- 只用 `chrome.*`，不做浏览器判断；差异放清单里（`docs/07-EXTENSION.md` 第 5 节）。
- `KB.capture` 会被序列化注入页面：函数体里不能引用外部变量。
- `sodium.js`、`vault.js` 是 `kb/web/` 的副本，`tokens.css`、`ui.css` 是 `design/tokens.css`、`design/ext.css` 的副本，`lib.js` 里 `KB_CODE_RULES` 两个标记之间由 `kb/codeblocks.py` 生成，`manifest.json` 由 `manifest.base.json` 和 `manifest.chromium.json` 合成：都不要直接改，改源头再同步（清单用 `scripts/build_extension.py`）。
- 不新增权限。

## 4. 不能破坏的东西

改任何代码前先确认不会动到这些；它们都有测试，但请不要靠测试兜底：

1. **模型不改写正文。** 清洗只能删整段；代码块不删。任何让模型输出正文内容再写回去的改动都不接受。
2. **私密内容不外发。** 标了私密、命中私密规则、属于“仅本地”分类的内容，只能交给本地模型；没有本地模型就搁置。新加的任何调用模型的地方都要走 `pick_models`。
3. **敏感信息先拦。** 发给外部模型之前先过 `sensitive.scan`。
4. **保险箱的明文和主密码不离开客户端。** 服务器端代码里不出现解密；密文格式改动必须同时改 `kb/vault.py`、`kb/web/vault.js` 并保持向后兼容，互通测试（`tests/test_vault.py`）必须过。
5. **只读令牌的边界。** 只读令牌不能写、不能看提醒和保险箱、不能看私密文档（除非令牌有 `allow_private`）。
6. **备忘、提醒、保险箱对 Agent 不可见。** 不进索引（备忘进索引但默认从结果里过滤）、不进 MCP、不进 Git 镜像（保险箱和提醒）。
7. **数据可迁移。** 文档是带 frontmatter 的 Markdown，字段只增不改名；旧版本生成的文档新版本必须能读。
8. **`AGENTS.md` 是给 Agent 的契约。** 改命令行为时同步改它（`kb/templates/AGENTS.md`，只有这一份，不用同步）。

## 5. 做一个任务的步骤

1. 读任务（`docs/10-WORKPACKAGES.md`）和它指向的规格章节，读要改的文件的全文。
2. 先写测试（或先把样本和期望准备好），确认它现在是红的。
3. 实现。只做任务范围内的事；顺手看到的问题记下来，不要夹带修改。
4. 跑全部测试。涉及界面的，起服务用 Playwright（Node 脚本，`tests/e2e/`）实际走一遍，亮暗各看一眼，手机尺寸看一眼。
5. 更新文档：用户可见的变化写进 `README.md`；接口变化写进 `docs/05-API.md`；与规格不一致的地方写进对应文档并说明原因。
6. 汇报三件事：做了什么；和规格不一致的地方；**没有验证的部分**（比如“没有在真实 Firefox 上跑”）。没验证过的不要写成“已通过”。

## 6. 这个环境里测不了的

没有显卡、没有真实的本地模型和外部模型、没有 Firefox 和 Safari、没有真实手机、不能装系统服务、对外网络受限。
涉及这些的功能：把逻辑做成可以用模拟对象测试的形态，测到能测的边界为止，剩下的列进“未实测”清单（`docs/DEPLOY.md` 第 10 节），不要假装测过。

样本页（代码块保真）尤其如此：手写的样本只能证明规则对“我们以为的结构”有效。能拿到真实页面时一定换成真实页面。

## 7. 提交和版本

- 一个任务一个提交；提交说明第一行写做了什么，正文写为什么、和规格的差异、没验证的部分。
- 版本号在 `pyproject.toml` 和 `kb/__init__.py` 两处，发版时一起改。扩展的版本号在清单里，单独计（`extension/manifest.base.json`）。
- 不提交：`.kb/`、`.qmd/`、`build/`、`dist/`、`tests/e2e/_out/`、`__pycache__/`、`*.egg-info/`、任何密钥和令牌（`.gitignore` 里都有）。
- 拿到的是压缩包、没有 `.git` 时：先 `git init`，把现状提交为基线，再开始做任务。

打包（每做完一个任务、要交付时，以及发版时）：

```bash
python3 scripts/build_release.py          # 依次做下面这些事，任何一步失败就停
```

1. `scripts/sync_templates.py`：样式、加密代码、代码块规则的各份副本一致。
2. `scripts/build_extension.py`：两个浏览器的扩展包。
3. 全部测试（加 `--skip-tests` 可跳过，只在刚跑过时用）。
4. `pip wheel . --no-deps`：安装包 `pkbs-<版本>-py3-none-any.whl`。
5. 把源码、文档、设计、测试、扩展和安装包打成 `dist/pkbs-<版本>.zip`。清单是写死的白名单，不会带上 `.kb/`、缓存和本机的知识库内容。
6. 加 `--smoke` 时：在全新的虚拟环境里装这个安装包，`kb init` 一个空目录，`kb add --no-llm` 一篇带代码块的网页，检查代码块原样入库。

发版时两条都要跑：`python3 scripts/build_release.py --smoke`。

补充几条：

- **发版分两次**（`docs/00-PLAN.md` 7.2）：T2–T6d 做完发 0.4.0，T7–T13 做完发 0.5.0，各做一次 T14。发完 0.4.0 把版本号改成 `0.5.0.dev0` 再往下做。
- **浏览器测试**：发版脚本发现有 `tests/test_e2e.py`、`node` 和 Node 的 Playwright 时，自动设 `KB_E2E=1` 把浏览器端到端测试一起跑；条件不够时会说明没有跑。平时单独跑 `python3 -m unittest discover -s tests` 仍然默认跳过它们。
- **自动检查**：`.github/workflows/ci.yml`。项目放进 Git 仓库并推到 GitHub 后，每次提交自动跑全部测试、检查生成的副本和来源一致（`scripts/sync_templates.py` 之后 `git diff --exit-code`）、跑 `scripts/build_release.py --skip-tests --smoke`。改了打包流程要同步改它。
- **写服务器测试**：继承 `tests/test_server.py` 的 `ServerCase`（只有起服务、`call`、`upload` 这些准备和工具方法），**不要继承 `ServerTest`**（那是放用例的类，继承它会把它的用例再跑一遍）。

## 8. 遇到规格没写清的地方

按这个顺序决定：

1. 现有代码里类似的地方是怎么做的——照着做。
2. `docs/00-PLAN.md` 的取向：个人用、不过度设计、数据在本机、保真优先、宁可拦下也不外发。
3. 选改动最小、最容易撤回的做法，并在汇报里写明这个决定。

涉及第 4 节任何一条的，不要自己决定，停下来问。已经问过并定下来的写在 `docs/00-PLAN.md` 7.1（比如模型写的网址简介算外部内容、标签治理怎么对待私密文档），照做即可。

## 9. 做 0.6（T15–T24）时特别注意

范围和裁决：`docs/00-PLAN.md` 第 8 节和 7.3。任务：`docs/10-WORKPACKAGES.md` 的“0.6 工作包”。

1. **用例是规格。** `tests/vectors/*.json` 的期望值是人定的。实现和它不一致时改实现；确信期望值写错了，停下来在汇报里说明，不要自己改完当作通过。
2. **0.6 的功能都不调用模型。** 相关、回顾、排行、网址查找、回收站、敏感规则、提醒解析——任何一处出现模型调用都是做错了。测试里用假模型的调用计数为 0 来保证。
3. **不改状态库的表，不加状态值。** 需要存东西时先看 `docs/03-DATA-MODEL.md` 第 8 节有没有安排；没有就是不该存。
4. **私密过滤在计数之前。** 新接口返回的每一个数字（篇数、标签次数、网站计数）都要先按令牌的私密权限过滤再算。每个新接口至少一条“没有私密权限的令牌”的测试。
5. **回收站动的是用户的文件。** `put` 和 `restore` 用移动（`os.replace`，跨设备时先复制再删并校验），先写 `info.json` 再动状态库；中途失败时文件要么在原处、要么在回收站，不能两边都没有。路径检查按 `docs/08-SECURITY.md` 12.1。
6. **分数是起点。** `related` 的系数和门槛放在模块顶部的常量里，测试断言“谁排在谁前面”和理由文字，不断言具体分数（留出调参的余地）。
7. **样式已经有了。** 0.6 用到的类（`.weekline`、`.review`、`.rv-*`、`.rank*`、`.domains`、`.linkrow`、`.related`、`.rel-*`、`.why-here`、`.left-days`）在 `design/components.css` 末尾，已经同步进 `kb/web/app.css`。照着 `design/home.html` 的 I 区和 `design/admin.html` 的 K 区的结构写节点，不要另起类名。
8. **`kb/web/rules.js` 必须是纯函数**（不碰 `document`、`window`、网络），因为它要在 Node 里跑用例。
9. **每个任务完成时**：从 `tests/test_vectors.py` 的 `PENDING` 里删掉自己（如果在里面）；填 `docs/10-WORKPACKAGES.md` 里这个任务的状态块；把规格里“待实现”的标记改掉；汇报“做了什么 / 和规格不同的 / 没验证的”。
10. **这些不要做**（第 5 节和 7.3 已经否掉的）：输入框自动判断存还是搜、短输入自动加密、中心机问答、回顾的每周推送、相关的反方向和语义信号、新的缓存文件、新的后台页（回收站之外）。
