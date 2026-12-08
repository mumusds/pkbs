#!/usr/bin/env python3
"""把 extension/ 打成 Chromium 和 Firefox 两个包（docs/07-EXTENSION.md 第 5 节）。

用法：python3 scripts/build_extension.py [--out 目录]      默认输出到 dist/

  <out>/kb-extension-chromium/            可以直接“加载已解压的扩展程序”
  <out>/kb-extension-firefox/             可以在 about:debugging 里临时载入
  <out>/kb-extension-<浏览器>-<版本>.zip

清单 = manifest.base.json 和浏览器那一份递归合并：字典逐键合并，列表和标量用浏览器那份的，
浏览器那份里值是 null 的键从结果里删掉。其余文件两边完全一样。
顺手重写 extension/manifest.json（等于 Chromium 的合并结果），所以直接加载 extension/ 目录的用法不变。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "extension"
BROWSERS = ("chromium", "firefox")
SKIP = {"README.md"}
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
        if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
            continue
        out.append(rel)
    return out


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
        z = out / f"kb-extension-{browser}-{m['version']}.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:      # 清单在压缩包的最外层：商店和 web-ext 都这样要求
            for p in sorted(d.rglob("*")):
                if p.is_file():
                    info = zipfile.ZipInfo(p.relative_to(d).as_posix(), ZIP_TIME)
                    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                    zf.writestr(info, p.read_bytes())
        zips.append(z)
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
