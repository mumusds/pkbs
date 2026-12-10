"""T49：后台“标签”页在大库上。/v1/tags 能翻页；体检接口给出列表截断前的总数。规格：docs/10 的 T49。
网页上的筛选、翻页、排序、别名列、改名、“先列出前 200 个”在 tests/test_e2e.py 的 AdminE2E.test_tags_big。"""
from kb import tags as T
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD


class TagsOffsetTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.put(1, ["a1", "a2", "a3", "a4", "常用"], captured_at=OLD)
        self.put(2, ["b1", "b2", "常用"], captured_at=OLD)
        self.put(3, ["常用", "a1"], captured_at=OLD)
        self.put(4, ["私密的"], privacy="local", category="personal", captured_at=OLD)

    put = TagCase.put

    def names(self, query, token="reader"):
        code, data, _ = self.call("GET", "/v1/tags" + query, token=token)
        self.assertEqual(code, 200, data)
        return data["total"], [t["name"] for t in data["tags"]]

    def test_pages_cover_everything(self):
        total, everything = self.names("?sort=name&limit=1000")
        self.assertEqual(total, 7)
        got = []
        for off in range(0, total, 3):
            t, page = self.names(f"?sort=name&limit=3&offset={off}")
            self.assertEqual(t, total)                                           # 每一页都报总数
            got += page
        self.assertEqual(got, everything)                                        # 不重不漏

    def test_offset_with_count_sort_and_filter(self):
        self.assertEqual(self.names("?limit=2"), (7, ["常用", "a1"]))
        self.assertEqual(self.names("?limit=2&offset=1"), (7, ["a1", "a2"]))
        self.assertEqual(self.names("?q=a&sort=name&limit=2&offset=2"), (4, ["a3", "a4"]))
        self.assertEqual(self.names("?offset=0"), self.names(""))

    def test_offset_past_end_and_bad(self):
        self.assertEqual(self.names("?offset=7"), (7, []))
        self.assertEqual(self.names("?offset=9999"), (7, []))
        self.assertEqual(self.names("?offset=-5&limit=1"), (7, ["常用"]))       # 负数当 0
        code, data, _ = self.call("GET", "/v1/tags?offset=abc", token="reader")
        self.assertEqual(code, 400)
        self.assertEqual(data["error"], "参数 offset 应该是数字")

    def test_private_still_hidden(self):
        self.assertNotIn("私密的", self.names("?limit=1000")[1])
        self.assertIn("私密的", self.names("?limit=1000", token="admin")[1])

    def test_listing_offset(self):
        idx = T.load_index(self.cfg, self.store, fresh=True)
        one = T.listing(self.cfg, idx, sort="name", limit=2, offset=6)
        self.assertEqual((one["total"], [t["name"] for t in one["tags"]]), (8, ["常用", "私密的"]))
        self.assertEqual(T.listing(self.cfg, idx, limit=5)["tags"], T.listing(self.cfg, idx, limit=5, offset=0)["tags"])


class CheckTotalsTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.put(1, ["k8s", "单一", "孤零零"], captured_at=OLD)
        self.put(2, ["Kubernetes", "postgres"], captured_at=OLD)
        self.put(3, ["PostgreSQL", "另一个"], captured_at=OLD)

    put = TagCase.put

    def test_totals_survive_limit(self):
        full = self.call("GET", "/v1/admin/tags/check")[1]
        self.assertEqual(full["duplicates_total"], len(full["duplicates"]))
        self.assertEqual(full["singletons_total"], len(full["singletons"]))
        self.assertGreaterEqual(full["duplicates_total"], 2)
        self.assertGreaterEqual(full["singletons_total"], 3)
        cut = self.call("GET", "/v1/admin/tags/check?limit=1")[1]
        self.assertEqual((len(cut["duplicates"]), len(cut["singletons"])), (1, 1))
        self.assertEqual((cut["duplicates_total"], cut["singletons_total"]), (full["duplicates_total"], full["singletons_total"]))
        self.assertEqual(cut["total"], full["total"])
