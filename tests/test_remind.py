import contextlib
import http.server
import io
import json
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from kb import __main__ as cli
from kb import remind
from kb.search import KBError
from tests.support import KBCase

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 6, 10, 30, tzinfo=TZ)        # 周日


class ParseTest(unittest.TestCase):
    def check(self, text, due, recur="", rest=None):
        p = remind.parse(text, NOW)
        got = datetime.fromtimestamp(p["due"], TZ).strftime("%Y-%m-%d %H:%M") if p["due"] else None
        self.assertEqual((got, p["recur"]), (due, recur), text)
        if rest is not None:
            self.assertEqual(p["text"], rest, text)

    def test_dates(self):
        self.check("明天 9 点 给服务器续费", "2026-12-07 09:00", rest="给服务器续费")
        self.check("今天下午3点半开会", "2026-12-06 15:30", rest="开会")
        self.check("后天交报告", "2026-12-08 09:00", rest="交报告")
        self.check("周五 下午两点 评审", "2026-12-11 14:00", rest="评审")
        self.check("下周一 10:00 例会", "2026-12-07 10:00")
        self.check("3天后 续签", "2026-12-09 09:00")
        self.check("半小时后 关火", "2026-12-06 11:00", rest="关火")
        self.check("2小时后喝水", "2026-12-06 12:30")
        self.check("月底 报销", "2026-12-31 09:00")
        self.check("12-25 14:00 圣诞聚餐", "2026-12-25 14:00", rest="圣诞聚餐")
        self.check("2027-01-03 9:00 体检", "2027-01-03 09:00")
        self.check("十二月二十日 上午十点 面试", "2026-12-20 10:00", rest="面试")
        self.check("1月2日 出发", "2027-01-02 09:00")             # 今年的已经过了，算明年
        self.check("3号还信用卡", "2027-01-03 09:00")              # 这个月的 3 号过了，算下个月
        self.check("下个月5号 续费域名", "2027-01-05 09:00")
        self.check("提醒我明早开会", "2026-12-07 08:00", rest="开会")

    def test_clock_only_rolls_over(self):
        self.check("8点 起床", "2026-12-07 08:00")                # 今天 8 点已过
        self.check("晚上8点 给妈妈打电话", "2026-12-06 20:00")

    def test_recurring(self):
        self.check("每天 8点 吃药", "2026-12-07 08:00", "daily", "吃药")
        self.check("每周一 9:30 周报", "2026-12-07 09:30", "weekly")
        self.check("每月 1 号 备份路由器配置", "2027-01-01 09:00", "monthly:1")
        self.check("每月最后一天 对账", "2026-12-31 09:00", "monthly:31")
        self.check("每年 3 月 8 日 买花", "2027-03-08 09:00", "yearly")
        self.check("每个工作日 18点 打卡", "2026-12-07 18:00", "weekdays")   # 今天是周日

    def test_no_time(self):
        p = remind.parse("买牛奶", NOW)
        self.assertEqual((p["due"], p["text"]), (None, "买牛奶"))

    def test_next_due(self):
        at = lambda *a: datetime(*a, tzinfo=TZ).timestamp()
        nxt = lambda due, recur, after: datetime.fromtimestamp(remind.next_due(due, recur, after, TZ), TZ).strftime("%Y-%m-%d %H:%M")
        self.assertEqual(nxt(at(2026, 12, 1, 8, 0), "daily", NOW.timestamp()), "2026-12-07 08:00")       # 落下好几天也只排到下一次
        self.assertEqual(nxt(at(2026, 12, 4, 18, 0), "weekdays", at(2026, 12, 4, 18, 1)), "2026-12-07 18:00")
        self.assertEqual(nxt(at(2027, 1, 31, 9, 0), "monthly:31", at(2027, 1, 31, 9, 1)), "2027-02-28 09:00")
        self.assertEqual(nxt(at(2027, 2, 28, 9, 0), "monthly:31", at(2027, 2, 28, 9, 1)), "2027-03-31 09:00")
        self.assertEqual(nxt(at(2028, 2, 29, 9, 0), "yearly", at(2028, 3, 1, 0, 0)), "2029-02-28 09:00")


