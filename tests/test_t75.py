"""T75：打包时不再警告“数据目录不在 packages 里”；CI 里真的跑 web-ext lint。规格：docs/10 的 T75。"""
import importlib.util
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from tests.test_t70 import CAN_BUILD

ROOT = Path(__file__).resolve().parent.parent


class PackagesTest(unittest.TestCase):
    def test_every_importable_folder_is_listed(self):
        """kb/ 下每个能写成包名的目录（名字不以点开头、不是缓存）都列在 packages 里；以点开头的只能靠 package-data 带上。"""
        conf = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]
        want = {"kb"}
        for d in (ROOT / "kb").rglob("*"):
            parts = d.relative_to(ROOT).parts
            if d.is_dir() and not any(p.startswith(".") or p == "__pycache__" for p in parts) \
                    and any(f.is_file() for f in d.iterdir()):
                want.add(".".join(parts))
        self.assertEqual(set(conf["packages"]), want)
        hidden = [g for g in conf["package-data"]["kb"] if "/." in g]
        self.assertEqual(hidden, ["templates/.claude/skills/kb-contribute/*"])

    @unittest.skipUnless(CAN_BUILD, "没有安装 build，或 setuptools 是系统自带的：真打包的检查跳过")
    def test_building_gives_no_absent_package_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            import shutil
            shutil.copytree(ROOT, src, ignore=shutil.ignore_patterns(".git", "dist", "build", "node_modules", "_out", "__pycache__", "*.egg-info", ".kb"))
            p = subprocess.run([sys.executable, "-m", "build", "--wheel", "--no-isolation", "-o", str(Path(tmp) / "out"), str(src)],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stdout[-2000:] + p.stderr[-2000:])
            self.assertNotIn("is absent from the `packages` configuration", p.stdout + p.stderr)


class CiTest(unittest.TestCase):
    TEXT = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    def test_ci_installs_web_ext_and_refuses_a_skip(self):
        self.assertIn("npm install -g --no-audit --no-fund web-ext@", self.TEXT)
        self.assertIn("tests.test_extension_build.ExtensionBuildTest.test_web_ext_lint", self.TEXT)
        self.assertIn("! grep -q skipped lint.log", self.TEXT)                       # 没装上时这一步要失败，不能悄悄跳过

    def test_the_named_test_exists(self):
        spec = importlib.util.spec_from_file_location("teb_t75", ROOT / "tests" / "test_extension_build.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(callable(getattr(mod.ExtensionBuildTest, "test_web_ext_lint")))


if __name__ == "__main__":
    unittest.main()
