"""T78：服务不被一条输入、一批连接拖死。规格：docs/10 的 T78。"""
from __future__ import annotations

import contextlib
import http.server
import io
import json
import os
import socket
import sqlite3
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from kb import assets, client, convert, doctor, fetch, media, remind, sensitive, server
from kb.config import Config
from kb.search import KBError
from tests.support import KBCase
from tests.test_server import ServerCase

SLOW = 8.0        # 每个坏输入最多给这么多秒。改之前这些输入要几分钟到几小时；机器再慢也差着两个数量级
N = 200_000


def timed(fn, *a):
    t = time.monotonic()
    fn(*a)
    return time.monotonic() - t


class RegexTest(unittest.TestCase):
    """第 1 条：坏输入不再让正则按平方、立方变慢。"""

    def test_credential_rule(self):
        for text in ("user: bob" + " " * N + "x", "user: bob " * 20000, "user: bob" + " \n" * 50000 + "x",
                     "账号 a" + "\t" * N + "密码"):
            self.assertLess(timed(sensitive.scan, text), SLOW, text[:20])
        # 规则没有变松也没有变紧
        hit = sensitive.scan("user: bob ,\n  password: Zx9kkLm2")
        self.assertEqual([(h.kind, h.text[h.secret[0] - h.start:h.secret[1] - h.start]) for h in hit], [("credential", "Zx9kkLm2")])
        self.assertEqual(sensitive.scan("user: bob\n\npassword: Zx9kkLm2")[0].kind, "password")   # 隔了一个空行：不算成对

    def test_remind_parse(self):
        for text in ("明天 " + " " * N + "x", "明天\n" * 50000, "每年" + " " * N + "3月", "后年" + "\n \n" * 30000 + "一月"):
            self.assertLess(timed(remind.parse, text), SLOW, text[:10])
        p = remind.parse("明天 9 点   开会\n带上电脑")
        self.assertEqual(p["text"], "开会 带上电脑")
        self.assertEqual(len(remind.parse("明天 9 点 " + "很长的内容" * 400)["text"]) <= remind.PARSE_MAX, True)

    def test_utf8_html(self):
        for text in ("<meta " * N, "<head " * N, "<meta charset" * N, "<META\n" * N):
            self.assertLess(timed(server.utf8_html, text), SLOW, text[:10])
        out = server.utf8_html('<html><head lang="zh"><META http-equiv="Content-Type" content="text/html; charset=gbk"><title>x</title></head>正文')
        self.assertEqual(out.decode(), '<html><head lang="zh"><meta charset="utf-8"><title>x</title></head>正文')
        self.assertTrue(server.utf8_html("没有头").decode().startswith('<meta charset="utf-8">'))
        late = "x" * (server.HEAD_PROBE + 10) + '<meta charset="gbk">'
        self.assertTrue(server.utf8_html(late).decode().endswith('<meta charset="gbk">'))     # 64 KB 之后的不动：那不是页面的编码声明

    def test_image_patterns(self):
        # 第二种每个开头都要往后看满 4096 个字符才知道不成，本来就是几亿步；20 万个在慢的 CI 机器上要 9 秒多，超过了 SLOW，所以用 5 万个
        for text in ("![" * N, "![a](" * 50000, "![a](x " * 50000, "![a](<x" * 50000):
            self.assertLess(timed(assets.IMG.findall, text), SLOW, text[:8])
            self.assertLess(timed(media.FAKE.findall, text), SLOW, text[:8])
        self.assertEqual(assets.IMG.findall('![图](https://a/b.png) ![](c.png "t") ![x](<d.png>) ![y]( e.png )'),
                         ["https://a/b.png", "c.png", "d.png", "e.png"])


