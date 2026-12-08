import { mark, wordmark } from './brand.mjs';
import { sortSel, I, page, sec, spec, topbar, amenu, avatar, sbox, slash, quick, result, filters, setup, field, sel, inp, chk, catField, tagField, noteField, privChk, laterChk,
  banner, empty, toast, dialog, remind, vrow, task, held } from './lib.mjs';

/** 一屏主页。o: { guest, dot, menu, home, box, below, over } */
const view = o => `${topbar({ guest: o.guest, dot: o.dot, menu: o.menu })}
<main class="stage${o.home ? ' home' : ''}">
  <h1 class="logo">${wordmark(64)}</h1>
  ${o.box}
  ${o.below || ''}
</main>
${o.over || ''}`;
const out = html => `<div class="out">${html}</div>`;
const stitle = (left, right = '') => `<div class="section-title">${left}<span class="spacer"></span>${right}</div>`;

const DUE = `<div class="duebox"><div class="section-title">${I('bell', 's16')}<b>到期的提醒</b><span class="spacer"></span><button class="linkbtn">全部提醒</button></div><div class="reminds">
${remind({ text: '给阿里云轻量服务器续费（pkbs 中心机）', when: '今天 9:00', due: true, recur: '每年' })}
${remind({ text: '回复李工关于向量库选型的邮件', when: '昨天 18:00', due: true })}
</div></div>`;

/* ---------- 搜索结果的示例数据 ---------- */
const R1 = { title: '用 Claude Code 做<b>代码评审</b>：团队约定的流程和提示词', kind: '笔记', cat: 'dev', bits: ['自己写的', '11 月 28 日', '3 段代码'],
  snippet: '提交前先让 Agent 过一遍：只看改动的文件，按“正确性 → 可读性 → 测试”三层给意见。<mark>代码评审</mark>的提示词放在仓库的 <code>.claude/commands/review.md</code>，评审意见必须带文件名和行号，不接受“建议优化”这种空话……' };
const R2 = { title: 'google/eng-practices', kind: '开源', cat: 'dev', bits: ['外部资料', '★ 20.4k', '最近提交 2026-10-02'], note: '评审标准写得最清楚的一份，新人入职必读',
  snippet: 'Google 的工程实践文档。<mark>Code Review</mark> Developer Guide 分两部分：评审者怎么看一个改动、作者怎么让改动容易被评审。核心原则是“只要改动让代码库整体变好，就应该通过”……' };
const R3 = { title: '如何做好一次<b>代码评审</b>：从“挑错”到“共同负责”', kind: '网页', cat: 'reading', bits: ['外部资料', 'sspai.com', '10 月 9 日'], badges: [['warn', '2 处未核实']],
  snippet: '评审不是找茬。作者列了五个容易踩的坑：一次提交太大、只看风格不看逻辑、评论里不给理由、拖着不回复、把个人偏好当规范。每条都配了一个真实的<mark>评审</mark>对话做例子……' };
const R4 = { title: '网址：代码评审', kind: '网址', bits: ['7 个链接', '11 月 30 日更新'], snippet: 'Conventional Comments：给评审意见加统一前缀的约定 · Graphite：<mark>代码评审</mark>的最佳实践 · 腾讯技术工程《我们怎么做 Code Review》……' };
const R5 = { title: 'reviewdog/reviewdog', kind: '开源', cat: 'dev', bits: ['外部资料', '★ 8.1k', '最近提交 2025-03-14'], badges: [['warn', '久未更新']],
  snippet: '把各种 lint 工具的输出变成 Pull Request 上的<mark>评审</mark>意见，支持 GitHub、GitLab、Gerrit。' };

const READER = `<div class="reader">
  <div class="reader-bar"><span class="tag">流程卡</span><span>第 1–34 行，共 212 行</span><span class="spacer"></span><a class="btn sm ghost" href="#">${I('ext', 's16')}打开来源</a><button class="ic sq" aria-label="收起">${I('up', 's16')}</button></div>
  <div class="prose">
    <h2>什么时候用</h2>
    <p>提交合并请求之前，或者接手别人的改动、需要快速判断能不能合的时候。</p>
    <h2>步骤</h2>
    <ol><li>在仓库根目录运行 <code>/review</code>，只传改动的文件，不要整个仓库。</li><li>先看“正确性”一层的意见，逐条确认或驳回；驳回要写理由。</li><li>再看可读性和测试。风格问题交给格式化工具，不在评审里讨论。</li></ol>
    <pre><code>git diff --name-only origin/main... | xargs claude -p "/review"</code></pre>
    <blockquote>适用版本：Claude Code 2.x · 最后验证：2026-11-28</blockquote>
  </div>
  <div class="reader-foot"><button class="btn sm">读原文</button><span class="help">流程卡由模型提炼，和原文冲突时以原文为准</span></div>
</div>`;

const SKEL = `<div class="results" aria-busy="true" aria-label="查找中">${[0, 1, 2].map(i => `<div class="result"><span class="skel title" style="width:${[46, 30, 58][i]}%"></span><span class="skel w30" style="margin-top:12px"></span><span class="skel w80" style="margin-top:12px"></span><span class="skel w60" style="margin-top:8px"></span></div>`).join('')}</div>`;

/* ---------- 抽屉 ---------- */
const BODY_MD = `## 什么时候用

提交合并请求之前，或者接手别人的改动、需要快速判断能不能合的时候。

## 步骤

1. 在仓库根目录运行 \`/review\`，只传改动的文件。
2. 先看“正确性”一层的意见，逐条确认或驳回。
3. 再看可读性和测试。

\`\`\`bash
git diff --name-only origin/main... | xargs claude -p "/review"
\`\`\``;
const drawerShell = (tab, body, foot, title = '用 Claude Code 做代码评审：团队约定的流程和提示词') => `<div class="drawer-back"></div>
<aside class="drawer on" role="dialog" aria-modal="true" aria-label="编辑">
  <div class="drawer-head"><h3>${title}</h3><span class="spacer"></span><button class="ic" aria-label="关闭（Esc）">${I('x')}</button></div>
  <div class="drawer-body">
    <div class="seg block" role="tablist"><button role="tab" aria-selected="${tab === 0}">内容</button><button role="tab" aria-selected="${tab === 1}">历史版本<span class="count">3</span></button></div>
    ${body}
  </div>
  <div class="drawer-foot">${foot}</div>
</aside>`;
const DR_EDIT = drawerShell(0, `
    ${field('标题', inp('用 Claude Code 做代码评审：团队约定的流程和提示词'))}
    <div class="grid2">${field('分类', sel(['dev', 'deploy', 'ai', 'reading']))}${field('标签', inp('代码评审，claude-code，团队流程', '逗号分隔'))}</div>
    ${field('备注', inp('', '这是什么、为什么存它'))}
    <label class="field grow"><span>正文（Markdown）· 改了正文会留下旧版，并在下次同步时重新生成流程卡</span><textarea class="input code" spellcheck="false">${BODY_MD}</textarea></label>`,
  `<button class="btn ghost danger">${I('trash', 's16')}删除</button><button class="btn ghost">${I('later', 's16')}放进待看</button><span class="spacer"></span><button class="btn">取消</button><button class="btn primary">保存</button>`);
