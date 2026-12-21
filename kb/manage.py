"""管理操作：命令行和网页后台共用。"""
from __future__ import annotations

import contextlib
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Iterator

from . import assets, codeblocks, convert, trash
from .config import Config, as_int, private_file
from .pipeline import EXTRACT_SUFFIX, SUSPECT_END, SUSPECT_START, Options, code_meta, fm_line, list_versions, save_version, versions_dir, process_source, read_frontmatter, refresh_code_meta, update_frontmatter, write_atomic
from .search import KBError, LockLost
from .store import Store, status_label


def _as_list(v: Any) -> list:
    """头部里该是列表的字段被手改成了别的：当成没有，不抛 TypeError。"""
    return v if isinstance(v, list) else []


def _one(store: Store, item_id: str) -> Any:
    item_id = str(item_id).strip().lower()                      # 大写的也认，和 kb read、kb related 一样（T99）
    if not re.fullmatch(r"[0-9a-f]{1,10}", str(item_id)):       # 空串、% 和 _ 在 LIKE 里什么都对得上：先挡掉（T89）
        raise KBError(f"ID {item_id!r} 不对。ID 是 kb recent、kb status 里那一列十位的字母数字，可以只写前几位", 404)
    rows = store.find_prefix(item_id)
    if not rows:
        raise KBError(f"没有 ID 是 {item_id} 的条目（kb recent、kb status 里有 ID）", 404)
    if len(rows) != 1:
        raise KBError(f"ID {item_id!r} 匹配到 {len(rows)} 条记录，多写几位", 400)
    return rows[0]


def _free_name(dest: Path, item_id: str) -> Path:
    """要把文档放到 dest：那里已经有一个别的文档（手工放的、同名的另一篇）就在名字后面加上完整的 ID，不把人家盖掉（T89）。"""
    if not dest.exists():
        return dest
    try:
        owner = str(read_frontmatter(dest)[0].get("id") or "")
    except (OSError, UnicodeDecodeError, ValueError):
        owner = ""
    return dest if owner == item_id else dest.with_name(f"{dest.stem}-{item_id}{dest.suffix}")


def _lock_file(cfg: Config, name: str) -> Path:
    return cfg.path("state").parent / f"{name}.lock"


def serve_lock(state_dir: Path) -> Any:
    """kb serve 活着的时候一直拿着的一把锁（.kb/serve.lock）。拿到返回打开的文件（留着别关），已经有一个在跑返回 None。
    用它挡两件事：同一个库起第二个服务（两边会抢同一个任务队列）；服务开着时 kb restore --force 把状态库换掉（T88）。
    没有 fcntl 的系统上不挡，返回 True。"""
    try:
        import fcntl
    except ImportError:
        return True
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        f = open(state_dir / "serve.lock", "a+", encoding="utf-8")
    except OSError:
        return True
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    except OSError:                # 这个文件系统不支持文件锁（没开锁服务的 NFS、部分网络盘）：和没有 fcntl 一样，不拦（T91）
        f.close()
        return True
    return f


