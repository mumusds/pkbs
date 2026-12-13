#!/usr/bin/env python3
"""装好之后跑一遍验收：在一个临时知识库里把入库、检索、服务、备份、提醒各走一遍，出一份报告。

    python3 scripts/acceptance.py                       # 不用模型能做的部分
    python3 scripts/acceptance.py --config ~/kb/kb.toml # 用这份配置里的模型和推送地址（只读 [llm]、[remind] 两节）
    python3 scripts/acceptance.py --out report.md       # 报告另存一份

不碰你的知识库：所有东西都在一个临时目录里，跑完就删（--keep 留着）。
不碰全局的 QMD 索引：索引建在临时目录的 .qmd 里；建不出来就跳过检索，不退回全局索引。
发给模型的只有脚本自带的几篇样本。报告里不写密钥、令牌和完整的接口地址，可以直接发给开发者。

每一步三种结果：通过、失败（附原因和下一步怎么查）、跳过（附缺什么）。退出码只看有没有失败。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
PASS, FAIL, SKIP = "通过", "失败", "跳过"
FAKE_KEY_ENV = "KB_ACCEPT_FAKE_KEY"

# ---------- 自带的样本 ----------
CODE = '''#!/bin/bash
set -euo pipefail

for dir in /srv/data /srv/photos; do
    rsync -a --delete --link-dest="/backup/latest" \\
        "$dir" "/backup/$(date +%F)/"
done'''

WEB_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>用 rsync 做按天的增量备份</title></head><body><article>
<h1>用 rsync 做按天的增量备份</h1>
<p>家里的小服务器上有两个目录要备份：数据目录和照片目录。最省事的办法是用 rsync 的硬链接功能，每天生成一个完整的目录，
没变的文件只是指向前一天的硬链接，所以看起来每天都是全量，占的空间却只有变化的那一部分。</p>
<p>关键是 link-dest 这个参数：它告诉 rsync 去哪里找没有变化的文件。下面是放进定时任务里的脚本，每天凌晨跑一次。</p>
<pre><code class="language-bash">{code}</code></pre>
<p>跑完之后记得把 latest 这个软链接指到当天的目录，下一次备份才知道和谁比。恢复的时候直接把某一天的目录复制回去就行，
不需要任何专门的工具。这个办法用了两年，中间换过一次硬盘，没有丢过文件。</p>
<p>要注意两点：备份盘必须是支持硬链接的文件系统；删除旧备份时直接删目录就可以，硬链接保证别的日期不受影响。</p>
</article></body></html>""".format(code=CODE.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;"))

PLAIN_CODE = '''server {
    listen 443 ssl;
    server_name kb.example.org;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}'''

PLAIN_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>给内网服务配一个 nginx 反向代理</title></head><body><article>
<h1>给内网服务配一个 nginx 反向代理</h1>
<p>内网里跑着一个只监听本机端口的服务，想让家里别的设备也能用加密连接访问它。最简单的办法是在同一台机器上放一个 nginx，
由它来接外面的请求、处理证书，再把请求转给本机的那个端口。这样服务本身不用改，也不用直接暴露出去。</p>
<p>配置只有一个 server 块。转发时要把原来的主机名和来访地址带过去，后面的服务才知道是谁在访问。</p>
<pre><code class="language-nginx">{code}</code></pre>
<p>改完先用 nginx -t 检查语法，再重新加载。证书可以用自动续期的工具申请，放在默认的位置就行。
如果后面的服务有上传文件的功能，记得把请求体大小的上限调大，否则大文件会被 nginx 直接拒绝。</p>
</article></body></html>""".format(code=PLAIN_CODE)

NOTE_MD = """# PostgreSQL 慢查询排查记录

线上的订单列表接口突然变慢，从几十毫秒变成三四秒。排查过程记在这里，下次遇到照着做。

先打开慢查询日志，把超过一秒的语句记下来，确认是哪一条。然后看执行计划：

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, total FROM orders
WHERE user_id = 42 AND created_at > now() - interval '30 days'
ORDER BY created_at DESC LIMIT 20;
```

计划里是顺序扫描，说明没有用上索引。原因是原来的索引只建在 user_id 上，排序还要再排一遍。
建一个 (user_id, created_at) 的联合索引之后，同一条语句回到二十毫秒以内。

教训：列表接口的筛选条件和排序字段要放进同一个索引；上线前用真实数据量看一眼执行计划。
"""

SECRET = "S3cretPass99xK"
SECRET_MD = f"""# 测试库的连接方式

验收脚本自带的假数据，用来确认带密码的内容会被拦下。

应用连接测试库用这一串：postgres://appuser:{SECRET}@db.internal.example:5432/app

连不上的时候先看防火墙，再看连接数有没有满。平时不要直接连生产库，先在测试库上把语句跑通。
这段话后面再凑一些字数，让正文长度超过入库的最低要求，免得因为太短进了待确认队列而不是被敏感检查拦下。
"""

MEMO = "验收备忘：机柜钥匙放在前台左边第二个抽屉"


class Result:
    def __init__(self, status: str, detail: str = "", hint: str = "") -> None:
        self.status, self.detail, self.hint = status, detail, hint


class Skip(Exception):
    """这一步做不了：缺东西，不算失败。"""


class Fail(Exception):
    def __init__(self, detail: str, hint: str = "") -> None:
        super().__init__(detail)
        self.hint = hint


class Ctx:
    """跑一遍验收要带着走的东西。"""

    def __init__(self, args: argparse.Namespace, work: Path) -> None:
        self.args, self.work, self.lib = args, work, work / "kb"
        self.env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT), os.environ.get("PYTHONPATH", "")])),
                    "PYTHONIOENCODING": "utf-8", "KB_TOKEN": "",
                    "NO_PROXY": ",".join(filter(None, [os.environ.get("NO_PROXY", ""), "127.0.0.1,localhost"])),
                    "no_proxy": ",".join(filter(None, [os.environ.get("no_proxy", ""), "127.0.0.1,localhost"]))}
        self.llm: dict[str, Any] = {}          # 这次用的模型：{base_url, model, api_key_env, vision_model}，空 = 不用模型
        self.remind: dict[str, Any] = {}       # 用户配置里的 [remind]
        self.fake: Any = None                  # 假模型（开发时用）
        self.ids: dict[str, str] = {}          # 样本名 → 文档 ID
        self.token = ""
        self.qmd_ready = False
        self.secrets: list[str] = []           # 报告里不许出现的字样

    def kb(self, *argv: str, timeout: int = 300, stdin: str | None = None) -> subprocess.CompletedProcess:
        """在临时知识库里运行 kb 命令。PWD 也要改：qmd 靠它找项目内的索引。"""
        return subprocess.run([sys.executable, "-m", "kb", *argv], cwd=self.lib, env={**self.env, "PWD": str(self.lib)},
                              capture_output=True, text=True, timeout=timeout, input=stdin, encoding="utf-8", errors="replace")

    def ok(self, *argv: str, timeout: int = 300, stdin: str | None = None) -> str:
        p = self.kb(*argv, timeout=timeout, stdin=stdin)
        if p.returncode != 0:
            raise Fail(f"`kb {' '.join(argv[:3])}` 退出码 {p.returncode}：{tail(p.stdout + p.stderr)}")
        return p.stdout + p.stderr

    def item(self, name: str) -> Any:
        """按来源文件名找状态库里的那一条。"""
        from kb.store import Store
        store = Store(self.lib / ".kb" / "state.db")
        try:
            rows = [dict(r) for r in store.list() if name in (r["source_key"] or "")]
        finally:
            store._db.close()
        return rows[-1] if rows else None


def tail(text: str, n: int = 400) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[-n:] if text else "（没有输出）"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def set_key(text: str, section: str, key: str, value: str) -> str:
    """改 kb.toml 里某一节的某个键（模板里每个键都在，所以只改不加）。"""
    m = re.search(rf"(?m)^\[{re.escape(section)}\][^\n]*\n", text)
    if not m:
        raise Fail(f"kb.toml 里没有 [{section}] 一节")
    end = re.search(r"(?m)^\[", text[m.end():])
    stop = m.end() + (end.start() if end else len(text) - m.end())
    body, n = re.subn(rf"(?m)^({re.escape(key)}\s*=\s*)[^\n#]*", lambda k: k.group(1) + json.dumps(value, ensure_ascii=False) + " ", text[m.end():stop], count=1)
    if not n:
        body = f"{key} = {json.dumps(value, ensure_ascii=False)}\n" + body
    return text[:m.end()] + body + text[stop:]


def host_of(url: str) -> str:
    return urllib.parse.urlsplit(url or "").hostname or ""


# ---------- 各步 ----------
def step_env(c: Ctx) -> Result:
    if sys.version_info < (3, 11):
        raise Fail(f"Python 是 {sys.version.split()[0]}，需要 3.11 以上")
    import kb
    have, missing = [f"Python {sys.version.split()[0]}", f"pkbs {kb.__version__}"], []
    for mod, why in (("trafilatura", "网页正文提取"), ("lxml", "代码块保真"), ("nacl", "命令行解锁保险箱"), ("fitz", "PDF"), ("mammoth", "Word")):
        try:
            __import__(mod)
            have.append(mod)
        except Exception:
            missing.append(f"{mod}（{why}）")
    for tool, why in (("qmd", "检索"), ("git", "Git 镜像"), ("node", "只在开发时用")):
        (have if shutil.which(tool) else missing).append(tool if shutil.which(tool) else f"{tool}（{why}）")
    if "trafilatura" not in have or "lxml" not in have:
        raise Fail("缺 " + "、".join(m for m in missing if m.startswith(("trafilatura", "lxml"))), '在程序目录里运行 pip install ".[all]"')
    return Result(PASS, "有：" + "、".join(have) + ("。没有：" + "、".join(missing) if missing else ""))


def step_init(c: Ctx) -> Result:
    c.lib.mkdir(parents=True)
    use_qmd = bool(shutil.which("qmd")) and not c.args.no_qmd
    out = c.ok("init", ".", "--admin-token", "accept", *([] if use_qmd else ["--no-qmd"]))
    m = re.search(r"(?m)^\s{4}(\S{20,})\s*$", out)
    if not m:
        raise Fail("kb init 没有给出管理令牌：" + tail(out))
    c.token = m.group(1)
    c.secrets.append(c.token)
    toml = c.lib / "kb.toml"
    text = toml.read_text(encoding="utf-8")
    ext = c.llm or {"base_url": "", "model": "", "api_key_env": "", "vision_model": ""}
    for k in ("base_url", "model", "api_key_env", "vision_model"):
        text = set_key(text, "llm.external", k, str(ext.get(k) or ""))
    toml.write_text(text, encoding="utf-8")
    c.qmd_ready = use_qmd and (c.lib / ".qmd").exists()
    if not c.qmd_ready:                        # 没有项目内的索引时，qmd 会去开全局索引：指到临时目录里，不碰它
        c.env["INDEX_PATH"] = str(c.work / "no-global-index.sqlite")
    note = "索引建在临时目录的 .qmd 里" if c.qmd_ready else "没有建索引" + ("（没有安装 qmd）" if not shutil.which("qmd") else "（--no-qmd，或 qmd init 没成功）")
    return Result(PASS, f"临时知识库建好了；{note}")


def step_add_plain(c: Ctx) -> Result:
    (c.lib / "inbox").mkdir(exist_ok=True)
    src = c.lib / "inbox" / "accept-plain.html"
    src.write_text(PLAIN_HTML, encoding="utf-8")
    c.ok("add", str(src), "--no-llm", "--category", "deploy")
    row = c.item("accept-plain.html")
    if not row or row["status"] != "archived":
        raise Fail(f"没有入库，状态是 {row['status'] if row else '没有记录'}")
    body = (c.lib / row["doc_path"]).read_text(encoding="utf-8")
    if PLAIN_CODE not in body:
        raise Fail("入库后的代码块和原文不一样（换行、缩进或续行符变了）", "把这一步的报告发给开发者")
    c.ids["plain"] = row["id"]
    return Result(PASS, "不调用模型入库一篇带代码块的网页，代码块逐字符保留")


def step_add_model(c: Ctx) -> Result:
    if not c.llm:
        raise Skip("没有配置模型（用 --config 指一份 kb.toml，或 --base-url、--model、--key-env）")
    if c.llm.get("api_key_env") and not os.environ.get(c.llm["api_key_env"]):
        raise Skip(f"环境变量 {c.llm['api_key_env']} 没有设，模型调不了")
    web, note = c.lib / "inbox" / "accept-web.html", c.lib / "inbox" / "accept-note.md"
    web.write_text(WEB_HTML, encoding="utf-8")
    note.write_text(NOTE_MD, encoding="utf-8")
    t0 = time.time()
    out = c.ok("add", str(web), str(note), timeout=600)
    took = time.time() - t0
    done = []
    for key, name, must in (("web", "accept-web.html", CODE), ("note", "accept-note.md", "EXPLAIN (ANALYZE, BUFFERS)")):
        row = c.item(name)
        if not row or row["status"] not in ("archived", "review"):
            reason = (row["error"] if row else "") or tail(out, 300)
            raise Fail(f"{name} 没有入库，状态是 {row['status'] if row else '没有记录'}：{reason}",
                       "运行 kb doctor --external 看模型能不能连上、返回的格式对不对")
        text = (c.lib / row["doc_path"]).read_text(encoding="utf-8")
        if must not in text:
            raise Fail(f"{name} 经模型清洗后代码块变了或者丢了", "把这一步的报告发给开发者")
        head = text.split("---", 2)[1] if text.startswith("---") else ""
        tags = re.search(r"(?m)^tags:\s*(.+)$", head)
        c.ids[key] = row["id"]
        why = f"（{tail(str(row['reasons'] or ''), 80)}）" if row["status"] == "review" else ""
        done.append(f"{name} → {'已入库' if row['status'] == 'archived' else '待确认' + why}，分类 {row['category'] or '无'}，标签 {tags.group(1).strip() if tags else '无'}")
    return Result(PASS, f"模型清洗、分类、打标签用了 {took:.0f} 秒。" + "；".join(done))


def step_sensitive(c: Ctx) -> Result:
    src = c.lib / "inbox" / "accept-secret.md"
    src.write_text(SECRET_MD, encoding="utf-8")
    before = len(c.fake.requests) if c.fake else 0
    c.kb("add", str(src), *([] if c.llm else ["--no-llm", "--category", "dev"]), timeout=300)
    row = c.item("accept-secret.md")
    if not row:
        raise Fail("带密码的样本没有留下任何记录")
    if row["status"] != "blocked_sensitive":
        raise Fail(f"带数据库密码的样本没有被拦下，状态是 {row['status']}",
                   "看 kb.toml 的 [privacy]：scan 要是 true；显式写了 scan_rules 的要包含 conn_string")
    if c.fake and any(SECRET in str(r.get("text")) for r in c.fake.requests[before:]):
        raise Fail("被拦下的内容还是发给了模型")
    return Result(PASS, "带数据库密码的样本被拦下" + ("，没有发给模型" if c.fake else "（是否发给了模型，用真实模型时这里看不到，靠“拦下”这个状态推断）"))


def local_server(handler: type) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def step_memo_link(c: Ctx) -> Result:
    class Page(BaseHTTPRequestHandler):                 # 要收藏的“网址”就在本机，不往外面发请求
        def log_message(self, *a: Any) -> None:
            pass

        def do_GET(self) -> None:
            body = "<html><head><meta charset='utf-8'><title>验收用的示例页面</title></head><body>pkbs</body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    c.ok("memo", MEMO)
    srv = local_server(Page)
    try:
        c.ok("link", f"http://127.0.0.1:{srv.server_address[1]}/pkbs-accept 验收 示例网址", "--topic", "验收")
    finally:
        srv.shutdown()
        srv.server_close()
    out = c.ok("recent")
    if "机柜钥匙" not in out:
        raise Fail("kb recent 里看不到刚存的备忘：" + tail(out, 200))
    links = c.ok("links", "验收", "--json")
    if "pkbs-accept" not in links:
        raise Fail("kb links 里找不到刚存的网址：" + tail(links, 200))
    row = json.loads(links)["items"][0]
    if "示例网址" not in row["tags"]:
        raise Fail(f"网址后面的词没有认成标签：标签是 {row['tags']}")
    title = "，标题取到了" if "验收用的示例页面" in row["title"] else "，标题没有取到（不要紧）"
    return Result(PASS, "备忘和网址都存下了，kb recent、kb links 里看得到；网址后面的词认成了标签" + title)


def step_sync(c: Ctx) -> Result:
    if not c.qmd_ready:
        raise Skip("没有 qmd 或没有建项目内的索引。安装：npm install -g @tobilu/qmd")
    t0 = time.time()
    p = c.kb("sync", timeout=1800)
    cards = list((c.lib / "rag_ready_mds").rglob("*.md"))
    if not cards:
        raise Fail("kb sync 之后没有生成流程卡：" + tail(p.stdout + p.stderr))
    if p.returncode != 0:
        raise Fail(f"kb sync 退出码 {p.returncode}：{tail(p.stdout + p.stderr)}",
                   "多半是向量模型没下载下来（第一次要下约 640 MB）。关键词检索不受影响；语义检索要等它下完")
    return Result(PASS, f"生成了 {len(cards)} 张流程卡，索引更新完成，用了 {time.time() - t0:.0f} 秒")


def _find(c: Ctx, query: str, *more: str) -> list[dict]:
    out = c.ok("find", query, "--json", *more, timeout=600)
    data = json.loads(out[out.index("{"):] if "{" in out and out.lstrip()[:1] != "[" else out)
    return data.get("results", data) if isinstance(data, dict) else data


def step_find(c: Ctx) -> Result:
    if not c.qmd_ready:
        raise Skip("没有索引（上一步跳过了）")
    if not list((c.lib / "rag_ready_mds").rglob("*.md")):
        raise Skip("没有流程卡（kb sync 没成功）")
    want = [c.ids["plain"][:6]]
    hits = _find(c, "nginx 反向代理")
    ids = [str(h.get("id") or h.get("ref") or "") for h in hits]
    mine = [n for n, i in enumerate(ids, 1) if i[:6] in want]
    if not mine:
        raise Fail(f"查“nginx 反向代理”没有找到刚入库的那篇。返回了 {len(hits)} 条：{[h.get('title') for h in hits][:5]}",
                   "运行 kb doctor 看 QMD 集合指向的目录对不对")
    return Result(PASS, f"查“nginx 反向代理”，第 {mine[0]} 条就是刚入库的那篇")


def step_find_deep(c: Ctx) -> Result:
    if not c.qmd_ready or not list((c.lib / "rag_ready_mds").rglob("*.md")):
        raise Skip("没有索引")
    if c.args.no_deep:
        raise Skip("--no-deep")
    try:
        hits = _find(c, "怎样让家里别的设备用加密连接访问只监听本机的服务", "--deep")
    except Fail as e:
        raise Fail("语义检索没有跑成：" + str(e), "多半是向量模型或重排模型没下载下来；关键词检索不受影响") from None
    except subprocess.TimeoutExpired:
        raise Fail("语义检索 10 分钟没有返回", "第一次要下载模型；下完再跑一遍。没有显卡的机器可以把 [qmd] rerank 设成 false") from None
    if not hits:
        raise Fail("语义检索没有返回任何结果", "看 kb sync 的输出里向量有没有生成")
    top = "第一条就是讲 nginx 反向代理的那篇" if str(hits[0].get("id") or "")[:6] == c.ids["plain"][:6] else f"第一条是《{hits[0].get('title')}》（不是预想的那篇，库太小时排序说明不了什么）"
    return Result(PASS, f"用一句没有出现原文关键词的话去查，返回 {len(hits)} 条，{top}")


def step_browse(c: Ctx) -> Result:
    ref = c.ids["plain"]                       # 一定是已入库的那篇（经模型的那篇可能在待确认里）
    rel = json.loads(c.ok("related", ref[:10], "--json"))
    rev = json.loads(c.ok("review", "--json"))
    c.ok("repos", "--json")
    c.ok("tags")
    if not isinstance(rev, dict) or "added" not in rev:
        raise Fail("kb review --json 的结构不对：" + tail(json.dumps(rev, ensure_ascii=False), 200))
    n = len(rel.get("items", rel) if isinstance(rel, dict) else rel)
    return Result(PASS, f"相关（{n} 篇）、回顾、排行、标签四个命令都能跑")


def step_serve(c: Ctx) -> Result:
    port = free_port()
    log = open(c.work / "serve.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "kb", "serve", "--port", str(port)], cwd=c.lib, env={**c.env, "PWD": str(c.lib)},
                            stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"

    def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, Any]:
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise Fail("kb serve 启动后就退出了：" + tail((c.work / "serve.log").read_text(encoding="utf-8", errors="replace")))
            try:
                if call("GET", "/v1/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise Fail("kb serve 20 秒内没有起来：" + tail((c.work / "serve.log").read_text(encoding="utf-8", errors="replace")))
        if call("GET", "/v1/me")[0] != 401:
            raise Fail("不带令牌也能访问 /v1/me")
        code, me = call("GET", "/v1/me", token=c.token)
        if code != 200 or not isinstance(me, dict) or me.get("scope") != "admin":
            raise Fail(f"带管理令牌访问 /v1/me 返回 {code}")
        code, page = call("GET", "/")
        if code != 200 or 'id="app"' not in str(page):
            raise Fail(f"网页首页返回 {code}，或者不是知识库的页面")
        code, added = call("POST", "/v1/add", {"memo": "验收：经 HTTP 存的一条备忘"}, c.token)
        if code != 200:
            raise Fail(f"POST /v1/add 返回 {code}：{tail(str(added), 200)}")
        code, recent = call("GET", "/v1/recent?n=20", token=c.token)
        if code != 200 or "经 HTTP 存的一条备忘" not in json.dumps(recent, ensure_ascii=False):
            raise Fail("经 HTTP 存的备忘在 /v1/recent 里看不到")
        found = ""
        if c.qmd_ready and list((c.lib / "rag_ready_mds").rglob("*.md")):
            code, res = call("POST", "/v1/find", {"query": "nginx 反向代理"}, c.token)
            if code != 200:
                raise Fail(f"POST /v1/find 返回 {code}：{tail(str(res), 200)}")
            found = f"，经 HTTP 查找返回 {len(res.get('results', []))} 条"
        return Result(PASS, f"服务能起来；不带令牌被拒绝；网页首页、添加、最近列表都正常{found}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def step_backup(c: Ctx) -> Result:
    out_dir = c.work / "backups"
    c.ok("backup", "--out", str(out_dir), timeout=600)
    packs = sorted(out_dir.glob("*"))
    if not packs:
        raise Fail("kb backup 没有生成备份包")
    c.ok("backup", "--verify", str(packs[-1]), timeout=600)
    dest = c.work / "restored"
    c.ok("restore", str(packs[-1]), str(dest), timeout=900)
    back = len(list((dest / "raw_mds").rglob("*.md")))
    here = len(list((c.lib / "raw_mds").rglob("*.md")))
    if back != here:
        raise Fail(f"恢复出来 {back} 篇，原来是 {here} 篇")
    return Result(PASS, f"备份、验证、恢复到另一个目录都成功，{back} 篇文档都在（{packs[-1].stat().st_size // 1024} KB）")


def step_remind(c: Ctx) -> Result:
    got: list[bytes] = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a: Any) -> None:
            pass

        def do_POST(self) -> None:
            got.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

    srv = local_server(H)
    from kb import remind
    from kb.config import Config
    try:
        cfg = Config(c.lib / "kb.toml")
        out = c.ok("remind", "明天 9 点 验收脚本的测试提醒")
        if "验收脚本的测试提醒" not in c.ok("remind"):
            raise Fail("kb remind 列表里没有刚建的提醒：" + tail(out, 200))
        cfg["remind"]["webhook"], cfg["remind"]["webhook_env"] = f"http://127.0.0.1:{srv.server_address[1]}/hook", ""
        remind.push(cfg, "pkbs 验收：本机接收端")
        if not got or "本机接收端" not in got[0].decode("utf-8", "replace"):
            raise Fail("推送发出去了，本机的接收端没有收到内容")
    finally:
        srv.shutdown()
        srv.server_close()
    real = c.remind.get("webhook") or (os.environ.get(c.remind.get("webhook_env") or "", "") if c.remind.get("webhook_env") else "")
    if not real:
        return Result(PASS, "提醒能建、能列出；推送对本机的接收端发成功了。没有配置真实的推送地址，那一段没有试")
    c.secrets.append(real)
    cfg["remind"].update({k: v for k, v in c.remind.items() if k in ("content", "title")})
    cfg["remind"]["webhook"], cfg["remind"]["webhook_env"] = real, ""
    try:
        remind.push(cfg, "pkbs 验收脚本的测试推送，可以忽略")
    except Exception as e:
        raise Fail(f"真实推送地址（{host_of(real)}）没有发成功：{type(e).__name__}: {str(e).replace(real, '<推送地址>')}",
                   "核对 kb.toml 的 [remind] webhook；地址里带密钥的检查环境变量有没有设") from None
    return Result(PASS, f"提醒能建、能列出；真实推送地址（{host_of(real)}）返回成功。**请看一眼手机或群里有没有收到“pkbs 验收脚本的测试推送”**")


def step_doctor(c: Ctx) -> Result:
    p = c.kb("doctor", *(["--external"] if c.llm and not c.fake else ["--quick"]), timeout=600)
    text = p.stdout + p.stderr
    bad = [ln.strip() for ln in text.splitlines() if re.search(r"\[(?:失败|错误)\]", ln)]
    # 临时库里本来就会有的两条：模板带一个“仅本地”的分类而这里没有本地模型；没建索引时 QMD 里没有集合
    known = [ln for ln in bad if "没有配置本地模型" in ln or (not c.qmd_ready and "qmd" in ln.lower())]
    real = [ln for ln in bad if ln not in known]
    if "Traceback (most recent call last)" in text:
        raise Fail("kb doctor 自己出错了：" + tail(text), "把报告发给开发者")
    if real or (p.returncode != 0 and not bad):
        raise Fail("kb doctor 报了问题：" + ("；".join(real[:5]) or tail(text)), "逐条看 kb doctor 的输出")
    return Result(PASS, "kb doctor 没有报别的问题" + (f"（临时库里预料之中的 {len(known)} 条不算：没有本地模型、没有索引这类）" if known else ""))


STEPS: list[tuple[str, str, Callable[[Ctx], Result]]] = [
    ("env", "环境", step_env),
    ("init", "新建知识库", step_init),
    ("add_plain", "入库（不调用模型）", step_add_plain),
    ("add_model", "入库（模型清洗、分类、打标签）", step_add_model),
    ("sensitive", "敏感内容被拦下", step_sensitive),
    ("memo_link", "备忘和网址", step_memo_link),
    ("sync", "流程卡和索引", step_sync),
    ("find", "关键词查找", step_find),
    ("find_deep", "语义检索", step_find_deep),
    ("browse", "相关、回顾、排行、标签", step_browse),
    ("serve", "服务和网页", step_serve),
    ("backup", "备份、验证、恢复", step_backup),
    ("remind", "提醒和推送", step_remind),
    ("doctor", "体检", step_doctor),
]
NEEDS_INIT = {"add_plain", "add_model", "sensitive", "memo_link", "sync", "find", "find_deep", "browse", "serve", "backup", "remind", "doctor"}
NEEDS_DOC = {"find", "find_deep", "browse"}       # 要有 add_plain 入库的那篇


def scrub(text: str, secrets: list[str]) -> str:
    """报告里不留密钥、令牌，接口地址只留主机名。"""
    for s in sorted({s for s in secrets if s and len(s) >= 6}, key=len, reverse=True):
        text = text.replace(s, "<已隐去>")
    text = re.sub(r"\b(sk-|ghp_|Bearer\s+)[A-Za-z0-9_\-]{8,}", r"\1<已隐去>", text)
    return re.sub(r"https?://([^\s/:@]+:[^\s/@]+@)", "https://<已隐去>@", text)


def report(c: Ctx, rows: list[tuple[str, str, Result, float]], total: float) -> str:
    import kb
    n = {s: sum(1 for *_, r, _t in rows if r.status == s) for s in (PASS, FAIL, SKIP)}
    model = "没有用模型" if not c.llm else ("假模型（开发时用）" if c.fake else f"{c.llm.get('model')} @ {host_of(c.llm.get('base_url', ''))}")
    out = ["# pkbs 验收报告", "",
           f"- 时间：{time.strftime('%Y-%m-%d %H:%M')}，用了 {total:.0f} 秒",
           f"- 版本：pkbs {kb.__version__}，Python {sys.version.split()[0]}，{sys.platform}",
           f"- 模型：{model}",
           f"- qmd：{'有，索引建在临时目录里' if c.qmd_ready else '没有用'}",
           f"- 结果：**{n[PASS]} 项通过，{n[FAIL]} 项失败，{n[SKIP]} 项跳过**",
           "", "| 步骤 | 结果 | 用时 | 说明 |", "|---|---|---|---|"]
    for _key, title, r, took in rows:
        detail = r.detail.replace("|", "\\|").replace("\n", " ")
        out.append(f"| {title} | {'**失败**' if r.status == FAIL else r.status} | {took:.1f} 秒 | {detail} |")
    todo = [(title, r) for _k, title, r, _t in rows if r.status == FAIL and r.hint]
    if todo:
        out += ["", "## 失败的怎么查", ""] + [f"- **{title}**：{r.hint}" for title, r in todo]
    skipped = [(title, r) for _k, title, r, _t in rows if r.status == SKIP]
    if skipped:
        out += ["", "## 跳过的", "", "跳过不算失败，只是这次没有试到："] + [f"- {title}：{r.detail}" for title, r in skipped]
    out += ["", "## 这份报告里没有什么", "",
            "没有密钥、令牌和完整的接口地址；没有你知识库里的任何内容（用的是脚本自带的样本，临时目录跑完就删了）。可以直接发给开发者。", ""]
    return scrub("\n".join(out), c.secrets)


def load_user_config(c: Ctx) -> None:
    a = c.args
    if a.fake_model:
        sys.path.insert(0, str(ROOT))
        from tests.support import MockLLM          # 只有源码目录里有；开发和自动测试用
        c.fake = MockLLM()
        os.environ[FAKE_KEY_ENV] = c.env[FAKE_KEY_ENV] = "fake"
        c.llm = {"base_url": c.fake.url, "model": "mock", "api_key_env": FAKE_KEY_ENV, "vision_model": ""}
        return
    data: dict[str, Any] = {}
    if a.config:
        with open(Path(a.config).expanduser(), "rb") as f:
            data = tomllib.load(f)
    ext = dict((data.get("llm") or {}).get("external") or {})
    if a.base_url:
        ext.update({"base_url": a.base_url, "model": a.model or ext.get("model") or "", "api_key_env": a.key_env or ext.get("api_key_env") or ""})
    if ext.get("base_url") and ext.get("model"):
        c.llm = {k: ext.get(k) or "" for k in ("base_url", "model", "api_key_env", "vision_model")}
        key = os.environ.get(c.llm["api_key_env"] or "", "")
        if key:
            c.secrets.append(key)
    c.remind = dict(data.get("remind") or {})


def run(args: argparse.Namespace, say: Callable[[str], None] | None = None) -> tuple[str, list[tuple[str, str, Result, float]]]:
    say = say or print
    work = Path(tempfile.mkdtemp(prefix="pkbs-accept-"))
    c = Ctx(args, work)
    rows: list[tuple[str, str, Result, float]] = []
    t_all = time.time()
    try:
        load_user_config(c)
        only = set(filter(None, (args.only or "").split(",")))
        inited = False
        for key, title, fn in STEPS:
            if only and key not in only and key not in ("env", "init"):
                continue
            t0 = time.time()
            try:
                if key in NEEDS_INIT and not inited:
                    raise Skip("知识库没有建起来")
                if key in NEEDS_DOC and not c.ids.get("plain"):
                    raise Skip("前面没有成功入库任何一篇")
                r = fn(c)
            except Skip as e:
                r = Result(SKIP, str(e))
            except Fail as e:
                r = Result(FAIL, str(e), e.hint)
            except subprocess.TimeoutExpired as e:
                r = Result(FAIL, f"超时（{e.timeout:.0f} 秒）", "机器慢或在下载模型时会这样，过一会儿再跑一遍")
            except Exception as e:                      # 一步出了意外不耽误后面的
                r = Result(FAIL, f"{type(e).__name__}: {e}", "这是脚本没有料到的错误，把报告发给开发者")
            if key == "init" and r.status == PASS:
                inited = True
            rows.append((key, title, r, time.time() - t0))
            say(f"[{r.status}] {title}" + (f"：{scrub(r.detail, c.secrets)}" if r.status != PASS else ""))
        return report(c, rows, time.time() - t_all), rows
    finally:
        if c.fake:
            c.fake.close()
        if args.keep:
            say(f"临时目录留着：{work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="装好之后跑一遍验收，出一份报告。不碰你的知识库。")
    p.add_argument("--config", help="你的 kb.toml：只读其中的 [llm.external] 和 [remind]，用来试真实的模型和推送")
    p.add_argument("--base-url", help="不用 --config 时直接给模型接口地址（OpenAI 兼容）")
    p.add_argument("--model", help="模型名")
    p.add_argument("--key-env", help="放密钥的环境变量名")
    p.add_argument("--out", help="报告另存到这个文件（默认只打印）")
    p.add_argument("--only", help="只跑这几步，逗号分隔：" + "、".join(k for k, *_ in STEPS))
    p.add_argument("--no-qmd", action="store_true", help="不建索引，跳过检索")
    p.add_argument("--no-deep", action="store_true", help="跳过语义检索（第一次要下载约 640 MB 的模型）")
    p.add_argument("--keep", action="store_true", help="跑完不删临时目录")
    p.add_argument("--fake-model", action="store_true", help=argparse.SUPPRESS)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    text, rows = run(args)
    print("\n" + text)
    if args.out:
        Path(args.out).expanduser().write_text(text, encoding="utf-8")
        print(f"报告已存到 {args.out}")
    return 1 if any(r.status == FAIL for *_, r, _t in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
