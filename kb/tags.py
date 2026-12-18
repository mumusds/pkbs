"""标签治理：索引、归一化、候选（规格：docs/04-PIPELINE.md 第 6 节）。

要解决的是标签膨胀：同一个概念出现 k8s、Kubernetes、容器编排 三个标签。做法：
- 入库前把库里已有的、和这篇文档最接近的一批标签交给模型，要求优先复用（candidates）；
- 模型给的标签先归一化再落盘：统一写法、查别名表、对齐库里已有的写法（normalize）；
- 用户亲手改过的标签永远优先，并作为示例写进后面的提示（examples）。
“最接近”用字面重合加使用次数来算，不用向量。
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .config import Config

MAX_LEN = 40                 # 一个标签最长多少个字符
MODEL_MAX = 6                # 模型给的标签最多留几个
TOTAL_MAX = 10               # 和用户给的、清单主题合并后最多几个
COMMON_MIN = 3               # 常用词：用在不少于这么多篇……
COMMON_SHARE = 0.1           # ……并且不少于有标签的文档的这个比例上。它只在和这篇对得上时进候选
CACHE_VERSION = 2            # 0.6 起每项多了 tagged 和头部字段，范围扩大到 raw_mds/ 下全部文档；版本号没动，
                             # 旧缓存的项里没有 tagged，读到就重读那个文件（等于整份重建一次）
SKIP_DIRS = ("_collections", "_links")     # 它们的 tags 是清单主题名，自动生成的，不是内容标签：不进标签统计（tagged 为假）
HEAD_TEXT = ("source_type", "source_url", "captured_at", "updated_at", "trust", "repo", "language", "pushed_at",
             "refreshed_at", "note", "repo_description", "site", "author")     # 原样记下的头部字段（文字）
MEMORY_TTL = 0.0             # 大于 0 时，这么多秒内重复调用不重新扫目录。没有启用：kb serve 也是每次按修改时间重读（04 的 6.4）
_memory: dict[str, tuple[float, "TagIndex"]] = {}
# 这个进程里上一次读到的（T68）：知识库目录 → {"cache": 缓存文件的修改时间和大小, "files": 头部, "index": 标签索引, "inputs": 别名表这些}。
# 每次照旧把全库文件的修改时间和大小比一遍；都没变时不再重读 11 MB 的缓存文件、不重建索引，直接给上一次的那一份。
# 拿到索引的地方都只读不改（要改的先复制），所以可以共用。
_loaded: dict[str, dict[str, Any]] = {}

STOP = frozenset("教程 笔记 文章 总结 学习 技术 分享 干货 入门 指南 其他 杂项 未分类 资料 收藏 "
                 "tutorial note notes blog article misc other guide".split())

_BUILTIN = """
Kubernetes: k8s, kube
JavaScript: js, java script
TypeScript: ts
Python: py, python3
Go: golang
C++: c++, cpp, cplusplus
C#: c#, csharp
.NET: dotnet, .net core
Node.js: node, nodejs, node.js
Vue: vue.js, vuejs
React: react, react.js, reactjs
Next.js: next.js, nextjs
PostgreSQL: postgres, postgresql, pgsql
MySQL: mysql
MongoDB: mongo, mongodb
Redis: redis
Elasticsearch: es, elastic search, elasticsearch
Nginx: nginx
Docker: docker
Docker Compose: docker compose, docker-compose
GitHub Actions: gh actions, github action, github actions
GitHub: git hub, github
CI/CD: ci/cd, cicd, ci cd
VS Code: vscode, vs code, visual studio code
LLM: llm, 大模型, 大语言模型, large language model
RAG: rag, 检索增强生成, 检索增强
MCP: mcp, model context protocol
ChatGPT: gpt, chatgpt, chat gpt
Claude Code: claude code, claudecode
提示词: prompt, 提示词, prompt engineering, 提示工程
机器学习: ml, machine learning, 机器学习
深度学习: dl, deep learning, 深度学习
WSL: wsl2, wsl
macOS: macos, mac os, osx, os x
Linux: linux
Ubuntu: ubuntu
Shell: shell, shell 脚本, bash
正则表达式: regex, regexp, 正则, 正则表达式
HTTP/2: http2, http/2
WebSocket: ws, websocket, web socket
OAuth 2.0: oauth2, oauth 2.0, oauth2.0
JWT: jwt, json web token
Terraform: tf, terraform
Tailscale: tailscale
WireGuard: wireguard, wg
Ollama: ollama
vLLM: vllm
GPU: gpu, 显卡
CUDA: cuda
SQLite: sqlite, sqlite3
FastAPI: fastapi, fast api
Django: django
PyTorch: pytorch, torch
Hugging Face: huggingface, hugging face, hf
AWS: aws, amazon web services
Google Cloud: gcp, google cloud
systemd: systemd
SSH: ssh
TLS: tls, ssl, https 证书
反向代理: 反代, reverse proxy, 反向代理
"""
# 内置别名表：只收没有歧义的常见技术写法。左边是 alias_key，右边是规范写法。
BUILTIN_ALIASES: dict[str, str] = {a.strip(): line.split(": ", 1)[0]
                                   for line in _BUILTIN.strip().split("\n") for a in line.split(": ", 1)[1].split(",")}

_DROP = str.maketrans("", "", "-_./·・'’\"()（）")

# 大小写不同就是不同的词：表里的写法一字不差才算它，键和普通写法分开，不查别名表（04 的 6.4）。
# 其余标签比较时不分大小写：Javascript 和 JavaScript 这类懒写法比真撞车的多得多。
CASE_SENSITIVE = ("ReAct", "LoRA", "LoRa", "PaLM")


def alias_key(tag: str) -> str:
    """查别名表用的键：NFKC + 小写 + 空白压成一个空格。"""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(tag))).strip().lower()


def clean(tag: Any) -> str:
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(tag))).strip()
    s = s.lstrip("#").strip().strip("\"'“”‘’《》「」『』").strip()
    return s


@functools.lru_cache(maxsize=64)
def _exact_set(words: tuple[str, ...]) -> frozenset[str]:
    return frozenset(w for w in map(clean, words) if w)


EXACT = _exact_set(CASE_SENSITIVE)


def case_sensitive(cfg: Config) -> frozenset[str]:
    """区分大小写的写法：内置的，加上 kb.toml 里 [tags] case_sensitive 追加的。"""
    return _exact_set((*CASE_SENSITIVE, *(cfg["tags"].get("case_sensitive") or ())))     # Config 已经查过是一组字符串


def norm_key(tag: Any, exact: frozenset[str] = EXACT) -> str:
    """比较两个标签是不是同一个用的键。不删 + 和 #：C++、C# 不能和 C 撞在一起。
    exact 里的写法（区分大小写的表）的键是“(原样)”：普通写法的键里没有括号，撞不上。"""
    return _key(str(tag), exact)


@functools.lru_cache(maxsize=65536)      # 每次查询要对全库的标签各算一遍；标签的写法就那么几千种
def _key(tag: str, exact: frozenset[str]) -> str:
    if exact:
        c = clean(tag)
        if c in exact:
            return "(" + re.sub(r"\s+", "", c) + ")"
    return _norm_key(tag)


@functools.lru_cache(maxsize=65536)
def _norm_key(tag: str) -> str:
    # 数字之间的点是版本号的一部分：Java 1.8 和 Java 18 不是一个标签（T98）。别的点照旧去掉（Node.js = nodejs）
    s = re.sub(r"(?<=\d)\.(?=\d)", "\uffff", re.sub(r"\s+", "", unicodedata.normalize("NFKC", tag).casefold()))
    return s.translate(_DROP).replace("\uffff", ".")


@dataclass
class DocTags:
    id: str
    title: str
    category: str
    privacy: str
    tags: list[str]
    tags_by: str = ""
    tags_at: str = ""
    mtime_ns: int = 0
    captured: str = ""               # 入库日期（captured_at）


@dataclass
class TagInfo:
    name: str                        # 展示用的写法：这个键下出现次数最多的那种；次数相同取用户改过的文档里的写法
    key: str
    count: int = 0                   # 多少篇文档用了它
    count_public: int = 0            # 其中不是私密的
    docs: list[str] = field(default_factory=list)
    user: int = 0                    # 其中标签是用户亲手改的
    categories: dict[str, int] = field(default_factory=dict)
    forms: dict[str, list[int]] = field(default_factory=dict)   # 这个键下的每种写法 → [次数, 用户改过的次数]
    rels: list[str] = field(default_factory=list, repr=False, compare=False)    # 和 docs 一一对应的相对路径（TagIndex.updated 用）


class TagIndex:
    def __init__(self, docs: dict[str, DocTags], aliases: dict[str, str] | None = None,
                 not_dup: set[frozenset[str]] | None = None, exact: frozenset[str] = EXACT) -> None:
        self.docs = docs                                  # 相对路径 → 这篇文档的标签信息（不含清单和网址文档）
        self.exact = exact                                # 区分大小写的写法（case_sensitive）
        self.heads: dict[str, dict[str, Any]] = {}        # 相对路径 → 头部字段（全部文档）；load_index 填
        self.by_id: dict[str, dict[str, Any]] | None = None   # 文档 ID → 头部字段加 path；head_index 第一次用到时拼
        self.memo: dict[Any, Any] = {}                    # 从这一份索引算出来、可以反复用的东西（“相关”的倒排表）。索引换了它就没了
        self.aliases = aliases or {}                      # alias_key → 规范写法（三张表按优先级合好）
        self.fixed: set[str] = set()                      # 其中来自 kb.toml 和合并记录的键（盖过库里已有的写法）
        self.not_dup = not_dup or set()
        self.tags: dict[str, TagInfo] = {}
        spell: dict[str, dict[str, list[int]]] = {}       # key → 写法 → [次数, 用户改过的次数]
        for rel, d in docs.items():
            self._count(rel, d, self.tags, spell)
        for k, forms in spell.items():
            self.tags[k].name = sorted(forms, key=lambda f: (-forms[f][0], -forms[f][1], f))[0]
            self.tags[k].forms = forms

    def _count(self, rel: str, d: DocTags, tags: dict[str, TagInfo], spell: dict[str, dict[str, list[int]]],
               only: str | None = None) -> None:
        """把一篇文档算进去。only 给了就只算那一个键。"""
        seen: set[str] = set()
        for t in d.tags:
            k = self.key(t)
            if not k or k in seen:
                continue
            seen.add(k)
            if only is not None and k != only:
                continue
            info = tags.setdefault(k, TagInfo(t, k))
            info.count += 1
            info.count_public += d.privacy != "local"
            info.docs.append(d.id)
            info.rels.append(rel)
            info.user += d.tags_by == "user"
            info.categories[d.category] = info.categories.get(d.category, 0) + 1
            f = spell.setdefault(k, {}).setdefault(t, [0, 0])
            f[0] += 1
            f[1] += d.tags_by == "user"

    def updated(self, docs: dict[str, DocTags], touched: set[str]) -> "TagIndex":
        """只有几篇文档变了时，从这一份算出新的一份（T81）。docs 是新的全表，顺序和从头建时一样；
        touched 是变了、新加、没了的相对路径。只重算这几篇用到的标签，别的 TagInfo 两份共用（都是只读的）。
        结果和 TagIndex(docs, …) 一模一样，连字典里的先后也一样（tests/test_t81.py 拿随机改动对过）。"""
        new = TagIndex.__new__(TagIndex)
        new.docs, new.exact = docs, self.exact
        new.heads, new.by_id, new.memo = {}, None, {}
        new.aliases, new.fixed, new.not_dup = self.aliases, self.fixed, self.not_dup
        keys: list[str] = []
        for rel in touched:
            for d in (self.docs.get(rel), docs.get(rel)):
                for t in d.tags if d is not None else ():
                    k = self.key(t)
                    if k and k not in keys:
                        keys.append(k)
        pos = {rel: i for i, rel in enumerate(docs)}
        tags = dict(self.tags)
        reorder = False
        for k in keys:
            old = self.tags.get(k)
            rels = [r for r in (old.rels if old else ()) if r not in touched]
            rels += [r for r in touched if r in docs and any(self.key(t) == k for t in docs[r].tags)]
            rels.sort(key=pos.__getitem__)
            if not rels:
                tags.pop(k, None)
                continue
            one: dict[str, TagInfo] = {}
            spell: dict[str, dict[str, list[int]]] = {}
            for r in rels:
                self._count(r, docs[r], one, spell, only=k)
            info = one[k]
            info.name = sorted(spell[k], key=lambda f: (-spell[k][f][0], -spell[k][f][1], f))[0]
            info.forms = spell[k]
            reorder = reorder or old is None or old.rels[0] != info.rels[0] or info.rels[0] in touched
            tags[k] = info
        if reorder:
            # 字典里标签的先后是“第一次出现在哪篇文档、那篇里排第几”：新标签、换了第一篇的标签要排回该在的位置
            def first(k: str) -> tuple[int, int]:
                d = docs[tags[k].rels[0]]
                n = 0
                for t in d.tags:
                    if self.key(t) == k:
                        break
                    n += 1
                return pos[tags[k].rels[0]], n
            tags = {k: tags[k] for k in sorted(tags, key=first)}
        new.tags = tags
        return new

    def key(self, tag: Any) -> str:
        return norm_key(tag, self.exact)

    def common(self) -> set[str]:
        """常用词的键：用在不少于 3 篇、并且不少于有标签的文档的 10% 上（04 的 6.3）。"""
        n = sum(1 for d in self.docs.values() if d.tags)
        return {k for k, t in self.tags.items() if t.count >= max(COMMON_MIN, COMMON_SHARE * n)}

    def public(self, hidden: Any = ()) -> "TagIndex":
        """去掉私密文档后重新统计的副本：给没有私密权限的令牌、发给外部模型的提示用。
        hidden 是状态库里标着私密的 ID（store.private_ids()）：头部没写私密、状态库写了的也要去掉（T84）。"""
        out = TagIndex({p: d for p, d in self.docs.items() if d.privacy != "local" and d.id not in hidden},
                       self.aliases, self.not_dup, self.exact)
        out.fixed = self.fixed
        out.heads = {p: h for p, h in self.heads.items() if h.get("privacy") != "local" and str(h.get("id") or "") not in hidden}
        return out

    def names_for(self, key: str) -> list[str]:
        """这个标签的写法，加上别名表里指向它的全部别名（都是小写）。"""
        info = self.tags[key]
        rev = self.__dict__.get("_rev")
        if rev is None:                                       # 反查表只建一次：别名表有一百多条，标签可能上千
            rev = {}
            for a, target in self.aliases.items():
                rev.setdefault(self.key(target), []).append(a)
            self.__dict__["_rev"] = rev
        return [info.name.lower(), *[a for a in rev.get(key, ()) if a != info.name.lower()]]


def _cache_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "tags.json"


# 缓存是“基准文件 + 追加的改动”（T81）。两万篇时基准文件十几 MB，以前改一篇就整个重写一遍（序列化加写盘一百多毫秒）；
# 现在只往 tags.json.log 追加变了的那几项，一行一项：{"rel": 相对路径, "f": 那一项} 或 {"rel": 相对路径, "gone": true}。
# 攒够了（行数或大小过线）、或者一次变得多，才重写基准文件并清掉 .log。
# 每一项都带着文件的修改时间、大小、inode，读的时候逐个和文件对：追加丢了、两个进程交错着写，最多是那一篇重读一遍。
JOURNAL_STEP = 64                 # 一次变的不超过这么多篇才追加
JOURNAL_LINES = 2000              # .log 超过这么多行就合进基准文件
JOURNAL_BYTES = 2 * 1024 * 1024


def _journal_file(cfg: Config) -> Path:
    return _cache_file(cfg).with_name("tags.json.log")


def _cache_sig(cfg: Config) -> tuple[Any, Any] | None:
    """缓存现在是哪一份：基准文件和 .log 各自的（修改时间、大小、inode）。基准文件不在时是 None。"""
    base = _file_sig(_cache_file(cfg))
    return None if base is None else (base, _file_sig(_journal_file(cfg)))


def _read_cache(cfg: Config) -> dict[str, Any]:
    try:
        cached = json.loads(_cache_file(cfg).read_text(encoding="utf-8"))
        files = cached["files"] if cached.get("version") == CACHE_VERSION and isinstance(cached["files"], dict) else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    try:
        lines = _journal_file(cfg).read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return files
    for line in lines:
        try:
            item = json.loads(line) if line.strip() else None
        except ValueError:
            continue                              # 写到一半的最后一行
        if not isinstance(item, dict) or not isinstance(item.get("rel"), str):
            continue
        if item.get("gone"):
            files.pop(item["rel"], None)
        elif isinstance(item.get("f"), dict):
            files[item["rel"]] = item["f"]
    return files


def _write_cache(cfg: Config, now: dict[str, dict[str, Any]], changed: list[str], gone: list[str], had_base: bool) -> None:
    """把这次的变化记下来。写不了时抛 OSError（只读的目录：镜像客户端）。"""
    from .pipeline import write_atomic
    log = _journal_file(cfg)
    if had_base and len(changed) + len(gone) <= JOURNAL_STEP and _cache_file(cfg).is_file():
        try:
            size = log.stat().st_size
        except OSError:
            size = 0
        lines = [json.dumps({"rel": rel, "f": now[rel]}, ensure_ascii=False) for rel in changed]
        lines += [json.dumps({"rel": rel, "gone": True}, ensure_ascii=False) for rel in gone]
        if size < JOURNAL_BYTES:
            n = _journal_lines.get(str(log), (None, 0))
            count = n[1] if n[0] == size else (log.read_bytes().count(b"\n") if size else 0)
            if count + len(lines) <= JOURNAL_LINES:
                with open(log, "a", encoding="utf-8") as f:       # 一次 write：几行一起落盘
                    f.write("".join(x + "\n" for x in lines))
                _journal_lines[str(log)] = (log.stat().st_size, count + len(lines))
                return
    write_atomic(_cache_file(cfg), json.dumps({"version": CACHE_VERSION, "files": now}, ensure_ascii=False))
    try:
        log.unlink()
    except FileNotFoundError:
        pass
    _journal_lines.pop(str(log), None)


_journal_lines: dict[str, tuple[int, int]] = {}      # .log 的路径 → (上次看到的大小, 行数)：大小没变就不用再数


def _alias_tables(cfg: Config, store: Any) -> tuple[dict[str, str], set[str]]:
    merged = dict(BUILTIN_ALIASES)
    fixed: set[str] = set()
    recorded: dict[str, Any] = {}
    if store is not None:
        try:
            recorded = json.loads(store.meta_get("tag_aliases") or "{}")
        except ValueError:
            recorded = {}
    for table in (recorded if isinstance(recorded, dict) else {}, cfg["tags"].get("aliases") or {}):   # 后面的盖过前面的
        for a, target in table.items():
            if clean(target):
                merged[alias_key(a)] = clean(target)
                fixed.add(alias_key(a))
    return merged, fixed


def _walk_md(lib: Path, sort: bool = True) -> list[tuple[str, str, os.stat_result]]:
    """raw_mds/ 下全部 .md：(相对路径, 路径, 文件信息)，按路径排好。
    每次查询都要走一遍，所以用 os.scandir 自己走，不用 rglob 再逐个 relative_to、stat
    （T27 量过：5000 篇时，连同 norm_key 的缓存，热的头部索引从 0.18 秒降到 0.09 秒）。"""
    out: list[tuple[str, str, os.stat_result]] = []
    stack = [("", str(lib))]
    while stack:
        prefix, folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            rel = prefix + e.name
            try:
                if e.is_dir(follow_symlinks=False):           # 不跟着符号链接进目录，和 rglob 一样
                    stack.append((rel + "/", e.path))
                elif e.name.endswith(".md"):
                    out.append((rel, e.path, e.stat()))
            except OSError:
                continue
    if sort:
        out.sort(key=lambda x: x[0].split("/"))               # 和 sorted(rglob) 同一个顺序：按路径的各段比
    return out


def _file_sig(path: Path) -> tuple[int, int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


def _unchanged(files: dict[str, Any], walked: list[tuple[str, str, os.stat_result]]) -> bool:
    """走出来的文件和上一次记下的是不是一模一样（一个不多、一个不少，修改时间、大小、inode 都没变）。
    inode 是 T80 加的：同一秒里改了头部、大小又碰巧一样（把 external 改成 internal）时，前两样看不出来；
    文档都是“写临时文件再改名”换上去的，每次换 inode 都会变。旧缓存里没有这一项：第一次全部重读一遍。"""
    if len(walked) != len(files):
        return False
    for rel, _, st in walked:
        old = files.get(rel)
        if old is None or old["mtime_ns"] != st.st_mtime_ns or old["size"] != st.st_size or old.get("ino") != st.st_ino:
            return False
    return True


def load_index(cfg: Config, store: Any = None, fresh: bool = False) -> TagIndex:
    """标签索引：标签 → 次数、写法、所在文档。范围是 raw_mds/ 下已入库的文档（不含清单和网址文档，含备忘）。
    顺带记下每篇文档的头部字段（index.heads，含清单和网址文档），见 head_index。
    带缓存 .kb/tags.json：文件的修改时间和大小没变就不重新读。缓存是派生数据，读不了就重建，不进备份。
    store=None 时只用配置和内置的别名表（镜像客户端、单元测试）。fresh=True 不用进程里的短时缓存（入库时用）。"""
    from .pipeline import read_frontmatter
    from .search import FRESH_KEYS
    mem_key = str(cfg.root)
    if MEMORY_TTL and not fresh and mem_key in _memory and time.time() - _memory[mem_key][0] < MEMORY_TTL:
        return _memory[mem_key][1]
    lib = cfg.path("library")
    heads = cfg.mirror_heads if cfg.mirror else None      # 镜像：标签、星标数这些不在文档里，在 mirror.json 里（T37）
    last = _loaded.get(mem_key)
    if last is not None and (heads is not None or last["cache"] is None or last["cache"] != _cache_sig(cfg)):
        last = None                                       # 缓存文件被别的进程换过（或者写不了）：照老办法从头来。镜像不走近路
    walked = None
    if last is not None:
        walked = _walk_md(lib, sort=False)                # 只是比一遍，不用排序
        if _unchanged(last["files"], walked):
            inputs = _index_inputs(cfg, store)
            if inputs == last["inputs"]:
                _memory[mem_key] = (time.time(), last["index"])
                return last["index"]
            return _finish(cfg, mem_key, last["files"], inputs, last["cache"])
        walked.sort(key=lambda x: x[0].split("/"))
    if last is not None:
        files = last["files"]                             # 就是缓存里的那一份，不用再读一遍
    else:
        files = _read_cache(cfg)
    now: dict[str, dict[str, Any]] = {}
    changed: list[str] = []
    for rel, p, st in walked if walked is not None else _walk_md(lib):
        old = files.get(rel)
        over = (heads.get(rel) or {}) if heads is not None else None
        ov = "" if over is None else hashlib.sha1(json.dumps(over, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
        if isinstance(old, dict) and old.get("mtime_ns") == st.st_mtime_ns and old.get("size") == st.st_size \
                and old.get("ino") == st.st_ino and "tagged" in old and old.get("ov", "") == ov:
            now[rel] = old
            continue
        bad = False
        try:
            meta = read_frontmatter(Path(p))[0]
        except (OSError, UnicodeDecodeError):
            # 读不了的（不是 UTF-8、没有权限）也记一项，只是不算有标签（T84）。以前直接跳过：篇数永远对不上，
            # “和上次一模一样”那条快路径从此失效，每次都重建整份索引。
            meta, bad = {}, True
        if over is not None:                                  # 文档里旧版本留下的不算
            meta = {**{k: v for k, v in meta.items() if k not in FRESH_KEYS}, **{k: over[k] for k in FRESH_KEYS if k in over}}
        changed.append(rel)
        now[rel] = {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "ino": st.st_ino, **({"ov": ov} if ov else {}), "id": str(meta.get("id") or ""),
                    "title": str(meta.get("title") or ""), "category": str(meta.get("category") or rel.split("/", 1)[0]),
                    # 头部没写 privacy 的（手放进来的文件）：放在“仅本地”分类的目录里就按私密算（T91）
                    "privacy": str(meta.get("privacy") or ("local" if cfg.local_only(rel.split("/", 1)[0]) else "external")),
                    "tags": [str(t) for t in meta.get("tags") or [] if str(t).strip()] if isinstance(meta.get("tags"), list) else [],
                    "tags_by": str(meta.get("tags_by") or ""), "tags_at": str(meta.get("tags_at") or ""),
                    "tagged": not bad and rel.split("/", 1)[0] not in SKIP_DIRS, "stars": _int_or_none(meta.get("stars")),
                    "archived": meta.get("archived") is True, "stale": meta.get("stale") is True,
                    **{k: str(meta.get(k) or "") for k in HEAD_TEXT}}
    gone = [rel for rel in files if rel not in now] if len(now) != len(files) or changed else []
    wrote = True
    if changed or gone:
        try:
            _write_cache(cfg, now, changed, gone, had_base=bool(files))
        except OSError:
            wrote = False                                     # 只读的目录（镜像客户端）：不缓存也能用
    # 记下这一份对应的是哪份缓存。镜像不记（它的头部还要看 mirror.json），写不了缓存的也不记
    sig = _cache_sig(cfg) if wrote and heads is None else None
    inputs = _index_inputs(cfg, store)
    if last is not None and sig is not None and len(changed) + len(gone) <= JOURNAL_STEP and inputs == last["inputs"]:
        return _finish(cfg, mem_key, now, inputs, sig, last["index"], {*changed, *gone})     # 只重算变了的那几篇
    return _finish(cfg, mem_key, now, inputs, sig)


def _index_inputs(cfg: Config, store: Any) -> tuple[dict[str, str], set[str], set[frozenset[str]], frozenset[str]]:
    """除了文档头部以外，标签索引还取决于的东西：别名表、其中用户定的键、“不是重复”的对、区分大小写的写法。"""
    aliases, fixed = _alias_tables(cfg, store)
    exact = case_sensitive(cfg)
    pairs: set[frozenset[str]] = set()
    if store is not None:
        try:
            for pair in json.loads(store.meta_get("tags_not_dup") or "[]"):
                if isinstance(pair, list) and len(pair) == 2:
                    pairs.add(frozenset(x if _is_exact(str(x)) else norm_key(x, exact) for x in pair))   # 存的是键；(ReAct) 再算一遍就成了 react
        except (ValueError, TypeError):
            pass
    return aliases, fixed, pairs, exact


def _doc_tags(f: dict[str, Any]) -> DocTags:
    return DocTags(str(f["id"]), str(f["title"]), str(f["category"]), str(f["privacy"]), list(f["tags"]),
                   str(f.get("tags_by") or ""), str(f.get("tags_at") or ""), int(f.get("mtime_ns") or 0),
                   str(f.get("captured_at") or ""))


def _finish(cfg: Config, mem_key: str, now: dict[str, dict[str, Any]], inputs: tuple, sig: Any,
            base: TagIndex | None = None, touched: set[str] | None = None) -> TagIndex:
    """base、touched 给了：从上一份索引改出来（只有 touched 这几篇不一样），不从头数。"""
    aliases, fixed, pairs, exact = inputs
    docs = {}
    for rel, f in now.items():
        if not f.get("tagged"):
            continue
        if base is not None and rel not in touched and rel in base.docs:
            docs[rel] = base.docs[rel]
            continue
        try:
            docs[rel] = _doc_tags(f)
        except (KeyError, TypeError, ValueError):
            continue
    index = base.updated(docs, touched) if base is not None else TagIndex(docs, aliases, pairs, exact)
    index.heads = now
    index.fixed = fixed
    _memory[mem_key] = (time.time(), index)
    if sig is None:
        _loaded.pop(mem_key, None)
    else:
        _loaded[mem_key] = {"cache": sig, "files": now, "index": index, "inputs": inputs}
    return index


def _is_exact(key: str) -> bool:
    """这个键是不是区分大小写的写法的键（见 norm_key）。"""
    return key.startswith("(")


def _int_or_none(v: Any) -> int | None:
    try:
        return None if v in (None, "") or isinstance(v, bool) else int(v)
    except (TypeError, ValueError):
        return None


def head_index(cfg: Config, store: Any = None, fresh: bool = False) -> dict[str, dict[str, Any]]:
    """文档 ID → 头部字段（标题、分类、类型、来源网址、日期、标签、仓库信息……），外加 path（相对 raw_mds/ 的路径）。
    范围是 raw_mds/ 下全部文档，含清单和网址文档（它们的 tagged 为假）。只读，和标签索引共用一份缓存。
    排行、网址逐条查找、相关、回顾都读它，不各自扫目录。"""
    return by_id(load_index(cfg, store, fresh))


def by_id(index: TagIndex) -> dict[str, dict[str, Any]]:
    """head_index 的那张表。同一份索引只拼一次（T68）；拿到的人只读不改。"""
    if index.by_id is None:
        index.by_id = {str(h["id"]): {**h, "path": rel} for rel, h in index.heads.items() if h.get("id")}
    return index.by_id


def private_ids(cfg: Config, store: Any = None) -> set[str]:
    """私密文档的 ID：头部或状态库任何一边写着私密的都算（和 private_doc 一个意思，成批筛的时候用这个）。"""
    out: set[str] = set()
    try:
        out = {str(h["id"]) for h in load_index(cfg, store).heads.values() if h.get("privacy") == "local" and h.get("id")}
    except Exception:                          # 索引读不了：只凭状态库
        pass
    if store is not None:
        out |= store.private_ids()
    return out


def private_doc(cfg: Config, store: Any = None, *, row: Any = None, head: dict[str, Any] | None = None,
                rel: str | None = None, heads: dict[str, dict[str, Any]] | None = None) -> bool:
    """这篇文档算不算私密。全库只有这一处判断（T80）：文档头部和状态库任何一边写着私密，就是私密。
    两边会不一样：手改了头部、恢复了旧备份、处理到一半断了。以前各处只看其中一边，另一边的“私密”就漏了。
    row 是状态库的一行，head 是头部字段，rel 是相对 raw_mds/ 的路径；给了哪个用哪个，缺的那一边这里去找。
    heads 是 head_index 的结果，循环里传进来省得每篇都取一次。"""
    if row is not None and row["privacy"] == "local":
        return True
    if head is not None and head.get("privacy") == "local":
        return True
    if head is None and (row is not None or rel is not None):
        try:
            if rel is not None:
                head = load_index(cfg, store).heads.get(rel)
            elif row["doc_path"] and row["status"] in ("archived", "gone"):
                head = (heads if heads is not None else head_index(cfg, store)).get(str(row["id"]))
        except Exception:                      # 索引读不了：只凭状态库
            head = None
        if head and head.get("privacy") == "local":
            return True
    if row is None and store is not None and head and head.get("id"):
        got = store.get(str(head["id"]))
        return bool(got and got["privacy"] == "local")
    return False


def stop_words(cfg: Config) -> set[str]:
    return {alias_key(w) for w in [*STOP, *(cfg["tags"].get("stop") or []), *cfg.categories]}


def normalize(cfg: Config, index: TagIndex, raw: Any, *, from_model: bool) -> list[str]:
    """把一批标签整理成库里的规范写法。from_model：是模型给的（多做停用词和个数限制，超长的丢弃而不是截断）。"""
    out: list[str] = []
    seen: set[str] = set()
    stop = stop_words(cfg) if from_model else set()
    for item in raw if isinstance(raw, (list, tuple)) else []:
        if isinstance(item, (dict, list, tuple)) or item is None:
            continue
        tag = clean(item)
        if not tag:
            continue
        if len(tag) > MAX_LEN:
            if from_model:
                continue
            tag = tag[:MAX_LEN].strip()
        ak = alias_key(tag)
        if ak in stop:
            continue
        target = index.aliases.get(ak)
        if tag in index.exact:
            pass                                              # 区分大小写的写法：原样，不查别名表（ReAct 不能变成 React）
        elif target and ak in index.fixed:
            tag = target                                      # 用户在 kb.toml 里写的、合并时记下的：以它为准
        else:
            if target:
                tag = target                                  # 内置表
                again = alias_key(tag)
                if again in index.fixed:                      # 内置表指向的写法又被用户合并到了别处
                    tag = index.aliases[again]
            hit = index.tags.get(index.key(tag))
            if hit:
                tag = hit.name                                # 库里已经定下来的写法优先于这次的写法
        k = index.key(tag)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(tag)
    return out[:MODEL_MAX] if from_model else out


def combine(*groups: list[str], limit: int = TOTAL_MAX, exact: frozenset[str] = EXACT) -> list[str]:
    """几批标签按先后合起来，按 norm_key 去重，保留先出现的。exact：区分大小写的写法（index.exact）。"""
    out: list[str] = []
    seen: set[str] = set()
    for t in (t for g in groups for t in g):
        k = norm_key(t, exact)
        if k and k not in seen:
            seen.add(k)
            out.append(t)
    return out[:limit]


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _appears(name: str, hay: str) -> bool:
    if not name:
        return False
    if name.isascii():                                        # go 不能命中 google
        return re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", hay) is not None
    return name in hay


def _exact_re(name: str) -> str:
    return r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])" if name.isascii() else re.escape(name)


def _mask(text: str, words: frozenset[str]) -> str:
    """把区分大小写的写法原样出现的地方换成空格：讲 Agent 的文章里的 ReAct 不该让 React 算作命中。"""
    for w in sorted(words, key=len, reverse=True):
        text = re.sub(_exact_re(w), " ", text)
    return text


def candidates(cfg: Config, index: TagIndex, text: str, title: str, *, category: str | None = None,
               external: bool, limit: int = 40, hidden: Any = ()) -> list[tuple[str, int]]:
    """库里已有的、和这篇文档最接近的标签：[(写法, 用过几次)]，交给模型优先复用。
    常用词（TagIndex.common）只在和这篇对得上时给：标题或正文里出现了，或者中文字面重合过半；不拿来补名额。
    区分大小写的写法按原样在标题和正文里找。
    external：这次分析用的是外部模型，只取非私密文档的标签（标签名本身可能泄露私密内容），常用词也只数非私密的。"""
    idx = index.public(hidden) if external else index       # hidden：状态库里标着私密的 ID（T84）
    if not idx.tags:
        return []
    raw = unicodedata.normalize("NFKC", f"{title}\n{text}")
    raw_title = unicodedata.normalize("NFKC", title)
    hay = _mask(raw, idx.exact).lower()
    hay_title = _mask(raw_title, idx.exact).lower()
    grams = _bigrams(_norm_key(hay))
    common = idx.common()
    top = max(t.count for t in idx.tags.values())
    rows = []
    for key, t in idx.tags.items():
        if _is_exact(key):
            hit = re.search(_exact_re(t.name), raw) is not None
            title_hit = re.search(_exact_re(t.name), raw_title) is not None
        else:
            names = idx.names_for(key)
            hit = any(_appears(n, hay) for n in names)
            title_hit = any(_appears(n, hay_title) for n in names)
        gram = 0.0
        if not hit and len(key) >= 3 and not key.isascii():   # 纯英文的词有词边界，只认整词命中：go 不该靠“go”这两个字母贴上 google
            mine = _bigrams(key)
            gram = len(mine & grams) / len(mine)
            gram = gram if gram >= 0.5 else 0.0
        related = hit or gram >= 0.5
        if key in common and not related:
            continue                                          # “性能优化”不该出现在每一篇的提示里
        use = math.log(1 + t.count) / math.log(1 + top)
        cat = t.categories.get(category, 0) / t.count if category else 0.0
        score = 3 * hit + 1.5 * title_hit + 2 * gram + use + 0.5 * cat
        rows.append((score, t, related))
    order = lambda r: (-r[0], -r[1].count, r[1].name)        # noqa: E731
    if len(rows) <= limit:
        return [(r[1].name, r[1].count) for r in sorted(rows, key=order)]
    related = sorted((r for r in rows if r[2]), key=order)[:min(30, limit)]
    chosen = {r[1].key for r in related}
    rest = sorted((r for r in rows if r[1].key not in chosen and r[1].key not in common),
                  key=lambda r: (-r[1].count, r[1].name))[:limit - len(related)]
    return [(r[1].name, r[1].count) for r in sorted([*related, *rest], key=order)]


def examples(cfg: Config, index: TagIndex, *, external: bool, limit: int = 5, hidden: Any = ()) -> list[tuple[str, list[str]]]:
    """用户亲手改过标签的文档，最近改的在前：[(标题, 标签)]。让模型学这个用户的粒度和用词；不是硬约束。"""
    docs = [d for d in index.docs.values() if d.tags_by == "user" and d.tags and not (external and (d.privacy == "local" or d.id in hidden))]
    docs.sort(key=lambda d: (d.tags_at, d.mtime_ns), reverse=True)
    return [(d.title[:40], d.tags[:MODEL_MAX]) for d in docs[:limit]]


def prompt_sections(cfg: Config, index: TagIndex, text: str, title: str, *, category: str | None, external: bool,
                    hidden: Any = ()) -> str:
    """分析提示里的【已有标签】和【标签示例】两节。都可能没有。"""
    out = ""
    cands = candidates(cfg, index, text, title, category=category, external=external, hidden=hidden,
                       limit=int(cfg["tags"].get("max_candidates") or 40))
    if cands:
        out += "【已有标签】\n" + "、".join(n for n, _ in cands) + "\n\n"     # 不带次数：次数只会让模型偏向用得多的词
    ex = examples(cfg, index, external=external, hidden=hidden)
    if ex:
        out += "【标签示例】\n" + "\n".join(f"《{t}》→ {'、'.join(tags)}" for t, tags in ex) + "\n\n"
    return out


def check_alias_config(table: Any) -> dict[str, str]:
    """检查 kb.toml 的 [tags.aliases]：别名指向的写法自己又是别名时走到头；成环就报错。返回走到头之后的表。"""
    from .search import KBError
    if not isinstance(table, dict):
        raise KBError("kb.toml 的 [tags.aliases] 要写成 \"别名\" = \"规范写法\" 的表")
    keyed = {alias_key(a): str(t) for a, t in table.items()}
    out = {}
    for a in keyed:
        path, cur = [a], keyed[a]
        while alias_key(cur) in keyed and alias_key(cur) != path[-1]:
            nxt = alias_key(cur)
            if nxt in path:
                loop = path[path.index(nxt):]
                raise KBError("kb.toml 的 [tags.aliases] 里有一个环：" + " → ".join([*loop, nxt]) + "。改掉其中一项")
            path.append(nxt)
            cur = keyed[nxt]
        out[a] = cur
    return out


# ---------------------------------------------------------------- 体检（04 的 6.7）

CONFIDENCE = {"sure": "确定", "likely": "疑似", "unlikely": "可能不是重复"}
SAME_TARGET = "别名表里指向同一个标签"
RULE_NAMES = {"R1": "写法不同", "R2": "别名", "R3": "单复数", "R4": "字面很接近", "R5": "首字母缩写", "R6": "数字缩略"}
SINGLETON_DAYS = 30
CHECK_EVERY_DAYS = 30


def _distance(a: str, b: str, limit: int) -> int:
    """Damerau-Levenshtein 距离（相邻两个字符对调算一步）。超过 limit 就不再细算，返回 limit + 1。"""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def _digit_diff(a: str, b: str) -> bool:
    """两个键不同的地方是否涉及数字：python2 / python3 是两样东西。"""
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    j = 0
    while j < min(len(a), len(b)) - i and a[len(a) - 1 - j] == b[len(b) - 1 - j]:
        j += 1
    return any(c.isdigit() for c in a[i:len(a) - j] + b[i:len(b) - j])


def _initials(name: str) -> str:
    words = [w for w in re.split(r"[\s\-_/]+|(?<=[a-z])(?=[A-Z])", unicodedata.normalize("NFKC", name)) if w]
    return "".join(w[0] for w in words).lower() if len(words) >= 2 and all(w[0].isascii() and w[0].isalpha() for w in words) else ""


def _edit_limit(a: str, b: str) -> int:
    short = min(len(a), len(b))
    if not (a.isascii() and b.isascii()):
        return 1 if short >= 3 else 0
    return 1 if 5 <= short <= 8 else 2 if short >= 9 else 0


def _deletions(s: str, n: int) -> set[str]:
    """删掉最多 n 个字符能得到的所有写法（含 s 自己）。"""
    out, edge = {s}, {s}
    for _ in range(n):
        edge = {w[:i] + w[i + 1:] for w in edge for i in range(len(w))}
        out |= edge
    return out


def _near_pairs(keys: list[str]) -> list[tuple[str, str]]:
    """R4 要细比的键对：首字符相同、长度最多差 2，并且各删掉几个字符后能变成一样（T52）。
    编辑距离不超过 k 的两个词，各删掉最多 k 个字符一定能变成一样（替换、对调各删一个），所以不会漏；
    以前是同一个桶（首字符、长度）里两两都比，几千个标签要好几秒。
    返回的顺序和以前两两比时一样（按桶、长度差、在桶里的位置），体检结果的顺序因此不变。"""
    buckets: dict[tuple[str, int], list[str]] = {}
    for k in keys:
        buckets.setdefault((k[0], len(k)), []).append(k)
    order = {b: i for i, b in enumerate(buckets)}
    pos = {k: i for ks in buckets.values() for i, k in enumerate(ks)}
    by_form: dict[tuple[str, str], list[str]] = {}
    for k in keys:
        depth = 2 if k.isascii() and len(k) >= 9 else 1                       # _edit_limit 对这个键最多给到几
        for w in _deletions(k, depth):
            by_form.setdefault((k[0], w), []).append(k)
    pairs: set[tuple[str, str]] = set()
    for group in by_form.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if abs(len(a) - len(b)) <= 2:
                    pairs.add((a, b) if (len(a), pos[a]) < (len(b), pos[b]) else (b, a))
    return sorted(pairs, key=lambda p: (order[(p[0][0], len(p[0]))], len(p[1]) - len(p[0]), pos[p[0]], pos[p[1]]))


def _prefer(index: TagIndex, entries: list[dict[str, Any]]) -> str:
    """建议留下谁：用户改过的文档里用得多的 → 使用次数多的 → 是别名表里的规范写法的 → 名字较长的。"""
    canon = set(index.aliases.values())
    return sorted(entries, key=lambda e: (-e["user"], -e["count"], e["name"] not in canon, -len(e["name"]), e["name"]))[0]["name"]


def check(cfg: Config, index: TagIndex, *, suggest: bool = True) -> dict[str, Any]:
    """标签体检：疑似重复的组，和只用过一次的标签。只读。
    suggest=False 时“只用过一次”的建议留空（只要数量、或者只给一页算的，T52），用 fill_suggest 补。"""
    tags = index.tags
    entry = lambda t: {"name": t.name, "count": t.count, "user": t.user}      # noqa: E731
    found: dict[frozenset[str], tuple[str, str]] = {}                          # {键 a, 键 b} → (规则, 依据)

    def hit(a: str, b: str, rule: str, reason: str) -> None:
        pair = frozenset((a, b))
        if a != b and a in tags and b in tags and pair not in index.not_dup and not (_is_exact(a) and _is_exact(b)):   # LoRA 和 LoRa 本来就是两个词
            if pair not in found or rule < found[pair][0]:                     # 编号小的规则先算数
                found[pair] = (rule, reason)

    dups: list[dict[str, Any]] = []
    for t in tags.values():                                                    # R1：同一个键下有几种写法
        if len(t.forms) > 1:
            forms = [{"name": f, "count": c[0], "user": c[1]} for f, c in t.forms.items()]
            forms.sort(key=lambda e: (-e["count"], e["name"]))
            same_case = len({f.strip().lower() for f in t.forms}) == 1
            dups.append({"tags": forms, "suggest": _prefer(index, forms), "rule": "R1", "confidence": "sure",
                         "reason": "只差空白" if len({f.strip() for f in t.forms}) == 1 else
                                   "只差大小写" if same_case else "只差空白或标点"})
    target_of: dict[str, str] = {}                                             # R2：别名表
    for t in tags.values():
        for form in t.forms or {t.name: [0, 0]}:
            to = None if _is_exact(t.key) else index.aliases.get(alias_key(form))
            if to and index.key(to) != t.key:
                target_of[t.key] = index.key(to)
    by_target: dict[str, list[str]] = {}
    for k, to in target_of.items():
        hit(k, to, "R2", f"别名表里 {tags[k].name} 指向 {tags[to].name if to in tags else to}")
        by_target.setdefault(to, []).append(k)
    for to, ks in by_target.items():
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                hit(a, b, "R2", SAME_TARGET)
    numeronym: dict[tuple[str, str, int], list[str]] = {}
    for k in tags:
        if k.isascii() and len(k) >= 3:                                        # R3：单复数
            hit(k, k + "s", "R3", "像是单数和复数")
            hit(k, k + "es", "R3", "像是单数和复数")
        if k.isascii() and k.isalpha() and len(k) >= 4:
            numeronym.setdefault((k[0], k[-1], len(k) - 2), []).append(k)
    for k, t in tags.items():
        ini = _initials(t.name)                                                # R5：首字母缩写
        if 2 <= len(ini) <= 6 and ini != k:
            hit(ini, k, "R5", f"{tags[ini].name if ini in tags else ini} 像是 {t.name} 的首字母缩写")
        m = re.fullmatch(r"([a-z])(\d{1,2})([a-z])", k)                        # R6：k8s、i18n
        for full in numeronym.get((m.group(1), m.group(3), int(m.group(2))), []) if m else []:
            hit(k, full, "R6", f"{t.name} 像是 {tags[full].name} 的缩略写法")
    for a, b in _near_pairs([k for k in tags if len(k) >= 3]):                 # R4：首字符相同、长度最多差 2
        limit = _edit_limit(a, b)
        if limit and not _digit_diff(a, b) and _distance(a, b, limit) <= limit:
            hit(a, b, "R4", "字面很接近")
    together: dict[frozenset[str], int] = {}
    if found:
        wanted = {k for pair in found for k in pair}
        for d in index.docs.values():
            ks = sorted({index.key(t) for t in d.tags} & wanted)
            for i, a in enumerate(ks):
                for b in ks[i + 1:]:
                    together[frozenset((a, b))] = together.get(frozenset((a, b)), 0) + 1
    for pair, (rule, reason) in found.items():
        pair_tags = sorted((entry(tags[k]) for k in pair), key=lambda e: (-e["count"], e["name"]))
        # 两个都指向库里还没有的第三个写法：并到哪个都不对（k8s 并进 kube 反而把别名表带偏），只提醒，不进一键合并（T98）
        conf = "sure" if rule == "R2" and reason != SAME_TARGET else "likely"
        n = together.get(pair, 0)
        if n >= 2:                                                             # 有人有意区分它们
            conf, reason = "unlikely", f"同时出现在 {n} 篇文档上"
        dups.append({"tags": pair_tags, "suggest": _prefer(index, pair_tags), "rule": rule, "confidence": conf, "reason": reason})
    order = {"sure": 0, "likely": 1, "unlikely": 2}
    dups.sort(key=lambda d: (order[d["confidence"]], -sum(e["count"] for e in d["tags"]), d["tags"][0]["name"]))

    by_id = {d.id: d for d in index.docs.values()}
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - SINGLETON_DAYS * 86400))
    singles = []
    for t in sorted(tags.values(), key=lambda t: t.name):
        d = by_id.get(t.docs[0]) if t.count == 1 and t.docs else None
        if d is None or d.tags_by == "user":
            continue
        when = d.captured or time.strftime("%Y-%m-%d", time.localtime(d.mtime_ns / 1e9))
        if when > cutoff:
            continue
        singles.append({"name": t.name, "id": d.id, "title": d.title, "suggest": ""})
    if suggest:
        fill_suggest(index, singles)
    return {"duplicates": dups, "singletons": singles}


def fill_suggest(index: TagIndex, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给“只用过一次”的这几行填上建议并入的标签：两字片段一半以上相同的里面，用得最多的；没有就是空。
    T52：用过不止一次的标签先按片段建反查表，只从最少见的几个片段里找候选，不再和每个标签都比；
    后台只给这一页算，每月体检不算。"""
    tags = index.tags
    grams = {k: _bigrams(k) for k, o in tags.items() if o.count > 1}
    holders: dict[str, list[str]] = {}                                         # 两字片段 → 用过不止一次、含这个片段的标签
    for k, gs in grams.items():
        for g in gs:
            holders.setdefault(g, []).append(k)
    for row in rows:
        key = index.key(row["name"])
        mine = _bigrams(key)
        near = ""
        # 短的英文标签（Go、CI、RAG）只有一两个片段，含它的常用标签都“一半以上相同”：Go → Django。不给建议（T98）
        if mine and not (key.isascii() and len(key) < 5):
            need = (len(mine) + 1) // 2                                        # 至少要有这么多个相同
            rare = sorted(mine, key=lambda g: len(holders.get(g, ())))[:len(mine) - need + 1]   # 够格的一定含其中一个
            seen = {k for g in rare for k in holders.get(g, ())}
            close = [tags[k] for k in seen if k != key and len(mine & grams[k]) / len(mine) >= 0.5
                     and 2 * len(mine & grams[k]) / (len(mine) + len(grams[k])) >= 0.5]       # 对方也得有一半像我
            near = min(close, key=lambda o: (-o.count, o.name)).name if close else ""
        row["suggest"] = near
    return rows