const DR_HIST = drawerShell(1, `
    <p class="help">每次改正文，改之前的那一版会留在这里，最多留 10 版。标题、标签、备注的修改不产生版本。这里是你改过的正文；网页重新抓取时留下的旧原件在后台的详情里看。</p>
    <div class="vers" role="listbox" aria-label="历史版本">
      <div class="ver" role="option"><div class="body"><div>当前版本</div><div class="s">12 月 4 日 21:17 保存 · 4,180 字 · 3 段代码</div></div><span class="badge ok">当前</span></div>
      <div class="ver sel" role="option" aria-selected="true"><div class="body"><div>12 月 4 日 21:17 之前</div><div class="s">11 月 30 日 10:02 保存 · 3,920 字 · 3 段代码</div></div>${I('right', 's16')}</div>
      <div class="ver" role="option"><div class="body"><div>11 月 30 日 10:02 之前</div><div class="s">11 月 28 日 16:40 保存 · 4,010 字 · 3 段代码</div></div>${I('right', 's16')}</div>
      <div class="ver" role="option"><div class="body"><div>入库时的版本</div><div class="s">11 月 28 日 15:12 入库 · 3,640 字 · 2 段代码</div></div>${I('right', 's16')}</div>
    </div>
    <div class="section-title" style="margin:4px 0 -6px"><b>这一版和当前版本的差别</b><span class="spacer"></span><span>+16 行　−2 行</span></div>
    <div class="diff" aria-label="差异">
      <div class="gap">第 1–17 行相同</div>
      <div>2. 先看“正确性”一层的意见，逐条确认或驳回。</div>
      <div class="del">3. 再看可读性。</div>
      <div class="add">3. 再看可读性和测试。风格问题交给格式化工具，不在评审里讨论。</div>
      <div class="add">4. 评审意见必须带文件名和行号。</div>
      <div> </div>
      <div class="gap">第 22–190 行相同</div>
      <div class="add">## 常见问题</div>
      <div class="add">改动超过 400 行时先拆分，再评审。</div>
    </div>`,
  `<button class="btn ghost">查看这一版全文</button><span class="spacer"></span><button class="btn">${I('history', 's16')}把这一版填回正文</button>`);
const DR_RESTORED = DR_EDIT.replace('<div class="grid2">', banner('info', 'history', '已填入 <b>11 月 30 日 10:02</b> 的版本，还没有保存。点“保存”后生效，当前的正文会留作一个历史版本。', '<button class="btn sm ghost">撤回</button>') + '<div class="grid2">');

const BEHIND = view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(stitle('5 条结果 · 0.21 秒 · 关键词', sortSel) + `<div class="results">${result(R1)}${result(R2)}${result(R3)}${result(R4)}</div>`) });
const HOME_IDLE = view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 2 }) });

const HOME_GUEST = view({ guest: true, home: true, box: sbox({ text: '代码评审', caret: false }) });

/* ---------- 页面 ---------- */
const A = sec('idle', 'A', '空闲', '主页除了标志、输入框和一行快捷入口之外没有别的东西。输入框在页面高度 24% 处，输入之后移到顶部。',
  spec('A1', '未登录', '右上角是“登录”。可以先输入，第一次查找或添加时弹出登录。',
    view({ guest: true, home: true, box: sbox() + `<p class="hint">按 <kbd>/</kbd> 调出命令　<kbd>Ctrl</kbd> <kbd>I</kbd> 添加</p>` }), { h: 430 }),
  spec('A2', '已登录，没有到期的事', '快捷行只在登录后出现；数字是待看未读数和未完成提醒数。',
    view({ home: true, box: sbox({ cls: 'is-focus', caret: true }), below: quick({ later: 3, remind: 4 }) }), { h: 430 }),
  spec('A3', '已登录，有到期提醒和待处理', '到期提醒直接列在输入框下面，最多 5 条；头像上的红点表示后台有待处理的内容。',
    view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 2 }) + DUE }), { h: 520 }),
  spec('A4', '同 A3，暗色', '', view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 2 }) + DUE }), { h: 520, theme: 'dark' }),
  spec('A5', '只读令牌', '加号禁用，悬停提示“这个令牌只有读权限，不能添加”；结果里没有编辑图标。',
    view({ home: true, box: sbox({ dis: true }), below: quick({}) }), { h: 360 }),
  spec('A6', '第一次使用：库是空的', '登录后库里一篇都没有时，快捷行换成一句引导，指向唯一的下一步。',
    view({ home: true, box: sbox(), below: `<p class="hint">库里还没有内容。点左边的 ${I('plus', 's14')} 粘贴一个链接，或者 <button class="linkbtn">导入浏览器书签</button>。</p>` }), { h: 360 }),
);

const B = sec('slash', 'B', '命令菜单', '在输入框开头输入 / 弹出。中文、拼音首字母、英文别名都能过滤；右侧说明随查找/添加模式变化。确认后命令变成输入框里的小标签，退格可删。',
  spec('B1', '查找模式输入 /', '“导入”在查找模式下不可用，置灰并说明原因。',
    view({ home: true, box: sbox({ text: '/', menu: slash({}) }) }), { h: 850 }),
  spec('B2', '继续输入过滤', '输入 /w：前缀匹配到“网页”“网址”（别名 wy、wz、web）。分类组没有匹配项时整组不显示。',
    view({ home: true, box: sbox({ text: '/w', menu: slash({ filter: ['网页', '网址'], cats: false, sel: 0 }) }) }), { h: 560 }),
  spec('B3', '添加模式输入 /（暗色）', '说明文字换成“怎么存”。',
    view({ home: true, box: sbox({ add: true, text: '/', menu: slash({ add: true, sel: 5 }) }) }), { h: 850, theme: 'dark' }),
  spec('B4', '命令已确认', '命令是标签；后面接着输入内容。类型命令和分类命令可以连用。',
    view({ home: true, box: sbox({ chips: ['开源', 'dev'], text: '代码评审' }), below: quick({ later: 3, remind: 4 }) }), { h: 400 }),
);

const C = sec('search', 'C', '查找', '回车或点右边的按钮查找。筛选行在第一次查找之后才出现，选了立即重新查；筛选和输入框里的命令是同一件事。',
  spec('C1', '查找中', '0.3 秒内出结果不显示骨架；语义检索时在骨架上方加一行“语义检索中，可能需要几十秒…”。',
    view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(`<div class="loading-line"><span class="spinner"></span>查找中…</div>` + SKEL) }), { h: 520 }),
  spec('C2', '结果，鼠标停在第二条上', '悬停时右端出现编辑图标（键盘聚焦时同样出现）。标题点开就地阅读。',
    view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(stitle('5 条结果 · 0.21 秒 · 关键词', sortSel) + `<div class="results">${result(R1)}${result({ ...R2, hover: true })}${result(R3)}${result(R4)}${result(R5)}</div>`) })),
  spec('C3', '展开阅读', '流程卡在前；“读原文”接着往下加载，每次 120 行。',
    view({ box: sbox({ chips: ['笔记'], text: '代码评审', caret: false }), below: filters({ type: '笔记' }) + out(stitle('1 条结果 · 0.12 秒 · 关键词', sortSel) + `<div class="results">${result({ ...R1, reader: READER })}</div>`) })),
  spec('C4', '带筛选的结果（暗色）', '选了非默认值的筛选项用强调色标出，末尾出现“清除筛选”。',
    view({ box: sbox({ chips: ['开源'], text: '代码评审', caret: false }), below: filters({ type: '开源', time: '最近一年' }) + out(stitle('2 条结果 · 0.18 秒 · 关键词', sortSel) + `<div class="results">${result({ ...R2, hover: true })}${result(R5)}</div>`) }), { theme: 'dark' }),
  spec('C7', '网址文档：每条带简介和标签（0.4）', '同一主题的网址合成一篇。0.4 起每条有模型写的一句简介和标签；链接在新标签页打开。',
    view({ box: sbox({ chips: ['网址'], text: '代码评审', caret: false }), below: filters({ type: '网址' }) + out(`<div class="results">${result({ ...R4, snippet: '', reader: `<div class="reader"><div class="reader-bar"><span class="tag">7 个链接</span><span>主题：代码评审</span><span class="spacer"></span><button class="ic sq" aria-label="收起">${I('up', 's16')}</button></div>
    <div class="linklist">
      <div><a href="#">Conventional Comments</a><span class="u">conventionalcomments.org</span><p>给评审意见加统一前缀（praise、nitpick、issue…）的约定，让语气和严重程度一眼能看出来。</p><div class="row"><span class="tag">代码评审</span><span class="tag">沟通</span><span class="tag">规范</span><span class="muted">11 月 30 日</span></div></div>
      <div><a href="#">Code review best practices</a><span class="u">graphite.dev/blog/code-review-best-practices</span><p>从提交大小、响应时间、评论写法三个方面讲怎么让评审更快。</p><div class="row"><span class="tag">代码评审</span><span class="tag">团队流程</span><span class="muted">11 月 30 日</span></div></div>
      <div><a href="#">我们怎么做 Code Review</a><span class="u">cloud.tencent.com/developer/article/1602254</span><p class="muted">没有简介（存的时候模型不可用）</p><div class="row"><span class="muted">11 月 12 日</span></div></div>
    </div></div>` })}</div>`) }), { h: 560 }),
  spec('C5', '没有结果', '给出三个具体的下一步，其中一个可以直接点。',
    view({ box: sbox({ chips: ['开源'], text: 'k8s 灰度发布 回滚', caret: false }), below: filters({ type: '开源' }) + out(empty('search', '没有找到', '换一组更少、更准的词；去掉类型或分类；只能描述现象时用语义检索。', `<div class="row" style="justify-content:center"><button class="btn sm">去掉“开源”再找</button><button class="btn sm">用语义检索再找</button></div>`)) }), { h: 420 }),
  spec('C6', '出错', '错误横幅写清发生了什么、现在能做什么；输入内容保留。',
    view({ box: sbox({ text: '显卡驱动 掉卡', caret: false }), below: filters({ deep: true }) + out(banner('bad', 'alert', '<b>语义检索没有完成</b><br>常驻 QMD 没有响应（等了 60 秒）。关键词查找不受影响。', '<button class="btn sm">改用关键词</button>')) }), { h: 300 }),
);

