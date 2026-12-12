"""远程客户端：kb.toml 里配置了 [remote] url 时，命令转发给中心机的 kb serve。"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from .config import Config
from .search import KBError


IDEM_PATHS = ("/v1/add", "/v1/reminders", "/v1/vault/items")


class _SameHost(urllib.request.HTTPRedirectHandler):
    """只跟着跳到同一台主机。请求头里带着令牌：urllib 跳到别的主机时会把它一起带过去（T78）。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if (new.hostname or "").lower() != (old.hostname or "").lower():
            raise KBError(f"中心机把请求转到了另一台主机（{new.hostname}），没有跟过去，令牌没有发给它。检查 kb.toml 的 [remote] url", 502)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameHost())


def call(cfg: Config, method: str, path: str, body: dict[str, Any] | None = None,
         query: dict[str, Any] | None = None) -> dict[str, Any]:
    rc = cfg["remote"]
    token = os.environ.get(rc.get("token_env") or "KB_TOKEN", "")
    if not token:
        raise KBError(f"没有令牌：把中心机生成的令牌放进环境变量 {rc.get('token_env') or 'KB_TOKEN'}", 401)
    url = cfg.remote + path
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v not in (None, "", False)})
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "kb-client"}
    idem = method == "POST" and path in IDEM_PATHS
    if idem:                       # 带一个键：下面超时后重发，中心机不会做两遍（04 的 10.9）
        headers["Idempotency-Key"] = uuid.uuid4().hex
    try:
        for attempt in (0, 1):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with _opener.open(req, timeout=float(rc.get("timeout", 120))) as resp:
                    raw = resp.read()
                try:
                    return json.loads(raw)
                except ValueError:              # 回了 200 却不是 JSON：多半是中心机前面的代理给的登录页、错误页
                    raise KBError(f"{cfg.remote} 回的不是知识库的响应（多半是前面的代理给的登录页或错误页）。"
                                  "检查 kb.toml 里 [remote] 的地址", 502) from None
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if not idem or attempt:
                    raise
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error") or f"HTTP {e.code}"
        except Exception:
            msg = f"HTTP {e.code}"
        raise KBError(f"中心机：{msg}", e.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        why = getattr(e, "reason", e)
        if isinstance(why, TimeoutError) or isinstance(e, TimeoutError):     # 连上了、等不到回答：中心机多半还在做
            raise KBError(f"等中心机 {cfg.remote} 的回答超时了。它可能还在处理，稍后用 kb status 看；"
                          "经常这样就把 kb.toml 里 [remote] 的 timeout 调大", 504) from None
        raise KBError(f"连不上中心机 {cfg.remote}：{why}", 503) from None


def find(cfg: Config, query: str, **kw: Any) -> dict[str, Any]:
    res = call(cfg, "POST", "/v1/find", {"query": query, **{k: v for k, v in kw.items() if v}})
    if (kw.get("tag_any") or kw.get("tag_not")) and "tag_any_names" not in res:
        raise KBError("中心机的版本不认“带任何一个”“不带”的标签条件（0.9.0 起才有）：先升级中心机，或只用 --tag")
    return res


def read(cfg: Config, spec: str, raw: bool, whole: bool, private: bool) -> dict[str, Any]:
    m = re.fullmatch(r"(.+?)(?::(\d+)(?::(\d+))?)?", spec.strip())
    ref, start, count = m.group(1), m.group(2) or "", m.group(3) or ""
    ref = re.sub(r"^qmd://[^/]+/", "", ref)
    return call(cfg, "GET", "/v1/docs/" + urllib.parse.quote(ref, safe="/"),
                query={"from": start, "count": count, "raw": int(raw), "all": int(whole), "private": int(private)})


def add_url(cfg: Config, urls: list[str], opts: dict[str, Any]) -> dict[str, Any]:
    return call(cfg, "POST", "/v1/add", {"urls": urls, **opts})


def add_file(cfg: Config, path: Path, opts: dict[str, Any]) -> dict[str, Any]:
    return call(cfg, "POST", "/v1/add", {"filename": path.name,
                                         "content_b64": base64.b64encode(path.read_bytes()).decode("ascii"), **opts})
