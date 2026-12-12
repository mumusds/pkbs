"""T19：库里相关的（04 的 10.6；05 的 7.3、7.8、7.9；08 的 12.2）。"""
import contextlib
import io
import json
import sys
from unittest import mock

from kb import __main__ as cli
from kb import mcp, related, similar
from kb.pipeline import render_doc
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

LONG = "".join(f"第 {i} 段：检索评测要先定好问题集，再看命中的是哪一篇、排在第几。这是第 {i * 7} 条经验，和别的段落都不一样。\n\n" for i in range(60))


class Lib:
    n = 0

    def put(self, doc_id, title, *, body="正文。", key=None, status="archived", simhash=None, category="dev", **meta):
        Lib.n += 1
        rel = f"{category}/d{Lib.n}-{doc_id[:6]}.md"
        path = self.cfg.path("library") / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"id": doc_id, "title": title, "status": "active", "category": category, "privacy": "external",
                "source_type": "web", "captured_at": "2026-10-01", **meta}
        path.write_text(render_doc(meta, f"# {title}\n\n{body}\n"), encoding="utf-8")
        self.store.upsert(id=doc_id, source_key=key or meta.get("source_url") or f"file:{rel}", content_sha="", kind=meta["source_type"],
                          status=status, category=category, privacy=meta["privacy"], title=title, doc_path=str(path.relative_to(self.cfg.root)))
        if simhash:
            self.store.set_fields(doc_id, simhash=simhash)

    def rel(self, doc_id="a000000001", **kw):
        return related.related(self.cfg, self.store, doc_id, **kw)

    def one(self, **kw):
        out = self.rel(**kw)
        self.assertEqual(len(out), 1, out)
        return out[0]


