"""网页正文里的图片和表格：提取之前换成占位符，提取之后换回来（T33）。

正文提取器（trafilatura）对这两样处理得不好：
  - 图片只留地址以 .png、.jpg 这类结尾的，SVG 和 /img/remote/1460000017329983 这种地址直接丢；包在 <span> 里的也丢。
  - 表格有时整张丢掉，有时散成一格一行。
做法和代码块一样（codeblocks.freeze / thaw）：先换成占位符交给提取器，留不留仍由提取器决定
（占位符在导航、页脚里，就跟着一起丢），提取完再换成 Markdown。
  - 表格换成一段文字 KBMEDIA0000X。
  - 图片不换成文字（只有占位符的段落常被提取器当成杂质丢掉），换成一个干净的 <p><img></p>，地址是
    https://kbmedia.invalid/0000.png 这样的假地址：提取器认得 .png，会把它留下来。
    “干净”是说不带原来那几层容器：提取器会按类名丢掉 <span class="expandable-image"> 和
    <figure class="diagram-medium"> 里的图。图片夹在一段文字中间的，原地换地址，不挪。
    图片自己或它所在的容器名字像广告、分享、作者、logo、导航的，一点不动，交给提取器照旧处理。

调用顺序：codeblocks.freeze → media.freeze → 提取 → media.thaw → codeblocks.thaw。
代码块先冻结，所以这里看到的代码已经是占位段落了：表格里有代码块的不换（见 _table_ok）。
"""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Any

TOKEN = re.compile(r"KBMEDIA(\d{4})X")
FAKE_HOST = "kbmedia.invalid"                       # .invalid 这个后缀永远解析不到，漏出去也不会去访问别人
FAKE = re.compile(r"!\[[^\]]{0,1000}+\]\(\s*<?https?://kbmedia\.invalid/(\d{4})\.png>?(?:\s+\"[^\"]*\")?\s*\)"
                  r"|https?://kbmedia\.invalid/(\d{4})\.png")
MAX_ITEMS = 2000
SMALL = 64                     # 宽或高明写着不超过这么多像素的图：头像、小图标，不收
_LAZY = ("data-src", "data-original", "data-lazy-src", "data-actualsrc")
_SRCSET = ("srcset", "data-srcset")
_SRCSET_URL = re.compile(r"[\s,]*(\S+)")
_BLOCKY = {"p", "div", "li", "ul", "ol", "section", "article", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6",
           "dl", "dt", "dd", "figure", "figcaption", "header", "footer", "pre", "table", "tr"}
# 往上找“只装着这张图”的那层容器时，到这些标签就停：再往上就是正文的结构了
_STOP = {"html", "body", "article", "main", "section", "td", "th", "li", "blockquote", "dd", "dt", "table", "tr",
         "nav", "header", "footer", "aside", "form", "ul", "ol"}
_CLIMB = {"p", "div", "span", "a", "picture", "source", "figure", "center", "font"}
# 名字像这些的图片和容器不动。has-sidebar 这种“页面带有……”的状态名不算（见 codeblocks._SKIP_NAMES）
_BOILER = re.compile(r"^(?!(?:has|with|without|no|show|hide|is)[-_])(?:.*[-_])?(?:ads?|advert\w*|banners?|share|sharing|social|"
                     r"subscribe|newsletter|promo\w*|sponsor\w*|author|authors|avatars?|logos?|qr|qrcode|footer|header|nav|navbar|"
                     r"menu|sidebar|comments?|related|recommend\w*|breadcrumbs?|toolbar|icons?|emoji)(?:[-_]|$)", re.I)
# 在这些标签里的表格不换：侧栏的站点地图、导航里的下载对话框（pdai.tech、redis.io）。<form> 不算：有的网站整页包在一个表单里
_CHROME = {"nav", "aside", "footer", "header", "dialog", "menu"}
_DROP = {"script", "style", "noscript", "template", "button", "svg", "iframe", "textarea", "select"}


@dataclass
class Item:
    kind: str                  # image | table
    markdown: str              # 换回来的样子：图片是一行内的 ![说明](地址)，表格是多行的 GFM 表格


# ---------------------------------------------------------------- 图片

def _num(v: str | None) -> int | None:
    m = re.fullmatch(r"\s*(\d+)(?:\.\d+)?\s*(?:px)?\s*", v or "")
    return int(m.group(1)) if m else None


