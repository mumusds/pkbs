#!/usr/bin/env python3
"""把存下来的真实页面精简成可以放进仓库的图片、表格样本（T33）。

  python3 tests/samples/media/reduce.py <原始页面.html> <网址> <输出.html>

和代码块样本的 reduce.py 不同，这里留整个 <body>：提取器丢不丢图片、表格，看的是整页的结构
（外层容器的类名、导航和正文的比例），只留正文容器就测不出来了。
留下的：标签、嵌套、class、id、表格的 colspan / rowspan、图片的宽高。
去掉的：脚本、样式、内嵌的 SVG、iframe、注释、<head> 里除标题以外的东西、其余属性。
换掉的：所有的文字（字母换成 x、汉字换成“文”，数字、标点、空白不动，见 ../code/reduce.py 的 mask），
        图片说明也换；图片地址换成 img.example 上的编号，只留“有没有扩展名、是什么扩展名、带不带参数”，
        链接地址一律换成 #。

原始页面不进仓库。这个脚本只读本地文件，不联网。
"""
from __future__ import annotations

import argparse
import html as H
import importlib.util
import re
import sys
import urllib.parse
from pathlib import Path

_spec = importlib.util.spec_from_file_location("code_reduce", Path(__file__).resolve().parents[1] / "code" / "reduce.py")
_code = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_code)
mask = _code.mask

DROP_TAGS = ("script", "style", "svg", "iframe", "noscript", "template", "link", "meta", "video", "audio", "canvas", "object")
KEEP_ATTRS = {"class", "id", "colspan", "rowspan", "width", "height", "role", "lang", "hidden", "aria-hidden"}
IMAGE_ATTRS = ("src", "data-src", "data-original", "data-lazy-src", "data-actualsrc")
SRCSET_ATTRS = ("srcset", "data-srcset")


class Images:
    """同一个地址换成同一个编号。"""

    def __init__(self):
        self.seen: dict[str, str] = {}

    def __call__(self, url: str) -> str:
        url = url.strip()
        if not url or url.lower().startswith(("data:", "blob:")):
            return url if url.lower().startswith("data:") else ""
        if url not in self.seen:
            parts = urllib.parse.urlsplit(url)
            ext = re.search(r"\.(png|jpe?g|gif|webp|svg|avif|bmp)$", parts.path, re.I)
            name = f"{len(self.seen) + 1:02d}" + (ext.group(0).lower() if ext else "")
            query = "?w=600" if parts.query else ""
            self.seen[url] = (f"https://img.example/{name}" if parts.scheme or url.startswith("//") else f"/img/{name}") + query
        return self.seen[url]

    def srcset(self, value: str) -> str:
        out = []
        for part in value.split(","):
            bits = part.strip().split()
            if bits:
                out.append(" ".join([self(bits[0]), *bits[1:2]]))
        return ", ".join(out)


def _style(value: str) -> str:
    """只留宽、高：判断小图标要用。"""
    keep = re.findall(r"(?:max-)?(?:width|height)\s*:\s*\d+px", value or "")
    return "; ".join(keep)


def reduce(html: str, url: str, drop: list[str] | None = None) -> str:
    from lxml import html as LH
    doc = LH.document_fromstring(html)
    body = doc.find("body")
    if body is None:
        sys.exit("页面里没有 <body>")
    for xp in drop or []:                                # 太大的页面：去掉侧栏、目录这些（去掉以后要重新核对样本还能不能重现问题）
        for el in body.xpath(xp):
            if el.getparent() is not None:
                el.drop_tree()
    title = mask(doc.findtext(".//title") or "")
    images = Images()
    for el in list(body.iter()):
        if el.getparent() is None and el is not body:
            continue
        if not isinstance(el.tag, str) or el.tag in DROP_TAGS:             # 注释、脚本：整个去掉，后面跟着的文字留着
            el.tail = mask(el.tail)
            el.drop_tree()
            continue
        old = dict(el.attrib)
        el.attrib.clear()
        for name, value in old.items():
            if name in KEEP_ATTRS:
                el.set(name, value)
            elif name == "style" and _style(value):
                el.set("style", _style(value))
            elif el.tag in ("img", "source") and name in IMAGE_ATTRS:
                el.set(name, images(value))
            elif el.tag in ("img", "source") and name in SRCSET_ATTRS:
                el.set(name, images.srcset(value))
            elif name in ("alt", "title"):
                el.set(name, mask(value))
        if el.tag == "a" and "href" in old:
            el.set("href", "#")
        el.text = mask(el.text)
        if el is not body:
            el.tail = mask(el.tail)
    return ('<!DOCTYPE html>\n<html><head><meta charset="utf-8">'
            f'<title>{H.escape(title)}</title><link rel="canonical" href="{H.escape(url)}"></head>\n'
            + LH.tostring(body, encoding="unicode") + "\n</html>\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--drop", action="append", default=[], help="再去掉这些元素（XPath，可以写多次），页面太大时用")
    a = ap.parse_args()
    out = reduce(Path(a.src).read_text(encoding="utf-8", errors="replace"), a.url, a.drop)
    Path(a.out).write_text(out, encoding="utf-8")
    print(f"{a.out}：{len(out) / 1000:.0f} KB")


if __name__ == "__main__":
    main()
