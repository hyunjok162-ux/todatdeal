#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
편의점 4사 1+1 · 2+1 행사 상품 수집기
=====================================

CU · GS25 · 세븐일레븐 · 이마트24 의 공식 홈페이지/공식 채널에서
이번 달 1+1 / 2+1 행사 상품(상품명, 가격, 행사 유형, 브랜드)을 모아
`deals.json` 으로 저장한다.

수집 경로
  - CU        : https://cu.bgfretail.com/event/plus.do
                (행사상품 목록은 /event/plusAjax.do 를 POST 로 페이지 단위 조회)
  - GS25      : https://gs25.gsretail.com/gscvs/ko/products/event-goods 는
                2026년 현재 https://www.gsretail.com/brand/gs25 로 301 이고 상품 목록이 없다.
                → GS25 공식 네이버 블로그(https://blog.naver.com/gs25friend)의
                  이달의 행사 글을 공식 채널로 사용한다. (상품명·행사유형만 있고 가격 없음)
  - 세븐일레븐 : https://www.7-eleven.co.kr/product/presentList.asp
                (목록은 /product/listMoreAjax.asp 를 POST 로 페이지 단위 조회)
  - 이마트24   : https://emart24.co.kr/goods/event (category_seq=1 → 1+1, 2 → 2+1)

대체 경로 (공식 사이트가 해외 IP를 막을 때)
  - 편의점도감 : https://pyeondogam.com/promo/{cu,gs25,7eleven,emart24}/
                CU·세븐일레븐은 데이터센터(GitHub Actions 러너)에서 접속이 막히고,
                GS25 는 공식 공개 목록이 없다. 그래서 공식 수집이 실패하거나 목록이
                크게 줄면(집계 사이트의 90% 미만) 이 공개 집계 목록으로 갈아탄다.
                어떤 경로를 썼는지는 sources[].source_used · note 에 남는다.

서버에 부담을 주지 않도록 요청은 한 번에 하나씩, 사이에 지연(--delay, 기본 1.2초)을 둔다.

사용법
  python3 deals-collector/fetch_deals.py
  python3 deals-collector/fetch_deals.py --only CU,E24 --delay 1.0 --max-pages 5
  python3 deals-collector/fetch_deals.py --out deals-collector/deals.json

상품 사진(img)
  각 상품 행에 딸린 상품 이미지 주소를 함께 모아 item["img"] 에 넣는다.
  - 편의점도감 목록 : <img class="pall-img" src=...> (없는 행도 많다 → 그 상품만 사진 없음)
  - 이마트24 공식    : div.itemSpImg img
  - CU/세븐일레븐 공식 : 행 안의 <img>
  - GS25 블로그      : 상품별 사진이 아니라 행사 포스터 사진이라 넣지 않는다
  상대 경로는 절대 URL 로 바꾸고, 이마트24 의 기본 자리표시 이미지(productPlaceHolder)는 버린다.
  사진이 없는 상품은 사이트에서 파스텔 배경의 🛍️ 아이콘으로 대체된다.

결과 파일 구조
  {
    "updated_at": "2026-12-09T02:10:00+09:00",
    "month": "2026-12",
    "count": 1599,
    "count_with_img": 812,
    "items": [
      {"brand": "CU", "brand_code": "CU", "name": "코카)스프라이트P500ml",
       "price": 2400, "price_text": "2,400원", "promo": "1+1",
       "img": "https://msave.emart24.co.kr/cmsbo/upload/nHq/plu_image/500x500/8801094000240.JPG",
       "source": "https://cu.bgfretail.com/event/plus.do",
       "fetched_at": "2026-12-09T02:08:31+09:00"}
    ],
    "sources": [ {"brand": "CU", "url": ..., "status": "ok", "count": 1599, "img_count": 231, "note": ...} ]
  }
"""

from __future__ import annotations

import argparse
import gzip
import html as html_mod
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover
    sys.exit("beautifulsoup4 가 필요합니다.  pip install -r deals-collector/requirements.txt")

KST = timezone(timedelta(hours=9))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
BASE_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9",
    "Accept-Encoding": "gzip",
}

SOURCE_URLS = {
    "CU": "https://cu.bgfretail.com/event/plus.do",
    "GS25": "https://blog.naver.com/gs25friend",
    "7E": "https://www.7-eleven.co.kr/product/presentList.asp",
    "E24": "https://emart24.co.kr/goods/event",
}
BRAND_NAMES = {"CU": "CU", "GS25": "GS25", "7E": "7-Eleven", "E24": "emart24"}

AGG_BASE = "https://pyeondogam.com/promo/"
AGG_PATHS = {"CU": "cu/", "GS25": "gs25/", "7E": "7eleven/", "E24": "emart24/"}
AGG_CHECKED_RE = re.compile(r"(\d{1,2})월 (\d{1,2})일 확인")
AGREE_RATIO = 0.9    # 공식 목록이 집계 목록의 90% 이상이면 공식 쪽을 쓴다

DELAY = 1.2          # 요청 사이 지연(초)
TIMEOUT = 25         # 요청 타임아웃(초)


# --------------------------------------------------------------------------- #
# 공용 유틸
# --------------------------------------------------------------------------- #
def now_kst() -> datetime:
    return datetime.now(KST)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def sleep_between_requests(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def decode_body(raw: bytes, content_type: str) -> str:
    """HTML/텍스트 응답을 문자셋에 맞게 디코드한다. (일부 편의점 페이지는 EUC-KR)"""
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    candidates = []
    if m:
        candidates.append(m.group(1))
    candidates += ["utf-8", "cp949", "euc-kr"]
    for cs in candidates:
        try:
            return raw.decode(cs)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def http_text(url: str, data: dict | None = None, referer: str | None = None,
              extra_headers: dict | None = None) -> str:
    """GET/POST 한 번. 5xx·연결오류는 3초 뒤 1회만 재시도한다."""
    headers = dict(BASE_HEADERS)
    if referer:
        headers["Referer"] = referer
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        headers["X-Requested-With"] = "XMLHttpRequest"
    if extra_headers:
        headers.update(extra_headers)
    body = urllib.parse.urlencode(data).encode("utf-8") if data is not None else None

    last_err: Exception | None = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return decode_body(raw, resp.headers.get("Content-Type", ""))
        except urllib.error.HTTPError as e:
            last_err = e
            if 400 <= e.code < 500:      # 4xx 는 재시도해도 같다
                break
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as e:
            last_err = e
        if attempt == 0:
            time.sleep(3)
    raise RuntimeError(f"{url} 요청 실패: {last_err}")


def clean(text: str | None) -> str:
    if not text:
        return ""
    text = html_mod.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def to_price(text: str | None) -> int | None:
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def price_text(price: int | None) -> str | None:
    return f"{price:,}원" if price else None


IMG_PLACEHOLDER = ("productplaceholder", "noimage", "no_image", "blank.gif")

# 수집만으로는 사진을 못 붙이는 상품(공식 사이트가 해외 IP를 막는 CU·GS25)을 위해
# collect_images.py 가 만들어 두는 이름→사진 매핑. 있으면 수집 직후 다시 입힌다.
IMG_MAP_PATH = Path(__file__).with_name("img_map.json")


def apply_image_map(items: list[dict], path: Path = IMG_MAP_PATH) -> int:
    """img_map.json 의 이름→사진 매핑으로 사진이 빈 상품을 채운다. 채운 개수를 돌려준다."""
    if not path.exists():
        return 0
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:                      # 매핑이 깨져도 수집 결과는 살린다
        print(f"  ! 사진 매핑을 읽지 못했습니다: {type(e).__name__}: {e}")
        return 0
    maps = doc.get("maps") or {}
    filled = 0
    for it in items:
        if it.get("img"):
            continue
        entry = (maps.get(it.get("brand_code")) or {}).get(it.get("name"))
        if isinstance(entry, dict) and entry.get("img"):
            it["img"] = entry["img"]
            filled += 1
    return filled


def img_url(src: str | None, base: str) -> str | None:
    """상품 행의 <img src> 를 절대 URL 로 다듬는다. 쓸 수 없는 값이면 None."""
    if not src:
        return None
    src = html_mod.unescape(src).strip()
    if not src or src.startswith("data:"):
        return None
    low = src.lower()
    if any(word in low for word in IMG_PLACEHOLDER):   # 이마트24 기본 자리표시 이미지 등
        return None
    if src.startswith("//"):
        return "https:" + src
    if not re.match(r"^https?://", src):
        return urllib.parse.urljoin(base, src)
    return src


def row_img(row, base: str, prefer: str = "img") -> str | None:
    """행(BeautifulSoup 태그)에서 상품 사진 주소를 꺼낸다."""
    el = row.select_one(prefer) or row.select_one("img")
    return img_url(el.get("src") if el is not None else None, base)


def make_item(brand: str, name: str, price: int | None, promo: str,
              source: str, fetched_at: str, **extra) -> dict:
    item = {
        "brand": BRAND_NAMES[brand],
        "brand_code": brand,
        "name": name,
        "price": price,
        "price_text": price_text(price),
        "promo": promo,
        "source": source,
        "fetched_at": fetched_at,
    }
    item.update({k: v for k, v in extra.items() if v})
    return item


# --------------------------------------------------------------------------- #
# 0. 공개 집계 사이트 (대체 경로)
# --------------------------------------------------------------------------- #
def fetch_aggregator(brand: str, delay: float, log=print) -> tuple[list[dict], str, str | None]:
    """편의점도감(pyeondogam.com)의 이번 달 행사 목록 — 공식 사이트가 막힐 때 쓰는 대체 경로.

    목록은 <li class="pall-row" data-t="1+1" data-p="1000"> 형태로 상품명·가격·행사유형이
    모두 들어 있어 한 번의 요청으로 전부 받을 수 있다.
    사진이 있는 행은 <li class="pall-row has-img"> 로 시작하고 <img class="pall-img" src=...> 를 갖는다.
    (편의점도감이 바코드로 이어 붙인 공식 상품 사진이라, 상대 경로는 절대 URL 로 바꿔 둔다)
    """
    path = AGG_PATHS[brand]
    url = AGG_BASE + path
    body = http_text(url, referer=AGG_BASE)
    soup = BeautifulSoup(body, "html.parser")

    checked: str | None = None
    lead = soup.select_one("p.lead")
    if lead is not None:
        m = AGG_CHECKED_RE.search(clean(lead.get_text(" ")))
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            year = now_kst().year
            checked = f"{year}-{month:02d}-{day:02d}"

    fetched_at = iso(now_kst())
    items: list[dict] = []
    seen: set[tuple] = set()
    for row in soup.select("li.pall-row"):
        promo = clean(row.get("data-t") or "")
        if promo not in ("1+1", "2+1"):      # 세일·골라담기 등은 이 페이지의 주제가 아니다
            continue
        name_el = row.select_one("span.pall-pname")
        name = clean(name_el.get_text(" ", strip=True)) if name_el else ""
        if not name:
            continue
        price = to_price(row.get("data-p") or "")
        key = (name, price, promo)
        if key in seen:
            continue
        seen.add(key)
        items.append(make_item(brand, name, price, promo, url, fetched_at,
                               img=row_img(row, AGG_BASE, "img.pall-img"),
                               post_title=f"편의점도감 {AGG_PATHS[brand].strip('/')} 행사 목록"))

    note = (f"편의점도감(pyeondogam.com)의 {AGG_PATHS[brand].strip('/')} 이번 달 행사 목록"
            + (f"({checked} 확인)" if checked else ""))
    log(f"    {brand:<5} 집계 {len(items)}개")
    return items, note, checked


# --------------------------------------------------------------------------- #
# 1. CU
# --------------------------------------------------------------------------- #
def fetch_cu(delay: float, max_pages: int, log=print) -> tuple[list[dict], str]:
    url = "https://cu.bgfretail.com/event/plusAjax.do"
    referer = SOURCE_URLS["CU"]
    fetched_at = iso(now_kst())
    items: list[dict] = []
    seen: set[tuple] = set()

    for page in range(1, max_pages + 1):
        body = http_text(url, data={"pageIndex": page, "listType": 0, "searchCondition": ""},
                         referer=referer)
        soup = BeautifulSoup(body, "html.parser")
        rows = soup.select("li.prod_list")
        new = 0
        for row in rows:
            name_el = row.select_one("div.name")
            name = clean(name_el.get_text(" ", strip=True)) if name_el else ""
            badge_el = row.select_one("div.badge span")
            badge = clean(badge_el.get_text()) if badge_el else ""
            promo = "2+1" if "2+1" in badge else ("1+1" if "1+1" in badge else None)
            if not name or not promo:
                continue
            price_el = row.select_one("div.price strong") or row.select_one("div.price")
            price = to_price(price_el.get_text()) if price_el else None
            key = (name, price, promo)
            if key in seen:
                continue
            seen.add(key)
            items.append(make_item("CU", name, price, promo, referer, fetched_at,
                                   img=row_img(row, referer)))
            new += 1
        log(f"    CU  page {page:>2}  +{new:<3} (누적 {len(items)})")
        if not rows:
            break
        # 마지막 페이지에는 '더보기(prodListBtn)'가 없고, 새 항목도 없다
        if new == 0:
            break
        sleep_between_requests(delay)

    note = "공식 행사상품 목록(/event/plusAjax.do)에서 1+1·2+1 배지 기준으로 수집"
    return items, note


# --------------------------------------------------------------------------- #
# 2. 이마트24
# --------------------------------------------------------------------------- #
def fetch_e24(delay: float, max_pages: int, log=print) -> tuple[list[dict], str]:
    base = "https://emart24.co.kr/goods/event"
    fetched_at = iso(now_kst())
    items: list[dict] = []
    seen: set[tuple] = set()

    for promo, cat in (("1+1", "1"), ("2+1", "2")):
        for page in range(1, max_pages + 1):
            q = urllib.parse.urlencode({
                "search": "", "page": page, "category_seq": cat, "align": "",
            })
            body = http_text(f"{base}?{q}", referer=base)
            soup = BeautifulSoup(body, "html.parser")
            rows = soup.select("div.itemWrap")
            new = 0
            for row in rows:
                name_el = row.select_one("div.itemtitle a") or row.select_one("div.itemtitle")
                name = clean(name_el.get_text(" ", strip=True)) if name_el else ""
                if not name:
                    continue
                price_el = row.select_one("a.price") or row.select_one("span.price")
                price = to_price(price_el.get_text()) if price_el else None
                key = (name, price, promo)
                if key in seen:
                    continue
                seen.add(key)
                items.append(make_item("E24", name, price, promo, base, fetched_at,
                                       img=row_img(row, base, "div.itemSpImg img")))
                new += 1
            log(f"    E24 {promo} page {page:>2}  +{new:<3} (누적 {len(items)})")
            if not rows or new == 0:
                break
            sleep_between_requests(delay)

    note = "공식 행사 페이지의 혜택 분류(1+1 · 2+1)별 목록을 페이지 끝까지 수집"
    return items, note


# --------------------------------------------------------------------------- #
# 3. GS25 (공식 블로그 이달의 행사 글)
# --------------------------------------------------------------------------- #
GS25_BLOG_ID = "gs25friend"
GS25_SKIP_WORDS = ("행사", "안내", "확인", "혜택", "증정", "교차", "구매", "할인",
                   "이벤트", "모음", "추천", "결제", "쿠폰", "적립", "리뷰", "신상품")
GS25_SECTION_RE = re.compile(r"^\[(.+?)\]$")
GS25_ONLY_PRICE_RE = re.compile(r"^[\d,]+\s*원$")
# 행사상품 구간을 끝내는 다른 섹션 머리말 (할인·증정·결제수단 혜택 등)
GS25_END_WORDS = ("할인", "증정", "혜택", "결제", "카드", "pay", "Pay", "PAY",
                  "번들", "와인", "위스키", "포인트", "쿠폰", "안내", "종]")


def _gs25_latest_post() -> tuple[str, str, datetime | None]:
    """공식 블로그 RSS 에서 '이달의 행사' 글을 찾는다."""
    rss = http_text(f"https://rss.blog.naver.com/{GS25_BLOG_ID}.xml")
    soup = BeautifulSoup(rss, "xml")
    best: tuple[str, str, datetime | None] | None = None
    for it in soup.find_all("item"):
        title = clean(it.title.get_text() if it.title else "")
        link = clean(it.link.get_text() if it.link else "")
        if not link:
            continue
        pub = None
        if it.pubDate:
            try:
                pub = datetime.strptime(it.pubDate.get_text().strip(),
                                        "%a, %d %b %Y %H:%M:%S %z")
            except ValueError:
                pub = None
        # '행사' 가 들어간 가장 최근 글 (예: "2026년의 마지막을 달콤하게 채우는 12월의 GS25 행사")
        if "행사" in title:
            if best is None or (pub and best[2] and pub > best[2]) or (pub and best[2] is None):
                best = (title, link, pub)
    if best is None:
        raise RuntimeError("GS25 공식 블로그에서 행사 글을 찾지 못했습니다")
    return best


def _blog_mobile_url(link: str) -> tuple[str, str]:
    """blog.naver.com/gs25friend/1234 → (m.blog.naver.com/gs25friend/1234, logNo)"""
    m = re.search(r"blog\.naver\.com/([\w-]+)/(\d+)", link)
    if not m:
        raise RuntimeError(f"블로그 글 주소를 해석하지 못했습니다: {link}")
    blog_id, log_no = m.group(1), m.group(2)
    return f"https://m.blog.naver.com/{blog_id}/{log_no}", f"{blog_id}/{log_no}"


def fetch_gs25(delay: float, max_pages: int, log=print) -> tuple[list[dict], str]:
    title, link, pub = _gs25_latest_post()
    mobile_url, post_key = _blog_mobile_url(link)
    sleep_between_requests(delay)
    body = http_text(mobile_url, referer=link)

    soup = BeautifulSoup(body, "html.parser")
    container = (soup.select_one("div.se-main-container")
                 or soup.select_one("#postViewArea")
                 or soup.select_one("div.post_view"))
    if container is None:
        raise RuntimeError("블로그 본문을 찾지 못했습니다")
    for tag in container.select("script, style"):
        tag.decompose()
    raw_lines = [clean(x).replace("\u200b", "")
                 for x in container.get_text("\n").split("\n")]
    lines = [x for x in raw_lines if x]

    # 블로그에서 줄바꿈된 상품 설명을 한 줄로 합친다
    # 예) "라라스윗75ML" + "(리얼그릭복숭아쫀득바/리얼멜론쫀득바/...)"
    merged: list[str] = []
    for line in lines:
        if merged and (line.startswith("(") or merged[-1].endswith("(") or merged[-1].endswith("/")):
            merged[-1] = f"{merged[-1]} {line}".strip()
        else:
            merged.append(line)
    lines = merged

    fetched_at = iso(now_kst())
    items: list[dict] = []
    seen: set[tuple] = set()
    promo: str | None = None
    started = False
    pending: dict | None = None

    for line in lines:
        sec = GS25_SECTION_RE.match(line)
        if sec:
            header = sec.group(1)
            if "행사상품" in header and ("1+1" in header or "2+1" in header):
                promo = "2+1" if "2+1" in header else "1+1"
                started = True
                pending = None
            elif any(w in header for w in GS25_END_WORDS):
                # 다른 섹션(할인·증정·결제수단 혜택 등)으로 넘어가면 행사상품 구간 종료
                promo = None
                pending = None
            # 그 밖의 대괄호 줄은 상품 설명(예: [군만두/왕교자(NEW)])이라 그냥 건너뛴다
            continue
        if not started or promo is None:
            continue
        if line.startswith(("✔", "*", "🔎", "🎁", "▶", "·", "-", "ㆍ")):
            continue
        # 상품명 뒤에 오는 단독 가격 줄은 직전 상품의 가격으로 붙인다
        if pending is not None and GS25_ONLY_PRICE_RE.match(line):
            pending["price"] = to_price(line) if pending["price"] is None else pending["price"]
            pending["price_text"] = price_text(pending["price"])
            pending = None
            continue
        if len(line) < 2 or len(line) > 120:
            continue
        if any(w in line for w in GS25_SKIP_WORDS):
            continue
        if re.search(r"\d+\s*/\s*\d+\s*\(", line):   # 12/1(화) 같은 기간 표기
            continue
        key = (line, promo)
        if key in seen:
            continue
        seen.add(key)
        item = make_item("GS25", line, None, promo, SOURCE_URLS["GS25"], fetched_at,
                         post_title=title)
        items.append(item)
        pending = item

    note = (f"공식 GS25 블로그 글 「{title}」({pub:%Y-%m-%d} 발행)의 "
            f"1+1 행사상품 목록. GS25 상품 페이지는 301 로 사라져 공개 목록이 없고, "
            f"이 글에는 상품명·행사유형만 있고 개별 가격은 없음")
    log(f"    GS25 글: {title} / 상품 {len(items)}개")
    return items, note


# --------------------------------------------------------------------------- #
# 4. 세븐일레븐
# --------------------------------------------------------------------------- #
def parse_7e_list(body: str) -> list[tuple[str, int | None, str, str | None]]:
    """7-Eleven 목록 HTML(조각)에서 (상품명, 가격, 행사유형, 사진)을 뽑는다.

    실제 페이지 마크업:
      <li><ul class="tag_list_01"><li class="ico_tag_06">1+1</li></ul>
        <div class="pic_product"><div class="infowrap">
          <div class="name">상품명</div><div class="price"><span>2,400</span></div>
        </div></div></li>
    """
    soup = BeautifulSoup(body, "html.parser")
    rows: list[tuple[str, int | None, str, str | None]] = []
    for node in soup.select("div.pic_product"):
        name_el = node.select_one("div.name")
        name = clean(name_el.get_text(" ", strip=True)) if name_el else ""
        if not name:
            continue
        price_el = node.select_one("div.price span") or node.select_one("div.price")
        price = to_price(price_el.get_text()) if price_el else None
        li = node.find_parent("li")
        promo = ""
        if li is not None:
            tag = li.select_one("ul.tag_list_01 li") or li.select_one("li.ico_tag_06")
            promo = clean(tag.get_text()) if tag else ""
        # 사진은 div.pic_product 안에 없고 같은 li 의 div.pic 쪽에 있다
        rows.append((name, price, promo, row_img(li or node, SOURCE_URLS["7E"])))
    return rows


def fetch_7e(delay: float, max_pages: int, log=print) -> tuple[list[dict], str]:
    url = "https://www.7-eleven.co.kr/product/listMoreAjax.asp"
    referer = SOURCE_URLS["7E"]
    fetched_at = iso(now_kst())
    items: list[dict] = []
    seen: set[tuple] = set()
    page_size = 100

    for promo, tab in (("1+1", "1"), ("2+1", "2")):
        for page in range(1, max_pages + 1):
            body = http_text(url, data={
                "intPageSize": page_size, "intCurrPage": page,
                "cateCd1": "", "cateCd2": "", "cateCd3": "", "pTab": tab,
            }, referer=referer)
            rows = parse_7e_list(body)
            new = 0
            for name, price, _badge, image in rows:
                key = (name, price, promo)
                if key in seen:
                    continue
                seen.add(key)
                items.append(make_item("7E", name, price, promo, referer, fetched_at, img=image))
                new += 1
            log(f"    7E  {promo} page {page:>2}  +{new:<3} (누적 {len(items)})")
            if not rows or new == 0:
                break
            sleep_between_requests(delay)

    note = "공식 '이달의 증정할인' 목록(/product/listMoreAjax.asp, pTab=1·2)에서 수집"
    return items, note


# --------------------------------------------------------------------------- #
# 실행
# --------------------------------------------------------------------------- #
FETCHERS = {
    "CU": fetch_cu,
    "GS25": fetch_gs25,
    "7E": fetch_7e,
    "E24": fetch_e24,
}


def main() -> int:
    global TIMEOUT
    ap = argparse.ArgumentParser(description="편의점 4사 1+1·2+1 행사 상품 수집기")
    ap.add_argument("--out", default=str(Path(__file__).with_name("deals.json")),
                    help="결과 JSON 경로 (기본: deals-collector/deals.json)")
    ap.add_argument("--delay", type=float, default=DELAY, help="요청 사이 지연 초 (기본 1.2)")
    ap.add_argument("--max-pages", type=int, default=120, help="체인별 최대 페이지 수")
    ap.add_argument("--timeout", type=float, default=TIMEOUT, help="요청 타임아웃 초 (기본 25)")
    ap.add_argument("--only", default="", help="일부 체인만: 예) CU,E24")
    args = ap.parse_args()

    TIMEOUT = args.timeout

    targets = [b.strip().upper() for b in args.only.split(",") if b.strip()] or list(FETCHERS)
    unknown = [b for b in targets if b not in FETCHERS]
    if unknown:
        sys.exit(f"알 수 없는 체인: {unknown} (가능: {list(FETCHERS)})")

    started = now_kst()
    print(f"[{iso(started)}] 편의점 행사 상품 수집 시작 · 체인={targets} · 지연={args.delay}s")

    all_items: list[dict] = []
    sources: list[dict] = []

    for brand in ("CU", "GS25", "7E", "E24"):
        if brand not in targets:
            continue
        t0 = time.time()
        print(f"  · {BRAND_NAMES[brand]} 수집 중…")

        # 공식 사이트 → 실패/축소 시 공개 집계 사이트
        official_items, official_note, official_err = [], "", None
        try:
            official_items, official_note = FETCHERS[brand](args.delay, args.max_pages)
        except Exception as e:                      # 체인 하나가 실패해도 나머지는 저장
            official_err = f"{type(e).__name__}: {e}"
            print(f"  ! {BRAND_NAMES[brand]} 공식: 실패 — {official_err}")

        agg_items, agg_note = [], ""
        try:
            sleep_between_requests(args.delay)
            agg_items, agg_note, agg_checked = fetch_aggregator(brand, args.delay)
        except Exception as e:
            print(f"  ! {BRAND_NAMES[brand]} 집계: 실패 — {type(e).__name__}: {e}")

        n_off, n_agg = len(official_items), len(agg_items)
        if n_off and (not n_agg or n_off >= n_agg * AGREE_RATIO):
            items, note, status, used = official_items, official_note, "ok", "official"
        elif n_agg:
            items = agg_items
            why = ("공식 사이트가 막혀" if official_err
                   else f"공식 목록이 {n_off}개로 줄어" if n_off
                   else "공식 목록이 비어")
            note = f"{why} 편의점도감 목록으로 대체 ({agg_note})"
            if official_err:
                note += f" · 공식 오류: {official_err[:160]}"
            status, used = "ok", "aggregate"
        elif n_off:
            items, note, status, used = official_items, official_note, "ok", "official"
        else:
            items, note, status, used = [], f"공식·집계 모두 실패 ({official_err or '목록 없음'})", "unreachable", "none"

        all_items.extend(items)
        n_img = sum(1 for it in items if it.get("img"))
        print(f"  ✓ {BRAND_NAMES[brand]}: {len(items)}개 (사진 {n_img}개, {used}, {time.time() - t0:.1f}s)")
        sources.append({
            "brand": BRAND_NAMES[brand],
            "brand_code": brand,
            "url": SOURCE_URLS[brand],
            "aggregate_url": AGG_BASE + AGG_PATHS[brand],
            "source_used": used,
            "status": status,
            "count": len(items),
            "img_count": n_img,
            "note": note,
            "checked_at": iso(now_kst()),
            "seconds": round(time.time() - t0, 1),
        })
        sleep_between_requests(args.delay)

    # 중복 제거 (브랜드·상품명·가격·행사유형)
    unique: list[dict] = []
    seen: set[tuple] = set()
    for it in all_items:
        key = (it["brand_code"], it["name"], it["price"], it["promo"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)

    # 브랜드 → 행사유형 → 개당 가격(1+1은 반값, 2+1은 2/3) 순으로 정렬
    order = {"CU": 0, "GS25": 1, "7E": 2, "E24": 3}
    unique.sort(key=lambda it: (
        order[it["brand_code"]], it["promo"],
        it["price"] if it["price"] else 10 ** 9, it["name"],
    ))

    # 사진 매핑(collect_images.py 가 만든 이름→사진)을 입혀 사진 없는 상품을 줄인다
    mapped = apply_image_map(unique)
    if mapped:
        print(f"  · 사진 매핑으로 {mapped}개 추가")

    finished = now_kst()
    doc = {
        "updated_at": iso(finished),
        "month": finished.strftime("%Y-%m"),
        "count": len(unique),
        "count_with_img": sum(1 for it in unique if it.get("img")),
        "count_by_brand": {s["brand"]: s["count"] for s in sources},
        "items": unique,
        "sources": sources,
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")

    print()
    print(f"[{iso(finished)}] 저장 완료 → {out_path}")
    print(f"  전체 {len(unique)}개 / {finished.strftime('%Y-%m')} · 사진 {doc['count_with_img']}개 "
          f"({doc['count_with_img'] / max(len(unique), 1) * 100:.0f}%)")
    for s in sources:
        print(f"   - {s['brand']:<9} {s['status']:<11} {s['count']:>5}개 (사진 {s['img_count']:>5}개)  {s['note'][:60]}")
    print(f"  소요 {round((finished - started).total_seconds(), 1)}s")

    # 어떤 체인 하나도 못 모았으면 실패로 알린다 (기존 파일은 남겨 둔다)
    return 0 if unique else 1


if __name__ == "__main__":
    sys.exit(main())
