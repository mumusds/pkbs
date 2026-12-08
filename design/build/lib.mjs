import { mark, wordmark } from './brand.mjs';
// 样稿生成器的公共部分：图标、页面外壳、主页的组件片段。
// 用法见 build.mjs。输出是不带脚本依赖的静态 HTML。

const P = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  up: '<path d="m6 15 6-6 6 6"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  left: '<path d="m15 6-6 6 6 6"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4zM13.5 6.5l4 4"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  unlock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.6-1.7"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
  bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3A4 4 0 0 0 13 5.3l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.500s-1 6-3.5 8.500c-2.500-2.500-3.500-5.500-3.500-8.500s1-6 3.500-8.500z"/>',
  code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.500 5l-3 14"/>',
  file: '<path d="M7 3.500h7l4 4V20a.5.5 0 0 1-.5.5h-10.500a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5zM14 3.500V8h4M9.500 12.500h5M9.500 16h5"/>',
  memo: '<path d="M5 4.500h14v10l-5 5H5zM19 14.500h-5v5"/>',
  later: '<path d="M7 4h10v16l-5-3.500L7 20z"/>',
  import: '<path d="M12 4v10m0 0-4-4m4 4 4-4M5 16v3.500h14V16"/>',
  history: '<path d="M4.500 12a7.500 7.500 0 1 0 2.300-5.400M4 5v4h4M12 8v4l2.500 2"/>',
  trash: '<path d="M5 7h14M10 7V4.500h4V7M7 7l.8 12.500h8.400L17 7M10.500 10.500v6M13.500 10.500v6"/>',
  more: '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>',
  copy: '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6a1.500 1.500 0 0 0-1.500-1.500h-8A1.500 1.500 0 0 0 5 6v8.500A1.500 1.500 0 0 0 6.500 16H8"/>',
  ext: '<path d="M14 5h5v5M19 5l-8 8M11 6H6.500A1.500 1.500 0 0 0 5 7.500v10A1.500 1.500 0 0 0 6.500 19h10a1.500 1.500 0 0 0 1.500-1.500V13"/>',
  eye: '<path d="M2.500 12s3.500-6.500 9.500-6.500 9.500 6.500 9.500 6.500-3.500 6.500-9.500 6.500S2.500 12 2.500 12z"/><circle cx="12" cy="12" r="2.800"/>',
  tag: '<path d="M4 4.500h7l9 9-7 7-9-9zM8 8.500h.01"/>',
  sliders: '<path d="M5 7h8M18 7h1M5 12h2M11 12h8M5 17h6M16 17h3"/><circle cx="15.500" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="13.500" cy="17" r="2"/>',
  phone: '<rect x="7" y="3" width="10" height="18" rx="2"/><path d="M11 17.500h2"/>',
  keyboard: '<rect x="3" y="6.500" width="18" height="11" rx="2"/><path d="M7 10.500h.01M11 10.500h.01M15 10.500h.01M8 14h8"/>',
  sun: '<circle cx="12" cy="12" r="3.500"/><path d="M12 3.500v2M12 18.500v2M3.500 12h2M18.500 12h2M6 6l1.400 1.400M16.600 16.600 18 18M6 18l1.400-1.400M16.600 7.400 18 6"/>',
  moon: '<path d="M19 14.500A7.500 7.500 0 0 1 9.500 5a7.500 7.500 0 1 0 9.500 9.500z"/>',
  logout: '<path d="M10 5H6.500A1.500 1.500 0 0 0 5 6.500v11A1.500 1.500 0 0 0 6.500 19H10M14 8l4 4-4 4M18 12H9.500"/>',
  shield: '<path d="M12 3.500 5 6v5.500c0 4.200 2.900 7.400 7 9 4.100-1.600 7-4.800 7-9V6z"/>',
  alert: '<path d="M12 4 2.800 19.500h18.400zM12 10v4.500M12 17.200h.01"/>',
  info: '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5.500M12 7.800h.01"/>',
  okc: '<circle cx="12" cy="12" r="8.500"/><path d="M8 12.200l2.800 2.800 5.200-6"/>',
  badc: '<circle cx="12" cy="12" r="8.500"/><path d="M9 9l6 6M15 9l-6 6"/>',
  image: '<rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.500"/><path d="m5 17 4.500-4.500 3.500 3.500 2.500-2.500 4 4"/>',
  upload: '<path d="M12 15V5m0 0-4 4m4-4 4 4M5 16v3.500h14V16"/>',
  refresh: '<path d="M19 6v4.500h-4.500M5 18v-4.500h4.500M18.500 10.500A7 7 0 0 0 6.200 8.200M5.500 13.500a7 7 0 0 0 12.300 2.300"/>',
  merge: '<path d="M6 4v16M6 9a5 5 0 0 0 5 5h7M15 11l3 3-3 3"/>',
  home: '<path d="M4 11.500 12 4.500l8 7M6.500 10v9.500h11V10"/>',
  inbox: '<path d="M4 13.500 6.500 5h11l2.500 8.500V19H4zM4 13.500h4.500a3.500 3.500 0 0 0 7 0H20"/>',
  list: '<path d="M8.500 7h11M8.500 12h11M8.500 17h11M4.500 7h.01M4.500 12h.01M4.500 17h.01"/>',
  chart: '<path d="M5 19v-9M10 19V5M15 19v-6M20 19V8"/>',
  key: '<circle cx="8" cy="15.500" r="3.500"/><path d="M10.500 13 19 4.500M15.500 8l2.500 2.500"/>',
  server: '<rect x="4" y="5" width="16" height="6" rx="1.500"/><rect x="4" y="13" width="16" height="6" rx="1.500"/><path d="M7.500 8h.01M7.500 16h.01"/>',
  folder: '<path d="M4 7a1.500 1.500 0 0 1 1.500-1.500h4l2 2h7A1.500 1.500 0 0 1 20 9v8.500a1.500 1.500 0 0 1-1.500 1.500h-13A1.500 1.500 0 0 1 4 17.500z"/>',
  activity: '<path d="M3.500 12h4l2.500-6.500 4 13 2.500-6.500h4"/>',
  expand: '<path d="M9 4.500H4.500V9M15 4.500h4.500V9M9 19.500H4.500V15M15 19.500h4.500V15"/>',
  star: '<path d="M12 4l2.400 5 5.400.7-4 3.800 1 5.400-4.800-2.600-4.800 2.600 1-5.400-4-3.800 5.400-.7z"/>',
  enter: '<path d="M19 5v7a3 3 0 0 1-3 3H6m0 0 4-4m-4 4 4 4"/>',
  spark: '<path d="M11 4l1.700 4.800L17.500 10.500l-4.800 1.700L11 17l-1.700-4.800L4.500 10.500l4.800-1.700zM18.500 15l.7 1.800 1.800.7-1.800.7-.7 1.800-.7-1.800-1.800-.7 1.800-.7z"/>',
  select: '<path d="M5 5h3M5 19h3M6.500 5v14M11 8h8M11 12h8M11 16h5"/>',
  share: '<path d="M12 14V4m0 0-3.500 3.500M12 4l3.500 3.500M7 10.500H5.500v9h13v-9H17"/>',
  monitor: '<rect x="3.500" y="5" width="17" height="11.500" rx="1.500"/><path d="M9 20h6M12 16.500V20"/>',
  window: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 9h16"/>',
};
export const I = (name, cls = '') => {
  if (!P[name]) throw new Error('没有图标 ' + name);
  return `<svg class="i${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
};
const sprite = () => `<svg width="0" height="0" style="position:absolute" aria-hidden="true">${Object.entries(P).map(([k, v]) => `<symbol id="i-${k}" viewBox="0 0 24 24">${v.replace(/(\.\d)00\b/g, '$1')}</symbol>`).join('')}</svg>`;
export const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');

const TABS = [['index.html', '总览'], ['home.html', '主页'], ['mobile.html', '手机'], ['admin.html', '管理后台'], ['extension.html', '浏览器扩展']];
export function page({ file, title, intro, body, toc }) {
  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>${title} · pkbs 设计 0.5</title>
<link rel="stylesheet" href="tokens.css">
<link rel="stylesheet" href="components.css">
<link rel="stylesheet" href="ext.css">
<link rel="stylesheet" href="mock.css">
<script src="mock.js"></script>
</head>
<body class="mock">
${sprite()}
<header class="mock-top">
  <a class="brand" href="index.html">${mark(22)}pkbs<span>设计 0.5</span></a>
  ${TABS.map(([f, t]) => `<a class="tab${f === file ? ' on' : ''}" href="${f}">${t}</a>`).join('\n  ')}
  <span class="spacer"></span>
  <div class="seg sm" role="group" aria-label="样稿主题">
    <button type="button" data-set-theme="">跟随系统</button><button type="button" data-set-theme="light">亮色</button><button type="button" data-set-theme="dark">暗色</button>
  </div>
</header>
<main class="mock-body">
<div class="mock-intro">
  <h1>${title}</h1>
  <p>${intro}</p>
  ${toc ? `<nav class="toc" aria-label="本页分区">${toc.map(([id, t]) => `<a href="#${id}">${t}</a>`).join('')}</nav>` : ''}
</div>
${body}
</main>
</body>
</html>
`;
}
export const sec = (id, no, title, lead, ...specs) => `
<section class="sec" id="${id}">
  <h2><small>${no}</small>${title}</h2>
  ${lead ? `<p class="lead">${lead}</p>` : ''}
  <div class="specs">
${specs.join('\n')}
  </div>
</section>`;
/** 一个状态框。o: { w 宽度类, h 最小高度, theme 强制主题, cls, id } */
export const spec = (id, title, note, inner, o = {}) => `
    <figure class="spec">
      <figcaption><i>${id}</i><b>${title}</b>${note || ''}</figcaption>
      <div class="frame ${o.w || 'w-desk'}${o.cls ? ' ' + o.cls : ''}"${o.theme ? ` data-theme="${o.theme}"` : ''}${o.h ? ` style="min-height:${o.h}px;--fh:${o.h}px"` : ''}>
${inner}
      </div>
    </figure>`;

