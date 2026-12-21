# 留给仓库主人的事：都在这一页

这一页给仓库的主人。**凡是要你自己动手的事都收在这里**：要用你自己的账号、你自己的机器，开发的 Agent 做不了的。别的文档里提到“主人来做”的，入口都在这一页。
细节更全的地方：发布在 `docs/DEPLOY.md` 第 11 节，验证在 `docs/14-VERIFY.md`。

命令里的 `~/pkbs` 是你本机的程序目录（克隆下来的这个仓库），`~/kb` 是你的知识库目录。和你的不一样就换掉。

**这个仓库是公开的**：做的过程中不要把令牌、密码、恢复码、私密文档的内容贴进仓库、Issue 或者发给 Agent 的话里。

---

## 一、现在还剩的事

| 做什么 | 怎么做 | 要多久 |
|---|---|---|
| **发 0.10.1：打标签、建 Release** | 下面 3.4 的四条命令加一次点击。建完 Release，包自己传到 PyPI。**先做这个**，验证用的就是这一版 | 十分钟 |
| **真实环境验证** | 照 `docs/14-VERIFY.md` 走一遍（怎么开始见下面“第二件”）。哪一项没过，把编号和它要的东西发给 Agent | 约 1 个半小时，另有几项要等几天 |
| **看 Firefox 有没有自己更新到 0.3.13** | 地址栏打开 `about:addons`，看“pkbs 收藏”的版本；没更新就点齿轮 →“检查更新”。再点开扩展的设置，看中心机地址和令牌还在不在 | 两分钟 |

没有别的了。许可证、0.10.0 的标签和 Release、PyPI 的登记、Firefox 商店都做完了（记录在下面第一、三、四、五件里）。

## 二、以后会反复做的事

| 什么时候 | 做什么 | 步骤在哪 |
|---|---|---|
| 以后又攒了一批修复，想发出去 | 对 Agent 说“发版 x.y.z”。它改版本号、写发版说明、合进 `main`；然后你打标签、建 Release，包会自己传到 PyPI | 3.4（把里面的版本号和任务号换成那一次的） |
| Agent 改了浏览器扩展 | 打包，传到 Firefox 商店 | 5.10 |
| 商店来信要你改东西 | 把信的原文发给 Agent | 5.8 |
| 升级自己的中心机之前 | 先 `kb backup` | 第二件第 1 步 |

## 三、等你定的事（不急，不定也不影响用）

| 事 | 现在的做法 | 建议 |
|---|---|---|
| 要不要上 Chrome 应用商店 | 没上。Chrome、Edge 用“加载已解压的扩展程序”装 | 先不上：要付注册费，审核也更久；等有别人要用再说 |
| pkbs.ai 这个域名 | 文档和扩展的 ID（`pkbs@pkbs.ai`）里都用了它。ID 只是个标识，不要求域名真的能用 | 你说过有这个域名。确认它在你名下、记着续费就行；不需要架网站 |
| 标签要不要回到“大类标签” | 现在是细标签加别名 | 保持现状，用一阵觉得不顺手再说 |

**定过的事**

- PyPI 上第一个版本是 **0.10.0**；第二个是 **0.10.1**（2026-12-21 准备好，等你打标签）。`v0.9.0` 的标签不补（你定的；3.1 只留作记录）。
- 许可证是 AGPL 第 3 版“或以后的版本”（SPDX 写法 `AGPL-3.0-or-later`），版权人 pkbs。
- 扩展的 ID 是 `pkbs@pkbs.ai`，已经提交过商店，**永远改不了**。0.3.12、0.3.13 这两个版本号用过了，下一次是 0.3.14。
- 打标签、建 Release 由你来做；Agent 只推分支。

**下面是做过的每一件的步骤，留作记录，以后重做时照着来。**

---

## 开始之前：把仓库克隆到本机

本机还没有这个仓库的话先做这一步（要装了 `git` 和 Python 3.11 以上）。

```bash
git clone https://github.com/mumusds/pkbs.git ~/pkbs
```

```bash
cd ~/pkbs && python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[all]"
```

```bash
kb --version
```