const D = sec('add', 'D', '添加', '点加号（Ctrl+I）进入：加号转成 ×，边框换成强调色。Enter 换行，输入框随内容长高（最多 8 行）；停顿 300 毫秒后在本机识别，下方展开设置。“添加”在设置面板右下角，Ctrl+Enter 提交。',
  spec('D1', '刚进入添加模式', '还没有内容时不展开设置，只换提示语。',
    view({ home: true, box: sbox({ add: true, caret: true }), below: `<p class="hint"><kbd>Enter</kbd> 换行　<kbd>Ctrl</kbd> <kbd>Enter</kbd> 添加　<kbd>Esc</kbd> 回到查找</p>` }), { h: 340 }),
  spec('D2', '网页', '一个普通网址。链接旁边的文字自动填进备注。',
    view({ home: true, box: sbox({ add: true, text: 'https://sspai.com/post/93210 讲 RAG 评测的，周末看' }), below: setup({ kind: '网页', summary: '1 个链接 · sspai.com · 抓全文、清洗、归档',
      fields: catField() + tagField() + noteField('讲 RAG 评测的，周末看'), checks: laterChk(true) + privChk() }) }), { h: 520 }),
  spec('D3', '开源', 'GitHub / Gitee 项目地址。混进了不是项目的链接时说明会跳过。',
    view({ home: true, box: sbox({ add: true, cls: 'multi', text: 'https://github.com/astral-sh/uv\nhttps://github.com/pydantic/pydantic-ai\nhttps://docs.astral.sh/uv/' }), below: setup({ kind: '开源', summary: '2 个项目 · 另有 1 个不是项目地址，会跳过',
      fields: catField('dev') + tagField('python') + noteField(), checks: laterChk() }) }), { h: 560 }),
  spec('D4', '网址', '只存链接，不抓全文。网址前后的几个短词自动认成标签，预填在标签框里，可以改；写成一句话的留作备注。按主题合并成篇。',
    view({ home: true, box: sbox({ add: true, chips: ['网址'], text: 'RAG 评测 https://sspai.com/post/93210 讲得很清楚，周末看。' }), below: setup({ kind: '网址', summary: '1 个网址，只存链接不抓全文',
      fields: field('主题', inp('', '未分组')) + field('标签', inp('RAG，评测', '逗号分隔') + '<small class="taghint">从网址旁边的文字里认出来的，可以改；模型给的标签会补在后面</small>') + noteField('讲得很清楚，周末看。') }) }), { h: 520 }),
  spec('D5', '笔记', '有换行或超过 120 字的文字。里面的链接原样保留、不抓取。',
    view({ home: true, box: sbox({ add: true, cls: 'multi', text: '# 4090 掉卡排查\n\n现象：训练跑到一半 nvidia-smi 报 Unable to determine the device handle。\n原因：电源线一拖二，瞬时功耗超了。\n处理：换成两根独立的 12VHPWR 线，之后一周没再出现。' }), below: setup({ kind: '笔记', summary: '96 字，里面的链接原样保留、不抓取',
      fields: catField('troubleshooting') + tagField('显卡，电源') + noteField(), checks: privChk() }) }), { h: 620 }),
  spec('D6', '备忘', '120 字以内、没有换行。原样保存，不交给模型，没有分类。',
    view({ home: true, box: sbox({ add: true, text: '打印机在 3 楼东侧，驱动选 HP M479 PCL6' }), below: setup({ kind: '备忘', summary: '22 字，原样保存，不交给模型',
      fields: field('标签', inp('', '逗号分隔'), 'wide') }) }), { h: 420 }),
  spec('D7', '提醒：认出了时间', '时间由规则识别，结果显示出来，可以手动改。',
    view({ home: true, box: sbox({ add: true, chips: ['提醒'], text: '每月 1 号 交房租 4200' }), below: setup({ kind: '提醒', summary: '不进知识库，Agent 查不到', ok: '添加提醒',
      banner: banner('info', 'bell', '<b>2027 年 1 月 1 日 周五 9:00</b>，每月重复　·　提醒内容：交房租 4200'),
      fields: field('时间', `<input class="input" type="datetime-local" value="2027-01-01T09:00">`) + field('重复', sel(['每月', '不重复', '每天', '每个工作日', '每周', '每年'])) }) }), { h: 500 }),
  spec('D8', '提醒：没认出时间', '不能添加。错误就地说明怎么写，按钮禁用。',
    view({ home: true, box: sbox({ add: true, chips: ['提醒'], text: '给服务器续费' }), below: setup({ kind: '提醒', summary: '不进知识库，Agent 查不到', ok: '添加提醒', okDis: true,
      banner: banner('warn', 'alert', '没有看出时间：写上“明天 9 点”“周五”“每月 1 号”，或在下面选一个。'),
      fields: field('时间', `<input class="input" type="datetime-local" aria-invalid="true">`) + field('重复', sel(['不重复'])) }) }), { h: 500 }),
  spec('D9', '加密', '在这台设备上加密后存入保险箱。必须填一个明文标签。',
    view({ home: true, box: sbox({ add: true, chips: ['加密'], cls: 'multi', text: '账号 zhang.wei\n密码 ••••••••••••••\n动态口令种子 JBSW ••••' }), below: setup({ kind: '加密', summary: `${I('lock', 's14')} 在这台设备上加密，服务器只存密文；不交给模型，Agent 查不到`, ok: '加密并添加',
      fields: `<label class="field wide"><span>标签（明文，靠它搜索——别把密码本身写进标签）</span>${inp('公司 VPN 账号', '例如：公司 VPN 账号')}</label>` }) }), { h: 500 }),
  spec('D10', '加密：现在存不了', '两种原因各有一句说明和出路：页面不是 HTTPS；或还没有保险箱而网页不允许建。',
    view({ home: true, box: sbox({ add: true, chips: ['加密'], text: '家里路由器后台 admin / ••••••••' }), below: setup({ kind: '加密', summary: '', ok: '加密并添加', okDis: true,
      banner: banner('warn', 'lock', '<b>还没有保险箱</b><br>先在浏览器扩展里建，或在命令行运行 <code>kb vault init</code> 设一个主密码。建好之后回到这里就能存。') }) }), { h: 420 }),
  spec('D11', '导入：书签文件，带预览', '认出浏览器导出的书签；预览说明会怎么处理、多少已经在库里。',
    view({ home: true, box: sbox({ add: true, chips: ['导入'], ph: '拖入或选择：链接清单（txt）、浏览器书签（html）、一批文档或整个文件夹' }), below: setup({ kind: '文件', summary: '1 个文件', ok: '导入 186 个',
      extra: `<div class="files"><span class="chip"><span>bookmarks_2026_12_06.html</span><button aria-label="移除 bookmarks_2026_12_06.html">${I('x', 's14')}</button></span><button class="btn sm ghost">${I('plus', 's16')}选择文件</button><button class="btn sm ghost">${I('folder', 's16')}选择文件夹</button></div>
      ${banner('info', 'info', '<b>预览：共 214 个链接，其中 28 个已经在库里</b><br>这是浏览器书签文件，会按文件夹分主题存为网址，不抓全文。')}
      <div class="preview-list"><div><span class="u">书签栏 / AI</span><span class="f">41 个</span></div><div><span class="u">书签栏 / 运维</span><span class="f">33 个</span></div><div><span class="u">书签栏 / 待读</span><span class="f">57 个 · 12 个已在库里</span></div><div><span class="u">其他书签 / 设计</span><span class="f">29 个</span></div><div><span class="u">其他书签 / 未分组</span><span class="f">54 个 · 16 个已在库里</span></div></div>`,
      fields: field('主题', inp('', '按书签文件夹'), 'wide') }) }), { h: 660 }),
  spec('D12', '待看', '/待看 是加在文档上的标记：网址抓全文，文字原样存。',
    view({ home: true, box: sbox({ add: true, chips: ['待看'], text: 'https://simonwillison.net/2026/Nov/18/agents-in-production/' }), below: setup({ kind: '网页', summary: '1 个链接 · simonwillison.net · 存进去的同时放进待看队列',
      fields: catField() + tagField() + noteField(), checks: laterChk(true) + privChk() }) }), { h: 500 }),
  spec('D13', '文件：拖入中 → 已选', '拖到页面任何位置都进入添加模式。上：拖动中；下：放下之后。',
    `${topbar({})}<main class="stage home" style="padding-top:40px"><div class="sbox add drag" style="height:52px"><div class="sbox-drop">${I('upload')}&nbsp;松开鼠标，加入这 3 个文件</div></div>
    <div style="height:28px"></div>${sbox({ add: true, ph: '给这些文件写一句备注（可选）' })}
    ${setup({ kind: '文件', summary: '3 个文件 · 4.7 MB', extra: `<div class="files"><span class="chip"><span>租房合同-2026.pdf</span><button aria-label="移除">${I('x', 's14')}</button></span><span class="chip"><span>体检报告.pdf</span><button aria-label="移除">${I('x', 's14')}</button></span><span class="chip"><span>IMG_4471.jpg</span><button aria-label="移除">${I('x', 's14')}</button></span><button class="btn sm ghost">${I('plus', 's16')}选择文件</button></div>`,
      fields: catField('personal（仅本地）') + tagField() + noteField(), checks: chk('私密（只交给本地模型）', true, '', ' disabled') })}</main>`, { h: 560 }),
  spec('D14', '展开成大输入框', '点右侧的向下箭头：输入区约占 60% 屏高，箭头变成向上。适合写长笔记。',
    view({ box: sbox({ add: true, cls: 'big', right: 'up', chips: ['笔记'], text: '# 向量库选型记录\n\n## 候选\n\n- Qdrant：单机够用，过滤条件强\n- pgvector：少一个服务，但 HNSW 建索引慢\n- LanceDB：嵌入式，没有常驻进程\n\n## 结论\n\n先用 pgvector，数据过 500 万条再看。' }), below: setup({ kind: '笔记', summary: '87 字', fields: catField('ai') + tagField('向量库，选型') + noteField(), checks: privChk() }) }), { h: 640 }),
);

