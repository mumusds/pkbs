import { mark, wordmark } from './brand.mjs';
import { I, page, sec, spec, avatar, amenu, field, sel, inp, chk, banner, empty, toast, dialog, held } from './lib.mjs';

const NAV = [['概览', 'home'], ['待处理', 'inbox'], ['全部内容', 'list'], null, ['后台任务', 'activity'], ['查询统计', 'chart'], null, ['分类', 'folder'], ['标签', 'tag'], null, ['访问令牌', 'key'], ['系统', 'server'], null, ['回收站', 'trash']];
/** 后台外壳。o: { sub, head(右上角按钮), over, menu } */
const shell = (on, body, o = {}) => `<div class="admin2">
<nav class="side" aria-label="管理导航">
  <a class="side-brand" href="#">${mark(24)}<b>pkbs</b><span>管理</span></a>
  ${NAV.map(n => n ? `<a class="nav${n[0] === on ? ' on' : ''}" href="#"${n[0] === on ? ' aria-current="page"' : ''}>${I(n[1])}${n[0]}${n[0] === '待处理' ? '<span class="count warn">3</span>' : ''}${n[0] === '分类' ? '<span class="count">2</span>' : ''}${n[0] === '标签' ? '<span class="count">6</span>' : ''}${n[0] === '回收站' ? '<span class="count">4</span>' : ''}</a>` : '<div style="height:10px"></div>').join('\n  ')}
  <a class="nav back" href="#">${I('left')}回到主页</a>
</nav>
<div class="main">
  <header class="main-head"><div><h2>${on}</h2></div><span class="spacer"></span>${o.head || ''}${avatar({ menu: o.menu })}</header>
  <div class="page">
    ${o.sub ? `<p class="sub">${o.sub}</p>` : ''}
    ${body}
  </div>
</div>
</div>${o.over || ''}`;
const card = (title, body, right = '', help = '') => `<section class="card"><div class="card-head"><h3>${title}</h3>${help ? `<span class="help">${help}</span>` : ''}<span class="spacer"></span>${right}</div>${body}</section>`;
const tile = (l, n, help = '', cls = '') => `<a class="card tile${cls ? ' ' + cls : ''}" href="#"><div class="l">${l}</div><div class="n">${n}</div>${help ? `<div class="help">${help}</div>` : ''}</a>`;
const st = (cls, t) => `<span class="badge ${cls}">${t}</span>`;
const ck = (on, label = '选择') => `<label class="check"><input type="checkbox" aria-label="${label}"${on ? ' checked' : ''}></label>`;

/* ---------- 概览 ---------- */
const days = [[3, 9], [1, 14], [6, 22], [2, 11], [0, 4], [0, 2], [8, 31], [5, 27], [4, 19], [7, 24], [2, 16], [1, 6], [3, 8], [5, 21]];
const chart = `<div class="chart" role="img" aria-label="最近 14 天每天入库和查找的次数">${days.map((d, i) => `<div class="day" title="11 月 ${23 + i > 30 ? '' : ''}${i < 8 ? '11-' + (23 + i) : '12-' + (i - 7)}：入库 ${d[0]}，查找 ${d[1]}"><div class="bars"><i class="a" style="height:${d[0] * 100 / 31}%"></i><i class="b" style="height:${d[1] * 100 / 31}%"></i></div><span>${i < 8 ? 23 + i : i - 7}</span></div>`).join('')}</div><div class="legend"><i class="a"></i>入库<i class="b"></i>查找<span class="spacer"></span><span>11 月 23 日 – 12 月 6 日</span></div>`;
const hbars = [['网页', 412, 100], ['开源', 163, 40], ['笔记', 141, 34], ['网址', 58, 14], ['PDF', 47, 11], ['备忘', 39, 9], ['图片', 12, 3]].map(r => `<div class="hbar"><span>${r[0]}</span><div><i style="width:${r[2]}%"></i></div><b>${r[1]}</b></div>`).join('');
const OVERVIEW = `<div class="tiles">${tile('已入库', '872', '本周 +23')}${tile(`${I('inbox', 's16')}待处理`, '3', '1 待确认 · 1 已拦下 · 1 失败', 'warn')}${tile('待看未读', '3')}${tile('后台任务进行中', '1', '检查网页更新 · 34 / 50')}</div>
<div class="cols c32">
  <div class="stack" style="gap:16px">
  ${card('需要处理', `<div class="todos">
    <div class="todo warn">${I('alert')}<span>1 篇文档等你确认后才会入库</span><a class="btn sm" href="#">去确认</a></div>
    <div class="todo warn">${I('shield')}<span>1 篇因含证件号、密钥或密码被拦下，没有外发</span><a class="btn sm" href="#">去处理</a></div>
    <div class="todo bad">${I('badc')}<span>1 个来源处理失败</span><a class="btn sm" href="#">查看</a></div>
    <div class="todo info">${I('tag')}<span>6 组标签疑似重复</span><a class="btn sm" href="#">去合并</a></div>
    <div class="todo info">${I('clock')}<span>上次备份是 9 天前</span><a class="btn sm" href="#">去备份</a></div></div>`)}
  ${card('最近 14 天', chart)}
  </div>
  <div class="stack" style="gap:16px">
  ${card('内容构成', `<div class="hbars">${hbars}</div>`)}
  ${card('运行状态', `<dl class="kv"><dt>索引同步</dt><dd>${st('ok', '成功')} 12 分钟前 · 入库后空闲 60 秒自动同步</dd><dt>语义检索</dt><dd>${st('ok', '常驻 QMD 运行中')} 重排序：已自动启用（实测 1.8 秒）</dd><dt>备份</dt><dd>11 月 27 日 03:00 · 218 MB</dd><dt>Git 镜像</dt><dd>861 篇，上次发布 12 分钟前</dd><dt>提醒</dt><dd>未完成 5 条，其中到期 2 条 · 没有配置推送</dd></dl>`)}
  </div>
</div>`;