def _from_srcset(v: str) -> str:
    """srcset 里最大的那张：按宽度（800w）或倍数（2x）比，都没写的取第一个。
    切法照浏览器的（T69）：地址是一串不含空白的字符，里面可以有逗号（data: 的占位小图、有的图片服务的地址）；
    地址末尾的逗号是分隔符；地址后面到下一个逗号之前是大小。扩展里有同一条规则（extension/lib.js 的 srcsetBest），
    两边都跑 tests/vectors/srcset.json。"""
    best, size = "", -1.0
    pos, end = 0, len(v)
    while pos < end:
        m = _SRCSET_URL.match(v, pos)
        if not m:
            break
        url, pos = m.group(1), m.end()
        desc = ""
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            stop = v.find(",", pos)
            stop = end if stop < 0 else stop
            desc, pos = v[pos:stop], stop
        if not url:
            continue
        bits = desc.split()
        m2 = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([wx])", bits[0]) if bits else None
        n = float(m2.group(1)) if m2 else 0.0
        if n > size:
            best, size = url, n
    return best


def image_src(img: Any) -> str:
    """一张图片的真实地址（还没补全）。src 是 data: 或空的，就看延迟加载用的那几个属性。取不到返回空串。"""
    cands = [img.get("src") or "", *[img.get(a) or "" for a in _LAZY]]
    cands += [_from_srcset(img.get(a) or "") for a in _SRCSET]
    pic = next((a for a in img.iterancestors() if a.tag in ("picture", "source")), None)
    if pic is not None and pic.tag == "source":        # lxml 不知道 <source> 没有结束标签，会把 <img> 放进 <source> 里
        pic = pic.getparent()
    if pic is not None and pic.tag == "picture":
        cands += [_from_srcset(s.get("srcset") or "") for s in pic.iter("source")]
    for c in cands:
        c = c.strip()
        if c and not c.lower().startswith(("data:", "javascript:", "about:", "blob:")):
            return c
    return ""


def _absolute(base: str, url: str) -> str:
    try:
        full = urllib.parse.urljoin(base, url) if base else url
    except ValueError:
        return ""
    # 正文里写成 ![说明](地址)：地址里的空格和括号会把这个写法断开，转成 %20、%28、%29
    return full.replace(" ", "%20").replace("(", "%28").replace(")", "%29").replace("<", "%3C").replace(">", "%3E")


def _alt(img: Any) -> str:
    text = re.sub(r"\s+", " ", img.get("alt") or img.get("title") or "").strip()
    return text.replace("[", "(").replace("]", ")")[:300]


def small(img: Any) -> bool:
    """宽或高明写着不超过 64 像素：属性和 style 里的都算。"""
    style = img.get("style") or ""
    sizes = [_num(img.get(a)) for a in ("width", "height")]
    sizes += [int(m.group(1)) for m in re.finditer(r"(?:^|[;\s])(?:max-)?(?:width|height)\s*:\s*(\d+)px", style)]
    return any(n is not None and n <= SMALL for n in sizes)


def image_markdown(img: Any, base: str) -> str:
    """一张图片换成的 Markdown；不收的（小图标、取不到地址）返回空串。"""
    if small(img):
        return ""
    src = image_src(img)
    url = _absolute(base, src) if src else ""
    if not url or urllib.parse.urlsplit(url).scheme not in ("http", "https"):
        return ""
    return f"![{_alt(img)}]({url})"


# ---------------------------------------------------------------- 表格

def _text(el: Any) -> str:
    return re.sub(r"\s+", " ", el.text_content() or "").strip()


def _rows(table: Any) -> list[Any]:
    return table.xpath("./tr | ./thead/tr | ./tbody/tr | ./tfoot/tr")


def _cells(tr: Any) -> list[Any]:
    return [c for c in tr if isinstance(c.tag, str) and c.tag in ("td", "th")]


TABLE_MAX_CELLS = 20000       # 行数 × 最宽一行的格子数；再大的不换成 Markdown 表格


def _table_ok(table: Any) -> bool:
    """这张表要不要换。不换的交给提取器照旧处理：
    表格里套表格；在导航、侧栏、页头页脚里；格子里有代码块（已经是代码占位符了，放进表格就坏了）；只有一行或一列；
    大半的格子里只有链接（导航、语言列表、上一页下一页）。按格子数而不是字数算：
    web.dev 的对照表第一列是工具名链接，按字数刚好过半，按格子只占四分之一。"""
    if any(a.tag == "table" for a in table.iterancestors()) or table.xpath(".//table"):
        return False
    if any(a.tag in _CHROME for a in table.iterancestors()):
        return False
    if "KBCODEBLOCK" in (table.text_content() or "") or table.xpath(".//pre"):
        return False
    rows = _rows(table)
    width = max((sum(_span(c, "colspan") for c in _cells(r)) for r in rows), default=0)
    if len(rows) < 2 or width < 2:
        return False
    # 每一行都要补齐到最宽的那一行：第一行一千格、后面一千行各一格，28 KB 的网页就出 3 MB 的表，再大就把内存吃光（T99）
    tall = len(rows) + max((_span(c, "rowspan") for r in rows for c in _cells(r)), default=1)
    if width * tall > TABLE_MAX_CELLS:
        return False
    full = linked = 0                                  # 有字的格子里，字大半是链接的格子占多少
    for r in rows:
        for c in _cells(r):
            n = _chars(c)
            if n:
                full += 1
                linked += sum(_chars(a) for a in c.iter("a")) * 2 > n
    return full > 0 and linked * 2 <= full