const TASKS_RUN = `<div class="card tasks" aria-live="polite">
  <div class="tasks-head"><span class="spinner"></span><b>正在处理 2 / 4</b><span class="spacer"></span><span class="help">可以继续做别的，结果会留在“最近”里</span></div>
  <div class="progress"><i style="width:50%"></i></div>
  ${task('已入库', 'ok', 'astral-sh/uv', 'dev · github.com/astral-sh/uv')}
  ${task('已入库', 'ok', 'pydantic/pydantic-ai', 'ai · github.com/pydantic/pydantic-ai')}
  ${task('处理中', 'info', 'https://sspai.com/post/93210', '正在清洗和分类')}
  ${task('排队中', '', 'https://simonwillison.net/2026/Nov/18/agents-in-production/', '')}
</div>`;
const TASKS_DONE = `<div class="card tasks">
  <div class="tasks-head">${I('okc')}<b>处理完成</b><span class="muted">3 篇已入库，1 篇待确认，1 个失败</span><span class="spacer"></span><button class="btn sm ghost">收起</button></div>
  ${task('已入库', 'ok', 'RAG 评测到底该测什么：从召回率到“答对了吗”', 'ai · sspai.com/post/93210')}
  ${task('待确认', 'warn', 'Agents in production: what we learned', 'ai · simonwillison.net', '分类把握只有 0.42（低于 0.6）；清洗时删掉了 62% 的内容')}
  ${task('已存在', '', 'astral-sh/uv', 'github.com/astral-sh/uv', '', false, '<div class="s">已经存过，内容没有变化</div>')}
  ${task('失败', 'bad', 'https://mp.weixin.qq.com/s/Zk3xQ0aB9', '', '抓取失败：页面要求验证（环境异常）。用浏览器扩展保存这一页可以绕过。', true, '<div class="row" style="margin-top:6px"><button class="btn sm">重试</button></div>')}
</div>
${banner('warn', 'inbox', '有 1 篇文档需要你确认后才会入库。', '<a class="btn sm" href="#">去处理</a>')}
<p class="help" style="text-align:center">索引会在约 60 秒后自动更新，之后就能搜到。</p>`;
const TASKS_HELD = `<div class="card tasks">
  <div class="tasks-head">${I('shield')}<b>已拦下 1 篇</b><span class="muted">内容里像是有密钥或证件号，没有发往任何模型</span></div>
  ${task('已拦下', 'warn', '生产环境部署备忘.md', '笔记 · 3.1 KB', '', false, held())}
</div>`;

const E = sec('after', 'E', '提交之后', '提交立即返回，设置面板换成进度。每个来源一行：排队中 → 处理中 → 已入库 / 待确认 / 已拦下 / 失败。直存的类型（备忘、网址、提醒、加密）不排队，只给一条提示。',
  spec('E1', '处理中', '', view({ box: sbox({ ph: '搜索，或输入 / 使用命令' }), below: out(TASKS_RUN) }), { h: 420 }),
  spec('E2', '处理完成，结果不一', '每种结果都说明原因；需要人处理的给出入口。', view({ dot: true, box: sbox({}), below: out(TASKS_DONE) }), { h: 560 }),
  spec('E3', '敏感信息被拦下', '先说明“没有外发”，列出命中的片段（打码显示），再给四个出路；默认推荐的是不外发。', view({ box: sbox({}), below: out(TASKS_HELD) }), { h: 420 }),
  spec('E4', '直存：一条提示就够', '备忘、网址、提醒、加密存完回到空闲状态，底部出现提示条，4 秒后消失。',
    view({ home: true, box: sbox(), below: quick({ later: 3, remind: 5 }), over: toast('已设好提醒：1 月 1 日 周五 9:00（每月）· 交房租 4200') }), { h: 400 }),
  spec('E5', '“是误报”的二次确认', '放行意味着内容会发给外部模型，说清后果；确认按钮写动作本身。',
    view({ box: sbox({}), below: out(TASKS_HELD), over: dialog('确认是误报？', '<p>内容会原样发给外部模型处理，并可能进入 Git 镜像。</p>', '<button class="btn">取消</button><button class="btn primary">原样处理</button>') }), { h: 420 }),
);

