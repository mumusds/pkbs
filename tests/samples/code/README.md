# 代码块样本

每个站点一个目录。一个样本是三样东西：

- `NN.html`：样本页。
- `NN.expected.json`：`[{"lang": "…", "code": "…"}]`，正文区域里的每个代码块，按先后顺序。`code` 是人工核对过的原文。
- `index.json` 里的一项：`{"url", "kind": "raw|rendered", "structure", "origin": "real|handwritten", "saved", "extension"}`。

测试是 `tests/test_codeblocks.py` 的 `SamplesTest`：每个样本转换一遍、再入库一遍，代码块要和期望逐字符相等，语言也要对。

## 现在有什么

**14 个手写样本（`origin: handwritten`，由 `make_handwritten.py` 生成）加 12 个真实结构的样本（`origin: real`，2026-12-08，T26）。**
手写的只能证明规则对“我们以为的结构”有效；真实结构的才证明对真实页面有效。

| 站点 | 手写 01、02 | 真实结构 |
|---|---|---|
| github | README 和议题正文；文件页（旧界面的表格） | 03、04 说明页（原始 / 渲染后）；05、06 文件页（新界面，原始 / 渲染后）。是本仓库自己的页面，文字是原文 |
| stackoverflow | 带语言；不带语言（superuser.com） | 03 一问多答（只留前 5 个正文区域）；04 superuser。**只有渲染后的**：直接取源代码被验证页挡住 |
| cnblogs | “插入代码”带行号；`brush:` 和 Markdown 编辑器 | 03、04 Markdown 编辑器带行号表格；05、06 SyntaxHighlighter；07、08 Markdown 编辑器不带行号（各有原始 / 渲染后） |
| wechat | 自带代码编辑器；第三方排版 | **没有**：验证页（“环境异常”） |
| csdn | Markdown 编辑器；富文本编辑器 | **没有**：验证脚本、403 |
| juejin | 语言角标 + 复制按钮；带行号 | **没有**：页面是空的 |
| zhihu | 专栏；回答 | **没有**：403 |

还没有真实样本的结构：上面四个站点；博客园“插入代码”带行号的 `div.cnblogs_code`（抓到的三篇里没有）；GitHub 的议题评论。

真实结构的样本不是原页面：别人的页面进仓库前用 `reduce.py` 精简过——只留站点规则的正文容器，标签、嵌套、类名原样，
**文字全部换掉**（字母换成 x、汉字换成“文”，数字、标点、空白、常见关键字不动）。`index.json` 里的 `text` 写明是“原文”还是“已换掉”。
期望值不是本工具的输出：`oracle.js` 在浏览器里打开样本，按人看到的样子取每个代码块的文字；页面没声明语言的块，语言是人看过之后填的。
GitHub 文件页的期望值是仓库里那个文件本身。

仓库首页这种网址（`github.com/<用户>/<仓库>`）入库时走 GitHub 接口取 README，不看页面：github 03、04 只在转换那一层测（`test_convert` 和扩展路径），不参加入库测试。

用真实页面核对时发现并修掉的问题，见 `docs/10-WORKPACKAGES.md` 的 T26 状态块。

## 怎么加一个真实样本

1. 浏览器打开一篇带代码的文章，等它渲染完。开发者工具的控制台里执行 `copy(document.documentElement.outerHTML)`，粘进 `NN.html`（编号接着往后排，比如 `03`）。这是 `rendered`。想要 `raw` 就用“查看网页源代码”另存一份。
2. 精简：删掉所有 `<script>`；`<head>` 里只留 `<title>`、`<meta charset>`、`<link rel="canonical">`；删掉评论区、作者信息、头像。正文里的说明文字可以换掉，**代码容器的 HTML 一个字节都不要改**。
3. 写 `NN.expected.json`：用页面自己的“复制”按钮或手工选中复制，粘进编辑器后和页面逐行对一遍。**不能用本工具的输出当期望值。**
4. 在 `index.json` 里登记，`origin` 写 `real`。真实样本每种结构要 `raw` 和 `rendered` 各一份。
5. `python3 -m unittest tests.test_codeblocks -k Samples`。红了说明规则和真实页面对不上：改 `kb/codeblocks.py` 的 `SITE_RULES`，直到这个样本和其他所有样本都绿。

`make_handwritten.py` 不会动 `origin: real` 的样本。

## 别人的页面：精简之后再进仓库

仓库是公开的，不能原样放别人的文章。上面第 2 步改成用脚本做：

```bash
python3 tests/samples/code/reduce.py 原始页面.html "https://原来的网址" tests/samples/code/<站点>/NN.html
```

```bash
node tests/samples/code/oracle.js tests/samples/code/<站点>/NN.html <站点> > tests/samples/code/<站点>/NN.expected.json
```

- 原始页面放在仓库外面，用完删掉。`reduce.py` 找不到正文容器时会停下：多半存下来的是验证页。
- `oracle.js` 出的期望值要人看一遍：块数对不对、有没有混进按钮文字、没声明语言的块补上语言。新站点要先在 `oracle.js` 的 `BLOCKS` 里写上“人眼里的代码块”是哪个选择器。
- `index.json` 里登记 `"origin": "real"`、`"text": "已换掉（reduce.py）"`；原始页拿不到的（被验证页挡住）写 `"raw_unavailable": "原因"`。
- 抓不到的站点不要想办法绕：请人在浏览器里另存一份。
