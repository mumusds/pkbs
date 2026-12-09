"""T6c：模型用量和每日上限。规格：docs/04-PIPELINE.md 9.3。"""
import contextlib
import datetime
import io
import json
from unittest import mock

from kb import __main__ as cli
from kb import usage
from kb.pipeline import Options, process_source
from tests.support import KBCase, MockLLM
from tests.test_server import ServerCase


def text(n, word="venv"):
    return f"# 第 {n} 篇 {word}\n\n" + f"这是第 {n} 篇讲 {word} 的笔记，内容各不相同，编号 {n * 7919}。" * 12 + "\n"


class UsageCase(KBCase):
    def add(self, n, **kw):
        return process_source(self.cfg, self.store, self.write(f"n{n}.md", text(n)), Options(**kw))

    def today(self):
        return usage.today(self.store)

    def use_local(self):
        self.local = MockLLM()
        self.addCleanup(self.local.close)
        self.cfg.data["llm"]["local"] = {"base_url": self.local.url, "model": "mock-local"}


class UsageTest(UsageCase):
    def test_counts_calls(self):
        self.assertEqual(self.today(), {"external": {"calls": 0, "in": 0, "out": 0}, "local": {"calls": 0, "in": 0, "out": 0}})
        self.assertEqual(self.add(1, category="dev")["status"], "archived")
        calls = len(self.llm.requests)
        self.assertGreater(calls, 0)
        self.assertEqual(self.today()["external"], {"calls": calls, "in": 0, "out": 0})     # 接口没给 usage：只加次数
        self.llm.usage = {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280}
        self.add(2, category="dev")
        more = len(self.llm.requests) - calls
        self.assertEqual(self.today()["external"], {"calls": calls + more, "in": 1200 * more, "out": 80 * more})
        self.assertEqual(self.today()["local"]["calls"], 0)
        raw = json.loads(self.store.meta_get("llm_usage"))
        self.assertEqual(list(raw), [usage.day()])
        self.assertEqual(set(raw[usage.day()]), {"external"})                               # 只有日期、路线、三个数
        self.assertEqual(set(raw[usage.day()]["external"]), {"calls", "in", "out"})

    def test_ollama_fields(self):
        self.assertEqual(usage.tokens({"prompt_eval_count": 9000, "eval_count": 700, "eval_duration": 5}), (9000, 700))
        self.assertEqual(usage.tokens({"prompt_tokens": None}), (0, 0))
        self.assertEqual(usage.tokens(None), (0, 0))

    def test_local_counted_separately(self):
        self.use_local()
        self.local.usage = {"prompt_tokens": 50, "completion_tokens": 5}
        r = self.add(1, private=True)
        self.assertEqual(r["status"], "archived", r)
        n = len(self.local.requests)
        self.assertGreater(n, 0)
        self.assertEqual(self.today()["local"], {"calls": n, "in": 50 * n, "out": 5 * n})
        self.assertEqual(self.today()["external"]["calls"], 0)
        self.assertEqual(self.llm.requests, [])

    def test_limit_blocks(self):
        self.cfg["llm"]["daily_external_calls"] = 1
        self.assertEqual(self.add(1, category="dev")["status"], "archived")
        sent = len(self.llm.requests)
        self.assertEqual(sent, 1)
        r = self.add(2, category="dev")
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["reasons"], ["今天的外部模型调用次数用完了（1 次），明天会自动重试"])
        row = self.store.get(r["id"])
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], "quota: 今天的外部模型调用次数用完了（1 次），明天会自动重试")
        self.assertEqual(len(self.llm.requests), sent)                                      # 第二篇没有发给模型
        self.assertNotIn("第 2 篇", self.llm.sent())
        self.assertTrue(usage.over_limit(self.cfg, self.store))
        self.assertEqual(usage.remaining(self.cfg, self.store), 0)
        self.assertEqual(self.today()["external"]["calls"], 1)

    def test_limit_keeps_archived_doc(self):
        r = self.add(1, category="dev")
        self.cfg["llm"]["daily_external_calls"] = 1
        again = self.add(1, category="dev", force=True)
        self.assertEqual(again["status"], "failed")
        row = self.store.get(r["id"])
        self.assertEqual((row["status"], row["error"]), ("archived", None))                 # 已经入库的那份不动
        self.assertTrue((self.root / row["doc_path"]).is_file())

    def test_local_and_no_llm_not_limited(self):
        self.use_local()
        self.cfg["llm"]["daily_external_calls"] = 1
        usage.record(self.store, "external")
        self.assertTrue(usage.over_limit(self.cfg, self.store))
        self.assertEqual(self.add(1, private=True)["status"], "archived")                   # 私密文档走本地模型
        self.assertEqual(self.add(2, category="dev", no_llm=True)["status"], "archived")    # 不用模型的
        self.assertEqual(self.llm.requests, [])
        self.assertEqual(self.add(3, category="dev")["status"], "failed")

    def test_no_limit_by_default(self):
        self.assertEqual(usage.limit(self.cfg), 0)
        self.assertIsNone(usage.remaining(self.cfg, self.store))
        usage.record(self.store, "external", calls=10000)
        self.assertFalse(usage.over_limit(self.cfg, self.store))
        self.assertEqual(self.add(1, category="dev")["status"], "archived")

    def test_prunes_old_days(self):
        old = (datetime.date.today() - datetime.timedelta(days=100)).isoformat()
        edge = (datetime.date.today() - datetime.timedelta(days=89)).isoformat()
        self.store.meta_set("llm_usage", json.dumps({old: {"external": {"calls": 5, "in": 1, "out": 1}},
                                                     edge: {"local": {"calls": 2, "in": 0, "out": 0}}}))
        usage.record(self.store, "external", {"prompt_tokens": 3, "completion_tokens": 4})
        raw = json.loads(self.store.meta_get("llm_usage"))
        self.assertEqual(sorted(raw), [edge, usage.day()])
        got = usage.days(self.store, 0)
        self.assertEqual([d["day"] for d in got], [usage.day(), edge])                      # 新的在前
        self.assertEqual(got[0]["external"], {"calls": 1, "in": 3, "out": 4})
        self.assertEqual(got[1]["local"]["calls"], 2)
        self.assertEqual([d["day"] for d in usage.days(self.store, 7)], [usage.day()])
        self.store.meta_set("llm_usage", "不是 JSON")
        self.assertEqual(usage.days(self.store, 7), [])
        usage.record(self.store, "nowhere")
        self.assertEqual(usage.days(self.store, 7), [])

    def sync(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(cli.shutil, "which", lambda _: None):
            cli.cmd_sync(self.cfg, self.store, None)
        return out.getvalue()

    def test_sync_records_card_usage(self):
        self.add(1, category="dev", no_llm=True)
        self.add(2, category="dev", no_llm=True)
        self.llm.usage = {"prompt_tokens": 700, "completion_tokens": 90}
        self.sync()
        cards = sum(1 for r in self.llm.requests if r["kind"] == "other")
        self.assertEqual(cards, 2)
        self.assertEqual(self.today()["external"], {"calls": 2, "in": 1400, "out": 180})    # 另一个进程里的调用也记上了
        self.assertEqual(list(self.cfg.path("state").parent.glob("enrich-report-*.json")), [])
        self.sync()                                                                          # 没有新文档：不调用，不记
        self.assertEqual(self.today()["external"]["calls"], 2)

    def test_sync_stops_at_limit(self):
        for n in (1, 2, 3):
            self.add(n, category="dev", no_llm=True)
        self.cfg["llm"]["daily_external_calls"] = 2
        out = self.sync()
        self.assertEqual(sum(1 for r in self.llm.requests if r["kind"] == "other"), 2)      # 只调用到上限为止
        self.assertEqual(self.today()["external"]["calls"], 2)
        def cards():
            return sorted("-nocard" not in p.read_text(encoding="utf-8").split("\n---\n")[0] for p in self.cfg.path("ready").rglob("*.md"))
        self.assertEqual(cards(), [False, True, True])                                      # 第三篇没有流程卡，但原文先写出去了，搜得到
        out = self.sync()
        self.assertIn("今天的外部模型调用次数用完了（上限 2 次）", out)
        self.assertEqual(sum(1 for r in self.llm.requests if r["kind"] == "other"), 2)      # 到了上限：一次都不调用
        self.assertEqual(cards(), [False, True, True])                                      # 已有的照常留着
        self.cfg["llm"]["daily_external_calls"] = 0
        self.sync()
        self.assertEqual(cards(), [True, True, True])                                       # 第二天补上流程卡

    def test_status_line(self):
        self.add(1, category="dev")
        n = len(self.llm.requests)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_status(self.cfg, self.store, mock.Mock(status=None, limit=20))
        self.assertIn(f"今天调用模型：外部 {n} 次，本地 0 次\n", out.getvalue())
        self.cfg["llm"]["daily_external_calls"] = 1
        r = self.add(2, category="dev")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_status(self.cfg, self.store, mock.Mock(status=None, limit=20))
        self.assertIn(f"今天调用模型：外部 {n} 次，本地 0 次（上限 1）", out.getvalue())
        self.assertIn("今天的外部模型调用次数用完了", out.getvalue())
        self.assertNotIn("quota:", out.getvalue())
        self.assertEqual(r["status"], "failed")


class UsageApiTest(ServerCase):
    def test_stats_has_llm(self):
        usage.record(self.store, "external", {"prompt_tokens": 10, "completion_tokens": 2})
        usage.record(self.store, "local")
        self.cfg["llm"]["daily_external_calls"] = 200
        code, d, _ = self.call("GET", "/v1/admin/stats?days=7")
        self.assertEqual(code, 200)
        self.assertEqual(d["llm"]["limit"], 200)
        self.assertEqual(d["llm"]["today"], {"external": {"calls": 1, "in": 10, "out": 2}, "local": {"calls": 1, "in": 0, "out": 0}})
        self.assertEqual(d["llm"]["days"], [{"day": usage.day(), **d["llm"]["today"]}])
        self.assertEqual(self.call("GET", "/v1/admin/stats", token="writer")[0], 403)
        code, d, _ = self.call("GET", "/v1/status", token="writer")
        self.assertEqual(d["llm"], {"limit": 200, "today": {"external": {"calls": 1, "in": 10, "out": 2}, "local": {"calls": 1, "in": 0, "out": 0}}})

    def test_retry_next_day(self):
        self.cfg["llm"]["daily_external_calls"] = 1
        usage.record(self.store, "external")
        f = self.inbox / "q.md"
        f.write_text(text(1), encoding="utf-8")
        r = process_source(self.cfg, self.store, str(f), Options(category="dev"))
        self.assertEqual(r["status"], "failed")
        other = process_source(self.cfg, self.store, self.write("o.md", text(2)), Options(category="dev"))
        self.store.upsert(id=other["id"], source_key=self.store.get(other["id"])["source_key"], content_sha="", kind="?",
                          status="failed", error="RuntimeError: 别的原因")
        code, d, _ = self.call("GET", f"/v1/admin/items/{r['id']}")
        self.assertEqual(d["error"], "今天的外部模型调用次数用完了（1 次），明天会自动重试")       # 界面上不显示内部前缀

        queued = lambda: self.store._db.execute("SELECT source FROM queue").fetchall()      # noqa: E731
        self.assertEqual(self.app.retry_quota(), 1)                                         # 第一次：这一天还没排过
        self.assertEqual(self.app.retry_quota(), 0)                                         # 同一天不再排
        self.assertEqual([q["source"] for q in queued()], [str(f)])                         # 只排因为上限失败的那条
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        with mock.patch.object(usage, "day", lambda offset=0: tomorrow):
            self.assertEqual(self.app.retry_quota(), 1)
            self.assertEqual(self.app.retry_quota(), 0)
        self.assertEqual(self.store.meta_get("quota_retry_day"), tomorrow)
