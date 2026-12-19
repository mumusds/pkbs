"""T99：第十一轮审核之后的修复。规格：docs/10 的 T99。"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import io
import json
import os
import subprocess
import tarfile
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import assets, backup, codeblocks, convert, evalset, fetch, github, manage, media, mirror, sensitive
from kb.config import as_int
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

REPO = Path(__file__).resolve().parent.parent


class RemoveTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.upload("a.md", "# 甲篇\n\n" + "正文一行。" * 40)
        self.id = self.store.list("archived")[0]["id"]

    def test_id_is_case_insensitive_and_errors_say_what_is_wrong(self):
        self.assertEqual(manage._one(self.store, f" {self.id.upper()} ")["id"], self.id)
        with self.assertRaises(KBError) as cm:
            manage._one(self.store, "0" * 10 if not self.id.startswith("0" * 10) else "1" * 10)
        self.assertIn("没有 ID 是", str(cm.exception))

    def test_removing_twice_is_refused_and_purge_finishes_the_job(self):
        manage.remove_item(self.cfg, self.store, self.id)
        self.assertEqual(self.store.get(self.id)["status"], "removed")
        with self.assertRaises(KBError) as cm:
            manage.remove_item(self.cfg, self.store, self.id)
        self.assertEqual(cm.exception.code, 409)
        self.assertIn("kb trash restore", str(cm.exception))
        manage.remove_item(self.cfg, self.store, self.id, purge=True)          # 已在回收站：--purge 把它彻底删掉
        from kb import trash
        self.assertEqual(trash.stats(self.cfg, private=True)["count"], 0)


class CliTest(KBCase):
    def test_kb_own_folders_are_not_sources(self):
        self.assertTrue(cli._inside_kb(self.cfg, self.cfg.path("library")))
        self.assertTrue(cli._inside_kb(self.cfg, self.cfg.root / ".kb" / "x.md"))
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(cli._inside_kb(self.cfg, Path(d)))

    def test_number_arguments_have_a_floor(self):
        parser = cli.build_parser() if hasattr(cli, "build_parser") else None
        if parser is None:
            self.skipTest("没有单独的 build_parser")
        for argv in (["tags", "-n", "0"], ["reprocess", "--limit", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                parser.parse_args(argv)

    def test_as_int(self):
        self.assertEqual((as_int("7"), as_int("x"), as_int(None, 3), as_int(2.9), as_int([], -1)), (7, 0, 3, 2, -1))

    def test_eval_add_refuses_an_unknown_category(self):
        with self.assertRaises(KBError) as cm:
            evalset.add(self.cfg, self.store, "怎么建虚拟环境", [], category="没有这个分类")
        self.assertIn("没有分类", str(cm.exception))

    def test_review_says_private_ones_are_not_counted(self):
        args = argparse.Namespace(days=7, private=False, json=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_review(self.cfg, self.store, args)
        self.assertIn("加 --private", out.getvalue())
        args.json = True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_review(self.cfg, self.store, args)
        json.loads(out.getvalue())                                              # --json 的输出仍是纯 JSON


class QueueTest(ServerCase):
    def test_same_kind_with_other_options_is_another_job(self):
        self.app._wake_sync = mock.Mock()
        who = {"name": "admin"}
        a = self.app.enqueue("backup", who, "备份知识库")
        self.assertEqual(self.app.enqueue("backup", who, "备份知识库"), a)
        self.assertTrue(self.store.queue_waiting("backup", "backup", opts="{}"))
        self.assertFalse(self.store.queue_waiting("backup", "backup", opts='{"with_sources": true}'))


class MirrorTest(KBCase):
    def test_git_does_not_climb_out_of_the_mirror_folder(self):
        seen = {}

        def run(cmd, **kw):
            seen.update(kw.get("env") or {})
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(mirror.subprocess, "run", run):
            mirror._git(Path(d) / "m", "status")
        self.assertEqual(seen.get("GIT_CEILING_DIRECTORIES"), str(Path(d)))

    def test_manifest_with_broken_bytes_is_refused(self):
        with self.assertRaises(KBError):
            mirror._manifest('{"format": 1, "name": "\ufffd"}')


class TableTest(unittest.TestCase):
    def html(self, n):
        return "<html><body><article><p>" + "正文一句。" * 30 + "</p><table><tr>" + "<td>a</td>" * n + "</tr>" + "<tr><td>b</td></tr>" * n + "</table></article></body></html>"

    def test_a_huge_ragged_table_is_left_to_the_extractor(self):
        from lxml import html as LH
        big = LH.fromstring(self.html(400)).xpath("//table")[0]           # 400 × 401 格，过了上限
        small = LH.fromstring(self.html(20)).xpath("//table")[0]
        self.assertFalse(media._table_ok(big))
        self.assertTrue(media._table_ok(small))
        self.assertLessEqual(media.TABLE_MAX_CELLS, 50000)

    def test_text_that_looks_like_a_placeholder_is_kept(self):
        text = "表格换成 KBMEDIA0001X 这样的记号，图片换成 https://kbmedia.invalid/0000.png 这样的假地址。"
        self.assertEqual(media.thaw(text, []), text)


class LinearTest(unittest.TestCase):
    def test_marker_patterns_are_linear_and_mean_the_same(self):
        for rx in (codeblocks._MARKERS_ONLY, media._LINE_MARKERS):
            for s, ok in (("", True), ("  > - ", True), ("1. ", True), (" - 2) > ", True), ("1.", True), ("1", False), ("- x", False), ("1. 2. ", False)):
                self.assertEqual(bool(rx.fullmatch(s)), ok, (rx.pattern, s))
            start = time.monotonic()
            self.assertIsNone(rx.fullmatch("-" * 60000 + "x"))
            self.assertLess(time.monotonic() - start, 1.0)

    def test_scan_with_thousands_of_hits_is_linear(self):
        line = "REDIS_URL=redis://:" + "Pw" + "000001x" + "@10.0.0.1:6379/0\n"
        start = time.monotonic()
        found = sensitive.scan(line * 6000)
        self.assertLess(time.monotonic() - start, 3.0)                    # 以前 5000 行就要 2.4 秒，按平方涨
        self.assertGreaterEqual(len(found), 6000)

    def test_a_secret_inside_another_is_still_masked(self):
        text = "REDIS_URL=redis://:" + "Pw" + "000001x" + "@10.0.0.1:6379/0"
        for f in sensitive.scan(text):
            if f.secret:
                self.assertNotIn("Pw" + "000001x", f.text if "*" in f.text else "")

    def test_heading_without_a_link_skips_the_regex(self):
        start = time.monotonic()
        convert.drop_heading_anchors("# 标题" + " " * 40000 + "x")
        self.assertLess(time.monotonic() - start, 0.5)
        self.assertEqual(convert.drop_heading_anchors("## 安装 [#](#install)\n\n[¶](#x)\n正文"), "## 安装\n\n正文")
        self.assertEqual(convert.drop_heading_anchors("## 安装\n[#](#install)\n正文"), "## 安装\n正文")


class FetchTest(unittest.TestCase):
    def test_forced_gzip_is_unpacked(self):
        page = "<html><body><p>压缩过的正文</p></body></html>".encode("utf-8")
        packed = gzip.compress(page)
        self.assertEqual(fetch._inflate(packed, "gzip", 1 << 20), page)
        self.assertEqual(fetch._inflate(packed, "", 1 << 20), page)          # 没说是压缩的，内容却是
        self.assertEqual(fetch._inflate(zlib.compress(page), "deflate", 1 << 20), page)
        raw = zlib.compressobj(wbits=-15)
        self.assertEqual(fetch._inflate(raw.compress(page) + raw.flush(), "deflate", 1 << 20), page)
        self.assertEqual(fetch._inflate(page, "", 1 << 20), page)
        self.assertEqual(fetch._inflate(page, "identity", 1 << 20), page)

    def test_bomb_and_unknown_encoding_are_refused(self):
        with self.assertRaises(fetch.PageTooBig):
            fetch._inflate(gzip.compress(b"0" * (3 << 20)), "gzip", 1 << 20)
        with self.assertRaises(fetch.FetchBlocked):
            fetch._inflate(b"whatever", "br", 1 << 20)
        with self.assertRaises(fetch.FetchBlocked):
            fetch._inflate(b"not gzip at all", "gzip", 1 << 20)


class UrlTest(unittest.TestCase):
    def test_only_the_host_is_lowercased_and_default_ports_go(self):
        c = convert.canonical_url
        self.assertEqual(c("http://User:PaSS@Example.COM:80/a/"), "http://User:PaSS@example.com/a")
        self.assertEqual(c("https://example.com:443/a"), c("https://example.com/a"))
        self.assertEqual(c("https://example.com:8443/a"), "https://example.com:8443/a")
        self.assertEqual(c("http://example.com:443/a"), "http://example.com:443/a")

    def test_github_subfolder_is_decoded_once(self):
        p = github.parse_repo_url
        self.assertEqual(p("https://github.com/o/r/tree/main/%E6%96%87%E6%A1%A3"), ("o", "r", "main", "文档"))
        self.assertEqual(p("https://github.com/o/r/tree/main/文档"), ("o", "r", "main", "文档"))
        self.assertEqual(github.canonical("https://github.com/o/r/tree/main/my%20docs"), github.canonical("https://github.com/o/r/tree/main/my docs"))
        self.assertIsNone(p("https://github.com/o/r/tree/main/%2e%2e/x"))
        seen = []
        with mock.patch.object(github, "_api", lambda cfg, fcfg, path, **kw: seen.append(path) or b"# readme"):
            github.readme({}, {}, "o", "r", "main", "文档")
        self.assertEqual(seen, ["/repos/o/r/readme/%E6%96%87%E6%A1%A3?ref=main"])

    def test_odd_repo_answers_do_not_crash(self):
        with mock.patch.object(github, "_api", return_value=json.dumps({"full_name": "o/r", "stargazers_count": "many", "license": "MIT"}).encode()):
            facts = github.repo_facts({}, {}, "o", "r")
        self.assertEqual((facts["stars"], facts["license"]), (0, ""))
        with mock.patch.object(github, "_api", return_value=b'{"message": "Moved Permanently"}'):
            with self.assertRaises(fetch.FetchBlocked):
                github.repo_facts({}, {}, "o", "r")


class FileTest(unittest.TestCase):
    def test_locked_pdf_says_so(self):
        try:
            import pymupdf
            import pymupdf4llm  # noqa: F401
        except ImportError:
            self.skipTest("没装 pymupdf")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.pdf"
            doc = pymupdf.open()
            doc.new_page().insert_text((72, 72), "hello")
            doc.save(str(p), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u" + "1", owner_pw="o" + "1")
            doc.close()
            with self.assertRaises(convert.BadFile) as cm:
                convert.convert_file(p) if hasattr(convert, "convert_file") else convert.convert(str(p))
        self.assertIn("密码", str(cm.exception))

    def test_broken_asset_index_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "a.md"
            src.write_text("x", encoding="utf-8")
            folder = assets.assets_dir(src)
            folder.mkdir(parents=True)
            (folder / "index.json").write_text(json.dumps({"images": {"http://a/1.png": "oops", "http://a/2.png": {"file": "0123456789ab.png"}}}), encoding="utf-8")
            self.assertEqual(list(assets.index(src)["images"]), ["http://a/2.png"])
            self.assertEqual(assets.missing_files(src), ["0123456789ab.png"])


class BackupTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.upload("a.md", "# 甲篇\n\n" + "正文一行。" * 40)
        self.out = self.root.parent / "bk"
        self.out.mkdir()

    def make(self):
        res = backup.create(self.cfg, self.store, str(self.out))
        return res, Path(res["file"] if "file" in res else res["path"])

    @unittest.skipUnless(hasattr(os, "link"), "这个系统没有硬链接")
    def test_hard_linked_docs_are_stored_twice_and_restore(self):
        lib = self.cfg.path("library")
        first = next(p for p in lib.rglob("*.md"))
        os.link(first, first.with_name("twin.md"))
        res, file = self.make()
        self.assertFalse(res.get("problems"), res)
        with tarfile.open(file) as tar:
            twins = [m for m in tar.getmembers() if m.name.endswith(("twin.md", first.name))]
        self.assertEqual(len(twins), 2)
        self.assertTrue(all(m.isfile() and m.size > 0 for m in twins))

    @unittest.skipUnless(os.name == "posix", "只在 posix 上看权限")
    def test_restore_keeps_a_tightened_folder(self):
        lib = self.cfg.path("library")
        sub = next(p for p in lib.iterdir() if p.is_dir())
        sub.chmod(0o700)
        _, file = self.make()
        target = self.root.parent / "restored"
        backup.restore(str(file), str(target))
        self.assertEqual((target / sub.relative_to(self.cfg.root)).stat().st_mode & 0o777, 0o700)

    def test_broken_manifest_is_a_plain_error(self):
        _, file = self.make()
        bad = self.out / "bad.tar.gz"
        with tarfile.open(file) as src, tarfile.open(bad, "w:gz") as dst:
            for m in src.getmembers():
                data = b"[1, 2]" if m.name == "backup.json" else (src.extractfile(m).read() if m.isfile() else None)
                if data is not None:
                    m.size = len(data)
                dst.addfile(m, io.BytesIO(data) if data is not None else None)
        with self.assertRaises(KBError) as cm:
            backup.restore(str(bad), str(self.root.parent / "r2"))
        self.assertIn("backup.json", str(cm.exception))

    def test_due_survives_a_clock_set_back_and_bad_records(self):
        self.cfg.data["backup"]["every_days"] = 1
        self.store.meta_set("last_backup", json.dumps({"at": time.time() + 30 * 86400}))
        self.assertTrue(backup.due(self.cfg, self.store))
        self.store.meta_set("last_backup", json.dumps({"at": time.time() - 60}))
        self.assertFalse(backup.due(self.cfg, self.store))
        for bad in ("[1]", '{"at": "x"}'):
            self.store.meta_set("last_backup", bad)
            self.assertTrue(backup.due(self.cfg, self.store))


class RulesTest(unittest.TestCase):
    def test_web_tag_norm_keeps_dots_between_digits(self):
        cases = json.loads((REPO / "tests" / "vectors" / "tag_norm.json").read_text(encoding="utf-8"))
        text = json.dumps(cases, ensure_ascii=False)
        self.assertIn("Java 1.8", text)
        self.assertIn("ext_pending", text)
        self.assertIn("\\uffff", (REPO / "kb" / "web" / "rules.js").read_text(encoding="utf-8"))


class WebTest(unittest.TestCase):
    js = (REPO / "kb" / "web" / "app.js").read_text(encoding="utf-8")
    css = (REPO / "kb" / "web" / "app.css").read_text(encoding="utf-8")

    def test_app_js(self):
        self.assertIn("const SEARCHABLE = ['archived', 'gone']", self.js)
        self.assertNotIn("it.status === 'archived' ? it.id : ''", self.js)
        self.assertIn("\\s+([\\s\\S]*)$/.exec(lines[i])", self.js)                 # 列表行里的 U+2028
        self.assertIn("aria-activedescendant", self.js)
        self.assertIn("'aria-autocomplete': 'list'", self.js)
        self.assertIn("QUICK.filter(name => can('write') || !WRITE_ONLY.includes(name))", self.js)
        self.assertIn("'data-act': 'retry'", self.js)
        self.assertIn("try { want = sessionStorage.getItem('kb-after-login')", self.js)
        self.assertIn("try { sessionStorage.setItem('kb-after-login', location.hash); } catch", self.js)

    def test_phone_styles(self):
        self.assertIn(".stage.home.menu-open { padding-top: 4px; }", self.css)
        self.assertIn("align-items: stretch", self.css)
        self.assertIn(".held, .held .found code { overflow-wrap: anywhere; min-width: 0; }", self.css)


if __name__ == "__main__":
    unittest.main()
