/* ─────────────────────────────────────────────────────────────
   꿀딜 재방문 기능 v2 — gguldeal.kr 적용판 (localStorage 전용, 서버·로그인 없음)
   index.html 의 </body> 바로 앞에 <script src="/ggul-visit.js"></script>

   gguldeal.kr 의 실제 화면 구조에 맞춰 고친 부분
   · 상품 목록은 index.html 안의 스크립트가 만든다 → window.__GGUL_ALL() 로 읽는다
     (배포본이 처음에 심어 둔 목록 + 매일 갈아끼우는 deals.json 이 모두 반영된 배열)
   · 목록과 필터는 사이트가 직접 그리므로, 왼쪽 필터는 사이트의 브랜드·행사 칩을 대신 눌러 준다.
     그래야 검색·정렬·더 보기로 목록이 다시 그려져도 필터와 개수가 어긋나지 않는다.
   · 상품명은 .deal-row 안 [data-copy] 값을 쓴다(브랜드 배지 글자가 섞이지 않는다).
   · 색은 사이트 변수(--card/--line/--ink/--sub/--coral)를 써서 다크 모드에서도 맞는다.

   첫 화면 순서: 요약 한 줄 → 절약액 → 오늘의 3개 → 최근 본 → 상품 그리드
   ───────────────────────────────────────────────────────────── */
