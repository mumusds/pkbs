"""查询统计、评测集、排序微调与重排序策略、MCP 入口、后台批量操作、安装包里的模板。"""
import io
import json
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

from kb import evalset, mcp, qmdd, search, stats
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.support import KBCase
import tests.test_server as ts

ROOT = Path(__file__).resolve().parent.parent


class LogCase(KBCase):
    def setUp(self):
        super().setUp()
        self.a = process_source(self.cfg, self.store, self.write("a.md", self.doc("venv 用法")), Options())
        self.b = process_source(self.cfg, self.store, self.write("b.md", self.doc("Nginx 反向代理").replace("venv", "nginx")), Options())
        self.t = time.time() - 3600

    def log(self, **rec):
        self.t += 30
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.t)), "device": "laptop", **rec}
        f = self.cfg.path("state").parent / "queries.jsonl"
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def rel(self, res):
        return res["path"][len("raw_mds/"):]


class StatsTest(LogCase):
    def test_summary(self):
        self.log(query="venv 建环境", mode="search", hits=[self.a["id"]], ms=40)
        self.log(read=self.rel(self.a), lines=[1, 30])                       # 查完读了：有用
        self.log(query="k8s 探针", mode="query", fallback=True, hits=[], ms=900)
        self.log(query="K8s  探针", mode="query", fallback=True, hits=[], ms=1100)
        self.log(query="nginx 超时", mode="search", hits=[self.b["id"]], ms=60)   # 有结果但没读
        self.log(query="工资", mode="search", private=True, hits=["x"])
        self.log(query="评测用的", mode="search", hits=[], device="eval")           # 评测产生的不算
        self.store._db.execute("UPDATE items SET added_at = ?", (time.time() - 40 * 86400,))
        self.store._db.commit()
        s = stats.compute(self.cfg, self.store, days=30)
        self.assertEqual((s["searches"], s["reads"], s["private_searches"]), (4, 1, 1))
        self.assertEqual((s["zero_hit"], s["useful"], s["fallback"]), (2, 1, 2))
        self.assertEqual(s["zero_queries"][0], {"query": "k8s 探针", "count": 2})   # 大小写、空格不同算同一个
        self.assertEqual([q["query"] for q in s["unread_queries"]], ["nginx 超时"])
        self.assertEqual(s["top_docs"][0]["id"], self.a["id"])
        self.assertEqual(s["cold_count"], 0)                                 # 两篇都被搜到过
        text = stats.format_stats(s)
        self.assertIn("k8s 探针", text)
        self.assertNotIn("工资", text)                                        # 私密查找的词不出现在统计里

    def test_cold_documents_and_empty_log(self):
        self.assertIn("没有查询记录", stats.format_stats(stats.compute(self.cfg, self.store)))
        self.store._db.execute("UPDATE items SET added_at = ?", (time.time() - 40 * 86400,))
        self.store._db.commit()
        self.log(query="venv", mode="search", hits=[self.a["id"]])
        s = stats.compute(self.cfg, self.store)
        self.assertEqual([d["id"] for d in s["cold_docs"]], [self.b["id"]])


