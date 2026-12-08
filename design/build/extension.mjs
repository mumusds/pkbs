import { mark, wordmark } from './brand.mjs';
import { quick, filters, I, page, sec, spec, sbox, setup, field, sel, inp, chk, catField, tagField, noteField, privChk, laterChk, banner, toast, avatar } from './lib.mjs';

const LOGO = mark(22, { cls: 'logo-s' });
const head = (o = {}) => `<div class="head">${LOGO}<b>保存到知识库</b>${o.bare ? '' : `<button class="ic sq" aria-label="调出输入框" title="调出输入框（搜索和全部命令）">${I('window', 's16')}</button><button class="ic sq" aria-label="打开知识库" title="打开知识库">${I('ext', 's16')}</button><button class="ic sq" aria-label="保险箱" title="保险箱">${I('lock', 's16')}</button>`}<button class="ic sq" aria-label="设置" title="设置">${I('sliders', 's16')}</button></div>`;
const pg = (t, u) => `<div><div class="page-title">${t}</div><div class="page-url">${u}</div></div>`;
const seg = (opts, on) => `<div class="seg block" role="radiogroup" aria-label="存成什么">${opts.map((o, i) => `<button role="radio" aria-checked="${i === on}">${o}</button>`).join('')}</div>`;
const foot = (label = '保存', o = {}) => `<div class="foot"><span class="help">${o.hint || '<kbd>Ctrl</kbd> <kbd>Enter</kbd>'}</span><span class="spacer"></span><button class="btn primary"${o.dis ? ' disabled' : ''}>${o.busy ? '<span class="spinner"></span>' : ''}${label}</button></div>`;
const pop = (inner, o = {}) => `<main class="popup ext">${head(o)}${inner}</main>`;
const msg = (cls, icon, title, small, extra = '') => `<div class="msg ${cls}" role="status">${icon === 'spin' ? '<span class="spinner"></span>' : I(icon)}<div style="flex:1;min-width:0"><b>${title}</b>${small ? `<small>${small}</small>` : ''}${extra}</div></div>`;
const T1 = 'RAG 评测到底该测什么：从召回率到“答对了吗” - 少数派', U1 = 'sspai.com/post/93210';
const ta = (v, ph) => `<textarea class="input" rows="2" placeholder="${ph}">${v}</textarea>`;

const ARTICLE = pop(`${pg(T1, U1)}${seg(['文章', '网址'], 0)}<div class="mode-help">把你现在看到的页面内容发给中心机，清洗后全文存档。需要登录才能看的页面也能存。</div>
${field('备注', ta('', '这是什么、为什么存它（可选）'))}<div class="two">${field('分类', sel(['自动判断', 'deploy', 'dev', 'ai', 'reading', 'personal（仅本地）']))}${field('标签', inp('', '逗号分隔（可选）'))}</div>
<div class="checks">${chk('待看', false)}${chk('私密（只交给本地模型）', false)}</div><details class="more"><summary>更多</summary>${chk('让中心机抓取', false, '只发网址，由中心机自己去抓。需要登录才能看的页面不要勾选。')}</details>${foot()}`);
const LINK = pop(`<div>${field('标题', inp('RAG 评测到底该测什么：从召回率到“答对了吗”'))}<div class="page-url" style="margin-top:4px">sspai.com/post/93210</div></div>${seg(['文章', '网址'], 1)}<div class="mode-help">只存链接，不存全文。会带上标题和开头 1500 字，让模型写一句简介、打 3 到 6 个标签。</div>
${field('备注', ta('讲 RAG 评测的，周末看', '这是什么、为什么存它（可选）'))}<div class="two">${field('主题', inp('', '放进哪一组（可选）'))}${field('标签', inp('RAG，评测', '逗号分隔（可选）'))}</div>${foot('存为网址')}`);
const SELECTION = pop(`${pg(T1, U1)}${seg(['文章', '网址'], 0)}<div>${chk('只保存选中的部分', true, '已选中 386 个字。存成一条节选，记下它来自哪个页面。')}<div class="quote">评测集不需要大。我们的经验是 40 到 60 个问题就能区分出两个方案的好坏，关键是每个问题都要有人工确认过的“应该命中哪篇文档”，否则召回率这个数字没有意义……</div></div>
${field('备注', ta('', '这是什么、为什么存它（可选）'))}<div class="two">${field('分类', sel(['自动判断']))}${field('标签', inp('', '逗号分隔（可选）'))}</div><div class="checks">${chk('待看', false)}${chk('私密（只交给本地模型）', false)}</div>${foot('保存选中内容')}`);
const done = (m, o) => pop(`${pg(T1, U1)}${m}`, o);

