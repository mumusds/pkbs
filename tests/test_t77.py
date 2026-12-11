"""T77：九处会丢数据或把私密内容漏出去的。规格：docs/10 的 T77。网页上的三条在 tests/e2e/（用例 t77_*）。"""
from __future__ import annotations

import ast
import contextlib
import io
import threading
import time
import tokenize
import unittest
from pathlib import Path
from unittest import mock

from kb import manage, sensitive
from kb.__main__ import run_batch
from kb.pipeline import Options, keyed_lock, process_source, read_frontmatter, update_frontmatter, write_atomic
from tests.support import KBCase
from tests.test_server import ServerCase

ROOT = Path(__file__).resolve().parent.parent
KEY = "sk-" + "a1B2" * 6


class RedactTest(unittest.TestCase):
    """第 3 条：一行里密钥和密码都要打码。"""

    def test_nested_key_is_redacted_too(self):
        for text in (f"account {KEY} password hunter22x", f"用户名: {KEY} 密码: Zx9kkLm2pp"):
            hits = sensitive.scan(text)
            self.assertEqual(sorted(h.kind for h in hits), ["api_key", "credential"], text)
            out, n = sensitive.redact(text, hits)
            self.assertEqual(n, 2)
            self.assertNotIn(KEY, out)
            self.assertNotIn("hunter22x", out)
            self.assertNotIn("Zx9kkLm2pp", out)
            for h in hits:                                   # 给人看的片段里也没有
                self.assertNotIn(KEY, h.masked)
                self.assertNotIn(KEY, h.text if h.kind == "credential" else "")

    def test_same_secret_counted_once(self):
        text = "password: hunter22xy\n"
        hits = sensitive.scan("user: bob " + text)
        self.assertEqual(len(hits), 1)                       # 账号密码和密码规则指的是同一段：只算一处
        self.assertEqual(sensitive.redact("user: bob " + text, hits)[1], 1)

    def test_redact_handles_overlapping_spans(self):
        f = [sensitive.Finding("password", 0, 6, "abcdef"), sensitive.Finding("api_key", 4, 9, "efghi")]
        self.assertEqual(sensitive.redact("abcdefghi-tail", f), ("[已打码：密码或口令]-tail", 1))


class HoldKeepsOldTest(KBCase):
    """第 2 条：已经入库的文档重新处理时被拦下，手工改的和用户的标签都还在。"""

    def test_reingest_held_keeps_edits_and_tags(self):
        src = self.write("a.md", self.doc())
        res = process_source(self.cfg, self.store, src, Options())
        self.assertEqual(res["status"], "archived")
        doc = self.root / res["path"]
        meta, body = read_frontmatter(doc)
        doc.write_text(doc.read_text(encoding="utf-8") + "\n我自己补的一段 HAND-EDIT\n", encoding="utf-8")
        update_frontmatter(doc, {"tags": ["我的标签", "另一个"], "tags_by": "user", "edited_at": "2026-12-01T00:00:00"})

        self.write("a.md", self.doc(extra=f"api_key = {KEY}"))
        held = process_source(self.cfg, self.store, src, Options())
        self.assertEqual(held["status"], "blocked_sensitive")
        versions = sorted((self.cfg.path("versions") / res["id"]).glob("*.md"))
        self.assertEqual(len(versions), 1)
        self.assertIn("HAND-EDIT", versions[0].read_text(encoding="utf-8"))
        self.assertIn("versions/", held["reasons"][0])
        draft = read_frontmatter(self.root / held["path"])[0]
        self.assertEqual(draft["tags"], ["我的标签", "另一个"])
        self.assertEqual(draft["tags_by"], "user")
        self.assertEqual(len(self.llm.requests), 1)          # 被拦下的那次没有调模型

        out = manage.release_item(self.cfg, self.store, res["id"], "redact")
        self.assertEqual(out["status"], "archived")
        final = read_frontmatter(self.root / self.store.get(res["id"])["doc_path"])[0]
        self.assertEqual(final["tags"], ["我的标签", "另一个"])
        self.assertEqual(final["tags_by"], "user")
        self.assertNotIn(KEY, self.llm.sent())

    def test_first_time_hold_has_nothing_to_keep(self):
        held = process_source(self.cfg, self.store, self.write("b.md", self.doc(extra=f"api_key = {KEY}")), Options())
        self.assertEqual(held["status"], "blocked_sensitive")
        self.assertFalse((self.cfg.path("versions") / held["id"]).exists())
        self.assertNotIn("versions/", held["reasons"][0])


