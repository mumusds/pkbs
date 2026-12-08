---
status: active
verified_at: 2026-11-20
applies_to: vLLM 0.6.3
owner: infra-team
---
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
