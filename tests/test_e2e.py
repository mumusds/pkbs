"""浏览器端到端测试：在真的 Chromium 里执行扩展的代码，结果交给服务器这边的转换。

要 Node 的 Playwright 和 Chromium，并且设了 KB_E2E=1 才跑（scripts/build_release.py 在条件具备时会自动设）：

    KB_E2E=1 python3 -m unittest tests.test_e2e
"""
import base64
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kb import codeblocks as cb
from kb import convert

from kb import pipeline
from kb.llm import LLM
from kb.pipeline import Options, process_source
from tests.test_codeblocks import SANDPACK, SANDPACK_WANT, cm6_editor, samples, sp_playground, sp_server
from tests.support import VALID_ID
from tests.test_server import ServerCase

E2E = Path(__file__).parent / "e2e"


def _ready() -> bool:
    if os.environ.get("KB_E2E") != "1" or not shutil.which("node") or not importlib.util.find_spec("trafilatura"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True, cwd=E2E).returncode == 0


def capture(jobs: list[dict]) -> dict:
    """在浏览器里对每个任务执行 KB.capture。任务：{name, url, html, setup?}。"""
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "jobs.json", Path(tmp) / "out.json"
        src.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
        p = subprocess.run(["node", str(E2E / "ext_code.js"), str(src), str(dst)], capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise AssertionError("浏览器脚本失败：\n" + p.stdout + p.stderr)
        return json.loads(dst.read_text(encoding="utf-8"))


def page(body: str, head: str = "") -> str:
    filler = "<p>" + "这是一段用来凑正文长度的说明文字，讲的是下面这段代码做了什么、为什么这样写。" * 6 + "</p>"
    return f"<!doctype html><html><head><meta charset='utf-8'><title>测试页</title>{head}</head><body><article><h1>测试页</h1>{filler}{body}{filler}</article></body></html>"


def code_of(html: str, url: str, normalized: bool = True) -> list[tuple[str, str]]:
    return [(b.lang, b.text) for b in cb.fenced(convert.html_to_markdown(html, url, normalized).markdown)]


SELECT = """(() => {{
  const find = (text) => {{
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {{ const i = n.data.indexOf(text); if (i >= 0) return [n, i]; }}
    throw new Error('页面里没有 ' + text);
  }};
  const [a, i] = find({start!r}), [b, j] = find({end!r});
  const r = document.createRange(); r.setStart(a, i); r.setEnd(b, j + {end!r}.length);
  const s = getSelection(); s.removeAllRanges(); s.addRange(r);
}})()"""


def select(start: str, end: str) -> str:
    """选中从 start 的第一个字到 end 的最后一个字。"""
    return SELECT.format(start=start, end=end)


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class ExtCodeE2E(unittest.TestCase):
    """扩展端的代码归一化（T4）：KB.capture 在浏览器里取出的代码，和服务器端自己解析的结果逐字符相同。"""
    URL = "https://example.org/post/1"

    def run_cases(self, cases: dict[str, tuple]) -> dict:
        jobs = [{"name": name, "url": c[0], "html": c[1], "setup": c[2] if len(c) > 2 else "",
                 **({"refetch": c[3]} if len(c) > 3 else {}), **({"probe": c[4]} if len(c) > 4 else {})} for name, c in cases.items()]
        got = capture(jobs)
        for name, r in got.items():
            self.assertNotIn("error", r, (name, r.get("error")))
            self.assertEqual(r["leftover"], 0, f"{name}：实时页面上还留着临时标记")
            self.assertTrue(r["pageUnchanged"], f"{name}：capture 改动了实时页面")
            self.assertNotIn("data-kb-code-id", r["html"] + r["selectionHtml"], name)
            self.assertTrue(r["codeNormalized"], name)
        return got

    def test_base_href_and_home_canonical(self):
        """0.3.13：相对地址照 <base href> 补；每一页都把规范地址写成首页的站，来源用当前地址。"""
        code = "<pre><code>print(1)\nprint(2)\nprint(3)</code></pre>"
        body = '<img src="pic/a.png" alt="图"><a href="next.html">下一篇</a>' + code
        got = self.run_cases({
            "base": (self.URL, page(body, '<base href="https://cdn.example.org/assets/v2/">')),
            "home": (self.URL, page(body, '<link rel="canonical" href="https://example.org/">')),
            "same": (self.URL + "?utm_source=x", page(body, f'<link rel="canonical" href="{self.URL}">')),
        })
        self.assertIn('src="https://cdn.example.org/assets/v2/pic/a.png"', got["base"]["html"])
        self.assertIn('href="https://cdn.example.org/assets/v2/next.html"', got["base"]["html"])
        self.assertIn('src="https://example.org/post/pic/a.png"', got["home"]["html"])
        self.assertEqual(got["home"]["url"], self.URL)
        self.assertEqual(got["same"]["url"], self.URL)

    def test_samples(self):
        """T2 的每个站点样本：扩展路径上代码块也和期望逐字符相等。"""
        cases, want = {}, {}
        for site, num, info, html, exp in samples():
            if info.get("extension") is False:                 # 登记为“扩展路径不适用”的样本（比如只有原始页才有的结构）
                continue
            cases[f"{site}/{num}"] = (info["url"], html.read_text(encoding="utf-8"))
            want[f"{site}/{num}"] = [(e["lang"], e["code"]) for e in json.loads(exp.read_text(encoding="utf-8"))]
        self.assertGreaterEqual(len(cases), 14)
        got = self.run_cases(cases)
        for name, (url, _) in cases.items():
            with self.subTest(sample=name):
                self.assertEqual(got[name]["codeBlocks"], len(want[name]))
                self.assertEqual(code_of(got[name]["html"], url), want[name])
                self.assertEqual(got[name]["html"].count("data-kb-code="), len(want[name]))

    def test_names_that_only_look_like_a_sidebar(self):
        """T36：react.dev 正文外层的 lg:grid-cols-sidebar-content、mdBook 的 <html class="sidebar-visible"> 不挡正文的代码；
        Sandpack 的静态块、在线示例（服务器渲染的和渲染成 CodeMirror 6 的）都取到，语言来自 sp-<语言> 类。"""
        filler = "<p>" + "这是一段用来凑正文长度的说明文字，讲的是下面这段代码做了什么、为什么这样写。" * 6 + "</p>"
        book = ("<!doctype html><html lang='en' class='light sidebar-visible'><head><meta charset='utf-8'><title>书</title></head>"
                f"<body><div class='comments-closed'><main><h1>书</h1>{filler}<pre><code class='language-rust'>fn main() {{\n\n}}</code></pre>"
                f"{filler}</main><nav class='sidebar'><pre>toc()</pre></nav></div></body></html>")
        got = self.run_cases({"react": ("https://react.dev/learn/x", page(SANDPACK)), "book": ("https://doc.rust-lang.org/book/x.html", book)})
        self.assertEqual(code_of(got["react"]["html"], "https://react.dev/learn/x"), SANDPACK_WANT)
        self.assertEqual(got["react"]["codeBlocks"], 3)
        self.assertEqual(code_of(got["book"]["html"], "https://doc.rust-lang.org/book/x.html"), [("rust", "fn main() {\n\n}")])

    def test_codemirror6_drawn_in_part(self):
        """T38：react.dev 的在线示例在浏览器里只画了看得见的几十行。重新取一次当前地址，在原始页面里按顺序找对得上的那一份换成全文；
        画全了的不重新取；对不上、取不到时照旧用画出来的行，codePartial 为真。"""
        url = "https://react.dev/learn/x"
        a = ["h1 {", "  color: teal;", "}"]
        b = [f"const b{i} = {i};" if i % 7 != 6 else "" for i in range(40)]
        c = b[:20] + [f"const c{i} = {i};" for i in range(20, 45)]                  # 开头 20 行和 b 一样
        d = [f"let d{i} = {i};" for i in range(50)]
        static = '<pre><code class="language-bash">npm start</code></pre>'

        def build(editor, c_rows=c):
            return page(sp_playground(editor(a, "css", "styles.css"), "styles.css") + sp_playground(editor(b, "javascript", "App.js", [(0, 12)]))
                        + "<p>中间的说明。</p>" + static + sp_playground(editor(c_rows, "javascript", "App.js", [(0, 12)]))
                        + sp_playground(editor(d, "javascript", "App.js", [(0, 2), (20, 32)])))      # 光标那段在最前面，看得见的在中间
        live = build(lambda rows, lang, name, shown=None: cm6_editor(rows, lang, name, shown))
        server = build(lambda rows, lang, name, shown=None: sp_server(rows, lang, name))
        edited = build(lambda rows, lang, name, shown=None: sp_server(rows, lang, name), c[:5] + ["const changed = 1;"] + c[6:])
        only_full = page(sp_playground(cm6_editor(a, "css", "styles.css"), "styles.css") + static)
        count = ("(() => { window.__kbFetches = 0; const f = window.fetch.bind(window);"
                 " window.fetch = (...x) => { window.__kbFetches++; return f(...x); }; })()")
        got = self.run_cases({
            "refetched": (url, live, count, server, "window.__kbFetches"),
            "edited": (url, live, "", edited),
            "no_answer": (url, live),
            "only_full": (url, only_full, count, server, "window.__kbFetches"),
            "selected": (url, live, select("b2 = 2;", "b4 = 4;")),
        })
        j = "\n".join
        full = [("css", j(a)), ("javascript", j(b)), ("bash", "npm start"), ("javascript", j(c)), ("javascript", j(d))]
        drawn = [("css", j(a)), ("javascript", j(b[:12])), ("bash", "npm start"), ("javascript", j(c[:12])), ("javascript", j(d[:2] + d[20:32]))]
        self.assertFalse(got["refetched"]["codePartial"])
        self.assertEqual(got["refetched"]["probe"], 1)                     # 几个编辑器只重新取一次
        self.assertEqual(code_of(got["refetched"]["html"], url), full)
        self.assertTrue(got["edited"]["codePartial"])                      # 在线改过的那个对不上，别的照样取全
        self.assertEqual(code_of(got["edited"]["html"], url), full[:3] + [drawn[3], full[4]])
        self.assertTrue(got["no_answer"]["codePartial"])
        self.assertEqual(code_of(got["no_answer"]["html"], url), drawn)    # 占位块不算空行
        self.assertFalse(got["only_full"]["codePartial"])
        self.assertEqual(got["only_full"]["probe"], 0)                     # 画全了的不重新取
        self.assertEqual(code_of(got["only_full"]["html"], url), [full[0], full[2]])
        self.assertEqual(got["selected"]["selectionHtml"],
                         '<pre data-kb-code="1" data-lang="javascript"><code>b2 = 2;\nconst b3 = 3;\nconst b4 = 4;</code></pre>')

    def test_github_file_page(self):
        """GitHub 文件页（T30）：页面上只画了几十行，扩展从内嵌数据取整份；数据是别的文件的就重新取；都不行才退回屏幕上的部分并说出来。"""
        base = Path(__file__).parent / "samples" / "code" / "github"
        url = json.loads((base / "index.json").read_text(encoding="utf-8"))["06"]["url"]
        html = (base / "06.html").read_text(encoding="utf-8")
        want = [(e["lang"], e["code"]) for e in json.loads((base / "06.expected.json").read_text(encoding="utf-8"))]
        whole = want[0][1]
        # 样本文件不长，页面上画全了。去掉画出来的后一半，造出“只画了看得见的那些行”的样子
        rows = [m.start() for m in re.finditer(r'<div class="react-file-line', html)]
        end = html.index("<script", rows[-1])
        html = html[:rows[len(rows) // 2]] + "</div></div>" + html[end:]
        self.assertLess(html.count('class="react-file-line'), len(whole.split("\n")))
        head, tail = html.split('"rawLines": [', 1)
        stale = head + '"rawLines": ["# 这是先前打开的另一个文件", "x = 1", ' + tail           # 内嵌数据整体错开两行
        first = whole.split("\n")[2]
        got = self.run_cases({
            "fresh": (url, html),
            "stale": (url, stale, "", html),
            "stale_again": (url, stale, "", stale),
            "no_answer": (url, stale),
            "selected": (url, html, "(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector"
                         "('.react-file-line[data-line-number=\"3\"]')); const s = getSelection(); s.removeAllRanges(); s.addRange(r); })()"),
        })
        for name in ("fresh", "stale"):
            with self.subTest(case=name):
                self.assertFalse(got[name]["codePartial"])
                self.assertEqual(got[name]["codeBlocks"], 1)
                self.assertEqual(code_of(got[name]["html"], url), want)
        for name in ("stale_again", "no_answer"):
            with self.subTest(case=name):
                self.assertTrue(got[name]["codePartial"])
                part = "\n".join(t for _, t in code_of(got[name]["html"], url))
                self.assertIn(first, part)
                self.assertNotIn("这是先前打开的另一个文件", part)
                self.assertLess(len(part), len(whole))
        # 选中一行再存：只存选中的，不会因为取了整份文件而变多
        self.assertEqual(got["selected"]["selectionHtml"], f'<pre data-kb-code="1" data-lang="python"><code>{first}</code></pre>')

    def test_flag_is_required(self):
        """没带 code_normalized 时 pre[data-kb-code] 不算数：按普通 pre 重新归一化，结果一样，只是不走“直接采用”。"""
        html = page('<pre data-kb-code="1" data-lang="python"><code>import os\n\nprint(os.getcwd())</code></pre>')
        _, blocks, _ = cb.freeze(html, self.URL, normalized=False)
        self.assertEqual([(b.lang, b.text) for b in blocks], [("python", "import os\n\nprint(os.getcwd())")])

    def test_browser_only_rules(self):
        """只有浏览器知道的三件事：选不中的是行号、看不见的不算、显示成块的是一行。"""
        cases = {
            # 行号的类名看不出来，只是样式里设了不可选中
            "noselect": (self.URL, page(
                '<pre><span class="n">1</span>def f():\n<span class="n">2</span>    return 1</pre>',
                "<style>.n{user-select:none;display:inline-block;width:2em}</style>")),
            # 整段代码被站点设成“禁止选中”：不能因此把代码当装饰丢掉
            "anticopy": (self.URL, page('<pre><code>git status\ngit pull --rebase</code></pre>',
                                        "<style>pre code{user-select:none}</style>")),
            # 每行一个 span，靠样式显示成块；行与行之间没有换行符
            "blockspan": (self.URL, page(
                '<pre><code><span class="row">const a = 1;</span><span class="row">const b = a + 1;</span></code></pre>',
                "<style>.row{display:block}</style>")),
            # 隐藏的元素（折叠起来的提示）不是代码
            "hidden": (self.URL, page('<pre><span class="tip">已复制</span>ls -la\ncd /tmp</pre>', "<style>.tip{display:none}</style>")),
            # 不是 pre，靠样式保留换行和缩进
            "prewrap": (self.URL, page('<div class="highlight"><div class="box">if x:\n    y = 1\n    z = 2</div></div>'
                                       .replace('<div class="highlight">', '<code class="language-python">').replace("</div></div>", "</div></code>")
                                       .replace('<div class="box">', '<div class="box"><br>'),
                                       "<style>.box{white-space:pre}</style>")),
        }
        got = self.run_cases(cases)
        self.assertEqual(code_of(got["noselect"]["html"], self.URL), [("python", "def f():\n    return 1")])
        self.assertEqual(code_of(got["anticopy"]["html"], self.URL), [("bash", "git status\ngit pull --rebase")])
        self.assertEqual(code_of(got["blockspan"]["html"], self.URL), [("", "const a = 1;\nconst b = a + 1;")])
        self.assertEqual(code_of(got["hidden"]["html"], self.URL), [("bash", "ls -la\ncd /tmp")])
        self.assertEqual(code_of(got["prewrap"]["html"], self.URL), [("python", "if x:\n    y = 1\n    z = 2")])

    def test_text_fidelity(self):
        """浏览器里取的文本经过序列化、再被服务器解析，一个字符都不变：开头的空行、尖括号、反引号、制表符。"""
        code = "\n<div class=\"a\">&amp; &lt;b&gt;</div>\n\t```\n\tx = `y`\n  tail  "
        esc = code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        got = self.run_cases({"fid": (self.URL, page(f'<pre><code class="language-html">\n{esc}</code></pre>'))})
        # 页面里 <code> 后面有两个换行：去掉一个（规格），留下一个空行；最后一行行内的空格原样保留
        self.assertEqual(code_of(got["fid"]["html"], self.URL), [("html", code)])

    def test_selection(self):
        body = ('<p>前面的话 ALPHA 说完了。</p>'
                '<div class="wrap"><button class="copy-btn">复制</button><pre><code class="language-python">def one():\n    return 1\n\ndef two():\n    return 2</code></pre></div>'
                '<p>中间的话 BETA。</p><pre><code>echo first\necho second\necho third</code></pre><p>后面的话 GAMMA。</p>')
        html = page(body)
        cases = {
            "inside": (self.URL, html, select("return 1", "def two():")),            # 完全落在一个代码块里
            "span": (self.URL, html, select("ALPHA", "BETA")),                        # 整个包住第一个代码块
            "partial": (self.URL, html, select("return 2", "echo second")),           # 两端各切到一个代码块
            "none": (self.URL, html),
        }
        got = self.run_cases(cases)

        def sel(name: str) -> list[tuple[str, str]]:
            wrapped = f"<!doctype html><html><head><meta charset='utf-8'><title>t</title></head><body><article><h1>t</h1>{got[name]['selectionHtml']}</article></body></html>"
            _, blocks, _ = cb.freeze(wrapped, self.URL, normalized=True)
            return [(b.lang, b.text) for b in blocks]

        self.assertEqual(sel("inside"), [("python", "return 1\n\ndef two():")])
        self.assertEqual(sel("span"), [("python", "def one():\n    return 1\n\ndef two():\n    return 2")])
        self.assertNotIn("复制", got["span"]["selectionHtml"])
        self.assertIn("ALPHA", got["span"]["selectionHtml"])
        self.assertEqual(sel("partial"), [("python", "return 2"), ("bash", "echo first\necho second")])
        self.assertEqual(got["none"]["selectionHtml"], "")
        self.assertGreater(got["inside"]["selectionChars"], 0)
        for name in cases:                                                            # 选中与否，整页那份都一样
            self.assertEqual(got[name]["html"], got["none"]["html"], name)

    def test_generic_structures(self):
        """通用规则在两边结果相同：服务器直接解析原页面，和扩展在浏览器里取的，逐字符相等。"""
        cases = {
            "prism": (self.URL, page('<pre class="line-numbers language-js"><code class="language-js">let a = 1;\nlet b = 2;'
                                     '<span class="line-numbers-rows"><span></span><span></span></span></code></pre>')),
            "rouge": (self.URL, page('<div class="language-ruby highlighter-rouge"><div class="highlight"><pre class="highlight"><code>'
                                     '<table class="rouge-table"><tbody><tr><td class="rouge-gutter gl"><pre class="lineno">1\n2\n</pre></td>'
                                     '<td class="rouge-code"><pre>def hi\n  puts "x"\nend\n</pre></td></tr></tbody></table></code></pre></div></div>')),
            "linedivs": (self.URL, page('<pre class="shiki"><code><span class="line">export const a = 1</span>\n<span class="line"></span>\n'
                                        '<span class="line">console.log(a)</span></code></pre>')),
            "br": (self.URL, page('<div class="post"><code>cd /srv<br>&nbsp;&nbsp;ls -la<br>git pull</code></div>')),
            "nav": (self.URL, page('<nav><pre>skip = True</pre></nav><pre><code class="lang-sh">make build</code></pre>')),
            "promote": (self.URL, page('<div class="code-wrap"><span class="code-lang">yaml</span><button>复制</button>'
                                       '<pre><code class="language-yaml">a: 1\nb:\n  - 2</code></pre></div>')),
        }
        got = self.run_cases(cases)
        for name, (url, html) in cases.items():
            with self.subTest(case=name):
                server = code_of(html, url, normalized=False)
                self.assertTrue(server, name)
                self.assertEqual(code_of(got[name]["html"], url), server)
        self.assertEqual(got["nav"]["codeBlocks"], 1)                                 # 导航栏里的不动
        self.assertNotIn("复制", got["promote"]["html"].split("<article>")[1].split("这是一段")[1])


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class ExtSrcsetE2E(unittest.TestCase):
    """T69：地址只写在 srcset 里的图片，扩展去掉 srcset 之前先把最大的那张写进 src。结构照常见的写法（WordPress 的图片块、picture、懒加载）。"""
    URL = "https://example.org/post/9"
    GIF = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
    PARA = "<p>" + "这一段说的是上面那张图画了什么、为什么这样画，凑够正文的长度。" * 4 + "</p>"
    IMGS = {
        "只有srcset": '<figure class="wp-block-image size-large"><img decoding="async" width="1024" height="576" alt="只有srcset" '
                      'srcset="/img/a-400.png 400w, /img/a-1200.png 1200w, /img/a-800.png 800w" sizes="(max-width: 1024px) 100vw, 1024px"></figure>',
        "占位小图": '<figure><img src="{gif}" srcset="b-1x.png 1x, b-2x.png 2x" alt="占位小图" loading="lazy"></figure>',
        "picture里的": '<picture><source type="image/webp" srcset="/img/c-800.webp 800w, /img/c-1600.webp 1600w">'
                       '<source type="image/jpeg" srcset="/img/c-800.jpg 800w"><img alt="picture里的" loading="lazy"></picture>',
        "已有src": '<figure><img src="/img/d.png" srcset="/img/d-big.png 2x" alt="已有src"></figure>',
        "懒加载的srcset": '<img class="lazyload" src="{gif}" data-srcset="https://cdn.example.net/e-300.jpg 300w, https://cdn.example.net/e-900.jpg 900w" alt="懒加载的srcset">',
        "懒加载的src": '<img class="lazyload" src="{gif}" data-src="/img/f.png" srcset="/img/f-big.png 2x" alt="懒加载的src">',
        "srcset里也是占位": '<img srcset="{gif} 1x" alt="srcset里也是占位">',
        "什么都没有": '<img alt="什么都没有">',
    }
    WANT = {"只有srcset": "https://example.org/img/a-1200.png", "占位小图": "https://example.org/post/b-2x.png",
            "picture里的": "https://example.org/img/c-1600.webp", "已有src": "https://example.org/img/d.png",
            "懒加载的srcset": "https://cdn.example.net/e-900.jpg", "懒加载的src": "https://example.org/img/f.png"}

    def test_srcset_only_images_keep_an_address(self):
        import lxml.html
        body = "".join(v.format(gif=self.GIF) + self.PARA for v in self.IMGS.values())
        got = capture([{"name": "p", "url": self.URL, "html": page(body)}])["p"]
        self.assertNotIn("error", got, got.get("error"))
        self.assertTrue(got["pageUnchanged"])                                   # 改的是克隆出来的那份，页面本身不动
        doc = lxml.html.fromstring(got["html"])
        imgs = {i.get("alt"): i for i in doc.iter("img")}
        self.assertEqual(set(imgs), set(self.IMGS))
        for alt, img in imgs.items():
            self.assertIsNone(img.get("srcset"), alt)                           # srcset 照旧去掉
            if alt in self.WANT:
                self.assertEqual(img.get("src"), self.WANT[alt], alt)
        self.assertTrue(imgs["srcset里也是占位"].get("src", "").startswith("data:") or not imgs["srcset里也是占位"].get("src"))
        self.assertFalse(imgs["什么都没有"].get("src"))
        md = convert.html_to_markdown(got["html"], self.URL, True).markdown      # 中心机转出来的正文里图都在
        for alt, src in self.WANT.items():
            self.assertIn(f"![{alt}]({src})", md)


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class ExtPopupE2E(ServerCase):
    """把扩展真的装进 Chromium：打开弹窗、点保存，中心机收到的页面里代码已经归一化好。"""

    def save(self, url: str, html: str, setup: str = "") -> tuple[dict, list[dict]]:
        """返回 (弹窗里看到的, 中心机队列里收到的参数)。"""
        with tempfile.TemporaryDirectory() as tmp:
            ext = Path(tmp) / "ext"
            shutil.copytree(Path(__file__).parent.parent / "extension", ext)
            manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
            manifest["host_permissions"] = ["<all_urls>"]            # 测试里没有“用户点了图标”这一下，权限直接给
            (ext / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            src, dst = Path(tmp) / "job.json", Path(tmp) / "out.json"
            src.write_text(json.dumps({"ext": str(ext), "hub": self.base, "token": self.tokens["writer"], "url": url,
                                       "html": html, "setup": setup}, ensure_ascii=False), encoding="utf-8")
            p = subprocess.Popen(["node", str(E2E / "ext_popup.js"), str(src), str(dst)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
            seen, deadline = [], time.time() + 120
            try:
                while p.poll() is None and time.time() < deadline:   # 测试里没有起队列线程：这里替它做任务
                    row = self.store.queue_next()
                    if row:
                        seen.append(json.loads(row["opts"]))
                        self.app._run_task(row)
                    else:
                        time.sleep(0.1)
            finally:
                if p.poll() is None:
                    p.kill()
                log = p.communicate()[0]
            self.assertEqual(p.returncode, 0, log)
            out = json.loads(dst.read_text(encoding="utf-8"))
        self.assertNotIn("error", out, out.get("error"))
        return out, seen

    def code_in_library(self) -> list[tuple[str, str]]:
        rows = self.store.items_page(None, None, 50, 0)[0]
        self.assertEqual(len(rows), 1, [r["source_key"] for r in rows])
        body = pipeline.read_frontmatter(self.root / rows[0]["doc_path"])[1]
        return [(b.lang, b.text) for b in cb.fenced(body)]

    def test_popup_saves_a_page_with_code_normalized(self):
        site, num, info, html, exp = next(s for s in samples() if s[0] == "csdn")
        out, seen = self.save(info["url"], html.read_text(encoding="utf-8"))
        self.assertEqual(out["leftover"], 0)
        self.assertRegex(out["result"], "已入库|已收下")
        self.assertEqual([o["code_normalized"] for o in seen], [True])
        self.assertEqual(self.code_in_library(), [(e["lang"], e["code"]) for e in json.loads(exp.read_text(encoding="utf-8"))])

    def test_popup_saves_a_selection_inside_a_code_block(self):
        body = '<pre><code class="language-python">def one():\n    return 1\n\ndef two():\n    return 2</code></pre>'
        out, seen = self.save("https://example.org/post/2", page(body), select("return 1", "def two():"))
        self.assertTrue(out["selectionOffered"])
        self.assertEqual([(o["code_normalized"], o["excerpt"]) for o in seen], [(True, True)])
        self.assertEqual(self.code_in_library(), [("python", "return 1\n\ndef two():")])


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
IMAGE_TEXT = "# 架构图\n\n" + "图里画的是三层结构：接入层、服务层、存储层，箭头从上到下。" * 12


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class ExtensionE2E(ServerCase):
    """扩展的四种动作（T10，docs/07-EXTENSION.md 第 7 节的 E2–E7、E9、E10、E12）。右键菜单点不到，直接调后台脚本里的 handleMenu。"""
    URL = "https://example.org/post/7"
    CODE = '<pre><code class="language-python">def one():\n    return 1\n\ndef two():\n    return 2</code></pre>'

    def run_case(self, case: str, as_: str = "writer", **job) -> tuple[dict, list[tuple[str, dict]]]:
        """返回 (浏览器里看到的, 中心机队列里处理过的 [(任务类型, 参数)])。"""
        with tempfile.TemporaryDirectory() as tmp:
            ext = Path(tmp) / "ext"
            shutil.copytree(Path(__file__).parent.parent / "extension", ext)
            manifest = json.loads((ext / "manifest.json").read_text(encoding="utf-8"))
            manifest["host_permissions"] = ["<all_urls>"]            # 测试里没有“用户点了图标”这一下，权限直接给
            (ext / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            src, dst = Path(tmp) / "job.json", Path(tmp) / "out.json"
            src.write_text(json.dumps({"ext": str(ext), "hub": self.base, "token": self.tokens[as_], "case": case, **job},
                                      ensure_ascii=False), encoding="utf-8")
            p = subprocess.Popen(["node", str(E2E / "extension.js"), str(src), str(dst)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
            seen, deadline = [], time.time() + 150
            try:
                while p.poll() is None and time.time() < deadline:   # 测试里没有起队列线程：这里替它做任务
                    row = self.store.queue_next()
                    if row:
                        seen.append((row["kind"], json.loads(row["opts"])))
                        self.app._run_task(row)
                    else:
                        time.sleep(0.1)
            finally:
                if p.poll() is None:
                    p.kill()
                log = p.communicate()[0]
            self.assertEqual(p.returncode, 0, log)
            out = json.loads(dst.read_text(encoding="utf-8"))
        self.assertNotIn("error", out, out.get("error"))
        self.assertEqual(out["pageErrors"], [])
        return out, seen

    def items(self) -> list:
        return self.store.items_page(None, None, 50, 0)[0]

    def body_of(self, row) -> tuple[dict, str]:
        return pipeline.read_frontmatter(self.root / row["doc_path"])

    def test_not_configured_opens_options(self):
        out, seen = self.run_case("not_configured_opens_options", url=self.URL, html=page(self.CODE))
        self.assertEqual((out["menu"]["level"], out["menu"]["setup"], out["opened"]), ("bad", True, 1), out)
        self.assertEqual(out["badge"]["text"], "!")
        self.assertIn("还没有设置", out["badge"]["title"])
        self.assertIn("还没有设置", out["notice"])
        self.assertIn("去设置", out["notice"])
        self.assertTrue(out["formHidden"])
        self.assertEqual((seen, self.items()), ([], []))

    def test_options_save_and_test(self):
        out, _ = self.run_case("options_save_and_test")
        self.assertIn("已连接，设备名 writer", out["msg"])
        self.assertTrue(out["describeDefault"])
        self.assertEqual(out["stored"], {"url": self.base, "token": self.tokens["writer"], "describe": False})
        self.assertIn("不合法", out["bad"])
        self.assertIn("权限：读写", out["msg"])                               # 0.3.8：不写 write
        self.assertEqual((out["soft"], out["hard"]), (["archived", 3], "没有这个任务"))

    def test_big_page_by_menu(self):
        """0.3.5：右键存页面先看大小，超过中心机的上限就不传。"""
        self.app.scfg["max_upload_mb"] = 1
        big = page(self.CODE + "<p>" + "很长的一页。" * 90000 + "</p>")       # 约 1.6 MB
        out, seen = self.run_case("menu", menu="kb-page", url=self.URL, html=big)
        self.assertEqual(out["menu"]["level"], "bad", out["menu"])
        self.assertIn("这个页面太大，超过了中心机的上传上限（1 MB）", out["menu"]["text"])
        self.assertIn("只收藏此页面的网址", out["menu"]["text"])
        self.assertEqual((seen, self.items()), ([], []))                     # 没有传上去

    def test_stale_work_badge(self):
        """0.3.5：等结果时后台脚本被浏览器停掉，“…”以前会一直挂着。"""
        out, _ = self.run_case("stale_badge", url=self.URL, html=page(self.CODE))
        stale = "上一次保存没有等到结果：中心机可能还在处理，到知识库网页里看"
        self.assertEqual(out["before"]["text"], "…")
        self.assertEqual((out["swept"]["text"], out["swept"]["title"], out["sweptLast"]), ("!", stale, "warn"))
        self.assertEqual(out["fresh"]["text"], "…")                          # 两秒前开始的不算没人管
        self.assertEqual(out["last"], "刚才：" + stale)
        self.assertEqual(out["popupBadge"]["text"], "")

    def test_save_page(self):
        out, seen = self.run_case("menu", menu="kb-page", url=self.URL, html=page(self.CODE))
        self.assertEqual(out["menu"]["level"], "ok", out)
        self.assertRegex(out["menu"]["text"], r"^页面已入库 · 分类 \S+")
        self.assertEqual((out["badge"]["text"], out["badge"]["title"], out["leftover"]), ("✓", out["menu"]["text"], 0))
        self.assertEqual(out["last"], "刚才：" + out["menu"]["text"])
        self.assertEqual([(k, o["code_normalized"], o["excerpt"]) for k, o in seen], [("add", True, False)])
        (row,) = self.items()
        meta, body = self.body_of(row)
        self.assertEqual(meta["source_url"], self.URL)
        idem = json.loads(self.store.meta_get("idem") or "{}")                      # T22：右键菜单的请求带了 Idempotency-Key
        self.assertEqual([(k.split(":")[0], len(k.split(":")[1]), v["path"]) for k, v in idem.items()], [("writer", 36, "/v1/add")])
        self.assertEqual([(b.lang, b.text) for b in cb.fenced(body)], [("python", "def one():\n    return 1\n\ndef two():\n    return 2")])

    def test_save_selection(self):
        html = page("<p>先看这一段说明：" + "函数一返回一，函数二返回二，中间隔一个空行。" * 12 + "</p>" + self.CODE + "<p>后面这段不要。</p>")
        out, seen = self.run_case("menu", menu="kb-selection", url=self.URL, html=html, setup=select("先看这一段说明", "return 2"))
        self.assertEqual(out["menu"]["level"], "ok", out)
        self.assertRegex(out["menu"]["text"], r"^选中的 \d+ 个字已入库")
        self.assertEqual([(k, o["code_normalized"], o["excerpt"]) for k, o in seen], [("add", True, True)])
        (row,) = self.items()
        meta, body = self.body_of(row)
        self.assertEqual(meta["source_url"], self.URL)
        self.assertIn("先看这一段说明", body)
        self.assertNotIn("后面这段不要", body)
        self.assertEqual([(b.lang, b.text) for b in cb.fenced(body)], [("python", "def one():\n    return 1\n\ndef two():\n    return 2")])

    def test_save_selection_inside_code(self):
        out, seen = self.run_case("menu", menu="kb-selection", url=self.URL, html=page(self.CODE), setup=select("return 1", "def two():"))
        self.assertEqual((out["menu"]["level"], out["badge"]["text"]), ("warn", "!"), out)        # 只有两行：太短，留给用户确认
        self.assertIn("等你确认后入库", out["menu"]["text"])
        (row,) = self.items()
        self.assertEqual([(b.lang, b.text) for b in cb.fenced(self.body_of(row)[1])], [("python", "return 1\n\ndef two():")])

    def test_link_tags_case_sensitive(self):
        """T44：扩展标签栏去重和服务器一样：ReAct 和 React 是两个；kb.toml 里追加的写法也认（弹窗从 /v1/me 取）。"""
        self.app.cfg["tags"]["case_sensitive"] = ["QuickBase"]
        out, _ = self.run_case("save_as_link", url=self.URL, html=page(self.CODE), title="t", topic="数据库", note="n",
                               tags="quickbase, QuickBase, React, ReAct, react")
        self.assertRegex(out["first"], r"标签：quickbase、QuickBase、React、ReAct(?!、)")

    def test_selection_text_fallback(self):
        """0.3.6：选中的内容扩展读不到（在内嵌的框架里）时，用浏览器给的纯文字，不再悄悄存成整页。"""
        text = "框架里选中的一句话，写得足够长，才不会被当成太短的内容。" * 30 + "\n第二段 <b>不是标签</b>"
        out, seen = self.run_case("menu", menu="kb-selection", url=self.URL, html=page(self.CODE), info={"selectionText": text})
        self.assertRegex(out["menu"]["text"], r"^选中的 \d+ 个字", out)
        self.assertEqual([o["excerpt"] for _, o in seen], [True])
        (row,) = self.items()
        body = self.body_of(row)[1]
        self.assertIn("框架里选中的一句话", body)
        self.assertIn("不是标签", body)
        self.assertNotIn("def one", body)

    def test_hidden_fields_are_not_captured(self):
        """0.3.6：隐藏字段、防跨站的令牌、输入框里填的值不随页面传上去。"""
        form = ('<form><input type="hidden" name="csrf" value="tok-zzz-1"><input type="text" name="q" value="typed-zzz-2">'
                '<input type="password" value="pw-zzz-3"></form>')
        out, _ = self.run_case("menu", menu="kb-page", url=self.URL, html=page(form + self.CODE))
        self.assertEqual(out["menu"]["level"], "ok", out)
        kept = "".join(f.read_text(encoding="utf-8", errors="replace") for f in self.cfg.path("sources").rglob("*") if f.is_file())
        self.assertIn("def one", kept)
        for leaked in ("tok-zzz-1", "typed-zzz-2", "pw-zzz-3"):
            self.assertNotIn(leaked, kept)

    def test_selection_menu_without_selection_saves_page(self):
        out, seen = self.run_case("menu", menu="kb-selection", url=self.URL, html=page(self.CODE))
        self.assertRegex(out["menu"]["text"], "^页面已入库")
        self.assertEqual([o["excerpt"] for _, o in seen], [False])

    def test_save_as_link(self):
        head = '<meta name="description" content="一篇讲向量数据库选型的文章"><link rel="icon" href="/static/fav.png">'
        out, seen = self.run_case("save_as_link", url=self.URL, html=page(self.CODE, head), title="向量数据库选型笔记", topic="数据库",
                                  note="选型时再看", tags="#选型，向量库, 选型", routes={"https://example.org/static/fav.png": {"type": "image/png", "b64": "iVBORw0KGgo="}})
        self.assertEqual((out["modeBefore"], out["button"], out["title"], out["mode"], out["rememberedButton"]),
                         ("true", "存为网址", "测试页", "link", "存为网址"), out)
        self.assertIn("让模型写一句简介", out["hint"])
        self.assertTrue(out["articleFieldsHidden"])
        self.assertIn("网址已收藏", out["first"])
        self.assertIn("主题：数据库", out["result"])
        self.assertIn("简介：测试简介：向量数据库选型笔记", out["result"])
        self.assertTrue(out["tagFieldShown"])
        self.assertIn("标签：选型、向量库", out["first"])                 # 自己填的标签马上就显示
        self.assertIn("标签：选型、向量库、示例", out["result"])          # 模型给的补在后面
        self.assertIn("已经收藏过", out["second"])
        self.assertEqual((out["menuAgain"]["level"], out["menuAgain"]["text"]), ("warn", "这个网址已经收藏过"))
        self.assertEqual((out["menuFirst"]["level"], out["menuFirst"]["text"]), ("ok", "网址已收藏，简介和标签稍后补上"))
        self.assertEqual([k for k, _ in seen], ["linkinfo", "linkinfo"])
        self.assertEqual((seen[0][1]["description"], seen[0][1]["excerpt"][:3]), ("一篇讲向量数据库选型的文章", "测试页"))
        rows = self.items()                                          # 两篇“网址”文档（数据库、未分组），没有正文文档
        self.assertEqual([r["kind"] for r in rows], ["link"] * 2)
        row = next(r for r in rows if "数据库" in r["title"])
        meta, body = self.body_of(row)
        self.assertEqual(meta["trust"], "external")
        self.assertEqual(body.count(self.URL), 1)
        self.assertIn("向量数据库选型笔记", body)
        self.assertIn("选型时再看", body)
        self.assertIn("  简介：测试简介：向量数据库选型笔记", body)
        self.assertIn("  标签：选型、向量库、示例", body)
        self.assertIn("<!-- icon: https://example.org/static/fav.png -->", body)
        self.assertNotIn("def one()", body)

    def test_open_input_window(self):
        """E8（T11）：调出输入框。第一次开一个小窗口，再按回到同一个；弹窗里的按钮也一样；关掉后再按重新开。"""
        out, seen = self.run_case("open_input_window", url=self.URL, html=page(self.CODE))
        self.assertEqual(out["commands"], ["_execute_action", "open-input", "save-selection"])
        self.assertEqual([r[0] for r in out["keyRows"]], ["_execute_action", "save-selection", "open-input"])   # 设置页列出三个快捷键
        self.assertIn("调出输入框", out["keyRows"][2][1])
        self.assertEqual(out["url"], self.base + "/?mini=1")
        self.assertEqual((out["first"]["opened"], out["win"]["type"]), (True, "popup"))
        self.assertEqual((out["second"]["opened"], out["second"]["id"], out["countAfterSecond"]), (False, out["first"]["id"], 1))
        self.assertEqual((out["isMini"], out["logo"], out["countAfterPopup"]), (True, 0, 1))
        self.assertIn("关闭窗口", out["hint"])
        self.assertEqual(out["urlAfterLogin"], self.base + "/?mini=1")                # 登录、换路由之后参数还在
        self.assertTrue(out["closedByEsc"])
        self.assertEqual((out["third"]["opened"], out["countAfterReopen"]), (True, 1))
        self.assertNotEqual(out["third"]["id"], out["first"]["id"])
        self.assertEqual(out["saveSelection"]["level"], "ok", out["saveSelection"])   # 没有选中：保存整页
        self.assertEqual([k for k, _ in seen], ["add"])

    def test_link_only_menu_uses_link_text(self):
        html = page('<p>参考 <a href="https://docs.example.net/guide">官方\n  上手指南</a>。</p>')
        out, seen = self.run_case("menu", menu="kb-link-only", url=self.URL, html=html, info={"linkUrl": "https://docs.example.net/guide"},
                                  storage={"describe": False})
        self.assertEqual((out["menu"]["level"], out["menu"]["text"]), ("ok", "网址已收藏"), out)
        self.assertEqual(seen, [])                                   # 设置里关掉了“生成简介和标签”：不排后台任务
        (row,) = self.items()
        body = self.body_of(row)[1]
        self.assertIn("[官方 上手指南](https://docs.example.net/guide)", body)
        self.assertNotIn(self.URL, body)

    def image_case(self, src: str, routes: dict, **kw):
        self.app.cfg.data["llm"]["external"]["vision_model"] = "mock-vision"
        html = page(f'<p>下面是架构图。</p><img src="{src}" alt="架构">').replace("<title>测试页</title>", "<title>系统架构说明</title>")
        with mock.patch.object(LLM, "transcribe_image", return_value=IMAGE_TEXT):
            return self.run_case("menu", menu="kb-image", url=self.URL, html=html, routes=routes, **kw)

    def test_save_image_same_origin(self):
        src = "https://example.org/img/arch%20v2.png?w=800"
        out, seen = self.image_case(src, {src: {"type": "image/png", "b64": base64.b64encode(PNG).decode()}}, info={"srcUrl": src})
        self.assertEqual((out["menu"]["level"], out["menu"]["via"]), ("ok", "page"), out)
        self.assertRegex(out["menu"]["text"], "^图片已入库")
        (row,) = self.items()
        meta = self.body_of(row)[0]
        self.assertEqual((meta["origin_url"], meta["origin_title"]), (self.URL, "系统架构说明"))
        self.assertRegex(row["source_key"], r"/uploads/writer/[0-9a-f]{8}/arch_v2\.png$")        # T41：文件名不带哈希，放在哈希子目录里
        item = self.call("GET", f"/v1/admin/items/{row['id']}")[1]
        self.assertEqual((item["origin_url"], item["origin_title"]), (self.URL, "系统架构说明"))

    def test_save_image_without_extension_gets_one_from_type(self):
        src = "https://example.org/media/9f3a"
        out, _ = self.image_case(src, {src: {"type": "image/png", "b64": base64.b64encode(PNG).decode()}}, info={"srcUrl": src})
        self.assertEqual(out["menu"]["via"], "page", out)
        self.assertRegex(self.items()[0]["source_key"], r"/[0-9a-f]{8}/9f3a\.png$")

    def test_save_image_cross_origin_fallback(self):
        src = "https://img.other.example/pic.png"                    # 跨域、不带允许跨域的响应头：页面里读不到
        routes = {src: {"type": "image/png", "b64": base64.b64encode(PNG).decode(), "blocked": True}}
        with mock.patch("kb.fetch.fetch", return_value=(PNG, src, "image/png", "direct")) as fetch:
            out, seen = self.image_case(src, routes, info={"srcUrl": src})
        self.assertEqual((out["menu"]["level"], out["menu"]["via"]), ("ok", "hub"), out)
        self.assertEqual(fetch.call_args[0][0], src)
        self.assertEqual([(o["origin_url"], o["origin_title"]) for _, o in seen], [(self.URL, "系统架构说明")])
        meta = self.body_of(self.items()[0])[0]
        self.assertEqual((meta["source_url"], meta["origin_url"]), (src, self.URL))

    def test_save_image_fallback_fails_with_reason(self):
        src = "https://img.other.example/secret.png"
        with mock.patch("kb.fetch.fetch", side_effect=OSError("HTTP Error 403: Forbidden")):
            out, _ = self.image_case(src, {src: {"type": "image/png", "b64": base64.b64encode(PNG).decode(), "blocked": True}}, info={"srcUrl": src})
        self.assertEqual((out["menu"]["level"], out["menu"]["via"], out["badge"]["text"]), ("bad", "hub", "!"), out)
        self.assertRegex(out["menu"]["text"], "^保存失败：.*403")
        self.assertEqual(out["badge"]["title"], out["menu"]["text"])
        self.assertIn("刚才：保存失败", out["last"])

    def test_popup_article_selection_preview_and_later(self):
        html = page("<p>先看这一段说明：函数一返回一。</p>" + self.CODE)
        out, seen = self.run_case("popup_article", url=self.URL, html=html, setup=select("先看这一段说明", "返回一。"), uncheck=True, later=True)
        self.assertEqual((out["selection"]["shown"], out["selection"]["checked"], out["selection"]["quote"]), (True, True, "先看这一段说明：函数一返回一。"), out)
        self.assertIn("已选中 15 个字", out["selection"]["info"])
        self.assertEqual((out["button"], out["buttonAfter"], out["moreOpen"]), ("保存选中内容", "保存", False))
        self.assertIn("已入库", out["result"])
        self.assertEqual(out["actions"], ["在知识库里打开"])
        self.assertEqual([(o["excerpt"], o["later"]) for _, o in seen], [(False, True)])
        idem = json.loads(self.store.meta_get("idem") or "{}")                      # T22：弹窗的“保存”也带
        self.assertEqual([v["path"] for v in idem.values()], ["/v1/add"])

    def test_readonly_token(self):
        out, seen = self.run_case("readonly_token", as_="reader", url=self.URL, html=page(self.CODE))
        self.assertIn("只读的", out["notice"])
        self.assertEqual((out["disabled"], out["disabledInLinkMode"]), (True, True))
        self.assertEqual(out["menu"]["level"], "bad")
        self.assertEqual((seen, self.items()), ([], []))

    def test_vault_from_extension(self):
        secret = "root 密码是 correct-horse-battery"
        out, _ = self.run_case("vault_from_extension", as_="admin", password="first-password-1", password2="second-password-2",
                               label="路由器", secret=secret)
        self.assertTrue(out["groups"] and all(re.fullmatch(r"[A-Z2-7]{4}", g) for g in out["groups"]), out["groups"])
        self.assertEqual(out["codeButtons"], ["复制", "我已经记下了"])
        self.assertTrue(out["codeStillShown"])
        self.assertIn("主密码不对", out["wrong"])
        self.assertEqual((out["read"], out["warnNormally"], out["warnWhileLocked"]), (secret, False, False))
        self.assertNotEqual(out["newGroups"], out["groups"])
        self.assertIn("公钥和你的私钥对不上", out["warn"])
        self.assertEqual((out["warnHasClose"], out["warnAfterEsc"]), (False, True))
        # T60：只换存入用的顶层 pubkey 时，没解锁不让存，一个 POST 都不发；解锁后也有警告（以前只比记录里的）
        self.assertIn("和这台设备记下的不一样", out["topAddState"])
        self.assertIn("先解锁再存", out["topAddMsg"])
        self.assertEqual((out["topPosts"], out["topWarn"]), (0, True))
        self.assertEqual([r["label"] for r in self.store.vault_items()], ["路由器"])
        dump = b"".join(f.read_bytes() for f in self.root.rglob("*") if f.is_file() and f.stat().st_size < 5_000_000)
        self.assertNotIn(b"correct-horse-battery", dump)             # 服务器上只有密文

    def test_store_shots_and_icons(self):
        """T71：上架用的三张 1280×800 的图（tests/e2e/_out/store/）；图标不用 innerHTML 之后三个页面里照旧画得出来。"""
        shots = E2E / "_out" / "store"
        shots.mkdir(parents=True, exist_ok=True)
        for old in shots.glob("*.png"):
            old.unlink()
        body = "<p>" + "这是一篇用来截图的文章，内容是假的。" * 8 + "</p>"
        out, _ = self.run_case("store_shots", as_="admin", url="https://example.org/notes/reading-list", shots=str(shots),
                               html=page(body).replace("测试页", "周末读什么（示例）"), shownHub="http://127.0.0.1:8765",
                               note="周末看", password="store-shot-password-1",
                               items=[["家里的路由器", "这是假的内容"], ["示例：备用邮箱", "这也是假的"]])
        self.assertIn("已连接", out["optionsMsg"])
        self.assertEqual(sorted(out["vaultItems"]), ["家里的路由器", "示例：备用邮箱"])
        self.assertEqual(out["popupTitle"], "周末读什么（示例）")
        for where in ("options", "popup", "vault"):
            got = out[where]
            self.assertEqual(got["left"], 0, where)                       # 占位的 <i data-icon> 都换掉了
            self.assertTrue(got["svgs"] and all(n >= 1 for n in got["svgs"]), (where, got["svgs"]))
            self.assertTrue(got["box"], where)                             # 图标里的图形有大小：是 SVG 命名空间里的元素，不是不认识的标签
            self.assertEqual(got["logo"], [["rect:svg", "g:svg", "circle:svg"]], where)
        import struct
        for name in ("options", "popup", "vault"):
            data = (shots / f"{name}.png").read_bytes()
            self.assertEqual(struct.unpack(">II", data[16:24]), (1280, 800), name)
            self.assertGreater(len(data), 8000, name)

    def test_vault_pin_first_use(self):
        """T60：保险箱是命令行建的。第一次没解锁存入时记下中心机给的公钥；之后公钥被换，没解锁就不让存。"""
        from kb import vault
        rec, _, keys = vault.create("first-password-1")
        self.assertEqual(self.call("POST", "/v1/vault/init", rec)[0], 200)
        out, _ = self.run_case("vault_pin")
        self.assertIsNone(out["pinBefore"])
        self.assertIn("没解锁也能存", out["stateBefore"])
        self.assertEqual(out["okMsg"], "已加密保存。")
        self.assertEqual(out["pinAfter"], {self.base: rec["pubkey"]})
        self.assertIn("和这台设备记下的不一样", out["stateSwapped"])
        self.assertIn("先解锁再存", out["refused"])
        self.assertEqual((out["posts"], out["pinEnd"]), (1, {self.base: rec["pubkey"]}))
        [row] = self.store.vault_items()
        self.assertEqual((row["label"], row["wrap"]), ("第一条", "seal"))
        self.assertEqual(vault.decrypt(keys, vault.get(self.store, row["id"])), "one")


def cn_date(iso: str) -> str:
    """网页列表里日期的写法：今年的“12 月 6 日”，别的年份带上年。"""
    y, m, d = map(int, iso.split("-"))
    return ("" if y == time.localtime().tm_year else f"{y} 年 ") + f"{m} 月 {d} 日"


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class HomeCase(ServerCase):
    """在真的浏览器里登录、操作，再到后端核对。"""

    def run_case(self, case: str, **job) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "job.json", Path(tmp) / "out.json"
            src.write_text(json.dumps({"base": self.base, "token": self.tokens[job.pop("as_", "writer")], "case": case, **job}, ensure_ascii=False), encoding="utf-8")
            p = subprocess.run(["node", str(E2E / self.SCRIPT), str(src), str(dst)], capture_output=True, text=True, timeout=240)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            out = json.loads(dst.read_text(encoding="utf-8"))
        self.assertNotIn("error", out, out.get("error"))
        self.assertEqual(out["pageErrors"], [])
        return out

    SCRIPT = "home.js"


class BrowseE2E(HomeCase):
    """T18：/排行 和 /网址 逐条查找，电脑和手机各走一遍。"""

    def go(self, **job):
        from tests.test_browse import Library
        Library.build(self)
        out = self.run_case("browse", **job)
        self.assertTrue(out["menuHasRank"])
        self.assertTrue(out["rankTitle"].startswith("3 个开源项目 · 按星标数 · 星标数最近一次更新是 " + cn_date("2026-12-06")), out["rankTitle"])
        self.assertEqual(out["rankRows"], [["1", "astral-sh/uv", "74.2k", ""], ["2", "reviewdog/reviewdog", "8.1k", "久未更新"], ["3", "someone/nostars", "", ""]])
        self.assertEqual(out["rankSorts"], ["星标多的在前", "最近有提交的在前", "最近存入的在前"])
        self.assertEqual((out["rankStray"], out["linkStray"]), ([], []))           # 没有按钮时不能漏出一个 "null"
        self.assertEqual(out["rankByAdded"], ["someone/nostars", "reviewdog/reviewdog", "astral-sh/uv"])
        self.assertEqual(out["rankFiltered"], ["reviewdog/reviewdog"])
        self.assertIn("6 个网址 · 在标题、网址、备注和标签里找“评审”", out["linkTitle"])
        rows = {r[0]: r for r in out["linkRows"]}
        self.assertEqual(rows["Conventional Comments"][1:5], ["https://conventionalcomments.org/", "_blank", "noopener noreferrer", "conventionalcomments.org"])
        self.assertEqual(rows["reviewdog 书签"][5], "网址：代码评审|已入库")              # 书签那一行留着，并标出这个网址也入库了
        self.assertEqual(rows["如何做好一次代码评审"][5], "已入库的网页")
        self.assertGreaterEqual(out["linkMarks"], 6)                                   # 命中的词加粗
        self.assertEqual(out["domains"][0], "github.com3")
        self.assertIn("只看 github.com", out["domainTitle"])
        self.assertEqual(len(out["domainRows"]), 3)
        self.assertTrue(all(h.startswith("github.com/") for h in out["domainRows"]), out["domainRows"])
        self.assertEqual(out["domainsAfter"], out["domains"])
        self.assertTrue(out["copied"].startswith("https://"), out["copied"])
        self.assertTrue(out["openedTitle"])
        self.assertEqual(out["backRows"], 6)
        self.assertIn("没有找到带“没有这个词”的网址", out["emptyText"])
        self.assertTrue(any("排行" in t and "只能在查找时用" in t for t in out["addModeRank"]), out["addModeRank"])
        self.assertEqual(set(out["overflow"].values()), {True}, out["overflow"])

    def setUp(self):
        super().setUp()
        from tests.test_browse import Library
        self.put = lambda *a, **k: Library.put(self, *a, **k)

    def test_desktop_light(self):
        self.go()

    def test_phone_dark(self):
        self.go(scheme="dark", **PHONE)


class RelatedE2E(HomeCase):
    """T19：阅读区里的“库里相关的”、存完之后的“库里相关的”。"""

    def text(self, title, body, tags):
        return f"# {title}\n\n" + "".join(f"{body}第 {i} 条和别的都不一样，编号 {i * 13}。\n\n" for i in range(14)) + f"TAGS={tags}\n"

    def go(self, **job):
        from tests.test_related import Lib
        up = lambda name, text: self.upload(name, text, category="dev")[1]["results"][0]      # noqa: E731
        a = up("a.md", self.text("RAG 评测笔记", "检索评测先定问题集，工具见 https://github.com/explodinggradients/ragas 。", "RAG,评测"))
        b = up("b.md", self.text("检索评测踩过的五个坑", "只看命中率不看排在第几，是最常见的坑。", "RAG,评测"))
        d = up("d.md", self.text("孤零零的一篇", "搬家时纸箱要按房间编号。", "搬家"))
        self.assertEqual([x["status"] for x in (a, b, d)], ["archived"] * 3, (a, b, d))
        Lib.put(self, "c0ffee0001", "explodinggradients/ragas", source_type="repo", repo="explodinggradients/ragas",
                source_url="https://github.com/explodinggradients/ragas", captured_at="2026-03-02")
        note = "向量检索的评测记录\n" + "这一轮换了切分方式，命中率从六成到七成五。" * 12 + "\nTAGS=RAG,评测"
        fake = HomeFlowE2E.fake_qmd
        stop = threading.Event()

        def work():                                  # 测试里没有起队列线程：这里替它做任务
            while not stop.is_set():
                row = self.store.queue_next()
                if row:
                    self.app._run_task(row)
                else:
                    time.sleep(0.1)
        t = threading.Thread(target=work, daemon=True)
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)):
            t.start()
            try:
                out = self.run_case("related", query="先定问题集", lonely="纸箱要按房间编号", lonelyTitle="孤零零", note=note, **job)
            finally:
                stop.set()
                t.join(20)
        self.assertRegex(out["head"], r"^库里相关的\s*2 篇$")
        self.assertEqual(out["rows"][0][:3], ["explodinggradients/ragas", "开源", "这篇里提到了它"])
        self.assertEqual(out["rows"][0][3], cn_date("2026-03-02"))
        self.assertEqual(out["rows"][1][:3], ["检索评测踩过的五个坑", "笔记", "同标签：RAG、评测"])
        self.assertEqual(out["order"][-2:], ["related", "reader-foot"])          # 在正文和底部按钮之间
        self.assertEqual((out["opened"], out["openedAfter"], out["openedCount"]), ("explodinggradients/ragas", "RAG 评测笔记", 1))
        self.assertEqual(out["lonelyBoxes"], 0)
        self.assertNotIn("相关", out["lonelyText"])                              # 不写“没有相关的”
        self.assertEqual(out["kind"], "笔记")
        self.assertEqual((out["foldSummary"], out["foldOpen"]), ("库里相关的 2 篇", True))
        self.assertEqual(sorted(out["foldRows"]), ["RAG 评测笔记", "检索评测踩过的五个坑"])
        self.assertEqual(set(out["foldWhy"]), {"同标签：RAG、评测"})
        self.assertIn(out["receiptOpened"], out["foldRows"])
        self.assertEqual(set(out["overflow"].values()), {True}, out["overflow"])

    def test_desktop_light(self):
        self.go()

    def test_phone_dark(self):
        self.go(scheme="dark", **PHONE)


class IdemE2E(HomeCase):
    """T22：网页提交带 Idempotency-Key；响应丢了再点一次不会存两遍。"""

    def test_lost_response_then_retry_is_one_reminder(self):
        out = self.run_case("idem_retry")
        self.assertIn("连不上服务器", out["failToast"])
        self.assertEqual(out["kept"], "明天 9 点 给服务器续费")                       # 输入还在
        self.assertIn("已设好提醒", out["done"])
        a, b, c = out["keys"]
        self.assertRegex(a, r"^[0-9a-f-]{36}$")
        self.assertEqual(a, b)                                                        # 再点一次：同一个键
        self.assertNotEqual(c, a)                                                     # 另一条：新的键
        self.assertRegex(out["addKey"], r"^[0-9a-f-]{36}-m$")
        texts = sorted(r["text"] for r in self.call("GET", "/v1/reminders", token="writer")[1]["reminders"])
        self.assertEqual(texts, ["另一件事", "给服务器续费"])
        saved = json.loads(self.store.meta_get("idem"))
        self.assertEqual(sorted(v["path"] for v in saved.values()), ["/v1/add", "/v1/reminders", "/v1/reminders"])


class ReviewE2E(HomeCase):
    """T21：/回顾 和空闲主页上的那一行。"""

    def seed(self):
        from tests.test_review import Lib
        now, day = time.time(), 86400
        put = lambda title, ago, **kw: Lib.put(self, title, days_ago=0, at=now - ago * day, **kw)     # noqa: E731
        for i in range(30):
            put(f"旧文档 {i}", 100 + i * 5 + (30 if i > 20 else 0), kind="md")                          # 避开“去年的这一周”
        self.shared = put("RAG 检索评测：我们踩过的五个坑", 208, kind="md", tags=["RAG", "评测"])
        put("RAG 评测到底该测什么", 0.01, tags=["RAG", "评测"])
        put("explodinggradients/ragas", 0.02, kind="repo", tags=["Agent"])
        put("一条备忘", 0.03, kind="memo")
        put("四天前的笔记", 4, kind="md", tags=["Agent"])
        put("二十天前的网页", 20, tags=["显卡"])
        self.oldest = put("Agents in production: what we learned", 19.5, later=1, category="ai")
        put("PostgreSQL 18 的异步 I/O 到底快了多少", 12.2, later=1)
        self.store.set_fields(put("这周看完的", 40, later=2), updated_at=now - day)
        put("私密的新增", 0.5, privacy="local", tags=["机密"], later=1)
        put("待确认的", 1, status="review")
        put("失败的", 1, status="failed")

    def go(self, **job):
        self.seed()
        fake = HomeFlowE2E.fake_qmd
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)):
            out = self.run_case("review", **job)
        a = out["first"]
        self.assertIn("这一周存了什么，哪些还没看", out["menu"])
        self.assertRegex(a["title"], r"^最近 7 天 · \d+ 月 \d+ 日 – \d+ 月 \d+ 日7 天30 天$")
        self.assertEqual(a["seg"], [["7 天", "true"], ["30 天", "false"]])
        self.assertEqual(a["cards"], [["added", "存入", "4", ""], ["later", "待看还没看", "2", "这周看完 1 篇"], ["pending", "待处理", "2", "1 待确认 · 1 失败"]])
        self.assertEqual(a["spark"], 7)
        self.assertRegex(a["sparkLabel"], r"^每天存入：(\d+、){6}\d+$")
        self.assertEqual(sum(map(int, a["sparkLabel"].split("：")[1].split("、"))), 4)
        self.assertEqual(a["kinds"], ["备忘 1", "笔记 1", "开源 1", "网页 1"])
        self.assertEqual(a["tags"], ["Agent2", "RAG1", "评测1"])                            # 私密那篇的标签不在里面
        self.assertEqual([r[0] for r in a["oldest"]], ["Agents in production: what we learned", "PostgreSQL 18 的异步 I/O 到底快了多少"])
        self.assertRegex(a["oldest"][0][1], r"^网页aiexample\.com放了 19 天标为已读$")
        self.assertEqual(a["sections"], ["放得最久的待看", "以前存的，也许现在用得上换一批"])
        self.assertEqual(len(a["old"]), 3)
        self.assertEqual(a["old"][0][:2], ["RAG 检索评测：我们踩过的五个坑", "和这周存的《RAG 评测到底该测什么》同标签：RAG、评测"])
        self.assertRegex(a["old"][0][2], r"^笔记dev(自己写的)?\d{4} 年 \d+ 月 \d+ 日存入$")
        for row in a["old"][1:]:
            self.assertRegex(row[1], r"^\d+ 个月前存的，之后没有动过$")
        self.assertEqual((out["placeholder"], out["chip"], out["stray"]), ("后面可以跟天数，例如 30", ["/回顾"], []))
        self.assertTrue(out["overflow"]["review"])
        self.assertTrue(out["reshuffled"])
        b = out["second"]
        self.assertEqual((b["cards"], b["old"][0][0]), (a["cards"], a["old"][0][0]))          # 数字不变；同标签的那篇还在
        self.assertNotEqual([r[0] for r in b["old"]], [r[0] for r in a["old"]])
        self.assertEqual(out["markButtons"], 2)
        self.assertEqual(self.store.get(self.oldest)["later"], 2)
        c = out["thirty"]
        self.assertRegex(c["title"], r"^最近 30 天 · ")
        self.assertEqual((c["cards"][0][2], c["spark"], c["seg"][1]), ("7", 0, ["30 天", "true"]))
        self.assertEqual(c["cards"][1][3], "这 30 天看完 2 篇")                               # 刚才标了一篇
        self.assertEqual(out["backToSeven"], ["", ["4", "1", "2"]])
        self.assertEqual(out["afterTag"], ["", ["#Agent"]])                                  # 用这个标签列出（T40）
        return out

    def test_review_light(self):
        out = self.go()
        self.assertLess(out["cardsLeft"][0] * 3, out["cardsLeft"][1])                         # 三列

    def test_review_dark_phone(self):
        out = self.go(scheme="dark", **PHONE)
        self.assertGreater(out["cardsLeft"][0], out["cardsLeft"][1] - 4)                      # 手机上“存入”占一整行

    def test_reader_has_two_cards_and_no_buttons(self):
        self.seed()
        out = self.run_case("review", as_="reader", emptyOnly=True)
        a = out["first"]
        self.assertEqual([c[:3] for c in a["cards"]], [["added", "存入", "4"], ["later", "待看还没看", "2"]])
        self.assertLess(out["cardsLeft"][0] * 3, out["cardsLeft"][1])                         # 两张卡片仍按三列的宽度靠左
        self.assertRegex(a["oldest"][0][1], r"放了 19 天$")                                   # 没有“标为已读”
        self.assertEqual(len(a["old"]), 3)

    def test_nothing_new(self):
        from tests.test_review import Lib
        for i in range(9):
            Lib.put(self, f"旧文档 {i}", days_ago=0, at=time.time() - (200 + i * 7) * 86400, kind="md")
        out = self.run_case("review", emptyOnly=True)
        a = out["first"]
        self.assertEqual((a["cards"], a["kinds"], a["old"], a["sections"]), ([], [], [], []))
        self.assertEqual(a["empty"], "这 7 天没有存新东西点左边的加号存一篇。")
        Lib.put(self, "第十篇旧的", days_ago=0, at=time.time() - 300 * 86400, kind="md")
        a = self.run_case("review", emptyOnly=True, scheme="dark")["first"]
        self.assertEqual(a["empty"], "这 7 天没有存新东西点左边的加号存一篇，或者看看下面这几篇以前存的。")
        self.assertEqual((a["cards"], len(a["old"]), a["sections"]), ([], 3, ["以前存的，也许现在用得上换一批"]))

    def test_weekline(self):
        self.seed()
        out = self.run_case("weekline")
        self.assertEqual((out["text"], out["bold"]), ("这一周存了 4 篇，待看里有 2 篇还没看", ["4", "2"]))
        self.assertEqual((out["order"], out["closeLabel"]), ([22, True], "这周不再提示"))
        self.assertNotRegex(out["docTitle"], r"^\(")                                          # 不是通知：不改页面标题
        self.assertRegex(out["seen"], r"^\d{4}-W\d\d$")
        self.assertEqual((out["afterClose"], out["inMini"], out["afterOpen"]), (False, False, False))
        self.assertEqual(out["opened"], [["/回顾"], out["seen"]])
        self.assertTrue(out["overflow"])

    def test_weekline_drops_the_zero_half(self):
        from tests.test_review import Lib
        Lib.put(self, "只有待看", days_ago=0, at=time.time() - 30 * 86400, later=1)
        out = self.run_case("weekline", scheme="dark", **PHONE)
        self.assertEqual((out["text"], out["bold"]), ("待看里有 1 篇还没看", ["1"]))


class TrashE2E(HomeCase):
    """T20：删除后的“撤销”（主页），后台的回收站页。"""

    def test_delete_undo(self):
        iid = self.upload("a.md", self.doc("venv 用法"), category="dev")[1]["results"][0]["id"]
        path = self.store.get(iid)["doc_path"]
        fake = HomeFlowE2E.fake_qmd
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)), \
                mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("delete_undo", query="venv")
        self.assertIn("会先放进回收站，保留 30 天", out["confirmText"])
        self.assertEqual(out["confirmFocus"], "取消")
        self.assertRegex(out["toast"], r"^已删除《venv 用法》，30 天内可以在回收站找回撤销$")
        self.assertTrue(out["rowHidden"])
        self.assertEqual(out["afterUndo"], ["venv 用法"])
        self.assertEqual(out["stillAt5s"], 1)
        self.assertGreater(out["goneAfterMs"], 7000)
        self.assertEqual(self.store.get(iid)["status"], "removed")                    # 第二次删了没撤销
        self.assertTrue((self.cfg.path("state").parent / "trash" / iid / "doc.md").is_file())
        self.assertFalse((self.root / path).exists())

    def test_admin_trash(self):
        a, b = (self.upload(f"{n}.md", self.doc(f"venv {n}"), category="dev")[1]["results"][0]["id"] for n in "ab")
        d = self.upload("d.md", self.doc("拿不准的一篇", "拿不准"))[1]["results"][0]["id"]
        with mock.patch("kb.manage.reindex", return_value=True):
            self.call("DELETE", f"/v1/items/{a}", token="writer")
            self.call("POST", f"/v1/admin/items/{d}/reject", {})
            out = self.run_case("trash", as_="admin", restore=a)
        self.assertEqual((out["badge"], out["title"]), ("2", "回收站"))
        self.assertNotIn("warn", out["badgeClass"])                                   # 不是待办，不用警示色
        rows = {r[0][:6]: r for r in out["rows"]}
        self.assertEqual(rows["venv a"][0], "venv a笔记 · a.md")                           # T41 起上传的文件名不带哈希
        self.assertEqual((rows["venv a"][1], rows["venv a"][2], rows["venv a"][3]), ("dev", "刚刚 · writer", "还留 30 天"))
        self.assertEqual((rows["拿不准的一篇"[:6]][1], rows["拿不准的一篇"[:6]][2]), ("丢弃的草稿", "刚刚 · admin"))
        self.assertIn("保留 30 天，到期自动清掉", out["note"])
        self.assertRegex(out["foot"], r"^共 2 篇 · 占 \d+ (B|KB)$")
        self.assertEqual((out["clearText"], out["clearPicked"]), ("清空回收站", "彻底删除 1 篇"))
        self.assertIn("已放回 dev 分类。自动同步关着：在后台点“立即同步”之后才能搜到", out["restoreToast"])   # 测试服务的自动同步是关的（T89）
        self.assertIn("去看看", out["restoreToast"])
        self.assertEqual((out["badgeAfter"], out["itemsRows"]), ("1", 1))
        self.assertIn("venv a", out["itemsText"])
        self.assertIn("清空回收站？", out["clearDialog"])
        self.assertIn("1 篇文档和它们的历史版本会被彻底删除，不能找回。", out["clearDialog"])
        self.assertEqual(out["clearFocus"], "取消")
        self.assertIn("回收站是空的", out["empty"])
        self.assertTrue(out["badgeHidden"])
        self.assertEqual(out["keepDays"], "30")
        self.assertIn("回收站已关闭", out["closed"])
        self.assertTrue(out["overflow"])
        self.assertEqual(self.store.get(a)["status"], "archived")
        self.assertEqual(self.store.get(d)["status"], "rejected")
        self.assertFalse((self.cfg.path("state").parent / "trash" / d).exists())

    def run_case(self, case, **job):
        self.SCRIPT = "admin.js" if case == "trash" else "home.js"
        return super().run_case(case, **job)


class HomeE2E(HomeCase):
    """主页（T6 起）：改正文和历史版本、图片、后台的两张表。"""

    def test_edit_body_and_versions(self):
        iid = self.upload("a.md", self.doc(extra="```bash\nexport A=1\n```"), no_llm=True, category="dev")[1]["results"][0]["id"]
        new_body = "# 我改的\n\n" + "这是在网页里重写的正文。" * 20 + "\n\n```python\nprint('web')\n```\n"
        out = self.run_case("edit_body_and_versions", id=iid, newBody=new_body)
        self.assertIn("python -m venv", out["original"])
        self.assertIn("还没有旧版本", out["emptyText"])
        self.assertEqual(out["afterEdit"], new_body)
        self.assertEqual(out["rows"], 1)
        self.assertIn("有没保存的修改", out["confirmText"])                # 有改动时关闭要确认，默认焦点不在危险按钮上
        self.assertEqual((out["confirmFocus"], out["stillOpen"]), ("继续编辑", 1))
        old_lines = [ln for ln in out["original"].split("\n") if ln.strip()]
        gone = [ln for ln in out["del"] if ln.strip()]                    # 差别是在浏览器里按行比出来的
        self.assertTrue(set(gone) <= set(old_lines) and "export A=1" in gone and "# venv 用法" in gone, gone)
        self.assertNotIn("```", gone)                                     # 两版都有的行不算改动
        self.assertIn("# 我改的", out["add"])
        self.assertRegex(out["barText"], r"和现在相比有 \d+ 行不同")
        self.assertTrue(out["backOnForm"])
        self.assertEqual(out["filled"], out["original"])                  # “填回正文”把它填回编辑框
        self.assertEqual(out["afterRestore"], out["original"])            # 保存之后正文回到原样
        self.assertEqual(out["rowsAfterRestore"], 2)                      # 被换下去的那版也留下了
        meta, body = pipeline.read_frontmatter(self.root / self.store.get(iid)["doc_path"])
        self.assertEqual(meta["revisions"], 2)
        self.assertEqual(meta["code_sha256"], pipeline.code_meta(body)["code_sha256"])
        self.assertEqual(len(pipeline.list_versions(self.cfg, iid)), 2)

    def test_saved_image_shows(self):
        import struct
        import zlib
        from tests.test_assets import Site

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 8, 2, 0, 0, 0)) \
            + chunk(b"IDAT", zlib.compress((b"\x00" + b"\xc0\x40\x20" * 3) * 2)) + chunk(b"IEND", b"")
        site = Site()
        self.addCleanup(site.close)
        site.files["/ok.png"] = ("image/png", png, False)
        url = site.page("/p", ["/ok.png", "/gone.png"])
        r = process_source(self.cfg, self.store, url, Options(category="dev", no_llm=True))
        self.assertEqual(r["status"], "archived", r)
        out = self.run_case("image_shows", id=r["id"])
        self.assertEqual(out["assets"], 1)
        self.assertEqual(len(out["imgs"]), 1)
        self.assertRegex(out["imgs"][0]["src"], rf"^/v1/items/{r['id']}/assets/[0-9a-f]{{12}}\.png$")
        self.assertEqual((out["imgs"][0]["w"], out["imgs"][0]["h"]), (3, 2))          # 真的画出来了
        self.assertEqual(out["external"], 0)                                          # 不去加载外站
        self.assertEqual(len(out["missing"]), 1)
        self.assertIn("没有存下来", out["missing"][0]["text"])
        self.assertEqual(out["missing"][0]["href"], site.base + "/gone.png")

    def test_table_shows(self):
        """T33：网页里的表格和 SVG 图从抓取一路走到页面：表格画成表格，图给说明和原地址。"""
        from tests.test_assets import PARA, Site
        site = Site()
        self.addCleanup(site.close)
        site.pages["/t"] = ("<html><head><title>venv 用法</title></head><body><article><h1>venv 用法</h1>" + PARA
                            + '<span class="expandable-image"><img src="/arch.svg" alt="架构图"></span>' + PARA
                            + "<table><tr><th>命令</th><th>作用</th></tr>"
                            + "<tr><td><code>a | b</code></td><td>管道：把 a 的输出<br>交给 b</td></tr>"
                            + '<tr><td colspan="2">两格合成一格，带 <a href="/doc">链接</a></td></tr></table>' + PARA
                            + "</article></body></html>")
        r = process_source(self.cfg, self.store, site.base + "/t", Options(category="dev", no_llm=True))
        self.assertEqual(r["status"], "archived", r)
        out = self.run_case("table_shows", id=r["id"])
        rows = out["rows"]
        self.assertEqual(len(rows), 3, rows)
        self.assertEqual([c["tag"] for c in rows[0]], ["th", "th"])
        self.assertEqual([c["text"] for c in rows[0]], ["命令", "作用"])
        self.assertEqual(rows[1][0]["text"], "a | b")                                  # 格子里的 | 是字
        self.assertEqual(rows[1][0]["code"], 1)
        self.assertEqual((rows[1][1]["text"], rows[1][1]["br"]), ("管道：把 a 的输出交给 b", 1))
        self.assertEqual(rows[2][0]["text"], "两格合成一格，带 链接")
        self.assertEqual(rows[2][0]["links"], 1)
        self.assertEqual(len(rows[2]), 2)                                              # 合并的格子：第二格留空
        self.assertEqual(out["missing"], ["图片「架构图」（没有存下来） 原地址"])            # SVG 不存，给说明和原地址
        self.assertNotIn("KBMEDIA", out["text"])
        self.assertNotIn("kbmedia", out["text"])

    def test_llm_usage_table(self):
        from kb import usage
        out = self.run_case("llm_table", as_="admin")
        self.assertIn("今天外部 0 次，本地 0 次", out["head"])
        self.assertEqual((out["rows"], out["empty"]), ([], "这段时间没有调用过模型"))
        self.assertIn("没有设每日上限", out["help"])
        usage.record(self.store, "external", {"prompt_tokens": 120345, "completion_tokens": 8231}, calls=31)
        usage.record(self.store, "local", calls=4)
        self.cfg["llm"]["daily_external_calls"] = 200
        out = self.run_case("llm_table", as_="admin")
        self.assertIn("今天外部 31 次 / 上限 200，本地 4 次", out["head"])
        self.assertEqual(out["rows"], [[usage.day(), "31", "120,345", "8,231", "4", "0", "0"]])
        self.assertIn("每天最多调用外部模型 200 次", out["help"])


    def test_backup_verified_badge(self):
        from unittest import mock
        from kb import backup
        backup.create(self.cfg, self.store, check=False)
        out = self.run_case("backup_badge", as_="admin", tag="none")
        self.assertEqual((out["overview"]["badges"], out["system"]["badges"]), ([], []))      # 没验证过：什么都不加
        backup.create(self.cfg, self.store)
        out = self.run_case("backup_badge", as_="admin", tag="ok")
        self.assertEqual(out["overview"]["badges"], [["badge ok", "已验证"]])
        self.assertEqual(out["system"]["badges"], [["badge ok", "已验证"]])
        with mock.patch.object(backup, "verify", return_value={"ok": False, "files": 5, "docs": 0, "problems": ["甲", "乙"]}):
            backup.create(self.cfg, self.store)
        out = self.run_case("backup_badge", as_="admin", tag="bad")
        self.assertEqual(out["overview"]["badges"], [["badge warn", "验证没过（2 个问题）"]])
        self.assertEqual(out["system"]["badges"], [["badge warn", "验证没过（2 个问题）"]])
        self.assertIn("上次备份验证没过（2 个问题），可能恢复不出完整的库", out["overview"]["text"])   # 出现在“需要处理”里

    def test_backup_age_uses_warn_days(self):
        """T57：概览里“上次备份是 N 天前”和 kb doctor 用同一个 [backup] warn_days；0 不提醒。"""
        self.store.meta_set("last_backup", json.dumps({"at": time.time() - 20 * 86400, "file": "x.tar.gz", "size": 1, "verified": True}))
        for days, shown in ((30, False), (10, True), (0, False)):
            with self.subTest(warn_days=days):
                self.cfg["backup"]["warn_days"] = days
                out = self.run_case("backup_badge", as_="admin", tag=f"age{days}")
                self.assertEqual("上次备份是 20 天前" in out["overview"]["text"], shown)



if __name__ == "__main__":
    unittest.main()


PHONE = {"viewport": {"width": 390, "height": 780}, "touch": True}


class HomeFlowE2E(HomeCase):
    """T13b：主页的整套流程在电脑和手机两种宽度、亮暗两套配色下各走一遍，截图放在 tests/e2e/_out/。"""

    def seed(self):
        import time
        a = self.upload("a.md", self.doc(extra="```bash\nexport A=1\n```\n\nTAGS=k8s,部署"), category="dev")[1]["results"][0]
        self.upload("b.md", self.doc("pip 的缓存", extra="TAGS=k8s,缓存"), category="dev")
        self.upload("c.md", self.doc("以后再看的一篇"), category="dev", later=True)
        self.call("POST", "/v1/add", {"memo": "venv 记得先激活", "tags": "随手记"}, token="writer")
        code, r, _ = self.call("POST", "/v1/reminders", {"text": "给域名续费", "due": time.time() - 120}, token="writer")
        self.assertEqual(code, 200, r)
        self.assertEqual(a["status"], "archived", a)
        return a["id"]

    def check(self, out, phone=False):
        self.assertEqual(out["quick"][:2], ["最近", "开源"])
        self.assertEqual(out["quick"][2:], ["待看1", "提醒1", "加密"])            # 数量只在大于 0 时显示
        self.assertEqual(out["quickIcons"], 5)
        self.assertEqual(out["dueRows"], 1)                                      # 到期的提醒直接列在输入框下面
        self.assertGreaterEqual(out["results"], 2)
        self.assertTrue(any("1 段代码" in m for m in out["meta"]), out["meta"])
        self.assertEqual((out["sortInTitle"], out["filterPills"]), (1, 4))       # 排序在结果标题行；筛选行是四个选择框
        self.assertEqual((out["clearBefore"], out["clearAfter"], out["chip"]), (False, True, ["/笔记"]))
        self.assertIn("用语义检索再找一次", out["emptyButtons"])
        self.assertIn("存一篇进来", out["emptyButtons"])
        self.assertTrue(any("导入" in t and "只能在添加时用" in t for t in out["slashOff"]), out["slashOff"])
        self.assertGreaterEqual(out["slashIcons"], 10)
        if not phone:
            self.assertIn("选择", out["slashFoot"])
        self.assertEqual((out["kind"], out["tagsPrefill"], out["notePrefill"]), ("网址", "RAG笔记，评测", "讲得很清楚，周末看。"))
        self.assertIn("认出来的", out["tagHint"])
        self.assertEqual(out["checks"], ["待看"])                                 # 网址不支持私密；待看在前
        self.assertEqual(out["addbarVisible"], phone)                            # 手机上“取消 / 添加”固定在底部
        self.assertIn("已入库", out["taskText"])
        self.assertTrue(out["remindDisabled"])
        self.assertEqual(out["remindExamples"], ["明天 9 点", "周五下午 3 点", "每月 1 号"])
        self.assertTrue(out["remindFilled"].startswith("明天 9 点"))
        # 时间已过（T16）：说清楚、不让存、给三个改法；点了“1 小时后”就能存
        self.assertRegex(out["pastBanner"], r"今天 00:00 已经过了（现在是 \d\d:\d\d）。改一下时间再存。")
        self.assertTrue(out["pastDisabled"])
        self.assertEqual(out["pastInvalid"], "true")
        self.assertEqual(len(out["pastFixes"]), 3)
        self.assertEqual(out["pastFixes"][0], "1 小时后")
        self.assertIn(out["pastFixes"][1], ("今晚 8 点", "明晚 8 点"))
        self.assertEqual(out["pastFixes"][2], "明天 0 点")
        self.assertEqual((out["pastFixedBanner"], out["pastFixedInvalid"]), (0, None))
        self.assertTrue(3300_000 < out["pastFixedDue"] <= 3600_000, out["pastFixedDue"])
        # 像账号密码的短输入（T17）：只提示不拦；“改为加密”把第一行放进标签，内容不动
        self.assertEqual(out["hintPlain"], 0)
        # 两行的输入按现有规则识别为笔记（带换行的不算备忘），所以是笔记的那句话
        self.assertEqual(out["hintText"], "看起来是账号和密码。笔记是明文保存的，会交给模型处理，能被查到，也会进备份。放进保险箱更合适。")
        self.assertEqual((out["hintKind"], out["hintAddDisabled"]), ("笔记", False))
        self.assertEqual((out["hintLabel"], out["hintAfter"]), ("阿里云测试机 47.98.12.6", 0))
        self.assertEqual(out["hintBody"], "阿里云测试机 47.98.12.6\nroot Xk9#mP2vLq")
        self.assertTrue(any(t.startswith("待处理") for t in out["menuItems"]), out["menuItems"])
        self.assertEqual(out["themeSeg"], ["跟随系统", "浅色", "深色"])
        self.assertEqual((out["themeAfter"], out["themeReset"]), ("dark", ""))
        self.assertEqual(out["drawerTabs"], ["内容", "历史版本"])
        self.assertTrue(any(t.startswith("Kubernetes") and "用过 2 次" in t for t in out["tagSuggest"]), out["tagSuggest"])
        self.assertEqual({k: v for k, v in out["overflow"].items() if not v}, {})    # 没有横向滚动
        if phone:
            self.assertEqual(round(out["drawerWidth"]), 390)                            # 手机上抽屉是全屏
        else:
            self.assertEqual((out["keys"], out["ctrlK"]), (7, True))
        # 网址真的带着标签存进去了：认出来的两个 + 手动加的一个
        (p,) = (self.cfg.path("library") / "_links").glob("*.md")
        text = p.read_text(encoding="utf-8")
        self.assertIn("](https://example.com/rag-eval)", text)
        self.assertIn("  标签：RAG笔记、评测、手动加的", text)
        self.assertIn("网址：测试主题", text)

    def fake_qmd(self, cfg, mode, query, coll, n, flt, timeout=30):
        """代替 qmd：在入库的文档里按字面找，结果的样子和 qmd 给的一样（测试不碰这台机器的全局索引）。"""
        rows = []
        for p in sorted(self.cfg.path("library").rglob("*.md")):
            meta, body = pipeline.read_frontmatter(p)
            if query.lower() in body.lower():
                rows.append({"file": f"qmd://{coll}/{p.relative_to(self.cfg.path('library')).as_posix()}", "title": meta.get("title") or p.stem,
                             "score": 0.9, "line": 3, "snippet": body.strip()[:200], "metadata": meta})
        return rows[:n]

    def flow(self, **job):
        iid = self.seed()
        self.upload("id.md", self.doc("带密钥的", extra=f"身份证 {VALID_ID}"))          # 待处理 1 条：头像菜单里有一行
        with mock.patch("kb.quick._page_info", return_value=("RAG 评测怎么做", "")), mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("kb.search._qmd", self.fake_qmd), mock.patch("kb.search._deep", lambda cfg, q, coll, n, flt, rerank: self.fake_qmd(cfg, "query", q, coll, n, flt)):
            return self.run_case("home_flow", id=iid, query="venv", linkLine="RAG笔记 评测 https://example.com/rag-eval 讲得很清楚，周末看。", **job)

    def test_desktop_light(self):
        self.check(self.flow())

    def test_desktop_dark(self):
        self.check(self.flow(scheme="dark"))

    def test_phone_light(self):
        self.check(self.flow(**PHONE), phone=True)

    def test_phone_dark(self):
        self.check(self.flow(scheme="dark", **PHONE), phone=True)

    def mini(self, **job):
        self.seed()
        for i in range(6):
            self.upload(f"m{i}.md", self.doc(f"venv 笔记 {i}"), category="dev")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", self.fake_qmd):
            out = self.run_case("mini_mode", query="venv", viewport={"width": 720, "height": 520}, **job)
        self.assertEqual(out["logo"], 0)                                         # 不显示标志
        self.assertRegex(out["hint"], r"/ 命令.*添加.*Esc 关闭窗口")
        self.assertLess(out["boxTop"], 70)                                       # 输入框贴着顶栏
        self.assertTrue(out["focused"])
        self.assertEqual(out["selected"], "venv")                                # 窗口得到焦点：全选
        self.assertGreaterEqual(out["results"], 5)
        self.assertFalse(out["hintWhileResults"])
        self.assertLess(out["boxTopScrolled"], 20)                               # 结果滚动时输入框吸顶
        self.assertTrue(out["stillMini"])
        self.assertEqual((out["afterFirstEsc"], out["afterSecondEsc"]), (["", 0], 1))   # 先清空，再按才关窗口
        self.assertTrue(out["overflow"])

    def test_mini_mode_light(self):
        self.mini()

    def test_mini_mode_dark(self):
        self.mini(scheme="dark")

    def test_empty_library_guide(self):
        out = self.run_case("empty_library")
        self.assertIn("库里还没有东西", out["guide"])
        self.assertIn("存第一篇", out["guide"])
        self.assertTrue(out["quickHidden"] and out["overflow"])
        out = self.run_case("empty_library", as_="reader")
        self.assertIn("只有读权限", out["guide"])
        self.assertNotIn("存第一篇", out["guide"])


class TagSearchE2E(HomeCase):
    """T40：主页输入框里打 # 选标签，按标签列出、在标签里找；阅读区里的标签点了列出。"""

    def seed(self):
        from tests.test_find_tag import ready

        def doc(rel, id, title, tags, day, body):
            p = self.cfg.path("library") / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": id, "title": title, "category": rel.split("/")[0], "source_type": "web", "trust": "external",
                    "privacy": "external", "status": "active", "captured_at": day, "tags": tags}
            p.write_text(pipeline.render_doc(head, f"# {title}\n\n{body}\n"), encoding="utf-8")
            ready(self.cfg, rel, id, title, captured_at=day)
        doc("dev/redis-a.md", "aaaaaa0001", "Redis 缓存穿透怎么防", ["Redis", "缓存"], "2026-12-01", "缓存穿透：查不到的键也缓存一个空值。")
        doc("dev/redis-b.md", "bbbbbb0001", "Redis 持久化：RDB 和 AOF", ["Redis"], "2026-11-20", "部署时打开 AOF。")
        doc("deploy/k8s.md", "cccccc0001", "Kubernetes 滚动发布", ["k8s", "部署"], "2026-11-10", "滚动发布时缓存要预热。")
        doc("dev/py.md", "dddddd0001", "Python 描述符", ["Python"], "2026-10-01", "Python 的描述符协议。")
        for i in range(52):
            doc(f"dev/batch-{i:02d}.md", f"eeeeee{i:04d}", f"批量导入的第 {i} 篇", ["批量"], f"2026-0{1 + i // 10}-{10 + i % 10:02d}", "批量。")

    def go(self, **job):
        self.seed()
        fake = HomeFlowE2E.fake_qmd
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)), \
                mock.patch("kb.search._deep", lambda cfg, q, coll, n, flt, rerank: fake(self, cfg, "query", q, coll, n, flt)):
            out = self.run_case("tag_search", **job)
        self.assertEqual(out["menuAll"][:2], ["批量52 篇", "Redis2 篇"])                    # 只打了 #：用得最多的在前
        self.assertEqual(len(out["menuAll"]), 6)
        self.assertEqual(out["menuRe"], ["Redis2 篇"])
        self.assertEqual(out["listed"]["chips"], ["#Redis"])
        self.assertEqual(out["listed"]["input"], "")
        self.assertEqual(out["listed"]["title"], "带标签“Redis”的 2 篇 · 新的在前")
        self.assertEqual(out["listed"]["rows"], ["Redis 缓存穿透怎么防", "Redis 持久化：RDB 和 AOF"])
        self.assertEqual(out["listed"]["sort"], 0)                                           # 只列出时没有排序
        self.assertEqual(out["listed"]["placeholder"], "回车列出，或输入词筛选")
        self.assertRegex(out["inTag"]["title"], r"^1 条结果 · [\d.]+ 秒 · 关键词 · 只在带标签“Redis”的文档里$")
        self.assertEqual(out["inTag"]["rows"], ["Redis 缓存穿透怎么防"])                    # 讲缓存的 k8s 那篇不带这个标签
        self.assertEqual(out["missIn"]["text"], "带标签“Redis”的文档里没有找到")
        self.assertEqual(out["missIn"]["buttons"], ["只列出带“Redis”的", "不限标签再找", "用语义检索再找一次"])
        self.assertEqual(out["relisted"], ["Redis 缓存穿透怎么防", "Redis 持久化：RDB 和 AOF"])
        self.assertEqual(out["afterBackspace"], [])
        self.assertEqual(out["inline"]["chips"], ["#k8s"])
        self.assertEqual(out["inline"]["rows"], ["Kubernetes 滚动发布"])
        self.assertEqual(out["onEnter"]["chips"], ["#Redis"])
        self.assertEqual(out["onEnter"]["input"], "部署")
        self.assertEqual(out["onEnter"]["rows"], ["Redis 持久化：RDB 和 AOF"])
        self.assertEqual(out["afterRecent"], ["/最近"])
        self.assertEqual(out["unknown"]["text"], "没有文档带标签“没有这个”")
        self.assertEqual(out["unknown"]["buttons"], ["把 没有这个 当作词来找"])
        self.assertEqual(out["asWord"], ["没有这个", []])
        self.assertEqual(out["readerTags"], ["标签", "#Python"])
        self.assertEqual(out["fromReader"]["chips"], ["#Python"])
        self.assertEqual(out["fromReader"]["rows"], ["Python 描述符"])
        self.assertEqual(out["canon"], ["#Redis"])                                            # 输入 #redis，小块换成库里的写法
        self.assertEqual(out["cap"]["title"], "带标签“批量”的 50 篇 · 新的在前 · 只列出最新的 50 篇，加上词可以在里面找")
        self.assertEqual(len(out["cap"]["rows"]), 50)
        self.assertEqual(out["cap"]["rows"][0], "批量导入的第 51 篇")
        self.assertEqual(out["addMode"], [])                                                  # 进添加模式时去掉标签小块
        self.assertEqual({k: v for k, v in out["overflow"].items() if not v}, {})
        return out

    def test_desktop_light(self):
        out = self.go()
        self.assertIn("# 按标签找", out["slashFoot"])

    def test_phone_dark(self):
        self.go(scheme="dark", **PHONE)

    def test_ime(self):
        """T48：中文输入法组字时不把“#词”变成小块、回车不查找；上屏后照常。"""
        self.seed()
        fake = HomeFlowE2E.fake_qmd                 # 不靠本机装没装 qmd：以前没有这一行，没装 qmd 的机器上这一项会失败
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)):
            out = self.run_case("tag_ime")
        self.assertIn("input*", out["events"])                                              # 模拟的确实是组字
        self.assertEqual(out["menuAll"], 6)
        self.assertEqual(out["menuComposing"], ["Redis2 篇"])
        self.assertEqual((out["composingSpace"]["chips"], out["composingSpace"]["input"]), ([], "＃redis "))
        self.assertEqual(out["composingEnter"]["chips"], [])
        self.assertNotIn("条结果", out["composingEnter"]["out"])
        self.assertEqual((out["committed"]["chips"], out["committed"]["input"]), ([], "＃redis"))
        self.assertEqual((out["chipAfterSpace"]["chips"], out["chipAfterSpace"]["input"]), (["#Redis"], ""))
        self.assertEqual((out["pinyin"]["chips"], out["pinyin"]["input"]), ([], "＃huan cun"))
        self.assertEqual(out["menuHanzi"], ["缓存1 篇"])
        self.assertEqual((out["hanzi"]["chips"], out["hanzi"]["input"]), (["#缓存"], ""))

    def test_several_tags(self):
        """T46：几个标签小块，文档要同时带。"""
        self.seed()
        fake = HomeFlowE2E.fake_qmd
        for job in ({}, dict(scheme="dark", **PHONE)):                                     # 电脑亮色、手机暗色
            with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)):
                out = self.run_case("tag_multi", **job)
            self.check_several_tags(out)

    def check_several_tags(self, out):
        self.assertEqual(out["both"], {"chips": ["#Redis", "#缓存"], "title": "同时带标签“Redis”“缓存”的 1 篇 · 新的在前", "rows": ["Redis 缓存穿透怎么防"]})
        self.assertRegex(out["withWord"], r"^1 条结果 · [\d.]+ 秒 · 关键词 · 只在同时带标签“Redis”“缓存”的文档里$")
        self.assertEqual(out["afterBackspace"], ["#Redis"])
        self.assertNotIn("Redis2 篇", out["menu"])                                          # 已经选了的不列
        self.assertIn("缓存1 篇", out["menu"])
        self.assertEqual((out["picked"], out["afterX"]), (["#Redis", "#缓存"], ["#Redis"]))
        self.assertEqual(out["relisted"], ["Redis 缓存穿透怎么防", "Redis 持久化：RDB 和 AOF"])
        self.assertEqual(out["none"], {"text": "没有文档同时带这几个标签", "buttons": ["去掉 #Redis", "去掉 #部署"]})
        self.assertEqual(out["afterDrop"], ["#Redis"])
        self.assertEqual(out["fromReader"], ["#缓存"])                                        # 阅读区里点的：只剩它
        self.assertTrue(out["overflow"])

    def test_any_and_not(self):
        """T64：“#a|b”带其中任何一个，“-#a”不带。"""
        self.seed()
        fake = HomeFlowE2E.fake_qmd
        for job in ({}, dict(scheme="dark", **PHONE)):                                     # 电脑亮色、手机暗色
            with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", lambda *x, **k: fake(self, *x, **k)):
                out = self.run_case("tag_scope", **job)
            self.assertEqual(out["any"], {"chips": ["#Redis 或 k8s"], "title": "带标签“Redis”或“k8s”的 3 篇 · 新的在前",
                                          "rows": ["Redis 缓存穿透怎么防", "Redis 持久化：RDB 和 AOF", "Kubernetes 滚动发布"]})
            self.assertEqual(out["anyNot"], {"chips": ["#Redis 或 k8s", "-#缓存"], "title": "带标签“Redis”或“k8s”、不带“缓存”的 2 篇 · 新的在前",
                                             "rows": ["Redis 持久化：RDB 和 AOF", "Kubernetes 滚动发布"]})
            self.assertEqual(out["negClass"], ["-#缓存"])
            self.assertNotEqual(out["colors"][0], out["colors"][1])                        # 不带的用提示色，和要带的分得开
            self.assertRegex(out["withWord"], r"^\d 条结果 · [\d.]+ 秒 · 关键词 · 只在带标签“Redis”或“k8s”、不带“缓存”的文档里$")
            self.assertEqual(out["afterBackspace"], ["#Redis 或 k8s"])
            if "viewport" not in job:                                                      # 手机上菜单底下的按键说明是藏着的
                self.assertIn("不带", out["menuFoot"])
            self.assertEqual(out["pickedNot"], ["#Redis 或 k8s", "-#Python"])
            self.assertEqual(out["onlyNot"], {"toast": "只有“不带”的标签：再输入一个词，或者加一个要带的标签", "chips": ["-#Python"]})
            self.assertRegex(out["onlyNotWord"], r"只在不带标签“Python”的文档里$")
            self.assertEqual(out["pickedAny"], ["#Redis 或 k8s"])
            self.assertEqual(out["allAny"], {"chips": ["#部署", "#Redis 或 k8s"], "rows": ["Kubernetes 滚动发布"]})
            self.assertEqual(out["none"], {"text": "没有文档符合这几个标签条件", "buttons": ["去掉 #Python", "去掉 -#Python"]})
            self.assertEqual(out["afterDrop"], ["#Python"])
            self.assertEqual(out["anyGone"], {"text": "没有文档带标签“没有甲”或“没有乙”", "buttons": ["去掉 #没有甲 或 没有乙"]})
            self.assertTrue(out["overflow"])

    def test_case_sensitive_tags(self):
        """T44：ReAct 和 React 是两个标签。打 #react 加空格选中的是 React；标签栏里已经有 React，补全里还有 ReAct。"""
        from tests.test_find_tag import ready
        for rel, id, tags in (("ai/agent-a.md", "aaaaaa0001", ["ReAct", "Agent"]), ("ai/agent-b.md", "bbbbbb0001", ["ReAct"]),
                              ("web/react.md", "cccccc0001", ["React"])):
            p = self.cfg.path("library") / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": id, "title": rel, "category": rel.split("/")[0], "source_type": "web", "trust": "external",
                    "privacy": "external", "status": "active", "captured_at": "2026-12-01", "tags": tags}
            p.write_text(pipeline.render_doc(head, f"# {rel}\n\n正文。\n"), encoding="utf-8")
            ready(self.cfg, rel, id, rel, captured_at="2026-12-01")
            self.store.upsert(id=id, source_key=f"https://example.com/{id}", content_sha="", kind="web", status="archived",
                              category=rel.split("/")[0], privacy="external", title=rel, doc_path=str(p.relative_to(self.root)))
        out = self.run_case("tag_norm", id="cccccc0001")
        self.assertEqual(out["menu"], ["ReAct2 篇", "React1 篇"])                       # 用得多的 ReAct 排在前面
        self.assertEqual(out["chips"], ["#React"])
        self.assertTrue(any(s.startswith("ReAct") for s in out["suggest"]), out["suggest"])
        self.assertFalse(any(s.startswith("React用过") for s in out["suggest"]), out["suggest"])


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class VaultIdleE2E(HomeCase):
    """T58（08 F2）：网页里解锁的保险箱 5 分钟不用才锁，用一次续 5 分钟。"""

    extra_toml = ServerCase.extra_toml + "[vault]\nweb_unlock = true\n"

    def test_relocks_after_idle_not_after_unlock(self):
        from kb import vault
        password = "correct horse battery"
        try:
            rec, _, _ = vault.create(password)
        except Exception as e:
            self.skipTest(str(e))
        self.assertEqual(self.call("POST", "/v1/vault/init", rec)[0], 200)
        item = {**vault.seal(rec["pubkey"], vault.new_id(), "hunter2"), "label": "VPN"}
        self.assertEqual(self.call("POST", "/v1/vault/items", item)[0], 200)
        self.upload("a.md", self.doc(), no_llm=True, category="dev")         # 空库的主页没有快捷入口
        out = self.run_case("vault_idle", as_="admin", password=password)
        self.assertEqual(out["first"], {"prompted": True, "text": "hunter2"})
        self.assertEqual(out["second"], {"prompted": False, "text": "hunter2"})
        self.assertEqual((out["after4"], out["after7"], out["afterIdle"]), (True, True, False))
        self.assertTrue(out["third"]["prompted"])
        self.assertEqual(out["slept"], {"prompted": True, "text": "hunter2"})      # T98：睡过头了要重新问
        self.assertFalse(out["woke"])

    def test_markdown_shapes(self):
        texts = {
            "fence": "前面\n\n````markdown\n```python\nprint(1)\n```\n````\n\n后面",
            "tilde": "~~~\na\n```\nb\n~~~",
            "nested": "1. 一\n   - 甲\n   - 乙\n2. 二",
            "mixed": "- 甲\n- 乙\n1. 一\n2. 二",
            "start": "3. 三\n4. 四",
            "anchor": "见 [第一节](#第一节) 和 [别的](./a.md)，还有 [外面](https://example.com/x)",
        }
        html = self.run_case("md_shapes", texts=texts)["html"]
        self.assertEqual(html["fence"], "<p>前面</p><pre><code>```python\nprint(1)\n```</code></pre><p>后面</p>")
        self.assertEqual(html["tilde"], "<pre><code>a\n```\nb</code></pre>")
        self.assertEqual(html["nested"], "<ol><li>一<ul><li>甲</li><li>乙</li></ul></li><li>二</li></ol>")
        self.assertEqual(html["mixed"], "<ul><li>甲</li><li>乙</li></ul><ol><li>一</li><li>二</li></ol>")
        self.assertEqual(html["start"], '<ol start="3"><li>三</li><li>四</li></ol>')
        self.assertIn("见 第一节 和 别的，还有 <a href=\"https://example.com/x\"", html["anchor"])
        odd = self.run_case("md_shapes", texts={"sep": "- 甲\u2028乙\n- 丙"})["html"]["sep"]      # T99：行里夹着行分隔符，以前整篇画不出来
        self.assertTrue(odd.startswith("<ul><li>甲"), odd)

    def test_command_menu_follows_the_selection(self):
        out = self.run_case("menu_a11y")
        self.assertEqual(out["first"]["active"], out["first"]["sel"])
        self.assertTrue(out["first"]["active"].startswith("slash-opt-"))
        self.assertEqual(out["second"]["active"], out["second"]["sel"])
        self.assertNotEqual(out["first"]["active"], out["second"]["active"])
        self.assertEqual((out["first"]["open"], out["first"]["auto"]), (True, "list"))
        self.assertEqual((out["closed"]["active"], out["closed"]["open"]), (None, False))
        self.assertTrue(any("提醒" in q for q in out["quick"]))                  # 能写的令牌照旧有这两个入口


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class T77E2E(HomeCase):
    """T77 网页上的三条：恢复码的对话框不能误关；登录过期不丢正在写的；回收站筛过之后只清筛出来的。"""

    extra_toml = ServerCase.extra_toml + "[vault]\nweb_unlock = true\n"

    def test_recovery_code_dialog_cannot_be_dismissed(self):
        self.upload("a.md", self.doc(), no_llm=True, category="dev")
        out = self.run_case("t77_recovery", as_="admin", password="correct horse battery")
        self.assertRegex(out["code"], r"\S{20,}")
        self.assertTrue(out["disabled"])
        self.assertEqual(out["still"], 1)                    # Esc、点空白处、换页面之后还在
        self.assertTrue(out["enabled"])
        self.assertTrue(out["done"])
        self.assertIsNotNone(self.store.vault_keys())

    def test_expired_session_keeps_what_was_typed(self):
        iid = self.upload("a.md", self.doc(), no_llm=True, category="dev")[1]["results"][0]["id"]
        out = self.run_case("t77_expired", as_="admin", id=iid)
        self.assertTrue(out["unsaved"])
        self.assertEqual(out["code"], 401)
        self.assertEqual(out["title"], "登录过期了")
        self.assertIn("正在写的内容还在", out["hint"])
        self.assertEqual(out["textarea"], "第一行备忘\n第二行，还没存")
        self.assertEqual(out["textareaAfter"], out["textarea"])
        self.assertEqual((out["drawer"], out["drawerAfter"]), ("改过的标题 还没保存",) * 2)
        self.assertIn("登录好了", out["toast"])
        self.assertTrue(out["ok"])

    def test_trash_clear_after_filter(self):
        ids = {}
        for name in ("发票 2026", "发票 2025", "旅行计划", "读书笔记"):
            ids[name] = self.upload(name + ".md", self.doc(name) + name, no_llm=True, category="dev")[1]["results"][0]["id"]
        with mock.patch("kb.manage.reindex", return_value=True):
            for i in ids.values():
                self.assertEqual(self.call("DELETE", f"/v1/items/{i}")[0], 200)
            self.SCRIPT = "admin.js"
            out = self.run_case("t77_trash", as_="admin")
        self.assertEqual((out["clearText"], out["clearFiltered"]), ("清空回收站", "彻底删除筛出来的"))
        self.assertIn("彻底删除筛出来的 2 篇？", out["dialog"])
        self.assertIn("已彻底删除 2 篇", out["toast"])
        self.assertEqual(out["left"], 2)
        self.assertIn("旅行计划", out["leftText"])
        self.assertIn("读书笔记", out["leftText"])
        trash = self.cfg.path("state").parent / "trash"
        self.assertEqual(sorted(p.name for p in trash.iterdir() if p.is_dir()), sorted([ids["旅行计划"], ids["读书笔记"]]))


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class WebFixE2E(HomeCase):
    """T56：抽屉里没有正文的说明、图片的来源页面、后台详情的代码段数、“已入库”的标签提示。"""

    SCRIPT = "admin.js"
    fake_qmd = HomeFlowE2E.fake_qmd

    def test_t56(self):
        a = self.upload("a.md", self.doc(extra="```bash\nexport A=1\n```"), no_llm=True, category="dev")[1]["results"][0]["id"]
        path = self.root / self.store.get(a)["doc_path"]
        pipeline.update_frontmatter(path, {"origin_url": "https://example.com/page", "origin_title": "示例页面"})
        self.upload("b.md", self.doc("pip 用法"), no_llm=True, category="dev", tags=["部署"])
        long = self.upload("c.md", self.doc("长文档"), no_llm=True, category="dev")[1]["results"][0]["id"]
        with (self.root / self.store.get(long)["doc_path"]).open("a", encoding="utf-8") as f:
            f.write("很长的正文。" * 70000)                                          # 超过 40 万字：接口不给正文
        self.store.upsert(id="0f0f0f0f0f", source_key="https://example.com/fail", content_sha="0" * 64, kind="web",
                          status="failed", error="抓取失败")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", self.fake_qmd):
            out = self.run_case("t56", as_="admin", long=long, failed="0f0f0f0f0f", title="venv 用法")
        self.assertEqual(out["resultOrigin"], [{"text": "来自 示例页面", "href": "https://example.com/page", "target": "_blank",
                                                "rel": "noopener noreferrer"}])
        self.assertTrue(any("来自 示例页面" in m and "1 段代码" in m for m in out["resultMeta"]), out["resultMeta"])
        self.assertEqual(out["long"], "这篇文档太长，不能在网页里改正文。")
        self.assertEqual(out["failed"], "这一条还没有文档。")
        self.assertIn("1 段代码", out["sub"])
        self.assertEqual(out["kv"], {"text": "来自 示例页面", "href": "https://example.com/page", "target": "_blank",
                                     "rel": "noopener noreferrer"})
        self.assertEqual(out["tagbox"], 1)
        self.assertTrue(any("部署" in m for m in out["menu"]), out["menu"])


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class WebPlumbingE2E(HomeCase):
    """T82：latest（过期就丢）、poll（换了页面就停）、换页面时调对话框和抽屉自己的关闭函数。"""

    SCRIPT = "admin.js"

    def test_t82(self):
        ids = {}
        for name in ("发票 2026", "发票 2025", "发货单", "读书笔记"):
            ids[name] = self.upload(name + ".md", self.doc(name) + name, no_llm=True, category="dev")[1]["results"][0]["id"]
        keep = self.upload("keep.md", self.doc("留着的"), no_llm=True, category="dev")[1]["results"][0]["id"]
        with mock.patch("kb.manage.reindex", return_value=True):
            for i in ids.values():
                self.assertEqual(self.call("DELETE", f"/v1/items/{i}")[0], 200)
            out = self.run_case("t82", as_="admin", id=keep)
        self.assertEqual(out["latest"], [False, True, False])               # 先取的票作废；换了页面全部作废
        self.assertGreaterEqual(out["poll"]["before"], 3)
        self.assertLessEqual(out["poll"]["rate"], 8)                        # 催两次没有变成三条线（一条线 300 毫秒最多六七次）
        self.assertEqual(out["poll"]["grew"], 0)                            # 换了页面就停
        self.assertEqual(out["dialog"], {"open": 1, "v": None, "left": 0, "overlays": 0})
        self.assertEqual((out["drawerOpen"], out["drawerLeft"]), (1, [0, 0]))
        self.assertEqual(sorted(out["trashRows"]), sorted(t for t in out["trashRows"] if "发票" in t))
        self.assertEqual(len(out["trashRows"]), 2)
        self.assertEqual(out["overview"], {"later": 0, "title": "后台任务", "tiles": 0})    # 离开概览一分钟后没有再读它


