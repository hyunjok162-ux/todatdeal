/* 꿀딜 — 서비스 워커 (홈 화면 앱 / PWA)
 *
 * 목적은 두 가지뿐이다.
 *   1) 안드로이드 크롬이 '앱 설치'를 띄울 수 있게 (beforeinstallprompt 조건: fetch 핸들러가 있는 SW)
 *   2) 전파가 끊겼을 때 마지막으로 본 화면을 그대로 보여 주기
 *
 * 그래서 화면(HTML)은 '네트워크 먼저'로만 받는다. 캐시를 먼저 주면 행사 목록이 바뀐 뒤에도
 * 옛 화면이 뜨기 때문이다. deals.json 같은 데이터는 아예 손대지 않고 늘 네트워크로 보낸다.
 * 광고(애드센스)·분석(GA4)·외부 링크는 주소가 달라서 처음부터 건드리지 않는다.
 */
const CACHE = 'gguldeal-pwa-v1';

// 오프라인일 때 보여 줄 안내 (마지막 화면도 없을 때만)
const OFFLINE_HTML = '<!DOCTYPE html><html lang="ko"><meta charset="utf-8">'
  + '<meta name="viewport" content="width=device-width, initial-scale=1">'
  + '<title>꿀딜 — 연결이 끊겼어요</title>'
  + '<body style="margin:0;display:flex;min-height:100dvh;align-items:center;justify-content:center;'
  + 'background:#FFFDF7;color:#191919;font-family:-apple-system,BlinkMacSystemFont,sans-serif;text-align:center">'
  + '<div style="padding:24px"><p style="font-size:34px;margin:0 0 10px">📶</p>'
  + '<p style="font-size:16px;font-weight:800;margin:0 0 6px">연결이 끊겼어요</p>'
  + '<p style="font-size:13px;color:#8C6F60;margin:0">전파가 잡히면 다시 열어 주세요.</p></div></body></html>';

self.addEventListener('install', () => {
  // 새 워커가 준비되면 기다리지 않고 바로 교체한다.
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('message', event => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting();
});

// 캐시에 담아 둘 만한 것만 (HTML·CSS·JS·아이콘). 상품 사진처럼 큰 파일은 담지 않는다.
function worthCaching(request, url) {
  if (request.mode === 'navigate') return true;
  return /\.(css|js|webmanifest|png|svg|ico|woff2?)$/i.test(url.pathname);
}

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;

  let url;
  try { url = new URL(request.url); } catch (e) { return; }

  // 바깥 주소(애드센스·GA4·유튜브·쇼핑 링크 등)는 손대지 않고 브라우저에 그대로 맡긴다.
  if (url.origin !== self.location.origin) return;

  // 데이터·API·행사 목록은 늘 새로 받는다.
  if (/\.json$/i.test(url.pathname) || url.pathname.indexOf('/api/') === 0) return;

  // 동영상 일부 요청(range)은 캐시하면 안 된다.
  if (request.headers.has('range')) return;

  event.respondWith(networkFirst(request, url));
});

async function networkFirst(request, url) {
  try {
    // 화면은 브라우저 캐시도 건너뛰고 서버에서 새로 받는다 (행사 목록이 매일 바뀐다).
    const fresh = await fetch(request, request.mode === 'navigate' ? { cache: 'no-store' } : undefined);
    if (fresh && fresh.ok && worthCaching(request, url)) {
      const copy = fresh.clone();
      caches.open(CACHE).then(c => c.put(request, copy)).catch(() => {});
    }
    return fresh;
  } catch (e) {
    const hit = await caches.match(request, { ignoreSearch: true });
    if (hit) return hit;

    if (request.mode === 'navigate') {
      const home = await caches.match('/index.html', { ignoreSearch: true });
      if (home) return home;
      return new Response(OFFLINE_HTML, {
        status: 503,
        headers: { 'Content-Type': 'text/html; charset=utf-8' }
      });
    }
    return new Response('', { status: 504, statusText: 'offline' });
  }
}
