"""T65：后台“疑似重复”分页（duplicates_offset）、体检结果在 kb serve 里缓存。规格：docs/10 的 T65。
网页上的翻页和“按建议全部合并”的进度在 tests/test_e2e.py 的 AdminE2E.test_tags_dupes_pages。"""
from unittest import mock

from kb import server
from kb import tags as T
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD

WORDS = ["kayak", "mango", "zebra", "salsa", "piano", "quartz", "violet"]       # 互不接近；每个配一个复数，成一组“疑似”


class DupPagesTest(ServerCase):
    def setUp(self):
        super().setUp()
        tok, sha = server.new_token()
        self.store.token_add("boss", sha, "admin", False)                        # 管理权限，但不能看私密
        self.tokens["boss"] = tok
        for i, w in enumerate(WORDS):
            self.put(10 + 2 * i, [w], captured_at=OLD)
            self.put(11 + 2 * i, [w + "s"], captured_at=OLD)
        self.put(1, ["Grafana"], captured_at=OLD)
        self.put(2, ["grafana"], captured_at=OLD)                                # 只差大小写：“确定”那一档
        self.put(3, ["某种病"], privacy="local", category="personal", captured_at=OLD)

    put = TagCase.put

    def check(self, query="", token="admin"):
        code, data, _ = self.call("GET", "/v1/admin/tags/check" + query, token=token)
        self.assertEqual(code, 200, data)
        return data

    @staticmethod
    def groups(data):
        return [tuple(sorted(t["name"] for t in g["tags"])) for g in data["duplicates"]]

    def test_pages_cover_everything(self):
        full = self.check("?limit=500")
        self.assertEqual(len(full["duplicates"]), 8)
        self.assertEqual((full["duplicates_total"], full["duplicates_found"], full["duplicates_sure"]), (8, 8, 1))
        self.assertEqual(full["duplicates"][0]["confidence"], "sure")           # 把握大的在前，翻页也照这个顺序
        got = []
        for off in range(0, 8, 3):
            data = self.check(f"?limit=3&duplicates_offset={off}")
            self.assertEqual((data["duplicates_total"], data["duplicates_found"]), (8, 8))
            got += self.groups(data)
        self.assertEqual(got, self.groups(full))                                 # 不重不漏

    def test_with_find_and_past_end(self):
        hits = self.groups(self.check("?q=a&limit=500"))
        self.assertGreater(len(hits), 3)
        data = self.check("?q=a&limit=2&duplicates_offset=2")
        self.assertEqual((self.groups(data), data["duplicates_found"]), (hits[2:4], len(hits)))
        self.assertEqual(self.check("?q=kayak")["duplicates_sure"], 0)          # “确定”的组数是筛出来的里面的
        self.assertEqual(self.check("?q=grafana")["duplicates_sure"], 1)
        self.assertEqual(self.check("?duplicates_offset=99")["duplicates"], [])
        self.assertEqual(self.groups(self.check("?duplicates_offset=-3&limit=1")), self.groups(self.check("?limit=1")))
        code, data, _ = self.call("GET", "/v1/admin/tags/check?duplicates_offset=x")
        self.assertEqual((code, data["error"]), (400, "参数 duplicates_offset 应该是数字"))

    def test_singletons_untouched_by_dup_paging(self):
        a, b = self.check("?limit=2"), self.check("?limit=2&duplicates_offset=4")
        self.assertEqual(a["singletons"], b["singletons"])
        self.assertNotEqual(self.groups(a), self.groups(b))

    def counting(self):
        return mock.patch("kb.tags.check", wraps=T.check)

    def test_cached_while_nothing_changes(self):
        with self.counting() as chk:
            first = self.check()
            for query in ("", "?q=kayak", "?limit=3&duplicates_offset=3", "?singletons_offset=1&singletons_limit=1"):
                self.check(query)
            self.assertEqual(chk.call_count, 1)                                  # 打字、翻页都不再重算
            self.assertEqual(self.check(), first)                                # 给出去的结果没有被前面几次改掉
            self.check("?fresh=1")
            self.assertEqual(chk.call_count, 2)                                  # “重新检查”一定重算

    def test_fresh_after_each_kind_of_change(self):
        with self.counting() as chk:
            self.check()
            steps = [("merge", {"from": ["kayaks"], "to": "kayak"}), ("remove", {"tags": ["mangos"]}),
                     ("alias", {"alias": "zebras", "tag": "zebra"}), ("notdup", {"a": "salsa", "b": "salsas"})]
            for n, (path, body) in enumerate(steps, start=2):
                code, data, _ = self.call("POST", "/v1/admin/tags/" + path, body)
                self.assertEqual(code, 200, (path, data))
                groups = self.groups(self.check("?limit=500"))
                self.assertEqual(chk.call_count, n, path)                        # 每种改动之后的第一次读都是新算的
                self.check()
                self.assertEqual(chk.call_count, n, path)
            self.assertNotIn(("kayak", "kayaks"), groups)
            self.assertNotIn(("mango", "mangos"), groups)
            self.assertNotIn(("salsa", "salsas"), groups)
            self.assertIn(("piano", "pianos"), groups)

    def test_private_and_public_do_not_share(self):
        with self.counting() as chk:
            full, pub = self.check(), self.check(token="boss")
            self.assertEqual(chk.call_count, 2)
            self.check(), self.check(token="boss")
            self.assertEqual(chk.call_count, 2)
        self.assertEqual(full["singletons_total"], pub["singletons_total"] + 1)  # “某种病”只有看得到私密的才数到
        self.assertNotIn("某种病", str(pub))

    def test_only_the_full_view_records(self):
        self.check(token="boss")
        self.assertIsNone(self.call("GET", "/v1/admin/overview")[1]["tags_check"])
        self.check()
        self.assertEqual(self.call("GET", "/v1/admin/overview")[1]["tags_check"]["duplicates"], 8)
