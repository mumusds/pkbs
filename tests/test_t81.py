"""T81：两万篇也顺手的那几处。规格：docs/10 的 T81。这里不断言耗时（CI 的机器快慢不定），只看“少做了哪些事”和结果没变。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import random
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import kb
from kb import __main__ as cli
from kb import pipeline, qmdd, search, similar
from kb import tags as T
from kb.pipeline import Options, process_source, read_frontmatter, render_doc, update_frontmatter, write_atomic
from tests.support import KBCase
from tests.test_find_tag import doc

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import bench_scale as bench  # noqa: E402


def shape(index: T.TagIndex) -> list:
    """一份标签索引里看得见的全部东西，连字典里的先后。"""
    return [list(index.docs.items()),
            [(k, i.name, i.count, i.count_public, i.docs, i.rels, i.user, list(i.categories.items()), list(i.forms.items()))
             for k, i in index.tags.items()]]


class IncrementalIndexTest(unittest.TestCase):
    """第 1 条：改一篇只重算那一篇用到的标签，结果和从头建一模一样。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = bench.build(Path(self.tmp.name) / "kb", 60, seed=3)
        self.cfg, self.store = self.lib["cfg"], self.lib["store"]
        T._loaded.clear()
        T._memory.clear()

    def tearDown(self):
        self.store._db.close()
        T._loaded.clear()
        T._memory.clear()
        self.tmp.cleanup()

    def load(self):
        return T.load_index(self.cfg, self.store, fresh=True)

    def test_random_edits_match_a_full_rebuild(self):
        rng = random.Random(81)
        lib = self.cfg.path("library")
        index = self.load()
        pool = sorted({t for d in index.docs.values() for t in d.tags})
        calls = []
        real = T.TagIndex.updated

        def spy(self_, docs, touched):
            calls.append(len(touched))
            return real(self_, docs, touched)
        with mock.patch.object(T.TagIndex, "updated", spy):
            for step in range(60):
                files = sorted(p for p in lib.rglob("*.md") if p.parent.name not in T.SKIP_DIRS)
                op = rng.choice(["tags", "tags", "tags", "privacy", "by", "new", "gone", "reorder", "two"])
                picks = rng.sample(files, 2 if op == "two" else 1)
                for p in picks:
                    meta, body = read_frontmatter(p)
                    if op in ("tags", "two"):
                        update_frontmatter(p, {"tags": rng.sample(pool, rng.randint(0, 4)) + ([f"新标签{step}"] if rng.random() < 0.4 else [])})
                    elif op == "reorder":
                        update_frontmatter(p, {"tags": list(reversed(meta.get("tags") or []))})
                    elif op == "privacy":
                        update_frontmatter(p, {"privacy": "local" if meta.get("privacy") != "local" else "external"})
                    elif op == "by":
                        update_frontmatter(p, {"tags_by": "" if meta.get("tags_by") else "user"})
                    elif op == "new":
                        new = p.with_name(f"{'a' if rng.random() < 0.5 else 'zz'}-新文档-{step}.md")
                        write_atomic(new, render_doc({**meta, "id": f"{step:010x}", "tags": rng.sample(pool, 2) + [f"只此一篇{step}"]}, body))
                    elif op == "gone" and len(files) > 30:
                        p.unlink()
                got = self.load()
                full = T.TagIndex(dict(got.docs), got.aliases, got.not_dup, got.exact)
                self.assertEqual(shape(got), shape(full), f"第 {step} 步（{op}）之后和从头建的不一样")
                self.assertEqual(list(got.docs), sorted(got.docs, key=lambda r: r.split("/")))
        self.assertGreater(len(calls), 40)                      # 真的走了“只改几篇”的那条路
        self.assertTrue(all(n <= 2 for n in calls))
        T._loaded.clear()                                       # 另一个进程从缓存文件读出来的也一样
        self.assertEqual(shape(self.load()), shape(got))

    def test_change_is_appended_not_rewritten(self):
        self.load()
        base, log = T._cache_file(self.cfg), T._journal_file(self.cfg)
        before = base.stat()
        self.assertFalse(log.exists())
        p = sorted(self.cfg.path("library").rglob("*.md"))[5]
        update_frontmatter(p, {"tags": ["追加的"]})
        rel = p.relative_to(self.cfg.path("library")).as_posix()
        self.assertEqual(self.load().heads[rel]["tags"], ["追加的"])
        self.assertEqual((base.stat().st_mtime_ns, base.stat().st_ino), (before.st_mtime_ns, before.st_ino))    # 基准文件没动
        lines = log.read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["rel"] for x in lines], [rel])
        p.unlink()
        self.assertNotIn(rel, self.load().heads)
        self.assertEqual(json.loads(log.read_text(encoding="utf-8").splitlines()[-1]), {"rel": rel, "gone": True})
        T._loaded.clear()                                       # 新进程：基准文件加上追加的
        with mock.patch("kb.pipeline.read_frontmatter", side_effect=AssertionError("缓存够用，不该再读文档")):
            self.assertNotIn(rel, self.load().heads)

    def test_journal_is_folded_in_when_it_grows(self):
        self.load()
        log = T._journal_file(self.cfg)
        files = sorted(self.cfg.path("library").rglob("*.md"))
        with mock.patch.object(T, "JOURNAL_LINES", 3):
            for i in range(3):
                update_frontmatter(files[i], {"tags": [f"第{i}次"]})
                self.load()
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 3)
            update_frontmatter(files[3], {"tags": ["第四次"]})
            index = self.load()
        self.assertFalse(log.exists())                          # 合进基准文件了
        cached = json.loads(T._cache_file(self.cfg).read_text(encoding="utf-8"))["files"]
        self.assertEqual(cached, index.heads)

    def test_many_changes_rewrite_the_base(self):
        self.load()
        files = sorted(self.cfg.path("library").rglob("*.md"))
        with mock.patch.object(T, "JOURNAL_STEP", 2), mock.patch.object(T.TagIndex, "updated", side_effect=AssertionError("变得多时从头建")):
            for p in files[:5]:
                update_frontmatter(p, {"tags": ["一批"]})
            index = self.load()
        self.assertFalse(T._journal_file(self.cfg).exists())
        self.assertEqual(index.tags[index.key("一批")].count, sum(1 for p in files[:5] if p.parent.name not in T.SKIP_DIRS))

    def test_broken_journal_is_survivable(self):
        self.load()
        p = sorted(self.cfg.path("library").rglob("*.md"))[2]
        update_frontmatter(p, {"tags": ["甲"]})
        want = shape(self.load())
        with open(T._journal_file(self.cfg), "a", encoding="utf-8") as f:
            f.write('{"rel": "写到一半')                        # 断电留下的半行
        T._loaded.clear()
        self.assertEqual(shape(self.load()), want)
        T._journal_file(self.cfg).write_text("不是 JSON\n[1, 2]\n", encoding="utf-8")
        T._loaded.clear()
        self.assertEqual(shape(self.load()), want)              # 追加的读不了：那一篇重读一遍


