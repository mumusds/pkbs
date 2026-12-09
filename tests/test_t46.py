"""T46：按几个标签一起查找。几个标签是“且”：文档要同时带这些标签；最多 5 个。"""
import contextlib
import io
import json
import unittest
from unittest import mock

from kb import mcp, search
from kb.search import KBError
from tests.support import KBCase
from tests.test_find_tag import doc
from tests.test_server import ServerCase


def seed(cfg):
    doc(cfg, "dev/a.md", "aaaaaa0001", "甲", ["RAG", "评测"], captured_at="2026-12-01")
    doc(cfg, "dev/b.md", "bbbbbb0001", "乙", ["rag", "向量库"], captured_at="2026-11-01")
    doc(cfg, "dev/c.md", "cccccc0001", "丙", ["评测"], captured_at="2026-10-01")
    doc(cfg, "dev/d.md", "dddddd0001", "丁", ["RAG", "评测", "Python"], captured_at="2026-09-01")
    doc(cfg, "dev/e.md", "eeeeee0001", "戊（私密）", ["RAG", "评测"], private=True, captured_at="2026-12-02")
    cfg["tags"]["aliases"] = {"检索增强": "RAG"}


class FindTagsTest(KBCase):
    def setUp(self):
        super().setUp()
        seed(self.cfg)

    def find(self, q="", rows=None, **kw):
        seen = {}

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            seen.update(query=query, n=n, flt=flt)
            return json.loads(json.dumps(rows or []))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake):
            return search.find(self.cfg, q, log=False, fallback=False, **kw), seen

    def titles(self, **kw):
        return [r["title"] for r in self.find(**kw)[0]["results"]]

    def test_all_tags_must_be_on_the_doc(self):
        res, seen = self.find(tag=["RAG", "评测"])
        self.assertEqual(seen, {})
        self.assertEqual([r["title"] for r in res["results"]], ["甲", "丁"])          # 乙只有 rag、丙只有评测
        self.assertEqual((res["tag"], res["tag_names"], res["tag_missing"], res["tag_docs"]), ("RAG、评测", ["RAG", "评测"], [], 2))
        self.assertIn("同时带标签 RAG、评测 的文档，新的在前", search.format_results(res))
        self.assertEqual(self.titles(tag=["RAG", "评测", "Python"]), ["丁"])
        self.assertEqual(self.titles(tag=["RAG", "评测"], private=True), ["戊（私密）"])

    def test_each_tag_is_matched_like_kb_tags(self):
        res, _ = self.find(tag=["rag", "检索增强", " 评测 ", ""])                  # 大小写、别名；同一个只算一次；空的不算
        self.assertEqual((res["tag_names"], [r["title"] for r in res["results"]]), (["RAG", "评测"], ["甲", "丁"]))

    def test_one_tag_is_unchanged(self):
        res, _ = self.find(tag="RAG")
        self.assertEqual((res["tag"], res["tag_names"], [r["title"] for r in res["results"]]), ("RAG", ["RAG"], ["甲", "乙", "丁"]))
        self.assertIn("带标签 RAG 的文档", search.format_results(res))
        self.assertNotIn("同时", search.format_results(res))

    def test_at_most_five(self):
        self.assertEqual(len(self.find(tag=["RAG", "评测", "Python", "向量库", "rag", "x1"])[0]["tag_names"]), 5)   # rag 和 RAG 是一个
        with self.assertRaisesRegex(KBError, "一次最多 5 个标签"):
            self.find(tag=["x1", "x2", "x3", "x4", "x5", "x6"])

    def test_a_tag_with_no_docs(self):
        res, seen = self.find(tag=["RAG", "没有这个"])
        self.assertEqual((res["results"], res["tag_docs"], res["tag_missing"], seen), ([], 0, ["没有这个"], {}))
        self.assertEqual(search.format_results(res), "没有文档带标签 没有这个。用 kb tags list 查看有哪些标签。")

    def test_no_doc_has_them_all(self):
        res, _ = self.find(tag=["向量库", "评测"])
        self.assertEqual((res["results"], res["tag_docs"], res["tag_missing"]), ([], 0, []))
        self.assertEqual(search.format_results(res), "没有文档同时带标签 向量库、评测。少给一个标签试试。")

    def test_old_hub_without_tag_missing(self):
        """旧的中心机不给 tag_missing：照旧的说法。"""
        self.assertEqual(search.format_results({"results": [], "tag": "RAG", "tag_docs": 0}), "没有文档带标签 RAG。用 kb tags list 查看有哪些标签。")

    def test_with_a_query(self):
        rows = [{"file": f"qmd://tech-kb/{rel}", "title": t, "score": s, "metadata": {"id": i}}
                for rel, t, s, i in (("dev/b.md", "乙", 0.9, "bbbbbb0001"), ("dev/a.md", "甲", 0.8, "aaaaaa0001"))]
        res, seen = self.find("rg", rows, tag=["RAG", "评测"])
        self.assertEqual(seen["flt"], {"field": "id", "operator": "in", "value": ["aaaaaa0001", "dddddd0001"]})
        self.assertEqual([r["title"] for r in res["results"]], ["甲"])               # QMD 万一给了乙也筛掉
        res, _ = self.find("找不到的词", [], tag=["RAG", "评测"])
        self.assertIn("同时带标签 RAG、评测 的 2 篇里没有找到", search.format_results(res))

    def test_log(self):
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            search.find(self.cfg, "", tag=["RAG", "评测"])
            search.find(self.cfg, "", tag="RAG")
        lines = (self.cfg.path("state").parent / "queries.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["tag"] for x in lines[-2:]], [["RAG", "评测"], "RAG"])

    def test_split_tag_arg(self):
        self.assertEqual(search.split_tag_arg(["rag,评测", "Python，Go ", " "]), ["rag", "评测", "Python", "Go"])
        self.assertEqual((search.split_tag_arg(None), search.split_tag_arg("a, b")), ([], ["a", "b"]))

    def cli(self, *argv):
        out = io.StringIO()
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "find", *argv]), \
                contextlib.redirect_stdout(out):
            from kb.__main__ import main
            return main(), out.getvalue()

    def test_cli(self):
        for argv in (["--tag", "RAG", "--tag", "评测"], ["--tag", "RAG,评测"], ["--tag", "RAG，评测"]):
            code, out = self.cli(*argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("同时带标签 RAG、评测 的文档", out)
            self.assertIn("1. 甲", out)
            self.assertIn("2. 丁", out)
            self.assertNotIn("乙", out)
        code, out = self.cli("--tag", "向量库", "--tag", "评测")
        self.assertEqual((code, out.strip()), (2, "没有文档同时带标签 向量库、评测。少给一个标签试试。"))

    def test_cli_remote_passes_a_list(self):
        seen = {}

        def fake(cfg, query, **kw):
            seen.update(kw)
            return {"mode": "tag", "results": [], "tag": "RAG", "tag_docs": 0}
        with mock.patch("kb.__main__.via_hub", return_value=True), mock.patch("kb.client.find", fake):
            self.cli("--tag", "RAG", "--tag", "评测")
            self.assertEqual(seen["tag"], ["RAG", "评测"])
            self.cli("--tag", "RAG")
            self.assertEqual(seen["tag"], "RAG")                                     # 一个时照旧是字符串：旧的中心机也认


class FindTagsApiTest(ServerCase):
    def test_http(self):
        seed(self.cfg)
        doc(self.cfg, "dev/f.md", "ffffff0001", "己（私密）", ["RAG", "私密才有"], private=True, captured_at="2026-12-03")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            st, body, _ = self.call("POST", "/v1/find", {"tag": ["RAG", "评测"]}, token="reader")
            self.assertEqual((st, [r["title"] for r in body["results"]], body["tag_names"]), (200, ["甲", "丁"], ["RAG", "评测"]))
            st, body, _ = self.call("POST", "/v1/find", {"tag": ["RAG", "评测"], "private": "both"})
            self.assertEqual([r["title"] for r in body["results"]], ["戊（私密）", "甲", "丁"])
            self.assertEqual((body["tag_docs"], body["tag_names"], body["tag_missing"]), (3, ["RAG", "评测"], []))
            st, body, _ = self.call("POST", "/v1/find", {"tag": ["RAG", "私密才有"], "private": "both"})
            self.assertEqual(([r["title"] for r in body["results"]], body["tag_missing"]), (["己（私密）"], []))   # 普通的里没有、私密的里有：不算没有
            st, body, _ = self.call("POST", "/v1/find", {"tag": "RAG,评测"}, token="reader")
            self.assertEqual(body["tag_names"], ["RAG,评测"])                         # 字符串就是一个标签，不按逗号拆
            for bad in ([1, 2], {"a": 1}, 3):
                st, body, _ = self.call("POST", "/v1/find", {"tag": bad}, token="reader")
                self.assertEqual(st, 400, bad)
            st, body, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                     "params": {"name": "kb_find", "arguments": {"tag": "RAG，评测"}}}, token="reader")
        text = body["result"]["content"][0]["text"]
        self.assertIn("同时带标签 RAG、评测 的文档", text)
        self.assertIn("1. 甲", text)

    def test_mcp_splits_on_commas(self):
        seen = []
        backend = mcp.Backend(lambda **kw: seen.append(kw) or {"results": []}, None, None, allow_private=False)
        mcp._call(backend, "kb_find", {"tag": "RAG, 评测"})
        mcp._call(backend, "kb_find", {"tag": "RAG"})
        self.assertEqual([x["tag"] for x in seen], [["RAG", "评测"], "RAG"])
        with self.assertRaises(KBError):
            mcp._call(backend, "kb_find", {"tag": " , "})
        tool = next(t for t in mcp._tools(False) if t["name"] == "kb_find")
        self.assertIn("逗号", tool["inputSchema"]["properties"]["tag"]["description"])


if __name__ == "__main__":
    unittest.main()
