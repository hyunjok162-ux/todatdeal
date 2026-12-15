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
  5. sitemap.xml       — compare 상세 URL 과 /, /top/, /compare/ 의 lastmod 를 맞춘다.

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
    tag = "[미리보기] " if args.dry_run else ""
    print(f'{tag}deals.json {deals["date"]} 기준 · 편의점 {len(deals["items"]):,}개')
    for line in logs:
        print(" -", line)
    if not logs:
        print(" - 바꿀 것이 없음 (이미 최신)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
