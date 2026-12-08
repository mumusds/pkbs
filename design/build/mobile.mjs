import { mark, wordmark } from './brand.mjs';
import { I, page, sec, topbar, amenu, sbox, slash, quick, result, filters, setup, field, inp, catField, tagField, noteField, privChk, laterChk, sortSel,
  banner, empty, toast, remind, vrow, CATS, esc } from './lib.mjs';

const view = o => `${topbar({ guest: o.guest, dot: o.dot, menu: o.menu })}
<main class="stage${o.home ? ' home' : ''}${o.addbar ? ' has-addbar' : ''}">
  <h1 class="logo">${wordmark(64)}</h1>
  ${o.box}
  ${o.below || ''}
</main>
${o.over || ''}`;
const out = html => `<div class="out">${html}</div>`;
const stitle = (l, r = '') => `<div class="section-title">${l}<span class="spacer"></span>${r}</div>`;
const kbd = '<div class="kbd-space" aria-hidden="true">系统键盘</div>';
const addbar = (sum, ok = '添加', dis) => `<div class="addbar" style="--kb-inset:292px"><span class="sum">${sum}</span><button class="btn ghost">取消</button><button class="btn primary"${dis ? ' disabled' : ''}>${ok}</button></div>`;

const DUE = `<div class="duebox"><div class="section-title">${I('bell', 's16')}<b>到期的提醒</b><span class="spacer"></span><button class="linkbtn">全部提醒</button></div><div class="reminds">
${remind({ text: '给阿里云轻量服务器续费（pkbs 中心机）', when: '今天 9:00', due: true, recur: '每年' })}
</div></div>`;
const R = [
  { title: '用 Claude Code 做<b>代码评审</b>：团队约定的流程和提示词', kind: '笔记', cat: 'dev', bits: ['自己写的', '11 月 28 日'], touch: true,
    snippet: '提交前先让 Agent 过一遍：只看改动的文件，按“正确性 → 可读性 → 测试”三层给意见。<mark>代码评审</mark>的提示词放在仓库里……' },
  { title: 'google/eng-practices', kind: '开源', cat: 'dev', bits: ['★ 20.4k', '2026-10-02'], note: '评审标准写得最清楚的一份', touch: true,
    snippet: 'Google 的工程实践文档。<mark>Code Review</mark> Developer Guide 分两部分：评审者怎么看一个改动、作者怎么让改动容易被评审……' },
  { title: '如何做好一次<b>代码评审</b>：从“挑错”到“共同负责”', kind: '网页', cat: 'reading', bits: ['sspai.com', '10 月 9 日'], badges: [['warn', '2 处未核实']], touch: true,
    snippet: '评审不是找茬。作者列了五个容易踩的坑：一次提交太大、只看风格不看逻辑、评论里不给理由……' },
];
const STATES = {
  idle: ['空闲', '标志和输入框上移到 14% 处；快捷行可以换行。到期提醒照常列在下面。', view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 1 }) + DUE })],
  results: ['搜索结果', '筛选行横向滑动，不换行；每条右端常显“⋯”进入编辑；排序在结果数右侧。', view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(stitle('5 条结果 · 关键词', sortSel) + `<div class="results">${R.map(result).join('')}</div>`) })],
  add: ['添加：网页', '键盘弹出时，“取消 / 添加”固定在键盘上方，设置面板可以滚动。输入框字号 16，避免 iOS 自动放大。',
    `<div class="mkb">${view({ addbar: true, box: sbox({ add: true, cls: 'multi', text: 'https://sspai.com/post/93210 讲 RAG 评测的，周末看' }), below: setup({ kind: '网页', summary: '1 个链接 · sspai.com', fields: catField() + tagField() + noteField('讲 RAG 评测的，周末看'), checks: privChk() + laterChk(true) }) })}${addbar('网页 · 1 个链接')}${kbd}</div>`],
  slash: ['命令菜单', '从底部弹出的面板，每行 48 高；不显示别名和键盘提示。点面板外或下滑关闭。', view({ home: true, box: sbox({ text: '/' }), below: quick({ later: 3, due: 1 }), over: `<div class="drawer-back"></div>` + slash({ cats: false }) })],
  remind: ['提醒', '每条两行：内容和时间在上，“推迟”和删除在下，都够 44 高。', view({ box: sbox({ chips: ['提醒'], caret: true, ph: '在提醒里找' }), below: out(stitle('未完成的提醒 4 条') + `<div class="reminds">
${remind({ text: '给阿里云轻量服务器续费（pkbs 中心机）', when: '今天 9:00', due: true, recur: '每年' })}
${remind({ text: '周会前把评测结果贴到文档里', when: '明天 周一 9:30', recur: '每周一' })}
${remind({ text: '体检', when: '12 月 12 日 周六 8:00' })}
${remind({ text: '交房租 4200', when: '1 月 1 日 周五 9:00', recur: '每月' })}</div>`) })],
  vault: ['保险箱存入', '手机上只能存入和按标签找。标签必填；存的时候不用主密码。',
    `<div class="mkb">${view({ addbar: true, box: sbox({ add: true, chips: ['加密'], cls: 'multi', text: '账号 zhang.wei\n密码 ••••••••••••••' }), below: setup({ kind: '加密', summary: `${I('lock', 's14')} 在这台设备上加密，服务器只存密文`, fields: `<label class="field wide"><span>标签（明文，别把密码本身写进去）</span>${inp('公司 VPN 账号', '例如：公司 VPN 账号')}</label>` }) })}${addbar('加密 · 存入保险箱', '加密并添加')}${kbd}</div>`],
  vaultlist: ['保险箱列表', '说明内容去哪里看；每条可以改标签、删除。', view({ box: sbox({ chips: ['加密'], caret: true, ph: '按标签找' }), below: out(stitle(`${I('lock', 's16')}<b>保险箱</b> 3 条 · 只按标签找`) + `<div class="reminds">${vrow('公司 VPN 账号', '12 月 2 日', 'v_8k2m')}${vrow('阿里云 RAM 子账号 AccessKey', '11 月 21 日', 'v_3fq9')}${vrow('护照号', '10 月 30 日', 'v_x71c')}</div><p class="help">内容要在电脑的浏览器扩展或命令行里查看。</p>`) })],
  share: ['分享进来的内容', '从系统分享菜单进来：自动进入添加模式并预填，顶部说明来源；补一句备注点“添加”。',
    view({ addbar: true, box: sbox({ add: true, cls: 'multi', text: 'https://mp.weixin.qq.com/s/Zk3xQ0aB9', caret: false }), below: `<div style="height:12px"></div>` + banner('info', 'share', '来自“微信”的分享：<b>大模型应用的评测，我们踩过的坑</b>') + setup({ kind: '网页', summary: '1 个链接 · mp.weixin.qq.com', fields: catField() + tagField() + noteField(''), checks: privChk() + laterChk() }) }) + addbar('网页 · 1 个链接').replace('--kb-inset:292px', '--kb-inset:0px')],
  shared: ['分享后的结果', '提交后回到空闲，进度在下方；微信文章常要验证，失败时直接给出路。', view({ box: sbox(), below: out(`<div class="card tasks"><div class="tasks-head">${I('alert')}<b>1 个失败</b></div><div class="task"><div class="state"><span class="badge bad">失败</span></div><div class="body"><div class="t">https://mp.weixin.qq.com/s/Zk3xQ0aB9</div><div class="why bad">抓取失败：页面要求验证。在电脑上用浏览器扩展保存这一页，或者先存为网址。</div><div class="row" style="margin-top:8px"><button class="btn sm">重试</button><button class="btn sm">存为网址</button></div></div></div></div>`) })],
  menu: ['头像菜单：后台不可用', '管理员令牌在手机上看到的是一行灰色说明，不是入口。', view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 1 }), over: `<div class="drawer-back"></div>` + amenu({ pending: 3, narrow: true }) })],
  narrow: ['直接打开后台地址', '窗口宽度不到 1000 像素时不渲染后台。', `${topbar({})}<div class="narrow" style="min-height:560px">${empty('monitor', '管理功能请在电脑上使用', '手机上可以查找、阅读和添加。待处理的 3 篇文档要在电脑上确认。', '<a class="btn primary" href="#">回到主页</a>')}</div>`],
  edit: ['编辑：全屏', '抽屉占满屏幕，字段单列；底部操作条贴着安全区。删除收进“⋯”。', `<aside class="drawer on" role="dialog" aria-label="编辑"><div class="drawer-head"><button class="ic" aria-label="关闭">${I('left')}</button><h3>编辑</h3><span class="spacer"></span><button class="ic" aria-label="更多：放进待看、删除">${I('more')}</button></div>
<div class="drawer-body"><div class="seg block"><button class="on">内容</button><button>历史版本<span class="count">3</span></button></div>
${field('标题', inp('用 Claude Code 做代码评审：团队约定的流程和提示词'))}${field('分类', `<select class="select"><option>dev</option></select>`)}${field('标签', inp('代码评审，claude-code，团队流程'))}${field('备注', inp('', '这是什么、为什么存它'))}
<label class="field grow"><span>正文（Markdown）</span><textarea class="input code">## 什么时候用\n\n提交合并请求之前，或者接手别人的改动、需要快速判断能不能合的时候。\n\n## 步骤\n\n1. 在仓库根目录运行 \`/review\`，只传改动的文件。</textarea></label></div>
<div class="drawer-foot"><button class="btn" style="flex:1">取消</button><button class="btn primary" style="flex:2">保存</button></div></aside>`],
  login: ['未登录 → 登录', '对话框贴底部，输入框 44 高。', view({ guest: true, home: true, box: sbox({ text: '代码评审', caret: false }), over: `<div class="overlay"><form class="dialog login-card"><h3>登录</h3><p>输入这台设备的访问令牌。</p><input class="input lg mono is-focus" type="password" placeholder="kb_…" aria-label="访问令牌"><button class="btn primary lg block">登录</button><details><summary>没有令牌？</summary></details></form></div>` })],
  dark: ['空闲（暗色）', '', view({ dot: true, home: true, box: sbox(), below: quick({ later: 3, due: 1 }) + DUE }), 'dark'],
  reader: ['展开阅读（暗色）', '阅读区占满宽度；代码块横向滚动，不折行。', view({ box: sbox({ text: '代码评审', caret: false }), below: filters() + out(`<div class="results">${result({ ...R[0], snippet: '', reader: `<div class="reader"><div class="reader-bar"><span class="tag">流程卡</span><span>第 1–34 行，共 212 行</span><span class="spacer"></span><button class="ic sq" aria-label="收起">${I('up', 's16')}</button></div><div class="prose"><h2>步骤</h2><ol><li>在仓库根目录运行 <code>/review</code>，只传改动的文件。</li><li>先看“正确性”一层的意见，逐条确认或驳回。</li></ol><pre><code>git diff --name-only origin/main... | xargs claude -p "/review"</code></pre></div><div class="reader-foot"><button class="btn sm">读原文</button><span class="spacer"></span><a class="btn sm ghost" href="#">打开来源</a></div></div>` })}${result(R[1])}</div>`) }), 'dark'],
};

