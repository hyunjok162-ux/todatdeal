/* 꿀딜 — 홈 화면 앱(PWA)
 *  · /sw.js 서비스 워커 등록 (안드로이드 크롬 '앱 설치' 조건)
 *  · [data-pwa-install] 버튼은 늘 보인다(이미 홈 화면 앱으로 열고 있으면 숨긴다).
 *  · 누르면 — 크롬이 설치 창을 준비해 뒀으면(beforeinstallprompt) 그 창을 바로 띄우고,
 *    준비가 없으면(아이폰 사파리·카톡/스레드 안 브라우저 등) 어떻게 설치하는지 안내 창을 띄운다.
 */
(function () {
  'use strict';
  if (!/^https?:$/.test(location.protocol)) return;

  var standalone = (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches)
    || navigator.standalone === true
    || location.search.indexOf('homescreen=1') > -1;

  var UA = navigator.userAgent || '';
  var isIOS = /iPad|iPhone|iPod/.test(UA) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  var isAndroid = /Android/.test(UA);
  var isInApp = /KAKAOTALK|NAVER|DaumApps|Instagram|FBAN|FBAV|FB_IAB|Threads|Line\/|Twitter|everytime/i.test(UA);

  function buttons() {
    return Array.prototype.slice.call(document.querySelectorAll('[data-pwa-install]'));
  }
  function show() {
    if (standalone) return;
    buttons().forEach(function (b) { b.hidden = false; });
  }
  function hide() {
    buttons().forEach(function (b) { b.hidden = true; });
  }

  // ── 서비스 워커 ─────────────────────────────────────────────
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }

  // ── 설치 안내 창 ────────────────────────────────────────────
  var CSS = ''
    + '#ggul-pwa{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:flex-end;justify-content:center;'
    + 'background:rgba(20,12,0,.42);-webkit-backdrop-filter:blur(2px);backdrop-filter:blur(2px);'
    + 'font-family:-apple-system,BlinkMacSystemFont,"Pretendard","Apple SD Gothic Neo","Malgun Gothic",sans-serif;'
    + 'opacity:0;transition:opacity .16s ease}'
    + '#ggul-pwa[hidden]{display:none}'
    + '#ggul-pwa.on{opacity:1}'
    + '#ggul-pwa .gp-sheet{position:relative;width:100%;max-width:400px;background:#fff;color:#191919;border-radius:22px 22px 0 0;'
    + 'padding:14px 18px calc(18px + env(safe-area-inset-bottom));box-shadow:0 -8px 30px rgba(60,40,0,.20);'
    + 'transform:translateY(14px);transition:transform .18s ease;box-sizing:border-box}'
    + '#ggul-pwa.on .gp-sheet{transform:translateY(0)}'
    + '#ggul-pwa .gp-bar{width:40px;height:4px;border-radius:99px;background:#E6DED2;margin:0 auto 12px}'
    + '#ggul-pwa .gp-top{display:flex;align-items:flex-start;gap:10px}'
    + '#ggul-pwa .gp-emoji{font-size:26px;line-height:1.1}'
    + '#ggul-pwa h2{margin:0;font-size:17px;font-weight:900;letter-spacing:-.3px;line-height:1.3}'
    + '#ggul-pwa .gp-sub{margin:3px 0 0;font-size:12.5px;font-weight:600;color:#8A7A66;line-height:1.4;word-break:keep-all}'
    + '#ggul-pwa .gp-x{position:absolute;right:10px;top:10px;width:34px;height:34px;border:0;border-radius:50%;'
    + 'background:#F5F1E8;color:#6A5A44;font-size:16px;font-weight:900;cursor:pointer;line-height:1}'
    + '#ggul-pwa .gp-body{position:relative;margin-top:12px}'
    + '#ggul-pwa .gp-note{display:flex;gap:8px;align-items:flex-start;margin:0 0 12px;padding:10px 12px;border-radius:12px;'
    + 'background:#FFF7D6;border:1px solid #F3E3A2;font-size:12.5px;font-weight:700;color:#5A4700;line-height:1.45;word-break:keep-all}'
    + '#ggul-pwa .gp-row{display:flex;gap:10px;align-items:flex-start;padding:11px 12px;border-radius:14px;background:#FAF7F1;margin-bottom:8px}'
    + '#ggul-pwa .gp-row.hot{background:#FEE500;box-shadow:0 2px 10px rgba(190,150,0,.25)}'
    + '#ggul-pwa .gp-k{flex:0 0 auto;font-size:12px;font-weight:900;color:#7A6A52;background:#fff;border-radius:8px;padding:4px 8px;white-space:nowrap}'
    + '#ggul-pwa .gp-row.hot .gp-k{color:#3C2F00}'
    + '#ggul-pwa .gp-t{font-size:13px;font-weight:800;line-height:1.45;letter-spacing:-.2px;word-break:keep-all}'
    + '#ggul-pwa .gp-t b{font-weight:900}'
    + '#ggul-pwa .gp-actions{display:flex;gap:8px;margin-top:12px}'
    + '#ggul-pwa .gp-btn{flex:1;min-height:46px;border:0;border-radius:14px;font-family:inherit;font-size:13.5px;'
    + 'font-weight:900;letter-spacing:-.2px;cursor:pointer;-webkit-tap-highlight-color:transparent}'
    + '#ggul-pwa .gp-btn.ghost{flex:0 0 40%;background:#F1ECE3;color:#5A4A34}'
    + '#ggul-pwa .gp-btn.main{background:#191919;color:#FFE500}'
    + '#ggul-pwa .gp-btn:active{transform:translateY(1px)}'
    + '#ggul-pwa .gp-done{color:#0F9D58}'
    + '@media (prefers-color-scheme:dark){'
    + '#ggul-pwa .gp-sheet{background:#1D1B18;color:#F5F0E6}'
    + '#ggul-pwa .gp-sub{color:#A99C88}'
    + '#ggul-pwa .gp-x{background:#2C2925;color:#C9BDA9}'
    + '#ggul-pwa .gp-note{background:#2E2A16;border-color:#4A4423;color:#F0DF9A}'
    + '#ggul-pwa .gp-row{background:#262320}'
    + '#ggul-pwa .gp-k{background:#332F2A;color:#C0B49E}'
    + '#ggul-pwa .gp-btn.ghost{background:#2C2925;color:#D9CFBD}'
    + '#ggul-pwa .gp-btn.main{background:#FEE500;color:#191919}'
    + '}';

  var overlay = null;

  function ensureCss() {
    if (document.getElementById('ggul-pwa-style')) return;
    var s = document.createElement('style');
    s.id = 'ggul-pwa-style';
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).catch(function () { return legacyCopy(text); });
    }
    return legacyCopy(text);
  }
  function legacyCopy(text) {
    return new Promise(function (resolve) {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      } catch (e) { /* 복사가 막혀 있어도 안내는 그대로 */ }
      resolve();
    });
  }

  function sheetHtml() {
    var note = '';
    var rows = '';
    if (isInApp) {
      note = '<p class="gp-note"><span aria-hidden="true">💡</span>'
        + '<span>카톡·스레드 같은 <b>앱 안 브라우저</b>에서는 설치가 안 돼요. 먼저 <b>크롬(안드로이드)·사파리(아이폰)</b>로 열어 주세요.</span></p>';
    }
    var android = '<div class="gp-row' + (!isInApp && isAndroid ? ' hot' : '') + '">'
      + '<span class="gp-k">안드로이드</span>'
      + '<span class="gp-t">크롬에서 <b>오른쪽 위 ⋮</b> → <b>홈 화면에 추가</b></span></div>';
    var ios = '<div class="gp-row' + (!isInApp && isIOS ? ' hot' : '') + '">'
      + '<span class="gp-k">아이폰</span>'
      + '<span class="gp-t">사파리에서 <b>공유 □↑</b> → <b>홈 화면에 추가</b></span></div>';
    if (isIOS) { rows = ios + android; } else { rows = android + ios; }
    return ''
      + '<div class="gp-sheet" role="dialog" aria-modal="true" aria-labelledby="ggul-pwa-title">'
      + '<div class="gp-bar" aria-hidden="true"></div>'
      + '<button class="gp-x" type="button" data-gp-close aria-label="닫기">✕</button>'
      + '<div class="gp-body">'
      + '<div class="gp-top"><span class="gp-emoji" aria-hidden="true">📲</span>'
      + '<div><h2 id="ggul-pwa-title">꿀딜 앱으로 설치하기</h2>'
      + '<p class="gp-sub">홈 화면에 추가하면 앱처럼 한 번에 열려요.</p></div></div>'
      + note
      + rows
      + '<div class="gp-actions">'
      + '<button class="gp-btn ghost" type="button" data-gp-copy>주소 복사</button>'
      + '<button class="gp-btn main" type="button" data-gp-close>알겠어요</button>'
      + '</div></div></div>';
  }

  function closeGuide() {
    if (!overlay) return;
    var el = overlay;
    el.classList.remove('on');
    document.body.style.overflow = el.dataset.prevOverflow || '';
    window.setTimeout(function () {
      el.hidden = true;
      el.innerHTML = '';
    }, 180);
    document.removeEventListener('keydown', onKey, true);
  }

  function onKey(e) {
    if (e.key === 'Escape' || e.keyCode === 27) { e.preventDefault(); closeGuide(); }
  }

  function openGuide() {
    ensureCss();
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = 'ggul-pwa';
      overlay.hidden = true;
      document.body.appendChild(overlay);
    }
    overlay.dataset.prevOverflow = document.body.style.overflow || '';
    overlay.innerHTML = sheetHtml();
    overlay.hidden = false;
    document.body.style.overflow = 'hidden';
    // 다음 프레임에 켜야 슬라이드가 보인다.
    window.requestAnimationFrame(function () { overlay.classList.add('on'); });
    document.addEventListener('keydown', onKey, true);
    var closeBtn = overlay.querySelector('.gp-x');
    if (closeBtn) closeBtn.focus({ preventScroll: true });
  }

  function onOverlayClick(e) {
    var t = e.target;
    if (!t || !overlay) return;
    if (t.closest('[data-gp-close]')) { closeGuide(); return; }
    if (t.closest('[data-gp-copy]')) {
      var btn = t.closest('[data-gp-copy]');
      copyText(location.href.split('#')[0]).then(function () {
        btn.textContent = '복사 완료 ✓';
        btn.classList.add('gp-done');
        window.setTimeout(function () {
          btn.textContent = '주소 복사';
          btn.classList.remove('gp-done');
        }, 1800);
      });
      return;
    }
    if (t === overlay) closeGuide();
  }

  // ── 설치 버튼 ───────────────────────────────────────────────
  // <head>의 인라인 스크립트가 페이지 맨 처음부터 beforeinstallprompt 를 잡아
  // window.__pwaPrompt 에 담아 둔다. 이 파일은 defer 로 늦게 실행되므로,
  // 빠른 모바일 브라우저에서 신호를 놓치지 않도록 그 값을 먼저 물려받는다.
  var deferred = window.__pwaPrompt || null;

  window.addEventListener('beforeinstallprompt', function (e) {
    if (standalone) return;
    e.preventDefault();
    window.__pwaPrompt = e;
    deferred = e;
  });

  window.addEventListener('appinstalled', function () {
    standalone = true;
    deferred = null;
    window.__pwaPrompt = null;
    hide();
    closeGuide();
  });

  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-pwa-install]') : null;
    if (!btn) return;
    e.preventDefault();
    if (standalone) { hide(); return; }
    if (!deferred) { openGuide(); return; }
    var prompt = deferred;
    deferred = null;
    window.__pwaPrompt = null;
    try {
      prompt.prompt();
      if (prompt.userChoice && prompt.userChoice.then) {
        prompt.userChoice.then(function (r) {
          // 설치를 그만두면 다음에 누를 때 안내 창을 대신 보여 준다.
          if (r && r.outcome === 'accepted') { standalone = true; hide(); }
          else { deferred = null; }
        }).catch(function () {});
      }
    } catch (err) {
      openGuide();
    }
  });

  document.addEventListener('click', function (e) {
    if (!overlay || overlay.hidden) return;
    if (e.target && e.target.closest && e.target.closest('[data-pwa-install]')) return;
    onOverlayClick(e);
  });

  if (standalone) hide();
  document.addEventListener('DOMContentLoaded', show);
})();
