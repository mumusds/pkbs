"""T73：没有外部模型的密钥时不发请求，直接说清楚。规格：docs/10 的 T73。"""
from __future__ import annotations

import contextlib
import io
import unittest
from unittest import mock

from kb import doctor, llm
from kb.config import Config
from kb.pipeline import Options, process_source
from tests.support import KBCase

PUBLIC = "https://8.8.8.8/v1"                 # 公网地址写成 IP：判断“是不是自己的机器”时不用解析域名，测试不联网


def cfg_of(base_url: str, key: str = "", api: str = "openai", env: str = "KB_T73_KEY") -> dict:
    return {"base_url": base_url, "model": "m", "api": api, "api_key": key, "api_key_env": env}


class KeyMissingTest(unittest.TestCase):
    def test_rule(self):
        self.assertTrue(llm.key_missing(cfg_of(PUBLIC)))
        self.assertFalse(llm.key_missing(cfg_of(PUBLIC, key="sk-x")))
        self.assertFalse(llm.key_missing(cfg_of("http://127.0.0.1:1234/v1")))          # 自己机器上的服务不要密钥
        self.assertFalse(llm.key_missing(cfg_of("http://192.168.1.9:11434", api="ollama")))
        self.assertFalse(llm.key_missing(cfg_of("http://100.64.0.7:8000/v1")))          # Tailscale 的地址段

    def test_having_a_key_never_resolves_the_host(self):
        with mock.patch("kb.llm.host_is_own", side_effect=AssertionError("不该解析主机名")):
            self.assertFalse(llm.key_missing(cfg_of("https://api.example.com/v1", key="sk-x")))
            m = llm.LLM(cfg_of("https://api.example.com/v1", key="sk-x"), "external")
            m.need_key()

    def test_no_request_is_sent(self):
        m = llm.LLM(cfg_of(PUBLIC), "external", retries=1)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("不该发请求")):
            with self.assertRaises(llm.NoKey) as cm:
                m.chat_json("s", "u")
            with self.assertRaises(llm.NoKey):
                m._request("/models")
        text = str(cm.exception)
        self.assertIn("环境变量 KB_T73_KEY 是空的", text)
        self.assertIn("没有发给任何接口", text)
        self.assertIn("改存为网址", text)

    def test_message_without_env_name(self):
        self.assertIn("没有写 api_key_env", llm.no_key_message(""))

    def test_local_service_without_key_still_calls(self):
        m = llm.LLM(cfg_of("http://127.0.0.1:9/v1"), "external", retries=1)
        with mock.patch.object(llm.LLM, "_request", return_value={"choices": [{"message": {"content": "{}"}}]}):
            self.assertEqual(m.chat_json("s", "u"), {})


class PipelineTest(KBCase):
    def setUp(self):
        super().setUp()
        text = (self.root / "kb.toml").read_text(encoding="utf-8").replace(self.llm.url, PUBLIC)
        (self.root / "kb.toml").write_text(text, encoding="utf-8")
        self.cfg = Config(self.root / "kb.toml")
        env = self.cfg["llm"]["external"].get("api_key_env") or ""
        self.env = env
        self._patch = mock.patch.dict("os.environ", {env: ""} if env else {})
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_add_fails_with_a_plain_reason_and_sends_nothing(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("不该发请求")):
            try:
                r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
                err = r.get("error") or ""
            except llm.NoKey as e:                       # 命令行里是往上抛，由调用的地方写出来
                err = str(e)
        self.assertEqual(self.llm.requests, [])
        row = self.store.items_page(None, None, 10, 0)[0][0]
        self.assertEqual(row["status"], "failed")
        self.assertTrue(row["error"].startswith("没有外部模型的密钥"), row["error"])
        self.assertNotIn("NoKey", row["error"])
        self.assertIn("没有外部模型的密钥", err or row["error"])

    def test_no_llm_still_works(self):
        r = process_source(self.cfg, self.store, self.write("b.md", self.doc("另一篇")), Options(no_llm=True, category="dev"))
        self.assertEqual(r["status"], "archived", r)

    def test_doctor_says_it_and_does_not_connect(self):
        rep, out = doctor.Report(), io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("不该发请求")), contextlib.redirect_stdout(out):
            doctor.check_model(self.cfg, "external", rep)
        self.assertIn("没有密钥", out.getvalue())
        self.assertIn("不会向这个接口发任何东西", out.getvalue())
        self.assertGreaterEqual(rep.fail, 1)


if __name__ == "__main__":
    unittest.main()