export default () => {
  const shell = page({ file: 'mobile.html', title: '', intro: '', body: '' });
  const sprite = shell.match(/<svg width="0"[\s\S]*?<\/svg>/)[0];
  const frames = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>手机状态（被 mobile.html 用 iframe 引用） · pkbs 设计 0.5</title>
<link rel="stylesheet" href="tokens.css">
<link rel="stylesheet" href="components.css">
<link rel="stylesheet" href="ext.css">
<link rel="stylesheet" href="mock.css">
</head>
<body class="mframes">
${sprite}
<!-- 每个 section 是一个状态；地址里的 #id 决定显示哪一个，例如 mobile-frames.html#add。直接打开本文件、不带 # 时什么都不显示。 -->
${Object.entries(STATES).map(([id, s]) => `<section class="mstate" id="${id}"${s[3] ? ` data-theme="${s[3]}"` : ''}>\n${s[2]}\n</section>`).join('\n')}
</body>
</html>
`;
  const fig = (id, n) => `
    <figure class="spec">
      <figcaption style="width:392px"><i>M${n}</i><b>${STATES[id][0]}</b>${STATES[id][1]}</figcaption>
      <div class="phone"><iframe src="mobile-frames.html#${id}" title="${STATES[id][0]}" loading="eager"></iframe></div>
    </figure>`;
  const ids = ['idle', 'results', 'slash', 'reader', 'add', 'share', 'shared', 'vault', 'remind', 'vaultlist', 'edit', 'dark', 'login', 'menu', 'narrow']; const no = id => ids.indexOf(id) + 1;
  const g = (...list) => list.map(id => fig(id, no(id))).join('\n');
  const body = sec('m-find', 'A', '查找', '手机只做前台：查找、阅读、添加能用。每个框是 390×780 的真实视口（iframe），样式走的是 ≤640 像素的媒体查询，不是另写的一套。', g('idle', 'results', 'slash', 'reader'))
    + sec('m-add', 'B', '添加', '键盘弹出后可用高度只剩一半：输入框在顶部，主操作固定在键盘上方。', g('add', 'share', 'shared', 'vault'))
    + sec('m-lists', 'C', '提醒和保险箱', '', g('remind', 'vaultlist', 'edit', 'dark'))
    + sec('m-edge', 'D', '登录和后台', '后台只做电脑端：手机上不给入口，直接打开地址也只看到一句说明。', g('login', 'menu', 'narrow'));
  return { 'mobile-frames.html': frames, 'mobile.html': page({ file: 'mobile.html', title: '手机', intro: '手机上的主页各状态。触控目标不小于 44 像素，输入框字号 16，底部避开安全区；命令菜单和头像菜单从底部弹出，编辑抽屉全屏。', toc: [['m-find', 'A 查找'], ['m-add', 'B 添加'], ['m-lists', 'C 提醒和保险箱'], ['m-edge', 'D 登录和后台']], body }) };
};
