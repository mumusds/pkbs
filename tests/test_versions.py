"""T6：人改正文时留旧版本。规格：docs/04-PIPELINE.md 4.3、docs/05-API.md 5.3。"""
import datetime
import tarfile
from unittest import mock

from kb import backup, initkb, manage, mirror, pipeline, refresh
from kb.pipeline import Options, process_source
from tests.support import KBCase
from tests.test_server import ServerCase

CODE = "```bash\nexport A=1\n```"


def body(n):
    return f"# 第 {n} 版\n\n" + f"这是第 {n} 次改写的正文。" * 20 + f"\n\n```python\nprint({n})\n```\n"


class VersionsTest(KBCase):
    def setUp(self):
        super().setUp()
        self.r = process_source(self.cfg, self.store, self.write("a.md", self.doc(extra=CODE)), Options(category="dev"))
        self.doc_file = self.root / self.r["path"]
        self.vdir = self.cfg.path("versions") / self.r["id"]

    def edit(self, n, **kw):
        return manage.edit_item(self.cfg, self.store, self.r["id"], body=body(n), **kw)

    def files(self):
        return [f.name for f in pipeline.list_versions(self.cfg, self.r["id"])]

    def test_edit_body_saves_old_version(self):
        original = self.doc_file.read_bytes()
        self.edit(1)
        after_first = self.doc_file.read_bytes()
        self.edit(2)
        names = self.files()
        self.assertEqual(len(names), 2)
        for n in names:
            self.assertRegex(n, r"^\d{8}-\d{6}(-\d+)?\.md$")
        self.assertEqual((self.vdir / names[0]).read_bytes(), original)          # 改之前的整个文件，原样
        self.assertEqual((self.vdir / names[1]).read_bytes(), after_first)
        meta, now = pipeline.read_frontmatter(self.doc_file)
        self.assertEqual(meta["revisions"], 2)
        self.assertEqual(meta["trust"], "own")
        self.assertRegex(meta["edited_at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertEqual(meta["code_sha256"], pipeline.code_meta(now)["code_sha256"])
        self.assertIn("print(2)", now)

    def test_file_name_is_utc(self):
        when = datetime.datetime(2026, 12, 6, 14, 22, 33, tzinfo=datetime.timezone.utc)

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return when.astimezone(tz) if tz else when.replace(tzinfo=None)

        with mock.patch.object(pipeline.datetime, "datetime", Clock):
            self.edit(1)
            self.edit(2)
            self.edit(3)
        self.assertEqual(self.files(), ["20261206-142233.md", "20261206-142233-2.md", "20261206-142233-3.md"])   # 同一秒不互相覆盖
        self.assertIn("venv", (self.vdir / "20261206-142233.md").read_text(encoding="utf-8"))
        self.assertIn("print(2)", (self.vdir / "20261206-142233-3.md").read_text(encoding="utf-8"))

    def test_keeps_last_10(self):
        for n in range(1, 12):
            self.edit(n)
        names = self.files()
        self.assertEqual(len(names), 10)
        oldest = (self.vdir / names[0]).read_text(encoding="utf-8")
        self.assertIn("print(1)", oldest)                     # 最早的那版（原始入库的）已经被挤掉
        self.assertNotIn("python -m venv", oldest)
        self.assertIn("print(10)", (self.vdir / names[-1]).read_text(encoding="utf-8"))
        self.assertEqual(pipeline.read_frontmatter(self.doc_file)[0]["revisions"], 11)

    def test_metadata_only_edit_makes_no_version(self):
        manage.edit_item(self.cfg, self.store, self.r["id"], title="新标题", tags=["甲"], note="备注")
        self.assertEqual(self.files(), [])
        meta = pipeline.read_frontmatter(self.doc_file)[0]
        self.assertNotIn("edited_at", meta)
        self.assertNotIn("revisions", meta)

    def test_unchanged_body_makes_no_version(self):
        same = pipeline.read_frontmatter(self.doc_file)[1]
        manage.edit_item(self.cfg, self.store, self.r["id"], title="只改标题", body=same)
        self.assertEqual(self.files(), [])

    def test_restore_gives_back_the_same_text(self):
        first = pipeline.read_frontmatter(self.doc_file)[1].lstrip("\n")
        self.edit(1)
        listing = manage.item_versions(self.cfg, self.store, self.r["id"])["versions"]
        old = manage.item_version(self.cfg, self.store, self.r["id"], listing[0]["ts"])
        self.assertEqual(old["body"], first)
        manage.edit_item(self.cfg, self.store, self.r["id"], body=old["body"])
        self.assertEqual(pipeline.read_frontmatter(self.doc_file)[1].lstrip("\n"), first)
        self.assertEqual(len(self.files()), 2)                # 恢复也是一次修改：被换下去的那版又留下了

    def test_move_and_approve_keep_versions(self):
        self.edit(1)
        manage.move_item(self.cfg, self.store, self.r["id"], "deploy")
        self.assertEqual(len(self.files()), 1)

    def test_remove_deletes_versions_but_keeps_sources(self):
        self.edit(1)
        src = self.root / pipeline.read_frontmatter(self.doc_file)[0]["source_file"]
        res = manage.remove_item(self.cfg, self.store, self.r["id"])
        self.assertFalse(self.vdir.exists())                                    # 旧版本跟着文档进了回收站（T20）
        held = self.cfg.path("state").parent / "trash" / self.r["id"] / "versions"
        self.assertEqual(len(list(held.iterdir())), 1)
        self.assertTrue(src.is_file())
        self.assertTrue(res["trashed"])

    def test_purge_really_deletes_versions(self):
        self.edit(1)
        res = manage.remove_item(self.cfg, self.store, self.r["id"], purge=True)
        self.assertFalse(self.vdir.exists())
        self.assertFalse((self.cfg.path("state").parent / "trash" / self.r["id"]).exists())
        self.assertIn(f"versions/{self.r['id']}/", res["files"])

    def test_reprocess_of_edited_document_keeps_the_edit(self):
        """重新处理一篇人改过正文的文档：改过的那版进 versions/，新文档不再带 edited_at，trust 按来源重定。"""
        url = "https://example.org/post"

        def html(v):
            return (f"<html><head><title>部署说明</title></head><body><article><h1>部署说明</h1>"
                    f"{'<p>' + v + '的正文内容，讲怎么部署服务，足够长。' * 30 + '</p>'}</article></body></html>").encode()

        r = process_source(self.cfg, self.store, url, Options(category="dev", no_llm=True, prefetched=html("第一版")))
        manage.edit_item(self.cfg, self.store, r["id"], body="# 我改的\n\n" + "这是我自己重写的内容。" * 20)
        doc = self.root / self.store.get(r["id"])["doc_path"]
        self.assertEqual(pipeline.read_frontmatter(doc)[0]["trust"], "own")
        self.assertEqual(len(pipeline.list_versions(self.cfg, r["id"])), 1)
        r2 = process_source(self.cfg, self.store, url, Options(category="dev", no_llm=True, force=True, prefetched=html("第二版")))
        meta, text = pipeline.read_frontmatter(self.root / r2["path"])
        self.assertIn("第二版", text)
        self.assertNotIn("edited_at", meta)
        self.assertEqual(meta["trust"], "external")
        self.assertEqual(meta["revisions"], 1)
        kept = pipeline.list_versions(self.cfg, r["id"])
        self.assertEqual(len(kept), 2)
        self.assertIn("这是我自己重写的内容", kept[-1].read_text(encoding="utf-8"))
        self.assertTrue(any("你手动改过" in x and kept[-1].name in x for x in r2["reasons"]), r2["reasons"])
        self.assertEqual(r2["status"], "archived", r2["reasons"])            # 只是说明，不因此进待确认

    def test_reprocess_of_untouched_document_makes_no_version(self):
        process_source(self.cfg, self.store, self.write("a.md", self.doc(extra=CODE + "\n\n多了一段。")), Options(category="dev", force=True))
        self.assertEqual(self.files(), [])

    def test_refresh_does_not_carry_own_trust_of_an_edited_document(self):
        seen = {}

        def fake(cfg, store, url, opts):
            seen["trust"] = opts.trust
            return {"status": "failed", "error": "到此为止"}

        url = "https://example.org/r"
        html = ("<html><head><title>文章</title></head><body><article><h1>文章</h1>" + "<p>正文内容足够长。</p>" * 20 + "</article></body></html>").encode()
        r = process_source(self.cfg, self.store, url, Options(category="dev", no_llm=True, prefetched=html))
        manage.edit_item(self.cfg, self.store, r["id"], body="# 我改的\n\n" + "自己写的。" * 40)
        new = html.replace("正文内容足够长".encode(), "换了新的正文内容".encode())
        with mock.patch.object(refresh, "process_source", fake), \
                mock.patch.object(refresh.fetch, "fetch", lambda *a, **k: (new, url, "text/html; charset=utf-8", "direct")):
            refresh.check_one(self.cfg, self.store, self.store.get(r["id"]))
        self.assertIn("trust", seen)
        self.assertIsNone(seen["trust"])

    def test_versions_are_in_backup_not_in_mirror_or_index_dirs(self):
        self.edit(1)
        res = backup.create(self.cfg, self.store, self.root.parent / "out")
        with tarfile.open(res["file"]) as tar:
            self.assertTrue(any(f"versions/{self.r['id']}/" in n for n in tar.getnames()))
        for key in ("ready", "ready_private", "library"):
            base = self.cfg.path(key)
            self.assertFalse(base in self.vdir.parents, key)
        self.assertNotIn("versions", open(mirror.__file__, encoding="utf-8").read())      # 镜像只导出检索版目录

    def test_init_creates_the_directory(self):
        self.assertIn("versions", initkb.DIRS)
        self.assertEqual(self.cfg["paths"]["versions"], "versions")


class VersionsApiTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.iid = self.upload("a.md", self.doc(extra=CODE), no_llm=True, category="dev")[1]["results"][0]["id"]

    def edit(self, n):
        code, res, _ = self.call("POST", f"/v1/items/{self.iid}/edit", {"body": body(n)}, token="writer")
        self.assertEqual(code, 200, res)

    def test_list_and_read(self):
        code, res, _ = self.call("GET", f"/v1/items/{self.iid}/versions", token="writer")
        self.assertEqual((code, res), (200, {"id": self.iid, "versions": []}))
        self.edit(1)
        self.edit(2)
        vs = self.call("GET", f"/v1/items/{self.iid}/versions", token="writer")[1]["versions"]
        self.assertEqual(len(vs), 2)
        self.assertGreaterEqual(vs[0]["ts"], vs[1]["ts"])                     # 新的在前
        self.assertEqual(vs[0]["code_blocks"], 1)
        self.assertEqual(vs[0]["saved_at"], datetime.datetime.strptime(vs[0]["ts"][:15], "%Y%m%d-%H%M%S")
                         .replace(tzinfo=datetime.timezone.utc).timestamp())
        one = self.call("GET", f"/v1/items/{self.iid}/versions/{vs[0]['ts']}", token="writer")[1]
        self.assertEqual(one["body"], body(1))
        self.assertEqual(vs[0]["chars"], len(body(1)))
        self.assertEqual(one["title"], "venv 用法")
        old = self.call("GET", f"/v1/items/{self.iid}/versions/{vs[1]['ts']}", token="writer")[1]
        self.assertIn("venv", old["body"])
        self.assertFalse(old["body"].startswith("---"))                       # 不含头部

    def test_errors_and_permissions(self):
        self.edit(1)
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions", token="reader")[0], 403)
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions/20200101-000000", token="writer")[0], 404)
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions/..%2Fx", token="writer")[0], 404)
        self.assertEqual(self.call("GET", "/v1/items/0000000000/versions", token="writer")[0], 404)
        self.assertEqual(self.call("POST", f"/v1/items/{self.iid}/versions", {}, token="writer")[0], 404)
        self.call("DELETE", f"/v1/items/{self.iid}", token="writer")
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions", token="writer")[0], 404)

    def test_private_document_needs_private_permission(self):
        self.store.set_fields(self.iid, privacy="local")
        self.edit_as_admin = self.call("POST", f"/v1/items/{self.iid}/edit", {"body": body(1)}, token="admin")
        self.assertEqual(self.edit_as_admin[0], 200)
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions", token="writer")[0], 403)
        vs = self.call("GET", f"/v1/items/{self.iid}/versions", token="admin")[1]["versions"]
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions/{vs[0]['ts']}", token="writer")[0], 403)
        self.assertEqual(self.call("GET", f"/v1/items/{self.iid}/versions/{vs[0]['ts']}", token="admin")[0], 200)

    def test_detail_field_renamed(self):
        d = self.call("GET", f"/v1/items/{self.iid}", token="writer")[1]
        self.assertIn("previous_sources", d)
        self.assertNotIn("versions", d)
