/* kb 的后台脚本，只做一件事：接住系统“分享”菜单送来的内容，转交给页面。
   不缓存页面和接口，所以不会出现“页面是旧的”这类问题；断网时页面本来也用不了（内容都在中心机上）。 */
'use strict';
const SHARED = 'kb-shared-v1';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'POST' || url.pathname !== '/share') return;      // 其余请求照常走网络
  event.respondWith((async () => {
    const params = new URLSearchParams({ share: '1' });
    try {
      const form = await event.request.formData();
      for (const k of ['title', 'text', 'url']) {
        const v = form.get(k);
        if (typeof v === 'string' && v) params.set(k, v.slice(0, 4000));
      }
      const files = form.getAll('files').filter(f => f instanceof File && f.size > 0).slice(0, 10);
      const cache = await caches.open(SHARED);
      for (const k of await cache.keys()) await cache.delete(k);                  // 上一次没取走的先清掉
      let i = 0;
      for (const f of files) {
        await cache.put('/_shared/' + i++, new Response(f, { headers: {
          'Content-Type': f.type || 'application/octet-stream', 'X-Name': encodeURIComponent(f.name || 'shared') } }));
      }
      if (i) params.set('files', String(i));
    } catch (e) { /* 取不到内容时仍然打开页面 */ }
    return Response.redirect('/?' + params.toString(), 303);
  })());
});
