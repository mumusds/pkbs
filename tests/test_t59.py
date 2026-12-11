"""T59：抓取时把检查过的地址固定下来（DNS 重绑定）。不碰真实网络：域名解析和连接都换成假的，接到本机的测试服务上。"""
from __future__ import annotations

import http.client
import http.server
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

from kb import fetch

PUBLIC = "8.8.8.8"          # 只当作“外网地址”的字面值，不会真的连它
REAL_GAI = socket.getaddrinfo
REAL_CONNECT = socket.create_connection


class _Site:
    """本机的一个测试服务：记下每个请求的路径和 Host 头。routes：路径 → (状态码, 头, 正文)。"""

    def __init__(self, routes: dict[str, tuple[int, dict[str, str], bytes]] | None = None, tls: ssl.SSLContext | None = None):
        self.hits: list[tuple[str, str]] = []
        site = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                site.hits.append((self.path, self.headers.get("Host", "")))
                code, headers, body = (routes or {}).get(self.path, (200, {"Content-Type": "text/plain"}, b"x" * 300))
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        if tls:
            self.srv.socket = tls.wrap_socket(self.srv.socket, server_side=True)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _ai(ip: str, port):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]


class PinTest(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        p = mock.patch.dict(os.environ, env, clear=True)          # 环境变量里的代理会把请求送到外面去
        p.start()
        self.addCleanup(p.stop)
        self.inner = _Site()                                     # 扮演“内网服务”：一次也不应该被请求到
        self.addCleanup(self.inner.close)
        self.lookups: dict[str, int] = {}

    def gai(self, rebind: str = "", fixed: str = ""):
        """rebind：这个域名第一次解析给外网地址，之后给 127.0.0.1。fixed：这些域名（空格隔开）总是给外网地址。
        其余照常解析：测试里只有字面 IP，不会去查真的域名。"""
        def fake(host, port, *a, **k):
            self.lookups[host] = self.lookups.get(host, 0) + 1
            if host == rebind:
                return _ai(PUBLIC if self.lookups[host] == 1 else "127.0.0.1", port)
            if host in fixed.split():
                return _ai(PUBLIC, port)
            return REAL_GAI(host, port, *a, **k)
        return mock.patch.object(socket, "getaddrinfo", fake)

    def connect_to(self, site: _Site, calls: list):
        """把连到外网地址的连接接到本机的 site 上；按域名连接或连别的地址都记下来并拒绝，免得碰到真实网络。"""
        def fake(address, *a, **k):
            calls.append(tuple(address))
            if address[0] == PUBLIC:
                return REAL_CONNECT(("127.0.0.1", site.port), *a, **k)
            if address[0] == "127.0.0.1":
                return REAL_CONNECT(address, *a, **k)
            raise OSError(f"测试里不连 {address}")
        return mock.patch.object(socket, "create_connection", fake)

    def guard_on(self):
        return mock.patch.object(fetch, "GUARD_INTERNAL", True)

    # 1. 重绑定：第一次解析是外网，连接时变成本机

    def test_page_rebinding_refused(self):
        url = f"http://rebind.test:{self.inner.port}/admin"
        with self.guard_on(), self.gai(rebind="rebind.test"):
            with self.assertRaises(fetch.Forbidden) as cm:
                fetch.fetch(url, {"min_interval": 0})
        self.assertIn("拒绝抓取内网或本机地址", str(cm.exception))
        self.assertEqual(self.inner.hits, [])
        self.assertEqual(self.lookups["rebind.test"], 2)          # 先查一次，连接时又查一次，第二次就拒了

    def test_image_rebinding_refused(self):
        url = f"http://rebind.test:{self.inner.port}/a.png"
        with self.gai(rebind="rebind.test"):                      # 图片任何时候都查，不只在 kb serve 里
            with self.assertRaises(fetch.Forbidden):
                fetch.fetch_image(url, referer="http://page.test/", same_host="page.test")
        self.assertEqual(self.inner.hits, [])

    # 2. 正常解析：连的是查过的 IP，Host 头还是域名

    def test_connects_to_checked_ip(self):
        outer, calls = _Site(), []
        self.addCleanup(outer.close)
        with self.guard_on(), self.gai(fixed="pinned.test"), self.connect_to(outer, calls):
            data, final, _ctype, via = fetch.fetch("http://pinned.test/page", {"min_interval": 0})
        self.assertEqual((len(data), final, via), (300, "http://pinned.test/page", "direct"))
        self.assertEqual(calls, [(PUBLIC, 80)])
        self.assertEqual(outer.hits, [("/page", "pinned.test")])

    def test_image_connects_to_checked_ip(self):
        outer, calls = _Site({"/a.png": (200, {"Content-Type": "image/png"}, b"\x89PNG....")}), []
        self.addCleanup(outer.close)
        with self.gai(fixed="img.test"), self.connect_to(outer, calls):
            blob, ctype = fetch.fetch_image("http://img.test/a.png", referer="http://page.test/", same_host="page.test")
        self.assertEqual((blob, ctype), (b"\x89PNG....", "image/png"))
        self.assertEqual(calls, [(PUBLIC, 80)])

    def test_not_pinned_outside_serve(self):
        """不在 kb serve 里（命令行入库）时网页照旧按域名连接；图片“同一主机放行”的例外照旧。"""
        site = _Site({"/a.png": (200, {"Content-Type": "image/png"}, b"img")})
        self.addCleanup(site.close)
        data, *_ = fetch.fetch(f"http://127.0.0.1:{site.port}/p", {"min_interval": 0})
        self.assertEqual(len(data), 300)
        blob, _ = fetch.fetch_image(f"http://127.0.0.1:{site.port}/a.png", same_host="127.0.0.1")
        self.assertEqual(blob, b"img")

    # 3. HTTPS：TCP 连到查过的 IP，证书和 SNI 用域名

    def test_https_uses_hostname_for_tls(self):
        seen: dict[str, object] = {}

        class Sock:
            def setsockopt(self, *a):
                pass

            def close(self):
                pass

        class Ctx:
            verify_mode, check_hostname = ssl.CERT_REQUIRED, True       # 3.11 的 http.client 建连接时会读这两个

            def wrap_socket(self, sock, server_hostname=None):
                seen["sni"] = server_hostname
                return sock

        def connect(address, *a, **k):
            seen["addr"] = tuple(address)
            return Sock()

        with self.gai(fixed="tls.test"), mock.patch.object(socket, "create_connection", connect):
            conn = fetch._PinnedHTTPS("tls.test", 443, context=Ctx())
            conn.connect()
        self.assertEqual(seen, {"addr": (PUBLIC, 443), "sni": "tls.test"})

    @unittest.skipUnless(shutil.which("openssl"), "没有 openssl，造不了测试证书")
    def test_https_real_handshake_checks_hostname(self):
        """本机起一个 HTTPS 服务，证书只写 tls.test：连到 IP 也能按域名验过；换个域名就验不过。"""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        cert, key = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                        "-days", "2", "-subj", "/CN=tls.test", "-addext", "subjectAltName=DNS:tls.test"],
                       check=True, capture_output=True)
        sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        sctx.load_cert_chain(cert, key)
        site = _Site(tls=sctx)
        self.addCleanup(site.close)
        cctx = ssl.create_default_context(cafile=cert)
        calls: list = []
        with self.gai(fixed="tls.test other.test"), self.connect_to(site, calls):
            conn = fetch._PinnedHTTPS("tls.test", 443, context=cctx, timeout=5)
            conn.request("GET", "/x")
            self.assertEqual(conn.getresponse().read(), b"x" * 300)
            conn.close()
            bad = fetch._PinnedHTTPS("other.test", 443, context=cctx, timeout=5)
            with self.assertRaises(ssl.SSLCertVerificationError):
                bad.request("GET", "/x")
            bad.close()
        self.assertEqual(calls, [(PUBLIC, 443), (PUBLIC, 443)])
        self.assertEqual(site.hits, [("/x", "tls.test")])

    def test_https_handler_picks_pinned_connection(self):
        h = fetch._PinnedHTTPSHandler(lambda host: True)
        with mock.patch.object(h, "do_open", lambda cls, req, **kw: cls):
            self.assertIs(h.https_open(urllib.request.Request("https://tls.test/")), fetch._PinnedHTTPS)
            req = urllib.request.Request("https://tls.test/")
            req.set_proxy("127.0.0.1:3128", "https")
            self.assertIs(h.https_open(req), http.client.HTTPSConnection)

    # 4. 走代理时不固定：本机的代理（127.0.0.1）照样能用，目标域名交给代理去解析

    def test_proxy_not_pinned(self):
        proxy = _Site()
        self.addCleanup(proxy.close)
        with self.guard_on(), self.gai():
            data, *_ = fetch._open("http://far.test/page", 5, "ua", proxy=f"http://127.0.0.1:{proxy.port}")
        self.assertEqual(len(data), 300)
        self.assertEqual(proxy.hits, [("http://far.test/page", "far.test")])
        self.assertNotIn("far.test", self.lookups)

    # 5. 跳转到内网地址：直接报错，不去试代理和备用抓取接口

    def test_redirect_to_internal_does_not_try_proxies(self):
        outer = _Site({"/jump": (302, {"Location": f"http://127.0.0.1:{self.inner.port}/secret"}, b"")})
        proxy, calls = _Site(), []
        self.addCleanup(outer.close)
        self.addCleanup(proxy.close)
        cfg = {"min_interval": 0, "proxies": [f"http://127.0.0.1:{proxy.port}"],
               "fallback": [{"name": "fb", "url": f"http://127.0.0.1:{proxy.port}/?u={{url_encoded}}"}]}
        with self.guard_on(), self.gai(fixed="pinned.test"), self.connect_to(outer, calls):
            with self.assertRaises(fetch.Forbidden):
                fetch.fetch("http://pinned.test/jump", cfg)
        self.assertEqual(outer.hits, [("/jump", "pinned.test")])
        self.assertEqual((self.inner.hits, proxy.hits), ([], []))

    def test_fallback_host_itself_may_be_internal(self):
        """备用抓取接口可以在内网（规格 3）：它自己的主机不固定、不拒绝。"""
        fb = _Site()
        self.addCleanup(fb.close)
        cfg = {"min_interval": 0, "fallback": [{"name": "fb", "url": f"http://127.0.0.1:{fb.port}/?u={{url_encoded}}"}]}
        blocked = _Site({"/p": (403, {}, b"")})
        calls: list = []
        self.addCleanup(blocked.close)
        with self.guard_on(), self.gai(fixed="pinned.test"), self.connect_to(blocked, calls):
            data, final, _ctype, via = fetch.fetch("http://pinned.test/p", cfg)
        self.assertEqual((len(data), final, via), (300, "http://pinned.test/p", "fb"))
        self.assertEqual(len(fb.hits), 1)


if __name__ == "__main__":
    unittest.main()
