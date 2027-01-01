#!/usr/bin/env python3
"""deals.json 한 파일을 기준으로 정적 페이지를 다시 그려 서로 어긋나지 않게 맞춘다.

매일 새벽 수집(fetch_deals.py → guard_deals.py → collect_images.py)이 끝난 뒤에
이 스크립트를 돌리면 아래 페이지들이 deals.json 과 같은 날짜·같은 개수로 갱신된다.

  1. index.html        — 심어 둔 첫 화면 목록(DATA)을 deals.json 으로 교체하고,
                         목록 위 개수 표시를 '총 6,652개 · 편의점 6,591 + 쿠폰·프랜차이즈 61' 처럼
                         구성까지 보이게 고친다(편의점 목록과 큐레이션 목록이 섞여 있어서).
  2. new/index.html    — 가성비 TOP 20(1+1 절약액 큰 순, <!--TOP20--> 자리)과 '기준' 날짜를 deals.json 기준으로 다시 그린다.
                         (2026-12-18: /top/ 은 /new/#top20 으로 넘기는 안내 페이지만 남기고 목록은 이 페이지 두 번째 섹션으로 합쳤다)
  3. compare/index.html— 브랜드 교차 비교 표(같은 상품이 2사 이상에서 행사 중)를 다시 그린다(허브 — index, follow 유지).
  4. compare/<상품>/   — 교차 비교 상세 페이지를 현재 상품군에 맞춰 만들고, 없어진 상품 페이지는 치운다.
                         얇은 자동 생성 반복 페이지라 모두 <meta name="robots" content="noindex, follow"> 를 넣는다
                         (2026-12-25 애드센스 '가치가 별로 없는 콘텐츠' 반려 뒤 검색 색인에서 뺌 — 링크 따라오기는 허용).
  5. <브랜드>/<행사>/index.html — CU·GS25·세븐일레븐·이마트24 의 1+1·2+1 전체 카드 목록을 다시 그린다.
  6. new/index.html    — 이번 달 행사 캘린더(첫 섹션): 브랜드 요약 표·주목할 행사 5개씩·기준 날짜.
  7. night/index.html  — 5천 원 이하 야식 조합 15가지.
  8. item/<품목>/index.html — 음료·라면·과자 품목별 모음(브랜드 표·절약 큰 순 60개 표·기준 날짜).
  9. sitemap.xml       — compare 상세 URL 은 싣지 않고(허브 /compare/ 한 개만 유지) 위 일일 페이지들의
                         lastmod 를 deals.json 날짜로 맞춘다.
 10. plus/weather-outfit/ — 오늘 날씨에 맞는 1+1·2+1 행사 상품(핫팩·따뜻한 차·생수·아이스티·립밤·마스크)을
                         네 묶음으로 나눠 다시 그린다. 날씨 자체는 페이지가 Open-Meteo 에서 바로 받아 온다.

표준 라이브러리만 쓴다.  사용법:
  python3 deals-collector/sync_static_pages.py            # 실제로 고침
  python3 deals-collector/sync_static_pages.py --dry-run  # 바뀌는 것만 보고 끝냄
"""
from __future__ import annotations

import argparse
import html
import json
import random
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent

# 교차 비교 표의 브랜드 칸 순서 (기존 페이지와 같음) — deals.json 의 brand_code 키를 그대로 쓴다
BRAND_ORDER = ["GS25", "CU", "7E", "E24"]
BRAND_LABEL = {"CU": "CU", "GS25": "GS25", "7E": "세븐일레븐", "E24": "이마트24"}
BRAND_PATH = {"CU": "cu", "GS25": "gs25", "7E": "7eleven", "E24": "emart24"}
BRAND_CLS = {"CU": "cu", "GS25": "gs", "7E": "se", "E24": "e24"}

# 2026-12-25 애드센스 '가치가 별로 없는 콘텐츠' 반려 대응 — 얇은 compare 상세 페이지만 색인에서 뺀다.
ROBOTS_NOINDEX = '<meta name="robots" content="noindex, follow">'
ROBOTS_INDEX = '<meta name="robots" content="index, follow">'


