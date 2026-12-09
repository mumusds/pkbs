"""T5：原件和抽取层落盘、四层核对、流程卡缓存。规格：docs/04-PIPELINE.md 4.1、4.2、4.5、6.5。"""
import contextlib
import io
import os
import time
from unittest import mock

from kb import __main__ as cli
from kb import codeblocks, convert, doctor, manage, pipeline
from kb.pipeline import Options, process_source
from tests.support import FAKE_KEY, KBCase

CODE = "```bash\nexport A=1\ncurl https://example.com\n```"


class AtomicWriteTest(KBCase):
    def test_accepts_text_and_bytes_and_leaves_no_tmp(self):
        f = self.root / "a" / "b.bin"
        pipeline.write_atomic(f, b"\x00\x01")
        self.assertEqual(f.read_bytes(), b"\x00\x01")
        pipeline.atomic_write(f, "文字")
        self.assertEqual(f.read_text(encoding="utf-8"), "文字")
        self.assertEqual([p.name for p in f.parent.iterdir()], ["b.bin"])
        self.assertIs(pipeline.atomic_write, pipeline.write_atomic)

    def test_fsyncs_before_rename(self):
        order = []
        real_fsync, real_replace = os.fsync, os.replace
        with mock.patch.object(pipeline.os, "fsync", lambda fd: (order.append("fsync"), real_fsync(fd))[1]), \
                mock.patch.object(pipeline.os, "replace", lambda a, b: (order.append("replace"), real_replace(a, b))[1]):
            pipeline.write_atomic(self.root / "x.md", "x")
        self.assertEqual(order, ["fsync", "replace"])


    def test_failed_write_keeps_old_file_and_leaves_no_tmp(self):
        f = self.root / "d" / "doc.md"
        pipeline.write_atomic(f, "旧内容")
        with mock.patch.object(pipeline.os, "replace", side_effect=OSError("磁盘出错")), self.assertRaises(OSError):
            pipeline.write_atomic(f, "新内容")
        self.assertEqual(f.read_text(encoding="utf-8"), "旧内容")
        self.assertEqual([p.name for p in f.parent.iterdir()], ["doc.md"])

    def test_edit_and_memo_do_not_damage_files_when_a_write_fails(self):
        from kb import quick
        r = process_source(self.cfg, self.store, self.write("a.md", self.doc()), Options(category="dev", no_llm=True))
        memo = quick.save_memo(self.cfg, self.store, "记一下：周五交报告")
        before = {p: p.read_bytes() for p in self.root.rglob("*.md")}
        with mock.patch.object(pipeline.os, "replace", side_effect=OSError("磁盘出错")):
            with self.assertRaises(OSError):
                manage.edit_item(self.cfg, self.store, r["id"], body="# 新\n\n" + "新的正文。" * 30)
            with self.assertRaises(OSError):
                quick.save_memo(self.cfg, self.store, "另一条备忘")
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*.md")}, before)
        self.assertEqual(list(self.root.rglob("*.tmp")), [])
        self.assertTrue(memo)