/* ---------- 待处理、全部内容 ---------- */
const row = (o) => `<tr class="click${o.sel ? ' sel' : ''}"${o.sel ? ' aria-selected="true"' : ''}><td class="pick">${ck(o.pick, '选择 ' + o.t)}</td><td><div class="t" title="${o.t}">${o.t}</div><div class="s">${o.kind} · ${o.s}</div></td><td class="nowrap">${st(o.sc, o.st)}</td><td class="nowrap">${o.cat || '<span class="muted">—</span>'}</td><td class="nowrap muted">${o.when}</td></tr>`;
const thead = `<thead><tr><th class="pick">${ck(false, '选择这一页的全部')}</th><th>文档</th><th style="width:84px">状态</th><th style="width:124px">分类</th><th class="sortable on" style="width:100px">更新 ↓</th></tr></thead>`;
const PEND_ROWS = [
  { t: 'Agents in production: what we learned', s: 'simonwillison.net/2026/Nov/18/agents-in-production/', sc: 'warn', st: '待确认', cat: 'ai', kind: '网页', when: '今天 10:48', sel: true },
  { t: '生产环境部署备忘.md', s: '上传的文件 · 3.1 KB', sc: 'warn', st: '已拦下', kind: '笔记', when: '今天 09:15' },
  { t: 'https://mp.weixin.qq.com/s/Zk3xQ0aB9', s: '抓取失败：页面要求验证（环境异常）', sc: 'bad', st: '失败', kind: '网页', when: '昨天 18:02' },
];
const PANE_REVIEW = `<aside class="card pane" aria-label="详情"><div class="pane-body">
  <div class="row">${st('warn', '待确认')}<span class="help">网页 · 2,140 字 · 张的 MacBook 提交</span><span class="spacer"></span><button class="ic sq" aria-label="在新窗口打开来源" title="打开来源">${I('ext', 's16')}</button></div>
  <h3 class="pane-title">Agents in production: what we learned</h3>
  <div class="why-box">${I('alert')}<div><b>为什么没有直接入库</b><br>分类把握只有 0.42（低于 0.6）；清洗时删掉了 62% 的内容（超过 50%）。</div></div>
  <dl class="kv"><dt>来源</dt><dd><a href="#">simonwillison.net/2026/Nov/18/agents-in-production/</a></dd><dt>模型给的分类</dt><dd>ai（把握 0.42），其次 dev（0.37）</dd><dt>模型给的标签</dt><dd><span class="tag">agent</span> <span class="tag">生产环境</span> <span class="tag">评测</span> <span class="tag">工具调用</span></dd><dt>质量评分</dt><dd>4 / 5</dd></dl>
  <div class="preview"><div class="prose"><h2>Agents in production: what we learned</h2><p>过去一年我们把三个 Agent 放进了生产环境。这篇记录哪些做法留了下来、哪些被我们撤掉了。</p><p>第一，工具越少越好。最初的版本给了模型 23 个工具，调用准确率只有 71%；砍到 8 个之后到了 94%……</p></div></div>
  <div class="row">${field('入库到', sel(['ai', 'dev', 'deploy', 'troubleshooting', 'reading']), 'inline')}<span class="spacer"></span>${chk('保留疑似注入段落', false)}</div>
  <div class="pane-acts"><button class="btn primary">确认入库 <kbd style="background:transparent;border-color:currentColor;color:inherit;opacity:.8">A</kbd></button><button class="btn">重新处理</button><span class="spacer"></span><button class="btn ghost danger">丢弃 <kbd>X</kbd></button></div>
</div></aside>`;
const PENDING = `<div class="toolbar"><div class="seg" role="tablist"><button class="on" role="tab" aria-selected="true">全部待处理<span class="count warn">3</span></button><button role="tab">待确认<span class="count">1</span></button><button role="tab">已拦下<span class="count">1</span></button><button role="tab">失败<span class="count">1</span></button><button role="tab">私密未处理<span class="count">0</span></button></div><span class="spacer"></span><span class="help"><kbd>J</kbd> <kbd>K</kbd> 上下　<kbd>A</kbd> 确认入库　<kbd>X</kbd> 丢弃　<kbd>/</kbd> 筛选</span></div>
<div class="split"><section class="card"><table class="table mid">${thead}<tbody>${PEND_ROWS.map(row).join('')}</tbody></table><div class="pager"><span>共 3 篇</span></div></section>${PANE_REVIEW}</div>`;
const PANE_HELD = `<aside class="card pane" style="width:520px"><div class="pane-body">
  <div class="row">${st('warn', '已拦下')}<span class="help">笔记 · 上传的文件 · 3.1 KB</span></div>
  <h3 class="pane-title">生产环境部署备忘.md</h3>
  ${held()}
  <div class="preview"><div class="prose"><p>……部署前先导出环境变量：</p><pre><code>export OPENAI_API_KEY=<mark style="background:var(--warn-soft);color:var(--warn)">sk-proj-8fK2…Qm4T</mark></code></pre><p>值班电话 <mark style="background:var(--warn-soft);color:var(--warn)">138****6021</mark>（王工），夜间变更要提前报备……</p></div></div>
</div></aside>`;
const PANE_FAIL = `<aside class="card pane" style="width:520px"><div class="pane-body">
  <div class="row">${st('bad', '失败')}<span class="help">网页 · 昨天 18:02 · 试过 2 次</span></div>
  <h3 class="pane-title" style="font-family:var(--mono);font-size:var(--fs-md)">https://mp.weixin.qq.com/s/Zk3xQ0aB9</h3>
  ${banner('bad', 'badc', '<b>抓取失败：页面要求验证（环境异常）</b><br>公众号文章对服务器抓取限制很严。用浏览器扩展在已登录的浏览器里保存这一页，可以绕过。')}
  <div class="pane-acts" style="border:0;padding:0"><button class="btn primary">${I('refresh', 's16')}重试</button><span class="spacer"></span><button class="btn ghost danger">丢弃</button></div>
</div></aside>`;

