"""T27：造库计时脚本能跑、私密文档不漏；回顾和头部索引提速之后结果和原来一样；质量抽样脚本。"""
import importlib.util
import random
import sys
import tempfile
import unittest
from pathlib import Path

from kb import browse, related, review
from kb import tags as tagmod
from kb.pipeline import render_doc
from tests.support import KBCase

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True       # 不在 scripts/ 下留 __pycache__
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


bench = _load("bench_scale")
quality = _load("quality_sample")


class BenchScaleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.lib = bench.build(Path(cls.tmp.name) / "kb", 200, seed=7)
        cls.cfg, cls.store = cls.lib["cfg"], cls.lib["store"]

    @classmethod
    def tearDownClass(cls):
        cls.store._db.close()
        cls.tmp.cleanup()

    def test_build_is_deterministic_and_mixed(self):
        with tempfile.TemporaryDirectory() as t:
            again = bench.build(Path(t) / "kb", 200, seed=7)
            again["store"]._db.close()
        self.assertEqual(again["ids"], self.lib["ids"])
        self.assertEqual(sum(self.lib["counts"].values()), 200 + self.lib["counts"]["link"])
        self.assertTrue(self.lib["private_ids"])
        for kind in ("web", "repo", "md", "link"):
            self.assertGreater(self.lib["counts"][kind], 0, kind)
        self.assertEqual(len(tagmod.head_index(self.cfg, self.store, fresh=True)), 200 + self.lib["counts"]["link"])

    def test_tags_have_a_long_tail(self):
        """T52：标签数随篇数涨，大半只用过一次；以前只有 400 个标签，体检量不出慢来。"""
        index = tagmod.load_index(self.cfg, self.store, fresh=True)
        once = sum(1 for t in index.tags.values() if t.count == 1)
        self.assertGreater(len(index.tags), 0.8 * len(index.docs))
        self.assertGreater(once, 0.4 * len(index.tags))
        with tempfile.TemporaryDirectory() as t:
            again = bench.build(Path(t) / "kb", 200, seed=7)
            try:
                self.assertEqual(sorted(tagmod.load_index(again["cfg"], again["store"], fresh=True).tags), sorted(index.tags))
            finally:
                again["store"]._db.close()

    def test_private_docs_never_show_without_permission(self):
        secret = set(self.lib["private_ids"])
        public = [i for i in self.lib["ids"] if i not in secret]
        seen = 0
        for doc_id in public[:60]:
            for it in related.related(self.cfg, self.store, doc_id, n=10):
                seen += 1
                self.assertNotIn(it["id"], secret)
        self.assertGreater(seen, 0)
        with self.assertRaises(Exception):
            related.related(self.cfg, self.store, self.lib["private_ids"][0])
        res = review.review(self.cfg, self.store, days=review.DAYS_MAX, now=bench.NOW)
        self.assertFalse({it["id"] for it in res["resurfaced"]} & secret)
        self.assertEqual(res["added"]["total"], sum(1 for r in self.store.list("archived") if r["privacy"] != "local"
                                                    and bench.NOW - review.DAYS_MAX * bench.DAY <= r["added_at"] <= bench.NOW))
        self.assertFalse({it["id"] for it in browse.repos(self.cfg, self.store, n=100)["items"]} & secret)
        ids = {a["id"] for it in browse.links(self.cfg, self.store, n=100)["items"] for a in [it["from"], *it["also"]] if a.get("id")}
        self.assertFalse(ids & secret)

    def test_measure_runs_and_reports(self):
        with tempfile.TemporaryDirectory() as t:                 # 计时会删文档进回收站：用自己的一份
            lib = bench.build(Path(t) / "kb", 120, seed=3)
            try:
                rows = bench.measure(lib, samples=10)
            finally:
                lib["store"]._db.close()
            names = [r["name"] for r in rows]
            for want in ("头部索引（冷：没有缓存文件）", "头部索引（热：缓存文件在）", "相关（一篇，中位数）", "回顾（一周）", f"回顾（{review.DAYS_MAX} 天，最长）",
                         "开源排行 repos", "网址逐条查找 links", "标签体检 tags check", "标签列表一页 GET /v1/tags",
                         "备份验证 backup --verify", "回收站列表"):
                self.assertIn(want, names)
            self.assertTrue(all(isinstance(r["seconds"], float) and r["seconds"] >= 0 for r in rows))
            self.assertEqual({r["name"] for r in rows if r["limit"] is not None}, set(bench.LIMITS))
            md = bench.as_markdown(rows, 120, lib["counts"])
            self.assertIn("| 量的是什么 | 用时 | 门槛 | 说明 |", md)
            self.assertNotIn("超了", md)                           # 120 篇不可能超；超了说明哪里退化得很厉害
            slow = bench.as_markdown([{"name": "回顾（一周）", "seconds": 2.0, "note": "", "limit": 1.0}], 1, {})
            self.assertIn("**超了**", slow)


