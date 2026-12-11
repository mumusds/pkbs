"""内容相近的判断：给正文算一个 64 位的相似度指纹（simhash），两篇文档的指纹只差几位就说明内容大体相同。

用在两处：
  - 入库时发现“同一篇文章从两个网站各存了一份”，转到待确认让用户决定留不留；
  - kb refresh --type web 判断网页的正文有没有实质变化（见 changed_chars）。

全部在本机计算，不调用模型。
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Any

MIN_CHARS = 400          # 太短的正文指纹不稳定，不参与比较
MAX_CHARS = 120_000      # 只看前这么多字，够判断是不是同一篇

_FM = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_NOISE = re.compile(r"<!--.*?-->|[\W_]+", re.DOTALL)


def normalize(text: str) -> str:
    """去掉文档头部、标点和空白，转小写：排版不同不该影响判断。"""
    return _NOISE.sub("", _FM.sub("", text, count=1)).lower()[:MAX_CHARS]


def simhash(text: str) -> str:
    """返回 16 位十六进制的指纹；正文太短时返回空字符串。"""
    t = normalize(text)
    if len(t) < MIN_CHARS:
        return ""
    grams = Counter(t[i:i + 4] for i in range(len(t) - 3))
    # 每个 4 字片段哈希成 8 个字节；按“第几个字节取什么值”计数，最后再换算成每一位的得票，比逐位累加快得多
    tally = [[0] * 256 for _ in range(8)]
    for g, w in grams.items():
        for pos, byte in enumerate(hashlib.blake2b(g.encode("utf-8"), digest_size=8).digest()):
            tally[pos][byte] += w
    total = sum(grams.values())
    out = 0
    for pos in range(8):
        for bit in range(8):
            ones = sum(n for value, n in enumerate(tally[pos]) if value >> bit & 1)
            if ones * 2 > total:
                out |= 1 << (pos * 8 + bit)
    return f"{out:016x}"


def distance(a: str, b: str) -> int:
    """两个指纹相差的位数（0 到 64）。"""
    return (int(a, 16) ^ int(b, 16)).bit_count()


def nearest(store: Any, sig: str, exclude_id: str, max_distance: int, same_page: str = "") -> tuple[Any, int] | None:
    """在已入库和待确认的文档里找指纹最接近的一篇；差距超过 max_distance 时返回 None。
    same_page 是这篇文档所在的网址：同一个网页的整页和节选互相不算重复。"""
    if not sig or max_distance <= 0:
        return None
    best: tuple[str, int] | None = None
    mine = int(sig, 16)
    for item_id, other, key in store.simhashes():             # 只读三列（T81：以前把整张表每一列都读出来，两万篇要 50 毫秒）
        if item_id == exclude_id or (same_page and key.split("#sel-")[0] == same_page):
            continue
        try:
            d = (mine ^ int(other, 16)).bit_count()
        except ValueError:
            continue
        if d <= max_distance and (best is None or d < best[1]):
            best = (item_id, d)
    row = store.get(best[0]) if best else None
    return (row, best[1]) if row is not None else None


def _lines(md: str) -> Counter:
    """把正文拆成行，去掉数字和标点后计数。数字去掉是因为阅读数、日期这类内容每次抓取都不一样。"""
    out: Counter = Counter()
    for ln in md.split("\n"):
        key = re.sub(r"[\W_\d]+", "", ln).lower()
        if len(key) >= 8:                     # 很短的行多半是按钮、菜单、时间
            out[key] += 1
    return out


def changed_chars(old_md: str, new_md: str) -> int:
    """两次抓到的正文相差多少字：新出现的行加上消失的行（顺序变化不算）。"""
    a, b = _lines(old_md), _lines(new_md)
    return sum(len(k) * n for k, n in ((a - b) + (b - a)).items())
