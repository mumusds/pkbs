"""规则的验收用例（tests/vectors/，说明见那里的 README.md；09 的 6.1）。

期望值是规格。带 task 的用例属于还没做的任务：任务在 PENDING 里时按“预期失败”跑——失败算正常，
意外通过会报出来。任务做完时把它从 PENDING 里去掉。
"""
import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

from kb import quick, remind, sensitive
from kb import tags as T

VEC = Path(__file__).with_name("vectors")
NODE = shutil.which("node")
NODE_RUNNER = Path(__file__).with_name("vectors_node.js")

# 还没做完的任务。发 0.6.0 时必须是空的。
PENDING: set[str] = set()


def load(name: str) -> dict:
    return json.loads((VEC / name).read_text(encoding="utf-8"))


def active_commands(data: dict | None = None) -> list[dict]:
    """commands.json 的 table 里现在应该已经有的行（tests/test_frontend_static.py 也用）。"""
    return [r for r in (data or load("commands.json"))["table"] if r.get("task") not in PENDING]


def match_commands(table: list[dict], token: str) -> list[str]:
    k = token.lower()
    return [r["name"] for r in table if not k or r["name"].startswith(k) or any(a.startswith(k) for a in r["aliases"])]


class VectorCase(unittest.TestCase):
    def judge(self, ok: bool, task: str | None, detail: str, *, guard: bool = False):
        """guard：这条是“不该命中”的反例，规则还没做时本来就通过，不算意外通过。"""
        if task in PENDING:
            if ok and not guard:
                self.fail(f"任务 {task} 的用例已经通过，把它从 PENDING 里去掉：{detail}")
            return
        self.assertTrue(ok, detail)


class RemindVectors(VectorCase):
    def test_cases(self):
        data = load("remind_parse.json")
        for c in data["cases"]:
            with self.subTest(c["input"]):
                now = datetime.fromisoformat(c.get("now", data["now"]))
                r = remind.parse(c["input"], now)
                due = datetime.fromtimestamp(r["due"], now.tzinfo).isoformat() if r["due"] else None
                got = (due, r["text"], r["recur"] or "", bool(r.get("in_past", False)))    # 实现还没有 in_past 时按假算
                want = (c["due"], c["text"], c["recur"], bool(c.get("in_past", False)))
                self.judge(got == want, c.get("task"), f"{c['input']!r}（现在 {now.isoformat()}）得到 {got}，应为 {want}")


class SensitiveScanVectors(VectorCase):
    def test_cases(self):
        for c in load("sensitive.json")["scan"]:
            with self.subTest(c["input"][:40]):
                got = sorted({f.kind for f in sensitive.scan(c["input"])})
                self.judge(got == sorted(c["kinds"]), c.get("task"), f"{c['input']!r} 命中 {got}，应为 {sorted(c['kinds'])}",
                           guard=not c["kinds"])


class SensitiveHintVectors(VectorCase):
    def test_cases(self):
        hint = getattr(sensitive, "hint", lambda text: None)                       # T17 之前没有这个函数
        for c in load("sensitive.json")["hint"]:
            with self.subTest(c["input"][:40]):
                got = hint(c["input"])
                self.judge(got == c["hint"], c.get("task", "T17"), f"{c['input']!r} 提示 {got!r}，应为 {c['hint']!r}",
                           guard=c["hint"] is None)


class LinkTagVectors(VectorCase):
    def test_cases(self):
        for c in load("link_tags.json")["cases"]:
            with self.subTest(c["input"]):
                tags, rest = quick.split_tags(c["input"], exact=exact_of(c))
                self.judge((tags, rest) == (c["tags"], c["rest"]), c.get("task"),
                           f"{c['input']!r} 得到 {(tags, rest)}，应为 {(c['tags'], c['rest'])}")


def exact_of(c: dict) -> frozenset[str] | None:
    """用例里给了 exact（区分大小写的写法）就用它，没给用内置的。"""
    return T._exact_set(tuple(c["exact"])) if "exact" in c else None


class TagNormVectors(VectorCase):
    def test_pairs(self):
        for c in load("tag_norm.json")["pairs"]:
            with self.subTest(a=c["a"], b=c["b"], exact=c.get("exact")):
                ex = exact_of(c)
                ex = T.EXACT if ex is None else ex
                self.assertEqual(T.norm_key(c["a"], ex) == T.norm_key(c["b"], ex), c["same"])


class CommandVectors(VectorCase):
    """用例自洽：按写在 note 里的规则从 table 算出来的结果等于 expect。rules.js 的检查在 Node 那边。"""

    def test_cases(self):
        data = load("commands.json")
        for table in (data["table"], active_commands(data)):                       # 全表；去掉还没做的行之后
            names = {r["name"] for r in table}
            for c in data["match"]:
                with self.subTest(token=c["token"], rows=len(table)):
                    self.assertEqual(match_commands(table, c["token"]), [n for n in c["expect"] if n in names])

    def test_table_is_unambiguous(self):
        table = load("commands.json")["table"]
        words = [w for r in table for w in [r["name"], *r["aliases"]]]
        self.assertEqual(len(words), len(set(words)))                              # 一个名字或别名只属于一条命令
        for r in table:
            self.assertTrue(any(len(a) == 1 for a in r["aliases"]), r["name"])      # 每条命令有一个单字母键


