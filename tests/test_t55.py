"""T55：对文档时查出来的后端缺陷。规格：docs/10 的 T55。
第 8 条（放回时头部写 draft）在 tests/test_trash.py 的 test_category_gone_and_path_taken，
第 10 条（句末的 . 算一句话）在 tests/vectors/link_tags.json。"""
import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from unittest import mock

from kb import doctor, pipeline, remind, server, usage
from kb import tags as T
from kb.pipeline import Options, process_source
from kb.search import KBError
from kb.store import Store
from tests.support import VALID_ID, KBCase
from tests.test_linkinfo import LinkCase
from tests import test_linktags
from tests.test_server import ServerCase
from tests.test_tags_suggest import SuggestMixin

BOOKMARKS = ('<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n<DT><H3>开发</H3>\n<DL><p>\n'
             '<DT><A HREF="https://example.com/a">甲</A>\n</DL><p>\n</DL><p>\n')
ROOT = Path(__file__).resolve().parent.parent


class AddTest(ServerCase):
    def test_bookmark_file_without_flag_checks_options(self):
        """第 1 条：认出是书签文件时，dry_run、no_llm、private 和 bookmark: true 一样回 400，什么都不存。"""
        for extra, msg in (({"dry_run": True}, "不支持 dry_run 和 no_llm"), ({"no_llm": True, "category": "dev"}, "不支持 dry_run 和 no_llm"),
                           ({"private": True}, "不支持“私密”")):
            with self.subTest(extra=extra):
                code, out, _ = self.upload("bookmarks.html", BOOKMARKS, **extra)
                self.assertEqual(code, 400, out)
                self.assertIn(msg, out["error"])
        self.assertEqual(list(self.store.list()), [])
        self.assertFalse((self.cfg.path("library") / "_links").exists())
        code, out, _ = self.upload("bookmarks.html", BOOKMARKS)                     # 不带这几样照常存
        self.assertEqual((code, out["added"]), (200, 1), out)

    def test_single_url_keeps_note(self):
        """第 2 条：单个 url 字段加 note，说明留着。"""
        with mock.patch("kb.quick._page_info", return_value=("标题", "")):
            code, out, _ = self.call("POST", "/v1/add", {"bookmark": True, "url": "https://example.com/x", "note": "同事推荐的"},
                                     token="writer")
        self.assertEqual((code, out["added"]), (200, 1), out)
        text = (self.cfg.root / self.store.get(out["results"][0]["id"])["doc_path"]).read_text(encoding="utf-8")
        self.assertIn("— 同事推荐的", text)


