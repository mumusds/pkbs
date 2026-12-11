"""T64：按标签查找的“带其中任何一个”和“不带某个标签”。"""
import contextlib
import io
import json
import unittest
from unittest import mock

from kb import client, mcp, search
from kb.search import KBError
from tests.support import KBCase
from tests.test_find_tag import doc
from tests.test_server import ServerCase
from tests.test_t46 import seed


class ScopeTest(KBCase):
    """甲 RAG 评测；乙 rag 向量库；丙 评测；丁 RAG 评测 Python；戊（私密）RAG 评测。"""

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

    def test_any(self):
        res, seen = self.find(tag_any=["向量库", "Python"])
        self.assertEqual(seen, {})
        self.assertEqual([r["title"] for r in res["results"]], ["乙", "丁"])
        self.assertEqual((res["tag"], res["tag_names"], res["tag_any_names"], res["tag_not_names"], res["tag_docs"]),
                         ("", [], ["向量库", "Python"], [], 2))
        self.assertIn("带标签 向量库 或 Python 的文档，新的在前", search.format_results(res))

    def test_not(self):
        self.assertEqual(self.titles(tag="评测", tag_not="Python"), ["甲", "丙"])
        res, _ = self.find(tag="评测", tag_not=["python"])                       # 大小写照 kb tags 的规则认
        self.assertEqual((res["tag_names"], res["tag_not_names"]), (["评测"], ["Python"]))
        self.assertIn("带标签 评测、不带 Python 的文档", search.format_results(res))

    def test_all_three_together(self):
        res, _ = self.find(tag="RAG", tag_any=["向量库", "评测"], tag_not="Python")
        self.assertEqual([r["title"] for r in res["results"]], ["甲", "乙"])
        self.assertIn("带标签 RAG、并且带 向量库 或 评测、不带 Python 的文档", search.format_results(res))
        self.assertEqual(self.titles(tag="RAG", tag_any=["向量库", "评测"], tag_not="Python", private=True), ["戊（私密）"])

    def test_alias_and_case_in_each(self):
        res, _ = self.find(tag_any=["检索增强", "向量库", "RAG"], tag_not=["PYTHON"])   # 别名和 RAG 是一个
        self.assertEqual((res["tag_any_names"], res["tag_not_names"]), (["RAG", "向量库"], ["Python"]))
        self.assertEqual([r["title"] for r in res["results"]], ["甲", "乙"])

    def test_one_any_is_just_a_tag(self):
        res, _ = self.find(tag="评测", tag_any=["Python"])
        self.assertEqual((res["tag_names"], res["tag_any_names"], [r["title"] for r in res["results"]]), (["评测", "Python"], [], ["丁"]))
        res, _ = self.find(tag="RAG", tag_any=["rag", "评测"])                    # 已经要带的不再算进“任何一个”
        self.assertEqual((res["tag_names"], res["tag_any_names"]), (["RAG", "评测"], []))

    def test_at_most_five_each(self):
        for kw in ({"tag_any": [f"x{i}" for i in range(6)]}, {"tag": "RAG", "tag_not": [f"x{i}" for i in range(6)]}):
            with self.assertRaisesRegex(KBError, "一次最多 5 个标签"):
                self.find(**kw)

    def test_only_not_needs_a_query(self):
        with self.assertRaisesRegex(KBError, "只给了不带的标签，再给一个查询词或一个要带的标签"):
            self.find(tag_not="Python")
        rows = [{"file": f"qmd://tech-kb/{rel}", "title": t, "score": s, "metadata": {"id": i}}
                for rel, t, s, i in (("dev/d.md", "丁", 0.9, "dddddd0001"), ("dev/a.md", "甲", 0.8, "aaaaaa0001"))]
        res, seen = self.find("rg", rows, tag_not="Python")
        self.assertEqual(seen["flt"], {"field": "id", "operator": "in", "value": ["aaaaaa0001", "bbbbbb0001", "cccccc0001"]})
        self.assertEqual(([r["title"] for r in res["results"]], res["tag_docs"]), (["甲"], 3))   # QMD 万一给了丁也筛掉
        res, _ = self.find("找不到的词", [], tag_not="Python")
        self.assertIn("不带标签 Python 的 3 篇里没有找到", search.format_results(res))

    def test_any_some_missing_is_fine_all_missing_is_said(self):
        res, _ = self.find(tag_any=["向量库", "没有这个"])
        self.assertEqual(([r["title"] for r in res["results"]], res["tag_any_missing"], res["tag_missing"]), (["乙"], ["没有这个"], []))
        res, seen = self.find(tag_any=["没有甲", "没有乙"])
        self.assertEqual((res["results"], res["tag_docs"], res["tag_any_missing"], seen), ([], 0, ["没有甲", "没有乙"], {}))
        self.assertEqual(search.format_results(res), "没有文档带标签 没有甲、没有乙。用 kb tags list 查看有哪些标签。")

    def test_unknown_not_is_ignored(self):
        res, _ = self.find(tag="评测", tag_not=["没有这个", "Python"])
        self.assertEqual((res["tag_not_names"], [r["title"] for r in res["results"]]), (["Python"], ["甲", "丙"]))
        res, _ = self.find("rg", [], tag_not=["没有这个"])                         # 全都不认识：范围就是全库
        self.assertEqual((res["tag_not_names"], res["tag_docs"]), ([], 4))

    def test_nothing_fits(self):
        res, _ = self.find(tag="Python", tag_not="评测")
        self.assertEqual((res["results"], res["tag_docs"]), ([], 0))
        self.assertEqual(search.format_results(res), "没有文档带标签 Python、不带 评测。少给一个条件试试。")

    def test_query_filter_is_the_scope(self):
        res, seen = self.find("rg", [], tag="RAG", tag_any=["向量库", "Python"])
        self.assertEqual(seen["flt"], {"field": "id", "operator": "in", "value": ["bbbbbb0001", "dddddd0001"]})

    def test_plain_tag_results_have_no_new_fields(self):
        res, _ = self.find(tag="RAG")
        self.assertNotIn("tag_any_names", res)

    def test_log(self):
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            search.find(self.cfg, "", tag="RAG", tag_any=["向量库", "评测"], tag_not="Python")
        rec = json.loads((self.cfg.path("state").parent / "queries.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((rec["tag"], rec["tag_any"], rec["tag_not"]), ("RAG", ["向量库", "评测"], ["Python"]))

    def cli(self, *argv):
        out = io.StringIO()
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "find", *argv]), \
                contextlib.redirect_stdout(out):
            from kb.__main__ import main
            return main(), out.getvalue()

    def test_cli(self):
        for argv in (["--tag-any", "向量库", "--tag-any", "Python"], ["--tag-any", "向量库,Python"], ["--tag-any", "向量库，Python"]):
            code, out = self.cli(*argv)
            self.assertEqual(code, 0, argv)
            self.assertIn("带标签 向量库 或 Python 的文档", out)
            self.assertIn("1. 乙", out)
            self.assertIn("2. 丁", out)
        code, out = self.cli("--tag", "评测", "--tag-not", "Python")
        self.assertEqual(code, 0)
        self.assertIn("带标签 评测、不带 Python 的文档", out)
        self.assertNotIn("丁", out)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, out = self.cli("--tag-not", "Python")
        self.assertEqual((code != 0, "只给了不带的标签" in err.getvalue() + out), (True, True))

    def test_cli_remote(self):
        seen = {}

        def fake(cfg, query, **kw):
            seen.update(kw)
            return {"mode": "tag", "results": [], "tag": "RAG", "tag_docs": 0}
        with mock.patch("kb.__main__.via_hub", return_value=True), mock.patch("kb.client.find", fake):
            self.cli("--tag", "RAG", "--tag-any", "a,b", "--tag-not", "c")
        self.assertEqual((seen["tag"], seen["tag_any"], seen["tag_not"]), ("RAG", ["a", "b"], ["c"]))

    def test_old_hub_is_refused(self):
        """旧的中心机不认这两个参数，会当成没给：结果是错的，所以不显示。"""
        with mock.patch("kb.client.call", return_value={"mode": "tag", "results": [], "tag": "RAG", "tag_docs": 3}):
            with self.assertRaisesRegex(KBError, "先升级中心机"):
                client.find(self.cfg, "", tag="RAG", tag_not=["Python"])
            self.assertEqual(client.find(self.cfg, "", tag="RAG", tag_not=[])["tag_docs"], 3)


