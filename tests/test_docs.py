"""文档里不留过期的标记（T28），文档和代码对得上（T53）。

只查能机械判断的几件事：没有“待实现”标记、06 第 2 节点名的函数在代码里找得到、
测试数量只写在 README 一处；02 第 3 节的模块表、依赖、文件清单和代码一致，
每个接口路径在 05 里、每个子命令在文档里。任务记录（10）和交接记录（12）是历史，不查。
"""
import ast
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



def arch_section(num):
    text = (DOCS / "02-ARCHITECTURE.md").read_text(encoding="utf-8")
    start = text.index(f"\n### {num} ")
    return text[start:text.index("\n### ", start + 1)]


def table_rows(section):
    """以反引号开头的表格行，按 | 切开。"""
    return [[c.strip() for c in line.split("|")[1:-1]] for line in section.splitlines() if line.startswith("| `")]


def names_in(cell):
    """一栏里反引号括着的名字。`meta_get/set` 是 meta_get 和 meta_set；`token_*` 是前缀；一对反引号里可以有几个，用空格隔开。"""
    out = []
    for span in re.findall(r"`([^`]+)`", cell):
        for tok in re.split(r"[\s、,]+", span):
            if "/" in tok:
                head, *tails = tok.split("/")
                stem = head.rsplit("_", 1)[0] + "_" if "_" in head else ""
                out += [head, *(stem + t for t in tails)]
            elif tok:
                out.append(tok)
    return out


def defined_py(name, src):
    if name.endswith("*"):
        return bool(re.search(rf"\bdef {re.escape(name[:-1])}\w*", src))
    n = re.escape(name)
    return bool(re.search(rf"^\s*(?:async\s+)?def {n}\b|^\s*class {n}\b|^\s*(?:\w+\s*,\s*)*{n}\s*(?:,\s*\w+\s*)*[:=]|\bself\.{n}\s*[:=]", src, re.M))


def kb_imports(path):
    """模块里 from . import 的 kb 模块：(顶上的, 函数里才导入的)。"""
    top, lazy = set(), set()
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.ImportFrom) and n.level == 1:
            mods = [n.module] if n.module else [a.name for a in n.names]
            (lazy if n.col_offset > 0 else top).update(m.split(".")[0] for m in mods if m != "__version__")
    return top, lazy - top


class ArchModules(unittest.TestCase):
    """02 第 3 节：每个模块一行、名字找得到、依赖和 import 一致（T53）。"""
    KB = ROOT / "kb"

    def rows(self):
        out = {}
        for cells in table_rows(arch_section("3.1")):
            m = re.match(r"`(\w+\.py)`", cells[0])
            if m:
                out[m.group(1)] = cells
        return out

    def test_every_module_has_a_row(self):
        self.assertEqual(sorted(self.rows()), sorted(p.name for p in self.KB.glob("*.py")))

    def test_no_line_counts(self):
        for num in ("3.1", "3.2", "3.3", "3.4"):
            sec = arch_section(num)
            with self.subTest(section=num):
                self.assertFalse("| 行数 |" in sec, f"02 第 {num} 节还有“行数”一栏")
                self.assertFalse(re.search(r"（\d+ 行", sec), f"02 第 {num} 节还写着行数")

    def test_named_functions_exist(self):
        for name, cells in self.rows().items():
            src = (self.KB / name).read_text(encoding="utf-8")
            found = names_in(cells[2])
            with self.subTest(module=name):
                self.assertTrue(found, "“对外的主要函数”一栏是空的")
            for fn in found:
                with self.subTest(module=name, name=fn):
                    self.assertTrue(defined_py(fn, src), f"02 写的 {name}: {fn} 在代码里找不到")

    def test_dependencies_match_imports(self):
        mods = {p.stem for p in self.KB.glob("*.py")}
        for name, cells in self.rows().items():
            top_txt, _, lazy_txt = cells[3].partition("延迟")
            listed_top = {w for w in names_in(top_txt) if w in mods}
            listed_lazy = {w for w in names_in(lazy_txt) if w in mods}
            top, lazy = kb_imports(self.KB / name)
            with self.subTest(module=name):
                self.assertEqual((sorted(listed_top), sorted(listed_lazy)), (sorted(top), sorted(lazy)))

    def test_file_lists_cover_the_folders(self):
        for num, folder in (("3.2", ROOT / "kb" / "web"), ("3.3", ROOT / "extension"), ("3.4", ROOT / "scripts")):
            sec = arch_section(num)
            for p in sorted(folder.iterdir()):
                if p.name.startswith((".", "__")) or (num == "3.4" and p.suffix not in (".py", ".sh")):
                    continue
                want = p.name + ("/" if p.is_dir() else "")
                name = f"`{('scripts/' if num == '3.4' else '') + want}`"
                with self.subTest(section=num, file=want):
                    self.assertTrue(name in sec, f"02 第 {num} 节没有列出 {name}")

    def test_the_checks_notice_mistakes(self):
        self.assertEqual(names_in("`Store`（`meta_get/set`、`token_*`）、`A B`"), ["Store", "meta_get", "meta_set", "token_*", "A", "B"])
        self.assertTrue(defined_py("token_*", "    def token_add(self): pass"))
        self.assertFalse(defined_py("load", "def load_index(): pass"))
        self.assertTrue(defined_py("X", "X: int = 3"))
        self.assertTrue(defined_py("B", "A, B = 1, 2"))
        self.assertEqual(_drop_optional(r"/v1/x(?:/([0-9]{8}(?:-[0-9]+)?))?"), "/v1/x")
        self.assertEqual(_drop_optional(r"/v1/r(/[a-z]{0,10})?"), "/v1/r")