def format_check(res: dict[str, Any]) -> str:
    out = []
    dups, singles = res["duplicates"], res["singletons"]
    if not dups and not singles:
        return "没有发现疑似重复的标签，也没有入库超过 30 天、只用过一次的标签。"
    if dups:
        out.append(f"疑似重复（{len(dups)} 组）")
        for i, d in enumerate(dups, start=1):
            names = [e for e in d["tags"] if e["name"] != d["suggest"]]
            keep = next(e for e in d["tags"] if e["name"] == d["suggest"])
            if d["confidence"] == "unlikely":
                out.append(f"  {i}. [可能不是重复] " + " / ".join(f"{e['name']} ({e['count']})" for e in d["tags"]) + f"      {d['reason']}")
                continue
            left = "、".join(f"{e['name']} ({e['count']})" for e in names)
            cmd = "kb tags merge " + " ".join(json.dumps(e["name"], ensure_ascii=False) for e in names) \
                  + " --to " + json.dumps(keep["name"], ensure_ascii=False)
            out.append(f"  {i}. [{CONFIDENCE[d['confidence']]}·{RULE_NAMES[d['rule']]}] {left} ← {keep['name']} ({keep['count']})      {cmd}")
    if singles:
        out.append(f"只用过一次（{len(singles)} 个，入库超过 {SINGLETON_DAYS} 天）")
        for s_ in singles:
            out.append(f"  {s_['name']} (1)：《{s_['title']}》" + (f"  最接近：{s_['suggest']}" if s_["suggest"] else ""))
    return "\n".join(out)


