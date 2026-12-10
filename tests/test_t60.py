"""T60：命令行把保险箱的公钥记在本机。扩展那一半在 tests/test_e2e.py 的 ExtensionE2E（vault_pin、vault_from_extension）。"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from kb import __main__ as cli
from kb import vault
from kb.config import Config
from kb.search import KBError
from tests.test_server import ServerCase

PW = "correct horse battery"
NODE = shutil.which("node")
JS = Path(__file__).parent / "vault_node.js"


class PinCliTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.rec, self.code, self.keys = vault.create(PW)
        self.assertEqual(self.call("POST", "/v1/vault/init", self.rec)[0], 200)
        self.other = vault.create("someone-else-1")[0]["pubkey"]           # 别人的公钥
        self.croot = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.croot, True)
        (self.croot / "kb.toml").write_text(f'[remote]\nurl = "{self.base}"\ntoken_env = "KB_TEST_TOKEN"\ntimeout = 5\n', encoding="utf-8")
        self.ccfg = Config(self.croot / "kb.toml")
        env = {k: v for k, v in os.environ.items() if not k.startswith("KB_VAULT_")}
        p = mock.patch.dict(os.environ, {**env, "KB_TEST_TOKEN": self.tokens["writer"]}, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.pins = self.croot / ".kb" / "vault-pins.json"

    def kb(self, action: str, *args: str, password: str | None = None, cfg=None, store=None):
        out, err, asked = io.StringIO(), io.StringIO(), []

        def getpass(prompt=""):
            asked.append(prompt)
            if password is None:
                raise AssertionError("不该问主密码：" + prompt)
            return password
        with mock.patch("getpass.getpass", getpass), redirect_stdout(out), redirect_stderr(err):
            cli.cmd_vault(cfg or self.ccfg, store, argparse.Namespace(action=action, args=list(args)))
        return out.getvalue(), err.getvalue(), asked

    def items(self) -> list[dict]:
        return [vault.get(self.store, r["id"]) for r in vault.items(self.store)]

    def pinned(self) -> str:
        return json.loads(self.pins.read_text(encoding="utf-8"))[self.base]

    def swap_record(self):
        """有人改了中心机状态库里的公钥。"""
        rec = json.loads(self.store.vault_keys()["record"])
        rec["pubkey"] = self.other
        self.store.vault_keys_set(json.dumps(rec))

    def swap_top(self):
        """恶意的中心机：记录里给真的，存入用的顶层 pubkey 给假的。"""
        real = vault.status

        def fake(*a, **k):
            return {**real(*a, **k), "pubkey": self.other}
        return mock.patch.object(vault, "status", fake)

    def add_ak(self, text: str = "旧的一条") -> str:
        vid = vault.new_id()
        vault.put(self.store, {**vault.encrypt(self.keys, vid, text), "label": "旧"})
        return vid

    # ---- 第一次使用时记下 ----

    def test_first_add_pins_and_seals(self):
        out, _, asked = self.kb("add", "VPN", "s3cret")
        self.assertEqual(asked, [])                                           # 没解锁也能存
        [item] = self.items()
        self.assertEqual(item["wrap"], "seal")
        self.assertEqual(vault.decrypt(self.keys, item), "s3cret")
        self.assertEqual(self.pinned(), self.rec["pubkey"])
        if os.name == "posix":
            self.assertEqual((self.pins.stat().st_mode & 0o777, self.pins.parent.stat().st_mode & 0o777), (0o600, 0o700))

    def test_init_pins(self):
        self.store._db.execute("DELETE FROM vault_keys")                    # 回到还没建的样子
        self.store._db.commit()
        with mock.patch.dict(os.environ, {"KB_VAULT_NEW_PASSWORD": "brand-new-pass"}):
            out, _, _ = self.kb("init")
        self.assertIn("保险箱已建好", out)
        self.assertEqual(self.pinned(), json.loads(self.store.vault_keys()["record"])["pubkey"])
        self.assertNotEqual(self.pinned(), self.rec["pubkey"])

    # ---- 公钥被换 ----

    def test_swapped_key_needs_unlock_and_uses_own_key(self):
        self.kb("add", "VPN", "first")
        self.swap_record()
        _, err, asked = self.kb("add", "路由器", "second", password=PW)
        self.assertIn("中心机给的公钥和这台机器记下的不一样", err)
        self.assertIn("中心机上保存的公钥和你的私钥对不上", err)
        self.assertEqual(len(asked), 1)
        new = [i for i in self.items() if i["label"] == "路由器"]
        self.assertEqual([i["wrap"] for i in new], ["ak"])                    # 不用中心机给的公钥
        self.assertEqual(vault.decrypt(self.keys, new[0]), "second")
        self.assertEqual(self.pinned(), self.rec["pubkey"])                   # 记下的还是真的

    def test_swapped_key_wrong_password_stores_nothing(self):
        self.kb("add", "VPN", "first")
        self.swap_record()
        with self.assertRaises(KBError) as cm:
            self.kb("add", "路由器", "second", password="not-the-password")
        self.assertIn("主密码不对", str(cm.exception))
        self.assertEqual([i["label"] for i in self.items()], ["VPN"])

    def test_top_level_swap_seen_on_add_and_unlock(self):
        self.kb("add", "VPN", "first")
        vid = self.add_ak()
        with self.swap_top():
            _, err, asked = self.kb("add", "路由器", "second", password=PW)
            self.assertIn("中心机给的公钥和这台机器记下的不一样", err)
            self.assertEqual([i["wrap"] for i in self.items() if i["label"] == "路由器"], ["ak"])
            out, err, _ = self.kb("show", vid, password=PW)
        self.assertEqual(out.strip(), "旧的一条")
        self.assertIn("中心机上保存的公钥和你的私钥对不上", err)                 # 以前只比记录里的，这里不会警告

    def test_unlock_repins_and_flags_stale_pin(self):
        vid = self.add_ak()
        self.pins.parent.mkdir()
        self.pins.write_text(json.dumps({self.base: self.other}), encoding="utf-8")       # 以前记下的是被换过的
        _, err, _ = self.kb("show", vid, password=PW)
        self.assertIn("这台机器以前记下的公钥和你的私钥对不上", err)
        self.assertEqual(self.pinned(), self.rec["pubkey"])
        _, err, asked = self.kb("add", "VPN", "x")                            # 改记之后照常不用解锁
        self.assertEqual(asked, [])
        self.assertNotIn("[警告]", err)

    def test_recover_pins(self):
        with mock.patch.dict(os.environ, {"KB_VAULT_RECOVERY": self.code, "KB_VAULT_NEW_PASSWORD": "brand-new-pass"}):
            self.kb("recover")
        self.assertEqual(self.pinned(), self.rec["pubkey"])

    # ---- 状态、指纹、中心机本机 ----

    def test_status_shows_fingerprint_and_pin(self):
        fp = vault.fingerprint(self.rec["pubkey"])
        self.assertRegex(fp, r"^[0-9a-f]{4} [0-9a-f]{4} [0-9a-f]{4}$")
        out, _, _ = self.kb("status")
        self.assertIn(f"公钥指纹 {fp}。这台机器还没记下公钥", out)
        self.kb("add", "VPN", "x")
        self.assertIn(f"公钥指纹 {fp}，和这台机器记下的一致", self.kb("status")[0])
        self.swap_record()
        out, _, _ = self.kb("status")
        self.assertIn(f"公钥指纹 {vault.fingerprint(self.other)}。[警告] 和这台机器记下的不一样", out)

    def test_hub_itself_does_not_pin(self):
        out, _, asked = self.kb("add", "VPN", "x", cfg=self.cfg, store=self.store)
        self.assertEqual(asked, [])
        self.assertEqual([i["wrap"] for i in self.items()], ["seal"])
        self.assertFalse((self.root / ".kb" / "vault-pins.json").exists())
        out, _, _ = self.kb("status", cfg=self.cfg, store=self.store)
        self.assertIn(f"公钥指纹 {vault.fingerprint(self.rec['pubkey'])}\n", out)

    @unittest.skipUnless(NODE, "没有 node")
    def test_fingerprint_same_as_browser(self):
        for pk in (self.rec["pubkey"], self.other):
            js = subprocess.run([NODE, str(JS), "fp", pk], capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(js, vault.fingerprint(pk))


if __name__ == "__main__":
    unittest.main()
