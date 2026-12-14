"""T80：文件和状态库对得上；备份和长任务不挡路。规格：docs/10 的 T80。"""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import threading
import unittest
from pathlib import Path
from unittest import mock

from kb import backup, fix, manage, pipeline, quick, search
from kb import tags as tagmod
from kb.pipeline import Options, process_source, read_frontmatter, update_frontmatter, write_atomic
from kb.search import KBError
from tests.support import VALID_ID, KBCase
from tests.test_server import ServerCase

POSIX = os.name == "posix"


class StoreTest(KBCase):
    """第 5 条。"""

    def add(self, name="a.md", **kw):
        return process_source(self.cfg, self.store, self.write(name, self.doc(**kw)), Options())

    def test_patch_changes_only_what_is_given(self):
        res = self.add()
        self.store.set_fields(res["id"], later=1, device="phone")
        before = dict(self.store.get(res["id"]))
        self.assertTrue(self.store.patch(res["id"], title="新标题"))
        after = dict(self.store.get(res["id"]))
        self.assertEqual(after["title"], "新标题")
        self.assertGreaterEqual(after["updated_at"], before["updated_at"])
        for k in before:
            if k not in ("title", "updated_at"):
                self.assertEqual(after[k], before[k], k)
        self.assertFalse(self.store.patch("0000000000", title="x"))
        self.assertFalse(self.store.patch(res["id"]))
        with self.assertRaises(ValueError):
            self.store.patch(res["id"], added_at=0)

    def test_stale_row_no_longer_overwrites_later(self):
        """删、挪、改标题这些以前是“读整行、改几项、整行写回”：读和写之间标成已读会被冲掉。"""
        res = self.add()
        self.store.set_fields(res["id"], later=1)
        real = manage._one

        def stale(store, item_id):
            r = real(store, item_id)
            store.set_fields(r["id"], later=2)               # 这时候另一个进程里 kb recent --done
            return r
        with mock.patch("kb.manage._one", side_effect=stale):
            manage.move_item(self.cfg, self.store, res["id"], "reading")
        self.assertEqual(self.store.get(res["id"])["later"], 2)
        self.assertEqual(self.store.get(res["id"])["category"], "reading")

    def test_upsert_is_one_transaction(self):
        res = self.add()
        seen = []
        real = self.store._db

        class Spy:
            def __getattr__(self, name):
                return getattr(real, name)

            def execute(self, sql, *a):
                seen.append(sql.split()[0].upper())
                return real.execute(sql, *a)
        self.store._db = Spy()
        try:
            self.store.upsert(**{k: v for k, v in dict(self.store.get(res["id"])).items() if k not in ("added_at", "updated_at")})
        finally:
            self.store._db = real
        self.assertEqual(seen[:3], ["SELECT", "BEGIN", "SELECT"])      # 第一个是 get；读旧值在 BEGIN IMMEDIATE 之后
        self.assertFalse(real.in_transaction)


