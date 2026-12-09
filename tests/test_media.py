"""T33：网页里的图片和表格在转换时不再丢。规格：docs/10-WORKPACKAGES.md 的 T33，docs/04-PIPELINE.md 第 2 节。

不联网、不调模型：页面是手写的，或是 tests/samples/media/ 里精简过的真实页面结构。
"""
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from kb import convert, media

HAS_LXML = importlib.util.find_spec("lxml") is not None
HAS_TRAF = HAS_LXML and importlib.util.find_spec("trafilatura") is not None
SAMPLES = Path(__file__).parent / "samples" / "media"
URL = "https://example.com/blog/post.html"
PARA = "<p>" + "用 python -m venv 建一个虚拟环境，再用 pip 安装依赖，这样不同项目互不干扰。" * 5 + "</p>"


def page(body: str, title: str = "虚拟环境怎么用") -> str:
    return (f"<html><head><title>{title}</title></head><body><nav><a href='/'>首页</a><a href='/a'>归档</a></nav>"
            f"<article><h1>{title}</h1>{PARA}{body}{PARA}</article><footer>版权所有</footer></body></html>")


def to_md(html: str, url: str = URL) -> str:
    return convert.html_to_markdown(html, url).markdown


def images(md: str) -> list[tuple[str, str]]:
    return re.findall(r"!\[([^\]]*)\]\(([^)\s]+)\)", md)


def tables(md: str) -> list[str]:
    """每张 GFM 表格的文字（表头到最后一行）。"""
    return [t.replace(" \n", "\n") for t in re.findall(r"(?m)^\|.*\| *\n\|(?: *:?-+:? *\|)+ *\n(?:\|.*\| *(?:\n|$))*", md + "\n")]


def no_residue(test: unittest.TestCase, md: str) -> None:
    test.assertNotIn("KBMEDIA", md)
    test.assertNotIn("kbmedia", md)


def lx(fragment: str):
    from lxml import html as LH
    return LH.fragment_fromstring(fragment)


@unittest.skipUnless(HAS_LXML, "没有安装 lxml")
class ImageAddressTest(unittest.TestCase):
    """一张图片取哪个地址、算不算小图标、换成什么样的 Markdown。"""

    def md(self, tag: str, base: str = URL) -> str:
        return media.image_markdown(lx(tag), base)

    def test_relative_and_absolute(self):
        self.assertEqual(self.md('<img src="/img/a.png" alt="架构图">'), "![架构图](https://example.com/img/a.png)")
        self.assertEqual(self.md('<img src="b.svg" alt="">'), "![](https://example.com/blog/b.svg)")
        self.assertEqual(self.md('<img src="//cdn.example.org/c">'), "![](https://cdn.example.org/c)")

    def test_lazy_attributes(self):
        """src 是 data: 占位图或空的，看延迟加载用的属性。"""
        self.assertEqual(self.md('<img src="data:image/gif;base64,R0lGOD" data-src="/real.png">'),
                         "![](https://example.com/real.png)")
        self.assertEqual(self.md('<img data-original="/o.jpg">'), "![](https://example.com/o.jpg)")
        self.assertEqual(self.md('<img src="data:image/png;base64,AAAA">'), "")               # data: 不是地址

    def test_srcset_picks_largest(self):
        self.assertEqual(self.md('<img srcset="/s.png 400w, /l.png 1600w, /m.png 800w">'), "![](https://example.com/l.png)")
        self.assertEqual(self.md('<img srcset="/a.png 1x, /b.png 2x">'), "![](https://example.com/b.png)")
        pic = lx('<picture><source srcset="/w.webp 1200w, /n.webp 600w"><img alt="图"></picture>')
        self.assertEqual(media.image_markdown(next(pic.iter("img")), URL), "![图](https://example.com/w.webp)")
        html = '<html><body><article><p>正文</p><div><picture><source srcset="/a.avif"><source srcset="/a.webp"><img src="/a.jpg" alt="图"></picture></div></article></body></html>'
        out, items = media.freeze(html, URL)
        self.assertEqual([i.markdown for i in items], ["![图](https://example.com/a.jpg)"])
        self.assertIn('<p><img src="https://kbmedia.invalid/0000.png" alt="图"></p>', out)
        self.assertNotIn("picture", out)

    def test_small_icons_not_taken(self):
        for tag in ('<img src="/i.png" width="16" height="16">', '<img src="/i.png" width="64">',
                    '<img src="/i.png" style="width: 50px; border-radius: 50%">', '<img src="/i.png" style="max-height:20px">'):
            self.assertEqual(self.md(tag), "", tag)
        self.assertNotEqual(self.md('<img src="/i.png" width="65">'), "")
        self.assertNotEqual(self.md('<img src="/i.png" style="width: 100%">'), "")

    def test_address_and_alt_cannot_break_markdown(self):
        """地址里的空格、括号和说明里的方括号、换行都不能把 ![说明](地址) 断开。"""
        got = self.md('<img src="/a b(1).png" alt="第一行\n  第二行 [注]">')
        self.assertEqual(got, "![第一行 第二行 (注)](https://example.com/a%20b%281%29.png)")

    def test_only_http(self):
        self.assertEqual(self.md('<img src="javascript:alert(1)">'), "")
        self.assertEqual(self.md('<img src="ftp://example.com/a.png">'), "")
        self.assertEqual(self.md('<img src="/a.png">', base=""), "")                         # 没有网址可补全


