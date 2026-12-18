/* ブルーウィング8 サービスワーカー
   方針：同一オリジンの静的ファイルは「ネットワーク優先＋キャッシュの控え」。
   API（別オリジンの workers.dev 等）への通信には一切触れず、常にネットワークへ通す。 */
const CACHE_NAME = 'bw8-static-v8';
const PRECACHE_URLS = [
  './',
  './index.html',
  './news.html',
  './manifest.webmanifest',
  './icon.svg',
  './icon-maskable.svg',
  './help.html',
  './privacy.html',
  './terms.html',
  './listing-policy.html',
  './policy.html',
  './ad-guide.html'
];

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(function (cache) {
        return Promise.all(PRECACHE_URLS.map(function (u) {
          return cache.add(u).catch(function () { /* 1件の失敗で全体を止めない */ });
        }));
      })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (keys) {
        return Promise.all(keys.filter(function (k) { return k !== CACHE_NAME; })
          .map(function (k) { return caches.delete(k); }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

self.addEventListener('fetch', function (event) {
  const req = event.request;
  if (req.method !== 'GET') return;
  let url;
  try { url = new URL(req.url); } catch (e) { return; }
  /* APIなど別オリジンへの通信はキャッシュしない（常に最新のネットワーク応答） */
  if (url.origin !== self.location.origin) return;
  /* 同一オリジンはネットワーク優先。失敗した時だけキャッシュを使う */
  event.respondWith(
    fetch(req)
      .then(function (res) {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then(function (cache) { cache.put(req, copy); }).catch(function () {});
        }
        return res;
      })
      .catch(function () {
        return caches.match(req, { ignoreSearch: true }).then(function (hit) {
          if (hit) return hit;
          if (req.mode === 'navigate') return caches.match('./index.html');
          return Response.error();
        });
      })
  );
});