class ExtractLayerTest(KBCase):
    def add(self, name="a.md", text=None, **opts):
        opts.setdefault("category", "dev")
        return process_source(self.cfg, self.store, self.write(name, text or self.doc(extra=CODE)), Options(**opts))

    def layers(self, r):
        meta, body = pipeline.read_frontmatter(self.root / r["path"])
        return meta, body, self.root / meta["source_file"], self.root / meta["extract_file"]

    def test_three_files_after_ingest(self):
        r = self.add()
        meta, body, src, ext = self.layers(r)
        self.assertEqual(r["status"], "archived")
        self.assertTrue(src.is_file() and ext.is_file())
        self.assertEqual(ext.name, src.name.split(".")[0] + ".extract.md")
        self.assertEqual(ext.parent, self.cfg.path("sources"))
        extract = ext.read_text(encoding="utf-8")
        self.assertIn("版权所有", extract)                 # 抽取层是转换器的原样输出：清洗删掉的段落还在
        self.assertNotIn("版权所有", body)
        self.assertFalse(extract.startswith("---"))        # 没有头部
        self.assertEqual(codeblocks.hashes(extract), codeblocks.hashes(body))

    def test_later_steps_do_not_touch_the_extract(self):
        r = self.add()
        ext = self.layers(r)[3]
        before, mtime = ext.read_bytes(), ext.stat().st_mtime_ns
        manage.edit_item(self.cfg, self.store, r["id"], tags=["新标签"], body="# 改过的正文\n\n" + "全新的内容。" * 30)
        self.add(force=True)                               # 同一份原件再处理一次：内容相同，不重写
        self.assertEqual((ext.read_bytes(), ext.stat().st_mtime_ns), (before, mtime))

    def test_truncated_source_is_rewritten(self):
        r = self.add()
        src = self.layers(r)[2]
        whole = src.read_bytes()
        src.write_bytes(whole[:10])                        # 上次写到一半
        self.add(force=True)
        self.assertEqual(src.read_bytes(), whole)

    def test_changed_extract_is_replaced_when_no_vision(self):
        r = self.add()
        ext = self.layers(r)[3]
        ext.write_text("# 旧转换器的输出\n\n代码都挤在一行里", encoding="utf-8")
        r2 = self.add(force=True)
        self.assertIn("```bash", ext.read_text(encoding="utf-8"))
        self.assertIn("抽取结果已随转换器更新", r2["reasons"])
        self.assertEqual(r2["status"], "archived")         # 只是说明，不因此进待确认

    def test_vision_result_is_kept_unless_forced(self):
        png = self.inbox / "shot.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"fake-image-bytes")
        first = "# 截图里的文字\n\n" + "第一次识别出来的内容，讲 venv 的用法。" * 10
        second = first.replace("第一次", "第二次")

        def fake(text):
            def convert_file(path, vision=None, pages=20):
                return convert.Converted("image", text, raw=path.read_bytes(), raw_ext=".png", used_vision=True)
            return convert_file

        with mock.patch.object(convert, "convert_file", fake(first)):
            r = process_source(self.cfg, self.store, str(png), Options(category="dev"))
        ext = self.layers(r)[3]
        self.assertIn("第一次", ext.read_text(encoding="utf-8"))
        # 抽取层在：不再调用识图模型
        with mock.patch.object(convert, "convert_file", side_effect=AssertionError("不该再识别一次")):
            self.store.upsert(**{**dict(self.store.get(r["id"])), "content_sha": ""})       # 让它不被当成“没有变化”
            r2 = process_source(self.cfg, self.store, str(png), Options(category="dev"))
        self.assertIn("第一次", pipeline.read_frontmatter(self.root / r2["path"])[1])
        self.assertTrue(any("沿用了上次识别的结果" in x for x in r2["reasons"]))
        # save_layers 自己也守着这一条：新结果不一样、又没有 force 时，用已有的
        conv = convert.Converted("image", second, raw=png.read_bytes(), raw_ext=".png", used_vision=True)
        _, _, notes = pipeline.save_layers(self.cfg, conv, pipeline.sha256_bytes(conv.raw))
        self.assertEqual(conv.markdown, first)
        self.assertTrue(notes)
        # --force：重新识别并替换
        with mock.patch.object(convert, "convert_file", fake(second)):
            process_source(self.cfg, self.store, str(png), Options(category="dev", force=True))
        self.assertIn("第二次", ext.read_text(encoding="utf-8"))

    def test_held_sensitive_document_has_both_layers(self):
        r = self.add("s.md", self.doc(extra=f"密钥是 {FAKE_KEY}"), category=None)
        self.assertEqual(r["status"], "blocked_sensitive")
        meta, body, src, ext = self.layers(r)
        self.assertTrue(src.is_file())
        self.assertIn(FAKE_KEY, ext.read_text(encoding="utf-8"))      # 抽取层不打码；sources/ 不进索引也不进镜像
        r2 = manage.release_item(self.cfg, self.store, r["id"], "redact")
        meta, body, _, ext2 = self.layers(r2)
        self.assertEqual(ext2, ext)
        self.assertNotIn(FAKE_KEY, body)
        self.assertIn(FAKE_KEY, ext.read_text(encoding="utf-8"))

    def test_memo_has_no_layers(self):
        from kb import quick
        res = quick.save_memo(self.cfg, self.store, "记一下：周五交报告")
        meta = pipeline.read_frontmatter(self.root / res["path"])[0]
        self.assertNotIn("extract_file", meta)
        self.assertFalse(self.cfg.path("sources").is_dir() and any(self.cfg.path("sources").iterdir()))

    def test_remove_purge_deletes_extract_too(self):
        keep, gone = self.add("k.md", self.doc("留下的")), self.add("g.md", self.doc("要删的"))
        _, _, ksrc, kext = self.layers(keep)
        _, _, gsrc, gext = self.layers(gone)
        manage.remove_item(self.cfg, self.store, keep["id"])
        self.assertTrue(ksrc.is_file() and kext.is_file())            # 不带 purge：原件和抽取都留着
        res = manage.remove_item(self.cfg, self.store, gone["id"], purge=True)
        self.assertFalse(gsrc.exists() or gext.exists())
        self.assertIn(gext.relative_to(self.root).as_posix(), res["files"])

    def test_remove_purge_deletes_extracts_of_older_versions(self):
        url, pages = "https://example.org/a", iter(["第一版", "第二版"])

        def add():
            html = f"<html><head><title>文章</title></head><body><article><h1>文章</h1>{'<p>' + next(pages) + '的正文内容，足够长。' * 8 + '</p>'}</article></body></html>"
            return process_source(self.cfg, self.store, url, Options(category="dev", no_llm=True, prefetched=html.encode()))

        add()
        r = add()
        files = sorted(p.name for p in self.cfg.path("sources").iterdir())
        self.assertEqual(len(files), 4, files)
        manage.remove_item(self.cfg, self.store, r["id"], purge=True)
        self.assertEqual(list(self.cfg.path("sources").iterdir()), [])

    def test_backup_carries_the_extract_layer(self):
        import tarfile
        from kb import backup
        r = self.add()
        ext = self.layers(r)[3]
        res = backup.create(self.cfg, self.store, self.root.parent / "out")
        with tarfile.open(res["file"]) as tar:
            self.assertTrue(any(n.endswith(ext.name) for n in tar.getnames()))

    def test_cleanup_removes_only_stale_tmp(self):
        r = self.add()
        _, _, src, ext = self.layers(r)
        old, fresh = src.with_name("dead.html.tmp"), (self.root / r["path"]).with_name("x.md.tmp")
        old.write_text("半截")
        fresh.write_text("正在写")
        os.utime(old, (time.time() - 7200,) * 2)
        out = manage.cleanup(self.cfg, self.store)
        self.assertEqual(out["partial"], 1)
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and src.is_file() and ext.is_file())