@contextlib.contextmanager
def write_lock(cfg: Config, what: str, wait: float = 0, name: str = "write", notice: bool = False) -> Iterator[None]:
    """跨进程的锁：kb serve、命令行、kb watch 可能同时在跑，用它们错开会互相覆盖的操作。

    有两把，互不相干，所以同步索引的时候照样可以入库：
      write  改动文档本身的操作（入库、确认、删除、改分类……），同一时间只做一个；
      sync   生成流程卡、更新索引、发布镜像，同一时间只做一个。
    wait 是最多等多少秒；等不到就报错，告诉使用者是谁占着。notice=True 时，等待超过两秒会在终端提示一次。
    """
    path = _lock_file(cfg, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(private_file(path), "a+", encoding="utf-8")      # 新建的锁文件也只给自己（T80；以前是 0644，kb doctor --fix 每次都要收一遍）
    try:
        try:
            import fcntl
        except ImportError:                    # Windows 没有 fcntl：不加锁，行为与以前相同
            yield
            return
        state = {"held": False}

        def take(limit: float, tell: bool) -> None:
            start = time.monotonic()           # 单调时钟：合盖再开、对时跳变不会让它一下子“等满了”（T91）
            told = False
            while True:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    f.seek(0)
                    holder = f.read().strip() or "另一个 kb 进程"
                    if time.monotonic() - start >= limit:
                        doing = "同步索引" if name == "sync" else "写入知识库"
                        raise KBError(f"{holder} 正在{doing}，请稍后再试", 423) from None
                    if tell and not told and time.monotonic() - start > 2:
                        told = True
                        print(f"正在等 {holder} 做完（最多等 {int(limit)} 秒）……", file=sys.stderr, flush=True)
                    time.sleep(0.2)
                except OSError:                # 文件系统不支持文件锁：不加锁照做，不是“有人占着”（T91；以前等满 300 秒再报错）
                    state["nolock"] = True
                    return
            f.seek(0)
            f.truncate()
            f.write(f"{what}（进程 {os.getpid()}）")
            f.flush()
            state["held"] = True

        def drop() -> None:
            if state["held"]:                  # 没拿着的时候不动文件：里面写的是别人的名字
                state["held"] = False
                f.seek(0)
                f.truncate()
                fcntl.flock(f, fcntl.LOCK_UN)

        take(wait, notice)
        try:
            if name == "write":                # 抓网页、调模型时让出去，回来再拿（pipeline.outside_lock，T80）；拿回来最少等 10 分钟
                from .pipeline import lock_hooks
                def retake() -> None:
                    try:
                        take(max(wait, 600), False)
                    except KBError as e:
                        raise LockLost(f"{e}（处理到一半把写入锁让了出去，没能拿回来；这一批没做完的停下了，等对方做完再试）", 423) from None

                with lock_hooks(drop, retake):
                    yield
            else:
                yield
        finally:
            drop()
    finally:
        f.close()


def lock_holder(cfg: Config, name: str) -> str | None:
    """这把锁现在被谁占着（例如“kb sync（进程 123）”）；没人占时返回 None。"""
    path = _lock_file(cfg, name)
    try:
        import fcntl
        f = open(path, "a+", encoding="utf-8")
    except (ImportError, OSError):
        return None
    try:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.seek(0)
            return f.read().strip() or "另一个 kb 进程"
        except OSError:
            return None
        fcntl.flock(f, fcntl.LOCK_UN)
        return None
    finally:
        f.close()


def reindex(cfg: Config, wait: float = 20) -> bool:
    """文档被删除或挪走后，马上把它从索引里拿掉（不调用模型，很快）。流程卡和向量等下次同步。
    正在同步时不抢着做：返回 False，由那次同步或下一次同步带上。"""
    import shutil
    import subprocess
    from .search import qmd_env
    if not shutil.which("qmd"):
        return False
    try:
        with write_lock(cfg, "更新索引", wait=wait, name="sync"):
            subprocess.run(["qmd", "update"], cwd=cfg.root, env=qmd_env(cfg.root), capture_output=True, timeout=1800)
        return True
    except (KBError, subprocess.TimeoutExpired):
        return False


COLLECTION_ROW = re.compile(r"^- \[(?P<title>.*)\]\((?P<url>\S+?)\) — (?P<rest>.*)$")


def scrub_collections(cfg: Config, store: Store) -> int:
    """清单索引页（raw_mds/_collections/）里，后来标成私密、删掉的条目不再露标题和位置（T91）。
    索引页只在导入清单那一刻生成，之后没人维护：里面的文档标成私密后，它的标题和网址还留在这一页上，
    而这一页进普通索引和 Git 镜像。同步和发布镜像之前各扫一遍。返回改了几页。"""
    from . import linklist
    from . import tags as tagmod
    d = cfg.path("library") / "_collections"
    if not d.is_dir():
        return 0
    heads = None
    changed = 0
    for page in sorted(d.glob("*.md")):
        try:
            text = page.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out = []
        for line in text.split("\n"):
            m = COLLECTION_ROW.match(line)
            if m:
                try:
                    r = store.by_key(linklist.source_key(m["url"]))
                except Exception:
                    r = None
                if r is not None:
                    if heads is None:
                        try:
                            heads = tagmod.head_index(cfg, store)
                        except Exception:
                            heads = {}
                    if tagmod.private_doc(cfg, store, row=r, heads=heads):
                        line = "- （私密条目，不在此列出）— 已入库"
                    elif r["status"] in ("removed", "rejected") and "`qmd://" in m["rest"]:
                        line = f"- [{m['title']}]({m['url']}) — 已删除"
            out.append(line)
        new = "\n".join(out)
        if new != text:
            write_atomic(page, new)
            changed += 1
    return changed


def _ready_copies(cfg: Config, doc_path: str) -> list[Path]:
    """一篇已入库文档在索引目录里对应的文件（普通目录和私密目录各看一眼）。"""
    try:
        rel = Path(doc_path).relative_to(cfg["paths"]["library"])
    except ValueError:
        return []
    return [p for p in (cfg.path("ready") / rel, cfg.path("ready_private") / rel) if p.is_file()]


# ---------- “仅本地”分类里以前入库的文档（T86） ----------
# 分类改成“仅本地”之后，新来的内容自动按私密处理；改之前入库的那些，头部和状态库里还是“外部”，
# 照样进普通检索、照样给没有私密权限的令牌看。下面两个函数把它们补标上：只变严，不放宽。
# 标上不等于“没发过”：它们当初是交给外部模型处理的，这一点改不回来。

_SEAL_STATUS = ("archived", "review", "gone")


def unsealed(cfg: Config, store: Store) -> dict[str, int]:
    """每个“仅本地”分类里有几篇还没标成私密。只看状态库，便宜；头部和状态库不一致的由 kb doctor 的对账去报。"""
    out: dict[str, int] = {}
    if not cfg.has_local_only():
        return out
    for r in store.list():
        if r["status"] in _SEAL_STATUS and r["doc_path"] and r["privacy"] != "local" and cfg.local_only(r["category"]):
            out[r["category"]] = out.get(r["category"], 0) + 1
    return out


def seal_doc(cfg: Config, store: Store, item_id: str) -> bool:
    """把一篇标成私密：头部、状态库，检索目录里的副本删掉（下次同步在私密那一套里重新生成）。没有这一条或文件时返回 False。"""
    r = store.get(item_id)
    if not r or not r["doc_path"]:
        return False
    doc = cfg.root / r["doc_path"]
    if not doc.is_file():
        return False
    for p in _ready_copies(cfg, r["doc_path"]):
        p.unlink()
    update_frontmatter(doc, {"privacy": "local"})
    store.patch(r["id"], privacy="local")
    return True


def seal_local_only(cfg: Config, store: Store, only: set[str] | None = None) -> dict[str, int]:
    """“仅本地”分类里没标私密的文档全部补标。only 给了就只管这几个分类。返回 {分类: 标了几篇}。调用方拿着写入锁。"""
    done: dict[str, int] = {}
    for r in store.list():
        cat = r["category"]
        if r["status"] not in _SEAL_STATUS or not r["doc_path"] or r["privacy"] == "local" or not cfg.local_only(cat):
            continue
        if only is not None and cat not in only:
            continue
        if seal_doc(cfg, store, r["id"]):
            done[cat] = done.get(cat, 0) + 1
    return done


def _gone_message(cfg: Config, r: Any, verb: str, trashed: bool, tail: str = "") -> str:
    """删除、丢弃之后的那句话。进了回收站的要说出来：删除不等于立刻没了。"""
    name = r["title"] or r["id"]
    if trashed:
        return f"{verb}《{name}》，{trash.keep_days(cfg)} 天内可以在回收站找回"
    return f"{verb} {name}{tail}"


def release_item(cfg: Config, store: Store, item_id: str, action: str, by: str = "cli") -> dict[str, Any]:
    """处理因含敏感信息被拦下的文档。action：
      local  不外发：按私密处理，只交给本地模型
      redact 打码：把命中的片段换成占位文字，然后照常处理
      allow  误报：原样照常处理
      reject 丢弃
    """
    if action not in ("local", "redact", "allow", "reject"):
        raise KBError("处理方式只能是 local、redact、allow 或 reject")
    r = _one(store, item_id)
    if r["status"] != "blocked_sensitive" or not r["doc_path"]:
        raise KBError(f"{r['id']} 的状态是“{status_label(r['status'])}”，不是被拦下的文档", 409)
    doc = cfg.root / r["doc_path"]
    if action == "reject":
        trashed = trash.put(cfg, store, r, "blocked_sensitive", by)
        doc.unlink(missing_ok=True)
        store.patch(r["id"], status="rejected", doc_path=None)
        return {"id": r["id"], "status": "rejected", "trashed": trashed, "title": r["title"] or "",
                "message": _gone_message(cfg, r, "已丢弃", trashed)}
    if not doc.is_file():
        raise KBError(f"被拦下的文件已不存在：{r['doc_path']}；请重新提交", 404)
    meta, _ = read_frontmatter(doc)
    raw = (cfg.root / str(meta.get("source_file") or "")).resolve()
    if cfg.path("sources") not in raw.parents or not raw.is_file():
        raise KBError("留存的原件已不存在，无法继续；请重新提交", 404)
    key = r["source_key"]
    is_file = key.startswith("file:")
    opts = Options(category=meta.get("user_category") or None, tags=tuple(meta.get("user_tags") or ()),
                   trust=meta.get("user_trust") or None, topics=tuple(meta.get("collections") or ()),
                   note=str(meta.get("note") or ""), force=True, private=action == "local",
                   sensitive={"redact": "redact", "allow": "allow"}.get(action, ""),
                   reuse_file=raw if is_file else None,
                   prefetched=raw.read_bytes() if (not is_file and raw.suffix == ".html") else None)
    res = process_source(cfg, store, key[5:] if is_file else key, opts)
    label = {"archived": "已入库", "review": "已转入待确认", "blocked_private": "已转为私密，但没有可用的本地模型，暂未处理；配好 [llm.local] 之后运行 kb retry（或在网页上点“重新处理”）"}
    extra = {"local": "（按私密处理）", "redact": "（已打码）", "allow": ""}[action]
    if res["status"] in ("failed", "gone", "blocked_sensitive"):      # 没放行成：条目和草稿都还在，说原因和下一步
        why = res.get("error") or "；".join(res.get("reasons") or []) or status_label(res["status"])
        res["message"] = f"没有放行成功：{why}。条目还在“已拦下”里，可以再试一次"
    else:
        res["message"] = f"{label.get(res['status'], status_label(res['status']))}{extra}"
    return res


def _drop_sources(cfg: Config, src_file: str, older: list[str], removed: list[str]) -> None:
    """彻底删除时：留存的原件、它的抽取层、存在本地的正文图片，连同以前几版的原件。"""
    for one in ([src_file, *older] if src_file else []):
        raw = (cfg.root / one).resolve()
        for f in (raw, raw.with_name(raw.name.split(".", 1)[0] + EXTRACT_SUFFIX)):     # 原件，和它的抽取层
            if cfg.path("sources").resolve() in f.parents and f.is_file():
                f.unlink()
                removed.append(f.relative_to(cfg.root.resolve()).as_posix())
        pics = assets.assets_dir(raw)                                                    # 存在本地的正文图片
        if cfg.path("sources").resolve() in pics.parents and pics.is_dir():
            import shutil
            shutil.rmtree(pics, ignore_errors=True)
            removed.append(pics.relative_to(cfg.root.resolve()).as_posix() + "/")


def remove_item(cfg: Config, store: Store, item_id: str, purge: bool = False, by: str = "cli") -> dict[str, Any]:
    """删除一篇文档：索引目录里的副本删掉，文档文件和它的正文旧版移进回收站（kb/trash.py）；
    状态库里留一条“已删除”的记录，这样链接清单再次导入时不会把它重新抓回来。
    purge=True 时不进回收站：文档、旧版、留存的原件都立刻删掉。"""
    r = _one(store, item_id)
    removed: list[str] = []
    trashed = False
    if r["status"] == "removed":
        # 已经删过的再删一次：以前什么都不做，却说“已删除（含原件）”。原件还在，回收站里那份也还在（T99）
        held = trash.base(cfg) / r["id"] / "doc.md"
        if not purge:
            raise KBError(f"{r['id']} 已经删除" + (f"，在回收站里：kb trash restore {r['id']} 放回去，kb remove {r['id']} --purge 连原件一起彻底删掉"
                                               if held.is_file() else "，回收站里也没有它了"), 409)
        if held.is_file():
            meta = read_frontmatter(held)[0]
            _drop_sources(cfg, str(meta.get("source_file") or ""),
                          [str(v).split(" ", 1)[-1] for v in _as_list(meta.get("previous_versions"))], removed)
        if trash.purge(cfg, r["id"]):
            removed.append(f"回收站里的 {r['id']}")
        if not removed:
            raise KBError(f"{r['id']} 已经删除，回收站里也没有它了", 409)
        return {"id": r["id"], "status": "removed", "files": removed, "was": "removed", "trashed": False, "title": r["title"] or "",
                "message": f"已彻底删除 {r['title'] or r['id']}（回收站里那份和留存的原件）"}
    from .pipeline import forget_origin
    forget_origin(store, r["id"])
    if r["doc_path"]:
        doc = cfg.root / r["doc_path"]
        src_file, older = "", []
        if doc.is_file():
            meta = read_frontmatter(doc)[0]
            src_file = str(meta.get("source_file") or "")
            older = [str(v).split(" ", 1)[-1] for v in _as_list(meta.get("previous_versions"))]
            for p in _ready_copies(cfg, r["doc_path"]):
                p.unlink()
                removed.append(p.relative_to(cfg.root).as_posix())
            # “已失效”的文档（原仓库没了，库里这份是唯一的副本）和已入库的一样进回收站；恢复回来算已入库（T87）
            trashed = not purge and trash.put(cfg, store, r, "archived" if r["status"] == "gone" else r["status"], by)
            if not trashed:
                doc.unlink()
            removed.append(r["doc_path"])
        if purge:
            _drop_sources(cfg, src_file, older, removed)
    vdir = versions_dir(cfg, r["id"])
    if vdir.is_dir():                          # 没进回收站的（彻底删除、回收站关着）：旧版本里可能留着用户特意删掉的内容，一并删
        import shutil
        shutil.rmtree(vdir, ignore_errors=True)
        removed.append(vdir.relative_to(cfg.root).as_posix() + "/")
    store.patch(r["id"], status="removed", doc_path=None, reasons=None, error=None)
    return {"id": r["id"], "status": "removed", "files": removed, "was": r["status"], "trashed": trashed, "title": r["title"] or "",
            "message": _gone_message(cfg, r, "已删除", trashed, "（含原件）" if purge else "")}


def move_item(cfg: Config, store: Store, item_id: str, category: str, make_public: bool = False) -> dict[str, Any]:
    """把已入库的文档换到另一个分类。流程卡在下次同步时重新生成。

    私密属性只会变严不会自动放宽：移进“仅本地”分类的文档变成私密；
    本来是私密的文档移到普通分类后仍然私密，除非 make_public=True。"""
    r = _one(store, item_id)
    if r["status"] not in ("archived", "gone") or not r["doc_path"]:       # “已失效”的文档还在，照样能改（T91）
        raise KBError(f"{r['id']} 的状态是“{status_label(r['status'])}”；只有已入库的文档可以改分类（待确认的在确认入库时选分类：网页上点“确认入库”，或 kb approve <ID> --category <分类>）", 409)
    if category not in cfg.categories:
        raise KBError(f"没有分类 {category!r}，可选：{', '.join(cfg.categories)}")
    src = cfg.root / r["doc_path"]
    if not src.is_file():
        raise KBError(f"文档文件已不存在：{r['doc_path']}", 404)
    was_private = r["privacy"] == "local" or read_frontmatter(src)[0].get("privacy") == "local"      # 头部手工标的私密也算（T87）
    privacy = "local" if (cfg.local_only(category) or (was_private and not make_public)) else "external"
    if category == r["category"] and privacy == r["privacy"]:
        return {"id": r["id"], "status": r["status"], "category": category, "message": "分类没有变化"}
    for p in _ready_copies(cfg, r["doc_path"]):
        p.unlink()
    dest = _free_name(cfg.path("library") / category / src.name, r["id"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.replace(dest)
    update_frontmatter(dest, {"category": category, "privacy": privacy})
    rel = dest.relative_to(cfg.root).as_posix()
    store.patch(r["id"], category=category, privacy=privacy, doc_path=rel)
    return {"id": r["id"], "status": r["status"], "category": category, "privacy": privacy, "path": rel,
            "message": f"已移到 {category}" + ("（私密）" if privacy == "local" else "")}


def edit_item(cfg: Config, store: Store, item_id: str, title: str | None = None, note: str | None = None,
              tags: list[str] | None = None, body: str | None = None) -> dict[str, Any]:
    """改标题、备注、标签或正文。改了正文的文档算用户确认过（trust: own），下一次同步会重新生成流程卡。"""
    for name, value in (("title", title), ("note", note), ("body", body)):
        if value is not None and not isinstance(value, str):
            raise KBError(f"{name} 应该是文字")
    if tags is not None and not isinstance(tags, (list, tuple)):
        raise KBError("tags 应该是数组或逗号分隔的文字")
    r = _one(store, item_id)
    if r["status"] not in ("archived", "review", "gone") or not r["doc_path"]:
        raise KBError(f"{r['id']} 的状态是“{status_label(r['status'])}”，没有可以修改的文档", 409)
    doc = cfg.root / r["doc_path"]
    if not doc.is_file():
        raise KBError(f"文档文件已不存在：{r['doc_path']}", 404)
    changes: dict[str, Any] = {}
    cut: list[str] = []                        # 截掉了什么：说出来，不悄悄只存一部分（T88）
    if title is not None and title.strip():
        changes["title"] = re.sub(r"\s+", " ", title).strip()
        if len(changes["title"]) > 80:
            cut.append("标题只留了前 80 个字")
        changes["title"] = changes["title"][:80]
    if note is not None:
        changes["note"] = re.sub(r"\s+", " ", note).strip()[:500]
    meta, old_body = read_frontmatter(doc)
    if tags is not None:
        from . import tags as tagmod
        new_tags = tagmod.normalize(cfg, tagmod.load_index(cfg, store, fresh=True), list(tags), from_model=False)
        if len(new_tags) > 10:
            cut.append("标签只留了前 10 个")
        new_tags = new_tags[:10]
        changes["tags"] = new_tags
        if new_tags != [str(t) for t in meta.get("tags") or []]:       # 真的改了：记下是用户亲手定的，重新处理时原样保留
            changes["tags_by"], changes["tags_at"] = "user", time.strftime("%Y-%m-%d")
    new_body = None
    if body is not None:
        new_body = body.replace("\r\n", "\n").strip("\n") + "\n"
        if not new_body.strip():
            raise KBError("正文不能为空；不要这篇文档请直接删除")
        if len(new_body) > 2_000_000:
            raise KBError("正文太长")
        if new_body.strip() == old_body.strip():
            new_body = None
        else:
            changes["trust"] = "own"
            changes["edited_at"] = time.strftime("%Y-%m-%d %H:%M:%S")   # 人改过正文：四层核对不再拿它和抽取层比代码块
            changes["revisions"] = as_int(meta.get("revisions")) + 1
    if not changes:
        raise KBError("没有要修改的内容")
    body = new_body if new_body is not None else old_body
    new = {**meta, **changes}
    from .pipeline import fm_line
    lines = ["---"] + [fm_line(k, v) for k, v in new.items() if v not in ("", None, [], ())] + ["---", ""]
    text = "\n".join(lines) + body.lstrip("\n")                   # 备注清空时也要写回，所以不用 update_frontmatter
    if new_body is not None:
        save_version(cfg, r["id"], doc)                           # 先留下改之前的整篇，再写新的
    write_atomic(doc, refresh_code_meta(text) if new_body is not None else text)   # 正文变了：代码块指纹跟着重算
    if "title" in changes:
        store.patch(r["id"], title=changes["title"])
    if new_body is not None:
        store.set_fields(r["id"], simhash=None)          # 相似度指纹按新正文重算
    return {"id": r["id"], "status": r["status"], "message": "已保存" + ("（" + "；".join(cut) + "）" if cut else ""),
            "body_changed": new_body is not None, **changes}


def item_versions(cfg: Config, store: Store, item_id: str) -> dict[str, Any]:
    """一篇文档的旧版本列表，新的在前。"""
    import calendar
    r = _one(store, item_id)
    out = []
    for f in reversed(list_versions(cfg, r["id"])):
        meta, body = read_frontmatter(f)
        ts = f.name[:-3]
        one = {"ts": ts, "saved_at": float(calendar.timegm(time.strptime(ts[:15], "%Y%m%d-%H%M%S"))), "chars": len(body.lstrip("\n"))}
        if meta.get("code_blocks"):
            one["code_blocks"] = as_int(meta["code_blocks"])
        out.append(one)
    return {"id": r["id"], "versions": out}


def item_version(cfg: Config, store: Store, item_id: str, ts: str) -> dict[str, Any]:
    """读一个旧版本：标题和正文（不含头部）。不截断，旧版本就是用来整篇找回的。"""
    import calendar
    r = _one(store, item_id)
    f = versions_dir(cfg, r["id"]) / f"{ts}.md"
    if not re.fullmatch(r"\d{8}-\d{6}(-\d+)?", ts) or not f.is_file():
        raise KBError("没有这个版本", 404)
    meta, body = read_frontmatter(f)
    return {"id": r["id"], "ts": ts, "saved_at": float(calendar.timegm(time.strptime(ts[:15], "%Y%m%d-%H%M%S"))),
            "title": str(meta.get("title") or ""), "body": body.lstrip("\n")}


TMP_DIRS = ("library", "review", "sources", "versions")


def stale_tmp(cfg: Config, name: str, age: float = 3600) -> list[Path]:
    """某个目录下超过一小时的 *.tmp。kb doctor 报告它们，kb cleanup 清掉。"""
    base = cfg.path(name)
    if not base.is_dir():
        return []
    out = []
    for f in base.rglob("*.tmp"):
        try:
            if f.is_file() and f.stat().st_mtime < time.time() - age:
                out.append(f)
        except OSError:
            pass
    return out


def cleanup(cfg: Config, store: Store | None = None) -> dict[str, int]:
    """清理用过的临时文件：上传的文件、转换时的临时目录、过大的日志。返回各项清掉的数量。"""
    base = cfg.path("state").parent
    days = float(cfg["serve"].get("keep_uploads_days", 7))
    cutoff = time.time() - days * 86400
    keep: set[str] = set()
    if store is not None:                      # 还没处理完、之后可能要重试的上传文件留着
        for row in store.list():
            if row["status"] in ("failed", "blocked_private") and row["source_key"].startswith("file:"):
                keep.add(row["source_key"][5:])
        keep |= store.queue_sources()
    out = {"uploads": 0, "tmp": 0, "logs": 0, "partial": 0}
    for d in TMP_DIRS:                         # 写到一半留下的 *.tmp（进程被杀、断电）；正常写入几毫秒就改名了
        for f in stale_tmp(cfg, d):
            try:
                f.unlink()
                out["partial"] += 1
            except OSError:
                pass
    up = base / "uploads"
    if up.is_dir():
        for f in sorted(up.rglob("*"), reverse=True):
            try:
                if f.is_file() and f.stat().st_mtime < cutoff and str(f.resolve()) not in keep and str(f) not in keep:
                    f.unlink()
                    out["uploads"] += 1
                elif f.is_dir() and not any(f.iterdir()):
                    f.rmdir()
            except OSError:
                pass
    for d in base.glob("tmp-*"):
        try:
            if d.stat().st_mtime < time.time() - 3600:
                import shutil
                shutil.rmtree(d, ignore_errors=True)
                out["tmp"] += 1
        except OSError:
            pass
    limit = int(float(cfg["serve"].get("keep_logs_mb", 20)) * 1024 * 1024)
    for name in ("queries.jsonl", "qmd-daemon.log"):
        f = base / name
        try:
            if f.is_file() and f.stat().st_size > limit:      # 只留后一半，按整行截
                data = f.read_bytes()[-limit // 2:]
                f.write_bytes(data[data.find(b"\n") + 1:])
                out["logs"] += 1
        except OSError:
            pass
    out["trash"] = trash.expire(cfg)           # 回收站里过了保留天数的
    return out


def approve_item(cfg: Config, store: Store, item_id: str, category: str | None = None, reject: bool = False,
                 keep_suspicious: bool = False, by: str = "cli") -> dict[str, Any]:
    """处理待确认队列里的一篇文档：入库或丢弃。"""
    r = _one(store, item_id)
    if r["status"] != "review" or not r["doc_path"]:
        raise KBError(f"{r['id']} 的状态是“{status_label(r['status'])}”，不在待确认队列", 409)
    src = cfg.root / r["doc_path"]
    if reject:
        trashed = trash.put(cfg, store, r, "review", by)
        src.unlink(missing_ok=True)
        store.patch(r["id"], status="rejected", doc_path=None)
        return {"id": r["id"], "status": "rejected", "trashed": trashed, "title": r["title"] or "",
                "message": _gone_message(cfg, r, "已丢弃", trashed)}
    category = category or r["category"]
    if category not in cfg.categories:
        raise KBError((f"没有分类 {category!r}" if category else "需要指定分类") + f"，可选：{', '.join(cfg.categories)}")
    if not src.is_file():
        raise KBError(f"待确认的文件已不存在：{r['doc_path']}", 404)
    text = src.read_text(encoding="utf-8")
    marked = re.compile(re.escape(SUSPECT_START) + r"\n(.*?)\n" + re.escape(SUSPECT_END) + r"\n*", re.DOTALL)
    removed = len(marked.findall(text))
    text = marked.sub((lambda m: m.group(1) + "\n\n") if keep_suspicious else "", text)
    if removed and not keep_suspicious:       # 只去掉“可疑指令”这一个标记，别的（比如近似重复）留着
        def unflag(m: re.Match) -> str:
            rest = [f for f in re.findall(r'"([^"]*)"', m.group(1)) if f != "injection_suspect"]
            return "flags: [" + ", ".join(f'"{f}"' for f in rest) + "]\n" if rest else ""
        text = re.sub(r"^flags: (.*)\n", unflag, text, count=1, flags=re.MULTILINE)
    head_private = re.search(r'^privacy: "?local"?\s*$', text.split("\n---", 1)[0], flags=re.MULTILINE) is not None
    privacy = "local" if (cfg.local_only(category) or r["privacy"] == "local" or head_private) else "external"      # 头部标了私密的不降（T87）
    # 只在头部里改：头部缺某一行时，以前会改到正文里长得像的那一行（代码块里的 privacy: public、review_reasons: …）（T91）
    head, sep, tail = text.partition("\n---\n") if text.startswith("---\n") else ("", "", text)
    for key, val in (("status", "active"), ("category", category), ("privacy", privacy)):
        head, n = re.subn(rf"^{key}: .*$", lambda m: f'{key}: "{val}"', head, count=1, flags=re.MULTILINE)
        if not n and sep:
            head += f'\n{key}: "{val}"'
    head = re.sub(r"^review_reasons: .*\n?", "", head, count=1, flags=re.MULTILINE).rstrip("\n")
    text = head + sep + tail
    dest = _free_name(cfg.path("library") / category / src.name, r["id"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(dest, refresh_code_meta(text))
    src.unlink()
    rel = dest.relative_to(cfg.root).as_posix()
    store.patch(r["id"], status="archived", category=category, privacy=privacy, doc_path=rel, reasons=None)
    return {"id": r["id"], "status": "archived", "path": rel, "category": category,
            "removed": 0 if keep_suspicious else removed, "message": f"已入库 {rel}"}


# ---------- 老文档回填（kb reprocess；规格：docs/04-PIPELINE.md 9.2） ----------

REPROCESS_LABEL = {"updated": "已更新", "header": "只补了头部", "unchanged": "没有变化", "need_full": "要用 --mode full",
                   "skipped": "跳过", "failed": "失败"}


def _fences(body: str) -> tuple[list[str], list[tuple[int, int]]]:
    lines = body.split("\n")
    return lines, [(a, b) for a, b, _, _ in codeblocks.iter_fences(lines)]


def _squash(lines: list[str]) -> str:
    """一个代码块去掉围栏行和全部空白字符之后的样子。两边相等，才认为是同一段代码。"""
    return re.sub(r"\s+", "", "\n".join(lines[1:-1] if len(lines) >= 2 else lines[1:]))


def swap_code(old_body: str, new_md: str) -> tuple[str | None, str]:
    """把旧正文里的代码块按顺序换成新转换出来的。返回 (新正文, "")；配不上时返回 (None, 原因)，正文不动。
    只有个数相同、且每一对去掉全部空白后相等才换：旧代码里混进了行号、少了一块，都宁可不动。"""
    old_lines, old = _fences(old_body)
    new_lines, new = _fences(new_md)
    if len(old) != len(new):
        return None, f"代码块个数不同（文档里 {len(old)} 个，原件里 {len(new)} 个）"
    for n, ((a, b), (c, d)) in enumerate(zip(old, new), start=1):
        if _squash(old_lines[a:b + 1]) != _squash(new_lines[c:d + 1]):
            return None, f"第 {n} 个代码块对不上"
    for (a, b), (c, d) in reversed(list(zip(old, new))):
        old_lines[a:b + 1] = new_lines[c:d + 1]
    return "\n".join(old_lines), ""


def _reconvert(cfg: Config, item_id: str, meta: dict[str, Any], src: Path) -> convert.Converted:
    """用留存的原件重新转换，不联网、不调用模型。"""
    url = str(meta.get("source_url") or "")
    if not url:
        return convert.convert_file(src, None, 0)
    import shutil
    data = src.read_bytes()
    tmp = cfg.path("state").parent / f"tmp-reprocess-{item_id}"
    try:
        return convert.convert_url(url, tmp, 30, None, 0, fetcher=lambda u: (data, u, "text/html; charset=utf-8", "direct"),
                                   normalized=meta.get("code_normalized") is True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def reprocess_one(cfg: Config, store: Store, r: Any, *, mode: str = "code", dry_run: bool = False, named: bool = False) -> dict[str, Any]:
    """回填一篇。返回 {id, title, result: updated|header|unchanged|need_full|skipped|failed, message}。
    dry_run：走完全部判断，不写任何文件，不下载图片；result 和真跑时相同。"""
    from .pipeline import Options, process_source, save_layers, sha256_bytes
    out = {"id": r["id"], "title": r["title"] or ""}

    def done(result: str, message: str = "") -> dict[str, Any]:
        return {**out, "result": result, "message": message}

    if r["status"] != "archived":
        return done("skipped", "不是已入库的文档")
    if r["kind"] not in ("web", "html"):
        return done("skipped", "不是网页")
    doc = cfg.root / (r["doc_path"] or "")
    if not r["doc_path"] or not doc.is_file():
        return done("skipped", "文档文件不在了")
    meta, body = read_frontmatter(doc)
    rel = str(meta.get("source_file") or "")
    src = (cfg.root / rel).resolve() if rel else None
    if src is None or cfg.path("sources") not in src.parents or not src.is_file():
        return done("skipped", "没有原件")
    if src.suffix != ".html":
        return done("skipped", "原件不是网页（抓取时走的是备用接口，留下的是转换后的文本）")
    if meta.get("edited_at") and not named:
        return done("skipped", "正文被人改过（要处理它，点名给出 ID）")

    if mode == "full":
        if dry_run:
            return done("updated", "会重新入库（调用模型）")
        key = r["source_key"]
        is_file = key.startswith("file:")
        # 旧标签不传回去（和 refresh 一样）：用户改过的、入库时给的、清单主题由流水线按 tags_by、user_tags 保留（04 的 6.6）；
        # 传回去就成了用户给的标签，模型这次的标签只能排在后面，越积越多（T34）
        opts = Options(category=r["category"], title=str(meta.get("title") or ""),
                       trust=(None if meta.get("edited_at") else meta.get("trust")) or None, private=r["privacy"] == "local", force=True,
                       reuse_file=src if is_file else None, prefetched=None if is_file else src.read_bytes(),
                       excerpt=bool(meta.get("excerpt")), code_normalized=meta.get("code_normalized") is True)
        try:
            res = process_source(cfg, store, key[5:] if is_file else key, opts)
        except Exception as e:
            return done("failed", f"{type(e).__name__}: {e}"[:200])
        if res["status"] not in ("archived", "review"):
            return done("failed", str(res.get("error") or res["status"])[:200])
        return done("updated", "重新入库了" + ("；新版本需要人工确认：" + "；".join(res.get("reasons") or []) if res["status"] == "review" else ""))

    try:
        conv = _reconvert(cfg, r["id"], meta, src)
    except Exception as e:
        return done("failed", f"原件无法转换：{type(e).__name__}: {e}"[:200])
    if not conv.markdown.strip():
        return done("failed", "原件转换后没有正文")
    new_body, why = swap_code(body, conv.markdown)
    if new_body is None:
        return done("need_full", why)
    changed = new_body != body
    blocks = len(codeblocks.hashes(new_body))
    cm = code_meta(new_body)
    want_images = bool(cfg["fetch"].get("images", True)) and bool(assets.image_urls(conv.markdown, conv.source_url)) \
        and not (assets.assets_dir(src) / "index.json").is_file()
    header = (not meta.get("extract_file") or meta.get("code_blocks") != cm["code_blocks"]
              or meta.get("code_sha256") != cm["code_sha256"] or want_images)
    result = "updated" if changed else "header" if header else "unchanged"
    message = f"{blocks} 个代码块" if changed else ""
    if dry_run or result == "unchanged":
        return done(result, message)

    from . import tags as tagmod
    conv.raw = src.read_bytes()
    _, extract_file, _ = save_layers(cfg, conv, sha256_bytes(conv.raw))
    saved, _, _ = assets.localize(cfg, conv.markdown, conv.source_url, src, tagmod.private_doc(cfg, store, row=r, head=meta))   # 头部标了私密的也算（T91）
    if changed:
        save_version(cfg, r["id"], doc)                      # 先留下改之前的整篇
    new_meta = {**meta, "extract_file": extract_file.relative_to(cfg.root).as_posix(), "assets": saved or None, **cm}
    lines = ["---"] + [fm_line(k, v) for k, v in new_meta.items() if v not in ("", None, [], ())] + ["---", ""]
    write_atomic(doc, "\n".join(lines) + (new_body if changed else body).lstrip("\n"))
    store.set_fields(r["id"], updated_at=time.time())
    return done(result, message)


def reprocess(cfg: Config, store: Store, ids: list[str] | tuple[str, ...] = (), *, mode: str = "code", dry_run: bool = False,
              category: str | None = None, since: float | None = None, limit: int | None = None,
              log: Any = None) -> dict[str, Any]:
    """回填一批。ids 为空 = 全部已入库的网页文档（可用 category、since 缩小）；limit 是最多处理（不算跳过的）多少篇。
    返回 {items: [逐篇结果], counts: {结果: 篇数}, touched: 有没有改动文件}。调用方负责拿写入锁。"""
    if mode not in ("code", "full"):
        raise KBError("--mode 只能是 code 或 full")
    if ids:
        rows = [_one(store, i) for i in ids]
    else:
        rows = [r for r in store.list("archived") if r["kind"] in ("web", "html")]
    rows = [r for r in rows if (not category or r["category"] == category) and (since is None or r["added_at"] >= since)]
    items: list[dict[str, Any]] = []
    done = 0
    for r in rows:
        if limit is not None and done >= limit:
            break
        res = reprocess_one(cfg, store, r, mode=mode, dry_run=dry_run, named=bool(ids))
        items.append(res)
        done += res["result"] != "skipped"
        if log:
            log(res)
    counts = {k: sum(1 for i in items if i["result"] == k) for k in REPROCESS_LABEL}
    return {"items": items, "counts": counts, "touched": not dry_run and bool(counts["updated"] + counts["header"])}


def format_reprocess(res: dict[str, Any]) -> str:
    label = REPROCESS_LABEL[res["result"]]
    if res["message"]:
        label += f"（{res['message']}）" if res["result"] == "updated" else f"：{res['message']}"
    return f"{res['id']}  {label}  {res['title']}"