@unittest.skipUnless(HAS_LXML, "没有安装 lxml")
class TableMarkdownTest(unittest.TestCase):
    def md(self, html: str) -> str:
        return media.table_markdown(lx(html), URL)

    def test_header_and_body(self):
        got = self.md("<table><thead><tr><th>命令</th><th>作用</th></tr></thead>"
                      "<tbody><tr><td>ls</td><td>列文件</td></tr><tr><td>rm</td><td>删文件</td></tr></tbody></table>")
        self.assertEqual(got, "| 命令 | 作用 |\n|---|---|\n| ls | 列文件 |\n| rm | 删文件 |")

    def test_first_row_is_header_without_th(self):
        got = self.md("<table><tr><td>a</td><td>b</td></tr><tr><td>1</td><td>2</td></tr></table>")
        self.assertEqual(got.split("\n")[:2], ["| a | b |", "|---|---|"])

    def test_colspan_rowspan(self):
        """合并的格子：内容写在第一格，其余留空，列数对齐。"""
        got = self.md("<table><tr><th>项</th><th colspan='2'>值</th></tr>"
                      "<tr><td rowspan='2'>甲</td><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>")
        self.assertEqual(got, "| 项 | 值 |  |\n|---|---|---|\n| 甲 | 1 | 2 |\n|  | 3 | 4 |")

    def test_cell_content(self):
        got = self.md('<table><tr><th>a</th><th>b</th></tr><tr><td><code>x | y</code></td>'
                      '<td><p>第一段 <a href="/doc">文档</a></p><p><strong>加粗</strong> 和 2*3*4</p></td></tr></table>')
        row = got.split("\n")[2]
        self.assertEqual(row, "| `x \\| y` | 第一段 [文档](https://example.com/doc)<br>**加粗** 和 2\\*3\\*4 |")

    def test_whitespace_in_source_is_not_a_break(self):
        got = self.md("<table><tr><th>Called from an\n      object</th><th>b<br>c</th></tr><tr><td>1</td><td>2</td></tr></table>")
        self.assertEqual(got.split("\n")[0], "| Called from an object | b<br>c |")

    def test_image_in_cell_and_linked_image(self):
        got = self.md('<table><tr><th>图</th><th>说明</th></tr><tr><td><a href="/big.png"><img src="/s.png" alt="小图"></a></td>'
                      '<td><img src="/i.png" width="16">好</td></tr></table>')
        self.assertEqual(got.split("\n")[2], "| ![小图](https://example.com/s.png) | 好 |")


