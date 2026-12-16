# 12 交接记录：新会话先读这一份

> 读者：接着在这个仓库里开发的 Agent。每个会话从零开始，不记得上一个会话；跨会话要记住的东西都写在这里。
> **规矩：每个任务做完、合进 `main` 之前，把这份文件的第 1 节和第 6 节更新一遍。** 仓库是公开的，这里不写密钥、令牌、邮箱和私密文档的内容。
> 最后更新：2026-12-16（T94 做完之后）。

## 1. 现在的状态

- **T94 做完了**（2026-12-16，主人说“都按建议做”）：删了 `scripts/kb_sync.sh` 和 `bench_gate.py`（连同 `tests/test_t48.py`）、示例库里旧的 QMD 技能、没人用的标志预览图；设计截图不进两种包；CI 用 Node 22。现在没有排着的任务：等主人照 14 验证、等 Firefox 商店的邮件（上线后把 Firefox 的装法改成从商店装）。`v0.9.0` 标签不补、Chrome 商店没提。
- **T93 做完了**（2026-12-15）：主人建了标签 `v0.10.0`（`3168582`）和 Release，**0.10.0 已经在 PyPI 上**（从 PyPI 装过一次，`kb --version` 和许可证都对）；Firefox 扩展 0.3.12 提交了商店、截图和源码包也传了，上没上线等邮件。文档里的装法改成了按包名装，`main` 上的版本号是 **0.10.1.dev0**。主人的五件事只剩“照 14 验证”和等商店的结果；`v0.9.0` 的标签补不补随他。下一步：主人说扩展上线了，就把 README、DEPLOY 5.3 里 Firefox 的装法改成从商店装。
- 最近发的版是 **0.10.0**（2026-12-15，T92）：`main` 上的版本号就是 `0.10.0`，扩展 0.3.12。**标签 `v0.10.0` 和 Release 等主人建**，打在提交说明以“T92：发版 0.10.0”开头的**最新**那个提交上（有两个：第二个改了许可证写法和扩展 ID）；建 Release 会把包传到 PyPI（主人说账号注册好了，可信发布者和 GitHub 的两个环境他也说做好了）。**下一个任务开工时先把版本号改成 `0.10.1.dev0`**（两处：`pyproject.toml`、`kb/__init__.py`），别让带改动的提交顶着 0.10.0。主人说“PyPI 传上去了”之后做 T70 里写的那几处（文档里的装法改成按包名装，`tests/test_rename.py` 那条拦截跟着放开）。
- 上一版 **0.9.0**（2026-12-11）；再上一版 0.8.0（2026-12-10）。0.6.0 及以前的包名是旧的。标签 `v0.7.0`（`6d159f0`）、`v0.8.0`（`ecaf021`）主人建好了。**标签 `v0.9.0` 和 Release 还没建，等主人建**：打在提交说明为“T72：发版 0.9.0”的那个提交上。发布 Release 会触发 `publish.yml`（往 PyPI 传）：主人还没在 PyPI 上登记可信发布者时那次运行会失败，不影响别的。浏览器扩展 0.3.4（0.8.0 里是 0.3.3）。状态库第 6 版。`v0.9.0` 定了只补标签、不建 Release（见第 2 节）。
- **主人要做的五件事写成了 `docs/15-OWNER-TODO.md`**（2026-12-14，主人要的）：顺序、每一步的命令、做完回头对 Agent 说什么。里面建议 `v0.9.0` 只补标签不建 Release，PyPI 上第一个版本发 **0.10.0**（0.9.0 之后的修复都不在 0.9.0 里）；这要主人点头，他说“发版 0.10.0”时照 T72 的做法发版（改两处版本号、README 写发版说明、告诉他标签打在哪个提交）。发布的步骤改了要同时改 `DEPLOY.md` 第 11 节和这一页。
- **T91（第七轮审核之后的修复）做完了**（2026-12-14，10 的 T91）。分三块只读审核（数据模型和升级路径、备份恢复回收站镜像的往返、可移植性和时间）：`kb.toml` 写错的私密规则、分类名、库外的数据目录在加载时就报错，体检列出不认识的键；手放进“仅本地”目录的文件、放回的文档、清单索引页不再漏私密；确认入库只改头部；备份里的队列、权限、清旧包；等锁用单调时钟、Windows 上不 `os.kill`、IPv6、UTF-8；提醒跨夏令时算对（网页带时区名）；语义检索没跑成时照实说。扩展没动，仍是 **0.3.11**。没做的列在 10 的 T91 状态块里。现在没有排着的任务：等主人做他留到最后的事（`v0.9.0` 标签和 Release、PyPI、Firefox、许可证、照 14 验证），或者说“按 T<n> 开工”、“再审一遍”。**提交 Firefox 商店时用 `make ext` 打出来的包（现在是 0.3.11），不是 0.9.0 发布包里的 0.3.4。**
- **T90（第六轮审核之后的修复）做完了**（2026-12-14，10 的 T90）。先做了 T89 留下的几件（同步子进程有时限、删掉的文档马上搜不到、私密名字不进日志），再分三块只读审核（网页和扩展、大库和 Agent 一侧、文档打包测试）：部署文档让 `kb watch` 监视待审核草稿目录的那一步和验证清单里照做会卡住的四步；网页十来处竞态和错误路径；MCP 的提示、上限和参数检查；同步不排队空跑、备份换到同步线程、概览不重读日志；CI 装全可选依赖；扩展升到 **0.3.11**。没做的列在 10 的 T90 状态块里。
- **T89（第五轮审核之后的修复）做完了**（2026-12-13，10 的 T89）。主人说“继续打磨，全面代码审核，梳理架构、目录、代码、流程、功能”。分四块只读审核（代码结构和文档、入库到检索的边角输入、第一次上手、接口和冷门模块），核实后修了：Windows 换行的头部（私密来源会漏给外部模型）、分隔线开头的文档、正文里的 `charset=`、提醒的时区和“9点 3号楼”、带括号的网址、ID 的格式、改分类盖掉同名文件；三句重复的提示收成一处、删掉没人用的函数和样式、四处私密判断统一；没密钥时后台有提醒、命令行帮助中文化、网页不露 `_links`/`_memo`；坏网址不让整批失败、落单的代理字符回 400、`kb.toml` 坏时不存设置、镜像只提交自己生成的文件、推送报错不带地址；扩展升到 **0.3.10**。没做的（模块搬家、同步子进程超时、私密标题进服务日志等）列在 10 的 T89 状态块里。
- **T88（第四轮审核之后的修复）做完了**（2026-12-13，10 的 T88）。主人又说了一次“继续打磨，再全面审核一遍”。分四块只读审核（并发和崩溃恢复、安全、网页和扩展的使用流程、命令行加打包和模板），核实后修了：拿不回写入锁就停（`LockLost`）、一个库只能起一个 `kb serve`（`.kb/serve.lock`）、开着服务不能 `kb restore --force`、回收站放进放回中途断掉能重做；`.docx` 的检查、网址问号后面的不进提示词和日志、恢复时查清单；命令行十几处（没有终端、类型写错的配置、几个参数的下限）；网页二十来处（离开前先问、结果行跟着变、坏的深链接）；扩展升到 **0.3.9**。
- **T87（第三轮审核之后的修复）做完了**（2026-12-12，10 的 T87）。主人说“继续打磨，再全面审核一遍”。分四块只读审核，核实后修了：没有私密权限的那一方还能看到私密东西的四处（`related` 接口、只在头部标私密的文档、任务列表、`/v1/status` 的路径）、入库存储七处（“已失效”的文档、被拦下的节选重试、MHTML 编码、恢复预检等）、服务端和命令行不出 500 不出栈的十来处、网页九处、扩展升到 **0.3.8**、文档对不上的 11 处。
- **T85（用词统一）和 T86（分类改成“仅本地”后旧文档也标私密）做完了**（2026-12-12）。主人说“都做”。用词表在 06 末尾，新写的界面文字照它；扩展现在是 0.3.7。T84 状态块里“没做、留着”的这两条已经不欠了。
- **T84（再审一遍之后的修复）做完了**（2026-12-12，10 的 WP20）。主人说“全面代码审核，发现问题就修”，分六块审、核实后修：私密的统一判断、命令行报错、服务端加固、入库不丢草稿、网页和扩展（0.3.6）的一批细节。当时留着的两条（文案统一、“仅本地”回头标记）后来在 T85、T86 做了。状态块里有完整的清单。
- **全面审核之后的 T77–T83 全部做完了**（10 的末尾“全面审核之后”）。主人 2026-12-11 说“按 T77–T83 排进去并开工”，按编号顺序做，不用再问。T77（九处会丢数据或泄露的）、T78（服务不被一条输入拖死）、T79（敏感扫描和注入检查补漏）、T80（对账、备份和长任务不挡路）做完了，**T81（两万篇也顺手）、T82（路由表、错误的 `code`、日志、依赖下限、网页的 `latest`/`poll`）也做完了**；**T83（网页和扩展的打磨，扩展升到 0.3.5）也做完了**。之后的 T84–T87 见上面几条。
- `main` 上 CI 是绿的。CI 现在两项：3.11（只跑测试）和 3.12（测试、web-ext lint、ruff、打包）。主人 2026-12-11 说“检查整个项目功能做完没有，继续完成开发”：对着 01 的功能清单查过，都实现了；把记在各处“没验证的 / 另开任务”里、不用等主人就能做的缺口排成 T73–T76 做完了（没密钥时说清楚、批量操作中途失败的提示、打包警告和 CI 里的 lint、按标签筛不够数时多要），在 10 的末尾“0.9.0 之后”。还留着没做的（都要主人先定，或者规格明说不做）列在那一节开头。T64–T72 都做完了（按标签查找的“或”和“不带”；后台疑似重复翻页、体检缓存、合并进度；全部标签多选和跨页多选；`kb doctor --fix`；两万篇提速；扩展里只有 `srcset` 的图片；发布到 PyPI 之前要改的（第一半）；Firefox 上架之前要改的；发版 0.9.0 和给主人的验证清单），各自的状态块在 10 的末尾“0.8.0 之后”。主人说“按 T<n> 开工”才开始新的。
- 主人 2026-12-11 说：功能做完了再去真实环境验证。要主人动手的验证收成了一页 `docs/14-VERIFY.md`（T72）；主人发回结果时按那一页的编号对，修完把那一项从 14 里划掉或改写。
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
- 包在 PyPI 上了（0.10.0，2026-12-15 主人传的）：提示和文档里按包名装（`pip install "pkbs[all]"`），从源码装留作另一种装法。
- 0.6.0（包名 `agent-kb`）没有人装过，还在开发阶段：不用为它做兼容和迁移。
- 多机两种方式都要：在线客户端和 Git 镜像。
- 文档默认可以发给外部模型接口；不能外发的私密内容按分类设“仅本地模型处理”。
- 敏感信息命中时拦下来让用户处理，用户可以选不发或打码。
- 保险箱只有一条规则：明文只在用户的浏览器里出现，服务器、数据库、大模型、向量索引都只见到密文。主密码只在浏览器扩展和命令行里输入（网页解锁要显式打开 `[vault] web_unlock = true`）。
- 名字是 pkbs，包名也是 `pkbs`（T25）。命令 `kb`、配置 `kb.toml`、导入名 `kb`、数据目录 `.kb/` 不改；文档里的默认目录是 `~/pkbs`、`~/.config/pkbs/`（旧的 `~/.config/agent-kb/env` 只有 `kb_sync.sh` 读，T94 删了那个脚本之后不再认）。
- 许可证：**AGPL-3.0，或以后的版本**（`AGPL-3.0-or-later`），版权人写 pkbs（主人 2026-12-15 定的）。
- Firefox 扩展的 ID：`pkbs@pkbs.ai`（主人 2026-12-15 定的）。**主人 2026-12-15 已经把 0.3.12 提交到 Firefox 商店（在商店里列出）：ID 从此不能改，0.3.12 这个版本号不能再传，下次改扩展必须升到 0.3.13 以上。** 商店页的地址尾巴是 `pkbs-收藏`；上线没上线、审核有没有来信等主人说。
- PyPI 上第一个版本发 0.10.0；`v0.9.0` 只补标签、不建 Release。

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
4. `make e2e`（全部测试连浏览器，这个环境里约 16 分钟；不带浏览器的 `make test` 约 12 分钟）。提交前 `make lint`（`pip install ruff`）。只改了文档或后端小处时可以先跑相关的那几个文件，但合并前要全量跑一次。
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
- `make e2e` 在这个环境里一轮约 16 分钟：放后台跑、输出进日志，前台的等待一次最多 10 分钟，要等两次。跑的时候别改 `kb/`、`tests/`、`docs/` 下的文件（测试是现读的）。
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

