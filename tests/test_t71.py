"""T71：Firefox 上架之前要改的。不需要浏览器的检查（截图和图标在 tests/test_e2e.py 的 test_store_shots_and_icons）。"""
import hashlib
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
STORE = EXT / "store"

spec = importlib.util.spec_from_file_location("build_extension_t71", ROOT / "scripts" / "build_extension.py")
bx = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bx)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class NoInnerHtmlTest(unittest.TestCase):
    def test_nothing_is_assigned_to_innerhtml(self):
        """给 innerHTML、outerHTML 赋值，或者调 insertAdjacentHTML、document.write：扩展自己的脚本里一处都没有。"""
        bad = []
        for f in sorted(EXT.glob("*.js")):
            if f.name == "sodium.js":
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                code = re.sub(r"/\*.*?\*/|//.*$", "", line)
                if re.search(r"\.(innerHTML|outerHTML)\s*\+?=(?!=)|insertAdjacentHTML|document\.write", code):
                    bad.append(f"{f.name}:{i}")
        self.assertEqual(bad, [])

    def test_icons_go_through_the_parser(self):
        text = (EXT / "lib.js").read_text(encoding="utf-8")
        self.assertEqual(text.count("KB.svgFill(svg, "), 2)
        self.assertIn("new DOMParser().parseFromString(", text)
        self.assertIn("'image/svg+xml'", text)

    def test_every_icon_is_well_formed_svg(self):
        """图标现在按 XML 解析：写错一个标签，整个图标就画不出来。这里把表里的每一段都按 XML 解析一遍。"""
        import xml.etree.ElementTree as ET
        text = (EXT / "lib.js").read_text(encoding="utf-8")
        table = text[text.index("ICONS: {"):text.index("icon(name, cls)")]
        icons = re.findall(r"^\s+(\w+): '([^']+)',$", table, re.M)
        self.assertGreaterEqual(len(icons), 12)
        logo = re.search(r"KB\.svgFill\(svg, '([^']+)'\);", text).group(1)
        for name, inner in icons + [("logo", logo)]:
            with self.subTest(icon=name):
                root = ET.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{inner}</svg>')
                self.assertGreaterEqual(len(root), 1)
        used = set(re.findall(r'data-icon="(\w+)"', "".join(f.read_text(encoding="utf-8") for f in EXT.glob("*.html"))))
        self.assertLessEqual(used, {n for n, _ in icons})


class SourcesTest(unittest.TestCase):
    TEXT = (EXT / "SOURCES.md").read_text(encoding="utf-8")

    def test_sodium_hash_is_the_one_written_down(self):
        got = sha((EXT / "sodium.js").read_bytes())
        self.assertIn(f"{got}  extension/sodium.js", self.TEXT)
        self.assertEqual(got, sha((ROOT / "kb" / "web" / "sodium.js").read_bytes()))

    def test_upstream_parts_match(self):
        """去掉说明、从空行处切开，两段的哈希就是 SOURCES.md 里写的上游文件的哈希（和 tests/test_t58.py 的 SodiumTest 同一个切法）。"""
        text = (EXT / "sodium.js").read_text(encoding="utf-8")
        head, _, rest = text.partition("*/\n")
        self.assertEqual(head.count("\n"), 1)                                  # 说明是两行
        core, _, wrappers = rest.partition("\n\n")
        for name, part in (("libsodium-sumo.js", core + "\n"), ("libsodium-wrappers.js", wrappers.rstrip("\n") + "\n")):
            self.assertIn(f"{sha(part.encode())}  {name}", self.TEXT, name)

    def test_names_the_packages(self):
        for must in ("libsodium-sumo@0.8.4", "libsodium-wrappers-sumo@0.8.4", "dist/modules-sumo/libsodium-sumo.js",
                     "dist/modules-sumo/libsodium-wrappers.js", "ISC", "https://github.com/jedisct1/libsodium.js"):
            self.assertIn(must, self.TEXT)
        self.assertIn("SOURCES.md", (EXT / "README.md").read_text(encoding="utf-8"))


class SourcePackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / "dist"
        cls.zips = {z.name: z for z in bx.build(cls.out)}
        cls.version = bx.manifest("firefox")["version"]
        cls.source = cls.zips[f"kb-extension-source-{cls.version}.zip"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_contents(self):
        with zipfile.ZipFile(self.source) as z:
            names = set(z.namelist())
            build_md = z.read("BUILD.md").decode("utf-8")
            self.assertIsNone(z.testzip())
        for must in ("BUILD.md", "extension/lib.js", "extension/sodium.js", "extension/SOURCES.md", "extension/README.md",
                     "extension/manifest.base.json", "extension/manifest.firefox.json", "extension/manifest.chromium.json",
                     "extension/icons/128.png", "scripts/build_extension.py", "scripts/sync_templates.py",
                     "kb/__init__.py", "kb/codeblocks.py", "kb/web/sodium.js", "kb/web/vault.js",
                     "design/tokens.css", "design/ext.css", "design/components.css", "design/web.css"):
            self.assertIn(must, names)
        self.assertEqual([n for n in names if n.startswith("extension/store/") or "__pycache__" in n or n.startswith("tests/")], [])
        for name in (f"kb-extension-firefox-{self.version}.zip", f"kb-extension-chromium-{self.version}.zip"):
            self.assertIn(f"{sha(self.zips[name].read_bytes())}  dist/{name}", build_md)
        for cmd in ("python3 scripts/sync_templates.py", "python3 scripts/build_extension.py --out dist"):
            self.assertIn(cmd, build_md)
        self.assertNotRegex(build_md, r"[\w.+-]+@[\w-]+\.(com|org|net|cn)\b")

    def test_rebuilding_from_the_source_package_gives_the_same_bytes(self):
        """在临时目录里解开源码包，照 BUILD.md 的两条命令打：三个包和原来的逐字节相同。"""
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(self.source) as z:
                z.extractall(tmp)
                cmds = re.findall(r"^(python3 scripts/\S+(?: --out dist)?)$", z.read("BUILD.md").decode("utf-8"), re.M)
            self.assertEqual(len(cmds), 2)
            before = {p.relative_to(tmp).as_posix(): p.read_bytes() for p in (Path(tmp) / "extension").rglob("*") if p.is_file()}
            for cmd in cmds:
                p = subprocess.run([sys.executable] + cmd.split()[1:], cwd=tmp, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            after = {p.relative_to(tmp).as_posix(): p.read_bytes() for p in (Path(tmp) / "extension").rglob("*") if p.is_file()}
            self.assertEqual(before, after)                                    # extension/ 里没有改动
            for name, z in self.zips.items():
                self.assertEqual(sha((Path(tmp) / "dist" / name).read_bytes()), sha(z.read_bytes()), name)

    def test_install_packages_do_not_carry_store_texts(self):
        with zipfile.ZipFile(self.zips[f"kb-extension-firefox-{self.version}.zip"]) as z:
            self.assertEqual([n for n in z.namelist() if n.startswith("store/") or n.endswith(".md")], [])


class StoreTextTest(unittest.TestCase):
    FILES = ("README.md", "listing.zh.md", "listing.en.md", "privacy.zh.md", "privacy.en.md", "reviewer-notes.md")

    def read(self, name: str) -> str:
        return (STORE / name).read_text(encoding="utf-8")

    def test_files_exist_and_carry_no_email_or_secret(self):
        for name in self.FILES:
            with self.subTest(file=name):
                text = self.read(name)
                self.assertGreater(len(text), 200)
                self.assertNotRegex(text, r"[\w.+-]+@[\w-]+\.(com|org|net|cn|io)\b")
                self.assertNotRegex(text, r"\b[A-Za-z0-9_-]{32,}\b")

    def test_summary_fits(self):
        for name in ("listing.zh.md", "listing.en.md"):
            text = self.read(name)
            summary = re.search(r"^## (?:简介|Summary)[^\n]*\n\n(.+?)\n\n", text, re.M | re.S).group(1)
            self.assertLessEqual(len(summary), 250, name)

    def test_privacy_names_the_three_declared_kinds_of_data(self):
        declared = bx.manifest("firefox")["browser_specific_settings"]["gecko"]["data_collection_permissions"]["required"]
        self.assertEqual(declared, ["websiteContent", "browsingActivity", "authenticationInfo"])
        notes = self.read("reviewer-notes.md")
        for kind in declared:
            self.assertIn(f"`{kind}`", notes)
        for name, words in (("privacy.zh.md", ("页面内容", "网址和标题", "保险箱的内容", "只发密文", "不连第三方")),
                            ("privacy.en.md", ("Website content", "Addresses and titles", "Vault contents", "ciphertext only", "no third party"))):
            for w in words:
                self.assertIn(w, self.read(name), (name, w))

    def test_reviewer_steps_use_real_commands_and_labels(self):
        from kb import __main__ as cli
        notes = self.read("reviewer-notes.md")
        block = re.search(r"```\n(python3 -m venv.+?)```", notes, re.S).group(1).splitlines()
        self.assertEqual(block[0:2], ["python3 -m venv kbtest", ". kbtest/bin/activate"])
        self.assertEqual(block[3:], ["kb init kbtest-lib --no-qmd", "cd kbtest-lib", "kb token add reviewer --scope write", "kb serve"])
        self.assertEqual(block[2], 'pip install "pkbs[vault]"')            # T95：包在 PyPI 上了，按包名装
        parser = cli.build_parser() if hasattr(cli, "build_parser") else None
        if parser is not None:                                                # 命令和选项真的有
            parser.parse_args(["init", "kbtest-lib", "--no-qmd"])
            parser.parse_args(["token", "add", "reviewer", "--scope", "write"])
            parser.parse_args(["serve"])
        ui = "".join(f.read_text(encoding="utf-8") for f in EXT.glob("*") if f.suffix in (".js", ".html") and f.name != "sodium.js")
        for label in re.findall(r'"([^"]*[一-鿿][^"]*)" \(', notes):   # 引号里的中文是界面上的字，后面括号里是翻译
            self.assertIn(label.split("，")[0], ui, label)
        self.assertIn("8765", notes)
        for perm in bx.manifest("firefox")["permissions"]:
            self.assertIn(f"`{perm}`", notes)

    def test_extension_id_is_unchanged(self):
        self.assertEqual(bx.manifest("firefox")["browser_specific_settings"]["gecko"]["id"], "pkbs@pkbs.ai")
        self.assertNotIn("gecko_android", bx.manifest("firefox")["browser_specific_settings"])
        self.assertEqual(bx.manifest("firefox")["browser_specific_settings"]["gecko"]["strict_min_version"], "140.0")

    def test_deploy_has_the_firefox_part(self):
        text = (ROOT / "docs" / "DEPLOY.md").read_text(encoding="utf-8")
        part = text[text.index("### 11.2"):]
        for must in ("about:debugging", "addons.mozilla.org", "kb-extension-firefox-", "kb-extension-source-", "extension/store/",
                     "pkbs@pkbs.ai", "版本号"):
            self.assertIn(must, part, must)


if __name__ == "__main__":
    unittest.main()
