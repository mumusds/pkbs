"""T20：回收站（04 的 10.7；03 的 8.1、8.2、8.6；05 的 7.4；08 的 12.1）。"""
import contextlib
import hashlib
import io
import json
import sys
import tarfile
import time
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, doctor, manage, trash
from kb.config import Config
from kb.pipeline import Options, list_versions, process_source, versions_dir
from kb.search import KBError
from tests.support import KBCase, VALID_ID
from tests.test_server import ServerCase


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


class Lib:
    def add(self, name="a.md", title="venv 用法", extra="", **opts):
        res = process_source(self.cfg, self.store, self.write(name, self.doc(title, extra)), Options(**opts))
        return res["id"], res["status"]

    def archived(self, name="a.md", title="venv 用法", versions=False):
        iid, status = self.add(name, title)
        self.assertEqual(status, "archived")
        if versions:
            manage.edit_item(self.cfg, self.store, iid, body="# 改过的\n\n" + "这是改过一次的正文。" * 30)
            self.assertEqual(len(list_versions(self.cfg, iid)), 1)
        return iid

    def dir(self, iid):
        return self.cfg.path("state").parent / "trash" / iid

    def info(self, iid):
        return json.loads((self.dir(iid) / "info.json").read_text(encoding="utf-8"))


class PutTest(Lib, KBCase):
    def test_remove_moves_doc_and_versions(self):
        iid = self.archived(versions=True)
        self.store.set_fields(iid, later=1)
        row = self.store.get(iid)
        doc = self.root / row["doc_path"]
        ready = self.cfg.path("ready") / Path(row["doc_path"]).relative_to(self.cfg["paths"]["library"])
        ready.parent.mkdir(parents=True, exist_ok=True)
        ready.write_text("流程卡", encoding="utf-8")
        before = sha(doc)
        res = manage.remove_item(self.cfg, self.store, iid, by="张的 MacBook")
        self.assertEqual((res["trashed"], res["status"], res["was"]), (True, "removed", "archived"))
        self.assertEqual(res["message"], f"已删除《{row['title']}》，30 天内可以在回收站找回")
        self.assertFalse(doc.exists() or ready.exists() or versions_dir(self.cfg, iid).exists())
        self.assertEqual(sha(self.dir(iid) / "doc.md"), before)
        self.assertEqual(len(list((self.dir(iid) / "versions").iterdir())), 1)
        info = self.info(iid)
        self.assertEqual({k: info[k] for k in ("id", "title", "kind", "category", "privacy", "was", "doc_path", "later", "source", "by")},
                         {"id": iid, "title": row["title"], "kind": "md", "category": "dev", "privacy": "external", "was": "archived",
                          "doc_path": row["doc_path"], "later": 1, "source": "a.md", "by": "张的 MacBook"})
        self.assertLess(abs(info["deleted_at"] - time.time()), 5)
        self.assertGreater(info["bytes"], 500)
        gone = self.store.get(iid)
        self.assertEqual((gone["status"], gone["doc_path"]), ("removed", None))
        self.assertEqual([i["id"] for i in trash.entries(self.cfg)], [iid])
        self.assertEqual(trash.stats(self.cfg), {"count": 1, "bytes": info["bytes"]})

    def test_what_does_not_go_in(self):
        a = self.archived(versions=True)
        res = manage.remove_item(self.cfg, self.store, a, purge=True)                 # 彻底删除：不进回收站，旧版也立刻删
        self.assertEqual((res["trashed"], res["message"]), (False, "已删除 venv 用法（含原件）"))
        self.assertFalse(self.dir(a).exists() or versions_dir(self.cfg, a).exists())
        b, status = self.add("b.md", "个税怎么报", category="personal")                 # 私密、没有本地模型：没有文档文件
        self.assertEqual(status, "blocked_private")
        self.assertFalse(manage.remove_item(self.cfg, self.store, b)["trashed"])
        self.assertEqual(trash.entries(self.cfg, private=True), [])
        self.assertFalse(trash.put(self.cfg, self.store, self.store.get(b), "blocked_private"))

    def test_rejected_draft_and_held(self):
        d, status = self.add("d.md", "拿不准的一篇", extra="拿不准")
        self.assertEqual(status, "review")
        path = self.store.get(d)["doc_path"]
        res = manage.approve_item(self.cfg, self.store, d, reject=True)
        self.assertEqual((res["status"], res["trashed"]), ("rejected", True))
        self.assertIn("30 天内可以在回收站找回", res["message"])
        self.assertEqual(self.info(d)["was"], "review")
        back = trash.restore(self.cfg, self.store, d)
        self.assertEqual((back["status"], back["doc_path"], back["message"]), ("review", path, "已放回待处理"))
        self.assertEqual(self.store.get(d)["status"], "review")
        self.assertEqual(manage.approve_item(self.cfg, self.store, d, "dev")["status"], "archived")     # 放回去的草稿照常能确认入库
        h, status = self.add("h.md", "带证件号的", extra=f"身份证 {VALID_ID}")
        self.assertEqual(status, "blocked_sensitive")
        res = manage.release_item(self.cfg, self.store, h, "reject")
        self.assertEqual((res["status"], res["trashed"], self.info(h)["was"]), ("rejected", True, "blocked_sensitive"))
        self.assertEqual(self.info(h)["privacy"], "local")                             # 被拦下的在用户决定前按私密对待
        self.assertEqual(trash.restore(self.cfg, self.store, h)["status"], "blocked_sensitive")
        self.assertEqual(self.store.get(h)["status"], "blocked_sensitive")

    def test_deleting_twice_keeps_the_last(self):
        iid = self.archived()
        manage.remove_item(self.cfg, self.store, iid)
        first = self.info(iid)["deleted_at"]
        self.assertEqual(self.add("a.md", "venv 用法", force=True), (iid, "archived"))             # 同一个来源重新入库
        with self.assertRaises(KBError) as e:
            trash.restore(self.cfg, self.store, iid)
        self.assertEqual((e.exception.code, str(e.exception)), (409, "这条已经重新入库了，回收站里的是旧的一份；要它的话先删掉现在这篇"))
        manage.edit_item(self.cfg, self.store, iid, body="# 第二版\n\n" + "第二次的正文。" * 40)
        manage.remove_item(self.cfg, self.store, iid)
        self.assertGreater(self.info(iid)["deleted_at"], first)
        self.assertIn("第二次的正文", (self.dir(iid) / "doc.md").read_text(encoding="utf-8"))
        self.assertEqual(len(trash.entries(self.cfg)), 1)


