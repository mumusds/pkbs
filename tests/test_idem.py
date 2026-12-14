"""T22：重复提交的键 Idempotency-Key（04 的 10.9；05 的 7.6；08 的 12.4）。"""
import copy
import http.server
import json
import os
import threading
import time
from unittest import mock

from kb import client
from kb.search import KBError
from tests.test_server import ServerCase

KEY = {"Idempotency-Key": "abc_DEF-123"}


class IdemTest(ServerCase):
    def remind(self, text="明天 9 点 给服务器续费", token="writer", headers=KEY):
        return self.call("POST", "/v1/reminders", {"text": text, "tz_offset": 0}, token=token, headers=headers)

    def reminders(self, token="writer"):
        return self.call("GET", "/v1/reminders", token=token)[1]["reminders"]

    def saved(self):
        return json.loads(self.store.meta_get("idem") or "{}")

    def test_reminder_twice_is_one(self):
        code, first, h1 = self.remind()
        self.assertEqual((code, h1.get("Idempotent-Replay")), (200, None))
        code, second, h2 = self.remind()
        self.assertEqual((code, second, h2.get("Idempotent-Replay")), (200, first, "true"))
        self.assertEqual(len(self.reminders()), 1)
        code, third, h3 = self.remind("后天 9 点 另一件事")                 # 同一个键、内容不同：还是回第一次的，不执行
        self.assertEqual((third, h3.get("Idempotent-Replay"), len(self.reminders())), (first, "true", 1))
        rec = self.saved()["writer:abc_DEF-123"]
        self.assertEqual((rec["path"], rec["status"], rec["body"]), ("/v1/reminders", 200, first))
        self.assertLess(abs(rec["at"] - time.time()), 30)
        self.remind(headers=None); self.remind(headers=None)                 # noqa: E702  不带键：和以前一样，各存各的
        self.assertEqual(len(self.reminders()), 3)

    def test_vault_item_twice_is_one(self):
        from kb import vault
        try:
            import nacl  # noqa: F401
        except ImportError:                    # 只有没装 PyNaCl 才跳过；别的错是真错
            self.skipTest("没有安装 PyNaCl")
        rec, _, _ = vault.create("correct horse battery")
        self.assertEqual(self.call("POST", "/v1/vault/init", rec, token="writer")[0], 200)
        item = lambda: {**vault.seal(rec["pubkey"], vault.new_id(), "hunter2"), "label": "VPN"}     # noqa: E731  每次密文和 ID 都不同
        a, b = item(), item()
        code, first, _ = self.call("POST", "/v1/vault/items", a, token="writer", headers=KEY)
        code2, second, h = self.call("POST", "/v1/vault/items", b, token="writer", headers=KEY)
        self.assertEqual((code, code2, second, h.get("Idempotent-Replay")), (200, 200, first, "true"))
        rows = self.call("GET", "/v1/vault/items", token="writer")[1]["items"]
        self.assertEqual([r["id"] for r in rows], [a["id"]])                 # 只存了第一次的
        self.assertNotIn("ct", json.dumps(self.saved()))                     # 记下的响应里没有密文

    def test_add_memo_twice_is_one(self):
        body = {"memo": "路由器管理页在 192.168.1.1"}
        code, first, _ = self.call("POST", "/v1/add", body, token="writer", headers=KEY)
        code, second, h = self.call("POST", "/v1/add", body, token="writer", headers=KEY)
        self.assertEqual((code, second, h.get("Idempotent-Replay")), (200, first, "true"))

    def test_other_path_bad_format_other_token(self):
        self.assertEqual(self.remind()[0], 200)
        code, res, _ = self.call("POST", "/v1/add", {"memo": "x"}, token="writer", headers=KEY)
        self.assertEqual((code, res["error"]), (409, "这个键已经用在别的请求上了"))
        for bad in ("", "a b", "键", "x" * 65, "a/b", "a:b"):
            code, res, _ = self.remind(headers={"Idempotency-Key": bad.encode().decode("latin-1")})
            self.assertEqual((code, res["error"]), (400, "Idempotency-Key 只能是 1 到 64 个字母、数字、- 或 _"), bad)
        self.assertEqual(self.remind(headers={"Idempotency-Key": "x" * 64})[0], 200)
        code, other, h = self.remind(token="admin")                          # 另一个令牌用同一个键：各做各的
        self.assertEqual((code, h.get("Idempotent-Replay")), (200, None))
        self.assertEqual(len(self.reminders("admin")), 3)
        self.assertEqual(set(self.saved()), {"writer:abc_DEF-123", "writer:" + "x" * 64, "admin:abc_DEF-123"})

    def test_other_endpoints_ignore_the_header(self):
        rid = self.remind(headers=None)[1]["id"]
        rid2 = self.remind("后天 9 点 另一件", headers=None)[1]["id"]
        code, _, h = self.call("POST", f"/v1/reminders/{rid2}", {"action": "done"}, token="writer", headers={"Idempotency-Key": "a b"})
        self.assertEqual((code, h.get("Idempotent-Replay")), (200, None))     # 坏格式的键也不管：这些接口不认它
        code, _, h = self.call("POST", f"/v1/reminders/{rid}", {"action": "done"}, token="writer", headers=KEY)
        self.assertEqual((code, h.get("Idempotent-Replay")), (200, None))
        self.assertEqual(self.saved(), {})

    def test_errors_are_not_recorded(self):
        code, res, _ = self.remind("")                                        # 没有内容 → 4xx
        self.assertGreaterEqual(code, 400)
        self.assertEqual(self.saved(), {})
        self.assertEqual(self.call("POST", "/v1/add", {"memo": "x"}, token="reader", headers=KEY)[0], 403)
        code, res, h = self.remind()                                          # 改对之后同一个键能成功
        self.assertEqual((code, h.get("Idempotent-Replay"), len(self.reminders())), (200, None, 1))

    def test_big_responses_are_not_recorded(self):
        with mock.patch("kb.server.IDEM_MAX_BYTES", 10):
            self.assertEqual(self.remind()[0], 200)
            self.assertEqual(self.saved(), {})
            code, _, h = self.remind()                                        # 没记下：重发就照常再做一遍
        self.assertEqual((code, h.get("Idempotent-Replay"), len(self.reminders())), (200, None, 2))

    def test_expiry_and_cap(self):
        first = self.remind()[1]
        data = self.saved()
        data["writer:abc_DEF-123"]["at"] -= 24 * 3600 + 5                    # 过了 24 小时
        old = copy.deepcopy(data["writer:abc_DEF-123"])
        for i in range(250):
            data[f"writer:k{i}"] = {**old, "at": time.time() - 1000 + i}
        self.store.meta_set("idem", json.dumps(data))
        code, again, h = self.remind()                                        # 过期的不算：重新执行
        self.assertEqual((code, h.get("Idempotent-Replay")), (200, None))
        self.assertNotEqual(again["id"], first["id"])
        now = self.saved()
        self.assertEqual(len(now), 200)
        self.assertEqual(now["writer:abc_DEF-123"]["body"], again)
        self.assertIn("writer:k249", now)
        self.assertNotIn("writer:k0", now)                                    # 超过 200 项：最旧的先清
        self.assertNotIn("writer:k50", now)
        self.assertIn("writer:k51", now)

    def test_broken_meta_is_ignored(self):
        self.store.meta_set("idem", "{不是 JSON")
        self.assertEqual(self.remind()[0], 200)
        self.assertEqual(self.remind()[2].get("Idempotent-Replay"), "true")

    def test_two_threads_same_key_run_once(self):
        real, started, calls = self.app.reminders, threading.Event(), []

        def slow(*a, **k):
            calls.append(1)
            started.set()
            time.sleep(0.6)
            return real(*a, **k)
        out = []
        with mock.patch.object(self.app, "reminders", slow):
            t1 = threading.Thread(target=lambda: out.append(self.remind()))
            t1.start()
            started.wait(5)
            t2 = threading.Thread(target=lambda: out.append(self.remind()))
            t2.start()
            t1.join(); t2.join()                                              # noqa: E702
        self.assertEqual(len(calls), 1)
        self.assertEqual(out[0][1], out[1][1])
        self.assertEqual(sorted(str(o[2].get("Idempotent-Replay")) for o in out), ["None", "true"])
        self.assertEqual(len(self.reminders()), 1)
        self.assertEqual(self.app._idem_locks, {})                            # 用完的锁不留着


