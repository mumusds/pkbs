"""链接清单：一个文本文件里存着一批网址，夹着几行说明。

解析规则（按你平时记清单的习惯定的）：
  - 文件名是这份清单的主题，会作为标签带给里面的每一条。
  - 以 http 开头的行是一条链接。
  - 链接上方的文字是它的说明；说明对紧挨着的连续几条链接都有效，遇到空行为止。
  - 紧跟在链接下一行（中间没有空行）的文字，是上一条链接的备注。
  - 一段不含链接行、但文字里带着网址的内容（比如一条安装命令），记为那个网址的备注。
  - 同一个网址出现多次，合并成一条，说明也合并。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import convert, github

URL_RE = re.compile(r"https?://[^\s<>\"'）)】，。；]+")
LIST_EXT = {".txt", ".text", ".url", ".urls", ".list"}


@dataclass
class Entry:
    url: str
    notes: list[str] = field(default_factory=list)

    @property
    def note(self) -> str:
        return "；".join(dict.fromkeys(n for n in self.notes if n))


@dataclass
class LinkList:
    path: Path
    topic: str
    entries: list[Entry]


def source_key(url: str) -> str:
    """与入库时相同的规范化：同一个仓库、同一篇文章只算一条。"""
    return github.canonical(url) or convert.canonical_url(url)


def _is_url_line(line: str) -> bool:
    return bool(re.match(r"^https?://\S+$", line))


def looks_like_list(path: Path, text: str | None = None) -> bool:
    """.url 一律算清单；文本文件里“网址行”占非空行一半以上、且至少有一条时算清单。"""
    ext = path.suffix.lower()
    if ext in {".url", ".urls", ".list"}:
        return True
    if ext not in LIST_EXT:
        return False
    if text is None:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return False
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    urls = sum(1 for ln in lines if _is_url_line(ln))
    return urls >= 1 and urls * 2 >= len(lines)


def parse(path: Path) -> LinkList:
    text = convert.decode_bytes(path.read_bytes())
    topic = path.stem.strip()
    merged: dict[str, Entry] = {}

    def add(url: str, notes: list[str]) -> None:
        url = url.rstrip(".,;")
        e = merged.setdefault(source_key(url), Entry(url))
        e.notes.extend(n for n in notes if n and n != topic)

    pending: list[str] = []        # 还没归属的说明行
    heading: list[str] = []        # 正在生效的说明（对连续的链接行有效）
    last_key: str | None = None    # 上一行是链接时，它的键
    blank_since_text = False

    def flush_pending() -> None:
        """一段文字后面没有跟链接：如果文字里带网址，就记为那个网址的备注。"""
        nonlocal pending
        if pending:
            block = " ".join(pending)
            found = URL_RE.findall(block)
            if found:
                add(found[0], [block])
        pending = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            heading, last_key = [], None
            if pending:
                blank_since_text = True
            continue
        if _is_url_line(line):
            if pending:
                heading, pending = pending, []
            add(line, heading)
            last_key, blank_since_text = source_key(line.rstrip(".,;")), False
            continue
        # 文字行
        if last_key is not None:                 # 紧跟在链接后面：是上一条的备注
            merged[last_key].notes.append(line)
            continue
        if blank_since_text and pending and URL_RE.search(" ".join(pending)):
            flush_pending()                      # 上一段文字自成一条，新的一段重新开始
        blank_since_text = False
        pending.append(line)
    flush_pending()
    return LinkList(path=path, topic=topic, entries=list(merged.values()))
