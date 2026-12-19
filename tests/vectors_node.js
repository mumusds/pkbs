/* 测试用：在 Node 里加载网页的规则函数（kb/web/rules.js），用 tests/vectors/ 里的用例逐条比较。
   用法：KB_VECTORS_PENDING=T16,T17 node tests/vectors_node.js
   环境变量里是还没做完的任务：它们的用例失败算正常，意外通过（反例除外）算不一致。
   有不一致时逐条打印，退出码 1。 */
'use strict';
const fs = require('fs'), path = require('path');
const rules = require(path.join(__dirname, '..', 'kb', 'web', 'rules.js'));
const load = name => JSON.parse(fs.readFileSync(path.join(__dirname, 'vectors', name), 'utf8'));
const pending = new Set((process.env.KB_VECTORS_PENDING || '').split(',').map(s => s.trim()).filter(Boolean));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
/* node vectors_node.js hint：从标准输入读一个字符串数组，输出每条的 secretHint，给 Python 那边逐条对照 */
if (process.argv[2] === 'hint') {
  console.log(JSON.stringify(JSON.parse(fs.readFileSync(0, 'utf8')).map(t => rules.secretHint(t))));
  process.exit(0);
}
const bad = [];
let total = 0;
/* guard：不该命中的反例，规则还没做时本来就通过 */
function judge(group, ok, task, detail, guard) {
  total += 1;
  if (pending.has(task)) { if (ok && !guard) bad.push(`${group}：任务 ${task} 的用例已经通过，把它从没做完的任务里去掉：${detail}`); return; }
  if (!ok) bad.push(`${group}：${detail}`);
}

/* 命令表和命令匹配 */
const cmds = load('commands.json');
const table = cmds.table.filter(r => !pending.has(r.task));
const names = new Set(table.map(r => r.name));
judge('命令表', same(rules.CMDS.map(c => [c[0], c[1].split(' '), !!c[6]]), table.map(r => [r.name, r.aliases, !!r.find_only])), null,
  `rules.js 的命令表是 ${JSON.stringify(rules.CMDS.map(c => [c[0], c[1], !!c[6]]))}`);
for (const c of cmds.match) {
  const want = c.expect.filter(n => names.has(n));
  for (const addMode of [false, true]) {                       // 命中哪些和模式无关：不能用的置灰，不是拿掉
    const got = rules.matchCommands(c.token, addMode).map(r => r[0]);
    judge('命令匹配', same(got, want), null, `/${c.token}（${addMode ? '添加' : '查找'}）得到 ${JSON.stringify(got)}，应为 ${JSON.stringify(want)}`);
  }
}
for (const r of table) {
  const row = rules.CMDS.find(c => c[0] === r.name);
  if (!row) continue;
  judge('命令可用', !!rules.commandBlocked(row, true) === (!!r.find_only || r.name === '最近'), null, `${r.name} 在添加模式下可用不可用不对`);
  judge('命令可用', !!rules.commandBlocked(row, false) === (r.name === '导入'), null, `${r.name} 在查找模式下可用不可用不对`);
  for (const w of [r.name, ...r.aliases]) judge('命令查找', (rules.findCmd(w.toUpperCase()) || [])[0] === r.name, null, `findCmd(${w}) 不是 ${r.name}`);
}

/* 网址旁边的文字分标签 */
for (const c of load('link_tags.json').cases) {
  const got = rules.splitTags(c.input, undefined, c.exact);
  judge('分标签', same([got.tags, got.rest], [c.tags, c.rest]), c.task, `${JSON.stringify(c.input)} 得到 ${JSON.stringify(got)}，应为 ${JSON.stringify({ tags: c.tags, rest: c.rest })}`);
}

