"""片段单独成篇与历史版本、相近内容提醒、网页更新检查、备份恢复、状态库升级、入库与同步互不等待。"""
import io
import json
import sqlite3
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

from kb import backup, fetch, refresh, similar
from kb.manage import approve_item, lock_holder, remove_item, write_lock
from kb.pipeline import Options, process_source, read_frontmatter
from kb.search import KBError
from kb.store import SCHEMA, SCHEMA_VERSION, Store
from tests.support import KBCase

URL = "https://example.com/posts/nginx-proxy"


def paras(seed: str, n: int = 14) -> list[str]:
    return [f"{seed}第 {i} 步：在 Nginx 的 server 段里加上 proxy_pass 和 proxy_set_header，"
            f"把请求转给后端的 {8000 + i} 端口，然后用 nginx -t 检查配置，再平滑重载。" for i in range(n)]


def page(title: str, body: list[str], footer: str = "阅读 1024 次") -> bytes:
    ps = "".join(f"<p>{p}</p>" for p in body)
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title></head><body>"
            f"<article><h1>{title}</h1>{ps}<p>{footer}</p></article></body></html>").encode("utf-8")


class MigrationTest(KBCase):
    def old_db(self, version: int) -> Path:
        path = Path(self.tmp.name) / f"old{version}" / "state.db"
        path.parent.mkdir()
        db = sqlite3.connect(path)
        db.executescript(SCHEMA)
        db.execute("INSERT INTO items (id, source_key, content_sha, kind, status, title, added_at, updated_at) "
                   "VALUES ('abc', 'file:/x', 'sha', 'md', 'archived', '旧文档', 1, 2)")
        db.execute(f"PRAGMA user_version = {version}")
        db.commit()
        db.close()
        return path

    def test_old_database_is_upgraded_with_data_and_backup(self):
        for version in (0, 1):                       # 0：最早的版本没有写版本号
            path = self.old_db(version)
            store = Store(path)
            row = store.get("abc")
            self.assertEqual(row["title"], "旧文档")
            self.assertIsNone(row["simhash"])
            self.assertEqual(store._db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            store.set_fields("abc", simhash="00ff", checked_at=5.0)
            store.upsert(**{**dict(store.get("abc")), "title": "改过"})
            self.assertEqual(store.get("abc")["simhash"], "00ff")
            store._db.close()
            bak = path.with_name("state.db.bak-v1")
            self.assertTrue(bak.is_file())
            old = sqlite3.connect(bak)
            self.assertEqual(old.execute("SELECT title FROM items").fetchone()[0], "旧文档")
            self.assertNotIn("simhash", [c[1] for c in old.execute("PRAGMA table_info(items)")])
            old.close()
            Store(path)._db.close()                  # 再打开一次：不重复升级，也不报错

    def test_newer_database_is_refused(self):
        path = self.old_db(SCHEMA_VERSION + 1)
        with self.assertRaises(SystemExit):
            Store(path)

    def test_upsert_keeps_fingerprint_when_not_given(self):
        self.store.upsert(id="x", source_key="k", content_sha="s", kind="md", status="archived", simhash="aa")
        self.store.upsert(id="x", source_key="k", content_sha="s", kind="md", status="failed")
        self.assertEqual(self.store.get("x")["simhash"], "aa")


class ExcerptTest(KBCase):
    def add(self, html: bytes, **kw):
        return process_source(self.cfg, self.store, URL, Options(prefetched=html, force=True, **kw))

    def test_selection_is_a_separate_document(self):
        full = self.add(page("Nginx 反向代理", paras("")))
        sel = self.add(page("Nginx 反向代理", paras("")[:6]), excerpt=True)
        self.assertEqual(full["status"], "archived")
        self.assertEqual(sel["status"], "archived")
        self.assertNotEqual(full["id"], sel["id"])
        self.assertTrue((self.root / full["path"]).is_file())          # 整页那篇还在
        meta, _ = read_frontmatter(self.root / sel["path"])
        self.assertTrue(meta["excerpt"])
        self.assertEqual(meta["source_url"], URL)                     # 来源仍然是页面网址
        self.assertIn("节选", meta["title"])
        again = self.add(page("Nginx 反向代理", paras("")[:6]), excerpt=True)
        self.assertEqual(again["id"], sel["id"])                      # 同一段再存一次：还是那一篇
        other = self.add(page("Nginx 反向代理", paras("")[8:]), excerpt=True)
        self.assertNotIn(other["id"], (full["id"], sel["id"]))
        self.assertEqual(self.store.counts()["archived"], 3)

    def test_excerpt_without_content_fails_clearly(self):
        sel = self.add(page("Nginx 反向代理", paras("")[:6]), excerpt=True)
        key = self.store.get(sel["id"])["source_key"]
        with self.assertRaises(RuntimeError) as e:
            process_source(self.cfg, self.store, key, Options(force=True))
        self.assertIn("重新选中", str(e.exception))
        self.assertEqual(self.store.get(sel["id"])["status"], "archived")   # 已有的那篇不受影响

    def test_resave_records_previous_version(self):
        first = self.add(page("Nginx 反向代理", paras("")))
        old_src = read_frontmatter(self.root / first["path"])[0]["source_file"]
        second = self.add(page("Nginx 反向代理", paras("") + ["补充：WebSocket 需要额外加 Upgrade 头。" * 4]))
        self.assertEqual(second["id"], first["id"])
        meta, body = read_frontmatter(self.root / second["path"])
        self.assertEqual(len(meta["previous_versions"]), 1)
        self.assertTrue(meta["previous_versions"][0].endswith(old_src))
        self.assertTrue((self.root / old_src).is_file())              # 上一版的原件还在
        self.assertIn("WebSocket", body)
        self.add(page("Nginx 反向代理", paras("") + ["补充：WebSocket 需要额外加 Upgrade 头。" * 4]))
        self.assertEqual(len(read_frontmatter(self.root / second["path"])[0]["previous_versions"]), 1)   # 内容没变不记
        remove_item(self.cfg, self.store, first["id"], purge=True)
        self.assertEqual(list(self.cfg.path("sources").iterdir()), [])  # 彻底删除时旧版本的原件一起删


class NearDuplicateTest(KBCase):
    def text(self, title: str, seed: str = "", tail: str = "") -> str:
        return f"# {title}\n\n" + "\n\n".join(paras(seed)) + f"\n\n{tail}\n"

    def test_near_copy_goes_to_review_and_can_be_kept(self):
        a = process_source(self.cfg, self.store, self.write("a.md", self.text("Nginx 代理")), Options())
        self.assertEqual(a["status"], "archived")
        b = process_source(self.cfg, self.store, self.write("b.md", self.text("Nginx 代理（转载）", tail="转载自某站。")), Options())
        self.assertEqual(b["status"], "review")
        self.assertTrue(any("高度相似" in r and a["id"] in r for r in b["reasons"]))
        self.assertEqual(approve_item(self.cfg, self.store, b["id"])["status"], "archived")
        self.assertEqual(self.store.counts()["archived"], 2)
        # 已经入库的文档重新处理时不再拦
        again = process_source(self.cfg, self.store, str(self.inbox / "b.md"), Options(force=True))
        self.assertEqual(again["status"], "archived")

    def test_different_content_is_not_flagged(self):
        process_source(self.cfg, self.store, self.write("a.md", self.text("Nginx 代理")), Options())
        other = "# venv 用法\n\n" + "\n\n".join(
            f"第 {i} 条：用 python -m venv 建环境，pip install 装依赖，requirements 第 {i * 7} 行锁版本，激活脚本在 bin 目录。"
            for i in range(14))
        res = process_source(self.cfg, self.store, self.write("c.md", other), Options())
        self.assertEqual(res["status"], "archived")

    def test_old_documents_get_fingerprint_on_demand(self):
        a = process_source(self.cfg, self.store, self.write("a.md", self.text("Nginx 代理")), Options())
        self.store.set_fields(a["id"], simhash=None)                  # 模拟升级前入库的文档
        b = process_source(self.cfg, self.store, self.write("b.md", self.text("Nginx 代理 2", tail="小改动")), Options())
        self.assertEqual(b["status"], "review")
        self.assertTrue(self.store.get(a["id"])["simhash"])

    def test_can_be_turned_off(self):
        self.cfg["pipeline"]["near_dup_distance"] = 0
        process_source(self.cfg, self.store, self.write("a.md", self.text("Nginx 代理")), Options())
        b = process_source(self.cfg, self.store, self.write("b.md", self.text("Nginx 代理 2", tail="小改动")), Options())
        self.assertEqual(b["status"], "archived")

    def test_fingerprint_basics(self):
        a, b = self.text("x"), self.text("x", tail="多一句话")
        self.assertLessEqual(similar.distance(similar.simhash(a), similar.simhash(b)), 4)
        self.assertGreater(similar.distance(similar.simhash(a), similar.simhash("另一个主题的内容，" * 80 + "讲数据库索引和事务隔离级别" * 30)), 10)
        self.assertEqual(similar.simhash("太短"), "")


class WebRefreshTest(KBCase):
    def setUp(self):
        super().setUp()
        self.first = page("Nginx 反向代理", paras(""))
        res = process_source(self.cfg, self.store, URL, Options(prefetched=self.first, force=True, category="deploy"))
        self.assertEqual(res["status"], "archived")
        self.id, self.path = res["id"], self.root / res["path"]
        self.store.set_fields(self.id, checked_at=time.time() - 90 * 86400)
        self.calls = len(self.llm.requests)

    def run_with(self, result):
        def fake(url, cfg, timeout=30, allow_third_party=True):
            if isinstance(result, Exception):
                raise result
            return result, url, "text/html; charset=utf-8", "direct"
        with mock.patch.object(fetch, "fetch", fake):
            return refresh.run(self.cfg, self.store, say=lambda s: None)

    def test_unchanged_page_costs_no_model_call(self):
        before = self.path.read_text(encoding="utf-8")
        stats = self.run_with(page("Nginx 反向代理", paras(""), footer="阅读 98765 次"))    # 只有阅读数变了
        self.assertEqual((stats["unchanged"], stats["updated"]), (1, 0))
        self.assertEqual(len(self.llm.requests), self.calls)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertGreater(self.store.get(self.id)["checked_at"], time.time() - 60)
        self.assertEqual(self.run_with(self.first)["checked"], 0)       # 刚检查过的不再查

    def test_changed_page_is_reprocessed_keeping_user_choices(self):
        from kb.manage import edit_item
        edit_item(self.cfg, self.store, self.id, title="我改过的标题", tags=["自己的标签"])
        new = page("Nginx 反向代理", paras("") + ["新增一节：上游健康检查要配 max_fails 和 fail_timeout，否则坏节点一直被转发。" * 3])
        stats = self.run_with(new)
        self.assertEqual(stats["updated"], 1)
        row = self.store.get(self.id)
        meta, body = read_frontmatter(self.root / row["doc_path"])
        self.assertEqual((row["status"], row["category"], meta["title"]), ("archived", "deploy", "我改过的标题"))
        self.assertIn("自己的标签", meta["tags"])
        self.assertIn("max_fails", body)
        self.assertEqual(len(meta["previous_versions"]), 1)

    def test_dead_link_keeps_document_and_marks_it(self):
        stats = self.run_with(fetch.FetchGone("HTTP 404"))
        self.assertEqual(stats["dead"], 1)
        meta, body = read_frontmatter(self.path)
        self.assertTrue(meta["link_dead"])
        self.assertIn("proxy_pass", body)
        self.assertEqual(self.store.get(self.id)["status"], "archived")
        self.store.set_fields(self.id, checked_at=1)
        self.run_with(self.first)                                      # 链接恢复：标记去掉
        self.assertNotIn("link_dead", read_frontmatter(self.path)[0])

    def test_shrunk_page_is_not_overwritten(self):
        before = self.path.read_text(encoding="utf-8")
        stats = self.run_with(page("请登录", ["请先登录后查看全文。本站内容仅对注册用户开放，注册后即可阅读全部文章。"]))
        self.assertEqual(stats["shrunk"], 1)
        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertEqual(len(self.llm.requests), self.calls)

    def test_blocked_fetch_counts_as_failed_and_is_retried_later(self):
        stats = self.run_with(fetch.FetchBlocked("HTTP 429"))
        self.assertEqual(stats["failed"], 1)
        self.assertLess(self.store.get(self.id)["checked_at"], time.time() - 86400)   # 没记检查时间，下次还会查


class BackupTest(KBCase):
    def fill(self):
        res = process_source(self.cfg, self.store, self.write("a.md", "# Nginx 代理\n\n" + "\n\n".join(paras(""))), Options())
        (self.cfg.path("ready") / "deploy").mkdir(parents=True, exist_ok=True)
        (self.cfg.path("ready") / "deploy" / "card.md").write_text("流程卡", encoding="utf-8")
        self.store.token_add("laptop", "sha-of-token", "read", False)
        return res

    def test_backup_and_restore_roundtrip(self):
        res = self.fill()
        out = backup.create(self.cfg, self.store)
        self.assertTrue(Path(out["file"]).is_file())
        self.assertEqual(backup.last(self.store)["file"], out["file"])
        target = Path(self.tmp.name) / "restored"
        info = backup.restore(out["file"], str(target))
        self.assertEqual(info["manifest"]["counts"]["archived"], 1)
        self.assertEqual((target / res["path"]).read_text(encoding="utf-8"), (self.root / res["path"]).read_text(encoding="utf-8"))
        self.assertTrue((target / "rag_ready_mds/deploy/card.md").is_file())    # 流程卡在备份里，恢复后不用重新生成
        self.assertTrue(any((target / "sources").iterdir()))
        self.assertFalse((target / "backups").exists())                          # 旧备份不会被打进新备份
        st = Store(target / ".kb/state.db")
        self.assertEqual(st.get(res["id"])["status"], "archived")
        self.assertEqual([t["name"] for t in st.token_list()], ["laptop"])
        st._db.close()
        with self.assertRaises(KBError):                                         # 目录里已有知识库：拒绝覆盖
            backup.restore(out["file"], str(target))
        backup.restore(out["file"], str(target), force=True)

    def test_no_sources_and_rotation(self):
        self.fill()
        first = backup.create(self.cfg, self.store, with_sources=False, keep=2)
        with tarfile.open(first["file"]) as tar:
            self.assertFalse([n for n in tar.getnames() if n.startswith("sources")])
        for i in range(3):
            with mock.patch("kb.backup.datetime") as dt:
                dt.datetime.now.return_value.strftime.return_value = f"2099010{i}-000000"
                backup.create(self.cfg, self.store, keep=2)
        self.assertEqual(len(list((self.root / "backups").glob("kb-backup-*.tar.gz"))), 2)

    def test_restore_rejects_foreign_or_unsafe_archives(self):
        def make(names):
            p = Path(self.tmp.name) / f"x{len(names)}.tar.gz"
            with tarfile.open(p, "w:gz") as tar:
                for n in names:
                    data = b'{"format": 1}' if n == "backup.json" else b"x"
                    info = tarfile.TarInfo(n)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
            return str(p)
        target = Path(self.tmp.name) / "t"
        with self.assertRaises(KBError):
            backup.restore(make(["kb.toml"]), str(target))
        with self.assertRaises(KBError):
            backup.restore(make(["backup.json", "kb.toml", "../evil.txt"]), str(target))
        self.assertFalse((Path(self.tmp.name) / "evil.txt").exists())
        self.assertFalse(target.exists())                                        # 检查不过时一个文件都不写

    def test_due(self):
        self.assertFalse(backup.due(self.cfg, self.store))                       # 默认不自动备份
        self.cfg["backup"]["every_days"] = 7
        self.assertTrue(backup.due(self.cfg, self.store))
        backup.create(self.cfg, self.store)
        self.assertFalse(backup.due(self.cfg, self.store))


class LockSplitTest(KBCase):
    def test_sync_lock_does_not_block_ingest(self):
        with write_lock(self.cfg, "kb sync", name="sync"):
            self.assertIn("kb sync", lock_holder(self.cfg, "sync"))
            self.assertIsNone(lock_holder(self.cfg, "write"))
            t = time.time()
            with write_lock(self.cfg, "kb add"):                                 # 同步期间照样拿得到写入锁
                res = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options())
            self.assertEqual(res["status"], "archived")
            self.assertLess(time.time() - t, 5)
            with self.assertRaises(KBError) as e:                                # 第二个同步要等
                with write_lock(self.cfg, "另一个同步", name="sync"):
                    pass
            self.assertIn("同步索引", str(e.exception))
        self.assertIsNone(lock_holder(self.cfg, "sync"))

    def test_queue_hands_sync_and_other_tasks_to_different_workers(self):
        self.store.queue_add("j1", "sync", "sync", "同步", "{}", "t")
        self.store.queue_add("j2", "add", "https://example.com/a", "a", "{}", "t")
        self.assertEqual(self.store.queue_next()["kind"], "add")
        self.assertIsNone(self.store.queue_next())
        self.assertEqual(self.store.queue_next(sync=True)["kind"], "sync")

    def test_server_accepts_uploads_while_syncing(self):
        from kb import server
        self.cfg["serve"]["auto_sync_seconds"] = 0
        app = server.App(self.cfg, self.store)
        who = {"name": "t", "scope": "admin", "allow_private": True}
        entered, release = threading.Event(), threading.Event()

        def long_sync():
            with app.syncing():
                entered.set()
                release.wait(20)
        th = threading.Thread(target=long_sync)
        th.start()
        self.assertTrue(entered.wait(5))
        try:
            from kb import webadmin
            self.assertTrue(webadmin.overview(app)["syncing"])
            t = time.time()
            import base64
            out = app.add(who, {"filename": "a.md", "content_b64": base64.b64encode(self.doc().encode()).decode()})
            self.assertEqual(out["counts"], {"archived": 1})
            self.assertLess(time.time() - t, 5)
        finally:
            release.set()
            th.join()
        self.assertFalse(webadmin.overview(app)["syncing"])
