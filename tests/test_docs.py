"""文档里不留过期的标记（T28），文档和代码对得上（T53）。

只查能机械判断的几件事：没有“待实现”标记、06 第 2 节点名的函数在代码里找得到、
测试数量只写在 README 一处；02 第 3 节的模块表、依赖、文件清单和代码一致，
每个接口路径在 05 里、每个子命令在文档里；03 的建表语句、02 的配置表（T54）；
文档里写的命令选项、kb.toml 片段、make 目标、tests/ 下的文件（T57）。任务记录（10）和交接记录（12）是历史，不查。
"""
import argparse
import ast
import re
import tomllib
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
    from kb import server
    for _methods, pattern, _fn in server.ROUTES:          # 路由表（T82）
        r = _drop_optional(pattern.pattern)
        m = re.search(r"\(([a-z]+(?:\|[a-z]+)+)\)", r)     # (repos|links)：每个都算一条
        for one in ([r[:m.start()] + w + r[m.end():] for w in m.group(1).split("|")] if m else [r]):
            out.add(re.sub(r"/?\([^()]*\)|\[[^\]]*\]\{[^}]*\}", "/<x>", one).replace("//", "/"))
    out |= {"/v1/admin/" + p for p in re.findall(r'path == "([a-z/]+)"', adm)}
    out |= {"/v1/admin/" + p for p in re.findall(r'parts\[0\] == "([a-z]+)"', adm)}
    for acts in re.findall(r'parts\[2\] (?:==|in) \(?([^:)]+)', adm):
        out |= {"/v1/admin/items/<x>/" + a for a in re.findall(r'"([a-z]+)"', acts)}
    return out


def config_table():
    """02 第 5.2 节的表：{段: {键: 值或 None}}。段那一栏空着的行接着上一行的段；`[段.子表]` 算段里的一个键。"""
    import tomllib
    text = (DOCS / "02-ARCHITECTURE.md").read_text(encoding="utf-8")
    start = text.index("\n### 5.2 ")
    out, secs = {}, []
    for line in text[start:text.index("\n---", start)].splitlines():
        if not line.startswith("| ") or line.startswith("| 段"):
            continue
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if cells[0]:
            secs = []
            for sec, sub in re.findall(r"`\[(\w+)(?:\.([^\]`]+))?\]`", cells[0]):
                out.setdefault(sec, {})
                if sub:
                    out[sec][sub] = None
                else:
                    secs.append(sec)
        for span in re.findall(r"`([^`]+)`", cells[1]):
            m = re.fullmatch(r"\[\[?(\w+)\.(\w+)\]\]?", span)
            if m:
                out.setdefault(m.group(1), {})[m.group(2)] = None
                continue
            left, eq, right = span.partition("=")
            keys = left.split()
            if not keys or not all(re.fullmatch(r"\w+", k) for k in keys):
                continue
            value = tomllib.loads("v = " + right.strip())["v"] if eq else None
            for sec in secs:
                for k in keys:
                    out[sec][k] = value if eq else out[sec].get(k)
    return out


class Schema(unittest.TestCase):
    """03 第 5.1 节的建表语句和 store.py 建出来的库一样（T54）。"""

    @staticmethod
    def shape(db):
        out = {}
        for typ, name, tbl in db.execute("SELECT type, name, tbl_name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"):
            if typ == "table":
                out[name] = [tuple(r)[1:] for r in db.execute(f"PRAGMA table_info({name})")]
            elif typ == "index":
                unique = db.execute("SELECT \"unique\" FROM pragma_index_list(?) WHERE name = ?", (tbl, name)).fetchone()[0]
                out[name] = (tbl, [r[2] for r in db.execute(f"PRAGMA index_info({name})")], unique)
        return out

    def test_schema_in_03_matches_store(self):
        import sqlite3
        import tempfile
        from kb import store
        text = (DOCS / "03-DATA-MODEL.md").read_text(encoding="utf-8")
        sec = text[text.index("\n### 5.1 "):text.index("\n### 5.2 ")]
        doc = sqlite3.connect(":memory:")
        doc.executescript(re.search(r"```sql\n(.*?)```", sec, re.S).group(1))
        with tempfile.TemporaryDirectory() as d:
            s = store.Store(Path(d) / "state.db")
            try:
                code = self.shape(s._db)
            finally:
                s._db.close()
        want = self.shape(doc)
        self.assertGreater(len(code), 5)
        for name in sorted(set(code) | set(want)):
            with self.subTest(name=name):
                self.assertEqual(want.get(name), code.get(name), f"03 第 5.1 节的 {name} 和代码建出来的不一样")


