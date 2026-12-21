"""代码块保真：在正文提取之前把网页里的代码容器单独取出来，换成占位符；提取之后再换回围栏代码块。

网页上的代码抓下来会乱，通常是三种原因：每行代码包在一个单独的标签里；行号占了单独的一列；
用换行标签代替了换行符。通用的正文提取器把它们当普通段落处理，换行和缩进就丢了。
这里不让提取器碰代码：freeze() 先把每个代码容器换成 <p>KBCODEBLOCK0000X</p>，thaw() 最后换回来。

三条不变量：
  1. 围栏里的文本等于“人在浏览器里选中这段代码复制出来的文本”（去掉开头的一个换行和结尾的空白行）。
  2. 代码块生成之后，后面的步骤不改它的任何字符（用 hashes() 核对）。
  3. 语言只来自页面自己的声明或高精度规则，判断不了就留空，不让模型猜。

规格：docs/04-PIPELINE.md 第 3 节。这个模块不依赖 kb 的其他模块；网页解析用 lxml，没有它时 freeze 原样返回。
"""
from __future__ import annotations

import copy
import hashlib
import html as _html
import json
import re
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Iterator

MAX_BLOCKS = 2000
TOKEN = re.compile(r"KBCODEBLOCK(\d{4})X")


@dataclass
class CodeBlock:
    lang: str        # 归一化后的语言名；不知道就是 ""
    text: str        # 代码原文：\n 换行，开头没有空行，结尾没有空白行，也没有末尾换行


# ---------------------------------------------------------------- 围栏：生成与解析

# 和 CommonMark 的差别：行首允许任意多的空白（0.3 入库的文档里有缩进在列表项里的围栏，按原来的规则它们是代码块）。
_OPEN = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def _open(line: str) -> tuple[str, int, str] | None:
    m = _OPEN.match(line)
    if not m or (m.group(1)[0] == "`" and "`" in m.group(2)):       # 反引号围栏的语言标注里不能有反引号
        return None
    info = m.group(2).strip().split()
    return m.group(1)[0], len(m.group(1)), (info[0] if info else "")


def iter_fences(lines: list[str]) -> Iterator[tuple[int, int, str, bool]]:
    """找出全部围栏代码块，给出 (开始行, 结束行, 语言, 有没有结束围栏)，行号从 0 数、两头都包含。
    结束围栏要和开始的是同一种字符、长度不小于开始的；到文末还没结束的，到文末都算这个代码块。
    split_blocks、fenced 和各处“是不是代码块”的判断都用这一套规则，否则会一个认为在代码块里、另一个认为不在。"""
    i, n = 0, len(lines)
    while i < n:
        o = _open(lines[i])
        if not o:
            i += 1
            continue
        ch, size, lang = o
        close = re.compile(r"^\s*" + re.escape(ch) + "{" + str(size) + r",}\s*$")
        j = i + 1
        while j < n and not close.match(lines[j]):
            j += 1
        yield i, min(j, n - 1), lang, j < n
        i = j + 1


def is_fence(block: str) -> bool:
    """这个段落是不是围栏代码块（第一行是开始围栏）。"""
    return _open(block.split("\n", 1)[0]) is not None


def is_closed(block: str) -> bool:
    """围栏代码块有没有结束围栏。没有的是“到文末都算代码”的那一种。"""
    lines = block.split("\n")
    return any(closed for _, _, _, closed in list(iter_fences(lines))[:1])


def fenced(md: str) -> list[CodeBlock]:
    """一篇 Markdown 里的全部围栏代码块，按出现顺序。"""
    lines = md.replace("\r\n", "\n").split("\n")
    out = []
    for a, b, lang, closed in iter_fences(lines):
        out.append(CodeBlock(lang, "\n".join(lines[a + 1:b if closed else b + 1])))
    return out


def hashes(md: str) -> list[str]:
    """每个代码块原文的 SHA-256（不含围栏行和语言标注），按出现顺序。"""
    return [hashlib.sha256(b.text.encode("utf-8")).hexdigest() for b in fenced(md)]


def combined_sha(hs: list[str]) -> str:
    return hashlib.sha256("".join(h + "\n" for h in hs).encode()).hexdigest() if hs else ""


def fence(block: CodeBlock) -> str:
    """生成一个围栏代码块。围栏比代码里最长的一串反引号多一个，所以代码里有 ``` 也不会把围栏提前结束。"""
    longest = max((len(m) for m in re.findall(r"`+", block.text)), default=0)
    bar = "`" * max(3, longest + 1)
    return f"{bar}{block.lang}\n{block.text}\n{bar}"


# ---------------------------------------------------------------- 语言

_ALIAS_GROUPS = {
    "javascript": "js node nodejs mjs cjs ecmascript", "typescript": "ts", "python": "py py3 python3 python2",
    "bash": "sh shell zsh shellscript ksh bsh", "console": "terminal shell-session shellsession", "yaml": "yml",
    "cpp": "c++ cxx cc hpp", "csharp": "c# cs", "go": "golang", "rust": "rs", "ruby": "rb", "kotlin": "kt kts",
    "objectivec": "objc objective-c obj-c", "markdown": "md mdown", "html": "htm xhtml html-basic html5", "php": "html-php",
    "dockerfile": "docker", "makefile": "make mk", "powershell": "ps ps1 pwsh", "batch": "bat cmd batchfile dos",
    "sql": "mysql pgsql postgres postgresql plsql sqlite tsql", "nginx": "nginxconf", "ini": "cfg properties",
    "latex": "tex", "protobuf": "proto", "vbnet": "vb", "asm": "nasm x86asm assembly", "haskell": "hs",
    "elixir": "ex exs", "erlang": "erl", "perl": "pl", "julia": "jl", "fsharp": "f# fs",
    "": "text txt plain plaintext none nohighlight no-highlight default auto undefined null code",
}
LANG_ALIASES: dict[str, str] = {a: name for name, group in _ALIAS_GROUPS.items() for a in group.split()}
KNOWN_LANGS: set[str] = set(LANG_ALIASES) | {n for n in _ALIAS_GROUPS if n} | set(
    "c java php swift scala dart lua r matlab groovy json json5 jsonc xml css scss sass less sql toml ini diff graphql vue "
    "svelte jsx tsx http apache vim awk sed clojure lisp scheme ocaml zig nim solidity wasm regex mermaid plantuml csv".split())


def norm_lang(value: str | None) -> str:
    """页面上写的语言名 → 归一后的名字。不认识的、表示“没有语言”的都返回空串。"""
    v = (value or "").strip().lower()
    if v not in KNOWN_LANGS:
        return ""
    v = LANG_ALIASES.get(v, v)
    return v if re.fullmatch(r"[a-z0-9+#._-]{1,20}", v) else ""


