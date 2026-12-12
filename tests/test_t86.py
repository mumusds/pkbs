"""T86：分类改成“仅本地”之后，以前入库的文档也标成私密。规格：docs/10 的 T86。"""
from __future__ import annotations

import contextlib
import io
from unittest import mock

from kb import doctor, fix, manage
from kb import tags as tagmod
from kb.config import Config
from kb.pipeline import Options, process_source, read_frontmatter
from tests.support import KBCase
from tests.test_server import ServerCase


def make_local(cfg, name: str):
    """像改了 kb.toml 那样把一个分类改成“仅本地”：写进覆盖文件再重新读配置。"""
    cats = {n: {"description": c.get("description", "x"), "local_only": bool(c.get("local_only")) or n == name} for n, c in cfg.categories.items()}
    cfg.save_overlay({"categories": cats})
    return Config(cfg.file)


class SealTest(KBCase):
    def setUp(self):
        super().setUp()
        self.a = process_source(self.cfg, self.store, self.write("a.md", self.doc("开发笔记一")), Options(category="dev"))
        self.b = process_source(self.cfg, self.store, self.write("b.md", self.doc("开发笔记二", "另一段不一样的内容。")), Options(category="dev"))
        self.c = process_source(self.cfg, self.store, self.write("c.md", self.doc("读书笔记", "和上面两篇都不一样的内容。")), Options(category="reading"))
        self.assertEqual([x["status"] for x in (self.a, self.b, self.c)], ["archived"] * 3)

    def head(self, res) -> dict:
        return read_frontmatter(self.root / self.store.get(res["id"])["doc_path"])[0]

    def test_nothing_to_do_before_the_change(self):
        self.assertEqual(manage.unsealed(self.cfg, self.store), {})
        self.assertEqual(manage.seal_local_only(self.cfg, self.store), {})

    def test_seal_marks_both_sides_and_drops_ready_copies(self):
        ready = self.cfg.path("ready") / "dev" / (self.root / self.a["path"]).name
        ready.parent.mkdir(parents=True, exist_ok=True)
        ready.write_text("检索用的副本", encoding="utf-8")
        cfg = make_local(self.cfg, "dev")
        self.assertEqual(manage.unsealed(cfg, self.store), {"dev": 2})
        self.assertEqual(manage.seal_local_only(cfg, self.store), {"dev": 2})
        for res in (self.a, self.b):
            self.assertEqual((self.store.get(res["id"])["privacy"], self.head(res)["privacy"]), ("local", "local"))
        self.assertEqual((self.store.get(self.c["id"])["privacy"], self.head(self.c)["privacy"]), ("external", "external"))
        self.assertFalse(ready.exists())                                   # 普通检索目录里那份撤掉了
        self.assertEqual(tagmod.private_ids(cfg, self.store), {self.a["id"], self.b["id"]})
        self.assertEqual(manage.unsealed(cfg, self.store), {})
        self.assertEqual(manage.seal_local_only(cfg, self.store), {})       # 再来一遍没有可做的

    def test_only_limits_the_categories(self):
        cfg = make_local(make_local(self.cfg, "dev"), "reading")
        self.assertEqual(manage.seal_local_only(cfg, self.store, {"reading"}), {"reading": 1})
        self.assertEqual(manage.unsealed(cfg, self.store), {"dev": 2})

    def test_doctor_reports_one_line_per_category_and_fix_seals(self):
        cfg = make_local(self.cfg, "dev")
        issues, _ = fix.audit(cfg, self.store)
        self.assertEqual(sorted(i.kind for i in issues), ["local_only", "local_only"])
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_layers(cfg, rep, full=True)
        text = out.getvalue()
        self.assertEqual(text.count("里面有 2 篇还没有标成私密"), 1, text)
        self.assertIn("kb doctor --fix", text)
        done, left, _ = fix.fix_records(cfg, self.store)
        self.assertEqual((len(done), left), (2, []))
        self.assertEqual(manage.unsealed(cfg, self.store), {})
        self.assertEqual(self.head(self.a)["privacy"], "local")


class SettingsSealTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.d1 = self.upload("a.md", self.doc("开发笔记一"), category="dev")[1]["results"][0]
        self.d2 = self.upload("b.md", self.doc("读书笔记", "完全不同的一段内容。"), category="reading")[1]["results"][0]
        self.assertEqual((self.d1["status"], self.d2["status"]), ("archived", "archived"))

    def cats(self, **local):
        s = self.call("GET", "/v1/admin/settings")[1]
        return s, [{"name": c["name"], "description": c["description"], "local_only": local.get(c["name"], c["local_only"])} for c in s["categories"]]

    def test_turning_a_category_local_seals_its_docs(self):
        s, cats = self.cats(dev=True)
        self.assertEqual({c["name"]: c["open_docs"] for c in s["categories"] if c["open_docs"]}, {"dev": 1, "reading": 1})
        self.assertEqual(s["unsealed"], {})
        with mock.patch("kb.manage.reindex", return_value=True) as reindex, mock.patch.object(self.app, "schedule_sync") as sync:
            code, out, _ = self.call("PUT", "/v1/admin/settings", {"categories": cats})
        self.assertEqual((code, out["sealed"]), (200, {"dev": 1}), out)
        self.assertEqual((reindex.call_count, sync.call_count), (1, 1))
        self.assertEqual(self.store.get(self.d1["id"])["privacy"], "local")
        self.assertEqual(self.store.get(self.d2["id"])["privacy"], "external")
        self.assertEqual({c["name"]: c["open_docs"] for c in out["categories"] if c["open_docs"]}, {"reading": 1})
        from kb.server import new_token
        tok, sha = new_token()
        self.store.token_add("boss", sha, "admin", False)
        self.tokens["boss"] = tok
        code, got, _ = self.call("GET", "/v1/admin/items/" + self.d1["id"], token="boss")       # 没有私密权限的管理员看不到它了
        self.assertEqual(code, 403, got)

    def test_saving_without_a_change_seals_nothing(self):
        _, cats = self.cats()
        with mock.patch("kb.manage.reindex", return_value=True) as reindex:
            out = self.call("PUT", "/v1/admin/settings", {"categories": cats})[1]
        self.assertEqual((out["sealed"], reindex.call_count), ({}, 0))

    def test_seal_button_covers_changes_made_in_the_file(self):
        self.app.cfg = make_local(self.app.cfg, "reading")                   # 不经过网页改的
        s = self.call("GET", "/v1/admin/settings")[1]
        self.assertEqual(s["unsealed"], {"reading": 1})
        with mock.patch("kb.manage.reindex", return_value=True):
            out = self.call("PUT", "/v1/admin/settings", {"seal": True})[1]
        self.assertEqual((out["sealed"], out["unsealed"]), ({"reading": 1}, {}))
        self.assertEqual(self.store.get(self.d2["id"])["privacy"], "local")
