"""T37：常变的头部字段（标签、备注、星标数……）不写进检索文件，改了它们不用整篇重算向量；
查找、阅读时从库里的头部现取，镜像客户端从 mirror.json 的 heads 取。"""
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import kb
from kb import browse, mirror, pipeline, search, tags
from kb.config import Config
from tests.support import KBCase

spec = importlib.util.spec_from_file_location("enrich_t37", Path(kb.__file__).parent / "templates" / "tools" / "enrich_md_for_rag.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)

HEAD = {"id": "abc1234567", "title": "ripgrep 项目", "status": "active", "category": "dev",
        "tags": ["标签甲", "标签乙"], "trust": "external", "privacy": "external", "source_type": "repo",
        "source_url": "https://github.com/o/ripgrep", "captured_at": "2026-12-01", "repo": "o/ripgrep",
        "stars": 4321, "language": "Rust", "license": "MIT", "pushed_at": "2026-11-30", "archived": True,
        "refreshed_at": "2026-12-02", "note": "备注丙", "collections": ["清单丁"], "user_tags": ["标签甲"],
        "tags_by": "user", "tags_at": "2026-12-03", "link_dead": True, "link_checked": "2026-12-04",
        "updated_at": "2026-12-05"}
BODY = "# ripgrep\n\n正文：`rg` 比 grep 快，默认跳过 .gitignore 里的文件。\n"
GONE = ("标签甲", "标签乙", "4321", "2026-11-30", "备注丙", "清单丁", "2026-12-02", "2026-12-03", "2026-12-04",
        "2026-12-05", "★", "维护状态", "收藏时的备注", "原链接", "link_dead", "archived", "stars", "tags")


class Card:
    max_input_chars = 0

    def __init__(self):
        self.calls = 0

    def chat_json(self, *a, **kw):
        self.calls += 1
        return {"topic": "ripgrep 用法", "doc_type": "guide", "keywords": ["rg"], "standard_workflow": ["运行 `rg`"]}


class EnrichTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.src, self.out = root / "raw", root / "ready"
        (self.src / "dev").mkdir(parents=True)
        self.doc = self.src / "dev" / "rg-abc123.md"
        self.args = enrich.build_arg_parser().parse_args(["--input-dir", str(self.src), "--output-dir", str(self.out)])
        self.ver = enrich.config_fingerprint(self.args.model)
        self.llm = Card()

    def run_with(self, head, body=BODY, text=None):
        self.doc.write_text(text or pipeline.render_doc(head, body), encoding="utf-8")
        st = enrich.process_one_file(self.doc, self.src, self.out, self.llm, None, self.args, self.ver)["status"]
        return st, (self.out / "dev" / "rg-abc123.md").read_bytes()

    def test_volatile_fields_stay_out(self):
        st, out = self.run_with(HEAD)
        self.assertEqual((st, self.llm.calls), ("ok", 1))
        text = out.decode("utf-8")
        for word in GONE:
            self.assertNotIn(word, text)
        self.assertIn("- **GitHub 项目**：o/ripgrep（Rust · MIT）", text)
        self.assertIn('    language: "Rust"', text)                       # 几乎不变的照旧透传
        self.assertIn('title: "ripgrep 项目"', text)                        # 原来的头部照旧放在原文前面，只是少了那几行
        self.assertIn('    category: "dev"', text)
        self.assertTrue(text.endswith(BODY))

    def test_only_volatile_changes_leave_the_file_alone(self):
        _, first = self.run_with(HEAD)
        changed = {**HEAD, "tags": ["换了的标签"], "stars": 5000, "note": "新备注", "pushed_at": "2026-12-08",
                   "archived": False, "stale": True, "link_dead": False, "refreshed_at": "2026-12-09"}
        st, again = self.run_with(changed)
        self.assertEqual((st, again, self.llm.calls), ("skipped_unchanged", first, 1))   # 一个字节都不变：QMD 不重算
        lines = pipeline.render_doc({k: v for k, v in HEAD.items() if k != "collections"}, BODY).split("\n")
        at = lines.index('privacy: "external"') + 1                         # 别的写法：多行列表、缩进的续行
        st, again = self.run_with(None, text="\n".join(lines[:at] + ["collections:", "  - 清单丁", "- 清单戊", "tags:", '  - "标签己"'] + lines[at:]))
        self.assertEqual((st, again), ("skipped_unchanged", first))

    def test_other_changes_still_rewrite(self):
        _, first = self.run_with(HEAD)
        st, out = self.run_with({**HEAD, "title": "ripgrep 搜索工具"})       # 标题留在检索文件里：照旧重写，流程卡沿用
        self.assertEqual((st, self.llm.calls), ("reused", 1))
        self.assertNotEqual(out, first)
        st, out2 = self.run_with({**HEAD, "title": "ripgrep 搜索工具", "language": "C"})
        self.assertEqual(st, "reused")
        self.assertIn("o/ripgrep（C · MIT）", out2.decode("utf-8"))
        st, _ = self.run_with(HEAD, BODY + "\n还能用 `rg -l` 只列文件名。\n")   # 正文变了：重新生成流程卡
        self.assertEqual((st, self.llm.calls), ("ok", 2))

    def test_key_lists(self):
        self.assertLessEqual(set(search.FRESH_KEYS), set(enrich.VOLATILE_KEYS))
        self.assertFalse(set(enrich.VOLATILE_KEYS) & set(enrich.PASSTHROUGH_KEYS))
        for key in ("id", "category", "source_type", "trust", "status", "privacy", "source_url", "captured_at"):
            self.assertIn(key, enrich.PASSTHROUGH_KEYS)                    # 过滤和结果要用的留着
        self.assertEqual(enrich.drop_volatile('notebook: 1\nnote: "x"\nstars_hint: 2\nstars: 3'), "notebook: 1\nstars_hint: 2")


READY = """---
qmd:
  metadata:
    id: "{id}"
    category: "dev"
    source_type: "repo"
    trust: "external"
    privacy: "external"
    raw_start_line: 12
{extra}---

# {title}

## 速查流程卡
- 第一条
- 第二条

<!-- RAW_DOCUMENT_START -->
## 原始文档（完整保留）
原文第一行
"""


def ready(cfg, rel, id, title, extra=""):
    p = cfg.path("ready") / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(READY.format(id=id, title=title, extra=extra), encoding="utf-8")


def library(cfg, rel, **head):
    p = cfg.path("library") / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(pipeline.render_doc({"category": "dev", **head}, "# 正文\n\n正文。\n"), encoding="utf-8")
    return p


class FindReadTest(KBCase):
    ROWS = [{"file": "qmd://tech-kb/dev/a-aaaaaa.md", "title": "甲", "score": 0.9,
             "metadata": {"id": "aaaaaa1111", "category": "dev", "source_type": "repo", "repo": "o/a", "note": "甲的旧备注", "stars": 10}},
            {"file": "qmd://tech-kb/dev/b-bbbbbb.md", "title": "乙", "score": 0.8,
             "metadata": {"id": "bbbbbb1111", "category": "dev", "note": "乙的旧备注", "archived": True}},
            {"file": "qmd://tech-kb/dev/c-cccccc.md", "title": "丙", "score": 0.5,
             "metadata": {"id": "cccccc1111", "category": "dev", "note": "丙的备注", "link_dead": True}}]

    def find(self, q="rg", **kw):
        rows = json.loads(json.dumps(self.ROWS))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("kb.search._qmd", lambda *a, **k: rows):
            return search.find(self.cfg, q, log=False, **kw)["results"]

    def test_find_uses_the_library_head(self):
        library(self.cfg, "dev/a-aaaaaa.md", id="aaaaaa1111", note="甲的新备注", stars=20, archived=True, pushed_at="2026-12-01")
        library(self.cfg, "dev/b-bbbbbb.md", id="bbbbbb1111", updated_at="2026-12-08")     # 备注删了、归档标记没了
        res = self.find()                                                   # 丙不在库里（读不到）：用检索文件里的
        self.assertEqual([r["title"] for r in res], ["乙", "甲", "丙"])     # 甲 0.9 × 0.7（已归档）排到乙后面
        a, b, c = res[1], res[0], res[2]
        self.assertEqual((a["note"], a["stars"], a["archived"], a["pushed_at"]), ("甲的新备注", 20, True, "2026-12-01"))
        self.assertNotIn("note", b)
        self.assertNotIn("archived", b)
        self.assertEqual((c["note"], c["link_dead"]), ("丙的备注", True))
        self.assertIn("已归档", search.format_results({"results": res}))
        self.assertEqual([r["title"] for r in self.find(newest=True)][0], "乙")   # 按头部里的更新日期排

    def test_without_rescore_order_is_kept(self):
        library(self.cfg, "dev/a-aaaaaa.md", id="aaaaaa1111", archived=True)
        self.cfg["search"]["rescore"] = False
        self.assertEqual([r["title"] for r in self.find()], ["甲", "乙", "丙"])

    def test_read_adds_facts_to_the_card_only(self):
        ready(self.cfg, "dev/a-aaaaaa.md", "aaaaaa1111", "甲")
        plain = search.read(self.cfg, self.store, "dev/a-aaaaaa.md")
        library(self.cfg, "dev/a-aaaaaa.md", id="aaaaaa1111", note="部署时参考过", stars=20, archived=True,
                pushed_at="2026-12-01", link_dead=True)
        card = search.read(self.cfg, self.store, "dev/a-aaaaaa.md")
        self.assertEqual((card["start"], card["end"], card["text"]), (plain["start"], plain["end"], plain["text"]))   # 行号不变
        head = search.format_read(card).split("\n")[0]
        for part in ("用户备注：部署时参考过", "项目：★20 · 最近提交 2026-12-01 · 作者已归档", "原链接已失效"):
            self.assertIn(part, head)
        self.assertNotIn("用户备注", search.format_read(plain))
        raw = search.format_read(search.read(self.cfg, self.store, "dev/a-aaaaaa.md", raw=True))
        self.assertNotIn("用户备注", raw)                                    # 读原文片段时不附
        self.assertIn("原链接已失效", raw)                                   # 这条照旧每次都提示

    def test_old_ready_file_still_marks_dead_link(self):
        ready(self.cfg, "dev/a-aaaaaa.md", "aaaaaa1111", "甲", extra="    link_dead: true\n")   # 旧版本生成的，库里没有这篇
        self.assertTrue(search.read(self.cfg, self.store, "dev/a-aaaaaa.md")["link_dead"])


@unittest.skipUnless(shutil.which("git"), "没有安装 git")
class MirrorHeadsTest(KBCase):
    def setUp(self):
        super().setUp()
        self.cfg["git"]["remote"] = str(self.root.parent / "mirror.git")
        ready(self.cfg, "dev/a-aaaaaa.md", "aaaaaa1111", "甲", extra='    tags: ["旧标签"]\n    stars: 1\n')
        library(self.cfg, "dev/a-aaaaaa.md", id="aaaaaa1111", title="甲", source_type="repo", privacy="external",
                tags=["新标签"], stars=20, note="镜像里也看得到", tags_by="user")
        ready(self.cfg, "dev/b-bbbbbb.md", "bbbbbb1111", "乙")
        library(self.cfg, "dev/b-bbbbbb.md", id="bbbbbb1111", title="乙")

    def client(self):
        croot = self.root.parent / "client"
        croot.mkdir(exist_ok=True)
        (croot / "kb.toml").write_text(f'[mirror]\nurl = "{self.cfg["git"]["remote"]}"\nembed = false\n', encoding="utf-8")
        mirror.pull(Config(croot / "kb.toml"), embed=False)
        return croot, Config(croot / "kb.toml")

    def test_heads_travel_with_the_mirror(self):
        mirror.publish(self.cfg, self.store)
        croot, ccfg = self.client()
        self.assertEqual(ccfg.mirror_heads, {"dev/a-aaaaaa.md": {"tags": ["新标签"], "note": "镜像里也看得到", "stars": 20}})
        h = tags.head_index(ccfg)["aaaaaa1111"]
        self.assertEqual((h["tags"], h["stars"], h["note"]), (["新标签"], 20, "镜像里也看得到"))   # 文档里旧的不算
        self.assertEqual(browse.repos(ccfg)["items"][0]["stars"], 20)
        self.assertEqual(search.read(ccfg, None, "aaaaaa")["note"], "镜像里也看得到")
        self.assertEqual(search.fresh_head(ccfg, "dev/b-bbbbbb.md"), {})
        # 中心机只改了星标数：文档不动，只有 mirror.json 变
        pipeline.update_frontmatter(self.cfg.path("library") / "dev/a-aaaaaa.md", {"stars": 21})
        self.assertEqual(mirror.publish(self.cfg, self.store)["changed"], 0)
        mirror.pull(ccfg, embed=False)
        ccfg = Config(croot / "kb.toml")
        self.assertEqual(tags.head_index(ccfg)["aaaaaa1111"]["stars"], 21)
        # 中心机还是旧版本（mirror.json 里没有 heads）：用文档里的
        mj = croot / "mirror" / "mirror.json"
        data = json.loads(mj.read_text(encoding="utf-8"))
        data.pop("heads")
        mj.write_text(json.dumps(data), encoding="utf-8")
        ccfg = Config(croot / "kb.toml")
        self.assertIsNone(ccfg.mirror_heads)
        self.assertIsNone(search.fresh_head(ccfg, "dev/a-aaaaaa.md"))
        h = tags.head_index(ccfg)["aaaaaa1111"]
        self.assertEqual((h["tags"], h["stars"]), (["旧标签"], 1))


if __name__ == "__main__":
    unittest.main()