_BASH_CMDS = ("apt apt-get yum dnf brew pip pip3 npm npx yarn pnpm git docker docker-compose kubectl helm curl wget cd ls mkdir rm "
              "cp mv cat echo export source chmod chown systemctl service ssh scp tar unzip make cmake python python3 node go "
              "cargo conda ollama kb qmd").split()
_BASH_LINE = re.compile(r"^(?:\$ )?(?:sudo )?(?:" + "|".join(re.escape(c) for c in _BASH_CMDS) + r")(?:\s|$)")
_HTML_TAGS = re.compile(r"<(?:div|span|p|a|ul|li|script|head|body|table|form|input|img|link|meta|h[1-6])\b", re.I)
_JS = (r"^\s*import\s+.+\s+from\s+['\"]", r"^\s*(?:const|let|var)\s+\w+\s*=\s*require\(", r"module\.exports", r"console\.log\(",
       r"document\.(?:getElementById|querySelector)")


def _select_from(text: str) -> bool:
    """SELECT … FROM 算不算 SQL。说明文字里的 “Select a file from the menu” 以前也算（0.10.1 收紧）：
    两个词都是大写；或者要取的那一段里有 * , ( ；或者整句就是 select 一个名字 from 一个名字。"""
    for m in re.finditer(r"^\s*(SELECT)\b([\s\S]{0,400}?)\b(FROM)\b[ \t]*([^\n]*)", text, re.M | re.I):
        if (m.group(1) == "SELECT" and m.group(3) == "FROM") or re.search(r"[*,(]", m.group(2)):
            return True
        if re.fullmatch(r"\s+[\w.`\"]+\s+", m.group(2)) and re.fullmatch(
                r"[\w.`\"\[\]]+(?:\s+(?:as\s+)?\w+)?\s*;?\s*|[\w.`\"\[\]]+(?:\s+(?:as\s+)?\w+)?\s+(?:where|join|inner|left|right|order|group|limit|having|union)\b.*",
                m.group(4), re.I) and not re.search(r"\b(?:the|a|an|your|this|that)\b", m.group(0), re.I):
            return True       # T101：表名后面可以跟别名、where/join/order…（T100 收得太紧，连 select name from users where id = 1; 都不认了）
    return False


def detect_lang(text: str) -> str:
    """页面没有声明语言时，用高精度规则判断。每条都宁可漏判不可错判；都不中返回空串。只读文本，不联网、不调用模型。"""
    M = re.MULTILINE
    lines = text.split("\n")
    body = [ln for ln in lines if ln.strip()]
    first = lines[0] if lines else ""
    stripped = text.lstrip()
    code_lines = [ln for ln in body if not ln.lstrip().startswith(("#", "//"))]
    first_code = code_lines[0].strip() if code_lines else ""
    ends_brace = any(ln.rstrip().endswith((";", "{")) for ln in body)

    if first.startswith("#!"):                                                              # 1 解释器
        for key, lang in (("bash", "bash"), ("zsh", "bash"), ("ksh", "bash"), ("python", "python"), ("node", "javascript"),
                          ("perl", "perl"), ("ruby", "ruby"), ("php", "php"), ("sh", "bash")):
            if re.search(r"(?:^|[/\s])" + key + r"[\d.]*(?:\s|$)", first[2:]):
                return lang
        return ""
    if stripped.startswith("<?php"):                                                        # 2
        return "php"
    if re.match(r"<!DOCTYPE html|<html[\s>]", stripped, re.I):                              # 3
        return "html"
    if stripped.startswith("<?xml"):                                                        # 4
        return "xml"
    if stripped[:1] in ("{", "[") and len(stripped.strip()) >= 2:                           # 5
        try:
            if isinstance(json.loads(stripped), (dict, list)):
                return "json"
        except ValueError:
            pass
    if re.match(r"FROM\s+\S+", first_code) and re.search(                                   # 6
            r"^(?:RUN|CMD|COPY|ADD|ENTRYPOINT|WORKDIR|EXPOSE|ENV|ARG)\s", text, M):
        return "dockerfile"
    if re.search(r"^diff --git ", text, M) or re.search(r"^--- .*\n\+\+\+ ", text, M) \
            or len(re.findall(r"^@@ ", text, M)) >= 2:                                      # 7
        return "diff"
    if _select_from(text) or re.search(r"^\s*(?:INSERT\s+INTO\b|UPDATE\s+[\w.`\"]+\s+SET\b|DELETE\s+FROM\b|"
                 r"CREATE\s+(?:TABLE|INDEX|VIEW|DATABASE)\b|ALTER\s+TABLE\b|DROP\s+TABLE\b)", text, M | re.I):   # 8
        return "sql"
    if re.search(r"^\s*#include\s*[<\"]", text, M):                                         # 9
        cpp = re.search(r"std::|using namespace|template\s*<|\bcout\b|#include\s*<(?:iostream|vector|string|map|memory|algorithm)>", text)
        return "cpp" if cpp else "c"
    # 10：光有 package 一行不够（Kotlin、Scala、Groovy 也这么写），还要有一处 Go 自己的写法（0.10.1）
    if re.fullmatch(r"package\s+\w+", first_code) and (len(code_lines) == 1 or re.search(
            r"^func\s+[\w(]|^import\s*(?:\(|\")|^import\s+[\w.]+\s+\"|^(?:const|var)\s*\(|^type\s+\w+\s+(?:struct|interface|func|map|\[|\w+\s*$)|:=", text, M)):
        return "go"
    if re.search(r"^package\s+[\w.]+;", text, M) or re.search(r"^import\s+java[\w.]*;", text, M) \
            or (re.search(r"\bclass\s+\w+", text) and "public static void main" in text):   # 11
        return "java"
    if re.search(r"^\s*(?:pub\s+)?fn\s+\w+\s*[(<]", text, M) and re.search(r"let mut |println!|use std::|impl |-> ", text):   # 12
        return "rust"
    if re.search(r"^\s*def\s+\w+\s*\(.*\)\s*(?:->.*)?:\s*$", text, M) or re.search(r"^\s*class\s+\w+(?:\(.*\))?:\s*$", text, M) \
            or re.search(r"^if __name__ == ['\"]__main__['\"]:", text, M) or re.search(r"^from\s+[\w.]+\s+import\s+\S", text, M) \
            or (re.search(r"^import\s+[\w.]+(?:\s+as\s+\w+)?\s*$", text, M) and not ends_brace
                and not re.search(r"^\s*(?:func|fun|val|let|var|package|public|private|struct|extension)\s+[A-Za-z_]", text, M)):       # 13：Swift、Kotlin、Haskell 也有单独一行的 import（0.10.1）
        return "python"
    if any(re.search(p, text, M) for p in _JS) or (re.search(r"^\s*(?:const|let)\s+\w+\s*=", text, M) and "=>" in text):   # 14、15
        ts = re.search(r"interface\s+\w+\s*\{|:\s*(?:string|number|boolean)\b|\bas\s+\w+;", text)
        return "typescript" if ts else "javascript"
    if re.search(r"^\s*(?:server|location|upstream|http|events)\b[^;{]*\{", text, M) and re.search(
            r"^\s*(?:listen|server_name|proxy_pass|root|worker_processes)\s+[^;]+;", text, M):          # 16
        return "nginx"
    if stripped.startswith("<") and len(_HTML_TAGS.findall(text)) >= 2 and re.search(r"</\w+>", text):   # 17
        return "html"
    if len(re.findall(r"[^{}]+\{\s*[\w-]+\s*:\s*[^;{}]+;", text)) >= 2 and "=" not in text and "function" not in text:   # 18
        return "css"
    if re.search(r"^\[[\w.\-\" ]+\]\s*$", text, M) and re.search(r"^[\w.-]+\s*=\s*\S", text, M):         # 19
        toml = re.search(r"^[\w.-]+\s*=\s*(?:\"|'|true\b|false\b)", text, M) or re.search(r"^\[\[.+\]\]\s*$", text, M)
        return "toml" if toml else "ini"
    keys = re.findall(r"^(\s*)(?:- )?([\w.-]+):(?:\s+\S.*)?$", text, M)                     # 20
    if len(keys) >= 3 and not ends_brace:
        top = {k for indent, k in keys if not indent}
        if first.strip() == "---" or top & set("apiVersion kind metadata spec services version name on jobs steps image".split()):
            return "yaml"
    if code_lines and sum(1 for ln in code_lines if _BASH_LINE.match(ln.strip())) / len(code_lines) >= 0.6:   # 21
        return "bash"
    return ""


