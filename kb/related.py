"""库里相关的：给一篇文档，找出库里和它有关系的几篇，每篇带理由（规格：docs/04-PIPELINE.md 10.6）。

不走 QMD、不调用模型：只用状态库里的 source_key 和 simhash、文档头部索引（tags.head_index），外加读目标文档一个文件。
五种信号各是一个小函数，返回 (得分, 理由) 或 None；related() 只做合并、门槛、排序。要调分数只改下面的常量。
私密文档在算分之前就去掉：没有私密权限时，“这个标签有几篇”也不数私密的。
"""
from __future__ import annotations

import math
import re
import urllib.parse
from typing import Any

from . import linklist, similar
from . import tags as tagmod
from .config import Config
from .pipeline import EXCERPT_MARK, read_frontmatter
from .search import KBError

N_DEFAULT, N_MAX = 5, 10
MIN_SCORE = 0.3                     # 总分低于这个的不要
MAX_SCORE = 2.0
MAX_REASONS = 3
SKIP_TYPES = ("memo", "link", "collection")
W_SAME_PAGE = 1.0
W_MENTION = 0.7
SIM_MAX_DISTANCE, SIM_BASE, SIM_STEP = 16, 0.9, 0.03
TAG_FACTOR, TAG_CAP, TAG_SHOW = 0.6, 0.8, 2
W_SITE = 0.25
FORGES = ("github.com", "gitee.com", "gitlab.com")          # 这些站上比较路径第一段（所有者），算“同一作者”
BIG_SITES = frozenset("""mp.weixin.qq.com zhuanlan.zhihu.com www.zhihu.com juejin.cn blog.csdn.net medium.com dev.to
x.com twitter.com youtube.com www.bilibili.com news.ycombinator.com reddit.com stackoverflow.com""".split())

Signal = tuple[float, str]


def _page(key: str) -> str:
    return str(key or "").split(EXCERPT_MARK)[0]


def _host_owner(url: str) -> tuple[str, str]:
    try:
        u = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return "", ""
    if u.scheme not in ("http", "https"):
        return "", ""
    host = (u.hostname or "").lower()
    return host, (u.path.strip("/").split("/")[0].lower() if host in FORGES else "")


def same_page(target: dict[str, Any], cand: dict[str, Any]) -> Signal | None:
    """整页和它的节选、同一页的几段节选。"""
    page = _page(target["key"])
    return (W_SAME_PAGE, "同一页的另一段") if page.startswith("http") and page == _page(cand["key"]) else None


def mentions(target: dict[str, Any], cand: dict[str, Any]) -> Signal | None:
    """目标文档的正文里有候选的网址，或者有 github.com/<候选的仓库名>。"""
    key, repo = _page(cand["key"]), str(cand.get("repo") or "").lower()
    if key and key in target["urls"]:
        return W_MENTION, "这篇里提到了它"
    if repo and "/" in repo:
        # 先用普通的子串查找筛掉绝大多数（几百个仓库各编一条正则很慢），找到了再看后面是不是刚好断开
        body, needle = target["body"], "github.com/" + repo
        at = body.find(needle)
        while at >= 0:
            if not re.match(r"[\w.-]", body[at + len(needle):at + len(needle) + 1]):
                return W_MENTION, "这篇里提到了它"
            at = body.find(needle, at + 1)
    return None


def similar_text(target: dict[str, Any], cand: dict[str, Any]) -> Signal | None:
    if not target.get("simhash") or not cand.get("simhash"):
        return None
    d = similar.distance(target["simhash"], cand["simhash"])
    return (SIM_BASE - SIM_STEP * d, "内容相近") if d <= SIM_MAX_DISTANCE else None


def same_tags(target: dict[str, Any], cand: dict[str, Any], counts: dict[str, int],
              exact: frozenset[str] = tagmod.EXACT) -> Signal | None:
    """共同标签。越少见的标签越值钱：每个的分是 1 / log2(2 + 这个标签的篇数)。"""
    mine = {tagmod.norm_key(t, exact): t for t in cand.get("tags") or []}
    shared = sorted(((counts.get(k, 1), str(mine[k])) for k in target["tag_keys"] if k in mine))
    if not shared:
        return None
    score = min(TAG_CAP, TAG_FACTOR * sum(1 / math.log2(2 + c) for c, _ in shared))
    return score, "同标签：" + "、".join(t for _, t in shared[:TAG_SHOW])


def same_site(target: dict[str, Any], cand: dict[str, Any]) -> Signal | None:
    host, owner = _host_owner(target.get("source_url"))
    chost, cowner = _host_owner(cand.get("source_url"))
    if not host or host != chost:
        return None
    if host in FORGES:
        return (W_SITE, f"同一作者：{owner}") if owner and owner == cowner else None
    if host in BIG_SITES:
        return None
    return W_SITE, "同站：" + (host[4:] if host.startswith("www.") else host)


