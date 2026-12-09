"""验收脚本（T31）：用假模型、不建索引也能跑完；缺东西是“跳过”不是“失败”；一步坏了不耽误后面；报告里没有密钥。"""
import importlib.util
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("acceptance", ROOT / "scripts" / "acceptance.py")
acc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acc)

QMD_STEPS = {"sync", "find", "find_deep"}
# 有的机器装了 qmd，有的没装（CI 上没有）。这里一律当作没装，两边跑的是同一条路
PATH_WITHOUT_QMD = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep) if d and not (Path(d) / "qmd").exists())


def run(*argv: str):
    """跑一遍，返回 (报告, {步骤: 结果})。--no-qmd：自动测试不碰 qmd。"""
    lines: list[str] = []
    with mock.patch.dict(os.environ, {"PATH": PATH_WITHOUT_QMD}):
        text, rows = acc.run(acc.parser().parse_args(["--no-qmd", *argv]), say=lines.append)
    return text, {key: r for key, _title, r, _took in rows}, lines


class AcceptanceTest(unittest.TestCase):
    def test_fake_model_run(self):
        """假模型、没有索引：除了检索那三步跳过，其余都通过；临时目录不留；报告的结构对。"""
        before = set(Path(tempfile.gettempdir()).glob("pkbs-accept-*"))
        text, res, _ = run("--fake-model")
        self.assertEqual(list(res), [k for k, *_ in acc.STEPS])
        self.assertEqual({k for k, r in res.items() if r.status == acc.SKIP}, QMD_STEPS)
        self.assertEqual([(k, r.detail) for k, r in res.items() if r.status == acc.FAIL], [])
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("pkbs-accept-*")), before)
        self.assertIn("# pkbs 验收报告", text)
        self.assertIn("**11 项通过，0 项失败，3 项跳过**", text)
        self.assertEqual(len(re.findall(r"(?m)^\| (?!步骤|---)", text)), len(acc.STEPS))
        self.assertIn("## 跳过的", text)
        self.assertNotIn("## 失败的怎么查", text)
        self.assertIn("没有发给模型", res["sensitive"].detail)
        self.assertIn("认成了标签", res["memo_link"].detail)         # kb link "网址 词 词"：词是标签，不是网址的一部分
        # 报告里没有密码样本、令牌、假密钥的环境变量值
        self.assertNotIn(acc.SECRET, text)
        self.assertNotRegex(text, r"[A-Za-z0-9_\-]{32,}")
        self.assertNotIn("127.0.0.1:", text)

    def test_without_model(self):
        """没给模型：要模型的那一步是跳过；退出码 0。"""
        with mock.patch.object(acc, "run", wraps=acc.run) as spy, mock.patch("builtins.print"), mock.patch.dict(os.environ, {"PATH": PATH_WITHOUT_QMD}):
            code = acc.main(["--no-qmd", "--only", "add_plain,add_model,sensitive"])
        self.assertEqual(code, 0)
        _text, res, _ = run("--only", "add_model")
        self.assertEqual(res["add_model"].status, acc.SKIP)
        self.assertIn("没有配置模型", res["add_model"].detail)
        self.assertEqual(spy.call_count, 1)

    def test_broken_step_does_not_stop_the_rest(self):
        def boom(c):
            raise RuntimeError("故意弄坏的")
        steps = [(k, t, boom if k == "memo_link" else fn) for k, t, fn in acc.STEPS]
        with mock.patch.object(acc, "STEPS", steps):
            text, res, lines = run("--fake-model")
            with mock.patch("builtins.print"), mock.patch.dict(os.environ, {"PATH": PATH_WITHOUT_QMD}):
                code = acc.main(["--no-qmd", "--fake-model", "--only", "memo_link"])
        self.assertEqual(code, 1)
        self.assertEqual(res["memo_link"].status, acc.FAIL)
        self.assertIn("故意弄坏的", res["memo_link"].detail)
        for later in ("browse", "serve", "backup", "remind", "doctor"):
            self.assertEqual(res[later].status, acc.PASS, (later, res[later].detail))
        self.assertIn("## 失败的怎么查", text)
        self.assertIn("**失败**", text)
        self.assertTrue(any(ln.startswith("[失败] 备忘和网址") for ln in lines))

    def test_user_config_and_secrets(self):
        """读用户的 kb.toml：密钥的环境变量没设 → 模型那步跳过并说出变量名；推送地址真的会被请求一次，报告里只留主机名。"""
        got: list[str] = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                got.append(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        hook = f"http://127.0.0.1:{srv.server_address[1]}/send/SECRETHOOKKEY123456"
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "kb.toml"
            toml.write_text('[llm.external]\nbase_url = "https://models.example.invalid/v1"\nmodel = "some-model"\n'
                            'api_key_env = "KB_ACCEPT_TEST_NO_SUCH_KEY"\n[remind]\nwebhook_env = "KB_ACCEPT_TEST_HOOK"\ntitle = "我的提醒"\n', encoding="utf-8")
            try:
                with mock.patch.dict(os.environ, {"KB_ACCEPT_TEST_HOOK": hook}):
                    os.environ.pop("KB_ACCEPT_TEST_NO_SUCH_KEY", None)
                    text, res, _ = run("--config", str(toml), "--only", "add_model,remind")
            finally:
                srv.shutdown()
                srv.server_close()
        self.assertEqual(res["add_model"].status, acc.SKIP)
        self.assertIn("KB_ACCEPT_TEST_NO_SUCH_KEY", res["add_model"].detail)
        self.assertEqual(res["remind"].status, acc.PASS, res["remind"].detail)
        self.assertEqual(len(got), 1)
        self.assertIn("pkbs 验收脚本的测试推送", got[0])
        self.assertIn("我的提醒", got[0])
        self.assertIn("some-model @ models.example.invalid", text)
        self.assertNotIn("SECRETHOOKKEY123456", text)
        self.assertNotIn("/v1", text)

    def test_scrub(self):
        text = acc.scrub("令牌 abcdef123456 密钥 sk-abcdefgh12345678 地址 https://user:pass@host.example/x Bearer qwertyuiop123", ["abcdef123456", ""])
        for bad in ("abcdef123456", "abcdefgh12345678", "user:pass", "qwertyuiop123"):
            self.assertNotIn(bad, text)
        self.assertIn("host.example", text)

    def test_set_key(self):
        text = '[llm.external]\nbase_url = "a"   # 说明\nmodel = "m"\n[llm.local]\nbase_url = ""\n'
        out = acc.set_key(text, "llm.external", "base_url", "https://x/v1")
        self.assertIn('[llm.external]\nbase_url = "https://x/v1" # 说明\nmodel = "m"\n[llm.local]\nbase_url = ""\n', out)
        self.assertIn('vision_model = "v"', acc.set_key(text, "llm.external", "vision_model", "v").split("[llm.local]")[0])


class GlobalIndexGuard(unittest.TestCase):
    """测试不碰全局的 QMD 索引：临时库没有自己的 .qmd 时，索引被指到一个临时文件；有的不动。"""

    def test_qmd_env_in_tests(self):
        import tests.support  # noqa: F401  导入时装上隔离
        from kb import search
        with tempfile.TemporaryDirectory() as tmp:
            bare = search.qmd_env(Path(tmp))
            self.assertIn("INDEX_PATH", bare)
            self.assertNotIn(str(Path.home() / ".cache"), bare["INDEX_PATH"])
            (Path(tmp) / ".qmd").mkdir()
            self.assertNotIn("INDEX_PATH", search.qmd_env(Path(tmp)))


if __name__ == "__main__":
    unittest.main()
