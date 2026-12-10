"""T50：后台“标签”页改成数字块加标签页。体检接口的“找标签”（q）和数字块用的几个数。规格：docs/10 的 T50。
网页上的数字块、标签页、找标签在 tests/test_e2e.py 的 AdminE2E.test_tags_tabs；大库上找第 200 名以后的在 test_tags_big。"""
from urllib.parse import quote

from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD


class CheckFindTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.put(1, ["terraform", "Grafana"], captured_at=OLD)
        self.put(2, ["terraform", "Grafana"], captured_at=OLD)
        self.put(3, ["terrafrom", "kayak"], captured_at=OLD)                        # 只用过一次的名字互不接近，不成组
        self.put(4, ["ansible", "mango"], captured_at=OLD)
        self.put(5, ["ansibel", "zebra"], captured_at=OLD)
        self.put(6, [], captured_at=OLD)
        self.put(7, ["salsa"], privacy="local", category="personal", captured_at=OLD)

    put = TagCase.put

    def check(self, query="", token="admin"):
        code, data, _ = self.call("GET", "/v1/admin/tags/check" + quote(query, safe="?=&%"), token=token)
        self.assertEqual(code, 200, data)
        return data

    @staticmethod
    def singles(data):
        return sorted(t["name"] for t in data["singletons"])

    def test_counts_for_tiles(self):
        data = self.check()
        self.assertEqual(data["docs"], 7)                                            # 没有标签的那篇也算
        self.assertEqual(data["uses"], 2 + 2 + 7)                                    # 每篇每个标签算一次：terraform、Grafana 各 2，其余 7 个各 1
        self.assertEqual(data["duplicates_tags"], 4)                                 # terraform/terrafrom、ansible/ansibel
        self.assertEqual((data["duplicates_found"], data["singletons_found"]), (data["duplicates_total"], data["singletons_total"]))

    def test_find_filters_both_lists(self):
        full = self.check()
        data = self.check("?q=TERRA")                                                # 不分大小写
        self.assertEqual([sorted(t["name"] for t in g["tags"]) for g in data["duplicates"]], [["terraform", "terrafrom"]])
        self.assertEqual(self.singles(data), [n for n in self.singles(full) if "terra" in n])
        self.assertEqual(data["duplicates_found"], 1)
        self.assertEqual(data["singletons_found"], len(data["singletons"]))
        # 数字块用的照旧是全部的
        for k in ("total", "duplicates_total", "singletons_total", "duplicates_tags", "docs", "uses"):
            self.assertEqual(data[k], full[k], k)
        self.assertEqual(self.singles(self.check("?q=A")), ["ansibel", "ansible", "kayak", "mango", "salsa", "terrafrom", "zebra"])
        self.assertEqual(self.check("?q=没有这个")["duplicates"], [])
        self.assertEqual(self.check("?q=%20%20")["singletons_found"], full["singletons_found"])    # 只有空白：不筛

    def test_find_before_limit(self):
        data = self.check("?q=a&limit=1")
        self.assertEqual(len(data["singletons"]), 1)
        self.assertEqual(data["singletons_found"], 7)                                # 筛出来 7 个，列表截到 1 个
        last = self.check("?q=zeb&limit=1")
        self.assertEqual(self.singles(last), ["zebra"])                              # 排在最后的也找得到：先筛再截断

    def test_find_does_not_change_record(self):
        self.check()
        rec = self.call("GET", "/v1/admin/overview")[1]["tags_check"]
        self.check("?q=terra")
        again = self.call("GET", "/v1/admin/overview")[1]["tags_check"]
        self.assertEqual((again["duplicates"], again["singletons"]), (rec["duplicates"], rec["singletons"]))
