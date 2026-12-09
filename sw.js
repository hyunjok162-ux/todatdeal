/* 오늘의 먹거리 & 편의점 꿀딜 — 서비스 워커
   deals.json 은 매일 03:30(KST) 새로 올라온다. 그래서 캐시 먼저 주는 방식이 아니라
   '네트워크 먼저 → 실패하면 캐시' 로 둔다. 오프라인이거나 전파가 약할 때만 저장해 둔 화면이 뜬다. */
const CACHE = 'today-food-deals-v1';
const CORE = ['./', './index.html', './manifest.webmanifest', './icon-192.png', './icon-512.png'];

// 같은 파일을 ?t=... 로 다시 받아도 캐시에는 한 벌만 남게 주소의 물음표 뒤를 떼고 담는다.
const cacheKey = url => new Request(url.origin + url.pathname);

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE)
      .then(c => c.addAll(CORE))
      .catch(() => { /* 첫 설치 때 못 받은 파일이 있어도 설치는 계속한다 */ })
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  // 쿠팡·네이버지도·앱스토어 같은 바깥 주소는 손대지 않고 그대로 보낸다.
  if (url.origin !== self.location.origin) return;

  event.respondWith(
    fetch(req)
      .then(res => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(cacheKey(url), copy)).catch(() => {});
        }
        return res;
      })
      .catch(() =>
        caches.match(cacheKey(url))
          .then(hit => hit || (req.mode === 'navigate' ? caches.match('./index.html') : null))
          .then(hit => hit || new Response('오프라인 상태예요. 전파가 잡히면 다시 열어 주세요.',
            { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } }))
      )
  );
});
