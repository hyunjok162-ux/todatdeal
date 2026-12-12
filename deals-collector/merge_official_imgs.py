#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사용자가 직접 모아 준 CU·GS25 공식 상품 사진 JSON 을 deals.json 에 병합한다.

- CU  : https://tqklhszfkvzk6518638.edge.naverncp.com/product/{바코드}.{png|jpg}  (CU 공식)
- GS25: https://image.woodongs.com/... (네이버 이미지 프록시 search.pstatic.net 주소는 src= 안의 원본으로 푼다)

사진이 비어 있거나, 다른 체인(세븐일레븐·이마트24) 사진·제3자 사이트(cvsprice·편의점할인) 사진을
쓰던 상품을 이름이 같은 공식 사진으로 바꾼다. 이름이 같은 상품이 없을 때는 한쪽 이름이 다른 쪽을
통째로 품고 그 후보가 하나뿐일 때만 붙인다(오매칭 방지).

사용법
  python3 deals-collector/merge_official_imgs.py --dry-run   # 집계·표본만
  python3 deals-collector/merge_official_imgs.py            # deals.json · img_map.json 갱신
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
OFFICIAL_HOST = {"CU": "tqklhszfkvzk6518638.edge.naverncp.com", "GS25": "image.woodongs.com"}
THIRD_PARTY = {"cvsprice", "pyeonhalin"}


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def norm(name: str) -> str:
    s = (name or "").strip().lower()
    s = re.sub(r"[\[\](){}<>·.,/\\|_+\-~^'\"`]", "", s)
    s = re.sub(r"\s+", "", s)
    return s.replace("㎖", "ml").replace("㎏", "kg").replace("ｇ", "g")


def decode_img(url: str) -> str:
    """네이버 이미지 프록시 주소는 src= 안의 원본 이미지 주소로 푼다."""
    if "pstatic.net" in url:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        src = (q.get("src") or [""])[0]
        if src.startswith("http"):
            return src
    return url


def entries_of(doc) -> list[tuple[str, str, str, str]]:
    """{브랜드: {행사: [{name, img}]}} → [(브랜드, 행사, 이름, 사진)]"""
    out = []
    for brand, val in doc.items():
        if not isinstance(val, dict):
            continue
        for promo, lst in val.items():
            for x in lst or []:
                if isinstance(x, dict) and x.get("name") and x.get("img"):
                    out.append((brand, promo, x["name"], decode_img(x["img"])))
    return out


def category(it: dict) -> str:
    img = it.get("img")
    if not img:
        return "empty"
    if it.get("img_src") in THIRD_PARTY:
        return it["img_src"]
    host = urllib.parse.urlparse(img).netloc
    if host != OFFICIAL_HOST.get(it.get("brand_code")):
        return "otherbrand"
    return "official"


