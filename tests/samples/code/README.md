# 代码块样本

每个站点一个目录。一个样本是三样东西：

- `NN.html`：样本页。
- `NN.expected.json`：`[{"lang": "…", "code": "…"}]`，正文区域里的每个代码块，按先后顺序。`code` 是人工核对过的原文。
- `index.json` 里的一项：`{"url", "kind": "raw|rendered", "structure", "origin": "real|handwritten", "saved", "extension"}`。

测试是 `tests/test_codeblocks.py` 的 `SamplesTest`：每个样本转换一遍、再入库一遍，代码块要和期望逐字符相等，语言也要对。

## 现在有什么

**14 个样本全部是按结构手写的（`origin: handwritten`），没有一个来自真实页面。**
它们由 `make_handwritten.py` 生成，只能证明规则对“我们以为的结构”有效，不能证明对真实页面有效。

| 站点 | 01 | 02 |
|---|---|---|
| wechat | 手写：自带代码编辑器 | 手写：第三方排版（`<br>` + `&nbsp;`） |
| csdn | 手写：Markdown 编辑器渲染后 | 手写：富文本编辑器（`ol.hljs-ln`） |
| juejin | 手写：语言角标 + 复制按钮 | 手写：带行号（每行一个 `span`） |
| zhihu | 手写：专栏 `div.highlight` | 手写：回答，`language-text` |
| cnblogs | 手写：“插入代码”带行号 | 手写：`brush:` 和 Markdown 编辑器 |
| github | 手写：README 和议题正文 | 手写：文件页（表格） |
| stackoverflow | 手写：带语言 | 手写：不带语言（superuser.com） |

## 怎么加一个真实样本

1. 浏览器打开一篇带代码的文章，等它渲染完。开发者工具的控制台里执行 `copy(document.documentElement.outerHTML)`，粘进 `NN.html`（编号接着往后排，比如 `03`）。这是 `rendered`。想要 `raw` 就用“查看网页源代码”另存一份。
2. 精简：删掉所有 `<script>`；`<head>` 里只留 `<title>`、`<meta charset>`、`<link rel="canonical">`；删掉评论区、作者信息、头像。正文里的说明文字可以换掉，**代码容器的 HTML 一个字节都不要改**。
3. 写 `NN.expected.json`：用页面自己的“复制”按钮或手工选中复制，粘进编辑器后和页面逐行对一遍。**不能用本工具的输出当期望值。**
4. 在 `index.json` 里登记，`origin` 写 `real`。真实样本每种结构要 `raw` 和 `rendered` 各一份。
5. `python3 -m unittest tests.test_codeblocks -k Samples`。红了说明规则和真实页面对不上：改 `kb/codeblocks.py` 的 `SITE_RULES`，直到这个样本和其他所有样本都绿。

`make_handwritten.py` 不会动 `origin: real` 的样本。
