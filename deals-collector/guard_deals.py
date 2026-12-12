#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""수집 결과 가드 — 한 체인이 통째로 비거나 크게 줄면 직전 목록으로 되돌리고, 브랜드별 신선도를 남긴다.

7-Eleven 은 공식 사이트가 데이터센터 IP 접속을 막아 GitHub Actions 러너에서 수집이 실패할 수 있고,
행사 교체일에는 파서가 일부만 긁어 40% 넘게 줄어들 수 있다. 그대로 커밋하면 사이트에서 수백~수천 개가
사라지므로 이 스크립트가 브랜드 단위로 판단해 직전 목록을 되살린다.

사용법:
    python deals-collector/guard_deals.py deals.json /tmp/deals.prev.json

- new  : 이번 수집 결과 (제자리에서 갱신된다)
- prev : 직전에 배포된 deals.json (없으면 신선도만 기록)
- 어떤 경우에도 exit 0 — 수집·배포가 사이트를 깨뜨리지 않게 한다.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ORDER = {'CU': 0, 'GS25': 1, '7E': 2, 'E24': 3}
PROMO_ORDER = {'1+1': 0, '2+1': 1}
BRAND_NAMES = {'CU': 'CU', 'GS25': 'GS25', '7E': '세븐일레븐', 'E24': '이마트24'}
ALIAS = {
    'CU': 'CU', 'cu': 'CU',
    'GS25': 'GS25', 'gs25': 'GS25',
    '7E': '7E', '7-Eleven': '7E', '7Eleven': '7E', '7eleven': '7E', '세븐일레븐': '7E',
    'E24': 'E24', 'emart24': 'E24', 'EMART24': 'E24', '이마트24': 'E24',
}
# 브랜드가 이만큼 줄면 수집 실패로 본다: 40% 넘게 감소, 또는 30개 이상이던 체인이 30개 미만
DROP_RATIO = 0.6
MIN_KEEP = 30


def code_of(item):
    raw = item.get('brand_code') or item.get('brand') or ''
    return ALIAS.get(raw, raw)


def to_items(doc):
    """list 형식과 {'items': {CODE: [[이름,가격,행사], ...]}} 형식 모두 받아 list 로 편다."""
    items = doc.get('items')
    out = []
    if isinstance(items, list):
        for it in items:
            if isinstance(it, dict) and it.get('name'):
                out.append(it)
            elif isinstance(it, (list, tuple)) and it:
                out.append({'brand_code': code_of(it), 'name': it[0],
                            'price': it[1] if len(it) > 1 else 0,
                            'promo': it[2] if len(it) > 2 else ''})
    elif isinstance(items, dict):
        for code, lst in items.items():
            c = ALIAS.get(code, code)
            for it in lst or []:
                if isinstance(it, dict) and it.get('name'):
                    it = dict(it)
                    it.setdefault('brand_code', c)
                    out.append(it)
                elif isinstance(it, (list, tuple)) and it:
                    out.append({'brand_code': c, 'name': it[0],
                                'price': it[1] if len(it) > 1 else 0,
                                'promo': it[2] if len(it) > 2 else ''})
    return out


def parse_ts(value):
    if not value:
        return None
    try:
        s = str(value).replace('Z', '+00:00')
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt
    except Exception:
        return None


def sort_items(items):
    items.sort(key=lambda it: (
        ORDER.get(code_of(it), 9),
        PROMO_ORDER.get(it.get('promo'), 5),
        it.get('price') or 10 ** 9,
        it.get('name') or '',
    ))