class DoctorLayersTest(KBCase):
    def setUp(self):
        super().setUp()
        self.r = process_source(self.cfg, self.store, self.write("a.md", self.doc(extra=CODE)), Options(category="dev"))
        self.doc_file = self.root / self.r["path"]
        self.meta = pipeline.read_frontmatter(self.doc_file)[0]

    def check(self, **kw):
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep, **kw)
        return rep, out.getvalue()

    def test_clean_library_passes(self):
        rep, out = self.check()
        self.assertEqual((rep.fail, rep.warn), (0, 0), out)
        self.assertIn("原件、抽取、清洁正文一致", out)
        self.assertIn("还没有同步", out)                    # 没跑过 kb sync：只是说明

    def test_missing_extract_is_reported(self):
        (self.root / self.meta["extract_file"]).unlink()
        rep, out = self.check()
        self.assertEqual(rep.fail, 1, out)
        self.assertIn("抽取文件", out)

    def test_damaged_or_missing_source(self):
        src = self.root / self.meta["source_file"]
        src.write_bytes(src.read_bytes() + b"x")
        rep, out = self.check()
        self.assertEqual(rep.fail, 1, out)
        self.assertIn("哈希不一样", out)
        src.unlink()
        rep, out = self.check()
        self.assertIn("不在了", out)

    def test_code_changed_outside_the_program(self):
        self.doc_file.write_text(self.doc_file.read_text(encoding="utf-8").replace("export A=1", "export A=2"), encoding="utf-8")
        rep, out = self.check()
        self.assertEqual(rep.fail, 2, out)                  # 指纹对不上；抽取层里也找不到这个代码块
        self.assertIn("代码块与入库时不一致", out)
        self.assertIn("抽取层没有的代码块", out)

    def test_edited_document_skips_the_subset_check(self):
        new_body = "# 改过\n\n" + "用户自己重写的内容。" * 20 + "\n\n```python\nprint('new')\n```\n"
        manage.edit_item(self.cfg, self.store, self.r["id"], body=new_body)
        meta = pipeline.read_frontmatter(self.doc_file)[0]
        self.assertEqual(meta["code_sha256"], pipeline.code_meta(new_body)["code_sha256"])      # 改正文时指纹跟着重算
        self.assertRegex(meta["edited_at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        rep, out = self.check()
        self.assertEqual(rep.fail, 0, out)

    def test_legacy_documents_are_only_mentioned(self):
        text = self.doc_file.read_text(encoding="utf-8")
        text = "\n".join(ln for ln in text.split("\n") if not ln.startswith(("extract_file:", "code_blocks:", "code_sha256:")))
        self.doc_file.write_text(text, encoding="utf-8")
        rep, out = self.check()
        self.assertEqual(rep.fail, 0, out)
        self.assertIn("1 篇是旧版本入库的，没有抽取层", out)
        self.assertIn("没有记代码块指纹", out)

    def test_missing_document_and_wrong_id(self):
        other = process_source(self.cfg, self.store, self.write("b.md", self.doc("另一篇")), Options(category="dev"))
        pipeline.update_frontmatter(self.root / other["path"], {"id": "0000000000"})
        self.doc_file.unlink()
        rep, out = self.check()
        self.assertEqual(rep.fail, 2, out)

    def test_sample_and_full(self):
        for i in range(3):
            process_source(self.cfg, self.store, self.write(f"n{i}.md", self.doc(f"第 {i} 篇")), Options(category="dev", no_llm=True))
        (self.root / self.meta["extract_file"]).unlink()    # 最早入库的那篇坏了
        rep, out = self.check(sample=2)
        self.assertEqual(rep.fail, 0, out)                  # 抽查最近 2 篇，查不到它
        self.assertIn("kb doctor --layers 全查", out)
        rep, out = self.check(full=True, sample=2)
        self.assertEqual(rep.fail, 1, out)

    def test_stale_tmp_is_a_warning(self):
        tmp = self.cfg.path("sources") / "half.pdf.tmp"
        tmp.write_bytes(b"x")
        os.utime(tmp, (time.time() - 7200,) * 2)
        rep, out = self.check()
        self.assertEqual((rep.fail, rep.warn), (0, 1), out)
        self.assertIn("kb cleanup", out)

    def test_memo_only_needs_its_file(self):
        from kb import quick
        quick.save_memo(self.cfg, self.store, "记一下")
        rep, out = self.check()
        self.assertEqual(rep.fail, 0, out)

    def test_cli_flag(self):
        seen = {}
        with mock.patch.object(doctor, "run", lambda cfg, **kw: seen.update(kw) or 0), \
                mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "doctor", "--layers", "--quick"]):
            cli.main()
        self.assertEqual((seen["layers"], seen["quick"]), (True, True))


