// 设计规范的自动检查：node design/build/lint.mjs
// 1. 样式里的字号、字重、圆角、行高、动效时长只能用 tokens.css 里的变量（或下面白名单里说明了原因的值）。
// 2. tokens.css 里成对使用的前景色和底色，对比度不低于规定值（正文 4.5，控件的边 3.0），亮暗两套都查。
// 有问题时退出码是 1。
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const read = f => readFileSync(join(root, f), 'utf8');
const problems = [];

/* ---------- 1. 只用变量 ---------- */
const RULES = [
  [/font-size:\s*([^;}"']+)/g, v => /^var\(--fs-|^inherit$|^0$|^\.\d+em$|^1em$/.test(v), '字号要用 --fs-*'],
  [/font-weight:\s*([^;}"']+)/g, v => /^var\(--fw-|^inherit$/.test(v), '字重要用 --fw-*'],
  [/border-radius:\s*([^;}"']+)/g, v => /^calc\(var\(--radius-\w+\) [-+] \d+px\)$/.test(v) || v.split(/\s+/).every(x => /^var\(--radius|^0$|^50%$|^inherit$|^2px$/.test(x)), '圆角要用 --radius-*（2px 只给进度条、滚动条这类细条）'],
  [/transition:\s*([^;}"']+)/g, v => !/\d(ms|s)\b/.test(v.replace(/var\([^)]*\)/g, '')), '动效时长要用 --dur-*'],
];
const sources = ['components.css', 'ext.css', 'web.css', ...readdirSync(join(root, 'build')).filter(f => /\.mjs$/.test(f) && !/^(lint|shots|brand)\.mjs$/.test(f)).map(f => 'build/' + f)];
for (const f of ['tokens.css', ...sources]) {
  const lines = read(f).split('\n');
  const from = f === 'tokens.css' ? lines.findIndex(l => l.includes('---------- 3. 基础')) : 0;      // tokens.css 前两节是变量的定义
  lines.forEach((line, n) => {
    if (n < from) return;
    for (const [re, ok, why] of RULES) for (const m of line.matchAll(re)) { const v = m[1].trim().replace(/\s*!important$/, ''); if (!ok(v)) problems.push(`${f}:${n + 1}  ${m[0].trim()}  ← ${why}`); }
  });
}

/* ---------- 2. 对比度 ---------- */
const css = read('tokens.css');
const block = sel => { const i = css.indexOf(sel); const j = css.indexOf('}', i); return css.slice(i, j); };
const vars = text => Object.fromEntries([...text.matchAll(/(--[\w-]+):\s*(#[0-9a-fA-F]{6})\b/g)].map(m => [m[1], m[2]]));
const themes = { light: vars(block(':root, [data-theme=light]')), dark: vars(block('[data-theme=dark] {')) };
const lum = hex => { const c = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]; };
export const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
const PAIRS = [
  ['--text', '--bg', 4.5], ['--text', '--surface', 4.5], ['--text', '--surface-2', 4.5],
  ['--muted', '--bg', 4.5], ['--muted', '--surface', 4.5], ['--muted', '--surface-2', 4.5],
  ['--faint', '--surface', 4.5], ['--faint', '--bg', 4.5],
  ['--accent', '--surface', 4.5], ['--accent', '--bg', 4.5], ['--on-accent', '--accent', 4.5], ['--accent', '--accent-soft', 4.5],
  ['--ok', '--ok-soft', 4.5], ['--warn', '--warn-soft', 4.5], ['--bad', '--bad-soft', 4.5], ['--private', '--private-soft', 4.5],
  ['--ok', '--surface', 4.5], ['--warn', '--surface', 4.5], ['--bad', '--surface', 4.5], ['--on-bad', '--bad', 4.5],
  ['--text', '--ok-soft', 4.5], ['--text', '--warn-soft', 4.5], ['--text', '--bad-soft', 4.5], ['--muted', '--warn-soft', 4.5], ['--muted', '--ok-soft', 4.5], ['--muted', '--bad-soft', 4.5],
  ['--toast-text', '--toast-bg', 4.5], ['--border-control', '--surface', 3], ['--border-control', '--bg', 3],
];
const table = [];
for (const [name, t] of Object.entries(themes)) for (const [fg, bg, min] of PAIRS) {
  if (!t[fg] || !t[bg]) { problems.push(`tokens.css  ${name} 主题缺 ${fg} 或 ${bg}`); continue; }
  const c = contrast(t[fg], t[bg]);
  table.push([name, fg, bg, c.toFixed(2), min]);
  if (c < min) problems.push(`tokens.css  ${name}：${fg} 在 ${bg} 上是 ${c.toFixed(2)}:1，低于 ${min}:1`);
}
if (process.argv.includes('--table')) for (const r of table) console.log(r.join('\t'));
if (problems.length) { console.log(problems.join('\n')); console.log(`\n${problems.length} 处不合规范`); process.exit(1); }
console.log(`规范检查通过：${sources.length} 个文件，${table.length} 组对比度`);
