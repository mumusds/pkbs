# pkbs 部署指南（从零开始）

这份文档带你从一台空机器开始，部署出一套可以长期使用的个人知识库：
一台中心机负责入库和检索，其他电脑、浏览器、手机和各种编程 Agent 都接到它上面。

按顺序做第 1 到第 3 部分，就有了一套能用的单机知识库。第 4 部分以后按需要选做。

文中没有在真实环境验证过的步骤都在最后一节列出，遇到出入以 `kb doctor` 的输出为准。

本文对应 0.10.1（`kb --version` 可以查看；0.9.0 之后才有的地方标了任务号），和以前的版本不一样的地方文中注明了。从旧版本升级的，直接看 7.4 节。

---

## 0. 先决定怎么部署

### 各个部件

| 部件 | 作用 | 装在哪里 |
|---|---|---|
| `kb` | 入库、检索、服务、网页，全部命令 | 每台机器 |
| QMD | 建索引、查找 | 中心机；用 Git 镜像的机器也要装 |
| 外部模型接口 | 清洗、分类、写流程卡 | 不用装，填地址和密钥 |
| Ollama + 本地模型 | 只处理私密内容 | 中心机，或家里另一台自己的机器（可选） |
| `kb serve` | 对外的唯一入口：接口、网页和 MCP | 中心机 |
| 浏览器扩展 | 一键保存当前网页或选中的段落 | 浏览器（可选） |

### 选一种部署形态

| 你的情况 | 中心机放哪里 | 其他设备怎么连 | 看哪几节 |
|---|---|---|---|
| 只有一台电脑 | 就是这台电脑 | 不需要 | 1、2、3 |
| 家里有一台常开的机器 | 家里那台 | Tailscale | 1–5，网络选 4.1 |
| 用云服务器 | 云服务器 | 域名 + HTTPS，或 Tailscale | 1–5，网络选 4.2 或 4.1 |

有私密内容（证件、合同、财务等）并且中心机在云服务器上时，本地模型建议装在家里的机器上，见 2.6。

### 机器要求

| 角色 | 最低要求 |
|---|---|
| 中心机（不跑本地模型） | 2 核、4 GB 内存、10 GB 磁盘。语义检索的向量模型约 640 MB，常驻时占几百 MB 内存 |
| 备份 | 最好有另一块盘、网络盘或另一台机器放备份，见 7.1 |
| 跑本地模型的机器 | `qwen3.5:9b` 需要 8 GB 以上显存，或 16 GB 以上内存的 Mac；更弱的机器用 `qwen3.5:4b` |
| 其他电脑（在线查询） | 能运行 Python 3.11 即可 |
| 其他电脑（Git 镜像） | 另需 Node 22、Git，生成向量时多占约 1 GB 磁盘 |

系统：Linux 和 macOS。Windows 没有测试过，建议在 WSL 里部署。

---

## 1. 在中心机上安装

### 1.1 基础软件

需要 Python 3.11 以上、Node 22 以上、Git。

```bash
python3 --version      # 3.11 以上
node --version         # v22 以上
git --version
```

缺哪个装哪个。Ubuntu / Debian：

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git curl
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
```

macOS（已装 Homebrew）：

```bash
brew install python@3.12 node git
```

### 1.2 安装 QMD

```bash
npm install -g @tobilu/qmd
qmd --version
```

### 1.3 安装 kb

包在 PyPI 上（<https://pypi.org/project/pkbs/>，0.10.0 起）。找一个固定位置放它的虚拟环境（下面用 `~/pkbs`，这是程序目录）。
知识库的数据放在另一个目录（下面用 `~/kb`），两者分开。

```bash
mkdir -p ~/pkbs && cd ~/pkbs
python3 -m venv .venv && . .venv/bin/activate
pip install "pkbs[all]"            # [all] 带上网页、PDF、Word 的转换库和保险箱用的加密库
kb --version
```

**从源码装**（要用浏览器扩展、验收脚本、自带的测试，或者要装还没发版的改动时）：`git clone https://github.com/mumusds/pkbs ~/pkbs`，
或者从仓库的 Releases 页下载那一版的“Source code (zip)”（解开是 `pkbs-<版本>/`，改名成 `~/pkbs`），然后在那个目录里同样建虚拟环境，把上面第三行换成 `pip install ".[all]"`。
两种装法装出来的 `kb` 一样，后文的路径（`~/pkbs/.venv/bin/kb`）也一样。

用了虚拟环境后，`kb` 命令在 `~/pkbs/.venv/bin/kb`。为了在任何终端里都能直接用，建一个链接：

```bash
mkdir -p ~/.local/bin && ln -sf ~/pkbs/.venv/bin/kb ~/.local/bin/kb
```

确认 `~/.local/bin` 在 `PATH` 里（`echo $PATH`）。

**其他装法。** 配置模板、Agent 规则、流程卡生成工具都在安装包里，所以还可以：

```bash
pipx install "pkbs[all]"                      # 让 pipx 管理虚拟环境，kb 直接进 PATH
```

```bash
pip download "pkbs[all]" -d pkbs-offline       # 把安装包和它的依赖都下到一个目录里，拿到不能上网的机器上：
                                               # pip install --no-index --find-links pkbs-offline "pkbs[all]"
```

这样装的话，后文服务文件里的 `~/pkbs/.venv/bin/kb` 要换成 `which kb` 查到的实际路径。
按包名装的没有源码目录。源码有这些用处：浏览器扩展从 `~/pkbs/extension` 加载（5.3 写了没有源码时怎么拿），`~/pkbs/scripts/` 里的验收和抽样脚本（8.0、10.1 写了怎么单独下载），以及运行自带的测试。

---

## 2. 建立并配置知识库

### 2.1 初始化

```bash
kb init ~/kb --admin-token web
```

它会建好目录、`kb.toml`、给 Agent 的规则文件（`AGENTS.md`、`CLAUDE.md`、`.claude/skills/`）、
QMD 索引和两个集合（普通文档、私密文档），并打印一个管理令牌。
**令牌只显示这一次**，先存进密码管理器，第 3.3 节登录网页要用。

让 `kb` 在任何目录下都能找到这个知识库（写进 `~/.bashrc` 或 `~/.zshrc`）：

```bash
export KB_CONFIG=~/kb/kb.toml
```

### 2.2 外部模型接口

编辑 `~/kb/kb.toml` 的 `[llm.external]`。任何 OpenAI 兼容的接口都可以：

```toml
[llm.external]
base_url     = "https://dashscope.aliyuncs.com/compatible-mode/v1"
api_key_env  = "OPENAI_API_KEY"      # 密钥所在的环境变量名，不是密钥本身
model        = "qwen-plus"
vision_model = "qwen-vl-plus"        # 识别图片和扫描件；留空则不支持这两类
```

### 2.3 密钥

密钥只放在环境变量里，不写进 `kb.toml`。建一个只有自己能读的文件：

```bash
mkdir -p ~/.config/pkbs && touch ~/.config/pkbs/env && chmod 600 ~/.config/pkbs/env
```

用编辑器打开 `~/.config/pkbs/env`，写入（每行一个，等号两边不留空格，不加 `export`）：

```
OPENAI_API_KEY=你的密钥
GITHUB_TOKEN=可选，只读令牌，用于收藏 GitHub 项目时不被限速
```

没有密钥时 kb 不会向外部接口发任何东西：存整页、文件和笔记会直接失败，原因里写着哪个环境变量是空的；`kb serve` 启动时和 `kb doctor` 也会说。收藏网址、备忘、提醒、保险箱和查找不受影响。模型在自己的机器上（本机、内网或 Tailscale 地址）时不需要密钥。

让终端也加载它（写进 `~/.bashrc` 或 `~/.zshrc`）：

```bash
set -a; . ~/.config/pkbs/env; set +a
```

### 2.4 分类表

`kb.toml` 末尾的 `[categories.*]` 是模型分类时唯一能选的范围。按自己的资料改：

```toml
[categories.deploy]
description = "部署与运维：模型服务、容器、显卡、环境配置"

[categories.personal]
description = "个人事务：财务、证件、合同、健康等"
local_only = true       # 这个分类只交给本地模型，不发往外部接口
```

- 说明会原样发给模型，写得越具体分类越准。
- 分类名用英文小写，定下后不要改名（文档按分类名分目录存放）。
- 以后也可以在网页后台的“分类”页里增改分类。
- 把一个已经有文档的分类改成 `local_only`：在网页上改，里面已有的文档会跟着标成私密（保存前会说有多少篇）。直接改 `kb.toml` 的话，重启 `kb serve` 时会提醒，后台“分类”页上有“标成私密”按钮，命令行是 `kb doctor --fix` 再 `kb sync`。标成私密只管以后谁看得到；这些文档当初已经交给外部模型处理过，这一点改不回来。已经推到镜像仓库的会在下一次 `kb publish` 时从仓库里删掉，但 Git 历史里还在。

### 2.5 隐私规则（有私密内容时）

三种方式都会让内容只交给本地模型，任选或并用：

1. 分类带 `local_only = true`（上一节）。
2. 入库时加 `--private`，或在网页、扩展里勾选“私密”。
3. 按路径或域名自动判定：

```toml
[privacy]
rules = [
  { glob = "*/private/*" },                  # 路径里带 private 目录的文件
  { domain = "intranet.example.com" },       # 这个站点和它的子域名的网页。只写域名：不带 https://、路径、端口
]
```

没有配置本地模型时，私密内容不会被处理，停在“私密未处理”，不会退而求其次发给外部接口。

没指明分类、也没命中规则的内容会发给外部模型。发出之前 kb 会在本机检查一遍：发现身份证号、银行卡号、密钥或密码就拦下，
不发给任何模型，等你选择“不外发”“打码后继续”“是误报”或“丢弃”（`kb release <id>`，或在网页上点按钮）。
这道检查只认格式明确的内容，不能代替上面三种方式：真正敏感的资料仍请明确标为私密。

### 2.6 本地模型（有私密内容时）

在要跑模型的机器上安装 Ollama 并下载模型：

```bash
curl -fsSL https://ollama.com/install.sh | sh      # macOS、Windows 从 ollama.com 下载安装包
ollama pull qwen3.5:9b
```

| 机器 | 模型 |
|---|---|
| 没有独立显卡，或显存、内存不足 8 GB | `qwen3.5:4b` |
| 8 GB 以上显存，或 16 GB 以上内存的 Mac | `qwen3.5:9b`（推荐） |
| 24 GB 显存，或 32 GB 以上内存的 Mac | `qwen3.5:27b` |

**模型和中心机在同一台机器上：**

```bash
kb init ~/kb --local-model qwen3.5:9b
```

**模型在家里另一台机器上（中心机是云服务器时）：**

1. 两台机器都装上 Tailscale（见 4.1），记下家里那台的 Tailscale 地址，例如 `100.64.0.7`。
2. 让家里那台的 Ollama 监听这个地址。Linux 上：

   ```bash
   sudo systemctl edit ollama
   ```

   写入下面两行，保存后 `sudo systemctl restart ollama`：

   ```
   [Service]
   Environment="OLLAMA_HOST=100.64.0.7:11434"
   ```

3. 在中心机上：

   ```bash
   kb init ~/kb --local-model qwen3.5:9b --local-url http://100.64.0.7:11434
   ```

家里那台没开机时，私密内容停在“私密未处理”；开机后在中心机上运行 `kb retry` 补做。

本地模型的地址必须是本机、内网或 Tailscale 地址，否则 `kb` 拒绝使用——这是为了防止配置写错把私密内容发到公网。

### 2.7 其余可以调的设置

下面这些都有能直接用的默认值，第一次部署可以先不管。`kb.toml` 里每一项都带说明。

| 小节 | 管什么 | 默认 | 详见 |
|---|---|---|---|
| `[pipeline] near_dup_distance` | 内容和已有文档几乎一样时进待确认 | `4`；`0` 关闭 | 3.1 |
| `[tags]`、`[tags.aliases]`（0.5.0） | 交给模型参考的已有标签个数、追加的停用词、追加的区分大小写的写法（`case_sensitive`）、手工的别名表（`"别名" = "规范写法"`）。别名成环时启动报错 | `max_candidates = 40`，其余为空；常见英文缩写已内置 | `docs/04-PIPELINE.md` 6.4 |
| `[qmd] rerank` | 语义检索后要不要用模型重排序 | `"auto"`：实测够快才用 | 3.3 |
| `[search]` | 不调用模型的排序微调（自己写的靠前，废弃、失效的靠后） | 开启 | 3.3 |
| `[refresh]` | 检查已入库网页是否更新：多久查一次、一次查多少 | 30 天、50 个 | 7.2 |
| `[backup]` | 备份放哪里、留几份、要不要自动做 | 知识库目录下、7 份、不自动 | 7.1 |
| `[fetch]` | 抓取间隔、代理、备用抓取接口；一个页面最多读多大、整次最多多久（`max_mb`、`max_seconds`） | 直连；30 MB、120 秒 | 第 9 节 |
| `[serve] max_connections`、`request_timeout` | 同时开着的连接数；一个连接上每次读写最多等几秒 | 128 个、30 秒 | 第 9 节 |

`[backup] dir` 建议现在就指到另一块盘，原因见 7.1。

### 2.8 检查

```bash
cd ~/kb && kb doctor
```

它逐项检查：依赖是否装全、目录和索引、外部模型能否连上、本地模型的六项测试（地址、连通、真实分类、
私密样例、长文档是否被截断、识图）。每一项失败都附带处理办法，全部通过再往下做。
想对外部模型也做一次真实调用，加 `--external`（会产生很少的费用）。
刚建好的库会有一条“还没有备份”的提醒，做完 7.1 节就没有了。

---

## 3. 第一次入库和查找

### 3.1 入库

