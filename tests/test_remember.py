"""T35：处理过的选择再入库时记得。规格：docs/10-WORKPACKAGES.md 的 T35、docs/04-PIPELINE.md 2.4。

用户在“被拦下”时选过的处理方式记在已有文档的头部：选“是误报”的记成指纹（allowed_hits），以后不再拦；
选“打码”的以后自动打码；选“不外发”（或开头就用 --private）的一直是私密。所有入口都走流水线，所以都管用。"""
import hashlib
import re
from pathlib import Path
from unittest import mock

from kb import manage, refresh, sensitive
from kb.manage import release_item
from kb.pipeline import Options, process_source, read_frontmatter
from tests.support import KBCase, MockLLM

OLD = "用户名 admin 密码 Hunter2024x"          # 用户确认过是误报的那处
NEW = "用户名 ops 密码 Q7w!e9rT"               # 后来新加的一处
URL = "https://example.com/curl-tutorial"


def page(*lines: str) -> bytes:
    para = "<p>" + "curl 是常用的命令行工具，用来发请求、看响应头、调试接口。" * 8 + "</p>"
    extra = "".join(f"<p>{x}</p>" for x in lines)
    return f"<html><head><title>curl 用法</title></head><body><article><h1>curl 用法</h1>{para}{extra}{para}</article></body></html>".encode()


class RememberCase(KBCase):
    extra_toml = "[fetch]\nmin_interval = 0\n"

    def add(self, text: str, name: str = "note.md", **kw):
        return process_source(self.cfg, self.store, self.write(name, text), Options(category="dev", **kw))

    def again(self, text: str, name: str = "note.md", **kw):
        """kb add --force：用户改了文件再加一次。"""
        return self.add(text, name, force=True, **kw)

    def meta(self, res):
        return read_frontmatter(self.root / self.store.get(res["id"])["doc_path"])[0]

    def body(self, res):
        return read_frontmatter(self.root / self.store.get(res["id"])["doc_path"])[1]

    def held(self, res):
        self.assertEqual(res["status"], "blocked_sensitive", res)


