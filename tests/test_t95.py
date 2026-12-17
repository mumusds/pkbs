"""T95：第八轮审核之后的修复。规格：docs/10 的 T95。"""
from __future__ import annotations

import json
import re
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import config, evalset, mcp, quick, related, remind, review, search, server, stats
from kb.search import KBError
from tests.support import KBCase
from tests.test_find_tag import doc
from tests.test_server import ServerCase

REPO = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=TZ)            # 周四


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


class InstallHintTest(unittest.TestCase):
    """提示里的安装命令：按包名装、装进 kb 所在的那个 Python。"""

    def test_hint_names_this_python_and_the_package(self):
        self.assertEqual(config.pip_hint("vault"), f'{sys.executable} -m pip install "pkbs[vault]"')
        for rel, extra in (("kb/vault.py", "vault"), ("kb/convert.py", "pdf")):
            self.assertIn(f'-m pip install "pkbs[{extra}]"', read(rel), rel)
        self.assertIn('pip_hint("all")', read("kb/doctor.py"))
        for rel in ("kb/vault.py", "kb/convert.py", "kb/doctor.py"):
            self.assertNotIn('pip install ".[', read(rel), rel)

    def test_docs_do_not_send_package_users_to_the_source_tree(self):
        deploy = read("docs/DEPLOY.md")
        self.assertIn('pip download "pkbs[all]"', deploy)
        self.assertIn("扩展不在 PyPI 的安装包里", deploy)
        self.assertIn('pip install "pkbs[vault]"', read("extension/store/reviewer-notes.md"))


class ReleaseTest(unittest.TestCase):
    def test_sdist_carries_what_the_tests_look_at(self):
        manifest = read("MANIFEST.in")
        self.assertRegex(manifest, r"(?m)^include \.gitignore$")
        self.assertRegex(manifest, r"(?m)^graft \.github$")
        src = read("scripts/build_release.py")
        self.assertIn('".github/workflows/ci.yml"', src)
        self.assertIn("kb/__init__.py", src)                 # 打包时核对两处版本号

    def test_versions_agree(self):
        a = re.search(r'(?m)^version = "([^"]+)"', read("pyproject.toml")).group(1)
        b = re.search(r'(?m)^__version__ = "([^"]+)"', read("kb/__init__.py")).group(1)
        self.assertEqual(a, b)

    def test_release_attaches_the_extension(self):
        y = read(".github/workflows/publish.yml")
        self.assertIn("scripts/build_extension.py", y)
        self.assertIn("gh release upload", y)
        self.assertIn("kb --version", read(".github/workflows/ci.yml"))


class FilterAfterFetchTest(KBCase):
    """要来的那一批被备忘、旧文档占满时，多要几倍再筛。"""

    def find(self, ranking, **kw):
        asks = []

        def fake(cfg, mode, query, coll, n, flt, timeout, rerank=False):
            asks.append(n)
            return json.loads(json.dumps(ranking[:n]))
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), mock.patch("kb.search._qmd", fake):
            res = search.find(self.cfg, "续费", log=False, fallback=False, rescore=False, **kw)
        return [r["title"] for r in res["results"]], asks

    def row(self, i, title, **meta):
        return {"file": f"qmd://tech-kb/dev/{i}.md", "title": title, "score": 0.9, "metadata": {"id": i, "category": "dev", **meta}}

    def test_memos_in_front_do_not_hide_the_document(self):
        ranking = [self.row(f"memo{k:06d}", f"备忘 {k}", source_type="memo") for k in range(12)] + [self.row("doc0000001", "续费说明")]
        titles, asks = self.find(ranking, n=5)
        self.assertEqual(titles, ["续费说明"])
        self.assertEqual(asks, [5, 20])

    def test_old_documents_in_front_do_not_hide_the_new_one(self):
        today = time.strftime("%Y-%m-%d")
        ranking = [self.row(f"old{k:07d}", f"旧 {k}", captured_at="2020-01-01") for k in range(30)] \
            + [self.row("new0000001", "新的", captured_at=today)]
        titles, asks = self.find(ranking, n=5, days=7)
        self.assertEqual(titles, ["新的"])
        self.assertEqual(asks, [25, 100])

    def test_enough_in_the_first_batch_asks_once(self):
        ranking = [self.row(f"doc{k:07d}", f"文 {k}") for k in range(30)]
        titles, asks = self.find(ranking, n=5)
        self.assertEqual((len(titles), asks), (5, [5]))

    def test_all_filtered_falls_back_to_deep(self):
        ranking = [self.row(f"memo{k:06d}", f"备忘 {k}", source_type="memo") for k in range(3)]
        deep = []

        def fake_deep(cfg, q, coll, n, flt, rerank):
            deep.append(n)
            return [self.row("doc0000002", "语义找到的")]
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("kb.search._qmd", lambda *a, **k: json.loads(json.dumps(ranking))), mock.patch("kb.search._deep", fake_deep):
            res = search.find(self.cfg, "续费", log=False, fallback=True, rescore=False)
        self.assertEqual(([r["title"] for r in res["results"]], len(deep)), (["语义找到的"], 1))


