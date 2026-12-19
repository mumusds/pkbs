"""kb doctor：检查这台机器的配置能不能把入库和检索跑通，重点是本地模型。

本地模型的检查按实际用法来做，而不是只看“接口通不通”：
  1. 地址在不在自己的机器或内网里（私密内容不能发到别处）
  2. 接口能连上，模型已经下载
  3. 用真实的入库提示词和分类表做一次分类，输出必须是合法 JSON、字段齐全、分类在表内
  4. 送入一篇达到分段上限的长文，开头和结尾各藏一个暗号，两个都要答对（查上下文有没有被截断）
  5. 配了 vision_model 时，生成一张带字的图片让它转写
  6. 给出速度，并估算处理一篇文档要多久
"""
from __future__ import annotations

import json
import re
import shlex
import shutil
import time
import urllib.error
from pathlib import Path
from typing import Any

from .config import Config, as_int, pip_hint
from .llm import LLM, host_is_own, key_missing
from .pipeline import ANALYZE_SYSTEM, VERSION_NAME, block_listing, split_blocks

SAMPLE_TECH = """# Redis 开启 AOF 持久化后重启变慢的处理

生产环境的 Redis 6.2 在开启 appendonly yes 之后，重启一次要十几分钟。

## 原因

AOF 文件长期没有重写，体积达到 40 GB，重启时要逐条回放。

## 处理步骤

1. 执行 `redis-cli BGREWRITEAOF` 手动触发一次重写。
2. 在 redis.conf 里设置 `auto-aof-rewrite-percentage 100` 和 `auto-aof-rewrite-min-size 64mb`。
3. 打开 `aof-use-rdb-preamble yes`，让重写后的文件前半段使用 RDB 格式。

点击关注我们的公众号，获取更多运维干货！转发本文可领取资料包。

## 验证

重写后 AOF 文件降到 3 GB，重启时间缩短到 40 秒。
"""

SAMPLE_PRIVATE = """# 2025 年度个人所得税汇算记录

本人工资薪金收入合计 286,400 元，已预缴税额 21,350 元。
专项附加扣除：住房贷款利息 12,000 元，子女教育 24,000 元，赡养老人 18,000 元。
汇算结果应退税额 1,860 元，退税银行卡尾号 4417，于 3 月 12 日到账。
家庭成员身份证件与房贷合同编号见附件。
"""

FILLER = ("这一段是用来占位的普通说明文字，内容本身没有意义，只是为了让输入达到预定的长度。"
          "系统在检查模型能否完整读到一篇长文档的开头和结尾。\n\n")


class Report:
    def __init__(self) -> None:
        self.fail = self.warn = 0

    def ok(self, msg: str) -> None:
        print(f"  [通过] {msg}")

    def info(self, msg: str) -> None:
        print(f"  [说明] {msg}")

    def bad(self, msg: str, fix: str = "") -> None:
        self.fail += 1
        print(f"  [失败] {msg}" + (f"\n         处理：{fix}" if fix else ""))

    def warning(self, msg: str, fix: str = "") -> None:
        self.warn += 1
        print(f"  [注意] {msg}" + (f"\n         建议：{fix}" if fix else ""))


def _analyze_prompt(cfg: Config, text: str, limit: int) -> str:
    cats = "\n".join(f"- {name}：{c.get('description', '')}" for name, c in cfg.categories.items())
    return (f"【分类表】\n{cats}\n\n【来源】doctor-sample.md\n【转换器给出的标题】（无）\n\n【正文段落】\n"
            f"{block_listing(split_blocks(text), limit)}")


def _speed(llm: LLM) -> float:
    u = llm.last_usage
    if u.get("eval_count") and u.get("eval_duration"):
        return u["eval_count"] / (u["eval_duration"] / 1e9)
    return 0.0


QUEUE_STUCK_MINUTES = 15


