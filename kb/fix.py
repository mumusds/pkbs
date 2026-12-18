"""`kb doctor --fix`（T67、T80）：做三件事，做了什么逐条打印。

  - 权限：把 `.kb/`（状态目录）和备份包收紧到只给属主。T58 之后新建的已经是这样，这里管旧库。
  - 旧原因：T62 之前写下的拦下原因里，密码露前 4 个字符和后 2 个；换成现在的写法（只露第 1 个）。只在中心机上做。

  - 对账（T80）：文档文件的头部和状态库对不上的，能修的修（以文件头部为准补状态库；私密两边不一样时一律取私密），
    修不了的列出来。不删文件，不挪文件。

不碰知识库目录本身和 `raw_mds/` 这些：用户可能有意共享给 Git 或别的用户。不重新扫原件，只改已经写下的文字。
"""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import sensitive
from .config import Config
from .store import STATUS_LABEL as _STATUS_TEXT       # 各处用同一套状态叫法（T85）

HINT = "运行 kb doctor --fix 可以自动处理"
SHOW = 20                                   # 同一类改动最多逐条列这么多，后面的合成一句
_PW = sensitive.LABELS["password"]
# 原因里举例子的那一段：“（类型 片段，类型 片段 等）”。片段里的逗号和括号在写的时候没有转义，所以只认整段对得上的
_EXAMPLE = re.compile(rf"(?<=[（，]){re.escape(_PW)} ([^\s，（）]+)(?=，|）| 等）)")
_OLD = re.compile(r"[^\s]{4}\*{3,12}[^\s]{2}")            # 前 4 后 2，中间 min(长度 - 6, 12) 个星号；长度超过 8 才这样写
_NEW = re.compile(r"[^\s]\*{1,12}")

POSIX = os.name == "posix"          # 测试里换这个名字；直接换 os.name 会让 3.11 的 pathlib 以为真的在 Windows 上


def remask(text: str) -> tuple[str, int, int]:
    """把一条原因里旧写法的密码片段换成新写法。返回 (新文字, 换了几处, 认不准的几处)。
    旧写法的总长是 6 + 星号数，所以原来的长度算得出来：星号正好 12 个时原长至少 18，新写法也是 12 个星号；
    不到 12 个时原长是 星号数 + 6，新写法的星号是 min(原长 - 1, 12)。"""
    changed = unsure = 0

    def swap(m: re.Match) -> str:
        nonlocal changed, unsure
        t = m.group(1)
        if "*" not in t or _NEW.fullmatch(t):               # 新写法（或者短密码，一直是这样写的）：不动
            return m.group(0)
        if not _OLD.fullmatch(t):                           # 有星号，但两种写法都对不上（比如被人改过）
            unsure += 1
            return m.group(0)
        changed += 1
        stars = len(t) - 6
        return f"{_PW} {t[0]}{'*' * (12 if stars >= 12 else min(stars + 5, 12))}"
    return _EXAMPLE.sub(swap, text), changed, unsure


def fix_reasons(cfg: Config, store: Any) -> dict[str, int]:
    """状态库的 reasons 和文档头的 review_reasons。返回 {"items", "docs", "spots", "unsure"}。"""
    from .pipeline import read_frontmatter, update_frontmatter
    out = {"items": 0, "docs": 0, "spots": 0, "unsure": 0}
    for row in store.list():
        old = row["reasons"] or ""
        new, n, unsure = remask(old) if old else (old, 0, 0)
        out["unsure"] += unsure
        if n:
            store.set_fields(row["id"], reasons=new)
            out["items"] += 1
            out["spots"] += n
            print(f"  [已改] {row['id'][:10]} {row['title'] or ''}：拦下原因里 {n} 处密码改成只露第 1 个字符")
        if not row["doc_path"]:
            continue
        path = cfg.root / row["doc_path"]
        try:
            head = read_frontmatter(path)[0].get("review_reasons")
        except (OSError, UnicodeDecodeError):
            continue
        if not isinstance(head, list):
            continue
        fixed = [remask(str(x)) for x in head]
        if any(x[1] for x in fixed) and update_frontmatter(path, {"review_reasons": [x[0] for x in fixed]}):
            out["docs"] += 1
            if not n:                                        # 状态库里的已经是新的，只有文档头是旧的
                out["spots"] += sum(x[1] for x in fixed)
                print(f"  [已改] {row['doc_path']}：文档头里的拦下原因")
        if not unsure:                                       # 两边是同一句话：认不准的只数一次
            out["unsure"] += sum(x[2] for x in fixed)
    return out


