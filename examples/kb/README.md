# 示例知识库

两篇示例文档（vLLM 部署、Docker GPU 排错）、它们加了流程卡的版本，以及一份 3 条查询的检索评测样例 `eval/fixture.json`（`qmd bench` 的格式）。
用来在本机试一遍“初始化 → 建索引 → 查找 → 评测”，不参与自动化测试。

```bash
cd examples/kb
kb init .            # 生成 kb.toml、AGENTS.md 等（来自安装包里的模板 kb/templates/）
kb sync              # 需要 qmd 和 kb.toml 里配置的模型
kb find "CUDA out of memory"
qmd bench eval/fixture.json      # 或者用 scripts/kb_sync.sh 一次跑完同步和评测门禁
```

`kb init` 生成的文件、`.kb/`、`.qmd/` 都不进仓库。`.agents/skills/qmd` 是给编程 Agent 用的 QMD 检索技能。
