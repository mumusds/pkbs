"""包名改成 pkbs（T25）：打包配置、发版脚本、同步脚本读密钥文件的顺序，以及旧名字只留在该留的地方。"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location("build_release", ROOT / "scripts" / "build_release.py")
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)

OLD = re.compile(r"agent[-_]kb")
# 旧名字还可以出现的地方。值是一个判断：这一行为什么可以留着
KEEP = {
    "docs/10-WORKPACKAGES.md": lambda line: True,                       # 任务记录是历史，不改写
    "docs/12-HANDOFF.md": lambda line: True,
    "tests/test_rename.py": lambda line: True,
    "scripts/build_release.py": lambda line: "OLD_NAMES" in line,       # 清理旧安装包用
    "scripts/kb_sync.sh": lambda line: ".config/agent-kb/env" in line,  # 旧位置还认
    "extension/manifest.firefox.json": lambda line: "kb@agent-kb.local" in line,   # 扩展 ID 改了就是另一个扩展
    "tests/test_extension_build.py": lambda line: "kb@agent-kb.local" in line,
    "docs/07-EXTENSION.md": lambda line: "kb@agent-kb.local" in line,
    # 代码块的真实结构样本（T26）：这两份是 README 页面当时的快照，里面有讲“从旧名字升级”的那几句
    **{f"tests/samples/code/github/{n}": (lambda line: True) for n in ("03.html", "04.html", "03.expected.json", "04.expected.json")},
}
# 这两份文档里，旧名字只能出现在讲“从旧名字升级”的那一段（起止标记之间），和开头交代改名的那一句
SECTIONS = {
    "README.md": ("## 0.7.0 发版说明", "## 0.6.0 发版说明"),
    "docs/DEPLOY.md": ("**从 0.6.0 升到 0.7.0", "**从 0.5.0 升到 0.6.0"),
}


# 扩展的 ID 定过不改（T71 上架的步骤和测试里要原样写出来）
ID_OK = ("docs/DEPLOY.md", "tests/test_t71.py")


def allowed(rel: str, lines: list[str], i: int) -> bool:
    if rel in ID_OK and "kb@agent-kb.local" in lines[i] and not OLD.search(lines[i].replace("kb@agent-kb.local", "")):
        return True
    if rel in KEEP:
        return KEEP[rel](lines[i])
    if rel in SECTIONS:
        start, end = SECTIONS[rel]
        inside = False
        for line in lines[:i + 1]:
            inside = True if line.startswith(start) else False if line.startswith(end) else inside
        return inside or (rel == "README.md" and i < 5 and "以前是" in lines[i])
    return False


class PackageNameTest(unittest.TestCase):
    def setUp(self):
        self.project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    def test_package_is_pkbs_and_command_stays_kb(self):
        self.assertEqual(self.project["name"], "pkbs")
        self.assertEqual(self.project["scripts"], {"kb": "kb.__main__:main"})     # 命令和导入名没改
        self.assertEqual(br.NAME, self.project["name"])

    def test_version_matches_module(self):
        import kb
        self.assertEqual(kb.__version__, self.project["version"])

    def test_old_name_only_where_allowed(self):
        bad = []
        for f in br.files():
            rel = f.relative_to(ROOT).as_posix()
            try:
                text = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            lines = text.splitlines()
            for i, line in enumerate(lines):
                if OLD.search(line) and not allowed(rel, lines, i):
                    bad.append(f"{rel}:{i + 1}: {line.strip()[:80]}")
        self.assertEqual(bad, [], "这些地方还写着旧包名 agent-kb")

    # 包传到 PyPI 了没有（T70）。主人说“传上去了”之后的那个提交把它改成 True，同时改 README“安装”、DEPLOY 1.3、
    # 缺 PyNaCl 的提示（pip install "pkbs[vault]"）、12 第 2 节那两条。在那之前，提示和文档里照旧不让人按包名装。
    PUBLISHED = False

    def test_no_install_by_package_name(self):
        """包没有发布到 PyPI：提示和文档里不能让人按包名去装。"""
        if self.PUBLISHED:
            self.skipTest("包已经在 PyPI 上了")
        bad = []
        for f in br.files():
            rel = f.relative_to(ROOT).as_posix()
            # README.pypi.md 只显示在 PyPI 的页面上（看到它的时候包已经在那儿了）；DEPLOY“发布（给维护者）”讲的是传上去之后怎么试装
            if rel in ("docs/10-WORKPACKAGES.md", "docs/12-HANDOFF.md", "tests/test_rename.py", "README.pypi.md", "tests/test_t70.py"):
                continue
            try:
                lines = f.read_text(encoding="utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            bad += [f"{rel}:{i}" for i, line in enumerate(lines, 1) if re.search(r'pip install "?pkbs\b', line)]
        self.assertEqual(bad, [], "这些地方还在让人 pip install pkbs")

    def test_missing_pynacl_message(self):
        import builtins
        from unittest import mock
        from kb import vault
        from kb.search import KBError
        real = builtins.__import__

        def fake(name, *a, **kw):
            if name.split(".")[0] == "nacl":
                raise ImportError(name)
            return real(name, *a, **kw)

        with mock.patch.object(builtins, "__import__", fake), self.assertRaises(KBError) as cm:
            vault._nacl()
        self.assertIn("pip install pynacl", str(cm.exception))
        self.assertIn('pip install ".[vault]"', str(cm.exception))
        self.assertNotIn("pkbs[", str(cm.exception))

    def test_gitignore_has_new_zip_name(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("pkbs.zip", lines)
        self.assertNotIn("agent-kb.zip", lines)


class SyncScriptEnvTest(unittest.TestCase):
    """scripts/kb_sync.sh：密钥文件先找 ~/.config/pkbs/env，没有再读 ~/.config/agent-kb/env。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.home, self.lib, self.bin = t / "home", t / "lib", t / "bin"
        for d in (self.home, self.lib, self.bin):
            d.mkdir()
        # 假的 git、python3、qmd：不碰真实的仓库、知识库和索引，只把脚本拿到的密钥记下来
        (self.bin / "git").write_text("#!/bin/sh\nexit 1\n")
        # 只拦 python3 -m kb：脚本里别的 python3（读 kb.toml 里的 api_key_env）用真的
        (self.bin / "python3").write_text(f'#!/bin/sh\nif [ "$1" = "-m" ]; then printf "%s" "$OPENAI_API_KEY" > "{t}/seen"; exit 0; fi\n'
                                          f'exec "{sys.executable}" "$@"\n')
        (self.lib / "kb.toml").write_text('[llm.external]\nbase_url = "https://api.example.invalid/v1"\napi_key_env = "OPENAI_API_KEY"\nmodel = "m"\n')
        (self.bin / "qmd").write_text("#!/bin/sh\nexit 0\n")
        for f in self.bin.iterdir():
            f.chmod(0o755)
        self.seen = t / "seen"

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, key):
        d = self.home / ".config" / name
        d.mkdir(parents=True)
        (d / "env").write_text(f"OPENAI_API_KEY={key}\n")

    def run_sync(self):
        env = {"HOME": str(self.home), "KB_ROOT": str(self.lib), "PATH": f"{self.bin}:{os.environ['PATH']}"}
        return subprocess.run(["bash", str(ROOT / "scripts" / "kb_sync.sh")], env=env, capture_output=True, text=True)

    def test_new_location(self):
        self.put("pkbs", "new-key")
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.seen.read_text(), "new-key")

    def test_old_location_still_read(self):
        self.put("agent-kb", "old-key")
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.seen.read_text(), "old-key")

    def test_new_wins_when_both_exist(self):
        self.put("agent-kb", "old-key")
        self.put("pkbs", "new-key")
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.seen.read_text(), "new-key")

    def test_neither_fails_with_message(self):
        p = self.run_sync()
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("需要设置 OPENAI_API_KEY", p.stderr)
        self.assertFalse(self.seen.exists())


if __name__ == "__main__":
    unittest.main()


class BuildTestStepTest(unittest.TestCase):
    """发版脚本跑测试那一步：输出写进文件，没通过时把最后几十行打出来（以前整个丢掉，看不出是哪一项）。"""

    def test_failure_shows_tail_and_log(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "out.log"
            cmd = [sys.executable, "-c", "import sys\nfor i in range(100): print('第', i, '行')\nprint('FAIL: test_x'); sys.exit(1)"]
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err), \
                    self.assertRaises(SystemExit) as cm:
                br.run_tests(dict(os.environ), cmd=cmd, log=log)
            self.assertIn(str(log), str(cm.exception.code))
            self.assertIn("FAIL: test_x", err.getvalue())
            self.assertNotIn("第 0 行", err.getvalue())                  # 只打最后 60 行
            self.assertIn("第 0 行", log.read_text(encoding="utf-8"))     # 文件里是全部

    def test_success_is_quiet(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                br.run_tests(dict(os.environ), cmd=[sys.executable, "-c", "print('ok')"], log=Path(d) / "out.log")
            self.assertNotIn("ok\n", out.getvalue())
