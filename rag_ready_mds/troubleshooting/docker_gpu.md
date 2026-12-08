---
qmd:
  metadata:
    doc_type: "troubleshooting"
    status: "active"
    raw_start_line: 35
    unverified_count: 0
    tech_stack: ["Docker", "nvidia-container-toolkit"]
source_file: "troubleshooting/docker_gpu.md"
source_sha256: 1034de362a0230242b5c504b2eed96566d86c91534bc3e66db70ca6c492e16b7
enrich_version: 2.0-79c406c085
topic: "容器内看不到显卡的排查"
keywords: ["nvidia-smi", "command not found", "--gpus all", "容器 GPU"]
---

# 容器内看不到显卡的排查

## 速查流程卡

- **适用场景**：容器里用不了 GPU。
- **技术栈**：Docker、nvidia-container-toolkit
- **检索词**：nvidia-smi、command not found、--gpus all、容器 GPU

### 执行 / 排查步骤
1. 宿主机执行 `nvidia-smi`
2. 检查 `/etc/docker/daemon.json` 的 `"default-runtime": "nvidia"`
3. 启动容器加 `--gpus all`

### 注意事项
- `systemctl restart docker` 会中断运行中的容器

### 常见提问
- docker 里 torch.cuda.is_available 是 False

<!-- RAW_DOCUMENT_START -->
## 原始文档（完整保留）
# 容器内看不到显卡的排查

现象：容器里执行 `nvidia-smi` 报 `command not found`，或 PyTorch 报 `torch.cuda.is_available()` 为 False。

## 排查步骤

1. 宿主机执行 `nvidia-smi` 确认驱动正常。
2. 检查是否安装 nvidia-container-toolkit：`dpkg -l | grep nvidia-container-toolkit`。
3. 检查 `/etc/docker/daemon.json` 是否配置了 `"default-runtime": "nvidia"`，修改后执行 `systemctl restart docker`。
4. 启动容器时加 `--gpus all`。

## 注意

重启 docker 会中断所有正在运行的容器，生产环境需要先确认窗口期。
