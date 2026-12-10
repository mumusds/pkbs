"""T62：拦下原因里的例子，密码只露第一个字符（08 第 11 节第 4 条）。别的类型不变。
第 8 条决定不改，靠的是几处提醒；这里把它们钉住，别哪天被删了没人发现。"""
from __future__ import annotations

import contextlib
import io
import unittest

from kb import doctor, sensitive
from kb.pipeline import Options, process_source
from tests.support import VALID_ID, KBCase
from tests.test_server import ServerCase

ALL = sensitive.DEFAULT_RULES + ("phone", "email")


def hits(text: str) -> list:
    return sensitive.scan(text, ALL)


class PasswordMaskTest(unittest.TestCase):
    def test_password_shows_only_first_char(self):
        for pw in ("ab12cd34ef", "Sup3rS3cretPassw0rd9", "Abcdef1234"):       # 10、20、10 个字符
            for text in (f"password={pw}", f"密码：{pw}", f"api_key: '{pw}'"):
                [f] = hits(text)
                self.assertEqual(f.kind, "password", text)
                self.assertEqual(f.masked, pw[0] + "*" * min(len(pw) - 1, 12), text)
                s = sensitive.summarize([f])
                for i in range(1, len(pw) - 2):
                    self.assertNotIn(pw[i:i + 3], s, (text, s))          # 第 2 个字符起，连着的三个都不出现

    def test_short_password_unchanged(self):
        [f] = hits("pwd=a1b2c3d4")
        self.assertEqual(f.masked, "a*******")

    def test_other_kinds_unchanged(self):
        cases = {
            "key sk-abcdefghijklmnopqrstuvwxyz123": ("api_key", "sk-a************23"),
            "AKIAABCDEFGHIJKLMNOP": ("api_key", "AKIA************OP"),               # 中间最多 12 个星号
            f"身份证 {VALID_ID}": ("id_card", VALID_ID[:4] + "************" + VALID_ID[-2:]),
            "电话 13812345678": ("phone", "1381*****78"),
            "写信到 someone@example.org": ("email", "some************rg"),
            "mysql://root:pw123456@10.0.0.5": ("conn_string", "mysql://root:****@10.0.0.5"),
        }
        for text, want in cases.items():
            got = [(f.kind, f.masked) for f in hits(text)]
            self.assertIn(want, got, text)


class LocalOnlyWithoutLocalModelTest(KBCase):
    """测试用的库：personal 是“仅本地”分类，没配本地模型（08 第 11 节第 8 条的配置）。"""
    TAX = "# 个人所得税汇算\n\n" + "今年的个人所得税汇算要在六月底前办完，记得核对专项附加扣除和已预缴的税额。" * 10 + "\n"

    def test_reason_says_classified_by_external_model(self):
        res = process_source(self.cfg, self.store, self.write("tax.md", self.TAX), Options())
        self.assertIn("个人所得税", self.llm.sent())                  # 已知行为：分类这一步外发了
        row = self.store.get(res["id"])
        self.assertEqual((row["category"], row["privacy"]), ("personal", "local"))
        self.assertIn("分类这一步已使用外部模型", row["reasons"])

    def test_naming_the_category_sends_nothing(self):
        res = process_source(self.cfg, self.store, self.write("tax.md", self.TAX),
                             Options(category="personal"))
        self.assertEqual(res["status"], "blocked_private")
        self.assertEqual(self.llm.requests, [])

    def test_doctor_counts_it_as_failure(self):
        rep, out = doctor.Report(), io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.check_model(self.cfg, "local", rep, deep=False)
        self.assertEqual(rep.fail, 1)
        self.assertIn("未指明分类的内容会先发给外部模型分类", out.getvalue())


class OverviewWarningTest(ServerCase):
    def test_admin_overview_warns(self):
        warnings = self.call("GET", "/v1/admin/overview")[1]["warnings"]
        self.assertTrue(any("没有配置本地模型" in w for w in warnings), warnings)


if __name__ == "__main__":
    unittest.main()