class AllowTest(RememberCase):
    def test_allowed_hits_are_fingerprints_not_text(self):
        f = sensitive.scan(OLD)[0]
        fp = sensitive.fingerprint(f)
        self.assertRegex(fp, r"^credential:[0-9a-f]{16}$")
        self.assertEqual(fp, "credential:" + hashlib.sha256(("credential" + OLD).encode()).hexdigest()[:16])
        res = self.add(self.doc(extra=OLD))
        self.held(res)
        out = release_item(self.cfg, self.store, res["id"], "allow")
        self.assertEqual(out["status"], "archived")
        self.assertEqual(self.meta(out)["allowed_hits"], [fp])
        head = (self.root / out["path"]).read_text(encoding="utf-8").split("\n---\n")[0]
        self.assertNotIn("Hunter2024x", head)                         # 头部里只有指纹，没有原文

    def test_force_after_allow_is_not_held_again(self):
        res = self.add(self.doc(extra=OLD))
        release_item(self.cfg, self.store, res["id"], "allow")
        out = self.again(self.doc(extra=OLD + "\n\n补了一句说明。"))
        self.assertEqual(out["status"], "archived", out)
        self.assertEqual(len(self.meta(out)["allowed_hits"]), 1)
        self.assertIn("Hunter2024x", self.body(out))                  # 误报原样保留

    def test_only_the_new_hit_is_held_and_draft_keeps_old_fingerprints(self):
        res = self.add(self.doc(extra=OLD))
        old = release_item(self.cfg, self.store, res["id"], "allow")
        fps = self.meta(old)["allowed_hits"]
        out = self.again(self.doc(extra=OLD + "\n\n" + NEW))
        self.held(out)
        why = out["reasons"][0]
        self.assertIn("账号密码 1 处", why)                           # 原因里只有新的那处
        self.assertIn("ops", why)
        self.assertNotIn("admin", why)
        self.assertEqual(self.meta(out)["allowed_hits"], fps)        # 草稿带着旧指纹
        calls = len(self.llm.requests)
        again = self.again(self.doc(extra=OLD + "\n\n" + NEW + "\n\n又改了一句。"))     # 草稿再 --force：照旧拦，旧指纹照样算数
        self.held(again)
        self.assertIn("账号密码 1 处", again["reasons"][0])
        self.assertEqual(self.store.get(res["id"])["privacy"], "local")
        self.assertEqual(len(self.llm.requests), calls)              # 拦下时一次模型也没调用
        done = release_item(self.cfg, self.store, res["id"], "allow")
        self.assertEqual(done["status"], "archived")
        merged = self.meta(done)["allowed_hits"]
        self.assertEqual(len(merged), 2)                              # 再放行时合并
        self.assertEqual(merged[0], fps[0])
        self.assertEqual(self.again(self.doc(extra=OLD + "\n\n" + NEW + "\n\n第三次。"))["status"], "archived")

    def test_held_draft_force_is_not_turned_private(self):
        res = self.add(self.doc(extra=OLD))
        out = self.again(self.doc(extra=OLD + "\n\n改了一句。"))
        self.held(out)                                                # 草稿头部的 privacy: local 不是用户的选择
        self.assertNotIn("这篇以前是私密的，照旧按私密处理", out["reasons"])
        out = self.again(self.doc(extra="那行删掉了。"))
        self.assertEqual((out["status"], out["privacy"]), ("archived", "external"))

    def test_extension_refresh_and_reprocess_after_allow(self):
        res = process_source(self.cfg, self.store, URL, Options(category="dev", prefetched=page(OLD)))
        self.held(res)
        self.assertEqual(release_item(self.cfg, self.store, res["id"], "allow")["status"], "archived")
        # 扩展再存一次：带着页面，force
        out = process_source(self.cfg, self.store, URL, Options(prefetched=page(OLD, "多了一段。"), force=True))
        self.assertEqual(out["status"], "archived", out)
        # kb reprocess --mode full
        item = manage.reprocess(self.cfg, self.store, [res["id"]], mode="full")["items"][0]
        self.assertEqual(item["result"], "updated", item)
        # kb refresh：网页变了，重新处理
        newer = page(OLD, "多了一段。", "又多了一大段：" + "加了很多新的内容，讲 curl 的代理和重试参数。" * 6)
        with mock.patch.object(refresh.fetch, "fetch", lambda *a, **k: (newer, URL, "text/html; charset=utf-8", "direct")):
            checked = refresh.check_one(self.cfg, self.store, self.store.get(res["id"]))
        self.assertEqual(checked["result"], "updated", checked)
        self.assertEqual(self.store.get(res["id"])["status"], "archived")
        self.assertIn("Hunter2024x", self.body(res))

    def test_without_a_choice_it_is_still_held(self):
        self.held(self.add(self.doc(extra=OLD)))
        other = self.add(self.doc("另一篇", extra=OLD), name="other.md")       # 别的来源：没有记下的选择
        self.held(other)


class RedactTest(RememberCase):
    def test_redact_is_applied_again_and_to_new_hits(self):
        res = self.add(self.doc(extra=OLD))
        out = release_item(self.cfg, self.store, res["id"], "redact")
        self.assertEqual(out["status"], "archived")
        self.assertNotIn("allowed_hits", self.meta(out))             # 选打码的不写指纹
        self.llm.requests.clear()
        out = self.again(self.doc(extra=OLD + "\n\n" + NEW))
        self.assertEqual(out["status"], "archived", out)
        self.assertIn("按上次的选择打了码 2 处", out["reasons"])
        body = self.body(out)
        self.assertEqual(body.count("[已打码：账号密码]"), 2)
        for secret in ("Hunter2024x", "Q7w!e9rT"):
            self.assertNotIn(secret, body)
            self.assertNotIn(secret, self.llm.sent())
        self.assertEqual(self.meta(out)["redacted"], 2)

    def test_redact_after_allow_keeps_old_fingerprints(self):
        res = self.add(self.doc(extra=OLD))
        release_item(self.cfg, self.store, res["id"], "allow")
        self.held(self.again(self.doc(extra=OLD + "\n\n" + NEW)))
        out = release_item(self.cfg, self.store, res["id"], "redact")
        meta, body = self.meta(out), self.body(out)
        self.assertEqual((meta["redacted"], len(meta["allowed_hits"])), (1, 1))
        self.assertIn("Hunter2024x", body)                            # 确认过的误报不打码
        self.assertNotIn("Q7w!e9rT", body)
        out = self.again(self.doc(extra=OLD + "\n\n" + NEW + "\n\n再改一句。"))
        self.assertEqual(out["status"], "archived")
        self.assertIn("按上次的选择打了码 1 处", out["reasons"])


