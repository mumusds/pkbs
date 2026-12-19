"""kb serve：中心机对外的唯一入口。校验令牌后在本机调用查询和入库，QMD 本身不对外。

接口（除 /v1/health 外都要带 Authorization: Bearer <令牌>）：
  GET  /v1/health                 存活检查
  POST /v1/find                   {query, category?, type?, trust?, n?, deep?, private?}        读权限
  GET  /v1/docs/<引用>?from=&count=&raw=1&all=1&private=1                                      读权限
  GET  /v1/items/<id>/assets/<文件名>                                                        读权限；存在本地的正文图片
  GET  /v1/topics                                                                              读权限
  POST /v1/add                    {url | urls | url+html | filename+content_b64, category?,
                                   tags?, private?, note?, force?}                             写权限
  GET  /v1/status                                                                              写权限
  POST /v1/items/<id>/release     {action: local|redact|allow|reject}  处理因含敏感信息被拦下的内容   写权限
  POST /v1/add 加 "async": true 时立即返回任务号，用 GET /v1/jobs/<任务号> 查进度                  写权限
这里只列了最早的几个，完整的接口清单（/v1/me、/v1/recent、/v1/items、/v1/vault、/v1/reminders、/mcp 等）见 docs/05-API.md。
不用令牌的只有：/v1/health、静态文件、/share（只做跳转，按来源地址限速）、POST /v1/session（用令牌换登录会话）。

网页（serve.web = true 时）：GET / 是页面本身；POST /v1/session 用令牌换登录会话（HttpOnly Cookie）。
后台管理接口在 /v1/admin/ 下，需要 admin 权限的令牌。详见 webadmin.py。
"""
from __future__ import annotations

import argparse
import base64
import collections
import contextlib
import gzip
import hashlib
import json
import logging
import re
import secrets
import shutil
import signal
import socket
import sys
import threading
import time
import urllib.parse
import uuid
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, convert, fetch, linklist, search, trash
from . import tags as tagmod
from .config import Config
from .pipeline import DENIED_PRIVATE, Options, error_text, process_source
from .pipeline import key_missing as llm_key_missing
from .search import KBError, LockLost
from .store import SEARCHABLE, Store


