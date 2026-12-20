#!/usr/bin/env python3
"""把 extension/ 打成 Chromium 和 Firefox 两个包（docs/07-EXTENSION.md 第 5 节）。

用法：python3 scripts/build_extension.py [--out 目录]      默认输出到 dist/

  <out>/kb-extension-chromium/            可以直接“加载已解压的扩展程序”
  <out>/kb-extension-firefox/             可以在 about:debugging 里临时载入
  <out>/kb-extension-<浏览器>-<版本>.zip
  <out>/kb-extension-source-<版本>.zip    源码包：商店审核的人要源码时传这个，里面的 BUILD.md 写着怎么打出同样的包

清单 = manifest.base.json 和浏览器那一份递归合并：字典逐键合并，列表和标量用浏览器那份的，
浏览器那份里值是 null 的键从结果里删掉。其余文件两边完全一样。
顺手重写 extension/manifest.json（等于 Chromium 的合并结果），所以直接加载 extension/ 目录的用法不变。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
BROWSERS = ("chromium", "firefox")
SKIP = {"README.md", "SOURCES.md"}
SKIP_DIRS = {"store"}                      # 上架用的文字：不进安装包
SOURCE_EXTRA = (                           # 源码包里除了 extension/ 以外的：许可证、两个脚本和它们读的文件
    "LICENSE",
    "scripts/build_extension.py", "scripts/sync_templates.py",
    "kb/__init__.py", "kb/codeblocks.py", "kb/web/sodium.js", "kb/web/vault.js",
    "design/tokens.css", "design/components.css", "design/web.css", "design/ext.css",
)
ZIP_TIME = (2020, 1, 1, 0, 0, 0)          # 压缩包里的时间固定：同样的源码打出同样的包


def merge(base, over):
    """递归合并两个清单。over 里的 None 表示删掉这个键。"""
    if not isinstance(base, dict) or not isinstance(over, dict):
        return over
    out = dict(base)
    for k, v in over.items():
        if v is None:
            out.pop(k, None)
        elif k in out:
            out[k] = merge(out[k], v)
        else:
            out[k] = v
    return out


def manifest(browser: str, src: Path = SRC) -> dict:
    base = json.loads((src / "manifest.base.json").read_text(encoding="utf-8"))
    over = json.loads((src / f"manifest.{browser}.json").read_text(encoding="utf-8"))
    return merge(base, over)


def dump(m: dict) -> str:
    return json.dumps(m, ensure_ascii=False, indent=2) + "\n"


def shared_files(src: Path = SRC) -> list[Path]:
    """两个包共用的文件（相对路径）：除了各份清单和说明以外的全部。"""
    out = []
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if not p.is_file() or rel.name in SKIP or (len(rel.parts) == 1 and rel.name.startswith("manifest.")):
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts) or rel.parts[0] in SKIP_DIRS:
            continue
        out.append(rel)
    return out


def source_files(root: Path = ROOT) -> list[str]:
    """源码包里的文件（相对仓库根目录）：extension/ 的全部（上架文字除外）加上 SOURCE_EXTRA。"""
    src, out = root / "extension", []
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if not p.is_file() or rel.parts[0] in SKIP_DIRS:
            continue
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            continue
        out.append("extension/" + rel.as_posix())
    return out + [f for f in SOURCE_EXTRA if (root / f).is_file()]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_md(version: str, sums: dict[str, str]) -> str:
    """源码包里的 BUILD.md。sums：安装包的文件名 → SHA-256。"""
    lines = [
        f"# pkbs 收藏 {version}：从源码打包 / Build from source", "",
        "这个压缩包是打出扩展安装包所需的全部源码。只要 Python 3.11 或更新的版本，不用装任何别的东西，不联网。",
        "This archive contains everything needed to build the extension packages.",
        "Requirements: Python 3.11 or later. No other dependencies, no network access, no Node.js, no bundler or minifier.", "",
        "```",
        "python3 scripts/sync_templates.py",
        "python3 scripts/build_extension.py --out dist",
        "sha256sum dist/kb-extension-*.zip",
        "```", "",
        "第一条把共用的文件抄进 extension/（已经是一样的，extension/ 里不会有改动；会顺带生成一个打包用不到的 kb/web/app.css）；第二条打包；第三条算哈希。",
        "The first command copies shared files into extension/ (already identical, so nothing in extension/ changes; it also writes kb/web/app.css, which is not part of the add-on);",
        "the second builds the packages; the third prints their hashes.", "",
        "打出来的包和提交给商店的逐字节相同（压缩包里的时间是固定的）。应当得到：",
        "The result is byte-for-byte identical to the submitted packages (timestamps inside the archives are fixed). Expected:", "",
        "```",
        *[f"{h}  dist/{name}" for name, h in sorted(sums.items())],
        "```", "",
        "## 哪些文件不是手写的 / Files that are not hand-written", "",
        "- `extension/sodium.js`：libsodium.js 0.8.4，第三方库，没有改动。来源和哈希见 `extension/SOURCES.md`。",
        "  Third-party library (libsodium.js 0.8.4), unmodified. See `extension/SOURCES.md` for origin and hashes.",
        "- `extension/sodium.js`、`extension/vault.js` 是 `kb/web/` 下同名文件的副本；`extension/tokens.css`、`extension/ui.css` 是",
        "  `design/tokens.css`、`design/ext.css` 的副本；`extension/lib.js` 里 `KB_CODE_RULES` 两个标记之间的一段由 `kb/codeblocks.py` 生成。",
        "  这些都由第一条命令同步。 / These are copies or generated sections, kept in sync by the first command.",
        "- `extension/manifest.json` 由 `manifest.base.json` 和 `manifest.chromium.json` 合并而成；Firefox 的包用 `manifest.firefox.json`。",
        "  Generated by merging `manifest.base.json` with the per-browser file.", "",
        "其余文件都是手写的，没有压缩或混淆。 / All other files are hand-written and are not minified or obfuscated.", "",
    ]
    return "\n".join(lines)


def write_zip(z: Path, items: list[tuple[str, bytes]]) -> None:
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in items:
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            zf.writestr(info, data)


def build_source(out: Path, zips: list[Path], root: Path = ROOT) -> Path:
    """打源码包。zips：刚打出来的安装包（哈希写进 BUILD.md）。"""
    version = manifest("firefox", root / "extension")["version"]
    items = [(f, (root / f).read_bytes()) for f in source_files(root)]
    items.append(("BUILD.md", build_md(version, {z.name: sha256(z) for z in zips}).encode("utf-8")))
    z = out / f"kb-extension-source-{version}.zip"
    write_zip(z, sorted(items))
    return z


def write_generated(src: Path = SRC) -> bool:
    """重写 extension/manifest.json。返回有没有变化。"""
    text, path = dump(manifest("chromium", src)), src / "manifest.json"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def build(out: Path, src: Path = SRC) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    files, zips = shared_files(src), []
    for old in out.glob("kb-extension-*.zip"):
        old.unlink()
    for browser in BROWSERS:
        m = manifest(browser, src)
        d = out / f"kb-extension-{browser}"
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
        for rel in files:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / rel, d / rel)
        (d / "manifest.json").write_text(dump(m), encoding="utf-8")
        if (ROOT / "LICENSE").is_file():             # 安装包里带许可证（0.3.13）：AGPL 要求随程序一起给
            shutil.copyfile(ROOT / "LICENSE", d / "LICENSE")
        z = out / f"kb-extension-{browser}-{m['version']}.zip"
        # 清单在压缩包的最外层：商店和 web-ext 都这样要求
        write_zip(z, [(p.relative_to(d).as_posix(), p.read_bytes()) for p in sorted(d.rglob("*")) if p.is_file()])
        zips.append(z)
    if src.resolve() == SRC.resolve():                     # 源码包只从仓库本身打（测试里用别的目录打安装包时不打）
        zips.append(build_source(out, list(zips)))
    return zips


def main() -> int:
    ap = argparse.ArgumentParser(description="把 extension/ 打成 Chromium 和 Firefox 两个包")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="输出目录，默认 dist/")
    args = ap.parse_args()
    if write_generated():
        print("更新 extension/manifest.json")
    for z in build(Path(args.out).resolve()):
        print(f"{z}  {z.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