const A = sec('popup', 'A', '弹窗', '点工具栏图标（Alt+Shift+K）打开，380 像素宽。0.4：顶部加“文章 / 网址”切换（记住上次的选择）；原来的“只发送网址”改名“让中心机抓取”收进“更多”；页面上有选中的文字时出现“只保存选中的部分”。头部多一个“调出输入框”。主操作只有一个，按钮文案跟着变。',
  spec('A1', '文章（默认）', '', ARTICLE, { w: 'w-pop', cls: 'plain' }),
  spec('A2', '网址', '标题可以改；字段换成“主题”和“标签”（你填的标签排在前面，模型给的补在后面）；没有“私密”（网址不支持）。这类请求当场完成，不用等。', LINK, { w: 'w-pop', cls: 'plain' }),
  spec('A3', '有选中内容', '多一个默认勾上的“只保存选中的部分”，下面是三行以内的引用预览。', SELECTION, { w: 'w-pop', cls: 'plain' }),
  spec('A4', '文章（暗色）', '', ARTICLE, { w: 'w-pop', cls: 'plain', theme: 'dark' }),
  spec('A5', '提交中', '表单收起，只留页面标题和进度。可以关掉窗口。', done(msg('', 'spin', '已提交，中心机正在处理', '可以关掉这个窗口，不影响处理。')), { w: 'w-pop', cls: 'plain' }),
  spec('A6', '结果：已入库', '给出分类和标签，可以直接打开。', done(msg('ok', 'okc', '已入库', '分类：ai', `<div class="tags"><span class="tag">rag</span><span class="tag">评测</span><span class="tag">召回率</span></div>`) + `<div class="actions"><button class="btn">在知识库里打开</button></div>`), { w: 'w-pop', cls: 'plain' }),
  spec('A7', '结果：网址已收藏', '', done(msg('ok', 'okc', '网址已收藏', '主题：未分组', `<small style="margin-top:4px;color:var(--text)">简介：讲 RAG 系统评测该看哪些指标，附一个 50 题的评测集做法。</small><div class="tags"><span class="tag">rag</span><span class="tag">评测</span><span class="tag">待读</span></div>`)), { w: 'w-pop', cls: 'plain' }),
  spec('A17', '结果：图片已收下', '图片要识别文字，会慢一些。', pop(`${msg('', 'spin', '已收下，正在识别文字', 'IMG_4471.jpg · 来自：RAG 评测到底该测什么')}`), { w: 'w-pop', cls: 'plain' }),
  spec('A8', '结果：待确认', '', done(msg('warn', 'alert', '已收下，等你确认后入库', '分类把握只有 0.42（低于 0.6）') + `<div class="actions"><button class="btn">去确认</button></div>`), { w: 'w-pop', cls: 'plain' }),
  spec('A9', '结果：已拦下', '', done(msg('warn', 'shield', '已拦下，没有发给任何模型', '内容里像是有密钥或证件号。请打开知识库网页选择处理方式。') + `<div class="actions"><button class="btn">去处理</button></div>`), { w: 'w-pop', cls: 'plain' }),
  spec('A10', '结果：已经存过', '', done(msg('', 'info', '已经存过，内容没有变化', '上次保存：11 月 30 日')) , { w: 'w-pop', cls: 'plain' }),
  spec('A11', '保存失败', '写原因；表单内容保留，可以重试。', pop(`${pg(T1, U1)}${msg('bad', 'badc', '保存失败', '连不上中心机 pkbs.ai（超时）。检查网络，或中心机是否在运行。')}${foot('重试', { hint: '<button class="linkbtn" style="font-size:var(--fs-sm)">检查设置</button>' })}`), { w: 'w-pop', cls: 'plain' }),
  spec('A12', '页面太大', '给两条出路，都能直接点。', pop(`${pg('2026 年前端框架年度报告（完整版）', 'stateofjs.com/2026/report')}${msg('warn', 'alert', '这个页面超过了中心机的上传上限（20 MB）', '', `<div class="row" style="margin-top:8px"><button class="btn sm">改存为网址</button><span class="help">或者先选中要存的部分</span></div>`)}`), { w: 'w-pop', cls: 'plain' }),
  spec('A13', '还没有设置', '', pop(`${msg('', 'info', '还没有设置中心机地址和令牌', '填好之后就能保存页面。')}<div class="actions"><button class="btn primary">去设置</button></div>`, { bare: true }), { w: 'w-pop', cls: 'plain' }),
  spec('A14', '这个页面不能保存', '浏览器内部页面、扩展商店等。', pop(`${pg('扩展程序', 'chrome://extensions')}${msg('', 'info', '这个页面不能保存', '只支持 http 和 https 的网页。')}`), { w: 'w-pop', cls: 'plain' }),
  spec('A15', '只读令牌', '', pop(`${pg(T1, U1)}${msg('warn', 'lock', '这个令牌只有读权限，不能保存', '在中心机上生成一个 write 权限的令牌。')}<div class="actions"><button class="btn">检查设置</button></div>`), { w: 'w-pop', cls: 'plain' }),
  spec('A16', '读不到页面内容', '浏览器不让扩展访问这一页时，自动切到“网址”，并说明原因。', pop(`${pg('发票查验平台', 'inv-veri.chinatax.gov.cn')}${seg(['文章', '网址'], 1).replace('aria-checked="false">文章', 'aria-checked="false" disabled style="opacity:.45;cursor:not-allowed">文章')}<div class="mode-help">读不到这个页面的内容（浏览器不允许扩展访问它），只能存为网址。</div>${field('备注', ta('', '这是什么、为什么存它（可选）'))}${foot('存为网址')}`), { w: 'w-pop', cls: 'plain' }),
);

