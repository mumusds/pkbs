"""T87：第三轮审核之后修的问题。规格：docs/10 的 T87。这里是入库、存储和命令行的；网页和扩展的在 tests/e2e 里。"""
from __future__ import annotations

import contextlib
import io
import json
import socket
import quopri
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, convert, fetch, manage, pipeline, qmdd, refresh, remind, server, trash
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source, read_frontmatter, update_frontmatter
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

URL = "https://wiki.example.com/ops"
PARA = "<p>" + "用 python -m venv 建立虚拟环境，再用 pip 安装依赖，这是一段正文。" * 6 + "</p>"
SECRET = "<p>pass" + "word: Xk9m" + "Q2vL8pTz</p>"            # 拼出来的假密码


def page(extra: str = "") -> bytes:
    return ("<html><head><title>内部维基</title></head><body><article><h1>内部维基</h1>" + PARA * 6 + extra
            + "</article></body></html>").encode()


class Base(KBCase):
    def setUp(self):
        super().setUp()
        self.cat = next(c for c in self.cfg.categories if not c.startswith("_") and not self.cfg.local_only(c))
        nofetch = mock.patch.object(pipeline.fetch, "fetch", side_effect=AssertionError("测试不许联网"))
        nofetch.start()
        self.addCleanup(nofetch.stop)

    def add(self, data: bytes | None = None, **kw):
        return process_source(self.cfg, self.store, URL, Options(prefetched=data or page(), no_llm=True, category=self.cat, **kw))


class RefreshPrecheckTest(Base):
    """定期检查的敏感预检：私密文档、关了扫描的库，入库时本来就不扫，预检也不该挡。"""

    def check(self, r):
        more = page(SECRET + "<p>" + "新增的一段说明文字，讲了很多新的内容。" * 8 + "</p>")
        called = []
        with mock.patch.object(refresh.fetch, "fetch", return_value=(more, URL, "text/html; charset=utf-8", "direct")), \
                mock.patch.object(refresh, "process_source", side_effect=lambda *a, **k: (called.append(1), {"status": "archived"})[1]):
            return refresh.check_one(self.cfg, self.store, self.store.get(r["id"])), called

    def test_private_doc_is_refreshed(self):
        res, called = self.check(self.add(private=True))
        self.assertEqual((res["result"], bool(called)), ("updated", True), res)

    def test_scan_off_is_refreshed(self):
        self.cfg.data["privacy"]["scan"] = False
        res, called = self.check(self.add())
        self.assertEqual((res["result"], bool(called)), ("updated", True), res)

    def test_public_doc_is_still_held_back(self):
        res, called = self.check(self.add())
        self.assertEqual((res["result"], called), ("failed", []), res)
        self.assertIn("疑似敏感信息", res["message"])


class GoneDocTest(Base):
    """“已失效”的文档：原仓库没了，库里这份是唯一的副本。"""

    def gone(self):
        r = self.add()
        self.store.patch(r["id"], status="gone", error="HTTP 404")
        return r, self.cfg.root / r["path"]

    def test_delete_goes_to_trash_and_comes_back(self):
        r, doc = self.gone()
        out = manage.remove_item(self.cfg, self.store, r["id"])
        self.assertTrue(out["trashed"])
        self.assertFalse(doc.exists())
        self.assertIsNotNone(trash.get(self.cfg, r["id"]))
        trash.restore(self.cfg, self.store, r["id"])
        self.assertTrue(doc.is_file())
        self.assertEqual(self.store.get(r["id"])["status"], "archived")

    def test_failed_refetch_leaves_the_row(self):
        for exc, status in ((fetch.FetchGone("HTTP 404"), "gone"), (fetch.FetchBlocked("HTTP 403"), "failed"), (OSError("断网"), None)):
            with self.subTest(exc=exc):
                r, doc = self.gone()
                with mock.patch.object(pipeline.fetch, "fetch", side_effect=exc), contextlib.suppress(OSError):
                    res = process_source(self.cfg, self.store, URL, Options(no_llm=True, category=self.cat))
                    self.assertEqual(res["status"], status)
                row = self.store.get(r["id"])
                self.assertEqual((row["status"], row["doc_path"], row["category"]), ("gone", r["path"], self.cat))
                self.assertTrue(doc.is_file())
                manage.remove_item(self.cfg, self.store, r["id"], purge=True)

    def test_keeps_doc(self):
        self.assertTrue(pipeline.keeps_doc({"status": "gone", "doc_path": "a.md"}))
        self.assertFalse(pipeline.keeps_doc({"status": "gone", "doc_path": None}))
        self.assertFalse(pipeline.keeps_doc({"status": "failed", "doc_path": None}))
        self.assertFalse(pipeline.keeps_doc(None))


