#!/usr/bin/env python3
"""生成“按结构手写”的样本页：python3 tests/samples/code/make_handwritten.py

这些样本是照着各站点已知的 HTML 结构写的，不是从真实页面存下来的（index.json 里 origin 是 handwritten）。
它们只能证明规则对“我们以为的结构”有效。拿到真实页面后按 README.md 的步骤存成 origin: real 的样本，编号接着往后排；
这个脚本只管自己登记过的编号，不会动真实样本。

期望值就是下面写死的代码原文——页面是由它生成的，不是反过来用转换结果当期望。
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAVED = "2026-12-07"

PY = '''import asyncio

async def fetch(url: str, retries: int = 3) -> bytes:
    """抓一个地址，失败了重试。"""
    for i in range(retries):
        try:
            return await _get(url)
        except TimeoutError:
            await asyncio.sleep(2 ** i)   # 退避：1、2、4 秒

    raise RuntimeError(f"<{url}> 一直超时 && 放弃")'''
SH = '''$ python3 -m venv .venv
$ source .venv/bin/activate
$ pip install -r requirements.txt --index-url https://pypi.org/simple'''
GO = '''package main

import "fmt"

func main() {
\tfor i := 0; i < 3; i++ {
\t\tfmt.Println("第", i, "次")
\t}
}'''
JS = '''const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const tpl = `共 ${items.length} 条`;
  if (a < b && c > d) {
    console.log(tpl);
  }
}'''
SQL = '''SELECT u.id,
       u.name,
       COUNT(o.id) AS orders
FROM users u
LEFT JOIN orders o ON o.user_id = u.id
WHERE u.created_at >= '2026-01-01'
GROUP BY u.id, u.name;'''
YAML = '''apiVersion: apps/v1
kind: Deployment
metadata:
  name: web
spec:
  replicas: 2
  template:
    spec:
      containers:
        - name: web
          image: nginx:1.27'''
CS = '''public class Counter
{
    private int _n;

    public int Next()
    {
        return ++_n;   // 线程不安全
    }
}'''
PLAIN = '''第一行输出
    缩进的第二行

空行之后的第四行'''
MD = '''## 用法

```bash
kb add <网址>
```

行内的 `反引号` 也要原样留着'''
NGINX = '''server {
    listen 80;
    server_name example.com;

    location / {
        proxy_pass http://127.0.0.1:8765;
    }
}'''


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def para(n: int) -> str:
    text = "这一段是正文里的说明文字，写得足够长，正文提取器会把它当作正文留下来，而不是当成导航、广告或者页脚丢掉。"
    return f"<p>（第 {n} 段）{text}{text}</p>"


def page(title: str, url: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html lang="zh-CN"><head><meta charset="utf-8"><title>{title}</title>'
            f'<link rel="canonical" href="{url}"></head>\n<body>\n{body}\n</body></html>\n')


def lines(code: str) -> list[str]:
    return code.split("\n")


# ---------------------------------------------------------------- 各站点的结构

def wechat_official(code: str, lang: str) -> str:
    rows = "".join(f'<code><span class="code-snippet_outer">{esc(ln) if ln else "<br>"}</span></code>' for ln in lines(code))
    return (f'<section class="code-snippet__fix code-snippet__js"><ul class="code-snippet__line-index code-snippet__js">'
            f'{"<li></li>" * len(lines(code))}</ul><pre class="code-snippet__js" data-lang="{lang}">{rows}</pre></section>')


def wechat_mdnice(code: str) -> str:
    html = "<br>".join(esc(ln).replace(" ", "&nbsp;").replace("\t", "&nbsp;" * 4) for ln in lines(code))
    return (f'<pre class="custom" data-tool="mdnice编辑器" style="margin-top: 10px;"><span style="display: block; height: 30px;"></span>'
            f'<code class="hljs" style="display: -webkit-box; padding: 16px;">{html}</code></pre>')


def csdn_prism(code: str, lang: str) -> str:
    nums = "".join(f'<li style="color: rgb(153, 153, 153);">{i}</li>' for i in range(1, len(lines(code)) + 1))
    return (f'<pre data-index="0" class="prettyprint set-code-show"><code class="prism language-{lang} has-numbering" '
            f'onclick="mdcp.copyCode(event)" style="position: unset;">{esc(code)}\n'
            f'<div class="hljs-button {{2}}" data-title="复制" data-report-click=\'{{"spm":"1001.2101.3001.4334"}}\'></div></code>'
            f'<ul class="pre-numbering" style="">{nums}</ul></pre>')


def csdn_richtext(code: str, lang: str) -> str:
    rows = "".join(f'<li><div class="hljs-ln-numbers"><div class="hljs-ln-line hljs-ln-n" data-line-number="{i}"></div></div>'
                   f'<div class="hljs-ln-code"><div class="hljs-ln-line">{esc(ln)}</div></div></li>'
                   for i, ln in enumerate(lines(code), 1))
    return (f'<pre class="has" name="code"><code class="language-{lang} hljs"><ol class="hljs-ln">{rows}</ol></code>'
            f'<div class="hljs-button signin" data-title="登录后复制"></div></pre>')


def juejin_plain(code: str, lang: str) -> str:
    return (f'<pre><div class="code-block-extension-header"><div class="code-block-extension-headerLeft">'
            f'<div class="code-block-extension-foldBtn"><svg width="11" height="12"></svg></div>'
            f'<span class="code-block-extension-lang">{lang}</span></div><div class="code-block-extension-headerRight">'
            f'<div class="code-block-extension-copyCodeBtn">复制代码</div></div></div>'
            f'<code class="hljs language-{lang}" lang="{lang}">{esc(code)}\n</code></pre>')


def juejin_lines(code: str, lang: str) -> str:
    rows = "".join(f'<span class="code-block-extension-codeLine" data-line-num="{i}">{esc(ln)}</span>'
                   for i, ln in enumerate(lines(code), 1))
    return (f'<pre><div class="code-block-extension-header"><div class="code-block-extension-headerLeft">'
            f'<span class="code-block-extension-lang">{lang}</span></div><div class="code-block-extension-headerRight">'
            f'<div class="code-block-extension-copyCodeBtn">复制代码</div></div></div>'
            f'<code class="hljs language-{lang} code-block-extension-codeShowNum" lang="{lang}">{rows}</code></pre>')


def zhihu(code: str, lang: str) -> str:
    return f'<div class="highlight"><pre><code class="language-{lang}"><span></span>{esc(code)}\n</code></pre></div>'


def cnblogs_numbered(code: str) -> str:
    tb = ('<div class="cnblogs_code_toolbar"><span class="cnblogs_code_copy"><a href="javascript:void(0);" title="复制代码">'
          '<img src="//assets.cnblogs.com/images/copycode.gif" alt="复制代码"></a></span></div>')
    pre = "\n".join(f'<span style="color: #008080;">{i:2d}</span> {esc(ln)}' for i, ln in enumerate(lines(code), 1))
    return f'<div class="cnblogs_code">{tb}<pre>{pre}</pre>{tb}</div>'


def cnblogs_brush(code: str, lang: str) -> str:
    return f'<div class="cnblogs_Highlighter"><pre class="brush:{lang};gutter:true;">{esc(code)}</pre></div>'


def cnblogs_markdown(code: str, lang: str) -> str:
    return f'<pre><code class="language-{lang} hljs">{esc(code)}\n</code></pre>'


def github_readme(code: str, source: str) -> str:
    return (f'<div class="highlight highlight-source-{source} notranslate position-relative overflow-auto" dir="auto">'
            f'<pre>{esc(code)}</pre><div class="zeroclipboard-container"><clipboard-copy aria-label="Copy" '
            f'class="ClipboardButton btn btn-invisible" value="x" tabindex="0" role="button"><svg aria-hidden="true" '
            f'height="16" width="16"></svg></clipboard-copy></div></div>')


def github_plain(code: str) -> str:
    return (f'<div class="snippet-clipboard-content notranslate position-relative overflow-auto"><pre class="notranslate">'
            f'<code>{esc(code)}\n</code></pre><div class="zeroclipboard-container"><clipboard-copy value="x">'
            f'<svg height="16" width="16"></svg></clipboard-copy></div></div>')


def github_blob(code: str) -> str:
    rows = "".join(f'<tr><td id="L{i}" class="blob-num js-line-number js-blob-rnum" data-line-number="{i}"></td>'
                   f'<td id="LC{i}" class="blob-code blob-code-inner js-file-line">{esc(ln) if ln else chr(10)}</td></tr>'
                   for i, ln in enumerate(lines(code), 1))
    return f'<table class="highlight tab-size js-file-line-container" data-tab-size="8">{rows}</table>'


def so_block(code: str, lang: str | None) -> str:
    if lang:
        return f'<pre class="lang-{lang} s-code-block"><code class="hljs language-{lang}">{esc(code)}\n</code></pre>'
    return f'<pre class="s-code-block"><code>{esc(code)}\n</code></pre>'


def E(lang: str, code: str) -> dict:
    return {"lang": lang, "code": code}


# 正文区域以外的代码（工具条、推荐位之类）：类名看不出是评论或侧栏，只有站点规则里的“正文范围”能把它排除
OUTSIDE = '<div class="tool-box"><div class="snippet"><pre>out_of_scope_should_not_appear()</pre></div></div>'


def body(scope_open: str, scope_close: str, *blocks: str, after: str = "") -> str:
    parts = [f"<h1>样本页</h1>", para(1), para(2)]
    for i, b in enumerate(blocks):
        parts += [b, para(3 + i)]
    return scope_open + "\n".join(parts) + scope_close + after + OUTSIDE


COMMENTS = ('<div class="comment-list"><div class="comment"><p>评论里的代码不属于正文：</p><pre>rm -rf /tmp/should-not-appear</pre></div></div>')

# 站点 → [(编号, 网址, kind, 结构说明, 页面正文, 期望)]
SAMPLES: dict[str, list[tuple[str, str, str, str, str, list[dict]]]] = {
    "wechat": [
        ("01", "https://mp.weixin.qq.com/s/handwritten-official", "raw", "公众号自带的代码编辑器：section.code-snippet__fix，一行一个 code，行号在 ul 里",
         body('<div id="js_content" class="rich_media_content">', "</div>", wechat_official(PY, "python"), wechat_official(SH, "bash")),
         [E("python", PY), E("bash", SH)]),
        ("02", "https://mp.weixin.qq.com/s/handwritten-mdnice", "raw", "第三方排版工具（mdnice）：pre > code.hljs，<br> 换行、&nbsp; 缩进",
         body('<div id="js_content" class="rich_media_content">', "</div>", wechat_mdnice(JS.replace("\t", "    ")), wechat_mdnice(PLAIN)),
         [E("javascript", JS), E("", PLAIN)]),
    ],
    "csdn": [
        ("01", "https://blog.csdn.net/handwritten/article/details/100000001", "rendered", "Markdown 编辑器渲染后：pre.prettyprint > code.prism，ul.pre-numbering 行号，hljs-button 复制按钮",
         body('<div id="content_views" class="markdown_views prism-atom-one-light">', "</div>", csdn_prism(PY, "python"), csdn_prism(SQL, "sql"), after=COMMENTS),
         [E("python", PY), E("sql", SQL)]),
        ("02", "https://blog.csdn.net/handwritten/article/details/100000002", "rendered", "富文本编辑器：pre[name=code] > code > ol.hljs-ln，每行一个 li",
         body('<div id="content_views" class="htmledit_views">', "</div>", csdn_richtext(GO, "go"), csdn_richtext(YAML, "yaml")),
         [E("go", GO), E("yaml", YAML)]),
    ],
    "juejin": [
        ("01", "https://juejin.cn/post/7000000000000000001", "rendered", "pre 里先是语言角标和“复制代码”，然后 code.hljs",
         body('<div class="article-viewer markdown-body">', "</div>", juejin_plain(JS, "js"), juejin_plain(SH, "bash"), after=COMMENTS),
         [E("javascript", JS), E("bash", SH)]),
        ("02", "https://juejin.cn/post/7000000000000000002", "rendered", "带行号的版本：code 里每行一个 span.code-block-extension-codeLine",
         body('<div class="article-viewer markdown-body">', "</div>", juejin_lines(PY, "python"), juejin_lines(MD, "markdown")),
         [E("python", PY), E("markdown", MD)]),
    ],
    "zhihu": [
        ("01", "https://zhuanlan.zhihu.com/p/100000001", "raw", "专栏文章：div.highlight > pre > code.language-xxx",
         body('<div class="RichText ztext Post-RichText">', "</div>", zhihu(PY, "python"), zhihu(NGINX, "nginx")),
         [E("python", PY), E("nginx", NGINX)]),
        ("02", "https://www.zhihu.com/question/100000002/answer/200000002", "raw", "回答：language-text（没有声明语言），语言靠规则判断或留空",
         body('<div class="RichContent-inner"><span class="RichText ztext">', "</span></div>", zhihu(SQL, "text"), zhihu(PLAIN, "text"), after=COMMENTS),
         [E("sql", SQL), E("", PLAIN)]),
    ],
    "cnblogs": [
        ("01", "https://www.cnblogs.com/handwritten/p/10000001.html", "raw", "“插入代码”：div.cnblogs_code，行号是每行开头一个青色的数字，上下各一个工具栏",
         body('<div id="cnblogs_post_body" class="blogpost-body">', "</div>", cnblogs_numbered(CS), cnblogs_numbered(SQL)),
         [E("", CS), E("sql", SQL)]),
        ("02", "https://www.cnblogs.com/handwritten/p/10000002.html", "raw", "SyntaxHighlighter 的 brush 写法，和 Markdown 编辑器的 pre > code.language-xxx",
         body('<div id="cnblogs_post_body" class="blogpost-body cnblogs-markdown">', "</div>", cnblogs_brush(CS, "csharp"), cnblogs_markdown(GO, "go")),
         [E("csharp", CS), E("go", GO)]),
    ],
    "github": [
        ("01", "https://github.com/handwritten/repo/issues/1", "raw", "README 和议题正文（同一种渲染）：div.highlight-source-xxx > pre，没有声明语言的是 div.snippet-clipboard-content；都带复制按钮",
         body('<article class="markdown-body entry-content container-lg" itemprop="text">', "</article>", github_readme(SH, "shell"), github_readme(PY, "python"), github_plain(PLAIN)),
         [E("bash", SH), E("python", PY), E("", PLAIN)]),
        ("02", "https://github.com/handwritten/repo/blob/main/main.go", "raw", "文件页（旧版界面）：table.js-file-line-container，每行一个 tr，行号在 td.blob-num",
         body('<div class="blob-wrapper data type-go">', "</div>", github_blob(GO)),
         [E("go", GO)]),
    ],
    "stackoverflow": [
        ("01", "https://stackoverflow.com/questions/10000001/handwritten-question", "raw", "问题和回答：pre.lang-xxx.s-code-block > code；评论区里的不算",
         body('<div class="s-prose js-post-body" itemprop="text">', "</div>", so_block(PY, "py"), so_block(SQL, "sql"),
              after='<ul class="comments-list js-comments-list"><li class="comment"><pre>should_not_appear()</pre></li></ul>'),
         [E("python", PY), E("sql", SQL)]),
        ("02", "https://superuser.com/questions/10000002/handwritten-question", "raw", "没有声明语言的 pre.s-code-block（姊妹站 superuser.com）",
         body('<div class="s-prose js-post-body" itemprop="text">', "</div>", so_block(SH, None), so_block(PLAIN, None)),
         [E("bash", SH), E("", PLAIN)]),
    ],
}


def main() -> None:
    for site, items in SAMPLES.items():
        d = HERE / site
        d.mkdir(exist_ok=True)
        idx_path = d / "index.json"
        index = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.is_file() else {}
        for num, url, kind, structure, html_body, expected in items:
            if index.get(num, {}).get("origin") == "real":
                print(f"跳过 {site}/{num}：已经是真实样本")
                continue
            (d / f"{num}.html").write_text(page(f"{site} 样本 {num}（按结构手写）", url, html_body), encoding="utf-8")
            (d / f"{num}.expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            index[num] = {"url": url, "kind": kind, "structure": structure, "origin": "handwritten", "saved": SAVED, "extension": True}
        idx_path.write_text(json.dumps(dict(sorted(index.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已生成", sum(len(v) for v in SAMPLES.values()), "个手写样本")


if __name__ == "__main__":
    main()
