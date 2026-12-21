"""链接清单：一个文本文件里存着一批网址，夹着几行说明。

解析规则（按你平时记清单的习惯定的）：
  - 文件名是这份清单的主题，会作为标签带给里面的每一条。随手起的名字（urls、新建文本文档 (2)、
    2026-12-09）说不出内容，不当作标签（generic_topic），收藏清单的索引页照样用它作名字。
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

# 成对的括号算网址的一部分（维基百科的词条 …/Python_(编程语言)）；落单的右括号是句子的，不是网址的
URL_RE = re.compile(r"https?://(?:[^\s<>\"'（）()】，。；、！？：“”‘’《》「」]|\([^\s<>\"'()]*\))+", re.I)
LIST_EXT = {".txt", ".text", ".url", ".urls", ".list"}


# 说不出内容的清单文件名（T41）：去掉数字、日期、“副本”“copy”“我的”之后，只剩这些词（或什么都不剩）
GENERIC_WORDS = {
    "url", "urls", "link", "links", "list", "lists", "bookmark", "bookmarks", "favorite", "favorites", "favourites",
    "new", "temp", "tmp", "test", "untitled", "export", "exported", "download", "downloads", "file", "text",
    "链接", "网址", "清单", "列表", "书签", "收藏", "收藏夹", "新建", "新建文本文档", "新建文本文件", "文本文档",
    "未命名", "未命名文档", "无标题", "临时", "测试", "导出", "下载", "文件",
}
_FILLER = {"my", "copy", "of", "副本", "的副本", "我的"}


def generic_topic(name: str) -> bool:
    """清单的文件名是不是随手起的、说不出内容（urls、links-2、新建文本文档 (2)、我的收藏、20261209）。

    这样的名字不当作标签，也不作为分类的参考；收藏清单的索引页（`_collections`）和文档的 collections 照样用它。"""
    words = []
    for w in re.split(r"[\s_\-.()（）\[\]【】]+", str(name or "").strip().lower()):
        w = w.removeprefix("我的") if len(w) > 2 else w
        if w and not w.isdigit() and w not in _FILLER:
            words.append(w)
    return all(w in GENERIC_WORDS for w in words)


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
    text = convert.decode_bytes(path.read_bytes(), meta=False)
    if path.suffix.lower() == ".url" and re.search(r"(?im)^\[InternetShortcut\]", text):
        # Windows 的网页快捷方式：只要 URL= 那一行，[InternetShortcut]、IconIndex= 这些不是备注（T84）
        text = "\n".join(m.group(1).strip() for m in re.finditer(r"(?im)^URL=(\S+)", text))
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

    seen = {"list": None, "n": 0, "hit": False}

    def pending_has_url() -> bool:
        """还没归属的这几行里有没有网址。只看新加的行：以前每来一行就把整段拼起来再找一遍，两万行连着的文字要十几秒（T101）。"""
        if seen["list"] is not pending or seen["n"] > len(pending):
            seen.update(list=pending, n=0, hit=False)
        for ln in pending[seen["n"]:]:
            seen["hit"] = seen["hit"] or bool(URL_RE.search(ln))
        seen["n"] = len(pending)
        return seen["hit"]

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
        line = re.sub(r"^(?:[-*+•]|\d+[.、)])\s+(?=https?://\S+$)", "", raw.strip())      # “- https://…”“1. https://…”也是网址行（T96）
        if not line:
            heading, last_key = [], None
            if pending:
                blank_since_text = True
            continue
        if _is_url_line(line):
            if pending and pending_has_url():
                flush_pending()                  # 上一行是“网址 说明”写在一起的：它自己是一条，不是这一条的标题（T96；以前整条丢了）
            elif pending:
                heading, pending = pending, []
            add(line, heading)
            last_key, blank_since_text = source_key(line.rstrip(".,;")), False
            continue
        # 文字行
        if last_key is not None:                 # 紧跟在链接后面：是上一条的备注
            merged[last_key].notes.append(line)
            continue
        if pending and pending_has_url() and (blank_since_text or URL_RE.search(line)):
            flush_pending()                      # 上一段文字自成一条，新的一段重新开始；连着两行各带一个网址的也是两条（T96）
        blank_since_text = False
        pending.append(line)
    flush_pending()
    return LinkList(path=path, topic=topic, entries=list(merged.values()))