显示 `kb 0.10.1` 就对了（带 `.dev0` 的是发版之后 `main` 上又有了改动，也对）。克隆下来的目录已经和 GitHub 上的仓库关联着（`git remote -v` 能看到 `origin`），不用另外关联。
推标签时 GitHub 会问账号：用户名填你的 GitHub 用户名，密码填**个人访问令牌**（不是登录密码）。
令牌在 <https://github.com/settings/tokens> 生成（classic，勾 `repo`）。装了 GitHub 的命令行 `gh` 的话，`gh auth login` 走一遍更省事。
不想在本机推标签：3.3 里建 Release 时可以直接在网页上新建标签，第三件的命令就都不用敲。

---

## 第一件：许可证（做完了）

- 许可证：**AGPL-3.0**（GNU Affero General Public License 第 3 版）。意思是：别人可以用、改、再分发；改过之后分发出去，或者架成服务给别人通过网络用，要按同样的许可证公开改过的源码。
- 仓库里改了的：根目录的 `LICENSE`（全文）、`pyproject.toml`（`license = "AGPL-3.0-or-later"`）、README 的“许可证”一节、PyPI 页面的说明、扩展的源码包。
- 你要做的只有一件：看一眼仓库首页右侧栏，显示 **AGPL-3.0 license** 就对了。
- 后面表单里问许可证的地方（Firefox 商店）：选“其他”，名称填 `GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)`，内容贴 `LICENSE` 全文（列表里现成的那一项是“仅 3.0 版”，对不上）。

---

## 第二件：照 `docs/14-VERIFY.md` 验证

**做什么**：在你自己的电脑、浏览器、手机上把清单走一遍。清单里每一项写了“做什么 / 看到什么算过 / 没过发回什么”，这里只写怎么开始。

1. 先备份你的库（升级之前一定做）：

   ```bash
   cd ~/kb && kb backup
   ```

   ```bash
   kb backup --verify backups/<刚生成的那个文件>
   ```

2. 把程序升到 `main` 上最新的：

   ```bash
   cd ~/pkbs && git checkout main && git pull
   ```

   ```bash
   source .venv/bin/activate && pip install -e ".[all]"
   ```

   ```bash
   kb --version
   ```

3. 跑一遍自动验收（用临时的库，不碰你的库）：

   ```bash
   cd ~/pkbs && make accept
   ```

   报告开头那一行“失败 0”算过。

4. 重启服务，看你的库升级之后的样子：

   ```bash
   sudo systemctl restart kb
   ```

   ```bash
   cd ~/kb && kb doctor
   ```

   没用 systemd 的话，停掉正在跑的 `kb serve` 再起一次。
   这一版的 `kb doctor` 会多查几样：`kb.toml` 里不认识的写法、指到库外的数据目录、写错的私密规则。**它报错时先别急，把那一句话发给 Agent**（先看一眼里面有没有私密的路径）。

5. 然后打开 `docs/14-VERIFY.md`，从 1.2 往下做：

   | 部分 | 在哪做 | 要多久 |
   |---|---|---|
   | 一 | 自己的电脑（中心机） | 约 40 分钟 |
   | 二 | 真实的 Chrome 或 Edge | 约 20 分钟 |
   | 三 | 真实的 Firefox | 约 30 分钟 |
   | 四 | 手机 | 约 20 分钟 |
   | 五 | 要等几天才看得出的（提醒推送、回顾、定时任务、回收站） | 每项几分钟 |
   | 六 | 发布 | 就是这一页的第三到第五件 |

   第二、三部分要用扩展的包，先打出来：

   ```bash
   cd ~/pkbs && make ext
   ```

   包在 `dist/` 里：Chrome 用 `dist/kb-extension-chromium/` 这个目录（`chrome://extensions` → 开发者模式 → 加载已解压的扩展程序），Firefox 用 `dist/kb-extension-firefox/manifest.json`（`about:debugging` → 此 Firefox → 临时载入附加组件）。

6. 哪一项没过：把那一项的编号和清单里“没过发回”要的东西贴给 Agent。贴之前把令牌、真实的标题打码。

**算做完**：第一到第四部分都过了。第五部分可以边用边看，不挡发布。

---