class PushFailTest(ServerCase):
    def setUp(self):
        super().setUp()

        class Hook(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.cfg.data.setdefault("remind", {})["webhook"] = f"http://127.0.0.1:{srv.server_address[1]}/hook"

    def test_non_2xx_is_502(self):
        """第 3 条：推送地址回了非 2xx 是推送失败，502；没配地址仍是 400。"""
        with self.assertRaises(KBError) as e:
            remind.push(self.cfg, "x")
        self.assertEqual((e.exception.code, str(e.exception)), (502, "推送地址返回 500"))
        code, out, _ = self.call("POST", "/v1/admin/actions/remind-test", {})
        self.assertEqual((code, out["error"]), (502, "推送地址返回 500"))
        self.cfg["remind"]["webhook"] = ""
        self.assertEqual(self.call("POST", "/v1/admin/actions/remind-test", {})[0], 400)


class MetaUpdateTest(KBCase):
    def other(self):
        s = Store(self.cfg.path("state"))
        self.addCleanup(s._db.close)
        return s

    def race(self, fn, n=150):
        """两个连接（各有各的锁）同时做 n 次 fn(store, i)。"""
        stores = [self.store, self.other()]
        errors = []

        def run(k):
            try:
                for i in range(n):
                    fn(stores[k], f"{k}-{i}")
            except Exception as e:          # noqa: BLE001
                errors.append(e)
        ts = [threading.Thread(target=run, args=(k,)) for k in (0, 1)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(errors, [])

    def test_no_lost_update(self):
        """第 4 条：两个连接同时先读后写，一笔都不丢。"""
        self.race(lambda s, _: s.meta_update("n", lambda v: str(int(v or 0) + 1)), n=200)
        self.assertEqual(self.store.meta_get("n"), "400")

    def test_none_means_unchanged_and_error_rolls_back(self):
        self.store.meta_set("k", "1")
        self.assertIsNone(self.store.meta_update("k", lambda v: None))
        self.assertEqual(self.store.meta_get("k"), "1")

        def bad(v):
            raise KBError("不行", 404)
        with self.assertRaises(KBError):
            self.store.meta_update("k", bad)
        self.assertFalse(self.store._db.in_transaction)
        self.assertEqual(self.store.meta_update("k", lambda v: v + "2"), "12")
        self.assertEqual(self.other().meta_get("k"), "12")                       # 已经提交，别的连接看得到

    def test_category_suggestions_from_two_connections(self):
        """分类建议队列：两边同时记，次数一个不少。"""
        self.race(lambda s, i: T.suggest_category(self.cfg, s, f"id{i}", "ml", "机器学习"), n=100)
        (q,) = T.suggestions(self.store)
        self.assertEqual(q["count"], 200)

    def test_writers_use_meta_update(self):
        seen = []
        real = Store.meta_update

        def spy(store, k, fn):
            seen.append(k)
            return real(store, k, fn)
        with mock.patch.object(Store, "meta_update", spy):
            usage.record(self.store, "external", {"prompt_tokens": 3})
            T.suggest_category(self.cfg, self.store, "a1", "ml", "机器学习")
            T.suggestion_act(self.store, "ml", "ignore")
            with self.assertRaises(KBError):
                T.suggestion_act(self.store, "nope", "ignore")
            self.cfg.data["categories"]["ml"] = {"description": "机器学习"}
            self.assertEqual(T.drop_adopted(self.cfg, self.store), 1)
            self.assertEqual(T.drop_adopted(self.cfg, self.store), 0)
        self.assertEqual(seen, ["llm_usage"] + ["category_suggestions"] * 5)
        self.assertEqual(T.suggestions(self.store), [])
        self.assertEqual(usage.today(self.store)["external"]["in"], 3)

    def test_usage_from_two_processes(self):
        """kb sync 和 kb serve 是两个进程：同时记用量，次数一个不少。"""
        code = ("import sys; from pathlib import Path; from kb.store import Store; from kb import usage\n"
                "s = Store(Path(sys.argv[1]))\n"
                "for _ in range(1500): usage.record(s, 'external', {'prompt_tokens': 2, 'completion_tokens': 1})\n"
                "s._db.close()\n")
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        procs = [subprocess.Popen([sys.executable, "-c", code, str(self.cfg.path("state"))], env=env, cwd=str(ROOT))
                 for _ in range(2)]
        self.assertEqual([p.wait(timeout=120) for p in procs], [0, 0])
        self.assertEqual(usage.today(self.store)["external"], {"calls": 3000, "in": 6000, "out": 3000})


class DoctorVersionsTest(KBCase):
    def test_second_version_in_same_second(self):
        """第 5 条：同一秒的第二版 -2.md 不算不认识的文件。"""
        d = self.cfg.path("versions") / "0123456789"
        d.mkdir(parents=True)
        for name in ("20261210-120000.md", "20261210-120000-2.md"):
            (d / name).write_text("旧版", encoding="utf-8")
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep)
        self.assertNotIn("不认识的文件", out.getvalue())
        (d / "notes.txt").write_text("x", encoding="utf-8")
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep)
        self.assertIn("不认识的文件：0123456789", out.getvalue())