const ITEM_ROWS = [
  { t: 'RAG 评测到底该测什么：从召回率到“答对了吗”', s: 'sspai.com/post/93210 · a41f9c', sc: 'ok', st: '已入库', cat: 'ai', kind: '网页', when: '今天 14:32', pick: true },
  { t: 'astral-sh/uv', s: 'github.com/astral-sh/uv · 7be210', sc: 'ok', st: '已入库', cat: 'dev', kind: '开源', when: '昨天 22:10', pick: true, sel: true },
  { t: '4090 掉卡排查', s: '网页输入 · 259b28', sc: 'ok', st: '已入库', cat: 'troubleshooting', kind: '笔记', when: '昨天 19:26' },
  { t: '租房合同-2026.pdf', s: '上传的文件 · e03d77 · <span style="color:var(--private)">私密</span>', sc: 'ok', st: '已入库', cat: 'personal', kind: 'PDF', when: '12 月 3 日' },
  { t: '网址：代码评审', s: '7 个链接 · c9a4e1', sc: 'ok', st: '已入库', cat: '', kind: '网址', when: '11 月 30 日' },
  { t: 'Kubernetes 1.29 升级说明', s: 'kubernetes.io/blog/2023/12/13/… · 5d0c2a', sc: 'bad', st: '已失效', cat: 'deploy', kind: '网页', when: '11 月 22 日' },
  { t: '用 Claude Code 做代码评审：团队约定的流程和提示词', s: '网页输入 · 81cc0f', sc: 'ok', st: '已入库', cat: 'dev', kind: '笔记', when: '11 月 28 日' },
];
const PANE_ITEM = `<aside class="card pane"><div class="pane-body">
  <div class="row">${st('ok', '已入库')}<span class="help">开源 · ★ 58.2k · 最近提交 2026-12-04</span><span class="spacer"></span><button class="ic sq" aria-label="打开来源">${I('ext', 's16')}</button></div>
  <h3 class="pane-title">astral-sh/uv</h3>
  <dl class="kv"><dt>来源</dt><dd><a href="#">github.com/astral-sh/uv</a></dd><dt>文件</dt><dd><code>raw_mds/dev/astral-sh-uv-7be210.md</code></dd><dt>历史版本</dt><dd>2 版 · <a href="#">查看</a></dd></dl>
  ${field('标题', inp('astral-sh/uv'))}
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px">${field('分类', sel(['dev', 'deploy', 'ai']))}${field('标签', inp('python，包管理，rust', '用逗号分隔'))}</div>
  ${field('备注', inp('替代 pip + venv + pyenv，新项目都用它', '这是什么、为什么存它'))}
  <div class="pane-acts"><button class="btn primary">保存修改</button><button class="btn">重新处理</button><span class="spacer"></span><button class="btn ghost danger">${I('trash', 's16')}删除</button></div>
</div></aside>`;
const ITEMS = `<div class="toolbar"><div class="search">${I('search', 's16')}<input class="input" placeholder="按标题、来源或 ID 筛选" aria-label="筛选"></div>${sel(['全部状态', '已入库', '待确认', '失败', '已拦下', '私密未处理', '已失效', '已丢弃', '已删除'])}${sel(['全部类型', '网页', '开源', '笔记', '图片', '网址', '备忘'])}${sel(['全部分类', 'deploy', 'troubleshooting', 'dev', 'ai', 'reading', 'personal'])}<span class="spacer"></span><span class="help"><kbd>J</kbd> <kbd>K</kbd> 上下　<kbd>/</kbd> 筛选</span></div>
<div class="split"><section class="card" style="overflow:hidden"><div class="bulk" role="toolbar" aria-label="批量操作"><b>已选 2 篇</b>${sel(['改到分类…', 'deploy', 'dev', 'ai', 'reading'], 'sm')}<button class="btn sm">重新处理</button><button class="btn sm danger">删除</button><span class="spacer"></span><button class="btn sm ghost">取消选择</button></div>
<table class="table mid">${thead}<tbody>${ITEM_ROWS.map(row).join('')}</tbody></table><div class="pager"><span>共 872 篇 · 第 1 / 18 页</span><button class="btn sm" disabled>上一页</button><button class="btn sm">下一页</button></div></section>${PANE_ITEM}</div>`;

/* ---------- 后台任务、查询统计 ---------- */
const TASKS = card('', `<table class="table mid"><thead><tr><th>任务</th><th>状态</th><th>结果</th><th>设备</th><th>时间</th></tr></thead><tbody>
<tr><td><div class="t">检查网页更新</div><div class="s">50 个最久没查过的网页</div></td><td>${st('info', '<span class="spinner" style="width:10px;height:10px;border-width:1.5px"></span>处理中')}</td><td style="width:260px"><div class="progress"><i style="width:68%"></i></div><div class="s" style="margin-top:4px">34 / 50 · 2 篇有更新</div></td><td class="muted">张的 MacBook</td><td class="muted nowrap">2 分钟前</td></tr>
<tr><td><div class="t">添加 4 个来源</div><div class="s">sspai.com/post/93210 等</div></td><td>${st('ok', '完成')}</td><td>3 篇已入库，1 篇待确认</td><td class="muted">张的 MacBook</td><td class="muted nowrap">今天 14:32</td></tr>
<tr><td><div class="t">同步索引</div><div class="s">自动</div></td><td>${st('ok', '完成')}</td><td>新增 3 篇，更新 1 篇 · 4.2 秒</td><td class="muted">—</td><td class="muted nowrap">今天 14:34</td></tr>
<tr><td><div class="t">导入 bookmarks_2026_12_06.html</div><div class="s">186 个链接，存为网址</div></td><td>${st('ok', '完成')}</td><td>186 个网址，分到 5 个主题</td><td class="muted">张的 MacBook</td><td class="muted nowrap">今天 11:20</td></tr>
<tr><td><div class="t">添加 1 个来源</div><div class="s">mp.weixin.qq.com/s/Zk3xQ0aB9</div></td><td>${st('bad', '失败')}</td><td style="color:var(--bad)">抓取失败：页面要求验证</td><td class="muted">张的 iPhone</td><td class="muted nowrap">昨天 18:02</td></tr>
<tr><td><div class="t">备份</div><div class="s">手动</div></td><td>${st('ok', '完成')}</td><td>218 MB · /data/backup/kb-20261127.tar.zst</td><td class="muted">张的 MacBook</td><td class="muted nowrap">11 月 27 日</td></tr>
</tbody></table>`).replace('<div class="card-head"><h3></h3><span class="spacer"></span></div>', '');
const list = (rows) => `<table class="table mid"><tbody>${rows.map(r => `<tr><td>${r[0]}</td><td class="num muted nowrap">${r[1]}</td></tr>`).join('')}</tbody></table>`;
const STATS = `<div class="toolbar"><div class="seg"><button>7 天</button><button class="on">30 天</button><button>90 天</button><button>全部</button></div></div>
<div class="tiles">${tile('查找', '486', '另有 12 次私密查找不计入')}${tile('阅读', '213')}${tile('没有结果', '41 次', '占 8.4%', 'warn')}${tile('耗时中位数', '180 ms', '语义检索 6,400 ms')}</div>
<div class="cols">
${card('搜不到的词', list([['k8s 灰度发布', '5 次'], ['ollama 并发', '4 次'], ['公司报销流程', '3 次'], ['vllm lora 热加载', '3 次']]), '', '库里缺这方面的内容，或者换个说法才搜得到')}
${card('有结果但没人读', list([['向量库 选型', '6 次'], ['代理 配置', '4 次'], ['docker 清理', '3 次']]), '', '结果可能不对路')}
${card('读得最多的文档', list([['用 Claude Code 做代码评审：团队约定的流程和提示词', '读 31 · 搜到 44'], ['vLLM 部署 Qwen3 的参数备忘', '读 22 · 搜到 37'], ['4090 掉卡排查', '读 9 · 搜到 12']]))}
${card('没被搜到也没被读的文档', list([['2024 年读书清单', '入库 412 天'], ['Nginx 反向代理 WebSocket', '入库 388 天'], ['旧版 CUDA 11.8 安装记录', '入库 371 天']]), '', '共 164 篇，这里列入库最早的几篇')}
</div>
${card('检索评测', `<table class="table mid"><thead><tr><th>方式</th><th class="num">第 1 条就对</th><th class="num">前 3 条有</th><th class="num">每次耗时</th></tr></thead><tbody><tr><td>关键词</td><td class="num">62%</td><td class="num">81%</td><td class="num">0.2 秒</td></tr><tr><td>默认（关键词，没命中改语义）</td><td class="num">71%</td><td class="num">90%</td><td class="num">0.9 秒</td></tr><tr><td>语义 + 重排序</td><td class="num">78%</td><td class="num">93%</td><td class="num">6.4 秒</td></tr></tbody></table>`, '', '评测集 48 个问题，上次运行 12 月 1 日。在中心机上运行 <code>kb eval</code> 重新评测')}`;