def _tighten(path: Path, mode: int, root: Path, done: list[str], skipped: list[str]) -> None:
    try:
        st = path.lstat()
    except OSError:
        return
    if stat.S_ISLNK(st.st_mode) or not (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode)):
        return
    now = stat.S_IMODE(st.st_mode)
    if not now & 0o077:
        return
    try:
        shown = path.relative_to(root).as_posix()
    except ValueError:
        shown = str(path)
    if st.st_uid != os.geteuid():
        skipped.append(shown)
        return
    try:
        os.chmod(path, now & mode)                           # 只去掉组和其他人的权限位，属主的不加不减
    except OSError as e:
        skipped.append(f"{shown}（{e.strerror or e}）")
        return
    done.append(f"{shown} {now:04o} → {now & mode:04o}")


def fix_perms(cfg: Config, backups: Path) -> tuple[list[str], list[str]]:
    """返回 (改了的, 跳过的)。只在 POSIX 上做。"""
    done: list[str] = []
    skipped: list[str] = []
    if not POSIX:
        return done, skipped
    state_dir = cfg.path("state").parent
    if state_dir != cfg.root and state_dir.is_dir() and not state_dir.is_symlink():
        _tighten(state_dir, 0o700, cfg.root, done, skipped)
        for base, dirs, files in os.walk(state_dir):         # 不跟着符号链接走
            for d in sorted(dirs):
                _tighten(Path(base) / d, 0o700, cfg.root, done, skipped)
            for f in sorted(files):
                _tighten(Path(base) / f, 0o700, cfg.root, done, skipped)
    if backups.is_dir() and backups != cfg.root and not backups.is_symlink():
        from .backup import PREFIX
        _tighten(backups, 0o700, cfg.root, done, skipped)
        for p in sorted(backups.glob(f"{PREFIX}*.tar.gz")):
            _tighten(p, 0o700, cfg.root, done, skipped)
    return done, skipped


@dataclass
class Issue:
    """文件和状态库对不上的一处。fix 是修它的函数（没有就是修不了，advice 写该怎么办）。"""
    kind: str                 # no_record / no_file / deleted_but_file / two_files / path / title / category / privacy / status / id
    where: str                # 文档的相对路径，或者状态库里的 ID
    msg: str
    advice: str = ""
    fix: Callable[[], None] | None = None


_LIVE = ("archived", "review", "blocked_sensitive", "gone")
_DELETED = ("removed", "rejected")


def _guess_key(meta: dict[str, Any], item_id: str) -> str:
    """状态库里没有这一条时，它的来源标识是什么。文档 ID 是来源标识的哈希前 10 位：猜出来的要对得上才用。"""
    import hashlib
    from . import convert, github
    url = str(meta.get("source_url") or "")
    for key in ([github.canonical(url) or convert.canonical_url(url)] if url.startswith("http") else []) + [f"memo:{item_id}"]:
        if key and hashlib.sha256(key.encode("utf-8")).hexdigest()[:10] == item_id:
            return key
    return f"recovered:{item_id}"


