"""查询统计（kb stats）：从查询日志里看出知识库用得怎么样、哪里该补。

日志在 .kb/queries.jsonl，每次查找和阅读各记一行（见 search.log_query）。这里只读它，不改。
回答四个问题：
  - 哪些词搜不到（库里缺内容，或者词不对路）；
  - 哪些查找有结果却没人读（结果可能不对）；
  - 哪些文档常被读（值得维护好）；
  - 哪些文档这段时间从没被搜到也没被读（可能该清理，或者标题、标签没写好）。
"""
from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from .config import Config

READ_WINDOW = 600        # 查找之后这么多秒内读了其中一条结果，算这次查找“有用”
SKIP_DEVICES = {"eval"}


def log_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "queries.jsonl"


def _ts(s: str) -> float:
    try:
        return time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0.0


def records(cfg: Config, days: float = 30) -> Iterator[dict[str, Any]]:
    cutoff = time.time() - days * 86400 if days > 0 else 0
    try:
        with open(log_file(cfg), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(r, dict):
                    continue
                # 字段的类型不对的（手改过、别的程序写的）规整掉，不让一行坏记录把整个统计弄出栈（T95）
                r["hits"] = [h for h in r["hits"] if isinstance(h, str)] if isinstance(r.get("hits"), list) else []
                if any(k in r and not isinstance(r[k], str) for k in ("query", "read", "device", "ts")):
                    continue
                r["_t"] = _ts(r.get("ts", ""))
                if r["_t"] >= cutoff and r.get("device") not in SKIP_DEVICES:
                    yield r
    except OSError:
        return


def _norm(q: str) -> str:
    return " ".join(str(q).lower().split())


def pairs(recs: list[dict[str, Any]], ref_to_id: dict[str, str]) -> list[tuple[dict[str, Any], str]]:
    """把“查找”和它之后同一台设备读的文档配对：返回 [(查找记录, 读的文档 ID)]。"""
    out: list[tuple[dict[str, Any], str]] = []
    last: dict[str, dict[str, Any]] = {}
    for r in recs:
        dev = r.get("device") or "local"
        if "query" in r:
            last[dev] = r
        elif "read" in r and dev in last and r["_t"] - last[dev]["_t"] <= READ_WINDOW:
            doc = ref_to_id.get(r["read"], r["read"])
            hits = last[dev].get("hits") or []
            if doc in hits or r["read"] in hits:
                out.append((last[dev], doc))
    return out


def compute(cfg: Config, store: Any, days: float = 30, top: int = 10) -> dict[str, Any]:
    recs = list(records(cfg, days))
    lib = Path(cfg["paths"]["library"]).as_posix().rstrip("/") + "/"      # 写成 ./raw_mds 也对得上（T91）
    docs = {r["id"]: r for r in store.list("archived") if r["doc_path"]} if store is not None else {}
    ref_to_id = {r["doc_path"][len(lib):] if r["doc_path"].startswith(lib) else r["doc_path"]: i for i, r in docs.items()}

    def title(doc: str) -> str:
        return (docs[doc]["title"] if doc in docs else "") or doc

    searches = [r for r in recs if "query" in r and not r.get("private")]
    private_searches = sum(1 for r in recs if "query" in r and r.get("private"))
    reads = [r for r in recs if "read" in r]
    zero = Counter(_norm(r["query"]) for r in searches if not r.get("hits"))
    useful = pairs(recs, ref_to_id)
    useful_ids = {id(s) for s, _ in useful}
    useful_words = {_norm(q["query"]) for q, _ in useful}        # 同一个词查了几次、有一次读了结果，就不算“没人读”
    unread = Counter(_norm(r["query"]) for r in searches
                     if r.get("hits") and id(r) not in useful_ids and _norm(r["query"]) not in useful_words)
    asked = Counter(_norm(r["query"]) for r in searches)
    from . import tags as tagmod
    hidden = {i for i, r in docs.items() if r["privacy"] == "local"} | tagmod.private_ids(cfg, store)      # 私密文档不进“常读的文档”（T58；旧日志里还有路径）
    read_docs = Counter(d for d in (ref_to_id.get(r["read"], r["read"]) for r in reads if r["read"]) if d not in hidden)
    hit_docs = Counter(h for r in searches for h in r.get("hits") or [])
    touched = set(read_docs) | set(hit_docs)
    cold = sorted((r for i, r in docs.items() if i not in touched and i not in hidden
                   and r["added_at"] < time.time() - min(days, 14) * 86400), key=lambda r: r["added_at"])
    ms = sorted(r["ms"] for r in searches if isinstance(r.get("ms"), int))
    deep_ms = sorted(r["ms"] for r in searches if isinstance(r.get("ms"), int) and r.get("mode") == "query")
    n = len(searches)
    return {
        "days": days, "searches": n, "private_searches": private_searches, "reads": len(reads),
        "first": min((r["_t"] for r in recs), default=None),
        "zero_hit": sum(zero.values()), "zero_rate": round(sum(zero.values()) / n, 3) if n else None,
        "fallback": sum(1 for r in searches if r.get("fallback")),
        "semantic": sum(1 for r in searches if r.get("mode") == "query"),
        "useful": len(useful_ids), "useful_rate": round(len(useful_ids) / n, 3) if n else None,
        "median_ms": ms[len(ms) // 2] if ms else None, "median_deep_ms": deep_ms[len(deep_ms) // 2] if deep_ms else None,
        "devices": [{"name": k, "searches": v} for k, v in Counter(r.get("device") or "local" for r in searches).most_common(top)],
        "top_queries": [{"query": q, "count": c} for q, c in asked.most_common(top)],
        "zero_queries": [{"query": q, "count": c} for q, c in zero.most_common(top)],
        "unread_queries": [{"query": q, "count": c} for q, c in unread.most_common(top)],
        "top_docs": [{"id": d, "title": title(d), "reads": c, "hits": hit_docs.get(d, 0)} for d, c in read_docs.most_common(top)],
        "cold_count": len(cold), "docs": len(docs),
        "cold_docs": [{"id": r["id"], "title": r["title"] or r["id"], "category": r["category"],
                       "added": time.strftime("%Y-%m-%d", time.localtime(r["added_at"]))} for r in cold[:top]],
    }


def format_stats(s: dict[str, Any]) -> str:
    if not s["searches"] and not s["reads"]:
        return "没有查询记录。" if not s["days"] else f"最近 {s['days']:g} 天没有查询记录。"

    def pct(v: float | None) -> str:
        return "—" if v is None else f"{v:.0%}"

    out = [("全部记录" if not s["days"] else f"最近 {s['days']:g} 天") + f"：查找 {s['searches']} 次，阅读 {s['reads']} 次"
           + (f"（另有 {s['private_searches']} 次私密查找，不计入下面的统计）" if s["private_searches"] else ""),
           f"  没有结果 {s['zero_hit']} 次（{pct(s['zero_rate'])}） · 查完读了结果 {s['useful']} 次（{pct(s['useful_rate'])}）"
           f" · 用了语义检索 {s['semantic']} 次，其中 {s['fallback']} 次是关键词没命中后自动改用的"]
    if s["median_ms"] is not None:
        out.append(f"  耗时中位数 {s['median_ms']} 毫秒" + (f"，语义检索 {s['median_deep_ms']} 毫秒" if s["median_deep_ms"] else ""))
    if len(s["devices"]) > 1:
        out.append("  按设备：" + " · ".join(f"{d['name']} {d['searches']}" for d in s["devices"]))

    def block(head: str, rows: list[dict], line) -> None:
        if rows:
            out.extend(["", head] + [f"  {line(r)}" for r in rows])

    block("搜不到的词（库里缺这方面的内容，或者换个说法才搜得到）：", s["zero_queries"],
          lambda r: f"{r['count']:>3} 次  {r['query']}")
    block("有结果但没人读的查找（结果可能不对路；可以加进评测集：kb eval add）：", s["unread_queries"],
          lambda r: f"{r['count']:>3} 次  {r['query']}")
    block("读得最多的文档：", s["top_docs"], lambda r: f"读 {r['reads']:>3} 次 · 搜到 {r['hits']:>3} 次  {r['title']}  （{r['id']}）")
    if s["cold_docs"]:
        out += ["", f"这段时间没被搜到也没被读的文档 {s['cold_count']} / {s['docs']} 篇，入库最早的几篇："]
        out += [f"  {r['added']}  {r['title']}  （{r['category']} · {r['id']}）" for r in s["cold_docs"]]
    return "\n".join(out)
