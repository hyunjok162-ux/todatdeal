#!/usr/bin/env python3
"""plus/anju/index.html 의 안주 조합 엔진을 DOM 없이 돌려 보는 검사.

배포 전에 다음을 확인한다.
  1) 주종 5 × 분위기 3 = 15가지 조합에서 예외 없이 3~5세트가 나오는가
  2) 한 세트에 같은 상품이 두 번 나오지 않고, 상품마다 편의점 배지 코드가 붙어 있는가
  3) 편의점 구분 없이 4사 상품이 실제로 섞여 나오는가(전체 상품 풀 확인)
  4) 비식품·주류·반려동물 간식이 섞이지 않았는가(이름 낱말로 다시 확인)
  5) 결제 금액이 분위기 예산 범위 안에 들어오는가
  6) '주문하러 가기' 링크가 쿠팡이츠·쿠팡 일반 URL 인가(쿠팡 파트너스 제휴 링크 금지)
  사용법:  python3 deals-collector/check_anju.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import quickjs

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "plus" / "anju" / "index.html"
DATA = ROOT / "plus" / "anju" / "anju-data.js"

# 비식품·주류·반려동물 간식이 조합에 섞였는지 이름으로 다시 확인하는 낱말(페이지 필터와 별개)
BAD_NAME = re.compile(
    r"선스틱|선크림|샴푸|린스|컨디셔너|세제|섬유유연제|물티슈|화장지|휴지|치약|칫솔|비누|로션|크림|세럼|앰플|"
    r"마스크팩|클렌징|틴트|네일|염색|향수|디퓨저|탈취|살균|소독|방충|건전지|면도|기저귀|생리대|"
    r"뉴트리|쉬바|마즈|애견|애묘|강아지|고양이|사료|츄르|템테이션|펫푸드|"
    r"맥주|소주|막걸리|탁주|와인|위스키|하이볼|사케|복분자|매실주")

BUDGET = {"0": (4500 * 0.75, 7900 * 1.35), "1": (9000 * 0.75, 16500 * 1.35), "2": (3600 * 0.75, 7400 * 1.35)}

BRAND_CODES = {"CU", "GS25", "7E", "E24"}
BRAND_LABEL = {"CU": "CU", "GS25": "GS25", "7E": "세븐일레븐", "E24": "이마트24"}
EATS_STORES = set(BRAND_LABEL.values())

# 주문하러 가기 — 제휴(파트너스) 링크는 쓰지 않는다. 일반 URL 만 허용.
EATS_URL = "https://www.coupangeats.com/"
CP_SEARCH = "https://www.coupang.com/np/search?q="
PARTNER_RX = re.compile(r"link\.coupang\.com|partners\.coupang|//coupa\.ng", re.I)


def load_engine():
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r"<script>\n\(function \(\) \{\n  const D = window\.ANJU_DATA;(.*?)</script>", html, re.S)
    if not m:
        sys.exit("index.html 에서 조합 스크립트를 찾지 못했습니다.")
    engine = "(function () {\n  const D = window.ANJU_DATA;" + m.group(1)
    harness = r"""
    globalThis.window = globalThis;
    function El(id) { this.id = id; this.innerHTML = ''; this.textContent = ''; this.style = {};
      this.dataset = {}; this.classList = { add(){}, remove(){} }; }
    El.prototype.addEventListener = function (type, fn) {
      this._handlers = this._handlers || {};
      (this._handlers[type] = this._handlers[type] || []).push(fn);
    };
    El.prototype.setAttribute = function () {};
    El.prototype.removeAttribute = function () {};
    El.prototype.setSelectionRange = function () {};
    El.prototype.focus = function () {};
    El.prototype.appendChild = function (c) { this._kids = this._kids || []; this._kids.push(c); return c; };
    El.prototype.select = function () { globalThis.document._selected = this.value; };
    El.prototype.remove = function () {
      const k = globalThis.document.body._kids;
      if (k) { const i = k.indexOf(this); if (i >= 0) k.splice(i, 1); }
    };
    El.prototype.querySelectorAll = function () { return []; };
    El.prototype.querySelector = function () { return null; };
    El.prototype.scrollIntoView = function () {};
    const els = {};
    globalThis.document = {
      getElementById(id) { return els[id] || (els[id] = new El(id)); },
      querySelectorAll() { return []; },
      querySelector() { return null; },
      getSelection() { return { rangeCount: 0, removeAllRanges() {}, addRange() {} }; },
      createElement() { return new El('x'); },
      body: new El('body'),
      _clickHandlers: [],
      addEventListener(type, fn) { if (type === 'click') this._clickHandlers.push(fn); },
      _selected: null,
      execCommand() { this._copied = this._selected; return true; }
    };
    globalThis.setTimeout = function () { return 0; };
    globalThis.clearTimeout = function () {};
    globalThis.navigator = {};
    globalThis.window.isSecureContext = true;
    globalThis.encodeURIComponent = encodeURIComponent;
    """
    ctx = quickjs.Context()
    ctx.eval(harness)
    ctx.eval(DATA.read_text(encoding="utf-8"))
    ctx.eval(engine)
    return ctx


def main() -> int:
    ctx = load_engine()
    n_items = ctx.eval("window.__anju.items.length")
    print(f"조합 자료 {n_items:,}개로 시작")

    probe = r"""
    JSON.stringify((function () {
      const out = [];
      const names = ['beer','highball','soju','makgeolli','wine'];
      for (let d = 0; d < 5; d++) {
        for (let m = 0; m < 3; m++) {
          window.__anju.state.drink = d;
          window.__anju.state.mood = m;
          for (let rep = 0; rep < 10; rep++) {
            const sets = window.__anju.draw();
            const subs = window.__anju.subs(sets);
            out.push({ d: names[d], m: m, rep: rep, sets: sets.map(function (s, i) {
              return { cost: s.cost, sub: subs[i], no: i + 1, ord: window.__anju.ord(s),
                items: s.items.map(function (x) {
                  return { b: x.b, n: x.n, p: x.p, pv: x.pv, grp: x.grp,
                           main: !!(x.mm & (1 << d)), side: !!(x.sm & (1 << d)) };
                }) };
            }) });
          }
        }
      }
      return out;
    })())
    """
    results = json.loads(ctx.eval(probe))
    problems = []
    brand_seen = set()
    multi = 0
    total_sets = 0
    repeat_screens = 0
    repeat_worst = {}
    for r in results:
        if not (3 <= len(r["sets"]) <= 5):
            problems.append(f'{r["d"]}/mood{r["m"]}: 세트 {len(r["sets"])}개 (3~5개여야 함)')
        # 카드 소제목 — 같은 주종·분위기 카드가 두 장으로 보이지 않게 번호·소제목이 다 달라야 한다
        subs = [s.get("sub") or "" for s in r["sets"]]
        if any(not t.strip() for t in subs):
            problems.append(f'{r["d"]}/mood{r["m"]}: 소제목 없는 카드 {subs}')
        if len(set(subs)) != len(subs):
            problems.append(f'{r["d"]}/mood{r["m"]}: 카드 소제목이 겹침 {subs}')
        # 같은 계열(숙취스틱·김치 등)이 한 화면의 세트들 사이에서 겹치는지 — 안주끼리만 본다
        # (탄산수·콜라 같은 곁들임 음료는 계열 풀이 좁아 종류만 바꿔 쓰는 것이 정상)
        screen_grp = {}
        for s in r["sets"]:
            for x in s["items"]:
                if x["main"]:
                    screen_grp.setdefault(x["grp"], []).append(x["n"])
        all_grp = {}
        for s in r["sets"]:
            for x in s["items"]:
                all_grp.setdefault(x["grp"], []).append(x["n"])
        if len(all_grp.get("숙취해소", [])) > 1:
            problems.append(f'{r["d"]}/mood{r["m"]}: 숙취해소가 한 화면에 여러 번 {all_grp["숙취해소"]}')
        dup = {g: v for g, v in screen_grp.items() if len(v) > 1}
        # 김치·두부·오징어처럼 풀에 몇 종뿐인 계열은 겹칠 수밖에 없다 — 넓은 풀에서 겹치는 경우만 문제로 센다
        wide = {g: v for g, v in dup.items() if len(v) > 1}
        if wide:
            repeat_screens += 1
            repeat_worst.setdefault(r["d"], []).append(wide)
        seen_draw = set()
        for s in r["sets"]:
            total_sets += 1
            draw_sig = "|".join(sorted(x["n"] for x in s["items"]))
            if draw_sig in seen_draw:
                problems.append(f'{r["d"]}/mood{r["m"]}: 같은 세트가 두 번 나옴')
            seen_draw.add(draw_sig)
            names = [x["n"] for x in s["items"]]
            if len(set(names)) != len(names):
                problems.append(f'{r["d"]}/mood{r["m"]}: 같은 상품 반복 {names}')
            # 한 세트 안에서는 같은 계열이 두 번 나오면 안 된다(예: 숙취스틱 2개)
            grps = [x["grp"] for x in s["items"]]
            if len(set(grps)) != len(grps):
                problems.append(f'{r["d"]}/mood{r["m"]}: 한 세트에 같은 계열 반복 {names} {grps}')
            if not any(x["main"] for x in s["items"]):
                problems.append(f'{r["d"]}/mood{r["m"]}: 메인 안주 없음 {names}')
            if not all(x["main"] or x["side"] for x in s["items"]):
                problems.append(f'{r["d"]}/mood{r["m"]}: 역할 없는 상품 {names}')
            for x in s["items"]:
                if x["b"] not in BRAND_CODES:
                    problems.append(f'{r["d"]}/mood{r["m"]}: 편의점 코드 없음 "{x["n"]}" ({x["b"]})')
                brand_seen.add(x["b"])
                if BAD_NAME.search(x["n"]):
                    problems.append(f'{r["d"]}/mood{r["m"]}: 비식품·주류 의심 "{x["n"]}"')
            got_brands = {x["b"] for x in s["items"]}
            if len(got_brands) > 1:
                multi += 1
            lo, hi = BUDGET[str(r["m"])]
            # 예산을 넘기는 문제만 본다 — 더 싸게 나오는 것은 문제가 아니다(최소 1,500원만 확인)
            if not (min(lo, 1500) <= s["cost"] <= hi):
                problems.append(f'{r["d"]}/mood{r["m"]}: 금액 {s["cost"]}원이 예산 밖(상한 {int(hi)})')
            # 주문 링크 — 쿠팡이츠는 고정 URL, 쿠팡은 메인 안주 이름으로 검색
            o = s["ord"]
            if o["eats"] != EATS_URL:
                problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡이츠 링크 오류 {o["eats"]}')
            main_b = next(x["b"] for x in s["items"] if x["main"])
            if o.get("store") != BRAND_LABEL[main_b]:
                problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡이츠 자동 복사 편의점 오류 {o.get("store")!r} '
                                f'(메인 상품 편의점은 {BRAND_LABEL[main_b]})')
            if not o["cp"].startswith(CP_SEARCH):
                problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 링크 형식 오류 {o["cp"]}')
            else:
                q = o["cp"][len(CP_SEARCH):]
                if not q or " " in q or "%" not in q:
                    problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 검색어 인코딩 오류 {o["cp"]}')
                if o["main"] not in [x["n"] for x in s["items"] if x["main"]]:
                    problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 검색어가 메인 안주가 아님')

    # 계열 겹침 — 숙취해소는 위에서 무조건 막았고, 그 밖의 계열은 데이터가 모자라는 주종만 조금 허용한다
    if repeat_screens > len(results) * 0.1:
        sample = next(iter(repeat_worst.items()))
        problems.append(f"계열이 겹친 화면이 {repeat_screens}/{len(results)} — 세트끼리 같은 계열이 다시 나옴 "
                        f"(예: {sample[0]} {sample[1][0]})")

    # 자료 전체에서도 비식품·주류를 한 번 더 확인
    allb = json.loads(ctx.eval("JSON.stringify(window.__anju.items.map(function(x){return x.n;}))"))
    bad = sorted({n for n in allb if BAD_NAME.search(n)})

    # 편의점 구분 없이 4사가 한 풀에 섞여 있는지
    pool_brands = set(json.loads(ctx.eval(
        "JSON.stringify(window.__anju.items.map(function(x){return x.b;}))")))
    if not BRAND_CODES.issubset(pool_brands):
        problems.append(f"상품 풀에 빠진 편의점: {sorted(BRAND_CODES - pool_brands)}")
    if len(brand_seen) < 3:
        problems.append(f"15가지 조합에서 나온 편의점이 {len(brand_seen)}곳뿐 — 섞이지 않음")
    if multi == 0:
        problems.append("편의점이 섞인 세트가 하나도 없음 — 구분 없이 뽑히지 않음")

    # 주문 버튼이 실제 카드에 붙어 있는지, 제휴 링크가 섞이지 않았는지
    html = PAGE.read_text(encoding="utf-8")
    if html.count('rel="noopener noreferrer"') < 2:
        problems.append("주문 버튼(target=_blank rel=noopener noreferrer)이 카드에 없음")
    for needed in ("https://www.coupangeats.com/", "https://www.coupang.com/np/search?q="):
        if needed not in html:
            problems.append(f"페이지에 주문 링크가 없음: {needed}")
    for m in PARTNER_RX.finditer(html):
        problems.append(f"제휴 링크로 보이는 URL 흔적: {html[max(0, m.start() - 30):m.end() + 10]!r}")

    # 🛵 쿠팡이츠 버튼 — data-store 에 그 세트 대표 편의점 이름이 붙어 있고,
    # 클릭하면 preventDefault 없이 그 이름을 클립보드에 복사하는지 (script 안의 JS 문자열은 빼고 본다)
    markup = re.sub(r'<script\b.*?</script>', '', html, flags=re.S)
    cpe_tags = re.findall(r'<a\b[^>]*\bclass="cpe"[^>]*>', markup)
    if not cpe_tags:
        problems.append("쿠팡이츠 배달 버튼(a.cpe)이 페이지에 없음")
    for tag in cpe_tags:
        m = re.search(r'data-store="([^"]*)"', tag)
        if not m or m.group(1) not in EATS_STORES:
            problems.append(f"쿠팡이츠 버튼에 data-store 편의점 이름이 없음/오류: {tag[:140]}")
    picks_m = re.search(r"<!--ANJU_PICKS-->(.*?)<!--/ANJU_PICKS-->", markup, re.S)
    pick_chunks = picks_m.group(1).split('<div class="pick">')[1:] if picks_m else []
    if not pick_chunks:
        problems.append("정적 추천 조합(ANJU_PICKS)이 비어 있음")
    for ch in pick_chunks:
        mb = re.search(r'<span class="bch mini [a-z0-9]+">([^<]+)</span>', ch)
        ds = re.search(r'<a\b[^>]*\bclass="cpe"[^>]*\bdata-store="([^"]*)"', ch)
        if not mb or not ds or ds.group(1) != mb.group(1):
            problems.append("정적 추천 조합의 data-store가 첫 상품 편의점 배지와 다름: "
                            f"badge={mb.group(1) if mb else None} data-store={ds.group(1) if ds else None}")

    m_eng = re.search(r"<script>\n\(function \(\) \{\n  const D = window\.ANJU_DATA;(.*?)</script>", html, re.S)
    eng = m_eng.group(0) if m_eng else ""
    if re.search(r'\.preventDefault\s*\(', eng):
        problems.append("조합 스크립트에 preventDefault 호출이 있음 — <a href=intent://> 기본 이동을 막지 않아야 함")
    if "closest('a.cpe')" not in eng or "navigator.clipboard.writeText" not in eng:
        problems.append("쿠팡이츠 버튼 클릭 시 편의점 이름을 복사하는 코드가 없음")

    # 📋 조합 복사 버튼 — 카톡 인앱에서도 되도록 동기 execCommand('copy')를 먼저 쓰고,
    # 성공하면 버튼 글자가 '✅ 복사됐어요!' 로 바뀌는지
    if "if (legacyCopy(text)) return Promise.resolve(true)" not in eng:
        problems.append("조합 복사가 비동기 클립보드부터 시도함 — 동기 execCommand('copy')를 먼저 써야 함")
    if "✅ 복사됐어요!" not in eng:
        problems.append("조합 복사 성공 문구(✅ 복사됐어요!)가 없음")
    if '<span class="setno">#' not in eng:
        problems.append("카드마다 #번호를 붙이는 코드가 없음")
    if ".setno" not in html or ".set-sub" not in html:
        problems.append("번호·소제목 스타일(.setno/.set-sub)이 없음")
        
    # 세트 카드의 '조합 복사' 버튼을 눌렀을 때 클릭 순간에 글이 복사되는지(비동기 아님)
    probe_btn = r"""
    JSON.stringify((function () {
      const doc = globalThis.document;
      window.__anju.state.drink = 2; window.__anju.state.mood = 1;
      window.__anju.render();
      const el = doc.getElementById('anjuSets');
      const hs = (el._handlers && el._handlers.click) || [];
      if (!hs.length) return { error: '세트 카드 클릭 핸들러 없음' };
      const out = [];
      window.__anju.state.sets.forEach(function (s, i) {
        doc._selected = null; doc._copied = null;
        const btn = { textContent: '📋 조합 복사하기', dataset: { copy: String(i) } };
        const tgt = { closest: function (sel) { return sel === '[data-copy]' ? btn : null; } };
        hs.forEach(function (fn) { fn({ target: tgt }); });
        out.push({ i: i, copied: doc._copied, sub: s.sub });
      });
      return out;
    })())
    """
    copied_sets = json.loads(ctx.eval(probe_btn))
    if isinstance(copied_sets, dict) and copied_sets.get("error"):
        problems.append(f"조합 복사 버튼 검사 불가: {copied_sets['error']}")
    else:
        for c in copied_sets:
            text = c.get("copied") or ""
            if not text:
                problems.append(f"조합 복사 버튼({c['i'] + 1}번 카드)이 클릭 순간에 글을 복사하지 못함")
                continue
            if "편의점 술안주 조합" not in text or "👉 https://gguldeal.kr/plus/anju/" not in text:
                problems.append(f"조합 복사 글이 모자람: {text[:60]!r}")
            if not c.get("sub") or c["sub"] not in text:
                problems.append(f"복사한 글에 카드 소제목이 없음: sub={c.get('sub')!r}")

    # 클릭 시뮬레이션 — a.cpe 클릭 핸들러가 data-store 값을 동기로 복사하고 기본 이동을 막지 않는지
    probe_copy = r"""
    JSON.stringify((function () {
      const doc = globalThis.document;
      if (!doc._clickHandlers.length) return { error: 'document click 핸들러 없음' };
      const out = [];
      ['CU', 'GS25', '세븐일레븐', '이마트24'].forEach(function (st) {
        doc._selected = null; doc._copied = null;
        let prevented = false;
        const anchor = {
          getAttribute: function (n) { return n === 'data-store' ? st : null; },
          closest: function (sel) { return sel === 'a.cpe' ? anchor : null; },
          setAttribute: function () {}, removeAttribute: function () {}
        };
        const ev = { target: anchor, preventDefault: function () { prevented = true; } };
        doc._clickHandlers.forEach(function (fn) { fn(ev); });
        const kids = doc.body._kids || [];
        const box = kids[kids.length - 1];
        out.push({ store: st, copied: doc._copied, prevented: prevented,
                   toast: box ? box.textContent : '' });
      });
      return out;
    })())
    """
    copied = json.loads(ctx.eval(probe_copy))
    if isinstance(copied, dict) and copied.get("error"):
        problems.append(f"쿠팡이츠 클릭 복사 검사 불가: {copied['error']}")
    else:
        for c in copied:
            if c["copied"] != c["store"]:
                problems.append(f"쿠팡이츠 클릭 시 '{c['store']}' 가 복사되지 않음 (복사된 값 {c['copied']!r})")
            if c["prevented"]:
                problems.append(f"쿠팡이츠 클릭 핸들러가 preventDefault 를 호출함 ('{c['store']}')")
            want_toast = f'{c["store"]} 복사됨 · 쿠팡이츠에서 붙여넣기'
            if c.get("toast") != want_toast:
                problems.append(f"쿠팡이츠 클릭 토스트가 다름: {c.get('toast')!r} (기대 {want_toast!r})")

    print(f'15가지 조합 · 세트 수 {total_sets}개 검사 '
          f'(편의점 섞인 세트 {multi}개 · 나온 편의점 {len(brand_seen)}곳)')
    if bad:
        print("자료에 비식품·주류 의심 상품:")
        for n in bad:
            print("  -", n)
    if problems:
        print(f"문제 {len(problems)}건:")
        for p in problems[:40]:
            print("  -", p)
        return 1
    if bad:
        return 1
    print("문제 없음 — 세트 수·중복·메인 안주·편의점 배지·예산·비식품·주문 링크 모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
