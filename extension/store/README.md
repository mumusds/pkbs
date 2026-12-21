# 上架用的文字

提交到 Firefox 附加组件商店（AMO）时照着填。步骤在 `docs/DEPLOY.md` 第 11.2 节。这个目录不进安装包。

| 文件 | 填在哪 |
|---|---|
| `listing.zh.md` | 名字、简介、详细说明（中文） |
| `listing.en.md` | 同上（英文）。商店的默认语言选英文时用这份，再加一份中文的翻译 |
| `privacy.zh.md`、`privacy.en.md` | “隐私政策”一栏 |
| `reviewer-notes.md` | “给审核人的话”（Notes to Reviewer）一栏，英文，整段贴进去 |

截图：`KB_E2E=1 python3 -m unittest tests.test_e2e.ExtensionE2E.test_store_shots_and_icons` 生成三张 1280×800 的图，在 `tests/e2e/_out/store/`。图里的地址和内容都是假的。

审核的人要源码时，传 `dist/kb-extension-source-<版本>.zip`（`make ext` 打出来的），里面的 `BUILD.md` 写着怎么打出同样的包。

许可证是 AGPL 第 3 版（仓库根目录的 `LICENSE`）。表单里“许可证”一栏选“其他”，名称填 `GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)`，内容贴仓库根目录 `LICENSE` 的全文（列表里现成的那一项是“仅 3.0 版”，和“或以后的版本”对不上；主人 2026-12-21 传 0.3.13 时就是这样填的）。
