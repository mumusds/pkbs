"""T83：打磨。这里是后端的几条：继续读不劈开代码块、静态文件的 ETag 和 gzip、提示里的状态用中文说法。
网页和扩展的在 tests/test_e2e.py 的 PolishE2E、ExtPolishE2E。规格：docs/10 的 T83。"""
from __future__ import annotations

import gzip
import unittest
import urllib.error
import urllib.request
from unittest import mock

from kb import __main__ as cli
from kb import codeblocks, manage, search, server, store
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase


def lines_of(text: str) -> list[str]:
    return text.split("\n")


class WholeBlocksUnit(unittest.TestCase):
    DOC = ["# 标题", "", "前面的话", "```python", "a = 1", "b = 2", "c = 3", "```", "", "中间", "~~~", "x", "y", "~~~", "结尾"]   # 代码块：4–8、11–14

    def test_end_inside_a_block_is_extended(self):
        self.assertEqual(search.whole_blocks(self.DOC, 1, 5), (8, "", ""))
        self.assertEqual(search.whole_blocks(self.DOC, 1, 4), (8, "", ""))          # 正好切在开始围栏那一行
        self.assertEqual(search.whole_blocks(self.DOC, 1, 12), (14, "", ""))
        for end in (3, 8, 9, 10, 14, 15):                                            # 没切在代码块里：不动
            self.assertEqual(search.whole_blocks(self.DOC, 1, end), (end, "", ""), end)

    def test_start_inside_a_block_gets_its_opening_fence(self):
        self.assertEqual(search.whole_blocks(self.DOC, 6, 9), (9, "```python", ""))
        self.assertEqual(search.whole_blocks(self.DOC, 12, 15), (15, "~~~", ""))
        self.assertEqual(search.whole_blocks(self.DOC, 4, 9), (9, "", ""))           # 从开始围栏读起：不用补
        self.assertEqual(search.whole_blocks(self.DOC, 9, 10), (10, "", ""))

    def test_a_block_too_long_to_extend_is_cut_with_fences(self):
        doc = ["前面", "    ````js"] + [f"line {i}" for i in range(1000)] + ["    ````", "后面"]
        end, before, after = search.whole_blocks(doc, 1, 100)
        self.assertEqual((end, before, after.strip()), (100, "", "````"))            # 补的结束围栏和开始的一样长
        end2, before2, after2 = search.whole_blocks(doc, 101, 220)
        self.assertEqual((end2, before2.strip(), after2.strip()), (220, "````js", "````"))
        self.assertEqual(search.whole_blocks(doc, 700, 800)[0], 1003)                # 离结束不到 BLOCK_EXTRA 行了：延过去
        text = "\n".join([before2] + doc[100:220] + [after2])
        self.assertEqual(len(codeblocks.fenced(text)), 1)                            # 这一段自己是一个完整的代码块
        self.assertTrue(all(c for _, _, _, c in codeblocks.iter_fences(text.split("\n"))))

    def test_unclosed_block_runs_to_the_end(self):
        doc = ["话", "```", "a", "b", "c"]
        self.assertEqual(search.whole_blocks(doc, 1, 3), (5, "", ""))
        self.assertEqual(search.whole_blocks(doc, 4, 5), (5, "```", ""))