def listing(cfg: Config, index: TagIndex, *, q: str = "", category: str = "", sort: str = "count", limit: int = 200,
            offset: int = 0) -> dict[str, Any]:
    """GET /v1/tags 和 kb tags list 的结果：{total, tags: [{name, count}]}。offset 给后台分页用（T49）。"""
    from .search import KBError
    if category and category not in cfg.categories and category not in index_categories(index):
        raise KBError(f"没有分类 '{category}'")
    word = alias_key(q)
    rows = []
    for t in index.tags.values():
        n = t.categories.get(category, 0) if category else t.count
        if n and (not word or word in alias_key(t.name)):
            rows.append({"name": t.name, "count": n})
    rows.sort(key=(lambda r: alias_key(r["name"])) if sort == "name" else (lambda r: (-r["count"], alias_key(r["name"]))))
    start = max(0, int(offset))
    return {"total": len(rows), "tags": rows[start:start + max(1, min(int(limit), 1000))]}


def index_categories(index: TagIndex) -> set[str]:
    return {d.category for d in index.docs.values()}


def monthly_check(cfg: Config, store: Any, force: bool = False) -> dict[str, Any] | None:
    """距上次体检满 30 天就跑一次，只记两类问题的数量。没到时间返回 None。"""
    try:
        last = float(store.meta_get("tags_checked_at") or 0)
    except ValueError:
        last = 0.0
    if not force and time.time() - last < CHECK_EVERY_DAYS * 86400:
        return None
    return record_check(store, check(cfg, load_index(cfg, store, fresh=True), suggest=False))   # 只记数量，不用算建议


