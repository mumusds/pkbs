"""T21：回顾（04 的 10.8；05 的 7.5）。现在的时间是固定的，结果要稳定。"""
import contextlib
import datetime as dt
import io
import sys
import time
from unittest import mock

from kb import __main__ as cli
from kb import review as R
from kb.pipeline import render_doc
from tests.support import KBCase
from tests.test_server import ServerCase

NOW = dt.datetime(2026, 12, 8, 12, 0).timestamp()          # 周二，2026-W50
DAY = 86400


class Lib:
    n = 0

    def put(self, title, *, days_ago, kind="web", tags=(), category="dev", privacy="external", status="archived", later=None,
            touched_days_ago=None, at=None):
        """放一篇：days_ago 天前存的（at 给了就用它），之后 touched_days_ago 天前动过（默认没动）。"""
        Lib.n += 1
        doc_id = f"{Lib.n:010x}"
        rel = f"{category}/d-{doc_id}.md"
        added = at if at is not None else NOW - days_ago * DAY
        if status == "archived":
            path = self.cfg.path("library") / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(render_doc({"id": doc_id, "title": title, "status": "active", "category": category, "privacy": privacy,
                                        "source_type": kind, "tags": list(tags)}, f"# {title}\n\n正文。\n"), encoding="utf-8")
            doc_path = str(path.relative_to(self.cfg.root))
        else:
            doc_path = None
        self.store.upsert(id=doc_id, source_key=f"https://example.com/{doc_id}" if kind in ("web", "repo") else f"file:/x/{doc_id}.md",
                          content_sha="", kind=kind, status=status, category=category, privacy=privacy, title=title, doc_path=doc_path)
        self.store.set_fields(doc_id, added_at=added, later=later,
                              updated_at=added if touched_days_ago is None else NOW - touched_days_ago * DAY)
        return doc_id

    def old_library(self, n=10):
        """n 篇半年多以前存的旧文档，没有标签。"""
        return [self.put(f"旧文档 {i}", days_ago=200 + i * 7, kind="md") for i in range(n)]

    def rv(self, **kw):
        return R.review(self.cfg, self.store, now=NOW, **kw)


