"""`kb doctor --fix`（T67）：只做两件事，做了什么逐条打印。

  - 权限：把 `.kb/`（状态目录）和备份包收紧到只给属主。T58 之后新建的已经是这样，这里管旧库。
  - 旧原因：T62 之前写下的拦下原因里，密码露前 4 个字符和后 2 个；换成现在的写法（只露第 1 个）。只在中心机上做。

不碰知识库目录本身和 `raw_mds/` 这些：用户可能有意共享给 Git 或别的用户。不重新扫原件，只改已经写下的文字。
"""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import Any

from . import sensitive
from .config import Config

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
    r = fix_reasons(cfg, store)
    if not r["spots"]:
        print("  [通过] 没有要换的")
    else:
        print(f"  换了 {r['spots']} 处（{r['items']} 条记录、{r['docs']} 篇文档的头部）。")
    if r["unsure"]:
        print(f"  [说明] 有 {r['unsure']} 处认不准是不是旧写法（密码里本来就有星号），没有动。想换的话重新处理那一篇。")
    return 0
