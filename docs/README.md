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
| `10-WORKPACKAGES.md` | 开发任务：0.4.0 和 0.5.0 的 T0–T14（已完成），0.6.0 的 T15–T24（待做） |
| `11-AI-DEV-GUIDE.md` | 给 AI 开发者的工作指南 |
| `12-HANDOFF.md` | 交接记录：现在做到哪、定过的事、环境的限制 |
| `13-TRIAL.md` | 用 40 篇真实网页试用一轮的记录：数字和问题清单（T32） |
| `DEPLOY.md` | 部署和运维手册 |
| `DESIGN-0.3.md`、`mockup-0.3.html` | 0.3 的设计记录（历史，供参考） |

界面设计在仓库根目录的 `design/`。

规则类行为的验收用例在 `tests/vectors/`（0.6 起）。

**要开始做 0.6 的开发者**按这个顺序读：`11-AI-DEV-GUIDE.md`（含第 9 节）→ `00-PLAN.md` 第 8 节和 7.3 → `10-WORKPACKAGES.md` 的“0.6 工作包” → 任务指向的 `04` 第 10 节、`05` 第 7 节 → `design/home.html` 的 I 区、`design/admin.html` 的 K 区。
