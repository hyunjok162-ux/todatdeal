# 오늘의 먹거리 & 편의점 꿀딜

편의점 4사(CU · GS25 · 세븐일레븐 · 이마트24)의 이달 1+1·2+1 행사 상품과 카페·치킨·피자·마트 할인을 한 화면에 모은 웹페이지입니다.

- 열기: 이 폴더의 `index.html` (호스팅에 올리면 그 주소로 열립니다) · https://hyunjok162-ux.github.io/todatdeal/
- 카드마다 **가격과 개당 가격**(1+1은 반값, 2+1은 2/3 값), **카테고리 칩**, **⭐ 찜**, **📦 재고확인**, **📍 가까운 매장**, **🛒 쿠팡 검색**이 붙어 있습니다.
  - **⭐ 찜**은 기기에 저장되고, `⭐ 찜` 칩을 누르면 찜한 상품만 모아 봅니다.
  - **정렬**에서 `가격 낮은 순`·`개당 싼 순`을 고를 수 있습니다(가격이 없는 상품은 맨 뒤).
  - **📦 재고확인**을 누르면 정리된 상품명이 클립보드에 복사되고 그 브랜드의 공식 앱 페이지가 열립니다 — 아이폰은 **앱스토어**(포켓CU · 우리동네GS · 세븐일레븐 · 이마트24), 안드로이드·PC는 **구글 플레이**.
  - **📍 가까운 매장**은 위치 권한이 있으면 지금 자리를 중심으로 네이버 지도를 열고(4초 안에 못 받으면), 권한이 없거나 거부하면 상호명 검색으로 엽니다.
- 맨 위 배너에 **자료 기준일**(예: 12월 9일 기준)과, 수집이 밀린 브랜드가 있으면 **지연 경고**가 표시됩니다.
- 「오늘 뭐먹지」에서 메뉴를 뽑으면 **근처 맛집 · 1분 레시피 · 쿠팡 밀키트 · 배민 · 쿠팡이츠**로 바로 이어집니다.

## 파일

| 파일 | 설명 |
| --- | --- |
| `index.html` | 웹페이지 한 장. 최근 수집분 6,562개를 안에 심어 두어 인터넷이 느려도 바로 그려집니다. |
| `deals.json` | 수집 결과 전체 목록 + 브랜드별 신선도(`meta.brands`). `index.html` 이 열릴 때 이 파일을 먼저 읽어 최신 목록으로 갈아끼웁니다. |
| `sw.js` | 홈 화면 앱용 서비스 워커. `deals.json`·`index.html` 은 네트워크 먼저, 실패할 때만 캐시를 써서 새 목록이 바로 반영됩니다. |
| `deals-collector/fetch_deals.py` | 4사 공식 행사 목록을 모으는 수집기. 공식 사이트가 막히거나 목록이 크게 줄면 편의점도감(pyeondogam.com)의 공개 집계 목록으로 대체합니다(`sources[].source_used`). |
| `deals-collector/collect_images.py` | 상품 사진 보강 — 공개 행사 목록(dongnemart.com, 4사 6,254건)·우리동네GS 공식 상품 목록(product.woodongs.com)·CVSprice 공개 카탈로그(cvsprice.com, 4사 2만여 건)·`img_sources/` 의 직접 모은 목록·`img_overrides.json` 의 수동 지정에 있는 **공식 상품 이미지 주소**로 `deals.json` 의 빈 `img` 를 채우고 이름→사진 매핑을 `deals-collector/img_map.json` 에 남깁니다. 사진 없는 상품은 그대로 두어 사이트에서 🛍️ 아이콘으로 보입니다. |
| `deals-collector/img_sources/*.json` | 직접 모은 상품-이미지 JSON 을 두는 곳 — `[{"name":…, "img":…}]` 또는 `{"CU": {"1+1": [...]}}` 형식. `img_sources.py` 가 브랜드를 이미지 주소로 알아내 이름이 같을 때만 붙입니다. |
| `deals-collector/guard_deals.py` | 한 체인이 비거나 40% 넘게 줄면 직전 목록으로 되살리고 `meta.brands`(개수·마지막 성공·경과일·stale)를 남깁니다. 항상 exit 0. |
| `deals-collector/merge_deals.py` | 빈 체인만 직전 목록으로 메우던 이전 스크립트(가드가 같은 일을 하므로 보조용). |
| `drafts/daily-deals.yml` | 매일 03:00(KST) 자동 수집·커밋 워크플로의 사본. GitHub 웹에서 `.github/workflows/daily-deals.yml` 로 새 파일을 만들어 이 내용을 붙여넣으면 켜집니다. (Pickle의 GitHub 연결에 `workflows` 권한이 없어 코드로는 올릴 수 없습니다.) |