- 项目声明支持 3.11，本机默认是 3.13：f 字符串的表达式里不能有反斜杠、不能用和外面一样的引号（3.12 才行）。`tests/test_t77.py` 用分词器拦这两种写法，CI 有 3.11 那一项。想在本地真跑 3.11：`python3.11 -m venv <目录>`，装 `trafilatura markdownify lxml pynacl`，用它的 Python 跑 `-m unittest discover -s tests`。
- 测试里别换 `os.name`（`mock.patch("kb.x.os.name", …)` 换的是整个 `os` 模块的）：3.11 的 pathlib 会真去建 `WindowsPath` 然后报错。模块里放一个 `POSIX` 常量，测试换它（`kb/fix.py`）。
- `pipeline.write_atomic` 的临时文件名每次不同（T77）；`process_source` 里按来源、按内容哈希排队（`keyed_lock`），同样内容的第二份要等第一份整个做完。别在拿着这两把锁的时候再去处理另一个来源。
- 网页里 401 不再重画页面（T77）：`api()` 只弹 `loginDialog(true)`，`state.me` 留着。`route()` 不清带 `keep` 类的遮罩（`sticky` 的对话框、登录框）。有没保存内容的地方往 `state.unsaved` 里加一个“现在有没有”的函数，关掉时删掉。
- 写入锁会在抓取、调模型时让出去（T80，`pipeline.outside_lock`）：在 `_process_locked` 里加新的“先读状态库、后面再写”的逻辑时，写之前调一下 `settle()`；新加慢的步骤（联网、调模型）时包进 `outside_lock()`。测试里要看“这时候锁有没有人拿着”用 `manage.lock_holder(cfg, "write")`（同一个进程里另开一个文件描述符去试，试得出来）。
- `Store.upsert` 现在自己开事务；调用方已经开着事务时（`scripts/bench_scale.py` 成批写）并进去，不再 `BEGIN`。只改几列用 `Store.patch`，别再写 `upsert(**{**dict(r), …})`。
- 判断私密用 `tags.private_doc`，别再直接比 `r["privacy"]` 或 `h.get("privacy")`（`related._prep` 那张按头部建的表是例外，出结果时再过一遍）。
- 注入补查（T79）会让长文档多调几次模型：每篇最多 `[pipeline] injection_batches` 批。测试里的假模型（`tests/support.py`）对“入库检查员”那种请求只认 `MODEL-ONLY-INJECT`；要断言“只调用了一次模型”时文档里别放长段落（一段超过约 `显示字数 + 200` 字就会触发补查）。
- `sensitive.hint`（短输入的提示）和网页的 `rules.js` 是两份实现，`tests/test_vectors.py` 逐条对照：改 `sensitive.py` 的规则时两边一起改。整篇扫描和短输入提示对“只有私钥开头一行”的判断故意不同（前者不算，后者提醒）。
- 跑命令时日志路径里用了没设的 shell 变量，文件会写到根目录（这次留下了一个 `/ut.log`，这个环境不让删根目录下的东西）：路径写全。
- 写正则时想一下“一长串同样的东西”会不会让它反复试（T78）：连着几个可空的量词（`\s*x?\s*`）、`[^>]+` 后面跟一个可能永远不出现的字符，都会按平方或立方变慢，Python 的正则算的时候别的线程也动不了。办法：给长度加上限、用占有量词（`{0,1000}+`，3.11 起有）、先把输入收短。`tests/test_t78.py` 的 `RegexTest` 是样子。
- `kb serve` 用的是 `server.Server`（连接有上限），测试基类 `ServerCase` 用的还是标准库的 `ThreadingHTTPServer`；要测连接上限、超时的继承 `tests/test_t78.py` 的 `LimitsCase`。请求处理里读正文一律走 `Handler._read`（有期限），别直接 `self.rfile.read`。
- `remind.client_tz` 现在对不是数字的 `tz_offset` 抛 `KBError`（以前返回 None）。
- 敏感扫描的命中现在可以外圈重叠（“账号密码”里夹着“接口密钥”）：要位置就用 `Finding.span`，别假设 `start`/`end` 不相交。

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
- 真跑 `kb restore` 这类会建索引的：先 `kb init` 出项目内的 `.qmd`，在那个目录里跑，跑完看一眼 `~/.cache/qmd/index.sqlite` 的修改时间没变（T48 就是这样确认没碰全局索引的）。`qmd` 的模型在 `~/.cache/qmd/models`（约 900 MB，已经下好了），所以不要换 HOME 跑 qmd。
- 测试里造很多标签：用 `t001`、`t002` 这种顺着编的名字，体检会把它们成组列成“疑似重复”（字面很接近），数字全乱。用哈希起名（`"x" + sha256(...)[:9]`），1200 个时 0 组重复（T49 的 `AdminE2E.test_tags_big`）。
- 后台“标签”页（T50）一次只显示一张卡片，别的卡片带着 `hidden`。浏览器测试要点、要填某张卡片里的东西，先切过去（`tests/e2e/admin.js` 的 `tagTab`），或者直接打开 `#/admin/tags/single` 这样的地址；读文字、数行数不用切。“找标签”有防抖，填完要等那张卡片的 `data-q` 变成这个词（`tagFind`），不然会点到马上被换掉的按钮。
- `tests/test_frontend_static.py` 按字面查 `kb/web/app.js` 里的几处写法（`TABS`、`Admin()` 的分发表如 `tags: () => Tags(page, param)`）。改了这些地方，只跑相关的浏览器测试是查不出来的；推之前跑一遍全部（T50 就是推上去才发现）。
- 浏览器测试读 `.pager` 这类按钮和文字挨着的地方，`textContent` 中间没有空格（“共 5 个上一页1 / 2下一页”）。要比较整句，按子节点取文字再用空格接起来（`tests/e2e/admin.js` 的 `tags_big` 里的 `pager`）。
- 加了 `kb/*.py` 模块、改了模块之间的 `import`、在 `kb/web/`、`extension/`、`scripts/` 里加了文件，或者加了接口、子命令：`tests/test_docs.py` 会要你同时改 02 第 3 节、05、README（T53）。依赖一栏写包内模块名，函数里才导入的写在“延迟”后面。
- 加接口（T82 之后）：在 `kb/server.py` 的路由表里加一个 `@api("方法", "路径正则")` 函数，参数是 `(h, app, who, q, m)`；读正文用 `h._body()`（带幂等键时 `dispatch` 已经读过，会原样再给）。同一个方法、同一个路径只能对上一行（`tests/test_t82.py` 的 `test_table_is_unambiguous` 里把新路径加进去）。`tests/test_docs.py` 会要求新路径写进 05。后台接口还在 `webadmin.route` 的 if 链里。
- `kb serve` 里要打日志用 `server.log.info / warning / error`，不要 `print(..., file=sys.stderr)`：记录器每次写到“现在的” `sys.stderr`，测试里 `contextlib.redirect_stderr` 接得到。
- 网页里新的列表用 `latest()`、新的轮询用 `poll()`（06 的 1.5），不要自己记序号和 `setTimeout`；新的浮层要把关闭函数放进 `state.open`。浏览器测试里要让页面的定时器快进，用 `page.clock.install()` 再 `fastForward`（装了之后页面里的 `setTimeout` 不会自己走，放在场景的最后用）。
- 限时的测试（`tests/test_t78.py`）在 CI 上比这里慢约四倍：这里跑 2.4 秒的在 CI 上是 9.6 秒。新加限时断言时在本机要留出五倍以上的余量。
- 头部索引的缓存现在是两个文件（T81）：`.kb/tags.json` 加 `.kb/tags.json.log`。测试里想“清掉缓存”要两个都删，再清 `tags._loaded`、`tags._memory`；只删基准文件时 `.log` 会被当成没有基准、整份重建，结果是对的，但测的就不是你想测的那条路。往 `TagInfo` 加字段时，`TagIndex._count` 和 `shape()`（`tests/test_t81.py`）都要加上，不然“只重算涉及的标签”和从头建会悄悄不一样。
- 流程卡工具是另一个进程，`contextlib.redirect_stdout` 接不到它的输出（T81 写测试时踩的）：要看“未变化 N”就在测试里直接调 `enrich.main()`（`mock.patch.object(sys, "argv", …)`，带 `--base-url`、`--model` 和 `OPENAI_API_KEY=EMPTY`）。
- 只按标签列出（`search._listing`）先按头部筛、再按检索文件里的值筛（T81）：以后在 `find` 里给 `mode == "tag"` 加新的筛选条件，要加进 `row_ok`，不然凑不够数；`head_ok` 里只放头部说了算的（天数、默认不出现的类型），分类、类型、可信度以检索文件为准，不能放进去（`tests/test_find_tag.py` 里有一篇头部和目录不一致的文档兜着）。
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

