#!/usr/bin/env python3
"""deals.json → plus/cafe-delivery/cafe-data.js

'☕ 카페·배달 오늘의 할인 모음'(/plus/cafe-delivery/)의 '편의점 커피' 탭이 쓰는
편의점 4사 커피·음료 1+1·2+1 행사만 골라 작은 JS 파일로 떨군다.
(2.6MB 짜리 deals.json 을 휴대폰에서 통째로 받지 않게 하려는 것 — plus/anju/anju-data.js 와 같은 방식)

사용법:
  python3 deals-collector/build_cafe_data.py            # 실제로 씀
  python3 deals-collector/build_cafe_data.py --dry-run  # 개수만 확인
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEALS = ROOT / "deals.json"
OUT = ROOT / "plus" / "cafe-delivery" / "cafe-data.js"

KST = timezone(timedelta(hours=9))

BRAND_CODE = {"CU": "CU", "GS25": "GS25", "7E": "7E", "E24": "E24",
              "7-Eleven": "7E", "emart24": "E24"}
BRAND_LABEL = {"CU": "CU", "GS25": "GS25", "7E": "세븐일레븐", "E24": "이마트24"}

# 커피·음료로 볼 이름 조각
INCLUDE = [
    "커피", "아메리카노", "라떼", "카페", "콜드브루", "에스프레소", "카푸치노",
    "모카", "마키아토", "밀크티", "코코아", "아이스티", "오르조", "녹차",
    "유자차", "대추차", "생강차", "홍삼차", "보리차", "옥수수수염차", "헛개",
    "이온", "토닉", "탄산수", "제로콜라", "콜라", "사이다", "주스", "쥬스",
    "스무디", "프라페", "에이드", "식혜", "수정과", "두유", "우유",
]
# 음식·과자·비음료는 이름에 위 낱말이 섞여도 뺀다
EXCLUDE = [
    "팝콘", "봉지", "과자", "초콜릿", "초코볼", "젤리", "캔디", "껌", "빵",
    "케이크", "마카롱", "쿠키", "아이스크림", "빙과", "바 ", "샌드", "김밥",
    "도시락", "라면", "삼각", "주먹밥", "떡", "육포", "안주", "스낵", "칩",
    "시리얼", "그래놀라", "단백질바", "프로틴바", "선물세트", "기프티콘",
]
# 이름에 커피가 들어가도 '커피맛 우유·과자'가 아닌 진짜 음료 종류만 남긴다
DRINKY = ["커피", "라떼", "아메리카노", "카푸치노", "모카", "콜드브루", "에스프레소",
          "밀크티", "코코아", "아이스티", "주스", "쥬스", "스무디", "프라페", "에이드",
          "이온", "탄산수", "콜라", "사이다", "식혜", "수정과", "두유", "우유", "차",
          "헛개", "토닉", "오르조", "녹차"]


def kind_of(name: str) -> str:
    """탭 안에서 다시 묶어 보여 줄 종류 — coffee / tea / juice / water / dairy / bean / mix."""
    if any(k in name for k in ("원두", "캡슐", "분쇄", "홀빈")):
        return "bean"
    if any(k in name for k in ("스틱", "10T", "20T", "30T", "믹스", "커피백", "티백")):
        return "mix"
    if any(k in name for k in ("커피", "라떼", "아메리카노", "카푸치노", "모카",
                               "콜드브루", "에스프레소", "마키아토", "카페")):
        return "coffee"
    if any(k in name for k in ("두유", "우유")):
        return "dairy"
    if any(k in name for k in ("주스", "쥬스", "스무디", "프라페", "에이드", "식혜", "수정과")):
        return "juice"
    if any(k in name for k in ("이온", "탄산수", "콜라", "사이다", "토닉", "워터")):
        return "water"
    return "tea"


def keep(it: dict) -> bool:
    name = it.get("name", "")
    if it.get("promo") not in ("1+1", "2+1"):
        return False
    if not any(k in name for k in INCLUDE):
        return False
    if any(k in name for k in EXCLUDE):
        return False
    if not any(k in name for k in DRINKY):
        return False
    return True


def unit_price(price: int, promo: str) -> int:
    if promo == "1+1":
        return price // 2
    if promo == "2+1":
        return price * 2 // 3
    return price


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    deals = json.loads(DEALS.read_text(encoding="utf-8"))
    rows = []
    for it in deals.get("items", []):
        if not keep(it):
            continue
        code = BRAND_CODE.get(it.get("brand_code") or it.get("brand"))
        if not code:
            continue
        price = int(it.get("price") or 0)
        if price <= 0:
            continue
        promo = it["promo"]
        rows.append([
            code, it["name"], price, promo, it.get("img") or "",
            unit_price(price, promo), kind_of(it["name"]),
        ])

    # 같은 상품이 두 번 들어오면 한 번만 (브랜드+이름)
    seen, uniq = set(), []
    for r in rows:
        k = (r[0], r[1])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    # 개당 싸고 정가 낮은 순 — 화면에서 다시 정렬하지만 첫 화면 순서를 정해 둔다
    uniq.sort(key=lambda r: (r[5], r[2]))

    counts = {}
    for r in uniq:
        counts[r[0]] = counts.get(r[0], 0) + 1

    payload = {
        "updated": deals.get("updated_at", "")[:10],
        "month": deals.get("month", ""),
        "count": len(uniq),
        "by_brand": {"CU": counts.get("CU", 0), "GS25": counts.get("GS25", 0),
                     "7E": counts.get("7E", 0), "E24": counts.get("E24", 0)},
        "brands": BRAND_LABEL,
        "items": uniq,
    }
    js = "/* 편의점 커피·음료 1+1·2+1 — deals.json 에서 자동 추출 (build_cafe_data.py) */\n"
    js += "window.CAFE_DATA=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"

    print(f"{len(uniq)}개 · {payload['by_brand']} · {payload['updated']} · {len(js)/1024:.0f}KB")
    if args.dry_run:
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(js, encoding="utf-8")
    print("저장:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
