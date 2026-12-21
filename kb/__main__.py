"""kb 命令行入口：python3 -m kb <命令>，或安装后直接用 kb。"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import __version__, client, convert, fetch, github, linklist, search
from .config import Config, ConfigError, find_config, private_dir, private_file
from .linklist import LinkList
from .pipeline import (Options, merge_note, outside_lock, private_by_rule, process_source, read_frontmatter,
                       render_doc, slugify, update_frontmatter)
from . import usage
from .manage import write_lock
from .search import KBError, LockLost
from .store import STATUS_LABEL, Store

SKIP_DIRS = {"_done", "_failed"}
SCOPE_LABEL = {"read": "只读", "write": "读写", "admin": "管理"}      # 令牌的权限给人看时的叫法（06 的用词表）；--scope 的取值不变
LABEL = {**STATUS_LABEL, "unchanged": "未变化", "duplicate": "重复", "would_process": "将处理"}     # 状态的叫法只在 store 里写一遍
TRUST_LABEL = {"own": "自己写的", "external": "外部资料"}      # 和网页上的说法一样（T41）
# 两把互不相干的锁（见 manage.write_lock）：改文档的命令用 write，同步索引和发布镜像用 sync
WRITE_CMDS = {"add", "approve", "release", "remove", "move", "edit", "retry", "refresh", "memo", "link", "reprocess"}
SYNC_CMDS = {"sync", "publish"}


def _inside_kb(cfg: Config, p: Path) -> bool:
    """是不是知识库目录本身，或它管着的那几个目录（文档、检索文件、待确认、原件、.kb）里面。
    kb add . 在库里运行时会把库自己的文档当新来源再入一遍（T99）。库目录下自己另放的文件夹不算。"""
    p, root = p.resolve(), cfg.root.resolve()
    if p == root:
        return True
    held = [cfg.path(k).resolve() for k in ("library", "ready", "ready_private", "review", "sources", "versions")] + [(root / ".kb").resolve()]
    return any(p == h or h in p.parents for h in held)


def expand_sources(cfg: Config, args_sources: list[str], base: Options) -> tuple[list[tuple[str, Options]], list[LinkList]]:
    """展开成 (来源, 选项) 列表。网址原样保留；目录递归展开；链接清单按条目展开。

    同一个网址在多份清单里出现时合并成一个任务，主题和说明都带上。
    """
    jobs: dict[str, tuple[str, Options]] = {}
    lists: list[LinkList] = []

    def put(src: str, opts: Options) -> None:
        key = linklist.source_key(src) if convert.is_url(src) else str(Path(src).resolve())
        if key in jobs:
            old = jobs[key][1]
            opts = replace(old, topics=tuple(dict.fromkeys([*old.topics, *opts.topics])),
                           note=merge_note(old.note, opts.note), private=old.private or opts.private)
            src = jobs[key][0]
        jobs[key] = (src, opts)

    def walk(s: str, opts: Options) -> None:
        if not s.strip():                       # kb add "$URL" 而变量是空的：Path("") 就是当前目录，会把整个目录入库（T99）
            print("  来源是空的，跳过", file=sys.stderr)
            return
        if convert.is_url(s):
            put(s, opts)
            return
        p = Path(s).expanduser()
        if p.is_dir() and _inside_kb(cfg, p):
            print(f"  跳过 {s}：这是知识库自己的目录，里面的文档已经在库里了", file=sys.stderr)
            return
        if p.is_dir():
            inside = 0
            for f in sorted(p.rglob("*")):
                rel = f.relative_to(p).parts
                if f.is_file() and not any(x.startswith(".") or x in SKIP_DIRS for x in rel):
                    if _inside_kb(cfg, f.parent):       # 给的是库的上一级目录：往下走到库里时一样跳过（T101，T99 只查了参数本身）
                        inside += 1
                        continue
                    walk(str(f), opts)
            if inside:
                print(f"  跳过 {s} 里知识库自己的 {inside} 个文件：它们已经在库里了", file=sys.stderr)
        elif p.is_file():
            if linklist.looks_like_list(p):
                ll = linklist.parse(p)
                lists.append(ll)
                private = opts.private or private_by_rule(cfg, str(p.resolve()))
                for e in ll.entries:
                    put(e.url, replace(opts, topics=(ll.topic,), note=e.note, skip_known=True, private=private))
            elif p.suffix.lower() in convert.EXT_KIND:
                put(str(p), opts)
            else:
                print(f"  跳过不支持的文件：{p}", file=sys.stderr)
        else:
            print(f"  找不到：{s}", file=sys.stderr)

    for s in args_sources:
        walk(s, base)
    return list(jobs.values()), lists


def cli_error(exc: BaseException) -> str:
    """命令行里一条来源失败的原因。自己写的中文说明原样给；别的带上异常的类名，方便查。"""
    from .pipeline import error_text
    return str(exc) if isinstance(exc, (KBError, RuntimeError)) and re.search(r"[\u4e00-\u9fff]", str(exc)) else error_text(exc)


def run_batch(cfg: Config, store: Store, jobs: list[tuple[str, Options]], workers: int) -> dict[str, int]:
    stats: dict[str, int] = {}

    def one(job: tuple[str, Options]) -> dict:
        src, opts = job
        try:
            return process_source(cfg, store, src, opts)
        except LockLost:          # 写入锁拿不回来：这一批停下（T88）
            raise
        except Exception as exc:  # 单个来源失败不影响其余
            return {"source": src, "status": "failed", "error": cli_error(exc)}

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, res in enumerate(pool.map(one, jobs), start=1):
            st = res["status"]
            stats[st] = stats.get(st, 0) + 1
            head = f"  [{i}/{len(jobs)}] {LABEL.get(st, st)}"
            if st == "blocked_sensitive":
                print(f"{head} {res['source']}")
                for r in res.get("reasons") or []:
                    print(f"        - {r}")
                print(f"        处理：kb release {res['id']} --local（不外发）| --redact（打码后继续）| --allow（误报）| --reject（丢弃）")
            elif st in ("archived", "review"):
                extra = f"（删除 {res['dropped']} 段）" if res.get("dropped") else ""
                where = " · ".join(x for x in (res["category"], TRUST_LABEL.get(res.get("trust") or "", ""),
                                               "私密" if res.get("privacy") == "local" else "") if x)
                print(f"{head} {res['path']}  [{where}]{extra}")
                for r in res.get("reasons") or []:
                    print(f"        - {r}")
            elif st in ("failed", "gone"):
                print(f"{head} {res['source']}: {res.get('error')}", file=sys.stderr)
            else:
                note = f"（与 {res['of']} 相同）" if res.get("of") else ("（私密）" if res.get("private") else "")
                note += "（已合并新的标签和备注）" if res.get("merged") else ""
                print(f"{head} {res['source']}{note}")
                for r in res.get("reasons") or []:
                    print(f"        - {r}")
    return stats


def write_collection(cfg: Config, store: Store, ll: LinkList) -> Path:
    """每份清单生成一页索引：保留原来的分组，列出每条链接入库后的标题、状态和位置。"""
    from . import tags as tagmod
    coll = cfg["qmd"]["collection"]
    rows, counts = [], {}
    for e in ll.entries:
        r = store.by_key(linklist.source_key(e.url))
        st = r["status"] if r else "pending"
        counts[st] = counts.get(st, 0) + 1
        label = {**LABEL, "pending": "未处理"}.get(st, st)
        note = f"；备注：{e.note}" if e.note else ""
        if r and tagmod.private_doc(cfg, store, row=r):
            rows.append(f"- （私密条目，不在此列出）— {label}")
        elif r and st == "archived" and r["doc_path"]:
            loc = "qmd://" + coll + "/" + Path(r["doc_path"]).relative_to(cfg["paths"]["library"]).as_posix()
            rows.append(f"- [{r['title'] or e.url}]({e.url}) — {r['category']} · {label} · `{loc}`{note}")
        else:
            why = f"（{r['error']}）" if r and r["error"] else ""
            rows.append(f"- [{(r['title'] if r else None) or e.url}]({e.url}) — {label}{why}{note}")
    doc_id = hashlib.sha256(("collection:" + ll.topic).encode()).hexdigest()[:10]
    meta = {"id": doc_id, "title": f"收藏清单：{ll.topic}", "status": "active", "category": "_collections",
            "tags": [ll.topic], "trust": "own", "privacy": "external", "source_type": "collection",
            "no_card": True, "captured_at": time.strftime("%Y-%m-%d")}
    total = " · ".join(f"{ {**LABEL, 'pending': '未处理'}.get(k, k)} {v}" for k, v in counts.items())
    body = (f"# 收藏清单：{ll.topic}\n\n这是用户自己整理的链接清单“{ll.topic}”，共 {len(ll.entries)} 条（{total}）。\n"
            f"每一行是：标题与原始链接 — 分类 · 状态 · 入库后的文档位置。读正文用 `qmd get <位置>`。\n\n"
            + "\n".join(rows) + "\n")
    out = cfg.path("library") / "_collections" / f"{slugify(ll.topic)}-{doc_id[:6]}.md"
    new = render_doc(meta, body)
    if not out.is_file() or out.read_text(encoding="utf-8") != new:
        from .pipeline import write_atomic
        write_atomic(out, new)
    return out


def options_from(args: argparse.Namespace) -> Options:
    tags = tuple(search.split_tag_arg(args.tags or ""))      # 全角逗号也认，和 kb memo、kb link、接口一样（T98）
    return Options(category=args.category, tags=tags, private=args.private, trust=args.trust,
                   force=args.force, no_llm=args.no_llm, dry_run=getattr(args, "dry_run", False))


def summary(stats: dict[str, int]) -> str:
    return " | ".join(f"{LABEL.get(k, k)} {v}" for k, v in stats.items()) or "没有可处理的来源"


def cmd_add(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    jobs, lists = expand_sources(cfg, args.sources, options_from(args))
    if not jobs:
        print("没有可处理的来源。")
        return 1
    for ll in lists:
        print(f"清单“{ll.topic}”：{len(ll.entries)} 条链接"
              + ("（文件名说不出内容，不当作标签；想用作标签就给文件改个名，或者加 --tags）" if linklist.generic_topic(ll.topic) else ""))
    stats = run_batch(cfg, store, jobs, args.workers)
    if not args.dry_run:
        for ll in lists:
            print(f"清单索引：{write_collection(cfg, store, ll).relative_to(cfg.root)}")
    print(summary(stats))
    if stats.get("archived") and not args.dry_run:
        print("下一步：运行 `kb sync` 生成流程卡并更新索引。")
    return 1 if stats.get("failed") else 0


def cmd_watch(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """轮询监视文件夹。子文件夹名与分类同名时，其中的文件直接归入该分类。

    处理完的文件移到 _done/，失败的移到 _failed/；原件另存于 sources/。
    """
    if not str(args.directory).strip():          # 空的会被当成当前目录（T99）
        raise KBError("要给出监视的文件夹")
    root = Path(args.directory).expanduser().resolve()
    home = cfg.root.resolve()
    if root == home or home in root.parents:     # 知识库里的 inbox/ 是 Agent 交草稿、等人审核的地方：监视它等于跳过审核（T90）
        raise KBError(f"不能监视知识库目录里的文件夹（{root}）：里面的 inbox/ 是等人审核的草稿。换一个知识库外面的文件夹，比如 ~/kb-inbox")
    root.mkdir(parents=True, exist_ok=True)
    base = options_from(args)
    print(f"监视 {root}（每 {args.interval} 秒检查一次，Ctrl+C 退出）")
    while True:
        now = time.time()
        for f in sorted(root.rglob("*")):
            rel = f.relative_to(root)
            if not f.is_file() or any(x.startswith(".") or x in SKIP_DIRS for x in rel.parts):
                continue
            if f.suffix.lower() not in convert.EXT_KIND and f.suffix.lower() not in linklist.LIST_EXT:
                continue
            mtime = f.stat().st_mtime
            if 0 <= now - mtime < args.settle:      # 还在写入或下载中。修改时间在未来的（别的设备时钟快）不算，不然一直等下去
                continue
            sub = rel.parts[0] if len(rel.parts) > 1 else None
            opts = replace(base, category=sub if sub in cfg.categories else base.category)
            try:
                lock = write_lock(cfg, "kb watch", wait=600)
                lock.__enter__()
            except KBError as e:
                print(f"  [稍后再试] {e}", file=sys.stderr)
                break
            try:
                need_sync = _watch_one(cfg, store, args, root, f, rel, mtime, now, opts)
            finally:
                lock.__exit__(None, None, None)
            if need_sync:                      # 同步放在写入锁之外做：同步期间别处照样可以入库
                _locked_sync(cfg, store, args)
        if args.once:
            return 0
        time.sleep(args.interval)


def _locked_sync(cfg: Config, store: Store, args: argparse.Namespace) -> None:
    try:
        with write_lock(cfg, "kb watch", wait=1800, name="sync"):
            cmd_sync(cfg, store, args)
    except KBError as e:
        print(f"  [同步推迟] {e}", file=sys.stderr)


def _watch_one(cfg: Config, store: Store, args: argparse.Namespace, root: Path, f: Path, rel: Path, mtime: float,
               now: float, opts: Options) -> bool:
    """处理监视文件夹里的一个文件。返回 True 表示有新文档入库、需要同步。"""
    if True:
        if True:
            if linklist.looks_like_list(f):
                # 链接清单留在原处，方便继续往里追加；文件有改动时才重新处理（只抓新增的和上次失败的）
                mark = f"list:{f}"
                if store.meta_get(mark) == str(mtime):
                    return False
                jobs, lists = expand_sources(cfg, [str(f)], opts)
                stats = run_batch(cfg, store, jobs, args.workers)
                for ll in lists:
                    write_collection(cfg, store, ll)
                store.meta_set(mark, str(mtime))
                return bool(args.sync and stats.get("archived"))
            stats = run_batch(cfg, store, expand_sources(cfg, [str(f)], opts)[0], 1)
            # 被拦下的文件原件已留存在 sources/ 里，也移进 _done/；处理方式用 kb release 决定
            dest = root / ("_failed" if stats.get("failed") or stats.get("blocked_private") else "_done") / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(dest.with_name(f"{int(now)}-{dest.name}") if dest.exists() else dest))
            return bool(args.sync and stats.get("archived"))


def cmd_status(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    counts = store.counts()
    print("入库状态：" + (" | ".join(f"{LABEL.get(k, k)} {v}" for k, v in counts.items()) or "空"))
    rows = store.list(args.status) if args.status else [r for r in store.list() if r["status"] not in ("archived", "removed", "rejected")]
    for r in rows[: args.limit]:
        print(f"  {r['id']}  {LABEL.get(r['status'], r['status']):<6} {r['title'] or r['source_key']}")
        for line in filter(None, [r["doc_path"], r["reasons"], (r["error"] or "").removeprefix(usage.QUOTA_PREFIX)]):
            print(f"              {line}")
    print(usage.status_line(usage.summary(cfg, store)))
    from . import trash
    held = trash.stats(cfg, private=True)["count"]
    if held:
        print(f"回收站 {held} 篇（kb trash 查看）")
    from . import tags as tagmod
    pending = tagmod.open_suggestions(store)
    if pending:
        print(f"有 {pending} 条分类建议：模型觉得现有分类都不合适，建议新设分类。到网页后台的“分类”页采纳或忽略。")
    return 0


def cmd_approve(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import approve_item
    res = approve_item(cfg, store, args.id, args.category, args.reject, args.keep_suspicious)
    if res.get("removed"):
        print(f"已去掉 {res['removed']} 个疑似注入段落")
    print(res["message"] + (f"（kb trash restore {res['id']}）" if res.get("trashed") else ""))
    return 0


def via_hub(cfg: Config, args: argparse.Namespace) -> bool:
    """这条查询是否交给中心机。镜像模式下默认查本机副本；私密文档不在镜像里，要问中心机。"""
    if not cfg.mirror:
        return bool(cfg.remote)
    want = getattr(args, "hub", False) or getattr(args, "private", False)
    if want and not cfg.remote:
        raise KBError("镜像里没有私密文档，也查不到中心机上刚入库的内容；"
                      "需要的话在 kb.toml 里加上 [remote]（中心机地址）")
    return want


def _reindex(cfg: Config) -> None:
    """文档被删除或挪走后，马上把它从索引里拿掉。正在同步时不等它，交给那次同步之后的下一次。"""
    from .manage import reindex
    if shutil.which("qmd") and not reindex(cfg):
        print("索引正在同步，这次改动还没有反映到索引里；同步结束后再运行一次 `kb sync`。")


def cmd_release(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import release_item
    action = "local" if args.local else "redact" if args.redact else "allow" if args.allow else "reject"
    res = release_item(cfg, store, args.id, action)
    print(res["message"] + (f"：{res['path']}" if res.get("path") else "") + (f"（kb trash restore {res['id']}）" if res.get("trashed") else ""))
    for r in res.get("reasons") or []:
        print(f"  - {r}")
    if res["status"] == "archived":
        print("下一步：运行 `kb sync` 更新流程卡和索引。")
    return 0 if res["status"] in ("archived", "review", "rejected") else 1


def cmd_remove(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import remove_item
    rc = 0
    for item_id in args.ids:
        try:
            res = remove_item(cfg, store, item_id, purge=args.purge)
            print(res["message"] + (f"（kb trash restore {res['id']}）" if res["trashed"] else ""))
        except KBError as e:
            print(f"[错误] {e}", file=sys.stderr)
            rc = 1
    _reindex(cfg)
    return rc


def cmd_trash(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """回收站：list（默认）| restore <ID> | purge <ID> | empty [--older-than 天数] [--yes]。"""
    import datetime
    from . import trash
    act = args.action or "list"
    locked = lambda: write_lock(cfg, f"kb trash {act}", wait=300, notice=True)   # noqa: E731  只在真的动文件时拿：列出、等人输入 yes 的时候不占着
    day = lambda t: datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")      # noqa: E731
    if act == "list":
        if not trash.keep_days(cfg):
            print("回收站已关闭（kb.toml 的 [trash] keep_days = 0）：删除的内容会直接删掉。")
        rows = trash.entries(cfg, private=True)
        if args.json:
            print(json.dumps({"keep_days": trash.keep_days(cfg), "items": rows}, ensure_ascii=False, indent=2))
            return 0
        for r in rows:
            what = "" if r["was"] == "archived" else "  丢弃的草稿"
            print(f"{r['id']}  {day(r['deleted_at'])}  还留 {trash.left_days(r)} 天  {r['title'] or r['source']}  [{r['category'] or '-'}]{what}")
        print(f"回收站里有 {len(rows)} 篇。放回去：kb trash restore <ID>；彻底删除：kb trash purge <ID>。" if rows else "回收站是空的。")
        return 0
    if act in ("restore", "purge"):
        if not args.ids:
            raise KBError(f"用法：kb trash {act} <ID> [更多 ID]")
        rc = 0
        with locked():
            for one in args.ids:
                try:
                    if act == "restore":
                        res = trash.restore(cfg, store, one)
                        tail = "。运行 kb sync 之后就能搜到" if res["status"] == "archived" else ""      # 命令行下没有人替你同步
                        print(f"{res['message']}{tail}：{res['doc_path']}")
                    else:
                        info = trash.purge(cfg, one)
                        if info is None:
                            raise KBError("回收站里没有这篇", 404)
                        print(f"已彻底删除《{info.get('title') or one}》（sources/ 里的原件没有动）")
                except KBError as e:
                    print(f"[错误] {one}：{e}", file=sys.stderr)
                    rc = 1
        return rc
    cutoff = time.time() - args.older_than * 86400 if args.older_than is not None else None
    rows = [r for r in trash.entries(cfg, private=True) if cutoff is None or r["deleted_at"] < cutoff]
    if not rows:
        print("没有要清的。")
        return 0
    if not args.yes:
        for r in rows:
            print(f"  {r['id']}  {day(r['deleted_at'])}  {r['title'] or r['source']}")
        if not sys.stdin.isatty() or input(f"彻底删除这 {len(rows)} 篇？删了就找不回来了。输入 yes 继续：").strip().lower() != "yes":
            print("没有删除。确认要删就加 --yes。")
            return 1
    with locked():
        n = sum(1 for r in rows if trash.purge(cfg, r["id"]))
    print(f"已彻底删除 {n} 篇（sources/ 里的原件没有动）。")
    return 0


def cmd_move(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import move_item
    res = move_item(cfg, store, args.id, args.category, make_public=args.public)
    print(res["message"])
    if res.get("path"):
        _reindex(cfg)
        print("下一步：运行 `kb sync` 重新生成流程卡（在此之前这篇文档暂时查不到）。")
    return 0


def _mirror_hint(cfg: Config) -> str:
    """只改了常变的头部字段（标签、备注、星标数……）时：查找马上生效，只有 Git 镜像要等下次同步（T43）。"""
    return "用 Git 镜像的，下次 `kb sync` 时带到别的机器。" if cfg["git"].get("remote") else ""


def cmd_edit(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import edit_item
    tags = None if args.tags is None else [t for t in re.split(r"[,，]", args.tags)]
    res = edit_item(cfg, store, args.id, title=args.title, note=args.note, tags=tags)
    if res["status"] not in ("archived", "gone"):            # 待确认的本来就查不到；已失效的文档还搜得到
        print(res["message"] + "。")
    elif "title" in res or res.get("body_changed"):          # 标题、正文在检索文件里
        print(res["message"] + "。下一步：运行 `kb sync` 让查找结果用上新的标题。")
    else:                                                    # 备注、标签从头部现取（T37）
        print(res["message"] + "。查找结果马上更新。" + _mirror_hint(cfg))
    return 0


def cmd_cleanup(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from .manage import cleanup
    out = cleanup(cfg, store)
    print(f"清理：上传的临时文件 {out['uploads']} 个，转换临时目录 {out['tmp']} 个，截短日志 {out['logs']} 个，写到一半的文件 {out['partial']} 个，"
          f"回收站里到期的 {out['trash']} 篇。")
    return 0


def cmd_reprocess(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """老文档回填：用 sources/ 里留存的原件重新转换。默认只修代码块、补抽取文件和图片，不调用模型。"""
    import datetime
    from . import manage
    since = None
    if args.since:
        try:
            since = datetime.datetime.strptime(args.since, "%Y-%m-%d").timestamp()
        except ValueError:
            raise KBError("--since 要写成 YYYY-MM-DD，例如 2026-01-31") from None
    if args.category and args.category not in cfg.categories:
        raise KBError(f"分类 {args.category!r} 不在 kb.toml 的分类表里")
    out = manage.reprocess(cfg, store, args.ids, mode=args.mode, dry_run=args.dry_run, category=args.category, since=since,
                           limit=args.limit, log=lambda res: print(manage.format_reprocess(res), flush=True))
    c = out["counts"]
    if not out["items"]:
        print("没有符合条件的文档。")
        return 0
    print("，".join(f"{manage.REPROCESS_LABEL[k]} {c[k]}" for k in manage.REPROCESS_LABEL if k != "failed" or c[k]))
    if args.dry_run:
        print("这是试运行，什么都没有改。去掉 --dry-run 才会真的处理。")
    elif out["touched"]:
        print("下一步：运行 `kb sync` 更新流程卡和索引。")
    return 1 if c["failed"] else 0


def fmt_stars(n: Any) -> str:
    """星标数：不到 1000 原样，否则一位小数加 k（整数时去掉 .0）；没有是“-”。"""
    if n is None:
        return "-"
    return str(n) if n < 1000 else f"{n / 1000:.1f}".removesuffix(".0") + "k"


def cmd_browse(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """kb repos（开源项目排行）和 kb links（网址逐条查找）。只读头部和书签行，不走索引；镜像客户端查本机副本。"""
    from . import browse
    q, private = " ".join(args.words).strip(), bool(getattr(args, "private", False))
    if args.cmd == "repos":
        params = {"q": q, "sort": args.sort, "category": args.category or "", "language": args.lang or "", "n": args.n}
    else:
        params = {"q": q, "domain": args.domain or "", "n": args.n}
    if store is None and via_hub(cfg, args):
        res = client.call(cfg, "GET", f"/v1/{args.cmd}", query={**params, "private": "1" if private else ""})
    else:
        if private and store is None:
            raise KBError("镜像里没有私密文档")
        res = (browse.repos if args.cmd == "repos" else browse.links)(cfg, store, **params, private=private)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if not res["items"]:
        print(("没有找到符合条件的开源项目。" if q or args.category or args.lang else "还没有收藏开源项目。") if args.cmd == "repos"
              else ("没有找到符合条件的网址。" if q or args.domain else "还没有收藏网址。"))
        return 0
    if args.cmd == "repos":
        for i, r in enumerate(res["items"], 1):
            flag = "  已归档" if r["archived"] else "  久未更新" if r["stale"] else ""
            print(f"{i:>3}  {fmt_stars(r['stars']):>6}  {r['repo'] or r['title']}  [{r['category']}]"
                  + (f"  最近提交 {r['pushed_at']}" if r["pushed_at"] else "") + flag + f"  {r['id']}")
        tail = f"共 {res['total']} 个项目" + (f"，星标数更新于 {res['refreshed_at']}" if res["refreshed_at"] else "")
    else:
        for r in res["items"]:
            print(f"{r['date'] or '          '}  {r['title']}  {r['url']}" + (f"  — {r['note']}" if r["note"] else ""))
        tail = f"共 {res['total']} 个网址"
    more = res["total"] - len(res["items"])
    print(tail + (f"，还有 {more} 个没列出（加 -n 看更多）" if more > 0 else "") + "。")
    return 0


def cmd_topics(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    rows = client.call(cfg, "GET", "/v1/topics")["topics"] if via_hub(cfg, args) else search.topics(cfg, store)
    print(f"{'分类':<18}{'篇数':>4}  说明")
    for t in rows:
        mark = "（仅本地模型处理）" if t.get("local_only") else ""
        print(f"{t['name']:<20}{t['count']:>4}  {t['description']}{mark}")
    if store is not None:
        repos = sum(1 for r in store.list("archived") if r["kind"] == "repo")
        if repos:
            print(f"\n其中 GitHub 项目 {repos} 个（查找时加 --type repo）。")
    return 0


def cmd_tags(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    from . import tags as T
    sub = args.tags_cmd or "list"
    show = lambda obj: print(json.dumps(obj, ensure_ascii=False, indent=2))      # noqa: E731
    if sub == "list":
        if store is None and via_hub(cfg, args):
            query = urllib.parse.urlencode({k: v for k, v in (("category", args.category or ""), ("limit", args.n)) if v})
            res = client.call(cfg, "GET", "/v1/tags?" + query)
        else:               # 中心机；或只有镜像的机器：照镜像清单里每篇的标签统计（T99，以前报错，教的 --hub 没配中心机时也不能用）
            res = T.listing(cfg, T.load_index(cfg, store, fresh=True), category=args.category or "", limit=args.n)
        if args.json:
            show(res)
        elif not res["tags"]:
            print("还没有标签。")
        else:
            for t in res["tags"]:
                print(f"{t['count']:>5}  {t['name']}")
            more = res["total"] - len(res["tags"])
            print(f"共 {res['total']} 个标签" + (f"，还有 {more} 个没列出（加 -n {res['total']} 看全部）" if more > 0 else "") + "。")
        return 0
    if sub == "check":
        res = T.check(cfg, T.load_index(cfg, store, fresh=True))
        T.record_check(store, res)                          # 记下这次体检的时间和数量：kb doctor 和后台概览用
        if args.json:
            show(res)
        else:
            print(T.format_check(res))
        return 0
    if sub == "merge":
        res = T.merge(cfg, store, args.sources, args.to, alias=not args.no_alias, dry_run=args.dry_run)
        print(res["message"])
        if res["aliases_added"]:
            print(f"记了 {res['aliases_added']} 条别名：以后入库时这些写法自动归成 {res['to']}。")
        if res["touched"] and not args.dry_run:
            print("查找马上按新的标签。" + _mirror_hint(cfg))
        return 0
    if sub == "remove":
        res = T.remove(cfg, store, args.names, dry_run=args.dry_run)
        print(res["message"])
        if res["touched"] and not args.dry_run:
            print("查找马上按新的标签。" + _mirror_hint(cfg))
        return 0
    res = T.alias(cfg, store, args.alias, args.tag)
    print(res["message"])
    return 0


def cmd_find(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    tags = search.split_tag_arg(args.tag)                 # --tag 可以写几次，也可以用逗号隔开（T46）
    tag_any, tag_not = search.split_tag_arg(args.tag_any), search.split_tag_arg(args.tag_not)   # T64：带任何一个、不带
    if not (args.query or "").strip() and not tags and not tag_any:
        raise KBError("只给了不带的标签，再给一个查询词或一个要带的标签" if tag_not else "给出查询词，或者用 --tag 指定标签")
    tag = tags[0] if len(tags) == 1 else (tags or None)   # 一个时照旧传字符串：旧的中心机也认
    kw = dict(category=args.category, source_type=args.type, trust=args.trust, n=args.n, deep=args.deep,
              private=args.private, tag=tag, store=store, tag_any=tag_any or None, tag_not=tag_not or None)
    if via_hub(cfg, args):
        res = client.find(cfg, args.query or "", category=args.category, type=args.type, trust=args.trust, n=args.n,
                          deep=args.deep, private=args.private, tag=tag, tag_any=tag_any, tag_not=tag_not)
    else:
        note = ""
        if cfg.mirror:
            from . import mirror
            note = mirror.maybe_pull(cfg)
            if note:
                cfg = Config(cfg.file)             # 分类表可能跟着更新了
        res = search.find(cfg, args.query or "", **kw)
        if note:
            print(note, file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False, indent=1) if args.json else search.format_results(res))
    return 0 if res["results"] else 2


def cmd_read(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    if via_hub(cfg, args):
        res = client.read(cfg, args.ref, args.raw, args.all, args.private)
    else:
        res = search.read(cfg, store, args.ref, raw=args.raw, whole=args.all, allow_private=args.private)
    if res.get("start", 0) > res.get("total", 0) > 0:         # kb read <ID>:99999：以前照样打一个“第 99999–56 行”的空壳（T88）
        raise KBError(f"这篇只有 {res['total']} 行，没有第 {res['start']} 行")
    print(json.dumps(res, ensure_ascii=False, indent=1) if args.json else search.format_read(res))
    return 0


def cmd_related(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """kb related <ID>：库里和这篇相关的文档，每篇带理由。镜像客户端查本机副本（没有“内容相近”这一种）。"""
    from . import related
    if store is None and via_hub(cfg, args):
        items = client.call(cfg, "GET", f"/v1/items/{args.ref}/related", query={"n": args.n, "private": "1" if args.private else "0"})["items"]
    else:
        if args.private and store is None:
            raise KBError("镜像里没有私密文档")
        items = related.related(cfg, store, args.ref, n=args.n, private=args.private)
    print(json.dumps({"items": items}, ensure_ascii=False, indent=2) if args.json else related.format_text(items))
    return 0


def cmd_review(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """kb review：这段时间存了什么、哪些待看还没看、三篇以前存的。在线客户端问中心机。"""
    from . import review
    if store is None:
        res = client.call(cfg, "GET", "/v1/review", query={"days": args.days, "private": int(bool(args.private))})
    else:
        res = review.review(cfg, store, days=args.days, private=args.private, pending=True)
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else review.format_text(res))
    if not args.json and not args.private and res.get("pending") is not None:
        print("（待处理里私密的不算；加 --private 一起数）")       # T99：不然“已拦下”和 kb status 对不上，看着像漏了
    return 0


def cmd_stats(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """查询统计：哪些词搜不到、哪些文档常被读、哪些没人碰。"""
    from . import stats
    res = stats.compute(cfg, store, days=args.days, top=args.top)
    print(json.dumps(res, ensure_ascii=False, indent=1) if args.json else stats.format_stats(res))
    return 0


def cmd_eval(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """检索评测：run（默认）| add | suggest | list。"""
    from . import evalset
    if args.action == "add":
        if len(args.rest) < 2:
            raise KBError('用法：kb eval add "问题" <文档ID> [更多ID]')
        item = evalset.add(cfg, store, args.rest[0], args.rest[1:], category=args.category or "")
        print(f"已加入评测集：{item['query']} → {'、'.join(item['expect'])}（共 {len(evalset.load(cfg))} 个问题）")
        return 0
    if args.action == "list":
        for q in evalset.load(cfg):
            print(f"{q['query']}  → {'、'.join(q['expect'])}" + (f"  [{q['category']}]" if q.get("category") else ""))
        print(f"共 {len(evalset.load(cfg))} 个问题，文件：{evalset.path_of(cfg)}")
        return 0
    if args.action == "suggest":
        rows = evalset.suggest(cfg, store, days=args.days)
        if not rows:
            print("查询日志里没有新的“查了之后读了”的组合。多用一阵再来，或用 kb eval add 手动加。")
            return 0
        for r in rows:
            print(f"  {r['times']} 次  {r['query']}  → {r['title']}（{r['expect'][0]}）")
        if not args.write:
            print(f"\n以上 {len(rows)} 条来自日志：查了这个问题，随后读了这篇文档。确认合适的话加 --write 全部写进评测集，"
                  "或用 kb eval add 挑着加。")
            return 0
        for r in rows:
            evalset.add(cfg, store, r["query"], r["expect"], category=r.get("category", ""))
        print(f"\n已写入 {len(rows)} 条，评测集现有 {len(evalset.load(cfg))} 个问题。")
        return 0
    if not shutil.which("qmd"):                 # 以前每个问题都“查询出错”，还把全 0 的结果记成“上次”（T88）
        raise KBError("找不到 qmd 命令，评测跑不了。先安装：npm install -g @tobilu/qmd")
    modes = ["keyword", "auto", "semantic"] + (["rerank"] if args.rerank else [])
    if args.mode:
        modes = [args.mode]
    rep_ = evalset.run(cfg, modes, n=args.n)
    prev = evalset.previous(cfg)
    print(json.dumps(rep_, ensure_ascii=False, indent=1) if args.json else evalset.format_report(rep_, prev, args.verbose))
    if not args.no_save:
        merged = {**rep_, "modes": {**((prev or {}).get("modes", {}) if (prev or {}).get("count") == rep_["count"] else {}),
                                    **rep_["modes"]}}
        evalset.last_file(cfg).write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
    floor = args.min_mrr
    if floor is not None:
        worst = min(m["mrr"] for m in rep_["modes"].values())
        if worst < floor:
            print(f"[未达标] MRR {worst:.3f} 低于要求的 {floor:g}", file=sys.stderr)
            return 1
    return 0


def cmd_mcp(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """MCP 入口：让支持 MCP 的 Agent 把知识库当成工具用（标准输入输出方式）。"""
    from . import mcp
    return mcp.serve_stdio(cfg, store, allow_private=args.allow_private)


def cmd_serve(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from . import server
    return server.serve(cfg, store, args.host or cfg["serve"]["host"], args.port or int(cfg["serve"]["port"]),
                        allow_internal_fetch=args.allow_internal_fetch, log_level=args.log_level or "")


def cmd_token(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    from . import server
    if args.action == "add":
        server.check_token_name(args.name)
        if any(t["name"] == args.name for t in store.token_list()):
            print(f"[错误] 已有名为 {args.name} 的令牌；先 kb token revoke {args.name}", file=sys.stderr)
            return 1
        tok, sha = server.new_token()
        store.token_add(args.name, sha, args.scope, args.allow_private)
        print(f"设备 {args.name} 的令牌（权限：{SCOPE_LABEL.get(args.scope, args.scope)}{'，可访问私密文档' if args.allow_private else ''}）：\n")
        print(f"  {tok}\n")
        print("它只显示这一次。在那台设备上放进环境变量 KB_TOKEN，不要写进 kb.toml 或提交到 Git。")
        return 0
    if args.action == "revoke":
        ok = store.token_revoke(args.name)
        print(f"已吊销 {args.name}") if ok else print(f"[错误] 没有名为 {args.name} 的令牌（kb token list 看有哪些）", file=sys.stderr)
        return 0 if ok else 1
    rows = store.token_list()
    if not rows:
        print("还没有令牌。")
    for t in rows:
        used = time.strftime("%Y-%m-%d %H:%M", time.localtime(t["last_used"])) if t["last_used"] else "从未使用"
        print(f"{t['name']:<20}{SCOPE_LABEL.get(t['scope'], t['scope'])}   {'私密 ' if t['allow_private'] else '     '}"
              f"创建于 {time.strftime('%Y-%m-%d', time.localtime(t['created_at']))}  最近使用 {used}")
    return 0


def remote_add(cfg: Config, args: argparse.Namespace) -> int:
    """客户端的 kb add：网址直接交给中心机；文件上传后由中心机处理（清单文件也在中心机上展开）。"""
    opts = {"category": args.category, "tags": args.tags, "private": args.private, "force": args.force,
            "dry_run": getattr(args, "dry_run", False), "no_llm": getattr(args, "no_llm", False),
            "trust": getattr(args, "trust", None)}
    opts = {k: v for k, v in opts.items() if v}
    urls = [s for s in args.sources if convert.is_url(s)]
    files: list[Path] = []
    for s in args.sources:
        if convert.is_url(s):
            continue
        if not s.strip():
            print("  来源是空的，跳过", file=sys.stderr)
            continue
        p = Path(s).expanduser()
        if p.is_dir():
            files += [f for f in sorted(p.rglob("*")) if f.is_file()
                      and not any(x.startswith(".") or x in SKIP_DIRS for x in f.relative_to(p).parts)
                      and (f.suffix.lower() in convert.EXT_KIND or f.suffix.lower() in linklist.LIST_EXT)]
        elif p.is_file():
            files.append(p)
        else:
            print(f"  找不到：{s}", file=sys.stderr)
    total: dict[str, int] = {}

    def show(res: dict) -> None:
        for r in res["results"]:
            st = r["status"]
            total[st] = total.get(st, 0) + 1
            tail = r.get("error") or "；".join(r.get("reasons") or [])
            print(f"  {LABEL.get(st, st)} {r.get('title') or r.get('source')}" + (f"（{tail}）" if tail else ""))

    if not urls and not files:                  # 和中心机上一样：什么都没交上去算失败（T88）
        print("没有可处理的来源。")
        return 1
    if urls:
        show(client.add_url(cfg, urls, opts))
    cap: list[int] = []
    for f in files:
        if f.suffix.lower() not in convert.EXT_KIND and f.suffix.lower() not in linklist.LIST_EXT:
            print(f"  跳过不支持的文件：{f}", file=sys.stderr)      # 和本机一样说，不上传一遍再被拒
            continue
        print(f"上传 {f.name}")
        try:
            size = f.stat().st_size
            if size > 1024 * 1024 and not cap:      # 大文件先问一声上限：超了的传到一半才被断开，白费时间
                cap.append(int(client.call(cfg, "GET", "/v1/me").get("max_upload_mb") or 0))
            if cap and cap[0] and size > cap[0] * 1024 * 1024:
                raise KBError(f"文件 {size / 1048576:.0f} MB，超过中心机的上传上限 {cap[0]} MB", 413)
            show(client.add_file(cfg, f, opts))
        except OSError as e:
            show({"results": [{"status": "failed", "source": f.name, "error": f"读不了：{e}"}]})
        except KBError as e:
            if e.code in (401, 403, 502, 503):      # 令牌不对、连不上：后面的也一样，整批停下
                raise
            show({"results": [{"status": "failed", "source": f.name, "error": str(e)}]})   # 一个不行不耽误别的（T98）
    print(summary(total))
    return 1 if total.get("failed") else 0


def remote_status(cfg: Config, args: argparse.Namespace) -> int:
    res = client.call(cfg, "GET", "/v1/status")
    print("入库状态：" + " | ".join(f"{LABEL.get(k, k)} {v}" for k, v in res["counts"].items()))
    rows = res["pending"]
    want = getattr(args, "status", None)
    if want == "archived":                     # 中心机只给待处理的；不悄悄忽略这个参数（T98）
        raise KBError("在线客户端只列待处理的；看已入库的用 kb recent，或在中心机上运行 kb status --status archived")
    if want in ("gone", "rejected", "removed"):
        raise KBError(f"在线客户端只列待处理的；看 {LABEL.get(want, want)} 的要在中心机上运行 kb status --status {want}")
    if want:
        rows = [r for r in rows if r["status"] == want]
    if getattr(args, "limit", None):
        rows = rows[:int(args.limit)]
    for r in rows:
        print(f"  {r['id']}  {LABEL.get(r['status'], r['status'])}  {r.get('title') or r.get('source_key')}")
        if r.get("reasons") or r.get("error"):
            print(f"              {r.get('reasons') or (r.get('error') or '').removeprefix(usage.QUOTA_PREFIX)}")
    if res.get("llm"):
        print(usage.status_line(res["llm"]))
    return 0


def cmd_sync(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """生成流程卡并更新 QMD 索引。私密文档只交给本地模型。"""
    ext, local = cfg.llm("external"), cfg.llm("local")
    # 用随 kb 安装的那份脚本，这样升级 kb 之后它也跟着更新；找不到时才用知识库目录里的旧副本
    tool = Path(__file__).resolve().parent / "templates" / "tools" / "enrich_md_for_rag.py"
    if not tool.is_file():
        tool = cfg.root / "tools" / "enrich_md_for_rag.py"
    cmd = [sys.executable, str(tool),
           "--input-dir", str(cfg.path("library")), "--output-dir", str(cfg.path("ready")),
           "--private-output-dir", str(cfg.path("ready_private")), "--prune"]
    try:                                       # 清单索引页里后来标成私密、删掉的条目先遮掉，再生成检索文件
        from .manage import scrub_collections
        scrub_collections(cfg, store)
    except Exception as e:
        print(f"[注意] 清单索引页没有检查成：{e}", file=sys.stderr)
    local_dirs = [n for n in cfg.categories if cfg.local_only(n) and "," not in n]
    if local_dirs:                             # 这些目录里没写 privacy 的文档（手放进来的）也按私密处理（T91）
        cmd += ["--local-only-dirs", ",".join(local_dirs)]
    env = dict(os.environ)
    if ext:
        cmd += ["--base-url", ext["base_url"], "--model", ext["model"]]
        env["OPENAI_API_KEY"] = ext["api_key"] or "EMPTY"         # 走环境变量：密钥不出现在进程列表里
    pkg_parent = str(Path(__file__).resolve().parent.parent)        # 脚本要 import kb：保证子进程找得到这一份
    env["PYTHONPATH"] = pkg_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    if local:
        env["KB_LOCAL_LLM_JSON"] = json.dumps(local, ensure_ascii=False)   # 走环境变量：不出现在进程列表里
        env["KB_LOCAL_MODEL"] = local["model"]
    if not ext and not local:
        print("[错误] kb.toml 里没有可用的模型配置", file=sys.stderr)
        return 1
    from .llm import key_missing, no_key_where
    no_key = bool(ext) and key_missing(ext)    # 公网接口却没有密钥：一个字也不发（入库那边 T73 就是这样，这里以前照发，换回一个英文的 401）
    if no_key:
        print(f"没有外部模型的密钥（{no_key_where(ext.get('api_key_env') or '')}）：这次不生成新的流程卡，内容没有发给任何接口；已有的照常。"
              "在启动 kb 的环境里设好密钥后再运行 kb sync。")
    left = 0 if no_key else usage.remaining(cfg, store) if ext else None
    if left is not None:                       # 设了每日上限：流程卡工具最多再调用这么多次外部模型
        cmd += ["--max-calls", str(left)]
        if left == 0 and not no_key:
            print(f"今天的外部模型调用次数用完了（上限 {usage.limit(cfg)} 次）：这次不生成新的流程卡，已有的照常。明天再运行 kb sync。")
    report = cfg.path("state").parent / f"enrich-report-{os.getpid()}.json"
    cmd += ["--report", str(report)]
    rc = _step(cmd, "生成流程卡", SYNC_TIMEOUT, env=env)
    try:                                       # 流程卡工具是另一个进程：它在报告里写了调用次数，这里记到当天
        used = json.loads(report.read_text(encoding="utf-8")).get("llm") or {}
        for route in usage.ROUTES:
            u = used.get(route) or {}
            usage.record(store, route, u, calls=int(u.get("calls") or 0))
    except (OSError, ValueError):
        pass
    finally:
        report.unlink(missing_ok=True)
    if not shutil.which("qmd"):
        print("未找到 qmd 命令，跳过索引更新。先安装 QMD（npm install -g @tobilu/qmd），再运行一次 kb sync。")
        rc = rc or 1
    else:
        for step in (["qmd", "update"], ["qmd", "embed"]):
            rc = _step(step, "更新索引" if step[1] == "update" else "生成向量", SYNC_TIMEOUT, cwd=cfg.root, env=search.qmd_env(cfg.root)) or rc     # 在知识库目录下运行，项目内的索引才会被用到
    store.meta_set("last_sync", json.dumps({"at": time.time(), "rc": rc}))
    from .manage import cleanup
    cleanup(cfg, store)
    if cfg["git"].get("remote") and cfg["git"].get("auto_push", True):
        from . import mirror
        try:                                       # 发布失败（比如断网）不算同步失败：下次同步会补推
            print(mirror.publish(cfg, store)["message"])
        except KBError as e:
            print(f"[注意] 镜像没有发布成功：{e}", file=sys.stderr)
    return rc


def cmd_publish(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """中心机：把普通文档导出到 Git 镜像仓库并推送。"""
    from . import mirror
    res = mirror.publish(cfg, store, push=not args.no_push)
    print(res["message"])
    if args.no_push:
        print(f"没有推送。仓库在 {mirror.repo_dir(cfg)}，可以先检查导出的内容。")
    return 0


def cmd_pull(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """客户端：拉取 Git 镜像并更新本机索引。"""
    from . import mirror
    if not cfg.mirror:
        raise KBError("这台机器没有配置镜像。用 kb init --mirror <仓库地址> <目录> 设置")      # 和 mirror.pull 里的是同一句
    res = mirror.pull(cfg, embed=False if args.no_embed else None)
    print(res["message"])
    return 0


def cmd_daemon(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """常驻 QMD：不运行 kb serve 的机器上，手动让 QMD 留在后台，加快语义检索。"""
    from . import qmdd
    if args.action == "start":
        try:
            st = qmdd.start(cfg)
        except RuntimeError as e:
            raise KBError(str(e)) from None
        print(f"常驻 QMD 已在后台运行（127.0.0.1:{st['port']}，进程号 {st['pid']}）。停止：kb daemon stop")
        if cfg["qmd"].get("rerank", "auto") == "auto" and not qmdd.rerank_measured(cfg):
            print("正在加载模型并测一次重排序的速度（只在第一次做，没有显卡时要等半分钟左右）……")
        qmdd.warm(cfg)
        m = qmdd.rerank_measured(cfg)
        if m and cfg["qmd"].get("rerank", "auto") == "auto":
            print(f"重排序实测每次约 {m['seconds']} 秒：" + ("已自动启用。" if qmdd.use_rerank(cfg) else "太慢，自动停用。"))
        return 0
    if args.action == "stop":
        print("已停止。" if qmdd.stop(cfg) else "没有在运行。")
        return 0
    st = qmdd.info(cfg)
    if not st:
        print("没有在运行。kb find --deep 会用命令行方式（每次重新加载模型）。")
        return 1
    mins = (time.time() - st.get("started", time.time())) / 60
    print(f"运行中：127.0.0.1:{st['port']}，进程号 {st['pid']}，已运行 {mins:.0f} 分钟。")
    return 0


def cmd_backup(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """把文档、原件、状态库和配置打成一个压缩包。服务运行中也可以做。"""
    from . import backup
    def report(checked: dict[str, Any]) -> int:
        for p in checked["problems"]:
            print(f"  [问题] {p}")
        if not checked["ok"]:
            print("这份备份不能放心用来恢复。换一份别的备份。" if args.verify else
                  "这份备份可能恢复不出完整的库。压缩包没有删，留着供检查；修好原因后重新备份一次。")
        print(backup.verify_message(checked))             # 最后一行：已验证：N 个文件，M 篇文档 / 验证没过：K 个问题
        return 0 if checked["ok"] else 1

    if args.vault and not args.verify:
        raise KBError("--vault 要和 --verify <文件> 一起用：kb backup --verify <文件> --vault")
    if args.verify:                                        # 只验证一个已有的包，不做备份
        checked = backup.verify(args.verify)
        if args.vault and checked["checked"]["vault_items"] == 0:
            print("这份备份里保险箱是空的，没有可以解开的内容。")
        elif args.vault:
            # 主密码只从终端读，不回显；不接受参数和环境变量。解出的明文只在内存里，不打印
            import getpass
            from . import vault
            vault._nacl()                                  # 没装 PyNaCl：先说怎么装，不先问密码
            opened = backup.verify_vault(args.verify, getpass.getpass("保险箱的主密码（不显示）："))
            checked["checked"]["vault_opened"] = opened["opened"]
            checked["problems"] += [p for p in opened["problems"] if p not in checked["problems"]]
            checked["ok"] = checked["ok"] and opened["ok"]
            if opened["ok"]:
                print(f"保险箱：{opened['opened']} 条都能用这个主密码解开。")
        return report(checked)
    res = backup.create(cfg, store, out=str(Path(args.out).expanduser().absolute()) if args.out else None,   # --out 按当前目录算，和 --verify 一样（T88）
                         with_sources=not args.no_sources, keep=args.keep, check=not args.no_verify)
    print(res["summary"])
    print("备份里有私密文档和访问令牌的哈希，请按私密资料保管；最好再复制一份到另一块盘或另一台机器。")
    return report(res["check"]) if res.get("check") else 0


def cmd_restore(args: argparse.Namespace) -> int:
    """从备份恢复到一个目录，然后重建索引。"""
    from . import backup
    import contextlib
    import shlex
    target = Path(args.dir).expanduser().resolve()
    with contextlib.ExitStack() as held:
        if args.force and (target / "kb.toml").is_file():      # 盖掉一个现有的库：和它上面开着的 kb serve、别的命令错开
            try:
                held.enter_context(write_lock(Config(target / "kb.toml"), "kb restore", wait=30, notice=True))
            except ConfigError:
                pass                                           # 那边的 kb.toml 读不了、没有分类：反正要被换掉
        res = backup.restore(args.file, args.dir, force=args.force)
    root, m = Path(res["root"]), res["manifest"]
    here = shlex.quote(str(root))                              # 目录名里有空格时，照抄下面的命令也能用
    print(f"已恢复 {res['files']} 个文件到 {root}（备份时间 {m.get('created_text', '?')}，"
          f"已入库 {m.get('counts', {}).get('archived', 0)} 篇" + ("" if m.get("with_sources", True) else "，不含原件") + "）")
    if args.no_index:
        print(f"没有重建索引。之后运行：cd {here} && kb init . && kb sync")
        return 0
    if not shutil.which("qmd"):
        print(f"这台机器没有安装 qmd，索引没有重建。装好后运行：cd {here} && kb init . && kb sync")
        return 0
    from . import initkb
    initkb.run(argparse.Namespace(dir=str(root), mirror=None, client=None, local_model=None, local_url="",
                                  admin_token=None, no_qmd=False, quiet=True))
    print("重建索引（流程卡在备份里，不用重新调用模型；生成向量可能要几分钟）……")
    rc = 0
    for step in (["qmd", "update"], ["qmd", "embed"]):
        rc = _step(step, "重建索引", SYNC_TIMEOUT, cwd=root, env=search.qmd_env(root), capture_output=True) or rc
    print("索引已重建。" if rc == 0 else "[注意] 索引重建有步骤失败，进入目录后运行 kb sync 查看原因。")
    print(f"接下来：cd {here} && kb doctor；密钥在环境变量里，不在备份里，换了机器要重新设置。")
    return rc


def cmd_init(args: argparse.Namespace) -> int:
    from . import initkb
    return initkb.run(args)


def cmd_doctor(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    if args.fix:                           # T67：只收紧权限、换掉旧写法的拦下原因，不做别的检查
        from . import fix
        return fix.run(cfg, None if cfg.remote or cfg.mirror else store)
    from . import doctor
    return doctor.run(cfg, quick=args.quick, external=args.external, layers=args.layers)


def _quick_done(cfg: Config, res: dict[str, Any], memo: bool = False) -> int:
    for r in res.get("results", []):
        extra = "；".join(r.get("reasons") or [])
        print(f"{LABEL.get(r['status'], r['status'])}  {r.get('title') or ''}  （{r.get('id')}）" + (f"  {extra}" if extra else ""))
    if not cfg.remote and any(r["status"] == "archived" for r in res.get("results", [])):
        # 备忘默认不进 kb find 的结果：照旧说“可以搜到”的话，人去搜是搜不到的（T99）
        print("运行 kb sync 之后用 kb find <词> --type memo 能找到；kb recent 现在就看得到（kb serve 在运行时会自动同步）。" if memo
              else "运行 kb sync 之后可以搜到（kb serve 在运行时会自动同步）。")
    return 0


def cmd_memo(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """原样存一小段文字，不调用模型。"""
    text = sys.stdin.read() if args.text == ["-"] or not args.text else " ".join(args.text)
    tags = [t.strip() for t in re.split(r"[,，]", args.tags or "") if t.strip()]
    if cfg.remote:
        from . import client
        return _quick_done(cfg, client.call(cfg, "POST", "/v1/add", {"memo": text, "tags": tags, "later": args.later}), memo=True)
    from . import quick
    return _quick_done(cfg, {"results": [quick.save_memo(cfg, store, text, tags, later=args.later)]}, memo=True)


def cmd_link(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """只收藏网址本身（书签）：网址、每行一个网址的文本文件，或浏览器导出的书签文件。"""
    from . import quick
    from . import tags as tags_mod
    links: list = []
    found: list[tuple[str, list[str]]] = []          # 从网址旁边的文字里认出的标签，存完打印出来（04 的 7.3，T55）
    extra = [t.strip() for t in re.split(r"[,，]", args.tags or "") if t.strip()]
    for s in args.sources:
        if convert.is_url(s) and not re.search(r"\s", s.strip()):       # 网址后面跟着字的（"https://… 评测 rag"）是一段文字，往下走
            links.append(quick.Link(url=s.strip(), note=args.note or ""))
        elif Path(s).expanduser().is_file():
            links += quick.links_from_file(Path(s).expanduser(), args.topic or "")
        elif quick.links_from_text(s):              # 一段带网址的文字：前后的短词当标签（04 的 7.3）
            got = quick.links_from_text(s, smart=True, exact=tags_mod.case_sensitive(cfg))
            links += got
            found += [(ln.url, list(ln.tags)) for ln in got if ln.tags]
        else:
            raise KBError(f"既不是网址也不是文件：{s}")
    for ln in links:
        ln.tags = ln.tags + [t for t in extra if t not in ln.tags]
    if cfg.remote:
        from . import client
        res = client.call(cfg, "POST", "/v1/add", {"bookmark": True, "topic": args.topic or "", "describe": bool(args.describe), "links": [
            {"url": ln.url, "title": ln.title, "note": ln.note, "tags": ln.tags} for ln in links]}) if not any(ln.topic for ln in links) else None
        if res is None:
            raise KBError("带文件夹的书签文件请在中心机上导入，或在网页上用 /导入")
        notes = ["简介和标签由中心机在后台补写。"] if res.get("job") else []
    else:
        res = quick.save_links(cfg, store, links, args.topic or "", fetch_titles=True)
        notes = []
        todo = quick.describe_jobs(res.pop("new", [])) if args.describe else []
        if todo and not quick.can_describe(cfg):
            notes.append("没有配置模型，没有生成简介。")
        elif todo:                                  # 命令行没有常驻进程：存完当场写
            for x in todo:
                r = quick.enrich_link(cfg, store, x)["results"][0]
                got = "；".join(filter(None, [r["summary"], "标签：" + "、".join(r["tags"]) if r["tags"] else ""]))
                notes.append(f"  {x['title'] or x['url']}：{got or '没有生成简介（' + '；'.join(r['reasons']) + '）'}")
    print(f"新增 {res['added']} 条，{res['duplicate']} 条已经有了，共 {res['topics']} 个主题。")
    for url, tags in found:
        print(f"从文字里认出的标签：{'、'.join(tags)}（{url}）")
    for line in notes:
        print(line)
    return _quick_done(cfg, res)


def cmd_recent(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """最近添加的内容；--later 列出待看队列；--done <id> 把一条标为已读。"""
    if args.done:
        if cfg.remote:
            from . import client
            print(client.call(cfg, "POST", f"/v1/items/{args.done}/edit", {"later": "done"}).get("message", "已处理"))
        else:
            r = store.get(args.done)
            if not r:
                raise KBError(f"没有 {args.done}")
            store.set_later(r["id"], 2)
            print("已标为已读")
        return 0
    if cfg.remote:
        from . import client
        q = f"?n={args.n}&days={args.days or ''}&type={args.type or ''}&later={'1' if args.later else ''}"
        rows = client.call(cfg, "GET", "/v1/recent" + q)["items"]
    else:
        since = time.time() - args.days * 86400 if args.days else 0
        rows = [dict(r) for r in sorted(store.list(), key=lambda r: r["added_at"], reverse=not args.later)
                if r["status"] != "removed" and r["added_at"] >= since and (not args.type or r["kind"] == args.type)
                and (not args.later or r["later"] == 1)][:args.n]
    if not rows:
        print("待看队列是空的。" if args.later else "没有内容。")
    for r in rows:
        print(f"{time.strftime('%m-%d %H:%M', time.localtime(r['added_at']))}  {r['id']}  {LABEL.get(r['status'], r['status'])}  "
              f"{r['kind']}  {r['title'] or r.get('source') or ''}")
    return 0


SYNC_TIMEOUT = 6 * 3600       # 同步里每一步最长跑这么久：卡死的子进程不能一直占着写入锁（T90）


def _step(cmd: list[str], what: str, timeout: int, **kw: Any) -> int:
    """跑同步的一步，返回退出码。超时就杀掉，说一句话，算失败。"""
    try:
        return subprocess.run(cmd, timeout=timeout, **kw).returncode
    except subprocess.TimeoutExpired:
        print(f"[错误] {what}跑了 {timeout // 3600} 小时还没完，已经停掉。再运行一次 kb sync 会从没做完的地方接着做。", file=sys.stderr)
        return 1


def cmd_vault(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """保险箱：加密和解密都在这台机器上做，中心机只存密文。"""
    import getpass
    from . import vault
    if cfg.remote:
        from . import client
        api = lambda method, path, body=None: client.call(cfg, method, "/v1/vault" + path, body)
    else:
        def api(method: str, path: str, body: dict | None = None) -> dict:
            parts = [p for p in path.split("?")[0].split("/") if p]
            if not parts:
                return vault.status(store, cfg, full=True)
            if parts[0] in ("init", "rekey"):
                return (vault.init if parts[0] == "init" else vault.rekey)(store, body or {})
            vid = parts[1] if len(parts) > 1 else ""
            if method == "GET":
                return vault.get(store, vid) if vid else {"items": vault.items(store, urllib.parse.unquote(path.partition("q=")[2]))}
            return vault.delete(store, vid) if method == "DELETE" else vault.put(store, body or {}, vid)

    def secret(prompt: str, env: str = "KB_VAULT_PASSWORD") -> str:
        return os.environ.get(env) or getpass.getpass(prompt)

    def new_password() -> str:
        pw = secret("新的主密码（至少 8 位，不回显）：", "KB_VAULT_NEW_PASSWORD")
        vault.check_password(pw)
        if not os.environ.get("KB_VAULT_NEW_PASSWORD") and getpass.getpass("再输一遍：") != pw:
            raise KBError("两次输入不一样")
        return pw

    # 客户端在本机记下保险箱的公钥（T60）：没解锁时存入只用公钥，公钥又来自中心机，记下来才发现得了被换。
    # 中心机本机直接读状态库，没有要防的“中心机”，不记。
    pins = cfg.root / ".kb" / "vault-pins.json" if cfg.remote else None

    def pinned() -> str:
        try:
            data = json.loads(pins.read_text(encoding="utf-8")) if pins and pins.is_file() else {}
        except (OSError, ValueError):
            return ""
        return str(data.get(cfg.remote) or "") if isinstance(data, dict) else ""

    def pin(pk: str) -> None:
        if not pins:
            return
        try:
            data = json.loads(pins.read_text(encoding="utf-8")) if pins.is_file() else {}
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        if data.get(cfg.remote) == pk:
            return
        data[cfg.remote] = pk
        private_file(private_dir(pins.parent) / pins.name)
        pins.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def trust(st: dict, keys: dict) -> dict:
        """解锁之后：私钥算出的公钥和中心机给的两处比对，再记下它。"""
        mine = vault.pubkey_of(keys)
        if mine != st["record"].get("pubkey") or mine != st.get("pubkey"):
            print("[警告] 中心机上保存的公钥和你的私钥对不上，可能被人换过。之后从网页存入的内容可能是用别人的公钥加密的。", file=sys.stderr)
        old = pinned()
        if old and old != mine:
            print("[警告] 这台机器以前记下的公钥和你的私钥对不上：以前没解锁时从这里存入的内容可能解不开。", file=sys.stderr)
        pin(mine)
        return keys

    def unlocked(st: dict) -> dict:
        return trust(st, vault.unlock(st["record"], secret("主密码（不回显）：")))

    def show_code(code: str) -> None:
        print(f"\n恢复码（只显示这一次，抄在纸上或存进别的密码管理器）：\n\n    {code}\n\n"
              "忘了主密码时用它重设（kb vault recover）。主密码和恢复码都丢了，内容就永远解不开了，没有后门。")

    act = args.action
    st = api("GET", "?keys=1")
    if act == "status":
        if not st["exists"]:
            print("还没有保险箱。运行 kb vault init 设一个主密码。")
        else:
            print(f"保险箱里有 {st['count']} 条。建于 {time.strftime('%Y-%m-%d', time.localtime(st['created_at']))}；"
                  f"网页里解锁：{'允许' if st['web_unlock'] else '不允许（只在扩展和命令行里解锁）'}")
            line, old = f"公钥指纹 {vault.fingerprint(st['pubkey'])}", pinned()
            if pins:
                line += ("。这台机器还没记下公钥（第一次存入或解锁时记下）" if not old else "，和这台机器记下的一致" if old == st["pubkey"]
                         else "。[警告] 和这台机器记下的不一样，可能被人换过；解锁一次（比如 kb vault show <id>）会核对")
            print(line)
        return 0
    if act == "init":
        if st["exists"]:
            raise KBError("保险箱已经建好了。要换主密码用 kb vault passwd")
        rec, code, _ = vault.create(new_password())
        api("POST", "/init", rec)
        pin(rec["pubkey"])
        print("保险箱已建好。")
        show_code(code)
        return 0
    if not st["exists"]:
        raise KBError("还没有保险箱。运行 kb vault init 设一个主密码")
    if act == "list":
        rows = api("GET", "/items?q=" + urllib.parse.quote(" ".join(args.args)))["items"]
        if not rows:
            print("没有找到。" if args.args else "保险箱是空的。")
        for r in rows:
            print(f"{r['id']}  {time.strftime('%Y-%m-%d', time.localtime(r['updated_at']))}  {r['label']}")
    elif act == "add":
        if not args.args:
            raise KBError("用法：kb vault add <名称> [内容 | -]；不写内容会提示输入（不回显），- 表示从标准输入读")
        label, rest = args.args[0], args.args[1:]
        text = sys.stdin.read() if rest == ["-"] else " ".join(rest) if rest else getpass.getpass("内容（不回显，一行）：")
        if rest and rest != ["-"]:
            print("[提示] 内容写在命令行里会留在 shell 的历史记录里。下次只写名称，按提示输入（不回显），或用 - 从标准输入读。", file=sys.stderr)
        if not text.strip():
            raise KBError("内容是空的")
        # 不用输主密码：只用公钥加密。公钥来自中心机，所以和本机记下的比一下；对不上就解锁，改用自己的密钥加密
        vid, old = vault.new_id(), pinned()
        if old and old != st["pubkey"]:
            print("[警告] 中心机给的公钥和这台机器记下的不一样，可能被人换过。输入主密码解锁后再存：用你自己的密钥加密，不用中心机给的公钥。",
                  file=sys.stderr)
            body = vault.encrypt(unlocked(st), vid, text.rstrip("\n"))
        else:
            if not old:
                pin(st["pubkey"])                 # 第一次在这台机器上用：记下中心机现在给的
            body = vault.seal(st["pubkey"], vid, text.rstrip("\n"))
        res = api("POST", "/items", {**body, "label": label})
        print(f"{res['message']}：{res['id']}  {res['label']}")
    elif act == "show":
        if len(args.args) != 1:
            raise KBError("用法：kb vault show <id>（id 用 kb vault list 查）")
        item = api("GET", "/items/" + args.args[0])
        print(vault.decrypt(unlocked(st), item))
    elif act == "rm":
        if not args.args:
            raise KBError("用法：kb vault rm <id> [更多 id]（id 在 kb vault list 里）")
        for vid in args.args:
            print(api("DELETE", "/items/" + vid)["message"], vid)
    elif act == "passwd":
        keys = unlocked(st)
        api("POST", "/rekey", vault.rewrap(keys, new_password()))
        print("主密码已修改。恢复码没有变。")
    elif act == "recover":
        keys = trust(st, vault.unlock(st["record"], recovery=secret("恢复码：", "KB_VAULT_RECOVERY")))
        rc = vault.new_recovery(keys)
        api("POST", "/rekey", {**vault.rewrap(keys, new_password()), "rc_kdf": rc["rc_kdf"], "wrapped_ak_rc": rc["wrapped_ak_rc"]})
        print("主密码已重设，旧的恢复码作废。")
        show_code(rc["recovery"])
    elif act == "recovery":
        rc = vault.new_recovery(unlocked(st))
        api("POST", "/rekey", {k: rc[k] for k in ("auth", "rc_kdf", "wrapped_ak_rc")})
        print("已换新的恢复码，旧的作废。")
        show_code(rc["recovery"])
    return 0


def cmd_remind(cfg: Config, store: Store | None, args: argparse.Namespace) -> int:
    """提醒：kb remind "明天 9 点 给服务器续费"；不带内容时列出未完成的。"""
    from . import remind
    text = " ".join(args.text).strip()
    off = int(-datetime.now().astimezone().utcoffset().total_seconds() // 60)
    if args.done and args.delete:
        raise KBError("--done 和 --delete 一次只能用一个")
    rid = args.done or args.delete
    if cfg.remote:
        from . import client
        if rid:
            res = client.call(cfg, "POST", f"/v1/reminders/{rid}", {"action": "done" if args.done else "delete", "tz_offset": off})    # 带上时区：重复提醒的下一次按这台机器的日子算
        elif text:
            res = client.call(cfg, "POST", "/v1/reminders", {"text": text, "tz_offset": off})
        else:
            rows = client.call(cfg, "GET", f"/v1/reminders?which={'all' if args.all else 'todo'}")["reminders"]
    elif rid:
        res = remind.act(store, rid, "done" if args.done else "delete")
    elif text:
        res = {**remind.create(store, text), "message": "已设好提醒"}
    else:
        rows = remind.listing(store, "all" if args.all else "todo")
    if rid or text:
        print(res.get("message", "好了") + (f"：{remind.fmt(res['due_at'])}  {res['text']}"
              + (f"（{res['recur_label']}）" if res.get("recur") else "") if text and not rid else ""))
        return 0
    if not rows:
        print("没有未完成的提醒。")
    for r in rows:
        mark = "已完成" if r["status"] == "done" else "已到期" if r["overdue"] else "      "
        print(f"{r['id']}  {remind.fmt(r['due_at'])}  {mark}  {r['text']}" + (f"（{r['recur_label']}）" if r["recur"] else ""))
    return 0


def cmd_retry(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """重新处理停在“私密未处理”或“失败”的来源。本地模型当时没开、现在开了，用它补上。"""
    from . import tags as tagmod
    want = ("blocked_private", "failed") if args.all else ("blocked_private",)
    jobs = []
    for r in store.list():
        if r["status"] not in want:
            continue
        key = r["source_key"]
        src = key[5:] if key.startswith("file:") else key
        if key.startswith("file:") and not Path(src).is_file():
            print(f"  跳过 {r['id']}：文件已不在 {src}", file=sys.stderr)
            continue
        jobs.append((src, Options(private=tagmod.private_doc(cfg, store, row=r), force=True)))
    if not jobs:
        print("没有需要重试的来源。")
        return 0
    print(f"重试 {len(jobs)} 个来源：")
    stats = run_batch(cfg, store, jobs, 1)
    return 1 if stats.get("failed") or stats.get("blocked_private") else 0


def cmd_refresh(cfg: Config, store: Store, args: argparse.Namespace) -> int:
    """--type repo：更新 GitHub 项目的星标数、最近提交时间和归档状态。只改文档头部，不重新抓 README（--full 时重抓）。
    --type web：检查已入库的网页有没有更新、原链接是否还在（见 refresh.py）。"""
    kind = getattr(args, "type", "repo")
    if kind == "all":
        rc = cmd_refresh(cfg, store, argparse.Namespace(**{**vars(args), "type": "repo"}))
        return cmd_refresh(cfg, store, argparse.Namespace(**{**vars(args), "type": "web"})) or rc
    if kind == "web":
        from . import refresh
        stats = refresh.run(cfg, store, getattr(args, "older_than", None), getattr(args, "limit", None))
        if stats["updated"]:                                 # 内容变了，重新入库过
            print("下一步：运行 `kb sync` 更新流程卡和索引。")
        elif stats["touched"]:                               # 只是失效标记：查找从头部现取（T37）
            print("失效标记的变化，查找结果里马上就有。" + _mirror_hint(cfg))
        args.touched = stats["touched"]
        return 1 if stats["failed"] and not (stats["checked"] - stats["failed"]) else 0
    rows = [r for r in store.list() if r["kind"] == "repo" and r["status"] in ("archived", "review", "gone") and r["doc_path"]]   # 已失效的也查：仓库回来了就改回去（T91）
    if not rows:
        print("库里没有 GitHub 项目。")
        return 0
    changed = failed = 0
    card = bool(args.full)                                   # 有没有改到检索文件里的字段（语言、许可证）
    attention: list[str] = []
    for i, r in enumerate(rows, start=1):
        path = cfg.root / r["doc_path"]
        parsed = github.parse_repo_url(r["source_key"])
        if not path.is_file() or not parsed:
            continue
        if args.full:
            head = read_frontmatter(path)[0]         # 沿用你改过的分类和标题（T91；以前交回给模型重定，文档可能换目录、掉回待确认）
            res = process_source(cfg, store, r["source_key"], Options(
                force=True, category=r["category"] if r["status"] != "review" else None, title=str(head.get("title") or "")))
            print(f"  [{i}/{len(rows)}] {LABEL.get(res['status'], res['status'])} {r['title']}")
            changed += res["status"] in ("archived", "review")
            continue
        try:
            with outside_lock():                 # 问 GitHub 时不拿着写入锁：一个仓库拿一次，只在改文件时拿（T80）
                f = github.repo_facts(cfg["github"], cfg["fetch"], parsed[0], parsed[1], cfg["pipeline"]["stale_days"])
        except fetch.FetchGone as e:
            if not path.is_file():
                continue
            if r["status"] == "archived":        # 待确认的草稿不改状态：改成“已失效”之后哪边都看不到它，也确认不了（T91）
                store.patch(r["id"], status="gone", error=str(e))
            update_frontmatter(path, {"gone": True, **({"status": "deprecated"} if r["status"] != "review" else {})})
            attention.append(f"{r['title']}：仓库已不存在")
            continue
        except Exception as e:
            failed += 1
            print(f"  [{i}/{len(rows)}] 失败 {r['title']}: {e}", file=sys.stderr)
            if isinstance(e, fetch.FetchBlocked):
                break                      # 接口次数用完，后面的也不会成功
            continue
        if not path.is_file():                   # 让出锁的那一会儿被删了、挪走了
            continue
        if r["status"] == "gone":                # 上次查不到的仓库又能访问了
            store.patch(r["id"], status="archived", error=None)
            update_frontmatter(path, {"status": "active", "gone": None})
            attention.append(f"{r['title']}：仓库又能访问了，已改回“已入库”")
            changed += 1
        old, _ = read_frontmatter(path)
        new = {k: f[k] for k in ("stars", "pushed_at", "archived", "stale", "language", "license")}
        if any(old.get(k) != v for k, v in new.items() if k != "stars") or old.get("stars") != f["stars"]:
            update_frontmatter(path, {**new, "refreshed_at": f["refreshed_at"]})
            changed += 1
            card = card or any((old.get(k) or "") != (f[k] or "") for k in ("language", "license"))
        if f["archived"] and not old.get("archived"):
            attention.append(f"{r['title']}：已被作者归档，不再维护")
        elif f["stale"] and not old.get("stale"):
            attention.append(f"{r['title']}：超过一年没有更新（最近提交 {f['pushed_at']}）")
    print(f"检查 {len(rows)} 个项目：有变化 {changed} | 失败 {failed}")
    for line in attention:
        print(f"  注意 {line}")
    if changed and card:
        print("下一步：运行 `kb sync` 更新流程卡和索引。")
    elif changed:                                            # 星标数、最近提交这些从头部现取（T37）
        print("星标数、最近提交这些，查找结果里马上就是新的。" + _mirror_hint(cfg))
    return 1 if failed else 0


def _common_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--category", help="直接指定分类，跳过模型分类")
    p.add_argument("--tags", help="附加标签，逗号分隔")
    p.add_argument("--private", action="store_true", help="私密内容：只用本地模型处理，不发往外部接口")
    p.add_argument("--trust", choices=["own", "external"], help="来源可信度（默认按类型推断）")
    p.add_argument("--force", action="store_true", help="忽略去重，重新处理")
    p.add_argument("--no-llm", action="store_true", help="不调用模型（需同时指定 --category）")


def _parser_ingest(sub: Any) -> None:
    """入库：add、watch、refresh。"""
    a = sub.add_parser("add", help="入库：网址、文件或目录")
    a.add_argument("sources", nargs="+", help="网址、文件、目录，或链接清单（存着一批网址的文本文件）")
    _common_options(a)
    a.add_argument("--workers", type=int, default=4, metavar="N", help="同时处理几个来源（默认 4）")
    a.add_argument("--dry-run", action="store_true", help="只列出将处理的来源")
    a.set_defaults(fn=cmd_add)

    w = sub.add_parser("watch", help="监视文件夹，自动入库放进去的文件")
    w.add_argument("directory", help="要监视的文件夹")
    _common_options(w)
    w.add_argument("--interval", type=_at_least(1), default=10, help="检查间隔秒数（默认 10）")
    w.add_argument("--settle", type=_at_least(0), default=3, help="文件最后修改后等待多少秒再处理（默认 3）")
    w.add_argument("--once", action="store_true", help="只扫描一次后退出")
    w.add_argument("--workers", type=int, default=4, metavar="N", help="同时处理几个文件（默认 4）")
    w.add_argument("--sync", action="store_true", help="每次有新文档入库后自动运行 kb sync")
    w.set_defaults(fn=cmd_watch)

    rf = sub.add_parser("refresh", help="更新 GitHub 项目信息（默认），或检查已入库的网页有没有更新（--type web）")
    rf.add_argument("--type", choices=["repo", "web", "all"], default="repo",
                    help="repo：GitHub 项目的星标数、最近提交时间、归档状态；web：网页正文有没有变化、原链接是否失效")
    rf.add_argument("--full", action="store_true", help="repo：连 README 一起重新抓取并重新分析")
    rf.add_argument("--older-than", type=_at_least(0, float), metavar="天数", help="web：只检查这么多天没检查过的网页（默认 30）")
    rf.add_argument("--limit", type=int, metavar="N", help="web：一次最多检查多少个，最久没检查的优先（默认 50，0 不限）")
    rf.set_defaults(fn=cmd_refresh)


def _parser_manage(sub: Any) -> None:
    """管理已有的：status、approve、release、remove、trash、move、edit、reprocess、cleanup。"""
    s = sub.add_parser("status", help="查看入库状态与待确认队列")
    s.add_argument("--status", choices=["archived", "review", "failed", "gone", "blocked_private", "blocked_sensitive",
                                         "rejected", "removed"],
                   help="只列某一种状态：archived 已入库、review 待确认、failed 失败、gone 已失效、blocked_private 私密未处理、"
                        "blocked_sensitive 已拦下、rejected 已丢弃、removed 已删除")
    s.add_argument("--limit", type=_at_least(1), default=30, metavar="N", help="待处理的最多列多少条（默认 30）")
    s.set_defaults(fn=cmd_status)

    r = sub.add_parser("approve", help="确认待确认队列里的一篇文档")
    r.add_argument("id", help="文档 ID 或其前缀")
    r.add_argument("--category", help="改用这个分类")
    r.add_argument("--reject", action="store_true", help="丢弃这篇文档")
    r.add_argument("--keep-suspicious", action="store_true", help="保留被标记为疑似注入的段落")
    r.set_defaults(fn=cmd_approve)

    rl = sub.add_parser("release", help="处理因含敏感信息被拦下的文档：不外发、打码或放行")
    rl.add_argument("id", help="文档 ID 或其前缀")
    how = rl.add_mutually_exclusive_group(required=True)
    how.add_argument("--local", action="store_true", help="不外发：按私密处理，只交给本地模型")
    how.add_argument("--redact", action="store_true", help="打码：把命中的片段换成占位文字，然后照常处理")
    how.add_argument("--allow", action="store_true", help="是误报：原样照常处理")
    how.add_argument("--reject", action="store_true", help="丢弃这篇文档")
    rl.set_defaults(fn=cmd_release)
    rm = sub.add_parser("remove", help="删除已入库或待确认的文档（先进回收站，kb trash restore <ID> 可以找回）")
    rm.add_argument("ids", nargs="+", help="文档 ID 或其前缀，可以写多个")
    rm.add_argument("--purge", action="store_true", help="不进回收站，立刻删掉，连 sources/ 里留存的原件一起删")
    rm.set_defaults(fn=cmd_remove)
    tr = sub.add_parser("trash", help="回收站：列出、放回去、彻底删除。kb trash | kb trash restore <ID> | kb trash purge <ID> | kb trash empty")
    tr.add_argument("action", nargs="?", choices=["list", "restore", "purge", "empty"], help="不写就是 list")
    tr.add_argument("ids", nargs="*", help="restore、purge 用：条目 ID（10 位）")
    tr.add_argument("--older-than", type=_at_least(0, float), metavar="天数", help="empty 用：只清删除超过这么多天的")
    tr.add_argument("--yes", action="store_true", help="empty 用：不询问，直接清")
    tr.add_argument("--json", action="store_true", help="list 用")
    tr.set_defaults(fn=cmd_trash)
    mv = sub.add_parser("move", help="把已入库的文档换到另一个分类")
    mv.add_argument("id", help="文档 ID 或其前缀")
    mv.add_argument("category", help="要放到哪个分类（kb topics 列出分类表）")
    mv.add_argument("--public", action="store_true", help="文档原本是私密的，移到普通分类后改为可外发（默认保持私密）")
    mv.set_defaults(fn=cmd_move)
    ed = sub.add_parser("edit", help="改文档的标题、备注或标签")
    ed.add_argument("id", help="文档 ID 或其前缀")
    ed.add_argument("--title", help="新的标题")
    ed.add_argument("--note", help="备注；传空字符串清空")
    ed.add_argument("--tags", help="标签，逗号分隔（整体替换）")
    ed.set_defaults(fn=cmd_edit)
    rp = sub.add_parser("reprocess", help="用留存的原件重新转换老文档：修代码块、补抽取文件和图片（默认不调用模型）")
    rp.add_argument("ids", nargs="*", metavar="ID", help="要处理的文档；不给 ID 时必须加 --all")
    rp.add_argument("--all", action="store_true", help="全部已入库的网页文档（可以再用 --category、--since 缩小）")
    rp.add_argument("--category", help="只处理这个分类")
    rp.add_argument("--since", metavar="YYYY-MM-DD", help="只处理这天之后入库的")
    rp.add_argument("--mode", choices=("code", "full"), default="code",
                    help="code（默认）：只换代码块，不调用模型；full：按现在的流水线重新入库一遍，调用模型")
    rp.add_argument("--limit", type=_at_least(1), help="最多处理多少篇（跳过的不算）")
    rp.add_argument("--dry-run", action="store_true", help="只看每篇会怎样，不写任何文件，不下载图片")
    rp.set_defaults(fn=cmd_reprocess)
    sub.add_parser("cleanup", help="清理上传的临时文件和过大的日志（kb sync 和 kb serve 会自动做）").set_defaults(fn=cmd_cleanup)


def _parser_find(sub: Any) -> None:
    """查和读：find、read。"""
    f = sub.add_parser("find", help="查找文档")
    f.add_argument("query", nargs="?", default="", help="查询词。关键词之间是“且”的关系，一般用 1 到 3 个词；带 --tag 时可以不给")
    f.add_argument("--category", help="只在这个分类里找")
    f.add_argument("--type", help="只找这种来源，例如 repo（GitHub 项目）、web、pdf")
    f.add_argument("--trust", choices=["own", "external"], help="只找这种可信度的文档")
    f.add_argument("--tag", action="append", help="只在带这个标签的文档里找；不给查询词时按日期列出这些文档。"
                   "几个标签（要同时带）就写几次 --tag，或者用逗号隔开，最多 5 个")
    f.add_argument("--tag-any", action="append", metavar="TAG", help="带其中任何一个标签就算；可以写几次或用逗号隔开，最多 5 个。可以和 --tag 一起用")
    f.add_argument("--tag-not", action="append", metavar="TAG", help="不带这些标签；可以写几次或用逗号隔开，最多 5 个。只给它时还要给查询词")
    f.add_argument("-n", type=int, default=5, help="返回条数（默认 5；最多 20，只带 --tag 时最多 50）")
    f.add_argument("--deep", action="store_true", help="用语义检索（慢，适合只能描述现象的情况）")
    f.add_argument("--private", action="store_true", help="查私密文档集合")
    f.add_argument("--json", action="store_true", help="输出 JSON")
    f.add_argument("--hub", action="store_true", help="镜像模式下改问中心机（要查刚入库、还没拉取的内容时）")
    f.set_defaults(fn=cmd_find)

    rd = sub.add_parser("read", help="读文档：默认只读流程卡")
    rd.add_argument("ref", help="引用[:起始行[:行数]]。引用是 kb find 给出的文档 ID 或路径")
    rd.add_argument("--raw", action="store_true", help="从原文开头读（跳过流程卡）")
    rd.add_argument("--all", action="store_true", help="读全文")
    rd.add_argument("--private", action="store_true", help="允许读私密文档")
    rd.add_argument("--json", action="store_true", help="输出 JSON")
    rd.add_argument("--hub", action="store_true", help="镜像模式下改问中心机")
    rd.set_defaults(fn=cmd_read)


def _parser_service(sub: Any) -> None:
    """服务和维护：serve、token、init、doctor、backup、restore。"""
    sv = sub.add_parser("serve", help="在中心机上启动服务，供其他机器查询和提交")
    sv.add_argument("--host", help="监听地址（默认 127.0.0.1；多机使用时填 Tailscale 地址）")
    sv.add_argument("--port", type=_port, help="端口（默认 8765）")
    sv.add_argument("--allow-internal-fetch", action="store_true",
                    help="允许抓取内网地址（默认拒绝，防止有人借中心机访问内部服务）")
    sv.add_argument("--log-level", choices=["debug", "info", "warning", "error"],
                    help="运行时输出多少（默认 info：每个请求一行；warning 只留提醒和出错）")
    sv.set_defaults(fn=cmd_serve)

    tk = sub.add_parser("token", help="管理访问令牌（在中心机上运行）")
    tks = tk.add_subparsers(dest="action", required=True)
    ta = tks.add_parser("add", help="为一台设备生成令牌")
    ta.add_argument("name", help="设备名，例如 laptop、browser")
    ta.add_argument("--scope", choices=["read", "write", "admin"], default="read",
                    help="read 只能查询；write 还能提交入库；admin 还能进网页后台管理")
    ta.add_argument("--allow-private", action="store_true", help="允许访问私密文档")
    tks.add_parser("list", help="列出令牌")
    tr = tks.add_parser("revoke", help="吊销令牌")
    tr.add_argument("name", help="要吊销的令牌的设备名（kb token list 里那一列）")
    tk.set_defaults(fn=cmd_token)

    it = sub.add_parser("init", help="新建一个知识库目录（中心机），或把这台机器设成客户端")
    it.add_argument("dir", nargs="?", default=".", help="知识库目录（默认当前目录）")
    it.add_argument("--client", metavar="URL", help="这台机器只做客户端：填中心机地址，例如 http://hub:8765")
    it.add_argument("--mirror", metavar="GIT地址", help="这台机器用 Git 镜像：文档和索引都放本机，断网也能查。"
                                                      "可以和 --client 一起用（查询走本机，入库交给中心机）")
    it.add_argument("--local-model", metavar="NAME", help="本地模型（Ollama），例如 qwen3.5:9b；同时用它识图")
    it.add_argument("--local-url", default="http://127.0.0.1:11434", help="Ollama 地址（默认本机）")
    it.add_argument("--admin-token", metavar="NAME", help="顺便生成一个管理权限的令牌，用来登录网页")
    it.add_argument("--no-qmd", action="store_true", help="不建立 QMD 索引")
    it.set_defaults(fn=cmd_init)
    dr = sub.add_parser("doctor", help="检查配置：模型能否连上、本地模型是否够用、上下文有没有被截断")
    dr.add_argument("--quick", action="store_true", help="只检查连通性，不做调用测试")
    dr.add_argument("--external", action="store_true", help="对外部模型也做一次真实调用")
    dr.add_argument("--layers", action="store_true", help="四层核对查全部文档（默认只查最近更新的 50 篇）")
    dr.add_argument("--fix", action="store_true",
                    help="不做检查，只修三样（别的选项这时不起作用）：把状态目录和备份包收紧到只有自己能读；把旧的拦下原因里露得太多的密码换成新写法；"
                         "文件和状态库对账，能自动修的修掉（含给“仅本地”分类里没标的文档补标私密），要人定的列出来")
    dr.set_defaults(fn=cmd_doctor)
    bk = sub.add_parser("backup", help="备份：把文档、原件、状态库和配置打成一个压缩包")
    bk.add_argument("--out", metavar="目录", help="备份放在哪里（默认 kb.toml 的 [backup] dir，没设就是知识库目录下的 backups/）")
    bk.add_argument("--keep", type=_at_least(0), metavar="N", help="只留最近 N 份（默认 7，0 不清理）")
    bk.add_argument("--no-sources", action="store_true", help="不含 sources/ 里留存的原件（备份小很多，但恢复后无法重新处理）")
    bk.add_argument("--no-verify", action="store_true", help="写完后不验证（默认会验证这个包能不能用来恢复）")
    bk.add_argument("--verify", metavar="文件", help="不做备份，只验证一个已有的备份包")
    bk.add_argument("--vault", action="store_true", help="和 --verify 一起用：在终端里问保险箱的主密码，把包里每一条在内存里解开一遍（不显示内容）")
    bk.set_defaults(fn=cmd_backup)
    rs = sub.add_parser("restore", help="从备份恢复到一个目录，并重建索引")
    rs.add_argument("file", help="kb backup 生成的 .tar.gz")
    rs.add_argument("dir", nargs="?", default=".", help="恢复到哪个目录（默认当前目录）")
    rs.add_argument("--force", action="store_true", help="目录里已有知识库时，覆盖其中同名的文件")
    rs.add_argument("--no-index", action="store_true", help="只恢复文件，不重建索引")


def _parser_quick(sub: Any) -> None:
    """随手存：memo、link、recent、vault、remind、retry。"""
    mm = sub.add_parser("memo", help="原样存一小段文字（备忘），不调用模型；默认不参与 kb find")
    mm.add_argument("text", nargs="*", help="内容；不写或写 - 时从标准输入读")
    mm.add_argument("--tags", help="逗号分隔")
    mm.add_argument("--later", action="store_true", help="同时放进待看队列")
    mm.set_defaults(fn=cmd_memo)
    lk = sub.add_parser("link", help="只收藏网址本身（书签），不抓全文：网址、网址清单文件或浏览器导出的书签文件")
    lk.add_argument("sources", nargs="+", help="网址，或“标题 网址”“网址 说明”这样的一段话；也可以是书签文件、网址清单")
    lk.add_argument("--topic", help="归到哪个主题（默认“未分组”；书签文件按文件夹分）")
    lk.add_argument("--note", help="备注（只对直接写的网址有效）")
    lk.add_argument("--tags", help="给这些网址加标签，逗号分隔；也可以直接写成一段文字：kb link \"rag 评测 https://…\"")
    lk.add_argument("--describe", action="store_true",
                    help="让模型给新收藏的网址写一句简介和几个标签（一次最多 20 条；默认不生成）")
    lk.set_defaults(fn=cmd_link)
    rc = sub.add_parser("recent", help="最近添加的内容；--later 看待看队列")
    rc.add_argument("-n", type=_at_least(1), default=20, help="最多列多少篇（默认 20；在线客户端最多 50）")
    rc.add_argument("--days", type=_at_least(0, float), help="只看最近这么多天入库的")
    rc.add_argument("--type", help="只看这种类型：web、repo、md、memo、link …")
    rc.add_argument("--later", action="store_true", help="只列待看队列里未读的（先存的在前）")
    rc.add_argument("--done", metavar="ID", help="把这条标为已读")
    rc.set_defaults(fn=cmd_recent)
    vt = sub.add_parser("vault", help="保险箱（端到端加密）：init、add、list、show、rm、passwd、recover、recovery、status")
    vt.add_argument("action", choices=["status", "init", "add", "list", "show", "rm", "passwd", "recover", "recovery"],
                    help="status 看建没建；init 建保险箱、设主密码；add 存一条；list 列名称；show 看内容；rm 删除；"
                         "passwd 改主密码；recover 忘了主密码时用恢复码重设；recovery 换一个新的恢复码")
    vt.add_argument("args", nargs="*", help="add <名称> [内容|-]；list [关键词]；show <id>；rm <id>...")
    vt.set_defaults(fn=cmd_vault)
    rm = sub.add_parser("remind", help="提醒：kb remind \"明天 9 点 给服务器续费\"；不带内容时列出未完成的")
    rm.add_argument("text", nargs="*", help="一句带时间的话，例如：周五 下午两点 评审、每月 1 号 备份")
    rm.add_argument("--all", action="store_true", help="列出时包括已完成的")
    rm.add_argument("--done", metavar="ID", help="标为完成（重复的提醒会排到下一次）")
    rm.add_argument("--delete", metavar="ID", help="删除")
    rm.set_defaults(fn=cmd_remind)
    rt = sub.add_parser("retry", help="重新处理停在“私密未处理”的来源（本地模型恢复后使用）")
    rt.add_argument("--all", action="store_true", help="同时重试失败的来源")
    rt.set_defaults(fn=cmd_retry)


def _parser_sync(sub: Any) -> None:
    """索引、镜像和统计：daemon、publish、pull、stats、eval、mcp。"""
    dm = sub.add_parser("daemon", help="让 QMD 常驻后台，加快语义检索（kb serve 会自动带起，不用手动）")
    dm.add_argument("action", choices=["start", "stop", "status"], help="start 启动、stop 停掉、status 看在不在运行")
    dm.set_defaults(fn=cmd_daemon)
    pb = sub.add_parser("publish", help="中心机：把普通文档导出到 Git 镜像仓库并推送（kb sync 之后会自动做）")
    pb.add_argument("--no-push", action="store_true", help="只导出并提交，不推送")
    pb.set_defaults(fn=cmd_publish)
    pl = sub.add_parser("pull", help="镜像模式的客户端：拉取文档并更新本机索引")
    pl.add_argument("--no-embed", action="store_true", help="不生成向量（只用关键词查找，省掉模型下载）")
    pl.set_defaults(fn=cmd_pull)
    stp = sub.add_parser("stats", help="查询统计：哪些词搜不到、哪些文档常被读、哪些没人碰")
    stp.add_argument("--days", type=_at_least(0, float), default=30, help="统计最近多少天（默认 30；0 表示日志里的全部）")
    stp.add_argument("--top", type=int, default=10, help="每个榜单列多少条")
    stp.add_argument("--json", action="store_true", help="输出 JSON")
    stp.set_defaults(fn=cmd_stats)
    ev = sub.add_parser("eval", help="检索评测：用一组“这个问题该搜到这篇”的样例，检查检索质量有没有变差")
    ev.add_argument("action", nargs="?", default="run", choices=["run", "add", "suggest", "list"],
                    help="run 运行评测（默认）；add \"问题\" <文档ID> 加样例；suggest 从查询日志里挑样例；list 列出样例")
    ev.add_argument("rest", nargs="*", help="add 时：问题，后面跟一个或多个文档 ID")
    ev.add_argument("--category", help="add 时：这个问题查找时限定的分类")
    ev.add_argument("--rerank", action="store_true", help="run 时：加测“语义 + 重排序”（没有显卡时很慢）")
    ev.add_argument("--mode", choices=["keyword", "auto", "semantic", "rerank"], help="run 时：只测一种方式")
    ev.add_argument("-n", type=_at_least(1), default=5, help="每个问题取前几条结果（默认 5）")
    ev.add_argument("--verbose", action="store_true", help="列出所有没排在第 1 条的问题")
    ev.add_argument("--min-mrr", type=float, metavar="X", help="MRR 低于它时以失败退出（给定时任务或脚本用）")
    ev.add_argument("--no-save", action="store_true", help="不把这次的结果记为“上次”")
    ev.add_argument("--days", type=float, default=90, help="suggest 时：看最近多少天的日志")
    ev.add_argument("--write", action="store_true", help="suggest 时：把挑出来的样例写进评测集")
    ev.add_argument("--json", action="store_true", help="输出 JSON")
    ev.set_defaults(fn=cmd_eval)
    mc = sub.add_parser("mcp", help="MCP 入口：让支持 MCP 的 Agent 把知识库当成工具（查找、阅读、看分类）")
    mc.add_argument("--allow-private", action="store_true", help="允许 Agent 查私密文档（默认不允许）")
    mc.set_defaults(fn=cmd_mcp)
    sub.add_parser("topics", help="列出分类、篇数和说明").set_defaults(fn=cmd_topics)


def _parser_browse(sub: Any) -> None:
    """浏览和标签：repos、links、review、related、tags、sync。"""
    rp = sub.add_parser("repos", help="开源项目排行：kb repos [词…] --sort stars|pushed|added")
    rp.add_argument("words", nargs="*", help="只要带这些词的（标题、仓库名、标签、备注、仓库简介；多个词是“且”）")
    rp.add_argument("--sort", choices=["stars", "pushed", "added"], default="stars", help="星标多的在前（默认）、最近有提交的在前、最近存入的在前")
    rp.add_argument("--category", help="只看这个分类")
    rp.add_argument("--lang", help="只看这种主要语言")
    lk = sub.add_parser("links", help="网址逐条查找：kb links [词…] --domain github.com")
    lk.add_argument("words", nargs="*", help="只要带这些词的（标题、网址、备注、简介、标签、主题；多个词是“且”）")
    lk.add_argument("--domain", help="只要这个网站的（含子域名）")
    for p_ in (rp, lk):
        p_.add_argument("-n", type=_at_least(1), default=50, help="最多列出多少条（默认 50）")
        p_.add_argument("--json", action="store_true", help="输出 JSON")
        p_.add_argument("--private", action="store_true", help="包含私密文档（中心机上，或令牌有私密权限时）")
        p_.add_argument("--hub", action="store_true", help="镜像客户端：改问中心机")
        p_.set_defaults(fn=cmd_browse)
    rv = sub.add_parser("review", help="回顾：这段时间存了什么、哪些待看还没看、三篇以前存的。kb review [--days N]")
    rv.add_argument("--days", type=int, default=7, help="看最近几天，1 到 90，默认 7")
    rv.add_argument("--private", action="store_true", help="把私密文档也算进去")
    rv.add_argument("--json", action="store_true", help="输出 JSON")
    rv.set_defaults(fn=cmd_review)
    rl = sub.add_parser("related", help="库里和这篇相关的：kb related <文档ID>")
    rl.add_argument("ref", help="文档 ID（kb find 结果里的“引用”），写前 4 到 10 位")
    rl.add_argument("-n", type=int, default=5, help="最多几篇（1–10，默认 5）")
    rl.add_argument("--json", action="store_true", help="输出 JSON")
    rl.add_argument("--private", action="store_true", help="包含私密文档（中心机上；在线客户端由令牌的权限决定）")
    rl.add_argument("--hub", action="store_true", help="镜像客户端：改问中心机")
    rl.set_defaults(fn=cmd_related)
    tg = sub.add_parser("tags", help="标签：列出、体检（找重复的）、合并、记别名")
    tg.set_defaults(fn=cmd_tags)

    def tag_opts(p: argparse.ArgumentParser, listing: bool, top: bool = False) -> None:
        """kb tags --json 和 kb tags list --json 都行：选项在两层各加一份，子命令那层不给默认值（否则会盖掉上一层的）。"""
        d = (lambda v: v) if top else (lambda v: argparse.SUPPRESS)
        p.add_argument("--json", action="store_true", default=d(False), help="输出 JSON")
        if listing:
            p.add_argument("--category", default=d(None), metavar="分类", help="只统计这个分类里的文档")
            p.add_argument("-n", type=_at_least(1), default=d(50), metavar="N", help="最多列多少个（默认 50）")
            p.add_argument("--hub", action="store_true", default=d(False), help="镜像模式下向中心机要")

    tag_opts(tg, True, top=True)
    tsub = tg.add_subparsers(dest="tags_cmd", metavar="子命令")
    tag_opts(tsub.add_parser("list", help="列出标签和使用次数（默认）"), True)
    tag_opts(tsub.add_parser("check", help="体检：列出疑似重复的和只用过一次的标签，不改任何东西"), False)
    tm = tsub.add_parser("merge", help="把一个或多个旧标签合并到新标签：改现有文档，并记下别名")
    tm.add_argument("sources", nargs="+", metavar="旧标签", help="要并掉的标签，可以写几个")
    tm.add_argument("--to", required=True, metavar="新标签", help="留下的标签；可以是还不存在的名字（相当于改名）")
    tm.add_argument("--no-alias", action="store_true", help="只改现有文档，不记进别名表")
    tm.add_argument("--dry-run", action="store_true", help="只报告会改多少篇，不改")
    tr = tsub.add_parser("remove", help="从所有文档上去掉这些标签（不调用模型，不记别名）")
    tr.add_argument("names", nargs="+", metavar="标签", help="要从所有文档上去掉的标签，可以写几个")
    tr.add_argument("--dry-run", action="store_true", help="只报告会改多少篇，不改")
    ta = tsub.add_parser("alias", help="只记一条别名（以后入库时自动归一），不改现有文档")
    ta.add_argument("alias", metavar="别名", help="以后遇到这个写法就换成后面的标签")
    ta.add_argument("tag", metavar="标签", help="规范的写法")
    sub.add_parser("sync", help="生成流程卡并更新 QMD 索引").set_defaults(fn=cmd_sync)


def _port(text: str) -> int:
    """--port：0 到 65535。超出的以前带着往下跑，绑定端口时出一屏栈（T87）。"""
    try:
        v = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"要写一个数字，现在是 {text!r}") from None
    if not 0 <= v <= 65535:
        raise argparse.ArgumentTypeError(f"端口要在 0 到 65535 之间，现在是 {text}")
    return v


def _at_least(low: float, kind: type = int):
    """命令行里的数字参数：小于 low 的当场拒绝，不带着一个没意义的值往下跑。"""
    def parse(text: str):
        try:
            v = kind(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"要写一个数字，现在是 {text!r}") from None
        if v < low:
            raise argparse.ArgumentTypeError(f"不能小于 {low}，现在是 {text}")
        return v
    return parse


def build_parser() -> argparse.ArgumentParser:
    """命令行的全部子命令和选项。tests/test_docs.py 拿它核对文档里写的选项（T57）。"""
    ap = argparse.ArgumentParser(prog="kb", description="个人知识库：采集、清洗、分类、归档。")
    ap.add_argument("--config", help="kb.toml 路径（默认从当前目录向上查找，或读 KB_CONFIG）")
    ap.add_argument("--version", action="version", version=f"kb {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="<子命令>", title="子命令（kb <子命令> --help 看各自的用法）")
    for group in (_parser_ingest, _parser_manage, _parser_find, _parser_service, _parser_quick, _parser_sync, _parser_browse):
        group(sub)                         # 按用途分成几组（T82）；顺序就是 kb --help 里的顺序
    _polish(ap)
    return ap


class _Help(argparse.HelpFormatter):
    def add_usage(self, usage: Any, actions: Any, groups: Any, prefix: str | None = None) -> None:
        super().add_usage(usage, actions, groups, "用法：" if prefix is None else prefix)


def _polish(p: argparse.ArgumentParser, about: str | None = None) -> None:
    """帮助里的框架文字说中文；每条子命令的 --help 开头带上它是干什么的（T89：以前只有用法和选项）。"""
    p.formatter_class = _Help
    p._positionals.title, p._optionals.title = "参数", "选项"
    if about and not p.description:
        p.description = about
    for a in p._actions:
        if isinstance(a, argparse._HelpAction):
            a.help = "显示这段说明"
        elif isinstance(a, argparse._VersionAction):
            a.help = "显示版本号"
        elif isinstance(a, argparse._SubParsersAction):
            about_of = {c.dest: c.help for c in a._choices_actions}
            for name, child in a.choices.items():
                _polish(child, about_of.get(name))


def main() -> int:
    ap = build_parser()
    if len(sys.argv) == 1:                 # 只敲了 kb：给帮助，不是一句“缺少参数”的英文
        ap.print_help()
        return 2
    args = ap.parse_args()
    if getattr(args, "no_llm", False) and not args.category:
        ap.error("--no-llm 需要同时指定 --category")
    if args.cmd == "reprocess" and bool(args.ids) == bool(args.all):
        ap.error("kb reprocess 要么给出文档 ID，要么加 --all（两样只能选一样）。先看会怎样：kb reprocess --all --dry-run")
    try:
        return _run(args)
    except (KBError, ConfigError) as e:
        print(f"[错误] {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已停止。")
        return 130
    except BrokenPipeError:                     # kb find … | head：读的那头先关了。安静地退出，不给一屏栈
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())   # 解释器退出时还会再冲一次缓冲
        except (OSError, ValueError):
            pass
        return 141
    except EOFError:                            # 要输主密码、要确认，而标准输入不是终端（管道、</dev/null）
        print("\n[错误] 这一步要在终端里输入，现在读不到输入。直接在终端里运行这条命令"
              "（保险箱的主密码也可以放在环境变量 KB_VAULT_PASSWORD 里）", file=sys.stderr)
        return 1
    except sqlite3.Error as e:                  # 状态库被占着、坏了：以前是一屏英文栈（T101）
        if "locked" in str(e) or "busy" in str(e):
            print("[错误] 状态库正被别的 kb 进程占着（kb serve、kb sync 正在长时间写）。等它做完再运行一次", file=sys.stderr)
        else:
            print(f"[错误] 状态库（.kb/state.db）读不了：{e}。文件可能坏了：旁边有 state.db.bak-v* 的话是升级前留的一份；"
                  "有备份就用 kb restore 恢复到一个新目录", file=sys.stderr)
        return 1
    except OSError as e:                        # 目标是个文件、没有权限、盘满了：说是哪个文件、怎么了
        import errno
        said = {errno.ENOENT: "没有这个文件或目录", errno.EEXIST: "已经有同名的文件", errno.ENOTDIR: "路径中间有一段不是目录",
                errno.EISDIR: "这是一个目录，不是文件", errno.EACCES: "没有权限", errno.EPERM: "没有权限",
                errno.ENOSPC: "磁盘满了", errno.EROFS: "这里是只读的",
                errno.EADDRINUSE: "端口已经被占用（换一个端口，或先停掉占着它的程序）"}.get(e.errno) or e.strerror
        what = f"{said}：{e.filename}" if said and e.filename else (said or str(e))
        print(f"[错误] {what}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    if args.cmd == "init":
        return cmd_init(args)
    if args.cmd == "restore":
        return cmd_restore(args)
    if args.cmd == "backup" and args.verify:   # 只验证一个包，用不着知识库：换了机器、库坏了时也能查（T48）
        return cmd_backup(None, None, args)
    cfg = find_config(args.config)
    if cfg.remote or cfg.mirror:          # 这台机器是客户端：查本机镜像，或把命令转发给中心机
        if args.cmd in ("find", "read", "topics", "doctor", "mcp", "repos", "links", "related") or (cfg.mirror and args.cmd in ("pull", "daemon")):
            return args.fn(cfg, None, args)
        if args.cmd == "tags" and (args.tags_cmd or "list") == "list":
            return args.fn(cfg, None, args)
        if args.cmd in ("memo", "link", "recent", "review", "remind", "vault") and cfg.remote:
            return args.fn(cfg, None, args)
        if args.cmd in ("add", "status") and cfg.remote:
            return remote_add(cfg, args) if args.cmd == "add" else remote_status(cfg, args)
        if cfg.mirror and not cfg.remote and args.cmd in ("add", "status", "memo", "link", "recent", "review", "remind", "vault"):
            raise KBError(f"这台机器只有只读的镜像，kb {args.cmd} 要经过中心机：在 kb.toml 里加上 [remote]（中心机地址）。")
        if args.cmd == "pull":
            raise KBError("这台机器没有配置镜像。用 kb init --mirror <仓库地址> <目录> 设置")
        raise KBError(f"这台机器是客户端；kb {args.cmd} 要在中心机上运行。")
    store = Store(cfg.path("state"))
    writes = args.cmd in WRITE_CMDS or (args.cmd == "tags" and args.tags_cmd in ("merge", "alias", "remove"))   # 列出和体检是只读的，不拿锁
    if writes or args.cmd in SYNC_CMDS:   # 与 kb serve、kb watch 或另一个终端里的命令错开
        with write_lock(cfg, f"kb {args.cmd}", wait=300 if writes else 1800,
                        name="write" if writes else "sync", notice=True):
            return args.fn(cfg, store, args)
    return args.fn(cfg, store, args)


if __name__ == "__main__":
    raise SystemExit(main())
