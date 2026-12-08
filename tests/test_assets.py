"""T6a：正文图片存到本地。规格：docs/04-PIPELINE.md 9.1、docs/05-API.md 5.5。"""
import contextlib
import io
import shutil
import threading
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from kb import assets, doctor, fetch, manage, pipeline
from kb.search import KBError
from kb.pipeline import Options, process_source
from tests.support import KBCase
from tests.test_server import ServerCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x01" * 64
GIF = b"GIF89a" + b"\x02" * 64
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
OTHER = "<p>" + "Redis 的 appendonly 打开以后每条写命令都会追加到文件里，重启时靠重放恢复数据，fsync 策略决定最多丢多少。" * 6 + "</p>"
PARA = "<p>" + "用 python -m venv 建一个虚拟环境，再用 pip 安装依赖，这样不同项目互不干扰。" * 6 + "</p>"


class Site:
    """本机的小网站：页面和图片。记下每张图片被请求了几次。"""

    def __init__(self):
        self.pages, self.files, self.hits = {}, {}, {}
        site = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                if path in site.pages:
                    return self.reply(200, "text/html; charset=utf-8", site.pages[path].encode())
                if path == "/jump.png":
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{site.port}/a.png")
                    self.end_headers()
                    return
                if path in site.files:
                    site.hits[path] = site.hits.get(path, 0) + 1
                    ctype, data, need_referer = site.files[path]
                    if need_referer and not (self.headers.get("Referer") or "").startswith(site.base):
                        return self.reply(403, "text/plain", b"hotlink")
                    return self.reply(200, ctype, data)
                self.reply(404, "text/plain", b"no")

            def reply(self, code, ctype, data):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def page(self, path, imgs, title="venv 用法", para=PARA):
        tags = "".join(f'<p><img src="{u}" alt="图{i}"></p>{para}' for i, u in enumerate(imgs, 1))
        self.pages[path] = f"<html><head><title>{title}</title></head><body><article><h1>{title}</h1>{para}{tags}</article></body></html>"
        return self.base + path

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class SiteMixin:
    def start_site(self):
        self.site = Site()
        self.addCleanup(self.site.close)
        self.site.files.update({"/a.png": ("image/png", PNG, False), "/b.jpg": ("image/jpeg", JPG, False),
                                "/c.gif": ("image/gif", GIF, False), "/same.png": ("image/png", PNG, False),
                                "/big.png": ("image/png", PNG + b"\x00" * (2 * 1024 * 1024), False),
                                "/vec.png": ("image/svg+xml", SVG, False), "/fake.png": ("image/png", SVG, False),
                                "/page.png": ("text/html", b"<html>login</html>", False),
                                "/guarded.png": ("image/png", PNG, True)})

    def add(self, url, **kw):
        r = process_source(self.cfg, self.store, url, Options(category="dev", **kw))
        self.assertEqual(r["status"], "archived", r)
        return r

    def layers(self, r):
        meta, body = pipeline.read_frontmatter(self.root / r["path"])
        src = self.root / meta["source_file"]
        return meta, body, src, assets.index(src)


