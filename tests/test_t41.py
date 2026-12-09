"""T41：试用记录里剩下的小问题（docs/13 的第 11 到 15 条）。规格：docs/10 的 T41。"""
import base64
import contextlib
import io
import sys
from unittest import mock

from kb import __main__ as cli
from kb import linklist, manage, pipeline
from kb.config import Config
from kb.pipeline import Options, process_source
from kb.store import Store
from tests.support import KBCase
from tests.test_server import ServerCase
from tests.test_tags import note

PAGE = ("<html><head><title>{t}</title></head><body><article><h1>{t}</h1>"
        + "".join(f"<p>第 {i} 段：{{t}}的做法和踩过的坑都写在这里，前因后果一条条列出来，免得下次再查一遍。</p>" for i in range(12))
        + "</article></body></html>")


def fake_fetch(url, *a, **k):
    title = "页面" + url.rsplit("/", 1)[-1]
    return PAGE.format(t=title).encode(), url, "text/html; charset=utf-8", "direct"


class GenericTopicTest(KBCase):
    def test_names(self):
        for name in ("urls", "URLs", "links-2", "新建文本文档 (2)", "我的收藏", "20261209", "2026-12-09", "bookmarks_12_9_26",
                     "urls 副本", "Copy of links", "my_bookmarks", "收藏夹", "未命名", "test", "", "  "):
            self.assertTrue(linklist.generic_topic(name), name)
        for name in ("redis-links", "Redis 资料", "前端", "待读", "react 资料", "k8s", "2026 读书"):
            self.assertFalse(linklist.generic_topic(name), name)

    def test_prompt_keeps_references(self):
        p = pipeline.ANALYZE_SYSTEM
        self.assertIn("作者列出的参考文献、参考文章、引用、脚注、延伸阅读和“另见”链接是正文的一部分，不删", p)
        self.assertIn("网站推荐的其他文章（相关文章、猜你喜欢、热门文章）", p)
        self.assertNotIn("推荐阅读", p)
        self.assertIn("4 = 内容完整，但篇幅短或讲得浅", p)
        self.assertIn("2 = 只有摘要、目录或开头几段，主要内容要去别处看", p)
        self.assertIn("0.5 以下 = 表里没有合适的", p)


class TopicTagsTest(KBCase):
    def add(self, n, **kw):
        kw.setdefault("category", "dev")
        r = process_source(self.cfg, self.store, self.write(f"n{n}.md", note(n, "甲,乙")), Options(**kw))
        self.assertEqual(r["status"], "archived", r)
        return r

    def meta(self, r):
        return pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0]

    def test_generic_list_name_is_not_a_tag(self):
        r = self.add(1, topics=("urls",))
        meta = self.meta(r)
        self.assertEqual((meta["tags"], meta.get("user_tags") or []), (["甲", "乙"], []))
        self.assertEqual(meta["collections"], ["urls"])
        self.assertNotIn("所属清单", self.llm.requests[-1]["text"])

    def test_meaningful_list_name_still_a_tag(self):
        r = self.add(1, topics=("Redis 资料",))
        meta = self.meta(r)
        self.assertEqual((meta["tags"][0], meta["user_tags"], meta["collections"]), ("Redis 资料", ["Redis 资料"], ["Redis 资料"]))
        self.assertIn("【所属清单】Redis 资料", self.llm.requests[-1]["text"])

    def test_seen_again_in_generic_list(self):
        r = self.add(1, topics=("Redis 资料",))
        self.assertTrue(pipeline.merge_into_doc(self.cfg, self.store.get(r["id"]), Options(topics=("links",))))
        meta = self.meta(r)
        self.assertNotIn("links", meta["tags"])
        self.assertEqual(meta["collections"], ["Redis 资料", "links"])

    def test_reprocess_drops_old_generic_tag(self):
        r = self.add(1, topics=("urls",))
        path = self.root / self.store.get(r["id"])["doc_path"]
        pipeline.update_frontmatter(path, {"tags": ["urls", "甲", "乙"], "user_tags": ["urls", "我给的"]})    # 以前的版本这样存
        again = process_source(self.cfg, self.store, self.write("n1.md", note(1, "丙", extra="更新了。")),
                               Options(category="dev", force=True, topics=("urls",)))
        self.assertEqual(again["id"], r["id"])
        meta = self.meta(r)
        self.assertEqual((meta["tags"], meta["user_tags"], meta["collections"]), (["我给的", "丙"], ["我给的"], ["urls"]))

    def test_reprocess_keeps_it_when_user_set_it(self):
        r = self.add(1, topics=("urls",))
        manage.edit_item(self.cfg, self.store, r["id"], tags=["urls", "乙"])
        process_source(self.cfg, self.store, self.write("n1.md", note(1, "丙", extra="更新了。")),
                       Options(category="dev", force=True, topics=("urls",)))
        self.assertEqual(self.meta(r)["tags"], ["urls", "乙"])


