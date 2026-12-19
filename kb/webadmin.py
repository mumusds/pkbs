"""网页后台的管理接口（/v1/admin/ 下，全部需要 admin 权限）。

  GET    overview                    总览：各状态数量、队列、模型、上次同步
  GET    items?status=&q=&type=&category=&sort=&dir=&limit=&offset=   文档列表（status=pending 表示待处理的几种状态）
  GET    items/<id>                  一篇文档的详情和正文预览
  POST   items/<id>/approve          {category?, keep_suspicious?}
  POST   items/<id>/reject
  POST   items/<id>/retry
  POST   items/<id>/release          {action: local|redact|allow|reject}   处理因含敏感信息被拦下的文档
  POST   items/<id>/move             {category, make_public?}
  POST   items/<id>/edit             {title?, note?, tags?}
  DELETE items/<id>?purge=1          删除文档（purge 连原件一起删）
  POST   items/bulk                  {ids, action: approve|reject|remove|move|retry, category?, purge?}   批量处理
  POST   actions/<sync|refresh|retry|doctor|backup|publish|qmd|remind-test>
  GET    stats?days=                 查询统计和上次评测的结果
  GET    inbox                       inbox/ 里等审核的草稿       POST inbox {name, action: add|delete, category?}
  GET    queue                       最近的后台任务
  GET    tokens    POST tokens {name, scope, allow_private}    DELETE tokens/<name>
  GET    settings  PUT settings {pipeline?, categories?, trash?}
  另有 trash/*（回收站）、tags/*（标签治理）、categories/suggestions（模型建议的新分类）。
  这里只是个索引；每个接口的请求、返回和权限以 docs/05-API.md 为准。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import __version__, search
from .config import Config, ConfigError, as_int
from . import tags as tagmod
from . import trash
from .manage import approve_item, edit_item, move_item, release_item, remove_item
from .pipeline import read_frontmatter
from .search import KBError
from .store import SEARCHABLE, status_label

ITEM_KEYS = ("id", "status", "title", "category", "privacy", "kind", "source_key", "doc_path", "reasons", "error",
             "added_at", "updated_at")
THRESHOLDS = {"min_quality": (int, 1, 5), "min_confidence": (float, 0.0, 1.0), "max_drop_ratio": (float, 0.0, 1.0)}


def _item(r: Any) -> dict[str, Any]:
    d = {k: r[k] for k in ITEM_KEYS}
    key = d["source_key"] or ""
    d["source"] = Path(key[5:]).name if key.startswith("file:") else key
    if key.startswith("file:"):
        d["source_key"] = "file:" + d["source"]            # 本机文件：只给文件名，绝对路径不回给调用方（T84）
    d["later"] = (r["later"] or 0) if "later" in r.keys() else 0
    if d.get("error"):
        d["error"] = d["error"].removeprefix("quota: ")       # 内部用的标记（usage.QUOTA_PREFIX），不给人看
    return d


def guard(app: Any, who: dict[str, Any], item_id: str) -> None:
    """管理权限不等于私密权限：没有私密权限的管理令牌不能看、改、删私密文档，也不能把它改成可外发。
    被拦下的和搁置没处理的例外：它们还没成为文档，本来就是等管理员来处理的（正文预览仍然不给看）。"""
    if who["allow_private"]:
        return
    rows = app.store.find_prefix(item_id)
    if len(rows) != 1 or rows[0]["status"] in ("blocked_sensitive", "blocked_private"):
        return
    from . import tags as T
    if T.private_doc(app.cfg, app.store, row=rows[0]):          # 头部和状态库任何一边写着私密都算（T87）
        raise KBError("这是私密文档，当前令牌没有私密权限", 403)


INBOX_MAX = 100


def inbox_list(app: Any) -> dict[str, Any]:
    """inbox/ 里等审核的草稿（Agent 按 kb-contribute 技能写的）。只列 Markdown 文件。"""
    d = app.cfg.root / "inbox"
    out = []
    files = [p for p in d.glob("*.md") if not p.is_symlink() and p.is_file()] if d.is_dir() else []
    total = len(files)
    if total > INBOX_MAX:                      # 攒了几百份没人审：只给最近改过的 100 份，不然一次响应十几 MB（T90）
        files = sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)[:INBOX_MAX]
    for p in sorted(files):
        text = p.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^title\s*:\s*(.+?)\s*$", text[:2000], re.MULTILINE) or re.search(r"^#\s+(.+)$", text[:4000], re.MULTILINE)
        st = p.stat()
        out.append({"name": p.name, "title": (m.group(1).strip().strip("'\"") if m else p.stem)[:120], "size": st.st_size,
                    "updated_at": st.st_mtime, "preview": text[:20000]})
    return {"drafts": out, "total": total}


def inbox_act(app: Any, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    name, act = str(body.get("name") or ""), str(body.get("action") or "")
    p = app.cfg.root / "inbox" / name
    if not re.fullmatch(r"[^/\\]{1,200}\.md", name) or name.startswith(".") or p.is_symlink() or not p.is_file():
        raise KBError("没有这份草稿", 404)
    if act == "delete":
        p.unlink()
        return {"message": f"已删除草稿 {name}"}
    if act != "add":
        raise KBError("操作只能是 add 或 delete")
    # 草稿是 Agent 写的、用户看过才入库：算自己的内容。入库成功（或进了待确认）后草稿就删掉，失败的留着
    from .pipeline import Options, process_source
    with app.writing():
        res = process_source(app.cfg, app.store, str(p), Options(trust="own", category=body.get("category") or None))
        if res.get("status") in ("archived", "review", "unchanged", "duplicate", "blocked_sensitive"):
            p.unlink()
    if res.get("status") == "archived":
        app.schedule_sync()
    label = {"archived": "已入库", "review": "已转入待确认", "unchanged": "库里已经有同样的内容", "duplicate": "库里已经有同样的内容",
             "blocked_sensitive": "含敏感信息，已拦下，在待处理里决定怎么办", "blocked_private": "私密内容，本地模型不可用，草稿留着"}
    return {"id": res.get("id"), "status": res.get("status"), "message": label.get(res.get("status")) or status_label(res.get("status"))}


def _model(c: dict | None) -> dict[str, Any] | None:
    if not c:
        return None
    return {"model": c["model"], "vision_model": c.get("vision_model") or "", "api": c.get("api") or "openai",
            "host": re.sub(r"^https?://([^/]+).*$", r"\1", c["base_url"])}


def _vault(app: Any) -> dict[str, Any]:
    from . import vault
    return {k: v for k, v in vault.status(app.store, app.cfg).items() if k in ("exists", "count", "web_unlock", "updated_at")}


def _remind(app: Any) -> dict[str, Any]:
    from . import remind
    todo = remind.listing(app.store, "todo")
    return {"todo": len(todo), "due": sum(1 for r in todo if r["overdue"]), "push": bool(remind.webhook(app.cfg)),
            "hint": app.cfg["remind"].get("content") == "hint"}


def _no_key_warning(app: Any) -> str:
    """外部模型是公网接口却没有密钥：概览和系统页说出来（T89；以前只有 kb serve 启动时在终端里说，网页上看着像配好了）。
    判断要解析一次主机名，密钥又只在启动时读：算一次记在 app 上。"""
    if not hasattr(app, "_no_key_warning"):
        from .llm import key_missing, no_key_where
        ext = app.cfg.llm("external")
        app._no_key_warning = (f"没有外部模型的密钥（{no_key_where(ext.get('api_key_env') or '')}）。存整页、文件和笔记会失败；"
                               "收藏网址、备忘、提醒、保险箱和查找照常能用。在启动 kb serve 的环境里设好密钥后重启服务。"
                               if ext and key_missing(ext) else "")
    return app._no_key_warning


_SEARCH_DAYS: dict[str, Any] = {}


def _search_days(cfg: Any) -> dict[str, int]:
    """最近 14 天每天查了几次。查询日志没变（大小、修改时间）就用上一次数的：概览页几秒问一次，
    20 MB 的日志每次从头解析要一秒，批量导入时和入库线程抢时间（T90）。"""
    from . import stats
    f = stats.log_file(cfg)
    try:
        st = f.stat()
        sig = (str(f), st.st_size, st.st_mtime_ns, time.strftime("%m-%d"))
    except OSError:
        return {}
    if _SEARCH_DAYS.get("sig") != sig:
        days: dict[str, int] = {}
        for rec in stats.records(cfg, 14):
            if rec.get("query") is not None:
                d = time.strftime("%m-%d", time.localtime(rec["_t"]))
                days[d] = days.get(d, 0) + 1
        _SEARCH_DAYS.update(sig=sig, days=days)
    return dict(_SEARCH_DAYS["days"])


def overview(app: Any, who: dict[str, Any] | None = None) -> dict[str, Any]:
    from . import backup, trash
    from .manage import lock_holder
    cfg, store = app.cfg, app.store
    last = store.meta_get("last_sync")
    prev = backup.last(store)
    rows = store.list()
    kinds: dict[str, int] = {}
    later = 0
    for r in rows:
        if r["status"] == "archived":
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
            later += r["later"] == 1
    day = lambda t: time.strftime("%m-%d", time.localtime(t))
    import datetime                                 # 按日历日往回数：减 86400 秒在夏令时切换前后会重一天、漏一天（T91）
    daily = {(datetime.date.today() - datetime.timedelta(days=i)).strftime("%m-%d"): {"added": 0, "searches": 0} for i in range(13, -1, -1)}
    for r in rows:
        if r["status"] != "removed" and day(r["added_at"]) in daily and time.time() - r["added_at"] < 15 * 86400:
            daily[day(r["added_at"])]["added"] += 1
    for d, n in _search_days(cfg).items():
        if d in daily:
            daily[d]["searches"] = n
    return {"mirror": _mirror(cfg, store), "qmd": _qmd_state(cfg), "kinds": kinds, "later": later,
            "daily": [{"day": k, **v} for k, v in daily.items()],
            "remind": _remind(app), "vault": _vault(app), "tags_check": _tags_check(store),
            "trash": trash.stats(cfg, private=bool(who and who["allow_private"])),
            "category_suggestions": _open_suggestions(store),
            "workers": {k: {"errors": n, "last": msg} for k, (n, msg) in dict(getattr(app, "loop_errors", {})).items()},
            "syncing": lock_holder(cfg, "sync"), "syncing_since": app.syncing_since or None,
            "last_backup": {k: prev.get(k) for k in ("at", "file", "size", "verified", "problems") if k in prev or k in ("at", "file", "size")} if prev else None,
            "backup_warn_days": float(cfg["backup"].get("warn_days", 30) or 0),       # 超过这么多天没备份时提醒，和 kb doctor 同一个设置（T57）
            "version": __version__, "uptime": int(time.time() - app.started), "counts": store.counts(),
            "queue": store.queue_counts(), "topics": search.topics(cfg, store),
            "last_sync": json.loads(last) if last else None,
            "models": {"external": _model(cfg.llm("external")), "local": _model(cfg.llm("local"))},
            "warnings": [w for w in (_no_key_warning(app), cfg.no_local_model_warning()) if w],
            "auto_sync_seconds": int(app.scfg.get("auto_sync_seconds", 60))}


def _open_suggestions(store: Any) -> int:
    from . import tags as T
    return T.open_suggestions(store)


def _tags_check(store: Any) -> dict[str, Any] | None:
    from . import tags as T
    return T.last_check(store)


def _mirror(cfg: Config, store: Any) -> dict[str, Any] | None:
    remote = (cfg["git"].get("remote") or "").strip()
    if not remote:
        return None
    try:
        last = json.loads(store.meta_get("last_publish") or "null")
    except ValueError:
        last = None
    return {"remote": re.sub(r"//[^/@]*@", "//", remote), "auto_push": bool(cfg["git"].get("auto_push", True)),
            "last": last}


def _qmd_state(cfg: Config) -> dict[str, Any]:
    from . import qmdd
    st, m = qmdd.info(cfg), qmdd.rerank_measured(cfg)
    return {"enabled": bool(cfg["qmd"].get("daemon", True)), "running": bool(st), "port": st["port"] if st else None,
            "since": st.get("started") if st else None, "rerank_setting": cfg["qmd"].get("rerank", "auto"),
            "rerank_on": qmdd.use_rerank(cfg), "rerank_seconds": m["seconds"] if m else None,
            "rerank_max": float(cfg["qmd"].get("rerank_max_seconds", 2.0))}


def bulk(app: Any, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """对一批文档做同一个操作。逐篇做，某一篇失败不影响其余；返回每篇的结果。"""
    if not isinstance(body.get("ids") or [], list):
        raise KBError("ids 应该是数组")
    ids = [str(i) for i in (body.get("ids") or []) if re.fullmatch(r"[0-9a-f]{4,10}", str(i))][:200]
    act, category = str(body.get("action") or ""), str(body.get("category") or "") or None
    if not ids:
        raise KBError("没有选中文档")
    if act not in ("approve", "reject", "remove", "move", "retry"):
        raise KBError("没有这个操作")
    if act == "move" and category not in app.cfg.categories:
        raise KBError("改分类需要选一个分类")
    done, failed, need_sync, need_reindex = [], [], False, False
    trashed: list[str] = []                     # 进了回收站的：界面据此给“撤销”
    for i in ids:
        try:
            guard(app, who, i)
            if act == "retry":
                retry_item(app, who, i)
                done.append(i)
                continue
            with app.writing():
                if act in ("approve", "reject"):
                    r = app.store.get(i)
                    if r and r["status"] == "blocked_sensitive" and act == "reject":
                        res = release_item(app.cfg, app.store, i, "reject", by=who["name"])
                    else:
                        res = approve_item(app.cfg, app.store, i, category, reject=act == "reject", by=who["name"])
                    trashed += [i] if res.get("trashed") else []
                    need_sync = need_sync or res["status"] == "archived"
                elif act == "remove":
                    res = remove_item(app.cfg, app.store, i, purge=bool(body.get("purge")), by=who["name"])
                    trashed += [i] if res.get("trashed") else []
                    need_sync = need_sync or res["was"] in SEARCHABLE
                    need_reindex = need_reindex or res["was"] in SEARCHABLE
                else:
                    res = move_item(app.cfg, app.store, i, category)
                    need_sync = need_reindex = True
            done.append(i)
        except KBError as e:
            failed.append({"id": i, "error": str(e)})
    if need_reindex:
        _reindex(app)
    if need_sync:
        app.schedule_sync()
    verb = {"approve": "已入库", "reject": "已丢弃", "remove": "已删除", "move": "已改分类", "retry": "已重新排队"}[act]
    found = f"，{trash.keep_days(app.cfg)} 天内可以在回收站找回" if trashed else ""
    return {"done": done, "failed": failed, "trashed": trashed,
            "message": f"{verb} {len(done)} 篇{found}" + (f"，{len(failed)} 篇没有成功：{failed[0]['error']}" if failed else "")}


def trash_route(app: Any, who: dict[str, Any], method: str, rest: list[str], q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """后台的回收站：列出、彻底删除一条、清空（可以只清选中的）。私密条目要私密权限：没有就不列、不计数、删不了。"""
    private = bool(who["allow_private"])
    days = trash.keep_days(app.cfg)
    if method == "GET" and not rest:
        rows = trash.entries(app.cfg, private=private, q=q.get("q") or "") if days else []
        keep = ("id", "title", "kind", "category", "was", "source", "deleted_at", "by", "expires_at", "bytes")
        return {"keep_days": days, "total": len(rows), "bytes": sum(int(r.get("bytes") or 0) for r in rows),
                "items": [{**{k: r.get(k) for k in keep}, "private": r.get("privacy") == "local"} for r in rows]}
    if method == "DELETE" and len(rest) == 1:
        info = trash.get(app.cfg, rest[0])
        if info is None and rest[0] not in trash.broken(app.cfg):
            raise KBError("回收站里没有这篇", 404)
        if info and info.get("privacy") == "local" and not private:
            raise KBError("这是私密文档，当前令牌没有私密权限", 403)
        with app.writing():
            trash.purge(app.cfg, rest[0])
        return {"id": rest[0], "message": f"已彻底删除《{(info or {}).get('title') or rest[0]}》"}
    if method == "DELETE" and not rest:
        ids = body.get("ids")
        if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)):
            raise KBError("ids 应该是条目 ID 的列表")
        if body.get("q") is not None and not isinstance(body["q"], str):
            raise KBError("q 应该是一段文字")
        # 带着筛选的词清空：只清筛出来的（T77；以前对话框写的是筛出来的篇数，清的却是整个回收站）
        rows = [r for r in trash.entries(app.cfg, private=private, q=(body.get("q") or "").strip())
                if ids is None or r["id"] in ids]
        with app.writing():
            gone = [r for r in rows if trash.purge(app.cfg, r["id"])]
        return {"removed": len(gone), "bytes": sum(int(r.get("bytes") or 0) for r in gone), "message": f"已彻底删除 {len(gone)} 篇"}
    raise KBError("没有这个接口", 404)


def stats_view(app: Any, q: dict[str, str]) -> dict[str, Any]:
    from . import evalset, stats
    try:
        days = max(0.0, min(float(q.get("days") or 30), 3650))
    except ValueError:
        days = 30.0
    out = stats.compute(app.cfg, app.store, days=days, top=12)
    last = evalset.previous(app.cfg)
    try:
        count = len(evalset.load(app.cfg))
    except KBError:
        count = 0
    out["eval"] = {"count": count, "last": {"at": last.get("at"), "count": last.get("count"), "modes": {
        k: {x: m.get(x) for x in ("top1", "top3", "found", "mrr", "seconds")} for k, m in last.get("modes", {}).items()}}
        if last else None}
    from . import usage
    out["llm"] = usage.summary(app.cfg, app.store, int(days))      # 模型调用次数和 token 数；days=0 是留着的全部（90 天）
    return out


def item_detail(app: Any, who: dict[str, Any], item_id: str) -> dict[str, Any]:
    r = app.store.get(item_id)
    if not r:
        raise KBError("没有这篇文档", 404)
    d = _item(r)
    d["preview"], d["preview_note"], d["assets"] = "", "", {}
    if r["doc_path"]:
        if tagmod.private_doc(app.cfg, app.store, row=r) and not who["allow_private"]:
            d["preview_note"] = "这是私密文档。当前令牌没有私密权限，不显示正文。"
        else:
            p = (app.cfg.root / r["doc_path"]).resolve()
            if app.cfg.root in p.parents and p.is_file():
                text = p.read_text(encoding="utf-8", errors="replace")
                meta = read_frontmatter(p)[0]
                d["note"], d["tags"] = str(meta.get("note") or ""), [str(t) for t in meta.get("tags") or []]
                d["previous_sources"] = [str(v) for v in meta.get("previous_versions") or []]   # 旧原件的记录；正文的旧版本走 /versions 接口
                d["captured_at"], d["link_dead"] = str(meta.get("captured_at") or ""), bool(meta.get("link_dead"))
                d["excerpt"] = bool(meta.get("excerpt"))
                d["origin_url"], d["origin_title"] = str(meta.get("origin_url") or ""), str(meta.get("origin_title") or "")
                d["code_blocks"], d["code_sha256"] = as_int(meta.get("code_blocks")), str(meta.get("code_sha256") or "")
                body = read_frontmatter(p)[1].lstrip("\n")
                d["body"] = body if len(body) <= 400_000 else None      # 太长的不在网页里改
                d["trust"] = str(meta.get("trust") or "")
                from . import assets
                d["assets"] = assets.for_text(app.cfg, r, text)      # 存在本地的正文图片：{正文里的地址: 文件名}
                d["preview"] = text[:30000]
                if len(text) > 30000:
                    d["preview_note"] = f"正文共 {len(text)} 字，这里只显示前 30000 字。"
    return d


def _reindex(app: Any) -> None:
    """马上把删除或挪走的文档从索引里拿掉；正在同步时不等，调用方随后安排的同步会带上。"""
    from .manage import reindex
    reindex(app.cfg, wait=5)


def retry_item(app: Any, who: dict[str, Any], item_id: str) -> dict[str, Any]:
    r = app.store.get(item_id)
    if not r:
        raise KBError("没有这篇文档", 404)
    key = r["source_key"]
    src = key[5:] if key.startswith("file:") else key
    if key.startswith("file:") and not Path(src).is_file():
        raise KBError("原文件已经不在了，无法重试；请重新提交", 409)
    job = app.store.queue_waiting("add", src)        # 这一篇已经排着重试了：不再排一个，免得调两遍模型（T98）
    if job:
        return {"job": job}
    job = __import__("uuid").uuid4().hex[:12]
    opts = {"private": tagmod.private_doc(app.cfg, app.store, row=r), "force": True}     # 只在文档头部标了私密的也算（T89）
    app.store.queue_add(job, "add", src, Path(src).name if key.startswith("file:") else src,
                        json.dumps(opts), who["name"])
    app._wake.set()
    return {"job": job}


def action(app: Any, who: dict[str, Any], name: str, body: dict[str, Any]) -> dict[str, Any]:
    if name == "sync":
        return {"job": app.enqueue("sync", who, "生成流程卡并更新索引")}
    if name == "refresh":
        if body.get("type") == "web":
            return {"job": app.enqueue("refresh", who, "检查网页有没有更新", {"type": "web"})}
        return {"job": app.enqueue("refresh", who, "更新 GitHub 项目信息")}
    if name == "remind-test":
        from . import remind
        try:
            remind.push(app.cfg, "这是一条测试推送")
        except KBError:
            raise
        except Exception as e:
            raise KBError(f"推送失败：{remind.push_error(e)}", 502) from None
        return {"message": "已发出，去手机上看看收到没有"}
    if name == "backup":
        return {"job": app.enqueue("backup", who, "备份知识库")}
    if name == "publish":
        if not (app.cfg["git"].get("remote") or "").strip():
            raise KBError("没有配置 Git 镜像（kb.toml 的 [git] remote）")
        return {"job": app.enqueue("publish", who, "发布 Git 镜像")}
    if name == "qmd":
        from . import qmdd
        qmdd.stop(app.cfg)
        try:
            st = qmdd.start(app.cfg)
        except RuntimeError as e:
            raise KBError(str(e), 500) from None
        import threading
        threading.Thread(target=qmdd.warm, args=(app.cfg,), daemon=True).start()
        return {"ok": True, "message": f"常驻 QMD 已重新启动（端口 {st['port']}）"}
    if name == "retry":
        want = ("blocked_private", "failed") if body.get("all") else ("blocked_private",)
        n, job = 0, ""
        for r in app.store.list():
            if r["status"] in want:
                try:
                    job = retry_item(app, who, r["id"])["job"]
                    n += 1
                except KBError:
                    pass
        return {"queued": n, "job": job}
    if name == "doctor":
        cmd = [sys.executable, "-m", "kb", "--config", str(app.cfg.file), "doctor"]
        if not body.get("full"):
            cmd.append("--quick")
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900 if body.get("full") else 90,
                               cwd=app.cfg.root)
            return {"ok": p.returncode == 0, "output": (p.stdout + p.stderr).strip()}
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": "检查超时。"}
    raise KBError("没有这个操作", 404)


def _scan_settings(cfg: Config) -> dict[str, Any]:
    """入库前查哪几类敏感信息。只读：规则只能在 kb.toml 里改。missing 是显式写了 scan_rules 而没带上的默认规则。"""
    from . import sensitive
    rules = list(cfg["privacy"].get("scan_rules") or sensitive.DEFAULT_RULES)
    named = lambda names: [{"name": n, "label": sensitive.LABELS.get(n, n)} for n in names]
    return {"enabled": bool(cfg["privacy"].get("scan", True)), "rules": named(rules),
            "missing": named([n for n in sensitive.DEFAULT_RULES if n not in rules])}


def settings_get(app: Any) -> dict[str, Any]:
    cfg: Config = app.cfg
    cats = [{"name": n, "description": c.get("description", ""), "local_only": bool(c.get("local_only")),
             "from_file": n in cfg.file_categories} for n, c in cfg.categories.items()]
    from .manage import unsealed
    count: dict[str, int] = {}                    # 每个分类里现在有几篇不是私密的：把分类改成“仅本地”之前，网页拿它说清楚会动多少篇（T86）
    for r in app.store.list():
        if r["status"] in ("archived", "review", "gone") and r["doc_path"] and r["privacy"] != "local" and r["category"]:
            count[r["category"]] = count.get(r["category"], 0) + 1
    for c in cats:
        c["open_docs"] = count.get(c["name"], 0)
    left = unsealed(cfg, app.store)
    return {"pipeline": {k: cfg["pipeline"][k] for k in THRESHOLDS}, "categories": cats,
            "privacy_rules": cfg["privacy"].get("rules") or [], "scan": _scan_settings(cfg),
            "trash": {"keep_days": trash.keep_days(cfg)},
            "models": {"external": _model(cfg.llm("external")), "local": _model(cfg.llm("local"))},
            "unsealed": left,                     # “仅本地”分类里还没标私密的（改了 kb.toml 而不是在网页上改的）
            "config_file": str(cfg.file), "overlay_file": str(cfg.overlay_file)}


_settings_lock = threading.Lock()


def settings_put(app: Any, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """两个管理页面同时保存（一个存阈值、一个存分类表）以前各从同一份旧设置出发，后写的盖掉先写的（T99）。"""
    with _settings_lock:
        return _settings_put(app, who, body)


def _settings_put(app: Any, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    cfg: Config = app.cfg
    try:                                          # 存完要重新读一遍配置：kb.toml 在服务开着的时候被改坏了，就先说，不能存一半（T89）
        Config(cfg.file)
    except (ConfigError, SystemExit, OSError) as e:
        raise KBError(f"kb.toml 现在读不了，设置没有保存。先在中心机上把它改好：{str(e).replace('[错误] ', '')}", 409) from None
    overlay = dict(cfg.overlay)
    if isinstance(body.get("pipeline"), dict):
        pl = dict(overlay.get("pipeline") or {})
        for k, v in body["pipeline"].items():
            if k not in THRESHOLDS:
                raise KBError(f"不能在网页上修改 {k}")
            typ, lo, hi = THRESHOLDS[k]
            try:
                v = typ(v)
            except (TypeError, ValueError, OverflowError):
                raise KBError(f"{k} 的值不合法") from None
            if not lo <= v <= hi:
                raise KBError(f"{k} 要在 {lo} 到 {hi} 之间")
            pl[k] = v
        overlay["pipeline"] = pl
    if isinstance(body.get("trash"), dict):
        try:
            days = int(body["trash"].get("keep_days"))
        except (TypeError, ValueError, OverflowError):
            raise KBError("回收站保留天数要是整数") from None
        if not 0 <= days <= 365:
            raise KBError("回收站保留天数要在 0 到 365 之间（0 是关闭回收站）")
        overlay["trash"] = {"keep_days": days}
    newly: set[str] = set()                       # 这次改成“仅本地”的分类：里面已有的文档跟着标成私密（T86）
    if isinstance(body.get("categories"), list):
        cats = dict(overlay.get("categories") or {})
        for c in body["categories"]:
            if not isinstance(c, dict):
                raise KBError("categories 的每一项应该是对象")
            name = str(c.get("name") or "").strip()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", name):
                raise KBError(f"分类名 {name!r} 不合法：用小写字母开头，只含小写字母、数字、- 和 _，2 到 31 个字符")
            desc = str(c.get("description") or "").strip()[:300]
            if not desc:
                raise KBError(f"分类 {name} 需要一句说明，模型靠它来分类")
            was = cfg.categories.get(name) or {}
            if was.get("local_only") and not c.get("local_only") and not who["allow_private"]:
                raise KBError(f"分类 {name} 现在是“仅本地模型处理”。取消它会让里面的内容可以外发，当前令牌没有私密权限，不能改", 403)
            cats[name] = {"description": desc, "local_only": bool(c.get("local_only"))}
            if c.get("local_only") and not was.get("local_only"):
                newly.add(name)
        overlay["categories"] = cats
    cfg.save_overlay(overlay)
    app.cfg = Config(cfg.file)                    # 重新读取，后续请求立即生效
    from . import tags as tagmod
    tagmod.drop_adopted(app.cfg, app.store)       # 采纳了的分类建议（分类表里有了同名分类）从队列里去掉
    sealed: dict[str, int] = {}
    if body.get("seal") is True:                  # 网页上“把以前的也标成私密”：不限这次改的分类，kb.toml 里改的也一起补
        newly = None
    if newly is None or newly:
        from .manage import seal_local_only
        with app.writing():
            sealed = seal_local_only(app.cfg, app.store, newly)
        if sealed:
            _reindex(app)                         # 马上从普通索引里撤掉；私密那一套由随后的同步生成
            app.schedule_sync()
    return {**settings_get(app), "sealed": sealed}


def tokens_get(app: Any) -> dict[str, Any]:
    return {"tokens": [{"name": t["name"], "scope": t["scope"], "allow_private": bool(t["allow_private"]),
                        "created_at": t["created_at"], "last_used": t["last_used"]} for t in app.store.token_list()]}


def token_add(app: Any, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    from .server import check_token_name, new_token
    name = check_token_name(str(body.get("name") or "").strip())
    if body.get("allow_private") and not who["allow_private"]:
        raise KBError("当前令牌没有私密权限，不能签发带私密权限的令牌。请在中心机上用 kb token add --allow-private 生成", 403)
    scope = body.get("scope") or "read"
    if scope not in ("read", "write", "admin"):
        raise KBError("权限只能是 read、write 或 admin")
    if any(t["name"] == name for t in app.store.token_list()):
        raise KBError(f"已有名为 {name} 的令牌", 409)
    tok, sha = new_token()
    app.store.token_add(name, sha, scope, bool(body.get("allow_private")))
    return {"name": name, "token": tok}


def token_revoke(app: Any, who: dict[str, Any], name: str) -> dict[str, Any]:
    rows = app.store.token_list()
    if name == who["name"]:
        raise KBError("不能吊销当前登录用的令牌", 409)
    if not any(t["name"] == name for t in rows):
        raise KBError("没有这个令牌", 404)
    app.store.token_revoke(name)
    return {"ok": True}


def suggestions_route(app: Any, who: dict[str, Any], method: str, q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """分类建议队列：列出、忽略、恢复。采纳走 PUT settings 新增分类，不在这里。"""
    from . import tags as T
    if method == "POST":
        with app.writing():
            return T.suggestion_act(app.store, str(body.get("name") or ""), str(body.get("action") or ""))
    want = q.get("status") or "open"
    if want not in ("open", "ignored", "all"):
        raise KBError("status 只能是 open、ignored 或 all")
    out = []
    for x in T.suggestions(app.store):
        status = "ignored" if x.get("status") == "ignored" else "open"
        if want != "all" and status != want:
            continue
        items = []
        for doc_id in x.get("examples") or []:               # 例子按存下的 ID 现查：已经不在库里的不出现
            r = app.store.get(str(doc_id))
            if r is not None and r["status"] not in ("removed", "rejected") \
                    and (who["allow_private"] or not tagmod.private_doc(app.cfg, app.store, row=r)):     # 没有私密权限：私密文档的标题不出现（T55）
                items.append({"id": r["id"], "title": r["title"] or "", "status": r["status"]})
        out.append({"name": x["name"], "description": x.get("description") or "", "count": int(x.get("count") or 0),
                    "ignored_count": int(x.get("ignored_count") or 0), "items": items,
                    "first_at": x.get("first_at"), "last_at": x.get("last_at"), "status": status})
    out.sort(key=lambda s: (-s["count"], s["name"]))
    return {"suggestions": out}


_CHECK_CACHE: dict[tuple[str, bool], tuple[str, dict[str, Any]]] = {}     # (知识库目录, 看不看得到私密) → (指纹, 体检结果)
_CHECK_LOCK = threading.Lock()


def _check_print(idx: Any, private: bool) -> str:
    """体检结果只取决于这些：每篇文档的头部（按文件的修改时间和大小）、别名表、“不是重复”表、区分大小写的词、
    今天是哪天（“只用过一次”按入库满 30 天算）。任何一样变了，指纹就变。"""
    h = hashlib.sha1()
    for rel in sorted(idx.heads):
        f = idx.heads[rel]
        h.update(f"{rel}\0{f.get('mtime_ns')}\0{f.get('size')}\0{f.get('ov', '')}\n".encode())
    h.update(json.dumps([sorted(idx.aliases.items()), sorted(sorted(p) for p in idx.not_dup), sorted(idx.exact),
                         time.strftime("%Y-%m-%d"), private], ensure_ascii=False).encode())
    return h.hexdigest()


def cached_check(app: Any, idx: Any, private: bool, fresh: bool = False) -> dict[str, Any]:
    """后台“标签”页的体检（T65）：打字找标签、翻页都要它，库没变就用上一次的，不再每次重算。
    只在 kb serve 的内存里，不落盘；看得到私密的和看不到的各一份。算出新的、而且看的是整个库时，顺手记下数量（T47）。
    返回的是缓存里那一份：调用方不要改它（要改就先复制）。"""
    from . import tags as T
    key, fp = (str(app.cfg.root), private), _check_print(idx, private)
    with _CHECK_LOCK:
        hit = _CHECK_CACHE.get(key)
    if hit and hit[0] == fp and not fresh:
        return hit[1]
    res = T.check(app.cfg, idx, suggest=False)              # 建议只给返回的这一页算（T52）
    res["sure"] = sum(1 for g in res["duplicates"] if g["confidence"] == "sure")
    res["duplicates_tags"] = len({t["name"] for g in res["duplicates"] for t in g["tags"]})
    if private:                                             # 看的是整个库：数量记下来，侧栏、概览、kb doctor 跟着变（T47）
        T.record_check(app.store, res)
    with _CHECK_LOCK:
        _CHECK_CACHE[key] = (fp, res)
    return res


def tags_route(app: Any, who: dict[str, Any], method: str, path: str, q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """标签治理：体检、合并、去掉、别名、“不是重复”。都是 kb/tags.py 里那几个函数的界面。"""
    from . import tags as T
    from .server import num
    cfg, store = app.cfg, app.store
    if path == "tags/check" and method == "GET":
        idx = T.load_index(cfg, store, fresh=True)
        idx = idx if who["allow_private"] else idx.public(store.private_ids())      # 没有私密权限：私密文档的标签、标题都不出现
        limit = max(1, min(num(q.get("limit"), 50, "limit"), 500))
        s_limit = max(1, min(num(q.get("singletons_limit"), limit, "singletons_limit"), 500))      # 只用过一次的分页（T51）
        s_off = max(0, num(q.get("singletons_offset"), 0, "singletons_offset"))
        d_off = max(0, num(q.get("duplicates_offset"), 0, "duplicates_offset"))                    # 疑似重复的分页（T65）
        res = cached_check(app, idx, bool(who["allow_private"]), fresh=q.get("fresh") in ("1", "true"))
        dupes, singles = res["duplicates"], res["singletons"]
        word = T.alias_key(q.get("q") or "")                # 和 GET /v1/tags 的 q 一样比
        if word:                                            # 找标签（T50）：截断前筛，只用过一次的超过 limit 个时后面的也找得到
            dupes = [g for g in dupes if any(word in T.alias_key(t["name"]) for t in g["tags"])]
            singles = [t for t in singles if word in T.alias_key(t["name"])]
        return {"total": len(idx.tags), "duplicates": dupes[d_off:d_off + limit],
                "singletons": T.fill_suggest(idx, [dict(t) for t in singles[s_off:s_off + s_limit]]),      # 复制一份再填：缓存里的不动
                "duplicates_sure": sum(1 for g in dupes if g["confidence"] == "sure") if word else res["sure"],   # “确定”那一档的组数（筛出来的里面）
                "duplicates_total": len(res["duplicates"]), "singletons_total": len(res["singletons"]),     # 截断前、筛之前的个数（T49）
                "duplicates_found": len(dupes), "singletons_found": len(singles),                           # 筛出来的个数（T50）
                "duplicates_tags": res["duplicates_tags"],
                "docs": len(idx.docs), "uses": sum(t.count for t in idx.tags.values()),
                "aliases": dict(sorted(idx.aliases.items())), "recorded": sorted(T.recorded_aliases(store))}
    if path == "tags/merge" and method == "POST":
        src = body.get("from")
        if isinstance(src, str):
            src = [src]
        if not isinstance(src, list) or not src:
            raise KBError("from 不能为空：要给出被合并的标签")
        if len(src) > 50:
            raise KBError("一次最多合并 50 个标签")
        with app.writing():
            res = T.merge(cfg, store, [str(x) for x in src], str(body.get("to") or ""),
                          alias=body.get("alias") is not False, dry_run=bool(body.get("dry_run")),
                          private=bool(who["allow_private"]))
        if not body.get("dry_run"):
            print(f"[tags] {who['name']} 把 {'、'.join(res['merged'])} 合并到 {res['to']}，改了 {res['changed']} 篇",
                  file=sys.stderr, flush=True)
            if res["touched"]:
                app.schedule_sync()
        return res
    if path == "tags/remove" and method == "POST":           # T42：从所有文档上去掉这些标签
        names = body.get("tags")
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, list) or not names:
            raise KBError("tags 不能为空：要给出去掉的标签")
        if len(names) > 50:
            raise KBError("一次最多去掉 50 个标签")
        with app.writing():
            res = T.remove(cfg, store, [x for x in names if isinstance(x, str)], dry_run=bool(body.get("dry_run")),
                           private=bool(who["allow_private"]))
        if not body.get("dry_run"):
            print(f"[tags] {who['name']} 去掉了标签 {'、'.join(res['removed'])}，改了 {res['changed']} 篇",
                  file=sys.stderr, flush=True)
            if res["touched"]:
                app.schedule_sync()
        return res
    if path == "tags/alias" and method == "POST":
        with app.writing():
            res = T.alias(cfg, store, str(body.get("alias") or ""), str(body.get("tag") or ""))
        print(f"[tags] {who['name']} 记了一条别名：{res['alias']} → {res['tag']}", file=sys.stderr, flush=True)
        return res
    if path == "tags/alias" and method == "DELETE":
        name = str(body.get("alias") or q.get("alias") or "").strip()
        if not name:
            raise KBError("alias 不能为空")
        with app.writing():
            done = T.unalias(cfg, store, name)
        if not done:
            if T.alias_key(name) in T.load_index(cfg, store, fresh=True).aliases:
                raise KBError("这条别名写在 kb.toml 里或是内置的，不能在这里删")
            raise KBError("没有这条别名", 404)
        return {"message": f"已删除别名 {name}"}
    if path == "tags/notdup" and method == "POST":
        with app.writing():
            return T.not_dup(cfg, store, str(body.get("a") or ""), str(body.get("b") or ""))
    raise KBError("没有这个接口", 404)


def route(app: Any, who: dict[str, Any], method: str, path: str, q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    parts = path.split("/")
    if method == "GET" and path == "overview":
        return overview(app, who)
    if method == "GET" and path == "items":
        from .server import num
        limit = max(1, min(num(q.get("limit"), 30, "limit"), 100))
        from .server import TYPE_KINDS
        kind = q.get("type") or ""
        word = (q.get("q") or "").strip()
        tagged: tuple[str, ...] = ()
        if word:                                           # 筛选词正好是一个标签：把用了它的文档也列出来
            from . import tags as T
            index = T.load_index(app.cfg, app.store)
            info = index.tags.get(index.key(word))
            tagged = tuple(info.docs) if info else ()
        hide: tuple[str, ...] = ()
        if not who["allow_private"]:                       # 只在头部标了私密的：状态库筛不掉，这里补上（通常一篇都没有）
            from . import tags as T
            hide = tuple(sorted(T.private_ids(app.cfg, app.store) - app.store.private_ids()))[:900]
        rows, total = app.store.items_page(q.get("status") or None, word or None,
                                           limit, min(10 ** 9, max(0, num(q.get("offset"), 0, "offset"))),
                                           kinds=TYPE_KINDS.get(kind, (kind,) if kind else ()),
                                           sort=q.get("sort") or "updated", desc=q.get("dir") != "asc",
                                           category=q.get("category") or None, hide_private=not who["allow_private"], also_ids=tagged, hide_ids=hide)
        return {"total": total, "items": [_item(r) for r in rows]}
    if path == "items/bulk" and method == "POST":
        return bulk(app, who, body)
    if path == "stats" and method == "GET":
        return stats_view(app, q)
    if path == "inbox" and method == "GET":
        return inbox_list(app)
    if path == "inbox" and method == "POST":
        return inbox_act(app, who, body)
    if parts[0] == "items" and len(parts) >= 2:
        guard(app, who, parts[1])
    if parts[0] == "items" and len(parts) == 2 and method == "GET":
        return item_detail(app, who, parts[1])
    if parts[0] == "items" and len(parts) == 3 and method == "POST":
        if parts[2] == "retry":
            return retry_item(app, who, parts[1])
        if parts[2] in ("release", "move", "edit"):
            with app.writing():
                if parts[2] == "release":
                    res = release_item(app.cfg, app.store, parts[1], str(body.get("action") or ""), by=who["name"])
                elif parts[2] == "move":
                    res = move_item(app.cfg, app.store, parts[1], str(body.get("category") or ""),
                                    make_public=bool(body.get("make_public")))
                else:
                    tags = body.get("tags")
                    if isinstance(tags, str):
                        tags = re.split(r"[,，]", tags)
                    res = edit_item(app.cfg, app.store, parts[1], title=body.get("title"), note=body.get("note"),
                                    tags=tags)
            if parts[2] == "move":
                _reindex(app)                     # 在写入锁外面（T98）
            if res.get("status") in SEARCHABLE:
                app.schedule_sync()
            keep = ("id", "status", "message", "category", "privacy", "title", "reasons", "trashed")
            return {k: res[k] for k in keep if res.get(k) is not None}
        if parts[2] in ("approve", "reject"):
            with app.writing():
                held = app.store.find_prefix(parts[1])
                if parts[2] == "reject" and len(held) == 1 and held[0]["status"] == "blocked_sensitive":
                    return release_item(app.cfg, app.store, parts[1], "reject", by=who["name"])      # 和批量丢弃一样：被拦下的也能直接丢
                res = approve_item(app.cfg, app.store, parts[1], body.get("category") or None,
                                   reject=parts[2] == "reject", keep_suspicious=bool(body.get("keep_suspicious")), by=who["name"])
            if res["status"] == "archived":
                app.schedule_sync()
            return res
    if parts[0] == "items" and len(parts) == 2 and method == "DELETE":
        with app.writing():
            res = remove_item(app.cfg, app.store, parts[1], purge=q.get("purge") in ("1", "true"), by=who["name"])
        _reindex(app)
        if res["was"] in SEARCHABLE:
            app.schedule_sync()               # 同步时会清掉残留并更新镜像
        return {"id": res["id"], "status": res["status"], "message": res["message"], "trashed": res["trashed"]}
    if parts[0] == "trash":
        return trash_route(app, who, method, parts[1:], q, body)
    if parts[0] == "actions" and len(parts) == 2 and method == "POST":
        return action(app, who, parts[1], body)
    if method == "GET" and path == "queue":
        from .server import task_view
        return {"tasks": [task_view(r, bool(who["allow_private"]), app.cfg) for r in app.store.queue_recent(40)]}
    if path == "tokens" and method == "GET":
        return tokens_get(app)
    if path == "tokens" and method == "POST":
        return token_add(app, who, body)
    if parts[0] == "tokens" and len(parts) == 2 and method == "DELETE":
        return token_revoke(app, who, parts[1])
    if parts[0] == "tags":
        return tags_route(app, who, method, path, q, body)
    if path == "categories/suggestions" and method in ("GET", "POST"):
        return suggestions_route(app, who, method, q, body)
    if path == "settings" and method == "GET":
        return settings_get(app)
    if path == "settings" and method == "PUT":
        return settings_put(app, who, body)
    raise KBError("没有这个接口", 404)