const RECENT = stitle('今天') + `<div class="results">
${result({ title: 'RAG 评测到底该测什么：从召回率到“答对了吗”', kind: '网页', cat: 'ai', bits: ['14:32'], later: true })}
${result({ title: '打印机在 3 楼东侧，驱动选 HP M479 PCL6', kind: '备忘', bits: ['11:05'] })}
${result({ title: 'RAG 评测流程示意图', kind: '图片', cat: 'ai', bits: ['来自 <a href="#">RAG 评测到底该测什么</a>', '10:52'] })}
${result({ title: 'Agents in production: what we learned', kind: '网页', cat: 'ai', badges: [['warn', '待确认']], bits: ['10:48'], plain: true })}
</div>` + stitle('昨天') + `<div class="results">
${result({ title: 'astral-sh/uv', kind: '开源', cat: 'dev', bits: ['22:10'] })}
${result({ title: '4090 掉卡排查', kind: '笔记', cat: 'troubleshooting', bits: ['19:26'] })}
${result({ title: 'https://mp.weixin.qq.com/s/Zk3xQ0aB9', kind: '网页', badges: [['bad', '失败']], bits: ['18:02'], plain: true })}
</div>` + stitle('本周') + `<div class="results">
${result({ title: '网址：代码评审', kind: '网址', bits: ['11 月 30 日'] })}
</div>`;
const LATER = stitle('还没看的 3 条 · 先存的在前') + `<div class="results">
${result({ title: 'Agents in production: what we learned', kind: '网页', cat: 'ai', bits: ['simonwillison.net', '11 月 19 日存入'], later: true })}
${result({ title: 'PostgreSQL 18 的异步 I/O 到底快了多少', kind: '网页', cat: 'dev', bits: ['postgres.fm', '11 月 26 日存入'], later: true })}
${result({ title: 'RAG 评测到底该测什么：从召回率到“答对了吗”', kind: '网页', cat: 'ai', bits: ['sspai.com', '今天存入'], later: true, hover: true })}
</div>`;
const REMINDS = stitle('未完成的提醒 5 条', '<div class="seg sm"><button class="on">只看未完成</button><button>包括已完成</button></div>') + `<div class="reminds">
${remind({ text: '给阿里云轻量服务器续费（pkbs 中心机）', when: '今天 9:00', due: true, recur: '每年' })}
${remind({ text: '回复李工关于向量库选型的邮件', when: '昨天 18:00', due: true })}
${remind({ text: '周会前把评测结果贴到文档里', when: '明天 周一 9:30', recur: '每周一' })}
${remind({ text: '体检', when: '12 月 12 日 周六 8:00' })}
${remind({ text: '交房租 4200', when: '1 月 1 日 周五 9:00', recur: '每月' })}
</div><p class="help">没有配置推送，到期只在这里提示。推送地址在 <code>kb.toml</code> 的 <code>[remind]</code> 里设置。</p>`;
const VAULT = can => stitle(`${I('lock', 's16')}<b>保险箱</b> 4 条 · 只按标签找${can ? '' : ' · 内容要在浏览器扩展或命令行里查看'}`, can ? '<button class="btn sm ghost">' + I('lock', 's16') + '锁上（4:12 后自动锁）</button>' : '') + `<div class="reminds">
${vrow('公司 VPN 账号', '12 月 2 日', 'v_8k2m', can)}
${vrow('阿里云 RAM 子账号 AccessKey', '11 月 21 日', 'v_3fq9', can)}
${vrow('护照号', '10 月 30 日', 'v_x71c', can)}
${vrow('家里路由器后台', '9 月 14 日', 'v_b0tz', can)}
</div>`;

const F = sec('lists', 'F', '列表类命令', '/最近、/待看、/提醒、/加密 在查找模式下直接列出内容，后面可以跟关键词缩小范围。',
  spec('F1', '/最近', '按天分组。还没入库的条目标题不可点，带状态徽标。', view({ dot: true, box: sbox({ chips: ['最近'], caret: true, ph: '后面可以跟天数，例如 7' }), below: out(RECENT) })),
  spec('F2', '/待看', '先存的在前。看完点“标为已读”，就地变成“已读”。', view({ box: sbox({ chips: ['待看'], caret: true, ph: '在待看里找' }), below: out(LATER) }), { h: 460 }),
  spec('F3', '/提醒', '到期的排在最前，左侧一条红线并写明“已到期”。圆圈是完成，重复的提醒完成后自动排到下一次。', view({ box: sbox({ chips: ['提醒'], caret: true, ph: '在提醒里找' }), below: out(REMINDS) })),
  spec('F4', '/提醒（暗色）', '', view({ box: sbox({ chips: ['提醒'], caret: true, ph: '在提醒里找' }), below: out(REMINDS) }), { theme: 'dark' }),
  spec('F5', '/加密：网页不能解锁（默认）', '只能按标签找、改标签、删除。说明内容去哪里看。', view({ box: sbox({ chips: ['加密'], caret: true, ph: '按标签找' }), below: out(VAULT(false)) }), { h: 480 }),
  spec('F6', '/加密：允许网页解锁，已解锁', '<code>[vault] web_unlock = true</code> 时多一个“查看”。解锁 5 分钟后自动锁上，随时可以手动锁。', view({ box: sbox({ chips: ['加密'], caret: true, ph: '按标签找' }), below: out(VAULT(true)) }), { h: 480 }),
  spec('F7', '解锁保险箱', '第一次点“查看”时询问主密码。', view({ box: sbox({ chips: ['加密'], caret: false, ph: '按标签找' }), below: out(VAULT(true)),
    over: dialog('解锁保险箱', `<p>主密码只在这个页面里用来解密，不会发给服务器。5 分钟不用自动锁上。</p><input class="input lg is-focus" type="password" value="correcthorse" aria-label="主密码" style="margin-top:14px">`, '<button class="btn">取消</button><button class="btn primary">解锁</button>') }), { h: 480 }),
  spec('F8', '查看内容', '查看窗口 1 分钟后自动关闭；复制后提示清剪贴板。', view({ box: sbox({ chips: ['加密'], caret: false, ph: '按标签找' }), below: out(VAULT(true)),
    over: dialog('公司 VPN 账号', `<pre class="secret">账号 zhang.wei\n密码 Tr4verse-Lantern-09\n动态口令种子 JBSWY3DPEHPK3PXP</pre><p class="help" style="margin-top:10px">${I('clock', 's14')} 48 秒后自动关闭</p>`, `<button class="btn">${I('copy', 's16')}复制</button><button class="btn primary">关闭</button>`) + toast('已复制。用完记得清掉剪贴板') }), { h: 480 }),
  spec('F9', '空的列表', '每个列表的空态都告诉人怎么放进第一条。', view({ box: sbox({ chips: ['待看'], caret: true, ph: '在待看里找' }), below: out(empty('later', '待看队列是空的', '点左边的加号，用 /待看 把想以后再看的链接或文字放进来。')) }), { h: 340 }),
);

