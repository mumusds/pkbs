"""GitHub 仓库：用接口取仓库信息和 README，生成“项目卡片”的原料，而不是抓仓库网页。"""
from __future__ import annotations

import datetime
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .fetch import FetchBlocked, FetchGone, throttle

# 只把“仓库首页”和“仓库里的目录”当作项目；issue、单个文件、发布页等仍按普通网页处理
_REPO_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?"
    r"(?:/tree/([^/?#]+)(?:/([^?#]*))?)?/?(?:[?#].*)?$", re.I)
def _dotted(*parts: str) -> bool:
    """所有者、仓库名、子目录里有没有 “.” 或 “..” 这样的段：拼进接口地址会跑到别的接口去（T88）。"""
    return any(seg in (".", "..") for part in parts for seg in (part or "").split("/"))


_RESERVED = {"orgs", "topics", "search", "settings", "marketplace", "features", "sponsors", "collections",
             "trending", "explore", "about", "pricing", "login", "apps", "notifications",
             # 两段的地址但不是仓库（T89：以前被当成仓库去查，404 后记成“已失效”的仓库）
             "readme", "stars", "issues", "pulls", "watching", "codespaces", "new", "organizations", "enterprise", "team",
             "customer-stories", "security", "resources", "solutions", "events", "contact", "site", "join", "signup", "logout",
             "sessions", "account", "dashboard", "discussions", "users", "gist"}


def parse_repo_url(url: str) -> tuple[str, str, str, str] | None:
    """返回 (owner, repo, ref, 子目录)；不是仓库地址时返回 None。"""
    m = _REPO_RE.match(url.strip())
    if not m or m.group(1).lower() in _RESERVED:
        return None
    # 地址栏复制出来的中文目录是百分号编码的：先解开（以前又编了一次，README 取不到也不报错）。解开之后再查 ..，不然 %2e%2e 绕得过去（T99）
    ref, sub = (urllib.parse.unquote(m.group(i) or "") for i in (3, 4))
    if _dotted(m.group(1), m.group(2), ref, sub) or any(ord(ch) < 32 for ch in ref + sub):
        return None
    return m.group(1), m.group(2), ref, sub.strip("/")


def canonical(url: str) -> str | None:
    p = parse_repo_url(url)
    if not p:
        return None
    owner, repo, ref, sub = p
    base = f"https://github.com/{owner.lower()}/{repo.lower()}"   # GitHub 不区分大小写
    # 解开之后要编回去（T101）：分支名里的 /、目录名里的 # ? 空格原样写进去，这个键再解析就成了另一个目录
    q = urllib.parse.quote
    return f"{base}/tree/{q(ref, safe='')}/{q(sub, safe='/')}" if sub else base


def _api(cfg: dict[str, Any], fetch_cfg: dict[str, Any], path: str, raw: bool = False, timeout: int = 30) -> bytes:
    base = (cfg.get("api_base") or "https://api.github.com").rstrip("/")
    token = os.environ.get(cfg.get("token_env") or "", "")
    headers = {"Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
               "User-Agent": "kb-capture", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    throttle(urllib.parse.urlsplit(base).hostname or "", fetch_cfg)
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise FetchGone("仓库或路径不存在（私有仓库需要在 GITHUB_TOKEN 里放有权限的令牌）") from None
        if e.code in (403, 429):
            left = e.headers.get("X-RateLimit-Remaining")
            hint = "接口次数用完了" if left == "0" else "接口拒绝访问"
            more = "" if token else f"；在环境变量 {cfg.get('token_env') or 'GITHUB_TOKEN'} 里放一个只读令牌可提高限额"
            raise FetchBlocked(f"GitHub {hint}（HTTP {e.code}）{more}") from None
        if e.code == 401:
            raise FetchBlocked(f"GitHub 不认环境变量 {cfg.get('token_env') or 'GITHUB_TOKEN'} 里的令牌（过期或被吊销了）。换一个，或者清空它不带令牌访问") from None
        raise FetchBlocked(f"GitHub 接口暂时不可用（HTTP {e.code}），过一会儿再试") from None


def _int(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def repo_facts(cfg: dict[str, Any], fetch_cfg: dict[str, Any], owner: str, repo: str,
               stale_days: int = 365) -> dict[str, Any]:
    """仓库的基本信息。字段名就是写进文档头部的名字。"""
    try:
        d = json.loads(_api(cfg, fetch_cfg, f"/repos/{owner}/{repo}"))
    except ValueError:
        d = None
    if not isinstance(d, dict):                # 代理、镜像站回了别的东西
        raise FetchBlocked("GitHub 接口回来的不是仓库信息，过一会儿再试；用了 [github] api_base 的话看看它对不对")
    if "message" in d and "full_name" not in d and "id" not in d:  # 200 加一句 {"message": …}：以前当成一个空仓库收下（T99）
        raise FetchBlocked(f"GitHub 接口没给仓库信息（{str(d.get('message') or '')[:80] or '内容不对'}），过一会儿再试")
    lic = d.get("license")
    pushed = str(d.get("pushed_at") or "")[:10]
    stale = False
    try:
        stale = bool(pushed) and (datetime.date.today() - datetime.date.fromisoformat(pushed)).days > stale_days
    except ValueError:
        pushed = ""
    return {
        "repo": d.get("full_name") or f"{owner}/{repo}",
        "repo_description": d.get("description") or "",
        "stars": _int(d.get("stargazers_count")),
        "language": d.get("language") or "",
        "license": str((lic.get("spdx_id") if isinstance(lic, dict) else "") or "").replace("NOASSERTION", ""),
        "topics": list(d.get("topics") or []),
        "pushed_at": pushed,
        "archived": bool(d.get("archived")),
        "stale": stale,
        "homepage": d.get("homepage") or "",
        "default_branch": d.get("default_branch") or "",
        "refreshed_at": datetime.date.today().isoformat(),
    }


def readme(cfg: dict[str, Any], fetch_cfg: dict[str, Any], owner: str, repo: str, ref: str, sub: str) -> str:
    path = f"/repos/{owner}/{repo}/readme" + (f"/{urllib.parse.quote(sub)}" if sub else "")
    if ref:
        path += f"?ref={urllib.parse.quote(ref)}"
    try:
        return _api(cfg, fetch_cfg, path, raw=True).decode("utf-8", errors="replace")
    except FetchGone:
        return ""


def status_line(f: dict[str, Any]) -> str:
    parts = [f"★ {f['stars']}"] if f.get("stars") is not None else []
    if f.get("language"):
        parts.append(str(f["language"]))
    if f.get("license"):
        parts.append(str(f["license"]))
    if f.get("pushed_at"):
        parts.append(f"最近提交 {f['pushed_at']}")
    if f.get("archived"):
        parts.append("已归档，不再维护")
    elif f.get("stale"):
        parts.append("超过一年没有更新")
    return " · ".join(parts)
