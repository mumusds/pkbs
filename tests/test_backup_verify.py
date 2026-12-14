"""T6d：备份之后验证能不能恢复。规格：docs/04-PIPELINE.md 9.4。"""
import contextlib
import io
import json
import os
import sys
import tarfile
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import backup, pipeline
from kb.pipeline import Options, process_source
from tests.support import KBCase
from tests.test_server import ServerCase


def note(n):
    return f"# 第 {n} 篇 venv 笔记\n\n" + f"这是第 {n} 篇讲 venv 的笔记，内容各不相同，编号 {n * 7919}。" * 12 + "\n"


def rewrite(src, dst, change):
    """把一个备份包重新打一遍。change(name, data) 返回新的内容，返回 None 就去掉这个成员。"""
    with tarfile.open(src, "r:gz") as old, tarfile.open(dst, "w:gz") as new:
        for m in old:
            if not m.isfile():
                new.addfile(m)
                continue
            data = change(m.name, old.extractfile(m).read())
            if data is None:
                continue
            m.size = len(data)
            new.addfile(m, io.BytesIO(data))
    return dst


class VerifyCase(KBCase):
    def fill(self, n=3):
        self.docs = [process_source(self.cfg, self.store, self.write(f"n{i}.md", note(i)), Options(category="dev", no_llm=True))
                     for i in range(1, n + 1)]
        for r in self.docs:
            self.assertEqual(r["status"], "archived")
        return self.docs

    def broken(self, change, name="broken.tar.gz"):
        good = backup.create(self.cfg, self.store, check=False)["file"]
        return rewrite(good, Path(self.tmp.name) / name, change)