class PrivateTest(KBCase):
    """第 2 条：头部和状态库任何一边是私密就算私密。"""

    def test_either_side_counts(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        row = self.store.get(res["id"])
        doc = self.root / res["path"]
        self.assertFalse(tagmod.private_doc(self.cfg, self.store, row=row))
        update_frontmatter(doc, {"privacy": "local"})                 # 手改了头部，状态库还是 external
        tagmod._memory.clear()
        self.assertTrue(tagmod.private_doc(self.cfg, self.store, row=row))
        rel = Path(res["path"]).relative_to(self.cfg["paths"]["library"]).as_posix()
        self.assertTrue(tagmod.private_doc(self.cfg, self.store, rel=rel))
        update_frontmatter(doc, {"privacy": "external"})
        self.store.patch(res["id"], privacy="local")                  # 反过来
        tagmod._memory.clear()
        self.assertTrue(tagmod.private_doc(self.cfg, self.store, head=read_frontmatter(doc)[0]))
        self.assertTrue(tagmod.private_doc(self.cfg, self.store, rel=rel))

    def test_read_refuses_a_public_copy_of_a_private_doc(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        rel = Path(res["path"]).relative_to(self.cfg["paths"]["library"])
        ready = self.cfg.path("ready") / rel                           # 检索用的那份在“不带私密”的目录里
        ready.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.root / res["path"], ready)
        self.assertIn("text", search.read(self.cfg, self.store, res["id"]))
        self.store.patch(res["id"], privacy="local")                   # 状态库说它是私密的，那份文件还没挪
        for ref in (res["id"], rel.as_posix()):
            with self.assertRaises(KBError) as cm:
                search.read(self.cfg, self.store, ref)
            self.assertEqual(cm.exception.code, 403)
        self.assertIn("text", search.read(self.cfg, self.store, res["id"], allow_private=True))


class HeadIndexTest(KBCase):
    """第 6 条。"""

    def test_same_size_same_mtime_rewrite_is_seen(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc(title="venv 用法甲")), Options())
        doc = self.root / res["path"]
        self.assertEqual(tagmod.head_index(self.cfg, self.store, fresh=True)[res["id"]]["title"], "venv 用法甲")
        st = doc.stat()
        text = doc.read_text(encoding="utf-8").replace("venv 用法甲", "venv 用法乙")
        write_atomic(doc, text)
        os.utime(doc, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual((doc.stat().st_size, doc.stat().st_mtime_ns), (st.st_size, st.st_mtime_ns))
        self.assertEqual(tagmod.head_index(self.cfg, self.store, fresh=True)[res["id"]]["title"], "venv 用法乙")

    def test_doc_file_does_not_overwrite_another_item(self):
        base = self.root / "raw_mds" / "dev"
        base.mkdir(parents=True)
        mine, other = "abcdef0000", "abcdef9999"
        first = pipeline.doc_file(base, "同名", mine)
        self.assertTrue(first.name.endswith("-abcdef.md"))
        write_atomic(first, pipeline.render_doc({"id": other, "title": "同名"}, "别人的正文"))
        second = pipeline.doc_file(base, "同名", mine)
        self.assertNotEqual(second, first)
        self.assertIn(mine, second.name)
        self.assertEqual(pipeline.doc_file(base, "同名", other), first)       # 自己的文件照旧覆盖自己


class BackupTest(ServerCase):
    """第 3 条。"""

    def setUp(self):
        super().setUp()
        self.ids = [process_source(self.cfg, self.store, self.write(f"{i}.md", self.doc(title=f"venv 第 {i} 篇", extra=f"编号 {i * 7919}")),
                                   Options()) for i in range(3)]

    def test_lock_is_held_only_for_the_snapshot(self):
        events = []

        @contextlib.contextmanager
        def lock():
            events.append("in")
            try:
                yield
            finally:
                events.append("out")
        real_list, real_verify = backup._listing, backup.verify

        def listing(*a):
            events.append("list")
            return real_list(*a)

        def verify(*a, **kw):
            events.append("verify")
            return real_verify(*a, **kw)
        with mock.patch("kb.backup._listing", side_effect=listing), mock.patch("kb.backup.verify", side_effect=verify):
            res = backup.create(self.cfg, self.store, lock=lock)
        self.assertEqual(events, ["in", "list", "out", "verify"])
        self.assertTrue(res["verified"], res)
        self.assertEqual(res["skipped"], [])

    def test_file_gone_while_packing_is_skipped(self):
        gone = self.ids[1]["path"]
        real = backup._listing

        def listing(*a):
            out = real(*a)
            (self.root / gone).unlink()                    # 清单列好之后、打包之前被删了
            return out
        with mock.patch("kb.backup._listing", side_effect=listing):
            res = backup.create(self.cfg, self.store)
        self.assertEqual(res["skipped"], [gone])
        self.assertIn("1 个文件被删掉或挪走了", res["message"])
        self.assertTrue(res["verified"], res["check"])     # 状态库的快照里它还是已入库：验证不把它算成缺
        self.assertEqual(res["check"]["skipped"], 1)
        out = backup.restore(res["file"], str(self.root.parent / "restored"))
        self.assertFalse((Path(out["root"]) / backup.SKIPPED).exists())
        self.assertEqual(out["files"], res["files"])

    def test_default_lock_and_queue_task_do_not_hold_the_write_lock_while_packing(self):
        held = []
        real = backup.verify

        def verify(*a, **kw):
            held.append((self.app._add_lock.locked(), manage.lock_holder(self.cfg, "write")))
            return real(*a, **kw)
        qid = self.store.queue_add("j1", "backup", "", "备份", "{}", "admin")
        with mock.patch("kb.backup.verify", side_effect=verify):
            self.app._run_task(self.store.queue_next(sync=True))
            backup.create(self.cfg, self.store)
        self.assertEqual(held, [(False, None), (False, None)])
        self.assertEqual(self.store.queue_job("j1")[0]["status"], "done", qid)

    def test_truncated_archive_restores_with_a_chinese_error(self):
        res = backup.create(self.cfg, self.store)
        data = Path(res["file"]).read_bytes()
        cut = Path(res["file"]).with_name("cut.tar.gz")
        cut.write_bytes(data[:len(data) // 2])
        target = self.root.parent / "restored2"
        with self.assertRaises(KBError) as cm:
            backup.restore(str(cut), str(target))
        self.assertIn("不完整或已经损坏", str(cm.exception))
        self.assertFalse((target / "kb.toml").exists())

    @unittest.skipUnless(POSIX, "只有 POSIX 有权限位")
    def test_lock_file_is_private(self):
        with manage.write_lock(self.cfg, "测试"):
            pass
        self.assertEqual((self.cfg.path("state").parent / "write.lock").stat().st_mode & 0o777, 0o600)


ANSWER = {"title": "venv 用法", "category": "dev", "confidence": 0.9, "quality": 4, "tags": ["示例"], "summary": "测试摘要"}


@unittest.skipUnless(POSIX, "跨进程的锁只在有 fcntl 的系统上有")
class YieldTest(KBCase):
    """第 4 条：调模型时不拿着写入锁；回来发现被人动过就重做。"""

    def test_lock_is_released_during_the_model_call(self):
        during = []

        def chat(llm, system, user, max_tokens=1500):
            during.append(manage.lock_holder(self.cfg, "write"))
            return dict(ANSWER)
        with mock.patch("kb.llm.LLM.chat_json", chat), manage.write_lock(self.cfg, "kb add"):
            res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
            self.assertIn("kb add", manage.lock_holder(self.cfg, "write") or "")     # 回来之后又拿着了
        self.assertEqual(res["status"], "archived")
        self.assertEqual(during, [None])
        self.assertIsNone(manage.lock_holder(self.cfg, "write"))

    def test_without_a_lock_nothing_changes(self):
        calls = []
        with mock.patch("kb.llm.LLM.chat_json", lambda *a, **k: calls.append(1) or dict(ANSWER)):
            res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
        self.assertEqual((res["status"], len(calls)), ("archived", 1))

    def test_item_changed_meanwhile_is_redone_under_the_lock(self):
        src = self.write("a.md", self.doc())
        first = process_source(self.cfg, self.store, src, Options())
        during = []

        def chat(llm, system, user, max_tokens=1500):
            during.append(manage.lock_holder(self.cfg, "write"))
            if len(during) == 1:                                       # 让出锁的这一会儿，别处把这一篇删了
                manage.remove_item(self.cfg, self.store, first["id"])
            return dict(ANSWER)
        with mock.patch("kb.llm.LLM.chat_json", chat), manage.write_lock(self.cfg, "kb add"):
            res = process_source(self.cfg, self.store, src, Options(force=True))
        self.assertEqual(len(during), 2)
        self.assertIsNone(during[0])
        self.assertIn("kb add", during[1] or "")                       # 第二遍从头到尾拿着
        self.assertEqual(res["status"], "archived")
        row = self.store.get(first["id"])
        self.assertEqual(row["status"], "archived")
        self.assertTrue((self.root / row["doc_path"]).is_file())
        self.assertEqual(fix.audit(self.cfg, self.store)[0], [])

    def test_waiting_for_a_keyed_lock_gives_the_write_lock_away(self):
        """甲拿着“这个来源”的锁、让出了写入锁在等模型；乙拿着写入锁来等“这个来源”：以前的写法会互相等死。"""
        a_out, b_waiting, order = threading.Event(), threading.Event(), []

        def a():
            with manage.write_lock(self.cfg, "甲", wait=30), pipeline.keyed_lock("src:x"):
                with pipeline.outside_lock():
                    a_out.set()
                    b_waiting.wait(10)
                order.append("甲")

        def b():
            a_out.wait(10)
            with manage.write_lock(self.cfg, "乙", wait=30):
                b_waiting.set()
                with pipeline.keyed_lock("src:x"):
                    order.append("乙")
        ts = [threading.Thread(target=f, daemon=True) for f in (a, b)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(20)
        self.assertFalse(any(t.is_alive() for t in ts), "两个线程互相等死了")
        self.assertEqual(order, ["甲", "乙"])


class ServerYieldTest(ServerCase):
    @unittest.skipUnless(POSIX, "跨进程的锁只在有 fcntl 的系统上有")
    def test_queue_add_does_not_block_other_writes_while_the_model_runs(self):
        seen = []

        def chat(llm, system, user, max_tokens=1500):
            seen.append((self.app._add_lock.locked(), manage.lock_holder(self.cfg, "write")))
            with self.app.writing():                                   # 这时候网页上的一次确认、删除能进来
                seen.append("另一个写入进来了")
            return dict(ANSWER)
        with mock.patch("kb.llm.LLM.chat_json", chat):
            code, body, _ = self.upload("a.md", self.doc())
        self.assertEqual(code, 200, body)
        self.assertEqual(body["results"][0]["status"], "archived", body)
        self.assertEqual(seen, [(False, None), "另一个写入进来了"])
        self.assertFalse(self.app._add_lock.locked())


class AuditTest(KBCase):
    """第 1 条。"""

    def setUp(self):
        super().setUp()
        self.a = process_source(self.cfg, self.store, self.write("a.md", self.doc(title="venv 甲", extra="甲 1")), Options())
        self.b = process_source(self.cfg, self.store, self.write("b.md", self.doc(title="venv 乙", extra="乙 22")), Options())
        self.c = process_source(self.cfg, self.store, self.write("c.md", self.doc(title="venv 丙", extra="丙 333")), Options())
        self.d = process_source(self.cfg, self.store, self.write("d.md", self.doc(title="venv 丁", extra="丁 4444")), Options())
        self.e = process_source(self.cfg, self.store, self.write("e.md", self.doc(title="venv 戊", extra="戊 55555")), Options())
        self.review = process_source(self.cfg, self.store, self.write("r.md", self.doc(title="拿不准的一篇", extra="拿不准")), Options())
        self.held = process_source(self.cfg, self.store, self.write("h.md", self.doc(extra=f"身份证 {VALID_ID}")), Options())
        self.memo = quick.save_memo(self.cfg, self.store, "记一条备忘 #杂记")
        quick.save_links(self.cfg, self.store, quick.links_from_text("https://example.com/a 一个网址"), topic="工具")

    def kinds(self):
        return sorted(i.kind for i in fix.audit(self.cfg, self.store)[0])

    def test_clean_library_has_nothing_to_report(self):
        self.assertEqual([r["status"] for r in (self.a, self.review, self.held)], ["archived", "review", "blocked_sensitive"])
        issues, files = fix.audit(self.cfg, self.store)
        self.assertEqual([(i.kind, i.where, i.msg) for i in issues], [])
        self.assertGreaterEqual(files, 8)

    def break_things(self):
        self.store._db.execute("DELETE FROM items WHERE id = ?", (self.a["id"],))          # 有文件没记录
        self.store._db.commit()
        self.store.patch(self.b["id"], title="状态库里的旧标题")                              # 标题不一样
        update_frontmatter(self.root / self.c["path"], {"privacy": "local"})                # 头部私密，状态库不是
        old = self.root / self.d["path"]                                                    # 文件被手挪到别的分类目录
        moved = self.root / "raw_mds" / "reading" / old.name
        moved.parent.mkdir(parents=True, exist_ok=True)
        old.rename(moved)
        self.store.patch(self.e["id"], status="removed")                                    # 记成已删除，文件还在
        (self.root / self.review["path"]).unlink()                                          # 有记录没文件
        return moved

    def test_audit_finds_each_kind(self):
        self.break_things()
        self.assertEqual(self.kinds(), ["category", "deleted_but_file", "no_file", "no_record", "path", "privacy", "title"])
        self.assertTrue(tagmod.private_doc(self.cfg, self.store, row=self.store.get(self.c["id"])))    # 修好之前就按私密对待

    def test_fix_repairs_what_it_can_and_lists_the_rest(self):
        moved = self.break_things()
        done, left, _ = fix.fix_records(self.cfg, self.store)
        self.assertEqual(len(done), 4, done)
        row = self.store.get(self.a["id"])
        self.assertEqual((row["status"], row["doc_path"], row["category"], row["title"]),
                         ("archived", self.a["path"], "dev", "venv 甲"))
        self.assertTrue(row["source_key"])
        self.assertEqual(self.store.get(self.b["id"])["title"], "venv 乙")                   # 以文件头部为准
        self.assertEqual(self.store.get(self.c["id"])["privacy"], "local")                  # 一律取私密
        self.assertEqual(self.store.get(self.d["id"])["doc_path"], moved.relative_to(self.root).as_posix())
        self.assertEqual(len(left), 3, left)                                                # 分类和目录不一样、已删除却有文件、没文件
        self.assertTrue(any("kb move" in x for x in left))
        self.assertTrue(any("kb remove" in x for x in left))
        self.assertTrue((self.root / self.e["path"]).is_file())                              # 不删文件
        self.assertEqual(sorted(self.kinds()), ["category", "deleted_but_file", "no_file"])

    def test_privacy_mismatch_the_other_way(self):
        self.store.patch(self.b["id"], privacy="local")
        self.assertEqual(self.kinds(), ["privacy"])
        fix.fix_records(self.cfg, self.store)
        self.assertEqual(read_frontmatter(self.root / self.b["path"])[0]["privacy"], "local")
        self.assertEqual(self.kinds(), [])

    def test_two_files_with_one_id(self):
        src = self.root / self.a["path"]
        shutil.copy(src, src.with_name("copy-" + src.name))
        issues, _ = fix.audit(self.cfg, self.store)
        self.assertEqual([i.kind for i in issues], ["two_files"])
        self.assertIsNone(issues[0].fix)

    def cli(self, *argv):
        out = io.StringIO()
        with mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "doctor", *argv]), contextlib.redirect_stdout(out):
            from kb.__main__ import main
            return main(), out.getvalue()

    def test_cli(self):
        code, out = self.cli("--fix")
        self.assertEqual(code, 0, out)
        self.assertIn("和状态库对得上", out)
        self.break_things()
        code, out = self.cli("--fix")
        self.assertEqual(code, 1, out)
        self.assertIn("修了 4 处，3 处要你来定", out)
        self.assertIn("[没动]", out)
        with mock.patch("kb.doctor.check_model"), mock.patch("kb.doctor.check_sharing"), mock.patch("kb.doctor.check_library"):
            code, out = self.cli("--layers", "--quick")
        self.assertEqual(code, 1)
        self.assertIn("3 处和状态库对不上；其中 0 处 kb doctor --fix 能修", out)


if __name__ == "__main__":
    unittest.main()
