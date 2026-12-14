"""常驻 QMD：让 QMD 留在后台，语义检索不用每次重新启动进程、重新加载向量模型。

QMD 自带一个 HTTP 服务（qmd mcp --http），其中 POST /query 接受结构化查询。kb 把它当作只在本机使用的
后台进程：只监听 127.0.0.1，不对外；对外的入口仍然只有 kb serve。

谁来启动它：
  - kb serve 启动时自动带起（[qmd] daemon = true，默认），退出时一并停掉；
  - 不运行 kb serve 的机器（单机使用，或 Git 镜像模式的客户端）用 kb daemon start / stop / status。

kb find 发现它在运行就走它，否则退回命令行方式，结果格式相同。
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .config import Config


def state_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "qmd-daemon.json"


def log_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "qmd-daemon.log"


def port_of(cfg: Config) -> int:
    return int(cfg["qmd"].get("daemon_port", 8182))


def _alive(pid: int) -> bool:
    if os.name == "nt":                     # Windows 上 os.kill(pid, 0) 不是“看一眼”，是结束那个进程：只靠端口通不通判断（T91）
        return True
    try:
        os.kill(pid, 0)
    except (OSError, ValueError):
        return False
    try:                                    # 进程号可能已被别的程序占用：能看到命令行时确认它是 qmd
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes()
        return b"qmd" in cmd
    except OSError:
        pass
    try:                                    # 没有 /proc 的系统（macOS）：问 ps（T91；以前只要进程号活着就算数）
        out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=5).stdout
        return "qmd" in out
    except (OSError, subprocess.SubprocessError):
        return True


def _health(port: int, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            return json.loads(r.read()).get("status") == "ok"
    except (OSError, ValueError):
        return False


def info(cfg: Config) -> dict[str, Any] | None:
    """返回正在为这个知识库服务的后台进程 {port, pid, started}；没有则返回 None。

    只认自己记录在案的进程：同一端口上别的 QMD 服务（比如为另一个索引启动的）不会被误用。
    """
    try:
        st = json.loads(state_file(cfg).read_text(encoding="utf-8"))
        if _alive(int(st["pid"])):
            return st
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def start(cfg: Config, wait: float = 40.0) -> dict[str, Any]:
    """启动后台进程并等它就绪。已经在运行时直接返回。失败时抛出 RuntimeError。"""
    st = info(cfg)
    if st and _health(st["port"]):
        return st
    port = port_of(cfg)
    with socket.socket() as s:
        s.settimeout(0.5)
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise RuntimeError(f"端口 {port} 已被别的程序占用；在 kb.toml 的 [qmd] 里换一个 daemon_port")
    state_file(cfg).parent.mkdir(parents=True, exist_ok=True)
    log = open(log_file(cfg), "ab")
    try:
        proc = subprocess.Popen(["qmd", "mcp", "--http", "--port", str(port)], cwd=cfg.root,
                                env={**os.environ, "PWD": str(cfg.root)}, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=log, start_new_session=True)
    except OSError as e:
        raise RuntimeError(f"启动 qmd 失败：{e}") from None
    finally:
        log.close()
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"qmd 后台进程启动后退出了，日志见 {log_file(cfg)}")
        if _health(port, 0.5):
            st = {"port": port, "pid": proc.pid, "started": int(time.time())}
            state_file(cfg).write_text(json.dumps(st), encoding="utf-8")
            return st
        time.sleep(0.3)
    proc.terminate()
    raise RuntimeError(f"qmd 后台进程 {int(wait)} 秒内没有就绪，日志见 {log_file(cfg)}")


def stop(cfg: Config) -> bool:
    st = info(cfg)
    try:
        state_file(cfg).unlink()
    except OSError:
        pass
    if not st:
        return False
    if not _alive(int(st["pid"])):             # 进程号已经是别人的了：只删状态文件，不发信号
        return False
    try:
        os.kill(int(st["pid"]), signal.SIGTERM)
    except OSError:
        return False
    for _ in range(50):
        if not _alive(int(st["pid"])):
            break
        time.sleep(0.1)
    return True


LEX_TIMEOUT = 5          # 关键词检索问后台进程最多等这么久；不回应就退回命令行（T81）


def lex(cfg: Config, text: str, coll: str, n: int, flt: dict | None, timeout: float = LEX_TIMEOUT) -> list[dict] | None:
    """只用关键词问后台进程（T81）：省掉每次起一个 qmd 进程的那几百毫秒。后台进程不在、出错、超时都返回 None。"""
    return query(cfg, text, coll, n, flt, rerank=False, timeout=timeout, kinds=("lex",))


def query(cfg: Config, text: str, coll: str, n: int, flt: dict | None, *, rerank: bool, timeout: float,
          kinds: tuple[str, ...] = ("lex", "vec")) -> list[dict] | None:
    """用后台进程做一次“关键词 + 向量”的混合检索。后台进程不在或出错时返回 None，由调用方退回命令行。
    超时不算“不在”：直接报 504（只问关键词的那种除外，它本来就只等 5 秒，超时照旧退回命令行）。"""
    st = info(cfg)
    if not st:
        return None
    body: dict[str, Any] = {"searches": [{"type": k, "query": text} for k in kinds],
                            "collections": [coll], "limit": n, "rerank": bool(rerank)}
    if flt:
        body["filter"] = flt
    req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/query", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rows = json.loads(r.read()).get("results")
    except (OSError, ValueError, urllib.error.URLError) as e:
        if kinds != ("lex",) and (isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)):
            # 它在，只是这一次没算完（T84）。以前当成“不在”，调用方再起一个命令行从头算一遍，同样的超时再等一次
            from .search import KBError
            raise KBError(f"检索超时了（等了 {int(timeout)} 秒）。换个短一点的问法，或者只用关键词找", 504) from None
        return None
    if not isinstance(rows, list):
        return None
    for r in rows:                          # 整理成与命令行输出相同的样子：路径不转义，片段不带行号前缀
        r["file"] = urllib.parse.unquote(r.get("file") or "")
        r["snippet"] = "\n".join(ln.split(": ", 1)[1] if ln.split(": ", 1)[0].isdigit() and ": " in ln else ln
                                 for ln in (r.get("snippet") or "").split("\n"))
    return rows


def warm(cfg: Config) -> None:
    """发一次查询，让向量模型提前加载；这样第一次真正的语义检索不用等。
    顺便测一次重排序要多久：[qmd] rerank = "auto" 靠这个数字决定用不用重排序。"""
    try:                                   # 第一次加载向量模型可能超过两分钟：超时不算预热失败，常驻进程照样起来了（T87）
        query(cfg, "warm up", cfg["qmd"]["collection"], 1, None, rerank=False, timeout=120)
    except Exception:
        return
    try:
        measure_rerank(cfg)
    except Exception:
        pass


def rerank_file(cfg: Config) -> Path:
    return cfg.path("state").parent / "rerank.json"


def rerank_measured(cfg: Config) -> dict[str, Any] | None:
    """上次测到的重排序耗时 {seconds, at, hits}；没测过返回 None。"""
    try:
        m = json.loads(rerank_file(cfg).read_text(encoding="utf-8"))
        return m if isinstance(m.get("seconds"), (int, float)) else None
    except (OSError, ValueError, AttributeError):
        return None


def measure_rerank(cfg: Config, force: bool = False) -> dict[str, Any] | None:
    """用常驻进程做两次带重排序的检索（第一次要加载重排序模型，不算），记下第二次的耗时。
    30 天内测过就不再测。库里文档太少、候选不足时测出来偏快，所以文档数变化很大后会重测。"""
    old = rerank_measured(cfg)
    ready = cfg.path("ready")
    docs = sum(1 for _ in ready.rglob("*.md")) if ready.is_dir() else 0
    if old and not force and time.time() - old.get("at", 0) < 30 * 86400 and docs <= max(20, old.get("docs", 0) * 3):
        return old
    if not info(cfg) or docs == 0:
        return old
    coll, probe = cfg["qmd"]["collection"], "怎么配置 部署 报错 how to configure"
    if query(cfg, probe, coll, 5, None, rerank=True, timeout=300) is None:
        return old
    t = time.time()
    rows = query(cfg, probe + " 步骤", coll, 5, None, rerank=True, timeout=300)
    if rows is None:
        return old
    m = {"seconds": round(time.time() - t, 2), "at": time.time(), "hits": len(rows), "docs": docs}
    rerank_file(cfg).write_text(json.dumps(m), encoding="utf-8")
    return m


def use_rerank(cfg: Config) -> bool:
    """这次语义检索要不要重排序。[qmd] rerank：true 总是；false 从不；
    "auto"（默认）看实测：常驻进程在运行、且测到的耗时不超过 rerank_max_seconds 才用。"""
    want = cfg["qmd"].get("rerank", "auto")
    if isinstance(want, bool):
        return want
    if str(want).lower() != "auto":
        return str(want).lower() in ("true", "on", "yes", "1")
    m = rerank_measured(cfg)
    return bool(m and info(cfg) and m["seconds"] <= float(cfg["qmd"].get("rerank_max_seconds", 2.0)))