/* ---------- 分类 ---------- */
const CAT_ROWS = [['deploy', '部署与运维：模型服务、容器、显卡、环境配置', false, 148], ['troubleshooting', '故障排查记录：现象、原因、处理步骤', false, 96], ['dev', '编程语言、框架、工具的用法与实践', false, 287], ['ai', '大模型、Agent、RAG、提示词相关的原理与方法', false, 201], ['reading', '值得保存的文章与资料，不属于以上技术分类', false, 117], ['personal', '个人事务：财务、证件、合同、健康等', true, 23]];
const CATS = `${card('模型建议的新分类', `<div class="dupe"><div class="names"><b style="font-size:var(--fs-base)">security</b><span class="muted">安全：漏洞、加固、密钥管理、审计</span><div class="why">最近 30 天有 11 篇文档，模型认为现有分类都不合适，都在待处理里等着 · <a href="#">看其中 5 篇</a></div></div><span class="badge info">已加进下表，保存后生效</span><button class="btn sm ghost">撤回</button></div>
<div class="dupe"><div class="names"><b style="font-size:var(--fs-base)">design</b><span class="muted">界面与交互设计、设计系统</span><div class="why">最近 30 天有 4 篇，现在都在 reading · <a href="#">看这 4 篇</a></div></div><button class="btn sm">采纳…</button><button class="btn sm ghost">忽略</button></div>`, `<span class="count">2</span>`, '只是建议，不会自动生效。采纳后新分类加进下面的表，原来那几篇可以一起移过去')}
${card('分类表', `<table class="table mid"><thead><tr><th style="width:190px">分类名</th><th>说明</th><th style="width:110px">隐私</th><th class="num" style="width:80px">文档</th></tr></thead><tbody>
${CAT_ROWS.map(c => `<tr><td><code>${c[0]}</code></td><td><input class="input" value="${c[1]}" aria-label="${c[0]} 的说明"></td><td>${chk('仅本地', c[2])}</td><td class="num">${c[3]} 篇</td></tr>`).join('')}
<tr><td><input class="input mono is-focus" value="security" aria-label="新分类名"></td><td><input class="input" value="安全：漏洞、加固、密钥管理、审计" aria-label="新分类的说明"></td><td>${chk('仅本地', false)}</td><td class="num"><span class="badge info">新增</span></td></tr>
</tbody></table>
<div class="sysrow"><div class="s">分类名定下后不能改名或删除（已有文档按分类名分目录存放）。建议保持在 10 到 15 个以内。保存在 <code>.kb/settings.json</code>，优先于 <code>kb.toml</code>。</div><div class="row"><button class="btn">${I('plus', 's16')}新增分类</button><button class="btn primary">保存</button></div></div>`)}`;

/* ---------- 标签（0.4 新增） ---------- */
const pick = (name, n, on, g) => `<label class="pick-tag"><input type="radio" name="${g}"${on ? ' checked' : ''}>${name}<small>${n}</small></label>`;
const dupe = (g, tags, why, keep, n) => `<div class="dupe"><div class="names">${tags.map((t, i) => pick(t[0], t[1], i === 0, g)).join('')}<div class="why">${why}</div></div><span class="arrow-into">留下 <b style="color:var(--text)">${keep}</b>，改 ${n} 篇</span><button class="btn sm">合并</button><button class="btn sm ghost">不是重复</button></div>`;
const tagTiles = `<div class="tiles">${tile('标签', '312', '平均每篇 4.1 个')}${tile('疑似重复', '6 组', '涉及 14 个标签', 'warn')}${tile('只用过一次', '87 个', '占 28%')}${tile('别名', '41 条', '遇到旧写法自动换成正名')}</div>`;
const tagBar = (on) => `<div class="toolbar"><div class="seg" role="tablist">${[['疑似重复', 6], ['只用一次', 87], ['全部标签', 312], ['别名表', 41]].map((t, i) => `<button role="tab" aria-selected="${i === on}"${i === on ? ' class="on"' : ''}>${t[0]}<span class="count${i === 0 ? ' warn' : ''}">${t[1]}</span></button>`).join('')}</div><span class="spacer"></span><div class="search">${I('search', 's16')}<input class="input" placeholder="找标签" aria-label="找标签" style="width:200px"></div><button class="btn">${I('refresh', 's16')}重新检查</button></div>`;
const TAG_SUB = '标签由模型在入库时打，优先复用已有的。这里处理写法不一的重复标签和几乎没用上的标签；合并会记进别名表，以后遇到旧写法自动换成留下的那个。';
const TAGS_DUPE = tagTiles + tagBar(0) + card('疑似重复', `
${dupe('g1', [['claude-code', 38], ['Claude Code', 9], ['claude_code', 2]], '只差大小写、空格和连字符', 'claude-code', 11)}
${dupe('g2', [['k8s', 41], ['kubernetes', 17]], '内置别名表里是同一个', 'k8s', 17).replace('<button class="btn sm">合并</button><button class="btn sm ghost">不是重复</button>', '<button class="btn sm primary">确认合并，改 17 篇</button><button class="btn sm ghost">取消</button>')}
${dupe('g3', [['评测', 26], ['评估', 8], ['eval', 5]], '意思相近，但有 2 篇文档同时带着它们，可能不是重复', '评测', 13)}
${dupe('g4', [['向量库', 19], ['向量数据库', 6]], '一个包含另一个', '向量库', 6)}
${dupe('g5', [['显卡', 22], ['GPU', 15]], '经常出现在同一批文档上（重合 64%）', '显卡', 15)}
${dupe('g6', [['prompt', 12], ['提示词', 31]], '内置别名表里是同一个', '提示词', 12).replace('name="g6" checked', 'name="g6"').replace('name="g6">提示词', 'name="g6" checked>提示词')}`,
  `<button class="btn sm">按建议全部合并（6 组）</button>`, '每组选一个留下（默认是用得最多的），其余的并进去');