class RedirectPrivacyTest(KBCase):
    """第 4 条：短链接跳到私密域名：按私密处理，正文不发给外部模型。"""
    extra_toml = '[[privacy.rules]]\ndomain = "wiki.corp.example"\n'
    PAGE = ("<html><head><title>内部页面</title></head><body><article><h1>内部页面</h1>"
            + "<p>这是内部资料 SECRET-BODY-MARK，讲部署流程和注意事项。</p>" * 12 + "</article></body></html>").encode()

    def fetched(self, *a, **k):
        self.asked.append(k.get("allow_third_party"))
        return self.PAGE, "https://wiki.corp.example/page/1", "text/html; charset=utf-8", "direct"

    def setUp(self):
        super().setUp()
        self.asked = []
        p = mock.patch("kb.pipeline.fetch.fetch", side_effect=self.fetched)
        p.start()
        self.addCleanup(p.stop)

    def test_parked_without_local_model(self):
        res = process_source(self.cfg, self.store, "https://go.example/short", Options())
        self.assertEqual(res["status"], "blocked_private")
        self.assertEqual(self.llm.requests, [])
        row = self.store.get(res["id"])
        self.assertEqual((row["status"], row["privacy"]), ("blocked_private", "local"))
        self.assertIn("wiki.corp.example", row["reasons"])
        # 再处理一次：一开始就按私密，连抓都不抓
        again = process_source(self.cfg, self.store, "https://go.example/short", Options())
        self.assertEqual(again["status"], "blocked_private")
        self.assertEqual(self.asked, [True])
        self.assertEqual(self.llm.requests, [])
        # 不调模型地存：抓的时候不许走第三方
        process_source(self.cfg, self.store, "https://go.example/short", Options(no_llm=True, category="dev"))
        self.assertEqual(self.asked, [True, False])

    def test_no_llm_archives_as_private(self):
        res = process_source(self.cfg, self.store, "https://go.example/short", Options(no_llm=True, category="dev"))
        self.assertEqual(res["privacy"], "local")
        self.assertEqual(read_frontmatter(self.root / res["path"])[0]["privacy"], "local")

    def test_public_final_url_is_untouched(self):
        with mock.patch("kb.pipeline.fetch.fetch", return_value=(self.PAGE, "https://pub.example/x", "text/html; charset=utf-8", "direct")):
            res = process_source(self.cfg, self.store, "https://go.example/other", Options())
        self.assertEqual(res["privacy"], "external")
        self.assertEqual(len(self.llm.requests), 1)