def _old_by_shared_tags(cands, added, days):
    """提速之前的写法（逐对比较），原样留在这里当对照。"""
    out = []
    for c in cands:
        hits = []
        for a in added:
            theirs = {t.casefold() for t in a["tags"]}
            both = [t for t in dict.fromkeys(c["tags"]) if t.casefold() in theirs]
            if both:
                hits.append((a, both))
        if not hits:
            continue
        if len(hits) == 1:
            a, both = hits[0]
            why = f"和{review._period(days)}存的《{review._short(a['title'])}》同标签：{'、'.join(both[:3])}"
        else:
            count = {}
            for _, both in hits:
                for t in both:
                    count[t] = count.get(t, 0) + 1
            top = max(c["tags"], key=lambda t: count.get(t, 0))
            why = f"和{review._period(days)}存的 {len(hits)} 篇同标签：{top}"
        out.append((c, why))
    return out


class SpeedupsKeepResults(KBCase):
    def test_by_shared_tags_same_as_before(self):
        rng = random.Random(5)
        vocab = ["Python", "python", "PYTHON", "检索", "RAG", "rag", "Docker", "备份", "C++", "c++", "向量", "QMD"]
        for trial in range(200):
            mk = lambda i: {"id": f"{trial}-{i}", "title": f"文档 {i}",                       # noqa: E731
                            "tags": [rng.choice(vocab) for _ in range(rng.randint(0, 4))]}   # 会有重复和大小写不同的
            cands, added = [mk(i) for i in range(rng.randint(0, 12))], [mk(100 + i) for i in range(rng.randint(0, 8))]
            for days in (7, 30, 365):
                got = list(review.by_shared_tags(cands, added, days))
                want = _old_by_shared_tags(cands, added, days)
                self.assertEqual([(c["id"], why) for c, why in got], [(c["id"], why) for c, why in want])

    def test_by_shared_tags_stops_early(self):
        """调用方只取前两篇：后面的候选不该被碰。"""
        class Boom(dict):
            def __getitem__(self, k):
                raise AssertionError("不该算到这一篇")
        added = [{"id": "n", "title": "新的", "tags": ["检索"]}]
        cands = [{"id": "a", "title": "A", "tags": ["检索"]}, {"id": "b", "title": "B", "tags": ["检索"]}, Boom()]
        it = review.by_shared_tags(cands, added, 7)
        self.assertEqual([next(it)[0]["id"], next(it)[0]["id"]], ["a", "b"])

    def test_walk_matches_rglob(self):
        lib = self.cfg.path("library")
        for rel in ("dev/b.md", "dev/a.md", "dev/sub/z.md", "dev-ops/a.md", "Dev/a.md", "_links/x.md", "a.md", "dev/not-md.txt", "dev/.hidden.md"):
            p = lib / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x", encoding="utf-8")
        (lib / "linked").symlink_to(lib / "dev", target_is_directory=True)
        got = tagmod._walk_md(lib)
        want = sorted(lib.rglob("*.md"))
        self.assertEqual([lib / rel for rel, _, _ in got], want)
        self.assertEqual([p for _, p, _ in got], [str(p) for p in want])
        self.assertTrue(all(st.st_size == 1 for _, _, st in got))
        self.assertEqual(tagmod._walk_md(lib / "nowhere"), [])

    def test_norm_key_accepts_anything(self):
        self.assertEqual(tagmod.norm_key("C ++"), "c++")
        self.assertEqual(tagmod.norm_key(3), "3")
        self.assertEqual(tagmod.norm_key(["a"]), tagmod.norm_key("['a']"))      # 不能因为加了缓存就对列表报错

    def test_repo_mention_needs_a_clean_end(self):
        t = {"urls": set(), "body": "见 github.com/acme/tool-kit 和 github.com/acme/tool。"}
        hit = lambda repo: related.mentions(t, {"key": "", "repo": repo}) is not None       # noqa: E731
        self.assertTrue(hit("acme/tool-kit"))
        self.assertTrue(hit("acme/tool"))                       # 第一处后面接着 -kit，要继续找到第二处
        self.assertFalse(hit("acme/too"))
        self.assertFalse(related.mentions({"urls": set(), "body": "github.com/acme/tool-kit"}, {"key": "", "repo": "acme/tool"}) is not None)


