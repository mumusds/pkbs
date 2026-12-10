#!/usr/bin/env python3
"""打发版包：同步模板 → 扩展包（有的话）→ 全部测试 → 安装包 → dist/pkbs-<版本>.zip。

  python3 scripts/build_release.py              # 完整流程
  python3 scripts/build_release.py --skip-tests # 刚跑过测试时
  python3 scripts/build_release.py --smoke      # 再在全新的虚拟环境里装一遍、入库一篇带代码块的网页

压缩包里放什么是下面写死的白名单：不会带上 .kb/、缓存、本机知识库里的文档和任何临时文件。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "pkbs"            # 包名、发版包名、压缩包里的顶层目录都是它；要和 pyproject.toml 的 name 一致
OLD_NAMES = ("agent_kb",)  # 0.6.0 及以前的包名：dist/ 里留下的旧安装包和旧的 egg-info 一并清掉
INCLUDE = ("kb", "scripts", "extension", "docs", "design", "tests", ".github",
           "pyproject.toml", "README.md", "AGENTS.md", "CLAUDE.md", ".gitignore",
           "CONTRIBUTING.md", "Makefile", ".editorconfig",
           # 示例知识库：只带进了仓库的那几样（两篇示例文档、评测样例、QMD 技能），不带本机 kb init 生成的东西
           "examples/kb/README.md", "examples/kb/eval/fixture.json", "examples/kb/.agents", "examples/kb/.claude",
           "examples/kb/raw_mds/deploy/vllm_qwen.md", "examples/kb/raw_mds/troubleshooting/docker_gpu.md",
           "examples/kb/rag_ready_mds/deploy/vllm_qwen.md", "examples/kb/rag_ready_mds/troubleshooting/docker_gpu.md")
SKIP_DIRS = {"__pycache__", "_out", "node_modules"}
SKIP_SUFFIXES = {".pyc", ".tmp"}
_PARA = "这一段是正文，写得足够长，提取器会把它当作正文留下来，不会当成导航或者页脚丢掉。" * 3
SMOKE_PAGE = f"""<html><head><title>冒烟测试</title></head><body><article><h1>冒烟测试</h1>
<p>{_PARA}</p>
<p>{_PARA}</p>
<pre><code class="language-python">def f(x):
    if x:

        return x  # 注释
</code></pre>
<p>{_PARA}</p>
<p>{_PARA}</p>
</article></body></html>"""
SMOKE_CODE = "```python\ndef f(x):\n    if x:\n\n        return x  # 注释\n```"


def run(cmd: list[str], **kw) -> None:
    print("＞", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def run_tests(env: dict[str, str], cmd: list[str] | None = None, log: Path | None = None) -> None:
    """跑全部测试。输出写进文件，不刷屏；没通过时打印最后 60 行和文件位置再退出，免得看不出是哪一项。"""
    cmd = cmd or [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    log = log or Path(tempfile.gettempdir()) / "pkbs-build-tests.log"
    print("＞", " ".join(str(c) for c in cmd), f"（输出在 {log}）", flush=True)
    with open(log, "w", encoding="utf-8") as f:
        rc = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
    if rc:
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]), file=sys.stderr)
        sys.exit(f"[错误] 测试没有全部通过，完整输出在 {log}")


def files() -> list[Path]:
    out = []
    for name in INCLUDE:
        p = ROOT / name
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out += [f for f in sorted(p.rglob("*")) if f.is_file() and not (set(f.relative_to(ROOT).parts) & SKIP_DIRS)
                    and f.suffix not in SKIP_SUFFIXES]
    return out


def smoke(wheel: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        run([sys.executable, "-m", "venv", str(t / "venv")])
        pip, kb = t / "venv" / "bin" / "pip", t / "venv" / "bin" / "kb"
        run([str(pip), "install", "-q", f"{wheel}[web]"])
        lib = t / "lib"
        lib.mkdir()
        run([str(kb), "init", "."], cwd=lib, stdout=subprocess.DEVNULL)
        (t / "page.html").write_text(SMOKE_PAGE, encoding="utf-8")
        run([str(kb), "add", str(t / "page.html"), "--no-llm", "--category", "dev"], cwd=lib)
        docs = list((lib / "raw_mds" / "dev").glob("*.md"))
        if len(docs) != 1 or SMOKE_CODE not in docs[0].read_text(encoding="utf-8"):
            sys.exit("冒烟测试没过：入库的文档里没有原样的代码块")
        print("冒烟测试通过：全新环境里安装、初始化、入库都正常，代码块原样保留")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    if project["name"] != NAME:
        sys.exit(f"包名不一致：pyproject.toml 是 {project['name']}，这个脚本按 {NAME} 打包")
    init = (ROOT / "kb" / "__init__.py").read_text(encoding="utf-8")
    if f'"{version}"' not in init:
        sys.exit(f"版本号不一致：pyproject.toml 是 {version}，kb/__init__.py 里没有这个版本")

    run([sys.executable, "scripts/sync_templates.py"], cwd=ROOT)
    ext_zips: list[Path] = []
    if (ROOT / "scripts" / "build_extension.py").is_file():
        run([sys.executable, "scripts/build_extension.py", "--out", str(DIST)], cwd=ROOT)
        ext_zips = sorted(DIST.glob("kb-extension-*.zip"))
    else:
        print("（扩展还没有分浏览器打包的脚本，T12 之后才有；压缩包里带的是 extension/ 目录本身）")
    if not args.skip_tests:
        env = dict(os.environ)
        if (ROOT / "tests" / "test_e2e.py").is_file() and shutil.which("node") and subprocess.run(
                ["node", "-e", "require('playwright')"], capture_output=True).returncode == 0:
            env["KB_E2E"] = "1"                        # 有浏览器测试的条件就一起跑，免得它们悄悄坏掉
            print("（带浏览器端到端测试）")
        else:
            print("（浏览器端到端测试没有跑：没有 tests/test_e2e.py，或没有 Node 的 Playwright）")
        run_tests(env)
        print("全部测试通过")

    DIST.mkdir(exist_ok=True)
    for stem in (NAME, *OLD_NAMES):
        for old in DIST.glob(f"{stem}-*.whl"):
            old.unlink()
    run([sys.executable, "-m", "pip", "wheel", "-q", ".", "--no-deps", "-w", str(DIST)], cwd=ROOT)
    for junk in ("build", *(f"{stem}.egg-info" for stem in (NAME, *OLD_NAMES))):
        subprocess.run(["rm", "-rf", str(ROOT / junk)])
    wheel = next(DIST.glob(f"{NAME}-*.whl"))

    target = DIST / f"{NAME}-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files():
            z.write(f, Path(NAME) / f.relative_to(ROOT))
        for extra in (wheel, *ext_zips):
            z.write(extra, Path(NAME) / "dist" / extra.name)
    print(f"已生成 {target.relative_to(ROOT)}（{target.stat().st_size / 1e6:.1f} MB，{len(files())} 个文件）")
    if args.smoke:
        smoke(wheel)


if __name__ == "__main__":
    main()
