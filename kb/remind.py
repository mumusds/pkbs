"""提醒：一句带时间的话。时间用规则解析，不调用模型；提醒不进索引，Agent 查不到。

    kb remind "明天 9 点 给服务器续费"
    kb remind "每月 1 号 备份路由器配置"

到期后：网页主页会列出来；kb.toml 的 [remind] 里配了推送地址时，kb serve 到点请求它一次。
重复的提醒点“完成”后自动排到下一次。
"""
from __future__ import annotations

import calendar
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import Config
from .search import KBError
from .store import Store

RECUR_LABEL = {"": "不重复", "daily": "每天", "weekdays": "每个工作日", "weekly": "每周", "monthly": "每月", "yearly": "每年"}
_CN = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUM = r"(\d{1,4}|[零〇一二两三四五六七八九十]{1,3})"
_WD = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
_WEEK = r"(?:周|星期|礼拜)([一二三四五六日天1-7])"
# 半夜、清晨这些以前不认，被当成没写时段，再按“1–6 点算下午”推成相反的时间（T101）。单个的“早”“晚”只认句首或空白后面、紧贴钟点的
_AMPM = r"(凌晨|半夜|深夜|午夜|夜里|夜间|清晨|早上|早晨|上午|中午|午后|下午|傍晚|晚上|今晚|明早|明晚|(?<![\u4e00-\u9fff])[早晚](?=\s*[\d零〇一二两三四五六七八九十]))?"
# 分钟：带“分”的中间可以有空格；不带“分”的要紧贴着“点”，后面还不能是量词——“9点 3号楼开会”“10点20人团建”里的数不是分钟（T89）
_TIME = re.compile(_AMPM + r"\s*(?:(\d{1,2})\s*[:：]\s*(\d{2})|" + _NUM + r"\s*[点时](?:\s*(半|一刻|三刻|" + _NUM + r"\s*分)|"
                   + _NUM + r"(?![\d零〇一二两三四五六七八九十号个人楼层天月年日次位名张篇页条件份%])|整(?![理顿改合个天晚夜修治齐体洁装编])|钟(?![头表点楼声]))?)")


def _n(s: str) -> int:
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        return (_CN.get(a, 1) if a else 1) * 10 + (_CN.get(b, 0) if b else 0)
    v = 0
    for ch in s:
        v = v * 10 + _CN[ch]
    return v


def _month_end(y: int, m: int) -> int:
    return calendar.monthrange(y, m)[1]


class _NoSuchDay(ValueError):
    """写了日历上没有的一天（2 月 30 日、4 月 31 日）。"""


def _ymd(y: int, m: int, d: int, clamp: bool = False) -> tuple[int, int, int]:
    """明说的年月日。日历上没有这一天时报 _NoSuchDay：以前悄悄落到月底，多半是写错了日子（T96）。
    clamp：只给“每年 2 月 29 日”用，平年落在 28 日。"""
    if not (1 <= m <= 12 and 1 <= d <= 31):
        raise ValueError
    if d > _month_end(y, m) and not clamp:
        raise _NoSuchDay
    return y, m, min(d, _month_end(y, m))


_WDN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}
_SEVERAL = "一条提醒只能写一个星期几。几个星期几的，分几条建"
_NO_DAY = "日历上没有这一天。看一下月份和日子有没有写错"


