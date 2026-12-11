"""T66：批量去掉、批量合并的返回里带 `files`（动到哪些文档），网页分几次调接口时同一篇只算一次。规格：docs/10 的 T66。
网页上的多选（跨页记着、只看已选的、切标签页先问、一次最多 200 个）在 tests/test_e2e.py 的 AdminE2E.test_tags_pick。"""
from kb import tags as T
from tests.test_server import ServerCase
from tests.test_tags import TagCase
from tests.test_tags_manage import OLD


class FilesTest(ServerCase):
    put = TagCase.put

    def setUp(self):
        super().setUp()
        self.put(1, ["alpha", "beta", "gamma"], captured_at=OLD)
        self.put(2, ["alpha", "delta"], captured_at=OLD)
        self.put(3, ["omega"], captured_at=OLD)

    def post(self, path, body):
        code, data, _ = self.call("POST", "/v1/admin/tags/" + path, body, token="admin")
        self.assertEqual(code, 200, data)
        return data

    def test_remove_lists_files(self):
        a = self.post("remove", {"tags": ["alpha"], "dry_run": True})
        b = self.post("remove", {"tags": ["beta", "delta"], "dry_run": True})
        self.assertEqual((a["changed"], b["changed"]), (2, 2))
        self.assertEqual(len(a["files"]), 2)
        self.assertEqual(a["files"], sorted(a["files"]))
        self.assertTrue(all(f.endswith(".md") and not f.startswith("/") for f in a["files"]))
        self.assertEqual(len(set(a["files"]) | set(b["files"])), 2)              # 两次加起来是 4，其实只有两篇
        done = self.post("remove", {"tags": ["alpha"]})
        self.assertEqual(done["files"], a["files"])                               # 真做的时候也给
        self.assertNotIn("alpha", T.load_index(self.cfg, self.store, fresh=True).tags)

    def test_merge_lists_files(self):
        a = self.post("merge", {"from": ["beta"], "to": "alpha", "dry_run": True})
        b = self.post("merge", {"from": ["delta"], "to": "alpha", "dry_run": True})
        c = self.post("merge", {"from": ["gamma"], "to": "alpha", "dry_run": True})
        self.assertEqual([len(x["files"]) for x in (a, b, c)], [1, 1, 1])
        self.assertEqual(a["files"], c["files"])                                  # 同一篇
        self.assertEqual(len(set(a["files"]) | set(b["files"]) | set(c["files"])), 2)