class EvalTest(LogCase):
    def fake_find(self, ranks):
        """ranks：问题 → 正确文档排第几（0 表示搜不到）。"""
        def find(cfg, query, **kw):
            self.calls.append((query, kw))
            r = ranks.get(query, 0)
            rows = [{"id": f"other{i}", "ref": f"x/{i}.md"} for i in range(5)]
            if r:
                rows[r - 1] = {"id": self.a["id"], "ref": "dev/a.md"}
            return {"mode": "search", "results": rows if r or kw.get("deep") else []}
        return find

    def test_add_run_and_compare(self):
        self.calls = []
        with self.assertRaises(KBError):
            evalset.run(self.cfg, ["keyword"])                               # 空的评测集：给出怎么加样例
        evalset.add(self.cfg, self.store, "怎么建虚拟环境", [self.a["id"][:6]])
        evalset.add(self.cfg, self.store, "pip 装依赖", [self.a["id"]])
        evalset.add(self.cfg, self.store, "怎么建虚拟环境", [self.b["id"]])        # 同一个问题再加：并进去
        self.assertEqual(len(evalset.load(self.cfg)), 2)
        self.assertEqual(len(evalset.load(self.cfg)[0]["expect"]), 2)
        with self.assertRaises(KBError):
            evalset.add(self.cfg, self.store, "x", ["ffffff"])               # 不存在的文档
        with mock.patch.object(search, "find", self.fake_find({"怎么建虚拟环境": 1, "pip 装依赖": 2})):
            rep = evalset.run(self.cfg, ["keyword", "rerank"])
        m = rep["modes"]["keyword"]
        self.assertEqual((m["top1"], m["top3"], m["mrr"]), (0.5, 1.0, 0.75))
        self.assertEqual(self.calls[0][1]["fallback"], False)                # “关键词”方式不会偷偷改用语义检索
        self.assertEqual(self.calls[-1][1]["rerank"], True)
        self.assertTrue(all(kw["log"] is False and kw["device"] == "eval" for _, kw in self.calls))
        text = evalset.format_report(rep, {"count": 2, "modes": {"keyword": {"mrr": 0.5}}}, verbose=True)
        self.assertIn("+0.250", text)
        self.assertIn("排第 2", text)

    def test_suggest_from_log_skips_known_and_private(self):
        self.log(query="venv 建环境", mode="search", hits=[self.a["id"]])
        self.log(read=self.rel(self.a))
        self.log(query="venv 建环境", mode="search", hits=[self.a["id"]])
        self.log(read=self.rel(self.a))
        self.log(query="nginx 超时", mode="search", hits=[self.b["id"]])           # 没读：不算
        self.log(query="无关", mode="search", hits=["zzz"])
        self.log(read=self.rel(self.b))                                      # 读的不是这次查到的：不算
        rows = evalset.suggest(self.cfg, self.store)
        self.assertEqual([(r["query"], r["expect"], r["times"]) for r in rows], [("venv 建环境", [self.a["id"]], 2)])
        evalset.add(self.cfg, self.store, "venv 建环境", [self.a["id"]])
        self.assertEqual(evalset.suggest(self.cfg, self.store), [])


class RankingTest(KBCase):
    def rows(self):
        return [{"title": "外部文章", "score": 0.60, "metadata": {"trust": "external"}},
                {"title": "自己的笔记", "score": 0.58, "metadata": {"trust": "own"}},
                {"title": "废弃的做法", "score": 0.70, "metadata": {"status": "deprecated"}},
                {"title": "归档的项目", "score": 0.62, "metadata": {"archived": True}},
                {"title": "nginx 超时 排查", "score": 0.55, "metadata": {}}]

    def test_rescore_prefers_own_and_demotes_deprecated(self):
        out = search._rescore(self.cfg, "nginx 超时", self.rows())
        self.assertEqual([r["title"] for r in out], ["自己的笔记", "nginx 超时 排查", "外部文章", "归档的项目", "废弃的做法"])
        self.assertEqual(out[-1]["qmd_score"], 0.70)                         # 原始分数留着
        self.cfg["search"]["rescore"] = False
        self.assertEqual([r["title"] for r in search._rescore(self.cfg, "x", self.rows())][0], "外部文章")

    def test_rerank_auto_follows_measured_speed(self):
        self.assertFalse(qmdd.use_rerank(self.cfg))                          # 没测过：不用
        with mock.patch.object(qmdd, "info", return_value={"port": 1, "pid": 1}):
            qmdd.rerank_file(self.cfg).write_text(json.dumps({"seconds": 0.8, "at": time.time()}))
            self.assertTrue(qmdd.use_rerank(self.cfg))
            qmdd.rerank_file(self.cfg).write_text(json.dumps({"seconds": 17.0, "at": time.time()}))
            self.assertFalse(qmdd.use_rerank(self.cfg))
            self.cfg["qmd"]["rerank"] = True
            self.assertTrue(qmdd.use_rerank(self.cfg))
        self.cfg["qmd"]["rerank"] = "auto"
        qmdd.rerank_file(self.cfg).write_text(json.dumps({"seconds": 0.8, "at": time.time()}))
        self.assertFalse(qmdd.use_rerank(self.cfg))                          # 常驻进程没在跑：命令行方式不重排序