class QualitySampleTest(KBCase):
    def put(self, doc_id, title, *, privacy="external", tags=("检索",), url=""):
        rel = f"dev/{doc_id}.md"
        path = self.cfg.path("library") / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"id": doc_id, "title": title, "status": "active", "category": "dev", "privacy": privacy, "source_type": "web",
                "captured_at": "2026-10-01", "tags": list(tags), "source_url": url}
        path.write_text(render_doc(meta, "正文。"), encoding="utf-8")
        self.store.upsert(id=doc_id, source_key=url or f"file:{rel}", content_sha="", kind="web", status="archived", category="dev",
                          privacy=privacy, title=title, doc_path=str(path.relative_to(self.cfg.root)))

    def seed(self):
        self.put("a000000001", "公开甲", url="https://one.example.org/a")
        self.put("b000000002", "公开乙", url="https://one.example.org/b")
        self.put("c000000003", "机密丙", privacy="local", url="https://one.example.org/c")
        self.put("d000000004", "孤零零的一篇", tags=("别的",), url="https://two.example.org/d")

    def test_checklist_without_private(self):
        self.seed()
        text, stats = quality.sample(self.cfg, self.store, n=10)
        self.assertEqual((stats["pool"], stats["picked"]), (3, 3))
        self.assertNotIn("机密丙", text)
        self.assertIn("### 《公开甲》", text)
        self.assertRegex(text, r"- \[ \] 相关 \[ \] 不相关 　《公开乙》（\d\.\d\d）— .+")
        self.assertIn("### 没找到相关的（1 篇）", text)
        self.assertIn("《孤零零的一篇》", text)
        self.assertIn("不要贴到公开的地方", text)
        self.assertIn("## 二、旧收藏", text)
        self.assertEqual(text.count("那一周"), 4)

    def test_private_only_when_asked(self):
        self.seed()
        text, stats = quality.sample(self.cfg, self.store, n=10, private=True)
        self.assertEqual(stats["pool"], 4)
        self.assertIn("机密丙", text)
        self.assertIn("含私密文档", text)

    def test_same_seed_same_picks_and_nothing_written(self):
        self.seed()
        before = {p: p.read_bytes() for p in self.cfg.path("library").rglob("*.md")}
        a, _ = quality.sample(self.cfg, self.store, n=2, seed=1, now=1796688000.0)
        b, _ = quality.sample(self.cfg, self.store, n=2, seed=1, now=1796688000.0)
        self.assertEqual(a, b)
        self.assertEqual(before, {p: p.read_bytes() for p in self.cfg.path("library").rglob("*.md")})
        self.assertEqual(self.llm.sent(), "")                    # 没有调用模型


if __name__ == "__main__":
    unittest.main()
