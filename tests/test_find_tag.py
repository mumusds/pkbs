"""T39：标签不在检索文件里之后（T37），只出现在标签里的词靠 kb find --tag 找；
kb doctor 不再因为只改了标签、备注而提示“暂时搜不到”。"""
import contextlib
import io
import json
import os
import shutil
import time
import unittest
from unittest import mock

from kb import client, doctor, mcp, mirror, pipeline, search
from kb.config import Config
from kb.search import KBError
from tests.support import KBCase
from tests.test_fresh_head import library
from tests.test_server import ServerCase


def ready(cfg, rel, id, title, private=False, **meta):
    """检索文件：只写 QMD 会读到的那几个字段，正文的一级标题是文档标题。"""
    p = cfg.path("ready_private" if private else "ready") / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    m = {"id": id, "category": rel.split("/")[0], "source_type": "web", "trust": "external",
         "privacy": "local" if private else "external", "raw_start_line": 9, **meta}
    lines = "".join(f"    {k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in m.items())
    p.write_text(f"---\nqmd:\n  metadata:\n{lines}source_file: \"{rel}\"\n---\n\n# {title}\n\n原文\n", encoding="utf-8")


def doc(cfg, rel, id, title, tags, synced=True, private=False, **head):
    head.setdefault("captured_at", "2026-12-01")
    library(cfg, rel, id=id, title=title, tags=tags, privacy="local" if private else "external", **head)
    if synced:                                  # 检索文件里有入库日期，没有标签和更新日期（T37）
        ready(cfg, rel, id, title, private, **{k: v for k, v in head.items() if k in ("source_type", "trust", "captured_at")})


class FindTagTest(KBCase):
    def setUp(self):
        super().setUp()
        c = self.cfg
        doc(c, "dev/a.md", "aaaaaa0001", "甲", ["待读", "Python"], captured_at="2026-12-01")
        doc(c, "dev/b.md", "bbbbbb0001", "乙", ["待读 "], captured_at="2026-11-01", updated_at="2026-12-05")
        doc(c, "deploy/c.md", "cccccc0001", "丙", ["待读"], captured_at="2026-10-01", trust="own")
        doc(c, "dev/d.md", "dddddd0001", "丁（还没同步）", ["待读"], synced=False)
        doc(c, "dev/e.md", "eeeeee0001", "戊（私密）", ["待读"], private=True)
        doc(c, "_memo/f.md", "ffffff0001", "己（备忘）", ["待读"], source_type="memo")
        doc(c, "_links/g.md", "gggggg0001", "庚（网址）", ["待读"], captured_at="2026-09-01", source_type="link")
        doc(c, "dev/h.md", "hhhhhh0001", "辛", ["别的"])
        self.cfg["tags"]["aliases"] = {"稍后读": "待读"}

    def find(self, q="", rows=None, **kw):
        seen = {}

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            seen.update(query=query, n=n, flt=flt)
            return json.loads(json.dumps(rows or []))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake):
            return search.find(self.cfg, q, log=False, fallback=False, **kw), seen

    def titles(self, **kw):
        return [r["title"] for r in self.find(**kw)[0]["results"]]

    def test_listing_without_a_query(self):
        res, seen = self.find(tag="待读", n=10)
        self.assertEqual(seen, {})                                          # 不问 QMD
        self.assertEqual(res["mode"], "tag")
        self.assertEqual([r["title"] for r in res["results"]], ["乙", "甲", "丙", "庚（网址）"])   # 新的在前；网址也算
        self.assertTrue(all(r["score"] is None for r in res["results"]))
        self.assertEqual(res["results"][1]["card_lines"], 9)
        text = search.format_results(res)
        self.assertIn("带标签 待读 的文档，新的在前", text)
        self.assertNotIn("相关度", text)
        self.assertIn("引用 bbbbbb0001 · 流程卡 9 行", text)
        self.assertEqual(self.titles(tag="待读", n=2), ["乙", "甲"])
        self.assertEqual(self.titles(tag="待读", category="deploy"), ["丙"])
        self.assertEqual(self.titles(tag="待读", trust="own"), ["丙"])
        self.assertEqual(self.titles(tag="待读", private=True), ["戊（私密）"])
        self.assertEqual(self.titles(tag="待读", source_type="memo"), ["己（备忘）"])

    def test_tag_is_matched_like_kb_tags(self):
        self.assertEqual(self.titles(tag="python"), ["甲"])                 # 不分大小写
        self.assertEqual(self.titles(tag="稍后读", n=2), ["乙", "甲"])       # 别名认成它指向的标签
        pipeline.update_frontmatter(self.cfg.path("library") / "dev/h.md", {"tags": ["别的", "只在标签里"]})
        self.assertEqual(self.titles(tag="只在标签里"), ["辛"])               # 改了标签不用同步

    def test_listing_is_not_logged_as_a_query(self):
        """只按标签列出不算一次查询：日志里没有 query，kb stats 和 kb eval suggest 不会把它当成查了空串。"""
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            search.find(self.cfg, "", tag="待读")
            with mock.patch("kb.search._qmd", lambda *a, **k: []):
                search.find(self.cfg, "rg", tag="待读", fallback=False)
        lines = (self.cfg.path("state").parent / "queries.jsonl").read_text(encoding="utf-8").splitlines()
        listed, searched = (json.loads(x) for x in lines[-2:])
        self.assertEqual((listed["mode"], listed["tag"], "query" in listed, listed["hits"][0]), ("tag", "待读", False, "bbbbbb0001"))
        self.assertEqual((searched["query"], searched["tag"]), ("rg", "待读"))

    def test_results_carry_tags(self):
        """T40：每条结果带上库里这篇头部现在的标签（网页阅读区里点了按标签列出）；没有标签时不带这个字段。"""
        res, _ = self.find(tag="待读", n=10)
        self.assertEqual({r["title"]: r.get("tags") for r in res["results"]}["甲"], ["待读", "Python"])
        pipeline.update_frontmatter(self.cfg.path("library") / "dev/a.md", {"tags": ["待读", "改过的"]})
        rows = [{"file": "qmd://tech-kb/dev/a.md", "title": "甲", "score": 0.9, "metadata": {"id": "aaaaaa0001", "tags": ["检索文件里的旧标签"]}}]
        res, _ = self.find("rg", rows)
        self.assertEqual(res["results"][0]["tags"], ["待读", "改过的"])              # 不用同步
        pipeline.update_frontmatter(self.cfg.path("library") / "dev/a.md", {"tags": []})
        res, _ = self.find("rg", rows)
        self.assertNotIn("tags", res["results"][0])

    def test_listing_goes_up_to_50(self):
        """T40：只按标签列出时最多 50 篇（网页一次列出来）；带查询词时照旧最多 20 条。"""
        for i in range(55):
            doc(self.cfg, f"dev/n{i:02d}.md", f"nnnnnn{i:04d}", f"第 {i} 篇", ["很多"], captured_at=f"2026-0{1 + i // 10}-{10 + i % 10:02d}")
        self.assertEqual(len(self.titles(tag="很多", n=100)), 50)
        rows = [{"file": f"qmd://tech-kb/dev/n{i:02d}.md", "title": f"第 {i} 篇", "score": 0.5, "metadata": {"id": f"nnnnnn{i:04d}"}} for i in range(55)]
        res, seen = self.find("rg", rows, tag="很多", n=100)
        self.assertEqual((seen["n"], len(res["results"])), (25, 20))
        self.assertEqual(len(self.find("rg", rows, n=100)[0]["results"]), 20)

    def test_alias_recorded_after_tagging(self):
        """别名是后来记的、文档上还是原来的写法（还没合并）：两个写法的都算。网页的标签菜单里列的是文档上的写法。"""
        doc(self.cfg, "dev/k.md", "kkkkkk0001", "旧写法", ["k8s"], captured_at="2026-12-03")
        doc(self.cfg, "dev/l.md", "llllll0001", "新写法", ["Kubernetes"], captured_at="2026-12-02")
        self.assertIn("k8s", search.tagged(self.cfg, "k8s")[1].get("dev/k.md", {}).get("tags", []))
        self.assertEqual(self.titles(tag="k8s"), ["旧写法", "新写法"])
        self.assertEqual(self.titles(tag="Kubernetes"), ["旧写法", "新写法"])      # T95：给规范写法也圈出同一批
        self.assertEqual(self.find(tag="k8s")[0]["tag"], "Kubernetes")
        (self.cfg.path("library") / "dev/l.md").unlink()
        self.assertEqual(self.find(tag="k8s")[0]["tag"], "k8s")                  # 指向的写法没有文档：用文档上的写法

    def test_unknown_tag(self):
        res, seen = self.find(tag="没有这个")
        self.assertEqual((res["results"], res["tag_docs"], seen), ([], 0, {}))
        self.assertEqual(search.format_results(res), "没有文档带标签 没有这个。用 kb tags list 查看有哪些标签。")
        res, seen = self.find("rg", tag="没有这个")
        self.assertEqual((res["results"], seen), ([], {}))
        with self.assertRaises(KBError):
            self.find("  ", tag=" ")

    def test_with_a_query_only_tagged_docs(self):
        rows = [{"file": f"qmd://tech-kb/{rel}", "title": t, "score": s, "metadata": {"id": i, "category": rel.split("/")[0]}}
                for rel, t, s, i in (("dev/h.md", "辛", 0.9, "hhhhhh0001"), ("dev/a.md", "甲", 0.8, "aaaaaa0001"),
                                     ("deploy/c.md", "丙", 0.7, "cccccc0001"))]
        res, seen = self.find("rg", rows, tag="待读")
        self.assertEqual([r["title"] for r in res["results"]], ["甲", "丙"])   # 辛没有这个标签：QMD 万一给了也筛掉
        ids = ["aaaaaa0001", "bbbbbb0001", "cccccc0001", "dddddd0001", "ffffff0001", "gggggg0001"]   # 不含私密的
        self.assertEqual(seen["flt"], {"field": "id", "operator": "in", "value": ids})
        self.assertIn("相关度", search.format_results(res))
        _, seen = self.find("rg", rows, tag="待读", category="dev")
        self.assertEqual(seen["flt"], {"operator": "and", "operands": [{"field": "category", "operator": "eq", "value": "dev"},
                                                                      {"field": "id", "operator": "in", "value": ids}]})
        with mock.patch.object(search, "IN_MAX", 4):                       # 分组
            _, seen = self.find("rg", rows, tag="待读")
        self.assertEqual(seen["flt"], {"operator": "or", "operands": [{"field": "id", "operator": "in", "value": ids[:4]},
                                                                     {"field": "id", "operator": "in", "value": ids[4:]}]})
        with mock.patch.object(search, "IN_MAX", 2), mock.patch.object(search, "OR_MAX", 2):   # 放不下：不交给 QMD，多要再筛
            res, seen = self.find("rg", rows, tag="待读")
        self.assertEqual((seen["flt"], seen["n"]), (None, 25))
        self.assertEqual([r["title"] for r in res["results"]], ["甲", "丙"])
        res, _ = self.find("找不到的词", [], tag="待读")
        self.assertIn("带标签 待读 的 6 篇里没有找到", search.format_results(res))

    def test_doc_without_id_is_filtered_by_path(self):
        library(self.cfg, "dev/x.md", title="没有 ID", tags=["待读"])
        rows = [{"file": "qmd://tech-kb/dev/x.md", "title": "没有 ID", "score": 0.5, "metadata": {}},
                {"file": "qmd://tech-kb/dev/h.md", "title": "辛", "score": 0.4, "metadata": {"id": "hhhhhh0001"}}]
        res, seen = self.find("rg", rows, tag="待读")
        self.assertEqual((seen["flt"], [r["title"] for r in res["results"]]), (None, ["没有 ID"]))

    def test_cli(self):
        out = io.StringIO()
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "find", "--tag", "待读"]), \
                contextlib.redirect_stdout(out):
            from kb.__main__ import main
            self.assertEqual(main(), 0)
        self.assertIn("1. 乙", out.getvalue())
        err = io.StringIO()
        with mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "find"]), contextlib.redirect_stderr(err):
            self.assertNotEqual(main(), 0)
        self.assertIn("给出查询词，或者用 --tag 指定标签", err.getvalue())


