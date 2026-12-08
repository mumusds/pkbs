#!/usr/bin/env python3
"""把项目根目录里的模板文件复制进 kb/templates/，这样打成安装包之后 kb init 仍然找得到它们。

改了 design/ 下的样式表、kb.toml、AGENTS.md、CLAUDE.md、tools/enrich_md_for_rag.py 或 kb-contribute 技能之后运行一次；
测试 tests/test_tier3.py 的 PackagingTest 会检查两边是否一致。

另外把 kb/codeblocks.py 里的代码块规则写进 extension/lib.js（KB_CODE_RULES 两个标记之间）：改了站点规则、
装饰表达式或语言别名之后也要运行一次；tests/test_codeblocks.py 的 test_extension_rules_in_sync 检查两边一致。
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
RULES_MARK = re.compile(r"(/\*KB_CODE_RULES_BEGIN\*/).*?(/\*KB_CODE_RULES_END\*/)", re.S)


EXT_STYLES = (("design/tokens.css", "tokens.css"), ("design/ext.css", "ui.css"))
WEB_STYLES = ("design/tokens.css", "design/components.css", "design/web.css")     # 网页的 app.css 由这三份按顺序拼成


def web_css() -> str:
    head = "/* 这个文件是生成的：改 design/ 下的 tokens.css、components.css、web.css，再运行 python3 scripts/sync_templates.py */\n"
    return head + "".join(f"\n/* ===== {src} ===== */\n" + (ROOT / src).read_text(encoding="utf-8") for src in WEB_STYLES)


def sync_code_rules() -> bool:
    from kb import codeblocks
    path = ROOT / "extension" / "lib.js"
    old = path.read_text(encoding="utf-8")
    if len(RULES_MARK.findall(old)) != 1:
        raise SystemExit("extension/lib.js 里找不到 KB_CODE_RULES 标记（要正好一对）")
    new = RULES_MARK.sub(lambda m: m.group(1) + codeblocks.rules_json() + m.group(2), old)
    if new != old:
        path.write_text(new, encoding="utf-8")
    return new != old

FILES = ("kb.toml", "AGENTS.md", "CLAUDE.md", "tools/enrich_md_for_rag.py", ".claude/skills/kb-contribute/SKILL.md")

if __name__ == "__main__":
    for rel in FILES:
        dest = ROOT / "kb" / "templates" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or dest.read_bytes() != (ROOT / rel).read_bytes():
            shutil.copy2(ROOT / rel, dest)
            print("更新", dest.relative_to(ROOT))
    for name in ("sodium.js", "vault.js"):               # 扩展里的保险箱用和网页同一份加密代码
        src, dest = ROOT / "kb" / "web" / name, ROOT / "extension" / name
        if not dest.exists() or dest.read_bytes() != src.read_bytes():
            shutil.copy2(src, dest)
            print("更新", dest.relative_to(ROOT))
    for src, name in EXT_STYLES:                           # 扩展的样式就是设计稿的那一份
        dest = ROOT / "extension" / name
        if not dest.exists() or dest.read_bytes() != (ROOT / src).read_bytes():
            shutil.copy2(ROOT / src, dest)
            print("更新", dest.relative_to(ROOT))
    dest = ROOT / "kb" / "web" / "app.css"
    if not dest.exists() or dest.read_text(encoding="utf-8") != web_css():
        dest.write_text(web_css(), encoding="utf-8")
        print("更新", dest.relative_to(ROOT))
    if sync_code_rules():
        print("更新 extension/lib.js 里的代码块规则")