class HeldExcerptTest(Base):
    """被拦下的网页节选选了“不外发”而没有本地模型：停在“私密未处理”，以后还能重试。"""

    def test_retry_finds_the_saved_text(self):
        r = self.add(page(SECRET), excerpt=True)
        self.assertEqual(r["status"], "blocked_sensitive")
        res = manage.release_item(self.cfg, self.store, r["id"], "local")
        self.assertEqual(res["status"], "blocked_private")
        row = self.store.get(r["id"])
        self.assertIn(pipeline.EXCERPT_MARK, row["source_key"])
        self.assertEqual((row["privacy"], row["doc_path"], len(row["content_sha"])), ("local", None, 64))
        again = process_source(self.cfg, self.store, row["source_key"], Options(private=True, force=True))      # kb retry、网页上的“重新处理”做的事
        self.assertEqual(again["status"], "blocked_private")
        self.assertEqual(len(self.store.get(r["id"])["content_sha"]), 64)                  # 再搁置一次，指纹还在
        done = process_source(self.cfg, self.store, row["source_key"], Options(private=True, force=True, no_llm=True, category=self.cat))
        self.assertEqual(done["status"], "archived", done)
        head, body = read_frontmatter(self.cfg.root / done["path"])
        self.assertEqual(head.get("privacy"), "local")
        self.assertIn("虚拟环境", body)

    def test_without_saved_text_it_says_so(self):
        with self.assertRaisesRegex(RuntimeError, "保存时的内容已经不在了"):
            pipeline.source_key(URL + "#sel-0123456789", Options())
        self.assertIsNone(pipeline._saved_excerpt(self.cfg, self.store, URL + "#sel-0123456789", Options()).prefetched)


class HeadPrivacyTest(Base):
    """头部标了私密、状态库没标（手工改的、标到一半断了）：改分类、确认入库时不能悄悄降成公开。"""

    def test_move_keeps_it_private(self):
        r = self.add()
        update_frontmatter(self.cfg.root / r["path"], {"privacy": "local"})
        other = next(c for c in self.cfg.categories if c != self.cat and not c.startswith("_"))
        m = manage.move_item(self.cfg, self.store, r["id"], other)
        self.assertEqual(read_frontmatter(self.cfg.root / m["path"])[0].get("privacy"), "local")
        self.assertEqual(self.store.get(r["id"])["privacy"], "local")
        m = manage.move_item(self.cfg, self.store, r["id"], self.cat, make_public=True)      # 明说要公开才放宽
        self.assertEqual(read_frontmatter(self.cfg.root / m["path"])[0].get("privacy"), "external")

    def test_same_category_still_syncs_the_row(self):
        r = self.add()
        update_frontmatter(self.cfg.root / r["path"], {"privacy": "local"})
        manage.move_item(self.cfg, self.store, r["id"], self.cat)
        self.assertEqual(self.store.get(r["id"])["privacy"], "local")

    def test_approve_keeps_it_private(self):
        self.cfg.data["pipeline"]["min_chars"] = 10 ** 6
        r = self.add()
        self.assertEqual(r["status"], "review")
        update_frontmatter(self.cfg.root / r["path"], {"privacy": "local"})
        a = manage.approve_item(self.cfg, self.store, r["id"])
        self.assertEqual(read_frontmatter(self.cfg.root / a["path"])[0].get("privacy"), "local")
        self.assertEqual(self.store.get(r["id"])["privacy"], "local")


