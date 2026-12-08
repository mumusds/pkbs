// 生成 design/ 下的样稿页面：node design/build/build.mjs
import { writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
const here = dirname(fileURLToPath(import.meta.url));
const only = process.argv.slice(2);
for (const name of ['home', 'mobile', 'admin', 'extension', 'index']) {
  if (only.length && !only.includes(name)) continue;
  if (!existsSync(join(here, name + '.mjs'))) continue;
  const mod = await import('./' + name + '.mjs');
  const out = mod.default();
  for (const [file, html] of Object.entries(typeof out === 'string' ? { [name + '.html']: out } : out)) {
    writeFileSync(join(here, '..', file), html);
    console.log(file, (html.length / 1024).toFixed(1) + ' KB');
  }
}
