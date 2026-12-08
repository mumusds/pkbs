"""T13 给网页补的三处后端小改动：/v1/me 的 counts、查找结果里的 code_blocks、后台列表按标签名筛选。"""
import unittest
from unittest import mock

from kb import pipeline
from tests.test_server import ServerCase


class MeCountsTest(ServerCase):
    def test_counts_follow_token(self):
        self.assertEqual(self.call("GET", "/v1/me", token="writer")[1]["counts"], {"items": 0, "later": 0, "week_added": 0})   # 空库：网页显示引导
        self.upload("a.md", self.doc("第一篇"), category="dev")
        self.upload("b.md", self.doc("以后看"), category="dev", later=True)
        self.upload("p.md", self.doc("私密的一篇"), category="personal", no_llm=True)
        for tok in ("writer", "reader"):                                    # 这两个令牌没有私密权限：私密的那篇不算
            self.assertEqual(self.call("GET", "/v1/me", token=tok)[1]["counts"], {"items": 2, "later": 1, "week_added": 2}, tok)
        self.assertEqual(self.call("GET", "/v1/me", token="admin")[1]["counts"]["items"], 3)


class CodeBlocksInFindTest(ServerCase):
    def fake(self, cfg, mode, query, coll, n, flt, timeout=30):
        rows = []
        for p in sorted(self.cfg.path("library").rglob("*.md")):
            meta, body = pipeline.read_frontmatter(p)
            rows.append({"file": f"qmd://{coll}/{p.relative_to(self.cfg.path('library')).as_posix()}", "title": meta.get("title"),
                         "score": 0.9, "line": 3, "snippet": body[:80], "metadata": meta})
        return rows[:n]

    def test_code_blocks_passed_through(self):
        self.upload("a.md", self.doc("带代码的", extra="```bash\nexport A=1\n```\n\n```python\nprint(1)\n```"), category="dev")
        self.upload("b.md", self.doc("没有代码的"), category="dev")
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", self.fake):
            code, r, _ = self.call("POST", "/v1/find", {"query": "venv"}, token="reader")
        self.assertEqual(code, 200, r)
        got = {x["title"]: x.get("code_blocks") for x in r["results"]}
        self.assertEqual(got, {"带代码的": 2, "没有代码的": None})             # 没有代码块的不带这个字段


class ItemsFilterByTagTest(ServerCase):
    def retag(self, iid, tags):
        p = self.root / self.store.get(iid)["doc_path"]
        meta, body = pipeline.read_frontmatter(p)
        meta["tags"] = tags
        p.write_text(pipeline.render_doc(meta, body), encoding="utf-8")

    def ids(self, q, token="admin"):
        from urllib.parse import quote
        code, r, _ = self.call("GET", "/v1/admin/items?q=" + quote(q), token=token)
        self.assertEqual(code, 200, r)
        return sorted(x["id"] for x in r["items"]), r["total"]

    def test_q_matches_tag_and_category(self):
        a, b, c = (self.upload(f"{n}.md", self.doc(f"文档 {n}"), category=cat)[1]["results"][0]["id"] for n, cat in (("a", "dev"), ("b", "dev"), ("c", "reading")))
        self.retag(a, ["向量库", "选型"])
        self.retag(c, ["向量库"])
        self.assertEqual(self.ids("向量库"), (sorted([a, c]), 2))               # 标签页的“看文档”就是这样跳过来的
        self.assertEqual(self.ids("选型"), ([a], 1))
        self.assertEqual(self.ids("reading"), ([c], 1))                        # 分类页的“N 篇”
        self.assertEqual(self.ids("文档 b"), ([b], 1))                         # 原来按标题筛选的不变
        self.assertEqual(self.ids("没有这个标签"), ([], 0))
        self.assertEqual(self.ids("向量")[1], 0)                               # 标签要整个对上，不做部分匹配


if __name__ == "__main__":
    unittest.main()
