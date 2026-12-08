"""网页下载：按域名限速，识别“被限制”和“已失效”，受限时依次尝试代理和备用抓取接口。

顺序：直连 → [fetch].proxies 里的代理（轮流）→ [[fetch.fallback]] 里的抓取接口（按顺序）。
私密来源只直连：代理和抓取接口都是第三方，网址本身也不交给它们。
"""
from __future__ import annotations

import ipaddress
import itertools
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/126.0 Safari/537.36")

# 页面能打开但不是正文：验证页、登录墙。命中则按“被限制”处理，不入库。
BLOCK_MARKERS = (
    "环境异常", "完成验证后即可继续访问", "请在微信客户端打开链接", "访问过于频繁",
    "请完成安全验证", "Just a moment...", "cf-challenge", "Attention Required! | Cloudflare",
    "Verify you are human", "captcha-delivery.com",
)
# 页面能打开但内容已经没有了。命中则按“已失效”处理，不再重试。
GONE_MARKERS = (
    "该内容已被发布者删除", "此内容因违规无法查看", "此内容被投诉且经审核涉嫌侵权", "该公众号已迁移",
    "此帐号已被屏蔽", "此帐号已自主注销", "内容已删除",
)


class FetchBlocked(Exception):
    """抓取被限制（验证页、403、429 等）。换个时间或换条线路可能成功。"""


class FetchGone(Exception):
    """内容已不存在（404、410、被作者删除）。重试没有意义。"""


GUARD_INTERNAL = False     # kb serve 运行时打开：拒绝抓取内网和本机地址，防止有人借中心机访问内部服务


_CGNAT = ipaddress.ip_network("100.64.0.0/10")      # 运营商级 NAT 的网段，Tailscale 的地址也在这里面


def guard_url(url: str, force: bool = False) -> None:
    """拒绝内网和本机地址。平时只在 kb serve 里生效；force=True 时总是检查（正文里的图片地址是网页给的，不是用户给的）。"""
    if not GUARD_INTERNAL and not force:
        return
    p = urllib.parse.urlsplit(url)
    host = p.hostname or ""
    if p.scheme not in ("http", "https") or not host:
        raise FetchBlocked("只接受 http 和 https 网址")
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except OSError:
        return                     # 解析不了的交给后面的请求去报错
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip in _CGNAT or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            raise FetchBlocked(f"拒绝抓取内网或本机地址（{host}）")


class _GuardRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        guard_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_lock = threading.Lock()
_next_ok: dict[str, float] = {}
_proxy_cycle: dict[tuple[str, ...], Any] = {}


def throttle(host: str, cfg: dict[str, Any]) -> None:
    """同一域名的两次请求之间至少间隔 min_interval 秒（per_host 可单独设置）。多线程安全。"""
    gap = float(cfg.get("per_host", {}).get(host, cfg.get("min_interval", 1.0)))
    with _lock:
        now = time.monotonic()
        start = max(now, _next_ok.get(host, 0.0))
        _next_ok[host] = start + gap
    if start > now:
        time.sleep(start - now)


def classify(text: str) -> None:
    """检查页面内容是不是验证页或删除提示。只看头部和尾部，避免正文里恰好提到这些词。"""
    probe = text[:6000] + text[-3000:] if len(text) > 9000 else text
    short = len(text) < 60000          # 真正的文章页通常很大；验证页、删除页都很小
    for m in GONE_MARKERS:
        if m in probe and short:
            raise FetchGone(f"页面提示：{m}")
    for m in BLOCK_MARKERS:
        if m in probe and short:
            raise FetchBlocked(f"页面是验证页或访问限制提示（{m}）")


def _open(url: str, timeout: int, ua: str, proxy: str | None = None,
          headers: dict[str, str] | None = None, guard: bool = True) -> tuple[bytes, str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                                               **(headers or {})})
    handlers: list[Any] = [_GuardRedirect()] if guard else []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.read(), resp.geturl(), (resp.headers.get("Content-Type") or "").lower()
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            raise FetchGone(f"HTTP {e.code}") from None
        if e.code in (401, 403, 407, 429, 503):
            raise FetchBlocked(f"HTTP {e.code}") from None
        raise


class TooLarge(Exception):
    """内容超过了允许的大小。"""