```bash
kb add https://docs.python.org/3/library/venv.html     # 网页
kb add ~/notes/某篇笔记.md ~/Downloads/手册.pdf          # 文件
kb add ~/notes                                          # 整个目录
kb add ~/证件/合同.pdf --private                         # 私密
kb status                                               # 看结果和待确认队列
```

质量评分低、分类把握不足、含可疑指令，或内容和库里已有的某篇几乎一样的文档会进“待确认”，不进索引：

```bash
kb approve <id>                    # 确认入库
kb approve <id> --category dev     # 换个分类再入库
kb approve <id> --reject           # 丢弃
```

待确认的多了，在网页后台的列表里勾选后可以一次确认、丢弃或换分类。

几种会重复遇到的情况：

- **同一个网址再存一次**：内容没变就跳过；变了就覆盖，文档头部记下最近 5 个旧版本的日期和原件文件名（原件都留在 `sources/` 里）。
- **只存网页里选中的一段**（浏览器扩展）：单独成一篇，标题带“（节选）”，和整页那篇互不覆盖。
- **内容高度相似**（同一篇文章的转载、换了网址的同一页）：进待确认，原因里写着和哪一篇相似，由你决定留哪个。
  判定偏保守，只拦几乎一样的；不想要这道检查就把 `near_dup_distance` 设为 `0`。

### 3.2 建索引并查找

```bash
kb sync                    # 生成流程卡，更新 QMD 索引和向量
kb find "虚拟环境"
kb read <结果里的引用>
```

第一次 `kb sync` 会下载向量模型（约 640 MB）。下载不动时换镜像源再试：

```bash
HF_ENDPOINT=https://hf-mirror.com kb sync
```

同步时间长（要调用模型写流程卡、生成向量）也不耽误别的：同步期间照样可以 `kb add`、查找和在网页上操作，
新入库的文档由下一次同步带上。

### 3.3 启动服务和网页

```bash
kb serve
```

浏览器打开 `http://127.0.0.1:8765`，用 2.1 节的管理令牌登录。首页一个输入框：默认是查找；
点左边的加号（或 `Ctrl+I`）切到添加，粘贴链接、写笔记或拖入文件，在下方确认后点“添加”。输入 `/` 可以调出命令。通过 `kb serve` 提交的内容会在空闲 60 秒后自动 `kb sync`，不用手动。

**语义检索和重排序。** `kb serve` 启动时会让 QMD 留在后台，语义检索（`kb find --deep`，或关键词没命中时自动改用）
不用每次加载模型。常驻 QMD 第一次启动后会实测一次“重排序”要多久：不超过 2 秒就启用，否则关闭
（没有显卡的机器上一次要十几秒，会被关掉）。结果记在 `.kb/rerank.json`，`kb doctor` 会显示当前用没用。
想固定下来，把 `[qmd] rerank` 写成 `true` 或 `false`。

除此之外，结果还会按文档自身的属性微调先后：自己写的和标题命中的靠前，标了废弃、项目已归档、
原链接失效的靠后。系数在 `[search]` 里；`rescore = false` 可以整个关掉。

**斜杠命令、提醒、保险箱（0.3 新增）。** 输入框里打 `/` 调出命令：`/开源` `/网页` `/网址` `/笔记` `/备忘` `/提醒` `/待看` `/加密` `/导入` `/最近` `/排行` `/回顾`（后两个 0.6 起），
点了加号是存，没点是搜；各命令的用法见 README“0.3：新主页和斜杠命令”。其中两项和部署有关：

- **提醒的手机通知**：在 `kb.toml` 的 `[remind]` 里填一个推送地址（Bark、ntfy、企业微信机器人等），`kb serve` 到点请求它一次。
  中心机要能访问这个地址。不填就只在网页主页上提示。推送失败会过 1 分钟、5 分钟各再试一次；地址要填最终的那个，跳转不会跟。推送经过第三方，不想让它看到内容时设 `content = "hint"`。
- **保险箱**：端到端加密，中心机只存密文。网页要通过 HTTPS 或 localhost 打开才能用（见第 4 节）；
  查看内容要在浏览器扩展（5.3 节）或命令行里，命令行需要 PyNaCl（1.3 节装的 `pkbs[all]` 已经带上；没有的话在装 kb 的那个虚拟环境里 `pip install "pkbs[vault]"`）。
  默认不允许在网页里输入主密码，原因和开关（`[vault] web_unlock`）见 README“保险箱”一节。

到这里单机部署已经完成。只在这台电脑上用的话，跳到第 6 节接入 Agent；用上一阵之后记得做 7.1 的备份和 7.3 的评测集。

### 3.4 让服务开机自启

**Linux（systemd）。** 把下面内容存为 `/etc/systemd/system/kb.service`，
其中 `你的用户名` 换成实际用户名，`PATH` 里要包含 `qmd` 所在的目录（`dirname $(which qmd)` 可以查到）：

```ini
[Unit]
Description=kb serve
After=network-online.target
Wants=network-online.target

[Service]
User=你的用户名
WorkingDirectory=/home/你的用户名/kb
EnvironmentFile=/home/你的用户名/.config/pkbs/env
Environment=PATH=/usr/local/bin:/usr/bin:/bin
Environment=TZ=Asia/Shanghai
ExecStart=/home/你的用户名/pkbs/.venv/bin/kb serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`TZ` 写你自己所在的时区。云服务器多半是 UTC：不写的话，“今天存了几篇”、存入日期、每天几点备份这些按日期算的地方都按 UTC。
网页上建的提醒不受它影响（浏览器会把自己的时区名带上，夏令时也算得对）；命令行里 `kb remind` 用的是运行命令那台机器的时区。

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now kb
systemctl status kb            # 看状态
journalctl -u kb -f            # 看日志
```

**macOS。** 最省事的办法是在“登录项”里加一个脚本，或用 `tmux` 常开一个窗口运行 `kb serve`。
要做成 launchd 服务，注意同样要把密钥和 `PATH` 写进服务的环境里。

**监视文件夹（可选）。** 想把文件拖进某个文件夹就自动入库，再加一个同样写法的服务，把启动命令换成：

```
ExecStart=/home/你的用户名/pkbs/.venv/bin/kb watch /home/你的用户名/kb-inbox --sync
```

文件夹里的子目录和某个分类同名时，里面的文件直接归到这个分类（例如放进 `kb-inbox/dev/` 的文件归到 `dev`）；别的照常由模型分类。
这个文件夹要放在知识库目录外面：知识库里的 `inbox/` 是 Agent 交草稿、等你审核的地方，`kb watch` 不接受它。
监视进程和 `kb serve` 可以同时运行，写入时会自动排队。

---

## 4. 让其他设备能访问中心机

原则：`kb serve` 默认只监听 `127.0.0.1`；QMD 和 Ollama 从不对外；
对外只有 `kb serve` 一个入口，并且要么走私有网络，要么走 HTTPS。**不要把 8765 端口用明文 HTTP 暴露到公网。**

### 4.1 Tailscale（家里的机器首选，云服务器也适用）

Tailscale 把你自己的设备连成一个私有网络，不用开放任何公网端口。

1. 中心机和每台要访问的设备都安装 Tailscale 并登录同一个账号（手机也有应用）：

   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   ```

2. 在中心机上让 Tailscale 提供 HTTPS，转发到本机的 kb：

   ```bash
   sudo tailscale serve --bg 8765
   ```

   它会给出一个 `https://<机器名>.<你的网络名>.ts.net` 的地址，只有你自己的设备能打开。
   第一次使用会提示在 Tailscale 管理后台开启 HTTPS 证书，按提示点一下即可。

3. 在 `kb.toml` 里告诉 kb 前面有代理，然后重启服务：

   ```toml
   [serve]
   host = "127.0.0.1"
   trust_proxy = true        # 登录限速按真实来源地址计算
   ```

之后所有设备都用那个 `https://…ts.net` 地址。手机的“安装到主屏幕”和分享菜单需要 HTTPS，这种方式正好满足。

不想开 HTTPS、只让电脑上的命令行连接时，也可以把 `host` 改成中心机的 Tailscale 地址（`tailscale ip -4`），
其他机器用 `http://100.x.x.x:8765`。

### 4.2 云服务器 + 域名 + HTTPS

需要一个解析到服务器的域名。用 Caddy 做反向代理，它会自动申请和续期证书。

1. 安装 Caddy（见 caddyserver.com 的安装说明），把 `/etc/caddy/Caddyfile` 写成：

   ```
   kb.example.com {
       reverse_proxy 127.0.0.1:8765
   }
   ```

   ```bash
   sudo systemctl reload caddy
   ```

2. `kb.toml`：

   ```toml
   [serve]
   host = "127.0.0.1"        # 只让 Caddy 访问
   trust_proxy = true
   ```

3. 防火墙只放行 80、443 和 SSH；8765、8182（常驻 QMD）、11434（Ollama）都不要放行。

公网可达意味着任何人都能尝试登录。kb 的保护措施是：令牌是 43 位随机串、同一来源 5 分钟内最多失败 10 次、
每个令牌每分钟限 240 次请求、可随时吊销。如果只有自己用，更稳妥的做法是云服务器也只走 Tailscale（4.1），不开公网入口。

### 4.3 只在家里局域网用

把 `host` 改成中心机的内网地址（如 `192.168.1.20`），其他设备用 `http://192.168.1.20:8765`。
没有 HTTPS，所以手机不能安装到主屏幕、不能进分享菜单，但网页、书签、命令行和浏览器扩展都能用。

---

## 5. 接入其他设备

每台设备用单独的令牌，丢了哪台就吊销哪个。在中心机上：

```bash
kb token add laptop --scope write                  # 能查、能提交
kb token add phone --scope write
kb token add reader                                # 默认只读
kb token add laptop-private --scope write --allow-private    # 还能查私密文档
kb token list
kb token revoke phone
```

也可以在网页后台的“访问令牌”里生成和吊销。

| 权限 | 能做什么 | 给谁 |
|---|---|---|
| read（默认） | 查找、阅读、列分类；经 MCP 接入 | Agent、只查不存的设备 |
| write | 另外能提交内容 | 自己的电脑、手机、浏览器扩展 |
| admin | 另外能进网页后台：确认、删改、备份、设置、令牌 | 只有自己登录网页用 |
| 加 `--allow-private` | 另外能查到私密文档 | 只给自己信得过的设备 |

### 5.1 另一台电脑：在线查询（默认方式）

```bash
# 先按 1.1 和 1.3 装好 Python 和 kb（不需要 QMD）
kb init ~/kb --client https://<中心机地址>
echo 'export KB_TOKEN=<这台设备的令牌>' >> ~/.bashrc
echo 'export KB_CONFIG=~/kb/kb.toml' >> ~/.bashrc
. ~/.bashrc && kb doctor
```

之后 `kb find`、`kb read`、`kb topics`、`kb tags`（只有列出）、`kb related`、`kb repos`、`kb links`、`kb review`、`kb add`、`kb memo`、`kb link`、`kb recent`、`kb remind`、`kb vault`、`kb status` 用法和中心机上一样，实际由中心机执行。别的命令（`kb sync`、`kb approve`、`kb token` 等）要在中心机上运行。

### 5.2 另一台电脑：Git 镜像（断网也要能查时）

中心机把普通文档导出到一个 Git 仓库，这台电脑拉下来在本机建索引。私密文档不进镜像。

**中心机上**，在 `kb.toml` 里加：

```toml
[git]
remote = "~/kb-mirror.git"     # 放在中心机上，不经过任何第三方
```

```bash
kb publish                     # 第一次手动发布；以后每次 kb sync 结束会自动发布
```

**这台电脑上**（需要 QMD、Git，并且能用 SSH 密钥免密码登录中心机）：

```bash
git ls-remote ssh://<用户名>@<中心机地址>/~/kb-mirror.git      # 先确认不用输密码就能访问
kb init ~/kb --mirror ssh://<用户名>@<中心机地址>/~/kb-mirror.git --client https://<中心机地址>
echo 'export KB_TOKEN=<令牌>' >> ~/.bashrc && echo 'export KB_CONFIG=~/kb/kb.toml' >> ~/.bashrc
. ~/.bashrc && cd ~/kb && kb pull       # 生成向量；只用关键词查找的话加 --no-embed
```

- `kb find`、`kb read`、`kb topics` 查本机副本；超过 6 小时没更新会在查找时自动拉一次，断网时继续用现有副本。
- `kb add`、`--private`、`--hub`（查刚入库还没拉取的内容）仍然经过中心机，所以同时带上了 `--client`。
- 镜像有没有发布成功、上次是什么时候，在中心机网页后台的概览里能看到，那里也有“发布镜像”按钮。
- 查询统计和检索评测（7.3）只在中心机上有：镜像机器上的查找不记进中心机的日志。
- 经常用语义检索的话运行 `kb daemon start`，让 QMD 留在后台。
- 想把仓库放在 GitHub 之类的平台上也可以，`remote` 填仓库地址即可，但必须是私有仓库——这等于把普通文档交给了那个平台。

### 5.3 浏览器扩展（Chrome、Edge、Firefox）

扩展不在 PyPI 的安装包里，要另外拿（0.10.0 对应的扩展是 0.3.12；现在是 0.3.13）：

- **Firefox**：从商店装：<https://addons.mozilla.org/firefox/addon/pkbs-收藏/>（2026-12-20 上线），点“添加到 Firefox”，以后自动更新。想用临时载入的（开发、试没发布的版本），照下面拿源码。
- **Chrome、Edge**：打开 <https://github.com/mumusds/pkbs/releases>，在那一版下面下载“Source code (zip)”，解压，里面的 `extension/` 目录就是 Chromium 版，直接加载它。Release 的附件里有 `kb-extension-chromium-<版本>.zip` 时，下载它解压也一样（0.10.1 起发版时自动挂上）。
- 有源码的：`~/pkbs/extension` 目录本身就是 Chromium 版；`make ext` 打出两个浏览器的包，在 `dist/` 里。