class NearDuplicateTest(KBCase):
    """第 2 条。"""

    def test_only_three_columns_are_read(self):
        text = "# 部门预算\n\n" + "".join(f"第 {i} 项：部门预算与发放明细，编号 {i * 7919}。\n\n" for i in range(40))
        first = process_source(self.cfg, self.store, self.write("a.md", text), Options())
        sig = similar.simhash(read_frontmatter(self.root / first["path"])[1])
        self.store.upsert(id="bad0000000", source_key="file:/x", content_sha="", kind="md", status="archived", simhash="不是十六进制")
        with mock.patch.object(self.store, "list", side_effect=AssertionError("不该再把整张表读出来")):
            hit = pipeline.near_duplicate(self.cfg, self.store, sig, "0000000000", "https://x.example/a")
            self.assertEqual(hit["id"], first["id"])
            self.assertIsNone(pipeline.near_duplicate(self.cfg, self.store, sig, first["id"]))
            self.assertIsNone(pipeline.near_duplicate(self.cfg, self.store, similar.simhash("完全不相干的另一篇。" * 40), "0000000000"))
        self.assertEqual({r[0] for r in self.store.simhashes()}, {first["id"], "bad0000000"})

    def test_missing_fingerprints_are_filled_in(self):
        first = process_source(self.cfg, self.store, self.write("a.md", "# 长的\n\n" + "这一篇够长，算得出指纹。" * 60), Options())
        self.store.set_fields(first["id"], simhash=None)
        self.assertEqual([r["id"] for r in self.store.without_simhash()], [first["id"]])
        pipeline.near_duplicate(self.cfg, self.store, "0" * 16, "0000000000")
        self.assertTrue(self.store.get(first["id"])["simhash"])
        self.assertEqual(self.store.without_simhash(), [])


