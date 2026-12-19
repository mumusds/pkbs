"""检索评测（kb eval）：一组“这个问题应该搜到这篇文档”的样例，用来在改配置、换模型、升级之后确认检索没有变差。

评测集是知识库目录下的 eval/queries.json：
  {"queries": [{"query": "怎么让缓存落盘", "expect": ["06296e16db"], "category": "", "note": ""}]}
expect 写文档 ID（或 ID 前缀、相对路径），写多个时搜到任何一个都算对。

样例从哪来：自己加（kb eval add "问题" <ID>）；或者从查询日志里挑（kb eval suggest）——
你查过、并且随后读了的那篇文档，就是这个问题的答案。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import search, stats
from .config import Config
from .search import KBError

MODES = {"keyword": "关键词", "auto": "默认（关键词，没结果改语义）", "semantic": "语义", "rerank": "语义 + 重排序"}


def path_of(cfg: Config) -> Path:
    return cfg.root / "eval" / "queries.json"


def load(cfg: Config) -> list[dict[str, Any]]:
    try:
        obj = json.loads(path_of(cfg).read_text(encoding="utf-8"))
    except OSError:
        return []
    except ValueError as e:
        raise KBError(f"{path_of(cfg)} 不是合法的 JSON：{e}") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("queries", []), list):
        raise KBError(f"{path_of(cfg)} 的格式不对：最外层要是 {{\"queries\": [...]}}")
    out = []
    for q in obj.get("queries", []):           # 手写的评测集：expect 写成一个字符串的当一项（以前按字符逐个比，谁都能“命中”）
        if not isinstance(q, dict) or not isinstance(q.get("query"), str) or not q["query"].strip():
            continue
        expect = [q["expect"]] if isinstance(q.get("expect"), str) else q.get("expect")
        expect = [e.strip() for e in expect if isinstance(e, str) and e.strip()] if isinstance(expect, list) else []
        if expect:
            out.append({**q, "expect": expect})
    return out


def save(cfg: Config, queries: list[dict[str, Any]]) -> None:
    f = path_of(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"queries": queries}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(f)


def add(cfg: Config, store: Any, query: str, refs: list[str], category: str = "", note: str = "") -> dict[str, Any]:
    if not query.strip():
        raise KBError("问题是空的。用法：kb eval add \"问题\" <文档 ID>")
    if category and category not in cfg.categories:        # 写错的分类以前照收，评测时这一题永远找不到（T99）
        raise KBError(f"没有分类 {category!r}。现有的：{'、'.join(cfg.categories)}")
    ids = []
    for ref in refs:
        rows = store.find_prefix(ref)
        if len(rows) == 1 and rows[0]["status"] != "archived":
            raise KBError(f"{ref!r} 这一篇还没有入库（或已经失效、删除），不能当作评测的答案")
        if len(rows) != 1:
            raise KBError(f"{ref!r} 匹配到 {len(rows)} 篇已入库的文档；请写准确的文档 ID（kb find 结果里的“引用”）")
        ids.append(rows[0]["id"])
    queries = load(cfg)
    for q in queries:
        if q["query"].strip() == query.strip() and (q.get("category") or "") == category:
            q["expect"] = list(dict.fromkeys([*q["expect"], *ids]))
            save(cfg, queries)
            return q
    item = {"query": query.strip(), "expect": ids, **({"category": category} if category else {}),
            **({"note": note} if note else {})}
    save(cfg, queries + [item])
    return item


def suggest(cfg: Config, store: Any, days: float = 90, limit: int = 20) -> list[dict[str, Any]]:
    """从日志里找“查了之后读了”的组合，去掉评测集里已有的。出现次数多的排前面。"""
    lib = Path(cfg["paths"]["library"]).as_posix().rstrip("/") + "/"
    docs = {r["id"]: r for r in store.list("archived") if r["doc_path"]}
    ref_to_id = {r["doc_path"][len(lib):]: i for i, r in docs.items() if r["doc_path"].startswith(lib)}
    have = {(q["query"].strip(), d) for q in load(cfg) for d in q["expect"]}
    from . import tags as tagmod
    hidden = tagmod.private_ids(cfg, store)                  # 头部或状态库任何一边写着私密的
    count: dict[tuple[str, str, str], int] = {}
    for s, doc in stats.pairs(list(stats.records(cfg, days)), ref_to_id):
        if s.get("private") or doc not in docs or doc in hidden:
            continue                           # 私密文档不进评测集：这个文件不按私密资料保管
        key = (s["query"].strip(), doc, s.get("category") or "")
        if (key[0], doc) not in have:
            count[key] = count.get(key, 0) + 1
    out = [{"query": q, "expect": [d], "title": docs[d]["title"] or d, "times": n, **({"category": c} if c else {})}
           for (q, d, c), n in sorted(count.items(), key=lambda kv: -kv[1])]
    return out[:limit]


def _hit_rank(results: list[dict[str, Any]], expect: list[str]) -> int:
    for i, r in enumerate(results, start=1):
        for e in expect:
            if (r.get("id") and r["id"].startswith(e)) or r.get("ref") == e:
                return i
    return 0


def run(cfg: Config, modes: list[str], n: int = 5) -> dict[str, Any]:
    queries = load(cfg)
    if not queries:
        raise KBError(f"评测集是空的（{path_of(cfg)}）。用 kb eval add \"问题\" <文档ID> 加样例，"
                      "或 kb eval suggest 从查询日志里挑")
    report: dict[str, Any] = {"at": time.time(), "n": n, "count": len(queries), "modes": {}}
    for mode in modes:
        kw: dict[str, Any] = {"keyword": dict(deep=False, fallback=False), "auto": dict(deep=False),
                              "semantic": dict(deep=True, rerank=False), "rerank": dict(deep=True, rerank=True)}[mode]
        ranks, misses, errors, t0 = [], [], 0, time.time()
        for q in queries:
            try:
                res = search.find(cfg, q["query"], category=q.get("category") or None, n=n, device="eval", log=False, **kw)
                rank = _hit_rank(res["results"], q["expect"])
            except KBError as e:
                errors += 1
                rank, res = 0, {"results": [], "error": str(e)}
            ranks.append(rank)
            if rank != 1:
                misses.append({"query": q["query"], "rank": rank, "expect": q["expect"],
                               "got": [r.get("id") or r.get("ref") for r in res["results"][:3]],
                               **({"error": res["error"]} if res.get("error") else {})})
        total = len(ranks)
        report["modes"][mode] = {
            "top1": round(sum(r == 1 for r in ranks) / total, 3), "top3": round(sum(0 < r <= 3 for r in ranks) / total, 3),
            "found": round(sum(r > 0 for r in ranks) / total, 3),
            "mrr": round(sum(1 / r for r in ranks if r) / total, 3), "errors": errors,
            "seconds": round((time.time() - t0) / total, 2), "misses": misses}
    return report


def last_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "eval-last.json"


def previous(cfg: Config) -> dict[str, Any] | None:
    try:
        last = json.loads(last_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return last if isinstance(last, dict) and isinstance(last.get("modes", {}), dict) else None


def format_report(rep: dict[str, Any], prev: dict[str, Any] | None = None, verbose: bool = False) -> str:
    out = [f"评测集 {rep['count']} 个问题，每次取前 {rep['n']} 条结果。", "",
           f"{'方式':<26}{'第 1 条就对':>8}{'前 3 条有':>8}{'前 ' + str(rep['n']) + ' 条有':>8}{'MRR':>7}{'每次耗时':>9}"]
    for mode, m in rep["modes"].items():
        delta = ""
        old = (prev or {}).get("modes", {}).get(mode)
        if old and prev.get("count") == rep["count"]:
            d = m["mrr"] - old["mrr"]
            delta = "" if abs(d) < 0.0005 else f"  （MRR 比上次 {'+' if d > 0 else ''}{d:.3f}）"
        name = MODES[mode]
        out.append(f"{name}{' ' * max(1, 28 - sum(2 if ord(c) > 255 else 1 for c in name))}"
                   f"{m['top1']:>10.0%}{m['top3']:>11.0%}{m['found']:>11.0%}{m['mrr']:>8.3f}{m['seconds']:>9.2f} 秒{delta}")
        if m["errors"]:
            out.append(f"    其中 {m['errors']} 个问题查询出错（多半是 qmd 不可用或超时）")
    for mode, m in rep["modes"].items():
        rows = m["misses"] if verbose else [x for x in m["misses"] if x["rank"] == 0]
        if rows:
            out += ["", f"{MODES[mode]}：{'没排在第 1 条的' if verbose else '没搜到的'}问题"]
            for x in rows[:30]:
                where = f"排第 {x['rank']}" if x["rank"] else "没搜到"
                out.append(f"  {where}  {x['query']}  （应为 {'、'.join(x['expect'])}；实际前几条 {'、'.join(x['got']) or '无'}）")
    return "\n".join(out)
