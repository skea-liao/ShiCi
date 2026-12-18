/* 诗词互联 · Service Worker
 * 用途：补齐 PWA 完整性信号（已注册、含 fetch 处理器）。
 * 策略：全部请求走网络、不做缓存——应用带 sharecode 鉴权且数据实时更新，
 *       缓存会带来分享码失效与内容过期问题，故仅透传，保证零副作用。
 */
const SCOPE = '/app/';

self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

// 网络优先、无缓存：所有请求直接透传，避免缓存鉴权页与过期数据。
self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(fetch(req));
});
