"""流程卡生成不出来时，文档也要搜得到（T32 试用时发现：两篇最长的文档流程卡被截断，整篇进不了索引）。"""
import importlib.util
from pathlib import Path
from unittest import mock
import tempfile
import unittest

import kb
from tests.support import MockLLM

spec = importlib.util.spec_from_file_location("enrich_for_test", Path(kb.__file__).parent / "templates" / "tools" / "enrich_md_for_rag.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)

DOC = '---\nid: "abc1234567"\ntitle: "很长的文档"\ncategory: "dev"\n---\n# 很长的文档\n\n正文里有一个独特的词：wal_autocheckpoint。\n'


class Broken:
    max_input_chars = 0

    def __init__(self):
        self.calls = 0

    def chat_json(self, *a, **kw):
        self.calls += 1
        raise RuntimeError("调用或解析失败: Unterminated string")


class Good(Broken):
    def chat_json(self, *a, **kw):
        self.calls += 1
        return {"topic": "很长的文档", "summary": "讲 wal_autocheckpoint"}


class NoCardFallback(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.src, self.out = root / "raw", root / "ready"
        (self.src / "dev").mkdir(parents=True)
        self.doc = self.src / "dev" / "long.md"
        self.doc.write_text(DOC, encoding="utf-8")
        self.args = enrich.build_arg_parser().parse_args(["--input-dir", str(self.src), "--output-dir", str(self.out)])
        self.ver = enrich.config_fingerprint(self.args.model)

    def run_one(self, client):
        return enrich.process_one_file(self.doc, self.src, self.out, client, None, self.args, self.ver)

    def test_failed_card_still_writes_the_text_and_is_retried(self):
        bad = Broken()
        with self.assertRaises(RuntimeError):
            self.run_one(bad)
        out = self.out / "dev" / "long.md"
        text = out.read_text(encoding="utf-8")
        self.assertIn("wal_autocheckpoint", text)                       # 原文写出去了，检索得到
        self.assertIn('id: "abc1234567"', text)                         # 头部照常透传
        self.assertEqual(enrich.read_cache_key(out)[1], self.ver + enrich.NO_CARD_SUFFIX)
        with self.assertRaises(RuntimeError):                           # 版本号对不上：下次还会再试，不当成“未变化”
            self.run_one(bad)
        self.assertEqual(bad.calls, 2)
        good = Good()
        self.assertEqual(self.run_one(good)["status"], "ok")
        self.assertEqual(enrich.read_cache_key(out)[1], self.ver)
        self.assertEqual(self.run_one(good)["status"], "skipped_unchanged")
        self.assertEqual(good.calls, 1)

    def test_an_old_card_is_not_replaced_by_the_fallback(self):
        self.assertEqual(self.run_one(Good())["status"], "ok")
        out = self.out / "dev" / "long.md"
        before = out.read_text(encoding="utf-8")
        self.doc.write_text(DOC + "\n新加的一段。\n", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            self.run_one(Broken())
        self.assertEqual(out.read_text(encoding="utf-8"), before)       # 旧流程卡照常可查

    def test_quota_also_leaves_a_searchable_copy(self):
        class Empty(Broken):
            def chat_json(self, *a, **kw):
                raise enrich.QuotaReached("今天的外部模型调用次数用完了")
        with self.assertRaises(enrich.QuotaReached):
            self.run_one(Empty())
        self.assertIn("wal_autocheckpoint", (self.out / "dev" / "long.md").read_text(encoding="utf-8"))


class TruncatedOutput(unittest.TestCase):
    def setUp(self):
        self.llm = MockLLM()
        self.addCleanup(self.llm.close)
        self.client = enrich.OpenAIClient(self.llm.url, "k", timeout=10)

    def test_cut_off_answer_is_asked_again_with_more_room(self):
        card = self.client.chat_json("m", "sys", "CARD-TOO-LONG 的文档")
        self.assertEqual(card, {"topic": "测试流程卡"})
        self.assertEqual([r["max_tokens"] for r in self.llm.requests], [2048, 4096])

    def test_room_is_only_doubled_once(self):
        with mock.patch.object(enrich.time, "sleep", lambda s: None), self.assertRaises(RuntimeError):
            self.client.chat_json("m", "sys", "CARD-ALWAYS-CUT 的文档")
        self.assertEqual([r["max_tokens"] for r in self.llm.requests], [2048] + [4096] * 4)


if __name__ == "__main__":
    unittest.main()