@unittest.skipUnless(_ready(), "没有设 KB_E2E=1，或没有 Node 的 Playwright，或没有安装 trafilatura")
class PolishE2E(HomeCase):
    """T83：查找取消前一次、对话框圈住 Tab、上传、键盘排序、没保存的修改不被冲掉、出错有“重试”、待处理的通过和丢弃、退出登录。"""

    SCRIPT = "admin.js"
    fake_qmd = HomeFlowE2E.fake_qmd

    def run_case(self, case: str, **job) -> dict:
        """上传是排队的任务，测试里没有起队列线程：浏览器跑着的时候这里替它做。"""
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "job.json", Path(tmp) / "out.json"
            src.write_text(json.dumps({"base": self.base, "token": self.tokens[job.pop("as_", "writer")], "case": case, **job}, ensure_ascii=False), encoding="utf-8")
            p = subprocess.Popen(["node", str(E2E / self.SCRIPT), str(src), str(dst)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            deadline = time.time() + 240
            try:
                while p.poll() is None and time.time() < deadline:
                    row = self.store.queue_next()
                    if row:
                        self.app._run_task(row)
                    else:
                        time.sleep(0.1)
            finally:
                if p.poll() is None:
                    p.kill()
                log = p.communicate()[0]
            self.assertEqual(p.returncode, 0, log)
            out = json.loads(dst.read_text(encoding="utf-8"))
        self.assertNotIn("error", out, out.get("error"))
        self.assertEqual(out["pageErrors"], [])
        return out

    def test_t83(self):
        a = self.upload("a.md", self.doc(extra="TAGS=k8s"), category="dev")[1]["results"][0]
        b = self.upload("b.md", self.doc("另一篇", extra="这里有一个独有的词：枇杷膏。"), category="dev")[1]["results"][0]
        self.assertEqual((a["status"], b["status"]), ("archived", "archived"), (a, b))
        from tests.test_find_tag import ready
        for d in (a, b):                                                      # 检索文件（测试里不跑同步）：有了它才读得到
            ready(self.cfg, d["path"].split("/", 1)[1], d["id"], d["title"])
        p1 = self.upload("p1.md", self.doc("拿不准的第一篇", "拿不准"))[1]["results"][0]
        p2 = self.upload("p2.md", self.doc("拿不准的第二篇", "拿不准，另一种写法"))[1]["results"][0]
        self.assertEqual((p1["status"], p2["status"]), ("review", "review"))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", self.fake_qmd), \
                mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t83", as_="admin", second="枇杷膏", uploadText=self.doc("上传的一篇", "从浏览器里选的文件。"))
        self.assertEqual(out["findTitles"], ["另一篇"])                       # 被拖住的第一次（两篇都中）没有画出来
        self.assertEqual(out["finds"], 2)
        self.assertTrue(out["readBlocks"])
        self.assertEqual((out["secretSecond"], out["secret"]), ("乙", ["abc", "def"]))
        self.assertEqual(out["trap"], [True] * 7)
        self.assertEqual(out["focusBack"], "TEXTAREA")
        self.assertIn("已入库", out["uploadText"])
        self.assertEqual(len(out["sort0"]), 1)
        self.assertEqual([x for x in out["sort1"] if x], ["ascending"], out["sort1"])
        self.assertEqual([x for x in out["sort2"] if x], ["descending"], out["sort2"])
        self.assertNotEqual(out["sort1"].index("ascending"), -1)
        self.assertEqual(out["paneKept"], "改了一半的标题")
        self.assertEqual((out["bulkOn"], out["bulkOff"]), (True, True))
        self.assertIn("读取失败。", out["failText"])
        self.assertIn("重试", out["failText"])
        self.assertEqual(out["pending0"], 2)
        self.assertTrue(any("已入库" in t for t in out["approveToast"]), out["approveToast"])
        self.assertTrue(any("已丢弃" in t for t in out["rejectToast"]), out["rejectToast"])
        self.assertEqual(sorted(self.store.get(p["id"])["status"] for p in (p1, p2)), ["archived", "rejected"])
        self.assertEqual(out["unnamed"], [])
        self.assertEqual(out["afterLogout"], 401)

    def test_t84(self):
        with mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t84", as_="admin", doc1=self.doc("第一篇", "两个文件里的第一个。"), doc2=self.doc("第二篇", "两个文件里的第二个，内容不一样。"))
        self.assertIn('<ol start="3">', out["md"])
        self.assertEqual(out["md"].count("<blockquote>"), 1, out["md"])
        self.assertIn("甲<br>乙", out["md"])
        self.assertIn("<ol><li>一</li></ol>", out["md"])                      # 从 1 开始的不写 start
        self.assertEqual(out["toastLeft"], 0)
        self.assertIn("清空输入的内容？", out["askText"])
        self.assertEqual(out["addKept"], 1)
        self.assertEqual((out["keptLen"], out["clearedLen"]), (320, 0))
        self.assertEqual((out["shortAsk"], out["shortLen"]), (0, 0))
        self.assertIn("有一部分没有提交成功", out["partText"])
        self.assertIn("已经成的不会重复", out["partText"])
        self.assertTrue(out["filesKept"])
        self.assertEqual(len(out["keys"]), 4, out["keys"])
        self.assertEqual(out["keys"][:2], out["keys"][2:])                    # 重试沿用同一组键：成了的那个不会存两遍
        self.assertNotEqual(out["keys"][0], out["keys"][1])
        self.assertTrue(out["afterRetryCleared"])
        self.assertEqual(sum(1 for r in self.store.list() if (r["title"] or "") in ("第一篇", "第二篇")), 2)
        self.assertIn("关闭回收站？", out["trashAsk"])
        self.assertNotEqual(out["trashDays"], 0)
        self.assertIn("还有没保存的内容", out["leaveAsk"])              # T98：系统页改了没保存就走，先问
        self.assertEqual(out["segPressed"], 1)

    def test_t90(self):
        from kb import quick
        self.upload("a.md", self.doc(), category="dev")
        quick.save_memo(self.cfg, self.store, "记一条备忘，用来看命令菜单里内置分类怎么显示")
        out = self.run_case("t90", as_="admin")
        self.assertIn("备忘", out["findMenu"])
        self.assertNotIn("_memo", out["findMenu"])
        self.assertNotIn("备忘只在这个分类", out["addMenu"])
        self.assertNotIn("_memo", out["addMenu"])
        self.assertIn("dev", out["addCats"])
        self.assertFalse([v for v in out["addCats"] if v.startswith("_")], out["addCats"])
        self.assertIn("服务器的回应看不懂", out["notJson"])

    def test_t89(self):
        from kb import quick
        a = self.upload("a.md", self.doc(), category="dev")[1]["results"][0]
        quick.save_memo(self.cfg, self.store, "记一条备忘，用来看内置分类怎么显示")
        with mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t89", as_="admin", id=a["id"])
        self.assertIn("备忘", out["catOptions"])
        self.assertFalse([o for o in out["catOptions"] if o.startswith("_")], out["catOptions"])
        self.assertNotIn("_memo", out["tableText"])
        self.assertNotIn("memo:", out["tableText"])
        self.assertEqual(out["hintInOneBox"], ["B", "SPAN"])                    # 快捷键那句包在一个 span 里，不再一个键一行
        self.assertFalse([v for v in out["drawerCats"] if v.startswith("_")], out["drawerCats"])
        self.assertEqual(out["tagInputs"], 1)
        self.assertIn("约 45 秒后自动更新", out["hintOn"])
        self.assertIn("自动同步关着", out["hintOff"])

    def test_t88(self):
        a = self.upload("a.md", self.doc(extra="TAGS=k8s"), category="dev")[1]["results"][0]
        b = self.upload("b.md", self.doc("另一篇"), category="dev")[1]["results"][0]
        self.assertEqual((a["status"], b["status"]), ("archived", "archived"), (a, b))
        from tests.test_find_tag import ready
        for d in (a, b):
            ready(self.cfg, d["path"].split("/", 1)[1], d["id"], d["title"])
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", self.fake_qmd), \
                mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t88", as_="admin")
        self.assertNotIn("null", out["foot"])
        self.assertEqual(out["slash"], ["TEXTAREA", "venv"])                   # 光标过去了，没有多打一个“/”
        self.assertRegex(out["drawerFocus"], r"^INPUT:.+")
        self.assertEqual((out["note"], out["noteShown"]), ("备注：改过的备注", True))
        n = int(out["head"].split()[0])
        self.assertEqual((out["headAfter"], out["headBack"]), (f"{n - 1} 条结果", f"{n} 条结果"))
        self.assertEqual(out["badLink"], 2)
        self.assertNotIn("?", "".join(out["kinds"]))
        self.assertIn("换一篇？", out["pickAsk"])
        self.assertEqual((out["pickKept"], out["stayKept"]), ("改了一半的标题",) * 2)
        self.assertIn("离开这一页？", out["leaveAsk"])
        self.assertTrue(out["stayed"])
        self.assertEqual(out["left"], "#/admin/trash")
        self.assertIn("1 到 5 的整数", out["gateToast"])
        self.assertEqual(out["gatePuts"], 0)

    def test_t87(self):
        with mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t87", as_="admin", doc1=self.doc("甲篇", "两个文件里的第一个。"), doc2=self.doc("乙篇", "两个文件里的第二个，内容不一样。"),
                                doc3=self.doc("丙篇", "等的时候又写了别的。"))
        self.assertEqual(out["cells"], ["a | b", "c"])
        self.assertEqual(out["status"], ["已入库", "其他状态"])
        self.assertEqual(len(out["jobs"]), 4, out["jobs"])
        self.assertEqual(len(set(out["jobs"])), 1, out["jobs"])                # 重试沿用原来的任务号：成了的那份还挂在它下面
        self.assertRegex(out["jobs"][0], r"^[0-9a-f]{12}$")
        self.assertEqual(out["typed"], "等的时候又写的一句")
        self.assertTrue(out["fileGone"])
        self.assertIn("0 到 365 的整数", out["daysToast"])
        self.assertEqual(out["daysAsk"], 0)
        self.assertNotEqual(out["trashDays"], 0)

    def test_t86(self):
        d = self.upload("a.md", self.doc("开发笔记"), category="dev")[1]["results"][0]
        self.assertEqual((d["status"], self.store.get(d["id"])["privacy"]), ("archived", "external"))
        with mock.patch("kb.manage.reindex", return_value=True):
            out = self.run_case("t86", as_="admin", cat="dev")
        self.assertIn("把“dev”设成仅本地？", out["ask"])
        self.assertIn("里面已有的 1 篇会一起标成私密", out["ask"])
        self.assertIn("改不回来", out["ask"])
        self.assertIn("1 篇已标成私密", out["toast"])
        self.assertEqual(out["warnLeft"], 0)
        self.assertEqual(self.store.get(d["id"])["privacy"], "local")
        self.assertTrue(self.app.cfg.local_only("dev"))
        self.assertIn("管理", out["who"])
        self.assertNotIn("管理员", out["who"])


