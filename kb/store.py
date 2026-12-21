"""入库状态库（SQLite）：每个来源一行，记录内容哈希、状态和归档位置。"""
from __future__ import annotations

import os
import re
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .config import private_dir, private_file

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  source_key TEXT UNIQUE NOT NULL,
  content_sha TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  category TEXT,
  privacy TEXT,
  title TEXT,
  doc_path TEXT,
  reasons TEXT,
  error TEXT,
  added_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_sha ON items(content_sha);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (
  name TEXT PRIMARY KEY,
  sha TEXT UNIQUE NOT NULL,
  scope TEXT NOT NULL,
  allow_private INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL,
  last_used REAL
);
CREATE TABLE IF NOT EXISTS sessions (
  sha TEXT PRIMARY KEY,
  token_name TEXT NOT NULL,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job TEXT NOT NULL,
  kind TEXT NOT NULL,
  source TEXT NOT NULL,
  label TEXT,
  opts TEXT NOT NULL,
  device TEXT,
  status TEXT NOT NULL,
  result TEXT,
  created_at REAL NOT NULL,
  finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_queue_job ON queue(job);
CREATE INDEX IF NOT EXISTS idx_queue_status ON queue(status);
"""
# 表结构的升级步骤。上面的 SCHEMA 是第 1 版；之后每次改表在这里加一项 (版本号, [SQL...])，只增不改。
# 打开状态库时按 PRAGMA user_version 逐项补做；补做之前先把旧库另存一份（state.db.bak-v<旧版本号>）。
MIGRATIONS: list[tuple[int, list[str]]] = [
    (2, ["ALTER TABLE items ADD COLUMN simhash TEXT",        # 正文的相似度指纹（16 位十六进制），用来发现内容相近的文档
         "ALTER TABLE items ADD COLUMN checked_at REAL"]),   # 上次检查网页有没有更新的时间
    (3, ["ALTER TABLE items ADD COLUMN later INTEGER"]),     # 待看：1 未读，2 已读，空 不在待看队列里
    (4, ["CREATE TABLE IF NOT EXISTS reminders (id TEXT PRIMARY KEY, text TEXT NOT NULL, due_at REAL NOT NULL, recur TEXT, "
         "status TEXT NOT NULL DEFAULT 'todo', created_at REAL NOT NULL, done_at REAL, notified_at REAL)"]),   # 提醒
    (5, ["CREATE TABLE IF NOT EXISTS vault_keys (id INTEGER PRIMARY KEY CHECK (id = 1), record TEXT NOT NULL, prev TEXT, "
         "created_at REAL NOT NULL, updated_at REAL NOT NULL)",
         "CREATE TABLE IF NOT EXISTS vault_items (id TEXT PRIMARY KEY, label TEXT NOT NULL, wrap TEXT NOT NULL, wrapped_dek TEXT NOT NULL, "
         "ct TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)"]),    # 保险箱：只存密文和明文标签
    (6, ["ALTER TABLE items ADD COLUMN device TEXT"]),       # 提交它的令牌名（命令行入库的为空）：被拦下的内容只有提交者和管理员能处理
]
SCHEMA_VERSION = MIGRATIONS[-1][0]
# 状态：archived 已入库 | review 待人工确认 | blocked_private 私密且无本地模型，未处理 | blocked_sensitive 含敏感信息被拦下，等用户决定
#       failed 失败 | gone 原链接已失效 | rejected 用户丢弃 | removed 用户删除 | duplicate、unchanged 只出现在处理结果里，不入库

# 状态给人看的说法（T83）：提示里不直接写 review、archived 这些内部名字。命令行和网页各有一张更全的表（含入库结果）。
STATUS_LABEL = {"archived": "已入库", "review": "待确认", "rejected": "已丢弃", "blocked_private": "私密未处理", "failed": "失败",
                "gone": "已失效", "blocked_sensitive": "已拦下", "removed": "已删除"}


def status_label(status: str | None) -> str:
    return STATUS_LABEL.get(status or "", status or "未知")


PATCHABLE = {"status", "category", "privacy", "title", "doc_path", "reasons", "error", "content_sha", "kind", "simhash",
             "checked_at", "later", "device"}


# 文档在库里、能读能搜到的两种状态。“已失效”（gone）只是原网页没了，文档还在：能改、能挪、删了要同步（T91、T98）
SEARCHABLE = ("archived", "gone")

class Store:
    def __init__(self, path: Path) -> None:
        private_file(private_dir(path.parent) / path.name)     # 新建的 .kb/ 是 0700、状态库 0600（T58）；WAL、SHM 跟着状态库
        self.path = path
        # 等锁最多 30 秒：kb serve 和命令行可能同时写这个库
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            try:                               # WAL：读不挡写、写不挡读。个别文件系统（某些网络盘）不支持，退回默认方式
                self._db.execute("PRAGMA journal_mode=WAL")
                self._db.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.DatabaseError:
                pass
            self._migrate()

    def _migrate(self) -> None:
        """表结构版本记在 PRAGMA user_version 里：0 = 新库或第 1 版之前建的库，其余是版本号。"""
        ver = self._db.execute("PRAGMA user_version").fetchone()[0]
        if ver > SCHEMA_VERSION:
            raise SystemExit(f"[错误] 状态库是更新版本的 kb 建的（第 {ver} 版，这里的 kb 只认识到第 {SCHEMA_VERSION} 版），"
                             "请先升级这台机器上的 kb。")
        if ver == SCHEMA_VERSION:
            return
        had_data = bool(self._db.execute("SELECT 1 FROM sqlite_master WHERE name = 'items'").fetchone())
        if had_data:                           # 升级前留一份旧库；升级出错时可以拿它换回去
            bak = self.path.with_name(f"{self.path.name}.bak-v{max(ver, 1)}")
            if not bak.exists():               # 先写到临时名字再改名：写到一半断了的话，下次不会把半个文件当成备份
                # 临时名带进程号：升级后 kb serve、kb watch、定时的 kb sync 同时第一次打开旧库时，
                # 以前都往同一个 .part 写、还先删掉别人的，多数进程带着英文栈退出（T101）
                part = bak.with_name(f"{bak.name}.{os.getpid()}.{threading.get_ident()}.part")
                private_file(part)             # 里面有令牌的哈希：和状态库一样只给自己
                dst = sqlite3.connect(part)
                try:
                    self._db.backup(dst)
                finally:
                    dst.close()
                if bak.exists():               # 别的进程先留好了
                    part.unlink(missing_ok=True)
                else:
                    os.replace(part, bak)
        self._db.executescript(SCHEMA)
        for target, steps in MIGRATIONS:
            if target <= max(ver, 1):
                continue
            try:
                self._db.execute("BEGIN IMMEDIATE")
                now = self._db.execute("PRAGMA user_version").fetchone()[0]
                if now < target:               # 另一个进程可能刚好升级完
                    for sql in steps:
                        m = re.match(r"ALTER TABLE (\w+) ADD COLUMN (\w+)", sql)
                        if m and any(c["name"] == m.group(2) for c in self._db.execute(f"PRAGMA table_info({m.group(1)})")):
                            continue           # 这一列已经在了（上次升级做到一半）
                        self._db.execute(sql)
                    self._db.execute(f"PRAGMA user_version = {target}")
                self._db.execute("COMMIT")
            except sqlite3.Error as e:
                try:
                    self._db.execute("ROLLBACK")
                except sqlite3.Error:          # 连事务都没开成（库正被占着）：没有可回滚的，别让它盖掉下面这句
                    pass
                raise SystemExit(f"[错误] 状态库升级到第 {target} 版时失败：{e}。旧库的备份在 {self.path}.bak-v{max(ver, 1)}") from None

    def backup_to(self, dest: Path) -> None:
        """把状态库完整地另存一份（用 SQLite 的在线备份，服务运行中也能做）。"""
        with self._lock:
            dst = sqlite3.connect(dest)
            try:
                self._db.backup(dst)
            finally:
                dst.close()

    def set_fields(self, item_id: str, **fields) -> None:
        """只改一行里的几列，不动 updated_at（用于记录指纹、检查时间这类不算“内容变化”的信息）。"""
        with self._lock:
            self._db.execute(f"UPDATE items SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
                             (*fields.values(), item_id))
            self._db.commit()

    def set_later(self, item_id: str, later: int | None) -> None:
        """改待看的状态（1 未读、2 已读、空 不在队列里），并记下标成已读的时间（T95）。
        时间记在 meta 的 later_done 里（{文档 ID: 时间}），不加列：回顾要数“这段时间看完几条”，而这一列的改动不动 updated_at。
        只留最近 400 天的。"""
        self.set_fields(item_id, later=later)
        now = time.time()

        def fn(old: str | None) -> str | None:
            try:
                m = {k: v for k, v in json.loads(old or "{}").items() if isinstance(v, (int, float)) and v > now - 400 * 86400}
            except (ValueError, AttributeError):
                m = {}
            if later == 2:
                m[item_id] = now
            elif item_id not in m:
                return None
            else:
                del m[item_id]
            return json.dumps(m)
        self.meta_update("later_done", fn)

    def later_done(self) -> dict[str, float]:
        """文档 ID → 标成已读的时间。没有记录的（T95 之前标的）不在里面。"""
        try:
            m = json.loads(self.meta_get("later_done") or "{}")
            return {str(k): float(v) for k, v in m.items() if isinstance(v, (int, float))}
        except (ValueError, AttributeError):
            return {}

    def queue_sources(self) -> set[str]:
        """还在排队或正在处理的任务用到的来源（清理上传文件时要避开）。"""
        with self._lock:
            rows = self._db.execute("SELECT source, opts FROM queue WHERE status IN ('queued','running')").fetchall()
        out = {r["source"] for r in rows}
        for r in rows:                               # 浏览器送来的那份页面也算（T88）
            try:
                pf = json.loads(r["opts"] or "{}").get("prefetched_file")
            except (ValueError, AttributeError):
                pf = None
            if isinstance(pf, str) and pf:
                out.add(pf)
        return out

    def get(self, item_id: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    def find_prefix(self, prefix: str) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT * FROM items WHERE id LIKE ?", (prefix + "%",)).fetchall()

    def simhashes(self) -> list[tuple[str, str, str]]:
        """已入库和待确认、有指纹的条目：(ID, 指纹, 来源标识)。查重只要这三列，不用把整张表每一列都读出来（T81）。"""
        with self._lock:
            return [(r[0], r[1], r[2]) for r in self._db.execute(
                "SELECT id, simhash, source_key FROM items WHERE status IN ('archived','review') AND simhash IS NOT NULL AND simhash != ''")]

    def private_ids(self) -> set[str]:
        """状态库里标着私密的条目的 ID。只读一列：各处“没有私密权限就不给看”的筛选都要它（T84）。"""
        with self._lock:
            return {r[0] for r in self._db.execute("SELECT id FROM items WHERE privacy = 'local'")}

    def without_simhash(self) -> list[sqlite3.Row]:
        """已入库和待确认、有文档、还没算过指纹的条目（老版本入库的）。"""
        with self._lock:
            return self._db.execute("SELECT id, doc_path FROM items WHERE simhash IS NULL AND doc_path IS NOT NULL "
                                    "AND status IN ('archived','review')").fetchall()

    def by_sha(self, sha: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(
                "SELECT * FROM items WHERE content_sha = ? AND status IN ('archived','review')", (sha,)).fetchone()

    def upsert(self, **f) -> None:
        """写一整行。没给的列清空，只有入库时间、指纹、检查时间、待看、提交者沿用旧值。
        “读旧值、写新行”在一个事务里（T80）：以前两步之间别的进程改了待看标记，会被这里拿旧值盖回去。
        只想改几列的用 patch。"""
        now = time.time()
        with self._lock:
            mine = not self._db.in_transaction       # 调用方自己开着事务成批写时（造测试库的脚本），并进它那一个
            if mine:
                self._db.execute("BEGIN IMMEDIATE")
            try:
                old = self._db.execute("SELECT added_at, simhash, checked_at, later, device FROM items WHERE id = ?", (f["id"],)).fetchone()
                row = {"category": None, "privacy": None, "title": None, "doc_path": None, "reasons": None,
                       "error": None, "simhash": old["simhash"] if old else None,
                       "checked_at": old["checked_at"] if old else None, "later": old["later"] if old else None,
                       "device": old["device"] if old else None, **f, "added_at": old["added_at"] if old else now, "updated_at": now}
                cols = ", ".join(row)
                self._db.execute(f"INSERT OR REPLACE INTO items ({cols}) VALUES ({', '.join('?' * len(row))})",
                                 tuple(row.values()))
                self._db.commit()
            except BaseException:
                if mine:
                    self._db.rollback()
                raise

    def patch(self, item_id: str, **fields) -> bool:
        """只改给了的几列，别的列不动；更新时间记成现在。没有这一行时返回 False（T80）。
        以前这类改动是“读出整行、改几项、整行写回”，读和写之间别处的改动（比如标成已读）会丢。"""
        if not fields:
            return False
        bad = set(fields) - PATCHABLE
        if bad:
            raise ValueError(f"不能这样改的列：{', '.join(sorted(bad))}")
        with self._lock:
            cur = self._db.execute(f"UPDATE items SET {', '.join(k + ' = ?' for k in fields)}, updated_at = ? WHERE id = ?",
                                   (*fields.values(), time.time(), item_id))
            self._db.commit()
            return cur.rowcount > 0

    # ---- 保险箱（只有密文）----
    def vault_keys(self) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM vault_keys WHERE id = 1").fetchone()

    def vault_keys_set(self, record: str) -> None:
        now = time.time()
        with self._lock:
            self._db.execute("INSERT INTO vault_keys (id, record, created_at, updated_at) VALUES (1, ?, ?, ?) "
                             "ON CONFLICT(id) DO UPDATE SET prev = record, record = excluded.record, updated_at = excluded.updated_at",
                             (record, now, now))
            self._db.commit()

    def vault_count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM vault_items").fetchone()[0]

    def vault_items(self) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT id, label, wrap, created_at, updated_at FROM vault_items ORDER BY updated_at DESC").fetchall()

    def vault_item(self, vid: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM vault_items WHERE id = ?", (vid,)).fetchone()

    def vault_item_add(self, vid: str, label: str, wrap: str, wrapped_dek: str, ct: str) -> None:
        now = time.time()
        with self._lock:
            self._db.execute("INSERT INTO vault_items (id, label, wrap, wrapped_dek, ct, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (vid, label, wrap, wrapped_dek, ct, now, now))
            self._db.commit()

    def vault_item_update(self, vid: str, **fields) -> None:
        fields["updated_at"] = time.time()
        with self._lock:
            self._db.execute(f"UPDATE vault_items SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", (*fields.values(), vid))
            self._db.commit()

    def vault_item_delete(self, vid: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM vault_items WHERE id = ?", (vid,))
            self._db.commit()

    # ---- 提醒 ----
    def reminder_add(self, text: str, due_at: float, recur: str) -> str:
        import uuid
        rid = uuid.uuid4().hex[:8]
        with self._lock:
            self._db.execute("INSERT INTO reminders (id, text, due_at, recur, status, created_at) VALUES (?, ?, ?, ?, 'todo', ?)",
                             (rid, text, due_at, recur, time.time()))
            self._db.commit()
        return rid

    def reminder_get(self, rid: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM reminders WHERE id = ?", (rid,)).fetchone()

    def reminder_list(self) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT * FROM reminders ORDER BY due_at").fetchall()

    def reminder_update(self, rid: str, **fields) -> None:
        with self._lock:
            self._db.execute(f"UPDATE reminders SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", (*fields.values(), rid))
            self._db.commit()

    def reminder_delete(self, rid: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM reminders WHERE id = ?", (rid,))
            self._db.commit()

    # ---- 访问令牌（只存哈希）----
    def token_add(self, name: str, sha: str, scope: str, allow_private: bool) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE token_name = ?", (name,))
            self._db.execute("INSERT OR REPLACE INTO tokens (name, sha, scope, allow_private, created_at) "
                             "VALUES (?, ?, ?, ?, ?)", (name, sha, scope, int(allow_private), time.time()))
            self._db.commit()

    def token_by_sha(self, sha: str) -> sqlite3.Row | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM tokens WHERE sha = ?", (sha,)).fetchone()
            if r:
                self._db.execute("UPDATE tokens SET last_used = ? WHERE name = ?", (time.time(), r["name"]))
                self._db.commit()
            return r

    def token_list(self) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT * FROM tokens ORDER BY created_at").fetchall()

    def token_revoke(self, name: str) -> bool:
        with self._lock:
            n = self._db.execute("DELETE FROM tokens WHERE name = ?", (name,)).rowcount
            # 连登录会话一起删：否则以后用同一个名字再建令牌，旧的会话会跟着活过来
            self._db.execute("DELETE FROM sessions WHERE token_name = ?", (name,))
            self._db.commit()
            return bool(n)

    def meta_get(self, k: str) -> str | None:
        with self._lock:
            r = self._db.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
            return r["v"] if r else None

    def meta_set(self, k: str, v: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, v))
            self._db.commit()

    def meta_update(self, k: str, fn: Callable[[str | None], str | None]) -> str | None:
        """先读后写一个键，在一个 BEGIN IMMEDIATE 事务里做：kb serve 和命令行同时改也不会丢掉对方的那一笔（T55）。
        fn 拿到旧值（没有时是 None），返回新值；返回 None 表示不改。fn 抛错时什么都不改，错照样抛出。
        fn 在锁里跑，里面不要再调这个 Store 的方法。"""
        with self._lock:
            if self._db.in_transaction:
                self._db.commit()
            self._db.execute("BEGIN IMMEDIATE")
            try:
                r = self._db.execute("SELECT v FROM meta WHERE k = ?", (k,)).fetchone()
                new = fn(r["v"] if r else None)
                if new is not None:
                    self._db.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?, ?)", (k, new))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            return new

    def by_key(self, source_key: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute("SELECT * FROM items WHERE source_key = ?", (source_key,)).fetchone()

    def list(self, status: str | None = None) -> list[sqlite3.Row]:
        with self._lock:
            if status:
                return self._db.execute(
                    "SELECT * FROM items WHERE status = ? ORDER BY updated_at DESC", (status,)).fetchall()
            return self._db.execute("SELECT * FROM items ORDER BY updated_at DESC").fetchall()

    def archived_keys(self) -> list[tuple[str, str, str | None]]:
        """已入库的每一篇的 (id, source_key, simhash)。“相关”每次都要全部过一遍，只取这三列（T68）。"""
        with self._lock:
            return [tuple(r) for r in self._db.execute("SELECT id, source_key, simhash FROM items WHERE status = 'archived'")]

    def counts(self) -> dict[str, int]:
        with self._lock:
            return {r["status"]: r["n"] for r in
                    self._db.execute("SELECT status, COUNT(*) n FROM items GROUP BY status")}

    # ---- 网页登录会话（只存哈希；令牌被吊销后会话随之失效）----
    def session_add(self, sha: str, token_name: str, ttl: float) -> None:
        now = time.time()
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            self._db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?, ?, ?)", (sha, token_name, now, now + ttl))
            self._db.commit()

    def session_token(self, sha: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(
                "SELECT t.* FROM sessions s JOIN tokens t ON t.name = s.token_name "
                "WHERE s.sha = ? AND s.expires_at > ?", (sha, time.time())).fetchone()

    def session_del(self, sha: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE sha = ?", (sha,))
            self._db.commit()

    # ---- 后台任务队列（网页提交的入库、同步等；重启后未完成的任务继续做）----
    def queue_add(self, job: str, kind: str, source: str, label: str, opts: str, device: str) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO queue (job, kind, source, label, opts, device, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'queued', ?)", (job, kind, source, label, opts, device, time.time()))
            self._db.commit()
            return int(cur.lastrowid)

    def queue_next(self, sync: bool = False) -> sqlite3.Row | None:
        """取下一个任务。同步索引的任务和其他任务分开取：它们由不同的线程做，互不等待。
        备份也归同步那个线程（T90）：大库打包要几分钟，放在入库线程里这期间新提交的内容都停在“排队”。"""
        with self._lock:
            r = self._db.execute(f"SELECT * FROM queue WHERE status = 'queued' AND kind {'' if sync else 'NOT '}IN ('sync', 'publish', 'backup') "
                                 "ORDER BY id LIMIT 1").fetchone()
            if r:
                self._db.execute("UPDATE queue SET status = 'running' WHERE id = ?", (r["id"],))
                self._db.commit()
            return r

    def queue_update(self, qid: int, result: str, status: str | None = None) -> None:
        with self._lock:
            if status:
                self._db.execute("UPDATE queue SET result = ?, status = ?, finished_at = ? WHERE id = ?",
                                 (result, status, time.time(), qid))
            else:
                self._db.execute("UPDATE queue SET result = ? WHERE id = ?", (result, qid))
            self._db.commit()

    def queue_reset(self) -> int:
        """服务启动时调用：上次没做完的任务重新排队。"""
        with self._lock:
            n = self._db.execute("UPDATE queue SET status = 'queued' WHERE status = 'running'").rowcount
            self._db.commit()
        self.queue_prune()
        return n

    def queue_active(self, kind: str) -> bool:
        """这种任务有没有正排着或正在做的。"""
        with self._lock:
            return self._db.execute("SELECT 1 FROM queue WHERE kind = ? AND status IN ('queued', 'running') LIMIT 1", (kind,)).fetchone() is not None

    def queue_waiting(self, kind: str, source: str, running: bool = False, opts: str | None = None) -> str:
        """同样的任务已经排着（running=True 时正在做的也算）就给它的任务号，没有给空。连点两下不排两个（T98）。"""
        with self._lock:
            # opts 给了就连参数一起比：“检查网页”和“更新 GitHub 项目”是同一种任务、不同的参数（T99）
            row = self._db.execute(f"SELECT job FROM queue WHERE kind = ? AND source = ? AND status IN ('queued'{', ' + repr('running') if running else ''}) "
                                   + ("AND opts = ? " if opts is not None else "") + "ORDER BY id LIMIT 1",
                                   (kind, source) + ((opts,) if opts is not None else ())).fetchone()
            return row["job"] if row else ""

    def queue_prune(self) -> int:
        """删掉做完超过 30 天的任务。启动时和每小时的清理里各做一次（T90；以前只在启动时，服务连开几个月就一直攒着）。"""
        with self._lock:
            n = self._db.execute("DELETE FROM queue WHERE finished_at IS NOT NULL AND finished_at < ?",
                                 (time.time() - 30 * 86400,)).rowcount
            self._db.commit()
            return n

    def by_added(self, newest_first: bool = True, later_only: bool = False, batch: int = 500) -> Any:
        """按存入时间给：先给最前面的一批，不够再一次取完剩下的。“最近”多半只要前几十条，不必把整张表搬出来（T91）。
        T98：以前剩下的也一批一批取，每批都把整张表重排一遍，筛不满时两万篇要一秒多；现在最多两条查询。"""
        sql = (f"SELECT * FROM items {'WHERE later IS NOT NULL AND later != 0 ' if later_only else ''}"
               f"ORDER BY added_at {'DESC' if newest_first else 'ASC'}, id LIMIT ? OFFSET ?")
        with self._lock:
            rows = self._db.execute(sql, (batch, 0)).fetchall()
        yield from rows
        if len(rows) < batch:
            return
        with self._lock:
            rows = self._db.execute(sql, (-1, batch)).fetchall()
        yield from rows

    def list_in(self, statuses: tuple[str, ...], limit: int = 200) -> list[sqlite3.Row]:
        """这几种状态里最近动过的若干条。给只要“待处理的前几十条”的接口用，不把整张表搬出来（T90）。"""
        with self._lock:
            return self._db.execute(f"SELECT * FROM items WHERE status IN ({','.join('?' * len(statuses))}) "
                                    "ORDER BY updated_at DESC LIMIT ?", (*statuses, limit)).fetchall()

    def queue_job(self, job: str) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT * FROM queue WHERE job = ? ORDER BY id", (job,)).fetchall()

    def queue_recent(self, limit: int = 30) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute("SELECT * FROM queue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def queue_oldest(self) -> float:
        """排着队的任务里最早那个是什么时候排上的；没有排着的返回现在。"""
        with self._lock:
            r = self._db.execute("SELECT MIN(created_at) t FROM queue WHERE status = 'queued'").fetchone()
        return float(r["t"]) if r and r["t"] else time.time()

    def queue_counts(self) -> dict[str, int]:
        with self._lock:
            return {r["status"]: r["n"] for r in self._db.execute(
                "SELECT status, COUNT(*) n FROM queue WHERE status IN ('queued','running') GROUP BY status")}

    def items_page(self, status: str | None, q: str | None, limit: int, offset: int, kinds: tuple[str, ...] = (),
                   sort: str = "updated", desc: bool = True, category: str | None = None,
                   hide_private: bool = False, also_ids: tuple[str, ...] = (),
                   hide_ids: tuple[str, ...] = ()) -> tuple[list[sqlite3.Row], int]:
        """hide_ids：另外要藏起来的几篇（只在文档头部标了私密、状态库里没标的，T87）。"""
        where, args = [], []
        if hide_ids:
            where.append(f"id NOT IN ({', '.join('?' * len(hide_ids))})")
            args += list(hide_ids)
        if kinds:
            where.append(f"kind IN ({', '.join('?' * len(kinds))})")
            args += list(kinds)
        if category:
            where.append("category = ?")
            args.append(category)
        col = {"updated": "updated_at", "added": "added_at", "title": "title COLLATE NOCASE", "category": "category",
               "kind": "kind", "status": "status"}.get(sort, "updated_at")
        if hide_private:                       # 被拦下的和搁置的内容也按私密记着，但它们本来就是等人处理的，照常列出
            where.append("(privacy IS NULL OR privacy != 'local' OR status IN ('blocked_sensitive', 'blocked_private'))")
        if status == "pending":
            where.append("status IN ('review','failed','blocked_private','blocked_sensitive')")
        elif status:
            where.append("status = ?")
            args.append(status)
        if q:
            ids = list(also_ids)[:500]                 # 筛选词正好是一个标签时，用了这个标签的文档也算（T13）
            more = f" OR id IN ({', '.join('?' * len(ids))})" if ids else ""
            where.append(f"(title LIKE ? OR source_key LIKE ? OR id LIKE ? OR category = ?{more})")
            args += [f"%{q}%", f"%{q}%", f"{q}%", q, *ids]
        w = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = self._db.execute(f"SELECT COUNT(*) n FROM items{w}", args).fetchone()["n"]
            rows = self._db.execute(f"SELECT * FROM items{w} ORDER BY {col} {'DESC' if desc else 'ASC'}, updated_at DESC LIMIT ? OFFSET ?",
                                    (*args, limit, offset)).fetchall()
        return rows, total