@unittest.skipUnless(HAS_LXML, "没有安装 lxml")
class TableChoiceTest(unittest.TestCase):
    """哪些表格换，哪些不换（不换的交给提取器照旧处理）。"""

    def ok(self, html: str, wrap: str = "{}") -> bool:
        from lxml import html as LH
        doc = LH.document_fromstring("<html><body>" + wrap.format(html) + "</body></html>")
        return media._table_ok(next(doc.iter("table")))

    GOOD = "<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>"

    def test_normal_table(self):
        self.assertTrue(self.ok(self.GOOD))

    def test_nested(self):
        self.assertFalse(self.ok("<table><tr><td>" + self.GOOD + "</td><td>x</td></tr><tr><td>1</td><td>2</td></tr></table>"))

    def test_code_block_inside(self):
        self.assertFalse(self.ok("<table><tr><td>a</td><td><pre>ls -l</pre></td></tr><tr><td>1</td><td>2</td></tr></table>"))
        self.assertFalse(self.ok("<table><tr><td>a</td><td><p>KBCODEBLOCK0000X</p></td></tr><tr><td>1</td><td>2</td></tr></table>"))

    def test_single_row_or_column(self):
        self.assertFalse(self.ok("<table><tr><td>a</td><td>b</td></tr></table>"))
        self.assertFalse(self.ok("<table><tr><td>a</td></tr><tr><td>b</td></tr><tr><td>c</td></tr></table>"))

    def test_mostly_links(self):
        """语言列表、上一页下一页：大半的格子里只有链接。"""
        nav = "<table><tr><td><a href='/p'>上一页</a></td><td><a href='/u'>上一级</a></td><td><a href='/n'>下一页</a></td></tr>" \
              "<tr><td><a href='/1'>第一章</a></td><td><a href='/'>目录</a></td><td><a href='/2'>第二章</a></td></tr></table>"
        self.assertFalse(self.ok(nav))
        # 按格子算：第一列是链接、其余三列是字，链接格只占四分之一（web.dev 的对照表）
        tools = "<table><tr><th></th><th>LCP</th><th>INP</th><th>CLS</th></tr>" + \
            "<tr><td><a href='/crux'>Chrome 用户体验报告（这一格字很多很多很多）</a></td><td>支持</td><td>支持</td><td>支持</td></tr>" * 3 + "</table>"
        self.assertTrue(self.ok(tools))

    def test_in_page_chrome(self):
        for wrap in ("<nav>{}</nav>", "<aside class='page-sidebar'><div>{}</div></aside>", "<footer>{}</footer>",
                     "<dialog>{}</dialog>", "<header>{}</header>"):
            self.assertFalse(self.ok(self.GOOD, wrap), wrap)
        self.assertTrue(self.ok(self.GOOD, "<form id='aspnetForm'><div>{}</div></form>"))     # 整页包在表单里的网站