class LimitsCase(ServerCase):
    """起真的 server.Server：连接有上限、有超时。"""
    extra_toml = "[serve]\nauto_sync_seconds = 0\nrequest_timeout = 1\nmax_connections = 4\nrate_per_minute = 1000\n"

    def setUp(self):
        super().setUp()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.httpd = server.Server(("127.0.0.1", 0), server.make_handler(self.app), 4)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def raw(self, data: bytes, wait: float = 6.0) -> bytes:
        s = socket.create_connection(self.httpd.server_address, timeout=wait)
        self.addCleanup(s.close)
        s.sendall(data)
        out = b""
        try:
            while chunk := s.recv(65536):
                out += chunk
        except TimeoutError:
            out += b"<<still open>>"
        return out

    def post(self, path: str, headers: str, body: bytes = b"", token: str = "admin") -> bytes:
        auth = f"Authorization: Bearer {self.tokens[token]}\r\n" if token else ""
        return self.raw(f"POST {path} HTTP/1.1\r\nHost: x\r\n{auth}{headers}\r\n".encode() + body)


class ConnectionTest(LimitsCase):
    def test_half_request_is_dropped(self):
        t = time.monotonic()
        self.assertEqual(self.raw(b"GET /v1/health HTTP/1.1\r\nHost: x\r\nX-Half"), b"")
        self.assertLess(time.monotonic() - t, 4)

    def test_idle_keepalive_is_closed(self):
        out = self.raw(b"GET /v1/health HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertIn(b"200 OK", out)
        self.assertNotIn(b"<<still open>>", out)              # 回完之后一秒没有下一个请求：服务器关了连接

    def test_connection_cap(self):
        held = [socket.create_connection(self.httpd.server_address, timeout=5) for _ in range(4)]
        for s in held:
            self.addCleanup(s.close)
        threading.Event().wait(0.2)
        out = self.raw(b"GET /v1/health HTTP/1.1\r\nHost: x\r\n\r\n")
        self.assertIn(b"503 Service Unavailable", out)
        self.assertIn("连接太多".encode(), out)
        self.assertEqual(self.httpd.refused, 1)
        threading.Event().wait(1.6)                              # 不说话的那四个到时被关，位置让出来
        self.assertEqual(self.call("GET", "/v1/health", token=None)[0], 200)

    def test_slow_body(self):
        out = self.post("/v1/add", "Content-Type: application/json\r\nContent-Length: 100000\r\n", b'{"memo": "')
        self.assertIn(b" 408 ", out.split(b"\r\n")[0])
        self.assertIn("没有在限定时间内传完".encode(), out)
        self.assertNotIn(b"<<still open>>", out)

    def test_read_deadline_counts_the_whole_body(self):
        handler = server.make_handler(self.app)
        h = handler.__new__(handler)
        h.timeout, h.close_connection = 0.2, False

        class Drip:                                              # 每次只给一个字节：单次读不超时，总的超
            def read1(self, n):
                threading.Event().wait(0.05)
                return b"x"

        h.rfile = Drip()
        with mock.patch.object(server, "UPLOAD_MIN_RATE", 10 ** 9):
            with self.assertRaises(KBError) as cm:
                h._read(1000)
        self.assertEqual(cm.exception.code, 408)
        self.assertTrue(h.close_connection)

    def test_session_body_is_small(self):
        out = self.post("/v1/session", "X-KB-Request: 1\r\nContent-Length: 70000\r\n", token=None)
        self.assertIn(b" 413 ", out.split(b"\r\n")[0])
        self.assertIn(b"Connection: close", out)               # 没读的正文不留在连接上

    def test_chunked_is_refused_and_closed(self):
        out = self.post("/v1/session", "X-KB-Request: 1\r\nTransfer-Encoding: chunked\r\n",
                        b'5\r\nhello\r\n0\r\n\r\nGET /v1/health HTTP/1.1\r\nHost: x\r\n\r\n', token=None)
        self.assertIn(b" 411 ", out.split(b"\r\n")[0])
        self.assertEqual(out.count(b"HTTP/1.1 "), 1)             # 后面那些字节没有被当成第二个请求
        self.assertNotIn(b"<<still open>>", out)


class InputTypeTest(ServerCase):
    """第 6 条：类型不对回 400 和一句中文，不出 500。"""

    def test_wrong_types(self):
        url = "https://example.com/a"
        for path, body, word in (
                ("/v1/add", {"url": url, "category": ["a"]}, "category"),
                ("/v1/add", {"url": url, "html": 5}, "html"),
                ("/v1/add", {"memo": {"a": 1}}, "memo"),
                ("/v1/add", {"urls": 5}, "urls"),
                ("/v1/import/preview", {"urls": 5}, "urls"),
                ("/v1/reminders/parse", {"text": "明天", "tz_offset": "abc"}, "tz_offset"),
                ("/v1/reminders/parse", {"text": "明天", "tz_offset": 10 ** 9}, "tz_offset")):
            code, out, _ = self.call("POST", path, body)
            self.assertEqual(code, 400, (path, body, out))
            self.assertIn(word, out["error"])
        self.assertEqual(self.call("POST", "/v1/reminders/parse", {"text": "明天 9 点", "tz_offset": -480})[0], 200)
        self.assertEqual(self.call("POST", "/v1/reminders/parse", {"text": "明天 9 点", "tz_offset": "-480"})[0], 200)
        self.assertEqual(self.call("POST", "/v1/reminders/parse", {"text": "明天 9 点"})[0], 200)

    def test_deep_json(self):
        import urllib.request
        deep = b"[" * 200000 + b"]" * 200000
        for path in ("/v1/add", "/mcp"):
            req = urllib.request.Request(self.base + path, data=b'{"a": ' + deep + b"}" if path == "/v1/add" else deep, method="POST",
                                         headers={"Authorization": "Bearer " + self.tokens["admin"], "Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req, timeout=30)
            self.assertEqual(cm.exception.code, 400, path)


class McpBatchTest(ServerCase):
    """第 5 条：一批里的每次工具调用都算进限流。"""
    extra_toml = "[serve]\nauto_sync_seconds = 0\nrate_per_minute = 5\n"

    def test_each_call_counts(self):
        batch = [{"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": "kb_topics", "arguments": {}}} for i in range(10)]
        code, out, _ = self.call("POST", "/mcp", batch, token="reader")
        self.assertEqual(code, 200)
        good = [r for r in out if "result" in r]
        bad = [r for r in out if "error" in r]
        self.assertEqual((len(good), len(bad)), (5, 5))
        self.assertEqual({r["error"]["code"] for r in bad}, {-32000})
        self.assertIn("过于频繁", bad[0]["error"]["message"])
        self.assertEqual([r["id"] for r in out], list(range(10)))
        self.assertEqual(self.call("POST", "/mcp", batch[:1], token="reader")[0], 429)       # 这一分钟的额度用完了

    def test_batch_size(self):
        batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(server.MCP_BATCH_MAX + 1)]
        self.assertEqual(self.call("POST", "/mcp", batch, token="admin")[0], 413)
        self.assertEqual(len(self.call("POST", "/mcp", batch[:-1], token="admin")[1]), server.MCP_BATCH_MAX)


class QueueLoopTest(ServerCase):
    """第 4 条：取任务出错，线程等一会儿再来，不退出；出错看得到。"""

    class Stop(BaseException):
        pass

    def test_loop_survives_store_errors(self):
        calls = []

        def flaky(sync=False):
            calls.append(1)
            if len(calls) <= 3:
                raise sqlite3.OperationalError("database is locked")
            if len(calls) == 4:
                seen.append(dict(self.app.loop_errors))
                seen.append(self.call("GET", "/v1/admin/overview")[1]["workers"])
                return None
            raise self.Stop

        seen: list = []
        err = io.StringIO()
        with mock.patch.object(self.app.store, "queue_next", flaky), mock.patch.object(self.app, "LOOP_RETRY", 0.01), \
                mock.patch.object(self.app._wake, "wait", lambda *_: None), contextlib.redirect_stderr(err):
            self.app._cleaned = time.time()
            with self.assertRaises(self.Stop):
                self.app._loop(False)
        self.assertEqual(len(calls), 5)
        self.assertEqual(seen[0]["queue"][0], 3)
        self.assertEqual(seen[1], {"queue": {"errors": 3, "last": "OperationalError: database is locked"}})
        self.assertEqual(self.app.loop_errors, {})               # 好了之后清掉
        self.assertEqual(err.getvalue().count("后台线程出错"), 1)   # 连着出错只说第 1、10、100… 次

    def test_doctor_flags_a_stuck_queue(self):
        self.store.queue_add("a" * 12, "add", "https://example.com/x", "x", "{}", "admin")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rep = doctor.Report()
            doctor.check_library(self.cfg, rep)
        self.assertNotIn("还没开始", out.getvalue())
        with self.store._lock:
            self.store._db.execute("UPDATE queue SET created_at = ?", (time.time() - 3600,))
            self.store._db.commit()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_library(self.cfg, doctor.Report())
        self.assertIn("有任务排了 60 分钟还没开始", out.getvalue().replace("59 分钟", "60 分钟"))


class Origin(http.server.BaseHTTPRequestHandler):
    """各种不老实的网站。"""
    seen: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        Origin.seen.append((self.path, self.headers.get("Authorization")))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/v1/topics")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/v1/topics":
            body = b'{"topics": []}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if self.path == "/declared":
            self.send_header("Content-Length", str(10 ** 9))
            self.end_headers()
            return
        self.end_headers()
        try:
            for _ in range(2000):
                self.wfile.write(b"x" * 65536)
                if self.path == "/drip":
                    threading.Event().wait(0.1)
        except OSError:
            pass


class OriginCase(unittest.TestCase):
    def setUp(self):
        Origin.seen = []
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Origin)
        self.url = f"http://127.0.0.1:{self.web.server_address[1]}"
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        env = {k: "" for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")}
        p = mock.patch.dict(os.environ, {**env, "no_proxy": "*", "NO_PROXY": "*"})
        p.start()
        self.addCleanup(p.stop)


class FetchCapTest(OriginCase):
    """第 3 条：抓取有大小和总时间的上限。"""

    def test_size_cap(self):
        t = time.monotonic()
        with self.assertRaises(fetch.PageTooBig) as cm:
            fetch._open(self.url + "/endless", 5, "ua", guard=False, limits=(1024 * 1024, 30))
        self.assertIn("超过 1 MB", str(cm.exception))
        self.assertLess(time.monotonic() - t, 5)

    def test_declared_size(self):
        with self.assertRaises(fetch.PageTooBig) as cm:
            fetch._open(self.url + "/declared", 5, "ua", guard=False, limits=(1024 * 1024, 30))
        self.assertIn("没有抓", str(cm.exception))

    def test_total_time(self):
        t = time.monotonic()
        with self.assertRaises(fetch.PageTooBig) as cm:
            fetch._open(self.url + "/drip", 5, "ua", guard=False, limits=(10 ** 9, 0.5))
        self.assertIn("还没传完", str(cm.exception))
        self.assertLess(time.monotonic() - t, 4)

    def test_limits_come_from_config_and_stop_retries(self):
        self.assertEqual(fetch._limits({}), (30 * 1024 * 1024, 120.0))
        self.assertEqual(fetch._limits({"max_mb": 2, "max_seconds": 9}), (2 * 1024 * 1024, 9.0))
        calls = []

        def opened(url, timeout, ua, proxy=None, **kw):
            calls.append((proxy, kw["limits"]))
            if proxy:
                raise fetch.PageTooBig("页面超过 2 MB，没有抓完")
            raise fetch.FetchBlocked("HTTP 429")

        cfg = {"max_mb": 2, "max_seconds": 9, "min_interval": 0, "proxies": ["http://p1.example:1", "http://p2.example:1"],
               "fallback": [{"url": "https://r.example/{url}"}]}
        with mock.patch.object(fetch, "_open", opened), mock.patch.object(fetch, "guard_url"):
            with self.assertRaises(fetch.PageTooBig):
                fetch.fetch("https://big.example/x", cfg)
        self.assertEqual(len(calls), 2)                          # 直连被拦，换第一个代理时发现太大：不再试别的线路
        self.assertEqual({c[1] for c in calls}, {(2 * 1024 * 1024, 9.0)})


class UnzipTest(unittest.TestCase):
    """第 7 条：文档解开有上限。"""

    def bomb(self, tmp: str, name: str = "word/document.xml") -> Path:
        p = Path(tmp) / "bomb.docx"
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, b"<a>" + b" " * (6 * 1024 * 1024) + b"</a>")
        return p

    def test_zip_read_stops_at_the_limit(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            p = self.bomb(tmp)
            self.assertLess(p.stat().st_size, 20000)
            with zipfile.ZipFile(p) as z:
                self.assertEqual(len(convert.zip_read(z, "word/document.xml")), 6 * 1024 * 1024 + 7)
                with self.assertRaises(convert.TooBig):
                    convert.zip_read(z, "word/document.xml", limit=1024 * 1024)
            with mock.patch.object(convert, "UNZIP_MAX", 1024 * 1024):
                with self.assertRaises(convert.TooBig) as cm:
                    convert.docx_to_markdown(p)
            self.assertIn("解开之后超过", str(cm.exception))
            other = self.bomb(tmp, "word/media/big.bin")             # 正文很小，别的文件很大：看目录里写的总大小
            with mock.patch.object(convert, "UNZIP_MAX", 1024 * 1024):
                with self.assertRaises(convert.TooBig):
                    convert._docx_guard(other)

    def test_error_text_is_plain(self):
        from kb.pipeline import error_text
        self.assertEqual(error_text(convert.TooBig("文档解开之后超过 200 MB，没有处理")), "文档解开之后超过 200 MB，没有处理")
        self.assertEqual(error_text(fetch.PageTooBig("页面超过 30 MB，没有抓完")), "页面超过 30 MB，没有抓完")


class ClientRedirectTest(OriginCase, KBCase):
    """第 8 条：命令行客户端不把令牌带到别的主机。"""

    def setUp(self):
        KBCase.setUp(self)
        OriginCase.setUp(self)

    def remote(self, url: str) -> Config:
        text = (self.root / "kb.toml").read_text(encoding="utf-8")
        (self.root / "kb.toml").write_text(f'[remote]\nurl = "{url}"\ntoken_env = "KB_T78_TOKEN"\n' + text, encoding="utf-8")
        return Config(self.root / "kb.toml")

    def test_cross_host_redirect_is_not_followed(self):
        cfg = self.remote(self.url)
        with mock.patch.dict(os.environ, {"KB_T78_TOKEN": "kb_secret_token"}):
            with self.assertRaises(KBError) as cm:
                client.call(cfg, "GET", "/redirect")
            self.assertIn("另一台主机（localhost）", str(cm.exception))
            self.assertEqual(Origin.seen, [("/redirect", "Bearer kb_secret_token")])      # 第二台没有收到任何请求
            self.assertEqual(client.call(cfg, "GET", "/v1/topics"), {"topics": []})

    def test_doctor_warns_about_plain_http(self):
        for url, warn in (("http://kb.example.com:8765", True), ("https://kb.example.com", False),
                          ("http://192.168.1.5:8765", False), ("http://kb.tail1234.ts.net:8765", False)):
            parts = __import__("urllib.parse").parse.urlsplit(url)
            self.assertEqual(parts.scheme == "http" and not doctor._plain_ok(parts.hostname), warn, url)
        src = Path(doctor.__file__).read_text(encoding="utf-8")
        self.assertIn("中心机的地址是明文 http", src)


if __name__ == "__main__":
    unittest.main()
