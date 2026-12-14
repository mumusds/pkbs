"""T90：第六轮审核之后的修复。"""
from __future__ import annotations

import argparse
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from kb import __main__ as cli
from kb import initkb, mcp, search, webadmin
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

REPO = Path(__file__).resolve().parent.parent


class FakeStore:
    def __init__(self, rows: dict) -> None:
        self.rows = rows

    def get(self, item_id: str):
        return self.rows.get(item_id)


class StillThereTest(KBCase):
    """删掉的、改了分类的文档，索引更新之前也不该再搜到。"""

    def rows(self):
        return [{"file": "qmd://kb/dev/a-aaaaaaaaaa.md", "metadata": {"id": "aaaaaaaaaa"}},
                {"file": "qmd://kb/dev/b-bbbbbbbbbb.md", "metadata": {"id": "bbbbbbbbbb"}},
                {"file": "qmd://kb/dev/c-cccccccccc.md", "metadata": {"id": "cccccccccc"}},
                {"file": "qmd://kb/dev/hand.md", "metadata": {}}]

    def test_removed_and_moved_are_dropped(self):
        lib = self.cfg["paths"]["library"]
        store = FakeStore({"aaaaaaaaaa": {"status": "archived", "doc_path": f"{lib}/dev/a-aaaaaaaaaa.md"},
                           "bbbbbbbbbb": {"status": "removed", "doc_path": f"{lib}/dev/b-bbbbbbbbbb.md"},
                           "cccccccccc": {"status": "archived", "doc_path": f"{lib}/ops/c-cccccccccc.md"}})
        got = search._still_there(self.cfg, store, self.rows())
        self.assertEqual([r["file"].rsplit("/", 1)[1] for r in got], ["a-aaaaaaaaaa.md", "hand.md"])

    def test_unknown_rows_and_no_store_are_kept(self):
        self.assertEqual(len(search._still_there(self.cfg, FakeStore({}), self.rows())), 4)
        self.assertEqual(len(search._still_there(self.cfg, None, self.rows())), 4)


class ResultTextTest(unittest.TestCase):
    def test_no_hits_after_semantic_does_not_say_deep(self):
        text = search.format_results({"results": [], "mode": "query"})
        self.assertIn("关键词和语义检索都试过了", text)
        self.assertNotIn("--deep", text)
        self.assertIn("--deep", search.format_results({"results": [], "mode": "search"}))

    def test_tags_line(self):
        row = {"title": "甲", "category": "dev", "source_type": "md", "trust": "own", "id": "aaaaaaaaaa", "ref": "dev/a.md",
               "snippet": "", "tags": ["RAG", "评测"]}
        self.assertIn("   标签：RAG、评测", search.format_results({"results": [row], "mode": "search"}))

    def test_hints_do_not_tell_the_agent_to_sync(self):
        src = (REPO / "kb" / "search.py").read_text(encoding="utf-8")
        self.assertNotIn("先运行 kb sync", src)
        self.assertNotIn("先运行 kb pull", src)


