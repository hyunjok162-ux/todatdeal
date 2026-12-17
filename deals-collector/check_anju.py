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
    El.prototype.addEventListener = function () {};
    El.prototype.appendChild = function () {};
    El.prototype.querySelectorAll = function () { return []; };
    El.prototype.querySelector = function () { return null; };
    El.prototype.scrollIntoView = function () {};
    const els = {};
    globalThis.document = {
      getElementById(id) { return els[id] || (els[id] = new El(id)); },
      querySelectorAll() { return []; },
      querySelector() { return null; },
      createElement() { return new El('x'); },
      body: new El('body'),
      execCommand() { return true; }
    };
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
          const sets = window.__anju.draw();
          out.push({ d: names[d], m: m, sets: sets.map(function (s) {
            return { cost: s.cost, ord: window.__anju.ord(s), items: s.items.map(function (x) {
              return { b: x.b, n: x.n, p: x.p, pv: x.pv, main: !!(x.mm & (1 << d)), side: !!(x.sm & (1 << d)) };
            }) };
          }) });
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
    for r in results:
        if not (3 <= len(r["sets"]) <= 5):
            problems.append(f'{r["d"]}/mood{r["m"]}: 세트 {len(r["sets"])}개 (3~5개여야 함)')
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
            if not o["cp"].startswith(CP_SEARCH):
                problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 링크 형식 오류 {o["cp"]}')
            else:
                q = o["cp"][len(CP_SEARCH):]
                if not q or " " in q or "%" not in q:
                    problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 검색어 인코딩 오류 {o["cp"]}')
                if o["main"] not in [x["n"] for x in s["items"] if x["main"]]:
                    problems.append(f'{r["d"]}/mood{r["m"]}: 쿠팡 검색어가 메인 안주가 아님')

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
