# 留给仓库主人的五件事：照着做的步骤

这一页给仓库的主人。五件事都要用你自己的账号或者你自己的机器，开发的 Agent 做不了。
细节更全的地方：发布在 `docs/DEPLOY.md` 第 11 节，验证在 `docs/14-VERIFY.md`。这一页把它们排成一条线，每一步写了要敲的命令。

命令里的 `~/pkbs` 是你本机的程序目录（克隆下来的这个仓库），`~/kb` 是你的知识库目录。和你的不一样就换掉。

**这个仓库是公开的**：做的过程中不要把令牌、密码、恢复码、私密文档的内容贴进仓库、Issue 或者发给 Agent 的话里。

---

## 先看这里：顺序和一件要你先定的事

**建议的顺序**

| 顺序 | 做什么 | 要多久 | 为什么排在这 |
|---|---|---|---|
| 1 | 定许可证 | 10 分钟 | PyPI 和 Firefox 商店都会问；发出去的包里要带着它 |
| 2 | 照 `docs/14-VERIFY.md` 验证 | 1 个半小时，另有几项要等几天 | 发出去的版本号收不回来，先在真实环境里看一遍 |
| 3 | 打标签、建 Release | 10 分钟 | 建 Release 会自动往 PyPI 传包 |
| 4 | 发布到 PyPI | 第一次 30 分钟 | 和第 3 步连在一起 |
| 5 | Firefox 扩展提交 | 30 分钟，审核另算 | 和前面互不影响，可以最后做 |

**要你先定的事：发 0.9.0 还是 0.10.0**

- `v0.9.0` 该打在提交 `81cec8c`（提交说明是“T72：发版 0.9.0”）上。
- 那之后 `main` 上又有 40 多个提交：T73 到 T91，十几轮审核修掉的问题都在里面，包括几处会把私密内容交给外部模型的。`main` 现在的版本号是 `0.10.0.dev0`，扩展是 0.3.11（0.9.0 那时是 0.3.4）。
- 所以把 0.9.0 发到 PyPI，别人装到的是**没有这些修复的旧代码**，许可证也不在里面。

建议这样做（下面的步骤按这条路写）：

1. `v0.9.0` 只补一个标签，留作记录，**不建 Release、不传 PyPI**。
2. 许可证定了、验证做完之后，对开发的 Agent 说一句“**发版 0.10.0**”。它会把版本号改成 `0.10.0`、写发版说明、等 CI 变绿、合进 `main`，然后告诉你标签该打在哪个提交上。
3. 你在那个提交上打 `v0.10.0`、建 Release，PyPI 上的第一个版本就是 0.10.0。

你要是坚持先发 0.9.0，第三、四件事里把 `0.10.0` 换成 `0.9.0`、提交换成 `81cec8c` 就行，步骤一样。

---

## 第一件：许可证

**做什么**：选一个许可证，告诉 Agent，它来改文件。

1. 选一个。常见的三种：

   | 许可证 | SPDX 名字 | 一句话 |
   |---|---|---|
   | MIT | `MIT` | 最宽松：随便用、随便改，保留版权声明就行 |
   | Apache 2.0 | `Apache-2.0` | 和 MIT 差不多宽松，多了专利授权的条款 |
   | GPL 3.0 | `GPL-3.0-or-later` | 别人改了再分发，也必须用同样的许可证开源 |

   不想让别人用，就不放许可证（现在的状态）：PyPI 页面上“License”是空的，Firefox 商店里选“保留所有权利”。
   拿不准可以看 <https://choosealicense.com/>。

2. 对 Agent 说：“**许可证定 MIT，版权人写 `<你想公开的名字>`**”（换成你选的）。它会做这几件：
   - 仓库根目录放 `LICENSE` 文件。
   - `pyproject.toml` 的 `[project]` 里加 `license = "MIT"` 和 `license-files = ["LICENSE"]`。
   - `MANIFEST.in`、扩展的商店文字、文档里“许可证还没定”的几处一起改。

   版权人的名字会公开，写你愿意公开的那个，不用写邮箱。

3. 想自己动手的话：

   ```bash
   cd ~/pkbs && git checkout main && git pull
   ```

   在 GitHub 网页上打开仓库 → Add file → Create new file → 文件名填 `LICENSE` → 右边出现“Choose a license template”→ 选一个 → 填年份和名字 → 提交。
   `pyproject.toml` 那两行仍然要加，交给 Agent 最省事（测试会查这几处是不是一致）。

**算做完**：仓库首页右侧栏显示出许可证的名字。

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

## 第三件：打标签、建 Release

**前提**：第一、二件做完；已经对 Agent 说过“发版 0.10.0”，它告诉了你该打在哪个提交上（下面写成 `<发版提交>`）。

### 3.1 补上 `v0.9.0` 的标签（只打标签，不建 Release）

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

先确认那个提交上的版本号是对的：

```bash
git show <发版提交>:pyproject.toml | grep '^version'
```

应该显示 `version = "0.10.0"`。显示 `0.10.0.dev0` 就是提交选错了，别往下做。

```bash
git tag -a v0.10.0 <发版提交> -m "0.10.0"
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

**先做完第四件里“第一次要做的”三步再点发布**，不然 Release 发了、往 PyPI 传的那一步会失败（失败了也能补救，见 4.4）。

在网页上做：

1. 打开 `https://github.com/mumusds/pkbs/releases/new`。
2. “Choose a tag”选 `v0.10.0`。
3. 标题填 `0.10.0`。
4. 说明：把 `README.md` 里“0.10.0 发版说明”那一节的内容贴进去（Agent 发版时会写好）。
5. 想把扩展的包也挂上：把 `make ext` 打出的 `dist/kb-extension-chromium-0.3.11.zip`、`dist/kb-extension-firefox-0.3.11.zip` 拖到附件区（文件名以 `dist/` 里实际的为准）。
6. 点 **Publish release**。