const bar = (url, cls, txt, tip) => `<div class="chrome-bar"><div class="url">${url}</div><div class="tb-icon${tip ? ' on' : ''}">${LOGO}${cls ? `<span class="bdg ${cls}">${txt}</span>` : ''}</div></div>${tip ? `<div style="display:flex;justify-content:flex-end;padding:6px 10px 14px"><div class="tip">${tip}</div></div>` : '<div style="height:20px"></div>'}`;
const MENU = [['保存此页面到知识库', '页面'], ['只收藏此页面的网址', '页面'], ['保存选中的内容到知识库', '选中文字'], ['保存此链接到知识库（抓全文）', '链接'], ['只收藏此链接的网址', '链接'], ['保存图片到知识库', '图片']];
const ctx = (on, show) => `<div class="ctx" role="menu">
  <div class="dim">返回</div><div class="dim">图片另存为…</div><hr>
  <div>${mark(16, { cls: 'logo-s xs' })} pkbs 收藏<span class="spacer"></span>▸</div>
  ${MENU.map(([t], i) => show.includes(i) ? `<div class="sub${i === on ? ' on' : ''}">${t}</div>` : '').join('')}
</div>`;

const B = sec('context', 'B', '右键菜单和结果反馈', '右键菜单和“保存选中内容”的快捷键不打开弹窗，也不申请通知权限。结果靠工具栏图标上的角标反馈：处理中“…”，成功“✓”留 4 秒，需要处理或失败“!”留 15 秒，鼠标停在图标上能看到原因；再点图标，弹窗顶部显示上一次的结果。',
  spec('B1', '右键菜单：在图片上', '六项按出现的位置显示：页面上两项，选中文字、图片各一项，链接两项。浏览器会把它们收进一个以扩展命名的子菜单。', `<div style="padding:20px;display:flex;gap:20px;background:var(--surface)">${ctx(5, [0, 1, 5])}<table class="keys" style="font-size:var(--fs-sm);align-self:flex-start"><tbody>${MENU.map(m => `<tr><td>${m[0]}</td><td class="muted">${m[1]}</td></tr>`).join('')}</tbody></table></div>`, { w: 'w-opt' }),
  spec('B2', '处理中', '灰底“…”。', bar('sspai.com/post/93210', 'busy', '…'), { w: 'w-third', cls: 'plain' }),
  spec('B3', '图片：已入库', '绿底“✓”，4 秒后清掉。提示里写来源页面。', bar('sspai.com/post/93210', 'ok', '✓', '图片已入库 · 来自：RAG 评测到底该测什么'), { w: 'w-third', cls: 'plain' }),
  spec('B4', '选中内容：已入库', '', bar('sspai.com/post/93210', 'ok', '✓', '选中的 386 个字已入库 · 分类 ai'), { w: 'w-third', cls: 'plain' }),
  spec('B5', '需要你处理', '琥珀底“!”，留 15 秒：待确认或已拦下。', bar('internal.wiki/deploy/prod', 'warn', '!', '已拦下，没有发给任何模型。点图标去处理'), { w: 'w-third', cls: 'plain' }),
  spec('B6', '失败', '红底“!”，留 15 秒。提示里写原因。', bar('mp.weixin.qq.com/s/Zk3xQ0aB9', 'bad', '!', '保存失败：连不上中心机 pkbs.ai'), { w: 'w-third', cls: 'plain' }),
  spec('B8', '图片取不到', '同源取不到时自动改让中心机去抓；都不行才报失败。', bar('pan.example.com/s/1aB3', 'bad', '!', '图片存不了：需要登录且不允许跨域读取。可以右键另存后拖进网页'), { w: 'w-third', cls: 'plain' }),
  spec('B7', '再点图标：上一次的结果', '弹窗顶部一条结果，下面仍然是当前页面的表单。', pop(`${msg('ok', 'image', '刚才：图片已入库', '来自：RAG 评测到底该测什么 · 1 分钟前', '')}${pg(T1, U1)}${seg(['文章', '网址'], 0)}${field('备注', ta('', '这是什么、为什么存它（可选）'))}${foot()}`), { w: 'w-pop', cls: 'plain' }),
);