def _chars(el: Any) -> int:
    return len(re.sub(r"\s+", "", el.text_content() or ""))


def _span(cell: Any, name: str) -> int:
    n = _num(cell.get(name))
    return min(max(n or 1, 1), 50)


def _code_span(text: str) -> str:
    ticks = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * (ticks + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


_BR = "\x01"                    # 格子里的换行，先用这个记着；源码里的换行只是空白


def _esc(text: str | None) -> str:
    """格子里的普通文字：星号转义（和提取器一样），免得两个星号之间的字被当成斜体。"""
    return (text or "").replace("*", "\\*")


def _inline(el: Any, base: str) -> str:
    """一个格子的内容 → 一行 Markdown。块级元素之间换成 <br>，链接、行内代码、加粗、斜体、图片照常转。"""
    parts: list[str] = []

    def brk() -> None:
        if parts and parts[-1] != _BR:
            parts.append(_BR)

    def walk(node: Any) -> None:
        for kid in node:
            if not isinstance(kid.tag, str):          # 注释
                parts.append(_esc(kid.tail))
                continue
            tag = kid.tag
            if tag in _DROP:
                pass
            elif tag == "br":
                brk()
            elif tag == "img":
                md = image_markdown(kid, base)
                if md:
                    parts.append(md)
            elif tag == "code" or tag == "kbd" or tag == "samp":
                t = re.sub(r"\s+", " ", kid.text_content() or "").strip()
                if t:
                    parts.append(_code_span(t))
            elif tag == "a":
                t = _flat(kid, base)
                href = (kid.get("href") or "").strip()
                url = _absolute(base, href) if href and not href.lower().startswith(("javascript:", "mailto:")) else ""
                if t and url and "![" not in t:
                    parts.append(f"[{t.replace('[', '(').replace(']', ')')}]({url})")
                else:
                    parts.append(t)                     # 链接里是图片：只留图片
            elif tag in ("strong", "b"):
                t = _flat(kid, base)
                parts.append(f"**{t}**" if t else "")
            elif tag in ("em", "i") and not (kid.get("class") or "").strip():     # 带类名的 i 多半是图标字体
                t = _flat(kid, base)
                parts.append(f"*{t}*" if t else "")
            elif tag in _BLOCKY:
                brk()
                walk_with_text(kid)
                brk()
            else:
                walk_with_text(kid)
            parts.append(_esc(kid.tail))

    def walk_with_text(node: Any) -> None:
        parts.append(_esc(node.text))
        walk(node)

    walk_with_text(el)
    lines = [re.sub(r"\s+", " ", x).strip() for x in "".join(parts).split(_BR)]
    return "<br>".join(x for x in lines if x)


def _flat(el: Any, base: str) -> str:
    return _inline(el, base).replace("<br>", " ")


def table_markdown(table: Any, base: str) -> str:
    """一张表 → GFM 表格。第一行做表头（GFM 一定要有表头）。合并的格子内容写在第一格，其余留空。"""
    grid: list[list[str | None]] = []
    wide = 0
    for r, tr in enumerate(_rows(table)):
        while len(grid) <= r:
            grid.append([])
        c = 0
        for cell in _cells(tr):
            while c < len(grid[r]) and grid[r][c] is not None:
                c += 1
            text = _inline(cell, base).replace("|", "\\|")
            cs, rs = _span(cell, "colspan"), _span(cell, "rowspan")
            # 上限按铺开之后的真实网格算（T101）：每行一格、格格错开着往右往下占 50×50，_table_ok 估的行数 × 最宽一行拦不住
            wide = max(wide, c + cs)
            if max(len(grid), r + rs) * wide > TABLE_MAX_CELLS:
                return ""
            for dr in range(rs):
                while len(grid) <= r + dr:
                    grid.append([])
                row = grid[r + dr]
                while len(row) < c + cs:
                    row.append(None)
                for dc in range(cs):
                    row[c + dc] = text if dr == 0 and dc == 0 else ""
            c += cs
    width = max(len(row) for row in grid)
    rows = [[x or "" for x in row] + [""] * (width - len(row)) for row in grid if any(row)]
    if not rows:
        return ""
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
    out += ["| " + " | ".join(row) + " |" for row in rows[1:]]
    return "\n".join(out)


# ---------------------------------------------------------------- 冻结、解冻

def _base(doc: Any, url: str) -> str:
    for v in doc.xpath("//base/@href"):
        try:
            return urllib.parse.urljoin(url, str(v).strip())
        except ValueError:
            break
    return url


def _put(el: Any, token: str) -> None:
    """把元素换成一段文字（占位符），元素后面的文字留在原处。"""
    parent = el.getparent()
    if parent is None:
        return
    tail = el.tail or ""
    prev = el.getprevious()
    parent.remove(el)
    if prev is not None:
        prev.tail = (prev.tail or "") + token + tail
    else:
        parent.text = (parent.text or "") + token + tail


def _as_block(el: Any, token: str) -> None:
    """表格换成一个只有占位符的段落。"""
    holder = el.makeelement("p")
    holder.text = token
    holder.tail = el.tail
    el.getparent().replace(el, holder)


def _boiler(img: Any, target: Any) -> bool:
    """图片自己、只装着它的那几层容器、再外面一层，名字像广告、分享、作者、logo、导航。
    更外面的不看：整页的外层容器常叫 layout__header、doc-feature-banner 这类名字，里面就是正文。"""
    chain = [img]
    for a in img.iterancestors():
        chain.append(a)
        if a is target:
            break
    up = target.getparent()
    if up is not None:
        chain.append(up)
    for node in chain:
        if node.tag in ("html", "body"):
            break
        names = [node.get("id") or "", *(node.get("class") or "").split()]
        if any(n and _BOILER.search(n) for n in names):
            return True
    return False


def _carrier(img: Any) -> tuple[Any, list[Any]]:
    """往上找只装着这张图的那层容器（中间可以有 figure 的图注）。返回 (要换掉的元素, 图注元素)。
    图片和别的文字在同一段里时返回图片自己。"""
    target, caps = img, []
    while True:
        up = target.getparent()
        if up is None or up.tag in _STOP or up.tag not in _CLIMB:
            break
        others = [k for k in up if isinstance(k.tag, str) and k is not target]
        if up.tag == "picture":                        # 同一张图的其他尺寸
            others = [k for k in others if k.tag != "source"]
        if up.tag == "figure":
            caps += [c for c in others if c.tag == "figcaption"]
            others = [k for k in others if k.tag != "figcaption"]
        loose = (up.text or "") + "".join(k.tail or "" for k in up if isinstance(k.tag, str)) + \
            "".join(k.tail or "" for k in up if not isinstance(k.tag, str))
        if others or loose.strip():
            break
        target = up
    return target, [c for c in caps if _text(c) and not _filename_caption(_text(c), _alt(img))]


def _filename_caption(cap: str, alt: str) -> bool:
    """图注就是图片文件名（美团博客的 emma_1、various-system-software-hardware-latencies），说明里也是它：不要。
    和说明一样的正常句子留着：图片存不下来时，网页上只看得到图注。"""
    return cap == alt and re.fullmatch(r"[A-Za-z0-9_.\-]+", cap) is not None


def freeze(html: str, url: str = "") -> tuple[str, list[Item]]:
    """把正文里的图片和表格换成占位符。返回 (新的 HTML, 换下来的东西)。没装 lxml、解析失败、页面里已经有占位符字样时原样返回。"""
    if "KBMEDIA" in html or FAKE_HOST in html or not re.search(r"<(?:img|table)\b", html, re.I):
        return html, []
    try:
        from lxml import html as LH
        doc = LH.document_fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", html))
    except Exception:
        return html, []
    base = _base(doc, url)
    items: list[Item] = []
    dropped = 0

    def token() -> str:
        return f"KBMEDIA{len(items):04d}X"

    for table in [t for t in doc.iter("table") if _table_ok(t)]:
        if len(items) >= MAX_ITEMS or table.getparent() is None:
            break
        md = table_markdown(table, base)
        if md:
            t = token()
            items.append(Item("table", md))
            _as_block(table, t)
    for img in list(doc.iter("img")):
        if len(items) >= MAX_ITEMS:
            break
        if img.getparent() is None or any(a.tag in ("noscript", "template") for a in img.iterancestors()):
            continue
        if small(img):                                 # 头像、小图标：去掉，后面的文字留着
            _put(img, "")
            dropped += 1
            continue
        md = image_markdown(img, base)
        if not md:
            continue                                   # 取不到地址的不动，提取器照旧处理
        target, caps = _carrier(img)
        if _boiler(img, target):
            continue                                   # 像广告、logo 的不动
        fake = f"https://{FAKE_HOST}/{len(items):04d}.png"
        items.append(Item("image", md))
        alt = _alt(img)                                # 说明里的换行去掉：提取器照抄的话，![说明](地址) 会断成几行
        if target is img:                              # 夹在文字中间：原地换地址
            img.attrib.clear()
            img.set("src", fake)
            img.set("alt", alt)
            continue
        para = target.makeelement("p")
        para.append(para.makeelement("img", {"src": fake, "alt": alt}))
        para.tail = target.tail
        target.getparent().replace(target, para)
        for cap in reversed(caps):                     # 图注单独成段跟在图后面（提取器会丢掉 figcaption），里面的链接留着
            extra = para.makeelement("p")
            extra.text = cap.text
            for kid in list(cap):
                extra.append(kid)
            for node in extra.iter():                  # 源码里的换行、缩进只是空白，不然提取器会把它们留成空行
                node.text = re.sub(r"\s+", " ", node.text) if node.text else node.text
                if node is not extra:
                    node.tail = re.sub(r"\s+", " ", node.tail) if node.tail else node.tail
            extra.tail, para.tail = para.tail, None
            para.addnext(extra)
    if not items and not dropped:
        return html, []
    return LH.tostring(doc, encoding="unicode"), items


# 可选的那一段带着后面的记号一起：两个可空的量词夹一个可选项，在一长串 - 上是平方的（T78 说的写法，T99 改掉）
_LINE_MARKERS = re.compile(r"[\s>\-*+]*(?:\d+[.)][\s>\-*+]*)?")


def thaw(markdown: str, items: list[Item]) -> str:
    """把占位符换回来。图片原地换成 ![说明](地址)；表格单独成段，前后空一行，不带引用和列表的前缀。
    重复出现的只换第一处；没对上的、多出来的占位符一律删掉，不留在正文里。"""
    if not items:               # 什么都没换下来（freeze 见到正文里本来就有这两个词时也是）：正文里写着的 KBMEDIA… 是人家的原话，不能删（T99）
        return markdown
    seen: set[int] = set()

    def picture(m: re.Match) -> str:
        n = int(m.group(1) or m.group(2))
        it = items[n] if n < len(items) and items[n].kind == "image" else None
        if it is None:
            return ""
        if m.group(2):                                 # 光秃秃的假地址（比如在链接里）：换成真地址
            return it.markdown[it.markdown.rindex("](") + 2:-1]
        return it.markdown

    markdown = FAKE.sub(picture, markdown)

    def take(m: re.Match) -> Item | None:
        n = int(m.group(1))
        if n >= len(items) or n in seen:
            return None
        seen.add(n)
        return items[n]

    out: list[str] = []
    for line in markdown.split("\n"):
        if "KBMEDIA" not in line:
            out.append(line)
            continue
        pieces: list[str] = []                         # 这一行拆出来的几段：文字、表格交替
        cur, pos = "", 0
        for m in TOKEN.finditer(line):
            cur += line[pos:m.start()]
            pos = m.end()
            it = take(m)
            if it is None:
                continue
            if it.kind == "image":
                cur += it.markdown
            else:
                pieces.append(cur)
                pieces.append("\x00" + it.markdown)
                cur = ""
        cur += line[pos:]
        pieces.append(cur)
        if len(pieces) == 1:
            text = re.sub(r"KBMEDIA\w*", "", pieces[0]).rstrip()
            if not _LINE_MARKERS.fullmatch(text):     # 只剩没对上的占位符（和引用、列表的前缀）的行整行去掉
                out.append(text)
            continue
        for k, p in enumerate(pieces):
            if p.startswith("\x00"):
                if out and out[-1].strip():
                    out.append("")
                out += [p[1:], ""]
            else:
                p = re.sub(r"KBMEDIA\w*", "", p)
                if _LINE_MARKERS.fullmatch(p):         # 只剩引用、列表的前缀：丢掉
                    continue
                out.append(p.strip() if k else p.rstrip())
    md = "\n".join(out)
    md = re.sub(r"KBMEDIA\w*", "", md)
    return re.sub(r"\n{3,}", "\n\n", md).strip("\n")