class SignalTest(Lib, KBCase):
    def test_same_page(self):
        self.put("a000000001", "整页", source_url="https://example.org/post", key="https://example.org/post")
        self.put("b000000002", "节选", source_url="https://example.org/post", key="https://example.org/post#sel-1a2b3c")
        r = self.one()
        self.assertEqual((r["id"], r["reasons"][0], r["kind"], r["category"], r["captured_at"]),
                         ("b000000002", "同一页的另一段", "web", "dev", "2026-10-01"))
        self.assertEqual(r["score"], 1.25)                       # 同一页 1.0 + 同站 0.25
        self.assertEqual(self.one(doc_id="b000000002")["id"], "a000000001")

    def test_mentions_by_url_and_by_repo(self):
        self.put("a000000001", "笔记", source_type="md",
                 body="参考 https://sspai.com/post/90412?utm_source=x 。\n工具用的是 [ragas](https://GitHub.com/ExplodingGradients/ragas/blob/main/README.md)，另见 github.com/astral-sh/uvx。")
        self.put("b000000002", "文章", source_url="https://sspai.com/post/90412", key="https://sspai.com/post/90412")
        self.put("c000000003", "explodinggradients/ragas", source_type="repo", repo="explodinggradients/ragas",
                 source_url="https://github.com/explodinggradients/ragas", key="https://github.com/explodinggradients/ragas")
        self.put("d000000004", "astral-sh/uv", source_type="repo", repo="astral-sh/uv", key="https://github.com/astral-sh/uv")   # uvx 不是 uv
        out = self.rel()
        self.assertEqual(sorted((r["id"], r["score"], tuple(r["reasons"])) for r in out),
                         [("b000000002", 0.7, ("这篇里提到了它",)), ("c000000003", 0.7, ("这篇里提到了它",))])

    def test_similar_text(self):
        a, b = similar.simhash(LONG), similar.simhash(LONG + "补一句。")
        d = similar.distance(a, b)
        self.assertLessEqual(d, 16)
        self.put("a000000001", "原文", body=LONG, simhash=a, source_type="md")
        self.put("b000000002", "改过几句的", body=LONG + "补一句。", simhash=b, source_type="md")
        self.put("c000000003", "不相干", simhash=format(int(a, 16) ^ ((1 << 40) - 1), "016x"), source_type="md")      # 差 40 位
        self.put("d000000004", "没有指纹的老文档", source_type="md")
        r = self.one()
        self.assertEqual((r["id"], r["reasons"], r["score"]), ("b000000002", ["内容相近"], round(0.9 - 0.03 * d, 2)))

    def test_rare_tag_beats_common_tag(self):
        self.put("a000000001", "目标", tags=["RAG", "评测", "Python", "甲", "乙", "丙"], source_type="md")
        self.put("b000000002", "少见的", tags=["rag"], source_type="md")                       # 写法不同也算同一个标签
        self.put("c000000003", "常见的", tags=["Python"], source_type="md")
        for i in range(6):
            self.put(f"e00000000{i}", f"凑数 {i}", tags=["Python"], source_type="md")
        self.put("f000000001", "一个少见一个常见", tags=["Python", "评测"], source_type="md")
        self.put("ab00000001", "三个都少见", tags=["甲", "乙", "丙"], source_type="md")
        out = {r["id"]: r for r in self.rel(n=10)}
        self.assertEqual(sorted(out), ["ab00000001", "b000000002", "f000000001"])
        self.assertEqual((out["b000000002"]["reasons"], out["b000000002"]["score"]), (["同标签：rag"], 0.3))     # 只有 2 篇：0.6 / log2(4)
        self.assertNotIn("c000000003", out)                      # Python 有 9 篇：0.6 / log2(11) 不到 0.3
        self.assertEqual(out["f000000001"]["reasons"], ["同标签：评测、Python"])        # 少见的在前
        self.assertEqual(out["f000000001"]["score"], round(0.6 * (0.5 + 1 / 3.459432), 2))
        self.assertEqual(out["ab00000001"]["score"], 0.8)        # 3 × 0.3 封顶到 0.8
        self.assertEqual(out["ab00000001"]["reasons"][0].count("、"), 1)                       # 只写最少见的两个

    def test_same_site_and_author(self):
        self.put("a000000001", "目标", source_url="https://www.sspai.com/post/1")
        self.put("b000000002", "同站", source_url="https://sspai.com/post/2")                   # www 也是另一个主机名：不算
        self.put("c000000003", "同站 www", source_url="https://www.sspai.com/post/3")
        self.assertEqual(self.rel(), [])                         # 只有同站：0.25，不到门槛
        self.put("a000000001", "目标", source_url="https://www.sspai.com/post/1", tags=["排版"])
        self.put("c000000003", "同站 www", source_url="https://www.sspai.com/post/3", tags=["排版"])
        r = self.one()
        self.assertEqual((r["id"], r["reasons"], r["score"]), ("c000000003", ["同标签：排版", "同站：sspai.com"], 0.55))

    def test_same_author_on_forges_and_big_sites(self):
        tag = {"tags": ["工具"]}
        self.put("a000000001", "astral-sh/uv", source_type="repo", source_url="https://github.com/astral-sh/uv", **tag)
        self.put("b000000002", "astral-sh/ruff", source_type="repo", source_url="https://github.com/Astral-sh/ruff", **tag)
        self.put("c000000003", "别人的", source_type="repo", source_url="https://github.com/someone/tool", **tag)
        out = {r["id"]: (r["reasons"], r["score"]) for r in self.rel()}
        self.assertEqual(out, {"b000000002": (["同标签：工具", "同一作者：astral-sh"], 0.51)})     # 都在 github.com 上不算同站
        self.put("d000000004", "公众号一", source_url="https://mp.weixin.qq.com/s/aaa", tags=["随笔"])
        self.put("e000000005", "公众号二", source_url="https://mp.weixin.qq.com/s/bbb", tags=["随笔"])
        self.assertEqual(self.one(doc_id="d000000004")["reasons"], ["同标签：随笔"])           # 大站不算同站


