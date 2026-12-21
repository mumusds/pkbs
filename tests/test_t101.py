"""T101：第十二轮审核之后的修复。规格：docs/10 的 T101。"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import io
import json
import os
import sqlite3
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import lxml.html

from kb import __main__ as cli
from kb import backup, fetch, github, initkb, linklist, media, mirror, related, remind
from kb.codeblocks import detect_lang
from kb.config import Config
from kb.search import KBError
from kb.store import SCHEMA_VERSION, Store
from tests.support import KBCase
from tests.test_server import ServerCase

REPO = Path(__file__).resolve().parent.parent
CST = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 23, 10, 0, tzinfo=CST)        # 周一


def when(text: str) -> str | None:
    r = remind.parse(text, NOW)
    return datetime.fromtimestamp(r["due"], CST).strftime("%m-%d %H:%M") if r["due"] else None


class RemindTest(unittest.TestCase):
    def test_words_for_the_time_of_day(self):
        for text, want in (("今晚0点 睡觉", "11-24 00:00"), ("今晚12点 睡觉", "11-24 00:00"), ("深夜1点 关机", "11-24 01:00"),
                           ("午夜12点 抢票", "11-24 00:00"), ("夜间10点 巡检", "11-23 22:00"), ("午后3点 喝茶", "11-23 15:00"),
                           ("今晚8点 开会", "11-23 20:00"), ("早7点 出门", "11-24 07:00")):
            with self.subTest(text):
                self.assertEqual(when(text), want)

    def test_a_lone_morning_or_evening_inside_a_word_is_left_alone(self):
        self.assertEqual(remind.parse("明天 写完早晚报", NOW)["text"], "写完早晚报")
        r = remind.parse("明天 交早8点的班", NOW)
        self.assertIn("早", r["text"])

    def test_the_past_is_refused_with_a_reason(self):
        for text in ("上周五 交报告", "上个月5号 对账"):
            with self.subTest(text):
                r = remind.parse(text, NOW)
                self.assertIsNone(r["due"])
                self.assertIn("已经过去", r["unclear"])
        r = remind.parse("明天 补上周五的报告", NOW)           # 已经写了以后的哪天：内容里的“上周五”不算
        self.assertEqual((when("明天 补上周五的报告"), r["text"]), ("11-24 09:00", "补上周五的报告"))

    def test_fractions_and_codes_are_not_dates(self):
        for text, want, left in (("明天 完成 1/2 的工作", "11-24 09:00", "完成 1/2 的工作"), ("周五 评审 v3-5 方案", "11-27 09:00", "评审 v3-5 方案"),
                                 ("3天后 看 12-25 的排期", "11-26 09:00", "看 12-25 的排期")):
            with self.subTest(text):
                self.assertEqual((when(text), remind.parse(text, NOW)["text"]), (want, left))
        self.assertEqual(when("12-25 寄贺卡"), "12-25 09:00")          # 单独写的还是日期
        self.assertEqual(when("3/5 开会"), "03-05 09:00")


class StateDbTest(KBCase):
    def run_main(self, error: Exception) -> tuple[int, str]:
        err = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "status"]), mock.patch.object(cli, "_run", side_effect=error), \
                contextlib.redirect_stderr(err):
            return cli.main(), err.getvalue()

    def test_a_busy_or_broken_state_db_is_one_line_of_chinese(self):
        rc, text = self.run_main(sqlite3.OperationalError("database is locked"))
        self.assertEqual(rc, 1)
        self.assertIn("占着", text)
        self.assertNotIn("Traceback", text)
        rc, text = self.run_main(sqlite3.DatabaseError("database disk image is malformed"))
        self.assertEqual(rc, 1)
        self.assertIn("kb restore", text)
        self.assertIn("malformed", text)

    def test_processes_upgrading_together_each_write_their_own_part(self):
        path = self.cfg.path("state")
        self.store.token_add("laptop", "0" * 64, "read", False)
        self.store._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION - 1}")
        self.store._db.commit()
        errors: list[BaseException] = []
        gate = threading.Barrier(6)

        def open_it() -> None:
            try:
                gate.wait(timeout=10)
                Store(path)._db.close()
            except BaseException as e:      # noqa: BLE001  SystemExit 也要记下来
                errors.append(e)

        threads = [threading.Thread(target=open_it) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(errors, [])
        baks = [p.name for p in path.parent.iterdir() if ".bak-v" in p.name]
        self.assertEqual(baks, [f"{path.name}.bak-v{SCHEMA_VERSION - 1}"])       # 一份备份，没有剩下的 .part
        with contextlib.closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)


class ConfigTest(KBCase):
    def test_kb_toml_saved_by_notepad_with_a_bom(self):
        f = self.root / "kb.toml"
        f.write_bytes(b"\xef\xbb\xbf" + f.read_bytes())
        self.assertEqual(Config(f).path("library"), self.cfg.path("library"))

    def ns(self, root: Path, **kw) -> argparse.Namespace:
        base = dict(dir=str(root), mirror=None, client=None, local_model=None, local_url="", no_qmd=True, force=False)
        return argparse.Namespace(**{**base, **kw})

    def test_init_client_writes_a_toml_that_parses_whatever_the_address(self):
        import tomllib
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            url = 'http://hub:8765/a"b\\c'
            self.assertEqual(initkb.run(self.ns(Path(d), client=url)), 0)
            self.assertEqual(tomllib.loads((Path(d) / "kb.toml").read_text(encoding="utf-8"))["remote"]["url"], url)

    def test_init_over_a_kb_toml_that_is_not_utf8(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "kb.toml").write_bytes("[remote]\nurl = \"http://hub\"  # 中心机\n".encode("gbk"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    initkb.run(self.ns(Path(d)))
                except UnicodeDecodeError:
                    self.fail("kb init 碰到不是 UTF-8 的 kb.toml 抛了 UnicodeDecodeError")
                except SystemExit:
                    pass


class LinkListTest(unittest.TestCase):
    def test_a_long_run_of_plain_lines_is_not_quadratic(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "list.md"
            p.write_text("# 收藏\n\n- [甲](https://example.com/a) 说明\n- [乙](https://example.com/b)\n\n"
                         + "一行没有网址的说明文字，写得不短也不长。\n" * 40000, encoding="utf-8")
            t = time.monotonic()
            got = linklist.parse(p)
            self.assertLess(time.monotonic() - t, 10)
            self.assertEqual([e.url for e in got.entries][:2], ["https://example.com/a", "https://example.com/b"])


class TableTest(unittest.TestCase):
    def test_staggered_spans_cannot_blow_past_the_cell_limit(self):
        rows = "".join("<tr><td colspan=50 rowspan=50>x</td></tr>" for _ in range(350))
        table = lxml.html.fromstring(f"<table>{rows}</table>")
        t = time.monotonic()
        self.assertEqual(media.table_markdown(table, ""), "")
        self.assertLess(time.monotonic() - t, 5)

    def test_ordinary_spans_still_become_a_table(self):
        table = lxml.html.fromstring("<table><tr><th colspan=2>名</th><th>值</th></tr><tr><td rowspan=2>a</td><td>b</td><td>1</td></tr>"
                                     "<tr><td>c</td><td>2</td></tr></table>")
        md = media.table_markdown(table, "")
        self.assertEqual(md.splitlines()[0], "| 名 |  | 值 |")
        self.assertEqual(md.splitlines()[-1], "|  | c | 2 |")


class AddTest(KBCase):
    def test_versions_and_files_under_a_parent_folder_are_not_sources(self):
        self.assertTrue(cli._inside_kb(self.cfg, self.cfg.path("versions") / "ab" / "x.md"))
        lib = self.cfg.path("library") / "dev"
        lib.mkdir(parents=True, exist_ok=True)
        (lib / "old.md").write_text("# 库里的\n\n正文", encoding="utf-8")
        outside = self.root.parent / "notes"
        outside.mkdir()
        (outside / "new.md").write_text("# 外面的\n\n" + "正文一行。" * 30, encoding="utf-8")
        seen: list[str] = []
        real = cli._inside_kb
        with mock.patch.object(cli, "_inside_kb", side_effect=lambda cfg, p: (seen.append(str(p)), real(cfg, p))[1]):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                with mock.patch.object(sys, "argv", ["kb", "add", str(self.root.parent), "--category", "dev", "--no-llm"]), \
                        mock.patch.dict(os.environ, {"KB_ROOT": str(self.root)}), contextlib.chdir(self.root):
                    cli.main()
        self.assertIn("知识库自己的", err.getvalue())
        sources = [r["source_key"] for r in self.store.list()]
        self.assertTrue(any(s.endswith("notes/new.md") for s in sources), sources)
        self.assertFalse(any("old.md" in s or "kb.toml" in s for s in sources), sources)


class GithubTest(unittest.TestCase):
    def test_the_key_parses_back_to_the_same_place(self):
        for url in ("https://github.com/Acme/Tool/tree/feature%2Ffoo/docs", "https://github.com/acme/tool/tree/main/a%23b/c%3Fd",
                    "https://github.com/acme/tool/tree/main/%E4%B8%AD%E6%96%87/x%20y", "https://github.com/acme/tool/tree/v1.2/src"):
            with self.subTest(url):
                key = github.canonical(url)
                self.assertEqual(github.parse_repo_url(key)[2:], github.parse_repo_url(url)[2:])
                self.assertEqual(github.canonical(key), key)
        self.assertEqual(github.canonical("https://github.com/Acme/Tool/tree/main/src"), "https://github.com/acme/tool/tree/main/src")
        self.assertEqual(github.canonical("https://github.com/Acme/Tool"), "https://github.com/acme/tool")


class InflateTest(unittest.TestCase):
    def test_half_a_gzip_page_is_not_a_page(self):
        whole = gzip.compress(("<p>" + "正文" * 5000 + "</p>" + os.urandom(4000).hex()).encode("utf-8"))
        self.assertTrue(fetch._inflate(whole, "gzip", 1 << 20).startswith("<p>正文".encode("utf-8")))
        with self.assertRaises(fetch.FetchBlocked) as cm:
            fetch._inflate(whole[: len(whole) // 2], "gzip", 1 << 20)
        self.assertIn("不完整", str(cm.exception))
        half = whole[: len(whole) // 2]
        self.assertEqual(fetch._inflate(half, "", 1 << 20), half)          # 没说是压缩的：原样给，由后面按内容判断


class BackupTest(KBCase):
    def test_a_manifest_with_a_strange_format_is_a_problem_not_a_crash(self):
        for value in ("abc", [1], float("inf")):
            with self.subTest(value=str(value)):
                arc = Path(self.tmp.name) / "bad.tar.gz"
                with tarfile.open(arc, "w:gz") as tar:
                    data = json.dumps({"format": value, "created": "2026-12-21"}).replace("Infinity", "1e999").encode("utf-8")
                    info = tarfile.TarInfo("backup.json")
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                res = backup.verify(arc)
                self.assertFalse(res["ok"])
                self.assertTrue(res["problems"])


class MirrorGitTest(unittest.TestCase):
    def test_git_variables_from_a_hook_are_not_passed_on(self):
        seen: dict = {}

        def fake_run(cmd, **kw):
            seen.update(kw["env"])
            return mock.Mock(returncode=0, stdout="", stderr="")

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"GIT_DIR": "/x/.git", "GIT_WORK_TREE": "/x", "GIT_INDEX_FILE": "/x/i"}), \
                mock.patch.object(mirror.shutil, "which", return_value="/usr/bin/git"), mock.patch.object(mirror.subprocess, "run", side_effect=fake_run):
            mirror._git(Path(d), "status")
        self.assertFalse({"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"} & set(seen))
        self.assertEqual(seen["GIT_TERMINAL_PROMPT"], "0")


class LangTest(unittest.TestCase):
    def test_rules_tightened_in_0_10_1_let_real_code_through_again(self):
        for text, want in (("select name from users where id = 1;", "sql"), ("select u.name from users u;", "sql"),
                           ("select id\nfrom orders\nwhere total > 100", "sql"), ("select name from users", "sql"),
                           ('package main\n\nimport m "math"\n', "go"), ("package main\n\nconst (\n\tA = 1\n)", "go"),
                           ("package ids\n\ntype ID int64", "go"),
                           ("import os\nvar = 1\nprint(var)", "python"), ("import os\nprivate = True", "python")):
            with self.subTest(text[:30]):
                self.assertEqual(detect_lang(text), want)

    def test_prose_and_other_languages_still_do_not_match(self):
        for text in ("Select a file from the menu", "select one from the list", "Select an option from the dropdown to continue",
                     "select value from the config", "package com.x\n\nimport foo.Bar\nfun main() {}", "import Foundation\nlet x = 3",
                     "import UIKit\nstruct A {}"):
            with self.subTest(text[:30]):
                self.assertNotIn(detect_lang(text), ("sql", "go", "python"))


class GoneAndHeadsTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.upload("a.md", "# 甲篇\n\n" + "正文一行。" * 40)
        self.id = self.store.list("archived")[0]["id"]

    def test_a_gone_item_can_still_ask_for_related(self):
        self.store.set_fields(self.id, status="gone")
        self.assertEqual(related.resolve(self.cfg, self.store, self.id[:6], private=True), self.id)
        self.store.set_fields(self.id, status="removed")
        with self.assertRaises(KBError):
            related.resolve(self.cfg, self.store, self.id, private=True)

    def test_previous_versions_edited_into_something_else(self):
        from kb import manage
        self.assertEqual(manage._as_list("2026-01-01 abc"), [])
        self.assertEqual(manage._as_list(7), [])
        self.assertEqual(manage._as_list(["a"]), ["a"])


class DocsTest(unittest.TestCase):
    def test_the_owner_page_has_everything_in_one_place(self):
        text = (REPO / "docs" / "15-OWNER-TODO.md").read_text(encoding="utf-8")
        for part in ("现在还剩的事", "以后会反复做的事", "等你定的事", "定过的事", "0.3.14", "docs/14-VERIFY.md"):
            self.assertIn(part, text)
        self.assertNotIn("-0.3.12.zip", text)

    def test_api_doc_lists_what_the_server_answers(self):
        text = (REPO / "docs" / "05-API.md").read_text(encoding="utf-8")
        for part in ("141", "408", "411"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