class TagScopeTest(KBCase):
    def names(self, tag, **kw):
        sc = search.tag_scope(self.cfg, [tag], store=self.store, **kw)
        return {h["title"] for h in sc["docs"].values()}

    def test_case_sensitive_tag_skips_the_alias_table(self):
        self.cfg["tags"]["aliases"] = {"react": "React"}
        self.cfg["tags"]["case_sensitive"] = ["ReAct"]
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["React"])
        doc(self.cfg, "dev/b.md", "bbbbbb0001", "乙", ["ReAct"])
        self.assertEqual(self.names("ReAct"), {"乙"})
        self.assertEqual(self.names("react"), {"甲"})

    def test_canonical_name_and_alias_give_the_same_documents(self):
        self.cfg["tags"]["aliases"] = {"k8s": "Kubernetes", "kube": "Kubernetes"}
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["Kubernetes"])
        doc(self.cfg, "dev/b.md", "bbbbbb0001", "乙", ["k8s"])           # 文档上还是别名的写法
        for tag in ("k8s", "Kubernetes", "kube"):
            self.assertEqual(self.names(tag), {"甲", "乙"}, tag)

    def test_empty_tag_is_said_plainly(self):
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["待读"])
        for bad in ("#", '""', "-", "..."):
            with self.assertRaises(KBError, msg=bad) as cm:
                search.find(self.cfg, "", log=False, tag=bad)
            self.assertIn("标签是空的", str(cm.exception))

    def test_message_without_a_scope_has_no_hole(self):
        text = search.format_results({"results": [], "tag_docs": 5, "tag_names": [], "mode": "search", "query": "x"})
        self.assertFalse(text.startswith(" "), text)
        self.assertIn("没有找到", text)


class ReviewTest(KBCase):
    def put(self, i, title, days_ago, tags=(), later=None):
        doc(self.cfg, f"dev/{i}.md", i, title, list(tags), synced=False)
        self.store.upsert(id=i, source_key=f"https://example.com/{i}", content_sha="", kind="web", status="archived",
                          category="dev", privacy="external", title=title, doc_path=f"library/dev/{i}.md")
        at = time.time() - days_ago * 86400
        self.store.set_fields(i, added_at=at, updated_at=at, later=later)

    def test_done_counts_what_was_marked_read_in_the_period(self):
        self.put("aaaaaa0001", "一个月前存的待看", 30, later=1)
        self.put("bbbbbb0001", "早就读完、这周只动过别的", 40, later=2)
        self.store.patch("bbbbbb0001", title="早就读完、这周只动过别的")          # 更新时间变成现在
        self.store.meta_set("later_done", json.dumps({"bbbbbb0001": time.time() - 35 * 86400}))
        self.assertEqual(review.review(self.cfg, self.store, days=7)["later"]["done"], 0)
        self.store.set_later("aaaaaa0001", 2)
        self.assertEqual(self.store.get("aaaaaa0001")["later"], 2)
        self.assertEqual(review.review(self.cfg, self.store, days=7)["later"]["done"], 1)
        self.store.set_later("aaaaaa0001", 1)                                    # 又放回待看：记录也拿掉
        self.assertNotIn("aaaaaa0001", self.store.later_done())

    def test_cli_and_server_use_it(self):
        self.assertIn("store.set_later(", read("kb/__main__.py"))
        self.assertIn("self.store.set_later(", read("kb/server.py"))

    def test_young_library_does_not_resurface_what_was_just_added(self):
        for k in range(12):
            self.put(f"cccccc{k:04d}", f"文{k}", 41 + k, tags=[f"独{k}"])
        res = review.review(self.cfg, self.store, days=60)
        added = {f"文{k}" for k in range(12) if 41 + k <= 60}
        for r in res["resurfaced"]:
            self.assertNotIn(r["title"], added, r)