def record_check(store: Any, res: dict[str, Any]) -> dict[str, Any]:
    """记下这次体检的时间和两类问题的数量：kb doctor、后台概览和侧栏的数字用它。
    只记看过整个库的体检（kb tags check、每月体检、能看私密文档的令牌在后台读的，T47）。"""
    summary = {"duplicates": len(res["duplicates"]), "singletons": len(res["singletons"]), "at": time.time()}
    store.meta_set("tags_checked_at", str(summary["at"]))
    store.meta_set("tags_check", json.dumps(summary))
    return summary


def last_check(store: Any) -> dict[str, Any] | None:
    try:
        v = json.loads(store.meta_get("tags_check") or "null")
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


# ---------------------------------------------------------------- 合并、别名（04 的 6.5）

def recorded_aliases(store: Any) -> dict[str, str]:
    """合并时记下的别名（状态库 meta.tag_aliases）。"""
    try:
        v = json.loads(store.meta_get("tag_aliases") or "{}")
    except ValueError:
        return {}
    return {str(a): str(t) for a, t in v.items()} if isinstance(v, dict) else {}


def _record(cfg: Config, store: Any, sources: list[str], target: str) -> int:
    """把 来源 → target 记进别名表，不留链。返回新记或改了几条。"""
    table = recorded_aliases(store)
    before = dict(table)
    exact = case_sensitive(cfg)
    tk = alias_key(target)
    src_keys = {norm_key(s, exact) for s in sources}
    for a, to in list(table.items()):
        if norm_key(to, exact) in src_keys and a != tk:          # 原来指向某个来源的，改成指向新目标
            table[a] = target
    for s in sources:
        if alias_key(s) != tk and clean(s) not in exact:         # 区分大小写的写法不进别名表：记下 react 会把 React 也改走
            table[alias_key(s)] = target
    if target not in exact:
        table.pop(tk, None)                                      # 目标自己不能再是别人的别名
    other = {**BUILTIN_ALIASES, **{alias_key(a): str(t) for a, t in (cfg["tags"].get("aliases") or {}).items()}}.get(tk)
    if other and target not in exact and norm_key(other, exact) != norm_key(target, exact):
        table[tk] = target                                       # 内置表把目标指到了别处：记一条指向自己的，盖过它
    store.meta_set("tag_aliases", json.dumps(table, ensure_ascii=False, sort_keys=True))
    _memory.clear()
    _loaded.clear()
    return sum(1 for a, to in table.items() if before.get(a) != to)