class VerifyTest(VerifyCase):
    def test_verify_ok(self):
        self.fill()
        out = backup.create(self.cfg, self.store)
        self.assertTrue(out["verified"])
        self.assertEqual(out["check"]["problems"], [])
        self.assertEqual(out["check"]["docs"], 3)
        self.assertEqual(out["check"]["files"], out["files"])                    # 都不算清单 backup.json（T48）
        self.assertTrue(out["message"].endswith(f"已验证：{out['check']['files']} 个文件，3 篇文档"))
        last = backup.last(self.store)
        self.assertEqual((last["verified"], last["problems"]), (True, 0))
        self.assertEqual(backup.verify(out["file"])["ok"], True)
        self.assertEqual(list(Path(out["file"]).parent.glob("*.part")), [])

    def test_no_verify(self):
        self.fill(1)
        with mock.patch.object(backup, "verify", side_effect=AssertionError("不该验证")):
            out = backup.create(self.cfg, self.store, check=False)
        self.assertNotIn("verified", out)
        self.assertNotIn("已验证", out["message"])
        last = backup.last(self.store)
        self.assertNotIn("verified", last)
        self.assertNotIn("problems", last)

    def test_verify_truncated(self):
        self.fill()
        good = Path(backup.create(self.cfg, self.store, check=False)["file"])
        cut = Path(self.tmp.name) / "cut.tar.gz"
        cut.write_bytes(good.read_bytes()[: good.stat().st_size // 2])
        res = backup.verify(cut)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["problems"]), 1)
        self.assertIn("压缩包读不完", res["problems"][0])
        res = backup.verify(Path(self.tmp.name) / "nothing.tar.gz")
        self.assertIn("找不到备份文件", res["problems"][0])
        junk = Path(self.tmp.name) / "junk.tar.gz"
        junk.write_bytes(b"this is not a tarball at all")
        self.assertIn("压缩包读不完", backup.verify(junk)["problems"][0])

    def test_verify_missing_doc(self):
        docs = self.fill()
        gone = docs[1]["path"]
        res = backup.verify(self.broken(lambda name, data: None if name == gone else data))
        self.assertFalse(res["ok"])
        self.assertEqual(res["problems"], [f"已入库的文档 {docs[1]['id']} 不在包里：{gone}"])
        self.assertEqual(res["docs"], 3)

    def test_verify_bad_state(self):
        self.fill()
        res = backup.verify(self.broken(lambda name, data: b"\x00garbage, not sqlite" * 50 if name.endswith("state.db") else data))
        self.assertFalse(res["ok"])
        self.assertIn("状态库打不开", res["problems"][0])
        res = backup.verify(self.broken(lambda name, data: None if name.endswith("state.db") else data, "nostate.tar.gz"))
        self.assertIn("包里没有状态库", res["problems"][0])

    def test_verify_source_changed(self):
        docs = self.fill()
        src = pipeline.read_frontmatter(self.root / docs[0]["path"])[0]["source_file"]
        res = backup.verify(self.broken(lambda name, data: b"tampered" if name == src else data))
        self.assertFalse(res["ok"])
        self.assertEqual(res["problems"], [f"原件的内容和文件名里的哈希对不上：{src}（文档 {docs[0]['path']}）"])
        res = backup.verify(self.broken(lambda name, data: None if name == src else data, "nosrc.tar.gz"))
        self.assertEqual(res["problems"], [f"原件不在包里：{src}（文档 {docs[0]['path']}）"])
        out = backup.create(self.cfg, self.store, with_sources=False)             # 不带原件的备份：不查原件
        self.assertTrue(out["verified"], out["check"]["problems"])

    def test_verify_manifest_and_unsafe_members(self):
        self.fill(1)
        res = backup.verify(self.broken(lambda name, data: None if name == "backup.json" else data))
        self.assertIn("没有清单文件", res["problems"][0])
        res = backup.verify(self.broken(lambda name, data: json.dumps({**json.loads(data), "format": 99}).encode()
                                        if name == "backup.json" else data, "newer.tar.gz"))
        self.assertIn("更新版本的 kb 生成的", res["problems"][0])
        good = backup.create(self.cfg, self.store, check=False)["file"]
        evil = Path(self.tmp.name) / "evil.tar.gz"
        with tarfile.open(good, "r:gz") as old, tarfile.open(evil, "w:gz") as new:
            for m in old:
                new.addfile(m, old.extractfile(m) if m.isfile() else None)
            info = tarfile.TarInfo("../outside.txt")
            info.size = 1
            new.addfile(info, io.BytesIO(b"x"))
            link = tarfile.TarInfo("link")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            new.addfile(link)
        res = backup.verify(evil)
        self.assertEqual(len(res["problems"]), 2)
        self.assertIn("../outside.txt", res["problems"][0])
        self.assertFalse((Path(self.tmp.name) / "outside.txt").exists())          # 什么都没解出来

    def test_failed_verify_keeps_archive_and_old_backups(self):
        self.fill(1)
        first = backup.create(self.cfg, self.store, keep=1)
        with mock.patch("kb.backup.datetime") as dt, \
                mock.patch.object(backup, "verify", return_value={"ok": False, "files": 5, "docs": 1, "problems": ["甲", "乙"]}):
            dt.datetime.now.return_value.strftime.return_value = "20990101-000000"
            out = backup.create(self.cfg, self.store, keep=1)
        self.assertFalse(out["verified"])
        self.assertTrue(out["message"].endswith("验证没过：2 个问题"))
        self.assertTrue(Path(out["file"]).is_file())                              # 有问题的包留着给人看
        self.assertTrue(Path(first["file"]).is_file())                            # 上一份好的也没被清掉
        self.assertEqual(out["dropped"], 0)
        last = backup.last(self.store)
        self.assertEqual((last["verified"], last["problems"]), (False, 2))


