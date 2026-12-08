---
qmd:
  metadata:
    doc_type: "sop"
    status: "active"
    raw_start_line: 45
    unverified_count: 2
    tech_stack: ["vLLM 0.6.3", "Qwen"]
    verified_at: "2026-11-20"
    applies_to: "vLLM 0.6.3"
    owner: "infra-team"
source_file: "deploy/vllm_qwen.md"
source_sha256: 9ad12a276f35058f3487b50e96414c74d6c5068fdd6e72dc51b2b4b59d3e77fb
enrich_version: 2.0-79c406c085
topic: "vLLM 部署 Qwen 并开启思考模式"
keywords: ["vLLM", "reasoning-parser", "思考模式截断", "CUDA out of memory", "显存不足"]
---

# vLLM 部署 Qwen 并开启思考模式

## 速查流程卡

- **适用场景**：单卡 A100 部署 Qwen 推理服务。
- **技术栈**：vLLM 0.6.3、Qwen
- **检索词**：vLLM、reasoning-parser、思考模式截断、CUDA out of memory、显存不足
- **适用版本**：vLLM 0.6.3
- **最后验证**：2026-11-20

### 前置条件
- CUDA 12.1，Python 3.10，vLLM 0.6.3

### 执行 / 排查步骤
1. 设置 `export CUDA_VISIBLE_DEVICES=0`
2. 启动服务，带 `--enable-reasoning --reasoning-parser deepseek_r1`，用 `curl http://localhost:8000/v1/models` 验证
3. 启用 `--tensor-parallel-size 2` 做多卡并行（未在原文核实：`--tensor-parallel-size`，使用前请读原文确认）
4. 升级到 vLLM 0.7.1 可修复截断（未在原文核实：`0.7.1`，使用前请读原文确认）

### 注意事项
- `CUDA out of memory` 时把 `--gpu-memory-utilization` 降到 0.85

### 常见提问
- vllm 思考内容被截断怎么办
- 显存爆了怎么调

<!-- RAW_DOCUMENT_START -->
## 原始文档（完整保留）

```yaml
status: active
verified_at: 2026-11-20
applies_to: vLLM 0.6.3
owner: infra-team
```
# vLLM 部署 Qwen 推理服务

本文说明如何在单卡 A100 上用 vLLM 部署 Qwen 模型，并开启思考模式。

## 环境要求

- NVIDIA 驱动 535 以上，CUDA 12.1
- Python 3.10
- vLLM 0.6.3

## 启动命令

```bash
export CUDA_VISIBLE_DEVICES=0
python -m vllm.entrypoints.openai.api_server \
  --model /models/qwen \
  --served-model-name qwen \
  --max-model-len 32768 \
  --gpu-memory-utilization 0.92 \
  --enable-reasoning --reasoning-parser deepseek_r1 \
  --port 8000
```

启动后访问 `curl http://localhost:8000/v1/models` 返回模型列表即成功。

## 思考模式输出被截断

如果回复在思考阶段被截断，原因是 `max_tokens` 把思考内容也算进去了。把请求里的 `max_tokens` 调到 8192 以上。

## 显存不足

报错 `CUDA out of memory` 时，把 `--gpu-memory-utilization` 降到 0.85，或把 `--max-model-len` 降到 16384。
