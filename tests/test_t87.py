"""T87：第三轮审核之后修的问题。规格：docs/10 的 T87。这里是入库、存储和命令行的；网页和扩展的在 tests/e2e 里。"""
from __future__ import annotations

import contextlib
import io
import quopri
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, convert, fetch, manage, pipeline, refresh, trash
from kb.pipeline import Options, process_source, read_frontmatter, update_frontmatter
from kb.search import KBError
from tests.support import KBCase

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
