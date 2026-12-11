#!/usr/bin/env python3
"""造一个几千篇的知识库，量一量不调用模型的那些功能要多久（T27）。

  python3 scripts/bench_scale.py                 # 5000 篇，结果打印成 Markdown 表
  python3 scripts/bench_scale.py -n 20000 --json # 换规模；输出 JSON
  python3 scripts/bench_scale.py --keep DIR      # 把造出来的库留在 DIR 里（默认用完就删）

库造在临时目录里：不碰真实的知识库、不联网、不调用模型、不需要 qmd。数据是随机的但种子固定，同样的参数造出同样的库。
量的是“函数被调一次要多久”，和命令行、网页各自外面那一层（启动 Python、HTTP）无关。
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kb import backup, browse, related, review, similar, trash  # noqa: E402
from kb import tags as tagmod  # noqa: E402
from kb.config import Config  # noqa: E402
from kb.pipeline import render_doc  # noqa: E402
from kb.store import Store  # noqa: E402

DAY = 86400.0
NOW = 1796688000.0                        # 2026-12-08，固定：造出来的日期不随运行的那天变
# 超过这些数（秒）就该查原因。热 = 缓存文件在、文件没变。起点是 T27 定的，可以改
LIMITS = {"头部索引（冷：没有缓存文件）": 5.0, "相关（一篇，中位数）": 0.5, "回顾（一周）": 1.0}
WORDS = ("检索 索引 向量 分词 缓存 备份 同步 镜像 部署 容器 网关 证书 密钥 日志 监控 告警 队列 事务 锁 并发 协程 线程 进程 内存 磁盘 "
         "网络 代理 路由 解析 编译 链接 调试 测试 评测 基准 模型 提示 推理 微调 标注 数据 清洗 分类 归档 标签 别名 回收 提醒 保险箱").split()
SENTS = ("先把{a}的边界定下来，再看{b}怎么配合。", "这里的{a}出过一次问题，原因是{b}没有处理好。", "{a}和{b}放在一起用的时候要注意顺序。",
         "换了{a}的做法之后，{b}快了不少。", "记一下：{a}不要和{b}混用。", "线上遇到{a}超时，最后发现是{b}的配置。")
SYLLABLES = [c + v for c in "bcdfghjklmnprstvwz" for v in "aeiou"] + "an el in on ix or ust ent".split()
LANGS = ("Python", "Go", "Rust", "TypeScript", "C++", "Java", "Shell", "")
HOSTS = [f"site{i}.example.org" for i in range(180)] + ["github.com"] * 12 + ["juejin.cn"] * 5 + ["zhuanlan.zhihu.com"] * 3


def _zipf(rng: random.Random, items: list, k: int) -> list:
    """从 items 里按“前面的常见、后面的少见”抽 k 个不重复的。"""
    out: list = []
    while len(out) < min(k, len(items)):
        x = items[min(len(items) - 1, int(rng.paretovariate(1.1)) - 1)]
        if x not in out:
            out.append(x)
    return out


def _tail_pool(rng: random.Random, size: int) -> list[str]:
    """少见的具体标签（T52）：项目名一类的英文词、两个词拼成的中文词，大多只用一次。
    每篇从里面抽 0–2 个，标签数大约是篇数的八成，其中四分之三只用过一次（试用的 44 篇有 167 个标签）。"""
    out: dict[str, None] = {}
    while len(out) < size:
        if rng.random() < 0.7:
            name = "".join(rng.choice(SYLLABLES) for _ in range(rng.randint(2, 4))) + rng.choice(("", "", "", "js", "db", "2", "-cli"))
        else:
            name = rng.choice(WORDS) + rng.choice(WORDS) + rng.choice(("", "", "模式", "方案", "问题"))
        out[name] = None
    return list(out)


def _body(rng: random.Random, paragraphs: int) -> str:
    return "\n\n".join("".join(rng.choice(SENTS).format(a=rng.choice(WORDS), b=rng.choice(WORDS)) for _ in range(rng.randint(3, 7)))
                       for _ in range(paragraphs))


def build(root: Path, n: int = 5000, seed: int = 26) -> dict:
    """在 root 下造一个 n 篇的库。返回 {cfg, store, ids, private_ids, counts}。"""
    rng = random.Random(seed)
    root.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "kb" / "templates" / "kb.toml", root / "kb.toml")
    cfg = Config(root / "kb.toml")
    store = Store(cfg.path("state"))
    lib = cfg.path("library")
    cats = [c for c in cfg.categories if not c.startswith("_")] or ["dev"]
    vocab = [f"{a}{b}" for a in WORDS[:20] for b in ("", "实践", "原理", "工具", "排错", "选型", "笔记", "进阶", "基础", "案例",
                                                    "方案", "对比", "调优", "迁移", "规范", "踩坑", "速查", "源码", "设计", "入门")]
    rng.shuffle(vocab)
    tail = _tail_pool(rng, 2 * n)
    ids, private_ids, urls = [], [], []
    counts = {"web": 0, "repo": 0, "md": 0, "memo": 0, "link": 0}
    db = store._db                                              # 一篇一提交太慢：攒着，最后提交一次
    try:
        store._db = _NoCommit(db)
        for i in range(n):
            doc_id = f"{rng.getrandbits(40):010x}"
            roll = rng.random()
            kind = "web" if roll < 0.60 else "repo" if roll < 0.75 else "md" if roll < 0.92 else "memo"
            private = rng.random() < 0.05
            cat = rng.choice(cats)
            added = NOW - rng.random() ** 1.5 * 3 * 365 * DAY       # 近三年，越近越多
            date = time.strftime("%Y-%m-%d", time.localtime(added))
            title = f"{rng.choice(WORDS)}{rng.choice(WORDS)}的{rng.choice(('记录', '做法', '排查', '对比', '小结'))} {i}"
            meta = {"id": doc_id, "title": title, "status": "active", "category": cat, "privacy": "local" if private else "external",
                    "source_type": kind, "captured_at": date,
                    "tags": list(dict.fromkeys(_zipf(rng, vocab, rng.choice((0, 1, 2, 2, 3, 3, 4)))
                                               + [rng.choice(tail) for _ in range(rng.choice((0, 1, 1, 2)))])),
                    "tags_by": "model", "trust": rng.choice(("high", "medium", "medium", "low"))}
            body = _body(rng, rng.randint(4, 14))
            key = f"file:/in/{doc_id}.md"
            if kind in ("web", "repo"):
                host = rng.choice(HOSTS)
                owner = f"owner{rng.randint(0, 300)}"
                url = f"https://{host}/{owner}/{'repo' if kind == 'repo' else 'post'}-{i}"
                meta["source_url"], key = url, url
                urls.append(url)
            if kind == "repo":
                meta.update(repo=f"{owner}/repo-{i}", stars=int(rng.paretovariate(0.7) * 10) % 200000, language=rng.choice(LANGS),
                            pushed_at=time.strftime("%Y-%m-%d", time.localtime(added + rng.random() * (NOW - added))),
                            refreshed_at=date, repo_description=_body(rng, 1)[:60])
            if urls and rng.random() < 0.08:                        # 正文里提到库里的另一篇
                body += f"\n\n参考：{rng.choice(urls)}\n"
            rel = f"{cat}/{doc_id}.md"
            (lib / cat).mkdir(parents=True, exist_ok=True)
            (lib / rel).write_text(render_doc(meta, body), encoding="utf-8")
            store.upsert(id=doc_id, source_key=key, content_sha="", kind=kind, status="archived", category=cat, privacy=meta["privacy"],
                         title=title, doc_path=str((lib / rel).relative_to(cfg.root)), simhash=similar.simhash(body))
            store.set_fields(doc_id, added_at=added, updated_at=added, later=rng.choice((0, 0, 0, 0, 1, 2)))
            ids.append(doc_id)
            counts[kind] += 1
            if private:
                private_ids.append(doc_id)
        for j in range(max(1, n // 250)):                           # “网址”文档：每篇 40 条书签
            doc_id = f"{rng.getrandbits(40):010x}"
            rows = "\n".join(f"- [书签 {j}-{k}](https://{rng.choice(HOSTS)}/b/{j}/{k}) — {rng.choice(WORDS)}（2026-0{rng.randint(1, 9)}-1{rng.randint(0, 9)}）"
                             for k in range(40))
            meta = {"id": doc_id, "title": f"网址：主题 {j}", "status": "active", "category": "_links", "privacy": "external",
                    "source_type": "link", "captured_at": "2026-06-01", "tags": [f"主题 {j}"]}
            (lib / "_links").mkdir(parents=True, exist_ok=True)
            (lib / "_links" / f"{doc_id}.md").write_text(render_doc(meta, rows), encoding="utf-8")
            store.upsert(id=doc_id, source_key=f"links:{j}", content_sha="", kind="link", status="archived", category="_links",
                         privacy="external", title=meta["title"], doc_path=str((lib / "_links" / f"{doc_id}.md").relative_to(cfg.root)))
            counts["link"] += 1
    finally:
        store._db = db
        db.commit()
    return {"cfg": cfg, "store": store, "ids": ids, "private_ids": private_ids, "counts": counts}


class _NoCommit:
    """包一层：造数据时把每一篇后面的提交攒到最后。"""

    def __init__(self, db):
        self._db = db

    def commit(self) -> None:
        pass

    def __getattr__(self, name):
        return getattr(self._db, name)


def _timed(fn) -> tuple[float, object]:
    t = time.perf_counter()
    out = fn()
    return time.perf_counter() - t, out


def measure(lib: dict, samples: int = 50, seed: int = 26) -> list[dict]:
    """返回 [{name, seconds, note}]。"""
    cfg, store, rng = lib["cfg"], lib["store"], random.Random(seed)
    cache = cfg.path("state").parent / "tags.json"
    rows: list[dict] = []

    def add(name: str, seconds: float, note: str = "") -> None:
        rows.append({"name": name, "seconds": round(seconds, 4), "note": note, "limit": LIMITS.get(name)})

    def forget() -> None:
        tagmod._memory.clear()
        getattr(tagmod, "_loaded", {}).clear()        # T68：进程里记着的上一次结果。清掉才量得到“只有缓存文件”的那种热

    cache.unlink(missing_ok=True)
    forget()
    add("头部索引（冷：没有缓存文件）", _timed(lambda: tagmod.load_index(cfg, store, fresh=True))[0], "升级后第一次、缓存被删后")
    forget()
    t, index = _timed(lambda: tagmod.load_index(cfg, store, fresh=True))
    add("头部索引（热：缓存文件在）", t, "命令行每次都要付的：读缓存文件，逐个文件比修改时间")
    add("头部索引（同一个进程里再读，文件没变）", _timed(lambda: tagmod.load_index(cfg, store, fresh=True))[0],
        "kb serve 里平时每次查询付的：只把文件的修改时间比一遍（T68）")
    t, res = _timed(lambda: tagmod.check(cfg, index))
    add("标签体检 tags check", t, f"{len(index.tags)} 个标签，{len(res['singletons'])} 个只用过一次，{len(res['duplicates'])} 组疑似重复")
    t = _timed(lambda: tagmod.fill_suggest(index, tagmod.check(cfg, index, suggest=False)["singletons"][:100]))[0]
    add("后台标签页一次（体检，建议只算一页）", t, "加上头部索引（热）就是打一个字、翻一页要等的")
    # T65：后台“标签”页连着翻三页（或打三个字）。以前每次都重算体检；现在库没变就用上一次的，只有头部索引和这一页的建议要算
    from types import SimpleNamespace

    from kb import webadmin
    app = SimpleNamespace(cfg=cfg, store=store)

    def page(off: int, cached: bool) -> None:
        idx = tagmod.load_index(cfg, store, fresh=True)
        got = webadmin.cached_check(app, idx, True) if cached else tagmod.check(cfg, idx, suggest=False)
        tagmod.fill_suggest(idx, [dict(x) for x in got["singletons"][off:off + 100]])
    add("后台标签页连翻三页（每次重算体检）", _timed(lambda: [page(o, False) for o in (0, 100, 200)])[0], "T65 之前的做法，留着对比")
    webadmin._CHECK_CACHE.clear()
    add("后台标签页连翻三页（体检有缓存）", _timed(lambda: [page(o, True) for o in (0, 100, 200)])[0], "第一页算一次体检，后两页用缓存；含三次头部索引（热）")
    add("标签列表一页 GET /v1/tags", _timed(lambda: tagmod.listing(cfg, index, limit=50, offset=50))[0], "后台“全部标签”翻一页")

    # ---- T81 ----
    import importlib.util

    from kb import pipeline, quick, search
    libdir = cfg.path("library")
    one = next(libdir / rel for rel, d in index.docs.items() if d.tags)
    pipeline.update_frontmatter(one, {"tags": ["基准测试改的"]})
    add("改一篇之后的头部索引（同一个进程）", _timed(lambda: tagmod.load_index(cfg, store, fresh=True))[0],
        "kb serve 里改一次标签、存一条备忘之后下一次查询付的：缓存只追加那一篇，索引只重算它用到的标签（T81）")
    add("存一条备忘", _timed(lambda: quick.save_memo(cfg, store, "基准测试的一条备忘 #杂记"))[0])
    tagmod.load_index(cfg, store, fresh=True)
    sig = similar.simhash("和库里哪一篇都不像的一段话。" * 40)
    add("入库查重（内容相近）", _timed(lambda: pipeline.near_duplicate(cfg, store, sig, "0000000000"))[0], "每篇入库都要做一次；只读指纹那三列（T81）")
    index = tagmod.load_index(cfg, store, fresh=True)
    top = max((t for t in index.tags.values()), key=lambda t: t.count_public)
    scope = search.tag_scope(cfg, [top.name], store=store)
    ready = cfg.path("ready")
    for rel in scope["docs"]:                          # 造出这些文档的检索文件（原样抄一份就够量了）
        (ready / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(libdir / rel, ready / rel)
    coll = cfg["qmd"]["collection"]
    add("只按标签列出 50 篇（只读排在前面的）", _timed(lambda: search._listing(cfg, coll, search.tag_scope(cfg, [top.name], store=store)["docs"], False, 50))[0],
        f"标签“{top.name}”下 {len(scope['docs'])} 篇；含圈范围")
    add("只按标签列出 50 篇（每篇都读，T81 之前）", _timed(lambda: search._listing(cfg, coll, search.tag_scope(cfg, [top.name], store=store)["docs"], False))[0], "留着对比")
    shutil.rmtree(ready, ignore_errors=True)
    spec = importlib.util.spec_from_file_location("enrich_bench", ROOT / "kb" / "templates" / "tools" / "enrich_md_for_rag.py")
    enrich = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(enrich)
    mds = enrich.list_markdown(libdir)
    seen = {p.relative_to(libdir).as_posix(): [*enrich._sig(p), str(p), *enrich._sig(p)[:2]] for p in mds}   # 输出文件拿源文件自己顶替
    add("同步时判断全部没变（只比修改时间和大小）",
        _timed(lambda: sum(enrich.seen_unchanged(seen.get(p.relative_to(libdir).as_posix()), enrich._sig(p)) for p in mds))[0], f"{len(mds)} 篇（T81）")
    add("同步时判断全部没变（每篇读出来算哈希，T81 之前）",
        _timed(lambda: [(enrich.sha256_text(enrich.stable_source(enrich.read_text_strict(p))), enrich.read_cache_key(p)) for p in mds])[0], "留着对比")

    picks = [d for d in rng.sample(lib["ids"], min(samples, len(lib["ids"]))) if d not in lib["private_ids"]]
    times, found = [], 0
    for doc_id in picks:
        t, out = _timed(lambda: related.related(cfg, store, doc_id))
        times.append(t)
        found += bool(out)
    add("相关（一篇，中位数）", statistics.median(times), f"抽 {len(picks)} 篇；其中 {found} 篇找到了相关的")
    add("相关（一篇，最慢的一次）", max(times))
    add("回顾（一周）", _timed(lambda: review.review(cfg, store, days=7, now=NOW))[0])
    add(f"回顾（{review.DAYS_MAX} 天，最长）", _timed(lambda: review.review(cfg, store, days=review.DAYS_MAX, now=NOW))[0])
    t, out = _timed(lambda: browse.repos(cfg, store))
    add("开源排行 repos", t, f"{out['total']} 个项目")
    t, out = _timed(lambda: browse.links(cfg, store))
    add("网址逐条查找 links", t, f"{out['total']} 个网址")

    t, res = _timed(lambda: backup.create(cfg, store, out=str(cfg.root / "_bench_backup")))
    add("备份（写完自动验证）", t)
    archive = next((cfg.root / "_bench_backup").glob("*"), None)
    if archive is not None:
        add("备份验证 backup --verify", _timed(lambda: backup.verify(archive))[0], f"{archive.stat().st_size / 1e6:.1f} MB")

    gone = rng.sample(lib["ids"], min(200, len(lib["ids"]) // 10))
    t0 = time.perf_counter()
    for doc_id in gone:
        row = store.get(doc_id)
        trash.put(cfg, store, row, "archived")
    add(f"放进回收站 {len(gone)} 篇", time.perf_counter() - t0)
    add("回收站列表", _timed(lambda: trash.entries(cfg, private=True))[0])
    add(f"回收站到期清理 {len(gone)} 篇", _timed(lambda: trash.expire(cfg, now=time.time() + 400 * DAY))[0])
    return rows


def as_markdown(rows: list[dict], n: int, counts: dict) -> str:
    made = "、".join(f"{k} {v}" for k, v in counts.items())
    head = [f"规模：{n} 篇（{made}）。机器：{platform.machine()}，{platform.system()}，Python {platform.python_version()}。", "",
            "| 量的是什么 | 用时 | 门槛 | 说明 |", "|---|---|---|---|"]
    for r in rows:
        s = r["seconds"]
        shown = f"{s * 1000:.0f} 毫秒" if s < 1 else f"{s:.1f} 秒"
        limit = "" if r["limit"] is None else f"{r['limit']:g} 秒{'，**超了**' if s > r['limit'] else ''}"
        head.append(f"| {r['name']} | {shown} | {limit} | {r['note']} |")
    return "\n".join(head)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", type=int, default=5000, help="造多少篇（默认 5000）")
    ap.add_argument("--seed", type=int, default=26)
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--keep", metavar="DIR", help="把造出来的库留在这个目录（必须不存在或是空的）")
    a = ap.parse_args()
    if a.keep:
        root = Path(a.keep).resolve()
        if root.exists() and any(root.iterdir()):
            sys.exit(f"{root} 不是空的：换一个目录，免得覆盖已有的东西")
        tmp = None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="kb-bench-")
        root = Path(tmp.name) / "kb"
    try:
        t, lib = _timed(lambda: build(root, a.n, a.seed))
        print(f"造好了 {a.n} 篇，用了 {t:.0f} 秒（这一步不算在结果里）", file=sys.stderr)
        rows = measure(lib, seed=a.seed)
        lib["store"]._db.close()
        print(json.dumps({"n": a.n, "counts": lib["counts"], "rows": rows}, ensure_ascii=False, indent=1) if a.json
              else as_markdown(rows, a.n, lib["counts"]))
        return 1 if any(r["limit"] is not None and r["seconds"] > r["limit"] for r in rows) else 0
    finally:
        if tmp is not None:
            tmp.cleanup()


if __name__ == "__main__":
    sys.exit(main())