def detect_language(text: str, hints: tuple[str, ...] | list[str] = ()) -> str:
    """先看页面给的提示（类名、属性值），再用规则。"""
    for h in hints:
        lang = norm_lang(h)
        if lang:
            return lang
    return detect_lang(text)


# ---------------------------------------------------------------- 兜底：把排成普通段落的代码认回来（清洗阶段用）

SYM = set("{}[]()<>;=|&$#@`*+/\\_^~%\"'")           # 不含 , . : - ! ?，它们在普通文字里太常见
SYM_HIGH, SYM_LOW = 0.12, 0.06
KW_HIGH, KW_LOW = 0.5, 0.25
END_MIN, INDENT_MIN = 0.5, 0.3
CJK_PENALTY, CJK_VETO = 0.15, 0.3
LONG_LINE = 120
MAX_RANGE = 200
_CODE_LINE = [re.compile(p, f) for p, f in (
    (r"^(def|class|import|from|return|if|elif|else|for|while|try|except|finally|with|function|const|let|var|public|private|"
     r"protected|static|void|package|func|fn|use|struct|enum|interface|type|namespace|using|echo|export|source|sudo)\b", 0),
    (r"^#(include|define|ifdef|ifndef|endif|pragma)\b", 0),
    (r"^(SELECT|INSERT|UPDATE|DELETE|CREATE|ALTER|DROP)\b", re.I),
    (r"^(apt|apt-get|yum|dnf|brew|pip3?|npm|npx|yarn|pnpm|git|docker|docker-compose|kubectl|helm|curl|wget|cd|ls|mkdir|rm|cp|mv|"
     r"cat|chmod|chown|systemctl|ssh|scp|tar|make|python3?|node|go|cargo|java|conda)(\s|$)", 0),
    (r"^[\w.$\[\]\"']+\s*[+\-*/]?=\s*\S", 0),
    (r"^[\w.-]+:\s*\S*$", 0),
    (r"^</?[A-Za-z][^>]*>\s*$", 0),
    (r"^[\w.$]+\([^)]*\)\s*[;{]?$", 0),
    (r"^[}\])]+[;,]?$", 0),
)]
_LINE_END = re.compile(r"(?:[;{}),\\:\](]|=>|->)$")
_CJK = re.compile(r"[㐀-鿿぀-ヿ가-힯]")
_COMMENT_LINE = re.compile(r"^(?://|/\*|\*|--|<!--|;|%|#!)")
_NOT_CODE = re.compile(r"^(?:#{1,6}\s|\|)")


def looks_like_code(lines: list[str]) -> bool:
    """一个段落（按行给）像不像代码。只用来核实模型指出的区间，不主动找代码。阈值见上面的常量。"""
    rows = [ln for ln in lines if ln.strip()]
    chars = [c for ln in rows for c in ln if not c.isspace()]
    if len(chars) < 4:
        return False
    cjk = len(_CJK.findall("".join(chars))) / len(chars)
    if cjk > CJK_VETO:
        return False
    sym = sum(1 for c in chars if c in SYM) / len(chars)

    def head(ln: str) -> str:
        return re.sub(r"^(?:\$ |> )", "", ln.lstrip())

    kw = sum(1 for ln in rows if any(p.search(head(ln)) for p in _CODE_LINE)) / len(rows)
    end = sum(1 for ln in rows if _LINE_END.search(ln.rstrip())) / len(rows)
    indent = sum(1 for ln in rows if ln.startswith(("  ", "\t"))) / len(rows)
    score = (2 if sym >= SYM_HIGH else 1 if sym >= SYM_LOW else 0) + (2 if kw >= KW_HIGH else 1 if kw >= KW_LOW else 0)
    score += (1 if end >= END_MIN else 0) + (1 if indent >= INDENT_MIN else 0)
    if cjk > CJK_PENALTY:
        score -= 2
    if len(re.findall("[。？！]", "".join(rows))) >= 2 and kw < KW_HIGH:
        score -= 2
    if len(rows) == 1 and len(rows[0]) > LONG_LINE and sym < SYM_HIGH:
        score -= 1
    return score >= 3 or (score == 2 and len(rows) >= 2)


def _comment_only(block: str) -> bool:
    rows = [ln.strip() for ln in block.split("\n") if ln.strip()]
    return bool(rows) and all(_COMMENT_LINE.match(ln) for ln in rows)


