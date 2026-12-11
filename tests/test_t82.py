"""T82：路由表和 405、错误带 code、kb serve 的输出走 logging、命令行解析器分组、依赖下限。规格：docs/10 的 T82。
网页那一半（latest、poll、换页面时关对话框和抽屉）在 tests/test_e2e.py 的 WebPlumbingE2E。"""
from __future__ import annotations

import contextlib
import inspect
import io
import logging
import re
import tomllib
import unittest
import unittest.mock
from pathlib import Path

from kb import __main__ as cli
from kb import search, server
from kb.search import KBError
from tests.test_server import ServerCase

ROOT = Path(__file__).resolve().parent.parent


class RouteTableTest(ServerCase):
    def test_wrong_method_is_405_with_allow(self):
        iid = self.upload("a.md", self.doc(), no_llm=True, category="dev")[1]["results"][0]["id"]
        for method, path, allow in (("DELETE", "/v1/find", "POST"), ("POST", "/v1/me", "GET"), ("PUT", "/v1/add", "POST"),
                                    ("POST", f"/v1/items/{iid}", "DELETE, GET"), ("GET", f"/v1/items/{iid}/edit", "POST"),
                                    ("PUT", "/v1/reminders", "DELETE, GET, POST"), ("POST", "/v1/health", "GET"),
                                    ("PUT", "/v1/session", "DELETE, POST")):
            code, out, headers = self.call(method, path, {} if method != "GET" else None)
            with self.subTest(method=method, path=path):
                self.assertEqual((code, out["code"], headers["Allow"]), (405, "method_not_allowed", allow))
                self.assertIn(method, out["error"])
        code, out, headers = self.call("GET", "/v1/nothing-here")
        self.assertEqual((code, out, headers["Allow"]), (404, {"error": "没有这个接口", "code": "not_found"}, None))
        self.assertEqual(self.call("GET", "/v1/admin")[0], 404)
        self.assertEqual(self.call("GET", "/v1/nothing-here", token=None)[0], 401)             # 先看令牌，再看路径和方法

    def test_every_error_has_a_code(self):
        self.assertEqual(self.call("GET", "/v1/me", token=None)[1]["code"], "unauthorized")
        self.assertEqual(self.call("GET", "/v1/admin/overview", token="writer")[1]["code"], "forbidden")
        self.assertEqual(self.call("GET", "/v1/items/abcdef0123")[1]["code"], "not_found")
        code, out, _ = self.call("POST", "/v1/find", {"query": "x", "n": "很多"})
        self.assertEqual((code, out["code"]), (400, "bad_request"))
        self.assertTrue(out["error"])                                       # 给人看的那一句还在
        with unittest.mock.patch.object(self.app, "status", side_effect=RuntimeError("内部细节")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code, out, _ = self.call("GET", "/v1/status")
        self.assertEqual((code, out), (500, {"error": "服务器内部错误", "code": "internal"}))
        self.assertIn("[error] RuntimeError: 内部细节", err.getvalue())

    def test_error_names(self):
        self.assertEqual(search.error_name(KBError("x")), "bad_request")
        self.assertEqual(search.error_name(KBError("x", 409)), "conflict")
        self.assertEqual(search.error_name(KBError("x", 409, name="vault_locked")), "vault_locked")
        self.assertEqual((search.error_name(418), search.error_name(599)), ("bad_request", "internal"))
        used = set(map(int, re.findall(r"KBError\([^\n]*?, (\d{3})\)", "".join(p.read_text(encoding="utf-8") for p in (ROOT / "kb").glob("*.py")))))
        self.assertGreater(len(used), 10)
        self.assertEqual(used - set(search.ERROR_NAMES), set())             # 代码里用到的状态码都有名字

    def test_idempotent_requests_still_replay(self):
        body = {"filename": "i.md", "content_b64": __import__("base64").b64encode(self.doc("幂等").encode()).decode(), "no_llm": True, "category": "dev"}
        a = self.call("POST", "/v1/add", body, token="writer", headers={"Idempotency-Key": "k-82"})
        b = self.call("POST", "/v1/add", body, token="writer", headers={"Idempotency-Key": "k-82"})
        self.assertEqual((a[0], b[0], a[1], a[2]["Idempotent-Replay"], b[2]["Idempotent-Replay"]), (200, 200, b[1], None, "true"))
        self.assertEqual(len(self.store.list("archived")), 1)

    def test_table_is_unambiguous(self):
        """同一个方法、同一个路径只对得上一行：表里的先后不影响结果。"""
        paths = ["/v1/me", "/v1/recent", "/v1/items/abcd", "/v1/items/abcdef0123", "/v1/items/abcdef0123/edit", "/v1/items/abcdef0123/restore",
                 "/v1/items/abcd/related", "/v1/items/abcd/versions", "/v1/items/abcd/versions/20261211-101010", "/v1/items/abcd/assets/a.png",
                 "/v1/items/abcd/release", "/v1/find", "/v1/docs/dev/a.md", "/v1/topics", "/v1/review", "/v1/repos", "/v1/links", "/v1/tags",
                 "/v1/vault", "/v1/vault/items", "/v1/vault/items/abc", "/v1/reminders", "/v1/reminders/ab12", "/v1/import/preview", "/v1/add",
                 "/v1/jobs/abc", "/v1/status", "/v1/admin/overview", "/v1/admin/items/abcd/edit"]
        for path in paths:
            hits = [fn.__name__ for methods, pattern, fn in server.ROUTES if pattern.fullmatch(path)]
            with self.subTest(path=path):
                self.assertEqual(len(hits), 1, hits)
        self.assertEqual(len({fn.__name__ for _, _, fn in server.ROUTES}), len(server.ROUTES))
        self.assertLess(len(inspect.getsource(server.make_handler).split("def _handle")[1].split("def do_GET")[0].splitlines()), 70)


class LoggingTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(server.log.setLevel, server.log.level)

    def lines(self, level):
        server.log.setLevel(level)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.call("GET", "/v1/me")
            with unittest.mock.patch.object(self.app, "status", side_effect=RuntimeError("坏了")):
                self.call("GET", "/v1/status")
        return err.getvalue().splitlines()

    def test_levels(self):
        got = self.lines(logging.INFO)
        self.assertRegex(got[0], r"^\d\d:\d\d:\d\d admin GET /v1/me 200$")           # 格式和以前的 print 一样
        self.assertEqual(got[1], "[error] RuntimeError: 坏了")
        self.assertRegex(got[2], r"^\d\d:\d\d:\d\d admin GET /v1/status 500$")
        self.assertEqual(self.lines(logging.WARNING), ["[error] RuntimeError: 坏了"])    # 不要请求行，出错的还在
        self.assertFalse(server.log.propagate)
        self.assertEqual(len(server.log.handlers), 1)

    def test_bad_level_and_option(self):
        with self.assertRaises(KBError) as cm:
            server.serve(self.cfg, self.store, "127.0.0.1", 0, log_level="verbose")
        self.assertIn("日志级别只能是", str(cm.exception))
        args = cli.build_parser().parse_args(["serve", "--log-level", "warning"])
        self.assertEqual(args.log_level, "warning")
        self.assertIsNone(cli.build_parser().parse_args(["serve"]).log_level)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            cli.build_parser().parse_args(["serve", "--log-level", "loud"])


class ParserTest(unittest.TestCase):
    ORDER = ["add", "watch", "refresh", "status", "approve", "release", "remove", "trash", "move", "edit", "reprocess", "cleanup", "find", "read",
             "serve", "token", "init", "doctor", "backup", "restore", "memo", "link", "recent", "vault", "remind", "retry", "daemon", "publish",
             "pull", "stats", "eval", "mcp", "topics", "repos", "links", "review", "related", "tags", "sync"]

    def test_same_commands_in_the_same_order(self):
        ap = cli.build_parser()
        sub = next(a for a in ap._actions if hasattr(a, "choices") and a.choices and "add" in a.choices)
        self.assertEqual(list(sub.choices), self.ORDER)                      # kb --help 里的顺序没变
        for name, p in sub.choices.items():
            with self.subTest(cmd=name):
                self.assertTrue(name == "restore" or callable(p.get_default("fn")), name)     # restore 在 main() 里单独处理

    def test_build_parser_is_short_now(self):
        self.assertLess(len(inspect.getsource(cli.build_parser).splitlines()), 15)
        groups = [n for n in dir(cli) if n.startswith("_parser_")]
        self.assertEqual(len(groups), 7)
        for n in groups:
            self.assertLess(len(inspect.getsource(getattr(cli, n)).splitlines()), 90, n)


class DependencyTest(unittest.TestCase):
    def test_every_optional_dependency_has_a_floor(self):
        extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
        for name, deps in extras.items():
            for d in deps:
                if d in ("build", "twine"):
                    continue
                with self.subTest(extra=name, dep=d):
                    self.assertRegex(d, r"^[a-z0-9\[\]_-]+>=\d+(\.\d+)+$")
        every = set(extras["web"]) | set(extras["pdf"]) | set(extras["docx"]) | set(extras["vault"])
        self.assertEqual(set(extras["all"]), every)
        self.assertEqual(set(extras["dev"]), every | {"build", "twine"})


if __name__ == "__main__":
    unittest.main()