class McpTest(unittest.TestCase):
    def backend(self, read=None, find=None):
        return mcp.Backend(find or (lambda **kw: {"results": [], "mode": "search"}), read or (lambda **kw: {}), lambda: [], False)

    def test_unknown_argument_is_an_error(self):
        with self.assertRaises(KBError) as cm:
            mcp._call(self.backend(), "kb_find", {"query": "x", "tags": "RAG"})
        self.assertIn("kb_find 没有参数 tags", str(cm.exception))
        self.assertIn("tag_any", str(cm.exception))
        with self.assertRaises(KBError):
            mcp._call(self.backend(), "kb_topics", {"x": 1})

    def test_arguments_must_be_an_object(self):
        res = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "kb_find", "arguments": [1]}}, self.backend())
        self.assertIn("arguments 应该是一个对象", res["error"]["message"])

    def test_cli_wording_is_translated(self):
        text = mcp._call(self.backend(), "kb_find", {"query": "x"})
        self.assertIn("deep=true", text)
        self.assertIn("category、type 参数", text)
        self.assertNotIn("--", text)
        self.assertNotIn("kb tags list", mcp._words("没有文档带标签 X。用 kb tags list 查看有哪些标签。"))

    def test_read_is_capped_at_a_line_boundary(self):
        lines = ["字" * 15000] * 5
        read = lambda **kw: {"ref": "dev/a.md", "start": 10, "end": 14, "total": 100, "card_lines": 5, "text": "\n".join(lines)}   # noqa: E731
        text = mcp._call(self.backend(read), "kb_read", {"ref": "aaaaaaaaaa", "start": 10})
        head, body = text.split("\n", 1)
        self.assertEqual(body.count("\n"), 1)                                  # 两行 3 万字；第三行放不下
        self.assertIn("太长，只给到第 11 行", head)
        self.assertIn('kb_read(ref="aaaaaaaaaa", start=12)', head)

    def test_one_huge_line(self):
        read = lambda **kw: {"ref": "dev/a.md", "start": 3, "end": 3, "total": 9, "card_lines": 1, "text": "x" * 90000}   # noqa: E731
        text = mcp._call(self.backend(read), "kb_read", {"ref": "aaaaaaaaaa", "start": 3})
        self.assertLess(len(text), mcp.READ_MAX + 300)
        self.assertIn("只给了前 40000 个", text)

    def test_start_past_the_end_and_card_facts(self):
        read = lambda **kw: {"ref": "dev/a.md", "start": 999, "end": 56, "total": 56, "card_lines": 5, "text": ""}   # noqa: E731
        with self.assertRaises(KBError) as cm:
            mcp._call(self.backend(read), "kb_read", {"ref": "aaaaaaaaaa", "start": 999})
        self.assertIn("这篇只有 56 行", str(cm.exception))
        read = lambda **kw: {"ref": "dev/a.md", "start": 1, "end": 5, "total": 5, "card_lines": 5, "text": "卡", "note": "线上用的这个", "link_dead": True}   # noqa: E731
        text = mcp._call(self.backend(read), "kb_read", {"ref": "aaaaaaaaaa"})
        self.assertIn("用户备注：线上用的这个", text)
        self.assertIn("原链接已失效", text)

    def test_instructions_cover_link_memo_and_privacy(self):
        for word in ("type=memo", "已废弃", "会离开本机", "同步由用户来做"):
            self.assertIn(word, mcp.INSTRUCTIONS)


class SyncStepTest(unittest.TestCase):
    def test_a_stuck_step_is_killed(self):
        import contextlib
        import io
        err = io.StringIO()
        t = time.time()
        with contextlib.redirect_stderr(err):
            rc = cli._step([sys.executable, "-c", "import time; time.sleep(30)"], "更新索引", 1)
        self.assertEqual(rc, 1)
        self.assertLess(time.time() - t, 15)
        self.assertIn("更新索引跑了", err.getvalue())
        self.assertEqual(cli._step([sys.executable, "-c", "raise SystemExit(3)"], "x", 30), 3)


class WatchTest(KBCase):
    def test_watch_refuses_a_folder_inside_the_library(self):
        for d in (self.root / "inbox", self.root, self.root / "raw_mds" / "dev"):
            with self.assertRaises(KBError) as cm:
                cli.cmd_watch(self.cfg, self.store, argparse.Namespace(directory=str(d)))
            self.assertIn("不能监视知识库目录里的文件夹", str(cm.exception))


class QueueTest(KBCase):
    def test_backup_goes_to_the_sync_thread(self):
        self.store.queue_add("j1", "backup", "backup", "备份", "{}", "admin")
        self.assertTrue(self.store.queue_active("backup"))
        self.assertIsNone(self.store.queue_next())
        self.assertEqual(self.store.queue_next(sync=True)["kind"], "backup")

    def test_prune_and_list_in(self):
        qid = self.store.queue_add("j1", "add", "x", "x", "{}", "admin")
        self.store.queue_update(qid, "{}", "done")
        self.store._db.execute("UPDATE queue SET finished_at = ?", (time.time() - 40 * 86400,))
        self.store._db.commit()
        self.assertEqual(self.store.queue_prune(), 1)
        self.assertFalse(self.store.queue_active("add"))
        self.assertEqual(self.store.list_in(("review", "failed")), [])


class ClientRulesTest(unittest.TestCase):
    def test_client_rules_do_not_mention_the_draft_skill(self):
        self.assertIn(initkb.CONTRIBUTE, (initkb.SRC / "AGENTS.md").read_text(encoding="utf-8"))     # 模板改了这一句，这里要跟着改
        with tempfile.TemporaryDirectory() as d:
            made: list[str] = []
            initkb._client_rules(Path(d), made)
            text = (Path(d) / "AGENTS.md").read_text(encoding="utf-8")
            self.assertNotIn("kb-contribute", text)
            self.assertIn("这台机器是客户端", text)
            self.assertEqual(sorted(made), ["AGENTS.md", "CLAUDE.md"])
            (Path(d) / "AGENTS.md").write_text("自己改过的", encoding="utf-8")
            initkb._client_rules(Path(d), [])
            self.assertEqual((Path(d) / "AGENTS.md").read_text(encoding="utf-8"), "自己改过的")


