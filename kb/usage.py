"""模型用量和每日上限（规格：docs/04-PIPELINE.md 9.3）。

每次模型调用成功后记一笔，累计在状态库 meta 的 llm_usage 里：
  {"2026-12-07": {"external": {"calls": 31, "in": 120345, "out": 8231}, "local": {...}}}
只有日期、外部/本地、次数和 token 数。不记提示词、不记回答、不记是哪篇文档。按本机日期，只留最近 90 天。
上限 [llm] daily_external_calls 只管外部模型（0 = 不限）：防的是意外花费，不是安全边界。
"""
from __future__ import annotations

import datetime
import json
import sys
import threading
from typing import Any

from .config import Config
from .store import Store

KEY = "llm_usage"
KEEP_DAYS = 90
ROUTES = ("external", "local")
QUOTA_PREFIX = "quota: "
_lock = threading.Lock()
_warned = False


class QuotaExceeded(RuntimeError):
    """今天的外部模型调用次数用完了。"""


def day(offset: int = 0) -> str:
    return (datetime.date.today() - datetime.timedelta(days=offset)).isoformat()


def _zero() -> dict[str, int]:
    return {"calls": 0, "in": 0, "out": 0}


def _parse(raw: str | None) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _load(store: Store) -> dict[str, Any]:
    return _parse(store.meta_get(KEY))


def tokens(usage: dict[str, Any] | None) -> tuple[int, int]:
    """接口返回的输入、输出 token 数。OpenAI 兼容接口和 Ollama 的字段名不同；没给就是 0。"""
    u = usage or {}

    def num(*names: str) -> int:
        for n in names:
            v = u.get(n)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return int(v)
        return 0
    return num("prompt_tokens", "prompt_eval_count", "in"), num("completion_tokens", "eval_count", "out")


def record(store: Store, route: str, usage: dict[str, Any] | None = None, calls: int = 1) -> None:
    """记一笔（calls 次调用）。route 是 external 或 local。出错不抛：记账失败不该让入库失败。"""
    if route not in ROUTES or calls <= 0:
        return
    try:
        tin, tout = tokens(usage)

        def add(raw: str | None) -> str:
            data = _parse(raw)
            cell = data.setdefault(day(), {}).setdefault(route, _zero())
            cell["calls"] = int(cell.get("calls") or 0) + calls
            cell["in"] = int(cell.get("in") or 0) + tin
            cell["out"] = int(cell.get("out") or 0) + tout
            oldest = day(KEEP_DAYS - 1)
            return json.dumps({d: v for d, v in data.items() if d >= oldest}, ensure_ascii=False)
        with _lock:                       # 同一进程里的线程先排队；别的进程（kb sync 和 kb serve）靠事务（T55）
            store.meta_update(KEY, add)
    except Exception as e:                # 不抛，但要说一声：记不上账的这段时间每日上限是不准的（T98）
        global _warned
        if not _warned:
            _warned = True
            print(f"[warn] 模型用量没有记上（{type(e).__name__}: {e}）；每日上限在这期间不准", file=sys.stderr)


def _cells(entry: Any) -> dict[str, dict[str, int]]:
    entry = entry if isinstance(entry, dict) else {}
    return {r: {k: int((entry.get(r) or {}).get(k) or 0) for k in ("calls", "in", "out")} for r in ROUTES}


def today(store: Store) -> dict[str, dict[str, int]]:
    return _cells(_load(store).get(day()))


def days(store: Store, n: int = 30) -> list[dict[str, Any]]:
    """最近 n 天里有调用的日子，新的在前。n <= 0 表示留着的全部。"""
    data = _load(store)
    oldest = day((n if n > 0 else KEEP_DAYS) - 1)
    return [{"day": d, **_cells(data[d])} for d in sorted(data, reverse=True) if oldest <= d <= day()]


def limit(cfg: Config) -> int:
    try:
        return max(0, int(cfg["llm"].get("daily_external_calls") or 0))
    except (TypeError, ValueError):
        return 0


def remaining(cfg: Config, store: Store) -> int | None:
    """今天还能调用几次外部模型。没设上限时是 None。"""
    cap = limit(cfg)
    return None if not cap else max(0, cap - today(store)["external"]["calls"])


def over_limit(cfg: Config, store: Store) -> bool:
    return remaining(cfg, store) == 0


def quota_message(cfg: Config) -> str:
    return f"今天的外部模型调用次数用完了（{limit(cfg)} 次），明天会自动重试"


def check(cfg: Config, store: Store) -> None:
    """调用外部模型之前查一次；到了上限就抛 QuotaExceeded，不调用。"""
    if over_limit(cfg, store):
        raise QuotaExceeded(quota_message(cfg))


def summary(cfg: Config, store: Store, n: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"limit": limit(cfg), "today": today(store)}
    if n is not None:
        out["days"] = days(store, n)
    return out


def status_line(info: dict[str, Any]) -> str:
    t = info["today"]
    cap = f"（上限 {info['limit']}）" if info.get("limit") else ""
    return f"今天调用模型：外部 {t['external']['calls']} 次，本地 {t['local']['calls']} 次{cap}"
