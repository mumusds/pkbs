"""kb init：新建知识库目录，或把这台机器设成客户端。可以重复运行：已有的文件不会被覆盖。"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

SRC = Path(__file__).resolve().parent / "templates"   # 模板随安装包一起发布（这里是唯一的一份，直接改）
DIRS = ("inbox", "raw_mds", "rag_ready_mds", "rag_ready_private", "review", "sources", "versions", ".kb")
GITIGNORE = ".kb/\n.qmd/\nbackups/\n__pycache__/\n"
CLIENT_TOML = '''# 这台机器是客户端：kb find / read / topics / add / status 都转发给中心机。
[remote]
url       = "{url}"
token_env = "KB_TOKEN"      # 令牌放在这个环境变量里，不要写进文件
'''


def _toml_str(v: str) -> str:
    """放进双引号里的值：反斜杠和引号转义，不然地址里带一个引号就写出一份读不了的 kb.toml。"""
    return v.replace("\\", "\\\\").replace('"', '\\"')


def _copy(src: Path, dest: Path, made: list[str]) -> None:
    if dest.exists() or not src.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(src, dest)
    made.append(dest.name + ("/" if src.is_dir() else ""))


CONTRIBUTE = "- 解决了一个知识库没有收录的问题后，按 `kb-contribute` 技能把经验写成草稿放进 `inbox/`，由用户审核。\n"
CONTRIBUTE_CLIENT = "- 解决了一个知识库没有收录的问题后，把经验整理成一段给用户看，由用户决定要不要存进知识库（这台机器是客户端，没有交草稿的目录）。\n"


def _client_rules(root: Path, made: list[str]) -> None:
    """客户端目录的 AGENTS.md、CLAUDE.md。客户端没有 kb-contribute 技能，也没有 inbox/：
    那一条换成“交给用户”，不然 Agent 会自己建一个本地 inbox/，写进去的草稿中心机看不到（T90）。"""
    dest = root / "AGENTS.md"
    if not dest.exists():
        text = (SRC / "AGENTS.md").read_text(encoding="utf-8")
        dest.write_text(text.replace(CONTRIBUTE, CONTRIBUTE_CLIENT), encoding="utf-8")
        made.append("AGENTS.md")
    _copy(SRC / "CLAUDE.md", root / "CLAUDE.md", made)


def _qmd(root: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run(["qmd", *args], cwd=root, env={**os.environ, "PWD": str(root)}, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=120)
    return p.returncode, (p.stdout + p.stderr).strip()


MIRROR_TOML = '''# 这台机器用 Git 镜像：文档副本和索引都在本机，kb find / read / topics 不经过中心机，断网也能用。
[mirror]
url    = "{url}"
dir    = "mirror"
embed  = true            # 是否在本机生成向量（语义检索要用；第一次会下载约 640 MB 的模型）
auto_pull_hours = 6      # 查找时如果距上次拉取超过这么久，先自动拉一次；0 表示只手动 kb pull
'''


def _init_mirror(args: argparse.Namespace, root: Path, toml: Path) -> int:
    from .config import Config
    from .search import KBError
    from . import mirror
    if toml.exists():
        print(f"[错误] {toml} 已经存在。要改成镜像模式，请手动编辑它，加上 [mirror] 一节。")
        return 1
    hub = (args.client or "").rstrip("/")
    if hub and not re.match(r"^https?://[^/\s]+", hub):
        print("[错误] --client 要填中心机的地址，例如 http://hub:8765")
        return 1
    text = MIRROR_TOML.format(url=_toml_str(args.mirror))
    if hub:
        text += "\n# 入库（kb add）、查私密文档（--private）和 --hub 查询交给中心机。\n" + CLIENT_TOML.split("\n", 1)[1].format(url=_toml_str(hub))
    toml.write_text(text, encoding="utf-8")
    if not (root / ".gitignore").exists():
        (root / ".gitignore").write_text(".kb/\n.qmd/\nmirror/\n", encoding="utf-8")
    made: list[str] = []
    _client_rules(root, made)
    print(f"已把 {root} 设成镜像模式：{args.mirror}" + (f"；中心机 {hub}" if hub else ""))
    try:
        res = mirror.pull(Config(toml), embed=False)
    except KBError as e:
        print(f"\n[注意] 第一次拉取没有成功：{e}")
        print("  先确认这台机器能访问这个仓库（git ls-remote <地址> 不用输密码就能列出内容），再运行 kb pull。")
        return 1
    print("  " + res["message"])
    print("\n接下来：")
    print(f"  1. cd {shlex.quote(str(root))} && kb pull          # 生成向量（语义检索用；只用关键词查找可以跳过）")
    print("  2. kb find <词>                  # 查本机副本，断网也能用；kb pull 更新")
    if hub:
        print("  3. 入库要经过中心机：在中心机上 kb token add <设备名> --scope write，这台机器上 export KB_TOKEN=<令牌>")
    return 0


def run(args: argparse.Namespace) -> int:
    root = Path(args.dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    toml = root / "kb.toml"
    made: list[str] = []

    for flag, value in (("--client", args.client), ("--mirror", args.mirror)):
        if value is not None and not str(value).strip():      # 给了个空值：以前当成没给，直接建成了中心机（T88）
            print(f"[错误] {flag} 后面要写地址，现在是空的")
            return 1
    if args.mirror:
        return _init_mirror(args, root, toml)
    if not args.client and toml.is_file():                    # 这里已经是客户端：只补说明文件，不建中心机的那一套目录（T88）
        try:
            import tomllib
            have = tomllib.loads(toml.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            have = {}
        client = isinstance(have.get("remote"), dict) and have["remote"].get("url")
        mirror = isinstance(have.get("mirror"), dict) and have["mirror"].get("url")
        if (client or mirror) and not have.get("categories"):
            _client_rules(root, made)
            print(f"{root} 是客户端（" + (f"中心机：{client}" if client else f"镜像：{mirror}") + "），没有建中心机用的目录。"
                  + (f"补上了：{'、'.join(made)}" if made else "说明文件都在，没有要补的。"))
            return 0
    if args.client:
        url = args.client.rstrip("/")
        if not re.match(r"^https?://[^/\s]+", url):
            print("[错误] --client 要填中心机的地址，例如 http://hub:8765 或 https://kb.example.net")
            return 1
        if toml.exists():
            print(f"[错误] {toml} 已经存在。要改成客户端，请手动编辑它，只保留 [remote] 一节。")
            return 1
        toml.write_text(CLIENT_TOML.format(url=_toml_str(url)), encoding="utf-8")
        _client_rules(root, made)
        print(f"已把 {root} 设成客户端，中心机：{url}")
        print("\n接下来：")
        print("  1. 在中心机上运行 kb token add <这台设备的名字> --scope write，得到令牌")
        print("  2. 在这台机器上设置环境变量：export KB_TOKEN=<令牌>（写进 shell 的启动文件）")
        print(f"  3. cd {shlex.quote(str(root))} && kb doctor      # 检查能否连上中心机")
        return 0

    if not (SRC / "kb.toml").is_file():
        print(f"[错误] 找不到模板 {SRC / 'kb.toml'}：kb 的安装不完整，请重新安装。")
        return 1
    new_config = not toml.exists()
    try:
        text = (SRC / "kb.toml").read_text(encoding="utf-8") if new_config else toml.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        print(f"[错误] {toml} 不是 UTF-8 编码。用编辑器另存为 UTF-8 再运行")
        return 1
    if args.local_model:
        q = lambda v: json.dumps(v, ensure_ascii=False)      # noqa: E731  带引号、反斜杠的值也写成合法的 TOML 字符串
        block = (f'api          = "ollama"\nbase_url     = {q(args.local_url.rstrip("/"))}\napi_key_env  = ""\n'
                 f'model        = {q(args.local_model)}\nvision_model = {q(args.local_model)}\n')
        text, n = re.subn(r'(?m)^base_url     = ""\napi_key_env  = ""\nmodel        = ""\nvision_model = ""\n',
                          lambda m: block, text, count=1)
        if n and not new_config:
            made.append("kb.toml 的 [llm.local]")
        elif not n:
            print("[注意] [llm.local] 已经填过或格式不同，没有改动；需要的话请手动编辑 kb.toml。")
    if new_config or (args.local_model and text != toml.read_text(encoding="utf-8")):
        toml.write_text(text, encoding="utf-8")
    if new_config:
        made.append("kb.toml")
    for d in DIRS:
        if not (root / d).is_dir():
            (root / d).mkdir(parents=True, mode=0o700 if d == ".kb" else 0o777)    # .kb/ 只给自己（T58）
            made.append(d + "/")
    if not (root / ".gitignore").exists():
        (root / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
        made.append(".gitignore")
    for rel in ("AGENTS.md", "CLAUDE.md", ".claude/skills/kb-contribute"):
        _copy(SRC / rel, root / rel, made)

    print(f"知识库目录：{root}")
    print("  新建：" + ("、".join(made) if made else "没有（都已存在）"))
    if not new_config:
        print("  kb.toml 已经存在，其余内容没有改动。")

    # QMD：在知识库目录里建一个项目内的索引，两个集合分别对应普通文档和私密文档
    from .config import Config
    cfg = Config(toml)
    if args.no_qmd:
        print("  QMD：已跳过（--no-qmd）")
    elif not shutil.which("qmd"):
        print("  QMD：没有安装。先运行 npm install -g @tobilu/qmd，再重新运行 kb init。")
    else:
        if not (root / ".qmd").exists():
            _qmd(root, "init")
        _, listing = _qmd(root, "collection", "list")
        for key, coll in (("ready", cfg["qmd"]["collection"]), ("ready_private", cfg["qmd"]["private_collection"])):
            if re.search(rf"(?m)^{re.escape(coll)} \(", listing):
                print(f"  QMD：集合 {coll} 已存在")
                continue
            rc, out = _qmd(root, "collection", "add", cfg["paths"][key], "--name", coll)
            print(f"  QMD：集合 {coll} → {cfg['paths'][key]}/" + ("" if rc == 0 else f"  [失败] {out[-200:]}"))

    if args.admin_token:
        from .server import check_token_name, new_token
        try:
            check_token_name(args.admin_token)
        except Exception as e:                  # 名字里有不收的字符：说清楚，别的照常建好
            print(f"  [错误] 没有生成管理令牌：{e}")
            return 1
        from .store import Store
        store = Store(cfg.path("state"))
        if any(t["name"] == args.admin_token for t in store.token_list()):
            print(f"  令牌：已有名为 {args.admin_token} 的令牌，没有重新生成。")
        else:
            tok, sha = new_token()
            store.token_add(args.admin_token, sha, "admin", True)
            print(f"\n  管理令牌 {args.admin_token}（只显示这一次，用它登录网页）：\n\n    {tok}\n")

    if getattr(args, "quiet", False):          # kb restore 调用时：后面的提示由它自己给
        return 0
    ext = cfg["llm"]["external"]
    print("\n接下来：")
    step = 1
    if new_config:
        print(f"  {step}. 编辑 {toml}：按自己的需要改 [categories.*] 分类表；[llm.external] 填外部模型接口")
        step += 1
    if ext.get("api_key_env"):
        print(f"  {step}. 设置外部模型的密钥：export {ext['api_key_env']}=<密钥>")
        step += 1
    if cfg.has_local_only() and not cfg.llm("local"):
        print(f"  {step}. 分类表里有“仅本地”分类：安装 Ollama 并 ollama pull qwen3.5:9b，"
              "然后重新运行 kb init --local-model qwen3.5:9b，或手动填写 [llm.local]")
        step += 1
    print(f"  {step}. cd {shlex.quote(str(root))} && kb doctor      # 逐项检查")
    print(f"  {step + 1}. kb add <网址或文件>，然后 kb sync；多机或网页使用：kb serve")
    return 0