def _config_conflict(cfg: Config, sources: list[str], target: str) -> str:
    """kb.toml 的 [tags.aliases] 优先级最高：它和这次合并相反时提醒一句。"""
    conf = {alias_key(a): str(t) for a, t in (cfg["tags"].get("aliases") or {}).items()}
    exact = case_sensitive(cfg)
    bad = [f'"{a}" = "{conf[alias_key(a)]}"' for a in [*sources, target]
           if a not in exact and alias_key(a) in conf and norm_key(conf[alias_key(a)], exact) != norm_key(target, exact)]
    return f"注意：kb.toml 的 [tags.aliases] 里有 {'、'.join(bad)}，以后入库仍按它来；要改请改 kb.toml。" if bad else ""


def _skip_private(store: Any, private: bool) -> Any:
    """合并、去掉标签时：调用方没有私密权限（private=False）的话，私密文档当作不存在，不看也不改（T84）。
    返回一个判断函数：给文档头部，说这篇要不要跳过。"""
    if private:
        return lambda meta: False
    hidden = store.private_ids() if store is not None else set()
    return lambda meta: meta.get("privacy") == "local" or str(meta.get("id") or "") in hidden


def merge(cfg: Config, store: Any, sources: list[str], target: str, *, alias: bool = True, dry_run: bool = False,
          private: bool = True) -> dict[str, Any]:
    """把 sources 里的标签在所有文档上换成 target，并记进别名表。调用方负责拿写入锁、安排同步。"""
    from .pipeline import read_frontmatter, update_frontmatter
    from .search import KBError
    target = clean(target)[:MAX_LEN].strip()
    sources = [x for x in dict.fromkeys(clean(s) for s in sources or [] if not isinstance(s, (dict, list))) if x]
    if not sources:
        raise KBError("from 不能为空：要给出被合并的标签")
    if not target:
        raise KBError("to 不能为空：要给出留下的标签")
    if target in sources:
        raise KBError("不能把标签合并到它自己（to 不能出现在 from 里）")
    exact = case_sensitive(cfg)
    keys = {norm_key(s, exact) for s in sources}
    lib, review = cfg.path("library"), cfg.path("review")
    plan: list[tuple[Path, dict[str, Any], bool]] = []
    seen_keys: set[str] = set()
    skip = _skip_private(store, private)

    def swap(tags: Any) -> list[str] | None:
        if not isinstance(tags, list):
            return None
        out: list[str] = []
        pos: dict[str, int] = {}
        for t in (str(t) for t in tags):
            k = norm_key(t, exact)
            if k in keys:
                seen_keys.add(k)
                t = target
            k = norm_key(t, exact)
            if k in pos:
                if t == target:
                    out[pos[k]] = target                         # 重复的留先出现的位置，写法用目标的
                continue
            pos[k] = len(out)
            out.append(t)
        return out if out != tags else None

    for base in (lib, review):
        for p in sorted(base.rglob("*.md")) if base.is_dir() else []:
            rel = p.relative_to(base).as_posix()
            if base == lib and rel.split("/", 1)[0] in SKIP_DIRS:
                continue
            try:
                meta = read_frontmatter(p)[0]
            except (OSError, UnicodeDecodeError):
                continue
            if skip(meta):
                continue
            changes = {f: new for f in ("tags", "user_tags") if (new := swap(meta.get(f))) is not None}
            if changes:
                plan.append((p, changes, base == lib))
    merged = [s for s in sources if norm_key(s, exact) in seen_keys]
    if not merged:
        raise KBError("没有这些标签：" + "、".join(sources), 404)
    changed = touched = added = 0
    if dry_run:
        changed, touched = len(plan), sum(1 for x in plan if x[2])
    else:
        for p, changes, in_lib in plan:
            if update_frontmatter(p, changes):
                changed += 1
                touched += in_lib
        if alias:
            added = _record(cfg, store, sources, target)
        _memory.clear()
        _loaded.clear()
    msg = (f"会把 {len(merged)} 个标签合并到 {target}，要改 {changed} 篇（没有改动）" if dry_run
           else f"已把 {len(merged)} 个标签合并到 {target}，改了 {changed} 篇")
    warn = _config_conflict(cfg, sources, target) if alias and not dry_run else ""
    return {"to": target, "merged": merged, "changed": changed, "aliases_added": added, "touched": touched,
            "files": _plan_files(cfg, plan), "message": msg + (f"。{warn}" if warn else "")}


