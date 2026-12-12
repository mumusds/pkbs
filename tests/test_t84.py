"""T84：全面代码审核之后修的问题。规格：docs/10 的 T84。按“私密不外露 / 服务端 / 命令行 / 入库”分组。"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, browse, convert, linklist, manage, mcp, pipeline, qmdd, quick, remind, search, sensitive, server
from kb import tags as tagmod
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

POSIX = os.name == "posix"
PW = "S3cr" + "etPass99"                      # 拼出来的假密码


class PrivateBothSidesTest(KBCase):
    """状态库写着私密、文档头部没写（恢复了旧备份、处理到一半断了）：各处都要当它是私密的。"""

    def setUp(self):
        super().setUp()
        self.a = process_source(self.cfg, self.store, self.write("a.md", self.doc("公开的一篇", "TAGS=k8s,部署工具,公开")), Options())
        self.b = process_source(self.cfg, self.store, self.write("b.md", self.doc("工资条", "TAGS=k8s,部署工具,工资")), Options())
        self.assertEqual((self.a["status"], self.b["status"]), ("archived", "archived"))
        self.store.patch(self.b["id"], privacy="local")           # 只改状态库这一边

    def test_private_ids(self):
        self.assertEqual(tagmod.private_ids(self.cfg, self.store), {self.b["id"]})
        self.assertEqual(self.store.private_ids(), {self.b["id"]})

    def test_tag_index_public_copy(self):
        idx = tagmod.load_index(self.cfg, self.store, fresh=True)
        self.assertIn("工资", {t.name for t in idx.public().tags.values()})          # 只看头部的话还在：这就是原来的漏洞
        pub = idx.public(self.store.private_ids())
        self.assertNotIn("工资", {t.name for t in pub.tags.values()})
        self.assertEqual({d.title for d in pub.docs.values()}, {"公开的一篇"})
        self.assertNotIn(self.b["id"], {str(h.get("id")) for h in pub.heads.values()})

    def test_prompt_examples_skip_it(self):
        idx = tagmod.load_index(self.cfg, self.store, fresh=True)
        hidden = self.store.private_ids()
        names = [n for n, _ in tagmod.candidates(self.cfg, idx, "工资 k8s", "工资", external=True, hidden=hidden)]
        self.assertNotIn("工资", names)

    def test_tag_scope(self):
        got = search.tag_scope(self.cfg, ["k8s"], store=self.store, private=False)
        self.assertEqual([h["title"] for h in got["docs"].values()], ["公开的一篇"])

    def test_find_drops_it(self):
        lib = self.cfg.path("library")
        rows = [{"file": "qmd://kb/" + Path(r["path"]).relative_to(self.cfg["paths"]["library"]).as_posix(), "title": r["title"], "score": 0.9,
                 "line": 3, "snippet": "x", "metadata": {"id": r["id"]}} for r in (self.a, self.b)]
        self.assertTrue(lib.is_dir())
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._keyword", return_value=rows):
            got = search.find(self.cfg, "venv", store=self.store, log=False, rescore=False)
        self.assertEqual([r["id"] for r in got["results"]], [self.a["id"]])

    def test_merge_and_remove_skip_it(self):
        dry = tagmod.merge(self.cfg, self.store, ["部署工具"], "运维", dry_run=True, private=False)
        self.assertEqual((dry["changed"], len(dry["files"])), (1, 1))
        self.assertNotIn("工资条", "".join(dry["files"]))
        self.assertEqual(tagmod.merge(self.cfg, self.store, ["部署工具"], "运维", dry_run=True)["changed"], 2)
        self.assertEqual(tagmod.remove(self.cfg, self.store, ["部署工具"], dry_run=True, private=False)["changed"], 1)
        with self.assertRaises(KBError):                              # 只在私密文档上的标签：对没有权限的人来说不存在
            tagmod.remove(self.cfg, self.store, ["工资"], dry_run=True, private=False)

    def test_links_listing(self):
        quick.save_links(self.cfg, self.store, [quick.Link("https://example.com/secret-page", "内部页面")], topic="内部")
        doc = next(i for i, h in tagmod.head_index(self.cfg, self.store, fresh=True).items() if h.get("source_type") == "link")
        self.assertEqual(len(browse.links(self.cfg, self.store)["items"]), 1)
        self.store.patch(doc, privacy="local")
        self.assertEqual(browse.links(self.cfg, self.store)["items"], [])
        self.assertEqual(len(browse.links(self.cfg, self.store, private=True)["items"]), 1)


class TaskViewTest(unittest.TestCase):
    def row(self, **kw):
        base = {"id": 1, "kind": "add", "label": "绝密工资条.md", "status": "done", "device": "phone", "created_at": 1.0, "finished_at": 2.0,
                "opts": "{}", "result": json.dumps({"results": [{"id": "abc123", "status": "archived", "title": "绝密工资条", "privacy": "local",
                                                                 "path": "raw_mds/x/绝密工资条.md", "source": "绝密工资条.md"}]})}
        return {**base, **kw}

    def test_private_task_hidden_from_admin_without_private(self):
        full = server.task_view(self.row())
        self.assertEqual(full["results"][0]["title"], "绝密工资条")
        cut = server.task_view(self.row(), False)
        self.assertNotIn("工资", json.dumps(cut, ensure_ascii=False))
        self.assertEqual(cut["results"], [{"id": "abc123", "status": "archived", "privacy": "local"}])
        running = server.task_view(self.row(result=None, opts=json.dumps({"private": True})), False)       # 还没做完的：看提交时的选项
        self.assertEqual(running["label"], "（私密内容）")
        plain = server.task_view(self.row(label="a.md", result=json.dumps({"results": [{"id": "a1", "title": "公开", "privacy": "external"}]})), False)
        self.assertEqual((plain["label"], plain["results"][0]["title"]), ("a.md", "公开"))


class ServerHardeningTest(ServerCase):
    def test_bad_numbers_are_400(self):
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._keyword", return_value=[]):
            self.assertEqual(self.call("POST", "/v1/find", {"query": "x", "n": float("inf")})[0], 400)
            self.assertEqual(self.call("POST", "/v1/find", {"query": "x", "n": [1]})[0], 400)
            self.assertEqual(self.call("POST", "/v1/find", {"query": "x", "days": 1e15})[0], 400)
        self.assertEqual(self.call("GET", "/v1/docs/%20")[0], 400)

    def test_reminder_time_is_checked(self):
        rid = self.call("POST", "/v1/reminders", {"text": "续费", "due": time.time() + 3600}, token="writer")[1]["id"]
        for body in ({"action": "snooze", "due": float("inf")}, {"action": "snooze", "due": float("nan")},
                     {"action": "edit", "due": 1e300}, {"action": "edit", "text": 5}):
            self.assertEqual(self.call("POST", f"/v1/reminders/{rid}", body, token="writer")[0], 400, body)
        self.assertEqual(self.call("POST", f"/v1/reminders/{rid}", {"action": "snooze", "minutes": 1e308}, token="writer")[0], 200)
        code, data, _ = self.call("GET", "/v1/reminders", token="writer")           # 列表还读得出来（以前库里进了 inf，这里的 JSON 就坏了）
        self.assertEqual(code, 200)
        self.assertLess(data["reminders"][0]["due_at"], 4102444800)

    def test_edit_rejects_wrong_types(self):
        iid = self.upload("a.md", self.doc(), no_llm=True, category="dev")[1]["results"][0]["id"]
        self.assertEqual(self.call("POST", f"/v1/items/{iid}/edit", {"category": ["x"]})[0], 400)
        self.assertEqual(self.call("POST", f"/v1/admin/items/{iid}/edit", {"title": 5})[0], 400)
        self.assertEqual(self.call("POST", "/v1/admin/items/bulk", {"ids": 5, "action": "remove"})[0], 400)

    def test_upload_result_has_no_server_path(self):
        res = self.upload("a.md", self.doc(), no_llm=True, category="dev")[1]["results"][0]
        self.assertEqual(res["source"], "a.md")
        item = self.call("GET", f"/v1/admin/items/{res['id']}")[1]
        self.assertNotIn(str(self.root), json.dumps(item, ensure_ascii=False))

    def test_access_log_cannot_be_forged(self):
        with self.assertLogs("kb.serve", "INFO") as cm:
            self.call("GET", "/x%0A12:00:00%20admin%20DELETE%20/v1/admin/items/abcd%20200")
            self.call("GET", "/v1/topics")
        self.assertTrue(all("\n" not in line for line in cm.output), cm.output)
        self.assertTrue(any("\\x0a" in line for line in cm.output), cm.output)

    def test_slow_headers_are_cut_off(self):
        self.app.scfg["request_timeout"] = 1
        srv = server.Server(("127.0.0.1", 0), server.make_handler(self.app), max_connections=4)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            s = socket.create_connection(srv.server_address, timeout=5)
            s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nX-A: ")
            closed, t0 = False, time.time()
            while time.time() - t0 < 8 and not closed:        # 每 0.4 秒喂一个字节：每一次读都没超时，以前能一直占着
                time.sleep(0.4)
                try:
                    s.sendall(b"a")
                    s.settimeout(0.05)
                    try:
                        closed = s.recv(1) == b""
                    except TimeoutError:
                        pass
                except OSError:
                    closed = True
            s.close()
            self.assertTrue(closed)
            self.assertLess(time.time() - t0, 6)
            self.assertEqual(srv.pending, {})
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mcp_params_must_be_object(self):
        got = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": [1, 2]}, None)
        self.assertEqual(got["error"]["code"], -32602)


class RemindUnitTest(KBCase):
    def test_act_rejects_bad_time(self):
        rid = remind.create(self.store, "续费", due=time.time() + 600)["id"]
        for due in (float("inf"), float("nan"), -5, 5e9):
            with self.assertRaises(KBError):
                remind.act(self.store, rid, "snooze", due=due)
        self.assertLess(self.store.reminder_get(rid)["due_at"], 4102444800)


class CliTest(KBCase):
    def run_cli(self, *argv, config=True):
        out, err = io.StringIO(), io.StringIO()
        args = ["kb", *(["--config", str(self.cfg.file)] if config else []), *argv]
        with mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch("kb.__main__.shutil.which", return_value=None):
            try:
                code = cli.main()
            except SystemExit as e:
                code = e.code
        return code or 0, out.getvalue(), err.getvalue()

    def test_broken_config_is_a_plain_message(self):
        toml = self.cfg.file
        good = toml.read_text(encoding="utf-8")
        toml.write_text(good + "\n[oops\n", encoding="utf-8")
        code, _, err = self.run_cli("status")
        self.assertEqual(code, 1)
        self.assertIn("写法有错", err)
        self.assertNotIn("Traceback", err)
        toml.write_text("paths = 3\n" + good, encoding="utf-8")
        self.assertIn("应该是一节", self.run_cli("status")[2])
        toml.write_text(good, encoding="utf-8")
        with self.assertRaises(ConfigError):
            Config(self.root)                                         # 指到了目录
        with self.assertRaises(ConfigError):
            Config(self.root / "nope.toml")

    def test_broken_pipe_and_os_errors(self):
        with mock.patch("kb.__main__._run", side_effect=BrokenPipeError):
            self.assertEqual(self.run_cli("status")[0], 141)
        with mock.patch("kb.__main__._run", side_effect=FileExistsError(17, "File exists", "/x/y")):
            code, _, err = self.run_cli("status")
        self.assertEqual((code, err.strip().splitlines()[-1]), (1, "[错误] File exists：/x/y"))       # 前面可能混进别的测试留下的警告
        a_file = self.inbox / "f.txt"
        a_file.write_text("x", encoding="utf-8")
        code, out, err = self.run_cli("init", str(a_file), "--no-qmd", config=False)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", out + err)

    def test_number_options_are_checked(self):
        for argv in (["backup", "--keep", "-1"], ["watch", "x", "--interval", "0"], ["trash", "empty", "--older-than", "-3"]):
            code, _, err = self.run_cli(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("不能小于", err)
        rid = remind.create(self.store, "续费", due=time.time() + 600)["id"]
        code, _, err = self.run_cli("remind", "--done", rid, "--delete", rid)
        self.assertEqual(code, 1)
        self.assertIn("一次只能用一个", err)
        self.assertIsNotNone(self.store.reminder_get(rid))

    def test_sync_without_key_sends_nothing(self):
        seen = []

        def fake_run(cmd, **kw):
            seen.append(cmd)
            return mock.Mock(returncode=0)
        with mock.patch("kb.llm.key_missing", return_value=True), mock.patch("kb.__main__.subprocess.run", fake_run):
            code, out, _ = self.run_cli("sync")
        self.assertIn("没有外部模型的密钥", out)
        self.assertIn("内容没有发给任何接口", out)
        cmd = seen[0]
        self.assertEqual(cmd[cmd.index("--max-calls") + 1], "0")          # 流程卡工具一次外部模型都不调

    def test_tag_listing_needs_no_qmd(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc("一篇", "TAGS=k8s")), Options())
        with mock.patch("kb.search.shutil.which", return_value=None):
            got = search.find(self.cfg, "", tag="k8s", store=self.store, log=False)
            self.assertEqual(got["mode"], "tag")
            with self.assertRaises(KBError):
                search.find(self.cfg, "venv", store=self.store, log=False)

    def test_trash_listing_takes_no_lock(self):
        with manage.write_lock(self.cfg, "别的命令"):
            code, out, _ = self.run_cli("trash")
        self.assertEqual((code, out.strip()), (0, "回收站是空的。"))


class RestoreTest(KBCase):
    def make(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        (self.root / "AGENTS.md").write_text("知识库里的那份", encoding="utf-8")
        return backup.create(self.cfg, self.store, out=str(self.inbox / "bk"))["file"]

    def test_refuses_to_overwrite_unrelated_files(self):
        arc = self.make()
        target = self.inbox / "proj"
        target.mkdir()
        (target / "AGENTS.md").write_text("我自己的", encoding="utf-8")
        with self.assertRaises(KBError) as cm:
            backup.restore(arc, str(target))
        self.assertIn("AGENTS.md", str(cm.exception))
        self.assertEqual((target / "AGENTS.md").read_text(encoding="utf-8"), "我自己的")
        self.assertEqual(sorted(p.name for p in target.iterdir()), ["AGENTS.md"])      # 一个文件都没写
        self.assertGreater(backup.restore(arc, str(target), force=True)["files"], 3)
        with self.assertRaises(KBError):
            backup.restore(arc, str(self.write("plain.txt", "x")))                     # 目标是个文件

    def test_force_verifies_first(self):
        arc = Path(self.make())
        bad = self.inbox / "bad.tar.gz"
        bad.write_bytes(arc.read_bytes()[: arc.stat().st_size // 2])
        before = self.cfg.file.read_bytes()
        with self.assertRaises(KBError) as cm:
            backup.restore(str(bad), str(self.root), force=True)
        self.assertIn("验证没过", str(cm.exception))
        self.assertEqual(self.cfg.file.read_bytes(), before)
        self.assertTrue(self.cfg.path("state").is_file())

    @unittest.skipUnless(POSIX, "符号链接")
    def test_symlinked_data_dir_is_reported(self):
        self.make()
        lib = self.cfg.path("library")
        moved = self.inbox / "elsewhere"
        lib.rename(moved)
        lib.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(KBError) as cm:
            backup.create(self.cfg, self.store, out=str(self.inbox / "bk2"))
        self.assertIn("符号链接", str(cm.exception))


class IngestTest(KBCase):
    def test_hash_routes_are_different_pages(self):
        a, b = convert.canonical_url("https://x.github.io/docs/#/guide"), convert.canonical_url("https://x.github.io/docs/#/api")
        self.assertNotEqual(a, b)
        self.assertTrue(a.endswith("#/guide"))
        self.assertEqual(convert.canonical_url("https://a.example/p#section-2"), "https://a.example/p")
        self.assertTrue(convert.canonical_url("https://a.example/#!/x").endswith("#!/x"))

    def test_utf16_text(self):
        self.assertEqual(convert.decode_bytes("你好，记事本".encode("utf-16")), "你好，记事本")
        self.assertEqual(convert.decode_bytes(b"\xfe\xff" + "大端".encode("utf-16-be")), "大端")

    def test_mhtml_takes_the_html_part(self):
        raw = (b"From: <Saved by Blink>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/related; type=\"text/html\"; boundary=\"B\"\r\n\r\n"
               b"--B\r\nContent-Type: text/html; charset=\"utf-8\"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
               b"<html><body><h1>=E6=A0=87=E9=A2=98</h1></body></html>\r\n--B--\r\n")
        self.assertIn("<h1>标题</h1>", convert.from_mhtml(raw).decode("utf-8"))
        self.assertEqual(convert.from_mhtml(b"<html>plain</html>"), b"<html>plain</html>")

    def test_non_utf8_old_doc_does_not_break_ingest(self):
        first = process_source(self.cfg, self.store, self.write("a.md", self.doc("旧的一篇")), Options())
        (self.root / first["path"]).write_bytes("---\nid: x\n---\n\n旧文档，GBK 编码".encode("gbk"))
        self.store.set_fields(first["id"], simhash=None)
        second = process_source(self.cfg, self.store, self.write("b.md", self.doc("新的一篇", "完全不同的内容，讲的是搬家。" * 20)), Options())
        self.assertEqual(second["status"], "archived", second)

    def test_weird_model_numbers(self):
        self.llm.reply = None
        with mock.patch("kb.llm.LLM.chat_json", return_value={"category": "dev", "confidence": float("nan"), "quality": float("inf"),
                                                              "title": "怪数字", "summary": "x", "tags": []}):
            res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        self.assertEqual(res["status"], "review", res)                 # NaN 当成没有把握，不是直接入库，也不是失败

    def test_keep_on_fail_covers_held_drafts(self):
        self.assertIn("blocked_sensitive", pipeline.KEEP_ON_FAIL)

    def test_cli_passwords_are_caught(self):
        hits = lambda t: [f.kind for f in sensitive.scan(t)]      # noqa: E731
        for text in (f"curl -u admin:{PW} https://x.example/api", f"mysql -uroot -p{PW} db", f"sshpass -p '{PW}' ssh a@b",
                     f"redis-cli -h h -a {PW} ping", "Authorization: Basic " + "YWRtaW46" + "UzNjcmV0UGFzczk5",
                     "AccountName=x;AccountKey=" + "Ab1+" * 11 + "==;"):
            self.assertEqual(hits(text), ["password"], text)
        for text in ("mysql -u root -p mydb", "mysql -proot --port 3306", "curl -u user:<password> https://x", "curl -X POST https://a/b",
                     "redis-cli -a $REDIS_PASSWORD ping"):
            self.assertEqual(hits(text), [], text)
        self.assertNotIn(PW, sensitive.redact(f"curl -u admin:{PW} https://x.example/api")[0])
        t0 = time.time()
        sensitive.scan("mysql " * 100000)
        self.assertLess(time.time() - t0, 8)

    def test_windows_url_shortcut(self):
        p = self.inbox / "某个网站.url"
        p.write_text("[InternetShortcut]\r\nURL=https://example.com/page\r\nIconIndex=0\r\n", encoding="utf-8")
        got = linklist.parse(p)
        self.assertEqual([(e.url, e.note) for e in got.entries], [("https://example.com/page", "")])

    def test_unreadable_doc_keeps_the_fast_path(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        bad = self.cfg.path("library") / "dev" / "gbk.md"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_bytes("不是 UTF-8".encode("gbk"))
        tagmod.load_index(self.cfg, self.store, fresh=True)
        files = tagmod._read_cache(self.cfg)
        self.assertIn("dev/gbk.md", files)                              # 记了一项，篇数对得上
        self.assertFalse(files["dev/gbk.md"]["tagged"])
        self.assertTrue(tagmod._unchanged(files, list(tagmod._walk_md(self.cfg.path("library")))))

    def test_daemon_timeout_is_not_treated_as_absent(self):
        with mock.patch("kb.qmdd.info", return_value={"port": 9}), mock.patch("urllib.request.urlopen", side_effect=TimeoutError):
            with self.assertRaises(KBError) as cm:
                qmdd.query(self.cfg, "x", "kb", 5, None, rerank=False, timeout=3)
            self.assertEqual(cm.exception.code, 504)
            self.assertIsNone(qmdd.lex(self.cfg, "x", "kb", 5, None))   # 只问关键词的：照旧退回命令行


if __name__ == "__main__":
    unittest.main()
