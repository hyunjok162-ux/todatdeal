/* 꿀딜 공유 도우미 (share-kit.js)
 * ─ 모든 페이지의 '카톡·링크 공유하기 / 링크 복사 / 이 페이지 공유' 버튼이 같은 방식으로 동작하게 한다.
 *
 *   1) 카카오톡 공유(Kakao.Share.sendDefault) — 되면 끝. 링크 카드(제목·설명·og-image URL·링크 버튼)만 보낸다.
 *      ※ 사진 파일(files)을 넘기는 곳은 없다. 이미지는 og-image 주소만 쓰고, 공유 내용은 항상 "링크 + 제목/설명"이다.
 *   2) 기기 공유창(navigator.share) — { title, text, url } 만 넘긴다(파일 없음).
 *        · 사용자가 창을 닫으면(AbortError) 아무것도 하지 않는다.
 *        · 그 밖의 실패(NotAllowedError·TypeError·DataError 등)는 바로 링크 복사로 넘어간다.
 *   3) 링크 복사 — navigator.clipboard.writeText → textarea + execCommand('copy')
 *        → 둘 다 막히면 글을 미리 채운 창(prompt)을 띄워 직접 복사하게 한다.
 *   4) 복사가 끝나면 토스트로 알려 준다 — "🔗 링크를 복사했어요! 카톡에 붙여넣기 하세요"
 */
(function () {
  'use strict';
  if (window.GGShare) return;

  var KAKAO_JS_KEY = '72cf5ac885325066be9043ef13df4e99';
  var SHARE_IMAGE = 'https://gguldeal.kr/og-image.png?v=6';
  var COPY_OK = '🔗 링크를 복사했어요! 카톡에 붙여넣기 하세요';

  /* ── 토스트 ─────────────────────────────────────────────── */
  var toastEl = null, toastTimer = null;
  function toast(msg, ms) {
    if (!msg) return;
    try {
      if (!toastEl || !toastEl.parentNode) {
        toastEl = document.createElement('div');
        toastEl.id = 'ggShareToast';
        toastEl.setAttribute('role', 'status');
        toastEl.setAttribute('aria-live', 'polite');
        toastEl.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);max-width:88vw;' +
          'padding:10px 16px;border-radius:999px;background:rgba(32,20,10,.95);color:#fff;' +
          'font-size:13px;font-weight:800;line-height:1.45;text-align:center;word-break:keep-all;' +
          'box-shadow:0 6px 20px rgba(0,0,0,.22);opacity:0;transition:opacity .2s;' +
          'pointer-events:none;z-index:2147482000';
        document.body.appendChild(toastEl);
      }
      toastEl.textContent = msg;
      toastEl.style.opacity = '1';
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { toastEl.style.opacity = '0'; }, ms || 2600);
    } catch (e) {}
  }

  /* ── 복사 ───────────────────────────────────────────────── */
  function legacyCopy(text) {
    var ta = null;
    try {
      ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      /* 화면 밖으로 밀지 않는다 — iOS·일부 웹뷰는 화면 밖 요소를 선택하지 못한다 */
      ta.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;padding:0;border:0;opacity:0.01;z-index:-1';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      try { ta.setSelectionRange(0, text.length); } catch (e) {}
      var ok = false;
      try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
      return !!ok;
    } catch (e) {
      return false;
    } finally {
      try { if (ta && ta.parentNode) ta.parentNode.removeChild(ta); } catch (e) {}
    }
  }

  function promptCopy(text) {
    try { window.prompt('복사가 막혔어요. 아래 글을 길게 눌러 복사해 주세요.', text); } catch (e) {}
  }

  /* 클립보드 API → execCommand → prompt. 클립보드/execCommand 로 복사되면 true */
  function copy(text) {
    if (!text) return Promise.resolve(false);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        return Promise.resolve(navigator.clipboard.writeText(text))
          .then(function () { return true; })
          .catch(function () {
            if (legacyCopy(text)) return true;
            promptCopy(text);
            return false;
          });
      } catch (e) { /* 아래로 */ }
    }
    if (legacyCopy(text)) return Promise.resolve(true);
    promptCopy(text);
    return Promise.resolve(false);
  }

  function copyWithToast(text, okMsg) {
    return copy(text).then(function (ok) {
      if (ok) toast(okMsg || COPY_OK);
      return ok;
    });
  }

  /* ── 카카오톡 공유 ──────────────────────────────────────── */
  function kakaoReady() {
    try {
      if (!window.Kakao) return false;
      if (!Kakao.isInitialized()) Kakao.init(KAKAO_JS_KEY);
      return !!(Kakao.isInitialized() && Kakao.Share && typeof Kakao.Share.sendDefault === 'function');
    } catch (e) { return false; }
  }

  /* 피드 카드 한 장 — 제목·설명·이미지(주소)·링크·버튼. url 이 없으면 링크 카드를 만들 수 없으니 false */
  function kakao(o) {
    if (!o || !o.url) return false;
    if (!kakaoReady()) return false;
    try {
      var url = o.url;
      var res = Kakao.Share.sendDefault({
        objectType: 'feed',
        content: {
          title: o.title || '꿀딜',
          description: o.desc || '',
          imageUrl: o.image || SHARE_IMAGE,
          link: { mobileWebUrl: url, webUrl: url }
        },
        buttons: [{ title: o.button || '꿀딜에서 보기', link: { mobileWebUrl: url, webUrl: url } }]
      });
      if (res && typeof res.catch === 'function') res.catch(function () {});
      return true;
    } catch (e) { return false; }
  }

  /* ── 기기 공유창 → 실패·미지원이면 링크 복사 ────────────── */
  function isAbort(err) {
    return !!err && (err.name === 'AbortError' || err.code === 20);
  }

  /* data 는 { title, text, url } 만 받는다. 파일(files)은 어떤 경우에도 넘기지 않는다. */
  function share(data, fallbackText) {
    var payload = {};
    if (data && data.title) payload.title = String(data.title);
    if (data && data.text) payload.text = String(data.text);
    if (data && data.url) payload.url = String(data.url);
    var fallback = fallbackText || payload.url || payload.text || '';
    if (typeof navigator.share !== 'function') {
      return copyWithToast(fallback).then(function (ok) { return ok ? 'copied' : 'failed'; });
    }
    var p;
    try {
      p = navigator.share(payload);
    } catch (err) {
      if (isAbort(err)) return Promise.resolve('cancelled');
      return copyWithToast(fallback).then(function (ok) { return ok ? 'copied' : 'failed'; });
    }
    return Promise.resolve(p).then(function () { return 'shared'; }).catch(function (err) {
      if (isAbort(err)) return 'cancelled';
      /* 공유창이 막혔거나(NotAllowedError 등) 실패하면 즉시 링크 복사로 넘어간다 */
      return copyWithToast(fallback).then(function (ok) { return ok ? 'copied' : 'failed'; });
    });
  }

  window.GGShare = {
    toast: toast,
    copy: copy,
    legacyCopy: legacyCopy,
    copyWithToast: copyWithToast,
    kakao: kakao,
    kakaoReady: kakaoReady,
    share: share,
    KAKAO_JS_KEY: KAKAO_JS_KEY,
    SHARE_IMAGE: SHARE_IMAGE,
    COPY_OK: COPY_OK
  };
})();
