import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from kb.manage import approve_item, cleanup, edit_item, move_item, remove_item, write_lock
from kb.pipeline import Options, process_source, read_frontmatter
from kb.search import KBError
from tests.support import KBCase


class ManageTest(KBCase):
    def archived(self, name="a.md", **kw):
        res = process_source(self.cfg, self.store, self.write(name, self.doc()), Options(**kw))
        self.assertEqual(res["status"], "archived")
        return res

    def test_remove_deletes_files_and_allows_readd(self):
        res = self.archived()
        ready = self.cfg.path("ready") / Path(res["path"]).relative_to("raw_mds")
        ready.parent.mkdir(parents=True)
        ready.write_text("card", encoding="utf-8")
        out = remove_item(self.cfg, self.store, res["id"][:6])
        self.assertEqual(out["status"], "removed")
        self.assertFalse((self.root / res["path"]).exists())
        self.assertFalse(ready.exists())
        self.assertTrue(any(self.cfg.path("sources").iterdir()))           # 原件默认保留
        self.assertEqual(self.archived()["status"], "archived")            # 之后可以重新入库

    def test_remove_purge_deletes_source(self):
        res = self.archived()
        remove_item(self.cfg, self.store, res["id"], purge=True)
        self.assertEqual(list(self.cfg.path("sources").iterdir()), [])

    def test_move_changes_directory_and_metadata(self):
        res = self.archived()
        out = move_item(self.cfg, self.store, res["id"], "deploy")
        self.assertTrue(out["path"].startswith("raw_mds/deploy/"))
        self.assertFalse((self.root / res["path"]).exists())
        self.assertEqual(read_frontmatter(self.root / out["path"])[0]["category"], "deploy")
        self.assertEqual(self.store.get(res["id"])["category"], "deploy")
        with self.assertRaises(KBError):
            move_item(self.cfg, self.store, res["id"], "nope")

    def test_move_never_loosens_privacy_silently(self):
        res = self.archived()
        out = move_item(self.cfg, self.store, res["id"], "personal")       # 进“仅本地”分类：变私密
        self.assertEqual(out["privacy"], "local")
        out = move_item(self.cfg, self.store, res["id"], "dev")            # 移回普通分类：仍然私密
        self.assertEqual(out["privacy"], "local")
        out = move_item(self.cfg, self.store, res["id"], "dev", make_public=True)
        self.assertEqual(out["privacy"], "external")

    def test_edit_note_tags_title(self):
        res = self.archived()
        edit_item(self.cfg, self.store, res["id"], title="新标题", note="备注一", tags=["a", " b ", "a"])
        meta, body = read_frontmatter(self.root / res["path"])
        self.assertEqual((meta["title"], meta["note"], meta["tags"]), ("新标题", "备注一", ["a", "b"]))
        self.assertIn("python -m venv", body)
        self.assertEqual(self.store.get(res["id"])["title"], "新标题")
        edit_item(self.cfg, self.store, res["id"], note="")
        self.assertNotIn("note", read_frontmatter(self.root / res["path"])[0])

    def test_approve_review_item(self):
        res = process_source(self.cfg, self.store, self.write("r.md", self.doc(extra="拿不准")), Options())
        self.assertEqual(res["status"], "review")
        out = approve_item(self.cfg, self.store, res["id"], "dev")
        self.assertEqual(out["status"], "archived")
        self.assertTrue((self.root / out["path"]).is_file())

    def test_cleanup_removes_old_uploads_but_keeps_pending(self):
        up = self.cfg.path("state").parent / "uploads" / "dev1"
        up.mkdir(parents=True)
        old, pending, fresh = up / "old.md", up / "pending.md", up / "fresh.md"
        for f in (old, pending, fresh):
            f.write_text("x", encoding="utf-8")
        past = time.time() - 30 * 86400
        os.utime(old, (past, past))
        os.utime(pending, (past, past))
        self.store.upsert(id="p1", source_key="file:" + str(pending), content_sha="", kind="?", status="blocked_private")
        self.assertEqual(cleanup(self.cfg, self.store)["uploads"], 1)
        self.assertEqual((old.exists(), pending.exists(), fresh.exists()), (False, True, True))

    def test_cleanup_trims_big_log(self):
        log = self.cfg.path("state").parent / "queries.jsonl"
        log.write_text("\n".join(f'{{"n": {i}}}' for i in range(200000)) + "\n", encoding="utf-8")
        self.cfg["serve"]["keep_logs_mb"] = 1
        self.assertEqual(cleanup(self.cfg, self.store)["logs"], 1)
        data = log.read_text(encoding="utf-8")
        self.assertLess(len(data), 600 * 1024)
        self.assertTrue(data.startswith("{") and data.endswith("}\n"))

    def test_write_lock_blocks_second_process(self):
        code = textwrap.dedent(f"""
            import sys, time
            from pathlib import Path
            from kb.config import Config
            from kb.manage import write_lock
            with write_lock(Config(Path({str(self.root / 'kb.toml')!r})), "另一个进程"):
                print("locked", flush=True)
                time.sleep(30)
        """)
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env=env)
        try:
            self.assertEqual(p.stdout.readline().strip(), "locked")
            with self.assertRaises(KBError) as ctx:
                with write_lock(self.cfg, "测试"):
                    pass
            self.assertIn("另一个进程", str(ctx.exception))
        finally:
            p.kill()
            p.wait()
            p.stdout.close()
        with write_lock(self.cfg, "测试", wait=5):                         # 对方退出后能拿到
            pass