def accept_ranges(blocks: list[str], ranges: Any, excluded: set[int], marker: str = "") -> list[tuple[int, int]]:
    """模型说“这几段其实是代码”：逐个区间核实，返回采纳的 [(起, 止)]。excluded 是被删的和可疑的段落编号。"""
    if not isinstance(ranges, list):
        return []
    ok: list[tuple[int, int]] = []
    used: set[int] = set()
    for r in ranges:
        if not (isinstance(r, list) and len(r) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in r)):
            continue
        a, b = r
        if not (0 <= a <= b < len(blocks)) or b - a + 1 > MAX_RANGE:
            continue
        span = range(a, b + 1)
        if used & set(span) or excluded & set(span):
            continue
        parts = [blocks[i] for i in span]
        if len(parts) == 1 and parts[0].count("\n") < 2:
            continue                                         # 至少两段，或一段至少三行
        if any(is_fence(p) or _NOT_CODE.match(p) or "KBCODEBLOCK" in p or (marker and marker in p) for p in parts):
            continue
        if not all(looks_like_code(p.split("\n")) or (0 < k < len(parts) - 1 and _comment_only(p))
                   for k, p in enumerate(parts)):
            continue
        ok.append((a, b))
        used |= set(span)
    return ok


# ---------------------------------------------------------------- 站点规则

@dataclass(frozen=True)
class SiteRule:
    hosts: tuple[str, ...]            # 主机名；匹配它本身和它的子域
    scope: str = ""                   # 正文区域的选择器；空 = 用通用的范围限制
    containers: tuple[str, ...] = ()  # 追加的容器选择器（先于通用规则）
    decorations: tuple[str, ...] = () # 追加的装饰选择器
    lines: tuple[str, ...] = ()       # 追加的行元素选择器
    lang_ignore: str = ""             # 不当作语言的类名（正则）
    handler: str = ""                 # 专用处理函数名（见 HANDLERS）
    fixes: str = ""                   # 这条规则对应哪种乱法（给人看）
    sample: str = ""                  # 对应的样本目录（tests/samples/code/<站点>/）


# 2026-12-08 用真实页面核对过的（T26，样本在 tests/samples/code/ 下 origin 为 real 的）：
#   github.com（说明页、文件页）、stackoverflow.com 和 superuser.com（只有渲染后的）、cnblogs.com（Markdown 编辑器和 SyntaxHighlighter）。
# 下面这几站的页面被登录或验证挡住，没拿到真实页面，规则仍然是凭对结构的了解写的，只有手写样本：
UNVERIFIED_SITES = ("wechat", "csdn", "juejin", "zhihu")
# 博客园“插入代码”带行号的那种（div.cnblogs_code）在抓到的三篇里没有出现，也还只有手写样本。
SITE_RULES: tuple[SiteRule, ...] = (
    SiteRule(hosts=("mp.weixin.qq.com",), scope="#js_content",
             containers=("section.code-snippet__fix", "pre[data-lang]", "pre.code-snippet__js"),
             decorations=("ul.code-snippet__line-index",), lang_ignore=r"^code-snippet",
             fixes="一行一个标签；行号占一列；第三方排版工具用 <br> 换行、&nbsp; 缩进", sample="wechat"),
    SiteRule(hosts=("blog.csdn.net",), scope="#content_views", containers=('pre[name="code"]',),
             decorations=("ul.pre-numbering", ".hljs-button", ".hide-preCode-box", ".code-edition", ".opt-box", ".signin"),
             lines=(".hljs-ln-code > .hljs-ln-line",),
             fixes="行号占一列；复制按钮的提示文字混进代码；行号表格", sample="csdn"),
    SiteRule(hosts=("juejin.cn",), scope=".article-viewer, .markdown-body, #article-root",
             decorations=(".copy-code-btn", ".code-block-extension-header"), lines=(".code-block-extension-codeLine",),
             fixes="语言角标和“复制代码”混进代码开头；带行号的版本每行一个标签", sample="juejin"),
    SiteRule(hosts=("zhihu.com",), scope=".RichText, .Post-RichText, .RichContent-inner", containers=("div.highlight",),
             fixes="提取器把 div.highlight 当普通块、吃掉空行", sample="zhihu"),
    SiteRule(hosts=("cnblogs.com",), scope="#cnblogs_post_body",
             containers=("div.cnblogs_code", "div.cnblogs_Highlighter", 'pre[class*="brush:"]'),
             decorations=(".cnblogs_code_toolbar", ".cnblogs_code_copy", ".cnblogs_code_collapse", "img.code_img_closed",
                          "img.code_img_opened"), handler="cnblogs_code",
             fixes="行号是代码文本里每行开头的一个带颜色的数字；工具栏在代码上下各一份", sample="cnblogs"),
    SiteRule(hosts=("github.com",), scope=".markdown-body, .js-comment-body, .blob-wrapper, .react-code-lines",
             containers=("div.highlight", "div.snippet-clipboard-content", "table.js-file-line-container"),
             decorations=("clipboard-copy", ".zeroclipboard-container", "td.blob-num", ".react-line-number"),
             lines=("td.blob-code", ".react-file-line"), fixes="复制按钮；文件页每行一个表格行、行号占一列", sample="github"),
    SiteRule(hosts=("stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com", "askubuntu.com",
                    "mathoverflow.net", "stackapps.com"), scope=".s-prose",
             containers=("pre.s-code-block", 'pre[class*="lang-"]'), decorations=(".js-code-copy", ".snippet-ctas", ".snippet-result"),
             fixes="提取器吃空行；一页多个回答时代码和回答对不上位置", sample="stackoverflow"),
)


def rules_json() -> str:
    """把选择器、装饰表达式、行元素规则、别名表导出成 JSON，供浏览器扩展用（extension/lib.js 里那份由
    scripts/sync_templates.py 用它重写）。这里是权威版本；fixes、sample 是给人看的，不导出。"""
    data = {
        "sites": [{"hosts": list(r.hosts), "scope": r.scope, "containers": list(r.containers), "decorations": list(r.decorations),
                   "lines": list(r.lines), "lang_ignore": r.lang_ignore, "handler": r.handler} for r in SITE_RULES],
        "decor": DECOR.pattern, "decor_tags": sorted(_DECOR_TAGS), "decor_attrs": sorted(_DECOR_ATTRS), "line_tags": sorted(_LINE_TAGS),
        "skip_ancestors": sorted(_SKIP_ANCESTORS), "skip_names": _SKIP_NAMES.pattern, "no_promote": sorted(_NO_PROMOTE),
        "lineno_tables": _LINENO_TABLES + ", " + _WRAPPED_TABLES, "lang_aliases": LANG_ALIASES, "known_langs": sorted(KNOWN_LANGS),
        "max_blocks": MAX_BLOCKS,
    }
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def site_rule(host: str) -> SiteRule | None:
    host = (host or "").lower().rstrip(".")
    for r in SITE_RULES:
        if any(host == h or host.endswith("." + h) for h in r.hosts):
            return r
    return None