- 浏览器测试里要读文档（`/v1/docs/<id>`）：测试不跑同步，入库后要自己写一份检索文件（`tests.test_find_tag.ready`），不然是 404“先运行 kb sync”。要用到排队的任务（网页上传文件、扩展存页面）时，测试里没有队列线程：照 `PolishE2E.run_case` 用 `Popen`，浏览器跑着的时候在循环里 `queue_next()` + `_run_task()`。
- 给 `ExtensionE2E` 加用例时不要另写一个继承它的类（会把它的二十来项再跑一遍）；要改服务器设置就在用例里直接改 `self.app.scfg`。
- 网页的 `h()` 把 `value` 设成属性值而不是 HTML 属性：浏览器测试里 `input[value="dev"]` 选不到，要在页面里用 `.value` 比。
- `Element.replaceChildren(null)` 会画出“null”四个字：可有可无的节点用 `...(x ? [x] : [])`。
- HTTP 头里不能放中文（`http.client` 按 latin-1 编）；测试里造请求头用 ascii。
- `ruff --fix` 会删掉“这里没用、但别的模块从这里导入”的名字（`pipeline.key_missing` 给 `server` 用）。这种导入后面写 `# noqa: F401`；跑完 `--fix` 要把全部模块导入一遍再提交。
- 网页里在 `keydown` 处理函数里直接弹对话框，同一下按键冒泡到 `document` 会被对话框自己的 Esc 处理关掉：要 `setTimeout(…, 0)` 再弹（T84 的“清空前确认”）。
- 改了 `kb/` 里谁导入谁，`tests/test_docs.py` 会拿 02 第 3 节的“依赖”栏对：函数里的导入写在“延迟”后面。
- “私密未处理”（`blocked_private`）是 T35 定的状态：被拦下的草稿选了“不外发”而没有本地模型时停在这里，`privacy = local` 记在这一行上，同一个来源以后再来也不外发（`tests/test_remember.py`）。别为了“保住草稿”让它留在 `blocked_sensitive`，那样私密就记不住了。
- 只在文档头部标了私密、状态库没标的文档（手工改的、标到一半断了）：凡是“这篇是不是私密”的判断都用 `tags.private_doc` / `tags.private_ids`，不要只看 `r["privacy"]`。T84 修了检索这一边，T87 才补上后台、改分类、确认入库这一边。
- 状态是 `gone`（已失效）的行可能指着一份还在的文档：要护着已有文档的地方用 `pipeline.keeps_doc(row)`，不要自己列状态。
- 浏览器测试里扩展被授予了 `<all_urls>`，看不出它申请了哪个源；这类只能对源码做断言。
- 让子任务“只读审核”时说清楚：不许运行会调模型的命令（`kb sync`、`kb doctor`、`kb add` 不带 `--no-llm`）。T84 有一个子任务在临时库里跑了，向外部模型接口发了两次请求。
- 同一个知识库只能起一个 `kb serve`：`manage.serve_lock` 拿 `.kb/serve.lock`（flock）。测试里要起第二个服务的，用另一个临时库。`kb restore --force` 也试这把锁。
- 写入锁让出去之后拿不回来抛 `search.LockLost`。凡是“接住异常记成处理失败”的地方（`_process_guarded`、`_run_add`、`run_batch`）都要先 `except LockLost: raise`，新加这类地方照做。
- 给模型的提示词和日志里的网址用 `convert.bare_url`（去掉问号后面的），那里常带令牌。
- 网页：`element.replaceChildren(null)` 会画出“null”四个字，可有可无的子节点收进数组再 `.filter(Boolean)`。
- 网页换页现在会先看 `state.unsaved`：浏览器测试里改了输入框又直接 `page.goto` 同一个页面的别的 hash，会弹“离开这一页？”。要么先保存，要么点掉对话框。
- `make lint` 只查 `F` 类。新写的函数用了没导入的模块，单跑那几个测试看不出来（T88 的 `store.py` 少了 `import json` 就这样推到过分支）：提交前跑 `make lint`。
- 测试用的服务（`tests/test_server.py::ServerCase`）把自动同步关了（`auto_sync_seconds = 0`）：断言“索引约 N 秒后更新”这类话之前先看那个服务的设置。
- `convert.decode_bytes` 默认会在内容里找 `charset=`（网页要这样）。用户自己的 Markdown、纯文本、清单要传 `meta=False`，不然正文里提到 `charset=gbk` 就按 GBK 解。
- 写进“网址”文档的每一行都要过 `quick.row_url`，不然带空白或括号的地址下次读不回来。
- `KBError` 带的状态码字段叫 `code`，不是 `status`。
- 改了 `kb/` 里模块之间的导入（包括函数里的延迟导入），02 的依赖栏要跟着改，`tests/test_docs.py` 会对。
- 让子任务“只读审核”，写了“不许运行会调模型、联网的命令”还不够：T89 有一个照样在临时库里跑了 `kb doctor`、`kb sync`、`kb add`（它自己把出网拦了）。要写成“不许运行任何 `kb` 命令和 `python -m kb`，只许读文件和在进程内调纯函数”。
- 备份任务归同步那个线程（`store.queue_next(sync=True)`）：测试里要自己取备份任务时带 `sync=True`。
- `search.find` 会按状态库去掉已删除、已挪走的结果（`_still_there`）：测试里造检索结果时，`metadata.id` 要么在状态库里是已入库、路径对得上，要么干脆不在状态库里。
- `search.py` 里给命令行写的提示，MCP 会经 `mcp.WORDS` 换成工具的写法：加了新的带 `--参数` 的提示要在那张表里补一行。
- 模板 `AGENTS.md` 里“交草稿”那一句和 `initkb.CONTRIBUTE` 是逐字对的（客户端要换掉它）：改一边要改另一边，`tests/test_t90.py` 会拦。
- `replaceChildren(..., 条件 ? 节点 : null)` 会画出“null”：app.js 在 T88 修过，扩展的 `popup.js` 到 T90 才修。新写的都收进数组再 `.filter(Boolean)`。
- 等锁用 `time.monotonic()`（T91）：测试里换掉 `manage.time` 的假时钟要带 `monotonic`，不然 `AttributeError`。
- `[paths]` 的目录必须在知识库目录里面（T91）：测试里别把 `library` 指到临时目录外面；`kb.toml` 的分类名用宽规则 `config.CATEGORY_DIR`，网页新建的仍用严的那条，别混。
- 提醒里凡是“某天几点”都经 `remind._wall(d, local)`（T91）：`local=True` 是用机器的时区，按墙上的钟换算；直接对带固定偏移的 `datetime` 加天数，跨夏令时会差一小时。
- 流程卡工具自己不读 `kb.toml`：哪些目录是“仅本地”靠 `kb sync` 传 `--local-only-dirs`。单独运行工具时不带这个参数，手放的文件就按头部算。
- `trash.restore` 报 409 的那句话、`store.by_key` 的键都有旧测试逐字对着，改之前先搜。