/* ---------------- 主页的组件片段（home 和 mobile 共用） ---------------- */
export const CMDS = [
  ['开源', 'ky github repo g', '只在收藏的项目里找', '收藏开源项目', 'code'],
  ['网页', 'wy web article w', '只在归档的网页里找', '抓全文、清洗、归档', 'globe'],
  ['网址', 'wz url link u', '只在收藏的网址里找', '只收藏链接本身，不抓全文', 'link'],
  ['笔记', 'bj note doc b', '只在笔记里找', '存成一篇笔记，里面的链接不抓取', 'file'],
  ['备忘', 'bw memo m', '只在备忘里找', '原样存一小段，不交给模型', 'memo'],
  ['提醒', 'tx remind t', '列出提醒', '存一条带时间的提醒，到点通知', 'bell'],
  ['待看', 'dk later d', '列出还没看的', '放进待看队列', 'later'],
  ['加密', 'jm enc secret j', '按标签找保险箱里的内容', '在这台设备上加密后存入保险箱', 'lock'],
  ['导入', 'dr import i', '只能在添加时用', '批量导入链接清单、文件夹、书签文件', 'import'],
  ['最近', 'zj recent z', '按时间列出最近的内容', '看看刚才存的怎么样了', 'history'],
  ['排行', 'ph top rank p', '开源项目按星标数排', '只能在查找时用', 'star'],
  ['回顾', 'hg review h', '这一周存了什么，哪些还没看', '只能在查找时用', 'spark'],
];
export const CATS = [['deploy', '部署与运维'], ['troubleshooting', '故障排查记录'], ['dev', '语言、框架、工具'], ['ai', '大模型、Agent、RAG'], ['reading', '文章与资料'], ['personal', '个人事务（仅本地）']];