def ensure_robots(s: str, tag: str) -> str:
    """<head> 의 robots 줄을 tag 하나로 맞춘다 — 없으면 canonical 바로 뒤에 넣는다."""
    if re.search(r'<meta[^>]+name="robots"[^>]*>', s):
        return re.sub(r'<meta[^>]+name="robots"[^>]*>', lambda m: tag, s, count=1)
    if '<link rel="canonical"' in s:
        return re.sub(r'(<link rel="canonical"[^>]*>\n?)', lambda m: m.group(1) + tag + "\n", s, count=1)
    return s.replace("</head>", tag + "\n</head>", 1)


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
            "count": int(d.get("count") or len(d["items"])),  # 페이지 전체가 같은 스냅샷 개수(deals.json count)를 쓴다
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
def prune_weekend_deals(s: str, today: str) -> tuple[str, int]:
    """index.html 의 WEEKEND-DEALS 섹션에서 마감일(data-end)이 오늘(KST)보다 이전인 카드를 걷어 낸다.

    2026-12-30부터 섹션이 두 묶음이다:
      · #wkGrid    — 이번 주(12.28~1.3)에 끝나는 할인: 앞 6개만 두고 나머지는 wk-extra('더 보기')로 접는다
      · #wkGridJan — 1월까지 이어지거나 곧 시작(12/31·1/1)하는 할인: 전부 보이게 (접지 않는다)
    만료 카드를 걷어 낸 뒤 묶음별로 다시 세어 제목의 '할인 N'·버튼의 '나머지 N개 더 보기' 문구를 맞춘다.
    (브라우저 쪽에서도 index.html 의 WEEKEND-DEALS JS가 같은 기준으로 만료 카드를 숨긴다.)
    """
    m = re.search(r"<!-- WEEKEND-DEALS:START -->.*?<!-- WEEKEND-DEALS:END -->", s, re.S)
    if not m:
        return s, 0
    block = m.group(0)
    card_pat = re.compile(r'[ \t]*<article class="wk-card[^"]*"[^>]*>.*?</article>\n?', re.S)
    cards = card_pat.findall(block)
    if not cards:
        return s, 0
    removed = 0
    for c in cards:
        dm = re.search(r'data-end="(\d{4}-\d{2}-\d{2})"', c)
        if dm and dm.group(1) < today:
            block = block.replace(c, "", 1)
            removed += 1
    if not removed:
        return s, 0

    def refresh_grid(gid: str, fold: bool) -> int:
        nonlocal block
        gm = re.search(r'(<div class="wk-grid" id="%s"[^>]*>)(.*?)(\n[ \t]*</div>)' % gid, block, re.S)
        if not gm:
            return 0
        body = gm.group(2)
        found = list(card_pat.finditer(body))
        parts = []
        pos = 0
        for i, mm in enumerate(found):
            parts.append(body[pos:mm.start()])
            c = mm.group(0)
            cls = "wk-card wk-extra" if (fold and i >= 6) else "wk-card"
            parts.append(re.sub(r'<article class="wk-card[^"]*"', f'<article class="{cls}"', c, count=1))
            pos = mm.end()
        parts.append(body[pos:])
        block = block[:gm.start(2)] + "".join(parts) + block[gm.end(2):]
        return len(found)

    n_main = refresh_grid("wkGrid", True)
    n_jan = refresh_grid("wkGridJan", False)

    def set_count(hid: str, n: int) -> None:
        nonlocal block
        i = block.find('id="%s"' % hid)
        j = block.find("</h2>", i) if i >= 0 else -1
        if i < 0 or j < 0:
            return
        seg = re.sub(r'(<em[^>]*>)할인 \d+(</em>)', lambda mm: f"{mm.group(1)}할인 {n}{mm.group(2)}",
                     block[i:j], count=1)
        block = block[:i] + seg + block[j:]

    set_count("wkHomeTitle", n_main)
    set_count("wkJanTitle", n_jan)
    # 이번 주 묶음 설명줄의 '끝나는 N개' 도 실제 카드 수에 맞춘다(2027-01-02)
    block = re.sub(r'(id="wkHomeCount"[^>]*>)\d+(</b>)',
                   lambda mm: f"{mm.group(1)}{n_main}{mm.group(2)}", block, count=1)
    extra = max(0, n_main - 6)
    block = re.sub(r'(id="wkMoreBtn"[^>]*>)나머지 \d+개 더 보기',
                   lambda mm: mm.group(1) + f'나머지 {extra}개 더 보기', block, count=1)
    if extra <= 0:
        block = block.replace('<button type="button" class="wk-more" id="wkMoreBtn"',
                              '<button type="button" class="wk-more" id="wkMoreBtn" hidden', 1)
    if n_jan <= 0:
        block = block.replace('<div class="wk-head wk-head-sub" id="wkJanHead">',
                              '<div class="wk-head wk-head-sub" id="wkJanHead" hidden>', 1)
        block = block.replace('<div class="wk-grid" id="wkGridJan">',
                              '<div class="wk-grid" id="wkGridJan" hidden>', 1)
    s = s[:m.start()] + block + s[m.end():]
    return s, removed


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

    # 3) 이번 주 할인 섹션 — 마감일(data-end)이 지난 카드는 매일 이 자리에서 정리한다
    s3, wk_removed = prune_weekend_deals(s, deals["date"])
    if wk_removed:
        s = s3
        logs.append(f"index.html: 이번 주 할인 만료 카드 {wk_removed}개 제거 · 남은 카드 기준으로 개수 표기 정리")

    s = ensure_robots(s, ROBOTS_INDEX)  # 메인은 핵심 페이지 — index, follow 유지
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
    # 2026-12-18: 가성비 TOP 20 과 이번 달 행사 캘린더를 /new/ 한 페이지 두 섹션으로 합쳤다.
    #   top/index.html 은 /new/#top20 으로 넘기는 안내 페이지만 남기고, 목록은 여기(new)에 쓴다.
    path = ROOT / "new" / "index.html"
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

    marker = re.compile(r"(<!--TOP20-->).*?(<!--/TOP20-->)", re.S)
    if not marker.search(s):
        sys.exit("new/index.html 에서 <!--TOP20--> 마커를 찾지 못했습니다.")
    s = marker.sub(lambda m: m.group(1) + new_list + m.group(2), s, count=1)
    if marker.search(before).group(0) != marker.search(s).group(0):
        logs.append("new/index.html: 가성비 TOP 20 목록을 deals.json 기준으로 다시 그림")

    # 기준 날짜 — new() 가 같은 날짜로 다시 쓰지만, 이 함수만 돌려도 어긋나지 않게 맞춰 둔다
    s3 = re.sub(r"\d{4}-\d{2}-\d{2} 기준", f'{deals["date"]} 기준', s)
    if s3 != s:
        s = s3
        logs.append(f'new/index.html: 가성비 TOP 20 기준 날짜를 {deals["date"]} 로 갱신')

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
            # 템플릿에 이미 붙어 있는 robots 줄은 빼고 detail_page 가 noindex 한 줄만 다시 넣는다
            h = re.sub(r'[ \t]*<meta name="robots"[^>]*>\n?', "", h)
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
    # 얇은 자동 생성 페이지(같은 상품 가격만 비교) — 검색 색인에서 빼되 안의 링크는 따라오게 둔다.
    head = ensure_robots(head, ROBOTS_NOINDEX)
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
            f'{compare_detail_guide(group, deals)}'
            f'<script type="application/ld+json">{ld}</script>\n'
            f'<footer><p>{deals["date"]} 기준 · 각 편의점 공개 행사 목록 정리. 매장·시기별로 다를 수 있습니다.</p>\n'
            f'<p><a href="/">꿀딜 전체 보기</a> · <a href="/compare/">교차 비교 전체</a></p></footer>\n'
            f'</main></body></html>')
    return (add_guide_css(head) + '<body>\n<header class="top"><div class="wrap"><a class="logo" href="/">꿀딜</a>\n'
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
    s = add_guide_css(s)
    s = put_guide(s, GUIDE_COMPARE_INDEX, "<h2>브랜드별 전체 목록</h2>", "compare/index.html")
    s = ensure_robots(s, ROBOTS_INDEX)  # 허브는 핵심 페이지 — index, follow 유지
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

    # ── sitemap.xml: compare 상세 URL 은 싣지 않는다(허브 /compare/ 한 개만 유지).
    #    상세 페이지는 2026-12-25 부터 noindex, follow — 사이트맵에는 색인할 페이지인
    #    / · /compare/ 와 일일 페이지만 남긴다. / · /compare/ lastmod 는 오늘로.
    sm_path = ROOT / "sitemap.xml"
    sm_before = sm_path.read_text(encoding="utf-8")
    blocks = re.findall(r"  <url>\n.*?\n  </url>\n", sm_before, flags=re.S)
    out = []
    dropped_detail = 0
    for b in blocks:
        loc = re.search(r"<loc>([^<]+)</loc>", b).group(1)
        if re.match(r"https://gguldeal\.kr/compare/.+/$", loc):
            dropped_detail += 1
            continue  # 개별 상품 비교 페이지는 얇은 자동 생성 페이지라 사이트맵에서 뺀다
        if loc in ("https://gguldeal.kr/", "https://gguldeal.kr/compare/"):
            b = re.sub(r"<lastmod>[^<]*</lastmod>", f"<lastmod>{deals['date']}</lastmod>", b)
        out.append(b)
    if not any(re.search(r"<loc>https://gguldeal\.kr/compare/</loc>", b) for b in out):
        sys.exit("sitemap.xml 에 /compare/ 허브 URL 이 없습니다 — 확인하세요.")
    new_sm = _close_sitemap(sm_before[:sm_before.find("  <url>")] + "".join(out))
    if new_sm.count("  <url>") != len(out):
        sys.exit("sitemap.xml 재구성에 실패했습니다 — 항목 수가 맞지 않습니다.")
    if new_sm != sm_before:
        logs.append(f"sitemap.xml: compare 상세 {dropped_detail}개 URL 제외(허브 /compare/ 유지) · 기준 날짜 갱신")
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


def _close_sitemap(s: str) -> str:
    """사이트맵 끝에 </urlset> 닫는 태그가 없으면 붙인다.

    url 블록만 다시 이어붙이면 파일 끝(닫는 태그)이 잘려 XML 구문 오류가 난다.
    """
    if s.rstrip().endswith("</urlset>"):
        return s
    return s.rstrip("\n") + "\n</urlset>\n"


def _sub1(s: str, pattern: str, repl: str, what: str) -> str:
    """한 군데만 바뀌는 자리를 바꾼다. 못 찾으면 멈춘다."""
    new, n = re.subn(pattern, lambda m: repl, s, count=1, flags=re.S)
    if n != 1:
        sys.exit(f"{what} 를 찾지 못했습니다 — 페이지 구조를 확인하세요.")
    return new


def _replace_marker(s: str, name: str, body: str, what: str) -> str:
    """<!--NAME--> … <!--/NAME--> 사이만 바꿄다. 마커가 없으면 멈춘다."""
    pat = re.compile(r"(<!--" + name + r"-->).*?(<!--/" + name + r"-->)", re.S)
    m = pat.search(s)
    if not m:
        sys.exit(f"{what}: 마커 <!--{name}--> 를 찾지 못했습니다.")
    return s[:m.start()] + m.group(1) + body + m.group(2) + s[m.end():]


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


# ── 읽을거리 해설 (목록·비교 페이지 아래 붙는 안내 상자)
#    목록 카드와 표만 있는 페이지에 검색자·애드센스 봇이 읽을 설명을 붙인다. 문장은 매일 도는
#    동기화에서도 남도록, 페이지마다 스크립트가 <section class="guide"> 를 직접 채운다.
GUIDE_CSS = (
    "<style id=\"guide-css\">"
    ".guide{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:26px 0 18px;"
    "font-size:14px;line-height:1.7;color:#333;word-break:keep-all}"
    ".guide h2{font-size:16px;margin:0 0 10px;letter-spacing:-.3px;line-height:1.4}"
    ".guide p{margin:0 0 10px}.guide p:last-child{margin-bottom:0}"
    ".guide b{font-weight:800}"
    "@media(max-width:420px){.guide{padding:14px;font-size:13.5px;line-height:1.65}}"
    "</style>"
)

_GUIDE_RX = re.compile(r'<section class="guide"[^>]*>.*?</section>', re.S)


def add_guide_css(s: str) -> str:
    """해설 상자(.guide) 스타일을 <head> 끝에 한 번만 넣는다."""
    s = re.sub(r'<style id="guide-css">.*?</style>\n?', "", s, flags=re.S)
    if "</head>" not in s:
        sys.exit("해설 스타일을 넣을 </head> 를 찾지 못했습니다.")
    return s.replace("</head>", GUIDE_CSS + "\n</head>", 1)


def guide_html(title: str, paras: list[str]) -> str:
    return ('<section class="guide" aria-label="읽을거리">'
            f"<h2>{title}</h2>" + "".join(f"<p>{p}</p>" for p in paras) + "</section>")


def put_guide(s: str, guide: str, anchor: str, what: str) -> str:
    """해설 상자를 anchor 바로 앞에 넣는다. 이미 있으면 그 상자만 새 내용으로 바꾼다."""
    if _GUIDE_RX.search(s):
        return _GUIDE_RX.sub(lambda m: guide, s, count=1)
    i = s.find(anchor)
    if i == -1:
        sys.exit(f"{what}: 해설 상자를 넣을 자리({anchor})를 찾지 못했습니다.")
    return s[:i] + guide + s[i:]


BRAND_APP = {"CU": "포켓CU", "GS25": "우리동네GS", "7E": "세븐일레븐", "E24": "이마트24"}
BRAND_GUIDE_TIP = {
    "CU": "포켓CU의 '키핑' 보관함에 1+1·2+1로 산 상품(구매 후 93일)과 증정품(30일)을 나눠 맡겨 두면, 당장 다 못 먹는 상품도 기한 안에 매장에서 찾을 수 있어요.",
    "GS25": "GS25는 1+1·2+1과 별도로 '덤증정'이나 골라담기 행사도 함께 열리니, 이 목록에 없는 상품은 매대의 행사 표지를 확인해 보세요.",
    "7E": "1+1·2+1 외에 기간을 정해 특가로 푸는 상품도 있으니, 매대에 붙은 행사 기간을 함께 확인하면 좋아요.",
    "E24": "이마트24는 3+1이나 '골라담기'처럼 여러 개를 묶어 파는 행사도 따로 운영하니, 이 목록의 1+1·2+1과 견줘 보세요.",
}


def brand_guide(code: str, promo: str, date: str) -> str:
    label = BRAND_LABEL[code]
    if promo == "1+1":
        mech = ("1+1은 같은 상품 2개를 한 번에 계산해야 하나 값이 빠집니다. 다른 맛을 섞으려면 행사 표지에 '교차증정'이나 "
                "'교차가능'이라고 적혀 있어야 하고, 가격이 다른 상품끼리 섞으면 보통 싼 쪽이 증정으로 처리돼요. 1+1은 개당 "
                "가격이 정가의 절반이라, 같은 상품을 다른 브랜드가 2+1(개당 정가의 3분의 2)으로 팔고 있으면 1+1 쪽이 더 쌉니다.")
    else:
        mech = ("2+1은 같은 상품 3개를 한 번에 계산해야 하나 값이 빠집니다. 두 개만 집어 계산대에 올리면 할인이 붙지 않으니 "
                "세 개를 다 쓸 상황인지 먼저 보세요. 개당 가격은 정가의 3분의 2 수준이라 1+1의 절반에는 못 미치지만, 같은 "
                "상품을 다른 브랜드가 1+1로 팔고 있으면 그쪽이 더 쌉니다.")
    p1 = (f"{label} 행사는 보통 매월 1일에 한꺼번에 새로 바뀝니다. 달이 바뀐 첫 며칠에는 인기 상품 재고가 빨리 빠지고, 월 "
          f"중순에도 일부 상품이 추가되거나 일찍 끝나곤 해요. 이 페이지는 {date} 기준 공개 행사 목록이고 매일 새벽에 다시 "
          f"맞추니, 목록 위의 기준일을 확인하고 보시면 됩니다.")
    p3 = (f"{label} 공식 앱({BRAND_APP[code]})에서 상품명을 검색하면 가까운 매장 재고를 볼 수 있어요. 통신사 멤버십 할인이나 "
          f"카드 추가 할인은 1+1·2+1 행사 할인가와 겹치지 않는 경우가 많으니, 계산대에서 어느 쪽이 더 유리한지 한 번 확인해 "
          f"보세요. {BRAND_GUIDE_TIP[code]}")
    return guide_html(f"{label} {promo} 행사, 알뜰하게 고르는 법", [p1, mech, p3])


GUIDE_COMPARE_INDEX = guide_html("교차 비교표, 이렇게 읽으면 됩니다", [
    "같은 상품이 편의점마다 1+1과 2+1 중 다른 행사로 걸리는 경우가 많아, 정가가 같아도 개당 가격은 브랜드마다 달라집니다. "
    "이 표는 4사 가운데 두 곳 이상에서 행사 중인 상품만 추려 브랜드별 개당 가격을 나란히 놓은 것입니다.",
    "개당 가격은 1+1이면 정가의 절반, 2+1이면 정가의 3분의 2로 계산했습니다(원 아래는 버림). 실제로는 같은 상품을 1+1은 2개, "
    "2+1은 3개 한 번에 담아야 행사가 적용되고, 다른 맛을 섞으려면 행사 표지에 '교차증정' 표시가 있어야 합니다.",
    "행사는 보통 매월 1일에 새로 바뀌고 월 중에도 일부 조정되니, 표의 기준일과 상품명을 확인하세요. 방문 전에는 각 브랜드 공식 "
    "앱에서 가까운 매장 재고를 조회해 보는 게 정확하고, 통신사 멤버십·카드 할인은 행사 할인가와 중복되지 않는 경우가 많습니다.",
])


def compare_detail_guide(group: dict, deals: dict) -> str:
    name = html.escape(group["rep"]["name"])
    rows = []
    for code in BRAND_ORDER:
        m = group["by_brand"].get(code)
        if m:
            rows.append((BRAND_LABEL[code], m.get("promo") or "",
                         unit_price(m["price"], m.get("promo") or "")))
    best = min(r[2] for r in rows)
    cheapest = [r for r in rows if r[2] == best]
    if len(rows) == 1:
        price_line = f"행사 중인 브랜드는 {cheapest[0][0]} 한 곳이고, 개당 가격은 {won(best)}입니다."
    elif len(cheapest) == len(rows):
        price_line = f"개당 가격은 행사 중인 {len(rows)}개 브랜드가 모두 {won(best)}으로 같습니다."
    elif len(cheapest) == 1:
        c = cheapest[0]
        o = min((r for r in rows if r is not c), key=lambda r: r[2])
        price_line = (f"개당 가격이 가장 낮은 곳은 {c[0]}({c[1]}, {won(c[2])})이고, "
                      f"{o[0]}({o[1]}, {won(o[2])})보다 {won(o[2] - c[2])} 더 쌉니다.")
    else:
        who = ", ".join(f"{r[0]}({r[1]})" for r in cheapest)
        other = min(r[2] for r in rows if r[2] != best)
        price_line = (f"개당 가격이 가장 낮은 곳은 {who}로 {won(best)}이고, "
                      f"나머지 행사 브랜드보다 {won(other - best)} 이상 더 쌉니다.")
    brands = html.escape("·".join(f"{r[0]} {r[1]}" for r in rows))
    promos = {r[1] for r in rows}
    p1 = f"{deals['date']} 기준 {name}이(가) {len(rows)}개 브랜드({brands})에서 행사 중입니다. {price_line}"
    if promos == {"1+1"}:
        p2 = ("1+1은 같은 상품 2개를 한 번에 계산해야 하나 값이 빠집니다. 행사 표지에 '교차증정' 표시가 없으면 "
              "다른 맛·다른 용량을 섞지 말고 같은 상품끼리 골라야 합니다.")
    elif promos == {"2+1"}:
        p2 = ("2+1은 같은 상품 3개를 한 번에 계산해야 하나 값이 빠집니다. 두 개만 올리면 할인이 붙지 않습니다. "
              "행사 표지에 '교차증정' 표시가 없으면 다른 맛·다른 용량을 섞지 말고 같은 상품끼리 골라야 합니다.")
    else:
        p2 = ("1+1은 같은 상품 2개를, 2+1은 3개를 한 번에 계산해야 행사가 붙습니다. 브랜드마다 행사 종류가 1+1과 "
              "2+1로 갈리면 개당 가격이 낮은 쪽이 결제금액도 유리합니다. 행사 표지에 '교차증정' 표시가 없으면 "
              "다른 맛·다른 용량을 섞지 말고 같은 상품끼리 골라야 합니다.")
    p3 = (f"행사는 보통 매월 1일 전후로 새로 바뀌니 표 위의 기준일({deals['date']})을 확인하세요. 방문 전에는 공식 앱에서 "
          f"상품명을 검색해 가까운 매장 재고를 확인해 보는 게 정확하고, 통신사 멤버십·카드 할인은 행사 할인가와 중복되지 "
          f"않는 경우가 많습니다.")
    return guide_html(f"{name} 어디가 가장 싼가", [p1, p2, p3])


GUIDE_NEW = guide_html("가성비 TOP 20과 행사 캘린더, 이렇게 봅니다", [
    "가성비 TOP 20은 1+1 상품을 '아끼는 금액'이 큰 순서로 줄 세운 것입니다. 1+1은 정가의 절반을 아끼는 셈이라, 비싼 "
    "상품일수록 한 개를 아끼는 금액이 커집니다.",
    "위쪽 표는 브랜드별 1+1·2+1 상품 수이고, 그 아래는 브랜드마다 아끼는 금액이 큰 먹거리를 5개씩 고른 것입니다. 생활용품·"
    "화장품은 빼고 개당 8,000원 이하인 상품만 골라 실제로 자주 사는 것 위주로 남겼습니다.",
    "편의점 행사는 보통 매월 1일에 교체되고 월 중에도 일부 상품이 추가되거나 일찍 끝납니다. 1+1은 2개, 2+1은 3개를 한 번에 "
    "계산해야 할인이 붙고, 통신사 멤버십·카드 할인은 행사 할인가와 중복되지 않는 경우가 많으니 계산대에서 한 번 확인해 보세요.",
])

GUIDE_NIGHT = guide_html("5천 원 이하 야식 조합, 이렇게 골랐습니다", [
    "같은 편의점 안에서 1+1·2+1 행사 중인 야식 상품을 메인(라면·김밥·떡볶이·만두 등)과 곁들임(과자·육포·어묵·맥주 등)으로 "
    "나눠 짝지은 뒤, 개당 가격을 더해 3,500~5,000원 사이가 되는 조합만 담았습니다.",
    "합계는 행사가 기준입니다. 1+1은 같은 상품 2개, 2+1은 3개를 한 번에 올려야 가격이 빠지고, 다른 편의점 상품끼리는 묶이지 "
    "않습니다. 각 상품의 개당 가격은 정가의 절반(1+1) 또는 3분의 2(2+1)로 계산했어요.",
    "행사는 보통 매월 1일에 바뀌니 기준일을 확인하고, 방문 전에는 공식 앱에서 상품명을 검색해 재고를 확인해 보세요. 마음에 드는 "
    "상품이 품절이면 같은 계열의 다른 상품으로 바꿔도 가격대는 비슷합니다.",
])

ITEM_GUIDES = {
    "drink": guide_html("편의점 음료 1+1·2+1, 사기 전에 보면 좋은 것", [
        "음료는 편의점 행사에서 가장 자주 1+1·2+1로 풀리는 품목입니다. 생수·탄산수·두유·커피·이온음료처럼 매일 마시는 것부터 "
        "계절 음료까지 폭이 넓어, 같은 이름의 음료라도 브랜드마다 행사 종류가 다르게 걸리곤 합니다.",
        "1+1은 같은 상품 2개를 집어야 하나 값이 빠지고, 2+1은 3개를 집어야 개당 정가의 3분의 2가 됩니다. 커피·두유처럼 여러 "
        "개입으로 파는 상품은 한 봉 정가로 계산했으니, 낱개 음료와 비교할 때는 한 잔당 가격으로 나눠 보세요.",
        "행사는 보통 매월 1일에 새로 바뀌고 월 중에도 일부 조정됩니다. 생수처럼 무거운 품목은 공식 앱에서 가까운 매장 재고를 "
        "먼저 확인하는 게 좋고, 통신사 멤버십·카드 할인은 1+1·2+1 행사 할인가와 중복되지 않는 경우가 많습니다.",
    ]),
    "ramen": guide_html("편의점 라면 1+1·2+1, 뭘 고르면 이득인지", [
        "라면은 용기면·컵라면과 봉지라면, 멀티팩이 섞여 있어 용량과 개수가 제각각입니다. 이 표는 정가와 함께 1+1·2+1 기준 "
        "개당 가격과 아끼는 금액을 나란히 적었습니다.",
        "1+1은 2개, 2+1은 3개를 한 번에 계산해야 적용됩니다. 컵라면처럼 한 개 가격이 낮은 상품도 2+1로 세 개를 사면 개당 3분의 "
        "2 값이 되니, 자주 먹는 제품이면 개당 가격이 낮은 쪽을 고르면 됩니다.",
        "라면은 편의점마다 행사가 갈리는 품목이라 같은 제품이 다른 브랜드에서 더 싼 경우도 많습니다. 교차 비교에서 같은 상품을 한 "
        "번 더 확인해 보세요. 행사는 보통 매월 1일에 바뀌고, 매장 재고는 공식 앱에서 상품명으로 조회할 수 있습니다.",
    ]),
    "snack": guide_html("편의점 과자 1+1·2+1, 뭘 고르면 이득인지", [
        "과자·스낵은 이름이 비슷해도 용량이 다르면 정가가 달라지므로, 봉지에 적힌 g 수를 같이 봐야 값이 맞는지 가늠이 됩니다. "
        "이 표에는 정가와 개당 가격, 아끼는 금액을 함께 적었습니다.",
        "1+1은 같은 상품 2개, 2+1은 3개를 한 번에 계산해야 할인이 붙습니다. 행사 표지에 교차증정 표시가 있으면 다른 맛끼리 섞어도 "
        "되고, 가격이 다른 맛을 섞으면 보통 싼 쪽이 증정으로 처리됩니다.",
        "과자는 유통기한이 길어 1+1·2+1로 사두기 좋은 품목이지만, 달이 바뀌면 행사가 크게 바뀝니다. 기준 날짜를 확인하고, 매장 "
        "재고는 공식 앱에서 상품명으로 조회해 보세요.",
    ]),
}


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
            s = add_guide_css(s)
            s = put_guide(s, brand_guide(code, promo, date), '<script type="application/ld+json">',
                          f"{path.parent.parent.name}/{path.parent.name}")
            s = ensure_robots(s, ROBOTS_INDEX)  # 브랜드 8쪽은 핵심 페이지 — index, follow 유지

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

    title = f"{ym} 편의점 꿀딜 — 가성비 TOP 20 · 행사 캘린더 | 꿀딜"
    desc = (f"{month} 기준 편의점 4사 행사 {len(items):,}개 요약과 "
            f"실제로 아끼는 금액이 큰 1+1 상품 TOP 20을 한 페이지에 정리했습니다.")
    s = _sub1(s, r"<title>.*?</title>", f"<title>{esc(title)}</title>", "new 제목")
    s = _sub1(s, r'(<meta name="description" content=")[^"]*(")',
              f'<meta name="description" content="{esc(desc)}"', "new 설명")
    s = _sub1(s, r"<h1>.*?</h1>",
              f"<h1>{ym} 편의점 꿀딜<br>가성비 TOP 20 · 행사 캘린더</h1>", "new 제목줄")
    s = _sub1(s, r'<div class="meta">[^<]*</div>',
              f'<div class="meta">{date} 기준 · 4사 {len(items):,}개 행사 상품</div>', "new 기준 줄")
    s = _sub1(s, r'<p class="lead">.*?</p>',
              f'<p class="lead">이번 달 편의점 4사 행사를 한 장에 정리했습니다. 위쪽은 '
              f'<b>실제로 아끼는 금액이 큰 1+1 상품 20개</b>, 아래쪽은 <b>브랜드별 행사 요약과 주목할 특가</b>입니다. '
              f'1+1이 {n11:,}개, 2+1이 {n21:,}개입니다.</p>',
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
    s = add_guide_css(s)
    s = put_guide(s, GUIDE_NEW, '<div class="links"><a href="/compare/">브랜드 교차 비교</a>', "new/index.html")
    s = ensure_robots(s, ROBOTS_INDEX)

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
    s = add_guide_css(s)
    s = put_guide(s, GUIDE_NIGHT, "<footer>", "night/index.html")
    s = ensure_robots(s, ROBOTS_INDEX)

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
    r"클렌징|로션|크림|에센스|세럼|앰플|토너|선스틱|선크림|선케어|자외선|마스크팩|리들샷|카밍|니베아|모이스처|"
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
        s = add_guide_css(s)
        s = put_guide(s, ITEM_GUIDES[slug], "<h2>다른 품목</h2>", f"item/{slug}")
        s = ensure_robots(s, ROBOTS_INDEX)
        _apply(path, before, s, dry, logs,
               f"item/{slug}/: {n:,}개(2+1 {n21:,}·1+1 {n11:,}) · {date} 기준으로 다시 그림")
    return logs


def sync_sitemap_daily(deals: dict, dry: bool) -> list[str]:
    """일일 행사 페이지(/new/·/night/·브랜드·품목·술안주)의 lastmod 를 deals.json 날짜로 맞춘다."""
    path = ROOT / "sitemap.xml"
    before = path.read_text(encoding="utf-8")
    urls = {"https://gguldeal.kr/new/", "https://gguldeal.kr/night/", "https://gguldeal.kr/plus/anju/",
            "https://gguldeal.kr/plus/weather-outfit/", "https://gguldeal.kr/plus/free-deals/"}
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
    s = _close_sitemap(head + "".join(out))
    if s.count("  <url>") != before.count("  <url>"):
        sys.exit("sitemap.xml 일일 페이지 lastmod 갱신에 실패했습니다 — 항목 수가 맞지 않습니다.")
    logs = []
    if changed:
        if not dry:
            path.write_text(s, encoding="utf-8")
        logs.append(f"sitemap.xml: 일일 행사 페이지 {changed}개 lastmod → {deals['date']}")
    return logs


# ── 8. 편의점 술안주 조합 (/plus/anju/)
#
#   deals.json 의 1+1·2+1 행사 상품 중 '안주로 먹는 것'만 골라 주종별로 묶고,
#   plus/anju/anju-data.js(조합 뽑기에 쓰는 자료)와 plus/anju/index.html 의
#   기준 날짜·요약 표·오늘의 추천 조합을 함께 다시 그린다.
#
#   거르는 순서
#     1) NONFOOD        — 화장품·생활용품·위생용품·의약·건강기능식품
#     2) ANJU_PET       — 반려동물 간식·사료(동원 튜나스틱·하림펫 등)
#     3) ANJU_ALCOHOL   — 주류(술은 안주가 아니고, 이미 마실 술을 고른 상태다)
#     4) ANJU_JUNK      — 아이스크림·후식·조리 소스·시리얼 등 안주로 권하기 어려운 것
#     5) ANJU_MEAL      — 도시락·김밥·컵밥 같은 한 끼 식사
#     6) ANJU_BAD[주종] — 그 주종에는 어울리지 않는 것(와인에 프링글스 같은 식)
#     7) <500ml 이상 음료   — 이름에 ml 가 붙은 것은 안주가 아니라 마실 것
#   사이드(곁들임)는 주종별로 정해 둔 음료·숙취해소 낱말로만 고른다.
ANJU_DRINKS = [
    {"key": "beer", "emoji": "🍺", "name": "맥주",
     "match": "육포·오징어·먹태·나초·감자칩·후랑크·치킨·만두",
     "note": "짠맛·기름진 안주", "examples": ["육포", "치킨", "감자칩"]},
    {"key": "highball", "emoji": "🥃", "name": "하이볼",
     "match": "치즈·크래커·살라미·견과·닭가슴살",
     "note": "고소한 안주", "examples": ["치즈", "크래커", "닭가슴살"]},
    {"key": "soju", "emoji": "🍶", "name": "소주",
     "match": "곱창·닭발·어묵·국물·라면·참치",
     "note": "매콤한 안주·국물", "examples": ["곱창", "어묵", "라면"]},
    {"key": "makgeolli", "emoji": "🥣", "name": "막걸리",
     "match": "두부·김치·전·어묵·오징어",
     "note": "담백한 안주", "examples": ["두부", "김치", "어묵"]},
    {"key": "wine", "emoji": "🍷", "name": "와인",
     "match": "치즈·크래커·살라미·초콜릿·견과",
     "note": "치즈·과일 곁들임", "examples": ["치즈", "크래커", "초콜릿"]},
]

ANJU_PET = re.compile(r"튜나스틱|어단백|뉴트리|쉬바|마즈|펫|강아지|고양이|위카|템테이션|츄르|사료|애완|애견|애묘")
ANJU_ALCOHOL = re.compile(
    r"맥주|소주|와인|막걸리|탁주|약주|사케|위스키|하이볼|보드카|복분자|매실주|동동주|청주|참이슬|처음처럼|"
    r"카스|테라|한맥|필스너|에일|스타우트|생탁|오미자주|산사춘|알콜|19\+|성인용")
ANJU_JUNK = re.compile(
    r"아이스크림|아이스바|아이스|파인트|빙과|빙수|젤라또|소르베|파르페|도넛|도나스|케이크|마카롱|푸딩|양갱|"
    r"캔디|사탕|껌|츄|시럽|분말|소스|육수|액젓|액진|간장|고추장|된장|식초|케첩|마요|스프|잼|시즈닝|양념|"
    r"샌드|와플|호떡|모나카|붕어싸만코|카스테라|마들렌|단백질|프로틴|이온바|그래놀라|시리얼|미숫가루|후레이크|"
    r"나뚜루|라라스윗|벤앤|월드콘|빠삐코|죠스바|구구콘|스크류바|라볶|맛탕|밸런스샷|요맘때|부라보콘|설레임|메로나|투게더|달고나")
ANJU_MEAL = re.compile(r"컵밥|컵반|도시락|김밥|삼각|버거|부리또|덮밥|볶음밥|비빔밥|샌드위치|샐러드|파스타|떡볶이|핫도그|피자|죽|함박")
ANJU_ML = re.compile(r"\d+\s*(?:ml|mL|ML|밀리리터)")
# 이름이 우유·커피·음료를 가리키는 것 — 안주 풀에서는 뺀다(곁들임 풀에서는 그대로 쓴다)
ANJU_DRINKISH = re.compile(
    r"우유|두유|라떼|커피|주스|쥬스|에이드|스무디|요거트|요구르트|쉐이크|드링크|식혜|수정과|탄산수|사이다|"
    r"토닉|이온|숙취|워터|생수|녹차|홍차|보리차|비타500|게토|포카리|스파클링|아몬드데이|에너지드링크")

ANJU_MAIN = {
    "beer": re.compile(r"육포|오징어|먹태|노가리|나쵸|나초|프레첼|후랑크|소시지|닭강정|치킨|만두|감자칩|"
                       r"포테이토칩|안주야|땅콩|믹스넛|아몬드|스낵|과자|칩|핫바|김스낵|곱창김|전장김|조미김|"
                       r"구운김|꼬치|어묵바|치즈볼|오뎅|쥐포|맥스봉"),
    "highball": re.compile(r"육포|치즈|스트링|살라미|크래커|프레첼|닭가슴살|견과|아몬드|땅콩|캐슈|피스타치오|"
                           r"올리브|하몽|맥스봉|쥐포"),
    "soju": re.compile(r"곱창|막창|닭발|족발|편육|순대|어묵|오뎅|국물|라면|참치|전장김|조미김|구운김|돌김|찌개|"
                       r"국밥|황태|꼬치|골뱅이|번데기|감자탕|부대찌개|포차|안주야|무뼈|곰탕|설렁탕|갈비탕|삼계탕|"
                       r"해장국|육개장|탕면|곱창김"),
    "makgeolli": re.compile(r"부침|김치전|해물전|파전|두부|김치|순대|편육|족발|묵|어묵|오뎅|오징어|감자전|"
                            r"동그랑땡|계란말이|장조림|전병"),
    "wine": re.compile(r"치즈|크래커|살라미|하몽|베이컨|초콜릿|초코|견과|아몬드|땅콩|카나페|올리브|과일"),
}
ANJU_BAD = {
    "beer": re.compile(r"초코|초콜릿|젤리|쿠키|파이|빼빼로|빵|베이글"),
    "highball": re.compile(r"초코|초콜릿|젤리|쿠키|파이|빼빼로|빵|베이글|샌드|케이크|도넛|과자|스낵|칩|쥐포|꼬치|핫바"),
    "soju": re.compile(r"초코|초콜릿|젤리|쿠키|파이|빼빼로|빵|베이글"),
    "makgeolli": re.compile(r"초코|초콜릿|젤리|쿠키|파이|빼빼로|빵|베이글|과자|스낵|칩"),
    "wine": re.compile(r"빵|베이글|과자|스낵|칩|젤리|쿠키|샌드|마카롱|도넛|빼빼로|오레오|비요뜨|초코링|초코블랑|"
                        r"초코타임|가나|프링글스|깨비스틱|보로|오징어|팝콘|홈런볼"),
}
ANJU_SIDE = {
    "beer": re.compile(r"탄산수|스파클링|사이다|(?<![쇼리초])콜라|탄산|숙취|(?<!라)이온|컨디션|모닝케어|여명"),
    "highball": re.compile(r"토닉|탄산수|스파클링|레몬|자몽|에이드"),
    "soju": re.compile(r"숙취|(?<!라)이온|게토|포카리|컨디션|여명|모닝케어|비타500"),
    # 막걸리에는 사이다·탄산음료 같은 곁들임 음료를 두지 않는다 — 안주(두부·김치·전·어묵·오징어 등)로만 짠다
    "makgeolli": re.compile(r"(?!)"),
    "wine": re.compile(r"탄산수|스파클링"),
}
ANJU_SIDE_BAD = re.compile(r"아이스|파인트|케이크|젤라또|소르베|빙수|젤리|캔디|사탕|껌|츄|초코|쿠키|과자|스낵|칩|"
                           r"주스|우유|라떼|커피|요거트|빙과|시럽|분말|필터|세제|비누|리콜라|빼빼로|레몬즙|팝콘|요맘때|설레임|부라보콘|메로나|투게더")
ANJU_SIDE_XBAD = {"wine": re.compile(r"컨디션|숙취|이온|내일|여명|모닝케어|알디콤|상쾌환|비타|PDRN")}
ANJU_BRANDS = ["CU", "GS25", "7E", "E24"]
ANJU_MAIN_MAX = 15000   # 이보다 비싼 것(선물세트·대용량)은 조합에서 뺀다
ANJU_SIDE_MAX = 5200

# 조합 팁에 쓰는 안주 성격
ANJU_CATS = [
    ("육포|오징어|먹태|노가리|쥐포", "짭짤한 마른안주"),
    ("치킨|닭강정|후랑크|소시지|맥스봉|만두|꼬치|핫바|어묵바|어묵|오뎅", "따뜻하게 데워 먹는 안주"),
    ("과자|스낵|칩|나쵸|나초|프레첼|땅콩|아몬드|믹스넛|견과", "손이 가는 과자·견과"),
    ("치즈|스트링|크래커|살라미|하몽|올리브", "고소한 치즈·크래커"),
    ("곱창|막창|닭발|족발|편육|순대|포차|무뼈", "매콤한 안주"),
    ("국물|찌개|국밥|탕|해장|라면", "뜨끈한 국물"),
    # 김치를 '김'으로 잘못 잡지 않게 김치·두부를 먼저 보고, 김은 뒤에서 '김치'가 아닐 때만 잡는다
    ("김치|두부|묵", "담백한 김치·두부"),
    ("참치|김(?!치)", "밥에 얹어도 좋은 안주"),
    ("장조림|장아찌|젓갈", "밥반찬으로 좋은 안주"),
    ("전|부침", "노릇하게 부친 안주"),
    ("초콜릿|초코", "달콤한 초콜릿"),
    ("닭가슴살", "담백한 단백질 안주"),
]
ANJU_CAT_RX = [(re.compile(p), label) for p, label in ANJU_CATS]


def anju_cat(name: str) -> str:
    for rx, label in ANJU_CAT_RX:
        if rx.search(name):
            return label
    return "오늘 행사 안주"


def anju_fam_sig(name: str) -> str:
    """같은 상품군을 하나로 보기 위한 서명 — 낱말 순서가 달라도 같은 것으로 묶는다."""
    return "".join(sorted(re.sub(r"[^0-9a-z가-힣]", "", name.lower())[:12]))


# 한 화면의 세트들 사이에서 같은 계열이 두 번 나오지 않게 묶는 낱말
# (plus/anju/index.html 의 FAMILY 와 같은 순서·같은 낱말을 쓴다)
ANJU_FAMILY = [
    (re.compile(r"숙취|컨디션|모닝이즈백|모닝케어|여명|상쾌환|알디콤|워크업|웨이크업|깨수깡"), "숙취해소"),
    (re.compile(r"탄산수|스파클링"), "탄산수"),
    (re.compile(r"사이다"), "사이다"),
    (re.compile(r"콜라|펩시|코카"), "콜라"),
    (re.compile(r"비타500|비타c|비타민|비타데이"), "비타500"),
    (re.compile(r"이온|게토|포카리"), "이온음료"),
    (re.compile(r"토닉"), "토닉"),
    (re.compile(r"김치"), "김치"),
    (re.compile(r"두부|연두|묵"), "두부"),
    (re.compile(r"어묵|오뎅"), "어묵"),
    (re.compile(r"라면|탕면|우동|국수|칼국수"), "라면"),
    (re.compile(r"만두|교자"), "만두"),
    (re.compile(r"육포|쥐포"), "육포"),
    (re.compile(r"오징어|먹태|노가리"), "오징어"),
    (re.compile(r"꼬치|핫바|후랑크|프랑크|소시지"), "소시지·꼬치"),
    (re.compile(r"감자칩|포테이토칩|스낵|과자|칩"), "과자"),
    (re.compile(r"치즈"), "치즈"),
    (re.compile(r"크래커"), "크래커"),
    (re.compile(r"땅콩|아몬드|견과|넛"), "견과"),
    (re.compile(r"초콜릿|초코"), "초콜릿"),
    (re.compile(r"닭가슴살"), "닭가슴살"),
]


def anju_fam_label(name: str) -> str:
    for rx, label in ANJU_FAMILY:
        if rx.search(name):
            return label
    return ""


def anju_fam_key(name: str) -> str:
    """화면의 famKey 와 같은 규칙 — 브랜드·맛·용량만 다른 같은 계열은 한 덩어리로 본다."""
    return anju_fam_label(name) or anju_fam_sig(name)


# 카드 소제목에 쓰는 짧은 성격 낱말 (plus/anju/index.html 의 CAT_SHORT 와 같다)
ANJU_CAT_SHORT = {
    "짭짤한 마른안주": "마른안주", "고소한 마른안주": "마른안주",
    "따뜻하게 데워 먹는 안주": "데워 먹는 안주", "손이 가는 과자·견과": "과자·견과",
    "고소한 치즈·크래커": "치즈·크래커", "매콤한 안주": "매콤안주", "뜨끈한 국물": "국물",
    "담백한 김치·두부": "김치·두부", "밥에 얹어도 좋은 안주": "밥반찬", "밥반찬으로 좋은 안주": "밥반찬",
    "노릇하게 부친 안주": "부침", "달콤한 초콜릿": "초콜릿", "담백한 단백질 안주": "닭가슴살",
}


def anju_set_sub(s: dict, key: str, pools: dict) -> str:
    """세트 카드 소제목 — 안주 성격을 짧게 줄인다(예: '국물·숙취해소')."""
    main_names = {it["name"] for it in pools[key]["mains"]}
    parts: list[str] = []
    for it in s["items"]:
        if it["name"] not in main_names:
            continue
        lab = ANJU_CAT_SHORT.get(anju_cat(it["name"]), "")
        if lab and lab not in parts:
            parts.append(lab)
    if any(it["name"] not in main_names and anju_fam_label(it["name"]) == "숙취해소" for it in s["items"]):
        parts.append("숙취해소")
    if not parts:
        m = next((it for it in s["items"] if it["name"] in main_names), None)
        lab = anju_fam_label(m["name"]) if m else ""
        if lab:
            parts.append(lab)
    return "·".join(parts[:2])


ANJU_DISH = re.compile(r"찌개|국밥|곰탕|설렁탕|갈비탕|해장국|탕|라면|만두|교자|김치|어묵|오뎅|육포|오징어|먹태|"
                       r"닭강정|치킨|감자칩|칩|크래커|치즈|초콜릿|초코|땅콩|아몬드|견과|소시지|후랑크|핫바|꼬치|"
                       r"닭발|족발|순대|부침|두부|묵|전병")


def anju_dish(name: str) -> str:
    """같은 요리(찌개·김치 등)가 표에 두 번 올라가지 않게 하는 낱말."""
    m = ANJU_DISH.search(name)
    return m.group(0) if m else ""


def anju_dishes(name: str) -> list[str]:
    return ANJU_DISH.findall(name)


def anju_pools(deals: dict) -> tuple[dict, list[dict]]:
    """주종별 (메인 안주, 곁들임) 목록과, 조합에 쓰는 전체 상품 목록을 만든다."""
    seen: set[tuple] = set()
    clean: list[dict] = []
    for it in deals["priced"]:
        name = it["name"]
        if NONFOOD.search(name) or ANJU_PET.search(name) or ANJU_ALCOHOL.search(name):
            continue
        k = (it["brand_code"], name, it["price"], it.get("promo"))
        if k in seen:
            continue
        seen.add(k)
        clean.append(it)

    pools: dict[str, dict] = {}
    for d in ANJU_DRINKS:
        k = d["key"]
        mains = [it for it in clean
                 if ANJU_MAIN[k].search(it["name"])
                 and not (ANJU_JUNK.search(it["name"]) or ANJU_MEAL.search(it["name"])
                          or ANJU_BAD[k].search(it["name"]) or ANJU_ML.search(it["name"])
                          or ANJU_DRINKISH.search(it["name"]))
                 and it["price"] <= ANJU_MAIN_MAX]
        sides = [it for it in clean
                 if ANJU_SIDE[k].search(it["name"]) and not ANJU_SIDE_BAD.search(it["name"])
                 and not ANJU_SIDE_XBAD.get(k, re.compile(r"(?!)")).search(it["name"])
                 and it["price"] <= ANJU_SIDE_MAX]
        pools[k] = {"mains": mains, "sides": sides}
    return pools, clean


def anju_masks(pools: dict, clean: list[dict]) -> list[dict]:
    """조합에 쓰는 상품마다 '어느 주종의 메인/곁들임인지' 비트를 붙인다.

    막걸리처럼 곁들임 음료를 두지 않는 주종은 곁들임(sm) 비트가 붙지 않고 메인 비트만 붙는다 —
    화면의 조합 엔진(plus/anju/index.html drawSets)이 그 주종은 안주를 2~3가지로 채운다.
    """
    rows: dict[tuple, dict] = {}
    for idx, d in enumerate(ANJU_DRINKS):
        for role, bit in (("mains", 1 << idx), ("sides", 1 << idx)):
            for it in pools[d["key"]][role]:
                key = (it["brand_code"], it["name"], it["price"], it.get("promo"))
                row = rows.get(key)
                if row is None:
                    row = rows[key] = {"it": it, "mm": 0, "sm": 0}
                if role == "mains":
                    row["mm"] |= bit
                else:
                    row["sm"] |= bit
    return list(rows.values())


def build_anju_js(deals: dict, rows: list[dict]) -> str:
    items = [[r["it"]["brand_code"], r["it"]["name"], r["it"]["price"], r["it"].get("promo") or "",
              photo_src(r["it"]) or "", r["mm"], r["sm"]] for r in rows]
    items.sort(key=lambda a: (a[0], a[2], a[1]))
    payload = {"d": deals["date"], "u": deals["raw"]["updated_at"],
               "brands": ANJU_BRANDS, "items": items}
    head = ("/* 편의점 술안주 조합 자료 — deals-collector/sync_static_pages.py 가 deals.json 으로 "
            "매일 다시 씁니다. 직접 고치지 마세요. */\n")
    return head + f"window.ANJU_DATA = {jdump(payload)};\n"


def _anju_pick_set(pools: dict, key: str, rnd,
                   main_lo: int = 1400, main_hi: int = 5200, lo: int = 4500, hi: int = 7900,
                   want_main: int = 1, want_side: int = 1, used: set | None = None) -> dict | None:
    """정적 '오늘의 추천 조합'용 — 씨앗을 고정해 하루 동안 같은 조합이 나오게 한다.

    편의점을 가리지 않고 한 풀에서 고른다(세트에 여러 편의점 상품이 섞일 수 있음).
    곁들임 음료 풀이 없는 주종(막걸리)은 음료 대신 안주를 2가지 이상으로 채운다.
    used 에는 앞선 추천 세트에서 이미 쓴 계열(anju_fam_key)을 넘겨받아, 추천 카드끼리
    같은 상품·같은 계열(숙취스틱 등)이 겹치지 않게 한다.
    """
    used = used if used is not None else set()
    mains = [it for it in pools[key]["mains"] if main_lo <= it["price"] <= main_hi
             and anju_fam_key(it["name"]) not in used]
    sides = [it for it in pools[key]["sides"] if anju_fam_key(it["name"]) not in used]
    if not sides:
        want_side = 0
        want_main = max(want_main, 2)
    if not mains or len(mains) < want_main or len(sides) < want_side:
        return None
    for _ in range(400):
        chosen = rnd.sample(mains, want_main) + (rnd.sample(sides, want_side) if want_side else [])
        fams = [anju_fam_key(it["name"]) for it in chosen]
        if len(set(fams)) != len(chosen):
            continue
        cost = sum(it["price"] for it in chosen)
        if lo <= cost <= hi:
            used.update(fams)
            return {"items": chosen, "cost": cost}
    return None


def anju_set_html(s: dict, key: str, tag: str, no: int = 1, sub: str = "") -> str:
    d = next(x for x in ANJU_DRINKS if x["key"] == key)
    lis = []
    for it in s["items"]:
        cls = "p21" if it.get("promo") == "2+1" else "p11"
        b = it["brand_code"]
        lis.append(f'<li><span class="bch mini {BRAND_CLS[b]}">{BRAND_LABEL[b]}</span>'
                   f'{esc(it["name"])} <span class="pg {cls}">{esc(it.get("promo") or "")}</span> '
                   f'{won(it["price"])} → 개당 {won(unit_price(it["price"], it.get("promo") or ""))}</li>')
    got = sum(2 if it.get("promo") == "1+1" else (3 if it.get("promo") == "2+1" else 1) for it in s["items"])
    save = sum(it["price"] - unit_price(it["price"], it.get("promo") or "") for it in s["items"])
    main = s["items"][0]
    store = BRAND_LABEL[main["brand_code"]]
    tip = f'{anju_cat(main["name"])}라서 {d["name"]} 한 잔에 잘 어울려요.'
    cp = "https://www.coupang.com/np/search?q=" + quote(main["name"])
    sub_html = f'<p class="set-sub">{esc(sub)}</p>' if sub else ""
    return (f'<div class="pick"><div class="h"><span class="setno">#{no}</span>'
            f'<b>{d["emoji"]} {d["name"]} · {tag}</b>'
            f'<span class="c">{won(s["cost"])}</span></div>'
            f'{sub_html}'
            f'<ul>{"".join(lis)}</ul>'
            f'<p class="e">합계 {won(s["cost"])} → {got}개 · 정가로 살 때보다 {won(save)} 아껴요. 💡 {tip}</p>'
            f'<div class="set-acts">'
            f'<a class="cpe" href="https://www.coupangeats.com/" data-store="{esc(store)}" target="_blank" rel="noopener noreferrer">🛵 쿠팡이츠 배달</a>'
            f'<a class="cp" href="{esc(cp)}" target="_blank" rel="noopener noreferrer">🛒 쿠팡에서 주문</a>'
            f'</div></div>')


def sync_anju(deals: dict, dry: bool) -> list[str]:
    logs: list[str] = []
    page = ROOT / "plus" / "anju" / "index.html"
    data = ROOT / "plus" / "anju" / "anju-data.js"
    if not page.is_file():
        sys.exit("plus/anju/index.html 이 없습니다 — 술안주 조합 페이지를 확인하세요.")

    pools, clean = anju_pools(deals)
    rows = anju_masks(pools, clean)

    # 비식품·주류·반려동물 간식이 섞이지 않았는지 마지막으로 확인한다(섞이면 배포하지 않고 멈춘다).
    bad = [r["it"]["name"] for r in rows
           if NONFOOD.search(r["it"]["name"]) or ANJU_PET.search(r["it"]["name"])
           or ANJU_ALCOHOL.search(r["it"]["name"])]
    if bad:
        sys.exit("안주 조합에 비식품·주류가 섞였습니다: " + ", ".join(bad[:5]))

    js = build_anju_js(deals, rows)
    old_js = data.read_text(encoding="utf-8") if data.is_file() else ""
    if not dry:
        data.write_text(js, encoding="utf-8")
    if old_js != js:
        logs.append(f"plus/anju/anju-data.js: 조합 상품 {len(rows):,}개로 다시 씀")

    before = page.read_text(encoding="utf-8")
    s = before
    date, ym = deals["date"], deals["kor_ym"]

    # 1) 기준 날짜·개수
    union = {}
    for d in ANJU_DRINKS:
        for role in ("mains", "sides"):
            for it in pools[d["key"]][role]:
                union[(it["brand_code"], it["name"], it["price"], it.get("promo"))] = it
    total = len(union)
    meta = (f'{date} 기준 · 안주류 행사 상품 <b>{total:,}개</b> 중에서 조합 · '
            f'<span class="ago" data-ago="{date}"></span> · 매일 새벽 갱신')

    # 2) 브랜드별 개수
    counts = {b: sum(1 for it in union.values() if it["brand_code"] == b) for b in ANJU_BRANDS}
    brands = " · ".join(f'<b>{BRAND_LABEL[b]}</b> {counts[b]:,}개' for b in ANJU_BRANDS)

    # 3) 주종별 요약 표 — 주종마다 대표 안주 3가지를 오늘 값이 좋은 순서로 보여 준다
    trs = []
    for d in ANJU_DRINKS:
        mains = pools[d["key"]]["mains"]
        names, seen_fam = [], set()
        for token in d.get("examples", []):
            cands = [it for it in mains if token in it["name"]]
            # 그 낱말이 주인공인 상품을 앞에 — 여러 요리가 섞인 이름(오징어한돈육포 등)은 뒤로
            cands.sort(key=lambda it: (len(anju_dishes(it["name"])),
                                       anju_dish(it["name"]) != token,
                                       -(it["price"] - unit_price(it["price"], it.get("promo") or ""))))
            for it in cands:
                if anju_fam_sig(it["name"]) in seen_fam:
                    continue
                seen_fam.add(anju_fam_sig(it["name"]))
                names.append(f'{esc(it["name"])} <small>({BRAND_LABEL[it["brand_code"]]} '
                             f'{esc(it.get("promo") or "")} {won(unit_price(it["price"], it.get("promo") or ""))})</small>')
                break
        trs.append(f'<tr><td class="dr"><b>{d["emoji"]} {d["name"]}</b><br><small>{d["note"]}</small></td>'
                   f'<td>{d["match"]}</td><td class="num">{len(mains):,}개</td>'
                   f'<td class="ex">{"<br>".join(names) or "-"}</td></tr>')

    # 4) 오늘의 추천 조합 3가지 — 날짜를 씨앗으로 고정
    rnd = random.Random(int(deals["date"].replace("-", "")))
    picks, used_fam = [], set()
    for key, tag in (("beer", "혼술"), ("soju", "혼술"), ("highball", "혼술")):
        st = _anju_pick_set(pools, key, rnd, used=used_fam)
        if st:
            picks.append((st, key, tag))
    if not picks:
        sys.exit("plus/anju: 오늘의 추천 조합을 만들지 못했습니다 — 안주 풀을 확인하세요.")

    # 카드마다 #번호·소제목 — 세트끼리 같은 상품·계열이 겹쳐도 제목만 보고 구분되게 한다
    costs = [st["cost"] for st, _, _ in picks]
    sub_used: set[str] = set()
    pick_html = []
    for i, (st, key, tag) in enumerate(picks):
        body = anju_set_sub(st, key, pools)
        fam = anju_fam_label(st["items"][0]["name"])
        if len(picks) > 1:
            base_tier = ("가성비" if st["cost"] == min(costs)
                         else ("든든" if st["cost"] == max(costs) else "균형"))
        else:
            base_tier = "균형"
        tiers = [base_tier] + [t for t in ("실속", "균형", "든든") if t != base_tier]
        cands: list[str] = []
        for t in tiers:
            cands.append(f"{t} {body}".strip())
            if fam:
                cands.append(f"{t} {body}·{fam}".strip())
        sub = next((c for c in cands if c not in sub_used), f"{base_tier} {body} {i + 1}".strip())
        sub_used.add(sub)
        pick_html.append(anju_set_html(st, key, tag, i + 1, sub))

    s = _replace_marker(s, "ANJU_META", meta, "plus/anju 기준 줄")
    s = _replace_marker(s, "ANJU_BRANDS", brands, "plus/anju 브랜드 줄")
    s = _replace_marker(s, "ANJU_TABLE", "".join(trs), "plus/anju 주종 표")
    s = _replace_marker(s, "ANJU_PICKS", "".join(pick_html), "plus/anju 추천 조합")

    # 5) 자료 스크립트 판(날짜)과 구조화 데이터 dateModified
    s = re.sub(r"anju-data\.js\?v=\d+", f"anju-data.js?v={date.replace('-', '')}", s)
    s = re.sub(r'("dateModified":")[^"]*(")', rf"\g<1>{date}\g<2>", s)

    # 6) sitemap.xml 에 없으면 /plus/fridge/ 뒤에 한 번 넣는다(lastmod 는 sync_sitemap_daily 가 맞춘다)
    sm_path = ROOT / "sitemap.xml"
    sm = sm_path.read_text(encoding="utf-8")
    if "https://gguldeal.kr/plus/anju/" not in sm:
        block = (f"  <url>\n    <loc>https://gguldeal.kr/plus/anju/</loc>\n    <lastmod>{date}</lastmod>\n"
                 f"    <changefreq>daily</changefreq>\n    <priority>0.8</priority>\n  </url>\n")
        anchor = "https://gguldeal.kr/plus/fridge/"
        if anchor in sm:
            i = sm.find(anchor)
            end = sm.find("  </url>\n", i) + len("  </url>\n")
            sm = sm[:end] + block + sm[end:]
        else:
            sm = sm.replace("</urlset>", block + "</urlset>")
        if not dry:
            sm_path.write_text(sm, encoding="utf-8")
        logs.append("sitemap.xml: /plus/anju/ URL 추가")

    _apply(page, before, s, dry, logs,
           f"plus/anju/: 안주 {total:,}개 · {date} 기준으로 요약 표·추천 조합 다시 그림")
    return logs


# ── 10. 오늘 날씨별 옷차림 (/plus/weather-outfit/)
#
#   날씨 자체는 페이지가 Open-Meteo 공개 API 에서 바로 받아 오고(키 없음),
#   여기서는 deals.json 의 1+1·2+1 행사 상품 중 '날씨와 관련된 것'만 네 묶음으로 나눠
#   plus/weather-outfit/index.html 의 <!--WX_DEALS--> 자리에 매일 새로 넣는다.
#
#     cold — 핫팩·따뜻한 차·립밤·호빵    (기온 8°C 이하)
#     rain — 우산·우비                   (지금은 행사 목록에 거의 없어 안내 문구만)
#     hot  — 생수·아이스티·이온음료       (기온 23°C 이상)
#     dry  — 립밤·로션·KF 마스크          (습도 40% 아래·미세먼지 나쁨)
WX_CONDITIONS = [
    {"key": "cold", "emoji": "❄️", "name": "추울 때 — 핫팩·따뜻한 차",
     "tip": "기온 8°C 이하거나 체감이 0°C 아래일 때 챙길 것. 오늘 1+1·2+1 행사 상품이에요.",
     "q": "핫팩",
     "groups": [
         ("핫팩·손난로", re.compile(r"핫팩|온열팩|손난로|발열|보온")),
         ("따뜻한 차", re.compile(r"쌍화|생강|헛개|대추|홍삼|보리차|결명자|유자차|레몬차|국화차|둥굴레")),
         ("따뜻한 간식", re.compile(r"코코아|핫초코|초코라떼|호빵|붕어빵|찐빵|어묵|오뎅")),
         ("립밤", re.compile(r"립밤|립케어")),
     ]},
    {"key": "rain", "emoji": "🌧️", "name": "비·눈 올 때",
     "tip": "편의점 1+1 행사에는 우산이 거의 올라오지 않아요. 비 예보가 있으면 매장에서 바로 사는 편이 빠릅니다.",
     "q": "우산",
     "groups": [
         ("우산·우비", re.compile(r"우산|양산|판초|우비|레인코트|장화|방수")),
     ]},
    {"key": "hot", "emoji": "🔥", "name": "더울 때 — 생수·아이스티",
     "tip": "기온 23°C 이상이거나 습도가 높을 때. 2+1은 3개를 한 번에 계산해야 행사가 붙어요.",
     "q": "생수",
     "groups": [
         ("생수", re.compile(r"생수|삼다수|백산수|아이시스|미네랄워터")),
         ("이온음료", re.compile(r"이온|게토|포카리|파워에이드")),
         ("아이스티·아이스커피", re.compile(r"아이스티|아이스커피|콜드브루|제로아이스|아이스아메리카노")),
         ("선케어", re.compile(r"선크림|선스틱|선스프레이")),
         ("아이스크림", re.compile(r"아이스크림|파인트|빙과|빠삐코|월드콘|메로나|투게더|스크류바|죠스바|구구콘")),
     ]},
    {"key": "dry", "emoji": "🍂", "name": "건조·미세먼지 — 립밤·로션·마스크",
     "tip": "습도 40% 아래로 떨어지거나 미세먼지가 나쁠 때 챙길 것.",
     "q": "립밤",
     "groups": [
         ("립밤·보습", re.compile(r"립밤|립케어|핸드크림|바디로션|보습")),
         ("KF 마스크", re.compile(r"KF94|KF80|비말|덴탈마스크")),
     ]},
]
WX_PRICE_MAX = 20000   # 이보다 비싼 것(선물세트·대용량)은 빼고 고른다
WX_PER_CAT = 8         # 한 묶음에 보여 줄 상품 수 상한(페이지가 길어지지 않게)


def wx_keys(name: str) -> set:
    """이름이 사실상 같은 상품(용량·병·펫 표기만 다른 것)을 한 가족으로 묶는 서명들.

    앞 8자(같은 브랜드의 비슷한 이름)와 끝 3자(편의점마다 이름을 조금 다르게 적은
    같은 제품 — 동화 부채표쌍화원 / 동화약품 쌍화원)를 함께 본다. 하나라도 겹치면 같은 것으로 본다.
    """
    n = re.sub(r"\d+(?:\.\d+)?\s*(?:ml|mL|ML|g|kg|G|입|p|P|매|개)?", "", name or "")
    c = re.sub(r"[^0-9a-z가-힣]", "", n.lower())
    return {"p:" + c[:8], "t:" + c[-3:]}


def wx_rows(deals: dict, groups: list, seen: set, per_group: int = 2) -> list[dict]:
    """묶음별로 값이 싼 것부터, 브랜드가 겹치지 않게 한 묶음에 2개까지 고른다."""
    out: list[dict] = []
    for label, pat in groups:
        cand = [it for it in deals["priced"]
                if (it.get("promo") or "") in PROMOS
                and 0 < (it.get("price") or 0) <= WX_PRICE_MAX
                and pat.search(it.get("name") or "")]
        cand.sort(key=lambda it: (unit_price(it["price"], it.get("promo") or ""), it["price"], it["name"]))
        chosen, brands, local = [], set(), set(seen)
        for it in cand:                      # 1차 — 브랜드가 겹치지 않는 것부터
            if len(chosen) >= per_group:
                break
            keys = wx_keys(it["name"])
            if it["brand_code"] in brands or (keys & local):
                continue
            chosen.append(it)
            brands.add(it["brand_code"])
            local |= keys
        for it in cand:                      # 2차 — 모자라면 브랜드 상관없이
            if len(chosen) >= per_group:
                break
            keys = wx_keys(it["name"])
            if it in chosen or (keys & local):
                continue
            chosen.append(it)
            local |= keys
        for it in chosen:
            seen |= wx_keys(it["name"])
            out.append({"it": it, "group": label})
    return out


def wx_item_html(it: dict) -> str:
    promo = it.get("promo") or ""
    b = it["brand_code"]
    cls = "p21" if promo == "2+1" else "p11"
    return ('<li><a class="nm" href="/?q=' + quote(it["name"]) + '">'
            f'<span class="bch {BRAND_CLS[b]}">{BRAND_LABEL[b]}</span>{esc(it["name"])}</a>'
            f'<span class="pr"><span class="pg {cls}">{esc(promo)}</span>{won(it["price"])}'
            f'<br>개당 <b>{won(unit_price(it["price"], promo))}</b></span></li>')


# ── 방한용품(겨울 착장 카드 아래) ───────────────────
#   착장 사진 아래에 '오늘 편의점에서 1+1·2+1로 사는 방한용품'을 붙인다.
#   실제 deals.json 에 있는 것만, 없으면 없다고 그대로 적는다.
WINTER_GROUPS = [
    ("핫팩·온열팩", re.compile(r"핫팩|온열|손난로|발열시트|보온팩|핫시트")),
    ("장갑", re.compile(r"장갑")),
    ("목도리·넥워머", re.compile(r"목도리|머플러|넥워머|목워머|귀마개|방한")),
    ("방한 마스크", re.compile(r"방한|기모마스크|넥마스크|보온마스크")),
    ("기모양말·레그워머", re.compile(r"양말|레그워머|타이즈|레깅스|수면양말")),
    ("보온용품", re.compile(r"담요|무릎|찜질|핫패드|발열|온수")),
]
WINTER_PRICE_MAX = 20000
WINTER_MAX = 8          # 카드 그리드에 올릴 최대 개수


def wx_winter_rows(deals: dict) -> list[dict]:
    rows, seen = [], set()
    for label, pat in WINTER_GROUPS:
        for it in deals["priced"]:
            if (it.get("promo") or "") not in PROMOS:
                continue
            if not (0 < (it.get("price") or 0) <= WINTER_PRICE_MAX):
                continue
            if not pat.search(it.get("name") or ""):
                continue
            keys = wx_keys(it["name"])
            if keys & seen:
                continue
            seen |= keys
            rows.append({"it": it, "group": label})
    rows.sort(key=lambda r: (r["group"], unit_price(r["it"]["price"], r["it"].get("promo") or "")))
    return rows


def wx_winter_card(it: dict, group: str) -> str:
    promo = it.get("promo") or ""
    b = it["brand_code"]
    tag = "2+1" if promo == "2+1" else "1+1"
    img = it.get("img") or ""
    if img:
        media = f'<img class="wv-im" src="{esc(img)}" alt="" loading="lazy" decoding="async">'
    else:
        media = f'<span class="wv-noim" aria-hidden="true">{WINTER_EMOJI.get(group, "🧣")}</span>'
    return (f'<a class="wv-card" href="/?q={quote(it["name"])}" aria-label="{esc(BRAND_LABEL[b])} {esc(it["name"])} {esc(promo)}">'
            f'{media}'
            f'<span class="wv-nm"><span class="bch {BRAND_CLS[b]}">{BRAND_LABEL[b]}</span>{esc(it["name"])}</span>'
            f'<span class="wv-pr"><span class="wv-tag">{esc(tag)}</span><b>{won(it["price"])}</b>'
            f'<span>개당 {won(unit_price(it["price"], promo))}</span></span></a>')


WINTER_EMOJI = {"핫팩·온열팩": "🔥", "장갑": "🧤", "목도리·넥워머": "🧣",
                "방한 마스크": "😷", "기모양말·레그워머": "🧦", "보온용품": "🛏️"}


def wx_winter_more(deals: dict, used: set) -> str:
    """방한용품이 적은 날 보태 보여 줄 것 — 같은 날 실제 행사 중 따뜻한 차·립밤·호빵.
    방한용품 개수에는 넣지 않고 '함께 챙길 것'으로 따로 적는다."""
    pat = re.compile(r"쌕화|생강|헛개|대추|홍삼|보리차|결명자|유자차|레몬차|국화차|둥굴레|코코아|핫초코|초코라떼|호빵|붕어빵|진빵|어묵|립밤|립케어")
    out, seen = [], set(used)
    for it in deals["priced"]:
        if (it.get("promo") or "") not in PROMOS or not (0 < (it.get("price") or 0) <= WINTER_PRICE_MAX):
            continue
        if not pat.search(it.get("name") or ""):
            continue
        keys = wx_keys(it["name"])
        if keys & seen:
            continue
        seen |= keys
        out.append(it)
    out.sort(key=lambda it: unit_price(it["price"], it.get("promo") or ""))
    out = out[:5]
    if not out:
        return ""
    lis = "".join(wx_item_html(it) for it in out)
    return ('<div class="wv-more" style="grid-column:1/-1;">'
            '<p class="wv-sub">☕ 함께 챙기면 좋은 것 — 따뜻한 차·립밤·호빵</p>'
            f'<ul class="wx-items">{lis}</ul>'
            '<a class="wx-more" href="/?q=%EC%83%81%EA%B0%95">‘따뜻한 차’ 상품 전체 보기 →</a></div>')


def wx_winter_block(deals: dict) -> tuple[str, int]:
    rows = wx_winter_rows(deals)[:WINTER_MAX]
    used = set()
    for r in rows:
        used |= wx_keys(r["it"]["name"])
    if not rows:
        empty = ('<p class="wv-empty">오늘 편의점 4사 1+1·2+1 행사 목록에는 방한용품(핫팩·장갑·목도리·넥워머·기모양말)이 '
                 '<b>0건</b>입니다. 행사 목록은 매일 새벽 새로 받아 오니 내일 다시 확인해 주세요.</p>')
        return empty + wx_winter_more(deals, used), 0
    html = "".join(wx_winter_card(r["it"], r["group"]) for r in rows)
    if len(rows) == 1:   # 한 개뿐인 날은 가로로 눕혀 한 줄로 보여 준다
        html = html.replace('<a class="wv-card"', '<a class="wv-card wv-one"', 1)
    if len(rows) < 4:
        html += ('<p class="wv-empty" style="grid-column:1/-1;text-align:left;">오늘은 방한용품 행사가 적은 날이에요. '
                 '아래에 같은 날 행사 중인 따뜻한 차·립밤도 함께 모았습니다.</p>')
    html += wx_winter_more(deals, used)
    return html, len(rows)


def wx_block(cond: dict, rows: list[dict]) -> str:
    head = (f'<div class="wx-cat" data-cat="{cond["key"]}">'
            f'<div class="wx-cat-h"><b>{cond["emoji"]} {cond["name"]}</b>'
            '<span class="wx-now-tag" hidden>지금 날씨</span></div>'
            f'<p class="wx-cat-tip">{cond["tip"]}</p>')
    if rows:
        body = '<ul class="wx-items">' + "".join(wx_item_html(r["it"]) for r in rows) + "</ul>"
        more = f'<a class="wx-more" href="/?q={quote(cond["q"])}">‘{cond["q"]}’ 상품 전체 보기 →</a>'
    else:
        body = ('<p class="wx-cat-tip" style="margin:0 !important;">오늘 행사 목록에는 이 묶음 상품이 없어요. '
                '행사는 매일 새벽 새로 받습니다.</p>')
        more = ""
    return head + body + more + "</div>"


def sync_weather_outfit(deals: dict, dry: bool) -> list[str]:
    logs: list[str] = []
    page = ROOT / "plus" / "weather-outfit" / "index.html"
    if not page.is_file():
        sys.exit("plus/weather-outfit/index.html 이 없습니다 — 날씨 옷차림 페이지를 확인하세요.")

    date = deals["date"]
    seen: set = set()
    blocks, total, parts = [], 0, []
    for cond in WX_CONDITIONS:
        rows = wx_rows(deals, cond["groups"], seen)[:WX_PER_CAT]
        total += len(rows)
        if rows:
            parts.append(f'{cond["name"].split(" — ")[0]} {len(rows)}')
        blocks.append(wx_block(cond, rows))

    before = page.read_text(encoding="utf-8")
    # 방한용품 블록은 날씨 묶음 개수와 상관없이 늘 갱신한다(0건이면 0건이라고 적는다)
    winter_html, winter_n = wx_winter_block(deals)
    s = _replace_marker(before, "WX_WINTER", winter_html, "plus/weather-outfit 방한용품 목록")
    s = re.sub(r'(<div id="wxWinter" data-count=")[^"]*(")', rf'\g<1>{winter_n}\g<2>', s)
    if total < 4:
        # 이 페이지만의 문제로 매일 도는 동기화 전체를 멈추지 않는다 — 날씨 묶음은 어제 화면을 그대로 두고 기록만 남긴다
        _apply(page, before, s, dry, logs, f"plus/weather-outfit/: 방한용품 {winter_n}건만 다시 그림")
        return logs + [f"plus/weather-outfit/: 날씨 관련 행사 상품이 {total}개뿐이라 날씨 묶음은 그대로 둡니다(분류 낱말 확인)"]

    # 2027-01-02: '날씨 관련 N개'가 무엇을 센 것인지 드러나게 묶음별 개수를 함께 적는다
    # (아래 방한용품 N개는 겨울 방한용품만 따로 센 수라 두 숫자가 다른 게 정상이다)
    meta = (f'{date} 기준 · 편의점 1+1·2+1 행사 <b id="wxTotal">{deals["count"]:,}개</b> 중 날씨별 1+1 '
            f'<b>{total}개</b>(' + ' · '.join(parts) + f') · <span class="ago" data-ago="{date}"></span> · 매일 새벽 갱신')

    s = _replace_marker(s, "WX_META", meta, "plus/weather-outfit 기준 줄")
    s = _replace_marker(s, "WX_DEALS", "".join(blocks), "plus/weather-outfit 날씨별 1+1 목록")
    s = re.sub(r'("dateModified":")[^"]*(")', rf"\g<1>{date}\g<2>", s)
    # 제목의 '(2026년 12월)' 이 달이 바뀌어도 낡지 않게 함께 고친다
    s = re.sub(r"\(\d{4}년\s*\d{1,2}월\)", f"({deals['kor_ym']})", s, count=1)

    # sitemap.xml 에 없으면 /plus/anju/ 뒤에 한 번 넣는다(lastmod 는 sync_sitemap_daily 가 맞춘다)
    sm_path = ROOT / "sitemap.xml"
    sm = sm_path.read_text(encoding="utf-8")
    if "https://gguldeal.kr/plus/weather-outfit/" not in sm:
        block = (f"  <url>\n    <loc>https://gguldeal.kr/plus/weather-outfit/</loc>\n    <lastmod>{date}</lastmod>\n"
                 f"    <changefreq>daily</changefreq>\n    <priority>0.8</priority>\n  </url>\n")
        anchor = "https://gguldeal.kr/plus/anju/"
        if anchor in sm:
            i = sm.find(anchor)
            end = sm.find("  </url>\n", i) + len("  </url>\n")
            sm = sm[:end] + block + sm[end:]
        else:
            sm = sm.replace("</urlset>", block + "</urlset>")
        if not dry:
            sm_path.write_text(sm, encoding="utf-8")
        logs.append("sitemap.xml: /plus/weather-outfit/ URL 추가")

    _apply(page, before, s, dry, logs,
           f"plus/weather-outfit/: 날씨 관련 1+1 {total}개 · {date} 기준으로 다시 그림")
    return logs


def sync_free_coupons(dry: bool) -> list[str]:
    """plus/free-deals/ 실시간 무료쿠폰 블록을 새로 긁어 다시 그린다.

    네트워크가 막히거나 새 소식이 너무 적으면 어제 화면을 그대로 둔다.
    (수집기 본체는 deals-collector/fetch_free_coupons.py)
    """
    if dry:
        return ["plus/free-deals/: 미리보기라 무료쿠폰 수집은 건너뜀"]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import fetch_free_coupons as ffc  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        return [f"plus/free-deals/: 수집기 불러오기 실패({type(e).__name__}) — 어제 화면 유지"]
    try:
        # 새 소식이 8건 미만이면 기존 화면 항목을 이어 붙여서라도 날짜·'N일 전'을 오늘 기준으로 새로 그린다
        ok, items, meta = ffc.refresh(dry=False)
        if not ok:
            return [f"plus/free-deals/: 새 소식 {len(items)}건뿐 — 어제 화면 유지"]
        merged = meta.get("merged") or 0
        return [f"plus/free-deals/: 실시간 무료쿠폰 {len(items)}건"
                + (f"(새 {len(items) - merged} + 이어 씀 {merged})" if merged else "")
                + f" · {meta['now']:%m/%d %H:%M} 기준 — 갱신"]
    except Exception as e:  # noqa: BLE001
        return [f"plus/free-deals/: 무료쿠폰 수집 실패({type(e).__name__}) — 어제 화면 유지"]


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
    logs += sync_free_coupons(args.dry_run)
    logs += sync_anju(deals, args.dry_run)
    logs += sync_weather_outfit(deals, args.dry_run)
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