Firefox 的包和 Chromium 版只差清单文件（`manifest.json`）：临时载入要用 `make ext` 打出来的 `dist/kb-extension-firefox/`，或 Release 附件里的 `kb-extension-firefox-<版本>.zip`。

1. Chrome、Edge：打开 `chrome://extensions`，开启“开发者模式”，点“加载已解压的扩展程序”，选解压后的目录（或 `~/pkbs/extension`）。
   Firefox（140 及以上；平时从商店装，这里是临时载入的办法，**开发环境里没有实测过**）：打开 `about:debugging` →“此 Firefox”→“临时载入附加组件”，选解压后的 `manifest.json`；重启浏览器后要重新载入。
2. 在弹出的设置页里填中心机地址和一个 write 权限的令牌，点“保存并测试”，允许扩展访问该地址。
3. 之后点工具栏图标或按 `Alt+Shift+K` 保存当前页面；先选中文字再点，只保存选中的部分。弹窗顶部切到“网址”只收藏链接。
4. `Ctrl+Shift+9`（Firefox 是 `Alt+Shift+L`）调出一个输入框小窗口：里面是知识库的主页，用的是浏览器里网页的登录，第一次要在里面登录一次。`Alt+Shift+S` 不开弹窗直接保存选中的内容。

扩展发送的是浏览器里已经渲染好的页面，所以需要登录才能看的页面也能存。

弹窗右上角的“保险箱”打开保险箱页面：建立、解锁、查看、存入、换主密码都在这里做。
保险箱的主密码只应该在这里和命令行里输入（网页默认不接受主密码）。升级 kb 后记得在 `chrome://extensions` 里刷新扩展。

选中一段保存时，存下的是一篇独立的“节选”文档（标题带“（节选）”），不会覆盖同一网页的整页版本，
两者可以并存。节选没有可以重新抓取的来源：处理失败后不能重试，回到页面重新选中再存一次。

### 5.4 手机

前提：中心机通过 HTTPS 访问（4.1 或 4.2）。

- **安卓**：用 Chrome 打开中心机地址并登录，菜单里选“安装应用”。之后在任何应用里点“分享”→ kb，
  链接、文字、图片、PDF 会带进来，补一句备注点“添加”。
- **iPhone、iPad**：用 Safari 打开并登录，分享按钮里选“添加到主屏幕”。苹果不让网页应用进分享菜单，
  要一步存链接，按网页右上角“手机使用”里的说明建一个快捷指令或书签。

这些入口用的是浏览器里已有的登录，令牌不会写进书签或快捷指令。

手机上可以用 `/加密` 往保险箱里存、按名称找，但看不了内容（手机上没有扩展）；要看请回到电脑，
或者接受风险后打开 `[vault] web_unlock`。管理后台只做了电脑端，手机上打开会提示换电脑。

---

## 6. 接入编程 Agent

Agent 靠两样东西使用知识库：能执行 `kb` 命令，以及读到一份使用规则。

1. **命令**：在 Agent 运行的那台机器上，`kb` 在 `PATH` 里，并且设置了 `KB_CONFIG`（和客户端的 `KB_TOKEN`）。
   在终端里 `cd /tmp && kb topics` 能列出分类，就说明没问题。
2. **规则**：`~/kb/AGENTS.md` 就是规则全文（什么时候查库、怎么查、外部资料怎么对待、禁止做什么）。
   把它的内容放进各个工具的全局说明文件，Agent 在任何项目里都会遵守：

| 工具 | 全局说明文件 |
|---|---|
| Claude Code | `~/.claude/CLAUDE.md` |
| Codex CLI | `~/.codex/AGENTS.md` |
| 其他读 `AGENTS.md` 的工具（Pi Agent、DeepSeek Harness 等） | 该工具文档里指定的全局位置；或把 `AGENTS.md` 复制到具体项目的根目录 |

```bash
cat ~/kb/AGENTS.md >> ~/.claude/CLAUDE.md
mkdir -p ~/.codex && cat ~/kb/AGENTS.md >> ~/.codex/AGENTS.md
```

验证：在任意项目里问 Agent 一个只有知识库里才有答案的问题（例如“我之前存的 Redis 持久化怎么配的”），
看它是否先运行 `kb find`，并在回答里给出文档和行号。

给 Agent 用的令牌建议只读、不带私密权限：Agent 读到的内容会发送给为它提供模型的服务商。

上面是第一种接法（6.1：命令行 + 规则文件）。它适用于任何能执行 shell 的 Agent，也是功能最全的一种。

### 6.2 另一种接法：MCP

支持 MCP 的 Agent 可以把知识库直接当成工具，使用规则随连接发给它，不用再往全局说明文件里贴 `AGENTS.md`。
提供四个工具，都是只读的：`kb_topics`（列分类）、`kb_find`（查找）、`kb_read`（读流程卡或原文片段）、`kb_related`（库里和这篇相关的，0.6 起）。
入库和维护不经过 MCP。

| | 本机命令方式 | 直连中心机方式 |
|---|---|---|
| Agent 所在的机器 | 装了 kb（中心机本机，或按第 5 节接好的客户端、镜像机器） | 什么都不用装 |
| 怎么连 | Agent 启动 `kb mcp`，通过标准输入输出对话 | 访问 `https://<中心机地址>/mcp` |
| 身份 | 这台机器上 kb 的配置（客户端用它的 `KB_TOKEN`） | 请求头里的令牌，read 权限就够 |
| 私密文档 | 默认查不到；启动命令加 `--allow-private` 才行 | 默认查不到；令牌带私密权限才行 |

以 Claude Code 为例：

```bash
claude mcp add kb -- kb --config ~/kb/kb.toml mcp
```

```bash
claude mcp add --transport http kb https://<中心机地址>/mcp --header "Authorization: Bearer <只读令牌>"
```

Codex CLI 等其他工具在各自的 MCP 配置里填同样的启动命令（`kb --config ~/kb/kb.toml mcp`），或同样的地址和请求头。

注意：

- 本机命令方式下，Agent 启动的进程不一定带着你终端里的环境变量。所以命令里用 `--config` 写明配置文件；
  客户端机器还要让它拿到 `KB_TOKEN`（在工具的 MCP 配置里给这个服务加环境变量）。
- 直连方式必须走 HTTPS 或 Tailscale（第 4 节），令牌专门给 Agent 建一个：`kb token add agent`。
- 不建议给 Agent 开私密权限，理由同上：它读到的内容会发给模型服务商。
- 两种接法（6.1、6.2）可以同时存在，但同一个 Agent 用一种就够了，否则它会拿到两份重复的规则。

验证：在 Agent 里查看 MCP 服务列表，`kb` 应显示已连接并列出四个工具；再问一个只有库里才有答案的问题。

---

## 7. 日常维护

大部分维护动作在网页后台都有按钮（概览页：立即备份、检查网页更新、发布镜像、重启常驻 QMD），下面给出对应的命令。

### 7.1 备份

| 内容 | 位置 | 要不要备份 |
|---|---|---|
| 配置 | `kb.toml`、`.kb/settings.json` | 要 |
| 入库的文档 | `raw_mds/`、`review/`、`versions/`（改正文前的旧版） | 要 |
| 原件 | `sources/` | 要（重新处理时用） |
| 状态库和令牌 | `.kb/state.db` | 要 |
| 评测集 | `eval/queries.json` | 要 |
| 密钥 | `~/.config/pkbs/env` | **不在备份里**，单独妥善保存 |
| 流程卡 | `rag_ready_mds/`、`rag_ready_private/` | 备份里带着，恢复后不用重新调用模型 |
| 索引和向量 | `.qmd/` | 不用，恢复时重建 |

```bash
kb backup                          # 打包到 ~/kb/backups/，只留最近 7 份；服务运行中可以直接做
```

```bash
kb backup --out /mnt/nas/kb        # 放到另一块盘（推荐）
```

`--no-sources` 不带原件（包小很多，但以后不能重新处理；文档里存在本地的图片也在原件目录里，同样不在包里），`--keep N` 改保留份数。
清旧包按文件的修改时间，最新的留着，刚做的这一份不会被清掉。
上传之后还没处理成的文件（失败的、等本地模型的）不在包里，备份时有的话会说一句有几个；先在网页“待处理”里重试或删掉再备份。
换过保险箱主密码的话，以前做的备份里的保险箱仍然要用当时的主密码解开。

一个备份目录只给一个库用：清旧备份时按文件名认，两个库指到同一个目录会互相清掉对方的。

备份包里是整个库和状态库，不加密。包只有自己能读（0600），第一次建的备份目录也只有自己能进；放到共享的盘上时，注意那里别人能不能读。`.kb/` 同样只给自己（0.8.0 起；旧库的 `.kb/` 别人能进时，`kb doctor --fix` 可以一次收紧，`kb doctor` 会提醒运行 `chmod 700`）。

写完后会验证这个包能不能用来恢复（读得完、状态库完好、每篇文档和抽查的原件都在），最后一行是“已验证：N 个文件，M 篇文档”。
有问题时逐条列出、以非零状态退出，压缩包留着不删，旧备份这次也不清理。验证一个已有的包：

```bash
kb backup --verify ~/kb/backups/kb-backup-20261207-030000.tar.gz
```

验证还会抽查 20 篇文档（头部读得出来、代码块和入库时一样、存在本地的图片都在包里），并检查保险箱里每一条密文的形状是否完整——这一步不需要主密码，也不解密。

想确认保险箱真的解得开，加 `--vault`：

```bash
kb backup --verify ~/kb/backups/kb-backup-20261207-030000.tar.gz --vault
```

它在终端里问主密码（不显示，不能从参数或环境变量给），把包里每一条在内存里解开一遍，只告诉你“N 条都能用这个主密码解开”或哪一条解不开，不显示内容。需要 PyNaCl：按 1.3 节装了 `pkbs[all]` 的已经有，没有的话在装 kb 的那个虚拟环境里 `pip install "pkbs[vault]"`。

`--no-verify` 跳过验证。验证不等于恢复演练：下面的“恢复”至少照做一次。

备份只在开头拍状态库快照、列文件清单的那一小会儿挡住写入，打包期间照常可以入库、删改（T80）。清单列好之后才被删掉或挪走的文件不进包，结果里会说“打包期间有 N 个文件被删掉或挪走了”，包里的 `backup-skipped.json` 记着是哪些；这样的包验证照样能过。恢复一个没传完的包会报“这份备份不完整或已经损坏”，不会留下半个能用的库。

文件和状态库对不上时（手动挪过文件、恢复了旧备份、处理中途断电）：`kb doctor --layers` 列出来，`kb doctor --fix` 把能修的修掉，修不了的会写明怎么办。

让它自动做，在 `kb.toml` 里：

```toml
[backup]
dir        = "/mnt/nas/kb"   # 另一块盘或挂载的网络盘；留空是 ~/kb/backups
keep       = 7
every_days = 7               # kb serve 每 7 天自动备份一次；0 不自动
warn_days  = 30              # 超过这么久没备份，kb doctor 和网页概览会提醒
```

三点要知道：

- 备份放在 `~/kb/backups` 时和原数据在同一块盘上，硬盘坏了会一起丢。至少定期把最新一份复制到别处。
- 备份里有私密文档和令牌的哈希，存放位置的安全级别要和中心机一样。
- Git 镜像不能当备份用：它不含私密文档和原件。

**恢复演练。** 备份只有恢复过才算数。第一次做完备份后，找个空目录试一次：

```bash
kb restore ~/kb/backups/kb-backup-xxx.tar.gz /tmp/kb-restore-test --no-index
```

```bash
kb --config /tmp/kb-restore-test/kb.toml status     # 篇数对得上
```

完整的演练清单（建议每次大版本升级前、或至少每半年做一次）：

1. 在另一个目录恢复：上面的 `kb restore … /tmp/kb-restore-test`（要顺便验证能搜到，就去掉 `--no-index`，它会在那个目录里重建索引）。
2. `kb --config /tmp/kb-restore-test/kb.toml doctor --layers`：原件、抽取、文档、检索版四层逐篇核对，“四层核对”那一节没有 `[失败]` 的行。别的项和原来的库一样就行（比如原来就没配本地模型）；恢复出来的库会说“还没有做过备份”，这是对的：备份记录是打完包才写的。
3. 搜一个你确定库里有的词：`kb --config /tmp/kb-restore-test/kb.toml find "<词>"`，能找到那篇。
4. 打开一篇带图片和代码的文档：`kb --config /tmp/kb-restore-test/kb.toml read <ID> --raw`（不加 `--raw` 先读到的是流程卡），代码块完整；想看图片就在那个目录临时起一个 `kb serve --port 8799` 用浏览器看。
5. 有保险箱的话：`kb backup --verify <备份包> --vault`，输入主密码，看到“N 条都能用这个主密码解开”。`kb backup --verify` 不用在知识库目录里运行，换了机器、原来的库坏了也能查（0.7.0 要在知识库目录里）。
6. 删掉演练目录：`rm -rf /tmp/kb-restore-test`（里面有私密文档的明文，不要留着）。

`--no-index` 跳过重建索引（演练时省几分钟）。目标目录里已经有知识库时 `kb restore` 会拒绝，除非加 `--force`。加 `--force` 之前先停掉那个目录上的 `kb serve`：服务开着时恢复会被拒绝（T88；以前会写坏状态库）。

### 7.1a 回收站

删除（`kb remove`、网页上的“删除”）和丢弃（待处理里的“丢弃”）不是立刻没了：文档和它的正文旧版先移到 `.kb/trash/<ID>/`，默认留 30 天，到期由 `kb serve` 每小时的例行清理或 `kb cleanup` 清掉。

