"""读取 kb.toml。所有路径相对 kb.toml 所在目录。"""
from __future__ import annotations

import copy
import json
import os
import tomllib
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "paths": {"library": "raw_mds", "ready": "rag_ready_mds", "ready_private": "rag_ready_private", "review": "review",
              "sources": "sources", "versions": "versions", "state": ".kb/state.db"},
    "llm": {"external": {}, "local": {}, "daily_external_calls": 0},
    "tags": {"max_candidates": 40, "stop": [], "aliases": {}, "case_sensitive": []},
    "privacy": {"rules": [], "scan": True, "scan_rules": [], "vision": ""},
    "pipeline": {"min_quality": 3, "min_confidence": 0.6, "max_drop_ratio": 0.5, "min_chars": 200,
                 "analyze_chars": 12000, "max_vision_pages": 20, "fetch_timeout": 30, "stale_days": 365, "near_dup_distance": 4,
                 "injection_batches": 8},
    "refresh": {"older_than_days": 30, "limit": 50, "min_change_chars": 80},
    "backup": {"dir": "", "keep": 7, "every_days": 0, "warn_days": 30},
    "trash": {"keep_days": 30},
    "vault": {"web_unlock": False},
    "remind": {"webhook": "", "webhook_env": "", "content": "full", "title": "kb 提醒"},
    "fetch": {"min_interval": 1.0, "per_host": {"mp.weixin.qq.com": 5.0}, "proxies": [], "proxy_attempts": 3,
              "fallback": [], "user_agent": "", "max_mb": 30, "max_seconds": 120,
              "images": True, "image_max_mb": 5, "images_per_doc": 40},
    "github": {"api_base": "https://api.github.com", "token_env": "GITHUB_TOKEN"},
    "trust": {"web": "external", "html": "external", "pdf": "external", "image": "external",
              "docx": "own", "txt": "own", "md": "own", "repo": "external"},
    "qmd": {"collection": "tech-kb", "private_collection": "private-kb", "daemon": True, "daemon_port": 8182,
            "rerank": "auto", "rerank_max_seconds": 2.0, "deep_fallback": True, "deep_timeout": 90, "lex_daemon": False},
    "search": {"rescore": True, "own": 1.1, "title": 1.15, "deprecated": 0.5, "repo_archived": 0.7, "stale": 0.9,
               "link_dead": 0.9},
    "serve": {"host": "127.0.0.1", "port": 8765, "rate_per_minute": 240, "max_upload_mb": 30,
              "auto_sync_seconds": 60, "session_days": 30, "trust_proxy": False, "web": True,
              "keep_uploads_days": 7, "keep_logs_mb": 20, "cookie_secure": False,
              "request_timeout": 30, "max_connections": 128},
    "remote": {"url": "", "token_env": "KB_TOKEN", "timeout": 120},
    "git": {"remote": "", "branch": "main", "auto_push": True, "dir": ".kb/mirror", "exclude_categories": []},
    "mirror": {"url": "", "branch": "main", "dir": "mirror", "embed": True, "auto_pull_hours": 6},
    "categories": {},
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


class ConfigError(Exception):
    """kb.toml 读不了或写错了。命令行把它当普通的出错提示打印。"""


