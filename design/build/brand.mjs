// pkbs 的标志：图形标（蓝底圆角方块里的 p）和字标（pkbs 四个单线字母）。
// 这里是唯一的出处：样稿内联用下面的函数；`node design/build/brand.mjs` 把它们写成文件，
// 并生成网页和扩展用的各种尺寸的 PNG（要 Node 的 Playwright）。规范见 design/SPEC.md 第 0 节。
import { writeFileSync, mkdirSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { createRequire } from 'node:module';

export const BRAND = { name: 'pkbs', full: 'pkbs · 个人知识库', domain: 'pkbs.ai', accent: '#3451d1', accentDark: '#8ea2ff', ink: '#1c1c1a', inkDark: '#ececE8' };

/* 图形标：32 格。字母 p = 一根竖线 + 一个圆环，环心的圆点是“输入框里的那一个点”：找和存都从这里开始。 */
const GLYPH = (stroke, sw = 3.2) => `<g fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="round"><path d="M10.5 9.5V26"/><circle cx="17" cy="14.5" r="6.5"/></g><circle cx="17" cy="14.5" r="2.1" fill="${stroke}"/>`;
export const markInner = (bg = BRAND.accent, fg = '#fff') => `<rect width="32" height="32" rx="8" fill="${bg}"/>${GLYPH(fg)}`;
export const mark = (size = 32, o = {}) => `<svg class="${o.cls || 'mark'}" width="${size}" height="${size}" viewBox="0 0 32 32" aria-hidden="true">${markInner(o.bg || 'var(--accent)', o.fg || 'var(--on-accent)')}</svg>`;
/* 铺满的版本（可遮罩图标）：没有圆角，字形缩到中间 62%，四周是安全区。 */
export const maskable = (bg = BRAND.accent) => `<rect width="32" height="32" fill="${bg}"/><g transform="translate(6.1 6.1) scale(.62)">${GLYPH('#fff')}</g>`;

/* 字标：x 高 16、上伸和下伸各 8、线宽 3.8、圆头。基线在 y=24。 */
const SW = 3.8, GAP = 5.2;
const LETTERS = [
  ['p', 18, 'M2 8V32M2 16a8 8 0 1 0 16 0a8 8 0 1 0-16 0'],
  ['k', 13, 'M2 0V24M2 17.5 11.5 8M5.6 14 12.5 24'],
  ['b', 18, 'M2 0V24M2 16a8 8 0 1 0 16 0a8 8 0 1 0-16 0'],
  ['s', 12, 'M11.6 11.2C10.4 9 8.6 8 6.6 8C3.8 8 2 9.6 2 11.8C2 17 12 14.6 12 20C12 22.4 9.900 24 7 24C4.6 24 2.6 22.8 1.6 20.6'.replace('9.900', '9.9')],
];
export const WORD_BOX = [0, -2, 80, 36];           // viewBox：宽 80，高 36
export function wordInner(first = BRAND.accent, rest = BRAND.ink) {
  let x = 0, out = '';
  for (const [ch, w, d] of LETTERS) { out += `<path transform="translate(${+x.toFixed(1)} 0)" d="${d}" stroke="${ch === 'p' ? first : rest}"/>`; x += w + GAP; }
  return `<g fill="none" stroke-width="${SW}" stroke-linecap="round" stroke-linejoin="round">${out}</g>`;
}
/* height 是整个字标的高（上伸到下伸）；x 高约是它的 44%。 */
export const wordmark = (height = 36, o = {}) => `<svg class="${o.cls || 'wordmark'}" height="${height}" width="${+(height * WORD_BOX[2] / WORD_BOX[3]).toFixed(1)}" viewBox="${WORD_BOX.join(' ')}" role="img" aria-label="pkbs">${wordInner(o.first || 'var(--accent)', o.rest || 'var(--text)')}</svg>`;

const svgFile = (box, inner) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}">${inner}</svg>\n`;

async function main() {
  const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
  const out = join(root, 'design', 'brand');
  mkdirSync(out, { recursive: true });
  const files = {
    'mark.svg': svgFile('0 0 32 32', markInner()),
    'mark-dark.svg': svgFile('0 0 32 32', markInner(BRAND.accentDark, '#10142b')),
    'mark-mono.svg': svgFile('0 0 32 32', GLYPH('#1c1c1a')),
    'mark-maskable.svg': svgFile('0 0 32 32', maskable()),
    'wordmark.svg': svgFile(WORD_BOX.join(' '), wordInner()),
    'wordmark-dark.svg': svgFile(WORD_BOX.join(' '), wordInner(BRAND.accentDark, BRAND.inkDark)),
    'wordmark-mono.svg': svgFile(WORD_BOX.join(' '), wordInner(BRAND.ink, BRAND.ink)),
    'lockup.svg': svgFile('0 0 138 40', `<g transform="translate(0 4)">${markInner()}</g><g transform="translate(44 4.6) scale(.86)">${wordInner(BRAND.ink, BRAND.ink)}</g>`),
  };
  for (const [name, text] of Object.entries(files)) writeFileSync(join(out, name), text);
  writeFileSync(join(root, 'kb', 'web', 'favicon.svg'), files['mark.svg']);
  const { chromium } = createRequire(import.meta.url)('playwright');   // 全局安装的也能找到
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const png = async (inner, size, dest) => {
    await page.setViewportSize({ width: size, height: size });
    await page.setContent(`<body style="margin:0;background:transparent"><svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 32 32" style="display:block">${inner}</svg></body>`);
    await page.screenshot({ path: dest, omitBackground: true });
  };
  for (const s of [16, 32, 48, 128]) await png(markInner(), s, join(root, 'extension', 'icons', s + '.png'));
  await png(markInner(), 192, join(root, 'kb', 'web', 'icon-192.png'));
  await png(markInner(), 512, join(root, 'kb', 'web', 'icon-512.png'));
  await png(maskable(), 512, join(root, 'kb', 'web', 'icon-maskable-512.png'));
  await png(maskable(), 180, join(root, 'kb', 'web', 'apple-touch-icon.png'));
  await browser.close();
  console.log('标志已生成：design/brand/、kb/web/、extension/icons/');
}
if (import.meta.url === pathToFileURL(process.argv[1] || '').href) await main();
