"""T48：scripts/kb_sync.sh 的整条流程。规格：docs/10 的 T48。
git 是真的（本机的裸仓库当远端），bench_gate.py 是真的；kb sync 和 qmd 是假的，只把调用记下来：不碰真实的库、索引和模型。
读密钥文件的那几种情况在 tests/test_rename.py 的 SyncScriptEnvTest；输入法在 tests/test_e2e.py 的 TagSearchE2E.test_ime。"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from kb import __main__ as cli
from kb import backup
from unittest import mock
from tests.test_backup_verify import VerifyCase

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "kb_sync.sh"
TOML = '[llm.external]\nbase_url = "https://api.example.invalid/v1"\napi_key_env = "{env}"\nmodel = "m"\n'
GIT_ENV = {"GIT_AUTHOR_NAME": "test", "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "test",
           "GIT_COMMITTER_EMAIL": "test@example.invalid", "GIT_CONFIG_NOSYSTEM": "1"}


def bench(r3, miss=()):
    """造一份 qmd bench --json 的输出：只放 bench_gate.py 读的字段。"""
    results = [{"id": q, "backends": {"full": {"recall_at_3": 0 if q in miss else 1, "unmatched_expected_files": ["dev/a.md"] if q in miss else [],
                                                "top_files": ["dev/b.md", "dev/c.md"]}}} for q in ("q1", "q2")]
    return {"summary": {"full": {"avg_recall_at_1": r3, "avg_recall_at_3": r3, "avg_mrr": r3, "avg_latency_ms": 12}}, "results": results}


class SyncFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.t = Path(self.tmp.name)
        self.home, self.lib, self.bin = t / "home", t / "lib", t / "bin"
        for d in (self.home, self.bin):
            d.mkdir()
        self.calls = t / "calls"
        # 假的 kb sync：记一行，按 KB_STUB_EXIT 退出；别的 python3（读 kb.toml、bench_gate.py）用真的
        (self.bin / "python3").write_text(
            f'#!/bin/sh\nif [ "$1" = "-m" ] && [ "$2" = "kb" ]; then echo "kb $3" >> "{self.calls}"; exit "${{KB_STUB_EXIT:-0}}"; fi\n'
            f'exec "{sys.executable}" "$@"\n')
        # 假的 qmd：记一行；bench 时先打一行警告（bench_gate.py 要跳过它），再输出 BENCH_JSON 那个文件
        (self.bin / "qmd").write_text(
            f'#!/bin/sh\necho "qmd $*" >> "{self.calls}"\n'
            'if [ "$1" = "bench" ]; then echo "warning: 模型还在加载"; cat "$BENCH_JSON"; fi\n')
        for f in self.bin.iterdir():
            f.chmod(0o755)
        self.bench_file = t / "bench.json"
        self.bench_file.write_text(json.dumps(bench(0.9)))

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV, "HOME": str(self.home)},
                              capture_output=True, text=True, check=True).stdout

    def make_lib(self, repo=True, remote=True, key_env="DEEPSEEK_API_KEY"):
        """知识库目录。remote 时：裸仓库当远端，另一个克隆往上推了一个 eval/fixture.json（库里还没拉）。"""
        if remote:
            bare = self.t / "remote.git"
            self.git("init", "-q", "--bare", "-b", "main", str(bare))
            self.git("clone", "-q", str(bare), str(self.lib))
        else:
            self.lib.mkdir()
            if repo:
                self.git("init", "-q", "-b", "main", cwd=self.lib)
        (self.lib / "kb.toml").write_text(TOML.format(env=key_env))
        if repo:
            self.git("add", "kb.toml", cwd=self.lib)
            self.git("commit", "-q", "-m", "init", cwd=self.lib)
        if remote:
            self.git("push", "-q", "-u", "origin", "main", cwd=self.lib)
            other = self.t / "other"
            self.git("clone", "-q", str(self.t / "remote.git"), str(other))
            (other / "eval").mkdir()
            (other / "eval" / "fixture.json").write_text('{"description": "例子", "version": 1, "queries": []}\n')
            self.git("add", "eval", cwd=other)
            self.git("commit", "-q", "-m", "加评测", cwd=other)
            self.git("push", "-q", cwd=other)

    def run_sync(self, **env):
        e = {"HOME": str(self.home), "KB_ROOT": str(self.lib), "PATH": f"{self.bin}:{os.environ['PATH']}",
             "BENCH_JSON": str(self.bench_file), "GIT_CEILING_DIRECTORIES": str(self.t), **GIT_ENV, **env}
        return subprocess.run(["bash", str(SCRIPT)], env=e, capture_output=True, text=True)

    def called(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_full_flow(self):
        self.make_lib()
        p = self.run_sync(DEEPSEEK_API_KEY="x")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((self.lib / "eval" / "fixture.json").exists())                  # 拉下来了
        self.assertEqual(self.called(), ["kb sync", "qmd cleanup", "qmd bench eval/fixture.json --json"])
        self.assertEqual(json.loads((self.lib / "eval" / "bench_latest.json").read_text().split("\n", 1)[1])["summary"]["full"]["avg_recall_at_3"], 0.9)
        self.assertIn("评测通过：full R@3=0.900 ≥ 0.85", p.stdout)

    def test_gate_fails(self):
        self.make_lib()
        self.bench_file.write_text(json.dumps(bench(0.5, miss=("q2",))))
        p = self.run_sync(DEEPSEEK_API_KEY="x")
        self.assertEqual(p.returncode, 1)
        self.assertIn("评测未通过：full R@3=0.500 < 0.85", p.stderr)
        self.assertIn("未命中 [q2] 期望 ['dev/a.md']", p.stdout)

    def test_min_recall_env(self):
        self.make_lib()
        self.bench_file.write_text(json.dumps(bench(0.5)))
        p = self.run_sync(DEEPSEEK_API_KEY="x", MIN_RECALL_AT_3="0.4")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("评测通过：full R@3=0.500 ≥ 0.4", p.stdout)

    def test_sync_failure_stops(self):
        self.make_lib()
        p = self.run_sync(DEEPSEEK_API_KEY="x", KB_STUB_EXIT="3")
        self.assertEqual(p.returncode, 3)
        self.assertEqual(self.called(), ["kb sync"])                                    # 不清理、不评测

    def test_not_a_repo(self):
        self.make_lib(repo=False, remote=False)
        p = self.run_sync(DEEPSEEK_API_KEY="x")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.called(), ["kb sync", "qmd cleanup"])                     # 没有 eval/fixture.json：不评测

    def test_repo_without_remote(self):
        self.make_lib(remote=False)
        p = self.run_sync(DEEPSEEK_API_KEY="x")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.called(), ["kb sync", "qmd cleanup"])

    def test_pull_not_fast_forward_stops(self):
        self.make_lib()
        (self.lib / "本地.md").write_text("本地改的\n")
        self.git("add", "本地.md", cwd=self.lib)
        self.git("commit", "-q", "-m", "本地", cwd=self.lib)
        p = self.run_sync(DEEPSEEK_API_KEY="x")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.called(), [])                                            # 拉不下来就不往下走

    def test_key_name_from_config(self):
        self.make_lib(remote=False)
        p = self.run_sync(OPENAI_API_KEY="x")                                          # 设了 OPENAI_API_KEY 也不算
        self.assertEqual(p.returncode, 1)
        self.assertIn("需要设置 DEEPSEEK_API_KEY（kb.toml 的 api_key_env）", p.stderr)
        self.assertEqual(self.called(), [])
        (self.home / ".config" / "pkbs").mkdir(parents=True)
        (self.home / ".config" / "pkbs" / "env").write_text("DEEPSEEK_API_KEY=from-file\n")
        self.assertEqual(self.run_sync().returncode, 0)                                  # 从密钥文件里读到

    def test_local_only_needs_no_key(self):
        self.make_lib(remote=False)
        (self.lib / "kb.toml").write_text('[llm.external]\nbase_url = ""\napi_key_env = "OPENAI_API_KEY"\n')
        p = self.run_sync()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.called(), ["kb sync", "qmd cleanup"])

    def test_kb_config_env(self):
        self.make_lib(remote=False)
        other = self.t / "other.toml"
        other.write_text(TOML.format(env="OTHER_KEY"))
        p = self.run_sync(KB_CONFIG=str(other), DEEPSEEK_API_KEY="x")
        self.assertEqual(p.returncode, 1)
        self.assertIn("需要设置 OTHER_KEY", p.stderr)
        self.assertEqual(self.run_sync(KB_CONFIG=str(other), OTHER_KEY="x").returncode, 0)


class BackupCountTest(VerifyCase):
    """恢复演练时发现：同一个包，备份说 17 个文件、验证说 19 个、恢复说 34 个。现在都是包里除了清单以外的文件数。"""

    def test_same_count_everywhere(self):
        self.fill(2)
        self.cfg.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.overlay_file.write_text("{}", encoding="utf-8")              # 后台改过的设置也在包里
        out = backup.create(self.cfg, self.store)
        with tarfile.open(out["file"]) as tar:
            want = sum(m.isfile() and m.name != "backup.json" for m in tar.getmembers())
        self.assertEqual(out["files"], want)
        self.assertIn(f"，{want} 个文件", out["message"])
        self.assertEqual(out["check"]["files"], want)
        self.assertTrue(out["message"].endswith(f"已验证：{want} 个文件，2 篇文档"))
        self.assertEqual(backup.restore(out["file"], str(Path(self.tmp.name) / "r"))["files"], want)


class VerifyAnywhereTest(VerifyCase):
    """恢复演练时发现：kb backup --verify <包> 要在知识库目录里才能运行。库所在的盘坏了、换了机器时正要用它。"""

    def run_in(self, where, *argv, env=None):
        out, err, cwd = io.StringIO(), io.StringIO(), os.getcwd()
        os.chdir(where)
        try:
            with mock.patch.object(sys, "argv", ["kb", *argv]), mock.patch.dict(os.environ, env or {}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main()
        finally:
            os.chdir(cwd)
        return code, out.getvalue(), err.getvalue()

    def test_verify_without_library(self):
        self.fill(1)
        f = backup.create(self.cfg, self.store, check=False)["file"]
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        os.environ.pop("KB_CONFIG", None)
        code, out, err = self.run_in(empty, "backup", "--verify", f)
        self.assertEqual(code, 0, err)
        self.assertRegex(out.strip(), r"^已验证：\d+ 个文件，1 篇文档$")
        code, out, err = self.run_in(empty, "backup", "--verify", str(empty / "没有.tar.gz"))
        self.assertEqual((code, out.splitlines()[0], out.splitlines()[-1]), (1, f"  [问题] 找不到备份文件 {empty / '没有.tar.gz'}", "验证没过：1 个问题"))
        with self.assertRaisesRegex(SystemExit, "找不到 kb.toml"):                     # 做备份照旧要知识库
            self.run_in(empty, "backup")

    def test_verify_on_client(self):
        self.fill(1)
        f = backup.create(self.cfg, self.store, check=False)["file"]
        client = Path(self.tmp.name) / "client"
        client.mkdir()
        (client / "kb.toml").write_text('[remote]\nurl = "http://127.0.0.1:9"\ntoken_env = "KB_TOKEN"\n', encoding="utf-8")
        code, out, err = self.run_in(client, "backup", "--verify", f)
        self.assertEqual(code, 0, out + err)


if __name__ == "__main__":
    unittest.main()