class Config:
    def __init__(self, path: Path) -> None:
        self.file = path.resolve()
        self.root = self.file.parent
        try:
            with open(self.file, "rb") as f:
                loaded = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:    # 新手第一步就是改 kb.toml：写错了说在哪一行，不给一屏栈
            raise ConfigError(f"{self.file} 的写法有错：{e}。改好再运行") from None
        except UnicodeDecodeError:              # 用记事本存成了 GBK 之类
            raise ConfigError(f"{self.file} 不是 UTF-8 编码。用编辑器另存为 UTF-8 再运行") from None
        except IsADirectoryError:
            raise ConfigError(f"{self.file} 是一个目录，不是配置文件。--config 和 KB_CONFIG 要指到 kb.toml 这个文件") from None
        except FileNotFoundError:
            raise ConfigError(f"找不到配置文件 {self.file}") from None
        except OSError as e:
            raise ConfigError(f"读不了配置文件 {self.file}：{e.strerror or e}") from None
        for key, default in DEFAULTS.items():   # 该是一节（[paths] 这样）的地方写成了一个值
            if isinstance(default, dict) and key in loaded and not isinstance(loaded[key], dict):
                raise ConfigError(f"{self.file} 里的 {key} 应该是一节（写成 [{key}]，下面一行一项），现在是 {key} = {loaded[key]!r}")
        for sec, defaults in DEFAULTS.items():  # 数字写成了带引号的字、开关写成了数字：在这里说清楚，不等到用的时候出一屏栈（T88）
            for key, dv in (defaults.items() if isinstance(defaults, dict) and isinstance(loaded.get(sec), dict) else ()):
                if key not in loaded[sec]:
                    continue
                v = loaded[sec][key]
                want = ("true 或 false（不带引号）" if isinstance(dv, bool) and not isinstance(v, bool)
                        else "一个数字（不带引号）" if isinstance(dv, (int, float)) and not isinstance(dv, bool)
                        and (isinstance(v, bool) or not isinstance(v, (int, float)))
                        else "一组值（用方括号括起来）" if isinstance(dv, list) and not isinstance(v, list)
                        else "一节（一行一项）" if isinstance(dv, dict) and not isinstance(v, dict) else "")
                if want:
                    raise ConfigError(f"{self.file} 里 [{sec}] 的 {key} 要写成{want}，现在是 {key} = {v!r}")
        for name, one in (loaded.get("categories") or {}).items():      # dev = "编程" 这样：每个分类要是一节
            if not isinstance(one, dict):
                raise ConfigError(f'{self.file} 里的分类 {name} 应该是一节（写成 [categories.{name}]，下面写 description = "…"），现在是 {name} = {one!r}')
        self.data = _merge(copy.deepcopy(DEFAULTS), loaded)      # 深拷贝：后面会改动其中的嵌套项
        self.file_categories = set(self.data["categories"])      # kb.toml 里写的分类；其余是网页上加的
        self.overlay = self._load_overlay()
        for key in ("pipeline", "categories", "trash"):
            if isinstance(self.overlay.get(key), dict):
                self.data[key] = _merge(self.data[key], self.overlay[key])
        if self.data["tags"].get("aliases"):                # 别名成环在这里就报错，不等到入库时
            from .tags import check_alias_config
            self.data["tags"]["aliases"] = check_alias_config(self.data["tags"]["aliases"])
        cs = self.data["tags"].get("case_sensitive")
        if not isinstance(cs, list) or not all(isinstance(w, str) for w in cs):
            raise ConfigError(f'{self.file} 的 [tags] case_sensitive 要写成一组带引号的写法，比如 ["ReAct", "LoRA"]')
        self.mirror_ids: dict[str, str] = {}
        self.mirror_heads: dict[str, dict] | None = None     # 镜像：每篇的常变头部字段（T37）；中心机没给时是 None
        if self.mirror:
            self._load_mirror()
        if not self.data["categories"] and not self.data["remote"].get("url") and not self.mirror:
            raise ConfigError(f"{self.file} 里没有定义任何 [categories.<名称>]")

    @property
    def overlay_file(self) -> Path:
        return self.path("state").parent / "settings.json"

    def _load_overlay(self) -> dict:
        try:
            obj = json.loads(self.overlay_file.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_overlay(self, overlay: dict) -> None:
        f = self.overlay_file
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")      # 落盘再改名：断电后要么是旧的，要么是完整的新的（T88）
        try:
            with open(tmp, "w", encoding="utf-8") as out:
                out.write(json.dumps(overlay, ensure_ascii=False, indent=1))
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, f)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    @property
    def remote(self) -> str:
        """配置了 [remote] url 时，这台机器是客户端：命令转发给中心机。"""
        return (self.data["remote"].get("url") or "").rstrip("/")

    @property
    def mirror(self) -> str:
        """配置了 [mirror] url 时，这台机器用 Git 镜像：文档副本和索引都在本机，查询不经过中心机。"""
        return (self.data["mirror"].get("url") or "").strip()

    def _load_mirror(self) -> None:
        """镜像模式下，分类表和文档目录都来自拉下来的仓库。"""
        base = Path(self.data["mirror"].get("dir") or "mirror")
        self.data["paths"]["ready"] = self.data["paths"]["library"] = str(base / "docs")
        self.data["paths"]["ready_private"] = str(base / ".no-private")      # 镜像里没有私密文档
        try:
            m = json.loads((self.root / base / "mirror.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return                                                           # 还没拉取过
        if not isinstance(m, dict):
            return
        if isinstance(m.get("categories"), dict):
            self.data["categories"] = m["categories"]
        if isinstance(m.get("ids"), dict):
            self.mirror_ids = {str(k): str(v) for k, v in m["ids"].items()}
        if isinstance(m.get("heads"), dict):
            self.mirror_heads = {str(k): v for k, v in m["heads"].items() if isinstance(v, dict)}

    def path(self, key: str) -> Path:
        return (self.root / self.data["paths"][key]).resolve()

    @property
    def categories(self) -> dict[str, dict]:
        return self.data["categories"]

    def local_only(self, category: str | None) -> bool:
        return bool(category and self.categories.get(category, {}).get("local_only"))

    def has_local_only(self) -> bool:
        return any(c.get("local_only") for c in self.categories.values())

    def no_local_model_warning(self) -> str:
        """有“仅本地”的分类却没配本地模型时的那句提醒；没这回事就是空串。kb serve、kb doctor、后台概览都用这一句。"""
        if not self.has_local_only() or self.llm("local"):
            return ""
        return ("分类表里有“仅本地模型处理”的分类，但没有配置本地模型。提交到这些分类的内容会停在“私密未处理”；"
                "未指明分类的内容会先发给外部模型分类。")

    def llm(self, which: str) -> dict | None:
        """返回可用的模型配置；没有配置 base_url 和 model 时返回 None。"""
        c = self.data["llm"].get(which) or {}
        if not c.get("base_url") or not c.get("model"):
            return None
        env = c.get("api_key_env") or ""
        return {**c, "api_key": os.environ.get(env, "") if env else ""}

    def __getitem__(self, key: str) -> Any:
        return self.data[key]


def find_config(explicit: str | None) -> Config:
    if explicit:
        return Config(Path(explicit))
    env = os.environ.get("KB_CONFIG")
    if env:
        return Config(Path(env))
    cur = Path.cwd().resolve()
    for d in [cur, *cur.parents]:
        if (d / "kb.toml").is_file():
            return Config(d / "kb.toml")
    raise SystemExit("[错误] 找不到 kb.toml：在知识库目录下运行，或用 --config / KB_CONFIG 指定。还没有知识库就先运行 kb init <目录>。")


# ---- 只有自己能读的目录和文件（T58，08 第 11.1 节第 19 条） ----
# 状态库里有令牌的哈希，备份包里是整个库，.kb/ 下还有回收站和上传的文件。新建时就只给属主；
# 已有的不改权限（可能有人有意这样设），由 kb doctor 提醒。Windows 不看这些权限位，跳过。

def private_dir(path: Path) -> Path:
    """目录不存在时建成 0700（上级目录照常建）。"""
    if not path.is_dir():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            pass
    return path


def private_file(path: Path) -> Path:
    """文件不存在时建一个空的 0600 文件，之后照常打开、写入，权限不变。"""
    try:
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        pass
    return path


def shared_with_others(path: Path) -> bool:
    """别的用户能读或能进（POSIX 的组和其他人的权限位）。不存在或是 Windows 时为假。"""
    if os.name != "posix":
        return False
    try:
        return bool(path.stat().st_mode & 0o077)
    except OSError:
        return False
