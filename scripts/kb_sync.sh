#!/usr/bin/env bash
# 知识库增量更新：拉取 → 生成流程卡 → 重建索引 → 向量 → 评测门禁
set -euo pipefail

KB_ROOT="${KB_ROOT:-$PWD}"                    # 知识库目录：默认是当前目录
HERE="$(cd "$(dirname "$0")" && pwd)"
MIN_RECALL_AT_3="${MIN_RECALL_AT_3:-0.85}"
cd "$KB_ROOT"

# 密钥从环境或 ~/.config/pkbs/env 读取，不写进脚本和仓库。
# 包名还叫 agent-kb 时这个文件在 ~/.config/agent-kb/env：新位置没有时仍然读旧的，两处都有只读新的
for envfile in "$HOME/.config/pkbs/env" "$HOME/.config/agent-kb/env"; do
  # 文件里每行是“名字=值”、不带 export（docs/DEPLOY.md 1.5），所以用 set -a 让读到的变量传给下面的 kb 和 qmd
  if [ -f "$envfile" ]; then set -a; . "$envfile"; set +a; break; fi
done
: "${OPENAI_API_KEY:?需要设置 OPENAI_API_KEY}"

if git rev-parse --is-inside-work-tree >/dev/null 2>&1 && git remote | grep -q .; then
  git pull --ff-only
fi

# 生成流程卡并更新索引。模型接口、私密文档的去向都由 kb.toml 决定：
# 私密文档只交给本地模型，输出到 rag_ready_private/（集合 private-kb）
python3 -m kb sync

qmd cleanup         # 清掉已删除文档的残留

if [ -f eval/fixture.json ]; then
  qmd bench eval/fixture.json --json > eval/bench_latest.json
  python3 "$HERE/bench_gate.py" eval/bench_latest.json "$MIN_RECALL_AT_3"
fi
