"""查询：kb find 和 kb read 的本机实现。kb serve 也调用这里，所以单机和多机的结果格式一致。

find 调用 qmd 搜索并把结果整理成固定的字段；read 直接读索引目录里的文件，按行取片段。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .config import Config
from .store import Store, status_label


class KBError(Exception):
    """可以直接展示给使用者的错误。"""

    def __init__(self, message: str, code: int = 400, name: str = "") -> None:
        super().__init__(message)
        self.code = code          # HTTP 状态码
        self.name = name          # 给程序读的短名；没给就按状态码取（error_name）


class LockLost(KBError):
    """抓网页、调模型时把写入锁让了出去，回来拿不回来（另一个进程一直占着）。
    碰到它整批停下：接着做的话，剩下的每一条都在别人拿着锁的时候写库，还各等上十几分钟（T88）。"""


# 接口的错误除了给人看的 error，还带一个给程序读的 code（T82）。没有专门起名的按状态码取这张表里的。
ERROR_NAMES = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed",
               408: "request_timeout", 409: "conflict", 411: "length_required", 413: "too_large", 415: "unsupported_type", 422: "unprocessable", 423: "locked",
               429: "rate_limited", 500: "internal", 502: "upstream_failed", 503: "unavailable", 504: "timeout", 507: "no_space"}


def error_name(e: "KBError | int") -> str:
    code = e if isinstance(e, int) else e.code
    return (not isinstance(e, int) and e.name) or ERROR_NAMES.get(code) or ("internal" if code >= 500 else "bad_request")


def log_query(cfg: Config, record: dict[str, Any]) -> None:
    """每次查询记一行，供以后评估检索质量（哪些词搜不到、哪些文档常被命中）。"""
    try:
        path = cfg.path("state").parent / "queries.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **record}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def qmd_env(root: Path) -> dict[str, str]:
    """qmd 用环境变量 PWD 判断当前目录，从而找到知识库目录里的 .qmd 索引；只改子进程的工作目录不够。"""
    return {**os.environ, "PWD": str(root)}


# 常变的头部字段（T37）：检索文件里没有它们（改了不用整篇重算向量），查找、阅读时从库里文档的头部现取，
# 镜像客户端从 mirror.json 的 heads 取。流程卡工具里的 VOLATILE_KEYS 包含这些
FRESH_KEYS = ("tags", "note", "stars", "pushed_at", "archived", "stale", "refreshed_at", "link_dead", "updated_at")


def fresh_head(cfg: Config, rel: str) -> dict[str, Any] | None:
    """库里这篇（相对路径和检索文件相同）头部的常变字段，只含有值的。不知道时（读不到文件、
    镜像的中心机还没升级）返回 None：调用方用检索文件里的旧值。"""
    if not rel:
        return None
    if cfg.mirror:
        heads = cfg.mirror_heads
        if heads is None:
            return None
        h = heads.get(rel)
        return {k: h[k] for k in FRESH_KEYS if k in h} if isinstance(h, dict) else {}
    from .pipeline import read_frontmatter
    lib = cfg.path("library")
    p = (lib / rel).resolve()
    if lib not in p.parents or not p.is_file():
        return None
    try:
        meta = read_frontmatter(p)[0]
    except (OSError, UnicodeDecodeError):
        return None
    return {k: meta[k] for k in FRESH_KEYS if meta.get(k) not in (None, "", [], False)}


def _with_fresh(cfg: Config, rows: list[dict]) -> None:
    """QMD 结果的 metadata 换上头部里现在的常变字段（检索文件里旧版本留下的不算）。"""
    for r in rows:
        h = fresh_head(cfg, re.sub(r"^qmd://[^/]+/", "", r.get("file") or ""))
        if h is not None:
            r["metadata"] = {**{k: v for k, v in (r.get("metadata") or {}).items() if k not in FRESH_KEYS}, **h}


def _still_there(cfg: Config, store: Any, rows: list[dict]) -> list[dict]:
    """去掉已经删除、或改了分类之后留在旧位置的那一份：索引要等下一次同步才更新，这期间不该再搜到它（T90）。
    按状态库判断；库里没有记录的（手放进去的文件）不动。镜像客户端没有状态库，不查。"""
    if cfg.mirror or store is None:
        return rows
    lib = Path(cfg["paths"]["library"])
    keep = []
    for r in rows:
        mid = str((r.get("metadata") or {}).get("id") or "")
        row = store.get(mid) if re.fullmatch(r"[0-9a-f]{10}", mid) else None
        if row is not None:
            if row["status"] not in ("archived", "gone"):
                continue
            rel = re.sub(r"^qmd://[^/]+/", "", r.get("file") or "")
            try:
                now = Path(row["doc_path"]).relative_to(lib).as_posix() if row["doc_path"] else ""
            except ValueError:
                now = ""
            if now and rel and now != rel:
                continue
        keep.append(r)
    return keep


def _filter(category: str | None, source_type: str | None, trust: str | None) -> dict | None:
    conds = [{"field": k, "operator": "eq", "value": v}
             for k, v in (("category", category), ("source_type", source_type), ("trust", trust)) if v]
    if not conds:
        return None
    return conds[0] if len(conds) == 1 else {"operator": "and", "operands": conds}


N_MAX, TAG_N_MAX = 20, 50   # 查找最多 20 条；只按标签列出时最多 50 篇（网页一次列出来）
TAG_REFETCH_MAX, TAG_REFETCH_DEEP = 400, 100   # 按标签筛完不够数时最多向 QMD 要多少条：关键词检索、语义检索（T76）
TAGS_MAX = 5                  # 一次最多几个标签（T46：要同时带）
IN_MAX, OR_MAX = 64, 32       # QMD 过滤条件的上限：in 的列表最多 64 个值，and/or 最多 32 项


def tag_list(tag: Any) -> list[str]:
    """查找给的标签（T46）：一个字符串就是一个标签，列表里每项一个；去掉空的。"""
    if tag is None:
        return []
    return [x.strip() for x in ([tag] if isinstance(tag, str) else tag) if isinstance(x, str) and x.strip()]


def split_tag_arg(values: Any) -> list[str]:
    """命令行的 --tag（可以写几次）、MCP 的 tag：一个里面还可以用逗号隔开（全角也行）。"""
    out: list[str] = []
    for v in tag_list(values):
        out += [x.strip() for x in re.split(r"[,，]", v) if x.strip()]
    return out


def tagged(cfg: Config, tag: str, store: Any = None, private: bool = False) -> tuple[str, dict[str, dict[str, Any]]]:
    """带这个标签的文档（T39）：(展示用的写法, {相对路径: 头部})。几个标签一起的见 tagged_all。"""
    names, docs, _ = tagged_all(cfg, [tag], store, private)
    return (names[0] if names else ""), docs


def tagged_all(cfg: Config, tags: list[str], store: Any = None,
               private: bool = False) -> tuple[list[str], dict[str, dict[str, Any]], list[str]]:
    """同时带这些标签的文档（T39；几个标签是 T46）：(展示用的写法, {相对路径: 头部}, 一篇都没有的那几个)。
    标签按 kb tags 的规则认（不分大小写，区分大小写的那几个词除外；别名认成它指向的标签），认出来是同一个的只算一次。
    范围是库里全部文档，含网址和清单。private 为假时只要不是私密的，为真时只要私密的：和查找的两个集合一样。
    别名是后来才记的、文档上还是原来的写法（还没有合并）时，原来那个写法的也算（T40：网页的标签菜单里列的是文档上的写法）。"""
    sc = tag_scope(cfg, tags, store=store, private=private)
    return sc["names"], sc["docs"], sc["missing"]


def tag_scope(cfg: Config, tags: list[str], any_: list[str] | None = None, not_: list[str] | None = None,
              store: Any = None, private: bool = False) -> dict[str, Any]:
    """按标签圈出范围（T64）：带全部 tags、并且带 any_ 里至少一个、并且 not_ 里的一个都不带。
    返回 names、any_names、not_names（认出来的写法）、missing（tags 里一篇都没有的）、any_missing（any_ 里一篇都没有的）、
    docs（{相对路径: 头部}）。认标签的规则和 tagged_all 一样。any_ 认出来只剩一个时和 tags 里多一个是一回事，并进 names；
    not_ 里库里没有的标签不算错，直接不要。每一种最多 TAGS_MAX 个。"""
    from . import tags as T
    index = T.load_index(cfg, store)

    rev = index.memo.get("alias_keys")                    # 规范写法的键 → 指向它的别名的键（T95）
    if rev is None:
        rev = index.memo["alias_keys"] = {}
        for a, t in index.aliases.items():
            rev.setdefault(index.key(t), set()).add(index.key(a))

    def resolve(given: list[str], skip: list[set[str]] = ()) -> tuple[list[str], list[set[str]]]:
        names, want = [], []
        for tag in given:
            name = T.clean(tag)
            # 区分大小写的写法（ReAct）不查别名表：不然内置的 react → React 会把另一个标签的文档带出来（T95）
            target = None if name in index.exact else index.aliases.get(T.alias_key(name))
            key = index.key(target or name)
            keys = {k for k in (key, index.key(name)) if k}
            if keys and name not in index.exact:          # 文档上还留着别名写法的也算：给规范写法和给别名圈出同一批（T95）
                keys |= rev.get(key, set())
            if not keys or any(keys & w for w in (*want, *skip)):
                continue
            names.append(index.tags[key].name if key in index.tags
                         else (index.tags[index.key(name)].name if index.key(name) in index.tags else (target or name)))
            want.append(keys)
        if len(want) > TAGS_MAX:
            raise KBError(f"一次最多 {TAGS_MAX} 个标签")
        return names, want

    names, want = resolve(tags)
    any_names, any_want = resolve(any_ or [], want)        # 已经在“都要带”里的，再写进“带任何一个”没有意义
    if len(any_want) == 1:
        names, want, any_names, any_want = names + any_names, want + any_want, [], []
        if len(want) > TAGS_MAX:
            raise KBError(f"一次最多 {TAGS_MAX} 个标签")
    not_names, not_want = resolve(not_ or [])
    mine = index.memo.get(("tag_keys", private))           # 每篇文档的标签键：同一份索引只算一次（T81）
    if mine is None:
        mine = index.memo[("tag_keys", private)] = {
            rel: {index.key(t) for t in h.get("tags") or []} for rel, h in index.heads.items()
            if (h.get("privacy") == "local") == private}
    used = lambda ks: any(ks & got for got in mine.values())
    missing = [n for n, ks in zip(names, want) if not used(ks)]
    any_missing = [n for n, ks in zip(any_names, any_want) if not used(ks)]
    kept = [(n, ks) for n, ks in zip(not_names, not_want) if used(ks)]
    not_names, not_want = [n for n, _ in kept], [ks for _, ks in kept]
    docs = {rel: index.heads[rel] for rel, got in mine.items()
            if (want or any_want or not_want or tag_list(not_)) and all(ks & got for ks in want)
            and (not any_want or any(ks & got for ks in any_want)) and not any(ks & got for ks in not_want)}
    if not private and store is not None:       # 头部没写私密、状态库写了的（T84）：不进没有私密权限的范围
        sp = store.private_ids()
        if sp:
            docs = {rel: h for rel, h in docs.items() if str(h.get("id") or "") not in sp}
    return {"names": names, "any_names": any_names, "not_names": not_names, "missing": missing,
            "any_missing": any_missing, "docs": docs}


def scope_text(names: list[str], any_names: list[str] | None = None, not_names: list[str] | None = None) -> str:
    """这个范围用一句话怎么说：“带标签 A”“同时带标签 A、B”“带标签 A、并且带 B 或 C、不带 D”。"""
    parts = []
    if names:
        parts.append(("同时带标签 " if len(names) > 1 else "带标签 ") + "、".join(names))
    if any_names:
        parts.append(("并且带 " if parts else "带标签 ") + " 或 ".join(any_names))
    if not_names:
        parts.append(("不带 " if parts else "不带标签 ") + "、".join(not_names))
    return "、".join(parts)


def _tag_filter(docs: dict[str, dict[str, Any]]) -> dict | None:
    """把这些文档的 ID 写成 QMD 的过滤条件。放不下、或者有文档没有 ID 时返回 None（调用方自己筛）。"""
    ids = sorted({str(h.get("id") or "") for h in docs.values()})
    if not ids or "" in ids or len(ids) > IN_MAX * OR_MAX:
        return None
    groups = [{"field": "id", "operator": "in", "value": ids[i:i + IN_MAX]} for i in range(0, len(ids), IN_MAX)]
    return groups[0] if len(groups) == 1 else {"operator": "or", "operands": groups}


LIST_MARGIN = 10              # 只按标签列出时多读几篇：头部里的日期和检索文件里的偶尔差一点（还没同步）


def _head_when(h: dict[str, Any]) -> str:
    return str(h.get("updated_at") or h.get("captured_at") or "")[:10]


def _listing(cfg: Config, coll: str, docs: dict[str, dict[str, Any]], private: bool, want: int = 0,
             ok: Any = None, keep: Any = None) -> list[dict]:
    """不带查询词、只带标签时：这些文档里已经同步进索引的，做成和 QMD 结果一样的行（没有分数）。
    metadata 取检索文件头部里 QMD 也会读到的那些字段。
    want 给了（T81）：先用内存里的头部筛（ok）、按日期从新到旧排好，只读排在前面的 want + LIST_MARGIN 篇；
    一个标签下有几千篇时，以前是每篇的检索文件都读一遍再排。镜像客户端的头部不全，仍然全读。
    keep(行)：读出来之后按检索文件里的值再筛一遍（头部里没写、检索文件里才有的字段），不合的不占名额。"""
    from .pipeline import read_frontmatter
    base = cfg.path("ready_private" if private else "ready")
    order = list(docs.items())
    lazy = bool(want) and not cfg.mirror
    if lazy:
        order = sorted((x for x in order if ok is None or ok(x[1])), key=lambda x: _head_when(x[1]), reverse=True)
    rows = []
    for rel, h in order:
        if lazy and len(rows) >= want + LIST_MARGIN:
            break
        p = (base / rel).resolve()
        if base not in p.parents or not p.is_file():
            continue
        try:
            meta, body = read_frontmatter(p)
        except (OSError, UnicodeDecodeError):
            continue
        h1 = re.search(r"(?m)^# +(.+?)\s*$", body)                   # 和 QMD 一样取第一个一级标题；镜像的头部里没有 title
        row = {"file": f"qmd://{coll}/{rel}", "title": (h1.group(1) if h1 else "") or h.get("title") or rel, "score": None,
               "metadata": {k: v for k, v in meta.items() if k not in ("source_file", "source_sha256", "body_sha256",
                                                                    "enrich_version", "keywords", "topic")}}
        if lazy and keep is not None:
            _with_fresh(cfg, [row])
            if not keep(row):
                continue
        rows.append(row)
    return rows


def _qmd(cfg: Config, mode: str, query: str, coll: str, n: int, flt: dict | None, timeout: int,
         rerank: bool = False) -> list[dict]:
    cmd = ["qmd", mode, query, "-c", coll, "--format", "json", "-n", str(n)]
    if flt:
        cmd += ["--filter", json.dumps(flt, ensure_ascii=False)]
    if mode == "query" and not rerank:
        cmd.append("--no-rerank")
    try:
        p = subprocess.run(cmd, cwd=cfg.root, env=qmd_env(cfg.root), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise KBError(f"qmd {mode} 超过 {timeout} 秒没有返回（语义检索在没有显卡的机器上较慢）", 504) from None
    out = p.stdout.strip()
    start = out.find("[")
    if p.returncode != 0 or start < 0:
        if "No results" in out or not out:
            if p.returncode == 0:
                return []
        raise KBError(f"qmd {mode} 失败：{(p.stderr or out).strip()[:300]}", 502)
    try:
        return json.loads(out[start:])
    except ValueError:
        return []


def _keyword(cfg: Config, q: str, coll: str, n: int, flt: dict | None) -> list[dict]:
    """关键词检索。[qmd] lex_daemon 开着、后台又有常驻的 QMD 时先问它（T81），不在、出错、5 秒不回应就照旧起一个 qmd 进程。
    默认关：常驻进程只用关键词时给的分数和排序，没有拿真的 QMD 和命令行对过。"""
    if cfg["qmd"].get("lex_daemon"):
        from . import qmdd
        rows = qmdd.lex(cfg, q, coll, n, flt)
        if rows is not None:
            return rows
    return _qmd(cfg, "search", q, coll, n, flt, 30)


def _deep(cfg: Config, q: str, coll: str, n: int, flt: dict | None, rerank: bool | None = None) -> list[dict]:
    """语义检索。后台有常驻的 QMD 时走它（不用重新加载模型）；没有则用命令行。
    rerank=None 时按配置决定要不要重排序（见 qmdd.use_rerank）。"""
    from . import qmdd
    timeout = int(cfg["qmd"].get("deep_timeout", 90))
    rerank = qmdd.use_rerank(cfg) if rerank is None else rerank
    rows = qmdd.query(cfg, q, coll, n, flt, rerank=rerank, timeout=timeout)
    if rows is not None:
        return rows
    # 结构化写法（自己给出 lex 和 vec），跳过 qmd 用模型扩写查询的那一步，速度快得多
    return _qmd(cfg, "query", f"lex: {q}\nvec: {q}", coll, n, flt, timeout, rerank=rerank)


def _rescore(cfg: Config, q: str, rows: list[dict]) -> list[dict]:
    """按文档自身的属性微调排序：不调用模型，只用索引里已有的字段和文档头部（_with_fresh 换上的）。

    QMD 的分数只看文字匹配。这里补上它不知道的事：自己写的比外部采集的可靠；废弃的、已归档的项目、
    原链接失效的靠后；标题里就有全部查询词的靠前。系数在 [search] 里可调，rescore = false 关闭。"""
    sc = cfg["search"]
    if not sc.get("rescore", True) or len(rows) < 2:
        return rows
    words = [w for w in re.split(r"\s+", q.lower()) if w]

    def factor(r: dict) -> float:
        m = r.get("metadata") or {}
        f = 1.0
        if m.get("trust") == "own":
            f *= float(sc.get("own", 1.1))
        if m.get("status") == "deprecated":
            f *= float(sc.get("deprecated", 0.5))
        if m.get("archived") in (True, "true"):
            f *= float(sc.get("repo_archived", 0.7))
        elif m.get("stale") in (True, "true"):
            f *= float(sc.get("stale", 0.9))
        if m.get("link_dead") in (True, "true"):
            f *= float(sc.get("link_dead", 0.9))
        title = str(r.get("title") or "").lower()
        if words and all(w in title for w in words):
            f *= float(sc.get("title", 1.15))
        return f

    for r in rows:
        if isinstance(r.get("score"), (int, float)):
            r["qmd_score"] = r["score"]
            r["score"] = round(r["score"] * factor(r), 3)
    return sorted(rows, key=lambda r: -(r.get("score") or 0))     # 稳定排序：分数相同的保持 QMD 给的先后


HIDDEN_TYPES = {"memo"}        # 个人琐事：不指定类型时不出现在结果里
BUILTIN_CATEGORIES = {"_collections": "收藏清单的索引页：每份清单收了哪些链接、各自入库到了哪里",
                      "_links": "网址：只收藏了链接本身，按主题合并成篇",
                      "_memo": "备忘：随手记的小段文字，默认不参与查找"}


QUERY_MAX = 1000


def find(cfg: Config, query: str, *, category: str | None = None, source_type: str | None = None,
         trust: str | None = None, n: int = 5, deep: bool = False, private: bool = False,
         device: str = "local", log: bool = True, fallback: bool | None = None,
         rerank: bool | None = None, rescore: bool = True, days: float | None = None,
         newest: bool = False, tag: str | list[str] | None = None, store: Any = None,
         tag_any: str | list[str] | None = None, tag_not: str | list[str] | None = None) -> dict[str, Any]:
    """返回 {"mode", "results": [...]}。deep=True 用语义检索（慢）；否则先用关键词，没结果时再试语义。
    log、fallback、rerank、rescore 给 kb eval 用：不记日志、关掉自动改用语义检索、指定是否重排序、关掉属性微调。
    tag：只在带这个标签的文档里找；query 为空时按日期列出它们（mode 是 tag，没有分数）。store 用来认 kb tags alias 记下的别名。
    tag 也可以是几个标签的列表（T46）：要同时带。结果另带 tag（写法，几个时用“、”连起来）、tag_docs（篇数）、
    tag_names（认出来的写法）、tag_missing（库里一篇都没有的那几个）。
    tag_any：带其中任何一个；tag_not：不带这些（T64）。三样可以一起用，见 tag_scope。给了这两样时结果另带
    tag_any_names、tag_any_missing、tag_not_names。只给 tag_not 时要有查询词。"""
    for name, val in (("query", query), ("category", category), ("type", source_type), ("trust", trust)):
        if val is not None and not isinstance(val, str):       # 接口和 MCP 传来的：列表、对象拿去查分类表会出 500（T89）
            raise KBError(f"{name} 应该是一段文字")
    query = (query or "").replace("\x00", " ")          # NUL 传不进命令行参数；特别长的也传不进（T89：以前是 500）
    if len(query) > QUERY_MAX:
        raise KBError(f"查询太长了（{len(query)} 个字）。最多 {QUERY_MAX} 个字，挑几个关键词就够")
    if days is not None and days != "":
        try:
            days = float(days)
        except (TypeError, ValueError):
            raise KBError("days 应该是数字") from None
        if not 0 <= days <= 36500:              # 再大 localtime 会溢出；NaN 也落在这里
            raise KBError("days 要在 0 到 36500 之间")
    if (query or "").strip() and not shutil.which("qmd"):       # 只按标签列出不用 qmd（从文档头部列）
        raise KBError("找不到 qmd 命令：先安装 QMD（npm install -g @tobilu/qmd）", 500)
    if category and category not in cfg.categories and category not in BUILTIN_CATEGORIES:
        raise KBError(f"没有分类 {category!r}。用 kb topics 查看分类表")
    # 以 - 开头的词会被 qmd 当成选项或排除条件：去掉前导横线
    q = re.sub(r"(^|\s)-+(?=\S)", r"\1", query or "").strip()
    from . import tags as tagmod
    given = [tag_list(tag), tag_list(tag_any), tag_list(tag_not)]
    tags, any_tags, not_tags = ([t for t in g if tagmod.norm_key(tagmod.clean(t))] for g in given)
    if any(given) and not (tags or any_tags or not_tags):
        raise KBError("标签是空的：写出标签的名字，比如 --tag RAG")
    scoped = bool(tags or any_tags or not_tags)
    if not q and not_tags and not tags and not any_tags:
        raise KBError("只给了不带的标签，再给一个查询词或一个要带的标签")
    if not q and not scoped:
        raise KBError("查询不能为空")
    coll = cfg["qmd"]["private_collection"] if private else cfg["qmd"]["collection"]
    flt = _filter(category, source_type, trust)
    n = max(1, min(int(n), TAG_N_MAX if scoped and not q else N_MAX))
    t0 = time.time()
    use_rescore = rescore and cfg["search"].get("rescore", True)
    ask = min(n + 5, 25) if use_rescore else n        # 多要几条，微调排序后再截
    if days or newest:
        ask = 25                                       # 按时间筛或排：先多要，再在结果里处理
    shown, docs, ids, names, missing, scope = "", None, set(), [], [], {}
    tflt: dict | None = None
    if scoped:
        scope = tag_scope(cfg, tags, any_tags, not_tags, store, private)
        names, docs, missing = scope["names"], scope["docs"], scope["missing"]
        shown = "、".join(names)
        ids = {str(h.get("id")) for h in docs.values() if h.get("id")}
        tflt = _tag_filter(docs)
        if tflt is None:
            ask = 25                                   # QMD 那边筛不了：多要，再在结果里按标签筛
        else:
            flt = tflt if not flt else {"operator": "and", "operands": [flt, tflt]}
    fell_back, fell_error = False, ""
    if docs is not None and not docs:
        mode, rows = ("tag" if not q else "search"), []
    elif scoped and not q:
        since_h = time.strftime("%Y-%m-%d", time.localtime(time.time() - float(days) * 86400)) if days else ""
        show_hidden = source_type in HIDDEN_TYPES or category == "_memo"

        def head_ok(h: dict[str, Any]) -> bool:       # 拿头部先筛掉肯定不要的。分类、类型、可信度不在这里筛：
            # 这三样以检索文件里的为准（改了还没同步时两边不一样），留给 row_ok
            if not show_hidden and h.get("source_type") in HIDDEN_TYPES:
                return False
            return not since_h or not _head_when(h) or _head_when(h) >= since_h

        def row_ok(r: dict) -> bool:                  # 读出来之后的那一遍：和下面 mode == "tag" 的筛选是同一个意思
            m = r.get("metadata") or {}
            if any(v and m.get(k) != v for v, k in ((category, "category"), (source_type, "source_type"), (trust, "trust"))):
                return False
            if not show_hidden and m.get("source_type") in HIDDEN_TYPES:
                return False
            return not since_h or _head_when(m) >= since_h
        mode, rows = "tag", _listing(cfg, coll, docs, private, n, head_ok, row_ok)
    else:
        mode, rows = ("query", _deep(cfg, q, coll, ask, flt, rerank)) if deep \
            else ("search", _keyword(cfg, q, coll, ask, flt))
    retry = cfg["qmd"].get("deep_fallback", True) if fallback is None else fallback
    if mode != "tag" and (docs is None or docs) and not rows and not deep and retry:
        try:                               # 关键词没有命中：换语义检索再试一次
            rows, mode, fell_back = _deep(cfg, q, coll, ask, flt, rerank), "query", True
        except KBError as e:                 # 没跑成（多半是超时）：结果里说一声，不然看起来像“语义检索也没有”（T91）
            fell_error = str(e)[:200]
    if docs is not None and mode != "tag":
        in_scope = lambda rs: [r for r in rs if str((r.get("metadata") or {}).get("id") or "") in ids
                               or re.sub(r"^qmd://[^/]+/", "", r.get("file") or "") in docs]
        got, top = in_scope(rows), (TAG_REFETCH_DEEP if mode == "query" else TAG_REFETCH_MAX)
        # 范围太大、交不给 QMD 筛的时候（T76）：要来的那一批筛完不够数，而 QMD 那边可能还有，就多要几倍再筛。
        # 关键词检索最多要到 TAG_REFETCH_MAX 条；语义检索慢，最多 TAG_REFETCH_DEEP 条。
        while scoped and tflt is None and len(got) < n and len(rows) >= ask and ask < top:
            ask = min(ask * 4, top)
            rows = _deep(cfg, q, coll, ask, flt, rerank) if mode == "query" else _keyword(cfg, q, coll, ask, flt)
            got = in_scope(rows)
        rows = got
    # 检索文件的头部没写私密、状态库或文档头部写了的（T84）：和 read 一样不给
    hidden = tagmod.private_ids(cfg, store) if not private and not cfg.mirror else set()
    show_hidden = source_type in HIDDEN_TYPES or category == "_memo"
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - float(days) * 86400)) if days else ""
    when = lambda r: str((r.get("metadata") or {}).get("updated_at") or (r.get("metadata") or {}).get("captured_at") or "")[:10]

    def keep(rs: list[dict]) -> list[dict]:    # 要来之后才筛得了的：私密、备忘和清单、时间
        out = []
        for r in rs:
            m = r.get("metadata") or {}
            if (hidden and str(m.get("id") or "") in hidden) or (not show_hidden and m.get("source_type") in HIDDEN_TYPES) \
                    or (since and when(r) < since):
                continue
            out.append(r)
        return out
    if mode != "tag" and rows and not (scoped and tflt is None):
        # 要来的那一批筛完不够数、而 QMD 那边可能还有：多要几倍再筛，不然排在前面的备忘、旧文档会把后面符合的挤掉（T95）
        ask0, top = ask, (TAG_REFETCH_DEEP if mode == "query" else TAG_REFETCH_MAX)
        while len(keep(rows)) < n and len(rows) >= ask and ask < top:
            ask = min(ask * 4, top)
            try:
                rows = _deep(cfg, q, coll, ask, flt, rerank) if mode == "query" else _keyword(cfg, q, coll, ask, flt)
            except KBError:
                if mode != "query":
                    raise
                break                               # 语义检索多要的那一次没跑成：用手上的
        rows = keep(rows)
        if ask != ask0 and not (days or newest):
            rows = rows[:ask0]
        if not rows and mode == "search" and not deep and retry and not fell_error:
            try:                                # 关键词命中的全被筛掉了：和没有命中一样，换语义检索再试一次
                rows, mode, fell_back = keep(_deep(cfg, q, coll, ask0, flt, rerank)), "query", True
            except KBError as e:
                fell_error = str(e)[:200]
    else:
        rows = keep(rows)
    _with_fresh(cfg, rows)
    rows = _still_there(cfg, store, rows)
    if mode == "tag":
        cats = [(category, "category"), (source_type, "source_type"), (trust, "trust")]
        rows = [r for r in rows if all(not v or (r.get("metadata") or {}).get(k) == v for v, k in cats)]
    elif use_rescore:
        rows = _rescore(cfg, q, rows)
    if newest or mode == "tag":
        rows = sorted(rows, key=when, reverse=True)
    rows = rows[:n]

    results = []
    for r in rows:
        m = r.get("metadata") or {}
        ref = re.sub(r"^qmd://[^/]+/", "", r.get("file") or "")
        item = {"id": m.get("id") or "", "ref": ref, "title": r.get("title") or ref,
                "score": r.get("score"), "category": m.get("category") or ref.split("/")[0],
                "source_type": m.get("source_type") or "", "trust": m.get("trust") or "",
                "status": m.get("status") or "", "card_lines": m.get("raw_start_line"),
                "unverified_count": m.get("unverified_count"), "line": r.get("line"),
                "snippet": re.sub(r"^@@[^\n]*\n", "", r.get("snippet") or "").strip()}
        for k in ("source_url", "repo", "stars", "pushed_at", "archived", "stale", "note", "verified_at",
                  "applies_to", "link_dead", "excerpt", "captured_at", "origin_url", "origin_title", "code_blocks", "tags"):
            if m.get(k) not in (None, "", []):
                item[k] = m[k]
        if "tags" in item:                                 # 头部里现在的标签（T37 的 fresh_head）；网页阅读区里点了按标签列出
            item["tags"] = [str(t) for t in (item["tags"] if isinstance(item["tags"], list) else [item["tags"]])]
        results.append(item)
    if log:
        rec = {"device": device, "query": query, "mode": mode, "category": category, "type": source_type,
               "private": private, "fallback": fell_back, "ms": int((time.time() - t0) * 1000),
               "hits": [x["id"] or x["ref"] for x in results],
               **({"tag": names[0] if len(names) == 1 else names} if names else {}),
               **({"tag_any": scope["any_names"]} if scope.get("any_names") else {}),
               **({"tag_not": scope["not_names"]} if scope.get("not_names") else {})}
        if mode == "tag":
            del rec["query"]          # 只按标签列出不是一次查询：不进 kb stats 的“查过的词”，也不进 kb eval suggest
        if private:                   # 私密查找只记次数（T58）：词、分类、标签、命中都不写进日志
            rec = {"device": device, "private": True, "mode": mode, "fallback": fell_back, "ms": rec["ms"],
                   **({"query": ""} if "query" in rec else {})}
        log_query(cfg, rec)
    out: dict[str, Any] = {"mode": mode, "collection": coll, "results": results}
    if fell_error and not results:
        out["fallback_error"] = fell_error
    if scoped:
        out.update(tag=shown, tag_docs=len(docs or {}), tag_names=names, tag_missing=missing)
        if any_tags or not_tags:
            out.update(tag_any_names=scope["any_names"], tag_any_missing=scope["any_missing"], tag_not_names=scope["not_names"])
    return out


def format_results(res: dict[str, Any]) -> str:
    rows = res["results"]
    names, any_names, not_names = res.get("tag_names") or [], res.get("tag_any_names") or [], res.get("tag_not_names") or []
    if res.get("tag") and not names:                   # 旧的中心机只给 tag
        names = [res["tag"]]
    scoped = "tag_docs" in res
    both = scope_text(names, any_names, not_names)
    missing, any_missing = res.get("tag_missing"), res.get("tag_any_missing") or []
    if not rows and scoped and not res.get("tag_docs"):
        gone = (missing or []) + (any_missing if any_names and len(any_missing) == len(any_names) else [])
        if gone or (len(names) == 1 and not any_names and not not_names and missing is None):
            return f"没有文档带标签 {'、'.join(gone or names)}。用 kb tags list 查看有哪些标签。"
        if not any_names and not not_names:            # 每个都有文档带，只是没有同时带的（T46）
            return f"没有文档同时带标签 {'、'.join(names)}。少给一个标签试试。"
        return f"没有文档{both}。少给一个条件试试。"
    if not rows and scoped and both:
        return (f"{both} 的 {res['tag_docs']} 篇里没有找到。换一组词，或去掉 --category / --type"
                + ("；不带查询词就是列出这些文档。" if res.get("mode") != "tag" else "；也可能是还没有同步（同步由用户来做：kb sync）。"))
    if not rows and res.get("mode") == "query":         # 语义检索也试过了（--deep，或关键词没命中时自动补的那一次）：不再叫人加 --deep（T90）
        return "没有找到：关键词和语义检索都试过了。换一组词再试，或去掉 --category / --type。"
    if not rows and res.get("fallback_error"):
        return f"关键词没有找到；自动补的那一次语义检索没有跑成（{res['fallback_error']}）。换一组词，或单独加 --deep 再试一次。"
    if not rows:
        return ("没有找到。换一组更少、更准的词再试；或去掉 --category / --type；"
                "只能描述现象时加 --deep 用语义检索。")
    out = [f"{both} 的文档，新的在前：", ""] if res.get("mode") == "tag" else []
    for i, r in enumerate(rows, start=1):
        kind = " · ".join(x for x in (r["category"], r["source_type"], r["trust"]) if x)
        out.append(f"{i}. {r['title']}  （{kind}）")
        handle = r["id"] or r["ref"]
        card = f" · 流程卡 {r['card_lines']} 行" if r.get("card_lines") else ""
        hit = f" · 命中第 {r['line']} 行" if r.get("line") else ""
        score = f" · 相关度 {r['score']}" if r.get("score") is not None else ""
        out.append(f"   引用 {handle}{card}{hit}{score}")
        if r.get("repo"):
            state = "已归档" if r.get("archived") else ("久未更新" if r.get("stale") else "")
            facts = [f"★{r['stars']}" if r.get("stars") is not None else "",
                     f"最近提交 {r['pushed_at']}" if r.get("pushed_at") else "", state]
            out.append("   " + " · ".join(x for x in facts if x))
        if r.get("status") == "deprecated":
            out.append("   注意：这篇文档已标记为废弃")
        if r.get("link_dead"):
            out.append("   注意：原链接已失效，这是失效前保存的内容")
        if r.get("excerpt"):
            out.append("   这是网页上选中的一段，不是整页")
        if r.get("origin_url"):
            out.append(f"   图片来自：{r.get('origin_title') or r['origin_url']}（{r['origin_url']}）" if r.get("origin_title")
                       else f"   图片来自：{r['origin_url']}")
        if r.get("note"):
            out.append(f"   用户备注：{r['note']}")
        if r.get("tags"):                              # 让人和 Agent 知道库里的标签怎么写，下一次能按标签找（T90）
            out.append("   标签：" + "、".join(str(t) for t in r["tags"][:8]))
        snippet = re.sub(r"\s+", " ", r["snippet"])[:220]
        if snippet and not snippet.startswith("---") and not re.search(r"\b(captured_at|source_url|unverified_count|source_sha256|keywords|enrich_version): ", snippet):
            out.append(f"   {snippet}")
    out.append("")
    out.append("读流程卡：kb read <引用>    读原文片段：kb read <引用>:<起始行>:<行数>")
    return "\n".join(out)


def _resolve(cfg: Config, store: Store, ref: str) -> tuple[Path, bool]:
    """把文档 ID、相对路径或 qmd:// 路径解析成索引目录里的文件。返回 (文件, 是否私密)。"""
    ready, ready_private = cfg.path("ready"), cfg.path("ready_private")
    rel: str | None = None
    row = None
    if re.fullmatch(r"[0-9A-Fa-f]{4,10}", ref):       # 文档 ID 写成大写的也认（kb related 一直认，T95）
        ref = ref.lower()
    if re.fullmatch(r"[0-9a-f]{4,10}", ref) and cfg.mirror:
        hits = [v for k, v in cfg.mirror_ids.items() if k.startswith(ref)]
        if len(hits) > 1:
            raise KBError(f"{ref} 匹配到 {len(hits)} 篇文档，请写全 ID")
        rel = hits[0] if hits else None
    elif re.fullmatch(r"[0-9a-f]{4,10}", ref):
        rows = [r for r in store.find_prefix(ref)]
        if len(rows) > 1:
            raise KBError(f"{ref} 匹配到 {len(rows)} 篇文档，请写全 ID")
        if rows:
            row = rows[0]
            # 原链接失效但文档还留着的（kb refresh 标的 gone）照样能读：这时候库里这份最有价值
            if row["status"] not in ("archived", "gone") or not row["doc_path"]:
                raise KBError(f"{ref} 还没有入库（现在是“{status_label(row['status'])}”）", 404)
            try:
                rel = Path(row["doc_path"]).relative_to(cfg["paths"]["library"]).as_posix()
            except ValueError:               # 文档不在库目录里（还在 review/ 的草稿）：以前出栈，接口回 500（T91）
                raise KBError(f"{ref} 还没有入库（文档在待确认里）", 404) from None
    if rel is None:
        rel = re.sub(r"^qmd://[^/]+/", "", ref).lstrip("/")
    for base, private in ((ready, False), (ready_private, True)):
        p = (base / rel).resolve()
        if base in p.parents and p.is_file():
            rel = p.relative_to(base).as_posix()      # 按文件实际的位置算：./dev/x.md、dev//x.md 这样的写法以前在头部表里查不到，就不算私密了（T88）
            if not private and not cfg.mirror and store is not None:
                # 文件在不带私密的那个目录里，但头部或状态库说它是私密的（还没同步、手改过）：按私密算（T80）
                from . import tags as tagmod
                private = tagmod.private_doc(cfg, store, row=row, rel=rel)
            return p, private
    raise KBError(f"找不到文档 {ref}。" + ("镜像里没有它：刚存的加 --hub 向中心机要（或由用户运行 kb pull）；私密文档不在镜像里" if cfg.mirror
                                       else "如果刚入库，要等同步之后才读得到（同步由用户来做：kb sync）"), 404)