const TAGS_ONCE = tagTiles + tagBar(1) + `<section class="card" style="overflow:hidden"><div class="bulk"><b>已选 3 个</b><button class="btn sm">按建议并入</button><button class="btn sm danger">从文档上去掉</button><span class="spacer"></span><button class="btn sm ghost">取消选择</button></div>
<table class="table mid"><thead><tr><th class="pick">${ck(false, '全选')}</th><th>标签</th><th>用在</th><th>建议</th><th></th></tr></thead><tbody>
${[['uv-pip', 'astral-sh/uv', '并入 <b>python</b>（142）', 1], ['12vhpwr', '4090 掉卡排查', '并入 <b>显卡</b>（22）', 1], ['conventional-comments', '网址：代码评审', '并入 <b>代码评审</b>（18）', 1], ['房租', '租房合同-2026.pdf', '<span class="muted">没有相近的标签，保留</span>', 0], ['pg18', 'PostgreSQL 18 的异步 I/O 到底快了多少', '并入 <b>postgresql</b>（27）', 0], ['读书清单', '2024 年读书清单', '<span class="muted">没有相近的标签，保留</span>', 0]]
    .map(r => `<tr${r[3] ? ' class="sel"' : ''}><td class="pick">${ck(r[3], '选择 ' + r[0])}</td><td><span class="tag" style="font-size:var(--fs-sm);height:24px">${r[0]}</span></td><td class="muted">${r[1]}</td><td>${r[2]}</td><td class="acts"><button class="btn sm ghost">并入…</button><button class="btn sm ghost">去掉</button></td></tr>`).join('')}
</tbody></table><div class="pager"><span>共 87 个 · 第 1 / 5 页</span><button class="btn sm" disabled>上一页</button><button class="btn sm">下一页</button></div></section>`;
const TAGS_ALL = tagBar(2) + `<section class="card"><table class="table mid"><thead><tr><th class="sortable">标签</th><th class="num sortable on" style="width:100px">文档 ↓</th><th>别名（遇到自动换成它）</th><th></th></tr></thead><tbody>
${[['python', 142, 'py · python3', '今天'], ['k8s', 41, 'kubernetes · K8S', '12 月 2 日'], ['claude-code', 38, 'Claude Code · claude_code', '11 月 28 日'], ['提示词', 31, 'prompt · prompts', '12 月 1 日'], ['postgresql', 27, 'postgres · pg', '11 月 26 日'], ['评测', 26, '—', '今天'], ['显卡', 22, '—', '昨天']]
    .map((r, i) => `<tr${i === 2 ? ' class="is-hover"' : ''}><td><span class="tag" style="font-size:var(--fs-sm);height:24px">${r[0]}</span></td><td class="num">${r[1]}</td><td class="muted">${r[2]}</td><td class="acts"><button class="btn sm ghost">看文档</button><button class="btn sm ghost">改名</button><button class="btn sm ghost">并入…</button></td></tr>`).join('')}
</tbody></table><div class="pager"><span>共 312 个 · 第 1 / 16 页</span><button class="btn sm" disabled>上一页</button><button class="btn sm">下一页</button></div></section>`;
const MERGE_ALL = dialog('按建议合并 6 组？', `<p>14 个标签会并成 6 个，一共改 74 篇文档的标签。被并掉的写法记进别名表，以后入库时自动换成留下的那个。</p><p>正文不会改。手动改过标签的文档同样会被合并。</p>`, '<button class="btn">取消</button><button class="btn primary">合并</button>');
const MERGE_ONE = dialog('把“pg18”并入…', `<p>用在 1 篇文档上：PostgreSQL 18 的异步 I/O 到底快了多少</p><div class="stack" style="margin-top:14px">${field('并入哪个标签', `<input class="input is-focus" value="postgres" aria-label="并入哪个标签" role="combobox" aria-expanded="true">`)}
<div class="menu" style="box-shadow:none;margin-top:-8px"><div class="menu-item sel"><span class="tag">postgresql</span><span class="end">27 篇</span></div><div class="menu-item"><span class="tag">postgres-fm</span><span class="end">3 篇</span></div></div>
${chk('记进别名表', true, '以后遇到“pg18”自动换成 postgresql')}</div>`, '<button class="btn">取消</button><button class="btn primary">并入 postgresql</button>');