class ParseRulesTest(unittest.TestCase):
    """T16 的解析修正。成批的用例在 tests/vectors/remind_parse.json，这里是向量之外的几条。"""

    def at(self, text, now):
        p = remind.parse(text, now)
        return (datetime.fromtimestamp(p["due"], now.tzinfo).strftime("%Y-%m-%d %H:%M") if p["due"] else None), p["in_past"]

    def test_timezone_of_the_caller(self):
        west = timezone(timedelta(hours=-8))
        now = datetime(2026, 11, 23, 22, 0, tzinfo=west)                # 这时东八区已经是 24 号下午
        self.assertEqual(self.at("明天 9 点 开会", now), ("2026-11-24 09:00", False))
        p = remind.parse("明天 9 点 开会", now)
        self.assertEqual(datetime.fromtimestamp(p["due"], timezone.utc).strftime("%d %H:%M"), "24 17:00")

    def test_afternoon_guess_and_period_words(self):
        self.assertEqual(self.at("早上 开会 6点", NOW), ("2026-12-07 06:00", False))      # 时段词和钟点没挨着，也算数
        self.assertEqual(self.at("3:00 开会", NOW), ("2026-12-07 03:00", False))          # 写成 H:MM 的按字面
        self.assertEqual(self.at("明早 6点 跑步", NOW), ("2026-12-07 06:00", False))
        self.assertEqual(self.at("四点半 接孩子", NOW), ("2026-12-06 16:30", False))
        self.assertEqual(self.at("中午12点 吃饭", NOW), ("2026-12-06 12:00", False))
        self.assertEqual(self.at("今晚12点 抢票", NOW), ("2026-12-07 00:00", False))
        self.assertEqual(self.at("24点 截止", NOW), ("2026-12-07 00:00", False))

    def test_past_is_reported_not_moved(self):
        self.assertEqual(self.at("今天 8点 回电话", NOW), ("2026-12-06 08:00", True))
        self.assertEqual(self.at("这周三 开会", NOW), ("2026-12-02 09:00", True))         # 今天是周日
        self.assertEqual(self.at("本月 3 号 交表", NOW), ("2026-12-03 09:00", True))
        self.assertEqual(self.at("周日 9点 大扫除", NOW), ("2026-12-13 09:00", False))    # 不带前缀的周几：顺延一周
        self.assertEqual(self.at("每天 8点 吃药", NOW), ("2026-12-07 08:00", False))      # 重复的排到下一次
        self.assertEqual(self.at("半天后 复查", NOW), ("2026-12-06 22:30", False))