def _drop_optional(r):
    """去掉末尾可有可无的一段：`(/…)?`、`(?:/(…))?`。"""
    if r.endswith(")?"):
        depth = 0
        for i in range(len(r) - 3, -1, -1):
            depth += r[i] == ")"
            if r[i] == "(":
                if depth == 0:
                    return r[:i]
                depth -= 1
    return r


def code_routes():
    """kb/server.py 和 kb/webadmin.py 认的接口路径（尖括号里的部分在文档里可以是任何写法）。"""
    srv = (ROOT / "kb" / "server.py").read_text(encoding="utf-8")
    adm = (ROOT / "kb" / "webadmin.py").read_text(encoding="utf-8")
    out = set(re.findall(r'path == "(/[^"]+)"', srv))
    out |= {p.rstrip("/") for p in re.findall(r'path\.startswith\("(/v1/[^"]+)"\)', srv)}
    for r in re.findall(r're\.fullmatch\(r"(/v1/[^"]+)", path\)', srv):
        out.add(re.sub(r"/?\([^()]*\)|\[[^\]]*\]\{[^}]*\}", "/<x>", _drop_optional(r)).replace("//", "/"))
    out |= {"/v1/admin/" + p for p in re.findall(r'path == "([a-z/]+)"', adm)}
    out |= {"/v1/admin/" + p for p in re.findall(r'parts\[0\] == "([a-z]+)"', adm)}
    for acts in re.findall(r'parts\[2\] (?:==|in) \(?([^:)]+)', adm):
        out |= {"/v1/admin/items/<x>/" + a for a in re.findall(r'"([a-z]+)"', acts)}
    return out


class ApiRoutes(unittest.TestCase):
    def test_every_route_is_in_05(self):
        api = (DOCS / "05-API.md").read_text(encoding="utf-8")
        routes = code_routes()
        self.assertGreater(len(routes), 40)
        for r in sorted(routes):
            pat = re.escape(r).replace(re.escape("<x>"), r"[^\s`|/]+")
            with self.subTest(route=r):
                self.assertTrue(re.search(pat, api), f"{r} 在 05 里没写")


class CliCommands(unittest.TestCase):
    def test_every_subcommand_is_documented(self):
        src = (ROOT / "kb" / "__main__.py").read_text(encoding="utf-8")
        text = (ROOT / "README.md").read_text(encoding="utf-8") + "".join(p.read_text(encoding="utf-8") for p in docs())
        top = re.findall(r'\bsub\.add_parser\("([a-z]+)"', src)
        nested = [("tags", c) for c in re.findall(r'\btsub\.add_parser\("([a-z]+)"', src)] + \
                 [("token", c) for c in re.findall(r'\btks\.add_parser\("([a-z]+)"', src)]
        self.assertGreater(len(top), 30)
        self.assertTrue(nested)
        for cmd in top:
            with self.subTest(cmd=cmd):
                self.assertTrue(re.search(rf"kb {cmd}\b", text), f"kb {cmd} 在 README 和 docs 里都没写")
        for group, cmd in nested:
            with self.subTest(cmd=f"{group} {cmd}"):
                self.assertTrue(re.search(rf"kb {group} {cmd}\b", text), f"kb {group} {cmd} 在 README 和 docs 里都没写")


if __name__ == "__main__":
    unittest.main()