const optForm = (state, o = {}) => `<main class="options ext">
  <h1>${LOGO}pkbs 收藏 · 设置</h1>
  <p>填写你自己的中心机地址和这台设备的令牌。令牌只保存在这个浏览器里，只会发给下面这个地址。</p>
  <div class="card">
    ${field('中心机地址', `<input class="input lg${o.badUrl ? '' : ''}" value="${o.url ?? 'https://pkbs.ai'}" placeholder="http://hub:8765 或 https://kb.example.net"${o.badUrl ? ' aria-invalid="true"' : ''}>${o.badUrl ? `<span class="err">${I('alert', 's16')}地址不合法，要以 http:// 或 https:// 开头。</span>` : ''}`)}
    ${field('访问令牌（需要 write 权限）', `<input class="input lg mono" type="password" value="${o.empty ? '' : 'kb_w_7Qx2mVn4Lr9TzBc6HsYp3KdF8aWe'}" placeholder="kb_…">`)}
    <div class="row"><button class="btn primary"${o.busy ? ' disabled' : ''}>${o.busy ? '<span class="spinner"></span>正在测试…' : '保存并测试'}</button></div>
    ${state || ''}
  </div>
  ${o.more === false ? '' : `<div class="card"><b>快捷键</b>
    <table class="keys"><tr><td><kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>K</kbd></td><td>打开弹窗，保存当前页面</td></tr><tr><td><kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>S</kbd></td><td>直接保存选中的内容；没有选中时保存整页</td></tr><tr><td><kbd>Ctrl</kbd> <kbd>Shift</kbd> <kbd>9</kbd></td><td>调出输入框（Chromium，浏览器不在前台也有效；Firefox 是 <kbd>Alt</kbd> <kbd>Shift</kbd> <kbd>L</kbd>）</td></tr></table>
    <p>在页面、选中的文字、图片或链接上点右键也可以保存。</p><div class="row"><button class="btn sm">${I('ext', 's16')}去浏览器里改快捷键</button></div></div>
  <div class="card"><b>存为网址</b>${chk('生成简介和标签', true, '存为网址时带上页面开头 1500 字，让模型写一句简介、打 3 到 6 个标签。关掉后只存标题和链接。')}</div>
  <div class="card"><b>怎么得到令牌</b><ol style="font-size:var(--fs-sm);color:var(--muted);margin:0;padding-left:20px"><li>在中心机上运行 <code>kb token add browser --scope write</code>，或在网页后台的“访问令牌”里生成。</li><li>把输出的令牌粘贴到上面。保存时浏览器会询问是否允许访问这个地址，选择允许。</li></ol></div>`}
</main>`;
const C = sec('options', 'C', '设置页', '一张表单：地址、令牌、“保存并测试”。测试结果写在按钮下面，成功、警告、失败各有说法。',
  spec('C1', '第一次打开', '', optForm('', { url: '', empty: true }), { w: 'w-opt', cls: 'plain' }),
  spec('C2', '已连接', '', optForm(msg('ok', 'okc', '已连接，设备名 browser，权限 读写', '现在可以点工具栏上的图标保存页面了。'), { more: false }), { w: 'w-opt', cls: 'plain' }),
  spec('C3', '测试中 / 地址不合法', '', optForm('', { busy: true, more: false }) + `<hr style="border:0;border-top:1px solid var(--border);margin:0">` + optForm('', { badUrl: true, url: 'pkbs.ai', more: false }).replace(/<h1>[\s\S]*?<\/p>/, ''), { w: 'w-opt', cls: 'plain' }),
  spec('C4', '连上了但有问题', '只读令牌、公网明文 HTTP 是警告；令牌不对、没给权限是错误。', `<div class="ext" style="padding:20px;display:flex;flex-direction:column;gap:10px;background:var(--surface)">
  ${msg('warn', 'alert', '已连接，设备名 claude-code。但这个令牌只有读权限', '不能保存页面；请换一个 write 权限的令牌。')}
  ${msg('warn', 'alert', '已连接，但这是公网上的明文 HTTP 地址', '令牌和页面内容在传输中没有加密。请在中心机前面加 HTTPS。')}
  ${msg('bad', 'badc', '令牌不对，或者已经被吊销', '请检查令牌是否粘贴完整。')}
  ${msg('bad', 'badc', '没有获得访问这个地址的权限', '再点一次“保存并测试”，在浏览器的提示里选择允许。')}</div>`, { w: 'w-opt', cls: 'plain' }),
);