def main() -> int:
    new_path = Path(sys.argv[1] if len(sys.argv) > 1 else 'deals.json')
    prev_path = Path(sys.argv[2] if len(sys.argv) > 2 else 'deals.prev.json')

    try:
        doc = json.loads(new_path.read_text(encoding='utf-8'))
    except Exception as e:
        print(f'[guard] 새 파일을 읽지 못했습니다({type(e).__name__}) — 그대로 둡니다.')
        return 0
    if not isinstance(doc, dict):
        print('[guard] 새 파일 형식이 dict 가 아닙니다 — 그대로 둡니다.')
        return 0

    now = datetime.now(KST)
    new_items = to_items(doc)

    prev_doc = {}
    prev_items = []
    if prev_path.exists():
        try:
            prev_doc = json.loads(prev_path.read_text(encoding='utf-8'))
            prev_items = to_items(prev_doc)
        except Exception as e:
            print(f'[guard] 직전 파일을 읽지 못했습니다({type(e).__name__}) — 신선도만 기록합니다.')
            prev_doc, prev_items = {}, []
    else:
        print('[guard] 직전 파일이 없어 신선도만 기록합니다.')

    prev_by = {}
    for it in prev_items:
        prev_by.setdefault(code_of(it), []).append(it)
    prev_meta = ((prev_doc.get('meta') or {}).get('brands') or {}) if isinstance(prev_doc, dict) else {}

    new_by = {}
    for it in new_items:
        new_by.setdefault(code_of(it), []).append(it)
    new_checked = parse_ts(doc.get('updated_at')) or now

    final_items = []
    brands_meta = {}
    for code in ('CU', 'GS25', '7E', 'E24'):
        fresh = new_by.get(code, [])
        prev = prev_by.get(code, [])
        n, p = len(fresh), len(prev)
        restore = False
        if p and (n == 0 or n < p * DROP_RATIO or (p >= MIN_KEEP and n < MIN_KEEP)):
            restore = True

        if restore:
            final_items.extend(prev)
            last = parse_ts((prev_meta.get(code) or {}).get('last_success_at')) or parse_ts(prev_doc.get('updated_at'))
            last = last or now
            status = 'restored'
            note = f'이번 수집 {n}개 · 직전 {p}개 → 직전 목록 유지'
        else:
            final_items.extend(fresh)
            last = new_checked if fresh else (parse_ts((prev_meta.get(code) or {}).get('last_success_at')) or now)
            status = 'ok' if fresh else 'empty'
            note = f'이번 수집 {n}개'
        if not fresh and not prev:
            status = 'empty'
            last = now
            note = '수집·직전 목록 모두 없음'

        age_days = max(0, int((now - last).total_seconds() // 86400))
        brands_meta[code] = {
            'name': BRAND_NAMES[code],
            'count': len(prev) if restore else n,
            'last_success_at': last.isoformat(timespec='seconds'),
            'status': status,
            'age_days': age_days,
            'stale': bool(restore or status == 'empty' or age_days >= 1),
        }
        flag = '⚠️ ' if brands_meta[code]['stale'] else '✅ '
        print(f'[guard] {flag}{BRAND_NAMES[code]:6s} {note} · 기준 {last.strftime("%m-%d %H:%M")} ({age_days}일 전)')

    # 나머지(알 수 없는 브랜드 코드)는 그대로 살린다
    for code, lst in new_by.items():
        if code not in brands_meta:
            final_items.extend(lst)

    sort_items(final_items)
    doc['items'] = final_items
    doc['count'] = len(final_items)
    # 항목을 되살리거나 갈아끼우면 사진이 달린 개수도 다시 센다(수집기가 넣은 값은 옛 목록 기준이라 어긋난다)
    doc['count_with_img'] = sum(1 for it in final_items if it.get('img'))
    for s in doc.get('sources') or []:
        if isinstance(s, dict) and s.get('brand_code'):
            code = code_of(s)
            s['img_count'] = sum(1 for it in final_items if code_of(it) == code and it.get('img'))
    doc['count_by_brand'] = {
        'CU': sum(1 for it in final_items if code_of(it) == 'CU'),
        'GS25': sum(1 for it in final_items if code_of(it) == 'GS25'),
        '7-Eleven': sum(1 for it in final_items if code_of(it) == '7E'),
        'emart24': sum(1 for it in final_items if code_of(it) == 'E24'),
    }
    meta = doc.get('meta') if isinstance(doc.get('meta'), dict) else {}
    meta['brands'] = brands_meta
    meta['guarded_at'] = now.isoformat(timespec='seconds')
    doc['meta'] = meta

    tmp = new_path.with_suffix(new_path.suffix + '.tmp')
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(new_path)

    stale = [m['name'] for m in brands_meta.values() if m['stale']]
    with_img = doc['count_with_img']
    print(f'[guard] 총 {len(final_items)}개 저장(사진 {with_img}개 · '
          f'{with_img / max(len(final_items), 1) * 100:.0f}%) · '
          + ('지연 ' + ', '.join(stale) if stale else '4사 모두 최신'))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:                      # 어떤 오류도 배포를 막지 않는다
        print(f'[guard] 예외({type(e).__name__}: {e}) — 파일을 건드리지 않았습니다.')
        sys.exit(0)