class MhtmlTest(unittest.TestCase):
    def mht(self, charset: str, declared: str) -> bytes:
        html = (f'<html><head><meta http-equiv="Content-Type" content="text/html; charset={declared}"><title>Café</title></head>'
                "<body><article><h1>Résumé déjà vu</h1><p>" + "Les élèves étudient à l'école française près du café. " * 12 + "</p></article></body></html>")
        body = quopri.encodestring(html.encode(charset)).decode("ascii")
        return ('From: <Saved by Blink>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/related; type="text/html"; boundary="----B"\r\n\r\n'
                f'------B\r\nContent-Type: text/html; charset="{charset}"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n'
                + body + "\r\n------B--\r\n").encode("ascii")

    def test_single_byte_charset_is_not_decoded_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.mhtml", "b.mht"):                       # .mht 也认
                p = Path(tmp) / name
                p.write_bytes(self.mht("windows-1252", "windows-1252"))
                md = convert.convert_file(p).markdown
                self.assertIn("Résumé déjà vu", md)
                self.assertIn("élèves étudient à l'école française", md)

    def test_bom_wins_over_meta(self):
        self.assertEqual(convert.decode_bytes(b"\xef\xbb\xbf" + '<meta charset="gbk">你好'.encode("utf-8")), '<meta charset="gbk">你好')


class RestoreClashTest(Base):
    def test_file_where_backup_has_a_directory(self):
        self.add()
        b = backup.create(self.cfg, self.store, check=False)
        for force in (False, True):
            with self.subTest(force=force), tempfile.TemporaryDirectory() as tmp:
                tgt = Path(tmp).resolve() / "t"
                tgt.mkdir()
                (tgt / self.cfg.path("library").name).write_text("我是一个文件", encoding="utf-8")
                with self.assertRaises(KBError) as cm:
                    backup.restore(b["file"], str(tgt), force=force)
                self.assertIn("没有写入任何文件", str(cm.exception))
                self.assertEqual(sorted(p.name for p in tgt.iterdir()), [self.cfg.path("library").name])      # 一个文件都没写


class ScopeWordsTest(KBCase):
    def run_cli(self, *argv: str) -> str:
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.root / "kb.toml"), *argv]), contextlib.redirect_stdout(out):
            cli.main()
        return out.getvalue()

    def test_token_scope_is_shown_in_chinese(self):
        self.assertIn("权限：读写", self.run_cli("token", "add", "phone", "--scope", "write"))
        self.run_cli("token", "add", "tv", "--scope", "read")
        listing = self.run_cli("token", "list")
        self.assertRegex(listing, r"phone\s+读写")
        self.assertRegex(listing, r"tv\s+只读")
        self.assertNotIn("write", listing)


class ExtensionSourceTest(unittest.TestCase):
    """扩展 0.3.8 里没法在无头浏览器里验的几处：看源码。"""
    EXT = Path(__file__).resolve().parent.parent / "extension"

    def test_permission_pattern_has_no_port(self):
        js = (self.EXT / "options.js").read_text(encoding="utf-8")
        self.assertIn("x.protocol + '//' + x.hostname + '/*'", js)
        self.assertNotIn("origin + '/*'", js)                      # 带端口的源：Firefox 的匹配模式不认
        self.assertIn("await chrome.permissions.remove({ origins })", js)      # 没连上：刚申请的交回去

    def test_image_menu_without_a_tab(self):
        js = (self.EXT / "background.js").read_text(encoding="utf-8")
        self.assertIn("if (tab && tab.id != null) got = await inject(tab.id, KB.grabImage", js)
        self.assertIn("'图片', tab && tab.id,", js)

    def test_popup_hands_the_address_over(self):
        js = (self.EXT / "popup.js").read_text(encoding="utf-8")
        self.assertIn("保存时只把地址交给中心机，由它自己去取内容。', 'info'); }", js)