const vpage = (inner, o = {}) => `<main class="options ext" style="max-width:640px">
  <h1>${LOGO}保险箱<span class="spacer"></span>${o.lock ? `<span class="help" style="font-weight:var(--fw-normal)">14:21 后自动锁上</span><button class="btn">${I('lock', 's16')}锁上</button>` : ''}</h1>
  <p>内容在这个浏览器里加密和解密，中心机只存密文。主密码不会离开这台设备。</p>
  ${inner}
</main>`;
const pw = (ph, v = '') => `<input class="input lg" type="password" placeholder="${ph}" value="${v}" aria-label="${ph}">`;
const vitem = (label, when, open) => `<div class="vitem${open ? ' open' : ''}"><button class="vhead" aria-expanded="${!!open}">${I('right', 's16')}<b>${label}</b><small>${when}</small></button>${open || ''}</div>`;
const VOPEN = `<div class="vbody"><pre class="secret">账号 zhang.wei\n密码 Tr4verse-Lantern-09\n动态口令种子 JBSWY3DPEHPK3PXP</pre><div class="row"><button class="btn sm">${I('copy', 's16')}复制</button><button class="btn sm">修改</button><button class="btn sm ghost">改标签</button><span class="spacer"></span><button class="btn sm ghost danger">删除</button></div></div>`;
const D = sec('vault', 'D', '保险箱页', '从弹窗的锁图标打开，是一个单独的标签页。主密码只在这里和命令行里输入。',
  spec('D1', '还没有建', '', vpage(`<form class="card"><b>建立保险箱</b><p>设一个主密码（至少 8 位）。它保护全部内容，没有“找回密码”：忘了只能用恢复码。用一句话或四个以上不相关的词。</p>${pw('主密码')}${pw('再输一遍')}<div class="row"><button class="btn primary">建立</button></div></form>`), { w: 'w-opt', cls: 'plain' }),
  spec('D2', '记下恢复码', '只显示一次；确认按钮是“我已经记下了”。', vpage(`<div class="card"><b>记下恢复码</b><p>只显示这一次。抄在纸上或存进别的密码管理器；忘了主密码时用它重设。主密码和恢复码都丢了，内容就永远解不开了。</p><div class="code-groups" aria-label="恢复码">${'K7QF 2MNX 9RTB 4HWD PL3C 8VJY 6ZSA 1EGU'.split(' ').map(g => `<span>${g}</span>`).join('')}</div><div class="row"><button class="btn">${I('copy', 's16')}复制</button><span class="spacer"></span><button class="btn primary">我已经记下了</button></div></div>`), { w: 'w-opt', cls: 'plain' }),
  spec('D3', '锁定', '没解锁也能存（只用公钥加密）；查看要先解锁。', vpage(`<form class="card"><b>解锁</b>${pw('主密码').replace('class="input lg"', 'class="input lg is-focus"')}<div class="row"><button class="btn primary">解锁</button><span class="spacer"></span><a href="#" style="font-size:var(--fs-sm)">忘了主密码</a></div></form>
  <div class="card" style="padding:0;gap:0">${vitem(`${'公司 VPN 账号'}`, '12 月 2 日')}${vitem('阿里云 RAM 子账号 AccessKey', '11 月 21 日')}${vitem('护照号', '10 月 30 日')}</div><p class="help">${I('lock', 's14')} 先解锁才能查看。不解锁也可以存入新的内容。</p>`), { w: 'w-opt', cls: 'plain' }),
  spec('D4', '主密码不对', '', vpage(`<form class="card"><b>解锁</b>${pw('主密码', 'wrongpassword').replace('class="input lg"', 'class="input lg" aria-invalid="true"')}<span class="err" style="color:var(--bad);font-size:var(--fs-sm);margin-top:-4px">主密码不对。注意大小写和输入法。</span><div class="row"><button class="btn primary">解锁</button><span class="spacer"></span><a href="#" style="font-size:var(--fs-sm)">忘了主密码</a></div></form>`), { w: 'w-opt', cls: 'plain' }),
  spec('D5', '已解锁', '点一条展开查看；15 分钟不用自动锁上，关掉浏览器也会锁上。', vpage(`<form class="card"><b>存一条</b><input class="input lg" placeholder="标签（明文，靠它搜索，例如：公司 VPN 账号）" aria-label="标签"><textarea class="input mono" rows="3" placeholder="要加密的内容" aria-label="要加密的内容"></textarea><div class="row"><button class="btn primary">加密并保存</button></div></form>
  <div class="toolbar" style="display:flex"><div class="search" style="position:relative;flex:1">${I('search', 's16').replace('class="i s16"', 'class="i s16" style="position:absolute;left:10px;top:10px;color:var(--muted)"')}<input class="input" placeholder="按标签找" style="padding-left:32px;width:100%"></div></div>
  <div class="card" style="padding:0;gap:0">${vitem('公司 VPN 账号', '12 月 2 日', VOPEN)}${vitem('阿里云 RAM 子账号 AccessKey', '11 月 21 日')}${vitem('护照号', '10 月 30 日 · 未解锁时存入')}${vitem('家里路由器后台', '9 月 14 日')}</div>
  <details class="card"><summary style="cursor:pointer;font-weight:var(--fw-bold)">主密码和恢复码</summary></details>`, { lock: true }), { w: 'w-opt', cls: 'plain' }),
  spec('D6', '已解锁（暗色）', '', vpage(`<div class="card" style="padding:0;gap:0">${vitem('公司 VPN 账号', '12 月 2 日', VOPEN)}${vitem('阿里云 RAM 子账号 AccessKey', '11 月 21 日')}${vitem('护照号', '10 月 30 日')}</div>
  <details class="card" open><summary style="cursor:pointer;font-weight:var(--fw-bold)">主密码和恢复码</summary><div class="stack" style="margin-top:10px"><p>公钥指纹 <code>9f3a 71c2 0be4 d658</code>。换主密码不用重新加密内容；恢复码不变。</p>${pw('新的主密码')}${pw('再输一遍')}<div class="row"><button class="btn">修改主密码</button><button class="btn">换一个恢复码</button></div></div></details>`, { lock: true }), { w: 'w-opt', cls: 'plain', theme: 'dark' }),
  spec('D7', '用恢复码重设', '', vpage(`<form class="card"><b>用恢复码重设主密码</b><p>重设之后旧的恢复码作废，会给你一个新的。</p><input class="input lg mono" placeholder="恢复码 XXXX-XXXX-…" value="K7QF-2MNX-9RTB-4HWD-PL3C-8VJY-6ZSA-1EGU" aria-label="恢复码">${pw('新的主密码')}${pw('再输一遍')}<div class="row"><button class="btn primary">重设</button><button class="btn">取消</button></div></form>`), { w: 'w-opt', cls: 'plain' }),
  spec('D8', '公钥对不上', '解锁时核对公钥；被换过就警告，这条横幅不能关。', vpage(`${banner('bad', 'alert', '<b>中心机上保存的公钥和你的私钥对不上，可能被人换过</b><br>之后从网页存入的内容可能是用别人的公钥加密的。请检查中心机；确认之前先不要从网页存入。')}<div class="card" style="padding:0;gap:0">${vitem('公司 VPN 账号', '12 月 2 日')}${vitem('护照号', '10 月 30 日')}</div>`, { lock: true }), { w: 'w-opt', cls: 'plain' }),
);