class RemindParseTest(unittest.TestCase):
    def due(self, text, now=NOW):
        p = remind.parse(text, now)
        return (datetime.fromtimestamp(p["due"], TZ).strftime("%Y-%m-%d %H:%M") if p["due"] else None), p["recur"], p["text"]

    def test_half_past_midnight(self):
        self.assertEqual(self.due("晚上12点半 看球"), ("2026-12-18 00:30", "", "看球"))
        self.assertEqual(self.due("今晚12点半 看球"), ("2026-12-18 00:30", "", "看球"))
        self.assertIsNone(self.due("24:30 x")[0])

    def test_end_of_month_every_month(self):
        for text in ("每月底 对账", "每个月底 对账", "每月月底 对账", "每月末 对账"):
            self.assertEqual(self.due(text), ("2026-12-31 09:00", "monthly:31", "对账"), text)

    def test_hours_and_a_half(self):
        for text, want in (("一个半小时后 关火", "11:30"), ("2个半小时后 关火", "12:30"), ("1.5小时后 关火", "11:30"),
                           ("1小时30分钟后 关火", "11:30"), ("半小时后 关火", "10:30"), ("3小时后 关火", "13:00")):
            self.assertEqual(self.due(text), ("2026-12-17 " + want, "", "关火"), text)

    def test_several_weekdays_are_refused_not_guessed(self):
        for text in ("每周一三五 跑步", "周三到周五 出差", "周一到周五9点 打卡"):
            p = remind.parse(text, NOW)
            self.assertEqual((p["due"], p["text"]), (None, text))
            self.assertTrue(p["unclear"], text)
        self.assertEqual(self.due("每周一一起跑步")[1:], ("weekly", "一起跑步"))
        self.assertEqual(remind.parse("每周五 9点 周会", NOW)["unclear"], "")

    def test_day_the_month_does_not_have_means_next_month(self):
        self.assertEqual(self.due("30号 交房租", datetime(2027, 2, 28, 10, 0, tzinfo=TZ))[0], "2027-03-30 09:00")

    def test_sharp_and_oclock_are_eaten(self):
        self.assertEqual(self.due("明天8点整 开会"), ("2026-12-18 08:00", "", "开会"))
        self.assertEqual(self.due("明天9点钟 开会"), ("2026-12-18 09:00", "", "开会"))
        self.assertEqual(self.due("2个钟头后 关火"), ("2026-12-17 12:00", "", "关火"))