## 第三件：打标签、建 Release（0.10.0 做完了；以后每次发版照这个来）

0.10.0 已经发版，标签打在提交说明以“T92：发版 0.10.0”开头的最新那个提交上。

### 3.1 补上 `v0.9.0` 的标签（定了不补，不用做；留作记录）

```bash
cd ~/pkbs && git fetch origin
```

```bash
git tag -a v0.9.0 81cec8c -m "0.9.0"
```

```bash
git push origin v0.9.0
```

只推标签不会触发上传。**不要给它建 Release**：建了就会往 PyPI 传 0.9.0（还没登记可信发布者时那次运行只是失败，不影响别的；登记了就真传上去了）。

### 3.2 打 `v0.10.0`

先把发版的那个提交找出来，存进一个变量（同一个终端窗口里接着用）：

```bash
cd ~/pkbs && git fetch origin && REL=$(git log origin/main --grep="T92：发版 0.10.0" --format=%H -1) && echo $REL
```

应该显示一串 40 位的提交号。什么都没显示就别往下做，把这一步发给 Agent。确认那个提交上的版本号是对的：

```bash
git show $REL:pyproject.toml | grep '^version'
```

应该显示 `version = "0.10.0"`。显示 `0.10.0.dev0` 就是提交选错了，别往下做。

```bash
git tag -a v0.10.0 $REL -m "0.10.0"
```

```bash
git push origin v0.10.0
```

打错了位置、还没建 Release 时可以改：

```bash
git tag -d v0.10.0 && git push origin :refs/tags/v0.10.0
```

然后重新打。**建了 Release、包传上 PyPI 之后就不要再动这个标签。**

### 3.3 建 Release

第四件里“第一次要做的”三步已经做过（2026-12-15），以后直接点发布就行。

在网页上做：

1. 打开 <https://github.com/mumusds/pkbs/releases/new?tag=v0.10.0&title=0.10.0>（标签和标题已经填好）。
2. “Choose a tag”里应该已经是 `v0.10.0`。本机没推过这个标签时，它会显示“Create new tag: v0.10.0 on publish”，这时把旁边的 **Target** 保持在 `main`，并且先确认 `main` 最新的提交就是发版的那个（<https://github.com/mumusds/pkbs/commits/main> 最上面一条以“T92：发版 0.10.0”开头）。
3. 标题填 `0.10.0`。
4. 说明：把 `README.md` 里“0.10.0 发版说明”那一节的内容贴进去（Agent 发版时会写好）。
5. 附件不用自己传：发布之后 `publish.yml` 会把扩展的三个包打好挂上来（T95）；程序本身的压缩包不再另外挂（主人 2026-12-18 定的：包在 PyPI 上，源码包 GitHub 自带）。
6. 点 **Publish release**。

装了 `gh` 命令行的话，一条命令也行：

```bash
gh release create v0.10.0 --repo mumusds/pkbs --title "0.10.0" --notes-file <一个存着发版说明的文件>
```

**算做完**：Releases 页上看得到 0.10.0；Actions 页上 publish 这个流程自己开始跑了。

---

### 3.4 这一次：发 0.10.1（等你做）

Agent 已经把版本号改成 `0.10.1`、发版说明写好、合进了 `main`（提交说明以“T102：发版 0.10.1”开头）。你做下面几步，在本机克隆的目录里，同一个终端窗口：

1. 找到发版的提交：

   ```bash
   cd ~/pkbs && git fetch origin && REL=$(git log origin/main --grep="T102：发版 0.10.1" --format=%H -1) && echo $REL
   ```

   应该显示一串 40 位的提交号。什么都没显示就停下，把这一步发给 Agent。

2. 确认版本号：

   ```bash
   git show $REL:pyproject.toml | grep '^version'
   ```

   应该显示 `version = "0.10.1"`。

3. 打标签并推上去：

   ```bash
   git tag -a v0.10.1 $REL -m "0.10.1"
   ```

   ```bash
   git push origin v0.10.1
   ```

