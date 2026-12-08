"""T9：分类建议队列。规格：docs/04-PIPELINE.md 6.8；docs/05-API.md 5.1。"""
import contextlib
import io
import json
import time
from unittest import mock

from kb import __main__ as cli
from kb import manage, pipeline, server
from kb import tags as T
from kb.pipeline import Options, process_source
from kb.search import KBError
from tests.test_server import ServerCase
from tests.test_tags import TagCase, note


def doc(n, trigger):
    return note(n, extra=trigger)


class SuggestMixin:
    def suggest(self, n, trigger="SUGGEST-CAT=ml", **kw):
        return process_source(self.cfg, self.store, self.write(f"s{n}.md", doc(n, trigger)), Options(**kw))

    def queue(self):
        return T.suggestions(self.store)


class CategorySuggestionTest(SuggestMixin, TagCase):
    def test_queued_not_applied(self):
        before = dict(self.cfg.categories)
        r = self.suggest(1, "SUGGEST-CAT=ml：机器学习相关的笔记和论文")
        self.assertEqual((r["status"], r["category"]), ("review", "_unsorted"))
        self.assertIn("模型建议新设分类 ml：机器学习相关的笔记和论文", "；".join(r["reasons"]))
        self.assertIn("模型建议新设分类 ml", self.store.get(r["id"])["reasons"])
        (q,) = self.queue()
        self.assertEqual((q["name"], q["description"], q["count"], q["ignored_count"], q["examples"], q["status"]),
                         ("ml", "机器学习相关的笔记和论文", 1, 0, [r["id"]], "open"))
        self.assertAlmostEqual(q["first_at"], time.time(), delta=30)
        self.assertEqual(q["first_at"], q["last_at"])
        self.assertEqual(dict(self.cfg.categories), before)                      # 建议永远不自动生效
        self.assertNotIn("ml", pipeline.read_frontmatter(self.root / self.store.get(r["id"])["doc_path"])[0].get("category"))

    def test_counts_accumulate(self):
        docs = [self.suggest(1), self.suggest(2, "SUGGEST-CAT=ML"), self.suggest(3, "SUGGEST-CAT=ml：后来给的说明")]
        (q,) = self.queue()
        self.assertEqual((q["name"], q["count"], q["examples"]), ("ml", 3, [d["id"] for d in docs]))
        self.assertEqual(q["description"], "测试建议")                            # 已有说明：不换成后来的
        self.assertGreaterEqual(q["last_at"], q["first_at"])

    def test_same_doc_counts_once(self):
        self.suggest(1)
        self.suggest(1, force=True)
        self.assertEqual(self.queue()[0]["count"], 1)

    def test_examples_keep_last_five(self):
        docs = [self.suggest(i) for i in range(1, 8)]
        (q,) = self.queue()
        self.assertEqual((q["count"], q["examples"]), (7, [d["id"] for d in docs[2:]]))

    def test_existing_category_ignored(self):
        r = self.suggest(1, "SUGGEST-CAT=dev")
        self.assertEqual(r["status"], "review")
        self.assertNotIn("建议新设分类", "；".join(r["reasons"]))
        self.assertEqual(self.queue(), [])

    def test_invalid_name_ignored(self):
        for i, name in enumerate(("_hidden", "a" * 32, "", "机器学习", "9lives", "x", "A/B"), start=1):
            r = self.suggest(i, f"SUGGEST-CAT={name}")
            self.assertEqual(r["status"], "review", name)
        self.assertEqual(self.queue(), [])
        for raw in ("ml", ["ml"], 5, {"name": None}, {"name": {"x": 1}}, {"name": "ml ops"}, None):   # 类型不对：当作没有
            self.assertIsNone(T.category_suggestion(self.cfg, raw, "_unsorted"), raw)
        self.assertEqual(T.category_suggestion(self.cfg, {"name": " ML-Ops ", "description": " 一句\n说明 "}, "_unsorted"), ("ml-ops", "一句 说明"))

    def test_unknown_category_counts_as_suggestion(self):
        r = self.suggest(1, "MODEL-CAT=Finance")
        self.assertEqual((r["status"], r["category"]), ("review", "_unsorted"))
        self.assertIn("分类未确定（模型给出：Finance）；模型建议新设分类 finance", "；".join(r["reasons"]))
        (q,) = self.queue()
        self.assertEqual((q["name"], q["description"], q["count"]), ("finance", "", 1))
        self.suggest(2, "SUGGEST-CAT=finance：理财和报税")
        self.assertEqual(self.queue()[0]["description"], "理财和报税")            # 说明为空时补上
        self.suggest(3, "MODEL-CAT=不是名字")
        self.assertEqual(len(self.queue()), 1)

    def test_not_recorded_when_user_gave_category(self):
        r = self.suggest(1, category="dev")
        self.assertEqual((r["status"], r["category"]), ("archived", "dev"))
        self.assertEqual(self.queue(), [])

    def test_not_recorded_on_dry_run(self):
        self.suggest(1, dry_run=True)
        self.assertEqual(self.queue(), [])

    def test_dismiss_hides(self):
        self.suggest(1)
        res = T.suggestion_act(self.store, "ML", "ignore")
        self.assertEqual(res, {"name": "ml", "status": "ignored", "message": "已忽略"})
        self.assertEqual(T.open_suggestions(self.store), 0)
        for i in range(2, 6):
            self.suggest(i)
        q = self.queue()[0]
        self.assertEqual((q["count"], q["ignored_count"], q["status"]), (5, 1, "ignored"))   # 又来了 4 次：还不显示
        self.suggest(6)
        q = self.queue()[0]
        self.assertEqual((q["count"], q["status"]), (6, "open"))                 # 忽略之后满 5 次：重新出现
        T.suggestion_act(self.store, "ml", "ignore")
        self.assertEqual(T.suggestion_act(self.store, "ml", "restore")["status"], "open")
        with self.assertRaises(KBError) as cm:
            T.suggestion_act(self.store, "nope", "ignore")
        self.assertEqual(cm.exception.code, 404)
        with self.assertRaises(KBError):
            T.suggestion_act(self.store, "ml", "accept")

    def test_at_most_fifty(self):
        now = time.time()
        items = [{"name": f"cat{i:02d}", "description": "", "count": 1, "ignored_count": 0, "first_at": now - 1000 + i,
                  "last_at": now - 1000 + i, "examples": ["x"], "status": "open"} for i in range(50)]
        self.store.meta_set("category_suggestions", json.dumps(items))
        self.suggest(1, "SUGGEST-CAT=newest")
        names = [q["name"] for q in self.queue()]
        self.assertEqual(len(names), 50)
        self.assertIn("newest", names)
        self.assertNotIn("cat00", names)                                         # 去掉最久没出现的

    def test_corrupt_queue_is_harmless(self):
        for junk in ("乱码{", '{"a": 1}', '[1, "x", {"count": 2}]'):
            self.store.meta_set("category_suggestions", junk)
            self.assertEqual(self.queue(), [])
            self.assertEqual(T.open_suggestions(self.store), 0)
        self.suggest(1)
        self.assertEqual(len(self.queue()), 1)

    def test_status_line(self):
        run = lambda: (out := io.StringIO(), contextlib.redirect_stdout(out).__enter__(),      # noqa: E731
                       cli.cmd_status(self.cfg, self.store, mock.Mock(status=None, limit=20)))[0].getvalue()
        import sys
        try:
            self.assertNotIn("分类建议", run())
            self.suggest(1)
            self.suggest(2, "SUGGEST-CAT=finance")
            text = run()
        finally:
            sys.stdout = sys.__stdout__
        self.assertIn("有 2 条分类建议", text)

    def test_prompt(self):
        self.assertIn("9. suggest_category", pipeline.ANALYZE_SYSTEM)
        self.assertIn("10. code_ranges", pipeline.ANALYZE_SYSTEM)
        self.assertIn('"suggest_category": null, "code_ranges": []}', pipeline.ANALYZE_SYSTEM)
        self.assertIn("不会自动生效", pipeline.ANALYZE_SYSTEM)