```bash
kb trash                          # 列出回收站里的东西
kb trash restore <ID>             # 放回去：回到原来的分类；原分类没了就进待处理
kb trash purge <ID>               # 彻底删掉这一条
kb trash empty --older-than 7     # 清掉删除超过 7 天的（会先列出来并询问；加 --yes 不问）
```

网页后台的“回收站”页做同样的事；删除后提示条上的“撤销”就是放回去。

- 保留天数在 `kb.toml` 的 `[trash] keep_days`（也可以在后台“系统”页里改）；设成 0 就关掉回收站，删除直接删。
- **回收站里是明文文档，而且会进备份。** 要立刻抹掉的内容（比如误存了密钥）用 `kb remove --purge <ID>`，或在回收站里“彻底删除”；真的密钥还要去换掉——之前做的备份里可能还有它。
- 回收站不进 Git 镜像、不进检索索引，查找和阅读都看不到它。
- 留存的原件（`sources/`）不随普通删除而删，放回去之后照常能重新处理；只有 `--purge` 会删原件。

### 7.2 定期任务

| 多久一次 | 命令 | 做什么 |
|---|---|---|
| 每周 | `kb refresh` | 更新收藏的 GitHub 项目的星标数、最近提交和归档状态 |
| 每周或每月 | `kb refresh --type web` | 检查已入库的网页有没有更新、原链接是否失效 |
| 每周 | `kb status` | 看有没有待确认、已拦下或失败的来源 |
| 每月 | `kb stats` | 哪些词搜不到（该补内容）、哪些文档没人碰（该清理） |
| 改配置、换模型、升级之后 | `kb eval`、`kb doctor` | 检索质量有没有变差；各项是否正常 |

**网页更新检查**一次最多查 50 个最久没查过的网页（`[refresh]` 里可调），结果有五种：

| 结果 | kb 做了什么 | 你要做什么 |
|---|---|---|
| 没有变化 | 记下检查日期 | 无 |
| 有更新 | 重新处理并覆盖，旧版本记在文档头部 | 新版本质量不够时会进待确认 |
| 链接失效 | 文档保留，标上“原链接已失效”，查找时略微靠后 | 库里这份已是唯一副本，无需处理 |
| 疑似变成提示页 | 新抓到的正文不到原来一半，不覆盖 | 打开原链接看一眼 |
| 没查成 | 网络或站点限制，下次再查 | 总是失败的站点见第 9 节 |

只有数字不同（阅读数、日期）或相差不到 80 个字的不算更新。这项检查没有内置的定时，要自己安排。

**用 cron 自动做**（`crontab -e`；路径换成自己的）：

```
KB_CONFIG=/home/你的用户名/kb/kb.toml
PATH=/home/你的用户名/.local/bin:/usr/local/bin:/usr/bin:/bin

30 3 * * 1  set -a; . $HOME/.config/pkbs/env; set +a; kb refresh              >> $HOME/kb/.kb/cron.log 2>&1
40 3 1 * *  set -a; . $HOME/.config/pkbs/env; set +a; kb refresh --type web   >> $HOME/kb/.kb/cron.log 2>&1
50 3 * * 0  kb backup                                                             >> $HOME/kb/.kb/cron.log 2>&1
```

以前用 `scripts/kb_sync.sh` 做定时同步的：这个脚本在 0.10.0 之后删掉了。没有常开 `kb serve` 的机器上，换成一行 `set -a; . $HOME/.config/pkbs/env; set +a; cd $HOME/kb && kb sync`；检索评测的门禁用 `kb eval --min-mrr 0.6`（7.3 节）。密钥文件只认 `~/.config/pkbs/env`，还放在 0.6.0 及以前那个旧位置的搬过来。

`kb refresh` 要调用模型和 GitHub 接口，所以先加载密钥文件。密钥文件按 2.3 节的格式每行是“名字=值”、不带 `export`，
所以要用 `set -a` 包起来，读到的变量才会传给 `kb`。已经在 `[backup]` 里设了 `every_days` 的，不用再加备份那一行。
这些命令和 `kb serve` 同时运行没有问题，会自动排队。

### 7.3 查询统计和检索评测

**查询统计**（网页后台“查询统计”，或命令行）：

```bash
kb stats                # 最近 30 天
```

```bash
kb stats --days 90 --top 20
```

它告诉你：查了多少次、多少次没有结果、多少次是靠语义检索兜底才找到的、平均耗时，
以及没搜到的词、搜到了但没人打开的词、最常被读的文档、长期没人碰的文档。
私密查找只计次数，查询词和读了哪篇私密文档都不写进日志（0.8.0 起；以前的版本写过，旧记录不会自动清掉）。日志在 `.kb/queries.jsonl`，是明文，不进备份和镜像，超过大小会自动截短。

**检索评测**用来回答“改了配置之后，查找是变好了还是变差了”。先攒一份样例（问题 → 应该找到的文档）：

```bash
kb eval suggest                    # 从查询日志里挑：查过并且随后读了的，就是一条样例
```

```bash
kb eval suggest --write            # 看着没问题，写进 ~/kb/eval/queries.json
```

```bash
kb eval add "redis 持久化" <文档ID>  # 手工加一条
```

有二三十条之后：

```bash
kb eval                            # 分别测关键词、自动、语义三种方式，并和上次的结果对比
```

```bash
kb eval --verbose                  # 列出没排在第 1 条的问题
```

输出里“前 5 条有”是应该找到的文档出现在前 5 条里的比例，MRR 越接近 1 说明它排得越靠前。
改 `[search]`、`rerank`、分类表，换向量模型，或升级 QMD 之后跑一次；想放进定时任务，用 `kb eval --min-mrr 0.6`，
低于这个数时命令以失败退出。评测只在中心机上做。

### 7.4 升级

```bash
kb backup                          # 先备份
```

```bash
sudo systemctl stop kb
cd ~/pkbs && . .venv/bin/activate && pip install -U "pkbs[all]"
# 从源码装的：先 git pull（或用新的源码包替换 ~/pkbs，保留 .venv），再 pip install ".[all]"
# pipx 装的：pipx upgrade pkbs
npm update -g @tobilu/qmd
cd ~/kb && kb doctor && sudo systemctl start kb
```

数据目录 `~/kb` 不用动：状态库的表结构由新版本在第一次运行时自动升级，升级前的旧库另存为
`~/kb/.kb/state.db.bak-v<版本号>`（确认没问题后可以删，`kb doctor` 会提示）。
浏览器扩展在 `chrome://extensions` 里点一下刷新。其他机器上的 kb 也一起升级：旧版本读不了新版本生成的镜像和备份。

要退回旧版本：装回旧的 kb，再把 `state.db.bak-v<版本号>` 改名回 `state.db`（旧版本不认识新的状态库，会拒绝启动）。
升级之后入库的内容不在那份旧库里，需要重新 `kb add`。

**从 0.10.0 升到 0.10.1 会变的地方：**（状态库不改版，不需要迁移，不用重算向量。升级前先 `kb backup`）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 删掉了 `scripts/kb_sync.sh`、`scripts/bench_gate.py`（T94） | 定时任务里还调着它的会失败 | 照 7.2 换成一行 `kb sync`；评测门槛用 `kb eval --min-mrr` |
| 密钥文件只认 `~/.config/pkbs/env`（T94） | 放在别处的读不到 | 挪过去 |
| `[privacy] rules` 写成带 `https://` 或路径的会报错（T96） | 以前悄悄不生效，现在每条命令都会说哪一条写错了 | 改成只写域名；`*.example.com` 可以 |
| 直接改过库里文件的文档，重抓时先留一版（T96、T97） | `versions/` 下多出几份旧文件 | 不用；不要了可以删 |
| `kb add` 不收知识库自己的目录，也跳过上一级目录里属于库的文件（T99、T101） | 以前会把库里的文档再入一遍 | 不用 |
| `kb remove` 删已经在回收站里的会报错并说怎么办（T99） | 脚本里重复删同一篇的会拿到退出码 1 | 一般不用 |
| 状态库被占着、坏了时是一行中文、退出码 1（T101） | 以前是一屏英文栈 | 不用 |
| 代码块语言识别的三条规则改了（T100、T101） | 只影响以后存的页面 | 不用；以前存的想重认用 `kb refresh` |
| 镜像客户端查找前顺手的那次拉取不再算向量（T98） | 新拉到的文档先只能按关键词找到 | 想马上能按语义找就运行一次 `kb pull` |
| 浏览器扩展 0.3.13 | Firefox 从商店装的会自己更新；Chrome、Edge 手动换 | Chrome、Edge：换成新的目录，在 `chrome://extensions` 里点刷新 |

**从 0.9.0 升到 0.10.0 会变的地方：**（状态库不改版，不需要迁移，不用重算向量；包名不变，照上面的命令装就行。升级前先 `kb backup`）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 加载 `kb.toml` 时多查几样（T91） | 写错的 `[privacy] rules`、指到库外或软链出去的 `[paths]`、当不了目录名的分类名，以前悄悄不生效，现在每条命令都会报错并说哪一行 | 升级后先运行 `kb doctor`，照它说的改 |
| `kb doctor` 列出不认识的节和键（T91） | `local-only = true` 这类笔误看得见了 | 照提示改成 `local_only` |
| 手放进“仅本地”分类目录、头部没写 `privacy` 的文件按私密算（T91） | 下一次同步时这些文件从普通索引挪到私密索引 | 不用；想公开的在头部写 `privacy: "external"` |
| `kb watch` 不接受知识库目录里的文件夹（T90） | 照旧文档监视 `inbox/` 的会报错 | 改成库外的目录，比如 `~/kb-inbox` |
| 按日期算的地方用机器的时区；提醒按浏览器的时区名算（T89、T91） | 云服务器（UTC）上“今天”的边界、每天几点备份 | 在服务的设置里加 `TZ`（3.4 节） |
| 一个库只能起一个 `kb serve`；开着服务不能 `kb restore --force`（T88） | 第二个服务起不来，会说谁占着 | 不用 |
| 同步里每一步最长 6 小时（T90） | 卡死的 `qmd` 不再一直占着同步 | 不用 |
| 备份：快照里排着的任务记成没做完；清旧包按修改时间（T91） | 恢复后不会自己重跑一遍 | 不用 |
| 打包要 setuptools 77 或更新 | `pip install` 自己会取；离线的机器要先备好 | 一般不用 |
| 许可证定为 AGPL-3.0 | 包里多了 `LICENSE` | 不用 |
| 浏览器扩展 0.3.12；Firefox 的扩展 ID 换成 `pkbs@pkbs.ai` | Chrome、Edge 照常刷新。Firefox 把它当成另一个扩展 | Firefox：卸掉旧的、装新的，地址和令牌重新填一次 |

**从 0.8.0 升到 0.9.0 会变的地方：**（状态库不改版，不需要迁移，不用重算向量；包名不变，照上面的命令装就行）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 多了 `kb doctor --fix`（T67） | 旧库的 `.kb/`、备份包别人可能读得到；旧的拦下原因里密码露着前 4 后 2 个字符 | 升级后在中心机上运行一次 `kb doctor --fix`。可以重复跑 |
| 按标签查找多了 `--tag-any`、`--tag-not`，网页上是 `#a\|b`、`-#a`（T64） | 中心机还是旧版本时，命令行、MCP、网页会提示“先升级中心机” | 中心机和各台机器一起升级 |
| 后台“标签”页：疑似重复可以翻页、全部合并有进度、全部标签可以多选（T65、T66） | 不再只列前 200 组 | 不用 |
| 开着的 `kb serve` 把头部索引留在内存里（T68） | 大库上“相关”、回顾、后台标签页快了；多占十几 MB 内存 | 不用 |
| 浏览器扩展 0.3.4：地址只写在 `srcset` 里的图片不再丢（T69） | 只影响以后存的页面 | 在 `chrome://extensions` 里点刷新；以前存的想补图要再存一次 |
| 扩展的包多了一个 `kb-extension-source-<版本>.zip`（T71） | 只有上架商店时用 | 不用 |

**从 0.7.0 升到 0.8.0 会变的地方：**（状态库不改版，不需要迁移；包名不变，照上面的命令装就行）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 标签、备注、星标数、最近提交、归档和失效标记、网址文档的更新日期不再写进检索文件（T37） | 升级后第一次 `kb sync` 整库重算向量，不调用模型；几千篇在 CPU 上要几个小时。0.4.0 以前生成、之后没变过的文档没有流程卡，会各调一次模型。这几个字段的文字搜不到了，按标签找用 `kb find --tag` | 挑个不用的时候跑一次 `kb sync` |
| 镜像里多了 `mirror.json`，放标签、备注这些（T37） | 只升级中心机时，没升级的机器上查找结果里没有星标数和备注 | 中心机和各台机器一起升级 |
| 新建的 `.kb/`、状态库、备份包只给自己（T58） | 旧库不自动改，`kb doctor` 会提醒 | 运行 `kb doctor --fix`（0.9.0 起；它把 `.kb/` 整个目录和备份包都收紧），或者照 `kb doctor` 给的 `chmod 700` 做 |
| 私密查找不再记查询词（T58） | 以前记下的不会自动清掉 | 介意的话删掉 `.kb/queries.jsonl` 里带 `"private": true` 的行 |
| 浏览器扩展 0.3.3：GitHub 文件页取整份、在线示例取全、认标签和服务器一样、记下保险箱的公钥（T30、T38、T44、T60） | 每台设备第一次用保险箱时记下中心机的公钥 | 在 `chrome://extensions` 里点刷新 |
| Firefox 的包最低要 140，清单里写明发到中心机的数据（T61） | 128–139 的 Firefox 装不上 | 升级 Firefox |
| 新的默认分类 web、data、arch、tools（T41） | 只对新建的库生效 | 想要的照着 `kb/templates/kb.toml` 加，或在后台“分类”里加 |
| 图片和表格、在线示例的代码块、标签、拦下原因的写法都改了（T33、T34、T36、T62） | 只影响以后入库或重新处理的；已入库的不变 | 想更新某一篇：`kb reprocess <ID> --mode full` 或 `kb add <网址> --force`（会调用模型） |
| `scripts/kb_sync.sh` 按 `kb.toml` 里的 `api_key_env` 查密钥（T48） | 以前写死要 `OPENAI_API_KEY` | 不用 |