BLOCK_EXTRA = 400             # blocks=True 时，为了不把代码块劈开最多多给这么多行；再长的代码块还是切，两头补上围栏


def whole_blocks(lines: list[str], start: int, end: int) -> tuple[int, str, str]:
    """一段行（start、end 从 1 数，两头都包含）切在围栏代码块中间时怎么办（T83）。返回（新的 end，要补在前面的一行，要补在后面的一行）。
    结尾落在代码块里：往后延到它的结束围栏，最多多给 BLOCK_EXTRA 行；还不够就在后面补一行结束围栏。
    开头落在代码块里（上一段就是这么切的）：在前面补上那个代码块的开始围栏。补的行不算进行号。"""
    from . import codeblocks
    before = after = ""
    for a, b, _lang, closed in codeblocks.iter_fences(lines):
        first, last = a + 1, b + 1                    # 这个代码块占的行，从 1 数
        if first > end:
            break
        if first < start <= last:
            before = lines[a]
        if first <= end < last:
            if last - end <= BLOCK_EXTRA:
                end = last
            else:
                mark = re.match(r"\s*(`{3,}|~{3,})", lines[a])
                after = mark.group(0) if mark else "```"
    return end, before, after


def read(cfg: Config, store: Store, spec: str, *, raw: bool = False, whole: bool = False,
         allow_private: bool = False, device: str = "local", blocks: bool = False) -> dict[str, Any]:
    """spec = 引用[:起始行[:行数]]。不带行号时只返回流程卡；raw=True 从原文开头读；whole=True 读全文。
    blocks=True：不把围栏代码块劈开（网页的“继续读”用，见 whole_blocks）。"""
    m = re.fullmatch(r"(.+?)(?::(\d+)(?::(\d+))?)?", spec.strip())
    if not m:
        raise KBError("要给出文档的 ID 或路径")
    ref, start_s, count_s = m.group(1), m.group(2), m.group(3)
    if len(start_s or "") > 9 or len(count_s or "") > 9 or re.search(r":\s*[-+]?\d[\d.]*\s*$", ref):
        raise KBError("行号要写成正整数：<引用>:<起始行>[:<行数>]，比如 a1b2c3:120:80")      # 以前报“找不到文档”，其实是行号写错
    if "\x00" in ref or len(ref) > 500:        # 这样的引用不会是哪篇文档；往下走会在文件系统那里出错（T87）
        raise KBError("没有这篇文档", 404)
    path, private = _resolve(cfg, store, ref)
    if private and not allow_private:
        raise KBError("这是私密文档。本机读取请加 --private；远程读取需要带私密权限的令牌", 403)
    lines = path.read_text(encoding="utf-8").split("\n")
    total = len(lines)
    head = "\n".join(lines[:60])
    mm = re.search(r"^\s*raw_start_line:\s*(\d+)", head, re.MULTILINE)
    card_end = int(mm.group(1)) if mm else min(total, 60)
    if whole:
        start, count = 1, total
    elif start_s:
        start, count = max(1, int(start_s)), int(count_s) if count_s else 80
    elif raw:
        start, count = card_end, 120
    else:                                  # 只读流程卡：跳过文件头部的元数据，省掉几十行
        fm_end = next((i for i, ln in enumerate(lines[1:80], start=2) if ln.strip() == "---"), 0) \
            if lines and lines[0].strip() == "---" else 0
        start = fm_end + 1 if 0 < fm_end < card_end else 1
        count = card_end - start + 1
    count = max(1, count if whole else min(count, 2000))      # 读全文时不截断
    end = min(total, start + count - 1)
    before = after = ""
    if blocks and not whole:
        end, before, after = whole_blocks(lines, start, end)
    in_private = cfg.path("ready_private") in path.parents      # 私密不只看文件在哪个目录（T80），所以这里按实际所在的目录算
    rel = path.relative_to(cfg.path("ready_private") if in_private else cfg.path("ready")).as_posix()
    log_query(cfg, {"device": device, "read": "", "private": True} if private else     # 私密文档不记路径（T58）
              {"device": device, "read": rel, "lines": [start, end]})
    out = {"ref": rel, "private": private, "start": start, "end": end, "total": total, "card_lines": card_end,
           "text": "\n".join(([before] if before else []) + lines[start - 1:end] + ([after] if after else []))}
    mid = re.search(r"^\s*id:\s*\"?([0-9a-f]{10})\b", head, re.MULTILINE)
    row = store.get(mid.group(1)) if (mid and store is not None and not cfg.mirror) else None
    if row:                                                # 网页要它来显示存在本地的正文图片
        from . import assets
        pics = assets.for_text(cfg, row, out["text"])
        if pics:
            out["id"], out["assets"] = row["id"], pics
    fresh = fresh_head(cfg, rel)
    if fresh is None:                                      # 不知道头部：用检索文件里的（旧版本生成的才有）
        fresh = {"link_dead": True} if re.search(r"^\s*link_dead:\s*true\s*$", head, re.MULTILINE) else {}
    if (row and row["status"] == "gone") or fresh.get("link_dead") or re.search(r"^\s*gone:\s*true\s*$", head, re.MULTILINE):
        out["link_dead"] = True
    for k in ("note", "stars", "pushed_at", "archived", "stale"):     # 流程卡里不再写它们：读流程卡时附在说明里
        if fresh.get(k) not in (None, "", False):
            out[k] = fresh[k]
    return out