class _ToStderr(logging.Handler):
    """写到“现在的” sys.stderr，一条一行，立刻刷出去：和以前的 print 一样（测试、systemd 的日志都是接 stderr）。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            print(self.format(record), file=sys.stderr, flush=True)
        except Exception:                      # 写日志出错不能把请求带崩（管道断了、盘满）
            pass


# kb serve 运行时的输出（T82）：请求行和后台线程做了什么是 info，出错是 error；格式没变，就是那一行字。
# kb serve --log-level warning 可以不要请求行。启动时的那几行说明仍然直接打到标准输出。
log = logging.getLogger("kb.serve")
LOG_LEVELS = ("debug", "info", "warning", "error")
if not log.handlers:
    log.addHandler(_ToStderr())
    log.setLevel(logging.INFO)
    log.propagate = False


def new_token() -> tuple[str, str]:
    """返回 (令牌明文, 哈希)。明文只在生成时显示一次，库里只存哈希。"""
    tok = "kb_" + secrets.token_urlsafe(32)
    return tok, hashlib.sha256(tok.encode()).hexdigest()


def check_token_name(name: str) -> str:
    """令牌名会出现在网址里（吊销时）和上传目录名里，所以只收这些字符。命令行和后台共用。"""
    if not re.fullmatch(r"[\w.\-一-鿿]{1,40}", name or "") or name.startswith("."):     # 不许以点开头：名字要拼进上传目录，“..”会跑到外面去（T88）
        raise KBError("设备名不合法：1 到 40 个字符，只含字母、数字、汉字、点、- 和 _")
    return name


IDEM_PATHS = ("/v1/add", "/v1/reminders", "/v1/vault/items")     # 只有这三个 POST 认 Idempotency-Key，别的接口忽略它
IDEM_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")
IDEM_HOURS = 24
IDEM_MAX_ITEMS = 200
IDEM_MAX_BYTES = 8192


def num(value: Any, default: Any, name: str, kind: type = int) -> Any:
    """请求里的数字参数。没给用默认值；写错了回 400 并说是哪个参数，而不是 500。"""
    if value in (None, ""):
        return default
    try:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError
        v = kind(value)
        if v != v or v in (float("inf"), float("-inf")):
            raise ValueError
        return v
    except (TypeError, ValueError, OverflowError):
        raise KBError(f"参数 {name} 应该是数字") from None


RANK = {"read": 1, "write": 2, "admin": 3}
COOKIE = "kb_session"
WEB_DIR = Path(__file__).parent / "web"
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/rules.js": ("rules.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"), "/favicon.svg": ("favicon.svg", "image/svg+xml"),
          "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
          "/vault.js": ("vault.js", "text/javascript; charset=utf-8"), "/sodium.js": ("sodium.js", "text/javascript; charset=utf-8"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          **{f"/{n}.png": (f"{n}.png", "image/png") for n in ("icon-192", "icon-512", "icon-maskable-512",
                                                               "apple-touch-icon")}}
TYPE_KINDS = {"web": ("web", "html"), "note": ("md", "txt"), "md": ("md", "txt"), "link": ("link", "collection")}     # 网页上的类型 → 状态库里的类型
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; "
                               "connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}


def _find_tags(body: dict[str, Any], key: str = "tag") -> list[str]:
    """/v1/find 的 tag：一个字符串就是一个标签（不按逗号拆），也可以是字符串数组（T46，要同时带）。
    tag_any（带任何一个）、tag_not（不带）同样的写法（T64）。"""
    raw = body.get(key)
    if raw is None or isinstance(raw, str):
        return search.tag_list(raw)
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise KBError(f"{key} 要是一个字符串，或者字符串的数组")
    return search.tag_list(raw)


class App:
    def __init__(self, cfg: Config, store: Store) -> None:
        self.cfg, self.store = cfg, store
        self.started = time.time()
        self._hits: dict[str, collections.deque] = {}
        self._login_fail: dict[str, collections.deque] = {}
        self._share_hits: dict[str, collections.deque] = {}
        self._lock = threading.Lock()
        self._add_lock = threading.Lock()         # 入库一次只做一批，保证只有一个写入方
        self._sync_waiting = False
        self._sync_lock = threading.Lock()        # 同步索引一次只做一个；与入库互不等待
        self.syncing_since = 0.0
        self._sync_timer: threading.Timer | None = None
        self._wake = threading.Event()
        self._wake_sync = threading.Event()
        self._cleaned = 0.0
        self.loop_errors: dict[str, tuple[int, str]] = {}      # 后台线程连着出错的次数和最后一次的原因（T78）
        self._idem_guard = threading.Lock()
        self._idem_locks: dict[str, list[Any]] = {}      # 键 → [锁, 正在用它的请求数]

    def idempotent(self, who: dict[str, Any], path: str, key: str, run: Any) -> tuple[dict[str, Any], bool]:
        """带 Idempotency-Key 的请求（04 的 10.9）：同一个令牌、同一个键、同一个路径再来，不执行，回第一次的响应。
        返回 (响应, 是不是重放)。只记成功的响应；出错（KBError）照常抛出、不记，改对之后同一个键还能用。
        同一个键同时来两个：后到的在这把以键为名的锁上等，前一个做完再拿到同样的结果。"""
        if not IDEM_KEY.fullmatch(key or ""):
            raise KBError("Idempotency-Key 只能是 1 到 64 个字母、数字、- 或 _")
        full = f"{who['name']}:{key}"                 # 和令牌名绑在一起：别的令牌用同一个键拿不到这份响应
        with self._idem_guard:
            slot = self._idem_locks.setdefault(full, [threading.Lock(), 0])
            slot[1] += 1
        try:
            with slot[0]:
                hit = self._idem_load().get(full)
                if hit and time.time() - float(hit.get("at") or 0) < IDEM_HOURS * 3600:
                    if hit.get("path") != path:
                        raise KBError("这个键已经用在别的请求上了", 409)
                    return hit["body"], True
                out = run()
                if len(json.dumps(out, ensure_ascii=False).encode("utf-8")) <= IDEM_MAX_BYTES:
                    def remember(old: str | None) -> str:
                        now = time.time()
                        kept = {k: v for k, v in self._idem_parse(old).items() if now - float(v.get("at") or 0) < IDEM_HOURS * 3600}
                        kept[full] = {"at": now, "path": path, "status": 200, "body": out}
                        for k in sorted(kept, key=lambda k: kept[k]["at"])[:max(0, len(kept) - IDEM_MAX_ITEMS)]:
                            del kept[k]
                        return json.dumps(kept, ensure_ascii=False)
                    # 不拿写入锁，在状态库的一个事务里改：以前事情已经做成、这里等锁超时，客户端收到错误，
                    # 拿同一个键重试就又做了一遍（T88）
                    self.store.meta_update("idem", remember)
                return out, False
        finally:
            with self._idem_guard:
                slot[1] -= 1
                if not slot[1]:
                    self._idem_locks.pop(full, None)

    def _idem_load(self) -> dict[str, Any]:
        return self._idem_parse(self.store.meta_get("idem"))

    @staticmethod
    def _idem_parse(text: str | None) -> dict[str, Any]:
        try:
            data = json.loads(text or "{}")
        except ValueError:
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict) and "body" in v} if isinstance(data, dict) else {}

    @contextlib.contextmanager
    def writing(self) -> Any:
        """改动文档或索引前先拿两把锁：进程内的（各个请求线程之间），和跨进程的（与命令行、kb watch 之间）。"""
        from .manage import write_lock
        from .pipeline import lock_hooks
        # 抓网页、调模型时两把都让出去（pipeline.outside_lock，T80）：先放跨进程的，再放进程内的；拿回来时反过来。
        # 这样队列里一篇文章在等模型的时候，网页上的确认、删除不用跟着等
        with self._add_lock, lock_hooks(self._add_lock.release, self._add_lock.acquire), \
                write_lock(self.cfg, "kb serve", wait=900):
            yield

    @contextlib.contextmanager
    def syncing(self) -> Any:
        """生成流程卡、更新索引、发布镜像时拿的锁。和 writing() 是两把：同步期间照样可以入库。"""
        from .manage import write_lock
        with self._sync_lock, write_lock(self.cfg, "kb serve 的自动同步", wait=3600, name="sync"):
            self.syncing_since = time.time()
            try:
                yield
            finally:
                self.syncing_since = 0.0

    def _drop_upload(self, source: str, results: list[dict[str, Any]]) -> None:
        """上传的文件处理完就删：原件已经另存在 sources/ 里。失败和私密未处理的留着，重试时还要用。"""
        up = (self.cfg.path("state").parent / "uploads").resolve()
        p = Path(source)
        if up in p.resolve().parents and not any(r.get("status") in ("failed", "blocked_private") for r in results):
            self._remove_upload(p)

    def _remove_upload(self, p: Path) -> None:
        """删掉上传的文件；它所在的内容哈希那一层子目录空了也去掉（T41）。"""
        p.unlink(missing_ok=True)
        if p.parent.resolve().parent.parent == (self.cfg.path("state").parent / "uploads").resolve():
            try:
                p.parent.rmdir()
            except OSError:
                pass

    @property
    def scfg(self) -> dict[str, Any]:
        return self.cfg["serve"]

    # ---- 认证与限速 ----
    def hit(self, name: str) -> None:
        """记一次调用；这个令牌一分钟里超过上限就 429。一个 MCP 批量请求里的每次工具调用也各记一次（T78）。"""
        limit = int(self.scfg.get("rate_per_minute", 240))
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(name, collections.deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                e = KBError("请求过于频繁，稍后再试", 429)
                e.retry_after = int(60 - (now - q[0])) + 1 if q else 60       # 最早那一次滑出窗口要多久（在线客户端照着等）
                raise e
            q.append(now)

    def _who(self, row: Any) -> dict[str, Any]:
        self.hit(row["name"])
        return {"name": row["name"], "scope": row["scope"], "allow_private": bool(row["allow_private"])}

    def auth(self, header: str | None, session: str | None = None) -> dict[str, Any]:
        m = re.fullmatch(r"Bearer\s+(\S+)", header or "")
        if m:
            row = self.store.token_by_sha(hashlib.sha256(m.group(1).encode()).hexdigest())
            if not row:
                raise KBError("令牌无效或已吊销", 401)
            return self._who(row)
        if session:
            row = self.store.session_token(hashlib.sha256(session.encode()).hexdigest())
            if not row:
                raise KBError("登录已过期，请重新登录", 401)
            return {**self._who(row), "via": "session"}
        raise KBError("缺少令牌", 401)

    def login(self, token: str, ip: str) -> tuple[str, dict[str, Any]]:
        """用令牌换一个登录会话。同一地址 5 分钟内最多失败 10 次。
        检查时就占一个名额，令牌对了再还回去（T58）：同时来几十个请求也超不过 10 次。"""
        now = time.monotonic()
        with self._lock:
            q = self._login_fail.setdefault(ip, collections.deque())
            while q and now - q[0] > 300:
                q.popleft()
            if len(q) >= 10:
                raise KBError("尝试次数过多，请 5 分钟后再试", 429)
            q.append(now)
            if len(self._login_fail) > 5000:          # 不让这张表无限长大：去掉 5 分钟内没有失败的地址
                self._login_fail = {k: v for k, v in self._login_fail.items() if v and now - v[-1] <= 300}
        row = self.store.token_by_sha(hashlib.sha256(token.strip().encode()).hexdigest()) if token else None
        if not row:
            time.sleep(0.4)
            raise KBError("令牌无效", 401)
        with self._lock:
            try:
                q.remove(now)
            except ValueError:
                pass
            if not q and self._login_fail.get(ip) is q:
                del self._login_fail[ip]
        sid = secrets.token_urlsafe(32)
        self.store.session_add(hashlib.sha256(sid.encode()).hexdigest(), row["name"],
                               float(self.scfg.get("session_days", 30)) * 86400)
        return sid, {"name": row["name"], "scope": row["scope"], "allow_private": bool(row["allow_private"])}

    def share_ok(self, ip: str) -> None:
        """/share 不用登录，所以按来源地址限速：每分钟 20 次。"""
        now = time.monotonic()
        with self._lock:
            q = self._share_hits.setdefault(ip, collections.deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= 20:
                raise KBError("请求过于频繁，稍后再试", 429)
            q.append(now)
            if len(self._share_hits) > 5000:          # 不让这张表无限长大
                self._share_hits = {k: v for k, v in self._share_hits.items() if v and now - v[-1] <= 60}

    def can_see(self, who: dict[str, Any], row: Any) -> bool:
        """这个令牌能不能看到这一条。私密的要有私密权限；自己提交后被搁置或拦下的，提交者本人也看得到。"""
        if row["privacy"] != "local" or who["allow_private"]:
            return True
        return row["status"] in ("blocked_sensitive", "blocked_private") and \
            (row["device"] == who["name"] or (row["status"] == "blocked_sensitive" and who["scope"] == "admin"))

    def release(self, who: dict[str, Any], item_id: str, action: str) -> dict[str, Any]:
        """处理被拦下的内容。只有提交它的令牌和管理令牌可以：放行等于把它发给外部模型，不能谁都能点。"""
        from .manage import release_item
        self.need(who, "write")
        rows = self.store.find_prefix(item_id)
        if len(rows) == 1 and who["scope"] != "admin" and rows[0]["device"] != who["name"]:
            raise KBError("这条内容不是用这个令牌提交的；请用提交它的设备处理，或到管理后台处理", 403)
        with self.writing():
            res = release_item(self.cfg, self.store, item_id, action, by=who["name"])
        if res.get("status") == "archived":
            self.schedule_sync()
        return res

    @staticmethod
    def need(who: dict[str, Any], scope: str, private: bool = False) -> None:
        if RANK.get(who["scope"], 0) < RANK[scope]:
            raise KBError({"write": "这个令牌只有读权限", "admin": "需要管理权限的令牌"}.get(scope, "权限不足"), 403)
        if private and not who["allow_private"]:
            raise KBError("这个令牌无权访问私密文档", 403)

    # ---- 接口 ----
    def find(self, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        private = body.get("private") in (True, 1, "both", "true", "1")     # "false" 这样的字符串不算真（T95）
        self.need(who, "read", private)
        if private and body.get("private") == "both":
            # “含私密”：普通的和私密的各查一次，按相关度合在一起；每条标明是不是私密的
            only_tag = bool(_find_tags(body) or _find_tags(body, "tag_any")) and not str(body.get("query") or "").strip()
            n = max(1, min(num(body.get("n") or None, 5, "n"), search.TAG_N_MAX if only_tag else search.N_MAX))
            a = self.find(who, {**body, "private": False})
            b = self.find(who, {**body, "private": True})
            for r in b["results"]:
                r["private"] = True
            rows = a["results"] + b["results"]
            mode = "query" if "query" in (a["mode"], b["mode"]) else a["mode"]
            if body.get("sort") == "new" or mode == "tag":          # 只按标签列出的没有相关度：按日期
                rows.sort(key=lambda r: str(r.get("captured_at") or ""), reverse=True)
            else:
                rows.sort(key=lambda r: -(r.get("score") or 0))
            out = {"mode": mode, "collection": a["collection"], "results": rows[:n]}
            if "tag" in a:
                out.update(tag=a["tag"], tag_docs=a["tag_docs"] + b["tag_docs"], tag_names=a["tag_names"],
                           tag_missing=[x for x in a["tag_missing"] if x in b["tag_missing"]])
            if "tag_any_names" in a:
                out.update(tag_any_names=a["tag_any_names"],
                           tag_any_missing=[x for x in a["tag_any_missing"] if x in b["tag_any_missing"]],
                           tag_not_names=a["tag_not_names"] + [x for x in b["tag_not_names"] if x not in a["tag_not_names"]])
            return out
        return search.find(self.cfg, str(body.get("query") or ""), category=body.get("category") or None,
                           source_type=body.get("type") or None, trust=body.get("trust") or None,
                           n=num(body.get("n") or None, 5, "n"), deep=bool(body.get("deep")), private=private,
                           device=who["name"], days=num(body.get("days") or None, None, "days", float),
                           newest=body.get("sort") == "new", tag=_find_tags(body) or None, store=self.store,
                           tag_any=_find_tags(body, "tag_any") or None, tag_not=_find_tags(body, "tag_not") or None)

    def read(self, who: dict[str, Any], ref: str, q: dict[str, str]) -> dict[str, Any]:
        self.need(who, "read")
        spec = ref
        if q.get("from"):
            spec += f":{max(1, num(q['from'], 1, 'from'))}" + (f":{max(1, num(q['count'], 80, 'count'))}" if q.get("count") else "")
        # 私密文档：令牌必须带私密权限，并且请求里要明确写 private=1
        allow = who["allow_private"] and q.get("private") in ("1", "true")
        return search.read(self.cfg, self.store, spec, raw=q.get("raw") in ("1", "true"),
                           whole=q.get("all") in ("1", "true"), allow_private=allow, device=who["name"],
                           blocks=q.get("blocks") in ("1", "true"))

    def _heads(self) -> dict[str, dict[str, Any]]:
        """文档 ID → 头部字段，给循环里判断私密用（tags.private_doc）。索引读不了时给空表：只凭状态库。"""
        try:
            return tagmod.head_index(self.cfg, self.store)
        except Exception:
            return {}

    def my_counts(self, who: dict[str, Any]) -> dict[str, int]:
        """主页用的两个数：这个令牌看得到的已入库文档有几篇（0 时显示空库引导）、待看里还没读的有几条。"""
        writer = RANK.get(who["scope"], 0) >= RANK["write"]
        items = later = week = 0
        since = time.time() - 7 * 86400
        heads = self._heads()
        for r in self.store.list():
            if r["status"] == "removed" or (tagmod.private_doc(self.cfg, self.store, row=r, heads=heads) and not who["allow_private"]):
                continue
            items += r["status"] == "archived"
            week += r["status"] == "archived" and r["added_at"] >= since
            later += r["later"] == 1 and (writer or r["status"] == "archived")
        return {"items": items, "later": later, "week_added": week}

    def review(self, who: dict[str, Any], q: dict[str, str]) -> dict[str, Any]:
        """回顾：这段时间存了什么、待看、三篇旧收藏。读权限；按令牌的私密权限过滤；“等你处理”只给能提交的令牌。不写查询日志。"""
        from . import review
        self.need(who, "read")
        private = bool(who["allow_private"])
        if q.get("private") in ("0", "1"):           # 命令行客户端总是明说（T95）：不加 --private 就不含私密，和在本机上一样
            if q["private"] == "1" and not private:
                raise KBError("当前令牌没有私密权限", 403)
            private = q["private"] == "1"
        return review.review(self.cfg, self.store, days=review.clamp_days(num(q.get("days"), 7, "days")), seed=(q.get("seed") or "")[:8],
                             private=private, pending=RANK.get(who["scope"], 0) >= RANK["write"])

    def recent(self, who: dict[str, Any], q: dict[str, str]) -> dict[str, Any]:
        """最近添加的内容，新的在前。只读令牌只看到已入库的；私密的要有私密权限。"""
        self.need(who, "read")
        n = max(1, min(num(q.get("n"), 8, "n"), 50))
        since = time.time() - num(q.get("days"), 0, "days", float) * 86400 if q.get("days") else 0
        kinds = TYPE_KINDS.get(q.get("type") or "", (q["type"],) if q.get("type") else ())
        word, cat = (q.get("q") or "").strip().lower(), q.get("category") or ""
        writer = RANK.get(who["scope"], 0) >= RANK["write"]
        later = q.get("later") or ""              # "1" 未读（先存的在前）；"all" 未读和已读
        rows = []
        heads = self._heads()
        for r in self.store.by_added(newest_first=later != "1", later_only=bool(later)):
            if later and not (r["later"] == 1 or (later == "all" and r["later"])):
                continue
            if r["status"] == "removed" or (not writer and r["status"] != "archived"):
                continue
            if since and (r["added_at"] or 0) < since:
                if later != "1":                  # 新的在前：后面的只会更早，不用再看
                    break
                continue
            if tagmod.private_doc(self.cfg, self.store, row=r, heads=heads) and not who["allow_private"]:
                continue
            if (kinds and r["kind"] not in kinds) or (cat and r["category"] != cat):
                continue
            if word and word not in (r["title"] or "").lower() and word not in r["source_key"].lower():
                continue
            rows.append(r)
            if len(rows) >= n:
                break
        return {"items": [{"id": r["id"], "status": r["status"], "title": r["title"], "kind": r["kind"],
                           "category": r["category"], "updated_at": r["updated_at"], "added_at": r["added_at"],
                           "later": r["later"] or 0,
                           "source": (Path(r["source_key"][5:]).name if r["source_key"].startswith("file:")
                                      else r["source_key"])} for r in rows]}

    def asset(self, who: dict[str, Any], item_id: str, name: str) -> tuple[Path, str]:
        """存在本地的一张正文图片。读权限；私密文档要私密权限；文件名必须在这篇文档的对照表里。"""
        from . import assets
        self.need(who, "read")
        r = self.store.get(item_id)
        if not r or r["status"] == "removed" or (RANK.get(who["scope"], 0) < RANK["write"] and r["status"] not in ("archived", "gone")):
            raise KBError("没有这篇文档", 404)             # 已失效但文档还在的，只读令牌读得到正文（T91），图片也要给（T95）
        if tagmod.private_doc(self.cfg, self.store, row=r) and not who["allow_private"]:
            raise KBError("这是私密文档，当前令牌没有私密权限", 403)
        found = assets.path_for(self.cfg, r, name)
        if not found:
            raise KBError("没有这张图片", 404)
        return found

    def related(self, who: dict[str, Any], ref: str, n: int = 5, private: bool | None = None) -> dict[str, Any]:
        """库里和这篇相关的文档。读权限（阅读区对只读令牌也显示）；候选按令牌的私密权限过滤，不用另带参数。
        只认已入库的：别的状态一律 404。不写查询日志。"""
        from . import related
        self.need(who, "read")
        allow = bool(who["allow_private"]) if private is None else bool(private and who["allow_private"])
        return {"items": related.related(self.cfg, self.store, ref, n=n, private=allow)}

    def restore(self, who: dict[str, Any], item_id: str) -> dict[str, Any]:
        """把回收站里的一篇放回去。可提交权限即可（主页删除后的“撤销”要用）；私密的还要私密权限。"""
        from . import trash
        self.need(who, "write")
        info = trash.get(self.cfg, item_id)
        if info is None:
            raise KBError("回收站里没有这篇", 404)
        if info.get("privacy") == "local" and not who["allow_private"]:
            raise KBError("这是私密文档，当前令牌没有私密权限", 403)
        with self.writing():
            res = trash.restore(self.cfg, self.store, item_id)
        if res["status"] == "archived":
            self.schedule_sync()
            n = int(self.scfg.get("auto_sync_seconds", 60))
            res["message"] += f"。索引约 {n} 秒后更新，之后就能搜到" if n > 0 else "。自动同步关着：在后台点“立即同步”之后才能搜到"
        return res

    def item_versions(self, who: dict[str, Any], item_id: str, ts: str | None) -> dict[str, Any]:
        """人改正文时留下的旧版本：列表，或其中一版。权限和读这篇文档本身一样。"""
        from . import manage
        self.need(who, "write")
        r = self.store.get(item_id)
        if not r or r["status"] == "removed":
            raise KBError("没有这篇文档", 404)
        if tagmod.private_doc(self.cfg, self.store, row=r) and not who["allow_private"]:
            raise KBError("这是私密文档，当前令牌没有私密权限", 403)
        return manage.item_version(self.cfg, self.store, r["id"], ts) if ts else manage.item_versions(self.cfg, self.store, r["id"])

    def item(self, who: dict[str, Any], method: str, item_id: str, body: dict[str, Any]) -> dict[str, Any]:
        """在查找结果里直接改或删一篇文档。可提交权限即可；私密文档还要有私密权限。"""
        from . import webadmin
        from .manage import edit_item, move_item, remove_item
        self.need(who, "write")
        r = self.store.get(item_id)
        if not r or r["status"] == "removed":
            raise KBError("没有这篇文档", 404)
        if tagmod.private_doc(self.cfg, self.store, row=r) and not who["allow_private"]:
            raise KBError("这是私密文档，当前令牌没有私密权限", 403)
        if method == "GET":
            return webadmin.item_detail(self, who, r["id"])
        if method == "DELETE":
            with self.writing():
                res = remove_item(self.cfg, self.store, r["id"], by=who["name"])
            webadmin._reindex(self)               # 在写入锁外面：qmd update 慢的时候不让别的入库、确认排队等它（T98）
            if res["was"] in SEARCHABLE:
                self.schedule_sync()
            return {"id": res["id"], "status": res["status"], "message": res["message"], "trashed": res["trashed"]}
        tags = body.get("tags")
        if isinstance(tags, str):
            tags = re.split(r"[,，]", tags)
        cat = body.get("category") or None
        if cat is not None and not isinstance(cat, str):
            raise KBError("category 应该是文字")
        out: dict[str, Any] = {"id": r["id"], "message": "没有改动"}
        # 先把每一项都检查完再动手：不能出现“待看标记改了，正文却因为不合法没保存”这种改了一半的结果
        later = body.get("later")
        if later not in (None, "", "todo", "done", "none"):
            raise KBError("later 只能是 todo、done 或 none")
        if cat and cat != r["category"]:
            if cat not in self.cfg.categories:
                raise KBError(f"没有分类 {cat!r}")
            if r["status"] not in SEARCHABLE:
                raise KBError("只有已入库的文档可以改分类", 409)
        for k in ("title", "note", "body"):
            if body.get(k) is not None and not isinstance(body[k], str):
                raise KBError(f"{k} 应该是文字")
        if tags is not None and not isinstance(tags, list):
            raise KBError("tags 应该是数组或逗号分隔的文字")
        if body.get("body") is not None and not body["body"].strip():
            raise KBError("正文不能为空；不要这篇文档请直接删除")
        with self.writing():
            if any(body.get(k) is not None for k in ("title", "note", "body")) or tags is not None:
                try:
                    out = edit_item(self.cfg, self.store, r["id"], title=body.get("title"), note=body.get("note"),
                                    tags=tags, body=body.get("body"))
                except KBError as e:
                    if "没有要修改" not in str(e) or not (cat or later):
                        raise
            if cat and cat != r["category"]:
                moved = move_item(self.cfg, self.store, r["id"], str(cat))
                out = {**out, "category": moved.get("category"), "message": "已保存"}
            if later in ("todo", "done", "none"):
                self.store.set_later(r["id"], {"todo": 1, "done": 2, "none": None}[later])
                if out.get("message") == "没有改动":
                    out = {"id": r["id"], "message": {"todo": "已放进待看", "done": "已标为已读", "none": "已移出待看"}[later]}
        if out.get("category"):
            webadmin._reindex(self)
        if r["status"] in SEARCHABLE:
            self.schedule_sync()
        keep = ("id", "status", "message", "category", "title", "note", "tags", "body_changed")
        return {k: out[k] for k in keep if out.get(k) is not None}

    def status(self, who: dict[str, Any]) -> dict[str, Any]:
        self.need(who, "write")
        rows = [dict(r) for r in self.store.list_in(("review", "failed", "blocked_private", "blocked_sensitive"), 400)
                if self.can_see(who, r)][:50]
        keep = ("id", "status", "title", "category", "reasons", "error", "source_key")
        from . import usage
        for r in rows:
            r["error"] = (r.get("error") or "").removeprefix(usage.QUOTA_PREFIX) or None
            key = r.get("source_key") or ""
            if key.startswith("file:"):                  # 本机文件：只给文件名，服务器上的绝对路径不回给调用方（T84 漏的一处，T87）
                r["source_key"] = "file:" + Path(key[5:]).name
        return {"counts": self.store.counts(), "pending": [{k: r.get(k) for k in keep} for r in rows],
                "llm": usage.summary(self.cfg, self.store)}

    def _base_options(self, body: dict[str, Any]) -> dict[str, Any]:
        cat = body.get("category") or None
        if cat is not None and not isinstance(cat, str):
            raise KBError("category 要是一个分类名")
        if cat and cat not in self.cfg.categories:
            raise KBError(f"没有分类 {cat!r}")
        tags = body.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in re.split(r"[,，]", tags) if t.strip()]
        if not isinstance(tags, list):
            raise KBError("tags 要是一个列表，或用逗号分隔的字符串")
        for key in ("urls", "links"):
            if body.get(key) is not None and not isinstance(body[key], list):
                raise KBError(f"{key} 要是一个列表")
        trust = body.get("trust") or None
        if trust not in (None, "own", "external"):
            raise KBError("trust 只能是 own 或 external")
        origin = str(body.get("origin_url") or "").strip()[:2000] if isinstance(body.get("origin_url"), str) else ""
        return {"category": cat, "tags": [str(t)[:40] for t in tags][:10], "private": bool(body.get("private")),
                "trust": trust, "no_llm": bool(body.get("no_llm")), "dry_run": bool(body.get("dry_run")),
                "force": bool(body.get("force")), "note": str(body.get("note") or "")[:500],
                "excerpt": bool(body.get("selection")) and body.get("html") is not None,
                "code_normalized": body.get("code_normalized") is True and body.get("html") is not None,
                "later": bool(body.get("later")), "bookmark": bool(body.get("bookmark")),
                "describe": body.get("describe") is True,
                # 图片所在的页面（扩展“存图片”时带）：只是出处，不是 source_url
                "origin_url": origin if convert.is_url(origin) else "",
                "origin_title": re.sub(r"\s+", " ", str(body.get("origin_title") or "")).strip()[:200] if convert.is_url(origin) else "",
                "topic": re.sub(r"\s+", " ", str(body.get("topic") or "")).strip()[:60]}

    def _save_upload(self, who: dict[str, Any], body: dict[str, Any]) -> Path:
        name = re.sub(r"[^\w.\- 一-鿿]+", "_", Path(str(body.get("filename") or "upload.txt")).name)[:120]
        name = re.sub(r" +", " ", name).strip() or "upload.txt"      # 空格留着：文件名是清单的主题、没有标题时的标题
        ext = Path(name).suffix.lower()
        if ext not in convert.EXT_KIND and ext not in linklist.LIST_EXT:
            raise KBError(f"不支持的文件类型：{ext or '（无后缀）'}")
        try:
            data = base64.b64decode(body["content_b64"], validate=True)
        except Exception:
            raise KBError("content_b64 不是合法的 Base64") from None
        if not data:
            raise KBError("文件是空的")
        # 放进以内容哈希前 8 位命名的子目录：同名不同内容的两个文件各存各的，不互相覆盖，也不被当成同一条的更新。
        # 文件名保持原样：清单的主题、没有标题时的标题都取文件名（T41；以前把哈希接在文件名后面，主题成了“urls-1a2b3c4d”）
        name = f"{Path(name).stem[:100]}{ext}"
        dest = (self.cfg.path("state").parent / "uploads" / re.sub(r"[^\w.-]+", "_", who["name"])
                / hashlib.sha256(data).hexdigest()[:8] / name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest

    def _run_add(self, source: str, o: dict[str, Any], prefetched: bytes | None = None,
                 progress: Any = None) -> tuple[list[dict[str, Any]], bool]:
        """处理一个来源（网址、文件或清单）。返回 (每条的结果, 是否有清单索引更新)。调用方要先拿到 _add_lock。"""
        from . import __main__ as cli            # 复用命令行的展开与清单索引逻辑
        base = Options(category=o.get("category"), tags=tuple(o.get("tags") or ()), private=bool(o.get("private")),
                       force=bool(o.get("force")), note=o.get("note") or "", trust=o.get("trust") or None,
                       no_llm=bool(o.get("no_llm")), dry_run=bool(o.get("dry_run")),
                       allow_private=bool(o.get("allow_private", True)),
                       origin_url=o.get("origin_url") or "", origin_title=o.get("origin_title") or "")
        if prefetched is not None:
            jobs, lists = [(source, replace(base, prefetched=prefetched, force=True, excerpt=bool(o.get("excerpt")),
                                             code_normalized=bool(o.get("code_normalized"))))], []
        else:
            jobs, lists = cli.expand_sources(self.cfg, [source], base)
        results: list[dict[str, Any]] = []
        keep = ("id", "source", "status", "title", "path", "category", "privacy", "reasons", "error", "of")
        for i, (src, opts) in enumerate(jobs):
            try:
                r = process_source(self.cfg, self.store, src, opts)
            except LockLost:                     # 写入锁拿不回来：整批停下，任务记成失败并说是谁占着（T88）
                raise
            except Exception as e:
                r = {"source": src, "status": "failed", "error": error_text(e)}
            results.append({k: r.get(k) for k in keep if r.get(k) is not None})
            shown = results[-1].get("source")
            if isinstance(shown, str) and shown.startswith(("/", "\\")) or (isinstance(shown, str) and re.match(r"[A-Za-z]:[\\/]", shown)):
                results[-1]["source"] = Path(shown).name      # 上传的文件：只给文件名，服务器上的绝对路径不回给调用方（T84）
            if o.get("device") and r.get("id") and r.get("status") not in ("would_process", "unchanged", "duplicate") \
                    and r.get("error") != DENIED_PRIVATE:
                row = self.store.get(r["id"])
                if row and not row["device"]:      # 记下是谁提交的：被拦下的内容只有提交者和管理员能处理
                    self.store.set_fields(r["id"], device=o["device"])
            if o.get("later") and r.get("id") and r.get("status") in ("archived", "review", "unchanged"):
                row = self.store.get(r["id"])
                if row and not row["later"]:
                    self.store.set_fields(r["id"], later=1)
            if progress:
                progress(results, len(jobs))
        for ll in ([] if o.get("dry_run") else lists):
            cli.write_collection(self.cfg, self.store, ll)
        return results, bool(lists) and not o.get("dry_run")

    def _add_direct(self, who: dict[str, Any], body: dict[str, Any], o: dict[str, Any]) -> dict[str, Any] | None:
        """备忘（memo 字段）和网址（bookmark=true，或上传的是浏览器书签文件）。不是这两种时返回 None。"""
        from . import quick, sensitive
        res: dict[str, Any] | None = None
        if body.get("memo") is not None:
            if not isinstance(body["memo"], str):
                raise KBError("memo 要是一段文字")
            text = body["memo"]
            with self.writing():
                r = quick.save_memo(self.cfg, self.store, text, o["tags"], later=o["later"])
            kind = sensitive.hint(text)        # 备忘不外发，所以不拦，只提醒；不回显命中的片段
            if not kind and (hits := sensitive.scan(text)):
                kind = hits[0].kind              # 不算“短输入”的长备忘，或证件号、银行卡号
            if kind:
                r["hint"] = kind
                r["reasons"] = [f"内容里像是有{sensitive.LABELS.get(kind, kind)}。备忘以明文保存，这类内容更适合放进保险箱。"]
            res = {"results": [r]}
        elif body.get("content_b64") is not None:
            name = str(body.get("filename") or "").lower()
            try:
                head = base64.b64decode(str(body["content_b64"])[:4096] + "=" * (-len(str(body["content_b64"])[:4096]) % 4))
            except Exception:
                head = b""
            if quick.is_bookmark_file(head) or (o["bookmark"] and name.endswith((".txt", ".html", ".htm", ".md", ".url", ".urls", ".list"))):
                if o["dry_run"] or o["no_llm"]:          # 认出是书签文件时和 bookmark: true 一样（T55）：直接存的不能试运行
                    raise KBError("备忘和网址是直接保存的，不支持 dry_run 和 no_llm")
                if o["private"]:
                    raise KBError("备忘和网址不支持“私密”。不想明文保存的内容请放进保险箱（/加密），或存为私密笔记")
                if name.endswith(".md"):                 # 原来的大小写留着：文件名是清单的主题（T41）
                    body = {**body, "filename": str(body.get("filename"))[:-3] + ".txt"}
                dest = self._save_upload(who, body) if not name.endswith((".html", ".htm")) else self._save_raw(who, body)
                try:
                    links = quick.links_from_file(dest, o["topic"])
                    with self.writing():
                        res = quick.save_links(self.cfg, self.store, links, o["topic"])
                    res.pop("new", None)                 # 书签导入不生成简介：批量时费模型
                finally:
                    self._remove_upload(dest)
        elif o["bookmark"]:
            own = lambda x: [str(t) for t in x if isinstance(t, (str, int))][:10] if isinstance(x, list) else []      # noqa: E731
            links = [quick.Link(url=str(x.get("url") or "").strip(), title=str(x.get("title") or "")[:200],
                                note=str(x.get("note") or "")[:300], tags=own(x.get("tags")) + o["tags"])
                     for x in body.get("links") or [] if isinstance(x, dict)]
            urls = body.get("urls") or ([body["url"]] if body.get("url") else [])
            links += [quick.Link(url=str(u).strip(), note=o["note"] if len(urls) == 1 else "", tags=list(o["tags"]))
                      for u in urls]
            page = body.get("page")
            if isinstance(page, dict) and len(links) == 1:        # 页面信息只在恰好一个网址时有意义
                text = lambda k, n: str(page.get(k) or "")[:n] if isinstance(page.get(k), str) else ""      # noqa: E731
                links[0].description, links[0].excerpt, links[0].icon = text("description", 500), text("excerpt", 1500), text("icon", 500)
            with self.writing():
                res = quick.save_links(self.cfg, self.store, links[:5000], o["topic"], fetch_titles=True)
            new = res.pop("new", [])                              # 内部用的：不管补不补写，都不随响应出去（T89；05 里没有这个字段）
            todo = quick.describe_jobs(new) if o["describe"] and quick.can_describe(self.cfg) else []
            if todo:                                              # 链接已经存好；简介和标签在后台补写
                job = uuid.uuid4().hex[:12]
                for x in todo:
                    self.store.queue_add(job, "linkinfo", x["url"], (x["title"] or x["url"])[:120],
                                         json.dumps(x, ensure_ascii=False), who["name"])
                self._wake.set()
                res["job"] = job
        if res is None:
            return None
        counts: dict[str, int] = {}
        for r in res["results"]:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        if counts.get("archived"):
            self.schedule_sync()
        log.info(f"[add] {who['name']}: 直存 {counts}")
        return {"counts": counts, **res}

    def _save_raw(self, who: dict[str, Any], body: dict[str, Any]) -> Path:
        """书签文件：只为解析而临时落盘，不走上传文件的类型检查。"""
        dest = self.cfg.path("state").parent / "uploads" / re.sub(r"[^\w.-]+", "_", who["name"]) / f"bookmarks-{uuid.uuid4().hex[:8]}.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            dest.write_bytes(base64.b64decode(body["content_b64"], validate=True))
        except Exception:
            raise KBError("content_b64 不是合法的 Base64") from None
        return dest

    def import_preview(self, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        from . import quick
        self.need(who, "write")
        if body.get("urls") is not None and not isinstance(body["urls"], list):
            raise KBError("urls 要是一个列表")
        urls = [str(u) for u in (body.get("urls") or [])[:5000] if convert.is_url(str(u))]
        return {"total": len(urls), "known": quick.known_urls(self.store, self.cfg, urls, private=bool(who["allow_private"]))}

    def add(self, who: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
        self.need(who, "write")
        o = {**self._base_options(body), "device": who["name"], "allow_private": bool(who["allow_private"])}
        if (o["dry_run"] or o["no_llm"]) and (body.get("memo") is not None or o["bookmark"]):
            raise KBError("备忘和网址是直接保存的，不支持 dry_run 和 no_llm")
        if o["private"] and (body.get("memo") is not None or o["bookmark"]):
            raise KBError("备忘和网址不支持“私密”。不想明文保存的内容请放进保险箱（/加密），或存为私密笔记")
        sources: list[tuple[str, str, bytes | None]] = []        # (来源, 显示名, 预取的页面)
        direct = self._add_direct(who, body, o)                  # 备忘、网址：不经过模型，当场存好
        if direct is not None:
            return direct
        if body.get("html") is not None:
            url = str(body.get("url") or "")
            if not convert.is_url(url):
                raise KBError("提交页面内容时必须同时给出 url")
            if not isinstance(body["html"], str):
                raise KBError("html 要是页面的源码（一段文字）")
            sources.append((url, url, utf8_html(body["html"])))
        elif body.get("content_b64") is not None:
            dest = self._save_upload(who, body)
            sources.append((str(dest), dest.name, None))
        else:
            urls = body.get("urls") or ([body["url"]] if body.get("url") else [])
            urls = list(dict.fromkeys(str(u).strip() for u in urls if convert.is_url(str(u).strip())))
            if not urls:
                raise KBError("需要 url、urls、url+html 或 filename+content_b64 之一")
            sources = [(u, u, None) for u in urls[:200]]

        if body.get("async"):
            job = str(body.get("job") or "")
            # 任务号可以由客户端先定好（它要拿来查进度），但不能撞到别的令牌的任务上
            if not re.fullmatch(r"[0-9a-f]{12}", job) or any(r["device"] != who["name"] for r in self.store.queue_job(job)):
                job = uuid.uuid4().hex[:12]
            for src, label, pre in sources:
                opts = dict(o)
                if pre is not None:          # 浏览器发来的页面内容：先存成文件，排到任务时再读
                    f = (self.cfg.path("state").parent / "uploads" / re.sub(r"[^\w.-]+", "_", who["name"])
                         / f"page-{hashlib.sha256(src.encode() + pre).hexdigest()[:16]}.html")
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(pre)
                    opts["prefetched_file"] = str(f)
                    label = str(body.get("title") or "")[:120] or src
                self.store.queue_add(job, "add", src, label, json.dumps(opts, ensure_ascii=False), who["name"])
            self._wake.set()
            return {"job": job, "queued": len(sources)}

        results: list[dict[str, Any]] = []
        touched = False
        with self.writing():
            for src, _, pre in sources:
                rs, lists = self._run_add(src, o, pre)
                if not convert.is_url(src):
                    self._drop_upload(src, rs)
                results += rs
                touched = touched or lists
        if len(results) == 1 and results[0].get("error") == DENIED_PRIVATE:      # 只交了这一条：直接回 403
            raise KBError(results[0]["error"], 403)
        counts: dict[str, int] = {}
        for r in results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        if counts.get("archived") or touched:
            self.schedule_sync()
        log.info(f"[add] {who['name']}: {counts}")
        return {"counts": counts, "results": results}

    # ---- 后台任务 ----
    def enqueue(self, kind: str, who: dict[str, Any], label: str, opts: dict[str, Any] | None = None) -> str:
        # 同样的已经排着就用那一个：同步、发布、备份连点两下不做两遍。正在做的同步不算（它开始之后又进了新文档），
        # 备份正在做的也算（再打一个一样的包没有用）。带参数的（检查网页）不合并（T98）
        job = "" if opts else self.store.queue_waiting(kind, kind, running=kind == "backup", opts="{}")
        if job:
            return job
        job = uuid.uuid4().hex[:12]
        self.store.queue_add(job, kind, kind, label, json.dumps(opts or {}, ensure_ascii=False), who["name"])
        (self._wake_sync if kind in ("sync", "publish", "backup") else self._wake).set()
        return job

    def job(self, who: dict[str, Any], job: str) -> dict[str, Any]:
        self.need(who, "write")
        rows = self.store.queue_job(job)
        if who["scope"] != "admin":                # 任务里有来源网址、标题和文件名：只给提交它的令牌看
            rows = [r for r in rows if r["device"] == who["name"]]
        if not rows:
            raise KBError("没有这个任务", 404)
        tasks = [task_view(r, bool(who["allow_private"]) or who["scope"] != "admin", self.cfg) for r in rows]     # 自己提交的照常看；管理员看别人的要有私密权限
        return {"job": job, "done": all(t["status"] in ("done", "failed") for t in tasks), "tasks": tasks}

    def worker(self) -> None:
        """做队列里的任务。入库这类任务一个线程，同步索引另一个线程：同步要几分钟，不该让入库等它。"""
        try:
            n = self.store.queue_reset()
            if n:
                log.info(f"[queue] 上次有 {n} 个任务没有做完，重新排队")
        except Exception as e:                  # 启动时状态库正被别的进程占着：后台线程照常起，别因为这一步全都起不来
            log.error(f"[queue] 没能把上次没做完的任务重新排队（重启后会再试）：{e}")
        threading.Thread(target=self._loop, args=(True,), daemon=True, name="kb-sync").start()
        threading.Thread(target=self._remind_loop, daemon=True, name="kb-remind").start()
        self._loop(False)

    def _remind_loop(self) -> None:
        from . import remind
        while True:
            try:
                remind.tick(self.cfg, self.store)
            except Exception as e:
                log.error(f"[remind] {type(e).__name__}: {e}")
            time.sleep(30)

    def vault(self, who: dict[str, Any], method: str, rest: str, q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        """保险箱。这里只存取密文：加密和解密都在浏览器、扩展或命令行里做，主密码不会发到这里来。
        只读令牌（通常发给 Agent）完全碰不到。换主密码要出示由账户密钥算出的证明，光有令牌换不掉。"""
        from . import vault
        self.need(who, "write")
        parts = [p for p in rest.split("/") if p]
        if not parts:
            if method != "GET":
                raise KBError("没有这个接口", 404)
            return vault.status(self.store, self.cfg, full=q.get("keys") == "1")
        if parts[0] in ("init", "rekey") and len(parts) == 1 and method == "POST":
            return (vault.init if parts[0] == "init" else vault.rekey)(self.store, body)
        if parts[0] == "items" and len(parts) <= 2:
            vid = parts[1] if len(parts) == 2 else ""
            if method == "GET":
                return vault.get(self.store, vid) if vid else {"items": vault.items(self.store, q.get("q") or "")}
            if method == "POST":
                return vault.put(self.store, body, vid)
            if method == "DELETE" and vid:
                return vault.delete(self.store, vid)
        raise KBError("没有这个接口", 404)

    def reminders(self, who: dict[str, Any], method: str, rid: str, q: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        """提醒。只有能写入的令牌能看和改：提醒是用户自己的事，只读令牌（通常发给 Agent）看不到。"""
        from . import remind
        self.need(who, "write")
        tz = remind.client_tz(body.get("tz_offset", q.get("tz_offset")), body.get("tz", q.get("tz")))
        num = lambda v: float(v) if v not in (None, "") else None
        if (method == "GET" and rid) or (method == "DELETE" and not rid):
            raise KBError("没有这个接口", 404)
        if method == "GET":
            rows = remind.listing(self.store, q.get("which") or "todo", q.get("q") or "")
            todo = [r for r in remind.listing(self.store, "todo")]
            return {"reminders": rows[:500], "todo": len(todo), "due": sum(1 for r in todo if r["overdue"]),
                    "push": bool(remind.webhook(self.cfg))}
        try:
            if rid == "parse":
                from datetime import datetime
                p = remind.parse(str(body.get("text") or ""), datetime.now(tz) if tz else None)
                return {"due_at": p["due"], "recur": p["recur"], "recur_label": remind.recur_label(p["recur"]),
                        "text": p["text"], "matched": p["matched"], "in_past": p["in_past"]}
            if not rid:
                return {**remind.create(self.store, str(body.get("text") or ""), num(body.get("due")),
                                        body.get("recur") if isinstance(body.get("recur"), str) else None, tz), "message": "已设好提醒"}
            return remind.act(self.store, rid, "delete" if method == "DELETE" else str(body.get("action") or ""),
                              num(body.get("minutes")) or 0, num(body.get("due")), body.get("text"), tz)
        except (TypeError, ValueError, OverflowError):
            raise KBError("时间格式不对") from None

    def _housekeeping(self) -> None:
        """空闲时每小时做一次：清理临时文件和日志；到了设定的间隔就自动备份。"""
        self._cleaned = time.time()
        try:
            from .manage import cleanup
            cleanup(self.cfg, self.store)
        except Exception as e:
            log.error(f"[cleanup] 失败：{e}")
        try:
            from . import backup
            if backup.due(self.cfg, self.store) and not self.store.queue_active("backup"):
                self.enqueue("backup", {"name": "自动"}, "自动备份")      # 交给同步那个线程做，不占入库线程（T90）
            self.store.queue_prune()
        except Exception as e:
            log.error(f"[backup] 自动备份失败：{e}")
        try:
            res = tagmod.monthly_check(self.cfg, self.store)
            if res and res["duplicates"]:
                log.warning(f"[tags] 每月的标签体检：有 {res['duplicates']} 组疑似重复，到后台“标签”页或用 kb tags check 查看")
        except Exception as e:
            log.error(f"[tags] 标签体检失败：{e}")
        try:
            n = self.retry_quota()
            if n:
                log.info(f"[quota] 昨天因为外部模型调用次数用完而没处理的 {n} 条，已重新排队")
        except Exception as e:
            log.error(f"[quota] 重新排队失败：{e}")

    def retry_quota(self) -> int:
        """日期变了之后，把因为每日上限失败的条目重新排队。一天只做一次（meta.quota_retry_day）。返回排了几条。"""
        from . import usage, webadmin
        today = usage.day()
        if self.store.meta_get("quota_retry_day") == today:
            return 0
        n = 0
        for r in self.store.list("failed"):
            if (r["error"] or "").startswith(usage.QUOTA_PREFIX):
                try:
                    webadmin.retry_item(self, {"name": "quota"}, r["id"])
                    n += 1
                except KBError:
                    pass                      # 原文件不在了之类：留着，让人处理
        self.store.meta_set("quota_retry_day", today)      # 排完再记：中途出错的话今天还会再试（T88）
        return n

    def _loop(self, sync: bool) -> None:
        wake = self._wake_sync if sync else self._wake
        name = "sync" if sync else "queue"
        while True:
            try:
                self._loop_once(sync, wake)
                self.loop_errors.pop(name, None)
            except (Exception, SystemExit) as e:      # 取任务、记结果、定时清理出了错（状态库被占、盘满、哪里调了 sys.exit）：等一会儿再来，线程不能退
                n = self.loop_errors.get(name, (0, ""))[0] + 1
                self.loop_errors[name] = (n, f"{type(e).__name__}: {e}"[:200])
                if n in (1, 10) or n % 100 == 0:
                    log.error(f"[{name}] 后台线程出错（连着第 {n} 次）：{type(e).__name__}: {e}；{self.LOOP_RETRY} 秒后再试")
                time.sleep(self.LOOP_RETRY)

    LOOP_RETRY = 5

    def _loop_once(self, sync: bool, wake: threading.Event) -> None:
        row = self.store.queue_next(sync=sync)
        if not row:
            if not sync and time.time() - self._cleaned > 3600:
                self._housekeeping()
            wake.wait(5)
            wake.clear()
            return
        try:
            self._run_task(row)
        except Exception as e:
            log.error(f"[queue] 任务 {row['id']} 失败：{type(e).__name__}: {e}")
            self.store.queue_update(row["id"], json.dumps({"error": str(e) if isinstance(e, KBError) else f"{type(e).__name__}: {e}"},
                                                          ensure_ascii=False), "failed")

    def _run_task(self, row: Any) -> None:
        from . import __main__ as cli
        qid, kind, o = row["id"], row["kind"], json.loads(row["opts"] or "{}")

        def save(results: list[dict[str, Any]], total: int, status: str | None = None) -> None:
            self.store.queue_update(qid, json.dumps({"results": results, "total": total}, ensure_ascii=False), status)

        if kind == "sync":
            with self.syncing():
                rc = cli.cmd_sync(self.cfg, self.store, None)
            self.store.queue_update(qid, json.dumps({"rc": rc}), "done" if rc == 0 else "failed")
            return
        if kind == "publish":
            from . import mirror
            with self.syncing():
                res = mirror.publish(self.cfg, self.store)
            self.store.queue_update(qid, json.dumps({"rc": 0, "message": res["message"]}, ensure_ascii=False), "done")
            return
        if kind == "backup":                       # 写入锁只在拍快照、列清单时拿一下，打包不挡别的写入（T80）
            from . import backup
            res = backup.create(self.cfg, self.store, lock=self.writing)
            bad = res.get("verified") is False              # 验证没过：任务记为失败，包留着
            self.store.queue_update(qid, json.dumps({"rc": 1 if bad else 0, "message": res["message"]}, ensure_ascii=False),
                                    "failed" if bad else "done")
            return
        with self.writing():
            if kind == "add":
                pre, pf = None, o.get("prefetched_file")
                if pf:
                    try:
                        pre = Path(pf).read_bytes()
                    except OSError:
                        pre = None           # 文件丢了：退回到由中心机自己抓取
                results, lists = self._run_add(row["source"], o, pre, progress=save)
                save(results, len(results), "done")
                if pf:                           # 记完“做完了”再删浏览器送来的那份：中间被杀的话重启后还能照原样重做（T88）
                    Path(pf).unlink(missing_ok=True)
                if not convert.is_url(row["source"]):
                    self._drop_upload(row["source"], results)
                if lists or any(r["status"] == "archived" for r in results):
                    self.schedule_sync()
                shown = "（私密内容）" if o.get("private") or any(r.get("privacy") == "local" or r.get("status") == "blocked_private" for r in results) \
                    else convert.bare_url(row["label"]) if convert.is_url(row["label"] or "") else row["label"]
                log.info(f"[add] {row['device']}: {shown} → "
                      f"{collections.Counter(r['status'] for r in results).most_common()}")
            elif kind == "linkinfo":
                from . import quick
                res = quick.enrich_link(self.cfg, self.store, o)       # 外层已经拿着写入锁
                self.store.queue_update(qid, json.dumps(res, ensure_ascii=False), "done")
                if res["results"][0]["summary"] or res["results"][0]["tags"]:
                    self.schedule_sync()
            elif kind == "refresh":
                ns = argparse.Namespace(full=bool(o.get("full")), type=o.get("type") or "repo",
                                        older_than=o.get("older_than"), limit=o.get("limit"), touched=1)
                rc = cli.cmd_refresh(self.cfg, self.store, ns)
                self.store.queue_update(qid, json.dumps({"rc": rc}), "done" if rc == 0 else "failed")
                if ns.touched:
                    self.schedule_sync()
            else:
                self.store.queue_update(qid, json.dumps({"error": f"未知的任务类型 {kind}"}), "failed")

    def schedule_sync(self) -> None:
        """有新文档入库后，空闲一段时间再自动运行一次 kb sync，这样连续提交只同步一次。"""
        delay = int(self.scfg.get("auto_sync_seconds", 60))
        if delay <= 0:
            return
        with self._lock:
            if self._sync_timer:
                self._sync_timer.cancel()
            self._sync_timer = threading.Timer(delay, self._sync)
            self._sync_timer.daemon = True
            self._sync_timer.start()

    def _sync(self) -> None:
        from . import __main__ as cli
        with self._lock:                           # 已经有一次在等上一次同步做完：不再排第二个（T90；以前攒几个就接着空跑几遍）
            if self._sync_waiting:
                return
            self._sync_waiting = True
        try:
            with self.syncing():                   # 不必等入库队列清空：同步期间入库的文档由下一次同步带上
                self._sync_waiting = False         # 开始做了：之后入库的要再来一次，可以再等一个
                try:
                    cli.cmd_sync(self.cfg, self.store, None)
                except Exception as e:
                    log.error(f"[sync] 失败：{e}")
        finally:
            self._sync_waiting = False


HEAD_PROBE = 65536


def utf8_html(html: str) -> bytes:
    """浏览器送来的页面内容是文本，这里统一存成 UTF-8，并把页面里的编码声明改成 UTF-8，
    否则原页面声明 GBK 或没有声明时，后面的转换会按错误的编码去读。"""
    # 编码声明只会在开头：只看前 64 KB，标签里的字数也有上限。不然一串没有“>”的“<meta ”会让正则反复扫到文末（T78）
    head, rest = html[:HEAD_PROBE], html[HEAD_PROBE:]
    head = re.sub(r"<meta\b[^>]{0,400}?charset[^>]{0,400}>", "", head, flags=re.IGNORECASE)
    tag = '<meta charset="utf-8">'
    head, n = re.subn(r"(<head\b[^>]{0,2000}>)", lambda m: m.group(1) + tag, head, count=1, flags=re.IGNORECASE)
    return ((head if n else tag + head) + rest).encode("utf-8")


def task_view(r: Any, private: bool = True, cfg: Any = None) -> dict[str, Any]:
    """一条任务给调用方看的样子。private=False（没有私密权限的管理员）：私密的任务不给标题、路径和来源（T84）。"""
    res = json.loads(r["result"]) if r["result"] else {}
    results, label = res.get("results") or [], r["label"]
    try:
        opts = json.loads(r["opts"] or "{}")
    except (ValueError, TypeError, IndexError, KeyError):
        opts = {}
    # “仅本地”分类的、搁置成“私密未处理”的也算私密：前一种排队时还没有结果，后一种的结果里不带 privacy（T87）
    local_cat = cfg is not None and isinstance(opts.get("category"), str) and cfg.local_only(opts["category"])
    if not private and (opts.get("private") or local_cat or any(
            isinstance(x, dict) and (x.get("privacy") == "local" or x.get("private") or x.get("status") == "blocked_private") for x in results)):
        label = "（私密内容）"
        results = [{k: x.get(k) for k in ("id", "status", "privacy") if x.get(k) is not None} if isinstance(x, dict) else {} for x in results]
    return {"id": r["id"], "kind": r["kind"], "label": label, "status": r["status"], "device": r["device"],
            "created_at": r["created_at"], "finished_at": r["finished_at"], "results": results,
            "total": res.get("total"), "error": res.get("error"), "rc": res.get("rc"), "message": res.get("message")}


UPLOAD_MIN_RATE = 20 * 1024            # 上传最慢也得有这个速度（字节每秒），不然算超时
SESSION_BODY_MAX = 65536               # 登录的请求体：只有一个令牌
MCP_BATCH_MAX = 50                     # 一个 MCP 请求里最多几条消息
BUSY = json.dumps({"error": "服务器正忙，连接太多，稍后再试", "code": "unavailable"}, ensure_ascii=False).encode("utf-8")


class Server(ThreadingHTTPServer):
    """同时开着的连接有上限（[serve] max_connections，默认 128）：到了上限的新连接直接回 503 关掉，
    不再为它起线程。以前每个连接一个线程、没有上限，开几百个不说话的连接就能把服务占满（T78）。"""
    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler], max_connections: int = 128) -> None:
        if ":" in str(address[0]):                # ::1、Tailscale 的 v6 地址：以前报一句英文的 gaierror 就退了（T91）
            self.address_family = socket.AF_INET6
        super().__init__(address, handler)
        self.max_connections = max(1, int(max_connections))
        self._slots = threading.BoundedSemaphore(self.max_connections)
        self.refused = 0
        # 还没把请求头发完的连接 → 最晚到什么时候（T84）。套接字的超时只管每一次读：每 25 秒喂 1 个字节，
        # 一个连接能一直占着；占满 max_connections 个，别人就都是 503。到期的由下面这个线程直接关掉。
        self.pending: dict[Any, float] = {}
        threading.Thread(target=self._reap, daemon=True, name="kb-header-deadline").start()

    def _reap(self) -> None:
        while True:
            time.sleep(1)
            now = time.monotonic()
            for sock, until in list(self.pending.items()):
                if until < now:
                    self.pending.pop(sock, None)
                    try:
                        sock.shutdown(socket.SHUT_RDWR)       # 读的那头马上醒来、收尾、让出名额
                    except OSError:
                        pass

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._slots.acquire(blocking=False):
            self.refused += 1
            try:
                request.settimeout(2)
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json; charset=utf-8\r\n"
                                b"Retry-After: 2\r\nConnection: close\r\nContent-Length: " + str(len(BUSY)).encode() + b"\r\n\r\n" + BUSY)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


_STATIC_CACHE: dict[str, tuple[tuple[int, int], bytes, bytes | None, str]] = {}


def static_file(name: str, ctype: str) -> tuple[bytes, bytes | None, str]:
    """网页的一个静态文件：（内容，压好的内容或 None，ETag）。按修改时间和大小记着，文件换了（升级）才重读、重压。
    文字类的才压；压了没小多少的（图片、很小的文件）不压。"""
    p = WEB_DIR / name
    st = p.stat()
    sig = (st.st_mtime_ns, st.st_size)
    hit = _STATIC_CACHE.get(name)
    if hit and hit[0] == sig:
        return hit[1], hit[2], hit[3]
    data = p.read_bytes()
    packed = None
    if ctype.startswith(("text/", "application/manifest", "image/svg")) and len(data) >= 1024:
        packed = gzip.compress(data, 6, mtime=0)
        if len(packed) > len(data) * 0.9:
            packed = None
    etag = '"' + hashlib.sha256(data).hexdigest()[:20] + '"'
    _STATIC_CACHE[name] = (sig, data, packed, etag)
    return data, packed, etag


# ---- 路由表（T82）----
# 登录之后的接口一行一个：方法、路径的正则、处理函数。处理函数拿 (h, app, who, q, m)：h 是这次请求的 Handler（读正文、看请求头），
# m 是路径的匹配结果；返回要发回去的字典，或者 SENT（自己已经把响应发了）。
# 以前是 _handle 里一长串 if/elif。路径对上了、方法不对的回 405 和 Allow 头（以前是 404）。
SENT: Any = object()
ROUTES: list[tuple[frozenset[str], re.Pattern[str], Any]] = []
OPEN_ROUTES = {"/v1/health": "GET", "/v1/session": "DELETE, POST", "/mcp": "POST"}     # 登录之前就分发掉的那几个，只在算 405 时用
ID = "[0-9a-f]{4,10}"


def api(methods: str, pattern: str) -> Any:
    def deco(fn: Any) -> Any:
        ROUTES.append((frozenset(methods.split()), re.compile(pattern), fn))
        return fn
    return deco


def dispatch(h: Any, app: App, who: dict[str, Any], method: str, path: str, q: dict[str, str]) -> tuple[Any, dict[str, str] | None]:
    """找到处理函数并调用。返回（要发回去的字典或 SENT，额外的响应头）。"""
    allowed: set[str] = set()
    for methods, pattern, fn in ROUTES:
        m = pattern.fullmatch(path)
        if not m:
            continue
        if method not in methods:
            allowed |= methods
            continue
        key = h.headers.get("Idempotency-Key")
        if method == "POST" and path in IDEM_PATHS and key is not None:
            h._body()                                # 先读正文：重放时不调处理函数，正文也不能留在连接上
            out, replay = app.idempotent(who, path, key or "", lambda: fn(h, app, who, q, m))
            return out, ({"Idempotent-Replay": "true"} if replay else None)
        return fn(h, app, who, q, m), None
    if path in OPEN_ROUTES:
        allowed |= set(OPEN_ROUTES[path].split(", "))
    if allowed:
        e = KBError(f"这个地址不接受 {method}，可以用 {'、'.join(sorted(allowed))}", 405)
        e.allow = ", ".join(sorted(allowed))
        raise e
    raise KBError("没有这个接口", 404)


@api("GET", "/v1/me")
def _r_me(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return {**who, "version": __version__, "categories": search.topics(app.cfg, app.store),
            "max_upload_mb": int(app.scfg.get("max_upload_mb", 30)),
            "auto_sync_seconds": int(app.scfg.get("auto_sync_seconds", 60)), "counts": app.my_counts(who),
            "trash_days": trash.keep_days(app.cfg),
            "case_sensitive_tags": sorted(tagmod.case_sensitive(app.cfg))}   # T44：网页和扩展认标签用


@api("GET", "/v1/recent")
def _r_recent(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.recent(who, q)


@api("GET DELETE", f"/v1/items/({ID})")
def _r_item(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.item(who, h.command, m.group(1), {})


@api("POST", f"/v1/items/({ID})/edit")
def _r_item_edit(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.item(who, "POST", m.group(1), h._body())


@api("POST", "/v1/items/([0-9a-f]{10})/restore")
def _r_item_restore(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.restore(who, m.group(1))


@api("GET", f"/v1/items/({ID})/related")
def _r_item_related(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    # ?private=0/1：命令行和 MCP 明说要不要私密的（没加 --allow-private 的 kb mcp 不能凭令牌的权限拿到私密文档的标题，T87）；
    # 网页不带这个参数，照令牌的权限来
    private = None if q.get("private") is None else q.get("private") in ("1", "true")
    return app.related(who, m.group(1), num(q.get("n"), 5, "n"), private)


@api("GET", f"/v1/items/({ID})/versions(?:/([0-9]{{8}}-[0-9]{{6}}(?:-[0-9]+)?))?")
def _r_item_versions(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.item_versions(who, m.group(1), m.group(2))


@api("GET", f"/v1/items/({ID})/assets/([^/]+)")
def _r_item_asset(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    f, ctype = app.asset(who, m.group(1), m.group(2))
    h._file(f, ctype)
    return SENT


@api("POST", f"/v1/items/({ID})/release")
def _r_item_release(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    # 提交的人自己决定被拦下的内容怎么处理：不外发、打码、放行或丢弃
    res = app.release(who, m.group(1), str(h._body().get("action") or ""))
    return {k: res[k] for k in ("id", "status", "message", "category", "privacy", "title", "reasons", "trashed") if res.get(k) is not None}


@api("POST", "/v1/find")
def _r_find(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.find(who, h._body())


@api("GET", "/v1/docs/(.*)")
def _r_docs(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    if q.get("private") in ("1", "true"):        # 私密文档的路径里常带标题：访问日志里不写（T90）
        h.log_path = "/v1/docs/（私密）"
    return app.read(who, m.group(1), q)


@api("GET", "/v1/topics")
def _r_topics(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    app.need(who, "read")
    return {"topics": search.topics(app.cfg, app.store)}


@api("GET", "/v1/review")
def _r_review(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.review(who, q)


@api("GET", "/v1/(repos|links)")
def _r_browse(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    from . import browse
    private = q.get("private") in ("1", "true")
    app.need(who, "read", private)
    page = {"n": num(q.get("n"), 50, "n"), "offset": num(q.get("offset"), 0, "offset"), "private": private}
    if m.group(1) == "repos":
        return browse.repos(app.cfg, app.store, q=q.get("q") or "", category=q.get("category") or "",
                            language=q.get("language") or "", sort=q.get("sort") or "stars", **page)
    return browse.links(app.cfg, app.store, q=q.get("q") or "", domain=q.get("domain") or "", **page)


@api("GET", "/v1/tags")
def _r_tags(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    app.need(who, "read")
    idx = tagmod.load_index(app.cfg, app.store, fresh=True)
    return tagmod.listing(app.cfg, idx if who["allow_private"] else idx.public(app.store.private_ids()), q=q.get("q") or "",
                          category=q.get("category") or "", sort=q.get("sort") or "count",
                          limit=num(q.get("limit"), 200, "limit"), offset=num(q.get("offset"), 0, "offset"))


@api("GET POST DELETE", "/v1/vault(/[0-9a-z/]{0,40})?")
def _r_vault(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.vault(who, h.command, m.group(1) or "", q, h._body() if h.command == "POST" else {})


@api("GET POST DELETE", "/v1/reminders(/[0-9a-z]{0,10})?")
def _r_reminders(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.reminders(who, h.command, (m.group(1) or "")[1:], q, h._body() if h.command == "POST" else {})


@api("POST", "/v1/import/preview")
def _r_import_preview(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.import_preview(who, h._body())


@api("POST", "/v1/add")
def _r_add(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.add(who, h._body())


@api("GET", "/v1/jobs/(.*)")
def _r_job(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.job(who, m.group(1))


@api("GET", "/v1/status")
def _r_status(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    return app.status(who)


@api("GET POST PUT DELETE", "/v1/admin/(.*)")
def _r_admin(h: Any, app: App, who: dict[str, Any], q: dict[str, str], m: Any) -> Any:
    from . import webadmin
    app.need(who, "admin")
    body = h._body() if h.command in ("POST", "PUT", "DELETE") and h._length() else {}
    return webadmin.route(app, who, h.command, m.group(1), q, body)


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:

    class Handler(BaseHTTPRequestHandler):
        server_version = f"kb/{__version__}"
        protocol_version = "HTTP/1.1"
        # 套接字上每一次读写最多等这么久：半截的请求头、不说话的长连接到时就关（T78；以前没有超时，线程一直占着）
        timeout = float(app.scfg.get("request_timeout", 30))

        def log_message(self, *a: Any) -> None:      # 默认日志会打印完整请求行，这里自己记
            pass

        def handle_one_request(self) -> None:        # 从等请求行到读完请求头，一共最多 timeout 秒（见 Server.pending）
            pending = getattr(self.server, "pending", None)
            if pending is not None:
                pending[self.connection] = time.monotonic() + self.timeout
            try:
                super().handle_one_request()
            finally:
                if pending is not None:
                    pending.pop(self.connection, None)

        def parse_request(self) -> bool:
            ok = super().parse_request()             # 请求头读完了：后面读请求体有它自己的期限（_read）
            pending = getattr(self.server, "pending", None)
            if pending is not None:
                pending.pop(self.connection, None)
            return ok

        def _ip(self) -> str:
            if app.scfg.get("trust_proxy"):
                fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip()
                if fwd:
                    return fwd
            return self.client_address[0]

        def _length(self) -> int:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise KBError("Content-Length 不是数字") from None
            if n < 0:
                raise KBError("Content-Length 不是数字")
            return n

        def _read(self, n: int) -> bytes:
            """读 n 个字节的正文。整段有期限：超时秒数加上按最慢 20 KB/s 算的时间，一个字节一个字节喂的到时就断（T78）。"""
            self._consumed = True
            if n <= 0:
                return b""
            deadline = time.monotonic() + self.timeout + n / UPLOAD_MIN_RATE
            parts, left = [], n
            try:
                while left:
                    chunk = self.rfile.read1(min(left, 65536))
                    if not chunk:
                        break
                    parts.append(chunk)
                    left -= len(chunk)
                    if left and time.monotonic() > deadline:
                        raise TimeoutError
            except (TimeoutError, OSError):
                self.close_connection = True
                raise KBError("请求体没有在限定时间内传完", 408) from None
            return b"".join(parts)

        def _leftover(self) -> bool:
            """请求体还没读（比如还没读就因为没权限被拒绝了）。长连接上不读掉它，剩下的字节会被当成下一个请求；
            所以这种情况回完就关连接，不去读一段可能很大、也不打算用的内容。"""
            if getattr(self, "_consumed", False):
                return False
            if self.headers.get("Transfer-Encoding"):
                return True
            try:
                return int(self.headers.get("Content-Length") or 0) != 0
            except ValueError:
                return True

        def _close_if_unread(self) -> None:
            if self._leftover() or getattr(self, "_drop", False):
                self.close_connection = True
                self.send_header("Connection", "close")

        def _send(self, code: int, obj: dict[str, Any], cookie: str | None = None, headers: dict[str, str] | None = None) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8", errors="backslashreplace")    # 编不出来的字符不能让响应发不出去
            self.send_response(code)
            self._close_if_unread()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if cookie is not None:
                self.send_header("Set-Cookie", cookie)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _file(self, path: Path, ctype: str) -> None:
            data = path.read_bytes()
            self.send_response(200)
            self._close_if_unread()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")     # 就算被直接打开，也只是一张图
            self.end_headers()
            self.wfile.write(data)

        def _static(self, path: str) -> bool:
            if not app.scfg.get("web", True) or path not in STATIC:
                return False
            name, ctype = STATIC[path]
            data, packed, etag = static_file(name, ctype)
            # no-cache 是“每次都来问一下”：带着上次的 ETag 来问，没变就回 304，不再把几百 KB 重发一遍（T83）
            same = etag in [x.strip().removeprefix("W/") for x in (self.headers.get("If-None-Match") or "").split(",")]
            gz = packed is not None and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            body = b"" if same else (packed if gz else data)
            self.send_response(304 if same else 200)
            self.send_header("Content-Type", ctype)
            if not same:
                self.send_header("Content-Length", str(len(body)))
                if gz:
                    self.send_header("Content-Encoding", "gzip")
            self.send_header("ETag", "W/" + etag)        # 弱校验：压没压缩是同一份内容
            if packed is not None:
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Cache-Control", "no-cache")
            self._close_if_unread()
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
            return True

        def _share(self, method: str, q: dict[str, str]) -> None:
            """手机“分享”菜单的落点。通常由页面的后台脚本接住；它没生效时（刚安装、被清理）由这里兜底：
            只取出标题、文字和链接，转到首页预填好，文件则丢弃。这里不写入任何东西，所以不需要登录。"""
            fields = {k: q.get(k, "") for k in ("title", "text", "url")}
            app.share_ok(self._ip())
            if method == "POST":
                n = self._length()
                # 这里不用登录，又要把整个请求体读进内存：上限定得比上传小得多。分享来的文件反正是丢弃的
                if n > min(12, int(app.scfg.get("max_upload_mb", 30))) * 1024 * 1024:
                    raise KBError("分享的内容太大（上限 12 MB）。大文件请打开知识库网页后再添加", 413)
                raw = self._read(n)
                ctype = self.headers.get("Content-Type") or ""
                if ctype.startswith("multipart/form-data"):
                    from email.parser import BytesParser
                    msg = BytesParser().parsebytes(b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + raw)
                    for part in msg.get_payload() if msg.is_multipart() else []:
                        name = part.get_param("name", header="content-disposition")
                        if name in fields and part.get_filename() is None:
                            fields[name] = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
                else:
                    form = urllib.parse.parse_qs(raw.decode("utf-8", "replace"))
                    fields.update({k: form[k][0] for k in fields if form.get(k)})
            query = urllib.parse.urlencode({"share": "1", **{k: v[:4000] for k, v in fields.items() if v}})
            self.send_response(303)
            self._close_if_unread()
            self.send_header("Location", "/?" + query)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _body(self, limit: int = 0) -> dict[str, Any]:
            """limit：这个接口自己的上限（字节）。登录只收一个令牌，不用给它留上传那么大的地方。"""
            if self._json is not None:               # 这个请求的正文已经读过了（带幂等键的请求先读正文再分发）
                return self._json
            max_bytes = limit or int(app.scfg.get("max_upload_mb", 30)) * 1024 * 1024 * 4 // 3 + 65536
            n = self._length()
            if n > max_bytes:
                raise KBError("请求体过大" + ("" if limit else f"（上限 {app.scfg.get('max_upload_mb', 30)} MB）"), 413)
            raw = self._read(n) or b"{}"
            try:
                obj = json.loads(raw)
                if re.search(rb"\\u[dD][89a-fA-F]", raw):      # 写了 \ud83d 这样的转义：成对的没事，落单的存不了也发不回去
                    json.dumps(obj, ensure_ascii=False).encode("utf-8")
            except UnicodeEncodeError:
                raise KBError("请求里有写了一半的字符（落单的代理字符），改掉再发") from None
            except RecursionError:
                raise KBError("请求体里的 JSON 套得太深") from None
            except ValueError:
                raise KBError("请求体不是合法的 JSON") from None
            if not isinstance(obj, dict):
                raise KBError("请求体必须是 JSON 对象")
            self._json = obj
            return obj

        def _session_id(self) -> str | None:
            m = re.search(rf"(?:^|;\s*){COOKIE}=([\w-]+)", self.headers.get("Cookie") or "")
            return m.group(1) if m else None

        def _cookie(self, value: str, max_age: int) -> str:
            secure = "; Secure" if (self.headers.get("X-Forwarded-Proto") == "https"
                                    or app.scfg.get("cookie_secure")) else ""
            return f"{COOKIE}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

        def _auth(self, method: str) -> dict[str, Any]:
            header = self.headers.get("Authorization")
            if not header and method != "GET":
                # 用登录会话发起的修改请求必须带自定义请求头并且同源：别的网站无法伪造
                origin = self.headers.get("Origin")
                if self.headers.get("X-KB-Request") != "1" or \
                        (origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host")):
                    raise KBError("请求来源不被接受", 403)
            return app.auth(header, None if header else self._session_id())

        def _mcp(self, who: dict[str, Any]) -> None:
            """MCP 的 HTTP 接法：每个请求一条（或一组）JSON-RPC 消息，直接以 JSON 回复，不保持会话。"""
            from . import mcp

            def read(ref: str, start: int | None, count: int | None, raw: bool, private: bool) -> dict:
                q = {"from": str(start or ""), "count": str(count or ""), "raw": "1" if raw else "",
                     "private": "1" if private else ""}
                return app.read(who, ref, {k: v for k, v in q.items() if v})

            backend = mcp.Backend(
                lambda **kw: app.find(who, kw), read, lambda: search.topics(app.cfg, app.store),
                allow_private=bool(who["allow_private"]),
                related=lambda ref, n, private: app.related(who, ref, n, private)["items"])
            n = self._length()
            if n > 1024 * 1024:
                raise KBError("请求太大", 413)
            try:
                msg = json.loads(self._read(n) or b"null")
            except (ValueError, RecursionError):
                return self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            if isinstance(msg, list):
                if len(msg) > MCP_BATCH_MAX:
                    raise KBError(f"一个请求里最多 {MCP_BATCH_MAX} 条消息", 413)
                replies, calls = [], 0
                for m in msg:
                    if isinstance(m, dict) and m.get("method") == "tools/call":
                        calls += 1
                        if calls > 1:                # 第一次已经在认证时记过了；后面的每一次各记一次，超了的那几条各自报错
                            try:
                                app.hit(who["name"])
                            except KBError as e:
                                if "id" in m:
                                    replies.append({"jsonrpc": "2.0", "id": m.get("id"), "error": {"code": -32000, "message": str(e)}})
                                continue
                    r = mcp.handle(m, backend)
                    if r is not None:
                        replies.append(r)
                reply: Any = replies or None
            else:
                reply = mcp.handle(msg, backend)
            if reply is None:                        # 只有通知：按协议回 202，没有正文
                self.send_response(202)
                self._close_if_unread()
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._send(200, reply)

        def _handle(self, method: str) -> None:
            try:
                u = urllib.parse.urlsplit(self.path)
                path = urllib.parse.unquote(u.path).rstrip("/") or "/"
                q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            except ValueError:                       # http://[::1/… 这样写坏的地址：以前连接直接断掉，日志里一整段栈（T87）
                self._consumed, self._drop, self._json = False, True, None
                self.close_connection = True
                return self._send(400, {"error": "请求的地址不合法", "code": "bad_request"})
            who_name, code = "-", 200
            self._consumed = False
            self._drop = False
            self._json = None
            try:
                if self.headers.get("Transfer-Encoding"):
                    # 不认分块传输：正文多长要先说。不拒掉的话，分块的那些字节会留在连接上被当成下一个请求（T78）
                    self._drop = self.close_connection = True
                    raise KBError("不支持分块传输（Transfer-Encoding），请带 Content-Length", 411)
                if method == "GET" and self._static(path):
                    return
                if path == "/share" and method in ("GET", "POST") and app.scfg.get("web", True):
                    return self._share(method, q)
                if method == "GET" and path == "/v1/health":
                    return self._send(200, {"ok": True, "version": __version__})
                if path == "/v1/session" and method == "POST":
                    if self.headers.get("X-KB-Request") != "1":
                        raise KBError("请求来源不被接受", 403)
                    sid, who = app.login(str(self._body(SESSION_BODY_MAX).get("token") or ""), self._ip())
                    who_name = who["name"]
                    days = float(app.scfg.get("session_days", 30))
                    return self._send(200, who, self._cookie(sid, int(days * 86400)))
                if path == "/v1/session" and method == "DELETE":
                    sid = self._session_id()
                    if sid:
                        app.store.session_del(hashlib.sha256(sid.encode()).hexdigest())
                    return self._send(200, {"ok": True}, self._cookie("", 0))
                if path == "/mcp":
                    if method != "POST":             # 不提供服务器主动推送的流
                        e405 = KBError("这个地址只接受 POST", 405)
                        e405.allow = "POST"
                        raise e405
                    if not self.headers.get("Authorization"):
                        raise KBError("需要在 Authorization 请求头里带访问令牌", 401)
                    who = self._auth(method)
                    who_name = who["name"]
                    app.need(who, "read")
                    return self._mcp(who)
                who = self._auth(method)
                who_name = who["name"]
                out, headers = dispatch(self, app, who, method, path, q)
                if out is SENT:
                    return
                self._send(200, out, headers=headers)
            except KBError as e:
                code = e.code
                extra = {"Allow": e.allow} if getattr(e, "allow", "") else {}
                if getattr(e, "retry_after", 0):
                    extra["Retry-After"] = str(e.retry_after)
                self._send(e.code, {"error": str(e), "code": search.error_name(e)}, headers=extra or None)
            except Exception as e:                   # 不把内部细节返回给调用方
                code = 500
                log.error(f"[error] {type(e).__name__}: {e}")
                self._send(500, {"error": "服务器内部错误", "code": "internal"})
            finally:
                if path not in STATIC:
                    shown = "".join(c if c.isprintable() else f"\\x{ord(c):02x}" for c in (self.__dict__.pop("log_path", "") or path))[:300]   # 路径里的换行不能造出一行假日志
                    log.info(f"{time.strftime('%H:%M:%S')} {who_name} {method} {shown} {code}")

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_PUT(self) -> None:
            self._handle("PUT")

        def do_DELETE(self) -> None:
            self._handle("DELETE")

    return Handler


def serve(cfg: Config, store: Store, host: str, port: int, allow_internal_fetch: bool = False, log_level: str = "") -> int:
    level = (log_level or "info").lower()
    if level not in LOG_LEVELS:
        raise KBError(f"日志级别只能是 {'、'.join(LOG_LEVELS)}，现在是 {level}")
    log.setLevel(getattr(logging, level.upper()))
    app = App(cfg, store)
    fetch.GUARD_INTERNAL = not allow_internal_fetch
    tokens = store.token_list()
    print(f"kb serve {__version__}：http://{host}:{port}（令牌 {len(tokens)} 个）")
    if app.scfg.get("web", True):
        print(f"  网页入口：http://{host}:{port}/ ，用令牌登录。")
        if not any(t["scope"] == "admin" for t in tokens):
            print("  还没有管理权限的令牌：运行 kb token add web --scope admin 生成一个，用它登录才能进后台。")
    elif not tokens:
        print("  还没有令牌：先运行 kb token add <设备名> 生成一个，否则所有请求都会被拒绝。")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("  提示：这个地址能被其他机器访问。请确认它是 Tailscale/WireGuard 的地址，或前面有 HTTPS 反向代理；"
              "不要直接暴露在公网的明文 HTTP 上。")
    ext = cfg.llm("external")
    if ext and llm_key_missing(ext):
        from .llm import no_key_where
        print(f"  警告：没有外部模型的密钥（{no_key_where(ext.get('api_key_env') or '')}）。"
              "存整页、文件和笔记会失败；收藏网址、备忘、提醒、保险箱和查找照常能用。")
    if cfg.no_local_model_warning():
        print("  警告：" + cfg.no_local_model_warning())
    from .manage import unsealed
    left = unsealed(cfg, app.store)
    if left:
        print(f"  警告：“仅本地”分类里有 {sum(left.values())} 篇还没有标成私密（{'、'.join(left)}；分类改成仅本地之前入库的），"
              "它们还在普通检索里。在后台“分类”页点“标成私密”，或者运行 kb doctor --fix。")
    # 先占住这个库、绑上端口，再起队列线程：以前第二个 kb serve（端口被占，马上退出）在退出前会把第一个服务
    # 正在做的任务改回排队、甚至取走一个再也没人做（T88）
    from .manage import serve_lock
    alive = serve_lock(cfg.path("state").parent)
    if alive is None:
        raise KBError("这个知识库已经有一个 kb serve 在运行。先停掉它；要换端口就改了端口再启动这一个")
    httpd = Server((host, port), make_handler(app), int(app.scfg.get("max_connections", 128)))
    threading.Thread(target=app.worker, daemon=True, name="kb-queue").start()
    httpd.daemon_threads = True
    own_daemon = False
    if cfg["qmd"].get("daemon", True) and shutil.which("qmd"):
        from . import qmdd
        try:
            own_daemon = qmdd.info(cfg) is None
            st = qmdd.start(cfg)
            print(f"  常驻 QMD：已就绪（只在本机 127.0.0.1:{st['port']}），语义检索不用每次加载模型。")
            threading.Thread(target=qmdd.warm, args=(cfg,), daemon=True, name="kb-qmd-warm").start()
        except RuntimeError as e:
            own_daemon = False
            print(f"  常驻 QMD 没有启动（{e}）；语义检索退回命令行方式，较慢。")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()
        if own_daemon:
            qmdd.stop(cfg)
        if hasattr(alive, "close"):
            alive.close()
    return 0