class SuggestionApiTest(SuggestMixin, ServerCase):
    URL = "/v1/admin/categories/suggestions"

    def test_api_suggestions(self):
        a, b = self.suggest(1, "SUGGEST-CAT=ml：机器学习"), self.suggest(2)
        self.suggest(3, "SUGGEST-CAT=finance")
        self.assertEqual(self.call("GET", self.URL, token="writer")[0], 403)
        code, data, _ = self.call("GET", self.URL)
        self.assertEqual(code, 200)
        self.assertEqual([s["name"] for s in data["suggestions"]], ["ml", "finance"])           # 按次数从多到少
        ml = data["suggestions"][0]
        self.assertEqual(sorted(ml), ["count", "description", "first_at", "ignored_count", "items", "last_at", "name", "status"])
        self.assertEqual((ml["count"], ml["description"], ml["status"], ml["ignored_count"]), (2, "机器学习", "open", 0))
        self.assertEqual(ml["items"], [{"id": d["id"], "title": self.store.get(d["id"])["title"], "status": "review"} for d in (a, b)])
        self.assertEqual(self.call("GET", "/v1/admin/overview")[1]["category_suggestions"], 2)

        self.assertEqual(self.call("POST", self.URL, {"name": "ml", "action": "ignore"}, token="writer")[0], 403)
        code, res, _ = self.call("POST", self.URL, {"name": "ml", "action": "ignore"})
        self.assertEqual((code, res), (200, {"name": "ml", "status": "ignored", "message": "已忽略"}))
        self.assertEqual([s["name"] for s in self.call("GET", self.URL)[1]["suggestions"]], ["finance"])
        self.assertEqual([s["name"] for s in self.call("GET", self.URL + "?status=ignored")[1]["suggestions"]], ["ml"])
        self.assertEqual(len(self.call("GET", self.URL + "?status=all")[1]["suggestions"]), 2)
        self.assertEqual(self.call("GET", "/v1/admin/overview")[1]["category_suggestions"], 1)
        self.assertEqual(self.call("POST", self.URL, {"name": "ml", "action": "restore"})[1]["message"], "已恢复")
        self.assertEqual(self.call("POST", self.URL, {"name": "nope", "action": "ignore"})[0], 404)
        got = self.call("POST", self.URL, {"name": "ml", "action": "accept"})
        self.assertEqual((got[0], got[1]["error"]), (400, "没有这个操作"))
        self.assertEqual(self.call("GET", self.URL + "?status=bad")[0], 400)

    def test_removed_examples_not_listed(self):
        a, b = self.suggest(1), self.suggest(2)
        manage.approve_item(self.cfg, self.store, a["id"], reject=True)
        items = self.call("GET", self.URL)[1]["suggestions"][0]["items"]
        self.assertEqual([i["id"] for i in items], [b["id"]])

    def test_accept_adds_category(self):
        docs = [self.suggest(i) for i in (1, 2)]
        self.suggest(3, "SUGGEST-CAT=finance")
        code, res, _ = self.call("PUT", "/v1/admin/settings", {"categories": [{"name": "ml", "description": ""}]})
        self.assertEqual(code, 400)                                              # 分类必须有说明
        self.assertEqual(len(self.queue()), 2)
        code, res, _ = self.call("PUT", "/v1/admin/settings", {"categories": [{"name": "ml", "description": "机器学习相关的笔记和论文"}]})
        self.assertEqual(code, 200, res)
        self.assertIn("ml", self.app.cfg.categories)
        self.assertEqual([q["name"] for q in self.queue()], ["finance"])         # 采纳了的那条去掉，别的还在
        for d in docs:
            self.assertEqual(self.store.get(d["id"])["status"], "review")        # 服务器不动文档
        code, res, _ = self.call("POST", f"/v1/admin/items/{docs[0]['id']}/approve", {"category": "ml"})
        self.assertEqual((code, res["status"]), (200, "archived"))
        row = self.store.get(docs[0]["id"])
        self.assertEqual((row["category"], row["doc_path"].split("/")[1]), ("ml", "ml"))
        r = process_source(self.app.cfg, self.store, self.write("later.md", doc(9, "SUGGEST-CAT=ml")), Options())
        self.assertEqual([q["name"] for q in self.queue()], ["finance"])         # 已经是分类了：不再进队列
        self.assertEqual(r["status"], "review")