class AdminTest(ServerCase):
    def test_search_counts_are_cached_until_the_log_changes(self):
        from kb import stats
        f = stats.log_file(self.cfg)
        f.parent.mkdir(parents=True, exist_ok=True)
        line = '{"ts": "%s", "device": "writer", "query": "venv"}\n' % time.strftime("%Y-%m-%dT%H:%M:%S")
        f.write_text(line, encoding="utf-8")
        webadmin._SEARCH_DAYS.clear()
        real, calls = stats.records, []
        with unittest.mock.patch.object(stats, "records", side_effect=lambda *a: calls.append(1) or real(*a)):
            today = time.strftime("%m-%d")
            self.assertEqual(webadmin._search_days(self.cfg), {today: 1})
            self.assertEqual(webadmin._search_days(self.cfg), {today: 1})
            self.assertEqual(len(calls), 1)
            f.write_text(line * 3, encoding="utf-8")
            self.assertEqual(webadmin._search_days(self.cfg), {today: 3})
            self.assertEqual(len(calls), 2)
        code, out, _ = self.call("GET", "/v1/admin/overview")
        self.assertEqual((code, out["daily"][-1]["searches"]), (200, 3))

    def test_inbox_list_is_capped(self):
        d = self.root / "inbox"
        d.mkdir(exist_ok=True)
        for i in range(webadmin.INBOX_MAX + 5):
            (d / f"d{i:03}.md").write_text(f"# 草稿 {i}\n", encoding="utf-8")
        code, out, _ = self.call("GET", "/v1/admin/inbox")
        self.assertEqual((code, len(out["drafts"]), out["total"]), (200, webadmin.INBOX_MAX, webadmin.INBOX_MAX + 5))

    def test_status_uses_the_narrow_query(self):
        with unittest.mock.patch.object(self.store, "list", side_effect=AssertionError("不该读全表")):
            self.assertEqual(self.call("GET", "/v1/status", token="writer")[0], 200)

    def test_mcp_get_says_which_method(self):
        code, out, headers = self.call("GET", "/mcp")
        self.assertEqual((code, headers.get("Allow")), (405, "POST"))

    def test_private_read_is_not_in_the_access_log(self):
        with self.assertLogs("kb.serve", level="INFO") as cm:
            self.call("GET", "/v1/docs/raw_mds/dev/secret-title-aaaaaaaaaa.md?private=1")
            self.call("GET", "/v1/docs/raw_mds/dev/open-title-bbbbbbbbbb.md")
        text = "\n".join(cm.output)
        self.assertNotIn("secret-title", text)
        self.assertIn("/v1/docs/（私密）", text)
        self.assertIn("open-title", text)

    def test_only_one_sync_waits_behind_a_running_one(self):
        calls, gate = [], threading.Event()

        def slow(*a):
            calls.append(1)
            gate.wait(10)
            return 0
        with unittest.mock.patch.object(cli, "cmd_sync", side_effect=slow):
            first = threading.Thread(target=self.app._sync)
            first.start()
            for _ in range(100):
                if calls:
                    break
                time.sleep(0.05)
            rest = [threading.Thread(target=self.app._sync) for _ in range(4)]
            for t in rest:
                t.start()
            time.sleep(0.5)
            gate.set()
            for t in [first, *rest]:
                t.join(20)
        self.assertEqual(len(calls), 2)                    # 正在做的一次，加等着的一次；另外三次不再排


class StaticTest(unittest.TestCase):
    def read(self, rel: str) -> str:
        return (REPO / rel).read_text(encoding="utf-8")

    def test_enrich_progress_hides_private_names(self):
        src = self.read("kb/templates/tools/enrich_md_for_rag.py")
        self.assertIn('shown = "（私密内容）"', src)
        self.assertNotIn("完成 {rel}", src)

    def test_web(self):
        js = self.read("kb/web/app.js")
        for word in ("服务器的回应看不懂", "const ownCats = ", "if (adding || addBtn.disabled) return;", "list.dataset.showing", "relCache.delete(id)",
                     "if (document.hidden)", "let unlocking = null"):
            self.assertIn(word, js, word)
        self.assertIn("bottom: var(--kb-inset, 0px); top: auto", self.read("design/components.css"))

    def test_extension(self):
        js = self.read("extension/popup.js")
        self.assertIn("].filter(Boolean));", js)
        self.assertIn("await pageReady;", js)
        self.assertIn("c.name[0] === '_'", js)
        self.assertIn("open.has(key(it))", self.read("extension/vaultpage.js"))

    def test_docs_do_not_point_watch_at_the_review_folder(self):
        self.assertNotIn("kb/inbox --sync", self.read("docs/DEPLOY.md"))
        self.assertNotIn("kb_sync.sh", self.read("docs/14-VERIFY.md"))


if __name__ == "__main__":
    unittest.main()
