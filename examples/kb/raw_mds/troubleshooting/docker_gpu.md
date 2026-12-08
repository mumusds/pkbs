# 容器内看不到显卡的排查

现象：容器里执行 `nvidia-smi` 报 `command not found`，或 PyTorch 报 `torch.cuda.is_available()` 为 False。

## 排查步骤

1. 宿主机执行 `nvidia-smi` 确认驱动正常。
2. 检查是否安装 nvidia-container-toolkit：`dpkg -l | grep nvidia-container-toolkit`。
3. 检查 `/etc/docker/daemon.json` 是否配置了 `"default-runtime": "nvidia"`，修改后执行 `systemctl restart docker`。
4. 启动容器时加 `--gpus all`。

## 注意

重启 docker 会中断所有正在运行的容器，生产环境需要先确认窗口期。
