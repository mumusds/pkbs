"""网址的标签：用户给的标签、从网址前后的文字里认标签。规格：docs/04-PIPELINE.md 7.3；docs/05-API.md 5.2。"""
import contextlib
import io
import sys
from unittest import mock

from kb import __main__ as cli
from kb import quick
from tests.test_linkinfo import URL, LinkApiTest, LinkCase


class SplitTagsTest(LinkCase):
    def test_hash_always_tag(self):
        self.assertEqual(quick.split_tags("讲 RAG 评测的，周末看 #rag #评测"), (["rag", "评测"], "讲 RAG 评测的，周末看"))

    def test_short_words_are_tags(self):
        self.assertEqual(quick.split_tags("rag 评测"), (["rag", "评测"], ""))
        self.assertEqual(quick.split_tags("python，包管理、工具"), (["python", "包管理", "工具"], ""))

    def test_sentence_stays(self):
        for text in ("讲 RAG 评测的，周末看。", "替代 pip：更快", "这是一篇很长的介绍文章值得看", "a b c d e f", "见 (第二版)"):
            self.assertEqual(quick.split_tags(text), ([], text), text)

    def test_strict_mode_only_hash(self):
        self.assertEqual(quick.split_tags("rag 评测 #收藏", loose=False), (["收藏"], "rag 评测"))

    def test_numbers_are_not_tags(self):
        self.assertEqual(quick.split_tags("#1 2024"), ([], "#1 2024"))
        self.assertEqual(quick.split_tags("issue #42 的讨论。"), ([], "issue #42 的讨论。"))

    def test_dedupe_and_cap(self):
        self.assertEqual(quick.split_tags("#RAG rag")[0], ["RAG"])
        self.assertEqual(len(quick.split_tags(" ".join(f"#t{i}x" for i in range(15)))[0]), 10)

    def test_hash_inside_word_untouched(self):
        self.assertEqual(quick.split_tags("C#教程很好。"), ([], "C#教程很好。"))

    def test_links_from_text_smart(self):
        a, b, c = quick.links_from_text("rag 评测 https://a.example/1\nhttps://a.example/2 讲得很清楚，周末看 #待读\n"
                                        "uv 官方文档写得不错。 https://a.example/3 python", smart=True)
        self.assertEqual((a.title, a.note, a.tags), ("", "", ["rag", "评测"]))
        self.assertEqual((b.title, b.note, b.tags), ("", "讲得很清楚，周末看", ["待读"]))
        self.assertEqual((c.title, c.note, c.tags), ("uv 官方文档写得不错。", "", ["python"]))

    def test_files_keep_titles(self):
        (a,) = quick.links_from_text("Python 文档 https://a.example/1 #python")          # 导入文件：短词仍是标题
        self.assertEqual((a.title, a.tags), ("Python 文档", ["python"]))


class LinkTagsTest(LinkCase):
    def test_user_tags_written(self):
        self.save(tags=["向量库", "评测"])
        self.assertIn(f"]({URL})", self.body())
        self.assertRegex(self.body(), r"（\d{4}-\d\d-\d\d）\n  标签：向量库、评测\n")
        self.assertEqual(self.doc()[0]["tags"], ["工具", "向量库", "评测"])
        self.assertEqual(self.new[0]["tags"], ["向量库", "评测"])
        self.assertEqual(self.doc()[0]["trust"], "own")

    def test_no_tags_no_line(self):
        self.save()
        self.assertNotIn("标签：", self.body())

    def test_user_tags_normalized(self):
        self.save(tags=[" Zed ", "zed", "a、b", ""])
        line = [ln for ln in self.body().splitlines() if ln.startswith("  标签：")][0]
        self.assertEqual(line, "  标签：Zed、a b")

    def test_model_tags_after_user_tags(self):
        self.save(tags=["包管理", "常用"], excerpt="正文 TAGS=Python,uv,包管理")
        r = self.enrich()
        self.assertEqual(r["tags"], ["包管理", "常用", "Python", "uv"])
        lines = self.body().splitlines()
        i = [n for n, ln in enumerate(lines) if ln.startswith("- [")][0]
        self.assertEqual(lines[i + 1:i + 3], ["  简介：测试简介：uv：Python 包管理器", "  标签：包管理、常用、Python、uv"])
        self.assertEqual(self.body().count("标签："), 1)
        (req,) = self.link_calls()
        self.assertIn("【用户给的标签】包管理、常用", req["text"])
        self.assertEqual(self.enrich()["reasons"], ["已经有简介了"])

    def test_user_tags_kept_when_model_fails(self):
        self.save(tags=["常用"], excerpt="MOCK-FAIL")
        self.enrich()
        self.assertIn("  标签：常用", self.body())
        self.assertNotIn("简介：", self.body())

    def test_second_link_keeps_doc_tags(self):
        self.save(tags=["常用"])
        self.save(url="https://b.example/x", title="另一个")
        self.assertEqual(self.doc()[0]["tags"], ["工具", "常用"])
        self.assertEqual(self.body().count("- ["), 2)

    def test_dedupe_with_tag_line(self):
        self.save(tags=["常用"])
        self.assertEqual(self.save(tags=["别的"])["duplicate"], 1)
        self.assertNotIn("别的", self.body())


class LinkTagsApiTest(LinkApiTest):
    def test_tags_per_link_and_request(self):
        body = {"bookmark": True, "topic": "工具", "tags": "常用, 工具类",
                "links": [{"url": "https://example.com/a", "title": "A", "tags": ["rag"]},
                          {"url": "https://example.com/b", "title": "B", "tags": "不是列表"}]}
        code, res, _ = self.call("POST", "/v1/add", body, token="writer")
        self.assertEqual((code, res["added"]), (200, 2), res)
        doc = self.links_doc()
        self.assertRegex(doc, r"\(https://example\.com/a\)（[\d-]+）\n  标签：RAG、常用、工具类\n")
        self.assertRegex(doc, r"\(https://example\.com/b\)（[\d-]+）\n  标签：常用、工具类\n")

    def test_urls_take_request_tags(self):
        code, res, _ = self.call("POST", "/v1/add", {"bookmark": True, "urls": ["https://example.com/c"], "tags": ["x1"]}, token="writer")
        self.assertEqual(code, 200, res)
        self.assertIn("  标签：x1", self.links_doc())

    def test_describe_merges(self):
        body = {**self.BODY, "tags": ["我的"]}
        code, res, _ = self.call("POST", "/v1/add", body, token="writer")
        with mock.patch.object(self.app, "schedule_sync"):
            self.run_queue()
        self.wait(res["job"])
        self.assertIn("  简介：测试简介：Example Tool\n  标签：我的、cli、工具类", self.links_doc())


class LinkTagsCliTest(LinkCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), "link", *argv]), \
                mock.patch("kb.quick._page_info", return_value=("标题", "")), mock.patch("shutil.which", return_value=None), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        return code, out.getvalue()

    def test_text_argument(self):
        code, out = self.run_cli("rag 评测 https://a.example/1", "--topic", "工具")
        self.assertEqual(code or 0, 0, out)
        self.assertIn("  标签：RAG、评测", self.body())

    def test_tags_option(self):
        code, out = self.run_cli("https://a.example/2", "--topic", "工具", "--tags", "常用，python")
        self.assertEqual(code or 0, 0, out)
        self.assertIn("  标签：常用、python", self.body())