class ServerPrivacyTest(ServerCase):
    """服务端：没有私密权限的那一方看不到、动不了私密的东西。"""

    def setUp(self):
        super().setUp()
        tok, sha = server.new_token()
        self.store.token_add("boss", sha, "admin", False)             # 管理权限、没有私密权限
        self.tokens["boss"] = tok
        tok, sha = server.new_token()
        self.store.token_add("owner", sha, "write", True)             # 读写、有私密权限
        self.tokens["owner"] = tok

    def test_related_can_be_told_to_leave_private_out(self):
        seen = []
        with mock.patch("kb.related.related", side_effect=lambda cfg, store, ref, n=5, private=False: seen.append(private) or []):
            for query, token in (("", "owner"), ("?private=0", "owner"), ("?private=1", "owner"), ("?private=1", "writer")):
                self.assertEqual(self.call("GET", "/v1/items/abcdef0123/related" + query, token=token)[0], 200)
        self.assertEqual(seen, [True, False, True, False])             # 不带参数照令牌的权限；带了 0 就不含；没有权限带 1 也没用

    def test_mcp_and_cli_say_what_they_want(self):
        from kb import mcp
        src = Path(mcp.__file__).read_text(encoding="utf-8")
        self.assertIn('query={"n": n, "private": "1" if private else "0"}', src)
        self.assertIn('query={"n": args.n, "private": "1" if args.private else "0"}', Path(cli.__file__).read_text(encoding="utf-8"))

    def head_private(self):
        r = self.upload("a.md", self.doc("体检报告"), no_llm=True, category="dev")[1]["results"][0]
        update_frontmatter(self.root / r["path"], {"privacy": "local"})        # 只改头部这一边
        from kb import tags as T
        T.load_index(self.cfg, self.store, fresh=True)
        return r

    def test_head_only_private_doc_in_admin(self):
        r = self.head_private()
        listing = self.call("GET", "/v1/admin/items", token="boss")[1]
        self.assertNotIn("体检报告", json.dumps(listing, ensure_ascii=False))
        self.assertIn("体检报告", json.dumps(self.call("GET", "/v1/admin/items")[1], ensure_ascii=False))
        self.assertEqual(self.call("GET", f"/v1/admin/items/{r['id']}", token="boss")[0], 403)
        self.assertEqual(self.call("POST", f"/v1/admin/items/{r['id']}/edit", {"title": "改掉"}, token="boss")[0], 403)
        self.assertEqual(self.call("POST", f"/v1/admin/items/{r['id']}/move", {"category": "deploy"}, token="boss")[0], 403)
        with mock.patch("kb.manage.reindex", return_value=True):
            code, _, _ = self.call("POST", f"/v1/items/{r['id']}/edit", {"category": "deploy"}, token="owner")
        self.assertEqual(code, 200)
        row = self.store.get(r["id"])
        self.assertEqual((row["category"], row["privacy"]), ("deploy", "local"))
        self.assertEqual(read_frontmatter(self.root / row["doc_path"])[0].get("privacy"), "local")

    def test_task_view_hides_local_only_and_parked(self):
        self.cfg.data["categories"]["personal"]["local_only"] = True
        row = {"id": "j1", "kind": "add", "label": "工资单-张三.md", "status": "queued", "device": "owner", "created_at": 1, "finished_at": None,
               "opts": json.dumps({"category": "personal"}), "result": ""}
        self.assertEqual(server.task_view(row, False, self.cfg)["label"], "（私密内容）")
        self.assertEqual(server.task_view(row, True, self.cfg)["label"], "工资单-张三.md")
        self.assertEqual(server.task_view({**row, "opts": json.dumps({"category": "dev"})}, False, self.cfg)["label"], "工资单-张三.md")
        done = {**row, "opts": "{}", "status": "done",
                "result": json.dumps({"results": [{"id": "ab", "source": "工资单-张三.md", "status": "blocked_private"}]})}
        view = server.task_view(done, False, self.cfg)
        self.assertEqual((view["label"], view["results"]), ("（私密内容）", [{"id": "ab", "status": "blocked_private"}]))

    def test_status_has_no_server_path(self):
        self.cfg.data["pipeline"]["min_chars"] = 10 ** 6
        r = self.upload("b.md", self.doc(), no_llm=True, category="dev")[1]["results"][0]
        self.assertEqual(r["status"], "review")
        data = self.call("GET", "/v1/status", token="writer")[1]
        self.assertEqual([p["source_key"] for p in data["pending"]], ["file:b.md"])
        self.assertNotIn(str(self.root), json.dumps(data, ensure_ascii=False))