const G = sec('drawer', 'G', '编辑抽屉', '从结果的编辑图标打开，从右侧滑入（520 宽，手机全屏）。0.4 增加“历史版本”页签。保存是唯一的主操作；删除在左下角，要二次确认。',
  spec('G1', '内容', '标题、分类、标签、备注、正文。', BEHIND + DR_EDIT, { h: 760 }),
  spec('G2', '历史版本（0.4 新增）', '改正文前的旧版留在这里（最多 10 版）。选中一版看它和当前的差别；“填回正文”只是把它放进编辑框，要再点保存才生效（保存时当前这版也会留下）。', BEHIND + DR_HIST, { h: 760 }),
  spec('G3', '删除确认', '说明会发生什么、什么不会发生；确认按钮是红色实心。', BEHIND + DR_EDIT + dialog('删除这篇文档？', '<p>《用 Claude Code 做代码评审：团队约定的流程和提示词》会从知识库和索引里移除。原件仍留在 <code>sources/</code> 里。</p>', '<button class="btn">取消</button><button class="btn danger solid">删除</button>'), { h: 760 }),
  spec('G4', '有没保存的修改就关闭', '点遮罩、按 Esc 或点 × 时，如果改过内容先问一句。', BEHIND + DR_EDIT + dialog('放弃修改？', '<p>正文和标签有改动还没有保存。</p>', '<button class="btn">继续编辑</button><button class="btn danger">放弃修改</button>'), { h: 760 }),
  spec('G5', '还没入库的条目', '状态不是“已入库”或“待确认”时没有可改的文档，只能删除。', BEHIND + `<div class="drawer-back"></div><aside class="drawer on" role="dialog" aria-label="编辑"><div class="drawer-head"><h3>https://mp.weixin.qq.com/s/Zk3xQ0aB9</h3><span class="spacer"></span><button class="ic" aria-label="关闭">${I('x')}</button></div>
    <div class="drawer-body">${banner('warn', 'alert', '这条的状态是“失败”，还没有可以修改的文档，只能删除或重试。')}<dl class="kv"><dt>来源</dt><dd>https://mp.weixin.qq.com/s/Zk3xQ0aB9</dd><dt>错误</dt><dd>抓取失败：页面要求验证（环境异常）</dd><dt>提交时间</dt><dd>昨天 18:02 · 张的 MacBook</dd></dl></div>
    <div class="drawer-foot"><button class="btn ghost danger">${I('trash', 's16')}删除</button><span class="spacer"></span><button class="btn">关闭</button><button class="btn primary">${I('refresh', 's16')}重试</button></div></aside>`, { h: 520 }),
  spec('G6', '填回之后（暗色）', '回到“内容”页签，正文已经换成那一版，顶部一条横幅说明还没保存，可以撤回。', BEHIND + DR_RESTORED, { h: 760, theme: 'dark' }),
  spec('G7', '标签输入：提示已有的标签', '0.4：输入时列出已有标签里最接近的几个和使用次数，↑↓ 选、Enter 填入；直接打字也可以新建。主页的添加面板和后台详情里的标签框同样处理。', `<div style="padding:20px;background:var(--surface);min-height:230px"><label class="field" style="max-width:340px"><span>标签</span><input class="input is-focus" value="代码评审，clau" role="combobox" aria-expanded="true" aria-autocomplete="list"></label><div class="menu" role="listbox" style="width:340px;margin-top:6px;animation:none"><div class="menu-item sel" role="option" aria-selected="true"><span class="tag">claude-code</span><span class="end">38 篇</span></div><div class="menu-item" role="option"><span class="tag">claude-api</span><span class="end">7 篇</span></div><div class="menu-item" role="option"><span class="tag">claude-skills</span><span class="end">4 篇</span></div><div class="menu-label">没有合适的就接着打字，逗号结束</div></div></div>`, { w: 'w-third' }),
);

const LOGIN = err => `<div class="overlay"><form class="dialog login-card" aria-label="登录">
  <h3>登录</h3><p>输入这台设备的访问令牌。</p>
  <input class="input lg mono${err ? '' : ' is-focus'}" type="password" value="${err ? 'kb_xxxxxxxxxxxxxxxx' : ''}" placeholder="kb_…" aria-label="访问令牌"${err ? ' aria-invalid="true"' : ''}>
  ${err ? `<div class="err" role="alert">${I('alert', 's16')}令牌不对，或者已经被吊销。检查是否粘贴完整。</div>` : ''}
  <button class="btn primary lg block">登录</button>
  <details${err ? '' : ' open'}><summary>没有令牌？</summary><p style="margin-top:8px;font-size:var(--fs-sm)">在中心机上运行 <code>kb token add 设备名 --scope write</code>，把输出的令牌粘贴到这里。要进管理后台，用 <code>--scope admin</code>。</p></details>
</form></div>`;
const KEYS = dialog('快捷键和命令', `<table class="keys" style="margin-top:12px">
<tr><td><kbd>/</kbd></td><td>回到输入框；在输入框开头输入 / 调出命令</td></tr>
<tr><td><kbd>Ctrl</kbd> <kbd>K</kbd></td><td>回到输入框并全选</td></tr>
<tr><td><kbd>Ctrl</kbd> <kbd>I</kbd></td><td>切换查找 / 添加</td></tr>
<tr><td><kbd>Enter</kbd></td><td>查找时：搜索（<kbd>Shift</kbd> <kbd>Enter</kbd> 换行）。添加时：换行</td></tr>
<tr><td><kbd>Ctrl</kbd> <kbd>Enter</kbd></td><td>添加时：提交</td></tr>
<tr><td><kbd>↑</kbd> <kbd>↓</kbd></td><td>在命令菜单里移动；<kbd>Enter</kbd> 或 <kbd>Tab</kbd> 确认</td></tr>
<tr><td><kbd>Esc</kbd></td><td>逐层退出：命令菜单 → 大输入框 → 清空输入 → 添加模式 → 搜索结果</td></tr>
<tr><td><kbd>?</kbd></td><td>打开这张表</td></tr></table>
<p class="help" style="margin-top:14px">命令既可以写中文，也可以写拼音首字母或英文，例如 /开源、/ky、/github、/g 是同一个。没点加号时命令用来筛选，点了加号用来决定怎么存。Mac 上 Ctrl 换成 ⌘。</p>`, '<button class="btn primary">知道了</button>', 'wide');
const MOBILE_HELP = dialog('在手机上使用', `<div class="stack" style="margin-top:12px">
${banner('info', 'phone', '用手机扫电脑上的这个地址，或直接在手机浏览器里打开 <b>https://pkbs.ai</b>，用同一个令牌登录。')}
<div><b style="font-size:var(--fs-md)">安卓（Chrome、Edge）</b><p>浏览器菜单里选“安装应用”。装好后，在任何应用里点“分享”，选 pkbs，链接、文字、图片和 PDF 就会带着进来。</p></div>
<div><b style="font-size:var(--fs-md)">iPhone、iPad（Safari）</b><p>点分享按钮，选“添加到主屏幕”。苹果不让网页应用出现在分享菜单里，要一步存链接，建一个快捷指令，“打开 URL”的地址填：</p></div>
<div class="copy-box"><code>https://pkbs.ai/?share=1&amp;url=</code><button class="btn sm">复制地址</button></div>
<p class="help">这几种方式用的都是浏览器里已有的登录，不需要把令牌写进书签或快捷指令。</p></div>`, '<button class="btn primary">知道了</button>', 'wide');

const H = sec('chrome', 'H', '登录、头像菜单、帮助', '右上角：未登录是“登录”按钮；登录后是圆形头像（令牌名的第一个字）。',
  spec('H1', '登录对话框', '只有一个输入框。输入框是密码类型，浏览器可以记住。', HOME_GUEST + LOGIN(false), { h: 520, w: 'w-half' }),
  spec('H2', '登录失败', '错误写在输入框下面，说明可能的原因；输入内容保留并全选。', HOME_GUEST + LOGIN(true), { h: 520, w: 'w-half' }),
  spec('H3', '头像菜单：管理员', '0.4：待处理是可以点的一行；外观改成三段切换（原来是点一次换一种）。', view({ dot: true, home: true, menu: amenu({ pending: 3 }), box: sbox(), below: quick({ later: 3, due: 2 }) }), { h: 420, w: 'w-half' }),
  spec('H4', '头像菜单：可提交令牌，保险箱已解锁（暗色）', '没有“进入管理”。保险箱解锁期间多一行“立即锁上”。', view({ home: true, menu: amenu({ scope: '可提交', priv: false, vault: '4:12', name: '张的 iPhone', theme: 'dark' }), box: sbox(), below: quick({ later: 3 }) }), { h: 420, w: 'w-half', theme: 'dark' }),
  spec('H5', '快捷键和命令', '按 ? 或从头像菜单打开。', HOME_IDLE + KEYS, { h: 600 }),
  spec('H6', '手机使用', '从头像菜单打开。不是 HTTPS 时顶部换成警告横幅。', HOME_IDLE + MOBILE_HELP, { h: 600 }),
);

