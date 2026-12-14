import base64
import json
import http.server
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from kb import server
from tests.support import VALID_ID, KBCase


class ServerCase(KBCase):
    """起一个真的服务。只有准备和工具方法，没有用例：别的测试类继承它，不会把 ServerTest 的用例再跑一遍。"""

    extra_toml = "[serve]\nauto_sync_seconds = 0\n"

    def setUp(self):
        super().setUp()
        self.tokens = {}
        for name, scope in (("admin", "admin"), ("writer", "write"), ("reader", "read")):
            tok, sha = server.new_token()
            self.store.token_add(name, sha, scope, name == "admin")
            self.tokens[name] = tok
        self.app = server.App(self.cfg, self.store)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(self.app))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def call(self, method, path, body=None, token="admin", headers=None):
        h = {"Content-Type": "application/json", **(headers or {})}
        if token:
            h["Authorization"] = "Bearer " + self.tokens[token]
        req = urllib.request.Request(self.base + path, method=method, headers=h,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}"), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), e.headers

    def upload(self, name, text, token="writer", **extra):
        return self.call("POST", "/v1/add", {"filename": name, "content_b64": base64.b64encode(text.encode()).decode(),
                                             **extra}, token=token)


class ServerTest(ServerCase):
    def test_auth_and_scopes(self):
        self.assertEqual(self.call("GET", "/v1/topics", token=None)[0], 401)
        self.assertEqual(self.call("GET", "/v1/topics", token="reader")[0], 200)
        self.assertEqual(self.upload("a.md", self.doc(), token="reader")[0], 403)
        self.assertEqual(self.call("GET", "/v1/admin/overview", token="writer")[0], 403)

    def test_session_login_requires_marker_header(self):
        code, _, _ = self.call("POST", "/v1/session", {"token": self.tokens["admin"]}, token=None)
        self.assertEqual(code, 403)
        code, who, headers = self.call("POST", "/v1/session", {"token": self.tokens["admin"]}, token=None,
                                       headers={"X-KB-Request": "1"})
        self.assertEqual((code, who["scope"]), (200, "admin"))
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertEqual(self.call("GET", "/v1/me", token=None, headers={"Cookie": cookie})[0], 200)
        # 用会话做写操作必须带标记头，防止别的网站借用登录状态
        self.assertEqual(self.call("POST", "/v1/find", {"query": "x"}, token=None, headers={"Cookie": cookie})[0], 403)

    def test_upload_is_processed_and_temp_file_removed(self):
        code, out, _ = self.upload("a.md", self.doc())
        self.assertEqual((code, out["counts"]), (200, {"archived": 1}))
        up = self.cfg.path("state").parent / "uploads"
        self.assertEqual([p for p in up.rglob("*") if p.is_file()], [])

    def test_sensitive_upload_is_held_then_released_from_admin(self):
        code, out, _ = self.upload("id.md", self.doc(extra=f"身份证 {VALID_ID}"))
        self.assertEqual(out["counts"], {"blocked_sensitive": 1})
        self.assertEqual(self.llm.requests, [])
        item = out["results"][0]["id"]
        pending = self.call("GET", "/v1/admin/items?status=pending")[1]
        self.assertEqual([i["status"] for i in pending["items"]], ["blocked_sensitive"])
        code, res, _ = self.call("POST", f"/v1/admin/items/{item}/release", {"action": "redact"})
        self.assertEqual((code, res["status"]), (200, "archived"))
        self.assertNotIn(VALID_ID, self.llm.sent())

    def test_admin_edit_move_delete(self):
        item = self.upload("a.md", self.doc())[1]["results"][0]["id"]
        self.assertEqual(self.call("POST", f"/v1/admin/items/{item}/edit", {"note": "网页上写的备注", "tags": "x，y"})[0], 200)
        detail = self.call("GET", f"/v1/admin/items/{item}")[1]
        self.assertEqual((detail["note"], detail["tags"]), ("网页上写的备注", ["x", "y"]))
        code, res, _ = self.call("POST", f"/v1/admin/items/{item}/move", {"category": "deploy"})
        self.assertEqual((code, res.get("category")), (200, "deploy"), res)
        self.assertEqual(self.call("DELETE", f"/v1/admin/items/{item}", token="writer")[0], 403)
        self.assertEqual(self.call("DELETE", f"/v1/admin/items/{item}")[0], 200)
        self.assertEqual(self.store.get(item)["status"], "removed")
        self.assertEqual(list(self.cfg.path("library").rglob("*.md")), [])

    def test_static_page_has_strict_csp_and_share_redirects(self):
        with urllib.request.urlopen(self.base + "/") as r:
            self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            opener.open(self.base + "/share?url=https%3A%2F%2Fexample.com%2Fa&title=T")
        self.assertEqual(ctx.exception.code, 303)
        self.assertEqual(ctx.exception.headers["Location"], "/?share=1&title=T&url=https%3A%2F%2Fexample.com%2Fa")
        ctx.exception.close()

    def test_writer_can_edit_body_and_delete_from_results(self):
        item = self.upload("a.md", self.doc())[1]["results"][0]["id"]
        self.assertEqual(self.call("GET", f"/v1/items/{item}", token="reader")[0], 403)
        code, d, _ = self.call("GET", f"/v1/items/{item}", token="writer")
        self.assertEqual(code, 200)
        self.assertTrue(d["body"].strip())
        code, res, _ = self.call("POST", f"/v1/items/{item}/edit",
                                 {"title": "新标题", "body": d["body"] + "\n补充一行。\n", "category": "deploy"}, token="writer")
        self.assertEqual((code, res.get("title"), res.get("category"), res.get("body_changed")), (200, "新标题", "deploy", True), res)
        d2 = self.call("GET", f"/v1/items/{item}", token="writer")[1]
        self.assertIn("补充一行。", d2["body"])
        self.assertEqual((d2["trust"], d2["category"]), ("own", "deploy"))
        recent = self.call("GET", "/v1/recent?n=5&type=note", token="reader")[1]["items"]
        self.assertEqual([i["id"] for i in recent], [item])
        self.assertEqual(self.call("GET", "/v1/recent?type=repo", token="reader")[1]["items"], [])
        self.assertEqual(self.call("DELETE", f"/v1/items/{item}", token="writer")[0], 200)
        self.assertEqual(self.store.get(item)["status"], "removed")
        self.assertEqual(self.call("GET", f"/v1/items/{item}", token="writer")[0], 404)

    def test_vault_stores_only_ciphertext(self):
        from kb import vault
        try:
            import nacl  # noqa: F401
        except ImportError:                    # 只有没装 PyNaCl 才跳过；别的错是真错
            self.skipTest("没有安装 PyNaCl")
        rec, code, keys = vault.create("correct horse battery")
        secret = "alice / hunter2-独一无二"
        self.assertEqual(self.call("GET", "/v1/vault", token="reader")[0], 403)                      # 只读令牌（Agent）碰不到
        self.assertEqual(self.call("GET", "/v1/vault", token="writer")[1], {"exists": False, "count": 0, "web_unlock": False})
        item = {**vault.seal(rec["pubkey"], vault.new_id(), secret), "label": "公司 VPN 账号"}
        self.assertEqual(self.call("POST", "/v1/vault/items", item, token="writer")[0], 409)        # 还没建
        self.assertEqual(self.call("POST", "/v1/vault/init", {**rec, "pubkey": "xx"}, token="writer")[0], 400)
        self.assertEqual(self.call("POST", "/v1/vault/init", rec, token="writer")[0], 200)
        self.assertEqual(self.call("POST", "/v1/vault/init", rec, token="writer")[0], 409)          # 不能重建
        self.assertEqual(self.call("POST", "/v1/vault/items", item, token="writer")[0], 200)
        self.assertEqual(self.call("POST", "/v1/vault/items", item, token="writer")[0], 409)
        self.assertEqual(self.call("POST", "/v1/vault/items", {**item, "id": "0123456789", "label": " "}, token="writer")[0], 400)
        self.assertEqual(self.call("POST", "/v1/vault/items", {**item, "id": "0123456789", "ct": "不是 base64"}, token="writer")[0], 400)
        # 按标签找；列表里没有密文
        rows = self.call("GET", "/v1/vault/items?q=vpn", token="writer")[1]["items"]
        self.assertEqual([(r["label"], "ct" in r) for r in rows], [("公司 VPN 账号", False)])
        self.assertEqual(self.call("GET", "/v1/vault/items?q=hunter2", token="writer")[1]["items"], [])   # 内容搜不到
        # 取回密文，在客户端解开
        st = self.call("GET", "/v1/vault?keys=1", token="writer")[1]
        self.assertNotIn("auth_hash", st["record"])
        k = vault.unlock(st["record"], "correct horse battery")
        got = self.call("GET", f"/v1/vault/items/{item['id']}", token="writer")[1]
        self.assertEqual(vault.decrypt(k, got), secret)
        # 明文不在数据库里，也没有进知识库、没有调用模型
        blob = (self.cfg.root / ".kb" / "state.db").read_bytes()
        for wal in (self.cfg.root / ".kb").glob("state.db-*"):
            blob += wal.read_bytes()
        self.assertNotIn(b"hunter2", blob)
        self.assertEqual((self.llm.requests, len(self.store.list())), ([], 0))
        # 换主密码：没有证明换不掉（光有令牌不行，管理令牌也不行）；有证明才行
        new = vault.rewrap(k, "another long password")
        self.assertEqual(self.call("POST", "/v1/vault/rekey", {**new, "auth": "AAAA"}, token="admin")[0], 403)
        self.assertEqual(self.call("POST", "/v1/vault/rekey", new, token="writer")[0], 200)
        st = self.call("GET", "/v1/vault?keys=1", token="writer")[1]
        self.assertEqual(vault.decrypt(vault.unlock(st["record"], "another long password"), got), secret)
        self.assertEqual(vault.decrypt(vault.unlock(st["record"], recovery=code), got), secret)    # 恢复码没变
        # 改标签、换内容、删除
        self.assertEqual(self.call("POST", f"/v1/vault/items/{item['id']}", {"label": "VPN"}, token="writer")[1]["label"], "VPN")
        self.assertEqual(self.call("POST", f"/v1/vault/items/{item['id']}", vault.encrypt(k, item["id"], "新内容"), token="writer")[1]["wrap"], "ak")
        self.assertEqual(vault.decrypt(k, self.call("GET", f"/v1/vault/items/{item['id']}", token="writer")[1]), "新内容")
        self.assertEqual(self.call("GET", "/v1/admin/overview")[1]["vault"], {"exists": True, "count": 1, "web_unlock": False, "updated_at": st["updated_at"]})
        self.assertTrue(self.call("DELETE", f"/v1/vault/items/{item['id']}", token="writer")[1]["deleted"])
        self.assertEqual(self.call("GET", f"/v1/vault/items/{item['id']}", token="writer")[0], 404)

    def test_reminders(self):
        tz = {"tz_offset": -480}
        code, p, _ = self.call("POST", "/v1/reminders/parse", {"text": "每月 1 号 备份路由器", **tz}, token="writer")
        self.assertEqual((code, p["recur"], p["text"]), (200, "monthly:1", "备份路由器"), p)
        self.assertEqual(self.call("POST", "/v1/reminders", {"text": "买牛奶", **tz}, token="writer")[0], 400)   # 没有时间
        # 认出的时间已经过了（T16）：parse 如实返回，创建时拒绝；手动给了时间的照存
        self.assertIs(p["in_past"], False)
        code, p2, _ = self.call("POST", "/v1/reminders/parse", {"text": "今天 0:00 回电话", **tz}, token="writer")
        self.assertEqual((code, p2["in_past"], p2["text"]), (200, True, "回电话"))
        code, e, _ = self.call("POST", "/v1/reminders", {"text": "今天 0:00 回电话", **tz}, token="writer")
        self.assertEqual(code, 400)
        self.assertRegex(e["error"], r"^这个时间已经过了（.+）。改个时间再存$")
        self.assertEqual(self.call("GET", "/v1/reminders", token="writer")[1]["todo"], 0)
        self.assertEqual(self.call("GET", "/v1/reminders", token="reader")[0], 403)                            # 只读令牌看不到
        code, r, _ = self.call("POST", "/v1/reminders", {"text": "半小时后 关火", **tz}, token="writer")
        self.assertEqual((code, r["text"], r["overdue"]), (200, "关火", False), r)
        past = time.time() - 60
        code, d, _ = self.call("POST", "/v1/reminders", {"text": "每天 吃药", "due": past, **tz}, token="writer")
        self.assertEqual((d["recur"], d["overdue"]), ("daily", True))
        out = self.call("GET", "/v1/reminders?which=due", token="writer")[1]
        self.assertEqual(([x["id"] for x in out["reminders"]], out["todo"], out["due"], out["push"]), ([d["id"]], 2, 1, False))
        # 重复的提醒点完成后排到下一次，仍然是未完成
        nxt = self.call("POST", f"/v1/reminders/{d['id']}", {"action": "done"}, token="writer")[1]
        self.assertEqual(nxt["status"], "todo")
        self.assertAlmostEqual(nxt["due_at"], past + 86400, delta=1)
        # 不重复的：完成、恢复、推迟、删除
        self.assertEqual(self.call("POST", f"/v1/reminders/{r['id']}", {"action": "done"}, token="writer")[1]["status"], "done")
        self.assertEqual(len(self.call("GET", "/v1/reminders", token="writer")[1]["reminders"]), 1)
        self.assertEqual(len(self.call("GET", "/v1/reminders?which=all&q=%E5%85%B3%E7%81%AB", token="writer")[1]["reminders"]), 1)
        self.assertEqual(self.call("POST", f"/v1/reminders/{r['id']}", {"action": "undo"}, token="writer")[1]["status"], "todo")
        s = self.call("POST", f"/v1/reminders/{r['id']}", {"action": "snooze", "minutes": 120}, token="writer")[1]
        self.assertAlmostEqual(s["due_at"], time.time() + 7200, delta=5)
        self.assertTrue(self.call("DELETE", f"/v1/reminders/{r['id']}", token="writer")[1]["deleted"])
        self.assertEqual(self.call("POST", f"/v1/reminders/{r['id']}", {"action": "done"}, token="writer")[0], 404)
        # 提醒不进知识库：没有新条目，没有调用模型
        self.assertEqual(self.llm.requests, [])
        self.assertEqual(self.call("GET", "/v1/admin/overview")[1]["remind"]["todo"], 1)
        # 到期推送：每条只推一次；hint 模式不带原文
        from kb import remind
        got = []
        class Hook(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200); self.end_headers()
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.cfg["remind"]["webhook"] = f"http://127.0.0.1:{srv.server_address[1]}/hook"
            self.store.reminder_update(d["id"], due_at=past)
            self.assertEqual((remind.tick(self.cfg, self.store), remind.tick(self.cfg, self.store)), (1, 0))
            self.assertEqual(got[0]["body"], "吃药")
            self.cfg["remind"]["content"] = "hint"
            remind.push(self.cfg, "机密内容")
            self.assertNotIn("机密", json.dumps(got[1], ensure_ascii=False))
        finally:
            self.cfg["remind"]["webhook"] = ""
            srv.shutdown()
            srv.server_close()

    def test_memo_bookmarks_and_later(self):
        # 备忘：不调用模型，原样保存；默认不出现在“最近”的笔记类型里，但能按类型列出
        code, out, _ = self.call("POST", "/v1/add", {"memo": "路由器后台密码在抽屉里\n第二行", "tags": "家"}, token="writer")
        self.assertEqual((code, out["counts"]), (200, {"archived": 1}), out)
        self.assertEqual(self.llm.requests, [])
        memo = out["results"][0]["id"]
        doc = self.cfg.root / self.store.get(memo)["doc_path"]
        self.assertIn("no_card: true", doc.read_text())
        self.assertIn("第二行", doc.read_text())
        self.assertEqual(self.call("POST", "/v1/add", {"memo": "路由器后台密码在抽屉里\n第二行"}, token="writer")[1]["counts"], {"unchanged": 1})
        self.assertEqual([i["id"] for i in self.call("GET", "/v1/recent?type=memo")[1]["items"]], [memo])
        # 网址：只存链接，同主题合并，重复的跳过
        links = {"bookmark": True, "topic": "工具", "links": [{"url": "https://example.com/a", "title": "甲"},
                                                           {"url": "https://example.com/b", "title": "乙", "note": "说明"}]}
        out = self.call("POST", "/v1/add", links, token="writer")[1]
        self.assertEqual((out["added"], out["duplicate"]), (2, 0), out)
        out = self.call("POST", "/v1/add", {**links, "links": links["links"] + [{"url": "https://example.com/c", "title": "丙"}]}, token="writer")[1]
        self.assertEqual((out["added"], out["duplicate"]), (1, 2))
        text = (self.cfg.root / self.store.get(out["results"][0]["id"])["doc_path"]).read_text()
        self.assertEqual(text.count("](https://example.com/"), 3)
        self.assertIn("— 说明", text)
        self.assertEqual(self.llm.requests, [])
        # 浏览器书签文件：按文件夹分主题
        bm = ('<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n<DT><H3>书签栏</H3>\n<DL><p>\n<DT><H3>开发</H3>\n<DL><p>\n'
              '<DT><A HREF="https://example.com/a" ADD_DATE="1">甲 &amp; 乙</A>\n<DT><A HREF="https://dev.example.org/x">文档</A>\n</DL><p>\n'
              '<DT><A HREF="https://news.example.org/">新闻</A>\n</DL><p>\n</DL><p>\n')
        out = self.upload("bookmarks.html", bm)[1]
        self.assertEqual((out["topics"], out["added"]), (2, 3), out)
        self.assertEqual(sorted(r["title"] for r in out["results"]), ["网址：开发", "网址：未分组"])
        pv = self.call("POST", "/v1/import/preview", {"urls": ["https://example.com/a", "https://nowhere.example/z"]}, token="writer")[1]
        self.assertEqual((pv["total"], pv["known"]), (2, 1))
        # 待看：加在文档上的标记
        item = self.upload("a.md", self.doc(), later=True)[1]["results"][0]["id"]
        self.assertEqual([i["id"] for i in self.call("GET", "/v1/recent?later=1")[1]["items"]], [item])
        self.assertEqual(self.call("POST", f"/v1/items/{item}/edit", {"later": "done"}, token="writer")[0], 200)
        self.assertEqual(self.call("GET", "/v1/recent?later=1")[1]["items"], [])
        self.assertEqual([i["later"] for i in self.call("GET", "/v1/recent?later=all")[1]["items"]], [2])
        self.assertEqual(self.call("POST", "/v1/add", {"memo": "x", "private": True}, token="writer")[0], 400)

    def test_memo_hint(self):
        """T17：像账号密码的备忘照存，只在返回里给一个类型名；不回显内容。"""
        secret = "阿里云测试机 47.98.12.6\nroot Xk9#mP2vLq"
        code, out, _ = self.call("POST", "/v1/add", {"memo": secret}, token="writer")
        r = out["results"][0]
        self.assertEqual((code, r["status"], r["hint"]), (200, "archived", "credential"))
        self.assertEqual(r["reasons"], ["内容里像是有账号密码。备忘以明文保存，这类内容更适合放进保险箱。"])
        self.assertNotIn("Xk9", json.dumps(out, ensure_ascii=False))
        self.assertIn("root Xk9#mP2vLq", (self.cfg.root / self.store.get(r["id"])["doc_path"]).read_text(encoding="utf-8"))
        r = self.call("POST", "/v1/add", {"memo": "postgres://app:S3cret@db.internal/prod"}, token="writer")[1]["results"][0]
        self.assertEqual(r["hint"], "conn_string")
        r = self.call("POST", "/v1/add", {"memo": "打印机在 3 楼东侧，驱动选 HP M479"}, token="writer")[1]["results"][0]
        self.assertNotIn("hint", r)
        self.assertFalse(r.get("reasons"))
        s = self.call("GET", "/v1/admin/settings")[1]["scan"]
        self.assertEqual((s["enabled"], s["missing"], s["rules"][-1]), (True, [], {"name": "credential", "label": "账号密码"}))