4. 建 Release：打开 <https://github.com/mumusds/pkbs/releases/new?tag=v0.10.1&title=0.10.1>。“Choose a tag”里应该已经是 `v0.10.1`，标题 `0.10.1`。说明里贴 `README.md` 的“0.10.1 发版说明”那一节（从“这一版没有新功能”到下一个“## 0.10.0 发版说明”之前）。附件不用传。点 **Publish release**。

   装了 `gh` 的话可以用一条命令代替这一步（它自己从 README 里取出那一节）：

   ```bash
   git show $REL:README.md | awk '/^## 0.10.1 发版说明/{on=1;next} /^## 0.10.0 发版说明/{on=0} on' > /tmp/notes-0.10.1.md && gh release create v0.10.1 --repo mumusds/pkbs --title "0.10.1" --notes-file /tmp/notes-0.10.1.md
   ```

5. 看结果：<https://github.com/mumusds/pkbs/actions/workflows/publish.yml> 上这次运行变绿（给 `pypi` 环境加了审批的话，中间要点一次 **Review deployments → Approve**）；<https://pypi.org/project/pkbs/> 上看得到 0.10.1；Release 页下面挂着扩展的三个包。

6. 升级自己的机器：`pipx upgrade pkbs`，或在装它的虚拟环境里 `pip install -U "pkbs[all]"`；`kb --version` 显示 0.10.1。

**算做完**：对 Agent 说“**0.10.1 传上去了**”。

标签打错了位置、还没建 Release 时可以改：`git tag -d v0.10.1 && git push origin :refs/tags/v0.10.1`，再重新打。建了 Release、包传上 PyPI 之后不要再动标签；传上去的版本号不能重用，有问题就发 0.10.2。上传那一步失败了怎么办见 4.4。

---

## 第四件：发布到 PyPI（0.10.0 做完了；以后建 Release 就自动传）

用的是 PyPI 的“可信发布”：GitHub 跑流程时向 PyPI 证明自己是这个仓库的这个流程，PyPI 认了就收包。**全程不用生成、也不用保存任何令牌。**

### 4.1 第一次要做的（只做一次；2026-12-15 做完了，留作记录）

**① 注册两个账号**

1. 打开 <https://pypi.org/account/register/>，注册，去邮箱里点验证链接。
2. 登录 → 右上角头像 → Account settings → Two factor authentication → 加一个验证器应用（手机上的 Authenticator 类应用扫码）。不开两步验证不能发布。
3. 把它给的恢复码存到密码管理器里。
4. 打开 <https://test.pypi.org/account/register/>，**照样再做一遍**。它是试传用的，和正式的是两套账号。

**② 登记可信发布者（两边各做一次）**

1. 登录 PyPI → 右上角头像 → **Publishing** → 往下找到“Add a new pending publisher”→ 选 **GitHub** 这一页。
2. 照这张表填：

   | 这一栏 | 填什么 |
   |---|---|
   | PyPI Project Name | `pkbs` |
   | Owner | `mumusds` |
   | Repository name | `pkbs` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

3. 点 Add。
4. 登录 TestPyPI，同样的位置再填一遍，**最后一栏填 `testpypi`**。

“待定”不占名字：别人抢先传了一个叫 `pkbs` 的包，这条登记就作废。（`pkbs` 这个名字 2026-12-15 已经传上去，占住了。）

**③ 在 GitHub 上建两个环境**

1. 打开 `https://github.com/mumusds/pkbs/settings/environments`。
2. New environment → 名字填 `pypi` → Configure environment。
3. 再建一个，名字 `testpypi`。
4. 想多一道保险：点进 `pypi` → 勾 Required reviewers → 加上你自己 → Save。以后每次往正式的 PyPI 传之前要你点一下同意。

名字必须和上面表里填的一模一样。

### 4.2 先在本机打一遍包（可选，建议做）

```bash
cd ~/pkbs && git checkout v0.10.0
```

```bash
source .venv/bin/activate && pip install build twine
```

```bash
python3 scripts/build_release.py --pypi
```

它在 `dist/pypi/` 里打出源码包和安装包，检查内容，再在两个全新的环境里各装一遍、入库一篇文档。**不上传。** 最后没有报错就算过。做完回到主线：

```bash
git checkout main
```

### 4.3 先传到 TestPyPI 试