class CliPrintTest(KBCase):
    def setUp(self):
        super().setUp()
        with open(self.cfg.file, "a", encoding="utf-8") as f:       # 私密的交给“本地模型”：也用这个假接口
            f.write(f'\n[llm.local]\nbase_url = "{self.llm.url}"\nmodel = "local-mock"\nvision_model = ""\n')
        self.cfg = Config(self.cfg.file)
        self.store = Store(self.cfg.path("state"))

    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main()
        return code or 0, out.getvalue()

    def test_add_line_says_who_wrote_it(self):
        own = self.write("own.md", self.doc())
        code, out = self.run_cli("add", own, "--category", "dev")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"已入库 \S+  \[dev · 自己写的\][（\n]")
        self.assertNotIn("external", out)
        code, out = self.run_cli("add", self.write("p.md", self.doc("私人笔记")), "--category", "dev", "--private")
        self.assertRegex(out, r"已入库 \S+  \[dev · 自己写的 · 私密\][（\n]")
        code, out = self.run_cli("add", self.write("w.md", self.doc("转来的")), "--category", "dev", "--trust", "external")
        self.assertRegex(out, r"已入库 \S+  \[dev · 外部资料\][（\n]")

    def test_generic_list_is_explained(self):
        for name, said in (("urls.txt", True), ("Redis 资料.txt", False)):
            p = self.write(name, "https://example.com/a\nhttps://example.com/b\n")
            code, out = self.run_cli("add", p, "--dry-run")
            line = next(ln for ln in out.splitlines() if ln.startswith("清单"))
            self.assertEqual("不当作标签" in line, said, line)
            self.assertIn("2 条链接", line)


class UploadNameTest(ServerCase):
    def b64(self, text):
        return base64.b64encode(text.encode()).decode()

    def uploads(self):
        return self.cfg.path("state").parent / "uploads"

    def test_saved_under_hash_dir_with_original_name(self):
        save = lambda name, text: self.app._save_upload({"name": "writer"}, {"filename": name, "content_b64": self.b64(text)})   # noqa: E731
        a, b, c = save("Redis 资料.txt", "https://a.example/1\n"), save("Redis 资料.txt", "https://a.example/2\n"), \
            save("Redis 资料.txt", "https://a.example/1\n")
        self.assertEqual((a.name, b.name), ("Redis 资料.txt", "Redis 资料.txt"))
        self.assertNotEqual(a, b)                            # 同名不同内容：各存各的
        self.assertEqual(a, c)
        self.assertEqual(a.parent.parent, self.uploads() / "writer")
        self.assertEqual(save("../../x/My Notes.MD", "# 标题\n").name, "My Notes.md")        # 后缀照旧改小写

    def test_list_upload_topic_is_file_name(self):
        with mock.patch("kb.fetch.fetch", side_effect=fake_fetch):
            code, out, _ = self.upload("Redis 资料.txt", "https://a.example/1\nhttps://a.example/2\n")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["counts"], {"archived": 2}, out)
        for r in out["results"]:
            meta = pipeline.read_frontmatter(self.root / r["path"])[0]
            self.assertEqual((meta["collections"], meta["tags"][0]), (["Redis 资料"], "Redis 资料"))
        self.assertEqual([p for p in self.uploads().rglob("*") if p.is_file()], [])
        self.assertEqual([p.name for p in self.uploads().rglob("*") if p.is_dir() and p.parent != self.uploads()], [])

    def test_bookmark_upload_topic(self):
        for name, title in (("Redis 资料.txt", "网址：Redis 资料"), ("urls.txt", "网址：未分组"), ("前端.md", "网址：前端")):
            code, out, _ = self.upload(name, "https://b.example/1\n", bookmark=True)
            self.assertEqual(code, 200, out)
            titles = {pipeline.read_frontmatter(p)[0]["title"] for p in (self.cfg.path("library") / "_links").glob("*.md")}
            self.assertIn(title, titles)
        self.assertEqual([p for p in self.uploads().rglob("*") if p.is_file()], [])
        self.assertEqual([p.name for p in self.uploads().rglob("*") if p.is_dir() and p.parent != self.uploads()], [])