def _docs(cfg: Config, store: Any, private: bool) -> dict[str, dict[str, Any]]:
    """调用方看得到的、已入库的文档：头部字段加上状态库里的 key 和 simhash。
    镜像客户端没有状态库（store 为 None）：头部索引里有的都算，key 从来源网址推，没有 simhash。"""
    heads = tagmod.head_index(cfg, store, fresh=True)
    rows = None if store is None else {r["id"]: r for r in store.list("archived")}
    out: dict[str, dict[str, Any]] = {}
    for doc_id, h in heads.items():
        if h.get("privacy") == "local" and not private:
            continue
        if rows is None:
            url = str(h.get("source_url") or "")
            key, sim = (linklist.source_key(url) if url.startswith("http") else ""), None
        elif doc_id in rows:
            key, sim = rows[doc_id]["source_key"], rows[doc_id]["simhash"]
        else:
            continue
        out[doc_id] = {**h, "key": key, "simhash": sim}
    return out


def resolve(cfg: Config, store: Any, ref: str, private: bool = False) -> str:
    """把 ID 或它的前几位变成完整的 ID。不存在、还没入库 → 404；私密而没有权限 → 403。"""
    ref = str(ref or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{4,10}", ref):
        raise KBError("没有这篇文档", 404)
    if store is None:
        hits = [h for i, h in tagmod.head_index(cfg, None, fresh=True).items() if i.startswith(ref)]
        hits = [{"id": h["id"], "privacy": h.get("privacy")} for h in hits]
    else:
        hits = [{"id": r["id"], "privacy": r["privacy"]} for r in store.find_prefix(ref) if r["status"] == "archived"]
    if len(hits) > 1:
        raise KBError(f"{ref} 对应不止一篇文档，多写几位", 400)
    if not hits:
        raise KBError("没有这篇文档", 404)
    if hits[0]["privacy"] == "local" and not private:
        raise KBError("这是私密文档，当前令牌没有私密权限", 403)
    return str(hits[0]["id"])


def related(cfg: Config, store: Any, item_id: str, *, n: int = N_DEFAULT, private: bool = False) -> list[dict[str, Any]]:
    """库里和这篇相关的文档，最多 n 篇（1–10）。每篇 {id, title, kind, category, score, reasons, captured_at, private}。"""
    item_id = resolve(cfg, store, item_id, private)
    docs = _docs(cfg, store, private)
    target = docs.get(item_id)
    if target is None:
        raise KBError("没有这篇文档", 404)
    try:
        _, body = read_frontmatter(cfg.path("library") / target["path"])
    except OSError:
        body = ""
    exact = tagmod.case_sensitive(cfg)
    target = {**target, "body": body.lower(), "tag_keys": [tagmod.norm_key(t, exact) for t in target.get("tags") or []],
              "urls": {_page(linklist.source_key(u.rstrip(".,;:!?"))) for u in linklist.URL_RE.findall(body)}}
    counts: dict[str, int] = {}
    for d in docs.values():                                   # 每个标签在看得到的文档里有几篇
        if d.get("tagged"):
            for k in {tagmod.norm_key(t, exact) for t in d.get("tags") or []}:
                counts[k] = counts.get(k, 0) + 1
    out = []
    for doc_id, cand in docs.items():
        if doc_id == item_id or cand.get("source_type") in SKIP_TYPES or not cand.get("tagged"):
            continue
        found = [s for s in (same_page(target, cand), mentions(target, cand), similar_text(target, cand),
                             same_tags(target, cand, counts, exact), same_site(target, cand)) if s]
        score = min(MAX_SCORE, sum(s for s, _ in found))
        if score < MIN_SCORE - 1e-9:
            continue
        found.sort(key=lambda s: -s[0])
        out.append({"id": doc_id, "title": cand.get("title") or "", "kind": cand.get("source_type") or "",
                    "category": cand.get("category") or "", "score": round(score, 2),
                    "reasons": [why for _, why in found[:MAX_REASONS]], "captured_at": cand.get("captured_at") or "",
                    "private": cand.get("privacy") == "local"})
    out.sort(key=lambda r: str(r["captured_at"]), reverse=True)
    out.sort(key=lambda r: -r["score"])
    return out[:max(1, min(int(n), N_MAX))]


def format_text(items: list[dict[str, Any]]) -> str:
    """给命令行和 MCP 的文本：每篇两行。"""
    if not items:
        return "库里没有和这篇相关的文档"
    return "\n".join(f"{r['title']}（{r['category']} · {r['kind']}）\n  引用 {r['id']} · 原因：{'；'.join(r['reasons'])}" for r in items)
