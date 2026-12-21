"""备份与恢复（kb backup / kb restore）。

备份是一个 .tar.gz，里面有重建整个知识库所需的东西：
  kb.toml、状态库（含访问令牌）、网页上改过的设置、文档目录、待确认目录、留存的原件、
  已经生成好的流程卡（这样恢复后不用重新花钱调模型）、inbox/ 里的草稿。
不含可以重新生成的东西：QMD 索引、Git 镜像、上传的临时文件、日志。

kb.toml 里只写着密钥所在的环境变量名，密钥本身不在备份里；但私密文档在，备份文件要按私密资料保管。
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any

from .config import Config, private_dir, private_file
from .search import KBError
from .store import Store

FORMAT = 1
PREFIX = "kb-backup-"
SKIPPED = "backup-skipped.json"      # 打包时已经不在了的文件（T80）；和 backup.json 一样不算进文件数，恢复时不解出来
META = ("backup.json", SKIPPED)
BROKEN = "这份备份不完整或已经损坏（压缩包读到一半就断了，多半是复制、下载时没传完）。先运行 kb backup --verify <文件> 看看；换一份别的备份"


def backup_dir(cfg: Config, out: str | None = None) -> Path:
    d = out or cfg["backup"].get("dir") or "backups"
    return (cfg.root / Path(d).expanduser()).resolve()


def _settle_queue(snap: Path) -> None:
    """快照里还排着、正做着的任务记成没做完（T91）。不然恢复后一起服务，它们全被重新排队：
    “正在运行的备份”再做一次并清掉最旧的一份，当时的上传任务因为文件不在而失败。"""
    import sqlite3
    try:
        db = sqlite3.connect(snap)
        try:
            db.execute("UPDATE queue SET status = 'failed', finished_at = ?, result = ? WHERE status IN ('queued', 'running')",
                       (time.time(), json.dumps({"error": "做备份的时候这个任务还没做完"}, ensure_ascii=False)))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass


def _waiting_uploads(cfg: Config, store: Any) -> int:
    """上传之后还没处理成的文件有几个（失败、等本地模型）：唯一的一份在 .kb/uploads/ 里，不进备份。"""
    up = (cfg.path("state").parent / "uploads").as_posix().rstrip("/") + "/"
    n = 0
    for st in ("failed", "blocked_private"):
        for r in store.list(st):
            key = r["source_key"] or ""
            n += key.startswith("file:") and Path(key[5:]).as_posix().startswith(up)
    return n


def _members(cfg: Config, with_sources: bool) -> list[Path]:
    """要备份的目录和文件（相对知识库目录）。"""
    keys = ["library", "review", "ready", "ready_private", "versions"] + (["sources"] if with_sources else [])
    out = [Path(cfg["paths"][k]) for k in keys]
    out.append(Path(cfg["paths"]["state"]).parent / "trash")          # 回收站：里面的东西还能放回去
    out += [Path("inbox"), Path("eval"), Path("kb.toml"), Path("AGENTS.md"), Path("CLAUDE.md"), Path(".gitignore"),
            Path("tools"), Path(".claude")]
    root = cfg.root.resolve()
    rel = []
    for p in out:                              # 写成绝对路径的（在知识库目录里）换成相对的照常备份（T91；以前不声不响地跳过，验证还说通过）
        if p.is_absolute():
            try:
                p = p.resolve().relative_to(root)
            except ValueError:
                raise KBError(f"{p} 不在知识库目录里，备不进包。[paths] 里的目录要放在 {root} 里面") from None
        rel.append(p)
    return [p for p in rel if (cfg.root / p).exists()]


def _listing(cfg: Config, with_sources: bool, dest_dir: Path) -> list[tuple[Path, str, bool]]:
    """这一刻要打进包里的东西：(路径, 包里的名字, 是不是目录)。只列名字，不读内容。
    临时文件不要；符号链接之类也不要（恢复时不接受）；备份目录在知识库里面时，不把旧备份再打进新备份。"""
    out: list[tuple[Path, str, bool]] = []

    def wanted(p: Path) -> bool:
        name = p.name
        if name.endswith((".tmp", ".part", ".pyc")) or name == "__pycache__" or p.is_symlink():
            return False
        full = p.resolve()
        return not (full == dest_dir or dest_dir in full.parents)

    for rel in _members(cfg, with_sources):
        top = cfg.root / rel
        if top.is_symlink():                    # 数据目录是一个指到别处的链接：以前不声不响地跳过，包里就没有这一块
            raise KBError(f"{top} 是一个符号链接（指向 {os.readlink(top)}），备份不跟着链接走，这一块不会在包里。"
                          f"数据目录要真的放在知识库目录里面：把里面的东西搬回来，去掉这个链接，再备份")
        if not wanted(top):
            continue
        if top.is_file():
            out.append((top, rel.as_posix(), False))
            continue
        if not top.is_dir():
            continue
        out.append((top, rel.as_posix(), True))
        for folder, dirs, names in os.walk(top):
            here = Path(folder)
            dirs[:] = sorted(d for d in dirs if wanted(here / d))
            for d in dirs:
                out.append((here / d, (here / d).relative_to(cfg.root).as_posix(), True))
            for n in sorted(names):
                f = here / n
                if wanted(f) and f.is_file():
                    out.append((f, f.relative_to(cfg.root).as_posix(), False))
    return out


def create(cfg: Config, store: Store, out: str | None = None, with_sources: bool = True,
           keep: int | None = None, check: bool = True, lock: Any = None) -> dict[str, Any]:
    """做一份备份。check：写完后验证一遍这个包能不能用来恢复（见 verify）；验证没过时包留着，旧备份这次不清理。

    写入锁只拿一小段（T80）：拍状态库的快照、列文件清单，这两样要对得上；打包在锁外面做，不挡入库和删改。
    清单里的文件到打包时已经不在了（刚被删、被挪走）就跳过，记在包里的 backup-skipped.json。
    lock 是“拿写入锁”的上下文管理器工厂；不给就用跨进程的那把（命令行）。kb serve 传它自己的 writing。"""
    dest_dir = private_dir(backup_dir(cfg, out))       # 新建的备份目录 0700（T58）
    for junk in (*(p for p in dest_dir.glob("tmp*") if re.fullmatch(r"tmp[a-z0-9_]{8}", p.name) and p.is_dir()),
                 *dest_dir.glob(f"{PREFIX}*.tar.gz.part")):
        # 上一次备份被断电、kill 打断留下的：临时目录里是整份状态库，半个包也白占地方。一小时以上的清掉（T96）
        try:
            if time.time() - junk.stat().st_mtime > 3600:
                shutil.rmtree(junk) if junk.is_dir() and not junk.is_symlink() else (junk.unlink() if junk.suffix == ".part" else None)
        except OSError:
            pass
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"{PREFIX}{stamp}.tar.gz"
    waiting = _waiting_uploads(cfg, store)
    tmp = dest.with_name(dest.name + ".part")
    state_rel = Path(cfg["paths"]["state"])
    if lock is None:
        from .manage import write_lock

        def lock() -> Any:
            return write_lock(cfg, "kb backup", wait=300, notice=True)
    files = 0
    skipped: list[str] = []

    with tempfile.TemporaryDirectory(dir=dest_dir) as td:
        snap = Path(td) / "state.db"
        with lock():
            store.backup_to(snap)               # 用 SQLite 的在线备份取一份一致的快照，服务不用停
            _settle_queue(snap)
            counts = store.counts()
            entries = _listing(cfg, with_sources, dest_dir)
        manifest = {"format": FORMAT, "created": time.time(), "created_text": stamp, "with_sources": with_sources,
                    "state": state_rel.as_posix(), "counts": counts,
                    "paths": {**{k: cfg["paths"][k] for k in ("library", "review", "ready", "ready_private", "sources", "versions")},
                              "trash": (state_rel.parent / "trash").as_posix()}}
        try:
            # 包里是整个库加状态库：写的时候就只给自己读写（T58），不是写完再改
            with open(private_file(tmp), "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz", dereference=True) as tar:      # dereference：硬链接的两个名字各存一份内容，不然第二个是 0 字节的链接成员，验证和恢复都不认（T99）
                def put(name: str, data: bytes) -> None:
                    info = tarfile.TarInfo(name)
                    info.size, info.mtime = len(data), int(time.time())
                    tar.addfile(info, io.BytesIO(data))

                put("backup.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
                tar.add(snap, arcname=state_rel.as_posix())
                files += 1                      # 文件数：包里除了清单以外的文件，和验证、恢复说的一样（T48）
                if cfg.overlay_file.is_file():
                    tar.add(cfg.overlay_file, arcname=cfg.overlay_file.relative_to(cfg.root).as_posix())
                    files += 1
                for path, arc, is_dir in entries:
                    try:
                        if is_dir:
                            tar.addfile(tar.gettarinfo(str(path), arcname=arc))
                            continue
                        with open(path, "rb") as f:       # 先打开再量大小：打开之后文件被换掉、删掉，读到的仍是这一份
                            tar.addfile(tar.gettarinfo(arcname=arc, fileobj=f), f)
                        files += 1
                    except FileNotFoundError:
                        skipped.append(arc)
                if skipped:
                    put(SKIPPED, json.dumps(skipped, ensure_ascii=False).encode("utf-8"))
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    docs_skipped = sum(1 for n in skipped if n.endswith(".md"))
    size = dest.stat().st_size
    record: dict[str, Any] = {"at": time.time(), "file": str(dest), "size": size}
    checked = verify(dest) if check else None
    if checked is not None:
        record.update(verified=checked["ok"], problems=len(checked["problems"]))
    store.meta_set("last_backup", json.dumps(record))
    keep = int(cfg["backup"].get("keep", 7) if keep is None else keep)
    dropped = 0
    if keep > 0 and (checked is None or checked["ok"]):     # 只留最近的几份；新的这份验证没过时，旧的一份都不删
        # 按修改时间排，刚做好的这份不算在里面（T91）：以前按文件名排，机器的时区往西改过、时钟回拨过之后，
        # 新的这份名字比旧的“早”，keep = 1 时当场把它自己删了
        def age(p: Path) -> float:
            try:
                return p.stat().st_mtime
            except OSError:
                return 0.0
        others = sorted((p for p in dest_dir.glob(f"{PREFIX}*.tar.gz") if p != dest), key=age, reverse=True)
        for old in others[max(0, keep - 1):]:
            old.unlink(missing_ok=True)
            dropped += 1
    docs = counts.get("archived", 0)
    out_res = {"file": str(dest), "size": size, "files": files, "dropped": dropped,
               "message": f"已备份到 {dest}（{size / 1048576:.1f} MB，{docs} 篇已入库文档，{files} 个文件"
                          + ("" if with_sources else "，不含原件") + (f"；清掉了 {dropped} 份旧备份" if dropped else "") + "）"
                          + (f"。打包期间有 {len(skipped)} 个文件被删掉或挪走了，没有进包"
                             + (f"（其中 {docs_skipped} 个是文档）" if docs_skipped else "") if skipped else "")
                          + (f"。有 {waiting} 个上传的文件还没处理完（失败或等本地模型），它们不在备份里：先重试或重新提交，再备份" if waiting else ""),
               "skipped": skipped}
    out_res["summary"] = out_res["message"]                # 不带验证结果的那句（命令行把验证结果单独放在最后一行）
    if checked is not None:
        out_res.update(verified=checked["ok"], check=checked)
        out_res["message"] += "。" + verify_message(checked)
    return out_res


SOURCE_SAMPLE = 200
_SOURCE_LINE = re.compile(rb'^source_file: "?([^"\n]+)"?\s*$', re.MULTILINE)


def verify_message(res: dict[str, Any]) -> str:
    return f"已验证：{res['files']} 个文件，{res['docs']} 篇文档" if res["ok"] else f"验证没过：{len(res['problems'])} 个问题"


def verify(archive: str | Path) -> dict[str, Any]:
    """检查一份备份能不能用来恢复。返回 {ok, files, docs, problems}。只读这个包，不碰现有的库，不解密任何东西。

    1. 压缩包能从头读到尾，每个成员都读得出来；没有会跳出目标目录的路径、链接之类。
    2. 有清单（backup.json），格式版本认识。
    3. 状态库能打开，PRAGMA integrity_check 是 ok，表结构版本不比当前程序新。
    4. 状态库里已入库的条目，每条的文档文件都在包里。
    5. 备份带原件时：抽查最多 200 篇文档头部写的原件，文件在包里，内容的哈希和文件名对得上。
    6. 抽查 20 篇已入库文档（按 ID 排序后等距取）：头部读得出来；记了代码块指纹的，从包里的正文重算要相等；
       带原件的备份里，原件的图片对照表列的每个文件都在包里。
    7. 保险箱的结构（不需要主密码）：密钥记录和每条密文的字段齐全、base64 能解、长度对。
    返回里的 checked：{"docs": 抽查了几篇, "vault_items": 保险箱几条, "vault_opened": None}（后一项由 verify_vault 填）。
    """
    from .store import SCHEMA_VERSION
    src = Path(archive).expanduser()
    problems: list[str] = []
    out: dict[str, Any] = {"ok": False, "files": 0, "docs": 0, "problems": problems,
                           "checked": {"docs": 0, "vault_items": 0, "vault_opened": None}}
    if not src.is_file():
        problems.append(f"找不到备份文件 {src}")
        return out
    names: set[str] = set()
    hashes: dict[str, str] = {}                 # 成员路径 → 内容的 sha256
    source_of: dict[str, str] = {}              # 文档路径 → 头部写的原件路径
    manifest_raw = b""
    skipped: set[str] = set()                                         # 打包时已经不在了的文件：不算“缺”
    with tempfile.TemporaryDirectory(prefix="kb-verify-") as td:      # 里面会有状态库的副本：用完即删
        state_copy = Path(td) / "state.db"
        state_name = ""
        try:
            with tarfile.open(src, "r:gz") as tar:
                for m in tar:
                    if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or not (m.isfile() or m.isdir()):
                        problems.append(f"包里有不该出现的条目：{m.name}（kb restore 会拒绝这个包）")
                        continue
                    names.add(m.name)
                    if not m.isfile():
                        continue
                    out["files"] += m.name not in META
                    f = tar.extractfile(m)
                    h = hashlib.sha256()
                    head = b""
                    keep = m.name in META
                    is_state = bool(state_name) and m.name == state_name
                    sink = open(state_copy, "wb") if is_state else None
                    try:
                        while True:
                            chunk = f.read(1 << 20)
                            if not chunk:
                                break
                            h.update(chunk)
                            if len(head) < 16384 or keep:
                                head += chunk
                            if sink:
                                sink.write(chunk)
                    finally:
                        if sink:
                            sink.close()
                    hashes[m.name] = h.hexdigest()
                    if m.name == SKIPPED:
                        try:
                            got = json.loads(head)
                            skipped = {str(x) for x in got} if isinstance(got, list) else set()
                        except ValueError:
                            skipped = set()
                    elif keep:
                        manifest_raw = head
                        try:                     # 清单是包里的第一个文件：读到它才知道状态库叫什么
                            state_name = str(json.loads(head).get("state") or "")
                        except (ValueError, AttributeError):
                            state_name = ""
                    elif m.name.endswith(".md"):
                        hit = _SOURCE_LINE.search(head[:16384].split(b"\n---\n", 1)[0]) if head.startswith(b"---\n") else None
                        if hit:
                            source_of[m.name] = hit.group(1).decode("utf-8", "replace")
        except (tarfile.TarError, EOFError, OSError, zlib.error) as e:
            problems.append(f"压缩包读不完（文件不完整或已损坏）：{type(e).__name__}: {e}"[:200])
            return out

        try:
            manifest = json.loads(manifest_raw) if manifest_raw else None
        except ValueError:
            manifest = None
        if not isinstance(manifest, dict):
            problems.append("包里没有清单文件 backup.json，或者它读不出来：这不是 kb backup 生成的备份")
            return out
        try:
            newer = int(manifest.get("format") or 0) > FORMAT
        except (ValueError, TypeError, OverflowError):
            problems.append("备份里的清单（backup.json）写的格式版本读不出来")
            return out
        if newer:
            problems.append("这份备份是更新版本的 kb 生成的，这里的 kb 不认识它的格式")
        if "kb.toml" not in names:
            problems.append("包里没有 kb.toml")
        if not state_name or not state_copy.is_file():
            problems.append(f"包里没有状态库（{state_name or '清单里没写它的位置'}）")
            return out

        rows: list[Any] = []
        try:
            db = sqlite3.connect(f"file:{state_copy.as_posix()}?mode=ro", uri=True)
            try:
                check = db.execute("PRAGMA integrity_check").fetchone()[0]
                if check != "ok":
                    problems.append(f"状态库没通过完整性检查：{str(check)[:120]}")
                ver = db.execute("PRAGMA user_version").fetchone()[0]
                if ver > SCHEMA_VERSION:
                    problems.append(f"状态库是更新版本的 kb 建的（第 {ver} 版，这里只认识到第 {SCHEMA_VERSION} 版）")
                rows = db.execute("SELECT id, doc_path FROM items WHERE status = 'archived'").fetchall()
                out["checked"]["vault_items"] = _vault_structure(db, problems)
            finally:
                db.close()
        except sqlite3.Error as e:
            problems.append(f"状态库打不开：{e}"[:200])
            return out

    out["docs"] = len(rows)
    missing = [(i, p) for i, p in rows if not p or (p not in names and p not in skipped)]
    out["skipped"] = len(skipped)
    for i, p in missing[:20]:
        problems.append(f"已入库的文档 {i} 不在包里：{p or '（状态库里没有记它的文件）'}")
    if len(missing) > 20:
        problems.append(f"……另外还有 {len(missing) - 20} 篇已入库的文档不在包里")
    if manifest.get("with_sources"):
        checked = 0
        for _, p in rows:
            rel = source_of.get(p or "")
            if not rel:
                continue
            if checked >= SOURCE_SAMPLE:
                break
            checked += 1
            if rel not in names and rel in skipped:
                continue
            if rel not in names:
                problems.append(f"原件不在包里：{rel}（文档 {p}）")
            elif hashes.get(rel, "")[:16] != Path(rel).name.split(".")[0]:
                problems.append(f"原件的内容和文件名里的哈希对不上：{rel}（文档 {p}）")
    out["checked"]["docs"] = _check_docs(src, sample_docs(rows, names), names, bool(manifest.get("with_sources")), problems)
    out["ok"] = not problems
    return out


DOC_SAMPLE = 20
_FM_HEAD = re.compile(r"---\n(.*?\n)---\n", re.DOTALL)


def sample_docs(rows: list[Any], names: set[str]) -> list[tuple[str, str]]:
    """抽查哪几篇：包里有文件的已入库文档按 ID 排序，等距取 20 篇（不足 20 篇全取）。同一个库每次取到的是同一批。"""
    have = sorted((str(i), str(p)) for i, p in rows if p and p in names)
    if len(have) <= DOC_SAMPLE:
        return have
    return [have[k * len(have) // DOC_SAMPLE] for k in range(DOC_SAMPLE)]


def _check_docs(src: Path, sample: list[tuple[str, str]], names: set[str], with_sources: bool, problems: list[str]) -> int:
    """第 6 项。再过一遍压缩包，只读抽中的文档和图片对照表。"""
    from .pipeline import code_meta
    if not sample:
        return 0
    want = {p for _, p in sample}
    docs: dict[str, bytes] = {}
    indexes: dict[str, bytes] = {}
    try:
        with tarfile.open(src, "r:gz") as tar:
            for m in tar:
                if m.isfile() and m.name in want:
                    docs[m.name] = tar.extractfile(m).read()
                elif m.isfile() and with_sources and m.name.endswith(".assets/index.json"):
                    indexes[m.name] = tar.extractfile(m).read()
    except (tarfile.TarError, EOFError, OSError, zlib.error) as e:      # 第一遍读得完，这里一般不会到
        problems.append(f"压缩包第二遍没读完：{type(e).__name__}: {e}"[:200])
        return 0
    for doc_id, p in sample:
        try:
            text = docs[p].decode("utf-8")
        except (KeyError, UnicodeDecodeError):
            problems.append(f"文档 {doc_id} 读不出来（不是 UTF-8 文本）：{p}")
            continue
        m = _FM_HEAD.match(text)
        meta: dict[str, Any] = {}
        for line in m.group(1).split("\n") if m else []:
            k, sep, v = line.partition(": ")
            if sep:
                try:
                    meta[k.strip()] = json.loads(v)
                except ValueError:
                    meta[k.strip()] = v.strip()
        if not m or not meta.get("id"):
            problems.append(f"文档 {doc_id} 的头部读不出来：{p}")
            continue
        if meta.get("code_sha256") and code_meta(text[m.end():])["code_sha256"] != meta["code_sha256"]:
            problems.append(f"文档 {doc_id} 的代码块和入库时不一样了（指纹对不上）：{p}")
        src_file = str(meta.get("source_file") or "")
        if with_sources and src_file:
            folder = str(Path(src_file).with_name(Path(src_file).name.split(".", 1)[0] + ".assets").as_posix())
            raw = indexes.get(folder + "/index.json")
            if raw is None:
                continue
            try:
                images = json.loads(raw).get("images") or {}
                files = sorted({str(v["file"]) for v in images.values() if isinstance(v, dict) and v.get("file")})
            except (ValueError, AttributeError, TypeError):
                problems.append(f"文档 {doc_id} 的图片对照表读不出来：{folder}/index.json")
                continue
            gone = [f for f in files if f"{folder}/{f}" not in names]
            if gone:
                problems.append(f"文档 {doc_id} 有 {len(gone)} 张存在本地的图片不在包里：{folder}/{gone[0]}" + ("……" if len(gone) > 1 else ""))
    return len(sample)


def _vault_structure(db: sqlite3.Connection, problems: list[str]) -> int:
    """第 7 项。只看形状，不解密：字段齐不齐、base64 能不能解、长度对不对。返回保险箱里有几条。"""
    from . import vault
    try:
        keys = db.execute("SELECT record FROM vault_keys WHERE id = 1").fetchone()
        items = db.execute("SELECT id, label, wrap, wrapped_dek, ct FROM vault_items ORDER BY id").fetchall()
    except sqlite3.Error:                         # 老版本的状态库没有这两张表
        return 0
    if keys is None:
        if items:
            problems.append(f"保险箱里有 {len(items)} 条内容，但没有密钥记录：这些内容解不开")
        return len(items)
    for bad in vault.check_stored_record(keys[0]):
        problems.append(f"保险箱的密钥记录有问题：{bad}")
    bad_items = [(i, label, why) for i, label, wrap, dek, ct in items if (why := vault.check_stored_item(i, wrap, dek, ct))]
    for i, label, why in bad_items[:20]:
        problems.append(f"保险箱的条目 {i}（{label}）有问题：{why}")
    if len(bad_items) > 20:
        problems.append(f"……另外还有 {len(bad_items) - 20} 条保险箱的条目有问题")
    return len(items)


def verify_vault(archive: str | Path, password: str) -> dict[str, Any]:
    """用主密码把包里保险箱的每一条在内存里解开一遍。只在命令行路径上调用（主密码只在扩展和命令行里输入）。
    返回 {ok, items, opened, problems}。明文不返回、不打印、不落盘；状态库的副本用完即删。"""
    from . import vault
    src = Path(archive).expanduser()
    out: dict[str, Any] = {"ok": False, "items": 0, "opened": 0, "problems": []}
    with tempfile.TemporaryDirectory(prefix="kb-verify-") as td:
        copy = Path(td) / "state.db"
        try:
            with tarfile.open(src, "r:gz") as tar:
                first = tar.next()
                state = str(json.loads(tar.extractfile(first).read()).get("state") or "") if first and first.name == "backup.json" else ""
                for m in tar:
                    if state and m.name == state and m.isfile():
                        copy.write_bytes(tar.extractfile(m).read())
                        break
        except (tarfile.TarError, EOFError, OSError, zlib.error, ValueError, AttributeError):
            pass
        if not copy.is_file():
            out["problems"].append("包里没有状态库，保险箱没法检查")
            return out
        try:
            db = sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)
            try:
                keys = db.execute("SELECT record FROM vault_keys WHERE id = 1").fetchone()
                items = db.execute("SELECT id, label, wrap, wrapped_dek, ct FROM vault_items ORDER BY id").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            keys, items = None, []
    out["items"] = len(items)
    if keys is None:
        if items:
            out["problems"].append(f"保险箱里有 {len(items)} 条内容，但没有密钥记录")
        out["ok"] = not items
        return out
    try:
        opened = vault.unlock(json.loads(keys[0]), password)
    except KBError as e:
        if "PyNaCl" in str(e):
            raise
        out["problems"].append("主密码不对，或密钥记录损坏")
        return out
    except Exception:
        out["problems"].append("主密码不对，或密钥记录损坏")
        return out
    for i, label, wrap, dek, ct in items:
        try:
            vault.decrypt(opened, {"id": i, "wrap": wrap, "wrapped_dek": dek, "ct": ct})
            out["opened"] += 1
        except Exception:
            out["problems"].append(f"保险箱的条目 {i}（{label}）解不开")
    out["ok"] = not out["problems"]
    return out


def last(store: Store) -> dict[str, Any] | None:
    try:
        return json.loads(store.meta_get("last_backup") or "")
    except ValueError:
        return None


def due(cfg: Config, store: Store) -> bool:
    """按 [backup] every_days 的设置，现在该不该自动备份一次。"""
    every = float(cfg["backup"].get("every_days", 0) or 0)
    if every <= 0:
        return False
    prev = last(store)
    try:
        at = float(prev.get("at", 0)) if isinstance(prev, dict) else 0.0
    except (TypeError, ValueError):
        at = 0.0
    # 记下的时间在以后（时钟往回拨过）：当成该备份了，不然要等到追上那一刻才有下一份（T99）
    return not at or at > time.time() + 3600 or time.time() - at >= every * 86400


def restore(archive: str, target: str, force: bool = False) -> dict[str, Any]:
    """把备份解到 target 目录。目录里已经有知识库时拒绝（除非 force）。索引不在备份里，恢复后要重建。"""
    src = Path(archive).expanduser()
    if not src.is_file():
        raise KBError(f"找不到备份文件 {src}")
    root = Path(target).expanduser().resolve()
    if root.exists() and not root.is_dir():
        raise KBError(f"{root} 是一个文件，不是目录。恢复要给一个目录（空的，或还不存在的）")
    if (root / "kb.toml").exists() and not force:
        raise KBError(f"{root} 里已经有一个知识库。换一个空目录，或加 --force 覆盖其中同名的文件")
    if force:                                   # 要盖掉现有的库：先确认这份备份是好的，不然解到一半断了，原来的库也毁了
        checked = verify(src)
        if not checked["ok"]:
            raise KBError("这份备份验证没过，没有动 " + str(root) + " 里的任何文件：" + "；".join(checked["problems"][:3])
                          + "。细看：kb backup --verify " + str(src))
    try:
        tar = tarfile.open(src, "r:gz")
    except (tarfile.TarError, OSError) as e:
        raise KBError(f"{src} 不是可读的备份文件：{e}") from None
    with tar:
        try:
            members = tar.getmembers()
        except (tarfile.TarError, EOFError, OSError, zlib.error):
            raise KBError(f"{BROKEN}。没有写入任何文件") from None
        names = {m.name for m in members}
        if "backup.json" not in names or "kb.toml" not in names:
            raise KBError("这个压缩包不是 kb backup 生成的备份（里面没有 backup.json 或 kb.toml）")
        try:
            manifest = json.load(tar.extractfile("backup.json"))
            newer = int(manifest.get("format", 0)) > FORMAT
        except (ValueError, TypeError, AttributeError, OverflowError, tarfile.TarError, EOFError, OSError, zlib.error):
            raise KBError("备份里的清单（backup.json）读不出来，已停止，没有写入任何文件") from None
        if newer:
            raise KBError("这份备份是更新版本的 kb 生成的，请先升级这台机器上的 kb")
        for m in members:                       # 只接受普通文件和目录，且必须落在目标目录里面
            dest = (root / m.name).resolve()
            if not (m.isfile() or m.isdir()) or m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts \
                    or (dest != root and root not in dest.parents):
                raise KBError(f"备份里有不该出现的条目：{m.name}，已停止，没有写入任何文件")
        clash = [m.name for m in members if m.name not in META
                 and ((m.isfile() and os.path.lexists(root / m.name)) or (m.isdir() and os.path.lexists(root / m.name) and not (root / m.name).is_dir()))]
        if clash and not force:                 # 目录里没有 kb.toml、但有同名的文件（自己的 AGENTS.md、.gitignore）：不声不响地换掉不行
            raise KBError(f"{root} 里已经有 {len(clash)} 个和备份里同名的文件（{'、'.join(clash[:5])}{' 等' if len(clash) > 5 else ''}），"
                          "没有写入任何文件。换一个空目录，或加 --force 覆盖它们")
        blocked = [m.name for m in members if m.isfile() and (root / m.name).is_dir()]
        if blocked:
            raise KBError(f"{root} 里的 {blocked[0]} 是一个目录，备份里它是文件。没有写入任何文件；换一个空目录")
        # 反过来也一样：备份里是目录（或文件要落在这个目录里），这里却有个同名的文件。加了 --force 也不行，
        # 不然写到一半才出错，留下半个库（T87）
        dirs = {d.as_posix() for m in members if m.name not in META
                for d in ([Path(m.name)] if m.isdir() else []) + list(Path(m.name).parents) if d.as_posix() != "."}
        wrong = sorted(d for d in dirs if os.path.lexists(root / d) and not (root / d).is_dir())
        if wrong:
            raise KBError(f"{root} 里的 {wrong[0]} 是一个文件，备份里它是目录。没有写入任何文件；换一个空目录")
        state_name = str(manifest.get("state") or ".kb/state.db")
        # 清单里写的状态库位置也要查：后面会按它改权限、删旁边的 -wal/-shm，不能让它指到目标目录外面去（T88）
        sp = Path(state_name)
        if sp.is_absolute() or ".." in sp.parts or state_name.startswith(("/", "\\")) \
                or root not in (root / sp).resolve().parents or state_name not in {m.name for m in members if m.isfile()}:
            raise KBError(f"备份的清单里状态库的位置不对（{state_name!r}），已停止，没有写入任何文件")
        alive: Any = True
        if (root / state_name).parent.is_dir():         # 这个目录上开着 kb serve：它手里的数据库连接会把旧内容写回新库，库就坏了（T88）
            from .manage import serve_lock
            alive = serve_lock((root / state_name).parent)
            if alive is None:
                raise KBError(f"{root} 上有一个 kb serve 正在运行。先停掉它再恢复；没有写入任何文件")
        root.mkdir(parents=True, exist_ok=True)
        dirs: list[tuple[Path, int]] = []
        for m in members:
            if m.name in META:
                continue
            dest = root / m.name
            if m.isdir():
                try:
                    dest.mkdir(parents=True, exist_ok=True)
                except OSError as e:            # 包里同名的先是文件后是目录（手工造的包）
                    raise KBError(f"解到 {m.name} 时出错：{e.strerror or e}。前面的文件已经写进 {root}，这个目录不能当知识库用") from None
                dirs.append((dest, m.mode))
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            final = dest
            # 先解到旁边再换上去，不在原文件上直接改。状态库：万一还有进程开着旧库，它留在旧文件上，写不坏新的（T88）。
            # 别的文件：磁盘满了、包坏了时，原来的好文件不会被截成半个（T96）
            dest = dest.with_name(dest.name + ".part")
            if m.name == state_name:            # 状态库一写出来就只给自己（T58）
                private_file(dest)
            try:
                if dest.is_symlink():           # 有人事先放了同名的链接：不顺着它去改写别处的文件（T99）
                    dest.unlink()
                with tar.extractfile(m) as fsrc, open(dest, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst)
                os.replace(dest, final)
                dest = final
                if m.name == state_name:        # 旧库留下的日志文件不能和新库混用：换上去就删，不等全部解完（T96）
                    for extra in (final.with_name(final.name + "-wal"), final.with_name(final.name + "-shm")):
                        extra.unlink(missing_ok=True)
            except (tarfile.TarError, EOFError, zlib.error):
                dest.unlink(missing_ok=True)
                raise KBError(f"{BROKEN}。解到 {m.name} 时断的，前面的文件已经写进 {root}，这个目录不能当知识库用") from None
            except OSError as e:                # 磁盘满了、没有权限：以前只报这个文件的错，没说目录已经是一半新一半旧（T96）
                dest.with_name(final.name + ".part").unlink(missing_ok=True)
                raise KBError(f"解到 {m.name} 时出错：{e.strerror or e}。前面的文件已经写进 {root}，这个目录现在一半新一半旧，不能当知识库用；"
                              "腾出空间或改好权限之后，原样再运行一次这条命令") from None
            os.utime(dest, (m.mtime, m.mtime))
            if os.name == "posix" and m.name != state_name:      # 权限照包里的来（T91）：脚本的可执行位、你特意收紧过的目录。只取读写执行九位
                os.chmod(dest, (m.mode & 0o777) or 0o600)
        if os.name == "posix":                  # 目录的权限放到最后改：先改的话，只读的目录会挡住往里写（T99，以前目录一律成了默认权限）
            for d, mode in reversed(dirs):
                if d != (root / state_name).parent and (mode & 0o700) == 0o700:
                    os.chmod(d, mode & 0o777)
    state = root / state_name
    for extra in (state.with_name(state.name + "-wal"), state.with_name(state.name + "-shm")):
        extra.unlink(missing_ok=True)           # 覆盖恢复时，旧库留下的日志文件不能和新库混用
    if os.name == "posix" and state.is_file():  # 恢复出来的 .kb/ 和状态库只给自己（T58），和新建的一样
        state.chmod(0o600)
        if state.parent != root:                # 状态库放在知识库目录本身时，不动知识库目录
            state.parent.chmod(0o700)
    if hasattr(alive, "close"):
        alive.close()
    return {"root": str(root), "manifest": manifest, "files": sum(m.isfile() and m.name not in META for m in members)}
