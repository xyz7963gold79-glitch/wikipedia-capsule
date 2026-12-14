/* Zカプセル サービスワーカー
   方針：このSWはサイト全体（リポジトリ直下）をスコープに持つため、
   介入するのはZカプセル（リーダー画面）のシェルファイルだけに厳密に限定する。
   それ以外のページ（ブルーウィング8等）や、言語一覧データ manifest.json、
   Zenodo等への外部通信には一切触れず、常にネットワークへ通す。 */
const CACHE_NAME = 'zc-static-v1';
const SCOPE_PATH = new URL(self.registration.scope).pathname;
const SHELL_PATHS = [
  SCOPE_PATH,
  SCOPE_PATH + 'index.html',
  SCOPE_PATH + 'manifest.webmanifest',
  SCOPE_PATH + 'icon.svg',
  SCOPE_PATH + 'icon-maskable.svg'
];
const PRECACHE_URLS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './icon.svg',
  './icon-maskable.svg'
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
        /* 自分（zc-）の古いキャッシュだけを消す。他のアプリのキャッシュには触れない */
        return Promise.all(keys.filter(function (k) { return k.indexOf('zc-') === 0 && k !== CACHE_NAME; })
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
  /* 外部オリジン（Zenodo等）への通信には一切触れない */
  if (url.origin !== self.location.origin) return;
  /* シェルファイル以外（他ページ・データ等）には一切触れない */
  if (SHELL_PATHS.indexOf(url.pathname) === -1) return;
  /* シェルはネットワーク優先。失敗した時だけキャッシュを使う */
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
