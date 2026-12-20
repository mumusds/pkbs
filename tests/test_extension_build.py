"""扩展的两个包（T12，docs/07-EXTENSION.md 第 5 节）：不需要浏览器的检查。"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
SCRIPT = ROOT / "scripts" / "build_extension.py"

spec = importlib.util.spec_from_file_location("build_extension", SCRIPT)
bx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bx)

PERMISSIONS = ["activeTab", "scripting", "storage", "contextMenus"]       # docs/07 第 6 节那张表


class MergeTest(unittest.TestCase):
    def test_merge_rules(self):
        base = {"a": 1, "b": {"x": 1, "y": [1, 2], "z": {"k": 1}}, "c": [1], "gone": True}
        over = {"b": {"y": [3], "z": {"k": None, "n": 2}, "new": "v"}, "c": [9, 9], "gone": None, "extra": {"q": 1}}
        self.assertEqual(bx.merge(base, over), {"a": 1, "b": {"x": 1, "y": [3], "z": {"n": 2}, "new": "v"}, "c": [9, 9], "extra": {"q": 1}})
        self.assertEqual(base["b"]["z"], {"k": 1})                          # 不改传进来的字典


class ExtensionBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="kb-ext-"))
        cls.before = (EXT / "manifest.json").read_text(encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), "--out", str(cls.tmp)], capture_output=True, text=True)
        assert p.returncode == 0, p.stdout + p.stderr
        cls.c, cls.f = cls.tmp / "kb-extension-chromium", cls.tmp / "kb-extension-firefox"
        cls.mc = json.loads((cls.c / "manifest.json").read_text(encoding="utf-8"))
        cls.mf = json.loads((cls.f / "manifest.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_manifest_is_generated(self):
        want = bx.dump(bx.manifest("chromium"))
        self.assertEqual(self.before, want)                                 # 提交在库里的那份就是合并结果
        self.assertEqual((EXT / "manifest.json").read_text(encoding="utf-8"), want)   # 构建没有把它改成别的
        self.assertEqual((self.c / "manifest.json").read_text(encoding="utf-8"), want)

    def test_build_makes_two_packages(self):
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()),
                         ["kb-extension-chromium", "kb-extension-chromium-0.3.13.zip", "kb-extension-firefox", "kb-extension-firefox-0.3.13.zip",
                          "kb-extension-source-0.3.13.zip"])
        files = lambda d: sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file())
        self.assertEqual(files(self.c), files(self.f))
        names = files(self.c)
        for must in ("manifest.json", "background.js", "lib.js", "popup.html", "popup.js", "options.html", "vault.html", "sodium.js", "ui.css", "tokens.css", "icons/128.png"):
            self.assertIn(must, names)
        self.assertEqual([n for n in names if n.startswith("manifest.") and n != "manifest.json"], [])   # 各份差异清单不进包
        self.assertNotIn("README.md", names)
        self.assertEqual([n for n in names if n.startswith("store/") or n == "SOURCES.md"], [])           # 上架用的文字不进安装包
        for n in names:                                                     # 只有清单不同，其余逐字节相同，也和源码相同
            if n != "manifest.json":
                self.assertEqual((self.c / n).read_bytes(), (self.f / n).read_bytes(), n)
                src = EXT.parent / n if n == "LICENSE" else EXT / n          # 许可证来自仓库根目录（0.3.13 起进安装包）
                self.assertEqual((self.c / n).read_bytes(), src.read_bytes(), n)
        self.assertNotEqual(self.mc, self.mf)
        for browser, d in (("chromium", self.c), ("firefox", self.f)):
            with zipfile.ZipFile(self.tmp / f"kb-extension-{browser}-0.3.13.zip") as z:
                self.assertEqual(sorted(z.namelist()), names)               # 清单在压缩包最外层
                self.assertEqual(z.read("manifest.json"), (d / "manifest.json").read_bytes())
                self.assertIsNone(z.testzip())

    def test_build_is_repeatable(self):
        with tempfile.TemporaryDirectory() as again:
            bx.build(Path(again))
            for z in self.tmp.glob("*.zip"):
                self.assertEqual(z.read_bytes(), (Path(again) / z.name).read_bytes(), z.name)

    def test_firefox_manifest_shape(self):
        # T61：写明会发出去的数据（页面内容、网址、保险箱的密文）；140 起浏览器自己请用户同意
        self.assertEqual(self.mf["browser_specific_settings"]["gecko"], {
            "id": "pkbs@pkbs.ai", "strict_min_version": "140.0",
            "data_collection_permissions": {"required": ["websiteContent", "browsingActivity", "authenticationInfo"]}})
        self.assertNotIn("gecko_android", self.mf["browser_specific_settings"])      # 不声称支持安卓：没有右键菜单和小窗口
        self.assertEqual(self.mf["background"], {"scripts": ["lib.js", "background.js"]})
        for cmd in self.mf["commands"].values():
            self.assertNotIn("global", cmd)
        self.assertEqual(self.mf["commands"]["open-input"]["suggested_key"], {"default": "Alt+Shift+L"})
        self.assertIn("if (typeof importScripts === 'function') importScripts('lib.js');", (EXT / "background.js").read_text(encoding="utf-8"))

    def test_chromium_manifest_shape(self):
        self.assertEqual(self.mc["background"], {"service_worker": "background.js"})
        self.assertNotIn("browser_specific_settings", self.mc)
        self.assertEqual(self.mc["commands"]["open-input"], {"suggested_key": {"default": "Ctrl+Shift+9"}, "global": True, "description": self.mc["commands"]["open-input"]["description"]})

    def test_commands(self):
        for m in (self.mc, self.mf):                                        # 07 的 4.4
            self.assertEqual(sorted(m["commands"]), ["_execute_action", "open-input", "save-selection"])
            self.assertEqual(m["commands"]["_execute_action"]["suggested_key"], {"default": "Alt+Shift+K"})
            self.assertEqual(m["commands"]["save-selection"]["suggested_key"], {"default": "Alt+Shift+S"})
            self.assertEqual(m["manifest_version"], 3)

    def test_no_browser_sniffing(self):
        for p in sorted(EXT.glob("*.js")):
            if p.name == "sodium.js":                                       # 第三方的加密库，原样带着
                continue
            self.assertNotIn("navigator.userAgent", p.read_text(encoding="utf-8"), p.name)

    def test_no_new_permissions(self):
        for m in (self.mc, self.mf):
            self.assertEqual(m["permissions"], PERMISSIONS)
            self.assertEqual(m["optional_host_permissions"], ["http://*/*", "https://*/*"])
            self.assertNotIn("host_permissions", m)

    def test_versions_agree(self):
        self.assertEqual((self.mc["version"], self.mf["version"]), ("0.3.13", "0.3.13"))
        self.assertEqual(json.loads((EXT / "manifest.base.json").read_text(encoding="utf-8"))["version"], "0.3.13")

    def test_referenced_files_exist(self):
        for m, d in ((self.mc, self.c), (self.mf, self.f)):
            refs = list(m["icons"].values()) + list(m["action"]["default_icon"].values()) + [m["action"]["default_popup"], m["options_ui"]["page"]]
            refs += m["background"].get("scripts", []) + ([m["background"]["service_worker"]] if "service_worker" in m["background"] else [])
            for r in refs:
                self.assertTrue((d / r).is_file(), r)
        for page in ("popup.html", "options.html", "vault.html"):
            for src in re.findall(r'(?:src|href)="([^"#:]+\.(?:js|css))"', (self.c / page).read_text(encoding="utf-8")):
                self.assertTrue((self.c / src).is_file(), f"{page} 引用了 {src}")

    def test_web_ext_lint(self):
        tool = ["web-ext"] if shutil.which("web-ext") else ["npx", "--no-install", "web-ext"]      # 全局装的在 PATH 上（CI 里是这样）
        if subprocess.run(tool + ["--version"], capture_output=True).returncode != 0:
            self.skipTest("没有装 web-ext：web-ext lint 未运行")
        p = subprocess.run(tool + ["lint", "-s", str(self.f), "--output", "json"], capture_output=True, text=True)
        res = json.loads(p.stdout)
        self.assertEqual(res["summary"]["errors"], 0, p.stdout[:2000])
        warned = {w["code"] for w in res["warnings"]}
        self.assertNotIn("MISSING_DATA_COLLECTION_PERMISSIONS", warned)            # T61
        self.assertNotIn("KEY_FIREFOX_UNSUPPORTED_BY_MIN_VERSION", warned)
        # 剩下的一条是知道的：安卓 142 起才认这个键（我们不声称支持安卓）。给 innerHTML 赋值的那条 T71 去掉了
        self.assertLessEqual(warned, {"KEY_FIREFOX_ANDROID_UNSUPPORTED_BY_MIN_VERSION"}, p.stdout[:2000])


if __name__ == "__main__":
    unittest.main()
