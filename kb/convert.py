"""把各种来源转换成 Markdown。

可选依赖按格式分开，缺哪个只影响对应格式：
  网页 / HTML：trafilatura（缺失时用内置的简易提取器，质量较差）
  PDF：pymupdf4llm（缺失时调用系统的 pdftotext）
  Word：markitdown 或系统的 pandoc（都缺失时用内置的 docx 解析）
  图片与扫描件：配置了 vision_model 的大模型接口
"""
from __future__ import annotations

import contextlib
import html
import io
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from xml.etree import ElementTree

from . import codeblocks, media

EXT_KIND = {
    ".html": "html", ".htm": "html", ".mhtml": "html", ".mht": "html",
    ".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".text": "txt",
    ".md": "md", ".markdown": "md",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".gif": "image",
}
IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".webp": "image/webp", ".gif": "image/gif"}
TRACKING_PARAMS = re.compile(r"^(utm_\w+|fbclid|gclid|spm|from|share_token|mc_cid|mc_eid)$", re.I)
USER_AGENT = "Mozilla/5.0 (compatible; kb-capture/0.1)"

VISION_PROMPT = (
    "把这张图片的内容转写成 Markdown。\n"
    "1. 图片里的文字逐字转写，保持原有的标题层级、列表和表格；代码放进代码块，不要改动任何字符。\n"
    "2. 图表、示意图、照片用一两句话描述它表达的内容，写在以“图：”开头的一行里。\n"
    "3. 看不清的文字写成 [无法辨认]，不要猜测。\n"
    "只输出 Markdown 正文，不要解释。"
)


@dataclass
class Converted:
    kind: str                      # web | html | pdf | docx | txt | md | image
    markdown: str
    title: str = ""
    source_url: str = ""
    author: str = ""
    published: str = ""
    site: str = ""
    raw: bytes = b""               # 原件内容，保存到 sources/
    raw_ext: str = ""
    notes: list[str] = field(default_factory=list)
    used_vision: bool = False
    via: str = "direct"            # 网页经由哪条线路抓到：direct | proxy | 备用接口名
    extra: dict = field(default_factory=dict)   # 额外写进文档头部的字段（如仓库信息）


class NeedsVision(Exception):
    """内容需要图像识别，但当前没有可用的视觉模型。"""


def is_url(s: str) -> bool:
    if not re.match(r"^https?://", s, re.I):
        return False
    try:                                   # http://[::1/x 这种方括号没闭合的：不是网址（T89；以前一条这样的让整批导入出 500）
        return bool(urllib.parse.urlsplit(s.strip()).netloc)
    except ValueError:
        return False


def bare_url(url: str) -> str:
    """给外部模型和日志看的网址：只留协议、主机、路径。用户名密码和查询串里常有令牌、签名（分享链接、重置链接），
    正文的敏感扫描管不到它们，以前原样进了提示词和日志（T88）。"""
    try:
        p = urllib.parse.urlsplit(url.strip())
        host = p.hostname or ""
        if p.port:
            host += f":{p.port}"
    except ValueError:
        return ""
    return urllib.parse.urlunsplit((p.scheme, host, p.path, "", "")) if p.scheme in ("http", "https") and host else url