# ---------------------------------------------------------------- 选择器（CSS 的一个小子集 → XPath，不增加依赖）

_COMPOUND = re.compile(r"([a-zA-Z][\w-]*|\*)?((?:[.#][\w-]+|\[[^\]]+\])*)")
_PART = re.compile(r"([.#])([\w-]+)|\[([\w:-]+)(?:([*^$]?=)[\"']?([^\"'\]]*)[\"']?)?\]")


def _xpath(selector: str) -> str:
    """支持：标签、.类、#id、[属性]、[属性="值"]、[属性*="值"]（及 ^=、$=）、后代（空格）、子代（>）、逗号并列。"""
    def lit(s: str) -> str:
        return "'" + s + "'" if "'" not in s else '"' + s + '"'

    paths = []
    for one in selector.split(","):
        tokens = re.findall(r">|[^\s>]+(?:\[[^\]]*\])*", one.strip())
        path, axis = "", "descendant-or-self::"
        for tok in tokens:
            if tok == ">":
                axis = "child::"
                continue
            m = _COMPOUND.fullmatch(tok)
            if not m:
                raise ValueError(f"不支持的选择器：{selector}")
            step = axis + (m.group(1) or "*")
            for cls_id, name, attr, op, val in _PART.findall(m.group(2)):
                if cls_id == ".":
                    step += f"[contains(concat(' ', normalize-space(@class), ' '), {lit(' ' + name + ' ')})]"
                elif cls_id == "#":
                    step += f"[@id={lit(name)}]"
                elif not op:
                    step += f"[@{attr}]"
                else:
                    step += {"=": f"[@{attr}={lit(val)}]", "*=": f"[contains(@{attr}, {lit(val)})]",
                             "^=": f"[starts-with(@{attr}, {lit(val)})]",
                             "$=": f"[substring(@{attr}, string-length(@{attr}) - {len(val) - 1})={lit(val)}]"}[op]
            path += ("/" if path else "") + step
            axis = "descendant::"
        paths.append(path)
    return " | ".join(paths)


def _select(root: Any, selector: str, include_root: bool = True) -> list[Any]:
    found = root.xpath(_xpath(selector))
    return found if include_root else [e for e in found if e is not root]


# ---------------------------------------------------------------- 找容器、去装饰、重建文本

DECOR = re.compile(r"(?:^|[-_])(?:gutter|line-?numbers?|ln-numbers?|ln-n|linenos?|lineno|numbering|line-index|copy|toolbar|code-lang|lang-label)(?:[-_]|$)",
                   re.I)
_DECOR_TAGS = {"button", "clipboard-copy", "svg", "textarea"}
# 带这些属性的元素不是代码：CodeMirror 6 编辑器最前面给读屏软件播报用的空 div[aria-live]（T38）
_DECOR_ATTRS = {"aria-live"}
_LINE_TAGS = {"div", "p", "li", "tr"}
_SKIP_ANCESTORS = {"nav", "header", "footer", "aside", "form"}
# 说的是“页面现在什么样”、不是“这里是侧栏”的名字不算，它们常挂在整页的外层容器上：
#   has-sidebar、with-comments 这类开头的（VitePress，T32）；sidebar-visible 这类以状态词结尾的（mdBook 写在 <html> 上，T36）；
#   带冒号的 Tailwind 变体类，比如 react.dev 正文外层的 lg:grid-cols-sidebar-content（T36）
_SKIP_NAMES = re.compile(r"^(?![^:]*:)(?!(?:has|with|without|no|show|hide)[-_])(?:.*[-_])?(?:comment|comments|reply|sidebar|recommend|related)"
                         r"(?:[-_](?!(?:visible|open|opened|closed|collapsed|expanded|hidden|shown|active)$)|$)", re.I)
_NO_PROMOTE = {"body", "html", "article", "main", "li", "td", "th", "blockquote"}
_LINENO_TABLES = "table.highlighttable, table.rouge-table, table.lntable, table.hljs-ln"
_WRAPPED_TABLES = "div.highlight table, figure.highlight table, div.highlighter-rouge table"


def _classes(el: Any) -> list[str]:
    return (el.get("class") or "").split()


def _is_el(node: Any) -> bool:
    return isinstance(node.tag, str)


def _cm_gap(el: Any) -> bool:
    """CodeMirror 6 只画看得见的那几十行，其余的用 .cm-content 里一个空的 div[contenteditable=false] 占着高度（T38）。"""
    parent = el.getparent()
    return (el.get("contenteditable") == "false" and "cm-line" not in _classes(el) and parent is not None
            and "cm-content" in _classes(parent) and not (el.text_content() or "").strip())


def _is_decor(el: Any) -> bool:
    if el.tag in _DECOR_TAGS or any(el.get(a) is not None for a in _DECOR_ATTRS) or _cm_gap(el):
        return True
    cls = _classes(el)
    if el.tag == "span" and ("ln" in cls or "lnt" in cls):          # Hugo chroma 的行号
        return True
    return any(DECOR.search(c) for c in cls)


def _strip_decor(root: Any, rule: SiteRule | None) -> None:
    """删掉容器里的装饰（行号、复制按钮、工具栏……），连同里面的文字。只看容器的子孙，不看容器自己：
    Prism 的行号插件给 pre 自己加了 line-numbers 类，不能因此把整个容器删了。"""
    def carries_code(el: Any) -> bool:      # code.has-numbering、pre.line-numbers：类名像装饰，里面却是代码
        return el.tag in ("code", "pre") and not re.fullmatch(r"[\d\s]*", el.text_content() or "")

    doomed = [el for el in root.iterdescendants() if _is_el(el) and _is_decor(el) and not carries_code(el)]
    for sel in (rule.decorations if rule else ()):
        doomed += _select(root, sel, include_root=False)
    for el in doomed:
        if el.getparent() is not None:
            el.drop_tree()               # 保留它后面紧跟的文本


def _line_word(el: Any) -> bool:
    return any("line" in re.split(r"[-_]", c) for c in _classes(el))


