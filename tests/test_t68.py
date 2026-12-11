"""T68：两万篇时“相关”和回顾提速。结果要和改之前逐项相同：旧写法原样留在这里当对照。规格：docs/10 的 T68。
“不再过全库”“不再重读缓存”靠数函数被调了几次断言，不量时间（时间在 scripts/bench_scale.py 里量，数字在 09 第 7 节）。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kb import linklist, related, review
from kb import tags as tagmod
from kb.config import Config
from kb.pipeline import read_frontmatter, render_doc, update_frontmatter
from kb.related import (MAX_REASONS, MAX_SCORE, MIN_SCORE, N_DEFAULT, N_MAX, SKIP_TYPES, _page, mentions, resolve, same_page,
                        same_site, same_tags, similar_text)
from kb.search import KBError
from kb.store import Store
from tests.test_scale import bench


def old_docs(cfg, store, private):
    """T68 之前的 related._docs，一字没改。"""
    heads = tagmod.head_index(cfg, store, fresh=True)
    rows = None if store is None else {r["id"]: r for r in store.list("archived")}
    out = {}
    for doc_id, h in heads.items():
        if h.get("privacy") == "local" and not private:
            continue
        if rows is None:
            url = str(h.get("source_url") or "")
            key, sim = (linklist.source_key(url) if url.startswith("http") else ""), None
        elif doc_id in rows:
            key, sim = rows[doc_id]["source_key"], rows[doc_id]["simhash"]
        else:
            continue
        out[doc_id] = {**h, "key": key, "simhash": sim}
    return out


def old_related(cfg, store, item_id, *, n=N_DEFAULT, private=False):
    """T68 之前的 related.related，一字没改：每个候选都把五种信号算一遍。"""
    item_id = resolve(cfg, store, item_id, private)
    docs = old_docs(cfg, store, private)
    target = docs.get(item_id)
    if target is None:
        raise KBError("没有这篇文档", 404)
    try:
        _, body = read_frontmatter(cfg.path("library") / target["path"])
    except OSError:
        body = ""
    exact = tagmod.case_sensitive(cfg)
    target = {**target, "body": body.lower(), "tag_keys": [tagmod.norm_key(t, exact) for t in target.get("tags") or []],
              "urls": {_page(linklist.source_key(u.rstrip(".,;:!?"))) for u in linklist.URL_RE.findall(body)}}
    counts = {}
    for d in docs.values():
        if d.get("tagged"):
            for k in {tagmod.norm_key(t, exact) for t in d.get("tags") or []}:
                counts[k] = counts.get(k, 0) + 1
    out = []
    for doc_id, cand in docs.items():
        if doc_id == item_id or cand.get("source_type") in SKIP_TYPES or not cand.get("tagged"):
            continue
        found = [s for s in (same_page(target, cand), mentions(target, cand), similar_text(target, cand),
                             same_tags(target, cand, counts, exact), same_site(target, cand)) if s]
        score = min(MAX_SCORE, sum(s for s, _ in found))
        if score < MIN_SCORE - 1e-9:
            continue
        found.sort(key=lambda s: -s[0])
        out.append({"id": doc_id, "title": cand.get("title") or "", "kind": cand.get("source_type") or "",
                    "category": cand.get("category") or "", "score": round(score, 2),
                    "reasons": [why for _, why in found[:MAX_REASONS]], "captured_at": cand.get("captured_at") or "",
                    "private": cand.get("privacy") == "local"})
    out.sort(key=lambda r: str(r["captured_at"]), reverse=True)
    out.sort(key=lambda r: -r["score"])
    return out[:max(1, min(int(n), N_MAX))]


def outcome(fn, *a, **k):
    try:
        return fn(*a, **k)
    except KBError as e:
        return ("error", e.code, str(e))


def slow_index(cfg, store):
    """不走进程里的近路（T68 之前每次都是这样）：读缓存文件、排序、重建。"""
    tagmod._loaded.clear()
    return tagmod.load_index(cfg, store, fresh=True)


def summary(index):
    return (index.heads, {k: (t.name, t.count, t.count_public, t.docs, t.user, t.categories, t.forms) for k, t in index.tags.items()},
            index.aliases, index.fixed, index.not_dup, index.exact, list(index.docs))


class Lib(unittest.TestCase):
    N = 400

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.lib = bench.build(Path(cls.tmp.name) / "kb", cls.N, seed=11)
        cls.cfg, cls.store = cls.lib["cfg"], cls.lib["store"]

    @classmethod
    def tearDownClass(cls):
        cls.store._db.close()
        cls.tmp.cleanup()

    def setUp(self):
        tagmod._loaded.clear()
        tagmod._memory.clear()


class RelatedSameAsBefore(Lib):
    def compare(self, ids, store, **kw):
        some = 0
        for i in ids:
            for private in (False, True):
                want = outcome(old_related, self.cfg, store, i, private=private, **kw)
                got = outcome(related.related, self.cfg, store, i, private=private, **kw)
                self.assertEqual(got, want, (i, private))
                some += isinstance(want, list) and bool(want)
        return some

    def test_every_doc(self):
        ids = [r["id"] for r in self.store.list()]
        self.assertGreater(len(ids), self.N)                                 # 含待确认、失败的：它们要报一样的错
        self.assertGreater(self.compare(ids, self.store, n=10), self.N // 2)  # 不是全都空着在比
        kinds = {why.split("：")[0] for i in ids[:150] for r in outcome(related.related, self.cfg, self.store, i, private=True, n=10)
                 if isinstance(r, dict) for why in r["reasons"]}
        self.assertLessEqual({"同标签", "内容相近", "同站"}, kinds)             # 几种信号都走到了

    def test_default_n_and_prefix(self):
        ids = self.lib["ids"][:60]
        self.compare(ids, self.store)
        self.compare([i[:6] for i in ids[:20]], self.store, n=3)

    def test_without_store(self):
        """镜像客户端：没有状态库，key 从来源网址推。"""
        self.assertGreater(self.compare(self.lib["ids"][:120], None, n=10), 30)

    def test_head_without_archived_row(self):
        """头部索引里有、状态库里不是已入库的：不当候选，也不算进“这个标签有几篇”。"""
        ids = self.lib["ids"]
        gone = ids[5:60:3]
        before = {i: self.store.get(i)["status"] for i in gone}
        try:
            for i in gone:
                self.store.set_fields(i, status="review")
            self.assertGreater(self.compare(ids[:150], self.store, n=10), 30)
        finally:
            for i, st in before.items():
                self.store.set_fields(i, status=st)

    def test_mentions_same_page_and_similar(self):
        """造出来的库里少见的三种信号：在一个小库里专门摆出来。"""
        with tempfile.TemporaryDirectory() as tmp:
            lib = bench.build(Path(tmp) / "kb", 60, seed=3)
            cfg, store = lib["cfg"], lib["store"]
            heads = tagmod.head_index(cfg, store, fresh=True)
            web = [i for i, h in heads.items() if str(h.get("source_url") or "").startswith("http") and h.get("tagged")
                   and h.get("privacy") != "local"][:6]
            a, b, c, d = web[:4]
            url_b = heads[b]["source_url"]
            pa = cfg.path("library") / heads[a]["path"]
            meta, body = read_frontmatter(pa)
            pa.write_text(render_doc(meta, body + f"\n\n另见 {url_b} 。\n"), encoding="utf-8")       # a 的正文里提到 b
            store.set_fields(c, source_key=store.get(a)["source_key"] + linklist_mark() + "abc")       # c 是 a 那一页的节选
            store.set_fields(d, simhash=store.get(a)["simhash"])                                         # d 和 a 内容一样
            try:
                for i in web:
                    for private in (False, True):
                        self.assertEqual(related.related(cfg, store, i, n=10, private=private), old_related(cfg, store, i, n=10, private=private))
                why = {r["id"]: r["reasons"] for r in related.related(cfg, store, a, n=10)}
                self.assertIn("这篇里提到了它", why[b])
                self.assertIn("同一页的另一段", why[c])
                self.assertIn("内容相近", why[d])
            finally:
                store._db.close()


def linklist_mark():
    from kb.pipeline import EXCERPT_MARK
    return EXCERPT_MARK


class RelatedDoesLess(Lib):
    def test_only_candidates_are_scored_and_index_is_reused(self):
        # 造出来的正文都是那几句话拼的，指纹彼此很近，“内容相近”会把大半个库圈进来；真实的库不这样。这里把指纹拿掉再数
        with self.store._lock:
            saved = self.store._db.execute("SELECT id, simhash FROM items").fetchall()
            self.store._db.execute("UPDATE items SET simhash = NULL")
        self.addCleanup(lambda: [self.store.set_fields(r["id"], simhash=r["simhash"]) for r in saved])
        index = tagmod.load_index(self.cfg, self.store, fresh=True)
        heads = {i: h for i, h in tagmod.by_id(index).items() if h.get("privacy") != "local" and h.get("tagged")}
        weight = lambda i: sum(index.tags[index.key(t)].count for t in heads[i]["tags"])      # noqa: E731
        ids = sorted(heads, key=lambda i: (weight(i), i))[:8]                # 标签都少见的几篇：常见标签的文档，候选本来就是小半个库
        related.related(self.cfg, self.store, ids[0])                        # 第一次：读缓存文件、建索引和倒排表
        visible = sum(1 for h in tagmod.head_index(self.cfg, self.store).values() if h.get("privacy") != "local")
        real_init, real_read, real_loads = tagmod.TagIndex.__init__, related.read_frontmatter, json.loads
        made, read, parsed, scored = [], [], [], []

        def loads(text, *a, **k):
            parsed.append(len(text))
            return real_loads(text, *a, **k)
        with mock.patch.object(tagmod.TagIndex, "__init__", lambda self, *a, **k: (made.append(1), real_init(self, *a, **k))[1]), \
                mock.patch.object(related, "read_frontmatter", lambda p: (read.append(p), real_read(p))[1]), \
                mock.patch.object(tagmod.json, "loads", loads), \
                mock.patch.object(related, "same_site", lambda t, c: (scored.append(c["id"]), same_site(t, c))[1]), \
                mock.patch.object(related, "_prep", wraps=related._prep) as prep:
            for i in ids:
                related.related(self.cfg, self.store, i)
        self.assertEqual(made, [])                                           # 文件没变：索引不重建
        self.assertEqual(len(read), len(ids))                                # 每次只读目标那一篇
        self.assertLess(max(parsed, default=0), 100_000)                     # 没有重读缓存文件（它有几百 KB）；别名表这些小的照读
        self.assertEqual(prep.call_count, len(ids))
        self.assertLess(len(scored), len(ids) * visible * 0.25)              # 算分的只是圈出来的候选，不是每次都过全库
        self.assertGreater(len(scored), 0)

    def test_prep_is_per_index_and_per_permission(self):
        index = tagmod.load_index(self.cfg, self.store, fresh=True)
        pub, priv = related._prep(index, False), related._prep(index, True)
        self.assertIs(related._prep(index, False), pub)
        self.assertLess(len(pub["heads"]), len(priv["heads"]))
        self.assertFalse(any(h.get("privacy") == "local" for h in pub["heads"].values()))
        hidden = set(priv["heads"]) - set(pub["heads"])
        self.assertFalse(hidden & {d for ds in pub["by_tag"].values() for d in ds})      # 私密的不进没有权限的那一份
        self.assertIsNot(related._prep(slow_index(self.cfg, self.store), False), pub)    # 换了索引就重算


class IndexReuse(unittest.TestCase):
    """load_index 在同一个进程里：文件没变给同一份，变了的结果和从头读一样。每个用例自己造库（要改文件）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = bench.build(Path(self.tmp.name) / "kb", 60, seed=5)
        self.cfg, self.store = self.lib["cfg"], self.lib["store"]
        tagmod._loaded.clear()
        tagmod._memory.clear()
        self.first = tagmod.load_index(self.cfg, self.store, fresh=True)
        self.paths = sorted(self.cfg.path("library").rglob("*.md"))

    def tearDown(self):
        self.store._db.close()
        self.tmp.cleanup()

    def check(self, same: bool):
        got = tagmod.load_index(self.cfg, self.store, fresh=True)
        (self.assertIs if same else self.assertIsNot)(got, self.first)
        want = slow_index(self.cfg, self.store)
        self.assertEqual(summary(got), summary(want))
        self.assertEqual(list(got.heads), list(want.heads))                  # 顺序也一样
        self.assertEqual(tagmod.by_id(got), tagmod.by_id(want))
        self.first = tagmod.load_index(self.cfg, self.store, fresh=True)
        return got

    def test_unchanged_gives_the_same_object(self):
        with mock.patch.object(tagmod, "read_frontmatter", create=True, side_effect=AssertionError), \
                mock.patch.object(tagmod.TagIndex, "__init__", side_effect=AssertionError("不该重建")):
            again = tagmod.load_index(self.cfg, self.store, fresh=True)
        self.assertIs(again, self.first)
        self.assertIs(tagmod.head_index(self.cfg, self.store, fresh=True), tagmod.head_index(self.cfg, self.store, fresh=True))

    def test_still_stats_every_file(self):
        """近路不是“不看文件”：每次照旧把全库文件的修改时间比一遍。"""
        real, seen = tagmod._walk_md, []
        with mock.patch.object(tagmod, "_walk_md", lambda lib, sort=True: (seen.append(sort), real(lib, sort))[1]):
            tagmod.load_index(self.cfg, self.store, fresh=True)
        self.assertEqual(seen, [False])

    def test_edited_file(self):
        p = self.cfg.path("library") / next(rel for rel, d in self.first.docs.items() if d.tags)
        update_frontmatter(p, {"tags": ["全新的标签甲", "全新的标签乙"]})
        got = self.check(same=False)
        self.assertIn(got.key("全新的标签甲"), got.tags)

    def test_touched_file_same_content(self):
        st = self.paths[3].stat()
        os.utime(self.paths[3], ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        self.check(same=False)

    def test_added_and_removed_file(self):
        meta, body = read_frontmatter(self.paths[0])
        new = self.paths[0].with_name("zz-new.md")
        new.write_text(render_doc({**meta, "id": "abcdef0123", "tags": ["新来的"]}, body), encoding="utf-8")
        got = self.check(same=False)
        self.assertIn("abcdef0123", tagmod.by_id(got))
        new.unlink()
        got = self.check(same=False)
        self.assertNotIn("abcdef0123", tagmod.by_id(got))
        self.paths[7].unlink()
        self.check(same=False)

    def test_swapped_file_same_count(self):
        """少一篇、多一篇，篇数没变。"""
        meta, body = read_frontmatter(self.paths[0])
        self.paths[9].unlink()
        self.paths[0].with_name("zz-new.md").write_text(render_doc({**meta, "id": "abcdef0123"}, body), encoding="utf-8")
        self.check(same=False)

    def test_alias_and_not_dup_change(self):
        tagmod._record(self.cfg, self.store, ["某个旧写法"], "某个正名")
        got = self.check(same=False)
        self.assertEqual(got.aliases.get(tagmod.alias_key("某个旧写法")), "某个正名")
        self.store.meta_set("tags_not_dup", json.dumps([["kayak", "kayaks"]]))
        got = self.check(same=False)
        self.assertIn(frozenset(["kayak", "kayaks"]), got.not_dup)
        self.check(same=True)                                                 # 之后又稳住了

    def test_other_store_argument(self):
        """镜像、单元测试不给状态库：别名表不一样，不能拿带状态库的那一份顶。"""
        tagmod._record(self.cfg, self.store, ["某个旧写法"], "某个正名")
        with_store = tagmod.load_index(self.cfg, self.store, fresh=True)
        without = tagmod.load_index(self.cfg, None, fresh=True)
        self.assertIsNot(without, with_store)
        self.assertNotIn(tagmod.alias_key("某个旧写法"), without.aliases)
        self.assertIn(tagmod.alias_key("某个旧写法"), tagmod.load_index(self.cfg, self.store, fresh=True).aliases)

    def test_cache_file_replaced_by_another_process(self):
        cache = tagmod._cache_file(self.cfg)
        data = json.loads(cache.read_text(encoding="utf-8"))
        rel = next(iter(data["files"]))
        data["files"][rel]["title"] = "别的进程写的标题"
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        got = self.check(same=False)
        self.assertEqual(got.heads[rel]["title"], "别的进程写的标题")           # 和从头读一样：信缓存文件

    def test_cache_file_deleted(self):
        tagmod._cache_file(self.cfg).unlink()
        self.check(same=False)
        self.assertTrue(tagmod._cache_file(self.cfg).is_file())

    def test_config_change(self):
        toml = self.cfg.file
        text = toml.read_text(encoding="utf-8")
        self.assertIn('# "pg" = "PostgreSQL"\n', text)
        toml.write_text(text.replace('# "pg" = "PostgreSQL"\n', '"某个旧写法" = "某个正名"\n', 1), encoding="utf-8")
        self.cfg = Config(toml)
        got = self.check(same=False)
        self.assertEqual(got.aliases.get(tagmod.alias_key("某个旧写法")), "某个正名")

    def test_merge_clears_it(self):
        info = max(self.first.tags.values(), key=lambda t: t.count)
        tagmod.merge(self.cfg, self.store, [info.name], "合并出来的新名字")
        got = self.check(same=False)
        self.assertIn(got.key("合并出来的新名字"), got.tags)
        self.assertNotIn(info.key, got.tags)

    def test_review_same_either_way(self):
        for days in (7, 90):
            for private in (False, True):
                fast = review.review(self.cfg, self.store, days=days, now=bench.NOW, private=private, pending=True)
                tagmod._loaded.clear()
                self.assertEqual(review.review(self.cfg, self.store, days=days, now=bench.NOW, private=private, pending=True), fast)


class ArchivedKeys(Lib):
    def test_same_rows_as_list(self):
        want = sorted((r["id"], r["source_key"], r["simhash"]) for r in self.store.list("archived"))
        self.assertEqual(sorted(self.store.archived_keys()), want)
        self.assertGreater(len(want), 300)