def canonical_url(url: str) -> str:
    try:
        p = urllib.parse.urlsplit(url.strip())
    except ValueError:                     # 写坏的网址：原样当键，不在这里出错
        return url.strip()
    try:
        urllib.parse.unquote_to_bytes(p.query).decode("utf-8")
        query = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                                        if not TRACKING_PARAMS.match(k)])
    except UnicodeDecodeError:
        # 查询串不是 UTF-8（老网站的 GBK）：解码再编码会把不同的词都变成同一串替换符，两个网页算成一个来源，
        # 后存的把先存的换掉（T96）。原样留着，只去掉跟踪参数
        query = "&".join(seg for seg in p.query.split("&")
                         if seg and not TRACKING_PARAMS.match(urllib.parse.unquote(seg.split("=", 1)[0], errors="replace")))
    path = p.path.rstrip("/") or "/"
    # 片段一般只是页内的位置，丢掉；以 #/ 或 #! 开头的是单页应用的路由（docsify、旧式的 Vue 文档站），那就是另一页：
    # 以前一并丢掉，同一个站的两页算成同一个来源，后存的把先存的换掉了（T84）
    frag = p.fragment if p.fragment.startswith(("/", "!")) else ""
    # 只有主机名不分大小写：用户名密码原样留着（以前一起转成小写，重抓时密码就错了）；默认端口去掉，带不带是同一页（T99）
    userinfo, _, host = p.netloc.rpartition("@")
    host, default = host.lower(), {"http": ":80", "https": ":443"}.get(p.scheme.lower(), "")
    if default and host.endswith(default):
        host = host[:-len(default)]
    return urllib.parse.urlunsplit((p.scheme.lower(), (userinfo + "@" if userinfo else "") + host, path, query, frag))


