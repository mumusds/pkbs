"""回顾：这段时间存了什么、哪些待看还没看、三篇以前存的（规格：docs/04-PIPELINE.md 10.8）。

纯统计：数字来自状态库，标签来自文档头部索引（tags.head_index）。不走 QMD、不调用模型、不写查询日志。
没有私密权限时，私密文档不进任何一个数字和列表——先过滤，再数。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import time
from pathlib import Path
from typing import Any, Iterator

from . import tags as tagmod
from .config import Config

DAY = 86400
DAYS_MIN, DAYS_MAX = 1, 90
BY_DAY_MAX = 31            # 更长的时间段不给每天的数
TOP_TAGS = 5
OLDEST = 5
RESURFACED = 3
MIN_LIBRARY = 10           # 库里已入库的不到这么多篇：不给旧收藏
OLD_DAYS = 90              # 多久以前存的才算“旧”
YOUNG_LIBRARY_DAYS = 180   # 库里最早的一篇还不到这么久：门槛降到 YOUNG_OLD_DAYS
YOUNG_OLD_DAYS = 30
SKIP_KINDS = ("memo", "link", "collection")
SKIP_TAG_CATEGORIES = ("_links", "_collections")
KIND_GROUP = {"web": "web", "html": "web", "md": "note", "txt": "note", "link": "link", "collection": "link"}
TITLE_MAX = 24
YEARS_CN = "一两三四五六七八九十"


def clamp_days(days: Any) -> int:
    return max(DAYS_MIN, min(int(days), DAYS_MAX))


def week_of(now: float) -> str:
    """ISO 周，例如 2026-W50。"""
    y, w, _ = dt.datetime.fromtimestamp(now).isocalendar()
    return f"{y}-W{w:02d}"


def order_key(doc_id: str, week: str, seed: str) -> str:
    """旧收藏的先后：同一周、同一个 seed 得到同一批。"""
    return hashlib.sha256(f"{doc_id}:{week}:{seed}".encode()).hexdigest()


def _short(title: str) -> str:
    title = " ".join(str(title or "").split())
    return title if len(title) <= TITLE_MAX else title[:TITLE_MAX] + "…"


def _source(row: Any) -> str:
    key = row["source_key"] or ""
    return Path(key[5:]).name if key.startswith("file:") else key


def _period(days: int) -> str:
    return "这周" if days == 7 else f"这 {days} 天"


def _years_ago(n: int) -> str:
    return (YEARS_CN[n - 1] if 1 <= n <= len(YEARS_CN) else str(n) + " ") + "年前"


def by_shared_tags(cands: list[dict[str, Any]], added: list[dict[str, Any]], days: int,
                   exact: frozenset[str] = tagmod.EXACT) -> Iterator[tuple[dict[str, Any], str]]:
    """① 和本期新增条目有共同标签的候选，带理由。一篇一篇地给：调用方只要前两篇，后面的不用算。
    先按标签把新增的条目归好（标签 → 哪几篇新增），每个候选只查自己那几个标签：
    逐对比较在几千篇、看一整年的时候要十几秒（T27 量出来的）。"""
    by_tag: dict[str, list[int]] = {}               # 标签的键（tags.norm_key：ReAct 和 React 分开）→ 带这个标签的新增条目的序号，从小到大
    for i, a in enumerate(added):
        for k in {tagmod.norm_key(t, exact) for t in a["tags"]}:
            by_tag.setdefault(k, []).append(i)
    if not by_tag:
        return
    for c in cands:
        shared: dict[int, list[str]] = {}           # 新增条目的序号 → 共同的标签，按这篇旧文档自己的标签顺序
        for t in dict.fromkeys(c["tags"]):
            for i in by_tag.get(tagmod.norm_key(t, exact), ()):
                shared.setdefault(i, []).append(t)
        if not shared:
            continue
        if len(shared) == 1:
            (i, both), = shared.items()
            why = f"和{_period(days)}存的《{_short(added[i]['title'])}》同标签：{'、'.join(both[:3])}"
        else:
            count: dict[str, int] = {}
            for both in shared.values():
                for t in both:
                    count[t] = count.get(t, 0) + 1
            top = max(c["tags"], key=lambda t: count.get(t, 0))     # 出现在最多篇新增里的那个；一样多按这篇自己的标签顺序
            why = f"和{_period(days)}存的 {len(shared)} 篇同标签：{top}"
        yield c, why


def by_anniversary(cands: list[dict[str, Any]], now: float) -> list[tuple[dict[str, Any], str]]:
    """② 往年的这一周（今天的前后 3 天）存的。"""
    today = dt.datetime.fromtimestamp(now).date()
    out = []
    for c in cands:
        d = dt.datetime.fromtimestamp(c["added_at"]).date()
        for n in range(1, today.year - d.year + 2):
            try:
                target = today.replace(year=today.year - n)
            except ValueError:                      # 2 月 29 日
                target = today.replace(year=today.year - n, day=28)
            if abs((d - target).days) <= 3:
                out.append((c, f"{_years_ago(n)}的这一周存的"))
                break
    return out


def by_age(cands: list[dict[str, Any]], now: float) -> list[tuple[dict[str, Any], str]]:
    """③ 补齐用：只说它放了多久。"""
    out = []
    for c in cands:
        months = max(1, int((now - c["added_at"]) / DAY / 30))
        untouched = c["updated_at"] - c["added_at"] < DAY
        out.append((c, f"{months} 个月前存的" + ("，之后没有动过" if untouched else "")))
    return out


def resurface(docs: list[dict[str, Any]], added: list[dict[str, Any]], *, days: int, seed: str, now: float,
              exact: frozenset[str] = tagmod.EXACT) -> list[dict[str, Any]]:
    """最多 3 篇旧收藏。docs 是全部看得到的已入库文档。"""
    if len(docs) < MIN_LIBRARY:
        return []
    young = now - min(d["added_at"] for d in docs) < YOUNG_LIBRARY_DAYS * DAY
    before = now - (YOUNG_OLD_DAYS if young else OLD_DAYS) * DAY
    week = week_of(now)
    before = min(before, now - days * DAY)          # 本期新增的不算“旧收藏”：新库看 31–90 天时，理由会是它自己（T95）
    cands = sorted((d for d in docs if d["added_at"] < before and d["kind"] not in SKIP_KINDS),
                   key=lambda d: order_key(d["id"], week, seed))
    picked: list[tuple[dict[str, Any], str]] = []
    for pairs, take in ((by_shared_tags(cands, added, days, exact), 2), (by_anniversary(cands, now), 1), (by_age(cands, now), RESURFACED)):
        for c, why in pairs:
            if take <= 0 or len(picked) >= RESURFACED:
                break
            if all(c is not p for p, _ in picked):
                picked.append((c, why))
                take -= 1
    return [{"id": c["id"], "title": c["title"], "kind": c["kind"], "category": c["category"], "added_at": c["added_at"], "why": why,
             **{k: c[k] for k in ("trust", "stars") if c.get(k) is not None}} for c, why in picked]       # 界面上的“自己写的”“★ 9.8k”


def review(cfg: Config, store: Any, *, days: int = 7, seed: str = "", private: bool = False, pending: bool = False,
           now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else float(now)
    days, seed = clamp_days(days), str(seed or "")[:8]
    start = now - days * DAY
    heads = tagmod.head_index(cfg, store, fresh=True)       # 一次回顾读一遍：只比对文件的修改时间，不重读内容
    hidden = set() if private else tagmod.private_ids(cfg, store)       # 头部或状态库任何一边写着私密的
    rows = [r for r in store.list() if r["status"] != "removed" and (private or (r["privacy"] != "local" and r["id"] not in hidden))]

    docs = []                                       # 看得到的已入库文档
    for r in rows:
        if r["status"] != "archived":
            continue
        h = heads.get(r["id"]) or {}
        tags = [] if r["category"] in SKIP_TAG_CATEGORIES else [str(t) for t in (h.get("tags") or [])]
        docs.append({"id": r["id"], "title": r["title"] or h.get("title") or _source(r), "kind": r["kind"], "category": r["category"],
                     "added_at": r["added_at"], "updated_at": r["updated_at"], "tags": tags, "trust": h.get("trust"), "stars": h.get("stars")})
    added = [d for d in docs if start <= d["added_at"] <= now]

    kinds: dict[str, int] = {}
    tag_n: dict[str, int] = {}
    for d in added:
        k = KIND_GROUP.get(d["kind"], d["kind"])
        kinds[k] = kinds.get(k, 0) + 1
        for t in dict.fromkeys(d["tags"]):
            tag_n[t] = tag_n.get(t, 0) + 1
    out_added: dict[str, Any] = {
        "total": len(added),
        "by_kind": [{"kind": k, "count": n} for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))],
        "tags": [{"name": t, "count": n} for t, n in sorted(tag_n.items(), key=lambda kv: (-kv[1], kv[0].casefold()))[:TOP_TAGS]]}
    if days <= BY_DAY_MAX:
        today = dt.datetime.fromtimestamp(now).date()
        by_day = [0] * days
        for d in added:
            back = (today - dt.datetime.fromtimestamp(d["added_at"]).date()).days
            by_day[max(0, days - 1 - back)] += 1    # 时间段的开头落在更早一天的后半天：并进第一根
        out_added["by_day"] = by_day

    unread = sorted((r for r in rows if r["later"] == 1 and (pending or r["status"] == "archived")), key=lambda r: r["added_at"])
    done_at = store.later_done()                    # 标成已读的时间（T95）；更早标的没有记录，只好看更新时间
    later = {"unread": len(unread),
             "done": sum(1 for r in rows if r["later"] == 2 and start <= done_at.get(r["id"], r["updated_at"]) <= now and (pending or r["status"] == "archived")),
             "oldest": [{"id": r["id"], "title": r["title"] or _source(r), "kind": r["kind"], "category": r["category"], "source": _source(r),
                         "status": r["status"], "added_at": r["added_at"], "days": int((now - r["added_at"]) // DAY)} for r in unread[:OLDEST]]}

    out: dict[str, Any] = {"days": days, "from": start, "to": now, "empty": not added, "added": out_added, "later": later}
    if pending:
        count = lambda *st: sum(1 for r in rows if r["status"] in st)       # noqa: E731
        out["pending"] = {"review": count("review"), "failed": count("failed"), "held": count("blocked_sensitive", "blocked_private")}
    out["resurfaced"] = resurface(docs, added, days=days, seed=seed, now=now, exact=tagmod.case_sensitive(cfg))
    return out


KIND_NAMES = {"web": "网页", "repo": "开源", "note": "笔记", "memo": "备忘", "link": "网址", "pdf": "PDF", "image": "图片", "docx": "Word"}


def format_text(res: dict[str, Any]) -> str:
    """kb review 的文字输出：三行数字、待看、三篇旧的和理由。"""
    day = lambda ts: dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")     # noqa: E731
    a, l = res["added"], res["later"]
    kinds = "、".join(f"{KIND_NAMES.get(k['kind'], k['kind'])} {k['count']}" for k in a["by_kind"])
    lines = [f"最近 {res['days']} 天（{day(res['from'])} 到 {day(res['to'])}）",
             f"存入 {a['total']} 篇" + (f"：{kinds}" if kinds else ""),
             f"待看还没看 {l['unread']} 条，这段时间看完 {l['done']} 条"]
    p = res.get("pending")
    if p is not None:
        n = p["review"] + p["failed"] + p["held"]
        lines.append(f"待处理 {n} 条" + (f"：{p['review']} 待确认、{p['failed']} 失败、{p['held']} 已拦下" if n else ""))
    if a["tags"]:
        lines.append("常用标签：" + "、".join(f"{t['name']} {t['count']}" for t in a["tags"]))
    if l["oldest"]:
        lines += ["", "放得最久的待看："] + [f"  {r['id']}  放了 {r['days']} 天  {r['title']}" for r in l["oldest"]]
    if res["resurfaced"]:
        lines += ["", "以前存的，也许现在用得上："]
        for r in res["resurfaced"]:
            lines += [f"  {r['id']}  {r['title']}", f"              为什么是它：{r['why']}"]
    return "\n".join(lines)