@unittest.skipUnless(HAS_LXML, "没有安装 lxml")
class FreezeThawTest(unittest.TestCase):
    """不经过提取器：冻结之后的 HTML 长什么样，解冻能不能换回来。"""

    def test_nothing_to_do(self):
        html = "<html><body><p>没有图也没有表</p></body></html>"
        self.assertEqual(media.freeze(html, URL), (html, []))
        self.assertEqual(media.thaw("正文", []), "正文")

    def test_page_already_has_marker_text(self):
        """页面里本来就写着占位符字样（比如讲这个工具的文章）：不冻结，免得对错号。"""
        html = "<html><body><p>KBMEDIA0000X</p><img src='/a.png'></body></html>"
        self.assertEqual(media.freeze(html, URL), (html, []))

    def test_carrier_replaced_by_clean_paragraph(self):
        html = ('<html><body><article><span class="expandable-image"><img src="/arch.png" alt="架构"></span>'
                '<figure class="diagram-medium"><img src="/pod.svg" alt="Pod"><figcaption>Pod 的组成 <a href="/x">详见</a></figcaption></figure>'
                '</article></body></html>')
        out, items = media.freeze(html, URL)
        self.assertEqual([i.markdown for i in items], ["![架构](https://example.com/arch.png)", "![Pod](https://example.com/pod.svg)"])
        self.assertNotIn("expandable-image", out)
        self.assertNotIn("diagram-medium", out)
        self.assertIn('<p><img src="https://kbmedia.invalid/0000.png" alt="架构"></p>', out)
        self.assertRegex(out, r'<p><img src="https://kbmedia.invalid/0001.png" alt="Pod"></p><p>Pod 的组成 <a href="/x">详见</a></p>')

    def test_filename_caption_dropped(self):
        html = '<html><body><figure><img src="/e.png" alt="emma_1"><figcaption>emma_1</figcaption></figure></body></html>'
        out, items = media.freeze(html, URL)
        self.assertEqual(len(items), 1)
        self.assertEqual(out.count("emma_1"), 1)                                          # 只剩图片说明里那一个

    def test_image_inside_text_stays_in_place(self):
        html = '<html><body><p>点 <img src="/btn.png" alt="按钮"> 这个按钮</p></body></html>'
        out, items = media.freeze(html, URL)
        self.assertIn('<p>点 <img src="https://kbmedia.invalid/0000.png" alt="按钮"> 这个按钮</p>', out)

    def test_boilerplate_names_untouched(self):
        """图片或只装着它的容器名字像广告、分享、作者、logo：一点不动。整页外层的名字不看。"""
        for wrap in ('<div class="share-box">{}</div>', '<a class="author-avatar">{}</a>', '<div id="site-logo">{}</div>',
                     '<p class="ad">{}</p>', '{}'.replace("{}", '<img class="wechat-qrcode" src="/q.png">')):
            img = '<img src="/x.png">' if "{}" in wrap else ""
            html = f"<html><body><article><p>正文</p>{wrap.format(img)}</article></body></html>"
            self.assertEqual(media.freeze(html, URL)[1], [], wrap)
        html = '<html><body><div class="layout__header doc-feature-banner"><div class="content"><p>正文</p>' \
               '<p><img src="/x.png"></p></div></div></body></html>'
        self.assertEqual(len(media.freeze(html, URL)[1]), 1)
        html = '<html><body><article class="has-sidebar"><p><img src="/x.png"></p></article></body></html>'
        self.assertEqual(len(media.freeze(html, URL)[1]), 1)

    def test_small_icon_removed_text_kept(self):
        html = '<html><body><p><img src="/i.png" width="16">提示：先备份</p></body></html>'
        out, items = media.freeze(html, URL)
        self.assertEqual(items, [])
        self.assertIn("<p>提示：先备份</p>", out)

    def test_noscript_copy_ignored(self):
        html = '<html><body><p><img src="/a.png"></p><noscript><img src="/a.png"></noscript></body></html>'
        self.assertEqual(len(media.freeze(html, URL)[1]), 1)

    def test_thaw_table_breaks_out_of_paragraph_and_quote(self):
        items = [media.Item("table", "| a | b |\n|---|---|\n| 1 | 2 |")]
        self.assertEqual(media.thaw("前文 KBMEDIA0000X 后文", items), "前文\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n后文")
        self.assertEqual(media.thaw("> KBMEDIA0000X", items), "| a | b |\n|---|---|\n| 1 | 2 |")
        self.assertEqual(media.thaw("- KBMEDIA0000X\n- 下一项", items), "| a | b |\n|---|---|\n| 1 | 2 |\n\n- 下一项")

    def test_thaw_never_leaves_markers(self):
        items = [media.Item("image", "![图](https://example.com/a.png)")]
        md = ("![](https://kbmedia.invalid/0000.png) KBMEDIA0000X KBMEDIA0007X\n> KBMEDIA0009X\n"
              "[看大图](https://kbmedia.invalid/0000.png) ![x](https://kbmedia.invalid/0005.png)\n"
              "![第一行\n第二行](https://kbmedia.invalid/0000.png)")
        got = media.thaw(md, items)
        no_residue(self, got)
        self.assertEqual(got.split("\n")[0], "![图](https://example.com/a.png) ![图](https://example.com/a.png)")
        self.assertIn("[看大图](https://example.com/a.png)", got)
        self.assertTrue(got.endswith("![图](https://example.com/a.png)"))


