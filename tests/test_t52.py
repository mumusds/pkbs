"""T52：标签多时体检不再两两比较；结果和两两比较时逐项相同。"""
import random
import unittest
from unittest import mock

from kb import tags as T
import tests.support  # noqa: F401  导入即隔离全局 QMD 索引

CJK = "数据库缓存索引分布式架构前端后端性能测试安全网络存储模型训练推理部署容器编排"
ALPH = "abcdeinorst"                  # 字母少，容易撞出只差一两个字符的词


def _base(r):
    c = r.random()
    if c < 0.25:
        return "".join(r.choice(CJK) for _ in range(r.randint(2, 6)))
    if c < 0.35:
        return r.choice(ALPH) + "".join(r.choice(CJK) for _ in range(r.randint(1, 4)))           # 中英混排
    if c < 0.45:
        return "".join(r.choice(ALPH) for _ in range(r.randint(2, 8))) + str(r.randint(1, 12))     # 带数字
    if c < 0.55:
        return "".join(r.choice(ALPH) for _ in range(r.randint(2, 6))) + "-" + "".join(r.choice(ALPH) for _ in range(r.randint(2, 6)))
    return "".join(r.choice(ALPH) for _ in range(r.randint(2, 15)))


def _mutate(r, w):
    if len(w) < 2:
        return w + "s"
    i, op = r.randrange(len(w)), r.randrange(6)
    if op == 0:
        return w[:i] + r.choice(ALPH + "x") + w[i + 1:]           # 换一个
    if op == 1:
        return w[:i] + w[i + 1:]                                   # 少一个
    if op == 2:
        return w[:i] + r.choice(ALPH) + w[i:]                      # 多一个
    if op == 3 and i < len(w) - 1:
        return w[:i] + w[i + 1] + w[i] + w[i + 2:]                 # 相邻对调
    if op == 4:
        return w.upper() if r.random() < .5 else w + "s"
    return _mutate(r, _mutate(r, w))


