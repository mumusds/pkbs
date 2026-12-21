"""库里相关的：给一篇文档，找出库里和它有关系的几篇，每篇带理由（规格：docs/04-PIPELINE.md 10.6）。

不走 QMD、不调用模型：只用状态库里的 source_key 和 simhash、文档头部索引（tags.head_index），外加读目标文档一个文件。
五种信号各是一个小函数，返回 (得分, 理由) 或 None；related() 只做合并、门槛、排序。要调分数只改下面的常量。
私密文档在算分之前就去掉：没有私密权限时，“这个标签有几篇”也不数私密的。
"""
from __future__ import annotations

import functools
import math
import re
import urllib.parse
from typing import Any

from . import linklist, similar
from . import tags as tagmod
from .config import Config
from .pipeline import EXCERPT_MARK, read_frontmatter
from .store import SEARCHABLE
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


@functools.lru_cache(maxsize=65536)                      # 同一个网址每次“相关”都要拆一遍（T68）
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
    mine = cand.get("tag_map")                               # related() 给的候选带着算好的；单独调用时现算
    if mine is None:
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


def _prep(index: Any, private: bool) -> dict[str, Any]:
    """从头部索引算出来、和“看哪一篇”无关的东西（T68）。记在这一份索引上（index.memo），索引没换就不重算：
      heads   文档 ID → 头部字段（调用方看得到的；多一项 tag_map：标签的键 → 写法）
      pos     文档 ID → 在头部索引里排第几（结果里分数、日期都一样时按这个顺序）
      by_tag  标签的键 → 带它的文档；by_host  来源网址的主机名 → 文档；repos  头部里有仓库名的文档
      counts  每个标签在看得到的、算标签的文档里有几篇
      keys    镜像客户端没有状态库时用：文档 ID → 从来源网址推出来的 key
    后三张表里只有可能当候选的文档（不是备忘、网址、清单）。"""
    memo = index.memo.get(("related", private))
    if memo is not None:
        return memo
    exact = index.exact
    heads: dict[str, dict[str, Any]] = {}
    by_tag: dict[str, list[str]] = {}
    by_host: dict[str, list[str]] = {}
    repos: list[str] = []
    counts: dict[str, int] = {}
    for doc_id, h in tagmod.by_id(index).items():
        if h.get("privacy") == "local" and not private:      # 这张表只凭头部；状态库那一边在 related() 出结果时再看
            continue
        tag_map = {tagmod.norm_key(t, exact): t for t in h.get("tags") or []}
        heads[doc_id] = {**h, "tag_map": tag_map}
        if not h.get("tagged"):
            continue
        for k in tag_map:
            counts[k] = counts.get(k, 0) + 1
        if h.get("source_type") in SKIP_TYPES:
            continue
        for k in tag_map:
            by_tag.setdefault(k, []).append(doc_id)
        host = _host_owner(h.get("source_url"))[0]
        if host:
            by_host.setdefault(host, []).append(doc_id)
        if "/" in str(h.get("repo") or ""):
            repos.append(doc_id)
    memo = {"heads": heads, "pos": {d: i for i, d in enumerate(heads)}, "by_tag": by_tag, "by_host": by_host, "repos": repos,
            "counts": counts, "keys": None}
    index.memo[("related", private)] = memo
    return memo


def _url_keys(prep: dict[str, Any]) -> dict[str, str]:
    if prep["keys"] is None:
        prep["keys"] = {d: (linklist.source_key(u) if (u := str(h.get("source_url") or "")).startswith("http") else "")
                        for d, h in prep["heads"].items()}
    return prep["keys"]


