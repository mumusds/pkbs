"""T67：`kb doctor --fix`——收紧已有库的权限，把旧写法的拦下原因换成新写法。规格：docs/10 的 T67。"""
from __future__ import annotations

import contextlib
import io
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from kb import backup, doctor, fix, sensitive
from kb.pipeline import Options, process_source, read_frontmatter
from tests.support import KBCase

POSIX = os.name == "posix"
PW = sensitive.LABELS["password"]


def old_mask(t: str) -> str:
    """T62 之前密码的写法（长度超过 8 的）：前 4 后 2。"""
    return t[:4] + "*" * min(len(t) - 6, 12) + t[-2:]


def new_mask(t: str) -> str:
    return t[:1] + "*" * min(len(t) - 1, 12)


def mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


def quiet(fn, *a, **k):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        res = fn(*a, **k)
    return res, out.getvalue()


class RemaskTest(unittest.TestCase):
    HEAD = "含敏感信息，已拦下，没有发往任何模型："

    def test_every_length(self):
        for n in range(9, 30):                                             # 9 是旧写法的最短长度；18 起星号到顶
            pw = ("Zx9" + "abcdefghijklmnopqrstuvwxyz0123456789")[:n]
            old = f"{self.HEAD}{PW} 1 处（{PW} {old_mask(pw)}）"
            new, changed, unsure = fix.remask(old)
            self.assertEqual((new, changed, unsure), (f"{self.HEAD}{PW} 1 处（{PW} {new_mask(pw)}）", 1, 0), n)
            self.assertEqual(fix.remask(new), (new, 0, 0), n)              # 再跑一遍什么都不改

    def test_matches_what_is_written_today(self):
        """换出来的和现在入库时写的一字不差。"""
        for pw in ("ab12cd34ef", "Sup3rS3cretPassw0rd9"):
            [f] = sensitive.scan(f"password={pw}", sensitive.DEFAULT_RULES)
            now = self.HEAD + sensitive.summarize([f])
            self.assertEqual(fix.remask(now.replace(f.masked, old_mask(pw)))[0], now)

    def test_other_kinds_untouched(self):
        text = (f"{self.HEAD}接口密钥 2 处、{PW} 2 处、连接串 1 处（接口密钥 sk-a************23，{PW} Sup3************d9，"
                f"接口密钥 AKIA************OP，{PW} a*******，连接串 mysql://root:****@10.0.0.5）")
        new, changed, unsure = fix.remask(text)
        self.assertEqual((changed, unsure), (1, 0))
        self.assertEqual(new, text.replace("Sup3************d9", "S************"))

    def test_last_example_before_etc(self):
        text = f"{PW} 7 处（{PW} abcd****yz，{PW} qwer*****ty 等）"
        self.assertEqual(fix.remask(text), (f"{PW} 7 处（{PW} a*********，{PW} q**********  等）".replace("  等", " 等"), 2, 0))

    def test_unsure_left_alone(self):
        for odd in ("abcd**yz", "ab*cd*ef", "abcd*************yz"):        # 两个星号、星号不连着、十三个星号：都不是写得出来的样子
            text = f"{PW} 1 处（{PW} {odd}）"
            self.assertEqual(fix.remask(text), (text, 0, 1), odd)

    def test_plain_text_untouched(self):
        for text in ("", "标题太短", f"正文里提到了“{PW} abcd****yz”这样的字", "私密内容，但没有配置本地模型；未向任何接口发送"):
            self.assertEqual(fix.remask(text), (text, 0, 0), text)