class TagListingTest(KBCase):
    """第 3 条：只按标签列出时，只读要给出去的那几十篇。"""

    def setUp(self):
        super().setUp()
        for i in range(120):
            day = f"2026-{1 + i % 12:02d}-{1 + i % 28:02d}"
            doc(self.cfg, f"dev/d{i:03d}.md", f"{i:010x}", f"第 {i} 篇", ["常用"], captured_at=day,
                **({"trust": "own"} if i % 3 == 0 else {}), **({"source_type": "memo"} if i % 10 == 0 else {}))
        T._memory.clear()
        T._loaded.clear()

    def find(self, **kw):
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("kb.search._qmd", side_effect=AssertionError("只按标签列出不问 qmd")):
            return search.find(self.cfg, "", log=False, fallback=False, tag="常用", **kw)

    def full(self, **kw):
        with mock.patch.object(search, "_listing", lambda cfg, coll, docs, private, want=0, ok=None, keep=None: _real_listing(cfg, coll, docs, private)):
            return self.find(**kw)

    def test_reads_only_what_it_returns(self):
        reads = []
        real = pipeline.read_frontmatter

        def counting(p):
            reads.append(str(p))
            return real(p)
        with mock.patch("kb.pipeline.read_frontmatter", counting):
            out = self.find(n=20)
        ready = [r for r in reads if "rag_ready" in r]
        self.assertEqual(len(out["results"]), 20)
        self.assertLessEqual(len(ready), 20 + search.LIST_MARGIN)          # 以前是 120 篇每篇都读
        self.assertEqual(out["tag_docs"], 120)

    def test_same_answer_as_reading_everything(self):
        for kw in ({"n": 20}, {"n": 50}, {"n": 10, "trust": "own"}, {"n": 10, "category": "dev"}, {"n": 15, "source_type": "memo"},
                   {"n": 10, "days": 400}):
            got, want = self.find(**kw), self.full(**kw)
            self.assertEqual([r["id"] for r in got["results"]], [r["id"] for r in want["results"]], kw)
            self.assertEqual(got["results"], want["results"], kw)

    def test_tag_keys_are_computed_once_per_index(self):
        index = T.load_index(self.cfg, None)
        search.tag_scope(self.cfg, ["常用"])
        memo = index.memo[("tag_keys", False)]
        search.tag_scope(self.cfg, ["常用"], not_=["别的"])
        self.assertIs(T.load_index(self.cfg, None).memo[("tag_keys", False)], memo)


_real_listing = search._listing