class SrcsetVectors(VectorCase):
    """srcset 里取哪一张（T69）：服务器这边是 kb.media._from_srcset；扩展那份在 Node 那边跑同一个文件。"""

    def test_cases(self):
        from kb import media
        cases = load("srcset.json")["cases"]
        self.assertGreater(len(cases), 15)
        for c in cases:
            with self.subTest(srcset=c["srcset"]):
                self.assertEqual(media._from_srcset(c["srcset"]), c["best"])


@unittest.skipUnless(NODE, "没有安装 Node")
class NodeVectorsTest(unittest.TestCase):
    def run_node(self, pending: set[str]) -> subprocess.CompletedProcess:
        env = {**os.environ, "KB_VECTORS_PENDING": ",".join(sorted(pending))}
        return subprocess.run([NODE, str(NODE_RUNNER)], capture_output=True, text=True, timeout=60, env=env)

    def test_web_rules_match_vectors(self):
        p = self.run_node(PENDING)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"共 \d+ 条")

    def test_runner_notices_failures(self):
        """运行器自己得管用：把“没做完的任务”表清空，还没做的那些用例就该报不一致。"""
        if not PENDING:
            self.skipTest("没有还没做完的任务")
        p = self.run_node(set())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("不一致", p.stdout)


    def test_hint_is_the_same_on_both_sides(self):
        """网页的 secretHint 和服务器的 hint 是两份实现：拿一批用例之外的句子逐条对照，防止只对着用例调。"""
        s = load("sensitive.json")
        texts = [c["input"] for c in s["scan"] + s["hint"]] + HINT_EXTRA
        p = subprocess.run([NODE, str(NODE_RUNNER), "hint"], input=json.dumps(texts), capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout)
        for text, js in zip(texts, got):
            with self.subTest(text[:40]):
                self.assertEqual(js, sensitive.hint(text))
        self.assertGreater(sum(1 for x in got if x), 15)


HINT_EXTRA = [
    "abc账号 x 密码 y12345", "user manual password reset", "login page password field", "用户 登录 密码 重置流程",
    "username=bob\npassword=hunter2", "USER: Bob, PASS: 12ab", "user: bob\n\npass: 12ab", "账号：a；密码：b1c2", "账号：a，密码：b1c2（临时）", "user=a pwd=b1c2(tmp)", "账号: a 密码: 你的密码",
    "superuser x pass y1234", "user guide password: hunter2x", "账号 密码 abcd1234", "账号 zhang 密码 abc", "帐号=zhang 口令=abcd",
    "https://user:pass123@host.example/x", "https://example.com:8080/a@b", "ftp://anonymous:secret@ftp.example.com",
    "amqp://guest:guest@mq:5672", "redis://:${REDIS_PW}@cache", "mysql://root:<密码>@db", "postgres://u:changeme@h/db", "x://a:bc@h",
    "密码：12345678", "密码: abcdefgh", "pwd=Abcdefg1", "secret: /etc/secret1", "api_key = sk_live_1234abcd", "token：abcd1234efgh 账号 x 密码 y123",
    "1.2.3.4 root 192.168.1.1", "1.2.3.4 Root Passw0rd", "http://x.cn/admin 123456", "http://x.cn sa 123456", "http://x.cn mysa abc12345",
    "999.2.3.4 root abc12345", "1.2.3.4 root abcdef", "1.2.3.4 root 12345", "1.2.3.4 ubuntu\nAbc12345", "1.2.3.4 admin  Abc12345 备注",
    "-----BEGIN RSA PRIVATE KEY-----\nabc", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpM", "xsk-abcdefghijklmnopqrstuvwxyz",
    "", "   ", "a" * 301, "postgres://app:S3cret@db " + "很长" * 150, "1\n2\n3\n4\npostgres://app:S3cret@db", "1\n2\n3\n4\n5\npostgres://app:S3cret@db",
    "密码：Tr4verse 账号 zhang 密码 abcd1234", "账号 zhang 密码 abcd1234 sk-abcdefghijklmnopqrstuvwxyz123456",
]


class PendingTableTest(unittest.TestCase):
    def tagged(self) -> set[str]:
        s, c = load("sensitive.json"), load("commands.json")
        cases = load("remind_parse.json")["cases"] + s["scan"] + load("link_tags.json")["cases"] + c["table"] + c["match"]
        tasks = {x["task"] for x in cases if x.get("task")}
        if s["hint"] and not getattr(sensitive, "hint", None):
            tasks.add("T17")
        return tasks

    def test_every_pending_task_still_has_cases(self):
        """防止表里留着已经没有用例的任务。反过来（任务做完了忘了删表）由各条用例的“意外通过”报出来。"""
        self.assertEqual(PENDING - self.tagged(), set())

    def test_pending_only_names_later_tasks(self):
        self.assertLessEqual(PENDING, {"T16", "T17", "T18", "T21"})


if __name__ == "__main__":
    unittest.main()