class ReviewTest(Lib, KBCase):
    def test_added_numbers(self):
        self.put("网页一", days_ago=0.1, tags=["RAG", "评测"])
        self.put("网页二", days_ago=1, kind="html", tags=["RAG"])
        self.put("项目", days_ago=1.2, kind="repo", tags=["RAG", "Agent"])
        self.put("笔记", days_ago=3, kind="md", tags=["评测"])
        self.put("文本", days_ago=3.1, kind="txt")
        self.put("备忘", days_ago=6, kind="memo")
        self.put("网址：评测", days_ago=2, kind="link", category="_links", tags=["RAG", "主题"])
        self.put("更早的", days_ago=8, tags=["RAG"])
        self.put("没入库的", days_ago=1, status="review", tags=["RAG"])
        res = self.rv()
        a = res["added"]
        self.assertEqual((res["days"], res["from"], res["to"], res["empty"]), (7, NOW - 7 * DAY, NOW, False))
        self.assertEqual(a["total"], 7)
        self.assertEqual(a["by_kind"], [{"kind": "note", "count": 2}, {"kind": "web", "count": 2}, {"kind": "link", "count": 1},
                                        {"kind": "memo", "count": 1}, {"kind": "repo", "count": 1}])
        self.assertEqual(a["by_day"], [0, 1, 0, 0, 2, 1, 2, 1][1:])           # 6 天前 1、3 天前 2、前天 1（网址）、昨天 2、今天 1
        self.assertEqual(sum(a["by_day"]), a["total"])
        self.assertEqual(a["tags"], [{"name": "RAG", "count": 3}, {"name": "评测", "count": 2}, {"name": "Agent", "count": 1}])   # 网址文档的不算
        self.assertNotIn("pending", res)

    def test_top_five_tags_and_long_period_has_no_bars(self):
        for i, t in enumerate("abcdefg"):
            for _ in range(i + 1):
                self.put(f"{t}", days_ago=20, tags=[t])
        res = self.rv(days=30)
        self.assertEqual([t["name"] for t in res["added"]["tags"]], list("gfedc"))
        self.assertEqual(len(res["added"]["by_day"]), 30)
        self.assertNotIn("by_day", self.rv(days=60)["added"])

    def test_days_are_clamped(self):
        self.assertEqual((self.rv(days=0)["days"], self.rv(days=500)["days"], self.rv(days=-3)["days"]), (1, 90, 1))

    def test_later(self):
        a = self.put("最早的待看", days_ago=19.5, later=1)
        b = self.put("第二早", days_ago=12, later=1)
        for i in range(5):
            self.put(f"待看 {i}", days_ago=5 - i, later=1)
        self.put("这周看完的", days_ago=30, later=2, touched_days_ago=2)
        self.put("早就看完的", days_ago=30, later=2, touched_days_ago=20)
        draft = self.put("还没入库的待看", days_ago=25, later=1, status="failed")
        res = self.rv()["later"]
        self.assertEqual((res["unread"], res["done"]), (7, 1))
        self.assertEqual([r["id"] for r in res["oldest"]][:2], [a, b])
        self.assertEqual(len(res["oldest"]), 5)
        first = res["oldest"][0]
        self.assertEqual((first["title"], first["kind"], first["category"], first["days"], first["source"], first["added_at"]),
                         ("最早的待看", "web", "dev", 19, f"https://example.com/{a}", NOW - 19.5 * DAY))
        writer = self.rv(pending=True)                                         # 能提交的令牌看得到还没入库的
        self.assertEqual((writer["later"]["unread"], writer["later"]["oldest"][0]["id"]), (8, draft))

    def test_pending(self):
        self.put("待确认", days_ago=1, status="review")
        self.put("失败", days_ago=1, status="failed")
        self.put("失败二", days_ago=40, status="failed")
        self.put("敏感", days_ago=1, status="blocked_sensitive")
        self.put("私密草稿", days_ago=1, status="blocked_private", privacy="local")
        self.put("删掉的", days_ago=1, status="removed")
        self.assertEqual(self.rv(pending=True)["pending"], {"review": 1, "failed": 2, "held": 1})
        self.assertEqual(self.rv(pending=True, private=True)["pending"], {"review": 1, "failed": 2, "held": 2})

    def test_empty(self):
        self.old_library()
        res = self.rv()
        self.assertTrue(res["empty"])
        self.assertEqual((res["added"]["total"], res["added"]["by_kind"], res["added"]["tags"], res["added"]["by_day"]), (0, [], [], [0] * 7))
        self.assertEqual(len(res["resurfaced"]), 3)                           # 旧收藏照常给

    def test_private_documents_are_not_counted(self):
        self.old_library()
        self.put("私密新增", days_ago=1, privacy="local", tags=["机密"], later=1)
        secret_old = self.put("私密旧文档", days_ago=365, privacy="local", kind="md")
        res = self.rv()
        self.assertEqual((res["added"]["total"], res["added"]["tags"], res["later"]["unread"], res["later"]["oldest"]), (0, [], 0, []))
        for seed in map(str, range(30)):
            self.assertNotIn(secret_old, [r["id"] for r in self.rv(seed=seed)["resurfaced"]])
        res = self.rv(private=True)
        self.assertEqual((res["added"]["total"], res["added"]["tags"], res["later"]["unread"]), (1, [{"name": "机密", "count": 1}], 1))
        self.assertTrue(any(secret_old in [r["id"] for r in self.rv(private=True, seed=s)["resurfaced"]] for s in map(str, range(30))))

    def test_text_output(self):
        self.old_library()
        self.put("这周的一篇", days_ago=1, tags=["RAG"])
        self.put("放了很久", days_ago=19, later=1)
        out = R.format_text(self.rv(pending=True))
        lines = out.splitlines()
        self.assertEqual(lines[:4], ["最近 7 天（2026-12-01 到 2026-12-08）", "存入 1 篇：网页 1", "待看还没看 1 条，这段时间看完 0 条", "等你处理 0 条"])
        self.assertIn("常用标签：RAG 1", lines)
        self.assertIn("放得最久的待看：", lines)
        self.assertTrue(any(l.endswith("放了 19 天  放了很久") for l in lines))
        self.assertEqual(sum("为什么是它：" in l for l in lines), 3)


