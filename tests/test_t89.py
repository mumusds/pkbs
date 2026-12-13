"""T89：第五轮审核之后的修复。"""
from __future__ import annotations

import tempfile
import unittest.mock
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from kb import convert, linklist, manage, pipeline, quick, remind, search
from kb.pipeline import Options, process_source, read_frontmatter
from kb.search import KBError
from tests.support import KBCase

FILLER = "这一段是凑字数用的正文，讲的是怎么部署和排查问题。" * 12


class FrontMatterTest(unittest.TestCase):
    """用户自己的 Markdown：头部认得准，不把正文当头部，也不被正文里的字带偏编码。"""

    def test_crlf_head_is_recognized(self):
        c = convert._markdown_file("---\r\nsource: https://a.example/p\r\ntitle: 标题\r\n---\r\n正文\r\n")
        self.assertEqual((c.source_url, c.title, c.markdown.strip()), ("https://a.example/p", "标题", "正文"))

    def test_rule_at_top_is_not_a_head(self):
        text = "---\n\n第一节 ALPHA\n\n---\n\n第二节\n"
        self.assertEqual(convert._markdown_file(text).markdown, text)
        text = "---\n这是一句话，不是键值\n---\n后面\n"
        self.assertEqual(convert._markdown_file(text).markdown, text)

    def test_empty_and_multiline_values(self):
        c = convert._markdown_file('---\ntitle:\ndate: 2026-01-01\nauthor: "带 \\"引号\\""\n---\n正文')
        self.assertEqual((c.title, c.published, c.author), ("", "2026-01-01", '带 "引号"'))
        for head in ("title: >\n  折叠的", "title:\n  - 列表", "title: [a, b]"):
            self.assertEqual(convert._markdown_file(f"---\n{head}\n---\n正文").title, "", head)
        self.assertEqual(convert._markdown_file("---\nauthor:\ntitle: 真标题\n---\n正文").author, "")

    def test_charset_in_text_is_not_the_encoding(self):
        raw = '# 讲编码\n\n网页里常写 <meta charset="iso-8859-1">。\n'.encode()
        self.assertTrue(convert.decode_bytes(raw, meta=False).startswith("# 讲编码"))
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.md", "a.txt"):
                p = Path(tmp) / name
                p.write_bytes(raw)
                self.assertIn("讲编码", convert.convert_file(p).markdown)
        html = '<html><head><meta charset="gbk"></head><body>中文</body></html>'.encode("gbk")
        self.assertIn("中文", convert.decode_bytes(html))                      # 网页照旧看 meta

    def test_utf16_without_bom(self):
        for enc in ("utf-16-le", "utf-16-be"):
            self.assertEqual(convert.decode_bytes("hello 世界\nsecond line\n".encode(enc), meta=False), "hello 世界\nsecond line\n")
        self.assertEqual(convert.decode_bytes("纯中文，没有 NUL 以外的麻烦".encode("gbk"), meta=False), "纯中文，没有 NUL 以外的麻烦")


class CrlfPrivacyTest(KBCase):
    extra_toml = '[[privacy.rules]]\ndomain = "wiki.corp.example"\n'

    def test_crlf_head_with_private_source_stays_home(self):
        text = f"---\r\nsource: https://wiki.corp.example/page\r\ntitle: 内部页面\r\n---\r\n\r\n# 内部页面\r\n\r\n{FILLER}\r\n"
        p = self.root / "inbox" / "crlf.md"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(text.encode())
        res = process_source(self.cfg, self.store, str(p), Options())
        self.assertEqual(res["status"], "blocked_private")
        self.assertEqual(self.llm.requests, [])                               # 没有发给外部模型


class TitleTest(KBCase):
    def test_heading_inside_code_is_not_the_title(self):
        body = f"先说两句。\n\n```bash\n# install deps\npip install x\n```\n\n{FILLER}\n"
        self.assertEqual(pipeline.first_h1(body), "")
        self.assertEqual(pipeline.first_h1("```\n# no\n```\n\n# 真标题\n"), "真标题")
        self.assertEqual(pipeline.first_h1("# 老苹果的换行\r第一段"), "老苹果的换行")
        res = process_source(self.cfg, self.store, self.write("安装笔记.md", body), Options(no_llm=True, category="dev"))
        self.assertEqual(res["title"], "安装笔记")

    def test_control_chars_and_non_strings(self):
        self.assertEqual(pipeline.clean_title("a\x00b\x07c\x1b[31m\n d"), "abc[31m d")
        self.assertEqual(pipeline.model_text({"title": ["a", "b"], "summary": {"x": 1}})[:2], ("", ""))
        self.assertEqual(pipeline.model_text({"title": " 好\x00标题 ", "summary": "摘\x1b要"})[:2], ("好标题", "摘要"))

    def test_bad_quality_does_not_zero_confidence(self):
        for bad in (None, "x", [1]):
            self.llm.answer = {"title": "质量写坏的一篇", "category": "dev", "confidence": 0.95, "tags": ["示例", True, 3],
                               "summary": "摘要", "quality": bad, "drop_blocks": [], "suspicious_blocks": []}
            res = process_source(self.cfg, self.store, self.write(f"q{type(bad).__name__}.md", self.doc(f"质量 {bad!r}", extra=str(bad) * 9)), Options())
            self.assertEqual(res["status"], "archived", res)
            tags = read_frontmatter(self.root / res["path"])[0]["tags"]
            self.assertNotIn("True", tags)
            self.assertNotIn("3", tags)