const win = (inner, o = {}) => `<div style="display:flex;align-items:center;gap:8px;padding:8px 12px;background:var(--surface-2);border-bottom:1px solid var(--border);font-size:var(--fs-xs);color:var(--muted)">${mark(16, { cls: 'logo-s xs' })}<span>kb — pkbs.ai</span><span class="spacer"></span>${I('x', 's14')}</div>
<div style="position:relative;min-height:${o.h || 440}px"><header class="topbar" style="height:48px;padding:0 14px"><span class="spacer"></span>${o.guest ? '<button class="btn sm">登录</button>' : avatar()}</header>
<main class="stage" style="padding:0 20px 16px;max-width:none">${inner}</main>${o.over || ''}</div>`;
const hint = t => `<p class="hint">${t}</p>`;
const E = sec('mini', 'E', '快捷键调出的输入框小窗口', '快捷键（或弹窗头部的按钮）打开一个 720×520 的小窗口，加载的就是中心机的首页，地址带 ?mini=1：不显示标志，输入框贴近顶部并自动聚焦；其余和首页完全一样（搜索、加号、全部斜杠命令）。已经开着就把它带到前面。输入框为空时按 Esc 关闭窗口。不在扩展里重做一遍输入框。',
  spec('E1', '刚打开', '焦点在输入框里。快捷行照常显示，下面一行提示。', win(sbox({ cls: 'is-focus', caret: true }) + quick({ later: 3, due: 2 }) + hint('<kbd>/</kbd> 命令　<kbd>Ctrl</kbd> <kbd>I</kbd> 添加　<kbd>Esc</kbd> 关闭窗口')), { w: 'w-mini' }),
  spec('E2', '搜索', '结果在窗口里滚动；筛选行照常出现。', win(sbox({ text: '代码评审', caret: true }) + filters() + `<div class="out"><div class="results"><article class="result"><button class="result-title">用 Claude Code 做<b>代码评审</b>：团队约定的流程和提示词</button><div class="meta"><span class="tag">笔记</span><span class="tag">dev</span><span>自己写的</span><span class="sep">11 月 28 日</span></div><p class="snippet">提交前先让 Agent 过一遍：只看改动的文件，按“正确性 → 可读性 → 测试”三层给意见……</p></article><article class="result"><button class="result-title">google/eng-practices</button><div class="meta"><span class="tag">开源</span><span class="tag">dev</span><span>★ 20.4k</span></div></article></div></div>`), { w: 'w-mini' }),
  spec('E3', '添加', '按 Ctrl+I 进入添加模式，粘贴或输入；设置面板和首页一样。', win(sbox({ add: true, chips: ['待看'], text: 'https://simonwillison.net/2026/Nov/18/agents-in-production/' }) + setup({ kind: '网页', summary: '1 个链接 · simonwillison.net', fields: catField() + tagField() + noteField(), checks: privChk() + laterChk(true) })), { w: 'w-mini' }),
  spec('E4', '还没登录（暗色）', '小窗口用的是浏览器里网页的登录（会话 Cookie），和扩展的令牌无关；没登录时照常弹登录。', win(sbox({ text: '代码评审', caret: false }), { guest: true, over: `<div class="overlay" style="padding:16px"><form class="dialog login-card"><h3>登录</h3><p>输入这台设备的访问令牌。</p><input class="input lg mono is-focus" type="password" placeholder="kb_…" aria-label="访问令牌"><button class="btn primary lg block">登录</button></form></div>` }), { w: 'w-mini', theme: 'dark' }),
);

export default () => page({ file: 'extension.html', title: '浏览器扩展',
  intro: '扩展有四个界面：工具栏弹窗、右键菜单（结果靠角标和通知反馈）、设置页、保险箱页；0.4 再加一个快捷键调出的输入框小窗口。功能以 <code>docs/07-EXTENSION.md</code> 为准，这里定样子和文案。扩展的样式和网页用同一套变量（tokens.css），正文字号 14。',
  toc: [['popup', 'A 弹窗'], ['context', 'B 右键菜单和结果反馈'], ['options', 'C 设置页'], ['vault', 'D 保险箱页'], ['mini', 'E 输入框小窗口']],
  body: A + B + C + D + E });
