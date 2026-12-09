"""T47：后台读“疑似重复”时把数量记下来，侧栏、概览、kb doctor 跟着变。规格：docs/10 的 T47。
网页上的按建议全部合并、重新检查、折叠、取消在 tests/test_e2e.py 的 AdminE2E.test_tags_dupes。"""
import json

from kb import server
from kb import tags as T
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD


class CheckRecordTest(ServerCase):
    def setUp(self):
        super().setUp()
        tok, sha = server.new_token()
        self.store.token_add("boss", sha, "admin", False)                        # 管理权限，但不能看私密
        self.tokens["boss"] = tok
        self.put(1, ["k8s", "公开的"], captured_at=OLD)
        self.put(2, ["Kubernetes", "公开的"], captured_at=OLD)
        self.put(3, ["Kubernetes"], captured_at=OLD)
        self.put(4, ["某种病", "k8s"], privacy="local", category="personal", captured_at=OLD)

    put = TagCase.put

    def overview(self):
        return self.call("GET", "/v1/admin/overview")[1]["tags_check"]

    def test_private_admin_records(self):
        self.assertIsNone(self.overview())
        data = self.call("GET", "/v1/admin/tags/check")[1]
        chk = self.overview()
        self.assertEqual((chk["duplicates"], chk["singletons"]), (len(data["duplicates"]), len(data["singletons"])))
        self.assertEqual((chk["duplicates"], chk["singletons"]), (1, 1))         # k8s / Kubernetes；只用过一次的“某种病”
        self.assertEqual(json.loads(self.store.meta_get("tags_check")), chk)
        self.assertEqual(float(self.store.meta_get("tags_checked_at")), chk["at"])

    def test_recheck_after_merge(self):
        self.call("GET", "/v1/admin/tags/check")
        self.assertEqual(self.overview()["duplicates"], 1)
        self.assertEqual(self.call("POST", "/v1/admin/tags/merge", {"from": ["k8s"], "to": "Kubernetes"})[0], 200)
        self.assertEqual(self.overview()["duplicates"], 1)                       # 合并本身不重算
        self.assertEqual(self.call("GET", "/v1/admin/tags/check")[1]["duplicates"], [])
        self.assertEqual(self.overview()["duplicates"], 0)

    def test_limit_does_not_cut_the_count(self):
        data = self.call("GET", "/v1/admin/tags/check?limit=1")[1]
        self.assertEqual(len(data["singletons"]), 1)
        self.call("POST", "/v1/admin/tags/notdup", {"a": "k8s", "b": "Kubernetes"})
        self.put(5, ["单独一个"], captured_at=OLD)
        data = self.call("GET", "/v1/admin/tags/check?limit=1")[1]
        self.assertEqual(len(data["singletons"]), 1)                             # 列表截到 1 条
        self.assertEqual(self.overview()["singletons"], 2)                       # 记下的是全部

    def test_without_private_does_not_record(self):
        data = self.call("GET", "/v1/admin/tags/check", token="boss")[1]
        self.assertEqual([s["name"] for s in data["singletons"]], ["k8s"])     # 看不到私密文档：数出来的不是整个库的
        self.assertIsNone(self.overview())
        self.assertIsNone(self.store.meta_get("tags_checked_at"))
        self.assertEqual(self.call("GET", "/v1/admin/tags/check", token="writer")[0], 403)
        self.assertIsNone(self.overview())

    def test_record_check_shared(self):
        res = T.check(self.cfg, T.load_index(self.cfg, self.store, fresh=True))
        got = T.record_check(self.store, res)
        self.assertEqual(T.last_check(self.store), got)
        self.assertEqual((got["duplicates"], got["singletons"]), (1, 1))
        again = T.monthly_check(self.cfg, self.store, force=True)
        self.assertEqual(json.loads(self.store.meta_get("tags_check")), again)