class ScopeApiTest(ServerCase):
    def test_http(self):
        seed(self.cfg)
        doc(self.cfg, "dev/f.md", "ffffff0001", "己（私密）", ["向量库", "私密才有"], private=True, captured_at="2026-12-03")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            st, body, _ = self.call("POST", "/v1/find", {"tag_any": ["向量库", "Python"]}, token="reader")
            self.assertEqual((st, [r["title"] for r in body["results"]], body["tag_any_names"]), (200, ["乙", "丁"], ["向量库", "Python"]))
            st, body, _ = self.call("POST", "/v1/find", {"tag": "评测", "tag_not": "Python"}, token="reader")
            self.assertEqual(([r["title"] for r in body["results"]], body["tag_not_names"]), (["甲", "丙"], ["Python"]))
            st, body, _ = self.call("POST", "/v1/find", {"tag_any": "向量库,Python"}, token="reader")
            self.assertEqual(body["tag_names"], ["向量库,Python"])                     # 字符串就是一个标签，不按逗号拆
            st, body, _ = self.call("POST", "/v1/find", {"tag_any": ["向量库", "Python"], "tag_not": ["私密才有"], "private": "both"})
            self.assertEqual([r["title"] for r in body["results"]], ["乙", "丁"])
            self.assertEqual((body["tag_docs"], body["tag_any_names"], body["tag_not_names"]), (2, ["向量库", "Python"], ["私密才有"]))
            st, body, _ = self.call("POST", "/v1/find", {"tag_any": ["私密才有", "也没有"], "private": "both"})
            self.assertEqual(([r["title"] for r in body["results"]], body["tag_any_missing"]), (["己（私密）"], ["也没有"]))
            for key in ("tag_any", "tag_not"):
                for bad in ([1, 2], {"a": 1}, 3):
                    st, body, _ = self.call("POST", "/v1/find", {"tag": "RAG", key: bad}, token="reader")
                    self.assertEqual((st, key in body["error"]), (400, True), (key, bad))
            st, body, _ = self.call("POST", "/v1/find", {"tag_not": "Python"}, token="reader")
            self.assertEqual((st, "只给了不带的标签" in body["error"]), (400, True))
            st, body, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "kb_find", "arguments": {"tag": "评测", "tag_any": "RAG，向量库", "tag_not": "Python"}}}, token="reader")
        text = body["result"]["content"][0]["text"]
        self.assertIn("带标签 评测、并且带 RAG 或 向量库、不带 Python 的文档", text)
        self.assertIn("1. 甲", text)
        self.assertNotIn("丁", text)

    def test_mcp_args(self):
        seen = []
        backend = mcp.Backend(lambda **kw: seen.append(kw) or {"results": []}, None, None, allow_private=False)
        mcp._call(backend, "kb_find", {"tag_any": "a, b", "tag_not": "c"})
        mcp._call(backend, "kb_find", {"tag": "RAG"})
        self.assertEqual((seen[0]["tag_any"], seen[0]["tag_not"], "tag_any" in seen[1]), (["a", "b"], ["c"], False))
        with self.assertRaisesRegex(KBError, "只给了不带的标签"):
            mcp._call(backend, "kb_find", {"tag_not": "c"})
        props = next(t for t in mcp._tools(False) if t["name"] == "kb_find")["inputSchema"]["properties"]
        self.assertIn("任何一个", props["tag_any"]["description"])
        self.assertIn("不带", props["tag_not"]["description"])


if __name__ == "__main__":
    unittest.main()