class FindTagApiTest(ServerCase):
    def test_http_and_mcp(self):
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["待读"], captured_at="2026-12-01")
        doc(self.cfg, "dev/e.md", "eeeeee0001", "戊（私密）", ["待读"], private=True, captured_at="2026-12-02")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            st, body, _ = self.call("POST", "/v1/find", {"tag": "待读"}, token="reader")
            self.assertEqual((st, body["mode"], [r["title"] for r in body["results"]]), (200, "tag", ["甲"]))
            st, body, _ = self.call("POST", "/v1/find", {"tag": "待读", "private": "both"})
            self.assertEqual([(r["title"], r.get("private", False)) for r in body["results"]], [("戊（私密）", True), ("甲", False)])
            self.assertEqual((body["mode"], body["tag_docs"]), ("tag", 2))
            self.assertEqual(self.call("POST", "/v1/find", {}, token="reader")[0], 400)
            for i in range(25):                                             # 含私密的合并也按“只带标签最多 50 篇”截
                doc(self.cfg, f"dev/m{i:02d}.md", f"mmmmmm{i:04d}", f"m{i}", ["待读"], captured_at="2026-11-01")
                doc(self.cfg, f"dev/p{i:02d}.md", f"pppppp{i:04d}", f"p{i}", ["待读"], private=True, captured_at="2026-11-01")
            st, body, _ = self.call("POST", "/v1/find", {"tag": "待读", "private": "both", "n": 100})
            self.assertEqual((st, len(body["results"]), body["results"][0]["title"]), (200, 50, "戊（私密）"))
            st, body, _ = self.call("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                     "params": {"name": "kb_find", "arguments": {"tag": "待读"}}}, token="reader")
        self.assertIn("1. 甲", body["result"]["content"][0]["text"])

    def test_mcp_and_client_pass_the_tag(self):
        seen = []
        backend = mcp.Backend(lambda **kw: seen.append(kw) or {"results": []}, None, None, allow_private=False)
        mcp._call(backend, "kb_find", {"tag": "待读"})
        self.assertEqual((seen[0]["query"], seen[0]["tag"]), ("", "待读"))
        with self.assertRaises(KBError):
            mcp._call(backend, "kb_find", {"query": " "})
        tool = next(t for t in mcp._tools(False) if t["name"] == "kb_find")
        self.assertIn("tag", tool["inputSchema"]["properties"])
        self.assertNotIn("required", tool["inputSchema"])
        with mock.patch("kb.client.call", lambda cfg, method, path, body: body):
            self.assertEqual(client.find(self.cfg, "", tag="待读", n=5), {"query": "", "tag": "待读", "n": 5})


@unittest.skipUnless(shutil.which("git"), "没有安装 git")
class FindTagMirrorTest(KBCase):
    def test_mirror_uses_heads(self):
        self.cfg["git"]["remote"] = str(self.root.parent / "mirror.git")
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["旧标签"])
        mirror.publish(self.cfg, self.store)
        pipeline.update_frontmatter(self.cfg.path("library") / "dev/a.md", {"tags": ["新标签"]})
        mirror.publish(self.cfg, self.store)                                # 文档不动，标签在 mirror.json 的 heads 里
        croot = self.root.parent / "client"
        croot.mkdir()
        (croot / "kb.toml").write_text(f'[mirror]\nurl = "{self.cfg["git"]["remote"]}"\nembed = false\n', encoding="utf-8")
        mirror.pull(Config(croot / "kb.toml"), embed=False)
        ccfg = Config(croot / "kb.toml")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"):
            self.assertEqual([r["title"] for r in search.find(ccfg, "", tag="新标签", log=False)["results"]], ["甲"])
            self.assertEqual(search.find(ccfg, "", tag="旧标签", log=False)["results"], [])


