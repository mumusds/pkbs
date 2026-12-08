"""文档里不留过期的标记（T28）。

只查能机械判断的几件事：没有“待实现”标记、06 第 2 节点名的函数在代码里找得到、
测试数量只写在 README 一处。任务记录（10）和交接记录（12）是历史，不查。
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
HISTORY = {"10-WORKPACKAGES.md", "12-HANDOFF.md"}
NAME = re.compile(r"`([A-Za-z_$][\w$]*)(?:\([^`]*\))?`")


def docs():
    return [p for p in sorted(DOCS.glob("*.md")) if p.name not in HISTORY]


def section2():
    text = (DOCS / "06-FRONTEND.md").read_text(encoding="utf-8")
    return text[text.index("\n## 2. "):text.index("\n## 3. ")]


def named(section):
    """各表第一栏里反引号括着的名字。"""
    out = []
    for line in section.splitlines():
        if line.startswith("| `"):
            out += NAME.findall(line.split("|")[1])
    return list(dict.fromkeys(out))


def defined(name, source):
    n = re.escape(name)
    return bool(re.search(rf"\bfunction\s+{n}\b", source)
                or re.search(rf"\b(?:const|let|var)\s[^;\n]*?(?<![\w$.]){n}\s*(?:=|,|;)", source)
                or re.search(rf"addEventListener\('{n}'", source))


class StaleMarks(unittest.TestCase):
    def test_no_pending_marks(self):
        for p in docs():
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                with self.subTest(doc=p.name, line=i):
                    self.assertNotRegex(line, r"待实现[】〕]")

    def test_titles_carry_no_old_version(self):
        for p in docs():
            title = p.read_text(encoding="utf-8").splitlines()[0]
            with self.subTest(doc=p.name):
                self.assertNotRegex(title, r"现状|待做|0\.\d 规格")

    def test_test_count_lives_in_readme_only(self):
        """数量和耗时每个任务都会变，只在 README 的“测试”一节写一处。"""
        for p in docs():
            text = p.read_text(encoding="utf-8")
            with self.subTest(doc=p.name):
                self.assertFalse("182 项" in text, "过期的测试数量")
                self.assertFalse("约 1 分钟" in text, "过期的耗时")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        part = readme[readme.index("\n## 测试"):]
        self.assertRegex(part[:part.index("\n## ", 1)], r"\d+ 项")


class FrontendNames(unittest.TestCase):
    def test_section_2_has_no_line_numbers(self):
        for line in section2().splitlines():
            if line.startswith("#"):
                with self.subTest(title=line):
                    self.assertNotRegex(line, r"第\s*\d+.*行")

    def test_named_functions_exist(self):
        web = ROOT / "kb" / "web"
        source = (web / "app.js").read_text(encoding="utf-8") + "\n" + (web / "rules.js").read_text(encoding="utf-8")
        names = named(section2())
        self.assertGreater(len(names), 90)
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(defined(name, source), f"06 第 2 节点名的 {name} 在 app.js、rules.js 里找不到")

    def test_the_check_notices_a_missing_name(self):
        self.assertFalse(defined("loadLaterCount", "function loadLater() {}\nconst x = loadLaterCount2;"))
        self.assertTrue(defined("b", "let a = 1, b = 2;"))
        self.assertTrue(defined("go", "async function go() {}"))


if __name__ == "__main__":
    unittest.main()
