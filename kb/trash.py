"""回收站：删除和丢弃的文档先放在 .kb/trash/<条目 ID>/，过了保留天数才真的删掉（规格：docs/04-PIPELINE.md 10.7）。

一条记录在不在回收站，只看 .kb/trash/<id>/info.json 在不在；状态库里它照旧是 removed 或 rejected。
回收站里是明文文档：不进 Git 镜像、不进索引、不被任何查找和阅读接口返回；进备份。
调用方负责拿写入锁（和 manage 里的其他操作一样）。
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

from .config import Config
from .pipeline import read_frontmatter, update_frontmatter, versions_dir, write_atomic
from .search import KBError

ID_RE = re.compile(r"[0-9a-f]{10}")
WAS = ("archived", "review", "blocked_sensitive")
GONE = ("removed", "rejected")                      # 状态库里“已经不在了”的两种状态
BUILTIN = ("_memo", "_links", "_collections")       # 不在分类表里、但一直存在的目录


def keep_days(cfg: Config) -> int:
    try:
        return max(0, min(365, int(cfg["trash"].get("keep_days", 30))))
    except (TypeError, ValueError):
        return 30


def base(cfg: Config) -> Path:
    return cfg.path("state").parent / "trash"


def _size(d: Path) -> int:
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


def _source(key: str) -> str:
    """给列表看的来源：文件只留文件名，网址去掉协议。"""
    key = str(key or "")
    if key.startswith("file:"):
        return Path(key[5:]).name
    return re.sub(r"^https?://", "", key)


def _inside(cfg: Config, rel: str) -> Path | None:
    """info.json 里的 doc_path 只当相对路径用：解析后必须落在文档目录或待处理目录里。"""
    if not rel or Path(rel).is_absolute():
        return None
    p = (cfg.root / rel).resolve()
    roots = (cfg.path("library"), cfg.path("review"))
    return p if p.suffix == ".md" and any(r in p.parents for r in roots) else None


def _read(cfg: Config, d: Path) -> dict[str, Any] | None:
    """读一条的 info.json。目录名不是条目 ID、和里面的 id 不符、字段不对、路径出了界的，都当坏的（返回 None）。"""
    try:
        info = json.loads((d / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or not ID_RE.fullmatch(d.name) or info.get("id") != d.name or info.get("was") not in WAS \
            or not isinstance(info.get("deleted_at"), (int, float)) or not _inside(cfg, str(info.get("doc_path") or "")) \
            or not (d / "doc.md").is_file():
        return None
    return info


def put(cfg: Config, store: Any, row: Any, was: str, by: str = "cli") -> bool:
    """删文件之前调用：把文档文件和它的正文旧版移进回收站。返回是否放进去了。
    回收站关着（keep_days = 0）、这条没有文档文件时不放，调用方照旧直接删。"""
    if keep_days(cfg) <= 0 or was not in WAS or not row["doc_path"] or not ID_RE.fullmatch(row["id"]):
        return False
    doc = cfg.root / row["doc_path"]
    if not doc.is_file() or not _inside(cfg, row["doc_path"]):
        return False
    d = base(cfg) / row["id"]
    shutil.rmtree(d, ignore_errors=True)            # 同一篇第二次被删：只留最后一次
    d.mkdir(parents=True)
    vdir = versions_dir(cfg, row["id"])
    size = doc.stat().st_size + (_size(vdir) if vdir.is_dir() else 0)
    info = {"id": row["id"], "title": row["title"] or "", "kind": row["kind"], "category": row["category"] or "",
            "privacy": row["privacy"] or "external", "was": was, "doc_path": row["doc_path"], "later": int(row["later"] or 0),
            "source": _source(row["source_key"]), "deleted_at": time.time(), "by": by or "cli", "bytes": size,
            "reasons": row["reasons"] or ""}                 # 待确认的为什么被拦：放回之后还要给人看（T91）
    # 先写 info.json 再挪文档：以前反过来，中间断掉（被杀、盘满）文档就搁在一个回收站不认的目录里，
    # 列表里没有、放不回、对账也指不到它（T88）。现在断在中间的话文档还在原处，下次删除重来。
    write_atomic(d / "info.json", json.dumps(info, ensure_ascii=False, indent=1))
    shutil.move(str(doc), str(d / "doc.md"))
    if vdir.is_dir():
        shutil.move(str(vdir), str(d / "versions"))
    return True


def entries(cfg: Config, *, private: bool = False, q: str = "") -> list[dict[str, Any]]:
    """回收站里的条目，新删的在前。private=False 时不含私密的。坏的 info.json 跳过（见 broken）。
    （规格里叫 list；这个名字在模块里会盖住内置的 list，所以换了一个。）"""
    out = []
    word = str(q or "").strip().lower()
    days = keep_days(cfg)
    for d in (base(cfg).iterdir() if base(cfg).is_dir() else ()):
        info = _read(cfg, d) if d.is_dir() else None
        if info is None or (info.get("privacy") == "local" and not private):
            continue
        if word and word not in f"{info.get('title')}\n{info.get('source')}".lower():
            continue
        out.append({**info, "expires_at": info["deleted_at"] + days * 86400})
    out.sort(key=lambda i: -i["deleted_at"])
    return out


def broken(cfg: Config) -> list[str]:
    """回收站里读不了的目录（info.json 坏了、被改过、文档文件不见了）。kb doctor 报出来，由人决定删不删。"""
    b = base(cfg)
    return sorted(d.name for d in (b.iterdir() if b.is_dir() else ()) if d.is_dir() and _read(cfg, d) is None)


def stats(cfg: Config, *, private: bool = False) -> dict[str, int]:
    rows = entries(cfg, private=private)
    return {"count": len(rows), "bytes": sum(int(i.get("bytes") or 0) for i in rows)}


def get(cfg: Config, item_id: str) -> dict[str, Any] | None:
    if not ID_RE.fullmatch(str(item_id or "")):
        return None
    d = base(cfg) / item_id
    return _read(cfg, d) if d.is_dir() else None


def restore(cfg: Config, store: Any, item_id: str) -> dict[str, Any]:
    """放回去：文档和旧版回到原处，状态库恢复成删除前的样子。原分类没了、或原来就是草稿的，回到待处理。"""
    info = get(cfg, item_id)
    if info is None:
        raise KBError("回收站里没有这篇", 404)
    row = store.get(item_id)
    if row is None or row["status"] not in GONE:
        raise KBError("这条已经重新入库了，回收站里的是旧的一份；要它的话先删掉现在这篇", 409)
    d = base(cfg) / item_id
    origin = _inside(cfg, info["doc_path"])
    category, status, reasons = info.get("category") or "", info["was"], info.get("reasons") or row["reasons"]
    known = category in cfg.categories or category in BUILTIN
    if status == "archived" and not (known and origin and cfg.path("library") in origin.parents):
        status, reasons = "review", f"从回收站放回；原来的分类 {category} 已不存在"
        dest = cfg.path("review") / Path(info["doc_path"]).name
    elif status != "archived" and not (origin and cfg.path("review") in origin.parents):
        dest = cfg.path("review") / Path(info["doc_path"]).name
    else:
        dest = origin
    def same(p: Path) -> bool:
        try:
            if not p.is_file():
                return False
            if p.read_bytes() == (d / "doc.md").read_bytes():
                return True
            # 上一次已经放过去并改了头部（status: draft）才断的：内容对不上了，按头部的 id 认，不再另存一个 -restored（T91）
            return read_frontmatter(p)[0].get("id") == item_id
        except (OSError, UnicodeDecodeError):
            return False

    if same(dest):
        pass                                        # 上一次放回做到一半断了：文档已经在原处，接着把剩下的做完（T88）
    elif dest.exists():
        dest = dest.with_name(dest.stem + "-restored" + dest.suffix)
        n = 2
        while dest.exists():
            dest = dest.with_name(re.sub(r"-restored(-\d+)?$", "", dest.stem) + f"-restored-{n}" + dest.suffix)
            n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not same(dest):                              # 复制过去，回收站里那份等状态库改完再删：中间断了还能再放一次
        write_atomic(dest, (d / "doc.md").read_bytes())
    if status == "review" and info["was"] == "archived":
        update_frontmatter(dest, {"status": "draft"})             # 在 review/ 里的文档头部都是 draft（T55）
    # 删掉之后分类改成了“仅本地”：放回去就是私密的。以前照删除时的样子放回，下次同步就交给外部模型了（T91）
    privacy = "local" if cfg.local_only(category) or (info.get("privacy") or row["privacy"]) == "local" else (info.get("privacy") or row["privacy"])
    if privacy == "local":
        update_frontmatter(dest, {"privacy": "local"})
    if (d / "versions").is_dir():
        vdir = versions_dir(cfg, item_id)
        if vdir.exists():                                         # 不该有；有就逐个挪过去，不覆盖
            for f in (d / "versions").iterdir():
                if not (vdir / f.name).exists():
                    shutil.move(str(f), str(vdir / f.name))
        else:
            vdir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(d / "versions"), str(vdir))
    rel = dest.relative_to(cfg.root.resolve()).as_posix()
    store.patch(item_id, status=status, doc_path=rel, category=category or None,
                privacy=privacy, reasons=reasons, error=None)
    store.set_fields(item_id, later=int(info.get("later") or 0) or None)
    shutil.rmtree(d, ignore_errors=True)
    # 什么时候能搜到由调用方接着说：命令行要自己 kb sync，kb serve 看自动同步开没开（T89；以前这里写死“约 60 秒”）
    message = (f"已放回 {category} 分类" if status == "archived" and category[:1] != "_"
               else "已放回" if status == "archived" else "已放回待处理")
    return {"id": item_id, "status": status, "category": category, "doc_path": rel, "title": info.get("title") or "", "message": message}


def purge(cfg: Config, item_id: str) -> dict[str, Any] | None:
    """彻底删掉回收站里的一条。状态库不动。坏的目录也能删（只要名字是条目 ID 的样子）。"""
    if not ID_RE.fullmatch(str(item_id or "")):
        return None
    d = base(cfg) / item_id
    if not d.is_dir():
        return None
    info = _read(cfg, d) or {"id": item_id, "title": "", "bytes": 0, "privacy": ""}
    shutil.rmtree(d, ignore_errors=True)
    return info


def expire(cfg: Config, now: float | None = None) -> int:
    """清掉过了保留天数的。每小时的例行清理和 kb cleanup 都调它。"""
    now = time.time() if now is None else now
    n = 0
    for info in entries(cfg, private=True):
        if info["expires_at"] < now and purge(cfg, info["id"]):
            n += 1
    return n


def left_days(info: dict[str, Any], now: float | None = None) -> int:
    return max(0, int((info["expires_at"] - (time.time() if now is None else now) + 86399) // 86400))