def fetch_url(url: str, timeout: int = 30) -> tuple[bytes, str, str]:
    """返回 (内容, 最终网址, Content-Type)。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.geturl(), (resp.headers.get("Content-Type") or "").lower()


EXTERNAL_TIMEOUT = 300        # pdftotext、pandoc 最多跑这么久：一份坏文件不能让入库的线程一直卡着（T84）


def from_mhtml(raw: bytes) -> bytes:
    """浏览器“另存为单个文件”的 .mhtml：是一封 MIME 邮件，网页在其中的 text/html 那一段（多半是 quoted-printable）。
    取不出来就原样返回。"""
    import email
    try:
        msg = email.message_from_bytes(raw)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                body = part.get_payload(decode=True)
                if body:
                    charset = part.get_content_charset()
                    if not charset:
                        return body
                    # 转成 UTF-8 并带上 BOM：后面 decode_bytes 先信页面里 <meta charset> 写的编码，
                    # 单字节编码（windows-1252 之类）解什么都不报错，已经转好的字会被再解一遍变成乱码（T87）
                    return b"\xef\xbb\xbf" + body.decode(charset, errors="replace").encode("utf-8")
    except Exception:
        pass
    return raw


def _utf16_guess(data: bytes) -> str | None:
    """没有 BOM 的 UTF-16（PowerShell 5 的重定向、某些导出工具）：两种字节序都试，挑读得通的那个。"""
    best, score = None, 0.0
    for enc in ("utf-16-le", "utf-16-be"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        ok = sum(1 for c in text if c.isascii() or "\u4e00" <= c <= "\u9fff" or "\u3000" <= c <= "\u303f" or "\uff00" <= c <= "\uffef")
        if text and "\x00" not in text and ok / len(text) > max(score, 0.9):
            best, score = text, ok / len(text)
    return best


def decode_bytes(data: bytes, content_type: str = "", meta: bool = True) -> str:
    """meta=False：不是网页（Markdown、纯文本、网址清单），正文里提到的 charset=… 不是它自己的编码，不看。"""
    if data[:3] == b"\xef\xbb\xbf":                  # 带 UTF-8 的 BOM：就是 UTF-8，不看里面 <meta> 写的什么
        try:
            return data[3:].decode("utf-8")
        except UnicodeDecodeError:
            pass
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):       # 记事本存的“Unicode”、PowerShell 重定向出来的文本：UTF-16，带 BOM
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    m = re.search(r"charset=([\w-]+)", content_type)
    candidates = [m.group(1)] if m else []
    head = data[:2048].decode("ascii", errors="ignore")
    m = re.search(r"charset=[\"']?([\w-]+)", head, re.I) if meta else None
    if m:
        candidates.append(m.group(1))
    if not candidates and len(data) % 2 == 0 and b"\x00" in data[:4096]:   # 文本里不该有 NUL：多半是不带 BOM 的 UTF-16
        text = _utf16_guess(data)
        if text is not None:
            return text
    for enc in [*candidates, "utf-8-sig", "gb18030"]:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


# ---------- HTML ----------

class _SimpleExtractor(HTMLParser):
    """没有 trafilatura 时的后备：只保留标题、段落、列表、代码块，和 media.freeze 换下来的图片、表格。"""
    SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "iframe", "button"}
    BLOCK = {"p", "div", "section", "article", "br", "tr", "table", "ul", "ol", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.pre = False
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif self.skip:
            return
        elif tag == "title":
            self._in_title = True
        elif re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "pre":
            self.pre = True
            self.out.append("\n\n```\n")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "img":                        # media.freeze 留下的图片（假地址），提取完由 media.thaw 换回真地址
            src = dict(attrs).get("src") or ""
            if src.startswith(f"https://{media.FAKE_HOST}/"):
                self.out.append(f"![]({src})")
        elif tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag == "pre":
            self.pre = False
            self.out.append("\n```\n\n")
        elif re.fullmatch(r"h[1-6]", tag) or tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data if self.pre else re.sub(r"\s+", " ", data))


def _with_code(conv: Converted, blocks: list, notes: list[str]) -> Converted:
    """提取完成后的最后一步：记下代码块的个数和指纹，带上归一化时的说明。"""
    hs = codeblocks.hashes(conv.markdown)
    if hs:
        conv.extra["code_blocks"], conv.extra["code_sha256"] = len(hs), codeblocks.combined_sha(hs)
    conv.notes += [n for n in notes if n not in conv.notes]
    return conv


def _thaw(md: str, blocks: list, notes: list[str]) -> str:
    md, missing = codeblocks.thaw(md, blocks)
    if missing:
        notes.append(f"{missing} 个代码块未能定位到原位置，已附在文末")
    return md


def wechat_to_markdown(text: str, url: str, blocks: list | None = None) -> Converted | None:
    """微信公众号文章：正文固定在 #js_content 里，通用提取器会漏段落、猜错日期，所以单独处理。
    blocks 是调用方已经冻结好的代码块（text 里是占位符）；None 表示还没冻结，这里自己做。"""
    code_notes: list[str] = []
    page = text                        # 标题、作者、日期从原始页面里取
    if blocks is None:
        text, blocks, code_notes = codeblocks.freeze(text, url)
    try:
        from lxml import html as LH
    except ImportError:
        return None
    try:
        doc = LH.fromstring(text)
        el = doc.get_element_by_id("js_content")
    except Exception:
        return None
    for img in el.iter("img"):                    # 图片是延迟加载的，真实地址在 data-src
        if img.get("data-src"):
            img.set("src", img.get("data-src"))
    for bad in list(el.iter("script", "style", "mp-style-type", "iframe")):
        bad.drop_tree()
    frag = LH.tostring(el, encoding="unicode")
    md = ""
    try:
        from markdownify import markdownify
        md = markdownify(frag, heading_style="ATX", bullets="-")
    except ImportError:
        try:
            import trafilatura
            md = trafilatura.extract(f"<html><body><article>{frag}</article></body></html>", output_format="markdown",
                                     include_links=True, include_tables=True, favor_recall=True) or ""
        except ImportError:
            ex = _SimpleExtractor()
            ex.feed(frag)
            md = "".join(ex.out)
    md = re.sub(r"[ \t]+\n", "\n", md.replace("\xa0", " "))
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    if not md:
        return None
    md = _thaw(md, blocks, code_notes)             # 永远是最后一步：上面的文本处理只碰得到占位符，碰不到代码

    def grab(pattern: str) -> str:
        m = re.search(pattern, page)
        return html.unescape(m.group(1)).strip() if m else ""

    images = len(re.findall(r"!\[[^\]]{0,1000}+\]\(", md))
    plain = len(re.sub(r"!\[[^\]]{0,1000}+\]\([^)]{0,4096}+\)|\s+", "", md))
    notes = [f"正文以图片为主（{images} 张图，文字 {plain} 字），图片里的内容没有转成文字"] \
        if images >= 3 and plain < 300 else []
    return _with_code(Converted("html", md, title=grab(r'property="og:title" content="([^"]*)"'),
                     author=grab(r'property="og:article:author" content="([^"]*)"'),
                     published=grab(r"createTime\s*=\s*['\"](\d{4}-\d{2}-\d{2})"),
                     site=grab(r'var nickname = [^"\n]*"([^"]*)"') or "微信公众号", source_url=url, notes=notes),
                      blocks, code_notes)


_ANCHOR = r"\[[#¶§🔗\u200b\s]*\]\([^)\s]*#[^)\s]*\)"      # 标题旁边的“本节链接”：文字只有一个符号或是空的，地址带 # 片段


def drop_heading_anchors(md: str) -> str:
    """去掉标题上的“本节链接”（很多文档站和博客主题给每个标题挂一个 # 或 ¶）。它不是正文，留着会混进标题、目录和检索。
    只动标题行，和紧跟在标题后面、整行只有这样一个链接的行；调用时代码还是占位符，碰不到代码。"""
    out: list[str] = []
    after_heading = False
    for line in md.split("\n"):
        if re.match(r"#{1,6} ", line):
            if "](" in line:                # 没有链接的标题不用过正则（一长串空白时它是平方的，T99）
                kept = re.sub(r"^(#{1,6}) (?:" + _ANCHOR + r"\s*)+", r"\1 ", re.sub(r"(?:\s*" + _ANCHOR + r")+\s*$", "", line))
                line = kept if kept.strip("# ") else line
            after_heading = True
        elif not line.strip():
            pass
        else:
            if after_heading and re.fullmatch(r"\s*" + _ANCHOR + r"\s*", line):
                continue
            after_heading = False
        out.append(line)
    return "\n".join(out)


def page_base(text: str, url: str) -> str:
    """补全相对地址用的网址。存下来的 source_url 去掉了结尾的 /（canonical_url）：重新处理时按它补全，
    posts/abc/ 页面里的 x.png 会变成 posts/x.png。页面自己声明的规范地址（canonical、og:url）
    和它只差结尾一个 / 时，按带 / 的补全。别的情况一律用 url。"""
    p = urllib.parse.urlsplit(url)
    if not p.scheme or p.path.endswith("/"):
        return url
    for tag in re.findall(r"<link\b[^>]*>|<meta\b[^>]*>", text[:300_000], re.I):
        if not re.search(r"""rel\s*=\s*["']?canonical\b|property\s*=\s*["']og:url["']""", tag, re.I):
            continue
        m = re.search(r"""(?:href|content)\s*=\s*["']([^"']+)["']""", tag, re.I)
        decl = html.unescape(m.group(1)).strip() if m else ""
        if decl.endswith("/") and urllib.parse.urlsplit(decl).path.rstrip("/") == p.path.rstrip("/") \
                and canonical_url(decl) == canonical_url(url):
            return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path + "/", p.query, ""))
    return url


def html_to_markdown(text: str, url: str = "", normalized: bool = False) -> Converted:
    """网页 → Markdown。代码块不交给提取器：先换成占位符（codeblocks.freeze），提取和文本处理都做完之后再换回来。
    normalized：页面是新版扩展送来的，代码已经在浏览器里归一化过。"""
    frozen, blocks, notes = codeblocks.freeze(text, url, normalized)
    if urllib.parse.urlsplit(url).hostname == "mp.weixin.qq.com":
        conv = wechat_to_markdown(frozen, url, blocks)
        if conv is not None:
            return _with_code(conv, blocks, notes)
    base = page_base(text, url)                     # 补全相对地址用（T33：重新处理时图片地址补错）
    frozen, pics = media.freeze(frozen, base)       # 图片和表格也换成占位符（T33）：提取器会丢 SVG、包在 span 里的图和一些表格
    try:
        import trafilatura
    except ImportError:
        trafilatura = None
    if trafilatura is not None:
        def extract(page: str = frozen, **kw) -> str:
            # trafilatura 会转义下划线，破坏参数名和变量名。这时代码还是占位符，改不到代码里的字符
            return (trafilatura.extract(page, url=base or None, output_format="markdown", include_links=True, include_images=True,     # 图片留在正文里（T6a 把它们存到本地）
                                        include_tables=True, include_comments=False, **kw) or "").replace("\\_", "_")

        def lost(md: str) -> int:
            return len(blocks) - len({m for m in codeblocks.TOKEN.findall(md) if int(m) < len(blocks)})

        md = extract(favor_precision=True)
        if blocks and lost(md):                    # 提取器把占位段落当杂质丢了：换偏召回的参数再提一次
            wide = extract(favor_recall=True)
            if wide.strip() and lost(wide) < lost(md):
                md = wide
                notes.append("为保住代码块的位置，正文提取改用了偏召回的参数")
        if blocks and lost(md):                    # 还是丢：问答页的回答、文件页的代码区常被整段丢掉。只拿站点规则划定的正文区域再提一次
            narrowed = codeblocks.scope_only(frozen, url)
            only = extract(narrowed, favor_recall=True) if narrowed else ""
            if narrowed and lost(only):            # 划定的区域本身就是正文，提取器仍然会整段地丢（很长的问答页）：直接转，不再筛
                try:
                    from markdownify import markdownify
                    only = markdownify(re.sub(r"(?s)<head>.*?</head>", "", narrowed, count=1), heading_style="ATX", bullets="-").strip()
                except ImportError:
                    pass
            if only.strip() and lost(only) < lost(md):
                md = only
                notes.append("为保住代码块的位置，正文只取了站点规则划定的区域")
        meta = trafilatura.extract_metadata(text, default_url=url or None)
        if md.strip():
            md = _thaw(media.thaw(drop_heading_anchors(md), pics), blocks, notes)
            date = (meta.date if meta else "") or ""
            m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", date)
            # 日期提取器在页面没有日期时会给出猜测值：只有页面里确实出现了这个日期才保留
            if not (m and any(v in text for v in (date, date.replace("-", "/"),
                                                  f"{m.group(1)}年{int(m.group(2))}月"))):
                date = ""
            return _with_code(Converted("html", md, title=(meta.title if meta else "") or "",
                                        author=(meta.author if meta else "") or "", published=date,
                                        site=(meta.sitename if meta else "") or "", source_url=url), blocks, notes)
    ex = _SimpleExtractor()
    ex.feed(frozen)
    md = _thaw(media.thaw(re.sub(r"\n{3,}", "\n\n", "".join(ex.out)).strip(), pics), blocks, notes)
    note = "trafilatura 未提取到正文，使用了内置简易提取器" if trafilatura else "未安装 trafilatura，使用了内置简易提取器"
    return _with_code(Converted("html", md, title=html.unescape(ex.title.strip()), source_url=url, notes=[note]), blocks, notes)


# ---------- PDF ----------

class TooBig(Exception):
    """上传的文档解开之后太大（压缩炸弹，或者页面大得不正常）。"""


UNZIP_MAX = 200 * 1024 * 1024               # docx 里一个文件解开最多这么大
PAGE_PIXELS_MAX = 40_000_000                # 扫描页转成图最多这么多像素（A4 在 150 dpi 下约 220 万）


def zip_read(z: zipfile.ZipFile, name: str, limit: int = UNZIP_MAX) -> bytes:
    """读压缩包里的一个文件，解开超过上限就停：30 MB 的 docx 可以解出几个 GB（T78）。目录里写的大小可以是假的，所以边读边数。"""
    with z.open(name) as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise TooBig(f"文档解开之后超过 {limit // 1024 // 1024} MB，没有处理")
    return data


def _pdf_pages_as_png(path: Path, max_pages: int) -> list[bytes]:
    import pymupdf
    out = []
    with pymupdf.open(path) as doc:
        for i in range(min(len(doc), max_pages)):
            r = doc[i].rect
            dpi = 150
            pixels = (r.width / 72 * dpi) * (r.height / 72 * dpi)
            if pixels > PAGE_PIXELS_MAX:      # 页面大得不正常：降到装得下的分辨率，不按 150 dpi 硬画
                dpi = int(dpi * (PAGE_PIXELS_MAX / pixels) ** 0.5)
                if dpi < 20:                  # 降到 20 还装不下（边长几万点的页）：不画。以前硬按 20 画，一页上亿像素、内存上 G（T99）
                    continue
            out.append(doc[i].get_pixmap(dpi=dpi).tobytes("png"))
    return out


def pdf_to_markdown(path: Path, vision: Callable[[bytes, str], str] | None, max_vision_pages: int) -> Converted:
    md, pages, notes = "", 0, []
    try:
        import pymupdf
        import pymupdf4llm
        try:
            with pymupdf.open(path) as doc:
                pages = len(doc)
                locked = bool(doc.needs_pass)
        except Exception as e:
            raise BadFile("PDF 打不开，文件可能坏了，或者不是 PDF") from e
        if locked:                  # 以前到下一步才抛 TypeError，一句英文原样给人看（T99）
            raise BadFile("PDF 加了打开密码，读不了；去掉密码再存")
        try:
            pymupdf.set_messages(path=os.devnull)   # 该库会打印解析提示（如缺少 OCR 组件），与入库无关
        except Exception:
            pass
        with contextlib.redirect_stdout(io.StringIO()):
            md = pymupdf4llm.to_markdown(str(path), show_progress=False)
    except ImportError:
        if not shutil.which("pdftotext"):
            raise RuntimeError(f'处理 PDF 需要安装 pymupdf4llm（{sys.executable or "python3"} -m pip install "pkbs[pdf]"）或系统命令 pdftotext')
        try:
            md = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, check=True, timeout=EXTERNAL_TIMEOUT).stdout.decode(
                "utf-8", errors="replace")
        except subprocess.CalledProcessError:
            raise BadFile("PDF 打不开，文件可能坏了或者加了密码") from None
        except subprocess.TimeoutExpired:
            raise BadFile(f"PDF 处理了 {EXTERNAL_TIMEOUT} 秒还没完，没有再等；文件可能太大或者是坏的") from None
        pages = md.count("\f") or 1
        notes.append("未安装 pymupdf4llm，使用 pdftotext 提取，表格和标题层级可能丢失")
    text_chars = len(re.sub(r"\s+", "", md))
    if text_chars >= 80 * max(pages, 1):
        return Converted("pdf", md, notes=notes)
    # 文字很少：按扫描件处理
    if vision is None:
        raise NeedsVision("PDF 是扫描件或以图片为主，需要配置 vision_model 才能识别")
    images = _pdf_pages_as_png(path, max_vision_pages)
    parts = [vision(img, "image/png") for img in images]
    if pages > len(images):
        notes.append(f"扫描件共 {pages} 页，只识别了前 {len(images)} 页")
    return Converted("pdf", "\n\n".join(parts), notes=notes + ["扫描件，由视觉模型转写"], used_vision=True)


# ---------- Word ----------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_builtin(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(zip_read(z, "word/document.xml"))
    lines = []
    for p in root.iter(f"{_W}p"):
        text = "".join(t.text or "" for t in p.iter(f"{_W}t")).strip()
        if not text:
            continue
        style = p.find(f"{_W}pPr/{_W}pStyle")
        name = (style.get(f"{_W}val") if style is not None else "") or ""
        m = re.search(r"(?:heading|标题)\s*(\d)", name, re.I)
        lines.append(("#" * int(m.group(1)) + " " + text) if m else text)
    return "\n\n".join(lines)


class BadFile(RuntimeError):
    """文件坏了，或者内容和扩展名对不上。话是写给人看的，原样给出去。"""


class NotWord(BadFile):
    """扩展名是 .docx，内容不是 Word 文档。"""


def _docx_guard(path: Path) -> None:
    """交给哪个转换器之前先看一眼：目录里写的总大小、正文那个文件真解开的大小。"""
    try:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > UNZIP_MAX * 2:
                raise TooBig(f"文档解开之后超过 {UNZIP_MAX * 2 // 1024 // 1024} MB，没有处理")
            names = z.namelist()
            # 名字叫 .docx、里面却不是 Word 文档的压缩包：后面的转换器会把它当普通压缩包，里层的压缩包一层层解开，
            # 没有上限——1 KB 的文件能吃掉几个 GB 内存（T88）。真的 Word 文档一定有这两个文件。
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise NotWord("这不是 Word 文档（.docx）：压缩包里没有文档正文，没有处理")
            if any(n.lower().endswith(".zip") for n in names):
                raise NotWord("这个 Word 文档里套着压缩包，没有处理")
            zip_read(z, "word/document.xml")
    except zipfile.BadZipFile:
        pass                                   # 不是压缩包：让后面的转换器去报


def docx_to_markdown(path: Path) -> Converted:
    _docx_guard(path)
    try:
        from markitdown import MarkItDown
        return Converted("docx", MarkItDown().convert(str(path)).text_content)
    except Exception:   # 未安装，或安装时没带 [docx] 依赖：换下一种方式
        pass
    if shutil.which("pandoc"):
        try:
            out = subprocess.run(["pandoc", "-f", "docx", "-t", "gfm", "--wrap=none", str(path)],
                                 capture_output=True, check=True, timeout=EXTERNAL_TIMEOUT).stdout.decode("utf-8")
        except subprocess.CalledProcessError:          # 以前把整条 pandoc 命令当报错给人看（T96）
            raise BadFile("Word 文档打不开，文件可能坏了") from None
        except subprocess.TimeoutExpired:
            raise BadFile(f"Word 文档处理了 {EXTERNAL_TIMEOUT} 秒还没完，没有再等；文件可能太大或者是坏的") from None
        return Converted("docx", out)
    try:
        builtin = _docx_builtin(path)
    except BadFile:
        raise
    except (zipfile.BadZipFile, KeyError, ValueError, SyntaxError) as e:     # 不是压缩包、里面的 XML 是坏的：以前一句英文原样给人看（T99）
        raise BadFile("Word 文档打不开，文件可能坏了，或者不是 .docx") from e
    return Converted("docx", builtin, notes=["未安装 markitdown 或 pandoc，表格和图片未保留"])


# ---------- 入口 ----------

_FM_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n", re.DOTALL)


def _is_front_matter(block: str) -> bool:
    """两条 --- 之间是不是头部：第一行是“键: 值”，其余每行是键值、缩进的续行、列表项、注释或空行。"""
    lines = block.split("\n")
    key = re.compile(r"[A-Za-z_][\w.-]*[ \t]*:")
    return bool(key.match(lines[0])) and all(
        not ln.strip() or ln[0] in " \t#" or ln.startswith("- ") or key.match(ln) for ln in lines[1:])


def _fm_value(raw: str) -> str:
    """头部里一行的值：去引号；列表、对象、多行（> |）这些一行说不完的当没有。"""
    val = raw.strip()
    if val.startswith(("[", "{", "|", ">", "- ")) or val == "-":
        return ""
    if len(val) >= 2 and val[0] == val[-1] == '"':
        return val[1:-1].replace('\\"', '"').replace("\\\\", "\\").strip()
    return val.strip("'\"").strip()


def _markdown_file(text: str) -> Converted:
    """已有的 Markdown：识别 frontmatter 里的来源网址和标题（常见于网页剪藏工具导出的文件）。"""
    text = text.replace("\r\n", "\n")        # Windows 换行的文件：头部照样要认出来（里面的来源网址要过私密规则）
    conv = Converted("md", text)
    m = _FM_RE.match(text)
    if m and not _is_front_matter(m.group(1)):       # 开头是一条分隔线、后面又有一条：中间是正文，不是头部
        m = None
    if m:
        conv.markdown = text[m.end():]
        for key, attr in (("source_url", "source_url"), ("url", "source_url"), ("source", "source_url"),
                          ("title", "title"), ("author", "author"), ("date", "published")):
            hit = re.search(rf"^{key}[ \t]*:[ \t]*(.+?)[ \t]*$", m.group(1), re.MULTILINE)   # 不用 \s：空的值不能取到下一行去
            if hit and not getattr(conv, attr):
                val = _fm_value(hit.group(1))
                if val and (attr != "source_url" or is_url(val)):
                    setattr(conv, attr, val)
        # Agent 写的草稿（kb-contribute）带着这三个字段，流程卡和时效判断要用，入库时不能丢
        for key in ("verified_at", "applies_to", "owner"):
            hit = re.search(rf"^{key}[ \t]*:[ \t]*(.+?)[ \t]*$", m.group(1), re.MULTILINE)
            val = _fm_value(hit.group(1)) if hit else ""
            if val:
                conv.extra[key] = val[:200]
    return conv


def convert_file(path: Path, vision: Callable[[bytes, str], str] | None = None,
                 max_vision_pages: int = 20) -> Converted:
    ext = path.suffix.lower()
    kind = EXT_KIND.get(ext)
    if kind is None:
        raise BadFile(f"不支持的文件类型：{ext or '（无扩展名）'}")
    raw = path.read_bytes()
    if kind == "html":
        conv = html_to_markdown(decode_bytes(from_mhtml(raw) if path.suffix.lower() in (".mhtml", ".mht") else raw))
    elif kind == "pdf":
        conv = pdf_to_markdown(path, vision, max_vision_pages)
    elif kind == "docx":
        conv = docx_to_markdown(path)
    elif kind == "image":
        if vision is None:
            raise NeedsVision("图片需要配置 vision_model 才能识别")
        conv = Converted("image", vision(raw, IMAGE_MIME[ext]), used_vision=True)
    elif kind == "md":
        conv = _markdown_file(decode_bytes(raw, meta=False))
    else:
        conv = Converted("txt", decode_bytes(raw, meta=False))
    conv.kind, conv.raw, conv.raw_ext = kind, raw, ext
    if not conv.title:
        conv.title = ""
    return conv


def convert_url(url: str, tmp_dir: Path, timeout: int, vision: Callable[[bytes, str], str] | None = None,
                max_vision_pages: int = 20, fetcher: Callable[[str], tuple[bytes, str, str, str]] | None = None,
                normalized: bool = False) -> Converted:
    via = "direct"
    if fetcher is not None:
        data, final_url, ctype, via = fetcher(url)
    else:
        data, final_url, ctype = fetch_url(url, timeout)
    # 是不是 PDF 看内容开头，不看网址：github.com/…/blob/main/paper.pdf 是一个网页
    if data[:1024].lstrip().startswith(b"%PDF-") or ("application/pdf" in ctype and not data[:1024].lstrip().lower().startswith((b"<!doctype", b"<html"))):
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = tmp_dir / "download.pdf"
        tmp.write_bytes(data)
        try:
            conv = pdf_to_markdown(tmp, vision, max_vision_pages)
        finally:
            tmp.unlink(missing_ok=True)
        conv.kind, conv.raw_ext = "pdf", ".pdf"
    elif ctype.startswith("image/"):
        if vision is None:
            raise NeedsVision("图片需要配置 vision_model 才能识别")
        conv = Converted("image", vision(data, ctype.split(";")[0]), used_vision=True, raw_ext=".img")
    elif "text/plain" in ctype or "text/markdown" in ctype:
        body = decode_bytes(data, ctype, meta=False)       # 不是网页：正文里提到的 <meta charset=…> 不是它自己的编码（T96）
        m = re.search(r"^(?:Title:\s*|#\s+)(.+)$", body[:2000], re.MULTILINE)
        conv = Converted("web" if via != "direct" else "txt", body, title=m.group(1).strip() if m else "",
                         raw_ext=".md" if via != "direct" else ".txt")
    else:
        conv = html_to_markdown(decode_bytes(data, ctype), final_url, normalized)
        conv.kind, conv.raw_ext = "web", ".html"
    conv.raw, conv.source_url, conv.via = data, canonical_url(final_url), via
    if via != "direct":
        conv.notes.append(f"直连被限制，经由 {via} 抓取")
    return conv