class CardCacheTest(KBCase):
    """只改头部不重新调用模型（流程卡按正文哈希缓存）。"""

    def sync(self):
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(cli.shutil, "which", lambda _: None):
            cli.cmd_sync(self.cfg, self.store, None)

    def card_calls(self):
        return sum(1 for r in self.llm.requests if r["kind"] == "other")

    def setUp(self):
        super().setUp()
        self.r = process_source(self.cfg, self.store, self.write("a.md", self.doc(extra=CODE)), Options(category="dev"))
        self.sync()
        self.ready = self.cfg.path("ready") / "dev" / (self.root / self.r["path"]).name
        self.cards = self.cfg.path("ready") / ".cards"

    def test_card_is_cached_by_body_hash(self):
        self.assertEqual(self.card_calls(), 1)
        files = list(self.cards.glob("*.json"))
        self.assertEqual(len(files), 1)
        body = pipeline.read_frontmatter(self.root / self.r["path"])[1]
        import hashlib
        sha = hashlib.sha256(body.encode()).hexdigest()
        self.assertEqual(files[0].stem, sha[:32])
        self.assertIn(f"body_sha256: {sha}", self.ready.read_text(encoding="utf-8"))

    def test_header_only_change_does_not_call_the_model(self):
        before = self.ready.read_bytes()
        manage.edit_item(self.cfg, self.store, self.r["id"], tags=["只改了标签"], note="只改了备注")
        self.sync()
        self.assertEqual(self.card_calls(), 1)
        self.assertEqual(self.ready.read_bytes(), before)          # 标签、备注不在检索文件里（T37）：一个字节都不变
        manage.edit_item(self.cfg, self.store, self.r["id"], title="只改了标题")
        self.sync()
        self.assertEqual(self.card_calls(), 1)
        self.assertIn("只改了标题", self.ready.read_text(encoding="utf-8"))      # 标题在里面：输出照样更新，流程卡沿用
        self.sync()
        self.assertEqual(self.card_calls(), 1)

    def test_move_to_another_category_reuses_the_card(self):
        manage.move_item(self.cfg, self.store, self.r["id"], "deploy")
        self.sync()
        self.assertEqual(self.card_calls(), 1)
        self.assertFalse(self.ready.exists())
        self.assertTrue((self.cfg.path("ready") / "deploy" / self.ready.name).is_file())
        self.assertEqual(len(list(self.cards.glob("*.json"))), 1)

    def test_body_change_calls_the_model_and_prunes_old_card(self):
        old = {f.name for f in self.cards.glob("*.json")}
        manage.edit_item(self.cfg, self.store, self.r["id"], body="# 新正文\n\n" + "换了内容。" * 40)
        self.sync()
        self.assertEqual(self.card_calls(), 2)
        now = {f.name for f in self.cards.glob("*.json")}
        self.assertEqual(len(now), 1)
        self.assertFalse(now & old)

    def test_private_cards_stay_in_the_private_directory(self):
        self.cfg["llm"]["local"] = dict(self.cfg["llm"]["external"])
        process_source(self.cfg, self.store, self.write("p.md", self.doc("个人所得税申报")), Options(category="personal"))
        self.sync()
        self.assertEqual(len(list((self.cfg.path("ready_private") / ".cards").glob("*.json"))), 1)
        self.assertEqual(len(list(self.cards.glob("*.json"))), 1)

    def test_doctor_sees_synced_copy(self):
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep)
        self.assertNotIn("还没有同步", out.getvalue())
        manage.edit_item(self.cfg, self.store, self.r["id"], body="# 新正文\n\n" + "换了内容。" * 40)
        with contextlib.redirect_stdout(out):
            doctor.check_layers(self.cfg, rep)
        self.assertIn("1 篇入库或修改后还没有同步", out.getvalue())