export const avatar = (o = {}) => `<div class="acct"><button class="avatar" aria-label="账户：${o.name || '张的 MacBook'}" aria-haspopup="menu" aria-expanded="${o.menu ? 'true' : 'false'}">${o.letter || '张'}${o.dot ? '<i></i>' : ''}</button>${o.menu || ''}</div>`;
export const topbar = (o = {}) => `<header class="topbar"><span class="spacer"></span>${o.guest ? '<button class="btn sm">登录</button>' : avatar(o)}</header>`;

export function amenu(o = {}) {
  const scope = o.scope || '管理员';
  return `<div class="menu amenu" role="menu">
  <div class="who"><div><b>${o.name || '张的 MacBook'}</b><small>${scope}${o.priv === false ? '' : ' · 可读私密'}</small></div></div>
  ${o.pending ? `<a class="menu-item" role="menuitem" href="#">${I('inbox')}待处理<span class="end"><span class="count warn">${o.pending}</span></span></a>` : ''}
  ${o.vault ? `<button class="menu-item" role="menuitem">${I('unlock')}立即锁上保险箱<span class="end">${o.vault} 后自动锁</span></button>` : ''}
  ${o.pending || o.vault ? '<hr>' : ''}
  <div class="theme">${I('sun')}<span>外观</span><div class="seg sm" role="radiogroup" aria-label="外观"><button role="radio" aria-checked="${o.theme ? 'false' : 'true'}">跟随系统</button><button role="radio" aria-checked="false">浅色</button><button role="radio" aria-checked="${o.theme === 'dark' ? 'true' : 'false'}">深色</button></div></div>
  <button class="menu-item" role="menuitem">${I('phone')}手机使用</button>
  ${o.narrow ? '' : `<button class="menu-item" role="menuitem">${I('keyboard')}快捷键和命令<span class="end"><kbd>?</kbd></span></button>`}
  <hr>
  ${scope === '管理员' ? (o.narrow ? `<div class="menu-item" aria-disabled="true">${I('monitor')}管理功能请在电脑上使用</div>` : `<a class="menu-item" role="menuitem" href="#">${I('sliders')}${o.inAdmin ? '回到主页' : '进入管理'}</a>`) : ''}
  <button class="menu-item" role="menuitem">${I('logout')}退出登录</button>
</div>`;
}