def _plan_files(cfg: Config, plan: list[tuple[Path, dict[str, Any], bool]]) -> list[str]:
    """这一次动到（或者会动到）哪些文档。网页分几次调接口时用它数“一共改了几篇”，同一篇不重复算（T66）。"""
    root = cfg.root
    return sorted(p.relative_to(root).as_posix() if p.is_relative_to(root) else p.as_posix() for p, _, _ in plan)


def remove(cfg: Config, store: Any, names: list[str], *, dry_run: bool = False, private: bool = True) -> dict[str, Any]:
    """把这些标签从所有文档上去掉（T42）：`tags`、`user_tags`，还有同名的 `collections`（清单的名字就是标签，
    留着的话重新入库又会加回来）。认法和合并一样，不查别名表。只改现有文档，不拦以后。调用方负责拿写入锁、安排同步。"""
    from .pipeline import read_frontmatter, update_frontmatter
    from .search import KBError
    names = [x for x in dict.fromkeys(clean(n) for n in names or [] if not isinstance(n, (dict, list))) if x]
    if not names:
        raise KBError("tags 不能为空：要给出去掉的标签")
    exact = case_sensitive(cfg)
    lib, review = cfg.path("library"), cfg.path("review")
    docs: list[tuple[Path, dict[str, Any], bool]] = []
    skip = _skip_private(store, private)
    for base in (lib, review):
        for p in sorted(base.rglob("*.md")) if base.is_dir() else []:
            if base == lib and p.relative_to(base).parts[0] in SKIP_DIRS:
                continue
            try:
                meta = read_frontmatter(p)[0]
            except (OSError, UnicodeDecodeError):
                continue
            if not skip(meta):
                docs.append((p, meta, base == lib))
    # 只认真的打在文档上的（tags、user_tags）；只在 collections 里的不算有这个标签
    used = {norm_key(str(t), exact) for _, meta, _ in docs for f in ("tags", "user_tags")
            if isinstance(meta.get(f), list) for t in meta[f]}
    removed = [n for n in names if norm_key(n, exact) in used]
    if not removed:
        raise KBError("没有这些标签：" + "、".join(names), 404)
    keys = {norm_key(n, exact) for n in removed}
    plan: list[tuple[Path, dict[str, Any], bool]] = []
    for p, meta, in_lib in docs:
        changes = {}
        for f in ("tags", "user_tags", "collections"):
            values = meta.get(f)
            if isinstance(values, list) and any(norm_key(str(v), exact) in keys for v in values):
                changes[f] = [str(v) for v in values if norm_key(str(v), exact) not in keys]
        if changes:
            plan.append((p, changes, in_lib))
    changed = touched = 0
    if dry_run:
        changed, touched = len(plan), sum(1 for x in plan if x[2])
    else:
        for p, changes, in_lib in plan:
            if update_frontmatter(p, changes):
                changed += 1
                touched += in_lib
        _memory.clear()
        _loaded.clear()
    what = "、".join(removed)
    msg = (f"会从 {changed} 篇文档上去掉标签 {what}（没有改动）" if dry_run
           else f"已从 {changed} 篇文档上去掉标签 {what}")
    return {"removed": removed, "changed": changed, "touched": touched, "files": _plan_files(cfg, plan), "message": msg}


