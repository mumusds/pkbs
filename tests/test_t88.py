"""T88：第四轮审核之后修的问题。规格：docs/10 的 T88。按“并发和一致性 / 安全 / 命令行”分组。"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, convert, evalset, fetch, github, initkb, manage, pipeline, search, server, trash
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source
from kb.search import KBError, LockLost
from tests.support import KBCase
from tests.test_server import ServerCase

POSIX = os.name == "posix"
FAKE_KEY = "sk-" + "Zx9" * 8 + "Qw7"                  # 拼出来的假密钥
FAKE_PW = "Hunter" + "2Pass99"


def run_cli(*argv: str, stdin: str | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "argv", ["kb", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(sys, "stdin", io.StringIO(stdin or "")):
        try:
            code = cli.main()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
    return code, out.getvalue(), err.getvalue()


@unittest.skipUnless(POSIX, "要 fcntl")
class LockLostTest(KBCase):
    """让出写入锁之后拿不回来：整批停下，不在别人拿着锁的时候接着写。"""

    def test_batch_stops(self):
        app = server.App(self.cfg, self.store)
        for n in "abc":
            self.write(f"{n}.md", self.doc(f"文档 {n}", extra=n * 30))
        grabbed, let_go, converted = threading.Event(), threading.Event(), []

        def other_process():
            with manage.write_lock(self.cfg, "kb add（另一个终端）", wait=5):
                grabbed.set()
                let_go.wait(60)

        real = convert.convert_file

        def slow(path, *a, **k):                           # 转换时写入锁是让出去的：这时候另一个“进程”拿走，一直不放
            converted.append(path.name)
            if not grabbed.is_set():
                threading.Thread(target=other_process, daemon=True).start()
                grabbed.wait(5)
            return real(path, *a, **k)

        clock = {"t": 1e9}

        def now():
            clock["t"] += 400
            return clock["t"]
        fake = types.SimpleNamespace(time=now, monotonic=now, sleep=lambda s: None, strftime=__import__("time").strftime)     # 等锁用的是单调时钟（T91）
        try:
            with mock.patch.object(convert, "convert_file", slow), app.writing():
                with mock.patch.object(manage, "time", fake), self.assertRaises(LockLost) as cm:
                    app._run_add(str(self.inbox), {"no_llm": True, "allow_private": True, "category": "dev"})
        finally:
            let_go.set()
        self.assertEqual(len(converted), 1)                # 后面两个没有再碰
        self.assertEqual(self.store.list(), [])            # 也没有在别人拿着锁的时候往状态库里记“失败”
        self.assertIn("没能拿回来", str(cm.exception))
        self.assertEqual(cm.exception.code, 423)

    def test_keyed_lock_is_released_when_retake_fails(self):
        key = "src:t88"
        slot_holder = threading.Event()
        release = threading.Event()

        def holder():
            with pipeline.keyed_lock(key):
                slot_holder.set()
                release.wait(10)
        threading.Thread(target=holder, daemon=True).start()
        slot_holder.wait(5)

        def drop() -> None:
            release.set()                                  # 一让锁，对方就放掉按键的那把

        def retake() -> None:
            raise LockLost("拿不回来", 423)
        with pipeline.lock_hooks(drop, retake), self.assertRaises(LockLost):
            with pipeline.keyed_lock(key):
                self.fail("不该进来")
        got = []
        t = threading.Thread(target=lambda: [pipeline.keyed_lock(key).__enter__(), got.append(1)], daemon=True)
        t.start()
        t.join(5)
        self.assertEqual(got, [1])                         # 那把按键的锁没有被留在一个已经走掉的线程手里


@unittest.skipUnless(POSIX, "要 fcntl")
class ServeLockTest(KBCase):
    def test_second_serve_is_refused_before_touching_the_queue(self):
        held = manage.serve_lock(self.cfg.path("state").parent)
        self.assertTrue(hasattr(held, "close"))
        self.store.queue_add("job1", "add", "x.md", "x.md", "{}", "t")
        self.store.queue_next(sync=False)                  # 第一个服务正在做
        try:
            self.assertIsNone(manage.serve_lock(self.cfg.path("state").parent))
            with self.assertRaisesRegex(KBError, "已经有一个 kb serve"), contextlib.redirect_stdout(io.StringIO()):
                server.serve(self.cfg, self.store, "127.0.0.1", 0)
            status = [r["status"] for r in self.store.queue_recent(5)]
            self.assertEqual(status, ["running"])          # 没被第二个改回排队
        finally:
            held.close()
        again = manage.serve_lock(self.cfg.path("state").parent)
        self.assertTrue(hasattr(again, "close"))
        again.close()

    def test_restore_force_refuses_while_serving(self):
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        self.assertEqual(r["status"], "archived")
        b = backup.create(self.cfg, self.store, check=False)
        held = manage.serve_lock(self.cfg.path("state").parent)
        try:
            before = self.cfg.path("state").stat().st_ino
            with self.assertRaisesRegex(KBError, "kb serve 正在运行"):
                backup.restore(b["file"], str(self.root), force=True)
            self.assertEqual(self.cfg.path("state").stat().st_ino, before)
        finally:
            held.close()

    def test_restore_swaps_the_state_db_instead_of_overwriting(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        b = backup.create(self.cfg, self.store, check=False)
        state = self.cfg.path("state")
        old = sqlite3.connect(state)                       # 一个还开着旧库的连接
        old.execute("PRAGMA journal_mode=WAL")
        before = state.stat().st_ino
        backup.restore(b["file"], str(self.root), force=True)
        self.assertNotEqual(state.stat().st_ino, before)   # 换了一个新文件，旧连接留在旧文件上
        old.execute("CREATE TABLE IF NOT EXISTS junk (x)")
        old.execute("INSERT INTO junk VALUES (1)")
        old.commit()
        old.close()
        fresh = sqlite3.connect(state)
        self.assertEqual(fresh.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(fresh.execute("SELECT count(*) FROM sqlite_master WHERE name = 'junk'").fetchone()[0], 0)
        fresh.close()
        self.assertFalse(state.with_name(state.name + ".part").exists())


class TrashHalfwayTest(KBCase):
    def add(self, title: str):
        r = process_source(self.cfg, self.store, self.write(f"{title}.md", self.doc(title)), Options(no_llm=True, category="dev"))
        return r, self.root / r["path"]

    def test_put_cut_short_leaves_the_doc_in_place(self):
        r, doc = self.add("删到一半")
        with mock.patch.object(trash.shutil, "move", side_effect=OSError("断了")), self.assertRaises(OSError):
            trash.put(self.cfg, self.store, self.store.get(r["id"]), "archived")
        self.assertTrue(doc.is_file())                     # 文档还在原处，状态库也没动
        self.assertEqual(self.store.get(r["id"])["status"], "archived")
        out = manage.remove_item(self.cfg, self.store, r["id"])      # 再删一次是好的
        self.assertTrue(out["trashed"])
        self.assertIsNotNone(trash.get(self.cfg, r["id"]))
        trash.restore(self.cfg, self.store, r["id"])
        self.assertTrue(doc.is_file())

    def test_restore_cut_short_can_be_run_again(self):
        r, doc = self.add("放回到一半")
        manage.remove_item(self.cfg, self.store, r["id"])
        with mock.patch.object(self.store, "patch", side_effect=sqlite3.OperationalError("断了")), \
                self.assertRaises(sqlite3.OperationalError):
            trash.restore(self.cfg, self.store, r["id"])
        self.assertTrue(doc.is_file())
        self.assertIsNotNone(trash.get(self.cfg, r["id"]))           # 回收站里那份还在：还能再放一次
        out = trash.restore(self.cfg, self.store, r["id"])
        self.assertEqual(out["doc_path"], r["path"])                 # 接着用已经放回去的那份，不另起一个 -restored
        self.assertEqual(self.store.get(r["id"])["status"], "archived")
        self.assertEqual([p.name for p in doc.parent.iterdir() if "restored" in p.name], [])
        self.assertIsNone(trash.get(self.cfg, r["id"]))


class SmallConsistencyTest(ServerCase):
    def test_prefetched_page_is_protected_and_deleted_after_done(self):
        pf = self.root / ".kb" / "uploads" / "page-x.html"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text("<html></html>", encoding="utf-8")
        self.store.queue_add("job2", "add", "https://a.example/x", "x", json.dumps({"prefetched_file": str(pf)}), "writer")
        self.assertIn(str(pf), self.store.queue_sources())
        src = Path(server.__file__).read_text(encoding="utf-8")
        self.assertLess(src.index('save(results, len(results), "done")'), src.index("Path(pf).unlink(missing_ok=True)"))

    def test_idempotency_record_does_not_need_the_write_lock(self):
        with manage.write_lock(self.cfg, "别的进程", wait=1):          # 写入锁被占着
            body, replay = self.app.idempotent({"name": "writer"}, "/v1/x", "k-1", lambda: {"ok": 1})
        self.assertEqual((body, replay), ({"ok": 1}, False))
        self.assertEqual(self.app.idempotent({"name": "writer"}, "/v1/x", "k-1", lambda: {"ok": 2}), ({"ok": 1}, True))

    def test_quota_retry_day_is_recorded_after_requeue(self):
        from kb import usage
        self.store.upsert(id="aaaaaaaaaa", source_key="https://a.example/q", content_sha="", kind="web", status="failed",
                          error=usage.QUOTA_PREFIX + "今天用完了")
        with mock.patch("kb.webadmin.retry_item", side_effect=RuntimeError("断了")), self.assertRaises(RuntimeError):
            self.app.retry_quota()
        self.assertNotEqual(self.store.meta_get("quota_retry_day"), usage.day())     # 没排成：今天还会再试
        self.assertEqual(self.app.retry_quota(), 1)
        self.assertEqual(self.store.meta_get("quota_retry_day"), usage.day())

    def test_overlay_is_written_whole(self):
        self.cfg.save_overlay({"categories": {"x": {"description": "y"}}})
        self.assertEqual(json.loads(self.cfg.overlay_file.read_text(encoding="utf-8"))["categories"]["x"]["description"], "y")
        self.assertEqual([p.name for p in self.cfg.overlay_file.parent.iterdir() if p.name.endswith(".tmp")], [])


class SecurityTest(ServerCase):
    def test_zip_dressed_as_docx_is_refused(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("big.txt", "a" * 200000)
        cases = {"套娃.docx": {"a.zip": inner.getvalue()},
                 "带压缩包.docx": {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:document/>", "x/in.zip": inner.getvalue()}}
        for name, members in cases.items():
            p = self.root / name
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                for k, v in members.items():
                    z.writestr(k, v)
            with self.subTest(name=name), mock.patch.dict(sys.modules, {"markitdown": None}), self.assertRaises(convert.NotWord):
                convert.docx_to_markdown(p)
        self.assertEqual(pipeline.error_text(convert.NotWord("这不是 Word 文档")), "这不是 Word 文档")

    def test_url_secrets_do_not_reach_the_model_or_the_log(self):
        self.assertEqual(convert.bare_url(f"https://deploy:{FAKE_PW}@git.example.com:8443/wiki/page?access_token={FAKE_KEY}#x"),
                         "https://git.example.com:8443/wiki/page")
        self.assertEqual(convert.bare_url("不是网址"), "不是网址")
        url = f"https://deploy:{FAKE_PW}@git.example.com/wiki/page?access_token={FAKE_KEY}"
        html = ("<html><head><title>部署手册</title></head><body><article><h1>部署手册</h1>"
                + "<p>" + "用 python -m venv 建立虚拟环境，再用 pip 安装依赖，这是一段正文。" * 6 + "</p>" * 1 + "</article></body></html>").encode() * 1
        with mock.patch.object(pipeline.fetch, "fetch", side_effect=AssertionError("测试不许联网")):
            r = process_source(self.cfg, self.store, url, Options(prefetched=html * 1))
        self.assertIn(r["status"], ("archived", "review"), r)
        sent = json.dumps(self.llm.requests, ensure_ascii=False)
        self.assertIn("【来源】https://git.example.com/wiki/page", sent)
        self.assertNotIn(FAKE_KEY, sent)
        self.assertNotIn(FAKE_PW.lower(), sent.lower())
        src = Path(__file__).resolve().parent.parent / "kb" / "quick.py"
        self.assertIn("【网址】{convert.bare_url(url)}", src.read_text(encoding="utf-8"))

    def test_odd_spellings_of_a_path_are_still_private(self):
        r = self.upload("a.md", self.doc("后来标成私密的"), no_llm=True, category="dev")[1]["results"][0]
        rel = Path(r["path"]).relative_to(self.cfg["paths"]["library"]).as_posix()
        ready = self.cfg.path("ready") / rel
        ready.parent.mkdir(parents=True, exist_ok=True)
        ready.write_text((self.root / r["path"]).read_text(encoding="utf-8"), encoding="utf-8")      # 检索目录里的旧副本还没撤
        self.store.patch(r["id"], privacy="local")
        d, f = rel.split("/", 1)
        for spelling in (rel, f"./{rel}", f"{d}//{f}", f"{d}/./{f}", f"{d}/../{d}/{f}", f"qmd://x/{d}//{f}"):
            with self.subTest(spelling=spelling), self.assertRaises(KBError) as cm:
                search.read(self.cfg, self.store, spelling)
            self.assertEqual(cm.exception.code, 403, spelling)

    def test_restore_checks_where_the_manifest_puts_the_state_db(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        b = backup.create(self.cfg, self.store, check=False)
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            victim = tmp / "outside" / "important.txt"
            victim.parent.mkdir()
            victim.write_text("x", encoding="utf-8")
            (victim.parent / "important.txt-wal").write_text("w", encoding="utf-8")
            mode = victim.stat().st_mode
            for bad in (str(victim), "../outside/important.txt", "no/such/state.db"):
                evil = tmp / "evil.tar.gz"
                with tarfile.open(b["file"]) as src, tarfile.open(evil, "w:gz") as dst:
                    for m in src.getmembers():
                        data = src.extractfile(m).read() if m.isfile() else None
                        if m.name == "backup.json":
                            data = json.dumps({**json.loads(data), "state": bad}).encode()
                            m.size = len(data)
                        dst.addfile(m, io.BytesIO(data) if data is not None else None)
                with self.subTest(state=bad), self.assertRaisesRegex(KBError, "状态库的位置不对"):
                    backup.restore(str(evil), str(tmp / "t"))
                self.assertEqual(victim.stat().st_mode, mode)
                self.assertTrue((victim.parent / "important.txt-wal").exists())
                self.assertFalse((tmp / "t" / "kb.toml").exists())

    def test_error_text_drops_server_paths(self):
        e = RuntimeError(f"Failed to open file '{self.root}/.kb/uploads/writer/1e143121/c.pdf' as type pdf.")
        text = pipeline.error_text(e)
        self.assertNotIn(str(self.root), text)
        self.assertIn("'c.pdf'", text)
        self.assertEqual(pipeline.error_text(RuntimeError("HTTP 404: https://a.example/b/c.html 没有了")),
                         "RuntimeError: HTTP 404: https://a.example/b/c.html 没有了")          # 网址不动
        self.assertEqual(pipeline.error_text(ValueError("坏了 C:\\Users\\me\\kb\\x.md")), "ValueError: 坏了 x.md")

    def test_token_names_cannot_start_with_a_dot(self):
        for bad in ("..", ".", ".hidden"):
            with self.assertRaises(KBError):
                server.check_token_name(bad)
            self.assertEqual(self.call("POST", "/v1/admin/tokens", {"name": bad})[0], 400)
        self.assertEqual(server.check_token_name("my.phone"), "my.phone")

    def test_github_urls_with_dot_segments_are_not_repos(self):
        for url in ("https://github.com/o/r/tree/main/../../../../user/repos", "https://github.com/../user",
                    "https://github.com/o/../x", "https://github.com/o/r/tree/main/a/./b"):
            self.assertIsNone(github.parse_repo_url(url), url)
        self.assertEqual(github.parse_repo_url("https://github.com/o/r.js/tree/main/docs/v1.2"), ("o", "r.js", "main", "docs/v1.2"))

    def test_site_local_ipv6_is_internal(self):
        self.assertTrue(fetch._internal("fec0::1"))
        self.assertFalse(fetch._internal("2606:4700:4700::1111"))

    def test_mammoth_has_a_floor(self):
        text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(text.count('"markitdown[docx]>=0.1.0", "mammoth>=1.11.0"'), 3)


class CliTest(KBCase):
    def kb(self, *argv: str, stdin: str | None = None):
        return run_cli("--config", str(self.root / "kb.toml"), *argv, stdin=stdin)

    def test_no_terminal_gives_one_line(self):
        with mock.patch("getpass.getpass", side_effect=EOFError), mock.patch("builtins.input", side_effect=EOFError):
            code, _, err = self.kb("vault", "init")
        self.assertEqual(code, 1)
        self.assertIn("要在终端里输入", err)
        self.assertNotIn("Traceback", err)

    def test_wrong_value_types_in_kb_toml(self):
        base = (self.root / "kb.toml").read_text(encoding="utf-8")
        for extra, word in (('[backup]\nkeep = "x"\n', "[backup] 的 keep 要写成一个数字"),
                            ('[serve]\nport = "abc"\n', "[serve] 的 port 要写成一个数字"),
                            ('[privacy]\nscan = 1\n', "[privacy] 的 scan 要写成true 或 false"),
                            ('[tags]\nstop = "的"\n', "[tags] 的 stop 要写成一组值"),
                            ('[trash]\nkeep_days = true\n', "[trash] 的 keep_days 要写成一个数字")):
            f = self.root / "bad.toml"
            f.write_text(base + "\n" + extra, encoding="utf-8")
            with self.subTest(extra=extra), self.assertRaises(ConfigError) as cm:
                Config(f)
            self.assertIn(word, str(cm.exception))
        f.write_text(base + '\n[trash]\nkeep_days = 7\n[search]\nown = 1\n', encoding="utf-8")      # 整数写在小数的位置上可以
        self.assertEqual(Config(f)["trash"]["keep_days"], 7)

    def test_backup_out_is_relative_to_where_you_are(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            try:
                code, out, err = self.kb("backup", "--out", "here", "--no-verify")
            finally:
                os.chdir(old)
            self.assertEqual(code, 0, err)
            self.assertEqual(len(list((Path(tmp) / "here").glob("kb-backup-*.tar.gz"))), 1)
            self.assertFalse((self.root / "here").exists())

    def test_small_things(self):
        with self.assertRaisesRegex(KBError, "问题是空的"):
            evalset.add(self.cfg, self.store, "  ", ["abc"])
        with mock.patch("kb.__main__.shutil.which", return_value=None):
            code, _, err = self.kb("eval")
        self.assertEqual(code, 1)
        self.assertIn("找不到 qmd 命令", err)
        self.assertFalse(evalset.last_file(self.cfg).exists())
        self.assertEqual(self.kb("vault", "rm")[0], 1)
        for argv in (("recent", "-n", "-1"), ("status", "--limit", "0"), ("stats", "--days", "-1"), ("eval", "-n", "0")):
            code, _, err = self.kb(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("不能小于", err)
        self.assertIn("只修三样", cli.build_parser().format_help() + self.kb("doctor", "--help")[1])

    def test_read_past_the_end_and_edit_says_what_it_cut(self):
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        with mock.patch.object(search, "read", return_value={"start": 99999, "end": 56, "total": 56, "ref": r["id"]}):
            code, _, err = self.kb("read", r["id"] + ":99999")
        self.assertEqual(code, 1)
        self.assertIn("这篇只有 56 行", err)
        out = manage.edit_item(self.cfg, self.store, r["id"], title="长" * 300, tags=[f"标签{i}" for i in range(30)])
        self.assertIn("标题只留了前 80 个字", out["message"])
        self.assertIn("标签只留了前 10 个", out["message"])
        self.assertEqual(manage.edit_item(self.cfg, self.store, r["id"], title="短的")["message"], "已保存")

    def test_os_errors_in_chinese(self):
        with mock.patch.object(cli, "_run", side_effect=FileNotFoundError(2, "No such file or directory", "/x/y")):
            self.assertEqual(run_cli("status")[2].strip().splitlines()[-1], "[错误] 没有这个文件或目录：/x/y")
        with mock.patch.object(cli, "_run", side_effect=OSError(98, "Address already in use")):
            self.assertIn("端口已经被占用", run_cli("status")[2])

    def test_approve_and_move_wording(self):
        self.cfg.data["pipeline"]["min_chars"] = 10 ** 6
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        self.assertEqual(r["status"], "review")
        with self.assertRaisesRegex(KBError, "没有分类 'nope'"):
            manage.approve_item(self.cfg, self.store, r["id"], category="nope")
        with self.assertRaisesRegex(KBError, "kb approve <ID> --category"):
            manage.move_item(self.cfg, self.store, r["id"], "dev")


class InitTest(unittest.TestCase):
    def run_init(self, root: Path, **kw) -> tuple[int, str]:
        import argparse
        out = io.StringIO()
        ns = argparse.Namespace(**{"dir": str(root), "mirror": None, "client": None, "local_model": None, "local_url": "",
                                   "admin_token": None, "no_qmd": True, "quiet": False, **kw})
        with contextlib.redirect_stdout(out):
            code = initkb.run(ns)
        return code, out.getvalue()

    def test_client_dir_does_not_grow_a_hub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "c"
            self.assertEqual(self.run_init(root, client="http://hub:8765")[0], 0)
            (root / "AGENTS.md").unlink()
            code, out = self.run_init(root)
            self.assertEqual(code, 0)
            self.assertIn("是客户端", out)
            self.assertTrue((root / "AGENTS.md").is_file())
            self.assertFalse((root / "raw_mds").exists())
            self.assertFalse((root / "inbox").exists())

    def test_empty_client_or_mirror_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kw in ({"client": ""}, {"mirror": " "}):
                code, out = self.run_init(Path(tmp) / "x", **kw)
                self.assertEqual(code, 1)
                self.assertIn("后面要写地址", out)
            self.assertFalse((Path(tmp) / "x" / "kb.toml").exists())


class DocsAndTemplatesTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def test_skill_uses_kb_find(self):
        text = (self.ROOT / "kb" / "templates" / ".claude" / "skills" / "kb-contribute" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('kb find "<核心关键词>" -n 5', text)
        self.assertNotIn("qmd search", text)

    def test_doctor_looks_for_the_modules_that_do_the_work(self):
        text = (self.ROOT / "kb" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn('("markitdown", "mammoth"), "Word")', text)
        self.assertNotIn('("docx", "Word")', text + (self.ROOT / "scripts" / "acceptance.py").read_text(encoding="utf-8"))


class BadPdfTest(unittest.TestCase):
    def test_broken_pdf_says_so_in_chinese(self):
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("没装 pymupdf")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "坏的.pdf"
            p.write_bytes(b"this is not a pdf at all")
            with self.assertRaises(convert.BadFile) as cm:
                convert.pdf_to_markdown(p, None, 3)
        self.assertEqual(str(cm.exception), "PDF 打不开，文件可能坏了，或者不是 PDF")
        self.assertEqual(pipeline.error_text(cm.exception), "PDF 打不开，文件可能坏了，或者不是 PDF")
        self.assertTrue(issubclass(convert.NotWord, convert.BadFile))


class WebAndExtensionSourceTest(unittest.TestCase):
    """无头浏览器里不好验的几处：看源码。浏览器里验的在 tests/test_e2e.py 的 test_t88。"""
    ROOT = Path(__file__).resolve().parent.parent

    def read(self, rel: str) -> str:
        return (self.ROOT / rel).read_text(encoding="utf-8")

    def test_popup_cannot_submit_twice(self):
        text = self.read("extension/popup.js")
        self.assertIn("$('save').disabled = readOnly || busy;", text)
        self.assertIn("if (readOnly || busy) return;", text)
        self.assertIn("if (!res.added && !res.duplicate) $('form').hidden = false;", text)

    def test_vault_page_has_one_timer_per_row(self):
        text = self.read("extension/vaultpage.js")
        self.assertEqual(text.count("120000"), 1)
        self.assertIn("const fold = () => { clearTimeout(timer);", text)
        self.assertIn("ta.addEventListener('input', arm);", text)
        self.assertIn("浏览器没让复制", text)

    def test_options_error_is_chinese(self):
        self.assertNotIn("'申请权限失败：' + err.message", self.read("extension/options.js"))

    def test_web_keeps_the_page_when_there_is_unsaved_work(self):
        text = self.read("kb/web/app.js")
        self.assertIn("confirmBox('离开这一页？'", text)
        self.assertIn("sessionStorage.setItem('kb-after-login', location.hash)", text)
        self.assertIn("{ label: '名称', value: it.label, plain: true }", text)
        self.assertIn("menu.addEventListener('focusout', onOut)", text)
        self.assertIn("white-space: nowrap", self.read("design/tokens.css").split(".toast .linkbtn", 1)[1].split("}", 1)[0])