**从 0.6.0 升到 0.7.0（包名从 `agent-kb` 改成 `pkbs`）：**（状态库不改版，不需要迁移）

这一节前后的命令都按新装的目录 `~/pkbs`、`~/.config/pkbs/env` 写。已经装在 `~/agent-kb` 的不用改名，把命令里的路径换回你自己的就行。

```bash
cd ~/agent-kb && . .venv/bin/activate    # 用新版本替换目录里的文件之后
pip uninstall -y agent-kb                # 先卸旧包：不卸的话新旧两个包都提供 kb 命令
pip install ".[all]"
pip list | grep -i -E "pkbs|agent-kb"    # 应当只剩 pkbs
```

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 包名 `agent-kb` → `pkbs` | `pip` 把它当成另一个包，不会自动替换旧的 | 要：先 `pip uninstall agent-kb` 再装；用 `pipx` 的是 `pipx uninstall agent-kb` 再 `pipx install` |
| 装反了：先装了 `pkbs` 再卸 `agent-kb` | 两个包装的是同一批文件，卸旧包时把它们一起删了：`kb` 命令没了，`pip list` 里却还有 `pkbs` | 在程序目录里 `pip install --force-reinstall --no-deps .` 重装一次 |
| 发版包叫 `pkbs-<版本>.zip`，解压出来的目录是 `pkbs/` | 解压到 `~` 会得到 `~/pkbs`，不会覆盖 `~/agent-kb` | 沿用旧目录的，把 `pkbs/` 里的文件复制进 `~/agent-kb`（保留 `.venv`） |
| 文档里的程序目录写成 `~/pkbs` | 旧目录照常能用 | 不用。要改名的话虚拟环境得重建（它记着绝对路径），服务文件里的 `ExecStart` 和 `~/.local/bin/kb` 的链接也要跟着改 |
| 文档里的密钥文件写成 `~/.config/pkbs/env` | `scripts/kb_sync.sh` 先读新位置，没有再读 `~/.config/agent-kb/env`；两处都有时只读新的 | 不用。要搬的话服务文件的 `EnvironmentFile` 和定时任务里的路径一起改，搬完删掉旧文件 |
| 命令 `kb`、`kb.toml`、`.kb/`、`import kb`、Firefox 扩展的 ID（当时的那个；0.10.0 换成了 `pkbs@pkbs.ai`） | 都没变 | 不用 |
| 代码块规则按真实页面修了几处（T26）：GitHub 文件页能取到整份文件；Stack Overflow 这类一问多答的长页面每个回答都留下、代码留在各自的回答里；博客园渲染后的页面语言不再认错 | 只影响以后入库的网页；已入库的不变 | 想重新整理老文档的，`kb reprocess --all --dry-run` 看一下 |
| 浏览器扩展 0.3.2 | 只改了代码块的语言判断，界面没变 | 在 `chrome://extensions` 里点刷新 |

**从 0.5.0 升到 0.6.0 会变的地方：**（状态库不改版，不需要迁移）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 删除改成先进回收站（`.kb/trash/`），30 天后自动清掉 | `kb remove`、网页和后台的删除、待处理的“丢弃”都能在 30 天内找回；磁盘不会立刻腾出来 | 要立刻腾空间或确实要抹掉的，用 `kb remove --purge`，或后台“回收站”里彻底删除（7.1a） |
| 敏感信息检查多了两类：带密码的连接串（`conn_string`）、成对的账号密码（`credential`） | 以后入库的笔记里有这两种写法会被拦下等你处理；已入库的不重查 | `kb.toml` 里没写 `scan_rules` 的不用动。**显式写了 `scan_rules` 的要手动把这两个名字加进去**，否则不查；`kb doctor` 和后台“系统”页会提醒缺了哪两条 |
| `.kb/tags.json` 换成第 2 版（多存了标题、网址、星标等头部信息） | 升级后第一次启动或第一次查询时重建一次，几千篇约几秒 | 不用 |
| 提醒：“3点”这类没写上下午的钟点按下午算（1–6 点）；写了“今天”而时间已过的不再悄悄排到明天，而是让你改 | 以前存下的提醒不变；新写的按新规则 | 不用 |
| 提醒推送失败会重试（1 分钟、5 分钟后各一次）；中心机停过的，恢复后补发并写明原定时间 | 推送通道偶尔不通时不再丢提醒 | 不用 |
| 新命令 `kb repos`、`kb links`、`kb related`、`kb review`、`kb trash`；`kb backup --verify` 多查两项，可加 `--vault` | 前四个只读，Agent 可以用；`AGENTS.md` 的禁止事项多了 `kb trash restore`、`kb trash purge`、`kb trash empty` | 已有知识库目录里的 `AGENTS.md` 不会自动更新。想要新的，从安装包的 `kb/templates/AGENTS.md` 复制过来 |
| 网页、扩展、命令行的添加请求带 `Idempotency-Key` | 网络断了重发不会存成两条（24 小时内） | 不用 |
| 浏览器扩展 0.3.1 | 只多了重发保护和共用的规则文件，界面没变 | 在 `chrome://extensions` 里点刷新 |
| MCP 多了一个只读工具 `kb_related` | Agent 可以问“库里和这篇相关的” | 不用 |

**从 0.4.0 升到 0.5.0 会变的地方：**（状态库不改版，不需要迁移）

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 入库时标签会归一（别名表、库里已有的写法优先） | 新入库的文档标签写法统一；老文档不动 | 想整理老标签的，`kb tags check` 看一下，再用 `kb tags merge` 或后台“标签”页合并 |
| 模型不能自己新增分类，只能提建议 | 拿不准分类的文档进“待确认”，建议出现在后台“分类”页 | 偶尔去后台看一眼 |
| `kb.toml` 多了 `[tags]`、`[tags.aliases]` | 不写就用默认值 | 不用 |
| 网页样式和名字换了（pkbs） | 浏览器可能还缓存着旧样式 | 升级后强制刷新一次；装成手机应用的，图标要删掉重新添加才会换 |
| 浏览器扩展 0.3.0，分 Chromium 和 Firefox 两个包 | 多了快捷键 `Alt+Shift+S`、`Ctrl+Shift+9`；`extension/manifest.json` 变成生成的文件 | 在 `chrome://extensions` 里点刷新；快捷键和别的扩展冲突时浏览器不会分配，到扩展的设置页看实际生效的键 |
| `AGENTS.md` 的禁止清单加了 `kb tags merge`、`kb tags alias` | Agent 不会自己去合并标签 | 用了自己改过的 `AGENTS.md` 的，对照模板补上 |

**从 0.3.0 升到 0.4.0 会变的地方：**

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 状态库升到第 6 版（记下每条内容是哪个令牌提交的） | 自动完成，旧库留作 `state.db.bak-v5`。升级前入库的内容没有提交者记录：被拦下的旧条目只有管理令牌能处理 | 不用 |
| 备忘不再进 Git 镜像 | 下一次发布镜像时，镜像里已有的备忘会被删掉（Git 历史里还在） | 介意历史的话重建镜像仓库 |
| 管理令牌不再自动拥有私密权限 | 没有 `--allow-private` 的管理令牌在后台看不到私密文档，也不能签发带私密权限的令牌 | 需要在后台管私密文档的，在中心机上 `kb token add <名字> --scope admin --allow-private` 重新生成 |
| 吊销令牌会同时让它的网页登录失效 | 以前同名重建令牌后旧登录会复活 | 不用 |
| 抓取时拒绝 `100.64.0.0/10`（含 Tailscale 地址） | `kb serve` 不再能抓取这些地址上的网页 | 确实要抓内网页面的，启动时加 `--allow-internal-fetch` |
| `kb.toml` 的 `[privacy]` 多了 `vision` | 不设时行为基本不变；“先在本机分类”时图片不再退给外部识图模型 | 不想让图片发给外部模型的设 `vision = "local"` |
| 入库网页时把正文图片存到 `sources/<原件>.assets/` | 磁盘占用会变大（每篇最多 40 张、30 MB）；中心机会去访问图片所在的站点 | 不想要的在 `[fetch]` 里设 `images = false` |
| 新命令 `kb reprocess` | 升级前入库的网页，代码块可以用留存的原件重新整理，默认不调用模型 | 升级后跑一次 `kb reprocess --all --dry-run` 看看，再去掉 `--dry-run` |
| 记录模型调用次数；`[llm] daily_external_calls` | 默认不限，行为不变 | 想防止意外花费的设一个上限 |
| `kb backup` 写完后自动验证 | 备份会慢一点；包有问题时命令以非零状态退出 | 定时任务里如果只看退出码，留意这一点 |
| 网页里的代码块单独提取、原样保留（需要 `lxml`） | 新入库的网页代码块不再丢换行、混进行号；通用网页的正文里现在保留图片行 | 在程序目录里 `pip install ".[web]"` 确认装了 `lxml`；`kb doctor` 会提示 |
| 每篇文档多一份抽取层 `sources/<哈希>.extract.md`；新目录 `versions/` | `sources/` 会变大一些；人改正文前的旧版留在 `versions/`（每篇最近 10 版），进备份，不进镜像 | 不用。`kb doctor --layers` 可以全查一遍 |
| 浏览器扩展升到 0.2.1（代码块在浏览器里取成纯文本） | 旧扩展照常能用，由中心机解析 | 在 `chrome://extensions` 里点一下扩展的刷新 |
| `AGENTS.md` 的禁止事项多了 `kb reprocess`，不要修改的目录多了 `versions/` | 已有知识库目录里的 `AGENTS.md` 不会自动更新 | 想要新的，从安装包的 `kb/templates/AGENTS.md` 复制过来 |
| `/share` 的上限降到 12 MB | 手机分享大文件到知识库时，改为打开网页后再添加 | 不用 |

**从 0.2.0 升到 0.3.0 会变的地方：**

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 状态库升到第 5 版（待看、提醒、保险箱） | 自动完成，旧库留作 `state.db.bak-v2` | 不用 |
| 网页主页和管理后台重做 | 首页只有一个输入框；后台只支持电脑（窗口宽 1000 像素以上） | 不用 |
| 新增内置分类 `_memo`、`_links` | 备忘和收藏的网址放在这里；备忘默认不出现在 Agent 的查找结果里 | 不用 |
| `AGENTS.md` 有更新 | 说明了 `link`、`memo` 两种类型，禁止事项里加了新命令 | 把新的 `AGENTS.md` 复制到各项目（或重新 `kb init` 生成后对比） |
| 内容安全策略加了 `'wasm-unsafe-eval'` | 保险箱的加密库是 WebAssembly；前面有反向代理并且自己另加了 CSP 的要同步放开 | 一般不用 |
| 浏览器扩展升到 0.2.0 | 多了保险箱页面 | 在 `chrome://extensions` 里刷新 |
| `kb.toml` 多了 `[remind]`、`[vault]` | 旧文件里没有也能用，取默认值（不推送；网页不能解锁） | 要用时照 3.3 节加上 |
| 新的可选依赖 `vault`（PyNaCl） | 只有在命令行里用 `kb vault` 才需要 | `pip install ".[vault]"` |

**从 0.1 升到 0.2.0 会变的地方：**

| 变化 | 影响 | 要不要动手 |
|---|---|---|
| 状态库升到第 2 版 | 自动完成，旧库留作 `state.db.bak-v1` | 不用 |
| `rerank` 的默认值变成 `"auto"` | 只影响没写这一项的 `kb.toml`；写了 `true`/`false` 的照旧 | 想用自动判断就改成 `"auto"` |
| 新增按文档属性微调排序 | 结果先后会有小变化（自己写的靠前，废弃的靠后） | 不想要就加 `[search]` 并设 `rescore = false` |
| 新增相似内容检查 | 之后入库的转载、重复页会进待确认；已入库的不受影响 | 不想要就在 `[pipeline]` 里设 `near_dup_distance = 0` |
| 流程卡生成工具改用安装包里的那份 | `~/kb/tools/` 里的副本不再生效，以前改过它的要另行处理 | 没改过就不用 |
| 写入和同步分成两把锁 | 同步期间可以入库了 | 不用 |
| `kb.toml` 多了 `[refresh]`、`[backup]`、`[search]` | 旧文件里没有也能用，取默认值 | 要调时照 2.7 节加上 |

升级后建议做三件事：`kb doctor`；`kb backup` 并按 7.1 设好备份位置；`sudo systemctl restart kb` 后等常驻 QMD 完成那一次重排序实测。

### 7.4a 换了嵌入模型或升级 QMD 之后

向量（语义检索用的）是嵌入模型算出来的，换了模型，旧向量和新向量不能混着比。kb 自己不管向量：`kb sync` 和 `kb pull` 只是依次运行 `qmd update` 和 `qmd embed`，后者默认只给新增和改过的文档算向量。所以这两种情况下要手动让它全部重算一遍：

- 换了 QMD 用的嵌入模型；
- 升级 QMD 后，它的发布说明里提到向量或索引格式变了（没提到就不用）。

做法（在中心机上，知识库目录里）：