def format_read(r: dict[str, Any]) -> str:
    more = "" if r["end"] >= r["total"] else f"；继续读：kb read {r['ref']}:{r['end'] + 1}:80"
    dead = "；原链接已失效，这是失效前保存的内容" if r.get("link_dead") else ""
    facts = ""
    if r["start"] < r.get("card_lines", 0):               # 读的是流程卡：附上头部里常变的事实（不加进正文，行号不变）
        repo = [f"★{r['stars']}" if r.get("stars") is not None else "",
                f"最近提交 {r['pushed_at']}" if r.get("pushed_at") else "",
                "作者已归档，不再维护" if r.get("archived") else ("超过一年没有更新" if r.get("stale") else "")]
        if any(repo):
            facts += "；项目：" + " · ".join(x for x in repo if x)
        if r.get("note"):
            facts += f"；用户备注：{r['note']}"
    return f"[{r['ref']} 第 {r['start']}–{r['end']} 行，共 {r['total']} 行{more}{dead}{facts}]\n{r['text']}"


def topics(cfg: Config, store: Store) -> list[dict[str, Any]]:
    lib = cfg.path("library")
    out = []
    for name, c in cfg.categories.items():
        n = len(list((lib / name).rglob("*.md"))) if (lib / name).is_dir() else 0
        out.append({"name": name, "count": n, "description": c.get("description", ""),
                    "local_only": bool(c.get("local_only"))})
    for name, desc in BUILTIN_CATEGORIES.items():
        n = len(list((lib / name).glob("*.md"))) if (lib / name).is_dir() else 0
        if n:
            out.append({"name": name, "count": n, "local_only": False, "description": desc})
    return out
