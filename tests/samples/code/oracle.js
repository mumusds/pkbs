// 给真实结构样本出期望值：在浏览器里打开样本（不跑页面脚本、不联网），按人看到的样子取每个代码块的文字。
// 这是和 kb/codeblocks.py 无关的另一条路，所以能拿来当对照；语言只取页面上声明了的，没声明的留空、由人补。
//   node tests/samples/code/oracle.js <样本.html> <站点>     → 标准输出一份 expected.json
const { chromium } = require('playwright');
const fs = require('fs');
const BLOCKS = {
  github: 'article.markdown-body pre',
  stackoverflow: '.s-prose pre',
  cnblogs: '#cnblogs_post_body pre, #cnblogs_post_body div.syntaxhighlighter',
};
const DECOR = 'button, .js-code-copy, [class*=copy], td.hljs-ln-numbers, td.gutter, .toolbar, .cnblogs_code_toolbar, div.ps-sticky';
const ALIAS = { py: 'python', bsh: 'bash', sh: 'bash', shell: 'bash', js: 'javascript', console: 'console' };
(async () => {
  const [, , file, site] = process.argv;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ javaScriptEnabled: false, offline: true });
  const page = await ctx.newPage();
  await page.setContent(fs.readFileSync(file, 'utf8'), { waitUntil: 'domcontentloaded' });
  const out = await page.locator(BLOCKS[site]).evaluateAll((els, DECOR) => els.map(el => {
    const c = el.cloneNode(true);
    c.querySelectorAll(DECOR).forEach(x => x.remove());
    c.style.whiteSpace = 'pre';
    document.body.appendChild(c);
    const text = c.innerText;
    c.remove();
    // 声明的语言：自己、第一个 code、父元素上的类名；highlight.js 自己猜的（排在 hljs 后面的 language-）不算
    const names = [];
    for (const n of [el.querySelector('code'), el, el.parentElement]) {
      if (!n) continue;
      const cls = [...n.classList];
      const cut = cls.indexOf('hljs');
      (cut < 0 ? cls : cls.slice(0, cut)).forEach(k => {
        const m = /^(?:language|lang)-(.+)$/.exec(k) || /^highlight-(?:source|text)-(.+)$/.exec(k);
        if (m) names.push(m[1]);
      });
      const b = /brush:\s*([\w+#-]+)/.exec(n.className);
      if (b) names.push(b[1]);
      if (n.classList.contains('syntaxhighlighter')) names.push(cls.filter(k => k && k !== 'syntaxhighlighter')[0]);
    }
    return { lang: names[0] || '', code: text };
  }), DECOR);
  for (const b of out) {
    b.lang = ALIAS[b.lang] || b.lang;
    b.code = b.code.replace(/ /g, ' ').replace(/\r\n/g, '\n').replace(/^\n+|\n+$/g, '');
  }
  console.log(JSON.stringify(out.filter(b => b.code.trim()), null, 1));
  await browser.close();
})();
