#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""사용자가 직접 모아 준 상품-이미지 JSON 을 img_sources/ 에 넣어 두면 collect_images.py 가 함께 씁니다.

지원 형식
  1) [{"name": "PBICK)마라로제떡볶이", "img": "https://..."}, ...]
  2) {"CU": {"2+1": [{"name": ..., "img": ...}, ...]}, ...}
  브랜드는 이미지 주소(호스트)로 알아냅니다: CU(edge.naverncp.com) · GS25(image.woodongs.com) ·
  세븐일레븐(7-eleven) · 이마트24(msave.emart24.co.kr).
"""
from __future__ import annotations

import json
from pathlib import Path

HOST_BRAND = (
    ("edge.naverncp.com", "CU"),
    ("image.woodongs.com", "GS25"),
    ("7-eleven", "7E"),
    ("msave.emart24.co.kr", "E24"),
)
DIR = Path(__file__).with_name("img_sources")


def _brand_of(img: str) -> str | None:
    for host, brand in HOST_BRAND:
        if host in img:
            return brand
    return None


def _entries_of(doc) -> list[dict]:
    """파일 종류(1·2형식)를 [{name, img}] 로 편다."""
    out: list[dict] = []

    def push(x):
        if isinstance(x, dict) and x.get("name") and x.get("img"):
            out.append({"name": x["name"], "img": x["img"]})

    if isinstance(doc, list):
        for x in doc:
            push(x)
    elif isinstance(doc, dict):
        for val in doc.values():
            if isinstance(val, list):
                for x in val:
                    push(x)
            elif isinstance(val, dict):
                for sub in val.values():
                    if isinstance(sub, list):
                        for x in sub:
                            push(x)
    return out


def load(dir_path: Path = DIR) -> list[list]:
    """img_sources/*.json 을 [brand, promo, name, price, img] 행으로 모은다."""
    rows: list[list] = []
    if not dir_path.exists():
        return rows
    for path in sorted(dir_path.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception:            # 파일 하나가 깨져도 나머지는 쓴다
            continue
        for x in _entries_of(doc):
            brand = _brand_of(x["img"])
            if not brand:
                continue
            # 행사유형·가격은 모르므로 비워 둔다 → 이름이 같을 때만 쓰인다
            rows.append([brand.lower() if brand != "7E" else "7eleven", "", x["name"], None, x["img"]])
    return rows