```bash
sudo systemctl stop kb             # 或先 kb daemon stop，免得常驻 QMD 占着索引
```

```bash
qmd embed -f                       # 全部重新生成向量
```

```bash
sudo systemctl start kb
```

- `qmd --help` 里 `embed` 一行列了 `-f` 和 `-c <集合名>`，但没有逐项解释；这里按“强制全部重算”理解，**没有实测过换模型的全过程**。动手前先看一眼 `qmd embed --help`。
- `-f` 不管用时的退路：删掉集合再建。`qmd collection remove tech-kb`、`qmd collection remove private-kb`（集合名以 `kb.toml` 的 `[qmd]` 为准），然后在知识库目录里重新运行 `kb init`（它会把集合加回来，不动已有的文档和配置），再 `kb sync`。
- 要多久：和文档数量成正比，没有显卡时一万篇可能要几十分钟到几小时。`qmd embed` 默认一次最多跑 30 分钟（`--timeout <分钟>`，0 表示不限），被截断了再跑一次会接着做。
- 做完跑一次 `kb eval`，和之前的基线比一比（7.3）。
- 镜像客户端各自有自己的索引：每台上也要 `qmd embed -f`，或删掉知识库目录里的 `.qmd/` 和 `.kb/mirror-state.json` 后重新 `kb pull`（只删 `.qmd/` 不够：`kb pull` 看到镜像没变就不重新生成向量）。在线客户端不用管。

### 7.4b 把程序目录放进 Git

**只对从源码装、并且打算自己改代码的有意义。** 按包名装的跳过这一节（`~/pkbs` 里只有虚拟环境，别把它放进 Git）：升级是 `pip install -U`，回退是 `pip install "pkbs==<旧版本>"`。用 `git clone` 拿的源码本来就在 Git 里，也不用做。

从源码包解压出来的程序目录（`~/pkbs`，不是知识库目录 `~/kb`）可以放进一个**私有** Git 仓库：升级、回退、自己改代码都有据可查。

```bash
cd ~/pkbs && git init && git add -A && git commit -m "pkbs 基线"
```

- `.gitignore` 已经排除了 `.kb/`、`build/`、`dist/`、缓存和压缩包；**不要**把知识库目录、`~/.config/pkbs/env`、令牌放进去。
- 推到 GitHub 的话，仓库里带的 `.github/workflows/ci.yml` 会在每次提交后自动跑全部测试、检查生成的副本和来源是否一致、打包并在全新环境里装一遍。别的托管平台照着它写一份即可。
- 这和 `[git] remote` 的“文档镜像”是两回事：那个仓库放的是检索版文档，给其他机器拉取用。

### 7.5 迁移到另一台机器

在新机器上做完第 1 节，把最新的备份文件复制过去，恢复密钥文件（`~/.config/pkbs/env`，它不在备份里），然后：

```bash
kb restore kb-backup-xxx.tar.gz ~/kb    # 解开备份并重建索引（生成向量要几分钟）
```

```bash
cd ~/kb && kb doctor
```

再照 3.4 节装好服务。令牌保存在状态库里，迁移后继续有效；其他设备只需要改中心机地址。
做备份那一刻还在排队、正在做的任务，恢复后记成“没做完”，不会自己重跑：在网页“待处理”里看一眼，要的话重新提交。
`[paths]` 里的数据目录必须真的在知识库目录里面，不能是指到别的盘的符号链接；想换盘就把整个知识库目录搬过去。
新机器上的 kb 版本不能比生成备份的那台旧。

---

## 8. 验收清单

### 8.0 先跑一遍自动验收

装好之后先跑这一条，几十秒出一份报告（第一次要下载 QMD 的向量模型，约 640 MB，会慢一些）：

```bash
cd ~/pkbs && . .venv/bin/activate
python3 scripts/acceptance.py --config ~/kb/kb.toml --out ~/pkbs-accept.md
```

按包名装的没有 `scripts/` 目录。这个脚本只有一个文件、只用标准库，单独下下来用装了 kb 的那个 Python 跑就行：

```bash
cd ~/pkbs && curl -fsSLO https://raw.githubusercontent.com/mumusds/pkbs/main/scripts/acceptance.py
```

```bash
~/pkbs/.venv/bin/python acceptance.py --config ~/kb/kb.toml --out ~/pkbs-accept.md
```

- **不碰你的知识库**：它另建一个临时目录，自带几篇样本，跑完就删。索引也建在临时目录里，不动全局的 QMD 索引。
- `--config` 指你的 `kb.toml`，只读其中的 `[llm.external]` 和 `[remind]`：用你配的模型把样本清洗、分类一遍，往你配的推送地址发一条“测试推送”。密钥所在的环境变量要先设好（和平时运行 `kb` 一样，比如 `set -a; . ~/.config/pkbs/env; set +a`）。不带 `--config` 就只做不需要模型的部分。
- 它依次做十四件事：环境、新建知识库、不调用模型入库（代码块逐字符核对）、模型入库、带密码的内容被拦下、备忘和网址、流程卡和索引、关键词查找、语义检索、浏览类命令（相关、回顾、排行、标签）、起服务走一遍 HTTP、备份验证恢复、提醒和推送、体检。
- 每一步是通过、失败或跳过。**跳过不算失败**（没装 `qmd`、没配模型、没配推送都只是跳过）；失败的会写原因和下一步怎么查。退出码只看有没有失败。
- 报告里没有密钥、令牌和完整的接口地址，也没有你知识库里的内容，可以直接发给开发者。
- 常用的开关：`--no-deep` 跳过语义检索，`--no-qmd` 不建索引，`--only serve,backup` 只跑几步，`--keep` 留着临时目录自己看。

它替不了的：真实手机、浏览器扩展、Tailscale 和 HTTPS、开机自启、你自己的库上“相关”的质量（10.1）。这些照下面的清单手工看。

### 8.1 手工清单

- [ ] `kb doctor` 没有失败项
- [ ] `kb add` 一个网页和一个文件，`kb status` 显示已入库
- [ ] `kb sync` 后 `kb find` 能找到，`kb read` 能读出流程卡
- [ ] 有私密内容：`kb add --private` 的文档能入库，`kb find` 找不到它，`kb find --private` 能找到
- [ ] 断开本地模型后再提交私密内容，状态是“私密未处理”而不是被外部模型处理
- [ ] 提交一篇含（示例）身份证号或密钥的笔记，状态是“已拦下”；选“打码”后入库的文档里看不到原文
- [ ] 同一个网址存两次，第二次显示内容没有变化；把同一篇文章换个文件名再存，进了待确认并写着和哪篇相似
- [ ] `kb sync` 运行期间在另一个终端 `kb add` 能马上完成
- [ ] `kb backup` 生成了备份；按 7.1 在空目录里恢复演练过一次；备份位置不在数据所在的那块盘上
- [ ] `kb doctor` 显示了重排序的状态（启用，或因太慢而关闭）
- [ ] `kb refresh --type web --limit 3` 能跑完并给出结果统计
- [ ] 用了一两周后：`kb stats` 有数据，`kb eval suggest --write` 攒出了样例，`kb eval` 能跑出一份基线
- [ ] （从源码装的才有）在 `~/pkbs` 下运行 `python3 -m unittest discover -s tests` 全部通过（0.3.0 是 98 项，0.4.0 是 307 项，0.5.0 是 539 项，0.6.0 是 688 项，0.7.0 是 723 项，0.8.0 是 1032 项，0.9.0 是 1136 项，0.10.0 是 1505 项，其中 97 项浏览器测试要设 `KB_E2E=1` 并装了 Node 的 Playwright 才跑，否则跳过；没装 PyNaCl 或 Node 时保险箱的几项也会跳过）
- [ ] `systemctl status kb` 正常，重启机器后服务自动起来
- [ ] 另一台设备能用自己的令牌登录网页；吊销该令牌后立刻失效
- [ ] 从公网直接访问 `http://<服务器地址>:8765` 打不开
- [ ] Agent 在别的项目目录里会先 `kb find` 再回答内部问题
- [ ] 用 MCP 接入的 Agent 能看到 `kb_topics`、`kb_find`、`kb_read`、`kb_related` 四个工具，并且查不到私密文档

---

## 9. 常见问题

**存页面时说“没有外部模型的密钥”**：启动 `kb serve`（或运行 `kb add`）的那个环境里，`kb.toml` 的 `api_key_env` 指的环境变量是空的。照 2.3 设好再重启服务；用 systemd 的看 3.4 里 `EnvironmentFile` 那一行。内容没有发出去，设好后重新存一次。

| 现象 | 原因和处理 |
|---|---|
| `找不到 kb.toml` | 没有设置 `KB_CONFIG`，或不在知识库目录下 |
| 服务里能启动，但查找报“找不到 qmd 命令” | 服务的 `PATH` 不含 `qmd` 所在目录，改 3.4 节服务文件里的 `PATH` |
| 入库时报密钥错误，终端里却正常 | 服务没有读到密钥文件，检查 `EnvironmentFile` 路径和文件格式（不要带 `export` 和引号） |
| `kb find` 找不到刚入库的文档 | 命令行入库后要 `kb sync`；通过网页提交的要等空闲 60 秒自动同步 |
| `kb doctor` 说状态目录或备份目录别的用户也能进 | 库是 0.8.0 以前建的。运行 `kb doctor --fix`：`.kb/` 和备份包改成只有自己能读，文档目录不动 |
| 被拦下的文档，原因里密码露着前 4 个和后 2 个字符 | 0.8.0 以前写下的原因。在中心机上运行 `kb doctor --fix`，换成只露第 1 个字符；只改这句话，不重新处理文档 |
| 文档停在“待确认” | 质量或分类把握不够，或含可疑指令。`kb status` 看原因，`kb approve` 处理 |
| 待确认的原因是“与已有文档《…》内容高度相似” | 同一内容的转载或换了网址。想留就 `kb approve`，不留就 `--reject`；总是误判就调小或关掉 `near_dup_distance` |
| 存了选中的一段，整页那篇不见了 | 不会发生：节选是另一篇，标题带“（节选）”。在网页后台“全部内容”里按标题找 |
| 重试节选时提示“保存时的内容已经不在了” | 节选没有可重新抓取的来源，回到网页重新选中再存 |
| 文档停在“已拦下” | 内容里有证件号、密钥或密码，没有外发。`kb release <id>` 或在网页上选择处理方式 |
| 同一个意思的标签有好几种写法（0.5.0） | `kb tags check` 列出疑似重复的；`kb tags merge <旧>… --to <新>` 合并，之后入库的旧写法自动归过去 |
| 存错了、分错了类 | `kb remove <id>`、`kb move <id> <分类>`、`kb edit <id>`，或在网页后台“全部内容”里操作 |
| 命令提示“… 正在…，请稍后再试” | 另一个 kb 进程在做同类的事，提示里写着是谁。入库、确认、删改互相排队；`kb sync`、`kb publish` 互相排队；这两类之间互不影响。等它做完再试 |
| 删除或移动后提示“索引正在同步，这次改动还没有反映到索引里” | 改动已经生效，只是索引要等这次同步结束。之后再运行一次 `kb sync` |
| 启动时报“状态库是更新版本的 kb 建的” | 这台机器上的 kb 比数据旧（多半是升级后又装回了旧版）。装回新版本，或按 7.4 用 `.bak` 文件退回 |
| `kb restore` 报“已经有一个知识库” | 目标目录里已经有 `kb.toml`。换个空目录，确实要覆盖才加 `--force` |
| `kb serve` 报“这个知识库已经有一个 kb serve 在运行” | 同一个知识库目录只能起一个服务（T88）。看看是不是 systemd 里已经起了一个，又在终端里手工起了一次 |
| `kb restore` 或 `kb pull` 报“是更新版本的 kb 生成的” | 先升级这台机器上的 kb |
| 查找结果里某篇标着“原链接已失效” | `kb refresh --type web` 发现原网页没了。库里这份是唯一副本，内容照常可用 |
| `kb refresh --type web` 说某页“疑似变成提示页” | 新抓到的内容不到原来一半（常见于需要登录或被限制）。没有覆盖；用浏览器扩展重新保存一次即可 |
| 文档停在“私密未处理” | 本地模型没配置或没开。恢复后运行 `kb retry` |
| 本地模型处理长文档结果残缺 | 上下文被截断。`kb doctor` 的长文档测试会指出，按提示调 `num_ctx` |
| 语义检索很慢 | 确认常驻 QMD 在运行（`kb daemon status`）。`rerank` 写死成 `true` 且没有显卡时每次要多等十几秒，改回 `"auto"` |
| 换了显卡或机器后重排序还是关着 | 实测结果记在 `.kb/rerank.json`。删掉它再重启常驻 QMD（`kb daemon stop && kb daemon start`，或网页上的“重启常驻 QMD”）会重测 |
| 升级后同一个词的结果顺序变了 | 0.2.0 起按文档属性微调排序。用 `kb eval` 看整体是好是坏；要还原就设 `[search] rescore = false` |
| `kb stats`、`kb eval suggest` 没有数据 | 它们读中心机的查询日志。刚部署、或查找都发生在镜像机器上时是空的 |
| MCP 连接返回 401 | 令牌不对或已吊销；请求头要写成 `Authorization: Bearer <令牌>` |
| MCP 里查不到私密文档 | 设计如此。本机命令方式加 `--allow-private`，直连方式换带私密权限的令牌 |
| Agent 里 `kb` 这个 MCP 服务启动失败 | Agent 的环境里找不到 `kb` 或配置。命令写绝对路径并带 `--config`，客户端机器还要给它 `KB_TOKEN` |
| `kb doctor` 提醒没有备份或备份太旧 | 运行 `kb backup`，或在 `[backup]` 里设 `every_days` |
| 网页上提交时报“请求来源不被接受” | 反向代理改写了 Host。让代理原样转发 Host（Caddy 和 tailscale serve 默认如此） |
| 手机上没有“安装应用” | 不是 HTTPS 访问。网页“手机使用”里会提示 |
| `kb pull` 卡住后失败 | Git 在等密码。配置 SSH 密钥，先让 `git ls-remote <地址>` 免密码通过 |
| 入库失败，原因是“页面超过 30 MB，没有抓完”或“120 秒还没传完” | 页面太大或对方传得太慢。确实要收的，在 `[fetch]` 里调大 `max_mb`、`max_seconds`，或用浏览器扩展保存 |
| 浏览器或客户端偶尔得到 503“服务器正忙，连接太多” | 同时开着的连接到了上限。设备多的话把 `[serve] max_connections` 调大；前面有反向代理时看它是不是开了太多空闲连接 |
| `kb doctor` 说“有任务排了 N 分钟还没开始” | `kb serve` 没在跑，或它的日志里在反复出现“后台线程出错”（状态库被别的程序占着、盘满）。解决之后它自己接着做，重启也可以 |
| 抓取某些网站总是失败 | 被限制了。在 `[fetch]` 里配置代理或备用抓取接口；或用浏览器扩展保存 |
| 向量模型下载不动 | 设置 `HF_ENDPOINT=https://hf-mirror.com` 后再运行 `kb sync` 或 `kb pull` |

