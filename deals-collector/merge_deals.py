#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""새 수집 결과에서 통째로 비어 버린 체인은 직전 deals.json 목록을 그대로 이어 붙인다.

7-Eleven 은 공식 사이트가 데이터센터 IP 접속을 막아 GitHub Actions 러너에서 수집이
실패할 수 있다. 그때 그대로 커밋하면 사이트에서 1,700여 개 상품이 사라지므로,
이 스크립트가 직전 목록으로 메운 뒤 저장한다.

사용법:
    python deals-collector/merge_deals.py deals.json /tmp/deals.prev.json
"""
import json
import sys
from pathlib import Path

ORDER = {'CU': 0, 'GS25': 1, '7E': 2, 'E24': 3}
PROMO_ORDER = {'1+1': 0, '2+1': 1}
BRAND_NAMES = {'CU': 'CU', 'GS25': 'GS25', '7E': '7-Eleven', 'E24': 'emart24'}


def main() -> int:
    new_path = Path(sys.argv[1] if len(sys.argv) > 1 else 'deals.json')
    old_path = Path(sys.argv[2] if len(sys.argv) > 2 else '/tmp/deals.prev.json')

    doc = json.loads(new_path.read_text(encoding='utf-8'))
    if not old_path.exists():
        print('직전 파일이 없어 그대로 둡니다.')
        return 0

    try:
        old = json.loads(old_path.read_text(encoding='utf-8'))
    except Exception as e:                       # 직전 파일이 깨져 있으면 새 결과를 그대로 쓴다
        print(f'직전 파일을 읽지 못했습니다({type(e).__name__}) — 그대로 둡니다.')
        return 0

    items = list(doc.get('items') or [])
    have = {}
    for it in items:
        have[it.get('brand_code')] = have.get(it.get('brand_code'), 0) + 1

    prev_by_brand = {}
    for it in old.get('items') or []:
        prev_by_brand.setdefault(it.get('brand_code'), []).append(it)

    filled = {}
    for code, prev in prev_by_brand.items():
        if have.get(code, 0) == 0 and prev:
            items.extend(prev)
            filled[code] = len(prev)

    if not filled:
        print('비어 버린 체인이 없습니다 — 수집 결과를 그대로 씁니다.')
        return 0

    items.sort(key=lambda it: (
        ORDER.get(it.get('brand_code'), 9),
        PROMO_ORDER.get(it.get('promo'), 5),
        it.get('price') or 10 ** 9,
        it.get('name') or '',
    ))
    doc['items'] = items
    doc['count'] = len(items)

    counts = doc.get('count_by_brand') or {}
    for code, n in filled.items():
        name = BRAND_NAMES.get(code, code)
        counts[name] = counts.get(name, 0) + n
    doc['count_by_brand'] = counts

    for src in doc.get('sources') or []:
        code = src.get('brand_code')
        if code in filled and not src.get('count'):
            src['note'] = ((src.get('note') or '') +
                           f" · 이번 수집 실패로 직전 목록 {filled[code]}개를 그대로 유지").strip(' ·')

    new_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    print('직전 목록으로 채운 체인:', filled, '→ 전체', len(items), '개')
    return 0


if __name__ == '__main__':
    sys.exit(main())