class OffTest(Lib, KBCase):
    extra_toml = "[trash]\nkeep_days = 0\n"

    def test_closed_trash_deletes_directly(self):
        iid = self.archived(versions=True)
        res = manage.remove_item(self.cfg, self.store, iid)
        self.assertEqual((res["trashed"], res["message"]), (False, "已删除 venv 用法"))
        self.assertFalse(self.dir(iid).exists() or versions_dir(self.cfg, iid).exists())
        self.assertEqual(trash.keep_days(self.cfg), 0)


class RestoreTest(Lib, KBCase):
    def test_back_to_where_it_was(self):
        iid = self.archived(versions=True)
        self.store.set_fields(iid, later=1)
        row = self.store.get(iid)
        before = sha(self.root / row["doc_path"])
        manage.remove_item(self.cfg, self.store, iid)
        res = trash.restore(self.cfg, self.store, iid)
        self.assertEqual(res, {"id": iid, "status": "archived", "category": "dev", "doc_path": row["doc_path"], "title": row["title"],
                               "message": "已放回 dev 分类"})
        self.assertEqual(sha(self.root / row["doc_path"]), before)                     # 01 的 8.3：和删除前一个字节不差
        now = self.store.get(iid)
        self.assertEqual((now["status"], now["doc_path"], now["category"], now["privacy"], now["later"]),
                         ("archived", row["doc_path"], "dev", "external", 1))
        self.assertEqual(len(list_versions(self.cfg, iid)), 1)
        self.assertFalse(self.dir(iid).exists())
        with self.assertRaises(KBError) as e:
            trash.restore(self.cfg, self.store, iid)
        self.assertEqual((e.exception.code, str(e.exception)), (404, "回收站里没有这篇"))

    def test_category_gone_and_path_taken(self):
        a, b = self.archived("a.md", "venv 用法"), self.archived("b.md", "venv 进阶")
        pa, pb = self.store.get(a)["doc_path"], self.store.get(b)["doc_path"]
        manage.remove_item(self.cfg, self.store, a)
        manage.remove_item(self.cfg, self.store, b)
        (self.root / pb).write_text("占位", encoding="utf-8")                           # 原路径被别的文件占了
        res = trash.restore(self.cfg, self.store, b)
        self.assertEqual(res["doc_path"], pb[:-3] + "-restored.md")
        self.assertEqual((self.root / pb).read_text(encoding="utf-8"), "占位")
        toml = (self.root / "kb.toml").read_text(encoding="utf-8").replace('[categories.dev]\ndescription = "编程"\n', "")
        (self.root / "kb.toml").write_text(toml, encoding="utf-8")
        cfg = Config(self.root / "kb.toml")
        res = trash.restore(cfg, self.store, a)
        self.assertEqual((res["status"], res["message"], res["doc_path"]), ("review", "已放回待处理", "review/" + Path(pa).name))
        row = self.store.get(a)
        self.assertEqual((row["status"], row["reasons"]), ("review", "从回收站放回；原来的分类 dev 已不存在"))
        self.assertIn('status: "draft"', (self.root / res["doc_path"]).read_text(encoding="utf-8"))      # 在 review/ 里的都是 draft（T55）

    def test_tampered_info_is_refused(self):
        a, b, c = self.archived("a.md", "venv 一"), self.archived("b.md", "venv 二"), self.archived("c.md", "venv 三")
        for i in (a, b, c):
            manage.remove_item(self.cfg, self.store, i)
        info = self.info(a)
        (self.dir(a) / "info.json").write_text(json.dumps({**info, "doc_path": "../../etc/x.md"}), encoding="utf-8")
        (self.dir(b) / "info.json").write_text(json.dumps({**self.info(b), "id": c}), encoding="utf-8")
        (self.dir(a).parent / "not-an-id").mkdir()
        for bad in (a, b, "../" + a, "not-an-id"):
            with self.assertRaises(KBError) as e:
                trash.restore(self.cfg, self.store, bad)
            self.assertEqual(e.exception.code, 404, bad)
        self.assertFalse((self.root.parent / "etc").exists())
        self.assertEqual([i["id"] for i in trash.entries(self.cfg)], [c])
        self.assertEqual(trash.broken(self.cfg), sorted([a, b, "not-an-id"]))
        rep = doctor.Report()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            doctor.check_library(self.cfg, rep)
        self.assertIn("回收站里有 3 个目录读不了", out.getvalue())
        self.assertIn("回收站：1 篇", out.getvalue())
        self.assertIsNone(trash.purge(self.cfg, "../" + a))
        self.assertIsNotNone(trash.purge(self.cfg, a))                                 # 坏的也能彻底删掉
        self.assertFalse(self.dir(a).exists())