/** 搜索框。o: { add, chips[], text, ph, cls, right: search|down|up, menu, caret, dis } */
export function sbox(o = {}) {
  const cls = ['sbox', o.add ? 'add' : '', o.cls || ''].filter(Boolean).join(' ');
  const ph = o.ph || (o.add ? '粘贴链接、写点什么，或拖入文件' : '搜索，或输入 / 使用命令');
  const right = o.right || (o.add ? 'down' : 'search');
  const rl = { search: '搜索', down: '展开输入框', up: '收起输入框' }[right];
  const chips = (o.chips || []).map(c => `<span class="cmdchip">/${c}<button aria-label="去掉 /${c}">${I('x', 's14')}</button></span>`).join('');
  const body = o.text != null && o.text !== ''
    ? `<div class="ta${o.caret === false ? '' : ' caret'}" role="textbox" aria-multiline="true">${o.text}</div>`
    : `<div class="ta ph" role="textbox">${o.caret ? '<span class="caret"></span>' : ''}${ph}</div>`;
  return `<div class="${cls}" role="search">
  <button class="ic plus" aria-pressed="${o.add ? 'true' : 'false'}" aria-label="${o.add ? '回到查找（Esc）' : '添加（Ctrl+I）'}"${o.dis ? ' disabled' : ''}>${I('plus')}</button>
  <div class="sfield">${chips}${body}</div>
  <button class="ic go" aria-label="${rl}">${I(right)}</button>
  ${o.menu || ''}
</div>`;
}

/** 命令菜单。o: { add, sel, filter(名字数组), typed, cats, off[] } */
export function slash(o = {}) {
  const list = CMDS.filter(c => !o.filter || o.filter.includes(c[0]));
  let n = -1;
  const opt = c => {
    n++;
    const off = (!o.add && c[0] === '导入') || (o.add && (c[0] === '排行' || c[0] === '回顾'));
    const name = o.typed && c[0].startsWith(o.typed) ? `<mark>${o.typed}</mark>${c[0].slice(o.typed.length)}` : c[0];
    return `<div class="opt${n === (o.sel || 0) && !off ? ' sel' : ''}${off ? ' off' : ''}" role="option" aria-selected="${n === (o.sel || 0)}"${off ? ' aria-disabled="true"' : ''}>${I(c[4])}<b>${name}</b><span>${o.add ? c[3] : c[2]}</span><code>${c[1].split(' ').map(a => '/' + a).slice(0, 2).join(' ')}</code></div>`;
  };
  const cats = o.cats === false ? '' : `<div class="menu-label">分类</div>${(o.catList || CATS.slice(0, 3)).map(c => `<div class="opt" role="option">${I('folder')}<b>${c[0]}</b><span>${o.add ? '存到这个分类' : '只在这个分类里找'} · ${c[1]}</span></div>`).join('')}`;
  return `<div class="menu slash" role="listbox" aria-label="命令">
  <div class="list">
  <div class="menu-label">快捷</div>
  ${list.map(opt).join('\n  ')}
  ${cats}
  </div>
  <div class="foot"><span><kbd>↑</kbd> <kbd>↓</kbd> 选择</span><span><kbd>Enter</kbd> 确认</span><span><kbd>Esc</kbd> 关闭</span></div>
</div>`;
}

export const quick = (o = {}) => `<div class="quick" role="group" aria-label="快捷入口">
  <button>${I('history', 's16')}最近</button><button>${I('code', 's16')}开源</button><button>${I('later', 's16')}待看${o.later ? `<em>${o.later}</em>` : ''}</button><button>${I('bell', 's16')}提醒${o.due ? `<em class="hot">${o.due}</em>` : (o.remind ? `<em>${o.remind}</em>` : '')}</button><button>${I('lock', 's16')}加密</button>
</div>`;