def make_index(n, seed):
    r = random.Random(seed)
    names = []
    while len(names) < n:
        w = _base(r)
        names.append(w)
        names.extend(_mutate(r, w) for _ in range(r.choice([0, 0, 1, 1, 2, 3])))
    names = list(dict.fromkeys(names))[:n]
    common = names[:max(3, n // 3)]
    docs = {}
    for i, s in enumerate(names):
        docs[f"d{i}.md"] = T.DocTags(id=f"{i:06x}", title=f"t{i}", category="dev", privacy="", tags=[s] + r.sample(common, 2),
                                     captured="2020-01-01", tags_by="user" if r.random() < .1 else "")
    return T.TagIndex(docs)


def pairwise(keys):
    """T52 之前 R4 的比法：同一个首字符、长度差 0–2 的桶里两两都比，顺序按桶、长度差、在桶里的位置。"""
    buckets = {}
    for k in keys:
        buckets.setdefault((k[0], len(k)), []).append(k)
    out = []
    for (first, n), ks in buckets.items():
        for extra in (0, 1, 2):
            others = ks if extra == 0 else buckets.get((first, n + extra), [])
            for i, a in enumerate(ks):
                for b in (others[i + 1:] if extra == 0 else others):
                    out.append((a, b))
    return out


def near_by_scan(index, name):
    """T52 之前“只用一次”的建议：和每个用过不止一次的标签比两字片段。"""
    t = index.tags[index.key(name)]
    mine = T._bigrams(t.key)
    if not mine or (t.key.isascii() and len(t.key) < 5):          # T98：短的英文标签不给建议
        return ""
    close = [o for o in index.tags.values() if o.key != t.key and o.count > 1 and len(mine & T._bigrams(o.key)) / len(mine) >= 0.5
             and 2 * len(mine & T._bigrams(o.key)) / (len(mine) + len(T._bigrams(o.key))) >= 0.5]       # T98：对方也得有一半像我
    return sorted(close, key=lambda o: (-o.count, o.name))[0].name if close else ""


class SameAsPairwise(unittest.TestCase):
    def test_check_result_is_unchanged(self):
        for seed, n in ((1, 300), (2, 700), (3, 1200)):
            idx = make_index(n, seed)
            got = T.check(None, idx)
            with mock.patch.object(T, "_near_pairs", pairwise):
                want = T.check(None, idx)
            self.assertGreater(len(want["duplicates"]), 20, seed)            # 数据里确实有不少疑似重复
            self.assertEqual(got["duplicates"], want["duplicates"], seed)     # 逐组相同，顺序也相同
            self.assertEqual([s["name"] for s in got["singletons"]], [s["name"] for s in want["singletons"]])
            r4 = [g for g in got["duplicates"] if g["rule"] == "R4"]
            self.assertTrue(r4 and any(not g["tags"][0]["name"].isascii() for g in r4), seed)   # 中文的也有

    def test_near_suggestion_is_unchanged(self):
        idx = make_index(900, 5)
        res = T.check(None, idx)
        with_suggest = 0
        for s in res["singletons"]:
            self.assertEqual(s["suggest"], near_by_scan(idx, s["name"]), s["name"])
            with_suggest += bool(s["suggest"])
        self.assertGreater(with_suggest, 10)

    def test_candidate_pairs_cover_every_close_pair(self):
        keys = [k for k in make_index(1500, 9).tags if len(k) >= 3]

        def close(pairs):
            return [(a, b) for a, b in pairs if (lim := T._edit_limit(a, b)) and T._distance(a, b, lim) <= lim]
        want = close(pairwise(keys))
        self.assertGreater(len(want), 50)
        self.assertEqual(close(T._near_pairs(keys)), want)

    def test_deletions(self):
        self.assertEqual(T._deletions("abc", 1), {"abc", "bc", "ac", "ab"})
        self.assertEqual(T._deletions("aab", 2), {"aab", "ab", "aa", "a", "b"})
        self.assertEqual(T._deletions("数据库", 0), {"数据库"})


class SuggestOnlyWhereShown(unittest.TestCase):
    """建议只给要显示的行算：后台一页、kb tags check 全部；每月体检只记数量，不算。"""

    def test_fill_suggest_matches_full_check(self):
        idx = make_index(900, 6)
        full = T.check(None, idx)
        bare = T.check(None, idx, suggest=False)
        self.assertEqual([s["name"] for s in bare["singletons"]], [s["name"] for s in full["singletons"]])
        self.assertEqual({s["suggest"] for s in bare["singletons"]}, {""})
        self.assertEqual(bare["duplicates"], full["duplicates"])
        page = T.fill_suggest(idx, bare["singletons"][100:200])
        self.assertEqual(page, full["singletons"][100:200])
        self.assertTrue(any(s["suggest"] for s in page))

    def test_monthly_check_skips_suggestions(self):
        with mock.patch.object(T, "fill_suggest") as fill, mock.patch.object(T, "load_index", return_value=make_index(50, 1)):
            store = mock.Mock()
            store.meta_get.return_value = "0"
            T.monthly_check(None, store)
        fill.assert_not_called()


class NoPairwise(unittest.TestCase):
    """几千个标签时不再两两比较：数调用次数，不量时间（CI 的机器快慢不定）。"""

    def test_far_fewer_distance_calls(self):
        idx = make_index(3000, 11)
        calls = {"n": 0}
        real = T._distance

        def counting(a, b, limit):
            calls["n"] += 1
            return real(a, b, limit)
        with mock.patch.object(T, "_distance", counting):
            T.check(None, idx)
            now = calls["n"]
            calls["n"] = 0
            with mock.patch.object(T, "_near_pairs", pairwise):
                T.check(None, idx)
            before = calls["n"]
        self.assertGreater(before, 10 * now, (before, now))

    def test_bigrams_once_per_tag(self):
        idx = make_index(3000, 12)
        calls = {"n": 0}
        real = T._bigrams

        def counting(s):
            calls["n"] += 1
            return real(s)
        with mock.patch.object(T, "_bigrams", counting):
            res = T.check(None, idx)
        self.assertGreater(len(res["singletons"]), 1000)
        self.assertLessEqual(calls["n"], 2 * len(idx.tags))       # 以前是“只用一次的个数 × 全部标签数”


from tests.test_server import ServerCase      # noqa: E402
from tests.test_tags import TagCase           # noqa: E402
from tests.test_tags_manage import OLD        # noqa: E402


class PageSuggestTest(ServerCase):
    """接口：每一页的建议和整个库体检时一样。"""
    put = TagCase.put

    def test_each_page_has_the_same_suggestions(self):
        self.put(1, ["Grafana", "terraform"], captured_at=OLD)
        self.put(2, ["Grafana", "terraform"], captured_at=OLD)
        for i, n in enumerate(["grafana-agent", "terraformer", "kayak", "mango", "zebra"]):
            self.put(10 + i, [n], captured_at=OLD)
        want = {s["name"]: s["suggest"] for s in T.check(self.cfg, T.load_index(self.cfg, self.store, fresh=True))["singletons"]}
        self.assertEqual(want["grafana-agent"], "Grafana")
        self.assertEqual(want["kayak"], "")
        got = {}
        for off in range(len(want)):
            code, data, _ = self.call("GET", f"/v1/admin/tags/check?singletons_limit=1&singletons_offset={off}")
            self.assertEqual(code, 200, data)
            got.update({s["name"]: s["suggest"] for s in data["singletons"]})
        self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