def alias(cfg: Config, store: Any, alias: str, target: str) -> dict[str, Any]:      # noqa: A002
    """只记一条别名，不改现有文档。"""
    from .search import KBError
    a, t = clean(alias), clean(target)[:MAX_LEN].strip()
    if not a:
        raise KBError("alias 不能为空")
    if not t:
        raise KBError("tag 不能为空")
    if a == t:
        raise KBError("别名不能和标签相同")
    if a in case_sensitive(cfg):
        raise KBError(f"{a} 区分大小写，入库时不查别名表，不能给它记别名")
    _record(cfg, store, [a], t)
    warn = _config_conflict(cfg, [a], t)
    return {"alias": a, "tag": t, "message": f"已记下：以后入库的 {a} 都写成 {t}（现有文档没有改）" + (f"。{warn}" if warn else "")}


def unalias(cfg: Config, store: Any, alias: str) -> bool:      # noqa: A002
    """删一条合并时记下的别名。kb.toml 里写的和内置的删不了，返回 False。"""
    table = recorded_aliases(store)
    if alias_key(alias) not in table:
        return False
    del table[alias_key(alias)]
    store.meta_set("tag_aliases", json.dumps(table, ensure_ascii=False, sort_keys=True))
    _memory.clear()
    _loaded.clear()
    return True