@unittest.skipUnless(HAS_TRAF, "没有安装 trafilatura 或 lxml")
class ConvertTest(unittest.TestCase):
    """走完整的网页转换（提取器是真的，网页是手写的）。"""

    def test_svg_and_extensionless_images_kept(self):
        md = to_md(page('<p><img src="/diagram.svg" alt="流程图"></p>' + PARA +
                        '<p><img src="/img/remote/1460000017329983?w=624" alt="渲染过程"></p>'))
        self.assertEqual(images(md), [("流程图", "https://example.com/diagram.svg"),
                                      ("渲染过程", "https://example.com/img/remote/1460000017329983?w=624")])
        no_residue(self, md)

    def test_images_in_span_and_figure_kept(self):
        md = to_md(page('<span class="expandable-image"><img src="/arch.png" alt="架构"></span>' + PARA +
                        '<figure class="diagram-medium"><img src="/pod.svg" alt="Pod 示意"><figcaption>Pod 和容器</figcaption></figure>'))
        self.assertEqual([u for _, u in images(md)], ["https://example.com/arch.png", "https://example.com/pod.svg"])
        self.assertIn("Pod 和容器", md)
        self.assertLess(md.index("pod.svg"), md.index("Pod 和容器"))

    def test_table_converted(self):
        md = to_md(page('<table><tr><th>方法</th><th>说明</th></tr><tr><td><code>a|b</code></td><td>第一行<br>第二行</td></tr>'
                        '<tr><td colspan="2">合并</td></tr></table>'))
        self.assertEqual(tables(md), ["| 方法 | 说明 |\n|---|---|\n| `a\\|b` | 第一行<br>第二行 |\n| 合并 |  |\n"])
        no_residue(self, md)

    def test_layout_tables_not_converted(self):
        """导航、页脚里的表格不换；单列的表格交给提取器。"""
        nav = "<table><tr><td><a href='/p'>上一页</a></td><td><a href='/n'>下一页</a></td></tr><tr><td><a href='/'>目录</a></td><td><a href='/i'>索引</a></td></tr></table>"
        md = to_md(page(nav + PARA))
        self.assertEqual(tables(md), [])
        no_residue(self, md)

    def test_navigation_images_still_dropped(self):
        """占位符在导航、页脚里，就跟着一起被提取器丢掉。"""
        html = page(PARA).replace("<nav>", '<nav><img src="/banner.png" alt="站点横幅">').replace("<footer>", '<footer><p><img src="/beian.png" alt="备案"></p>')
        md = to_md(html)
        self.assertEqual(images(md), [])
        no_residue(self, md)

    def test_relative_address_when_stored_url_lost_trailing_slash(self):
        """重新处理时用的是存下来的 source_url（去掉了结尾的 /）：页面的 canonical 带 / 时按带 / 的补全。"""
        html = page('<p><img src="agent-overview.png" alt="总览"></p>' + PARA + '<p>见 <a href="notes.html">笔记</a></p>').replace(
            "<head>", '<head><link rel="canonical" href="https://example.com/posts/2023-agent/">')
        md = to_md(html, "https://example.com/posts/2023-agent")
        self.assertEqual(images(md), [("总览", "https://example.com/posts/2023-agent/agent-overview.png")])
        self.assertIn("(https://example.com/posts/2023-agent/notes.html)", md)
        md = to_md(html.replace("2023-agent/\"", "other/\""), "https://example.com/posts/2023-agent")   # 规范地址是别的页面：不用它
        self.assertEqual(images(md), [("总览", "https://example.com/posts/agent-overview.png")])

    def test_code_and_table_together(self):
        md = to_md(page("<pre><code class='language-bash'>ls | wc -l</code></pre>" + PARA +
                        "<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>"))
        self.assertIn("```bash\nls | wc -l\n```", md)
        self.assertEqual(len(tables(md)), 1)

    def test_wechat_untouched(self):
        """公众号文章走自己的转换，不经过这里（T33 不改）。"""
        with mock.patch.object(media, "freeze", side_effect=AssertionError("不该调用")):
            html = ('<html><body><div id="js_content"><p>' + "公众号正文。" * 30 + '</p>'
                    '<p><img data-src="https://mmbiz.qpic.cn/a/640?wx_fmt=png"></p></div></body></html>')
            md = to_md(html, "https://mp.weixin.qq.com/s/abc")
        self.assertIn("公众号正文", md)

    def test_fallback_extractor(self):
        """没有 trafilatura 时，内置的简易提取器也带上图片和表格。"""
        html = page('<p><img src="/d.svg" alt="图"></p><table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>')
        with mock.patch.dict(sys.modules, {"trafilatura": None}):
            conv = convert.html_to_markdown(html, URL)
        self.assertIn("未安装 trafilatura", " ".join(conv.notes))
        self.assertEqual(images(conv.markdown), [("图", "https://example.com/d.svg")])
        self.assertEqual(tables(conv.markdown), ["| a | b |\n|---|---|\n| 1 | 2 |\n"])
        no_residue(self, conv.markdown)