class LocalizeTest(SiteMixin, KBCase):
    extra_toml = "[fetch]\nmin_interval = 0\nimage_max_mb = 1\n"

    def setUp(self):
        super().setUp()
        self.start_site()

    def test_saves_images_and_leaves_body_alone(self):
        r = self.add(self.site.page("/p", ["/a.png", "img/../b.jpg", self.site.base + "/c.gif"]))
        meta, body, src, idx = self.layers(r)
        self.assertEqual(meta["assets"], 3)
        folder = assets.assets_dir(src)
        self.assertEqual(folder.name, src.name.split(".")[0] + ".assets")
        self.assertEqual(folder.parent, self.cfg.path("sources"))
        self.assertEqual(idx["page"], self.site.base + "/p")
        entries = idx["images"]
        self.assertEqual(set(entries), {self.site.base + p for p in ("/a.png", "/b.jpg", "/c.gif")})
        for url, data, kind in ((self.site.base + "/a.png", PNG, "image/png"), (self.site.base + "/b.jpg", JPG, "image/jpeg"),
                                (self.site.base + "/c.gif", GIF, "image/gif")):
            e = entries[url]
            self.assertRegex(e["file"], assets.NAME)
            self.assertEqual((folder / e["file"]).read_bytes(), data)
            self.assertEqual((e["bytes"], e["type"]), (len(data), kind))
        self.assertEqual(body.count("!["), 3, body)
        for p in ("/a.png", "/b.jpg", "/c.gif"):
            self.assertIn(f"]({self.site.base}{p})", body)                          # 正文一个字不改：还是远程地址
        self.assertNotIn(".assets", body)
        self.assertFalse([n for n in r.get("reasons", []) if "图片" in n])

    def test_same_content_stored_once(self):
        r = self.add(self.site.page("/p", ["/a.png", "/same.png"]))
        meta, _, src, idx = self.layers(r)
        self.assertEqual(meta["assets"], 2)
        self.assertEqual(len({e["file"] for e in idx["images"].values()}), 1)
        self.assertEqual(len([f for f in assets.assets_dir(src).iterdir() if f.suffix == ".png"]), 1)

    def test_rejects_do_not_block_ingest(self):
        r = self.add(self.site.page("/p", ["/a.png", "/big.png", "/vec.png", "/fake.png", "/page.png", "/missing.png",
                                           f"http://localhost:{self.site.port}/a.png", "/jump.png", "data:image/png;base64,AAAA"]))
        meta, _, src, idx = self.layers(r)
        self.assertEqual(meta["assets"], 1)
        err = {u.replace(self.site.base, ""): e.get("error") for u, e in idx["images"].items() if "error" in e}
        self.assertEqual(err, {"/big.png": "太大", "/vec.png": "类型不支持", "/fake.png": "类型不支持", "/page.png": "类型不支持",
                               "/missing.png": "下载失败", f"http://localhost:{self.site.port}/a.png": "下载失败",   # 别的主机的内网地址
                               "/jump.png": "下载失败"})                                                              # 跳转到内网地址
        self.assertEqual(len(list(assets.assets_dir(src).iterdir())), 2)             # 一张图 + 对照表
        self.assertIn("7 张图片没存下来（防盗链、超时或太大）", r["reasons"])

    def test_internal_images_refused_under_serve(self):
        old = fetch.GUARD_INTERNAL
        self.addCleanup(setattr, fetch, "GUARD_INTERNAL", old)
        self.site.page("/p", ["/a.png"])
        html = self.write("p.html", self.site.pages["/p"].replace('src="/a.png"', f'src="{self.site.base}/a.png"'))
        fetch.GUARD_INTERNAL = True                                    # 中心机上：同主机也不放行
        r = self.add(html)
        meta, _, src, idx = self.layers(r)
        self.assertNotIn("assets", meta)
        self.assertEqual(idx["images"][self.site.base + "/a.png"], {"error": "下载失败"})
        self.assertEqual(self.site.hits.get("/a.png", 0), 0)

    def test_referer_is_sent(self):
        r = self.add(self.site.page("/p", ["/guarded.png"]))
        self.assertEqual(self.layers(r)[0]["assets"], 1)

    def test_no_download_again_on_reprocess(self):
        url = self.site.page("/p", ["/a.png", "/big.png", "/missing.png"])
        self.add(url)
        self.site.files["/missing.png"] = ("image/png", PNG + b"\x07", False)
        r = self.add(url, force=True)
        self.assertEqual(self.site.hits["/a.png"], 1)                  # 存过的不再下载
        self.assertEqual(self.site.hits["/big.png"], 1)                # 太大的也不再试
        self.assertEqual(self.layers(r)[0]["assets"], 2)               # 上次临时失败的这次补上了

    def test_body_same_as_without_images(self):
        url = self.site.page("/p", ["/a.png", "/b.jpg"])
        with_images = self.layers(self.add(url))[1]
        self.cfg["fetch"]["images"] = False
        self.assertEqual(self.layers(self.add(url, force=True))[1], with_images)

    def test_private_ranges_refused(self):
        for bad in ("http://100.64.0.1/a.png", "http://10.0.0.8/a.png", "http://192.168.1.1/a.png", "http://[::1]/a.png",
                    "file:///etc/passwd", "ftp://a.example/a.png"):
            with self.assertRaises(Exception, msg=bad) as cm:
                fetch.fetch_image(bad, same_host="127.0.0.1", timeout=1)
            self.assertIsInstance(cm.exception, (fetch.FetchBlocked, KBError), bad)

    def test_no_fallback_no_proxy(self):
        self.cfg["fetch"]["proxies"] = ["http://127.0.0.1:9"]
        self.cfg["fetch"]["fallback"] = [{"name": "x", "url": "http://127.0.0.1:9/{url}"}]
        page = self.site.page("/p", ["/a.png"])
        src = self.cfg.path("sources") / "0123456789abcdef.html"
        with mock.patch.object(fetch, "fetch", side_effect=AssertionError("不该走抓页面的那条路")), \
                mock.patch.object(fetch, "_open", side_effect=AssertionError("不该走代理")):
            saved, failed, notes = assets.localize(self.cfg, f"![图]({self.site.base}/a.png)", page, src, private=True)
        self.assertEqual((saved, failed, notes), (1, 0, []))

    def test_plain_remove_keeps_assets(self):
        r = self.add(self.site.page("/p", ["/a.png"]))
        folder = assets.assets_dir(self.layers(r)[2])
        manage.remove_item(self.cfg, self.store, r["id"])
        self.assertTrue((folder / "index.json").is_file())

    def test_per_doc_limit(self):
        self.cfg["fetch"]["images_per_doc"] = 2
        r = self.add(self.site.page("/p", ["/a.png", "/b.jpg", "/c.gif"]))
        meta, _, _, idx = self.layers(r)
        self.assertEqual(meta["assets"], 2)
        self.assertEqual(idx["images"][self.site.base + "/c.gif"], {"error": "超过上限"})
        self.assertNotIn("/c.gif", self.site.hits)

    def test_switch_off(self):
        self.cfg["fetch"]["images"] = False
        r = self.add(self.site.page("/p", ["/a.png"]))
        meta, _, src, _ = self.layers(r)
        self.assertNotIn("assets", meta)
        self.assertFalse(assets.assets_dir(src).exists())
        self.assertEqual(self.site.hits, {})

    def test_images_inside_code_are_ignored(self):
        text = "正文 ![甲](http://a.example/1.png)\n\n```md\n![乙](http://a.example/2.png)\n```\n\n![丙](pic/3.png \"标题\") ![丁](<http://a.example/4.png>)"
        self.assertEqual(assets.image_urls(text, "http://b.example/x/y.html"),
                         [("http://a.example/1.png", "http://a.example/1.png"), ("pic/3.png", "http://b.example/x/pic/3.png"),
                          ("http://a.example/4.png", "http://a.example/4.png")])

    def test_sniff(self):
        self.assertEqual([assets.sniff(d) for d in (PNG, JPG, GIF, b"RIFF\x00\x00\x00\x00WEBPVP8 ", SVG, b"")],
                         ["image/png", "image/jpeg", "image/gif", "image/webp", None, None])

    def test_purge_removes_assets_and_doctor_notices_loss(self):
        r = self.add(self.site.page("/p", ["/a.png", "/b.jpg"]))
        _, _, src, idx = self.layers(r)
        folder = assets.assets_dir(src)
        def check():
            rep, out = doctor.Report(), io.StringIO()
            with contextlib.redirect_stdout(out):
                doctor.check_layers(self.cfg, rep, full=True)
            return rep.fail, out.getvalue()

        self.assertEqual(check()[0], 0)
        (folder / idx["images"][self.site.base + "/a.png"]["file"]).unlink()
        fail, out = check()
        self.assertEqual(fail, 1, out)
        self.assertIn("正文图片少了 1 张", out)
        manage.remove_item(self.cfg, self.store, r["id"], purge=True)
        self.assertFalse(folder.exists())
        self.assertFalse(src.exists())


