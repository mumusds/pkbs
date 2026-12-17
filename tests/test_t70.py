"""T70：发布到 PyPI 之前要改的——包的元数据、PyPI 上显示的说明、源码包里放什么、发布流程的形状。规格：docs/10 的 T70。
不上传、不联网：打包用 `--no-isolation`（用本机已经装好的 setuptools），装进新环境用 `--no-index`。"""
import importlib.util
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_release as br  # noqa: E402

PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def _can_build() -> bool:
    """有 build，并且 setuptools 是 pip 装的。Debian 系统自带的那份（dist-packages 里）打了补丁，配别处装的 Python 打不出安装包。"""
    spec = importlib.util.find_spec("setuptools")
    return bool(importlib.util.find_spec("build") and spec and "dist-packages" not in str(spec.origin))


CAN_BUILD = _can_build()


class MetadataTest(unittest.TestCase):
    def test_fields(self):
        self.assertEqual(PROJECT["readme"], "README.pypi.md")
        self.assertEqual(PROJECT["authors"], [{"name": "mumusds"}])                      # 只有名字，不写邮箱
        self.assertGreaterEqual(len(PROJECT["keywords"]), 5)
        c = PROJECT["classifiers"]
        self.assertEqual(len(c), len(set(c)))
        self.assertIn("Development Status :: 4 - Beta", c)
        for v in ("3.11", "3.12", "3.13"):
            self.assertIn(f"Programming Language :: Python :: {v}", c)
        self.assertIn("Natural Language :: Chinese (Simplified)", c)
        self.assertTrue(any(x.startswith("Operating System ::") for x in c))
        self.assertLessEqual({"Homepage", "Documentation", "Changelog", "Issues", "Repository"}, set(PROJECT["urls"]))
        for url in PROJECT["urls"].values():
            self.assertTrue(url.startswith("https://github.com/mumusds/pkbs"), url)

    def test_license_is_the_one_the_owner_chose(self):
        """主人 2026-12-15 定的：AGPL 第 3 版。元数据、仓库里的全文、说明里的写法要是同一个。"""
        self.assertEqual(PROJECT["license"], "AGPL-3.0-or-later")
        self.assertEqual(PROJECT["license-files"], ["LICENSE"])
        self.assertFalse([x for x in PROJECT["classifiers"] if x.startswith("License ::")])      # 新写法下不许再有这类分类
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("GNU AFFERO GENERAL PUBLIC LICENSE", text[:200])
        self.assertIn("Version 3, 19 November 2007", text[:200])
        self.assertEqual([p.name for p in ROOT.iterdir() if p.name.upper().startswith(("LICENSE", "COPYING"))], ["LICENSE"])
        for name in ("README.md", "README.pypi.md"):
            self.assertIn("AGPL-3.0", (ROOT / name).read_text(encoding="utf-8"), name)
        self.assertIn("include LICENSE", (ROOT / "MANIFEST.in").read_text(encoding="utf-8"))

    def test_no_email_anywhere(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8") + (ROOT / "README.pypi.md").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text.replace("@tobilu/qmd", "")))

    def test_dev_extra_has_the_packaging_tools(self):
        dev = PROJECT["optional-dependencies"]["dev"]
        self.assertLessEqual({"build", "twine"}, set(dev))
        self.assertLessEqual(set(PROJECT["optional-dependencies"]["all"]), set(dev))


class PypiReadmeTest(unittest.TestCase):
    TEXT = (ROOT / "README.pypi.md").read_text(encoding="utf-8")

    def test_links_are_absolute(self):
        targets = re.findall(r"\]\(([^)\s]+)\)", self.TEXT) + re.findall(r"<(\S+?)>", self.TEXT)
        self.assertGreaterEqual(len(targets), 4)
        for t in targets:
            self.assertTrue(t.startswith("https://"), f"PyPI 的页面上相对链接是坏的：{t}")
        self.assertNotRegex(self.TEXT, r"\]\((?!https://)")
        self.assertNotRegex(self.TEXT, r"(?<![/\w.])docs/\w+\.md")                    # 也不提仓库里的相对路径

    def test_no_version_numbers(self):
        """这一份不随版本改：里面不写具体的版本号（Python 的最低版本除外）。"""
        self.assertEqual(re.findall(r"\d+\.\d+\.\d+", self.TEXT), [])
        self.assertEqual(sorted(set(re.findall(r"\d+\.\d+", self.TEXT.replace("AGPL-3.0", "")))), ["3.11"])       # 许可证名字里的 3.0 不算

    def test_says_how_to_install(self):
        self.assertIn('pip install "pkbs[all]"', self.TEXT)
        self.assertIn("npm install -g @tobilu/qmd", self.TEXT)                           # qmd 不是 pip 的包，要另装
        self.assertLess(len(self.TEXT.splitlines()), 60)
        for extra in PROJECT["optional-dependencies"]:
            if extra != "dev":
                self.assertIn(f"pkbs[{extra}]", self.TEXT)

    def test_in_release_zip_and_sdist_lists(self):
        names = {f.relative_to(ROOT).as_posix() for f in br.files()}
        self.assertLessEqual({"README.pypi.md", "MANIFEST.in", ".github/workflows/publish.yml"}, names)


class PublishWorkflowTest(unittest.TestCase):
    TEXT = (ROOT / ".github" / "workflows" / "publish.yml").read_text(encoding="utf-8")
    CODE = "\n".join(line for line in TEXT.splitlines() if not line.lstrip().startswith("#"))

    def test_triggers(self):
        self.assertRegex(self.CODE, r"(?m)^on:\n  release:\n    types: \[published\]\n  workflow_dispatch:")
        self.assertRegex(self.CODE, r"options: \[testpypi, pypi\]\n\s+default: testpypi")   # 手动运行默认传到 TestPyPI
        self.assertNotRegex(self.CODE, r"(?m)^\s+push:|pull_request")                        # 普通的推送不会触发上传

    def test_trusted_publishing_no_stored_token(self):
        self.assertEqual(self.CODE.count("id-token: write"), 2)                              # 只有两个上传的任务有
        self.assertRegex(self.CODE, r"(?m)^permissions:\n  contents: read")
        self.assertEqual(self.CODE.count("pypa/gh-action-pypi-publish@release/v1"), 2)
        for word in ("secrets.", "password:", "PYPI_API_TOKEN", "TWINE_PASSWORD", "TWINE_USERNAME", "pypi-AgE"):
            self.assertNotIn(word, self.CODE)
        self.assertNotIn("twine upload", self.CODE)

    def test_environments_and_targets(self):
        self.assertRegex(self.CODE, r"(?s)\n  testpypi:\n.*?environment: testpypi\n.*?repository-url: https://test\.pypi\.org/legacy/")
        self.assertRegex(self.CODE, r"(?s)\n  pypi:\n.*?environment: pypi\n")
        pypi_job = self.CODE.split("\n  pypi:\n")[1]
        self.assertNotIn("repository-url", pypi_job)                                         # 正式的那个用默认地址
        self.assertIn("github.event_name == 'release'", pypi_job)

    def test_builds_with_the_same_script_and_checks_the_tag(self):
        self.assertIn("python3 scripts/build_release.py --pypi", self.CODE)
        self.assertIn("path: dist/pypi/", self.CODE)                                         # 只传这个目录里的两个包，不带发版的压缩包
        self.assertIn('"v$version" != "$TAG"', self.CODE)
        self.assertNotIn("${{ github.event.release.tag_name }}\"", self.CODE.split("run: |")[1])   # 标签名经环境变量进脚本，不直接拼进命令


class ManifestTest(unittest.TestCase):
    def test_manifest_lists_the_source_dirs(self):
        text = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for d in ("docs", "design", "scripts", "extension", "tests", "kb"):
            self.assertRegex(text, rf"(?m)^graft {d}$")
        self.assertRegex(text, r"(?m)^prune tests/e2e/_out$")
        self.assertRegex(text, r"(?m)^prune design/screenshots$")
        self.assertRegex(text, r"(?m)^include LICENSE README\.md README\.pypi\.md ")

    def test_checkers_notice_problems(self):
        """检查包内容的两个函数自己得管用。"""
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp) / "good.tar.gz", Path(tmp) / "bad.tar.gz"
            for path, extra in ((good, ["design/build/lib.mjs"]), (bad, ["tests/e2e/_out/a.png", "kb/__pycache__/x.pyc", "dist/pkbs-1.zip", ".kb/state.db"])):
                with tarfile.open(path, "w:gz") as t:
                    for n in [*br.SDIST_NEEDS, *extra][(1 if path == bad else 0):]:
                        f = Path(tmp) / "f"
                        f.write_text("x", encoding="utf-8")
                        t.add(f, f"pkbs-1/{n}")
            self.assertEqual(br.sdist_problems(good), [])
            got = br.sdist_problems(bad)
            self.assertIn(f"缺 {br.SDIST_NEEDS[0]}", got)
            for n in ("tests/e2e/_out/a.png", "kb/__pycache__/x.pyc", "dist/pkbs-1.zip", ".kb/state.db"):
                self.assertIn(f"不该有 {n}", got)
            wheel = Path(tmp) / "w.whl"
            with zipfile.ZipFile(wheel, "w") as z:
                z.writestr("kb/__init__.py", "")
                z.writestr("kb/extra.py", "")
            got = br.wheel_problems(wheel)
            self.assertIn("安装包里缺 kb/web/app.js", got)
            self.assertIn("安装包里多了 kb/extra.py", got)


