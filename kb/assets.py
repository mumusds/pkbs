"""正文图片存到本地（规格：docs/04-PIPELINE.md 9.1）。

网页正文里的图片只是远程地址：有防盗链，原文删了图就没了，网页界面也不许加载外站的图。
这里把它们下载到 sources/<原件哈希前 16 位>.assets/，用一张对照表（index.json）记“远程地址 → 本地文件”。
正文一个字都不改：代码块哈希、检索版、文档换目录都不受影响。它是原件的附属：进备份，不进镜像和索引。
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any

from . import codeblocks, fetch
from .config import Config

TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}   # SVG 能带脚本，不收
NAME = re.compile(r"[0-9a-f]{12}\.(?:png|jpg|gif|webp)")
# 说明文字最多 1000 个字符、地址最多 4096 个，吃进去就不吐回来（占有量词，3.11 起有）：
# 一长串没有“]”的“![”、没有空白的“![a](”，每个开头最多看这么远，不会一遍遍扫到文末（T78）。media.FAKE、convert 里数图片的同理
IMG = re.compile(r"!\[[^\]]{0,1000}+\]\(\s*<?([^\s<>)]{1,4096}+)>?(?:\s+\"[^\"]*\"|\s+'[^']*')?\s*\)")
TOTAL_BYTES = 30 * 1024 * 1024
TOTAL_SECONDS = 60
EACH_SECONDS = 10
FINAL = ("太大", "类型不支持")          # 重试也不会变的原因：下次不再下载。“下载失败”“超过上限”下次重新处理时再试


def sniff(data: bytes) -> str | None:
    """按文件头认类型。只认四种位图。"""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def assets_dir(src_file: Path) -> Path:
    """原件 sources/<sha16>.html 的图片目录是 sources/<sha16>.assets/。"""
    return src_file.with_name(src_file.name.split(".", 1)[0] + ".assets")


def index(src_file: Path) -> dict[str, Any]:
    """读对照表。没有或读不出来时返回空表。"""
    try:
        data = json.loads((assets_dir(src_file) / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("images"), dict):
        return {"version": 1, "page": "", "images": {}}
    # 被改坏的对照表（值不是对象）：丢掉那几条，别让入库、kb doctor 在这里抛错（T99）
    data["images"] = {k: v for k, v in data["images"].items() if isinstance(v, dict)}
    return data


def image_urls(markdown: str, page_url: str = "") -> list[tuple[str, str]]:
    """正文里的图片：[(正文里写的地址, 补全后的地址)]，按出现顺序、去重。代码块里的不算；只留 http 和 https。"""
    lines = markdown.replace("\r\n", "\n").split("\n")
    for a, b, _, _ in codeblocks.iter_fences(lines):
        for i in range(a, b + 1):
            lines[i] = ""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in IMG.finditer("\n".join(lines)):
        raw = m.group(1)
        try:
            full = urllib.parse.urljoin(page_url, raw) if page_url else raw
            scheme = urllib.parse.urlsplit(full).scheme
        except ValueError:
            continue
        if scheme in ("http", "https") and raw not in seen:
            seen.add(raw)
            out.append((raw, full))
    return out


def localize(cfg: Config, markdown: str, page_url: str, src_file: Path, private: bool = False) -> tuple[int, int, list[str]]:
    """把正文里的图片存到本地。返回 (这篇文档存下来的张数, 没存下来的张数, 说明)。失败不抛异常，不影响入库。
    private：图片本来就只直连，不走代理列表和第三方的备用抓取接口；另外私密页面只对同一主机的图片带 Referer。"""
    fcfg = cfg["fetch"]
    if not fcfg.get("images", True):
        return 0, 0, []
    urls = list(dict.fromkeys(full for _, full in image_urls(markdown, page_url)))
    if not urls:
        return 0, 0, []
    from .pipeline import write_atomic
    data = index(src_file)
    images = data["images"]
    folder = assets_dir(src_file)
    each = int(float(fcfg.get("image_max_mb", 5)) * 1024 * 1024)
    limit = int(fcfg.get("images_per_doc", 40))
    ua = fcfg.get("user_agent") or fetch.BROWSER_UA
    page_host = (urllib.parse.urlsplit(page_url).hostname or "") if page_url else ""
    started, changed = time.monotonic(), False
    have = sum(1 for u in urls if images.get(u, {}).get("file"))
    size = sum(int(images[u].get("bytes") or 0) for u in urls if images.get(u, {}).get("file"))
    for url in urls:
        old = images.get(url) or {}
        if old.get("file") and (folder / old["file"]).is_file():
            continue                                     # 以前存过：重新处理时不重复下载
        if old.get("error") in FINAL:
            continue
        if have >= limit or size >= TOTAL_BYTES or time.monotonic() - started > TOTAL_SECONDS:
            images[url], changed = {"error": "超过上限"}, True
            continue
        try:
            # 私密页面的完整网址不交给第三方图床（网址本身可能就是秘密）：只有同一个主机的图才带 Referer（T84）
            ref = page_url if not private or (urllib.parse.urlsplit(url).hostname or "") == page_host else ""
            blob, ctype = fetch.fetch_image(url, referer=ref, ua=ua, timeout=EACH_SECONDS, max_bytes=each, same_host=page_host)
        except fetch.TooLarge:
            images[url], changed = {"error": "太大"}, True
            continue
        except Exception:                                # 防盗链、超时、内网地址、断网……都只是这张图没存下来
            images[url], changed = {"error": "下载失败"}, True
            continue
        kind = sniff(blob)
        declared = ctype.split(";")[0].strip()
        if kind is None or not (declared in ("", "application/octet-stream", "binary/octet-stream") or declared.startswith("image/")) \
                or "svg" in declared:
            images[url], changed = {"error": "类型不支持"}, True
            continue
        name = f"{hashlib.sha256(blob).hexdigest()[:12]}.{TYPES[kind]}"
        if not (folder / name).is_file():                # 内容相同的只存一份
            write_atomic(folder / name, blob)
        images[url], changed = {"file": name, "bytes": len(blob), "type": kind}, True
        have += 1
        size += len(blob)
    if changed:
        data.update(version=1, page=page_url or data.get("page") or "")
        write_atomic(folder / "index.json", json.dumps(data, ensure_ascii=False, indent=1))
    saved = sum(1 for u in urls if images.get(u, {}).get("file"))
    failed = len(urls) - saved
    return saved, failed, ([f"{failed} 张图片没存下来（防盗链、超时或太大）"] if failed else [])


def _src_of(cfg: Config, item: Any) -> Path | None:
    """一篇文档的原件路径（从文档头部读）。"""
    from .pipeline import read_frontmatter
    if not item or not item["doc_path"]:
        return None
    doc = cfg.root / item["doc_path"]
    if not doc.is_file():
        return None
    rel = str(read_frontmatter(doc)[0].get("source_file") or "")
    src = (cfg.root / rel).resolve() if rel else None
    return src if src and cfg.path("sources") in src.parents else None


def for_text(cfg: Config, item: Any, text: str) -> dict[str, str]:
    """这段正文里存下来了的图片：{正文里写的地址: 本地文件名}。网页据此把图片换成本机地址。"""
    src = _src_of(cfg, item)
    if src is None:
        return {}
    data = index(src)
    out = {}
    for raw, full in image_urls(text, str(data.get("page") or "")):
        entry = data["images"].get(full) or {}
        if entry.get("file") and NAME.fullmatch(str(entry["file"])):
            out[raw] = entry["file"]
    return out


def path_for(cfg: Config, item: Any, name: str) -> tuple[Path, str] | None:
    """取图片的接口用：文件名要合规、在这篇文档的对照表里、文件还在。返回 (路径, 类型)；否则 None。"""
    if not NAME.fullmatch(name or ""):
        return None
    src = _src_of(cfg, item)
    if src is None:
        return None
    for entry in index(src)["images"].values():
        if entry.get("file") == name:
            f = assets_dir(src) / name
            kind = str(entry.get("type") or "")
            return (f, kind) if f.is_file() and kind in TYPES else None
    return None


def missing_files(src_file: Path) -> list[str]:
    """对照表里列了、文件却不在的。kb doctor 用。"""
    folder = assets_dir(src_file)
    return [e["file"] for e in index(src_file)["images"].values() if e.get("file") and not (folder / str(e["file"])).is_file()]