def audit(cfg: Config, store: Any, missing_archived: bool = True) -> tuple[list[Issue], int]:
    """文档文件（raw_mds/ 和 review/ 下的 .md）和状态库逐项对一遍。返回 (对不上的, 查了几个文件)。只读。
    missing_archived=False 时不报“已入库的记录没有文件”（kb doctor 的四层核对已经报了）。"""
    from . import tags as tagmod
    from . import trash
    from .pipeline import read_frontmatter, update_frontmatter
    out: list[Issue] = []
    root = cfg.root.resolve()
    lib, review = cfg.path("library").resolve(), cfg.path("review").resolve()
    rows = {r["id"]: r for r in store.list()}
    seen: dict[str, str] = {}
    files = 0
    for base, in_lib in ((lib, True), (review, False)):
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.md")):
            if not path.is_file() or path.name.endswith(".tmp"):
                continue
            rel = path.relative_to(root).as_posix()
            folder = path.relative_to(base).parts[0] if in_lib and len(path.relative_to(base).parts) > 1 else ""
            try:
                meta = read_frontmatter(path)[0]
            except (OSError, UnicodeDecodeError, ValueError):
                continue                                   # 读不出来的由四层核对去报
            doc_id = str(meta.get("id") or "")
            if not doc_id or folder in tagmod.SKIP_DIRS and doc_id not in rows:
                continue                                   # 手放进来的文件、清单文档：本来就没有记录
            files += 1
            if doc_id in seen and seen[doc_id] != rel:
                out.append(Issue("two_files", rel, f"和 {seen[doc_id]} 是同一个 ID（{doc_id}）",
                                 "留哪一个自己定：把不要的那个文件删掉，再运行 kb doctor --fix"))
                continue
            seen[doc_id] = rel
            want = "archived" if in_lib else ("blocked_sensitive" if meta.get("held") else "review")
            head_private = str(meta.get("privacy") or "external") == "local"
            title = str(meta.get("title") or "")
            row = rows.get(doc_id)
            if row is None:
                def add(doc_id=doc_id, meta=meta, rel=rel, want=want, folder=folder, title=title, head_private=head_private) -> None:
                    store.upsert(id=doc_id, source_key=_guess_key(meta, doc_id), content_sha=str(meta.get("content_sha256") or ""),
                                 kind=str(meta.get("source_type") or "?"), status=want,
                                 category=(folder or str(meta.get("category") or "") or None) if want == "archived" else None,
                                 privacy="local" if head_private or want == "blocked_sensitive" else "external", title=title, doc_path=rel)
                out.append(Issue("no_record", rel, "有文件，状态库里没有这一条", fix=add))
                continue
            if row["status"] in _DELETED:
                out.append(Issue("deleted_but_file", rel, f"状态库里是“{_STATUS_TEXT[row['status']]}”，文件却还在",
                                 "还要它：kb add --force 重新入库；不要了：把这个文件删掉"))
                continue
            if row["doc_path"] != rel:
                other = root / row["doc_path"] if row["doc_path"] else None
                if other is not None and other.is_file():
                    out.append(Issue("two_files", rel, f"状态库里这个 ID（{doc_id}）登记的是另一个文件 {row['doc_path']}，两个文件都在",
                                     "留哪一个自己定：把不要的那个文件删掉，再运行 kb doctor --fix"))
                    seen[doc_id] = row["doc_path"]
                    continue
                out.append(Issue("path", rel, f"状态库里登记的路径是 {row['doc_path'] or '（空）'}，文件实际在这里",
                                 fix=lambda doc_id=doc_id, rel=rel: store.patch(doc_id, doc_path=rel)))
            if row["status"] != want and not (in_lib and row["status"] == "gone"):
                was = _STATUS_TEXT.get(row["status"], row["status"])
                if row["status"] in _LIVE:
                    out.append(Issue("status", rel, f"状态库里是“{was}”，文件在{'文档目录' if in_lib else '待确认目录'}里",
                                     fix=lambda doc_id=doc_id, want=want: store.patch(doc_id, status=want)))
                else:
                    out.append(Issue("status", rel, f"状态库里是“{was}”，文件却在{'文档目录' if in_lib else '待确认目录'}里",
                                     "还要它：kb add --force 重新入库；不要了：把这个文件删掉"))
            if title and title != (row["title"] or ""):
                out.append(Issue("title", rel, f"标题不一样：头部是《{title}》，状态库是《{row['title'] or ''}》",
                                 fix=lambda doc_id=doc_id, title=title: store.patch(doc_id, title=title)))
            if in_lib and folder and not folder.startswith("_"):
                head_cat = str(meta.get("category") or "")
                if head_cat and head_cat != folder:
                    out.append(Issue("category", rel, f"头部写的分类是 {head_cat}，文件却在 {folder}/ 下",
                                     f"用 kb move {doc_id} <分类> 挪到该在的分类"))
                elif (row["category"] or "") != folder:
                    out.append(Issue("category", rel, f"分类不一样：文件在 {folder}/，状态库是 {row['category'] or '（空）'}",
                                     fix=lambda doc_id=doc_id, folder=folder: store.patch(doc_id, category=folder)))
            here = folder if in_lib else str(row["category"] or meta.get("category") or "")
            if cfg.local_only(here) and not head_private and row["privacy"] != "local" and row["status"] in _LIVE:
                def seal(doc_id=doc_id) -> None:                      # 分类改成“仅本地”之前入库的：补标上（T86）
                    from .manage import seal_doc
                    seal_doc(cfg, store, doc_id)
                out.append(Issue("local_only", rel, f"分类 {here} 是“仅本地”，这篇还没有标成私密（分类改成仅本地之前入库的）", fix=seal))
            if head_private != (row["privacy"] == "local"):
                def private(doc_id=doc_id, path=path) -> None:        # 两边不一样：一律取私密
                    update_frontmatter(path, {"privacy": "local"})
                    store.patch(doc_id, privacy="local")
                out.append(Issue("privacy", rel, "私密标记不一样：" + ("头部是私密，状态库不是" if head_private else "状态库是私密，头部不是")
                                 + "（在修好之前按私密对待）", fix=private))
    for doc_id, row in rows.items():
        if not row["doc_path"] or row["status"] not in _LIVE or (row["status"] in ("archived", "gone") and not missing_archived):
            continue
        if doc_id in seen and seen[doc_id] != row["doc_path"]:
            continue                                               # 上面按“路径不一样”报过了
        if not (root / row["doc_path"]).is_file():
            out.append(Issue("no_file", f"{doc_id}（{row['title'] or '没有标题'}）",
                             f"状态库里是“{_STATUS_TEXT.get(row['status'], row['status'])}”，文件 {row['doc_path']} 不在了",
                             f"文件在回收站里（删除做到一半断了）：kb remove {doc_id} 之后 kb trash restore {doc_id} 可以放回"
                             if trash.get(cfg, doc_id) else
                             f"从备份里把文件拿回来，或者 kb remove {doc_id} 去掉这一条"))
    return out, files


