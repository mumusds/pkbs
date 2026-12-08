#!/usr/bin/env python3
"""读取 `qmd bench --json` 的结果，R@3 低于阈值时以非 0 退出，并列出未命中的问题。"""
import json
import sys

path, threshold = sys.argv[1], float(sys.argv[2])
text = open(path, encoding="utf-8").read()
data = json.loads(text[text.index("{"):])  # 跳过 JSON 之前可能出现的警告行

backend = "full" if "full" in data["summary"] else next(iter(data["summary"]))
print("后端     R@1    R@3    MRR    平均耗时")
for name, s in data["summary"].items():
    print(f"{name:<8} {s['avg_recall_at_1']:.3f}  {s['avg_recall_at_3']:.3f}  {s['avg_mrr']:.3f}  {s['avg_latency_ms']:.0f}ms")

misses = [r for r in data["results"] if r["backends"][backend]["recall_at_3"] < 1]
for r in misses:
    b = r["backends"][backend]
    print(f"未命中 [{r['id']}] 期望 {b['unmatched_expected_files'] or '排名靠后'}，实际前几名 {b['top_files'][:3]}")

score = data["summary"][backend]["avg_recall_at_3"]
if score < threshold:
    print(f"评测未通过：{backend} R@3={score:.3f} < {threshold}", file=sys.stderr)
    sys.exit(1)
print(f"评测通过：{backend} R@3={score:.3f} ≥ {threshold}")