def _unclear(s: str) -> str:
    """一条提醒只放得下一个星期几：“每周一三五”“周一到周五”认不了就明说（T95）。
    只看当时间用的那一段（T96）：内容里的“整理周一到周五的排班表”“每周五日常备份”不算。"""
    wk = r"(?:周|星期|礼拜)"
    m = re.match(r"\s*(?:提醒我?|记得|别忘了?)?\s*每?(?:个)?" + wk + r"([一二三四五六日天1-7])\s*(?:[到至]\s*" + wk + r"?|[~\-—]\s*" + wk + r")"
                 r"([一二三四五六日天1-7])(?![号楼点层个])", s)
    if m:
        if m.group(1) in "一1" and m.group(2) in "五5":
            return "“周一到周五”请写成“每个工作日”，比如“每个工作日 9点 打卡”"
        return _SEVERAL
    m = re.search(r"每(?:个)?" + wk + r"([一二三四五六日天]{2,})(.?)", s)
    if m:
        days = [_WDN[c] for c in m.group(1)]
        rising = all(a < b for a, b in zip(days, days[1:]))          # “一三五”是，“五一（下班）”“六一（早）”不是
        if rising and (len(days) >= 3 or not m.group(2) or re.match(r"[\s，,。；;、:：\d早上下中晚凌傍]", m.group(2))):
            return _SEVERAL
    # 过去的时间（T101）：“上周五 交报告”以前把“上”剩在内容里，存成了下一个周五
    m = re.match(r"\s*(?:提醒我?|记得|别忘了?)?\s*上(?:个)?(?:" + wk + r"[一二三四五六日天1-7]|月\s*\d{1,2}\s*[日号])", s)
    if m and not _RELATIVE.search(s[m.end():]):
        return "这是已经过去的时间。提醒要写以后的，比如“下周五 交报告”"
    return ""


_RELATIVE = re.compile(r"今天|今日|明天|明日|后天|今晚|今早|明早|明晚|(?:周|星期|礼拜)[一二三四五六日天1-7]|(?:天|周|个月|年|小时|分钟)[之以]?后")
PARSE_MAX = 500                     # 存下来的提醒最多这么长（create 里也是这个数）；再长的只认前面这些


def _wall(d: datetime, local: bool) -> datetime:
    """日历运算之后把钟点按那一天的规则重新换算（T91）。now().astimezone() 带的是“此刻”的固定偏移，
    跨过夏令时切换日再用它，时间会差一小时：12 月写“7 月 1 日 9 点”存成了 10 点。
    local：时区是这台机器的（按系统规则重算）。浏览器给了时区名的（ZoneInfo）自己会算，不用动；只给了偏移的没法知道规则，原样。"""
    return d.replace(tzinfo=None).astimezone() if local else d


