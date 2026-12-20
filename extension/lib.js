/* 弹窗、设置页和后台脚本共用。令牌只存在浏览器的扩展存储里，只发给你填的中心机地址。 */
'use strict';

const KB = {
  async config() {
    const c = await chrome.storage.local.get(['url', 'token', 'describe', 'mode']);
    return { url: (c.url || '').replace(/\/+$/, ''), token: c.token || '', describe: c.describe !== false, mode: c.mode === 'link' ? 'link' : 'article' };
  },
  /* 重复提交的键：POST /v1/add 和 /v1/vault/items 带上它，同一个键重发时中心机不会做两遍。
     idem 不给就每次请求生成一个；要“失败后再点沿用”或自动重试的调用方自己生成（KB.newKey）再传进来。 */
  IDEM_PATHS: ['/v1/add', '/v1/vault/items'],
  newKey() { return crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 14); },
  async api(method, path, body, cfg, idem) {
    cfg = cfg || await KB.config();
    if (!cfg.url || !cfg.token) throw Object.assign(new Error('还没有设置中心机地址和令牌'), { setup: true });
    let r;
    const headers = { 'Authorization': 'Bearer ' + cfg.token, 'Content-Type': 'application/json' };
    if (method === 'POST' && KB.IDEM_PATHS.includes(path)) headers['Idempotency-Key'] = idem || KB.newKey();
    try {
      r = await fetch(cfg.url + path, { method, headers,
        body: body === undefined ? undefined : JSON.stringify(body), credentials: 'omit', cache: 'no-store' });
    } catch (e) { throw Object.assign(new Error('连不上中心机 ' + cfg.url), { network: true }); }
    let data = null;
    try { data = await r.json(); } catch (e) { /* 空响应，或者不是 JSON */ }
    if (!r.ok) throw Object.assign(new Error((data && data.error) || `请求失败（${r.status}）`), { status: r.status });
    /* 200 却不是 JSON 对象（0.3.13）：地址填成了别的网站、或前面的代理回了自己的页面。以前当成空对象，设置页显示“已连接，设备名 undefined” */
    if (r.status !== 204 && (data === null || typeof data !== 'object')) throw Object.assign(new Error('这个地址回来的不是知识库的内容，看看中心机地址对不对：' + cfg.url), { network: true });
    return data || {};
  },
  /* 在页面里运行：取出渲染后的页面内容。这个函数会被序列化后注入页面，不能引用外部变量。
     代码块在这里就按浏览器实际显示的样子取成纯文本（规格：docs/04-PIPELINE.md 3.11），服务器不用再猜。
     RULES 是 kb/codeblocks.py 里规则的副本，由 scripts/sync_templates.py 重写，不要手改。 */
  PARTIAL: '有的代码只取到屏幕上显示的那几十行。刷新页面后再存，或把网址粘贴到知识库网页里。',
  capture: async function () {
    const RULES = /*KB_CODE_RULES_BEGIN*/{"decor": "(?:^|[-_])(?:gutter|line-?numbers?|ln-numbers?|ln-n|linenos?|lineno|numbering|line-index|copy|toolbar|code-lang|lang-label)(?:[-_]|$)", "decor_attrs": ["aria-live"], "decor_tags": ["button", "clipboard-copy", "svg", "textarea"], "known_langs": ["apache", "asm", "assembly", "auto", "awk", "bash", "bat", "batch", "batchfile", "bsh", "c", "c#", "c++", "cc", "cfg", "cjs", "clojure", "cmd", "code", "console", "cpp", "cs", "csharp", "css", "csv", "cxx", "dart", "default", "diff", "docker", "dockerfile", "dos", "ecmascript", "elixir", "erl", "erlang", "ex", "exs", "f#", "fs", "fsharp", "go", "golang", "graphql", "groovy", "haskell", "hpp", "hs", "htm", "html", "html-basic", "html-php", "html5", "http", "ini", "java", "javascript", "jl", "js", "json", "json5", "jsonc", "jsx", "julia", "kotlin", "ksh", "kt", "kts", "latex", "less", "lisp", "lua", "make", "makefile", "markdown", "matlab", "md", "mdown", "mermaid", "mjs", "mk", "mysql", "nasm", "nginx", "nginxconf", "nim", "no-highlight", "node", "nodejs", "nohighlight", "none", "null", "obj-c", "objc", "objective-c", "objectivec", "ocaml", "perl", "pgsql", "php", "pl", "plain", "plaintext", "plantuml", "plsql", "postgres", "postgresql", "powershell", "properties", "proto", "protobuf", "ps", "ps1", "pwsh", "py", "py3", "python", "python2", "python3", "r", "rb", "regex", "rs", "ruby", "rust", "sass", "scala", "scheme", "scss", "sed", "sh", "shell", "shell-session", "shellscript", "shellsession", "solidity", "sql", "sqlite", "svelte", "swift", "terminal", "tex", "text", "toml", "ts", "tsql", "tsx", "txt", "typescript", "undefined", "vb", "vbnet", "vim", "vue", "wasm", "x86asm", "xhtml", "xml", "yaml", "yml", "zig", "zsh"], "lang_aliases": {"assembly": "asm", "auto": "", "bat": "batch", "batchfile": "batch", "bsh": "bash", "c#": "csharp", "c++": "cpp", "cc": "cpp", "cfg": "ini", "cjs": "javascript", "cmd": "batch", "code": "", "cs": "csharp", "cxx": "cpp", "default": "", "docker": "dockerfile", "dos": "batch", "ecmascript": "javascript", "erl": "erlang", "ex": "elixir", "exs": "elixir", "f#": "fsharp", "fs": "fsharp", "golang": "go", "hpp": "cpp", "hs": "haskell", "htm": "html", "html-basic": "html", "html-php": "php", "html5": "html", "jl": "julia", "js": "javascript", "ksh": "bash", "kt": "kotlin", "kts": "kotlin", "make": "makefile", "md": "markdown", "mdown": "markdown", "mjs": "javascript", "mk": "makefile", "mysql": "sql", "nasm": "asm", "nginxconf": "nginx", "no-highlight": "", "node": "javascript", "nodejs": "javascript", "nohighlight": "", "none": "", "null": "", "obj-c": "objectivec", "objc": "objectivec", "objective-c": "objectivec", "pgsql": "sql", "pl": "perl", "plain": "", "plaintext": "", "plsql": "sql", "postgres": "sql", "postgresql": "sql", "properties": "ini", "proto": "protobuf", "ps": "powershell", "ps1": "powershell", "pwsh": "powershell", "py": "python", "py3": "python", "python2": "python", "python3": "python", "rb": "ruby", "rs": "rust", "sh": "bash", "shell": "bash", "shell-session": "console", "shellscript": "bash", "shellsession": "console", "sqlite": "sql", "terminal": "console", "tex": "latex", "text": "", "ts": "typescript", "tsql": "sql", "txt": "", "undefined": "", "vb": "vbnet", "x86asm": "asm", "xhtml": "html", "yml": "yaml", "zsh": "bash"}, "line_tags": ["div", "li", "p", "tr"], "lineno_tables": "table.highlighttable, table.rouge-table, table.lntable, table.hljs-ln, div.highlight table, figure.highlight table, div.highlighter-rouge table", "max_blocks": 2000, "no_promote": ["article", "blockquote", "body", "html", "li", "main", "td", "th"], "sites": [{"containers": ["section.code-snippet__fix", "pre[data-lang]", "pre.code-snippet__js"], "decorations": ["ul.code-snippet__line-index"], "handler": "", "hosts": ["mp.weixin.qq.com"], "lang_ignore": "^code-snippet", "lines": [], "scope": "#js_content"}, {"containers": ["pre[name=\"code\"]"], "decorations": ["ul.pre-numbering", ".hljs-button", ".hide-preCode-box", ".code-edition", ".opt-box", ".signin"], "handler": "", "hosts": ["blog.csdn.net"], "lang_ignore": "", "lines": [".hljs-ln-code > .hljs-ln-line"], "scope": "#content_views"}, {"containers": [], "decorations": [".copy-code-btn", ".code-block-extension-header"], "handler": "", "hosts": ["juejin.cn"], "lang_ignore": "", "lines": [".code-block-extension-codeLine"], "scope": ".article-viewer, .markdown-body, #article-root"}, {"containers": ["div.highlight"], "decorations": [], "handler": "", "hosts": ["zhihu.com"], "lang_ignore": "", "lines": [], "scope": ".RichText, .Post-RichText, .RichContent-inner"}, {"containers": ["div.cnblogs_code", "div.cnblogs_Highlighter", "pre[class*=\"brush:\"]"], "decorations": [".cnblogs_code_toolbar", ".cnblogs_code_copy", ".cnblogs_code_collapse", "img.code_img_closed", "img.code_img_opened"], "handler": "cnblogs_code", "hosts": ["cnblogs.com"], "lang_ignore": "", "lines": [], "scope": "#cnblogs_post_body"}, {"containers": ["div.highlight", "div.snippet-clipboard-content", "table.js-file-line-container"], "decorations": ["clipboard-copy", ".zeroclipboard-container", "td.blob-num", ".react-line-number"], "handler": "", "hosts": ["github.com"], "lang_ignore": "", "lines": ["td.blob-code", ".react-file-line"], "scope": ".markdown-body, .js-comment-body, .blob-wrapper, .react-code-lines"}, {"containers": ["pre.s-code-block", "pre[class*=\"lang-\"]"], "decorations": [".js-code-copy", ".snippet-ctas", ".snippet-result"], "handler": "", "hosts": ["stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com", "askubuntu.com", "mathoverflow.net", "stackapps.com"], "lang_ignore": "", "lines": [], "scope": ".s-prose"}], "skip_ancestors": ["aside", "footer", "form", "header", "nav"], "skip_names": "^(?![^:]*:)(?!(?:has|with|without|no|show|hide)[-_])(?:.*[-_])?(?:comment|comments|reply|sidebar|recommend|related)(?:[-_](?!(?:visible|open|opened|closed|collapsed|expanded|hidden|shown|active)$)|$)"}/*KB_CODE_RULES_END*/;
    /* srcset 里最大的那张：按宽度（800w）或倍数（2x）比，都没写的取第一个。切法照浏览器的：地址里可以有逗号，
       地址末尾的逗号是分隔符，地址后面到下一个逗号之前是大小。和 kb/media.py 的 _from_srcset 是同一条规则，
       两边都跑 tests/vectors/srcset.json；测试按这两个标记把这个函数取出来单独跑，标记不要动 */
    const srcsetBest = /*KB_SRCSET_BEGIN*/v => {
      v = String(v || '');
      const urlAt = /[\s,]*(\S+)/y;
      let best = '', size = -1, pos = 0;
      while (pos < v.length) {
        urlAt.lastIndex = pos;
        const m = urlAt.exec(v);
        if (!m) break;
        let url = m[1], desc = '';
        pos = urlAt.lastIndex;
        if (url.endsWith(',')) url = url.replace(/,+$/, '');
        else { let stop = v.indexOf(',', pos); if (stop < 0) stop = v.length; desc = v.slice(pos, stop); pos = stop; }
        if (!url) continue;
        const bits = desc.trim().split(/\s+/).filter(Boolean);
        const d = bits.length ? /^([0-9]+(?:\.[0-9]+)?)([wx])$/.exec(bits[0]) : null;
        const n = d ? parseFloat(d[1]) : 0;
        if (n > size) { best = url; size = n; }
      }
      return best;
    }/*KB_SRCSET_END*/;
    const abs = (el, attr) => { try { el.setAttribute(attr, new URL(el.getAttribute(attr), document.baseURI).href); } catch (e) { /* 保留原值 */ } };     // baseURI：页面有 <base href> 时相对地址照它补（0.3.13）
    const clean = root => {
      root.querySelectorAll('script,style,noscript,iframe,svg,canvas,video,audio,template,link[rel="stylesheet"]').forEach(n => n.remove());
      /* 表单里看不见的东西不带走（0.3.6）：隐藏字段和防跨站的令牌是这次登录用的，不是页面内容；输入框里填的值也不带 */
      root.querySelectorAll('input[type="hidden"],input[type="password"],meta[name*="csrf" i],meta[name*="token" i]').forEach(n => n.remove());
      root.querySelectorAll('input[value]').forEach(n => n.removeAttribute('value'));
      root.querySelectorAll('img').forEach(img => {
        const lazy = img.getAttribute('data-src') || img.getAttribute('data-original') || img.getAttribute('data-lazy-src');
        if (lazy) img.setAttribute('src', lazy);
        const cur = (img.getAttribute('src') || '').trim();
        if (!cur || /^data:/i.test(cur)) {                 // 地址只写在 srcset 里（T69）：去掉 srcset 之前先把最大的那张写进 src
          const pic = img.closest('picture');
          const sets = [img.getAttribute('srcset'), img.getAttribute('data-srcset'), ...(pic ? [...pic.querySelectorAll('source')].map(x => x.getAttribute('srcset')) : [])];
          const found = sets.map(v => srcsetBest(v).trim()).find(c => c && !/^(data|javascript|about|blob):/i.test(c));
          if (found) img.setAttribute('src', found);
        }
        if (img.getAttribute('src')) abs(img, 'src');
        img.removeAttribute('srcset');
      });
      root.querySelectorAll('a[href]').forEach(a => abs(a, 'href'));
      root.querySelectorAll('*').forEach(el => { for (const a of [...el.attributes]) if (a.name.startsWith('on') || a.name === 'style') el.removeAttribute(a.name); });
      return root;
    };

    /* ---------- 代码归一化：和 kb/codeblocks.py 的 freeze 是同一套规则，这里多了浏览器才知道的三条（见 hidden、BLOCK、keepsNewlines） ---------- */
    const MARK = 'data-kb-code-id';
    const DECOR = new RegExp(RULES.decor, 'i'), SKIP_NAMES = new RegExp(RULES.skip_names, 'i');
    const BLOCK = /^(block|list-item|table-row|flex|grid)$/;
    const has = (list, v) => list.indexOf(v) >= 0;
    const tag = el => el.localName;
    const classes = el => (el.getAttribute('class') || '').split(/\s+/).filter(Boolean);
    const all = (root, sel) => { try { return [...root.querySelectorAll(sel)]; } catch (e) { return []; } };
    const css = el => { try { return getComputedStyle(el); } catch (e) { return null; } };
    const host = location.hostname.toLowerCase().replace(/\.$/, '');
    const rule = RULES.sites.find(r => r.hosts.some(h => host === h || host.endsWith('.' + h))) || null;
    const ruleDecor = new Set(rule ? rule.decorations.flatMap(s => all(document, s)) : []);
    const lineWord = el => classes(el).some(c => has(c.split(/[-_]/), 'line'));
    const digitsOnly = el => /^[\d\s]*$/.test(el.textContent || '');
    const carriesCode = el => (tag(el) === 'code' || tag(el) === 'pre') && !digitsOnly(el);   // code.has-numbering、pre.line-numbers：类名像装饰，里面是代码
    /* CodeMirror 6 只画看得见的那几十行，其余的用 .cm-content 里一个空的 div[contenteditable=false] 占着高度（T38） */
    const cmGap = el => el.getAttribute('contenteditable') === 'false' && !has(classes(el), 'cm-line') && !!el.parentElement
      && has(classes(el.parentElement), 'cm-content') && !(el.textContent || '').trim();
    const isDecor = el => has(RULES.decor_tags, tag(el)) || (tag(el) === 'span' && (has(classes(el), 'ln') || has(classes(el), 'lnt')))
      || classes(el).some(c => DECOR.test(c)) || RULES.decor_attrs.some(a => el.hasAttribute(a)) || cmGap(el);
    const dropped = el => (isDecor(el) && !carriesCode(el)) || ruleDecor.has(el);
    const noSelect = el => { const s = css(el); return !!s && (s.userSelect || s.webkitUserSelect) === 'none'; };
    /* 看不见的不算代码；选不中的（行号）也不算。但整段代码都被站点设成“禁止选中”时不能当装饰：只认“自己不可选、父元素可选”的。 */
    const hidden = el => { const s = css(el); if (!s) return false; if (s.display === 'none') return true;
      return noSelect(el) && !carriesCode(el) && !(el.parentElement && noSelect(el.parentElement)); };
    const keepsNewlines = (el, inherited) => { const s = css(el); return s && s.whiteSpace ? /^(pre|break-spaces)/.test(s.whiteSpace) : (inherited || tag(el) === 'pre'); };

    /* 博客园“插入代码”：行号是每行开头一个青色的数字。认得准才去掉。返回要跳过的元素集合；认不准或没有行号返回 null。 */
    const cnblogs = root => {
      const pres = (tag(root) === 'pre' ? [root] : []).concat(all(root, 'pre'));
      if (pres.length !== 1) return null;
      const pre = pres[0];
      const isNo = el => tag(el) === 'span' && /color:(#008080|rgb\(0,128,128\))/.test((el.getAttribute('style') || '').toLowerCase().replace(/\s+/g, ''))
        && /^\d+$/.test((el.textContent || '').trim());
      const kids = [...pre.childNodes].filter(k => k.nodeType === 3 || (k.nodeType === 1 && !dropped(k)));
      const lastLineEmpty = s => s.split('\n').pop() === '';
      let i = 0, lead = '';
      for (; i < kids.length && kids[i].nodeType !== 1; i++) lead += kids[i].data;
      let atStart = lastLineEmpty(lead), plain = lead;
      const spans = [];
      for (; i < kids.length; i++) {
        if (kids[i].nodeType !== 1) continue;
        if (atStart && isNo(kids[i])) spans.push(kids[i]);
        let chunk = kids[i].textContent || '';
        for (let j = i + 1; j < kids.length && kids[j].nodeType !== 1; j++) chunk += kids[j].data;
        atStart = chunk.includes('\n') ? lastLineEmpty(chunk) : (atStart && chunk === '');
        plain += chunk;
      }
      if (spans.length < 2) return null;
      const total = plain.replace(/\s+$/, '').replace(/^\n+/, '').split('\n').length;
      const nums = spans.map(s => parseInt(s.textContent.trim(), 10));
      if (spans.length !== total || nums.some((n, k) => k && n - nums[k - 1] !== 1)) return null;
      return new Set(spans);
    };

    /* 按“人选中复制”的结果重建文本。range 不为空时只输出落在选区里的部分。 */
    const textOf = (root, editor, range) => {
      const extra = new Set(rule ? rule.lines.flatMap(s => all(root, s)) : []);
      const numbers = rule && rule.handler === 'cnblogs_code' ? cnblogs(root) : null;
      const out = [];
      let soft = false, events = 0, last = '';
      const emit = s => { if (s) { out.push(s); last = s[s.length - 1]; } events++; soft = false; };
      const text = (node, pre) => {
        let s = node.data, a = 0, b = s.length;
        if (range) {
          if (!range.intersectsNode(node)) return;
          if (node === range.endContainer) b = range.endOffset;
          if (node === range.startContainer) a = range.startOffset;
        }
        const prev = node.previousSibling;
        if (numbers && prev && numbers.has(prev) && s[0] === ' ') a = Math.max(a, 1);     // 行号后面紧跟的那一个空格
        s = s.slice(a, b);
        if (!s) return;
        if (!pre && s.includes('\n')) {                  // 不保留换行的地方：源码里为了排版加的换行在浏览器里不显示
          s = s.replace(/^[ \t\r\n]*\n[ \t\r\n]*|[ \t\r\n]*\n[ \t\r\n]*$/g, '').replace(/[ \t\r]*\n[ \t\r\n]*/g, ' ');
          if (!s) return;
        }
        s = s.replace(/ /g, ' ');
        if (editor) s = s.replace(/​/g, '');
        if (soft) {
          s = s.startsWith('\r\n') ? s.slice(2) : s.startsWith('\n') ? s.slice(1) : s;
          soft = false;
          if (!s) return;
        }
        emit(s);
      };
      const walk = (el, pre) => {
        const codeLines = tag(el) === 'pre' && [...el.children].filter(k => tag(k) === 'code').length >= 2;
        for (const n of [...el.childNodes]) {
          if (n.nodeType === 3) { text(n, pre); continue; }
          if (n.nodeType !== 1) continue;
          if (range && !range.intersectsNode(n)) continue;
          if ((numbers && numbers.has(n)) || dropped(n) || hidden(n)) continue;
          if (tag(n) === 'br') { if (soft) soft = false; else emit('\n'); continue; }
          const st = css(n);
          const line = has(RULES.line_tags, tag(n)) || lineWord(n) || extra.has(n) || (codeLines && tag(n) === 'code') || !!(st && BLOCK.test(st.display));
          const before = events;
          walk(n, keepsNewlines(n, pre));
          if (line && (events === before || last !== '\n')) { emit('\n'); soft = true; }
        }
      };
      walk(root, keepsNewlines(root, false));
      let s = out.join('').replace(/\r\n?/g, '\n');
      if (s[0] === '\n') s = s.slice(1);
      return s.trim() ? s.replace(/(?:\n[ \t]*)+$/, '') : '';
    };

    const normLang = v => {
      v = (v || '').trim().toLowerCase();
      if (!has(RULES.known_langs, v)) return '';
      if (Object.prototype.hasOwnProperty.call(RULES.lang_aliases, v)) v = RULES.lang_aliases[v];
      return /^[a-z0-9+#._-]{1,20}$/.test(v) ? v : '';
    };
    /* 语言只从页面的声明里取；取不到留空，服务器收到空语言会用自己的规则再判断一次。 */
    const langOf = el => {
      const ignore = rule && rule.lang_ignore ? new RegExp(rule.lang_ignore) : null;
      const first = t => tag(el) === t ? el : el.querySelector(t);
      const p = el.parentElement;
      const sh = el.querySelector('div.syntaxhighlighter');                 /* 可能包在站点自己的容器里面 */
      for (const node of [first('code'), first('pre'), sh, el, p, p && p.parentElement]) {
        if (!node) continue;
        const cands = [node.getAttribute('data-lang'), node.getAttribute('data-language')];
        if (tag(node) === 'code' || tag(node) === 'pre') cands.push(node.getAttribute('lang'));
        const cls = classes(node).filter(c => !(ignore && ignore.test(c)));
        /* highlight.js 先加 hljs、再把自己猜的语言加成 language-xxx：排在 hljs 后面的不是作者声明的，不采用 */
        const declared = has(cls, 'hljs') ? cls.slice(0, cls.indexOf('hljs')) : cls;
        for (const c of declared) { const m = /^(?:language|lang)-(.+)$/.exec(c); if (m) cands.push(m[1]); }
        for (const c of cls) { const m = /^highlight-(?:source|text)-(.+)$/.exec(c) || /^highlight-(.+)$/.exec(c); if (m) cands.push(m[1]); }
        const brush = /brush:\s*([\w+#-]+)/.exec((node.getAttribute('class') || '') + ' ' + (node.getAttribute('data-brush') || ''));
        if (brush) cands.push(brush[1]);
        if (has(cls, 'hljs') || has(cls, 'syntaxhighlighter') || ((tag(node) === 'figure' || tag(node) === 'div') && has(cls, 'highlight')) || (tag(node) === 'pre' && node.getAttribute('name') === 'code'))
          for (const c of cls) if (has(RULES.known_langs, c.toLowerCase())) cands.push(c);
        /* Sandpack（react.dev 的代码块和在线示例）：语言写在 sp-<语言> 类上（T36） */
        if (has(cls, 'sp-cm')) for (const c of cls) if (c.startsWith('sp-') && has(RULES.known_langs, c.slice(3).toLowerCase())) cands.push(c.slice(3));
        for (const c of cands) { const lang = normLang(c); if (lang) return lang; }
      }
      return '';
    };

    const linenoTable = t => all(t, 'tr').some(tr => {
      const cells = [...tr.children].filter(c => tag(c) === 'td' || tag(c) === 'th');
      const gutter = cells.filter(c => classes(c).some(x => DECOR.test(x)) || /^[\d\s]+$/.test(c.textContent || 'x'));
      const code = cells.filter(c => !has(gutter, c) && (c.querySelector('pre') || classes(c).some(x => x.toLowerCase().includes('code'))));
      return gutter.length > 0 && code.length > 0;
    });
    /* 在实时页面上找出代码容器，算好文本和语言。返回 [{el, target, lang, text, editor}]，target 是要被换掉的元素。 */
    const findCode = () => {
      const scopes = new Set(rule && rule.scope ? all(document, rule.scope) : []);
      const inScope = el => {
        if (rule && rule.scope) { for (let a = el; a; a = a.parentElement) if (scopes.has(a)) return true; return false; }
        for (let a = el.parentElement; a; a = a.parentElement)
          if (has(RULES.skip_ancestors, tag(a)) || SKIP_NAMES.test(a.getAttribute('id') || '') || classes(a).some(c => SKIP_NAMES.test(c))) return false;
        return true;
      };
      const kinds = new Map();
      const claim = (els, kind) => els.forEach(el => { if (!kinds.has(el)) kinds.set(el, kind); });
      if (rule) rule.containers.forEach(s => claim(all(document, s), 'site'));
      claim(all(document, '.syntaxhighlighter'), 'g1');
      claim(all(document, RULES.lineno_tables).filter(linenoTable), 'g2');
      claim(all(document, '.CodeMirror, .cm-editor'), 'editor');
      claim(all(document, 'pre').filter(p => !digitsOnly(p)), 'g4');                       // 只有数字的 pre 是行号列
      claim(all(document, 'code').filter(c => !c.closest('pre') && (c.querySelector('br')
        || all(c, '*').filter(k => has(RULES.line_tags, tag(k)) || lineWord(k)).length >= 2)), 'g5');
      const outermost = el => { for (let a = el.parentElement; a; a = a.parentElement) if (kinds.has(a)) return false; return true; };
      const restEmpty = (parent, target) => {            // 父元素里除了这个容器只剩装饰
        const go = n => [...n.childNodes].every(k => k === target || (k.nodeType === 3 ? !k.data.trim()
          : k.nodeType !== 1 || dropped(k) || (tag(k) !== 'img' && go(k))));
        return go(parent);
      };
      const items = [];
      for (const el of all(document, '*')) {
        if (!kinds.has(el) || !inScope(el) || !outermost(el)) continue;
        if (items.length >= RULES.max_blocks) break;
        const editor = kinds.get(el) === 'editor';
        const text = textOf(el, editor, null);
        if (!text.trim()) continue;
        let target = el;
        for (let i = 0; i < 3; i++) {
          const parent = target.parentElement;
          if (!parent || has(RULES.no_promote, tag(parent)) || scopes.has(parent) || !restEmpty(parent, target)) break;
          target = parent;
        }
        items.push({ el, target, lang: langOf(el), text, editor });
      }
      return items;
    };
    /* <code> 包一层：紧跟 <pre> 的换行会被解析器吃掉，紧跟 <code> 的不会。 */
    const ready = (lang, text) => {
      const pre = document.createElement('pre'), code = document.createElement('code');
      pre.setAttribute('data-kb-code', '1');
      if (lang) pre.setAttribute('data-lang', lang);
      code.textContent = text;
      pre.append(code);
      return pre;
    };
    /* 换掉容器。it.keep 为真时留着容器自己、只换里面：站点规则靠它的类名认“这是正文里的代码区” */
    const put = (c, it, text) => {
      const pre = ready(it.lang, text);
      if (it.keep) { c.replaceChildren(pre); c.removeAttribute(MARK); } else c.replaceWith(pre);
    };

    const sel = window.getSelection();
    const hasSel = !!(sel && !sel.isCollapsed && sel.toString().trim().length > 0);
    let items = [], normalized = true, root, box = null;
    try { items = findCode(); } catch (e) { items = []; normalized = false; }            // 归一化出错不耽误保存：服务器会自己再做一遍

    /* GitHub 文件页：页面上只画出看得见的那几十行，整份文件在内嵌的 JSON（rawLines）里，和 kb/codeblocks.py 的 _github_blob 取同一处。
       在 GitHub 里点来点去不会重新加载页面，内嵌数据可能还是最初打开的那个文件的：画出来的每一行都和数据里同一行对得上才用；
       对不上就带着登录状态重新取一次当前地址。还是不行时照旧存屏幕上的部分，codePartial 告诉调用方要提醒人。 */
    let partial = false;
    const squeeze = s => (s || '').replace(/\s+/g, '');
    /* 带着登录状态重新取一次当前地址（同源，5 秒超时）。取不到返回 null。 */
    const refetch = async () => {
      const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 5000);
      try {
        const res = await fetch(location.href, { credentials: 'same-origin', signal: stop.signal, headers: { Accept: 'text/html' } });
        return res.ok ? new DOMParser().parseFromString(await res.text(), 'text/html') : null;
      } catch (e) { return null; } finally { clearTimeout(timer); }
    };
    const blobArea = normalized && rule && has(rule.hosts, 'github.com') ? document.querySelector('.react-code-lines') : null;
    if (blobArea) {
      const findKey = (o, key, depth) => {
        if (depth > 12 || !o || typeof o !== 'object') return null;
        if (!Array.isArray(o) && Object.prototype.hasOwnProperty.call(o, key)) return o[key];
        for (const v of Array.isArray(o) ? o : Object.values(o)) { const f = findKey(v, key, depth + 1); if (f != null) return f; }
        return null;
      };
      const linesIn = doc => {
        for (const sc of doc.querySelectorAll('script[type="application/json"]')) {
          const s = sc.textContent || '';
          if (!s.includes('"rawLines"')) continue;
          try { const l = findKey(JSON.parse(s), 'rawLines', 0); if (Array.isArray(l) && l.length && l.every(x => typeof x === 'string')) return l; } catch (e) { /* 看下一个 */ }
        }
        return null;
      };
      const shown = all(blobArea, '.react-file-line[data-line-number]');
      const fits = lines => !!lines && shown.length > 0 && shown.every(el => {
        const n = Number(el.getAttribute('data-line-number'));
        return n >= 1 && n <= lines.length && squeeze(textOf(el, false, null)) === squeeze(lines[n - 1]);
      });
      let lines = null;
      try {
        lines = linesIn(document);
        if (!fits(lines)) {
          const doc = await refetch(), got = doc && linesIn(doc);
          lines = fits(got) ? got : null;
        }
      } catch (e) { lines = null; }
      if (lines) {
        let name = '';
        try { name = decodeURIComponent(location.pathname.split('/').pop() || ''); } catch (e) { /* 没有语言 */ }
        const ext = (name.includes('.') ? name.split('.').pop() : name).toLowerCase();
        const mine = items.filter(it => blobArea.contains(it.el) || it.el.contains(blobArea));
        const whole = { el: blobArea, target: blobArea, lang: normLang(ext) || (mine[0] ? mine[0].lang : ''), text: lines.join('\n'), editor: false, keep: true };
        items = items.filter(it => !has(mine, it)).concat([whole]);
      } else {
        partial = true;                                  // 至少把画出来的那些行按行拼成一个代码块
        if (shown.length && !items.some(it => blobArea.contains(it.el) || it.el.contains(blobArea)))
          items.push({ el: blobArea, target: blobArea, lang: '', text: shown.map(el => textOf(el, false, null)).join('\n'), editor: false, keep: true });
      }
    }
    /* CodeMirror 6（react.dev 的在线示例等）：编辑器里有占位块，就是只画了一部分。重新取一次当前地址，在原始页面的 pre、textarea 里
       按顺序找画出来的那几段都对得上的一份，换成它的全文；几个编辑器按页面上的顺序配，每个从上一个配上的后面接着找（T38）。
       配不上或取不到：照旧用画出来的行，codePartial 告诉调用方要提醒人。 */
    const cut = items.filter(it => it.editor && all(it.el, '.cm-content > *').some(cmGap));
    if (cut.length) {
      /* 画出来的行按占位块分段：segs 是每段每行去掉空白后的文字，lead/tail 是最前面、最后面有没有占位块 */
      const shapeOf = el => {
        const content = el.querySelector('.cm-content'), segs = [[]];
        let lead = false, tail = false;
        for (const k of content ? [...content.children] : []) {
          if (cmGap(k)) { if (segs.length === 1 && !segs[0].length) lead = true; else if (segs[segs.length - 1].length) segs.push([]); tail = true; continue; }
          if (!has(classes(k), 'cm-line')) continue;
          segs[segs.length - 1].push(squeeze(textOf(k, true, null)));
          tail = false;
        }
        if (!segs[segs.length - 1].length) segs.pop();
        const drop = (a, front) => { while (a.length && a[front ? 0 : a.length - 1] === '') front ? a.shift() : a.pop(); };
        if (segs.length && !lead) drop(segs[0], true);              // 原始页面里开头、末尾的空行可能被吃掉，两边都不比
        if (segs.length && !tail) drop(segs[segs.length - 1], false);
        return { segs: segs.filter(g => g.length), lead, tail };
      };
      const at = (seg, lines, i) => i >= 0 && i + seg.length <= lines.length && seg.every((x, j) => x === lines[i + j]);
      const fits = (shape, lines) => {
        if (!shape.segs.length) return false;
        let pos = 0;
        for (let k = 0; k < shape.segs.length; k++) {
          const seg = shape.segs[k], from = k === 0 ? (shape.lead ? 1 : 0) : pos + 1, last = k === shape.segs.length - 1;
          let i = -1;
          if (last && !shape.tail) { if (at(seg, lines, lines.length - seg.length) && lines.length - seg.length >= from) i = lines.length - seg.length; }
          else for (let j = from; j + seg.length <= lines.length; j++) if (at(seg, lines, j)) { i = j; break; }
          if (i < 0 || (k === 0 && !shape.lead && i !== 0)) return false;
          pos = i + seg.length;
        }
        return shape.tail ? pos < lines.length : pos === lines.length;
      };
      let cands = [];
      try {
        const doc = await refetch();
        if (doc) cands = [...doc.querySelectorAll('pre, textarea')].filter(el => !(el.parentElement && el.parentElement.closest('pre'))).map(el => {
          const text = tag(el) === 'textarea' ? (el.value || '').replace(/\r\n?/g, '\n').replace(/(?:\n[ \t]*)+$/, '') : textOf(el, false, null);
          const lines = text.split('\n').map(squeeze);
          while (lines.length && lines[0] === '') lines.shift();
          while (lines.length && lines[lines.length - 1] === '') lines.pop();
          return { text, lines };
        });
      } catch (e) { cands = []; }
      let next = 0;
      for (const it of cut) {
        const shape = shapeOf(it.el);
        let k = next;
        while (k < cands.length && !fits(shape, cands[k].lines)) k++;
        if (k < cands.length) { it.text = cands[k].text; next = k + 1; } else partial = true;
      }
    }
    try {
      items.forEach((it, n) => it.target.setAttribute(MARK, String(n)));
      root = document.documentElement.cloneNode(true);
      if (hasSel) {
        box = document.createElement('div');
        for (let i = 0; i < sel.rangeCount; i++) {
          const r = sel.getRangeAt(i);
          const inside = items.find(it => it.el.contains(r.commonAncestorContainer));
          if (inside) {                                  // 选区整个落在一个代码块里：选中的部分就是一个代码块
            const t = textOf(inside.el, inside.editor, r);
            if (t) box.append(ready(inside.lang, t));
            continue;
          }
          const frag = r.cloneContents();
          frag.querySelectorAll('[' + MARK + ']').forEach(c => {
            const it = items[Number(c.getAttribute(MARK))];
            const whole = document.createRange();
            whole.selectNode(it.target);
            const full = r.compareBoundaryPoints(Range.START_TO_START, whole) <= 0 && r.compareBoundaryPoints(Range.END_TO_END, whole) >= 0;
            const t = full ? it.text : textOf(it.el, it.editor, r);
            if (t) put(c, it, t); else c.remove();
          });
          box.append(frag);
        }
      }
    } finally {
      document.querySelectorAll('[' + MARK + ']').forEach(el => el.removeAttribute(MARK));   // 实时页面上不留痕迹
    }
    root.querySelectorAll('[' + MARK + ']').forEach(c => { const it = items[Number(c.getAttribute(MARK))]; put(c, it, it.text); });
    const selectionHtml = box ? clean(box).innerHTML : '';
    const selectionText = hasSel ? sel.toString().trim() : '';
    const canonical = document.querySelector('link[rel="canonical"]');
    let url = location.href;
    /* 同一个站的规范地址才用；有的站每一页都把它写成首页（0.3.13）：那样的不用，不然存下来的来源全是首页 */
    try { const c = canonical && canonical.href ? new URL(canonical.href) : null; if (c && c.origin === location.origin && (c.pathname !== '/' || location.pathname === '/')) url = c.href; } catch (e) { /* 用当前地址 */ }
    /* 存为网址时用：页面自己的描述、正文开头、图标地址。取不到就是空串，不耽误保存。 */
    const meta = q => { const m = document.querySelector(q); return m ? (m.getAttribute('content') || '').trim() : ''; };
    const description = (meta('meta[name="description"]') || meta('meta[property="og:description"]')).slice(0, 500);
    let excerpt = '';
    try {
      const main = document.querySelector('article') || document.querySelector('main') || document.querySelector('[role=main]') || document.body;
      excerpt = ((main && main.innerText) || '').replace(/\s+/g, ' ').trim().slice(0, 1500);
    } catch (e) { /* 留空 */ }
    let icon = '';
    try {
      const l = document.querySelector('link[rel~="icon"][href]');
      icon = l ? new URL(l.getAttribute('href'), document.baseURI).href : location.origin + '/favicon.ico';
      if (!/^https?:/.test(icon)) icon = '';
    } catch (e) { /* 留空 */ }
    return { url, title: document.title, contentType: document.contentType || '', html: '<!doctype html>' + clean(root).outerHTML,
      selectionHtml, selectionChars: selectionText.length, selectionPreview: selectionText.replace(/\s+/g, ' ').slice(0, 240),
      codeNormalized: normalized, codeBlocks: items.length, codePartial: partial, description, excerpt, icon };
  },
  /* 在页面里运行：取一张图片的字节。带着页面的登录状态；跨域又不允许读取的图片会失败，由调用方退回让中心机去抓。
     返回 {filename, content_b64} 或 {error: 'too_big' | 'fetch'}。会被序列化后注入页面，不能引用外部变量。 */
  grabImage: async function (src, maxBytes) {
    const EXT = { 'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/webp': '.webp', 'image/bmp': '.bmp', 'image/tiff': '.tiff' };
    try {
      const res = await fetch(src, src.startsWith('data:') ? {} : { credentials: 'include' });
      if (!res.ok) return { error: 'fetch' };          // 404 的错误页不是图片（0.3.13）
      const blob = await res.blob();
      if (!blob.size) return { error: 'fetch' };
      if (blob.size > maxBytes) return { error: 'too_big' };
      let name = '';
      if (!src.startsWith('data:')) { try { name = decodeURIComponent(new URL(src, document.baseURI).pathname.split('/').pop() || ''); } catch (e) { name = ''; } }
      name = name.replace(/[\\/:*?"<>|\s]+/g, '_').slice(-80) || 'image';
      if (!/\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.test(name)) {
        const ext = EXT[(blob.type || '').split(';')[0]];
        if (!ext) return { error: 'fetch' };               // 不是认得的图片类型：让中心机自己判断
        name += ext;
      }
      const bytes = new Uint8Array(await blob.arrayBuffer());
      let bin = '';
      for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
      return { filename: name, content_b64: btoa(bin) };
    } catch (e) { return { error: 'fetch' }; }
  },
  /* 在页面里运行：右键点到的那个链接上的文字。 */
  linkText: function (href) {
    for (const a of document.querySelectorAll('a[href]')) if (a.href === href) { const t = (a.innerText || a.getAttribute('title') || '').replace(/\s+/g, ' ').trim(); if (t) return t.slice(0, 200); }
    return '';
  },
  /* 一条处理结果怎么说：[一句结论, 颜色]。弹窗和角标共用。 */
  STATUS: { archived: ['已入库', 'ok'], review: ['已收下，等你确认后入库', 'warn'], blocked_sensitive: ['已拦下，没有发给任何模型', 'warn'],
    blocked_private: ['私密内容暂未处理：本地模型不可用，内容没有外发', 'warn'], unchanged: ['已经存过，内容没有变化', 'info'],
    duplicate: ['内容和已有的一篇相同，没有重复入库', 'info'], failed: ['保存失败', 'bad'], gone: ['原文已失效', 'bad'] },
  /* 等后台任务出结果。返回第一条结果；等不到返回 null（任务还在跑）。
     tick：每等一轮调一次（后台脚本用它碰一下扩展接口，免得等的时候被浏览器当成空闲停掉，0.3.5）。 */
  async waitJob(cfg, job, tries, tick) {
    let misses = 0;
    for (let i = 0; i < (tries || 200); i++) {
      await new Promise(r => setTimeout(r, 1200));
      if (tick) { try { await tick(i); } catch (e) { /* 碰不到不影响等结果 */ } }
      let j;
      try { j = await KB.api('GET', '/v1/jobs/' + job, undefined, cfg); misses = 0; }
      catch (e) {      // 网络抖一下、前面的代理临时回 502/503/504/429 都不算失败：连着 5 次才不等了（0.3.6、0.3.8）
        const soft = e.network || [429, 502, 503, 504].includes(e.status);
        if (!soft || ++misses >= 5) { if (soft) return null; throw e; }
        continue;
      }
      if (!j.done) continue;
      const t = j.tasks[0] || {};
      return (t.results || [])[0] || { status: 'failed', error: t.error || '没有结果' };
    }
    return null;
  },
  /* 两个标签是不是同一个（T44）：和 kb/tags.py 的 norm_key、网页 rules.js 的 tagNorm 同一套规则，
     用例 tests/vectors/tag_norm.json。不分大小写、空白和 - _ . / 这些符号；区分大小写的写法（exact，
     来自 /v1/me 的 case_sensitive_tags，旧服务器没有时用 TAG_EXACT）原样比。 */
  TAG_EXACT: ['LoRA', 'LoRa', 'PaLM', 'ReAct'],
  tagNorm(t, exact) {
    const clean = x => String(x == null ? '' : x).normalize('NFKC').replace(/\s+/g, ' ').trim()
      .replace(/^#+/, '').trim().replace(/^["'“”‘’《》「」『』]+|["'“”‘’《》「」『』]+$/g, '').trim();
    const c = clean(t);
    if (c && (exact || KB.TAG_EXACT).some(e => clean(e) === c)) return '(' + c.replace(/\s+/g, '') + ')';
    /* 数字之间的点是版本号的一部分（Java 1.8 不是 Java 18），和服务器、网页一样留着（0.3.13） */
    return String(t == null ? '' : t).normalize('NFKC').toLowerCase().replace(/\s+/g, '').replace(/(\d)\.(?=\d)/g, '$1\uffff')
      .replace(/[-_./·・'’"()（）]/g, '').replace(/\uffff/g, '.');
  },
  /* 标签框里的字拆成标签：逗号、顿号、分号、换行分隔，去掉开头的 #，按 tagNorm 去重，最多 10 个 */
  splitTags(text, exact) {
    const out = [], seen = new Set();
    for (const raw of String(text || '').split(/[,，、;；\n]+/)) {
      const t = raw.trim().replace(/^#+/, '').trim().slice(0, 40), k = KB.tagNorm(t, exact);
      if (t && !seen.has(k)) { seen.add(k); out.push(t); }
    }
    return out.slice(0, 10);
  },
  /* 存为网址：请求体。page 是 KB.capture 的结果（可以没有）。 */
  linkBody(cfg, link, topic, page) {
    const body = { bookmark: true, topic: topic || '', links: [link] };
    if (page) body.page = { description: page.description || '', excerpt: page.excerpt || '', icon: page.icon || '' };
    if (cfg.describe) body.describe = true;
    return body;
  },
  /* 图标：和 design/build/lib.mjs 里的同名图标是同一份路径。24 格、描边。 */
  ICONS: {
    window: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 9h16"/>',
    ext: '<path d="M14 5h5v5M19 5l-8 8M11 6H6.5A1.5 1.5 0 0 0 5 7.5v10A1.5 1.5 0 0 0 6.5 19h10a1.5 1.5 0 0 0 1.5-1.5V13"/>',
    lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    sliders: '<path d="M5 7h8M18 7h1M5 12h2M11 12h8M5 17h6M16 17h3"/><circle cx="15.5" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="13.5" cy="17" r="2"/>',
    okc: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.2l2.8 2.8 5.2-6"/>',
    badc: '<circle cx="12" cy="12" r="8.5"/><path d="M9 9l6 6M15 9l-6 6"/>',
    alert: '<path d="M12 4 2.8 19.5h18.4zM12 10v4.5M12 17.2h.01"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8h.01"/>',
    shield: '<path d="M12 3.5 5 6v5.5c0 4.2 2.9 7.4 7 9 4.1-1.6 7-4.8 7-9V6z"/>',
    copy: '<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6a1.5 1.5 0 0 0-1.5-1.5h-8A1.5 1.5 0 0 0 5 6v8.5A1.5 1.5 0 0 0 6.5 16H8"/>',
    right: '<path d="m9 6 6 6-6 6"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  },
  icon(name, cls) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'i ' + (cls || 's16')); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true');
    KB.svgFill(svg, KB.ICONS[name] || '');
    return svg;
  },
  /* 图标的内容是上面写死的几段 SVG。用解析器解析再搬进去，不往 innerHTML 里写字符串。 */
  svgFill(svg, inner) {
    if (!inner) return;
    const doc = new DOMParser().parseFromString('<svg xmlns="http://www.w3.org/2000/svg">' + inner + '</svg>', 'image/svg+xml');
    for (const n of Array.from(doc.documentElement.childNodes)) svg.appendChild(document.importNode(n, true));
  },
  /* 页面里写 <i data-icon="lock"></i>，加载后换成图标；标志写 <i data-mark></i>。 */
  decorate(root) {
    for (const n of (root || document).querySelectorAll('[data-icon]')) n.replaceWith(KB.icon(n.dataset.icon, n.dataset.size || 's16'));
    for (const n of (root || document).querySelectorAll('[data-mark]')) {
      const svg = KB.icon('', 'logo-s'); svg.setAttribute('viewBox', '0 0 32 32'); svg.setAttribute('class', 'logo-s');
      KB.svgFill(svg, '<rect width="32" height="32" rx="8" fill="var(--accent)"/><g fill="none" stroke="var(--on-accent)" stroke-width="3.2" stroke-linecap="round"><path d="M10.5 9.5V26"/><circle cx="17" cy="14.5" r="6.5"/></g><circle cx="17" cy="14.5" r="2.1" fill="var(--on-accent)" stroke="none"/>');
      n.replaceWith(svg);
    }
  },
  wrapSelection(title, selectionHtml) {
    const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
    return `<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title></head><body><article><h1>${esc(title)}</h1>${selectionHtml}</article></body></html>`;
  },
  bytes(s) { return new Blob([s]).size; },
};
if (typeof self !== 'undefined') self.KB = KB;
