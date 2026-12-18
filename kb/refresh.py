"""检查已入库的网页有没有更新（kb refresh --type web）。

对每个网页重新抓取一次，和上次留存的原件转换出来的正文比较：
  - 正文没有实质变化：只记下检查时间，不调用模型；
  - 正文变了：重新处理，分类、标题、标签沿用原来的，上一版的原件留在 sources/ 里；
  - 原链接已失效（404、410、页面提示已删除）：文档保留，头部标上 link_dead，查找结果里会提示；
  - 新抓到的正文比原来短很多（多半变成了登录页或提示页）：不覆盖，提醒人工查看。
"""
from __future__ import annotations

import datetime
import shutil
import time
from typing import Any, Callable

from . import convert, fetch, similar
from .config import Config
from .pipeline import EXCERPT_MARK, Options, error_text, outside_lock, process_source, read_frontmatter, update_frontmatter
from .store import Store

CTYPE = {".html": "text/html; charset=utf-8", ".pdf": "application/pdf", ".md": "text/markdown", ".txt": "text/plain"}


def candidates(store: Store, older_than_days: float, limit: int) -> list[Any]:
    """已入库的网页，按上次检查时间从早到晚排；older_than_days 天内检查过的不算。"""
    cutoff = time.time() - older_than_days * 86400
    rows = [r for r in store.list("archived")
            if r["doc_path"] and convert.is_url(r["source_key"]) and r["kind"] != "repo"
            and EXCERPT_MARK not in r["source_key"] and (r["checked_at"] or r["added_at"]) <= cutoff]
    rows.sort(key=lambda r: r["checked_at"] or r["added_at"])
    return rows[:limit] if limit > 0 else rows


