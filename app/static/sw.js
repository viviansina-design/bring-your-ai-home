// 自毁版：清空所有缓存并注销自己。
// 这个 App 必须连着家里的电脑才能用，本地缓存没有意义，反而会卡在旧版本。
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', async () => {
  try {
    const keys = await caches.keys();
    await Promise.all(keys.map(k => caches.delete(k)));
    await self.registration.unregister();
    const clients = await self.clients.matchAll();
    clients.forEach(c => c.navigate(c.url));
  } catch (e) {}
});
// 一律走网络，绝不返回缓存
self.addEventListener('fetch', e => { e.respondWith(fetch(e.request)); });