class ConfigTable(unittest.TestCase):
    """02 第 5.2 节列出 DEFAULTS 的每个键，写了的默认值和代码一样（T54）。"""

    def test_every_key_is_listed_with_its_default(self):
        from kb import config
        table = config_table()
        self.assertIn("categories", table)
        for sec, keys in config.DEFAULTS.items():
            if sec == "categories":
                continue
            for k, v in keys.items():
                with self.subTest(key=f"{sec}.{k}"):
                    self.assertTrue(k in table.get(sec, {}), f"02 第 5.2 节没有 [{sec}] {k}")
                    if table.get(sec, {}).get(k) is not None:
                        self.assertEqual(table[sec][k], v, f"02 第 5.2 节 [{sec}] {k} 的默认值和代码不一样")
        for sec, keys in table.items():
            for k, v in keys.items():
                if v is not None:
                    with self.subTest(key=f"{sec}.{k}"):
                        self.assertIn(k, config.DEFAULTS.get(sec, {}), f"02 第 5.2 节写了 [{sec}] {k}，代码里没有")

    def test_the_table_parser(self):
        self.assertTrue(config_table()["fetch"]["per_host"] is None)
        self.assertEqual(config_table()["trust"].get("pdf"), "external")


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


# ---- T57：文档里用户照着敲的东西 ----

USER_SKIP = {"00-PLAN.md", "DESIGN-0.3.md", "10-WORKPACKAGES.md", "12-HANDOFF.md", "13-TRIAL.md"}   # 当时的计划、任务和试用记录


def user_docs():
    files = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "extension" / "README.md"]
    files += [p for p in sorted(DOCS.glob("*.md")) if p.name not in USER_SKIP]
    return files + sorted((ROOT / "kb" / "templates").rglob("*.md"))


def _subparsers(ap):
    return next((a for a in ap._actions if isinstance(a, argparse._SubParsersAction)), None)


GLOBAL_OPTS = {"--config", "--help", "--version", "-h"}
KB_CMD = re.compile(r"(?<![\w./-])kb ([a-z]+)(?: ([a-z]+))?")
CMD_END = re.compile(r"[`|;）)，。、\n]|&&| #")
LONG_OPT = re.compile(r"(?<![\w-])(--[a-z][a-z0-9-]*)")


def option_uses(text):
    """文档里每一处“kb 子命令 … --选项”：(子命令, 二级子命令或 None, 选项, 允许的选项, 那一段原文)。
    一段从 kb 开始，到反引号、管道、分号、句读或行尾为止；不是子命令的“kb 某某”跳过。"""
    from kb import __main__ as cli
    top = _subparsers(cli.build_parser())
    for m in KB_CMD.finditer(text):
        cmd, second = m.group(1), m.group(2)
        if cmd not in top.choices:
            continue
        rest = text[m.end():]
        end = CMD_END.search(rest)
        seg = rest[:end.start()] if end else rest
        p = top.choices[cmd]
        nested = _subparsers(p)
        if nested and second in nested.choices:
            p = nested.choices[second]
        else:
            second = None
        allowed = {s for a in p._actions for s in a.option_strings} | GLOBAL_OPTS
        for o in LONG_OPT.findall(seg):
            yield cmd, second, o, allowed, m.group(0) + seg


LLM_KEYS = {"base_url", "api_key_env", "api_key", "model", "vision_model", "api", "allow_public", "keep_alive",
            "max_input_chars", "num_ctx", "reasoning_effort", "think", "timeout"}       # [llm.external]、[llm.local] 里能写的
FREE_TABLES = {("tags", "aliases"), ("fetch", "per_host")}                            # 键由用户起名
SECTION_HINT = re.compile(r"`\[([a-z_.]+)\]`")


def toml_blocks(text):
    """文档里的 toml 代码块：(段名提示, 内容)。块里没写段名时，用它前面最近一处写在反引号里的 [段名]。"""
    for m in re.finditer(r"```toml\n(.*?)```", text, re.S):
        hints = SECTION_HINT.findall(text[max(0, m.start() - 300):m.start()])
        yield (hints[-1] if hints else ""), m.group(1)