class McpTest(KBCase):
    def backend(self, allow_private=False):
        self.seen = []

        def find(**kw):
            self.seen.append(kw)
            return {"mode": "search", "results": [{"id": "abc1234567", "ref": "dev/a.md", "title": "venv 用法", "score": 0.5,
                                                   "category": "dev", "source_type": "md", "trust": "own", "status": "",
                                                   "card_lines": 20, "line": 30, "snippet": "python -m venv"}]}

        def read(**kw):
            self.seen.append(kw)
            if kw["ref"] == "nope":
                raise KBError("找不到文档 nope", 404)
            return {"ref": "dev/a.md", "private": False, "start": 1, "end": 20, "total": 90, "card_lines": 20, "text": "流程卡内容"}
        return mcp.Backend(find, read, lambda: [{"name": "dev", "count": 3, "description": "编程", "local_only": False}], allow_private)

    def rpc(self, backend, method, params=None, mid=1):
        return mcp.handle({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}, backend)

    def test_handshake_and_tools(self):
        b = self.backend()
        init = self.rpc(b, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("external", init["result"]["instructions"])
        self.assertEqual(self.rpc(b, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"], mcp.PROTOCOLS[0])
        self.assertIsNone(mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, b))
        tools = self.rpc(b, "tools/list")["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["kb_topics", "kb_find", "kb_read", "kb_related"])          # 第四个是 T19 加的
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        self.assertNotIn("private", tools[1]["inputSchema"]["properties"])     # 没开私密权限时连参数都不出现
        self.assertIn("private", self.rpc(self.backend(True), "tools/list")["result"]["tools"][1]["inputSchema"]["properties"])
        self.assertEqual(self.rpc(b, "nope")["error"]["code"], -32601)
        self.assertEqual(self.rpc(b, "ping")["result"], {})

    def test_calls(self):
        b = self.backend()
        call = lambda name, args: self.rpc(b, "tools/call", {"name": name, "arguments": args})["result"]
        out = call("kb_find", {"query": "venv", "category": "dev", "n": 3})
        self.assertFalse(out["isError"])
        self.assertIn("引用 abc1234567", out["content"][0]["text"])
        self.assertIn("kb_read(ref)", out["content"][0]["text"])
        self.assertEqual(self.seen[-1], {"query": "venv", "category": "dev", "type": None, "deep": False, "n": 3, "private": False})
        out = call("kb_read", {"ref": "abc1234567"})
        self.assertIn("继续读：kb_read(ref=\"abc1234567\", start=21)", out["content"][0]["text"])
        self.assertIn("dev（3 篇）：编程", call("kb_topics", {})["content"][0]["text"])
        self.assertTrue(call("kb_read", {"ref": "nope"})["isError"])           # 工具失败按结果返回，不是协议错误
        self.assertTrue(call("kb_find", {"query": "工资", "private": True})["isError"])
        self.assertTrue(call("kb_find", {"query": "  "})["isError"])
        self.assertEqual(self.rpc(b, "tools/call", {"name": "kb_add", "arguments": {}})["error"]["code"], -32602)

    def test_stdio_keeps_stdout_clean(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "kb_topics", "arguments": {}}}]
        p = subprocess.run([sys.executable, "-m", "kb", "--config", str(self.root / "kb.toml"), "mcp"], cwd=ROOT,
                           input="\n".join(json.dumps(m) for m in msgs) + "\nnot json\n", capture_output=True, text=True, timeout=60)
        lines = [json.loads(ln) for ln in p.stdout.strip().split("\n")]      # 每一行都必须是合法的 JSON
        self.assertEqual([m.get("id") for m in lines], [1, 2, None])
        self.assertIn("dev（1 篇）", lines[1]["result"]["content"][0]["text"])
        self.assertEqual(lines[2]["error"]["code"], -32700)


class AdminExtrasTest(ts.ServerCase):
    def test_mcp_over_http_needs_token_and_respects_private(self):
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        self.assertEqual(self.call("POST", "/mcp", init, token=None)[0], 401)
        code, out, _ = self.call("POST", "/mcp", init, token="reader")
        self.assertEqual((code, out["result"]["serverInfo"]["name"]), (200, "kb"))
        req = urllib_request(self.base + "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, self.tokens["reader"])
        self.assertEqual(req, 202)
        tools = lambda tok: self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, token=tok)[1]["result"]["tools"]
        self.assertNotIn("private", tools("reader")[1]["inputSchema"]["properties"])
        self.assertIn("private", tools("admin")[1]["inputSchema"]["properties"])
        code, out, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                  "params": {"name": "kb_topics", "arguments": {}}}, token="reader")
        self.assertIn("deploy", out["result"]["content"][0]["text"])

    def test_bulk_and_stats_and_overview(self):
        ids = [self.upload(f"{n}.md", self.doc(f"文档 {n}") + "拿不准")[1]["results"][0]["id"] for n in "ab"]
        ok = self.upload("c.md", self.doc("文档 c"))[1]["results"][0]["id"]
        self.assertEqual({self.store.get(i)["status"] for i in ids}, {"review"})
        self.assertEqual(self.call("POST", "/v1/admin/items/bulk", {"ids": ids, "action": "approve"}, token="writer")[0], 403)
        code, out, _ = self.call("POST", "/v1/admin/items/bulk", {"ids": ids + [ok], "action": "approve"})
        self.assertEqual((code, sorted(out["done"]), [f["id"] for f in out["failed"]]), (200, sorted(ids), [ok]))
        code, out, _ = self.call("POST", "/v1/admin/items/bulk", {"ids": ids, "action": "move", "category": "deploy"})
        self.assertEqual(len(out["done"]), 2, out)
        self.assertEqual({self.store.get(i)["category"] for i in ids}, {"deploy"})
        code, out, _ = self.call("POST", "/v1/admin/items/bulk", {"ids": ids + [ok], "action": "remove"})
        self.assertEqual(len(out["done"]), 3)
        self.assertEqual(self.call("POST", "/v1/admin/items/bulk", {"ids": [], "action": "remove"})[0], 400)
        self.assertEqual(self.call("POST", "/v1/admin/items/bulk", {"ids": ids, "action": "explode"})[0], 400)
        code, s, _ = self.call("GET", "/v1/admin/stats?days=7")
        self.assertEqual((code, s["searches"], s["eval"]["count"]), (200, 0, 0))
        o = self.call("GET", "/v1/admin/overview")[1]
        self.assertIsNone(o["mirror"])
        self.assertEqual((o["qmd"]["running"], o["qmd"]["rerank_on"]), (False, False))
        self.assertEqual(self.call("POST", "/v1/admin/actions/publish", {})[0], 400)   # 没配置镜像