---

## 10. 这份文档里没有实测过的部分

开发环境是一台没有显卡、不能安装系统服务的 Linux 容器，以下内容是按各软件的文档写的，没有实际跑过：

- Ollama 和真实的本地模型（入库流程是用模拟的模型接口测试的）。真实的外部模型：2026-12-09 用 8.0 的验收脚本在 DeepSeek 上跑通过一次（两篇样本的清洗、分类、打标签，加 `kb doctor --external`），别的服务商和识图模型没有试；清洗和分类的质量要看你自己的内容
- 真实的 `qmd`：同一天用 8.0 的脚本跑通过（qmd 2.9.0，项目内索引、关键词查找、语义检索、经 HTTP 查找），库里只有 4 篇样本；大库上的检索质量和速度没有试
- systemd 服务文件、macOS 自启动
- Tailscale、Caddy 和公网 HTTPS
- 经 SSH 或托管平台的 Git 镜像（只测过本机路径的仓库）
- 真实手机上的安装与分享、iOS 快捷指令
- 浏览器扩展的右键菜单、Firefox、Safari
- 用 Codex CLI 等别的 Agent 接 MCP。Claude Code（2.1.341）照第 6 节的两种写法都连上了（T48，在一个临时的库上，只做了连接和握手，没有让它真的查）；协议本身用官方 MCP 客户端库验证过
- 7.2 节的 cron 写法；`kb.toml` 里 `every_days` 的自动备份只验证了触发逻辑，没有连续运行多天
- 有显卡的机器上重排序的自动启用（这里实测每次约 17 秒，走的是“自动关闭”这一支）
- 从真实的 0.1 部署升级（状态库升级是用测试里造的旧库验证的）
- Windows
- 提醒推送到真实的 Bark、ntfy、企业微信、钉钉、飞书（只对本机搭的接收端测过通用格式）
- 保险箱：Firefox 和 Safari；真实手机上的存入；真实的 Caddy/Nginx 和正式证书（经 HTTPS 反向代理的存入和解锁，
  是用本机一个自签名证书的转发脚本测的）；Argon2id 在低内存手机浏览器上的表现（只有打开 `web_unlock` 才会在手机上用到）
- 真实的浏览器书签导出文件、整个文件夹的上传
- 0.9.0 新增的部分（按先后排好的做法在 `docs/14-VERIFY.md`）：
  - 发布到 PyPI：2026-12-15 发 0.10.0 时跑通了（11.1）；0.10.1 走同一条路
  - Firefox：商店里已经上线（0.3.12 在 2026-12-20 批准，0.3.13 在 2026-12-21 放行）；开发环境里仍然没有在真实的 Firefox 里装过（11.2）
  - 后台“标签”页的疑似重复翻页、全部合并的进度、全部标签多选：只用造出来的库在无头 Chromium 里点过
  - `kb doctor --fix`：只在 Linux 上、临时的库上试过，没有在真实的旧库上跑过
  - 两万篇时的耗时：只在造出来的库上量过。在自己的机器上 `make bench`
  - 扩展 0.3.4 的 `srcset`：只用手写的页面试过，没有在真实网站上试
- 0.8.0 新增的部分（每项后面是怎么确认）：
  - 升级后第一次 `kb sync` 整库重算向量：只在试用库的副本（49 篇，CPU 上 5 分 41 秒）里走过，真实库上没有量。升级前先 `kb backup`，跑完 `kb doctor` 看有没有“还没同步到索引”
  - 旧版本的镜像客户端拉新中心机的镜像：只在测试里模拟过。先升级一台客户端，`kb find` 看结果里有没有星标数和备注
  - 浏览器扩展 0.3.3：GitHub 文件页（T30）、react.dev 的在线示例（T38）用无头浏览器在真实页面上试过；认标签（T44）、保险箱公钥（T60）只在测试里。在你日常用的浏览器里各存一页，对照原页面；保险箱存一条、`kb vault status` 的指纹和扩展里的对一下
  - Firefox 140 以上：没有真的装过（`web-ext lint` 没有错误）。临时载入或签名安装一次，看同意提示里是不是列了三样
  - 后台“标签”页（T45–T52）：只用造出来的库试过。在你的库上打开，四个数字和 `kb tags check` 对一下
  - 抓取时固定地址（T59）：只用换掉的解析和本机服务试过，没有对着真实的重绑定域名。要试就找一个交替解析到外网地址和 `127.0.0.1` 的测试域名，提交几次：每次要么被拒，要么抓到外网的内容，不能抓到中心机本机的页面
  - 文件权限（T58）：只在 Linux 上试过。升级后 `kb doctor`，按提示 `chmod 700`，再跑一次不该有这条
  - 真实模型只试过 DeepSeek：在你的机器上跑一次 8.0 的验收脚本
- 0.7.0 新增的部分（每项后面是怎么确认）：
  - 卸旧装新：没有在真的装着 0.6.0（旧包名）的机器上试过。T48 在虚拟环境里模拟过：装上 0.6.0、用它建一个库，照 7.4 换文件、卸旧装新，`pip list` 里只剩 `pkbs`，旧库照常打开；装反了顺序 `kb` 命令会没，补救写进了 7.4 的表。在你的机器上照 7.4 做完后 `pip list` 里应当只剩 `pkbs`，`kb --version` 是 0.7.0
  - 公众号、CSDN、掘金、知乎的代码块规则：没有真实页面。各存一篇带代码的文章，对照原页面逐块看代码和语言；对不上的把页面另存下来，按 `tests/samples/code/README.md` 做成样本
  - 扩展在 GitHub 文件页：0.7.0 时只取到屏幕上那几十行；0.8.0 里的扩展 0.3.3 修了（T30），用无头浏览器在真实页面上试过。没有在你日常用的、登录着的浏览器里试过，私有仓库也没试过：存一个长文件，看行数对不对
  - 耗时：只用造出来的库在一台云端机器上量过。在自己的机器上 `make bench`，和 `docs/09-TESTING.md` 第 7 节的表比
  - `scripts/quality_sample.py`：只在测试里的几篇文档上跑过，没有在真实的库上跑过（10.1）
  - `scripts/kb_sync.sh`：0.10.0 之后删掉了（T94）。它做的事现在是 `kb sync`（`kb serve` 开着时自动做）和 `kb eval --min-mrr`（7.3 节）。
- 0.6.0 新增的部分（每项后面是怎么确认）：
  - “库里相关的”和回顾里的“旧收藏”在真实库上的质量：**仍然没有看过**，测试库的理由都是造出来的。工具已经有了（T27），要在你自己的库上跑，见下面的 10.1；勾“相关”的不到一半时调 `docs/04-PIPELINE.md` 10.6 的分数和门槛
  - 几千篇时 `related`、`review`、`links`、`repos` 的耗时：T27 用造出来的 5000 篇量过，单次 0.1–0.35 秒（表在 `docs/09-TESTING.md` 第 7 节）。这里原来写的目标是 200 毫秒内，没有全部做到：每次查询都要把全库文件的修改时间比一遍，这一步就占 0.1 秒。两万篇时“相关”和“回顾”原来要 1 秒以上，T68 之后在 `kb serve` 里是 0.25 秒上下（命令行每次要多读一遍缓存文件，约 0.5 秒）。数据是随机造的，**真实库上、机械硬盘或网络盘上的耗时没有量过**：`python3 scripts/bench_scale.py --keep 目录` 可以在你的机器上重跑
  - 提醒推送的重试和迟到说明在真实的 Bark、ntfy、企业微信上的样子：只对本机搭的接收端测过。停掉中心机 15 分钟跨过一个到期时间再启动，看收到的文字
  - 两条新敏感规则（连接串、账号密码）在真实笔记上的误报率：没有真实库。挑 50 篇真实的技术笔记逐篇过一遍 `sensitive.scan`，看被拦的里有多少是误报；误报多的写法补进 `tests/vectors/sensitive.json` 再改规则
  - 真实断网时浏览器和扩展的重发：自动化里是直接把同一个请求重放一遍。手机上开飞行模式的瞬间提交一条提醒，恢复后看是否只有一条
  - 回收站：30 天自动清理只验证了“到期就删”的逻辑，没有连续运行 30 天；几个 GB 的原件进出回收站的耗时没有量
  - `kb backup --verify --vault`：只对测试里造的保险箱试过；7.1 的六步恢复演练 T48 在一个临时的库（两篇文档、一条保险箱内容）上照着走了一遍，改了文档里对不上的两处，没有在真实备份上走过
  - 0.6 的新画面（回顾、排行、网址列表、相关、回收站）：截图只有开发时对着样稿看过，没有人逐屏比对；真实手机上没有试
  - 从真实的 0.5.0 部署升级没有试过
- 0.5.0 新增的部分：
  - Firefox 的扩展包：没有在真实的 Firefox 里装过。`web-ext lint` 0.5.0 时没有运行，T48 跑过：没有错误，两条警告。T61 补上了数据收集声明、最低版本提到 140，之后还是两条警告：安卓 142 起才认这个声明（我们不声称支持安卓），`lib.js` 里写死的图标表用了 `innerHTML`
  - 扩展的工具栏按钮、右键菜单、快捷键（含全局快捷键）、权限弹窗：只在测试用的无头 Chromium 里通过直接调用处理函数验证过
  - 标签的别名表、体检阈值、“网址旁边的词认成标签”：只用人造数据测过
  - 网页和后台的新界面：截图未经人工比对；真实手机上没有试
  - 从真实的 0.4.0 部署升级没有试过
- 0.4.0 新增的部分：
  - 七个站点的代码块规则：GitHub（说明页、文件页）、Stack Overflow 和 superuser、博客园（Markdown 编辑器、SyntaxHighlighter）三站在 2026-12-08 用真实页面核对过（T26）；公众号、CSDN、掘金、知乎被登录或验证挡住，没拿到真实页面，仍然只有手写样本。核对用的是服务器端解析和测试里的扩展路径，**没有在真实浏览器里对着真实页面用扩展存过**；GitHub 文件页走扩展时只能拿到屏幕上画出来的那几十行（服务器抓取能拿到整份文件）
  - 正文图片存到本地：没有对真实的防盗链图床试过；打开“保留图片”后真实网页正文里会不会带进头像、广告图没看过
  - `kb reprocess`：没有在真实的 0.3 库上跑过，测试里的老文档是人为弄坏造出来的
  - 模型用量：真实服务商返回的 token 字段没有实测；`kb serve` 和命令行同时运行时可能少记几次
  - 备份验证：只验证包完整、状态库和文档对得上，没有真的恢复一遍；大库上要多久没测
  - 断电时“写到一半的文件不会留下”只按做法保证（先写临时文件、落盘、再改名），没有真的断电测过
  - 浏览器测试只在 Chromium 桌面尺寸下跑；手机宽度下的“历史版本”区没看

实测通过的：`kb init`、入库全流程、`kb sync`、查找与阅读、`kb serve` 和网页（桌面与模拟手机）、
浏览器扩展的页面保存、Git 镜像的发布与拉取、常驻 QMD、`kb refresh --type web`（对本机搭的测试网页）、
`kb backup` 与 `kb restore`、同步期间入库、打成安装包后在干净环境里安装和初始化、
0.3 的新主页和斜杠命令、提醒（含到期推送到本机接收端）、
保险箱（网页存入、扩展里解锁查看改密码和用恢复码重设、`kb vault` 的全部子命令、客户端机器上转发给中心机、
网页与 Python 两套实现互相解密、网页 5 分钟和扩展 15 分钟自动上锁、查看窗口 1 分钟自动关闭、公钥被换时两处的警告）、
`kb stats`、`kb eval`、MCP 的两种接法（用官方 MCP 客户端库连接并调用工具；Claude Code 只做了连接和握手，见上面 T48 那一条）。

### 10.1 在自己的库上看“相关”和“旧收藏”靠不靠谱

这件事只有你能做：要用真实的库，由人来判断。在中心机上：

```bash
cd ~/kb && ~/pkbs/.venv/bin/python ~/pkbs/scripts/quality_sample.py
```

要用装了 kb 的那个 Python（上面是 1.3 节的虚拟环境）。按包名装的没有这个脚本，先单独下下来：
`curl -fsSLo ~/pkbs/quality_sample.py https://raw.githubusercontent.com/mumusds/pkbs/main/scripts/quality_sample.py`，再把上面的路径换成 `~/pkbs/quality_sample.py`。

