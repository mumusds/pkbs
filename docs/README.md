# 文档索引

从 `00-PLAN.md` 读起：它说明项目是什么、现在做到哪一步、接下来做什么、不做什么，并列出其余每份文档的用途。

| 文件 | 内容 |
|---|---|
| `00-PLAN.md` | 整体方案（总纲） |
| `01-PRD.md` | 产品需求 |
| `02-ARCHITECTURE.md` | 架构和模块 |
| `03-DATA-MODEL.md` | 数据模型 |
| `04-PIPELINE.md` | 入库流程和算法 |
| `05-API.md` | HTTP 接口、命令行、MCP |
| `06-FRONTEND.md` | 网页前端 |
| `07-EXTENSION.md` | 浏览器扩展 |
| `08-SECURITY.md` | 安全设计 |
| `09-TESTING.md` | 测试和验收 |
| `10-WORKPACKAGES.md` | 开发任务：T0 到现在的每一个任务和它的状态块（做了的 / 和规格不同的 / 没验证的） |
| `11-AI-DEV-GUIDE.md` | 给 AI 开发者的工作指南 |
| `12-HANDOFF.md` | 交接记录：现在做到哪、定过的事、环境的限制 |
| `13-TRIAL.md` | 用 40 篇真实网页试用一轮的记录：数字和问题清单（T32） |
| `14-VERIFY.md` | 留给仓库主人在真实环境里验证的清单 |
| `15-OWNER-TODO.md` | 留给仓库主人的五件事（许可证、验证、标签和 Release、PyPI、Firefox）：顺序、步骤和命令 |
| `DEPLOY.md` | 部署和运维手册 |
| `DESIGN-0.3.md`、`mockup-0.3.html` | 0.3 的设计记录（历史，供参考） |

界面设计在仓库根目录的 `design/`。

规则类行为的验收用例在 `tests/vectors/`（0.6 起）。

**接手开发**按这个顺序读：`12-HANDOFF.md`（现在做到哪、定过的事）→ `11-AI-DEV-GUIDE.md` → `10-WORKPACKAGES.md` 里要做的那个任务 → 任务指向的规格章节。