1. 打开 `https://github.com/mumusds/pkbs/actions/workflows/publish.yml`。
2. 右边 **Run workflow** → “Use workflow from”切到 **Tags** 选 `v0.10.0` → “传到哪里”选 `testpypi` → Run workflow。
3. 等它变绿（几分钟）。
4. 找一个干净的环境试装：

   ```bash
   python3 -m venv /tmp/try-pkbs && source /tmp/try-pkbs/bin/activate
   ```

   ```bash
   pip install -i https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ "pkbs[all]"
   ```

   ```bash
   kb --version
   ```

   ```bash
   kb init /tmp/try-kb && cd /tmp/try-kb && kb doctor
   ```

5. 打开 <https://test.pypi.org/project/pkbs/>，看说明显示得对不对、链接点不点得开。
6. 试完清掉：

   ```bash
   deactivate; rm -rf /tmp/try-pkbs /tmp/try-kb
   ```

TestPyPI 上同一个版本号也只能传一次。这一步失败了、要改代码重试时，让 Agent 出一个带 `.dev1` 后缀的版本来试。

### 4.4 正式发

做第三件的 3.3：建 Release、点 Publish。然后：

1. 打开 Actions 页，看 publish 这次运行。给 `pypi` 环境加了 Required reviewers 的话，这里会停下等你点 **Review deployments → Approve**。
2. 变绿之后打开 <https://pypi.org/project/pkbs/>，应该看得到 0.10.0。
3. 在干净的环境里按页面上写的那一行装一遍，`kb --version` 显示 0.10.0。

**Release 已经发了、但上传那一步失败了**（比如环境名填错了）：改好设置后不用重建 Release。Actions → publish → Run workflow → 选标签 `v0.10.0` → “传到哪里”选 `pypi` → Run。

**流程会自己拦下的两种情况**：标签和 `pyproject.toml` 里的版本对不上；版本号带 `.dev`。两种都不会传，看报错改标签的位置。

### 4.5 传上去之后

对 Agent 说一句“**PyPI 传上去了，版本 x.y.z**”，它记进交接文档。（装法在 0.10.0 那次已经改成按包名装了。）

### 4.6 传错了怎么办

- 传上去的文件不能替换，同一个版本号不能再传。
- 发现问题：PyPI 项目页 → Manage → Releases → 这一版 → Options → **Yank**（撤回）。撤回后别人装的时候默认跳过它。然后让 Agent 修好，发下一个版本号（0.10.1）。
- 不建议删除：删掉的版本号一样不能再用，写死这个版本的人会装不上。

**没过发回**：Actions 里 publish 那次运行失败的那一步的名字和报错（里面不会有令牌，可以直接贴）。

---

## 第五件：Firefox 扩展（上线了；以后传新版本看 5.10）

### 5.1 提交前先知道三件事

- **扩展的 ID 是 `pkbs@pkbs.ai`，第一次提交之后永远改不了。** 换 ID 等于另一个扩展。想改只能在提交之前说。
- 版本号现在是 **0.3.13**（商店上的就是它）。同一个版本号只能传一次，被拒了、删了也不能再用；下一次是 0.3.14。
- 5.2 到 5.7 是第一次提交（0.3.12）时的步骤，留作记录。以后传新版本只看 5.10。

### 5.2 打包

```bash
cd ~/pkbs && git checkout main && git pull
```

```bash
make ext
```

```bash
ls dist/kb-extension-*
```

要用的两个文件：

| 文件 | 干什么用 |
|---|---|
| `dist/kb-extension-firefox-<版本>.zip` | 安装包，提交时传这个 |
| `dist/kb-extension-source-<版本>.zip` | 源码包，表单问到源码时传这个 |

### 5.3 生成三张截图（选“在商店里列出”才需要）

```bash
cd ~/pkbs && KB_E2E=1 python3 -m unittest tests.test_e2e.ExtensionE2E.test_store_shots_and_icons
```

图在 `tests/e2e/_out/store/`，三张 1280×800，里面的地址和内容都是假的。
这条命令要本机装了 Playwright 和 Chromium（`pip install playwright && playwright install chromium`）。嫌麻烦就自己在浏览器里截三张，注意别截到真实的标题和地址。