(function () {
  'use strict';
  if (window.__GGUL_VISIT__) return;
  window.__GGUL_VISIT__ = true;

  var FAV_KEY    = 'today-food-deals:favs:v1';   /* 사이트가 이미 쓰는 찜 키 */
  var RECENT_KEY = 'ggul:recent:v1';
  var BRAND_KEY  = 'ggul:brand:v1';
  var FILTER_KEY = 'ggul:filter:v1';

  var CV = { CU: 1, GS25: 1, '7E': 1, E24: 1 };
  var BRAND_NAME = {
    CU: 'CU', GS25: 'GS25', '7E': '세븐일레븐', '7-Eleven': '세븐일레븐',
    E24: '이마트24', emart24: '이마트24'
  };

  function read(key, fallback) {
    try { var v = JSON.parse(localStorage.getItem(key)); return v == null ? fallback : v; }
    catch (e) { return fallback; }
  }
  function write(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {}
  }
  function won(n) { return Number(n || 0).toLocaleString('ko-KR') + '원'; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>\"]/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c];
    });
  }

  /* ── 사이트 데이터 읽기 ───────────────────────────────
     사이트의 ALL 배열은 { c: 브랜드, n: 이름, p: 가격, pr: 행사, u: 개당가 } 모양이다.
     여기서는 예전 패치가 기대하던 { brand_code, name, price, promo } 로 맞춰 쓴다. */
  function getData() {
    var raw = null;
    try { if (typeof window.__GGUL_ALL === 'function') raw = window.__GGUL_ALL(); } catch (e) {}
    if (!Array.isArray(raw) || !raw.length) return null;
    var out = [];
    for (var i = 0; i < raw.length; i++) {
      var it = raw[i];
      if (!it) continue;
      var code = it.brand_code || it.brand || it.c;
      if (!CV[code]) continue;                       /* 편의점 4사 상품만 */
      var name = it.name || it.n || '';
      if (!name) continue;
      out.push({
        brand_code: code,
        name: name,
        price: Number(it.price != null ? it.price : it.p) || 0,
        promo: it.promo || it.pr || ''
      });
    }
    return out.length ? { items: out } : null;
  }
  function norm(s) { return String(s || '').replace(/\s+/g, '').toLowerCase(); }
  function unitPrice(price, promo) {
    var p = Number(price) || 0;
    if (!p) return 0;
    if (promo === '1+1') return Math.round(p * 0.5);
    if (promo === '2+1') return Math.round(p * 2 / 3);
    return 0;
  }

  /* ── 공통 카드 스타일 (사이트 변수 사용 → 다크 모드 대응) ── */
  var BOX = 'background:var(--card,#fff);border:1px solid var(--line,#EEE);border-radius:16px;padding:14px 16px;';
  var H = 'font-size:13px;font-weight:800;color:var(--sub,#8A7566);margin:0 0 8px;';
  var INK = 'var(--ink,#3E2F26)';
  var SUB = 'var(--sub,#A08D80)';
  var ACCENT = 'var(--coral,#E4572E)';
  var SOFT_BG = 'var(--bg,#FAF6F2)';
  var SOFT_LINE = 'var(--line,#EFE6DD)';

  /* ── 1. 요약 한 줄: 지금 행사 중인 상품 N개 ────────── */
  function summaryLine() {
    var data = getData();
    if (!data || !data.items.length) return null;
    var el = document.createElement('div');
    el.id = 'ggul-summary';
    el.style.cssText = BOX + 'display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;';
    el.innerHTML =
      '<div style="font-size:15px;font-weight:900;color:' + INK + ';">지금 진행 중인 행사 <b style="color:' + ACCENT + ';">' +
        Number(data.items.length).toLocaleString('ko-KR') + '개</b></div>' +
      '<div style="font-size:12px;color:' + SUB + ';">편의점 4사 · 1+1 / 2+1</div>';
    return el;
  }

  /* ── 2. 오늘의 꿀딜 3개 (편의점·행사유형·실구매가) ──── */
  function todaySeed() {
    var d = new Date();
    return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();
  }
  function seededPick(arr, n, seed) {
    var out = [], used = {}, s = seed | 0;
    while (out.length < n && out.length < arr.length) {
      /* 32비트 곱셈으로 정수 난수열을 만든다(부동소수 오차로 인덱스가 깨지지 않게) */
      s = (Math.imul(s, 1103515245) + 12345) >>> 0;
      var idx = s % arr.length;
      if (used[idx]) { s = (s + 1) >>> 0; continue; }
      used[idx] = 1;
      if (arr[idx]) out.push(arr[idx]);
    }
    return out;
  }
  function todayCombo() {
    var data = getData();
    if (!data || data.items.length < 3) return null;
    var pool = data.items.filter(function (i) {
      return (i.promo === '1+1' || i.promo === '2+1') && Number(i.price) > 0 && Number(i.price) <= 6000;
    });
    if (pool.length < 3) pool = data.items;
    var picks = seededPick(pool, 3, todaySeed());

    var rows = picks.map(function (i) {
      var b = BRAND_NAME[i.brand_code] || i.brand_code;
      var qUrl = '?q=' + encodeURIComponent(i.name);
      return '<a class="ggul-pick" href="' + qUrl + '" data-q="' + esc(i.name) + '" style="display:flex;align-items:baseline;gap:6px;' +
        'background:' + SOFT_BG + ';border:1px solid ' + SOFT_LINE + ';border-radius:10px;padding:7px 10px;' +
        'color:' + INK + ';font-size:13px;text-decoration:none;cursor:pointer;">' +
        '<b style="color:' + ACCENT + ';font-size:11px;flex:none;">' + esc(b) + '</b>' +
        '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + esc(i.name) + '</span>' +
        '<span style="color:' + SUB + ';font-size:12px;margin-left:auto;flex:none;">' +
          esc(i.promo) + ' · 개당 ' + won(unitPrice(i.price, i.promo)) + ' ›</span></a>';
    }).join('');

    var el = document.createElement('div');
    el.id = 'ggul-today';
    el.style.cssText = BOX;
    el.innerHTML = '<div style="' + H + '"><span style="color:' + ACCENT + ';">오늘의 꿀딜 3개</span></div>' +
      '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:8px 10px;">' +
      rows + '</div>' +
      '<div style="font-size:11px;color:' + SUB + ';margin-top:4px;">매일 자정에 바뀝니다.</div>';
    return el;
  }

  /* ── 3. 절약액 카운터 (기존 ⭐찜 키를 그대로 읽음) ──── */
  function favouriteItems() {
    var data = getData(); if (!data) return [];
    var favs = read(FAV_KEY, []);
    if (!Array.isArray(favs) || !favs.length) return [];
    var set = {};
    favs.forEach(function (k) { set[String(k)] = 1; });
    return data.items.filter(function (i) {
      return set[i.brand_code + '|' + norm(i.name)];
    });
  }
  function savingsBanner() {
    var items = favouriteItems();
    if (!items.length) return null;
    var total = items.reduce(function (s, i) {
      return s + Math.round((Number(i.price) || 0) / (i.promo === '2+1' ? 3 : 2));
    }, 0);
    var el = document.createElement('div');
    el.id = 'ggul-savings';
    el.style.cssText = 'background:var(--amber-soft,#FFF3EC);border:1px solid var(--line,#FFD5C2);' +
      'border-radius:16px;padding:12px 16px;font-size:13px;color:' + INK + ';font-weight:700;' +
      'display:flex;align-items:center;gap:8px;flex-wrap:wrap;';
    el.innerHTML = '<span>⭐ 찜한 상품 <b>' + items.length + '개</b>로 이번 달 <b>' + won(total) +
      '</b> 아낄 수 있어요.</span>' +
      '<a href="#dealList" style="color:' + ACCENT + ';text-decoration:underline;margin-left:auto;">찜만 보기</a>';
    return el;
  }
  /* 찜을 누를 때 이미 떠 있는 배너는 그 자리에서 숫자만 새로 계산한다 */
  function refreshSavings() {
    var cur = document.getElementById('ggul-savings');
    if (!cur) return;
    var next = savingsBanner();
    if (next) cur.parentNode.replaceChild(next, cur);
    else cur.parentNode.removeChild(cur);
  }

  /* ── 4. 최근 본 상품 ──────────────────────────────── */
  function pushRecent(name) {
    if (!name) return;
    var list = read(RECENT_KEY, []);
    if (!Array.isArray(list)) list = [];
    list = list.filter(function (n) { return n !== name; });
    list.unshift(name);
    write(RECENT_KEY, list.slice(0, 20));
  }
  function recentStrip() {
    var list = read(RECENT_KEY, []);
    if (!Array.isArray(list) || list.length < 3) return null;
    var chips = list.slice(0, 10).map(function (n) {
      return '<span style="display:inline-block;background:' + SOFT_BG + ';border:1px solid ' + SOFT_LINE + ';' +
        'border-radius:999px;padding:5px 10px;margin:4px 4px 0 0;font-size:12px;color:' + INK + ';">' +
        esc(n) + '</span>';
    }).join('');
    var el = document.createElement('div');
    el.id = 'ggul-recent';
    el.style.cssText = BOX;
    el.innerHTML = '<div style="' + H + '">최근 본 상품</div>' + chips;
    return el;
  }
  function refreshRecent() {
    var cur = document.getElementById('ggul-recent');
    if (!cur) return;                       /* 없으면 다음 방문 때 새로 만든다 */
    var next = recentStrip();
    if (!next) return;
    cur.parentNode.replaceChild(next, cur);
  }

  /* ── 5. 동네 브랜드 고정 안내 ─────────────────────── */
  function brandPinnedHint() {
    var b = read(BRAND_KEY, null);
    if (!b) return null;
    var el = document.createElement('div');
    el.id = 'ggul-brand';
    el.style.cssText = 'font-size:12px;color:' + SUB + ';padding:0 4px;';
    el.textContent = '내 브랜드: ' + (BRAND_NAME[b] || b) + ' — 목록 상단에 먼저 보여드려요.';
    return el;
  }

  /* ── 6. 좌측 필터 사이드바 ────────────────────────────
     사이트가 이미 가진 브랜드 칩(#brandChips)·행사 칩(#promoChips)을 대신 눌러 필터를 건다.
     그래야 사이트가 목록을 다시 그려도(검색·정렬·더 보기) 필터가 유지되고 개수도 맞는다. */
  var BRAND_FILTERS = [
    { label: 'GS25',       code: 'GS25' },
    { label: 'CU',         code: 'CU' },
    { label: '세븐일레븐', code: '7E' },
    { label: '이마트24',   code: 'E24' }
  ];
  var PROMO_FILTERS = [
    { label: '1+1', code: '1+1' },
    { label: '2+1', code: '2+1' }
  ];
  var FILT = { brand: null, promo: null };

  function chipSel(kind, code) {
    return kind === 'brand'
      ? '#brandChips .chip[data-b="' + code + '"]'
      : '#promoChips .chip[data-p="' + code + '"]';
  }
  function clickChip(kind, code) {
    var el = document.querySelector(chipSel(kind, code));
    if (!el) return false;
    el.click();
    return true;
  }
  function applyToSite() {
    clickChip('brand', FILT.brand == null ? 'all' : BRAND_FILTERS[FILT.brand].code);
    clickChip('promo', FILT.promo == null ? 'all' : PROMO_FILTERS[FILT.promo].code);
  }

  /* 사이트 쪽 칩을 눌렀을 때(또는 위쪽 요약 카드로 브랜드를 골랐을 때) 사이드바도 같은 상태로 맞춘다 */
  function syncFromSite() {
    var bHost = document.getElementById('brandChips');
    var pHost = document.getElementById('promoChips');
    var bOn = bHost && bHost.querySelector('.chip.on');
    var pOn = pHost && pHost.querySelector('.chip.on');
    var b = bOn ? bOn.getAttribute('data-b') : null;
    var p = pOn ? pOn.getAttribute('data-p') : null;
    FILT = { brand: null, promo: null };
    BRAND_FILTERS.forEach(function (f, i) { if (f.code === b) FILT.brand = i; });
    PROMO_FILTERS.forEach(function (f, i) { if (f.code === p) FILT.promo = i; });
    refreshUI();   /* 저장은 사용자가 직접 고를 때만 — 지난번 필터 복원용 값을 덮어쓰지 않는다 */
  }

  function countText() {
    var line = document.getElementById('countLine');
    if (!line) return '';
    var m = (line.textContent || '').match(/([\d,]+)\s*개/);
    return m ? m[1] + '개' : '';
  }

  function refreshUI() {
    var cnt = document.getElementById('ggul-fcount');
    if (cnt) cnt.textContent = countText();
    var reset = document.getElementById('ggul-freset');
    if (reset) reset.style.display = (FILT.brand != null || FILT.promo != null) ? 'inline-block' : 'none';
    Array.prototype.forEach.call(document.querySelectorAll('.ggul-fbtn'), function (b) {
      var kind = b.getAttribute('data-kind');
      var i = b.getAttribute('data-i');
      var on = (kind === 'brand' && String(FILT.brand) === i) ||
               (kind === 'promo' && String(FILT.promo) === i);
      b.style.background = on ? 'var(--amber-soft,#FFE8DC)' : SOFT_BG;
      b.style.borderColor = on ? ACCENT : SOFT_LINE;
      b.style.color = on ? ACCENT : INK;
    });
  }

  function btn(kind, i, label) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'ggul-fbtn';
    b.setAttribute('data-kind', kind);
    b.setAttribute('data-i', i);
    b.textContent = label;
    b.style.cssText = 'cursor:pointer;font:inherit;font-size:12px;font-weight:700;padding:6px 10px;' +
      'margin:0 2px 4px 0;border-radius:999px;border:1px solid ' + SOFT_LINE + ';background:' + SOFT_BG + ';color:' + INK + ';';
    b.addEventListener('click', function () {
      var cur = FILT[kind];
      FILT[kind] = (String(cur) === String(i)) ? null : Number(i);
      write(FILTER_KEY, FILT);
      applyToSite();
      refreshUI();
    });
    return b;
  }

  function buildSide() {
    var wrap = document.querySelector('.wrap') || document.querySelector('main');
    if (!wrap || wrap.querySelector('.side')) return;
    if (!document.querySelector('#brandChips .chip[data-b="CU"]')) return;   /* 사이트 필터 칩이 없으면 만들지 않음 */

    var side = document.createElement('aside');
    side.className = 'side';

    var head = document.createElement('div');
    head.style.cssText = H + 'margin-bottom:6px;';
    head.innerHTML = '필터 <span id="ggul-fcount" style="color:' + ACCENT + ';"></span>';

    var reset = document.createElement('button');
    reset.type = 'button';
    reset.id = 'ggul-freset';
    reset.textContent = '초기화';
    reset.style.cssText = 'display:none;cursor:pointer;font:inherit;font-size:11px;font-weight:700;' +
      'padding:3px 8px;border-radius:999px;border:1px solid ' + SOFT_LINE + ';background:' + SOFT_BG + ';color:' + ACCENT + ';float:right;';
    reset.addEventListener('click', function () {
      FILT = { brand: null, promo: null };
      write(FILTER_KEY, FILT);
      applyToSite();
      refreshUI();
    });

    var g1 = document.createElement('div');
    g1.style.cssText = 'clear:both;font-size:11px;font-weight:800;color:' + SUB + ';margin:10px 0 4px;';
    g1.textContent = '편의점';
    BRAND_FILTERS.forEach(function (b, i) { g1.appendChild(btn('brand', i, b.label)); });

    var g2 = document.createElement('div');
    g2.style.cssText = 'font-size:11px;font-weight:800;color:' + SUB + ';margin:10px 0 4px;';
    g2.textContent = '행사 유형';
    PROMO_FILTERS.forEach(function (p, i) { g2.appendChild(btn('promo', i, p.label)); });

    var saved = read(FILTER_KEY, null);
    var last = null;
    if (saved && (saved.brand != null || saved.promo != null)) {
      var lb = saved.brand != null && BRAND_FILTERS[saved.brand] ? BRAND_FILTERS[saved.brand].label : '';
      var lp = saved.promo != null && PROMO_FILTERS[saved.promo] ? PROMO_FILTERS[saved.promo].label : '';
      last = document.createElement('button');
      last.type = 'button';
      last.style.cssText = 'display:block;width:100%;text-align:left;cursor:pointer;font:inherit;' +
        'font-size:12px;font-weight:700;margin-top:12px;padding:8px 10px;border-radius:12px;' +
        'border:1px dashed ' + SOFT_LINE + ';background:var(--card,#FFFDFB);color:' + INK + ';';
      last.textContent = '지난번 필터 적용 · ' + (lb + ' ' + lp).trim();
      last.addEventListener('click', function () {
        FILT = { brand: saved.brand, promo: saved.promo };
        write(FILTER_KEY, FILT);
        applyToSite();
        refreshUI();
        last.style.display = 'none';
      });
    }

    side.appendChild(head);
    side.appendChild(reset);
    side.appendChild(g1);
    side.appendChild(g2);
    if (last) side.appendChild(last);

    wrap.insertBefore(side, wrap.firstChild);
    wrap.classList.add('has-side');
    syncFromSite();               /* 지금 사이트가 걸고 있는 필터 상태를 그대로 보여 준다 */
  }

  /* ── 7. 첫 화면 배치 ───────────────────────────────
        요약 한 줄 → 절약액 → 오늘의 3개 → 최근 본 → 그 아래 상품 그리드가 바로 이어지게 */
  function mount() {
    var wrap = document.querySelector('.wrap') || document.querySelector('main');
    if (!wrap) return;
    var anchor = wrap.querySelector('.deal-list');
    var stats = wrap.querySelector('.stats');

    function add(el, before) {
      if (!el) return;
      /* 기준 요소(.stats·.deal-list)는 .wrap 의 자손이라, 그 부모에 끼워 넣어야 한다
         (insertBefore 는 기준 노드가 대상의 직접 자식일 때만 동작한다) */
      var ref = before || anchor;
      if (ref && ref.parentNode) ref.parentNode.insertBefore(el, ref);
      else wrap.appendChild(el);
    }

    try {
      add(summaryLine(), stats);
      add(savingsBanner());
      add(todayCombo());
      add(recentStrip());
      add(brandPinnedHint());
    } catch (e) { try { window.__GGUL_ERR = String((e && e.message) || e); } catch (_) {} }
    /* 상품 목록이 늦게 그려지는 경우를 대비해 몇 번 더 시도합니다 */
    var tries = 0;
    (function trySide() {
      try { buildSide(); } catch (e) {}
      if (!document.querySelector('.side') && tries++ < 6) setTimeout(trySide, 700);
    })();
  }

  /* 상품 줄을 누르면 '최근 본 상품'에 기록 ([data-copy] = 브랜드 빼고 상품명) */
  document.addEventListener('click', function (ev) {
    var t = ev.target;
    if (!t || !t.closest) return;
    var pick = t.closest('.ggul-pick');
    if (pick) {
      var qName = pick.getAttribute('data-q') || '';
      var box = document.getElementById('cvsSearch');
      if (qName && box) {
        ev.preventDefault();
        box.value = qName;
        box.dispatchEvent(new Event('input', { bubbles: true }));
        var list = document.getElementById('dealList') || box;
        if (list && list.scrollIntoView) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
        return;
      }
    }
    var row = t.closest('.deal-row');
    if (row) {
      var el = row.querySelector('[data-copy]');
      var name = el ? (el.getAttribute('data-copy') || el.textContent) : '';
      name = String(name || '').trim();
      if (name && name.length < 60) { pushRecent(name); refreshRecent(); }
    }
    /* ⭐ 찜을 누르면 절약액 배너를 그 자리에서 다시 계산한다 */
    if (t.closest('.fav-btn')) setTimeout(refreshSavings, 0);
    /* 사이트 쪽 필터를 누르면 사이드바 상태도 맞춘다 */
    if (t.closest('#brandChips .chip, #promoChips .chip, #stats .stat, #catChips .chip')) {
      setTimeout(syncFromSite, 0);
    }
  }, true);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { setTimeout(mount, 400); });
  } else {
    setTimeout(mount, 400);
  }
})();