def main() -> int:
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser(description="사용자 제공 CU·GS25 공식 사진 JSON 병합")
    ap.add_argument("src", nargs="*", help="JSON 파일 경로(들)")
    ap.add_argument("--deals", default=str(here.parent / "deals.json"))
    ap.add_argument("--map", default=str(here / "img_map.json"))
    ap.add_argument("--sources-dir", default=str(here / "img_sources"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", type=int, default=8, help="표본 개수")
    args = ap.parse_args()

    sources = [Path(p) for p in args.src]
    if not sources:
        print("병합할 JSON 경로를 주세요")
        return 2

    rows: list[tuple[str, str, str, str]] = []
    for p in sources:
        doc = json.loads(p.read_text(encoding="utf-8"))
        got = entries_of(doc)
        print(f"  · {p.name}: {len(got)}건")
        rows += got

    index: dict[str, dict[str, list[tuple[str, str, str]]]] = {}
    for brand, promo, name, img in rows:
        if brand not in OFFICIAL_HOST:
            continue
        index.setdefault(brand, {}).setdefault(norm(name), []).append((promo, name, img))
    for brand in index:
        print(f"  {brand}: 사진 {sum(len(v) for v in index[brand].values())}개 · 이름 {len(index[brand])}종")

    deals_path = Path(args.deals)
    doc = json.loads(deals_path.read_text(encoding="utf-8"))
    items = doc["items"]

    def pick(brand: str, key: str, promo: str):
        cands = index.get(brand, {}).get(key)
        if not cands:
            return None
        same = [c for c in cands if c[0] == promo]
        return (same or cands)[0]

    def pack_size(name: str) -> frozenset:
        """묶음 수량 표기(3입·2개·130g*3) — 다르면 다른 상품으로 본다."""
        m = frozenset(re.findall(r"\d+\s*[*xX]\s*\d+|\d+\s*(?:입|개|매|팩|봉)", name))
        return m

    def pick_contained(brand: str, key: str, promo: str, name: str = ""):
        """한쪽 이름이 다른 쪽을 통째로 품고, 그런 후보가 하나뿐일 때만."""
        if len(key) < 6:
            return None
        mine = pack_size(name)
        hits = []
        for k, cands in index.get(brand, {}).items():
            if key in k or k in key:
                for c in cands:
                    if c[0] == promo and pack_size(c[1]) == mine:
                        hits.append(c)
        return hits[0] if len(hits) == 1 else None

    filled: dict[str, int] = {}
    samples: list[str] = []
    for it in items:
        brand = it.get("brand_code")
        if brand not in index:
            continue
        cat = category(it)
        if cat == "official":
            continue
        key = norm(it.get("name"))
        if not key:
            continue
        promo = it.get("promo") or ""
        hit = pick(brand, key, promo)
        how = "exact"
        if hit is None:
            hit = pick_contained(brand, key, promo, it.get("name") or "")
            how = "contained"
        if hit is None:
            continue
        _, src_name, img = hit
        filled[cat] = filled.get(cat, 0) + 1
        if len(samples) < args.show:
            samples.append(f"    [{cat}/{how}] {brand} {it['name']}  ←  {src_name}")
        if args.dry_run:
            continue
        it["img"] = img
        it["img_src"] = "img_sources"

    print("  바꾼 항목(사진 출처 상태별):", filled, "합계", sum(filled.values()))
    if samples:
        print("  표본:")
        print("\n".join(samples))

    for brand in ("CU", "GS25"):
        sub = [it for it in items if it.get("brand_code") == brand]
        withimg = sum(1 for it in sub if it.get("img"))
        print(f"  {brand}: 사진 {withimg}/{len(sub)} ({withimg / max(len(sub), 1) * 100:.1f}%)")
    total = len(items)
    total_img = sum(1 for it in items if it.get("img"))
    print(f"  전체: {total_img}/{total} ({total_img / max(total, 1) * 100:.1f}%)")

    if args.dry_run:
        print("  (--dry-run: 파일을 쓰지 않았습니다)")
        return 0

    # ── img_map.json 도 함께 채워 다음 날 자동 수집에서도 사진이 유지되게 한다
    map_path = Path(args.map)
    map_doc = {}
    if map_path.exists():
        try:
            map_doc = json.loads(map_path.read_text(encoding="utf-8"))
        except Exception:
            map_doc = {}
    maps = map_doc.get("maps") or {}
    for brand in ("CU", "GS25"):
        maps.setdefault(brand, {})
    added = 0
    for it in items:
        brand = it.get("brand_code")
        if brand not in ("CU", "GS25") or it.get("img_src") != "img_sources":
            continue
        key = it.get("name")
        if not key:
            continue
        maps[brand][key] = {"src_name": key, "price": it.get("price"),
                            "promo": it.get("promo") or "", "img": it["img"],
                            "match": "exact", "source": "img_sources"}
        added += 1
    map_doc["updated_at"] = iso(datetime.now(KST))
    map_doc["maps"] = maps
    map_doc["counts"] = {b: len(v) for b, v in maps.items()}
    map_path.write_text(json.dumps(map_doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  매핑 갱신 → {map_path} (이번 추가 {added}건)")

    # ── 다음 수집에서도 쓰이도록 원본 JSON 을 img_sources/ 에도 복사(주소는 원본 이미지로 정리)
    src_dir = Path(args.sources_dir)
    src_dir.mkdir(exist_ok=True)
    for p in sources:
        d = json.loads(p.read_text(encoding="utf-8"))
        clean = {b: {pr: [{"name": x["name"], "img": decode_img(x["img"])} for x in lst]
                     for pr, lst in v.items()} for b, v in d.items()}
        out = src_dir / p.name
        if out.resolve() != p.resolve():
            out.write_text(json.dumps(clean, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"  원본 사본 → {out}")

    # ── deals.json 요약 갱신
    doc["count_with_img"] = total_img
    for s in doc.get("sources") or []:
        code = s.get("brand_code")
        if code in ("CU", "GS25", "7E", "E24"):
            s["img_count"] = sum(1 for it in items if it.get("brand_code") == code and it.get("img"))
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    meta["images"] = {
        "filled_at": iso(datetime.now(KST)),
        "source": "사용자 제공 CU·GS25 공식 상품 사진 JSON (img_sources/) + dongnemart + CVSprice",
        "added": sum(filled.values()),
        "count_with_img": total_img,
    }
    doc["meta"] = meta
    deals_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  deals.json 갱신 → {deals_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