### 5.4 注册

1. 打开 <https://addons.mozilla.org/developers/>。
2. 用 Mozilla 账号登录，没有就注册（<https://accounts.firefox.com/>）。
3. 账号设置里打开两步验证（提交扩展要求有），恢复码存好。
4. 回到开发者中心，读一遍并接受“Firefox 附加组件分发协议”。

### 5.5 选怎么分发

| | 自己分发（unlisted） | 在商店里列出（listed） |
|---|---|---|
| 别人怎么装 | 你把签过名的 `.xpi` 给人（比如挂在 GitHub 的 Release 里） | 在商店里搜到、点安装 |
| 审核 | 只有自动检查，几分钟签好 | 自动检查后上线，之后随时可能有人工审核 |
| 要填的 | 几乎不用填 | 名字、说明、隐私政策、截图 |
| 更新 | 每次手动装新包 | 商店推给装了的人 |

只是自己和几个朋友用：选**自己分发**，十分钟做完。想让别人搜得到：选**在商店里列出**。两种可以都做，但版本号不能重复。

### 5.6 自己分发：步骤

1. 开发者中心 → **Submit a New Add-on**（提交新附加组件）。
2. “How to Distribute this Version”选 **On your own**（自己分发）→ Continue。
3. 上传 `dist/kb-extension-firefox-<版本>.zip`。等自动检查跑完：应该是 0 个错误、1 条警告（安卓 142 起才认数据声明），警告不用管。
4. 兼容平台只勾 **Firefox**（电脑版），不勾安卓。
5. “Do you need to submit source code?”选 **Yes**（包里有压缩过的 `sodium.js`）→ 上传 `dist/kb-extension-source-<版本>.zip`。
6. 提交。几分钟后在这一版的页面上能下载签好的 `.xpi`。
7. 装上试：把 `.xpi` 拖进 Firefox 窗口 → 这时会出现“数据收集”的同意提示（`docs/14-VERIFY.md` 的 3.2 就是看它）→ 同意 → 照 3.1 再点一遍主要功能。
8. 想给别人用：把 `.xpi` 挂到 GitHub 的 Release 附件里。

### 5.7 在商店里列出：步骤

1. 开发者中心 → **Submit a New Add-on**。
2. 选 **On this site**（在此网站上）→ Continue。
3. 上传 `dist/kb-extension-firefox-<版本>.zip`，兼容平台只勾 Firefox。
4. 源码那一问选 **Yes**，上传 `dist/kb-extension-source-<版本>.zip`。
5. 接下来的表单照这张表填，文字都在 `extension/store/` 里，打开对应的文件复制：

   | 表单里的一栏 | 填什么 |
   |---|---|
   | Name、Summary、Description | 默认语言选 English，照 `extension/store/listing.en.md` 填 |
   | 加一种语言：简体中文 | 照 `extension/store/listing.zh.md` 填 |
   | Categories | Bookmarks |
   | Support email | 你愿意公开的邮箱（会显示在商店页上） |
   | Support website | `https://github.com/mumusds/pkbs/issues` |
   | License | 选“其他”：名称 `GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)`，内容贴 `LICENSE` 全文 |
   | This add-on has a Privacy Policy | 勾上，贴 `extension/store/privacy.en.md` 的正文；中文翻译贴 `privacy.zh.md` |
   | Notes to Reviewer | 把 `extension/store/reviewer-notes.md` 里横线以上的英文整段贴进去 |
   | Screenshots | 5.3 生成的三张 |

6. 提交。过了自动检查就上线；人工审核可能在之后任何时候来。

### 5.8 审核的人来信怎么回

常见的几种和回法在 `docs/DEPLOY.md` 11.2 的表里（要测试服务器、要源码、`sodium.js` 看不了、为什么要所有网站的权限、数据声明、说明里要写清需要另外的服务）。
拿不准怎么回：把来信的原文贴给 Agent，它帮你写回复。回复写在开发者中心那一版的页面上，或者直接回那封邮件。

### 5.9 以后发新版本

对 Agent 说“扩展升一个版本”。它改版本号、跑测试、合进 `main`。然后你：