class ReadBlocksApi(ServerCase):
    def setUp(self):
        super().setUp()
        code = "\n".join(f"print({i})" for i in range(200))
        text = "# 很长的代码\n\n" + "这是一篇带长代码的笔记，讲 venv。\n\n" * 3 + f"```python\n{code}\n```\n\n后面还有话。\n"
        self.iid = self.upload("long.md", text, no_llm=True, category="dev")[1]["results"][0]["id"]
        import contextlib
        import io
        import shutil
        with mock.patch.object(shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            cli.cmd_sync(self.cfg, self.store, None)

    def read(self, **q):
        qs = "&".join(f"{k}={v}" for k, v in q.items())
        return self.call("GET", f"/v1/docs/{self.iid}?{qs}", token="reader")[1]

    def test_continue_reading_keeps_blocks_whole(self):
        first = self.read(raw=1, blocks=1)
        plain = self.read(raw=1)
        self.assertGreater(first["end"], plain["end"])                               # 延到了代码块的结束围栏
        self.assertIn("print(199)\n```", first["text"])
        self.assertNotIn("print(199)", plain["text"])                                # 不带 blocks 的（命令行、Agent）和以前一样，说多少行给多少行
        self.assertEqual(plain["end"] - plain["start"] + 1, 120)
        fences = list(codeblocks.iter_fences(first["text"].split("\n")))
        self.assertTrue(fences and all(closed for _, _, _, closed in fences))
        rest = self.read(**{"from": first["end"] + 1, "count": 120, "blocks": 1})
        self.assertIn("后面还有话。", rest["text"])
        self.assertEqual(list(codeblocks.iter_fences(rest["text"].split("\n"))), [])

    def test_starting_inside_a_block(self):
        plain = self.read(raw=1)
        mid = self.read(**{"from": plain["end"] + 1, "count": 10, "blocks": 1})
        self.assertTrue(mid["text"].startswith("```python\n"), mid["text"][:40])      # 补上开始围栏，网页才画成代码
        self.assertEqual(mid["start"], plain["end"] + 1)                             # 补的那一行不算进行号
        self.assertFalse(self.read(**{"from": plain["end"] + 1, "count": 10})["text"].startswith("```"))


class StaticFilesTest(ServerCase):
    def get(self, path, **headers):
        req = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def test_etag_and_304(self):
        code, body, h = self.get("/app.js")
        etag = h["ETag"]
        self.assertEqual((code, h["Cache-Control"], h["Content-Encoding"]), (200, "no-cache", None))
        self.assertRegex(etag, r'^W/"[0-9a-f]{20}"$')
        self.assertEqual(body, (server.WEB_DIR / "app.js").read_bytes())
        for sent in (etag, etag.removeprefix("W/"), f'"other", {etag}'):
            code, again, h2 = self.get("/app.js", **{"If-None-Match": sent})
            with self.subTest(sent=sent):
                self.assertEqual((code, again, h2["ETag"]), (304, b"", etag))
                self.assertIn("Content-Security-Policy", h2)                         # 304 也带安全头
        self.assertEqual(self.get("/app.js", **{"If-None-Match": '"old"'})[0], 200)
        self.assertNotEqual(self.get("/app.css")[2]["ETag"], etag)

    def test_gzip_only_when_asked_and_worth_it(self):
        code, packed, h = self.get("/app.js", **{"Accept-Encoding": "gzip, br"})
        raw = (server.WEB_DIR / "app.js").read_bytes()
        self.assertEqual((code, h["Content-Encoding"], h["Vary"], int(h["Content-Length"])), (200, "gzip", "Accept-Encoding", len(packed)))
        self.assertEqual(gzip.decompress(packed), raw)
        self.assertLess(len(packed), len(raw) // 2)
        self.assertEqual(h["ETag"], self.get("/app.js")[2]["ETag"])                  # 压没压缩是同一个 ETag（弱校验）
        code, png, h = self.get("/icon-192.png", **{"Accept-Encoding": "gzip"})
        self.assertEqual((code, h["Content-Encoding"], h["Vary"]), (200, None, None))    # 图片不压
        self.assertTrue(png.startswith(b"\x89PNG"))
        code, page, h = self.get("/", **{"Accept-Encoding": "gzip"})         # 首页很小，压不压都行，内容要对
        self.assertEqual(gzip.decompress(page) if h["Content-Encoding"] == "gzip" else page, (server.WEB_DIR / "index.html").read_bytes())

    def test_cache_follows_the_file(self):
        data, packed, etag = server.static_file("app.css", "text/css; charset=utf-8")
        self.assertIs(server.static_file("app.css", "text/css; charset=utf-8")[0], data)     # 第二次不重读
        with mock.patch.dict(server._STATIC_CACHE, {"app.css": ((0, 0), b"old", None, '"old"')}):
            self.assertEqual(server.static_file("app.css", "text/css; charset=utf-8")[2], etag)   # 文件和记着的对不上（升级了）：重读


class StatusWordsTest(KBCase):
    def test_messages_use_the_chinese_names(self):
        self.assertEqual((store.status_label("review"), store.status_label("blocked_sensitive"), store.status_label("新状态"), store.status_label(None)),
                         ("待确认", "已拦下", "新状态", "未知"))
        self.assertEqual(set(store.STATUS_LABEL) - set(cli.LABEL), set())
        for k, v in store.STATUS_LABEL.items():
            self.assertEqual(cli.LABEL[k], v, k)                                     # 和命令行的说法一样
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc("拿不准的一篇") + "拿不准"), Options())
        self.assertEqual(res["status"], "review")
        archived = process_source(self.cfg, self.store, self.write("b.md", self.doc("venv 另一篇", extra="编号 7919")), Options())
        self.assertEqual(archived["status"], "archived")
        tries = (("改分类", lambda: manage.move_item(self.cfg, self.store, res["id"], "dev"), "待确认"),
                 ("放行", lambda: manage.release_item(self.cfg, self.store, res["id"], "allow"), "待确认"),
                 ("确认入库", lambda: manage.approve_item(self.cfg, self.store, archived["id"]), "已入库"))
        for what, fn, word in tries:
            with self.subTest(what=what):
                with self.assertRaises(KBError) as cm:
                    fn()
                self.assertIn(f"的状态是“{word}”", str(cm.exception))
                self.assertNotRegex(str(cm.exception), r"review|archived")
        with self.assertRaises(KBError) as cm:
            search.read(self.cfg, self.store, res["id"])
        self.assertIn("还没有入库（现在是“待确认”）", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
