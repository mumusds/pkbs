"""网页前端的静态检查（09 的 3.6）：不需要浏览器。"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "kb" / "web"
DESIGN = ROOT / "design"

# 网页目录里允许有的文件：自己写的四个脚本、加密库、样式、图标、清单
ALLOWED = {"app.css", "app.js", "apple-touch-icon.png", "favicon.svg", "icon-192.png", "icon-512.png", "icon-maskable-512.png",
           "index.html", "manifest.webmanifest", "rules.js", "sodium.js", "sw.js", "vault.js"}
# 变量定义之外允许写死的颜色：样稿里模仿浏览器工具栏角标的四个底色和白字（角标的颜色由浏览器接口设置，不跟主题走）
HEX_EXEMPT = {"#18794e", "#c22f2f", "#6b6a65", "#9a6100", "#fff"}


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


class FrontendStaticTest(unittest.TestCase):
    def test_no_framework(self):
        self.assertEqual({p.name for p in WEB.iterdir()}, ALLOWED)                 # 没有新增的第三方脚本
        js = read(WEB / "app.js")
        self.assertIsNone(re.search(r"""import\s[^;]*from\s*["']https?:""", js))
        self.assertIsNone(re.search(r"""\bimport\s*\(\s*["']https?:""", js))
        html = read(WEB / "index.html")
        srcs = re.findall(r"""<script[^>]*\bsrc=["']([^"']+)""", html) + re.findall(r"""<link[^>]*\bhref=["']([^"']+)""", html)
        self.assertTrue(srcs)
        for s in srcs:                                                           # 引用的脚本、样式、图标都在本目录
            self.assertTrue(s.startswith("/") and not s.startswith("//"), s)
            self.assertIn(s.lstrip("/"), ALLOWED, s)
        self.assertNotIn("<script>", html)                                       # 没有内联脚本
        for lib in ("react", "vue", "jquery", "angular", "svelte", "tailwind"):
            self.assertIsNone(re.search(rf"\b{lib}\b", js, re.I), lib)

    def test_csp_still_strict(self):
        for name in ("index.html", "app.js", "rules.js", "vault.js"):
            text = read(WEB / name)
            self.assertIsNone(re.search(r"""\bon[a-z]+\s*=\s*["']""", text), name)   # 内联事件属性会被内容安全策略拦下
            self.assertNotIn('style="', text, name)                              # 样式通过 CSSOM 设置，不拼进 HTML 字符串
            self.assertNotIn("<style", text, name)
        js = read(WEB / "app.js")
        self.assertIn("el.style.cssText = v", js)
        self.assertIsNone(re.search(r"\beval\s*\(|new Function\s*\(", js))

    def test_tokens_used(self):
        tokens = read(DESIGN / "tokens.css")
        css = read(WEB / "app.css")
        self.assertIn("--accent:", tokens)
        self.assertIn(tokens.strip()[:300], css)                                 # app.css 是从 design/ 生成的，变量就是那一份
        for name in ("components.css", "web.css"):
            body = strip_comments(read(DESIGN / name))
            body = re.sub(r"--[\w-]+\s*:[^;]*;", "", body)                       # 变量定义本身可以写颜色
            found = {m.lower() for m in re.findall(r"#[0-9a-fA-F]{3,8}\b", body)}
            self.assertEqual(found - HEX_EXEMPT, set(), name)
            self.assertIsNone(re.search(r"\brgba?\(\s*\d", body), name)
        self.assertEqual({m.lower() for m in re.findall(r"#[0-9a-fA-F]{3,8}\b", strip_comments(read(DESIGN / "web.css")))}, set())

    def test_tabs_include_tags(self):
        js = read(WEB / "app.js")
        tabs = re.search(r"const TABS = \[(.*?)\];", js, re.S).group(1)
        keys = re.findall(r"\['([a-z]*)',", tabs)
        self.assertEqual(keys, ["", "pending", "items", "tags", "cats", "tasks", "stats", "tokens", "system", "trash"])     # 回收站是 T20 加的，排在最后
        self.assertIn("tags: () => Tags(page, param)", js)                     # 标签页在地址第三段（T50）
        self.assertIn("trash: Trash", js)

    def test_every_tags_field_has_suggestions(self):
        """06 M4：添加面板、编辑抽屉、后台“已入库”三处的标签框都套了 tagInput（T56 补了后台那一处）。"""
        js = read(WEB / "app.js")
        body = re.search(r"function archivedActions\(d\) \{(.*?)\n  \}\n", js, re.S).group(1)
        self.assertIn("tagInput(tags)", body)
        self.assertGreaterEqual(js.count("tagInput("), 4)                     # 定义一处，用三处

    def test_rules_file(self):
        """rules.js：命令表和用例文件是同一张；只有纯函数；先于 app.js 加载；app.js 里不再有第二份。"""
        import json
        from tests.test_vectors import active_commands
        rules = read(WEB / "rules.js")
        body = re.search(r"const CMDS = \[(.*?)\n\];", rules, re.S).group(1)
        rows = re.findall(r"\['([^']+)', '([^']+)', '[^']*', '[^']*', '[^']*', (?:true|false), (true|false)\]", body)
        self.assertEqual(len(rows), body.count("["))                               # 每一行都是七项
        want = [(r["name"], " ".join(r["aliases"]), "true" if r.get("find_only") else "false") for r in active_commands()]
        self.assertEqual(rows, want)
        code = strip_comments(rules)
        for word in ("document", "window.", "fetch(", "localStorage", "navigator"):
            self.assertNotIn(word, code, word)
        html = read(WEB / "index.html")
        self.assertLess(html.index('src="/rules.js"'), html.index('src="/app.js"'))
        js = read(WEB / "app.js")
        for word in ("const CMDS", "function splitTags", "function findCmd", "function matchCommands"):
            self.assertNotIn(word, js, word)
        self.assertIn("matchCommands(k, add)", js)
        json.loads((ROOT / "tests" / "vectors" / "commands.json").read_text(encoding="utf-8"))

    def test_one_icon_set(self):
        """网页里的图标和样稿是同一份路径。"""
        js = read(WEB / "app.js")
        lib = re.sub(r"(\.\d)00\b", r"\1", read(DESIGN / "build" / "lib.mjs"))    # 样稿生成时也是这样去掉补位的零
        icons = dict(re.findall(r"^\s+(\w+): '([^']+)',?$", re.search(r"const ICON = \{(.*?)\n\};", js, re.S).group(1), re.M))
        self.assertGreater(len(icons), 30)
        for name, path in icons.items():
            self.assertTrue(path in lib, name)


if __name__ == "__main__":
    unittest.main()
