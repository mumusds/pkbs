/* 规则函数：命令表和命令匹配、网址旁边的文字分标签、短输入的“放进保险箱”提示。
   这里只有纯函数：不碰页面、不发请求，所以浏览器（先于 app.js 加载）和 Node（tests/vectors_node.js）都能用。
   行为以 tests/vectors/ 里的用例为准；改规则先改用例。 */
'use strict';

/* 命令：[名字, 别名, 查找时的说明, 添加时的说明, 查找时的类型, 是否已经可用, 只能在查找时用]
   名字和别名的唯一来源是 tests/vectors/commands.json 的 table（tests/test_frontend_static.py 逐项核对）。 */
const CMDS = [
  ['开源', 'ky github repo g', '只在收藏的项目里找', '收藏开源项目', 'repo', true, false],
  ['网页', 'wy web article w', '只在归档的网页里找', '抓全文、清洗、归档', 'web', true, false],
  ['网址', 'wz url link u', '只在收藏的网址里找', '只收藏链接本身，不抓全文', 'link', true, false],
  ['笔记', 'bj note doc b', '只在笔记里找', '存成一篇笔记，里面的链接不抓取', 'md', true, false],
  ['备忘', 'bw memo m', '只在备忘里找', '原样存一小段，不交给模型', 'memo', true, false],
  ['提醒', 'tx remind t', '列出提醒', '存一条带时间的提醒，到点通知', '', true, false],
  ['待看', 'dk later d', '列出还没看的', '放进待看队列', '', true, false],
  ['加密', 'jm enc secret j', '按名称找保险箱里的内容', '在这台设备上加密后存入保险箱', '', true, false],
  ['导入', 'dr import i', '只能在添加时用', '批量导入链接清单、文件夹、书签文件', '', true, false],
  ['最近', 'zj recent z', '按时间列出最近的内容', '看看刚才存的怎么样了', '', true, false],
  ['排行', 'ph top rank p', '收藏的开源项目按星标数排', '只能在查找时用', '', true, true],
  ['回顾', 'hg review h', '这一周存了什么，哪些还没看', '只能在查找时用', '', true, true],
];
/* 只能在添加时用的命令。只能在查找时用的：最近，加上第 7 项为真的 */
const ADD_ONLY = ['导入'];
const FIND_ONLY = ['最近'];

/* “/” 后面的词命中哪些命令：名字或任何一个别名以它开头；不分大小写；按表的顺序。空词列出全部。
   当前模式下不能用的命令也在结果里（菜单把它们置灰），原因用 commandBlocked 问。 */
function matchCommands(token, addMode) {
  const k = String(token || '').toLowerCase();
  return CMDS.filter(c => !k || c[0].startsWith(k) || c[1].split(' ').some(a => a.startsWith(k)));
}
/* 这条命令在当前模式下为什么不能用；能用时是空字符串 */
function commandBlocked(c, addMode) {
  if (!addMode && ADD_ONLY.includes(c[0])) return '只能在添加时用：先点左边的加号';
  if (addMode && (c[6] || FIND_ONLY.includes(c[0]))) return '只能在查找时用';
  return '';
}
/* 星标数：不到 1000 原样，否则一位小数加 k（整数时去掉 .0）；没有是空字符串 */
function fmtStars(n) {
  if (n === null || n === undefined || n === '') return '';
  n = Number(n);
  return n < 1000 ? String(n) : (n / 1000).toFixed(1).replace(/\.0$/, '') + 'k';
}
/* 整个词正好是某条命令的名字或别名 */
function findCmd(word) { const w = String(word || '').toLowerCase(); return CMDS.find(c => c[0] === w || c[1].split(' ').includes(w)); }

/* 从网址前后的文字里认标签，和 kb/quick.py 的 split_tags 是同一套规则（docs/04-PIPELINE.md 7.3，用例 tests/vectors/link_tags.json）：
   “#词”总是标签（纯数字的除外）；剩下的只是几个短词（空格、逗号、顿号隔开，没有句子标点）时整段当标签，像一句话的原样留下。 */
