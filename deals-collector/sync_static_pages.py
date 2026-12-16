#!/usr/bin/env python3
"""deals.json 한 파일을 기준으로 정적 페이지를 다시 그려 서로 어긋나지 않게 맞춘다.

매일 새벽 수집(fetch_deals.py → guard_deals.py → collect_images.py)이 끝난 뒤에
이 스크립트를 돌리면 아래 페이지들이 deals.json 과 같은 날짜·같은 개수로 갱신된다.

  1. index.html        — 심어 둔 첫 화면 목록(DATA)을 deals.json 으로 교체하고,
                         목록 위 개수 표시를 '총 6,652개 · 편의점 6,591 + 쿠폰·프랜차이즈 61' 처럼
                         구성까지 보이게 고친다(편의점 목록과 큐레이션 목록이 섞여 있어서).
  2. top/index.html    — 가성비 TOP 20(1+1 절약액 큰 순)과 '기준' 날짜를 deals.json 기준으로 다시 그린다.
  3. compare/index.html— 브랜드 교차 비교 표(같은 상품이 2사 이상에서 행사 중)를 다시 그린다.
  4. compare/<상품>/   — 교차 비교 상세 페이지를 현재 상품군에 맞춰 만들고, 없어진 상품 페이지는 치운다.
  5. <브랜드>/<행사>/index.html — CU·GS25·세븐일레븐·이마트24 의 1+1·2+1 전체 카드 목록을 다시 그린다.
  6. new/index.html    — 이번 달 행사 캘린더: 브랜드 요약 표·주목할 행사 5개씩·기준 날짜.
  7. night/index.html  — 5천 원 이하 야식 조합 15가지.
  8. item/<품목>/index.html — 음료·라면·과자 품목별 모음(브랜드 표·절약 큰 순 60개 표·기준 날짜).
  9. sitemap.xml       — compare 상세 URL 과 위 일일 페이지들의 lastmod 를 deals.json 날짜로 맞춘다.

표준 라이브러리만 쓴다.  사용법:
  python3 deals-collector/sync_static_pages.py            # 실제로 고침
  python3 deals-collector/sync_static_pages.py --dry-run  # 바뀌는 것만 보고 끝냄
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 교차 비교 표의 브랜드 칸 순서 (기존 페이지와 같음) — deals.json 의 brand_code 키를 그대로 쓴다
BRAND_ORDER = ["GS25", "CU", "7E", "E24"]
BRAND_LABEL = {"CU": "CU", "GS25": "GS25", "7E": "세븐일레븐", "E24": "이마트24"}
BRAND_PATH = {"CU": "cu", "GS25": "gs25", "7E": "7eleven", "E24": "emart24"}


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def won(n: int) -> str:
    return f"{n:,}원"


def unit_price(price: int, promo: str) -> int:
    """1+1 이면 정가의 절반, 2+1 이면 정가의 2/3 (버림, 기존 페이지와 같다)."""
    if promo == "1+1":
        return price // 2
    if promo == "2+1":
        return price * 2 // 3
    return price


def name_key(name: str) -> str:
    """상품명을 브랜드마다 조금씩 다르게 적힌 표기까지 같은 상품으로 묶는 키."""
    return re.sub(r"[^0-9a-z가-힣]", "", name.lower())


def name_slug(name: str) -> str:
    s = re.sub(r"[^0-9a-z가-힣]+", "-", name.lower())
    return re.sub(r"-+", "-", s).strip("-")


def load_deals(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    date = str(d.get("updated_at", ""))[:10]
    y, m = str(d.get("month", "")).split("-")[:2]
    return {"raw": d, "items": d["items"],  # 홈 화면 심는 목록은 0원(미확인 가격)도 그대로 심는다
            "priced": [it for it in d["items"] if it.get("price")],
            "date": date, "kor_ym": f"{y}년 {int(m)}월",
            "month": str(d.get("month", "")), "meta": d.get("meta") or {}}


def img_tag(src: str | None, alt: str, size: int) -> str:
    if not src:
        return ""
    return (f'<img loading="lazy" src="{html.escape(src, quote=True)}" alt="{html.escape(alt, quote=True)}" '
            f'width="{size}" height="{size}" onerror="this.remove()">')


def promo_path(promo: str) -> str:
    return (promo or "").replace("+", "plus")


# ──────────────────────────────────────────────── 1. 홈 화면
def sync_home(deals: dict, dry: bool) -> list[str]:
    path = ROOT / "index.html"
    before = path.read_text(encoding="utf-8")
    s = before
    logs = []

    # 1) 심어 둔 첫 화면 목록(DATA) 교체 — 첫 그림부터 오늘 자료로 보이도록
    items_obj: dict[str, list] = {c: [] for c in BRAND_ORDER}
    counts_obj: dict[str, int] = {c: 0 for c in BRAND_ORDER}
    for it in deals["items"]:
        key = it["brand_code"]
        if key in items_obj:
            items_obj[key].append([it["name"], it["price"], it.get("promo") or ""])
            counts_obj[key] += 1
    data_json = jdump({"month": deals["month"], "updated_at": deals["raw"]["updated_at"],
                       "counts": counts_obj, "items": items_obj})

    i = s.find("let DATA = ")
    j = s.find("DATA.meta = ", i)
    if i == -1 or j == -1:
        sys.exit("index.html 에서 let DATA / DATA.meta 를 찾지 못했습니다.")
    end = s.find(";", j)  # 목록 JSON 안에는 ';' 이 없으므로 이것이 문장의 끝
    new_block = f"let DATA = {data_json}; DATA.meta = {jdump(deals['meta'])};"
    if s[i:end + 1] != new_block:
        s = s[:i] + new_block + s[end + 1:]
        logs.append("index.html: 첫 화면 목록(DATA)을 deals.json 으로 교체")

    # 2) 개수 표시에 구성을 함께 보이게 — '총 6,652개' 뒤에 '· 편의점 6,591 + 쿠폰·프랜차이즈 61'
    #    (render() 안에서도 쓸 수 있도록 applyFilter 밖의 cvsTotal() 로 센다)
    if "function cvsTotal()" not in s:
        s = s.replace("    const cvsCount = BRANDS.reduce((s, b) => s + (DATA.items[b.code] || []).length, 0);\n", "")
        s2 = s.replace("function applyFilter() {",
                       "function cvsTotal() {\n"
                       "    return BRANDS.reduce((s, b) => s + (DATA.items[b.code] || []).length, 0);\n"
                       "  }\n\n"
                       "  function applyFilter() {", 1)
        if s2 == s:
            sys.exit("index.html 에서 applyFilter 를 찾지 못했습니다.")
        s = s2
        m = re.search(r"document\.getElementById\('countLine'\)\.innerHTML = selCat === 'fav'"
                      r"[\s\S]*?;\n(?=\s*document\.getElementById\('shownLine'\))", s)
        if not m:
            sys.exit("index.html 에서 개수 표시(countLine) 코드를 찾지 못했습니다.")
        new = ("document.getElementById('countLine').innerHTML = selCat === 'fav'\n"
               "      ? `찜 <b>${num(filtered.length)}</b>개`\n"
               "      : (selBrand === 'all' && selCat === 'all' && !q.trim() && ALL.length > cvsTotal()\n"
               "        ? `총 <b>${num(filtered.length)}</b>개`\n"
               "        + ` <span style=\"font-size:11px;color:#999;font-weight:700\">"
               "· 편의점 ${num(cvsTotal())} + 쿠폰·프랜차이즈 ${num(ALL.length - cvsTotal())}</span>`\n"
               "        : `총 <b>${num(filtered.length)}</b>개`);\n")
        s = s[:m.start()] + new + s[m.end():]
        logs.append("index.html: 개수 표시에 '· 편의점 N + 쿠폰·프랜차이즈 M' 구성 표기 추가")

    if not dry and s != before:
        path.write_text(s, encoding="utf-8")
    return logs


# ──────────────────────────────────────────────── 2. 가성비 TOP 20
def build_top_items(deals: dict) -> list[dict]:
    cands = [it for it in deals["priced"] if it.get("promo") == "1+1"]
    cands.sort(key=lambda it: (-(it["price"] - unit_price(it["price"], "1+1")),
                               BRAND_ORDER.index(it["brand_code"]), it["name"]))
    return cands[:20]


def sync_top(deals: dict, dry: bool) -> list[str]:
    path = ROOT / "top" / "index.html"
    before = path.read_text(encoding="utf-8")
    s = before
    logs = []

    parts = []
    for rank, it in enumerate(build_top_items(deals), 1):
        save = it["price"] - unit_price(it["price"], "1+1")
        href = f"/{BRAND_PATH[it['brand_code']]}/{promo_path(it.get('promo'))}/"
        parts.append(
            f'<article class="item"><span class="ph">🛍️{img_tag(it.get("img"), it["name"], 56)}</span>'
            f'<div class="bd"><a class="nm" href="{href}"><span class="rk">{rank}</span>{html.escape(it["name"])}</a>'
            f'<div class="tg">{BRAND_LABEL[it["brand_code"]]} · {it.get("promo")}</div>'
            f'<div class="pr2">정가 {won(it["price"])} → 개당 <b>{won(unit_price(it["price"], it.get("promo") or ""))}</b> '
            f'<span class="sv">· {won(save)} 절약</span></div></div></article>')
    new_list = '<div class="toplist">' + "".join(parts) + '</div>'

    i = s.find('<div class="toplist">')
    if i == -1:
        sys.exit("top/index.html 에서 toplist 를 찾지 못했습니다.")
    k = s.find('<div class="links">', i)  # tolist 바로 다음 링크 묶음
    if k == -1:
        sys.exit("top/index.html 에서 toplist 끝을 찾지 못했습니다.")
    j = s.rfind("</div>", i, k) + len("</div>")
    if s[i:j] != new_list:
        s = s[:i] + new_list + s[j:]
        logs.append("top/index.html: TOP 20 목록을 deals.json 기준으로 다시 그림")

    s2 = re.sub(r'<div class="meta">[^<]*</div>', f'<div class="meta">{deals["kor_ym"]} · {deals["date"]} 기준</div>',
                s, count=1)
    s3 = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f'{deals["date"]} 기준', s2)
    if s3 != s:
        s = s3
        logs.append(f'top/index.html: 기준 날짜를 {deals["date"]} 로 갱신')

    if not dry and s != before:
        path.write_text(s, encoding="utf-8")
    return logs


# ──────────────────────────────────────────────── 3. 교차 비교
def build_groups(deals: dict) -> list[dict]:
    """같은 상품(이름 키가 같은)을 묶고, 2사 이상에서 행사 중인 것만 되돌린다."""
    buckets: dict[str, list[dict]] = {}
    for it in deals["priced"]:
        buckets.setdefault(name_key(it["name"]), []).append(it)
    groups = []
    for k, members in buckets.items():
        by_brand: dict[str, dict] = {}
        for m in members:
            code = m["brand_code"]
            cur = by_brand.get(code)
            if cur is None or unit_price(m["price"], m.get("promo") or "") < unit_price(cur["price"], cur.get("promo") or ""):
                by_brand[code] = m
        if len(by_brand) >= 2:
            pool = sorted(members, key=lambda m: (")" in m["name"], BRAND_ORDER.index(m["brand_code"]), m["name"]))
            groups.append({"key": k, "by_brand": by_brand,
                           "rep": next((m for m in pool if m.get("img")), pool[0]), "members": pool})
    groups.sort(key=lambda g: (-len(g["by_brand"]), g["key"]))
    return groups


def group_slug(group: dict, existing: set[str], used: set[str]) -> str:
    # 기존 폴더 이름을 그대로 쓸 수 있으면 재사용해 주소가 어긋나지 않게 한다.
    for m in group["members"]:
        s = name_slug(m["name"])
        if s in existing and s not in used:
            return s
    base = name_slug(group["rep"]["name"]) or "item"
    s, n = base, 2
    while s in used:
        s, n = f"{base}-{n}", n + 1
    return s


def detail_head_template(compare_dir: Path, existing: set[str]) -> str:
    for d in sorted(existing):
        p = compare_dir / d / "index.html"
        if p.is_file():
            h = p.read_text(encoding="utf-8")
            h = h[:h.find("<body>")]
            h = re.sub(r"<title>.*?</title>", "<title>__TITLE__</title>", h, flags=re.S)
            h = re.sub(r'(name="description" content=")[^"]*(")', r"\1__DESC__\2", h)
            h = re.sub(r'(rel="canonical" href=")[^"]*(")', r"\1__CANON__\2", h)
            return h
    sys.exit("compare/ 아래에서 상세 페이지 틀을 가져올 수 없습니다.")


def detail_page(group: dict, slug: str, deals: dict, head_tpl: str) -> str:
    name = group["rep"]["name"]
    nb = len(group["by_brand"])
    name_h = html.escape(name, quote=True)

    best = min(unit_price(m["price"], m.get("promo") or "") for m in group["by_brand"].values())
    rows = []
    for code in BRAND_ORDER:
        m = group["by_brand"].get(code)
        label = BRAND_LABEL[code]
        if m is None:
            rows.append(f'<tr><td>{html.escape(label)}</td><td class="none">행사 없음</td>'
                        f'<td class="none">-</td><td class="none">-</td></tr>')
            continue
        u = unit_price(m["price"], m.get("promo") or "")
        best_tag = '<span class="best-tag">최저</span>' if u == best else ""
        cls = ' class="best"' if u == best else ""
        rows.append(f'<tr{cls}><td><a href="/{BRAND_PATH[code]}/{promo_path(m.get("promo"))}/">{html.escape(label)}</a></td>'
                    f'<td>{html.escape(m.get("promo") or "")}</td>'
                    f'<td class="p">{won(m["price"])}{best_tag}</td><td>{won(u)}</td></tr>')

    links = ['<div class="links">']
    for code in sorted(group["by_brand"], key=lambda c: BRAND_LABEL[c]):
        m = group["by_brand"][code]
        links.append(f'<a href="/{BRAND_PATH[code]}/{promo_path(m.get("promo"))}/">{BRAND_LABEL[code]} {m.get("promo")} 전체</a>')
    links.append('<a href="/compare/">다른 상품 비교</a></div>')

    offers = [{"@type": "Offer", "price": m["price"], "priceCurrency": "KRW",
               "seller": {"@type": "Organization", "name": BRAND_LABEL[c]}}
              for c, m in sorted(group["by_brand"].items(), key=lambda kv: BRAND_LABEL[kv[0]])]
    ld = jdump({"@context": "https://schema.org", "@type": "Product",
                "image": group["rep"].get("img"), "name": name, "offers": offers})

    head = (head_tpl
            .replace("__TITLE__", f"{name_h} 가격 비교 — GS25·CU·세븐일레븐·이마트24 행사 | 꿀딜")
            .replace("__DESC__", f'{name_h}이(가) 편의점 4사 중 어디가 가장 싼지 한 화면에서 비교합니다. {deals["month"]} 기준.')
            .replace("__CANON__", f"https://gguldeal.kr/compare/{slug}/"))
    body = (f'<h1>{name_h} 브랜드별 가격 비교</h1>'
            f'<div class="meta">{deals["kor_ym"]} 기준 · {nb}개 브랜드 행사</div>'
            f'<div class="stock-tip"><span class="ico">📱</span><span><b>매장 재고 확인 팁</b> — <b>상품명 복사</b> 후 '
            f'<b>공식 앱</b>(우리동네GS·포켓CU·세븐일레븐·이마트24)에서 검색하면 됩니다. 행사 적용은 1+1(2개)·2+1(3개) 이상 재고가 있어야 하며, '
            f'방문 전 매장에서 확인하는 게 가장 정확합니다.</span></div>'
            f'<p class="lead"><span class="ph lph">🛍️{img_tag(group["rep"].get("img"), f"{name} 상품 사진", 56)}</span>'
            f'{name_h}이(가) {nb}개 브랜드에서 행사 중입니다. 공식 앱은 브랜드끼리 비교가 안 되니, 결제 전에 여기서 한 번 보세요.</p>'
            f'<div class="ad">광고 · 스폰서 지면</div>'
            f'<table><thead><tr><th>브랜드</th><th>행사</th><th>정가</th><th>개당</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>'
            f'<h2>브랜드별 행사 전체 보기</h2>{"".join(links)}'
            f'<script type="application/ld+json">{ld}</script>\n'
            f'<footer><p>{deals["date"]} 기준 · 각 편의점 공개 행사 목록 정리. 매장·시기별로 다를 수 있습니다.</p>\n'
            f'<p><a href="/">꿀딜 전체 보기</a> · <a href="/compare/">교차 비교 전체</a></p></footer>\n'
            f'</main></body></html>')
    return (head + '<body>\n<header class="top"><div class="wrap"><a class="logo" href="/">꿀딜</a>\n'
            f'<span class="crumb"><a href="/compare/">브랜드 교차 비교</a></span></div></header>\n'
            f'<main class="wrap">{body}')


def sync_compare(deals: dict, dry: bool) -> list[str]:
    logs: list[str] = []
    compare_dir = ROOT / "compare"
    index_path = compare_dir / "index.html"
    before = index_path.read_text(encoding="utf-8")

    groups = build_groups(deals)
    existing = {p.name for p in compare_dir.iterdir() if p.is_dir()}
    used: set[str] = set()
    slug_of: dict[str, str] = {}
    for g in groups:
        slug_of[g["key"]] = group_slug(g, existing, used)
        used.add(slug_of[g["key"]])

    # ── 교차 비교 메인 표
    rows = []
    for g in groups:
        name = g["rep"]["name"]
        cells = []
        for code in BRAND_ORDER:
            m = g["by_brand"].get(code)
            if m is None:
                cells.append('<td class="nc"><span class="none">-</span></td>')
            else:
                cells.append(f'<td><span class="bn">{BRAND_LABEL[code]}</span> {html.escape(m.get("promo") or "")} '
                             f'<b>{won(unit_price(m["price"], m.get("promo") or ""))}</b></td>')
        rows.append(f'<tr><td class="pc"><span class="ph ph-s">🛍️{img_tag(g["rep"].get("img"), name, 40)}</span>'
                    f'<a href="/compare/{slug_of[g["key"]]}/">{html.escape(name)}</a></td>{"".join(cells)}</tr>')

    s = re.sub(r'<div class="meta">[^<]*</div>',
               f'<div class="meta">{len(groups)}개 상품 · {deals["date"]} 기준 · 개당 가격 낮은 순 비교</div>', before, count=1)
    i, j = s.find("<tbody>"), s.find("</tbody>") + len("</tbody>")
    if i == -1 or j == -1:
        sys.exit("compare/index.html 에서 tbody 를 찾지 못했습니다.")
    s = s[:i] + "<tbody>" + "".join(rows) + "</tbody>" + s[j:]
    s = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f'{deals["date"]} 기준', s)
    if s != before:
        logs.append(f"compare/index.html: 비교 표 {len(groups)}개 상품으로 다시 그림 · 기준 날짜 {deals['date']}")
        if not dry:
            index_path.write_text(s, encoding="utf-8")

    # ── 상세 페이지: 현재 상품군에 맞춰 만들고(갱신), 없어진 상품 페이지는 치운다
    head_tpl = detail_head_template(compare_dir, existing)
    created = updated = 0
    for g in groups:
        slug = slug_of[g["key"]]
        p = compare_dir / slug / "index.html"
        page = detail_page(g, slug, deals, head_tpl)
        if not p.is_file():
            if not dry:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(page, encoding="utf-8")
            created += 1
        elif p.read_text(encoding="utf-8") != page:
            if not dry:
                p.write_text(page, encoding="utf-8")
            updated += 1
    stale = sorted(existing - used)
    if not dry:
        for d in stale:
            shutil.rmtree(compare_dir / d)
    if created or updated or stale:
        logs.append(f"compare/<상품>/: 새 페이지 {created}개 · 갱신 {updated}개 · 없어진 상품 페이지 삭제 {len(stale)}개"
                    + (" [미리보기]" if dry else ""))

    # ── sitemap.xml: compare 상세 URL 을 현재 상품군으로, / · /top/ · /compare/ lastmod 를 오늘로
    sm_path = ROOT / "sitemap.xml"
    sm_before = sm_path.read_text(encoding="utf-8")
    blocks = re.findall(r"  <url>\n.*?\n  </url>\n", sm_before, flags=re.S)
    compare_urls = sorted({slug_of[g["key"]] for g in groups})
    new_detail = [f"  <url>\n    <loc>https://gguldeal.kr/compare/{slug}/</loc>\n"
                  f"    <lastmod>{deals['date']}</lastmod>\n    <changefreq>daily</changefreq>\n"
                  f"    <priority>0.9</priority>\n  </url>\n" for slug in compare_urls]
    out = []
    for b in blocks:
        loc = re.search(r"<loc>([^<]+)</loc>", b).group(1)
        if re.match(r"https://gguldeal\.kr/compare/.+/$", loc):
            continue  # 상세 URL 은 /compare/ 항목 뒤에서 새로 채운다
        if loc in ("https://gguldeal.kr/", "https://gguldeal.kr/top/", "https://gguldeal.kr/compare/"):
            b = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{deals['date']}</lastmod>", b)
        out.append(b)
        if loc == "https://gguldeal.kr/compare/":
            out.extend(new_detail)
    new_sm = sm_before[:sm_before.find("  <url>")] + "".join(out)
    old_detail = sum(1 for b in blocks if re.match(r"https://gguldeal\.kr/compare/.+/$",
                                                   re.search(r"<loc>([^<]+)</loc>", b).group(1)))
    if new_sm.count("  <url>") != len(blocks) - old_detail + len(new_detail):
        sys.exit("sitemap.xml 재구성에 실패했습니다 — 항목 수가 맞지 않습니다.")
    if new_sm != sm_before:
        logs.append(f"sitemap.xml: compare 상세 {len(slug_of)}개 URL · 기준 날짜 갱신")
        if not dry:
            sm_path.write_text(new_sm, encoding="utf-8")
    return logs


# ──────────────────────────────────────────────── 4~7. 일일 행사 하위 페이지
#
#  4. <브랜드>/<행사>/index.html — CU·GS25·세븐일레븐·이마트24 의 1+1 · 2+1 전체 목록
#  5. new/index.html            — 이번 달 행사 캘린더(브랜드 요약 표 + 주목할 행사 5개씩)
#  6. night/index.html          — 5천 원 이하 야식 조합 15가지
#  7. item/<품목>/index.html    — 음료 · 라면 · 과자 품목별 모음
#
# 아래 페이지들은 손으로 만든 정적 HTML 이라 머리(스타일·광고·계측)·바닥(푸터) 구조를
# 그대로 두고, 날짜·개수·목록이 들어가는 부분만 바꾼다. 구조를 찾지 못하면 조용히 넘어가지
# 않고 멈춘다 — 그래야 다음 실행에서 페이지가 옛 날짜로 남는 일이 드러난다.

def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _apply(path: Path, before: str, s: str, dry: bool, logs: list[str], label: str) -> None:
    if s != before:
        if not dry:
            path.write_text(s, encoding="utf-8")
        logs.append(label)


def _sub1(s: str, pattern: str, repl: str, what: str) -> str:
    """한 군데만 바뀌는 자리를 바꾼다. 못 찾으면 멈춘다."""
    new, n = re.subn(pattern, lambda m: repl, s, count=1, flags=re.S)
    if n != 1:
        sys.exit(f"{what} 를 찾지 못했습니다 — 페이지 구조를 확인하세요.")
    return new


def _replace_table_after(s: str, anchor: int, new_table: str, what: str) -> str:
    t = s.find("<table>", anchor)
    end = s.find("</tbody></table>", t) if t != -1 else -1
    if t == -1 or end == -1:
        sys.exit(f"{what} 의 표를 찾지 못했습니다 — 페이지 구조를 확인하세요.")
    end += len("</tbody></table>")
    return s[:t] + new_table + s[end:]


def ph_img(src: str | None, alt: str, size: int) -> str:
    """사진 틀(.ph) 안에 겹쳐 놓는 <img>. 없으면 빈 문자열."""
    return img_tag(src, alt, size)


def photo_src(it: dict) -> str | None:
    """deals.json 의 img 를 페이지 어느 깊이에서든 통하는 주소로 바꾼다."""
    src = (it.get("img") or "").strip()
    if not src:
        return None
    return src if src.startswith(("http://", "https://", "//", "/")) else "/" + src

PROMOS = ["1+1", "2+1"]


# ── 4. 브랜드별 행사 페이지
def sync_brand_pages(deals: dict, dry: bool) -> list[str]:
    logs: list[str] = []
    for code in BRAND_ORDER:
        label = BRAND_LABEL[code]
        for promo in PROMOS:
            items = [it for it in deals["items"]
                     if it.get("brand_code") == code and (it.get("promo") or "") == promo]
            path = ROOT / BRAND_PATH[code] / promo_path(promo) / "index.html"
            if not path.is_file():
                sys.exit(f"{path.relative_to(ROOT)} 가 없습니다 — 브랜드 행사 페이지를 확인하세요.")
            before = path.read_text(encoding="utf-8")
            s = before
            n = len(items)
            ym, date = deals["kor_ym"], deals["date"]

            title = f"{label} {promo} 행사 상품 {n:,}개 · {ym} 기준 | 꿀딜"
            desc = (f"{label} {promo} 행사 상품 전체 목록입니다. {ym} 기준 {n:,}개 상품의 "
                    f"이름·가격·개당 가격을 한 번에 비교하세요. {date} 갱신.")
            s = _sub1(s, r"<title>.*?</title>", f"<title>{esc(title)}</title>", f"{path.parent.name} 제목")
            s = _sub1(s, r'(<meta name="description" content=")[^"]*(")',
                      f'<meta name="description" content="{esc(desc)}"', f"{path.parent.name} 설명")
            s = _sub1(s, r'(<meta property="og:title" content=")[^"]*(")',
                      f'<meta property="og:title" content="{esc(title)}"', f"{path.parent.name} og 제목")
            s = _sub1(s, r'(<meta property="og:description" content=")[^"]*(")',
                      f'<meta property="og:description" content="{esc(desc)}"', f"{path.parent.name} og 설명")
            s = _sub1(s, r'<div class="meta">[^<]*</div>',
                      f'<div class="meta">{ym} 기준 {n:,}개 · {date} 갱신</div>', f"{path.parent.name} 기준 줄")
            s = _sub1(s, r'<p class="lead">.*?</p>',
                      f'<p class="lead">{label}에서 지금 {promo} 행사 중인 상품 {n:,}개를 모았습니다. '
                      f'정가와 개당 가격을 함께 표시했으니 같은 {promo}라도 실제로 더 싼 쪽을 고르세요.</p>',
                      f"{path.parent.name} 안내문")

            # 상품 카드 전체 목록 (deals.json 순서 그대로)
            i = s.find('<div class="grid">')
            k = s.find('<h2 class="related">', i) if i != -1 else -1
            j = s.rfind("</div>", i, k) if (i != -1 and k != -1) else -1
            if i == -1 or k == -1 or j == -1:
                sys.exit(f"{path.relative_to(ROOT)} 에서 상품 목록(grid)을 찾지 못했습니다.")
            cards = []
            for it in items:
                src = photo_src(it)
                thumb = (f'<img loading="lazy" src="{esc(src)}" alt="{esc(it["name"])}" '
                         f'width="150" height="150">') if src else "🛍️"
                cards.append(f'<article class="card"><div class="thumb">{thumb}</div>'
                             f'<span class="badge">{promo}</span>'
                             f'<div class="nm">{esc(it["name"])}</div>'
                             + ((f'<div class="pr">{won(it["price"])}</div>'
                                 f'<div class="unit">2개 기준 개당 {won(unit_price(it["price"], promo))}</div>')
                                if it.get("price") else
                                '<div class="pr">정가 미확인</div><div class="unit">행사 상품 · 매장 가격 확인</div>')
                             + '</article>')
            s = s[:i] + '<div class="grid">' + "".join(cards) + "</div>" + s[j + len("</div>"):]

            # 구조화 데이터(ItemList) — 화면에 보이는 앞 50개
            ld = {"@context": "https://schema.org", "@type": "ItemList",
                  "name": f"{label} {promo} 행사 상품", "numberOfItems": n,
                  "itemListElement": [
                      {"@type": "ListItem", "position": pos,
                       "item": {"@type": "Product", "name": it["name"],
                                "offers": {"@type": "Offer", "price": it["price"], "priceCurrency": "KRW"}}}
                      for pos, it in enumerate(items[:50], 1)]}
            s = _sub1(s, r'<script type="application/ld\+json">.*?</script>',
                      '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + "</script>",
                      f"{path.parent.name} 구조화 데이터")
            s = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f"{date} 기준", s)

            _apply(path, before, s, dry, logs, f"{path.parent.parent.name}/{path.parent.name}/: "
                                                   f"{n:,}개 · {date} 기준으로 다시 그림")
    return logs


# ── 5. 이번 달 행사 캘린더 (/new/)
#    브랜드별로 "주목할 할인" 5개를 고르는 규칙 — 먹거리(생활용품·화장품 제외) 중 개당 8천 원 이하,
#    아끼는 금액이 큰 순서, 같은 상품군(이름 앞 10자)은 한 번만.
NEW_BAD = re.compile(
    r"화장지|티슈|세제|샴푸|삼푸|린스|비누|칫솔|치약|치실|가글|기저귀|생리|섬유유연제|주방세제|물티슈|"
    r"마스크|건전지|면도|팬티|숙면|클렌징|로션|크림|립|틴트|네일|염색|컨디셔너|핸드워시|소독|연고|파스|"
    r"밴드|휴지|키친타월|호일|랩|수세미|행주|세정|구강|볼펜|노트|양말|우산")
NEW_FOOD = re.compile(
    r"라면|컵면|우동|과자|칩|음료|탄산|커피|우유|요거트|요구르트|빵|베이커리|김밥|삼각|도시락|초콜릿|초코|"
    r"젤리|캔디|아이스크림|바 |안주|육포|햄|소시지|닭|치킨|만두|떡볶이|핫도그|찌개|국밥|햇반|즉석밥|주류|"
    r"맥주|소주|하이볼|김치|반찬|떡|주먹밥|샌드위치|버거|피자")


def saving_amount(price: int, promo: str) -> int:
    """행사로 아끼는 금액 — 1+1 은 반값(버림), 2+1 은 3분의 1(버림)."""
    if promo == "1+1":
        return price // 2
    if promo == "2+1":
        return price // 3
    return 0


def family_key(name: str) -> str:
    """같은 상품군을 하나로 보기 위한 키(브랜드마다 붙는 CJ·NEW 표기는 무시)."""
    return re.sub(r"[^0-9a-z가-힣]", "", name.lower().replace("cj", "").replace("new", ""))


def pick_brand_highlights(deals: dict, code: str, n: int = 5) -> list[dict]:
    cands = [it for it in deals["priced"]
             if it["brand_code"] == code and NEW_FOOD.search(it["name"]) and not NEW_BAD.search(it["name"])
             and unit_price(it["price"], it.get("promo") or "") <= 8000]
    cands.sort(key=lambda it: (-saving_amount(it["price"], it.get("promo") or ""),
                               unit_price(it["price"], it.get("promo") or "")))
    picked, fam = [], set()
    for it in cands:
        key = family_key(it["name"])[:10]
        if key in fam:
            continue
        fam.add(key)
        picked.append(it)
        if len(picked) >= n:
            break
    return picked


def sync_new(deals: dict, dry: bool) -> list[str]:
    path = ROOT / "new" / "index.html"
    if not path.is_file():
        sys.exit("new/index.html 이 없습니다 — 행사 캘린더 페이지를 확인하세요.")
    before = path.read_text(encoding="utf-8")
    s = before
    items = deals["items"]  # 가격 미확인 상품도 행사 건수에는 들어간다(브랜드 페이지·홈과 같은 기준)
    ym, date, month = deals["kor_ym"], deals["date"], deals["month"]
    n11 = sum(1 for it in items if it.get("promo") == "1+1")
    n21 = sum(1 for it in items if it.get("promo") == "2+1")

    title = f"{ym} 편의점 행사 캘린더 — 4사 1+1·2+1 총정리 | 꿀딜"
    desc = f"{month} 기준 편의점 4사 행사 {len(items):,}개를 브랜드별로 정리했습니다."
    s = _sub1(s, r"<title>.*?</title>", f"<title>{esc(title)}</title>", "new 제목")
    s = _sub1(s, r'(<meta name="description" content=")[^"]*(")',
              f'<meta name="description" content="{esc(desc)}"', "new 설명")
    s = _sub1(s, r"<h1>.*?</h1>", f"<h1>{ym} 편의점 행사 캘린더</h1>", "new 제목줄")
    s = _sub1(s, r'<div class="meta">[^<]*</div>',
              f'<div class="meta">{date} 기준 · 4사 {len(items):,}개 행사 상품</div>', "new 기준 줄")
    s = _sub1(s, r'<p class="lead">.*?</p>',
              f'<p class="lead">이번 달 편의점 4사 행사를 한 장에 정리했습니다. '
              f'1+1이 {n11:,}개, 2+1이 {n21:,}개이고, 브랜드별로 주목할 만한 것만 골라 실었습니다.</p>',
              "new 안내문")

    rows = []
    for code in BRAND_ORDER:
        mine = [it for it in items if it["brand_code"] == code]
        rows.append(f'<tr><td><b>{BRAND_LABEL[code]}</b></td><td>{len(mine):,}개</td>'
                    f'<td>{sum(1 for it in mine if it.get("promo") == "1+1"):,}개</td>'
                    f'<td>{sum(1 for it in mine if it.get("promo") == "2+1"):,}개</td></tr>')
    table = ('<table><thead><tr><th>브랜드</th><th>전체</th><th>1+1</th><th>2+1</th></tr></thead>'
             "<tbody>" + "".join(rows) + "</tbody></table>")
    s = _replace_table_after(s, s.find("<h1>"), table, "new")

    # 브랜드별 주목할 행사 — 첫 <h2> 부터 '다음 갱신' 앞까지를 다시 그린다
    start = s.find("<h2>", s.find("</table>") + len("</table>"))
    end = s.find('<h2>다음 갱신</h2>')
    if start == -1 or end == -1 or end < start:
        sys.exit("new/index.html 에서 브랜드별 구간을 찾지 못했습니다.")
    sections = []
    for code in BRAND_ORDER:
        label = BRAND_LABEL[code]
        cards = []
        for it in pick_brand_highlights(deals, code):
            cards.append(f'<div class="card ncard"><span class="ph">🛍️{ph_img(photo_src(it), it["name"], 56)}</span>'
                         f'<div class="bd"><b>{esc(it["name"])}</b><div class="sub">{it.get("promo")} · '
                         f'정가 {won(it["price"])} → 개당 <span class="price">'
                         f'{won(unit_price(it["price"], it.get("promo") or ""))}</span> · '
                         f'{won(saving_amount(it["price"], it.get("promo") or ""))} 절약</div></div></div>')
        if not cards:
            continue
        slug = BRAND_PATH[code]
        sections.append(f'<h2>{label} — 이번 달 주목할 행사</h2>' + "".join(cards) +
                        f'<div class="links"><a href="/{slug}/1plus1/">{label} 1+1 전체</a>'
                        f'<a href="/{slug}/2plus1/">{label} 2+1 전체</a></div>')
    s = s[:start] + "".join(sections) + s[end:]
    s = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f"{date} 기준", s)

    logs: list[str] = []
    _apply(path, before, s, dry, logs, "new/index.html: 브랜드 요약·주목할 행사·기준 날짜 갱신")
    return logs


# ── 6. 5천 원 이하 야식 조합 (/night/)
NIGHT_PICK = re.compile(
    r"라면|컵라면|우동|볶음면|김밥|삼각|도시락|햄|소시지|치킨|닭|만두|떡볶이|핫도그|과자|감자칩|나쵸|맥주|"
    r"하이볼|안주|육포|오뎅|어묵")
NIGHT_MAIN = re.compile(r"라면|우동|김밥|삼각|도시락|볶음면|만두|떡볶이|핫도그|볶음밥|햇반|즉석밥")
NIGHT_SIDE = re.compile(r"과자|감자칩|나쵸|육포|소시지|햄|치킨|닭|어묵|오뎅|맥주|하이볼|김|계란")


def build_night_combos(deals: dict, limit: int = 15) -> list[tuple[int, dict, dict]]:
    pool = [it for it in deals["priced"] if NIGHT_PICK.search(it["name"])
            and unit_price(it["price"], it.get("promo") or "") <= 3000]
    pool.sort(key=lambda it: unit_price(it["price"], it.get("promo") or ""))
    mains = [it for it in pool if NIGHT_MAIN.search(it["name"])
             and unit_price(it["price"], it.get("promo") or "") >= 1200]
    sides = [it for it in pool if NIGHT_SIDE.search(it["name"])
             and unit_price(it["price"], it.get("promo") or "") >= 600]
    combos, seen = [], set()
    for m in mains:
        for sd in sides:
            if m["brand_code"] != sd["brand_code"]:
                continue
            cost = unit_price(m["price"], m.get("promo") or "") + unit_price(sd["price"], sd.get("promo") or "")
            if cost > 5000 or cost < 3500:
                continue
            key = (m["name"], sd["name"])
            if key in seen:
                continue
            seen.add(key)
            combos.append((cost, m, sd))
    combos.sort(key=lambda c: -(saving_amount(c[1]["price"], c[1].get("promo") or "")
                                + saving_amount(c[2]["price"], c[2].get("promo") or "")))
    picked, used = [], set()
    for c in combos:
        if c[1]["name"] in used or c[2]["name"] in used:
            continue
        used.update({c[1]["name"], c[2]["name"]})
        picked.append(c)
        if len(picked) >= limit:
            break
    return picked


def sync_night(deals: dict, dry: bool) -> list[str]:
    path = ROOT / "night" / "index.html"
    if not path.is_file():
        sys.exit("night/index.html 이 없습니다 — 야식 조합 페이지를 확인하세요.")
    before = path.read_text(encoding="utf-8")
    s = before
    ym, date = deals["kor_ym"], deals["date"]
    picked = build_night_combos(deals)

    title = f"5천 원 이하 편의점 야식 조합 {len(picked)}가지 | 꿀딜"
    s = _sub1(s, r"<title>.*?</title>", f"<title>{esc(title)}</title>", "night 제목")
    s = _sub1(s, r'<div class="meta">[^<]*</div>',
              f'<div class="meta">{ym} 행사 기준 · {len(picked)}가지</div>', "night 기준 줄")

    ad = s.find('<div class="ad">광고 · 스폰서 지면</div>')
    links = s.find('<div class="links">', ad) if ad != -1 else -1
    if ad == -1 or links == -1:
        sys.exit("night/index.html 에서 조합 카드 구간을 찾지 못했습니다.")
    ad_end = ad + len('<div class="ad">광고 · 스폰서 지면</div>')
    cards = []
    for cost, m, sd in picked:
        cards.append(f'<div class="card"><div class="ths">'
                     f'<span class="ph">🛍️{ph_img(photo_src(m), m["name"], 56)}</span>'
                     f'<span class="plus">+</span>'
                     f'<span class="ph">🛍️{ph_img(photo_src(sd), sd["name"], 56)}</span></div>'
                     f'<b>{esc(m["name"])} + {esc(sd["name"])}</b>'
                     f'<div class="sub">{BRAND_LABEL[m["brand_code"]]} · {m.get("promo")} / {sd.get("promo")}</div>'
                     f'<div>합계 <span class="price">{won(cost)}</span> '
                     f'<span class="sub">(정가 {won(m["price"] + sd["price"])} → '
                     f'{won(m["price"] + sd["price"] - cost)} 절약)</span></div></div>')
    s = s[:ad_end] + "".join(cards) + s[links:]
    s = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f"{date} 기준", s)

    logs = []
    _apply(path, before, s, dry, logs, f"night/index.html: 조합 {len(picked)}가지 · {date} 기준으로 다시 그림")
    return logs


# ── 7. 품목별 페이지 (/item/drink/ · /item/ramen/ · /item/snack/)
#    이름에 품목 낱말이 있는 상품을 음료 → 라면 → 과자 순서로 한 번씩만 담는다(원래 분류 그대로).
#    담기 전에 두 단계로 거른다.
#      1) NONFOOD — 화장품·생활용품·위생용품·의약·잡화, 그리고 알약·캡슐형 건강기능식품.
#         이름에 품목 낱말이 우연히 섞여 걸리는 것들이다 — 선스틱의 '워터', 과탄산소다의 '탄산',
#         쇼콜라젠(임신진단키트)의 '콜라', 리콜라(사탕)의 '콜라' 같은 식.
#      2) 품목별 EXCLUDE — 그 품목은 아니지만 이름에 낱말이 걸리는 것.
#         쿠키·사탕·아이스크림이 '음료'에, 우동소스·볶음밥·떡볶이가 '라면'에 걸리는 식.
#    좁은 낱말(립·파스·캡슐·시카·이뮨)은 음식 이름에도 흔히 들어가므로 앞뒤를 붙여 구체화했다 —
#    '립'만으로 거르면 삼립 빵이, '파스'만으로 거르면 파스타가, '시카'만으로 거르면 시카고피자·멕시카나가 빠진다.
NONFOOD = re.compile(
    # 생활용품·위생용품
    r"화장지|티슈|세제|샴푸|삼푸|린스|비누|칫솔|치약|치실|가글|기저귀|생리|섬유유연제|주방세제|물티슈|"
    r"마스크|건전지|면도|팬티|숙면|휴지|키친타월|호일|수세미|행주|세정|구강|볼펜|노트|양말|우산|완구|장난감|"
    r"과탄산|베이킹소다|락스|표백|살균|소독|핸드워시|리필(?!드)|모닝케어|"
    # 화장품·스킨케어
    r"클렌징|로션|크림|에센스|세럼|앰플|토너|선스틱|선크림|선케어|자외선|마스크팩|리들샷|카밍|"
    r"시카(?:크림|마스크|패드|앰플|세럼|토너|카밍)|패드\s*\d|패드$|"
    r"(?<!삼)립(?:밤|스틱|케어|타투|에센스|글로스|오일|세럼|라이너|테라피|모이스춰|&)|"
    r"틴트|네일|염색|컨디셔너|연고|파스(?!타|퇴르)|밴드|바디워시|스크럽|미스트|"
    # 의약·진단
    r"진단키트|테스트기|임신|해열|감기약|소화제|지사제|"
    # 건강기능식품 — 알약·캡슐·기능성 원료
    r"\d+정|캡슐(?:세제|세탁)|퍼퓸캡슐|생화캡슐|딥클린캡슐|비타민(?!워터|C)|홍삼|콜라겐|루테인|오메가|유산균|"
    r"프로바이오틱스|밀크씨슬|노니|마그네슘|엽산|비오틴|카테킨|활기력|이뮨샷|글루타치온|레티놀|"
    r"부스터샷|에너지샷|비타샷|슬림샷|원샷")

# 음료 — '샷'은 빼고(부스터샷·리들샷·클린핏처럼 음료가 아닌 쪽에 더 많이 걸린다) 음료 낱말만 남긴다.
DRINK_RX = re.compile(
    r"콜라|사이다|탄산|주스|쥬스|에이드|워터|생수|보리차|홍차|녹차|커피|라떼|아메리카노|스무디|우유|"
    r"요거트|드링킹|식혜|수정과|에너지|이온|스파클링|맥콜|게토|포카리|데미소다|밀키스|코코아")
# 음료에 걸리지만 음료가 아닌 것 — 아이스크림·사탕·젤리·과자·에너지바·요거트컵·건강식품.
# '사탕'은 솜사탕우유를, '쇼콜라'는 쇼콜라모카를, '미니컵'은 우유미니컵을, '에너지바'는 에너지바올렛(음료)을 살린다.
DRINK_NOT = re.compile(
    r"아이스크림|아이스바|빙수|빙과|젤라또|소르베|파르페|모나카|도넛|케이크|쿠키|쿠크다스|크래커|과자|"
    r"스낵|감자칩|캔디|사탕(?!우유)|젤리|껌|초콜릿|초코바|초코볼|초코링|초코칩|빼빼로|육포|쥐포|땅콩|스카치|"
    r"시리얼|그래놀라|에너지바(?!올렛)|프로틴바|와플|마카롱|브라우니|푸딩|요거트바|스무디바|샌드|모찌|"
    r"누룽지|핑거|자반|전장김|김맛|콜라겐|리콜라|쇼콜라(?!모카)|(?<!우유)미니컵|비스킷|스틱|티백|"
    r"그릭요거트|요거트볼|요거트\d|파인트|우유모나카|우유콘|우유샌드|요거트콘|바\s*\d|바\(|바$|"
    r"나뚜루|아이스닷|아이스콜라|찰떡아이스|말랑카우|찹쌀떡")

RAMEN_RX = re.compile(r"라면|누들|국수|우동|짬뽕|짜장|스파게티|파스타|쌀국수|냉면|막국수|칼국수|비빔면")
# 라면에 걸리지만 라면이 아닌 것 — 소스·육수, 라면맛 소시지·스낵, 볶음밥·덮밥, 떡볶이.
RAMEN_NOT = re.compile(r"소스|육수|후랑크|소시지|프레첼|볶음밥|덮밥|컵밥|떡볶이|스낵|에낙")

SNACK_RX = re.compile(r"과자|스낵|초콜릿|초코|젤리|캔디|껌|빼빼로|쿠키|크래커|칩|육포|쥐포|마카롱|와플|파이|케이크|브라우니")
SNACK_NOT = re.compile(r"아이스크림|빙수")

# (주소, 이름, 제목 낱말, 품목 낱말, 빼는 낱말, 안내문)
ITEM_CATS = [
    ("drink", "음료", "음료·커피·주스", DRINK_RX, DRINK_NOT, "편의점 음료·커피·주스 1+1·2+1 행사"),
    ("ramen", "라면", "라면·컵라면", RAMEN_RX, RAMEN_NOT, "편의점 라면·컵라면 1+1·2+1 행사"),
    ("snack", "과자", "과자·스낵", SNACK_RX, SNACK_NOT, "편의점 과자·스낵 1+1·2+1 행사"),
]
ITEM_ROWS_PER_PROMO = 60


def item_pools(deals: dict) -> dict[str, list[dict]]:
    pools: dict[str, list[dict]] = {c[0]: [] for c in ITEM_CATS}
    for it in deals["priced"]:
        name = it["name"]
        if NONFOOD.search(name):
            continue
        for slug, _name, _kw, rx, not_rx, _phrase in ITEM_CATS:
            if rx.search(name) and not not_rx.search(name):
                pools[slug].append(it)
                break
    return pools


def item_table(items: list[dict], promo: str) -> str:
    picked = [it for it in items if it.get("promo") == promo]
    picked.sort(key=lambda it: (-saving_amount(it["price"], promo), it["price"]))
    picked = picked[:ITEM_ROWS_PER_PROMO]
    rows = []
    for it in picked:
        badge = ' class="badge p21"' if promo == "2+1" else ' class="badge"'
        name = it["name"]
        rows.append(f'<tr><td class="nm"><div class="nmw"><span class="ph ph-s" aria-hidden="true">🛍️'
                    f'{img_tag(photo_src(it), name + " 상품 사진", 36)}</span>'
                    f'<span class="nmx"><span{badge}>{BRAND_LABEL[it["brand_code"]]}</span>'
                    f'{esc(name)}</span></div></td>'
                    f'<td class="num">{won(it["price"])}</td>'
                    f'<td class="num price">{won(unit_price(it["price"], promo))}</td>'
                    f'<td class="num">{won(saving_amount(it["price"], promo))}</td></tr>')
    return ('<table><thead><tr><th>상품</th><th class="num">정가</th><th class="num">개당</th>'
            f'<th class="num">절약</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")


def sync_item_pages(deals: dict, dry: bool) -> list[str]:
    logs: list[str] = []
    pools = item_pools(deals)
    ym, date = deals["kor_ym"], deals["date"]
    for slug, name, kw, _rx, _not_rx, phrase in ITEM_CATS:
        path = ROOT / "item" / slug / "index.html"
        if not path.is_file():
            sys.exit(f"item/{slug}/index.html 이 없습니다 — 품목 페이지를 확인하세요.")
        before = path.read_text(encoding="utf-8")
        s = before
        pool = [it for it in pools[slug] if it.get("price") and it["price"] >= 500]
        n = len(pool)
        n21 = sum(1 for it in pool if it.get("promo") == "2+1")
        n11 = n - n21
        title = f"{ym} 편의점 {kw} 1+1 2+1 모음 | 꿀딜"
        desc = (f"{ym} 기준 편의점 4사 {name} 1+1·2+1 행사 {n:,}개를 정리했습니다. "
                f"2+1 {n21:,}개, 1+1 {n11:,}개, 정가와 개당 가격을 함께 표기.")
        s = _sub1(s, r"<title>.*?</title>", f"<title>{esc(title)}</title>", f"item/{slug} 제목")
        s = _sub1(s, r'(<meta name="description" content=")[^"]*(")',
                  f'<meta name="description" content="{esc(desc)}"', f"item/{slug} 설명")
        s = _sub1(s, r"<h1>.*?</h1>", f"<h1>{ym} 편의점 {name} 1+1 2+1 모음</h1>", f"item/{slug} 제목줄")
        s = _sub1(s, r'<div class="meta">[^<]*</div>',
                  f'<div class="meta">{date} 기준 · {n:,}개 상품 · 2+1 {n21:,}개 / 1+1 {n11:,}개</div>',
                  f"item/{slug} 기준 줄")
        if n21 > n11:
            more = f"이번 달은 2+1이 {n21:,}개로 1+1({n11:,}개)보다 많습니다."
        elif n11 > n21:
            more = f"이번 달은 1+1이 {n11:,}개로 2+1({n21:,}개)보다 많습니다."
        else:
            more = f"이번 달은 2+1과 1+1이 각각 {n21:,}개입니다."
        s = _sub1(s, r'<p class="lead">.*?</p>',
                  f'<p class="lead">{phrase}를 브랜드 구분 없이 한 장에 모았습니다. '
                  f'정가와 개당 가격을 같이 적었으니, 1+1은 반값, 2+1은 3분의 2 가격으로 계산해 비교하시면 됩니다. {more}</p>',
                  f"item/{slug} 안내문")

        rows = []
        for code in BRAND_ORDER:
            mine = [it for it in pool if it["brand_code"] == code]
            if not mine:
                continue
            rows.append(f'<tr><td><b>{BRAND_LABEL[code]}</b></td><td class="num">{len(mine):,}개</td>'
                        f'<td class="num">{sum(1 for it in mine if it.get("promo") == "2+1"):,}개</td>'
                        f'<td class="num">{sum(1 for it in mine if it.get("promo") == "1+1"):,}개</td></tr>')
        table = ('<table><thead><tr><th>브랜드</th><th class="num">전체</th><th class="num">2+1</th>'
                 f'<th class="num">1+1</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>")
        s = _replace_table_after(s, s.find("<h1>"), table, f"item/{slug}")

        for promo, head in (("2+1", "<h2>2+1 행사"), ("1+1", "<h2>1+1 행사")):
            anchor = s.find(head)
            if anchor == -1:
                sys.exit(f"item/{slug}/index.html 에서 {promo} 표 구간을 찾지 못했습니다.")
            s = _replace_table_after(s, anchor, item_table(pool, promo), f"item/{slug} {promo} 표")

        ld = {"@context": "https://schema.org", "@type": "ItemList",
              "name": f"{ym} 편의점 {name} 1+1 2+1 모음", "numberOfItems": n}
        s = _sub1(s, r'<script type="application/ld\+json">.*?</script>',
                  '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False) + "</script>",
                  f"item/{slug} 구조화 데이터")
        s = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f"{date} 기준", s)
        _apply(path, before, s, dry, logs,
               f"item/{slug}/: {n:,}개(2+1 {n21:,}·1+1 {n11:,}) · {date} 기준으로 다시 그림")
    return logs


def sync_sitemap_daily(deals: dict, dry: bool) -> list[str]:
    """일일 행사 페이지(/new/·/night/·브랜드·품목)의 lastmod 를 deals.json 날짜로 맞춘다."""
    path = ROOT / "sitemap.xml"
    before = path.read_text(encoding="utf-8")
    urls = {"https://gguldeal.kr/new/", "https://gguldeal.kr/night/"}
    urls |= {f"https://gguldeal.kr/{BRAND_PATH[c]}/{promo_path(p)}/" for c in BRAND_ORDER for p in PROMOS}
    urls |= {f"https://gguldeal.kr/item/{c[0]}/" for c in ITEM_CATS}
    changed = 0
    out = []
    for block in re.findall(r"  <url>\n.*?\n  </url>\n", before, flags=re.S):
        loc = re.search(r"<loc>([^<]+)</loc>", block).group(1)
        if loc in urls:
            new = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{deals['date']}</lastmod>", block)
            if new != block:
                changed += 1
            block = new
        out.append(block)
    head = before[:before.find("  <url>")]
    s = head + "".join(out)
    if s.count("  <url>") != before.count("  <url>"):
        sys.exit("sitemap.xml 일일 페이지 lastmod 갱신에 실패했습니다 — 항목 수가 맞지 않습니다.")
    logs = []
    if changed:
        if not dry:
            path.write_text(s, encoding="utf-8")
        logs.append(f"sitemap.xml: 일일 행사 페이지 {changed}개 lastmod → {deals['date']}")
    return logs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deals", default=str(ROOT / "deals.json"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    deals = load_deals(Path(args.deals))
    logs = []
    logs += sync_home(deals, args.dry_run)
    logs += sync_top(deals, args.dry_run)
    logs += sync_compare(deals, args.dry_run)
    logs += sync_brand_pages(deals, args.dry_run)
    logs += sync_new(deals, args.dry_run)
    logs += sync_night(deals, args.dry_run)
    logs += sync_item_pages(deals, args.dry_run)
    logs += sync_sitemap_daily(deals, args.dry_run)
    tag = "[미리보기] " if args.dry_run else ""
    print(f'{tag}deals.json {deals["date"]} 기준 · 편의점 {len(deals["items"]):,}개')
    for line in logs:
        print(" -", line)
    if not logs:
        print(" - 바꿀 것이 없음 (이미 최신)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