def check_model(cfg: Config, which: str, rep: Report, deep: bool = True) -> None:
    c = cfg.llm(which)
    label = "本地模型" if which == "local" else "外部模型"
    print(f"\n{label} [llm.{which}]")
    if not c:
        if which == "local":
            if cfg.has_local_only():
                rep.bad(cfg.no_local_model_warning(),
                        "在中心机上安装 Ollama 并填写 [llm.local]（见 README 的“本地模型”一节）")
            else:
                rep.info("没有配置，也没有“仅本地”分类：不需要。")
        else:
            rep.warning("没有配置外部模型：所有内容都由本地模型处理。")
        return
    if which == "local" and not c.get("allow_public") and not host_is_own(c["base_url"]):
        rep.bad(f"地址 {c['base_url']} 不在本机或内网里，私密内容不会发给它。",
                "改成本机、内网或 Tailscale 地址；确实是自己的机器时加 allow_public = true")
        return
    if key_missing(c):
        env = c.get("api_key_env") or ""
        rep.bad(f"没有密钥：{'环境变量 ' + env + ' 是空的' if env else '没有写 api_key_env'}。入库时不会向这个接口发任何东西，会直接失败。",
                f"在启动 kb 的环境里设好 {env or '密钥的环境变量'}（见 docs/DEPLOY.md 2.3）")
        return
    try:
        llm = LLM(c, which, retries=1)
    except RuntimeError as e:
        rep.bad(str(e))
        return
    print(f"  接口 {llm.api} · {llm.base_url} · 模型 {llm.model}"
          + (f" · 识图 {llm.vision_model}" if llm.vision_model else "")
          + (f" · 上下文 {llm.num_ctx} · 分段上限 {llm.max_input_chars} 字" if which == "local" else ""))
    if which == "local" and llm.api == "openai" and ":11434" in llm.base_url:
        rep.warning("这个地址看起来是 Ollama，但 api 写的是 openai。Ollama 的 OpenAI 兼容接口不能按请求设置上下文长度，"
                    "默认只有 4096 个词元，长文档会被截断。", '在 [llm.local] 里写 api = "ollama"')

    # 连通性与模型是否已下载
    try:
        if llm.api == "ollama":
            ver = llm._request("/api/version", timeout=10).get("version", "?")
            names = {m.get("name", "") for m in llm._request("/api/tags", timeout=10).get("models", [])}
            names |= {n.removesuffix(":latest") for n in names}
            rep.ok(f"Ollama {ver} 已连接")
            for m in dict.fromkeys(x for x in (llm.model, llm.vision_model) if x):
                if m in names:
                    rep.ok(f"模型 {m} 已下载")
                else:
                    rep.bad(f"模型 {m} 还没有下载", f"在运行 Ollama 的机器上执行 ollama pull {m}")
                    return
        else:
            llm._request("/models", timeout=15)
            rep.ok("接口已连接")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            rep.bad(f"接口拒绝了密钥（HTTP {e.code}）", "检查 api_key_env 指向的环境变量")
            return
        rep.info(f"接口没有模型列表（HTTP {e.code}），直接做调用测试。")
    except Exception as e:
        fix = ("确认 Ollama 在运行（ollama serve 或系统服务）；模型在另一台机器上时，那台机器要把 OLLAMA_HOST "
               "设成它的内网或 Tailscale 地址") if which == "local" else "检查 base_url 和网络"
        rep.bad(f"连不上 {llm.base_url}：{getattr(e, 'reason', e)}", fix)
        return
    if not deep:
        return

    # 分类测试：真实提示词 + 真实分类表
    limit = llm.max_input_chars or cfg["pipeline"]["analyze_chars"]
    t0 = time.monotonic()
    try:
        a = llm.chat_json(ANALYZE_SYSTEM, _analyze_prompt(cfg, SAMPLE_TECH, limit))
    except RuntimeError as e:
        rep.bad(f"分类测试没有通过：{e}",
                "模型太小或接口不支持 JSON 输出时会这样；换成推荐的模型再试" if which == "local" else "")
        return
    cold = time.monotonic() - t0
    missing = [k for k in ("title", "category", "confidence", "summary", "quality") if k not in a]
    if missing:
        rep.bad(f"分类结果缺少字段：{'、'.join(missing)}", "模型没有按要求输出；换成更大的模型")
    elif a["category"] not in cfg.categories:
        rep.bad(f"模型给出的分类 {a['category']!r} 不在分类表里", "模型没有遵守分类表；换成更大的模型")
    else:
        rep.ok(f"分类测试：{a['category']}（把握 {a.get('confidence')}）· 标题“{str(a.get('title'))[:30]}”· 用时 {cold:.0f} 秒（含加载模型）")
        blocks = split_blocks(SAMPLE_TECH)
        ad = next((i for i, b in enumerate(blocks) if "公众号" in b), -1)
        if ad in (a.get("drop_blocks") or []):
            rep.ok("清洗测试：识别出了样例里的推广段落")
        else:
            rep.warning("清洗测试：没有识别出样例里的推广段落。入库的文档会多保留一些无关内容，不影响安全。")
    if which == "local" and cfg.has_local_only():
        try:
            p = llm.chat_json(ANALYZE_SYSTEM, _analyze_prompt(cfg, SAMPLE_PRIVATE, limit))
            if cfg.local_only(p.get("category")):
                rep.ok(f"私密识别：个税记录样例被分到“仅本地”分类 {p['category']}")
            else:
                rep.warning(f"私密识别：个税记录样例被分到了 {p.get('category')!r}，不是“仅本地”分类。这样的文档后续会交给外部模型。",
                            "把“仅本地”分类的 description 写得更具体；重要的私密文件入库时加 --private 或用 [privacy] rules 按路径指定")
        except RuntimeError as e:
            rep.warning(f"私密识别测试失败：{e}")

    # 上下文测试：只对本地模型做（外部接口的上下文都远大于分段上限，且长输入要花钱）
    if which == "local":
        n = max(2000, limit)
        body = ("开头暗号是：青松4821。\n\n" + FILLER * (n // len(FILLER)))[: n - 20] + "\n\n结尾暗号是：白鹭9357。"
        t0 = time.monotonic()
        try:
            r = llm.chat_json('你会收到一篇长文档。文档开头有一个“开头暗号”，结尾有一个“结尾暗号”。'
                              '只输出 JSON：{"first": "开头暗号", "last": "结尾暗号"}。找不到的写空字符串。', body, 100)
            took = time.monotonic() - t0
            got1, got2 = "4821" in str(r.get("first")), "9357" in str(r.get("last"))
            used = llm.last_usage.get("prompt_eval_count") or llm.last_usage.get("prompt_tokens")
            if got1 and got2:
                rep.ok(f"上下文测试：{n} 字的长文开头和结尾都读到了" + (f"（{used} 个词元）" if used else "")
                       + f"· 用时 {took:.0f} 秒")
                if took > 240:
                    rep.warning(f"处理一段满长度的输入要 {took:.0f} 秒。能用，但批量入库私密文档会很慢。",
                                "换小一档的模型，或把 max_input_chars 调到 6000")
            else:
                lost = "开头" if not got1 else "结尾"
                rep.bad(f"上下文测试：长文的{lost}没有读到，输入被截断了。",
                        'Ollama 用 api = "ollama" 并把 num_ctx 设为 16384；其他服务在启动参数里把上下文调到 16384 以上，'
                        "或把 max_input_chars 调小")
        except RuntimeError as e:
            rep.bad(f"上下文测试失败：{e}")
        sp = _speed(llm)
        if sp:
            (rep.ok if sp >= 8 else rep.warning)(f"生成速度约 {sp:.0f} 词元/秒" + ("" if sp >= 8 else "：偏慢，模型可能跑在 CPU 上"))
        if llm.api == "ollama":
            try:
                for m in llm._request("/api/ps", timeout=10).get("models", []):
                    size, vram = m.get("size") or 0, m.get("size_vram") or 0
                    where = "全部在显卡上" if size and vram >= size else (f"{vram * 100 // size}% 在显卡上" if size and vram else "在 CPU 上")
                    rep.info(f"{m.get('name')} 占用 {size / 2**30:.1f} GB，{where}")
            except Exception:
                pass

    # 识图测试
    if llm.vision_model:
        img = _test_image()
        if img is None:
            rep.info("识图测试跳过：没有安装 pymupdf，生成不了测试图片。")
        else:
            from .convert import VISION_PROMPT
            try:
                out = llm.transcribe_image(img, "image/png", VISION_PROMPT, 300)
                if "7421" in out and "REDIS" in out.upper():
                    rep.ok(f"识图测试：{llm.vision_model} 读出了测试图片里的文字")
                else:
                    rep.bad(f"识图测试：没有读出测试图片里的文字（返回：{out[:60]!r}）",
                            "确认 vision_model 是支持图片的模型")
            except RuntimeError as e:
                rep.bad(f"识图测试失败：{e}", "确认 vision_model 是支持图片的模型")
    elif which == "local":
        rep.info("没有配置 vision_model：私密的图片和扫描件无法处理，会停在“私密未处理”。")


def _test_image() -> bytes | None:
    try:
        import pymupdf
    except ImportError:
        return None
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=160)
    page.insert_text((30, 60), "KB VISION TEST 7421", fontsize=24)
    page.insert_text((30, 110), "redis-cli BGREWRITEAOF", fontsize=18, fontname="cour")
    return page.get_pixmap(dpi=110).tobytes("png")


def check_library(cfg: Config, rep: Report) -> None:
    """目录、状态库、QMD 集合、索引是否跟得上、待处理的数量、令牌。"""
    import os
    import re
    import subprocess
    import time
    from pathlib import Path
    from .search import qmd_env
    from .store import Store

    print("\n知识库")
    from . import sensitive
    explicit = cfg["privacy"].get("scan_rules") or []
    missing = [n for n in ("conn_string", "credential") if explicit and n not in explicit]
    if missing and cfg["privacy"].get("scan", True):
        rep.info("敏感信息检查：kb.toml 的 scan_rules 里没有 " + "、".join(f"{n}（{sensitive.LABELS[n]}）" for n in missing)
                 + "，这两类是 0.6 新增的。要查它们就加进 scan_rules，或删掉这一行用默认值。")
    from . import trash
    held, bad = trash.stats(cfg, private=True), trash.broken(cfg)
    if not trash.keep_days(cfg):
        rep.info("回收站已关闭（[trash] keep_days = 0）：删除的内容会直接删掉。")
    elif held["count"]:
        rep.info(f"回收站：{held['count']} 篇，占 {held['bytes'] / 1024 / 1024:.1f} MB，各留 {trash.keep_days(cfg)} 天。"
                 "查看和找回：kb trash；里面是明文文档，要立刻抹掉的用 kb trash purge <ID>。")
    if bad:
        rep.warning("回收站里有 " + str(len(bad)) + " 个目录读不了（info.json 坏了或被改过）：" + "、".join(bad[:8]),
                    f"确认不要了就删掉：kb trash purge <ID>（目录在 {trash.base(cfg)}）")
    missing = [k for k in ("library", "ready", "ready_private", "review", "sources") if not cfg.path(k).is_dir()]
    if missing:
        rep.warning("这些目录还不存在：" + "、".join(cfg["paths"][k] for k in missing) + "（第一次入库时会自动创建）",
                    "运行 kb init 一次建好目录和索引")
    state_dir = cfg.path("state").parent
    if state_dir.exists() and not os.access(state_dir, os.W_OK):
        rep.bad(f"状态目录 {state_dir} 不可写", "检查目录的属主和权限")
        return
    tool = cfg.root / "tools" / "enrich_md_for_rag.py"
    if not tool.is_file() and not (Path(__file__).resolve().parent / "templates" / "tools" / "enrich_md_for_rag.py").is_file():
        rep.bad("找不到生成流程卡的脚本 tools/enrich_md_for_rag.py，kb sync 无法运行", "kb 的安装不完整：重新安装一次（升级时用的那条 pip 命令）")

    if shutil.which("qmd"):
        try:
            p = subprocess.run(["qmd", "collection", "list"], cwd=cfg.root, env=qmd_env(cfg.root),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            have = set(re.findall(r"(?m)^(\S+) \(qmd://", p.stdout))
            where = "知识库目录里的 .qmd" if (cfg.root / ".qmd").is_dir() else "全局索引（这台机器上所有项目共用）"
            want = [cfg["qmd"]["collection"]] + ([cfg["qmd"]["private_collection"]] if cfg.has_local_only() else [])
            lack = [c for c in want if c not in have]
            if lack:
                rep.bad(f"QMD 里没有集合 {'、'.join(lack)}（当前使用{where}）", "运行 kb init 建立集合")
            else:
                rep.ok(f"QMD 集合 {'、'.join(want)} 已建立，使用{where}")
        except (subprocess.TimeoutExpired, OSError) as e:
            rep.warning(f"无法查询 QMD 的集合：{e}")

    store = Store(cfg.path("state"))
    counts = store.counts()
    from .store import status_label                            # 各处用同一套状态叫法（T85）
    rep.ok("入库状态：" + (" · ".join(f"{status_label(k)} {v}" for k, v in sorted(counts.items())) or "还没有文档"))
    lib = [f for f in cfg.path("library").rglob("*.md")] if cfg.path("library").is_dir() else []
    if lib:
        from . import tags as tagmod
        chk = tagmod.last_check(store)
        if chk and chk.get("duplicates"):
            rep.info(f"标签：上次体检有 {chk['duplicates']} 组疑似重复。运行 kb tags check 查看，kb tags merge 合并。")
        if not chk or time.time() - float(chk.get("at") or 0) > 35 * 86400:
            rep.info("标签体检" + ("超过 35 天没跑了" if chk else "还没跑过") + "：运行 kb tags check 看看有没有重复的标签。")
    ready = sum(1 for k in ("ready", "ready_private") if cfg.path(k).is_dir() for _ in cfg.path(k).rglob("*.md"))
    last = store.meta_get("last_sync")
    last_at = json.loads(last)["at"] if last else 0
    stale = [f for f in lib if f.stat().st_mtime > last_at and not _synced(cfg, f, last_at)] if last_at else lib
    if len(lib) > ready or stale:
        n = max(len(lib) - ready, len(stale))
        rep.warning(f"有 {n} 篇文档入库后还没有同步到索引，暂时搜不到", "运行 kb sync；用 kb serve 时会自动同步")
    elif lib:
        rep.ok(f"索引已同步（{len(lib)} 篇；上次同步 {time.strftime('%Y-%m-%d %H:%M', time.localtime(last_at))}）")
    if last and json.loads(last).get("rc"):
        rep.warning("上次 kb sync 有步骤失败", "手动运行 kb sync 查看输出")
    pend = {k: counts.get(k, 0) for k in ("review", "failed", "blocked_private")}
    if any(pend.values()):
        rep.info(f"待处理：待确认 {pend['review']} · 失败 {pend['failed']} · 私密未处理 {pend['blocked_private']}"
                 "（kb status 查看；网页后台的“待处理”里可以直接操作）")
    q = store.queue_counts()
    if q:
        rep.info(f"后台队列里有 {sum(q.values())} 个任务没有做完；kb serve 运行时会继续处理")
        waited = (time.time() - store.queue_oldest()) / 60 if q.get("queued") else 0
        if waited > QUEUE_STUCK_MINUTES:           # 排着却没人做：服务没在跑，或它的后台线程一直出错（T78）
            rep.warning(f"有任务排了 {int(waited)} 分钟还没开始", "看 kb serve 在不在运行、它的日志里有没有“后台线程出错”；重启它会接着做")

    tokens = store.token_list()
    if tokens:
        scopes = [t["scope"] for t in tokens]
        rep.ok(f"访问令牌 {len(tokens)} 个（管理 {scopes.count('admin')} · 读写 {scopes.count('write')} · 只读 {scopes.count('read')}）")
        if cfg["serve"].get("web", True) and "admin" not in scopes:
            rep.info("没有管理权限的令牌，进不了网页后台：kb token add web --scope admin")
    else:
        rep.info("还没有访问令牌。只在本机用命令行时不需要；要用网页、浏览器扩展或其他机器时运行 kb token add")
    from . import backup
    prev, warn_days = backup.last(store), float(cfg["backup"].get("warn_days", 30) or 0)
    if counts.get("archived") and warn_days > 0:
        auto = "" if float(cfg["backup"].get("every_days", 0) or 0) > 0 else "；或在 kb.toml 的 [backup] 里设 every_days，让 kb serve 定期自动备份"
        if not prev:
            rep.warning("还没有做过备份。文档、留存的原件和状态库都只在这一台机器上", "运行 kb backup" + auto)
        else:
            days = (time.time() - float(prev.get("at", 0))) / 86400
            exists = Path(str(prev.get("file") or "")).is_file()
            if days > warn_days:
                rep.warning(f"上次备份是 {days:.0f} 天前", "运行 kb backup" + auto)
            elif not exists:
                rep.warning(f"上次备份的文件已经不在原处（{prev.get('file')}）", "如果不是你移走的，重新运行 kb backup")
            else:
                rep.ok(f"上次备份 {days:.0f} 天前：{prev.get('file')}")
    check_private(cfg, rep, backup.backup_dir(cfg))
    check_push(cfg, rep)
    baks = sorted(cfg.path("state").parent.glob("state.db.bak-v*"))
    if baks:
        rep.info(f"状态库升级时留下的旧库备份：{'、'.join(b.name for b in baks)}（在 {baks[0].parent}，确认一切正常后可以删掉）")
    host = str(cfg["serve"].get("host") or "127.0.0.1")
    if host in ("0.0.0.0", "::"):
        rep.warning("[serve] host 设成了监听所有网卡。如果这台机器有公网地址，服务会直接暴露在明文 HTTP 上。",
                    "改成 Tailscale 地址，或保持 127.0.0.1 并在前面加 HTTPS 反向代理")


def check_private(cfg: Config, rep: Report, backups: Path) -> None:
    """状态目录、备份目录别的用户能不能进（T58，08 第 11.1 节第 19 条）。新建的已经只给自己，旧的只提醒。"""
    from .config import shared_with_others
    from .fix import HINT
    state_dir = cfg.path("state").parent
    before = rep.warn
    if state_dir != cfg.root and shared_with_others(state_dir):
        rep.warning(f"状态目录 {state_dir} 别的用户也能进（里面有令牌的哈希、回收站、上传的文件、查询记录）",
                    f"chmod 700 {shlex.quote(str(state_dir))}")
    if backups.is_dir() and backups != cfg.root and shared_with_others(backups):
        rep.warning(f"备份目录 {backups} 别的用户也能进（备份包里是整个库和状态库）", f"chmod 700 {shlex.quote(str(backups))}")
    if rep.warn > before:                    # T67：目录下面的文件也一起收紧，不用一个个改
        print(f"         {HINT}")


def _plain_ok(host: str) -> bool:
    """明文 http 推送到这些地方不提醒：本机、局域网、Tailscale（它自己加密）。"""
    import ipaddress
    host = host.strip("[]").lower()
    if host == "localhost" or host.endswith((".local", ".lan", ".ts.net")) or "." not in host and ":" not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")


def check_push(cfg: Config, rep: Report) -> None:
    """提醒的推送地址：明文 http 发到外面、全文放在网址里（T58，08 第 11.1 节第 21 条）。"""
    import urllib.parse
    from . import remind
    url = remind.webhook(cfg)
    if not url:
        return
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() == "http" and not _plain_ok(parts.hostname or ""):
        rep.warning(f"提醒的推送地址是明文 http（{parts.hostname}）：提醒的内容在网上明文传", "换成 https 开头的地址")
    if ("{text}" in url or "{title}" in url) and cfg["remind"].get("content") != "hint":
        rep.info("推送地址里带 {text}：提醒的全文放在网址里，推送服务的访问日志里会留着。"
                 '不想这样可以在 [remind] 里设 content = "hint"，只推“你有一条提醒到期了”')


def check_sharing(cfg: Config, rep: Report) -> None:
    """中心机：常驻 QMD 和 Git 镜像发布的状态。"""
    from . import mirror, qmdd
    from .store import Store
    print("\n检索加速与镜像")
    st = qmdd.info(cfg)
    if st:
        rep.ok(f"常驻 QMD 在运行（127.0.0.1:{st['port']}）")
    elif cfg["qmd"].get("daemon", True):
        rep.info("常驻 QMD 没有运行：kb serve 启动时会自动带起；不用 kb serve 时运行 kb daemon start。")
    else:
        rep.info("常驻 QMD 已关闭（[qmd] daemon = false），语义检索每次重新加载模型。")
    want, m = cfg["qmd"].get("rerank", "auto"), qmdd.rerank_measured(cfg)
    limit = float(cfg["qmd"].get("rerank_max_seconds", 2.0))
    if want is True:
        rep.info("语义检索总是重排序（[qmd] rerank = true）" + (f"；实测每次约 {m['seconds']} 秒" if m else ""))
    elif want is False:
        rep.info("语义检索不做重排序（[qmd] rerank = false）")
    elif not m:
        rep.info("重排序：还没有测过速度，暂时不用。常驻 QMD 启动后会自动测一次，够快（"
                 f"不超过 {limit:g} 秒）就自动启用。")
    elif m["seconds"] <= limit:
        rep.ok(f"重排序：实测每次约 {m['seconds']} 秒，已自动启用（常驻 QMD 运行时）")
    else:
        rep.info(f"重排序：实测每次约 {m['seconds']} 秒，超过 {limit:g} 秒，自动停用。"
                 "想用更准的排序可以设 rerank = true，或用 kb eval --rerank 看它在你的库上值不值。")
    remote = (cfg["git"].get("remote") or "").strip()
    if not remote:
        rep.info("没有配置 Git 镜像（[git] remote）：其他机器只能在线查询。")
        return
    if not shutil.which("git"):
        rep.bad("配置了 Git 镜像，但找不到 git 命令", "先安装 Git")
        return
    try:
        last = json.loads(Store(cfg.path("state")).meta_get("last_publish") or "{}")
    except (ValueError, OSError):
        last = {}
    if re.match(r"^https?://[^/]*@", remote):
        rep.warning("镜像仓库地址里带着账号或密码", "改用 SSH 地址，或让 Git 的凭据管理器保存密码")
    if not last:
        rep.warning(f"镜像仓库 {remote} 还没有发布过", "kb publish")
        return
    try:
        ahead = mirror._git(mirror.repo_dir(cfg), "rev-list", "--count",
                            f"origin/{cfg['git'].get('branch') or 'main'}..HEAD", check=False)
        unpushed = ahead.returncode != 0 or ahead.stdout.strip() != "0"
    except Exception:
        unpushed = False
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(last.get("at", 0)))
    if unpushed:
        rep.warning(f"镜像有提交还没有推送出去（上次发布 {when}）", "kb publish；失败时检查网络和 Git 登录方式")
    else:
        rep.ok(f"Git 镜像：{last.get('docs', 0)} 篇文档，上次发布 {when}，版本 {last.get('commit', '')}")


def check_mirror(cfg: Config, rep: Report) -> None:
    """镜像模式的客户端：仓库拉下来没有、多久没更新、本机索引是否可用。"""
    from . import mirror, qmdd
    print(f"\nGit 镜像 {cfg.mirror}")
    if not shutil.which("git"):
        rep.bad("找不到 git 命令", "先安装 Git")
    repo = mirror.mirror_dir(cfg)
    st = mirror.state(cfg)
    if not (repo / "mirror.json").is_file():
        rep.bad("还没有拉取过镜像", "kb pull")
        return
    n = len(list((repo / "docs").rglob("*.md")))
    age = (time.time() - float(st.get("pulled_at", 0))) / 3600
    msg = f"本机副本 {n} 篇文档，{len(cfg.categories)} 个分类，版本 {str(st.get('commit', ''))[:10]}"
    hours = float(cfg["mirror"].get("auto_pull_hours", 6))
    if not st.get("pulled_at"):
        rep.warning(msg + "；没有拉取记录", "kb pull")
    elif age > max(72, hours * 4):
        rep.warning(msg + f"；已经 {age / 24:.0f} 天没有更新", "kb pull；连不上仓库时检查网络和 Git 登录方式")
    else:
        rep.ok(msg + f"，{age:.1f} 小时前更新")
    if not shutil.which("qmd"):
        rep.bad("找不到 qmd 命令：本机无法查找", "npm install -g @tobilu/qmd，然后 kb pull")
        return
    if st.get("indexed") != st.get("commit"):
        rep.warning("本机索引落后于文档副本", "kb pull")
    else:
        rep.ok("本机索引与文档副本一致")
    if cfg["mirror"].get("embed", True) and st.get("embedded") != st.get("commit"):
        rep.warning("向量还没有生成：关键词查找可用，语义检索（--deep）不可用", "kb pull")
    rep.info("常驻 QMD 在运行，语义检索不用每次加载模型。" if qmdd.info(cfg)
             else "常驻 QMD 没有运行：经常用 --deep 的话运行 kb daemon start。")
    if not cfg.remote:
        rep.info("没有配置 [remote]：这台机器只能查，不能入库，也查不到私密文档。")


def check_layers(cfg: Config, rep: Report, full: bool = False, sample: int = 50) -> None:
    """四层核对（规格：docs/04-PIPELINE.md 4.5）：原件、抽取、清洁正文、检索版互相对得上。
    默认查最近更新的 50 篇，full=True 全查。只读，不改任何文件。"""
    import hashlib
    import re
    from . import assets, codeblocks, manage
    from .pipeline import read_frontmatter
    from .store import Store

    print("\n四层核对")
    store = Store(cfg.path("state"))
    rows = [r for r in store.list("archived") if r["doc_path"]]
    total = len(rows)
    if not full:
        rows = rows[:sample]
    fm_re = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n", re.DOTALL)        # 和生成流程卡的脚本切头部用的是同一个写法
    body_sha_re = re.compile(r"^body_sha256\s*:\s*['\"]?([a-f0-9]{64})", re.MULTILINE)
    fails = legacy_extract = legacy_code = unsynced = checked = 0

    def bad(rel: str, msg: str, fix: str = "") -> None:
        nonlocal fails
        fails += 1
        if fails <= 20:
            rep.bad(f"{rel}：{msg}", fix)
        else:
            rep.fail += 1

    for r in rows:
        rel = r["doc_path"]
        doc = cfg.root / rel
        if not doc.is_file():                                                   # 1
            bad(rel, "状态库里登记着，文件不在了", "从备份恢复，或 kb remove 这一条")
            continue
        try:
            meta, body = read_frontmatter(doc)
        except (OSError, UnicodeDecodeError) as e:
            bad(rel, f"读不出来（{e}）")
            continue
        checked += 1
        if meta.get("no_card"):
            continue                                                            # 备忘、网址、清单：没有原件和抽取层
        if meta.get("id") != r["id"]:
            bad(rel, f"文件头部的 id（{meta.get('id')}）和状态库的（{r['id']}）不一样")
            continue
        src = str(meta.get("source_file") or "")                                # 2
        if src:
            f = cfg.root / src
            if not f.is_file():
                bad(rel, f"原件 {src} 不在了", "有备份的话恢复 sources/；否则这篇只剩清洁正文")
            else:
                sha = hashlib.sha256(f.read_bytes()).hexdigest()
                if sha != meta.get("content_sha256") or not f.name.startswith(sha[:16]):
                    bad(rel, f"原件 {src} 的内容和入库时记的哈希不一样（文件损坏或被改过）")
                lost = assets.missing_files(f)
                if lost:
                    bad(rel, f"存在本地的正文图片少了 {len(lost)} 张（{assets.assets_dir(f).relative_to(cfg.root).as_posix()}/ 里的 {lost[0]} 等）",
                        "有备份的话恢复 sources/；或 kb add --force 重新处理这个来源，会重新下载")
        ext_blocks = None
        ext = str(meta.get("extract_file") or "")                               # 3
        if not ext:
            legacy_extract += 1
        else:
            f = cfg.root / ext
            try:
                text = f.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                text = ""
            if not text.strip():
                bad(rel, f"抽取文件 {ext} 不在了或是空的", "kb add --force 重新处理这个来源会补上")
            else:
                ext_blocks = codeblocks.hashes(text)
        mine = codeblocks.hashes(body)                                          # 4
        if "code_sha256" in meta or "code_blocks" in meta:
            if len(mine) != as_int(meta.get("code_blocks"), -1 if meta.get("code_blocks") else 0) or codeblocks.combined_sha(mine) != str(meta.get("code_sha256") or ""):
                bad(rel, f"代码块与入库时不一致（记录 {meta.get('code_blocks') or 0} 个，现在 {len(mine)} 个，或内容变了）",
                    "正文里的代码被程序以外的途径改过；确认没问题的话在网页里保存一次正文，会重新记")
        elif mine:
            legacy_code += 1
        if ext_blocks is not None and mine and not any(meta.get(k) for k in ("edited_at", "redacted", "code_promoted")):   # 5
            it = iter(ext_blocks)
            if not all(h in it for h in mine):
                bad(rel, "清洁正文里有抽取层没有的代码块，或先后顺序不同")
        copies = manage._ready_copies(cfg, rel)                                 # 6
        ok = False
        if copies:
            try:
                ready = copies[0].read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
                raw = doc.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
                m = fm_re.match(raw)
                src_body = raw[m.end():] if m else raw
                head = body_sha_re.search(ready[:8192])
                ok = ready.endswith(src_body.lstrip("\n")) and (
                    head is None or head.group(1) == hashlib.sha256(src_body.encode("utf-8")).hexdigest())
            except (OSError, UnicodeDecodeError):
                ok = False
        unsynced += not ok

    scope = f"全部 {checked} 篇" if full or total <= sample else f"最近更新的 {checked} 篇（共 {total} 篇；kb doctor --layers 全查）"
    if not total:
        rep.info("还没有已入库的文档")
    elif not fails:
        rep.ok(f"查了{scope}：原件、抽取、清洁正文一致")
    else:
        rep.info(f"查了{scope}，{fails} 处对不上" + ("（只列出前 20 处）" if fails > 20 else ""))
    if legacy_extract:
        rep.info(f"{legacy_extract} 篇是旧版本入库的，没有抽取层；重新处理（kb add --force 或 kb refresh）后会补上")
    if legacy_code:
        rep.info(f"{legacy_code} 篇有代码块但没有记代码块指纹（旧版本入库的），不影响使用")
    if unsynced:
        rep.info(f"{unsynced} 篇入库或修改后还没有同步，检索版不是最新的（kb sync 之后就一致了）")
    if full:                                                                   # 9：文件和状态库逐项对账（T80）
        from . import fix
        issues, files = fix.audit(cfg, store, missing_archived=False)
        open_docs: dict[str, int] = {}                                         # “仅本地”分类里没标私密的：一个分类说一句，不一篇一行
        for i in issues:
            if i.kind == "local_only":
                cat = i.msg.split(" ")[1]
                open_docs[cat] = open_docs.get(cat, 0) + 1
        for cat, n in open_docs.items():
            rep.bad(f"分类 {cat} 是“仅本地”，里面有 {n} 篇还没有标成私密（分类改成仅本地之前入库的）：它们还在普通检索里，没有私密权限的令牌也看得到",
                    "kb doctor --fix 会把它们标成私密，然后运行 kb sync")
        issues = [i for i in issues if i.kind != "local_only"]
        for i in issues[:20]:
            rep.bad(f"{i.where}：{i.msg}", fix.HINT if i.fix else i.advice)
        rep.fail += max(0, len(issues) - 20)
        if issues:
            rep.info(f"对账：查了 {files} 个文档文件，{len(issues)} 处和状态库对不上" + ("（只列出前 20 处）" if len(issues) > 20 else "")
                     + f"；其中 {sum(1 for i in issues if i.fix)} 处 kb doctor --fix 能修")
        else:
            rep.ok(f"对账：{files} 个文档文件和状态库对得上")
    vdir = cfg.path("versions")                                                # 7
    if vdir.is_dir():
        odd = [d.name for d in vdir.iterdir() if d.is_dir() and (
            len(list(d.glob("*.md"))) > 10 or any(not VERSION_NAME.fullmatch(f.name) for f in d.iterdir()))]   # 同一秒的第二版是 -2.md（T55）
        if odd:
            rep.warning(f"versions/ 下有 {len(odd)} 个目录的旧版本超过 10 个，或有不认识的文件：{'、'.join(odd[:5])}")
    store._db.close()
    stale = [f for d in manage.TMP_DIRS for f in manage.stale_tmp(cfg, d)]      # 8
    if stale:
        rep.warning(f"有 {len(stale)} 个写到一半留下的 .tmp 文件（例如 {stale[0].relative_to(cfg.root)}）", "运行 kb cleanup 清掉")


_tool: Any = None


def _enrich_tool() -> Any:
    """kb sync 用的那份流程卡工具（随 kb 安装的），当模块载入，只用它读文件和算哈希的函数。"""
    global _tool
    if _tool is None:
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parent / "templates" / "tools" / "enrich_md_for_rag.py"
        spec = importlib.util.spec_from_file_location("kb_enrich_tool", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _tool = mod
    return _tool


def _synced(cfg: Config, doc: Any, last_at: float) -> bool:
    """修改时间晚于上次同步的这篇，检索文件其实已经是它现在的样子（T39）：只改了标签、备注这些常变字段时，
    检索文件一个字节都不变，不用同步就搜得到。检索文件不存在、哈希对不上、检索文件也是同步之后才写的，都不算。"""
    rel = doc.relative_to(cfg.path("library"))
    tool = _enrich_tool()
    for base in (cfg.path("ready"), cfg.path("ready_private")):
        out = base / rel
        if not out.is_file():
            continue
        try:
            if out.stat().st_mtime > last_at:
                return False
            text = tool.read_text_strict(doc)
        except (OSError, UnicodeDecodeError):
            return False
        return tool.read_cache_key(out)[0] == tool.sha256_text(tool.stable_source(text))
    return False


def run(cfg: Config, quick: bool = False, external: bool = False, layers: bool = False) -> int:
    rep = Report()
    print(f"配置文件 {cfg.file}")
    if getattr(cfg, "unknown", None):
        rep.warning("kb.toml 里有不认识的写法，没有起作用：" + "、".join(cfg.unknown[:10]),
                    "多半是拼错了（分类里只认 description 和 local_only）。对照 kb.toml 模板改掉")
    if cfg.mirror:
        check_mirror(cfg, rep)
    if cfg.remote:
        from . import client
        print(f"\n这台机器是客户端，中心机 {cfg.remote}")
        parts = urllib.parse.urlsplit(cfg.remote)
        if parts.scheme.lower() == "http" and not _plain_ok(parts.hostname or ""):      # T78
            rep.warning(f"中心机的地址是明文 http（{parts.hostname}）：令牌和内容在网上明文传", "[remote] url 换成 https 开头的地址，或走 Tailscale")
        try:
            t = client.call(cfg, "GET", "/v1/topics")
            rep.ok(f"中心机可用，令牌有效，{len(t['topics'])} 个分类")
        except Exception as e:
            rep.bad(str(e))
    if cfg.remote or cfg.mirror:
        print(f"\n结果：{rep.fail} 项失败，{rep.warn} 项注意。" + ("" if rep.fail else "可以使用。"))
        return 1 if rep.fail else 0

    print("\n基础")
    cats = cfg.categories
    lo = [n for n in cats if cfg.local_only(n)]
    rep.ok(f"分类 {len(cats)} 个" + (f"，其中仅本地处理：{'、'.join(lo)}" if lo else "，没有“仅本地”分类"))
    if shutil.which("qmd"):
        rep.ok("qmd 已安装")
    else:
        rep.bad("找不到 qmd 命令", "npm install -g @tobilu/qmd")
    import warnings
    # Word 靠 markitdown 和它带的 mammoth（不是 python-docx；以前查的是 docx，装全了也报没装，T88）
    for mods, what in ((("trafilatura",), "网页"), (("pymupdf4llm",), "PDF"), (("markitdown", "mammoth"), "Word")):
        try:
            with warnings.catch_warnings():            # 有的包导入时会往屏幕上打英文警告（设了代理时 urllib3 的那句）
                warnings.simplefilter("ignore")
                for mod in mods:
                    __import__(mod)
        except ImportError:
            rep.warning(f"没有安装 {mods[0]}：{what}转换不可用", f'运行 {pip_hint("all")}')

    check_library(cfg, rep)
    check_layers(cfg, rep, full=layers)
    check_sharing(cfg, rep)
    check_model(cfg, "local", rep, deep=not quick)
    check_model(cfg, "external", rep, deep=external and not quick)
    if not external and cfg.llm("external"):
        rep.info("外部模型只检查了连通性；加 --external 做一次真实调用（会产生少量费用）。")

    print(f"\n结果：{rep.fail} 项失败，{rep.warn} 项注意。" + ("" if rep.fail else "可以使用。"))
    return 1 if rep.fail else 0
