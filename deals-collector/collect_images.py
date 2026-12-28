#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""상품 사진 보강 — 공개 편의점 행사 목록(dongnemart.com)의 공식 상품 사진으로 deals.json 의 빈 img 를 채운다.

왜 필요한가
  CU(cu.bgfretail.com)·GS25(gs25.gsretail.com) 공식 사이트는 해외/데이터센터 IP 접속을 막아
  GitHub Actions 러너에서는 행사 목록만 긁고 상품 사진은 대부분 못 가져온다(편의점도감 집계 경로도
  바코드가 겹치는 상품만 사진이 있다). dongnemart.com/cvs/* 는 같은 공식 행사 목록을 페이지 안에
  JSON(#cvs-data)으로 통째로 담고 있고, 사진 주소도 각 사의 공식 이미지 서버를 그대로 쓴다.

  CU  : https://tqklhszfkvzk6518638.edge.naverncp.com/product/{바코드}.png   (CU 공식 상품 이미지)
  GS25: https://image.woodongs.com/imgsvr/wdlvyItem/BGD_*.jpg                (우리동네GS 상품 이미지)
  7E  : https://www.7-eleven.co.kr/upload/product/...                        (세븐일레븐 공식)
  E24 : https://msave.emart24.co.kr/cmsbo/upload/nHq/plu_image/500x500/...   (이마트24 공식)

사용법
  python3 deals-collector/collect_images.py                     # deals.json 채우고 img_map.json 저장
  python3 deals-collector/collect_images.py --dry-run           # 집계만
  python3 deals-collector/collect_images.py --write-map-only     # 매핑만 갱신

만든 결과는 deals-collector/img_map.json 에 남고, fetch_deals.py 가 수집 직후 이 파일을 다시 입혀
다음 날 자동 수집에서도 사진이 유지된다. 사진을 못 찾은 상품은 그대로 두어 사이트에서 🛍️ 아이콘으로 보인다.

요청은 한 번에 하나씩, 사이에 지연을 둔다(사이트에 부담을 주지 않는다).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

KST = timezone(timedelta(hours=9))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
PAGES = (
    ("cu", "https://dongnemart.com/cvs/cu"),
    ("gs25", "https://dongnemart.com/cvs/gs25"),
    ("7eleven", "https://dongnemart.com/cvs/7eleven"),
    ("emart24", "https://dongnemart.com/cvs/emart24"),
)
REFERER = "https://dongnemart.com/cvs"
BRAND_CODE = {"cu": "CU", "gs25": "GS25", "7eleven": "7E", "emart24": "E24"}
BRAND_ORDER = ["CU", "GS25", "7E", "E24"]
PROMOS = ("1+1", "2+1")
FUZZY_MIN = 0.93          # 이름이 이만큼 비슷하고 가격이 같을 때만 사진을 붙인다


def now_kst() -> datetime:
    return datetime.now(KST)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def http_text(url: str, referer: str | None = None) -> str:
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9",
        "Referer": referer or REFERER,
    }
    last: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last = e
            if 400 <= e.code < 500 and e.code not in (403, 429):
                break
        except Exception as e:            # noqa: BLE001
            last = e
        time.sleep(4 + attempt * 4)
    raise RuntimeError(f"{url} 요청 실패: {last}")


def _parse_compact(d: dict, slug: str) -> list[list]:
    """새 형식(2026-12 말~): 페이지마다 한 브랜드의 r 배열만 담는다.

    cvs.js 의 매핑 그대로 — b=P.b[r[0]], t=P.t[r[1]], n=r[2], p=r[3],
    i=P.p[r[4]]+r[5], c=P.c[r[6]].  반환 행은 옛 형식 [brand, promo, name, price, img].
    """
    brand = str(d.get("brand") or slug)
    bases = d.get("p") or []
    types = d.get("t") or []
    rows: list[list] = []
    for r in d.get("r") or []:
        if not isinstance(r, (list, tuple)) or len(r) < 6:
            continue
        name, price = str(r[2] or ""), r[3]
        try:
            base = str(bases[int(r[4])]) if r[4] is not None and int(r[4]) < len(bases) else ""
        except (TypeError, ValueError, IndexError):
            base = ""
        path = str(r[5] or "")
        img = (base + path) if path else ""
        try:
            promo = str(types[int(r[1])]) if r[1] is not None and int(r[1]) < len(types) else ""
        except (TypeError, ValueError, IndexError):
            promo = ""
        rows.append([brand, promo, name, price, img])
    return rows


def fetch_source() -> tuple[list[list], str]:
    """dongnemart 4사 행사 목록의 상품 사진 주소를 읽는다.

    옛 형식은 #cvs-data JSON 한 페이지(4사 전체 items)였고, 2026-12 말부터는
    브랜드별 페이지의 #c-data JSON(r 압축 배열)으로 바뀌어 4페이지를 모두 읽는다.
    """
    items: list[list] = []
    checked = ""
    errors: list[str] = []
    for slug, url in PAGES:
        try:
            body = http_text(url, REFERER)
        except Exception as e:               # noqa: BLE001
            errors.append(f"{slug}: {e}")
            continue
        m = re.search(r'<script type="application/json" id="(?:cvs-data|c-data)">(.*?)</script>',
                      body, re.S)
        if not m:
            errors.append(f"{slug}: JSON 없음")
            continue
        data = json.loads(m.group(1))
        if isinstance(data, dict) and isinstance(data.get("r"), list):
            items.extend(_parse_compact(data, slug))
        else:                                # 옛 형식: 한 페이지에 4사 전체 items
            items.extend(data.get("items") or [])
            if not checked:
                k = re.search(r"\((\d{1,2}\.\d{1,2} \d{1,2}:\d{2}) 확인\)", body)
                if k:
                    checked = k.group(1)
            break
        if not checked:
            k2 = re.search(r"(\d{1,2})월\s*(\d{1,2})일\s*(\d{1,2}:\d{2})\s*확인", body)
            if k2:
                checked = f"{k2.group(1)}.{k2.group(2)} {k2.group(3)}"
        time.sleep(1.5)
    if not items:
        raise RuntimeError("dongnemart 행사 JSON 을 찾지 못했습니다: " + "; ".join(errors))
    return items, checked


def fetch_woodongs() -> list[list]:
    """우리동네GS 공식 상품 목록(product.woodongs.com/items) — GS25 픽업·배달 상품 526개.

    GS25 행사 목록 자체는 아니지만, 같은 상품이 여기에도 있으면 공식 GS25 상품 사진을 쓸 수 있다.
    각 페이지의 JSON-LD ItemList(name·image)에서 이름↔사진만 꺼낸다. (6페이지)
    """
    rows: list[list] = []
    for page in range(1, 7):
        body = http_text(f"https://product.woodongs.com/items?page={page}",
                         referer="https://product.woodongs.com/items")
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', body, re.S):
            try:
                doc = json.loads(block)
            except ValueError:
                continue
            if doc.get("@type") != "CollectionPage":
                continue
            for el in (doc.get("mainEntity") or {}).get("itemListElement") or []:
                item = el.get("item") or {}
                name, img = item.get("name"), item.get("image")
                price = (item.get("offers") or {}).get("price")
                if name and img:
                    # [brand, promo, name, price, img] — 행사유형은 모르므로 빈 값(가격 맞을 때만 사용)
                    rows.append(["gs25", "", name, price, img])
        time.sleep(2)
    return rows


CVS_CATALOG = "https://cvsprice.com/catalog-data.php"
CVS_HOME = "https://cvsprice.com/"
CVS_STORE_BRAND = {"CU": "cu", "GS25": "gs25", "세븐일레븐": "7eleven", "이마트24": "emart24"}


def fetch_cvsprice() -> list[list]:
    """CVSprice 공개 카탈로그(2만여 상품) — 4사 상품명·가격·사진.

    GS25 공식 사이트가 사라진 뒤에도 행사 상품 대부분은 다른 체인이나 이전 달에
    같은 이름으로 팔린 적이 있고, CVSprice 는 그 상품 사진을 자기 서버(images/*.jpg)에
    모아 둔다. 같은 상품이면 체인이 달라도 사진은 같으므로 이름·가격으로 대조해 쓴다.
    카탈로그는 페이지가 부르는 catalog-data.php?v=... 의 __INITIAL_DATA__.rawItems 배열이다.
    (v 값은 페이지 HTML 에 들어 있어 매번 페이지에서 읽는다 — 고정 주소로 부르면 400)
    """
    home = http_text(CVS_HOME, referer=CVS_HOME)
    m = re.search(r"/catalog-data\.php\?v=([0-9a-f]+)", home)
    url = f"{CVS_CATALOG}?v={m.group(1)}" if m else CVS_CATALOG
    body = http_text(url, referer=CVS_HOME)
    arr = re.search(r"__INITIAL_DATA__\.rawItems\s*=\s*(\[.*?\]);", body, re.S)
    if not arr:
        raise RuntimeError("CVSprice 카탈로그 배열을 찾지 못했습니다")
    rows: list[list] = []
    for it in json.loads(arr.group(1)):
        brand = CVS_STORE_BRAND.get(str(it.get("store") or ""))
        name, img = str(it.get("name") or ""), str(it.get("local_img") or "")
        if not brand or not name or not img:
            continue
        rows.append([brand, "", name, it.get("price"), CVS_HOME + img.lstrip("/"), "cvsprice"])
    return rows


def norm(name: str) -> str:
    """상품명 비교용 정규화 — 공백·괄호·기호를 떼고 영문은 소문자로."""
    s = name.strip().lower()
    s = re.sub(r"[\[\](){}<>·.,/\\|_+\-~^'\"`]", "", s)
    s = re.sub(r"\s+", "", s)
    s = s.replace("㎖", "ml").replace("㎏", "kg").replace("ｇ", "g")
    return s


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="공개 행사 목록의 공식 상품 사진으로 deals.json 보강")
    ap.add_argument("--deals", default=str(here.parent / "deals.json"))
    ap.add_argument("--map-out", default=str(here / "img_map.json"))
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 집계만")
    ap.add_argument("--write-map-only", action="store_true", help="deals.json 은 두고 매핑만 갱신")
    args = ap.parse_args()

    print(f"[{iso(now_kst())}] 상품 사진 보강 시작")
    source_items, checked = fetch_source()
    print(f"  원본 {len(source_items)}개 (dongnemart 확인 {checked or '?'})")
    try:
        extra = fetch_woodongs()
        print(f"  우리동네GS 상품 목록 {len(extra)}개 추가 확인")
        source_items = source_items + extra
    except Exception as e:                       # 보조 경로가 실패해도 본 작업은 계속
        print(f"  ! 우리동네GS 목록 건너뜀: {type(e).__name__}: {e}")

    try:                                         # 사용자가 모아 둔 상품-이미지 JSON (img_sources/)
        import img_sources
        hand = img_sources.load()
        if hand:
            print(f"  직접 모은 목록 {len(hand)}건 추가 확인 (img_sources/)")
            source_items = source_items + hand
    except Exception as e:
        print(f"  ! img_sources/ 건너뜀: {type(e).__name__}: {e}")

    try:                                         # CVSprice 공개 카탈로그 (2만여 상품 사진)
        cvs = fetch_cvsprice()
        print(f"  CVSprice 카탈로그 {len(cvs)}건 추가 확인")
        source_items = source_items + cvs
    except Exception as e:
        print(f"  ! CVSprice 카탈로그 건너뜀: {type(e).__name__}: {e}")
    # 브랜드별 색인: 정규화 이름 → 후보들
    index: dict[str, dict[str, list[tuple]]] = {b: {} for b in BRAND_ORDER}
    for row in source_items:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        raw_brand = str(row[0]).lower()
        brand = BRAND_CODE.get(raw_brand)
        if not brand:
            continue
        promo = str(row[1] or "")
        if promo and promo not in PROMOS:   # 행사유형이 있는 행은 1+1·2+1 만 (없으면 가격으로만 대조)
            continue
        name, price, img = str(row[2] or ""), row[3], str(row[4] or "")
        if not name or not img:
            continue
        src = "cvsprice" if len(row) > 5 and row[5] == "cvsprice" else "dongnemart"
        key = norm(name)
        if not key:
            continue
        index[brand].setdefault(key, []).append((name, price, promo, img, src))
    for b in BRAND_ORDER:
        print(f"  · {b:<5} 사진 있는 상품 {sum(len(v) for v in index[b].values()):>5}개 "
              f"(이름 {len(index[b])}종)")

    def pick(brand: str, key: str, price, promo) -> tuple | None:
        cands = index[brand].get(key)
        if not cands:
            return None
        if len(cands) == 1:
            return cands[0]
        # 같은 이름이 여럿이면 행사유형 우선, 그다음 가격 일치
        same_promo = [c for c in cands if c[2] == promo] or cands
        same_all = [c for c in same_promo if price and c[1] == price]
        return (same_all or same_promo)[0]

    def fuzzy(brand: str, name: str, price, promo) -> tuple | None:
        """정확히 같은 이름이 없을 때 — 가격·행사유형이 같고 이름이 거의 같으면 붙인다."""
        if not price:
            return None
        best, best_r = None, 0.0
        for cands in index[brand].values():
            for c in cands:
                if c[1] != price or c[2] != promo:
                    continue
                r = SequenceMatcher(None, norm(name), norm(c[0])).ratio()
                if r > best_r:
                    best, best_r = c, r
        return best if best is not None and best_r >= FUZZY_MIN else None

    def contained(brand: str, name: str, price, promo) -> tuple | None:
        """한쪽 이름이 다른 쪽을 통째로 품고 있고 가격·행사유형이 같으면 같은 상품으로 본다.

        예) deals "19+ 롯데 클라우드논알콜캔350" ↔ 원본 "롯데)클라우드논알콜캔350" (같은 1,500원)
            deals "삼양1963"                  ↔ 원본 "삼양)삼양1963"
        """
        if not price:
            return None
        key = norm(name)
        if not key:
            return None
        best = None
        for c in index[brand].values():
            for cand in c:
                if cand[1] != price or cand[2] != promo:
                    continue
                other = norm(cand[0])
                if key in other or other in key:
                    if best is None or abs(len(other) - len(key)) < abs(len(norm(best[0])) - len(key)):
                        best = cand
        return best

    def cross_brand(brand: str, name: str, price, promo) -> tuple | None:
        """다른 편의점 목록에 같은 이름·같은 가격으로 올라 있는 같은 제조사 상품.

        편의점 PB 상품이 아니라 제조사 상품(예: 롯데)펩시제로라임500ML)은 어느 체인에서 팔든
        같은 물건이라 다른 체인의 공식 상품 사진을 써도 된다. 이름과 가격이 모두 같을 때만.
        """
        if not price:
            return None
        key = norm(name)
        if not key:
            return None
        for other_brand in BRAND_ORDER:
            if other_brand == brand:
                continue
            for cand in index[other_brand].get(key, []):
                if cand[1] == price:
                    return cand
        return None

    TEAM_TOKENS = {"kia", "kt", "lg", "nc", "ssg", "두산", "롯데", "삼성", "키움", "한화"}

    def teamless(name: str) -> str | None:
        """이름 끝의 응원팀 표기(예: 롯데 아몬드뼈뼈로(KIA))를 떼어낸 기본 상품명."""
        m = re.match(r"^(.*)\(([^)]+)\)\s*$", name)
        if m and norm(m.group(2)) in TEAM_TOKENS:
            return m.group(1)
        return None

    def team_variant(brand: str, name: str, price) -> tuple | None:
        """응원팀 패키지 상품 — 내용물이 같은 기본 상품의 사진을 쓴다.

        예) "롯데 아몬드뼈뼈로(KIA)" ↔ "롯데)아몬드뼈뼈로(조앤프렌즈)" (同 2,000원)
        가격이 같고 기본 상품명이 한쪽에 통째로 들어 있을 때만 붙인다.
        """
        base = teamless(name)
        if not base or not price:
            return None
        key = norm(base)
        if not key:
            return None
        best, best_gap = None, None
        for other_brand in BRAND_ORDER:
            for cands in index[other_brand].values():
                for cand in cands:
                    if cand[1] != price:
                        continue
                    other = norm(cand[0])
                    if key in other or other in key:
                        gap = abs(len(other) - len(key)) + (0 if other_brand == brand else 3)
                        if best is None or gap < best_gap:
                            best, best_gap = cand, gap
        return best

    overrides: dict = {}
    ov_path = here / "img_overrides.json"
    if ov_path.exists():
        try:
            overrides = (json.loads(ov_path.read_text(encoding="utf-8")) or {}).get("maps") or {}
            print(f"  수동 지정 사진 {sum(len(v) for v in overrides.values())}건 확인 (img_overrides.json)")
        except Exception as e:
            print(f"  ! img_overrides.json 건너뜀: {type(e).__name__}: {e}")

    deals_path = Path(args.deals)
    doc = json.loads(deals_path.read_text(encoding="utf-8"))
    items = doc["items"]

    before = {b: 0 for b in BRAND_ORDER}
    for it in items:
        b = it.get("brand_code")
        if b in before and it.get("img"):
            before[b] += 1

    filled_exact = filled_contained = filled_fuzzy = filled_cross = 0
    filled_team = filled_override = 0
    mapping: dict[str, dict] = {b: {} for b in BRAND_ORDER}
    # 지난번에 적어 둔 이름→사진은 그대로 두고 새로 찾은 것만 더한다
    # (이번에 이미 사진이 있어 건너뛴 상품의 매핑도 남아 다음 달 같은 이름에 다시 붙는다)
    try:
        prev = json.loads(Path(args.map_out).read_text(encoding="utf-8"))
        for b in BRAND_ORDER:
            mapping[b] = dict((prev.get("maps") or {}).get(b) or {})
    except Exception:
        pass
    for it in items:
        brand = it.get("brand_code")
        if brand not in index or it.get("img"):
            continue
        name = it.get("name") or ""
        price, promo = it.get("price"), it.get("promo") or ""
        hit = None
        how = "override"
        ov = (overrides.get(brand) or {}).get(name)
        if isinstance(ov, dict) and ov.get("img"):
            hit = (ov.get("src_name") or name, ov.get("price"), ov.get("promo") or "",
                   ov["img"], ov.get("source") or "cvsprice")
        if hit is None:
            hit = pick(brand, norm(name), price, promo)
            how = "exact"
        if hit is None:
            hit = contained(brand, name, price, promo)
            how = "contained"
        if hit is None:
            hit = fuzzy(brand, name, price, promo)
            how = "fuzzy"
        if hit is None:
            hit = cross_brand(brand, name, price, promo)
            how = "cross_brand"
        if hit is None:
            hit = team_variant(brand, name, price)
            how = "team_variant"
        if hit is None:
            continue
        src_name, src_price, src_promo, img = hit[0], hit[1], hit[2], hit[3]
        src_from = str(hit[4]) if len(hit) > 4 and hit[4] else "dongnemart"
        it["img"] = img                 # --dry-run 이면 아래에서 파일만 쓰지 않는다
        it["img_src"] = src_from
        if how == "exact":
            filled_exact += 1
        elif how == "contained":
            filled_contained += 1
        elif how == "cross_brand":
            filled_cross += 1
        elif how == "team_variant":
            filled_team += 1
        elif how == "override":
            filled_override += 1
        else:
            filled_fuzzy += 1
        mapping[brand][name] = {"src_name": src_name, "price": src_price,
                                "promo": src_promo, "img": img, "match": how,
                                "source": src_from}

    after = {b: 0 for b in BRAND_ORDER}
    for it in items:
        b = it.get("brand_code")
        if b in after and it.get("img"):
            after[b] += 1

    total = len(items)
    total_after = sum(1 for it in items if it.get("img"))
    print(f"  채움: 이름 일치 {filled_exact}개 · 이름 포함 {filled_contained}개 · 이름 유사 {filled_fuzzy}개"
          f" · 타 체인 같은 상품 {filled_cross}개 · 팀 패키지 {filled_team}개 · 수동 지정 {filled_override}개")
    print("  브랜드별 사진 보유:")
    for b in BRAND_ORDER:
        n = sum(1 for it in items if it.get("brand_code") == b)
        print(f"    {b:<5} {before[b]:>5} → {after[b]:>5} / {n:>5}개"
              f"  ({after[b] / max(n, 1) * 100:.0f}%)")
    print(f"  전체  {sum(before.values()):>5} → {total_after:>5} / {total}개"
          f"  ({total_after / max(total, 1) * 100:.0f}%)")

    if args.dry_run:
        print("  (--dry-run: 파일을 쓰지 않았습니다)")
        return 0

    map_doc = {
        "updated_at": iso(now_kst()),
        "source": ("https://dongnemart.com/cvs/ (공개 행사 목록, 각 사 공식 상품 이미지 주소) · "
                   "https://product.woodongs.com/items (우리동네GS 상품 목록) · "
                   "https://cvsprice.com/ (공개 카탈로그 2만여 상품 사진)"),
        "source_checked": checked,
        "counts": {b: len(mapping[b]) for b in BRAND_ORDER},
        "maps": mapping,
    }
    Path(args.map_out).write_text(json.dumps(map_doc, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    print(f"  매핑 저장 → {args.map_out} ({sum(len(v) for v in mapping.values())}건)")

    if not args.write_map_only:
        doc["count_with_img"] = total_after
        for s in doc.get("sources") or []:
            code = s.get("brand_code")
            if code in BRAND_ORDER:
                s["img_count"] = sum(1 for it in items
                                     if it.get("brand_code") == code and it.get("img"))
        meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
        meta["images"] = {
            "filled_at": iso(now_kst()),
            "source": ("https://dongnemart.com/cvs/ + https://product.woodongs.com/items + "
                       "https://cvsprice.com/ + img_sources/ + img_overrides.json"),
            "added": filled_exact + filled_contained + filled_fuzzy + filled_cross + filled_team + filled_override,
            "count_with_img": total_after,
        }
        doc["meta"] = meta
        deals_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  deals.json 갱신 → {deals_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