装了 `gh` 命令行的话，一条命令也行：

```bash
gh release create v0.10.0 --repo mumusds/pkbs --title "0.10.0" --notes-file <一个存着发版说明的文件>
```

**算做完**：Releases 页上看得到 0.10.0；Actions 页上 publish 这个流程自己开始跑了。

---

## 第四件：发布到 PyPI

用的是 PyPI 的“可信发布”：GitHub 跑流程时向 PyPI 证明自己是这个仓库的这个流程，PyPI 认了就收包。**全程不用生成、也不用保存任何令牌。**

### 4.1 第一次要做的（只做一次）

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

“待定”不占名字：别人抢先传了一个叫 `pkbs` 的包，这条登记就作废。2026-12-11 查的时候两边都还没人用这个名字，尽早登记、尽早传。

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

对 Agent 说一句“**PyPI 传上去了，版本 0.10.0**”。它会把 README 和文档里的装法从“从源码目录装”改成按包名装。

### 4.6 传错了怎么办

- 传上去的文件不能替换，同一个版本号不能再传。
- 发现问题：PyPI 项目页 → Manage → Releases → 这一版 → Options → **Yank**（撤回）。撤回后别人装的时候默认跳过它。然后让 Agent 修好，发下一个版本号（0.10.1）。
- 不建议删除：删掉的版本号一样不能再用，写死这个版本的人会装不上。

**没过发回**：Actions 里 publish 那次运行失败的那一步的名字和报错（里面不会有令牌，可以直接贴）。

---

## 第五件：Firefox 扩展提交

### 5.1 提交前先知道三件事

- **扩展的 ID 第一次提交之后永远改不了。** 现在的 ID 写在 `extension/manifest.firefox.json` 的 `browser_specific_settings.gecko.id` 里（`docs/DEPLOY.md` 11.2 也写着）。 换 ID 等于另一个扩展。定过不改；想改只能在提交之前说。
- 版本号现在是 **0.3.11**。同一个版本号只能传一次，被拒了、删了也不能再用。
- 这个包没有在真实的 Firefox 里装过。**先做完 `docs/14-VERIFY.md` 第三部分**（临时载入走一遍）再提交。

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
| `dist/kb-extension-firefox-0.3.11.zip` | 安装包，提交时传这个 |
| `dist/kb-extension-source-0.3.11.zip` | 源码包，表单问到源码时传这个 |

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
3. 上传 `dist/kb-extension-firefox-0.3.11.zip`。等自动检查跑完：应该是 0 个错误、1 条警告（安卓 142 起才认数据声明），警告不用管。
4. 兼容平台只勾 **Firefox**（电脑版），不勾安卓。
5. “Do you need to submit source code?”选 **Yes**（包里有压缩过的 `sodium.js`）→ 上传 `dist/kb-extension-source-0.3.11.zip`。
6. 提交。几分钟后在这一版的页面上能下载签好的 `.xpi`。
7. 装上试：把 `.xpi` 拖进 Firefox 窗口 → 这时会出现“数据收集”的同意提示（`docs/14-VERIFY.md` 的 3.2 就是看它）→ 同意 → 照 3.1 再点一遍主要功能。
8. 想给别人用：把 `.xpi` 挂到 GitHub 的 Release 附件里。

### 5.7 在商店里列出：步骤

1. 开发者中心 → **Submit a New Add-on**。
2. 选 **On this site**（在此网站上）→ Continue。
3. 上传 `dist/kb-extension-firefox-0.3.11.zip`，兼容平台只勾 Firefox。
4. 源码那一问选 **Yes**，上传 `dist/kb-extension-source-0.3.11.zip`。
5. 接下来的表单照这张表填，文字都在 `extension/store/` 里，打开对应的文件复制：

   | 表单里的一栏 | 填什么 |
   |---|---|
   | Name、Summary、Description | 默认语言选 English，照 `extension/store/listing.en.md` 填 |
   | 加一种语言：简体中文 | 照 `extension/store/listing.zh.md` 填 |
   | Categories | Bookmarks |
   | Support email | 你愿意公开的邮箱（会显示在商店页上） |
   | Support website | `https://github.com/mumusds/pkbs/issues` |
   | License | 和第一件里定的一致；没定就选 All Rights Reserved |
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

---

## 做完之后回头告诉 Agent 的话

| 你做完了 | 对 Agent 说 | 它接着做 |
|---|---|---|
| 选好了许可证 | “许可证定 `<名字>`，版权人写 `<名字>`” | 放 `LICENSE`、改 `pyproject.toml` 和各处文字 |
| 验证里有没过的 | 贴那一项的编号和要的东西 | 修，修完告诉你重试哪一项 |
| 验证都过了 | “发版 0.10.0” | 改版本号、写发版说明、告诉你标签打在哪 |
| 包传上 PyPI 了 | “PyPI 传上去了，版本 0.10.0” | 把文档里的装法改成按包名装 |
| 扩展签好或上线了 | “Firefox 扩展 0.3.11 提交了，选的是 `<自己分发 / 商店>`” | 把安装说明里的 Firefox 一段改成对应的装法 |

## 这一页里没有验证过的

- 可信发布这条链（登记、GitHub 环境、上传）在这个仓库上一次都没有真的跑过。
- PyPI、TestPyPI、Firefox 开发者中心的菜单和表单是照它们的文档和以往的样子写的，改版后叫法可能不同：找不到某一栏时，按意思找最接近的。
- 扩展的包只过了静态检查，没有在真实的 Firefox 里装过。
- 打包、检查、从两个包安装、`make ext` 和源码包能打出相同的包，是在开发环境里实际跑过的。