class MergeTest(Lib, KBCase):
    def test_signals_add_up_and_reasons_are_ordered(self):
        a = similar.simhash(LONG)
        self.put("a000000001", "目标", body=LONG + "\n见 https://example.org/b", simhash=a, tags=["评测", "甲"], source_url="https://example.org/a")
        self.put("b000000002", "四样都占", simhash=a, tags=["评测"], source_url="https://example.org/b", captured_at="2026-01-01")
        self.put("c000000003", "只同标签", tags=["评测", "甲"], source_type="md", captured_at="2026-11-01")
        self.put("d000000004", "只同标签，更早", tags=["评测", "甲"], source_type="md", captured_at="2026-02-01")
        out = self.rel()
        self.assertEqual([r["id"] for r in out], ["b000000002", "c000000003", "d000000004"])      # 分高的在前，同分按存入日期
        self.assertEqual(out[0]["reasons"], ["内容相近", "这篇里提到了它", "同站：example.org"])        # 最多 3 条，同标签（0.2）挤掉了
        self.assertEqual(out[0]["score"], 2.0)                   # 0.9 + 0.7 + 0.25 + 0.2 封顶
        self.assertEqual(len(self.rel(n=0)), 1)
        self.assertEqual(len(self.rel(n=99)), 3)
        for i in range(12):
            self.put(f"e0000000{i:02d}", f"多 {i}", tags=["少见"], source_type="md")
        self.put("f000000001", "目标二", tags=["少见"], source_type="md")
        self.assertEqual(len(self.rel("f000000001", n=99)), 0)   # 13 篇都有的标签不够分
        self.put("f000000001", "目标二", tags=["少见"], source_type="md", source_url="https://blog.example.net/x")
        for i in range(12):
            self.put(f"e0000000{i:02d}", f"多 {i}", tags=["少见"], source_type="md", source_url=f"https://blog.example.net/{i}")
        self.assertEqual(len(self.rel("f000000001", n=99)), 10)

    def test_who_is_a_candidate(self):
        site = lambda i: {"tags": ["独一份"], "source_url": f"https://blog.example.net/{i}"}      # noqa: E731  同标签加同站，够分
        self.put("a000000001", "目标", **site(1))
        self.put("b000000002", "备忘", **{**site(2), "source_type": "memo"}, category="_memo")
        self.put("c000000003", "网址：独一份", **{**site(3), "source_type": "link"}, category="_links")
        self.put("d000000004", "清单", **{**site(4), "source_type": "collection"}, category="_collections")
        self.put("e000000005", "待确认", status="review", **site(5))
        self.put("f000000006", "已删", status="removed", **site(6))
        self.assertEqual(self.rel(), [])
        self.put("ab00000007", "正常的", **site(7))
        self.assertEqual([r["id"] for r in self.rel()], ["ab00000007"])
        self.assertEqual([r["id"] for r in self.rel("a0000")], ["ab00000007"])                  # ID 可以只写前几位
        for bad, code in (("e000000005", 404), ("ffffffffff", 404), ("zz", 404), ("a", 404)):
            with self.assertRaises(KBError) as e:
                self.rel(bad)
            self.assertEqual(e.exception.code, code, bad)

    def test_private(self):
        self.put("a000000001", "目标", tags=["RAG"], source_type="md")
        self.put("b000000002", "公开的", tags=["RAG"], source_type="md")
        self.put("c000000003", "私密的", tags=["RAG"], source_type="md", privacy="local")
        for i in range(4):
            self.put(f"d00000000{i}", f"私密凑数 {i}", tags=["RAG"], source_type="md", privacy="local")
        pub = self.rel()
        self.assertEqual([(r["id"], r["score"]) for r in pub], [("b000000002", 0.3)])          # 只数看得到的 2 篇：0.6 / log2(4)
        self.assertEqual(self.rel(private=True), [])             # 有权限时这个标签有 7 篇，谁都不够分
        with self.assertRaises(KBError) as e:
            self.rel("c000000003")
        self.assertEqual(e.exception.code, 403)
        self.assertEqual(self.rel("c000000003", private=True), [])

    def test_mirror_has_no_state_db(self):
        self.put("a000000001", "笔记", source_type="md", body="见 https://sspai.com/post/90412", tags=["评测"])
        self.put("b000000002", "文章", source_url="https://sspai.com/post/90412", tags=["评测"])
        out = related.related(self.cfg, None, "a000000001")
        self.assertEqual([(r["id"], r["reasons"]) for r in out], [("b000000002", ["这篇里提到了它", "同标签：评测"])])