class FixReasonsTest(KBCase):
    PW1, PW2 = "Sup3rS3cretPassw0rd9", "ab12cd34ef"

    def hold(self, name: str, pw: str) -> dict:
        res = process_source(self.cfg, self.store, self.write(name, self.doc(extra=f"password={pw}")), Options())
        self.assertEqual(res["status"], "blocked_sensitive")
        return res

    def age(self, item_id: str, pw: str, head: bool = True) -> tuple[str, Path]:
        """把这一条改回旧写法。返回 (现在的写法, 文档路径)。"""
        row = self.store.get(item_id)
        now, path = row["reasons"], self.cfg.root / row["doc_path"]
        self.assertIn(new_mask(pw), now)
        self.store.set_fields(item_id, reasons=now.replace(new_mask(pw), old_mask(pw)))
        if head:
            text = path.read_text(encoding="utf-8")
            path.write_text(text.replace(new_mask(pw), old_mask(pw)), encoding="utf-8")
            self.assertIn(old_mask(pw), read_frontmatter(path)[0]["review_reasons"][0])
        return now, path

    def test_store_and_head(self):
        a, b = self.hold("a.md", self.PW1), self.hold("b.md", self.PW2)
        ok = process_source(self.cfg, self.store, self.write("c.md", self.doc("别的文档")), Options())
        now_a, path_a = self.age(a["id"], self.PW1)
        now_b, path_b = self.age(b["id"], self.PW2, head=False)             # 只有状态库里是旧的
        body = path_a.read_text(encoding="utf-8").split("---", 2)[2]
        before = self.store.get(ok["id"])["reasons"]
        res, out = quiet(fix.fix_reasons, self.cfg, self.store)
        self.assertEqual(res, {"items": 2, "docs": 1, "spots": 2, "unsure": 0})
        self.assertEqual((self.store.get(a["id"])["reasons"], self.store.get(b["id"])["reasons"]), (now_a, now_b))
        self.assertEqual(read_frontmatter(path_a)[0]["review_reasons"], [now_a])
        self.assertEqual(path_a.read_text(encoding="utf-8").split("---", 2)[2], body)      # 正文不动
        self.assertEqual(self.store.get(ok["id"])["reasons"], before)
        self.assertEqual(out.count("[已改]"), 2)
        for pw in (self.PW1, self.PW2):
            self.assertNotIn(pw[1:4], out)                                   # 打印的时候不把旧片段带出来
        res, out = quiet(fix.fix_reasons, self.cfg, self.store)
        self.assertEqual((res, out), ({"items": 0, "docs": 0, "spots": 0, "unsure": 0}, ""))

    def test_only_head_is_old(self):
        a = self.hold("a.md", self.PW1)
        now, path = self.age(a["id"], self.PW1)
        self.store.set_fields(a["id"], reasons=now)
        res, out = quiet(fix.fix_reasons, self.cfg, self.store)
        self.assertEqual(res, {"items": 0, "docs": 1, "spots": 1, "unsure": 0})
        self.assertEqual(read_frontmatter(path)[0]["review_reasons"], [now])
        self.assertIn("文档头里的拦下原因", out)

    def test_unsure_counted_once_and_doc_gone(self):
        a, b = self.hold("a.md", self.PW1), self.hold("b.md", self.PW2)
        row = self.store.get(a["id"])
        odd = row["reasons"].replace(new_mask(self.PW1), "Sup3**d9")
        self.store.set_fields(a["id"], reasons=odd)
        path = self.cfg.root / row["doc_path"]
        path.write_text(path.read_text(encoding="utf-8").replace(new_mask(self.PW1), "Sup3**d9"), encoding="utf-8")
        now_b, path_b = self.age(b["id"], self.PW2)
        path_b.unlink()                                                      # 文档不在了：只改状态库，不报错
        res, _ = quiet(fix.fix_reasons, self.cfg, self.store)
        self.assertEqual(res, {"items": 1, "docs": 0, "spots": 1, "unsure": 1})
        self.assertEqual(self.store.get(a["id"])["reasons"], odd)
        self.assertEqual(self.store.get(b["id"])["reasons"], now_b)