class RemindTest(unittest.TestCase):
    NOW = datetime(2026, 12, 13, 8, 0)

    def at(self, text: str) -> tuple[str, str]:
        p = remind.parse(text, self.NOW)
        return datetime.fromtimestamp(p["due"]).strftime("%m-%d %H:%M"), p["text"]

    def test_number_after_the_hour_is_not_always_minutes(self):
        self.assertEqual(self.at("明天9点 3号楼开会"), ("12-14 09:00", "3号楼开会"))
        self.assertEqual(self.at("明天10点20人团建"), ("12-14 10:00", "20人团建"))
        self.assertEqual(self.at("明天9点一个会"), ("12-14 09:00", "一个会"))
        self.assertEqual(self.at("明天9点15开会"), ("12-14 09:15", "开会"))
        self.assertEqual(self.at("明天 9 点 15 分开会"), ("12-14 09:15", "开会"))
        self.assertEqual(self.at("晚上8点05看球"), ("12-13 20:05", "看球"))
        self.assertEqual(self.at("明天三点十五开会")[0], "12-14 15:15")

    def test_feb_29_comes_back(self):
        tz = timezone(timedelta(hours=8))
        d, seen = datetime(2028, 2, 29, 9, 0, tzinfo=tz).timestamp(), []
        for _ in range(4):
            d = remind.next_due(d, "yearly:29", after=d, tz=tz)
            seen.append(datetime.fromtimestamp(d, tz).strftime("%Y-%m-%d"))
        self.assertEqual(seen, ["2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"])


class RemindZoneTest(KBCase):
    def test_next_time_follows_the_callers_zone(self):
        tz = timezone(timedelta(hours=8))
        first = datetime(2027, 1, 1, 7, 0, tzinfo=tz).timestamp()          # 北京时间 1 号 7 点 = UTC 12 月 31 日 23 点
        rid = self.store.reminder_add("交房租", first, "monthly:1")
        with unittest.mock.patch("kb.remind.time.time", return_value=first + 60):
            res = remind.act(self.store, rid, "done", tz=tz)
        self.assertEqual(datetime.fromtimestamp(res["due_at"], tz).strftime("%m-%d %H:%M"), "02-01 07:00")
        self.assertIn("2027-02-01 周一 07:00", res["message"])

    def test_yearly_feb_29_is_remembered(self):
        tz = timezone(timedelta(hours=8))
        r = remind.create(self.store, "每年2月29日 9点 体检", tz=tz)
        self.assertEqual(r["recur"], "yearly:29")
        self.assertEqual(r["recur_label"], "每年")


class LinkTest(KBCase):
    def test_parentheses_in_urls(self):
        find = linklist.URL_RE.findall
        self.assertEqual(find("见 https://zh.wikipedia.org/wiki/Python_(编程语言) 很好"), ["https://zh.wikipedia.org/wiki/Python_(编程语言)"])
        self.assertEqual(find("（https://a.example/c）和(https://a.example/d)"), ["https://a.example/c", "https://a.example/d"])
        self.assertEqual(find("HTTPS://A.example/x，然后"), ["HTTPS://A.example/x"])

    def test_every_saved_row_reads_back(self):
        urls = ["https://a.example/A_(b_(c))", "https://a.example/x)", "https://a.example/q?a=(1", "https://a.example/a b", "https://a.example/W_(x)"]
        links = [quick.Link(url=u, title=f"多行\n标题 {i}", note="备注有\n换行") for i, u in enumerate(urls)]
        res = quick.save_links(self.cfg, self.store, links, "工具", fetch_titles=False)
        self.assertEqual(res["added"], len(urls))
        doc = next((self.cfg.path("library") / quick.LINKS_CATEGORY).glob("*.md"))
        rows = quick.parse_rows(read_frontmatter(doc)[1])
        self.assertEqual(len(rows), len(urls))
        self.assertEqual([r["title"] for r in rows], [f"多行 标题 {i}" for i in range(len(urls))])
        self.assertTrue(all(r["note"] == "备注有 换行" and r["date"] for r in rows), rows)
        again = quick.save_links(self.cfg, self.store, [quick.Link(url=u) for u in urls], "工具", fetch_titles=False)
        self.assertEqual((again["added"], again["duplicate"]), (0, len(urls)))


class SmallTest(KBCase):
    def test_id_prefix_must_look_like_an_id(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        for bad in ("", "%", "_", "a%", "zz"):
            with self.assertRaises(KBError) as cm:
                manage.remove_item(self.cfg, self.store, bad)
            self.assertEqual(cm.exception.code, 404)
        self.assertEqual(self.store.get(res["id"])["status"], "archived")

    def test_move_does_not_overwrite_a_strangers_file(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        name = Path(res["path"]).name
        other = self.cfg.path("library") / "deploy" / name
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text("---\nid: \"ffffffffff\"\ntitle: \"别人的\"\n---\n别人的内容\n", encoding="utf-8")
        moved = manage.move_item(self.cfg, self.store, res["id"], "deploy")
        self.assertIn("别人的内容", other.read_text(encoding="utf-8"))
        row = self.store.get(res["id"])
        self.assertNotEqual(Path(row["doc_path"]).name, name)
        self.assertTrue((self.root / row["doc_path"]).is_file(), moved)

    def test_query_and_line_numbers(self):
        with self.assertRaises(KBError) as cm:
            search.find(self.cfg, "字" * 5000)
        self.assertIn("查询太长了", str(cm.exception))
        for spec in ("abc:-5", "abc:1.5", "abc:" + "9" * 5000):
            with self.assertRaises(KBError) as cm:
                search.read(self.cfg, self.store, spec)
            self.assertIn("行号要写成正整数", str(cm.exception), spec[:20])


if __name__ == "__main__":
    unittest.main()
