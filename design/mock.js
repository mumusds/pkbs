/* 样稿页面的主题切换：只为了看样稿方便，不属于产品。地址里带 ?theme=dark 或 ?theme=light 时强制主题。 */
(function () {
  var q = new URLSearchParams(location.search).get('theme');
  var t = q || (function () { try { return localStorage.getItem('kb-design-theme') || ''; } catch (e) { return ''; } })();
  function apply(v) {
    if (v) document.documentElement.dataset.theme = v; else delete document.documentElement.dataset.theme;
    document.querySelectorAll('[data-set-theme]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.setTheme === v)); });
    document.querySelectorAll('iframe').forEach(function (f) { try { var d = f.contentDocument.documentElement; if (v) d.dataset.theme = v; else delete d.dataset.theme; } catch (e) { /* 忽略 */ } });
  }
  apply(t);
  document.addEventListener('DOMContentLoaded', function () {
    apply(t);
    document.querySelectorAll('iframe').forEach(function (f) { f.addEventListener('load', function () { apply(document.documentElement.dataset.theme || ''); }); });
    document.querySelectorAll('[data-set-theme]').forEach(function (b) {
      b.addEventListener('click', function () { var v = b.dataset.setTheme; try { localStorage.setItem('kb-design-theme', v); } catch (e) { /* 忽略 */ } apply(v); });
    });
  });
})();