const TAG_HASH = /(^|\s)[#＃]([\p{L}\p{N}_.+\-]{1,24})(?=\s|$)/gu;
const TAG_SENTENCE = /[。！？!?；;：:（）()"“”‘’…~～=/\\[\]【】<>《》]/;
const TAG_FUNCTION = /[的了是很得着吗吧呢啊就都也要会看读用讲写去来这那我你他它]/;
const TAG_WORDS_MAX = 5;
/* 一个词像不像标签：纯数字和带 # 的不算；中文 2 到 6 个字、不带虚词和常见动词；其余不超过 20 个字符 */
function tagWord(w) {
  if (!w || /^\d+$/.test(w) || /^[#＃]/.test(w)) return false;
  if (/[一-鿿]/.test(w)) { const n = [...w].length; return n >= 2 && n <= 6 && !TAG_FUNCTION.test(w); }
  return w.length <= 20;
}
/* 两个标签是不是同一个（T44）：和 kb/tags.py 的 clean、norm_key 同一套规则，用例 tests/vectors/tag_norm.json。
   不分大小写、空白和 - _ . / · ' " 括号；区分大小写的写法（exact，来自 /v1/me 的 case_sensitive_tags，
   不给时用内置的那几个）原样比，键带括号，和普通写法撞不上。 */
const TAG_EXACT = ['LoRA', 'LoRa', 'PaLM', 'ReAct'];
function tagClean(t) {
  return String(t == null ? '' : t).normalize('NFKC').replace(/\s+/g, ' ').trim()
    .replace(/^#+/, '').trim().replace(/^["'“”‘’《》「」『』]+|["'“”‘’《》「」『』]+$/g, '').trim();
}
function tagNorm(t, exact) {
  const c = tagClean(t);
  if (c && (exact || TAG_EXACT).some(e => tagClean(e) === c)) return '(' + c.replace(/\s+/g, '') + ')';
  /* 数字之间的点是版本号的一部分（Java 1.8 不是 Java 18），和 kb.tags._norm_key 一样留着（T99）。不用向后看：老 Safari 不认 */
  return String(t == null ? '' : t).normalize('NFKC').toLowerCase().replace(/\s+/g, '').replace(/(\d)\.(?=\d)/g, '$1\uffff')
    .replace(/[-_./·・'’"()（）]/g, '').replace(/\uffff/g, '.');
}
function splitTags(text, loose, exact) {
  let tags = [];
  let rest = String(text || '').replace(TAG_HASH, (m, sp, w) => { if (/^\d+$/.test(w)) return m; tags.push(w); return ' '; });
  rest = rest.replace(/\s+/g, ' ').replace(/^[\s\-—|]+|[\s\-—|]+$/g, '');
  if (loose !== false && rest && !TAG_SENTENCE.test(rest) && !/\.$/.test(rest)) {   // 句末的 . 也算一句话（T55）
    const words = rest.split(/[\s,，、]+/).filter(Boolean);
    if (words.length && words.length <= TAG_WORDS_MAX && words.every(tagWord)) { tags = tags.concat(words); rest = ''; }
  }
  const seen = new Set();
  tags = tags.filter(t => { const k = tagNorm(t, exact); return !seen.has(k) && seen.add(k); }).slice(0, 10);
  return { tags, rest };
}

/* 查找时输入里的“#词”：按这个标签找（docs/10 的 T40，用例 tests/vectors/find_tag.json）。
   “#”要在开头或空白后面（“C#”不算），词里没有空白、“#”和逗号顿号分号，最长 40 个字符；纯数字的不算（“#123”）。
   只取第一个；返回 {tag, rest, kind, names}，rest 是去掉它之后的输入，空白并成一个。没有时 tag 是空字符串、rest 原样。
   T64 起多两种写法：“#a|b”是带其中任何一个（kind 是 any），“-#a”是不带（kind 是 not，“-#a|b”是两个都不带）；
   普通的 kind 是 all。names 是里面的标签（每个最长 40 个字符，最多 5 个），tag 是它们用“|”连起来。 */
const FIND_TAG = /(^|[\s,，、;；])([-－]?)[#＃]([^\s#＃,，、;；]{1,204})(?=[\s,，、;；]|$)/gu;
const FIND_TAG_OR = /[|｜]/;
function hashTag(text) {
  text = String(text || '');
  FIND_TAG.lastIndex = 0;
  for (let m; (m = FIND_TAG.exec(text));) {
    const parts = m[3].split(FIND_TAG_OR).filter(Boolean);
    if (parts.some(w => w.length > 40) || parts.length > 5) continue;
    const names = parts.filter(w => !/^\d+$/.test(w));
    if (!names.length) continue;
    const rest = (text.slice(0, m.index) + m[1] + text.slice(m.index + m[0].length)).replace(/\s+/g, ' ').replace(/^[\s,，、;；]+|[\s,，、;；]+$/g, '');
    return { tag: names.join('|'), rest, kind: m[2] ? 'not' : names.length > 1 ? 'any' : 'all', names };
  }
  return { tag: '', rest: text, kind: '', names: [] };
}
/* 输入框末尾正在打的“#词”（标签菜单用）：返回打了的那几个字（可以是空串，只打了“#”），不是时返回 null。
   “#a|b”里正在打的是最后一段；前面带“-”的一样 */
function hashTyping(text) {
  const m = /(^|[\s,，、;；])[-－]?[#＃]([^\s#＃,，、;；]{0,204})$/u.exec(String(text || ''));
  if (!m) return null;
  const last = m[2].split(FIND_TAG_OR).pop();
  return last.length > 40 ? null : last;
}
/* 输入框末尾那个“#词”拆开看（选了菜单里的一项时用）：{not, before}，before 是“|”前面已经打好的那几个；不是时返回 null */
function hashTail(text) {
  const m = /(^|[\s,，、;；])([-－]?)[#＃]([^\s#＃,，、;；]{0,204})\s?$/u.exec(String(text || ''));
  if (!m) return null;
  return { not: !!m[2], before: m[3].split(FIND_TAG_OR).slice(0, -1).filter(Boolean) };
}

/* 短输入像不像一条该放进保险箱的东西（docs/04-PIPELINE.md 10.3，用例 tests/vectors/sensitive.json 的 hint）。
   返回类型名（private_key、api_key、conn_string、credential、password）或 null。
   和 kb/sensitive.py 的 hint() 是同一套规则；这里只读传进来的字，不发请求。
   正则不用“向后看”（老一些的 Safari 不认），需要看前一个字的地方用开头的一个分组代替。 */
const HINT_MAX_LINES = 5, HINT_MAX_CHARS = 300;
const SEC_PLACEHOLDER = /your|xxx|\*\*\*|example|sample|changeme|placeholder|\$\{|\$\(|^\$|%[a-z_]+%|\{\{|<|…|\.\.\.|^(none|null|true|false|undefined|password|passwd|secret|token)$|你的|我的|此处|这里/i;
const SEC_PLACEHOLDER_WORD = /^(pass|pwd|passwd|password|secret|token|密码|口令)$/i;
const SEC_PRIVATE_KEY = /()-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY(?: BLOCK)?-----/g;
const SEC_API_KEY = /(^|[^A-Za-z0-9_\-])(?:sk-[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{35}|xox[baprs]-[A-Za-z0-9\-]{10,}|kb_[A-Za-z0-9_\-]{40,}|eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})(?![A-Za-z0-9_\-])/g;
const SEC_PASSWORD = /()(?:pass(?:word|wd)?|pwd|secret(?:[_\-]?key)?|private[_\-]?key|encryption[_\-]?key|token|api[_\-]?key|access[_\-]?key|密码|口令|密钥)["']?\s*[:=：]\s*["']?([^\s"'`,;，；<>]{8,80})/gi;
const SEC_CONN = /(^|[^A-Za-z0-9+.\-])[A-Za-z][A-Za-z0-9+.\-]{1,19}:\/\/[^\s:@/]*:([^\s@/]{3,80})@(?!sha\d+:)[^\s/@:?#]+/g;
const SEC_CRED = /()(?:账号|帐号|用户名|登录名|用户|(?:^|[^A-Za-z])(?:username|user|login|account)(?![A-Za-z]))(?:[ \t]*[:：=][ \t]*|[ \t]+)([^\s'"`]{1,64}?)[ \t]*[,，;；、/|&＆]?[ \t]*\n?[ \t]*(?:密码|口令|(?:password|passwd|pass|pwd)(?![A-Za-z]))([ \t]*[:：=][ \t]*|[ \t]+)([^\s'"`]{4,64}?)(?=$|[\s,，;；。、（）()'"`&＆])/gim;
const SEC_KEYWORD = /^(?:账号|帐号|用户名|登录名|用户|username|user|login|account|密码|口令|password|passwd|pass|pwd)[:：=]?$/i;
const SEC_IPV4 = /(^|[^\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])/;
const SEC_URL = /https?:\/\/\S+/i;
const SEC_COMMON_USER = /(^|[^A-Za-z0-9_\-./@])(?:root|admin|administrator|ubuntu|postgres|mysql|sa)[ \t]+(\S{6,64})(?=\s|$)/gi;
const secPlaceholder = v => SEC_PLACEHOLDER.test(v) || SEC_PLACEHOLDER_WORD.test(v);
function secLooksSecret(v) {
  if (SEC_PLACEHOLDER.test(v) || v.includes('/') || v.includes('\\')) return false;
  return /\d/.test(v) && /\p{L}/u.test(v) && new Set(v).size >= 5;
}
/* 这条规则在文字里第一处算数的命中从哪里开始；没有是 -1 */
function secFirst(re, text, ok, at) {
  re.lastIndex = 0;
  for (let m; (m = re.exec(text));) {
    if (!ok || ok(m)) return at ? at(m) : m.index + m[1].length;
    if (m[0] === '') re.lastIndex += 1;
  }
  return -1;
}
function secretHint(text) {
  text = String(text || '').trim();
  if (!text || text.length > HINT_MAX_CHARS || text.split('\n').length > HINT_MAX_LINES) return null;
  const credOk = m => {
    const user = m[2], sep = m[3], pw = m[4];
    if (SEC_KEYWORD.test(user) || SEC_KEYWORD.test(pw) || secPlaceholder(pw) || /[一-鿿]/.test(pw)) return false;
    return !!sep.trim() || !/^\p{L}+$/u.test(pw);
  };
  /* 顺序就是位置相同时谁优先；位置不同时取最靠前的，和服务器“按位置排序取第一处”一致 */
  const hits = [
    ['private_key', secFirst(SEC_PRIVATE_KEY, text)],
    ['api_key', secFirst(SEC_API_KEY, text)],
    ['password', secFirst(SEC_PASSWORD, text, m => secLooksSecret(m[2]), m => m.index + m[0].length - m[2].length)],   // 位置按值算，不按“密码：”算
    ['conn_string', secFirst(SEC_CONN, text, m => !secPlaceholder(m[2]))],
    ['credential', secFirst(SEC_CRED, text, credOk)],
  ].filter(x => x[1] >= 0).sort((a, b) => a[1] - b[1]);
  if (hits.length) return hits[0][0];
  if (SEC_IPV4.test(text) || SEC_URL.test(text)) {
    SEC_COMMON_USER.lastIndex = 0;
    for (let m; (m = SEC_COMMON_USER.exec(text));) {
      const w = m[2];
      if (/^\d+$/.test(w) || (/[A-Za-z]/.test(w) && /\d/.test(w))) return 'credential';
    }
  }
  return null;
}

if (typeof module !== 'undefined' && module.exports) module.exports = { CMDS, matchCommands, commandBlocked, findCmd, fmtStars, splitTags, tagWord, tagNorm, TAG_EXACT, secretHint, hashTag, hashTyping, hashTail };