spec = importlib.util.spec_from_file_location("enrich_t81", Path(kb.__file__).parent / "templates" / "tools" / "enrich_md_for_rag.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)


class SyncSkipTest(KBCase):
    """第 4 条：什么都没变的同步，源文件和输出文件都不读。"""

    def sync(self):
        out = io.StringIO()
        with mock.patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            cli.cmd_sync(self.cfg, self.store, None)
        return out.getvalue()

    def test_second_sync_reads_nothing(self):
        for i in range(3):
            process_source(self.cfg, self.store, self.write(f"{i}.md", self.doc(title=f"venv 第 {i} 篇", extra=f"编号 {i * 7919}")), Options())
        self.sync()
        seen_file = self.cfg.path("ready") / enrich.SEEN_NAME
        seen = json.loads(seen_file.read_text(encoding="utf-8"))
        self.assertEqual(len(seen["files"]), 3)
        calls = len(self.llm.requests)
        ready = sorted(self.cfg.path("ready").rglob("*.md"))
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in ready]
        self.sync()
        self.assertEqual(len(self.llm.requests), calls)
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in ready], before)
        self.assertEqual(json.loads(seen_file.read_text(encoding="utf-8")), seen)

    def test_tool_does_not_open_unchanged_files(self):
        for i in range(3):
            process_source(self.cfg, self.store, self.write(f"{i}.md", self.doc(title=f"venv 第 {i} 篇", extra=f"编号 {i * 7919}")), Options())
        self.sync()
        argv = ["enrich", "--input-dir", str(self.cfg.path("library")), "--output-dir", str(self.cfg.path("ready")),
                "--private-output-dir", str(self.cfg.path("ready_private")), "--prune"]
        ext = self.cfg["llm"]["external"]
        argv += ["--base-url", ext["base_url"], "--model", ext["model"]]
        local_dirs = [n for n in self.cfg.categories if self.cfg.local_only(n) and "," not in n]
        argv += ["--local-only-dirs", ",".join(local_dirs)] if local_dirs else []      # 和 kb sync 传的一样：它算在“看过的”版本里（T98）
        env = {"OPENAI_API_KEY": "EMPTY"}
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch.dict("os.environ", env), contextlib.redirect_stdout(out), \
                mock.patch.object(enrich, "read_text_strict", side_effect=AssertionError("没变的文件不该读")), \
                mock.patch.object(enrich, "process_one_file", side_effect=AssertionError("没变的文件不该处理")):
            self.assertEqual(enrich.main(), 0)
        self.assertIn("未变化 3", out.getvalue())

    def test_unit(self):
        d = Path(self.tmp.name)
        src, out = d / "s.md", d / "o.md"
        src.write_text("源", encoding="utf-8")
        out.write_text("输出", encoding="utf-8")
        entry = [*enrich._sig(src), str(out), *enrich._sig(out)[:2]]
        self.assertTrue(enrich.seen_unchanged(entry, enrich._sig(src)))
        enrich.save_seen(d, "v1", {"s.md": entry})
        self.assertEqual(enrich.load_seen(d, "v1"), {"s.md": entry})
        self.assertEqual(enrich.load_seen(d, "v2"), {})                      # 换了模型或提示词：全部重新比
        (d / enrich.SEEN_NAME).write_text("坏的", encoding="utf-8")
        self.assertEqual(enrich.load_seen(d, "v1"), {})
        time.sleep(0.01)
        src.write_text("源改了", encoding="utf-8")
        self.assertFalse(enrich.seen_unchanged(entry, enrich._sig(src)))     # 源变了
        entry = [*enrich._sig(src), str(out), *enrich._sig(out)[:2]]
        out.unlink()
        self.assertFalse(enrich.seen_unchanged(entry, enrich._sig(src)))     # 输出被删了
        self.assertFalse(enrich.seen_unchanged(["旧格式"], enrich._sig(src)))

    def test_changed_or_missing_output_is_redone(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        self.sync()
        ready = next(self.cfg.path("ready").rglob("*.md"))
        ready.unlink()                                                        # 输出没了：不能凭记录就说“没变”
        self.sync()
        self.assertTrue(ready.is_file())
        update_frontmatter(self.root / res["path"], {"title": "换了标题"})
        self.sync()
        self.assertIn("换了标题", ready.read_text(encoding="utf-8"))


class FakeDaemon:
    def __init__(self, delay=0.0, status=200):
        self.bodies, fake = [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                fake.bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                time.sleep(delay)
                out = json.dumps({"results": [{"file": "qmd://tech-kb/dev/a%20b.md", "title": "甲", "score": 0.5, "snippet": "3: 命中的一行"}]}).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(out)))
                    self.end_headers()
                    self.wfile.write(out)
                except OSError:
                    pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class LexDaemonTest(KBCase):
    """第 5 条。"""

    def daemon(self, **kw):
        d = FakeDaemon(**kw)
        self.addCleanup(d.close)
        return d

    def test_default_is_the_command_line(self):
        self.assertFalse(self.cfg["qmd"]["lex_daemon"])
        with mock.patch("kb.qmdd.lex", side_effect=AssertionError("默认不问常驻进程")), \
                mock.patch("kb.search._qmd", return_value=[{"file": "x"}]) as cmd:
            self.assertEqual(search._keyword(self.cfg, "词", "tech-kb", 5, None), [{"file": "x"}])
        self.assertEqual(cmd.call_args.args[1], "search")

    def test_daemon_is_asked_with_lex_only(self):
        d = self.daemon()
        self.cfg["qmd"]["lex_daemon"] = True
        flt = {"field": "category", "operator": "eq", "value": "dev"}
        with mock.patch("kb.qmdd.info", return_value={"port": d.port}), \
                mock.patch("kb.search._qmd", side_effect=AssertionError("常驻进程答了就不起进程")):
            rows = search._keyword(self.cfg, "关键词", "tech-kb", 7, flt)
        self.assertEqual(d.bodies, [{"searches": [{"type": "lex", "query": "关键词"}], "collections": ["tech-kb"], "limit": 7,
                                     "rerank": False, "filter": flt}])
        self.assertEqual((rows[0]["file"], rows[0]["snippet"]), ("qmd://tech-kb/dev/a b.md", "命中的一行"))

    def test_falls_back_when_the_daemon_is_gone_slow_or_broken(self):
        self.cfg["qmd"]["lex_daemon"] = True
        with mock.patch("kb.search._qmd", return_value=["命令行"]) as cmd:
            with mock.patch("kb.qmdd.info", return_value=None):                      # 没有常驻进程
                self.assertEqual(search._keyword(self.cfg, "词", "c", 5, None), ["命令行"])
            with mock.patch("kb.qmdd.info", return_value={"port": self.daemon(status=500).port}):
                self.assertEqual(search._keyword(self.cfg, "词", "c", 5, None), ["命令行"])
            slow = self.daemon(delay=3)
            t = time.monotonic()
            with mock.patch("kb.qmdd.info", return_value={"port": slow.port}), mock.patch.object(qmdd.lex, "__defaults__", (0.5,)):
                self.assertEqual(search._keyword(self.cfg, "词", "c", 5, None), ["命令行"])
            self.assertLess(time.monotonic() - t, 2.5)
        self.assertEqual(cmd.call_count, 3)
        self.assertLessEqual(qmdd.LEX_TIMEOUT, 5)


class BenchTest(unittest.TestCase):
    """第 6 条：性能脚本里有这几项，能跑完。"""

    def test_new_rows(self):
        with tempfile.TemporaryDirectory() as td:
            lib = bench.build(Path(td) / "kb", 120, seed=9)
            try:
                rows = {r["name"]: r for r in bench.measure(lib, samples=5)}
            finally:
                lib["store"]._db.close()
                T._loaded.clear()
                T._memory.clear()
        for name in ("改一篇之后的头部索引（同一个进程）", "存一条备忘", "入库查重（内容相近）", "只按标签列出 50 篇（只读排在前面的）",
                     "只按标签列出 50 篇（每篇都读，T81 之前）", "同步时判断全部没变（只比修改时间和大小）", "同步时判断全部没变（每篇读出来算哈希，T81 之前）"):
            self.assertIn(name, rows)
            self.assertGreaterEqual(rows[name]["seconds"], 0)


if __name__ == "__main__":
    unittest.main()
