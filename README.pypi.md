# pkbs

个人知识库：把网页、PDF、笔记、开源项目存进来，自动清洗、分类、打标签，存成一篇篇 Markdown；查找交给 [QMD](https://www.npmjs.com/package/@tobilu/qmd)。
命令行叫 `kb`，带一个网页界面（`kb serve`）、一个浏览器扩展，编程 Agent 可以通过 MCP 或命令行查。

- 文档就是你磁盘上的 Markdown 文件，不锁在数据库里。
- 模型用你自己配的接口（OpenAI 兼容的都行）；标成私密的内容只交给本地模型，或者不交给任何模型。
- 一台机器当中心机，其他设备通过网页、扩展或只读镜像来用。

## 安装

要 Python 3.11 及以上。检索用的 `qmd` 是 npm 上的包（要比较新的 Node），要另外装：

```bash
pipx install "pkbs[all]"
npm install -g @tobilu/qmd
```

没有 `pipx` 就自己建一个虚拟环境再 `pip install "pkbs[all]"`；系统自带的 `pip` 在不少发行版上会拒绝直接安装。

只装 `pkbs` 不带任何可选依赖；`[all]` 带上网页、PDF、Word 的转换和保险箱。也可以按需装：`pkbs[web]`、`pkbs[pdf]`、`pkbs[docx]`、`pkbs[vault]`。

## 上手

```bash
kb init ~/kb --admin-token web && cd ~/kb   # 建一个知识库，顺带生成网页登录用的令牌；模型接口填在 ~/kb/kb.toml 里，密钥放环境变量
kb add https://example.org/some-article
kb sync && kb find "要找的内容"
```

`kb doctor` 检查配置对不对；`kb serve` 打开网页界面。

## 文档

- 部署和日常使用：<https://github.com/mumusds/pkbs/blob/main/docs/DEPLOY.md>
- 全部说明和每一版改了什么：<https://github.com/mumusds/pkbs/blob/main/README.md>
- 浏览器扩展：<https://github.com/mumusds/pkbs/blob/main/extension/README.md>
- 问题和建议：<https://github.com/mumusds/pkbs/issues>

界面和文档都是中文的。

许可证：AGPL-3.0（`AGPL-3.0-or-later`）。Copyright (C) 2026 pkbs。