/** 结果。r: { title, kind, cat, bits[], badges[[cls,text]], note, snippet, hover, plain, reader, later } */
export function result(r) {
  const meta = [
    r.kind ? `<span class="tag">${r.kind}</span>` : '', r.cat ? `<span class="tag">${r.cat}</span>` : '',
    ...(r.badges || []).map(([c, t]) => `<span class="badge ${c}">${t}</span>`),
    ...(r.bits || []).map((b, i) => `<span${i ? ' class="sep"' : ''}>${b}</span>`),
    r.later ? `<button class="linkbtn sep">标为已读</button>` : '',
  ].join('');
  return `<article class="result${r.hover ? ' is-hover' : ''}">
  <button class="result-title" aria-expanded="${r.reader ? 'true' : 'false'}"${r.plain ? ' disabled' : ''}>${r.title}</button>
  <div class="meta">${meta}</div>
  ${r.note ? `<div class="note">备注：${r.note}</div>` : ''}
  ${r.snippet ? `<p class="snippet">${r.snippet}</p>` : ''}
  ${r.why ? `<p class="why-here">${r.why}</p>` : ''}
  ${r.noedit ? '' : `<div class="acts"><button class="ic" aria-label="编辑：${r.title.replace(/<[^>]+>/g, '')}" title="编辑">${I(r.touch ? 'more' : 'edit')}</button></div>`}
  ${r.reader || ''}
</article>`;
}
export const filters = (o = {}) => {
  const s = (label, opts, on) => `<select class="select sm pill${on ? ' on' : ''}" aria-label="${label}">${opts.map(x => `<option>${x}</option>`).join('')}</select>`;
  return `<div class="filters" role="group" aria-label="筛选">
  ${s('类型', [o.type || '全部类型', '网页', '开源', '笔记', '网址', '备忘'], !!o.type)}
  ${s('分类', [o.cat || '全部分类', ...CATS.map(c => c[0])], !!o.cat)}
  ${s('时间', [o.time || '时间不限', '最近 7 天', '最近 30 天', '最近一年'], !!o.time)}
  ${s('来源', [o.src || '全部来源', '自己写的', '外部资料'], !!o.src)}
  <label class="check" title="说不出确切的词、只能描述现象时用；较慢"><input type="checkbox"${o.deep ? ' checked' : ''}><span>语义检索</span></label>
  <label class="check"><input type="checkbox"${o.priv ? ' checked' : ''}><span>含私密</span></label>
  ${o.type || o.cat || o.time || o.src ? '<button class="linkbtn" style="margin-left:4px">清除筛选</button>' : ''}
</div>`;
};
export const sortSel = `<select class="select sm pill" aria-label="排序"><option>按相关度</option><option>新的在前</option></select>`;
export const field = (label, control, cls = '') => `<label class="field${cls ? ' ' + cls : ''}"><span>${label}</span>${control}</label>`;
export const sel = (opts, cls = '', attr = '') => `<select class="select${cls ? ' ' + cls : ''}"${attr}>${opts.map(x => `<option>${x}</option>`).join('')}</select>`;
export const inp = (v, ph = '', cls = '', attr = '') => `<input class="input${cls ? ' ' + cls : ''}" value="${v}" placeholder="${ph}"${attr}>`;
export const chk = (label, on, small, attr = '') => `<label class="check"><input type="checkbox"${on ? ' checked' : ''}${attr}><span>${label}${small ? `<small>${small}</small>` : ''}</span></label>`;

/** 添加模式的设置面板。o: { kind, summary, fields(html), checks(html), ok, okDis, banner, extra } */
export function setup(o) {
  const kinds = ['网页', '开源', '网址', '笔记', '备忘', '提醒', '加密', '文件'];
  return `<section class="setup" aria-label="添加设置">
  <div class="setup-head"><span class="lbl">识别为</span><select class="select sm pill on" aria-label="识别为">${[o.kind, ...kinds.filter(k => k !== o.kind)].map(k => `<option>${k}</option>`).join('')}</select><span>${o.summary || ''}</span></div>
  ${o.banner || ''}
  ${o.extra || ''}
  ${o.fields ? `<div class="setup-grid">${o.fields}</div>` : ''}
  <div class="setup-foot">${o.checks || ''}<span class="spacer"></span><button class="btn ghost">取消</button><button class="btn primary"${o.okDis ? ' disabled' : ''}>${o.ok || '添加'}</button></div>
</section>`;
}
export const catField = (v = '自动') => field('分类', sel([v, ...CATS.map(c => c[0] + (c[0] === 'personal' ? '（仅本地）' : ''))]));
export const tagField = (v = '') => field('标签', inp(v, '逗号分隔'));
export const noteField = (v = '') => field('备注', inp(v, '这是什么、为什么存它'), 'wide');
export const privChk = on => chk('私密（只交给本地模型）', on);
export const laterChk = on => chk('待看', on);