/* ---------------- I 回来找你（0.6） ---------------- */
const WEEKLINE = `<p class="weekline">${I('spark', 's16')}<span>这一周存了 <b>23</b> 篇，待看里有 <b>3</b> 篇还没看</span><button class="linkbtn">看回顾</button><button class="ic sq" aria-label="这周不再提示" title="这周不再提示">${I('x', 's14')}</button></p>`;
const spark7 = [2, 5, 1, 0, 6, 4, 5];
const REVIEW = stitle('最近 7 天 · 12 月 2 日 – 12 月 8 日', '<div class="seg sm"><button class="on">7 天</button><button>30 天</button></div>') + `<div class="review">
  <div class="rv-nums">
    <div class="rv-num"><div class="l">存入</div><div class="n">23</div><div class="rv-spark" role="img" aria-label="每天存入：${spark7.join('、')}">${spark7.map(v => `<i style="height:${Math.max(8, v * 100 / 6)}%"></i>`).join('')}</div></div>
    <div class="rv-num"><div class="l">待看还没看</div><div class="n">3</div><div class="help">这周看完 2 篇</div></div>
    <div class="rv-num"><div class="l">等你处理</div><div class="n warn">2</div><div class="help">1 待确认 · 1 失败 <a href="#">去处理</a></div></div>
  </div>
  <div class="rv-row"><span class="lbl">存了什么</span><span class="tag">网页 11</span><span class="tag">开源 6</span><span class="tag">笔记 3</span><span class="tag">备忘 2</span><span class="tag">网址 1</span></div>
  <div class="rv-row"><span class="lbl">常用标签</span><button class="chip static">RAG<em>6</em></button><button class="chip static">评测<em>4</em></button><button class="chip static">Agent<em>4</em></button><button class="chip static">PostgreSQL<em>2</em></button><button class="chip static">显卡<em>2</em></button></div>
</div>` + stitle('放得最久的待看') + `<div class="results">
${result({ title: 'Agents in production: what we learned', kind: '网页', cat: 'ai', bits: ['simonwillison.net', '放了 19 天'], later: true })}
${result({ title: 'PostgreSQL 18 的异步 I/O 到底快了多少', kind: '网页', cat: 'dev', bits: ['postgres.fm', '放了 12 天'], later: true })}
</div>` + stitle('以前存的，也许现在用得上', '<button class="linkbtn">换一批</button>') + `<div class="results">
${result({ title: 'RAG 检索评测：我们踩过的五个坑', kind: '笔记', cat: 'ai', bits: ['自己写的', '2026 年 5 月 14 日存入'], why: '和这周存的《RAG 评测到底该测什么》同标签：RAG、评测' })}
${result({ title: 'explodinggradients/ragas', kind: '开源', cat: 'ai', bits: ['★ 9.8k', '2026 年 3 月 2 日存入'], why: '和这周存的 6 篇同标签：RAG' })}
${result({ title: '给团队写的 PostgreSQL 升级检查表', kind: '笔记', cat: 'deploy', bits: ['自己写的', '2025 年 11 月 20 日存入'], why: '一年前的这一周存的' })}
</div>`;
const rankRow = (n, r) => `<article class="result rank"><span class="rank-no">${n}</span>
  <button class="result-title">${r.title}</button>
  <div class="meta"><span class="stars">${I('star', 's14')}${r.stars}</span>${r.cat ? `<span class="tag">${r.cat}</span>` : ''}${(r.badges || []).map(([c, t]) => `<span class="badge ${c}">${t}</span>`).join('')}${r.bits.map(b => `<span class="sep">${b}</span>`).join('')}</div>
  ${r.note ? `<div class="note">备注：${r.note}</div>` : ''}
  <div class="acts"><button class="ic" aria-label="编辑" title="编辑">${I('edit')}</button></div></article>`;
const RANK = stitle('163 个开源项目 · 按星标数 · 星标数最近一次更新是 12 月 6 日', '<select class="select sm pill" aria-label="排序"><option>星标多的在前</option><option>最近有提交的在前</option><option>最近存入的在前</option></select>') + `<div class="results">
${rankRow(1, { title: 'ollama/ollama', stars: '158k', cat: 'ai', bits: ['Go', '最近提交 12 月 5 日'], note: '本地模型都靠它起' })}
${rankRow(2, { title: 'langgenius/dify', stars: '121k', cat: 'ai', bits: ['TypeScript', '最近提交 12 月 6 日'] })}
${rankRow(3, { title: 'astral-sh/uv', stars: '74.2k', cat: 'dev', bits: ['Rust', '最近提交 12 月 6 日'] })}
${rankRow(4, { title: 'google/eng-practices', stars: '20.4k', cat: 'dev', bits: ['最近提交 10 月 2 日'], note: '评审标准写得最清楚的一份，新人入职必读' })}
${rankRow(5, { title: 'reviewdog/reviewdog', stars: '8.1k', cat: 'dev', bits: ['Go', '最近提交 2025 年 3 月 14 日'], badges: [['warn', '久未更新']] })}
</div><div class="more"><button class="btn sm">再显示 50 个</button></div>`;
const linkRow = r => `<article class="result linkrow">
  <a class="result-title" href="#">${r.title}</a>
  <div class="meta"><span class="host">${r.host}</span>${r.from ? `<span class="sep">${r.from}</span>` : ''}<span class="sep">${r.when}</span>${(r.tags || []).map(t => `<span class="tag">${t}</span>`).join('')}</div>
  ${r.note ? `<p class="snippet">${r.note}</p>` : ''}
  <div class="acts"><button class="ic" aria-label="复制网址" title="复制网址">${I('copy')}</button></div></article>`;
const LINKS = dom => stitle(dom ? '4 个网址 · 只看 github.com' : '12 个网址 · 在标题、网址、说明和标签里找“评审”') + `<div class="domains" role="group" aria-label="按网站筛选"><span class="lbl">网站</span>
  <button class="chip static${dom ? ' accent' : ''}" aria-pressed="${dom ? 'true' : 'false'}">github.com<em>4</em></button><button class="chip static">sspai.com<em>3</em></button><button class="chip static">conventionalcomments.org<em>1</em></button><button class="chip static">graphite.dev<em>1</em></button><button class="chip static">其他<em>3</em></button>${dom ? '<button class="linkbtn">清除</button>' : ''}</div>
<div class="results">
${dom ? '' : linkRow({ title: 'Conventional Comments', host: 'conventionalcomments.org', from: '网址：代码<mark>评审</mark>', when: '11 月 30 日', tags: ['评审', '约定'], note: '给<mark>评审</mark>意见加统一前缀的约定' })}
${linkRow({ title: 'google/eng-practices', host: 'github.com/google/eng-practices', from: '已入库的开源项目', when: '10 月 12 日', tags: ['<mark>评审</mark>'] })}
${linkRow({ title: 'reviewdog/reviewdog', host: 'github.com/reviewdog/reviewdog', from: '已入库的开源项目', when: '9 月 3 日', tags: ['<mark>评审</mark>', 'CI'] })}
${dom ? '' : linkRow({ title: '如何做好一次代码<mark>评审</mark>：从“挑错”到“共同负责”', host: 'sspai.com/post/90412', from: '已入库的网页', when: '10 月 9 日' })}
${linkRow({ title: 'Graphite：代码<mark>评审</mark>的最佳实践（示例仓库）', host: 'github.com/withgraphite/graphite-cli', from: '网址：代码<mark>评审</mark>', when: '11 月 30 日' })}
</div>`;
const relItem = (t, kind, why, when) => `<li><a href="#">${t}</a><span class="tag">${kind}</span><span class="why">${why}</span><span class="when">${when}</span></li>`;
const RELATED = `<div class="related" aria-label="库里相关的"><div class="related-head">${I('link', 's16')}<b>库里相关的</b><span class="muted">3 篇</span></div><ul>
${relItem('RAG 检索评测：我们踩过的五个坑', '笔记', '同标签：RAG、评测', '5 月 14 日')}
${relItem('explodinggradients/ragas', '开源', '这篇里提到了它', '3 月 2 日')}
${relItem('评测集怎么攒：从线上日志里挑问题', '网页', '同站：sspai.com · 同标签：评测', '8 月 21 日')}
</ul></div>`;
const READER_REL = READER.replace('<div class="reader-foot">', RELATED + '<div class="reader-foot">');
const TASKS_REL = `<div class="card tasks">
  <div class="tasks-head">${I('okc')}<b>处理完成</b><span class="muted">2 篇已入库</span><span class="spacer"></span><button class="btn sm ghost">收起</button></div>
  ${task('已入库', 'ok', 'RAG 评测到底该测什么：从召回率到“答对了吗”', 'ai · sspai.com/post/93210', '', false, `<details class="rel-fold" open><summary>库里相关的 3 篇</summary><ul class="rel-list">
