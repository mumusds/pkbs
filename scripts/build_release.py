#!/usr/bin/env python3
"""打发版包：同步模板 → 扩展包（有的话）→ 全部测试 → 安装包 → dist/pkbs-<版本>.zip。

  python3 scripts/build_release.py              # 完整流程
  python3 scripts/build_release.py --skip-tests # 刚跑过测试时
  python3 scripts/build_release.py --smoke      # 再在全新的虚拟环境里装一遍、入库一篇带代码块的网页
  python3 scripts/build_release.py --pypi       # 只做这一件：在 dist/pypi/ 里打要传到 PyPI 的源码包和安装包，检查、各装一遍（不上传）

压缩包里放什么是下面写死的白名单：不会带上 .kb/、缓存、本机知识库里的文档和任何临时文件。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NAME = "pkbs"            # 包名、发版包名、压缩包里的顶层目录都是它；要和 pyproject.toml 的 name 一致
OLD_NAMES = ("agent_kb",)  # 0.6.0 及以前的包名：dist/ 里留下的旧安装包和旧的 egg-info 一并清掉
INCLUDE = ("kb", "scripts", "extension", "docs", "design", "tests", ".github",
           "pyproject.toml", "LICENSE", "README.md", "README.pypi.md", "MANIFEST.in", "AGENTS.md", "CLAUDE.md", ".gitignore",
           "CONTRIBUTING.md", "Makefile", ".editorconfig",
           # 示例知识库：只带进了仓库的那几样（两篇示例文档、评测样例），不带本机 kb init 生成的东西
           "examples/kb/README.md", "examples/kb/eval/fixture.json",
           "examples/kb/raw_mds/deploy/vllm_qwen.md", "examples/kb/raw_mds/troubleshooting/docker_gpu.md",
           "examples/kb/rag_ready_mds/deploy/vllm_qwen.md", "examples/kb/rag_ready_mds/troubleshooting/docker_gpu.md")
SKIP_DIRS = {"__pycache__", "_out", "node_modules", "screenshots"}      # screenshots：设计样稿的截图（27 MB），只在仓库里看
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


SDIST_NEEDS = ("pyproject.toml", "LICENSE", ".gitignore", ".github/workflows/ci.yml", "README.md", "README.pypi.md", "MANIFEST.in", "kb/__main__.py", "kb/web/app.js", "kb/templates/kb.toml",
               "docs/DEPLOY.md", "design/tokens.css", "scripts/build_release.py", "extension/lib.js", "tests/support.py",
               "tests/vectors/srcset.json", "tests/e2e/home.js")
SDIST_BANS = ("__pycache__", "_out", ".kb", ".qmd", "node_modules", ".git")      # 路径里任何一段是这些的
SDIST_TOP_BANS = ("dist", "build")                                                # 只在顶层不该有（design/build/ 是源码）


def sdist_problems(sdist: Path) -> list[str]:
    """源码包里该有的有没有、不该有的有没有。返回问题的列表，空的就是好的。"""
    with tarfile.open(sdist) as t:
        names = [n.split("/", 1)[1] for n in t.getnames() if "/" in n]
    have = set(names)
    out = [f"缺 {n}" for n in SDIST_NEEDS if n not in have]
    out += [f"不该有 {n}" for n in names if set(n.split("/")) & set(SDIST_BANS) or n.split("/")[0] in SDIST_TOP_BANS
            or n.endswith((".pyc", ".tmp", ".whl", ".zip"))]
    return out


def wheel_problems(wheel: Path) -> list[str]:
    """安装包里 kb/ 下的文件要和仓库里的一样多（模板、网页的静态文件都得在）。"""
    with zipfile.ZipFile(wheel) as z:
        have = {n for n in z.namelist() if n.startswith("kb/")}
    want = {f.relative_to(ROOT).as_posix() for f in files() if f.relative_to(ROOT).parts[0] == "kb"}
    return [f"安装包里缺 {n}" for n in sorted(want - have)] + [f"安装包里多了 {n}" for n in sorted(have - want)]


def pypi(isolated: bool = True, out: Path | None = None, check: bool = True, install: bool = True) -> tuple[Path, Path]:
    """打要传到 PyPI 的两个包：先打源码包，再从源码包打安装包（和别人 pip 从源码装时走的是同一条路）。不上传。"""
    out = out or DIST / "pypi"
    for mod in ("build", *(["twine"] if check else [])):
        if subprocess.run([sys.executable, "-c", f"import {mod}"], capture_output=True).returncode:
            sys.exit(f"[错误] 没有安装 {mod}：pip install build twine（或 pip install -e \".[dev]\"）")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    try:
        run([sys.executable, "-m", "build", "--outdir", str(out), *([] if isolated else ["--no-isolation"])], cwd=ROOT)
    finally:
        for junk in ("build", f"{NAME}.egg-info"):
            shutil.rmtree(ROOT / junk, ignore_errors=True)
    sdist, wheel = next(out.glob(f"{NAME}-*.tar.gz")), next(out.glob(f"{NAME}-*.whl"))
    problems = sdist_problems(sdist) + wheel_problems(wheel)
    if problems:
        sys.exit("[错误] 包里的东西不对：\n  " + "\n  ".join(problems[:40]))
    if check:
        run([sys.executable, "-m", "twine", "check", "--strict", str(sdist), str(wheel)])
    if install:
        smoke(wheel)
        smoke(sdist)
    # 包名里的版本号（来自 pyproject.toml）和 kb --version 报的（kb/__init__.py）要是同一个（T95）：
    # 发布流程不跑测试，__init__ 忘了改的话传上去的包会报旧版本号，而 PyPI 上的文件不能替换
    want = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    got = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "kb" / "__init__.py").read_text(encoding="utf-8")).group(1)
    if want != got or f"-{want}" not in wheel.name:
        sys.exit(f"[错误] 版本号对不上：pyproject.toml 是 {want}，kb/__init__.py 是 {got}，安装包是 {wheel.name}")
    print(f"已生成 {out}/ 下的 {sdist.name} 和 {wheel.name}。没有上传：上传的步骤见 docs/DEPLOY.md“发布（给维护者）”")
    return sdist, wheel


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--pypi", action="store_true", help="只打要传到 PyPI 的源码包和安装包（dist/pypi/），检查并各装一遍；不上传")
    args = ap.parse_args()
    if args.pypi:
        run([sys.executable, "scripts/sync_templates.py"], cwd=ROOT)
        pypi()
        return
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
        shutil.rmtree(ROOT / junk, ignore_errors=True)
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