class ResurfaceTest(Lib, KBCase):
    def ids(self, **kw):
        return [r["id"] for r in self.rv(**kw)["resurfaced"]]

    def test_deterministic_and_seed_changes_the_batch(self):
        self.old_library(20)                                                  # 最早的 333 天：没有“去年这一周”的
        first = self.rv()["resurfaced"]
        self.assertEqual(len(first), 3)
        self.assertEqual(first, self.rv()["resurfaced"])
        self.assertEqual(set(first[0]), {"id", "title", "kind", "category", "added_at", "why", "trust"})
        batches = {tuple(self.ids(seed=str(s))) for s in range(1, 6)}
        self.assertGreater(len(batches | {tuple(r["id"] for r in first)}), 3)
        week = R.week_of(NOW)
        self.assertEqual(week, "2026-W50")
        want = sorted((r["id"] for r in self.store.list()), key=lambda i: R.order_key(i, week, "2"))[:3]
        self.assertEqual(self.ids(seed="2"), want)
        with mock.patch("kb.review.week_of", return_value="2026-W51"):        # 换了一周就是另一批
            self.assertNotEqual(self.ids(), [r["id"] for r in first])

    def test_fewer_than_ten_documents_gives_nothing(self):
        self.old_library(9)
        self.assertEqual(self.rv()["resurfaced"], [])
        self.put("第十篇", days_ago=1)
        self.assertEqual(len(self.rv()["resurfaced"]), 3)

    def test_shared_tags_come_first_with_reason(self):
        self.old_library(20)
        one = self.put("RAG 检索评测：我们踩过的五个坑", days_ago=208, kind="md", tags=["RAG", "评测", "别的"])
        self.put("RAG 评测到底该测什么", days_ago=1, tags=["评测", "rag"])
        self.put("不相干的新增", days_ago=2, tags=["显卡"])
        res = self.rv()["resurfaced"]
        self.assertEqual((res[0]["id"], res[0]["why"]), (one, "和这周存的《RAG 评测到底该测什么》同标签：RAG、评测"))
        self.assertRegex(res[1]["why"], r"^\d+ 个月前存的，之后没有动过$")
        self.assertEqual(self.rv(days=30)["resurfaced"][0]["why"], "和这 30 天存的《RAG 评测到底该测什么》同标签：RAG、评测")

    def test_several_additions_share_and_at_most_two(self):
        self.old_library(20)
        olds = {self.put(f"旧的 RAG {i}", days_ago=150 + i, kind="md", tags=["别的", "RAG", "评测"]) for i in range(4)}
        for i in range(6):
            self.put(f"新增 {i}", days_ago=i * 0.5 + 0.1, tags=["RAG"] + (["评测"] if i == 0 else []))
        res = self.rv()["resurfaced"]
        self.assertEqual([r["id"] in olds for r in res], [True, True, False])
        self.assertEqual(res[0]["why"], "和这周存的 6 篇同标签：RAG")

    def test_long_title_is_cut(self):
        self.old_library(10)
        self.put("旧", days_ago=120, kind="md", tags=["x"])
        self.put("一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十", days_ago=1, tags=["x"])
        self.assertEqual(self.rv()["resurfaced"][0]["why"], "和这周存的《一二三四五六七八九十一二三四五六七八九十一二三四…》同标签：x")

    def test_a_year_ago_this_week(self):
        self.old_library(20)
        year = self.put("去年这周", days_ago=0, at=dt.datetime(2025, 12, 10, 9).timestamp(), kind="md")
        two = self.put("前年这周", days_ago=0, at=dt.datetime(2024, 12, 5, 9).timestamp(), kind="md")
        self.put("去年但差了五天", days_ago=0, at=dt.datetime(2025, 12, 13, 9).timestamp(), kind="md")
        got = {}
        for seed in map(str, range(40)):
            for r in self.rv(seed=seed)["resurfaced"]:
                if "这一周" in r["why"]:
                    got[r["id"]] = r["why"]
            first = self.rv(seed=seed)["resurfaced"][0]
            self.assertIn(first["id"], (year, two))                           # 没有同标签的时候，这一种排最前，而且只取一篇
            self.assertNotIn("这一周", self.rv(seed=seed)["resurfaced"][1]["why"])
        self.assertEqual(got, {year: "一年前的这一周存的", two: "两年前的这一周存的"})

    def test_age_reason(self):
        self.old_library(9)
        self.put("动过的", days_ago=215, kind="md", touched_days_ago=100)
        with mock.patch("kb.review.RESURFACED", 20):
            why = {r["title"]: r["why"] for r in self.rv()["resurfaced"]}
        self.assertEqual((why["动过的"], why["旧文档 0"], why["旧文档 8"]), ("7 个月前存的", "6 个月前存的，之后没有动过", "8 个月前存的，之后没有动过"))

    def test_recent_and_quick_kinds_are_not_candidates(self):
        self.old_library(10)
        skip = [self.put("备忘", days_ago=300, kind="memo"), self.put("网址：x", days_ago=300, kind="link", category="_links"),
                self.put("清单", days_ago=300, kind="collection", category="_collections"), self.put("才 80 天", days_ago=80, kind="md"),
                self.put("没入库", days_ago=300, status="failed")]
        with mock.patch("kb.review.RESURFACED", 50):
            ids = self.ids()
        self.assertEqual(len(ids), 10)
        self.assertFalse(set(ids) & set(skip))

    def test_young_library_uses_thirty_days(self):
        for i in range(10):
            self.put(f"文档 {i}", days_ago=20 + i * 10, kind="md")           # 最早的 110 天：还不到 180 天
        with mock.patch("kb.review.RESURFACED", 50):
            titles = {r["title"] for r in self.rv()["resurfaced"]}
            self.assertEqual(titles, {f"文档 {i}" for i in range(2, 10)})    # 30 天以前的都算
            self.put("很早的一篇", days_ago=181, kind="md")
            titles = {r["title"] for r in self.rv()["resurfaced"]}
        self.assertEqual(titles, {"文档 8", "文档 9", "很早的一篇"})          # 库够老了：回到 90 天