def resolve(cfg: Config, store: Any, ref: str, private: bool = False) -> str:
    """把 ID 或它的前几位变成完整的 ID。不存在、还没入库 → 404；私密而没有权限 → 403。"""
    ref = str(ref or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{4,10}", ref):
        raise KBError("没有这篇文档", 404)
    if store is None:
        hits = [h for i, h in tagmod.head_index(cfg, None, fresh=True).items() if i.startswith(ref)]
        hits = [{"id": h["id"], "privacy": h.get("privacy")} for h in hits]
    else:
        hits = [{"id": r["id"], "privacy": "local" if tagmod.private_doc(cfg, store, row=r) else r["privacy"]}
                for r in store.find_prefix(ref) if r["status"] in SEARCHABLE]       # 已失效但文档还在的也找得到相关（T101）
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
    index = tagmod.load_index(cfg, store, fresh=True)
    prep = _prep(index, private)
    heads, pos = prep["heads"], prep["pos"]
    # 调用方看得到的、已入库的文档：头部索引里有、状态库里也是已入库。key 和 simhash 在状态库里；
    # 镜像客户端没有状态库（store 为 None）：头部索引里有的都算，key 从来源网址推，没有 simhash
    if store is None:
        keys, sims, counts = _url_keys(prep), {}, prep["counts"]
    else:
        keys, sims = {}, {}
        for doc_id, key, sim in store.archived_keys():
            if doc_id in pos:
                keys[doc_id] = key
                sims[doc_id] = sim
        counts = prep["counts"]
        if len(keys) != len(heads):                           # 头部索引里有、状态库里不是已入库的（少见）：这几篇不算数
            counts = dict(counts)
            for doc_id, h in heads.items():
                if doc_id not in keys and h.get("tagged"):
                    for k in h["tag_map"]:
                        counts[k] -= 1
    if item_id not in keys:
        raise KBError("没有这篇文档", 404)
    target = {**heads[item_id], "key": keys[item_id], "simhash": sims.get(item_id)}
    try:
        _, body = read_frontmatter(cfg.path("library") / target["path"])
    except OSError:
        body = ""
    exact = index.exact
    target = {**target, "body": body.lower(), "tag_keys": [tagmod.norm_key(t, exact) for t in target.get("tags") or []],
              "urls": {_page(linklist.source_key(u.rstrip(".,;:!?"))) for u in linklist.URL_RE.findall(body)}}
    # 先圈出可能有关系的：五种信号里至少可能中一种的。别的文档五种都不会中，不用一篇篇算（T68）
    maybe: set[str] = set(prep["repos"])                      # 正文里有没有 github.com/<仓库名>，留给 mentions 去看
    for k in target["tag_keys"]:
        maybe.update(prep["by_tag"].get(k, ()))
    host = _host_owner(target.get("source_url"))[0]
    if host:
        maybe.update(prep["by_host"].get(host, ()))
    page, urls = _page(target["key"]), target["urls"]
    mine = int(target["simhash"], 16) if target.get("simhash") else None
    for doc_id, key in keys.items():                          # 同一页、正文里提到、内容相近：要看状态库里的 key 和 simhash，过一遍（只是比较，不建对象）
        key = key or ""
        if (key.split(EXCERPT_MARK)[0] if EXCERPT_MARK in key else key) in urls or (page and key.startswith(page)):
            maybe.add(doc_id)
        elif mine is not None and (sim := sims.get(doc_id)) and (mine ^ int(sim, 16)).bit_count() <= SIM_MAX_DISTANCE:
            maybe.add(doc_id)
    maybe.discard(item_id)
    out = []
    for doc_id in sorted((d for d in maybe if d in keys), key=pos.__getitem__):      # 和一篇篇过全库时同一个先后
        cand = heads[doc_id]
        if cand.get("source_type") in SKIP_TYPES or not cand.get("tagged"):
            continue
        cand = {**cand, "key": keys[doc_id], "simhash": sims.get(doc_id)}
        found = [s for s in (same_page(target, cand), mentions(target, cand), similar_text(target, cand),
                             same_tags(target, cand, counts, exact), same_site(target, cand)) if s]
        score = min(MAX_SCORE, sum(s for s, _ in found))
        if score < MIN_SCORE - 1e-9:
            continue
        if not private and store is not None and tagmod.private_doc(cfg, store, head=cand):     # 头部没写、状态库写着私密的
            continue
        found.sort(key=lambda s: -s[0])
        out.append({"id": doc_id, "title": cand.get("title") or "", "kind": cand.get("source_type") or "",
                    "category": cand.get("category") or "", "score": round(score, 2),
                    "reasons": [why for _, why in found[:MAX_REASONS]], "captured_at": cand.get("captured_at") or "",
                    "private": cand.get("privacy") == "local" or (store is not None and tagmod.private_doc(cfg, store, head=cand))})
    out.sort(key=lambda r: str(r["captured_at"]), reverse=True)
    out.sort(key=lambda r: -r["score"])
    return out[:max(1, min(int(n), N_MAX))]


def format_text(items: list[dict[str, Any]]) -> str:
    """给命令行和 MCP 的文本：每篇两行。"""
    if not items:
        return "库里没有和这篇相关的文档"
    return "\n".join(f"{r['title']}（{r['category']} · {r['kind']}）\n  引用 {r['id']} · 原因：{'；'.join(r['reasons'])}" for r in items)
