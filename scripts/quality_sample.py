#!/usr/bin/env python3
"""从你自己的库里抽样，看“相关”和“旧收藏”给出的东西靠不靠谱（T27）。输出一份带勾选位的清单，由人来打勾。

  cd ~/kb && python3 ~/pkbs/scripts/quality_sample.py            # 在知识库目录里运行；写到 ./quality-sample.md
  python3 scripts/quality_sample.py --config ~/kb/kb.toml -n 30 --out /tmp/q.md

只读：不改文档、不调用模型、不联网、不需要 qmd；和 `kb related`、`kb review` 读库的方式一样。
默认跳过私密文档。输出的文件里有你库里真实的标题，不要贴到公开的地方。
"""
from __future__ import annotations

import argparse
import datetime as dt
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kb import related, review  # noqa: E402
from kb import tags as tagmod  # noqa: E402
from kb.config import Config, find_config  # noqa: E402
from kb.store import Store  # noqa: E402

DAY = 86400.0


def sample(cfg: Config, store: Store, *, n: int = 20, seed: int = 26, weeks: int = 4, private: bool = False,
           now: float | None = None) -> tuple[str, dict]:
    """返回 (清单的 Markdown, 统计)。"""
    now = time.time() if now is None else now
    heads = tagmod.head_index(cfg, store, fresh=True)
    rows = {r["id"]: r for r in store.list("archived")}
    pool = sorted(i for i, h in heads.items() if i in rows and h.get("tagged") and h.get("source_type") not in related.SKIP_TYPES
                  and (private or h.get("privacy") != "local"))
    picks = random.Random(seed).sample(pool, min(n, len(pool)))
    out = ["# “相关”和“旧收藏”抽样", "",
           f"{dt.datetime.fromtimestamp(now):%Y-%m-%d} 生成。库里可抽的文档 {len(pool)} 篇，抽了 {len(picks)} 篇"
           + ("，含私密文档。" if private else "，不含私密文档。"),
           "", "**这份文件里有你库里真实的标题，不要贴到公开的地方。**", "",
           "怎么用：每一行在“相关”或“不相关”里勾一个（把 `[ ]` 改成 `[x]`）。凭第一眼的感觉，不用点开看。", "",
           "## 一、相关", ""]
    lines = found = 0
    empty = []
    for doc_id in picks:
        h = heads[doc_id]
        items = related.related(cfg, store, doc_id, n=5, private=private)
        if not items:
            empty.append(h)
            continue
        found += 1
        out.append(f"### 《{h.get('title') or doc_id}》")
        out.append(f"{doc_id} · {h.get('source_type') or ''} · {h.get('category') or ''} · {h.get('captured_at') or ''}"
                   + (f" · 标签：{'、'.join(h.get('tags') or [])}" if h.get("tags") else ""))
        out.append("")
        for it in items:
            lines += 1
            out.append(f"- [ ] 相关 [ ] 不相关 　《{it['title'] or it['id']}》（{it['score']:.2f}）— {'；'.join(it['reasons'])}")
        out.append("")
    if empty:
        out += [f"### 没找到相关的（{len(empty)} 篇）", "", "库里其实有相关的，就勾上并在后面写是哪篇：", ""]
        out += [f"- [ ] 其实有 　《{h.get('title') or h['id']}》（{h['id']}）" for h in empty]
        out.append("")

    out += ["## 二、旧收藏", "", f"最近 {weeks} 周，每周的回顾会挑出来的旧收藏。想再看一眼的勾“想看”。", ""]
    old = 0
    for k in range(weeks):
        at = now - k * 7 * DAY
        res = review.review(cfg, store, days=7, private=private, now=at)
        out.append(f"### {dt.datetime.fromtimestamp(at):%Y-%m-%d} 那一周")
        out.append("")
        if not res["resurfaced"]:
            out.append("（没有挑出旧收藏：库还小，或者没有够旧的文档）")
        for it in res["resurfaced"]:
            old += 1
            out.append(f"- [ ] 想看 [ ] 没兴趣 　《{it['title'] or it['id']}》— {it['why']}")
        out.append("")

    out += ["## 怎么看结果", "",
            f"- “相关”一共 {lines} 行。勾“相关”的不到一半，说明门槛太低或者某种理由不靠谱：看看不相关的那些行，理由集中在哪一种"
            "（同标签、同站、内容相近、提到了它、同一页）。",
            f"- 抽的 {len(picks)} 篇里有 {len(empty)} 篇没找到相关的。库里明明有却没找到的多，说明门槛太高或者标签太散。",
            f"- “旧收藏”一共 {old} 行。几乎都勾“没兴趣”，说明挑的办法不对。",
            "- 想让开发者调：把不相关的那几行连同理由发过去，标题可以先打码；调的是 `kb/related.py` 开头那几个常量。", ""]
    return "\n".join(out), {"pool": len(pool), "picked": len(picks), "with_related": found, "lines": lines, "resurfaced": old}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="kb.toml 的路径；不给就从当前目录往上找")
    ap.add_argument("-n", type=int, default=20, help="抽多少篇（默认 20）")
    ap.add_argument("--seed", type=int, default=26, help="换一个数就换一批")
    ap.add_argument("--weeks", type=int, default=4, help="看最近几周的旧收藏（默认 4）")
    ap.add_argument("--private", action="store_true", help="把私密文档也算进来（默认不算）")
    ap.add_argument("--out", default="quality-sample.md", help="写到哪个文件（默认 ./quality-sample.md）")
    ap.add_argument("--force", action="store_true", help="文件已经在的话覆盖")
    a = ap.parse_args()
    out = Path(a.out)
    if out.exists() and not a.force:
        sys.exit(f"{out} 已经在了：换一个 --out，或者加 --force 覆盖")
    cfg = find_config(a.config)
    state = cfg.path("state")
    if not state.is_file():
        sys.exit(f"{cfg.root} 里没有状态库（{state}）：要在中心机的知识库目录里运行")
    store = Store(state)
    try:
        text, stats = sample(cfg, store, n=max(1, a.n), seed=a.seed, weeks=max(1, min(a.weeks, 52)), private=a.private)
    finally:
        store._db.close()
    out.write_text(text, encoding="utf-8")
    print(f"写到了 {out}：抽了 {stats['picked']} 篇，“相关”{stats['lines']} 行，“旧收藏”{stats['resurfaced']} 行。")
    print("里面有真实的标题，不要贴到公开的地方。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
