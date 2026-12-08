# 给在这个仓库里写代码的 Agent

这是 pkbs（命令行 `kb`）的源码仓库，不是一个知识库。`kb/templates/AGENTS.md` 是 `kb init` 发给知识库目录的检索规则，
它约束的是“用知识库的 Agent”，不约束在这里开发的你。

- **先读 [docs/12-HANDOFF.md](docs/12-HANDOFF.md)**：现在做到哪了、仓库主人定过的事、这个环境的限制、踩过的坑。每个任务做完要更新它。
- 环境、常用命令、目录、哪些文件是生成的：见 [CONTRIBUTING.md](CONTRIBUTING.md)。
- 规格的优先级、任务怎么做、怎么报告：见 [docs/11-AI-DEV-GUIDE.md](docs/11-AI-DEV-GUIDE.md)。任务和各自的状态块在 `docs/10-WORKPACKAGES.md`。
- 每个改动带测试。`make test` 全过才算完成；动了网页或扩展的再跑 `make e2e`。
- 测试不碰真实网络、本机的全局 QMD 索引和真实模型；不要在这个仓库里运行会改真实知识库的 `kb` 命令。
- 改了 `design/*.css`、`kb/web/sodium.js`、`kb/web/vault.js`、`kb/codeblocks.py` 的规则之后运行 `make sync`。
- 模板直接改 `kb/templates/` 下的文件，那里是唯一的一份。
- 用户看得到的文字用中文短句；报告分“做了的 / 和规格不同的 / 没验证的”。
- 提交到 `claude/<主题>` 分支；CI 变绿后快进合并到 `main`（仓库主人已同意）。打标签、建 Release 由仓库主人来做。