def parse(text: str, now: datetime | None = None, local: bool | None = None) -> dict[str, Any]:
    """从一句话里取出时间和重复规则。返回 {"due": 时间戳或 None, "recur", "text": 去掉时间词之后的内容, "matched", "in_past"}。
    没写钟点的按 9:00；只写了钟点的，今天还没到就算今天，否则算明天。
    “3 点”这种没写上午下午的 1 到 6 点按下午；写成 3:00 的按字面。
    算出来的时间已经过了、又没有规则能把它顺延时（“今天 8 点”“2026-11-20”），原样返回并把 in_past 置真，由调用方让人改。
    规则的验收用例在 tests/vectors/remind_parse.json。"""
    local = now is None if local is None else local
    now = now or datetime.now().astimezone()
    # 连着的空白收成一个、只看前 PARSE_MAX 个字：规则里到处是 \s*，一长串空格会让它们反复试（T78）
    s = re.sub(r"[ \t\r\f\v]+", " ", text[:PARSE_MAX * 4])          # 换行留着：它是内容的一部分
    s, used = re.sub(r" ?\n[ \n]*", "\n", s)[:PARSE_MAX], []

    def take(pattern: str | re.Pattern) -> re.Match | None:
        nonlocal s
        m = (pattern if isinstance(pattern, re.Pattern) else re.compile(pattern)).search(s)
        if m:
            used.append(m.group(0).strip())
            s = s[:m.start()] + " " + s[m.end():]
        return m

    recur, date, shift = "", None, None        # date: (年, 月, 日)；shift: 相对现在的时间差
    bare_week = False                          # 写的是不带“本、这、下”的“周几”
    today = (now.year, now.month, now.day)
    plus = lambda days: (lambda d: (d.year, d.month, d.day))(now + timedelta(days=days))

    def weekday(target: int, base: int = 0) -> tuple[int, int, int]:
        return plus((target - now.weekday()) % 7 + base)

    no = lambda why: {"due": None, "recur": "", "text": text.strip(), "matched": [], "in_past": False, "unclear": why}
    unclear = _unclear(s)
    if unclear:
        return no(unclear)
    # ---- 重复 ----
    if m := take(r"每(?:个)?工作日"):
        recur, date = "weekdays", today
    elif m := take(r"每(?:个)?" + _WEEK):
        recur, date = "weekly", weekday(_WD[m.group(1)])
    elif m := take(r"每年\s*" + _NUM + r"\s*月\s*" + _NUM + r"\s*[日号]?"):
        recur = "yearly"
        try:
            date = _ymd(now.year, _n(m.group(1)), _n(m.group(2)), clamp=(_n(m.group(1)), _n(m.group(2))) == (2, 29))
        except _NoSuchDay:
            return no(_NO_DAY)
        except ValueError:
            date = None
    elif m := take(r"每(?:个)?月\s*(?:的)?\s*(?:" + _NUM + r"\s*[日号]|(月?[底末]|最后一天))"):
        day = 31 if m.group(2) else _n(m.group(1))
        if 1 <= day <= 31:
            recur, date = f"monthly:{day}", (now.year, now.month, min(day, _month_end(now.year, now.month)))
    elif m := take(r"每天|每日|每晚|每早"):
        recur, date = "daily", today
        if m.group(0) in ("每晚", "每早"):
            s = ("晚上" if m.group(0) == "每晚" else "早上") + s
    # ---- 日期 ----
    if date is None:
        try:
            if m := take(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*[日号]?"):
                date = _ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            elif m := take(r"(明年|后年)?\s*" + _NUM + r"\s*月\s*" + _NUM + r"\s*[日号]?"):
                y = now.year + {"明年": 1, "后年": 2}.get(m.group(1) or "", 0)
                date = _ymd(y, _n(m.group(2)), _n(m.group(3)))
                if not m.group(1) and date < today:
                    date = _ymd(y + 1, _n(m.group(2)), _n(m.group(3)))
            # “买 10-20 个鸡蛋”是数量（T96）；已经写了明天、周几的，后面的 1/2、Q4-12 是内容，不是日期（T101）
            elif m := (None if _RELATIVE.search(s) else take(r"(?<![\dA-Za-z:：])(\d{1,2})[-/](\d{1,2})(?![\d:：]|\s*[个只条件张篇页人次元块岁斤克米%])")):
                date = _ymd(now.year, int(m.group(1)), int(m.group(2)))
                if date < today:
                    date = _ymd(now.year + 1, int(m.group(1)), int(m.group(2)))
            elif m := take(r"(下下|下|本|这)?(?:个)?月\s*(?:的)?\s*(?:" + _NUM + r"\s*[日号]|(月?底|最后一天))") if re.search(r"月\s*(?:的)?\s*(?:" + _NUM + r"\s*[日号]|月?底|最后一天)|月底", s) else None:
                add = {"下下": 2, "下": 1}.get(m.group(1) or "", 0)
                y, mo = now.year + (now.month - 1 + add) // 12, (now.month - 1 + add) % 12 + 1
                date = (y, mo, _month_end(y, mo) if m.group(3) else min(_n(m.group(2)), _month_end(y, mo)))
            elif m := take(r"月底"):
                date = (now.year, now.month, _month_end(now.year, now.month))
            elif m := take(r"大后天"):
                date = plus(3)
            elif m := take(r"后天"):
                date = plus(2)
            elif m := take(r"明天|明日|明早|明晚"):
                date = plus(1)
                if m.group(0) in ("明早", "明晚"):
                    s = ("早上" if m.group(0) == "明早" else "晚上") + s
            elif m := take(r"今天|今日|今晚|今早"):
                date = today
                if m.group(0) == "今早":
                    s = "早上" + s
                if m.group(0) == "今晚":
                    s = "晚上" + s
            elif m := take(r"(下下|下|本|这)?(?:个)?" + _WEEK):
                pre, wd = m.group(1) or "", _WD[m.group(2)]
                if pre in ("下", "下下"):
                    date = plus(wd - now.weekday() + (7 if pre == "下" else 14))
                elif pre:                                   # “本周三、这周三”就是这一周的那天，过了也不挪
                    date = plus(wd - now.weekday())
                else:
                    date, bare_week = weekday(wd), True
            elif m := take(_NUM + r"\s*个半\s*(?:小时|钟头)\s*(?:之后|以后|后)"):      # 一个半小时后（T95：以前算成半小时）
                shift = timedelta(hours=_n(m.group(1)) + 0.5)
            elif m := take(r"(?<![\d.])(\d{1,3}\.\d)\s*(?:个)?\s*(?:小时|钟头)\s*(?:之后|以后|后)"):       # 1.5 小时后
                shift = timedelta(hours=float(m.group(1)))
            elif m := take(_NUM + r"\s*(?:个)?\s*(?:小时|钟头)\s*" + _NUM + r"\s*分钟?\s*(?:之后|以后|后)"):       # 1 小时 30 分钟后
                shift = timedelta(hours=_n(m.group(1)), minutes=_n(m.group(2)))
            elif m := take(r"(?<![\d.个])(半|" + _NUM + r")\s*(?:个)?\s*(分钟|小时|钟头|天|日|周|星期|个?月)\s*(?:之后|以后|后)"):
                n = 0.5 if m.group(1) == "半" else _n(m.group(2))
                unit = m.group(3)
                if unit in ("分钟",):
                    shift = timedelta(minutes=n)
                elif unit in ("小时", "钟头"):
                    shift = timedelta(hours=n)
                elif m.group(1) == "半" and unit in ("天", "日", "周", "星期"):
                    shift = timedelta(hours=12 if unit in ("天", "日") else 84)     # 半天是 12 小时，不是“今天”
                elif unit in ("天", "日"):
                    date = plus(int(n))
                elif unit in ("周", "星期"):
                    date = plus(int(n) * 7)
                elif m.group(1) == "半":
                    date = plus(15)
                else:
                    add = int(n)
                    y, mo = now.year + (now.month - 1 + add) // 12, (now.month - 1 + add) % 12 + 1
                    date = (y, mo, min(now.day, _month_end(y, mo)))
            elif m := take(r"(?<!\d)" + _NUM + r"\s*[日号](?!\d)"):
                d = _n(m.group(1))
                if 1 <= d <= 31:
                    y, mo = now.year, now.month
                    if d < now.day or d > _month_end(y, mo):       # 这个月没有这一天（2 月写 30 号）：是下个月的（T95）
                        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
                    date = (y, mo, min(d, _month_end(y, mo)))
        except _NoSuchDay:
            return no(_NO_DAY)
        except (ValueError, KeyError):
            date = None
    # ---- 钟点 ----
    _PERIOD = r"凌晨|半夜|深夜|午夜|夜里|夜间|清晨|早上|早晨|上午|中午|午后|下午|傍晚|晚上"
    clock, next_day = None, False
    m = take(_TIME)
    if m:
        ap = m.group(1) or ""
        literal = m.group(2) is not None                   # 写成 3:00 的按字面，不推断上午下午
        if literal:
            hh, mm = int(m.group(2)), int(m.group(3))
        else:
            hh = _n(m.group(4))
            tail = m.group(5) or ""
            bare = m.group(6) or m.group(7)
            mm = 30 if tail == "半" else 15 if tail == "一刻" else 45 if tail == "三刻" else (_n(bare) if bare else 0)
        if not ap and (p := take(_PERIOD)):                # 时段词和钟点没挨着：“早上 开会 6点”
            ap = p.group(0)
        ap = {"早": "早上", "清晨": "早上", "晚": "晚上", "午后": "下午"}.get(ap, ap)
        if ap in ("半夜", "深夜", "午夜", "夜里", "夜间"):        # 6 点以前是凌晨，以后是晚上
            ap = "凌晨" if hh < 6 or (hh == 12 and not literal) else "晚上"
        if ap in ("晚上", "今晚", "明晚") and hh in (0, 12):
            hh = 24                                        # 晚上 12 点、晚上 0 点是第二天的 0 点（“今晚0点”以前成了当天中午，T101）
        elif ap in ("下午", "傍晚", "晚上", "今晚", "明晚") and hh < 12:
            hh += 12
        elif ap == "中午" and hh < 11:
            hh += 12
        elif ap == "凌晨" and hh == 12:
            hh = 0
        elif not ap and not literal and 1 <= hh <= 6:
            hh += 12                                       # “3 点开会”几乎总是下午
        if 0 <= hh <= 24 and 0 <= mm < 60 and (hh < 24 or mm == 0 or ap):     # 晚上 12 点半是第二天 0:30；字面的 24:30 不认
            clock, next_day = (hh % 24, mm), hh == 24
    else:
        m = take(_PERIOD)
        if m:
            clock = {"凌晨": (1, 0), "早上": (8, 0), "早晨": (8, 0), "上午": (9, 0), "中午": (12, 0), "下午": (15, 0),
                     "傍晚": (18, 0), "晚上": (20, 0)}[m.group(0)]

    due, in_past = None, False
    if shift is not None:
        due = _wall(now + shift, local) if abs(shift) >= timedelta(days=1) else now + shift      # “3 天后”是同一个钟点；“2 小时后”是过 2 小时
    elif date is not None or clock is not None:
        y, mo, d = date or today
        hh, mm = clock or (9, 0)
        due = now.replace(year=y, month=mo, day=d, hour=hh, minute=mm, second=0, microsecond=0)
        if next_day:
            due += timedelta(days=1)
        if recur == "weekdays" and due.weekday() >= 5:
            due += timedelta(days=7 - due.weekday())
        due = _wall(due, local)
        if due <= now:
            if recur:                                      # 重复的：排到下一次
                due = datetime.fromtimestamp(next_due(due.timestamp(), recur, now.timestamp(), None if local else now.tzinfo), now.tzinfo)
            elif date is None:
                due = _wall(due + timedelta(days=1), local)    # 只写了钟点，而且今天已经过了
            elif bare_week:
                due = _wall(due + timedelta(days=7), local)    # 今天就是周几，而且时间已经过了
            else:
                in_past = True                             # 明说了哪一天：不替人挪
    rest = re.sub(r"\s+", " ", s).strip(" ，,。.；;：:、-—")
    rest = re.sub(r"^(?:提醒我?|记得|别忘了?|要)\s*", "", rest).strip(" ，,。.；;：:、-—")
    return {"due": due.timestamp() if due else None, "recur": recur, "text": rest or text.strip(), "matched": used, "in_past": in_past,
            "unclear": unclear}


def next_due(due: float, recur: str, after: float | None = None, tz: Any = None) -> float:
    """重复提醒的下一次：严格晚于 after（默认是现在）。"""
    after = time.time() if after is None else after
    d = datetime.fromtimestamp(due, tz) if tz else datetime.fromtimestamp(due).astimezone()
    out = d
    kind, _, arg = recur.partition(":")
    for _ in range(4000):
        if kind == "daily":
            d += timedelta(days=1)
        elif kind == "weekdays":
            d += timedelta(days=1)
            while d.weekday() >= 5:
                d += timedelta(days=1)
        elif kind == "weekly":
            d += timedelta(days=7)
        elif kind == "monthly":
            y, mo = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
            d = d.replace(year=y, month=mo, day=min(int(arg or d.day), _month_end(y, mo)))
        elif kind == "yearly":                      # 2 月 29 日的记着 29：平年落在 28，闰年回到 29
            d = d.replace(year=d.year + 1, day=min(int(arg or d.day), _month_end(d.year + 1, d.month)))
        else:
            return due
        out = _wall(d, tz is None)                  # d 只当“墙上的钟点”往前挪；真正的时刻按那一天的规则算（T91）
        if out.timestamp() > after:
            break
    return out.timestamp()


def fmt(ts: float, tz: Any = None) -> str:
    d = datetime.fromtimestamp(ts, tz) if tz else datetime.fromtimestamp(ts)
    return f"{d:%Y-%m-%d} 周{'一二三四五六日'[d.weekday()]} {d:%H:%M}"


def recur_label(recur: str) -> str:
    kind, _, arg = recur.partition(":")
    return RECUR_LABEL.get(kind, kind) + (f" {arg} 号" if kind == "monthly" and arg else "")


def client_tz(offset_minutes: Any, name: Any = None) -> Any:
    """浏览器给的 getTimezoneOffset()（UTC 减本地，单位分钟）。没给就用这台机器的时区。
    name：浏览器给的时区名（Intl…timeZone，如 Europe/Berlin）。认得就用它：有夏令时的地方只凭偏移算不对跨切换日的时间（T91）。"""
    if isinstance(name, str) and 0 < len(name) <= 64 and re.fullmatch(r"[A-Za-z0-9_+\-/]+", name):
        try:
            import zoneinfo
            return zoneinfo.ZoneInfo(name)
        except Exception:                      # 这台机器没有时区库、名字不认识：退回偏移
            pass
    if offset_minutes in (None, ""):
        return None
    try:
        minutes = int(float(offset_minutes))
        if isinstance(offset_minutes, bool) or abs(minutes) > 16 * 60:
            raise ValueError
        return timezone(timedelta(minutes=-minutes))
    except (TypeError, ValueError, OverflowError):
        raise KBError("tz_offset 要是分钟数（浏览器的 getTimezoneOffset()）") from None


def view(r: Any) -> dict[str, Any]:
    return {"id": r["id"], "text": r["text"], "due_at": r["due_at"], "recur": r["recur"] or "",
            "recur_label": recur_label(r["recur"] or ""), "status": r["status"], "created_at": r["created_at"],
            "done_at": r["done_at"], "overdue": r["status"] == "todo" and r["due_at"] <= time.time()}


def create(store: Store, text: str, due: float | None = None, recur: str | None = None, tz: Any = None) -> dict[str, Any]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        raise KBError("提醒是空的")
    now = datetime.now(tz) if tz else datetime.now().astimezone()
    try:
        p = parse(text, now, local=tz is None)
    except (ValueError, OverflowError):        # 0000 年、9999 年年底再加一天：日历上没有（T87）
        raise KBError("这个时间不对。写上“明天 9 点”“周五”“12-25 14:00”这样的时间") from None
    when = due if due else p["due"]
    if not when and p["unclear"]:
        raise KBError(p["unclear"])
    if not when:
        raise KBError("没有看出时间。写上“明天 9 点”“周五”“12-25 14:00”“每月 1 号”这样的时间，或手动选一个")
    if not due and p["in_past"]:               # 手动给了时间的不查：那是明确要的，存下后直接出现在到期列表里
        raise KBError(f"这个时间已经过了（{fmt(when, now.tzinfo)}）。改个时间再存")
    rc = p["recur"] if recur is None else recur
    kind, _, arg = rc.partition(":")
    if kind not in RECUR_LABEL or (arg and not (kind == "yearly" and arg == "29")
                                   and (kind != "monthly" or not re.fullmatch(r"([1-9]|[12]\d|3[01])", arg))):
        raise KBError(f"不认识的重复规则：{rc}")
    if not 0 < float(when) < 4102444800:        # 2100 年以前
        raise KBError("时间不对")
    if rc == "monthly":
        rc = f"monthly:{datetime.fromtimestamp(when, now.tzinfo).day}"
    at = datetime.fromtimestamp(when, now.tzinfo)
    if kind == "yearly" and ((at.month, at.day) == (2, 29) or (p["recur"] == "yearly" and re.search(r"每年\s*(?:0?2|二)\s*月\s*(?:29|二十九)", text))):
        rc = "yearly:29"
    rid = store.reminder_add(p["text"][:500], float(when), rc)
    return view(store.reminder_get(rid))


def _when(value: Any) -> float:
    """请求里给的时间（秒）。不是数、无穷大、2100 年以后的都拒绝：以前 act 不查，一个 inf 写进库，
    提醒列表的 JSON 里出现 Infinity，所有设备的提醒页都打不开（T84）。"""
    try:
        when = float(value)
    except (TypeError, ValueError, OverflowError):
        raise KBError("时间不对") from None
    if not 0 < when < 4102444800:               # 2100 年以前；NaN 两头的比较都是假
        raise KBError("时间不对")
    return when


def _base(store: Store, rid: str, keep: float | None = None, drop: bool = False) -> float | None:
    """重复提醒被推迟之前原定的时间（T95）。推迟只管这一期：完成之后的下一次要从原定的钟点、星期几算，
    以前从推迟后的时间算，“每天 9 点”推迟一小时就永远变成每天 10 点多。
    记在 meta 的 remind_base 里（{提醒 ID: 时间}）。keep：还没有记录时记下；drop：取出并删掉。返回原来记着的。"""
    got: list[float | None] = [None]

    def fn(old: str | None) -> str | None:
        try:
            m = {k: v for k, v in json.loads(old or "{}").items() if isinstance(v, (int, float))}
        except (ValueError, AttributeError):
            m = {}
        got[0] = m.get(rid)
        if keep is not None and rid not in m:
            m[rid] = keep
        elif drop and rid in m:
            del m[rid]
        else:
            return None
        return json.dumps(m)
    store.meta_update("remind_base", fn)
    return got[0]


def act(store: Store, rid: str, action: str, minutes: float = 0, due: float | None = None, text: str | None = None,
        tz: Any = None) -> dict[str, Any]:
    """tz：操作的人所在的时区（浏览器给的）。重复提醒的下一次、话里的时间都按它算；没给就按这台机器的。"""
    r = store.reminder_get(rid)
    if not r:
        raise KBError("没有这条提醒", 404)
    if action == "delete":
        store.reminder_delete(r["id"])
        _base(store, r["id"], drop=True)
        return {"id": r["id"], "deleted": True, "message": "已删除"}
    if action == "done":
        if r["recur"]:
            nxt = next_due(_base(store, r["id"], drop=True) or r["due_at"], r["recur"], tz=tz)
            store.reminder_update(r["id"], due_at=nxt, notified_at=None, done_at=time.time())
            return {**view(store.reminder_get(r["id"])), "message": f"已完成，下一次 {fmt(nxt, tz)}"}
        store.reminder_update(r["id"], status="done", done_at=time.time())
        msg = "已完成"
    elif action == "undo":
        store.reminder_update(r["id"], status="todo", done_at=None)
        msg = "已恢复"
    elif action == "snooze":
        when = _when(due) if due else _when(time.time() + max(1.0, min(float(minutes or 60), 5256000.0)) * 60)
        if r["recur"]:
            _base(store, r["id"], keep=r["due_at"])
        store.reminder_update(r["id"], status="todo", due_at=when, notified_at=None)
        msg = f"已推迟到 {fmt(when, tz)}"
    elif action == "edit":
        f: dict[str, Any] = {}
        if text is not None and not isinstance(text, str):
            raise KBError("text 应该是一段文字")
        if text is not None and text.strip():
            f["text"] = text.strip()[:500]
        if due:
            f.update(due_at=_when(due), notified_at=None)
            _base(store, r["id"], drop=True)               # 明说改了时间：以后按新的钟点重复
        if not f:
            raise KBError("没有要修改的内容")
        store.reminder_update(r["id"], **f)
        msg = "已保存"
    else:
        raise KBError(f"不认识的操作：{action}")
    return {**view(store.reminder_get(r["id"])), "message": msg}


def listing(store: Store, which: str = "todo", q: str = "") -> list[dict[str, Any]]:
    """which：todo 未完成（按到期时间）| due 已到期未完成 | all 全部（未完成在前）。"""
    rows = [view(r) for r in store.reminder_list()]
    q = q.strip().lower()
    if q:
        rows = [r for r in rows if q in r["text"].lower()]
    if which == "due":
        rows = [r for r in rows if r["overdue"]]
    elif which == "todo":
        rows = [r for r in rows if r["status"] == "todo"]
    return sorted(rows, key=lambda r: (r["status"] != "todo", r["due_at"] if r["status"] == "todo" else -(r["done_at"] or 0)))


# ---- 推送 ----
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随跳转：推送地址是管理员填的，跳到别处去的不算数（3xx 当失败）。"""

    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)
RETRY_WAIT = (60, 300)                 # 第 1 次失败后等 1 分钟，第 2 次失败后等 5 分钟；第 3 次还失败就放弃
LATE_AFTER = 600                       # 比原定时间晚了这么多秒才推出去的，正文前面写上原定时间
_retry: dict[str, tuple[int, float]] = {}      # 提醒 ID → (已经失败几次, 最早什么时候再试)。只在内存里，重启后重新数


def webhook(cfg: Config) -> str:
    c = cfg["remind"]
    return (os.environ.get(c.get("webhook_env") or "", "") if c.get("webhook_env") else "") or str(c.get("webhook") or "")


def push(cfg: Config, text: str, timeout: int = 10) -> None:
    """请求一次推送地址。地址里有 {text} 时把内容填进去发 GET（Bark、ntfy 的简单用法）；否则 POST 一段 JSON
    （title、text、content、msgtype 几种常见字段都带上，企业微信、飞书、钉钉的机器人和大多数通用 webhook 都认其中一种）。"""
    url = webhook(cfg)
    if not url:
        raise KBError("没有配置推送地址：在 kb.toml 的 [remind] 里填 webhook 或 webhook_env")
    if not re.match(r"^https?://", url):
        raise KBError("推送地址必须以 http:// 或 https:// 开头")
    body = "你有一条提醒到期了" if cfg["remind"].get("content") == "hint" else text
    title = str(cfg["remind"].get("title") or "kb 提醒")
    if "{text}" in url or "{title}" in url:
        req = urllib.request.Request(url.replace("{text}", urllib.parse.quote(body, safe="")).replace("{title}", urllib.parse.quote(title, safe="")))
    else:
        data = {"title": title, "text": body, "body": body, "content": body, "msgtype": "text", "msg_type": "text"}
        data["text"] = {"content": f"{title}：{body}"} if re.search(r"qyapi\.weixin|dingtalk|oapi\.", url) else body
        if "feishu" in url or "larksuite" in url:
            data["content"] = {"text": f"{title}：{body}"}
        req = urllib.request.Request(url, data=json.dumps(data, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
    req.add_header("User-Agent", "kb-remind")
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            if r.status >= 300:
                raise KBError(f"推送地址返回 {r.status}", 502)
    except urllib.error.HTTPError as e:              # 对方没收：是推送失败（502），不是请求写错了（T55）
        raise KBError(f"推送地址返回 {e.code}" + ("（不跟随跳转，请填最终的地址）" if 300 <= e.code < 400 else ""), 502) from None


def push_error(e: BaseException) -> str:
    """推送没成的原因，写给人看。不带地址：推送地址的路径里常常就是设备的密钥（Bark、ntfy），不能进响应和日志（T89）。"""
    import http.client
    import socket
    if isinstance(e, KBError):
        return str(e)
    why = getattr(e, "reason", e)
    if isinstance(e, (http.client.InvalidURL, UnicodeError)) or (isinstance(e, ValueError) and not isinstance(e, OSError)):
        return "推送地址写得不对（里面有空格或别的不该有的字符）"
    if isinstance(why, socket.gaierror):
        return "推送地址的域名解析不了"
    if isinstance(why, ConnectionRefusedError):
        return "推送地址拒绝连接"
    if isinstance(why, TimeoutError):
        return "推送地址没有回应（超时）"
    return f"连不上推送地址（{type(why).__name__}）"


def tick(cfg: Config, store: Store) -> int:
    """kb serve 每 30 秒调用一次：给到期、还没推送成功的提醒各推一次。返回推成功了几条。
    推成功才记下 notified_at；失败的过 1 分钟、5 分钟再试，三次都失败就放弃（也记下，不再试）。"""
    if not webhook(cfg):
        return 0
    n, alive = 0, set()
    for r in store.reminder_list():
        now = time.time()
        if not (r["status"] == "todo" and r["due_at"] <= now and not r["notified_at"]):
            continue
        alive.add(r["id"])
        tries, not_before = _retry.get(r["id"], (0, 0.0))
        if now < not_before:
            continue
        late = now - r["due_at"] > LATE_AFTER and cfg["remind"].get("content") != "hint"
        try:
            push(cfg, (f"（原定 {fmt(r['due_at'])}）" if late else "") + r["text"])
        except Exception as e:
            tries += 1
            if tries > len(RETRY_WAIT):
                _retry.pop(r["id"], None)
                store.reminder_update(r["id"], notified_at=now)
                print(f"[remind] 推送失败 {tries} 次，不再重试（提醒 {r['id']}）：{push_error(e)}", flush=True)
            else:
                _retry[r["id"]] = (tries, now + RETRY_WAIT[tries - 1])
                print(f"[remind] 推送失败，{RETRY_WAIT[tries - 1] // 60} 分钟后再试（提醒 {r['id']}）：{push_error(e)}", flush=True)
            continue
        _retry.pop(r["id"], None)
        store.reminder_update(r["id"], notified_at=now)
        n += 1
    for rid in [k for k in _retry if k not in alive]:      # 已经完成、删除或推迟的，不留在表里
        del _retry[rid]
    return n
