"""网页下载：按域名限速，识别“被限制”和“已失效”，受限时依次尝试代理和备用抓取接口。

顺序：直连 → [fetch].proxies 里的代理（轮流）→ [[fetch.fallback]] 里的抓取接口（按顺序）。
私密来源只直连：代理和抓取接口都是第三方，网址本身也不交给它们。
"""
from __future__ import annotations

import http.client
import ipaddress
import itertools
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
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


class Forbidden(FetchBlocked):
    """地址是内网或本机：规则不允许，换线路也没有意义。"""


GUARD_INTERNAL = False     # kb serve 运行时打开：拒绝抓取内网和本机地址，防止有人借中心机访问内部服务


_CGNAT = ipaddress.ip_network("100.64.0.0/10")      # 运营商级 NAT 的网段，Tailscale 的地址也在这里面


def _internal(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return bool(ip in _CGNAT or ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified or getattr(ip, "is_site_local", False))


def guard_url(url: str, force: bool = False) -> None:
    """拒绝内网和本机地址。平时只在 kb serve 里生效；force=True 时总是检查（正文里的图片地址是网页给的，不是用户给的）。
    这里按域名先查一次，好早点报错；真正连接时 _pinned_connect 会再解析、再查，并且只连查过的 IP。"""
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
    if any(_internal(a) for a in addrs):
        raise Forbidden(f"拒绝抓取内网或本机地址（{host}）")


def _pinned_connect(address: tuple[str, int], timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,  # type: ignore[attr-defined]
                    source_address: Any = None, *args: Any, **kwargs: Any) -> socket.socket:
    """连接时只解析一次：所有地址都查过，再直接连这些 IP（不再按域名连），DNS 重绑定就没有空子。"""
    host, port = address
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise OSError(f"解析不了 {host}：{e}") from None
    addrs = list(dict.fromkeys(ai[4][0] for ai in infos))
    if not addrs:
        raise OSError(f"解析不了 {host}")
    if any(_internal(a) for a in addrs):
        raise Forbidden(f"拒绝抓取内网或本机地址（{host}）")
    err: OSError | None = None
    for a in addrs:
        try:
            return socket.create_connection((a, port), timeout, source_address)
        except OSError as e:
            err = e
    raise err  # type: ignore[misc]


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _pinned_connect


class _PinnedHTTPS(http.client.HTTPSConnection):
    """证书校验和 SNI 用的还是域名（self.host），只是 TCP 连到查过的 IP。"""
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _pinned_connect


def _via_proxy(req: urllib.request.Request) -> bool:
    return bool(getattr(req, "_tunnel_host", None)) or req.has_proxy()


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    """pin(主机名) 为真、又不走代理时，用固定 IP 的连接。走代理时是代理去解析和连接，不固定。"""
    def __init__(self, pin: Any) -> None:
        super().__init__()
        self.pin = pin

    def http_open(self, req):
        if not _via_proxy(req) and self.pin(urllib.parse.urlsplit(req.full_url).hostname or ""):
            return self.do_open(_PinnedHTTP, req)
        return super().http_open(req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, pin: Any) -> None:
        super().__init__()
        self.pin = pin

    def https_open(self, req):
        if not _via_proxy(req) and self.pin(urllib.parse.urlsplit(req.full_url).hostname or ""):
            return self.do_open(_PinnedHTTPS, req, context=self._context)
        return super().https_open(req)


def _pinned(pin: Any) -> list[Any]:
    return [_PinnedHTTPHandler(pin), _PinnedHTTPSHandler(pin)]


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


PAGE_MAX_MB, PAGE_MAX_SECONDS = 30, 120     # 一个页面最多读这么大、整次最多这么久；[fetch] max_mb、max_seconds 可以改


class PageTooBig(Exception):
    """页面太大或者一直传不完：不再读了。换线路也一样，所以不重试。"""


def _limits(cfg: dict[str, Any]) -> tuple[int, float]:
    return int(float(cfg.get("max_mb", PAGE_MAX_MB)) * 1024 * 1024), float(cfg.get("max_seconds", PAGE_MAX_SECONDS))


def _read_capped(resp: Any, limits: tuple[int, float]) -> bytes:
    """边读边数：timeout 只管每一次读，对方每隔几秒给一点就能一直拖着；这里管总的大小和总的时间（T78）。"""
    max_bytes, max_seconds = limits
    declared = resp.headers.get("Content-Length") or ""
    if declared.isdigit() and int(declared) > max_bytes:
        raise PageTooBig(f"页面有 {int(declared) // 1024 // 1024} MB，超过上限 {max_bytes // 1024 // 1024} MB，没有抓")
    chunks, size, deadline = [], 0, time.monotonic() + max_seconds
    while True:
        chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
        if not chunk:
            return b"".join(chunks)
        size += len(chunk)
        if size > max_bytes:
            raise PageTooBig(f"页面超过 {max_bytes // 1024 // 1024} MB，没有抓完")
        if time.monotonic() > deadline:
            raise PageTooBig(f"页面 {int(max_seconds)} 秒还没传完，不等了")
        chunks.append(chunk)


def _inflate(body: bytes, encoding: str, max_bytes: int) -> bytes:
    """请求里没说收压缩的，守规矩的服务器不会压；不守规矩的照压不误，以前那一串乱码被当成正文入了库（T99）。
    解出来的大小同样受上限管（防压缩炸弹）。"""
    enc = encoding.strip().lower()
    if enc in ("", "identity") and not body.startswith(b"\x1f\x8b\x08"):
        return body
    if enc not in ("", "identity", "gzip", "x-gzip", "deflate"):
        raise FetchBlocked(f"页面是用 {enc[:20]} 压缩的，解不开")
    for wbits in ((47,) if enc != "deflate" else (15, -15)):      # 47：gzip 和 zlib 头都认；deflate 有带头和不带头两种
        d = zlib.decompressobj(wbits)
        try:
            out = d.decompress(body, max_bytes + 1)
        except zlib.error:
            continue
        if len(out) > max_bytes:
            raise PageTooBig(f"页面解压后超过 {max_bytes // 1024 // 1024} MB，没有抓")
        if not d.eof:                    # 没解完（T101）：没说是压缩的、只是开头碰巧像，原样给；说了是压缩的就是传断了，不拿半篇当正文
            if enc in ("", "identity"):
                return body
            raise FetchBlocked("页面是压缩的，内容不完整（传到一半断了）")
        return out
    if enc in ("", "identity"):          # 没说是压缩的、只是开头碰巧像：原样给
        return body
    raise FetchBlocked("页面是压缩的，解不开")


def _open(url: str, timeout: int, ua: str, proxy: str | None = None,
          headers: dict[str, str] | None = None, guard: bool = True, own_host: str = "",
          limits: tuple[int, float] = (PAGE_MAX_MB * 1024 * 1024, PAGE_MAX_SECONDS)) -> tuple[bytes, str, str]:
    """own_host：备用抓取接口自己的主机，它可以在内网，不固定；它跳转去的地址照样检查。"""
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                                               **(headers or {})})
    handlers: list[Any] = [_GuardRedirect(), *_pinned(lambda h: GUARD_INTERNAL and h != own_host)] if guard else []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = _inflate(_read_capped(resp, limits), resp.headers.get("Content-Encoding") or "", limits[0])
            return body, resp.geturl(), (resp.headers.get("Content-Type") or "").lower()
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
    def guarded(host: str) -> bool:
        return GUARD_INTERNAL or not same_host or host != same_host

    def check(u: str) -> None:
        if guarded(urllib.parse.urlsplit(u).hostname or ""):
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
    with urllib.request.build_opener(Redirect(), *_pinned(guarded)).open(urllib.request.Request(url, headers=headers),
                                                                       timeout=timeout) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise TooLarge(url)
        chunks, size, deadline = [], 0, time.monotonic() + timeout * 2
        while True:                              # timeout 只管每一次读：对方每秒给一点就能拖很久，这里管总的时间（T84）
            chunk = resp.read1(65536) if hasattr(resp, "read1") else resp.read(65536)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise TooLarge(url)
            if time.monotonic() > deadline:
                raise TimeoutError(f"图片 {int(timeout * 2)} 秒还没传完，不等了")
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
    limits = _limits(cfg)
    try:
        data, final, ctype = _open(url, timeout, ua, limits=limits)
        _checked(data, ctype)
        return data, final, ctype, "direct"
    except Forbidden:
        raise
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
                data, final, ctype = _open(url, timeout, ua, proxy=p, limits=limits)
                _checked(data, ctype)
                return data, final, ctype, "proxy"
            except (FetchGone, PageTooBig):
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
            data, _final, ctype = _open(target, int(fb.get("timeout", max(timeout, 60))), ua, headers=headers, guard=True,
                                        own_host=urllib.parse.urlsplit(target).hostname or "", limits=limits)      # 备用接口本身可以在内网，但它转去的地址要检查
            if fb.get("returns", "html") == "markdown":
                ctype = "text/markdown"
            _checked(data, ctype)
            if len(data.strip()) < 200:
                raise FetchBlocked("返回内容过短")
            return data, url, ctype, name
        except (FetchGone, PageTooBig):
            raise
        except Exception as e:
            tried.append(f"{name}：{e}")
    raise FetchBlocked("；".join(tried))