class DoctorSyncTest(KBCase):
    """kb doctor 的“入库后还没有同步到索引”：按检索文件是不是库里这篇现在的样子判断，不只看修改时间。"""
    NOTE = "入库后还没有同步到索引"

    def setUp(self):
        super().setUp()
        tool = doctor._enrich_tool()
        self.lib = {}
        for rel, id in (("dev/a.md", "aaaaaa0001"), ("dev/b.md", "bbbbbb0001")):
            p = self.lib[rel] = library(self.cfg, rel, id=id, title=rel, tags=["甲"])
            sha = tool.sha256_text(tool.stable_source(tool.read_text_strict(p)))
            out = self.cfg.path("ready") / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(f"---\nsource_sha256: {sha}\nenrich_version: 2.1\n---\n\n正文\n", encoding="utf-8")
        old = time.time() - 100
        for p in [*self.lib.values(), *(self.cfg.path("ready") / r for r in self.lib)]:
            os.utime(p, (old, old))
        self.store.meta_set("last_sync", json.dumps({"at": time.time() - 50, "rc": 0}))

    def report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.run(self.cfg, quick=True)
        return out.getvalue()

    def test_header_only_change_is_not_unsynced(self):
        self.assertIn("索引已同步（2 篇", self.report())
        pipeline.update_frontmatter(self.lib["dev/a.md"], {"tags": ["乙"], "note": "备注", "stars": 3})
        self.assertNotIn(self.NOTE, self.report())

    def test_real_changes_still_count(self):
        p = self.lib["dev/a.md"]
        p.write_text(p.read_text(encoding="utf-8") + "\n多了一段正文。\n", encoding="utf-8")
        self.assertIn(f"有 1 篇文档{self.NOTE}", self.report())
        pipeline.update_frontmatter(self.lib["dev/b.md"], {"title": "改了标题"})       # 标题留在检索文件里
        self.assertIn(f"有 2 篇文档{self.NOTE}", self.report())

    def test_ready_written_after_the_last_sync(self):
        pipeline.update_frontmatter(self.lib["dev/a.md"], {"tags": ["乙"]})
        (self.cfg.path("ready") / "dev/a.md").touch()                         # 同步正在进行，或者手动跑了流程卡工具
        self.assertIn(f"有 1 篇文档{self.NOTE}", self.report())

    def test_missing_ready_file(self):
        (self.cfg.path("ready") / "dev/b.md").unlink()
        pipeline.update_frontmatter(self.lib["dev/b.md"], {"tags": ["乙"]})
        self.assertIn(f"有 1 篇文档{self.NOTE}", self.report())


if __name__ == "__main__":
    unittest.main()