## 갱신 방식

매일 03:00(KST)에 4사 행사 목록을 새로 모아 `deals.json` 을 갱신합니다. 페이지는 열릴 때 `deals.json` 을 읽어(3시간 캐시) 목록을 새로 그립니다. 수집이 실패한 체인은 가드가 직전 목록을 그대로 유지하고, 그 사실을 배너에 표시합니다.

- 공식 사이트(CU·GS25·세븐일레븐·이마트24)를 먼저 시도하고, 접속이 막히거나 목록이 집계 사이트의 90%보다 적게 나오면 **편의점도감**(pyeondogam.com)의 이번 달 행사 목록으로 대체합니다. CU·세븐일레븐 공식 사이트는 해외 IP(GitHub Actions 러너)에서 접속이 막히고, GS25는 공식 공개 목록이 없기 때문입니다.
- 어느 경로로 모았는지는 `deals.json` 의 `sources[].source_used`(official/aggregate)와 `note` 에 남습니다.
- 상품 사진은 수집 직후 `collect_images.py` 가 채웁니다. CU·GS25 공식 사이트가 해외 IP를 막아 수집만으로는 사진이 비기 때문에, 공개 행사 목록(dongnemart.com)과 우리동네GS 공식 상품 목록에 실린 **각 사 공식 이미지 서버 주소**를 이름 매칭(정확 → 이름 포함 → 가격 같은 유사 → 타 체인 같은 상품 → 응원팀 패키지 → 수동 지정)으로 붙입니다. 사진 주소는 CU `…edge.naverncp.com/product/{바코드}.png`, GS25 `image.woodongs.com`, 세븐일레븐 `7-eleven.co.kr/upload/product/…`, 이마트24 `msave.emart24.co.kr` 입니다. 매핑은 `img_map.json` 에 남아 다음 수집에서도 재사용됩니다.

## 직접 돌려 보기

```bash
pip install -r deals-collector/requirements.txt
python deals-collector/fetch_deals.py --out deals.json --delay 1.2
python deals-collector/guard_deals.py deals.json deals.prev.json
python3 -m http.server 8000   # http://localhost:8000
```

## 참고

- 가격·행사는 각 사 공식 행사 페이지 표기 기준이며, 매장별 재고와 실제 판매가격은 다를 수 있습니다. 「요일 할인」 탭에도 같은 안내를 둡니다.
- 상품 카드 왼쪽에 실제 제품 사진(공식 이미지 서버)을 보여 주고, 사진을 못 구한 상품은 파스텔 배경의 🛍️ 아이콘으로 대신합니다. 2026-12-12 기준 6,587개 중 6,317개(96%)에 사진이 있습니다 — CU 100% · GS25 86% · 세븐일레븐 100% · 이마트24 100%. GS25는 2026년 9월 소비자 홈페이지에서 행사 목록을 내리고 우리동네GS 앱에서만 보여 주지만, 남은 사진은 CVSprice 공개 카탈로그에서 같은 상품(이름·용량·가격)을 대조해 채우고, GS25 전용 상품은 편의점할인(편의점할인.com)에서 확인한 공식 사진(image.woodongs.com)을 내려받아 `img/gs25/` 에 둡니다.
- 카테고리는 상품명 낱말로 나눈 것이라 일부 상품이 `기타`로 남을 수 있습니다.