class PromptTest(unittest.TestCase):
    def test_cleaning_keeps_figures(self):
        """T33 用真实模型核对时，Cloudflare 那篇的三张示意图（说明是“BLOG-1310 Embedded Image - NQxBHe”）被清洗当成杂质删了。"""
        from kb import pipeline
        self.assertIn("只有一张图片（![说明](地址)）的段落是正文的配图，说明看不懂也不删", pipeline.ANALYZE_SYSTEM)


@unittest.skipUnless(HAS_TRAF, "没有安装 trafilatura 或 lxml")
class SamplesTest(unittest.TestCase):
    """精简过的真实页面（tests/samples/media/，README 里有来历）：图片地址和表格数与登记的一致。"""

    def test_samples(self):
        index = json.loads((SAMPLES / "index.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(index), 6)
        for name, info in index.items():
            with self.subTest(sample=name):
                self.assertEqual(info["text"], "已换掉（reduce.py）")
                html = (SAMPLES / f"{name}.html").read_text(encoding="utf-8")
                md = to_md(html, info["url"])
                self.assertEqual([u for _, u in images(md)], info["images"])
                self.assertEqual(len(tables(md)), info["tables"])
                self.assertGreater(len(info["images"]) + info["tables"], info["before"]["images"] + info["before"]["tables"])
                no_residue(self, md)

    def test_samples_hold_no_original_text(self):
        """仓库是公开的：样本里看得到的字只剩 x、“文”和常见关键字，图片地址只剩编号，链接只剩 #。"""
        from lxml import html as LH
        for f in SAMPLES.glob("*.html"):
            doc = LH.parse(str(f)).getroot()
            text = doc.text_content() + " ".join(doc.xpath("//@alt | //@title"))
            words = {w for w in re.findall(r"[A-Za-z]{3,}", text) if not re.fullmatch(r"[xX]+", w)}
            self.assertLessEqual(words, {"and", "for", "with", "this", "not", "from", "new", "node", "const", "then", "let",
                                         "true", "case", "function", "class", "echo", "self", "while", "import", "except",
                                         "return", "else", "null", "xxconst"}, f.name)
            self.assertEqual(re.findall(r"[一-鿿]", text.replace("文", "")), [], f.name)
            for u in doc.xpath("//img/@src | //img/@srcset | //source/@srcset"):
                self.assertRegex(u, r"^(https://img\.example|/img)/\d\d", f.name)
            self.assertEqual(set(doc.xpath("//a/@href")) - {"#"}, set(), f.name)


if __name__ == "__main__":
    unittest.main()