class WorkersTest(KBCase):
    """第 6 条：四个线程处理八份内容相同的文件：一份入库，七份是重复，没有失败。"""

    def test_identical_files_in_parallel(self):
        for round_ in range(4):
            jobs = [(self.write(f"r{round_}-{i}.md", self.doc(title=f"第 {round_} 轮")), Options(no_llm=True, category="dev")) for i in range(8)]
            with contextlib.redirect_stdout(io.StringIO()):
                stats = run_batch(self.cfg, self.store, jobs, workers=4)
            self.assertEqual(stats, {"archived": 1, "duplicate": 7}, stats)

    def test_write_atomic_two_writers(self):
        target, errors = self.root / "x" / "same.bin", []

        def writer(byte: bytes):
            try:
                for _ in range(150):
                    write_atomic(target, byte * 4096)
            except Exception as e:                           # noqa: BLE001
                errors.append(e)

        ts = [threading.Thread(target=writer, args=(b,)) for b in (b"a", b"b", b"c")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertIn(target.read_bytes(), (b"a" * 4096, b"b" * 4096, b"c" * 4096))
        self.assertEqual([p.name for p in target.parent.iterdir()], ["same.bin"])     # 没有留下临时文件

    def test_keyed_lock_excludes_and_cleans_up(self):
        inside, peak = [0], [0]

        def work():
            with keyed_lock("k"):
                with keyed_lock("k"):                        # 同一个线程能重进
                    inside[0] += 1
                    peak[0] = max(peak[0], inside[0])
                    time.sleep(0.005)
                    inside[0] -= 1

        ts = [threading.Thread(target=work) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(peak[0], 1)
        from kb import pipeline
        self.assertNotIn("k", pipeline._KEYED)


class PrivateResubmitTest(ServerCase):
    """第 5 条：没有私密权限的令牌不能重交库里私密的那一条。"""
    URL = "https://example.com/private-page"
    OLD = "<html><body><article><h1>私密的标题</h1>" + "<p>原来的私密正文 OLD-PRIVATE。</p>" * 10 + "</article></body></html>"
    NEW = "<html><body><article><h1>换掉</h1>" + "<p>别人交来的 ATTACKER-TEXT。</p>" * 10 + "</article></body></html>"

    def setUp(self):
        super().setUp()
        code, out, _ = self.call("POST", "/v1/add", {"url": self.URL, "html": self.OLD, "private": True, "no_llm": True,
                                                    "category": "dev"}, token="admin")
        self.assertEqual((code, out["results"][0]["privacy"]), (200, "local"), out)
        self.path = self.root / out["results"][0]["path"]
        self.before = self.path.read_bytes()

    def test_sync_is_403_and_nothing_changes(self):
        code, out, _ = self.call("POST", "/v1/add", {"url": self.URL, "html": self.NEW, "no_llm": True}, token="writer")
        self.assertEqual(code, 403, out)
        self.assertEqual(out, {"error": "这是私密文档，当前令牌没有私密权限", "code": "forbidden"})
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_async_fails_without_title(self):
        code, out, _ = self.call("POST", "/v1/add", {"url": self.URL, "html": self.NEW, "no_llm": True, "async": True}, token="writer")
        self.assertEqual(code, 200)
        self.app._run_task(self.store.queue_next())              # 测试里没有起队列线程，直接做这一个任务
        job = self.call("GET", "/v1/jobs/" + out["job"], token="writer")[1]
        text = str(job)
        self.assertIn("没有私密权限", text)
        self.assertNotIn("私密的标题", text)
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_holder_of_private_scope_can_resubmit(self):
        code, out, _ = self.call("POST", "/v1/add", {"url": self.URL, "html": self.NEW, "no_llm": True, "category": "dev"}, token="admin")
        self.assertEqual((code, out["results"][0]["privacy"]), (200, "local"))       # 私密只升不降
        self.assertIn("ATTACKER-TEXT", (self.root / out["results"][0]["path"]).read_text(encoding="utf-8"))

    def test_body_cannot_grant_itself(self):
        code, _, _ = self.call("POST", "/v1/add", {"url": self.URL, "html": self.NEW, "no_llm": True, "allow_private": True}, token="writer")
        self.assertEqual(code, 403)


class TrashFilterTest(ServerCase):
    """第 1 条：带着筛选的词清空，只清筛出来的。"""

    def setUp(self):
        super().setUp()
        for name in ("发票 2026", "发票 2025", "旅行计划", "读书笔记"):
            code, out, _ = self.upload(name + ".md", self.doc(title=name) + name, token="admin", no_llm=True, category="dev")
            self.assertEqual(out["results"][0]["status"], "archived", out)
            self.assertEqual(self.call("DELETE", "/v1/items/" + out["results"][0]["id"])[0], 200)

    def titles(self):
        return sorted(i["title"] for i in self.call("GET", "/v1/admin/trash")[1]["items"])

    def test_clear_with_q_only_removes_matches(self):
        self.assertEqual(len(self.titles()), 4)
        code, out, _ = self.call("DELETE", "/v1/admin/trash", {"q": "发票"})
        self.assertEqual((code, out["removed"]), (200, 2))
        self.assertEqual(self.titles(), ["旅行计划", "读书笔记"])
        self.assertEqual(self.call("DELETE", "/v1/admin/trash", {"q": 5})[0], 400)
        self.assertEqual(self.call("DELETE", "/v1/admin/trash", {})[1]["removed"], 2)   # 不带词：照旧全清


class Python311Test(unittest.TestCase):
    """第 9 条：声明支持 3.11，代码就得是 3.11 认的写法。"""

    @staticmethod
    def fstring_problems(text: str) -> list[str]:
        """3.12 才认的 f 字符串写法：表达式里有反斜杠，或者里面的字符串用了和外面一样的引号。
        3.12 起分词器把 f 字符串拆开给出来，靠它找；在 3.11 上跑时直接编译就知道了。"""
        if not hasattr(tokenize, "FSTRING_START"):
            return []
        out, stack = [], []
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.FSTRING_START:
                stack.append(tok.string.lstrip("rRfFbB"))
            elif tok.type == tokenize.FSTRING_END:
                stack.pop()
            elif stack and tok.type != tokenize.FSTRING_MIDDLE:
                if "\\" in tok.string:
                    out.append(f"{tok.start[0]} 表达式里有反斜杠")
                if tok.type == tokenize.STRING and tok.string.lstrip("rRbBuU").startswith(stack[-1][0]) and len(stack[-1]) == 1:
                    out.append(f"{tok.start[0]} 里面的字符串用了和外面一样的引号")
                if tok.start[0] != tok.end[0] and len(stack[-1]) == 1:
                    out.append(f"{tok.start[0]} 单引号的 f 字符串里换了行")
        return out

    def test_checker_catches_the_old_line(self):
        old = 'x = "\\n".join(f"[{j}] {re.sub(r\'[ \\t]+\', \' \', b[j])}" for j in batch)\n'
        self.assertEqual(self.fstring_problems('y = f"{a}\\n{b!r:>{w}}"\n'), [])
        if hasattr(tokenize, "FSTRING_START"):
            self.assertTrue(self.fstring_problems(old))
            self.assertTrue(self.fstring_problems('y = f"{d["k"]}"\n'))

    def test_every_file_is_valid_3_11(self):
        bad = []
        files = [*ROOT.joinpath("kb").rglob("*.py"), *ROOT.joinpath("scripts").glob("*.py"), *ROOT.joinpath("tests").rglob("*.py")]
        self.assertGreater(len(files), 40)
        for f in files:
            text = f.read_text(encoding="utf-8")
            compile(text, str(f), "exec", dont_inherit=True)       # 在 3.11 上跑时（CI 有这一项）这一句就够
            ast.parse(text, feature_version=(3, 11))
            bad += [f"{f.relative_to(ROOT)}:{p}" for p in self.fstring_problems(text)]
        self.assertEqual(bad, [])

    def test_ci_runs_3_11(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn('"3.11"', ci)
        self.assertIn(">=3.11", (ROOT / "pyproject.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