class VerifyCliTest(VerifyCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            with mock.patch.object(sys, "argv", ["kb", *argv]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main()
        finally:
            os.chdir(cwd)
        return code, out.getvalue(), err.getvalue()

    def test_cli(self):
        self.fill()
        code, out, err = self.run_cli("backup")
        self.assertEqual(code, 0, err)
        self.assertRegex(out.strip().split("\n")[-1], r"^已验证：\d+ 个文件，3 篇文档$")
        archive = backup.last(self.store)["file"]
        code, out, _ = self.run_cli("backup", "--no-verify")
        self.assertEqual(code, 0)
        self.assertNotIn("已验证", out)
        before = sorted(Path(archive).parent.iterdir())
        code, out, _ = self.run_cli("backup", "--verify", archive)
        self.assertEqual(code, 0)
        self.assertRegex(out.strip(), r"^已验证：\d+ 个文件，3 篇文档$")
        self.assertEqual(sorted(Path(archive).parent.iterdir()), before)           # 只验证，不做新的备份
        gone = self.docs[0]["path"]
        bad = rewrite(archive, Path(self.tmp.name) / "bad.tar.gz", lambda name, data: None if name == gone else data)
        code, out, _ = self.run_cli("backup", "--verify", str(bad))
        self.assertEqual(code, 1)
        self.assertIn(f"[问题] 已入库的文档 {self.docs[0]['id']} 不在包里", out)
        self.assertEqual(out.strip().split("\n")[-1], "验证没过：1 个问题")
        self.assertTrue(bad.is_file())
        with mock.patch.object(backup, "verify", return_value={"ok": False, "files": 5, "docs": 3, "problems": ["坏了"]}):
            code, out, _ = self.run_cli("backup")
        self.assertEqual(code, 1)
        self.assertEqual(out.strip().split("\n")[-1], "验证没过：1 个问题")


class VerifyApiTest(ServerCase):
    def test_overview_shows_verification(self):
        self.assertIsNone(self.call("GET", "/v1/admin/overview")[1]["last_backup"])
        backup.create(self.cfg, self.store, check=False)
        last = self.call("GET", "/v1/admin/overview")[1]["last_backup"]
        self.assertEqual(set(last), {"at", "file", "size"})                        # 没验证过：两个字段都没有
        backup.create(self.cfg, self.store)
        last = self.call("GET", "/v1/admin/overview")[1]["last_backup"]
        self.assertEqual((last["verified"], last["problems"]), (True, 0))


# ---- T23：再加两项（抽查文档、保险箱的结构）和 kb backup --verify --vault。规格：docs/04-PIPELINE.md 10.10 ----

PW = "correct horse battery"
SECRETS = {"路由器": "root / 独一无二的明文-hunter2", "公司 VPN": "alice / 另一段明文-swordfish"}


def code_note(n):
    return note(n) + f"\n```bash\nexport KB_N={n}\nkb status\n```\n"


class DocSampleTest(VerifyCase):
    def fill_code(self, n=3):
        self.docs = [process_source(self.cfg, self.store, self.write(f"c{i}.md", code_note(i)), Options(category="dev", no_llm=True))
                     for i in range(1, n + 1)]
        return self.docs

    def test_ok_and_checked(self):
        self.fill_code(3)
        res = backup.verify(backup.create(self.cfg, self.store, check=False)["file"])
        self.assertEqual((res["ok"], res["problems"], res["checked"]), (True, [], {"docs": 3, "vault_items": 0, "vault_opened": None}))

    def test_changed_code_block_is_reported_with_its_id(self):
        docs = self.fill_code(3)
        victim = sorted(docs, key=lambda r: r["id"])[1]
        path = self.store.get(victim["id"])["doc_path"]
        bad = self.broken(lambda name, data: data.replace(b"kb status", b"kb statuz") if name == path else data)
        res = backup.verify(bad)
        self.assertFalse(res["ok"])
        self.assertEqual(res["problems"], [f"文档 {victim['id']} 的代码块和入库时不一样了（指纹对不上）：{path}"])
        # 正文别处改了字、代码块没动：这一项不报（它只管代码块）
        ok = self.broken(lambda name, data: data.replace("内容各不相同".encode(), "内容各不一样".encode()) if name == path else data, "prose.tar.gz")
        self.assertTrue(backup.verify(ok)["ok"])

    def test_unreadable_head(self):
        docs = self.fill_code(2)
        path = self.store.get(docs[0]["id"])["doc_path"]
        bad = self.broken(lambda name, data: data.replace(b"---\n", b"+++\n", 1) if name == path else data)
        self.assertIn(f"文档 {docs[0]['id']} 的头部读不出来：{path}", backup.verify(bad)["problems"])
        bad = self.broken(lambda name, data: b"\xff\xfe" + data if name == path else data, "bin.tar.gz")
        self.assertIn(f"文档 {docs[0]['id']} 读不出来（不是 UTF-8 文本）：{path}", backup.verify(bad)["problems"])

    def test_sample_is_twenty_evenly_spaced_and_stable(self):
        rows = [(f"{i:010x}", f"dev/d{i}.md") for i in range(57)]
        names = {p for _, p in rows} - {"dev/d3.md"}
        a = backup.sample_docs(list(reversed(rows)), names)
        self.assertEqual(a, backup.sample_docs(rows, names))                   # 和传进来的顺序无关
        self.assertEqual(len(a), 20)
        self.assertEqual(a, sorted(a))
        have = sorted(r for r in rows if r[1] in names)
        self.assertEqual(a, [have[k * 56 // 20] for k in range(20)])
        self.assertEqual((a[0], a[-1]), (have[0], have[53]))
        self.assertEqual(backup.sample_docs(rows[:20], {p for _, p in rows}), rows[:20])   # 不到 20 篇全查

    def test_only_sampled_documents_are_read(self):
        docs = self.fill_code(4)
        victim = sorted(d["id"] for d in docs)[3]
        path = self.store.get(victim)["doc_path"]
        bad = self.broken(lambda name, data: data.replace(b"kb status", b"kb statuz") if name == path else data)
        with mock.patch.object(backup, "DOC_SAMPLE", 2):                       # 4 篇里取第 1、3 篇：第 4 篇不在里面
            res = backup.verify(bad)
        self.assertEqual((res["ok"], res["checked"]["docs"]), (True, 2))
        self.assertFalse(backup.verify(bad)["ok"])

    def test_missing_saved_image(self):
        docs = self.fill_code(1)
        meta = pipeline.read_frontmatter(self.root / self.store.get(docs[0]["id"])["doc_path"])[0]
        src = self.root / meta["source_file"]
        folder = src.with_name(src.name.split(".", 1)[0] + ".assets")
        folder.mkdir()
        (folder / "a.png").write_bytes(b"png-a")
        (folder / "b.png").write_bytes(b"png-b")
        (folder / "index.json").write_text(json.dumps({"version": 1, "page": "", "images": {
            "https://x/a.png": {"file": "a.png"}, "https://x/b.png": {"file": "b.png"}, "https://x/c.png": {"error": "403"}}}), encoding="utf-8")
        good = backup.create(self.cfg, self.store, check=False)["file"]
        self.assertTrue(backup.verify(good)["ok"])
        rel = folder.relative_to(self.root).as_posix()
        bad = rewrite(good, Path(self.tmp.name) / "noimg.tar.gz", lambda name, data: None if name == f"{rel}/b.png" else data)
        self.assertEqual(backup.verify(bad)["problems"], [f"文档 {docs[0]['id']} 有 1 张存在本地的图片不在包里：{rel}/b.png"])
        nosrc = backup.create(self.cfg, self.store, check=False, with_sources=False, out=str(Path(self.tmp.name) / "nosrc"))["file"]
        self.assertTrue(backup.verify(nosrc)["ok"])                            # 不带原件的备份不查这一条


class VaultCase(VerifyCase):
    def setUp(self):
        super().setUp()
        from kb import vault
        try:
            import nacl  # noqa: F401
        except ImportError:                    # 只有没装 PyNaCl 才跳过；别的错是真错
            self.skipTest("没有安装 PyNaCl")
        self.rec, _, self.keys = vault.create(PW)
        self.vault = vault
        vault.init(self.store, self.rec)
        self.ids = {}
        for i, (label, text) in enumerate(SECRETS.items()):
            vid = vault.new_id()
            body = vault.encrypt(self.keys, vid, text) if i else vault.seal(self.rec["pubkey"], vid, text)    # 两种封装各一条
            vault.put(self.store, {**body, "label": label})
            self.ids[label] = vid

    def sql(self, q, *args):
        self.store._db.execute(q, args)
        self.store._db.commit()

    def pack(self, name="v"):
        return backup.create(self.cfg, self.store, check=False, out=str(Path(self.tmp.name) / name))["file"]


class VaultStructureTest(VaultCase):
    def test_ok(self):
        self.fill(1)
        res = backup.verify(self.pack())
        self.assertEqual((res["ok"], res["problems"], res["checked"]), (True, [], {"docs": 1, "vault_items": 2, "vault_opened": None}))

    def test_bad_items(self):
        a, b = self.ids["路由器"], self.ids["公司 VPN"]
        self.sql("UPDATE vault_items SET ct = ? WHERE id = ?", "不是 base64!!", a)
        self.sql("UPDATE vault_items SET wrapped_dek = substr(wrapped_dek, 1, 40) WHERE id = ?", b)      # 长度不对
        res = backup.verify(self.pack())
        self.assertEqual(sorted(res["problems"]), sorted([f"保险箱的条目 {a}（路由器）有问题：ct 的格式不对",
                                                          f"保险箱的条目 {b}（公司 VPN）有问题：wrapped_dek 的格式不对"]))
        self.assertEqual(res["checked"]["vault_items"], 2)

    def test_wrong_wrap_and_short_ct(self):
        a, b = self.ids["路由器"], self.ids["公司 VPN"]
        self.sql("UPDATE vault_items SET wrap = 'plain' WHERE id = ?", a)
        self.sql("UPDATE vault_items SET ct = 'AAAA' WHERE id = ?", b)
        got = " ".join(backup.verify(self.pack())["problems"])
        self.assertIn(f"{a}（路由器）有问题：wrap 不是 ak 或 seal", got)
        self.assertIn(f"{b}（公司 VPN）有问题：ct 的格式不对", got)

    def test_record_missing_field_or_broken(self):
        rec = json.loads(self.store.vault_keys()["record"])
        del rec["wrapped_sk"]
        rec["pubkey"] = "AAAA"
        self.sql("UPDATE vault_keys SET record = ? WHERE id = 1", json.dumps(rec))
        self.assertEqual(backup.verify(self.pack("a"))["problems"], ["保险箱的密钥记录有问题：pubkey 的格式不对", "保险箱的密钥记录有问题：缺少 wrapped_sk"])
        self.sql("UPDATE vault_keys SET record = ? WHERE id = 1", "{坏的")
        self.assertEqual(backup.verify(self.pack("b"))["problems"], ["保险箱的密钥记录有问题：不是合法的 JSON"])

    def test_items_without_keys(self):
        self.sql("DELETE FROM vault_keys")
        self.assertEqual(backup.verify(self.pack())["problems"], ["保险箱里有 2 条内容，但没有密钥记录：这些内容解不开"])

    def test_structure_check_never_decrypts(self):
        with mock.patch.object(self.vault, "unlock", side_effect=AssertionError("不该解锁")), \
                mock.patch.object(self.vault, "decrypt", side_effect=AssertionError("不该解密")):
            self.assertTrue(backup.verify(self.pack())["ok"])


class VaultOpenTest(VaultCase, VerifyCliTest):
    def cli(self, *argv, pw=PW):
        asked = []
        with mock.patch("getpass.getpass", side_effect=lambda prompt="": (asked.append(prompt), pw)[1]):
            code, out, err = self.run_cli(*argv)
        return code, out, err, asked

    def assert_no_secrets(self, *texts):
        for t in texts:
            for secret in (PW, *SECRETS.values(), "hunter2", "swordfish"):
                self.assertNotIn(secret, t)

    def test_right_password_opens_everything(self):
        self.fill(1)
        f = self.pack()
        self.assertEqual(backup.verify_vault(f, PW), {"ok": True, "items": 2, "opened": 2, "problems": []})
        code, out, err, asked = self.cli("backup", "--verify", f, "--vault")
        self.assertEqual((code, asked), (0, ["保险箱的主密码（不显示）："]), err)
        self.assertIn("保险箱：2 条都能用这个主密码解开。", out)
        self.assertTrue(out.strip().endswith("已验证：" + out.strip().rsplit("已验证：", 1)[1]))
        self.assert_no_secrets(out, err)

    def test_wrong_password(self):
        f = self.pack()
        res = backup.verify_vault(f, "wrong password 123")
        self.assertEqual((res["ok"], res["opened"], res["problems"]), (False, 0, ["主密码不对，或密钥记录损坏"]))
        code, out, err, _ = self.cli("backup", "--verify", f, "--vault", pw="wrong password 123")
        self.assertEqual(code, 1)
        self.assertIn("[问题] 主密码不对，或密钥记录损坏", out)
        self.assertNotIn("wrong password 123", out + err)
        self.assert_no_secrets(out, err)

    def test_one_broken_item_is_listed(self):
        a = self.ids["公司 VPN"]
        ct = self.store.vault_item(a)["ct"]
        flipped = ct[:20] + ("A" if ct[20] != "A" else "B") + ct[21:]          # 还是合法的 base64、长度也对：结构检查看不出来
        self.sql("UPDATE vault_items SET ct = ? WHERE id = ?", flipped, a)
        f = self.pack()
        self.assertTrue(backup.verify(f)["ok"])
        res = backup.verify_vault(f, PW)
        self.assertEqual((res["ok"], res["items"], res["opened"], res["problems"]), (False, 2, 1, [f"保险箱的条目 {a}（公司 VPN）解不开"]))
        code, out, err, _ = self.cli("backup", "--verify", f, "--vault")
        self.assertEqual(code, 1)
        self.assertIn(f"[问题] 保险箱的条目 {a}（公司 VPN）解不开", out)
        self.assert_no_secrets(out, err)

    def test_nothing_is_left_on_disk(self):
        import tempfile
        f = self.pack()
        before = set(Path(tempfile.gettempdir()).glob("kb-verify-*"))
        backup.verify_vault(f, PW)
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("kb-verify-*")), before)

    def test_password_is_never_asked_without_the_flag_or_for_an_empty_vault(self):
        f = self.pack()
        code, out, err, asked = self.cli("backup", "--verify", f)
        self.assertEqual((code, asked), (0, []))
        self.sql("DELETE FROM vault_items")
        code, out, err, asked = self.cli("backup", "--verify", self.pack("empty"), "--vault")
        self.assertEqual((code, asked), (0, []))
        self.assertIn("保险箱是空的", out)
        code, out, err, asked = self.cli("backup", "--vault")                  # 只能和 --verify 一起用
        self.assertEqual((code, asked), (1, []))
        self.assertIn("--vault 要和 --verify <文件> 一起用", err)

    def test_missing_pynacl_says_how_to_install_before_asking(self):
        from kb.search import KBError
        f = self.pack()
        with mock.patch.object(self.vault, "_nacl", side_effect=KBError('命令行里解锁保险箱需要 PyNaCl：pip install pynacl（或在程序目录里 pip install ".[vault]"）')):
            code, out, err, asked = self.cli("backup", "--verify", f, "--vault")
        self.assertEqual((code, asked), (1, []))
        self.assertIn("pip install pynacl", err)

    def test_no_password_option_or_env(self):
        with self.assertRaises(SystemExit):                                    # 没有从命令行给主密码的选项
            self.cli("backup", "--verify", "x", "--vault", "--password", PW)
        with mock.patch.dict(os.environ, {"KB_VAULT_PASSWORD": PW, "KB_PASSWORD": PW}):      # 环境变量也不认：照样在终端里问
            code, out, err, asked = self.cli("backup", "--verify", self.pack(), "--vault", pw="wrong password 123")
        self.assertEqual((code, len(asked)), (1, 1))