class PathChangeTest(KBCase):
    def check(self, second):
        src = self.write("a.md", self.doc("venv 用法"))
        r = process_source(self.cfg, self.store, src, Options(category="dev"))
        old = self.store.get(r["id"])["doc_path"]
        Path(src).write_text(second, encoding="utf-8")
        with mock.patch.object(Store, "upsert", side_effect=RuntimeError("断了")):
            try:
                process_source(self.cfg, self.store, src, Options(category="dev"))
            except RuntimeError:
                pass
        row = self.store.get(r["id"])
        self.assertEqual(row["doc_path"], old)
        self.assertTrue((self.root / old).is_file(), "状态库指着一个已经删掉的文件")
        return r

    def test_new_title(self):
        """第 6 条：换了路径时先写新文件、改状态库，最后删旧文件。"""
        r = self.check(self.doc("pip 用法", extra="换了内容。"))
        again = process_source(self.cfg, self.store, self.write("a.md", self.doc("pip 用法", extra="换了内容。")), Options(category="dev"))
        self.assertEqual(again["id"], r["id"])
        self.assertTrue((self.root / self.store.get(r["id"])["doc_path"]).is_file())
        self.assertEqual(len(list(self.cfg.path("library").rglob("*.md"))), 1)    # 改好之后旧的删了

    def test_held_as_sensitive(self):
        self.check(self.doc("venv 用法", extra=f"身份证 {VALID_ID}"))


class LinkCliTest(LinkCase):
    run_cli = test_linktags.LinkTagsCliTest.run_cli     # 只借工具方法；不把那个类导进来，免得它的用例在这里再跑一遍

    def test_prints_tags_from_text(self):
        """第 7 条：kb link 打印从网址旁边的文字里认出的标签。"""
        code, out = self.run_cli("rag 评测 https://a.example/1", "--topic", "工具")
        self.assertEqual(code or 0, 0, out)
        self.assertRegex(out, r"从文字里认出的标签：(?i:rag)、评测（https://a\.example/1）")
        code, out = self.run_cli("https://a.example/2", "--topic", "工具")
        self.assertNotIn("认出的标签", out)


class MergeIntoDocTest(KBCase):
    def test_normalized_and_capped(self):
        """第 9 条：并进来的标签和入库时一样归一化，连同已有的最多 10 个。"""
        self.store.meta_set("tag_aliases", json.dumps({"js": "JavaScript"}))
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(category="dev", tags=["甲"]))
        path = self.root / self.store.get(r["id"])["doc_path"]
        pipeline.update_frontmatter(path, {"tags": ["甲", "Python"]})
        new = ["js", "  python ", "PYTHON"] + [f"新{i}" for i in range(12)]
        self.assertTrue(pipeline.merge_into_doc(self.cfg, self.store.get(r["id"]), Options(tags=new), self.store))
        tags = pipeline.read_frontmatter(path)[0]["tags"]
        self.assertEqual(tags, ["甲", "Python", "JavaScript", *[f"新{i}" for i in range(7)]])


class SuggestionPrivacyTest(SuggestMixin, ServerCase):
    def test_private_examples_hidden_without_allow_private(self):
        """第 11 条：没有私密权限的管理令牌看不到私密文档的标题。"""
        tok, sha = server.new_token()
        self.store.token_add("boss", sha, "admin", False)
        self.tokens["boss"] = tok
        a, b = self.suggest(1), self.suggest(2)
        self.store._db.execute("UPDATE items SET privacy = 'local' WHERE id = ?", (b["id"],))
        self.store._db.commit()
        url = "/v1/admin/categories/suggestions"
        items = self.call("GET", url)[1]["suggestions"][0]["items"]
        self.assertEqual(sorted(i["id"] for i in items), sorted([a["id"], b["id"]]))
        (s,) = self.call("GET", url, token="boss")[1]["suggestions"]
        self.assertEqual([i["id"] for i in s["items"]], [a["id"]])
        self.assertEqual(s["count"], 2)                                          # 次数照旧：只是不列标题
        self.assertNotIn(b["title"], json.dumps(s, ensure_ascii=False))


if __name__ == "__main__":
    import unittest
    unittest.main()