class RemindStoreTest(KBCase):
    def test_unclear_text_is_refused_unless_a_time_is_given(self):
        with self.assertRaises(KBError) as cm:
            remind.create(self.store, "每周一三五 跑步")
        self.assertIn("一个星期几", str(cm.exception))
        r = remind.create(self.store, "每周一三五 跑步", due=time.time() + 3600)
        self.assertEqual(r["text"], "每周一三五 跑步")

    def test_feb_29_with_a_leading_zero(self):
        self.assertEqual(remind.create(self.store, "每年02月29日 生日", tz=TZ)["recur"], "yearly:29")

    def test_snoozing_a_repeating_reminder_keeps_its_clock(self):
        r = remind.create(self.store, "每天 9点 吃药", tz=TZ)
        base = time.time() - 4 * 3600                       # 这一期是 4 小时前到的
        self.store.reminder_update(r["id"], due_at=base)
        remind.act(self.store, r["id"], "snooze", minutes=60, tz=TZ)
        remind.act(self.store, r["id"], "snooze", minutes=120, tz=TZ)        # 再推一次：原定的时间不变
        nxt = remind.act(self.store, r["id"], "done", tz=TZ)["due_at"]
        self.assertAlmostEqual(nxt, base + 86400, delta=1)
        self.assertEqual(json.loads(self.store.meta_get("remind_base")), {})
        nxt2 = remind.act(self.store, r["id"], "done", tz=TZ)["due_at"]       # 没推迟过的照旧
        self.assertAlmostEqual(nxt2, base + 2 * 86400, delta=1)

    def test_editing_the_time_makes_it_the_new_clock(self):
        r = remind.create(self.store, "每天 9点 吃药", tz=TZ)
        self.store.reminder_update(r["id"], due_at=time.time() - 3600)
        remind.act(self.store, r["id"], "snooze", minutes=60, tz=TZ)
        new = time.time() + 7200
        remind.act(self.store, r["id"], "edit", due=new, tz=TZ)
        self.assertAlmostEqual(remind.act(self.store, r["id"], "done", tz=TZ)["due_at"], new + 86400, delta=1)


class McpBoolTest(unittest.TestCase):
    def test_string_false_is_false(self):
        self.assertFalse(mcp._bool({"private": "false"}, "private"))
        self.assertFalse(mcp._bool({}, "private"))
        self.assertTrue(mcp._bool({"private": True}, "private"))
        self.assertTrue(mcp._bool({"private": "True"}, "private"))
        for bad in (1, "yes", [True]):
            with self.assertRaises(KBError):
                mcp._bool({"private": bad}, "private")
        self.assertNotIn("bool(a.get(", read("kb/mcp.py"))


class SmallThingsTest(KBCase):
    def test_stats_title_for_everything(self):
        s = {"days": 0, "searches": 0, "reads": 0}
        self.assertEqual(stats.format_stats(s), "没有查询记录。")
        self.assertIn("全部记录", read("kb/stats.py"))

    def test_stats_survive_rows_of_the_wrong_shape(self):
        log = stats.log_file(self.cfg)
        log.parent.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        rows = [{"ts": ts, "query": "好的一行", "hits": ["aaaaaa0001"]}, {"ts": ts, "query": "x", "hits": 5},
                {"ts": ts, "query": "y", "hits": [{"id": 1}]}, {"ts": ts, "read": ["a"]}, {"ts": ts, "query": "z", "device": ["a"]}]
        log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        got = list(stats.records(self.cfg, 30))
        self.assertEqual([r["query"] for r in got], ["好的一行", "x", "y"])
        self.assertEqual([r["hits"] for r in got], [["aaaaaa0001"], [], []])
        stats.format_stats(stats.compute(self.cfg, self.store, 30))

    def test_read_takes_an_upper_case_id(self):
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "甲", ["待读"])
        self.store.upsert(id="aaaaaa0001", source_key="https://example.com/a", content_sha="", kind="web", status="archived",
                          category="dev", privacy="external", title="甲", doc_path="library/dev/a.md")
        got = []
        for ref in ("aaaaaa0001", "AAAAAA0001"):             # 大写和小写走到同一篇
            try:
                got.append(json.dumps(search.read(self.cfg, self.store, ref), ensure_ascii=False, sort_keys=True))
            except KBError as e:
                got.append(str(e))
        self.assertEqual(got[0], got[1])
        self.assertNotIn("找不到文档", got[1])

    def test_eval_add_says_why(self):
        self.store.upsert(id="aaaaaa0001", source_key="https://example.com/a", content_sha="", kind="web", status="review",
                          category="dev", privacy="external", title="甲", doc_path=None)
        with self.assertRaises(KBError) as cm:
            evalset.add(self.cfg, self.store, "问题", ["aaaaaa0001"])
        self.assertIn("还没有入库", str(cm.exception))

    def test_related_marks_private_from_the_state_db(self):
        for i, t in (("aaaaaa0001", "甲"), ("bbbbbb0001", "乙")):
            doc(self.cfg, f"dev/{i}.md", i, t, ["RAG", "向量检索", "重排"], synced=False)
            self.store.upsert(id=i, source_key=f"https://example.com/{i}", content_sha="", kind="web", status="archived",
                              category="dev", privacy="local" if t == "乙" else "external", title=t, doc_path=f"library/dev/{i}.md")
        got = related.related(self.cfg, self.store, "aaaaaa0001", private=True)
        self.assertEqual([(r["title"], r["private"]) for r in got], [("乙", True)])
        self.assertEqual(related.related(self.cfg, self.store, "aaaaaa0001", private=False), [])

    def test_memo_tags_take_a_full_width_comma(self):
        self.assertIn('re.split(r"[,，]", args.tags or "")', read("kb/__main__.py"))