def not_dup(cfg: Config, store: Any, a: str, b: str) -> dict[str, Any]:
    """记下“这两个标签不是重复”，以后的体检不再把它们列成一组。"""
    from .search import KBError
    a, b = clean(a), clean(b)
    if not a or not b:
        raise KBError("a 和 b 都要填")
    exact = case_sensitive(cfg)
    if norm_key(a, exact) == norm_key(b, exact):
        raise KBError("两个标签不能相同")
    try:
        pairs = json.loads(store.meta_get("tags_not_dup") or "[]")
    except ValueError:
        pairs = []
    pairs = [p for p in pairs if isinstance(p, list) and len(p) == 2] if isinstance(pairs, list) else []
    pair = sorted((norm_key(a, exact), norm_key(b, exact)))
    if pair not in pairs:
        pairs.append(pair)
        store.meta_set("tags_not_dup", json.dumps(pairs, ensure_ascii=False))
    _memory.clear()
    _loaded.clear()
    return {"message": f"已记下：{a} 和 {b} 不是重复"}


# ---------------------------------------------------------------- 分类建议队列（04 的 6.8）

CATEGORY_NAME = r"[a-z][a-z0-9_-]{1,30}"          # 和 PUT /v1/admin/settings 校验分类名用的是同一条
SUGGEST_MAX = 50
SUGGEST_EXAMPLES = 5
SUGGEST_REOPEN = 5                                 # 忽略之后又被建议了这么多次，才重新显示


def category_suggestion(cfg: Config, raw: Any, model_category: str = "") -> tuple[str, str] | None:
    """从分析结果里取出合规则的分类建议 (名字, 说明)。模型没给 suggest_category、却在 category 里填了表里没有的名字时，
    把那个名字当作建议。名字不合分类名规则、或和现有分类重名的，返回 None。"""
    name, desc = "", ""
    if isinstance(raw, dict):
        name, desc = str(raw.get("name") or ""), str(raw.get("description") or "")
    if not name.strip() and model_category.strip() != "_unsorted":
        name = model_category
    name = name.strip().lower()
    if not re.fullmatch(CATEGORY_NAME, name) or name in cfg.categories:
        return None
    return name, re.sub(r"\s+", " ", desc).strip()[:300]


def _parse_suggestions(raw: str | None) -> list[dict[str, Any]]:
    try:
        v = json.loads(raw or "[]")
    except ValueError:
        return []
    return [x for x in v if isinstance(x, dict) and x.get("name")] if isinstance(v, list) else []


def suggestions(store: Any) -> list[dict[str, Any]]:
    return _parse_suggestions(store.meta_get("category_suggestions"))


def _update_suggestions(store: Any, fn: Callable[[list[dict[str, Any]]], Any]) -> Any:
    """改建议队列：读、改、写在一个事务里（Store.meta_update，T55）。fn 就地改列表，返回值原样交回；
    fn 返回 False 表示没改，不写。"""
    out: list[Any] = []

    def step(raw: str | None) -> str | None:
        items = _parse_suggestions(raw)
        res = fn(items)
        out.append(res)
        return None if res is False else json.dumps(items, ensure_ascii=False)
    store.meta_update("category_suggestions", step)
    return out[0]


def suggest_category(cfg: Config, store: Any, doc_id: str, name: str, description: str = "") -> None:
    """记一次分类建议。调用方在写入锁里（入库流程本来就在锁里）。"""
    name = name.strip().lower()
    if not re.fullmatch(CATEGORY_NAME, name) or name in cfg.categories:
        return
    now = time.time()

    def add(items: list[dict[str, Any]]) -> None:
        hit = next((x for x in items if x["name"] == name), None)
        if hit is None:
            items.append({"name": name, "description": description, "count": 1, "ignored_count": 0, "first_at": now,
                          "last_at": now, "examples": [doc_id], "status": "open"})
            if len(items) > SUGGEST_MAX:
                items.remove(min(items, key=lambda x: x.get("last_at") or 0))
            return
        if doc_id not in (hit.get("examples") or []):         # 同一篇重新处理不重复计数
            hit["count"] = int(hit.get("count") or 0) + 1
        hit["last_at"] = now
        hit["examples"] = [*[e for e in hit.get("examples") or [] if e != doc_id], doc_id][-SUGGEST_EXAMPLES:]
        if description and not hit.get("description"):
            hit["description"] = description                  # 说明为空时补上；已有的不换
        if hit.get("status") == "ignored" and hit["count"] - int(hit.get("ignored_count") or 0) >= SUGGEST_REOPEN:
            hit["status"] = "open"
    _update_suggestions(store, add)


def open_suggestions(store: Any) -> int:
    return sum(1 for x in suggestions(store) if x.get("status") != "ignored")


def suggestion_act(store: Any, name: str, action: str) -> dict[str, Any]:
    """忽略或恢复一条建议。"""
    from .search import KBError
    if action not in ("ignore", "restore"):
        raise KBError("没有这个操作")

    def act(items: list[dict[str, Any]]) -> dict[str, Any]:
        hit = next((x for x in items if x["name"] == str(name).strip().lower()), None)
        if hit is None:
            raise KBError("没有这条建议", 404)
        if action == "ignore":
            hit["status"], hit["ignored_count"] = "ignored", int(hit.get("count") or 0)
        else:
            hit["status"] = "open"
        return {"name": hit["name"], "status": hit["status"], "message": "已忽略" if action == "ignore" else "已恢复"}
    return _update_suggestions(store, act)


def drop_adopted(cfg: Config, store: Any) -> int:
    """分类表里已经有了同名分类的建议（用户采纳了）：从队列里去掉。返回去掉了几条。"""
    def drop(items: list[dict[str, Any]]) -> Any:
        before = len(items)
        items[:] = [x for x in items if x["name"] not in cfg.categories]
        return before - len(items) or False
    return int(_update_suggestions(store, drop) or 0)