def fix_records(cfg: Config, store: Any) -> tuple[list[str], list[str], int]:
    """对账并修。返回 (修了的, 修不了的, 查了几个文件)。修完再对一遍：一处修好可能让另一处也能修（先补路径，再比标题）。"""
    done: list[str] = []
    for _ in range(3):
        issues, files = audit(cfg, store)
        todo = [i for i in issues if i.fix]
        if not todo:
            break
        for i in todo:
            i.fix()
            done.append(f"{i.where}：{i.msg}")
    issues, files = audit(cfg, store)
    return done, [f"{i.where}：{i.msg}" + (f"。{i.advice}" if i.advice else "") for i in issues], files


def _listing(tag: str, lines: list[str]) -> None:
    for x in lines[:SHOW]:
        print(f"  [{tag}] {x}")
    if len(lines) > SHOW:
        print(f"  [{tag}] ……还有 {len(lines) - SHOW} 个")


def run(cfg: Config, store: Any) -> int:
    """store 是 None 时（客户端）只做权限。"""
    from . import backup
    print(f"配置文件 {cfg.file}")
    print("\n权限")
    if not POSIX:
        print("  [说明] 这个系统上不用改：文件权限由系统的账户管")
    else:
        done, skipped = fix_perms(cfg, backup.backup_dir(cfg))
        _listing("已改", done)
        _listing("跳过", [f"{x}：不是你的文件，或者改不了" for x in skipped])
        if not done and not skipped:
            print("  [通过] 状态目录和备份包已经只有自己能读")
        elif done:
            print(f"  改了 {len(done)} 个。知识库目录本身和里面的文档没有动。")
    print("\n旧的拦下原因")
    if store is None:
        print("  [说明] 这台机器是客户端，拦下原因在中心机上：到中心机上运行 kb doctor --fix")
        return 0
    from .manage import write_lock
    with write_lock(cfg, "kb doctor --fix", wait=120, notice=True):      # 它改状态库和文档头部：也要拿写入锁（T96）
        r = fix_reasons(cfg, store)
    if not r["spots"]:
        print("  [通过] 没有要换的")
    else:
        print(f"  换了 {r['spots']} 处（{r['items']} 条记录、{r['docs']} 篇文档的头部）。")
    if r["unsure"]:
        print(f"  [说明] 有 {r['unsure']} 处认不准是不是旧写法（密码里本来就有星号），没有动。想换的话重新处理那一篇。")
    print("\n文件和状态库对账")
    with write_lock(cfg, "kb doctor --fix", wait=120, notice=True):
        done, left, files = fix_records(cfg, store)
    _listing("已改", done)
    _listing("没动", left)
    if not done and not left:
        print(f"  [通过] 查了 {files} 个文档文件，和状态库对得上")
    else:
        print(f"  查了 {files} 个文档文件：修了 {len(done)} 处" + (f"，{len(left)} 处要你来定（上面写了怎么办）" if left else "")
              + ("。改过私密标记或分类的，运行一次 kb sync 让检索用的那份跟上。" if done else ""))
    return 1 if left else 0