它从库里随机抽 20 篇，把每篇的“相关”（最多 5 条，带分数和理由）和最近 4 周回顾会挑出来的旧收藏写进 `./quality-sample.md`，每行前面有勾选位。
只读：不改文档、不调用模型、不联网、不需要 `qmd`。默认不含私密文档（要含加 `--private`）。换一批加 `--seed 2`，多抽加 `-n 50`。

打开那个文件，凭第一眼的感觉逐行勾“相关 / 不相关”“想看 / 没兴趣”，大约十分钟。怎么看结果写在文件末尾：

- “相关”里勾“相关”的不到一半：门槛太低，或者某一种理由不靠谱。看不相关的那些行理由集中在哪种。
- 抽到的文档大多“没找到相关的”，而库里明明有：门槛太高，或者标签太散（先 `kb tags check`）。
- “旧收藏”几乎都是“没兴趣”：挑的办法不对。

**这个文件里有你库里真实的标题，不要贴到公开的地方**（这个项目的仓库是公开的）。要让开发者调分数，把不相关的那几行连同理由发过去，标题可以先打码。

---

## 11. 发布（给维护者）

这一节只给仓库的维护者看：怎么把一个版本放到别人装得到的地方。用的人不需要读。
打标签、建 Release、传包、上架都要用你自己的账号，没有哪一步能让别人或者 Agent 代做。

### 11.1 发布到 PyPI

仓库里已经备好的东西：`pyproject.toml` 的元数据、PyPI 页面上显示的 `README.pypi.md`、决定源码包里放什么的 `MANIFEST.in`、打包脚本、发布流程 `.github/workflows/publish.yml`。
流程用 PyPI 的“可信发布”：GitHub 运行这个流程时向 PyPI 证明“我是这个仓库的这个流程”，PyPI 认了就收包。**仓库里和 GitHub 的设置里都不存令牌。**

**第一次要做的（只做一次）**

1. 在 <https://pypi.org> 注册账号，验证邮箱，打开两步验证（不开不能发布），把恢复码存好。<https://test.pypi.org> 是另一套账号，照样注册一遍：它是试传用的，上面的包随时可以丢。
2. 在 PyPI 上登记可信发布者。项目还不存在，所以用“待定的发布者”：登录后点右上角头像 → Publishing → Add a new pending publisher，选 GitHub，填：

   | 这一栏 | 填什么 |
   |---|---|
   | PyPI Project Name | `pkbs` |
   | Owner | `mumusds` |
   | Repository name | `pkbs` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

   在 TestPyPI 上同样登记一遍，最后一栏填 `testpypi`。
   “待定”不占名字，第一次传上去才占住。**这三步 2026-12-15 已经做完**（0.10.0 传上去了，`pkbs` 这个名字在两边都归主人的账号），留在这里作记录；以后发版只做下面的“每次发布”。
3. 在 GitHub 仓库的 Settings → Environments 里建两个环境，名字是 `pypi` 和 `testpypi`（要和上面填的一样）。想多一道保险，就给 `pypi` 加上 Required reviewers：上传之前要你点一下同意。

**每次发布**

1. 版本号、发版说明照常准备好（`pyproject.toml` 和 `kb/__init__.py` 里的版本一致，测试会查）。
2. 在本机打一遍，看包没问题：

   ```bash
   pip install build twine
   ```

   ```bash
   python3 scripts/build_release.py --pypi
   ```

   它在 `dist/pypi/` 里打出源码包和安装包，检查里面的文件和元数据，再在两个全新的环境里各装一遍、入库一篇文档。不上传。
3. 先传到 TestPyPI 试：GitHub 仓库 → Actions → publish → Run workflow，分支选要发的那个，“传到哪里”选 `testpypi`。跑完后找一个干净的环境试装：

   ```bash
   pip install -i https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ "pkbs[all]"
   ```

   （TestPyPI 上没有那些依赖，所以要带上正式的索引。）装完 `kb --version`、`kb init` 走一遍，再打开 TestPyPI 上的项目页看说明显示得对不对。
4. 没问题就正式发：打标签 `v<版本>`、推上去、在 GitHub 上建 Release 并点 Publish。Release 一发布，publish 流程自己跑，把包传到 PyPI。标签和 `pyproject.toml` 里的版本对不上时流程会停下，不传。
5. 传上去之后，在一个干净的环境里按 PyPI 项目页上写的那一行装一遍。

**传错了怎么办**

- 同一个版本号只能传一次，传上去的文件不能替换。发现问题：在 PyPI 的项目页 → Manage → Releases 里把这一版“撤回”（yank，装的时候默认跳过它，已经写死这个版本号的人还装得到），改好之后发下一个版本号（比如 0.9.1）。
- 删除也行，但删掉的版本号同样不能再用，而且别人写死的版本会装不上，所以一般撤回就够了。
- TestPyPI 上也是一个版本号传一次。想反复试，用带 `.dev1`、`.dev2` 后缀的版本号。

**许可证定了**（2026-12-15）：AGPL 第 3 版，`pyproject.toml` 里是 `license = "AGPL-3.0-or-later"`，全文在仓库根目录的 `LICENSE`，两个包里都带着。

**验证过的和没验证的**：可信发布这条链（登记、OIDC、上传）2026-12-15 发 0.10.0 时跑通过，TestPyPI 和 PyPI 各一次；之后从 PyPI 在全新的环境里装过，版本号和许可证都对。PyPI 的项目页实际长什么样，开发环境里没看过。


### 11.2 Firefox 扩展上架

仓库里备好的：

| 要用的 | 在哪 |
|---|---|
| 安装包 | `make ext` 打出的 `dist/kb-extension-firefox-<版本>.zip`（清单在压缩包最外层，直接传这个） |
| 源码包（审核的人要时才传） | 同一条命令打出的 `dist/kb-extension-source-<版本>.zip`，里面的 `BUILD.md` 写着怎么打出逐字节相同的包 |
| 名字、简介、详细说明、隐私说明、给审核人的话 | `extension/store/`（中文、英文各一份；`README.md` 里写着哪份填哪一栏） |
| 截图（三张 1280×800） | `KB_E2E=1 python3 -m unittest tests.test_e2e.ExtensionE2E.test_store_shots_and_icons` 生成在 `tests/e2e/_out/store/`，图里的地址和内容是假的 |
| 第三方库的来源 | `extension/SOURCES.md` |

**先定一件改不了的事：扩展的 ID。** 现在是 `pkbs@pkbs.ai`（`extension/manifest.firefox.json`；主人 2026-12-15 定的，以前是带旧名字的那个）。第一次提交之后它就永远是这个：换 ID 等于另一个扩展，已经装了的人收不到更新。定过不改；想改只能在第一次提交之前改。

**现状（2026-12-20）**：0.3.12 已经批准上线（<https://addons.mozilla.org/firefox/addon/pkbs-收藏/>）；0.3.13 在 2026-12-21 上传、当天放行。以后传新版本的步骤在 `docs/15-OWNER-TODO.md` 5.10。下面是第一次提交时的记录。

**（2026-12-15）**：0.3.12 已经提交到商店（在商店里列出），截图和源码包都传了。ID 从此不能改；0.3.12 这个版本号不能再传，下一次至少 0.3.13。下面第一到第四步是第一次提交时的做法，留作记录；以后只做最后的“以后发新版本”。

**第一步：在真实的 Firefox 里走一遍（提交之前）**

这个包只过了静态检查，没有在真实的 Firefox 里装过。用 Firefox 140 或更新的电脑版：

1. 地址栏打开 `about:debugging` → 此 Firefox → 临时载入附加组件 → 选 `dist/kb-extension-firefox/manifest.json`。
2. 设置页自己打开。填中心机地址和一个 write 权限的令牌，点“保存并测试”：浏览器只问那一个地址的权限；显示“已连接”。
3. 找一篇文章，点图标 → “保存”：显示已入库。再切到“网址”存一次。
4. 右键菜单的六项各点一次（页面、只收藏网址、选中的内容、链接、只收藏链接、图片），看图标上的角标。
5. 快捷键：`Alt+Shift+K`（弹窗）、`Alt+Shift+S`（直接保存）、`Alt+Shift+L`（输入框小窗口）。被别的扩展占了的，在 `about:addons` → 齿轮 → 管理扩展快捷键里看。
6. 保险箱：弹窗右上角的锁 → 建立 → 记下恢复码 → 存一条 → 锁上 → 解锁 → 看得到内容。
7. 临时载入看不到安装时的“数据收集”同意提示（那是签过名的包才有的）。想看：照下面“自己分发”签一个包来装。

哪一步不对，把那一步的现象、`about:debugging` 里这个扩展“检查”窗口的控制台内容发回来，先修再提交。

**第二步：注册**

1. 打开 https://addons.mozilla.org/developers/ ，用 Mozilla 账号登录（没有就注册），开两步验证（提交扩展要求有）。
2. 读一遍并接受“Firefox 附加组件分发协议”。

**第三步：选怎么分发**

| | 在商店里列出（listed） | 自己分发（unlisted） |
|---|---|---|
| 别人怎么装 | 在 addons.mozilla.org 上搜到、点安装 | 你自己把签过名的 `.xpi` 给人（比如放在 GitHub 的 Release 里） |
| 审核 | 提交后自动检查，之后随时可能有人工审核；不合规会被下架 | 只有自动检查，几分钟签好；人工可能事后抽查 |
| 要填的 | 名字、简介、说明、分类、隐私说明、截图 | 几乎不用填 |
| 更新 | 商店推给已经装了的人 | 要自己提供更新地址（这个仓库没做），否则每次手动装新包 |

这个扩展要先有自己的 pkbs 服务才有用，列在商店里的意义是“装和更新方便”。只是自己和几个朋友用，选自己分发最省事。两种可以都要：同一个 ID 下各传各的版本，但版本号不能重复。

**第四步：提交（以“在商店里列出”为例）**

1. 开发者中心 → 提交新附加组件 → 选“在此网站上”（On this site）。
2. 上传 `kb-extension-firefox-<版本>.zip`。兼容平台只勾 Firefox（电脑版），不勾安卓。自动检查应当没有错误，有一条警告（安卓 142 起才认数据声明），不用管。
3. “是否用了压缩、打包工具或第三方库？”：选**是**（包里有 `sodium.js`）。它会要源码：传 `kb-extension-source-<版本>.zip`。
4. 名字、简介、说明：照 `extension/store/listing.en.md`（默认语言选英文）填，再加一个简体中文的翻译，照 `listing.zh.md` 填。分类选 Bookmarks。
5. 支持邮箱、支持网站：支持网站填仓库的 Issues 页；邮箱填你愿意公开的那个。
6. 许可证：选“其他”，名称填 `GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)`，内容贴仓库根目录 `LICENSE` 的全文（列表里现成的那一项是“仅 3.0 版”，和“或以后的版本”对不上；主人 2026-12-21 传 0.3.13 时就是这样填的）。
7. 隐私政策：勾“这个附加组件有隐私政策”，把 `extension/store/privacy.en.md` 的正文贴进去（中文翻译贴 `privacy.zh.md`）。
8. 给审核人的话（Notes to Reviewer）：把 `extension/store/reviewer-notes.md` 里横线以上的英文整段贴进去。里面写了怎么在五分钟里起一个测试用的中心机。
9. 截图：从 `tests/e2e/_out/store/` 里挑着传。
10. 提交。通过自动检查后就上线了；人工审核可能在之后任何时候来。

选“自己分发”时只有第 2、3 步，签好后下载 `.xpi`。

**审核被打回时常见的几种，和怎么回**

| 审核的人说 | 怎么回 |
|---|---|
| 没法测试，要测试账号或测试服务器 | 没有公共的服务，是连自己搭的服务用的。把“给审核人的话”里起测试服务的那七条命令再贴一遍；说明不配模型时哪些能测（收藏网址、保险箱） |
| 要源码，或者打出来的包和提交的不一样 | 传源码包；指给他看 `BUILD.md`（两条命令、只要 Python、不联网、逐字节相同）。他那边的哈希不同：多半是用了别的版本的源码包，核对版本号 |
| `sodium.js` 是压缩过的，看不了 | 指给他看 `extension/SOURCES.md`：npm 上哪两个包、哪两个文件、SHA-256、怎么自己核对；说明没有改动 |
| 为什么要所有网站的权限 | 是“可选的”主机权限：中心机地址是用户自己填的，没法事先写进清单。运行时只申请用户填的那一个地址；读页面用的是 `activeTab`，只在用户点了之后 |
| 数据收集声明和实际不符，或要隐私政策 | 三样数据（页面内容、网址和标题、保险箱密文）只发到用户自己填的地址，作者收不到。贴隐私说明 |
| 说明里要写清需要另外的服务 | `listing` 的第二段已经写了“要先有自己的 pkbs 服务”；按他的意思挪到最前面 |

回复在开发者中心那一版的页面上写，或者回那封邮件。改了代码要升版本号重新传。

**以后发新版本**

1. 改 `extension/manifest.base.json` 里的 `version`：**必须比上一次传的大**（同一个版本号不能传第二次，哪怕上次那个被拒了或删了）。
2. `make sync`、`make ext`，跑 `make test` 和 `make e2e`。
3. 开发者中心 → 这个附加组件 → 上传新版本：传新的安装包和新的源码包，“给审核人的话”照旧贴，写两句这一版改了什么。

**没有验证过的**：这个包没有在真实的 Firefox 里装过；提交表单的每一栏是照 Mozilla 的文档和以往的样子写的，表单改版后叫法可能不同；自动审查过了两次（0.3.12、0.3.13），人工复查会问什么还没有经历过。打包、源码包能打出相同的包、`web-ext lint`（0 个错误、1 条安卓的警告）、给审核人的那七条命令，是在这里实际跑过的。