class CreateAndPushTest(KBCase):
    def setUp(self):
        super().setUp()
        remind._retry.clear()
        self.addCleanup(remind._retry.clear)

    def test_create_refuses_a_parsed_time_in_the_past(self):
        with self.assertRaisesRegex(KBError, r"^这个时间已经过了（\d{4}-\d\d-\d\d 周. 00:00）。改个时间再存$") as cm:
            remind.create(self.store, "今天 0:00 回电话")
        self.assertEqual(cm.exception.code, 400)
        self.assertEqual(self.store.reminder_list(), [])
        r = remind.create(self.store, "今天 0:00 回电话", due=time.time() - 3600)          # 手动给的时间：照存
        self.assertTrue(r["overdue"])

    def test_cli_exits_1_on_a_past_time(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["kb", "--config", str(self.cfg.file), "remind", "今天 0:00 回电话"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main()
        self.assertEqual(code, 1)
        self.assertIn("这个时间已经过了", err.getvalue())
        self.assertEqual(self.store.reminder_list(), [])

    def due(self, ago=30.0, text="续域名"):
        return self.store.reminder_add(text, time.time() - ago, "")

    def notified(self, rid):
        return self.store.reminder_get(rid)["notified_at"]

    def test_success_pushes_once(self):
        self.cfg["remind"]["webhook"] = "http://hook.invalid/x"
        rid, sent = self.due(), []
        with mock.patch.object(remind, "push", side_effect=lambda cfg, text: sent.append(text)):
            self.assertEqual((remind.tick(self.cfg, self.store), remind.tick(self.cfg, self.store)), (1, 0))
        self.assertEqual(sent, ["续域名"])
        self.assertTrue(self.notified(rid))

    def test_retry_then_success(self):
        self.cfg["remind"]["webhook"] = "http://hook.invalid/x"
        rid, calls = self.due(), []

        def push(cfg, text):
            calls.append(text)
            if len(calls) < 3:
                raise OSError("连不上")
        with mock.patch.object(remind, "push", side_effect=push), contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(remind.tick(self.cfg, self.store), 0)
            self.assertIsNone(self.notified(rid))
            self.assertEqual(remind._retry[rid][0], 1)
            self.assertAlmostEqual(remind._retry[rid][1], time.time() + 60, delta=5)
            self.assertEqual(remind.tick(self.cfg, self.store), 0)                        # 还没到重试的时间
            self.assertEqual(len(calls), 1)
            remind._retry[rid] = (1, time.time() - 1)
            self.assertEqual(remind.tick(self.cfg, self.store), 0)
            self.assertIsNone(self.notified(rid))
            self.assertAlmostEqual(remind._retry[rid][1], time.time() + 300, delta=5)
            remind._retry[rid] = (2, time.time() - 1)
            self.assertEqual(remind.tick(self.cfg, self.store), 1)
        self.assertEqual(len(calls), 3)
        self.assertTrue(self.notified(rid))
        self.assertNotIn(rid, remind._retry)
        self.assertIn("1 分钟后再试", log.getvalue())

    def test_gives_up_after_three_failures(self):
        self.cfg["remind"]["webhook"] = "http://hook.invalid/x"
        rid, calls = self.due(), []

        def push(cfg, text):
            calls.append(text)
            raise OSError("连不上")
        with mock.patch.object(remind, "push", side_effect=push), contextlib.redirect_stdout(io.StringIO()) as log:
            for _ in range(5):
                remind.tick(self.cfg, self.store)
                if rid in remind._retry:
                    remind._retry[rid] = (remind._retry[rid][0], time.time() - 1)
        self.assertEqual(len(calls), 3)
        self.assertTrue(self.notified(rid))                                              # 放弃也记下，不再推
        self.assertEqual(remind._retry, {})
        self.assertIn("不再重试", log.getvalue())

    def test_retry_table_forgets_finished_reminders(self):
        self.cfg["remind"]["webhook"] = "http://hook.invalid/x"
        rid = self.due()
        with mock.patch.object(remind, "push", side_effect=OSError("x")), contextlib.redirect_stdout(io.StringIO()):
            remind.tick(self.cfg, self.store)
            self.assertIn(rid, remind._retry)
            remind.act(self.store, rid, "done")
            remind.tick(self.cfg, self.store)
        self.assertEqual(remind._retry, {})

    def test_late_note(self):
        self.cfg["remind"]["webhook"] = "http://hook.invalid/x"
        sent = []
        late = self.due(ago=1200)
        with mock.patch.object(remind, "push", side_effect=lambda cfg, text: sent.append(text)):
            remind.tick(self.cfg, self.store)
            self.assertEqual(sent, [f"（原定 {remind.fmt(self.store.reminder_get(late)['due_at'])}）续域名"])
            self.cfg["remind"]["content"] = "hint"
            self.due(ago=1200, text="机密")
            remind.tick(self.cfg, self.store)
        self.assertEqual(sent[1], "机密")                                                 # hint 模式不加这段（push 里换成不带内容的一句）

    def test_redirect_is_a_failure(self):
        hits = []

        class Hook(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                hits.append(self.path)
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/moved":
                    self.send_response(302)
                    self.send_header("Location", "/final")
                else:
                    self.send_response(200)
                self.end_headers()
            do_GET = do_POST

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        self.cfg["remind"]["webhook"] = base + "/moved"
        with self.assertRaisesRegex(KBError, "推送地址返回 302（不跟随跳转"):
            remind.push(self.cfg, "x")
        self.assertEqual(hits, ["/moved"])                                               # 没有去请求跳转的目标
        rid = self.due()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(remind.tick(self.cfg, self.store), 0)
        self.assertIsNone(self.notified(rid))
        self.cfg["remind"]["webhook"] = base + "/final"
        remind.push(self.cfg, "x")


if __name__ == "__main__":
    unittest.main()
