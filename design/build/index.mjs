import { I, page, sec, spec, field, sel, inp, chk, banner, empty, toast } from './lib.mjs';

const sw = (v, note) => `<div class="sw"><i style="background:var(${v})"></i><div><code>${v}</code><span>${note}</span></div></div>`;
const COLORS = [['--bg', '页面底'], ['--surface', '卡片、输入框、浮层'], ['--surface-2', '悬停、次级底'], ['--border', '分隔线'], ['--border-strong', '次要按钮的边'], ['--border-control', '输入框的边'],
  ['--text', '正文'], ['--muted', '次要文字'], ['--faint', '占位符、禁用'], ['--accent', '强调色'], ['--accent-soft', '强调色浅底'], ['--ok', '成功'], ['--ok-soft', ''], ['--warn', '待处理'], ['--warn-soft', ''], ['--bad', '失败、危险'], ['--bad-soft', ''], ['--private', '私密'], ['--private-soft', '']];
const pal = `<div style="padding:20px"><div class="swatches">${COLORS.map(c => sw(...c)).join('')}</div></div>`;
const row = (label, html) => `<div class="demo-row"><span class="demo-label">${label}</span>${html}</div>`;
const buttons = `<div class="demo-col">
${row('主要', `<button class="btn primary">添加</button><button class="btn primary is-hover">悬停</button><button class="btn primary is-active">按下</button><button class="btn primary is-focus">聚焦</button><button class="btn primary" disabled>禁用</button><button class="btn primary is-loading"><span class="spinner"></span>正在保存…</button>`)}
${row('默认', `<button class="btn">取消</button><button class="btn is-hover">悬停</button><button class="btn is-active">按下</button><button class="btn is-focus">聚焦</button><button class="btn" disabled>禁用</button><button class="btn">${I('refresh', 's16')}重试</button>`)}
${row('次要', `<button class="btn ghost">收起</button><button class="btn ghost is-hover">悬停</button><button class="btn ghost" disabled>禁用</button><button class="linkbtn">清除筛选</button>`)}
${row('危险', `<button class="btn ghost danger">${I('trash', 's16')}删除</button><button class="btn danger">丢弃</button><button class="btn danger is-hover">悬停</button><button class="btn danger solid">删除 2 篇</button>`)}
${row('尺寸', `<button class="btn sm">小 30</button><button class="btn">中 36</button><button class="btn lg">大 44</button>`)}
${row('图标', `<button class="ic" aria-label="编辑">${I('edit')}</button><button class="ic is-hover" aria-label="编辑">${I('edit')}</button><button class="ic solid" aria-label="添加">${I('plus')}</button><button class="ic sq" aria-label="删除">${I('trash', 's16')}</button><button class="ic" disabled aria-label="添加">${I('plus')}</button>`)}
</div>`;
const forms = `<div class="demo-col" style="max-width:520px">
${field('默认', inp('', '逗号分隔'))}
${field('聚焦', inp('代码评审，claude-code', '', 'is-focus'))}
${`<label class="field"><span>出错</span><input class="input" value="pkbs.ai" aria-invalid="true"><span class="err">${I('alert', 's16')}地址不合法，要以 http:// 或 https:// 开头。</span></label>`}
${field('禁用', inp('只能在 kb.toml 里改', '', '', ' disabled'))}
<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px">${field('选择框', sel(['自动', 'dev', 'ai']))}${field('多行', `<textarea class="input" rows="2" placeholder="这是什么、为什么存它"></textarea>`)}</div>
${row('筛选', `<select class="select sm pill"><option>全部类型</option></select><select class="select sm pill on"><option>开源</option></select>`)}
${row('勾选', `${chk('待看', false)}${chk('私密（只交给本地模型）', true)}${chk('禁用', true, '', ' disabled')}<label class="check"><input type="radio" name="r" checked><span>单选</span></label>`)}
</div>`;
const marks = `<div class="demo-col">
${row('类型', `<span class="tag">网页</span><span class="tag">开源</span><span class="tag">dev</span>`)}
${row('状态', `<span class="badge ok">已入库</span><span class="badge warn">待确认</span><span class="badge warn">已拦下</span><span class="badge bad">失败</span><span class="badge info"><span class="spinner" style="width:10px;height:10px;border-width:1.5px"></span>处理中</span><span class="badge private">私密未处理</span><span class="badge">排队中</span>`)}
${row('可移除', `<span class="chip"><span>租房合同-2026.pdf</span><button aria-label="移除">${I('x', 's14')}</button></span><span class="cmdchip">/开源<button aria-label="去掉">${I('x', 's14')}</button></span>`)}
${row('计数', `<span class="count">12</span><span class="count warn">3</span><span class="count bad">1</span>`)}
${row('分段', `<div class="seg"><button class="on">全部</button><button>待确认<span class="count">1</span></button><button>失败</button></div><div class="seg sm"><button>跟随系统</button><button class="on">浅色</button><button>深色</button></div>`)}
${row('按键', `<kbd>Ctrl</kbd> <kbd>Enter</kbd>　<kbd>/</kbd>　<kbd>Esc</kbd>`)}
${row('加载', `<span class="spinner"></span><div style="width:200px"><span class="skel title"></span><span class="skel w80" style="margin-top:8px"></span></div><div class="progress" style="width:160px"><i style="width:55%"></i></div>`)}
</div>`;
const notices = `<div class="demo-col" style="max-width:620px">
${banner('info', 'info', '预览：共 214 个链接，其中 28 个已经在库里。')}
${banner('ok', 'okc', '已连接，设备名 browser，权限 读写。')}
${banner('warn', 'alert', '有 1 篇文档需要你确认后才会入库。', '<a class="btn sm" href="#">去处理</a>')}
${banner('bad', 'alert', '<b>读取失败</b><br>连不上中心机。检查网络，或者 kb serve 是否还在运行。', '<button class="btn sm">重试</button>')}
<div style="position:relative;height:56px">${toast('已保存，流程卡会在下次同步时重新生成').replace('class="toasts"', 'class="toasts" style="position:absolute;bottom:8px"')}</div>
<div style="position:relative;height:56px">${toast('保存失败：连不上中心机', true, '重试').replace('class="toasts"', 'class="toasts" style="position:absolute;bottom:8px"')}</div>
<div class="card">${empty('later', '待看队列是空的', '点左边的加号，用 /待看 把想以后再看的链接或文字放进来。').replace('class="empty"', 'class="empty sm"')}</div>
</div>`;
const pair = (id, title, inner, w) => spec(id, title, '', `<div style="padding:20px">${inner}</div>`, { w, cls: 'plain' }) + spec(id + ' 暗', title + '（暗色）', '', `<div style="padding:20px">${inner}</div>`, { w, cls: 'plain', theme: 'dark' });

const cards = [['home.html', 'search', '主页', '一个输入框：查找、添加、命令菜单、各种识别结果、任务进度、列表类命令、编辑抽屉（含历史版本）、登录和头像菜单。58 个状态。'],
  ['mobile.html', 'phone', '手机', '390 像素宽的真实视口：空闲、结果、添加、命令菜单、提醒、保险箱、分享进来的内容、后台不可用。15 个状态。'],
  ['admin.html', 'sliders', '管理后台', '概览、待处理、全部内容、后台任务、查询统计、分类（含建议队列）、标签（新）、访问令牌、系统，以及加载、出错、无权限、窗口太窄。'],
  ['extension.html', 'window', '浏览器扩展', '弹窗（文章 / 网址 / 选中内容和各种结果）、右键菜单和工具栏角标、设置页、保险箱页、快捷键调出的输入框小窗口。']];

export default () => page({ file: 'index.html', title: 'pkbs 界面设计 0.5',
  intro: '这一组样稿是 0.3.0 界面的打磨和补全，不是重做：颜色、字体、圆角沿用 <code>kb/web/app.css</code>，补齐了状态（空、加载、出错、成功）、统一了间距，并加上 0.4 的新界面。规格见 <a href="SPEC.md">SPEC.md</a>，目标、流程和改动清单见 <a href="README.md">README.md</a>，变量和基础组件在 <a href="tokens.css">tokens.css</a>。右上角可以切换亮色和暗色。',
  body: `<div class="cards">${cards.map(c => `<a class="card" href="${c[0]}"><b>${I(c[1])}${c[2]}</b><p>${c[3]}</p><p><code>${c[0]}</code></p></a>`).join('')}</div>`
    + sec('colors', '1', '颜色', '中性灰阶加一个强调色（靛蓝）；状态色只有绿、琥珀、红，外加表示“私密”的紫。每个语义色都是“前景 + 浅底”一对，前景放在浅底上对比度不低于 4.5:1。', spec('1.1', '亮色', '', pal, { w: 'w-desk' }), spec('1.1 暗', '暗色', '', pal, { w: 'w-desk', theme: 'dark' }))
    + sec('buttons', '2', '按钮', '一页只有一个主要按钮。破坏性动作平时是红字的次要按钮，只有在确认对话框里才用红色实心。', pair('2.1', '按钮的各种状态', buttons, 'w-desk'))
    + sec('forms', '3', '表单', '标签在输入框上方。聚焦是强调色边框加 3 像素光晕；出错是红色边框，原因写在下面。', pair('3.1', '输入框、选择框、勾选', forms, 'w-half'))
    + sec('marks', '4', '标签、徽标、切换、加载', '方角灰底的是类型和分类（不带语义）；圆角带色的是状态；状态一定带文字，不只靠颜色。', pair('4.1', '标记类组件', marks, 'w-desk'))
    + sec('notices', '5', '横幅、提示条、空态', '横幅留在页面里，说明一件持续存在的事，最多带一个按钮；提示条浮在底部，报告一次动作的结果，4 秒后消失（出错的 8 秒）。空态告诉人这里将来会有什么、怎么放进第一条。', pair('5.1', '提示类组件', notices, 'w-half')) });