class ClientTest(ServerCase):
    def remote(self):
        self.cfg.data["remote"] = {"url": self.base, "token_env": "KB_TEST_TOKEN", "timeout": 5}
        return mock.patch.dict(os.environ, {"KB_TEST_TOKEN": self.tokens["writer"]})

    def test_forwarded_posts_carry_a_key(self):
        with self.remote():
            a = client.call(self.cfg, "POST", "/v1/reminders", {"text": "明天 9 点 续费", "tz_offset": 0})
            b = client.call(self.cfg, "POST", "/v1/reminders", {"text": "明天 9 点 续费", "tz_offset": 0})
            client.call(self.cfg, "POST", "/v1/add", {"memo": "一条备忘"})
            client.call(self.cfg, "POST", f"/v1/reminders/{a['id']}", {"action": "done"})
            client.call(self.cfg, "GET", "/v1/reminders")
        self.assertNotEqual(a["id"], b["id"])                                 # 两次命令是两个键
        saved = json.loads(self.store.meta_get("idem"))
        self.assertEqual(sorted(v["path"] for v in saved.values()), ["/v1/add", "/v1/reminders", "/v1/reminders"])
        self.assertTrue(all(k.startswith("writer:") and len(k) == len("writer:") + 32 for k in saved))

    def test_timeout_retries_once_with_the_same_key(self):
        seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen.append((self.path, self.headers.get("Idempotency-Key")))
                if len(seen) == 1:
                    time.sleep(1.5)                                           # 第一次：拖到客户端超时
                data = b'{"id": "r1"}'
                try:
                    self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()   # noqa: E702
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.cfg.data["remote"] = {"url": f"http://127.0.0.1:{srv.server_address[1]}", "token_env": "KB_TEST_TOKEN", "timeout": 0.5}
        with mock.patch.dict(os.environ, {"KB_TEST_TOKEN": "t"}):
            self.assertEqual(client.call(self.cfg, "POST", "/v1/reminders", {"text": "x"}), {"id": "r1"})
            self.assertEqual(len(seen), 2)
            self.assertEqual(seen[0], seen[1])
            self.assertRegex(seen[0][1], r"^[0-9a-f]{32}$")
            seen.clear()
            with self.assertRaises(KBError) as cm:                            # 不认键的接口：超时不重发
                client.call(self.cfg, "POST", "/v1/find", {"query": "x"})
            time.sleep(1.2)
        self.assertEqual((cm.exception.code, len(seen), seen[0][1]), (504, 1, None))   # 等不到回答是 504“可能还在处理”，不是“连不上”