/* ---------- 访问令牌、系统 ---------- */
const TOKENS = `${card('新增设备', `<div class="form" style="flex-direction:row;align-items:flex-end;gap:12px">${field('设备名', inp('', '例如 laptop、phone'), '').replace('class="field"', 'class="field" style="flex:1"')}${field('权限', sel(['读写：还能添加', '只读：查找和阅读', '管理：还能进后台'])).replace('class="field"', 'class="field" style="width:220px"')}<div style="height:36px;display:flex;align-items:center">${chk('允许读取私密文档', false)}</div><button class="btn primary">生成令牌</button></div>`)}
${card('', `<table class="table mid"><thead><tr><th>设备</th><th>权限</th><th>创建</th><th>最近使用</th><th></th></tr></thead><tbody>
<tr><td><div class="t">张的 MacBook <span class="badge info">当前</span></div></td><td>管理 · 可读私密</td><td class="muted">9 月 2 日</td><td class="muted">刚刚</td><td class="acts"><button class="btn sm ghost danger">吊销</button></td></tr>
<tr><td><div class="t">张的 iPhone</div></td><td>读写</td><td class="muted">9 月 2 日</td><td class="muted">昨天 18:02</td><td class="acts"><button class="btn sm ghost danger">吊销</button></td></tr>
<tr><td><div class="t">browser</div><div class="s">浏览器扩展</div></td><td>读写</td><td class="muted">9 月 14 日</td><td class="muted">今天 14:32</td><td class="acts"><button class="btn sm ghost danger">吊销</button></td></tr>
<tr><td><div class="t">claude-code</div><div class="s">Agent · MCP</div></td><td>只读</td><td class="muted">10 月 8 日</td><td class="muted">12 分钟前</td><td class="acts"><button class="btn sm ghost danger">吊销</button></td></tr>
<tr><td><div class="t">old-thinkpad</div></td><td>读写</td><td class="muted">2025 年 3 月 11 日</td><td style="color:var(--warn)">从未使用</td><td class="acts"><button class="btn sm ghost danger">吊销</button></td></tr>
</tbody></table>`).replace('<div class="card-head"><h3></h3><span class="spacer"></span></div>', '')}`;
const TOKEN_NEW = dialog('pixel-8 的令牌', `<p>它只显示这一次。在那台设备上用它登录网页，或放进环境变量 <code>KB_TOKEN</code>。</p><pre class="secret" style="margin-top:12px">kb_w_7Qx2mVn4Lr9TzBc6HsYp3KdF8aWe1JuG</pre>`, `<button class="btn">关闭</button><button class="btn primary">${I('copy', 's16')}复制</button>`);
const sysrow = (t, s, btn, help = '', badge = '') => `<div class="sysrow"><div><div class="t">${t}${badge}</div><div class="s">${s}</div>${help ? `<div class="help">${help}</div>` : ''}</div><div class="row">${btn}</div></div>`;
const SYSTEM = `${card('维护', `
${sysrow('索引', '上次同步 12 分钟前，成功。新文档入库后空闲 60 秒自动同步。', '<button class="btn">立即同步</button>')}
${sysrow('备份', '上次备份 11 月 27 日 03:00（9 天前）· 218 MB', '<button class="btn">立即备份</button>', '备份位置和自动备份在 kb.toml 的 [backup] 里设置。')}
${sysrow('内容更新', '检查收藏的项目和已入库的网页有没有变化', '<button class="btn">更新 GitHub 项目信息</button><button class="btn" disabled><span class="spinner"></span>正在检查 34 / 50</button>', '网页一次最多检查 50 个最久没查过的；有更新的重新处理，原链接失效的会标出来。')}
${sysrow('提醒', '未完成 5 条，其中到期 2 条 · 没有配置推送，到期只在网页里提示', '<button class="btn" disabled title="先在 kb.toml 的 [remind] 里填推送地址">发一条测试</button>', '推送地址在 kb.toml 的 [remind] 里设置；提醒在主页用 /提醒 管理。')}
${sysrow('保险箱', '4 条密文 · 网页里解锁：不允许（只在扩展和命令行里解锁）', '', '端到端加密：这里只有密文，后台看不到内容，也不能重设主密码。')}
${sysrow('语义检索', '常驻 QMD 运行中 · 重排序：已自动启用（实测 1.8 秒）', '<button class="btn">重启常驻 QMD</button>', '重启时语义检索会中断几秒到几十秒（要重新加载模型）。', ' <span class="badge ok">运行中</span>')}
${sysrow('Git 镜像', '861 篇，上次发布 12 分钟前 · 每次同步后自动发布', '<button class="btn">发布镜像</button>')}
${sysrow('自检', '检查依赖、目录、索引和模型连通', '<button class="btn">运行检查</button><button class="btn ghost">完整检查本地模型</button>')}`.replace('<div class="sysrow">', '<div class="sysrow" style="border-top:0">'))}
<div class="cols">
${card('入库把关', `<div class="form">${field('最低质量评分（1–5）：低于它的文档进待确认', inp('3', '', '', ' type="number" style="width:120px"'))}${field('分类最低把握（0–1）：低于它的文档进待确认', inp('0.6', '', '', ' type="number" style="width:120px"'))}${field('最大删除比例（0–1）：清洗时删掉的内容超过它就进待确认', inp('0.3', '', '', ' type="number" style="width:120px"'))}<div class="row"><button class="btn primary">保存</button><span class="help">立即生效，保存在 <code>.kb/settings.json</code></span></div></div>`)}
${card('只能在配置文件里改的项目', `<dl class="kv"><dt>外部模型</dt><dd>gpt-4.1-mini · api.openai.com</dd><dt>本地模型</dt><dd>qwen3:14b / qwen2.5vl:7b · 127.0.0.1:11434</dd><dt>隐私规则</dt><dd>路径 <code>~/Documents/私人/**</code>　域名 <code>*.bank.com</code></dd><dt>配置文件</dt><dd><code>/srv/kb/kb.toml</code></dd></dl><div class="card-pad help" style="padding-top:0">模型地址、密钥、抓取线路、备份位置和隐私规则涉及安全，只能在中心机的 kb.toml 里修改，改后重启 kb serve。</div>`)}
</div>`;
const DOCTOR = dialog('检查发现问题', `<pre class="secret" style="user-select:text;font-size:var(--fs-sm);margin-top:10px">✓ 依赖：qmd 0.9.4、pandoc 3.5
✓ 目录：raw_mds、rag_ready_mds、sources 可写
✓ 索引：872 篇，和状态库一致
✓ 外部模型：gpt-4.1-mini 可用（0.8 秒）
✗ 本地模型：127.0.0.1:11434 连接被拒绝
  私密内容会搁置，直到它恢复
✓ 四层校验：抽查 20 篇，代码块哈希一致</pre>`, '<button class="btn primary">关闭</button>', 'wide');

const SKEL = `<div class="tiles">${[0, 1, 2, 3].map(() => `<div class="card tile"><span class="skel w60"></span><span class="skel" style="height:28px;width:40%;margin-top:10px"></span></div>`).join('')}</div><div class="card card-pad"><span class="skel title"></span><span class="skel w80" style="margin-top:14px"></span><span class="skel w60" style="margin-top:10px"></span><span class="skel w80" style="margin-top:10px"></span></div>`;

/* ---------- 回收站（0.6） ---------- */
const trow = o => `<tr><td class="pick">${ck(o.pick, '选择 ' + o.t)}</td><td><div class="t" title="${o.t}">${o.t}</div><div class="s">${o.kind} · ${o.s}</div></td><td class="nowrap">${o.was === '待确认' ? st('warn', '丢弃的草稿') : (o.cat || '<span class="muted">—</span>')}</td><td class="nowrap muted">${o.when} · ${o.by}</td><td class="nowrap"><span class="left-days${o.left <= 3 ? ' soon' : ''}">还留 ${o.left} 天</span></td><td class="nowrap" style="text-align:right"><button class="btn sm">放回去</button> <button class="btn sm ghost danger">彻底删除</button></td></tr>`;
const TRASH_ROWS = [
  { t: 'reviewdog/reviewdog', s: 'github.com/reviewdog/reviewdog', kind: '开源', cat: 'dev', when: '今天 14:40', by: '张的 MacBook', left: 30 },
  { t: '打印机在 3 楼东侧，驱动选 HP M479 PCL6', s: "22 字", kind: "备忘", cat: "", when: '12 月 3 日', by: '张的 iPhone', left: 25, pick: true },
  { t: 'Agents in production: what we learned', s: 'simonwillison.net/2026/Nov/18/agents-in-production/', kind: '网页', was: '待确认', when: '11 月 22 日', by: '张的 MacBook', left: 14 },
  { t: '旧的部署笔记（已被新版替代）', s: 'deploy-old.md', kind: '笔记', cat: 'deploy', when: '11 月 10 日', by: '张的 MacBook', left: 2 },
];
const TRASH = `<div class="toolbar"><div class="search">${I('search', 's16')}<input class="input" placeholder="按标题或来源筛选" aria-label="筛选"></div><span class="spacer"></span><span class="trash-note">${I('clock', 's16')}删除的内容在这里保留 30 天，到期自动清掉</span><button class="btn danger">清空回收站</button></div>
<section class="card" style="overflow:hidden"><table class="table mid"><thead><tr><th class="pick">${ck(false, '选择全部')}</th><th>文档</th><th style="width:124px">原来在</th><th style="width:210px">删除时间 · 设备</th><th style="width:96px">到期</th><th style="width:190px"></th></tr></thead><tbody>${TRASH_ROWS.map(trow).join('')}</tbody></table><div class="pager"><span>共 4 篇 · 占 1.2 MB</span></div></section>`;
const K_SEC = sec('trash', 'K', '回收站（0.6）', '删除和丢弃的内容先到这里，30 天后自动清掉。“放回去”恢复到原来的分类和状态；原来的分类已经不在了就放进待处理。保险箱和提醒不进回收站。',
  spec('K1', '回收站', '最快到期的用警示色。丢弃的草稿放回去之后回到待处理。', shell('回收站', TRASH), { w: 'w-wide', h: 460 }),
  spec('K2', '放回去之后', '提示条里说清放回了哪里，以及多久能搜到。', shell('回收站', TRASH, { over: toast('已放回 dev 分类。索引约 60 秒后更新，之后就能搜到', false, '去看看') }), { w: 'w-wide', h: 460 }),
  spec('K3', '清空的确认', '确认按钮写动作和数量；说明连同历史版本一起删，原件不删。', shell('回收站', TRASH, { over: dialog('清空回收站？', '<p>4 篇文档和它们的历史版本会被彻底删除，不能找回。</p><p class="help" style="margin-top:8px">原件（<code>sources/</code>）不受影响，要连原件一起删请用 <code>kb remove --purge</code>。</p>', '<button class="btn primary">取消</button><button class="btn danger">彻底删除 4 篇</button>') }), { w: 'w-wide', h: 460 }),
  spec('K4', '空的回收站', '', shell('回收站', empty('trash', '回收站是空的', '删除或丢弃的内容会在这里保留 30 天。保留天数在 <code>kb.toml</code> 的 <code>[trash] keep_days</code> 里改，设成 0 就是直接删除。')), { w: 'w-wide', h: 360 }));