class ExpireTest(Lib, KBCase):
    def age(self, iid, days):
        info = self.info(iid)
        (self.dir(iid) / "info.json").write_text(json.dumps({**info, "deleted_at": time.time() - days * 86400}), encoding="utf-8")

    def test_expire(self):
        old, new = self.archived("a.md", "venv 旧的"), self.archived("b.md", "venv 新的")
        manage.remove_item(self.cfg, self.store, old)
        manage.remove_item(self.cfg, self.store, new)
        self.age(old, 31)
        self.age(new, 29)
        self.assertEqual(trash.left_days(trash.entries(self.cfg)[0]), 1)
        self.assertEqual(manage.cleanup(self.cfg, self.store)["trash"], 1)             # kb cleanup 和每小时的例行清理走的都是它
        self.assertEqual([i["id"] for i in trash.entries(self.cfg)], [new])
        self.assertEqual(self.store.get(old)["status"], "removed")                     # 状态库不动
        self.assertEqual(trash.expire(self.cfg, now=time.time() + 2 * 86400), 1)
        self.assertEqual(trash.entries(self.cfg), [])


class ApiTest(Lib, ServerCase):
    def up(self, name, title, **extra):
        return self.upload(name, self.doc(title), category="dev", **extra)[1]["results"][0]["id"]

    def test_delete_entries_report_trashed(self):
        a, b, c, e = (self.up(f"{n}.md", f"venv {n}") for n in "abce")
        code, out, _ = self.call("DELETE", f"/v1/items/{a}", token="writer")
        self.assertEqual((code, out["trashed"]), (200, True))
        self.assertRegex(out["message"], r"^已删除《.*》，30 天内可以在回收站找回$")
        self.assertEqual(self.info(a)["by"], "writer")
        self.assertEqual(self.call("DELETE", f"/v1/admin/items/{b}")[1]["trashed"], True)
        self.assertEqual(self.call("DELETE", f"/v1/admin/items/{e}?purge=1")[1]["trashed"], False)
        out = self.call("POST", "/v1/admin/items/bulk", {"action": "remove", "ids": [c]})[1]
        self.assertEqual((out["trashed"], out["message"]), ([c], "已删除 1 篇，30 天内可以在回收站找回"))
        d = self.upload("d.md", self.doc("拿不准的一篇", "拿不准"))[1]["results"][0]["id"]
        self.assertEqual(self.call("POST", f"/v1/admin/items/{d}/reject", {})[1]["trashed"], True)
        h = self.upload("h.md", self.doc("带证件号的", f"身份证 {VALID_ID}"))[1]["results"][0]["id"]
        out = self.call("POST", f"/v1/items/{h}/release", {"action": "reject"}, token="writer")[1]
        self.assertEqual((out["status"], out["trashed"]), ("rejected", True))
        ov = self.call("GET", "/v1/admin/overview")[1]["trash"]
        self.assertEqual(ov["count"], 5)
        self.assertEqual(self.call("GET", "/v1/admin/overview", token="admin2")[1]["trash"]["count"], 4)     # 被拦下的那条按私密算

    def setUp(self):
        super().setUp()
        from kb import server
        tok, sha_ = server.new_token()
        self.store.token_add("admin2", sha_, "admin", False)         # 管理权限，但没有私密权限
        self.tokens["admin2"] = tok

    def test_restore_api(self):
        a = self.up("a.md", "venv 甲")
        path = self.store.get(a)["doc_path"]
        self.call("DELETE", f"/v1/items/{a}", token="writer")
        self.assertEqual(self.call("POST", f"/v1/items/{a}/restore", {}, token="reader")[0], 403)
        code, out, _ = self.call("POST", f"/v1/items/{a}/restore", token="writer")
        self.assertEqual((code, out["status"], out["doc_path"], out["message"]),
                         (200, "archived", path, "已放回 dev 分类。自动同步关着：在后台点“立即同步”之后才能搜到"))    # 测试的服务把自动同步关了
        self.assertEqual(self.call("POST", f"/v1/items/{a}/restore", token="writer")[0], 404)
        self.assertEqual(self.call("POST", "/v1/items/ffffffffff/restore", token="writer")[0], 404)
        self.call("DELETE", f"/v1/items/{a}", token="writer")
        self.upload("a.md", self.doc("venv 甲"), category="dev", force=True)
        code, out, _ = self.call("POST", f"/v1/items/{a}/restore", token="writer")
        self.assertEqual((code, out["error"]), (409, "这条已经重新入库了，回收站里的是旧的一份；要它的话先删掉现在这篇"))

    def test_admin_trash(self):
        a, b, p = self.up("a.md", "venv 甲"), self.up("b.md", "venv 乙"), self.up("p.md", "venv 私密的")
        self.store.set_fields(p, privacy="local")
        for i in (a, b, p):
            self.call("DELETE", f"/v1/admin/items/{i}")
        self.assertEqual(self.call("GET", "/v1/admin/trash", token="writer")[0], 403)
        out = self.call("GET", "/v1/admin/trash")[1]
        self.assertEqual((out["keep_days"], out["total"], len(out["items"])), (30, 3, 3))
        self.assertEqual(out["bytes"], sum(i["bytes"] for i in out["items"]))
        one = next(i for i in out["items"] if i["id"] == a)
        self.assertEqual({k: one[k] for k in ("title", "kind", "category", "was", "by", "private")},
                         {"title": "venv 甲", "kind": "md", "category": "dev", "was": "archived", "by": "admin", "private": False})
        self.assertEqual(one["source"], "a.md")                          # 上传的文件：只留文件名，不带目录（T41 起就是原文件名）
        self.assertAlmostEqual(one["expires_at"] - one["deleted_at"], 30 * 86400)
        out = self.call("GET", "/v1/admin/trash", token="admin2")[1]                    # 没有私密权限：不列、不计数
        self.assertEqual((out["total"], sorted(i["id"] for i in out["items"])), (2, sorted([a, b])))
        self.assertEqual(self.call("GET", "/v1/admin/trash?q=%E4%B9%99")[1]["total"], 1)
        self.assertEqual(self.call("GET", "/v1/admin/trash?q=B.MD")[1]["items"][0]["id"], b)                # 也在来源里找，不分大小写
        self.assertEqual(self.call("POST", f"/v1/items/{p}/restore", token="writer")[0], 403)
        self.assertEqual(self.call("DELETE", f"/v1/admin/trash/{p}", token="admin2")[0], 403)
        self.assertEqual(self.call("DELETE", "/v1/admin/trash", {"ids": [p]}, token="admin2")[1]["removed"], 0)
        self.assertEqual(self.call("DELETE", "/v1/admin/trash", token="admin2")[1]["removed"], 2)       # 清空也只清看得到的
        self.assertTrue(self.dir(p).is_dir())
        code, out, _ = self.call("DELETE", f"/v1/admin/trash/{p}")
        self.assertEqual((code, out), (200, {"id": p, "message": "已彻底删除《venv 私密的》"}))
        self.assertEqual(self.call("DELETE", f"/v1/admin/trash/{p}")[0], 404)
        c, d = self.up("c.md", "venv 丙"), self.up("d.md", "venv 丁")
        for i in (c, d):
            self.call("DELETE", f"/v1/admin/items/{i}")
        self.assertEqual(self.call("DELETE", "/v1/admin/trash", {"ids": "x"})[0], 400)
        out = self.call("DELETE", "/v1/admin/trash", {"ids": [c]})[1]
        self.assertEqual((out["removed"], out["message"]), (1, "已彻底删除 1 篇"))
        self.assertEqual([i["id"] for i in self.call("GET", "/v1/admin/trash")[1]["items"]], [d])

    def test_settings_keep_days(self):
        self.assertEqual(self.call("GET", "/v1/admin/settings")[1]["trash"], {"keep_days": 30})
        self.assertEqual(self.call("PUT", "/v1/admin/settings", {"trash": {"keep_days": 400}})[0], 400)
        self.assertEqual(self.call("PUT", "/v1/admin/settings", {"trash": {"keep_days": "x"}})[0], 400)
        self.assertEqual(self.call("PUT", "/v1/admin/settings", {"trash": {"keep_days": 7}})[1]["trash"], {"keep_days": 7})
        a = self.up("a.md", "venv 甲")
        self.assertIn("7 天内可以在回收站找回", self.call("DELETE", f"/v1/items/{a}", token="writer")[1]["message"])
        self.assertEqual(self.call("PUT", "/v1/admin/settings", {"trash": {"keep_days": 0}})[1]["trash"], {"keep_days": 0})
        self.assertEqual(self.call("GET", "/v1/admin/trash")[1], {"keep_days": 0, "total": 0, "bytes": 0, "items": []})
        b = self.up("b.md", "venv 乙")
        self.assertEqual(self.call("DELETE", f"/v1/items/{b}", token="writer")[1]["trashed"], False)