```bash
cd ~/pkbs && git checkout main && git pull && make ext
```

开发者中心 → 这个附加组件 → **Upload New Version** → 传新的安装包和源码包，“给审核人的话”照旧贴，加两句这一版改了什么。

**没过发回**：自动检查的报告（页面上能复制），或者审核来信的原文。

### 5.10 把 0.3.13 传上去（2026-12-21 做完了；以后传新版本照这个来）

0.3.13 是审核期间攒的修复（地址填错时的提示、`<base href>`、404 的图片、标签规则、安装包带许可证），没有新权限。

1. 在本机的仓库目录里打包（目录不是 `~/pkbs` 的换成你自己的）：

   ```bash
   cd ~/pkbs && git checkout main && git pull && make ext
   ```

   ```bash
   ls dist/kb-extension-firefox-0.3.13.zip dist/kb-extension-source-0.3.13.zip
   ```

   两个文件都在就对了。
2. 打开 <https://addons.mozilla.org/developers/addons> → 点“pkbs 收藏”→ 左边 **Manage Status & Versions** → **Upload New Version**。
3. 上传 `dist/kb-extension-firefox-0.3.13.zip`，兼容平台只勾 Firefox。自动检查应该还是 0 个错误、1 条警告。
4. 源码那一问选 **Yes**，上传 `dist/kb-extension-source-0.3.13.zip`。
5. **Release Notes**（给用户看的）贴：

   ```
   - Clear error when the server address points to something that is not a pkbs server.
   - Relative image and link addresses now respect <base href>.
   - Images that fail to load (404) are no longer uploaded as files.
   - Tags like "Java 1.8" and "Java 18" are treated as different tags, same as the server.
   - The package now includes the license file.
   ```

   中文那一栏（有的话）贴：

   ```
   - 中心机地址填成别的网站时会明确提示。
   - 页面有 <base href> 时，图片和链接的地址补对了。
   - 打不开的图片（404）不再当成文件传上去。
   - “Java 1.8”和“Java 18”算两个标签，和服务器一致。
   - 安装包里带许可证文件。
   ```

6. **Notes to Reviewer** 贴 `extension/store/reviewer-notes.md` 里“---”上面的英文全文（这次贴的是按包名从 PyPI 装的那一份），末尾加一句：`0.3.13 is a bug-fix release: no new permissions, no new remote code. Source build steps are unchanged (BUILD.md in the source package).`
   表单问许可协议时选“其他”：名称填 `GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)`，内容贴仓库里 `LICENSE` 的全文（列表里现成的那一项是“仅 3.0 版”，对不上）。
7. 提交。然后到 **Edit Product Page** 把隐私说明重新贴一遍：`extension/store/privacy.en.md`（英文栏）、`extension/store/privacy.zh.md`（中文栏）。
8. 更新一般一两天内自动过；过了之后装了扩展的 Firefox 会自己更新。

**没过发回**：自动检查的报告（页面上能复制），或者审核来信的原文。

---

## 做完之后回头告诉 Agent 的话

| 你做完了 | 对 Agent 说 | 它接着做 |
|---|---|---|
| 验证里有没过的 | 贴那一项的编号和要的东西 | 修，修完告诉你重试哪一项 |
| 0.10.1 的 Release 建了、PyPI 上有了 | “0.10.1 传上去了” | 核对 PyPI 和标签，把 `main` 的版本号改成下一个开发版本，记进交接文档 |
| 扩展签好或上线了 | “0.3.13 传上去了”或“0.3.13 过了” | 记进交接文档；有来信就照信改 |

## 这一页里没有验证过的

- 可信发布这条链 2026-12-15 发 0.10.0 时跑通了（TestPyPI、PyPI 各一次）。
- PyPI、TestPyPI、Firefox 开发者中心的菜单和表单是照它们的文档和以往的样子写的，改版后叫法可能不同：找不到某一栏时，按意思找最接近的。
- 扩展在开发环境里只过了静态检查和无头浏览器的测试；商店的自动审查过了两次（0.3.12、0.3.13），人工复查还没有过。
- 打包、检查、从两个包安装、`make ext` 和源码包能打出相同的包，是在开发环境里实际跑过的。