class ApiTest(Lib, ServerCase):
    def build(self):
        site = lambda i: {"tags": ["RAG"], "source_url": f"https://blog.example.net/{i}"}        # noqa: E731
        self.put("a000000001", "目标", **site(1))
        self.put("b000000002", "公开的", **site(2))
        self.put("c000000003", "私密的", privacy="local", **site(3))
        self.put("e000000005", "待确认", status="review", **site(5))

    def test_api(self):
        self.build()
        code, out, _ = self.call("GET", "/v1/items/a000000001/related", token="reader")
        self.assertEqual((code, out), (200, {"items": [{"id": "b000000002", "title": "公开的", "kind": "web", "category": "dev",
                                                        "score": 0.55, "reasons": ["同标签：RAG", "同站：blog.example.net"], "captured_at": "2026-10-01", "private": False}]}))
        code, out, _ = self.call("GET", "/v1/items/a000000001/related?n=1")                  # 有私密权限的令牌：不用另带参数
        self.assertEqual((code, len(out["items"])), (200, 1))
        self.assertEqual(sorted((r["id"], r["private"]) for r in self.call("GET", "/v1/items/a000000001/related?n=10")[1]["items"]),
                         [("b000000002", False), ("c000000003", True)])
        self.assertEqual(self.call("GET", "/v1/items/a000000001/related?n=x", token="reader")[0], 400)
        self.assertEqual(self.call("GET", "/v1/items/ffffffffff/related", token="reader")[0], 404)
        self.assertEqual(self.call("GET", "/v1/items/e000000005/related", token="reader")[0], 404)
        self.assertEqual(self.call("GET", "/v1/items/e000000005/related")[0], 404)
        self.assertEqual(self.call("GET", "/v1/items/c000000003/related", token="reader")[0], 403)
        self.assertEqual(self.call("GET", "/v1/items/c000000003/related")[0], 200)
        self.assertEqual(self.call("GET", "/v1/items/a000000001/related", token="")[0], 401)
        self.assertFalse((self.cfg.path("state").parent / "queries.jsonl").exists())           # 不进查询统计

    def test_mcp_over_http(self):
        self.build()
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "kb_related", "arguments": {"ref": "a000000001"}}}
        code, out, _ = self.call("POST", "/mcp", msg, token="reader")
        self.assertEqual((code, out["result"]["isError"], out["result"]["content"][0]["text"]),
                         (200, False, "公开的（dev · web）\n  引用 b000000002 · 原因：同标签：RAG；同站：blog.example.net"))
        msg["params"]["arguments"] = {"ref": "c000000003", "private": True}
        self.assertTrue(self.call("POST", "/mcp", msg, token="reader")[1]["result"]["isError"])
        code, out, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, token="reader")
        self.assertEqual([t["name"] for t in out["result"]["tools"]], ["kb_topics", "kb_find", "kb_read", "kb_related"])


class CliAndMcpTest(Lib, KBCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        return code or 0, out.getvalue()

    def build(self):
        self.put("a000000001", "目标", tags=["RAG"], source_type="md", body="见 https://example.org/b")
        self.put("b000000002", "另一篇", tags=["RAG"], source_url="https://example.org/b", category="ai")

    def test_cli(self):
        self.build()
        code, out = self.run_cli("related", "a000000001")
        self.assertEqual((code, out), (0, "另一篇（ai · web）\n  引用 b000000002 · 原因：这篇里提到了它；同标签：RAG\n"))
        self.assertEqual(json.loads(self.run_cli("related", "a0000", "--json")[1])["items"][0]["score"], 1.0)
        self.put("c000000003", "孤零零", source_type="md")
        self.assertEqual(self.run_cli("related", "c000000003")[1], "库里没有和这篇相关的文档\n")
        self.assertEqual(self.run_cli("related", "ffffffffff")[0], 1)

    def test_online_client_forwards(self):
        remote = type("C", (), {"remote": "http://hub", "mirror": ""})()
        args = type("A", (), {"ref": "a000000001", "n": 3, "json": False, "private": False, "hub": False})()
        with mock.patch("kb.client.call", return_value={"items": []}) as call, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_related(remote, None, args), 0)
        call.assert_called_once_with(remote, "GET", "/v1/items/a000000001/related", query={"n": 3, "private": "0"})

    def test_mcp_stdio_backend(self):
        self.build()
        self.put("d000000004", "私密的", source_url="https://example.org/d", privacy="local")
        self.put("a000000001", "目标", tags=["RAG"], source_type="md", body="见 https://example.org/b 和 https://example.org/d")
        call = lambda backend, **a: mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",       # noqa: E731
                                                "params": {"name": "kb_related", "arguments": a}}, backend)["result"]
        plain = mcp.local_backend(self.cfg, self.store, False)
        res = call(plain, ref="a000000001")
        self.assertEqual((res["isError"], res["content"][0]["text"]), (False, "另一篇（ai · web）\n  引用 b000000002 · 原因：这篇里提到了它；同标签：RAG"))
        self.assertEqual(call(plain, ref="b000000002", n=1)["content"][0]["text"].count("引用"), 1)
        self.assertEqual(call(plain, ref="c000000009")["content"][0]["text"], "失败：没有这篇文档")
        self.assertTrue(call(plain, ref="a000000001", private=True)["isError"])
        self.assertTrue(call(plain, ref="")["isError"])
        both = call(mcp.local_backend(self.cfg, self.store, True), ref="a000000001", private=True)["content"][0]["text"]
        self.assertIn("私密的", both)
        self.assertIn("四个只读工具", mcp.__doc__)


if __name__ == "__main__":
    import unittest
    unittest.main()