class LocalTest(RememberCase):
    def setUp(self):
        super().setUp()
        self.local = MockLLM()
        self.cfg.data["llm"]["local"] = {"base_url": self.local.url, "model": "local-mock", "api_key_env": "", "vision_model": ""}

    def tearDown(self):
        self.local.close()
        super().tearDown()

    def test_local_choice_survives_force_without_the_hit(self):
        res = self.add(self.doc(extra=OLD))
        out = release_item(self.cfg, self.store, res["id"], "local")
        self.assertEqual((out["status"], out["privacy"]), ("archived", "local"))
        out = self.again(self.doc(extra="那行删掉了，换成普通的一句。"))
        self.assertEqual((out["status"], out["privacy"]), ("archived", "local"), out)
        self.assertIn("这篇以前是私密的，照旧按私密处理", out["reasons"])
        self.assertEqual(self.llm.requests, [])                       # 外部模型一次也没收到
        self.assertTrue(self.local.requests)

    def test_move_public_is_the_way_back(self):
        out = self.add(self.doc(), private=True)
        manage.move_item(self.cfg, self.store, out["id"], "dev", make_public=True)       # kb move <ID> dev --public
        out = self.again(self.doc(extra="改了一句。"))
        self.assertEqual((out["status"], out["privacy"]), ("archived", "external"))
        self.assertTrue(self.llm.requests)

    def test_local_choice_survives_extension_resend(self):
        res = process_source(self.cfg, self.store, URL, Options(category="dev", prefetched=page(OLD)))
        self.held(res)
        release_item(self.cfg, self.store, res["id"], "local")
        out = process_source(self.cfg, self.store, URL, Options(prefetched=page("那行删掉了。"), force=True))
        self.assertEqual((out["status"], out["privacy"]), ("archived", "local"), out)
        self.assertEqual(self.llm.requests, [])

    def test_private_from_the_start_stays_private(self):
        out = self.add(self.doc(), private=True)
        self.assertEqual(out["privacy"], "local")
        out = self.again(self.doc(extra="改了一句。"))
        self.assertEqual((out["status"], out["privacy"]), ("archived", "local"))
        out = process_source(self.cfg, self.store, URL, Options(category="dev", private=True, prefetched=page()))
        out = process_source(self.cfg, self.store, URL, Options(prefetched=page("改了一句。"), force=True))
        self.assertEqual(out["privacy"], "local")
        self.assertEqual(self.llm.requests, [])


class LocalWithoutModelTest(RememberCase):
    def test_blocked_private_stays_private(self):
        res = self.add(self.doc(extra=OLD))
        out = release_item(self.cfg, self.store, res["id"], "local")
        self.assertEqual(out["status"], "blocked_private")             # 没有本地模型：停住
        out = self.again(self.doc(extra="那行删掉了。"))
        self.assertEqual(out["status"], "blocked_private", out)
        self.assertIn("这篇以前是私密的，照旧按私密处理", out["reasons"])
        self.assertEqual(self.llm.requests, [])

    def test_archived_private_doc_is_kept_when_no_local_model(self):
        res = self.add(self.doc(), private=True, no_llm=True)          # 不用模型入库的私密文档
        self.assertEqual((res["status"], res["privacy"]), ("archived", "local"))
        out = self.again(self.doc(extra="改了一句。"))
        self.assertEqual(out["status"], "blocked_private")
        self.assertIn("库里保留着以前的版本", out["reasons"][-1])
        row = self.store.get(res["id"])
        self.assertEqual((row["status"], row["doc_path"]), ("archived", res["path"]))     # 库里那份不动
        self.assertTrue((self.root / res["path"]).is_file())
        self.assertEqual(self.llm.requests, [])

    def test_removed_doc_can_be_added_again_as_external(self):
        res = self.add(self.doc(), private=True, no_llm=True)
        manage.remove_item(self.cfg, self.store, res["id"], purge=True)
        out = self.again(self.doc())                                   # 要改回可外发：删掉重新加
        self.assertEqual((out["status"], out["privacy"]), ("archived", "external"))
        self.assertTrue(self.llm.requests)
        self.assertFalse(re.search(r"以前是私密的", "；".join(out["reasons"])))
        self.assertTrue(Path(self.root / out["path"]).is_file())