export const banner = (cls, icon, html, btn) => `<div class="banner ${cls}" role="${cls === 'bad' ? 'alert' : 'status'}">${I(icon)}<div class="body">${html}</div>${btn || ''}</div>`;
export const empty = (icon, title, text, btn) => `<div class="empty">${I(icon)}<b>${title}</b><p>${text}</p>${btn || ''}</div>`;
export const toast = (text, bad, action) => `<div class="toasts"><div class="toast${bad ? ' bad' : ''}" role="${bad ? 'alert' : 'status'}">${I(bad ? 'alert' : 'okc', 's16')}${text}${action ? `<button class="linkbtn">${action}</button>` : ''}</div></div>`;
export const dialog = (title, body, actions, cls = '') => `<div class="overlay"><div class="dialog${cls ? ' ' + cls : ''}" role="dialog" aria-modal="true" aria-label="${title}"><h3>${title}</h3>${body}<div class="actions">${actions}</div></div></div>`;

/** 提醒行。r: { text, when, due, recur, done } */
export const remind = r => `<div class="remind${r.due ? ' overdue' : ''}${r.done ? ' done' : ''}">
  <button class="tick" aria-label="${r.done ? '恢复' : '完成'}" title="${r.done ? '恢复' : '完成'}">${I('check', 's14')}</button>
  <div class="body"><div class="text">${r.text}</div><div class="meta">${r.due ? `<span class="due">已到期 · ${r.when}</span>` : `<span>${r.when}</span>`}${r.recur ? `<span class="tag">${r.recur}</span>` : ''}</div></div>
  ${r.done ? '' : `<div class="row"><select class="select sm pill" aria-label="推迟"><option>推迟…</option><option>1 小时后</option><option>晚上 8 点</option><option>明天 9 点</option><option>一周后</option></select><button class="ic sq" aria-label="删除" title="删除">${I('trash', 's16')}</button></div>`}
</div>`;
/** 保险箱行 */
export const vrow = (label, when, id, canView) => `<div class="remind vrow">
  <span class="lock">${I('lock', 's16')}</span>
  <div class="body"><div class="text">${label}</div><div class="meta"><span>${when}</span><span class="sep"><code>${id}</code></span></div></div>
  <div class="row">${canView ? '<button class="btn sm">查看</button>' : ''}<button class="btn sm ghost">改标签</button><button class="ic sq" aria-label="删除" title="删除">${I('trash', 's16')}</button></div>
</div>`;
/** 任务行 */
export const task = (state, cls, title, sub, why, whyBad, extra) => `<div class="task"><div class="state"><span class="badge ${cls}">${cls === 'info' ? '<span class="spinner" style="width:10px;height:10px;border-width:1.5px"></span>' : ''}${state}</span></div><div class="body"><div class="t">${title}</div>${sub ? `<div class="s">${sub}</div>` : ''}${why ? `<div class="why${whyBad ? ' bad' : ''}">${why}</div>` : ''}${extra || ''}</div></div>`;
export const held = () => `<div class="held">
  <div><b>这篇内容还没有发给任何模型。</b>里面有 2 处像是敏感信息：</div>
  <div class="found"><div><span class="tag">密钥</span><code>sk-proj-8fK2…Qm4T</code><span class="muted">第 41 行</span></div><div><span class="tag">手机号</span><code>138****6021</code><span class="muted">第 77 行</span></div></div>
  <div class="opts"><button class="btn sm primary" title="按私密处理，只交给本地模型；之后只有带私密权限的令牌能查到">不外发，仅本地处理</button><button class="btn sm" title="把上面列出的片段换成“[已打码]”，其余内容照常处理">打码后继续</button><button class="btn sm ghost" title="这些不是真的敏感信息（例如示例号码），原样处理">是误报，原样处理</button><button class="btn sm ghost danger">丢弃</button></div>
</div>`;