def unknown_toml_keys(block, hint=""):
    """一个 toml 代码块里 config.DEFAULTS 不认识的段和键。注释掉的不算；分类表和由用户起名的表不查。"""
    from kb import config
    try:
        data = tomllib.loads(block)
    except tomllib.TOMLDecodeError as e:
        return [f"不是合法的 TOML：{e}"]
    if hint and not re.search(r"^\s*\[", block, re.M):
        for part in reversed(hint.split(".")):
            data = {part: data}
    bad = []

    def walk(node, path, default):
        for k, v in node.items():
            here = path + (k,)
            if not path and k == "categories":
                continue
            if path == ("llm",) and k in ("external", "local"):
                bad.extend(f"llm.{k}.{x}" for x in v if x not in LLM_KEYS)
                continue
            if path in FREE_TABLES:
                continue
            if not isinstance(default, dict) or k not in default:
                bad.append(".".join(here))
            elif isinstance(v, dict) and isinstance(default[k], dict):
                walk(v, here, default[k])
    walk(data, (), config.DEFAULTS)
    return bad


class UserFacing(unittest.TestCase):
    """T57：README、DEPLOY 和各篇文档里用户照着敲的命令选项、kb.toml 片段、make 目标、提到的测试文件都真的有。"""

    def test_every_option_exists(self):
        bad, seen = [], 0
        for f in user_docs():
            for cmd, second, opt, allowed, seg in option_uses(f.read_text(encoding="utf-8")):
                seen += 1
                if opt not in allowed:
                    bad.append(f"{f.relative_to(ROOT)}：kb {cmd}{' ' + second if second else ''} 没有 {opt}（{seg.strip()[:80]}）")
        self.assertGreater(seen, 200)
        self.assertEqual(bad, [])

    def test_option_check_notices_mistakes(self):
        text = "用 `kb add a.md --dryrun` 试；`kb tags merge a --to b --no-alias` 可以；kb tags merge a --into b；`kb 命令 --x`"
        self.assertEqual([(c, s, o) for c, s, o, allowed, _ in option_uses(text) if o not in allowed],
                         [("add", None, "--dryrun"), ("tags", "merge", "--into")])

    def test_toml_snippets(self):
        bad, seen = [], 0
        for f in user_docs():
            for hint, block in toml_blocks(f.read_text(encoding="utf-8")):
                seen += 1
                bad += [f"{f.relative_to(ROOT)}：{k}" for k in unknown_toml_keys(block, hint)]
        self.assertGreater(seen, 10)
        self.assertEqual(bad, [])

    def test_toml_check_notices_mistakes(self):
        block = ('[serve]\nprot = 1\n[llm.local]\nmodle = "x"\n[categories.foo]\ndescription = "x"\n'
                 '[tags.aliases]\nk8s = "Kubernetes"\n[[privacy.rules]]\ndomain = "a.com"\n')
        self.assertEqual(unknown_toml_keys(block), ["serve.prot", "llm.local.modle"])
        self.assertEqual(unknown_toml_keys('api = "ollama"\nmodle = "x"\n', "llm.local"), ["llm.local.modle"])
        self.assertEqual(unknown_toml_keys("port = 1\n", "serve"), [])
        self.assertEqual(unknown_toml_keys("[serve\n")[0][:8], "不是合法的 TOML"[:8])

    def test_make_targets_and_test_files(self):
        targets = set(re.findall(r"^([a-z0-9-]+):", (ROOT / "Makefile").read_text(encoding="utf-8"), re.M))
        bad = []
        for f in user_docs():
            text = f.read_text(encoding="utf-8")
            bad += [f"{f.relative_to(ROOT)}：make {t}" for t in re.findall(r"(?:^|`)\s*make ([a-z][a-z0-9-]*)", text, re.M)
                    if t not in targets]
            bad += [f"{f.relative_to(ROOT)}：{t}" for t in re.findall(r"(?<![\w/])(tests/[\w./-]+\.(?:json|py|js)\b)", text)
                    if not (ROOT / t).exists()]
        self.assertIn("e2e", targets)
        self.assertEqual(sorted(set(bad)), [])


if __name__ == "__main__":
    unittest.main()