## 6. 还没验证、欠着的事

**要主人动手验证的事收在 `docs/14-VERIFY.md`**（T72）：按“在哪做”分组、排了先后，每项写了做什么、看到什么算过、没过发回什么。主人发回结果时，按那一页的编号对。按任务记的细账在 README 各版“没有验证的部分”、`docs/DEPLOY.md` 第 10 节和 10 里各任务状态块的“没验证的”。以后每个任务做完：要主人验证的加进 14，开发者才关心的加在下面。

14 里放不下、开发者才关心的：

- T91：夏令时只用进程里的 `TZ` 和时区库测过；Windows、macOS、IPv6 的几处没有真机；清单索引页和备份的几处只在临时库上测过；审核里有五条没核实（见 10 的 T91）。
- T90：性能的数字是在临时库上量的；同步子进程超时没有用真的 `qmd` 试；备份换线程没有在大库上看；手机上命令菜单避开键盘没有真机看过；网页和扩展的大多数改动只有看源码的断言。
- T89：提醒的时区只用模拟的时区测过，没有在中心机和手机时区不同的真实环境里试；GitHub 和推送的报错用的是假响应；镜像“只提交自己生成的文件”没有专门的测试；扩展 0.3.10 的“去设置”按钮和网页放大的点按范围只有看源码的断言。命令行帮助中文化靠改 argparse 的内部标题，以后的 Python 如果改了这几个词，帮助会退回英文（不影响功能）。
- T88：`serve.lock` 和 `LockLost` 只在本机用线程和子进程测过，没有在主人的机器上真的开两个 `kb serve`、或者开着服务跑 `kb restore --force` 试；Windows 上没有 `fcntl`，这把锁不起作用。扩展 0.3.9 的几处和网页的头像菜单、登录后回原地址、手机上的提示条只有看源码的断言。审核提到“后台体检的输出可能带私密文档的路径”，没有复现也没有改。
- T87：扩展 0.3.8 申请权限的源不带端口了（`http://主机/*`），Firefox 上带端口的中心机地址能不能连上没在真实浏览器里试（14 的 3.1）；没连上时交回权限、弹窗读不到页面时交地址也只看了源码。审核指出而**没改**的一条：`pipeline.outside_lock` 让出写入锁之后拿不回来（另一个进程连续占着约 15 分钟）时，`server._run_add` 把这一条记成失败后，这一批剩下的在没有跨进程锁的情况下继续跑——只读了代码，没复现；要改的话给“拿不回锁”一个单独的异常类型，碰到就中止整批。
- T84：扩展 0.3.6 的 Firefox 申请权限、内嵌框架里的选区、Chrome 的 PDF 查看器都没有在真实浏览器里试（14 的 2.2b、3.1）；请求头总期限没在反向代理后面试；`kb restore --force` 没有对着开着的 `kb serve` 试；新加的“命令里的密码”规则在真实笔记上的误拦率不知道。
- T86：大分类一次标完的耗时没量过；真的 QMD 里是不是马上搜不到没试（14 的 1.7b）。T85：`design/` 的样稿没有跟着改字。
- T83：可访问性只测了键盘和属性，没有用读屏软件听过；扩展 0.3.5 的“角标不卡住”没有在真实的 Chrome 里让后台脚本真的被停掉试过，Firefox 没试；静态文件的 304 和 gzip 没有在反向代理后面看过。逐页扫“没有名字的输入框”只扫了后台十页。
- 界面只有开发者自己对着样稿看过。
- T81：`[qmd] lex_daemon` 默认关，对真实的 QMD 常驻进程没试过（14 的 1.3 有一步让主人对结果）；主人说结果一样之后把默认值改成开、改 02 的配置表和 04 第 11 节。“改一篇之后刷新索引”两万篇上是 0.2 秒，没到规格写的 50 毫秒，原因在 10 的 T81 状态块。
- T80：让出写入锁只在本机用两个线程、同一个进程里测过；没有真的开两个进程（`kb serve` 加一个终端里的 `kb add`）对着同一篇文章抢。“回来发现被动过就重做”会多调一次模型。`kb add` 多线程那条路没有让锁（工作线程没登记），一大批文件入库时别的写入仍然要等整批做完。对账没有在真实的老库上跑过；`no_record` 补出来的记录没有相似度指纹，下次查重时会补算。Windows 上没有文件锁，这些都不适用。
- T79：新加的密钥格式都是照公开文档里的样子拼的假值测的，没有拿真令牌试过；注入补查只对着假模型测了流程，真模型对 600 字一片的判断准不准没量过，误报多的话把 `injection_batches` 调成 0 就只剩规则。补查按“每片 600 字”切，一句指令正好被切在两片中间时模型可能认不出（规则查的是整段，不受影响）。
- `pkbs` 环境的启动脚本只手工跑过，没有在一个全新的会话里验证。`scripts/kb_sync.sh` 在临时库上真跑过一次（T48），没有在主人的定时任务和真实的远端仓库上跑过。
- T71（Firefox 上架的准备）：没有提交过，审核会问什么没有经历过；DEPLOY 11.2 里表单每一栏的叫法是照 Mozilla 的文档写的。给审核人的七条命令在这里的新虚拟环境里走过（从本地源码装的，没有真的从 GitHub 装）。**不配模型时存整页是失败的**（服务器去调模型、得到 401），能用的是收藏网址和保险箱——给审核人的话里照实写了。扩展的 ID 第一次提交之后就永远改不了。
- 文档只清了能机械判断的过期标记（T28）。02 第 3 节按代码重写过，模块、依赖、文件清单、接口路径、子命令由测试对着代码查（T53）；“职责”这类文字测试管不到。03–08 正文逐句对过一遍代码（T54），建表语句和 02 第 5.2 节的配置表由测试查；01、09、DEPLOY、README、CONTRIBUTING、11 也对过（T57），文档里写的命令选项、kb.toml 片段、make 目标、测试文件由测试查；09 第 2、3 节的旧清单只在节开头列了和实际不同的名字。改到哪一节，就顺手把那一节对一遍代码。
- 公众号、CSDN、掘金、知乎的代码块规则仍然只有手写样本（这个环境取不到页面，不要绕）。主人照 14 的 2.2 发来页面之后，按 `tests/samples/code/README.md` 做成样本再改规则。
- 造出来的库和真实库不一样：标签名是哈希或拼音节拼的，正文指纹彼此很近（“内容相近”会圈进大半个库）。09 第 7 节的数字都是这种库上量的；主人照 14 的 1.3 发来真实库的数字之后再决定要不要动头部索引（现在每次查询主要花在把每个文件 `stat` 一遍）。
- 命令行每次新进程都要读一遍缓存文件（两万篇约 0.5 秒），T68 没动；要快得换缓存的格式。
- 后台批量操作中途失败时前面的不回退，T74 起提示会说做到第几批。`kb serve` 开着时跑 `kb doctor --fix`、两个页面同时合并标签，都没有并发测试。
- `test_web_ext_lint` 在这个环境里是跳过的（没有全局装 `web-ext`），CI 里 T75 起真的跑；`publish.yml` 没有在 GitHub 上跑过。
- `kb/` 下新加放数据的目录时，要加进 `pyproject.toml` 的 `packages`（名字以点开头的加进 `package-data`），`tests/test_t75.py` 会拦。
- 没有密钥的判断（`llm.key_missing`）要解析主机名才知道“是不是自己的机器”：只在没有密钥时才解析。测试里要造“公网、没密钥”的配置，地址写成 IP（比如 `https://8.8.8.8/v1`），不要写域名。