def _markdown(cfg: Config, url: str, data: bytes, ctype: str, tag: str) -> str:
    tmp = cfg.path("state").parent / f"tmp-refresh-{tag}"
    try:
        return convert.convert_url(url, tmp, 30, None, 0, fetcher=lambda u: (data, u, ctype, "direct")).markdown
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_one(cfg: Config, store: Store, r: Any) -> dict[str, Any]:
    """检查一篇。返回 {result: unchanged|updated|dead|shrunk|failed|skipped, message}。"""
    doc = cfg.root / r["doc_path"]
    url = r["source_key"]
    if not doc.is_file():
        return {"result": "skipped", "message": "文档文件不在了"}
    meta, _ = read_frontmatter(doc)
    private = r["privacy"] == "local" or meta.get("privacy") == "local"      # 状态库和头部哪边写了都算（tags.private_doc 的规矩）
    today = datetime.date.today().isoformat()
    got: Any = None
    err: Exception | None = None
    try:
        with outside_lock():                     # 抓网页时不拿着写入锁（T80）
            got = fetch.fetch(url, cfg["fetch"], cfg["pipeline"]["fetch_timeout"], allow_third_party=not private)
    except Exception as e:
        err = e
    if not doc.is_file():                        # 让出锁的那一会儿被删了、挪走了
        return {"result": "skipped", "message": "文档文件不在了"}
    try:
        if err is not None:
            raise err
        data, final, ctype, via = got
    except fetch.FetchGone as e:
        store.set_fields(r["id"], checked_at=time.time())
        if not meta.get("link_dead"):
            update_frontmatter(doc, {"link_dead": True, "link_checked": today})
        return {"result": "dead", "message": f"原链接已失效（{e}），库里的这份已是唯一的副本", "touched": not meta.get("link_dead")}
    except Exception as e:                       # 被限制、超时、断网：这次不算，下次再查
        return {"result": "failed", "message": error_text(e)[:200]}

    old_file = (cfg.root / str(meta.get("source_file") or "")).resolve()
    old_md = None
    if cfg.path("sources") in old_file.parents and old_file.is_file():
        if old_file.read_bytes() == data:
            old_md = new_md = ""                 # 一个字节都没变
        else:
            try:
                old_md = _markdown(cfg, url, old_file.read_bytes(), CTYPE.get(old_file.suffix, ctype), r["id"] + "a")
                new_md = _markdown(cfg, final, data, ctype, r["id"] + "b")
            except convert.NeedsVision:
                old_md = None                    # 扫描件之类：没法便宜地比较，按“有变化”处理
            except Exception as e:
                return {"result": "failed", "message": f"新抓到的内容无法转换：{e}"[:200]}
    back = {"link_dead": None, "link_checked": None} if meta.get("link_dead") else {}
    if old_md is not None:
        diff = similar.changed_chars(old_md, new_md)
        if diff < int(cfg["refresh"].get("min_change_chars", 80)):
            store.set_fields(r["id"], checked_at=time.time())
            touched = bool(back) and update_frontmatter(doc, back)     # 链接恢复了：去掉失效标记
            return {"result": "unchanged", "message": "没有变化", "touched": touched}
        if len(similar.normalize(new_md)) < 0.5 * len(similar.normalize(old_md)):
            store.set_fields(r["id"], checked_at=time.time())
            return {"result": "shrunk", "message": "新抓到的正文不到原来的一半，可能变成了登录页或提示页；没有覆盖，请打开原链接看一下"}

    if old_md is not None and new_md and not private and cfg["privacy"].get("scan", True):
        # 网页上新出现了密钥、密码这类东西：照常重新入库的话会被敏感扫描拦下，库里好好的那一篇就被挪进“已拦下”了（T84）。
        # 这里先看一眼：比旧版本多出来的才算，多出来就不动库里的，说清楚。
        # 私密文档、关了敏感扫描的库，入库时本来就不扫，这里也不挡（T87）。
        from . import sensitive
        rules = tuple(cfg["privacy"].get("scan_rules") or sensitive.DEFAULT_RULES)
        seen = {sensitive.fingerprint(f) for f in sensitive.scan(old_md, rules)}
        fresh = [f for f in sensitive.scan(new_md, rules) if sensitive.fingerprint(f) not in seen]
        if fresh:
            return {"result": "failed", "message": "网页上新出现了疑似敏感信息（" + sensitive.summarize(fresh)
                    + "），没有更新，库里保留着原来的版本。打开原链接看一下；确认要存新版本就把这个网址重新添加一次"}

    opts = Options(category=r["category"], title=str(meta.get("title") or ""),      # 旧标签不传回去：用户的选择由入库流水线按 tags_by / user_tags 保留
                   trust=(None if meta.get("edited_at") else meta.get("trust")) or None, private=private, force=True,   # 人改过正文才成了 own：新抓来的内容不沿用
                   prefetched=data if ctype.startswith("text/html") and via == "direct" else None)
    res = process_source(cfg, store, url, opts)
    if res["status"] not in ("archived", "review"):
        from .store import status_label
        why = res.get("error") or "；".join(res.get("reasons") or [])
        return {"result": "failed", "message": f"重新处理后是“{status_label(res['status'])}”" + (f"：{why}" if why else "")}
    return {"result": "updated", "touched": True,
            "message": "内容有更新，已重新处理" + ("；新版本需要人工确认：" + "；".join(res.get("reasons") or [])
                                              if res["status"] == "review" else
                                              # 换掉了人改过正文的那一版：旧版存在哪要说出来（T96；以前只进了状态库）
                                              "".join("；" + w for w in (res.get("reasons") or []) if "versions/" in w))}


def run(cfg: Config, store: Store, older_than_days: float | None = None, limit: int | None = None,
        say: Callable[[str], None] = print) -> dict[str, int]:
    rcfg = cfg["refresh"]
    days = float(rcfg.get("older_than_days", 30) if older_than_days is None else older_than_days)
    rows = candidates(store, days, int(rcfg.get("limit", 50) if limit is None else limit))
    stats = {"checked": 0, "unchanged": 0, "updated": 0, "dead": 0, "shrunk": 0, "failed": 0, "skipped": 0, "touched": 0}
    if not rows:
        say(f"没有需要检查的网页（{days:g} 天内都检查过了）。")
        return stats
    for i, r in enumerate(rows, start=1):
        try:
            res = check_one(cfg, store, r)
        except Exception as e:
            res = {"result": "failed", "message": error_text(e)[:200]}
        stats["checked"] += 1
        stats[res["result"]] += 1
        stats["touched"] += bool(res.get("touched"))
        if res["result"] != "unchanged":
            say(f"  [{i}/{len(rows)}] {r['title'] or r['source_key']}：{res['message']}")
    store.meta_set("last_web_refresh", str(time.time()))
    say(f"检查 {stats['checked']} 个网页：没有变化 {stats['unchanged']} | 有更新 {stats['updated']} | "
        f"链接失效 {stats['dead']} | 疑似变成提示页 {stats['shrunk']} | 没查成 {stats['failed']}")
    return stats
