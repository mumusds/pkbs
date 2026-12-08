import json
import shutil
import subprocess
import unittest
from pathlib import Path

from kb import vault
from kb.search import KBError

try:
    import nacl  # noqa: F401
    HAVE_NACL = True
except ImportError:
    HAVE_NACL = False
NODE = shutil.which("node")
JS = Path(__file__).with_name("vault_node.js")
PW, TEXT = "correct horse 电池 staple", "root / S3cr3t!密码\n第二行"


@unittest.skipUnless(HAVE_NACL, "没有安装 PyNaCl")
class CryptoTest(unittest.TestCase):
    def test_roundtrip_password_recovery_and_rewrap(self):
        rec, code, keys = vault.create(PW)
        a = vault.encrypt(keys, vault.new_id(), TEXT)
        b = vault.seal(rec["pubkey"], vault.new_id(), TEXT)            # 没解锁也能存
        for k in (vault.unlock(rec, PW), vault.unlock(rec, recovery=code.lower().replace("-", " "))):
            self.assertFalse(k["pubkey_changed"])
            self.assertEqual((vault.decrypt(k, a), vault.decrypt(k, b)), (TEXT, TEXT))
        with self.assertRaisesRegex(KBError, "主密码不对"):
            vault.unlock(rec, PW + "x")
        with self.assertRaisesRegex(KBError, "恢复码不对"):
            vault.unlock(rec, recovery="AAAA-BBBB")
        # 换主密码：旧的失效，内容不用重新加密
        rec2 = {**rec, **vault.rewrap(keys, "another long password")}
        self.assertEqual(vault.decrypt(vault.unlock(rec2, "another long password"), a), TEXT)
        with self.assertRaises(KBError):
            vault.unlock(rec2, PW)
        with self.assertRaisesRegex(KBError, "至少 8 位"):
            vault.create("short")

    def test_ciphertext_is_bound_to_its_item(self):
        rec, _, keys = vault.create(PW)
        a, b = vault.encrypt(keys, "aaaaaaaaaa", TEXT), vault.encrypt(keys, "bbbbbbbbbb", "别的")
        with self.assertRaises(KBError):                              # 把一条的密文挪到另一条上
            vault.decrypt(keys, {**a, "id": "bbbbbbbbbb"})
        with self.assertRaises(KBError):
            vault.decrypt(keys, {**b, "ct": a["ct"]})
        other = vault.create(PW)[2]                                   # 另一个保险箱的密钥解不开
        with self.assertRaises(KBError):
            vault.decrypt(other, a)
        # 服务器上的明文公钥被换掉：解锁时能发现
        self.assertTrue(vault.unlock({**rec, "pubkey": vault.create(PW)[0]["pubkey"]}, PW)["pubkey_changed"])

    @unittest.skipUnless(NODE, "没有 node")
    def test_same_format_as_the_browser_code(self):
        made = json.loads(subprocess.run([NODE, str(JS), "make", PW, TEXT], capture_output=True, text=True, check=True).stdout)
        vault._record(made["record"])                                 # 服务器认这个格式
        for keys in (vault.unlock(made["record"], PW), vault.unlock(made["record"], recovery=made["recovery"])):
            self.assertEqual((vault.decrypt(keys, made["sealed"]), vault.decrypt(keys, made["wrapped"])), (TEXT, TEXT))
        rec, code, keys = vault.create(PW)
        inp = {"record": rec, "items": [vault.encrypt(keys, vault.new_id(), TEXT), vault.seal(rec["pubkey"], vault.new_id(), TEXT)]}
        for secret, extra in ((PW, {}), (code, {"recovery": True})):
            r = subprocess.run([NODE, str(JS), "open", secret], input=json.dumps({**inp, **extra}), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), {"texts": [TEXT, TEXT], "pubkeyChanged": False})
        r = subprocess.run([NODE, str(JS), "open", "wrong password"], input=json.dumps(inp), capture_output=True, text=True)
        self.assertIn("主密码不对", r.stderr)


if __name__ == "__main__":
    unittest.main()
