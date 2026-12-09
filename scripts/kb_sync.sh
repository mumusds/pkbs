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
# 密钥的环境变量名照 kb.toml（或 KB_CONFIG 指的那份）里 [llm.external] 的 api_key_env；
# 没配外部模型或那一项是空的就不查（比如只用本地模型）
KEY_ENV="$(python3 - "${KB_CONFIG:-kb.toml}" <<'PY' 2>/dev/null || true
import sys, tomllib
try:
    with open(sys.argv[1], "rb") as f:
        ext = tomllib.load(f).get("llm", {}).get("external", {}) or {}
except (OSError, tomllib.TOMLDecodeError):
    ext = {}
print(ext.get("api_key_env", "") if ext.get("base_url") else "")
PY
)"
if [[ "$KEY_ENV" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] && [ -z "${!KEY_ENV:-}" ]; then
  echo "需要设置 $KEY_ENV（kb.toml 的 api_key_env）：写进 ~/.config/pkbs/env，或在运行前 export" >&2
  exit 1
fi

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
