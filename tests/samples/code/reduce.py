#!/usr/bin/env python3
"""把存下来的真实页面精简成可以放进仓库的样本：只留站点规则用到的结构，别人写的文字和代码都换掉。

  python3 tests/samples/code/reduce.py <原始页面.html> <网址> <输出.html> [--keep-text] [--max-scopes N]

留下的：`kb/codeblocks.py` 里这个站点规则的正文容器（scope）整棵子树，标签、嵌套、class、data-lang 这类属性原样；
        GitHub 文件页内嵌数据里的 rawLines（只留通到它的那一条路径）。
去掉的：正文容器以外的一切（导航、作者、评论、脚本、样式）、图片、链接地址、其余属性。
换掉的：正文容器里所有的文字。字母换成 x、汉字换成“文”，数字、标点、空白、换行不动，常见的关键字不动
        （保住缩进、空行、行号这些要测的结构，也让语言识别还有东西可看）。`--keep-text` 不换：只用于自己仓库的页面。

原始页面不进仓库。这个脚本只读本地文件，不联网。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from kb import codeblocks as cb  # noqa: E402

KEEP_ATTRS = {"class", "data-lang", "data-language", "lang", "name", "data-brush", "data-line-number", "data-kb-code"}
DROP_TAGS = ("script", "style", "svg", "img", "picture", "video", "audio", "iframe", "noscript", "link", "meta", "template", "textarea")
KEYWORDS = set("""def class return import from as if elif else for while in not and or is None True False try except finally raise with
yield lambda pass break continue global nonlocal print self async await function var let const new this typeof null undefined true false
echo curl cd ls sudo export then fi do done case esac pip python python3 git npm node kb""".split())


def mask(text: str | None) -> str | None:
    if not text:
        return text
    def word(m: re.Match) -> str:
        w = m.group(0)
        return w if w in KEYWORDS else re.sub(r"[a-z]", "x", re.sub(r"[A-Z]", "X", w))
    text = re.sub(r"[A-Za-z_][A-Za-z0-9_]*", word, text)
    return re.sub(r"[㐀-鿿豈-﫿぀-ヿ가-힯]", "文", text)


def _path_to(obj, key, path=()):
    if isinstance(obj, dict):
        if key in obj:
            return path + (key,)
        items = obj.items()
    elif isinstance(obj, list):
        items = enumerate(obj)
    else:
        return None
    for k, v in items:
        found = _path_to(v, key, path + (k,))
        if found:
            return found
    return None


def reduce(html: str, url: str, keep_text: bool = False, max_scopes: int = 0) -> str:
    from lxml import html as LH
    doc = LH.document_fromstring(html)
    host = cb._host_of(doc, url)
    rule = cb.site_rule(host)
    if rule is None:
        sys.exit(f"{host} 没有站点规则")
    scopes = cb._select(doc, rule.scope)
    scopes = [s for s in scopes if not any(a in scopes for a in s.iterancestors())]          # 只要最外层
    scopes = [s for s in scopes if s.xpath("descendant-or-self::pre | descendant-or-self::code | descendant::table")
              or cb._select(s, ".syntaxhighlighter, .react-file-line")]
    if max_scopes:
        scopes = scopes[:max_scopes]
    if not scopes:
        sys.exit("页面里没有找到这个站点的正文容器：可能是验证页，或者站点改版了")

    raw_lines = None                                     # GitHub 文件页：整份文件在内嵌的 JSON 里
    for sc in doc.iter("script"):
        if sc.get("type") == "application/json" and '"rawLines"' in (sc.text or ""):
            data = json.loads(sc.text)
            path = _path_to(data, "rawLines")
            node = data
            for k in path:
                node = node[k]
            lines = node if keep_text else [mask(x) for x in node]
            for k in reversed(path):
                lines = {k: lines} if isinstance(k, str) else [lines]
            raw_lines = (dict(sc.attrib), json.dumps(lines, ensure_ascii=False))
            break

    parts = []
    for scope in scopes:
        for el in list(scope.iter()):
            if not isinstance(el.tag, str) or el.tag in DROP_TAGS:       # 注释、脚本、图片之类：整个去掉
                if el is not scope:
                    if not keep_text:
                        el.tail = mask(el.tail)          # 它后面跟着的文字会并到前一个节点上，先换掉
                    el.drop_tree()
                continue
            keep_id = el is scope
            for name in list(el.attrib):
                if name not in KEEP_ATTRS and not (name == "id" and keep_id):
                    del el.attrib[name]
            if el.tag == "a":
                el.set("href", "#")
            if not keep_text:
                el.text, el.tail = mask(el.text), (mask(el.tail) if el is not scope else None)
        scope.tail = None
        parts.append(LH.tostring(scope, encoding="unicode"))
    head = ('<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>真实结构样本</title>'
            f'<link rel="canonical" href="{url}"></head>\n<body>\n')
    script = ""
    if raw_lines:
        attrs = "".join(f' {k}="{v}"' for k, v in raw_lines[0].items() if k in ("type", "data-target"))
        safe = raw_lines[1].replace("</", "<\\/")                   # 写在外面：3.11 的 f 字符串里不能有反斜杠
        script = f"<script{attrs}>{safe}</script>\n"
    return head + "\n".join(parts) + "\n" + script + "</body></html>\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src")
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--keep-text", action="store_true", help="不换文字：只用于自己仓库的页面")
    ap.add_argument("--max-scopes", type=int, default=0, help="最多留几个正文容器（一页很多回答时用）")
    a = ap.parse_args()
    out = reduce(Path(a.src).read_text(encoding="utf-8", errors="replace"), a.url, a.keep_text, a.max_scopes)
    Path(a.out).write_text(out, encoding="utf-8")
    print(f"{a.out}：{len(out) / 1000:.0f} KB")


if __name__ == "__main__":
    main()
