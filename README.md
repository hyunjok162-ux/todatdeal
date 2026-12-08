# 오늘의 먹거리 & 편의점 꿀딜

편의점 4사(CU · GS25 · 세븐일레븐 · 이마트24)의 이달 1+1·2+1 행사 상품과 카페·치킨·피자·마트 할인을 한 화면에 모은 웹페이지입니다.

- 열기: 이 폴더의 `index.html` (호스팅에 올리면 그 주소로 열립니다)
- 상품마다 **📍 가까운 매장**(네이버 지도 검색), **🛒 쿠팡 검색** 버튼이 붙어 있어 누르면 새 창에서 바로 열립니다.
- 「오늘 뭐먹지」에서 메뉴를 뽑으면 **근처 맛집 · 1분 레시피 · 쿠팡 밀키트 · 배민 · 쿠팡이츠**로 바로 이어집니다.

## 파일

| 파일 | 설명 |
| --- | --- |
| `index.html` | 웹페이지 한 장. 최근 수집분 6,562개를 안에 심어 두어 인터넷이 느려도 바로 그려집니다. |
| `deals.json` | 수집 결과 전체 목록. `index.html` 이 열릴 때 이 파일을 먼저 읽어 최신 목록으로 갈아끼웁니다. |
| `deals-collector/fetch_deals.py` | 4사 공식 행사 목록을 모으는 수집기. |
| `deals-collector/merge_deals.py` | 오늘 수집이 실패한 체인은 직전 목록으로 메워, 상품이 통째로 사라지지 않게 합니다. |
| `.github/workflows/update-deals.yml` | 매일 03:00(KST) 자동 수집 · 커밋. (이 저장소에는 워크플로 권한 때문에 아직 넣지 않았습니다. `drafts/update-deals-workflow.yml` 사본을 GitHub 웹에서 추가하면 켜집니다.) |

## 갱신 방식

매일 03:00(KST)에 GitHub Actions 가 4사 행사 목록을 새로 모아 `deals.json` 을 갱신합니다. 페이지는 열릴 때 `deals.json` 을 읽어(3시간 캐시) 목록을 새로 그립니다. 수집이 실패한 체인은 직전 목록을 그대로 유지합니다.

## 직접 돌려 보기

```bash
pip install -r deals-collector/requirements.txt
python deals-collector/fetch_deals.py --out deals.json --delay 1.2
python3 -m http.server 8000   # http://localhost:8000
```

## 참고

- 가격·행사는 각 사 공식 행사 페이지 표기 기준이며, 매장별 재고와 실제 판매가격은 다를 수 있습니다.
- 상품 사진이나 이모티콘 타일 없이 상품명 · 가격 · 행사 배지만으로 깔끔하게 보여 줍니다.