class AssetsApiTest(SiteMixin, ServerCase):
    extra_toml = ServerCase.extra_toml + "[fetch]\nmin_interval = 0\n"

    def setUp(self):
        super().setUp()
        self.start_site()

    def get(self, path, token="reader"):
        req = urllib.request.Request(self.base + path, headers={"Authorization": "Bearer " + self.tokens[token]} if token else {})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e.headers

    def test_serves_image_and_lists_assets(self):
        r = self.add(self.site.page("/p", ["/a.png", "/missing.png"]))
        code, d, _ = self.call("GET", f"/v1/items/{r['id']}")
        self.assertEqual(code, 200)
        self.assertEqual(self.call("GET", f"/v1/admin/items/{r['id']}")[1]["assets"], d["assets"])
        key = self.site.base + "/a.png"
        self.assertEqual(list(d["assets"]), [key])                     # 键是正文里写的地址；没存下来的不列
        name = d["assets"][key]
        code, data, h = self.get(f"/v1/items/{r['id']}/assets/{name}")
        self.assertEqual((code, data), (200, PNG))
        self.assertEqual(h["Content-Type"], "image/png")
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertEqual(h["Cache-Control"], "private, max-age=86400")
        for bad in ("index.json", "000000000000.png", "..%2F" + name, name + "x"):
            self.assertEqual(self.get(f"/v1/items/{r['id']}/assets/{bad}")[0], 404, bad)
        self.assertEqual(self.get(f"/v1/items/{r['id']}/assets/{name}", token=None)[0], 401)
        rel = (self.root / r["path"]).relative_to(self.cfg.path("library"))          # 检索版：这里直接拿正文版顶替，不跑生成
        ready = self.cfg.path("ready") / rel
        ready.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.root / r["path"], ready)
        code, d, _ = self.call("GET", "/v1/docs/" + urllib.parse.quote(rel.as_posix()) + "?all=1", token="reader")
        self.assertEqual(code, 200)
        self.assertEqual((d["id"], d["assets"]), (r["id"], {key: name}))

    def test_image_of_another_doc_is_refused(self):
        a = self.add(self.site.page("/p", ["/a.png"]))
        b = self.add(self.site.page("/q", ["/b.jpg"], title="Redis 持久化", para=OTHER))
        name = self.call("GET", f"/v1/items/{a['id']}")[1]["assets"][self.site.base + "/a.png"]
        self.assertEqual(self.get(f"/v1/items/{b['id']}/assets/{name}")[0], 404)

    def test_private_doc_needs_private_permission(self):
        r = self.add(self.site.page("/p", ["/a.png"]), private=True, no_llm=True)
        name = self.call("GET", f"/v1/items/{r['id']}")[1]["assets"][self.site.base + "/a.png"]
        self.assertEqual(self.get(f"/v1/items/{r['id']}/assets/{name}", token="reader")[0], 403)
        self.assertEqual(self.get(f"/v1/items/{r['id']}/assets/{name}", token="admin")[0], 200)

    def test_doc_without_images(self):
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(category="dev"))
        self.assertEqual(self.call("GET", f"/v1/items/{r['id']}")[1]["assets"], {})
