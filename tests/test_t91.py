"""T91：第七轮审核之后的修复。"""
from __future__ import annotations

import importlib.util
import json
import os
import socket
import sqlite3
import time
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

from kb import backup, doctor, manage, qmdd, remind, search, trash
from kb.config import Config, ConfigError
from kb.pipeline import Options, process_source, read_frontmatter, slugify
from tests.support import TOML, KBCase

REPO = Path(__file__).resolve().parent.parent


def load_enrich():
    spec = importlib.util.spec_from_file_location("enrich_t91", REPO / "kb" / "templates" / "tools" / "enrich_md_for_rag.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ConfigTest(KBCase):
    def conf(self, extra: str = "", tail: str = "") -> Config:
        (self.root / "kb.toml").write_text(TOML.format(url=self.llm.url, extra=extra) + tail, encoding="utf-8")
        return Config(self.root / "kb.toml")

    def test_privacy_rules_must_be_tables(self):
        with self.assertRaises(ConfigError) as cm:
            self.conf('[privacy]\nrules = ["*/private/*"]\n')
        self.assertIn("rules 的第 1 项", str(cm.exception))
        self.conf('[privacy]\nrules = [{ glob = "*/private/*" }, { domain = "wiki.example.com" }]\n')

    def test_category_names_must_work_as_folders(self):
        for bad in ('"a/b"', '".hid"', '"a:b"'):
            with self.assertRaises(ConfigError, msg=bad):
                self.conf(tail=f'[categories.{bad}]\ndescription = "x"\n')
        cfg = self.conf(tail='[categories."读书 Notes"]\ndescription = "老库里的中文、大写名字照样能用"\n')
        self.assertIn("读书 Notes", cfg.categories)
        with self.assertRaises(ConfigError) as cm:
            self.conf(tail='[categories.Dev]\ndescription = "x"\n')
        self.assertIn("只差大小写", str(cm.exception))

    def test_paths_must_stay_inside_the_root(self):
        with self.assertRaises(ConfigError) as cm:
            self.conf('[paths]\nlibrary = "../outside"\n')
        self.assertIn("知识库目录外面", str(cm.exception))

    def test_overlay_cannot_loosen_local_only(self):
        self.cfg.overlay_file.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.overlay_file.write_text(json.dumps({"categories": {"personal": {"local_only": False}, "dev": "坏的一项"}}),
                                         encoding="utf-8")
        cfg = Config(self.root / "kb.toml")
        self.assertTrue(cfg.local_only("personal"))
        self.assertIn("dev", cfg.categories)

    def test_string_settings_are_type_checked(self):
        with self.assertRaises(ConfigError) as cm:
            self.conf('[backup]\ndir = 3\n')
        self.assertIn("带引号的文字", str(cm.exception))

    def test_doctor_names_unknown_settings(self):
        cfg = self.conf('[pipline]\nx = 1\n', tail='[categories.work]\ndescription = "工作"\nlocal-only = true\n')
        self.assertEqual(cfg.unknown, ["[pipline]", "[categories.work] 的 local-only"])
        src = (REPO / "kb" / "doctor.py").read_text(encoding="utf-8")
        self.assertIn("cfg.unknown", src)
        self.assertTrue(hasattr(doctor, "run"))
        self.assertEqual(self.cfg.unknown, [])

    def test_kb_config_expands_home(self):
        from kb import config
        with unittest.mock.patch.dict(os.environ, {"KB_CONFIG": "~/kb.toml", "HOME": str(self.root)}):
            self.assertEqual(config.find_config(None).file.resolve(), (self.root / "kb.toml").resolve())


class Lib:
    def add(self, name="a.md", title="venv 用法", extra="", **opts):
        res = process_source(self.cfg, self.store, self.write(name, self.doc(title, extra)), Options(**opts))
        return res["id"], res["status"]


class TrashTest(Lib, KBCase):
    def test_restore_into_a_local_only_category_is_private(self):
        iid, status = self.add()
        self.assertEqual(status, "archived")
        self.assertEqual(self.store.get(iid)["privacy"], "external")
        manage.remove_item(self.cfg, self.store, iid)
        toml = (self.root / "kb.toml").read_text(encoding="utf-8")
        (self.root / "kb.toml").write_text(toml.replace('description = "编程"', 'description = "编程"\nlocal_only = true'), encoding="utf-8")
        cfg = Config(self.root / "kb.toml")
        self.assertTrue(cfg.local_only("dev"))
        res = trash.restore(cfg, self.store, iid)
        self.assertEqual(self.store.get(iid)["privacy"], "local")
        self.assertEqual(read_frontmatter(self.root / res["doc_path"])[0].get("privacy"), "local")

    def test_half_done_restore_does_not_leave_a_second_copy(self):
        iid, _ = self.add()
        row = self.store.get(iid)
        doc = self.root / row["doc_path"]
        manage.remove_item(self.cfg, self.store, iid)
        d = self.cfg.path("state").parent / "trash" / iid
        doc.parent.mkdir(parents=True, exist_ok=True)
        doc.write_text((d / "doc.md").read_text(encoding="utf-8").replace('status: "active"', 'status: "draft"'), encoding="utf-8")
        res = trash.restore(self.cfg, self.store, iid)
        self.assertEqual(res["doc_path"], row["doc_path"])
        self.assertEqual([p.name for p in doc.parent.glob("*restored*")], [])

    def test_later_zero_is_stored_as_null(self):
        iid, _ = self.add()
        manage.remove_item(self.cfg, self.store, iid)
        trash.restore(self.cfg, self.store, iid)
        self.assertIsNone(self.store.get(iid)["later"])


class ApproveTest(Lib, KBCase):
    def test_only_the_head_is_rewritten(self):
        body = "```yaml\nprivacy: public\nstatus: old\nreview_reasons: 正文里的一行\n```"
        iid, status = self.add(title="拿不准的一篇", extra="拿不准\n\n" + body)
        self.assertEqual(status, "review")
        src = self.root / self.store.get(iid)["doc_path"]
        text = src.read_text(encoding="utf-8")
        head, _, tail = text.partition("\n---\n")
        head = "\n".join(line for line in head.split("\n") if not line.startswith(("privacy:", "review_reasons:")))
        src.write_text(head + "\n---\n" + tail, encoding="utf-8")
        res = manage.approve_item(self.cfg, self.store, iid, category="dev")
        out = (self.root / res["path"]).read_text(encoding="utf-8")
        for line in ("privacy: public", "status: old", "review_reasons: 正文里的一行"):
            self.assertIn(line, out.partition("\n---\n")[2])
        meta = read_frontmatter(self.root / res["path"])[0]
        self.assertEqual((meta["status"], meta["category"], meta["privacy"]), ("active", "dev", "external"))


class PipelineTest(Lib, KBCase):
    def test_slug_fits_in_a_file_name(self):
        s = slugify("𝓐" * 80)
        self.assertLessEqual(len(s.encode("utf-8")), 180)
        self.assertEqual(slugify("ガイト"), slugify("ガイト"))
        self.assertEqual(slugify("///"), "doc")

    def test_captured_at_survives_a_re_import(self):
        iid, _ = self.add()
        doc = self.root / self.store.get(iid)["doc_path"]
        text = doc.read_text(encoding="utf-8")
        old = read_frontmatter(doc)[0]["captured_at"]
        doc.write_text(text.replace(f'captured_at: "{old}"', 'captured_at: "2020-01-02"'), encoding="utf-8")
        process_source(self.cfg, self.store, str(self.inbox / "a.md"), Options(force=True))
        self.assertEqual(read_frontmatter(self.root / self.store.get(iid)["doc_path"])[0]["captured_at"], "2020-01-02")


class StoreAndSearchTest(Lib, KBCase):
    def test_by_added_pages_in_order(self):
        ids = [self.add(f"{i}.md", f"venv 第 {i} 篇", extra=f"第 {i} 篇独有的一句话。" * 5)[0] for i in range(3)]
        for n, iid in enumerate(ids):
            self.store._db.execute("UPDATE items SET added_at = ? WHERE id = ?", (1000 + n, iid))
        self.store._db.commit()
        self.assertEqual([r["id"] for r in self.store.by_added(batch=2)], ids[::-1])
        self.assertEqual([r["id"] for r in self.store.by_added(newest_first=False, batch=1)], ids)
        self.store.set_fields(ids[1], later=1)
        self.assertEqual([r["id"] for r in self.store.by_added(later_only=True)], [ids[1]])

    def test_failed_fallback_is_said(self):
        text = search.format_results({"results": [], "mode": "search", "fallback_error": "qmd 超时"})
        self.assertIn("语义检索没有跑成（qmd 超时）", text)
        self.assertNotIn("都试过了", text)

    def test_collection_page_hides_what_became_private(self):
        from kb import linklist
        a, _ = self.add("a.md", "venv 甲")
        b, _ = self.add("b.md", "venv 乙", extra="乙篇独有的一段话。" * 6)
        for iid, url in ((a, "https://example.com/a"), (b, "https://example.com/b")):
            self.store._db.execute("UPDATE items SET source_key = ? WHERE id = ?", (linklist.source_key(url), iid))
        self.store._db.commit()
        page = self.cfg.path("library") / "_collections" / "list-abcdef.md"
        page.parent.mkdir(parents=True)
        page.write_text('---\nid: "abcdef0123"\n---\n# 收藏清单：测试\n\n'
                        "- [甲的标题](https://example.com/a) — dev · 已入库 · `qmd://kb/dev/a.md`\n"
                        "- [乙的标题](https://example.com/b) — dev · 已入库 · `qmd://kb/dev/b.md`\n"
                        "- [没处理的](https://example.com/c) — 未处理\n", encoding="utf-8")
        self.assertEqual(manage.scrub_collections(self.cfg, self.store), 0)
        self.store.patch(a, privacy="local")
        manage.remove_item(self.cfg, self.store, b)
        self.assertEqual(manage.scrub_collections(self.cfg, self.store), 1)
        text = page.read_text(encoding="utf-8")
        self.assertNotIn("甲的标题", text)
        self.assertNotIn("example.com/a", text)
        self.assertIn("- （私密条目，不在此列出）— 已入库", text)
        self.assertIn("- [乙的标题](https://example.com/b) — 已删除", text)
        self.assertIn("- [没处理的](https://example.com/c) — 未处理", text)
        self.assertEqual(manage.scrub_collections(self.cfg, self.store), 0)


class BackupTest(KBCase):
    def test_queue_in_the_snapshot_is_settled(self):
        snap = self.root / "snap.sqlite"
        db = sqlite3.connect(snap)
        db.execute("CREATE TABLE queue (id INTEGER PRIMARY KEY, status TEXT, finished_at REAL, result TEXT)")
        db.executemany("INSERT INTO queue (status) VALUES (?)", [("queued",), ("running",), ("done",)])
        db.commit()
        db.close()
        backup._settle_queue(snap)
        db = sqlite3.connect(snap)
        rows = db.execute("SELECT status, result FROM queue ORDER BY id").fetchall()
        db.close()
        self.assertEqual([r[0] for r in rows], ["failed", "failed", "done"])
        self.assertIn("还没做完", rows[0][1])
        backup._settle_queue(self.root / "不是数据库.txt")

    def test_waiting_uploads_are_counted(self):
        class S:
            def list(self, st):
                up = (self_.cfg.path("state").parent / "uploads").as_posix()
                return {"failed": [{"source_key": f"file:{up}/a.pdf"}, {"source_key": "file:/elsewhere/b.pdf"}],
                        "blocked_private": [{"source_key": f"file:{up}/c.pdf"}, {"source_key": None}]}[st]
        self_ = self
        self.assertEqual(backup._waiting_uploads(self.cfg, S()), 2)

    def test_restore_keeps_permissions_and_old_packs_go_by_time(self):
        src = (REPO / "kb" / "backup.py").read_text(encoding="utf-8")
        self.assertIn("st_mtime", src)
        self.assertIn("_settle_queue(", src.split("def _settle_queue", 1)[1])


class LockAndProcessTest(KBCase):
    def test_lock_waits_on_the_monotonic_clock(self):
        src = (REPO / "kb" / "manage.py").read_text(encoding="utf-8")
        self.assertIn("time.monotonic()", src)
        self.assertNotIn("except OSError:\n            time.sleep", src)

    def test_alive_never_signals_on_windows(self):
        with unittest.mock.patch.object(qmdd.os, "name", "nt"), unittest.mock.patch.object(qmdd.os, "kill") as kill:
            self.assertTrue(qmdd._alive(4321))
            kill.assert_not_called()
        self.assertFalse(qmdd._alive(2 ** 22 + 12345))

    def test_server_listens_on_ipv6(self):
        from kb import server
        if not socket.has_ipv6:
            self.skipTest("这台机器没有 IPv6")
        try:
            probe = socket.socket(socket.AF_INET6)
            probe.bind(("::1", 0))
            probe.close()
        except OSError:
            self.skipTest("这台机器没有 ::1")
        src = (REPO / "kb" / "server.py").read_text(encoding="utf-8")
        self.assertIn("AF_INET6", src)
        self.assertTrue(issubclass(server.Server, object))


class RemindTest(unittest.TestCase):
    def setUp(self):
        self.old = os.environ.get("TZ")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.old
        time.tzset()

    def test_local_wall_clock_crosses_dst(self):
        os.environ["TZ"] = "America/New_York"
        time.tzset()
        now = datetime(2026, 12, 14, 10, 0)
        got = remind.parse("2027-07-01 9点 交报告", now)
        self.assertEqual(datetime.fromtimestamp(got["due"]).strftime("%Y-%m-%d %H:%M"), "2027-07-01 09:00")
        due = datetime(2027, 3, 13, 9, 0).timestamp()          # 3 月 14 日凌晨换夏令时
        nxt = remind.next_due(due, "daily", after=due)
        self.assertEqual(datetime.fromtimestamp(nxt).strftime("%m-%d %H:%M"), "03-14 09:00")

    def test_named_zone_is_used_when_known(self):
        try:
            import zoneinfo
            zoneinfo.ZoneInfo("Europe/Berlin")
        except Exception:
            self.skipTest("这台机器没有时区库")
        tz = remind.client_tz(-60, "Europe/Berlin")
        self.assertEqual(getattr(tz, "key", ""), "Europe/Berlin")
        due = datetime(2027, 3, 27, 9, 0, tzinfo=tz).timestamp()     # 3 月 28 日换夏令时
        nxt = remind.next_due(due, "daily", after=due, tz=tz)
        self.assertEqual(datetime.fromtimestamp(nxt, tz).strftime("%m-%d %H:%M"), "03-28 09:00")

    def test_bad_zone_name_falls_back_to_the_offset(self):
        for name in ("No/Such_Zone", "../../etc/passwd", "a" * 80, 5):
            tz = remind.client_tz(-480, name)
            self.assertEqual(tz.utcoffset(None).total_seconds(), 8 * 3600, name)
        self.assertIsNone(remind.client_tz(None, ""))


class EnrichTest(unittest.TestCase):
    def test_hand_placed_file_in_a_local_only_folder_is_private(self):
        mod = load_enrich()
        mod.LOCAL_DIRS.update({"personal"})
        self.assertTrue(mod.is_private("# 手放的\n\n正文", "personal/a.md"))
        self.assertFalse(mod.is_private("# 手放的\n\n正文", "dev/a.md"))
        self.assertFalse(mod.is_private('---\nprivacy: "external"\n---\n正文', "personal/a.md"))
        self.assertTrue(mod.is_private('---\nprivacy: "local"\n---\n正文', "dev/a.md"))

    def test_sync_passes_the_folders_and_web_sends_the_zone(self):
        cli = (REPO / "kb" / "__main__.py").read_text(encoding="utf-8")
        self.assertIn('"--local-only-dirs"', cli)
        self.assertIn("scrub_collections(cfg, store)", cli)
        web = (REPO / "kb" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertGreaterEqual(web.count("tz: TZ_NAME"), 3)


class TagIndexTest(KBCase):
    def test_hand_placed_file_counts_as_private(self):
        from kb import tags as tagmod
        d = self.cfg.path("library") / "personal"
        d.mkdir(parents=True)
        (d / "hand.md").write_text('---\nid: "hand000001"\ntitle: "手放的"\ntags: ["家事"]\n---\n正文\n', encoding="utf-8")
        d2 = self.cfg.path("library") / "dev"
        d2.mkdir(parents=True)
        (d2 / "pub.md").write_text('---\nid: "pub0000001"\ntitle: "公开的"\ntags: ["编程"]\n---\n正文\n', encoding="utf-8")
        heads = tagmod.head_index(self.cfg, self.store, fresh=True)
        self.assertEqual(heads["hand000001"].get("privacy"), "local")
        self.assertNotEqual(heads["pub0000001"].get("privacy"), "local")
        self.assertIn("hand000001", tagmod.private_ids(self.cfg, self.store))


if __name__ == "__main__":
    unittest.main()