export default () => page({ file: 'admin.html', title: '管理后台',
  intro: '只做电脑端：左侧导航、右侧内容，窗口宽度不到 1000 像素时只显示一句提示。每个框是 1280 像素宽的窗口。0.4 新增“标签”页和分类页里的建议队列；其余各页统一了页头、卡片、表格和空态。',
  toc: [['overview', 'A 概览'], ['pending', 'B 待处理'], ['items', 'C 全部内容'], ['tasks', 'D 后台任务'], ['stats', 'E 查询统计'], ['cats', 'F 分类'], ['tags', 'G 标签'], ['tokens', 'H 访问令牌'], ['system', 'I 系统'], ['edge', 'J 加载、出错、没有权限、窗口太窄'], ['trash', 'K 回收站（0.6）']],
  body: [
    sec('overview', 'A', '概览', '第一屏回答三个问题：库里有多少东西、有什么等我处理、系统是否正常。“需要处理”是这一页唯一要人动手的地方。',
      spec('A1', '概览', '', shell('概览', OVERVIEW, { sub: 'pkbs 0.5.0 · 已运行 26 小时' }), { w: 'w-wide', h: 800 }),
      spec('A2', '概览（暗色）', '', shell('概览', OVERVIEW, { sub: 'pkbs 0.5.0 · 已运行 26 小时' }), { w: 'w-wide', h: 800, theme: 'dark' }),
      spec('A3', '一切正常时', '“需要处理”卡片不消失，换成一句确认。', `<div style="padding:20px">${card('需要处理', empty('okc', '没有需要处理的事', '待确认、被拦下、失败的文档，以及备份、同步、标签的问题会出现在这里。').replace('class="empty"', 'class="empty sm"'))}</div>`, { w: 'w-half' })),
    sec('pending', 'B', '待处理', '左边列表、右边详情。详情里先说“为什么没有直接入库”，再给动作。J / K 上下移动，A 确认入库，X 丢弃。',
      spec('B1', '待确认', '主操作是“确认入库”；分类可以在确认前改。', shell('待处理', PENDING, { sub: '需要你确认、因含敏感信息被拦下、处理失败，或因本地模型不可用而搁置的文档。' }), { w: 'w-wide', h: 760 }),
      spec('B2', '详情：已拦下', '和主页上的处理方式是同一个组件；预览里把命中的片段标出来。', `<div style="padding:20px">${PANE_HELD}</div>`, { w: 'w-half' }),
      spec('B3', '详情：失败', '错误写原因和出路；主操作是“重试”。', `<div style="padding:20px">${PANE_FAIL}</div>`, { w: 'w-half' }),
      spec('B4', '没有待处理的文档', '', shell('待处理', `<section class="card">${empty('okc', '没有需要处理的文档', '待确认、被拦下、失败和私密未处理的文档会出现在这里。')}</section>`, { sub: '需要你确认、因含敏感信息被拦下、处理失败，或因本地模型不可用而搁置的文档。' }).replace('<span class="count warn">3</span>', ''), { w: 'w-wide', h: 420 })),
    sec('items', 'C', '全部内容', '所有提交过的来源及其状态。勾选后表格上方出现批量操作条；点一行在右侧编辑。',
      spec('C1', '已选 2 篇，正在看其中一篇', '', shell('全部内容', ITEMS, { sub: '所有提交过的来源及其状态。点一行查看和修改。' }), { w: 'w-wide', h: 760 }),
      spec('C2', '批量删除确认', '写清数量和后果；可选连原件一起删。', shell('全部内容', ITEMS, { sub: '所有提交过的来源及其状态。点一行查看和修改。', over: dialog('删除 2 篇？', `<p>文档会从知识库和索引里删除；原件保留在 <code>sources/</code> 里，之后可以重新入库。</p><div style="margin-top:14px">${chk('同时删除留存的原件', false)}</div>`, '<button class="btn">取消</button><button class="btn danger solid">删除 2 篇</button>') }), { w: 'w-wide', h: 760 })),
    sec('tasks', 'D', '后台任务', '添加、导入、同步、备份这些在后台排队执行的事，最近 40 条。只读，没有主操作。',
      spec('D1', '后台任务', '', shell('后台任务', TASKS, { sub: '添加、导入、同步、备份这些在后台排队执行的事，最近 40 条。' }), { w: 'w-wide', h: 600 })),
    sec('stats', 'E', '查询统计', '来自查询记录：哪些词搜不到、哪些文档常用、哪些没人碰。',
      spec('E1', '查询统计', '', shell('查询统计', STATS, { sub: '来自查询记录：哪些词搜不到、哪些文档常用、哪些没人碰。' }), { w: 'w-wide', h: 900 }),
      spec('E2', '还没有数据', '', `<div style="padding:20px"><section class="card">${empty('chart', '这段时间还没有查询记录', 'Agent 或你自己用 kb find、网页查找之后，这里会有数据。')}</section></div>`, { w: 'w-half' })),
    sec('cats', 'F', '分类', '分类保持一级、由人定义。0.4：模型想新增的分类只进建议队列，采纳后才加进表里。',
      spec('F1', '分类表 + 建议队列（刚采纳了 security，还没保存）', '采纳把建议填成表格最后一行，等“保存”一起生效。', shell('分类', CATS, { sub: '模型分类时只能从这张表里选。说明会原样发给模型，写得越具体分得越准。' }), { w: 'w-wide', h: 860 }),
      spec('F2', '采纳时顺便移动文档', '', `<div style="position:relative;height:330px">${dialog('采纳“security”？', `<p>新分类加进分类表（还要点“保存”才生效）。</p><div class="stack" style="margin-top:14px">${field('说明（会原样发给模型）', inp('安全：漏洞、加固、密钥管理、审计'))}${chk('保存后把还在待处理里的 5 篇归到这个分类', true, '现在在 deploy（7）和 dev（4）')}</div>`, '<button class="btn">取消</button><button class="btn primary">加进分类表</button>')}</div>`, { w: 'w-half' })),
    sec('tags', 'G', '标签（0.4 新增）', '对应 kb tags check 和 kb tags merge。四个页签：疑似重复、只用一次、全部标签、别名表。',
      spec('G1', '疑似重复', '每组一行：选留下哪个（默认用得最多的），写明判断依据和会改多少篇。点“合并”后按钮就地变成“确认合并，改 N 篇”（第二行就是这个状态），再点一次才执行，不弹对话框。', shell('标签', TAGS_DUPE, { sub: TAG_SUB }), { w: 'w-wide', h: 860 }),
      spec('G2', '只用一次', '给出最接近的已有标签作建议；没有相近的就建议保留。可以多选后批量处理。', shell('标签', TAGS_ONCE, { sub: TAG_SUB }), { w: 'w-wide', h: 820 }),
      spec('G3', '全部标签（暗色）', '按使用次数排序；每行可以改名或并入别的标签。', shell('标签', tagTiles + TAGS_ALL, { sub: TAG_SUB }), { w: 'w-wide', h: 760, theme: 'dark' }),
      spec('G4', '全部合并的确认', '单组合并在行内确认；全部合并涉及的文档多，用对话框确认一次。', `<div style="position:relative;height:300px">${MERGE_ALL}</div>`, { w: 'w-half' }),
      spec('G5', '手动并入', '输入时在已有标签里找；默认记进别名表。', `<div style="position:relative;height:420px">${MERGE_ONE}</div>`, { w: 'w-half' }),
      spec('G6', '合并后的反馈', '这一组从列表里消失，底部提示改了多少篇。', `<div style="position:relative;height:120px">${toast('已把 Claude Code、claude_code 并入 claude-code，改了 11 篇文档')}</div>`, { w: 'w-half' }),
      spec('G7', '没有疑似重复', '', `<div style="padding:20px"><section class="card">${empty('okc', '没有疑似重复的标签', '上次检查是 12 分钟前，共 312 个标签。入库时会自动归一大小写、空白和别名。')}</section></div>`, { w: 'w-half' })),
    sec('tokens', 'H', '访问令牌', '每台设备一个令牌，丢了哪台吊销哪台。',
      spec('H1', '访问令牌', '', shell('访问令牌', TOKENS, { sub: '每台设备一个令牌，丢了哪台吊销哪台。库里只保存令牌的哈希。' }), { w: 'w-wide', h: 640 }),
      spec('H2', '新令牌只显示一次', '', `<div style="position:relative;height:280px">${TOKEN_NEW}</div>`, { w: 'w-half' }),
      spec('H3', '吊销确认', '', `<div style="position:relative;height:240px">${dialog('吊销 张的 iPhone 的令牌？', '<p>这台设备会立即失去访问权限，已登录的网页也会退出。</p>', '<button class="btn">取消</button><button class="btn danger solid">吊销</button>')}</div>`, { w: 'w-half' })),
    sec('system', 'I', '系统', '维护动作、入库把关和只读的配置信息。维护区每行一件事：名字、现状、按钮。',
      spec('I1', '系统', '正在执行的动作按钮换成进度并禁用；不能用的按钮禁用并在悬停时说明原因。', shell('系统', SYSTEM, { sub: '维护动作、入库把关和只读的配置信息。' }), { w: 'w-wide', h: 1100 }),
      spec('I2', '自检结果', '', `<div style="position:relative;height:400px">${DOCTOR}</div>`, { w: 'w-opt' })),
    sec('edge', 'J', '加载、出错、没有权限、窗口太窄', '',
      spec('J1', '加载中', '超过 300 毫秒才显示骨架，形状和将要出现的内容一致。', shell('概览', SKEL), { w: 'w-wide', h: 420 }),
      spec('J2', '读取失败', '页面内的错误横幅，带“重试”。导航仍然可用。', shell('查询统计', banner('bad', 'alert', '<b>读取失败</b><br>连不上中心机（pkbs.ai）。检查网络，或者 kb serve 是否还在运行。', '<button class="btn sm">重试</button>')), { w: 'w-wide', h: 320 }),
      spec('J3', '没有管理权限', '用可提交或只读令牌打开后台地址。', `<div class="narrow" style="min-height:380px">${empty('lock', '这个令牌不能进管理后台', '当前登录的是“张的 iPhone”（可提交）。换一个管理权限的令牌，或在中心机上运行 <code>kb token add 设备名 --scope admin</code>。', '<div class="row" style="justify-content:center"><a class="btn" href="#">回到主页</a><button class="btn primary">换一个令牌登录</button></div>')}</div>`, { w: 'w-half' }),
      spec('J4', '窗口太窄（不到 1000 像素）', '不渲染后台，只留一句话和回主页的按钮。', `<div class="narrow" style="min-height:380px">${empty('monitor', '管理功能请在电脑上使用', '把窗口拉宽到 1000 像素以上，或换到电脑上。手机上可以查找、阅读和添加。', '<a class="btn primary" href="#">回到主页</a>')}</div>`, { w: 'w-half' }),
      spec('J5', '后台里的头像菜单', '', shell('概览', SKEL, { menu: amenu({ inAdmin: true }) }), { w: 'w-wide', h: 420 })),
    K_SEC,
  ].join('') });
