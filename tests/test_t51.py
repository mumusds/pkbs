"""T51：后台“只用一次”分页。体检接口的 singletons_offset、singletons_limit。规格：docs/10 的 T51。
网页上的分页、多选只管这一页、去空了退一页在 tests/test_e2e.py 的 AdminE2E.test_tags_big。"""
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD

NAMES = ["kayak", "mango", "zebra", "salsa", "piano", "quartz", "violet"]       # 互不接近，不会成组“疑似重复”


class SinglesPageTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.put(1, ["terraform", "Grafana"], captured_at=OLD)
        self.put(2, ["terraform", "Grafana", "terrafrom"], captured_at=OLD)
        for i, n in enumerate(NAMES):
            self.put(10 + i, [n], captured_at=OLD)

    put = TagCase.put

    def check(self, query=""):
        code, data, _ = self.call("GET", "/v1/admin/tags/check" + query)
        self.assertEqual(code, 200, data)
        return data

    @staticmethod
    def names(data):
        return [t["name"] for t in data["singletons"]]

    def test_pages_cover_everything(self):
        full = self.names(self.check("?limit=500"))
        self.assertEqual(sorted(full), sorted(NAMES + ["terrafrom"]))
        got = []
        for off in range(0, len(full), 3):
            data = self.check(f"?singletons_limit=3&singletons_offset={off}")
            self.assertEqual(data["singletons_found"], len(full))                  # 每一页都报筛出来的总数
            got += self.names(data)
        self.assertEqual(got, full)                                                # 不重不漏，顺序不变

    def test_with_find(self):
        data = self.check("?q=a&singletons_limit=2&singletons_offset=2")
        hits = self.names(self.check("?q=a&limit=500"))
        self.assertEqual(self.names(data), hits[2:4])
        self.assertEqual(data["singletons_found"], len(hits))

    def test_past_end_and_bad(self):
        self.assertEqual(self.names(self.check("?singletons_offset=8")), [])
        self.assertEqual(self.names(self.check("?singletons_offset=-3&singletons_limit=1")), self.names(self.check("?limit=1")))
        self.assertEqual(len(self.names(self.check("?singletons_limit=0"))), 1)         # 夹到 1
        for bad in ("singletons_offset=x", "singletons_limit=x"):
            code, data, _ = self.call("GET", "/v1/admin/tags/check?" + bad)
            self.assertEqual((code, data["error"]), (400, f"参数 {bad.split('=')[0]} 应该是数字"))

    def test_limit_still_default_and_dupes_untouched(self):
        self.assertEqual(len(self.names(self.check("?limit=2"))), 2)              # 没给 singletons_limit：照旧按 limit
        a, b = self.check("?limit=1"), self.check("?limit=1&singletons_offset=5&singletons_limit=3")
        self.assertEqual(a["duplicates"], b["duplicates"])                         # 疑似重复不受影响
        self.assertEqual(len(b["duplicates"]), 1)
        self.assertEqual(len(self.names(b)), 3)
