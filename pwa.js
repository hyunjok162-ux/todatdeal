/* 꿀딜 — 홈 화면 앱(PWA)
 *  · /sw.js 서비스 워커 등록 (안드로이드 크롬 '앱 설치' 조건)
 *  · 크롬이 설치를 제안하면(beforeinstallprompt) data-pwa-install 버튼을 드러내고,
 *    누르면 그 설치 창을 그대로 띄운다. 아이폰은 이 이벤트가 없어서 버튼 없이 안내만 쓴다.
 */
(function () {
  'use strict';
  if (!/^https?:$/.test(location.protocol)) return;

  var installed = (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches)
    || navigator.standalone === true;

  function buttons() {
    return Array.prototype.slice.call(document.querySelectorAll('[data-pwa-install]'));
  }

  // ── 서비스 워커 ─────────────────────────────────────────────
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }

  // ── 설치 버튼 ───────────────────────────────────────────────
  var deferred = null;

  function show() {
    if (installed || !deferred) return;
    buttons().forEach(function (b) { b.hidden = false; });
  }

  function hide() {
    buttons().forEach(function (b) { b.hidden = true; });
  }

  window.addEventListener('beforeinstallprompt', function (e) {
    if (installed) return;
    e.preventDefault();
    deferred = e;
    show();
  });

  window.addEventListener('appinstalled', function () {
    installed = true;
    deferred = null;
    hide();
  });

  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-pwa-install]') : null;
    if (!btn) return;
    e.preventDefault();
    if (!deferred) return;
    var prompt = deferred;
    deferred = null;
    hide();
    try {
      prompt.prompt();
      if (prompt.userChoice && prompt.userChoice.then) {
        prompt.userChoice.then(function (r) {
          // 설치를 그만두면 다음 방문에 크롬이 다시 제안할 때 버튼을 다시 보여 준다.
          if (r && r.outcome === 'dismissed') deferred = null;
        }).catch(function () {});
      }
    } catch (err) { /* 설치 창을 못 띄워도 화면은 그대로 */ }
  });

  if (installed) hide();
  document.addEventListener('DOMContentLoaded', show);
})();