@unittest.skipUnless(CAN_BUILD, "没有安装 build，或 setuptools 是系统自带的（pip install build setuptools）：打源码包、从源码包安装的检查跳过")
class SdistTest(unittest.TestCase):
    """真的打一遍：源码包 → 从它打安装包 → 装进新环境。用本机的 setuptools，不联网。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        import contextlib
        import io
        out = io.StringIO()
        real = br.run
        br.run = lambda cmd, **kw: subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)   # 不刷屏
        try:
            with contextlib.redirect_stdout(out):
                cls.sdist, cls.wheel = br.pypi(isolated=False, out=Path(cls.tmp.name) / "pypi", check=False, install=False)
        finally:
            br.run = real

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_contents(self):
        self.assertEqual(br.sdist_problems(self.sdist), [])
        self.assertEqual(br.wheel_problems(self.wheel), [])
        with tarfile.open(self.sdist) as t:
            names = {n.split("/", 1)[1] for n in t.getnames() if "/" in n}
        tracked = subprocess.run(["git", "ls-files", "kb", "docs", "design", "scripts", "extension", "tests", ".github", ".gitignore", "LICENSE"], cwd=ROOT,
                                 capture_output=True, text=True).stdout.split("\n")
        if tracked != [""]:                                                       # 从发版包里跑测试时没有 git
            missing = [n for n in tracked if n and n not in names and (ROOT / n).is_file()
                       and not n.startswith("design/screenshots/")]                # 样稿截图 27 MB：有意不带（T94）
            self.assertEqual(missing, [], "这些进了仓库的文件不在源码包里")
        self.assertFalse(ROOT.joinpath("build").exists())                         # 打完把仓库里的临时目录收拾掉

    def test_metadata_in_the_wheel(self):
        with zipfile.ZipFile(self.wheel) as z:
            meta = z.read(next(n for n in z.namelist() if n.endswith(".dist-info/METADATA"))).decode("utf-8")
        self.assertIn("Description-Content-Type: text/markdown", meta)
        self.assertIn("# pkbs\n", meta)                                           # 说明用的是 README.pypi.md
        self.assertNotIn("发版说明", meta)
        self.assertRegex(meta, r"(?m)^License-Expression: AGPL-3\.0-or-later$")
        self.assertRegex(meta, r"(?m)^License-File: LICENSE$")
        with zipfile.ZipFile(self.wheel) as z:
            self.assertTrue([n for n in z.namelist() if n.endswith("/licenses/LICENSE")])
        self.assertNotRegex(meta, r"(?m)^Author-email")
        self.assertRegex(meta, r"(?m)^Author: mumusds$")

    def test_installs_and_runs(self):
        venv = Path(self.tmp.name) / "venv"
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        py = venv / ("Scripts" if sys.platform == "win32" else "bin")
        subprocess.run([str(py / "pip"), "install", "-q", "--no-index", "--no-deps", str(self.wheel)], check=True, capture_output=True)
        got = subprocess.run([str(py / "kb"), "--version"], capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn(PROJECT["version"], got.stdout)
        lib = Path(self.tmp.name) / "lib"
        lib.mkdir()
        got = subprocess.run([str(py / "kb"), "init", ".", "--no-qmd"], cwd=lib, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        for name in ("kb.toml", "AGENTS.md", "CLAUDE.md", ".claude/skills/kb-contribute"):
            self.assertTrue((lib / name).exists(), name)                           # 模板是从安装包里复制出来的