class BackupAndCliTest(Lib, KBCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), mock.patch("kb.__main__.shutil.which", return_value=None):
            code = cli.main()
        return code or 0, out.getvalue()

    def test_backup_carries_trash(self):
        iid = self.archived(versions=True)
        path = self.store.get(iid)["doc_path"]
        manage.remove_item(self.cfg, self.store, iid)
        out = backup.create(self.cfg, self.store)
        self.assertTrue(out.get("verified", True), out)
        with tarfile.open(out["file"]) as tar:
            names = tar.getnames()
            manifest = json.load(tar.extractfile("backup.json"))
        self.assertIn(f".kb/trash/{iid}/info.json", names)
        self.assertIn(f".kb/trash/{iid}/doc.md", names)
        self.assertEqual(manifest["paths"]["trash"], ".kb/trash")
        target = Path(self.tmp.name) / "restored"
        backup.restore(out["file"], str(target))
        cfg2 = Config(target / "kb.toml")
        from kb.store import Store
        store2 = Store(cfg2.path("state"))
        try:
            res = trash.restore(cfg2, store2, iid)
            self.assertEqual((res["status"], res["doc_path"]), ("archived", path))
            self.assertTrue((target / path).is_file())
        finally:
            store2._db.close()

    def test_publish_tree_has_no_trash(self):
        iid = self.archived()
        manage.remove_item(self.cfg, self.store, iid)
        for key in ("library", "ready", "ready_private", "review", "sources", "versions"):       # 镜像和索引只从这些目录取
            self.assertNotIn(trash.base(self.cfg), [self.cfg.path(key), *self.cfg.path(key).parents])
            self.assertNotIn(self.cfg.path(key), trash.base(self.cfg).parents)

    def test_cli(self):
        a, b = self.archived("a.md", "venv 甲"), self.archived("b.md", "venv 乙")
        code, out = self.run_cli("remove", a, b)
        self.assertEqual(code, 0, out)
        self.assertIn(f"已删除《venv 甲》，30 天内可以在回收站找回（kb trash restore {a}）", out)
        code, out = self.run_cli("trash")
        self.assertRegex(out, rf"{b}  \d{{4}}-\d\d-\d\d \d\d:\d\d  还留 30 天  venv 乙  \[dev\]\n")
        self.assertIn("回收站里有 2 篇。", out)
        self.assertEqual(len(json.loads(self.run_cli("trash", "list", "--json")[1])["items"]), 2)
        self.assertIn("回收站 2 篇", self.run_cli("status")[1])
        code, out = self.run_cli("trash", "restore", a)
        self.assertEqual(code, 0, out)
        self.assertIn("已放回 dev 分类", out)
        self.assertEqual(self.store.get(a)["status"], "archived")
        self.assertEqual(self.run_cli("trash", "restore", a)[0], 1)
        code, out = self.run_cli("trash", "empty", "--older-than", "10", "--yes")
        self.assertEqual(out, "没有要清的。\n")
        code, out = self.run_cli("trash", "empty")                                     # 不带 --yes、又不是终端：列出来，不删
        self.assertEqual(code, 1)
        self.assertIn("没有删除", out)
        info = self.info(b)
        (self.dir(b) / "info.json").write_text(json.dumps({**info, "deleted_at": time.time() - 11 * 86400}), encoding="utf-8")
        self.assertEqual(self.run_cli("trash", "empty", "--older-than", "10", "--yes")[1], "已彻底删除 1 篇（sources/ 里的原件没有动）。\n")
        manage.remove_item(self.cfg, self.store, a)
        self.assertEqual(self.run_cli("trash", "purge", a)[1], "已彻底删除《venv 甲》（sources/ 里的原件没有动）\n")
        self.assertEqual(self.run_cli("trash", "purge", a)[0], 1)
        self.assertEqual(self.run_cli("trash")[1], "回收站是空的。\n")
        self.assertIn("回收站里到期的 0 篇", self.run_cli("cleanup")[1])
        d, _ = self.add("d.md", "拿不准的一篇", extra="拿不准")
        self.assertIn(f"（kb trash restore {d}）", self.run_cli("approve", d, "--reject")[1])


if __name__ == "__main__":
    import unittest
    unittest.main()
