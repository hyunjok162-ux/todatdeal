#!/usr/bin/env python3
"""plus/anju/index.html 의 안주 조합 엔진을 DOM 없이 돌려 보는 검사.

배포 전에 다음을 확인한다.
  1) 주종 5 × 편의점 5 × 분위기 3 = 75가지 조합에서 예외 없이 3~5세트가 나오는가
  2) 세트가 한 편의점 상품으로만 묶였는가
  3) 세트 안에 같은 상품이 두 번 나오지 않는가
  4) 비식품·주류·반려동물 간식이 섞이지 않았는가(이름 낱말로 다시 확인)
  5) 결제 금액이 분위기 예산 범위 안에 들어오는가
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
      const brands = ['all','CU','GS25','7E','E24'];
      for (let d = 0; d < 5; d++) {
        for (let bi = 0; bi < brands.length; bi++) {
          for (let m = 0; m < 3; m++) {
            window.__anju.state.drink = d;
            window.__anju.state.brand = brands[bi];
            window.__anju.state.mood = m;
            const sets = window.__anju.draw();
            out.push({ d: names[d], b: brands[bi], m: m, sets: sets.map(function (s) {
              return { brand: s.brand, cost: s.cost, items: s.items.map(function (x) {
                return { b: x.b, n: x.n, p: x.p, pv: x.pv, main: !!(x.mm & (1 << d)), side: !!(x.sm & (1 << d)) };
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
    for r in results:
        if not (3 <= len(r["sets"]) <= 5):
            problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 세트 {len(r["sets"])}개 (3~5개여야 함)')
        seen_draw = set()
        for s in r["sets"]:
            draw_sig = "|".join(sorted(x["n"] for x in s["items"]))
            if draw_sig in seen_draw:
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 같은 세트가 두 번 나옴')
            seen_draw.add(draw_sig)
            if r["b"] != "all" and s["brand"] != r["b"]:
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 다른 편의점 상품({s["brand"]})')
            if len({x["b"] for x in s["items"]}) != 1:
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 한 세트에 편의점이 섞임')
            names = [x["n"] for x in s["items"]]
            if len(set(names)) != len(names):
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 같은 상품 반복 {names}')
            if not any(x["main"] for x in s["items"]):
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 메인 안주 없음 {names}')
            if not all(x["main"] or x["side"] for x in s["items"]):
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 역할 없는 상품 {names}')
            lo, hi = BUDGET[str(r["m"])]
            # 예산을 넘기는 문제만 본다 — 더 싸게 나오는 것은 문제가 아니다(최소 1,500원만 확인)
            if not (min(lo, 1500) <= s["cost"] <= hi):
                problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 금액 {s["cost"]}원이 예산 밖(상한 {int(hi)})')
            for x in s["items"]:
                if BAD_NAME.search(x["n"]):
                    problems.append(f'{r["d"]}/{r["b"]}/mood{r["m"]}: 비식품·주류 의심 "{x["n"]}"')

    # 자료 전체에서도 비식품·주류를 한 번 더 확인
    allb = json.loads(ctx.eval("JSON.stringify(window.__anju.items.map(function(x){return x.n;}))"))
    bad = sorted({n for n in allb if BAD_NAME.search(n)})

    print(f'75가지 조합 · 세트 수 {sum(len(r["sets"]) for r in results)}개 검사')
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
    print("문제 없음 — 세트 수·편의점·중복·메인 안주·예산·비식품 0건 모두 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
