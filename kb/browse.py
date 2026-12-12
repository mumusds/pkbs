"""按头部字段浏览：开源项目排行、网址逐条查找（规格：docs/04-PIPELINE.md 10.5）。

都只读文档头部索引（tags.head_index）和“网址”文档里的书签行，不走 QMD、不调用模型。
匹配是字面的：按空白拆词，每个词都要出现（小写比较）。
"""
from __future__ import annotations

import urllib.parse
from typing import Any

from . import linklist, quick
from . import tags as tagmod
from .config import Config
from .pipeline import read_frontmatter
from .search import KBError

REPO_SORTS = ("stars", "pushed", "added")
DOMAINS_MAX = 8


def _words(q: str) -> list[str]:
    return [w for w in str(q or "").lower().split() if w]


def _hit(words: list[str], *fields: Any) -> bool:
    hay = "\n".join(" ".join(f) if isinstance(f, (list, tuple)) else str(f or "") for f in fields).lower()
    return all(w in hay for w in words)


def _visible(cfg: Config, store: Any, doc_id: str, h: dict[str, Any], private: bool) -> bool:
    """已入库，而且不是“私密但没带私密权限”。私密看头部和状态库两边（tags.private_doc）。"""
    if store is None:
        return private or h.get("privacy") != "local"
    row = store.get(doc_id)
    if not row or row["status"] != "archived":
        return False
    return private or not tagmod.private_doc(cfg, store, row=row, head=h)


def _archived(store: Any, doc_id: str) -> bool:
    """状态库里是“已入库”。镜像客户端没有状态库（store 为 None）：文件在就算。"""
    if store is None:
        return True
    row = store.get(doc_id)
    return bool(row and row["status"] == "archived")


def repos(cfg: Config, store: Any = None, *, q: str = "", category: str = "", language: str = "", sort: str = "stars",
          n: int = 50, offset: int = 0, private: bool = False) -> dict[str, Any]:
    """收藏的开源项目，按星标数、最近提交或存入时间排。"""
    if sort not in REPO_SORTS:
        raise KBError(f"不认识的排序 {sort!r}，可选：{'、'.join(REPO_SORTS)}")
    if category and category not in cfg.categories:
        raise KBError(f"没有分类 {category!r}")
    words, lang = _words(q), language.strip().lower()
    rows = []
    for doc_id, h in tagmod.head_index(cfg, store).items():
        if h.get("source_type") != "repo" or not _visible(cfg, store, doc_id, h, private):
            continue
        if (category and h.get("category") != category) or (lang and str(h.get("language") or "").lower() != lang):
            continue
        if words and not _hit(words, h.get("title"), h.get("repo"), h.get("tags"), h.get("note"), h.get("repo_description")):
            continue
        rows.append(h)
    title = lambda h: str(h.get("title") or "").lower()           # noqa: E731
    rows.sort(key=title)                                         # 相同时按标题：先排好，后面的排序是稳定的
    if sort == "stars":
        rows.sort(key=lambda h: (h.get("stars") is None, -(h.get("stars") or 0)))      # 没有星标数的排最后
    else:
        key = "pushed_at" if sort == "pushed" else "captured_at"
        rows.sort(key=lambda h: str(h.get(key) or ""), reverse=True)
        rows.sort(key=lambda h: not h.get(key))                  # 没有日期的排最后
    n, offset = max(1, min(int(n), 100)), max(0, int(offset))
    keep = ("id", "title", "repo", "stars", "language", "pushed_at", "archived", "stale", "category", "tags", "note", "captured_at")
    return {"total": len(rows), "refreshed_at": max((str(h.get("refreshed_at") or "") for h in rows), default=""),
            "items": [{k: h.get(k) for k in keep} for h in rows[offset:offset + n]]}


def host_of(url: str) -> str:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def links(cfg: Config, store: Any = None, *, q: str = "", domain: str = "", n: int = 50, offset: int = 0,
          private: bool = False) -> dict[str, Any]:
    """网址逐条查找：书签（“网址”文档里的每一行）和已入库内容的来源网址合成一张表，每个网址一行。"""
    heads = tagmod.head_index(cfg, store)
    lib = cfg.path("library")
    rows: dict[str, dict[str, Any]] = {}                          # 规范化的网址 → 一行
    for doc_id, h in heads.items():                               # 1. 书签
        if h.get("source_type") != "link" or not _visible(cfg, store, doc_id, h, private):
            continue
        try:
            body = read_frontmatter(lib / h["path"])[1]
        except (OSError, UnicodeDecodeError):
            continue
        topic = str(h.get("title") or "")
        src = {"kind": "bookmark", "id": doc_id, "title": topic}
        for r in quick.parse_rows(body):
            key = linklist.source_key(r["url"])
            if key in rows:
                continue                                          # 同一个网址收在两个主题里：留先遇到的
            rows[key] = {"url": r["url"], "host": host_of(r["url"]), "title": r["title"] or r["url"], "note": r["note"],
                         "tags": r["tags"], "date": r["date"] or str(h.get("captured_at") or ""), "from": src, "also": [],
                         "_hay": (r["title"], r["url"], r["note"], r["summary"], r["tags"], topic.removeprefix("网址："))}
    for doc_id, h in heads.items():                               # 2. 已入库内容的来源网址
        url = str(h.get("source_url") or "")
        if not url.startswith("http") or h.get("source_type") in ("link", "collection"):
            continue
        if not _visible(cfg, store, doc_id, h, private):
            continue
        key = linklist.source_key(url)
        if key in rows:
            if rows[key]["from"]["kind"] == "bookmark":
                rows[key]["also"].append(doc_id)                  # 书签那一行留着，记下“这个网址也入库了”
            continue
        rows[key] = {"url": url, "host": host_of(url), "title": str(h.get("title") or url), "note": str(h.get("note") or ""),
                     "tags": list(h.get("tags") or []), "date": str(h.get("captured_at") or ""),
                     "from": {"kind": "item", "id": doc_id, "title": str(h.get("title") or ""), "type": str(h.get("source_type") or "")},
                     "also": [], "_hay": (h.get("title"), url, h.get("note"), h.get("tags"))}
    words = _words(q)
    hits = [r for r in rows.values() if not words or _hit(words, *r["_hay"])]
    counts: dict[str, int] = {}
    for r in hits:                                                # 网站的计数是套用 domain 之前的
        if r["host"]:
            counts[r["host"]] = counts.get(r["host"], 0) + 1
    top = sorted(counts, key=lambda d: (-counts[d], d))
    domains = [{"host": d, "count": counts[d]} for d in top[:DOMAINS_MAX]]
    rest = len(hits) - sum(x["count"] for x in domains)
    if rest > 0:
        domains.append({"host": "", "count": rest})               # “其他”
    dom = domain.strip().lower().removeprefix("www.")
    if dom:
        hits = [r for r in hits if r["host"] == dom or r["host"].endswith("." + dom)]
    hits.sort(key=lambda r: r["title"].lower())
    hits.sort(key=lambda r: r["date"], reverse=True)              # 日期新的在前，相同时按标题
    n, offset = max(1, min(int(n), 200)), max(0, int(offset))
    return {"total": len(hits), "domains": domains,
            "items": [{k: v for k, v in r.items() if k != "_hay"} for r in hits[offset:offset + n]]}
