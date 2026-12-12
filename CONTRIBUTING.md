# 开发说明

这个仓库是 pkbs（命令行 `kb`）的源码。用法见 [README.md](README.md)，部署见 [docs/DEPLOY.md](docs/DEPLOY.md)，
规格和任务见 `docs/00`–`docs/14`（改代码前先读 [docs/12-HANDOFF.md](docs/12-HANDOFF.md) 和 [docs/11-AI-DEV-GUIDE.md](docs/11-AI-DEV-GUIDE.md)）。

## 准备环境

需要 Python 3.11 以上。浏览器测试另外需要 Node 22 以上和 Playwright；检索相关的一项测试需要 `qmd`，没装会自动跳过。

```bash
python3 -m venv .venv && . .venv/bin/activate
make install                      # 等于 pip install -e ".[dev]"
npm install -g playwright && npx playwright install chromium   # 只有跑浏览器测试才需要
```

## 常用命令

| 命令 | 做什么 |
|---|---|
| `make test` | 全部测试，浏览器测试跳过。不联网，不调用真实模型 |
| `make e2e` | 连浏览器测试一起跑；截图在 `tests/e2e/_out/` |
| `make lint` | 静态检查：没用到的导入和变量、写错的名字（要先 `pip install ruff`；CI 里有同一步） |
| `make sync` | 同步样式、加密代码和代码块规则的各份副本（见下） |
| `make accept` | 在临时知识库里把入库、检索、服务、备份、提醒走一遍，出一份报告（`scripts/acceptance.py`）。不带参数时不用模型 |
| `make build` | 打发版包并冒烟，产物在 `dist/`。先跑全部测试（条件具备时带浏览器），输出在系统临时目录的 `pkbs-build-tests.log`，没通过时打印最后 60 行 |
| `make ext` | 打浏览器扩展的 Chromium、Firefox 两个包 |

## 目录

| 路径 | 内容 |
|---|---|
| `kb/` | 程序本体；`kb/web/` 是网页，`kb/templates/` 是 `kb init` 复制出去的模板（唯一的一份，直接改） |
| `extension/` | 浏览器扩展 |
| `design/` | 设计规范、样稿和样式的源文件 |
| `docs/` | 规格、任务和部署文档 |
| `tests/` | 测试；`tests/e2e/` 是浏览器流程，`tests/vectors/` 是规则的验收用例 |
| `scripts/` | 打包、同步、验收、测速脚本；`kb_sync.sh`、`bench_gate.py` 是给知识库目录的定时任务用的 |
| `examples/kb/` | 示例知识库：两篇示例文档和检索评测样例 |
| `AGENTS.md`、`CLAUDE.md` | 给在这个仓库里写代码的 Agent 的规则（给知识库用的那份在 `kb/templates/`） |

## 几条容易踩的规矩

- **有些文件是生成的，不要手改：** `kb/web/app.css` 来自 `design/tokens.css`、
  `components.css`、`web.css`；`extension/` 里的 `tokens.css`、`ui.css` 来自 `design/tokens.css`、`ext.css`，
  `sodium.js`、`vault.js` 来自 `kb/web/`，`lib.js` 里 `KB_CODE_RULES` 两个标记之间来自 `kb/codeblocks.py`；
  `extension/manifest.json` 来自 `manifest.base.json` 和 `manifest.chromium.json`。改了来源之后跑 `make sync`（清单是 `make ext`），
  CI 会检查两边一致。
- 测试不能碰真实网络、本机的全局 QMD 索引和真实模型。
- 每个改动带测试；用户看得到的文字用中文短句。
- 版本号在 `pyproject.toml` 和 `kb/__init__.py` 两处，扩展的在 `extension/manifest.base.json`。