def _text_of(root: Any, rule: SiteRule | None = None, editor: bool = False) -> str:
    """按“人选中复制”的结果重建文本。root 是已经去掉装饰的容器副本。

    有的高亮器在行元素之间还放了真的换行或 <br>（不合并会每行多一个空行），有的行元素之间什么都没有（不补会连成一行）。
    soft 记着“上一次输出是不是行元素结束时补的换行”：紧跟其后的那一个真换行或 <br> 和它是同一个，吞掉。"""
    extra_lines = set()
    for sel in (rule.lines if rule else ()):
        extra_lines.update(_select(root, sel))
    out: list[str] = []
    state = {"soft": False, "events": 0, "last": ""}

    def emit(s: str) -> None:
        if s:
            out.append(s)
            state["last"] = s[-1]
        state["events"] += 1
        state["soft"] = False

    def text(s: str | None, pre: bool) -> None:
        if not s:
            return
        if not pre and "\n" in s:                        # 不在 pre 里：源码里为了排版加的换行在浏览器里不显示
            s = re.sub(r"^[ \t\r\n]*\n[ \t\r\n]*|[ \t\r\n]*\n[ \t\r\n]*$", "", s)
            s = re.sub(r"[ \t\r]*\n[ \t\r\n]*", " ", s)
            if not s:
                return
        s = s.replace("\xa0", " ")
        if editor:
            s = s.replace("​", "")
        if state["soft"]:
            s = s[2:] if s.startswith("\r\n") else s[1:] if s.startswith("\n") else s
            state["soft"] = False
            if not s:
                return
        emit(s)

    def walk(el: Any, pre: bool) -> None:
        kids = [k for k in el if _is_el(k)]
        code_lines = el.tag == "pre" and sum(1 for k in kids if k.tag == "code") >= 2
        text(el.text, pre)
        for kid in el:
            if not _is_el(kid):                          # 注释、处理指令：只要它后面的文本
                text(kid.tail, pre)
                continue
            if kid.tag == "br":
                if state["soft"]:
                    state["soft"] = False
                else:
                    emit("\n")
            else:
                line = kid.tag in _LINE_TAGS or _line_word(kid) or kid in extra_lines or (code_lines and kid.tag == "code")
                before = state["events"]
                walk(kid, pre or kid.tag == "pre")
                if line and (state["events"] == before or state["last"] != "\n"):
                    emit("\n")
                    state["soft"] = True
            text(kid.tail, pre)

    walk(root, root.tag == "pre")
    s = "".join(out).replace("\r\n", "\n").replace("\r", "\n")
    if s.startswith("\n"):
        s = s[1:]                                        # 浏览器解析 <pre> 时也会吃掉紧跟的第一个换行
    return re.sub(r"(?:\n[ \t]*)+$", "", s) if s.strip() else ""


def _cnblogs_code(root: Any) -> bool | None:
    """博客园“插入代码”：行号是每行开头一个青色的数字。认得准才删，认不准就不动。
    返回 True 已去掉行号；False 看着像有行号但没认准；None 没有行号。"""
    pres = [e for e in root.iter("pre")]
    if len(pres) != 1:
        return None
    pre = pres[0]

    def is_no(el: Any) -> bool:
        style = re.sub(r"\s+", "", (el.get("style") or "").lower())
        return el.tag == "span" and ("color:#008080" in style or "color:rgb(0,128,128)" in style) \
            and (el.text_content() or "").strip().isdigit()

    spans, at_start = [], (pre.text or "").rsplit("\n", 1)[-1] == ""
    for kid in pre:
        if not _is_el(kid):
            continue
        if at_start and is_no(kid):
            spans.append(kid)
        chunk = (kid.text_content() or "") + (kid.tail or "")
        at_start = chunk.rsplit("\n", 1)[-1] == "" if "\n" in chunk else (at_start and chunk == "")
    if not spans:
        return None
    total = len(re.sub(r"\s+$", "", pre.text_content() or "").lstrip("\n").split("\n"))
    nums = [int(s.text_content().strip()) for s in spans]
    if len(spans) < 2 or len(spans) != total or any(b - a != 1 for a, b in zip(nums, nums[1:])):
        return False
    for s in spans:
        if (s.tail or "").startswith(" "):
            s.tail = s.tail[1:]              # 行号后面紧跟的那一个空格
        s.drop_tree()
    return True


HANDLERS: dict[str, Callable[[Any], bool | None]] = {"cnblogs_code": _cnblogs_code}


def _lang_of(el: Any, rule: SiteRule | None) -> str:
    ignore = re.compile(rule.lang_ignore) if rule and rule.lang_ignore else None
    codes, pres = list(el.iter("code")), list(el.iter("pre"))
    parent = el.getparent()
    sh = next((d for d in el.iter("div") if "syntaxhighlighter" in _classes(d)), None)   # 可能包在站点自己的容器里面
    chain = [codes[0] if codes else None, pres[0] if pres else None, sh, el, parent, parent.getparent() if parent is not None else None]
    for node in chain:
        if node is None or not _is_el(node):
            continue
        cands = [node.get("data-lang"), node.get("data-language")]
        if node.tag in ("code", "pre"):
            cands.append(node.get("lang"))
        cls = [c for c in _classes(node) if not (ignore and ignore.search(c))]
        # highlight.js 高亮时先加 hljs、再把它自己猜的语言加成 language-xxx：排在 hljs 后面的不是作者声明的，不采用
        # （博客园上没写语言的输出块会被猜成 markdown；原始页里没有这个类，两边要一致）
        declared = cls[:cls.index("hljs")] if "hljs" in cls else cls
        for c in declared:
            m = re.fullmatch(r"(?:language|lang)-(.+)", c)
            if m:
                cands.append(m.group(1))
        for c in cls:
            m = re.fullmatch(r"highlight-(?:source|text)-(.+)", c) or re.fullmatch(r"highlight-(.+)", c)
            if m:
                cands.append(m.group(1))
        m = re.search(r"brush:\s*([\w+#-]+)", (node.get("class") or "") + " " + (node.get("data-brush") or ""))
        if m:
            cands.append(m.group(1))
        # SyntaxHighlighter 渲染后是 div.syntaxhighlighter.<语言>，原来 pre 上的 brush: 已经没有了
        if ("hljs" in cls or "syntaxhighlighter" in cls or (node.tag in ("figure", "div") and "highlight" in cls)
                or (node.tag == "pre" and node.get("name") == "code")):
            cands += [c for c in cls if c.lower() in KNOWN_LANGS]
        if "sp-cm" in cls:                                # Sandpack（react.dev 的代码块和在线示例）：语言写在 sp-<语言> 类上（T36）
            cands += [c[3:] for c in cls if c.startswith("sp-") and c[3:].lower() in KNOWN_LANGS]
        for c in cands:
            lang = norm_lang(c)
            if lang:
                return lang
    return ""