class ReviewApiTest(Lib, ServerCase):
    def seed(self):
        for i in range(10):
            self.put(f"旧文档 {i}", days_ago=0, at=time.time() - (200 + i * 7) * DAY, kind="md")
        self.put("这周的", days_ago=0, at=time.time() - DAY, tags=["RAG"])
        self.put("私密的", days_ago=0, at=time.time() - DAY, privacy="local", later=1)
        self.put("待确认", days_ago=0, at=time.time() - DAY, status="review")
        self.put("八天前", days_ago=0, at=time.time() - 8 * DAY)

    def test_route(self):
        self.seed()
        code, res = self.call("GET", "/v1/review", token="reader")[:2]
        self.assertEqual((code, res["days"], res["added"]["total"], res["later"]["unread"], len(res["resurfaced"])), (200, 7, 1, 0, 3))
        self.assertNotIn("pending", res)
        code, res = self.call("GET", "/v1/review?days=30", token="writer")[:2]
        self.assertEqual((res["days"], res["added"]["total"], res["pending"]), (30, 2, {"review": 1, "failed": 0, "held": 0}))
        code, res = self.call("GET", "/v1/review?days=999&seed=123456789abc", token="admin")[:2]
        self.assertEqual((res["days"], res["later"]["unread"], res["added"]["total"]), (90, 1, 3))
        same = self.call("GET", "/v1/review?days=999&seed=12345678", token="admin")[1]      # seed 只认前 8 个字符
        self.assertEqual(res["resurfaced"], same["resurfaced"])
        self.assertEqual(self.call("GET", "/v1/review?days=abc", token="reader")[0], 400)
        self.assertEqual(self.call("GET", "/v1/review", token="")[0], 401)

    def test_me_counts_week_added(self):
        self.seed()
        self.assertEqual(self.call("GET", "/v1/me", token="reader")[1]["counts"]["week_added"], 1)
        self.assertEqual(self.call("GET", "/v1/me", token="admin")[1]["counts"]["week_added"], 2)

    def test_no_query_log(self):
        self.seed()
        log = self.cfg.path("state").parent / "queries.jsonl"
        before = log.read_text(encoding="utf-8") if log.exists() else ""
        self.call("GET", "/v1/review", token="admin")
        self.assertEqual(log.read_text(encoding="utf-8") if log.exists() else "", before)


class ReviewCliTest(Lib, KBCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.root / "kb.toml"), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main()
        return code, out.getvalue()

    def test_kb_review(self):
        for i in range(10):
            self.put(f"旧文档 {i}", days_ago=0, at=time.time() - (200 + i * 7) * DAY, kind="md")
        self.put("这周的", days_ago=0, at=time.time() - DAY, kind="repo", tags=["RAG"])
        self.put("待看的", days_ago=0, at=time.time() - 12.5 * DAY, later=1)
        code, out = self.run_cli("review")
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertRegex(lines[0], r"^最近 7 天（\d{4}-\d\d-\d\d 到 \d{4}-\d\d-\d\d）$")
        self.assertEqual(lines[1:4], ["存入 1 篇：开源 1", "待看还没看 1 条，这段时间看完 0 条", "等你处理 0 条"])
        self.assertTrue(any(l.endswith("放了 12 天  待看的") for l in lines))
        self.assertEqual(sum("为什么是它：" in l for l in lines), 3)
        code, out = self.run_cli("review", "--days", "30", "--json")
        import json
        res = json.loads(out)
        self.assertEqual((res["days"], res["added"]["total"], res["later"]["unread"]), (30, 2, 1))