class ServerTest(ServerCase):
    def setUp(self):
        super().setUp()
        tok, sha = server.new_token()
        self.store.token_add("owner", sha, "write", True)
        self.tokens["owner"] = tok

    def test_review_can_be_told_to_leave_private_out(self):
        seen = []
        with mock.patch("kb.review.review", side_effect=lambda cfg, store, **kw: seen.append(kw["private"]) or {}):
            for query, token, code in (("", "owner", 200), ("?private=0", "owner", 200), ("?private=1", "owner", 200),
                                       ("?private=0", "writer", 200), ("?private=1", "writer", 403)):
                self.assertEqual(self.call("GET", "/v1/review" + query, token=token)[0], code, (query, token))
        self.assertEqual(seen, [True, False, True, False])
        self.assertIn('"private": int(bool(args.private))', read("kb/__main__.py"))

    def test_find_private_false_as_text_is_not_private(self):
        seen = []
        with mock.patch("kb.search.find", side_effect=lambda cfg, q, **kw: seen.append(kw.get("private")) or {"results": []}):
            self.assertEqual(self.call("POST", "/v1/find", {"query": "x", "private": "false"}, token="owner")[0], 200)
            self.assertEqual(self.call("POST", "/v1/find", {"query": "x", "private": True}, token="owner")[0], 200)
        self.assertEqual(seen, [False, True])

    def test_import_preview_does_not_count_private_for_a_token_without_it(self):
        url = "https://example.com/secret-page"
        self.store.upsert(id="aaaaaa0001", source_key=url, content_sha="", kind="web", status="archived",
                          category="dev", privacy="local", title="私密的", doc_path=None)
        self.assertEqual(quick.known_urls(self.store, self.cfg, [url]), 1)
        self.assertEqual(self.call("POST", "/v1/import/preview", {"urls": [url]}, token="writer")[1]["known"], 0)
        self.assertEqual(self.call("POST", "/v1/import/preview", {"urls": [url]}, token="owner")[1]["known"], 1)

    def test_gone_document_still_serves_its_images_to_a_reader(self):
        src = read("kb/server.py")
        self.assertIn('r["status"] not in ("archived", "gone")):\n            raise KBError("没有这篇文档", 404)', src)


class ApiDocTest(unittest.TestCase):
    def test_api_doc_matches_the_code(self):
        api = read("docs/05-API.md")
        self.assertNotIn("GET /v1/admin/tags`、", api)
        self.assertNotIn("/srv/kb/.kb/uploads/laptop/5d41402a/a.md", api)
        self.assertIn("每一次 `tools/call` 各算一次", api)
        self.assertIn("`WRITE_CMDS` 里的 11 个", api)
        self.assertEqual(len(cli.WRITE_CMDS), 11)
        self.assertNotIn("trash", cli.WRITE_CMDS)