def _lineno_table(table: Any) -> bool:
    """行号表格：同一行里一个单元格是行号（类名是装饰，或文本只有数字和空白），另一个单元格里是代码。"""
    for tr in table.iter("tr"):
        cells = [c for c in tr if _is_el(c) and c.tag in ("td", "th")]
        gutter = [c for c in cells if any(DECOR.search(x) for x in _classes(c))
                  or re.fullmatch(r"[\d\s]+", c.text_content() or "x")]
        code = [c for c in cells if c not in gutter and (c.xpath("descendant-or-self::pre")
                                                         or any("code" in x.lower() for x in _classes(c)))]
        if gutter and code:
            return True
    return False


def _host_of(doc: Any, url: str) -> str:
    host = urllib.parse.urlsplit(url).hostname if url else ""
    if host:
        return host
    for xp in ("//link[@rel='canonical']/@href", "//meta[@property='og:url']/@content"):   # 本地 HTML 文件没有网址
        for v in doc.xpath(xp):
            host = urllib.parse.urlsplit(str(v)).hostname
            if host:
                return host
    return ""


def _find_key(obj: Any, key: str, depth: int = 0) -> Any:
    if depth > 12:
        return None
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                found = _find_key(v, key, depth + 1)
                if found is not None:
                    return found
    return None


def _github_blob(doc: Any, url: str) -> None:
    """GitHub 文件页（2023 年起的界面）：页面上只画出看得见的那几十行，整份文件在内嵌的 JSON（rawLines）里。
    找到就把代码区换成一个完整的 pre，后面按普通代码块处理；找不到时什么都不动，由通用规则照旧处理。"""
    areas = _select(doc, ".react-code-lines")
    if not areas:
        return
    lines = None
    for sc in doc.iter("script"):
        if sc.get("type") == "application/json" and '"rawLines"' in (sc.text or ""):
            try:
                lines = _find_key(json.loads(sc.text), "rawLines")
            except ValueError:
                lines = None
            if lines:
                break
    if not (isinstance(lines, list) and lines and all(isinstance(x, str) for x in lines)):
        return
    area = areas[0]
    name = urllib.parse.unquote(urllib.parse.urlsplit(url or "").path.rsplit("/", 1)[-1])
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else name.lower()
    for kid in list(area):
        area.remove(kid)
    area.text = None
    pre = area.makeelement("pre")
    code = area.makeelement("code")
    if norm_lang(ext):
        code.set("class", f"language-{ext}")
    code.text = "\n".join(lines)
    pre.append(code)
    area.append(pre)


def freeze(html: str, url: str = "", normalized: bool = False) -> tuple[str, list[CodeBlock], list[str]]:
    """找出代码容器，换成占位段落。返回 (带占位符的 HTML, 代码块列表, 说明)。
    normalized：页面是新版扩展送来的，pre[data-kb-code] 里已经是在浏览器里归一化好的代码，直接采用。"""
    if "KBCODEBLOCK" in html:
        return html, [], ["页面里已有占位符字样，跳过了代码块归一化"]
    if not re.search(r"<(?:pre|code)\b|syntaxhighlighter|CodeMirror|cm-editor|blob-code|react-file-line|react-code-lines", html, re.I):
        return html, [], []
    try:
        from lxml import html as LH
    except ImportError:
        return html, [], ["未安装 lxml，跳过了代码块归一化，代码的换行和缩进可能不准"]
    try:
        doc = LH.document_fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", html))
    except Exception:
        return html, [], ["页面解析失败，跳过了代码块归一化"]
    rule = site_rule(_host_of(doc, url))
    if rule and rule.sample == "github":
        _github_blob(doc, url)
    scopes = set(_select(doc, rule.scope)) if rule and rule.scope else set()

    def in_scope(el: Any) -> bool:
        chain = [el, *el.iterancestors()]
        if rule and rule.scope:
            return any(a in scopes for a in chain)
        return not any(a.tag in _SKIP_ANCESTORS or _SKIP_NAMES.search(a.get("id") or "")
                       or any(_SKIP_NAMES.search(c) for c in _classes(a)) for a in chain[1:])

    # ---- 收集候选：扩展已归一化的 → 站点规则 → 通用规则 ----
    kinds: dict[Any, str] = {}

    def claim(els: list[Any], kind: str) -> None:
        for el in els:
            if _is_el(el) and el not in kinds:
                kinds[el] = kind

    if normalized:
        claim(_select(doc, "pre[data-kb-code]"), "ready")
    for sel in (rule.containers if rule else ()):
        claim(_select(doc, sel), "site")
    claim(_select(doc, ".syntaxhighlighter"), "g1")
    claim([t for t in _select(doc, _LINENO_TABLES + ", " + _WRAPPED_TABLES) if _lineno_table(t)], "g2")
    claim(_select(doc, ".CodeMirror, .cm-editor"), "editor")
    claim([p for p in doc.iter("pre") if not re.fullmatch(r"[\d\s]*", p.text_content() or "")], "g4")     # 只有数字的 pre 是行号列
    claim([c for c in doc.iter("code") if not any(a.tag == "pre" for a in c.iterancestors())
           and (c.xpath("descendant::br") or sum(1 for k in c.iterdescendants()
                                                 if _is_el(k) and (k.tag in _LINE_TAGS or _line_word(k))) >= 2)], "g5")
    # 互相嵌套的只留最外层；不在正文区域里的保持原样，由提取器照旧处理
    chosen = [el for el in doc.iter() if el in kinds and in_scope(el) and not any(a in kinds for a in el.iterancestors())]

    blocks: list[CodeBlock] = []
    notes: list[str] = []
    placed: dict[Any, Any] = {}
    for el in chosen:
        if len(blocks) >= MAX_BLOCKS:
            notes.append(f"代码块超过 {MAX_BLOCKS} 个，其余的没有做归一化")
            break
        kind = kinds[el]
        if kind == "ready":
            # 扩展写的是 <pre data-kb-code><code>文本</code></pre>：紧跟 <code> 的换行，解析和序列化都不会动它
            text = re.sub(r"(?:\n[ \t]*)+$", "", (el.text_content() or "").replace("\r\n", "\n"))
            lang = norm_lang(el.get("data-lang")) or detect_lang(text)
        else:
            work = copy.deepcopy(el)
            work.tail = None
            if kind == "editor" and any(_cm_gap(k) for k in work.iterdescendants() if _is_el(k)):
                note = "在线编辑器里的代码只取到了页面上画出来的部分"
                if note not in notes:
                    notes.append(note)
            _strip_decor(work, rule)
            if rule and rule.handler and HANDLERS[rule.handler](work) is False:
                note = "博客园代码块的行号没能识别"
                if note not in notes:
                    notes.append(note)
            text = _text_of(work, rule, editor=kind == "editor")
            lang = _lang_of(el, rule) or detect_lang(text)
        if not text.strip():
            continue                                      # 空容器不冻结
        # 向上提升：父元素里除了这个容器只剩装饰（语言角标、复制按钮）时，连父元素一起换掉。只影响换掉哪个元素
        target = el
        for _ in range(3):
            parent = target.getparent()
            if parent is None or parent.tag in _NO_PROMOTE or parent in scopes:
                break
            probe = copy.deepcopy(parent)
            probe.tail = None
            twin = probe[parent.index(target)]
            twin.drop_tree()
            _strip_decor(probe, rule)
            if (probe.text_content() or "").strip() or probe.xpath("descendant::img"):
                break
            target = parent
        if rule and rule.decorations:                     # 解析器会把 pre 里的 ul 之类挪到 pre 后面：紧跟着的装饰一并删掉
            doomed = {d for sel in rule.decorations for d in _select(doc, sel)}
            nxt = target.getnext()
            while nxt is not None and nxt in doomed and not (target.tail or "").strip():
                target.tail = nxt.tail
                nxt.getparent().remove(nxt)
                nxt = target.getnext()
        holder = target.makeelement("p")
        holder.text = f"KBCODEBLOCK{len(blocks):04d}X"
        outer_p = next((a for a in target.iterancestors() if a.tag == "p"), None)
        holder.tail = target.tail
        target.tail = None
        parent = target.getparent()
        if parent is None:
            continue
        if outer_p is not None and parent is outer_p and outer_p.getparent() is not None:
            # 容器直接在 p 里（非法嵌套）：把 p 从这里断成两段，占位段落夹在中间，前后文字的顺序不变
            rest = outer_p.makeelement("p")
            rest.text, holder.tail = holder.tail, None
            for sib in list(target.itersiblings()):
                rest.append(sib)
            outer_p.remove(target)
            anchor = placed.get(outer_p, outer_p)        # 前半段里更深处的代码块已经排在 p 后面了：接在它们后面
            rest.tail, anchor.tail = anchor.tail, None
            anchor.addnext(holder)
            if (rest.text or "").strip() or len(rest):
                holder.addnext(rest)
            else:
                holder.tail = rest.tail
        elif outer_p is not None and outer_p.getparent() is not None:    # 在 p 里更深的地方：占位段落放到那个 p 之后，多个时保持先后
            tail, holder.tail = holder.tail, None
            prev = target.getprevious()
            parent.remove(target)
            if tail:                                                     # 容器后面的文字留在原处
                if prev is not None:
                    prev.tail = (prev.tail or "") + tail
                else:
                    parent.text = (parent.text or "") + tail
            anchor = placed.get(outer_p, outer_p)
            holder.tail, anchor.tail = anchor.tail, None
            anchor.addnext(holder)
            placed[outer_p] = holder
        else:
            parent.replace(target, holder)
        blocks.append(CodeBlock(lang, text))
    if not blocks:
        return html, [], notes
    return LH.tostring(doc, encoding="unicode"), blocks, notes