def urllib_request(url, body, token):
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status


class PackagingTest(KBCase):
    def test_templates_match_project_files(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import sync_templates
        for rel in ("kb.toml", "AGENTS.md", "CLAUDE.md", "tools/enrich_md_for_rag.py", ".claude/skills/kb-contribute/SKILL.md"):
            self.assertTrue((ROOT / "kb" / "templates" / rel).is_file(), f"模板里少了 {rel}")
        self.assertFalse((ROOT / "kb.toml").exists(), "仓库根目录不是知识库：模板只放在 kb/templates/")
        for name in ("sodium.js", "vault.js"):
            self.assertEqual((ROOT / "extension" / name).read_bytes(), (ROOT / "kb" / "web" / name).read_bytes(),
                             f"kb/web/{name} 改过之后要运行 python3 scripts/sync_templates.py")
        for src, name in sync_templates.EXT_STYLES:
            self.assertEqual((ROOT / "extension" / name).read_bytes(), (ROOT / src).read_bytes(),
                             f"{src} 改过之后要运行 python3 scripts/sync_templates.py")
        self.assertEqual((ROOT / "kb" / "web" / "app.css").read_text(encoding="utf-8"), sync_templates.web_css(),
                         "design/ 下的样式表改过之后要运行 python3 scripts/sync_templates.py")

    def test_init_works_from_templates(self):
        import argparse
        from kb import initkb
        target = Path(self.tmp.name) / "fresh"
        with mock.patch("sys.stdout", io.StringIO()):
            rc = initkb.run(argparse.Namespace(dir=str(target), mirror=None, client=None, local_model=None, local_url="",
                                               admin_token=None, no_qmd=True))
        self.assertEqual(rc, 0)
        for rel in ("kb.toml", "AGENTS.md", "CLAUDE.md", ".claude/skills/kb-contribute/SKILL.md", "raw_mds"):
            self.assertTrue((target / rel).exists(), rel)