class ServerInputTest(ServerCase):
    def test_no_500_on_odd_input(self):
        big = b'{"pipeline": {"min_quality": 1e999}}'
        for body in (big, b'{"trash": {"keep_days": 1e999}}'):
            code = self.raw("PUT", "/v1/admin/settings", body)
            self.assertEqual(code, 400, body)
        self.assertEqual(self.call("GET", "/v1/admin/items?offset=" + "9" * 23)[0], 200)
        self.assertEqual(self.call("GET", "/v1/docs/%00", token="reader")[0], 404)
        self.assertEqual(self.call("GET", "/v1/docs/" + "a" * 5000, token="reader")[0], 404)

    def raw(self, method: str, path: str, body: bytes) -> int:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(self.base + path, data=body, method=method,
                                     headers={"Authorization": "Bearer " + self.tokens["admin"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_broken_request_target_gets_400(self):
        host, port = self.base.removeprefix("http://").split(":")
        with self.assertNoLogs("kb.serve", "ERROR"), socket.create_connection((host, int(port)), timeout=10) as s:
            s.sendall(b"GET http://[::1/v1/health HTTP/1.1\r\nHost: x\r\n\r\n")
            got = b""
            while chunk := s.recv(4096):                           # 头和正文可能分两次到：读到对方关连接
                got += chunk
            got = got.decode("utf-8", "replace")
        self.assertTrue(got.startswith("HTTP/1.1 400"), got[:80])
        self.assertIn("bad_request", got)


class CliEdgesTest(KBCase):
    def test_warm_survives_a_timeout(self):
        with mock.patch.object(qmdd, "query", side_effect=KBError("检索超时了（等了 120 秒）", 504)), \
                mock.patch.object(qmdd, "measure_rerank") as measure:
            qmdd.warm(self.cfg)                                        # 不抛
        measure.assert_not_called()

    def test_remind_dates_off_the_calendar(self):
        for text in ("0000-01-01 9点 x", "9999-12-31 晚上12点 x"):
            with self.assertRaises(KBError):
                remind.create(self.store, text)

    def test_port_range(self):
        import argparse
        self.assertEqual((cli._port("0"), cli._port("65535")), (0, 65535))
        for bad in ("99999", "-1", "abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                cli._port(bad)

    def test_config_that_is_not_utf8_or_has_flat_categories(self):
        f = self.root / "bad.toml"
        f.write_bytes('[categories.dev]\ndescription = "编程"\n'.encode("gbk"))
        with self.assertRaisesRegex(ConfigError, "不是 UTF-8"):
            Config(f)
        f.write_text('[categories]\ndev = "编程"\n', encoding="utf-8")
        with self.assertRaisesRegex(ConfigError, r"\[categories\.dev\]"):
            Config(f)

    def test_restore_force_over_a_config_without_categories(self):
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(no_llm=True, category="dev"))
        self.assertEqual(r["status"], "archived")
        b = backup.create(self.cfg, self.store, check=False)
        with tempfile.TemporaryDirectory() as tmp:
            tgt = Path(tmp).resolve() / "t"
            tgt.mkdir()
            (tgt / "kb.toml").write_text("# 空的\n", encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["kb", "restore", b["file"], str(tgt), "--force", "--no-index"]), contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(), 0)
            self.assertIn("已恢复", out.getvalue())
            self.assertIn("[categories.dev]", (tgt / "kb.toml").read_text(encoding="utf-8"))