def scope_only(html: str, url: str = "") -> str:
    """只留站点规则划定的正文区域（多个时按原来的先后，用分隔线隔开），其余全部去掉。没有规则、找不到区域时返回空串。
    用在提取器丢了代码占位符的时候：问答页的每个回答都是正文，提取器却常常只留前几个。"""
    try:
        from lxml import html as LH
        doc = LH.document_fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", html))
    except Exception:
        return ""
    rule = site_rule(_host_of(doc, url))
    if not (rule and rule.scope):
        return ""
    found = _select(doc, rule.scope)
    scopes = [el for el in found if not any(a in found for a in el.iterancestors())]
    if not scopes:
        return ""
    title = (doc.findtext(".//title") or "").strip()
    parts = []
    for el in scopes:
        el.tail = None
        parts.append(LH.tostring(el, encoding="unicode"))
    return ("<html><head><title>" + _html.escape(title) + "</title></head><body><article>"
            + "\n<hr>\n".join(parts) + "</article></body></html>")


# ---------------------------------------------------------------- 解冻

_MARKERS_ONLY = re.compile(r"[\s>\-*+_~#]*(?:\d+[.)][\s>\-*+_~#]*)?")     # 写成这样才是线性的（T99；意思和原来一样）
MISSING_TITLE = "## 未能定位的代码块"


def thaw(markdown: str, blocks: list[CodeBlock], tail: bool = True) -> tuple[str, int]:
    """把占位符换成围栏代码块。返回 (Markdown, 没找到占位符的代码块个数)。
    围栏永远顶格、前后各留一个空行。tail=True 时，没找到位置的代码块按原来的先后顺序附在文末。"""
    if not blocks:
        return markdown, 0
    out: list[str] = []
    seen: set[int] = set()

    def put(n: int) -> None:
        if out and out[-1] != "":
            out.append("")
        out.append(fence(blocks[n]))
        out.append("")

    def line(s: str) -> None:
        if s == "" and out and out[-1] == "":
            return                                    # 围栏后面已经留了空行
        out.append(s)

    def take(m: re.Match) -> int | None:
        n = int(m.group(1))
        if n >= len(blocks) or n in seen:             # 同一个占位符出现第二次：提取器偶尔会重复段落
            return None
        seen.add(n)
        return n

    lines = markdown.split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i]
        if not TOKEN.search(ln):
            line(ln)
            i += 1
            continue
        if ln.lstrip().startswith("|"):               # 表格：单元格里放不下代码块，整张表之后依次放
            pend: list[int] = []

            def cell(m: re.Match) -> str:
                n = take(m)
                if n is None:
                    return ""
                pend.append(n)
                return f"（代码块 {len(pend)}，见表格下方）"

            while i < len(lines) and lines[i].lstrip().startswith("|"):
                line(TOKEN.sub(cell, lines[i]))
                i += 1
            for n in pend:
                put(n)
            continue
        pos = 0
        for m in TOKEN.finditer(ln):                  # 行里还有别的文字：在占位符处拆开
            before = ln[pos:m.start()]
            if not _MARKERS_ONLY.fullmatch(before):
                line(before.rstrip())
            n = take(m)
            if n is not None:
                put(n)
            pos = m.end()
        rest = ln[pos:]
        if not _MARKERS_ONLY.fullmatch(rest):
            line(rest.lstrip())
        i += 1
    while out and out[-1] == "":
        out.pop()
    missing = [n for n in range(len(blocks)) if n not in seen]
    if missing and tail:
        out += ["", MISSING_TITLE, "", f"以下 {len(missing)} 个代码块在原网页里，但正文提取时丢了位置，按原来的先后顺序附在这里。"]
        for n in missing:
            put(n)
        while out and out[-1] == "":
            out.pop()
    return "\n".join(out) + ("\n" if markdown.endswith("\n") else ""), len(missing)
