"""Git 镜像：多机共享的第二种方式——每台机器保留一份文档副本和自己的索引，断网也能查。

中心机一侧（kb publish）：把索引目录里的普通文档导出到一个 Git 仓库并推送。
  - 只导出普通文档。私密文档（单独的目录）、原件、状态库、令牌都不导出。
  - 仓库里是 docs/<分类>/<文档>.md、mirror.json（分类表、“文档 ID → 路径”对照、每篇的常变头部字段）和一份说明。
客户端一侧（kb pull）：拉取这个仓库，在本机用 QMD 建索引。之后 kb find / read / topics 都查本机。

Git 的登录方式（SSH 密钥或凭据管理器）由使用者自己配置，kb 不接触任何 Git 凭据。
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
from .search import KBError, fresh_head, qmd_env

FORMAT = 1
README = """# kb 知识库镜像

这个仓库由中心机上的 `kb publish` 自动生成，请不要手动修改：下次发布会覆盖。

- `docs/`：已入库的普通文档（带速查流程卡），按分类分目录。私密文档不在这里。
- `mirror.json`：分类表、文档 ID 与路径的对照，以及每篇的标签、备注、星标数这些常变的字段（它们不写在文档里，改了不用重算向量）。

在另一台机器上使用：`kb init --mirror <本仓库地址> ~/kb`，之后用 `kb pull` 更新。
"""


def _git(cwd: Path, *args: str, timeout: int = 180, check: bool = True) -> subprocess.CompletedProcess:
    if not shutil.which("git"):
        raise KBError("找不到 git 命令：先安装 Git", 500)
    # GIT_TERMINAL_PROMPT：需要输密码时直接失败，不要卡住等输入。
    # GIT_CEILING_DIRECTORIES：镜像目录里的 .git 坏了时，git 会往上找到外层的仓库（知识库目录自己用 Git 管着时），
    # 接下来的 set-url、reset --hard、push 就落在那个仓库上：丢文件，或把库的历史推到镜像。不许它越过这一层（T99）
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CEILING_DIRECTORIES": str(Path(cwd).resolve().parent)}
    try:
        for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):      # 从别的仓库的 git 钩子里运行时带着这些：不去掉，命令会落到那个仓库上（T101）
            env.pop(k, None)
        p = subprocess.run(["git", "-c", "core.quotepath=false", *args], cwd=cwd, env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise KBError(f"git {args[0]} 超过 {timeout} 秒没有完成（网络不通，或在等待输入密码）", 504) from None
    if check and p.returncode != 0:
        tail = (p.stderr or p.stdout).strip()[-400:]
        tail = tail.split("\n", 1)[1] if len(tail) == 400 and "\n" in tail else tail     # 截出来的半行不要：从整行开始
        hint = (f"。远端有这里没有的提交（别人推过，或仓库重建过）：删掉本机的镜像工作目录 {cwd} 再运行一次 kb publish"
                if args[0] == "push" and re.search(r"non-fast-forward|fetch first|rejected", tail) else "")
        raise KBError(f"git {args[0]} 失败：{tail}{hint}", 502)
    return p


def _is_local_path(remote: str) -> bool:
    return "://" not in remote and not re.match(r"^[\w.-]+@[\w.-]+:", remote)


def _head(repo: Path) -> str:
    p = _git(repo, "rev-parse", "--verify", "-q", "HEAD", check=False)
    return p.stdout.strip() if p.returncode == 0 else ""


def _doc_head(path: Path) -> tuple[str, bool]:
    """从文档头部取出 (文档 ID, 是否私密)。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        head = f.read(3000)
    m = re.search(r'(?m)^\s*id:\s*"?([0-9a-f]{6,})"?\s*$', head)
    private = bool(re.search(r'(?m)^\s*privacy:\s*"?local"?\s*$', head))
    return (m.group(1) if m else ""), private


# ---------------------------------------------------------------- 中心机：发布

def repo_dir(cfg: Config) -> Path:
    return (cfg.root / cfg["git"].get("dir", ".kb/mirror")).resolve()