def fetch_image(url: str, *, referer: str = "", ua: str = "", timeout: int = 10, max_bytes: int = 5 * 1024 * 1024,
                same_host: str = "") -> tuple[bytes, str]:
    """下载正文里的一张图片，返回 (内容, Content-Type)。只直连：不用代理列表，不用第三方的备用抓取接口，不限速。
    带 Referer（很多图床没有它就拒绝）；边下边数，超过 max_bytes 就断开并抛 TooLarge。
    图片地址来自网页内容，所以总是拒绝内网和本机地址，重定向后的地址也查；
    唯一的例外：不在 kb serve 里运行时，和页面同一个主机的图片放行（内网的 wiki 页面，图也在那台机器上）。"""
    def check(u: str) -> None:
        host = urllib.parse.urlsplit(u).hostname or ""
        if GUARD_INTERNAL or not same_host or host != same_host:
            guard_url(u, force=True)

    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            check(newurl)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        raise FetchBlocked("只接受 http 和 https 网址")
    check(url)
    headers = {"User-Agent": ua or BROWSER_UA, "Accept": "image/avif,image/webp,image/png,image/*;q=0.8,*/*;q=0.5"}
    if referer:
        headers["Referer"] = referer
    with urllib.request.build_opener(Redirect()).open(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise TooLarge(url)
        chunks, size = [], 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise TooLarge(url)
            chunks.append(chunk)
        return b"".join(chunks), (resp.headers.get("Content-Type") or "").lower()


def _checked(data: bytes, ctype: str) -> None:
    if "html" in ctype or not ctype:
        classify(data[:200000].decode("utf-8", errors="ignore"))


def fetch(url: str, cfg: dict[str, Any], timeout: int = 30, allow_third_party: bool = True
          ) -> tuple[bytes, str, str, str]:
    """返回 (内容, 最终网址, Content-Type, 经由)。经由 = direct | proxy | 备用接口的名字。"""
    host = urllib.parse.urlsplit(url).hostname or ""
    ua = cfg.get("user_agent") or BROWSER_UA
    guard_url(url)
    throttle(host, cfg)
    try:
        data, final, ctype = _open(url, timeout, ua)
        _checked(data, ctype)
        return data, final, ctype, "direct"
    except FetchBlocked as e:
        blocked = e
    if not allow_third_party:
        raise FetchBlocked(f"{blocked}；私密来源不使用代理和备用抓取接口")

    tried = [f"直连：{blocked}"]
    proxies = tuple(cfg.get("proxies") or ())
    if proxies:
        with _lock:
            cycle = _proxy_cycle.setdefault(proxies, itertools.cycle(proxies))
            picks = [next(cycle) for _ in range(min(len(proxies), int(cfg.get("proxy_attempts", 3))))]
        for p in picks:
            label = urllib.parse.urlsplit(p).hostname or "proxy"
            try:
                data, final, ctype = _open(url, timeout, ua, proxy=p)
                _checked(data, ctype)
                return data, final, ctype, "proxy"
            except FetchGone:
                raise
            except Exception as e:      # 代理本身不通也算这条线路失败
                tried.append(f"代理 {label}：{e}")

    for fb in cfg.get("fallback") or []:
        name = fb.get("name") or urllib.parse.urlsplit(fb.get("url", "")).hostname or "fallback"
        key = os.environ.get(fb.get("key_env", ""), "") if fb.get("key_env") else ""
        if fb.get("key_env") and not key:
            tried.append(f"{name}：环境变量 {fb['key_env']} 未设置")
            continue
        target = fb["url"].replace("{url_encoded}", urllib.parse.quote(url, safe="")) \
                          .replace("{url}", url).replace("{key}", key)
        headers = {}
        if fb.get("header"):
            hname, _, hval = fb["header"].partition(":")
            headers[hname.strip()] = hval.strip().replace("{key}", key)
        try:
            data, _final, ctype = _open(target, int(fb.get("timeout", max(timeout, 60))), ua, headers=headers, guard=True)      # 备用接口本身可以在内网，但它转去的地址要检查
            if fb.get("returns", "html") == "markdown":
                ctype = "text/markdown"
            _checked(data, ctype)
            if len(data.strip()) < 200:
                raise FetchBlocked("返回内容过短")
            return data, url, ctype, name
        except FetchGone:
            raise
        except Exception as e:
            tried.append(f"{name}：{e}")
    raise FetchBlocked("；".join(tried))