/* 两个标签是不是同一个（T44）：网页 rules.js 和扩展 lib.js 各一份 */
const KB = (() => { const box = { self: {} }; require('vm').runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'extension', 'lib.js'), 'utf8'), box); return box.self.KB; })();
const norm = load('tag_norm.json');
for (const c of norm.pairs) {
  for (const [who, f] of [['网页', rules.tagNorm], ['扩展', (t, ex) => KB.tagNorm(t, ex)]]) {
    if (who === '扩展' && c.ext_pending) continue;      // 扩展那份等 0.3.13 再跟上（0.3.12 在商店审核中，代码不动）
    const got = f(c.a, c.exact) === f(c.b, c.exact);
    judge('认标签', got === c.same, c.task, `${who}：${JSON.stringify(c.a)} 和 ${JSON.stringify(c.b)}${c.exact ? '（exact ' + JSON.stringify(c.exact) + '）' : ''} 算${got ? '' : '不'}是同一个，应为${c.same ? '' : '不'}是`);
  }
}
judge('认标签', same([...rules.TAG_EXACT].sort(), [...KB.TAG_EXACT].sort()), null, `内置的区分大小写表两份不同：${JSON.stringify(rules.TAG_EXACT)}、${JSON.stringify(KB.TAG_EXACT)}`);
for (const c of norm.ext_split) {
  const got = KB.splitTags(c.input, c.exact);
  judge('扩展标签栏', same(got, c.tags), c.task, `${JSON.stringify(c.input)} 得到 ${JSON.stringify(got)}，应为 ${JSON.stringify(c.tags)}`);
}

/* 查找时输入里的“#词”（T40） */
for (const c of load('find_tag.json').cases) {
  const got = rules.hashTag(c.input), typing = rules.hashTyping(c.input);
  judge('认标签', same([got.tag, got.rest], [c.tag, c.rest]), c.task, `${JSON.stringify(c.input)} 得到 ${JSON.stringify(got)}，应为 ${JSON.stringify({ tag: c.tag, rest: c.rest })}`);
  if ('kind' in c) judge('认标签', same([got.kind, got.names], [c.kind, c.names]), c.task, `${JSON.stringify(c.input)} 得到 ${JSON.stringify(got)}，应为 ${c.kind} ${JSON.stringify(c.names)}`);
  if ('tail' in c) judge('认标签', same(rules.hashTail(c.input), c.tail), c.task, `${JSON.stringify(c.input)} 的末尾是 ${JSON.stringify(rules.hashTail(c.input))}，应为 ${JSON.stringify(c.tail)}`);
  judge('正在打的标签', typing === c.typing, c.task, `${JSON.stringify(c.input)} 正在打的是 ${JSON.stringify(typing)}，应为 ${JSON.stringify(c.typing)}`);
}

/* srcset 里取哪一张（T69）：扩展的那个函数在 KB.capture 里面（它要整个送进页面，不能引用外面的东西），按标记取出来跑 */
{
  const src = fs.readFileSync(path.join(__dirname, '..', 'extension', 'lib.js'), 'utf8');
  const m = /\/\*KB_SRCSET_BEGIN\*\/([\s\S]*?)\/\*KB_SRCSET_END\*\//.exec(src);
  judge('srcset', !!m, null, 'extension/lib.js 里找不到 KB_SRCSET_BEGIN / KB_SRCSET_END 之间的函数');
  if (m) {
    const best = require('vm').runInNewContext('(' + m[1] + ')');
    for (const c of load('srcset.json').cases) {
      const got = best(c.srcset);
      judge('srcset', got === c.best, c.task, `${JSON.stringify(c.srcset)} 取到 ${JSON.stringify(got)}，应为 ${JSON.stringify(c.best)}`);
    }
  }
}

/* 短输入的“放进保险箱”提示：整组属于 T17 */
for (const c of load('sensitive.json').hint) {
  const got = rules.secretHint(c.input);
  judge('保险箱提示', got === c.hint, c.task || 'T17', `${JSON.stringify(c.input)} 提示 ${JSON.stringify(got)}，应为 ${JSON.stringify(c.hint)}`, c.hint === null);
}

for (const line of bad) console.log('不一致 ' + line);
console.log(`共 ${total} 条，不一致 ${bad.length} 条`);
process.exit(bad.length ? 1 : 0);