def _prepare_repo(cfg: Config) -> Path:
    g = cfg["git"]
    remote, branch = (g.get("remote") or "").strip(), g.get("branch") or "main"
    if not remote:
        raise KBError("还没有配置镜像仓库：在 kb.toml 的 [git] 里填 remote（一个只给自己用的私有仓库地址，"
                      "或中心机上的一个路径，例如 ~/kb-mirror.git）")
    if _is_local_path(remote):
        bare = Path(remote).expanduser()
        remote = str(bare)
        if not bare.exists():                      # 放在中心机本机的裸仓库：不存在就建一个
            bare.parent.mkdir(parents=True, exist_ok=True)
            _git(bare.parent, "init", "--bare", str(bare))             # 不用 -b：Git 2.28 之前不认（T91）
            _git(bare, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    repo = repo_dir(cfg)
    if not (repo / ".git").is_dir():
        if repo.exists() and any(repo.iterdir()):
            raise KBError(f"{repo} 已经存在但不是 Git 仓库，请先移走它")
        repo.parent.mkdir(parents=True, exist_ok=True)
        _git(repo.parent, "clone", remote, str(repo))
        if _head(repo):
            if not (repo / "mirror.json").is_file():
                shutil.rmtree(repo, ignore_errors=True)
                raise KBError("这个仓库里已经有别的内容，不是 kb 的镜像。请换一个空仓库，免得覆盖它")
            _git(repo, "checkout", "-B", branch)
        else:
            _git(repo, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
    else:
        _git(repo, "remote", "set-url", "origin", remote)
    return repo


_ROW = re.compile(r"^- \[(?P<title>.*)\]\((?P<url>\S+?)\) — (?P<rest>.*)$")


def _mask_rows(data: bytes, skip_cats: set[str], store: Any) -> bytes:
    """清单索引页进镜像之前：落在不进镜像的分类里的条目，不露标题和网址（T98，主人 2026-12-18 定的）。
    文档本身不出去，这一页以前却照常列着它们。中心机上的那一页不动，只改导出去的这一份。"""
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return data
    from . import linklist
    for i, line in enumerate(lines):
        m = _ROW.match(line)
        if not m:
            continue
        cat = m["rest"].split(" · ", 1)[0] if " · " in m["rest"] else ""
        if cat not in skip_cats and store is not None:      # 还没入库的那几行上没写分类：问状态库
            try:
                r = store.by_key(linklist.source_key(m["url"]))
            except Exception:
                r = None
            cat = (r["category"] or "") if r is not None else ""
        if cat in skip_cats:
            lines[i] = "- （这一条所在的分类不进镜像，不在此列出）"
    return "\n".join(lines).encode("utf-8")


def publish(cfg: Config, store: Any = None, push: bool = True) -> dict[str, Any]:
    """导出普通文档到镜像仓库，有变化就提交并推送。返回 {docs, changed, commit, pushed, message}。"""
    g = cfg["git"]
    branch = g.get("branch") or "main"
    repo = _prepare_repo(cfg)
    ready, out = cfg.path("ready"), repo / "docs"
    # 备忘是个人琐事，默认不进镜像（镜像会被推到 Git 服务器上，也会被各台机器上的 Agent 读到）
    skip_cats = set(g.get("exclude_categories") or []) | {n for n in cfg.categories if cfg.local_only(n)} | {"_memo"}
    ids: dict[str, str] = {}
    heads: dict[str, dict] = {}
    want: set[str] = set()
    from . import tags as tagmod
    hidden = tagmod.private_ids(cfg, store)        # 头部或状态库任何一边写着私密的（T84：以前只看检索文件那份副本的头部）
    for src in sorted(ready.rglob("*.md")):
        rel = src.relative_to(ready).as_posix()
        if rel.split("/")[0] in skip_cats or src.is_symlink():
            continue
        doc_id, private = _doc_head(src)
        if private or (doc_id and doc_id in hidden):   # 双重保险：标了私密的文档即使放错了目录也不导出
            continue
        want.add(rel)
        if doc_id:
            ids[doc_id] = rel
        h = fresh_head(cfg, rel)                # 常变的字段不在文档里（T37）：随清单带过去
        if h:
            heads[rel] = h
        dest = out / rel
        data = src.read_bytes()
        if rel.startswith("_collections/"):
            data = _mask_rows(data, skip_cats, store)
        if not dest.is_file() or dest.read_bytes() != data:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    if not want and out.is_dir() and any(p.is_file() for p in out.rglob("*")):
        # 检索目录是空的（恢复之后还没同步、[paths] ready 写错了）：照着发布会把镜像里的文档全删掉并推送，各台客户端一拉就空了（T96）
        raise KBError("没有可以发布的文档：检索目录是空的，多半是还没有同步。先运行 kb sync 再发布；镜像没有动。"
                      f"真要清空镜像，删掉 {out} 再发布")
    if out.is_dir():
        for old in sorted(out.rglob("*"), reverse=True):
            if old.is_file() and old.relative_to(out).as_posix() not in want:
                old.unlink()
            elif old.is_dir() and not any(old.iterdir()):
                old.rmdir()
    cats = {n: {"description": c.get("description", "")} for n, c in cfg.categories.items() if n not in skip_cats}
    manifest = {"format": FORMAT, "collection": cfg["qmd"]["collection"], "categories": cats, "docs": len(want),
                "ids": dict(sorted(ids.items())), "heads": dict(sorted(heads.items()))}
    (repo / "mirror.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (repo / "README.md").write_text(README, encoding="utf-8")

    # 只提交自己生成的东西：镜像目录根上手放的文件（笔记、脚本）不跟着推出去（T89；以前是 git add -A）
    _git(repo, "add", "-A", "--", "mirror.json", "README.md")
    _git(repo, "add", "-A", "--", "docs", check=False)       # 一篇都没有、也从没有过的时候没有这个目录
    status = [ln for ln in _git(repo, "status", "--porcelain").stdout.splitlines() if ln.strip()]
    changed = sum(1 for ln in status if "docs/" in ln)
    res: dict[str, Any] = {"docs": len(want), "changed": changed, "pushed": False}
    if status:
        _git(repo, "-c", "user.name=kb", "-c", "user.email=kb@localhost", "commit", "-q", "-m",
             f"kb: {len(want)} 篇文档，本次变动 {changed} 个文件")
    res["commit"] = _head(repo)[:10]
    if not res["commit"]:
        res["message"] = "还没有可发布的文档。"
        return res
    ahead = _git(repo, "rev-list", "--count", f"origin/{branch}..HEAD", check=False)
    need_push = ahead.returncode != 0 or ahead.stdout.strip() != "0"
    if push and need_push:
        _git(repo, "push", "-u", "origin", f"HEAD:refs/heads/{branch}")
        res["pushed"] = True
    if store is not None:
        store.meta_set("last_publish", json.dumps({"at": time.time(), "commit": res["commit"], "docs": len(want)}))
    res["message"] = (f"镜像：{len(want)} 篇文档，" + (f"变动 {changed} 个文件" if status else "没有变化")
                      + ("，已推送" if res["pushed"] else ("" if not need_push else "，未推送")))
    return res


# ---------------------------------------------------------------- 客户端：拉取

def mirror_dir(cfg: Config) -> Path:
    return (cfg.root / cfg["mirror"].get("dir", "mirror")).resolve()


def state_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "mirror-state.json"


def state(cfg: Config) -> dict[str, Any]:
    try:
        return json.loads(state_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(cfg: Config, **kw: Any) -> None:
    f = state_file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({**state(cfg), **kw}), encoding="utf-8")


def _qmd(cfg: Config, *args: str, timeout: int = 1800, quiet: bool = True) -> tuple[int, str]:
    try:
        p = subprocess.run(["qmd", *args], cwd=cfg.root, env=qmd_env(cfg.root), capture_output=quiet, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, f"qmd {args[0]} 超时"
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip() if quiet else ""


def ensure_index(cfg: Config) -> str:
    """保证本机有 QMD 索引和指向镜像文档的集合。返回说明文字；没有装 qmd 时返回提示。"""
    if not shutil.which("qmd"):
        return "没有安装 qmd：先运行 npm install -g @tobilu/qmd，再运行 kb pull"
    coll = cfg["qmd"]["collection"]
    if not (cfg.root / ".qmd").exists():
        _qmd(cfg, "init", timeout=120)
    _, listing = _qmd(cfg, "collection", "list", timeout=120)
    if not re.search(rf"(?m)^{re.escape(coll)} \(", listing):
        docs = mirror_dir(cfg) / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        rc, out = _qmd(cfg, "collection", "add", str(docs.relative_to(cfg.root)), "--name", coll, timeout=600)
        if rc != 0:
            raise KBError(f"建立 QMD 集合失败：{out[-300:]}", 500)
    return ""


def pull(cfg: Config, embed: bool | None = None, timeout: int = 180) -> dict[str, Any]:
    """拉取镜像并更新本机索引。返回 {commit, changed, docs, embedded, message}。"""
    m = cfg["mirror"]
    url, branch = (m.get("url") or "").strip(), m.get("branch") or "main"
    if not url:
        raise KBError("这台机器没有配置镜像。用 kb init --mirror <仓库地址> <目录> 设置")
    try:
        return _pull(cfg, url, branch, embed, timeout)
    except KBError:                 # 哪一步失败都记一笔：十分钟里的查找不再各拉一遍（以前只有 git 出错才记，T98）
        _save_state(cfg, tried_at=time.time())
        raise


def _manifest(text: str) -> dict[str, Any]:
    try:
        if "\ufffd" in text:                # 不是 UTF-8 的字节解码时被换成了这个字符：按格式不对算（T99，以前抛原始异常）
            raise KBError("仓库里的 mirror.json 格式不对：它不是 kb publish 生成的镜像，或者被手改过")
        manifest = json.loads(text)
    except ValueError:
        raise KBError("仓库里没有 mirror.json：它不是 kb publish 生成的镜像，或中心机还没有发布过") from None
    if not isinstance(manifest, dict) or not all(isinstance(manifest.get(k, 0), int) for k in ("format", "docs")):
        raise KBError("仓库里的 mirror.json 格式不对：它不是 kb publish 生成的镜像，或者被手改过")
    if int(manifest.get("format", 0)) > FORMAT:
        raise KBError("镜像是更新版本的 kb 生成的，请先升级这台机器上的 kb")
    return manifest


def _pull(cfg: Config, url: str, branch: str, embed: bool | None, timeout: int) -> dict[str, Any]:
    m = cfg["mirror"]
    repo = mirror_dir(cfg)
    first = not (repo / ".git").is_dir()
    old = ""
    if first:
        if repo.exists() and any(repo.iterdir()):
            raise KBError(f"{repo} 已经存在但不是 Git 仓库，请先移走它")
        repo.parent.mkdir(parents=True, exist_ok=True)
        _git(repo.parent, "clone", "--branch", branch, url, str(repo), timeout=max(timeout, 600))
    else:
        old = _head(repo)
        try:
            _git(repo, "remote", "set-url", "origin", url)
        except KBError as e:                  # 第一次拉取中途被打断，留下半个仓库
            raise KBError(f"{repo} 里的镜像是坏的（多半是第一次拉取中途断了）：删掉这个目录再运行 kb pull。原话：{e}", 502) from None
        _git(repo, "fetch", "--prune", "origin", branch, timeout=timeout)
        # 先看拉到的清单认不认得，再动本机的副本：不认得的留着旧的继续用
        _manifest(_git(repo, "show", "FETCH_HEAD:mirror.json", check=False).stdout or "")
        # 镜像是只读副本：直接对齐到远端，中心机重建过仓库也不会卡在合并冲突上
        _git(repo, "reset", "--hard", "-q", "FETCH_HEAD")
        _git(repo, "clean", "-fdq")
    new = _head(repo)
    try:
        manifest = _manifest((repo / "mirror.json").read_bytes().decode("utf-8", errors="replace"))
    except OSError:
        raise KBError("仓库里没有 mirror.json：它不是 kb publish 生成的镜像，或中心机还没有发布过") from None
    changed = 0
    if old and old != new:
        diff = _git(repo, "diff", "--name-only", old, new, "--", "docs", check=False).stdout
        changed = len([x for x in diff.splitlines() if x.strip()])
    elif first:
        changed = int(manifest.get("docs", 0))

    res: dict[str, Any] = {"commit": new[:10], "changed": changed, "docs": int(manifest.get("docs", 0)),
                           "embedded": False, "first": first}
    note = ensure_index(cfg)
    if note:
        res["message"] = f"已拉取 {res['docs']} 篇文档，但索引没有更新（{note}）。"
        _save_state(cfg, pulled_at=time.time(), tried_at=time.time(), commit=new)
        return res
    st = state(cfg)
    if changed or first or not st.get("indexed") == new:
        rc, out = _qmd(cfg, "update")
        if rc != 0:
            raise KBError(f"qmd update 失败：{out[-300:]}", 500)
    want_embed = m.get("embed", True) if embed is None else embed
    if want_embed and (changed or first or st.get("embedded") != new):
        rc, out = _qmd(cfg, "embed")           # 第一次会下载向量模型（约 640 MB）
        res["embedded"] = rc == 0
        if rc != 0:
            res["embed_error"] = out[-300:]
    _save_state(cfg, pulled_at=time.time(), tried_at=time.time(), commit=new, indexed=new,
                embedded=new if res["embedded"] else st.get("embedded", ""))
    what = "首次拉取" if first else ("没有新内容" if old == new else f"更新 {changed} 个文件")
    res["message"] = (f"镜像 {res['commit']}：{what}，共 {res['docs']} 篇文档。"
                      + ("" if not want_embed or res["embedded"] or not (changed or first) else
                         " 向量没有更新（关键词查找不受影响），原因：" + res.get("embed_error", "")))
    return res


def maybe_pull(cfg: Config) -> str:
    """查找之前顺手更新：距上次拉取超过设定的小时数时拉一次。断网或失败时不报错，继续用本机的副本。"""
    hours = float(cfg["mirror"].get("auto_pull_hours", 6))
    st = state(cfg)
    now = time.time()
    if hours <= 0 or now - float(st.get("pulled_at", 0)) < hours * 3600 or now - float(st.get("tried_at", 0)) < 600:
        return ""
    try:
        # 顺手的这一次不算向量：qmd embed 可能要几分钟（第一次还要下模型），查找等不起。留给 kb pull（T98）
        res = pull(cfg, embed=False, timeout=20)
        return "" if not res["changed"] else f"（已自动更新镜像：{res['changed']} 个文件有变化；向量等下一次 kb pull）"
    except KBError as e:
        age = (now - float(st.get("pulled_at", 0))) / 3600 if st.get("pulled_at") else 0
        return f"（镜像没能更新：{str(e)[:80]}；正在使用 {age:.0f} 小时前的副本）"