${relItem('RAG 检索评测：我们踩过的五个坑', '笔记', '同标签：RAG、评测', '5 月 14 日')}
${relItem('explodinggradients/ragas', '开源', '这篇里提到了它', '3 月 2 日')}
${relItem('评测集怎么攒：从线上日志里挑问题', '网页', '同站：sspai.com', '8 月 21 日')}
</ul></details>`)}
  ${task('已入库', 'ok', 'astral-sh/uv', 'dev · github.com/astral-sh/uv', '', false, '<details class="rel-fold"><summary>库里相关的 2 篇</summary></details>')}
</div>
<p class="help" style="text-align:center">索引会在约 60 秒后自动更新，之后就能搜到。</p>`;
const RESULTS4 = `<div class="results">${result(R1)}${result(R2)}${result(R3)}</div>`;

const I_SEC = sec('back', 'I', '回顾、排行、相关（0.6）', '0.6 新增的画面。原则不变：有东西才出现，每条都写明为什么出现在这里。这一节的数据来源见 docs/05-API.md 第 7 节。',
  spec('I1', '空闲主页上的一行回顾', '只在“这一周存过东西或有没看的待看”时出现，每周最多出现到点开或关掉为止。它不是通知，没有红点。', view({ home: true, box: sbox(), below: quick({ later: 3, due: 2 }) + WEEKLINE }), { h: 400 }),
  spec('I2', '/回顾', '三个数字、存了什么、放得最久的待看、三篇旧收藏。旧收藏每条写明为什么挑它；“换一批”换另外三篇。没有模型参与。', view({ dot: true, box: sbox({ chips: ['回顾'], caret: true, ph: '后面可以跟天数，例如 30' }), below: out(REVIEW) })),
  spec('I3', '/回顾（暗色）', '', view({ dot: true, box: sbox({ chips: ['回顾'], caret: true, ph: '后面可以跟天数，例如 30' }), below: out(REVIEW) }), { theme: 'dark' }),
  spec('I4', '/回顾：这段时间什么都没存', '不显示全是 0 的数字；旧收藏照常给。库里不到 10 篇时连旧收藏也不给，只留这句话。', view({ box: sbox({ chips: ['回顾'], caret: true, ph: '后面可以跟天数，例如 30' }), below: out(empty('spark', '这 7 天没有存新东西', '点左边的加号存一篇，或者看看下面这几篇以前存的。') + stitle('以前存的，也许现在用得上', '<button class="linkbtn">换一批</button>') + `<div class="results">${result({ title: '给团队写的 PostgreSQL 升级检查表', kind: '笔记', cat: 'deploy', bits: ['自己写的', '2025 年 11 月 20 日存入'], why: '一年前的这一周存的' })}</div>`) }), { h: 520 }),
  spec('I5', '/排行', '开源项目按星标数排。后面可以跟词缩小范围，分类命令可以叠加。标题行写明星标数是哪天的。', view({ box: sbox({ chips: ['排行'], caret: true, ph: '在项目里找，例如 rag' }), below: out(RANK) })),
  spec('I6', '/网址 加关键词：逐条列出', '不再只列“网址：某主题”这样的整篇，而是每个网址一行：书签里的和已入库内容的来源网址都算。只做字面匹配，不做语义检索。点标题在新标签页打开。', view({ box: sbox({ chips: ['网址'], text: '评审', caret: false }), below: out(LINKS(false)) })),
  spec('I7', '按网站筛选', '结果上方列出命中最多的 5 个网站，点一下只看这个网站，再点一下取消。', view({ box: sbox({ chips: ['网址'], text: '评审', caret: false }), below: out(LINKS(true)) }), { h: 520 }),
  spec('I8', '阅读区里的“库里相关的”', '在正文下面、按钮上面。最多 5 条，每条写明原因；一条都没有时整块不出现。', view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(stitle('5 条结果 · 0.21 秒 · 关键词', sortSel) + `<div class="results">${result({ ...R1, reader: READER_REL })}${result(R2)}</div>`) })),
  spec('I9', '存完之后的“库里相关的”', '每条入库结果下面一行折叠的“库里相关的 N 篇”，第一条默认展开。没有相关的就没有这一行。待确认、失败的条目不显示。', view({ box: sbox({}), below: out(TASKS_REL) }), { h: 480 }),
  spec('I10', '删除之后可以撤销', '删除不再问“确定吗”之后就没了：提示条上有“撤销”，8 秒内点了原样放回。过了也能在后台的回收站里找回，保留 30 天。', view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(stitle('4 条结果 · 0.21 秒 · 关键词', sortSel) + RESULTS4), over: toast('已删除《reviewdog/reviewdog》，30 天内可以在回收站找回', false, '撤销') }), { h: 520 }),
  spec('I11', '添加：像是账号和密码', '只提示，不替人决定。点“改为加密”等于选了 /加密，第一行成为标签；不理它照常存成备忘。', view({ home: true, box: sbox({ add: true, cls: 'multi', text: '阿里云测试机 47.98.12.6\nroot Xk9#mP2vLq' }), below: setup({ kind: '备忘', summary: '2 行，原样保存，不交给模型',
    banner: banner('warn', 'shield', '<b>看起来是账号和密码。</b>备忘是明文保存的，能被查到，也会进备份。放进保险箱更合适。', '<button class="btn sm primary">改为加密</button>'),
    fields: field('标签', inp('', '逗号分隔'), 'wide') }) }), { h: 520 }),
  spec('I12', '提醒：写的时间已经过了', '不替人挪到明天。说明认出来的是什么时候，“添加”不可用，直到改了时间。', view({ home: true, box: sbox({ add: true, chips: ['提醒'], text: '今天 8 点 给李工回电话' }), below: setup({ kind: '提醒', summary: '认出的时间已经过了', okDis: true,
    banner: banner('warn', 'clock', '<b>今天 8:00 已经过了</b>（现在是 10:24）。改一下时间再存。', ''),
    fields: field('时间', inp('2026-12-08 08:00', '', '', ' aria-invalid="true"')) + field('重复', sel(['不重复', '每天', '每个工作日', '每周', '每月', '每年'])) + `<div class="field wide"><span>改成</span><div class="row"><button class="btn sm">1 小时后</button><button class="btn sm">今晚 8 点</button><button class="btn sm">明天 8 点</button></div></div>` }) }), { h: 560 }),
);

export default () => page({ file: 'home.html', title: '主页',
  intro: '前台只有这一个页面：一个输入框，默认查找，点加号添加，输入 / 调出命令。下面按状态分区并排展示，每个框是 860 像素宽的窗口内容；框左上角的编号和 SPEC.md 里的引用对应。',
  toc: [['idle', 'A 空闲'], ['slash', 'B 命令菜单'], ['search', 'C 查找'], ['add', 'D 添加'], ['after', 'E 提交之后'], ['lists', 'F 列表类命令'], ['drawer', 'G 编辑抽屉'], ['chrome', 'H 登录、头像菜单、帮助'], ['back', 'I 回顾、排行、相关（0.6）']],
  body: A + B + C + D + E + F + G + H + I_SEC });