class AdminE2E(HomeCase):
    """T13c：后台每一页、标签页的合并、分类建议、令牌对话框、两种边界状态。截图放在 tests/e2e/_out/。"""

    SCRIPT = "admin.js"

    def retag(self, iid, tags):
        """直接改文档头里的标签：入库时模型给的标签会被归一成库里已有的写法，造不出“疑似重复”。"""
        p = self.root / self.store.get(iid)["doc_path"]
        meta, body = pipeline.read_frontmatter(p)
        meta["tags"] = tags
        meta["captured_at"] = "2025-01-01"                                           # “只用过一次”只列入库有一阵子的
        p.write_text(pipeline.render_doc(meta, body), encoding="utf-8")

    def seed_tags(self):
        from kb import tags as T
        sets = [["terraform", "PostgreSQL"], ["terraform", "PostgreSQL"], ["terrafrom", "pg18"], ["ansible", "grafana"], ["ansible", "grafana"],
                ["ansibel", "grafanna"], ["只用一次的"]]
        ids = []
        for i, tags in enumerate(sets):
            r = self.upload(f"t{i}.md", self.doc(f"标签文档 {i}"), category="dev")[1]["results"][0]
            self.assertEqual(r["status"], "archived", r)
            self.retag(r["id"], tags)
            ids.append(r["id"])
        T.monthly_check(self.cfg, self.store, force=True)
        return ids

    def tags_of(self, iid):
        return pipeline.read_frontmatter(self.root / self.store.get(iid)["doc_path"])[0].get("tags") or []

    def tour(self, **job):
        self.seed_tags()
        self.upload("id.md", self.doc("带密钥的", extra=f"身份证 {VALID_ID}"))
        self.upload("s.md", self.doc("理财笔记", extra="SUGGEST-CAT=finance：理财和报税"))
        out = self.run_case("tour", as_="admin", viewport={"width": 1280, "height": 900}, **job)
        self.assertEqual(out["nav"][0], "概览")
        self.assertTrue(any(t.startswith("标签") for t in out["nav"]), out["nav"])
        self.assertEqual(out["navIcons"], len(out["nav"]))
        self.assertEqual((out["counts"]["tags"], out["counts"]["cats"]), ("3", "1"))
        self.assertGreaterEqual(int(out["counts"]["pending"]), 2)
        self.assertTrue(any("疑似重复" in t for t in out["todos"]), out["todos"])
        self.assertTrue(any("分类" in t for t in out["todos"]), out["todos"])
        for name, p in out["pages"].items():
            self.assertEqual((p["h2s"], p["overflow"]), (0, True), name)             # 页标题只在顶栏出现一次；没有横向滚动
            self.assertTrue(p["title"].strip(), name)
        self.assertIn("没有这一页", out["unknown"])
        return out

    def test_tour_light(self):
        self.tour()

    def test_tour_dark(self):
        self.tour(scheme="dark")

    def test_tags_page(self):
        from kb import tags as T
        ids = self.seed_tags()
        out = self.run_case("tags", as_="admin", viewport={"width": 1280, "height": 900}, manual="pg18", manualTo="PostgreSQL", remove="只用一次的")
        self.assertEqual(len(out["groups"]), 3, out["groups"])
        first = out["groups"][0]
        self.assertTrue(first["keep"] and first["why"].strip(), first)
        self.assertEqual(out["singles"] >= 1, True)
        self.assertRegex(out["armed"], r"确认合并，改 \d+ 篇")
        self.assertEqual(out["dialogsWhileArmed"], 0)                                # 合并是就地确认，不弹对话框
        self.assertEqual((out["afterMerge"], out["afterNotDup"]), (2, 1))
        self.assertEqual(len(out["aliasRows"]) >= 1, True)
        self.assertRegex(out["manualArmed"], r"确认并入，改 1 篇")
        self.assertEqual(self.tags_of(ids[2])[1], "PostgreSQL")                      # 手动并入真的改了文档
        self.assertNotIn("pg18", T.recorded_aliases(self.store))                     # 没勾“记进别名表”
        self.assertEqual(out["canDeleteAlias"], 1)
        self.assertEqual((out["confirmFocus"], out["confirmLabel"]), ("取消", "删除别名"))
        self.assertEqual(T.recorded_aliases(self.store), {})                         # 合并时记下的那条删掉了
        self.assertEqual((out["removeLabel"], out["removeArmed"], out["removeDialogs"]), ("去掉", "确认去掉，改 1 篇", 0))
        self.assertIn("solid", out["removeSolid"].split())
        self.assertIn("没有含“只用一次的”的标签", out["removeEmpty"])
        self.assertEqual(self.tags_of(ids[6]), [])                                   # 文档上真的去掉了
        self.assertEqual(out["jump"], {"hash": "#/admin/items//PostgreSQL", "filter": "PostgreSQL"})
        self.assertEqual(len(json.loads(self.store.meta_get("tags_not_dup") or "[]")), 1)
        code, r, _ = self.call("GET", "/v1/admin/items?q=PostgreSQL", token="admin")   # 筛选词是标签名：用了它的文档列出来
        self.assertEqual((code, sorted(x["id"] for x in r["items"])), (200, sorted(ids[:3])))

    def test_tags_tabs(self):
        """T50：数字块加标签页。期望值从接口取，看网页显示的和接口一致。"""
        import unicodedata
        self.seed_tags()
        word, alias_word, none = "gra", "postgres", "zzzz不存在"
        out = self.run_case("tags_tabs", as_="admin", viewport={"width": 1280, "height": 900}, word=word, aliasWord=alias_word, none=none)
        chk = self.call("GET", "/v1/admin/tags/check?limit=200", token="admin")[1]
        n_alias = len(chk["aliases"])
        avg = f"{chk['uses'] / chk['docs']:.1f}".removesuffix(".0")
        self.assertEqual(chk["duplicates_total"], 3)
        self.assertEqual(out["tiles"], [
            {"tab": "all", "l": "标签", "n": str(chk["total"]), "help": f"平均每篇 {avg} 个", "warn": False},
            {"tab": "dupes", "l": "疑似重复", "n": "3 组", "help": f"涉及 {chk['duplicates_tags']} 个标签", "warn": True},
            {"tab": "single", "l": "只用过一次", "n": f"{chk['singletons_total']} 个", "help": f"占 {round(chk['singletons_total'] / chk['total'] * 100)}%", "warn": False},
            {"tab": "alias", "l": "别名", "n": f"{n_alias} 条", "help": "其中合并时记下的 0 条", "warn": False}])
        self.assertEqual(chk["duplicates_tags"], 6)                                     # terraform/terrafrom、ansible/ansibel、grafana/grafanna
        self.assertEqual(out["tabs"], [["dupes", "疑似重复3", "count warn"], ["single", f"只用一次{chk['singletons_total']}", "count"],
                                       ["all", f"全部标签{chk['total']}", "count"], ["alias", f"别名表{n_alias}", "count"]])

        def st(tab, hash_=None, focus=""):
            return {"shown": ["tags-" + tab], "selected": [tab], "hash": hash_ or "#/admin/tags/" + tab, "focus": focus}
        self.assertEqual(out["first"], st("dupes", "#/admin/tags"))                     # 默认疑似重复；地址没动
        self.assertEqual(out["recheck"], [1, 0])                                         # 重新检查只在工具行
        self.assertEqual(out["byTile"], st("single"))
        self.assertEqual(out["keys"], [st("all", focus="tags-tab-all"), st("alias", focus="tags-tab-alias"),
                                       st("dupes", focus="tags-tab-dupes"), st("alias", focus="tags-tab-alias")])
        self.assertEqual(out["byTab"], st("single", focus="tags-tab-single"))
        self.assertTrue(out["same"])                                                     # 换标签页没有重画整页
        self.assertEqual(out["reload"], st("single"))                                    # 刷新后还在这一页
        # 找标签：每个标签页各按自己的接口找，换标签页时带着
        found = self.call("GET", f"/v1/admin/tags/check?limit=200&q={word}", token="admin")[1]
        self.assertEqual(out["find"]["single"], [t["name"] for t in found["singletons"]])
        self.assertEqual(out["find"]["count"], str(found["singletons_found"]))
        self.assertEqual(out["find"]["single"], ["grafanna"])
        self.assertEqual(sorted(map(sorted, out["find"]["dupes"])), [["grafana", "grafanna"]])
        self.assertEqual(out["find"]["all"], [t["name"] for t in self.call("GET", f"/v1/tags?q={word}&limit=50", token="admin")[1]["tags"]])
        self.assertEqual(out["find"]["all"], ["grafana", "grafanna"])

        def alias_hits(w):
            return sorted(a for a, t in chk["aliases"].items() if w in a or w in unicodedata.normalize("NFKC", t).lower())
        self.assertEqual(sorted(out["find"]["alias"]), alias_hits(word))
        self.assertEqual(out["find"]["tiles"], [x["n"] for x in out["tiles"]])          # 数字块不跟着变
        self.assertEqual(sorted(out["aliasFound"]), alias_hits(alias_word))             # 内置的也列出来
        self.assertGreaterEqual(len(out["aliasFound"]), 3)
        self.assertEqual(out["aliasCleared"], [[], 1])                                   # 清空后照旧收起
        self.assertIn(f"没有含“{none}”的疑似重复", out["none"]["dupes"])
        self.assertIn(f"没有含“{none}”的只用过一次的标签", out["none"]["single"])
        self.assertIn(f"没有含“{none}”的标签", out["none"]["all"])
        self.assertIn(f"没有含“{none}”的别名", out["none"]["alias"])
        self.assertTrue(out["narrow"]["overflow"])

    def test_tags_bulk(self):
        """T45：“只用过一次”多选后按建议并入、从文档上去掉。"""
        from kb import tags as T
        sets = [["observability", "grafana"], ["observability", "grafana"], ["grafana-loki"], ["observability-stack"], ["菜谱"], ["租房合同"]]
        ids = []
        for i, tags in enumerate(sets):
            r = self.upload(f"b{i}.md", self.doc(f"批量文档 {i}"), category="dev")[1]["results"][0]
            self.retag(r["id"], tags)
            ids.append(r["id"])
        out = self.run_case("tags_bulk", as_="admin", viewport={"width": 1280, "height": 900}, plain="菜谱")
        self.assertEqual(out["rows"], ["grafana-loki", "observability-stack", "租房合同", "菜谱"])
        self.assertIsNone(out["bulk0"])                                              # 没选时没有批量栏
        self.assertEqual((out["plainOnly"]["text"], out["plainOnly"]["into"], out["plainOnly"]["intoOff"]), ("已选 1 个", "按建议并入", True))
        self.assertIn("sel", out["selClass"].split())
        self.assertEqual(out["afterUnpick"], [None, []])
        self.assertEqual((out["all"]["text"], out["all"]["into"], out["all"]["intoOff"]), ("已选 4 个", "按建议并入（2 个）", False))
        self.assertEqual(out["intoArmed"], "确认并入，改 2 篇")
        self.assertEqual(out["disarmed"], ["按建议并入（2 个）", False])                 # 改了选择就变回去
        self.assertEqual(out["dialogs"], 0)
        self.assertEqual(out["toast"], "并入了 2 个标签，改了 2 篇。")
        self.assertEqual(out["afterInto"][:2], [["租房合同", "菜谱"], ["租房合同", "菜谱"]])   # 没有建议的留着、还选中
        self.assertEqual((out["afterInto"][2]["text"], out["afterInto"][2]["intoOff"]), ("已选 2 个", True))
        self.assertEqual((self.tags_of(ids[2]), self.tags_of(ids[3])), (["grafana"], ["observability"]))
        self.assertEqual(T.recorded_aliases(self.store), {"grafana-loki": "grafana", "observability-stack": "observability"})
        self.assertEqual(out["dropArmed"][0], "确认去掉，改 2 篇")
        self.assertIn("solid", out["dropArmed"][1].split())
        self.assertIn("没有只用过一次的标签", out["end"])
        self.assertEqual((self.tags_of(ids[4]), self.tags_of(ids[5])), ([], []))

    def test_tags_dupes(self):
        """T47：疑似重复的按建议全部合并、重新检查、“可能不是重复”收起、留下哪个、确认时的“取消”。"""
        from kb import tags as T
        sets = [["zeta-flow"], ["zeta-flow"], ["Zeta Flow"], ["quick-base"], ["quick-base"], ["QuickBase"],
                ["terraform"], ["terraform"], ["terrafrom"], ["ansible", "ansibel"], ["ansible", "ansibel"], ["ansible"]]
        ids = []
        for i, tags in enumerate(sets):
            r = self.upload(f"d{i}.md", self.doc(f"重复文档 {i}"), category="dev")[1]["results"][0]
            self.retag(r["id"], tags)
            ids.append(r["id"])
        out = self.run_case("tags_dupes", as_="admin", viewport={"width": 1280, "height": 900}, other="terrafrom")
        self.assertEqual(out["conf"], ["sure", "sure", "likely", "unlikely"])
        self.assertEqual(out["shown"], ["sure", "sure", "likely"])                       # “可能不是重复”收起
        self.assertEqual(out["mergeAll"], "按建议全部合并（2 组）")                        # 只算“确定”那一档
        self.assertEqual(out["more"], "还有 1 组可能不是重复")
        self.assertEqual(out["expanded"], [["sure", "sure", "likely", "unlikely"], "收起可能不是重复的"])
        self.assertEqual(out["collapsed"], ["sure", "sure", "likely"])
        self.assertEqual((out["arrow0"], out["arrow1"]), ("留下 terraform，其余并进去", "留下 terrafrom，其余并进去"))
        self.assertEqual(out["armed"], ["确认合并，改 2 篇", "取消"])
        self.assertEqual(out["cancelled"], ["合并", "不是重复"])
        self.assertEqual(out["dialog"], {"title": "按建议合并 2 组？", "plan": ["QuickBase → quick-base", "Zeta Flow → zeta-flow"],
                                         "text": "会改 2 篇文档，并记下别名，以后入库自动换成留下的写法。", "buttons": ["取消", "全部合并"]})
        self.assertEqual(out["afterCancel"], 4)                                         # 取消了不改
        self.assertEqual(out["toast"], "合并了 2 组，改了 2 篇。")
        self.assertEqual(out["after"], [["likely", "unlikely"], 0])
        self.assertEqual((self.tags_of(ids[2]), self.tags_of(ids[5]), self.tags_of(ids[8])), (["zeta-flow"], ["quick-base"], ["terrafrom"]))
        self.assertEqual(out["nav"], ["2", False])                                      # 侧栏的数字跟着变
        self.assertEqual(out["recheck"], "检查完了：2 组疑似重复，1 个只用过一次。")
        code, o, _ = self.call("GET", "/v1/admin/overview", token="admin")              # 概览、kb doctor 用的记录也变了
        self.assertEqual((code, o["tags_check"]["duplicates"], o["tags_check"]["singletons"]), (200, 2, 1))
        self.assertEqual(T.last_check(self.store)["duplicates"], 2)

    def pick_lib(self):
        """120 个用过两次的标签（“全部标签”三页），加 260 个只用过一次的。名字用哈希，互不接近。"""
        import hashlib

        def write(rel, id, tags):
            p = self.cfg.path("library") / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": id, "title": rel, "category": "dev", "source_type": "web", "trust": "external", "privacy": "external",
                    "status": "active", "captured_at": "2025-01-01", "tags": tags}
            p.write_text(pipeline.render_doc(head, f"# {rel}\n\n正文。\n"), encoding="utf-8")
        twice = ["w" + hashlib.sha256(f"t{i}".encode()).hexdigest()[:9] for i in range(120)]
        once = ["y" + hashlib.sha256(f"o{i}".encode()).hexdigest()[:9] for i in range(260)]
        for i in range(0, 120, 10):
            write(f"dev/t-{i:03d}-a.md", f"aaaaaa{i:04d}", twice[i:i + 10])
            write(f"dev/t-{i:03d}-b.md", f"bbbbbb{i:04d}", twice[i:i + 10])
        for i in range(0, 260, 10):
            write(f"dev/o-{i:03d}.md", f"cccccc{i:04d}", once[i:i + 10])
        return twice, once

    def test_tags_partway_failure(self):
        """T74：分批去掉时中途出错，提示说清做到第几批；前面的改了不回退，没做的还在。"""
        from kb import tags as T
        twice, once = self.pick_lib()
        out = self.run_case("tags_partway", as_="admin", failAt=3, total="160", viewport={"width": 1280, "height": 900})
        self.assertEqual(out["picked"], "已选 200 个（其中 100 个不在这一页）")
        self.assertRegex(out["armed"], r"^确认去掉，改 \d+ 篇$")
        self.assertEqual(out["toast"], "做到第 3 / 4 批时出错：磁盘满了。前 2 批已经改了，不回退；列表重新读过了，没做完的可以再做一次。")
        self.assertEqual(out["realCalls"], 3)                                          # 出错之后不再往下做
        idx = T.load_index(self.cfg, self.store, fresh=True)
        self.assertEqual(sum(1 for n in once if idx.key(n) in idx.tags), 160)          # 260 个里去掉了前两批的 100 个
        self.assertEqual(out["total"], "160")

    def test_tags_partway_first_batch(self):
        self.pick_lib()
        out = self.run_case("tags_partway", as_="admin", failAt=1, total="260", viewport={"width": 1280, "height": 900})
        self.assertEqual(out["toast"], "做到第 1 / 4 批时出错：磁盘满了。一批都没有改；列表重新读过了，没做完的可以再做一次。")
        self.assertEqual((out["realCalls"], out["total"], out["button"]), (1, "260", "从文档上去掉"))      # 按钮回到原样，可以再点

    def test_tags_pick(self):
        """T66：“全部标签”多选；多选跨页；只看已选的；切标签页先问；一次最多 200 个；超过 50 个分次调接口。"""
        self.tags_pick(viewport={"width": 1280, "height": 900})

    def test_tags_pick_narrow_dark(self):
        """后台在手机上不开（窗口不到 1000 宽只给一句提示），所以第二遍是最窄的电脑窗口加暗色。"""
        self.tags_pick(scheme="dark", viewport={"width": 1000, "height": 700})

    def tags_pick(self, **job):
        from kb import tags as T
        twice, once = self.pick_lib()
        out = self.run_case("tags_pick", as_="admin", **job)
        self.assertFalse(out["wide"])
        self.assertEqual(out["two"], {"bulk": "已选 2 个", "sel": 2, "mergeOff": False})
        self.assertEqual(out["three"], "已选 3 个（其中 2 个不在这一页）")
        self.assertEqual(out["afterSort"], "已选 3 个")
        self.assertEqual(out["afterFind"], {"bulk": "已选 3 个（其中 2 个不在这一页）", "checked": True})
        picked = out["only"]["rows"]
        self.assertEqual(len(picked), 3)
        self.assertEqual((out["only"]["pager"], out["only"]["button"], out["only"]["bulk"]), ("只列出选中的 3 个", "看全部", "已选 3 个"))
        self.assertEqual(out["ask"], {"title": "切到“别名表”？", "text": "“全部标签”里选中的 3 个标签会取消选择。", "buttons": ["留在这里", "切过去"]})
        self.assertEqual(out["stayed"][0], "true")
        self.assertTrue(out["stayed"][1].startswith("已选 3 个"))
        self.assertEqual((out["mergeDialog"]["title"], out["mergeDialog"]["keeps"]), ("把选中的 3 个标签合并到…", picked))
        self.assertEqual(out["mergeArmed"], "确认合并，改 4 篇")
        self.assertRegex(out["mergeToast"], r"^把 2 个标签合并到了“w[0-9a-f]{9}”，改了 4 篇。$")
        idx = T.load_index(self.cfg, self.store, fresh=True)
        kept = [n for n in picked if idx.key(n) in idx.tags]
        self.assertEqual(len(kept), 1)                                                  # 三个里只剩留下的那个
        self.assertEqual(out["dropBulk"], "已选 2 个（其中 1 个不在这一页）")
        self.assertEqual(out["dropArmed"], "确认去掉，改 4 篇")
        for n in out["dropped"]:
            self.assertNotIn(idx.key(n), T.load_index(self.cfg, self.store, fresh=True).tags)
        self.assertEqual(out["afterDrop"]["total"], str(120 + 260 - 2 - 2))
        self.assertEqual(out["cleared"], 0)
        self.assertEqual(out["s200"], "已选 200 个（其中 100 个不在这一页）")
        self.assertEqual(out["full"], {"toast": "一次最多选 200 个：先处理掉这些，再选别的", "checked": False, "bulk": "已选 200 个（其中 200 个不在这一页）"})
        self.assertEqual(out["sArmed"], "确认去掉，改 26 篇")                          # 四次调用加起来是 89，同一篇只算一次
        self.assertEqual(out["sCalls"], [[50, True]] * 4 + [[50, False]] * 4)
        self.assertEqual(out["sProgress"], ["正在处理 N / 4…", "正在算 N / 4…"])
        self.assertEqual(out["sAfter"], "60")

    def dupes_lib(self):
        """55 组只差大小写的（“确定”），5 组像单复数的（“疑似”）：一共 60 组，两页。名字用哈希，别的互不接近。"""
        import hashlib

        def write(rel, id, tags):
            p = self.cfg.path("library") / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": id, "title": rel, "category": "dev", "source_type": "web", "trust": "external", "privacy": "external",
                    "status": "active", "captured_at": "2025-01-01", "tags": tags}
            p.write_text(pipeline.render_doc(head, f"# {rel}\n\n正文。\n"), encoding="utf-8")
        names = ["q" + hashlib.sha256(str(i).encode()).hexdigest()[:9] for i in range(60)]
        for i, n in enumerate(names[:55]):
            write(f"dev/a-{i:02d}.md", f"aaaaaa{i:04d}", [n])
            write(f"dev/b-{i:02d}.md", f"bbbbbb{i:04d}", [n])
            write(f"dev/c-{i:02d}.md", f"cccccc{i:04d}", [n.upper()])
        for i, n in enumerate(names[55:]):
            write(f"dev/d-{i:02d}.md", f"dddddd{i:04d}", [n])
            write(f"dev/e-{i:02d}.md", f"eeeeee{i:04d}", [n + "s"])
        return names

    def test_tags_dupes_pages(self):
        """T65：疑似重复翻页；“按建议全部合并”管全部页，写做到第几组。"""
        names = self.dupes_lib()
        out = self.run_case("tags_dupes_pages", as_="admin", viewport={"width": 1280, "height": 900}, word=names[57])
        self.assertEqual(out["page1"]["rows"], 50)
        self.assertEqual((out["page1"]["pager"], out["page1"]["count"]), ("共 60 组 上一页 1 / 2 下一页", "60"))
        self.assertEqual(out["page1"]["mergeAll"], "按建议全部合并（55 组）")              # 不只这一页的 50 组
        self.assertEqual(out["page1"]["cut"], 0)                                          # 不再“先列出前 200 组”
        self.assertEqual((out["page2"]["rows"], out["page2"]["pager"]), (10, "共 60 组 上一页 2 / 2 下一页"))
        self.assertNotEqual(out["page1"]["first"], out["page2"]["first"])
        self.assertEqual(out["page2"]["conf"], ["sure", "likely"])
        self.assertEqual(out["found"], {"rows": 1, "pager": 0})
        self.assertEqual(out["backTo"], "共 60 组 上一页 1 / 2 下一页")                    # 找标签之后回到第 1 页
        self.assertEqual(out["dialog"]["title"], "按建议合并 55 组？")
        self.assertEqual((out["dialog"]["items"], out["dialog"]["last"]), (31, "……还有 25 组"))
        self.assertEqual(out["progress"], {"text": "已合并 N / 55 组", "stop": 1, "button": 0})
        self.assertEqual(out["toast"], "合并了 55 组，改了 55 篇。")
        self.assertEqual(out["after"], {"sure": 0, "rows": 5, "tile": "5 组", "real": 55})
        self.assertEqual(self.tags_of_path("dev/c-54.md"), [names[54]])

    def test_tags_merge_all_stops_on_failure(self):
        """T65：中途有一组失败就停，前面做完的不回退。"""
        names = self.dupes_lib()
        out = self.run_case("tags_dupes_pages", as_="admin", viewport={"width": 1280, "height": 900}, word=names[57], failAt=4)
        self.assertRegex(out["toast"], r"^停在“Q[0-9A-F]{9} → q[0-9a-f]{9}”这一组：模拟的失败。前面 3 组已经合并，改了 3 篇。$")
        self.assertEqual(out["after"], {"sure": 50, "rows": 50, "tile": "57 组", "real": 4})    # 还剩 52 组“确定”的，这一页列 50 组

    def test_tags_bulk_many(self):
        """T45 欠的：“只用过一次”超过 50 个时，批量去掉分两次调接口。"""
        for i in range(55):
            p = self.cfg.path("library") / f"dev/single-{i:02d}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": f"aaaaaa{i:04d}", "title": f"第 {i} 篇", "category": "dev", "source_type": "web", "trust": "external",
                    "privacy": "external", "status": "active", "captured_at": "2025-01-01", "tags": [f"single-{i:02d}"]}
            p.write_text(pipeline.render_doc(head, f"# 第 {i} 篇\n\n正文。\n"), encoding="utf-8")
        out = self.run_case("tags_bulk_many", as_="admin", viewport={"width": 1280, "height": 900})
        self.assertEqual((out["rows"], out["picked"], out["armed"]), (55, "已选 55 个", "确认去掉，改 55 篇"))
        self.assertEqual(out["calls"], [50, 5, 50, 5])                                  # 算篇数两次、真改两次
        self.assertEqual(out["toast"], "已从 55 篇文档上去掉 55 个标签")
        self.assertEqual(self.tags_of_path("dev/single-54.md"), [])

    def test_tags_big(self):
        """T49：一千多个标签、两百多个只用过一次。直接写文档，不经过模型。"""
        import hashlib

        from kb import tags as T

        def write(rel, id, tags):
            p = self.cfg.path("library") / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            head = {"id": id, "title": rel, "category": "dev", "source_type": "web", "trust": "external", "privacy": "external",
                    "status": "active", "captured_at": "2025-01-01", "tags": tags}
            p.write_text(pipeline.render_doc(head, f"# {rel}\n\n正文。\n"), encoding="utf-8")
        # 用哈希起名：字面互不接近，不会成组“疑似重复”
        where = {}
        for i in range(60):
            names = ["x" + hashlib.sha256(f"{i}-{j}".encode()).hexdigest()[:9] for j in range(20)]
            write(f"dev/b-{i:02d}.md", f"bbbbbb{i:04d}", names)
            where.update(dict.fromkeys(names, f"dev/b-{i:02d}.md"))
        singles = sorted(where)
        for i in range(2):
            write(f"dev/k-{i}.md", f"cccccc000{i}", ["Kubernetes", "PostgreSQL", "旧名字", "正则表达式"])
        for i in range(3):
            write(f"dev/c-{i}.md", f"dddddd000{i}", ["常用"])
        T.alias(self.cfg, self.store, "re", "正则表达式")                                    # 内置三个（regex、regexp、正则），再记一个
        step = [n for n in singles if "26" in n]                                              # 51 个：筛出来正好两页，第二页一个
        self.assertEqual(len(step), 51)
        out = self.run_case("tags_big", as_="admin", viewport={"width": 1280, "height": 900}, far=singles[-1], rename="旧名字", renameTo="新名字",
                            many="正则表达式", total=1205, step="26")
        self.assertEqual(out["first"]["rows"], 50)
        self.assertEqual(out["first"]["head"], ["常用", "Kubernetes"])                       # 默认按次数，多的在前
        self.assertEqual(out["first"]["pager"], "共 1205 个 上一页 1 / 25 下一页")
        self.assertEqual(out["first"]["sortOn"], "count")
        self.assertEqual(out["first"]["heads"], ["", "标签", "文档数 ↓", "别名", ""])
        self.assertEqual(out["single"], {"count": "1200", "cut": 0, "rows": 100})                 # 分页了（T51），不再“先列出前 200 个”
        self.assertEqual(out["page2"], {"head": singles[45:47], "pager": "共 1205 个 上一页 2 / 25 下一页"})
        self.assertEqual(out["byName"], {"head": ["Kubernetes", "PostgreSQL"], "th": "标签 ↑"})
        self.assertEqual(out["far"], "共 1 个")                                               # 按次数排在第 1205 名
        self.assertEqual(out["aliasK8s"], "k8s、kube")
        self.assertEqual(out["aliasPg"], "pgsql、postgres")                                   # postgresql 认出来就是 PostgreSQL，不列
        self.assertEqual(out["renameDialog"], {"title": "把“旧名字”改名为…", "value": "旧名字", "selected": 3})
        self.assertEqual(out["same"], "名字没有变")
        self.assertEqual(out["renameArmed"], "确认改名，改 2 篇")
        self.assertIn("新名字", out["renameToast"])
        self.assertEqual(out["renamed"], "2 篇")
        self.assertEqual(self.tags_of_path("dev/k-0.md"), ["Kubernetes", "PostgreSQL", "新名字", "正则表达式"])
        self.assertEqual(out["recheck"], "检查完了：0 组疑似重复，1200 个只用过一次。")
        # 排在 200 名以后的只用过一次，用找标签找得到（T50）；数字块、标签页上的数字照旧是全部的
        self.assertEqual(out["singleFar"], {"rows": [singles[-1]], "count": "1", "cut": 0, "tile": "1200 个", "tab": "1200"})
        self.assertEqual(out["singleShare"], "占 99%")                                  # 1200 / 1205：不是全部就不说 100%
        self.assertEqual(out["aliasMany"], "re、regex、regexp 等 4 个")
        # 在第 2 页去掉一个：还停在第 2 页
        self.assertEqual(out["stay"], {"gone": singles[45], "pager": "共 1204 个 上一页 2 / 25 下一页", "still": False})
        # 第 2 页只有一个，去掉之后退到第 1 页
        self.assertEqual(out["stepFirst"], "共 51 个 上一页 1 / 2 下一页")
        self.assertEqual(out["back"], {"last": [step[-1]], "pager": "共 50 个", "rows": 50})
        # “只用一次”分页（T51）
        rem = [n for n in singles if n not in {singles[45], step[-1]}]
        self.assertEqual(out["sp1"], {"rows": 100, "head": rem[0], "pager": f"共 {len(rem)} 个 上一页 1 / 12 下一页"})
        self.assertEqual(out["sp2"], {"rows": 100, "head": rem[100], "picked": "已选 100 个"})      # 全选只选这一页
        self.assertEqual(out["sp3"], {"head": rem[200], "bulk": "已选 100 个（其中 100 个不在这一页）", "allBox": False})   # T66：翻页后选中的还记着
        self.assertEqual(out["sp3after"], {"pager": f"共 {len(rem) - 1} 个 上一页 3 / 12 下一页", "head": rem[201]})   # 去掉一个，停在这一页
        rem.remove(rem[200])
        self.assertEqual(out["lastPage"], {"pager": f"共 {len(rem)} 个 上一页 12 / 12 下一页", "rows": len(rem) - 1100})
        self.assertEqual(out["backPage"], {"pager": "共 1100 个 上一页 11 / 11 下一页", "head": rem[1000], "rows": 100})   # 最后一页去空了，退一页
        gone = set(singles) - set(rem[:1100])                                                       # 这一轮里去掉的：全部标签两个、只用一次 1 个 + 最后一页
        self.assertEqual(len(gone), 2 + 1 + (len(rem) - 1100))
        for rel in sorted(set(where.values())):                                                      # 每篇只少了去掉的那些，别的没动
            self.assertEqual(self.tags_of_path(rel), [n for n in where if where[n] == rel and n not in gone], rel)
        hits = [n for n in rem[:1100] if "x0" in n]
        self.assertEqual(out["findFirst"], f"共 {len(hits)} 个" + (f" 上一页 1 / {-(-len(hits) // 100)} 下一页" if len(hits) > 100 else ""))

    def tags_of_path(self, rel):
        return pipeline.read_frontmatter(self.cfg.path("library") / rel)[0].get("tags") or []

    def test_category_suggestions(self):
        a = self.upload("s1.md", self.doc("理财笔记", extra="SUGGEST-CAT=finance：理财和报税"))[1]["results"][0]
        self.upload("s2.md", self.doc("菜谱一则", extra="SUGGEST-CAT=cooking：做饭"))
        out = self.run_case("cats", as_="admin", viewport={"width": 1280, "height": 900}, adopt="finance", ignore="cooking")
        self.assertEqual(len(out["suggestions"]), 2)
        self.assertEqual(out["lastRow"], ["finance", "理财和报税"])
        self.assertIn("finance", [c["name"] for c in self.call("GET", "/v1/me")[1]["categories"]])
        row = self.store.get(a["id"])
        self.assertEqual((row["status"], row["category"]), ("archived", "finance"))  # 采纳后那一篇跟着归过去
        from kb import tags as T
        self.assertEqual([(x["name"], x["status"]) for x in T.suggestions(self.store)], [("cooking", "ignored")])

    def test_token_shown_once(self):
        out = self.run_case("token_once", as_="admin", viewport={"width": 1280, "height": 900}, name="e2e-phone")
        self.assertEqual((out["stillOpen"], out["afterCopy"]), (1, 1))               # Esc、点遮罩、复制都不关
        self.assertEqual(out["buttons"], ["关闭", "复制"])
        self.assertEqual(out["clip"], out["token"])
        code, r, _ = self.call("GET", "/v1/me", token=None, headers={"Authorization": "Bearer " + out["token"]})
        self.assertEqual(code, 200, r)

    def test_edges(self):
        out = self.run_case("edges", as_="admin", viewport={"width": 800, "height": 900}, tag="narrow")
        self.assertIn("请在电脑上使用", out["text"])
        self.assertEqual((out["side"], out["overflow"]), (0, True))
        out = self.run_case("edges", as_="writer", viewport={"width": 1280, "height": 900}, tag="noperm")
        self.assertIn("管理权限", out["text"])
        self.assertEqual(out["side"], 0)