@unittest.skipUnless(POSIX, "Windows 上没有这些权限位")
class FixPermsTest(KBCase):
    def loosen(self) -> dict[str, Path]:
        state = self.cfg.path("state")
        d = state.parent
        (d / "trash" / "x").mkdir(parents=True)
        (d / "trash" / "x" / "doc.md").write_text("x", encoding="utf-8")
        (d / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        baks = self.root / "backups"
        baks.mkdir()
        pack = baks / f"{backup.PREFIX}20250101-000000.tar.gz"
        pack.write_bytes(b"x")
        other = baks / "notes.txt"
        other.write_text("x", encoding="utf-8")
        lib = self.cfg.path("library")
        lib.mkdir(parents=True, exist_ok=True)
        doc = lib / "a.md"
        doc.write_text("x", encoding="utf-8")
        wal = Path(str(state) + "-wal")
        wal.touch()
        for p, m in ((d, 0o755), (d / "trash", 0o755), (d / "trash" / "x", 0o750), (d / "trash" / "x" / "doc.md", 0o644), (state, 0o644),
                     (wal, 0o664), (d / "run.sh", 0o755), (baks, 0o755), (pack, 0o644), (other, 0o644), (lib, 0o755), (doc, 0o644), (self.root, 0o755)):
            os.chmod(p, m)
        return {"dir": d, "state": state, "wal": wal, "baks": baks, "pack": pack, "other": other, "lib": lib, "doc": doc}

    def modes(self, p: dict[str, Path]) -> dict[str, int]:
        d = p["dir"]
        return {"dir": mode(d), "trash": mode(d / "trash"), "x": mode(d / "trash" / "x"), "doc.md": mode(d / "trash" / "x" / "doc.md"),
                "state": mode(p["state"]), "wal": mode(p["wal"]), "run.sh": mode(d / "run.sh"), "baks": mode(p["baks"]), "pack": mode(p["pack"]),
                "other": mode(p["other"]), "lib": mode(p["lib"]), "doc": mode(p["doc"]), "root": mode(self.root)}

    def test_tightens_state_and_backups_only(self):
        p = self.loosen()
        before = self.modes(p)
        done, skipped = fix.fix_perms(self.cfg, backup.backup_dir(self.cfg))
        self.assertEqual(skipped, [])
        self.assertEqual(self.modes(p), {**before, "dir": 0o700, "trash": 0o700, "x": 0o700, "doc.md": 0o600, "state": 0o600, "wal": 0o600,
                                         "run.sh": 0o700, "baks": 0o700, "pack": 0o600})       # 备份目录里别的文件、知识库目录、文档不动
        self.assertIn(".kb/state.db 0644 → 0600", done)
        self.assertIn("backups 0755 → 0700", done)
        self.assertEqual(len(done), 9)
        self.assertEqual(fix.fix_perms(self.cfg, backup.backup_dir(self.cfg)), ([], []))       # 第二遍没有要改的
        rep = doctor.Report()
        _, out = quiet(doctor.check_private, self.cfg, rep, backup.backup_dir(self.cfg))
        self.assertEqual((rep.warn, out), (0, ""))                                              # kb doctor 不再提醒

    def test_without_fix_nothing_changes_and_hint(self):
        p = self.loosen()
        before = self.modes(p)
        rep = doctor.Report()
        _, out = quiet(doctor.check_private, self.cfg, rep, backup.backup_dir(self.cfg))
        self.assertEqual(self.modes(p), before)
        self.assertEqual(rep.warn, 2)
        self.assertEqual(out.count("chmod 700"), 2)
        self.assertEqual(out.count("运行 kb doctor --fix 可以自动处理"), 1)                     # 两条提醒后面只说一次

    def test_not_owner_is_skipped(self):
        p = self.loosen()
        with mock.patch("kb.fix.os.geteuid", return_value=os.geteuid() + 1):
            done, skipped = fix.fix_perms(self.cfg, backup.backup_dir(self.cfg))
        self.assertEqual(done, [])
        self.assertIn(".kb", skipped)
        self.assertEqual(mode(p["dir"]), 0o755)

    def test_symlink_not_followed(self):
        p = self.loosen()
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir(mode=0o755)
        os.chmod(outside, 0o755)
        (outside / "f").write_text("x", encoding="utf-8")
        os.chmod(outside / "f", 0o644)
        os.symlink(outside, p["dir"] / "link")
        fix.fix_perms(self.cfg, backup.backup_dir(self.cfg))
        self.assertEqual((mode(outside), mode(outside / "f")), (0o755, 0o644))

    def test_windows_does_nothing(self):
        p = self.loosen()
        with mock.patch("kb.fix.os.name", "nt"):
            self.assertEqual(fix.fix_perms(self.cfg, backup.backup_dir(self.cfg)), ([], []))
            _, out = quiet(fix.run, self.cfg, None)
        self.assertEqual(mode(p["dir"]), 0o755)
        self.assertIn("这个系统上不用改", out)


class CliTest(KBCase):
    def cli(self, *argv, toml: str = ""):
        if toml:
            p = self.root / "kb.toml"
            p.write_text(p.read_text(encoding="utf-8") + toml, encoding="utf-8")
        out = io.StringIO()
        with mock.patch("sys.argv", ["kb", "--config", str(self.root / "kb.toml"), "doctor", *argv]), contextlib.redirect_stdout(out):
            from kb.__main__ import main
            return main(), out.getvalue()

    def test_fix_runs_only_the_two_things(self):
        res = process_source(self.cfg, self.store, self.write("a.md", self.doc(extra="password=Sup3rS3cretPassw0rd9")), Options())
        now = self.store.get(res["id"])["reasons"]
        self.store.set_fields(res["id"], reasons=now.replace(new_mask("Sup3rS3cretPassw0rd9"), old_mask("Sup3rS3cretPassw0rd9")))
        if POSIX:
            os.chmod(self.cfg.path("state").parent, 0o755)
        with mock.patch("kb.doctor.run", side_effect=AssertionError("带 --fix 时不做别的检查")):
            code, out = self.cli("--fix")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.store.get(res["id"])["reasons"], now)
        self.assertIn("换了 1 处（1 条记录、0 篇文档的头部）", out)
        if POSIX:
            self.assertEqual(mode(self.cfg.path("state").parent), 0o700)
            self.assertIn(".kb 0755 → 0700", out)
        code, out = self.cli("--fix")
        self.assertEqual(code, 0)
        self.assertIn("没有要换的", out)
        self.assertNotIn("[已改]", out)

    def test_client_only_does_permissions(self):
        state_dir = self.cfg.path("state").parent
        if POSIX:
            os.chmod(state_dir, 0o755)
        with mock.patch("kb.fix.fix_reasons", side_effect=AssertionError("客户端不碰拦下原因")), \
                mock.patch("kb.client.call", side_effect=AssertionError("--fix 不联网")):
            code, out = self.cli("--fix", toml='\n[remote]\nurl = "http://127.0.0.1:9"\ntoken = "x"\n')
        self.assertEqual(code, 0, out)
        self.assertIn("到中心机上运行 kb doctor --fix", out)
        if POSIX:
            self.assertEqual(mode(state_dir), 0o700)
