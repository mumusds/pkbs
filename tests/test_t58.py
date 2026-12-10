"""T58：安全清单（08 第 11 节）里剩下能直接修的几条。规格：docs/10 的 T58。
保险箱网页解锁后用一次续 5 分钟（F2）在 tests/test_e2e.py 的 VaultE2E。"""
import argparse
import collections
import contextlib
import hashlib
import io
import json
import os
import stat
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from kb import backup, doctor, initkb, search, server, stats
from kb.config import private_dir, private_file, shared_with_others
from kb.search import KBError
from kb.store import Store
from tests.support import KBCase
from tests.test_find_tag import doc
from tests.test_tier3 import LogCase

ROOT = Path(__file__).resolve().parent.parent
POSIX = os.name == "posix"


def mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


class LoginLimitTest(KBCase):
    """第 15 条：登录失败的计数。"""

    def setUp(self):
        super().setUp()
        self.app = server.App(self.cfg, self.store)

    def attempt(self, token, ip):
        try:
            self.app.login(token, ip)
            return 200
        except KBError as e:
            return e.code

    def test_concurrent_wrong_tokens_stop_at_ten(self):
        """同一地址同时来 30 个错的令牌：只有 10 个真的去试，其余 20 个直接 429。"""
        barrier, codes = threading.Barrier(30), []

        def slow_lookup(sha):                    # 查令牌慢一点，让 30 个请求都挤在“检查之后、记下之前”
            threading.Event().wait(0.2)          # 不用 time.sleep：下面把它换掉了（kb.server.time 就是 time 模块）
            return None

        def one():
            barrier.wait()
            codes.append(self.attempt("错的", "9.9.9.9"))
        with mock.patch.object(self.store, "token_by_sha", slow_lookup), mock.patch("kb.server.time.sleep"):
            ts = [threading.Thread(target=one) for _ in range(30)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(collections.Counter(codes), {401: 10, 429: 20})

    def test_success_gives_the_slot_back_and_leaves_no_key(self):
        tok, sha = server.new_token()
        self.store.token_add("phone", sha, "write", False)
        with mock.patch("kb.server.time.sleep"):
            self.assertEqual(self.attempt(tok, "1.1.1.1"), 200)
            self.assertNotIn("1.1.1.1", self.app._login_fail)        # 只登录成功过的地址不留在表里
            codes = [self.attempt("错的", "2.2.2.2") for _ in range(9)] + [self.attempt(tok, "2.2.2.2"), self.attempt("错的", "2.2.2.2")]
        self.assertEqual(codes, [401] * 9 + [200, 401])              # 成功的那次不占名额：第 10 次失败照样是 401
        self.assertEqual(self.attempt("错的", "2.2.2.2"), 429)

    def test_table_does_not_grow_forever(self):
        old = time.monotonic() - 1000
        self.app._login_fail = {f"10.0.{i // 256}.{i % 256}": collections.deque([old]) for i in range(5001)}
        with mock.patch("kb.server.time.sleep"):
            self.attempt("错的", "3.3.3.3")
        self.assertEqual(list(self.app._login_fail), ["3.3.3.3"])


class QueryLogTest(KBCase):
    """第 18 条：私密查找、读私密文档不把词和路径写进 .kb/queries.jsonl。"""

    def setUp(self):
        super().setUp()
        doc(self.cfg, "dev/a.md", "aaaaaa0001", "公开的一篇", ["x"])
        doc(self.cfg, "dev/secret-salary.md", "bbbbbb0001", "工资条", ["x"], private=True)
        self.log = self.cfg.path("state").parent / "queries.jsonl"

    def find(self, q, private):
        rows = [{"file": "qmd://c/" + ("dev/secret-salary.md" if private else "dev/a.md"), "score": 1,
                 "metadata": {"id": "bbbbbb0001" if private else "aaaaaa0001", "category": "dev"}}]
        with mock.patch("kb.search.shutil.which", return_value="/usr/bin/qmd"), \
                mock.patch("kb.search._qmd", lambda *a, **k: json.loads(json.dumps(rows))):
            return search.find(self.cfg, q, private=private, category="dev", fallback=False, device="phone")

    def records(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()]

    def test_private_search_keeps_only_the_count(self):
        self.find("venv 用法", private=False)
        self.find("今年的工资", private=True)
        normal, priv = self.records()
        self.assertEqual((normal["query"], normal["hits"], normal["category"]), ("venv 用法", ["aaaaaa0001"], "dev"))
        self.assertEqual(set(priv), {"ts", "device", "private", "mode", "fallback", "ms", "query"})
        self.assertEqual((priv["query"], priv["private"], priv["device"]), ("", True, "phone"))
        text = self.log.read_text(encoding="utf-8")
        self.assertNotIn("工资", text)
        self.assertNotIn("bbbbbb0001", text)
        s = stats.compute(self.cfg, self.store)
        self.assertEqual((s["searches"], s["private_searches"]), (1, 1))

    def test_private_read_keeps_no_path(self):
        search.read(self.cfg, self.store, "dev/a.md", device="phone")
        search.read(self.cfg, self.store, "dev/secret-salary.md", allow_private=True, device="phone")
        normal, priv = self.records()
        self.assertEqual(normal["read"], "dev/a.md")
        self.assertEqual(priv, {"ts": priv["ts"], "device": "phone", "read": "", "private": True})
        self.assertNotIn("secret-salary", self.log.read_text(encoding="utf-8"))
        self.assertEqual(stats.compute(self.cfg, self.store)["reads"], 2)


class StatsOldLogTest(LogCase):
    def test_private_doc_not_in_most_read(self):
        """旧日志里还有读私密文档的路径：统计的“常读的文档”不列它。"""
        self.store._db.execute("UPDATE items SET privacy = 'local' WHERE id = ?", (self.a["id"],))
        self.store._db.commit()
        self.log(read=self.rel(self.a), lines=[1, 30])
        self.log(read=self.rel(self.b), lines=[1, 30])
        s = stats.compute(self.cfg, self.store)
        self.assertEqual([d["id"] for d in s["top_docs"]], [self.b["id"]])
        self.assertEqual(s["reads"], 2)


@unittest.skipUnless(POSIX, "只在 POSIX 上看权限位")
class PermissionTest(KBCase):
    """第 19 条：新建的 .kb/、状态库、备份只给自己。"""

    def setUp(self):
        super().setUp()
        self.umask = os.umask(0o022)             # 一般机器上的默认值：不改的话新文件别人能读

    def tearDown(self):
        os.umask(self.umask)
        super().tearDown()

    def test_new_store(self):
        path = self.root / "other" / ".kb" / "state.db"
        st = Store(path)
        st.meta_set("x", "1")                    # 写一次：WAL 和 SHM 文件建出来
        self.assertEqual(mode(path.parent), 0o700)
        for p in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
            with self.subTest(p=p.name):
                self.assertEqual(mode(p), 0o600)
        st._db.close()

    def test_existing_dir_and_file_left_alone(self):
        d = self.root / "shared"
        d.mkdir(mode=0o755)
        (d / "state.db").write_bytes(b"")
        os.chmod(d / "state.db", 0o644)
        Store(d / "state.db")._db.close()
        self.assertEqual((mode(d), mode(d / "state.db")), (0o755, 0o644))
        self.assertTrue(shared_with_others(d))
        self.assertEqual(private_dir(d), d)
        self.assertEqual(private_file(d / "state.db"), d / "state.db")
        self.assertEqual(mode(d), 0o755)

    def test_kb_init(self):
        root = Path(self.tmp.name) / "fresh"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = initkb.run(argparse.Namespace(dir=str(root), mirror=None, client=None, local_model=None, local_url="",
                                               admin_token=None, no_qmd=True))
        self.assertEqual(rc, 0)
        self.assertEqual(mode(root / ".kb"), 0o700)
        self.assertEqual(mode(root / "raw_mds"), 0o755)          # 别的目录照常

    def test_backup_and_restore(self):
        out = Path(self.tmp.name) / "baks"
        res = backup.create(self.cfg, self.store, out=str(out))
        self.assertEqual(mode(out), 0o700)
        self.assertEqual(mode(Path(res["file"])), 0o600)
        dest = Path(self.tmp.name) / "restored"
        backup.restore(res["file"], str(dest))
        self.assertEqual((mode(dest / ".kb"), mode(dest / ".kb" / "state.db")), (0o700, 0o600))
        self.assertEqual(mode(dest / "kb.toml"), 0o644)                # 别的文件照常

    def test_backup_never_readable_while_written(self):
        """包是一开始就建成 0600，不是写完再改：写的过程中看一眼。"""
        seen = []
        real = backup.tarfile.open

        def spy(*a, **k):
            for p in Path(self.tmp.name, "baks").glob("*.part"):
                seen.append(mode(p))
            return real(*a, **k)
        with mock.patch.object(backup.tarfile, "open", spy):
            backup.create(self.cfg, self.store, out=str(Path(self.tmp.name) / "baks"), check=False)
        self.assertEqual(seen, [0o600])

    def test_doctor_warns_about_old_dirs(self):
        state_dir = self.cfg.path("state").parent
        os.chmod(state_dir, 0o755)
        (self.root / "backups").mkdir(mode=0o755)
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_private(self.cfg, rep, backup.backup_dir(self.cfg))
        text = out.getvalue()
        self.assertIn("状态目录", text)
        self.assertIn(f"chmod 700 {state_dir}", text)
        self.assertIn("备份目录", text)
        self.assertEqual(rep.warn, 2)
        os.chmod(state_dir, 0o700)
        os.chmod(self.root / "backups", 0o700)
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_private(self.cfg, rep, backup.backup_dir(self.cfg))
        self.assertEqual((rep.warn, out.getvalue()), (0, ""))


class PushUrlTest(KBCase):
    """第 21 条：明文 http 推送到外面、全文放在网址里时 kb doctor 提一句。"""

    def check(self, url, content="full"):
        self.cfg["remind"].update(webhook=url, content=content)
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_push(self.cfg, rep)
        return rep.warn, out.getvalue()

    def test_plain_http(self):
        warn, text = self.check("http://push.example.com/hook")
        self.assertEqual(warn, 1)
        self.assertIn("明文 http（push.example.com）", text)
        for url in ("https://push.example.com/hook", "http://127.0.0.1:2586/kb", "http://192.168.1.5/kb",
                    "http://100.101.102.103/kb", "http://nas.local/kb", "http://box.tail1234.ts.net/kb",
                    "http://ntfy/kb", "http://[::1]:8080/kb", ""):
            with self.subTest(url=url):
                self.assertEqual(self.check(url)[0], 0)

    def test_text_in_url(self):
        warn, text = self.check("https://api.day.app/KEY/{title}/{text}")
        self.assertEqual(warn, 0)
        self.assertIn("全文放在网址里", text)
        self.assertNotIn("全文放在网址里", self.check("https://api.day.app/KEY/{title}/{text}", content="hint")[1])
        self.assertNotIn("全文放在网址里", self.check("https://push.example.com/hook")[1])


class SodiumTest(unittest.TestCase):
    """第 22 条：sodium.js 是 libsodium.js 0.8.4 在 npm 上的两份文件原样拼起来的。
    重新核对：npm pack libsodium-sumo@0.8.4 libsodium-wrappers-sumo@0.8.4，解开后对
    dist/modules-sumo/libsodium-sumo.js、libsodium-wrappers.js 算 SHA-256，和下面两个值比。"""
    UPSTREAM = {
        "libsodium-sumo.js": "a3d0b7eb2c24ba6b5401d88717e65bc6a92786d211bc8b91ed746d24226180f3",
        "libsodium-wrappers.js": "4e2c5442899321d7d9aea69bef71a3c24a6eab5911b74a5c1ad8bc8c733b0a15",
    }

    def test_both_copies_are_upstream_plus_header(self):
        for rel in ("kb/web/sodium.js", "extension/sodium.js"):
            with self.subTest(rel=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                head, _, rest = text.partition("*/\n")
                self.assertTrue(head.startswith("/* libsodium.js 0.8.4（libsodium-sumo + libsodium-wrappers-sumo，未改动）"))
                core, sep, wrappers = rest.partition("\n\n")
                self.assertEqual(sep, "\n\n")
                self.assertEqual(hashlib.sha256((core + "\n").encode()).hexdigest(), self.UPSTREAM["libsodium-sumo.js"])
                self.assertEqual(hashlib.sha256((wrappers.rstrip("\n") + "\n").encode()).hexdigest(),
                                 self.UPSTREAM["libsodium-wrappers.js"])
                self.assertEqual(wrappers, wrappers.rstrip("\n") + "\n\n")      # 结尾除了一个空行没有别的


if __name__ == "__main__":
    unittest.main()
